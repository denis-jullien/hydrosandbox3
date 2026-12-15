"""The compiled kernels of the sensors (Numba; sensors design 10.2).

The sensor modules keep the objects (`Sample`, the values, `DelayQueue`, `NoiseSource`, the
statuses and the reasons) and give plain arrays and numbers to these functions:

- `point_motion`: the motion of a point fixed in the body at a time of a step trajectory
  (`trajectory.StepTrajectory`; the formulas are in the docstring of that module).

The rules of all kernels:

- nopython, no fast math: the operations are in the order of the source, and LLVM gets no flag
  that lets it join a multiply and an add (no fused multiply-add) or change the order of a sum.
  The sums are plain sums from index 0, in the order written here. They are not the order of
  BLAS, so a value differs from the NumPy form by the rounding (sensors design 10.2). The same
  source gives the same bits on each x86-64 machine with the same libm (`cos`, `sin`, `exp`,
  `sqrt`, `acos`); the NumPy form did not (its products follow the BLAS build and the CPU).
- `error_model="numpy"`: a division by zero gives inf or nan (IEEE), as in NumPy.
- `cache=True`: the machine code is kept on disk, in the `__pycache__` folder next to this file
  (the default of Numba; the user cache folder of Numba when that folder is not writable;
  `NUMBA_CACHE_DIR` moves it). The first call of a process with no cache compiles (seconds); a
  call with the cache loads it.
- The arguments are float64 C-contiguous arrays and Python floats (int64 where named): a new type
  or layout makes Numba compile again.

Only the functions of the sensor modules import this module (`import numba` costs about 160 ms;
`import hydrosandbox` does not import it).

The trajectory array `packed` (34,): t0, t1, q0 (4, scalar first, body to NED), q1 (4), nu0 (6:
u v w p q r), nu1 (6), p0 (3, NED), p1 (3), the acceleration of the step a_n (6).
"""

import math

import numpy as np
from numba import njit

__all__ = ["point_motion"]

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

