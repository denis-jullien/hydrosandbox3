"""Declared junctions of the lifting parts (design 6.3; design 19.17, rule A) and the foot snap
(design 19.23, rule F). The names of the parts must be unique (the result is by part name; a
`Craft` makes sure of this).

A part says on which part an end stands: `ends_on` of a `Foil` or a `Strut`, a mapping from an
end (`"first"`: the end at `eta` 0; `"last"`: the end at `eta` 1) to the other part.
`declared_junctions` finds the place of each declared end on the other part. That place is a hard
point of the strip layout of the other part, where its lattice keeps a ring edge. A joined end
gets no free tip width.

- The line of a station is its mean line, `part.shape.mean_surface(eta, x)` with `x` at
  `_CHORD_POINTS` values from 0 to 1, but the candidate line of a break in the place search is
  the node line of the lattice there (`Shape.node_surface`, below). The lines are in body axes
  at zero joint angles, as the lattice. The line of an end is the line of the end station of
  the part.
- The mean surface of a part is the triangles between the lines of its surface stations
  (`surface_eta`), two triangles for each cell of four neighbour points. For a typed shape these
  are its own stations (`Shape.stations`; the surface between two sections is ruled). For a
  shape that is not typed the stations get the seed and the places of the loft rule
  (`hydrosandbox.mesh.loft.tolerance_eta`) on the points of the lines, so the triangles are
  within the tolerance of the solve (`hs.Solve.loft_tolerance`) of its mean surface (design
  6.3).
- The distance of an end to a part is the smallest distance from the points of the line of the
  end to the mean surface of the part. A declared end that is farther than `JUNCTION_FRACTION`
  times the chord of the part at that end (the end chord) is refused, with the distance.
- A declared end with a stated length (`end_gap_m` of the part; rule 3 of the POC craft design,
  6.3) is continued. Each point of the line of the end moves along its line (the direction from
  the same chord point of the neighbour surface station line of the part to it) to the nearest
  crossing with the mean surface of the other part, when the move is not more than the stated
  length. The nearest crossing is in either sense: an end that passes through the other part is
  cut back to its mean surface. A point with no crossing takes the move of the nearest point (by
  chord index) that has one. The moved points are the line of the continued end. When no point
  has a crossing within the stated length, the crossings at any length give the line of the
  continued end. An end whose line does not meet the other part at any length is refused. The
  snap (below) refuses an end with a stated length that does not reach each node of its end row
  that is over the other part, and an end with a stated length with no node of its end row over
  the other part and with no record of another part joined on it (below). An end with no entry
  keeps the rule above.
- The place on the other part: each own station, corner and break of the other part
  (`Shape.stations`, `Shape.corners`, `Shape.breaks`; the line of a break is the node line of
  the lattice there, `Shape.node_surface`) whose line is not farther than
  `JUNCTION_FRACTION` times the end chord from the line of the end (the smallest distance from
  the points of the line of the end to the polyline of the line of the station) is a candidate;
  the place is the nearest candidate. With no candidate, the place of an end with no stated
  length is the `eta` whose station line is nearest to the line of the end (`_nearest_eta`); the
  next item gives the place of a continued end with no candidate. For a continued end the
  candidates are measured from the line of the continued end, and the limit stays
  `JUNCTION_FRACTION` times the end chord: the stated length does not widen the search, so the
  place is not a far break.
- The place of a continued end with no candidate (Denis 2026-12-21, stop S2 of the POC craft
  plan; design 6.3): the station line of the other part under the foremost point of the line of
  the continued end that is over the other part. That point is the first point, in the order of
  the chord points from the leading edge, whose line along the span meets the mean surface of
  the other part within the stated length (at any length when no point meets it within the
  stated length). The station under it is the result of `_nearest_eta` with that one point.
  Reason: a continued end can cross several station lines of the other part (on the POC front
  strut 4 of its 17 chord points are over the wing). Each of these points is on the mean
  surface, so the smallest distance over all the points has one minimum for each, and the
  search over all the points stopped at one of them with no rule (a mirror pair of struts got
  places 7.7 mm off a mirror). Stated limits: a mesh rule with no source. The nodes of the end
  row aft of that point move sideways by the width of the station range (10.7 mm at 5 degrees
  on the POC). When the foremost point is at the leading edge of the other part, the place can
  step by one point with a change of a parameter. An end with no stated length keeps the search
  over all the points of its line.
- An end on an end (ruling T22 of the plan): one declaration makes a junction. When the place
  is an end of the other part (`eta` 0 or 1: an L junction, or two foils whose ends meet), that
  end of the other part is joined too if the mean surface of the declaring part is not farther
  than `JUNCTION_FRACTION` times its end chord (the rule of the junction ends before design
  6.3). It needs no second declaration and gives no warning. A declaration from both sides is
  a loop: Python cannot make it (a part must exist before another part can hold it), and a
  document with it is refused. The joined end gets the snap, and its note says that the
  declaring part is joined on it.
- An end that is not declared and is not farther than `JUNCTION_FRACTION` times its chord from
  another part is a free tip. The mesh gives a `JunctionWarning` that names the two parts.
- A declared end can also touch a third part (not farther than `JUNCTION_FRACTION` times its
  end chord from it). An end stands on one part only, so that part gets no ring edge there.
  `Junctions.touches` holds each such end, and the gate `junction_clearance` names it. This
  rule and the end on an end read the line of the end as made, not continued, with the limit
  `JUNCTION_FRACTION` times the end chord.

The foot snap (design 19.23, rule F, with the rulings R7 to R9, R15 and R16 of the plan;
`snap_joined_ends`) moves the nodes of each joined end onto the lattice of the other part and
welds them onto a node line of it at a hard point of its strip layout, and makes a `Junction`
record of each welded end. The node move and the ring move of an end reach `reach_m`: the
stated length of a continued end, else `JUNCTION_FRACTION` times the end chord. The weld keeps
`JUNCTION_FRACTION` times the end chord for each end.

For an end with a stated length the stated length must reach each node of the end row that is
over the other part (stop S1 of the POC craft plan, Denis 2026-12-21; design 6.3). A node is
over the other part when its line along the span (the line of the node move) meets the node
grid of the other part, as built, at any length. When one of these nodes needs more than the
stated length, the part is refused (`InvalidDefinition`), and the text gives the largest length
over these nodes: one correction is enough. A node whose line does not meet the other part (a
foot node aft of the trailing edge of the other part) asks for no length. The check reads the
lattice nodes, not the points of the line of the end of `declared_junctions`: the solver reads
the lattice. So the refusal comes from the mesh (`hs.mesh`, `hs.mesh_unchecked`, `hs.describe`
with a solve), not from `declared_junctions`. Stated limit: a node line that meets the other
part far from the end (a far part of a curved other part) counts as over it.

An end with a stated length that gets no junction is refused also (Denis 2026-12-22; design
6.3). This is an end whose line meets the other part in `declared_junctions`, with no node of
its end row over the other part, and with no record of another part joined on this end. No
length makes such an end join, so the text gives the facts (0 of the nodes of the end row are
over the other part) and no length. An end with no stated length keeps the note "no lattice of
another part under it". An end that the record of another part joins keeps the note that says
that this part is joined on the end, also with a stated length.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import owner_text, refused
from hydrosandbox.definition.parts import END_NAMES, Foil, LiftingPart, frame_of
from hydrosandbox.definition.shape import Shape
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh, hard_points, rings_and_collocation
from hydrosandbox.mesh.loft import tolerance_eta
from hydrosandbox.mesh.solve import LOFT_TOLERANCE

JUNCTION_FRACTION = 0.05
"""An end stands on another part when it is not farther than this fraction of its end chord from
the mean surface of the other part (one point of the line of the end is enough): a declared end
farther away is refused (an end with a stated length, `end_gap_m`, has that length in place of
this limit, and for the node move and the ring move of the snap: `reach_m`; the weld of the snap
keeps this limit), and an end that is not declared and is nearer
gives a warning. A station, a corner or a break of the other part is a place of the end when its
line is not farther than this fraction of the end chord from the line of the end (also for an
end with a stated length: from the line of the continued end). It is also the limit of the gate
`junction_clearance` (`hydrosandbox.mesh.gates` imports it): the smallest distance from a
collocation point to a ring edge or to a collocation point of another part, as a fraction of
the ring chord. A first setting of a mesh guard, not physics, with no source in the corpus."""

_CHORD_POINTS = 17
"""The count of points along the chord on the line of a station (design 19.13, item 1). A mesh
guard with no source."""

_SEARCH_SAMPLES = 200
"""The search of the nearest station line (`_nearest_eta`) first samples the other part at this
count of equal steps of `eta`, plus its own stations. A setting of the search, no source."""

_SEARCH_TOL = 1e-12
"""The search of the nearest station line stops when its bracket is not wider than this, in
`eta` (a thousandth of `SAME_ETA`). A setting of the search, no source."""

_GOLDEN = 0.5 * (np.sqrt(5.0) - 1.0)
"""The golden section ratio of the bracket search, about 0.618."""

_ZOOM_STEPS = 64
"""The search of the nearest station line on a shape that is not typed (`_nearest_eta`) measures
the bracket at this count of equal steps in one call of the shape, and keeps the two steps around
the nearest: the bracket gets 32 times narrower at each call. A setting of the search, no
source."""

_BORDER = 1e-9
"""Round-off on the barycentric coordinates of a point in the plane of a triangle: a point on the
border of the triangle is inside. Round-off only."""

_PARALLEL = 1e-9
"""The line of a node does not cross a triangle when the cosine of the angle between the line and
the normal of the triangle is not more than this value (the line is in the plane). Round-off
only."""

_AT_THE_FOOT_M = 1e-9
"""A node line of the other part that is not a hard point of its strip layout can take the weld
of a junction end when the moved nodes are not farther than this from it (ruling R15 of the
plan, design 19.24). Round-off only, no source."""


@dataclass(frozen=True)
class Junction:
    """The record of one junction (design 19.23, rules E and F). `part` is the part A with the
    junction end, `end` is 0 (its first station) or 1 (its last station), `other` is the part B
    that the end is on, `line` is the span node index of the node line of B that the end is on,
    `moved_m` is the largest move of a node of the end by the foot snap (for an end with a
    stated length, `end_gap_m`, this is the continuation of the end: each node of the end row
    that is over the other part reaches it, so it is the length of the node that needs the
    most, with the weld), and `lean_rad` is the
    largest angle, over the nodes of the end row, between the line from the node at the nearest
    hard point of the strip layout to the node of the end before the snap and the same line after
    it (a value in the gate report; no limit, no gate; design 19.25, decision 9)."""

    part: str
    end: int
    other: str
    line: int
    moved_m: float
    lean_rad: float


@dataclass(frozen=True)
class JoinedEnd:
    """One joined end (module docstring). `part` and `end` (0: the first end, 1: the last end)
    name the end; `other` is the part that it stands on; `eta` is the place on `other`.
    `declared` is True for an end that `ends_on` of `part` declares, and False for an end of
    `part` that is the place of a declared end of `other` (an end on an end)."""

    part: str
    end: int
    other: str
    eta: float
    declared: bool


@dataclass(frozen=True)
class TouchedEnd:
    """A declared end that also touches a third part (module docstring). `part` and `end` (0:
    the first end, 1: the last end) name the end; `other` is the part that `ends_on` of `part`
    declares it on; `touched` is the third part that it touches (it is not farther than
    `JUNCTION_FRACTION` times its end chord from the mean surface of `touched`)."""

    part: str
    end: int
    other: str
    touched: str


@dataclass(frozen=True)
class Junctions:
    """The junctions of a set of lifting parts (`declared_junctions`).

    - `ends`: each joined end, in the order of the parts, then end 0 before end 1.
    - `free`: the text of each end that is not declared and is near another part (a free tip;
      the mesh gives each as a `JunctionWarning`), in the same order.
    - `touches`: each declared end that also touches a third part, in the order of `ends`, then
      in the order of the parts.
    """

    ends: tuple[JoinedEnd, ...]
    free: tuple[str, ...]
    touches: tuple[TouchedEnd, ...] = ()

    def places(self, name: str) -> tuple[float, ...]:
        """The places on the part `name` that are not an end of it (`eta` between 0 and 1),
        increasing, each one time: hard points of its strip layout."""
        found = {item.eta for item in self.ends if item.other == name and 0.0 < item.eta < 1.0}
        return tuple(sorted(found))

    def joined(self, name: str) -> tuple[bool, bool]:
        """Whether the first and the last end of the part `name` is a joined end."""
        ends = {item.end for item in self.ends if item.part == name}
        return (0 in ends, 1 in ends)

    def other(self, name: str, end: int) -> str | None:
        """The part that the end `end` of the part `name` stands on, or None for a free end."""
        for item in self.ends:
            if item.part == name and item.end == end:
                return item.other
        return None


def declared_junctions(
    parts: Sequence[LiftingPart],
    *,
    shapes: Mapping[str, Shape] | None = None,
    tolerance: float = LOFT_TOLERANCE,
) -> Junctions:
    """The joined ends of `parts`, the place of each and the free ends near another part (module
    docstring). Each part of `ends_on` of a part must be in `parts` (a `Craft` makes sure of
    this). The place and the texts read the part of `parts` with the name of the declared part.
    A declared end that is too far from the other part is refused (`InvalidDefinition`) with
    the distance, the two part names and the site of the declaration. An end with a stated
    length (`end_gap_m`) is refused here only when its line does not meet the other part; the
    snap (`snap_joined_ends`) refuses a stated length that is too short, and an end with a
    stated length that gets no junction (no node of its end row over the other part, and no
    other part joined on this end). `shapes` holds the shape
    to read for each part, by name (the mesh gives the shapes that it reads, `Shape.sampled`);
    None reads `part.shape`. `tolerance` is the tolerance of the surface stations of a shape that
    is not typed (`surface_eta`). Each caller in the package gives `hs.Solve.loft_tolerance` of
    its solve. The default is the default of `hs.Solve` (`LOFT_TOLERANCE`, 1e-3), for a reader
    that has no solve: the baseline adapter (`tests/baseline/adapter.py`, the hard points of the
    typed crafts) and the tests of typed parts. A typed part does not read it."""
    shape_of = _shapes_of(parts, shapes)
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    etas = {name: surface_eta(shape, tolerance) for name, shape in shape_of.items()}
    lines = {name: shape.mean_surface(etas[name], x)[0] for name, shape in shape_of.items()}
    surfaces = {name: grid_triangles(line)[0] for name, line in lines.items()}
    by_name = {part.name: part for part in parts}
    found: list[JoinedEnd] = []
    touches: list[TouchedEnd] = []
    for part in parts:
        for end, (end_name, declared) in _declared(part).items():
            owner = owner_text(type(part).__name__.lower(), part.name)
            if by_name.get(declared.name) != declared:
                raise refused(
                    owner,
                    f"ends_on[{end_name!r}] is the part {declared.name!r}, which is not one of "
                    "the lifting parts of the mesh",
                    part.declared_at,
                    field="ends_on",
                    end=end_name,
                    other=declared.name,
                )
            other = by_name[declared.name]
            points = lines[part.name][0 if end == 0 else -1]
            chord_m = shape_of[part.name].station(float(end)).chord_m
            limit_m = JUNCTION_FRACTION * chord_m
            distance_m = _surface_distance(points, surfaces[other.name])
            gap_m = _stated(part, end)
            if gap_m is not None:
                inner = lines[part.name][1 if end == 0 else -2]
                moves, source = _line_moves(
                    points, _unit(points - inner), [surfaces[other.name]], gap_m
                )
                hit = np.flatnonzero(source >= 0)
                if hit.size == 0:
                    # No point meets the other part within the stated length: the place comes
                    # from the crossings at any length, and the snap refuses the end with the
                    # length that each node of its end row needs (`snap_joined_ends`).
                    moves, source = _line_moves(
                        points, _unit(points - inner), [surfaces[other.name]], np.inf
                    )
                    hit = np.flatnonzero(source >= 0)
                if hit.size == 0:
                    raise refused(
                        owner,
                        f"ends_on[{end_name!r}]: the {end_name} end is {distance_m:.4g} m "
                        f"({distance_m / chord_m:.3g} x its chord) from the mean surface of "
                        f"{shape_of[other.name].owner}; its line along the span does not meet "
                        f"that surface; move the end onto {other.name!r} or do not declare it",
                        part.declared_at,
                        field="end_gap_m",
                        end=end_name,
                        part=part.name,
                        other=other.name,
                        distance_m=distance_m,
                        along_span_m=None,
                        end_gap_m=gap_m,
                    )
                continued = points + moves[_nearest_of(hit, len(points))]
                eta = _place(continued, limit_m, shape_of[other.name], etas[other.name],
                             lines[other.name], x, search=continued[hit[:1]])
            elif distance_m > limit_m:
                raise refused(
                    owner,
                    f"ends_on[{end_name!r}]: the {end_name} end is {distance_m:.4g} m "
                    f"({distance_m / chord_m:.3g} x its chord) from the mean surface of "
                    f"{shape_of[other.name].owner}, more than {JUNCTION_FRACTION:g} x its chord "
                    f"({limit_m:.4g} m); move the end onto {other.name!r} or do not declare it",
                    part.declared_at,
                    field="ends_on",
                    end=end_name,
                    part=part.name,
                    other=other.name,
                    distance_m=distance_m,
                    limit_m=limit_m,
                )
            else:
                eta = _place(points, limit_m, shape_of[other.name], etas[other.name],
                             lines[other.name], x)
            found.append(JoinedEnd(part.name, end, other.name, eta, True))
            touches += [
                TouchedEnd(part.name, end, other.name, third.name)
                for third in parts
                if third.name not in (part.name, other.name)
                and _near_distance(points, surfaces[third.name], limit_m) <= limit_m
            ]
    found += _ends_on_ends(found, by_name, shape_of, lines, surfaces)
    order = {part.name: index for index, part in enumerate(parts)}
    found.sort(key=lambda item: (order[item.part], item.end))
    joined = {(item.part, item.end) for item in found}
    free: list[str] = []
    for part in parts:
        for end in (0, 1):
            if (part.name, end) in joined:
                continue
            text = _free_text(part, shape_of, end, lines[part.name], [
                (other, surfaces[other.name]) for other in parts if other.name != part.name
            ])
            if text is not None:
                free.append(text)
    return Junctions(tuple(found), tuple(free), tuple(touches))


def surface_eta(shape: Shape, tolerance: float) -> NDArray[np.float64]:
    """The stations of the lines of the mean surface of `shape` that a junction end is measured
    against (module docstring): the own stations of the shape (`Shape.stations`) with the places
    of the loft rule (`hydrosandbox.mesh.loft.tolerance_eta`) on the points of the lines (the
    `_CHORD_POINTS` points of a station line), with `tolerance` a fraction of the mean chord. The
    rule first cuts each element into `SEED_STEPS` (8) equal steps (the seed), so an element whose
    surface crosses the straight blend at its middle (an S-shaped element) is refined. A typed
    shape: its own stations, the array `shape.stations` itself."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)

    def points(eta: NDArray[np.float64]) -> NDArray[np.float64]:
        return shape.mean_surface(eta, x)[0]

    return tolerance_eta(shape, shape.stations, points, tolerance,
                         surface="the mean surface that a junction end is measured against")


