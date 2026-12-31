# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `surface.py` holds the typed launch functions.
"""The Warp kernels of the negative image of the calm-water plane (`surface`, free-surface
design 5.1, 5.2 and 5.7). fp32.

`surface` (4,) fp32 holds the pose of the step (`geometry.StepInputs.surface`): `z0_m`, then
the down unit vector `down` in body axes. The depth of a body point `x` is `z0_m + down . x`
(positive in the water), its mirror point `x - 2 d(x) down`, and the reflection of a vector
`v - 2 (down . v) down` (`solver.surface`). The velocity of the image of a set of sources at
`x` is `-M v(x~)` (design 5.2, `young2003` eq. 19-21): the sums of the real sources run on the
mirror points, and the kernels here add `-M` times their result.
"""

import warp as wp

from hydrosandbox.solver.device._junction_kernels import patch_total
from hydrosandbox.solver.device._solve_kernels import BLOCK, block_sync, block_thread
from hydrosandbox.solver.device._velocity_kernels import CHUNKS, listed_point, load_vec4, ring


@wp.func
def down_of(surface: wp.array(dtype=wp.float32)) -> wp.vec3:
    """The down unit vector of the pose in body axes."""
    return wp.vec3(surface[1], surface[2], surface[3])


@wp.func
def depth_of(surface: wp.array(dtype=wp.float32), point: wp.vec3) -> float:
    """The depth `z0_m + down . point` of a body point (positive in the water)."""
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    return surface[0] + wp.dot(down_of(surface), point)  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.func
def mirror_of(surface: wp.array(dtype=wp.float32), point: wp.vec3) -> wp.vec3:
    """The mirror point `point - 2 d(point) down` about the plane."""
    return point - (2.0 * depth_of(surface, point)) * down_of(surface)


@wp.func
def reflect_of(surface: wp.array(dtype=wp.float32), vector: wp.vec3) -> wp.vec3:
    """The reflection `M v = v - 2 (down . v) down`."""
    down = down_of(surface)
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    return vector - (2.0 * wp.dot(down, vector)) * down  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.kernel
def mirror_points(
    surface: wp.array(dtype=wp.float32),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    middle: wp.array(dtype=wp.vec3),
    image_collocation: wp.array(dtype=wp.vec3),
    image_normals: wp.array(dtype=wp.vec3),
    image_middle: wp.array(dtype=wp.vec3),
    on_plane: wp.array(dtype=wp.int32),
):
    """One thread for each collocation point (t < R), then for each segment middle (t - R < M):
    the mirror point of the collocation point and the normal of the image `-(M n)` (a matrix
    entry of the image is `-(M n_i) . v_j(x~_i)`, design 5.2), or the mirror point of the
    middle. Thread 0 also sets the count of the wake nodes put on the plane (design 5.7) to 0:
    the free wake phase of the step adds to it later in the graph."""
    t = wp.tid()
    rings = collocation.shape[0]
    if t == 0:
        on_plane[0] = 0
    if t < rings:
        image_collocation[t] = mirror_of(surface, collocation[t])
        image_normals[t] = -reflect_of(surface, normals[t])
    else:
        m = t - rings
        image_middle[m] = mirror_of(surface, middle[m])


@wp.kernel
def mirror_listed(
    surface: wp.array(dtype=wp.float32),
    points: wp.array(dtype=wp.vec3),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    image: wp.array(dtype=wp.vec3),
):
    """One thread for each place of the list `index` (the active free wake nodes, lever K3):
    `image[i]` gets the mirror point of `points[i]`. A point that is not in the list is not
    written."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    image[i] = mirror_of(surface, points[i])


@wp.kernel
def influence_image(
    image_collocation: wp.array(dtype=wp.vec3),
    image_normals: wp.array(dtype=wp.vec3),
    corners: wp.array2d(dtype=wp.vec3),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, ring j), after `influence`: adds to
    `matrix[i, j]` the velocity of the image of ring j with unit circulation along the normal of
    point i, `-(M n_i) . v_j(x~_i)` (`reference.image.image_matrix`, no core)."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    velocity = ring(image_collocation[i], corners[j, 0], corners[j, 1], corners[j, 2],
                    corners[j, 3], wp.vec4(0.0))
    normal = image_normals[i]
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    value = wp.dot(velocity, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    matrix[i, j] = matrix[i, j] + value


@wp.kernel
def image_total(
    partial: wp.array2d(dtype=wp.vec3),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    surface: wp.array(dtype=wp.float32),
    blocks: int,
    velocity: wp.array(dtype=wp.vec3),
):
    """The total of `_velocity_kernels.induced_total` (one block for each group of points; the
    sum in the order of the chunks), after the sum of the real sources wrote `velocity`: thread
    0 writes `velocity[i] - M total` (the image, `reference.image.imaged`) for the mirror point
    i. `index`, `index_count`: as `induced_chunks`."""
    b, lane = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    for t in range(b, partial.shape[0], blocks):
        # All threads of the block have the same t and i (`induced_total`).
        i = listed_point(t, index, index_count)
        if i < 0:
            break
        row = wp.tile_load(partial[i], shape=CHUNKS, storage="shared")
        total = wp.vec3(0.0)
        for c in range(CHUNKS):
            # The stubs of Warp 1.19 have no index of a tile; Warp has it.
            total += row[c]  # pyright: ignore[reportIndexIssue]
        if lane == 0:
            velocity[i] = velocity[i] - reflect_of(surface, total)


@wp.kernel
def patch_velocity_image(
    image_points: wp.array(dtype=wp.vec3),
    point_part: wp.array(dtype=wp.int32),
    gamma: wp.array(dtype=wp.float32),
    te_ring: wp.array(dtype=wp.int32),
    tri_strip: wp.array(dtype=wp.int32),
    tri_part: wp.array(dtype=wp.int32),
    triangle: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    surface: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
):
    """One thread for each point: `_junction_kernels.patch_total` at the mirror point
    `image_points[i]`, added to `velocity[i]` as `-M total` (the image of the patch triangles).
    The point keeps the part of its real point for the core rule."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    total = patch_total(image_points[i], point_part[i], gamma, te_ring, tri_strip, tri_part,
                        triangle, core)
    velocity[i] = velocity[i] - reflect_of(surface, total)


