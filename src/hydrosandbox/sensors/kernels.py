"""The compiled kernels of the sensors (Numba; sensors design 10.2).

The sensor modules keep the objects (`Sample`, the values, `DelayQueue`, `NoiseSource`, the
statuses and the reasons) and give plain arrays and numbers to these functions:

- `point_motion`: the motion of a point fixed in the body at a time of a step trajectory
  (`trajectory.StepTrajectory`; the formulas are in the docstring of that module).
- `vn300_step`: all the samples of one step of a VN-300 (`vn300.Vn300State`);
  `imu_errors_into` (`vn300.ImuErrors.draw`), `quaternion_xyzw` (`vn300.quaternion_xyzw`).
- `track`: one frame of the A121 tracker in float32 (`a121_tracker.a121_distance_process`).
- `echo_set`: the echoes of one radar frame on the sea (`radar_echoes.echoes_of`).
- `radar_frame`, `radar_measure`: the two parts of one A121 frame (`a121.A121State`): the pose,
  the echoes and the sweep with no noise; then the noise of the sweep, the tracker and the
  flags. Python draws the noise between the two calls, only for a valid frame.

The rules of all kernels:

- nopython, no fast math: the operations are in the order of the source, and LLVM gets no flag
  that lets it join a multiply and an add or change the order of a sum. The only fused
  multiply-adds are the explicit `_fma` calls of the sea sine and cosine (`_cos_sin_row`). The
  sums are plain sums from index 0, in the order written here, except the sums over the sea
  components (`_sea_read`: four part sums, then their sum). They are not the order of BLAS,
  so a value differs from the NumPy form by the rounding (sensors design 10.2). The same source
  gives the same bits on each x86-64 machine with the same libm (`cos`, `sin` of the turns,
  `exp`, `sqrt`, `acos`); the sea sine and cosine do not use libm (below 2^23 rad). The NumPy
  form did not (its products follow the BLAS build and the CPU).
- `error_model="numpy"`: a division by zero gives inf or nan (IEEE), as in NumPy.
- `cache=True`: the machine code is kept on disk, in the `__pycache__` folder next to this file
  (the default of Numba; the user cache folder of Numba when that folder is not writable;
  `NUMBA_CACHE_DIR` moves it). The first call of a process with no cache compiles (seconds); a
  call with the cache loads it.
- The arguments are float64 C-contiguous arrays and Python floats (int64 where named): a new type
  or layout makes Numba compile again.

Only the functions of the sensor modules import this module (`import numba` costs about 160 ms;
`import hydrosandbox` does not import it).

No number with a source in another file is written here: the constants (gravity, the limits of
the echoes) come in as arguments, so that the disk cache, which sees only this file, cannot keep
an old value. The constants of the sea sine and cosine (`_cos_sin_row`) have their source here.

The trajectory array `packed` (34,): t0, t1, q0 (4, scalar first, body to NED), q1 (4), nu0 (6:
u v w p q r), nu1 (6), p0 (3, NED), p1 (3), the acceleration of the step a_n (6).
"""

import math
from collections.abc import Callable
from typing import cast

import numpy as np
from numba import njit, types
from numba.extending import intrinsic

__all__ = ["echo_set", "imu_errors_into", "point_motion", "quaternion_xyzw", "radar_frame",
           "radar_measure", "track", "vn300_step"]

_JIT = {"cache": True, "nogil": True, "fastmath": False, "error_model": "numpy",
        "boundscheck": False}

_SLERP_LINEAR = 1.0 - 1e-12
"""Above this dot product of the two quaternions the slerp is linear (then normalized)."""


@njit(**_JIT)
def _rotation_into(q, out):
    """The rotation matrix (3, 3), body to NED, of the quaternion `q` (4, scalar first), made a
    unit quaternion first."""
    size = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
    w, x, y, z = q[0] / size, q[1] / size, q[2] / size, q[3] / size
    out[0, 0] = 1 - 2 * (y * y + z * z)
    out[0, 1] = 2 * (x * y - w * z)
    out[0, 2] = 2 * (x * z + w * y)
    out[1, 0] = 2 * (x * y + w * z)
    out[1, 1] = 1 - 2 * (x * x + z * z)
    out[1, 2] = 2 * (y * z - w * x)
    out[2, 0] = 2 * (x * z - w * y)
    out[2, 1] = 2 * (y * z + w * x)
    out[2, 2] = 1 - 2 * (x * x + y * y)


@njit(**_JIT)
def _turn(m, x, y, z, out, at):
    """`out[at:at + 3] = m @ (x, y, z)`, each row the plain sum from column 0."""
    for i in range(3):
        out[at + i] = m[i, 0] * x + m[i, 1] * y + m[i, 2] * z


