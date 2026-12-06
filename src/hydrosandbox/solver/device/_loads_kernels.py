# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `loads.py` holds the typed launch functions.
"""The Warp kernels of the loads (`loads`): the twins of the junction core radii of
`kernels.bound_core` and of `loads.loads` (the velocity at the segment middles, the force of
each bound segment, the unsteady force of each ring, the strip forces and the part wrenches),
of `loads.strip_moments` (the moment of each strip) and of `loads.flap_moments` (the moment of
each flap about its hinge axis). fp32.

Each sum is in a fixed order: the index lists of `loads.LoadTables`, made at build. Each kernel
writes its values and adds nothing to an old value, so a run gives the same bits again.
"""

import warp as wp


@wp.kernel
def ring_radii_raw(
    corners: wp.array2d(dtype=wp.vec3),
    factor: float,
    raw: wp.array(dtype=wp.vec4),
):
    """One thread for each ring: the radius of each of its four segments, `factor / 2` times
    the mean length of the two neighbour segments in the ring (`kernels.bound_core`, before
    the rule of the shared lines)."""
    j = wp.tid()
    c0 = corners[j, 0]
    c1 = corners[j, 1]
    c2 = corners[j, 2]
    c3 = corners[j, 3]
    s0 = wp.length(c1 - c0)
    s1 = wp.length(c2 - c1)
    s2 = wp.length(c3 - c2)
    s3 = wp.length(c0 - c3)
    half = 0.5 * factor * 0.5
    raw[j] = wp.vec4(half * (s3 + s1), half * (s0 + s2), half * (s1 + s3), half * (s2 + s0))


@wp.kernel
def ring_radii(
    raw: wp.array(dtype=wp.vec4),
    partner_ring: wp.array2d(dtype=wp.int32),
    partner_side: wp.array2d(dtype=wp.int32),
    ring_te: wp.array(dtype=wp.int32),
    core: wp.array(dtype=wp.vec4),
):
    """One thread for each ring: the junction core radii of its segments (`kernels.bound_core`).
    A segment on a line that a ring of the same part shares (`partner_ring` >= 0) takes the
    smaller of its value and the value of the other segment; segment 2 of a trailing-edge ring
    (`ring_te` 1) gets 0."""
    j = wp.tid()
    own = raw[j]
    out = own
    for k in range(4):
        other = partner_ring[j, k]
        if other >= 0:
            out[k] = wp.min(own[k], raw[other][partner_side[j, k]])
    if ring_te[j] != 0:
        out[2] = 0.0
    core[j] = out


@wp.kernel
def point_radii(
    core: wp.array(dtype=wp.vec4),
    own_ring: wp.array2d(dtype=wp.int32),
    own_side: wp.array2d(dtype=wp.int32),
    chordwise: wp.array(dtype=wp.int32),
    radius: wp.array(dtype=wp.float32),
):
    """One thread for each bound segment: the radius of its load point, the radius of the ring
    segment of `seg_plus` that it lies on (column 0 of the own segments) for a chordwise
    segment, else 0 (`kernels.bound_core`)."""
    m = wp.tid()
    value = wp.float32(0.0)
    if chordwise[m] != 0:
        value = core[own_ring[m, 0]][own_side[m, 0]]
    radius[m] = value


