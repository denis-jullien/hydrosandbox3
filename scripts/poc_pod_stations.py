"""The pod stations of the POC torpedo, measured from its STL.

Use: `pixi run python scripts/poc_pod_stations.py <stl> [count]`.

The nose is the largest x of the STL. At each station the script cuts the STL with the plane
x = constant and prints `(x from the nose in m, radius in m)`. The radius is the radius of the
circle that has the area of the cut. The first station and the last station are the two ends of
the STL, and their x is exact. The radius at an end is measured with the plane moved a small
distance inside the body (`END_INSET_M`): a plane exactly at an end gives a cut of zero area on
a pointed end, and of unclear area on a flat end. The default count is 24 (a choice of the
builder, not a source value).
The script reads a binary or ASCII STL with numpy only.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

END_INSET_M = 1e-4
DEFAULT_COUNT = 24


def read_triangles(path: Path) -> NDArray[np.float64]:
    """The triangles of a binary or ASCII STL: an array of shape (n, 3, 3), metres."""
    data = path.read_bytes()
    if data[:5] == b"solid" and b"facet" in data[:1000]:
        found = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
        return np.array(found, dtype=float).reshape(-1, 3, 3)
    count = int(np.frombuffer(data[80:84], dtype="<u4")[0])
    record = np.dtype([("normal", "<f4", 3), ("vertex", "<f4", (3, 3)), ("attribute", "<u2")])
    return np.frombuffer(data[84:], dtype=record, count=count)["vertex"].astype(float)


def cut_area(triangles: NDArray[np.float64], x: float) -> float:
    """The area of the cut of a closed STL by the plane at x, in m^2.

    Each triangle that crosses the plane gives one segment. The segment runs so that the body
    is on its left (from the winding of the triangle). The area is the sum of the shoelace
    terms of the segments, which is right for one loop or for more loops.
    """
    side = triangles[:, :, 0] - x
    above = side > 0.0
    crossing = above.any(axis=1) & ~above.all(axis=1)
    tri, s, up = triangles[crossing], side[crossing], above[crossing]
    # The two edges of each triangle that cross the plane, in the order (0, 1), (1, 2), (2, 0).
    edges = ((0, 1), (1, 2), (2, 0))
    with np.errstate(divide="ignore", invalid="ignore"):  # edges with no crossing are not used
        cut = np.stack(
            [s[:, a] / (s[:, a] - s[:, b]) for a, b in edges], axis=1)[:, :, None]
        points = np.stack(
            [tri[:, a] + cut[:, k] * (tri[:, b] - tri[:, a]) for k, (a, b) in enumerate(edges)],
            axis=1)
    on_edge = np.stack([up[:, a] != up[:, b] for a, b in edges], axis=1)
    order = np.argsort(~on_edge, axis=1, kind="stable")[:, :2]
    rows = np.arange(len(tri))
    p, q = points[rows, order[:, 0]], points[rows, order[:, 1]]
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    # The in-plane direction of the segment for a body on its left in the (y, z) plane.
    direction = np.cross(normal, np.array([1.0, 0.0, 0.0]))
    flip = np.einsum("ij,ij->i", q - p, direction) < 0.0
    p, q = np.where(flip[:, None], q, p), np.where(flip[:, None], p, q)
    terms = 0.5 * (p[:, 1] * q[:, 2] - p[:, 2] * q[:, 1])
    # A plain left-to-right sum, as the loop had it, so that the digits stay the same.
    total = 0.0
    for term in terms:
        total += term
    return abs(total)


def stations(triangles: NDArray[np.float64], count: int) -> list[tuple[float, float]]:
    """`count` stations `(x from the nose, radius)`, equal steps in x, the two ends included."""
    x_low, x_high = float(triangles[:, :, 0].min()), float(triangles[:, :, 0].max())
    planes = np.linspace(x_high, x_low, count)
    cuts = np.clip(planes, x_low + END_INSET_M, x_high - END_INSET_M)
    return [
        (float(x_high - x), float(np.sqrt(cut_area(triangles, float(cut)) / np.pi)))
        for x, cut in zip(planes, cuts, strict=True)
    ]


def main(arguments: list[str]) -> None:
    if not 1 <= len(arguments) <= 2:
        raise SystemExit(__doc__)
    triangles = read_triangles(Path(arguments[0]))
    count = int(arguments[1]) if len(arguments) == 2 else DEFAULT_COUNT
    x_low, x_high = triangles[:, :, 0].min(), triangles[:, :, 0].max()
    print(f"x from {x_low:.6f} to {x_high:.6f} m, length {x_high - x_low:.6f} m")
    print("x_from_nose_m, radius_m")
    for x, radius in stations(triangles, count):
        print(f"{x:.6f}, {radius:.6f}")


if __name__ == "__main__":
    main(sys.argv[1:])
