"""The bands of the GPU engine against the fp64 reference (design 19.27, bands) and the error
that they limit. No source: the bands are numerical (section 13)."""

from __future__ import annotations

from typing import Any

import numpy as np
import warp as wp
from numpy.typing import NDArray

KERNEL_BAND = 2e-5
"""A kernel twin against its reference function: the largest difference of an output over the
largest absolute value of that output."""
RESIDUAL_BAND = 1e-5
"""The solve: the relative residual `|b - A x| / |b|` (2-norm) after its iterations."""
RUN_BAND = 1e-4
"""A march or a captive case on the two engines: a force (moment) component of a part over the
largest force (moment) magnitude of a part in that run."""


def band_error(device_array: wp.array | NDArray[Any], reference: NDArray[Any]) -> float:
    """The largest absolute difference of `device_array` from `reference`, over the largest
    absolute value of `reference`, in fp64. 0 when the two arrays hold zeros only; infinity when
    only `reference` holds zeros only. A value that is not finite gives NaN, and NaN is above
    each band.

    A device array is read with `.numpy()`; a vec3 array (N,) compares with a reference (N, 3),
    a vec3 array (N, 2) with a reference (N, 2, 3). Arrays of other shapes are refused
    (`ValueError`)."""
    values = device_array.numpy() if isinstance(device_array, wp.array) else device_array
    found = np.asarray(values, dtype=np.float64)
    expected = np.asarray(reference, dtype=np.float64)
    if found.shape != expected.shape:
        raise ValueError(f"band_error: shape {found.shape} is not the reference shape "
                         f"{expected.shape}")
    if found.size == 0:
        return 0.0
    difference = float(np.max(np.abs(found - expected)))
    scale = float(np.max(np.abs(expected)))
    if scale == 0.0:
        return 0.0 if difference == 0.0 else float("inf")
    return difference / scale