@wp.kernel
def plane_shift(
    points: wp.array(dtype=wp.vec3),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    weight: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
    bound_velocity: wp.array(dtype=wp.vec3),
    scalars: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    shift: wp.array(dtype=wp.vec3),
    on_plane: wp.array(dtype=wp.int32),
):
    """One thread for each active free wake node of the list: `shift[n]`, the move of node n,
    `(weight[n] * dt_s) * (velocity[n] + bound_velocity[n])` (`free_wake.wake_free`), with the
    rule of design 5.7 (no source): a node whose depth after the move is below 0 (above the
    plane) gets `-d down` more, so it ends on the plane, and adds 1 to `on_plane[0]`. The count
    is a sum of integers, so the order of the atomic adds does not change it."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    n = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if n < 0:
        return
    step = weight[n] * scalars[0]
    move = step * (velocity[n] + bound_velocity[n])
    after = depth_of(surface, points[n] + move)
    if after < 0.0:
        move = move - after * down_of(surface)
        wp.atomic_add(on_plane, 0, 1)
    shift[n] = move


@wp.kernel
def shift_rows(
    strip_line: wp.array2d(dtype=wp.int32),
    lines: int,
    live: wp.array(dtype=wp.int32),
    active: wp.array(dtype=wp.int32),
    shift: wp.array(dtype=wp.vec3),
    corners: wp.array2d(dtype=wp.vec3),
):
    """One thread for each wake ring (row k, strip s): `_free_kernels.displace` with the moves
    of `plane_shift`. For a live row each corner whose node is active gets `corner +
    shift[node]`; each other corner keeps its bits. The nodes of the corners are those of
    `displace`."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if k >= live[0]:
        return
    strips = strip_line.shape[0]
    ring_index = k * strips + s
    side_0 = strip_line[s, 0]
    side_1 = strip_line[s, 1]
    node = k * lines + side_0
    if active[node] != 0:
        corners[ring_index, 0] = corners[ring_index, 0] + shift[node]
    node = k * lines + side_1
    if active[node] != 0:
        corners[ring_index, 1] = corners[ring_index, 1] + shift[node]
    node = (k + 1) * lines + side_1
    if active[node] != 0:
        corners[ring_index, 2] = corners[ring_index, 2] + shift[node]
    node = (k + 1) * lines + side_0
    if active[node] != 0:
        corners[ring_index, 3] = corners[ring_index, 3] + shift[node]


@wp.kernel
def shift_lead(
    strip_line: wp.array2d(dtype=wp.int32),
    first_lead: int,
    active: wp.array(dtype=wp.int32),
    shift: wp.array(dtype=wp.vec3),
    lead: wp.array2d(dtype=wp.vec3),
    out: wp.array2d(dtype=wp.vec3),
):
    """One thread for each strip s: `_free_kernels.displace_lead` with the moves of
    `plane_shift`: `out[s, g]` gets `lead[s, g] + shift[node]` when lead node `first_lead +
    strip_line[s, g]` is active, else `lead[s, g]`."""
    s = wp.tid()
    for g in range(2):
        node = first_lead + strip_line[s, g]
        point = lead[s, g]
        if active[node] != 0:
            point = point + shift[node]
        out[s, g] = point


# The cut at the calm-water plane (free-surface design 5.3, `reference.cut`; `surface` module
# docstring). fp64 for the depths, the waterline and the laid-out nodes; fp32 for the outputs.

DRY_MODE = wp.constant(3)
"""`cut_parts` mode: each ring of the part is dry (rule 1 of `reference.cut`, or ruling R10)."""
LAID_MODE = wp.constant(1)
"""`cut_parts` mode: the strut gets the wetted-span layout (rule 2)."""
ZERO_MODE = wp.constant(2)
"""`cut_parts` mode: the zero form (rules 2 and 3): a ring with a corner above the plane is dry."""
FOIL_FLAG = wp.constant(1)
"""Bit of the part flags: a part that is not a strut has a dry ring (`FOIL_CUTS_SURFACE`)."""
STRUT_FLAG = wp.constant(2)
"""Bit of the part flags: a strut in the zero form has a dry ring (`STRUT_CUTS_SURFACE`)."""
SHALLOW_FLAG = wp.constant(4)
"""Bit of the part flags: a part that is not a strut is shallower than 0.25 chord
(`SHALLOW_PART`)."""


@wp.func
def plane_depth(plane: wp.array(dtype=wp.float64), g: int, point: wp.vec3d) -> wp.float64:
    """The depth of the rest point `point` of rigid group g: `c_g + a_g . point`, with `a_g =
    R_g^T down` and `c_g = z0 + down . p_g` (`surface.cut_plane_values`)."""
    a = wp.vec3d(plane[4 * g], plane[4 * g + 1], plane[4 * g + 2])
    return plane[4 * g + 3] + wp.dot(a, point)  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.func
def single(value: wp.vec3d) -> wp.vec3:
    """`value` cast to fp32."""
    return wp.vec3(wp.float32(value[0]), wp.float32(value[1]), wp.float32(value[2]))  # pyright: ignore[reportIndexIssue]


@wp.func
def ring_dry(plane: wp.array(dtype=wp.float64), g: int, corners: wp.array2d(dtype=wp.vec3d),
             r: int, mode: int) -> int:
    """1 for a dry ring r of a part in `mode` (rules 1 to 3 of `reference.cut`), else 0."""
    dry = 0
    if mode == DRY_MODE:
        dry = 1
    elif mode == ZERO_MODE:
        for k in range(4):
            if plane_depth(plane, g, corners[r, k]) < wp.float64(0.0):
                dry = 1
    return dry


@wp.func
def search_line(eta: wp.array(dtype=wp.float64), line: int, n: int, value: wp.float64) -> int:
    """`clip(searchsorted(eta, value, "right") - 1, 0, n - 1)` on the n + 1 node-line parameters
    of a strut from `eta[line]` (they grow with the line)."""
    k = wp.int32(0)
    for m in range(1, n + 1):
        if eta[line + m] <= value:
            k = m
    return wp.min(k, n - 1)  # pyright: ignore[reportCallIssue, reportArgumentType]


# The bits of `tests` in `cut_parts`: what the points of a part say.
SOME_WET = wp.constant(1)
"""A ring corner is in the water."""
SOME_ABOVE = wp.constant(2)
"""A ring corner is above the plane."""
NODE_ABOVE = wp.constant(4)
"""A panel node of a strut is above the plane."""
FIRST_LINE_OUT = wp.constant(8)
"""A node of the first node line of a strut is not in the water."""
LAST_LINE_OUT = wp.constant(16)
"""A node of the last node line of a strut is not in the water."""
SHALLOW_POINT = wp.constant(32)
"""A collocation point of a part that is not a strut is shallower than 0.25 chord."""


@wp.func
def laid_root(strut: int, tests: int, n: int) -> int:
    """The root node line (0 or n) of a strut that gets the wetted-span layout: a node above the
    plane and one end line in the water (rule 2 of `reference.cut`). Else -1."""
    root = wp.int32(-1)
    if strut != 0 and (tests & SOME_WET) != 0 and (tests & NODE_ABOVE) != 0:
        first_out = (tests & FIRST_LINE_OUT) != 0
        last_out = (tests & LAST_LINE_OUT) != 0
        if first_out and not last_out:
            root = n
        if last_out and not first_out:
            root = 0
    return root


