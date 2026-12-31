"""The compiled kernels of the host (Numba; sensors design 10.2): the sensors, the sums over the
components of a sea and the clip of a loft by the water. All of them are in this one file: the
disk cache of Numba sees only the file of a function, so a kernel that called a kernel of another
file could keep old machine code of it.

- `sea_heights`, `sea_velocities`, `sea_line`, `nearest_water`: the height, the slope and the
  water velocity of a sea (`sea.sea.Sea`), and the water that is nearest to a point (the A212
  radar).
- `clip_volume`: the volume of a loft below a plane (`mesh.loft.LoftClip.wet`); `wet_loft`: the
  same for a loft that moved with its frame (`sim.statics.wet_load`).
- `plane_fit`: the plane of the water under the craft (`sea.frame.fit_plane`).
- `strut_waterline`, `pod_side`: the section of a strut at the water and the side load of a pod
  (`sim.appendages`).
- `hull_waves`: the waves that the hulls make (`hull.radiation`);
- `hull_load`, `hull_immersion`: the load of one hull over one step (`hull.forces`), with its
  factors `pile_up` and `side_drag_coefficient`.
- `hinge_moments`: the moment of each flap from the section tables
  (`solver.hinge.flap_section_moments`).
- `panel_flow`, `panel_potential`: the velocity and the potential of flat source panels
  (`solver.bodies`).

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

The other modules import this module inside their functions (`import numba` costs about 160 ms;
`import hydrosandbox` does not import it).

No number with a source in another file is written here: the constants (gravity, the limits of
the echoes) come in as arguments, so that the disk cache, which sees only this file, cannot keep
an old value. The constants of the sea sine and cosine (`_cos_sin_row`) and of the hull load
(`hull_load`) have their source here.

The trajectory array `packed` (34,): t0, t1, q0 (4, scalar first, body to NED), q1 (4), nu0 (6:
u v w p q r), nu1 (6), p0 (3, NED), p1 (3), the acceleration of the step a_n (6).
"""

import math
from collections.abc import Callable
from typing import cast

import numpy as np
from numba import njit, types
from numba.extending import intrinsic

__all__ = ["clip_volume", "echo_set", "hinge_moments", "hull_immersion", "hull_load",
           "hull_waves",
           "imu_errors_into", "nearest_water", "panel_flow", "panel_potential", "pile_up",
           "plane_fit", "pod_side", "point_motion", "quaternion_xyzw",
           "radar_frame", "radar_measure", "sea_heights", "sea_line", "sea_velocities",
           "side_drag_coefficient", "strut_waterline", "track", "vn300_step", "wave_read",
           "wet_loft"]

def _jit(function):
    """Compile with the settings of this module: no fast-math, NumPy error model, disk cache."""
    return njit(cache=True, nogil=True, fastmath=False, error_model="numpy",
                boundscheck=False)(function)

_SLERP_LINEAR = 1.0 - 1e-12
"""Above this dot product of the two quaternions the slerp is linear (then normalized)."""


@_jit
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


@_jit
def _turn(m, x, y, z, out, at):
    """`out[at:at + 3] = m @ (x, y, z)`, each row the plain sum from column 0."""
    for i in range(3):
        out[at + i] = m[i, 0] * x + m[i, 1] * y + m[i, 2] * z


@_jit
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


@_jit
def _fraction(packed, t):
    """The fraction of the step at the time `t`, clamped to [0, 1]."""
    return min(max((t - packed[0]) / (packed[1] - packed[0]), 0.0), 1.0)


@_jit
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


@_jit
def point_motion(packed, lever, t, out):
    """The motion of the point at `lever` (3, body axes from the body origin, m) at the time `t`
    (s) of the trajectory `packed` (34,), in `out` (24,): the NED position (3), the body velocity
    (3), the NED velocity (3), the inertial acceleration in body axes with no gravity (3), the
    rotation body to NED (9, row major), the body rates p q r (3). The time is clamped to the
    step."""
    _point_into(packed, lever, t, out, np.empty((3, 3)))


# The VN-300 --------------------------------------------------------------------------------------

@_jit
def _imu_error_row(draws, k, walk, sigma, root_dt, bias, out, at):
    """One instant of the errors of the gyro and the accelerometer: the bias walks first
    (`bias += walk sqrt(dt) draws[k, :6]`, in place), then `out[at:at + 6] = bias + sigma
    draws[k, 6:]`."""
    for i in range(6):
        bias[i] = bias[i] + draws[k, i] * (walk[i] * root_dt)
        out[at + i] = bias[i] + draws[k, 6 + i] * sigma[i]


@_jit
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


@_jit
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


@_jit
def quaternion_xyzw(m, out):
    """`_quaternion_into` for a caller in Python: the quaternion of `m` (3, 3) in `out` (4,)."""
    _quaternion_into(m, out)


@_jit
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


@_jit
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


@_jit
def _range_at(amp, i, start, step):
    """`peak_select_refine` and the range of point `i` of the float32 sweep `amp`: `start + (i +
    offset) * step` with the offset of the 3-point parabola, all float32 as the C code."""
    a0, a1, a2 = amp[i - 1], amp[i], amp[i + 1]
    den = np.float32(2.0) * a0 - np.float32(4.0) * a1 + np.float32(2.0) * a2
    offset = (a0 - a2) / den if den != np.float32(0.0) else np.float32(0.0)
    return start + (np.float32(i) + offset) * step


@_jit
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


@_jit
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


@_jit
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


@_jit
def _height_sum(amplitude, c):
    """`sum a cos(psi)` in the order of `_sea_read`; `c` = `cos(psi)`."""
    n = amplitude.shape[0]
    e0, e1, e2, e3 = 0.0, 0.0, 0.0, 0.0
    q = n - n % 4
    for j in range(0, q, 4):
        e0 += amplitude[j] * c[j]
        e1 += amplitude[j + 1] * c[j + 1]
        e2 += amplitude[j + 2] * c[j + 2]
        e3 += amplitude[j + 3] * c[j + 3]
    for j in range(q, n):
        e0 += amplitude[j] * c[j]
    return (e0 + e1) + (e2 + e3)


@_jit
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
    eta = _height_sum(amplitude, c)
    q = n - n % 4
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


@_jit
def sea_heights(points, time_s, waves, phase, omega, amplitude, slope_weight, with_slope, height,
                slope):
    """The sea height at the `points` (P, 2) (north, east) at `time_s` in `height` (P,) and, when
    `with_slope`, the slope sums of `_sea_read` in `slope` (P, 2). `waves` (2, N): the wave
    vectors; `phase`, `omega`, `amplitude` (N,); `slope_weight` (N, 2)."""
    n = amplitude.shape[0]
    timed, psi, c, s = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    for j in range(n):
        timed[j] = phase[j] - omega[j] * time_s
    for i in range(points.shape[0]):
        eta, north, east = _sea_read(points[i, 0], points[i, 1], waves, timed, amplitude,
                                     slope_weight, psi, c, s, with_slope)
        height[i] = eta
        if with_slope:
            slope[i, 0], slope[i, 1] = north, east


@_jit
def _velocity_read(north, east, depth, waves, timed, still, k, cos_chi, sin_chi, speed, psi, c, s):
    """The water velocity (north, east, down) at (north, east) and the depth `depth` (>= 0): with
    `v = a w exp(-k depth)`, `sum v cos(psi) cos chi`, `sum v cos(psi) sin chi` and `-sum v
    sin(psi)`; `timed = phase - omega t` and `still = a w` (N,). The order of each sum is that of
    `_sea_read`. At the depth 0 there is no decay to compute (it is 1). `speed`, `psi`, `c`, `s`
    (N,) are work rows."""
    n = timed.shape[0]
    for j in range(n):
        psi[j] = (north * waves[0, j] + east * waves[1, j]) + timed[j]
    _cos_sin_row(psi, c, s, True)
    if depth == 0.0:
        for j in range(n):
            speed[j] = still[j]
    else:
        for j in range(n):
            speed[j] = still[j] * math.exp(-k[j] * depth)
    return _velocity_sums(speed, c, s, cos_chi, sin_chi)


