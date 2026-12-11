# pyright: reportInvalidTypeForm=false
# A Warp kernel takes its array types as calls (`wp.array(dtype=wp.vec3)`), which the type check
# does not accept in an annotation. This rule is off in the kernel files of the device package
# only; `velocity.py` holds the typed launch functions.
"""The Warp kernels of the induced velocity: the twins of `kernels.segment_velocity`,
`ring_velocity`, `induced_velocity` and `assemble` (design 19.27). fp32, unit circulation for a
segment and a ring; the sign is that of the reference (the four segments of a ring run in the
corner order of `Layout.corners`).

The cut-off of the reference (`kernels.CUTOFF`: no velocity when the distance to the line over
the segment length is below 1e-12) is below the resolution of fp32. On the device a pair is on
the line when `|r1 x r2| <= CUTOFF_SINE |r1| |r2|`: the sine of the angle between the two vectors
from the ends of the segment to the point is below `CUTOFF_SINE` (design 19.27, decision 8; a
numerical guard with no source). The docstring of `CUTOFF_SINE` gives the measurement.

Fast math (V1, Denis 2026-12-11; study `~/claude-scratch/2026-12-10/fast-math/report.md`): this
module compiles with the Warp option `fast_math`, which gives NVRTC `--use_fast_math`. This
switches on flush to zero (FTZ) of fp32 denormals and the approximate fp32 division, reciprocal
and square root (`div.approx.ftz`, `rcp.approx.ftz`, `sqrt.approx.ftz` in the PTX). It does not
change fmad: the Warp option `fuse_fp` puts fmad on already. A `wp.func` takes the options of the
module of the kernel that calls it. So the junction, surface and captive kernels, which inline
`segment` and `ring`, stay IEEE. The scope is by kernel module: the influence
matrix (`velocity.launch_matrix`, also of the captive solve) is built in this module, so it is
fast math. The measured gain: S1 3.441 -> 3.041 ms (-0.400 ms, 21 times the
spread). The results stay in the band of design 19.40 item 3. One edge case changes: a point
less than about 1e-19 m from a segment end, with no core (its squared distance is a denormal in
fp32): 0 under FTZ; IEEE gives inf, NaN or a value near 1e18. This cannot occur at fp32 positions
near 1 m (numpy fp32 emulation; the device probe checked 1e-20 m). Controller ruling: this is
only a docstring line, with no test, because it is unreachable at craft scale.
"""

import warp as wp

wp.set_module_options({"fast_math": True})

CHUNKS = wp.constant(128)
"""The count of chunks of the rings in `velocity.launch_induced` (one thread for each point and
chunk). The fastest of 16, 32, 64 and 128 on the RTX 5060 Ti (plan 2026-11-24-stage2b-warp-engine,
task 2, ruling P8): p50 0.092 ms for 160 points and 1,920 wake rings (boat), 0.228 ms for 216
points and 8,000 rings (a full MiniPOC wake buffer); one thread for each point gave 2.59 ms and
10.9 ms."""

