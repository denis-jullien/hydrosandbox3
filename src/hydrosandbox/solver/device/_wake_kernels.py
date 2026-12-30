# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `wake.py` holds the typed launch functions. The stubs of Warp 1.19 do not type `wp.tid()`
# by its count: each `k, s = wp.tid()` has a line-level ignore.
"""The Warp kernels of the wake phase of the step (`wake`): the twins of the wake part of
`march_wake` (`wake_advance`, the shed, the cut), of `kernels.march_wake_core`, of
`kernels.straight_wake` and `straight_wake_core`, and of the last part of `right_side`
(design 19.27, decision 6). fp32.

The wake buffer has K rows of S rings; ring `k * S + s` is row k, strip s; row 0 is the newest.
`live[0]` is the count of live rows; a ring of a row that is not live has corners 0,
circulation 0 and radii 0 (ruling P1 of plan 2026-11-24-stage2b-warp-engine), so a kernel
that runs over all K * S rings gets no velocity from it.

`scalars`: `dt_s`, `te_fraction`, `time_s`, first step (1.0) or not (0.0), the aft corners of
the layout (1.0) or of rule D (0.0) (`geometry.StepInputs`).
"""

import warp as wp

from hydrosandbox.solver.device._geometry_kernels import body_onset


@wp.func
def advance(point: wp.vec3, nu: wp.array(dtype=wp.float32), dt_s: float) -> wp.vec3:
    """`wake_advance` for one point: the point moved by `dt_s` times the onset of the body."""
    return point + dt_s * body_onset(nu, point)


def _make_wake_shift(SEA: bool):
    """`wake_shift` (`SEA` False) or `wake_shift_sea` (True): one source, two kernels, each in a
    module of its own (`module="unique"`). The sea term is under `wp.static(SEA)`, so the kernel
    with no sea has the code of the kernel before the sea and keeps its bits (measured,
    `spike/kernel_bits_results.txt` of plan 2026-12-12-sea-engines: a run-time `if` around the
    term changed stored results).
    The two kernels have the same arguments (one signature for the source); `name` keeps the
    key of the kernel with no sea."""

    @wp.kernel(module="unique", name="wake_shift_sea" if SEA else "wake_shift")
    def wake_shift(
        sea_corner: wp.array2d(dtype=wp.vec3),
        sea_lead: wp.array2d(dtype=wp.vec3),
        state_corners: wp.array2d(dtype=wp.vec3),
        state_gamma: wp.array(dtype=wp.float32),
        state_live: wp.array(dtype=wp.int32),
        lead: wp.array2d(dtype=wp.vec3),
        last_lead: wp.array2d(dtype=wp.vec3),
        last_gamma: wp.array(dtype=wp.float32),
        te_ring: wp.array(dtype=wp.int32),
        nu: wp.array(dtype=wp.float32),
        scalars: wp.array(dtype=wp.float32),
        corners: wp.array2d(dtype=wp.vec3),
        gamma: wp.array(dtype=wp.float32),
        live: wp.array(dtype=wp.int32),
        flags: wp.array(dtype=wp.int32),
    ):
        """One thread for each ring (row k, strip s) of the output buffer: the live rows of the
        state moved by one step (`wake_advance`), one row aft when the step sheds a row, and the new
        row 0 (`march_wake`): corners `lead[s, 0]`, `lead[s, 1]`, then `last_lead[s, 1]` and
        `last_lead[s, 0]` moved, circulation `last_gamma[te_ring[s]]`. The step sheds a row when
        `nu[0] > 0` and it is not the first step. A ring with no source row gets zeros.

        `wake_shift_sea` only: each corner that `advance` moves also moves by `dt_s` times the
        water velocity of the sea at its place before the move (`walree1999` section 5.2, "Wake
        roll-up effect"; `reference.step.wake_advance` with a sea): `sea_corner` (K * S, 4) at
        the corners of the state (`state_corners`) and `sea_lead` (S, 2) at the start corners of
        the last step (`last_lead`), from `sea.launch_sea_step`. `wake_shift` does not read
        these two arrays.

        Thread (0, 0) writes the count of rows before the cut into `live[0]` (at most K) and
        `flags[0]`: 1 when the state had K live rows and the step shed a row (the oldest row went).
        """
        k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
        strips = lead.shape[0]
        rows = corners.shape[0] // strips
        dt_s = scalars[0]
        held = state_live[0]
        shed = 0
        if nu[0] > 0.0 and scalars[3] == 0.0:
            shed = 1
        c0 = wp.vec3(0.0)
        c1 = wp.vec3(0.0)
        c2 = wp.vec3(0.0)
        c3 = wp.vec3(0.0)
        value = 0.0
        if shed == 1 and k == 0:
            c0 = lead[s, 0]
            c1 = lead[s, 1]
            c2 = advance(last_lead[s, 1], nu, dt_s)
            c3 = advance(last_lead[s, 0], nu, dt_s)
            if wp.static(SEA):
                c2 = c2 + dt_s * sea_lead[s, 1]
                c3 = c3 + dt_s * sea_lead[s, 0]
            value = last_gamma[te_ring[s]]
        else:
            source = k - shed
            if source < held:
                old = source * strips + s
                c0 = advance(state_corners[old, 0], nu, dt_s)
                c1 = advance(state_corners[old, 1], nu, dt_s)
                c2 = advance(state_corners[old, 2], nu, dt_s)
                c3 = advance(state_corners[old, 3], nu, dt_s)
                if wp.static(SEA):
                    c0 = c0 + dt_s * sea_corner[old, 0]
                    c1 = c1 + dt_s * sea_corner[old, 1]
                    c2 = c2 + dt_s * sea_corner[old, 2]
                    c3 = c3 + dt_s * sea_corner[old, 3]
                value = state_gamma[old]
        ring = k * strips + s
        corners[ring, 0] = c0
        corners[ring, 1] = c1
        corners[ring, 2] = c2
        corners[ring, 3] = c3
        gamma[ring] = value
        if k == 0 and s == 0:
            count = held + shed
            full = 0
            if count > rows:
                count = rows
                full = 1
            live[0] = count
            flags[0] = full

    return wake_shift