@_jit
def _velocity_sums(speed, c, s, cos_chi, sin_chi):
    """The three sums of `_velocity_read`; `c` = `cos(psi)`, `s` = `sin(psi)`."""
    n = speed.shape[0]
    x0, x1, x2, x3 = 0.0, 0.0, 0.0, 0.0
    y0, y1, y2, y3 = 0.0, 0.0, 0.0, 0.0
    z0, z1, z2, z3 = 0.0, 0.0, 0.0, 0.0
    q = n - n % 4
    for j in range(0, q, 4):
        h0, h1 = speed[j] * c[j], speed[j + 1] * c[j + 1]
        h2, h3 = speed[j + 2] * c[j + 2], speed[j + 3] * c[j + 3]
        x0 += h0 * cos_chi[j]
        x1 += h1 * cos_chi[j + 1]
        x2 += h2 * cos_chi[j + 2]
        x3 += h3 * cos_chi[j + 3]
        y0 += h0 * sin_chi[j]
        y1 += h1 * sin_chi[j + 1]
        y2 += h2 * sin_chi[j + 2]
        y3 += h3 * sin_chi[j + 3]
        z0 += speed[j] * s[j]
        z1 += speed[j + 1] * s[j + 1]
        z2 += speed[j + 2] * s[j + 2]
        z3 += speed[j + 3] * s[j + 3]
    for j in range(q, n):
        h0 = speed[j] * c[j]
        x0 += h0 * cos_chi[j]
        y0 += h0 * sin_chi[j]
        z0 += speed[j] * s[j]
    return (x0 + x1) + (x2 + x3), (y0 + y1) + (y2 + y3), -((z0 + z1) + (z2 + z3))


@_jit
def sea_velocities(points, depth, time_s, waves, k, cos_chi, sin_chi, phase, omega, amplitude,
                   out):
    """The water velocity (north, east, down) of the sea (`_velocity_read`) at the `points` (P, 2)
    and the depths `depth` (P,) (>= 0) at `time_s`, in `out` (P, 3)."""
    n = amplitude.shape[0]
    timed, still, speed = np.empty(n), np.empty(n), np.empty(n)
    psi, c, s = np.empty(n), np.empty(n), np.empty(n)
    for j in range(n):
        timed[j] = phase[j] - omega[j] * time_s
        still[j] = amplitude[j] * omega[j]
    for i in range(points.shape[0]):
        out[i, 0], out[i, 1], out[i, 2] = _velocity_read(
            points[i, 0], points[i, 1], depth[i], waves, timed, still, k, cos_chi, sin_chi, speed,
            psi, c, s)


@_jit
def sea_line(start, step, time_s, waves, cos_chi, sin_chi, phase, omega, amplitude, height, out):
    """The height of the sea in `height` (P,) and the velocity of the water at its surface in `out`
    (P, 3) at `time_s`, at the points `start + i step` (2,) (north, east) of a line. The sums are
    those of `sea_heights` and of `sea_velocities` at the depth 0. The phase of each component goes
    on by the same angle from one point to the next, so its cosine and sine come from those of
    the point before by the formulas of the sum of two angles: a sine and a cosine for each
    component at the first point and for the step only. The rounding grows with the number of the
    point (some 1e-16 a point)."""
    n = amplitude.shape[0]
    still, psi, turn = np.empty(n), np.empty(n), np.empty(n)
    c, s, ct, st = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
    for j in range(n):
        still[j] = amplitude[j] * omega[j]
        psi[j] = ((start[0] * waves[0, j] + start[1] * waves[1, j])
                  + (phase[j] - omega[j] * time_s))
        turn[j] = step[0] * waves[0, j] + step[1] * waves[1, j]
    _cos_sin_row(psi, c, s, True)
    _cos_sin_row(turn, ct, st, True)
    for i in range(height.shape[0]):
        height[i] = _height_sum(amplitude, c)
        out[i, 0], out[i, 1], out[i, 2] = _velocity_sums(still, c, s, cos_chi, sin_chi)
        for j in range(n):
            before = c[j]
            c[j] = before * ct[j] - s[j] * st[j]
            s[j] = s[j] * ct[j] + before * st[j]


@_jit
def nearest_water(place, time_s, iterations, waves, k, cos_chi, sin_chi, phase, omega, amplitude,
                  slope_weight, out):
    """The water that is nearest to the point `place` (3,) NED at `time_s`: the foot of the point
    on the tangent plane of the surface, made `iterations` times from the water below the point.
    `out` (6,) gets the gap between the point and the tangent plane along the vertical, the slope
    of the plane (north, east) and the water velocity (NED) at the foot. Returns False (and no
    value) when the point is not above the water."""
    n = amplitude.shape[0]
    timed, still, speed = np.empty(n), np.empty(n), np.empty(n)
    psi, c, s = np.empty(n), np.empty(n), np.empty(n)
    for j in range(n):
        timed[j] = phase[j] - omega[j] * time_s
        still[j] = amplitude[j] * omega[j]
    north, east, height = place[0], place[1], -place[2]
    gap, slope_n, slope_e = height, 0.0, 0.0
    for i in range(iterations):
        level, slope_n, slope_e = _sea_read(north, east, waves, timed, amplitude, slope_weight,
                                            psi, c, s, True)
        if i == 0 and height <= level:
            return False
        gap = height - level - (slope_n * (place[0] - north) + slope_e * (place[1] - east))
        share = gap / (1.0 + (slope_n * slope_n + slope_e * slope_e))
        north, east = place[0] + share * slope_n, place[1] + share * slope_e
    out[0], out[1], out[2] = gap, slope_n, slope_e
    out[3], out[4], out[5] = _velocity_read(north, east, 0.0, waves, timed, still, k, cos_chi,
                                            sin_chi, speed, psi, c, s)
    return True


# The clip of a loft by the water -----------------------------------------------------------------

