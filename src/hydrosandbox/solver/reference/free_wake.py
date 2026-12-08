"""The free ring wake of the reference (design 19.31): the functions of a wake node (rules 3 to
5) and the phase `wake_free` of the step (`wake_free`, rules 1, 6 and 8).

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

The weight of a node (rule 3 with the weight, amendment 2, `node_weights`): the limit is the x
of the aftmost trailing-edge node minus `free_wake_m`. The weight is 0 at and behind the
limit, rises linearly to 1 over `L = 2 * nu[0] * dt_s` (two wake rows) ahead of it, and is 1
farther forward. A node with a weight above 0 is free. Sources of the limit: `godo2023` §2.5.2,
`willis2006` §5.2.3. The place of the limit (the aftmost trailing edge), the ramp and its length
have no source.

Rule 9 of amendment 1: no node is free on a step with no forward motion, `nu[0] <= 0`. The
step does not call `wake_free` then. This rule has no source.

The phase `wake_free` (rule 1, "The step"): after the loads of a step, each free node moves by
its weight times `dt_s` times its velocity, with the geometry, the wake and the circulation of
that step (`katz1991` Eq. 13.153 and 13.154). One evaluation for each step, at the node (rule
2). The start corners move as the other nodes. This is true on the first step in forward motion, a
step that shed no row (rule 6). The circulation of a wake ring does not change. A node that
is not finite after the move is the fault `WAKE_FAULT` (rule 8).

The calm-water plane (free-surface design 5.2 and 5.7): with a `Pose`, the velocity at a node
also has the image of the wake rings, the patch triangles and the bound rings
(`reference.image`; a mirrored node keeps the part -1 of its node, so each pair has its core).
A free node that ends the step above the plane (depth below 0) is put on the plane (its depth
set to 0, along the down vector) and counted: `surface.WAKE_ON_PLANE`. This rule is numerical
and has no source (design 5.7; no source gives a rule for a wake node at the plane). Cost if
wrong: the wake near the plane, and the downwash on an aft foil near the surface, move. The
image of a wake near the plane meets the real wake: the present core rule applies to the pair
(no source).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.reference.image import image_velocity
from hydrosandbox.solver.reference.kernels import induced_velocity
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.surface import Pose, depth

if TYPE_CHECKING:
    from hydrosandbox.solver.reference.step import FlowSettings

WAKE_FAULT = "fault, not a number in the wake"
"""The fault text of a step with a wake node that is not finite after the move (design 19.31,
rule 8)."""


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
    strip_line: ArrayLike, rows: ArrayLike, lead: ArrayLike, shift: ArrayLike, free: ArrayLike
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """New `rows` (K, S, 4, 3) and `lead` (S, 2, 3): each corner of a free node (`free` (N,)
    bool, `weights > 0`) plus the `shift` (N, 3) of its node (the node list of `wake_nodes`;
    the caller gives the weighted shift). Each corner of a node that is not free keeps its
    bits, also a -0.0 (rule 3: "A node that is no longer free keeps its place"; `p + 0.0` would
    make it +0.0). Corner 0 of row k is node `(k, line[s, 0])`, corner 1 `(k, line[s, 1])`,
    corner 2 `(k + 1, line[s, 1])`, corner 3 `(k + 1, line[s, 0])`; start corner `lead[s, g]` is
    lead node `line[s, g]`, with `line = strip_line`. So the corners of one node get one
    displacement (rule 5). Makes new arrays. A `shift` or a `free` whose first size is not N is
    refused (`InvalidGeometry`)."""
    line = np.asarray(strip_line, dtype=np.int64)
    wake = np.asarray(rows, dtype=np.float64)
    start = np.asarray(lead, dtype=np.float64)
    move = np.asarray(shift, dtype=np.float64)
    mask = np.asarray(free, dtype=np.bool_)
    count = len(node_lines(line)[0])
    rows_count = len(wake)
    first_lead = (rows_count + 1) * count if rows_count else 0
    nodes = first_lead + count
    for name, array, shape in (("shift", move, (nodes, 3)), ("free", mask, (nodes,))):
        if array.shape != shape:
            raise InvalidGeometry(
                f"moved wake: {name} has the shape {array.shape}, not {shape} (one for each "
                "wake node, design 19.31 rule 5)",
                data={"field": name, "value": list(array.shape)},
            )
    # The node of each corner (K, S, 4): the row of the node times L, plus the node line.
    row = np.arange(rows_count, dtype=np.int64)[:, None, None] + np.array([0, 0, 1, 1])
    side = line[:, [0, 1, 1, 0]]
    node = row * count + side[None]
    start_node = first_lead + line
    new_rows = np.where(mask[node][..., None], wake + move[node], wake)
    new_lead = np.where(mask[start_node][..., None], start + move[start_node], start)
    return new_rows, new_lead


def bound_node_core(corners: ArrayLike, factor: float) -> NDArray[np.float64]:
    """The core radii in m (R, 4) of the bound rings `corners` (R, 4, 3) at a wake node, segment
    k from corner k to corner k + 1 (rule 4, second item). Segments 0 and 2 (spanwise) get
    `0.5 * factor * chord`, with `chord` the mean of `|c3 - c0|` and `|c2 - c1|`; segments 1
    and 3 (chordwise) get `0.5 * factor * width`, with `width` the mean of `|c1 - c0|` and
    `|c2 - c3|`. `factor`: `delta_v` (`hs.Solve.wake_core`). The size rule is `walree1999`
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
    pose: Pose | None = None,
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

    `pose`: None (unbounded water), or the pose of the negative image (free-surface design
    5.2): then the image of the same three sums, `-M v(x~)` at the mirrored places, is added.

    One evaluation for each distinct place (`np.unique`); the values go back by the inverse
    index. So two equal places get equal bits (rule 5).
    """
    unique, inverse = np.unique(
        np.asarray(points, dtype=np.float64).reshape(-1, 3), axis=0, return_inverse=True
    )
    if wake_core > 0.0 and wake.core_m is None:
        raise InvalidGeometry(
            f"node velocity: wake_core={wake_core:g} is above 0 and the wake has no core "
            "radii (core_m); give the wake of the step (design 19.31, rule 4)",
            data={"field": "core_m", "value": None},
        )
    sums = partial(_node_sums, layout=layout, geometry=geometry,
                   circulation=np.asarray(gamma, dtype=np.float64), wake=wake,
                   wake_gamma=wake_gamma, wake_core=wake_core)
    velocity = sums(unique)
    if pose is not None:
        velocity = velocity + image_velocity(pose, unique, sums)
    return velocity[inverse.reshape(-1)]


def _node_sums(
    unique: NDArray[np.float64],
    *,
    layout: Layout,
    geometry: Geometry,
    circulation: NDArray[np.float64],
    wake: StepWake,
    wake_gamma: ArrayLike,
    wake_core: float,
) -> NDArray[np.float64]:
    """The three sums of `node_velocity` of the real sources at the places `unique` (N, 3)."""
    te_ring = layout.te_ring
    # The junction of the wake when it has one patch triangle or more, else None.
    patch = wake.junction if wake.patched else None
    if wake_core > 0.0 and wake.core_m is not None:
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
    return velocity


def node_weights(
    points: ArrayLike, te_nodes: ArrayLike, free_wake_m: float, row_m: float
) -> NDArray[np.float64]:
    """The weight (N,) of each point of `points` (N, 3) (rule 3 with the weight, amendment 2).

    The limit is `x_lim`: the x of the aftmost trailing-edge node of `te_nodes` (S, 2, 3) minus
    `free_wake_m` (0, a length in m, or `math.inf`). The ramp has the length `L = 2 * row_m`,
    two wake rows (`row_m` is `nu[0] * dt_s`). The weight is 0 for `x <= x_lim`, 1 for
    `x >= x_lim + L`, and `(x - x_lim) / L` between them. The comparisons come first, so a node
    at or behind the limit has the weight 0 exactly and a node at or ahead of `x_lim + L` has
    the weight 1 exactly. With `L` 0 the weight is 0 at and behind the limit and 1 ahead of it.
    With `math.inf` each weight is 1. Sources of the limit:
    `godo2023` §2.5.2, `willis2006` §5.2.3. The place of the limit, the ramp and its length
    have no source."""
    x = np.asarray(points, dtype=np.float64)[:, 0]
    aftmost = float(np.asarray(te_nodes, dtype=np.float64)[..., 0].min())
    limit = aftmost - float(free_wake_m)
    length = 2.0 * float(row_m)
    high = limit + length
    weight = np.zeros(len(x), dtype=np.float64)
    ramp = (x > limit) & (x < high)
    if length > 0.0:
        weight[ramp] = (x[ramp] - limit) / length
    weight[x >= high] = 1.0
    weight[x <= limit] = 0.0
    return weight


def wake_free(
    layout: Layout,
    settings: FlowSettings,
    geometry: Geometry,
    gamma: ArrayLike,
    wake: StepWake,
    rows: ArrayLike,
    row_gamma: ArrayLike,
    lead: ArrayLike,
    row_m: float,
    *,
    pose: Pose | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.float64], int]:
    """Phase `wake_free` (module docstring): the moved `rows` (K, S, 4, 3) and `lead` (S, 2, 3)
    of a step, in new arrays, and the count of free nodes put on the plane.

    `geometry`: the geometry of the step, with the aft corners. `gamma` (R,): the circulation
    of the step. `wake`: the `StepWake` of the step, with the rings of `rows`; `row_gamma`
    (K, S): their circulation. `lead`: the start corners of the step (`JunctionWake.lead`).

    `row_m` (above 0): `nu[0] * dt_s` of the step, the length of one wake row.

    The nodes are `wake_nodes`, their weights `node_weights` with `settings.free_wake_m` and
    `row_m` (None: each weight is 0). The velocity is computed at the nodes with a weight above
    0 only (`node_velocity`, with `settings.wake_core` and `pose`). Such a node moves by its
    weight times `settings.dt_s` times the velocity (`moved_wake`); each other node keeps its
    bits. The values are not checked here: `step` checks that they are finite (rule 8).

    `pose`: None (unbounded water; the count is 0), or the pose of the negative image: the
    velocity has the image, and a free node that ends above the plane goes on the plane (its
    shift gets `-d down`, with `d` the depth after the move) and is counted (design 5.7, no
    source). The rule changes the shift of the node, so the corners of one node keep one
    displacement (rule 5); a node that is not free keeps its bits.
    """
    line = layout.strip_line
    points = wake_nodes(line, rows, lead)
    if settings.free_wake_m is None:
        weight = np.zeros(len(points), dtype=np.float64)
    else:
        weight = node_weights(points, geometry.te_nodes, settings.free_wake_m, row_m)
    free = weight > 0.0
    shift = np.zeros_like(points)
    on_plane = 0
    if np.any(free):
        velocity = node_velocity(points[free], layout, geometry, gamma, wake,
                                 np.asarray(row_gamma, dtype=np.float64).reshape(-1),
                                 settings.wake_core, pose)
        moved = (settings.dt_s * weight[free])[:, None] * velocity
        if pose is not None:
            after = depth(pose, points[free] + moved)
            above = after < 0.0
            on_plane = int(np.count_nonzero(above))
            moved[above] -= after[above][:, None] * pose.down
        shift[free] = moved
    rows_moved, lead_moved = moved_wake(line, rows, lead, shift, free)
    return rows_moved, lead_moved, on_plane
