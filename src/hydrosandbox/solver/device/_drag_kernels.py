# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `drag.py` holds the typed launch functions.
"""The Warp kernels of the section drag of the strips (`drag`): the twin of
`reference.drag.section_drag` with the strip onset of `step.step` (design 19.36, "The section
drag of a strip"), and the packed values of the drag with the sums of the parts. fp32.

The tables are flat arrays (`drag.DragTables`): cell `(t, f, r)` of table t is at
`(t * flaps + f) * res + r` in `cl_low` and `cl_high`, and its `CL_NODES` drag values start at
`CL_NODES` times that index in `cd`. `flap` (F + 1,) has a zero last value: a strip with no
flap (`strip_flap` -1) reads it.
"""

import warp as wp

from hydrosandbox.solver.device._geometry_kernels import body_onset, gust_velocity
from hydrosandbox.solver.drag_tables import CL_NODES

NODES = wp.constant(CL_NODES)


@wp.func
def table_drag(
    t: int,
    cl: wp.float32,
    log_re: wp.float32,
    flap: wp.float32,
    log_re0: wp.array(dtype=wp.float32),
    dlog_re: wp.array(dtype=wp.float32),
    flap0: wp.array(dtype=wp.float32),
    dflap: wp.array(dtype=wp.float32),
    n_re: wp.array(dtype=wp.int32),
    n_flap: wp.array(dtype=wp.int32),
    cl_low: wp.array(dtype=wp.float32),
    cl_high: wp.array(dtype=wp.float32),
    cd: wp.array(dtype=wp.float32),
    flaps: int,
    res: int,
) -> wp.float32:
    """The drag coefficient of table t at `cl`, `log_re` and `flap`: the rule of
    `drag_tables.read_drag` (a call of the plan `2026-11-27-force-balance`). `x` and `y` are
    clipped to the axes; at each of the four nodes around them `z = clip((cl - cl_low) /
    (cl_high - cl_low), 0, 1) (CL_NODES - 1)` and `cd` is linear in `z`; then bilinear in
    `(x, y)`. A count of 1 gives one node with the weight 1."""
    count_f = n_flap[t]
    count_r = n_re[t]
    x = wp.float32(0.0)
    if count_f > 1:
        x = wp.clamp((flap - flap0[t]) / dflap[t], wp.float32(0.0), wp.float32(count_f - 1))
    y = wp.float32(0.0)
    if count_r > 1:
        y = wp.clamp((log_re - log_re0[t]) / dlog_re[t], wp.float32(0.0),
                     wp.float32(count_r - 1))
    f0 = wp.int32(0)  # a dynamic variable: the branch changes it
    wf = wp.float32(0.0)
    if count_f > 1:
        f0 = wp.min(int(wp.floor(x)), count_f - 2)
        wf = x - wp.float32(f0)
    r0 = wp.int32(0)  # a dynamic variable: the branch changes it
    wr = wp.float32(0.0)
    if count_r > 1:
        r0 = wp.min(int(wp.floor(y)), count_r - 2)
        wr = y - wp.float32(r0)
    f1 = wp.min(f0 + 1, count_f - 1)
    r1 = wp.min(r0 + 1, count_r - 1)
    value = wp.float32(0.0)
    for corner in range(4):
        f = f0
        weight_f = 1.0 - wf
        if corner >= 2:
            f = f1
            weight_f = wf
        r = r0
        weight_r = 1.0 - wr
        if corner % 2 == 1:
            r = r1
            weight_r = wr
        cell = (t * flaps + f) * res + r
        low = cl_low[cell]
        span = cl_high[cell] - low
        fraction = wp.float32(0.0)
        if span > 0.0:
            fraction = (cl - low) / span
        z = wp.clamp(fraction, 0.0, 1.0) * wp.float32(NODES - 1)
        # A lift coefficient that is not a number casts `nan` to an index here. This is safe
        # on CUDA only, where the cast gives an index in bounds; `WarpEngine` refuses a CPU
        # device. Such a step has a fault: fault 1 (`find_fault`, a circulation that is not a
        # number) is set before this launch, or else the drag wrench is not finite and
        # `drag_out` sets fault 2; so the step gives no wrench. The host rule
        # (`drag_tables.read_branch`) gives a drag that is not a number there.
        j = wp.min(int(wp.floor(z)), NODES - 2)
        wz = z - wp.float32(j)
        first = cell * NODES + j
        node = cd[first] * (1.0 - wz) + cd[first + 1] * wz
        value += (weight_f * weight_r) * node
    return value