def _shapes_of(
    parts: Sequence[LiftingPart], shapes: Mapping[str, Shape] | None
) -> dict[str, Shape]:
    """The shape to read for each part of `parts`, by name: the shape of `shapes`, or
    `part.shape` when `shapes` is None."""
    if shapes is None:
        return {part.name: part.shape for part in parts}
    return {part.name: shapes[part.name] for part in parts}


def _declared(part: LiftingPart) -> dict[int, tuple[str, LiftingPart]]:
    """The declared ends of `part`: end index (0 or 1) to the end name and the other part."""
    if part.ends_on is None:
        return {}
    return {
        index: (name, part.ends_on[name])
        for index, name in enumerate(END_NAMES)
        if name in part.ends_on
    }


def _stated(part: LiftingPart, end: int) -> float | None:
    """The stated length (`end_gap_m`) of the end `end` (0 or 1) of `part`, or None."""
    if part.end_gap_m is None:
        return None
    return dict(part.end_gap_m).get(END_NAMES[end])


def reach_m(gap_m: float | None, end_chord_m: float) -> float:
    """The reach of an end (module docstring): its stated length `gap_m` (`end_gap_m`, rule 3
    of the POC craft design, 6.3; `_stated`), else (None) `JUNCTION_FRACTION` times
    `end_chord_m`."""
    return JUNCTION_FRACTION * end_chord_m if gap_m is None else gap_m


