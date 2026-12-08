# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `captive.py` holds the typed launch functions.
"""The Warp kernels of a captive case (`captive`): the parts of `kernels.solve_steady` that a
march step does not have (the straight wake columns of the matrix, the right side with no wake
term), the circulation of the straight wake, and the packed output (design 19.27, decision 11).
fp32.
"""

import warp as wp

from hydrosandbox.solver.device._velocity_kernels import ring


@wp.kernel
def wake_columns(
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    ring_part: wp.array(dtype=wp.int32),
    te_ring: wp.array(dtype=wp.int32),
    wake_corners: wp.array2d(dtype=wp.vec3),
    wake_core: wp.array(dtype=wp.vec4),
    wake_part: wp.array(dtype=wp.int32),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, strip s), after the bound matrix: adds to
    `matrix[i, te_ring[s]]` the velocity at point i of the straight wake ring s with unit
    circulation, along `normals[i]` (`kernels.solve_steady`: each wake column goes into the
    column of its trailing-edge ring). The wake core of the ring acts only at a point of another
    part (`kernels._ring_core`); no point radius. Each thread writes its own entry: a strip has
    one trailing-edge ring, and two strips do not share one."""
    i, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    radius = wp.vec4(0.0)
    if wake_part[s] != ring_part[i]:
        radius = wake_core[s]
    velocity = ring(collocation[i], wake_corners[s, 0], wake_corners[s, 1], wake_corners[s, 2],
                    wake_corners[s, 3], radius)
    j = te_ring[s]
    # The stubs of Warp 1.19: `dot` takes `vec3` here.
    normal = normals[i]
    value = wp.dot(velocity, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]
    matrix[i, j] = matrix[i, j] + value


@wp.kernel
def steady_right(
    onset: wp.array(dtype=wp.vec3),
    normals_kinematic: wp.array(dtype=wp.vec3),
    scale: wp.array(dtype=wp.float32),
    incidence_rad: wp.array(dtype=wp.float32),
    speed_ms: wp.array(dtype=wp.float32),
    out: wp.array(dtype=wp.float32),
):
    """One thread for each collocation point: the right side of `kernels.solve_steady`,
    `-scale * (onset . normals_kinematic + speed * incidence)` (the wake is in the matrix;
    `kernels.kinematic_normal`). With the arrays of `lift.no_lift`: `-onset .
    normals_kinematic`, bit for bit."""
    i = wp.tid()
    kinematic = wp.dot(onset[i], normals_kinematic[i]) + speed_ms[i] * incidence_rad[i]
    out[i] = -(scale[i] * kinematic)


@wp.kernel
def wake_circulation(
    gamma: wp.array(dtype=wp.float32),
    te_ring: wp.array(dtype=wp.int32),
    wake_gamma: wp.array(dtype=wp.float32),
):
    """One thread for each strip: the straight wake ring of the strip gets the circulation of
    its trailing-edge ring (`captive_solve`: `gamma[te_ring]`)."""
    s = wp.tid()
    wake_gamma[s] = gamma[te_ring[s]]


@wp.kernel
def captive_pack(
    part_wrench: wp.array2d(dtype=wp.float32),
    strip_force: wp.array(dtype=wp.vec3),
    strip_moment: wp.array(dtype=wp.vec3),
    residual: wp.array(dtype=wp.float32),
    sign_flag: wp.array(dtype=wp.int32),
    flags: int,
    out: wp.array(dtype=wp.float32),
):
    """One thread for each value of the packed output of a captive case: the part wrenches
    (parts, 6) by row, the strip forces (S, 3) by row, the strip moments (S, 3) by row, then
    from `out[flags]` the residual of the solve and the sign flag of the patch (an integer is
    exact in fp32). The values between the strip moments and `flags` are those of the section
    drag (`drag.launch_drag` writes them); with no section drag `flags` is `parts * 6 + S *
    6`."""
    i = wp.tid()
    wrench = part_wrench.shape[0] * 6
    strips = strip_force.shape[0] * 3
    if i < wrench:
        # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
        out[i] = part_wrench[i // 6, i % 6]  # pyright: ignore[reportOperatorIssue]
    elif i < wrench + strips:
        j = i - wrench
        out[i] = strip_force[j // 3][j % 3]
    elif i < wrench + 2 * strips:
        j = i - wrench - strips
        out[i] = strip_moment[j // 3][j % 3]
    elif i == flags:
        out[i] = residual[0]
    elif i > flags:  # pyright: ignore[reportOperatorIssue]
        out[i] = wp.float32(sign_flag[0])
