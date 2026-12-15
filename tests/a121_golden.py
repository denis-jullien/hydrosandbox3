"""The golden data of the A121 tracker and the depth filter of the firmware, for the tests.

Origin of the data: `tests/data/sensors/SOURCE.md`. The filter is `a121_distance_init` (the
triangle weights) and `a121_distance_process` (zero padded, then the amplitude) of
`drivers/a121/a121_distance.c`, with `step_length_points` 4 and `peak_width_points` 104.
"""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

GOLDEN_PATH = (
    Path(__file__).parent / "data" / "sensors" / "a121_golden" / "golden_a121_distance.npz"
)
STEP_LENGTH_POINTS = 4
PEAK_WIDTH_POINTS = 104


def load_golden() -> dict[str, NDArray]:
    with np.load(GOLDEN_PATH) as g:
        return {k: g[k] for k in g.files}


def depth_filter() -> NDArray[np.float32]:
    """The weights of `a121_distance_init` (a triangle that sums to 1), in float32."""
    n = (PEAK_WIDTH_POINTS // STEP_LENGTH_POINTS) | 1
    mid = (n + 1) // 2
    w = np.array([i + 1 if i < mid else n - i for i in range(n)], dtype=np.float32)
    total = np.float32(0.0)
    for v in w:  # the C code adds in this order, in float32
        total = np.float32(total + v)
    return (w / total).astype(np.float32)


def amplitude_of(iq: NDArray[np.float32]) -> NDArray[np.float32]:
    """The filtered amplitude of IQ sweeps (..., points, 2): the filter loop of the C code, with
    the same order of the sums."""
    w = depth_filter()
    n = w.size
    offset = n // 2
    points = iq.shape[-2]
    re = np.zeros(iq.shape[:-1], dtype=np.float32)
    im = np.zeros(iq.shape[:-1], dtype=np.float32)
    for j in range(n):
        shift = j - offset  # a_index = i + shift
        lo, hi = max(0, -shift), min(points, points - shift)
        re[..., lo:hi] += iq[..., lo + shift : hi + shift, 0] * w[j]
        im[..., lo:hi] += iq[..., lo + shift : hi + shift, 1] * w[j]
    return np.hypot(re, im).astype(np.float32)