def _ends_on_ends(
    declared: list[JoinedEnd],
    by_name: Mapping[str, LiftingPart],
    shape_of: Mapping[str, Shape],
    lines: Mapping[str, NDArray[np.float64]],
    surfaces: Mapping[str, Triangles],
) -> list[JoinedEnd]:
    """The ends on an end (module docstring; ruling T22 of the plan): for each declared end whose
    place is an end of the other part, that end of the other part when it is not declared and
    touches the declaring part (it is not farther than `JUNCTION_FRACTION` times its own end
    chord from the mean surface of the declaring part).

    One declaration makes the junction: an L junction, or two foils whose ends meet, needs one
    `ends_on` only, and the end of the other part that it joins gives no `JunctionWarning`. A
    declaration from both sides is a loop: Python cannot make it (a part must exist before
    another part can hold it), and a document with it is refused."""
    taken = {(item.part, item.end) for item in declared}
    found: list[JoinedEnd] = []
    for item in declared:
        if SAME_ETA < item.eta < 1.0 - SAME_ETA:
            continue
        end = 0 if item.eta <= SAME_ETA else 1
        if (item.other, end) in taken:
            continue
        other = by_name[item.other]
        points = lines[other.name][0 if end == 0 else -1]
        limit_m = JUNCTION_FRACTION * shape_of[other.name].station(float(end)).chord_m
        if _surface_distance(points, surfaces[item.part]) <= limit_m:
            place = 0.0 if item.end == 0 else 1.0
            found.append(JoinedEnd(other.name, end, item.part, place, False))
            taken.add((other.name, end))
    return found


