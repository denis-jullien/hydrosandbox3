"""Velocity kernels, the influence matrix and the steady solve with a straight wake.

All functions work on flat arrays (one leading axis over points, segments or rings) and use
fp64. The velocities are for a unit circulation; the sign of `gamma` is the sign of
`hs.CONVENTIONS.gamma_sign`: the four segments of a ring run in the corner order of
`Layout.corners` (`katz1991` §12.3, Eq. 12.16).

The wake core (design 19.15) is the solid-body vortex core of `walree1999` §5.2, Fig. 5.20:
`segment_velocity`, `ring_velocity` and `induced_velocity` take a core radius for each segment,
and `straight_wake_core` and `march_wake_core` make the radii of the wake rings. `patch_core`
makes the radii of the patch triangles of a junction (design 19.23, rule E).

The junction core (design 19.17, rule C; no source, the reference is the flat T of design 19.17)
uses the same core law at the load points only: `bound_core` makes the radii of the bound rings
and of the bound segments, and `ring_velocity` and `induced_velocity` take a radius for each
point (`point_core_m`): the radius of a pair is the smaller of the two. Design 19.19, decision
1 (no source): the core acts at the load points of the chordwise bound segments only. The point
radius of a leading segment (its radius as a load point) is 0; its ring radius (as a source)
does not change.

Part A of the lift corrections (lift-corrections design 6.2): `ring_lift` makes the `RingLift`
of a step, and `kinematic_normal` gives the kinematic part of the right side with it. The
march step (`step.right_side`) and `solve_steady` use the same rule.

The negative image about the calm-water plane (free-surface design 5.2, `reference.image`):
`image_targets` gives the geometry seen from the mirrored collocation points, and
`steady_matrix` and `solve_steady` take a `Pose` for the image of the bound rings, the straight
wake and the patch.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.reference.cut import dry_rows
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.wake import StepWake, check_point_part
from hydrosandbox.solver.surface import Pose, mirror, reflect

if TYPE_CHECKING:
    from hydrosandbox.solver.lift_tables import StripFactors

CUTOFF = 1e-12
"""A segment gives no velocity at a point whose distance to its line, over the segment length,
is below this value. Numerical guard (the velocity of a straight filament on its own line is
zero by symmetry); the cut-off idea is the VORING routine of katz1991 §10.4.5."""


def segment_velocity(
    points: ArrayLike, start: ArrayLike, end: ArrayLike, *, core_m: ArrayLike | None = None
) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of straight segments start -> end (Q, 3) with unit
    circulation: (P, Q, 3). Biot-Savart, katz1991 Eq. 10.115.

    `core_m`: None, or the core radius in m of segment q at point p, an array that broadcasts to
    (P, Q). A radius is 0 or more; a radius of 0 or less gives no core. A pair with a core and a
    distance `r` to the line below the radius gets the solid-body core of `walree1999` §5.2,
    Fig. 5.20 (`_core_factor`). The other pairs get the same floats as with no core.
    """
    p = np.asarray(points, dtype=np.float64)[:, None, :]
    a = np.asarray(start, dtype=np.float64)[None, :, :]
    b = np.asarray(end, dtype=np.float64)[None, :, :]
    r1 = p - a
    r2 = p - b
    r0 = b - a
    normal = np.cross(r1, r2)
    normal_2 = np.sum(normal * normal, axis=-1)
    length_2 = np.sum(r0 * r0, axis=-1)
    # |r1 x r2| / |r0| is the distance to the line; over |r0| it is |r1 x r2| / |r0|^2. A point
    # at an end or a segment of zero length gives r1 x r2 = 0: it is in the cut-off too.
    near = normal_2 <= (CUTOFF * length_2) ** 2
    n1 = np.where(near, 1.0, np.linalg.norm(r1, axis=-1))
    n2 = np.where(near, 1.0, np.linalg.norm(r2, axis=-1))
    along = np.sum(r0 * (r1 / n1[..., None] - r2 / n2[..., None]), axis=-1)
    factor = np.where(near, 0.0, along / (4.0 * np.pi * np.where(near, 1.0, normal_2)))
    if core_m is not None:
        shape = normal_2.shape
        radius = np.asarray(core_m, dtype=np.float64)
        try:
            radius = np.broadcast_to(radius, shape)
        except ValueError:
            raise InvalidGeometry(
                f"segment velocity: core_m of shape {radius.shape} does not broadcast to the "
                f"(points, segments) shape {shape}",
                data={"field": "core_m", "value": list(radius.shape)},
            ) from None
        # One flat index of the pairs in a core: the reads cost the pairs inside only.
        inside = np.flatnonzero(_inside(normal_2, length_2, radius, near))
        at_p, at_q = np.divmod(inside, shape[1])
        d0 = r0[0, at_q]
        dot1 = np.sum(d0 * r1[at_p, at_q], axis=-1)
        dot2 = np.sum(d0 * r2[at_p, at_q], axis=-1)
        factor[at_p, at_q] = _core_factor(dot1, dot2, length_2[0, at_q], radius[at_p, at_q])
    return factor[..., None] * normal


def _inside(
    normal_2: NDArray[np.float64],
    length_2: NDArray[np.float64],
    radius: NDArray[np.float64],
    near: NDArray[np.bool_],
) -> NDArray[np.bool_]:
    """The pairs in a core: the radius is above 0, the distance to the line
    `r = |r1 x r2| / |r0|` is below the radius, and the pair is not in the cut-off. A radius of
    0 or less gives no pair (a radius is 0 or more; this is the guard of the kernel)."""
    return (radius > 0.0) & (normal_2 < radius * radius * length_2) & ~near