@wp.kernel(launch_bounds=BLOCK)
def cut_parts(
    plane: wp.array(dtype=wp.float64),
    ring_part: wp.array(dtype=wp.int32),
    node_part: wp.array(dtype=wp.int32),
    part_strut: wp.array(dtype=wp.int32),
    part_group: wp.array(dtype=wp.int32),
    part_ring: wp.array(dtype=wp.int32),
    part_span: wp.array(dtype=wp.int32),
    part_chord: wp.array(dtype=wp.int32),
    part_node: wp.array(dtype=wp.int32),
    part_line: wp.array(dtype=wp.int32),
    part_floor: wp.array(dtype=wp.float64),
    part_shallow: wp.array(dtype=wp.float64),
    corners: wp.array2d(dtype=wp.vec3d),
    collocation: wp.array(dtype=wp.vec3d),
    nodes: wp.array(dtype=wp.vec3d),
    eta: wp.array(dtype=wp.float64),
    offset: int,
    tests: wp.array(dtype=wp.int32),
    longest: wp.array(dtype=wp.float64),
    mode: wp.array(dtype=wp.int32),
    root_line: wp.array(dtype=wp.int32),
    new_eta: wp.array(dtype=wp.float64),
    new_nodes: wp.array(dtype=wp.vec3d),
    out: wp.array(dtype=wp.float32),
):
    """The cut of each part (rules 1 to 3, 8 and 9 of `reference.cut`), in fp64 on the rest points
    of its rigid group. Launch it with `dim = block_dim = BLOCK`: all threads are in one block, and
    a barrier is between two stages (as `_solve_kernels.solve_block`). The stages: (1) each ring
    and each panel node of a strut puts its bits in `tests` of its part; (2) each panel node of a
    laid-out strut gets its new place, and `longest` the largest wet span of the part; (3) each
    part gets its mode. A bit-or and a maximum do not depend on the order of the threads.

    `mode[p]`: 0 (not cut), `LAID_MODE`, `ZERO_MODE` or `DRY_MODE`; `root_line[p]`: the root node
    line of a laid-out strut. For a strut that the plane crosses with one end line in the water,
    each panel node gets its new parameter `eta'` and its new rest point (`reference.cut._span` and
    `_relaid`), also when the wet span is below the floor of ruling R10 (then the part is dry and no
    kernel reads them). `out[offset + p]` gets the flags of the health lines (`FOIL_FLAG`,
    `STRUT_FLAG`, `SHALLOW_FLAG`)."""
    tid = block_thread()
    zero = wp.float64(0.0)
    parts = part_strut.shape[0]
    for p in range(tid, parts, BLOCK):
        tests[p] = 0
        longest[p] = zero
    block_sync()

    # Stage 1.
    for r in range(tid, ring_part.shape[0], BLOCK):
        p = ring_part[r]
        g = part_group[p]
        found = wp.int32(0)
        for k in range(4):
            d = plane_depth(plane, g, corners[r, k])
            if d > zero:
                found = found | SOME_WET
            if d < zero:
                found = found | SOME_ABOVE
        if part_strut[p] == 0:
            if plane_depth(plane, g, collocation[r]) < part_shallow[p]:
                found = found | SHALLOW_POINT
        else:
            # An end line is in the water only when its ring nodes are too (the root line as it
            # is: at a junction the snapped nodes; rule 2 of `reference.cut`).
            nc = part_chord[p]
            i = (r - part_ring[p]) // nc
            aft = (r - part_ring[p]) % nc == nc - 1
            if i == 0 and (plane_depth(plane, g, corners[r, 0]) <= zero
                           or (aft and plane_depth(plane, g, corners[r, 3]) <= zero)):
                found = found | FIRST_LINE_OUT
            if i == part_span[p] - 1 and (
                    plane_depth(plane, g, corners[r, 1]) <= zero
                    or (aft and plane_depth(plane, g, corners[r, 2]) <= zero)):
                found = found | LAST_LINE_OUT
        if found != 0:
            wp.atomic_or(tests, p, found)
    for q in range(tid, node_part.shape[0], BLOCK):
        p = node_part[q]
        if p >= 0:
            i = (q - part_node[p]) // (part_chord[p] + 1)
            d = plane_depth(plane, part_group[p], nodes[q])
            found = wp.int32(0)
            if d < zero:
                found = found | NODE_ABOVE
            if i == 0 and d <= zero:
                found = found | FIRST_LINE_OUT
            if i == part_span[p] and d <= zero:
                found = found | LAST_LINE_OUT
            if found != 0:
                wp.atomic_or(tests, p, found)
    block_sync()

    # Stage 2.
    for q in range(tid, node_part.shape[0], BLOCK):
        p = node_part[q]
        root = wp.int32(-1)
        if p >= 0:
            root = laid_root(part_strut[p], tests[p], part_span[p])
        if root >= 0:
            g = part_group[p]
            n = part_span[p]
            nc = part_chord[p]
            base = part_node[p]
            line = part_line[p]
            i = (q - base) // (nc + 1)
            j = (q - base) % (nc + 1)
            eta_root = eta[line + root]
            eta_top = eta[line + n - root]
            # The first node line from the root with a node above the plane.
            after = wp.int32(0)
            for k in range(1, n + 1):
                m = k
                if root != 0:
                    m = n - k
                if after == 0 and plane_depth(plane, g, nodes[base + m * (nc + 1) + j]) < zero:
                    after = k
            crossed = after > 0
            if after == 0:
                after = 1
            i_0 = after - 1
            i_1 = after
            if root != 0:
                i_0 = n - i_0
                i_1 = n - i_1
            ratio = wp.float64(1.0)
            fraction = zero
            if crossed:
                d_0 = plane_depth(plane, g, nodes[base + i_0 * (nc + 1) + j])
                d_1 = plane_depth(plane, g, nodes[base + i_1 * (nc + 1) + j])
                fraction = d_0 / (d_0 - d_1)
                e_0 = eta[line + i_0]
                e_1 = eta[line + i_1]
                waterline = e_0 + fraction * (e_1 - e_0)
                ratio = (waterline - eta_root) / (eta_top - eta_root)
            if i == 0:
                # The wet span: the sides from the root to the waterline (rule 9).
                wet = zero
                limit = n
                if crossed:
                    limit = after - 1
                for k in range(limit):
                    i_a = k
                    i_b = k + 1
                    if root != 0:
                        i_a = n - k
                        i_b = n - k - 1
                    wet = wet + wp.length(nodes[base + i_b * (nc + 1) + j]
                                          - nodes[base + i_a * (nc + 1) + j])
                if crossed:
                    wet = wet + fraction * wp.length(nodes[base + i_1 * (nc + 1) + j]
                                                     - nodes[base + i_0 * (nc + 1) + j])
                wp.atomic_max(longest, p, wet)
            value = eta_root + (eta[line + i] - eta_root) * ratio
            new_eta[q] = value
            point = nodes[q]
            if i != root:
                m = search_line(eta, line, n, value)
                f = (value - eta[line + m]) / (eta[line + m + 1] - eta[line + m])
                point = ((wp.float64(1.0) - f) * nodes[base + m * (nc + 1) + j]
                         + f * nodes[base + (m + 1) * (nc + 1) + j])
            new_nodes[q] = point
    block_sync()

    # Stage 3.
    for p in range(tid, parts, BLOCK):
        strut = part_strut[p]
        found = tests[p]
        n = part_span[p]
        root = laid_root(strut, found, n)
        flags = wp.int32(0)
        kind = wp.int32(0)
        if (found & SOME_WET) == 0:
            kind = DRY_MODE
            if strut == 0:
                flags = FOIL_FLAG
        elif root >= 0:
            # The floor of R10 on the wet span and on the depth of each root ring node (the
            # snapped nodes at a junction; rule 9 of `reference.cut`).
            kind = LAID_MODE
            nc = part_chord[p]
            thin = longest[p] < part_floor[p]
            for j in range(nc + 1):
                node = ring_node64(corners, part_ring[p], n, nc, root, j)
                if plane_depth(plane, part_group[p], node) < part_floor[p]:
                    thin = True
            if thin:
                kind = DRY_MODE
        elif (found & SOME_ABOVE) != 0:
            if strut == 0:
                kind = ZERO_MODE
                flags = FOIL_FLAG
            elif (found & NODE_ABOVE) != 0:
                kind = ZERO_MODE
                flags = STRUT_FLAG
        if (found & SHALLOW_POINT) != 0:
            flags = flags | SHALLOW_FLAG
        mode[p] = kind
        root_line[p] = wp.max(root, 0)
        out[offset + p] = wp.float32(flags)


