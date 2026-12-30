"""The cross product of 3-vectors in body or world axes, for the arrays of one step."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray


def cross(a: NDArray[np.float64], b: NDArray[np.float64]) -> NDArray[np.float64]:
    """`a x b` along the last axis of float64 arrays (..., 3) that broadcast: the bits of
    `np.cross`. For two vectors 0.7 us against 14.6 us, for 40 rows 4.7 us against 11.3 us
    (Ryzen 9 5900X, NumPy 2.4, 2026-12-30); one plant step makes about 39 of them."""
    if a.ndim == 1 and b.ndim == 1:
        a0, a1, a2 = a.tolist()
        b0, b1, b2 = b.tolist()
        return np.array([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0])
    a0, a1, a2 = a[..., 0], a[..., 1], a[..., 2]
    b0, b1, b2 = b[..., 0], b[..., 1], b[..., 2]
    first = a1 * b2 - a2 * b1
    out = np.empty((*first.shape, 3))
    out[..., 0] = first
    out[..., 1] = a2 * b0 - a0 * b2
    out[..., 2] = a0 * b1 - a1 * b0
    return out