@wp.kernel
def segment_forces(
    onset: wp.array(dtype=wp.vec3),
    bound: wp.array(dtype=wp.vec3),
    induced: wp.array(dtype=wp.vec3),
    motion: wp.array(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    seg_plus: wp.array(dtype=wp.int32),
    seg_minus: wp.array(dtype=wp.int32),
    weight_start: wp.array(dtype=wp.int32),
    weight_list: wp.array(dtype=wp.int32),
    seg_weight: wp.array(dtype=wp.float32),
    weight_strip: wp.array(dtype=wp.int32),
    te_ring: wp.array(dtype=wp.int32),
    seg_start: wp.array(dtype=wp.vec3),
    seg_end: wp.array(dtype=wp.vec3),
    seg_middle: wp.array(dtype=wp.vec3),
    density: float,
    velocity: wp.array(dtype=wp.vec3),
    force: wp.array(dtype=wp.vec3),
    moment: wp.array(dtype=wp.vec3),
):
    """One thread for each bound segment m (`loads.loads`):

    - the velocity at its middle: `onset + bound + induced - motion` (the onset of the body,
      the bound rings, the wake rings and the patch, the velocity of the middle);
    - the net circulation `gamma[seg_plus] - gamma[seg_minus]` (0 for `seg_minus` -1), plus
      `seg_weight[w] * gamma[te_ring[weight_strip[w]]]` for each patch weight w of the segment,
      in the order of `weight_list[weight_start[m]:weight_start[m + 1]]`;
    - the force `density * velocity x (net * (end - start))` and its moment `middle x force`
      about the body origin."""
    m = wp.tid()
    # The stubs of Warp 1.19 do not type `tid` by its count: it is an int here.
    after = m + 1  # pyright: ignore[reportOperatorIssue]
    v = onset[m] + bound[m] + induced[m] - motion[m]
    net = gamma[seg_plus[m]]
    minus = seg_minus[m]
    if minus >= 0:
        net = net - gamma[minus]
    for n in range(weight_start[m], weight_start[after]):
        w = weight_list[n]
        net = net + seg_weight[w] * gamma[te_ring[weight_strip[w]]]
    along = net * (seg_end[m] - seg_start[m])
    # The stubs of Warp 1.19 have no product of a float and a `vec3`; Warp has it.
    f = density * wp.cross(v, along)  # pyright: ignore[reportOperatorIssue]
    velocity[m] = v
    force[m] = f
    moment[m] = wp.cross(seg_middle[m], f)


@wp.kernel
def ring_forces(
    gamma_rate: wp.array(dtype=wp.float32),
    area: wp.array(dtype=wp.float32),
    normals: wp.array(dtype=wp.vec3),
    collocation: wp.array(dtype=wp.vec3),
    density: float,
    unsteady: wp.array(dtype=wp.vec3),
    moment: wp.array(dtype=wp.vec3),
):
    """One thread for each ring: the unsteady force `density * gamma_rate * area * normal`
    (`loads.loads`) and its moment `collocation x force` about the body origin."""
    j = wp.tid()
    u = (density * (gamma_rate[j] * area[j])) * normals[j]
    unsteady[j] = u
    moment[j] = wp.cross(collocation[j], u)


@wp.kernel
def strip_sums(
    strip_seg_start: wp.array(dtype=wp.int32),
    strip_seg: wp.array(dtype=wp.int32),
    strip_share: wp.array(dtype=wp.float32),
    strip_ring_start: wp.array(dtype=wp.int32),
    strip_ring: wp.array(dtype=wp.int32),
    force: wp.array(dtype=wp.vec3),
    unsteady: wp.array(dtype=wp.vec3),
    strip_force: wp.array(dtype=wp.vec3),
):
    """One thread for each strip: the share (1 or 0.5) of the force of each of its segments,
    then the unsteady force of each of its rings, in the order of the lists."""
    s = wp.tid()
    # The stubs of Warp 1.19 do not type `tid` by its count: it is an int here.
    after = s + 1  # pyright: ignore[reportOperatorIssue]
    total = wp.vec3(0.0)
    for n in range(strip_seg_start[s], strip_seg_start[after]):
        total += strip_share[n] * force[strip_seg[n]]
    for n in range(strip_ring_start[s], strip_ring_start[after]):
        total += unsteady[strip_ring[n]]
    strip_force[s] = total


@wp.kernel
def strip_moments(
    strip_seg_start: wp.array(dtype=wp.int32),
    strip_seg: wp.array(dtype=wp.int32),
    strip_share: wp.array(dtype=wp.float32),
    strip_ring_start: wp.array(dtype=wp.int32),
    strip_ring: wp.array(dtype=wp.int32),
    segment_moment: wp.array(dtype=wp.vec3),
    ring_moment: wp.array(dtype=wp.vec3),
    strip_moment: wp.array(dtype=wp.vec3),
):
    """One thread for each strip: the moment about the body origin of its loads
    (`loads.strip_moments`), with the lists and the shares of `strip_sums`: the share (1 or 0.5)
    of the moment of each of its segments, then the moment of each of its rings, in the order of
    the lists. A kernel of its own (stage 3, Task 5): `strip_sums` and `part_sums` keep their
    code."""
    s = wp.tid()
    # The stubs of Warp 1.19 do not type `tid` by its count: it is an int here.
    after = s + 1  # pyright: ignore[reportOperatorIssue]
    total = wp.vec3(0.0)
    for n in range(strip_seg_start[s], strip_seg_start[after]):
        total += strip_share[n] * segment_moment[strip_seg[n]]
    for n in range(strip_ring_start[s], strip_ring_start[after]):
        total += ring_moment[strip_ring[n]]
    strip_moment[s] = total


@wp.kernel
def part_sums(
    part_strip_start: wp.array(dtype=wp.int32),
    part_strip: wp.array(dtype=wp.int32),
    part_seg_start: wp.array(dtype=wp.int32),
    part_seg: wp.array(dtype=wp.int32),
    part_ring_start: wp.array(dtype=wp.int32),
    part_ring: wp.array(dtype=wp.int32),
    strip_force: wp.array(dtype=wp.vec3),
    segment_moment: wp.array(dtype=wp.vec3),
    ring_moment: wp.array(dtype=wp.vec3),
    wrench: wp.array2d(dtype=wp.float32),
):
    """One thread for each part: the force, the sum of the forces of its strips; the moment,
    the sum of the moments of its segments plus the sum of the moments of its rings; each sum in
    the order of its list. `wrench[p]` is (force, moment)."""
    p = wp.tid()
    # The stubs of Warp 1.19 do not type `tid` by its count: it is an int here.
    after = p + 1  # pyright: ignore[reportOperatorIssue]
    force = wp.vec3(0.0)
    for n in range(part_strip_start[p], part_strip_start[after]):
        force += strip_force[part_strip[n]]
    from_segments = wp.vec3(0.0)
    for n in range(part_seg_start[p], part_seg_start[after]):
        from_segments += segment_moment[part_seg[n]]
    from_rings = wp.vec3(0.0)
    for n in range(part_ring_start[p], part_ring_start[after]):
        from_rings += ring_moment[part_ring[n]]
    moment = from_segments + from_rings
    for k in range(3):
        wrench[p, k] = force[k]
        wrench[p, k + 3] = moment[k]


@wp.kernel
def flap_moments(
    flap_group: wp.array(dtype=wp.int32),
    hinge_point: wp.array(dtype=wp.vec3),
    hinge_axis: wp.array(dtype=wp.vec3),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    flap_seg_start: wp.array(dtype=wp.int32),
    flap_seg: wp.array(dtype=wp.int32),
    flap_share: wp.array(dtype=wp.float32),
    flap_ring_start: wp.array(dtype=wp.int32),
    flap_ring: wp.array(dtype=wp.int32),
    seg_middle: wp.array(dtype=wp.vec3),
    segment_force: wp.array(dtype=wp.vec3),
    collocation: wp.array(dtype=wp.vec3),
    unsteady: wp.array(dtype=wp.vec3),
    flap_moment: wp.array(dtype=wp.float32),
):
    """One thread for each flap f (`loads.flap_moments`): the hinge point and the hinge axis of
    the layout moved by the pose of the rigid group of the flap, then the sum of `share * ((r -
    a) x F) . e` over its segments (the middle of each segment), then of `((r - a) x F) . e`
    over its rings (the unsteady force at the collocation point), each in the order of its
    list. A kernel of its own: the kernels of the loads keep their code."""
    f = wp.tid()
    # The stubs of Warp 1.19 do not type `tid` by its count: it is an int here.
    after = f + 1  # pyright: ignore[reportOperatorIssue]
    g = flap_group[f]
    turn = rotation[g]
    a = wp.mul(turn, hinge_point[f]) + position[g]
    e = wp.mul(turn, hinge_axis[f])
    total = wp.float32(0.0)  # a dynamic variable: the loops change it
    for n in range(flap_seg_start[f], flap_seg_start[after]):
        m = flap_seg[n]
        total += flap_share[n] * wp.dot(wp.cross(seg_middle[m] - a, segment_force[m]), e)
    for n in range(flap_ring_start[f], flap_ring_start[after]):
        r = flap_ring[n]
        total += wp.dot(wp.cross(collocation[r] - a, unsteady[r]), e)
    flap_moment[f] = total