def _free_text(
    part: LiftingPart,
    shape_of: Mapping[str, Shape],
    end: int,
    lines: NDArray[np.float64],
    others: list[tuple[LiftingPart, Triangles]],
) -> str | None:
    """The warning text of the end `end` of `part` when it is not farther than
    `JUNCTION_FRACTION` times its chord from another part (the nearest is named), else None."""
    points = lines[0 if end == 0 else -1]
    chord_m = shape_of[part.name].station(float(end)).chord_m
    limit_m = JUNCTION_FRACTION * chord_m
    near = [(_near_distance(points, surface, limit_m), other) for other, surface in others]
    near = [(distance, other) for distance, other in near if distance <= limit_m]
    if not near:
        return None
    distance_m, other = min(near, key=lambda pair: pair[0])
    name = END_NAMES[end]
    return (
        f"{shape_of[part.name].owner}: the {name} end is {distance_m:.4g} m "
        f"({distance_m / chord_m:.3g} x its chord) from the mean surface of "
        f"{shape_of[other.name].owner}, and no ends_on declares it: "
        f"it is a free tip. If it stands on {other.name!r}, give "
        f"ends_on={{{name!r}: {other.name}}}; declared at {part.declared_at}"
    )


def _surface_distance(points: NDArray[np.float64], surface: Triangles) -> float:
    """The smallest distance from `points` (n, 3) to the triangles `surface`."""
    return float(np.min(point_triangle_distances(points, surface)[1]))


def _near_distance(points: NDArray[np.float64], surface: Triangles, limit_m: float) -> float:
    """`_surface_distance` when it can be `limit_m` or less, else infinity. The distance from a
    point to the box of the corners of the triangles is not more than its distance to the
    triangles, so a surface whose box is farther than `2 limit_m` from each point (a margin far
    above round-off) is not measured. Only for a reader that keeps a distance of `limit_m` or
    less: the result is the same, with less time."""
    a, b, c, _ = surface
    if len(a):
        corners = np.concatenate((a, b, c))
        outside = np.maximum(np.maximum(corners.min(axis=0) - points,
                                        points - corners.max(axis=0)), 0.0)
        if float(np.min(np.linalg.norm(outside, axis=1))) > 2.0 * limit_m:
            return float("inf")
    return _surface_distance(points, surface)


def _place(
    points: NDArray[np.float64],
    limit_m: float,
    shape: Shape,
    eta_lines: NDArray[np.float64],
    lines: NDArray[np.float64],
    x: NDArray[np.float64],
    *,
    search: NDArray[np.float64] | None = None,
) -> float:
    """The place on the other part of the end with the line `points` (module docstring). `lines`
    holds the line of each surface station `eta_lines` of `shape` (`surface_eta`); they hold the
    own stations of `shape`. The candidates are the own stations, the corners and the breaks,
    not the places that the loft rule adds. A candidate that is not exactly a value of
    `eta_lines`, and each break, gets its line from `Shape.node_surface`: the node line of the
    lattice at that place, on which the snap welds the end (at a joint of a spline part with a
    declared tolerance it can be the element before the break; `lines` holds the shape, the
    element after). With no candidate, the place is the station line
    nearest to `search` (`_nearest_eta`); None: nearest to `points`. A continued end gives as
    `search` its foremost point that is over the other part (module docstring)."""
    stations = shape.stations
    breaks = {float(item.eta) for item in shape.breaks}

    def node_line(eta: float) -> NDArray[np.float64]:
        return shape.node_surface([eta], x)[0][0]

    rows = np.minimum(np.searchsorted(eta_lines, stations), eta_lines.size - 1)
    candidates: list[tuple[float, NDArray[np.float64]]] = [
        (float(eta), lines[k] if eta_lines[k] == eta and eta not in breaks else node_line(eta))
        for k, eta in zip(rows, stations, strict=True)
    ]
    known = {value for value, _ in candidates}
    extra = [float(item.eta) for item in (*shape.corners, *shape.breaks)]
    for eta in extra:
        if eta not in known:
            at = np.flatnonzero(eta_lines == eta)
            line = lines[at[0]] if at.size and eta not in breaks else node_line(eta)
            candidates.append((eta, line))
            known.add(eta)
    near = [(_distance(points, line), eta) for eta, line in candidates]
    near = [(distance, eta) for distance, eta in near if distance <= limit_m]
    if near:
        return min(near, key=lambda pair: pair[0])[1]
    return _nearest_eta(points if search is None else search, shape, x)