CUTOFF_SINE = wp.constant(6.6e-5)
"""The fp32 cut-off of decision 8: a pair with a sine of `|r1 x r2| / (|r1| |r2|)` at or below
this value gives no velocity. Numerical guard, no source.

The rule (rulings P7 and P9 of plan 2026-11-24-stage2b-warp-engine): the own segment of a load
point (the ring segments on which a bound segment lies) is left out by its index, not by this
value (`launch_induced`, `arrays.own_segments`): the fp32 sine of a middle on its own segment
is the round-off of its position, about 3.5 ulp(|x|) / L, and it is not bounded by the craft.
For the other pairs, the pairs are split by the foot of the point on the line of the segment.
With the foot between the two ends, the reference cuts off a pair on the line (a node of one
part on a line of another part, as a welded foot) and keeps the others, and this value
separates the two sets. With the foot on the extension of the segment, the velocity goes to 0
with the sine: the pairs at or below this value are cut off, and the reference keeps some of
them (an fp32 sine down to 0, collinear segments). Above this value `segment` uses a form with
no cancellation on the extension; the fp32 cross product of two near parallel vectors still has
a relative error of about 1e-7 / sine (1e-7 of 1 / (4 pi L) in value).

Measured on the seven craft and the two states of the device tests (tasks 2 and 4 of the
plan), with the sine in fp32 as this kernel computes it on the device positions, for the pairs
(collocation point, bound ring), (segment middle, bound ring), (both kinds of point, wake ring)
and (both kinds of point, patch triangle of the device form, the triangles with no area too),
the own pairs left out. The value is the geometric mean of the largest sine of a pair that the
reference cuts off (7.04e-6: a middle of the MiniPOC on the extension of a collinear bound
segment) and the smallest sine of a pair that it keeps with the foot between the ends (6.14e-4:
a middle of the front foil 4.2e-6 m from a chordwise line of the strut, boat), 6.58e-5, so a
factor 9.3 from each set. Foot between the ends: the cut pairs have a sine of 6.9e-7 at most for
the bound rings (a middle of the rudder on an elevator line, boat; the T shapes with a flat foil
0) and 3.7e-6 for the patch (a middle of a bound segment of the other part under a path piece
on the same line, MiniPOC); the kept pairs of the patch have a sine of 6.4e-3 at least. Foot on
the extension: the kept pairs that this value cuts off give 1.1e-6 of the largest output value
at most. Before task 4 the value was 9.0e-5 (with the own pairs in the cut set, 1.33e-5).

Validity: the guard protects the pairs that the reference cuts off between the ends and that are
not own pairs, and the extension pairs. A real pair is cut when its sine `d (1 / x1 + 1 / x2)`
(d: its distance to the line, x1 and x2: the distances of its foot to the ends) is below this
value: the welded foot of the boat at 4.2e-6 m from a segment of 0.32 m in place of 33 mm would
be cut; with the junction core the value lost is proportional to d."""

FOUR_PI = wp.constant(4.0 * 3.141592653589793)
"""4 pi, the factor of Biot-Savart."""


@wp.func
def segment(p: wp.vec3, a: wp.vec3, b: wp.vec3, core_m: float) -> wp.vec3:
    """`kernels.segment_velocity` for one point `p` and one segment `a -> b` of unit
    circulation: Biot-Savart (katz1991 Eq. 10.115), `(r1 x r2) r0 . (r1 / |r1| - r2 / |r2|) /
    (4 pi |r1 x r2|^2)`, with the same quantity in a form with no fp32 cancellation when
    `r1 . r2 > 0` (see the code).

    0 when the point is at an end, when the segment has no length, or when the pair is on the
    line (`CUTOFF_SINE`). With `core_m` above 0 and the distance to the line below `core_m`, the
    solid-body core of `kernels._core_factor` (walree1999 §5.2, Fig. 5.20)."""
    r1 = p - a
    r2 = p - b
    r0 = b - a
    normal = wp.cross(r1, r2)
    size_1 = wp.length(r1)
    size_2 = wp.length(r2)
    length_2 = wp.dot(r0, r0)
    normal_2 = wp.dot(normal, normal)
    velocity = wp.vec3(0.0)
    # The lengths are tested before each division: a point at an end or a segment of no length
    # gives exactly 0 (the sine test also holds for them).
    if (size_1 > 0.0 and size_2 > 0.0 and length_2 > 0.0
            and wp.length(normal) > CUTOFF_SINE * size_1 * size_2):
        if core_m > 0.0 and normal_2 < core_m * core_m * length_2:
            length = wp.sqrt(length_2)
            a1 = wp.dot(r0, r1) / length
            a2 = wp.dot(r0, r2) / length
            radius_2 = core_m * core_m
            along = a1 / wp.sqrt(a1 * a1 + radius_2) - a2 / wp.sqrt(a2 * a2 + radius_2)
            velocity = (along / (FOUR_PI * radius_2 * length)) * normal
        else:
            # `r0 . (r1 / |r1| - r2 / |r2|) / |r1 x r2|^2` in the form that does not cancel in
            # fp32: with `r0 = r1 - r2` it is `(|r1| + |r2|) / (|r1| |r2| (|r1| |r2| + r1 . r2))`
            # (no difference of near values when `r1 . r2 > 0`: the foot of the point is on the
            # extension of the segment, or the point is far). Between the ends (`r1 . r2 <= 0`)
            # that form cancels and the direct form does not.
            dot_12 = wp.dot(r1, r2)
            factor = 0.0
            if dot_12 > 0.0:
                product = size_1 * size_2
                factor = (size_1 + size_2) / (product * (product + dot_12))
            else:
                factor = wp.dot(r0, r1 / size_1 - r2 / size_2) / normal_2
            velocity = (factor / FOUR_PI) * normal
    return velocity


