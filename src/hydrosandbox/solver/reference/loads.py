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

The wake core (design 19.15): with `StepWake.core_m`, the wake segments have the solid-body core of
`walree1999` §5.2 at the segment middles of the other lifting parts. The source applies the core
at control points only; the same core at the middles of the bound segments is a choice of this
design with no source (the loads use the velocity field of the flow condition; design 19.16).

The junction core (design 19.17, rule C; no source, the reference is the flat T of design
19.17): with `junction_core` above 0, a bound segment of a ring of another lifting part has the
same core law at the middle of a chordwise bound segment, with the smaller of the radii of the
two segments (`kernels.bound_core`). Design 19.19, decision 1 (no source): the middle of a
leading segment gets no junction core. The core acts at the load points only: the circulation
does not change.

The wake at a junction (design 19.23, rule E; `willis2006` §4.1): with `StepWake.junction`, the
path of a patch counts in the net circulation of the chordwise bound segments of the other part
that it covers, and the patch triangles are in the induced velocity, with the core of a trailing
segment at the middles of the other parts (`kernels.patch_core`).

The free-stream force of a part (`free_stream_force`; `katz1991` §3.11, Eq. 3.113, summed over
the strips as in §8.1.3, Eq. 8.19: the Kutta-Joukowski force of the free stream on the
circulation of the trailing edge) is not a load:
the force check compares it with the near-field force of the part (design 19.19, decision 2).
The force check is a diagnostic value for the record of stage 2a, with no limit and no health
line (design 19.21).

