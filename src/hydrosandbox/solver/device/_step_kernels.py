# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.float32)`), which the type
# check does not accept in an annotation. This rule is off in the kernel files of the device
# package only; `step.py` holds the typed launch functions.
"""The Warp kernels of the step graph (`step`): the rate of the circulation, the fault flags
(of the step and of the free wake), the hold of a step whose solve missed the band (with the
image), the packed output of a step and the commit of the state
(design 19.27, decisions 4 and 9; design 19.31, rule 8). fp32.

`scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the aft corners of
the layout (1.0) or of rule D (0.0) (`geometry.StepInputs`).
"""

import warp as wp

# The places of the values after the loads in the packed output (`step.OUTPUT_VALUES`).
RESIDUAL = wp.constant(0)
FAULT = wp.constant(1)
WAKE_FULL = wp.constant(2)
NO_WAKE = wp.constant(3)
SIGN_FLAG = wp.constant(4)

HOLD = wp.constant(4)
"""The value of the fault flag of a step that `hold_on_band` holds (not a fault of `FAULTS`):
the commit writes nothing, and `step.DeviceEngine.finish` runs the step again."""


@wp.kernel
def circulation_rate(
    gamma: wp.array(dtype=wp.float32),
    last_gamma: wp.array(dtype=wp.float32),
    scalars: wp.array(dtype=wp.float32),
    rate: wp.array(dtype=wp.float32),
):
    """One thread for each ring: `gamma_rate` of `step.step`, 0 at the first step, else
    `(gamma - last gamma) / dt_s` (a backward difference, `walree1999` eq. 4.69)."""
    i = wp.tid()
    value = wp.float32(0.0)
    if scalars[3] == 0.0:
        value = (gamma[i] - last_gamma[i]) / scalars[0]
    rate[i] = value


@wp.kernel
def find_fault(
    gamma: wp.array(dtype=wp.float32),
    strip_force: wp.array(dtype=wp.vec3),
    part_wrench: wp.array2d(dtype=wp.float32),
    fault: wp.array(dtype=wp.int32),
):
    """One thread: the fault of the step, in the order of `step.step`. `fault[0]` is 1 when a
    value of the circulation is not finite, else 2 when a value of the strip forces or of the
    part wrenches is not finite, else 0."""
    code = wp.int32(0)  # a dynamic variable: the loops change it
    for i in range(gamma.shape[0]):
        if not wp.isfinite(gamma[i]):
            code = 1
    if code == 0:
        for s in range(strip_force.shape[0]):
            if not wp.isfinite(strip_force[s]):
                code = 2
        for p in range(part_wrench.shape[0]):
            for k in range(6):
                if not wp.isfinite(part_wrench[p, k]):
                    code = 2
    fault[0] = code


@wp.kernel
def hold_on_band(
    residual: wp.array(dtype=wp.float32),
    gate: wp.array(dtype=wp.int32),
    band: wp.float64,
    fault: wp.array(dtype=wp.int32),
):
    """One thread, after the last launch that writes the fault flag and before the commit (only
    with the image, `step` module docstring): when `gate[0]` is 1 and the step has no fault, a
    finite residual of the solve above `band` sets `fault[0] = HOLD`, so the commit writes
    nothing. A residual that is not finite does not hold: the step keeps `RESIDUAL_LINE` (a new
    preconditioner does not make a NaN finite). The compare is in fp64 on the fp32 residual, as
    the host compare of `step.step_health`."""
    value = wp.float64(residual[0])
    if gate[0] != 0 and fault[0] == 0 and wp.isfinite(value) and value > band:
        fault[0] = HOLD


@wp.kernel
def clear_wake_flag(flag: wp.array(dtype=wp.int32)):
    """One thread: `flag[0] = 0`, before `find_wake_flag`."""
    flag[0] = 0


@wp.kernel
def find_wake_flag(
    corners: wp.array2d(dtype=wp.vec3),
    live: wp.array(dtype=wp.int32),
    lead: wp.array2d(dtype=wp.vec3),
    flag: wp.array(dtype=wp.int32),
):
    """One thread for each wake ring of the buffer (K * S) and one for each strip of `lead`
    (S, 2): the value check of the phase `wake_free` (design 19.31, rule 8). Thread `i < K * S`
    checks the four corners of ring i when its row is live (`i < live[0] * S`); a ring of a row
    that is not live checks nothing. Thread `K * S + s` checks `lead[s, 0]` and `lead[s, 1]`. A
    thread that finds a value that is not finite sets `flag[0]` to 1 (an atomic max: no race)."""
    i = wp.tid()
    strips = lead.shape[0]
    rings = corners.shape[0]
    bad = wp.int32(0)  # a dynamic variable: the loops change it
    if i < rings:
        if i < live[0] * strips:
            for k in range(4):
                if not wp.isfinite(corners[i, k]):
                    bad = 1
    else:
        s = i - rings
        for g in range(2):
            if not wp.isfinite(lead[s, g]):
                bad = 1
    if bad == 1:
        wp.atomic_max(flag, 0, 1)


@wp.kernel
def merge_wake_fault(flag: wp.array(dtype=wp.int32), fault: wp.array(dtype=wp.int32)):
    """One thread: the fault of the phase `wake_free` (`reference.step.not_a_number_line` of
    "the wake"). When `fault[0]` is 0 and `flag[0]` is set (`find_wake_flag`), `fault[0]` becomes
    3. An earlier fault stays."""
    if fault[0] == 0 and flag[0] != 0:
        fault[0] = 3