@_jit
def _tetrahedron(a, b, c, o, sums):
    """Adds the tetrahedron from `o` (3,) to the triangle `a`, `b`, `c` (3,) to `sums` (4,): its
    volume, then its volume times `a + b + c`."""
    ax, ay, az = a[0] - o[0], a[1] - o[1], a[2] - o[2]
    bx, by, bz = b[0] - o[0], b[1] - o[1], b[2] - o[2]
    cx, cy, cz = c[0] - o[0], c[1] - o[1], c[2] - o[2]
    volume = (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6.0
    sums[0] += volume
    for i in range(3):
        sums[1 + i] += volume * (a[i] + b[i] + c[i])


@_jit
def clip_volume(points, triangles, det, normal, corners, mean, z0_m, down, centroid):
    """The volume of a closed surface below the plane of the depth `z0_m + down . x`
    (`mesh.loft.LoftClip.wet`, with the tables of `LoftClip`), and its centroid in `centroid`
    (3,). Returns (the state, the volume): the state 1 when each point is in the water and -1 when
    no point is (the volume is then not computed), else 0. A volume of 0 or less gives (0, 0.0)
    and the centroid `mean`."""
    count = points.shape[0]
    depth = np.empty(count)
    wet = 0
    for i in range(count):
        depth[i] = z0_m + (points[i, 0] * down[0] + points[i, 1] * down[1]
                           + points[i, 2] * down[2])
        wet += depth[i] > 0.0
    if wet == count:
        return 1, 0.0
    if wet == 0:
        return -1, 0.0
    size = down[0] * down[0] + down[1] * down[1] + down[2] * down[2]
    o = np.empty(3)
    for i in range(3):
        o[i] = -z0_m * down[i] / size - mean[i]
    sums = np.zeros(4)
    p = np.empty((3, 3))
    ab, ca = np.empty(3), np.empty(3)
    for t in range(triangles.shape[0]):
        under = 0
        for k in range(3):
            under += depth[triangles[t, k]] > 0.0
        if under == 0:
            continue
        if under == 3:
            volume = (det[t] - (normal[t, 0] * o[0] + normal[t, 1] * o[1]
                                + normal[t, 2] * o[2])) / 6.0
            sums[0] += volume
            for i in range(3):
                sums[1 + i] += volume * corners[t, i]
            continue
        # Turn the triangle (same orientation) so that its odd corner `a` is first: the wet
        # corner of a triangle with one wet corner, the dry corner of one with two.
        first = 0
        for k in range(3):
            if (depth[triangles[t, k]] > 0.0) == (under == 1):
                first = k
        d = (depth[triangles[t, first]], depth[triangles[t, (first + 1) % 3]],
             depth[triangles[t, (first + 2) % 3]])
        for k in range(3):
            node = triangles[t, (first + k) % 3]
            for i in range(3):
                p[k, i] = points[node, i] - mean[i]
        for i in range(3):  # the points of depth 0 on the edges a-b and c-a
            ab[i] = p[0, i] + d[0] / (d[0] - d[1]) * (p[1, i] - p[0, i])
            ca[i] = p[2, i] + d[2] / (d[2] - d[0]) * (p[0, i] - p[2, i])
        if under == 1:
            _tetrahedron(p[0], ab, ca, o, sums)
        else:
            _tetrahedron(ab, p[1], p[2], o, sums)
            _tetrahedron(ab, p[2], ca, o, sums)
    total = sums[0]
    if total <= 0.0:
        for i in range(3):
            centroid[i] = mean[i]
        return 0, 0.0
    # The centroid of a tetrahedron is `(o + corners) / 4`.
    for i in range(3):
        centroid[i] = mean[i] + (o[i] * total + sums[1 + i]) / (4.0 * total)
    return 0, total


@_jit
def wet_loft(points, triangles, det, normal, corners, mean, z0_m, down, rotation, position,
             rest_volume, rest_at, place):
    """The volume of a loft that moved with `x -> rotation x + position`, below the plane of the
    depth `z0_m + down . x`, and its centroid after the motion in `place` (3,)
    (`sim.statics.wet_load`; the tables are those of `mesh.loft.LoftClip`). A loft with each point
    in the water gives `rest_volume` at `rest_at`; one with no point in the water gives 0.0 at
    `rest_at`."""
    local, at = np.empty(3), np.empty(3)
    depth = z0_m
    for i in range(3):
        depth += down[i] * position[i]
        local[i] = (rotation[0, i] * down[0] + rotation[1, i] * down[1]
                    + rotation[2, i] * down[2])
    state, volume = clip_volume(points, triangles, det, normal, corners, mean, depth, local, at)
    if state != 0:
        volume = rest_volume if state == 1 else 0.0
        for i in range(3):
            at[i] = rest_at[i]
    _turn(rotation, at[0], at[1], at[2], place, 0)
    for i in range(3):
        place[i] += position[i]
    return volume


@_jit
def plane_fit(points, weight, height, rotation, position, out):
    """The plane through the heights `height` (P,) of the water (positive up) at the body points
    `points` (P, 3) by weighted least squares (`sea.frame.fit_plane`), for the pose `rotation`
    (body to NED) and `position` (NED). `out` (5,): the depth of the body origin below the plane,
    the unit normal in body axes (into the water) and the largest distance of the heights from
    the plane. Returns False, with nothing in `out`, when the points do not fix the slope well
    (the determinant of the normal equations is below 1e-8 of the square of their trace)."""
    count = points.shape[0]
    place = np.empty((count, 3))
    total = north = east = level = 0.0
    for p in range(count):
        _turn(rotation, points[p, 0], points[p, 1], points[p, 2], place[p], 0)
        place[p, 0] += position[0]
        place[p, 1] += position[1]
        total += weight[p]
        north += weight[p] * place[p, 0]
        east += weight[p] * place[p, 1]
        level += weight[p] * height[p]
    north, east, level = north / total, east / total, level / total
    nn = ne = ee = hn = he = 0.0
    for p in range(count):
        n, e, h = place[p, 0] - north, place[p, 1] - east, height[p] - level
        nn += weight[p] * n * n
        ne += weight[p] * n * e
        ee += weight[p] * e * e
        hn += weight[p] * h * n
        he += weight[p] * h * e
    det = nn * ee - ne * ne
    if not det > 1e-8 * (nn + ee) * (nn + ee):
        return False
    slope_n, slope_e = (ee * hn - ne * he) / det, (nn * he - ne * hn) / det
    miss = 0.0
    for p in range(count):
        miss = max(miss, abs(level + slope_n * (place[p, 0] - north)
                             + slope_e * (place[p, 1] - east) - height[p]))
    size = math.sqrt(1.0 + slope_n * slope_n + slope_e * slope_e)
    a, b, c = slope_n / size, slope_e / size, 1.0 / size
    out[0] = a * (position[0] - north) + b * (position[1] - east) + c * (position[2] + level)
    for i in range(3):
        out[1 + i] = rotation[0, i] * a + rotation[1, i] * b + rotation[2, i] * c
    out[4] = miss
    return True


@_jit
def strut_waterline(points, chord, thickness, eta, rotation, position, z0_m, down, out):
    """The section of a strut at the plane of the depth `z0_m + down . x`
    (`sim.appendages.waterline_of`, which has the rule of the search): `out` (6,) is the place of
    the middle of the chord after the motion `x -> rotation x + position`, the chord, the thickness
    and `eta`. Returns False, with nothing in `out`, when the plane does not cross the strut."""
    count = points.shape[0]
    place, depth = np.empty((count, 3)), np.empty(count)
    for i in range(count):
        _turn(rotation, points[i, 0], points[i, 1], points[i, 2], place[i], 0)
        depth[i] = z0_m
        for k in range(3):
            place[i, k] += position[k]
            depth[i] += place[i, k] * down[k]
    first = depth[0] > 0.0
    if first == (depth[count - 1] > 0.0):
        return False
    change = 1
    while (depth[change] > 0.0) == first:
        change += 1
    a, b = (change - 1, change) if first else (change, change - 1)  # the wet one, the dry one
    f = depth[a] / (depth[a] - depth[b])
    for k in range(3):
        out[k] = place[a, k] + f * (place[b, k] - place[a, k])
    out[3] = chord[a] + f * (chord[b] - chord[a])
    out[4] = thickness[a] + f * (thickness[b] - thickness[a])
    out[5] = eta[a] + f * (eta[b] - eta[a])
    return True


@_jit
def _cross_into(ax, ay, az, bx, by, bz, out, at):
    """`out[at:at + 3] += a x b`."""
    out[at] += ay * bz - az * by
    out[at + 1] += az * bx - ax * bz
    out[at + 2] += ax * by - ay * bx


@_jit
def pod_side(middle, radius, share, own, at, drag, has_plane, z0_m, down, rotation, position, nu,
             density, wrench, added):
    """The wrench (6,) of a pod in an oblique flow, in `wrench`, and the added mass (6, 6) of its
    wet part, in `added`, both about the body origin (`sim.appendages`, module docstring, has the
    equations and their sources). `middle`, `radius`, `share`: the slices (`solver.bodies.Slices`);
    `own` (6, 6): the added mass about the point `at` for a density of 1; `drag`: the cross-flow
    drag for each m^2 of side area over the dynamic pressure, times the length of a slice and the
    density; `nu` (6,): the body velocity relative to the water. The wet part of a slice is that of
    `Slices.wet`; `has_plane` False: wet in full."""
    wrench[:] = 0.0
    added[:, :] = 0.0
    count = middle.shape[0]
    place, wet = np.empty((count, 3)), np.ones(count)
    part = 0.0
    for i in range(count):
        _turn(rotation, middle[i, 0], middle[i, 1], middle[i, 2], place[i], 0)
        depth = z0_m
        for k in range(3):
            place[i, k] += position[k]
            depth += place[i, k] * down[k]
        if has_plane:
            s = min(max(depth / radius[i], -1.0), 1.0)
            wet[i] = 0.5 + (math.asin(s) + s * math.sqrt(1.0 - s * s)) / math.pi
        part += wet[i] * share[i]
    if part == 0.0:
        return
    c = np.empty(3)
    _turn(rotation, at[0], at[1], at[2], c, 0)
    x, y, z = c[0] + position[0], c[1] + position[1], c[2] + position[2]
    # The velocity of the centre and the turn rate in pod axes, from `nu`.
    to_pod = np.zeros((6, 6))
    for i in range(3):
        r0, r1, r2 = rotation[0, i], rotation[1, i], rotation[2, i]
        to_pod[i, 0] = to_pod[3 + i, 3] = r0
        to_pod[i, 1] = to_pod[3 + i, 4] = r1
        to_pod[i, 2] = to_pod[3 + i, 5] = r2
        to_pod[i, 3] = r2 * y - r1 * z
        to_pod[i, 4] = r0 * z - r2 * x
        to_pod[i, 5] = r1 * x - r0 * y
    half = np.zeros((6, 6))
    for i in range(6):
        for k in range(6):
            for j in range(6):
                half[i, j] += own[i, k] * to_pod[k, j]
    for k in range(6):
        for i in range(6):
            for j in range(6):
                added[i, j] += to_pod[k, i] * half[k, j]
    momentum = np.zeros(6)
    for i in range(6):
        for j in range(6):
            added[i, j] *= density * part
            momentum[i] += added[i, j] * nu[j]
    px, py, pz = momentum[0], momentum[1], momentum[2]
    _cross_into(px, py, pz, nu[3], nu[4], nu[5], wrench, 0)
    _cross_into(momentum[3], momentum[4], momentum[5], nu[3], nu[4], nu[5], wrench, 3)
    _cross_into(px, py, pz, nu[0], nu[1], nu[2], wrench, 3)
    ax, ay, az = rotation[0, 0], rotation[1, 0], rotation[2, 0]
    for i in range(count):
        x, y, z = place[i, 0], place[i, 1], place[i, 2]
        u = -(nu[0] + nu[4] * z - nu[5] * y)
        v = -(nu[1] + nu[5] * x - nu[3] * z)
        w = -(nu[2] + nu[3] * y - nu[4] * x)
        along = u * ax + v * ay + w * az
        u, v, w = u - along * ax, v - along * ay, w - along * az
        size = drag * radius[i] * wet[i] * math.sqrt(u * u + v * v + w * w)
        fx, fy, fz = size * u, size * v, size * w
        wrench[0] += fx
        wrench[1] += fy
        wrench[2] += fz
        _cross_into(x, y, z, fx, fy, fz, wrench, 3)


# The load of a hull over one step (`hydrosandbox.hull.forces` has the equations and their sources).

_RE_LEAST = 1e4  # the ITTC line has a pole at 100; below this the friction is some mN
_CD_TERMS = (2.4805e-7, -3.647e-5, 1.9058e-3, -4.4173e-2, 4.3146e-1, 7.3386e-2)
_CD_START = 0.351  # no separation before this s (`faltinsen2005` section 10.6.2)
_CD_LAST = 25.0  # the polynomial is flat here (1.21) and falls without a cause above 30
_TAN_LAST = math.tan(math.radians(15.0))  # the last trim of `savitsky1964` eq. 15
HULL_AREA, HULL_SIDEWAYS, HULL_DOWN, HULL_GIRTH, HULL_SIDE, HULL_BEAM, HULL_ADDED = range(7)
"""The columns of the table of `hull_load`: the wet area (m2), its centroid (across and into the
water, m), the wet girth, the wet depth of the side, the full water line beam (m), and the first of
the nine values of the added mass (3, 3)."""


@_jit
def pile_up(immersion_m, beam_m):
    """`C_pu = pi/2 - beta (1 - 2/pi)`, `beta = atan(immersion / half beam)` (`garme2005` eq. 13);
    1 for a dry station."""
    if immersion_m > 0.0:
        return math.pi / 2 - math.atan2(immersion_m, 0.5 * beam_m) * (1 - 2 / math.pi)
    return 1.0


@_jit
def side_drag_coefficient(s):
    """`C_D` of `faltinsen2005` eq. 10.65 at `s = V t / R`; constant above 25."""
    if s <= _CD_START:
        return 0.0
    at, value = min(s, _CD_LAST) - _CD_START, 0.0
    for term in _CD_TERMS:
        value = value * at + term
    return value


@_jit
def _down3(row, down):
    """The part along `down` (3,) of the direction in the first three values of `row`."""
    return row[0] * down[0] + row[1] * down[1] + row[2] * down[2]


@_jit
def _heel_place(grid, down):
    """The place of the heel of a hull whose vertical in body axes is `down` (3,) in its `grid`: the
    index below, the share of the next one and True when it is outside. A value that is not a
    number gives the index 0."""
    heel = math.atan2(down[1], down[2])
    last = grid.shape[0] - 1
    h = 0
    while h < last - 1 and heel >= grid[h + 1]:
        h += 1
    share = min(max((heel - grid[h]) / (grid[h + 1] - grid[h]), 0.0), 1.0)
    return h, share, not grid[0] <= heel <= grid[last]


@_jit
def _immersion_into(lowest, axis, h, f, down, z, height, level, out):
    """The level of the lowest point of each station (`level`) and its immersion (`out`), (S,)
    each, at the place (h, f) of the heel; returns the largest immersion. `z`: the NED z of the body
    origin."""
    along, most, check = math.sqrt(down[1] * down[1] + down[2] * down[2]), -math.inf, 0.0
    for i in range(axis.shape[0]):
        level[i] = (1 - f) * lowest[i, h] + f * lowest[i, h + 1]
        depth = (z + (axis[i, 0] * down[0] + axis[i, 1] * down[1] + axis[i, 2] * down[2])
                 + height[i])
        out[i] = level[i] + depth / along
        most = max(most, out[i])
        check += 0.0 * out[i]  # not a number when one immersion is not finite
    return most + check


@_jit
def hull_immersion(heels, lowest, axis, down, z, height, out):
    """The immersion (S,) of the stations of a hull in `out` (negative: above the water); returns
    the largest. The arguments: `hull_load`."""
    h, f, _ = _heel_place(heels, down)
    return _immersion_into(lowest, axis, h, f, down, z, height, np.empty(axis.shape[0]), out)


@_jit
def _read_into(table, depths, i, h, f, immersion, first, last, out):
    """The columns `first` to `last` of the `table` (S, H, K, C) of station `i` at the place (h, f)
    of the heel and at an immersion, linear in the two, in `out`. The grid `depths` (K,) goes with
    the square of its index. An immersion that is not a number gives values that are not numbers."""
    end = depths.shape[0] - 1
    depth = min(max(immersion, 0.0), depths[end])
    k = 0
    if depth > 0.0:
        k = min(int(math.sqrt(depth / depths[end]) * end), end - 1)
    share = (depth - depths[k]) / (depths[k + 1] - depths[k])
    if math.isnan(immersion):
        share = immersion
    for c in range(first, last):
        low = (1 - share) * table[i, h, k, c] + share * table[i, h, k + 1, c]
        if f != 0.0:
            high = (1 - share) * table[i, h + 1, k, c] + share * table[i, h + 1, k + 1, c]
            low = (1 - f) * low + f * high
        out[c - first] = low


@_jit
def _added_into(table, depths, h, f, immersion, out):
    """The added mass (S, 9) of the stations at the immersions with their pile-up."""
    beam = np.empty(1)
    for i in range(out.shape[0]):
        _read_into(table, depths, i, h, f, immersion[i], HULL_BEAM, HULL_BEAM + 1, beam)
        _read_into(table, depths, i, h, f, immersion[i] * pile_up(immersion[i], beam[0]),
                   HULL_ADDED, HULL_ADDED + 9, out[i])


@_jit
def _row_into(d0, d1, d2, x, y, z, out):
    """`out` (6,): the velocity along the direction d of the point (x, y, z) for a unit of each of
    nu: `d` and `point x d`."""
    out[0], out[1], out[2] = d0, d1, d2
    out[3], out[4], out[5] = y * d2 - z * d1, z * d0 - x * d2, x * d1 - y * d0


@_jit
def _dot6(row, nu):
    return (row[0] * nu[0] + row[1] * nu[1] + row[2] * nu[2] + row[3] * nu[3] + row[4] * nu[4]
            + row[5] * nu[5])


@_jit
def _add6(wrench, factor, row):
    for a in range(6):
        wrench[a] += factor * row[a]


@_jit
def _between(grid, value):
    """The index below `value` in the increasing `grid` and the share of the next one; the ends
    outside it."""
    i = 0
    while i < grid.shape[0] - 2 and value >= grid[i + 1]:
        i += 1
    return i, min(max((value - grid[i]) / (grid[i + 1] - grid[i]), 0.0), 1.0)


@_jit
def wave_read(speeds, slopes, depths, net, speed, slope, deepest):
    """`hull.wave.WaveTables.added`: `net` (U, T, D) at one point, linear between the grid points,
    the value of the edge outside; 0 for a dry hull and for a hull that goes backward."""
    if deepest <= 0.0 or speed <= 0.0:
        return 0.0
    u, fu = _between(speeds, speed)
    t, ft = _between(slopes, slope)
    d, fd = _between(depths, deepest)
    value = 0.0
    for a in range(2):
        for b in range(2):
            for c in range(2):
                value += ((fu if a else 1 - fu) * (ft if b else 1 - ft) * (fd if c else 1 - fd)
                          * net[u + a, t + b, d + c])
    return value


@_jit
def _transom_reach(table, depths, h, f, immersion, long):
    """The length `a` of the loss at the transom (`hull.forces`): `long`, at most 1.36 times the
    water line beam of the station at the transom; 0 when that station is dry."""
    if not immersion > 0.0:
        return 0.0
    wide = np.empty(1)
    _read_into(table, depths, 0, h, f, immersion, HULL_BEAM, HULL_BEAM + 1, wide)
    return min(long, 1.36 * wide[0])


@_jit
def hull_load(heels, depths, table, lowest, slopes, x, axis, ends, length, beam, transom,
              sharp_stern, wave_speeds, wave_slopes, wave_depths, wave_net, density, viscosity,
              gravity, turn0, z0, turn1, z1, nu, dt, height0, water0, height1, water1, has_last,
              before, added, wrench, rubbed, immersion, after, place, lift, lifted, heave, going,
              deep, weight):
    """The load of one hull over one step (`hull.forces`, which has the model and its sources).

    The tables: `heels` (H,), `depths` (K,), `table` (S, H, K, 15) with the columns `HULL_AREA` to
    `HULL_ADDED`, `lowest` and `slopes` (S, H) the lowest line and its slope, `x` (S,) the stations,
    `axis` (S, 3) their axes in body axes, `ends` (S + 2,) `x` with one more place at each end,
    `length` of a station, `beam` the largest one, `transom` its x. `wave_*`: the grids and the
    values of the wave drag, with no value in `wave_net` for a hull without it.

    The step: `turn0`, `turn1` (3, 3) body to NED and `z0`, `z1` the NED z of the body origin at its
    start and end, `nu` (6,), `dt`, the sea `height0`, `height1` (S,) and the water velocity
    `water0`, `water1` (S, 3) NED. `before` (S, 9): the added mass at the end of the step before
    (`has_last`), else a work array.

    The results: `added` (6, 6), `wrench` (6,), `rubbed` (6,) the part of the friction in `wrench`,
    `immersion` (S,) at the start (0 when dry), `after` (S, 9) the added mass at the end. For the
    waves of the desk: `place` (S, 4) the centroid of the wet area in body axes (the axis of a dry
    station) and the water line beam, and the upward force of each station less the weight of the
    water that it displaces, `lift - lifted @ a`, (S,) and (S, 6). For `hull_waves`: the row `heave`
    (S, 6) that a force down on a station acts with, its velocity down against the water at the
    start without the part of a level motion `going` (S,), its immersion at the end `deep` (S,), and
    `weight` (S,), its length times the transom factor; all 0 for a dry hull. Returns the beam
    Froude number and True for a heel outside the tables. A state with a value that is not a number
    gives results that are not numbers; no state reads a value outside an array."""
    count = x.shape[0]
    added[:], wrench[:], rubbed[:], after[:] = 0.0, 0.0, 0.0, 0.0
    lift[:], lifted[:], place[:, :3], place[:, 3] = 0.0, 0.0, axis, 0.0
    heave[:], going[:], deep[:], weight[:] = 0.0, 0.0, 0.0, 0.0
    down, speed = turn0[2], nu[0]
    h, f, out = _heel_place(heels, down)
    h1, f1, _ = _heel_place(heels, turn1[2])
    level, imm1 = np.empty(count), np.empty(count)
    most1 = _immersion_into(lowest, axis, h1, f1, turn1[2], z1, height1, level, imm1)
    most0 = _immersion_into(lowest, axis, h, f, down, z0, height0, level, immersion)
    froude = abs(speed) / math.sqrt(gravity * beam)
    if most0 <= 0.0 and most1 <= 0.0:
        immersion[:] = 0.0
        return froude, out

    # The rows of E: sway, heave and roll of each station from nu; the velocities of the stations
    # against the water of the start (v0) and of the end (v1).
    heel = math.atan2(down[1], down[2])
    ch, sh = math.cos(heel), math.sin(heel)
    e = np.zeros((count, 3, 6))
    v0, v1, body0 = np.empty((count, 3)), np.empty(3), np.empty((count, 3))
    forward, body1 = np.empty(6), np.empty((count, 3))
    for i in range(count):
        ax, ay, az = axis[i, 0], axis[i, 1], axis[i, 2]
        _row_into(0.0, ch, -sh, ax, ay, az, e[i, 0])
        _row_into(0.0, sh, ch, ax, ay, az, e[i, 1])
        _row_into(1.0, 0.0, 0.0, ax, ay + level[i] * sh, az + level[i] * ch, forward)
        _add6(e[i, 1], (1 - f) * slopes[i, h] + f * slopes[i, h + 1], forward)
        e[i, 2, 3] = 1.0
        for a in range(3):
            body0[i, a] = (water0[i, 0] * turn0[0, a] + water0[i, 1] * turn0[1, a]
                           + water0[i, 2] * turn0[2, a])
            body1[i, a] = (water1[i, 0] * turn0[0, a] + water1[i, 1] * turn0[1, a]
                           + water1[i, 2] * turn0[2, a])
        for r in range(3):
            v0[i, r] = _dot6(e[i, r], nu) - (e[i, r, 0] * body0[i, 0] + e[i, r, 1] * body0[i, 1]
                                             + e[i, r, 2] * body0[i, 2])
        heave[i] = e[i, 1]
        sink = down[0] * (nu[0] - body0[i, 0]) + down[1] * (nu[1] - body0[i, 1]) + down[2] * (
            nu[2] - body0[i, 2])
        going[i] = (_down3(e[i, 1], down) * sink + e[i, 1, 3] * nu[3] + e[i, 1, 4] * nu[4]
                    + e[i, 1, 5] * nu[5])

    # The plane of water that is at x at the end of the step was at x + U dt at its start.
    if not has_last:
        _added_into(table, depths, h, f, immersion, before)
    _added_into(table, depths, h1, f1, imm1, after)
    for i in range(count):
        deep[i] = max(imm1[i], 0.0)
    long = 0.34 * beam * froude if speed > 0.0 else 0.0
    reach = 0.5 * (_transom_reach(table, depths, h, f, immersion[0], long)
                   + _transom_reach(table, depths, h1, f1, imm1[0], long))
    was, start, change, moved = np.empty(9), np.empty(3), np.empty(3), np.empty((3, 6))
    k = 0
    for i in range(count):
        weight[i] = length * (math.tanh(2.5 * (x[i] - transom) / reach) if reach > 0.0 else 1.0)
        source = x[i] + speed * dt
        # No hull in front of the bow or behind the transom: the added mass is 0 there, and the
        # velocity is that of the last station.
        while k < count and source >= ends[k + 1]:
            k += 1
        while k > 0 and source < ends[k]:
            k -= 1
        share = min(max((source - ends[k]) / length, 0.0), 1.0)
        for a in range(9):
            low = before[k - 1, a] if k > 0 else 0.0
            high = before[k, a] if k < count else 0.0
            was[a] = (1 - share) * low + share * high
        j, share = _between(x, source)
        for r in range(3):
            start[r] = (1 - share) * v0[j, r] + share * v0[j + 1, r]
            v1[r] = _dot6(e[i, r], nu) - (e[i, r, 0] * body1[i, 0] + e[i, r, 1] * body1[i, 1]
                                          + e[i, r, 2] * body1[i, 2])
        entry = after[i, 4] > was[4]  # the added mass in heave grows
        for r in range(3):
            change[r] = 0.0
            for c in range(3):
                kept = was[3 * r + c] if entry else after[i, 3 * r + c]
                change[r] += after[i, 3 * r + c] * v1[c] - kept * start[c]
            for a in range(6):
                moved[r, a] = (after[i, 3 * r] * e[i, 0, a] + after[i, 3 * r + 1] * e[i, 1, a]
                               + after[i, 3 * r + 2] * e[i, 2, a])
        for r in range(3):
            _add6(wrench, -density / dt * weight[i] * change[r], e[i, r])
            up = -_down3(e[i, r], down)
            lift[i] += -density / dt * weight[i] * change[r] * up
            _add6(lifted[i], density * weight[i] * up, moved[r])
            for a in range(6):
                for b in range(6):
                    added[a, b] += density * weight[i] * e[i, r, a] * moved[r, b]
    # The weight of the water: half of it at the pose of the start, half at that of the end.
    push = 0.5 * density * gravity
    _weight_of_water(table, depths, h, f, immersion, axis, down, push, weight, down, wrench, lift)
    _weight_of_water(table, depths, h1, f1, imm1, axis, turn1[2], push, weight, down, wrench, lift)
    if not most0 <= 0.0:
        _still_load(depths, table, h, f, x, axis, length, sharp_stern, wave_speeds, wave_slopes,
                    wave_depths, wave_net, density, viscosity, gravity, down, nu, body0, level,
                    immersion, weight, ch, sh, wrench, rubbed, place, lift)
    for i in range(count):
        immersion[i] = max(immersion[i], 0.0)
    return froude, out


@_jit
def _weight_of_water(table, depths, h, f, immersion, axis, down, push, weight, up, wrench, lift):
    """`push` (N/m3) times the wet volume of each station, added to `wrench`: at the pose with
    `down` (3,), the place (h, f) of its heel and the `immersion` (S,). `lift` (S,) gets the part
    against `up` (3,), the down of the start."""
    heel = math.atan2(down[1], down[2])
    ch, sh = math.cos(heel), math.sin(heel)
    at, row = np.empty(HULL_BEAM + 1), np.empty(6)
    for i in range(axis.shape[0]):
        if immersion[i] <= 0.0:
            continue
        _read_into(table, depths, i, h, f, immersion[i], HULL_AREA, HULL_BEAM + 1, at)
        sideways, into = at[HULL_SIDEWAYS], at[HULL_DOWN]
        _row_into(down[0], down[1], down[2], axis[i, 0], axis[i, 1] + sideways * ch + into * sh,
                  axis[i, 2] - sideways * sh + into * ch, row)
        force = push * at[HULL_AREA] * weight[i]
        _add6(wrench, -force, row)
        lift[i] += force * _down3(row, up)


@_jit
def _still_load(depths, table, h, f, x, axis, length, sharp_stern, wave_speeds, wave_slopes,
                wave_depths, wave_net, density, viscosity, gravity, down, nu, water, level,
                immersion, weight, ch, sh, wrench, rubbed, place, lift):
    """The terms of `hull_load` that the pose and the velocity of the start give, added to `wrench`:
    the friction (also in `rubbed`), the side drag, the static pressure on a dry stern and the wave
    drag. `lift` loses the weight of the water that the hull displaces. `water` (S, 3): its
    velocity in body axes; `ch`, `sh`: the cosine and the sine of the heel. `place` and `lift`:
    `hull_load`; the last two terms are level."""
    count, speed = x.shape[0], nu[0]
    at, points = np.empty((count, HULL_BEAM + 1)), np.empty((count, 3))
    first, last = math.inf, -math.inf
    for i in range(count):
        _read_into(table, depths, i, h, f, immersion[i], HULL_AREA, HULL_BEAM + 1, at[i])
        sideways, into = at[i, HULL_SIDEWAYS], at[i, HULL_DOWN]
        points[i, 0] = axis[i, 0]
        points[i, 1] = axis[i, 1] + sideways * ch + into * sh
        points[i, 2] = axis[i, 2] - sideways * sh + into * ch
        if immersion[i] > 0.0:
            place[i, :3], place[i, 3] = points[i], at[i, HULL_BEAM]
            first, last = min(first, x[i]), max(last, x[i])
    row, area = np.empty(6), 0.0
    mx, my, mz = 0.0, 0.0, 0.0
    for i in range(count):
        px, py, pz = points[i, 0], points[i, 1], points[i, 2]
        area += at[i, HULL_AREA]
        mx, my, mz = (mx + at[i, HULL_AREA] * px, my + at[i, HULL_AREA] * py,
                      mz + at[i, HULL_AREA] * pz)
        lift[i] -= density * gravity * at[i, HULL_AREA] * length

        _row_into(1.0, 0.0, 0.0, px, py, pz, row)
        along = _dot6(row, nu) - water[i, 0]
        reynolds = max(abs(along) * (last - first + length) / viscosity, _RE_LEAST)
        friction = 0.075 / (math.log10(reynolds) - 2.0) ** 2
        rub = -0.5 * density * length * friction * at[i, HULL_GIRTH] * along * abs(along)
        _add6(rubbed, rub, row)
        lift[i] -= rub * down[0]

        _row_into(0.0, ch, -sh, px, py, pz, row)
        side = _dot6(row, nu) - (water[i, 1] * ch - water[i, 2] * sh)
        run = max(last + 0.5 * length - x[i], 0.0)
        past = abs(speed) * at[i, HULL_SIDE]  # at rest: the constant value of C_D
        coefficient = side_drag_coefficient(abs(side) * run / past if past > 0.0 else _CD_LAST)
        push = -0.5 * density * length * coefficient * at[i, HULL_SIDE] * side * abs(side)
        _add6(wrench, push, row)
        lift[i] -= push * _down3(row, down)
    _add6(wrench, 1.0, rubbed)

    trim = math.sqrt(down[1] * down[1] + down[2] * down[2])  # its cosine
    ax, ay, az = ((1.0 - down[0] * down[0]) / trim, -down[0] * down[1] / trim,
                  -down[0] * down[2] / trim)  # ahead, level
    if sharp_stern and speed > 0.0 and down[0] < 0.0:
        depth = immersion[0] * trim - 0.5 * length * down[0]
        dry = min(1.0, speed * speed / (2.0 * gravity * depth)) if depth > 0.0 else 1.0
        drag = density * gravity * min(-down[0] / trim, _TAN_LAST) * dry
        for i in range(count):
            _row_into(ax, ay, az, axis[i, 0], axis[i, 1] + level[i] * sh,
                      axis[i, 2] + level[i] * ch, row)
            _add6(wrench, -drag * at[i, HULL_AREA] * weight[i], row)
    if wave_net.size > 0 and speed > 0.0:
        middle, mean, up, square = 0.0, 0.0, 0.0, 0.0
        for i in range(count):
            middle += x[i] / count
            mean += (immersion[i] - level[i]) / count
        for i in range(count):
            up += (x[i] - middle) * (immersion[i] - level[i])
            square += (x[i] - middle) ** 2
        slope, deepest = up / square, -math.inf
        for i in range(count):
            deepest = max(deepest, level[i] + mean + slope * (x[i] - middle))
        drag = density * wave_read(wave_speeds, wave_slopes, wave_depths, wave_net, speed / trim,
                                    slope, deepest)
        _row_into(ax, ay, az, mx / area, my / area, mz / area, row)
        _add6(wrench, -drag, row)


@_jit
def hull_waves(x, depths, dk, omega, felt, sent, give, take, lid, stern, bow, spacing, decay, damp,
               density, gravity, speed, dt, down, depth, aft, height, rate, momentum, force):
    """The waves of the slices of water under one hull or a pair over one step (`hull.radiation`,
    which has the model and its source).

    The tables: `x` (S,), `depths` (D,), `dk`, `omega` (K,) the share and the frequency of each
    wave, `felt`, `sent` (S, D, K), `give`, `take`, `lid` (S, D, R, K). The hull goes from `stern`
    to `bow`, the slices are `spacing` apart, `decay` (K,) and `damp` are the rates of the decay of
    each wave and of the lid (1/s). The step: `speed`, `dt`, and for each hull (H, S) the velocity
    `down` of the stations at its start and their `depth` at its end (0: dry).

    Changed: `height`, `rate` (N, K) and `momentum` (H, N), from the start to the end of the step.
    Returned: the x of the first slice at the end, from `aft` at the start. `force` (H, S): the mean
    force down on each station, N."""
    hulls, count, waves, last = down.shape[0], height.shape[0], dk.shape[0], x.shape[0] - 1
    ranks, end = give.shape[2], depths.shape[0] - 1
    if not math.isfinite(speed * dt + aft + np.sum(depth)):
        force[:], height[:] = math.nan, math.nan
        return math.nan
    aft -= speed * dt
    # A slice behind the hull goes out and a still one comes in at the bow (or the opposite).
    away = min(max(math.floor((aft - stern) / spacing) + 1, -count), count)
    if away != 0:
        aft -= away * spacing
        for step in range(count):
            n = step if away < 0 else count - 1 - step
            old = n - away
            if 0 <= old < count:
                height[n], rate[n] = height[old], rate[old]
                for h in range(hulls):
                    momentum[h, n] = momentum[h, old]
            else:
                height[n], rate[n] = 0.0, 0.0
                for h in range(hulls):
                    momentum[h, n] = 0.0
    # Each wave moves freely for half a step, gets the push of the step, and moves for the other
    # half: this splitting keeps the energy, so a long step does not make the waves grow.
    turn, swing, left = np.empty(waves), np.empty(waves), np.empty(waves)
    for k in range(waves):
        turn[k], swing[k] = math.cos(0.5 * omega[k] * dt), math.sin(0.5 * omega[k] * dt)
        left[k] = math.exp(-0.5 * decay[k] * dt)
    force[:] = 0.0
    push, feel = np.empty(waves), np.empty((hulls, waves))
    for n in range(count):
        at = aft + n * spacing
        inside = (min(at + 0.5 * spacing, bow) - max(at - 0.5 * spacing, stern)) / spacing
        place = min(max((at - x[0]) / (x[1] - x[0]), 0.0), float(last))
        i = min(int(place), last - 1)
        across = place - i
        near = i + 1 if across > 0.5 else i
        push[:], feel[:] = 0.0, 0.0
        for k in range(waves):
            was = height[n, k]
            height[n, k] = left[k] * (was * turn[k] + rate[n, k] / omega[k] * swing[k])
            rate[n, k] = left[k] * (rate[n, k] * turn[k] - was * omega[k] * swing[k])
        if inside > 0.0:
            for h in range(hulls):
                deep = (1 - across) * depth[h, i] + across * depth[h, i + 1]
                deep = min(max(deep, 0.0), depths[end])
                if deep == 0.0:
                    continue
                v = (1 - across) * down[h, i] + across * down[h, i + 1]
                d = min(int(math.sqrt(deep / depths[end]) * end), end - 1)
                share = (deep - depths[d]) / (depths[d + 1] - depths[d])
                for s, e, part in ((i, d, (1 - across) * (1 - share)),
                                   (i, d + 1, (1 - across) * share),
                                   (i + 1, d, across * (1 - share)),
                                   (i + 1, d + 1, across * share)):
                    for k in range(waves):
                        feel[h, k] += part * felt[s, e, k]
                        push[k] += part * v * sent[s, e, k]
                for e, part in ((d, 1 - share), (d + 1, share)):
                    if e == 0:
                        continue
                    for r in range(ranks):
                        own, inner = 0.0, 0.0
                        for k in range(waves):
                            own += take[near, e, r, k] * height[n, k]
                            inner += lid[near, e, r, k] * rate[n, k]
                        own, inner = part * own, part * inner * damp / gravity
                        for k in range(waves):
                            push[k] += inner * lid[near, e, r, k] - own * give[near, e, r, k]
        for k in range(waves):
            was, going = height[n, k], rate[n, k] - gravity * dk[k] / math.pi * push[k] * dt
            height[n, k] = left[k] * (was * turn[k] + going / omega[k] * swing[k])
            rate[n, k] = left[k] * (going * turn[k] - was * omega[k] * swing[k])
        for h in range(hulls):
            now = 0.0
            for k in range(waves):
                now += feel[h, k] * height[n, k]
            if inside > 0.0:
                # The momentum of the slice is `A V - felt . a`.
                pushed = density * inside * spacing * (now - momentum[h, n]) / dt
                force[h, i] += (1 - across) * pushed
                force[h, i + 1] += across * pushed
            momentum[h, n] = now
    return aft


@_jit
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


@_jit
def echo_set(origin, boresight, has_sea, waves, phase, omega, amplitude, slope_weight, t, cone,
             weights, params, ranges, amps, echo_weights):
    """`_echo_set` for a caller in Python (`radar_echoes.echoes_of`)."""
    return _echo_set(origin, boresight, has_sea, waves, phase, omega, amplitude, slope_weight, t,
                     cone, weights, params, ranges, amps, echo_weights)


# The A121 frame ----------------------------------------------------------------------------------

@_jit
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


@_jit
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


@_jit
def _axis_cell(position, count):
    """The first of the two nodes around `position` on an axis of `count` nodes, and the weight of
    the second node. The position is clipped to the axis (`drag_tables.node_cell`)."""
    if count == 1:
        return 0, 0.0
    position = min(max(position, 0.0), count - 1.0)
    first = min(math.floor(position), count - 2)
    return first, position - first


@_jit
def _hinge_read(axes, counts, cl_low, cl_high, ch, borrowed, table, cl, log_re, flap, used):
    """`c_h` of one table for one strip: its lift coefficient `cl`, `log10 Re` and flap angle
    `flap` (rad). It sets the causes of `hinge.HINGE_CAUSES` in `used` (4,).

    The rule of `drag_tables.read_branch`: the four cells around the flap angle and `log10 Re`,
    each read at `cl` clamped to its own ends and linear between its nodes of the lift coefficient,
    then the bilinear weights. A cell counts for a cause when its weight is above zero."""
    flap0, dflap, log_re0, dlog_re = axes[table, 0], axes[table, 1], axes[table, 2], axes[table, 3]
    flaps, res = counts[table, 0], counts[table, 1]
    f0, wf = _axis_cell((flap - flap0) / dflap, flaps)
    r0, wr = _axis_cell((log_re - log_re0) / dlog_re, res)
    nodes = ch.shape[3]
    value = 0.0
    for a in range(2):
        for b in range(2):
            weight = (wf if a else 1.0 - wf) * (wr if b else 1.0 - wr)
            f, r = min(f0 + a, flaps - 1), min(r0 + b, res - 1)
            low, high = cl_low[table, f, r], cl_high[table, f, r]
            span = high - low
            fraction = (cl - low) / span if span > 0.0 and not math.isnan(cl) else 0.0
            z = min(max(fraction, 0.0), 1.0) * (nodes - 1)
            j = min(math.floor(z), nodes - 2)
            wz = z - j
            value += weight * (ch[table, f, r, j] * (1.0 - wz) + ch[table, f, r, j + 1] * wz)
            if weight > 0.0:
                if cl < low or cl > high:
                    used[0] = True
                if borrowed[table, f, r]:
                    used[1] = True
    if flap < flap0 or flap > flap0 + dflap * (flaps - 1):
        used[2] = True
    if log_re < log_re0 or log_re > log_re0 + dlog_re * (res - 1):
        used[3] = True
    return math.nan if math.isnan(cl) else value


@_jit
def hinge_moments(axes, counts, cl_low, cl_high, ch, borrowed, rows, flap_of, tables, mix, chord,
                  width, hinge_cos, viscosity, cl, speed, flap, wet, density, flap_nm, strip_ch,
                  causes):
    """The moment of each flap about its hinge axis into `flap_nm` (F,), the coefficient of each
    strip into `strip_ch` (S,) and its causes into `causes` (S, 4). The caller gives zeros. The
    rule is in the docstring of `solver.hinge.flap_section_moments`.

    `axes` (T, 4): the first flap angle, its step, the first `log10 Re`, its step; `counts` (T, 2):
    the flap nodes and the Reynolds nodes; `cl_low`, `cl_high`, `borrowed` (T, F, R) and `ch`
    (T, F, R, N): the cells. For the n strips with a flap: `rows` (their strip), `flap_of`, `tables`
    (n, 2), `mix`, `chord`, `width`, `hinge_cos`. `cl`, `speed` (0 or more) and `wet` (S,): the
    strips of the step; `flap` (F,) rad."""
    used = np.zeros((2, causes.shape[1]), dtype=np.bool_)
    for n in range(rows.shape[0]):
        s, turn = rows[n], flap[flap_of[n]]
        fast = speed[s]
        value = 0.0
        if math.isnan(fast) or math.isnan(turn):
            value = math.nan
        elif fast > 0.0:
            log_re = math.log10(max(fast * chord[n] / viscosity, 1e-300))
            first, second = tables[n, 0], tables[n, 1]
            used[:] = False
            one = _hinge_read(axes, counts, cl_low, cl_high, ch, borrowed, first, cl[s], log_re,
                              turn, used[0])
            two = one
            if second == first:
                used[1] = used[0]
            else:
                two = _hinge_read(axes, counts, cl_low, cl_high, ch, borrowed, second, cl[s],
                                  log_re, turn, used[1])
            value = (1.0 - mix[n]) * one + mix[n] * two
            for k in range(causes.shape[1]):
                causes[s, k] = ((used[0, k] and 1.0 - mix[n] > 0.0)
                                or (used[1, k] and mix[n] > 0.0))
        strip_ch[s] = value
        flap_nm[flap_of[n]] += (0.5 * density * (fast * fast) * (chord[n] * chord[n])
                                * (width[n] * wet[s]) * value * hinge_cos[n])



@_jit
def _panel_frames(corners, length, outward, normal):
    """Of flat panels `corners` (N, 4, 3): the length (N, 4) and the outward unit normal in the
    plane (N, 4, 3) of each edge, and the unit normal (N, 3)."""
    for n in range(len(corners)):
        c = corners[n]
        ax, ay, az = c[2, 0] - c[0, 0], c[2, 1] - c[0, 1], c[2, 2] - c[0, 2]
        bx, by, bz = c[3, 0] - c[1, 0], c[3, 1] - c[1, 1], c[3, 2] - c[1, 2]
        nx, ny, nz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
        size = math.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / size, ny / size, nz / size
        normal[n, 0], normal[n, 1], normal[n, 2] = nx, ny, nz
        for e in range(4):
            f = (e + 1) % 4
            dx, dy, dz = c[f, 0] - c[e, 0], c[f, 1] - c[e, 1], c[f, 2] - c[e, 2]
            size = math.sqrt(dx * dx + dy * dy + dz * dz)
            length[n, e] = size
            if size == 0.0:
                size = 1.0
            outward[n, e, 0] = (dy * nz - dz * ny) / size
            outward[n, e, 1] = (dz * nx - dx * nz) / size
            outward[n, e, 2] = (dx * ny - dy * nx) / size


@_jit
def _panel_read(point, c, length, to, far, log):
    """For one point (3,) and one panel `c` (4, 3): the vectors `to` (4, 3) to its corners, their
    lengths `far` (4,), the logarithm `log` (4,) of each edge (0 for an edge with no length), and
    the solid angle, positive on the side of the panel normal."""
    for e in range(4):
        for k in range(3):
            to[e, k] = c[e, k] - point[k]
        far[e] = math.sqrt(to[e, 0] * to[e, 0] + to[e, 1] * to[e, 1] + to[e, 2] * to[e, 2])
    for e in range(4):
        both = far[e] + far[(e + 1) % 4]
        log[e] = 0.0
        if length[e] > 0.0:
            log[e] = math.log((both + length[e]) / max(both - length[e], 1e-300))
    angle = 0.0
    a = to[0]
    for i in range(1, 3):
        b, d = to[i], to[i + 1]
        top = (a[0] * (b[1] * d[2] - b[2] * d[1]) + a[1] * (b[2] * d[0] - b[0] * d[2])
               + a[2] * (b[0] * d[1] - b[1] * d[0]))
        ab = a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
        bd = b[0] * d[0] + b[1] * d[1] + b[2] * d[2]
        ad = a[0] * d[0] + a[1] * d[1] + a[2] * d[2]
        below = far[0] * far[i] * far[i + 1] + ab * far[i + 1] + bd * far[0] + ad * far[i]
        angle -= 2.0 * math.atan2(top, below)
    return angle


@_jit
def panel_flow(points, corners, out):
    """The velocity `out` (P, N, 3) at `points` (P, 3) of flat panels `corners` (N, 4, 3), each
    with a source strength of 1 (`solver.bodies.panel_flow`; `katz1991` section 10.4.1). In the
    plane of a panel the solid angle has no part."""
    count = len(corners)
    length, outward, normal = np.empty((count, 4)), np.empty((count, 4, 3)), np.empty((count, 3))
    _panel_frames(corners, length, outward, normal)
    to, far, log = np.empty((4, 3)), np.empty(4), np.empty(4)
    longest = 0.0
    for n in range(count):
        for e in range(4):
            c = corners[n, e]
            longest = max(longest, c[0] * c[0] + c[1] * c[1] + c[2] * c[2])
    flat = 1e-12 * math.sqrt(longest + 1e-300)
    by = 1.0 / (4.0 * math.pi)
    for p in range(len(points)):
        for n in range(count):
            angle = _panel_read(points[p], corners[n], length[n], to, far, log)
            height = -(to[0, 0] * normal[n, 0] + to[0, 1] * normal[n, 1] + to[0, 2] * normal[n, 2])
            if abs(height) < flat:
                angle = 0.0
            for k in range(3):
                total = angle * normal[n, k]
                for e in range(4):
                    total += log[e] * outward[n, e, k]
                out[p, n, k] = total * by


@_jit
def panel_potential(points, corners, out):
    """The velocity potential `out` (P, N) of the panels of `panel_flow`."""
    count = len(corners)
    length, outward, normal = np.empty((count, 4)), np.empty((count, 4, 3)), np.empty((count, 3))
    _panel_frames(corners, length, outward, normal)
    to, far, log = np.empty((4, 3)), np.empty(4), np.empty(4)
    for p in range(len(points)):
        for n in range(count):
            angle = _panel_read(points[p], corners[n], length[n], to, far, log)
            height = -(to[0, 0] * normal[n, 0] + to[0, 1] * normal[n, 1] + to[0, 2] * normal[n, 2])
            total = 0.0
            for e in range(4):
                total += log[e] * (to[e, 0] * outward[n, e, 0] + to[e, 1] * outward[n, e, 1]
                                   + to[e, 2] * outward[n, e, 2])
            out[p, n] = -(total - abs(height * angle)) / (4.0 * math.pi)
