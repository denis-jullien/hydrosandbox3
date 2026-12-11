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

    Sources of the rules (design 5.4):
    - amplitude a_ij = sqrt(2 S(w_ij) G(w_ij, theta_j) dw dtheta): `walree1999` eq. 4.25 and
      `fossen2011` eq. 8.66 for one direction; the double sum of `faltinsen2005` eq. 3.69,
      `martin1967` eq. 63 and `perez2005` eq. 2.71 with 2.73 (`perez2005` prints eq. 2.73 with
      the interval outside the root; eq. 2.71 is the rule). Here G dtheta is the weight of
      `spreading.cell_weights`.
    - one random frequency in each interval: `faltinsen2005` 3.3, `perez2005` 2.10,
      `fossen2011` eq. 8.68 (it stops the repeat of the record). The draw for each cell (i, j),
      not for each interval i, is of the designer: two components with one frequency and two
      directions make a pattern that stands still in space, and Hs then changes with the place
      (check K5).
    - the amplitudes are fixed by the spectrum, not random (Rayleigh) as in `dnv2010` 3.3.2.1:
      designer, so that Hs does not change with the seed.
    - the scaling to the exact Hs: designer (the cut of the band and of the direction range
      loses some energy).
    - the phase: uniform from 0 to 2 pi, `dnv2010` 3.3.2.1.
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
    # One own frequency for each cell (i, j): faltinsen2005 3.3, perez2005 2.10, fossen2011
    # eq. 8.68 draw one in each interval; the draw for each cell is of the designer (check K5).
    omega = lo + (np.arange(n_w)[:, None] + u) * dw  # one own frequency for each cell (i, j)
    if resolved.s_max is None:
        weights = np.ones((n_w, n_t))
    else:
        row = cell_weights(omega / w_p, resolved.s_max, n_t)  # (n_w, n_t, n_t)
        weights = np.einsum("ijj->ij", row)  # weight of cell j at the frequency of cell (i, j)
    spectrum = jonswap(
        omega, resolved.significant_height_m, resolved.peak_period_s, resolved.peak_factor
    )
    # a = sqrt(2 S G dtheta dw): walree1999 eq. 4.25, fossen2011 eq. 8.66, faltinsen2005
    # eq. 3.69, martin1967 eq. 63, perez2005 eq. 2.71 with 2.73. Fixed, not Rayleigh as in
    # dnv2010 3.3.2.1: designer (Hs does not change with the seed).
    amplitude = np.sqrt(2.0 * spectrum * weights * dw)
    # Scaled so that 4 sqrt(sum a^2 / 2) = Hs: designer (the cut of the band loses energy).
    amplitude *= (resolved.significant_height_m / 4.0) / np.sqrt(np.sum(amplitude**2) / 2.0)
    toward = resolved.toward_rad + centres[None, :] + 0.0 * omega
    phase = 2.0 * np.pi * v  # uniform from 0 to 2 pi: dnv2010 3.3.2.1
    return amplitude.ravel(), omega.ravel(), toward.ravel(), phase.ravel()