@wp.func
def ring_without(p: wp.vec3, c0: wp.vec3, c1: wp.vec3, c2: wp.vec3, c3: wp.vec3,
                 core: wp.vec4, skip: int) -> wp.vec3:
    """`ring` with no velocity from its segment `skip` (0 to 3; -1: from each segment). Ruling
    P9: the own segment of a load point is left out by its index."""
    # The stubs of Warp 1.19 give a component of `vec4` as a scalar or a vector; it is a float.
    velocity = wp.vec3(0.0)
    if skip != 0:
        velocity += segment(p, c0, c1, core[0])  # pyright: ignore[reportArgumentType]
    if skip != 1:
        velocity += segment(p, c1, c2, core[1])  # pyright: ignore[reportArgumentType]
    if skip != 2:
        velocity += segment(p, c2, c3, core[2])  # pyright: ignore[reportArgumentType]
    if skip != 3:
        velocity += segment(p, c3, c0, core[3])  # pyright: ignore[reportArgumentType]
    return velocity


@wp.func
def ring(p: wp.vec3, c0: wp.vec3, c1: wp.vec3, c2: wp.vec3, c3: wp.vec3,
         core: wp.vec4) -> wp.vec3:
    """`kernels.ring_velocity` for one point and one ring of unit circulation: the sum of its
    four segments, corner k to corner k + 1, segment k with the core radius `core[k]`."""
    return ring_without(p, c0, c1, c2, c3, core, -1)


@wp.kernel
def influence(
    collocation: wp.array(dtype=wp.vec3),
    normals: wp.array(dtype=wp.vec3),
    corners: wp.array2d(dtype=wp.vec3),
    matrix: wp.array2d(dtype=wp.float32),
):
    """One thread for each (collocation point i, ring j): `matrix[i, j]`, the velocity of ring j
    with unit circulation at collocation point i along `normals[i]` (`kernels.assemble`, no
    core)."""
    i, j = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    velocity = ring(collocation[i], corners[j, 0], corners[j, 1], corners[j, 2], corners[j, 3],
                    wp.vec4(0.0))
    # The stubs of Warp 1.19: `tid` is not typed by its count; `dot` takes `vec3` here.
    normal = normals[i]
    matrix[i, j] = wp.dot(velocity, normal)  # pyright: ignore[reportCallIssue, reportArgumentType]


@wp.func
def listed_point(t: int, index: wp.array(dtype=wp.int32),
                 index_count: wp.array(dtype=wp.int32)) -> int:
    """The point of thread t: t when `index_count` is a NULL array (each point); else
    `index[t]` for `t < index_count[0]`, and -1 (no point: the thread stops) for the other
    threads."""
    found = t
    if index_count.shape[0] > 0:
        found = -1
        if t < index_count[0]:
            found = index[t]
    return found


@wp.kernel
def induced_chunks(
    points: wp.array(dtype=wp.vec3),
    point_part: wp.array(dtype=wp.int32),
    point_core: wp.array(dtype=wp.float32),
    own_ring: wp.array2d(dtype=wp.int32),
    own_side: wp.array2d(dtype=wp.int32),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    core: wp.array(dtype=wp.vec4),
    ring_part: wp.array(dtype=wp.int32),
    count: int,
    chunk: int,
    partial: wp.array2d(dtype=wp.vec3),
):
    """One thread for each (thread t, chunk c): thread t works for point i = t, or for point
    `index[t]` with a list (below). It writes `partial[i, c]`, the velocity at point i of the
    rings `c * chunk` to `min((c + 1) * chunk, count) - 1` with circulation `gamma`, summed in
    the order of the rings (`kernels.induced_velocity`). A chunk past `count` gives 0.

    The core rule of `kernels._ring_core`: the radii of ring j at point i are `core[j]` when the
    part of the point is not the part of the ring, else 0; each radius is then the smaller of it
    and the radius of the point `point_core[i]`.

    `own_ring`, `own_side` (P, 2), or NULL arrays (no own segments): segment `own_side[i, n]`
    of ring `own_ring[i, n]` gives nothing at point i (ruling P9); -1 for none.

    `index` (P,) and `index_count` (1,), or two NULL arrays (each point): thread t works for
    point `index[t]` when `t < index_count[0]`; the other threads stop and write nothing (the
    list of the active free nodes, lever K3)."""
    t, c = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    i = listed_point(t, index, index_count)
    if i < 0:
        return
    p = points[i]
    part = point_part[i]
    limit = wp.vec4(point_core[i])
    ring_a = -1
    side_a = -1
    ring_b = -1
    side_b = -1
    if own_ring.shape[0] > 0:
        ring_a = own_ring[i, 0]
        side_a = own_side[i, 0]
        ring_b = own_ring[i, 1]
        side_b = own_side[i, 1]
    total = wp.vec3(0.0)
    first = c * chunk
    last = wp.min(first + chunk, count)
    for j in range(first, last):
        radius = wp.vec4(0.0)
        if ring_part[j] != part:
            # The stubs of Warp 1.19 have no `min` of two `vec4`; Warp has it (per component).
            radius = wp.min(core[j], limit)  # pyright: ignore[reportCallIssue, reportArgumentType]
        skip = -1
        if j == ring_a:
            skip = side_a
        if j == ring_b:
            skip = side_b
        total += gamma[j] * ring_without(p, corners[j, 0], corners[j, 1], corners[j, 2],
                                         corners[j, 3], radius, skip)
    partial[i, c] = total