def _nearest_eta(points: NDArray[np.float64], shape: Shape, x: NDArray[np.float64]) -> float:
    """The `eta` of the station line of `shape` nearest to `points` (the smallest distance from
    the points to the polyline of the line). The search samples `eta` at `_SEARCH_SAMPLES` equal
    steps and at the own stations, then narrows the bracket around the nearest sample by the
    golden section until it is not wider than `_SEARCH_TOL`. It gives the nearest `eta` that it
    measured. Near the nearest line the distance can be flat to round-off (a foot above the
    line: `sqrt(gap^2 + offset^2)`), so the search can stop a little beside the true place. A
    result that is not farther than `SAME_ETA` from a sample is that sample (two hard points
    nearer than `SAME_ETA` are one): a foot over the middle of a foil gets 0.5, not 0.5 minus
    round-off. When the distance is 0 over a range of `eta` (a foot with no stated length on the
    mean surface whose chord line crosses several station lines of the other part), the search
    gives the first `eta` of that range that it measured, not the middle of the foot. A continued
    end gives one point only (`_place`), so this range does not occur for it.

    On a shape that is not typed, one place costs as much as many places in one call (a spline
    shape finds the parameter of each `eta` by a Newton iteration), so the narrowing is not the
    golden section: at each call it measures `_ZOOM_STEPS` equal steps of the bracket and keeps
    the two steps around the nearest (`_zoomed_eta`). A ruled shape (`Shape.ruled`: the typed
    shape) keeps the golden section."""
    if not shape.ruled:
        return _zoomed_eta(points, shape, x)

    def distance(eta: float) -> float:
        return _distance(points, shape.mean_surface([eta], x)[0][0])

    grid = np.unique(np.concatenate((shape.stations, np.linspace(0.0, 1.0, _SEARCH_SAMPLES + 1))))
    sampled = shape.mean_surface(grid, x)[0]
    measured = [_distance(points, line) for line in sampled]
    k = int(np.argmin(measured))
    best, place = measured[k], float(grid[k])
    low, high = float(grid[max(k - 1, 0)]), float(grid[min(k + 1, grid.size - 1)])
    left = high - _GOLDEN * (high - low)
    right = low + _GOLDEN * (high - low)
    at_left, at_right = distance(left), distance(right)
    while True:
        for value, eta in ((at_left, left), (at_right, right)):
            if value < best:
                best, place = value, eta
        if high - low <= _SEARCH_TOL:
            nearest = int(np.argmin(np.abs(grid - place)))
            return float(grid[nearest]) if abs(grid[nearest] - place) <= SAME_ETA else float(place)
        if at_left <= at_right:
            high, right, at_right = right, left, at_left
            left = high - _GOLDEN * (high - low)
            at_left = distance(left)
        else:
            low, left, at_left = left, right, at_right
            right = low + _GOLDEN * (high - low)
            at_right = distance(right)


def _zoomed_eta(points: NDArray[np.float64], shape: Shape, x: NDArray[np.float64]) -> float:
    """`_nearest_eta` on a shape that is not typed: the samples of `_nearest_eta`, then at each
    call of the shape `_ZOOM_STEPS` equal steps of the bracket, until the bracket is not wider than
    `_SEARCH_TOL`. The nearest `eta` measured, and the same rule at a sample (`SAME_ETA`)."""
    grid = np.unique(np.concatenate((shape.stations, np.linspace(0.0, 1.0, _SEARCH_SAMPLES + 1))))
    measured = _line_distances(points, shape.mean_surface(grid, x)[0])
    k = int(np.argmin(measured))
    best, place = float(measured[k]), float(grid[k])
    low, high = float(grid[max(k - 1, 0)]), float(grid[min(k + 1, grid.size - 1)])
    while high - low > _SEARCH_TOL:
        eta = np.linspace(low, high, _ZOOM_STEPS + 1)
        measured = _line_distances(points, shape.mean_surface(eta, x)[0])
        j = int(np.argmin(measured))
        if measured[j] < best:
            best, place = float(measured[j]), float(eta[j])
        low, high = float(eta[max(j - 1, 0)]), float(eta[min(j + 1, eta.size - 1)])
    nearest = int(np.argmin(np.abs(grid - place)))
    return float(grid[nearest]) if abs(grid[nearest] - place) <= SAME_ETA else place


def _line_distances(points: NDArray[np.float64], lines: NDArray[np.float64]) -> NDArray[np.float64]:
    """For each line of `lines` (e, p, 3): the smallest distance from `points` (n, 3) to its
    polyline, (e,)."""
    count, size = lines.shape[0], lines.shape[1] - 1
    found = point_segment_distances(points, lines[:, :-1].reshape(-1, 3),
                                    lines[:, 1:].reshape(-1, 3))
    return np.min(found.reshape(points.shape[0], count, size), axis=(0, 2))


