"""The motion of the craft inside one flow step, from the two ends of the step (sensors design 3).

A sensor samples at times between two flow steps. This module gives the pose, the velocity and the
acceleration of the craft, and of a point fixed in the body, at any time of one step. It reads
arrays only: it does not import `hydrosandbox.sim`. `sim.advance.step_end` makes the `StepEnd`.

Formulas (one place):
- Position: cubic Hermite spline from the two positions and the two NED velocities `R nu[:3]`.
  With s = (t - t0) / h: p = h00 p0 + h10 h v0 + h01 p1 + h11 h v1.
- Attitude: spherical linear interpolation (slerp) of the two unit quaternions (scalar first,
  body to NED), on the short arc.
- `nu` (u v w p q r): linear in time between the two ends.
- `a_n`, the acceleration of the step: the mean of `d(nu)/dt` over the step (`sim.advance`, item
  6: `nu_{n+1} = nu_n + dt a_n`), the one value that the step gives. It is constant. It is the
  change of the body components, not the acceleration that an accelerometer feels.
- Point at lever r, with v0 and w from `nu(t)`: v = v0 + w x r; the inertial acceleration in body
  axes a = a_n[:3] + w x v0 + alpha x r + w x (w x r), with alpha the change of the rates over the
  step divided by its length. The term w x v0 is the turn of the body axes (in a steady turn at
  6 m/s and 0.2 rad/s it is 1.2 m/s^2).

No source for the interpolation choice: it is a setting. Cost if wrong: an error of order h^2 in
the sampled pose inside one step.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

_TIME_TOLERANCE_S = 1e-12
_SLERP_LINEAR = 1.0 - 1e-12


class StepEnd(NamedTuple):
    """The state of the craft at one end of a flow step. Plain arrays, read only by use."""

    time_s: float
    position_ned: NDArray[np.float64]   # (3,) NED position of the body origin, m
    attitude: NDArray[np.float64]       # (4,) unit quaternion, scalar first, body to NED
    nu: NDArray[np.float64]             # (6,) body velocities u v w and rates p q r


class PointMotion(NamedTuple):
    """The motion of a point fixed in the body. `acceleration_body` is the inertial acceleration
    of the point in body axes, with no gravity (module docstring). `body_to_ned` (3, 3) is the
    rotation of the body at the same time (`StepTrajectory.rotation`). `rates` (3,) are the body
    rates p q r at the same time (`StepTrajectory.nu`), rad/s."""

    position_ned: NDArray[np.float64]
    velocity_body: NDArray[np.float64]
    velocity_ned: NDArray[np.float64]
    acceleration_body: NDArray[np.float64]
    body_to_ned: NDArray[np.float64]
    rates: NDArray[np.float64]


def _norm(q: NDArray[np.float64]) -> float:
    """The length of a vector: the formula of `np.linalg.norm` for a 1-D float vector,
    `sqrt(q . q)` (bit equal), without its cost of about 2 us per call (sensors design 10.2)."""
    return math.sqrt(float(q.dot(q)))


def _matrix(q: NDArray[np.float64]) -> NDArray[np.float64]:
    """Rotation matrix (body to NED) of a unit quaternion, scalar first. The products are on
    Python floats: the same IEEE operations as on NumPy scalars (bit equal), with no cost of a
    NumPy scalar per operation (sensors design 10.2)."""
    size = _norm(q)
    w, x, y, z = (part / size for part in q.tolist())
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def _slerp(q0: NDArray[np.float64], q1: NDArray[np.float64], s: float) -> NDArray[np.float64]:
    dot = float(q0 @ q1)
    if dot < 0.0:
        q1, dot = -q1, -dot
    if dot > _SLERP_LINEAR:
        q = q0 + s * (q1 - q0)
        return q / _norm(q)
    angle = math.acos(dot)
    # `(sin((1 - s) angle) q0 + sin(s angle) q1) / sin(angle)` per part on Python floats (bit
    # equal to the NumPy form).
    a, b, c = math.sin((1 - s) * angle), math.sin(s * angle), math.sin(angle)
    return np.array([(a * p0 + b * p1) / c for p0, p1 in zip(q0.tolist(), q1.tolist(),
                                                              strict=True)])


class StepTrajectory:
    """Pose, velocity and acceleration at any time in `[t_start_s, t_end_s]`."""

    def __init__(self, start: StepEnd, end: StepEnd, acceleration: NDArray[np.float64]) -> None:
        if not end.time_s > start.time_s:
            raise ValueError("The end of a step must be after its start: give two different times.")
        acceleration = np.asarray(acceleration, dtype=np.float64)
        if acceleration.shape != (6,):
            raise ValueError("The acceleration of a step has shape (6,): give u v w p q r rates.")
        self.t_start_s = float(start.time_s)
        self.t_end_s = float(end.time_s)
        self._start, self._end = start, end
        self._q0 = np.asarray(start.attitude, dtype=np.float64)
        self._q1 = np.asarray(end.attitude, dtype=np.float64)
        self._nu0 = np.asarray(start.nu, dtype=np.float64)
        self._nu1 = np.asarray(end.nu, dtype=np.float64)
        self._p0 = np.asarray(start.position_ned, dtype=np.float64)
        self._p1 = np.asarray(end.position_ned, dtype=np.float64)
        self._v0 = _matrix(self._q0) @ self._nu0[:3]
        self._v1 = _matrix(self._q1) @ self._nu1[:3]
        # The four vectors of the spline as Python floats (`_position`).
        self._hermite = tuple(zip(self._p0.tolist(), self._v0.tolist(), self._p1.tolist(),
                                  self._v1.tolist(), strict=True))
        self._h = self.t_end_s - self.t_start_s
        self._acceleration = acceleration
        self._alpha = (self._nu1[3:] - self._nu0[3:]) / self._h
        # The terms of `at_point` as Python floats: the pairs of `nu` and (a_n[:3], alpha).
        self._nu_pairs = tuple(zip(self._nu0.tolist(), self._nu1.tolist(), strict=True))
        self._point_terms = (*acceleration[:3].tolist(), *self._alpha.tolist())

    def _fraction(self, t_s: float) -> float:
        if not self.t_start_s - _TIME_TOLERANCE_S <= t_s <= self.t_end_s + _TIME_TOLERANCE_S:
            raise ValueError(f"Give a time inside the step [{self.t_start_s}, {self.t_end_s}] s: "
                             f"got {t_s} s.")
        return min(max((t_s - self.t_start_s) / self._h, 0.0), 1.0)

    def _position(self, s: float) -> NDArray[np.float64]:
        """The spline at the fraction `s`, on Python floats per axis: the operations and their
        order of the NumPy form `c0 p0 + (c1 h) v0 + c2 p1 + (c3 h) v1` (bit equal)."""
        s2, s3 = s * s, s * s * s
        h = self._h
        c0, c1, c2, c3 = 2 * s3 - 3 * s2 + 1, (s3 - 2 * s2 + s) * h, -2 * s3 + 3 * s2, (s3 - s2) * h
        return np.array([c0 * p0 + c1 * v0 + c2 * p1 + c3 * v1
                         for p0, v0, p1, v1 in self._hermite])

    def _nu(self, s: float) -> list[float]:
        """`nu` at the fraction `s`: `(1 - s) nu0 + s nu1` on Python floats (bit equal)."""
        return [(1 - s) * a + s * b for a, b in self._nu_pairs]

    def position_ned(self, t_s: float) -> NDArray[np.float64]:
        return self._position(self._fraction(t_s))

    def rotation(self, t_s: float) -> NDArray[np.float64]:
        """Body to NED, (3, 3)."""
        return _matrix(_slerp(self._q0, self._q1, self._fraction(t_s)))

    def nu(self, t_s: float) -> NDArray[np.float64]:
        return np.array(self._nu(self._fraction(t_s)))

    def acceleration_body(self, t_s: float) -> NDArray[np.float64]:
        """`a_n` (6,): the mean `d(nu)/dt` of the step. It is not the inertial acceleration of
        the body origin: `at_point` gives that."""
        self._fraction(t_s)
        return self._acceleration.copy()

    def at_point(self, lever_m: ArrayLike, t_s: float) -> PointMotion:
        """Motion of the point at `lever_m` (3,) in the body axes from the body origin. The
        acceleration is the inertial one, with the term w x v0 (module docstring).

        The velocity and the acceleration are on Python floats: each cross product is the formula
        of `np.cross`, `a x b = (a1 b2 - a2 b1, a2 b0 - a0 b2, a0 b1 - a1 b0)`, and the sums are
        in the order of the vector form `v0 + w x r` and `a_n + w x v0 + alpha x r + w x (w x r)`
        (bit equal to the NumPy form, with no cost of a small array per operation; sensors design
        10.2). The two rotations of vectors stay `rotation @ vector` (NumPy)."""
        lever = np.asarray(lever_m, dtype=np.float64)
        if lever.shape != (3,):
            raise ValueError("The lever arm has shape (3,): give x y z in the body axes, m.")
        s = self._fraction(t_s)
        u, v, w, p, q, r = self._nu(s)
        lx, ly, lz = lever.tolist()
        ax, ay, az, alx, aly, alz = self._point_terms
        tx, ty, tz = q * lz - r * ly, r * lx - p * lz, p * ly - q * lx  # w x r
        velocity = np.array((u + tx, v + ty, w + tz))
        acceleration = np.array((
            ax + (q * w - r * v) + (aly * lz - alz * ly) + (q * tz - r * ty),
            ay + (r * u - p * w) + (alz * lx - alx * lz) + (r * tx - p * tz),
            az + (p * v - q * u) + (alx * ly - aly * lx) + (p * ty - q * tx),
        ))
        rotation = _matrix(_slerp(self._q0, self._q1, s))
        return PointMotion(self._position(s) + rotation @ lever, velocity, rotation @ velocity,
                           acceleration, rotation, np.array((p, q, r)))


def trajectory_of(start: StepEnd, end: StepEnd,
                  acceleration: NDArray[np.float64]) -> StepTrajectory:
    """The trajectory between two ends of a step; `acceleration` (6,) is the mean of the step."""
    return StepTrajectory(start, end, acceleration)
