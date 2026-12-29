"""The water tunnel test of `brewer1995` (also `brewer1997`): a cavity that closes on the foil.

A symmetric section, 12 % thick, chord 0.305 m, in the 20 inch channel of MIT at 8 m/s. Tables 5.1
and 5.2 of `brewer1995` give the lift and the drag from the speeds on a line round the foil, and K
from three measures. Of the wet row the incidence is 3.25 deg, of the others 3.5 deg.
"""

from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

HEIGHT = 20.0 / 12.0
"""The height of the channel in chords (2.1: 20 inch, chord 12 inch)."""
RE = 2.68e6
"""Fig. 3-7."""
START = 0.02
"""x of the start of the cavity in the test (Table 3.1)."""
TRIP = 0.2
"""x of the turbulator strip on the pressure side (2.1)."""
N_CRIT = 2.623
"""The amplification at transition for 1 % turbulence. `krishnaswamy2000` 5.4 has it from the
manual of the code of Brewer; `brewer1995` does not give his value."""
ALPHA_WET, ALPHA = 3.25, 3.5


class Row(NamedTuple):
    length: float
    cl: float
    cd: float
    k: tuple[float, ...]
    """The channel manometer, the differential manometer, the speed on the cavity."""
    cl_code: float
    cd_code: float
    k_code: tuple[float, ...]
    """The code of `brewer1995`: with and without the boundary layer."""


WET = Row(0.0, 0.3619, 0.0119, (), 0.3682, 0.0102, ())
ROWS = (
    Row(0.1, 0.4064, 0.0164, (1.0203, 1.1215, 1.2041), 0.3930, 0.0172, (0.9871, 1.0578)),
    Row(0.2, 0.4036, 0.0190, (0.9053, 0.9893, 1.0118), 0.4065, 0.0182, (0.8649, 0.9205)),
    Row(0.3, 0.4225, 0.0208, (0.8362, 0.9296, 0.8520), 0.4094, 0.0184, (0.8081, 0.8597)),
    Row(0.4, 0.4621, 0.0261, (0.8132, 0.8784, 0.8651), 0.4247, 0.0183, (0.7974, 0.8379)),
)
LIFT_LIMIT, DRAG_LIMIT, K_LIMIT = 0.05, 0.15, 0.05
"""Gate B of the design of 2026-12-28 (12.3): parts of the measured lift and drag, and how far K may
be outside the three measures."""


def points(n: int = 200) -> NDArray[np.float64]:
    """The section (eq. 2.4) in Selig order. The fit ends at y = 0.0002; a straight line closes the
    trailing edge."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, n + 1)))
    y = 0.1787 * np.sqrt(x) - 0.3997 * x + 0.7611 * x**1.5 - 0.5401 * x**2
    y -= x * y[-1]
    upper = np.stack([x, y], axis=1)
    return np.concatenate([upper[::-1], upper[1:] * [1.0, -1.0]])