The moment of each flap about its hinge axis (`flap_moments`, design "The check value of the
lattice") is a check value: nothing but the output reads it. It does not change a sum of the
loads.

The negative image about the calm-water plane (free-surface design 5.2, `reference.image`):
with a `Pose`, the velocity at the segment middles also has the image of the bound rings, the
wake rings and the patch triangles, `-M v(x~)` at the mirrored middles. A mirrored middle keeps
the part and the core radius of its real middle.

The own image of a strut segment (2027-01-01): the middle of a chordwise bound segment of a strut
gets no velocity from the image of its own segment (left out by its index, as the segment itself,
`layout.own_image_segments`). That velocity grows as 1 / depth, with a force along the span
of the strut. SOURCE for the limit: `hydrofoilhandbook1954vol2` chapter 7 (a strut at the surface
is one half of an anti-symmetric wing) and `navalhydro1990` (Newman and Xu): the spanwise lift is
zero at the surface, so an end at the surface has no edge force. The lattice keeps a circulation in
its last strip at each depth of the end, so it cannot give that limit. To leave the pair out has no
source. Cost if wrong: the force of the pair, `rho gamma^2 L / (4 pi d)` with `d` the depth of
the segment: 0.13 kN of 50 kN on the POC rudder (1.8 m2/s, 0.17 m) with its end one strip width
(0.33 m) deep. Before, an end 1.7e-6 to 9e-6 m deep gave 28.6 MN. The circulation does not change:
in the flow condition the segment and its image cancel at the plane. The spanwise segments and the
foils keep the image of each segment.

Moments are about the body origin (the moment of a flap: about its hinge axis). All forces and
moments are in body axes.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import (
    Geometry,
    Layout,
    own_image_segments,
    own_segments,
    read_only,
)
from hydrosandbox.solver.reference.image import image_velocity
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.kernels import bound_core, induced_velocity
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.surface import Pose


@dataclass(frozen=True, eq=False)
class Loads:
    """The loads at one time, body axes, N and N m.

    - `segment_force_n` (M, 3): the Kutta-Joukowski force of each bound segment.
    - `segment_velocity_ms` (M, 3): the velocity of the water against the middle of each bound
      segment, with the induced part.
    - `ring_unsteady_n` (R, 3): the unsteady force of each ring.
    - `strip_force_n` (S, 3): the forces of the segments and rings of each strip.
    - `part_wrench` (parts, 6): force and moment about the body origin of each part, in the
      order of `Layout.part_names`. `total_wrench` (6,): their sum.
    - `flap_moment_nm` (F,): the moment of the rings behind the hinge of each flap about its
      hinge axis, or of all rings of a moving panel about its pivot, positive toward a positive
      flap angle, in the order of `Layout.flap_signals` (`flap_moments`).

    The arrays are read-only. A loads record is a computed value: it compares and hashes by
    identity.
    """

    segment_force_n: NDArray[np.float64]
    segment_velocity_ms: NDArray[np.float64]
    ring_unsteady_n: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    total_wrench: NDArray[np.float64]
    flap_moment_nm: NDArray[np.float64]


def sum_by(
    index: NDArray[np.int64], values: NDArray[np.float64], count: int
) -> NDArray[np.float64]:
    """Sum of the rows of `values` (N, K) with the same `index` (N,): (count, K)."""
    return np.stack(
        [np.bincount(index, weights=values[:, k], minlength=count) for k in range(values.shape[1])],
        axis=1,
    ).reshape(count, values.shape[1])


def _induced(
    layout: Layout,
    geometry: Geometry,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    wake: StepWake,
    wake_gamma: NDArray[np.float64],
    junction_core: float,
    pose: Pose | None = None,
) -> NDArray[np.float64]:
    """The velocity (M, 3) that the bound rings and the wake rings of `wake` induce at the
    segment middles `middle` (`loads`). With a `pose`, also that of their image (module
    docstring)."""
    own, own_image = (np.where(ring >= 0, 4 * ring + side, -1)
                      for ring, side in (own_segments(layout), own_image_segments(layout)))
    velocity = _bound_and_wake(layout, geometry, middle, strength, wake, wake_gamma,
                               junction_core, own=own)
    if pose is None:
        return velocity
    return velocity + image_velocity(pose, middle, partial(
        _bound_and_wake, layout, geometry, strength=strength, wake=wake, wake_gamma=wake_gamma,
        junction_core=junction_core, own=own_image))


def _bound_and_wake(
    layout: Layout,
    geometry: Geometry,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    wake: StepWake,
    wake_gamma: NDArray[np.float64],
    junction_core: float,
    *,
    own: NDArray[np.int64] | None = None,
) -> NDArray[np.float64]:
    """The velocity (M, 3) of the real bound rings and wake rings at the points `middle` (M, 3),
    with the parts and the core radii of the segment middles of `layout` (`_induced`). `own`
    (M, 2) or None: the flat indices `4 q + k` of the segments of the bound rings that give no
    velocity at each middle (`kernels.induced_velocity`, `skip`): the own segments at the real
    middles, those of `layout.own_image_segments` at their image."""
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
            ring_part=layout.ring_part, point_core_m=point_core, skip=own,
        )
        if wake.core_m is None:
            return bound + induced_velocity(middle, wake.corners, wake_gamma)
        return bound + induced_velocity(
            middle, wake.corners, wake_gamma, core_m=wake.core_m, point_part=seg_part,
            ring_part=wake.part,
        )
    corners = np.concatenate((geometry.corners, wake.corners))
    circulation = np.concatenate((strength, wake_gamma))
    # `StepWake`: `core_m` and `part` come together (the second test is for the type check).
    if wake.core_m is None or wake.part is None:
        return induced_velocity(middle, corners, circulation, skip=own)
    rings = len(layout.ring_part)
    return induced_velocity(
        middle, corners, circulation, core_m=np.concatenate((np.zeros((rings, 4)), wake.core_m)),
        point_part=seg_part, ring_part=np.concatenate((layout.ring_part, wake.part)), skip=own,
    )


def _from_patch(
    layout: Layout,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    junction: JunctionWake,
    wake: StepWake,
    pose: Pose | None = None,
) -> NDArray[np.float64]:
    """The velocity (M, 3) that the patch triangles of `junction` induce at the segment middles
    `middle` (`loads`): each triangle has the circulation of the trailing-edge ring of its
    strip; with `wake.patch_core_m` (P, 4) the core acts at the middles of the other parts.
    With a `pose`, also that of their image (module docstring)."""
    velocity = _patch_at(layout, middle, strength, junction, wake)
    if pose is None:
        return velocity
    return velocity + image_velocity(pose, middle, partial(
        _patch_at, layout, strength=strength, junction=junction, wake=wake))