@njit(**_JIT)
def _slerp_into(packed, s, out):
    """The spherical linear interpolation of q0 and q1 of `packed` at the fraction `s`, on the
    short arc (4, not normalized after the sine form)."""
    dot = 0.0
    for i in range(4):
        dot += packed[2 + i] * packed[6 + i]
    sign = 1.0
    if dot < 0.0:
        sign, dot = -1.0, -dot
    if dot > _SLERP_LINEAR:
        for i in range(4):
            q0 = packed[2 + i]
            out[i] = q0 + s * (sign * packed[6 + i] - q0)
        size = math.sqrt(out[0] * out[0] + out[1] * out[1] + out[2] * out[2] + out[3] * out[3])
        for i in range(4):
            out[i] = out[i] / size
        return
    angle = math.acos(dot)
    a, b, c = math.sin((1 - s) * angle), math.sin(s * angle), math.sin(angle)
    for i in range(4):
        out[i] = (a * packed[2 + i] + b * (sign * packed[6 + i])) / c


@njit(**_JIT)
def _fraction(packed, t):
    """The fraction of the step at the time `t`, clamped to [0, 1]."""
    return min(max((t - packed[0]) / (packed[1] - packed[0]), 0.0), 1.0)


@njit(**_JIT)
def _point_into(packed, lever, t, out, rotation):
    """`point_motion` with the rotation (3, 3) at `t` written in `rotation`."""
    s = _fraction(packed, t)
    h = packed[1] - packed[0]
    nu = np.empty(6)
    for i in range(6):
        nu[i] = (1 - s) * packed[10 + i] + s * packed[16 + i]
    u, v, w, p, q, r = nu[0], nu[1], nu[2], nu[3], nu[4], nu[5]
    lx, ly, lz = lever[0], lever[1], lever[2]
    ax, ay, az = packed[28], packed[29], packed[30]
    alx = (packed[19] - packed[13]) / h
    aly = (packed[20] - packed[14]) / h
    alz = (packed[21] - packed[15]) / h
    tx, ty, tz = q * lz - r * ly, r * lx - p * lz, p * ly - q * lx  # w x r
    vx, vy, vz = u + tx, v + ty, w + tz
    out[9] = ax + (q * w - r * v) + (aly * lz - alz * ly) + (q * tz - r * ty)
    out[10] = ay + (r * u - p * w) + (alz * lx - alx * lz) + (r * tx - p * tz)
    out[11] = az + (p * v - q * u) + (alx * ly - aly * lx) + (p * ty - q * tx)
    # The NED velocities of the two ends (the spline tangents) and the spline at s.
    ends = np.empty((3, 3))
    tangents = np.empty(6)
    _rotation_into(packed[2:6], ends)
    _turn(ends, packed[10], packed[11], packed[12], tangents, 0)
    _rotation_into(packed[6:10], ends)
    _turn(ends, packed[16], packed[17], packed[18], tangents, 3)
    quaternion = np.empty(4)
    _slerp_into(packed, s, quaternion)
    _rotation_into(quaternion, rotation)
    s2, s3 = s * s, s * s * s
    c0, c1 = 2 * s3 - 3 * s2 + 1, (s3 - 2 * s2 + s) * h
    c2, c3 = -2 * s3 + 3 * s2, (s3 - s2) * h
    _turn(rotation, lx, ly, lz, out, 0)
    for i in range(3):
        out[i] = (c0 * packed[22 + i] + c1 * tangents[i] + c2 * packed[25 + i]
                  + c3 * tangents[3 + i]) + out[i]
    out[3], out[4], out[5] = vx, vy, vz
    _turn(rotation, vx, vy, vz, out, 6)
    for i in range(3):
        for j in range(3):
            out[12 + 3 * i + j] = rotation[i, j]
    out[21], out[22], out[23] = p, q, r


@njit(**_JIT)
def point_motion(packed, lever, t, out):
    """The motion of the point at `lever` (3, body axes from the body origin, m) at the time `t`
    (s) of the trajectory `packed` (34,), in `out` (24,): the NED position (3), the body velocity
    (3), the NED velocity (3), the inertial acceleration in body axes with no gravity (3), the
    rotation body to NED (9, row major), the body rates p q r (3). The time is clamped to the
    step."""
    _point_into(packed, lever, t, out, np.empty((3, 3)))


# The VN-300 --------------------------------------------------------------------------------------

@njit(**_JIT)
def _imu_error_row(draws, k, walk, sigma, root_dt, bias, out, at):
    """One instant of the errors of the gyro and the accelerometer: the bias walks first
    (`bias += walk sqrt(dt) draws[k, :6]`, in place), then `out[at:at + 6] = bias + sigma
    draws[k, 6:]`."""
    for i in range(6):
        bias[i] = bias[i] + draws[k, i] * (walk[i] * root_dt)
        out[at + i] = bias[i] + draws[k, 6 + i] * sigma[i]


@njit(**_JIT)
def imu_errors_into(draws, walk, sigma, dt, bias, out):
    """The errors of the gyro and the accelerometer (`vn300.ImuErrors`) at `len(draws)` instants
    `dt` apart, in `out` (K, 6): gyro (3), accelerometer (3). `draws` (K, 12) are unit normal
    draws: the walk (6), then the white noise (6). `walk` (6,) per sqrt(s), `sigma` (6,), `bias`
    (6,) changes in place."""
    root = math.sqrt(dt)
    row = np.empty(6)
    for k in range(draws.shape[0]):
        _imu_error_row(draws, k, walk, sigma, root, bias, row, 0)
        for i in range(6):
            out[k, i] = row[i]


