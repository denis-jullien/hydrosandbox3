"""The slopes of the load of a joint or a flap against its angle, its angular rate and its angular
acceleration at one flow step (design `2027-01-01-hydraulic-linear-load-design.md`, section 3).

A drive that moves a thing with steps much shorter than the flow step (the hydraulics of the POC)
uses them: the water then follows the motion inside the flow step.

A joint (`joint_slopes`): the derivatives of the load of the solver itself. Two small solves with
the matrix of the step give the circulation of a unit rate, `g_rate`, and of a unit angle,
`g_angle`, on the rings of the parts that the joint carries. The force rules are those of
`reference.loads`:

- per angle: the steady force of `g_angle`, and the turn of the onset at the segments;
- per rate: the steady force of `g_rate` and the unsteady force of `g_angle` (its circulation grows
  with the rate). The own speed of a segment gives no part: its force is normal to that speed;
- per acceleration: the unsteady force of `g_rate`;
- the section drag, with its coefficient held: a part per angle and per rate.

Left out: the change of the lift corrections and of the drag coefficients (a rake of the test
boat: 6.6 % of the whole change, `tests/sim/test_advance_load_slopes.py`), the change of the
velocity that the rings induce at the segments, the patches of the junctions, and the wake of the
step. The slopes are right for the change inside ONE flow step: they hold a start vortex at the
trailing edge, so they change with the length of the step.

A flap (`flap_slopes`): its load comes from the section tables, which know no motion, so its
damping and its water inertia go in in full. They come from the theory of a thin foil
(`theodorsen1935` eq. XIX, the terms of the flap angle), strip by strip. The lattice is not used
for them: with the 4 rings along the chord of the saved craft it gives about 2 times the damping
of the theory, and it goes to the theory with more rings (`tests/solver/test_load_slopes.py`).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._cross import cross
from hydrosandbox.solver.layout import Layout

__all__ = ["LoadSlopes", "SlopeFlow", "flap_slopes", "hinge_theory", "joint_slopes"]


class LoadSlopes(NamedTuple):
    """The change of a load in N m, positive toward a positive angle, for 1 rad, 1 rad/s and
    1 rad/s2. A water inertia gives a negative `per_rad_s2`."""

    per_rad: float
    per_rad_s: float
    per_rad_s2: float


@dataclass(frozen=True, eq=False)
class SlopeFlow:
    """What the slopes need of a flow step, on the host, body axes. R rings, M bound segments.

    - `respond(rings, right)`: the circulation (n, k) of the rings `rings` (n,) for the k right
      sides `right` (n, k) on them.
    - `collocation`, `normals` (R, 3); `onset` (R, 3): the velocity of the water against the
      collocation point, with no induced part. `normals_kinematic` (R, 3) and `scale` (R,): those
      of the right side (`kernels.RingLift`).
    - `area_m2` (R,): the wet area; `dry` (R,): True for a ring that is out of the water.
    - `middle`, `segment`, `velocity`, `middle_onset` (M, 3): the middle and the vector of each
      bound segment, the velocity of the force rule, and its part with no induced velocity.
    - `gamma` (R,); `density_kgm3`."""

    respond: Callable[[NDArray[np.int64], NDArray[np.float64]], NDArray[np.float64]]
    collocation: NDArray[np.float64]
    normals: NDArray[np.float64]
    onset: NDArray[np.float64]
    normals_kinematic: NDArray[np.float64]
    scale: NDArray[np.float64]
    area_m2: NDArray[np.float64]
    dry: NDArray[np.bool_]
    middle: NDArray[np.float64]
    segment: NDArray[np.float64]
    velocity: NDArray[np.float64]
    middle_onset: NDArray[np.float64]
    gamma: NDArray[np.float64]
    density_kgm3: float


def joint_slopes(layout: Layout, flow: SlopeFlow, place_m: NDArray[np.float64],
                 axis: NDArray[np.float64], parts: NDArray[np.int64],
                 strip_drag_n: NDArray[np.float64] | None = None) -> LoadSlopes:
    """The slopes of the lattice load of the lifting parts `parts` about the unit axis `axis` at
    `place_m`, both at the pose, and of their section drag `strip_drag_n` (S, 3) (None: none)."""
    # With `e` the axis and `r` the arm of a point: (r x f) . e = f . (e x r). `turned(x)` is e x x.
    skew = np.array([[0.0, axis[2], -axis[1]], [-axis[2], 0.0, axis[0]], [axis[1], -axis[0], 0.0]])

    def turned(rows: NDArray[np.float64]) -> NDArray[np.float64]:
        return rows @ skew

    rho = flow.density_kgm3
    carried = np.zeros(len(layout.part_names), dtype=np.bool_)
    carried[parts] = True
    of_ring = carried[layout.ring_part]
    rings = np.flatnonzero(of_ring & ~flow.dry)
    segs = np.flatnonzero(of_ring[layout.seg_plus])
    normal = flow.normals_kinematic[rings]
    lever = turned(flow.collocation[rings] - place_m)
    seg_lever = turned(flow.middle[segs] - place_m)
    # The right side of the solve is minus the normal part of the velocity of the water.
    right = flow.scale[rings, None] * np.stack(
        (_dot(lever, normal), -_dot(flow.onset[rings], turned(normal))), axis=1)
    gamma = np.zeros((len(layout.ring_part), 2))
    gamma[rings] = flow.respond(rings, right)
    # The force of a segment is rho Gamma (v x l), with v . (l x lever) its moment.
    line = rho * cross(flow.segment[segs], seg_lever)
    unsteady = rho * flow.area_m2[rings] * _dot(flow.normals[rings], lever)
    by_rate, by_angle = _dot(flow.velocity[segs], line) @ _net(layout, gamma, segs)
    grow_rate, grow_angle = unsteady @ gamma[rings]
    now = _net(layout, flow.gamma, segs)
    turn = -float(now @ _dot(turned(flow.middle_onset[segs]), line))
    drag_angle, drag_rate = (0.0, 0.0) if strip_drag_n is None else _drag_slopes(
        layout, flow, place_m, skew, rings, strip_drag_n)
    return LoadSlopes(float(by_angle) + turn + drag_angle,
                      float(by_rate + grow_angle) + drag_rate, float(grow_rate))


def _drag_slopes(layout: Layout, flow: SlopeFlow, place_m: NDArray[np.float64],
                 skew: NDArray[np.float64], rings: NDArray[np.int64],
                 strip_drag_n: NDArray[np.float64]) -> tuple[float, float]:
    """The slopes per angle and per rate of the moment of the section drag `D V / |V|`, with
    `D = c |V|^2`, `c` held, and `V` the mean onset of the rings of a strip. `rows @ skew` is the
    cross product of the axis and the rows."""
    strips, of_ring = np.unique(layout.ring_strip[rings], return_inverse=True)
    share = np.zeros((len(strips), len(rings)))
    share[of_ring, np.arange(len(rings))] = 1.0
    share /= share.sum(axis=1, keepdims=True)
    speed = share @ flow.onset[rings]
    lever = (share @ flow.collocation[rings] - place_m) @ skew
    size = np.maximum(np.sqrt(_dot(speed, speed)), np.finfo(np.float64).tiny)
    way = speed / size[:, None]
    drag = strip_drag_n[strips]
    factor = np.sqrt(_dot(drag, drag)) / size
    along = _dot(way, lever)

    def moment(change: NDArray[np.float64]) -> float:
        return float(factor @ (_dot(change, lever) + _dot(way, change) * along))

    return -moment(speed @ skew), -moment(lever)


FAST_LAG = 0.5
"""The value of the lift lag `C(k)` of `theodorsen1935` for a fast motion. A choice: the motion
inside one flow step is fast. With the steady value, 1, the damping of a flap of 0.25 of the chord
is 6 % larger and its stiffness 20 % larger."""


def hinge_theory(ratio: float, lag: complex = FAST_LAG) -> tuple[complex, complex, float]:
    """`theodorsen1935` eq. XIX, the terms of the flap angle `a`: the moment of a flap of the part
    `ratio` of the chord about its hinge for each metre of span, toward a positive flap angle, is
    `rho (k0 V^2 b^2 a + k1 V b^3 a' + k2 b^4 a'')` with `b` the half chord. This gives `(k0, k1,
    k2)`. `lag`: the lift lag `C(k)`."""
    c = 1.0 - 2.0 * ratio
    s, a = math.sqrt(1.0 - c * c), math.acos(c)
    t3 = (-(1.0 / 8.0 + c * c) * a * a + c * s * a * (7.0 + 2.0 * c * c) / 4.0
          - (1.0 - c * c) * (5.0 * c * c + 4.0) / 8.0)
    t4, t5 = -a + c * s, -(1.0 - c * c) - a * a + 2.0 * c * s * a
    t10, t11 = s + a, a * (1.0 - 2.0 * c) + s * (2.0 - c)
    t12 = s * (2.0 + c) - a * (2.0 * c + 1.0)
    return (-((t5 - t4 * t10) + lag * t12 * t10) / math.pi,
            (t4 * t11 - lag * t12 * t11) / (2.0 * math.pi), t3 / math.pi)


def flap_slopes(layout: Layout, flap: int, ratio: float, strip_speed_ms: NDArray[np.float64],
                density_kgm3: float, wet: NDArray[np.float64] | None = None) -> LoadSlopes:
    """The slopes of the moment of the flap `flap` (an index in `Layout.flap_signals`) about its
    hinge axis, with its chord the part `ratio` of the chord. The speed, the width, the wet part
    `wet` (S,) and the cosine of a strip are those of `hinge.flap_section_moments`."""
    rows = np.flatnonzero(layout.strip_flap == flap)
    half, speed = 0.5 * layout.strip_chord_m[rows], strip_speed_ms[rows]
    width = layout.strip_width_m[rows] * layout.strip_hinge_cos[rows]
    if wet is not None:
        width = width * wet[rows]
    k0, k1, k2 = hinge_theory(ratio)
    return LoadSlopes(density_kgm3 * k0.real * float(np.sum(width * speed**2 * half**2)),
                      density_kgm3 * k1.real * float(np.sum(width * speed * half**3)),
                      density_kgm3 * k2 * float(np.sum(width * half**4)))


def _net(layout: Layout, gamma: NDArray[np.float64], segs: NDArray[np.int64]
         ) -> NDArray[np.float64]:
    """The net circulation of the segments `segs` of the rings `gamma` (R,) or (R, k)."""
    minus = layout.seg_minus[segs]
    other = gamma[np.maximum(minus, 0)]
    other[minus < 0] = 0.0
    return gamma[layout.seg_plus[segs]] - other


def _dot(rows: NDArray[np.float64], other: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.einsum("ij,ij->i", rows, other)
