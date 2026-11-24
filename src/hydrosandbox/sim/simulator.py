"""`hs.build` and the simulator: a vessel, its mesh and a configuration that run cases.

Stage 2a runs in unbounded water and has no viscous effect. The engine is the fp64 NumPy
reference (`hydrosandbox.solver.reference`); each result says so in `made_by["engine"]`.

- `captive`: one steady solve (`katz1991` §12.3) with a straight wake along the onset flow at
  the body origin, of 100 times the largest span of the lattice of a lifting part
  (`largest_span_m`; a geometric margin: the
  downwash of the far end of a horseshoe of span b at the distance L is of the order (b / L)^2
  of that of its near end, 1e-4 at 100 spans). Then the loads with `dgamma/dt = 0`. The
  trailing segments of the wake have the core of `Lattice.wake_core` at the points of the other
  lifting parts (`kernels.straight_wake_core`, design 19.15). At the load points of the
  chordwise bound segments the bound segments of the other lifting parts have the junction core
  of the same `Lattice.wake_core` (`kernels.bound_core`, design 19.17, rule C, in the narrow
  form of design 19.19, decision 1; no source). A captive case gets no health line from the
  force check (design 19.21): `force_check_differences` is a diagnostic value for the record of
  stage 2a only. It is not a load and not a test of a junction, and no limit goes with it.
  At a junction (design 19.23, rule E; `willis2006` §4.1) the wakes of the two parts start at
  one point, and the part that ends ahead gets a patch of wake triangles along the lattice of
  the other part (`captive_solve`; in the march at each step, `march.march`). The fields of a
  captive and of a prescribed result list the wake rings and then the patch triangles with their
  circulation (in the march: those of the last step).
- With `Lattice.wake_core` 0 on a mesh that has a snapped junction end (`Mesh.snapped_ends`,
  design 19.23, rule F; with a record or with a note only, ruling R16 of the plan) each captive
  and each prescribed result gets the health line of `junction_without_core`: the snapped foot
  of a strut is on the lattice of the other part, a fraction of a millimetre from its segments,
  and with no core the loads there are not valid. The loads are computed as with any other
  setting; nothing is refused.
- `prescribed`: the laws of the case at `t = n * dt_s`, `n = 0 .. floor(duration_s / dt_s)`,
  then the time march (`march.march`, the ring wake of `katz1991` §13.12). The wake length is
  `Lattice.wake_length_m`, or `default_wake_length_m` when it is None; the core of the wake
  is `Lattice.wake_core`, and so is the junction core of the loads.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from functools import partial
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_type, refused
from hydrosandbox._site import caller_site
from hydrosandbox._version import __version__
from hydrosandbox.case.cases import BODY_VELOCITIES, Captive, Prescribed
from hydrosandbox.case.laws import law_values
from hydrosandbox.case.result import Fields, PartLoads, Result
from hydrosandbox.definition.parts import Servo
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import LooksLikeDegrees, UnknownKeys, nearest
from hydrosandbox.handles import Quantity, Signal
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.sim.config import Config
from hydrosandbox.solver.layout import Geometry, Layout, layout
from hydrosandbox.solver.reference.junction import JunctionWake, junction_wake
from hydrosandbox.solver.reference.kernels import (
    patch_core,
    solve_steady,
    straight_wake,
    straight_wake_core,
)
from hydrosandbox.solver.reference.loads import Loads, free_stream_force, loads, segment_middles
from hydrosandbox.solver.reference.march import MarchInput, march, onset_of_body
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.units import angle_rad

ENGINE = "reference-numpy"
"""The engine of stage 2a: the fp64 NumPy reference."""

STRAIGHT_WAKE_SPANS = 100.0
"""The length of the straight wake of a captive case, in spans (module docstring)."""

WAKE_SPANS = 2.0
"""The default wake of a march reaches this many spans of the largest lattice of a lifting part
(`largest_span_m`) behind the aftmost trailing edge (`default_wake_length_m`): design 9.3, "a
resolved wake of 1.5 to 2 spans behind the last surface" (`alvarez2024a` §IV.A). A free tip
width makes a lattice shorter than its part: 2 lattice spans are 1.94 spans of the front foil of
the reference boat and 1.33 spans of a part of one strip with two free tips at 0.25."""

ROTATION_WITH_STRAIGHT_WAKE = "captive: rotation rate with a straight wake"
"""The health line of a captive case with a rotation rate: the straight wake does not model a
steady turn."""

def junction_without_core(mesh: Mesh, config: Config) -> tuple[str, ...]:
    """The health line of a simulator with `Lattice.wake_core` 0 on a mesh with a snapped
    junction end (design 19.23; ruling R16 of the plan; module docstring), or no line."""
    if config.model.wake_core != 0.0 or not mesh.snapped_ends:
        return ()
    pairs = ", ".join(f"{part} on {other}" for part, _, other in mesh.snapped_ends)
    line = (
        f"wake_core 0 with a junction ({pairs}): the loads at the junction have no core and are "
        "not valid (design 19.23)"
    )
    return (line,)


FORCE_CHECK_FLOOR_N = 1e-9
"""The force check (`force_check_differences`, a diagnostic: design 19.21) needs a scale above
this value in N. The scale is the sum over the lifting parts of the sizes of their free-stream
forces; a sum of sizes does not cancel, so it is at or below this value only when each part has
a free-stream force of zero to round-off (for example symmetric sections at incidence 0, or no
flow). The quotient then has no meaning. A numerical guard (no source)."""


# The document module is imported inside these two functions only: it imports the records of
# this package (`Config`, `Lattice`), as `MeshPlan.id` imports it.


def _document_of(obj: object) -> dict[str, Any]:
    from hydrosandbox.project.document import to_document

    return to_document(obj)


def _identity(doc: Mapping[str, Any]) -> str:
    from hydrosandbox.project.document import identity

    return identity(doc)


def largest_span_m(layout: Layout) -> float:
    """The largest span of the lattice of a lifting part: the length of the trailing edge of
    the lattice with the x part removed, at zero joint angles. A free tip width makes it shorter
    than the span of the part (reference boat front foil: 0.776 m against 0.8 m)."""
    side = layout.te_nodes[:, 1, 1:] - layout.te_nodes[:, 0, 1:]
    spans = np.bincount(
        layout.strip_part, weights=np.linalg.norm(side, axis=1), minlength=len(layout.part_names)
    )
    return float(spans.max())


def default_wake_length_m(layout: Layout) -> float:
    """The length of the wake of a march when `hs.Lattice(wake_length_m=None)`: the distance
    along body x from the foremost to the aftmost trailing edge of the lifting parts (at zero
    joint angles), plus `WAKE_SPANS` times `largest_span_m`. The march measures the length of a
    wake from the trailing edge of its own part, so the wake of each part reaches 2 lattice spans
    behind the aftmost trailing edge (design 9.3; `alvarez2024a` §IV.A; `WAKE_SPANS`)."""
    return float(np.ptp(layout.te_nodes[..., 0])) + WAKE_SPANS * largest_span_m(layout)


class CaptiveSolve(NamedTuple):
    """The steady solve of a captive case (`captive_solve`). `wake`: the straight wake of the
    solve (design 19.25, decision 4), its rings start at `junction.lead`; `junction`: the wake
    geometry of the junctions (design 19.23, rule E), the same as `wake.junction`."""

    geometry: Geometry
    gamma: NDArray[np.float64]
    wake: StepWake
    loads: Loads
    junction: JunctionWake


def captive_solve(
    lay: Layout,
    config: Config,
    nu: NDArray[np.float64],
    angles: Mapping[Signal, float],
    span_m: float,
    *,
    junction_core: float | None = None,
) -> CaptiveSolve:
    """The steady solve of `Simulator.captive` (module docstring): the geometry of `lay` at
    `angles`, the straight wake along the onset of the body velocity `nu` (6,), of
    `STRAIGHT_WAKE_SPANS` times `span_m` (`largest_span_m`), the wake core of
    `config.model.wake_core`, the circulation and the loads. `junction_core`: `delta_v` of the
    junction core of the loads (design 19.17, rule C); None gives `config.model.wake_core`, the
    rule of the simulator. The record of stage 2a gives 0 for the loads with the wake core and no
    junction core (`scripts/validate_stage2a.py`, item 12); there is no public setting for it.
    Internal: not in `hydrosandbox.__all__`.

    At a junction (design 19.23, rule E; `willis2006` §4.1) the wake of the part that ends ahead
    starts at the common point (`junction_wake`), its patch triangles are in the matrix and in
    the loads, with the core of `patch_core` when `wake_core` is above 0. One `StepWake` goes
    to the matrix and to the loads (design 19.25, decision 4)."""
    geometry = lay.geometry(angles)
    onset_at = partial(onset_of_body, nu)
    junction = junction_wake(lay, geometry)
    corners = straight_wake(junction.lead, -nu[:3], STRAIGHT_WAKE_SPANS * span_m)
    factor = config.model.wake_core
    wake_core_m = wake_part = patch_core_m = patch_part = None
    if factor > 0.0:
        wake_core_m = straight_wake_core(corners, lay.strip_part, factor)
        wake_part = lay.strip_part
        patch_core_m = patch_core(junction, geometry.te_nodes, factor)
        patch_part = lay.strip_part[junction.patch_strip]
    wake = StepWake(corners, core_m=wake_core_m, part=wake_part, junction=junction,
                    patch_core_m=patch_core_m, patch_part=patch_part)
    gamma = solve_steady(
        geometry, lay.te_ring, onset_at(geometry.collocation), wake, point_part=lay.ring_part
    )
    out = loads(
        lay, geometry, gamma, np.zeros_like(gamma), onset_at(segment_middles(geometry)), wake,
        gamma[lay.te_ring], config.density_kgm3,
        junction_core=factor if junction_core is None else junction_core,
    )
    return CaptiveSolve(geometry, gamma, wake, out, junction)


def force_check_differences(
    lay: Layout,
    geometry: Geometry,
    gamma: NDArray[np.float64],
    lead: NDArray[np.float64],
    nu: NDArray[np.float64],
    part_wrench: NDArray[np.float64],
    density_kgm3: float,
) -> NDArray[np.float64] | None:
    """The differences of the force check of a captive case (design 19.19, decision 2; scale: design
    19.20, correction 1), one for each lifting part (parts,), as fractions, or None when there is no
    check. For each lifting part, `F_free` is `loads.free_stream_force` with `U = -nu[:3]` and the
    start corners `lead` (S, 2, 3) of the wake (`CaptiveSolve.junction.lead`, design 19.23, rule E)
    (`katz1991` §3.11, Eq. 3.113, summed over the strips as in §8.1.3, Eq. 8.19) and `F_near` is the
    force of `part_wrench` (parts, 6). With `d` the unit vector of `U`,
    `difference(part) = |F_near - (F_near . d) d - F_free| / scale`, with `scale` the sum over
    the lifting parts of `|F_free(part)|`. The scale has no source: the size of the sum of
    `F_free` of design 19.19 goes to zero where the forces of the parts cancel (reference boat at
    a heave of -0.330 m/s: 0.18 N of about 160 N on each foil), a sum of sizes does not.

    No check (None): one lifting part, a rotation rate (`nu[3:]` not all 0), or a scale of
    `FORCE_CHECK_FLOOR_N` or less (also a body velocity of 0).

    A diagnostic value only (design 19.21): the record of stage 2a
    (`scripts/validate_stage2a.py`, item 12) keeps the largest difference. It is not a load and
    not a test of a junction, no limit goes with it, and `Simulator.captive` does not compute it
    (no health line). The difference of a part is not exact: the velocity that the other parts
    induce along the flow changes the force of a part. In part it is a real mutual force between
    two parts, which goes as the product of their circulations, so the value increases with the
    load and with a smaller distance between two parts (design 19.20). Internal: not in
    `hydrosandbox.__all__`."""
    if np.unique(lay.ring_part).size < 2 or np.any(nu[3:] != 0.0):
        return None
    onset = -np.asarray(nu[:3], dtype=np.float64)
    free = free_stream_force(lay, geometry, gamma, onset, density_kgm3, lead=lead)
    scale = float(np.linalg.norm(free, axis=1).sum())
    if not scale > FORCE_CHECK_FLOOR_N:
        return None
    d = onset / np.linalg.norm(onset)
    near = np.asarray(part_wrench, dtype=np.float64)[:, :3]
    across = near - np.outer(near @ d, d)
    return np.linalg.norm(across - free, axis=1) / scale


def build(vessel: Vessel[Any], mesh: Mesh, config: Config) -> Simulator:
    """The simulator of `vessel` with `mesh` and `config`.

    Refused (`InvalidDefinition`): a `vessel`, a `mesh` or a `config` of another type, a mesh
    that was not made for `vessel` (with the site of this call), and a `config.dt_s` that
    differs from the `dt_s` of the mesh plan (with the site of the config). A mesh of
    `hs.mesh_unchecked` is accepted.
    """
    return Simulator(vessel, mesh, config)


class Simulator:
    """A vessel, its mesh and a configuration that run cases. Make it with `hs.build`.

    `id` is the identity of `document()`: the documents of the vessel, the mesh plan and the
    configuration, and the engine. `layout` holds the flat arrays of the lifting parts.
    """

    def __init__(self, vessel: Vessel[Any], mesh: Mesh, config: Config) -> None:
        site = caller_site()
        check_type("build", "vessel", vessel, Vessel, site)
        check_type("build", "mesh", mesh, Mesh, site)
        check_type("build", "config", config, Config, site)
        if mesh.vessel_id != vessel.id:
            raise refused(
                "build",
                f"the mesh was made for the vessel {mesh.vessel_id}, not for {vessel.name!r} "
                f"({vessel.id}); make the mesh of this vessel",
                site,
                field="mesh",
                mesh_vessel=mesh.vessel_id,
                vessel=vessel.id,
            )
        if config.dt_s != mesh.plan.dt_s:
            raise refused(
                "build",
                f"Config dt_s={config.dt_s!r} s differs from the mesh plan dt_s="
                f"{mesh.plan.dt_s!r} s; give the same time step (the plan sets the ring chord "
                "for it)",
                config.declared_at,
                field="dt_s",
                value=config.dt_s,
                plan=mesh.plan.dt_s,
            )
        self._vessel = vessel
        self._mesh = mesh
        self._config = config
        self._layout = layout(vessel, mesh)
        lay = self._layout
        self._span_m = largest_span_m(lay)
        self._junction_health = junction_without_core(mesh, config)
        # The limits of a servo bound its angle only: a joint or a flap that another signal of
        # the servo drives (for example `servo.rate`) has no limits to check.
        self._limits: dict[Signal, tuple[float, float]] = {}
        for signal in (*lay.joint_signals, *lay.flap_signals):
            owner = vessel.part(signal.part) if signal.part in vessel.part_names() else None
            if isinstance(owner, Servo) and signal == owner.angle:
                self._limits[signal] = owner.limits_rad
        self._id = _identity(self.document())

    @property
    def id(self) -> str:
        """The identity of `document()`: 16 hex digits."""
        return self._id

    @property
    def layout(self) -> Layout:
        """The flat arrays of the lifting parts (`hydrosandbox.solver.layout`)."""
        return self._layout

    def document(self) -> dict[str, Any]:
        """`type`, the documents of the vessel, the mesh plan and the configuration, and the
        engine. `hs.compare` of two documents says what changed between two builds."""
        return {
            "type": "Simulator",
            "vessel": _document_of(self._vessel),
            "mesh_plan": _document_of(self._mesh.plan),
            "config": _document_of(self._config),
            "engine": ENGINE,
        }

    def captive(self, case: Captive | Mapping[Quantity, float]) -> Result:
        """The settled loads of `case` (module docstring). A mapping of flight quantities is a
        `Captive` case with no angles. A rotation rate gives the health line
        `"captive: rotation rate with a straight wake"`, and `wake_core` 0 with a junction the line
        of `junction_without_core`. There is no health line from the force check (design 19.21;
        `force_check_differences` is a diagnostic for the record only)."""
        if not isinstance(case, Captive):
            case = Captive(case)
        angles = dict(case.angles)
        self._check_angles(
            {signal: np.array([value]) for signal, value in angles.items()}, case.declared_at
        )
        start = time.perf_counter()
        lay = self._layout
        nu = self._nu(dict(case.motion), np.zeros(1))[0]
        geometry, gamma, wake, out, junction = captive_solve(
            lay, self._config, nu, angles, self._span_m
        )
        elapsed = time.perf_counter() - start
        health = (ROTATION_WITH_STRAIGHT_WAKE,) if np.any(nu[3:] != 0.0) else ()
        health += self._junction_health
        return Result(
            time_s=None,
            total_wrench_body=out.total_wrench,
            _part_loads=self._part_loads(out.part_wrench, out.strip_force_n),
            health=health,
            step_time_s=elapsed,
            made_by=self._made_by(case),
            fields=self._fields(
                geometry, gamma, wake.corners, gamma[lay.te_ring], junction.patch_corners,
                gamma[lay.te_ring[junction.patch_strip]],
            ),
        )

    def prescribed(self, case: Prescribed) -> Result:
        """The loads of `case` in time (module docstring). `health` is the health of the march;
        a march that stops on a fault gives the steps before it (`time_s` is then shorter than
        the case) and the fault line. With `wake_core` 0 and a junction the line of
        `junction_without_core` comes last."""
        check_type("prescribed", "case", case, Prescribed, caller_site())
        config, lay = self._config, self._layout
        dt_s = config.dt_s
        # `+ 1e-9`: a quotient just below an integer in floating point (0.29 / 0.0025 gives
        # 115.99999999999999) must count that step. The round-off of the quotient is of the
        # order 1e-16 of its value, far below 1e-9 for any step count of a run, and a true
        # quotient within 1e-9 of the next integer is a duration that differs from a whole step
        # count by less than 1e-9 of a step.
        steps = math.floor(case.duration_s / dt_s + 1e-9) + 1
        time_s = np.asarray(np.arange(steps) * dt_s, dtype=np.float64)
        nu = self._nu(dict(case.motion), time_s)
        values = {signal: law_values(law, time_s) for signal, law in case.angles}
        self._check_angles(values, case.declared_at)
        angles = tuple(
            {signal: float(value[n]) for signal, value in values.items()} for n in range(steps)
        )
        gust = None
        if case.gust is not None:
            # The body origin in the water axes: the trapezoid sum of the body velocity (no
            # rotation, so the body axes stay the water axes).
            shift = np.concatenate(
                (np.zeros((1, 3)), np.cumsum(0.5 * dt_s * (nu[1:, :3] + nu[:-1, :3]), axis=0))
            )
            gust = partial(_gust_velocity, case.gust.velocity_ms, shift, dt_s)
        model = config.model
        wake_length = (
            model.wake_length_m
            if model.wake_length_m is not None
            else default_wake_length_m(lay)
        )
        start = time.perf_counter()
        out = march(
            lay,
            MarchInput(nu, angles, gust),
            dt_s=dt_s,
            te_fraction=model.te_fraction,
            wake_length_m=wake_length,
            density_kgm3=config.density_kgm3,
            wake_core=model.wake_core,
        )
        done = len(out.time_s)
        elapsed = (time.perf_counter() - start) / max(done, 1)
        gamma = out.gamma[-1] if done else np.zeros(len(lay.ring_part))
        return Result(
            time_s=out.time_s,
            total_wrench_body=out.part_wrench.sum(axis=1),
            _part_loads=self._part_loads(out.part_wrench, out.strip_force_n),
            health=out.health + self._junction_health,
            step_time_s=elapsed,
            made_by=self._made_by(case),
            fields=self._fields(out.geometry, gamma, out.wake_corners, out.wake_gamma,
                                out.patch_corners, out.patch_gamma),
        )

    def _nu(self, motion: Mapping[Any, Any], time_s: NDArray[np.float64]) -> NDArray[np.float64]:
        """The body velocities (N, 6) of `motion` at `time_s`; a quantity not given is 0."""
        nu = np.zeros((len(time_s), 6))
        for column, quantity in enumerate(BODY_VELOCITIES):
            if quantity in motion:
                nu[:, column] = law_values(motion[quantity], time_s)
        return nu

    def _check_angles(self, values: Mapping[Signal, NDArray[np.float64]], site: str) -> None:
        """Refuse the angle keys that are not joint or flap angle signals of the vessel
        (`UnknownKeys`), then the angles outside the `limits_rad` of their servo
        (`InvalidDefinition`). Before the limits, each angle is checked as radians: a value
        above 1.6 rad looks like degrees (`LooksLikeDegrees`), also for a signal with no
        limits. Each error names all its keys."""
        lay = self._layout
        known = [str(signal) for signal in (*lay.joint_signals, *lay.flap_signals)]
        unknown = [str(signal) for signal in values if str(signal) not in known]
        if unknown:
            near = [nearest(key, known) for key in unknown]
            shown = ", ".join(
                f"{key}; did you mean {hint}?" if hint is not None else key
                for key, hint in zip(unknown, near, strict=True)
            )
            raise UnknownKeys(
                f"case: unknown angle signal(s) {shown} (give a joint or a flap angle signal of "
                f"the vessel {self._vessel.name!r}), declared at {site}",
                data={"keys": unknown, "nearest": near, "known": known, "site": site},
            )
        looks: list[str] = []
        reasons: list[str] = []
        for signal, value in values.items():
            if value.size == 0:
                continue
            peak = float(value[np.argmax(np.abs(value))])
            try:
                angle_rad(peak, f"angles[{signal}]")
            except LooksLikeDegrees as error:
                looks.append(str(signal))
                reasons.append(error.message)
        if looks:
            raise LooksLikeDegrees(
                f"case: {'; '.join(reasons)}, declared at {site}",
                data={"keys": looks, "site": site},
            )
        outside: list[str] = []
        texts: list[str] = []
        for signal, value in values.items():
            limits = self._limits.get(signal)
            if limits is None or value.size == 0:
                continue
            low, high = float(value.min()), float(value.max())
            if low < limits[0] or high > limits[1]:
                outside.append(str(signal))
                texts.append(
                    f"{signal} from {low:g} to {high:g} rad, limits_rad=({limits[0]:g}, "
                    f"{limits[1]:g}) of the servo {signal.part!r}"
                )
        if outside:
            raise refused(
                "case",
                f"angle(s) outside the limits_rad of their servo: {'; '.join(texts)}",
                site,
                keys=outside,
            )

    def _part_loads(
        self, wrench: NDArray[np.float64], strip_force: NDArray[np.float64]
    ) -> dict[str, PartLoads]:
        """`PartLoads` by part name from the part wrenches (..., parts, 6) and the strip forces
        (..., S, 3)."""
        lay = self._layout
        parts = {part.name: part for part in self._vessel.lifting_parts()}
        return {
            name: PartLoads(
                parts[name], wrench[..., index, :], strip_force[..., lay.strip_part == index, :]
            )
            for index, name in enumerate(lay.part_names)
        }

    def _made_by(self, case: Captive | Prescribed) -> dict[str, str]:
        return {
            "vessel": self._vessel.id,
            "mesh_plan": self._mesh.plan.id,
            "config": _identity(_document_of(self._config)),
            "case": _identity(_document_of(case)),
            "engine": ENGINE,
            "version": __version__,
        }

    def _fields(
        self,
        geometry: Geometry,
        gamma: NDArray[np.float64],
        wake_corners: NDArray[np.float64],
        wake_gamma: NDArray[np.float64],
        patch_corners: NDArray[np.float64],
        patch_gamma: NDArray[np.float64],
    ) -> Fields:
        """The fields of a result: the wake rings, then the patch triangles of the junctions
        (`patch_corners` (P, 4, 3), `patch_gamma` (P,); design 19.23, rule E; P may be 0)."""
        lay = self._layout
        wake_corners = np.concatenate((wake_corners, patch_corners))
        wake_gamma = np.concatenate((wake_gamma, patch_gamma))
        return Fields(
            corners=geometry.corners,
            gamma=gamma,
            ring_part=lay.ring_part,
            part_names=lay.part_names,
            wake_corners=wake_corners,
            wake_gamma=wake_gamma,
        )


def _gust_velocity(
    velocity_ms: Callable[[NDArray[np.float64]], NDArray[np.float64]],
    shift: NDArray[np.float64],
    dt_s: float,
    points: NDArray[np.float64],
    time_s: float,
) -> NDArray[np.float64]:
    """The gust at the body points `points` (P, 3) at the step time `time_s`: the water velocity
    at the points moved by the position of the body origin in the water axes at that step."""
    return velocity_ms(points + shift[round(time_s / dt_s)])