@wp.func
def other_side(side: int) -> int:
    """The side of ring b of a merged segment (`segments.WakeSegments`): 3 for side 1 of ring
    a, 0 for side 2."""
    found = 0
    if side == 1:
        found = 3
    return found


@wp.func
def same_point(u: wp.vec3, v: wp.vec3) -> bool:
    """True when the three components of `u` and `v` are equal (fp32 `==`; a nan gives
    False)."""
    return u[0] == v[0] and u[1] == v[1] and u[2] == v[2]


@wp.func
def live_end(row_end: wp.array(dtype=wp.int32), live: wp.array(dtype=wp.int32)) -> int:
    """The count of segments of the live rows: `row_end[live[0] - 1]`, 0 for no live row. The
    segments from this index on are in rows that are not live (circulation 0, corners 0)."""
    end = int(0)  # noqa: UP018, RUF046  (Warp: a dynamic variable)
    rows = live[0]
    if rows > 0:
        # The stubs of Warp 1.19 give `wp.min` of two ints as a vector; it is an int.
        end = row_end[wp.min(rows, row_end.shape[0]) - 1]  # pyright: ignore[reportOperatorIssue]
    return end


@wp.kernel
def wake_lines(
    corners: wp.array2d(dtype=wp.vec3),
    core: wp.array(dtype=wp.vec4),
    ring_part: wp.array(dtype=wp.int32),
    ring_a: wp.array(dtype=wp.int32),
    side_a: wp.array(dtype=wp.int32),
    ring_b: wp.array(dtype=wp.int32),
    row_end: wp.array(dtype=wp.int32),
    live: wp.array(dtype=wp.int32),
    pair: wp.array(dtype=wp.int32),
):
    """One thread for each wake segment j: `pair[j]`, the form of segment j in the next sum.
    A segment of a row that is not live (`j >= live_end(row_end, live)`) is not written: the
    sum never reads it.

    - `b = ring_b[j]` when the two sides of the merged pair (ring a, ring b) are one line now:
      one segment with `gamma[a] - gamma[b]`.
    - `-2 - b` when they are not one line: the two sides, each with its own values.
    - -1 for a segment of one ring.

    One line: the start of side a of ring a is the end of side b of ring b and its end is the
    start of side b (fp32 `==` of each component), the two radii `core[a][side_a]` and
    `core[b][side_b]` are equal and the two rings have one part. A row that a step with no shed
    kept (`nu[0] <= 0`) is not on the line of the next row: that pair gets `-2 - b`."""
    j = wp.tid()
    # The stubs of Warp 1.19 do not type `wp.tid()` by its count (one int here).
    if j >= live_end(row_end, live):  # pyright: ignore[reportOperatorIssue]
        return
    a = ring_a[j]
    b = ring_b[j]
    found = -1
    if b >= 0:
        found = -2 - b
        side = side_a[j]
        other = other_side(side)
        if (same_point(corners[a, side], corners[b, (other + 1) % 4])
                and same_point(corners[a, (side + 1) % 4], corners[b, other])
                and core[a][side] == core[b][other] and ring_part[a] == ring_part[b]):
            found = b
    pair[j] = found