@wp.kernel
def pack(
    part_wrench: wp.array2d(dtype=wp.float32),
    strip_force: wp.array(dtype=wp.vec3),
    strip_moment: wp.array(dtype=wp.vec3),
    flap_moment: wp.array(dtype=wp.float32),
    residual: wp.array(dtype=wp.float32),
    fault: wp.array(dtype=wp.int32),
    wake_flags: wp.array(dtype=wp.int32),
    sign_flag: wp.array(dtype=wp.int32),
    flags: int,
    out: wp.array(dtype=wp.float32),
):
    """One thread for each value of the packed output of a step: the part wrenches (parts, 6)
    by row, the strip forces (S, 3) by row, the strip moments (S, 3) by row, then the values of
    the section drag (`drag.launch_drag` writes them; none with no section drag), then the
    moments of the F flaps (`loads.launch_flap_moments`) just before `out[flags]`, then from
    `out[flags]` the residual of the solve, the fault, the two wake flags and the sign flag of
    the patch (the integers are exact in fp32). With no section drag `flags` is `parts * 6 +
    S * 6 + F`."""
    i = wp.tid()
    wrench = part_wrench.shape[0] * 6
    strips = strip_force.shape[0] * 3
    flap_start = flags - flap_moment.shape[0]  # pyright: ignore[reportOperatorIssue]
    if i < wrench:
        # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
        out[i] = part_wrench[i // 6, i % 6]  # pyright: ignore[reportOperatorIssue]
    elif i < wrench + strips:
        j = i - wrench
        out[i] = strip_force[j // 3][j % 3]
    elif i < wrench + 2 * strips:
        j = i - wrench - strips
        out[i] = strip_moment[j // 3][j % 3]
    elif i >= flap_start and i < flags:  # pyright: ignore[reportOperatorIssue]
        out[i] = flap_moment[i - flap_start]  # pyright: ignore[reportOperatorIssue]
    elif i >= flags:  # pyright: ignore[reportOperatorIssue]
        k = i - flags  # pyright: ignore[reportOperatorIssue]
        value = wp.float32(0.0)
        if k == RESIDUAL:
            value = residual[0]
        elif k == FAULT:
            value = wp.float32(fault[0])
        elif k == WAKE_FULL:
            value = wp.float32(wake_flags[0])
        elif k == NO_WAKE:
            value = wp.float32(wake_flags[1])
        elif k == SIGN_FLAG:
            value = wp.float32(sign_flag[0])
        out[i] = value


@wp.kernel
def commit_incidence(
    fault: wp.array(dtype=wp.int32),
    incidence: wp.array(dtype=wp.float32),
    state_incidence: wp.array(dtype=wp.float32),
):
    """One thread for each strip: when `fault[0]` is 0, the summed corrections `D` of the step go
    into the state (section 6, rule 13)."""
    s = wp.tid()
    if fault[0] == 0:
        state_incidence[s] = incidence[s]


@wp.kernel
def commit_delay(
    fault: wp.array(dtype=wp.int32),
    delay: wp.array2d(dtype=wp.float32),
    state_delay: wp.array2d(dtype=wp.float32),
):
    """One thread for each value: when `fault[0]` is 0, the stall delay of the step goes into the
    state, as `commit_incidence`."""
    s, column = wp.tid()
    if fault[0] == 0:
        state_delay[s, column] = delay[s, column]


@wp.kernel
def commit(
    fault: wp.array(dtype=wp.int32),
    wake_corners: wp.array2d(dtype=wp.vec3),
    wake_gamma: wp.array(dtype=wp.float32),
    wake_core: wp.array(dtype=wp.vec4),
    wake_live: wp.array(dtype=wp.int32),
    gamma: wp.array(dtype=wp.float32),
    lead: wp.array2d(dtype=wp.vec3),
    corners: wp.array2d(dtype=wp.vec3),
    patch: wp.array2d(dtype=wp.vec3),
    state_wake_corners: wp.array2d(dtype=wp.vec3),
    state_wake_gamma: wp.array(dtype=wp.float32),
    state_wake_core: wp.array(dtype=wp.vec4),
    state_wake_live: wp.array(dtype=wp.int32),
    state_gamma: wp.array(dtype=wp.float32),
    state_lead: wp.array2d(dtype=wp.vec3),
    state_corners: wp.array2d(dtype=wp.vec3),
    state_patch: wp.array2d(dtype=wp.vec3),
):
    """One thread for each index up to the largest of the arrays: when `fault[0]` is 0, the
    values of the step go into the state (section 6, rule 13): the wake rows of the step (all K
    * S rings: corners, circulation, radii, and the live count), the circulation, the start
    corners, the ring corners with the aft corners, and the patch triangles. With a fault the
    state keeps its values."""
    i = wp.tid()
    if fault[0] != 0:
        return
    if i < wake_gamma.shape[0]:
        for k in range(4):
            state_wake_corners[i, k] = wake_corners[i, k]
        state_wake_gamma[i] = wake_gamma[i]
        state_wake_core[i] = wake_core[i]
    if i < gamma.shape[0]:
        state_gamma[i] = gamma[i]
        for k in range(4):
            state_corners[i, k] = corners[i, k]
    if i < lead.shape[0]:
        state_lead[i, 0] = lead[i, 0]
        state_lead[i, 1] = lead[i, 1]
    if i < patch.shape[0]:
        for k in range(4):
            state_patch[i, k] = patch[i, k]
    if i == 0:
        state_wake_live[0] = wake_live[0]