wake_shift = _make_wake_shift(False)
wake_shift_sea = _make_wake_shift(True)


@wp.kernel
def row_distance(
    corners: wp.array2d(dtype=wp.vec3),
    te_nodes: wp.array2d(dtype=wp.vec3),
    live: wp.array(dtype=wp.int32),
    distance: wp.array(dtype=wp.float32),
):
    """One thread for each (row k, strip s) with k below `live[0]`: `distance[k]` becomes the
    smaller of it and the distance of the leading corners 0 and 1 of the ring to the
    trailing-edge nodes of its strip, sides 0 and 1 (`march_wake`). `distance` starts at plus
    infinity (`launch_wake`), so it ends as the smallest distance of the row: a smallest value
    does not depend on the order of the threads. A row at or past `live[0]` keeps plus infinity
    (not read)."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    if k < live[0]:
        ring = k * te_nodes.shape[0] + s
        near = wp.min(wp.length(corners[ring, 0] - te_nodes[s, 0]),
                      wp.length(corners[ring, 1] - te_nodes[s, 1]))
        wp.atomic_min(distance, k, near)


@wp.kernel
def live_rows(
    distance: wp.array(dtype=wp.float32),
    wake_length_m: float,
    live: wp.array(dtype=wp.int32),
    flags: wp.array(dtype=wp.int32),
    fraction: wp.array(dtype=wp.float32),
):
    """One thread: the cut of `march_wake`. The first row k below `live[0]` with `distance[k] >
    wake_length_m` is far; it and the rows behind it are not live, so `live[0]` becomes k. The
    rows are read in their order. `flags[1]`: 1 when there was a row and the cut leaves none
    (the text "no wake" of the reference). `fraction[0]`, the start of `cut_fraction`: 0.0, or
    1.0 when no row is live."""
    count = live[0]
    found = count
    for k in range(count):
        if distance[k] > wake_length_m:
            found = k
            break
    live[0] = found
    no_wake = 0
    if count > 0 and found == 0:
        no_wake = 1
    flags[1] = no_wake
    start = 0.0
    if found == 0:
        start = 1.0
    fraction[0] = start


@wp.kernel
def cut_fraction(
    corners: wp.array2d(dtype=wp.vec3),
    te_nodes: wp.array2d(dtype=wp.vec3),
    live: wp.array(dtype=wp.int32),
    wake_length_m: float,
    fraction: wp.array(dtype=wp.float32),
):
    """One thread for each (strip s, side g) of the last live row `live[0] - 1`: `fraction[0]`
    becomes the larger of it and the cut fraction `t` of the side (design 19.33,
    `step.cut_fraction`); it starts at 0.0, or at 1.0 when `live[0]` is 0 (`live_rows`). A largest
    value does not depend on the order of the threads. (Side 0: corners 0 and 3; side 1: corners
    1 and 2.) `p` is the leading node and `q` the aft
    node, each minus the trailing-edge node, `d = q - p`. The value is 1 when `|q| <= L`, 0
    when `|p| > L`, else the root of `|p + t d| = L` in the form with no cancellation for
    `b >= 0` (`b = 2 p . d`; with `b < 0` and `c = |p|^2 - L^2` near 0 the denominator cancels,
    and at `c = 0` the result is 0), limited to [0, 1]; 0 when the denominator is not above 0.
    The place of the cut inside a row, the nearest line and the one fraction have no source."""
    s, g = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    count = live[0]
    if count >= 1:
        ring = (count - 1) * te_nodes.shape[0] + s
        node = te_nodes[s, g]
        p = corners[ring, g] - node
        q = corners[ring, 3 - g] - node
        value = float(0.0)  # noqa: UP018  (Warp: a dynamic variable)
        if wp.length(q) <= wake_length_m:
            value = 1.0
        elif wp.length(p) <= wake_length_m:
            d = q - p
            a = wp.dot(d, d)
            b = 2.0 * wp.dot(p, d)
            c = wp.dot(p, p) - wake_length_m * wake_length_m
            denominator = b + wp.sqrt(wp.max(b * b - 4.0 * a * c, 0.0))
            if denominator > 0.0:
                value = wp.clamp(-2.0 * c / denominator, 0.0, 1.0)
        wp.atomic_max(fraction, 0, value)


@wp.kernel
def cut_row(
    strips: int,
    live: wp.array(dtype=wp.int32),
    fraction: wp.array(dtype=wp.float32),
    corners: wp.array2d(dtype=wp.vec3),
):
    """One thread for each strip (`strips`: S): the cut of the last live row (design 19.33,
    `step.cut_last_row`). When `live[0] >= 1` and `fraction[0] < 1.0`, the aft corners 3 and 2
    of ring `(live[0] - 1) * S + s` become `c0 + t * (c3 - c0)` and `c1 + t * (c2 - c1)`, with
    one `t` for the row. Else there is no write, so the row keeps its bits. The one fraction
    for the row has no source."""
    s = wp.tid()
    count = live[0]
    t = fraction[0]
    if count >= 1 and t < 1.0:
        ring = (count - 1) * strips + s
        corners[ring, 3] = corners[ring, 0] + t * (corners[ring, 3] - corners[ring, 0])
        corners[ring, 2] = corners[ring, 1] + t * (corners[ring, 2] - corners[ring, 1])


@wp.func
def width(corners: wp.array2d(dtype=wp.vec3), ring: int) -> float:
    """`kernels._width_and_length`: the width `|c1 - c0|` of a wake ring."""
    return wp.length(corners[ring, 1] - corners[ring, 0])


@wp.func
def length(corners: wp.array2d(dtype=wp.vec3), ring: int) -> float:
    """`kernels._width_and_length`: the length of a wake ring, the mean of `|c2 - c1|` and
    `|c3 - c0|`."""
    return 0.5 * (wp.length(corners[ring, 2] - corners[ring, 1])
                  + wp.length(corners[ring, 3] - corners[ring, 0]))


@wp.kernel
def wake_radii(
    strip_part: wp.array(dtype=wp.int32),
    factor: float,
    spanwise: int,
    live: wp.array(dtype=wp.int32),
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    core: wp.array(dtype=wp.vec4),
):
    """One thread for each ring (row k, strip s): its core radii (design 19.15, items 4 to 6),
    or zeros for its corners, circulation and radii when row k is not live (`live[0]`).

    The trailing segments 1 and 3 (`kernels._trailing_core`): `factor / 2` times the width of
    the ring, or the smaller of the widths of the two strips on the line when the two strips
    are of one part. With `spanwise` 1 (`kernels.march_wake_core`): segment 0 of row k > 0 gets
    `factor / 2` times the smaller length of rows k and k - 1 (row 0: 0); segment 2 of row k the
    smaller length of rows k and k + 1, the last live row its own length. With `spanwise` 0
    (`kernels.straight_wake_core`): segments 0 and 2 get 0."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    strips = strip_part.shape[0]
    count = live[0]
    ring = k * strips + s
    if k >= count:
        zero = wp.vec3(0.0)
        corners[ring, 0] = zero
        corners[ring, 1] = zero
        corners[ring, 2] = zero
        corners[ring, 3] = zero
        gamma[ring] = 0.0
        core[ring] = wp.vec4(0.0)
    else:
        half = 0.5 * factor
        own = width(corners, ring)
        # Warp 1.19 reads the second operand of `and` only when the first is true.
        next_width = own
        if s + 1 < strips and strip_part[s + 1] == strip_part[s]:
            next_width = wp.min(own, width(corners, ring + 1))
        last_width = own
        if s > 0 and strip_part[s - 1] == strip_part[s]:
            last_width = wp.min(own, width(corners, ring - 1))
        front = 0.0
        back = 0.0
        if spanwise == 1:
            along = length(corners, ring)
            if k > 0:
                front = half * wp.min(along, length(corners, ring - strips))
            back = half * along
            if k + 1 < count:
                back = half * wp.min(along, length(corners, ring + strips))
        core[ring] = wp.vec4(front, half * next_width, back, half * last_width)


