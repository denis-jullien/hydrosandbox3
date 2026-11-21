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

Moments are about the body origin. All forces and moments are in body axes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.solver.layout import Geometry, Layout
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


def _read_only(values: NDArray[np.float64]) -> NDArray[np.float64]:
    values.setflags(write=False)
    return values


def _sum_by(
    index: NDArray[np.int64], values: NDArray[np.float64], count: int
) -> NDArray[np.float64]:
    """Sum of the rows of `values` (N, K) with the same `index` (N,): (count, K)."""
    return np.stack(
        [np.bincount(index, weights=values[:, k], minlength=count) for k in range(values.shape[1])],
        axis=1,
    ).reshape(count, values.shape[1])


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
    velocity = np.asarray(onset_at(middle), dtype=np.float64) + induced_velocity(
        middle, corners, circulation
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
        segment_force_n=_read_only(segment_force),
        ring_unsteady_n=_read_only(unsteady),
        strip_force_n=_read_only(strip_force),
        part_wrench=_read_only(part_wrench),
        total_wrench=_read_only(part_wrench.sum(axis=0)),
    )
