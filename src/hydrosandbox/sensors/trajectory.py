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

The compiled kernel `kernels.point_motion` computes these formulas (sensors design 10.2): the
sensors call it with `StepTrajectory.packed`, the methods here call it for one read.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

_TIME_TOLERANCE_S = 1e-12

_PACKED_SIZE = 34
"""The length of `StepTrajectory.packed` (the layout: `kernels` docstring)."""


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


class StepTrajectory:
    """Pose, velocity and acceleration at any time in `[t_start_s, t_end_s]`.

    `packed` (34,) holds the two ends and the acceleration of the step as one float64 array for
    the compiled kernels (`kernels.point_motion`; its layout is in the `kernels` docstring). The
    sensors read it with times that they keep inside the step; the methods here check the
    time."""

    def __init__(self, start: StepEnd, end: StepEnd, acceleration: NDArray[np.float64]) -> None:
        if not end.time_s > start.time_s:
            raise ValueError("The end of a step must be after its start: give two different times.")
        if np.shape(acceleration) != (6,):
            raise ValueError("The acceleration of a step has shape (6,): give u v w p q r rates.")
        self.t_start_s = float(start.time_s)
        self.t_end_s = float(end.time_s)
        self.packed = np.concatenate(((self.t_start_s, self.t_end_s), start.attitude,
                                      end.attitude, start.nu, end.nu, start.position_ned,
                                      end.position_ned, acceleration), dtype=np.float64)
        if self.packed.shape != (_PACKED_SIZE,):
            raise ValueError("A step end has a quaternion (4,), nu (6,) and a position (3,).")

    def _fraction(self, t_s: float) -> float:
        if not self.t_start_s - _TIME_TOLERANCE_S <= t_s <= self.t_end_s + _TIME_TOLERANCE_S:
            raise ValueError(f"Give a time inside the step [{self.t_start_s}, {self.t_end_s}] s: "
                             f"got {t_s} s.")
        return min(max((t_s - self.t_start_s) / (self.t_end_s - self.t_start_s), 0.0), 1.0)

    def position_ned(self, t_s: float) -> NDArray[np.float64]:
        return self.at_point((0.0, 0.0, 0.0), t_s).position_ned

    def rotation(self, t_s: float) -> NDArray[np.float64]:
        """Body to NED, (3, 3)."""
        return self.at_point((0.0, 0.0, 0.0), t_s).body_to_ned

    def nu(self, t_s: float) -> NDArray[np.float64]:
        """`nu` (6,) at `t_s`: `(1 - s) nu0 + s nu1` (s the fraction of the step)."""
        s = self._fraction(t_s)
        return (1 - s) * self.packed[10:16] + s * self.packed[16:22]

    def acceleration_body(self, t_s: float) -> NDArray[np.float64]:
        """`a_n` (6,): the mean `d(nu)/dt` of the step. It is not the inertial acceleration of
        the body origin: `at_point` gives that."""
        self._fraction(t_s)
        return self.packed[28:34].copy()

    def at_point(self, lever_m: ArrayLike, t_s: float) -> PointMotion:
        """Motion of the point at `lever_m` (3,) in the body axes from the body origin. The
        acceleration is the inertial one, with the term w x v0 (module docstring). The compiled
        kernel `kernels.point_motion` computes it."""
        from hydrosandbox.sensors import kernels

        lever = np.array(lever_m, dtype=np.float64)
        if lever.shape != (3,):
            raise ValueError("The lever arm has shape (3,): give x y z in the body axes, m.")
        self._fraction(t_s)
        out = np.empty(24)
        kernels.point_motion(self.packed, lever, float(t_s), out)
        return PointMotion(out[0:3], out[3:6], out[6:9], out[9:12], out[12:21].reshape(3, 3),
                           out[21:24])


def trajectory_of(start: StepEnd, end: StepEnd,
                  acceleration: NDArray[np.float64]) -> StepTrajectory:
    """The trajectory between two ends of a step; `acceleration` (6,) is the mean of the step."""
    return StepTrajectory(start, end, acceleration)
