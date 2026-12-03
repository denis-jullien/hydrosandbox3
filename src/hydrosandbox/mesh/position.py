"""Position of a part: the distance between its loft and the surface of its source.

Shape gates do not see a part that is in the wrong place. This module measures the distance to
the source, and the `source_position` gate fails when that distance is too large.

- `distance_to_triangles(points, triangles)`: for each point, the exact distance to the nearest
  triangle. The nearest point of a triangle is in its face, on one of its three edges, or at one
  of its three corners. When the projection of the point on the plane of the triangle is inside
  the triangle, the distance is the distance to the plane. Else it is the distance to the nearest
  edge (a corner is an end of an edge). A triangle of zero area has no face: it is its longest
  edge (the other two edges are on it), or a point.
- `loft_triangles(loft)`: the faces of a loft as triangles.
- `source_position(part, deviation)`: the gate. The importer measures the deviation against
  the surface that the station rule gives at the section stations of the part (`loft(part)`
  with no `eta`: one loop at each section station, ruled between them). The number of points
  around a loop is the choice of the importer (400 in the CAD binding, 40 in the MiniPOC
  script); it is not the loft that `Mesh.lofts` holds (40 points, a loop at each lattice
  station). That surface does not depend on the solve, so the measure stays valid when the
  solve changes.

What the gate does not see. The gate reads the numbers of the import report; it does not
measure. It does not see:

- a part cut short: the source points outside the two end section planes are not in the
  coverage; `PartDeviation.uncovered_max_m` gives their largest distance, and no gate judges
  it;
- a lifting part that the report does not name: it gets no row (`hs describe` lists it);
- a pod: no position gate judges a pod;
- a wrong frame or pivot: the deviation is measured at zero joint angles, in body axes;
- the stored numbers themselves: a wrong number in the report is not found;
- for a craft from `.foil` files (the MiniPOC), a wrong placement number: the script places the
  part and its source surface with the same numbers, so the row measures the reader and the
  section count. A test against the old plant checks the placement.

The work goes in two passes. First a bounding-sphere pass: each triangle is inside the sphere
about its centroid through its farthest corner. The exact distance to the triangle with the
nearest centroid is an upper bound of the distance of a point, and the distance to a sphere is a
lower bound of the distance to its triangle. Only the (point, triangle) pairs whose lower bound
is not above the upper bound of the point go to the second pass, the exact distance. The first
pass goes in blocks of points with at most `PAIR_BLOCK` pairs in a block; the second in blocks
of `PAIR_BLOCK` pairs. Each (pairs, 3) array is then about 6.3 MB, each (points, triangles)
array about 2.1 MB. On a smooth surface the pass keeps a few tens of triangles per point; on
large triangles that overlap each other it keeps most of them and the work is near the dense
work.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.mesh.gates import PAIR_BLOCK, GateResult
from hydrosandbox.mesh.import_report import PartDeviation
from hydrosandbox.mesh.loft import Loft

POSITION_LIMIT = 0.01
"""`source_position`: the largest distance between the loft and its source, as a fraction of
the mean chord of the part. First setting of a mesh guard, not physics. Measured on the kitefoil
wing with 20 stations and a ruled loft: 0.77 mm on a mean chord of 92 mm, 0.84 % (spike report
of plan 1b)."""

_ROUND = 1e-14
"""The bounding-sphere pass: the round-off allowance on a squared distance, as a fraction of
the sum of the two squared distances from the origin (the error of the sum is below 2e-15 of
it). Round-off only."""
_RADIUS_MARGIN = 1e-9
"""The bounding-sphere pass: the radius of a sphere is larger by this fraction, so that
round-off does not put a corner outside. Round-off only."""
_FLAT = 1e-12
"""A triangle has zero area when twice its area is not above this times the square of its
longest edge. Round-off only."""
_MM = 1e3


class _Triangles(NamedTuple):
    """The corners, the edge vectors, the unit normal and the inward edge normals of triangles,
    and the squared length of each edge `(m, 3)`: ab, bc, ca. A triangle of zero area has `face`
    False and a zero normal."""

    a: NDArray[np.float64]
    b: NDArray[np.float64]
    c: NDArray[np.float64]
    ab: NDArray[np.float64]
    bc: NDArray[np.float64]
    ca: NDArray[np.float64]
    normal: NDArray[np.float64]
    in_ab: NDArray[np.float64]
    in_bc: NDArray[np.float64]
    in_ca: NDArray[np.float64]
    face: NDArray[np.bool_]
    length2: NDArray[np.float64]


def _triangles(t: NDArray[np.float64]) -> _Triangles:
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    ab, bc, ca = b - a, c - b, a - c
    cross = np.cross(ab, -ca)
    twice_area = np.linalg.norm(cross, axis=1)
    length2 = np.stack([np.sum(e * e, axis=1) for e in (ab, bc, ca)], axis=1)
    face = twice_area > _FLAT * length2.max(axis=1)
    normal = np.zeros_like(cross)
    normal[face] = cross[face] / twice_area[face, None]
    return _Triangles(
        a, b, c, ab, bc, ca, normal,
        np.cross(normal, ab), np.cross(normal, bc), np.cross(normal, ca),
        face, length2,
    )


def _array(label: str, values: ArrayLike, tail: tuple[int, ...]) -> NDArray[np.float64]:
    """`values` as a float array of shape `(n, *tail)`, all finite."""
    shape_text = "(n, " + ", ".join(str(size) for size in tail) + ")"
    try:
        array = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as error:
        raise InvalidGeometry(
            f"distance_to_triangles: {label} are not numbers ({error}); give an array {shape_text}",
            data={"field": label},
        ) from error
    if array.ndim != 1 + len(tail) or array.shape[1:] != tail:
        raise InvalidGeometry(
            f"distance_to_triangles: {label} have the shape {array.shape}; give {shape_text}",
            data={"field": label, "shape": list(array.shape)},
        )
    if not np.all(np.isfinite(array)):
        raise InvalidGeometry(
            f"distance_to_triangles: {label} hold a value that is not finite",
            data={"field": label},
        )
    return array


def distance_to_triangles(points: ArrayLike, triangles: ArrayLike) -> NDArray[np.float64]:
    """For each point `(n, 3)`, the distance to the nearest of the triangles `(m, 3, 3)`.

    Exact closest-point distance by the regions of a triangle (face, edges, corners); a
    triangle of zero area counts as its longest edge. Raise `InvalidGeometry` for a shape that
    is not `(n, 3)` and `(m, 3, 3)`, a value that is not finite, or no triangle.
    """
    p = _array("points", points, (3,))
    t = _array("triangles", triangles, (3, 3))
    if t.shape[0] == 0:
        raise InvalidGeometry(
            "distance_to_triangles: no triangle; give one or more", data={"field": "triangles"}
        )
    centre = t.reshape(-1, 3).mean(axis=0)  # smaller coordinates, smaller round-off
    p, t = p - centre, t - centre
    tri = _triangles(t)
    centroid = t.mean(axis=1)
    radius = np.linalg.norm(t - centroid[:, None], axis=2).max(axis=1) * (1.0 + _RADIUS_MARGIN)
    g2 = np.sum(centroid * centroid, axis=1)
    result = np.full(p.shape[0], np.inf)
    rows = max(1, PAIR_BLOCK // t.shape[0])
    for start in range(0, p.shape[0], rows):
        block = p[start : start + rows]
        p2 = np.sum(block * block, axis=1)
        square = p2[:, None] + g2[None] - 2.0 * (block @ centroid.T)  # (points, triangles)
        allowance = _ROUND * (p2[:, None] + g2[None])
        nearest = np.argmin(square, axis=1)
        best = _pair_distance(block, tri, nearest)  # the triangle of the nearest centroid
        lower = np.sqrt(np.maximum(square - allowance, 0.0)) - radius[None]
        point, triangle = np.nonzero(lower <= best[:, None])
        for k in range(0, point.size, PAIR_BLOCK):
            i, j = point[k : k + PAIR_BLOCK], triangle[k : k + PAIR_BLOCK]
            np.minimum.at(best, i, _pair_distance(block[i], tri, j))
        result[start : start + block.shape[0]] = best
    return result


def _pair_distance(
    points: NDArray[np.float64], tri: _Triangles, index: NDArray[np.intp]
) -> NDArray[np.float64]:
    """The distance from each point to the triangle `index` of its row."""
    ap = points - tri.a[index]
    bp = points - tri.b[index]
    cp = points - tri.c[index]
    length2 = tri.length2[index]
    edge = np.minimum(
        np.minimum(
            _to_segment(ap, tri.ab[index], length2[:, 0]),
            _to_segment(bp, tri.bc[index], length2[:, 1]),
        ),
        _to_segment(cp, tri.ca[index], length2[:, 2]),
    )
    inside = (
        tri.face[index]
        & (_dot(ap, tri.in_ab[index]) >= 0.0)
        & (_dot(bp, tri.in_bc[index]) >= 0.0)
        & (_dot(cp, tri.in_ca[index]) >= 0.0)
    )
    plane = np.abs(_dot(ap, tri.normal[index]))
    return np.where(inside, np.minimum(plane, edge), edge)


def _dot(u: NDArray[np.float64], v: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.einsum("kj,kj->k", u, v)


def _to_segment(
    offset: NDArray[np.float64], along: NDArray[np.float64], length2: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The distance to a segment, from the offset of the point from the start of the segment,
    the vector `along` of the segment and its squared length. A segment of zero length is its
    start point."""
    share = _dot(offset, along) / np.where(length2 > 0.0, length2, 1.0)
    gap = offset - np.clip(share, 0.0, 1.0)[:, None] * along
    return np.sqrt(_dot(gap, gap))


