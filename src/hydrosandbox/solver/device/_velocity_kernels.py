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
"""

import warp as wp

CUTOFF_SINE = wp.constant(9.0e-5)
"""The fp32 cut-off of decision 8: a pair with a sine of `|r1 x r2| / (|r1| |r2|)` at or below
this value gives no velocity. Numerical guard, no source.

The rule (ruling P7 of plan 2026-11-24-stage2b-warp-engine): the pairs are split by the foot
of the point on the line of the segment. With the foot between the two ends, the reference cuts
off a pair on the line and keeps the others, and this value separates the two sets. With the
foot on the extension of the segment, the velocity goes to 0 with the sine, and in fp32 the
term `r0 . (r1 / |r1| - r2 / |r2|)` cancels: the pairs at or below this value are cut off, the
reference keeps some of them (an fp32 sine down to 0, collinear segments).

Measured on the seven craft and the two states of the device tests (task 2 of the plan), with
the sine in fp32 as this kernel computes it on the device positions, for the pairs (collocation
point, bound ring), (segment middle, bound ring) and (both kinds of point, wake ring). Foot
between the ends: the pairs that the reference cuts off have a sine of 1.33e-5 at most (a
segment middle on its own segment, MiniPOC: the fp32 middle is off the line by the round-off of
its position); the pairs that it keeps have a sine of 6.1e-4 at least (a middle of the front
foil 4.2e-6 m from a chordwise line of the strut, reference boat). `CUTOFF_SINE` is the
geometric mean of the two values. Foot on the extension: the kept pairs that this value cuts
off give 2.5e-6 of the largest output value at most."""

FOUR_PI = wp.constant(4.0 * 3.141592653589793)
"""4 pi, the factor of Biot-Savart."""


@wp.func
def segment(p: wp.vec3, a: wp.vec3, b: wp.vec3, core_m: float) -> wp.vec3:
    """`kernels.segment_velocity` for one point `p` and one segment `a -> b` of unit
    circulation: Biot-Savart (katz1991 Eq. 10.115), `(r1 x r2) r0 . (r1 / |r1| - r2 / |r2|) /
    (4 pi |r1 x r2|^2)`.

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
            along = wp.dot(r0, r1 / size_1 - r2 / size_2)
            velocity = (along / (FOUR_PI * normal_2)) * normal
    return velocity


@wp.func
def ring(p: wp.vec3, c0: wp.vec3, c1: wp.vec3, c2: wp.vec3, c3: wp.vec3,
         core: wp.vec4) -> wp.vec3:
    """`kernels.ring_velocity` for one point and one ring of unit circulation: the sum of its
    four segments, corner k to corner k + 1, segment k with the core radius `core[k]`."""
    # The stubs of Warp 1.19 give a component of `vec4` as a scalar or a vector; it is a float.
    velocity = segment(p, c0, c1, core[0])  # pyright: ignore[reportArgumentType]
    velocity += segment(p, c1, c2, core[1])  # pyright: ignore[reportArgumentType]
    velocity += segment(p, c2, c3, core[2])  # pyright: ignore[reportArgumentType]
    velocity += segment(p, c3, c0, core[3])  # pyright: ignore[reportArgumentType]
    return velocity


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


@wp.kernel
def induced_chunks(
    points: wp.array(dtype=wp.vec3),
    point_part: wp.array(dtype=wp.int32),
    point_core: wp.array(dtype=wp.float32),
    corners: wp.array2d(dtype=wp.vec3),
    gamma: wp.array(dtype=wp.float32),
    core: wp.array(dtype=wp.vec4),
    ring_part: wp.array(dtype=wp.int32),
    count: int,
    chunk: int,
    partial: wp.array2d(dtype=wp.vec3),
):
    """One thread for each (point i, chunk c): `partial[i, c]`, the velocity at point i of the
    rings `c * chunk` to `min((c + 1) * chunk, count) - 1` with circulation `gamma`, summed in
    the order of the rings (`kernels.induced_velocity`). A chunk past `count` gives 0.

    The core rule of `kernels._ring_core`: the radii of ring j at point i are `core[j]` when the
    part of the point is not the part of the ring, else 0; each radius is then the smaller of it
    and the radius of the point `point_core[i]`."""
    i, c = wp.tid()  # pyright: ignore[reportAssignmentType, reportGeneralTypeIssues]
    p = points[i]
    part = point_part[i]
    limit = wp.vec4(point_core[i])
    total = wp.vec3(0.0)
    first = c * chunk
    last = wp.min(first + chunk, count)
    for j in range(first, last):
        radius = wp.vec4(0.0)
        if ring_part[j] != part:
            # The stubs of Warp 1.19 have no `min` of two `vec4`; Warp has it (per component).
            radius = wp.min(core[j], limit)  # pyright: ignore[reportCallIssue, reportArgumentType]
        total += gamma[j] * ring(p, corners[j, 0], corners[j, 1], corners[j, 2], corners[j, 3],
                                 radius)
    partial[i, c] = total


@wp.kernel
def induced_total(partial: wp.array2d(dtype=wp.vec3), velocity: wp.array(dtype=wp.vec3)):
    """One thread for each point: the sum of its partial sums in the order of the chunks."""
    i = wp.tid()
    total = wp.vec3(0.0)
    for c in range(partial.shape[1]):
        total += partial[i, c]
    velocity[i] = total