@wp.func
def side_radius(core: wp.vec4, side: int, ring_part: int, part: int, limit: float) -> float:
    """The radius of side `side` of a ring at a point (the rule of `induced_chunks`): the radius
    of the side when the part of the point is not that of the ring, else 0; then the smaller of
    it and the point radius `limit`."""
    radius = float(0.0)  # noqa: UP018  (Warp: a dynamic variable)
    if ring_part != part:
        # The stubs of Warp 1.19 give a component of `vec4` as a scalar or a vector.
        radius = wp.min(core[side], limit)  # pyright: ignore
    return radius


@wp.kernel
def wake_chunks(
    points: wp.array(dtype=wp.vec3),
    point_part: wp.array(dtype=wp.int32),
    point_core: wp.array(dtype=wp.float32),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    core: wp.array(dtype=wp.vec4),
    ring_part: wp.array(dtype=wp.int32),
    ring_a: wp.array(dtype=wp.int32),
    side_a: wp.array(dtype=wp.int32),
    pair: wp.array(dtype=wp.int32),
    row_end: wp.array(dtype=wp.int32),
    live: wp.array(dtype=wp.int32),
    count: int,
    chunk: int,
    partial: wp.array2d(dtype=wp.vec3),
):
    """One thread for each (chunk c, point i): `partial[i, c]`, the velocity at point i of the
    wake segments `c * chunk` to `min((c + 1) * chunk, count) - 1` (`segments.WakeSegments`),
    summed in their order, and only the segments of the live rows (`live_end`): the segments
    after them add 0, so the bits of the sum stay. A chunk past `count` or past the live rows
    gives 0. The threads of one warp have one chunk and 32 points, so each branch on a segment
    is the same in the warp.

    Segment j is side `side_a[j]` of ring `a = ring_a[j]`, from corner `side_a[j]` to the next
    corner, in the form `pair[j]` of `wake_lines`: -1, side a with `gamma[a]`; `b >= 0` (a pair
    on one line), side a with `gamma[a] - gamma[b]`; `-2 - b` (a pair that is not one line),
    side a with `gamma[a]`, then side b of ring b with `gamma[b]`, each with its own corners and
    radius. The radius of a side: that of `induced_chunks` (`side_radius`).

    `index`, `index_count`: as `induced_chunks`."""
    c, t = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    i = listed_point(t, index, index_count)
    if i < 0:
        return
    p = points[i]
    part = point_part[i]
    limit = point_core[i]
    total = wp.vec3(0.0)
    first = c * chunk
    last = wp.min(wp.min(first + chunk, count), live_end(row_end, live))
    for j in range(first, last):
        a = ring_a[j]
        b = pair[j]
        net = gamma[a]
        # One pass for a segment of one ring or a pair on one line; two passes (side a, then
        # side b) for a pair that is not one line. One call of `segment` in the loop.
        passes = 1
        if b >= 0:
            net = net - gamma[b]
        elif b < -1:
            passes = 2
        ring = a
        side = side_a[j]
        for n in range(passes):
            if n == 1:
                ring = -2 - b
                side = other_side(side)
                net = gamma[ring]
            radius = side_radius(core[ring], side, ring_part[ring], part, limit)
            total += net * segment(p, corners[ring, side], corners[ring, (side + 1) % 4],
                                   radius)
    partial[i, c] = total


@wp.kernel
def induced_total(
    partial: wp.array2d(dtype=wp.vec3),
    index: wp.array(dtype=wp.int32),
    index_count: wp.array(dtype=wp.int32),
    blocks: int,
    velocity: wp.array(dtype=wp.vec3),
):
    """One block (`velocity.TOTAL_BLOCK` threads) for each of `blocks` groups of points: block
    b works for the points b, b + blocks, ... in turn. For a point the block loads its `CHUNKS`
    partial sums into shared memory (one coalesced load), then each thread adds them in the
    order of the chunks (the bits of a sum in one thread), and thread 0 writes the total.
    `index`, `index_count`: as `induced_chunks`; the block stops at the first thread past the
    count. Launch with `wp.launch_tiled` (`velocity._launch_total`)."""
    b, lane = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    for t in range(b, partial.shape[0], blocks):
        # All threads of the block have the same t and i, so they all stop at one time and
        # all get to the shared load.
        i = listed_point(t, index, index_count)
        if i < 0:
            break
        row = wp.tile_load(partial[i], shape=CHUNKS, storage="shared")
        total = wp.vec3(0.0)
        for c in range(CHUNKS):
            # The stubs of Warp 1.19 have no index of a tile; Warp has it.
            total += row[c]  # pyright: ignore[reportIndexIssue]
        if lane == 0:
            velocity[i] = total