def loft_triangles(loft: Loft) -> NDArray[np.float64]:
    """`(m, 3, 3)`: the faces of `loft` as triangles. Each quad gives two triangles, split along
    the diagonal from its first corner: (0, 1, 2) and (0, 2, 3). The triangles of `tris` follow.
    The corners keep the order of the face, so the normals point out of the part."""
    q = loft.quads
    index = np.concatenate((q[:, [0, 1, 2]], q[:, [0, 2, 3]]), axis=1).reshape(-1, 3)
    return loft.points[np.concatenate((index, loft.tris))]


def position_limit_m(part: LiftingPart, *, shape: Shape | None = None) -> float:
    """The largest distance between the loft of `part` and its source: `POSITION_LIMIT` x the
    mean chord of the part. `shape` is the shape to read (the mesh gives the shape that it
    reads, `Shape.sampled`); None reads `part.shape`."""
    shape = part.shape if shape is None else shape
    return POSITION_LIMIT * shape.mean_chord_m


def _mm(value_m: float) -> str:
    return f"{value_m * _MM:.3g} mm"


def source_position(
    part: LiftingPart, deviation: PartDeviation, *, shape: Shape | None = None
) -> GateResult:
    """The gate `source_position` of `part`, from its deviation in the import report.

    It fails when the larger of `on_surface_max_m` and `coverage_max_m` is above
    `position_limit_m(part)`, or when the report is stale: its `part_id` is not the shape id of
    the part now (`part_shape_id`: the entry of the part in the shape layer). An edit of another
    layer (a joint, the travel of a flap) keeps the report current. The value is the larger
    distance over the mean chord of the part. `shape` is the shape to read (the mesh gives the
    shape that it reads, `Shape.sampled`); None reads `part.shape`.
    """
    # The shape id of a part is in the document module, a higher layer: import it here, in the
    # function, as `Solve.mesh_id` does.
    from hydrosandbox.project.document import part_shape_id

    chord = (part.shape if shape is None else shape).mean_chord_m
    limit = POSITION_LIMIT * chord
    largest = max(deviation.on_surface_max_m, deviation.coverage_max_m)
    now = part_shape_id(part)
    stale = deviation.part_id != now
    message = (
        f"{part.name} is {_mm(largest)} from its source: on surface "
        f"{_mm(deviation.on_surface_max_m)}, coverage {_mm(deviation.coverage_max_m)}, mean "
        f"{_mm(deviation.mean_m)}, p95 {_mm(deviation.p95_m)} over {deviation.points} points "
        f"({deviation.reference}); limit {_mm(limit)} ({POSITION_LIMIT:g} x mean chord "
        f"{chord:.3g} m)"
    )
    if largest > limit:
        message += (
            f"; {part.name} is not where its source is: examine the position, the axes and the "
            "unit of the import"
        )
    if stale:
        message = (
            f"stale report: the deviation of {part.name} was measured on the part with id "
            f"{deviation.part_id}, the part is now {now}; import or measure {part.name} again. "
            f"The stale measure: {message}"
        )
    return GateResult(
        "source_position",
        part.name,
        not stale and largest <= limit,
        largest / chord,
        f"<= {POSITION_LIMIT:g} x mean chord ({_mm(limit)}); part id of the report is current",
        message,
    )
