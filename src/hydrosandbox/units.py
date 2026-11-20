"""Angle guard and angle text.

All angles in hydrosandbox are in radians. `angle_rad` refuses a value that is probably in
degrees. `show_angle` gives an angle as text in radians and in degrees, for people.
"""

from __future__ import annotations

import math

from hydrosandbox.errors import LooksLikeDegrees

_DEGREE_GUARD_RAD = 1.6
"""Largest magnitude that `angle_rad` accepts: a little more than pi/2."""


def angle_rad(value: float, name: str) -> float:
    """Return `value`. Raise `LooksLikeDegrees` if `abs(value)` is more than 1.6 rad."""
    if abs(value) > _DEGREE_GUARD_RAD:
        deg = math.degrees(value)
        raise LooksLikeDegrees(
            f"{name}={value:g} looks like degrees ({value:g} rad = {deg:.0f} deg): give radians",
            data={"name": name, "value": value},
        )
    return value


def show_angle(value: float) -> str:
    """The angle as text: `"-0.0210 rad (-1.20 deg)"`."""
    return f"{value:.4f} rad ({math.degrees(value):.2f} deg)"
