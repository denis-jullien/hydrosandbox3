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

    At each step, `v` is the velocity of the body origin at that step (`motion_nu[..., :3]`,
    body axes). The value is the instantaneous force normal to and along that velocity: it is
    not normal to a mean flight path. In heave or in pitch, `v` turns with the motion, so the
    lift and the drag of this function turn with it. The drag is the force along `-v`:
    positive when it opposes the motion. The lift is the force along the unit vector normal to
    `v` in the plane of `v` and the body z axis, toward the -z side (up for a craft that moves
    forward).

    Each velocity must have a forward part (`v_x > 0`): with no forward part the lift direction
    has no meaning. Else `InvalidDefinition`.
    """
    force = np.asarray(wrench_body, dtype=np.float64)[..., :3]
    velocity = np.asarray(motion_nu, dtype=np.float64)[..., :3]
    if not np.all(np.isfinite(velocity) & (velocity[..., :1] > 0.0)):
        raise InvalidDefinition(
            "lift_drag: each velocity of the body origin (motion_nu[..., :3]) must be finite "
            "and have a forward part (v_x > 0)",
            data={"function": "lift_drag"},
        )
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
    record with `T` a whole number of steps does not count one phase twice. A frequency that is
    not finite and > 0, a record that is not 1-D with one value for each time, a record shorter
    than one period or with fewer than 3 samples in the last period: `InvalidDefinition`.
    """
    if not (math.isfinite(frequency_hz) and frequency_hz > 0.0):
        raise InvalidDefinition(
            f"harmonic: frequency_hz={frequency_hz!r} must be finite and > 0",
            data={"function": "harmonic", "frequency_hz": frequency_hz},
        )
    t = np.asarray(time_s, dtype=np.float64)
    y = np.asarray(values, dtype=np.float64)
    if t.ndim != 1 or t.size == 0 or y.shape != t.shape:
        raise InvalidDefinition(
            f"harmonic: give a 1-D record of times and the same number of values (times "
            f"{t.shape}, values {y.shape})",
            data={"function": "harmonic", "times": t.shape, "values": y.shape},
        )
    period = 1.0 / frequency_hz
    last = t > t[-1] - period * (1.0 - 1e-9)
    if t[-1] - t[0] < period * (1.0 - 1e-9) or np.count_nonzero(last) < 3:
        raise InvalidDefinition(
            f"harmonic: the record ({t[-1] - t[0]:g} s, {t.size} samples) must cover one period "
            f"({period:g} s) or more, with 3 samples or more in the last period",
            data={"function": "harmonic", "period_s": period, "samples": int(t.size)},
        )
    phase = 2.0 * math.pi * frequency_hz * t[last]
    design = np.column_stack((np.ones_like(phase), np.cos(phase), np.sin(phase)))
    (_, a, b), *_ = np.linalg.lstsq(design, y[last], rcond=None)
    # a cos(w t) + b sin(w t) = Re((a - i b) e^{i w t})
    return complex(a, -b)
