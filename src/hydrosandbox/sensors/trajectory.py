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
    rotation of the body at the same time (`StepTrajectory.rotation`)."""

    position_ned: NDArray[np.float64]
    velocity_body: NDArray[np.float64]
    velocity_ned: NDArray[np.float64]
    acceleration_body: NDArray[np.float64]
    body_to_ned: NDArray[np.float64]


def _matrix(q: NDArray[np.float64]) -> NDArray[np.float64]:
    """Rotation matrix (body to NED) of a unit quaternion, scalar first."""
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def _cross(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """The cross product of two (3,) vectors: the formula of `np.cross` (bit equal), without its
    cost for one pair (measured 2026-12-15: 11.6 us for `np.cross`, 0.5 us here)."""
    a0, a1, a2 = a.tolist()
    b0, b1, b2 = b.tolist()
    return np.array((a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0))


def _slerp(q0: NDArray[np.float64], q1: NDArray[np.float64], s: float) -> NDArray[np.float64]:
    dot = float(q0 @ q1)
    if dot < 0.0:
        q1, dot = -q1, -dot
    if dot > _SLERP_LINEAR:
        q = q0 + s * (q1 - q0)
        return q / np.linalg.norm(q)
    angle = np.arccos(dot)
    return (np.sin((1 - s) * angle) * q0 + np.sin(s * angle) * q1) / np.sin(angle)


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
        self._h = self.t_end_s - self.t_start_s
        self._acceleration = acceleration
        self._alpha = (self._nu1[3:] - self._nu0[3:]) / self._h

    def _fraction(self, t_s: float) -> float:
        if not self.t_start_s - _TIME_TOLERANCE_S <= t_s <= self.t_end_s + _TIME_TOLERANCE_S:
            raise ValueError(f"Give a time inside the step [{self.t_start_s}, {self.t_end_s}] s: "
                             f"got {t_s} s.")
        return min(max((t_s - self.t_start_s) / self._h, 0.0), 1.0)

    def position_ned(self, t_s: float) -> NDArray[np.float64]:
        s = self._fraction(t_s)
        s2, s3 = s * s, s * s * s
        h = self._h
        return ((2 * s3 - 3 * s2 + 1) * self._p0 + (s3 - 2 * s2 + s) * h * self._v0
                + (-2 * s3 + 3 * s2) * self._p1 + (s3 - s2) * h * self._v1)

    def rotation(self, t_s: float) -> NDArray[np.float64]:
        """Body to NED, (3, 3)."""
        return _matrix(_slerp(self._q0, self._q1, self._fraction(t_s)))

    def nu(self, t_s: float) -> NDArray[np.float64]:
        s = self._fraction(t_s)
        return (1 - s) * self._nu0 + s * self._nu1

    def acceleration_body(self, t_s: float) -> NDArray[np.float64]:
        """`a_n` (6,): the mean `d(nu)/dt` of the step. It is not the inertial acceleration of
        the body origin: `at_point` gives that."""
        self._fraction(t_s)
        return self._acceleration.copy()

    def at_point(self, lever_m: ArrayLike, t_s: float) -> PointMotion:
        """Motion of the point at `lever_m` (3,) in the body axes from the body origin. The
        acceleration is the inertial one, with the term w x v0 (module docstring)."""
        lever = np.asarray(lever_m, dtype=np.float64)
        if lever.shape != (3,):
            raise ValueError("The lever arm has shape (3,): give x y z in the body axes, m.")
        nu = self.nu(t_s)
        rates = nu[3:]
        velocity = nu[:3] + _cross(rates, lever)
        acceleration = (self._acceleration[:3] + _cross(rates, nu[:3])
                        + _cross(self._alpha, lever) + _cross(rates, _cross(rates, lever)))
        rotation = self.rotation(t_s)
        return PointMotion(self.position_ned(t_s) + rotation @ lever, velocity, rotation @ velocity,
                           acceleration, rotation)


def trajectory_of(start: StepEnd, end: StepEnd,
                  acceleration: NDArray[np.float64]) -> StepTrajectory:
    """The trajectory between two ends of a step; `acceleration` (6,) is the mean of the step."""
    return StepTrajectory(start, end, acceleration)
