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
`walree1999` §5.2 at the segment middles of the other lifting parts. The bound rings have no core.
The source applies the core at control points only; the same core at the middles of the bound
segments is a choice of this design with no source (the loads use the velocity field of the flow
condition; design 19.16).

Moments are about the body origin. All forces and moments are in body axes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.layout import Geometry, Layout, read_only
from hydrosandbox.solver.reference.kernels import induced_velocity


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


def _core(
    layout: Layout, wake_core_m: ArrayLike | None, wake_rings: int
) -> tuple[NDArray[np.float64] | None, NDArray[np.int64] | None, NDArray[np.int64] | None]:
    """The core inputs of `induced_velocity` for the segment middles and the bound and wake
    rings (`loads`): `core_m` (R + W, 4), `point_part` (M,), `ring_part` (R + W,); three Nones
    when `wake_core_m` is None."""
    if wake_core_m is None:
        return None, None, None
    radius = np.asarray(wake_core_m, dtype=np.float64)
    strips = len(layout.te_ring)
    if radius.shape != (wake_rings, 4) or wake_rings % strips:
        raise InvalidGeometry(
            f"loads: wake_core_m has the shape {radius.shape} for {wake_rings} wake rings of "
            f"{strips} strips; give ({wake_rings}, 4) for a whole number of rows",
            data={"field": "wake_core_m", "value": list(radius.shape)},
        )
    rings = len(layout.ring_part)
    core_m = np.concatenate((np.zeros((rings, 4)), radius))
    ring_part = np.concatenate(
        (layout.ring_part, np.tile(layout.strip_part, wake_rings // strips))
    )
    return core_m, layout.ring_part[layout.seg_plus], ring_part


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
    part only (design 19.15, item 3). The bound rings and the wake rings are in one call of
    `kernels.induced_velocity`, the bound rings with a radius of 0. A `wake_core_m` that is not
    (W, 4), or a W that is not a whole number of rows, is refused (`InvalidGeometry`).

    Strip forces: a chordwise segment between two neighbour strips gives half its force to each
    of them (`Layout.seg_strip`, `Layout.seg_strip_other`); a leading segment and a segment at a
    tip give all of it to their strip. Each ring gives its unsteady force to its strip.
    """
    rho = float(density_kgm3)
    strength = np.asarray(gamma, dtype=np.float64)
    rate = np.asarray(gamma_rate, dtype=np.float64)
    wake = np.asarray(wake_corners, dtype=np.float64).reshape(-1, 4, 3)

    minus = np.where(layout.seg_minus >= 0, strength[layout.seg_minus], 0.0)
    net = strength[layout.seg_plus] - minus
    start, end = geometry.seg_start, geometry.seg_end
    middle = 0.5 * (start + end)
    corners = np.concatenate((geometry.corners, wake))
    circulation = np.concatenate((strength, np.asarray(wake_gamma, dtype=np.float64)))
    core = _core(layout, wake_core_m, len(wake))
    velocity = np.asarray(onset_at(middle), dtype=np.float64) + induced_velocity(
        middle, corners, circulation, core_m=core[0], point_part=core[1], ring_part=core[2]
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
