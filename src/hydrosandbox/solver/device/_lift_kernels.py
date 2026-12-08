# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `lift.py` holds the typed launch functions.
"""The Warp kernels of part A of the lift corrections (`lift`; lift-corrections design 6.2): the
twins of `lift_tables.read_factors` (one thread for each strip) and of `kernels.ring_lift` with
the flap term of `step.collocation_onset` (one thread for each ring). fp32.

The lines of the viscous fit are flat arrays (`lift.LiftTables`): node r of table t is at
`t * res + r`. A flap efficiency that is not a number (a table with one flap node) and the
potential flap efficiency of a strip with no flap are flags on the device (`table_flap`,
`strip_flapped`), not NaN values.
"""

import warp as wp

from hydrosandbox.solver.device._geometry_kernels import body_onset, gust_velocity

EDGE = wp.constant(1.0e-9)
"""`lift_tables._EDGE`: a position on the end of the axis is inside it."""


@wp.func
def table_line(
    t: int,
    log_re: wp.float32,
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    a_v: wp.array(dtype=wp.float32),
    alpha_0v: wp.array(dtype=wp.float32),
    tau_v: wp.array(dtype=wp.float32),
    res: int,
) -> wp.vec4:
    """The viscous line of table t at `log_re`: `(a_v, alpha_0v, tau_v, outside)`, each linear
    in `x = (log_re - log_re0) / dlog_re` clamped to the axis (`drag_tables.node_cell`; a count
    of 1 gives node 0), and `outside` 1 where `x` is outside the axis by more than `EDGE`."""
    n = n_re[t]
    x = (log_re - log_re0[t]) / dlog_re[t]
    outside = wp.float32(0.0)
    if x < -EDGE or x > wp.float32(n - 1) + EDGE:
        outside = wp.float32(1.0)
    i0 = wp.int32(0)  # a dynamic variable: the branch changes it
    w = wp.float32(0.0)
    if n > 1:
        y = wp.clamp(x, wp.float32(0.0), wp.float32(n - 1))
        i0 = wp.min(int(wp.floor(y)), n - 2)
        w = y - wp.float32(i0)
    first = t * res + i0
    last = t * res + wp.min(i0 + 1, n - 1)
    return wp.vec4((1.0 - w) * a_v[first] + w * a_v[last],
                   (1.0 - w) * alpha_0v[first] + w * alpha_0v[last],
                   (1.0 - w) * tau_v[first] + w * tau_v[last],
                   outside)