def _core_factor(
    dot1: NDArray[np.float64],
    dot2: NDArray[np.float64],
    length_2: NDArray[np.float64],
    radius: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The factor of `r1 x r2` for pairs in a core (1-D arrays, radius and length above 0;
    `dot1 = r0 . r1`, `dot2 = r0 . r2`).

    Design 19.15, item 1: with `re = max(r, rc)` the velocity is `(r / re) / (4 pi re) *
    (a1 / sqrt(a1^2 + re^2) - a2 / sqrt(a2^2 + re^2)) * (e x rho) / r`. In a core `re = rc`,
    and `e x rho = (r1 x r2) / |r0|`, so the factor is `(a1 / sqrt(a1^2 + rc^2) - a2 /
    sqrt(a2^2 + rc^2)) / (4 pi rc^2 |r0|)`. This is the velocity at the point moved to `rc` on
    the same radial line, times `r / rc` (`walree1999` §5.2, Fig. 5.20). It goes to 0 at
    `r = 0` and it is equal to the law with no core at `r = rc`.
    """
    length = np.sqrt(length_2)
    a1 = dot1 / length
    a2 = dot2 / length
    radius_2 = radius * radius
    along = a1 / np.sqrt(a1 * a1 + radius_2) - a2 / np.sqrt(a2 * a2 + radius_2)
    return along / (4.0 * np.pi * radius_2 * length)


type _Core = tuple[
    NDArray[np.float64], NDArray[np.int64], NDArray[np.int64], NDArray[np.float64] | None
]
"""The core inputs as arrays: `core_m` (Q, 4), `point_part` (P,), `ring_part` (Q,) and
`point_core_m` (P,) or None."""


def _core_inputs(
    points: int,
    rings: int,
    core_m: ArrayLike | None,
    point_part: ArrayLike | None,
    ring_part: ArrayLike | None,
    site: str,
    point_core_m: ArrayLike | None = None,
) -> _Core | None:
    """The core inputs of `ring_velocity` and `induced_velocity` as arrays, or None when no
    core is given. The three come together, `core_m` (Q, 4), `point_part` (P,),
    `ring_part` (Q,); otherwise `InvalidGeometry`. `point_core_m` (P,) or None goes with the
    three; with no `core_m` it is refused (`InvalidGeometry`). When `point_part` and
    `ring_part` together hold one value, no pair has two parts and no pair has a core (design
    19.15, item 3): the function gives None, the path with no core."""
    given = {"core_m": core_m, "point_part": point_part, "ring_part": ring_part}
    point_radius = None
    if point_core_m is not None:
        point_radius = np.asarray(point_core_m, dtype=np.float64)
        if core_m is None:
            raise InvalidGeometry(
                f"{site}: point_core_m is given and core_m is not; point_core_m comes with "
                "core_m, point_part and ring_part",
                data={"field": "point_core_m", "value": list(point_radius.shape)},
            )
        if point_radius.shape != (points,):
            raise InvalidGeometry(
                f"{site}: point_core_m has the shape {point_radius.shape}, not {(points,)}",
                data={"field": "point_core_m", "value": list(point_radius.shape)},
            )
    if all(value is None for value in given.values()):
        return None
    missing = [name for name, value in given.items() if value is None]
    if missing:
        names = " and ".join(missing)
        verb = "is" if len(missing) == 1 else "are"
        raise InvalidGeometry(
            f"{site}: {names} {verb} not given; core_m, point_part and ring_part come together",
            data={"field": missing[0], "value": None},
        )
    arrays = (
        np.asarray(core_m, dtype=np.float64),
        np.asarray(point_part, dtype=np.int64),
        np.asarray(ring_part, dtype=np.int64),
    )
    for name, array, shape in zip(
        given, arrays, ((rings, 4), (points,), (rings,)), strict=True
    ):
        if array.shape != shape:
            raise InvalidGeometry(
                f"{site}: {name} has the shape {array.shape}, not {shape}",
                data={"field": name, "value": list(array.shape)},
            )
    parts = np.concatenate(arrays[1:])
    if parts.size == 0 or bool(np.all(parts == parts[0])):
        return None
    return (*arrays, point_radius)


def _ring_core(core: _Core, points: slice, rings: slice) -> NDArray[np.float64]:
    """The core radius (P, Q, 4) of each segment of the rings at each point of a chunk: the
    radius of `core_m` when the part of the point is not the part of the ring, else 0 (design
    19.15, item 3). With `point_core_m`, the smaller of the radius of the segment and the
    radius of the point (design 19.17, rule C, item 3)."""
    core_m, point_part, ring_part, point_core_m = core
    other = point_part[points, None, None] != ring_part[None, rings, None]
    radius = core_m[None, rings]
    if point_core_m is not None:
        radius = np.minimum(radius, point_core_m[points, None, None])
    return np.where(other, radius, 0.0)


def ring_velocity(
    points: ArrayLike,
    corners: ArrayLike,
    *,
    core_m: ArrayLike | None = None,
    point_part: ArrayLike | None = None,
    ring_part: ArrayLike | None = None,
    point_core_m: ArrayLike | None = None,
) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of rings (Q, 4, 3) with unit circulation: (P, Q, 3).

    `core_m` (Q, 4): the core radius in m of segment k of each ring (corner k to corner
    k + 1), 0 or more (a radius of 0 or less gives no core). `point_part` (P,) and `ring_part`
    (Q,): the segments of ring q have their core at point p only when
    `point_part[p] != ring_part[q]`. The three come together or not at all.

    `point_core_m` (P,), m, or None: the radius of each point. With it, the radius of segment
    k of ring q at point p is `min(core_m[q, k], point_core_m[p])` (design 19.17, rule C,
    item 3; no source). With None, or with `np.inf` for each point, the floats are those of
    the call with no `point_core_m`. It comes with `core_m`; with no `core_m` it is refused
    (`InvalidGeometry`).
    """
    ring = np.asarray(corners, dtype=np.float64)
    p = np.asarray(points, dtype=np.float64)
    core = _core_inputs(
        len(p), len(ring), core_m, point_part, ring_part, "ring velocity", point_core_m
    )
    start = ring.reshape(-1, 3)
    end = np.roll(ring, -1, axis=1).reshape(-1, 3)
    radius = None
    if core is not None:
        radius = _ring_core(core, slice(None), slice(None)).reshape(len(p), 4 * len(ring))
    v = segment_velocity(p, start, end, core_m=radius)
    return v.reshape(v.shape[0], ring.shape[0], 4, 3).sum(axis=2)


PAIRS_PER_CHUNK = 30_000
"""The largest number of (point, ring) pairs in one chunk of `induced_velocity` (chunks of
points and of rings, so the bound holds for any count of points and rings). About 25 temporary
arrays of shape (P, Q, 4) are alive in a chunk, 32 bytes for each pair and array: 30,000 pairs
use about 25 MB. This size is also the fastest on the development machine (the arrays stay
near the cache); 200,000 pairs is 1.6 times slower. The result does not depend on it (except
for round-off of the sum)."""

_NEXT = np.array([1, 2, 3, 0])
_NEXT.setflags(write=False)


def induced_velocity(
    points: ArrayLike,
    corners: ArrayLike,
    gamma: ArrayLike,
    *,
    core_m: ArrayLike | None = None,
    point_part: ArrayLike | None = None,
    ring_part: ArrayLike | None = None,
    point_core_m: ArrayLike | None = None,
    skip: ArrayLike | None = None,
) -> NDArray[np.float64]:
    """Velocity at `points` (P, 3) of all rings `corners` (Q, 4, 3) with circulation `gamma`
    (Q,): (P, 3).

    The same Biot-Savart law, cut-off and core as `ring_velocity` (katz1991 Eq. 10.115,
    `CUTOFF`, `walree1999` §5.2), summed over the rings; `core_m`, `point_part`, `ring_part`
    and `point_core_m` as in `ring_velocity`. The four segments of a ring share its four
    corners: the distance from a point to each corner is computed once, and the components are
    separate arrays. The work is done in chunks of points and of rings with at most
    `PAIRS_PER_CHUNK` pairs (a loop over chunks, not over rings or points). The chunks and the
    order of the sum do not change with the core.

    `skip` (P, n) or None: for each point, the flat indices `4 q + k` of the ring segments that
    give it no velocity (segment k of ring q), -1 for none: the own segments of a load point
    (`layout.own_segments`, ruling P9 of the stage 2b plan). A skipped pair is a pair in the
    cut-off: so a pair that the cut-off already leaves out keeps the floats of the sum.
    """
    p_all = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    skipped = None if skip is None else np.asarray(skip, dtype=np.int64).reshape(len(p_all), -1)
    ring = np.asarray(corners, dtype=np.float64).reshape(-1, 4, 3)
    strength = np.asarray(gamma, dtype=np.float64).reshape(-1)
    core = _core_inputs(
        len(p_all), len(ring), core_m, point_part, ring_part, "induced velocity", point_core_m
    )
    point_size = max(1, min(len(p_all), PAIRS_PER_CHUNK))
    ring_size = max(1, PAIRS_PER_CHUNK // point_size)
    velocity = np.zeros_like(p_all)
    for start in range(0, len(p_all), point_size):
        chunk = slice(start, start + point_size)
        own = None if skipped is None else skipped[chunk]
        if core is None:
            velocity[chunk] = _ring_sum(p_all[chunk], ring, strength, ring_size, own=own)
        else:
            core_m_all, point_all, ring_all, point_core_all = core
            point_core = None if point_core_all is None else point_core_all[chunk]
            velocity[chunk] = _ring_sum(
                p_all[chunk], ring, strength, ring_size,
                (core_m_all, point_all[chunk], ring_all, point_core), own=own,
            )
    return velocity


def _ring_sum(
    p: NDArray[np.float64],
    ring: NDArray[np.float64],
    strength: NDArray[np.float64],
    size: int,
    core: _Core | None = None,
    *,
    own: NDArray[np.int64] | None = None,
) -> NDArray[np.float64]:
    """`induced_velocity` for one chunk of points `p`, the rings in chunks of `size`. `core`:
    None, or `core_m`, `point_part` of the points `p`, `ring_part` and `point_core_m` of the
    points `p` (or None). `own` (P, n) or None: `skip` of the points `p`."""
    velocity = np.zeros_like(p)
    for first in range(0, len(ring), size):
        corner = ring[first : first + size]
        # r0 of each segment (corner k to corner k + 1) and the cut-off limit of |r1 x r2|^2.
        r0 = corner[:, _NEXT] - corner
        length_2 = np.sum(r0 * r0, axis=-1)
        limit = (CUTOFF * length_2) ** 2
        # r1 for each point, ring and corner (P, Q, 4), one array for each component; r2 is r1
        # of the next corner.
        r1 = [p[:, k, None, None] - corner[None, :, :, k] for k in range(3)]
        size_1 = np.sqrt(r1[0] * r1[0] + r1[1] * r1[1] + r1[2] * r1[2])
        # A point at a corner: r1 = 0, so r1 x r2 = 0 and the segment is in the cut-off.
        size_1[size_1 == 0.0] = 1.0
        unit = [r1[k] / size_1 for k in range(3)]
        r2 = [r1[k][..., _NEXT] for k in range(3)]
        normal = [
            r1[1] * r2[2] - r1[2] * r2[1],
            r1[2] * r2[0] - r1[0] * r2[2],
            r1[0] * r2[1] - r1[1] * r2[0],
        ]
        normal_2 = normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]
        along = sum(r0[None, :, :, k] * (unit[k] - unit[k][..., _NEXT]) for k in range(3))
        near = normal_2 <= limit[None]
        if own is not None:
            # The own segments of the points in this chunk of rings: pairs in the cut-off.
            local = own - 4 * first
            row, column = np.nonzero((own >= 0) & (local >= 0) & (local < near[0].size))
            near.reshape(len(p), -1)[row, local[row, column]] = True
        factor = np.where(near, 0.0, along / (4.0 * np.pi * np.where(near, 1.0, normal_2)))
        if core is not None:
            # Only the pairs in a core get a new value; the other pairs keep their floats.
            inside = _ring_inside(core, slice(first, first + size), length_2, normal_2, near)
            # The index of each pair in the (Q, 4) segments of the chunk.
            at_qk = inside % length_2.size
            d0 = [r0.reshape(-1, 3)[at_qk, k] for k in range(3)]
            r1_in = [np.take(r1[k], inside) for k in range(3)]
            r2_in = [np.take(r2[k], inside) for k in range(3)]
            dot1 = d0[0] * r1_in[0] + d0[1] * r1_in[1] + d0[2] * r1_in[2]
            dot2 = d0[0] * r2_in[0] + d0[1] * r2_in[1] + d0[2] * r2_in[2]
            radius = core[0][first : first + size].reshape(-1)[at_qk]
            if core[3] is not None:
                # The radius of a pair: the smaller of the segment and the point (rule C).
                radius = np.minimum(radius, core[3][inside // length_2.size])
            np.put(factor, inside, _core_factor(dot1, dot2, length_2.reshape(-1)[at_qk], radius))
        factor *= strength[None, first : first + size, None]
        for k in range(3):
            velocity[:, k] += np.einsum("pqc,pqc->p", factor, normal[k])
    return velocity


def _ring_inside(
    core: _Core,
    rings: slice,
    length_2: NDArray[np.float64],
    normal_2: NDArray[np.float64],
    near: NDArray[np.bool_],
) -> NDArray[np.intp]:
    """The flat index (C order) of the pairs in a core in the (P, Q, 4) pairs of a chunk: the
    pairs of `_inside` with the radii of `_ring_core`, in the same order. The distance test
    uses the (Q, 4) radii by broadcast, with no (P, Q, 4) radius array; the part test, the
    cut-off test and the test with the radius of the point (`point_core_m`: the pair is in a
    core when it is also inside the radius of the point) read only the pairs that pass the
    distance test."""
    core_m, point_part, ring_part, point_core_m = core
    radius = core_m[rings]
    # rc^2 |r0|^2 of a segment with a radius above 0, else 0: `normal_2 < 0` holds for no pair,
    # because `normal_2` is a sum of squares.
    limit = np.where(radius > 0.0, radius * radius * length_2, 0.0)
    flat = np.flatnonzero(normal_2 < limit[None])
    at_p, at_q = np.divmod(flat // 4, normal_2.shape[1])
    keep = point_part[at_p] != ring_part[rings][at_q]
    keep &= ~np.take(near, flat)
    if point_core_m is not None:
        point_radius = point_core_m[at_p]
        keep &= point_radius > 0.0
        keep &= np.take(normal_2, flat) < point_radius * point_radius * np.take(
            length_2, flat % length_2.size
        )
    return flat[keep]


def assemble(collocation: ArrayLike, normals: ArrayLike, corners: ArrayLike) -> NDArray[np.float64]:
    """a[k, l] = velocity at collocation k of ring l with unit gamma, dot normals[k]
    (katz1991 Eq. 13.143a). Shape (R, R)."""
    v = ring_velocity(collocation, corners)
    return np.einsum("klx,kx->kl", v, np.asarray(normals, dtype=np.float64))


def straight_wake(lead: ArrayLike, direction: ArrayLike, length_m: float) -> NDArray[np.float64]:
    """One wake ring behind each trailing-edge ring, from its start corners `lead` (S, 2, 3)
    along `direction` over `length_m`: (S, 4, 3), in the corner order of the bound rings.
    `lead[s, 0]` is at span index i, `lead[s, 1]` at i + 1: the aft corners 3 and 2 of the
    trailing-edge ring, or at a junction the common point of rule E (`JunctionWake.lead`, design
    19.23). The function makes `direction` a unit vector. A direction that is not a finite
    vector of shape (3,), or that is zero, is refused (`InvalidGeometry`)."""
    unit = np.asarray(direction, dtype=np.float64)
    size = float(np.linalg.norm(unit)) if unit.shape == (3,) else 0.0
    if not (np.isfinite(size) and size > 0.0):
        raise InvalidGeometry(
            f"straight wake: direction={unit.tolist()} is not a finite nonzero vector of "
            "shape (3,)",
            data={"field": "direction", "value": unit.tolist()},
        )
    # The start corners are the leading corners 0 and 1 of the wake ring; the aft segment of the
    # trailing-edge ring runs from corner 2 to 3, so the two shared segments run in opposite
    # directions.
    start = np.asarray(lead, dtype=np.float64)
    step = unit / size * float(length_m)
    return np.concatenate((start, start[:, ::-1] + step), axis=1)


def _width_and_length(
    corners: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The width `|c1 - c0|` and the length, the mean of `|c2 - c1|` and `|c3 - c0|`, of wake
    rings (..., 4, 3) in the corner order of `straight_wake`: 0 and 1 at the leading edge (span
    index i and i + 1), 2 and 3 aft (i + 1 and i)."""
    width = np.linalg.norm(corners[..., 1, :] - corners[..., 0, :], axis=-1)
    length = 0.5 * (
        np.linalg.norm(corners[..., 2, :] - corners[..., 1, :], axis=-1)
        + np.linalg.norm(corners[..., 3, :] - corners[..., 0, :], axis=-1)
    )
    return width, length


def _strip_part(strip_part: ArrayLike, strips: int, site: str) -> NDArray[np.int64]:
    """`strip_part` as an array of shape (strips,); another shape is refused
    (`InvalidGeometry`)."""
    part = np.asarray(strip_part, dtype=np.int64)
    if part.shape != (strips,):
        raise InvalidGeometry(
            f"{site}: strip_part has the shape {part.shape}, not {(strips,)}",
            data={"field": "strip_part", "value": list(part.shape)},
        )
    return part


def _trailing_core(
    width: NDArray[np.float64], strip_part: NDArray[np.int64], factor: float
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The core radii of segment 1 (the trailing line at span index i + 1) and segment 3 (at i)
    of rings (..., S) with the widths `width`: `factor / 2` times the smaller of the widths of
    the two strips on the line when the two strips are of one part, else the width of the strip
    (design 19.15, items 4 and 5; item 5 has no source)."""
    # The width that a line between strips s and s + 1 gives to each of the two: the smaller
    # width when the two strips are of one part, else no limit.
    shared = np.where(
        strip_part[1:] == strip_part[:-1], np.minimum(width[..., :-1], width[..., 1:]), np.inf
    )
    next_width = width.copy()
    next_width[..., :-1] = np.minimum(width[..., :-1], shared)
    last_width = width.copy()
    last_width[..., 1:] = np.minimum(width[..., 1:], shared)
    return 0.5 * factor * next_width, 0.5 * factor * last_width


def straight_wake_core(
    wake_corners: ArrayLike, strip_part: ArrayLike, factor: float
) -> NDArray[np.float64]:
    """The core radii in m (S, 4) of the rings (S, 4, 3) of `straight_wake`, segment k from
    corner k to corner k + 1. `strip_part` (S,): the part of each strip; `factor`: `delta_v`
    (`hydrosandbox.mesh.solve.WAKE_CORE`).

    Design 19.15, items 4 to 6: the radius of a trailing segment (1 and 3) is `factor / 2`
    times the width of the element (`walree1999` §5.2, "the length or width of the vortex
    segment, as appropriate"); on a trailing line that two strips of one part share, the
    smaller of the two widths (item 5, no source). Segments 0 and 2 get 0: the leading segment
    is on the aft edge of the trailing-edge ring, and the far segment is far from all points
    (item 6, no source). A ring of zero width gets 0. A `strip_part` of a shape other than (S,)
    is refused (`InvalidGeometry`).
    """
    corners = np.asarray(wake_corners, dtype=np.float64)
    part = _strip_part(strip_part, corners.shape[0], "straight wake core")
    width, _ = _width_and_length(corners)
    core = np.zeros(width.shape + (4,))
    core[:, 1], core[:, 3] = _trailing_core(width, part, factor)
    return core


def march_wake_core(
    wake_rows: ArrayLike, strip_part: ArrayLike, factor: float
) -> NDArray[np.float64]:
    """The core radii in m (N, S, 4) of the rows of a march `wake_rows` (N, S, 4, 3), row 0 the
    newest, in the corner order of `straight_wake`. `strip_part` (S,); `factor`: `delta_v`
    (`hydrosandbox.mesh.solve.WAKE_CORE`).

    Design 19.15, items 4 to 6. The trailing segments (1 and 3) get the radii of
    `straight_wake_core`, row by row. A spanwise segment gets `factor / 2` times the length of
    the element along the flow (`walree1999` §5.2: `0.5 delta_v l`); on a line that two rows
    share, the smaller of the two lengths (item 5, no source). Segment 0 of row j is on the
    line of rows j and j - 1; segment 0 of row 0 gets 0, it is on the aft edge of the
    trailing-edge ring (item 6, no source). Segment 2 of row j is on the line of rows j and
    j + 1; the last row gets its own length. A ring of zero size gets 0. A `strip_part` of a
    shape other than (S,) is refused (`InvalidGeometry`).
    """
    rows = np.asarray(wake_rows, dtype=np.float64)
    part = _strip_part(strip_part, rows.shape[1], "march wake core")
    width, length = _width_and_length(rows)
    core = np.zeros(width.shape + (4,))
    core[..., 1], core[..., 3] = _trailing_core(width, part, factor)
    shared = np.minimum(length[1:], length[:-1])
    core[1:, :, 0] = 0.5 * factor * shared
    core[:-1, :, 2] = 0.5 * factor * shared
    core[-1:, :, 2] = 0.5 * factor * length[-1:]
    return core


def patch_core(patch: JunctionWake, te_nodes: ArrayLike, factor: float) -> NDArray[np.float64]:
    """The core radii in m (P, 4) of the patch triangles of `patch` (design 19.23, rule E):
    the edge on the path (`patch.patch_edge`) gets the radius of a trailing segment of its strip,
    `factor / 2` times the distance of the two trailing-edge nodes of the strip (`te_nodes`
    (S, 2, 3); design 19.15, item 4, `walree1999` §5.2); the other edges get 0. `factor`:
    `delta_v` (`hs.Solve.wake_core`). As a wake core it acts at the points of the other parts
    only (the part of a triangle is the part of its strip). Rule E: a path piece is on the line
    of the bound segments of the other part, and the aft corner of a junction end can be a
    fraction of a millimetre off that line (ruling R10 of the plan); the core keeps the loads
    there finite."""
    nodes = np.asarray(te_nodes, dtype=np.float64)[patch.patch_strip]
    width = np.linalg.norm(nodes[:, 1] - nodes[:, 0], axis=-1)
    core = np.zeros((len(patch.patch_strip), 4))
    core[np.arange(len(core)), patch.patch_edge] = 0.5 * float(factor) * width
    return core


def bound_core(
    corners: ArrayLike,
    ring_part: ArrayLike,
    te_ring: ArrayLike,
    seg_start: ArrayLike,
    seg_end: ArrayLike,
    seg_plus: ArrayLike,
    seg_minus: ArrayLike,
    seg_chordwise: ArrayLike,
    factor: float,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The junction core radii in m of the bound rings `corners` (R, 4, 3), segment k from
    corner k to corner k + 1: (R, 4), and of the bound segments `seg_start` -> `seg_end`
    (M, 3) of the layout: (M,). `ring_part` (R,), `te_ring` (S,), `seg_plus`, `seg_minus` and
    `seg_chordwise` (M,) as in `Layout`; `factor`: `delta_v` (`hs.Solve.wake_core`).

    Design 19.17, rule C, item 2 (no source; the reference is the flat T of design 19.17): the
    radius of a segment is `factor / 2` times the size of the ring across the segment, the
    mean length of its two neighbour segments in the ring. A line that two rings of one part
    share (a bound segment with `seg_minus >= 0`: segment k of ring `seg_plus` and segment
    (k + 2) mod 4 of ring `seg_minus`) takes the smaller of the two values (design 19.15, item 5).
    Segment 2 (the aft segment) of a trailing-edge ring gets 0: it cancels with the leading
    segment of the first wake row, which has no core (design 19.15, item 6). The radius of
    bound segment m is the radius of the segment of ring `seg_plus[m]` that it lies on (the
    segment whose line is nearest to its middle) when `seg_chordwise[m]` is True, else 0:
    design 19.19, decision 1 (no source), the core acts at the load points of the chordwise
    segments only (`loads.loads`; not in the solve), and a leading segment gets the velocity
    with no junction core. A `factor` of 0 gives zeros.
    """
    ring = np.asarray(corners, dtype=np.float64).reshape(-1, 4, 3)
    part = np.asarray(ring_part, dtype=np.int64)
    plus = np.asarray(seg_plus, dtype=np.int64)
    minus = np.asarray(seg_minus, dtype=np.int64)
    start = np.asarray(seg_start, dtype=np.float64).reshape(-1, 3)
    end = np.asarray(seg_end, dtype=np.float64).reshape(-1, 3)
    side = ring[:, _NEXT] - ring
    size = np.linalg.norm(side, axis=-1)
    radius = 0.5 * float(factor) * 0.5 * (size[:, [3, 0, 1, 2]] + size[:, [1, 2, 3, 0]])

    # The segment of ring `seg_plus[m]` on which segment m lies: the nearest to its middle.
    middle = 0.5 * (start + end)
    to_middle = middle[:, None, :] - ring[plus]
    along = np.sum(to_middle * side[plus], axis=-1)
    length_2 = size[plus] ** 2
    t = np.clip(np.divide(along, length_2, out=np.zeros_like(along), where=length_2 > 0.0),
                0.0, 1.0)
    gap = np.linalg.norm(to_middle - t[..., None] * side[plus], axis=-1)
    k = np.argmin(gap, axis=1)

    shared = np.flatnonzero((minus >= 0) & (part[plus] == part[np.maximum(minus, 0)]))
    k_minus = (k[shared] + 2) % 4
    low = np.minimum(radius[plus[shared], k[shared]], radius[minus[shared], k_minus])
    radius[plus[shared], k[shared]] = low
    radius[minus[shared], k_minus] = low
    radius[np.asarray(te_ring, dtype=np.int64), 2] = 0.0
    return radius, np.where(np.asarray(seg_chordwise, dtype=bool), radius[plus, k], 0.0)


def solve(inverse: ArrayLike, right: ArrayLike) -> NDArray[np.float64]:
    """Phase `solve` of the march: `gamma = inverse @ right` (R,), with the stored inverse of the
    matrix of `assemble` and the right-hand side of `step.right_side`."""
    return np.asarray(inverse, dtype=np.float64) @ np.asarray(right, dtype=np.float64)


def add_patch(
    matrix: NDArray[np.float64],
    geometry: Geometry,
    te_ring: ArrayLike,
    wake: StepWake,
    *,
    point_part: ArrayLike | None = None,
) -> None:
    """Add the patch triangles of the junction of `wake` (design 19.23, rule E) to `matrix`
    (R, R) in place. Each triangle of `wake.junction` is a wake ring with the circulation of the
    trailing-edge ring of its strip: its velocity at the collocation points of `geometry`, along
    `geometry.normals`, is added to the column of `te_ring[patch_strip]`.

    `wake.patch_core_m` (P, 4) or None (no core): the core radii of the triangles
    (`patch_core`), with `wake.patch_part` (P,), the part of each triangle (`ring_velocity`).
    `point_part` (R,): the part of each collocation point. A wake with core radii and no
    `point_part` is refused (`InvalidGeometry`, `check_point_part`). `StepWake` holds the
    other checks: a patch with a wake core has a patch core. `solve_steady` and `step.step`
    use this function: the patch of the matrix is the same in the two. A wake with no patch
    (`StepWake.patched`) adds nothing."""
    check_point_part("add_patch", wake, point_part)
    junction = wake.junction
    if junction is None or not wake.patched:
        return
    velocity = ring_velocity(
        geometry.collocation, junction.patch_corners, core_m=wake.patch_core_m,
        point_part=None if wake.patch_core_m is None else point_part, ring_part=wake.patch_part,
    )
    triangles = np.einsum("ksx,kx->ks", velocity, geometry.normals)
    # `np.add.at`: a strip with more than one triangle adds each one.
    column = np.asarray(te_ring, dtype=np.int64)[junction.patch_strip]
    np.add.at(matrix.T, column, triangles.T)


def image_targets(pose: Pose, geometry: Geometry) -> Geometry:
    """`geometry` with the collocation points mirrored about the plane and the normals
    `-M n` (free-surface design 5.2): a matrix sum of `geometry` (`assemble`, `add_patch`, the
    wake columns of `steady_matrix`) with these targets gives the image part of the matrix,
    `-(M n_k) . v_l(x~_k)`. The other fields are those of `geometry`."""
    return dataclasses.replace(
        geometry, collocation=mirror(pose, geometry.collocation),
        normals=-reflect(pose, geometry.normals),
    )


def solve_steady(
    geometry: Geometry,
    te_ring: ArrayLike,
    onset: ArrayLike,
    wake: StepWake,
    *,
    point_part: ArrayLike | None = None,
    lift: RingLift | None = None,
    pose: Pose | None = None,
    dry: NDArray[np.bool_] | None = None,
    wave: NDArray[np.float64] | None = None,
    added_right: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """gamma (R,) of the steady problem: each wake ring has the circulation of its
    trailing-edge ring (katz1991 §12.3, the steady trailing-edge condition, Eq. 12.19).
    `onset` (R, 3) is the fluid velocity relative to each collocation point without the
    induced part. Uses `geometry.normals` in the matrix and, on the right-hand side,
    `kinematic_normal(onset, geometry, lift)`: `onset . geometry.normals_kinematic` with no
    `lift`, part A of the lift corrections with a `RingLift` (design 6.2). The matrix does not
    change with `lift`. `wake.corners` (S, 4, 3): one wake ring for each strip.

    The wake core (design 19.15): `wake.core_m` (S, 4), the core radii of the wake rings
    (`straight_wake_core`), with `wake.part` (S,), the part of each wake ring; `point_part`
    (R,), the part of each collocation point. A wake with core radii and no `point_part` is
    refused (`InvalidGeometry`). The bound rings have no core.

    The patch of a junction (design 19.23, rule E): the triangles of `wake.junction` go into
    the matrix with `add_patch`, with the core radii `wake.patch_core_m`.

    `pose`: None (unbounded water), or the pose of the negative image (free-surface design
    5.2): the matrix of `steady_matrix` with the pose. The onset gets no image.

    `dry` (R,) or None: the dry rings of the cut at the calm-water plane (`reference.cut`,
    free-surface design 5.3): identity rows and zero columns in the matrix (`steady_matrix`)
    and a zero right side, so their circulation is 0 (also that of their straight wake).

    `wave` (R, R) or None: the wave columns of the free surface (`reference.waves.wave_matrix`,
    free-surface design 5.5), added to the matrix (`steady_matrix`).

    `added_right` (R,) or None: added to the right side before the dry rows (the flow of the
    pods, `pod_flow`)."""
    matrix = steady_matrix(geometry, te_ring, wake, point_part=point_part, pose=pose, dry=dry,
                           wave=wave)
    right = -kinematic_normal(np.asarray(onset, dtype=np.float64), geometry, lift)
    if added_right is not None:
        right = right + added_right
    if dry is not None:
        right[dry] = 0.0
    return np.linalg.solve(matrix, right)


def steady_matrix(
    geometry: Geometry,
    te_ring: ArrayLike,
    wake: StepWake,
    *,
    point_part: ArrayLike | None = None,
    pose: Pose | None = None,
    dry: NDArray[np.bool_] | None = None,
    wave: NDArray[np.float64] | None = None,
) -> NDArray[np.float64]:
    """The matrix (R, R) of `solve_steady`: the bound rings, each wake ring of `wake` added to
    the column of its trailing-edge ring, and the patch of the junction (`add_patch`). Part B
    of the lift corrections solves it again with other right sides (`simulator.captive_solve`).
    A wake with core radii and no `point_part` is refused (`InvalidGeometry`).

    `pose`: None (unbounded water), or the pose of the negative image (free-surface design
    5.2): then the same matrix with the targets of `image_targets` (the mirrored collocation
    points, which keep the part of their real point, and `-M n`) is added: the image of the
    bound rings, of the straight wake and of the patch.

    `dry` (R,) or None: the dry rings of the cut (`reference.cut.dry_rows`, free-surface
    design 5.3), made identity rows and zero columns after all the sums (the bound rings, the
    straight wake, the patch and the image).

    `wave` (R, R) or None: the wave columns of the free surface (`reference.waves.wave_matrix`,
    free-surface design 5.5: in the steady solve the wave part is in the matrix, with no lag),
    added after the image and before the dry rows. The image sum of this function gets no
    wave columns: the wave part acts at the real collocation points only."""
    check_point_part("solve_steady", wake, point_part)
    matrix = assemble(geometry.collocation, geometry.normals, geometry.corners)
    velocity = ring_velocity(
        geometry.collocation, wake.corners, core_m=wake.core_m,
        point_part=None if wake.core_m is None else point_part, ring_part=wake.part,
    )
    wake_normal = np.einsum("ksx,kx->ks", velocity, geometry.normals)
    # Add each wake column to the column of its trailing-edge ring. `np.add.at` adds each one
    # also for a repeated index (`+=` with a fancy index adds a repeated index only once).
    np.add.at(matrix.T, np.asarray(te_ring, dtype=np.int64), wake_normal.T)
    add_patch(matrix, geometry, te_ring, wake, point_part=point_part)
    if pose is not None:
        matrix += steady_matrix(image_targets(pose, geometry), te_ring, wake,
                                point_part=point_part)
    if wave is not None:
        matrix += wave
    if dry is not None:
        dry_rows(matrix, dry)
    return matrix


@dataclass(frozen=True, eq=False)
class RingLift:
    """Part A of the lift corrections at one step, for each ring (R,) (lift-corrections design
    6.2). Each value of a ring is the value of its strip.

    - `normals_kinematic` (R, 3): `Geometry.normals` turned by `f_d * delta` about the moved
      hinge axis for a ring behind a hinge (`delta` the flap angle); `Geometry.normals_kinematic`
      for the other rings.
    - `flap_factor` (R,): `f_d` of the strip (1 for a strip with no flap). The flap rate of
      `step.collocation_onset` is multiplied by it.
    - `scale` (R,): `f_s` of the strip.
    - `incidence_rad` (R,): the added incidence `alpha_0p - alpha_0v` of the strip.
    - `speed_ms` (R,): the speed of the flow at the strip point (the speed of the drag read).

    A record is a computed value: it compares and hashes by identity.
    """

    normals_kinematic: NDArray[np.float64]
    flap_factor: NDArray[np.float64]
    scale: NDArray[np.float64]
    incidence_rad: NDArray[np.float64]
    speed_ms: NDArray[np.float64]


def ring_lift(
    layout: Layout,
    geometry: Geometry,
    factors: StripFactors,
    speed_ms: ArrayLike,
    flap: ArrayLike,
) -> RingLift:
    """The `RingLift` of a step from the factors of the strips (`lift_tables.read_factors`),
    the speed `speed_ms` (S,) of the flow at each strip point and the flap angles `flap` (F,),
    rad, in the order of `Layout.flap_signals`.

    The flap (`walree1999` eq. 2.83, `f_d` is `f_delta`; with `f_s` from the scale this gives
    eq. 2.88, `delta_e = f_a f_t f_delta delta`): the normal of a ring behind a hinge, or of
    any ring of a moving panel (about its pivot; its `f_d` is 1, SiFly design 8.4), turns by
    `f_d * delta` about `geometry.hinge_axis` of its flap, by the Rodrigues rule of
    `Layout.geometry`. A ring with no flap keeps `geometry.normals_kinematic`."""
    strip = layout.ring_strip
    flap_factor = np.asarray(factors.f_d, dtype=np.float64)[strip]
    flapped = layout.ring_flap >= 0
    # One zero row after the flap rows: the index -1 of a ring with no flap reads it.
    angle = np.append(np.asarray(flap, dtype=np.float64), 0.0)[layout.ring_flap]
    beta = (flap_factor * angle)[:, None]
    axis = np.vstack((geometry.hinge_axis, np.zeros((1, 3))))[layout.ring_flap]
    normals = geometry.normals
    # Rodrigues: n cos(b) + (k x n) sin(b) + k (k . n) (1 - cos(b)).
    turned = (
        normals * np.cos(beta)
        + np.cross(axis, normals) * np.sin(beta)
        + axis * np.sum(axis * normals, axis=1, keepdims=True) * (1.0 - np.cos(beta))
    )
    kinematic = np.where(flapped[:, None], turned, geometry.normals_kinematic)
    return RingLift(
        normals_kinematic=kinematic,
        flap_factor=flap_factor,
        scale=np.asarray(factors.f_s, dtype=np.float64)[strip],
        incidence_rad=np.asarray(factors.incidence_rad, dtype=np.float64)[strip],
        speed_ms=np.asarray(speed_ms, dtype=np.float64)[strip],
    )


def kinematic_normal(
    onset: NDArray[np.float64], geometry: Geometry, lift: RingLift | None
) -> NDArray[np.float64]:
    """The kinematic part of the normal velocity at each collocation point (R,); the right side
    is its negative plus the wake part.

    With no `lift`: `onset . geometry.normals_kinematic` (`katz1991` Eq. 13.145).

    With a `RingLift` (part A, lift-corrections design 6.2; `walree1999` eq. 2.86 to 2.88):
    `scale * (onset . lift.normals_kinematic + speed_ms * incidence_rad)`. The added incidence
    is a normal velocity toward the upper side (the side of `normals`), equal to a rise of the
    strip incidence by `incidence_rad` (test `test_added_incidence_equals_a_turn_of_the_onset`).

    Choices with no source (design 6.2):
    - The added incidence is one uniform normal velocity on all rings of a strip, in place of a
      scaled camber line. The 2-D lift is the same; the chordwise load shape is not. Cost if
      wrong: the chordwise load (the hinge moment and the pitch moment of a strip) moves.
    - `scale` applies to the whole onset (the body motion, the gust, the joint motion and the
      flap rate): the slope of the section applies to each change of incidence,
      quasi-steady. Cost if wrong: the damping that the controller and `linearize` see moves.
    - The wake part of the right side gets no factor (the caller adds it): `walree1999` eq. 2.88
      corrects the incidence of the section, the wake velocity is induced. Cost if wrong: the
      lift of a foil in the wake of another foil moves.
    """
    if lift is None:
        return np.sum(onset * geometry.normals_kinematic, axis=1)
    return lift.scale * (
        np.sum(onset * lift.normals_kinematic, axis=1) + lift.speed_ms * lift.incidence_rad
    )
