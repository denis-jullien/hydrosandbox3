# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `geometry.py` holds the typed launch functions.
"""The Warp kernels of phase 1 of the step (`geometry`): the twins of `Layout.geometry`, of the
point and middle velocities and the onsets of `step.step`, of `collocation_onset` and of
`aft_corners` (design 19.27). fp32; the inputs are the arrays of `geometry.StepInputs`.

`scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the aft corners of
the layout (1.0, a captive case) or of rule D (0.0). `flap` and
`flap_rate` (F + 1,) have a zero last value: a ring with no flap (`ring_flap` -1) reads it, with
the zero row of `hinge_point` and `hinge_axis`.

The velocity of a point of a rigid group, `(moved - last) / dt_s` in the reference, is
`rotation_rate x0 + position_rate` here, with `x0` the point at zero joint angles and the two
rates `(pose - last pose) / dt_s` made in fp64 on the host (`geometry.write_inputs`): the same
value, with no difference of two fp32 positions.

The onset at the collocation points and at the segment middles holds the gust (`gust_velocity`,
`geometry.GUST_VALUES`), as `step.step` adds it there (`_onset_at`). The wake moves with the
onset of the body only (`advance`); in the sea graph of a step with a sea it also moves with
the water velocity of the sea (`_wake_kernels.wake_shift_sea`), and the onsets get the sea
velocity after these kernels (`sea.launch_sea_step`).
"""

import warp as wp


@wp.func
def body_onset(nu: wp.array(dtype=wp.float32), point: wp.vec3) -> wp.vec3:
    """`onset_of_body`: `-(nu[:3] + nu[3:] x point)`."""
    linear = wp.vec3(nu[0], nu[1], nu[2])
    angular = wp.vec3(nu[3], nu[4], nu[5])
    # The stubs of Warp 1.19 do not give `vec3` as a `Vector` of `cross`; the kernel compiles.
    return -(linear + wp.cross(angular, point))  # pyright: ignore[reportArgumentType]


@wp.func
def gust_velocity(gust: wp.array(dtype=wp.float32), point: wp.vec3) -> wp.vec3:
    """The twin of `sim.engines.gust_velocity` with `SineGust.velocity_ms` at the body point
    `point`: `amplitude * cos(wave . point + phase)` (`geometry.GUST_VALUES`: the phase holds
    `wave . shift + phase_rad`, made on the host in fp64); 0 when the gust is off."""
    velocity = wp.vec3(0.0)
    if gust[7] != 0.0:
        wave = wp.vec3(gust[3], gust[4], gust[5])
        # The stubs of Warp 1.19: `dot` takes `vec3` here.
        phase = wp.dot(wave, point) + gust[6]  # pyright: ignore[reportCallIssue, reportArgumentType]
        velocity = wp.vec3(gust[0], gust[1], gust[2]) * wp.cos(phase)
    return velocity