def _make_strip_drag(SEA: bool, GIVEN: bool):
    """`strip_drag` (`SEA` False) or `strip_drag_sea` (True): one source, two kernels, each in a
    module of its own (`module="unique"`). The sea term is under `wp.static(SEA)`, so the kernel
    with no sea has the code of the kernel before the sea and keeps its bits (measured,
    `spike/kernel_bits_results.txt` of plan 2026-12-12-sea-engines: a run-time `if` around the
    term changed stored results). The two kernels have the same arguments (one signature for
    the source); `name` keeps the key of the kernel with no sea.

    `GIVEN` (`strip_drag_given`, `strip_drag_given_sea`): the section drag coefficient is
    `given_cd` (part B, `_lift_kernels.coupling_pass`), and no table is read by the lift."""

    @wp.kernel(module="unique", name="strip_drag" + ("_given" if GIVEN else "")
               + ("_sea" if SEA else ""))
    def strip_drag(
        strip_point: wp.array(dtype=wp.vec3),
        sea_strip: wp.array(dtype=wp.vec3),
        te_ring: wp.array(dtype=wp.int32),
        ring_group: wp.array(dtype=wp.int32),
        strip_flap: wp.array(dtype=wp.int32),
        strip_chord_m: wp.array(dtype=wp.float32),
        strip_width_m: wp.array(dtype=wp.float32),
        rotation: wp.array(dtype=wp.mat33),
        position: wp.array(dtype=wp.vec3),
        rotation_rate: wp.array(dtype=wp.mat33),
        position_rate: wp.array(dtype=wp.vec3),
        nu: wp.array(dtype=wp.float32),
        gust: wp.array(dtype=wp.float32),
        flap: wp.array(dtype=wp.float32),
        gamma: wp.array(dtype=wp.float32),
        given_cd: wp.array(dtype=wp.float32),
        strip_table: wp.array2d(dtype=wp.int32),
        strip_mix: wp.array(dtype=wp.float32),
        log_re0: wp.array(dtype=wp.float32),
        dlog_re: wp.array(dtype=wp.float32),
        flap0: wp.array(dtype=wp.float32),
        dflap: wp.array(dtype=wp.float32),
        n_re: wp.array(dtype=wp.int32),
        n_flap: wp.array(dtype=wp.int32),
        cl_low: wp.array(dtype=wp.float32),
        cl_high: wp.array(dtype=wp.float32),
        cd: wp.array(dtype=wp.float32),
        flaps: int,
        res: int,
        viscosity_m2s: float,
        density_kgm3: float,
        drag: wp.array(dtype=wp.vec3),
        moment: wp.array(dtype=wp.vec3),
        strip_cl: wp.array(dtype=wp.float32),
        strip_speed: wp.array(dtype=wp.float32),
    ):
        """One thread for each strip: `reference.drag.section_drag` with the strip onset of
        `step.step`.

        The strip point `p` is `Layout.strip_point` moved by the group of the trailing-edge ring of
        the strip (`Layout.geometry`); its velocity from the joints is `rotation_rate x0 +
        position_rate` (`geometry` module docstring; 0 at a first step and in a captive case).
        `V = body_onset(p) + gust(p) - velocity` (the gust is off in a captive case), `|V|`,
        `Gamma = gamma[te_ring]`, `c_l = 2 Gamma / (|V| c)` (0 when `|V|` is 0), `c_d` of the two
        tables of the strip mixed by `strip_mix` (`read_strip_drag`, `log_re = log10(|V| c /
        viscosity)`), `dF = (1/2 rho |V| c w c_d) V` and `p x dF`.

        `strip_drag_sea` only: `V` also has the water velocity of the sea at the strip point,
        `sea_strip[s]` (`_sea_kernels.sea_step`; `reference.step._onset_at`, `walree1999` section
        4.3). `strip_drag` does not read `sea_strip`."""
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
        cl = wp.float32(0.0)
        if speed > 0.0:
            cl = 2.0 * gamma[ring] / (speed * chord)
        if wp.static(GIVEN):
            coefficient = given_cd[s]
        else:
            f = strip_flap[s]
            row = f
            if f < 0:
                row = flap.shape[0] - 1
            angle = flap[row]
            # A floor on the Reynolds number keeps log10 finite at |V| = 0 (the read clips it to the
            # axis, and the force is 0 there).
            log_re = wp.float32(wp.log10(wp.max(speed * chord / viscosity_m2s, 1.0e-30)))
            cd_0 = table_drag(strip_table[s, 0], cl, log_re, angle, log_re0, dlog_re, flap0, dflap,
                              n_re, n_flap, cl_low, cl_high, cd, flaps, res)
            cd_1 = table_drag(strip_table[s, 1], cl, log_re, angle, log_re0, dlog_re, flap0, dflap,
                              n_re, n_flap, cl_low, cl_high, cd, flaps, res)
            mix = strip_mix[s]
            coefficient = (1.0 - mix) * cd_0 + mix * cd_1
        force = (0.5 * density_kgm3 * speed * chord * strip_width_m[s] * coefficient) * onset
        drag[s] = force
        # The stubs of Warp 1.19 do not give `vec3` as a `Vector` of `cross`; the kernel compiles.
        moment[s] = wp.cross(point, force)  # pyright: ignore[reportArgumentType]
        strip_cl[s] = cl
        strip_speed[s] = speed

    return strip_drag


