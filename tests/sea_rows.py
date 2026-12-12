"""The host sum of the harmonic rows of `sea.frame.rows` at body points: the oracle of K6
(`tests/sea/test_frame.py`) and the host twin of the device sum `_sea_kernels.sea_velocity`.
Only the tests call these functions, so they are here and not in `src` (Minor 9 of the final
review of plan B).

Source of the formulas: walree1999 eq. 4.23 to 4.25, through the rows. Axes: body FSD (+x
forward, +y starboard, +z down). The height is positive up.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.sea.frame import _COSINE, _DECAY, _HEIGHT, _PHASE, _SINE, _WAVE


def _psi(table: NDArray[np.float64], points_body: NDArray[np.float64]) -> NDArray[np.float64]:
    """The phase (P, N) in rad of each row at each body point: `wave . point + phase`."""
    return points_body @ table[:, _WAVE].T + table[:, _PHASE][None, :]


def row_velocity(
    table: NDArray[np.float64], points_body: ArrayLike, depth_m: ArrayLike
) -> NDArray[np.float64]:
    """The water velocity (P, 3) in body axes at the body points (P, 3) from the rows. A depth
    below 0 is read as 0."""
    points = np.asarray(points_body, dtype=np.float64)
    # A depth below 0 is read as 0.
    clipped_m = np.maximum(
        np.broadcast_to(np.asarray(depth_m, dtype=np.float64), (len(points),)), 0.0
    )
    psi_rad = _psi(table, points)
    # `decay` is a ratio (no unit): exp(-k h), k in rad/m, h in m.
    decay = np.exp(-table[None, :, _DECAY] * clipped_m[:, None])
    return (decay * np.cos(psi_rad)) @ table[:, _COSINE] + (
        decay * np.sin(psi_rad)
    ) @ table[:, _SINE]


def row_height(table: NDArray[np.float64], points_body: ArrayLike) -> NDArray[np.float64]:
    """The sea height (P,) at the body points (P, 3) from the rows."""
    psi_rad = _psi(table, np.asarray(points_body, dtype=np.float64))
    return np.cos(psi_rad) @ table[:, _HEIGHT]
