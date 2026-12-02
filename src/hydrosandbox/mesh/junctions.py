"""Junction stations and junction ends of the lifting parts (design 19.13, item 1; design 19.17,
rule A). The stations of a part are the own stations of its shape (`Shape.stations`; for a typed
shape, one station at each section). A junction station is an inner station of a lifting part
that a station of another lifting part touches: a hard point of the strip layout, where the
lattice keeps a ring edge. A junction end is an end station of a lifting part that the mean
surface of another lifting part touches: the lattice puts no free tip width there. The names of
the parts must be unique (the result is by part name; a `Craft` makes sure of this).

- The line of a station is its mean line, `part.shape.mean_surface(eta_k, x)` with `x` at
  `_CHORD_POINTS` values from 0 to 1. The lines are in body axes at zero joint angles, as the
  lattice.
- Station `k` of part A is a junction when it is an inner station (not an end) and, for a
  station `m` of another part B (an end station or an inner station), the smallest distance from
  the points of the line of B to the polyline of the line of A is not more than
  `JUNCTION_FRACTION` times the chord of A at station `k` (`Shape.station`).
- A part that meets another part where the other part has no station gets no station there. The
  gate `junction_clearance` reports that junction.
- The first or the last station of part A is a junction end when the smallest distance from the
  points of its line to the mean surface of another part B is not more than `JUNCTION_FRACTION`
  times the chord of A at that end. The mean surface of B is the triangles between the lines of
  its stations, two triangles for each cell of four neighbour points (for a typed shape the
  surface between two sections is ruled). So an end is a junction end also where B has no
  station.

The foot snap (design 19.23, rule F, with the rulings R7 to R9, R15 and R16 of the plan;
`snap_junction_ends`) moves the nodes of each junction end onto the lattice of the other part and
welds them onto a node line of it at a hard point of its strip layout, and makes a `Junction`
record of each welded junction end.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import Foil, LiftingPart, frame_of
from hydrosandbox.mesh.lattice import SAME_ETA, LatticeMesh, hard_points, rings_and_collocation

JUNCTION_FRACTION = 0.05
"""Two station lines touch when they are not farther apart than this fraction of the chord of the
inner station. It is also the limit of a junction end (`junction_ends`): an end station is a
junction end when one point of its line is not farther than this fraction of the chord at
that end from the mean surface of another part (one point of the line is enough). And it is
the limit of the gate `junction_clearance` (`hydrosandbox.mesh.gates` imports it): the smallest
distance from a collocation point to a ring edge or to a collocation point of another part, as a
fraction of the ring chord. A first setting of a mesh guard, not physics, with no source in the
corpus."""

_CHORD_POINTS = 17
"""The count of points along the chord on the line of a station (design 19.13, item 1). A mesh
guard with no source."""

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
    `moved_m` is the largest move of a node of the end by the foot snap, and `lean_rad` is the
    largest angle, over the nodes of the end row, between the line from the node at the nearest
    hard point of the strip layout to the node of the end before the snap and the same line after
    it (a value in the gate report; no limit, no gate; design 19.25, decision 9)."""

    part: str
    end: int
    other: str
    line: int
    moved_m: float
    lean_rad: float


def junction_stations(parts: Sequence[LiftingPart]) -> dict[str, tuple[float, ...]]:
    """For each part name: the `eta` (increasing) of each inner station of the shape that a
    station of another part of `parts` touches (module docstring). A part with no such station
    has an empty tuple."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    lines = [part.shape.mean_surface(part.shape.stations, x)[0] for part in parts]
    found: dict[str, tuple[float, ...]] = {}
    for i, part in enumerate(parts):
        others = [line.reshape(-1, 3) for j, line in enumerate(lines) if j != i]
        if not others:
            found[part.name] = ()
            continue
        points = np.concatenate(others)
        shape = part.shape
        eta = shape.stations
        found[part.name] = tuple(
            float(eta[k])
            for k in range(1, eta.size - 1)
            if _distance(points, lines[i][k])
            <= JUNCTION_FRACTION * shape.station(eta[k]).chord_m
        )
    return found


def junction_ends(parts: Sequence[LiftingPart]) -> dict[str, tuple[bool, bool]]:
    """For each part name: whether the first and the last station of the shape is a junction
    end, the mean surface of another part of `parts` touches it (module docstring). A
    part with no other part has two free ends."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    lines = [part.shape.mean_surface(part.shape.stations, x)[0] for part in parts]
    surfaces = [grid_triangles(line)[0] for line in lines]
    found: dict[str, tuple[bool, bool]] = {}
    for i, part in enumerate(parts):
        others = [surface for j, surface in enumerate(surfaces) if j != i]
        first, last = part.shape.station(0.0).chord_m, part.shape.station(1.0).chord_m
        found[part.name] = (
            _touches(lines[i][0], JUNCTION_FRACTION * first, others),
            _touches(lines[i][-1], JUNCTION_FRACTION * last, others),
        )
    return found


