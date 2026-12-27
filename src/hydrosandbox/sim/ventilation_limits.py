"""The limits of the start and the return of ventilation, as functions of numbers only (design
2026-12-26, sections 4 and 5; near tip: design 2026-12-27, section 3). The measured rows are in
`tests/data/ventilation`, and `tests/sim/test_ventilation_limits.py` has the scores.

Angles in rad. Each function takes floats or arrays.

- **A strut starts** when `|beta| > strut_start_angle(sigma_v)` and
  `Fn_h > START_MARGIN strut_return_froude(C, h/c)`. The limit is for a clean, smooth surface:
  coarse sand halves the start angle or more (`rothblum1977`).
- **A strut returns** when `Fn_h < strut_return_froude(C, h/c)`.
- **A foil half starts at its tip** when the tip is more than `TIP_OUT` out of the water, in the
  largest chord of the whole foil, the heel is less than `STEEP_RAD` and
  `|alpha_0| > tip_start_angle(Fr_c)`.
- **A foil half starts from its strut** with the air of the strut on its side and
  `|alpha_0| > START_MARGIN tip_return_angle(Fr_c)`.
- **A near tip starts** (tip near the surface or above it, calm water) when air reaches the tip
  vortex, `vortex_reach(Fr_c, C, h/c) > 1`, and `|alpha_0| > COVER_RAD`, so that the air can
  cover the foil. Here `h` is the depth of the tip, and `C` is the load toward the low-pressure
  side.
- **A foil half returns** when `|alpha_0| < tip_return_angle(Fr_c)`.

`Fn_h = U / sqrt(g h)`, `Fr_c = U / sqrt(g c)`; `sigma_v`: the vapour cavitation number at the
surface; `C`: the wet load coefficient toward the side of the air; `alpha_0`: the angle of the
water to the zero-lift line.
"""

from __future__ import annotations

import math
from typing import Final

import numpy as np
from numpy.typing import NDArray

__all__ = ["COVER_RAD", "START_MARGIN", "STEEP_RAD", "TIP_OUT", "VORTEX_DEPTH",
           "strut_return_froude", "strut_start_angle", "tip_return_angle", "tip_start_angle",
           "vortex_reach"]

Values = float | NDArray[np.float64]

START_MARGIN: Final = 1.1
"""The margin of a start over the return, at least: of `Fn_h` for a strut, of the angle for a foil
part that gets the air of its strut. No source (choice): it stops a start where the air cannot
stay, and gives a loop between the start and the return."""
TIP_OUT: Final = 0.3
"""The height of a tip above the water, in the largest chord of the whole foil, from which its
half can start. Fit (`bot2025`, `hauville2024`). Both divide the height by the chord at the
centre of the wing. A flight has the mean chord of the half in `Fr_c` (choice; the tests have the
chord at the centre there too). This makes the start limit of an elliptic wing of 0.125 m at 7
m/s about 7 % low: 4.75 in place of 5.14 deg."""
STEEP_RAD: Final = math.radians(45.0)
"""The heel from which no tip starts. No source (choice): no start was measured at 50 and 60 deg,
and there is no test between 30 and 50 deg."""
VORTEX_DEPTH: Final = 0.1
"""Air reaches the tip vortex when the depth of the tip, in chords, is less than
`VORTEX_DEPTH Fr_c C`. Fit to the air seen in the vortex of a T-foil (`ashworthbriggs2018`). The
short foil of `brentjes1964` has 0.3."""
COVER_RAD: Final = math.radians(9.0)
"""The angle to the zero-lift line above which the air of the vortex covers the foil. Fit to the
points of `near_tips.json`: 8.3 deg stayed wet, 9.8 deg had air. It is for speeds up to about 12
m/s: at 22 to 24 m/s smaller angles had air (`ramsen1957`)."""


def strut_start_angle(sigma_v: Values) -> Values:
    """`min(21 deg, 28 deg sigma_v)`: fit to 495 measured starts and 178 wet points."""
    return np.radians(np.minimum(21.0, 28.0 * sigma_v))


def strut_return_froude(load: Values, depth_ratio: Values) -> Values:
    """The `Fn_h` below which the air goes away (`harwood2016` eq. 4.5, as printed), `A = h/c`:

        (pi/4) sqrt{(pi/2 A^4 - 4 A^3 + 18 A^2 + 8 A) / [2.31 C (pi A^3 - 2 pi A^2 + 3 pi A + 4)]}

    `load`: `C`; at 0 or below the air cannot stay and the value is `inf`. `depth_ratio` above 0."""
    a = depth_ratio
    above = (((math.pi / 2.0 * a - 4.0) * a + 18.0) * a + 8.0) * a
    below = 2.31 * (((a - 2.0) * a + 3.0) * math.pi * a + 4.0)
    dry = np.less_equal(load, 0.0)
    froude = math.pi / 4.0 * np.sqrt(above / below) / np.sqrt(np.where(dry, 1.0, load))
    return np.where(dry, math.inf, froude)[()]


def tip_start_angle(froude_c: Values) -> Values:
    """`1.3 (2 + 78 / Fr_c^2)` deg, `froude_c` above 0. Fit: the form to `fridsma1963` fig. 6b, the
    factor 1.3 to the tests at 7 m/s (`bot2025`, `hauville2024`)."""
    return np.radians(1.3 * (2.0 + 78.0 / froude_c**2))


def tip_return_angle(froude_c: Values) -> Values:
    """`10 / Fr_c` deg, `froude_c` above 0. Fit to `fridsma1963` fig. 6b only, not tested."""
    return np.radians(10.0 / froude_c)


def vortex_reach(froude_c: Values, load: Values, depth_ratio: Values) -> Values:
    """`VORTEX_DEPTH Fr_c C / (h/c)`: above 1, air reaches the tip vortex.

    `load`: `C`; at 0 or below there is no vortex and the value is 0, also with the tip out of the
    water. `depth_ratio`: of the tip; at 0 or below, with a load above 0, the value is `inf`."""
    dry = np.less_equal(load, 0.0)
    out = np.less_equal(depth_ratio, 0.0)
    reach = VORTEX_DEPTH * froude_c * load / np.where(out, 1.0, depth_ratio)
    return np.where(dry, 0.0, np.where(out, math.inf, reach))[()]
