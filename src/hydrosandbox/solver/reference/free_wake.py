"""The functions of a wake node of the free ring wake (design 19.31, rules 3 to 5).

K wake rows, S strips, L node lines, R bound rings, W = K * S wake rings, N nodes.

A wake node (rule 5) is known from the layout: a node line (`Layout.strip_line`; neighbour
strips of one part share it) and a row. Node `(j, l)`, j = 0 to K, exists when K >= 1. For
j < K it is the leading corner of row j on line l (corner 0 on strip side 0, corner 1 on side
1); for j = K it is the aft corner of the last row (corner 3 on side 0, corner 2 on side 1). The
lead node `l` is the start corner `lead` (`FlowState.lead`) on line l; it always exists. The
corners of one node get one displacement (`moved_wake`), and one place gets one velocity
(`node_velocity`): corners with equal bits before the move have equal bits after it. The node
list (`wake_nodes`): node `(j, l)` at `j * L + l`, lead node `l` at `C * L + l`, with
`C = K + 1` when K >= 1, else 0, so N = (C + 1) * L.

The velocity at a node (rule 1, `katz1991` Eq. 13.153): the induced velocity of the wake rings,
of the patch triangles of a junction (design 19.23, rule E) and of the bound rings.

The core at a wake node (rule 4; `katz1991` §14.1, "an artificial vortex core (or cut-off
distance) must be defined"; the solid-body core of `walree1999` §5.2, design 19.15). The cores
act at each wake node: no rule of "the other part", no radius of the point.

- A wake segment and a patch edge have the radius of design 19.15 (`kernels.march_wake_core`,
  `kernels.patch_core`).
- A bound segment has the radius `wake_core / 2` times the size of its ring across the segment
  (`bound_node_core`). The principle is `alvarez2024a` §II.B (a wake point near a surface meets
  a smooth field); the radius is the size rule of `walree1999` §5.2 on a bound ring: no source
  for this use.
- The leading segment of the newest wake row lies on the aft segment of its trailing-edge ring.
  It gets the radius of that bound segment (`node_wake_core`), so the two cancel as they do with
  no core (design 19.15, item 6).
- `wake_core` 0 gives no core at all.

Which nodes are free (rule 3, `free_nodes`): a node is free while its body x is not less than
the x of the aftmost trailing-edge node minus `free_wake_m`. Sources: `godo2023` §2.5.2,
`willis2006` §5.2.3. The place of the limit (the aftmost trailing edge) has no source.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.reference.kernels import induced_velocity
from hydrosandbox.solver.reference.wake import StepWake


def node_lines(strip_line: ArrayLike) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """`(line_strip, line_side)`, each (L,): the first strip side of each node line of
    `strip_line` (S, 2), in the order `s * 2 + g` of `strip_line.reshape(-1)`. The node lines
    are 0 to L - 1 (`Layout.strip_line`)."""
    flat = np.asarray(strip_line, dtype=np.int64).reshape(-1)
    _, first = np.unique(flat, return_index=True)
    line_strip, line_side = np.divmod(first.astype(np.int64), 2)
    return line_strip, line_side


def wake_nodes(strip_line: ArrayLike, rows: ArrayLike, lead: ArrayLike) -> NDArray[np.float64]:
    """The places (N, 3) of the wake nodes of `rows` (K, S, 4, 3) and of the lead nodes of
    `lead` (S, 2, 3), in the order of the node list (module docstring; rule 5)."""
    wake = np.asarray(rows, dtype=np.float64)
    start = np.asarray(lead, dtype=np.float64)
    line_strip, line_side = node_lines(strip_line)
    parts = [start[line_strip, line_side]]
    if len(wake):
        # Nodes (j, l), j < K: corner 0 (side 0) or 1 (side 1) of row j; j = K: corner 3 or 2
        # of the last row.
        front = wake[:, line_strip, line_side].reshape(-1, 3)
        aft = wake[-1, line_strip, 3 - line_side]
        parts = [front, aft, *parts]
    return np.concatenate(parts)


def moved_wake(
    strip_line: ArrayLike, rows: ArrayLike, lead: ArrayLike, shift: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """New `rows` (K, S, 4, 3) and `lead` (S, 2, 3): each corner plus the `shift` (N, 3) of its
    node (the node list of `wake_nodes`). Corner 0 of row k is node `(k, line[s, 0])`, corner 1
    `(k, line[s, 1])`, corner 2 `(k + 1, line[s, 1])`, corner 3 `(k + 1, line[s, 0])`; start
    corner `lead[s, g]` is lead node `line[s, g]`, with `line = strip_line`. So the corners of
    one node get one displacement (rule 5). Makes new arrays."""
    line = np.asarray(strip_line, dtype=np.int64)
    wake = np.asarray(rows, dtype=np.float64)
    start = np.asarray(lead, dtype=np.float64)
    move = np.asarray(shift, dtype=np.float64)
    count = len(node_lines(line)[0])
    rows_count = len(wake)
    first_lead = (rows_count + 1) * count if rows_count else 0
    # The node of each corner (K, S, 4): the row of the node times L, plus the node line.
    row = np.arange(rows_count, dtype=np.int64)[:, None, None] + np.array([0, 0, 1, 1])
    side = line[:, [0, 1, 1, 0]]
    node = row * count + side[None]
    return wake + move[node], start + move[first_lead + line]


def bound_node_core(corners: ArrayLike, factor: float) -> NDArray[np.float64]:
    """The core radii in m (R, 4) of the bound rings `corners` (R, 4, 3) at a wake node, segment
    k from corner k to corner k + 1 (rule 4, second item). Segments 0 and 2 (spanwise) get
    `0.5 * factor * chord`, with `chord` the mean of `|c3 - c0|` and `|c2 - c1|`; segments 1
    and 3 (chordwise) get `0.5 * factor * width`, with `width` the mean of `|c1 - c0|` and
    `|c2 - c3|`. `factor`: `delta_v` (`hs.Lattice.wake_core`). The size rule is `walree1999`
    §5.2; its use on a bound ring has no source."""
    c = np.asarray(corners, dtype=np.float64).reshape(-1, 4, 3)
    chord = 0.5 * (np.linalg.norm(c[:, 3] - c[:, 0], axis=-1)
                   + np.linalg.norm(c[:, 2] - c[:, 1], axis=-1))
    width = 0.5 * (np.linalg.norm(c[:, 1] - c[:, 0], axis=-1)
                   + np.linalg.norm(c[:, 2] - c[:, 3], axis=-1))
    across = np.stack((chord, width, chord, width), axis=1)
    return 0.5 * float(factor) * across


def node_wake_core(
    wake_core_m: ArrayLike, bound_core_m: ArrayLike, te_ring: ArrayLike
) -> NDArray[np.float64]:
    """The core radii in m (W, 4) of the wake rings at a wake node (rule 4, third item): a copy
    of `wake_core_m` (W, 4) in which segment 0 of the first S rings (row 0, the newest) is the
    radius of segment 2 of its trailing-edge ring, `bound_core_m[te_ring, 2]` (`bound_core_m`
    (R, 4) of `bound_node_core`, `te_ring` (S,)). The leading segment of the newest row lies on
    that aft segment: with one radius the two cancel (design 19.15, item 6). With W = 0 it gives
    the empty array."""
    core = np.array(wake_core_m, dtype=np.float64).reshape(-1, 4)
    ring = np.asarray(te_ring, dtype=np.int64)
    if len(core):
        core[: len(ring), 0] = np.asarray(bound_core_m, dtype=np.float64)[ring, 2]
    return core


def node_velocity(
    points: ArrayLike,
    layout: Layout,
    geometry: Geometry,
    gamma: ArrayLike,
    wake: StepWake,
    wake_gamma: ArrayLike,
    wake_core: float,
) -> NDArray[np.float64]:
    """The induced velocity (N, 3) at the wake nodes `points` (N, 3) (rules 1, 4 and 5).

    The sum, in this order, of the velocity of the wake rings (`wake.corners`, `wake_gamma`
    (W,)), of the patch triangles of `wake.junction` (with the circulation of the trailing-edge
    ring of their strip, `gamma[te_ring[patch_strip]]`; none with no junction or no triangle) and
    of the bound rings (`geometry.corners`, `gamma` (R,)): `kernels.induced_velocity`.

    `wake_core` above 0: the wake rings have the radii `node_wake_core`, the patch triangles
    `wake.patch_core_m`, the bound rings `bound_node_core(geometry.corners, wake_core)`. Each
    point has the part -1: no ring has it, so each pair has its core (rule 4, "no rule of the
    other part"). A wake with no `core_m` is then refused (`InvalidGeometry`). `wake_core` 0:
    no core.

    One evaluation for each distinct place (`np.unique`); the values go back by the inverse
    index. So two equal places get equal bits (rule 5).
    """
    unique, inverse = np.unique(
        np.asarray(points, dtype=np.float64).reshape(-1, 3), axis=0, return_inverse=True
    )
    circulation = np.asarray(gamma, dtype=np.float64)
    te_ring = layout.te_ring
    # The junction of the wake when it has one patch triangle or more, else None.
    patch = wake.junction if wake.patched else None
    if wake_core > 0.0:
        if wake.core_m is None:
            raise InvalidGeometry(
                f"node velocity: wake_core={wake_core:g} is above 0 and the wake has no core "
                "radii (core_m); give the wake of the step (design 19.31, rule 4)",
                data={"field": "core_m", "value": None},
            )
        outside = np.full(len(unique), -1, dtype=np.int64)
        bound = bound_node_core(geometry.corners, wake_core)
        velocity = induced_velocity(
            unique, wake.corners, wake_gamma, core_m=node_wake_core(wake.core_m, bound, te_ring),
            point_part=outside, ring_part=wake.part,
        )
        if patch is not None:
            velocity = velocity + induced_velocity(
                unique, patch.patch_corners, circulation[te_ring[patch.patch_strip]],
                core_m=wake.patch_core_m, point_part=outside, ring_part=wake.patch_part,
            )
        velocity = velocity + induced_velocity(
            unique, geometry.corners, circulation, core_m=bound, point_part=outside,
            ring_part=layout.ring_part,
        )
    else:
        velocity = induced_velocity(unique, wake.corners, wake_gamma)
        if patch is not None:
            velocity = velocity + induced_velocity(
                unique, patch.patch_corners, circulation[te_ring[patch.patch_strip]]
            )
        velocity = velocity + induced_velocity(unique, geometry.corners, circulation)
    return velocity[inverse.reshape(-1)]


def free_nodes(points: ArrayLike, te_nodes: ArrayLike, free_wake_m: float) -> NDArray[np.bool_]:
    """The free nodes (N,) of `points` (N, 3) (rule 3): body x not less than the x of the
    aftmost trailing-edge node of `te_nodes` (S, 2, 3) minus `free_wake_m` (0, a length in m,
    or `math.inf`). Sources: `godo2023` §2.5.2, `willis2006` §5.2.3; the place of the limit has
    no source."""
    x = np.asarray(points, dtype=np.float64)[:, 0]
    aftmost = float(np.asarray(te_nodes, dtype=np.float64)[..., 0].min())
    return x >= aftmost - float(free_wake_m)
