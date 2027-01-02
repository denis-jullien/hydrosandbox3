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

from hydrosandbox.solver import stall_delay
from hydrosandbox.solver.device._geometry_kernels import body_onset, gust_velocity
from hydrosandbox.solver.stall_delay import (
    ANGLE_LAG,
    END_BAND,
    INCIDENCE,
    RAISE_RAD,
    RATE,
    RATE_LIMIT,
    RATE_SUPPRESSION,
    SEPARATION,
    SEPARATION_LAG,
    SLOW_RATE,
    STALLED,
    STARTED,
    STILL_RATE,
)

RETURN_0_RAD, RETURN_1_RAD = stall_delay.RETURN_RAD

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


def _make_strip_factors(SEA: bool):
    """`strip_factors` (`SEA` False) or `strip_factors_sea` (True): one source, two kernels, each
    in a module of its own (`module="unique"`). The sea term is under `wp.static(SEA)`, so the
    kernel with no sea has the code of the kernel before the sea and keeps its bits (measured,
    `spike/kernel_bits_results.txt` of plan 2026-12-12-sea-engines: a run-time `if` around the
    term changed stored results). The two kernels have the same arguments (one signature for
    the source); `name` keeps the key of the kernel with no sea."""

    @wp.kernel(module="unique", name="strip_factors_sea" if SEA else "strip_factors")
    def strip_factors(
        strip_point: wp.array(dtype=wp.vec3),
        sea_strip: wp.array(dtype=wp.vec3),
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

        `strip_factors_sea` only: the onset also has the water velocity of the sea at the strip
        point, `sea_strip[s]` (`_sea_kernels.sea_step`; `reference.step._onset_at`, `walree1999`
        section 4.3). `strip_factors` does not read `sea_strip`.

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
        if wp.static(SEA):
            onset = onset + sea_strip[s]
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

    return strip_factors


strip_factors = _make_strip_factors(False)
strip_factors_sea = _make_strip_factors(True)


def _make_ring_lift(SEA: bool):
    """`ring_lift` (`SEA` False) or `ring_lift_sea` (True): one source, two kernels, each in a
    module of its own (`module="unique"`). The sea term is under `wp.static(SEA)`, so the kernel
    with no sea has the code of the kernel before the sea and keeps its bits (measured,
    `spike/kernel_bits_results.txt` of plan 2026-12-12-sea-engines: a run-time `if` around the
    term changed stored results). The two kernels have the same arguments (one signature for
    the source); `name` keeps the key of the kernel with no sea."""

    @wp.kernel(module="unique", name="ring_lift_sea" if SEA else "ring_lift")
    def ring_lift(
        sea_ring: wp.array(dtype=wp.vec3),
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
        `ring_geometry` does not stay in it.

        `ring_lift_sea` only: the onset that is written again also has the water velocity of the
        sea at the collocation point, `sea_ring[r]` (`sea.launch_sea_step` added it to the
        onset of `ring_geometry`, which this kernel does not read). `ring_lift` does not read
        `sea_ring`."""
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
        if wp.static(SEA):
            onset[r] = onset[r] + sea_ring[r]

    return ring_lift


ring_lift = _make_ring_lift(False)
ring_lift_sea = _make_ring_lift(True)


@wp.func
def table_cl(
    t: int,
    alpha: wp.float32,
    log_re: wp.float32,
    angle: wp.float32,
    alpha0: wp.array(dtype=wp.float32),
    dalpha: wp.array(dtype=wp.float32),
    n_alpha: wp.array(dtype=wp.int32),
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
    cl: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
    alphas: int,
) -> wp.float32:
    """The lift coefficient of table t at the incidence `alpha`, `log_re` and the flap angle
    `angle`: the rule of `lift_tables.read_cl` (each node position clipped to its axis, then
    trilinear; the sum in the order of `lift_tables._trilinear`: flap, then Reynolds, then
    incidence). Cell `(t, f, r, a)` is at `((t * flaps + f) * res + r) * alphas + a` in
    `cl`."""
    count_a = n_alpha[t]
    count_r = n_re[t]
    count_f = n_flap[t]
    x = wp.clamp((alpha - alpha0[t]) / dalpha[t], wp.float32(0.0), wp.float32(count_a - 1))
    y = wp.clamp((log_re - log_re0[t]) / dlog_re[t], wp.float32(0.0), wp.float32(count_r - 1))
    z = wp.clamp((angle - flap0[t]) / dflap[t], wp.float32(0.0), wp.float32(count_f - 1))
    # The cell of `drag_tables.node_cell` on each axis: a count of 1 gives node 0, weight 0.
    a0 = wp.int32(0)  # dynamic variables: the branches change them
    wa = wp.float32(0.0)
    if count_a > 1:
        a0 = wp.min(int(wp.floor(x)), count_a - 2)
        wa = x - wp.float32(a0)
    r0 = wp.int32(0)
    wr = wp.float32(0.0)
    if count_r > 1:
        r0 = wp.min(int(wp.floor(y)), count_r - 2)
        wr = y - wp.float32(r0)
    f0 = wp.int32(0)
    wf = wp.float32(0.0)
    if count_f > 1:
        f0 = wp.min(int(wp.floor(z)), count_f - 2)
        wf = z - wp.float32(f0)
    value = wp.float32(0.0)
    for corner in range(8):
        f = f0
        weight_f = wp.float32(1.0) - wf
        if corner >= 4:
            f = wp.min(f0 + 1, count_f - 1)
            weight_f = wf
        r = r0
        weight_r = wp.float32(1.0) - wr
        if (corner // 2) % 2 == 1:
            r = wp.min(r0 + 1, count_r - 1)
            weight_r = wr
        a = a0
        weight_a = wp.float32(1.0) - wa
        if corner % 2 == 1:
            a = wp.min(a0 + 1, count_a - 1)
            weight_a = wa
        value += weight_f * weight_r * weight_a * cl[((t * flaps + f) * res + r) * alphas + a]
    return value


@wp.func
def flap_past(
    t: int,
    angle: wp.float32,
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
) -> wp.float32:
    """The flap angle past the flap axis of table t, `delta - delta_c` (rad): the twin of
    `lift_tables.flap_past_axis` (`(z - clip(z)) dflap` with the node position `z` of the read
    of `table_cl`, so exactly 0 inside the axis; 0 for a table with one flap node)."""
    count = n_flap[t]
    past = wp.float32(0.0)
    if count > 1:
        z = (angle - flap0[t]) / dflap[t]
        past = (z - wp.clamp(z, wp.float32(0.0), wp.float32(count - 1))) * dflap[t]
    return past


@wp.func
def table_limit(
    t: int,
    side: int,
    log_re: wp.float32,
    angle: wp.float32,
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
    attached: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
) -> wp.float32:
    """The limit incidence `side` (0 low, 1 high; 2 the zero-lift angle) of table t at `log_re` and
    the flap angle `angle`: the node values of `StripLift.attached_rad` and `zero_rad` as
    `lift_tables._node_read` reads them (each node position clipped to its axis, bilinear, the sum
    in the order flap, then Reynolds). Cell `(t, f, r, side)` is at
    `((t * flaps + f) * res + r) * 3 + side` in `attached`."""
    count_r = n_re[t]
    count_f = n_flap[t]
    y = wp.clamp((log_re - log_re0[t]) / dlog_re[t], wp.float32(0.0), wp.float32(count_r - 1))
    z = wp.clamp((angle - flap0[t]) / dflap[t], wp.float32(0.0), wp.float32(count_f - 1))
    r0 = wp.int32(0)  # dynamic variables: the branches change them
    wr = wp.float32(0.0)
    if count_r > 1:
        r0 = wp.min(int(wp.floor(y)), count_r - 2)
        wr = y - wp.float32(r0)
    f0 = wp.int32(0)
    wf = wp.float32(0.0)
    if count_f > 1:
        f0 = wp.min(int(wp.floor(z)), count_f - 2)
        wf = z - wp.float32(f0)
    value = wp.float32(0.0)
    for corner in range(4):
        f = f0
        weight_f = wp.float32(1.0) - wf
        if corner >= 2:
            f = wp.min(f0 + 1, count_f - 1)
            weight_f = wf
        r = r0
        weight_r = wp.float32(1.0) - wr
        if corner % 2 == 1:
            r = wp.min(r0 + 1, count_r - 1)
            weight_r = wr
        value += weight_f * weight_r * attached[((t * flaps + f) * res + r) * 3 + side]
    return value


@wp.kernel
def advance_delay(
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    strip_flap: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    nu: wp.array(dtype=wp.float32),
    rotation: wp.array(dtype=wp.mat33),
    rotation_rate: wp.array(dtype=wp.mat33),
    flap: wp.array(dtype=wp.float32),
    flap_rate: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    gamma: wp.array(dtype=wp.float32),
    strip_scale: wp.array(dtype=wp.float32),
    strip_flap_factor: wp.array(dtype=wp.float32),
    strip_incidence_rad: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    strip_table: wp.array2d(dtype=wp.int32),
    strip_mix: wp.array(dtype=wp.float32),
    alpha_0p: wp.array(dtype=wp.float32),
    tau_p: wp.array(dtype=wp.float32),
    strip_flapped: wp.array(dtype=wp.int32),
    alpha0: wp.array(dtype=wp.float32),
    dalpha: wp.array(dtype=wp.float32),
    n_alpha: wp.array(dtype=wp.int32),
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
    attached: wp.array(dtype=wp.float32),
    separation: wp.array(dtype=wp.float32),
    chord_axis: wp.array(dtype=wp.vec3),
    normal_axis: wp.array(dtype=wp.vec3),
    panel: wp.array(dtype=wp.int32),
    panel_turn: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
    alphas: int,
    viscosity_m2s: float,
    strip_wet: wp.array(dtype=wp.float32),
    incidence: wp.array(dtype=wp.float32),
    state: wp.array2d(dtype=wp.float32),
    delay: wp.array2d(dtype=wp.float32),
):
    """One thread for each strip, after the first solve of a march step and before the passes of
    part B: the state of the stall delay of this step, the twin of `lift_tables.advance_delay`,
    `lift_tables.strip_pitch_rate` and `stall_delay.advance` (the equations and their sources are
    there). `state` (S, 6): that of the last valid step. A dry strip gets zeros."""
    s = wp.tid()
    if strip_wet[s] == 0.0:
        for column in range(6):
            delay[s, column] = wp.float32(0.0)
        return
    speed = strip_speed_ms[s]
    chord = strip_chord_m[s]
    row = strip_flap[s]
    if row < 0:
        row = flap.shape[0] - 1
    angle = flap[row]
    slope = 2.0 * wp.pi * strip_scale[s]
    tau_delta = wp.float32(0.0)
    if strip_flapped[s] != 0:
        tau_delta = strip_flap_factor[s] * tau_p[s] * angle
    cl_l = wp.float32(0.0)
    share = wp.float32(0.0)
    ds = wp.float32(0.0)
    if speed > 0.0:
        cl_l = 2.0 * gamma[te_ring[s]] / (speed * chord)
        g = ring_group[te_ring[s]]
        normal = wp.mul(rotation[g], normal_axis[s])
        turn = (wp.cross(wp.vec3(nu[3], nu[4], nu[5]), normal)
                + wp.mul(rotation_rate[g], normal_axis[s]))
        rate = wp.dot(turn, wp.mul(rotation[g], chord_axis[s]))
        if panel[s] >= 0:
            rate = rate + panel_turn[s] * flap_rate[panel[s]]
        share = wp.abs(0.5 * rate * chord / speed) / RATE_LIMIT
        ds = 2.0 * speed * scalars[0] / chord
    alpha_e = cl_l / slope + (alpha_0p[s] - strip_incidence_rad[s]) - tau_delta - incidence[s]
    log_re = wp.float32(wp.log10(wp.max(speed * chord / viscosity_m2s, 1.0e-30)))
    mix = strip_mix[s]
    t0 = strip_table[s, 0]
    t1 = strip_table[s, 1]
    zero = ((1.0 - mix) * table_limit(t0, 2, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap,
                                      n_flap, attached, flaps, res)
            + mix * table_limit(t1, 2, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap, n_flap,
                                attached, flaps, res))
    x = alpha_e - zero
    old = state[s, INCIDENCE]
    lagged = x + (old - x) * wp.exp(-ds / ANGLE_LAG)
    capped = wp.min(share, 1.0)
    slow = capped + (state[s, SLOW_RATE] - capped) * wp.exp(-ds / (3.0 * ANGLE_LAG))
    quick = capped + (state[s, RATE] - capped) * wp.exp(
        -ds * (4.0 - RATE_SUPPRESSION * slow * slow) / ANGLE_LAG)
    side = wp.float32(1.0)
    end = 1
    if lagged < 0.0:
        side = wp.float32(-1.0)
        end = 0
    size = wp.abs(lagged)
    move = wp.float32(0.0)
    if ds > 0.0:
        move = wp.clamp((size - wp.abs(old)) / ds / STILL_RATE, -1.0, 1.0)
    limit = ((1.0 - mix) * table_limit(t0, end, log_re, angle, log_re0, dlog_re, n_re, flap0,
                                       dflap, n_flap, attached, flaps, res)
             + mix * table_limit(t1, end, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap,
                                 n_flap, attached, flaps, res))
    raised = quick
    if share >= 1.0:
        raised = wp.float32(1.0)
    past = size >= side * (limit - zero) + RAISE_RAD * raised
    stalled = past or (state[s, STALLED] != 0.0 and lagged * old >= 0.0)
    back = wp.float32(0.0)
    if stalled:
        back = RETURN_0_RAD + RETURN_1_RAD * share
    at = wp.max(size - RAISE_RAD * quick * wp.max(move, 0.0) + back * wp.max(-move, 0.0), 0.0)
    # The four angles at which the steady separation is read: the target, this step with the lag,
    # the same on the way down, and the incidence of the strip (the first step).
    angles = wp.vec4(zero + side * at, zero + side * size, zero + side * (size + back), alpha_e)
    found = wp.vec4(0.0, 0.0, 0.0, 0.0)
    for i in range(4):
        found[i] = ((1.0 - mix) * table_cl(t0, angles[i], log_re, angle, alpha0, dalpha, n_alpha,
                                           log_re0, dlog_re, n_re, flap0, dflap, n_flap,
                                           separation, flaps, res, alphas)
                    + mix * table_cl(t1, angles[i], log_re, angle, alpha0, dalpha, n_alpha,
                                     log_re0, dlog_re, n_re, flap0, dflap, n_flap, separation,
                                     flaps, res, alphas))
    if state[s, STARTED] == 0.0:
        delay[s, INCIDENCE] = x
        delay[s, SEPARATION] = found[3]
        delay[s, SLOW_RATE] = wp.float32(0.0)
        delay[s, RATE] = wp.float32(0.0)
        delay[s, STALLED] = wp.float32(0.0)
        delay[s, STARTED] = wp.float32(1.0)
        return
    lag = SEPARATION_LAG
    if stalled and move < 0.0:
        lag = SEPARATION_LAG * (1.0 + wp.pow(wp.max(slow, 1.0e-4), -0.25) - wp.pow(capped, 0.25))
    delay[s, INCIDENCE] = lagged
    delay[s, SEPARATION] = found[0] + (state[s, SEPARATION] - found[0]) * wp.exp(-ds / lag)
    delay[s, SLOW_RATE] = slow
    delay[s, RATE] = quick
    kept = wp.float32(0.0)
    if stalled and (move >= 0.0 or past or wp.abs(found[2] - found[1]) >= END_BAND):
        kept = wp.float32(1.0)
    delay[s, STALLED] = kept
    delay[s, STARTED] = wp.float32(1.0)


@wp.kernel
def coupling_pass(
    te_ring: wp.array(dtype=wp.int32),
    strip_flap: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    flap: wp.array(dtype=wp.float32),
    gamma: wp.array(dtype=wp.float32),
    strip_scale: wp.array(dtype=wp.float32),
    strip_flap_factor: wp.array(dtype=wp.float32),
    strip_incidence_rad: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    strip_table: wp.array2d(dtype=wp.int32),
    strip_mix: wp.array(dtype=wp.float32),
    alpha_0p: wp.array(dtype=wp.float32),
    tau_p: wp.array(dtype=wp.float32),
    strip_flapped: wp.array(dtype=wp.int32),
    alpha0: wp.array(dtype=wp.float32),
    dalpha: wp.array(dtype=wp.float32),
    n_alpha: wp.array(dtype=wp.int32),
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
    cl: wp.array(dtype=wp.float32),
    cd: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
    alphas: int,
    viscosity_m2s: float,
    relaxation: float,
    apply: int,
    strip_wet: wp.array(dtype=wp.float32),
    attached: wp.array(dtype=wp.float32),
    separation: wp.array(dtype=wp.float32),
    gain: wp.array(dtype=wp.float32),
    delay: wp.array2d(dtype=wp.float32),
    delayed: int,
    incidence: wp.array(dtype=wp.float32),
    d_alpha: wp.array(dtype=wp.float32),
    difference: wp.array(dtype=wp.float32),
    effective: wp.array(dtype=wp.float32),
    strip_cd: wp.array(dtype=wp.float32),
):
    """One thread for each strip, after `strip_factors`: one pass of part B, the twin of
    `lift_tables.coupling_pass` (and of `effective_incidence`, ruling R14 of the
    lift-corrections plan).

    `cl_l = 2 Gamma / (|V| c)` with `Gamma` of the trailing-edge ring and the strip speed of
    `strip_factors` (the expression of `_drag_kernels.strip_drag`; 0 when `|V|` is 0). With the
    part-A values of the strip: `a_v = 2 pi f_s`, `alpha_0v = alpha_0p - incidence of part A`,
    `tau_v delta = f_d tau_p delta` (0 on a strip with no flap; the flap angle as `strip_drag`
    reads it), `alpha_e = cl_l / a_v + alpha_0v - tau_v delta - D` with `D = incidence[s]`.
    `cl_t` is the read of the two tables of the strip mixed by `strip_mix` (`table_cl`), at the
    `log_re` of `strip_factors`. Past the flap axis of a table (`flap_past` not 0) `cl_t` gets
    `a_v tau_v (delta - delta_c)` of each table, mixed by `strip_mix` (ruling R22 of the
    lift-corrections plan; the rule and its source are at `lift_tables.flap_past_axis`).
    `difference = cl_t - cl_l`, `d_alpha = relaxation *
    difference / a_v`. With `apply` 1 the thread adds `d_alpha` to `incidence[s]` (it reads `D`
    first); with 0 it changes no incidence (the pass of the residual). `effective[s]` gets
    `alpha_e` (the pass of the residual gives the `alpha_e` of the stall test, `coupling_stall`).
    With `apply` 0, `strip_cd[s]` gets the section drag coefficient at `alpha_e`, the read of `cd`
    with the rule of `table_cl` (`lift_tables.part_b_drag`, with its rule past the flap axis);
    `drag.launch_drag` takes it.

    With `delayed` 1 the lift gets `stall_delay.lift_change` and the drag `stall_delay.drag_change`
    with the state `delay` (S, 6) of this step (`advance_delay`); with 0 (a captive case) not.

    `strip_wet` (S,): the wet fraction of each strip of the cut at the calm-water plane (all 1
    with no cut). A dry strip (0) gets a difference and a correction of 0 (`reference.step.step`:
    it has no section in the water; no source)."""
    s = wp.tid()
    speed = strip_speed_ms[s]
    chord = strip_chord_m[s]
    cl_l = wp.float32(0.0)
    if speed > 0.0:
        cl_l = 2.0 * gamma[te_ring[s]] / (speed * chord)
    f = strip_flap[s]
    row = f
    if f < 0:
        row = flap.shape[0] - 1
    angle = flap[row]
    slope = 2.0 * wp.pi * strip_scale[s]
    tau_delta = wp.float32(0.0)
    if strip_flapped[s] != 0:
        tau_delta = strip_flap_factor[s] * tau_p[s] * angle
    correction = incidence[s]
    alpha_e = cl_l / slope + (alpha_0p[s] - strip_incidence_rad[s]) - tau_delta - correction
    log_re = wp.float32(wp.log10(wp.max(speed * chord / viscosity_m2s, 1.0e-30)))
    mix = strip_mix[s]
    t0 = strip_table[s, 0]
    t1 = strip_table[s, 1]
    cl_0 = table_cl(t0, alpha_e, log_re, angle, alpha0, dalpha, n_alpha,
                    log_re0, dlog_re, n_re, flap0, dflap, n_flap, cl, flaps, res, alphas)
    cl_1 = table_cl(t1, alpha_e, log_re, angle, alpha0, dalpha, n_alpha,
                    log_re0, dlog_re, n_re, flap0, dflap, n_flap, cl, flaps, res, alphas)
    cl_t = (1.0 - mix) * cl_0 + mix * cl_1
    steady = wp.float32(0.0)
    if delayed != 0:
        steady = ((1.0 - mix) * table_cl(t0, alpha_e, log_re, angle, alpha0, dalpha, n_alpha,
                                         log_re0, dlog_re, n_re, flap0, dflap, n_flap, separation,
                                         flaps, res, alphas)
                  + mix * table_cl(t1, alpha_e, log_re, angle, alpha0, dalpha, n_alpha, log_re0,
                                   dlog_re, n_re, flap0, dflap, n_flap, separation, flaps, res,
                                   alphas))
        rise = ((1.0 - mix) * table_cl(t0, alpha_e, log_re, angle, alpha0, dalpha, n_alpha,
                                       log_re0, dlog_re, n_re, flap0, dflap, n_flap, gain, flaps,
                                       res, alphas)
                + mix * table_cl(t1, alpha_e, log_re, angle, alpha0, dalpha, n_alpha, log_re0,
                                 dlog_re, n_re, flap0, dflap, n_flap, gain, flaps, res, alphas))
        cl_t = cl_t + (delay[s, SEPARATION] - steady) * rise
    past_0 = flap_past(t0, angle, flap0, dflap, n_flap)
    past_1 = flap_past(t1, angle, flap0, dflap, n_flap)
    if past_0 != 0.0 or past_1 != 0.0:
        # The linear flap term of the fit past the axis: `a_v tau_v` of the strip, as `alpha_e`.
        flap_slope = wp.float32(0.0)
        if strip_flapped[s] != 0:
            flap_slope = slope * strip_flap_factor[s] * tau_p[s]
        cl_t = cl_t + flap_slope * ((1.0 - mix) * past_0 + mix * past_1)
    change = cl_t - cl_l
    step = relaxation * change / slope
    if strip_wet[s] == 0.0:
        change = wp.float32(0.0)
        step = wp.float32(0.0)
    difference[s] = change
    d_alpha[s] = step
    effective[s] = alpha_e
    if apply != 0:
        incidence[s] = correction + step
    else:
        # Past the flap axis the rest of the flap is an incidence `tau_v (delta - delta_c)`.
        tau_v = wp.float32(0.0)
        if strip_flapped[s] != 0:
            tau_v = strip_flap_factor[s] * tau_p[s]
        cd_0 = table_cl(t0, alpha_e + tau_v * past_0, log_re, angle, alpha0, dalpha, n_alpha,
                        log_re0, dlog_re, n_re, flap0, dflap, n_flap, cd, flaps, res, alphas)
        cd_1 = table_cl(t1, alpha_e + tau_v * past_1, log_re, angle, alpha0, dalpha, n_alpha,
                        log_re0, dlog_re, n_re, flap0, dflap, n_flap, cd, flaps, res, alphas)
        drag = (1.0 - mix) * cd_0 + mix * cd_1
        if delayed != 0:
            zero = ((1.0 - mix) * table_limit(t0, 2, log_re, angle, log_re0, dlog_re, n_re, flap0,
                                              dflap, n_flap, attached, flaps, res)
                    + mix * table_limit(t1, 2, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap,
                                        n_flap, attached, flaps, res))
            least = ((1.0 - mix) * table_cl(t0, zero, log_re, angle, alpha0, dalpha, n_alpha,
                                            log_re0, dlog_re, n_re, flap0, dflap, n_flap, cd,
                                            flaps, res, alphas)
                     + mix * table_cl(t1, zero, log_re, angle, alpha0, dalpha, n_alpha, log_re0,
                                      dlog_re, n_re, flap0, dflap, n_flap, cd, flaps, res,
                                      alphas))
            now = 0.5 * (1.0 - wp.sqrt(delay[s, SEPARATION]))
            then = 0.5 * (1.0 - wp.sqrt(steady))
            drag = drag + (drag - least) * (now * now - then * then)
        strip_cd[s] = drag


@wp.kernel
def coupling_stall(
    strip_flap: wp.array(dtype=wp.int32),
    strip_chord_m: wp.array(dtype=wp.float32),
    flap: wp.array(dtype=wp.float32),
    strip_speed_ms: wp.array(dtype=wp.float32),
    strip_table: wp.array2d(dtype=wp.int32),
    strip_mix: wp.array(dtype=wp.float32),
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_flap: wp.array(dtype=wp.int32),
    attached: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
    viscosity_m2s: float,
    effective: wp.array(dtype=wp.float32),
    low: wp.array(dtype=wp.float32),
    high: wp.array(dtype=wp.float32),
    past: wp.array(dtype=wp.float32),
):
    """One thread for each strip, after the pass of the residual (ruling R18 of the
    lift-corrections plan): the stall test of `sim.validity.DragCheck` with part B. The limits
    `low` and `high` of the two tables of the strip (`table_limit`) mixed by `strip_mix`, at the
    `log_re` of `strip_factors` and the flap angle of `strip_drag`; `past` 1 for a strip with a
    speed above 0 whose `alpha_e` (`effective`, of `coupling_pass`) is outside `(low, high)`,
    else 0. A strip at a limit within the fp32 resolution can have another flag than on the
    host in fp64."""
    s = wp.tid()
    speed = strip_speed_ms[s]
    chord = strip_chord_m[s]
    f = strip_flap[s]
    row = f
    if f < 0:
        row = flap.shape[0] - 1
    angle = flap[row]
    log_re = wp.float32(wp.log10(wp.max(speed * chord / viscosity_m2s, 1.0e-30)))
    mix = strip_mix[s]
    t0 = strip_table[s, 0]
    t1 = strip_table[s, 1]
    lower = (1.0 - mix) * table_limit(t0, 0, log_re, angle, log_re0, dlog_re, n_re, flap0,
                                      dflap, n_flap, attached, flaps, res) + mix * table_limit(
        t1, 0, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap, n_flap, attached, flaps, res)
    upper = (1.0 - mix) * table_limit(t0, 1, log_re, angle, log_re0, dlog_re, n_re, flap0,
                                      dflap, n_flap, attached, flaps, res) + mix * table_limit(
        t1, 1, log_re, angle, log_re0, dlog_re, n_re, flap0, dflap, n_flap, attached, flaps, res)
    alpha_e = effective[s]
    flag = wp.float32(0.0)
    if speed > 0.0 and (alpha_e > upper or alpha_e < lower):
        flag = wp.float32(1.0)
    low[s] = lower
    high[s] = upper
    past[s] = flag


@wp.kernel
def coupling_right(
    ring_strip: wp.array(dtype=wp.int32),
    scale: wp.array(dtype=wp.float32),
    speed_ms: wp.array(dtype=wp.float32),
    d_alpha: wp.array(dtype=wp.float32),
    right: wp.array(dtype=wp.float32),
):
    """One thread for each ring: the right side of the solve with the added incidence `d_alpha`
    of the strip of the ring, `right - scale * speed * d_alpha` (ruling R17 of the
    lift-corrections plan; the right side is linear in the added incidence)."""
    r = wp.tid()
    right[r] = right[r] - scale[r] * speed_ms[r] * d_alpha[ring_strip[r]]


@wp.kernel
def coupling_residual(
    difference: wp.array(dtype=wp.float32),
    residual: wp.array(dtype=wp.float32),
):
    """One thread: the residual of part B, the largest `|cl_t - cl_l|` of the strips in their
    order (0 with no strip; a value that is not a number stays)."""
    largest = wp.float32(0.0)
    for s in range(difference.shape[0]):
        value = difference[s]
        if value < 0.0:
            value = -value
        if wp.isnan(value) or value > largest:
            largest = value
    residual[0] = largest


@wp.kernel
def coupling_out(
    incidence: wp.array(dtype=wp.float32),
    effective: wp.array(dtype=wp.float32),
    low: wp.array(dtype=wp.float32),
    high: wp.array(dtype=wp.float32),
    past: wp.array(dtype=wp.float32),
    residual: wp.array(dtype=wp.float32),
    offset: int,
    out: wp.array(dtype=wp.float32),
):
    """One thread for each of `5 S + 1` values, into `out` from `out[offset]`: the summed
    corrections `D` (S,) of the step, then `alpha_e`, `low`, `high` and the flag `past` of the
    stall test (S, each, `coupling_stall`), then the residual."""
    i = wp.tid()
    strips = incidence.shape[0]
    at = offset + i  # pyright: ignore[reportOperatorIssue]
    block = i // strips  # pyright: ignore[reportOperatorIssue]
    s = i - block * strips  # pyright: ignore[reportOperatorIssue]
    if block == 0:
        out[at] = incidence[s]
    elif block == 1:
        out[at] = effective[s]
    elif block == 2:
        out[at] = low[s]
    elif block == 3:
        out[at] = high[s]
    elif block == 4:
        out[at] = past[s]
    else:
        out[at] = residual[0]
