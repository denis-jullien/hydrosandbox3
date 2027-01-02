"""`hs.build` and the simulator: a craft, its mesh and its solve settings that run cases.

The simulator runs in unbounded water with `Solve.free_surface` `"none"`. With a free surface
(free-surface design, stage 5) each solve and each step runs at a pose against calm water: a captive
case gives it with `Captive.pose` (`case_pose`), a prescribed case gives its start pose with
`Prescribed.pose` and each step moves it with the velocity laws (`march_poses`), the trim pins
`flight.height`, and a state starts at that height and steps at its own pose. With `"wave"` the
build loads the wave table (`wave_setup`; both engines). With no section tables
and no open-water record it has no viscous effect and no thrust (stage 2). With the section tables
of the solve (design 19.36) the results have the section drag, the junction drag and the pod drag;
with an open-water record the trim, `linearize` and `advance` have the thrust of the propellers (a
captive and a prescribed result have no propeller term). The build lines say the setting and the
limits that apply: `viscous_line`, `propulsion.carried_notes`, the notes of the tables and of the
junctions. There are two engines (design 19.27, decision 1; `hydrosandbox.sim.engines`): `"warp"`,
the default, the GPU engine in fp32 on a CUDA device (`hydrosandbox.solver.device`), and
`"reference"`, the fp64 NumPy reference on the host (`hydrosandbox.solver.reference`), the test
oracle. Each result gives its engine in `made_by["engine"]` (`ENGINES`) and its platform in
`made_by["platform"]` (`engines.platform_of`: the numpy version, or the GPU, the driver and the Warp
version). The text below is the model of the two engines; the GPU engine is its fp32 twin, within
the bands of design 19.27.

- `captive`: one steady solve (`katz1991` §12.3) with a straight wake along the onset flow at
  the body origin, of 100 times the largest span of the lattice of a lifting part
  (`largest_span_m`; a geometric margin: the
  downwash of the far end of a horseshoe of span b at the distance L is of the order (b / L)^2
  of that of its near end, 1e-4 at 100 spans). Then the loads with `dgamma/dt = 0`. The
  trailing segments of the wake have the core of `Solve.wake_core` at the points of the other
  lifting parts (`kernels.straight_wake_core`, design 19.15). At the load points of the
  chordwise bound segments the bound segments of the other lifting parts have the junction core
  of the same `Solve.wake_core` (`kernels.bound_core`, design 19.17, rule C, in the narrow
  form of design 19.19, decision 1; no source). A captive case gets no health line from the
  force check (design 19.21): `force_check_differences` is a diagnostic value for the record of
  stage 2a only. It is not a load and not a test of a junction, and no limit goes with it.
  At a junction (design 19.23, rule E; `willis2006` §4.1) the wakes of the two parts start at
  one point, and the part that ends ahead gets a patch of wake triangles along the lattice of
  the other part (`captive_solve`; in the march at each step, `step.step`). The fields of a
  captive and of a prescribed result list the wake rings and then the patch triangles with their
  circulation (in the march: those of the last step).
- With `Solve.wake_core` 0 on a mesh that has a snapped junction end (`Mesh.snapped_ends`,
  design 19.23, rule F; with a record or with a note only, ruling R16 of the plan) each captive
  and each prescribed result, the trim, the Jacobian of `linearize` and each step of `advance`
  get the health line of `junction_without_core`: the snapped foot of a strut is on the lattice
  of the other part, a fraction of a millimetre from its segments, and with no core the loads
  there are not valid. This state is not supported (ruling of Denis, 2026-11-27): the engines
  are not held to their bands there, and the tests keep only guards on the size of the known
  difference. The loads are computed as with any other setting; nothing is refused.
- `prescribed`: the laws of the case at `t = n * dt_s`, `n = 0 .. floor(duration_s / dt_s)`,
  then the time march (`march.march`, a loop over `step.step`; the ring wake of `katz1991`
  §13.12). The wake length is `Solve.wake_length_m`, or `default_wake_length_m` when it is
  None; the core of the wake is `Solve.wake_core`, and so is the junction core of the loads.
  The free wake nodes of `Solve.free_wake_m` (design 19.31; default 0) move with the flow
  after the loads of each step, but not on a step with `nu[0] <= 0` (rule 9: no free node with
  no forward motion). A captive case keeps a straight wake for each value.
- The GPU engine (design 19.27): the health lines of the engine (the solve residual, the wake
  buffer, the junction patch) and the lines of the simulator are records (design 19.46); the
  text of a result has the order of `health.texts`. The build solves one test case on the two
  engines (decision 14): `Simulator.fp32_difference`, and above the band of the kernels each
  result gets the build note `FP32_LINE`.
- A part that moves trailing edge first (design 19.29, `sim.validity`): when the trailing edge
  of a strip goes ahead of its leading edge, the flow is more than 90 degrees from the chord,
  with the joint angles counted, and the lattice model does not hold (its wake leaves the
  trailing edge). The result of a captive case then has the health line `"flow from the
  trailing edge of <parts>: outside the lattice model"`, and a march has it at each such
  step: one line for each set of parts, with its steps (design 19.46, D3), on the two engines.
  The run goes on (design section 6, rule 13). Measured on the
  reference boat at 6 m/s with the aft yaw joint at +0.35 rad (design 19.28, "Limits"): near
  90 degrees the loads are still the normal ones (a captive case to 91.5 degrees, a march to
  91.1). At 95 to 105 degrees a captive case gives loads 16 to 2,200 times those with no joint
  angle on the reference. With `free_wake_m=None` a march is steady at 6.5 times the normal
  load at 92.1 degrees, and from about 93 degrees its loads grow step by step (3.9e21 N after
  80 steps at 95.1 degrees). Two lines of the GPU engine can come with it: the solve of a
  captive case does not converge there (`"solve residual ... above 1e-05"`), and with
  `free_wake_m=None` a march stops with a fault when its fp32 values overflow. With the
  default free wake these marches were not seen to grow or to stop (README, the limits of the
  free wake; the cause is not examined); the result is not valid with either value.
- The wake core near 0 (rulings P6 and P13): at a welded strut foot the two engines differ above
  the run band with `wake_core` 0 (the line of `junction_without_core`; a state that is not
  supported: in the kernel tests up to 1.9e-3 of the largest velocity, 1.8e-3 of the largest
  strip force and 1.6e-3 of the largest part force; force 1.70e-3 and moment
  1.66e-3 in a 200-step march of the boat) and also with a small core above 0 and no line
  (measured: in band at 0.01 and above; 5.6e-4 at 0.003 on the T ahead with the 4412 foil,
  3.1e-4 at 0.001 on the boat). `Simulator.fp32_difference` does not show it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING, Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._blas import blas_on_one_thread
from hydrosandbox._checks import check_type, is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox._version import code_id
from hydrosandbox.case.cases import BODY_VELOCITIES, SEA_REFUSAL, Captive, Prescribed
from hydrosandbox.case.laws import law_values
from hydrosandbox.case.result import (
    ElementStrips,
    Fields,
    PartLoads,
    PartStrips,
    PodLoads,
    Result,
    SeaRecord,
    element_strips,
)
from hydrosandbox.definition.craft import Craft, command_map_of, frame_tree_of
from hydrosandbox.definition.parts import Flap, Joint, Pod, Propeller
from hydrosandbox.errors import (
    InvalidDefinition,
    LooksLikeDegrees,
    MissingHullTables,
    NoDevice,
    UnknownKeys,
    nearest,
)
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Quantity, Signal
from hydrosandbox.health import HealthLine, Kind, at_step, build_notes
from hydrosandbox.mesh.lattice import SAME_ETA
from hydrosandbox.mesh.mesh import Mesh, check_shape
from hydrosandbox.mesh.solve import ENGINES, Solve
from hydrosandbox.sea import Sea, SeaFrame
from hydrosandbox.sensors.suite import SensorSuite
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.appendages import (
    Appendages,
    WaterlineItem,
    appendage_loads,
    appendages,
    strut_loads,
    waterline_items,
)
from hydrosandbox.sim.body import cg_of, mass_matrix, pose_step, quaternion, rotation
from hydrosandbox.sim.cavitation import cavitation_check
from hydrosandbox.sim.cavitation_loss import cavitation_loss as loss_of
from hydrosandbox.sim.hulls import HULL_NOT_IN_FLIGHT_KIND, flight_hulls
from hydrosandbox.sim.propulsion import PropellerItem, carried_notes, propeller_items
from hydrosandbox.sim.sea_report import foil_fit_points, points_above_sea, sea_record
from hydrosandbox.sim.validity import ChordCheck, DragCheck, HingeCheck, captive_line
from hydrosandbox.sim.ventilation import StartAir, flight_air
from hydrosandbox.solver.drag_tables import StripDrag, StripTables, strip_tables
from hydrosandbox.solver.hinge import FlapTables, flap_section_moments, flap_tables, hinge_notes
from hydrosandbox.solver.layout import Geometry, Layout, layout
from hydrosandbox.solver.lift_tables import (
    StripLift,
    StripStall,
    coupling_pass,
    lattice_cl,
    part_b_drag,
    read_factors,
    strip_lift,
)
from hydrosandbox.solver.pod_flow import PodFlow, pod_flow
from hydrosandbox.solver.reference.cut import Cut, cut, wet_geometry
from hydrosandbox.solver.reference.drag import section_drag
from hydrosandbox.solver.reference.junction import JunctionWake, junction_wake
from hydrosandbox.solver.reference.kernels import (
    kinematic_normal,
    ring_lift,
    solve_steady,
    steady_matrix,
)
from hydrosandbox.solver.reference.loads import Loads, free_stream_force, loads, segment_middles
from hydrosandbox.solver.reference.step import (
    CAPTIVE_SOLVES,
    FlowSettings,
    onset_of_body,
    straight_step_wake,
)
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.reference.waves import (
    WAVE_PART_UNSTEADY_KIND,
    WAVE_UNSTEADY,
    WaveSetup,
    min_speed_of,
    wave_frame,
    wave_lines,
    wave_matrix,
    wave_sources,
    wave_velocity,
)
from hydrosandbox.solver.sea_step import SeaFit, SeaStep, fit_points, sea_steps
from hydrosandbox.solver.surface import Pose, pose_from, pose_of
from hydrosandbox.solver.surface import depth as surface_depth
from hydrosandbox.solver.table_jobs import kept_solve
from hydrosandbox.solver.ventilation import AirInput, air_pass, unit_factors, wet_line
from hydrosandbox.store import Store
from hydrosandbox.units import angle_rad

if TYPE_CHECKING:
    from hydrosandbox.sim.advance import Outputs, State
    from hydrosandbox.sim.engines import EngineRun, ReferenceEngine, WarpEngine
    from hydrosandbox.sim.linear import LinearModel
    from hydrosandbox.sim.linearize import Jacobian
    from hydrosandbox.sim.trim import Motion, Trim, TrimContext, TrimProblem

FP32_LINE = "fp32 test solve differs from fp64 by {value:.1e} (above 2e-05)"
"""The build note of each result of a GPU simulator whose test solve of the build differs
from the reference by more than the band of the kernels (design 19.27, decision 14). The value is
of the circulation of the test solve only (`Simulator.fp32_difference`): it does not show a
difference of the loads at a welded strut foot with no core or a small core."""
FP32_DIFFERS_KIND = Kind("fp32_differs")
"""The kind of `FP32_LINE`: a build note of the GPU engine (`WarpEngine.health_lines`). Its
number is the distance past the band of the kernels. No subject."""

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
ROTATION_WITH_STRAIGHT_WAKE_KIND = Kind("rotation_with_straight_wake")
"""The kind of `ROTATION_WITH_STRAIGHT_WAKE`: a run line. No subject, no number."""

POSE_NO_EFFECT = "height and attitude have no effect with free_surface='none'"
"""The health line of a captive or a prescribed case with a pose on a simulator with
`free_surface="none"` (plan ruling P5): in unbounded water the pose does not change a load. A
case with a sea does not get it: its start height sets the depth of the water velocity of the
sea."""
POSE_NO_EFFECT_KIND = Kind("pose_no_effect")
"""The kind of `POSE_NO_EFFECT`: a run line. No subject, no number."""

VERTICAL_BAND = 1e-9
"""The largest vertical velocity in the earth frame `|w_e|` of a public captive case with a free
surface, as a fraction of its speed `U` (decision D3, plan ruling P6). It is a round-off band of
the values that the D3 text gives (`case_pose`), not physics (no source)."""


def start_pose(solve: Solve, case: Captive | Prescribed, owner: str
               ) -> tuple[Pose | None, tuple[HealthLine, ...]]:
    """The pose of `case` (its `pose`, free-surface design 5.1 and 6, plan ruling P5) for the
    solve `solve`, and its health lines. `owner`: `"captive"` or `"prescribed"`, the owner of
    the refusal.

    - A prescribed case with a sea needs `flight.height` in its pose for each `free_surface`
      value (sea design 6.3; else `InvalidDefinition` with the field `pose`).
    - `solve.free_surface` `"none"`: no pose (None). A case with a pose and no sea gets
      `POSE_NO_EFFECT`.
    - Else the case needs `flight.height` in its pose (else `InvalidDefinition` with the field
      `pose`). The pose is `pose_of(height, roll, pitch)`; a roll or a pitch not given is 0."""
    pose_values = dict(case.pose)
    sea = case.sea if isinstance(case, Prescribed) else None
    if sea is not None and flight.height not in pose_values:
        raise refused(
            owner,
            "a sea needs the start height: the water velocity of the sea decays with the depth",
            case.declared_at,
            field="pose",
            keys=[str(flight.height)],
        )
    if solve.free_surface == "none":
        return None, ((POSE_NO_EFFECT_KIND.line(POSE_NO_EFFECT),) if pose_values and sea is None
                      else ())
    if flight.height not in pose_values:
        raise refused(
            owner,
            f"free_surface={solve.free_surface!r} needs the height of the body origin above "
            "calm water: give pose={hs.flight.height: <m>, hs.flight.pitch: <rad>} to the "
            f"{type(case).__name__} case (hs.flight.height is positive up)",
            case.declared_at,
            field="pose",
            keys=[str(flight.height)],
        )
    return pose_of(pose_values[flight.height], pose_values.get(flight.roll, 0.0),
                   pose_values.get(flight.pitch, 0.0)), ()


def march_poses(case: Prescribed, nu: NDArray[np.float64], dt_s: float) -> tuple[Pose, ...]:
    """The pose against calm water at the start of each step of the march of `case` at the body
    velocities `nu` (N, 6) (`Simulator.prescribed`): the first from the start pose of the case
    (the quaternion of its roll and pitch with no yaw, the body origin at NED z = -height), each
    next one moved by `body.pose_step` at the body velocities of its step (as `advance`)."""
    values = dict(case.pose)
    attitude = quaternion(values.get(flight.roll, 0.0), values.get(flight.pitch, 0.0))
    position = np.array([0.0, 0.0, -values[flight.height]])
    poses = [pose_from(position, attitude)]
    for n in range(1, len(nu)):
        attitude, position = pose_step(attitude, position, nu[n], dt_s)
        poses.append(pose_from(position, attitude))
    return tuple(poses)


def march_frames(case: Prescribed, nu: NDArray[np.float64], dt_s: float
                 ) -> tuple[SeaFrame, ...]:
    """The frame of the body at the start of each step of the march of `case` in a sea, at the
    body velocities `nu` (N, 6): the loop of `march_poses` with the heading of the case. The
    start attitude is `quaternion(roll, pitch, radians(case.heading_deg))` and the body origin
    starts at NED (0, 0, -height). Each frame holds the NED place of the body origin, the
    rotation body to NED (`body.rotation` of the attitude) and the time `n * dt_s` of step n.
    The case needs `flight.height` in its pose (`start_pose`)."""
    values = dict(case.pose)
    attitude = quaternion(values.get(flight.roll, 0.0), values.get(flight.pitch, 0.0),
                          math.radians(case.heading_deg))
    position = np.array([0.0, 0.0, -values[flight.height]])
    frames = [SeaFrame(position, rotation(attitude), 0.0)]
    for n in range(1, len(nu)):
        attitude, position = pose_step(attitude, position, nu[n], dt_s)
        frames.append(SeaFrame(position, rotation(attitude), n * dt_s))
    return tuple(frames)


def case_pose(solve: Solve, case: Captive, nu: NDArray[np.float64]
              ) -> tuple[Pose | None, tuple[HealthLine, ...]]:
    """The pose of the captive case `case` at the body velocities `nu` (6,), and its health
    lines (`start_pose`; free-surface design 5.1 and 6; plan rulings P5 and P6).

    Decision D3: with a free surface the case is refused (`InvalidDefinition`, field `heave`)
    when the vertical velocity of the body origin in the earth frame `w_e = down . nu[:3]` is
    above `VERTICAL_BAND` times the speed `U = |nu[:3]|`. `down` is the last row of the rotation
    from body axes to NED (`pose_of`), so `w_e = -sin(p) u + cos(p) sin(r) v + cos(p) cos(r) w`
    at the roll r and the pitch p. A craft that moves up or down through a fixed plane is not a
    steady case, and its straight wake can cross the plane. The text gives two ways to make
    `w_e` zero (ruling of the task 3 review, stage 5 plan): the heave at the pose of the case,
    `w = (u sin(p) - v cos(p) sin(r)) / (cos(p) cos(r))`, and the pitch at the body velocities of
    the case, `p = atan2(v sin(r) + w cos(r), u)` (at roll 0 and sway 0, `atan2(w, u)`: a heave
    given as a pitch). Each is at full precision (`repr`): a value cut to 6 digits misses the
    band by about 1e-8 U, so a case made from the text would be refused again.

    Only `Simulator.captive` calls it: the internal steady solves of the trim and of
    `linearize` are not refused (plan ruling P6)."""
    pose, lines = start_pose(solve, case, "captive")
    if pose is None:
        return None, lines
    speed = float(np.linalg.norm(nu[:3]))
    vertical = float(pose.down @ nu[:3])
    if abs(vertical) > VERTICAL_BAND * speed:
        pose_values = dict(case.pose)
        roll = pose_values.get(flight.roll, 0.0)
        pitch = pose_values.get(flight.pitch, 0.0)
        u, v, w = (float(value) for value in nu[:3])
        heave = ((u * math.sin(pitch) - v * math.cos(pitch) * math.sin(roll))
                 / (math.cos(pitch) * math.cos(roll)))
        level = math.atan2(v * math.sin(roll) + w * math.cos(roll), u)
        raise refused(
            "captive",
            f"the body origin moves {'down' if vertical > 0.0 else 'up'} through the calm-water "
            f"plane at w_e = {vertical:.6g} m/s (the NED z of the body velocity at the pose); "
            f"with free_surface={solve.free_surface!r} give the incidence with the pitch of "
            "pose=, not with a vertical velocity. Two ways make w_e zero: at the pose of the "
            f"case (roll {roll!r} rad, pitch {pitch!r} rad) and the surge {u!r} m/s and sway "
            f"{v!r} m/s, heave = (surge sin(pitch) - sway cos(pitch) sin(roll)) / "
            f"(cos(pitch) cos(roll)) = {heave!r} m/s; or at the body velocities of the case, "
            f"pitch = atan2(sway sin(roll) + heave cos(roll), surge) = {level!r} rad",
            case.declared_at,
            field="heave",
            w_e=vertical,
            speed=speed,
        )
    return pose, ()


VISCOUS_SETTING_KIND = Kind("viscous_setting")
"""The kind of `viscous_line`: a statement of the settings, not of a limit. No subject, no
number."""


def viscous_line(solve: Solve) -> HealthLine:
    """The build line of a simulator with section tables (design 19.36, "The config": "A result
    names its setting"; ruling F12 of the plan `2026-11-27-force-balance`): the transition
    setting, the viscosity and the count of section tables. Each captive and prescribed result,
    trim, Jacobian and step of `advance` has it, with the other build notes. The build makes it
    a build note."""
    tables = solve.tables
    assert tables is not None
    return VISCOUS_SETTING_KIND.line(
        f"viscous: the {solve.transition} setting, viscosity {solve.viscosity_m2s:g} m2/s, "
        f"{len(tables)} tables"
    )


JUNCTION_WITHOUT_CORE_KIND = Kind("junction_without_core")
"""The kind of the line of `junction_without_core`. Its subject: the parts of each snapped
junction end, in the order of the text. No number."""


def junction_without_core(mesh: Mesh, solve: Solve) -> tuple[HealthLine, ...]:
    """The health line of a simulator with `Solve.wake_core` 0 on a mesh with a snapped
    junction end (design 19.23; ruling R16 of the plan; module docstring), or no line.

    This state is not supported (ruling of Denis, 2026-11-27): with no core a load point or a
    velocity point a few micrometres from a vortex line of the other part gives an fp32 result
    outside the bands of the engines. The engines are not held to their bands there, and the
    tests keep only guards on the size of the known difference. `captive`, `prescribed`, the
    trim (`Trim.health`), `linearize` (`Jacobian.health`, so also `LinearModel.health`) and each
    step of `advance` (`Outputs.health`) give the line one time. The build makes it a build
    note."""
    if solve.wake_core != 0.0 or not mesh.snapped_ends:
        return ()
    pairs = ", ".join(f"{part} on {other}" for part, _, other in mesh.snapped_ends)
    names = tuple(name for part, _, other in mesh.snapped_ends for name in (part, other))
    line = JUNCTION_WITHOUT_CORE_KIND.line(
        f"wake_core 0 with a junction ({pairs}): the loads at the junction have no core and are "
        "not valid (design 19.23)",
        subject=names,
    )
    return (line,)


FORCE_CHECK_FLOOR_N = 1e-9
"""The force check (`force_check_differences`, a diagnostic: design 19.21) needs a scale above
this value in N. The scale is the sum over the lifting parts of the sizes of their free-stream
forces; a sum of sizes does not cancel, so it is at or below this value only when each part has
a free-stream force of zero to round-off (for example symmetric sections at incidence 0, or no
flow). The quotient then has no meaning. A numerical guard (no source)."""


# The document module is imported inside these two functions only: it imports the records of
# the mesh layer (`Solve`), as `Solve.mesh_id` imports it.


def _document_of(obj: object) -> dict[str, Any]:
    from hydrosandbox.project.document import to_document

    return to_document(obj)


def _identity(doc: Mapping[str, Any]) -> str:
    from hydrosandbox.project.document import identity

    return identity(doc)


SIMULATOR_LAYERS = ("shape", "mechanism", "mass", "propulsion", "actuation")
"""The layers of a craft that a simulator reads (`Craft.ids`, design 6.6): the mesh and the
layout read the shape, the frames and the command map read the mechanism, the trim and the
time march read the mass and the propellers, and the time march reads the actuators. The
sensor suite of `build` (`sensors.suite.SensorSuite`) reads the place and the direction of its
parts (a height radar, ...) in the `sensors` layer, but it only reads the motion: no value of a
step changes, so that layer is not one of these and the identity of the simulator does not hold
it (sensors design 7a, call 1)."""

TRIM_LAYERS = ("shape", "mechanism", "mass", "propulsion")
"""The layers of a craft that a trim reads (design 6.7): all but the actuation (a trim reads
the travel of each thing, in the mechanism, and no law of an actuator) and the sensors. A
Jacobian and a linear model keep the identities of their trim."""

RESULT_LAYERS = ("shape", "mechanism", "mass", "propulsion")
"""The layers of a craft that the result of a case reads: the lattice and the frames, the
centre of gravity (`Result.cg_m`: the body and the point masses) and the notes of the
propellers on a joint frame (the build lines). A case has no actuator."""

TRIM_IDS = (*TRIM_LAYERS, "mesh", "flow", "viscous", "engine", "platform", "code")
"""The names of the ids in the `made_by` of a trim, of its Jacobian and of its linear model, in
this order: the layers of the craft that a trim reads (`TRIM_LAYERS`),
the three ids of the solve (the viscous id after the kept tables are read), the engine
(`ENGINES`), the platform (`engines.platform_of`) and the code id. No id of the simulator: an
edit of a time constant keeps a trim (design 6.7)."""

STATE_IDS = (*TRIM_IDS, "actuation")
"""The names of the ids in the `made_by` of a `State` and of a `Command`: those of the trim and
the actuation id of the craft. The time march reads the laws of the actuators. A flight with its
hulls in the water (`sim.hulls.flight_hulls`) has the id `hull` of the hull layer too."""

RESULT_IDS = (*RESULT_LAYERS, "mesh", "flow", "viscous", "case", "engine", "platform", "code")
"""The names of the ids in the `made_by` of the `Result` of a captive or a prescribed case."""


def _layers(craft: Craft, names: tuple[str, ...]) -> dict[str, str]:
    """The ids of the layers `names` of `craft`, by layer name (`Craft.ids`)."""
    ids = craft.ids
    return {name: getattr(ids, name) for name in names}


def _not_own(caller: str, what: str, made_by: Mapping[str, str],
             own: Mapping[str, str]) -> InvalidDefinition:
    """The refusal of `Simulator._check_own`: each id of `own` that `made_by` does not hold or
    holds with another value, with the two values, and each name of `made_by` that is not an id
    of this simulator (for example `simulator`, a name that older code wrote in a `made_by`)."""
    differ = [name for name in own if made_by.get(name) != own[name]]
    extra = [name for name in made_by if name not in own]
    found = dict(made_by)
    parts = [
        f"{name} {found[name]} (this simulator: {own[name]})" if name in found
        else f"no {name} (this simulator: {own[name]})"
        for name in differ
    ] + [f"{name} {found[name]} (not an id of this simulator)" for name in extra]
    if not any(name in found for name in own):
        head = f"this {what} was made by no simulator of this code (its made_by is {found!r})"
    else:
        head = f"this {what} was made by another simulator: the ids that differ are " + (
            "; ".join(parts))
    again = (f"make the {what} again with this simulator: sim.{what}(trim) takes the trim of a "
             "simulator with the same trim ids" if what in ("state", "command")
             else "make it again with this simulator")
    return InvalidDefinition(
        f"{caller}: {head}; {again}",
        data={what: found, "simulator": dict(own), "differ": differ, "extra": extra},
    )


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
    """The length of the wake of a march when `hs.Solve(..., wake_length_m=None)`: the distance
    along body x from the foremost to the aftmost trailing edge of the lifting parts (at zero
    joint angles), plus `WAKE_SPANS` times `largest_span_m`. The march measures the length of a
    wake from the trailing edge of its own part, so the wake of each part reaches 2 lattice spans
    behind the aftmost trailing edge (design 9.3; `alvarez2024a` §IV.A; `WAKE_SPANS`)."""
    return float(np.ptp(layout.te_nodes[..., 0])) + WAKE_SPANS * largest_span_m(layout)


class CaptiveSolve(NamedTuple):
    """The steady solve of a captive case (`captive_solve`). `wake`: the straight wake of the
    solve (design 19.25, decision 4), its rings start at `junction.lead`; `junction`: the wake
    geometry of the junctions (design 19.23, rule E), the same as `wake.junction`; `drag`: the
    section drag of the strips (`reference.drag.section_drag`) when the solve got tables, else
    None. With part B of the lift corrections (`StripLift.mode` `"coupled"`):
    `lift_incidence` (S,), the sum of the corrections of each strip (rad), and `lift_residual`,
    the largest `|cl_t - cl_l|` after the last solve; else zeros and 0.0. `cut`: the cut at the
    calm-water plane (`reference.cut.Cut`, free-surface design 5.3) with a free surface, else
    None; `geometry` is then the wet geometry (`cut.wet_geometry`). `wave_lines`: the health
    lines of the wave part (`reference.waves.wave_lines`, records) with `free_surface="wave"`,
    else empty."""

    geometry: Geometry
    gamma: NDArray[np.float64]
    wake: StepWake
    loads: Loads
    junction: JunctionWake
    drag: StripDrag | None
    lift_incidence: NDArray[np.float64]
    lift_residual: float
    cut: Cut | None = None
    wave_lines: tuple[HealthLine, ...] = ()


def wave_setup(lay: Layout, solve: Solve) -> WaveSetup | None:
    """The wave part of a build (free-surface design 5.5, 7; plan rulings P3, P4): None with
    `solve.free_surface` not `"wave"` (no table is read). With `"wave"`: the table of
    `solve.wave_table` (a path), or of `wave_table.DEFAULT_FILE` (read at the time of the call)
    when it is None (`wave_table.shared`: the builds of one file share one read-only table), and
    the lowest speed of k0, `solve.wave_min_speed_ms` or `waves.min_speed_of` the layout. No
    table file, or a table of another kernel or grid: `MissingWaveTable` (`hs.MissingWaveTable`)
    with the command that builds it, at build (never in a step). A table whose key is not the
    key in the flow id of the solve (`Solve.wave_table_key`, kept from the first ask of the id:
    then the table was missing or another file) is refused (`InvalidDefinition`, owner
    `build`, field `wave_table`): the results would carry the id of another table."""
    if solve.free_surface != "wave":
        return None
    from pathlib import Path

    from hydrosandbox.solver import wave_table

    path = wave_table.DEFAULT_FILE if solve.wave_table is None else Path(solve.wave_table)
    table = wave_table.shared(path)
    if solve.wave_table_key != table.key:
        raise refused(
            "build",
            f"the flow id of the solve holds the wave table key {solve.wave_table_key!r}, "
            f"but the table at {path} has the key {table.key[:12]}...: the id was made before "
            "the table was built or changed; make the solve again (`solve.with_()`) so that its "
            "flow id reads the present table",
            solve.declared_at, field="wave_table", value=str(path))
    low = solve.wave_min_speed_ms
    return WaveSetup(table, min_speed_of(lay, table.grid) if low is None else float(low))


AIR_CAPTIVE_SOLVES = 16
"""The passes of a captive case with ventilated strips (reference engine). A numerical choice: the
ventilated slope is a quarter of the wet one, so one pass closes about half of the difference."""


def captive_solve(
    lay: Layout,
    solve: Solve,
    nu: NDArray[np.float64],
    angles: Mapping[Signal, float],
    span_m: float,
    *,
    junction_core: float | None = None,
    tables: StripTables | None = None,
    lift: StripLift | None = None,
    pose: Pose | None = None,
    wave: WaveSetup | None = None,
    air: AirInput | None = None,
    pods: PodFlow | None = None,
) -> CaptiveSolve:
    """The steady solve of `Simulator.captive` (module docstring): the geometry of `lay` at
    `angles`, the straight wake along the onset of the body velocity `nu` (6,), of
    `STRAIGHT_WAKE_SPANS` times `span_m` (`largest_span_m`), the wake core of
    `solve.wake_core`, the circulation and the loads. `junction_core`: `delta_v` of the
    junction core of the loads (design 19.17, rule C); None gives `solve.wake_core`, the
    rule of the simulator. The record of stage 2a gives 0 for the loads with the wake core and no
    junction core (`scripts/validate_stage2a.py`, item 12); there is no public setting for it.
    Internal: not in `hydrosandbox.__all__`.

    At a junction (design 19.23, rule E; `willis2006` §4.1) the wake of the part that ends ahead
    starts at the common point (`junction_wake`), its patch triangles are in the matrix and in
    the loads, with the core of `patch_core` when `wake_core` is above 0. One `StepWake` of
    `straight_step_wake` goes to the matrix and to the loads (design 19.25, decision 4).

    `tables`: the section tables of the strips (`drag_tables.strip_tables`), or None (no
    drag). With tables the solve also gives the section drag (`reference.drag.section_drag`,
    design 19.36) with `strip_onset = onset_of_body(nu, geometry.strip_point)`: the body onset
    only, as at the other points of a captive solve (no joint motion and no gust), the flap
    angles of `angles` (0 for a flap that is not in it) and `solve.density_kgm3`.

    `lift`: the lift tables of the strips (`lift_tables.strip_lift`), or None (no correction).
    With a record (and `tables`) the solve applies part A of the lift corrections
    (lift-corrections design 6.2): the factors of each strip at the speed of the same
    `strip_onset` (`lift_tables.read_factors`), their `RingLift` (`kernels.ring_lift`) on the
    right side of `solve_steady`. With None no function of part A is called.

    Part B (`lift.mode` `"coupled"`, lift-corrections design 6.3; ruling R4 of its plan): a
    captive case starts the correction at 0 and solves `CAPTIVE_SOLVES` times in all with one
    matrix: the solve of part A, then `CAPTIVE_SOLVES - 1` passes of `lift_tables.coupling_pass`
    (its `d_alpha` added to the incidence of each strip, then a solve). A last `coupling_pass`
    on the last circulation gives `lift_residual`; its `d_alpha` is not used. The count is fixed
    (no early stop at the band), so the Warp engine runs the same passes: one pass after each of
    its `CAPTIVE_SOLVES` runs of the solve, the last one for the residual only. A circulation
    that is not a number stops the passes (the engine gives the fault line `not_a_number_line`).

    `pose`: the pose against calm water (`solver.surface.Pose`, free-surface design 5.1). With
    `solve.free_surface` not `"none"` it is needed (None raises `ValueError`, a fault of the
    code), and the negative image (design 5.2) is in the matrix (the bound rings, the straight
    wake and the patch: `kernels.steady_matrix`) and in the loads (`reference.loads.loads`).
    With `"none"` it is not read.

    The cut at the plane (free-surface design 5.3, `reference.cut`), with a pose: a strut that
    the plane crosses gets the wetted-span layout (`cut.wet_geometry`), so its straight wake
    starts at its new trailing-edge nodes. A dry ring gets an identity row, a zero column and a
    zero right side (also in each pass of part B), so it and its straight wake have the
    circulation 0; a dry strip gets no correction of part B and no residual (no source: a dry
    strip has no section in the water). The section drag and the unsteady load use the area
    fractions (`Cut.strip_wet`, `Cut.ring_wet`). `CaptiveSolve.cut` holds the cut.

    The wave part (free-surface design 5.5, `reference.waves`), with `solve.free_surface`
    `"wave"` and `wave` (the table and the lowest speed; needed then, None raises `ValueError`,
    a fault of the code): its columns are in the matrix (`waves.wave_matrix`, with no lag; also
    in each pass of part B), and the loads get its velocity at the segment middles from the
    circulation of the solve (`waves.wave_velocity`). The frame and k0 come from `nu` and the
    pose (`waves.wave_frame`). `CaptiveSolve.wave_lines` holds its health lines.

    `pods`: the tables of the flow of the pods (`pod_flow.PodFlow`), or None. The straight wake at
    the pods is in the matrix, with no lag."""
    if solve.free_surface == "none":
        pose = None
    elif pose is None:
        raise ValueError(
            f"captive_solve: free_surface={solve.free_surface!r} needs the pose of the case; the "
            "caller gave none (a fault of the code, not of the input)"
        )
    if solve.free_surface != "wave":
        wave = None
    elif wave is None:
        raise ValueError(
            'captive_solve: free_surface="wave" needs the wave table (wave=); the caller gave '
            "none (a fault of the code, not of the input)"
        )
    geometry = lay.geometry(angles)
    made, dry, strip_dry = None, None, None
    if pose is not None:
        made = cut(lay, geometry, pose)
        geometry = wet_geometry(lay, geometry, made)
        dry, strip_dry = made.dry, made.strip_wet == 0.0
    onset_at = partial(onset_of_body, nu)
    junction = junction_wake(lay, geometry)
    factor = solve.wake_core
    wake = straight_step_wake(lay, geometry, junction, nu, STRAIGHT_WAKE_SPANS * span_m, factor)
    columns, lag, counts = None, None, {"floor": 0, "clamped": 0}
    if wave is not None and pose is not None:
        frame, k0, low = wave_frame(pose, nu, wave.min_speed_ms)
        sources = wave_sources(lay, geometry, made, pose)
        columns = wave_matrix(wave.table, sources, geometry.collocation, geometry.normals, pose,
                              frame, k0, receive=sources.ring_receiver, counts=counts)
        lag = (frame, k0, low, sources)
    pod_wet, straight, pod_right = None, None, None
    if pods is not None:
        pod_wet = pods.wet(lay, angles, pose)
        straight = pods.unit_water(wake)
        add = pods.matrix(geometry.normals, pod_wet)
        np.add.at(add.T, lay.te_ring,
                  pods.matrix_of_water(geometry.normals, pod_wet, straight).T)
        no_water = np.zeros((len(pod_wet), pods.line.shape[3], 3))
        still = pods.velocity(pod_wet, nu, no_water, None)[:len(add)]
        pod_right = -np.sum(still * geometry.normals, axis=1)
        columns = add if columns is None else columns + add
    flap = np.array([float(angles.get(s, 0.0)) for s in lay.flap_signals])
    ring, factors, speed = None, None, None
    incidence, residual = np.zeros(len(lay.te_ring)), 0.0
    if air is not None or (tables is not None and lift is not None):
        strip_onset = onset_at(geometry.strip_point)
        speed = np.sqrt(np.sum(strip_onset * strip_onset, axis=1))
        factors = (unit_factors(len(speed)) if lift is None
                   else read_factors(lift, speed, lay.strip_chord_m))
        ring = ring_lift(lay, geometry, factors, speed, flap)
    coupled = lift if lift is not None and lift.mode == "coupled" else None
    if (ring is not None and factors is not None and speed is not None
            and (coupled is not None or air is not None)):
        def one_pass(gamma: NDArray[np.float64], incidence: NDArray[np.float64]
                     ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
            cl_l = lattice_cl(gamma[lay.te_ring], speed, chord)
            if air is not None:
                deep = (np.zeros(len(speed)) if pose is None
                        else surface_depth(pose, geometry.strip_point))
                return air_pass(line, factors, cl_l, speed, chord, strip_flap, incidence, deep,
                                air, coupled)[:2]
            assert coupled is not None
            return coupling_pass(coupled, cl_l, speed, chord, strip_flap, factors, incidence)

        line = wet_line(lay, lift)
        matrix = steady_matrix(geometry, lay.te_ring, wake, point_part=lay.ring_part,
                               pose=pose, dry=dry, wave=columns)
        right = -kinematic_normal(onset_at(geometry.collocation), geometry, ring)
        if pod_right is not None:
            right = right + pod_right
        if dry is not None:
            right[dry] = 0.0
        gamma = np.linalg.solve(matrix, right)
        chord = lay.strip_chord_m
        strip_flap = np.append(flap, 0.0)[lay.strip_flap]
        for _ in range(CAPTIVE_SOLVES - 1 if air is None else AIR_CAPTIVE_SOLVES):
            if not np.all(np.isfinite(gamma)):
                break
            d_alpha, _ = one_pass(gamma, incidence)
            if strip_dry is not None:
                d_alpha[strip_dry] = 0.0
            incidence = incidence + d_alpha
            right = right - ring.scale * ring.speed_ms * d_alpha[lay.ring_strip]
            if dry is not None:
                right[dry] = 0.0
            gamma = np.linalg.solve(matrix, right)
        if np.all(np.isfinite(gamma)):
            _, difference = one_pass(gamma, incidence)
            if strip_dry is not None:
                difference[strip_dry] = 0.0
            residual = float(np.max(np.abs(difference), initial=0.0))
    else:
        gamma = solve_steady(
            geometry, lay.te_ring, onset_at(geometry.collocation), wake, point_part=lay.ring_part,
            lift=ring, pose=pose, dry=dry, wave=columns, added_right=pod_right,
        )
    middle_wave = None
    lines: tuple[HealthLine, ...] = ()
    if lag is not None and wave is not None and pose is not None:
        frame, k0, low, sources = lag
        middle_wave, more = wave_velocity(wave.table, sources, gamma, segment_middles(geometry),
                                          pose, frame, k0, receive=sources.middle_receiver)
        counts = {name: counts[name] + more.get(name, 0) for name in counts}
        lines = wave_lines(sources, counts, low)
    if pods is not None and pod_wet is not None and straight is not None:
        water = np.einsum("kasy,s->kay", straight, gamma[lay.te_ring])
        made_flow = pods.velocity(pod_wet, nu, water, gamma)[len(gamma):]
        middle_wave = made_flow if middle_wave is None else middle_wave + made_flow
    out = loads(
        lay, geometry, gamma, np.zeros_like(gamma), onset_at(segment_middles(geometry)), wake,
        gamma[lay.te_ring], solve.density_kgm3,
        junction_core=factor if junction_core is None else junction_core, pose=pose,
        ring_wet=None if made is None else made.ring_wet, wave_velocity=middle_wave,
    )
    drag = None
    if tables is not None:
        # A `gamma` that is not a number gives a section drag that is not a number (the read of
        # `drag_tables` keeps it), not an error: the engine gives the fault line
        # (`not_a_number_line`), as `reference.step.step` does for a step.
        with np.errstate(over="ignore", invalid="ignore"):
            coefficient = None
            if coupled is not None and factors is not None and speed is not None:
                coefficient = part_b_drag(
                    coupled, lattice_cl(gamma[lay.te_ring], speed, lay.strip_chord_m), speed,
                    lay.strip_chord_m, np.append(flap, 0.0)[lay.strip_flap], factors, incidence)
            drag = section_drag(lay, geometry, gamma, onset_at(geometry.strip_point), tables,
                                flap, solve.density_kgm3,
                                wet=None if made is None else made.strip_wet,
                                coefficient=coefficient)
    return CaptiveSolve(geometry, gamma, wake, out, junction, drag, incidence, residual, made,
                        lines)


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


def _read_only_rows(rows: NDArray[np.int64]) -> NDArray[np.int64]:
    """`rows` made read-only: each result of the simulator shares them (`PartStrips.rows`)."""
    rows.setflags(write=False)
    return rows


def part_elements(lay: Layout, mesh: Mesh) -> tuple[tuple[ElementStrips, ...], ...]:
    """The strips of each element of each lifting part of `lay`, in the order of
    `Layout.part_names` (`case.result.element_strips`): the elements of the shape that the mesh
    was made from (`Layout.shape_of`, ruling W13 of the stage 3 plan) and the node `eta` of the
    lattice of the part in `mesh`, with the rule of the lattice for one hard point (`SAME_ETA`).
    Made one time by the simulator and by each `StepTable`."""
    return tuple(
        element_strips(lay.shape_of(index).elements, mesh.lattices[name].eta, name, SAME_ETA)
        for index, name in enumerate(lay.part_names)
    )


class _ViscousLoads(NamedTuple):
    """The viscous loads of a run: `part_wrench` (..., parts, 6) (the section drag and the
    junction drag of each part), `strip_drag` (..., S, 3), `pod_wrench` (..., P, 6) and the
    health lines of the section tables and of the struts at the waterline (`health_lines`; for a
    run in time the step lines of each step)."""

    part_wrench: NDArray[np.float64]
    strip_drag: NDArray[np.float64]
    pod_wrench: NDArray[np.float64]
    health_lines: tuple[HealthLine, ...]


def build(craft: Craft, mesh: Mesh, solve: Solve, *, device: str | None = None,
          store: Store | None = None, sensors: SensorSuite | None = None,
          hulls: bool = True, cavitation: bool = False, cavitation_loss: str | None = None
          ) -> Simulator:
    """The simulator of `craft` with `mesh` and `solve` on the engine `solve.engine` (design
    19.27, decision 1; design 6.8): `"warp"` (the default) runs the cases on the GPU in fp32, on
    the CUDA device `device` of Warp (None: `"cuda:0"`); `"reference"` runs them with the fp64
    NumPy reference on the host (the test oracle; no GPU). A GPU build solves one test case on
    the two engines (`Simulator.fp32_difference`). A captive case or a march in which a part
    moves trailing edge first (the flow more than 90 degrees from its chord) is outside the
    lattice model: the result has the health line of `sim.validity` on the two engines (module
    docstring).

    Refused (`InvalidDefinition`, with the site of this call): a `craft`, a `mesh` or a
    `solve` of another type, a `device` that is not a text or that comes with the engine
    `"reference"`, and a mesh that was not made for `craft`; a `solve` whose mesh id
    (`Solve.mesh_id`), time step, reference speed or speed range is not that of the solve of the
    mesh (with the site of the solve): the mesh was made for other mesh settings (another time
    step, speed or part counts). The flow and the viscous settings of `solve` can differ from
    those of the mesh: give your solve with other flow or viscous settings (`solve.with_(...)`).
    With `"warp"` and no CUDA device, or a `device` that is not one: `NoDevice`, which names a
    solve with `engine="reference"`. With `free_surface="wave"` and no wave table at the path of
    the solve (`Solve.wave_table`, or the default file), or a table of another wave kernel or
    grid: `MissingWaveTable`, with the path and the command that builds the table (`wave_setup`).
    A mesh of `hs.mesh_unchecked` is accepted.

    `store`: the store of the kept results (`hs.store.Store(folder)`). A solve with
    `tables="kept"` reads the drag tables from it (design 6.5); with no store, or a store with no
    folder, that solve is refused. A solve with no `"kept"` does not read it. The simulator keeps
    the store: each trim that it makes is kept there and read back for
    the same ids and case (`hydrosandbox.sim.kept`). With no store it keeps nothing.

    `sensors`: the sensor suite (`hs.SensorSuite`, sensors design 6.8 and 7a): each state of
    `Simulator.state` holds the sensor state of a flight, and each step of `advance` gives the
    samples of its sensors in `Outputs.samples`. The suite only reads: the values of a step,
    the ids and the identity of the simulator do not change. Refused (`InvalidDefinition`,
    field `sensors`): a value that is not a `SensorSuite`, and a suite with a model whose
    `part` is not the name of a part of `craft`. With None (the default): no sensor.

    `hulls`: True (the default) puts the hulls of the craft (`hs.Hull`) in the water of each
    flight; the store must then have their tables, else `state` and `rest_state` raise
    `MissingHullTables`. False: the water touches no hull, and each step has the note
    `hull_not_in_flight`. A captive case, a prescribed march, a trim and `linearize` read no hull,
    so a simulator with `hulls=True` and one with `hulls=False` can fly the same trim. Refused
    (`InvalidDefinition`, field `hulls`): a value that is not a bool.

    `cavitation`: True adds the cavitation warning to the health lines of each flight step
    (`sim.cavitation`): "cavitation starts" and "the lift may fall". It changes no force and no id,
    so a simulator with it and one without can fly the same trim. A captive case, a prescribed
    march, a trim and `linearize` have no warning. The store must have the cavitation tables of the
    sections: the refusal (`MissingKeys`) gives the command that makes them. Refused
    (`InvalidDefinition`): a value that is not a bool, a solve with no section tables or with
    `free_surface="none"`, and a store with no folder.

    `cavitation_loss`: `"64A309"` or `"16-309"` takes lift away from each strip where the second
    line comes, by the curve of a test of that section (`sim.cavitation_loss`). **It is a "what if",
    not a prediction**: no source supports the curve on another section. It acts only in the steps
    of a flight; a trim and a linear model stay wet. It needs `cavitation=True` and a solve with a
    `lift` that is not `"lattice"`, and it changes no id. None (the default): no loss.
    """
    return Simulator(craft, mesh, solve, device=device, store=store, sensors=sensors,
                     hulls=hulls, cavitation=cavitation, cavitation_loss=cavitation_loss)


def _cg_of(
    craft: Craft, joints: Sequence[Signal],
    angles: Mapping[Signal, float] | Sequence[Mapping[Signal, float]],
) -> NDArray[np.float64]:
    """The centre of gravity of all the masses of `craft`, body axes, at the joint angles
    `angles` (`body.cg_of` of `body.mass_matrix`; a joint of `joints` that is not in a mapping
    is at 0, as the viscous loads take it): (3,) for one mapping, (K, 3) for K steps. Steps with
    the same joint angles share one value. `Simulator._result` gives it to `Result` as the
    resolver of `Result.cg_m`: it runs only when the caller reads the centre of gravity."""
    steps = [angles] if isinstance(angles, Mapping) else list(angles)
    known: dict[tuple[float, ...], NDArray[np.float64]] = {}
    rows: list[NDArray[np.float64]] = []
    for step in steps:
        values = tuple(float(step.get(signal, 0.0)) for signal in joints)
        if values not in known:
            known[values] = cg_of(mass_matrix(craft, dict(zip(joints, values, strict=True))))
        rows.append(known[values])
    if isinstance(angles, Mapping):
        return rows[0]
    return np.array(rows, dtype=np.float64).reshape(len(rows), 3)


class Simulator:
    """A craft, its mesh and its solve settings that run cases on an engine. Make it with
    `hs.build`.

    `id` is the identity of `document()`: the ids of the layers of the craft that a simulator
    reads, the document of the solve, and the engine (its name in `ENGINES`; the device name is
    not in it, so two GPUs give the same identity). `layout` holds the flat arrays of the
    lifting parts. `engine` is `"warp"` or `"reference"`; `fp32_difference` is the difference
    of the test solve of a GPU build (None with the engine `"reference"`).
    """

    @blas_on_one_thread
    def __init__(self, craft: Craft, mesh: Mesh, solve: Solve, *,
                 device: str | None = None, store: Store | None = None,
                 sensors: SensorSuite | None = None, hulls: bool = True,
                 cavitation: bool = False, cavitation_loss: str | None = None) -> None:
        site = caller_site()
        check_type("build", "hulls", hulls, bool, site)
        check_type("build", "cavitation", cavitation, bool, site)
        check_type("build", "craft", craft, Craft, site)
        check_type("build", "mesh", mesh, Mesh, site)
        check_type("build", "solve", solve, Solve, site)
        if store is not None:
            check_type("build", "store", store, Store, site)
        if sensors is not None:
            check_type("build", "sensors", sensors, SensorSuite, site)
            missing = sensors.missing_parts(craft)
            if missing:
                raise refused(
                    "build",
                    "the sensor suite reads parts that the craft does not have: "
                    + ", ".join(f"the sensor {name!r} reads the part {part!r}"
                                for name, part in missing)
                    + f"; give the name of a part of the craft {craft.name!r}",
                    site,
                    field="sensors",
                    parts=[part for _, part in missing],
                )
        self._sensors = sensors
        # For `with_ventilation` and `with_cavitation`.
        self._device, self._with_hulls, self._with_cavitation = device, hulls, cavitation
        self._loss_name = cavitation_loss
        engine = solve.engine
        if device is not None and not isinstance(device, str):
            raise refused(
                "build",
                f"device={device!r} is {type(device).__name__}, give the name of a CUDA device "
                'as a text (for example "cuda:0") with engine="warp", or no device',
                site,
                field="device",
                value=device,
            )
        if device is not None and engine == "reference":
            raise refused(
                "build",
                f'device={device!r} is the name of a CUDA device for the engine "warp"; the '
                'solve has engine="reference": give no device, or a solve with engine="warp"',
                site,
                field="device",
                value=device,
            )
        # A mesh reads the shape layer of a craft and the mesh settings of a solve (design 6.6):
        # it is good for each craft with its shape id and each solve with its mesh id. The two
        # are compared together: two crafts with no given part counts share a mesh id.
        check_shape("build", mesh, craft, site)
        # The solve that the mesh was made with (`Mesh.made_with`): a kept mesh
        # given to another call holds the solve of that call in `mesh.solve`.
        made = mesh.made_with
        if solve.mesh_id != made.mesh_id or (
            solve.dt_s, solve.reference_speed_ms, solve.speed_range_ms
        ) != (made.dt_s, made.reference_speed_ms, made.speed_range_ms):
            # The id holds 9 significant digits; the engine reads the three values themselves.
            raise refused(
                "build",
                f"the mesh settings of the solve (mesh id {solve.mesh_id}: dt_s={solve.dt_s!r} "
                f"s) are not those of the mesh (mesh id {made.mesh_id}: dt_s={made.dt_s!r} s): "
                "the mesh layer of the solve differs; give your solve with the mesh settings "
                "of the mesh and other flow or viscous settings if needed (`solve.with_(...)`), "
                "or make the mesh again with this solve and no store (`hs.mesh(craft, solve)`): "
                "a store gives back the kept mesh of the first solve",
                solve.declared_at,
                field="solve",
                layer="mesh",
                mesh_id=solve.mesh_id,
                mesh=made.mesh_id,
            )
        lay = layout(craft, mesh)
        # The kept drag tables (design 6.5): `tables="kept"` becomes the tuple of the kept
        # tables before the engine is made, or the build is refused with the missing tables and
        # the command that makes them. The simulator keeps the solve with the tables.
        solve = kept_solve(craft, lay, solve, store)
        self._store = store
        self._craft = craft
        self._mesh = mesh
        self._solve = solve
        self._engine_name = engine
        self._layout = lay
        self._elements = part_elements(lay, mesh)
        self._rows = tuple(_read_only_rows(np.flatnonzero(lay.strip_part == index))
                           for index in range(len(lay.part_names)))
        span_m = largest_span_m(lay)
        # The notes of the build: each result, trim, Jacobian and step of `advance` carries them.
        notes: list[HealthLine] = [*junction_without_core(mesh, solve)]
        self._propellers: tuple[PropellerItem, ...] = propeller_items(craft)
        notes += carried_notes(frame_tree_of(craft), self._propellers)
        self._strip_tables: StripTables | None = None
        self._strip_lift: StripLift | None = None
        self._appendages: Appendages | None = None
        self._waterlines: tuple[WaterlineItem, ...] = ()
        self._drag_check: DragCheck | None = None
        self._flap_tables: FlapTables | None = None
        self._hinge_check: HingeCheck | None = None
        self._air = flight_air(craft, mesh, lay, solve)
        if solve.tables is not None:
            self._strip_tables, table_notes = strip_tables(craft, lay, solve)
            notes += (viscous_line(solve), *table_notes)
            self._strip_lift, lift_notes = strip_lift(craft, lay, solve, self._strip_tables)
            notes += lift_notes
            self._appendages = appendages(craft, mesh, lay)
            notes += self._appendages.notes
            if solve.free_surface != "none":  # the strut drag at the waterline (design 5.6)
                self._waterlines = waterline_items(craft, mesh, lay)
            self._drag_check = DragCheck(lay, self._strip_tables, lift=solve.lift,
                                         coupling=self._strip_lift)
            self._flap_tables = flap_tables(craft, lay, solve)
            if self._flap_tables is not None:
                notes += hinge_notes(craft, lay, solve)
                self._hinge_check = HingeCheck(lay)
        self._build_notes: tuple[HealthLine, ...] = build_notes(notes)
        """The build notes of the simulator. The fp32 note of the GPU engine is not one of them:
        it is `self._engine.health_lines`, which a result gets after these notes and which the
        Jacobian of `linearize` does not get."""
        self._chord_check = ChordCheck(lay)
        # The fit points of the plane of a sea, their weights (`sea_step.fit_points`), the fit
        # points that the line of the fit points above the sea counts (those of the parts that
        # are not a strut) and the setting of the plane.
        self._sea_fit = SeaFit(*fit_points(lay), foil_fit_points(lay), solve.sea_surface)
        # The travel of each joint and flap bounds its angle (the command map holds the travel).
        travels = {
            thing.angle: travel
            for entry in command_map_of(craft)
            for thing, travel in zip(entry.things, entry.travels, strict=True)
            if not isinstance(thing, Propeller)
        }
        self._limits: dict[Signal, tuple[float, float]] = {}
        for signal in (*lay.joint_signals, *lay.flap_signals):
            if signal in travels:
                self._limits[signal] = travels[signal]
        wake_length = (
            solve.wake_length_m
            if solve.wake_length_m is not None
            else default_wake_length_m(lay)
        )
        self._wake_length_m = wake_length
        settings = FlowSettings(
            dt_s=solve.dt_s,
            te_fraction=solve.te_fraction,
            wake_length_m=wake_length,
            density_kgm3=solve.density_kgm3,
            wake_core=solve.wake_core,
            free_wake_m=solve.free_wake_m,
            wake_merge=solve.wake_merge,
            tables=self._strip_tables,
            lift=self._strip_lift,
            free_surface=solve.free_surface,
            wave=wave_setup(lay, solve),
            pods=None if self._appendages is None else pod_flow(
                lay, self._appendages.places(), STRAIGHT_WAKE_SPANS * span_m, solve.wake_core),
        )
        # The engine module uses `captive_solve` of this module, so it is imported here.
        from hydrosandbox.sim.engines import ReferenceEngine, WarpEngine

        self._engine: ReferenceEngine | WarpEngine
        if engine == "reference":
            self._engine = ReferenceEngine(lay, solve, settings, span_m)
        else:
            try:
                self._engine = WarpEngine(lay, solve, settings, span_m, device)
            except NoDevice as error:
                raise NoDevice(
                    f"build: {error.message}, declared at {site}", data={**error.data, "site": site}
                ) from None
        # The march note of the build (one note, not one for each step): the stated limit of
        # the steady wave part in a march (free-surface design 12; design 19.46, D10). Only a
        # prescribed march and each step of `advance` get it.
        self._march_notes: tuple[HealthLine, ...] = build_notes(
            (WAVE_PART_UNSTEADY_KIND.line(WAVE_UNSTEADY),) if solve.free_surface == "wave"
            else ())
        # The hulls of a flight, the note when it has none by choice, and the hulls with no
        # tables: only `state`, `rest_state` and `advance` read them.
        found = flight_hulls(craft, solve, store, hulls)
        self._hulls, self._no_hull_tables = found.hulls, found.missing
        self._hull_notes: tuple[HealthLine, ...] = build_notes(
            (HULL_NOT_IN_FLIGHT_KIND.line(
                found.note, subject=tuple(hull.name for hull in craft.hulls)),)
            if found.note else ())
        # The cavitation warning of a flight: only `advance` reads it.
        self._cavitation, self._cavitation_notes = (
            cavitation_check(craft, self._layout, solve, store, site) if cavitation else (None, ()))
        self._loss = loss_of(self._layout, solve, self._cavitation, cavitation_loss, site)
        if self._loss is not None:
            self._cavitation_notes += self._loss.notes
            self._engine.capture_air()
        self._id = _identity(self.document())
        # The ids of a trim and of a state or a command of this simulator (`TRIM_IDS`,
        # `STATE_IDS`): made one time, so that the check of `advance` is one comparison.
        self._trim_ids: dict[str, str] = {
            **_layers(craft, TRIM_LAYERS),
            "mesh": solve.mesh_id,
            "flow": solve.flow_id,
            "viscous": solve.viscous_id,
            "engine": ENGINES[engine],
            "platform": self._engine.platform,
            "code": code_id(),
        }
        assert tuple(self._trim_ids) == TRIM_IDS, "the ids of a trim follow TRIM_IDS"
        self._state_ids: dict[str, str] = {**self._trim_ids, "actuation": craft.ids.actuation}
        if self._hulls is not None:
            self._state_ids["hull"] = craft.ids.hull

    @property
    def id(self) -> str:
        """The identity of `document()`: 16 hex digits."""
        return self._id

    @property
    def sensors(self) -> SensorSuite | None:
        """The sensor suite of `build` (None: no sensor)."""
        return self._sensors

    def with_ventilation(self, setting: str) -> Simulator:
        """This simulator when its `Solve.ventilation` is `setting`, else a new build with that
        setting and with the craft, the mesh, the device, the store, the sensors and the choice of
        the hulls and of the cavitation warning of this one. The `Solve` refuses an unknown setting.
        A state or a trim of this simulator is not one of the new simulator: the flow id has the
        setting."""
        solve = self._solve.with_(ventilation=setting)
        if solve.ventilation == self._solve.ventilation:
            return self
        return Simulator(self._craft, self._mesh, solve, device=self._device, store=self._store,
                         sensors=self._sensors, hulls=self._with_hulls,
                         cavitation=self._with_cavitation, cavitation_loss=self._loss_name)

    @property
    def has_cavitation(self) -> bool:
        """The `cavitation` of the build."""
        return self._with_cavitation

    @property
    def cavitation_loss(self) -> str | None:
        """The `cavitation_loss` of the build."""
        return self._loss_name

    def with_cavitation(self, on: bool, loss: str | None = None) -> Simulator:
        """This simulator when its choice of the cavitation warning is `on` and its
        `cavitation_loss` is `loss`, else a new build with these choices and the same other
        arguments. The ids are the same, so the new simulator can fly
        a trim of this one."""
        if (on, loss) == (self._with_cavitation, self._loss_name):
            return self
        return Simulator(self._craft, self._mesh, self._solve, device=self._device,
                         store=self._store, sensors=self._sensors, hulls=self._with_hulls,
                         cavitation=on, cavitation_loss=loss)

    @property
    def craft(self) -> Craft:
        """The craft."""
        return self._craft

    @property
    def mesh(self) -> Mesh:
        """The mesh."""
        return self._mesh

    @property
    def solve(self) -> Solve:
        """The solve settings. With `tables="kept"` given to the build, the solve with the kept
        tables in place of `"kept"` (`table_jobs.kept_solve`): its viscous id holds their
        digests."""
        return self._solve

    @property
    def layout(self) -> Layout:
        """The flat arrays of the lifting parts (`hydrosandbox.solver.layout`)."""
        return self._layout

    @property
    def air_units(self) -> tuple[str, ...]:
        """The names of the units of the ventilation, each strut and each part of a foil
        (`sim.ventilation`), in the order of `Outputs.ventilation`. Empty with
        `ventilation="off"`."""
        return () if self._air is None else self._air.names

    @property
    def air_sides(self) -> tuple[tuple[str, str], ...]:
        """For each unit of `air_units` the word of its upper side and the word of its lower side:
        `("up", "down")`, `("down", "up")`, `("starboard", "port")` or `("port", "starboard")`, from
        its mean normal at rest in body axes. Empty with `ventilation="off"`."""
        return () if self._air is None else self._air.sides

    @property
    def strip_unit(self) -> NDArray[np.int64]:
        """The place in `air_units` of the unit of each strip of `layout` (S,), read-only. Empty
        with `ventilation="off"`."""
        if self._air is not None:
            return self._air.strip_unit
        return _read_only_rows(np.zeros(0, dtype=np.int64))

    @property
    def engine(self) -> str:
        """The engine of the cases: `"warp"` (the GPU) or `"reference"` (`ENGINES`)."""
        return self._engine_name

    @property
    def platform(self) -> str:
        """The platform of the engine (`engines.platform_of`): the numpy version, or the GPU,
        the driver and the Warp version. Not in `document()` and not in `id` (design 6.6)."""
        return self._engine.platform

    @property
    def fp32_difference(self) -> float | None:
        """The test solve of a GPU build (design 19.27, decision 14): one captive case at the
        reference speed U of the solve with an incidence and a leeway of 2 degrees (surge U,
        sway U tan(2 deg), heave U tan(2 deg); zero joint and flap angles; ruling P22) on the
        two engines; the largest difference of the circulation over its largest value
        (`engines.fp32_test`). None with the engine `"reference"`. Not in `document()`.

        The value is of the circulation only. It does not show a difference of the loads at a
        welded strut foot: on the boat with `wake_core` 0 it is 3.5e-7 while the part loads of
        the two engines differ by 1.7e-3, and with `wake_core` 0.001 (no health line) it is
        3.5e-7 while they differ by 3.1e-4 (module docstring)."""
        return self._engine.fp32_difference

    def document(self) -> dict[str, Any]:
        """`type`, the ids of the layers of the craft that a simulator reads (`craft`: all but
        `sensors`; `Craft.ids`, design 6.6), the document of the solve, and the engine
        (`ENGINES`). `hs.compare` of two documents says what changed between two builds: the
        layer of the craft, or the field of the solve."""
        return {
            "type": "Simulator",
            "craft": _layers(self._craft, SIMULATOR_LAYERS),
            "solve": _document_of(self._solve),
            "engine": ENGINES[self._engine_name],
        }

    def captive(self, case: Captive | Mapping[Quantity, float]) -> Result:
        """The settled loads of `case` (module docstring). A mapping of flight quantities is a
        `Captive` case with no angles. A rotation rate gives the health line
        `"captive: rotation rate with a straight wake"`, and `wake_core` 0 with a junction the line
        of `junction_without_core`. There is no health line from the force check (design 19.21;
        `force_check_differences` is a diagnostic for the record only). A part that moves trailing
        edge first (the flow more than 90 degrees from its chord, with the joint angles
        counted) gives the line `"flow from the trailing edge of <parts>: outside the lattice
        model"` (`sim.validity`, design 19.29; module docstring): the loads have no value
        then (measured on the reference boat with the yaw joint at +0.35 rad, at 95 to 105
        degrees: 16 to 2,200 times those of a normal case on the reference), and the GPU
        result has the line `"solve residual ... above 1e-05"` too.

        With the section tables of the solve (design 19.36) the result has the section drag of
        each strip, the junction drag and the pod drag (`PartLoads.viscous_wrench_body`,
        `PartLoads.strip_drag_n`, `PodLoads`), in its total. The lines of the section tables
        (`DragCheck`: stall, Reynolds number, flap angle) come after those of the case, then the
        build lines (`viscous_line`, the notes of the tables and of the junctions). A captive
        result has no propeller term and no line for it, also for a craft with an open-water
        record (a towed craft has no propeller speed).

        The pose of the case (`Captive.pose`; free-surface design 6, plan rulings P5 and P6;
        `case_pose`): with `Solve.free_surface` not `"none"` the case needs `flight.height`, and
        a vertical velocity in the earth frame is refused (decision D3: give the incidence with
        the pitch), both with `InvalidDefinition` before a solve. With `"none"` a pose has no
        effect and gives the line `POSE_NO_EFFECT` after the lines of the case."""
        if not isinstance(case, Captive):
            case = Captive(case)
        angles = dict(case.angles)
        self._check_angles(
            {signal: np.array([value]) for signal, value in angles.items()}, case.declared_at
        )
        nu = self._nu(dict(case.motion), np.zeros(1))[0]
        pose, pose_lines = case_pose(self._solve, case, nu)
        run = self._engine.captive(nu, angles, pose=pose)
        viscous = self._viscous_loads(run, nu, angles, None if pose is None else (pose,))
        lines = (*self._captive_lines(nu, angles), *pose_lines,
                 *(viscous.health_lines if viscous else ()))
        return self._result(case, run, lines, viscous, angles)

    def trim_problem(
        self, *, motion: Motion, ties: Mapping[Control, Control] | None = None,
        sea: Sea | None = None,
    ) -> TrimProblem:
        """The trim problem of this simulator for `motion` (`hs.STRAIGHT`) with `ties` (a mapping
        `{a: b}` of commands of angles, or of the commands of speeds that drive a propeller with an
        open-water record: `a` takes the value of `b`; None: no tie). Design 19.32 and 19.36;
        `hydrosandbox.sim.trim`. The trim does not clip a command at the travel of its thing, so
        its captive solve has no limit check; it has the health lines of `captive` otherwise.

        With the store of the build (`hs.build(..., store=)`) the problem
        keeps each trim that it makes in the store and reads a kept trim of the same ids and case
        back with no solve (`hydrosandbox.sim.kept`). With no store it keeps nothing."""
        from hydrosandbox.sim.trim import TrimProblem

        if sea is not None:
            raise refused("Simulator", SEA_REFUSAL, caller_site(), field="sea")
        return TrimProblem(self._trim_context(), motion, ties)

    def _trim_context(self) -> TrimContext:
        """What a trim and a state need of this simulator."""
        from hydrosandbox.sim.trim import TrimContext

        return TrimContext(
            craft=self._craft,
            mesh=self._mesh,
            density_kgm3=self._solve.density_kgm3,
            layout=self._layout,
            span_m=largest_span_m(self._layout),
            dt_s=self._solve.dt_s,
            wake_length_m=self._wake_length_m,
            made_by=dict(self._trim_ids),
            engine=self._engine,
            captive=self._trim_captive,
            check_angles=self._trim_check_angles,
            drag_lines=self._trim_drag_lines,
            flap_section=self._trim_flap_section,
            drag_solve=self._solve if self._solve.tables is not None else None,
            appendages=self._appendages,
            waterlines=self._waterlines,
            propellers=self._propellers,
            frames=self._layout.frames,
            free_surface=self._solve.free_surface,
            store=self._store,
            owner=self,
            straight_wake_below_ms=self._solve.straight_wake_below_ms,
            air=self._air,
            cavitation=self._cavitation,
            loss=self._loss,
        )

    def linearize(self, trim: Trim) -> Jacobian:
        """The derivative of the six rows at `trim` over the body velocities, the roll, the
        pitch, the height (`flight.height`; only with `Solve.free_surface` not `"none"`: then the
        roll and the pitch columns also have the flow part, free-surface design 6), each command
        of an angle and each command of a speed that drives a propeller with an
        `OpenWater` record (design 19.36), with the spread of two steps
        (`hydrosandbox.sim.linearize`; design 19.32). A trim whose ids (`TRIM_IDS`) are not
        those of this simulator is refused (`InvalidDefinition`, naming each id that differs).
        A trim of another simulator with the same ids is adopted (`_own_trim`): the marches run
        on this engine. A march that does not settle, or a
        step with a fault, gives `TrimFailed`. `Jacobian.health` gets the build notes
        (`junction_without_core`, the notes of the propellers on a joint frame, `viscous_line`
        and the viscous notes), not the fp32 note of the engine."""
        from hydrosandbox.sim.linearize import linearize

        return linearize(self._own_trim("linearize", trim), self._build_notes)

    def linear_model(self, trim: Trim) -> LinearModel:
        """The `LinearModel` of the small motions about `trim` (design 19.34, "The linear
        model"; `hydrosandbox.sim.linear`): the matrices `a` and `b` over the six body velocities,
        the roll and the pitch (with a free surface also the height, last), with the joint and
        flap angles and the propeller speeds with a column in the Jacobian as inputs, and the
        eigenvalues of `a`. It calls `linearize` one
        time and measures the added mass of the trim. It has no memory of the wake and no
        actuator dynamics. A trim whose ids (`TRIM_IDS`) are not those of this simulator is
        refused (`InvalidDefinition`); a trim of another simulator with the same ids is adopted
        one time (`_own_trim`) for the Jacobian and the added mass; a
        march that does not settle gives `TrimFailed`.

        With the store of the build the model is kept under the key of its trim
        (`kept.LINEAR_KIND`: the model reads no law of an actuator), and a
        model of the same trim key is read back with no march: also for a simulator with
        another time constant of an actuator."""
        from hydrosandbox.sim import kept
        from hydrosandbox.sim.linear import linear_model
        from hydrosandbox.sim.linearize import linearize

        own = self._own_trim("linear_model", trim)
        found = kept.kept_linear(self._store, own)
        if found is not None:
            return found
        model = linear_model(own, linearize(own, self._build_notes))
        kept.keep_linear(self._store, own, model)
        return model

    def command(self, trim: Trim) -> Command:
        """The complete `Command` of `trim` (design 19.34): each command of an angle has the
        value that the trim gives to its things (a tied command has the value of its target),
        and each command of a speed has the propeller speed of the trim (`Trim.speeds`: the
        solved, tied or pinned value, or 0; design 19.36). A trim whose ids are not those of this
        simulator is refused (`InvalidDefinition`, as `linearize`). The command holds the ids of
        this simulator with the actuation id (`STATE_IDS`). The trim reads the travel of each thing,
        not the limit of an actuator (design 7.2): a command that the limit of an actuator clips
        moves the state at the first step of a march (`advance` clips it, with a health line).
        A trim of another simulator with the same ids is taken as it is (no adoption): the
        command reads only the angles and the speeds of the trim, and the command map of this
        simulator."""
        self._check_own("command", "trim", trim.made_by)
        values: dict[Control, float] = {}
        for entry in command_map_of(self._craft):
            first = entry.things[0]  # each thing of a command has its value in the trim
            if isinstance(first, Propeller):
                values[entry.command] = trim.speeds[first.speed]
            else:
                values[entry.command] = trim.angles[first.angle]
        return Command({c: values[c] for c in self._craft.controls()}, self._state_ids)

    def state(self, trim: Trim, *, held: Sequence[Quantity] = ()) -> State:
        """The `State` of a flight that starts at `trim` (design 19.34): the body at the origin of
        NED, roll 0, the pitch of the trim, yaw 0; `nu` and the joint and flap angles of the trim;
        the propeller speeds of the trim (`Trim.speeds`, design 19.36); a copy of the settled flow
        state of the trim; `K` and `Ma` measured (24 flow steps). `held` gives body velocities to
        hold (`flight.surge` ... `flight.yaw_rate`; the order does not matter and a quantity given
        two times is taken one time); any other handle gives `UnknownKeys`. A trim whose ids
        (`TRIM_IDS`) are not those of this simulator is refused (`InvalidDefinition`, naming each
        id that differs). A trim of another simulator with the same ids (for example another time
        constant of an actuator) is adopted (`_own_trim`). The state is a
        state of this simulator: its ids are those of the trim and the actuation id of this
        craft (`STATE_IDS`), its flow state is of this engine, and `advance` uses the actuators
        of this craft. With a sensor suite the state holds the state of each sensor at the start
        of the flight (`SensorSuite.make_state`); `State.copy` copies it. A craft with hulls
        whose tables are not in the store: `MissingHullTables` (`hs.build`, `hulls`)."""
        from hydrosandbox.sim.advance import make_state

        self._check_hulls("state", caller_site())
        sensors = None if self._sensors is None else self._sensors.make_state(self._craft)
        return make_state(self._own_trim("state", trim), held, sensors, self._hulls)

    def rest_state(self, *, height_m: float, pitch_rad: float = 0.0) -> State:
        """The `State` of a craft at rest: the body at the origin of NED with its origin
        `height_m` above calm water (below it: negative) and the pitch `pitch_rad`; roll, yaw,
        each velocity, angle and propeller speed 0. The flight then starts with the straight
        wake (`hydrosandbox.sim.low_speed`), so the solve needs `straight_wake_below_ms`; with
        `free_surface="none"` there is no height. Each of the two is refused
        (`InvalidDefinition`). The hulls (also `MissingHullTables`), the sensors and the ids are as
        for `state`. Give the
        floating position, or let the craft find it: a floating hull has little damping."""
        from hydrosandbox.sim.advance import rest_state

        site = caller_site()
        for name, value in (("height_m", height_m), ("pitch_rad", pitch_rad)):
            if not is_real(value) or not math.isfinite(value):
                raise refused("rest_state", f"{name}={value!r} is not a finite number", site,
                              field=name)
        if self._solve.straight_wake_below_ms is None:
            raise refused("rest_state", "the solve has no straight_wake_below_ms: the wake of a "
                          "march has no reliable load at rest", site,
                          field="straight_wake_below_ms")
        if self._solve.free_surface == "none":
            raise refused("rest_state", 'free_surface="none" has no height', site,
                          field="free_surface")
        self._check_hulls("rest_state", site)
        made_by = dict(self._state_ids)
        sensors = None if self._sensors is None else self._sensors.make_state(self._craft)
        return rest_state(self._trim_context(), made_by, float(height_m), float(pitch_rad),
                          sensors, self._hulls)

    def warm_hulls(self, sea: Sea) -> None:
        """Load the compiled code of the hull load with a throwaway load in `sea`
        (`sim.hulls.FlightHulls.warm`); nothing for a flight with no hull. No state changes."""
        if self._hulls is not None:
            self._hulls.warm(sea)

    def _check_hulls(self, caller: str, site: str) -> None:
        """No flight starts when a hull has no tables in the store (`hs.build`, `hulls`)."""
        if self._no_hull_tables:
            raise MissingHullTables(
                f"{caller}: the store has no tables of the hulls "
                f"{', '.join(self._no_hull_tables)}, declared at {site}; make them with "
                "`hs hull <craft file> --kept <folder of the store>`, or build with hulls=False "
                "for a flight in which the water touches no hull",
                data={"hulls": list(self._no_hull_tables), "site": site})

    def measure_inertia(self, state: State) -> None:
        """`K` and `Ma` again, from the present `nu`, joint and flap angles and flow state of
        `state` (design 19.34, "The inertia of one step"). The state changes only in the two
        matrices. A state whose ids (`STATE_IDS`) are not those of this simulator, or a faulted
        state, is refused (`InvalidDefinition`)."""
        from hydrosandbox.sim.advance import measure_inertia

        self._check_own("measure_inertia", "state", state.made_by)
        measure_inertia(state)

    def air_refusal(self, state: State, start: StartAir) -> str | None:
        """Why `advance(state, ..., start_air=start)` cannot start the air, or None when it can. The
        first of these causes: the ventilation is off; no unit has the name; the state has a fault;
        the last or the next step has the straight wake; the flight has made no step; the unit has
        air. The state does not change. A `state` or a `start` of another type, or a state whose
        ids (`STATE_IDS`) are not those of this simulator, is refused (`InvalidDefinition`)."""
        from hydrosandbox.sim.advance import State, air_refusal

        site = caller_site()
        check_type("air_refusal", "state", state, State, site)
        check_type("air_refusal", "start", start, StartAir, site)
        self._check_own("air_refusal", "state", state.made_by)
        return air_refusal(state, start)

    def advance(
        self, state: State, command: Command, *, outside: Mapping[Quantity, float] | None = None,
        sea: Sea | None = None, start_air: StartAir | None = None,
        slopes: Sequence[Joint | Flap] = (),
    ) -> Outputs:
        """One step of the flight of `state` with `command` held over the step and the wrench
        `outside` (a mapping by the rows of `hs.rows`, N and N m about the body origin in body
        axes; None: no wrench), design 19.34 "One step" (`hydrosandbox.sim.advance`). It writes
        `state` and gives `Outputs`. With the section tables of the solve the wrench of the step
        has the section drag, the junction drag and the pod drag; with an `OpenWater` record it
        has the thrust of the propellers at the propeller speeds of the step (design 19.36, "Where
        the terms enter"); `Outputs.loads` and `Outputs.health` give them.

        Refused before anything is written: a `state` or a `command` of another type, or whose
        ids (`STATE_IDS`: also the actuation id) are not those of this simulator
        (`InvalidDefinition`, naming each id that differs); a command with
        no value for a control (`MissingKeys`) or with a control that is not of the craft, a
        key of `outside` that is not a row (`UnknownKeys`); a value of `outside` that is not a
        real number (`InvalidDefinition`). A command value is never refused for its size: a
        command outside the limit of its actuator, else outside the travel of its thing, is
        limited with a health line. A speed
        outside the speed range of the solve gives a health line and the step is made
        (`advance.speed_line`). A value of the command or of `outside` that is not finite gives
        a health line and no step; the state is not faulted (design 19.34, "A fault"). A fault
        of the flow step, or a body update that is not finite, marks the state as faulted with a
        health line of a fault kind; `advance` on a faulted state gives the same record and makes
        no step. `Outputs.stepped` says whether a step was made; `Outputs.step` is the step of
        the call, from 0 (that of a call that makes no step is the step that it did not make).

        With `sea` (an `hs.Sea`; sea design 6.3, plan C of stage 6) the call makes one sea step
        (`sea_step.sea_steps`): the frame of the body at the start of the step (the position and
        the attitude of the state and its time `n dt`, as `march_frames` gives it for a march)
        and the plane of `Solve.sea_surface` fitted at the fit points of the build. The engine
        adds the water velocity of the sea to the onset. With a free surface the flow step, the
        buoyancy (the loft volume below the plane, along gravity) and the strut drag at the
        waterline use the plane of the sea step (ruling C1); with `"none"` the host loads use no
        plane (the whole loft volume), the decay depth of the sea comes from the plane, and the
        solver only compares the pose with the plane of the sea step: no value of the flow reads
        it. The junction,
        pod, strut and propeller terms add the water velocity of the sea at their points.
        `Outputs.sea` is the record of the step (`SeaStepRecord`: the sea height at the body
        origin and the miss of the plane, ruling C7), at the START of the step (the place before
        the update; the time `out.time_s - dt_s` when `out.stepped`, else `out.time_s`); it is
        None with no sea and for a call
        that makes no sea step (a state with a fault, a value that is not finite). With a free
        surface a step with fit points of a foil above the local sea and below the plane gets
        the line `sea_report.POINT_ABOVE_SEA_STEP` (ruling C6). A step does not get the lines of
        `sea.describe()`: ask the sea for them. The state keeps no memory of a sea: each call
        uses the sea of the call, and a call with no sea is a step in calm water. A flight
        starts at yaw 0 at the place of the state (ruling C5): turn the sea (`from_deg`) to get
        another heading. `K` and `Ma` stay those measured in calm water, and the flow state at
        the start is the settled state of a calm trim (ruling C8): the first steps in a sea
        hold a start transient. A trim takes no sea. Refused before anything is written: a
        `sea` that is not an `hs.Sea`, and a sea with more components than the
        `SEA_ROW_LIMIT` of the engine (as `prescribed`) (`InvalidDefinition`, field `sea`).

        With `start_air` (an `hs.StartAir`) the user starts air on one strut or one part of a foil
        in this step. The air then stays or goes away by the rules of `sim.ventilation`, also in
        this step. The health line says that the user started it, and `UnitAir.by_user` is True
        until the air is 0 or the rule starts the unit again. A start with a cause of `air_refusal`
        is refused with that cause before anything is written (`InvalidDefinition`, field
        `start_air`); a state with a fault gives its record, as with no start. A call that makes
        no step starts no air: after a fault of the flow step the record can have the line of the
        start, although the state has no air.

        With `slopes` (joints and flaps of the craft) `Outputs.load_slopes` gives the slopes of
        the load of each of them against its angle, its rate and its acceleration. A thing that is
        not a joint or a flap of the craft: `UnknownKeys`.

        Sensors (sensors design 6.8): when `state` holds a sensor state (a state of a simulator
        with a sensor suite), each step runs its sensors on the trajectory of the step (the
        state before and after it) and the sea of the call, and `Outputs.samples` holds the
        samples that became available in the step, with their health lines after the lines of
        the step. The sensors of the state run, not those of this simulator: a state of a
        simulator with no suite gives no sample. A call that makes no step runs no sensor. An
        error of a sensor comes after the step is made: the samples of that step are lost, the
        state is marked as faulted with a line (`advance.SENSOR_STEP_ERROR_KIND`, at the step of
        the error), and the error is raised again; make a new state."""
        from hydrosandbox.sim.advance import (
            State,
            advance,
            air_refusal,
            sensor_start,
            with_samples,
        )

        site = caller_site()
        check_type("advance", "state", state, State, site)
        check_type("advance", "command", command, Command, site)
        self._check_own("advance", "state", state.made_by)
        self._check_own("advance", "command", command.made_by)
        if sea is not None:
            check_type("advance", "sea", sea, Sea, site)
            self._check_sea_rows("advance", sea, site)
        if start_air is not None:
            check_type("advance", "start_air", start_air, StartAir, site)
            reason = None if state.faulted else air_refusal(state, start_air)
            if reason is not None:
                raise refused("advance", reason, site, field="start_air", unit=start_air.unit)
        wrong = [str(getattr(thing, "name", thing)) for thing in slopes
                 if not isinstance(thing, Joint | Flap) or thing not in self.craft.things()]
        if wrong:
            raise UnknownKeys(f"advance: slopes takes joints and flaps of the craft; not "
                              f"{', '.join(wrong)}", data={"keys": wrong})
        # The build notes that each `Outputs` gets: those of the build, the march note and the
        # fp32 note of the engine (ruling H13), as they are (records, no text).
        notes = (*self._build_notes, *self._march_notes, *self._hull_notes,
                 *self._cavitation_notes, *self._engine.health_lines)
        before = sensor_start(state)
        out = advance(state, command, outside, notes, sea, self._sea_fit, start_air, slopes)
        return out if before is None else with_samples(state, before, out, sea)

    def thrust_of(self, trim: Trim) -> dict[Quantity, float]:
        """The stand-in thrust of `trim` as the wrench from outside: a new `dict`
        `{hs.rows.force_x: trim.thrust_needed_n}` (design 19.34, "The force from outside"). For
        a trim that solves the row `force_x` (a craft with an open-water record) an empty
        `dict`: the propellers give the thrust (design 19.36). A trim whose ids are not those of
        this simulator is refused (`InvalidDefinition`). A trim of another simulator with the
        same ids is taken as it is (no adoption): the solved rows of its problem are those of
        this simulator (the same mechanism and propulsion ids)."""
        from hydrosandbox.sim.trim import problem_of, rows

        self._check_own("thrust_of", "trim", trim.made_by)
        if rows.force_x in problem_of(trim).solved_rows:
            return {}
        return {rows.force_x: trim.thrust_needed_n}

    def _own_trim(self, caller: str, trim: Trim) -> Trim:
        """`trim` when its ids (`TRIM_IDS`) are those of this simulator (else `InvalidDefinition`,
        `_check_own`), as a trim of this simulator: a trim of a problem of another simulator
        with the same ids is adopted (`kept.adopted`): it is made again
        on a trim problem of this simulator, with a new flow state of this engine with the same
        bits. So its state, its Jacobian and its linear model are of this simulator (its engine,
        its device, its craft and its actuators)."""
        from hydrosandbox.sim.kept import adopted
        from hydrosandbox.sim.trim import context_of, problem_of

        self._check_own(caller, "trim", trim.made_by)
        problem = problem_of(trim)
        if context_of(problem).owner is self:
            return trim
        return adopted(trim, self.trim_problem(motion=problem.motion, ties=problem.ties))

    def _check_sea_rows(self, owner: str, sea: Sea, site: str) -> None:
        """Refuse `sea` when the engine has a `SEA_ROW_LIMIT` (the Warp engine,
        `engines.WarpEngine`) and the sea has more components (`InvalidDefinition` of `owner`,
        field `sea`; the text names `Solve.engine`)."""
        limit = self._engine.SEA_ROW_LIMIT
        if limit is not None and len(sea) > limit:
            raise refused(
                owner,
                f"the sea has {len(sea)} components; the engine {self._solve.engine!r} "
                f"takes {limit}",
                site,
                field="sea",
                components=len(sea),
                limit=limit,
                engine=self._solve.engine,
            )

    def _check_own(self, caller: str, what: str, made_by: Mapping[str, str]) -> None:
        """Refuse a `what` ("trim", "state" or "command") whose `made_by` is not the ids of this
        simulator: `TRIM_IDS` for a trim, `STATE_IDS` (also the actuation id) for a state and a
        command. `advance` calls it two times at each step: one
        comparison of two maps; the text of the error is made only when they differ."""
        own = self._trim_ids if what == "trim" else self._state_ids
        if made_by == own:
            return
        raise _not_own(caller, what, made_by, own)

    def _captive_lines(
        self, nu: NDArray[np.float64], angles: Mapping[Signal, float]
    ) -> tuple[HealthLine, ...]:
        """The health lines of a captive case: the rotation rate and the chord check."""
        lines = ((ROTATION_WITH_STRAIGHT_WAKE_KIND.line(ROTATION_WITH_STRAIGHT_WAKE),)
                 if np.any(nu[3:] != 0.0) else ())
        return (*lines, *captive_line(self._chord_check.parts(nu, angles)))

    def _trim_captive(
        self, nu: NDArray[np.float64], angles: Mapping[Signal, float], pose: Pose | None = None
    ) -> tuple[NDArray[np.float64], StripDrag | None, tuple[HealthLine, ...]]:
        """One captive solve for the trim at the pose `pose` against calm water (None with
        `free_surface="none"`): the lattice part wrench (parts, 6), the section drag
        (None with no section tables) and the health lines of `captive` with no line of the
        section tables (the trim takes those of its settled march: `_trim_drag_lines`), with no
        check of the angles (no travel check: design 19.32), and the build notes with the fp32
        note of the engine. It is an internal solve: no D3 refusal (plan ruling P6)."""
        run = self._engine.captive(nu, angles, pose=pose)
        health = (*run.health_lines, *self._captive_lines(nu, angles), *self._build_notes,
                  *self._engine.health_lines)
        return run.part_wrench, run.drag, health

    def _trim_drag_lines(
        self, drag: StripDrag, angles: Mapping[Signal, float],
        incidence: NDArray[np.float64] | None, stall: StripStall | None,
    ) -> tuple[HealthLine, ...]:
        """The lines of the section tables (`DragCheck.captive_lines`) of the section drag of one
        step of a trim march at the joint and flap `angles`, with the summed corrections of part
        B `incidence` of the step (`EngineStep.lift_incidence`) and the stall test of the Warp
        graph `stall` (`EngineStep.lift_stall`); none with no section tables."""
        if self._drag_check is None:
            return ()
        flap = np.array([float(angles.get(signal, 0.0)) for signal in self._layout.flap_signals])
        return self._drag_check.captive_lines(drag, flap, incidence, stall)

    def _trim_flap_section(
        self, drag: StripDrag, angles: Mapping[Signal, float],
        wet: NDArray[np.float64] | None = None,
    ) -> tuple[NDArray[np.float64] | None, tuple[HealthLine, ...]]:
        """The moment of each flap from the section tables (`flap_section_moments`) for the section
        drag of one step at the flap `angles` and the area fraction `wet` of each strip of the cut
        at the plane (None: no cut), with the health lines of the hinge value
        (`HingeCheck.captive_lines`, run lines); `(None, ())` with no section tables or no
        flap."""
        if self._flap_tables is None or self._hinge_check is None:
            return None, ()
        flap = np.array([float(angles.get(signal, 0.0)) for signal in self._layout.flap_signals])
        moments = flap_section_moments(
            self._layout, self._flap_tables, drag, flap, self._solve.density_kgm3, wet=wet
        )
        return np.asarray(moments.flap_nm, dtype=np.float64), self._hinge_check.captive_lines(
            moments
        )

    def prescribed(self, case: Prescribed) -> Result:
        """The loads of `case` in time (module docstring). `health_lines` are the health lines of
        the march: the lines of each step have the step (from 0, the row of `time_s`), and
        `health` gives one text for each condition with its steps (`health.texts`, design 19.46,
        D3). A march that stops on a fault gives the steps before it (`time_s` is then shorter
        than the case) and the fault line. With `wake_core` 0 and a junction the result has the
        build note of `junction_without_core`. Each step in which a part moves trailing edge
        first (the flow more than 90 degrees from its chord, with the joint angles counted)
        gives the step line `"flow from the trailing edge of <parts>: outside the lattice
        model"` (`sim.validity`, design 19.29; module docstring). The march goes on; its loads
        have no value in those steps and can grow step by step (measured on the reference boat:
        a GPU march stops with a fault at steps 33 and 38 at 100.1 and 105.1 degrees, when the
        fp32 values overflow).

        With the section tables of the solve each step has the section drag of each strip, the
        junction drag and the pod drag (as `captive`), and each step with a strip outside its
        table gives the step lines of `DragCheck.captive_lines`. There is no propeller term,
        also for a craft with an open-water record. The result has the build notes (as
        `captive`).

        With the store of the build the result is kept (`kept.CASE_KIND`) under the ids of the
        result and the document of the case at full precision (`kept.case_key`), and a result of
        the same key is read back with no march: the parts of its loads are the parts of this
        craft, and its `step_time_s` is the wall time of the run that made it.

        The pose of the case (`Prescribed.pose`; free-surface design 6, plan ruling P5;
        `start_pose`): with `Solve.free_surface` not `"none"` the case needs `flight.height`
        (else `InvalidDefinition` before a march). The pose of the first step is the start pose
        (the quaternion of its roll and pitch, no yaw, and the body origin at NED z = -height);
        the pose of each next step is the pose before it moved by `body.pose_step` at the body
        velocities of that step, the update of the free flight (`advance`). So the flow step of
        each step runs at the pose at its start (design 5.1). No D3 refusal: a march may move
        up and down. A gust keeps the rule of no rotation, and its water axes stay the body
        axes at t = 0 (the shift is a trapezoid sum of the body velocity, the pose does not
        enter it). With `"none"` a pose has no effect and gives the run line `POSE_NO_EFFECT`.
        The march starts from rest with `"image"`; with `"wave"` it
        starts from the circulation of the steady solve at the first step (plan ruling P7,
        `engines.ReferenceEngine.prescribed`), and the result gets the march note
        `waves.WAVE_UNSTEADY` (the steady wave part in a march is a stated limit).

        A case with a sea (`Prescribed.sea`, plan B of stage 6) needs `flight.height` for each
        `free_surface` value (`start_pose`). The frame of the body at each step
        (`march_frames`: the start pose with the heading `Prescribed.heading_deg`) and the
        plane of `Solve.sea_surface` at the fit points of the build give the sea of each step
        (`sea_step.sea_steps`), which the engine adds to the onset. With a free surface the
        engine poses are the planes of the sea steps; with `"none"` the engine gets no pose and
        the case gets no `POSE_NO_EFFECT`. The viscous loads of the host read the sea of each
        step as in a free flight (plan C of stage 6, ruling C2: one pose and one sea give one
        load; `_viscous_loads`). The result has the record of the sea (`Result.sea`:
        `sea_record` of the steps that the march made), each line of
        `case.sea.describe().health_lines` one time as a run line with the prefix `"sea: "` and,
        with a free surface only, the step line `POINT_ABOVE_SEA_STEP` of each step with fit
        points above the sea (`points_above_sea`; with `"none"` no such line, sea design 6.3).
        An engine with a
        `SEA_ROW_LIMIT` (the Warp engine, `engines.WarpEngine`) takes at most that count of
        components of a sea: a sea with more is refused (`InvalidDefinition`, field `sea`; the
        text names `Solve.engine`) before a step."""
        check_type("prescribed", "case", case, Prescribed, caller_site())
        start, pose_lines = start_pose(self._solve, case, "prescribed")
        if case.sea is not None:
            self._check_sea_rows("prescribed", case.sea, case.declared_at)
        if self._store is not None:
            from hydrosandbox.sim import kept

            found = kept.kept_case(self._store, self._made_by(case), _document_of(case),
                                   self._craft)
            if found is not None:
                return found
        dt_s = self._solve.dt_s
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
        shift = None
        if case.gust is not None:
            # The body origin in the water axes: the trapezoid sum of the body velocity (no
            # rotation, so the body axes stay the water axes).
            shift = np.concatenate(
                (np.zeros((1, 3)), np.cumsum(0.5 * dt_s * (nu[1:, :3] + nu[:-1, :3]), axis=0))
            )
        seas: tuple[SeaStep, ...] = ()
        if case.sea is not None:
            # A sea is refused with a gust (`Prescribed`): no gust and no shift here. Ruling
            # C2: the planes of the sea steps are the poses of the engine and of the host loads.
            fit = self._sea_fit
            seas = sea_steps(case.sea, march_frames(case, nu, dt_s), fit.points, fit.weights,
                             fit.surface)
            poses = None if start is None else tuple(step.plane for step in seas)
            run = self._engine.prescribed(nu, angles, None, None, poses=poses, seas=seas)
        else:
            poses = None if start is None else march_poses(case, nu, dt_s)
            run = self._engine.prescribed(nu, angles, case.gust, shift, poses=poses,
                                          seas=None)
        # The steps that the march made: a march that stops on a fault has fewer.
        done = len(run.time_s) if run.time_s is not None else steps
        sea_lines: tuple[HealthLine, ...] = ()
        record = None
        if case.sea is not None:
            # The limit lines of the sea one time, not at each step (sea design 5.5).
            # The fit points above the sea only with a free surface (sea design 6.3: with
            # "none" no health line of the surface; no plane keeps a point in the water).
            above = (() if self._solve.free_surface == "none"
                     else points_above_sea(seas[:done], self._sea_fit.points,
                                           self._sea_fit.foil))
            sea_lines = (*(replace(line, text="sea: " + line.text)
                           for line in case.sea.describe().health_lines), *above)
            record = sea_record(seas[:done])
        # The chord check of each step, with the step (the row of the result, ruling H3).
        chord = tuple(
            line
            for row, parts in enumerate(self._chord_check.steps(nu[:done], angles[:done]))
            for line in at_step(captive_line(parts), row)
        )
        viscous = self._viscous_loads(run, nu[:done], angles[:done],
                                      None if poses is None else poses[:done],
                                      seas[:done] if case.sea is not None else None)
        lines = (*chord, *pose_lines, *self._march_notes, *sea_lines,
                 *(viscous.health_lines if viscous else ()))
        result = self._result(case, run, lines, viscous, angles[:done], sea=record)
        if self._store is not None:
            from hydrosandbox.sim import kept

            kept.keep_case(self._store, result, _document_of(case), self._craft)
        return result

    def _viscous_loads(
        self, run: EngineRun, nu: NDArray[np.float64],
        angles: Mapping[Signal, float] | Sequence[Mapping[Signal, float]],
        poses: Sequence[Pose] | None = None,
        seas: Sequence[SeaStep] | None = None,
    ) -> _ViscousLoads | None:
        """The viscous loads of a run (design 19.36), None with no section tables: the section
        drag of each part with the junction drag of the part, the section drag of each strip,
        the pod drag, and the health lines of the section tables (`DragCheck.captive_lines`).
        `nu` (6,) and `angles` for a settled run; `nu` (K, 6) and K mappings for a run in time
        (the steps that were done). `poses`: the pose against calm water of each step (one for a
        settled run), or None with `free_surface` `"none"`. With poses the section drag of each
        strut gets its drag at the waterline (`strut_loads`, free-surface design 5.6), with its
        health lines. A run in time gives the lines of each step their step (the row, ruling
        H3). `seas`: the sea step of each step of a march in a sea, or None. With seas the
        junction, pod and strut loads of step k get `sea=seas[k]` (plan C of stage 6, ruling
        C2: the loads of a free flight in the same sea),
        and `poses` are then the planes of the sea steps (ruling C1)."""
        viscous = self._solve
        items, check = self._appendages, self._drag_check
        if viscous.tables is None or items is None or check is None:
            return None
        lay = self._layout
        settled = run.time_s is None
        steps = [angles] if isinstance(angles, Mapping) else list(angles)
        velocity = nu[None] if settled else nu
        count = len(steps)
        drag = run.drag
        lines: list[HealthLine] = []
        if drag is None:  # a march that stopped before its first step
            wrench = np.zeros((count, len(lay.part_names), 6))
            strip = np.zeros((count, len(lay.strip_part), 3))
        else:
            wrench = np.array(drag.part_wrench, dtype=np.float64).reshape(
                count, len(lay.part_names), 6
            )
            strip = np.array(drag.strip_drag_n, dtype=np.float64).reshape(
                count, len(lay.strip_part), 3
            )
            flap = np.array(
                [[float(step.get(signal, 0.0)) for signal in lay.flap_signals] for step in steps]
            ).reshape(count, len(lay.flap_signals))
            if settled:
                lines.extend(check.captive_lines(drag, flap[0], run.lift_incidence,
                                                 run.lift_stall))
            else:
                lines.extend(check.step_lines(drag, flap, run.lift_incidence, run.lift_stall))
        pods = np.zeros((count, len(items.pods), 6))
        water = np.zeros((count, len(items.pods), 3))  # the water at each pod
        for k in range(count):
            joints = {signal: float(steps[k].get(signal, 0.0)) for signal in lay.joint_signals}
            sea = None if seas is None else seas[k]
            loads = appendage_loads(
                items, lay.frames, velocity[k], joints, viscous, self._solve.density_kgm3,
                pose=None if poses is None else poses[k], sea=sea,
            )
            for row, junction in enumerate(items.junctions):
                wrench[k, junction.part_index] += loads.junction_wrench[row]
            if poses is not None:
                struts = strut_loads(self._waterlines, lay.frames, velocity[k], joints,
                                     self._solve.density_kgm3, poses[k], sea=sea)
                for row, waterline in enumerate(self._waterlines):
                    wrench[k, waterline.part_index] += struts.wrench[row]
                lines.extend(struts.health_lines if settled else at_step(struts.health_lines, k))
            pods[k], water[k] = loads.pod_wrench, loads.pod_water
            if k > 0:
                # The force of the acceleration of the body and of the water over the last step.
                change = np.tile(velocity[k] - velocity[k - 1], (len(items.pods), 1))
                change[:, :3] -= water[k] - water[k - 1]
                pods[k] -= np.einsum("pij,pj->pi", loads.pod_added, change) / self._solve.dt_s
        if settled:
            return _ViscousLoads(wrench[0], strip[0], pods[0], tuple(lines))
        return _ViscousLoads(wrench, strip, pods, tuple(lines))

    def _result(self, case: Captive | Prescribed, run: EngineRun,
                lines: tuple[HealthLine, ...], viscous: _ViscousLoads | None,
                angles: Mapping[Signal, float] | Sequence[Mapping[Signal, float]],
                sea: SeaRecord | None = None) -> Result:
        """The `Result` of `case` from the values `run` of the engine and its viscous loads
        (None with no section tables), at `angles` (one mapping for a settled run, one for
        each step that was done for a run in time), with the record of the sea `sea` (None
        with no sea). The health lines: the lines of the engine, `lines` of the case, the build
        notes (`junction_without_core`, the notes of the propellers on a joint frame,
        `viscous_line`, the viscous notes) and the fp32 note of the engine (`FP32_LINE`)."""
        total = run.part_wrench.sum(axis=-2)
        pods = [self._craft.part(name) for name in self._craft.part_names()]
        pods = [part for part in pods if isinstance(part, Pod)]
        wrench = np.zeros(run.part_wrench.shape[:-2] + (len(pods), 6))
        parts = self._part_loads(run, viscous)
        if viscous is not None:
            wrench = viscous.pod_wrench
            total = total + viscous.part_wrench.sum(axis=-2) + wrench.sum(axis=-2)
        return Result(
            time_s=run.time_s,
            total_wrench_body=total,
            _part_loads=parts,
            health_lines=(*run.health_lines, *lines, *self._build_notes,
                          *self._engine.health_lines),
            step_time_s=run.step_time_s,
            made_by=self._made_by(case),
            fields=self._fields(run),
            sea=sea,
            _pod_loads={pod.name: PodLoads(pod, wrench[..., row, :])
                        for row, pod in enumerate(pods)},
            _viscous=viscous is not None,
            _cg_resolve=partial(_cg_of, self._craft, self._layout.joint_signals, angles),
            _craft=self._craft,
        )

    def _nu(self, motion: Mapping[Any, Any], time_s: NDArray[np.float64]) -> NDArray[np.float64]:
        """The body velocities (N, 6) of `motion` at `time_s`; a quantity not given is 0."""
        nu = np.zeros((len(time_s), 6))
        for column, quantity in enumerate(BODY_VELOCITIES):
            if quantity in motion:
                nu[:, column] = law_values(motion[quantity], time_s)
        return nu

    @staticmethod
    def _looks_like_degrees(
        values: Mapping[Signal, NDArray[np.float64]],
    ) -> tuple[list[str], list[str]]:
        """The angle keys whose peak looks like degrees (above 1.6 rad), and the reason of each.
        The check of `captive`, `prescribed` and the trim."""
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
        return looks, reasons

    def _trim_check_angles(self, angles: Mapping[Signal, float]) -> None:
        """Refuse an angle of a trim point that looks like degrees (`LooksLikeDegrees`, naming
        the keys, with their values in the data). No travel check: the trim does not clip a
        command (design 19.32)."""
        looks, reasons = self._looks_like_degrees(
            {signal: np.array([value]) for signal, value in angles.items()}
        )
        if looks:
            by_name = {str(signal): float(value) for signal, value in angles.items()}
            raise LooksLikeDegrees(f"trim: {'; '.join(reasons)}",
                                   data={"keys": looks, "values": [by_name[k] for k in looks]})

    def _check_angles(self, values: Mapping[Signal, NDArray[np.float64]], site: str) -> None:
        """Refuse the angle keys that are not joint or flap angle signals of the craft
        (`UnknownKeys`), then the angles outside the travel (`limits_rad`) of their joint or
        flap (`InvalidDefinition`). Before the limits, each angle is checked as radians: a value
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
                f"case: unknown angle signal(s) {shown} (give a joint, a flap or a moving panel "
                f"angle signal of the craft {self._craft.name!r}), declared at {site}",
                data={"keys": unknown, "nearest": near, "known": known, "site": site},
            )
        looks, reasons = self._looks_like_degrees(values)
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
                    f"{limits[1]:g}) of {signal.part!r}"
                )
        if outside:
            raise refused(
                "case",
                f"angle(s) outside the limits_rad of their joint or flap: {'; '.join(texts)}",
                site,
                keys=outside,
            )

    def _part_loads(self, run: EngineRun, viscous: _ViscousLoads | None) -> dict[str, PartLoads]:
        """`PartLoads` by part name from the part wrenches (..., parts, 6), the strip forces
        (..., S, 3) and the strip moments of the lattice of `run`, and the viscous loads (None:
        zeros). Each record also gets the moments of the section drag of its strips and the
        strips of its elements (`LoadsView.element`)."""
        lay = self._layout
        wrench, strip_force = run.part_wrench, run.strip_force_n
        moment, drag_moment = run.strip_moment_nm, run.strip_drag_moment_nm
        parts = {part.name: part for part in self._craft.lifting_parts()}
        if viscous is None:
            viscous = _ViscousLoads(np.zeros_like(wrench), np.zeros_like(strip_force),
                                    np.zeros(wrench.shape[:-2] + (0, 6)), ())
        found: dict[str, PartLoads] = {}
        for index, name in enumerate(lay.part_names):
            strips = self._rows[index]  # the strips of the part, in the order of the lattice
            found[name] = PartLoads(
                parts[name],
                wrench[..., index, :],
                strip_force[..., strips, :],
                viscous.part_wrench[..., index, :],
                viscous.strip_drag[..., strips, :],
                _strips=PartStrips(moment, drag_moment, self._rows[index], self._elements[index]),
            )
        return found

    def _made_by(self, case: Captive | Prescribed) -> dict[str, str]:
        """The identities of the result of `case` (`RESULT_IDS`): the layers of the craft that it
        reads (`RESULT_LAYERS`), the three ids of the solve, the case, the engine, the platform
        and the code."""
        made_by = {
            **_layers(self._craft, RESULT_LAYERS),
            "mesh": self._solve.mesh_id,
            "flow": self._solve.flow_id,
            "viscous": self._solve.viscous_id,
            "case": _identity(_document_of(case)),
            "engine": ENGINES[self._engine_name],
            "platform": self._engine.platform,
            "code": code_id(),
        }
        assert tuple(made_by) == RESULT_IDS, "the ids of a result follow RESULT_IDS"
        return made_by

    def _fields(self, run: EngineRun) -> Fields:
        """The fields of a result: the rings, then the wake rings and the patch triangles of the
        junctions after them (`patch_corners` (P, 4, 3), `patch_gamma` (P,); design 19.23, rule
        E; P may be 0). The same form on the two engines (design 19.27, decision 15)."""
        lay = self._layout
        return Fields(
            corners=run.corners,
            gamma=run.gamma,
            ring_part=lay.ring_part,
            part_names=lay.part_names,
            wake_corners=np.concatenate((run.wake_corners, run.patch_corners)),
            wake_gamma=np.concatenate((run.wake_gamma, run.patch_gamma)),
        )
