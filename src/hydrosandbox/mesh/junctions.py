"""Junction stations and junction ends of the lifting parts (design 19.13, item 1; design 19.17,
rule A). A junction station is an inner section station of a lifting part that a section
station of another lifting part touches: a hard point of the strip layout, where the lattice
keeps a ring edge. A junction end is an end section station of a lifting part that the mean
surface of another lifting part touches: the lattice puts no free tip width there. The names of
the parts must be unique (the result is by part name; a `Vessel` makes sure of this).

- The line of a station is its mean line, `mean_surface(part, eta_k, x)` with `x` at
  `_CHORD_POINTS` values from 0 to 1. The lines are in body axes at zero joint angles, as the
  lattice.
- Station `k` of part A is a junction when it is an inner station (not an end) and, for a
  station `m` of another part B (an end station or an inner station), the smallest distance from
  the points of the line of B to the polyline of the line of A is not more than
  `JUNCTION_FRACTION` times the chord of section `k` of A.
- A part that meets another part where the other part has no section gets no station there. The
  gate `junction_clearance` reports that junction.
- The first or the last section station of part A is a junction end when the smallest distance
  from the points of its line to the mean surface of another part B is not more than
  `JUNCTION_FRACTION` times the chord of that end section of A. The mean surface of B is the
  triangles between the lines of its section stations, two triangles for each cell of four
  neighbour points (the surface between two sections is ruled, `hydrosandbox.mesh.stations`).
  So an end is a junction end also where B has no section.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.mesh.plan import station_eta
from hydrosandbox.mesh.stations import mean_surface

JUNCTION_FRACTION = 0.05
"""Two station lines touch when they are not farther apart than this fraction of the chord of the
inner station. It is also the limit of a junction end (`junction_ends`): an end station is a
junction end when one point of its line is not farther than this fraction of the chord of the
end section from the mean surface of another part (one point of the line is enough). And it is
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


def junction_stations(parts: Sequence[LiftingPart]) -> dict[str, tuple[float, ...]]:
    """For each part name: the `eta` (increasing) of each inner section station that a section
    station of another part of `parts` touches (module docstring). A part with no such station
    has an empty tuple."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    lines = [mean_surface(part, station_eta(part), x)[0] for part in parts]
    found: dict[str, tuple[float, ...]] = {}
    for i, part in enumerate(parts):
        others = [line.reshape(-1, 3) for j, line in enumerate(lines) if j != i]
        if not others:
            found[part.name] = ()
            continue
        points = np.concatenate(others)
        eta = station_eta(part)
        found[part.name] = tuple(
            float(eta[k])
            for k in range(1, len(part.sections) - 1)
            if _distance(points, lines[i][k]) <= JUNCTION_FRACTION * part.sections[k].chord_m
        )
    return found


def junction_ends(parts: Sequence[LiftingPart]) -> dict[str, tuple[bool, bool]]:
    """For each part name: whether the first and the last section station of the part is a
    junction end, the mean surface of another part of `parts` touches it (module docstring). A
    part with no other part has two free ends."""
    x = np.linspace(0.0, 1.0, _CHORD_POINTS)
    lines = [mean_surface(part, station_eta(part), x)[0] for part in parts]
    surfaces = [grid_triangles(line)[0] for line in lines]
    found: dict[str, tuple[bool, bool]] = {}
    for i, part in enumerate(parts):
        others = [surface for j, surface in enumerate(surfaces) if j != i]
        first, last = part.sections[0].chord_m, part.sections[-1].chord_m
        found[part.name] = (
            _touches(lines[i][0], JUNCTION_FRACTION * first, others),
            _touches(lines[i][-1], JUNCTION_FRACTION * last, others),
        )
    return found


def point_segment_distances(
    points: NDArray[np.float64], start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """(n_points, n_segments): the distance from each point to each segment `start -> end`. A
    segment of zero length is its start point. Dense: the gates give it one block only
    (`hydrosandbox.mesh.gates.nearest_ratio` makes the blocks)."""
    along = end - start
    length2 = np.sum(along * along, axis=-1)
    offset = points[:, None, :] - start[None, :, :]
    t = np.sum(offset * along[None], axis=-1) / np.where(length2 > 0.0, length2, 1.0)
    t = np.clip(t, 0.0, 1.0)
    nearest = start[None] + t[..., None] * along[None]
    return np.linalg.norm(points[:, None, :] - nearest, axis=-1)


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
