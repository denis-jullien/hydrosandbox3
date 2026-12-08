# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `free.py` holds the typed launch functions. The stubs of Warp 1.19 do not type `wp.tid()`
# by its count: each `k, s = wp.tid()` has a line-level ignore.
"""The Warp kernels of the phase `wake_free` (`free`): the twins of the functions of the
reference `free_wake` (design 19.31, rules 3 to 5). fp32.

The wake buffer has K rows of S rings; ring `k * S + s` is row k, strip s; `live[0]` is the
count of live rows (`wake.WakeBuffer`). L node lines. The node array has N = (K + 2) * L
places: node `(j, l)`, j = 0 to K, at `j * L + l`; lead node `l` at `(K + 1) * L + l`. A wake
node exists when `live[0] >= 1` and `j <= live[0]`; a lead node exists always. A node that does
not exist has the point 0 and is not active.

`scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the aft corners of
the layout (1.0) or of rule D (0.0) (`geometry.StepInputs`).
"""

import warp as wp


@wp.kernel
def free_limit(
    te_nodes: wp.array2d(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    free_wake_m: float,
    limit: wp.array(dtype=wp.float32),
):
    """One thread: the limit and the ramp length of the weight (design 19.31, rule 3 with the
    weight of amendment 2, and rule 9 of amendment 1). `limit[0]` is the smallest x of the
    trailing-edge nodes (the aftmost node, +x forward) minus `free_wake_m` (infinity gives minus
    infinity: each node has the weight 1). `limit[1]` is the ramp length `L = 2 * nu[0] *
    dt_s`, two wake rows (`dt_s = scalars[0]`). When `nu[0] > 0.0` is false (no forward motion:
    no source), `limit[0]` is plus infinity and `limit[1]` is 0: no node has a weight above 0.
    The test is the one of the wake kernels."""
    if not nu[0] > 0.0:
        limit[0] = wp.inf
        limit[1] = 0.0
        return
    low = te_nodes[0, 0][0]
    for s in range(te_nodes.shape[0]):
        low = wp.min(low, wp.min(te_nodes[s, 0][0], te_nodes[s, 1][0]))
    # The stubs of Warp 1.19 give a component of `vec3` as a scalar or a vector; it is a float.
    limit[0] = low - free_wake_m  # pyright: ignore[reportOperatorIssue]
    limit[1] = 2.0 * nu[0] * scalars[0]


@wp.kernel
def node_points(
    corners: wp.array2d(dtype=wp.vec3),
    live: wp.array(dtype=wp.int32),
    lead: wp.array2d(dtype=wp.vec3),
    line_strip: wp.array(dtype=wp.int32),
    line_side: wp.array(dtype=wp.int32),
    limit: wp.array(dtype=wp.float32),
    points: wp.array(dtype=wp.vec3),
    weight: wp.array(dtype=wp.float32),
    active: wp.array(dtype=wp.int32),
):
    """One thread for each node n: the twin of `free_wake.wake_nodes` and `node_weights`.

    The node line l has its first strip side `(line_strip[l], line_side[l])`. Node `(j, l)`
    with `j < live[0]` is corner `line_side[l]` of ring `j * S + line_strip[l]`; node
    `(live[0], l)` is corner `3 - line_side[l]` of the last live row. Lead node l is the start
    corner `lead[line_strip[l], line_side[l]]` (`StepPatch.lead`). `points[n]` gets the place
    (0 when the node does not exist).

    `weight[n]` is 0 when the node does not exist. Else, with `x` the x of the node, `x_lim =
    limit[0]` and `L = limit[1]`: 0 when `x <= x_lim`; 1 when `x >= x_lim + L`; else `(x -
    x_lim) / L`, and only for `x > x_lim` and `L > 0`. The comparisons come first, so a node at or
    behind the limit has the weight 0 exactly, and a node with x = nan has the weight 0 (as on
    the reference). With `x_lim` minus infinity each weight is 1 (no `inf - inf`). With `x_lim` plus
    infinity each weight is 0. With `L` 0 the last case does not occur. The quotient is not
    clamped: for `x < x_lim + L` in fp32, `x - x_lim` is not above `L`. The ramp has no
    source. `active[n]` is 1 when `weight[n]` is above 0, else 0."""
    n = wp.tid()
    lines = line_strip.shape[0]
    strips = lead.shape[0]
    rows = corners.shape[0] // strips
    j = n // lines
    l = n % lines
    s = line_strip[l]
    g = line_side[l]
    count = live[0]
    point = wp.vec3(0.0)
    exists = 0
    if j == rows + 1:
        point = lead[s, g]
        exists = 1
    elif count >= 1 and j <= count:
        if j < count:
            point = corners[j * strips + s, g]
        else:
            point = corners[(count - 1) * strips + s, 3 - g]
        exists = 1
    w = 0.0
    if exists == 1:
        x = point[0]
        low = limit[0]
        length = limit[1]
        high = low + length
        if x <= low:
            w = 0.0
        elif x >= high:
            w = 1.0
        elif x > low and length > 0.0:
            # `x` is above `low` and below `high`: the quotient is in [0, 1]. A nan `x` fails
            # the three comparisons and keeps the weight 0, as on the reference.
            w = (x - low) / length
    flag = 0
    if w > 0.0:
        flag = 1
    points[n] = point
    weight[n] = w
    active[n] = flag


@wp.kernel
def bound_radii(
    corners: wp.array2d(dtype=wp.vec3),
    factor: float,
    core: wp.array(dtype=wp.vec4),
):
    """One thread for each bound ring: the twin of `free_wake.bound_node_core`. Segments 0 and 2
    get `0.5 * factor * chord`, with `chord` the mean of `|c3 - c0|` and `|c2 - c1|`; segments 1
    and 3 get `0.5 * factor * width`, with `width` the mean of `|c1 - c0|` and `|c2 - c3|`."""
    r = wp.tid()
    c0 = corners[r, 0]
    c1 = corners[r, 1]
    c2 = corners[r, 2]
    c3 = corners[r, 3]
    chord = 0.5 * (wp.length(c3 - c0) + wp.length(c2 - c1))
    width = 0.5 * (wp.length(c1 - c0) + wp.length(c2 - c3))
    half = 0.5 * factor
    core[r] = wp.vec4(half * chord, half * width, half * chord, half * width)


@wp.kernel
def wake_node_radii(
    wake_core: wp.array(dtype=wp.vec4),
    live: wp.array(dtype=wp.int32),
    te_ring: wp.array(dtype=wp.int32),
    bound_core: wp.array(dtype=wp.vec4),
    factor: float,
    core: wp.array(dtype=wp.vec4),
):
    """One thread for each wake ring (row k, strip s): the twin of `free_wake.node_wake_core`.
    `core` gets `wake_core`; for a ring of row 0 with `live[0] >= 1`, segment 0 gets the radius
    of segment 2 of the trailing-edge ring, `bound_core[te_ring[s]][2]`. With `factor` 0 (no
    core) each radius is 0."""
    i = wp.tid()
    strips = te_ring.shape[0]
    radius = wp.vec4(0.0)
    if factor > 0.0:
        radius = wake_core[i]
        if i < strips and live[0] >= 1:
            radius = wp.vec4(bound_core[te_ring[i]][2], radius[1], radius[2], radius[3])
    core[i] = radius


@wp.kernel
def displace(
    strip_line: wp.array2d(dtype=wp.int32),
    lines: int,
    live: wp.array(dtype=wp.int32),
    active: wp.array(dtype=wp.int32),
    weight: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
    bound_velocity: wp.array(dtype=wp.vec3),
    scalars: wp.array(dtype=wp.float32),
    corners: wp.array2d(dtype=wp.vec3),
):
    """One thread for each wake ring (row k, strip s): the twin of `free_wake.moved_wake` on
    the rows. For a live row (`k < live[0]`), each corner whose node is active gets `corner +
    (weight[node] * dt_s) * (velocity[node] + bound_velocity[node])`; each other corner keeps
    its bits. With the weight 1.0 the product `weight * dt_s` is `dt_s`, so the move has the
    bits of the move without a weight. Corner 0 is node `(k, strip_line[s, 0])`, corner 1 `(k,
    strip_line[s, 1])`, corner 2 `(k + 1, strip_line[s, 1])`, corner 3 `(k + 1,
    strip_line[s, 0])`."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if k >= live[0]:
        return
    strips = strip_line.shape[0]
    ring = k * strips + s
    dt_s = scalars[0]
    side_0 = strip_line[s, 0]
    side_1 = strip_line[s, 1]
    node = k * lines + side_0
    if active[node] != 0:
        step = weight[node] * dt_s
        corners[ring, 0] = corners[ring, 0] + step * (velocity[node] + bound_velocity[node])
    node = k * lines + side_1
    if active[node] != 0:
        step = weight[node] * dt_s
        corners[ring, 1] = corners[ring, 1] + step * (velocity[node] + bound_velocity[node])
    node = (k + 1) * lines + side_1
    if active[node] != 0:
        step = weight[node] * dt_s
        corners[ring, 2] = corners[ring, 2] + step * (velocity[node] + bound_velocity[node])
    node = (k + 1) * lines + side_0
    if active[node] != 0:
        step = weight[node] * dt_s
        corners[ring, 3] = corners[ring, 3] + step * (velocity[node] + bound_velocity[node])


@wp.kernel
def displace_lead(
    strip_line: wp.array2d(dtype=wp.int32),
    first_lead: int,
    active: wp.array(dtype=wp.int32),
    weight: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
    bound_velocity: wp.array(dtype=wp.vec3),
    scalars: wp.array(dtype=wp.float32),
    lead: wp.array2d(dtype=wp.vec3),
    out: wp.array2d(dtype=wp.vec3),
):
    """One thread for each strip s: the twin of `free_wake.moved_wake` on the start corners.
    Start corner `lead[s, g]` is lead node `first_lead + strip_line[s, g]`; `out[s, g]` gets
    `lead[s, g] + (weight[node] * dt_s) * (velocity[node] + bound_velocity[node])` when the
    node is active, else `lead[s, g]`."""
    s = wp.tid()
    dt_s = scalars[0]
    for g in range(2):
        node = first_lead + strip_line[s, g]
        point = lead[s, g]
        if active[node] != 0:
            step = weight[node] * dt_s
            point = point + step * (velocity[node] + bound_velocity[node])
        out[s, g] = point


@wp.kernel
def count_active(
    active: wp.array(dtype=wp.int32),
    group: int,
    start: wp.array(dtype=wp.int32),
):
    """One thread for each group g of `group` nodes (lever K3 of design 2026-12-07-step-time):
    `start[g]` gets the count of the active nodes `g * group` to `(g + 1) * group - 1`."""
    g = wp.tid()
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    first = g * group  # pyright: ignore[reportOperatorIssue]
    last = wp.min(first + group, active.shape[0])  # pyright: ignore[reportOperatorIssue]
    found = int(0)  # noqa: UP018, RUF046  (Warp: a dynamic variable)
    for n in range(first, last):  # pyright: ignore[reportArgumentType]
        found += active[n]
    start[g] = found


@wp.kernel
def list_active(
    active: wp.array(dtype=wp.int32),
    group: int,
    start: wp.array(dtype=wp.int32),
    index: wp.array(dtype=wp.int32),
    count: wp.array(dtype=wp.int32),
):
    """One thread for each group g of `group` nodes, after `count_active`: writes the active
    nodes of group g, in node order, into `index` from the place `start[0] + ... +
    start[g - 1]`. So `index[0]` to `index[count[0] - 1]` are the active nodes in node order.
    The last group writes `count[0]`, the count of all active nodes. Each place of `index` has
    one writer, and no thread adds into a value of another thread (no atomics)."""
    g = wp.tid()
    place = int(0)  # noqa: UP018, RUF046  (Warp: a dynamic variable)
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    for k in range(g):  # pyright: ignore[reportArgumentType]
        place += start[k]
    first = g * group  # pyright: ignore[reportOperatorIssue]
    last = wp.min(first + group, active.shape[0])  # pyright: ignore[reportOperatorIssue]
    for n in range(first, last):  # pyright: ignore[reportArgumentType]
        if active[n] != 0:
            index[place] = n
            place += 1
    if g == start.shape[0] - 1:
        count[0] = place