def _patch_at(
    layout: Layout,
    middle: NDArray[np.float64],
    strength: NDArray[np.float64],
    junction: JunctionWake,
    wake: StepWake,
) -> NDArray[np.float64]:
    """The velocity (M, 3) of the real patch triangles at the points `middle` (M, 3), with the
    parts of the segment middles of `layout` (`_from_patch`)."""
    triangle_gamma = strength[layout.te_ring[junction.patch_strip]]
    if wake.patch_core_m is None:
        return induced_velocity(middle, junction.patch_corners, triangle_gamma)
    return induced_velocity(
        middle, junction.patch_corners, triangle_gamma, core_m=wake.patch_core_m,
        point_part=layout.ring_part[layout.seg_plus], ring_part=wake.patch_part,
    )


def segment_middles(geometry: Geometry) -> NDArray[np.float64]:
    """The middles (M, 3) of the bound segments of `geometry`: the load points of `loads`. The
    caller of `loads` gives the onset at these points (`middle_onset`)."""
    return 0.5 * (geometry.seg_start + geometry.seg_end)


def loads(
    layout: Layout,
    geometry: Geometry,
    gamma: ArrayLike,
    gamma_rate: ArrayLike,
    middle_onset: ArrayLike,
    wake: StepWake,
    wake_gamma: ArrayLike,
    density_kgm3: float,
    middle_velocity: ArrayLike | None = None,
    *,
    junction_core: float = 0.0,
    pose: Pose | None = None,
    ring_wet: ArrayLike | None = None,
    wave_velocity: ArrayLike | None = None,
) -> Loads:
    """The loads of the bound rings with circulation `gamma` (R,) in m^2/s and its rate
    `gamma_rate` (R,) in m^2/s^2 at `geometry`, for the fluid density `density_kgm3`.

    `middle_onset` (M, 3), m/s: the fluid velocity relative to the body at the middles of the
    bound segments (`segment_middles`) without the induced part. The caller makes it with the
    onset function of its step (design 19.25, decision 5). The velocity at the middle of each
    bound segment adds the velocity of all bound rings and all wake rings (`wake.corners`
    (W, 4, 3), `wake_gamma` (W,)), in chunks (`kernels.induced_velocity`). The middle of a
    segment is on the line of that segment, so the rings that share it give no velocity from it:
    they are left out by their index (`layout.own_segments`, ruling P9 of the stage 2b plan, as
    the Warp engine does), not by the cut-off `kernels.CUTOFF`, which fails for a segment shorter
    than about 3e-5 m (round-off of the middle).

    `middle_velocity` (M, 3), m/s, or None (zero): the velocity of the middle of each bound
    segment relative to the body, from the motion of its group (a joint that turns). The
    velocity of the fluid relative to the middle is the onset minus this velocity.

    The wake core (design 19.15): `wake.core_m` (W, 4), m, or None (no core), the core radii of
    the wake rings (`kernels.straight_wake_core`, `kernels.march_wake_core`), and `wake.part`
    (W,), the part of each wake ring. The part of the middle of segment m is
    `layout.ring_part[layout.seg_plus[m]]`. A wake segment has its core at a middle of another
    part only (design 19.15, item 3). `StepWake` checks the shapes.

    `junction_core`: `delta_v` of the junction core (design 19.17, rule C; no source, the
    reference is the flat T of design 19.17), 0 or more (`hs.Solve.wake_core`). When it is
    above 0 and `layout.ring_part` holds more than one value, the bound rings are in one call
    of `kernels.induced_velocity` with the radii of `kernels.bound_core` at `geometry` (the
    radius of a pair is the smaller of the two segments), and the wake rings are in a second
    call. Else the bound rings and the wake rings are in one call, the bound rings with no
    core. The core acts at the load points of the chordwise segments only (design 19.19,
    decision 1; no source): a leading segment gets the velocity with no junction core, to the
    round-off of the order of the sum. A value that is not a finite number of 0 or more is
    refused (`InvalidGeometry`).

    The wake at a junction (design 19.23, rule E): `wake.junction`, or None (no junction), the
    wake geometry of the junctions at `geometry` (`junction.junction_wake`). The path of a patch
    is on chordwise bound segments of the other part: the net circulation of segment
    `seg_index[k]` adds `seg_weight[k] * gamma[te_ring[seg_strip[k]]]`. The patch triangles are
    in the induced velocity with the circulation of the trailing-edge ring of their strip.
    `wake.patch_core_m` (P, 4) or None (no core): the core radii of the triangles
    (`kernels.patch_core`), with `wake.patch_part` (P,), at the middles of the other parts only.
    `StepWake` refuses a patch with a wake core and no patch core: the solve puts the core of
    the wake on the patch, and the loads must have the same patch as the solve.

    `pose`: None (unbounded water), or the pose of the negative image (free-surface design
    5.2): the velocity at the middles then also has the image of the bound rings, the wake rings
    and the patch triangles (module docstring). The force rules do not change.

    `ring_wet` (R,) or None: the panel area of each ring at the step over its rest area
    (`reference.cut.Cut.ring_wet`, free-surface design 5.3). With a value the unsteady force of
    a ring uses the area `Layout.area_m2 * ring_wet` (a laid-out strut ring, or 0 for a dry
    ring). None: the rest area.

    `wave_velocity` (M, 3) or None: the velocity of the wave part of the free surface at the
    segment middles (`reference.waves.wave_velocity` with the circulation of this solve,
    free-surface design 5.5). It is added to the velocity at the middles, as the image: so the
    wave lift and the wave drag come out of the same force rule (`walree1999` eq. 2.65-2.69).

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
    rho = float(density_kgm3)
    strength = np.asarray(gamma, dtype=np.float64)
    rate = np.asarray(gamma_rate, dtype=np.float64)

    minus = np.where(layout.seg_minus >= 0, strength[layout.seg_minus], 0.0)
    net = strength[layout.seg_plus] - minus
    start, end = geometry.seg_start, geometry.seg_end
    middle = segment_middles(geometry)
    velocity = np.asarray(middle_onset, dtype=np.float64) + _induced(
        layout, geometry, middle, strength, wake, np.asarray(wake_gamma, dtype=np.float64),
        factor, pose,
    )
    junction = wake.junction
    if junction is not None and wake.patched:
        velocity += _from_patch(layout, middle, strength, junction, wake, pose)
        np.add.at(
            net, junction.seg_index,
            junction.seg_weight * strength[layout.te_ring[junction.seg_strip]],
        )
    if wave_velocity is not None:
        velocity += np.asarray(wave_velocity, dtype=np.float64)
    if middle_velocity is not None:
        velocity -= np.asarray(middle_velocity, dtype=np.float64)
    segment_force = rho * np.cross(velocity, net[:, None] * (end - start))
    area = layout.area_m2 if ring_wet is None else layout.area_m2 * np.asarray(ring_wet)
    unsteady = rho * (rate * area)[:, None] * geometry.normals

    strips = len(layout.te_ring)
    parts = len(layout.part_names)
    shared = layout.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)[:, None] * segment_force
    strip_force = (
        sum_by(layout.seg_strip, share, strips)
        + sum_by(layout.seg_strip_other[shared], share[shared], strips)
        + sum_by(layout.ring_strip, unsteady, strips)
    )
    moment = sum_by(
        layout.ring_part[layout.seg_plus], np.cross(middle, segment_force), parts
    ) + sum_by(layout.ring_part, np.cross(geometry.collocation, unsteady), parts)
    part_wrench = np.concatenate(
        (sum_by(layout.strip_part, strip_force, parts), moment), axis=1
    )
    return Loads(
        segment_force_n=read_only(segment_force, np.float64),
        segment_velocity_ms=read_only(velocity, np.float64),
        ring_unsteady_n=read_only(unsteady, np.float64),
        strip_force_n=read_only(strip_force, np.float64),
        part_wrench=read_only(part_wrench, np.float64),
        total_wrench=read_only(part_wrench.sum(axis=0), np.float64),
        flap_moment_nm=flap_moments(layout, geometry, segment_force, unsteady),
    )


def flap_moments(
    layout: Layout,
    geometry: Geometry,
    segment_force: NDArray[np.float64],
    unsteady: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The moment of the water on each flap about its hinge axis from the lattice loads (F,),
    N m, positive toward a positive flap angle (the trailing edge toward the lower side): the
    check value of design "The check value of the lattice". `segment_force` (M, 3) and
    `unsteady` (R, 3): the forces of the bound segments and of the rings of `loads` at
    `geometry`.

    1. The force of a ring (a call of the design: the design says "the force of each ring at
       the point where the engine applies it"; the engines keep a force for each bound
       segment, so the strip rule of the strip forces gives the segments to the rings): a
       leading segment gives all of its force to its ring `seg_plus`; a chordwise segment
       between two neighbour strips (`Layout.seg_strip_other` >= 0) gives half to
       `seg_plus` and half to `seg_minus`; a chordwise segment at a tip gives all of it to
       `seg_plus`. The unsteady force of a ring stays on that ring. So the forces of the rings
       of a strip add up to the strip force.
    2. Each force acts at the point where `loads` applies it for the part wrench: a segment
       force at the middle of the segment (`segment_middles`), an unsteady force at the
       collocation point.
    3. The moment of flap f is the sum, over the rings with `Layout.ring_flap` f, of
       `((r - a) x F) . e`, with `a` and `e` the hinge point and the hinge axis of the flap at
       the pose (`Geometry.hinge_point`, `Geometry.hinge_axis`). The axis has the sign of a
       positive flap angle (`Layout.hinge_axis`). For a moving panel the rings are all rings of
       the panel and the line is its pivot line. A chordwise segment on a spanwise edge of a
       flap counts half, on each edge.
    4. The sums: the segments by `seg_plus`, then the segments by `seg_minus`, then the rings,
       each in index order.

    The value has no viscous part. The lattice moves each ring node a quarter panel aft
    (`katz1991` §12.3), so with the hinge on a panel edge the leading segment of the first ring
    behind the hinge is a quarter panel behind the hinge: the vortex of the lumped-vortex
    element (`katz1991` §9.8). The sums of `loads` do not change."""
    flaps = len(layout.flap_signals)
    middle = segment_middles(geometry)
    point, axis = geometry.hinge_point, geometry.hinge_axis
    shared = layout.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)
    minus = np.where(shared, layout.ring_flap[np.maximum(layout.seg_minus, 0)], -1)

    def about(flap: NDArray[np.int64], at: NDArray[np.float64], force: NDArray[np.float64],
              weight: NDArray[np.float64]) -> NDArray[np.float64]:
        keep = flap >= 0
        index = flap[keep]
        arm = at[keep] - point[index]
        value = weight[keep] * np.einsum("ix,ix->i", np.cross(arm, force[keep]), axis[index])
        return np.bincount(index, weights=value, minlength=flaps)

    total = (
        about(layout.ring_flap[layout.seg_plus], middle, segment_force, share)
        + about(minus, middle, segment_force, share)
        + about(layout.ring_flap, geometry.collocation, unsteady,
                np.ones(len(layout.ring_flap)))
    )
    return read_only(total.reshape(flaps), np.float64)