@njit(**_JIT)
def _quaternion_into(m, out):
    """The unit quaternion (x y z w, scalar last, scalar >= 0) of the rotation matrix `m` (3, 3)
    (Shepperd: the largest of the four squares first, so no division by a small number)."""
    trace = m[0, 0] + m[1, 1] + m[2, 2]
    largest, best = 0, trace
    for i in range(3):
        if m[i, i] > best:
            largest, best = i + 1, m[i, i]
    wx, wy, wz = m[2, 1] - m[1, 2], m[0, 2] - m[2, 0], m[1, 0] - m[0, 1]
    xy, xz, yz = m[0, 1] + m[1, 0], m[0, 2] + m[2, 0], m[1, 2] + m[2, 1]
    if largest == 0:
        s = 2.0 * math.sqrt(1.0 + trace)
        w, x, y, z = 0.25 * s, wx / s, wy / s, wz / s
    elif largest == 1:
        s = 2.0 * math.sqrt(1.0 + 2.0 * m[0, 0] - trace)
        w, x, y, z = wx / s, 0.25 * s, xy / s, xz / s
    elif largest == 2:
        s = 2.0 * math.sqrt(1.0 + 2.0 * m[1, 1] - trace)
        w, x, y, z = wy / s, xy / s, 0.25 * s, yz / s
    else:
        s = 2.0 * math.sqrt(1.0 + 2.0 * m[2, 2] - trace)
        w, x, y, z = wz / s, xz / s, yz / s, 0.25 * s
    sign = -1.0 if w < 0.0 else 1.0
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    out[0], out[1] = sign * x / norm, sign * y / norm
    out[2], out[3] = sign * z / norm, sign * w / norm


@njit(**_JIT)
def quaternion_xyzw(m, out):
    """`_quaternion_into` for a caller in Python: the quaternion of `m` (3, 3) in `out` (4,)."""
    _quaternion_into(m, out)


@njit(**_JIT)
def _turned_into(e, q, out):
    """The quaternion (x y z w, scalar >= 0) of the rotation vector `e` (3,) after the rotation
    `q` (x y z w): the matrix `Exp(e) @ R(q)` (Hamilton product `p q`)."""
    angle = math.sqrt(e[0] * e[0] + e[1] * e[1] + e[2] * e[2])
    pw = math.cos(0.5 * angle)
    k = 0.5 if angle == 0.0 else math.sin(0.5 * angle) / angle
    px, py, pz = k * e[0], k * e[1], k * e[2]
    qx, qy, qz, qw = q[0], q[1], q[2], q[3]
    w = pw * qw - px * qx - py * qy - pz * qz
    x = pw * qx + qw * px + py * qz - pz * qy
    y = pw * qy + qw * py + pz * qx - px * qz
    z = pw * qz + qw * pz + px * qy - py * qx
    norm = (-1.0 if w < 0.0 else 1.0) / math.sqrt(w * w + x * x + y * y + z * z)
    out[0], out[1], out[2], out[3] = x * norm, y * norm, z * norm, w * norm


