"""The wake geometry at a junction (design 19.23, rule E): `junction_wake`.

A junction is a record of `Mesh.junctions`: the end of part A is on a node line of part B, and
`Layout.junction_line` gives the two node lines. On that line the wakes of A and B must start at
one point: `willis2006` §4.1, "one must ensure that the dipole wakes align with the body
discretization exactly". The common point is the aft corner (of the trailing-edge rings on the
line) that is farthest aft.

The points of the line of a strip side: the front corners of the rings of the strip on that side,
from the leading edge, then the aft corner of its trailing-edge ring. `t` is the unit vector from
the front corner of the trailing-edge ring of B on the line to the trailing-edge node there. All
the tests along the line use the scalar product with `t`, not a test that two points are equal:
the aft corner of the junction end of A is not exactly on the lattice of B (it stays on the line
of its last panel; ruling R10 of the plan).

The part that ends ahead of the common point (A, or B) gets this for each strip with a side on
the line (the end strip of A, or the one or two strips of B):

- its wake starts at the common point on that side (`JunctionWake.lead`);
- a patch: one triangle for each piece of a path. The path goes from the aft corner of the strip
  on the line, by the line points of the other part that are behind it (not the last point), to
  the common point. A triangle is a wake ring with the circulation of the trailing-edge ring of
  the strip; its two last corners are equal. The triangles of one side are a fan from its other
  start corner: the start corner of the other side of the strip as it is then (the aft corner,
  or the common point of another junction line when that side has its patch already; ruling
  R17 of the plan). So the two fans of a strip with a patch on its two sides tile the gap one
  time;
- path weights: the path is on the chordwise bound segments of the other part on the line. The
  loads add `seg_weight * gamma[te_ring[seg_strip]]` to the net circulation of `seg_index`.

This module makes only the geometry. Nothing here changes a load or the matrix.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.solver.layout import Geometry, Layout, read_only

SAME_POINT_M = 1e-9
"""Two aft corners on a junction line are at the same place when they are not farther apart
than this along `t`; then there is no patch (design 19.23, rule E). A line point of the other
part is behind the aft corner of the patched strip when it is farther aft than this. Round-off
only, no source."""


@dataclass(frozen=True, eq=False)
class JunctionWake:
    """The wake geometry of the junctions of one geometry (module docstring). S strips, P patch
    triangles, K weighted segments.

    - `lead` (S, 2, 3): the start corners of the wake of each strip, side 0 and side 1. With no
      patch on a side: the aft corner of the trailing-edge ring, `corners[te_ring][:, [3, 2]]`.
    - `patch_corners` (P, 4, 3): the triangles, in the corner order of a ring (corners 2 and 3
      are equal). `patch_strip` (P,): the strip whose trailing-edge ring gives the circulation.
      `patch_edge` (P,): the edge of the triangle on the path, 1 (strip side 1 on the line) or 3
      (side 0); edge `k` goes from corner `k` to corner `k + 1`.
    - `seg_index` (K,): a chordwise bound segment of the other part on the line. `seg_strip`
      (K,): the patched strip. `seg_weight` (K,): the part of the segment that the path covers,
      with a sign: + for a strip side 1 on the line, and + for a segment that runs aft (along
      `t`).

    The arrays are read-only. A value compares and hashes by identity.
    """

    lead: NDArray[np.float64]
    patch_corners: NDArray[np.float64]
    patch_strip: NDArray[np.int64]
    patch_edge: NDArray[np.int64]
    seg_index: NDArray[np.int64]
    seg_strip: NDArray[np.int64]
    seg_weight: NDArray[np.float64]


def junction_wake(layout: Layout, geometry: Geometry) -> JunctionWake:
    """The wake geometry at the junctions of `layout` (module docstring). `geometry` holds the
    corners of this step: the moved corners, and in the march the aft corners of the step."""
    aft = geometry.corners[layout.te_ring][:, [3, 2]]
    lead = aft.copy()
    patches: list[NDArray[np.float64]] = []
    patch_strip: list[NDArray[np.int64]] = []
    patch_edge: list[NDArray[np.int64]] = []
    seg_index: list[NDArray[np.int64]] = []
    seg_strip: list[NDArray[np.int64]] = []
    seg_weight: list[NDArray[np.float64]] = []

    for line_a, line_b in layout.junction_line:
        sides_a = np.argwhere(layout.strip_line == line_a)
        sides_b = np.argwhere(layout.strip_line == line_b)
        strip_b, side_b = sides_b[0]
        node = geometry.te_nodes[strip_b, side_b]
        # Corner `side` of a ring is its front corner on that side.
        t = node - geometry.corners[layout.te_ring[strip_b], side_b]
        t /= np.linalg.norm(t)
        strip_a, side_a = sides_a[0]
        gap = float((aft[strip_a, side_a] - aft[strip_b, side_b]) @ t)
        if gap < -SAME_POINT_M:
            patched, donor, donor_line = sides_a, (strip_b, side_b), line_b
        elif gap > SAME_POINT_M:
            patched, donor, donor_line = sides_b, (strip_a, side_a), line_a
        else:
            continue

        common = aft[donor]
        rings = np.flatnonzero(layout.ring_strip == donor[0])
        points = geometry.corners[rings, donor[1]]
        segments = np.flatnonzero(layout.seg_line == donor_line)
        start, end = geometry.seg_start[segments], geometry.seg_end[segments]
        runs_aft = (end - start) @ t > 0.0
        front = np.where(runs_aft[:, None], start, end)
        along = np.where(runs_aft[:, None], end, start) - front

        for strip, side in patched:
            own = aft[strip, side]
            # The fan starts at the start corner of the other side as it is now (ruling R17;
            # module docstring). Read it before the start corner of this side changes.
            other_start = lead[strip, 1 - side].copy()
            lead[strip, side] = common
            path = np.vstack((own, points[(points - own) @ t > SAME_POINT_M], common))
            up = np.broadcast_to(other_start, path[:-1].shape)
            order = (up, path[:-1]) if side == 1 else (path[:-1], up)
            patches.append(np.stack((*order, path[1:], path[1:]), axis=1))
            patch_strip.append(np.full(len(path) - 1, strip, dtype=np.int64))
            patch_edge.append(np.full(len(path) - 1, 1 if side == 1 else 3, dtype=np.int64))

            ratio = np.einsum("kx,kx->k", own - front, along) / np.einsum("kx,kx->k", along, along)
            covered = 1.0 - np.clip(ratio, 0.0, 1.0)
            hit = covered > 0.0
            sign = (1.0 if side == 1 else -1.0) * np.where(runs_aft, 1.0, -1.0)
            seg_index.append(segments[hit])
            seg_strip.append(np.full(int(hit.sum()), strip, dtype=np.int64))
            seg_weight.append((covered * sign)[hit])

    def joined_ints(values: list[NDArray[np.int64]]) -> NDArray[np.int64]:
        return read_only(np.concatenate(values or [np.zeros(0)]), np.int64)

    return JunctionWake(
        lead=read_only(lead, np.float64),
        patch_corners=read_only(np.concatenate(patches or [np.zeros((0, 4, 3))]), np.float64),
        patch_strip=joined_ints(patch_strip),
        patch_edge=joined_ints(patch_edge),
        seg_index=joined_ints(seg_index),
        seg_strip=joined_ints(seg_strip),
        seg_weight=read_only(np.concatenate(seg_weight or [np.zeros(0)]), np.float64),
    )