def strip_moments(layout: Layout, geometry: Geometry, out: Loads) -> NDArray[np.float64]:
    """The moment (S, 3) about the body origin of the lattice loads of each strip, N m: the
    moment of `Loads.strip_force_n`, from the loads `out` of `loads` at `geometry`.

    The terms are those of the moment of `Loads.part_wrench`: `middle x force` of each bound
    segment (`segment_middles`) and `collocation x unsteady force` of each ring. The strip rule
    of the strip forces gives them to the strips: a chordwise segment between two neighbour
    strips gives half of its moment to each of them; another segment and each ring give all
    of it to their strip. So the moments of the strips of a part add up to the moment of the
    part to the round-off of the order of the sums. `loads` does not call this function: the
    sums of `loads` keep their order (stage 3, Task 5)."""
    strips = len(layout.te_ring)
    shared = layout.seg_strip_other >= 0
    share = np.where(shared, 0.5, 1.0)[:, None] * np.cross(
        segment_middles(geometry), out.segment_force_n
    )
    moment = (
        sum_by(layout.seg_strip, share, strips)
        + sum_by(layout.seg_strip_other[shared], share[shared], strips)
        + sum_by(layout.ring_strip, np.cross(geometry.collocation, out.ring_unsteady_n), strips)
    )
    return read_only(moment, np.float64)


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
    shed = sum_by(layout.strip_part, strength[:, None] * side, len(layout.part_names))
    onset = np.asarray(onset_velocity, dtype=np.float64).reshape(3)
    return float(density_kgm3) * np.cross(onset, shed)