strip_drag = _make_strip_drag(False, False)
strip_drag_sea = _make_strip_drag(True, False)
strip_drag_given = _make_strip_drag(False, True)
strip_drag_given_sea = _make_strip_drag(True, True)


@wp.kernel
def drag_out(
    drag: wp.array(dtype=wp.vec3),
    moment: wp.array(dtype=wp.vec3),
    strip_cl: wp.array(dtype=wp.float32),
    strip_speed: wp.array(dtype=wp.float32),
    part_strip_start: wp.array(dtype=wp.int32),
    part_strip: wp.array(dtype=wp.int32),
    offset: int,
    fault: wp.array(dtype=wp.int32),
    out: wp.array(dtype=wp.float32),
):
    """One thread for each value of the drag in the packed output, from `out[offset]`: the
    strip drag (S, 3) by row, the part wrenches (parts, 6) by row, the lift coefficients (S,),
    the speeds (S,), the moments `p x dF` of the strips (S, 3) by row (`drag.DRAG_LAYOUT`).
    Value k of the wrench of part p is the sum of value k of `(dF, p x dF)` over the strips of
    p, in the order of `part_strip`. A wrench value that is not finite sets `fault[0]` to 2 (the
    loads) when it is 0 (`step.step`: the section drag is a load); an earlier fault stays."""
    i = wp.tid()
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    at = offset + i  # pyright: ignore[reportOperatorIssue]
    strips = drag.shape[0]
    wrench = (part_strip_start.shape[0] - 1) * 6
    if i < strips * 3:
        out[at] = drag[i // 3][i % 3]  # pyright: ignore[reportOperatorIssue]
    elif i < strips * 3 + wrench:
        j = i - strips * 3
        p = j // 6
        k = j % 6
        value = wp.float32(0.0)
        for n in range(part_strip_start[p], part_strip_start[p + 1]):
            s = part_strip[n]
            if k < 3:
                value += drag[s][k]
            else:
                value += moment[s][k - 3]
        out[at] = value
        if not wp.isfinite(value) and fault[0] == 0:
            fault[0] = 2
    elif i < strips * 4 + wrench:
        out[at] = strip_cl[i - strips * 3 - wrench]
    elif i < strips * 5 + wrench:
        out[at] = strip_speed[i - strips * 4 - wrench]
    else:
        j = i - strips * 5 - wrench
        out[at] = moment[j // 3][j % 3]