def snap_junction_ends(
    parts: Sequence[LiftingPart], lattices: Mapping[str, LatticeMesh]
) -> tuple[
    dict[str, LatticeMesh], tuple[Junction, ...], tuple[str, ...], tuple[tuple[str, int, str], ...]
]:
    """The foot snap of design 19.23, rule F, with the rulings R7 to R9, R15 and R16 of the plan:
    `(lattices, records, notes, snapped)`. `lattices` holds the lattice of each part of `parts`
    (by name), as built. "As built" below is the node grid before any snap, so the result does
    not depend on the order of the parts. `snapped` holds `(part, end, other)` for each junction
    end that moves in 1, with a record or with a note (ruling R16).

    For each junction end (`junction_ends`), with the limit `JUNCTION_FRACTION` times the end
    chord (the distance from the first to the last node of the end row):

    1. Each node of the end row moves along its line (the direction from its inner neighbour
       node to it) to the nearest crossing (both senses) of that line with the triangles
       (`grid_triangles`) of the node grid of another part, as built, when the move is not more
       than the limit. The other part of the end is the part with the most crossings. No
       crossing: no move, a note and no record. When the end line is the weld line of a record
       of another part (an L junction on a cambered foil), the note says that this part is
       joined on the end.
    2. Two parts on different frames: a note and no record. Else the node line of the other part
       (as built) nearest to the moved nodes that have a crossing, of the node lines that can
       take the weld (ruling R15): a node line at a hard point of the strip layout of the other
       part (`hard_points` with the flaps and the junction stations of that part), or a node line
       that is not farther than `_AT_THE_FOOT_M` from these nodes. When the largest distance of
       these nodes to its polyline is not more than the limit, each of them moves to the nearest
       point of the polyline (the weld) and the end gets a `Junction` record; else a note (with
       the distance to that line, or that no line can take the weld) and no record. So a
       junction with no station on the other part gets no record (design 19.23), and the place
       of a weld does not change with the strip count.
    3. A node with no crossing gets the total move of the nearest node (by chord index) that has
       one.
    4. The rows from the nearest hard point of the strip layout (`hard_points`) to the end move
       with the end: row `i` by `f_i` times the move of the end, `f_i = (eta_i - eta_hard) /
       (eta_end - eta_hard)`. So the strips of that segment keep one width (design 19.13).
    5. `ring_nodes` and `collocation` are made again from the moved nodes. Then each ring node of
       the end row, except the last, moves along its line (the direction from its inner
       neighbour ring node to it) onto the node grid of the other part, as built, as in 1; a ring
       node with no crossing gets the move of the nearest ring node of the row that has one. So a
       ring edge of the end ends on the other lattice. The last ring node (aft of the trailing
       edge) stays on the line from the ring node before it through the trailing-edge node, as
       `rings_and_collocation` puts it: else the bound side of the trailing-edge ring, which
       ends at the trailing-edge node, is not on the side of its own ring.

    `normals`, `eta` and `flap` stay (a node moves in the surface of its part)."""
    ends = junction_ends(parts)
    stations = junction_stations(parts)
    grids = {part.name: np.asarray(lattices[part.name].nodes) for part in parts}
    surfaces = {name: grid_triangles(grid)[0] for name, grid in grids.items()}
    snapped = dict(lattices)
    records: list[Junction] = []
    notes: list[str] = []
    snapped_ends: list[tuple[str, int, str]] = []
    no_lattice: list[tuple[int, str, int]] = []
    for part in parts:
        built = grids[part.name]
        lat = lattices[part.name]
        others = [other for other in parts if other.name != part.name]
        moves = np.zeros_like(built)
        ring_snaps: list[tuple[int, Triangles, float]] = []
        for end in (0, 1):
            if not ends[part.name][end]:
                continue
            label = f"{part.name} end {end}"
            row, inner = (0, 1) if end == 0 else (-1, -2)
            points = built[row]
            limit_m = JUNCTION_FRACTION * float(np.linalg.norm(points[-1] - points[0]))
            step, source = _line_moves(
                points, _unit(points - built[inner]), [surfaces[o.name] for o in others], limit_m
            )
            hit = np.flatnonzero(source >= 0)
            if hit.size == 0:
                no_lattice.append((len(notes), part.name, end))
                notes.append(f"{label}: no lattice of another part under it")
                continue
            other = others[int(np.argmax(np.bincount(source[hit], minlength=len(others))))]
            snapped_ends.append((part.name, end, other.name))
            welded: int | None = None
            if frame_of(other) != frame_of(part):
                notes.append(f"{label}: {other.name} is on another frame, no wake rule")
            else:
                hard = _at_hard_points(other, lattices[other.name].eta, stations[other.name])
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
            share = _share(part, lat.eta, end, stations[part.name])
            if welded is not None:
                moved_m = float(np.max(np.linalg.norm(step, axis=-1)))
                lean_rad = _lean(built, row, share, step)
                records.append(Junction(part.name, end, other.name, welded, moved_m, lean_rad))
            moves += share[:, None, None] * step[None, :, :]
            ring_snaps.append((row, surfaces[other.name], limit_m))
        if not ring_snaps:
            continue
        nodes = built + moves
        ring_nodes, collocation = rings_and_collocation(nodes)
        for row, surface, limit_m in ring_snaps:
            inner = 1 if row == 0 else -2
            points = ring_nodes[row, :-1]
            step, source = _line_moves(
                points, _unit(points - ring_nodes[inner, :-1]), [surface], limit_m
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
    for index, name, end in no_lattice:
        line = 0 if end == 0 else len(grids[name]) - 1
        joined = [f"{r.part} end {r.end}" for r in records if r.other == name and r.line == line]
        if joined:
            verb, record = (("is", "its record has") if len(joined) == 1
                            else ("are", "their records have"))
            notes[index] = (
                f"{name} end {end}: {' and '.join(joined)} {verb} joined on this end ({record} "
                "the wake rule); no lattice of another part under this end"
            )
    return snapped, tuple(records), tuple(notes), tuple(snapped_ends)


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
    part: LiftingPart, eta: NDArray[np.float64], end: int, junctions: Sequence[float]
) -> NDArray[np.float64]:
    """The fraction of the move of junction end `end` that each row of the lattice (at `eta`)
    gets: 1 at the end, 0 at the nearest hard point of the strip layout (`hard_points` with the
    flaps and the junction stations of the part) and on the other side of it, linear in `eta`
    between."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    points = hard_points(part, flaps, junctions)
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
    part: LiftingPart, eta: NDArray[np.float64], junctions: Sequence[float]
) -> NDArray[np.bool_]:
    """For each node line of the lattice of `part` (at `eta`): whether it is at a hard point of
    the strip layout of `part` (`hard_points` with the flaps and the `junctions` stations of the
    part), within `SAME_ETA`."""
    flaps = part.flaps if isinstance(part, Foil) else ()
    points = np.asarray(hard_points(part, flaps, junctions))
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


def _touches(points: NDArray[np.float64], limit_m: float, surfaces: list[Triangles]) -> bool:
    """Whether the smallest distance from `points` (n, 3) to one of `surfaces` is not more than
    `limit_m`."""
    return any(
        float(np.min(point_triangle_distances(points, surface)[1])) <= limit_m
        for surface in surfaces
    )
