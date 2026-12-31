"""Reference formulas of the sources for the validation of the flow solver. NumPy only.

Conventions of all functions in this module:

- `k = omega * b / U` is the reduced frequency with `b` the semichord (`bisplinghoff1955`
  eq. 5-307). It is the same number as `omega * c / (2 * U)`.
- A complex amplitude `A` of a harmonic value is in the real-part convention:
  `value(t) = Re(A * exp(i * omega * t))`.
- The heave `h` is positive downward, the pitch `alpha` is positive nose up and the lift is
  positive up (`bisplinghoff1955` Fig. 5-18 and eq. 5-311).
- `axis_a` is the pitch axis in semichords aft of the midchord: the quarter chord is
  `a = -1/2`, the leading edge `a = -1`.
- The gust of `sears_lift` is `w_G * exp(i * omega * (t - x / U))`, positive up, with `x` aft of
  the midchord (`bisplinghoff1955` eq. 5-374): its phase is that of the gust at the midchord.

The Bessel functions are numerical quadratures of their integral forms (mathematical
identities, not physics). The Wagner function is a quadrature of the Theodorsen function.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidDefinition

_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(16)
"""Gauss-Legendre nodes on [-1, 1] and their weights, 16 points for each panel (read-only)."""
_NODES.flags.writeable = False
_WEIGHTS.flags.writeable = False

_PHASE_PER_PANEL = 4.0
"""The largest change of the phase of an oscillating integrand on one panel, rad. The 16-point
rule integrates `exp(i theta)` over 4 rad to round-off."""

_DECAY = 40.0
"""The second integral of `bessel_y` stops where `x sinh(t)` is this value: `exp(-40)` is
4e-18."""

_DECAY_PANELS = 16
"""The panel count of the second integral of `bessel_y`."""

_WAGNER_K = (1e-8, 1e3)
"""The interval of the reduced frequency in the quadrature of `wagner`. The two parts that the
quadrature does not include, at s = 0: below 1e-8, about -1.2e-7 of phi (`G / k` is near
`ln(k / 2) + 0.58` there); above 1e3, about -8e-5 (`G` is near `-1 / (8 k)` there). At a larger
s, each part is smaller, because there the integrand oscillates."""

_WAGNER_POINTS_PER_DECADE = 200
"""Points for each decade of k in the quadrature of `wagner` (geometric grid, step 1.2 %)."""

_SMALL_Z = 1e-2
"""Below this `z`, `(sin z - z cos z) / z^2` comes from its series, to stop cancellation."""


def bessel_j(order: int, x: ArrayLike) -> NDArray[np.float64]:
    """The Bessel function of the first kind `J_n(x)`, `n` 0 or 1, `x > 0`.

    Quadrature of `J_n(x) = (1 / pi) Integral_0^pi cos(n t - x sin t) dt` (an identity), with
    16-point Gauss-Legendre panels, enough panels to follow the oscillation.
    """
    values = _positive(x, order, "bessel_j")
    return _oscillating(values, order, np.cos)


def bessel_y(order: int, x: ArrayLike) -> NDArray[np.float64]:
    """The Bessel function of the second kind `Y_n(x)`, `n` 0 or 1, `x > 0`.

    Quadrature of the identity `Y_n(x) = (1 / pi) Integral_0^pi sin(x sin t - n t) dt -
    (1 / pi) Integral_0^inf (e^{n t} + (-1)^n e^{-n t}) e^{-x sinh t} dt`. The second integral
    stops at `x sinh t = 40`.
    """
    values = _positive(x, order, "bessel_y")
    first = _oscillating(values, order, lambda phase: -np.sin(phase))
    flat = values.reshape(-1)
    stop = np.arcsinh(_DECAY / flat)
    t, w = _panels(np.zeros_like(flat), stop, _DECAY_PANELS)
    sign = 1.0 if order % 2 == 0 else -1.0
    weight = np.exp(order * t) + sign * np.exp(-order * t)
    second = np.sum(w * weight * np.exp(-flat[:, None] * np.sinh(t)), axis=1) / math.pi
    return first - second.reshape(values.shape)


def theodorsen(k: ArrayLike) -> NDArray[np.complex128]:
    """The Theodorsen function `C(k) = F(k) + i G(k)`, `k > 0`.

    `C(k) = H1(k) / (H1(k) + i H0(k))` with the Hankel functions of the second kind
    `Hn(k) = Jn(k) - i Yn(k)`: `bisplinghoff1955` eq. 5-309 and 5-310. `k` is the reduced
    frequency on the semichord (eq. 5-307).
    """
    values = _positive(k, 0, "theodorsen")
    h0 = bessel_j(0, values) - 1j * bessel_y(0, values)
    h1 = bessel_j(1, values) - 1j * bessel_y(1, values)
    return np.asarray(h1 / (h1 + 1j * h0), dtype=np.complex128)


def theodorsen_lift(
    k: float,
    *,
    heave_m: complex = 0,
    pitch_rad: complex = 0,
    axis_a: float,
    semichord_m: float,
    speed_ms: float,
    density_kgm3: float,
) -> complex:
    """The complex amplitude of the lift for each metre of span of a 2-D thin airfoil in
    harmonic heave and pitch, N/m, positive up.

    The motion is `h = heave_m e^{i w t}` (positive down) and `alpha = pitch_rad e^{i w t}`
    (positive nose up) about the axis `axis_a` (semichords aft of the midchord), with
    `w = k U / b` (`bisplinghoff1955` eq. 5-307). The lift is `bisplinghoff1955` eq. 5-311:
    `L = pi rho b^2 [h'' + U alpha' - b a alpha''] + 2 pi rho U b C(k) [h' + U alpha +
    b (1/2 - a) alpha']`, with `d/dt = i w` on each amplitude.
    """
    b, u, rho, a = semichord_m, speed_ms, density_kgm3, axis_a
    omega = k * u / b
    c = complex(theodorsen(k))
    h, alpha = complex(heave_m), complex(pitch_rad)
    rate_h, rate_alpha = 1j * omega * h, 1j * omega * alpha
    accel_h, accel_alpha = -(omega**2) * h, -(omega**2) * alpha
    added = math.pi * rho * b**2 * (accel_h + u * rate_alpha - b * a * accel_alpha)
    circulatory = 2.0 * math.pi * rho * u * b * c * (
        rate_h + u * alpha + b * (0.5 - a) * rate_alpha
    )
    return complex(added + circulatory)


def theodorsen_flap_lift(
    k: float,
    *,
    flap_rad: complex,
    flap_chord_ratio: float,
    semichord_m: float,
    speed_ms: float,
    density_kgm3: float,
) -> complex:
    """The complex amplitude of the lift for each metre of span of a 2-D thin airfoil whose flap
    is in harmonic motion, N/m, positive up. The airfoil itself does not move.

    The motion is `beta = flap_rad e^{i w t}` (positive trailing edge down) with `w = k U / b`.
    The lift is minus the force P (positive down) of `theodorsen1935` eq. XVIII with only the terms
    of beta: `L = rho b^2 (-U T4 beta' - T1 b beta'') + 2 pi rho U b C(k) [T10 U beta / pi +
    b T11 beta' / (2 pi)]`. T1, T4, T10 and T11 are the constants of that report for the hinge at
    `c = 1 - 2 flap_chord_ratio` (semichords aft of the midchord).
    """
    b, u, rho = semichord_m, speed_ms, density_kgm3
    c = 1.0 - 2.0 * flap_chord_ratio
    root, arc = math.sqrt(1.0 - c * c), math.acos(c)
    t1 = -root * (2.0 + c * c) / 3.0 + c * arc
    t4 = -arc + c * root
    t10 = root + arc
    t11 = arc * (1.0 - 2.0 * c) + root * (2.0 - c)
    omega = k * u / b
    beta = complex(flap_rad)
    rate, accel = 1j * omega * beta, -(omega**2) * beta
    added = rho * b**2 * (-u * t4 * rate - t1 * b * accel)
    circulatory = 2.0 * math.pi * rho * u * b * complex(theodorsen(k)) * (
        t10 * u * beta / math.pi + b * t11 * rate / (2.0 * math.pi)
    )
    return complex(added + circulatory)


def sears_lift(
    k: float, *, gust_ms: complex, semichord_m: float, speed_ms: float, density_kgm3: float
) -> complex:
    """The complex amplitude of the lift for each metre of span of a 2-D thin airfoil in a
    sinusoidal gust, N/m, positive up.

    The gust is `w_G e^{i w (t - x / U)}` with `w_G = gust_ms`, positive up, `x` aft of the
    midchord (`bisplinghoff1955` eq. 5-374). The lift is eq. 5-376:
    `L = 2 pi rho U b w_G {C(k) [J0(k) - i J1(k)] + i J1(k)}`.
    """
    b, u, rho = semichord_m, speed_ms, density_kgm3
    c = complex(theodorsen(k))
    j0, j1 = float(bessel_j(0, k)), float(bessel_j(1, k))
    sears = c * (j0 - 1j * j1) + 1j * j1
    return complex(2.0 * math.pi * rho * u * b * complex(gust_ms) * sears)


def wagner(s: ArrayLike) -> NDArray[np.float64]:
    """The Wagner function `phi(s)`: the lift after a step of incidence over its steady value,
    `s` the distance travelled in semichords, `s >= 0`.

    `phi(s) = 1 + (2 / pi) Integral_0^inf (G(k) / k) cos(k s) dk` with `C = F + i G`:
    `bisplinghoff1955` eq. 5-369. Quadrature: `G(k) / k` linear between the points of a
    geometric grid of `k` from 1e-8 to 1e3, the product with `cos(k s)` integrated exactly on
    each interval (Filon).
    """
    values = np.asarray(s, dtype=np.float64)
    if not np.all(np.isfinite(values) & (values >= 0.0)):
        raise InvalidDefinition(
            "wagner: each s must be finite and >= 0", data={"function": "wagner"}
        )
    low, high = _WAGNER_K
    count = round(math.log10(high / low) * _WAGNER_POINTS_PER_DECADE) + 1
    k = np.geomspace(low, high, count)
    f = theodorsen(k).imag / k
    middle, half = 0.5 * (k[1:] + k[:-1]), 0.5 * (k[1:] - k[:-1])
    mean, slope = 0.5 * (f[1:] + f[:-1]), (f[1:] - f[:-1]) / (k[1:] - k[:-1])
    flat = values.reshape(-1, 1)
    z = half * flat
    # Integral over [m - h, m + h] of (A + B u) cos((m + u) s) du, u = k - m.
    even = 2.0 * half * np.sinc(z / math.pi)
    odd = 2.0 * half**2 * _sin_minus_z_cos(z)
    integral = np.sum(mean * np.cos(middle * flat) * even - slope * np.sin(middle * flat) * odd,
                      axis=1)
    return (1.0 + 2.0 / math.pi * integral).reshape(values.shape)


def elliptic_lift_slope(aspect_ratio: float) -> float:
    """The lift slope of an untwisted elliptic wing of thin sections, per radian:
    `2 pi / (1 + 2 / AR)`. Lifting-line theory, `katz1991` Eq. 8.36 (section slope 2 pi)."""
    _check_aspect_ratio(aspect_ratio, "elliptic_lift_slope")
    return 2.0 * math.pi / (1.0 + 2.0 / aspect_ratio)


def elliptic_induced_drag(cl: float, aspect_ratio: float) -> float:
    """The induced drag coefficient of an elliptic wing: `CL^2 / (pi AR)`. Lifting-line theory,
    `katz1991` Eq. 8.37."""
    _check_aspect_ratio(aspect_ratio, "elliptic_induced_drag")
    return cl**2 / (math.pi * aspect_ratio)


def flap_effectiveness(flap_chord_ratio: float) -> float:
    """The steady `d(alpha) / d(beta)` of a plain flap on a 2-D thin airfoil: the incidence that
    gives the lift of a flap angle `beta`, per unit of `beta`.

    The steady part of `bisplinghoff1955` eq. 5-298: `(sqrt(1 - c^2) + arccos(c)) / pi` with
    the hinge at `c` semichords aft of the midchord, `c = 1 - 2 * flap_chord_ratio`. A positive
    flap angle moves the trailing edge down, as a positive incidence does.
    """
    if not (math.isfinite(flap_chord_ratio) and 0.0 <= flap_chord_ratio <= 1.0):
        raise InvalidDefinition(
            f"flap_effectiveness: flap_chord_ratio={flap_chord_ratio!r} is not in 0 to 1 (the "
            "flap chord over the chord)",
            data={"function": "flap_effectiveness", "flap_chord_ratio": flap_chord_ratio},
        )
    c = 1.0 - 2.0 * flap_chord_ratio
    return (math.sqrt(1.0 - c * c) + math.acos(c)) / math.pi


# Checks and quadrature


def _check_aspect_ratio(aspect_ratio: float, name: str) -> None:
    if not (math.isfinite(aspect_ratio) and aspect_ratio > 0.0):
        raise InvalidDefinition(
            f"{name}: aspect_ratio={aspect_ratio!r} must be finite and > 0",
            data={"function": name, "aspect_ratio": aspect_ratio},
        )


def _positive(x: ArrayLike, order: int, name: str) -> NDArray[np.float64]:
    values = np.asarray(x, dtype=np.float64)
    if order not in (0, 1):
        raise InvalidDefinition(
            f"{name}: order {order!r} is not 0 or 1", data={"function": name, "order": order}
        )
    if not np.all(np.isfinite(values) & (values > 0.0)):
        raise InvalidDefinition(
            f"{name}: each argument must be finite and > 0", data={"function": name}
        )
    return values


def _panels(
    start: NDArray[np.float64], stop: NDArray[np.float64], count: int
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Nodes and weights `(len(start), count * 16)` of `count` equal Gauss-Legendre panels
    from each `start` to each `stop`."""
    width = (stop - start) / count
    left = start[:, None] + width[:, None] * np.arange(count)
    nodes = left[:, :, None] + 0.5 * width[:, None, None] * (_NODES + 1.0)
    weights = np.broadcast_to(0.5 * width[:, None, None] * _WEIGHTS, nodes.shape)
    return nodes.reshape(len(start), -1), weights.reshape(len(start), -1)