@njit(**_JIT)
def vn300_step(packed, lever, case_to_body, times, outputs, window, window_state, imu_walk,
               imu_sigma, imu_bias, errors, params, last, imu_draws, attitude_draws,
               velocity_draws, out):
    """The samples of one step of a VN-300 (`vn300` module docstring, "The read"), in `out`
    (K, 22), one row per output instant: the quaternion x y z w (4), `omega_rad` (3),
    `vel_ned_ms` (3), `vel_body_ms` (3), `linear_accel_ned_ms2` (3), `linear_accel_body_ms2`
    (3), the specific force with its errors (3).

    `packed` (34,) the trajectory; `lever` (3,) body axes; `case_to_body` (3, 3); `times` (T,)
    the internal instants to read, `outputs` (T,) int64, 1 for an output instant (K of them).
    The window: `window` (W, 6) the kept exact IMU quantities (rates 3, specific force 3, case
    axes) of the last W instants, `window_state` (2,) int64 the count kept and the next row.
    The errors: `imu_walk`, `imu_sigma` (6,), `imu_bias` (6,); `errors` (6,) the Gauss-Markov
    attitude error (rotation vector, NED) and velocity error (NED); `params` (9,) the attitude
    sigma (3) and time constant, the velocity sigma (3) and time constant, gravity (m/s^2);
    `last` (1,) the time of the last output, nan before the first. The draws are unit normal:
    `imu_draws` (K, 12), `attitude_draws` (K, 3), `velocity_draws` (K, 3). The arrays of the
    state change in place."""
    motion = np.empty(24)
    rotation = np.empty((3, 3))
    case_to_ned = np.empty((3, 3))
    estimate = np.empty((3, 3))
    exact = np.empty(6)
    mean = np.empty(6)
    imu = np.empty(6)
    seen = np.empty(4)
    quaternion = np.empty(4)
    velocity = np.empty(3)
    linear = np.empty(3)
    size = window.shape[0]
    gravity = params[8]
    k = 0
    for n in range(times.shape[0]):
        t = times[n]
        _point_into(packed, lever, t, motion, rotation)
        # The rates and the specific force (gravity in body axes is G times the third row of
        # the rotation) in case axes: the row vector times `case_to_body`.
        f0 = motion[9] - gravity * rotation[2, 0]
        f1 = motion[10] - gravity * rotation[2, 1]
        f2 = motion[11] - gravity * rotation[2, 2]
        for j in range(3):
            exact[j] = (motion[21] * case_to_body[0, j] + motion[22] * case_to_body[1, j]
                        + motion[23] * case_to_body[2, j])
            exact[3 + j] = (f0 * case_to_body[0, j] + f1 * case_to_body[1, j]
                            + f2 * case_to_body[2, j])
        row = window_state[1]
        for i in range(6):
            window[row, i] = exact[i]
        window_state[1] = (row + 1) % size
        window_state[0] = min(window_state[0] + 1, size)
        if outputs[n] == 0:
            continue
        # The mean of the window, the oldest first.
        count = window_state[0]
        first_row = (window_state[1] - count) % size
        for i in range(6):
            mean[i] = 0.0
        for m in range(count):
            r = (first_row + m) % size
            for i in range(6):
                mean[i] += window[r, i]
        for i in range(6):
            mean[i] = mean[i] / count
        dt = 0.0 if math.isnan(last[0]) else t - last[0]
        last[0] = t
        _imu_error_row(imu_draws, k, imu_walk, imu_sigma, math.sqrt(dt), imu_bias, imu, 0)
        phi_a = math.exp(-dt / params[3])
        phi_v = math.exp(-dt / params[7])
        root_a = math.sqrt(1.0 - phi_a * phi_a)
        root_v = math.sqrt(1.0 - phi_v * phi_v)
        for i in range(3):
            errors[i] = phi_a * errors[i] + params[i] * root_a * attitude_draws[k, i]
            errors[3 + i] = phi_v * errors[3 + i] + params[4 + i] * root_v * velocity_draws[k, i]
            velocity[i] = motion[6 + i] + errors[3 + i]
        # The INS output: each frame change uses the attitude with its error.
        for i in range(3):
            for j in range(3):
                case_to_ned[i, j] = (rotation[i, 0] * case_to_body[0, j]
                                     + rotation[i, 1] * case_to_body[1, j]
                                     + rotation[i, 2] * case_to_body[2, j])
        _quaternion_into(case_to_ned, seen)
        _turned_into(errors[0:3], seen, quaternion)
        _rotation_into(np.array((quaternion[3], quaternion[0], quaternion[1], quaternion[2])),
                       estimate)
        o = out[k]
        for i in range(4):
            o[i] = quaternion[i]
        for i in range(3):
            omega = mean[i] + imu[i]
            specific = mean[3 + i] + imu[3 + i]
            linear[i] = specific + gravity * estimate[2, i]
            o[4 + i] = omega
            o[7 + i] = velocity[i]
            o[16 + i] = linear[i]
            o[19 + i] = specific
        for i in range(3):
            o[10 + i] = (estimate[0, i] * velocity[0] + estimate[1, i] * velocity[1]
                         + estimate[2, i] * velocity[2])
        _turn(estimate, linear[0], linear[1], linear[2], o, 13)
        k += 1


# The A121 tracker --------------------------------------------------------------------------------

_MEASURED, _COASTING, _ACQUIRING = 0, 1, 2
"""The firmware statuses of the tracker (`element.Status` values 0, 1, 2)."""


@njit(**_JIT)
def _range_at(amp, i, start, step):
    """`peak_select_refine` and the range of point `i` of the float32 sweep `amp`: `start + (i +
    offset) * step` with the offset of the 3-point parabola, all float32 as the C code."""
    a0, a1, a2 = amp[i - 1], amp[i], amp[i + 1]
    den = np.float32(2.0) * a0 - np.float32(4.0) * a1 + np.float32(2.0) * a2
    offset = (a0 - a2) / den if den != np.float32(0.0) else np.float32(0.0)
    return start + (np.float32(i) + offset) * step


