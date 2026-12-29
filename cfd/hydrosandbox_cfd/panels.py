"""Constant sources and dipoles on straight panels round a section, with Green's formula and
Morino's Kutta condition (`kinnas1993` eq. 13 and 15), free or in a channel.

A point is a complex number x + i y. A closed line starts at the lower trailing edge and goes round
the nose to the upper trailing edge, so its normal points into the flow. The chord is 1, the speed
is 1 and the flow goes along x.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.interpolate import CubicSpline

type Real = NDArray[np.float64]
type Plane = NDArray[np.complex128]


def influence(at: Plane, z1: Plane, z2: Plane, height: float | None) -> tuple[Real, Real]:
    """The integrals of `ln R` and of `d ln R / dn` over each panel (columns) at each point (rows).
    The normal is on the left side of the way from `z1` to `z2`. The channel has walls at y = 0 and
    `height`: its images are a closed form."""
    size = np.abs(z2 - z1)
    along = (z2 - z1) / size
    first: Plane = np.asarray((at[:, None] - z1) / along, dtype=np.complex128)
    last: Plane = np.asarray(first - size, dtype=np.complex128)
    # A point on its own panel is on the line: the dipole integral has no value of its own there.
    first = np.where(np.abs(first.imag) < 1e-14, first.real, first)
    last = np.where(np.abs(last.imag) < 1e-14, last.real, last)
    source = (first * np.log(first) - last * np.log(last)).real - size
    dipole = -np.angle(last / first)
    dipole = np.where((first.imag == 0.0) & (first.real > 0.0) & (last.real < 0.0), 0.0, dipole)
    if height is None:
        return source, dipole
    a, normal = 0.5 * np.pi / height, 1j * along
    for g, w in zip(*np.polynomial.legendre.leggauss(2), strict=True):
        point, weight = z1 + 0.5 * (1.0 + g) * size * along, 0.5 * w * size
        u = a * (at[:, None] - point)
        near = np.abs(u) < 1e-3
        safe = np.where(near, 1.0, u)
        source = source + weight * np.log(np.abs(2.0 * a * np.where(near, 1.0 + u**2 / 6.0,
                                                                    np.sinh(safe) / safe)))
        slope = a * np.where(near, u / 3.0, 1.0 / np.tanh(safe) - 1.0 / safe)
        dipole = dipole - weight * (normal * slope).real
        v = a * (at[:, None] - point.conj())
        source = source + weight * np.log(np.abs(2.0 * np.sinh(v)))
        dipole = dipole - weight * (normal.conj() * a / np.tanh(v)).real
    return source, dipole


def wake(at: Plane, end: complex, height: float | None) -> Real:
    """The integral of `d ln R / dn` over the straight wake from `end` to infinity."""
    if height is None:
        return np.angle(end - at)
    a = np.pi / height
    return (np.angle(1.0 - np.exp(a * (at - end)))
            - np.angle(1.0 - np.exp(a * (at - np.conj(end)))))


@dataclass(frozen=True)
class Panels:
    middle: Plane
    size: Real
    normal: Plane
    ends: Real
    """The length of the way at the panel ends."""
    way: Real
    """The length of the way at the panel middles."""
    dipole: Real
    source: Real


def closed_line(z: Plane, height: float | None) -> Panels:
    """The equation `dipole @ phi = source @ dphi/dn` for a closed line with its wake."""
    step = np.diff(z)
    size, middle = np.abs(step), 0.5 * (z[1:] + z[:-1])
    source, dipole = influence(middle, z[:-1], z[1:], height)
    dipole[np.diag_indices(len(size))] += np.pi
    behind = wake(middle, z[0], height)
    dipole[:, -1] += behind
    dipole[:, 0] -= behind
    ends = np.concatenate([[0.0], np.cumsum(size)])
    return Panels(middle, size, 1j * step / size, ends, 0.5 * (ends[1:] + ends[:-1]),
                   dipole, source)


def to_zero(distance: Real) -> Real:
    """The weights that extrapolate the potential to the start of a cavity, after the part with the
    speed of the cavity is taken away. The rest goes with the powers 0, 3/2, 2 and 5/2 of the
    distance: at a free streamline the angle of the flow goes with the root of the distance."""
    d = np.abs(distance) / np.abs(distance).max()
    return np.linalg.inv(d[:, None] ** np.array([0.0, 1.5, 2.0, 2.5])[: len(d)])[0]


def both_ends(n: int, power: float = 1.0) -> Real:
    """`n + 1` values from 0 to 1, close together at both ends; at 1 more with `power`."""
    return 1.0 - np.cos(np.linspace(0.0, 0.5 * np.pi, n + 1)) ** (2.0 * power)


def turned(z: Plane, alpha_deg: float, height: float | None) -> Plane:
    """From the frame of the chord to the frame of the flow."""
    middle = 0.0 if height is None else 0.5j * height
    return (z - 0.25) * np.exp(-1j * np.radians(alpha_deg)) + middle


def loads(pressure: Real, p: Panels, which: NDArray[np.intp],
           height: float | None) -> tuple[float, float, float]:
    """Lift, drag and moment of a pressure on some panels."""
    force = -pressure * p.normal[which] * p.size[which]
    arm = p.middle[which] - (0.0 if height is None else 0.5j * height)
    return (float(force.imag.sum()), float(force.real.sum()),
            float(-(arm.conj() * force).imag.sum()))


def curve(way: Real, z: Plane) -> Any:
    """A smooth curve through the points; a straight line for two of them."""
    if len(z) < 4:
        return lambda s: np.interp(s, way, z.real) + 1j * np.interp(s, way, z.imag)
    return CubicSpline(way, z)


def chord(z: Plane, alpha_deg: float, height: float | None) -> Real:
    """x along the chord."""
    centre = 0.0 if height is None else 0.5j * height
    return ((z - centre) * np.exp(1j * np.radians(alpha_deg))).real + 0.25