def _oscillating(
    values: NDArray[np.float64],
    order: int,
    kernel: Callable[[NDArray[np.float64]], NDArray[np.float64]],
) -> NDArray[np.float64]:
    """`(1 / pi) Integral_0^pi kernel(n t - x sin t) dt` for each `x`.

    The panel count grows with `x` so that the phase changes by 4 rad or less on one panel.
    The values with the same count, rounded up to a power of 2, go in one array.

    Range of use: the time and the memory grow linearly with `x`. A value of `x` needs
    `16 * 2^ceil(log2((x + 1) pi / 4))` nodes, and each array of the sum holds 8 bytes for each
    node of each value of the group: 1 MB for one value at `x = 1e4` (the largest argument
    that the tests use), 17 MB at `x = 1e5`. `wagner` uses `x` up to 1e3: its largest group
    (38 values) needs 5 MB for each array.
    """
    flat = values.reshape(-1)
    out = np.empty_like(flat)
    needed = np.ceil((flat + order) * math.pi / _PHASE_PER_PANEL)
    groups = 2 ** np.ceil(np.log2(np.maximum(needed, 1.0))).astype(np.int64)
    for count in np.unique(groups):
        chosen = groups == count
        x = flat[chosen]
        t, w = _panels(np.zeros_like(x), np.full_like(x, math.pi), int(count))
        out[chosen] = np.sum(w * kernel(order * t - x[:, None] * np.sin(t)), axis=1) / math.pi
    return out.reshape(values.shape)


def _sin_minus_z_cos(z: NDArray[np.float64]) -> NDArray[np.float64]:
    """`(sin z - z cos z) / z^2`, with its series `z / 3 - z^3 / 30 + z^5 / 840` for small `z`."""
    small = np.abs(z) < _SMALL_Z
    safe = np.where(small, 1.0, z)
    direct = (np.sin(safe) - safe * np.cos(safe)) / safe**2
    series = z / 3.0 - z**3 / 30.0 + z**5 / 840.0
    return np.where(small, series, direct)
