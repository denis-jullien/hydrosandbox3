"""Surface loft: a closed surface of a foil, a strut or a pod.

The loft is in body axes at zero joint angles, as the lattice. No frame pose is applied here.

Lifting part: one closed loop of `around` points at each span station `eta`. A loop goes from
the trailing edge over the upper surface to the leading edge, then over the lower surface back
to the trailing edge. The x stations are cosine-spaced from the leading-edge point of the
section (its smallest x) to the trailing edge, and are the same on the two surfaces. The leading
edge, the chord, the twist and the airfoil at a station follow the lattice: linear between two
sections, the airfoil of the nearer section. Quads join two loops. At each tip, quads join the
upper and the lower point of two successive x stations. The leading-edge point and a closed
trailing edge are two points at one position: their faces have zero area, and each edge is
shared by two faces.

Pod: one ring of `around` points at each station, a point on the axis at the nose and at the
tail. Triangles join the end points to the end rings. The axis goes from the nose along -x.

The faces are oriented so that their normals point out of a part of positive thickness. Then
the volume by the divergence theorem is positive. Nothing flips a face to make it positive.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.definition._checks import (
    _owner,  # pyright: ignore[reportPrivateUsage]
    _refused,  # pyright: ignore[reportPrivateUsage]
)
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Strut
from hydrosandbox.mesh.lattice import _station_axes  # pyright: ignore[reportPrivateUsage]
from hydrosandbox.mesh.plan import part_owner, station_eta

_THICKNESS_X = (0.05, 0.9)
"""Range of x/c in which `min_thickness_m` measures a lifting part."""


def _read_only(values: ArrayLike, dtype: type) -> NDArray[np.generic]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class Loft:
    """The closed surface of one part. The arrays are read-only copies.

    - `points` (n, 3): body axes at zero joint angles.
    - `quads` (m, 4) and `tris` (k, 3): point indices, normals out of the part.
    - `pairs` (p, 2): the point pairs that `min_thickness_m` measures. Lifting part: the upper
      and the lower point of each x/c from 0.05 to 0.9. Pod: two opposite points of each ring.

    A loft is a computed value: it compares and hashes by identity.
    """

    part: str
    points: NDArray[np.float64]
    quads: NDArray[np.int64]
    tris: NDArray[np.int64]
    pairs: NDArray[np.int64]

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", _read_only(self.points, np.float64).reshape(-1, 3))
        object.__setattr__(self, "quads", _read_only(self.quads, np.int64).reshape(-1, 4))
        object.__setattr__(self, "tris", _read_only(self.tris, np.int64).reshape(-1, 3))
        object.__setattr__(self, "pairs", _read_only(self.pairs, np.int64).reshape(-1, 2))

    def volume_m3(self) -> float:
        """The signed volume by the divergence theorem. Each quad is two triangles."""
        p = self.points - np.mean(self.points, axis=0)
        q = self.quads
        triangles = np.concatenate((self.tris, q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
        a, b, c = p[triangles[:, 0]], p[triangles[:, 1]], p[triangles[:, 2]]
        return float(np.sum(a * np.cross(b, c)) / 6.0)

    def min_thickness_m(self) -> float:
        """The smallest distance between the two points of a pair, 0.0 if there is no pair."""
        if self.pairs.shape[0] == 0:
            return 0.0
        gap = self.points[self.pairs[:, 0]] - self.points[self.pairs[:, 1]]
        return float(np.min(np.linalg.norm(gap, axis=1)))


def loft(part: Foil | Strut | Pod, *, around: int = 40, eta: ArrayLike | None = None) -> Loft:
    """Make the closed surface of `part`.

    `around` is the number of points of each loop or ring: an even integer, 8 or more. `eta` is
    the span stations of a lifting part, from 0 to 1, increasing; with None, the section
    stations. A pod takes no `eta`.
    """
    site = caller_site()
    if isinstance(part, Pod):
        owner = _owner("pod", part.name)
        _around(owner, around, site)
        if eta is not None:
            raise _refused(owner, "a pod takes no eta", site, field="eta")
        return _pod_loft(part, around)
    if not isinstance(part, Foil | Strut):
        raise TypeError(f"loft: the part is {type(part).__name__}, give a Foil, a Strut or a Pod")
    owner = part_owner(part)
    _around(owner, around, site)
    stations = station_eta(part) if eta is None else _eta(owner, eta, site)
    return _lifting_loft(part, around, stations)


def _around(owner: str, around: object, site: str) -> None:
    if isinstance(around, bool) or not isinstance(around, int) or around < 8 or around % 2:
        raise _refused(
            owner, f"around={around!r} must be an even integer >= 8", site, field="around"
        )


def _eta(owner: str, eta: ArrayLike, site: str) -> NDArray[np.float64]:
    values = np.asarray(eta, dtype=np.float64)
    if (
        values.ndim != 1
        or values.size < 2
        or values[0] != 0.0
        or values[-1] != 1.0
        or not np.all(np.diff(values) > 0.0)
    ):
        raise _refused(
            owner, "eta must increase from 0.0 to 1.0, with 2 values or more", site, field="eta"
        )
    return values


def _lifting_loft(part: LiftingPart, around: int, eta: NDArray[np.float64]) -> Loft:
    m = around // 2 - 1  # x intervals; m + 1 x stations on each surface
    edge, chord, c, upper, nearer = _station_axes(part, eta)
    k = np.arange(m + 1)
    cosine = 0.5 * (1.0 - np.cos(np.pi * k / m))
    loops: list[NDArray[np.float64]] = []
    pairs: list[NDArray[np.int64]] = []
    for j, section in enumerate(nearer):
        airfoil = part.sections[int(section)].airfoil
        x_le = airfoil.upper[0][0]
        x = x_le + (1.0 - x_le) * cosine
        x[-1] = 1.0
        y = np.concatenate((airfoil.surface(x[::-1], "upper"), airfoil.surface(x, "lower")))
        xs = np.concatenate((x[::-1], x))
        loops.append(edge[j] + chord[j] * (xs[:, None] * c[j] + y[:, None] * upper[j]))
        inside = np.flatnonzero((x >= _THICKNESS_X[0]) & (x <= _THICKNESS_X[1]))
        pairs.append(j * around + np.stack((_upper_at(m, inside), _lower_at(m, inside)), axis=1))

    count = eta.size
    step = np.arange(m)
    upper_a, upper_b = _upper_at(m, step), _upper_at(m, step + 1)
    lower_a, lower_b = _lower_at(m, step), _lower_at(m, step + 1)
    first = np.stack((upper_a, lower_a, lower_b, upper_b), axis=1)
    last = (count - 1) * around + np.stack((upper_a, upper_b, lower_b, lower_a), axis=1)
    return Loft(
        part=part.name,
        points=np.concatenate(loops),
        quads=np.concatenate((_band(around, count), first, last)),
        tris=np.zeros((0, 3), dtype=np.int64),
        pairs=np.concatenate(pairs),
    )


def _upper_at(m: int, k: NDArray[np.int64]) -> NDArray[np.int64]:
    """The loop index of the upper point at x station `k` (0 at the leading edge)."""
    return m - k


def _lower_at(m: int, k: NDArray[np.int64]) -> NDArray[np.int64]:
    """The loop index of the lower point at x station `k` (0 at the leading edge)."""
    return m + 1 + k


def _pod_loft(pod: Pod, around: int) -> Loft:
    stations = np.array(pod.stations, dtype=np.float64)
    nose = np.array(pod.nose_m, dtype=np.float64)
    axis = np.array([-1.0, 0.0, 0.0])
    phi = 2.0 * np.pi * np.arange(around) / around
    circle = np.stack((np.zeros(around), np.cos(phi), np.sin(phi)), axis=1)

    # A ring at each station, but not at an end station of zero radius: there the end point is
    # enough.
    keep = np.ones(len(stations), dtype=bool)
    keep[0] = stations[0, 1] > 0.0
    keep[-1] = stations[-1, 1] > 0.0
    rings = stations[keep]
    points = [nose + x * axis + radius * circle for x, radius in rings]
    count = len(points)
    tip = nose + stations[0, 0] * axis
    tail = nose + stations[-1, 0] * axis
    points += [tip[None, :], tail[None, :]]
    tip_index, tail_index = count * around, count * around + 1

    if count == 0:  # two stations of zero radius: a line, no surface
        empty = np.zeros((0, 4), dtype=np.int64)
        return Loft(pod.name, np.concatenate(points), empty, empty[:, :3], empty[:, :2])

    i = np.arange(around)
    following = (i + 1) % around
    last = (count - 1) * around
    tris = np.concatenate(
        (
            np.stack((np.full(around, tip_index), i, following), axis=1),
            np.stack((np.full(around, tail_index), last + following, last + i), axis=1),
        )
    )
    half = around // 2
    pairs = [j * around + np.stack((i[:half], i[:half] + half), axis=1) for j in range(count)]
    return Loft(
        part=pod.name,
        points=np.concatenate(points),
        quads=_band(around, count),
        tris=tris,
        pairs=np.concatenate(pairs),
    )


def _band(around: int, count: int) -> NDArray[np.int64]:
    """The quads between `count` successive loops of `around` points, normals out of the part.

    Quad `(a, b, c, d)`: `b - a` goes from one loop to the next, `d - a` goes along the loop. The
    normal `(b - a) x (d - a)` points out when the loops turn clockwise about the direction from
    one loop to the next.
    """
    i = np.arange(around)
    following = (i + 1) % around
    quads = [
        np.stack(
            (
                j * around + i,
                (j + 1) * around + i,
                (j + 1) * around + following,
                j * around + following,
            ),
            axis=1,
        )
        for j in range(count - 1)
    ]
    return np.concatenate(quads) if quads else np.zeros((0, 4), dtype=np.int64)