@wp.func
def node_of(new_nodes: wp.array(dtype=wp.vec3d), base: int, nc: int, i: int, j: int
            ) -> wp.vec3d:
    """The laid-out panel node (i, j) of a strut (rest point, fp64)."""
    return new_nodes[base + i * (nc + 1) + j]


@wp.func
def grid_corner(corners: wp.array2d(dtype=wp.vec3), first: int, n: int, nc: int, i: int,
                j: int) -> wp.vec3:
    """The ring node (i, j) of the rest ring grid of a part from its ring corners
    (`reference.cut._ring_grid`)."""
    value = wp.vec3(0.0)
    if i < n:
        if j < nc:
            value = corners[first + i * nc + j, 0]
        else:
            value = corners[first + i * nc + nc - 1, 3]
    else:
        if j < nc:
            value = corners[first + (n - 1) * nc + j, 1]
        else:
            value = corners[first + (n - 1) * nc + nc - 1, 2]
    return value


@wp.func
def ring_node64(corners: wp.array2d(dtype=wp.vec3d), first: int, n: int, nc: int, i: int,
                j: int) -> wp.vec3d:
    """The rest ring node (i, j) of a part from its fp64 ring corners (`grid_corner` in fp64)."""
    value = wp.vec3d()
    if i < n:
        if j < nc:
            value = corners[first + i * nc + j, 0]
        else:
            value = corners[first + i * nc + nc - 1, 3]
    else:
        if j < nc:
            value = corners[first + (n - 1) * nc + j, 1]
        else:
            value = corners[first + (n - 1) * nc + nc - 1, 2]
    return value


@wp.func
def snap_term(nodes: wp.array(dtype=wp.vec3d), eta: wp.array(dtype=wp.float64),
              corners64: wp.array2d(dtype=wp.vec3d), new_eta: wp.array(dtype=wp.float64),
              first: int, base: int, line: int, n: int, nc: int, root: int, i: int, j: int,
              point: int) -> wp.vec3d:
    """The part of the snap offset of station j that the ring node (i, j) of a laid-out strut
    gets (`point` 0), or the corner (i, j) of the collocation rule (`point` 1)
    (`reference.cut._snap_weights`, rule 2 of `reference.cut`): the snapped rest root ring node
    less the quarter-chord shift of the rest root panel node, in fp64, times
    `w(eta') - s w(eta'_top)` (`w(eta'_top)` on the root line for `point` 1)."""
    w_ = nc + 1
    here = nodes[base + root * w_ + j]
    shift = wp.vec3d()
    if j < nc:
        shift = here + wp.float64(0.25) * (nodes[base + root * w_ + j + 1] - here)  # pyright: ignore[reportOperatorIssue]
    else:
        shift = here + wp.float64(0.25) * (here - nodes[base + root * w_ + j - 1])  # pyright: ignore[reportOperatorIssue]
    snapped = ring_node64(corners64, first, n, nc, root, j)
    after = root + 1
    if root == n:
        after = root - 1
    top = n - root
    eta_root = eta[line + root]
    eta_after = eta[line + after]
    one = wp.float64(1.0)
    zero = wp.float64(0.0)
    w_top = wp.clamp((new_eta[base + top * w_ + j] - eta_after) / (eta_root - eta_after), zero,
                     one)
    weight = w_top
    if i != root or point == 0:
        w_here = wp.clamp((new_eta[base + i * w_ + j] - eta_after) / (eta_root - eta_after),
                          zero, one)
        s_here = (eta[line + i] - eta_root) / (eta[line + top] - eta_root)
        weight = w_here - s_here * w_top
    return weight * (snapped - shift)  # pyright: ignore[reportOperatorIssue]


@wp.func
def laid_ring_node(new_nodes: wp.array(dtype=wp.vec3d), new_eta: wp.array(dtype=wp.float64),
                   nodes: wp.array(dtype=wp.vec3d), eta: wp.array(dtype=wp.float64),
                   corners64: wp.array2d(dtype=wp.vec3d), rest: wp.array2d(dtype=wp.vec3),
                   first: int, base: int, line: int, n: int, nc: int, root: int, i: int,
                   j: int) -> wp.vec3:
    """The ring node (i, j) of a laid-out strut (`reference.cut._relaid`): the new node moved
    aft by a quarter of its panel chord (`lattice.rings_and_collocation`), plus its part of the
    snap offset (`snap_term`). The root node line keeps the rest ring nodes (the junction and
    its patch do not move)."""
    value = wp.vec3(0.0)
    if i == root:
        value = grid_corner(rest, first, n, nc, i, j)
    else:
        here = node_of(new_nodes, base, nc, i, j)
        quarter = wp.float64(0.25)
        shift = wp.vec3d()
        if j < nc:
            shift = here + quarter * (node_of(new_nodes, base, nc, i, j + 1) - here)  # pyright: ignore[reportOperatorIssue]
        else:
            shift = here + quarter * (here - node_of(new_nodes, base, nc, i, j - 1))  # pyright: ignore[reportOperatorIssue]
        value = single(shift + snap_term(nodes, eta, corners64, new_eta, first, base, line, n,  # pyright: ignore[reportOperatorIssue]
                                         nc, root, i, j, 0))
    return value


@wp.func
def panel_area(new_nodes: wp.array(dtype=wp.vec3d), base: int, nc: int, i: int, j: int
               ) -> wp.float64:
    """The area of the laid-out panel (i, j): half the size of the cross product of its two
    diagonals (`reference.cut._relaid`)."""
    one = node_of(new_nodes, base, nc, i + 1, j + 1) - node_of(new_nodes, base, nc, i, j)  # pyright: ignore[reportOperatorIssue]
    two = node_of(new_nodes, base, nc, i + 1, j) - node_of(new_nodes, base, nc, i, j + 1)  # pyright: ignore[reportOperatorIssue]
    return wp.float64(0.5) * wp.length(wp.cross(one, two))


