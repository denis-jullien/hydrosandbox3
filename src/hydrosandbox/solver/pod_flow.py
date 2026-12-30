"""The flow that the pods make at the lattice (pods design, items 1 to 4, 8 to 10).

The panels of the pods are solved when the tables are made. Their strengths are linear in the flow
that meets them, so the flow at a lattice point is a sum of fixed tables:

- `ring`: for a circulation of 1 in each bound ring, with the steady straight wake of its strip
  and its junction patch;
- `onset`: for each of the six velocities of the body;
- `line`: for the water velocity at `STATIONS` x `ROUND` points on the surface of each pod (the
  wake, waves, a gust), linear between them.

So the panels are not unknowns of a step. The wake starts near a pod (the trailing edge of the foil
is in it), so a few points cannot read it well. That is why `ring` has the exact effect of the
straight wake less the effect that the points read from the same wake: only the difference of the
wake from a straight one has the error of the points. With the points on the axis and no such
correction, a wake start 2.6 mm from a point gave an error of 30 % of the loads (MiniPOC).

The simplifications, measured against the full panel solve in `tests/solver/test_pod_flow.py`: the
joints are at zero, and the panels have no image in the water surface. A pod that is partly above
the water has its flow multiplied by the wet part of its volume (item 8, a choice).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.handles import Frame, Signal
from hydrosandbox.solver.bodies import Body, Slices, panel_flow
from hydrosandbox.solver.layout import Geometry, Layout
from hydrosandbox.solver.reference.junction import junction_wake
from hydrosandbox.solver.reference.kernels import ring_velocity
from hydrosandbox.solver.reference.step import onset_of_body, straight_step_wake
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.surface import Pose

_Array = NDArray[np.float64]

STATIONS = 12
"""The stations on the axis of a pod where the water velocity is read (a choice, design item 4)."""

ROUND = 8
"""The points on the surface at each station (a choice). The mean of 4 points drops the change of
the wake across a pod: up to 0.96 % of the foil loads in a fast heave, against 0.12 % with 8."""

PANEL_CORE = 0.25
"""The smallest core radius of a vortex segment at the panel centres, over the size of a panel (the
square root of the mean area). No source: a segment that goes through the surface of a pod passes
between two panel centres at a distance that has no meaning."""

POD_SWEEPS = 6
"""The passes over the pods that solve their flow on each other (the pods are far apart: each pass
makes the rest more than 100 times smaller)."""


class PodPlace(NamedTuple):
    """One pod for the tables: its net `body`, its nose `nose_m` (3,) in body axes at zero joint
    angles, its `frame` and its `slices`."""

    body: Body
    nose_m: _Array
    frame: Frame
    slices: Slices


def surface_reading(place: PodPlace) -> tuple[_Array, _Array]:
    """The points (A, 3) on the surface where the water velocity is read, `ROUND` at each of
    `STATIONS` stations, and the weight (N, A) of each point at each panel centre: linear along
    the axis (constant past the end stations) and linear around it."""
    body = place.body
    at = (np.arange(STATIONS) + 0.5) / STATIONS * body.length_m
    x, y, z = body.centres.T
    order = np.argsort(-x)
    radius = np.interp(at, -x[order], np.hypot(y, z)[order])
    turn = (np.arange(ROUND) + 0.5) * 2.0 * np.pi / ROUND
    around = np.stack([np.zeros(ROUND), np.cos(turn), np.sin(turn)], axis=1)
    points = (place.nose_m - at[:, None, None] * np.array([1.0, 0.0, 0.0])
              + radius[:, None, None] * around)
    along = np.stack([np.interp(-x, at, unit) for unit in np.eye(STATIONS)], axis=1)
    apart = np.abs((np.arctan2(z, y)[:, None] - turn + np.pi) % (2.0 * np.pi) - np.pi)
    across = np.maximum(0.0, 1.0 - apart * ROUND / (2.0 * np.pi))
    return points.reshape(-1, 3), np.einsum("na,nt->nat", along, across).reshape(len(x), -1)


@dataclass(frozen=True, eq=False)
class PodFlow:
    """The tables. K pods, P points (the R collocation points, then the M segment middles), A
    points where the water is read on each pod: `ring` (K, P, R, 3), `onset` (K, P, 3, 6), `line`
    (K, P, 3, A, 3) and `read_m` (K, A, 3), body axes at zero joint angles."""

    places: tuple[PodPlace, ...]
    ring: _Array
    onset: _Array
    line: _Array
    read_m: _Array

    @property
    def rings(self) -> int:
        """R."""
        return self.ring.shape[2]

    def wet(self, layout: Layout, angles: Mapping[Signal, float], pose: Pose | None) -> _Array:
        """The wet part (K,) of the volume of each pod."""
        if pose is None:
            return np.ones(len(self.places))
        joints = {signal: float(angles.get(signal, 0.0)) for signal in layout.joint_signals}
        out = np.empty(len(self.places))
        for k, place in enumerate(self.places):
            rotation, position = layout.frames.motion_arrays(place.frame, joints)
            out[k] = place.slices.share @ place.slices.wet(rotation, position, pose)
        return out

    def unit_water(self, wake: StepWake) -> _Array:
        """The velocity (K, A, S, 3) at the points `read_m` of each wake ring of `wake` with a
        circulation of 1. The points are of no part, so each wake segment has its core there."""
        at = self.read_m.reshape(-1, 3)
        found = ring_velocity(at, wake.corners, core_m=wake.core_m,
                              point_part=None if wake.core_m is None else np.full(len(at), -1),
                              ring_part=wake.part)
        return found.reshape(*self.read_m.shape[:2], -1, 3)

    def matrix(self, normals: _Array, wet: _Array) -> _Array:
        """The addition (R, R) to the matrix of the bound rings."""
        return np.einsum("k,kijx,ix->ij", wet, self.ring[:, :self.rings], normals, optimize=True)

    def matrix_of_water(self, normals: _Array, wet: _Array, water: _Array) -> _Array:
        """The addition (R, S) for the straight wake of a steady solve: `water` (K, A, S, 3) of
        `unit_water`."""
        return np.einsum("k,kixay,kasy,ix->is", wet, self.line[:, :self.rings], water, normals,
                         optimize=True)

    def velocity(self, wet: _Array, nu: _Array, water: _Array, gamma: _Array | None) -> _Array:
        """The flow (P, 3) of the pods for the body velocity `nu` (6,), the water velocity `water`
        (K, A, 3) at the points `read_m` and the circulation `gamma` (R,), or None: with no bound
        rings (the right side: they are in the matrix)."""
        out = np.einsum("k,kixc,c->ix", wet, self.onset, nu)
        out += np.einsum("k,kixay,kay->ix", wet, self.line, water)
        if gamma is not None:
            out += np.einsum("k,kijx,j->ix", wet, self.ring, gamma, optimize=True)
        return out


def _lattice_points(geometry: Geometry) -> _Array:
    return np.concatenate([geometry.collocation, 0.5 * (geometry.seg_start + geometry.seg_end)])


def solved(layout: Layout, places: Sequence[PodPlace], angles: Mapping[Signal, float],
           nu: _Array, wake_length_m: float, wake_core: float) -> PodFlow:
    """The full panel solve (form C of the design) at the joint angles `angles`: the tables `ring`
    and `onset` with each panel of each pod where it is, the flow of the pods on each other, and
    the straight wake (along the flow of `nu`) and the junction patch in the column of their
    trailing-edge ring. `line` is 0: the wake is already in `ring`."""
    joints = {signal: float(angles.get(signal, 0.0)) for signal in layout.joint_signals}
    geometry = layout.geometry(angles)
    junction = junction_wake(layout, geometry)
    wake = straight_step_wake(layout, geometry, junction, nu, wake_length_m, wake_core)
    rings = len(geometry.corners)
    turns = [layout.frames.motion_arrays(place.frame, joints) for place in places]
    centres = [(p.body.centres + p.nose_m) @ r.T + o
               for p, (r, o) in zip(places, turns, strict=True)]
    corners = [(p.body.corners + p.nose_m) @ r.T + o
               for p, (r, o) in zip(places, turns, strict=True)]
    onsets = []
    for place, at in zip(places, centres, strict=True):
        least = PANEL_CORE * float(np.sqrt(place.body.areas_m2.mean()))
        onset = np.zeros((len(at), 3, rings + 6))
        for vortex, column, core in (
            (geometry.corners, np.arange(rings), None),
            (wake.corners, layout.te_ring, wake.core_m),
            (junction.patch_corners, layout.te_ring[junction.patch_strip], wake.patch_core_m),
        ):
            if len(vortex) == 0:
                continue
            radius = np.full((len(vortex), 4), least)
            if core is not None:
                radius = np.maximum(radius, core)
            found = ring_velocity(at, vortex, core_m=radius, point_part=np.full(len(at), -1),
                                  ring_part=np.zeros(len(vortex), dtype=np.int64))
            np.add.at(onset.transpose(2, 0, 1), column, found.transpose(1, 0, 2))
        onset[:, :, rings:] = np.stack([onset_of_body(unit, at) for unit in np.eye(6)], axis=2)
        onsets.append(onset)
    count = len(places)
    across = {(a, b): panel_flow(centres[a], corners[b])
              for a in range(count) for b in range(count) if a != b}
    strength = [np.zeros((len(at), rings + 6)) for at in centres]
    for _ in range(POD_SWEEPS if count > 1 else 1):
        for a, place in enumerate(places):
            meets = onsets[a]
            for b in range(count):
                if b != a:
                    meets = meets + np.einsum("pnx,nc->pxc", across[a, b], strength[b],
                                              optimize=True)
            strength[a] = place.body.strength(np.einsum("yx,nyc->nxc", turns[a][0], meets))
    points = _lattice_points(geometry)
    flow = [np.einsum("pnx,nc->pxc", panel_flow(points, net), own, optimize=True)
            for net, own in zip(corners, strength, strict=True)]
    return PodFlow(
        tuple(places),
        np.stack([one[:, :, :rings].transpose(0, 2, 1) for one in flow]),
        np.stack([one[:, :, rings:] for one in flow]),
        np.zeros((count, len(points), 3, 1, 3)),
        np.stack([place.nose_m[None] for place in places]),
    )


def pod_flow(layout: Layout, places: Sequence[PodPlace], wake_length_m: float,
             wake_core: float, *, reading: Callable[[PodPlace], tuple[_Array, _Array]]
             = surface_reading) -> PodFlow | None:
    """The tables of `places` on `layout`, or None with no pod. `wake_length_m`, `wake_core`: the
    length and the core of the straight wake (`captive_solve`). `reading` gives the points and the
    weights of the water velocity for one pod (a check reads it at each panel centre)."""
    if not places:
        return None
    ahead = np.array([1.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    full = solved(layout, places, {}, ahead, wake_length_m, wake_core)
    rest = layout.geometry({})
    points = _lattice_points(rest)
    line, read_m = [], []
    for place in places:
        body = place.body
        at, weights = reading(place)
        read_m.append(at)
        strength = body.strength(
            np.einsum("na,xy->nxay", weights, np.eye(3)).reshape(len(weights), 3, -1))
        flow = np.einsum("pnx,nc->pxc", panel_flow(points - place.nose_m, body.corners), strength,
                         optimize=True)
        line.append(flow.reshape(len(points), 3, -1, 3))
    lines = np.stack(line)
    found = PodFlow(full.places, full.ring.copy(), full.onset, lines, np.stack(read_m))
    wake = straight_step_wake(layout, rest, junction_wake(layout, rest), ahead, wake_length_m,
                              wake_core)
    read = np.einsum("kixay,kasy->ksix", lines, found.unit_water(wake), optimize=True)
    for k in range(len(places)):
        np.add.at(found.ring[k].transpose(1, 0, 2), layout.te_ring, -read[k])
    for table in (found.ring, found.onset, found.line, found.read_m):
        table.setflags(write=False)
    return found
