"""Loads: the forces of the bound segments and of the rings, by strip, by part and in total.

Force of a bound segment (`walree1999` eq. 4.63 to 4.65; `alvarez2024a` eq. 14 to 15):
`rho * V x (gamma_net * (seg_end - seg_start))`, with `V` the fluid velocity relative to the
body at the middle of the segment and `gamma_net = gamma[seg_plus] - gamma[seg_minus]`. A
segment runs in the loop direction of its ring `seg_plus` (`Layout.seg_plus`). With this rule
a leading segment with positive `gamma` (`hs.CONVENTIONS.gamma_sign`) in a forward motion
(`V` toward -x) gives a force toward the upper side: for a level part, `(-x) x (+y) = -z`.

Unsteady force of a ring (`walree1999` eq. 4.68; `alvarez2024a` §II.D.3):
`rho * dgamma/dt * area * normals`, toward the upper side for a growing lift circulation
(`katz1991` Eq. 13.36 has the same sign for the two terms). It acts at the collocation point.
The caller gives `dgamma/dt` (a backward difference in the march: `walree1999` eq. 4.69).

The wake core (design 19.15): with `wake_core_m`, the wake segments have the solid-body core of
`walree1999` §5.2 at the segment middles of the other lifting parts. The source applies the core
at control points only; the same core at the middles of the bound segments is a choice of this
design with no source (the loads use the velocity field of the flow condition; design 19.16).

The junction core (design 19.17, rule C; no source, the reference is the flat T of design
19.17): with `junction_core` above 0, a bound segment of a ring of another lifting part has the
same core law at the middle of a chordwise bound segment, with the smaller of the radii of the
two segments (`kernels.bound_core`). Design 19.19, decision 1 (no source): the middle of a
leading segment gets no junction core. The core acts at the load points only: the circulation
does not change.

The wake at a junction (design 19.23, rule E; `willis2006` §4.1): with `junction`, the path of
a patch counts in the net circulation of the chordwise bound segments of the other part that it
covers, and the patch triangles are in the induced velocity, with the core of a trailing segment
at the middles of the other parts (`kernels.patch_core`).

The free-stream force of a part (`free_stream_force`; `katz1991` §3.11, Eq. 3.113, summed over
the strips as in §8.1.3, Eq. 8.19: the Kutta-Joukowski force of the free stream on the
circulation of the trailing edge) is not a load:
the force check compares it with the near-field force of the part (design 19.19, decision 2).
The force check is a diagnostic value for the record of stage 2a, with no limit and no health
line (design 19.21).

Moments are about the body origin. All forces and moments are in body axes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.kernels import bound_core, induced_velocity


@dataclass(frozen=True, eq=False)
class Loads:
    """The loads at one time, body axes, N and N m.

    - `segment_force_n` (M, 3): the Kutta-Joukowski force of each bound segment.
    - `ring_unsteady_n` (R, 3): the unsteady force of each ring.
    - `strip_force_n` (S, 3): the forces of the segments and rings of each strip.
    - `part_wrench` (parts, 6): force and moment about the body origin of each part, in the
      order of `Layout.part_names`. `total_wrench` (6,): their sum.

    The arrays are read-only. A loads record is a computed value: it compares and hashes by
    identity.
    """

    segment_force_n: NDArray[np.float64]
    ring_unsteady_n: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    total_wrench: NDArray[np.float64]


def _sum_by(
    index: NDArray[np.int64], values: NDArray[np.float64], count: int
) -> NDArray[np.float64]:
    """Sum of the rows of `values` (N, K) with the same `index` (N,): (count, K)."""
    return np.stack(
        [np.bincount(index, weights=values[:, k], minlength=count) for k in range(values.shape[1])],
        axis=1,
    ).reshape(count, values.shape[1])


def _wake_core(
    layout: Layout, wake_core_m: ArrayLike | None, wake_rings: int
) -> tuple[NDArray[np.float64], NDArray[np.int64]] | None:
    """The core radii (W, 4) and the parts (W,) of the wake rings (`loads`), or None when
    `wake_core_m` is None."""
    if wake_core_m is None:
        return None
    radius = np.asarray(wake_core_m, dtype=np.float64)
    strips = len(layout.te_ring)
    if radius.shape != (wake_rings, 4) or wake_rings % strips:
        raise InvalidGeometry(
            f"loads: wake_core_m has the shape {radius.shape} for {wake_rings} wake rings of "
            f"{strips} strips; give ({wake_rings}, 4) for a whole number of rows",
            data={"field": "wake_core_m", "value": list(radius.shape)},
        )
    return radius, np.tile(layout.strip_part, wake_rings // strips)


def _induced(
    layout: Layout,
    geometry: Geometry,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    wake: NDArray[np.float64],
    wake_gamma: NDArray[np.float64],
    wake_core: tuple[NDArray[np.float64], NDArray[np.int64]] | None,
    junction_core: float,
) -> NDArray[np.float64]:
    """The velocity (M, 3) that the bound rings and the wake rings induce at the segment
    middles `middle` (`loads`)."""
    seg_part = layout.ring_part[layout.seg_plus]
    many = np.unique(layout.ring_part).size > 1
    if junction_core > 0.0 and many:
        ring_core, point_core = bound_core(
            geometry.corners, layout.ring_part, layout.te_ring, geometry.seg_start,
            geometry.seg_end, layout.seg_plus, layout.seg_minus, layout.seg_chordwise,
            junction_core,
        )
        bound = induced_velocity(
            middle, geometry.corners, strength, core_m=ring_core, point_part=seg_part,
            ring_part=layout.ring_part, point_core_m=point_core,
        )
        if wake_core is None:
            return bound + induced_velocity(middle, wake, wake_gamma)
        return bound + induced_velocity(
            middle, wake, wake_gamma, core_m=wake_core[0], point_part=seg_part,
            ring_part=wake_core[1],
        )
    corners = np.concatenate((geometry.corners, wake))
    circulation = np.concatenate((strength, wake_gamma))
    if wake_core is None:
        return induced_velocity(middle, corners, circulation)
    rings = len(layout.ring_part)
    return induced_velocity(
        middle, corners, circulation, core_m=np.concatenate((np.zeros((rings, 4)), wake_core[0])),
        point_part=seg_part, ring_part=np.concatenate((layout.ring_part, wake_core[1])),
    )


def _from_patch(
    layout: Layout,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    junction: JunctionWake,
    patch_core_m: ArrayLike | None,
) -> NDArray[np.float64]:
    """The velocity (M, 3) that the patch triangles of `junction` induce at the segment middles
    `middle` (`loads`): each triangle has the circulation of the trailing-edge ring of its
    strip; with `patch_core_m` (P, 4) the core acts at the middles of the other parts."""
    triangle_gamma = strength[layout.te_ring[junction.patch_strip]]
    if patch_core_m is None:
        return induced_velocity(middle, junction.patch_corners, triangle_gamma)
    return induced_velocity(
        middle, junction.patch_corners, triangle_gamma, core_m=patch_core_m,
        point_part=layout.ring_part[layout.seg_plus],
        ring_part=layout.strip_part[junction.patch_strip],
    )


def loads(
    layout: Layout,
    geometry: Geometry,
    gamma: ArrayLike,
    gamma_rate: ArrayLike,
    onset_at: Callable[[NDArray[np.float64]], ArrayLike],
    wake_corners: ArrayLike,
    wake_gamma: ArrayLike,
    density_kgm3: float,
    middle_velocity: ArrayLike | None = None,
    *,
    wake_core_m: ArrayLike | None = None,
    junction_core: float = 0.0,
    junction: JunctionWake | None = None,
    patch_core_m: ArrayLike | None = None,
) -> Loads:
    """The loads of the bound rings with circulation `gamma` (R,) in m^2/s and its rate
    `gamma_rate` (R,) in m^2/s^2 at `geometry`, for the fluid density `density_kgm3`.

    `onset_at(points) -> (P, 3)`: the fluid velocity relative to the body at `points` without
    the induced part. The velocity at the middle of each bound segment adds the velocity of all
    bound rings and all wake rings (`wake_corners` (W, 4, 3), `wake_gamma` (W,)), in chunks
    (`kernels.induced_velocity`). The middle of a segment is on the line of that segment, so the
    rings that share it give no velocity from it (`kernels.CUTOFF`).

    `middle_velocity` (M, 3), m/s, or None (zero): the velocity of the middle of each bound
    segment relative to the body, from the motion of its group (a joint that turns). The
    velocity of the fluid relative to the middle is the onset minus this velocity.

    `wake_core_m` (W, 4), m, or None (no core): the core radii of the wake rings
    (`kernels.straight_wake_core`, `kernels.march_wake_core`). The wake is then a whole number of
    rows of S strips (wake ring w is of strip w % S): the part of wake ring w is
    `layout.strip_part[w % S]`, the part of the middle of segment m is
    `layout.ring_part[layout.seg_plus[m]]`. A wake segment has its core at a middle of another
    part only (design 19.15, item 3). A `wake_core_m` that is not (W, 4), or a W that is not a
    whole number of rows, is refused (`InvalidGeometry`).

    `junction_core`: `delta_v` of the junction core (design 19.17, rule C; no source, the
    reference is the flat T of design 19.17), 0 or more (`hs.Lattice.wake_core`). When it is
    above 0 and `layout.ring_part` holds more than one value, the bound rings are in one call
    of `kernels.induced_velocity` with the radii of `kernels.bound_core` at `geometry` (the
    radius of a pair is the smaller of the two segments), and the wake rings are in a second
    call. Else the bound rings and the wake rings are in one call, the bound rings with no
    core. The core acts at the load points of the chordwise segments only (design 19.19,
    decision 1; no source): a leading segment gets the velocity with no junction core, to the
    round-off of the order of the sum. A value that is not a finite number of 0 or more is
    refused (`InvalidGeometry`).

    `junction` (design 19.23, rule E), or None (no junction): the wake geometry of the
    junctions at `geometry` (`junction.junction_wake`). The path of a patch is on chordwise
    bound segments of the other part: the net circulation of segment `seg_index[k]` adds
    `seg_weight[k] * gamma[te_ring[seg_strip[k]]]`. The patch triangles are in the induced
    velocity with the circulation of the trailing-edge ring of their strip. `patch_core_m`
    (P, 4) or None (no core): the core radii of the triangles (`kernels.patch_core`), at the
    middles of the other parts only. A junction with a patch, a `wake_core_m` and no
    `patch_core_m` is refused (`InvalidGeometry`): the solve puts the core of the wake on the
    patch too, and the loads must have the same patch as the solve.

    Strip forces: a chordwise segment between two neighbour strips gives half its force to each
    of them (`Layout.seg_strip`, `Layout.seg_strip_other`); a leading segment and a segment at a
    tip give all of it to their strip. Each ring gives its unsteady force to its strip.
    """
    factor = float(junction_core)
    if not (np.isfinite(factor) and factor >= 0.0):
        raise InvalidGeometry(
            f"loads: junction_core={factor:g} is not a finite number of 0 or more; give 0 (no "
            "core) or more",
            data={"field": "junction_core", "value": factor},
        )
    patched = junction is not None and len(junction.patch_strip) > 0
    if patched and wake_core_m is not None and patch_core_m is None:
        raise InvalidGeometry(
            "loads: a junction with a patch and wake_core_m but no patch_core_m; the solve puts "
            "the core of the wake on the patch: give patch_core_m (kernels.patch_core)",
            data={"field": "patch_core_m", "value": None},
        )
    rho = float(density_kgm3)
    strength = np.asarray(gamma, dtype=np.float64)
    rate = np.asarray(gamma_rate, dtype=np.float64)
    wake = np.asarray(wake_corners, dtype=np.float64).reshape(-1, 4, 3)

    minus = np.where(layout.seg_minus >= 0, strength[layout.seg_minus], 0.0)
    net = strength[layout.seg_plus] - minus
    start, end = geometry.seg_start, geometry.seg_end
    middle = 0.5 * (start + end)
    wake_core = _wake_core(layout, wake_core_m, len(wake))
    velocity = np.asarray(onset_at(middle), dtype=np.float64) + _induced(
        layout, geometry, middle, strength, wake, np.asarray(wake_gamma, dtype=np.float64),
        wake_core, factor,
    )
    if junction is not None and patched:
        velocity += _from_patch(layout, middle, strength, junction, patch_core_m)
        np.add.at(
            net, junction.seg_index,
            junction.seg_weight * strength[layout.te_ring[junction.seg_strip]],
        )
    if middle_velocity is not None:
        velocity -= np.asarray(middle_velocity, dtype=np.float64)
    segment_force = rho * np.cross(velocity, net[:, None] * (end - start))
    unsteady = rho * (rate * layout.area_m2)[:, None] * geometry.normals

    strips = len(layout.te_ring)
    parts = len(layout.part_names)
    shared = layout.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)[:, None] * segment_force
    strip_force = (
        _sum_by(layout.seg_strip, share, strips)
        + _sum_by(layout.seg_strip_other[shared], share[shared], strips)
        + _sum_by(layout.ring_strip, unsteady, strips)
    )
    moment = _sum_by(
        layout.ring_part[layout.seg_plus], np.cross(middle, segment_force), parts
    ) + _sum_by(layout.ring_part, np.cross(geometry.collocation, unsteady), parts)
    part_wrench = np.concatenate(
        (_sum_by(layout.strip_part, strip_force, parts), moment), axis=1
    )
    return Loads(
        segment_force_n=read_only(segment_force, np.float64),
        ring_unsteady_n=read_only(unsteady, np.float64),
        strip_force_n=read_only(strip_force, np.float64),
        part_wrench=read_only(part_wrench, np.float64),
        total_wrench=read_only(part_wrench.sum(axis=0), np.float64),
    )


def free_stream_force(
    layout: Layout,
    geometry: Geometry,
    gamma: ArrayLike,
    onset_velocity: ArrayLike,
    density_kgm3: float,
    lead: ArrayLike,
) -> NDArray[np.float64]:
    """The free-stream force of each lifting part, body axes, N: (parts, 3) in the order of
    `Layout.part_names`.

    `rho * U x sum over the strips of the part of gamma[te_ring] * (lead_1 - lead_0)`, with `U`
    = `onset_velocity` (3,), the fluid velocity relative to the body (`-nu[:3]` of a captive
    case), `gamma` (R,) the circulation of the bound rings at `geometry`, and `lead` (S, 2, 3)
    the start corners of the wake of each strip (`JunctionWake.lead`: at a junction the wake of
    the part that ends ahead starts at the common point, design 19.23, rule E). `lead` has no
    default: the caller gives `junction.lead` (with rule E), or the trailing-edge nodes
    `geometry.te_nodes` where it wants the force on the trailing edge (no rule E). It is the
    Kutta-Joukowski force of the free stream on the circulation that each strip sheds
    (`katz1991` §3.11, Eq. 3.113, `F = rho Q_inf x Gamma` for a unit width, summed over the span
    as in §8.1.3, Eq. 8.19, `L = rho Q_inf int Gamma(y) dy`); it has no part along `U`. It is
    not a load: the force check (`sim.simulator.force_check_differences`, a diagnostic for the
    record: design 19.21) uses it.
    """
    strength = np.asarray(gamma, dtype=np.float64)[layout.te_ring]
    start = np.asarray(lead, dtype=np.float64)
    side = start[:, 1] - start[:, 0]
    shed = _sum_by(layout.strip_part, strength[:, None] * side, len(layout.part_names))
    onset = np.asarray(onset_velocity, dtype=np.float64).reshape(3)
    return float(density_kgm3) * np.cross(onset, shed)