def snap_joined_ends(
    parts: Sequence[LiftingPart],
    lattices: Mapping[str, LatticeMesh],
    junctions: Junctions,
    *,
    shapes: Mapping[str, Shape] | None = None,
) -> tuple[
    dict[str, LatticeMesh], tuple[Junction, ...], tuple[str, ...], tuple[tuple[str, int, str], ...]
]:
    """The foot snap of design 19.23, rule F, with the rulings R7 to R9, R15 and R16 of the plan:
    `(lattices, records, notes, snapped)`. `lattices` holds the lattice of each part of `parts`
    (by name), as built. "As built" below is the node grid before any snap, so the result does
    not depend on the order of the parts. `snapped` holds `(part, end, other)` for each junction
    end that moves in 1, with a record or with a note (ruling R16).

    For each joined end of `junctions` (`declared_junctions`), with the limit
    `JUNCTION_FRACTION` times the end chord (the distance from the first to the last node of the
    end row) and the reach `reach_m` of the end (the stated length of an end with `end_gap_m`,
    else the limit; a joined end that is not declared, an end on an end, has no stated length):

    1. Each node of the end row moves along its line (the direction from its inner neighbour
       node to it) to the nearest crossing (both senses) of that line with the triangles
       (`grid_triangles`) of the node grid of the other part of the end, as built, when the
       move is not more than the reach. For an end with a stated length, a node whose line
       has a crossing at any length is over the other part; when one of these nodes needs more
       than the stated length, the part is refused (`InvalidDefinition`, module docstring) with
       the largest length over these nodes. No crossing: no move, a note and no record. When the
       end line is the weld line of a record of another part (an end on an end: an L junction
       on a cambered foil), the note says that this part is joined on the end. Else an end with
       a stated length and no crossing is refused (module docstring): it gets no junction. The
       refusal comes after all the parts, when all the records exist.
    2. Two parts on different frames: a note and no record. Else the node line of the other part
       (as built) nearest to the moved nodes that have a crossing, of the node lines that can
       take the weld (ruling R15): a node line at a hard point of the strip layout of the other
       part (`hard_points` with the flaps and the junction places of that part), or a node line
       that is not farther than `_AT_THE_FOOT_M` from these nodes. When the largest distance of
       these nodes to its polyline is not more than the limit (also for an end with a stated
       length: the moved nodes are at the crossing, so a stated length does not let the weld
       take a far hard point, design 6.3), each of them moves to the nearest
       point of the polyline (the weld) and the end gets a `Junction` record; else a note (with
       the distance to that line, or that no line can take the weld) and no record. The place
       of the end on the other part is a hard point (design 6.3), so the place of a weld does
       not change with the strip count.
    3. A node with no crossing gets the total move of the nearest node (by chord index) that has
       one.
    4. The rows from the nearest hard point of the strip layout (`hard_points`) to the end move
       with the end: row `i` by `f_i` times the move of the end, `f_i = (eta_i - eta_hard) /
       (eta_end - eta_hard)`. So the strips of that segment keep one width (design 19.13).
    5. `ring_nodes` and `collocation` are made again from the moved nodes. Then each ring node of
       the end row, except the last, moves along its line (the direction from its inner
       neighbour ring node to it) onto the node grid of the other part, as built, as in 1 (with
       the reach); a ring
       node with no crossing gets the move of the nearest ring node of the row that has one. So a
       ring edge of the end ends on the other lattice. The last ring node (aft of the trailing
       edge) stays on the line from the ring node before it through the trailing-edge node, as
       `rings_and_collocation` puts it: else the bound side of the trailing-edge ring, which
       ends at the trailing-edge node, is not on the side of its own ring.

    `normals`, `eta` and `flap` stay (a node moves in the surface of its part).

    The place of a declared end is a hard point of the other part (design 6.3), so in most
    cases a node line is at the place and the end is welded there. The notes of 2 come when
    the short end rule of the lattice leaves the place out (an end near a free tip of the other
    part): then no node line is at the place, and the end gets the note "no node line ... at a
    hard point or at the foot", or the note "beside the node lines" when the nearest node line
    at another hard point is farther than the limit. The weld onto a node line that is not at
    a hard point (`_AT_THE_FOOT_M`) also stays for that case. The tests give the snap the places
    of the search before design 6.3 to reach each branch on its old geometry.

    `shapes` holds the shape to read for each part, by name (the hard points; the mesh gives the
    shapes that it reads, `Shape.sampled`); None reads `part.shape`."""
    shape_of = _shapes_of(parts, shapes)
    by_name = {part.name: part for part in parts}
    grids = {part.name: np.asarray(lattices[part.name].nodes) for part in parts}
    surfaces = {name: grid_triangles(grid)[0] for name, grid in grids.items()}
    snapped = dict(lattices)
    records: list[Junction] = []
    notes: list[str] = []
    snapped_ends: list[tuple[str, int, str]] = []
    no_lattice: list[tuple[int, str, int, str]] = []
    for part in parts:
        built = grids[part.name]
        lat = lattices[part.name]
        moves = np.zeros_like(built)
        ring_snaps: list[tuple[int, Triangles, float]] = []
        for end in (0, 1):
            name = junctions.other(part.name, end)
            if name is None:
                continue
            other = by_name[name]
            label = f"{part.name} end {end}"
            row, inner = (0, 1) if end == 0 else (-1, -2)
            points = built[row]
            chord_m = float(np.linalg.norm(points[-1] - points[0]))
            limit_m = JUNCTION_FRACTION * chord_m
            gap_m = _stated(part, end)
            reach = reach_m(gap_m, chord_m)
            stated = gap_m is not None
            step, source = _line_moves(
                points, _unit(points - built[inner]), [surfaces[other.name]],
                np.inf if stated else reach,
            )
            hit = np.flatnonzero(source >= 0)
            if stated and hit.size:
                need_m = float(np.max(np.linalg.norm(step[hit], axis=1)))
                if need_m > reach:
                    distance_m = _surface_distance(points, surfaces[name])
                    raise refused(
                        owner_text(type(part).__name__.lower(), part.name),
                        _stated_reach_text(end, nodes=len(points), over=hit.size,
                                           ratio=distance_m / chord_m, distance_m=distance_m,
                                           need_m=need_m, gap_m=reach,
                                           other_owner=shape_of[name].owner, other=name),
                        part.declared_at,
                        field="end_gap_m",
                        end=END_NAMES[end],
                        part=part.name,
                        other=name,
                        distance_m=distance_m,
                        along_span_m=need_m,
                        end_gap_m=reach,
                    )
            if hit.size == 0:
                no_lattice.append((len(notes), part.name, end, name))
                notes.append(f"{label}: no lattice of another part under it")
                continue
            snapped_ends.append((part.name, end, other.name))
            welded: int | None = None
            if frame_of(other) != frame_of(part):
                notes.append(f"{label}: {other.name} is on another frame, no wake rule")
            else:
                hard = _at_hard_points(
                    other, shape_of[name], lattices[other.name].eta, junctions.places(name)
                )
                line, distance_m = _nearest_line(points[hit] + step[hit], grids[other.name], hard)
                if line < 0:
                    notes.append(
                        f"{label}: no node line of {other.name} at a hard point or at the foot, "
                        "no wake rule"
                    )
                elif distance_m > limit_m:
                    notes.append(
                        f"{label}: beside the node lines of {other.name} "
                        f"({distance_m * 1e3:.3f} mm), no wake rule"
                    )
                else:
                    feet = _segment_feet(points[hit] + step[hit], grids[other.name][line])
                    step[hit] = feet - points[hit]
                    welded = line
            step = step[_nearest_of(hit, len(points))]
            share = _share(part, shape_of[part.name], lat.eta, end, junctions.places(part.name))
            if welded is not None:
                moved_m = float(np.max(np.linalg.norm(step, axis=-1)))
                lean_rad = _lean(built, row, share, step)
                records.append(Junction(part.name, end, other.name, welded, moved_m, lean_rad))
            moves += share[:, None, None] * step[None, :, :]
            ring_snaps.append((row, surfaces[other.name], reach))
        if not ring_snaps:
            continue
        nodes = built + moves
        ring_nodes, collocation = rings_and_collocation(nodes)
        for row, surface, reach in ring_snaps:
            inner = 1 if row == 0 else -2
            points = ring_nodes[row, :-1]
            step, source = _line_moves(
                points, _unit(points - ring_nodes[inner, :-1]), [surface], reach
            )
            hit = np.flatnonzero(source >= 0)
            if hit.size:
                ring_nodes[row, :-1] = points + step[_nearest_of(hit, len(points))]
            # The ring node aft of the trailing edge stays on the line from the ring node before
            # it through the trailing-edge node, as `rings_and_collocation` puts it: the bound
            # side of the trailing-edge ring ends at that node (`Layout`).
            ring_nodes[row, -1] = nodes[row, -1] + (nodes[row, -1] - ring_nodes[row, -2]) / 3.0
        snapped[part.name] = replace(
            lat, nodes=nodes, ring_nodes=ring_nodes, collocation=collocation
        )
    for index, name, end, other in no_lattice:
        line = 0 if end == 0 else len(grids[name]) - 1
        joined = [f"{r.part} end {r.end}" for r in records if r.other == name and r.line == line]
        if joined:
            verb, record = (("is", "its record has") if len(joined) == 1
                            else ("are", "their records have"))
            notes[index] = (
                f"{name} end {end}: {' and '.join(joined)} {verb} joined on this end ({record} "
                "the wake rule); no lattice of another part under this end"
            )
            continue
        stated_part = by_name[name]
        gap_m = _stated(stated_part, end)
        if gap_m is not None:
            # Denis 2026-12-22 (design 6.3): a stated end that gets no junction is refused. No
            # length makes this end join, so the text gives the facts and no length.
            row_nodes = grids[name].shape[1]
            raise refused(
                owner_text(type(stated_part).__name__.lower(), name),
                _no_junction_text(end, nodes=row_nodes, gap_m=gap_m,
                                  other_owner=shape_of[other].owner),
                stated_part.declared_at,
                field="end_gap_m",
                end=END_NAMES[end],
                part=name,
                other=other,
                over=0,
                nodes=row_nodes,
                end_gap_m=gap_m,
            )
    return snapped, tuple(records), tuple(notes), tuple(snapped_ends)


