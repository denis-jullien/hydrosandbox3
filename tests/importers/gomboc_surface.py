"""The Gomboc surface: the oracle of the spline kind (stage 3, Task 9b, ruling X26).

This code cuts placed elements of a Gomboc `.foil` file into sections (`GombocPiece`,
`GombocSurface`, `GombocCut`). It was the private code of the `vessels/minipoc/define.py` of
stage 2, then the second part of `hydrosandbox.importers.gomboc`. Since `define.py` was deleted
(stage 3, Task 9), no code of `src/` reads it. It is kept here, with its operations unchanged, as
the oracle of the spline kind: `tests/importers/test_foil_file.py` compares the shape of a
`hs.FoilFile` part with it, and `tests/importers/test_gomboc.py` tests it.

The reader of the file (`read_foil`, `GombocElement`, `leading_edge_body`) stays in
`hydrosandbox.importers.gomboc`. An error of this code names a line of this file as its site
(`caller_site` skips the frames of the package only).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_angle, check_type, check_vec3, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Vec3
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.importers.gomboc import GombocElement, GombocSection, leading_edge_body

__all__ = [
    "GombocCut",
    "GombocPiece",
    "GombocSurface",
    "loft_chord_parameter",
    "piece_name",
    "shape_at",
]


def _read_only(values: ArrayLike, dtype: type) -> NDArray[np.generic]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


# Cut: sections of placed elements
#
# Body axes: x forward, y starboard, z down. A piece places one element of a file on the craft;
# a surface is the pieces of one lifting part, in the order of its span coordinate.


_SOLVE_STEPS = 80
"""Bisection steps to find the span parameter t of a span coordinate: 2^-80 of the range of t."""

_TANGENT_STEP = 1e-6
"""The step of t of the central difference that gives the lateral direction."""

_X_AXIS = cast(NDArray[np.float64], _read_only((1.0, 0.0, 0.0), np.float64))


@dataclass(frozen=True)
class GombocPiece:
    """One `.foil` element on the craft: the body position of the origin of its file, and the
    mirror in y, made before the move (as `leading_edge_body`)."""

    element: GombocElement
    origin_m: Vec3
    mirror_y: bool = False

    def __post_init__(self) -> None:
        site = caller_site()
        owner = "Gomboc piece"
        check_type(owner, "element", self.element, GombocElement, site)
        object.__setattr__(self, "origin_m", check_vec3(owner, "origin_m", self.origin_m, site))
        check_type(owner, "mirror_y", self.mirror_y, bool, site)

    def mirrored(self) -> GombocPiece:
        """The same element mirrored about the plane y = 0 of the body."""
        x, y, z = self.origin_m
        return GombocPiece(self.element, (x, -y, z), not self.mirror_y)


@dataclass(frozen=True, eq=False)
class GombocCut:
    """Sections of a surface at n places: leading edge (n, 3), chord (n,), twist (n,) and
    lateral direction (n, 3), body axes. Read-only arrays."""

    le_m: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    twist_rad: NDArray[np.float64]
    lateral: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("le_m", "chord_m", "twist_rad", "lateral"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))

    def points(self, xy: ArrayLike) -> NDArray[np.float64]:
        """The points (n, k, 3) of the shape `xy` (k, 2), unit chord, at each section: leading
        edge + chord (x c + y u), with c the chord direction turned by the twist (right-hand
        about the lateral direction m) and u = c x m the upper side."""
        unit = np.asarray(xy, dtype=np.float64)
        c = _chord_direction(self.twist_rad, self.lateral)
        u = np.cross(c, self.lateral)
        shape = unit[None, :, 0, None] * c[:, None, :] + unit[None, :, 1, None] * u[:, None, :]
        return self.le_m[:, None, :] + self.chord_m[:, None, None] * shape

    def with_values(self, chord_m: ArrayLike, twist_rad: ArrayLike) -> GombocCut:
        """The sections with other chords and twists (n values each) about the same
        quarter-chord points: the point `q = le + chord / 4 c` of each section stays, and the
        new leading edge is `q - chord' / 4 c'`, with c the chord direction of `points`. The
        lateral directions do not change."""
        site, owner = caller_site(), "GombocCut.with_values"
        chord = np.asarray(chord_m, dtype=np.float64)
        twist = np.asarray(twist_rad, dtype=np.float64)
        for label, values in (("chord_m", chord), ("twist_rad", twist)):
            if values.shape != self.chord_m.shape or not np.isfinite(values).all():
                raise refused(owner, f"{label} of shape {values.shape} must be "
                              f"{self.chord_m.shape}, finite", site, field=label)
        quarter = self.le_m + 0.25 * self.chord_m[:, None] * _chord_direction(
            self.twist_rad, self.lateral)
        edge = quarter - 0.25 * chord[:, None] * _chord_direction(twist, self.lateral)
        return GombocCut(edge, chord, twist, self.lateral)


def _chord_direction(twist_rad: NDArray[np.float64],
                     lateral: NDArray[np.float64]) -> NDArray[np.float64]:
    """The chord direction (n, 3) from the leading edge to the trailing edge: -x turned by the
    twist, right-hand about the lateral direction m: `-x cos + (m x -x) sin`."""
    cos, sin = np.cos(twist_rad)[:, None], np.sin(twist_rad)[:, None]
    return -_X_AXIS * cos + np.cross(lateral, -_X_AXIS) * sin


@dataclass(frozen=True)
class GombocSurface:
    """A lifting surface of the source: the placed elements that make it, one section shape,
    and the turn of each section about its quarter chord (an incidence, radians).

    `axis` is the body axis of the span coordinate: 1 (y) for a foil and 2 (z) for a strut.
    The lateral direction of each section points to the larger span coordinate (a foil listed
    from port to starboard, a strut from the top to the foot); with `descending`, to the smaller
    one (a part listed the other way). The order of the part sets its upper side `c x m`.

    `cut` finds the t of a span coordinate by bisection on the path of a piece (`t_of`). It
    takes a sample of the path of each piece (`_PATH_SAMPLES` steps of t and the breaks of the
    rondure) and refuses, with the element and the value: a coordinate that the path of one
    piece reaches at two places (the path turns back), a coordinate that two pieces reach away
    from their joint, and a coordinate that no piece reaches. A turn back between two points of
    the sample is not seen.
    """

    name: str
    pieces: tuple[GombocPiece, ...]
    axis: int
    section: GombocSection
    incidence_rad: float = 0.0
    descending: bool = False
    _paths: tuple[_Path, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc surface {self.name!r}"
        pieces = tuple(self.pieces)
        if not pieces:
            raise refused(owner, "it has no piece", site, field="pieces")
        for piece in pieces:
            check_type(owner, "piece", piece, GombocPiece, site)
        if type(self.axis) is not int or self.axis not in (1, 2):
            raise refused(
                owner, f"axis={self.axis!r} must be 1 (y, a foil) or 2 (z, a strut)", site,
                field="axis",
            )
        check_type(owner, "section", self.section, GombocSection, site)
        incidence = check_angle(owner, "incidence_rad", self.incidence_rad, site)
        check_type(owner, "descending", self.descending, bool, site)
        object.__setattr__(self, "pieces", pieces)
        object.__setattr__(self, "incidence_rad", incidence)
        object.__setattr__(self, "_paths", tuple(_path(piece, self.axis) for piece in pieces))

    def mirrored(self, name: str) -> GombocSurface:
        """This surface mirrored about the plane y = 0 of the body."""
        pieces = tuple(piece.mirrored() for piece in self.pieces)
        return GombocSurface(name, pieces, self.axis, self.section, self.incidence_rad,
                             self.descending)

    def range_m(self) -> tuple[float, float]:
        """The smallest and the largest span coordinate of the surface."""
        ends = [
            float(v)
            for piece in self.pieces
            for v in _span(piece, _t_ends(piece))[:, self.axis]
        ]
        return min(ends), max(ends)

    def cut(self, values: Sequence[float] | NDArray[np.float64]) -> GombocCut:
        """The sections of the surface at the span coordinates `values`. Each value is on one
        piece (on the first one when it is at the joint of two pieces); its t is found by
        bisection (`t_of`). A value that two pieces reach away from their joint, a value that
        the path of a piece reaches at two places and a value that no piece reaches raise
        `InvalidDefinition` (class docstring)."""
        values = np.asarray(values, dtype=np.float64)
        le, lateral = np.zeros((values.size, 3)), np.zeros((values.size, 3))
        chord, twist = np.zeros(values.size), np.zeros(values.size)
        paths = self._paths
        hits = np.array([path.runs_with(values).any(axis=0) for path in paths])
        self._check_joints(paths, hits, values)
        done = np.zeros(values.size, dtype=bool)
        for k, piece in enumerate(self.pieces):
            here = ~done & hits[k]
            if not here.any():
                continue
            t = self._t_on(k, values[here])
            le[here], chord[here], twist[here], lateral[here] = self._at_t(piece, t)
            done |= here
        if not done.all():
            missing = values[~done].tolist()
            raise refused(
                f"Gomboc surface {self.name!r}",
                f"no element at the span coordinate(s) {missing}",
                caller_site(),
                surface=self.name,
                element=[piece_name(piece) for piece in self.pieces],
                value=missing[0],
                values=missing,
            )
        return GombocCut(le, chord, twist, lateral)

    def t_of(self, piece: int, values: ArrayLike) -> NDArray[np.float64]:
        """The span parameter t of each span coordinate of `values` (a number or a 1-D
        sequence) on `pieces[piece]`, by bisection. A value that the path of the piece reaches
        at two places, or does not reach, raises `InvalidDefinition` with the element and the
        value."""
        self._index(piece)
        return self._t_on(piece, np.atleast_1d(np.asarray(values, dtype=np.float64)))

    def cut_at_t(self, piece: int, t: ArrayLike) -> GombocCut:
        """The sections of `pieces[piece]` at the span parameters `t` (a number or a 1-D
        sequence, in the range of the rondure of its element). The same rule as `cut`, with no
        bisection."""
        self._index(piece)
        values = np.atleast_1d(np.asarray(t, dtype=np.float64))
        return GombocCut(*self._at_t(self.pieces[piece], values))

    def mid_distance(self, values: Sequence[float] | NDArray[np.float64]) -> NDArray[np.float64]:
        """For each segment between two span coordinates of `values`, the largest distance
        between the mean of its two end sections and the source section at its middle, at the
        chordwise parameter of the loops of the loft with 40 points around
        (`loft_chord_parameter()`, the default of `loft`), on the base shape of `section` (the
        shape whose flap angle is nearest 0). For a part with no bend made of these sections,
        this is the distance of its loft to the source at its mid station: the loft is ruled
        between two sections, point to point."""
        values = np.asarray(values, dtype=np.float64)
        xy = self.section.base_xy()
        ends = self.cut(values)
        middle = self.cut(0.5 * (values[:-1] + values[1:]))
        largest = np.zeros(values.size - 1)
        for shape in shape_at(xy, loft_chord_parameter()):
            points, mid = ends.points(shape), middle.points(shape)
            gap = np.linalg.norm(0.5 * (points[:-1] + points[1:]) - mid, axis=-1).max(axis=1)
            largest = np.maximum(largest, gap)
        return largest

    def _index(self, piece: int) -> None:
        if isinstance(piece, bool) or not isinstance(piece, int) or not (
            0 <= piece < len(self.pieces)
        ):
            raise refused(
                f"Gomboc surface {self.name!r}",
                f"piece {piece!r} is not an index of its {len(self.pieces)} pieces",
                caller_site(),
                field="piece",
            )

    def _refused(self, problem: str, piece: GombocPiece, value: float) -> InvalidDefinition:
        return refused(f"Gomboc surface {self.name!r}", problem, caller_site(),
                       surface=self.name, element=piece_name(piece), value=value,
                       axis="xyz"[self.axis])

    def _check_joints(self, paths: tuple[_Path, ...], hits: NDArray[np.bool_],
                      values: NDArray[np.float64]) -> None:
        """Refuse a value that two pieces reach, unless it is at an end of each of them (the
        joint of two pieces)."""
        for j in np.flatnonzero(hits.sum(axis=0) > 1):
            value = float(values[j])
            on = [k for k in range(len(self.pieces)) if hits[k, j]]
            if all(paths[k].at_end(value) for k in on):
                continue
            names = " and ".join(repr(piece_name(self.pieces[k])) for k in on)
            raise self._refused(
                f"the span coordinate {'xyz'[self.axis]} = {value:g} m is reached at two places: "
                f"on the elements {names}, away from their joint. The pieces overlap: place them "
                "end to end, or give each station on its element by its t",
                self.pieces[on[0]], value,
            )

    def _t_on(self, k: int, values: NDArray[np.float64]) -> NDArray[np.float64]:
        """The t of each value on piece `k`: bisection on the run of its path that holds it,
        then the check of the residual."""
        piece, path = self.pieces[k], self._paths[k]
        runs = path.runs_with(values)
        count = runs.sum(axis=0)
        word = "xyz"[self.axis]
        if (count == 0).any():
            value = float(values[np.flatnonzero(count == 0)[0]])
            raise self._refused(
                f"the span coordinate {word} = {value:g} m is not reached by the path of the "
                f"element {piece_name(piece)!r} (it goes from {path.s[0]:g} to {path.s[-1]:g} "
                "m)", piece, value)
        if path.flat:
            value = float(values[0])
            raise self._refused(
                f"the span coordinate {word} = {value:g} m is reached at two places of the path "
                f"of the element {piece_name(piece)!r}: its {word} does not change along its "
                f"span. Give the station by its t", piece, value)
        if (count > 1).any():
            value = float(values[np.flatnonzero(count > 1)[0]])
            turns = ", ".join(f"{path.t[a]:.3g}" for a, _ in path.runs[1:])
            raise self._refused(
                f"the span coordinate {word} = {value:g} m is reached at two places of the path "
                f"of the element {piece_name(piece)!r}: the path turns back (near t = "
                f"{turns}). Give the station by its t, or by the coordinate of another axis",
                piece, value)
        t = np.zeros(values.size)
        which = np.argmax(runs, axis=0)
        for run in np.unique(which):
            a, b = path.runs[int(run)]
            here = which == run
            low, high = float(path.t[a]), float(path.t[b])
            t[here] = np.clip(_solve_t(piece, self.axis, values[here], low, high), low, high)
        residual = np.abs(_span(piece, t)[:, self.axis] - values)
        if (residual > _RESIDUAL * path.scale).any():
            j = int(np.argmax(residual))
            raise self._refused(
                f"the span coordinate {word} = {values[j]:g} m is not reached by the path of the "
                f"element {piece_name(piece)!r}: the bisection ends {residual[j]:.3g} m from "
                "it", piece, float(values[j]))
        return t

    def _at_t(self, piece: GombocPiece, t: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """Leading edge, chord, twist and lateral direction of `piece` at each t."""
        stations = piece.element.station(t)
        if np.any(stations.twist_rad != 0.0):
            raise refused(
                f"Gomboc surface {self.name!r}",
                f"element {piece.element.name!r} has a twist that is not 0; the cut has no rule "
                "for the twist of a .foil element",
                caller_site(),
                element=piece.element.name,
            )
        # The lateral direction: the tangent of the quarter-chord curve, in the (y, z) plane,
        # turned so that the span coordinate increases (decreases with `descending`).
        low, high = _t_ends(piece)
        ahead = _span(piece, np.clip(t + _TANGENT_STEP, low, high))
        behind = _span(piece, np.clip(t - _TANGENT_STEP, low, high))
        tangent = ahead - behind
        tangent[:, 0] = 0.0
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        tangent *= np.sign(tangent[:, self.axis])[:, None]
        if self.descending:
            tangent = -tangent
        edge = _span(piece, t)
        if self.incidence_rad != 0.0:
            # Turn about the quarter chord: the quarter-chord point stays (as the old plant,
            # fcs-sandbox2 cad/wings.py:69-98).
            quarter = edge - 0.25 * stations.chord_m[:, None] * _X_AXIS
            angle = self.incidence_rad
            turned = -_X_AXIS * math.cos(angle) + np.cross(tangent, -_X_AXIS) * math.sin(angle)
            edge = quarter - 0.25 * stations.chord_m[:, None] * turned
        twist = np.full(t.size, self.incidence_rad)
        return edge, np.array(stations.chord_m), twist, tangent


def piece_name(piece: GombocPiece) -> str:
    """The name of the element of a piece. For a mirrored piece: the name of the reflection
    when the file gives one, else `<element> (mirrored)`."""
    element = piece.element
    if piece.mirror_y:
        return element.reflected_name or f"{element.name} (mirrored)"
    return element.name


_PATH_SAMPLES = 256
"""The steps of t of the sample of the path of a piece (the breaks of its rondure are added).
A choice of the cut, not physics: the sample finds where the span coordinate turns back."""

_RESIDUAL = 1e-9
"""After the bisection, the span coordinate of the found t is within this fraction of the size
of the path (at least 1 m) of the value. Round-off only."""


@dataclass(frozen=True, eq=False)
class _Path:
    """The span coordinate `s` of a piece at the sample `t`, and its runs: the pairs of sample
    indexes `(a, b)` between which `s` changes in one direction. `flat`: `s` does not change.
    `scale`: the size of the path, at least 1 m. `tol`: the round-off of a span coordinate."""

    t: NDArray[np.float64]
    s: NDArray[np.float64]
    runs: tuple[tuple[int, int], ...]
    flat: bool
    scale: float
    tol: float

    def runs_with(self, values: NDArray[np.float64]) -> NDArray[np.bool_]:
        """For each run and each value (runs, n): the run holds the value, within `tol`."""
        ends = np.array([[self.s[a], self.s[b]] for a, b in self.runs])
        low = ends.min(axis=1)[:, None] - self.tol
        high = ends.max(axis=1)[:, None] + self.tol
        return (values[None, :] >= low) & (values[None, :] <= high)

    def at_end(self, value: float) -> bool:
        """The value is the span coordinate of the first or the last point of the path."""
        return bool(min(abs(value - self.s[0]), abs(value - self.s[-1])) <= self.tol)


def _path(piece: GombocPiece, axis: int) -> _Path:
    """The sample of the path of `piece` along the body axis `axis`, and its runs."""
    low, high = _t_ends(piece)
    t = np.unique(np.concatenate([np.linspace(low, high, _PATH_SAMPLES + 1),
                                  piece.element.rondure.breaks]))
    s = _span(piece, t)[:, axis]
    scale = max(1.0, float(np.max(np.abs(s[[0, -1]]))))
    tol = 1e-12 * scale  # the tolerance of the joint of two pieces
    step = np.diff(s)
    sign = np.where(np.abs(step) <= tol, 0.0, np.sign(step))
    moving = np.flatnonzero(sign)
    if moving.size == 0:
        return _Path(t, s, ((0, t.size - 1),), True, scale, tol)
    # A step of no change joins the run before it. A run starts at the sample where the sign of
    # the step changes: the turn.
    starts = moving[1:][sign[moving[1:]] != sign[moving[:-1]]]
    bounds = [0, *(int(i) for i in starts), t.size - 1]
    return _Path(t, s, tuple(pairwise(bounds)), False, scale, tol)


def _t_ends(piece: GombocPiece) -> NDArray[np.float64]:
    """The first and the last t of the rondure of the element of `piece`."""
    return np.array(piece.element.rondure.breaks[[0, -1]], dtype=np.float64)


def _span(piece: GombocPiece, t: NDArray[np.float64]) -> NDArray[np.float64]:
    """The leading edge of `piece` at each t (no incidence), body axes (n, 3)."""
    return leading_edge_body(piece.element.station(t), piece.origin_m, piece.mirror_y)


def _solve_t(piece: GombocPiece, axis: int, values: NDArray[np.float64], t_low: float,
             t_high: float) -> NDArray[np.float64]:
    """The t in [t_low, t_high] of each span coordinate of `values` on `piece`, by bisection.
    The span coordinate must change in one direction on [t_low, t_high] (a run of the path)."""
    ends = _span(piece, np.array([t_low, t_high]))[:, axis]
    rising = ends[1] > ends[0]
    low, high = np.full(values.size, t_low), np.full(values.size, t_high)
    for _ in range(_SOLVE_STEPS):
        middle = 0.5 * (low + high)
        below = _span(piece, middle)[:, axis] < values
        ahead = below if rising else ~below
        low, high = np.where(ahead, middle, low), np.where(ahead, high, middle)
    return 0.5 * (low + high)


def loft_chord_parameter(around: int = 40) -> NDArray[np.float64]:
    """The chordwise parameter s of the loops of `loft(part, around=around)`
    (`hydrosandbox.mesh.loft`): cosine spacing from 0 at the leading edge to 1 at the trailing
    edge, `around / 2 + 1` values. The default is the default of `loft`."""
    m = around // 2
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0
    return s


def shape_at(xy: ArrayLike, s: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The upper and the lower points (k, 2) of the shape `xy` (Selig order) at the chordwise
    parameter `s`: x = x_le + s (1 - x_le), y by linear interpolation on each side."""
    points = np.asarray(xy, dtype=np.float64)
    fraction = np.asarray(s, dtype=np.float64)
    lead = int(np.argmin(points[:, 0]))
    upper, lower = points[: lead + 1][::-1], points[lead:]
    x = points[lead, 0] + fraction * (1.0 - points[lead, 0])
    return (
        np.column_stack([x, np.interp(x, upper[:, 0], upper[:, 1])]),
        np.column_stack([x, np.interp(x, lower[:, 0], lower[:, 1])]),
    )
