# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `sea.py` holds the typed launch functions.
"""The Warp kernels of the sea velocity at points (sea design 6.4 and 7): the twin of the host
sum of the rows (`row_velocity` of the tests, `tests/sea_rows.py`), and the kernel of the one
launch of a step with a sea (`sea.launch_sea_step`). fp32.

`packed` (SEA_ROWS * ROW_VALUES + 1,) fp32 holds the harmonic rows of the step in the layout of
`sea.frame.ROW_VALUES`, then the count of the live rows as its last value (`sea.write_rows`).
`surface` (4,) fp32 is the pose slot of the step (`geometry.StepInputs.surface`).

This module has the default options of Warp (IEEE `cos`, `sin` and `exp`, no fast math): the
twin band of the sum needs their default accuracy.
"""

import warp as wp

from hydrosandbox.sea.frame import ROW_VALUES
from hydrosandbox.solver.device._surface_kernels import depth_of

ROW = wp.constant(ROW_VALUES)


@wp.func
def sea_velocity(packed: wp.array(dtype=wp.float32), surface: wp.array(dtype=wp.float32),
                 point: wp.vec3) -> wp.vec3:
    """The water velocity of the sea at a body point, in body axes: the sum over the live rows,
    in the order of the rows, of `exp(-decay h) (cosine cos(psi) + sine sin(psi))` with
    `psi = wave . point + phase` (walree1999 eq. 4.23 to 4.25, through the rows of
    `sea.frame.rows`). The decay depth `h` is `max(0, depth_of(surface, point))`: the depth
    below the plane, not less than 0 (sea design 5.3; at a point above the plane: designer, no
    source). The count of the live rows is the last value of `packed`."""
    count = wp.int32(packed[packed.shape[0] - 1])
    depth = wp.max(0.0, depth_of(surface, point))
    total = wp.vec3(0.0, 0.0, 0.0)
    for i in range(count):
        base = i * ROW
        wave = wp.vec3(packed[base], packed[base + 1], packed[base + 2])
        # The stubs of Warp 1.19: `dot` takes `vec3` here.
        psi = wp.dot(wave, point) + packed[base + 3]  # pyright: ignore[reportCallIssue, reportArgumentType]
        decay = wp.exp(-packed[base + 4] * depth)
        cosine = wp.vec3(packed[base + 5], packed[base + 6], packed[base + 7])
        sine = wp.vec3(packed[base + 8], packed[base + 9], packed[base + 10])
        total = total + decay * (wp.cos(psi) * cosine + wp.sin(psi) * sine)
    return total


@wp.kernel
def sea_points(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    points: wp.array(dtype=wp.vec3),
    out: wp.array(dtype=wp.vec3),
):
    """One thread for each point of a 1-D array: `out[i]` is the sea velocity at `points[i]`."""
    i = wp.tid()
    out[i] = sea_velocity(packed, surface, points[i])