def _no_junction_text(end: int, *, nodes: int, gap_m: float, other_owner: str) -> str:
    """The text of the refusal of an end with a stated length (`end_gap_m`) that gets no
    junction (`snap_joined_ends`): no node of its end row (`nodes` nodes) is over the lattice of
    the other part, and no record of another part is joined on this end."""
    end_name = END_NAMES[end]
    return (
        f"ends_on[{end_name!r}]: 0 of the {nodes} nodes of the {end_name} end row are over the "
        f"lattice of {other_owner} (the line along the span of each node does not meet it at "
        f"any length), and no other part is joined on this end; end_gap_m[{end_name!r}] = "
        f"{gap_m:g} m is stated, and at this length and at each other length the mesh gives no "
        "junction record and no wake rule for this end"
    )


def _stated_reach_text(
    end: int,
    *,
    nodes: int,
    over: int,
    ratio: float,
    distance_m: float,
    need_m: float,
    gap_m: float,
    other_owner: str,
    other: str,
) -> str:
    """The text of the refusal of an end with a stated length (`end_gap_m`) that does not reach
    each node of its end row that is over the other part (`snap_joined_ends`, 1). The end row has
    `nodes` nodes, `over` of them are over the other part, and `need_m` is the largest length
    that one of them needs. `distance_m` is the distance of the end row from the other lattice,
    `ratio` that distance over the end chord."""
    end_name = END_NAMES[end]
    return (
        f"ends_on[{end_name!r}]: the {end_name} end is {distance_m:.4g} m "
        f"({ratio:.3g} x its chord) from the lattice of {other_owner}; {over} of "
        f"the {nodes} nodes of its end row are over that lattice, and the line along the "
        f"span of each of them meets it not more than {need_m:.4g} m from the end, more than "
        f"end_gap_m[{end_name!r}] = {gap_m:g} m; give end_gap_m[{end_name!r}] above "
        f"{need_m:.4g} m or move the end onto {other!r}"
    )


def _unit(vectors: NDArray[np.float64]) -> NDArray[np.float64]:
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def _nearest_of(hit: NDArray[np.int64], count: int) -> NDArray[np.int64]:
    """For each index from 0 to `count - 1`: the nearest index of `hit` (the lower one when two
    are equally near)."""
    return hit[np.argmin(np.abs(hit[None, :] - np.arange(count)[:, None]), axis=1)]


def _lean(
    built: NDArray[np.float64], row: int, share: NDArray[np.float64], step: NDArray[np.float64]
) -> float:
    """The largest angle (rad) over the nodes `j` of the end row `row` (0 or -1) of `built`
    (rows by span index) between `built[row, j] - built[hard, j]` and the same vector with
    `step[j]` added to the end. `hard` is the first row from the end whose `share` is 0 (to
    round-off, `_BORDER`). The lattice has no row at a tip hard point (its first row is a quarter
    of a strip from the tip). Then no row has a share of 0, and `built[hard]` is the point where
    the share of the line through the two rows nearest to that hard point reaches 0 (the line
    through them, extended). The angle is `atan2(|a x b|, a . b)`: no round-off near 0."""
    zero = np.flatnonzero(share <= _BORDER)
    if zero.size:
        hard = built[zero[0] if row == 0 else zero[-1]]
    else:
        near, next_near = (-1, -2) if row == 0 else (0, 1)
        weight = share[near] / (share[near] - share[next_near])
        hard = built[near] + weight * (built[next_near] - built[near])
    a = built[row] - hard
    b = a + step
    cross_norm = np.linalg.norm(np.cross(a, b), axis=-1)
    return float(np.max(np.arctan2(cross_norm, np.sum(a * b, axis=-1))))


def _share(
    part: LiftingPart,
    shape: Shape,
    eta: NDArray[np.float64],
    end: int,
    junctions: Sequence[float],
) -> NDArray[np.float64]:
    """The fraction of the move of junction end `end` that each row of the lattice (at `eta`)
    gets: 1 at the end, 0 at the nearest hard point of the strip layout (`hard_points` with the
    flaps and the junction places on the part) and on the other side of it, linear in `eta`
    between."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    points = hard_points(part, flaps, junctions, shape=shape)
    if end == 1:
        hard, tip = max(p for p in points if p < 1.0 - SAME_ETA), 1.0
    else:
        hard, tip = min(p for p in points if p > SAME_ETA), 0.0
    return np.clip((eta - hard) / (tip - hard), 0.0, 1.0)


def _line_moves(
    points: NDArray[np.float64],
    direction: NDArray[np.float64],
    surfaces: list[Triangles],
    limit_m: float,
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """For each point (n, 3) on its line of unit `direction` (n, 3): the move vector (n, 3) to
    the nearest crossing (both senses) of the line with a triangle of `surfaces`, and the index
    (n,) of that surface. A point with no crossing within `limit_m` has a zero move and index
    -1."""
    moves = np.zeros_like(points)
    size = np.full(len(points), np.inf)
    source = np.full(len(points), -1, dtype=np.int64)
    rows = np.arange(len(points))
    for index, (a, b, c, normal) in enumerate(surfaces):
        if len(a) == 0:
            continue
        across = direction @ normal.T
        crosses = np.abs(across) > _PARALLEL
        t = (np.sum(a * normal, axis=1)[None, :] - points @ normal.T) / np.where(
            crosses, across, 1.0
        )
        foot = (points[:, None, :] + t[..., None] * direction[:, None, :]).reshape(-1, 3)
        corners = [np.broadcast_to(v, (len(points), *v.shape)).reshape(-1, 3) for v in (a, b, c)]
        inside = crosses & in_triangle(foot, *corners).reshape(t.shape)
        nearest = np.argmin(np.where(inside, np.abs(t), np.inf), axis=1)
        best = np.where(inside[rows, nearest], np.abs(t[rows, nearest]), np.inf)
        better = (best < size) & (best <= limit_m)
        size[better] = best[better]
        source[better] = index
        moves[better] = t[rows, nearest][better, None] * direction[better]
    return moves, source


def _at_hard_points(
    part: LiftingPart, shape: Shape, eta: NDArray[np.float64], junctions: Sequence[float]
) -> NDArray[np.bool_]:
    """For each node line of the lattice of `part` (at `eta`): whether it is at a hard point of
    the strip layout of `part` (`hard_points` with the flaps and the `junctions` places on the
    part), within `SAME_ETA`."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    points = np.asarray(hard_points(part, flaps, junctions, shape=shape))
    return np.min(np.abs(np.asarray(eta)[:, None] - points[None, :]), axis=1) <= SAME_ETA