@wp.kernel
def strip_factors(
    strip_point: wp.array(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    rotation_rate: wp.array(dtype=wp.mat33),
    position_rate: wp.array(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    gust: wp.array(dtype=wp.float32),
    strip_table: wp.array2d(dtype=wp.int32),
    strip_mix: wp.array(dtype=wp.float32),
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    a_v: wp.array(dtype=wp.float32),
    alpha_0v: wp.array(dtype=wp.float32),
    tau_v: wp.array(dtype=wp.float32),
    table_flap: wp.array(dtype=wp.int32),
    alpha_0p: wp.array(dtype=wp.float32),
    tau_p: wp.array(dtype=wp.float32),
    strip_flapped: wp.array(dtype=wp.int32),
    res: int,
    viscosity_m2s: float,
    scale: wp.array(dtype=wp.float32),
    flap_factor: wp.array(dtype=wp.float32),
    incidence_rad: wp.array(dtype=wp.float32),
    speed_ms: wp.array(dtype=wp.float32),
    clamped: wp.array(dtype=wp.int32),
):
    """One thread for each strip: `read_factors` at the speed of the strip onset of
    `_drag_kernels.strip_drag` (the same expression: the strip point moved by the group of its
    trailing-edge ring, `body_onset + gust - velocity` of the point from the joints), so the two
    engines read the factors at the Reynolds number of the drag read.

    For each of the two tables of the strip: `x = (log_re - log_re0) / dlog_re`, clamped to the
    axis, `a_v`, `alpha_0v` and `tau_v` linear in `x`; the clamp flag where `x` is outside the
    axis by more than `EDGE` and the table has a weight in the mix. Then the mix with
    `strip_mix`; a flap efficiency of a table with no flap takes the value of the other table
    (`lift_tables._mix_flap_efficiency`). `f_s = a_v / (2 pi)`, `f_d = tau_v / tau_p` (1 on a
    strip with no flap; NaN on a strip with a flap whose two tables have no flap, as the
    reference: the table match refuses that case at build), `incidence = alpha_0p - alpha_0v`.
    """
    s = wp.tid()
    ring = te_ring[s]
    g = ring_group[ring]
    base = strip_point[s]
    point = wp.mul(rotation[g], base) + position[g]
    velocity = wp.mul(rotation_rate[g], base) + position_rate[g]
    onset = body_onset(nu, point) + gust_velocity(gust, point) - velocity
    speed = wp.length(onset)
    chord = strip_chord_m[s]
    # The floor of `strip_drag`: log10 stays finite at |V| = 0 (the read clamps it to the axis).
    log_re = wp.float32(wp.log10(wp.max(speed * chord / viscosity_m2s, 1.0e-30)))
    mix = strip_mix[s]
    t0 = strip_table[s, 0]
    t1 = strip_table[s, 1]
    line_0 = table_line(t0, log_re, log_re0, dlog_re, n_re, a_v, alpha_0v, tau_v, res)
    line_1 = table_line(t1, log_re, log_re0, dlog_re, n_re, a_v, alpha_0v, tau_v, res)
    slope = (1.0 - mix) * line_0[0] + mix * line_1[0]
    zero_lift = (1.0 - mix) * line_0[1] + mix * line_1[1]
    factor = wp.float32(1.0)
    if strip_flapped[s] != 0:
        # The mix rule of `lift_tables._mix_flap_efficiency`.
        efficiency = wp.float32(wp.nan)
        if table_flap[t0] != 0 and table_flap[t1] != 0:
            efficiency = (1.0 - mix) * line_0[2] + mix * line_1[2]
        elif table_flap[t0] != 0:
            efficiency = line_0[2]
        elif table_flap[t1] != 0:
            efficiency = line_1[2]
        factor = efficiency / tau_p[s]
    flag = wp.int32(0)
    if (line_0[3] != 0.0 and mix < 1.0) or (line_1[3] != 0.0 and mix > 0.0):
        flag = 1
    scale[s] = slope / (2.0 * wp.pi)
    flap_factor[s] = factor
    incidence_rad[s] = alpha_0p[s] - zero_lift
    speed_ms[s] = speed
    clamped[s] = flag


@wp.kernel
def ring_lift(
    ring_strip: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    ring_flap: wp.array(dtype=wp.int32),
    hinge_axis: wp.array(dtype=wp.vec3),
    rotation: wp.array(dtype=wp.mat33),
    flap: wp.array(dtype=wp.float32),
    flap_rate: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    gust: wp.array(dtype=wp.float32),
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    normals_kinematic: wp.array(dtype=wp.vec3),
    flap_arm_m: wp.array(dtype=wp.float32),
    point_velocity: wp.array(dtype=wp.vec3),
    strip_scale: wp.array(dtype=wp.float32),
    strip_flap_factor: wp.array(dtype=wp.float32),
    strip_incidence_rad: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    lift_normals: wp.array(dtype=wp.vec3),
    scale: wp.array(dtype=wp.float32),
    incidence_rad: wp.array(dtype=wp.float32),
    speed_ms: wp.array(dtype=wp.float32),
    onset: wp.array(dtype=wp.vec3),
):
    """One thread for each ring, after `strip_factors`: `kernels.ring_lift` and the flap term
    of `step.collocation_onset` with a `RingLift`.

    A ring behind a hinge: its normal (`normals`, moved by its group) turned by `f_d * delta`
    about the moved hinge axis (`rotation[g] hinge_axis`), by the Rodrigues rule of
    `_geometry_kernels.ring_geometry`. A ring with no flap keeps `normals_kinematic`. The
    values of its strip: the scale, the added incidence and the speed.

    The onset of the ring is made again, with the terms of `ring_geometry` in the same order:
    `body_onset + gust - point_velocity + (f_d * flap_rate * arm) * n`, with the turned normal
    `n`. So the flap rate turns with the flap (design 6.2: one effective angle in time). The
    onset is written again (not changed by a difference) so that the round-off of the term of
    `ring_geometry` does not stay in it."""
    r = wp.tid()
    s = ring_strip[r]
    f = ring_flap[r]
    row = f
    if f < 0:
        row = hinge_axis.shape[0] - 1
    factor = strip_flap_factor[s]
    kinematic = normals_kinematic[r]
    if f >= 0:
        normal = normals[r]
        axis = wp.mul(rotation[ring_group[r]], hinge_axis[row])
        beta = factor * flap[row]
        cos_beta = wp.cos(beta)
        kinematic = (normal * cos_beta + wp.cross(axis, normal) * wp.sin(beta)
                     + axis * (wp.dot(axis, normal) * (1.0 - cos_beta)))
    point = collocation[r]
    lift_normals[r] = kinematic
    scale[r] = strip_scale[s]
    incidence_rad[r] = strip_incidence_rad[s]
    speed_ms[r] = strip_speed_ms[s]
    onset[r] = (body_onset(nu, point) + gust_velocity(gust, point) - point_velocity[r]
                + (factor * flap_rate[row] * flap_arm_m[r]) * kinematic)
