"""Surface loft: a closed surface of a foil, a strut or a pod.

The loft is in body axes at zero joint angles, as the lattice (`hydrosandbox.definition.parts`,
"Part coordinates"). The frame of the part moves the loft; this module applies no motion.

Lifting part: one closed loop at each span station `eta`. A loop goes from the trailing edge
over the upper surface to the leading edge, then over the lower surface back to the trailing
edge. The chordwise stations are `around / 2 + 1` values of the parameter `s`, cosine-spaced
from 0 at the leading-edge point of the airfoil (its smallest x) to 1 at the trailing edge. They
are the same on the two surfaces and at each station. The loops are the surface of the shape of
the part (`Shape.surface`), the shape that also gives the mean surface of the lattice. For a
typed shape the section plane follows the local span direction, and between two sections the
surface is ruled, point to point at the same `s`. So two sections with different airfoils join
with no step. At a bend the section is in the mitre plane, and its thickness there is larger by
the mitre scale `sigma`.

The upper and the lower side share the leading-edge point. They share the trailing-edge point
when the loop is closed there (the two surface points nearer than `_CLOSED_TE` of the chord). So
a loop has `around` points with a closed trailing edge, and `around + 1` points with an open
trailing edge; the open edge keeps its two points and a face between them. Between an open and a
closed section the loops are open, and the closed section is closed. Quads join two loops. At
each tip, quads join the upper and the lower point of two successive `s` stations. A face next
to a shared point is a triangle. So the loft holds each surface point one time and has no face
of zero area.

Pod: one ring of `around` points at each station, a point on the axis at the nose and at the
tail. Triangles join the end points to the end rings. The axis goes from the nose along -x of
the body.

The faces are oriented so that their normals point out of a part of positive thickness. Then
the volume by the divergence theorem is positive. Nothing flips a face to make it positive.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Protocol

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import (
    owner_text,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Foil, Pod, Strut
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.mesh.lattice import SAME_ETA


class Plane(Protocol):
    """A calm-water plane in the axes of a loft: a point `x` is in the water when
    `z0_m + down . x > 0`. `solver.surface.Pose` has this form; the mesh layer is below the
    solver layer, so it does not import it (`tests/test_import_boundary.py`)."""

    @property
    def z0_m(self) -> float: ...

    @property
    def down(self) -> NDArray[np.float64]: ...

_THICKNESS_X = (0.05, 0.9)
"""Range of the chordwise parameter `s` (about x/c) in which `min_thickness_m` measures a
lifting part. A first setting of a mesh guard, not physics, with no source in the corpus: it
keeps the thin nose and tail out of the `loft_min_thickness` gate."""

_CLOSED_TE = 1e-9
"""A trailing edge is closed when its upper and lower points are nearer than this fraction of
the chord. Round-off only."""

_STRAIGHT = 1e-12
"""A station is straight (no bend) when its mitre scale is 1 and its two segments have the same
lateral direction, each within this value. Round-off only."""

JUMP_ETA = 1e-6
"""The width in `eta` of the band that holds a jump of the surface of a shape that is not typed
(`tolerance_eta`): a station at `p - JUMP_ETA` and a station at `p`. A mesh setting, not physics,
with no source in the corpus. It is larger than `SAME_ETA` (two stations nearer than that are
one) and small enough that the loop at `p - JUMP_ETA` is the loop before the jump to about 1e-6
of the length times the slope of the surface. It is also the narrowest interval that the
refinement splits."""

LOFT_MOST = 1000
"""The most stations that the refinement of `tolerance_eta` adds to one surface; more is refused
with the numbers. The given stations, the seed (`SEED_STEPS`) and the sides of the bands are not
counted: a larger tolerance does not remove them. A mesh guard, not physics, with no source in
the corpus. On the file MiniPOC the elevator needs the most: 24 added stations on its loft and 26
on its junction surface at the default tolerance, 106 on its loft at 1e-4 (stage 3, Task 4 fix
round 1)."""

SEED_STEPS = 8
"""Before the refinement, `tolerance_eta` cuts each interval that is wider than this fraction
(1 / `SEED_STEPS`) of its element into equal steps (the seed). A mesh setting, not physics, with
no source in the corpus.