def _nearest_line(
    points: NDArray[np.float64], grid: NDArray[np.float64], hard: NDArray[np.bool_]
) -> tuple[int, float]:
    """The span node index of `grid` (i, j, 3) whose node polyline `grid[i]` is nearest to
    `points` (n, 3), by the largest distance of a point, and that distance. Only a line that can
    take the weld counts: a line with `hard` True (i,), or a line not farther than
    `_AT_THE_FOOT_M`. No such line: index -1 and an infinite distance."""
    largest = np.array(
        [
            float(np.max(np.min(point_segment_distances(points, line[:-1], line[1:]), axis=1)))
            for line in grid
        ]
    )
    weldable = hard | (largest <= _AT_THE_FOOT_M)
    if not weldable.any():
        return -1, float("inf")
    index = int(np.argmin(np.where(weldable, largest, np.inf)))
    return index, float(largest[index])


def _segment_feet(points: NDArray[np.float64], line: NDArray[np.float64]) -> NDArray[np.float64]:
    """For each point (n, 3): the nearest point of the polyline `line` (p, 3)."""
    feet = _feet(points, line[:-1], line[1:])
    k = np.argmin(np.linalg.norm(points[:, None, :] - feet, axis=-1), axis=1)
    return feet[np.arange(len(points)), k]


def _feet(
    points: NDArray[np.float64], start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """(n_points, n_segments, 3): the nearest point of each segment `start -> end` to each
    point. A segment of zero length is its start point."""
    along = end - start
    length2 = np.sum(along * along, axis=-1)
    offset = points[:, None, :] - start[None, :, :]
    t = np.sum(offset * along[None], axis=-1) / np.where(length2 > 0.0, length2, 1.0)
    t = np.clip(t, 0.0, 1.0)
    return start[None] + t[..., None] * along[None]


def point_segment_distances(
    points: NDArray[np.float64], start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """(n_points, n_segments): the distance from each point to each segment `start -> end`. A
    segment of zero length is its start point. Dense: the gates give it one block only
    (`hydrosandbox.mesh.gates.nearest_ratio` makes the blocks)."""
    return np.linalg.norm(points[:, None, :] - _feet(points, start, end), axis=-1)


def _distance(points: NDArray[np.float64], line: NDArray[np.float64]) -> float:
    """The smallest distance from `points` (n, 3) to the polyline `line` (p, 3)."""
    return float(np.min(point_segment_distances(points, line[:-1], line[1:])))


# A set of triangles: corners a, b and c (n, 3) and the unit normal (n, 3) of each.
type Triangles = tuple[
    NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
]


def point_triangle_distances(
    points: NDArray[np.float64], triangles: Triangles
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """(n_points, n_triangles) twice: the signed distance from each point to the plane of each
    triangle (by the normal of the triangle), and the distance from each point to each triangle.
    The distance is to the projection of the point when the projection is inside the triangle,
    else to the nearest of its three sides. Dense: the caller gives it blocks."""
    a, b, c, normal = triangles
    count = a.shape[0]
    plane = np.einsum("pk,tk->pt", points, normal) - np.sum(a * normal, axis=1)
    foot = (points[:, None, :] - plane[..., None] * normal[None]).reshape(-1, 3)
    corners = [np.broadcast_to(v, (points.shape[0], count, 3)).reshape(-1, 3) for v in (a, b, c)]
    inside = in_triangle(foot, *corners).reshape(points.shape[0], count)
    edges = np.minimum(
        np.minimum(point_segment_distances(points, a, b), point_segment_distances(points, b, c)),
        point_segment_distances(points, c, a),
    )
    return plane, np.where(inside, np.abs(plane), edges)


def in_triangle(
    point: NDArray[np.float64],
    a: NDArray[np.float64],
    b: NDArray[np.float64],
    c: NDArray[np.float64],
) -> NDArray[np.bool_]:
    """For points in the plane of their triangle: inside or on the border, within `_BORDER`."""
    v0, v1, v2 = b - a, c - a, point - a
    d00 = np.sum(v0 * v0, axis=1)
    d01 = np.sum(v0 * v1, axis=1)
    d11 = np.sum(v1 * v1, axis=1)
    d20 = np.sum(v2 * v0, axis=1)
    d21 = np.sum(v2 * v1, axis=1)
    det = d00 * d11 - d01 * d01
    u = (d11 * d20 - d01 * d21) / det
    v = (d00 * d21 - d01 * d20) / det
    return (u >= -_BORDER) & (v >= -_BORDER) & (u + v <= 1.0 + _BORDER)


def grid_triangles(grid: NDArray[np.float64]) -> tuple[Triangles, NDArray[np.bool_]]:
    """The surface of the grid of points `grid` (i, j, 3) as triangles: for each cell, the
    triangles `[i, j] [i, j + 1] [i + 1, j + 1]` and `[i, j] [i + 1, j + 1] [i + 1, j]` (all first
    triangles, then all second triangles). The triangles of zero area are left out; the mask
    (2 x cells,) tells which triangles are kept."""
    a = np.concatenate((grid[:-1, :-1], grid[:-1, :-1])).reshape(-1, 3)
    b = np.concatenate((grid[:-1, 1:], grid[1:, 1:])).reshape(-1, 3)
    c = np.concatenate((grid[1:, 1:], grid[1:, :-1])).reshape(-1, 3)
    normal = np.cross(b - a, c - a)
    size = np.linalg.norm(normal, axis=-1)
    keep = size > 0.0
    return (a[keep], b[keep], c[keep], normal[keep] / size[keep, None]), keep