@wp.kernel
def sea_points_2d(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    points: wp.array2d(dtype=wp.vec3),
    out: wp.array2d(dtype=wp.vec3),
):
    """One thread for each point of a 2-D array: `out[i, j]` is the sea velocity at
    `points[i, j]`."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    out[i, j] = sea_velocity(packed, surface, points[i, j])


@wp.kernel
def sea_step(
    packed: wp.array(dtype=wp.float32),
    surface: wp.array(dtype=wp.float32),
    collocation: wp.array(dtype=wp.vec3),
    seg_middle: wp.array(dtype=wp.vec3),
    strip_point: wp.array(dtype=wp.vec3),
    te_ring: wp.array(dtype=wp.int32),
    ring_group: wp.array(dtype=wp.int32),
    rotation: wp.array(dtype=wp.mat33),
    position: wp.array(dtype=wp.vec3),
    state_corners: wp.array2d(dtype=wp.vec3),
    state_live: wp.array(dtype=wp.int32),
    last_lead: wp.array2d(dtype=wp.vec3),
    onset: wp.array(dtype=wp.vec3),
    middle_onset: wp.array(dtype=wp.vec3),
    ring: wp.array(dtype=wp.vec3),
    middle: wp.array(dtype=wp.vec3),
    strip: wp.array(dtype=wp.vec3),
    corner: wp.array2d(dtype=wp.vec3),
    lead: wp.array2d(dtype=wp.vec3),
):
    """The sea velocity at each point of one step with a sea, one thread for each point. With R
    rings, M bound segments, S strips and K wake rows the launch has `R + M + S + 4 K S + 2 S`
    threads, and the index of a thread gives its point set, in this order:

    - R collocation points `collocation[r]`: the value goes into `ring[r]`, and `onset[r]`
      becomes `onset[r] + value`;
    - M segment middles `seg_middle[m]`: into `middle[m]`, and `middle_onset[m]` becomes
      `middle_onset[m] + value`. The two adds put the water velocity of the sea into an onset
      where the gust is added (`reference.step._onset_at`: `walree1999` section 4.3;
      `martin1967` eq. 15, 17a, 52);
    - S strip points: into `strip[s]`. The strip point is not in a buffer: it is made here as
      `_lift_kernels.strip_factors` and `_drag_kernels.strip_drag` make it,
      `rotation[g] * strip_point[s] + position[g]` with `g` the rigid group of the
      trailing-edge ring of the strip;
    - 4 K S wake corners of the state `state_corners[k S + s, c]`: into `corner[k S + s, c]`.
      A row that is not live (`k >= state_live[0]`) gets 0 with no sum:
      `_wake_kernels.wake_shift_sea`, the one reader of `corner`, reads the live rows only;
    - 2 S start corners of the last step `last_lead[s, c]`: into `lead[s, c]`.

    Each thread makes one sum `sea_velocity` over the rows in their order and writes only its
    own values (no atomic add), so the bits do not depend on the order of the threads.

    The wake corners and the start corners are the points before the move of the wake, but the
    rows have the frame and the time of this step (designer, first order in `dt`): the read is
    about `U dt` ahead of the corner at the end time of the move, a phase lead of `w_e dt` in
    the axes of the body (`w_e` the encounter frequency). The host does the same
    (`reference.step.wake_advance`, where the size and the cost are given)."""
    i = wp.tid()
    rings = collocation.shape[0]
    middles = seg_middle.shape[0]
    strips = strip_point.shape[0]
    corners = 4 * state_corners.shape[0]
    at_middle = i - rings
    at_strip = at_middle - middles
    at_corner = at_strip - strips
    at_lead = at_corner - corners
    # The index to point set dispatch is written two times (read the point here, write the
    # value below) so that `sea_velocity` has one call site: one inlined sum in the kernel. Do
    # not put a sum into each branch.
    point = wp.vec3(0.0, 0.0, 0.0)
    live = 1
    if at_middle < 0:
        point = collocation[i]
    elif at_strip < 0:
        point = seg_middle[at_middle]
    elif at_corner < 0:
        g = ring_group[te_ring[at_strip]]
        point = wp.mul(rotation[g], strip_point[at_strip]) + position[g]
    elif at_lead < 0:
        ring_of_wake = at_corner // 4
        if ring_of_wake < state_live[0] * strips:
            point = state_corners[ring_of_wake, at_corner - 4 * ring_of_wake]
        else:
            live = 0
    else:
        s = at_lead // 2
        point = last_lead[s, at_lead - 2 * s]
    value = wp.vec3(0.0, 0.0, 0.0)
    if live == 1:
        value = sea_velocity(packed, surface, point)
    if at_middle < 0:
        ring[i] = value
        onset[i] = onset[i] + value
    elif at_strip < 0:
        middle[at_middle] = value
        middle_onset[at_middle] = middle_onset[at_middle] + value
    elif at_corner < 0:
        strip[at_strip] = value
    elif at_lead < 0:
        ring_of_wake = at_corner // 4
        corner[ring_of_wake, at_corner - 4 * ring_of_wake] = value
    else:
        s = at_lead // 2
        lead[s, at_lead - 2 * s] = value
