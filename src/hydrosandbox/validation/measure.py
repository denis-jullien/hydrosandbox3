"""Two measures of the validation: lift and drag from a body wrench, and the first harmonic of a
time record."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidDefinition


def lift_drag(
    wrench_body: ArrayLike, motion_nu: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The lift and the drag (N) of the wrench `(..., 6)` for the body motion `(..., 6)`.

    `v` is the velocity of the body origin (`motion_nu[..., :3]`, body axes). The drag is the
    force along `-v`: positive when it opposes the motion. The lift is the force along the unit
    vector normal to `v` in the plane of `v` and the body z axis, toward the -z side (up for a
    craft that moves forward).
    """
    force = np.asarray(wrench_body, dtype=np.float64)[..., :3]
    velocity = np.asarray(motion_nu, dtype=np.float64)[..., :3]
    along = velocity / np.linalg.norm(velocity, axis=-1, keepdims=True)
    down = np.array([0.0, 0.0, 1.0])
    normal = np.sum(down * along, axis=-1, keepdims=True) * along - down
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    lift = np.sum(force * normal, axis=-1)
    drag = -np.sum(force * along, axis=-1)
    return lift, drag


def harmonic(time_s: ArrayLike, values: ArrayLike, frequency_hz: float) -> complex:
    """The complex amplitude `A` of `values ~ mean + Re(A e^{i w t})`, `w = 2 pi frequency_hz`,
    by least squares over the last whole period of the record.

    The last period is the samples with `t > t_end - T` (with `1e-9 T` for round-off), so a
    record with `T` a whole number of steps does not count one phase twice.
    """
    t = np.asarray(time_s, dtype=np.float64)
    y = np.asarray(values, dtype=np.float64)
    period = 1.0 / frequency_hz
    last = t > t[-1] - period * (1.0 - 1e-9)
    if t.ndim != 1 or y.shape != t.shape or t[-1] - t[0] < period * (1.0 - 1e-9) or (
        np.count_nonzero(last) < 3
    ):
        raise InvalidDefinition(
            f"harmonic: give one time and one value for each sample, over one period "
            f"({period:g} s) or more with 3 samples or more in the last period",
            data={"period_s": period, "samples": int(t.size)},
        )
    phase = 2.0 * math.pi * frequency_hz * t[last]
    design = np.column_stack((np.ones_like(phase), np.cos(phase), np.sin(phase)))
    (_, a, b), *_ = np.linalg.lstsq(design, y[last], rcond=None)
    # a cos(w t) + b sin(w t) = Re((a - i b) e^{i w t})
    return complex(a, -b)