@wp.func
def laid_normal(new_eta: wp.array(dtype=wp.float64), eta: wp.array(dtype=wp.float64),
                normals: wp.array(dtype=wp.vec3d), first: int, base: int, line: int, n: int,
                nc: int, i: int, j: int) -> wp.vec3:
    """The normal of the laid-out ring (i, j) (rule 2 of `reference.cut`): the rest normals of
    its chordwise row, linear in `eta` between the middles of two strips (`np.interp`: the end
    value beyond the middle of an end strip), at the `eta'` of its collocation point, made
    unit."""
    w = nc + 1
    q_0 = (wp.float64(0.25) * new_eta[base + i * w + j]
           + wp.float64(0.75) * new_eta[base + i * w + j + 1])
    q_1 = (wp.float64(0.25) * new_eta[base + (i + 1) * w + j]
           + wp.float64(0.75) * new_eta[base + (i + 1) * w + j + 1])
    at = wp.float64(0.5) * (q_0 + q_1)
    value = normals[first + j]
    last = wp.float64(0.5) * (eta[line + n - 1] + eta[line + n])
    if at >= last:
        value = normals[first + (n - 1) * nc + j]
    elif at > wp.float64(0.5) * (eta[line] + eta[line + 1]):
        for k in range(n - 1):
            low = wp.float64(0.5) * (eta[line + k] + eta[line + k + 1])
            high = wp.float64(0.5) * (eta[line + k + 1] + eta[line + k + 2])
            if at >= low and at < high:
                below = normals[first + k * nc + j]
                above = normals[first + (k + 1) * nc + j]
                value = below + ((at - low) / (high - low)) * (above - below)
    return single(wp.normalize(value))


@wp.kernel
def cut_rows(
    plane: wp.array(dtype=wp.float64),
    ring_part: wp.array(dtype=wp.int32),
    seg_part: wp.array(dtype=wp.int32),
    strip_part: wp.array(dtype=wp.int32),
    part_group: wp.array(dtype=wp.int32),
    part_ring: wp.array(dtype=wp.int32),
    part_span: wp.array(dtype=wp.int32),
    part_chord: wp.array(dtype=wp.int32),
    part_node: wp.array(dtype=wp.int32),
    part_line: wp.array(dtype=wp.int32),
    part_side: wp.array(dtype=wp.int32),
    part_strip: wp.array(dtype=wp.int32),
    seg_chordwise: wp.array(dtype=wp.int32),
    corners64: wp.array2d(dtype=wp.vec3d),
    normals64: wp.array(dtype=wp.vec3d),
    area64: wp.array(dtype=wp.float64),
    nodes: wp.array(dtype=wp.vec3d),
    eta: wp.array(dtype=wp.float64),
    rest_corners: wp.array2d(dtype=wp.vec3),
    rest_collocation: wp.array(dtype=wp.vec3),
    rest_normals: wp.array(dtype=wp.vec3),
    rest_area: wp.array(dtype=wp.float32),
    rest_start: wp.array(dtype=wp.vec3),
    rest_end: wp.array(dtype=wp.vec3),
    rest_te: wp.array2d(dtype=wp.vec3),
    rest_point: wp.array(dtype=wp.vec3),
    rest_width: wp.array(dtype=wp.float32),
    mode: wp.array(dtype=wp.int32),
    root_line: wp.array(dtype=wp.int32),
    new_eta: wp.array(dtype=wp.float64),
    new_nodes: wp.array(dtype=wp.vec3d),
    offset: int,
    corners: wp.array2d(dtype=wp.vec3),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    area: wp.array(dtype=wp.float32),
    dry: wp.array(dtype=wp.int32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    te_nodes: wp.array2d(dtype=wp.vec3),
    strip_point: wp.array(dtype=wp.vec3),
    strip_width: wp.array(dtype=wp.float32),
    strip_wet: wp.array(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
):
    """One thread for each ring (t < R), then for each bound segment (t - R < M), then for each
    strip, after `cut_parts`: the rest arrays of the step (`surface.CutArrays`) that the
    geometry kernels move with the joints (`reference.cut.wet_geometry` at the rest pose of each
    group). A row of a laid-out strut is made from its new nodes (`reference.cut._relaid`); each
    other row keeps the bits of the layout. A ring gets its dry flag and its wet area (0 when
    dry); a strip its fraction (rule 5) into `strip_wet` and into `out[offset + s]`, and its
    width times the fraction (the section drag, `reference.drag.section_drag`)."""
    t = wp.tid()
    rings = ring_part.shape[0]
    segments = seg_part.shape[0]
    if t < rings:
        r = t
        p = ring_part[r]
        kind = mode[p]
        if kind == LAID_MODE:
            first = part_ring[p]
            n = part_span[p]
            nc = part_chord[p]
            base = part_node[p]
            root = root_line[p]
            line = part_line[p]
            i = (r - first) // nc
            j = (r - first) - i * nc
            corners[r, 0] = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                           rest_corners, first, base, line, n, nc, root, i, j)
            corners[r, 1] = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                           rest_corners, first, base, line, n, nc, root, i + 1, j)
            corners[r, 2] = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                           rest_corners, first, base, line, n, nc, root, i + 1,
                                           j + 1)
            corners[r, 3] = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                           rest_corners, first, base, line, n, nc, root, i, j + 1)
            three = wp.float64(0.75)
            a = node_of(new_nodes, base, nc, i, j)
            b = node_of(new_nodes, base, nc, i + 1, j)
            front = a + three * (node_of(new_nodes, base, nc, i, j + 1) - a)  # pyright: ignore[reportOperatorIssue]
            back = b + three * (node_of(new_nodes, base, nc, i + 1, j + 1) - b)  # pyright: ignore[reportOperatorIssue]
            # Each collocation point moves by the mean of the snap terms of the four corners
            # of its ring (rule 2 of `reference.cut`).
            moved = wp.vec3d()
            for corner in range(4):
                c_i = i
                c_j = j
                if corner == 1 or corner == 2:
                    c_i = i + 1
                if corner == 2 or corner == 3:
                    c_j = j + 1
                moved = moved + snap_term(nodes, eta, corners64, new_eta, first, base, line, n,  # pyright: ignore[reportOperatorIssue]
                                          nc, root, c_i, c_j, 1)
            middle = wp.float64(0.5) * (front + back)  # pyright: ignore[reportOperatorIssue]
            collocation[r] = single(middle + wp.float64(0.25) * moved)  # pyright: ignore[reportOperatorIssue]
            normals[r] = laid_normal(new_eta, eta, normals64, first, base, line, n, nc, i, j)
            area[r] = wp.float32(panel_area(new_nodes, base, nc, i, j))  # pyright: ignore[reportArgumentType]
            dry[r] = 0
        else:
            for k in range(4):
                corners[r, k] = rest_corners[r, k]
            collocation[r] = rest_collocation[r]
            normals[r] = rest_normals[r]
            wet_ring = ring_dry(plane, part_group[p], corners64, r, kind)  # pyright: ignore[reportArgumentType]
            dry[r] = wet_ring
            value = rest_area[r]
            if wet_ring != 0:
                value = wp.float32(0.0)
            area[r] = value
    elif t < rings + segments:
        m = t - rings
        p = seg_part[m]
        start = rest_start[m]
        end = rest_end[m]
        if mode[p] == LAID_MODE:
            first = part_ring[p]
            n = part_span[p]
            nc = part_chord[p]
            base = part_node[p]
            root = root_line[p]
            line = part_line[p]
            if seg_chordwise[m] == 0:
                # The leading segment of ring m: its corners 0 and 1.
                i = (m - first) // nc
                j = (m - first) - i * nc
                start = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                       rest_corners, first, base, line, n, nc, root, i, j)
                end = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                     rest_corners, first, base, line, n, nc, root, i + 1, j)
            else:
                # `layout.side_segments`: node line by node line; the last one ends at the
                # trailing-edge node; on the line n it runs front to aft.
                side = m - part_side[p]
                i = side // nc
                j = side - i * nc
                fore = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                      rest_corners, first, base, line, n, nc, root, i, j)
                aft = wp.vec3(0.0)
                if j < nc - 1:
                    aft = laid_ring_node(new_nodes, new_eta, nodes, eta, corners64,
                                         rest_corners, first, base, line, n, nc, root, i, j + 1)
                else:
                    aft = single(node_of(new_nodes, base, nc, i, nc))
                if i < n:
                    start = aft
                    end = fore
                else:
                    start = fore
                    end = aft
        seg_start[m] = start
        seg_end[m] = end
    else:
        s = t - rings - segments
        p = strip_part[s]
        kind = mode[p]
        wet = wp.float64(0.0)
        total = wp.float64(0.0)
        nc = part_chord[p]
        first = part_ring[p]
        i = s - part_strip[p]
        if kind == LAID_MODE:
            base = part_node[p]
            for j in range(nc):
                wet = wet + panel_area(new_nodes, base, nc, i, j)
                total = total + area64[first + i * nc + j]
            te_0 = node_of(new_nodes, base, nc, i, nc)
            te_1 = node_of(new_nodes, base, nc, i + 1, nc)
            te_nodes[s, 0] = single(te_0)
            te_nodes[s, 1] = single(te_1)
            half = wp.float64(0.5)
            lead = half * (node_of(new_nodes, base, nc, i, 0)  # pyright: ignore[reportOperatorIssue]
                           + node_of(new_nodes, base, nc, i + 1, 0))
            trail = half * (te_0 + te_1)  # pyright: ignore[reportOperatorIssue]
            strip_point[s] = single(lead + wp.float64(0.25) * (trail - lead))
        else:
            g = part_group[p]
            for j in range(nc):
                ring = first + i * nc + j
                total = total + area64[ring]
                if ring_dry(plane, g, corners64, ring, kind) == 0:
                    wet = wet + area64[ring]
            te_nodes[s, 0] = rest_te[s, 0]
            te_nodes[s, 1] = rest_te[s, 1]
            strip_point[s] = rest_point[s]
        fraction = wp.float32(wet / total)
        strip_wet[s] = fraction
        strip_width[s] = rest_width[s] * fraction
        out[offset + s] = fraction


