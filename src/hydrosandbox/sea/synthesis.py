"""The components of one system: a frozen set of regular waves from one seed.

The algorithm fixes the digest of each sea, so do not change the order of the draws, the
shapes or the C-order ravel. Spectrum: dnv2010 3.5.5. Spreading: goda1978 eq. 13 to 15.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.sea.spectrum import jonswap
from hydrosandbox.sea.spreading import cell_directions, cell_weights
from hydrosandbox.sea.systems import Resolved, band_limits


def band(resolved: Resolved) -> tuple[float, float]:
    """Give (0.5 w_p, min(4 w_p, sqrt(2 g / Hs))) in rad/s. Sources: see `band_limits`."""
    return band_limits(resolved.significant_height_m, resolved.peak_period_s)


def components(
    resolved: Resolved, rng: np.random.Generator
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    """Give amplitude_m, omega_rads, toward_rad and phase_rad, each (frequencies * directions,).

    Each component has its own frequency, drawn in its frequency cell (stratified), so no two
    frequencies are equal. The amplitudes are scaled so that 4 sqrt(m0) = Hs exactly.
    """
    lo, hi = band(resolved)
    if not hi > lo:
        raise ValueError("the band of the system is empty: sqrt(2 g / Hs) is below 0.5 w_p")
    n_w, n_t = resolved.frequencies, resolved.directions
    w_p = 2.0 * math.pi / resolved.peak_period_s
    dw = (hi - lo) / n_w
    centres, _ = cell_directions(n_t)
    u = rng.random((n_w, n_t))  # first draw: the place in the interval
    v = rng.random((n_w, n_t))  # second draw: the phase
    omega = lo + (np.arange(n_w)[:, None] + u) * dw  # one own frequency for each cell (i, j)
    if resolved.s_max is None:
        weights = np.ones((n_w, n_t))
    else:
        row = cell_weights(omega / w_p, resolved.s_max, n_t)  # (n_w, n_t, n_t)
        weights = np.einsum("ijj->ij", row)  # weight of cell j at the frequency of cell (i, j)
    spectrum = jonswap(
        omega, resolved.significant_height_m, resolved.peak_period_s, resolved.peak_factor
    )
    amplitude = np.sqrt(2.0 * spectrum * weights * dw)
    amplitude *= (resolved.significant_height_m / 4.0) / np.sqrt(np.sum(amplitude**2) / 2.0)
    toward = resolved.toward_rad + centres[None, :] + 0.0 * omega
    phase = 2.0 * np.pi * v
    return amplitude.ravel(), omega.ravel(), toward.ravel(), phase.ravel()
