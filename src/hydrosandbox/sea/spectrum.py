"""JONSWAP spectrum and its helper numbers. Source: dnv2010 (DNV-RP-C205, 3.5)."""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

# Same value as hydrosandbox.sim.statics.G_MS2 (this package imports only numpy).
G_MS2: float = 9.80665

# The range of Tp/sqrt(Hs) in which JONSWAP is "a reasonable model": dnv2010 3.5.5.3.
# `peak_factor` uses the same two numbers as its thresholds: that is a second clause,
# dnv2010 3.5.5.5. The numbers are the same, the clauses are two.
JONSWAP_RANGE: tuple[float, float] = (3.6, 5.0)


def peak_factor(significant_height_m: float, peak_period_s: float) -> float:
    """Peak factor gamma from Hs and Tp. Source: dnv2010 3.5.5.5."""
    ratio = peak_period_s / math.sqrt(significant_height_m)
    low, high = JONSWAP_RANGE
    if ratio <= low:
        return 5.0
    if ratio >= high:
        return 1.0
    return math.exp(5.75 - 1.15 * ratio)


def jonswap(
    omega_rads: ArrayLike,
    significant_height_m: float,
    peak_period_s: float,
    peak_factor: float,
) -> NDArray[np.float64]:
    """JONSWAP spectrum S(w) in m^2 s/rad. Source: dnv2010 3.5.5.1 to 3.5.5.3."""
    w = np.asarray(omega_rads, dtype=np.float64)
    if np.any(w < 0.0):
        raise ValueError("omega_rads must not be negative")
    wp = 2.0 * math.pi / peak_period_s
    hs2 = significant_height_m**2
    out = np.zeros_like(w)
    pos = w > 0.0  # S = 0 at w = 0 (no division, no NumPy warning)
    wpos = w[pos]
    # Pierson-Moskowitz part. Source: dnv2010 3.5.5.1.
    s_pm = (5.0 / 16.0) * hs2 * wp**4 * wpos**-5 * np.exp(-1.25 * (wpos / wp) ** -4)
    # Normalisation A = 1 - 0.287 ln(gamma). Source: dnv2010 3.5.5.2.
    a = 1.0 - 0.287 * math.log(peak_factor)
    # Spectral width: the split at w_p, dnv2010 3.5.5.2; the values 0.07 for w <= wp and 0.09
    # above, dnv2010 3.5.5.3.
    sigma = np.where(wpos <= wp, 0.07, 0.09)
    out[pos] = a * s_pm * peak_factor ** np.exp(-0.5 * ((wpos - wp) / (sigma * wp)) ** 2)
    return out


def period_ratios(peak_factor: float) -> tuple[float, float]:
    """Give (Tz/Tp, T1/Tp) for 1 <= gamma < 7. Source: dnv2010 3.5.5.4."""
    g = float(peak_factor)
    if not 1.0 <= g < 7.0:
        raise ValueError("the period relations hold for 1 <= gamma < 7")
    tz = 0.6673 + 0.05037 * g - 0.006230 * g**2 + 0.0003341 * g**3
    t1 = 0.7303 + 0.04936 * g - 0.006556 * g**2 + 0.0003610 * g**3
    return tz, t1


def steepness(significant_height_m: float, peak_period_s: float) -> float:
    """Sea steepness Sp = (2 pi / g) Hs / Tp^2. Source: dnv2010 3.5.4."""
    return 2.0 * math.pi / G_MS2 * significant_height_m / peak_period_s**2


def steepness_limit(peak_period_s: float) -> float:
    """Upper limit of Sp: 1/15 for Tp <= 8 s, 1/25 for Tp >= 15 s, linear between.

    Source: dnv2010 3.5.4.
    """
    if peak_period_s <= 8.0:
        return 1.0 / 15.0
    if peak_period_s >= 15.0:
        return 1.0 / 25.0
    frac = (peak_period_s - 8.0) / (15.0 - 8.0)
    return 1.0 / 15.0 + frac * (1.0 / 25.0 - 1.0 / 15.0)