The refinement measures the middle of an interval only. A surface whose distance from the
straight blend is 0 at the middle of an interval (an S-shaped element) is not seen there. The
seed makes the first intervals narrow, so such an interval is narrow too: the part of the
distance that the middle cannot see is the cubic term, about 0.008 h^3 |P'''| for an interval of
width `h`, 512 times smaller with 8 steps than over the whole element. The laws of a Gomboc
element are cubic pieces (the leading-edge line of each element of the files here is one cubic
piece; a chord or sweep law has up to 7 pieces), and the distance of a cubic from its blend has
one inner zero at most, so 8 steps leave at most one hidden zero in a few intervals. No finite
seed sees a wave of the surface with a period of 2 / `SEED_STEPS` of the element or less.

The surface that a junction end is measured against starts from the own stations (the ends and
the breaks): each element gets 8 equal steps. The loft starts from the lattice lines (about
1 / 16 of the span for a foil): the seed adds a station only where the lattice is coarser than
1 / 8 of an element (for example a part with one strip)."""

_SEED_ROUND = 1e-9
"""An interval that is wider than 1 / `SEED_STEPS` of its element by this fraction of a step or
less gets no seed station: the width of an element over 8 steps is not exact in floating point.
Round-off only."""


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
      and the lower point of each `s` from 0.05 to 0.9 (`s` is about x/c, see the module
      docstring). Pod: two opposite points of each ring.
    - `loops` (count + 1,): where each loop starts in `points`, then the end of the last loop.
      Loop `j` is `points[loops[j]:loops[j + 1]]`: a loop of a lifting part (span station `j`,
      in the order of `eta`), or a ring of a pod (in the order of the stations). A pod has its
      nose point and its tail point after `loops[-1]`. The loops follow each other from point
      0, with no gap and no overlap; a loft whose `loops` does not do so is refused
      (`InvalidDefinition`).

    A loft is a computed value: it compares and hashes by identity.
    """

    part: str
    points: NDArray[np.float64]
    quads: NDArray[np.int64]
    tris: NDArray[np.int64]
    pairs: NDArray[np.int64]
    loops: NDArray[np.int64]

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", _read_only(self.points, np.float64).reshape(-1, 3))
        object.__setattr__(self, "quads", _read_only(self.quads, np.int64).reshape(-1, 4))
        object.__setattr__(self, "tris", _read_only(self.tris, np.int64).reshape(-1, 3))
        object.__setattr__(self, "pairs", _read_only(self.pairs, np.int64).reshape(-1, 2))
        object.__setattr__(self, "loops", _read_only(self.loops, np.int64).reshape(-1))
        loops = self.loops
        if (
            loops.size == 0
            or loops[0] != 0
            or np.any(np.diff(loops) <= 0)
            or loops[-1] > self.points.shape[0]
        ):
            raise refused(
                owner_text("loft", self.part),
                f"loops {loops.tolist()} must start at 0 and increase to at most the "
                f"{self.points.shape[0]} points, one loop after the other",
                caller_site(),
                field="loops",
            )

    def places(self) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
        """The loop of each point and its place on the loop, (n,) and (n,), read-only.

        The place is the fraction of the point index around the loop, not a chord fraction:
        point `k` of a loop of `size` points is at `k / (2 (size // 2))`. On a lifting part
        (module docstring: a loop has `2m` points with a closed trailing edge, `2m + 1` with an
        open one) it is 0 at the upper trailing edge, 0.5 at the leading edge (`k = m`), and 1
        at the lower trailing edge of an open trailing edge; the upper side comes first. On a
        pod ring (an even count of points) it is `i / around`, the angle around the axis over
        a turn. The nose and the tail point of a pod are on the first and the last ring, at 0.
        """
        sizes = np.diff(self.loops)
        count = int(self.loops[-1])
        station = np.repeat(np.arange(sizes.size), sizes)
        around = (np.arange(count) - self.loops[station]) / (2 * (sizes[station] // 2))
        ends = self.points.shape[0] - count
        last = max(sizes.size - 1, 0)
        station = np.concatenate((station, np.array([0, last][:ends], dtype=np.int64)))
        around = np.concatenate((around, np.zeros(ends))).astype(np.float64)
        station.setflags(write=False)
        around.setflags(write=False)
        return station, around

    def volume_m3(self) -> float:
        """The signed volume by the divergence theorem. Each quad is two triangles."""
        p = self.points - np.mean(self.points, axis=0)
        q = self.quads
        triangles = np.concatenate((self.tris, q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
        a, b, c = p[triangles[:, 0]], p[triangles[:, 1]], p[triangles[:, 2]]
        return float(np.sum(a * np.cross(b, c)) / 6.0)

    def centroid_m(self) -> NDArray[np.float64]:
        """The centroid of the volume, body axes at zero joint angles, shape (3,).

        The divergence theorem, with the triangles of `volume_m3`: each triangle and the mean
        of the points make a tetrahedron. Its signed volume weights its centroid, which is the
        mean of its four corners.
        """
        mean = np.mean(self.points, axis=0)
        p = self.points - mean
        q = self.quads
        triangles = np.concatenate((self.tris, q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
        a, b, c = p[triangles[:, 0]], p[triangles[:, 1]], p[triangles[:, 2]]
        volumes = np.sum(a * np.cross(b, c), axis=1) / 6.0
        centroids = (a + b + c) / 4.0
        return mean + (volumes @ centroids) / np.sum(volumes)

    def min_thickness_m(self) -> float:
        """The smallest distance between the two points of a pair, 0.0 if there is no pair."""
        if self.pairs.shape[0] == 0:
            return 0.0
        gap = self.points[self.pairs[:, 0]] - self.points[self.pairs[:, 1]]
        return float(np.min(np.linalg.norm(gap, axis=1)))


def wet_volume(loft: Loft, pose: Plane) -> tuple[float, NDArray[np.float64]]:
    """The volume of `loft` below the calm-water plane, m^3, and the centroid of that volume
    (3,), in the axes of the loft (body axes at zero joint angles). `pose` is the plane in the
    same axes (`solver.surface.Pose`: a point `x` is in the water when `z0_m + down . x > 0`). For
    a part on a turned frame give the plane as that frame sees it: `Pose(z0_m + down . t,
    R^T down)` for the frame motion `x -> R x + t` (`sim.statics.wet_load`).

    SOURCE `newman2018` §6.16: the buoyancy is that of the displaced volume beneath the calm
    plane; the wetted surface is closed by the part of the plane inside it, where the integrand
    is zero, and Gauss's theorem gives the volume and the centre of buoyancy. GAP: no hydrofoil
    source gives a rule for a part that is partly wet; this clip is the general rule of
    `newman2018`, used as such (free-surface design 5.4).

    The method is that of `LoftClip.wet` (geometry, no physics). This function makes the tables
    of the clip at each call; a caller that clips one loft many times keeps a `LoftClip`."""
    return LoftClip.of(loft).wet(pose)


@dataclass(frozen=True, eq=False)
class LoftClip:
    """The tables of the clip of one loft by a plane (`wet`), made one time (`of`).

    Each face of the loft is cut into triangles as in `Loft.volume_m3` (a quad `(0, 1, 2)` and
    `(0, 2, 3)`): `triangles` (k, 3). With the points less their mean `mean` (3,) (`a`, `b`, `c`
    the corners of a triangle): `det` (k,) `a . (b x c)`, `normal` (k, 3) `a x b + b x c + c x a`
    and `corners` (k, 3) `a + b + c`. The tetrahedron from a point `o` to a triangle has six
    times the volume `det - o . normal` (the determinant is linear in each corner), and its
    centroid is `(o + corners) / 4`. A computed value: it compares and hashes by identity."""

    loft: Loft
    mean: NDArray[np.float64]
    triangles: NDArray[np.int64]
    det: NDArray[np.float64]
    normal: NDArray[np.float64]
    corners: NDArray[np.float64]

    @classmethod
    def of(cls, loft: Loft) -> LoftClip:
        """The tables of `loft`."""
        mean = np.mean(loft.points, axis=0)
        p = loft.points - mean
        q = loft.quads
        triangles = np.concatenate((loft.tris, q[:, [0, 1, 2]], q[:, [0, 2, 3]]))
        a, b, c = p[triangles[:, 0]], p[triangles[:, 1]], p[triangles[:, 2]]
        return cls(
            loft=loft,
            mean=mean,
            triangles=triangles,
            det=np.sum(a * np.cross(b, c), axis=1),
            normal=np.cross(a, b) + np.cross(b, c) + np.cross(c, a),
            corners=a + b + c,
        )

    def wet(self, pose: Plane) -> tuple[float, NDArray[np.float64]]:
        """The volume below the plane `pose` and its centroid (`wet_volume`).

        Each triangle is clipped to its part with depth > 0: a corner at depth 0 or less is dry,
        and a wet edge ends at the point of depth 0 on the edge (linear in the depth). The
        divergence theorem then sums the tetrahedra from a point `o` on the plane to the wet
        triangles (a triangle with three wet corners from the tables, a cut triangle from its
        clipped corners). The closing face lies in the plane, so its tetrahedra have zero
        volume: the clip needs no closing face. The result is continuous in the pose.

        Fast forms with the values of the rule of design 19.32: each point in the water gives
        `(volume_m3(), centroid_m())` of the loft (the same bits, so a part that is wet in full
        keeps the buoyancy of before); no point in the water gives `(0.0, mean of the points)`
        (no force acts, so the point is only a finite value)."""
        loft = self.loft
        depth = pose.z0_m + loft.points @ pose.down
        if np.all(depth > 0.0):
            return loft.volume_m3(), loft.centroid_m()
        if not np.any(depth > 0.0):
            return 0.0, self.mean.copy()
        down = np.asarray(pose.down, dtype=np.float64)
        # A point on the plane, less the mean of the points.
        o = -pose.z0_m * down / float(down @ down) - self.mean
        wet = depth[self.triangles] > 0.0
        count = np.sum(wet, axis=1)
        full = count == 3
        volumes = [(self.det[full] - self.normal[full] @ o) / 6.0]
        sums = [self.corners[full]]
        p = loft.points - self.mean
        for wet_count, pick in ((1, np.argmax), (2, np.argmin)):
            rows = np.flatnonzero(count == wet_count)
            if rows.size == 0:
                continue
            # Turn each triangle (same orientation) so that its odd corner `a` is first: the
            # wet corner of a triangle with one wet corner, the dry corner of one with two.
            first = pick(wet[rows], axis=1)
            corners = self.triangles[rows[:, None], (first[:, None] + np.arange(3)) % 3]
            a, b, c = p[corners[:, 0]], p[corners[:, 1]], p[corners[:, 2]]
            da, db, dc = depth[corners[:, 0]], depth[corners[:, 1]], depth[corners[:, 2]]
            ab = a + (da / (da - db))[:, None] * (b - a)  # the point of depth 0 on a-b
            ca = c + (dc / (dc - da))[:, None] * (a - c)  # the point of depth 0 on c-a
            pieces = ((a, ab, ca),) if wet_count == 1 else ((ab, b, c), (ab, c, ca))
            for x, y, z in pieces:
                volumes.append(np.sum((x - o) * np.cross(y - o, z - o), axis=1) / 6.0)
                sums.append(x + y + z)
        volume = np.concatenate(volumes)
        total = float(np.sum(volume))
        if total <= 0.0:
            return 0.0, self.mean.copy()
        # The centroid of a tetrahedron is `(o + corners) / 4`.
        return total, self.mean + (o * total + volume @ np.concatenate(sums)) / (4.0 * total)


def loft(
    part: Foil | Strut | Pod,
    *,
    around: int = 40,
    eta: ArrayLike | None = None,
    shape: Shape | None = None,
) -> Loft:
    """Make the closed surface of `part`.

    `around` is the number of points of each loop or ring: an even integer, 8 or more. `eta` is
    the span stations of a lifting part, from 0 to 1, increasing; with None, the own stations of
    the shape (`Shape.stations`). A given `eta` must hold the `eta` of each corner of the shape
    where the part bends (within 1e-9), so that no face goes across the corner. A pod takes no
    `eta` and no `shape`. `shape` is the shape of a lifting part to read: the mesh gives the shape
    that it reads (`Shape.sampled`, `Mesh.shape_of`); None reads `part.shape`.
    """
    site = caller_site()
    if isinstance(part, Pod):
        owner = owner_text("pod", part.name)
        _around(owner, around, site)
        if eta is not None:
            raise refused(owner, "a pod takes no eta", site, field="eta")
        if shape is not None:
            raise refused(owner, "a pod takes no shape", site, field="shape")
        return _pod_loft(part, around)
    if not isinstance(part, Foil | Strut):
        raise TypeError(f"loft: the part is {type(part).__name__}, give a Foil, a Strut or a Pod")
    shape = part.shape if shape is None else shape
    owner = shape.owner
    _around(owner, around, site)
    stations = shape.stations if eta is None else _eta(owner, eta, site)
    if eta is not None:
        _holds_bends(shape, owner, stations, site)
    return _lifting_loft(part.name, shape, around, stations)


def _around(owner: str, around: object, site: str) -> None:
    if isinstance(around, bool) or not isinstance(around, int) or around < 8 or around % 2:
        raise refused(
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
        raise refused(
            owner, "eta must increase from 0.0 to 1.0, with 2 values or more", site, field="eta"
        )
    return values


def _holds_bends(shape: Shape, owner: str, eta: NDArray[np.float64], site: str) -> None:
    """Refuse an `eta` that leaves out a corner of the shape where the part bends: a bend is a
    mitre scale that is not 1, or two different lateral directions (`Shape.corners`)."""
    bent = [
        corner
        for corner in shape.corners
        if abs(corner.mitre - 1.0) > _STRAIGHT
        or np.max(np.abs(corner.lateral[1] - corner.lateral[0])) > _STRAIGHT
    ]
    missing = [corner for corner in bent if np.min(np.abs(eta - corner.eta)) > SAME_ETA]
    if missing:
        values = [corner.eta for corner in missing]
        names = ", ".join(f"{corner.eta:.9g} ({corner.where})" for corner in missing)
        raise refused(
            owner,
            f"eta must hold the station of each section where the part bends, and it leaves out "
            f"{names}: a face across the corner leaves the surface",
            site,
            field="eta",
            missing=values,
        )


type Points = Callable[[NDArray[np.float64]], NDArray[np.float64]]
"""The points of a shape at each `eta` of an array: `(e, k, 3)`, the same `k` points at each
`eta` (for example the points of the loops of a loft, `loop_points`)."""


def loop_points(shape: Shape, around: int) -> Points:
    """The points of the loop of the loft of `shape` at each `eta`: the upper surface, then the
    lower surface, at the `around // 2 + 1` values of `s` that `loft` uses, `(e, around + 2, 3)`
    (the shared leading-edge point and trailing-edge point are in it two times)."""
    m = around // 2
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0

    def points(eta: NDArray[np.float64]) -> NDArray[np.float64]:
        upper, lower = shape.surface(eta, s)
        return np.concatenate((upper, lower), axis=1)

    return points


def tolerance_eta(
    shape: Shape, eta: ArrayLike, points: Points, tolerance: float, *, surface: str
) -> NDArray[np.float64]:
    """The stations of a surface of `shape` (the loft, or the mean surface that a junction end
    is measured against): the stations `eta` and the places that the rule below adds (design
    6.2). Each value of `eta` is in [0, 1] (else refused); the rule adds the tips 0.0 and 1.0
    when `eta` does not hold them. `points` gives the points of the surface at
    each `eta` that the rule measures; `tolerance` is a fraction of the mean chord of the shape
    (`hs.Solve.loft_tolerance`). `surface` names the surface in a refusal, for example
    `"the loft"`.

    A ruled shape (`Shape.ruled`: the typed shape) adds no station: this gives `eta` itself
    (the rule of today, so the buoyancy of a typed part does not move). For another shape:

    1. The stations are the two tips (0.0 and 1.0), the own stations of the shape, each break,
       each corner, the values of `eta`, and each place where an airfoil run starts (a step of
       the airfoil). Two values nearer than `SAME_ETA` are one: the value of the first group in
       this order is kept (a tip, then an own station, a break or a corner, then a value of
       `eta`, then a step). So a step does not move a tip, an own station or a break.
    2. The seed (`SEED_STEPS`): an interval wider than 1 / `SEED_STEPS` of its element is cut
       into equal steps not wider than that.
    3. A band holds each jump of the surface: at each break, corner and step `p`, the station
       `s` that holds it (`p`, or the station nearer than `SAME_ETA` that the merge kept), and
       the station before `s` when the point at `s` is of the side after the jump, else the
       station after `s`. That other station is the station nearer than `2 JUMP_ETA` to `s`
       on that side, else a new station `JUMP_ETA` from `s`. When the points at the two
       stations of the band are farther apart than the limit (`tolerance` times the mean
       chord), the band is kept and is not split. For example the airfoil changes at a step;
       a shape gives the point at a step of the run after it.
    4. The distance of two neighbour stations `a`, `b` is the largest distance, over the points,
       from the point at the middle `(a + b) / 2` to the straight blend (the mean) of the two
       points at `a` and `b` with the same index: point to point, so it is not less than the
       distance of the blend from the surface, and the rule can add a little more than it
       needs. While the distance of two neighbours is more than the limit, their middle is
       added, level by level.

    The rule is a mesh setting, not physics, with no source in the corpus: the default
    tolerance (1e-3) keeps the distance below the chordwise error of the loop of the loft (40
    points, 1.7e-3 to 3.6e-3 of the mean chord on the parts of the file MiniPOC; stage 3, Task 4
    report). The limit is in metres: the tolerance times the MEAN chord of the part. On a
    tapered part the limit is the same number of metres at the root and at the tip, so a small
    tip chord gets a larger error as a fraction of its own chord (the mean chord over the tip
    chord times the tolerance); the comparison with the chordwise error holds for the part, not
    at each station. The rule checks the middle of each interval only; the seed (step 2) makes
    the intervals narrow before that check. More than `LOFT_MOST` stations added by step 4 is
    refused with the count, the largest distance left and its place. An interval narrower than
    `JUMP_ETA` that is still farther than the limit is a jump at a place that is not a break, a
    corner or a step: it is refused with the place."""
    values = np.asarray(eta, dtype=np.float64)
    if shape.ruled:
        return values
    outside = values[~((values >= 0.0) & (values <= 1.0))]
    if outside.size:
        raise refused(
            shape.owner,
            f"the station eta {float(outside[0])!r} of {surface} is not in [0, 1]",
            shape.declared_at,
            field="eta",
            eta=float(outside[0]),
        )
    limit_m = tolerance * shape.mean_chord_m
    own = [*(float(value) for value in shape.stations),
           *(float(item.eta) for item in shape.breaks),
           *(float(item.eta) for item in shape.corners)]
    steps = [float(run.eta_from) for run in shape.airfoils[1:]]
    stations = _seeded(shape, _merged(([0.0, 1.0], own, values.tolist(), steps)))
    known = dict(zip(stations, points(np.array(stations)), strict=True))
    places = sorted({value for value in (*own, *steps) if 0.0 < value < 1.0})
    bands = _bands(stations, places, points, known, limit_m)
    order = sorted(known)
    pending = [pair for pair in pairwise(order) if pair not in bands]
    added = 0
    while pending:
        middle = np.array([0.5 * (a + b) for a, b in pending])
        at_middle = points(middle)
        blend = 0.5 * (np.stack([known[a] for a, _ in pending])
                       + np.stack([known[b] for _, b in pending]))
        distance = np.max(np.linalg.norm(at_middle - blend, axis=-1), axis=-1)
        split: list[tuple[float, float]] = []
        for (a, b), value, at, gap in zip(pending, middle, at_middle, distance, strict=True):
            if gap <= limit_m:
                continue
            if b - a < JUMP_ETA:
                raise refused(
                    shape.owner,
                    f"the surface jumps at eta {value:.6g}, which is not a break, a corner or a "
                    f"step of the airfoil: in an interval narrower than {JUMP_ETA:g} the straight "
                    f"blend of {surface} is still {gap:.3g} m from the shape, more than "
                    "loft_tolerance "
                    f"{tolerance:g} x the mean chord ({limit_m:.3g} m)",
                    shape.declared_at,
                    field="loft_tolerance",
                    eta=float(value),
                    distance_m=float(gap),
                )
            known[float(value)] = at
            added += 1
            if added > LOFT_MOST:
                worst = int(np.argmax(distance))
                raise refused(
                    shape.owner,
                    f"{surface} needs more than {LOFT_MOST} added stations to be within "
                    f"loft_tolerance {tolerance:g} x the mean chord ({limit_m:.3g} m): after "
                    f"{added} added stations the largest distance of the straight blend from the "
                    f"surface is {float(distance[worst]):.3g} m at eta "
                    f"{float(middle[worst]):.6g}; give a larger loft_tolerance (the rule adds "
                    "fewer stations to a larger tolerance; the stations of the lattice are not "
                    "counted)",
                    shape.declared_at,
                    field="loft_tolerance",
                    count=added,
                    most=LOFT_MOST,
                    distance_m=float(distance[worst]),
                    eta=float(middle[worst]),
                )
            split += [(a, float(value)), (float(value), b)]
        pending = split
    return np.array(sorted(known), dtype=np.float64)


def _merged(groups: tuple[list[float], ...]) -> list[float]:
    """The values of `groups`, increasing. A value nearer than `SAME_ETA` to a value that is
    kept is left out; the groups are taken in order, so a value of an earlier group is kept."""
    kept: list[float] = []
    for group in groups:
        for value in sorted(group):
            at = bisect_left(kept, value)
            if (at < len(kept) and kept[at] - value <= SAME_ETA) or (
                    at > 0 and value - kept[at - 1] <= SAME_ETA):
                continue
            kept.insert(at, value)
    return kept


def _seeded(shape: Shape, stations: list[float]) -> list[float]:
    """`stations` with the seed of `tolerance_eta` (`SEED_STEPS`): each interval wider than
    1 / `SEED_STEPS` of the element that holds its middle is cut into the smallest count of equal
    steps that are not wider than that."""
    seeded: list[float] = [stations[0]]
    for a, b in pairwise(stations):
        middle = 0.5 * (a + b)
        width = next((item.eta_to - item.eta_from for item in shape.elements
                      if item.eta_from <= middle <= item.eta_to), 1.0)
        count = math.ceil((b - a) * SEED_STEPS / width - _SEED_ROUND)
        seeded += [a + (b - a) * k / count for k in range(1, count)]
        seeded.append(b)
    return seeded


def _bands(
    stations: list[float],
    places: list[float],
    points: Points,
    known: dict[float, NDArray[np.float64]],
    limit_m: float,
) -> set[tuple[float, float]]:
    """The bands of step 3 of `tolerance_eta` at the jump places `places`. A new station of a
    band that is kept is put in `known`."""
    found: list[tuple[float, float, float]] = []  # (station before, station after, new station)
    for p in places:
        at = bisect_left(stations, p)
        held = min(stations[max(at - 1, 0):at + 1], key=lambda value: abs(value - p))
        if held >= p:  # the point at `held` is of the side after the jump
            near = [value for value in stations if held - 2.0 * JUMP_ETA < value < held]
            other = max(near) if near else held - JUMP_ETA
            found.append((other, held, math.nan if near else other))
        else:
            near = [value for value in stations if held < value < held + 2.0 * JUMP_ETA]
            other = min(near) if near else held + JUMP_ETA
            found.append((held, other, math.nan if near else other))
    new = sorted({item[2] for item in found if not math.isnan(item[2])})
    extra = dict(zip(new, points(np.array(new)), strict=True)) if new else {}
    bands: set[tuple[float, float]] = set()
    for a, b, _ in found:
        at_a = known[a] if a in known else extra[a]
        at_b = known[b] if b in known else extra[b]
        if float(np.max(np.linalg.norm(at_b - at_a, axis=-1))) > limit_m:
            known.setdefault(a, at_a)
            known.setdefault(b, at_b)
            bands.add((a, b))
    return bands


def _lifting_loft(name: str, shape: Shape, around: int, eta: NDArray[np.float64]) -> Loft:
    m = around // 2  # s intervals; m + 1 s stations on each surface, k = 0 at the leading edge
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0
    upper, lower = shape.surface(eta, s)
    inside = np.flatnonzero((s >= _THICKNESS_X[0]) & (s <= _THICKNESS_X[1]))
    loops: list[NDArray[np.float64]] = []
    slots: list[NDArray[np.int64]] = []  # loop point index of each slot, see `_slot_index`
    pairs: list[NDArray[np.int64]] = []
    start = 0
    for j in range(eta.size):
        chord_m = float(np.linalg.norm(upper[j, -1] - upper[j, 0]))
        te_open = bool(np.linalg.norm(upper[j, -1] - lower[j, -1]) > _CLOSED_TE * chord_m)
        # Loop: upper k = m (TE) .. 0 (LE), then lower k = 1 .. m - 1, then lower k = m if open.
        last = m + 1 if te_open else m
        loop = np.concatenate((upper[j, ::-1], lower[j, 1:last]))
        loops.append(loop)
        slot = start + _slot_index(m, te_open)
        slots.append(slot)
        pairs.append(np.stack((slot[m - inside], slot[m + 1 + inside]), axis=1))
        start += loop.shape[0]

    # Slots in loop order: upper k = m .. 0, then lower k = 0 .. m. Faces over slots, then the
    # repeated indices of shared points removed.
    count = eta.size
    size = 2 * m + 2
    place = np.arange(size)  # slot index, in loop order
    following = (place + 1) % size
    faces = [
        np.stack(
            (slots[j][place], slots[j + 1][place], slots[j + 1][following], slots[j][following]), 1
        )
        for j in range(count - 1)
    ]
    k = np.arange(m)
    upper_a, upper_b, lower_a, lower_b = m - k, m - k - 1, m + 1 + k, m + 2 + k
    first, end = slots[0], slots[-1]
    faces.append(np.stack((first[upper_a], first[lower_a], first[lower_b], first[upper_b]), 1))
    faces.append(np.stack((end[upper_a], end[upper_b], end[lower_b], end[lower_a]), 1))
    quads, tris = _without_repeats(shape.owner, np.concatenate(faces))
    return Loft(
        part=name,
        points=np.concatenate(loops),
        quads=quads,
        tris=tris,
        pairs=np.concatenate(pairs),
        loops=np.cumsum([0] + [loop.shape[0] for loop in loops]),
    )


def _slot_index(m: int, te_open: bool) -> NDArray[np.int64]:
    """The loop point index of each of the `2 m + 2` slots: upper k = m .. 0, lower k = 0 .. m.

    The two leading-edge slots share point m. With a closed trailing edge, the two trailing-edge
    slots share point 0.
    """
    upper = np.arange(m + 1)  # upper k = m .. 0 are points 0 .. m
    lower = np.concatenate(([m], m + np.arange(1, m), [2 * m if te_open else 0]))
    return np.concatenate((upper, lower)).astype(np.int64)


def _without_repeats(
    owner: str, faces: NDArray[np.int64]
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """Quads with no repeated index, and triangles from quads with one repeated index.

    A repeat of two adjacent corners is removed. A face with fewer than three different indices
    then has no area: it is dropped. A face that keeps a repeat of two corners that are not
    adjacent (`a, b, a, c`) folds on itself: it raises `InvalidGeometry`. The cyclic order of
    the remaining indices is kept, so the orientation is kept.
    """
    quads: list[list[int]] = []
    tris: list[list[int]] = []
    for face in faces.tolist():
        kept = [v for n, v in enumerate(face) if v != face[n - 1]]
        different = len(set(kept))
        if different >= 3 and different != len(kept):
            raise InvalidGeometry(
                f"{owner}: the loft face {face} repeats a point at two corners that are not "
                "adjacent; the surface folds on itself",
                data={"owner": owner, "face": face},
            )
        if len(kept) == 4 and different == 4:
            quads.append(kept)
        elif len(kept) == 3 and different == 3:
            tris.append(kept)
    return (
        np.array(quads, dtype=np.int64).reshape(-1, 4),
        np.array(tris, dtype=np.int64).reshape(-1, 3),
    )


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
        return Loft(pod.name, np.concatenate(points), empty, empty[:, :3], empty[:, :2],
                    np.zeros(1, dtype=np.int64))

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
        loops=around * np.arange(count + 1),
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