@wp.kernel
def straight_row(
    lead: wp.array2d(dtype=wp.vec3),
    nu: wp.array(dtype=wp.float32),
    length_m: float,
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    live: wp.array(dtype=wp.int32),
    flags: wp.array(dtype=wp.int32),
):
    """One thread for each ring (row k, strip s): `kernels.straight_wake` in row 0, from the
    start corners `lead[s]` along the onset of the body velocity, `-nu[:3]` as a unit vector,
    over `length_m`: corners `lead[s, 0]`, `lead[s, 1]`, `lead[s, 1] + step`, `lead[s, 0] +
    step`. Zeros in the other rows; circulation 0 (the circulation of the row is that of the
    trailing-edge rings, known after the solve). Thread (0, 0): `live[0]` 1, the flags 0. A
    zero velocity gives a step of 0 (a ring of no length); the reference refuses it."""
    k, s = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    strips = lead.shape[0]
    ring = k * strips + s
    c0 = wp.vec3(0.0)
    c1 = wp.vec3(0.0)
    c2 = wp.vec3(0.0)
    c3 = wp.vec3(0.0)
    if k == 0:
        step = wp.normalize(-wp.vec3(nu[0], nu[1], nu[2])) * length_m
        c0 = lead[s, 0]
        c1 = lead[s, 1]
        c2 = c1 + step
        c3 = c0 + step
    corners[ring, 0] = c0
    corners[ring, 1] = c1
    corners[ring, 2] = c2
    corners[ring, 3] = c3
    gamma[ring] = 0.0
    if k == 0 and s == 0:
        live[0] = 1
        flags[0] = 0
        flags[1] = 0


@wp.kernel
def right(
    onset: wp.array(dtype=wp.vec3),
    normals_kinematic: wp.array(dtype=wp.vec3),
    scale: wp.array(dtype=wp.float32),
    incidence_rad: wp.array(dtype=wp.float32),
    speed_ms: wp.array(dtype=wp.float32),
    velocity: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    out: wp.array(dtype=wp.float32),
):
    """One thread for each collocation point: `right_side`, `-(scale * (onset .
    normals_kinematic + speed * incidence) + wake velocity . normals)` (`kernels.kinematic_normal`
    with a `RingLift`; with no part A the arrays of `lift.no_lift` give `-(onset .
    normals_kinematic + wake velocity . normals)`, bit for bit)."""
    i = wp.tid()
    kinematic = wp.dot(onset[i], normals_kinematic[i]) + speed_ms[i] * incidence_rad[i]
    out[i] = -(scale[i] * kinematic + wp.dot(velocity[i], normals[i]))
