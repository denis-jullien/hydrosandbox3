# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `junction.py` holds the typed launch functions.
"""The Warp kernels of the junction patch (`junction`): the values of the patch form at one step,
the twin of `junction.junction_wake` (design 19.23, rule E; design 19.27, decision 7), of the
radii of `kernels.patch_core`, of the patch columns of `kernels.add_patch` and of
`loads._from_patch`. fp32.

The form (made at build on the host) gives each point of a triangle as "which value": a ring
corner of the other part on the line (`ring >= 0`), the aft corner of the patched strip side
(`OWN`), or the common point of the line (`COMMON`). A ring corner that is not behind the aft
corner of the patched strip side, along the line, goes to that aft corner: the triangle then has
two equal path points and gives no velocity.
"""

import warp as wp

from hydrosandbox.solver.device._velocity_kernels import listed_point, ring

OWN = wp.constant(-1)
"""A path point of the form: the aft corner of the patched strip side."""
COMMON = wp.constant(-2)
"""A path point of the form: the common point of the junction line."""


@wp.kernel
def patch_lines(
    line_sides: wp.array2d(dtype=wp.int32),
    line_sign: wp.array(dtype=wp.int32),
    te_nodes: wp.array2d(dtype=wp.vec3),
    corners: wp.array2d(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    aft: wp.array2d(dtype=wp.vec3),
    round_off: float,
    common: wp.array(dtype=wp.vec3),
    direction: wp.array(dtype=wp.vec3),
    sign_flag: wp.array(dtype=wp.int32),
):
    """One thread for all the junction lines, in their order. For line l: `t` (`direction[l]`),
    the unit vector from the front corner of the trailing-edge ring of strip side B on the line
    to its trailing-edge node; the gap `(aft A - aft B) . t`; the common point (`common[l]`),
    the aft corner of A or B that is farthest aft (a gap of 0 gives the one of the build).
    `sign_flag[0]` is 1 when a gap has not the sign of the build (`line_sign`, -1, 0 or 1) by
    more than `round_off` times `|aft A| + |aft B|` (fp32 round-off), else 0."""
    flag = wp.int32(0)  # a dynamic variable: the loop changes it
    for line in range(line_sign.shape[0]):
        strip_a = line_sides[line, 0]
        side_a = line_sides[line, 1]
        strip_b = line_sides[line, 2]
        side_b = line_sides[line, 3]
        t = wp.normalize(te_nodes[strip_b, side_b] - corners[te_ring[strip_b], side_b])
        aft_a = aft[strip_a, side_a]
        aft_b = aft[strip_b, side_b]
        gap = wp.dot(aft_a - aft_b, t)
        sign = line_sign[line]
        guard = round_off * (wp.length(aft_a) + wp.length(aft_b))
        if sign == 0:
            if wp.abs(gap) > guard:
                flag = 1
        elif float(sign) * gap < -guard:
            flag = 1
        point = aft_b
        if gap > 0.0 or (gap == 0.0 and sign > 0):
            point = aft_a
        common[line] = point
        direction[line] = t
    sign_flag[0] = flag


@wp.kernel
def patch_lead(
    lead_line: wp.array2d(dtype=wp.int32),
    aft: wp.array2d(dtype=wp.vec3),
    common: wp.array(dtype=wp.vec3),
    lead: wp.array2d(dtype=wp.vec3),
):
    """One thread for each strip: the start corners of its wake (`JunctionWake.lead`), the
    common point of line `lead_line[s, g]`, or the aft corner where it is -1."""
    s = wp.tid()
    for side in range(2):
        code = lead_line[s, side]
        point = aft[s, side]
        if code >= 0:
            point = common[code]
        lead[s, side] = point


@wp.func
def path_point(code: int, own: wp.vec3, common: wp.vec3, corners: wp.array2d(dtype=wp.vec3),
               donor_side: int, t: wp.vec3) -> wp.vec3:
    """A path point of the form at this step: `OWN`, `COMMON`, or corner `donor_side` of ring
    `code`, which goes to `own` when it is not behind it along `t`."""
    point = common
    if code == OWN:
        point = own
    elif code >= 0:
        corner = corners[code, donor_side]
        point = own
        # The stubs of Warp 1.19: `dot` takes `vec3` here.
        if wp.dot(corner - own, t) > 0.0:  # pyright: ignore[reportCallIssue, reportArgumentType]
            point = corner
    return point


@wp.kernel
def patch_triangles(
    tri_line: wp.array(dtype=wp.int32),
    tri_strip: wp.array(dtype=wp.int32),
    tri_side: wp.array(dtype=wp.int32),
    tri_apex: wp.array(dtype=wp.int32),
    tri_path: wp.array2d(dtype=wp.int32),
    tri_width: wp.array(dtype=wp.float32),
    line_donor_side: wp.array(dtype=wp.int32),
    corners: wp.array2d(dtype=wp.vec3),
    aft: wp.array2d(dtype=wp.vec3),
    common: wp.array(dtype=wp.vec3),
    direction: wp.array(dtype=wp.vec3),
    factor: float,
    triangle: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
):
    """One thread for each triangle of the form: its corners in the order of `junction_wake`
    (side 1: apex, path point 0, path point 1, path point 1; side 0: path point 0, apex, path
    point 1, path point 1) and its radii (`kernels.patch_core`: `factor / 2` times the width of
    the strip at the trailing edge on the path edge, 1 for side 1 and 3 for side 0). The apex is
    the aft corner of the other side of the strip (`tri_apex` -1) or the common point of line
    `tri_apex` (ruling R17 of plan 2026-11-23)."""
    p = wp.tid()
    line = tri_line[p]
    strip = tri_strip[p]
    side = tri_side[p]
    own = aft[strip, side]
    point = common[line]
    t = direction[line]
    apex = aft[strip, 1 - side]
    if tri_apex[p] >= 0:
        apex = common[tri_apex[p]]
    donor_side = line_donor_side[line]
    first = path_point(tri_path[p, 0], own, point, corners, donor_side, t)
    second = path_point(tri_path[p, 1], own, point, corners, donor_side, t)
    radius = 0.5 * factor * tri_width[p]
    if side == 1:
        triangle[p, 0] = apex
        triangle[p, 1] = first
        core[p] = wp.vec4(0.0, radius, 0.0, 0.0)
    else:
        triangle[p, 0] = first
        triangle[p, 1] = apex
        core[p] = wp.vec4(0.0, 0.0, 0.0, radius)
    triangle[p, 2] = second
    triangle[p, 3] = second


@wp.kernel
def patch_weights(
    seg_index: wp.array(dtype=wp.int32),
    seg_strip: wp.array(dtype=wp.int32),
    seg_side: wp.array(dtype=wp.int32),
    seg_runs_aft: wp.array(dtype=wp.int32),
    seg_sign: wp.array(dtype=wp.float32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    aft: wp.array2d(dtype=wp.vec3),
    weight: wp.array(dtype=wp.float32),
):
    """One thread for each weighted segment of the form: the part of the bound segment that the
    path of the patched strip side covers, with its sign (`junction_wake`: `1 - clip(ratio, 0,
    1)`, `ratio` the place of the aft corner of the patched strip side on the segment from its
    front end)."""
    w = wp.tid()
    m = seg_index[w]
    start = seg_start[m]
    end = seg_end[m]
    front = start
    along = end - start
    if seg_runs_aft[w] == 0:
        front = end
        along = start - end
    ratio = wp.dot(aft[seg_strip[w], seg_side[w]] - front, along) / wp.dot(along, along)
    weight[w] = (1.0 - wp.clamp(ratio, 0.0, 1.0)) * seg_sign[w]


@wp.kernel
def patch_columns(
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    ring_part: wp.array(dtype=wp.int32),
    columns: wp.array(dtype=wp.int32),
    column_start: wp.array(dtype=wp.int32),
    column_triangles: wp.array(dtype=wp.int32),
    triangle: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
    tri_part: wp.array(dtype=wp.int32),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, patch column c): adds to `matrix[i,
    columns[c]]` the velocity along `normals[i]` of each triangle of that column (the
    trailing-edge ring of its strip), one after the other in the order of the triangles
    (`kernels.add_patch`). A triangle has its core at the points of another part only."""
    i, c = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    column = columns[c]
    point = collocation[i]
    normal = normals[i]
    part = ring_part[i]
    value = matrix[i, column]
    for k in range(column_start[c], column_start[c + 1]):
        p = column_triangles[k]
        radius = wp.vec4(0.0)
        if tri_part[p] != part:
            radius = core[p]
        velocity = ring(point, triangle[p, 0], triangle[p, 1], triangle[p, 2], triangle[p, 3],
                        radius)
        # The stubs of Warp 1.19: `dot` takes `vec3` here.
        value += wp.dot(velocity, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    matrix[i, column] = value


@wp.func
def patch_total(
    point: wp.vec3,
    part: int,
    gamma: wp.array(dtype=wp.float32),
    te_ring: wp.array(dtype=wp.int32),
    tri_strip: wp.array(dtype=wp.int32),
    tri_part: wp.array(dtype=wp.int32),
    triangle: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
) -> wp.vec3:
    """The velocity at `point` (of the part `part`) of the patch triangles, each with the
    circulation of the trailing-edge ring of its strip, summed in their order
    (`loads._from_patch`). A triangle has its core at the points of another part only. The one
    loop of `patch_velocity` and `_surface_kernels.patch_velocity_image`."""
    total = wp.vec3(0.0)
    for p in range(triangle.shape[0]):
        radius = wp.vec4(0.0)
        if tri_part[p] != part:
            radius = core[p]
        total += gamma[te_ring[tri_strip[p]]] * ring(point, triangle[p, 0], triangle[p, 1],
                                                    triangle[p, 2], triangle[p, 3], radius)
    return total


@wp.kernel
def patch_velocity(
    points: wp.array(dtype=wp.vec3),
    point_part: wp.array(dtype=wp.int32),
    gamma: wp.array(dtype=wp.float32),
    te_ring: wp.array(dtype=wp.int32),
    tri_strip: wp.array(dtype=wp.int32),
    tri_part: wp.array(dtype=wp.int32),
    triangle: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    velocity: wp.array(dtype=wp.vec3),
):
    """One thread for each point: adds to `velocity[i]` the velocity of the triangles, each
    with the circulation of the trailing-edge ring of its strip, summed in their order
    (`loads._from_patch`). A triangle has its core at the points of another part only.
    `index`, `index_count`: the list of the points (`_velocity_kernels.listed_point`)."""
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    i = listed_point(wp.tid(), index, index_count)  # pyright: ignore[reportArgumentType]
    if i < 0:
        return
    total = patch_total(points[i], point_part[i], gamma, te_ring, tri_strip, tri_part, triangle,
                        core)
    velocity[i] = velocity[i] + total
