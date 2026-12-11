"""Directional spreading of the sea. Source: goda1978 eq. 13 to 15, dnv2010 3.5.8."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike, NDArray


def goda_s(frequency_ratio: ArrayLike, s_max: float) -> NDArray[np.float64]:
    """Spreading exponent S for the ratio w/w_p (the same for f/f_p).

    S = s_max (w/w_p)^5 for the ratio <= 1, and s_max (w/w_p)^-2.5 above.
    Source: goda1978 eq. 15.
    """
    r = np.asarray(frequency_ratio, dtype=np.float64)
    if np.any(r <= 0.0):
        raise ValueError("frequency_ratio must be positive")
    return s_max * np.where(r <= 1.0, r**5, r**-2.5)


def cell_directions(cells: int) -> tuple[NDArray[np.float64], float]:
    """Give the cell centres (rad) and the cell width (rad).

    The cells cover -pi/2 to pi/2 about the main direction.
    Source for the range: dnv2010 3.5.8.4.
    """
    if cells < 1:
        raise ValueError("cells must be at least 1")
    width = math.pi / cells
    centres = -math.pi / 2.0 + width * (np.arange(cells, dtype=np.float64) + 0.5)
    return centres, width


def cell_weights(frequency_ratio: ArrayLike, s_max: float, cells: int) -> NDArray[np.float64]:
    """Weight of each direction cell, shape (..., cells). Each row sums to 1.

    The weight is cos(theta_j / 2)^(2 S) with S from goda_s, divided by its sum over the
    cells. Source for the form: goda1978 eq. 13 and 14. The sum over the cells in place of
    the integral of goda1978 eq. 14 is of the designer (spec 5.4): it gives exact
    normalisation for any number of cells.
    """
    s = goda_s(frequency_ratio, s_max)
    centres, _ = cell_directions(cells)
    raw = np.cos(centres / 2.0) ** (2.0 * s[..., np.newaxis])
    return raw / raw.sum(axis=-1, keepdims=True)


def s_max_from_spread(spread_deg: float) -> float:
    """Give s_max from the directional spread: 2 / spread_rad^2 - 1.

    Source: innocenti2021 eq. A4, with the moment s/(s+1) of cos^2s(theta/2).
    """
    if not spread_deg > 0.0:
        raise ValueError("spread_deg must be positive")
    s = 2.0 / math.radians(spread_deg) ** 2 - 1.0
    if s < 0.0:
        raise ValueError("the spread is too wide for this form: s would be below 0")
    return s