@wp.kernel
def dry_matrix(
    dry: wp.array(dtype=wp.int32),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each matrix entry, after the last add: an identity row and a zero column
    for each dry ring (`reference.cut.dry_rows`)."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if dry[i] != 0 or dry[j] != 0:
        value = wp.float32(0.0)
        if i == j:
            value = wp.float32(1.0)
        matrix[i, j] = value


@wp.kernel
def dry_values(
    dry: wp.array(dtype=wp.int32),
    values: wp.array(dtype=wp.float32),
):
    """One thread for each ring: `values[r]` (a right side, or the circulation after a solve)
    gets 0 for a dry ring (design 5.3: the circulation of a dry ring is 0)."""
    r = wp.tid()
    if dry[r] != 0:
        values[r] = wp.float32(0.0)


# The wave part of the free surface (free-surface design 5.5, `reference.waves`; stage 5 plan
# task 11). fp32. The table is two arrays with the node index `(ia * nz + iz) * nb + ib` (b
# last; the file has z' last): `quad` (vec4) holds the first four functions of each node,
# `last` (fp32) the fifth (`surface.device_table`). A node is one 16 B load and one 4 B load
# (`load_vec4`); the 4 x 4 x 4 nodes of a read are 16 runs of 4 nodes along b. In the S1 case this
# form made `wave_pairs` 227 -> 138 us against one flat array with z' last and five 4 B loads a
# node (kernel joining task 3); the values and the order of the sums are the same. `frame` (10,)
# holds the rows `x_M`, `y_M`, `z_M` of the `morch1992` frame in body axes, then k0
# (`waves.wave_frame`, made on the host in fp64).

vec5 = wp.types.vector(length=5, dtype=wp.float32)
"""The five functions of the table at one point, in the order of `wave_table.FUNCTIONS`."""

DEPTH_FLOOR = wp.constant(1.0e-3)
"""`wave_table.DEPTH_FLOOR_M` (`morch1992` §2.5); `surface.wave_arrays` checks that they are
the same."""
FOUR_PI = wp.constant(12.566370614359172)

# The places of the values of `grid` (fp32) and `nodes` (int32) (`surface.wave_arrays`).
A_MAX = wp.constant(0)
B_MAX = wp.constant(1)
Z_MIN = wp.constant(2)
Z_MAX = wp.constant(3)
SCALE = wp.constant(4)
A_OFF = wp.constant(5)
A_STEP = wp.constant(6)
B_STEP = wp.constant(7)
Z_STEP = wp.constant(8)
END_TOL = wp.constant(9)

# The places of the counts (int32) of the wave part: each phase sets its own to 0 at its start,
# so a phase that runs again (the loads of a captive case) does not count two times.
SOURCE_FLOOR = wp.constant(0)
RING_FLOOR = wp.constant(1)
RING_CLAMPED = wp.constant(2)
MIDDLE_FLOOR = wp.constant(3)
MIDDLE_CLAMPED = wp.constant(4)


@wp.func
def wave_active(plus: int, minus: int, dry: wp.array(dtype=wp.int32)) -> int:
    """1 when the ring `plus` is wet or the ring `minus` (-1: none) is wet, else 0: the test of a
    source and of a segment middle of `waves.wave_sources` (a ring receiver has `minus` -1)."""
    if dry[plus] == 0:
        return 1
    # Two tests: a Warp condition reads both sides, and `dry[-1]` is out of the array.
    if minus >= 0:  # noqa: SIM102
        if dry[minus] == 0:
            return 1
    return 0


@wp.func
def arc_sinh(x: float) -> float:
    """`asinh(x)` (Warp 1.19 has no `asinh`)."""
    size = wp.abs(x)
    value = wp.log(size + wp.sqrt(size * size + 1.0))
    if x < 0.0:
        return -value
    return value


@wp.func
def catmull_rom(t: float) -> wp.vec4:
    """The four Catmull-Rom weights of the nodes i-1, i, i+1, i+2 at t in [0, 1]
    (`wave_table._catmull_rom`)."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * wp.vec4(-t3 + 2.0 * t2 - t, 3.0 * t3 - 5.0 * t2 + 2.0,
                         -3.0 * t3 + 4.0 * t2 + t, t3 - t2)


@wp.func
def node_cell(f: float, n: int) -> int:
    """The first file index (the ghost node is 0) of the cell of the node coordinate f in
    [0, n - 1] (`wave_table._stencil`)."""
    return wp.min(int(wp.floor(f)), n - 2)


@wp.func
def table_outside(grid: wp.array(dtype=wp.float32), a: float, b: float, z: float) -> int:
    """1 when (a, b, z') is outside the range of the table (`wave_table.read`: the count of the
    clamped reads), else 0. The tolerance at the ends is `grid[END_TOL]` (relative)."""
    tol = grid[END_TOL]
    if wp.abs(a) > grid[A_MAX] * (1.0 + tol):
        return 1
    if b < 0.0 or b > grid[B_MAX] * (1.0 + tol):
        return 1
    if z < grid[Z_MIN] * (1.0 - tol) or z > grid[Z_MAX] * (1.0 + tol):
        return 1
    return 0


@wp.func
def table_read(quad: wp.array(dtype=wp.vec4), last: wp.array(dtype=wp.float32),
               grid: wp.array(dtype=wp.float32), nodes: wp.array(dtype=wp.int32), a: float,
               b: float, z: float) -> vec5:
    """The five functions at (a, b, z') (`wave_table.read`): each axis clamped to its range,
    separable Catmull-Rom on the 4 x 4 x 4 nodes of the cell."""
    scale = grid[SCALE]
    a_nodes = nodes[0]
    b_nodes = nodes[1]
    z_nodes = nodes[2]
    fa = (arc_sinh(wp.clamp(a, -grid[A_MAX], grid[A_MAX]) / scale) + grid[A_OFF]) / grid[A_STEP]
    fb = arc_sinh(wp.clamp(b, 0.0, grid[B_MAX]) / scale) / grid[B_STEP]
    fz = wp.log(wp.clamp(z, grid[Z_MIN], grid[Z_MAX]) / grid[Z_MIN]) / grid[Z_STEP]
    fa = wp.clamp(fa, 0.0, float(a_nodes - 1))
    fb = wp.clamp(fb, 0.0, float(b_nodes - 1))
    fz = wp.clamp(fz, 0.0, float(z_nodes - 1))
    ia = node_cell(fa, a_nodes)
    ib = node_cell(fb, b_nodes)
    iz = node_cell(fz, z_nodes)
    wa = catmull_rom(fa - float(ia))
    wb = catmull_rom(fb - float(ib))
    wz = catmull_rom(fz - float(iz))
    nb = b_nodes + 2
    nz = z_nodes + 2
    total = vec5()
    for i in range(4):
        for j in range(4):
            # The stubs of Warp 1.19 do not type a component of a vec4 (a float here).
            weight = wa[i] * wb[j]  # pyright: ignore[reportOperatorIssue]
            row = (ia + i) * nz + iz
            for k in range(4):
                w = weight * wz[k]  # pyright: ignore[reportOperatorIssue]
                node = (row + k) * nb + ib + j
                q = load_vec4(quad, node)
                total = total + w * vec5(q[0], q[1], q[2], q[3], last[node])
    return total


@wp.kernel
def wave_reset(
    first: int,
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each count of a phase of the wave part, from `counts[first]`: set to 0."""
    counts[first + wp.tid()] = 0  # pyright: ignore[reportOperatorIssue]


@wp.kernel
def wave_source_floor(
    source_seg: wp.array(dtype=wp.int32),
    source_plus: wp.array(dtype=wp.int32),
    source_minus: wp.array(dtype=wp.int32),
    dry: wp.array(dtype=wp.int32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each source: a source of a wet ring with an end shallower than the depth
    floor adds 1 to `counts[SOURCE_FLOOR]` (`WaveSources.floor`). An integer sum: the order of
    the atomic adds does not change it."""
    n = wp.tid()
    if wave_active(source_plus[n], source_minus[n], dry) == 0:
        return
    m = source_seg[n]
    shallow = wp.min(depth_of(surface, seg_start[m]), depth_of(surface, seg_end[m]))
    if shallow < DEPTH_FLOOR:
        wp.atomic_add(counts, SOURCE_FLOOR, 1)


@wp.kernel
def wave_pairs(
    points: wp.array(dtype=wp.vec3),
    receiver: wp.array(dtype=wp.int32),
    receiver_plus: wp.array(dtype=wp.int32),
    receiver_minus: wp.array(dtype=wp.int32),
    dry: wp.array(dtype=wp.int32),
    source_seg: wp.array(dtype=wp.int32),
    source_plus: wp.array(dtype=wp.int32),
    source_minus: wp.array(dtype=wp.int32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    frame: wp.array(dtype=wp.float32),
    quad: wp.array(dtype=wp.vec4),
    last: wp.array(dtype=wp.float32),
    grid: wp.array(dtype=wp.float32),
    nodes: wp.array(dtype=wp.int32),
    parity: wp.array(dtype=wp.int32),
    span_limit: wp.array(dtype=wp.float32),
    span_count: wp.array(dtype=wp.int32),
    gauss_start: wp.array(dtype=wp.int32),
    gauss_x: wp.array(dtype=wp.float32),
    gauss_w: wp.array(dtype=wp.float32),
    clamped_slot: int,
    pairs: wp.array2d(dtype=wp.vec3),
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each (receiver p, source n): `pairs[p, n]` gets the wave velocity in body
    axes at the receiver point `points[receiver[p]]` of source n with a unit net circulation
    (`waves._influence`), 0 when the receiver or the source is not wet (`wave_active`). The
    span points of the pair come from `span_limit` and `span_count` (`wave_table.SPAN_RULE`,
    the ratio of the length of the segment normal to `x_M` to the crossflow distance to the
    mirrored middle), the Gauss-Legendre stations from `gauss_start`, `gauss_x`, `gauss_w`. A
    read outside the table adds 1 to `counts[clamped_slot]`. The depths of the receiver and of
    each station take the floor `DEPTH_FLOOR`."""
    p, n = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if (wave_active(receiver_plus[p], receiver_minus[p], dry) == 0
            or wave_active(source_plus[n], source_minus[n], dry) == 0):
        pairs[p, n] = wp.vec3(0.0)
        return
    x_m = wp.vec3(frame[0], frame[1], frame[2])
    y_m = wp.vec3(frame[3], frame[4], frame[5])
    z_m = wp.vec3(frame[6], frame[7], frame[8])
    k0 = frame[9]
    point = points[receiver[p]]
    d_r = wp.max(depth_of(surface, point), DEPTH_FLOOR)
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    r_x = wp.dot(x_m, point)  # pyright: ignore[reportCallIssue, reportArgumentType]
    r_y = wp.dot(y_m, point)  # pyright: ignore[reportCallIssue, reportArgumentType]
    m = source_seg[n]
    start = seg_start[m]
    along = seg_end[m] - start
    seg_y = wp.dot(y_m, along)  # pyright: ignore[reportCallIssue, reportArgumentType]
    seg_z = wp.dot(z_m, along)  # pyright: ignore[reportCallIssue, reportArgumentType]
    ds = wp.sqrt(seg_y * seg_y + seg_z * seg_z)
    sin_b = wp.float32(0.0)
    cos_b = wp.float32(1.0)
    if ds > 0.0:
        sin_b = seg_z / ds
        cos_b = seg_y / ds
    middle = start + 0.5 * along
    d_mid = wp.max(depth_of(surface, middle), DEPTH_FLOOR)
    cross_y = r_y - wp.dot(y_m, middle)  # pyright: ignore[reportCallIssue, reportArgumentType]
    cross_z = d_r + d_mid
    ratio = ds / wp.sqrt(cross_y * cross_y + cross_z * cross_z)
    rules = span_count.shape[0]
    rule = rules - 1
    for k in range(rules - 1):
        if rule == rules - 1 and ratio <= span_limit[k]:
            rule = k
    count = span_count[rule]
    first = gauss_start[rule]
    factor = k0 * k0 / FOUR_PI * 0.5 * ds
    total = wp.vec3(0.0)
    clamped = wp.int32(0)
    for q in range(count):
        station = start + (0.5 * (gauss_x[first + q] + 1.0)) * along
        d_s = wp.max(depth_of(surface, station), DEPTH_FLOOR)
        dx = r_x - wp.dot(x_m, station)  # pyright: ignore[reportCallIssue, reportArgumentType]
        dy = r_y - wp.dot(y_m, station)  # pyright: ignore[reportCallIssue, reportArgumentType]
        a = k0 * dx
        b = k0 * wp.abs(dy)
        z = k0 * (d_r + d_s)
        clamped = clamped + table_outside(grid, a, b, z)
        f = table_read(quad, last, grid, nodes, a, b, z)
        sign = wp.float32(0.0)
        if dy > 0.0:
            sign = wp.float32(1.0)
        elif dy < 0.0:
            sign = wp.float32(-1.0)
        for c in range(5):
            if parity[c] < 0:
                f[c] = f[c] * sign
        eta = wp.vec3(f[0], f[2], f[3])
        zeta = wp.vec3(f[1], -f[3], f[4])
        total = total + (factor * gauss_w[first + q]) * (-sin_b * eta + cos_b * zeta)
    # The stubs of Warp 1.19 do not type a component of a vec3 (a float here).
    pairs[p, n] = total[0] * x_m + total[1] * y_m + total[2] * z_m  # pyright: ignore[reportOperatorIssue]
    if clamped > 0:
        wp.atomic_add(counts, clamped_slot, clamped)


@wp.func
def net_circulation(gamma: wp.array(dtype=wp.float32), plus: int, minus: int) -> float:
    """The net circulation `gamma[plus] - gamma[minus]` of a source (0 for `minus` -1)."""
    value = gamma[plus]
    if minus >= 0:
        value = value - gamma[minus]
    return value


@wp.func
def receiver_floor(surface: wp.array(dtype=wp.float32), point: wp.vec3,
                   counts: wp.array(dtype=wp.int32), slot: int):
    """A receiver shallower than the depth floor adds 1 to `counts[slot]`."""
    if depth_of(surface, point) < DEPTH_FLOOR:
        wp.atomic_add(counts, slot, 1)


@wp.kernel
def wave_right(
    receiver: wp.array(dtype=wp.int32),
    dry: wp.array(dtype=wp.int32),
    pairs: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    source_plus: wp.array(dtype=wp.int32),
    source_minus: wp.array(dtype=wp.int32),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each ring receiver p (ring i): with a wet ring, `right[i]` gets minus the
    normal part of the wave velocity of the circulation `gamma` (the state: the step before),
    the sum over the sources in their order (`reference.step.step`); a receiver shallower than
    the floor adds 1 to `counts[RING_FLOOR]`."""
    p = wp.tid()
    i = receiver[p]
    if dry[i] != 0:
        return
    receiver_floor(surface, collocation[i], counts, RING_FLOOR)
    total = wp.vec3(0.0)
    for n in range(source_plus.shape[0]):
        total = total + net_circulation(gamma, source_plus[n], source_minus[n]) * pairs[p, n]
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    right[i] = right[i] - wp.dot(total, normals[i])  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.kernel
def wave_middle(
    receiver: wp.array(dtype=wp.int32),
    receiver_plus: wp.array(dtype=wp.int32),
    receiver_minus: wp.array(dtype=wp.int32),
    dry: wp.array(dtype=wp.int32),
    pairs: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    source_plus: wp.array(dtype=wp.int32),
    source_minus: wp.array(dtype=wp.int32),
    middle: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each middle receiver p (segment m): with a wet ring on one side,
    `velocity[m]` gets the wave velocity of the circulation `gamma` (the present one), the sum
    over the sources in their order (`reference.loads.loads`, `wave_velocity`); a receiver
    shallower than the floor adds 1 to `counts[MIDDLE_FLOOR]`."""
    p = wp.tid()
    if wave_active(receiver_plus[p], receiver_minus[p], dry) == 0:
        return
    m = receiver[p]
    receiver_floor(surface, middle[m], counts, MIDDLE_FLOOR)
    total = wp.vec3(0.0)
    for n in range(source_plus.shape[0]):
        total = total + net_circulation(gamma, source_plus[n], source_minus[n]) * pairs[p, n]
    velocity[m] = velocity[m] + total


@wp.kernel
def wave_columns(
    receiver: wp.array(dtype=wp.int32),
    dry: wp.array(dtype=wp.int32),
    pairs: wp.array2d(dtype=wp.vec3),
    front: wp.array(dtype=wp.int32),
    rear: wp.array(dtype=wp.int32),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    surface: wp.array(dtype=wp.float32),
    matrix: wp.array2d(dtype=wp.float32),
    counts: wp.array(dtype=wp.int32),
):
    """One thread for each (ring receiver p, ring j), before the dry rows: with a wet ring i of
    p, `matrix[i, j]` gets the normal part of the wave velocity of ring j with a unit
    circulation: its front segment (+1, source `front[j]`) and its rear segment (-1, source
    `rear[j]`, -1 for a trailing-edge ring), `waves.wave_matrix`. Thread j = 0 counts a receiver
    shallower than the floor in `counts[RING_FLOOR]`."""
    p, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    i = receiver[p]
    if dry[i] != 0:
        return
    if j == 0:
        receiver_floor(surface, collocation[i], counts, RING_FLOOR)
    source = front[j]
    if source < 0:
        return
    value = pairs[p, source]
    behind = rear[j]
    if behind >= 0:
        value = value - pairs[p, behind]
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    matrix[i, j] = matrix[i, j] + wp.dot(value, normals[i])  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.kernel
def wave_counts(
    counts: wp.array(dtype=wp.int32),
    offset: int,
    out: wp.array(dtype=wp.float32),
):
    """One thread: `out[offset]` gets the count of the sources and receivers at the depth floor
    and `out[offset + 1]` the count of the clamped table reads (integers, exact in fp32 up to
    2^24)."""
    out[offset] = wp.float32(counts[SOURCE_FLOOR] + counts[RING_FLOOR] + counts[MIDDLE_FLOOR])
    out[offset + 1] = wp.float32(counts[RING_CLAMPED] + counts[MIDDLE_CLAMPED])  # pyright: ignore[reportOperatorIssue]
