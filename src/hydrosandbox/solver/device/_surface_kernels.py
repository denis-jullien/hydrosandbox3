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

from hydrosandbox.solver.device._velocity_kernels import listed_point, ring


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
    velocity: wp.array(dtype=wp.vec3),
):
    """One thread for each point, after the sum of the real sources wrote `velocity`: the sum of
    the partial sums of the mirror point in the order of the chunks (`induced_total`), then
    `velocity[i] - M total` (the image, `reference.image.imaged`). `index`, `index_count`: as
    `induced_chunks`."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    total = wp.vec3(0.0)
    for c in range(partial.shape[1]):
        total += partial[i, c]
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
    """One thread for each point: the twin of `_junction_kernels.patch_velocity` at the mirror
    point `image_points[i]`, added to `velocity[i]` as `-M total` (the image of the patch
    triangles). The point keeps the part of its real point for the core rule."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    point = image_points[i]
    part = point_part[i]
    total = wp.vec3(0.0)
    for p in range(triangle.shape[0]):
        radius = wp.vec4(0.0)
        if tri_part[p] != part:
            radius = core[p]
        total += gamma[te_ring[tri_strip[p]]] * ring(point, triangle[p, 0], triangle[p, 1],
                                                    triangle[p, 2], triangle[p, 3], radius)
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


@wp.kernel
def put_count(
    on_plane: wp.array(dtype=wp.int32),
    offset: int,
    out: wp.array(dtype=wp.float32),
):
    """One thread: `out[offset]` gets the count of the wake nodes put on the plane (an integer,
    exact in fp32 up to 2^24)."""
    out[offset] = wp.float32(on_plane[0])