@wp.kernel
def ring_geometry(
    base_corners: wp.array2d(dtype=wp.vec3),
    base_collocation: wp.array(dtype=wp.vec3),
    base_normals: wp.array(dtype=wp.vec3),
    ring_group: wp.array(dtype=wp.int32),
    ring_flap: wp.array(dtype=wp.int32),
    ring_arm_sign: wp.array(dtype=wp.float32),
    hinge_point: wp.array(dtype=wp.vec3),
    hinge_axis: wp.array(dtype=wp.vec3),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    flap: wp.array(dtype=wp.float32),
    flap_rate: wp.array(dtype=wp.float32),
    rotation_rate: wp.array(dtype=wp.mat33),
    position_rate: wp.array(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    gust: wp.array(dtype=wp.float32),
    corners: wp.array2d(dtype=wp.vec3),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    normals_kinematic: wp.array(dtype=wp.vec3),
    flap_arm_m: wp.array(dtype=wp.float32),
    point_velocity: wp.array(dtype=wp.vec3),
    onset: wp.array(dtype=wp.vec3),
):
    """One thread for each ring: its corners, collocation point and normals moved by its group,
    the flap rotation of its kinematic normal (Rodrigues) and its flap arm (`Layout.geometry`:
    `ring_arm_sign` times the distance from the hinge line, so negative for a ring of a moving
    panel ahead of its pivot; with the sign 1.0 the fp32 product has the bits of the distance);
    the velocity of its collocation point (module docstring; zero at the first step); and
    `collocation_onset` with the onset of the body and the gust at the point."""
    r = wp.tid()
    g = ring_group[r]
    turn = rotation[g]
    shift = position[g]
    for k in range(4):
        corners[r, k] = wp.mul(turn, base_corners[r, k]) + shift
    base = base_collocation[r]
    point = wp.mul(turn, base) + shift
    normal = wp.mul(turn, base_normals[r])

    f = ring_flap[r]
    row = f
    if f < 0:
        row = hinge_axis.shape[0] - 1
    beta = flap[row]
    axis = wp.mul(turn, hinge_axis[row])
    hinge = wp.mul(turn, hinge_point[row]) + shift
    cos_beta = wp.cos(beta)
    kinematic = (normal * cos_beta + wp.cross(axis, normal) * wp.sin(beta)
                 + axis * (wp.dot(axis, normal) * (1.0 - cos_beta)))
    arm = point - hinge
    arm = arm - wp.dot(arm, axis) * axis
    length = 0.0
    if f >= 0:
        length = ring_arm_sign[r] * wp.length(arm)

    velocity = wp.mul(rotation_rate[g], base) + position_rate[g]

    collocation[r] = point
    normals[r] = normal
    normals_kinematic[r] = kinematic
    flap_arm_m[r] = length
    point_velocity[r] = velocity
    onset[r] = (body_onset(nu, point) + gust_velocity(gust, point) - velocity
                + (flap_rate[row] * length) * kinematic)


@wp.kernel
def segment_geometry(
    base_start: wp.array(dtype=wp.vec3),
    base_end: wp.array(dtype=wp.vec3),
    seg_group: wp.array(dtype=wp.int32),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    rotation_rate: wp.array(dtype=wp.mat33),
    position_rate: wp.array(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    gust: wp.array(dtype=wp.float32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    seg_middle: wp.array(dtype=wp.vec3),
    middle_onset: wp.array(dtype=wp.vec3),
    middle_velocity: wp.array(dtype=wp.vec3),
):
    """One thread for each bound segment: its ends moved by its group (`Layout.geometry`), its
    middle (`loads.segment_middles`), the onset of the body and the gust there, and the velocity of
    the middle (module docstring; the reference: `(start + end - last start - last end) /
    (2 dt_s)`), zero at the first step."""
    m = wp.tid()
    g = seg_group[m]
    turn = rotation[g]
    shift = position[g]
    start = wp.mul(turn, base_start[m]) + shift
    end = wp.mul(turn, base_end[m]) + shift
    middle = 0.5 * (start + end)
    velocity = wp.mul(rotation_rate[g], 0.5 * (base_start[m] + base_end[m])) + position_rate[g]
    seg_start[m] = start
    seg_end[m] = end
    seg_middle[m] = middle
    middle_onset[m] = body_onset(nu, middle) + gust_velocity(gust, middle)
    middle_velocity[m] = velocity


@wp.func
def aft_corner(node: wp.vec3, front: wp.vec3, velocity: wp.vec3, nu: wp.array(dtype=wp.float32),
               dt_s: float, te_fraction: float) -> wp.vec3:
    """`aft_corners` for one side: `node + te_fraction * max(0, path . t) * t`, with `t` the unit
    vector from the front corner to the node and `path = dt_s * (onset_of_body(node) -
    velocity)`, `velocity` the velocity of the node from its joint (design 19.34); the node when
    `nu[0] <= 0`."""
    corner = node
    if nu[0] > 0.0:
        t = wp.normalize(node - front)
        path = dt_s * (body_onset(nu, node) - velocity)
        along = wp.max(wp.dot(path, t), 0.0)
        corner = node + (te_fraction * along) * t
    return corner


@wp.kernel
def strip_geometry(
    base_te_nodes: wp.array2d(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    rotation_rate: wp.array(dtype=wp.mat33),
    position_rate: wp.array(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    corners: wp.array2d(dtype=wp.vec3),
    te_nodes: wp.array2d(dtype=wp.vec3),
    aft: wp.array2d(dtype=wp.vec3),
):
    """One thread for each strip, after `ring_geometry`: its trailing-edge nodes moved by the
    group of its trailing-edge ring, the aft corners of rule D (`aft_corner`) from the moved
    front corners of that ring and the velocity of the nodes from the rates of the group
    (`rotation_rate x0 + position_rate`, as the points), and the aft corners put in corners 2
    and 3 of the ring (side 1 in corner 2, side 0 in corner 3; `march_wake`). With
    `scalars[4]` 1 (a captive case) the aft corners are the moved corners 3 and 2 of the ring
    (`Layout.geometry`, as `junction_wake` reads them), and the ring keeps them."""
    s = wp.tid()
    ring = te_ring[s]
    g = ring_group[ring]
    turn = rotation[g]
    shift = position[g]
    node_0 = wp.mul(turn, base_te_nodes[s, 0]) + shift
    node_1 = wp.mul(turn, base_te_nodes[s, 1]) + shift
    velocity_0 = wp.mul(rotation_rate[g], base_te_nodes[s, 0]) + position_rate[g]
    velocity_1 = wp.mul(rotation_rate[g], base_te_nodes[s, 1]) + position_rate[g]
    aft_0 = corners[ring, 3]
    aft_1 = corners[ring, 2]
    if scalars[4] == 0.0:
        aft_0 = aft_corner(node_0, corners[ring, 0], velocity_0, nu, scalars[0], scalars[1])
        aft_1 = aft_corner(node_1, corners[ring, 1], velocity_1, nu, scalars[0], scalars[1])
    te_nodes[s, 0] = node_0
    te_nodes[s, 1] = node_1
    aft[s, 0] = aft_0
    aft[s, 1] = aft_1
    corners[ring, 2] = aft_1
    corners[ring, 3] = aft_0
