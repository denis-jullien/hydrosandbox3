# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `pods.py` holds the typed launch functions.
"""The Warp kernels of the flow of the pods at the lattice (`pods`): the twins of the sums of
`pod_flow.PodFlow`. fp32. K pods, A points where the water is read on
each, R rings, M segment middles."""

import warp as wp

from hydrosandbox.solver.device._geometry_kernels import gust_velocity
from hydrosandbox.solver.device._velocity_kernels import ring


@wp.kernel
def pod_matrix(
    table: wp.array3d(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    wet: wp.array(dtype=wp.float32),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, ring j): `PodFlow.matrix` into `matrix`. `table`
    (K, R, R): the flow at point i of ring j."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    flow = wp.vec3(0.0, 0.0, 0.0)
    for k in range(table.shape[0]):
        flow = flow + wet[k] * table[k, i, j]
    normal = normals[i]
    value = wp.dot(flow, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    matrix[i, j] = matrix[i, j] + value


@wp.func
def write_drive(
    drive: wp.array2d(dtype=wp.float32),
    wet: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    k: int,
    a: int,
    water: wp.vec3,
):
    """The columns of point a of pod k in the drive of the table `fixed`, times the wet part of the
    pod: `water`, and for point 0 also the six body velocities."""
    if a == 0:
        for c in range(6):
            drive[k, c] = wet[k] * nu[c]
    for x in range(3):
        drive[k, 6 + 3 * a + x] = wet[k] * water[x]


@wp.kernel
def pod_water(
    induced: wp.array(dtype=wp.vec3),
    sea: wp.array(dtype=wp.vec3),
    points: wp.array(dtype=wp.vec3),
    gust: wp.array(dtype=wp.float32),
    wet: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    reads: int,
    drive: wp.array2d(dtype=wp.float32),
):
    """One thread for each (pod k, point a): the drive of the wake, the sea (zeros with no sea) and
    the gust there."""
    k, a = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    at = k * reads + a
    write_drive(drive, wet, nu, k, a, induced[at] + sea[at] + gust_velocity(gust, points[at]))


@wp.kernel
def pod_still(
    wet: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    drive: wp.array2d(dtype=wp.float32),
):
    """One thread for each (pod k, point a): the drive of the body motion in still water."""
    k, a = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    write_drive(drive, wet, nu, k, a, wp.vec3(0.0, 0.0, 0.0))


@wp.kernel
def fixed_lanes(
    table: wp.array3d(dtype=wp.vec3),
    drive: wp.array2d(dtype=wp.float32),
    lanes: int,
    partial: wp.array2d(dtype=wp.vec3),
):
    """One thread for each (lane, point p): the part of the sum over the columns c of
    `drive[k, c] * table[k, c, p]` with c in the lane. The lanes only make the sum faster: one
    thread for all columns takes some 0.05 to 0.1 ms. The reader adds the lanes."""
    lane, p = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    size = (table.shape[1] + lanes - 1) // lanes
    stop = wp.min((lane + 1) * size, table.shape[1])
    total = wp.vec3(0.0, 0.0, 0.0)
    for k in range(table.shape[0]):
        for c in range(lane * size, stop):  # pyright: ignore[reportArgumentType]
            total = total + drive[k, c] * table[k, c, p]
    partial[lane, p] = total


@wp.kernel
def ring_lanes(
    table: wp.array3d(dtype=wp.vec3),
    wet: wp.array(dtype=wp.float32),
    gamma: wp.array(dtype=wp.float32),
    lanes: int,
    partial: wp.array2d(dtype=wp.vec3),
):
    """As `fixed_lanes`, for the bound rings: the drive is the wet part of the pod times the
    circulation of the ring."""
    lane, p = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    size = (table.shape[1] + lanes - 1) // lanes
    stop = wp.min((lane + 1) * size, table.shape[1])
    total = wp.vec3(0.0, 0.0, 0.0)
    for k in range(table.shape[0]):
        part = wp.vec3(0.0, 0.0, 0.0)
        for c in range(lane * size, stop):  # pyright: ignore[reportArgumentType]
            part = part + gamma[c] * table[k, c, p]
        total = total + wet[k] * part
    partial[lane, p] = total


@wp.kernel
def pod_right(
    lanes: wp.array2d(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    right: wp.array(dtype=wp.float32),
):
    """One thread for each collocation point: the right side less the normal part of the flow of
    the pods. It gets no factor of part A, as the wake (`reference.step.step`)."""
    i = wp.tid()
    total = wp.vec3(0.0, 0.0, 0.0)
    for lane in range(lanes.shape[0]):
        total = total + lanes[lane, i]
    normal = normals[i]
    value = wp.dot(total, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    right[i] = right[i] - value


@wp.kernel
def pod_middle(
    fixed: wp.array2d(dtype=wp.vec3),
    bound: wp.array2d(dtype=wp.vec3),
    velocity: wp.array(dtype=wp.vec3),
):
    """One thread for each segment middle m: `velocity` plus the flow of the pods there, from the
    lanes `fixed` (their points: the R collocation points, then the middles) and the lanes `bound`
    of the bound rings."""
    m = wp.tid()
    at = fixed.shape[1] - velocity.shape[0] + m
    total = wp.vec3(0.0, 0.0, 0.0)
    for lane in range(fixed.shape[0]):
        total = total + fixed[lane, at] + bound[lane, m]
    velocity[m] = velocity[m] + total


@wp.kernel
def pod_unit(
    points: wp.array(dtype=wp.vec3),
    wake_corners: wp.array2d(dtype=wp.vec3),
    wake_core: wp.array(dtype=wp.vec4),
    unit: wp.array3d(dtype=wp.vec3),
):
    """One thread for each (pod k, point a, strip s): `PodFlow.unit_water` of the straight wake
    of a captive case. The points are of no part: each segment has its core."""
    k, a, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    unit[k, a, s] = ring(points[k * unit.shape[1] + a], wake_corners[s, 0], wake_corners[s, 1],
                         wake_corners[s, 2], wake_corners[s, 3], wake_core[s])


@wp.kernel
def pod_columns(
    fixed: wp.array3d(dtype=wp.vec3),
    unit: wp.array3d(dtype=wp.vec3),
    wet: wp.array(dtype=wp.float32),
    normals: wp.array(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, strip s): `PodFlow.matrix_of_water`, added to the
    column of the trailing-edge ring of the strip."""
    i, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    flow = wp.vec3(0.0, 0.0, 0.0)
    for k in range(unit.shape[0]):
        for a in range(unit.shape[1]):
            for x in range(3):
                flow = flow + wet[k] * unit[k, a, s][x] * fixed[k, 6 + 3 * a + x, i]
    normal = normals[i]
    value = wp.dot(flow, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    j = te_ring[s]
    matrix[i, j] = matrix[i, j] + value


@wp.kernel
def pod_straight(
    unit: wp.array3d(dtype=wp.vec3),
    wake_gamma: wp.array(dtype=wp.float32),
    wet: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    drive: wp.array2d(dtype=wp.float32),
):
    """One thread for each (pod k, point a): the drive of the straight wake with the circulation of
    the solve."""
    k, a = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    total = wp.vec3(0.0, 0.0, 0.0)
    for s in range(unit.shape[2]):
        total = total + wake_gamma[s] * unit[k, a, s]
    write_drive(drive, wet, nu, k, a, total)