@njit(**_JIT)
def _track(amp, start, step, config, counts, xv, flags, acq, out):
    """One frame of the TRACK mode (`a121_tracker.a121_distance_process`) on the float32 sweep
    `amp` (N,), all values float32 as the C code: `start`, `step` float32; `config` (4,) float32:
    level, gate, alpha, beta; `counts` (3,) int64: max_coast, n_acq, skip. The state changes in
    place: `xv` (2,) float32 the range and the range change per frame, `flags` (3,) int64 the
    coast, locked (0 or 1) and the count of acquisition ranges, `acq` (64,) float32 the
    acquisition ranges. `out` (4,): the distance, the amplitude, the status (0 MEASURED,
    1 COASTING, 2 ACQUIRING), the selected point (-1 while coasting)."""
    n = amp.shape[0]
    skip = counts[2]
    imax = skip
    for i in range(skip + 1, n - skip):
        if amp[i] > amp[imax]:  # the first maximum, as `>` in the C loop
            imax = i
    if flags[1] == 0:
        z = _range_at(amp, imax, start, step)
        acq[flags[2]] = z
        flags[2] += 1
        if flags[2] >= counts[1]:
            taken = np.sort(acq[: flags[2]])
            xv[0] = taken[flags[2] // 2]
            xv[1] = np.float32(0.0)
            flags[0], flags[1], flags[2] = 0, 1, 0
        out[0], out[1], out[2], out[3] = z, amp[imax], _ACQUIRING, imax
        return
    threshold = config[0] * amp[imax]
    predicted = xv[0] + xv[1]
    best, best_z, best_d = -1, np.float32(0.0), np.float32(0.0)
    # The candidates: local maxima at or above the threshold, points 1 to N - 2 as in the C code;
    # the first nearest to the prediction, as `<` in the C loop.
    for i in range(1, n - 1):
        a = amp[i]
        if a >= threshold and a >= amp[i - 1] and a >= amp[i + 1]:
            z = _range_at(amp, i, start, step)
            d = abs(z - predicted)
            if best < 0 or d < best_d:
                best, best_z, best_d = i, z, d
    if best >= 0 and best_d <= config[1]:
        residual = best_z - predicted
        xv[0] = predicted + config[2] * residual
        xv[1] = xv[1] + config[3] * residual
        flags[0] = 0
        out[0], out[1], out[2], out[3] = best_z, amp[best], _MEASURED, best
        return
    xv[0] = predicted
    flags[0] += 1
    if flags[0] >= counts[0]:
        flags[1], flags[2] = 0, 0
    out[0], out[1], out[2], out[3] = predicted, 0.0, _COASTING, -1


@njit(**_JIT)
def track(amp, start, step, config, counts, xv, flags, acq, out):
    """`_track` for a caller in Python (`a121_tracker.a121_distance_process`)."""
    _track(amp, start, step, config, counts, xv, flags, acq, out)


# The echoes of a height radar --------------------------------------------------------------------

_NO_REASON, _BAD_INPUT, _HOUSING_UNDER_WATER, _POINTS_AWAY = 0, -1, 1, 2
_OUT_OF_RANGE, _NO_ECHO = 3, 4
"""The reason codes of `echo_set`, `radar_echoes` and `radar_frame` (the sensor modules map them
to their health kinds; -1: a pose that is not finite or a boresight of length 0)."""


@intrinsic
def _fma_intrinsic(typingctx, a, b, c):
    """`a * b + c` with one rounding (`llvm.fma.f64`; IEEE 754 fusedMultiplyAdd): the same bits
    on each CPU (one instruction where the CPU has it, else the libm `fma`)."""
    signature = types.float64(types.float64, types.float64, types.float64)

    def codegen(context, builder, sig, args):
        return builder.fma(*args)
    return signature, codegen


_fma = cast("Callable[[float, float, float], float]", _fma_intrinsic)
"""`_fma_intrinsic` with the type of its call in a kernel (for the type checker)."""


# The sine and cosine of the sea reads: Arm Optimized Routines v20.02, `math/v_sin.c` and
# `math/v_cos.c` (Arm Limited, contributed to LLVM in https://reviews.llvm.org/D75355; Apache-2.0
# WITH LLVM-exception), the same polynomial for both, its worst-case error stated there as
# 3.5 ulp ("abs error: 0x1.be222a58p-53 in [-pi/2, pi/2]"). The constants are those of the files,
# bit for bit (hexadecimal); the operations are those of the files in the same order, with the
# same fused multiply-adds, and the sign as a product by +1 or -1 in place of the sign bit.
_TRIG_POLY = tuple(float.fromhex(h) for h in (
    "-0x1.9f4a9c8b21dc9p-41", "0x1.60e88a10163f2p-33", "-0x1.ae6361b7254e7p-26",
    "0x1.71de382e8d62bp-19", "-0x1.a01a019aeb4ffp-13", "0x1.111111110b25ep-7",
    "-0x1.55555555554c3p-3"))
_C7, _C6, _C5, _C4, _C3, _C2, _C1 = _TRIG_POLY
_INV_PI = float.fromhex("0x1.45f306dc9c883p-2")
_HALF_PI = float.fromhex("0x1.921fb54442d18p+0")
_PI1 = float.fromhex("0x1.921fb54442d18p+1")
_PI2 = float.fromhex("0x1.1a62633145c06p-53")
_PI3 = float.fromhex("0x1.c1cd129024e09p-106")
_SHIFT = float.fromhex("0x1.8p52")
_TRIG_RANGE = float.fromhex("0x1p23")
"""Below this |x| the reduction of the files holds; at or above it (or nan) the files call the
scalar libm function, and so does `_cos_sin_row` (for the whole row)."""


@njit(**_JIT)
def _cos_sin_row(psi, c, s, with_sin):
    """`c = cos(psi)` and, when `with_sin`, `s = sin(psi)` (all (N,)). Each loop has no branch and
    no call, so LLVM makes it a SIMD loop (AVX2: 4 values per instruction). The error measured
    against the exact value (mpmath, 200 bits; sensors design 10.2): at most 3.3 ulp, 3.7e-16
    absolute, for |x| below 2^23. A row with a value at or above 2^23 rad (or not finite) is made
    again with the libm `cos` and `sin`."""
    n = psi.shape[0]
    bad = 0
    for j in range(n):
        r = abs(psi[j])
        bad |= not (r < _TRIG_RANGE)
        # m = rint((|x| + pi/2) / pi); cos x = (-1)^m sin(|x| - (m - 0.5) pi).
        m = _fma(_INV_PI, r + _HALF_PI, _SHIFT) - _SHIFT
        half = 0.5 * m
        sign = 1.0 - 4.0 * (half - math.floor(half))
        m -= 0.5
        r = _fma(-_PI1, m, r)
        r = _fma(-_PI2, m, r)
        r = _fma(-_PI3, m, r)
        r2 = r * r
        y = _fma(_C7, r2, _C6)
        y = _fma(y, r2, _C5)
        y = _fma(y, r2, _C4)
        y = _fma(y, r2, _C3)
        y = _fma(y, r2, _C2)
        y = _fma(y, r2, _C1)
        c[j] = _fma(y * r2, r, r) * sign
    if with_sin:
        for j in range(n):
            x = psi[j]
            r = abs(x)
            # m = rint(|x| / pi); sin x = sign(x) (-1)^m sin(|x| - m pi).
            m = _fma(_INV_PI, r, _SHIFT) - _SHIFT
            half = 0.5 * m
            sign = math.copysign(1.0, x) * (1.0 - 4.0 * (half - math.floor(half)))
            r = _fma(-_PI1, m, r)
            r = _fma(-_PI2, m, r)
            r = _fma(-_PI3, m, r)
            r2 = r * r
            y = _fma(_C7, r2, _C6)
            y = _fma(y, r2, _C5)
            y = _fma(y, r2, _C4)
            y = _fma(y, r2, _C3)
            y = _fma(y, r2, _C2)
            y = _fma(y, r2, _C1)
            s[j] = _fma(y * r2, r, r) * sign
    if bad:
        for j in range(n):
            c[j] = math.cos(psi[j])
            if with_sin:
                s[j] = math.sin(psi[j])


@njit(**_JIT)
def _sea_read(north, east, waves, timed, amplitude, slope_weight, psi, c, s, with_slope):
    """The sea height at (north, east) and, when `with_slope`, the two slope sums: `psi = (north
    kn + east ke) + timed` (`timed = phase - omega t`), `eta = sum a cos(psi)`, `sn = sum
    sin(psi) w_n`, `se = sum sin(psi) w_e`. Each sum in a fixed order: four part sums (part p
    takes the components j = p mod 4 below the largest multiple of 4, part 0 then the rest), then
    (p0 + p1) + (p2 + p3); four chains of additions in place of one, so that the sum does not
    wait for each addition. `psi`, `c`, `s` (N,) are work rows."""
    n = timed.shape[0]
    for j in range(n):
        psi[j] = (north * waves[0, j] + east * waves[1, j]) + timed[j]
    _cos_sin_row(psi, c, s, with_slope)
    e0, e1, e2, e3 = 0.0, 0.0, 0.0, 0.0
    q = n - n % 4
    for j in range(0, q, 4):
        e0 += amplitude[j] * c[j]
        e1 += amplitude[j + 1] * c[j + 1]
        e2 += amplitude[j + 2] * c[j + 2]
        e3 += amplitude[j + 3] * c[j + 3]
    for j in range(q, n):
        e0 += amplitude[j] * c[j]
    eta = (e0 + e1) + (e2 + e3)
    sn, se = 0.0, 0.0
    if with_slope:
        n0, n1, n2, n3 = 0.0, 0.0, 0.0, 0.0
        f0, f1, f2, f3 = 0.0, 0.0, 0.0, 0.0
        for j in range(0, q, 4):
            n0 += s[j] * slope_weight[j, 0]
            n1 += s[j + 1] * slope_weight[j + 1, 0]
            n2 += s[j + 2] * slope_weight[j + 2, 0]
            n3 += s[j + 3] * slope_weight[j + 3, 0]
            f0 += s[j] * slope_weight[j, 1]
            f1 += s[j + 1] * slope_weight[j + 1, 1]
            f2 += s[j + 2] * slope_weight[j + 2, 1]
            f3 += s[j + 3] * slope_weight[j + 3, 1]
        for j in range(q, n):
            n0 += s[j] * slope_weight[j, 0]
            f0 += s[j] * slope_weight[j, 1]
        sn, se = (n0 + n1) + (n2 + n3), (f0 + f1) + (f2 + f3)
    return eta, sn, se


@njit(**_JIT)
def _echo_set(origin, boresight, has_sea, waves, phase, omega, amplitude, slope_weight, t, cone,
              weights, params, ranges, amps, echo_weights):
    """The echoes of one frame (`radar_echoes` module docstring). `origin` (3,) NED; `boresight`
    (3,) NED, any length; the sea (`has_sea` 0: the calm water): `waves` (2, N) the wave vectors
    k cos chi and k sin chi, `phase`, `omega`, `amplitude` (N,), `slope_weight` (N, 2) the weights
    of the central differences of the slope (`Sea._slope_weight`); `t` the time; the footprint:
    `cone` (3, R), `weights` (R,); `params` (8,): the cosine of the largest angle from the
    vertical, the iterations, the hull strength, the hull factor, ECHO_MSS, REACH_TOLERANCE_M,
    the cosine floor, the north limit. The echoes go in `ranges`, `amps` and `echo_weights` (the
    weight of the ray; 1 for the hull echo), at most R + 1 each: the direct echoes in the order
    of the rays, then the hull echo. Returns (the reason code, the count of direct echoes); with
    a hull strength above 0 and the reason 0 the hull echo is at the index of that count."""
    ox, oy, oz = origin[0], origin[1], origin[2]
    bx, by, bz = boresight[0], boresight[1], boresight[2]
    length = math.sqrt(bx * bx + by * by + bz * bz)
    if not (math.isfinite(ox) and math.isfinite(oy) and math.isfinite(oz)
            and math.isfinite(length) and length > 0.0):
        return _BAD_INPUT, 0
    bx, by, bz = bx / length, by / length, bz / length
    # The rays: d_i = cos(th_i) b + sin(th_i) (cos(ph_i) e1 + sin(ph_i) e2) (cone (3, R)).
    rx, ry = (1.0, 0.0) if abs(bx) <= params[7] else (0.0, 1.0)
    dot = rx * bx + ry * by
    ex, ey, ez = rx - dot * bx, ry - dot * by, -dot * bz
    size = math.sqrt(ex * ex + ey * ey + ez * ez)
    ex, ey, ez = ex / size, ey / size, ez / size
    fx, fy, fz = by * ez - bz * ey, bz * ex - bx * ez, bx * ey - by * ex
    count = cone.shape[1]
    rays = np.empty((count, 3))
    ray_weights = np.empty(count)
    down = 0
    for i in range(count):
        c0, c1, c2 = cone[0, i], cone[1, i], cone[2, i]
        dz = c0 * bz + c1 * ez + c2 * fz
        if dz >= params[0]:
            rays[down, 0] = c0 * bx + c1 * ex + c2 * fx
            rays[down, 1] = c0 * by + c1 * ey + c2 * fy
            rays[down, 2] = dz
            ray_weights[down] = weights[i]
            down += 1
    rng = np.empty(down)
    cos_incidence = np.empty(down)
    reach = np.ones(down, dtype=np.bool_)
    if has_sea == 0:
        if oz >= 0.0:
            return _HOUSING_UNDER_WATER, 0
        for i in range(down):
            rng[i] = -oz / rays[i, 2]
            cos_incidence[i] = rays[i, 2]
    else:
        # The sea reads: the timed phases once, three work rows for all the reads of the frame.
        n = amplitude.shape[0]
        timed = np.empty(n)
        for j in range(n):
            timed[j] = phase[j] - omega[j] * t
        psi, cosines, sines = np.empty(n), np.empty(n), np.empty(n)
        if down == 0:
            eta0 = _sea_read(ox, oy, waves, timed, amplitude, slope_weight, psi, cosines,
                             sines, False)[0]
            if oz + eta0 >= 0.0:
                return _HOUSING_UNDER_WATER, 0
            return _POINTS_AWAY, 0
        # The fixed-point hits: each ray starts at the calm plane (at the origin when it is below
        # the plane); each update reads the sea at the hit and puts the hit on the ray where
        # z = -eta. The first update reads the origin too; the last reads the slope too.
        start = max(-oz, 0.0)
        for i in range(down):
            rng[i] = start / rays[i, 2]
        last = rng.copy()
        slope_n = np.zeros(down)
        slope_e = np.zeros(down)
        iterations = int(params[1])
        for k in range(iterations):
            if k == 0:
                eta0 = _sea_read(ox, oy, waves, timed, amplitude, slope_weight, psi, cosines,
                                 sines, False)[0]
                if oz + eta0 >= 0.0:
                    return _HOUSING_UNDER_WATER, 0
            final = k == iterations - 1
            for i in range(down):
                hn = rng[i] * rays[i, 0] + ox
                he = rng[i] * rays[i, 1] + oy
                eta, sn, se = _sea_read(hn, he, waves, timed, amplitude, slope_weight, psi,
                                        cosines, sines, final)
                if final:
                    slope_n[i], slope_e[i] = sn, se
                last[i] = rng[i]
                rng[i] = (-eta - oz) / rays[i, 2]
        for i in range(down):
            sn, se = slope_n[i], slope_e[i]
            reach[i] = abs(rng[i] - last[i]) <= params[5] and rng[i] > 0.0
            cos_incidence[i] = (rays[i, 0] * sn + rays[i, 1] * se + rays[i, 2]) / math.sqrt(
                1.0 + sn * sn + se * se)
    found = 0
    nearest = math.inf
    for i in range(down):
        if not reach[i]:
            continue
        # The amplitude law (origin a212sim): sec(th)^2 exp(-tan(th)^2 / (2 ECHO_MSS)).
        c = min(max(cos_incidence[i], params[6]), 1.0)
        c2 = c * c
        amplitude_i = math.exp(-(1.0 - c2) / c2 / (2.0 * params[4])) / c2
        ranges[found] = rng[i]
        amps[found] = amplitude_i
        echo_weights[found] = ray_weights[i]
        nearest = min(nearest, rng[i])
        found += 1
    if found == 0:
        return _POINTS_AWAY, 0
    if params[2] > 0.0:
        ranges[found] = params[3] * nearest
        amps[found] = params[2]
        echo_weights[found] = 1.0
    return _NO_REASON, found


@njit(**_JIT)
def echo_set(origin, boresight, has_sea, waves, phase, omega, amplitude, slope_weight, t, cone,
             weights, params, ranges, amps, echo_weights):
    """`_echo_set` for a caller in Python (`radar_echoes.echoes_of`)."""
    return _echo_set(origin, boresight, has_sea, waves, phase, omega, amplitude, slope_weight, t,
                     cone, weights, params, ranges, amps, echo_weights)


# The A121 frame ----------------------------------------------------------------------------------

@njit(**_JIT)
def radar_frame(packed, lever, boresight, t, has_sea, waves, phase, omega, amplitude,
                slope_weight, cone, weights, echo_params, grid, sweep_params, ranges, amps,
                echo_weights, clean):
    """The first part of one A121 frame read at `t` (`a121` module docstring, items 2 to 4): the
    pose of the radar on the trajectory `packed`, the echoes (`_echo_set`; `boresight` (3,) body
    axes, unit), the window check and the sweep with no noise in `clean` (P,) on the range grid
    `grid` (P,): `sqrt(sum_j w_j a_j^2 exp(-((r - R_j) / width)^2))` (w_j the weight, a_j the
    amplitude of echo j), the plain sum over the echoes in their order. `sweep_params` (4,): the
    start and the end of the window, the echo width, the noise floor. Returns (the reason code,
    the count of echoes with the hull echo)."""
    motion = np.empty(24)
    rotation = np.empty((3, 3))
    _point_into(packed, lever, t, motion, rotation)
    pointing = np.empty(3)
    _turn(rotation, boresight[0], boresight[1], boresight[2], pointing, 0)
    reason, direct = _echo_set(motion[0:3], pointing, has_sea, waves, phase, omega, amplitude,
                               slope_weight, t, cone, weights, echo_params, ranges, amps,
                               echo_weights)
    if reason != _NO_REASON:
        return reason, 0
    nearest = math.inf
    for j in range(direct):
        nearest = min(nearest, ranges[j])
    if not sweep_params[0] <= nearest <= sweep_params[1]:
        return _OUT_OF_RANGE, 0
    total = direct + 1 if echo_params[2] > 0.0 else direct
    width = sweep_params[2]
    largest = -math.inf
    for i in range(grid.shape[0]):
        power = 0.0
        for j in range(total):
            z = (grid[i] - ranges[j]) / width
            power += echo_weights[j] * amps[j] * amps[j] * math.exp(-z * z)
        clean[i] = math.sqrt(power)
        largest = max(largest, clean[i])
    if largest < sweep_params[3]:
        return _NO_ECHO, 0
    return _NO_REASON, total


@njit(**_JIT)
def radar_measure(clean, draws, range_noise, ranges, total, hull, params, config, counts, xv,
                  flags, acq, out):
    """The second part of one valid A121 frame (`a121` module docstring, items 4 to 6): the
    sweep with its noise `|clean + draws[0] + i draws[1]|` (`draws` (2, P), the noise of the
    floor), the tracker (`_track`, float32), the value and the flags. `ranges` holds the `total`
    echoes of `radar_frame`, the hull echo last when `hull` is 1. `params` (5,): start_m,
    step_m, range_bias_m, saturation_amplitude, echo_width_m. `out` (5,): the distance (the
    tracker distance plus the bias and `range_noise` unless COASTING), the amplitude, the status,
    saturated (0 or 1), locked on the hull echo (0 or 1)."""
    count = clean.shape[0]
    sweep = np.empty(count, dtype=np.float32)
    largest = -math.inf
    for i in range(count):
        value = math.hypot(clean[i] + draws[0, i], draws[1, i])
        largest = max(largest, value)
        sweep[i] = np.float32(value)
    result = np.empty(4)
    _track(sweep, np.float32(params[0]), np.float32(params[1]), config, counts, xv, flags, acq,
           result)
    distance, status, index = result[0], int(result[2]), int(result[3])
    out[0] = distance if status == _COASTING else distance + (params[2] + range_noise)
    out[1] = result[1]
    out[2] = status
    out[3] = 1.0 if largest > params[3] else 0.0
    # The lock on the hull echo (a truth check): the echo nearest to the range of the selected
    # peak (the first nearest) is the hull echo and is inside one echo width of it.
    out[4] = 0.0
    if status == _MEASURED and index >= 0 and hull == 1:
        near, gap = 0, abs(ranges[0] - distance)
        for j in range(1, total):
            d = abs(ranges[j] - distance)
            if d < gap:
                near, gap = j, d
        if near == total - 1 and gap <= params[4]:
            out[4] = 1.0
