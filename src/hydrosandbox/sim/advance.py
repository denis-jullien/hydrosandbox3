"""The state of a flight, the inertia of one step and one step of the flight (design 19.34).

- `State`: the body, the joints, the flaps, the propellers and the flow of a craft in flight, made
  from a trim (`Simulator.state`). A user reads it by handle and sets one of the six body velocities
  by handle (a kick). `advance` writes it.
- `WrenchMatrix`: a 6 x 6 matrix of wrench rows over body velocities, by handle.
- `Outputs`, `JointLoad`: what one step gives (`Simulator.advance`).
- `make_state`, `measure_inertia`, `advance`: what `Simulator` calls.

The inertia of one step ("The inertia of one step", design 19.34): for each of the six body
velocities, two copies of the flow state; two flow steps at `nu + d e_j` on one copy and two at
`nu - d e_j` on the other; the wrench of a step is the sum of the part wrenches. With `W1` the
first step and `W2` the second:

- `K[:, j] = -(W1_plus - W1_minus) dt / (2 d)`: the whole inertia of one step.
- `Ma[:, j] = -((W1_plus - W1_minus) - (W2_plus - W2_minus)) dt / (2 d)`: the part that needs
  an acceleration.

`d` is the step of `linearize` (`velocity_steps`). That choice has no source: it is measured. It
is 24 flow steps. The flow state of the `State` is not stepped; only copies are.

One step (design 19.34, "One step", scheme C; the plan of the flight, "Global Constraints"):

1. The checks of the command and of `outside`. Nothing is written before they pass. A value of
   the command or of `outside` that is not finite gives a health line and no step (design
   19.34, "A fault").
2. `actuator_step`: the joint and flap angles, the joint and flap rates and the propeller speeds of
   the step.
3. `M` and `b` at the angles of the step (`fossen2011` Eq. 3.44; `uicker2017` section 12.14);
   the weight and the buoyancy at these angles and at the attitude of the state, before the
   update (design 19.32, `sim.statics`). With a free surface the buoyancy is that of the lofts
   below the calm plane at the pose of the state before the update (`StepTable.wet_lofts`,
   free-surface design 5.4): host work in the time of the graph (lever H1).
4. The first half (design 19.34, addition 4): the loads of the flow at `nu_n` and the angles of
   the step (one step of the engine seam). The step is in two halves (lever H1 of design
   2026-12-07-step-time): `start` of the engine comes after item 2, the host work of item 3 and
   the terms of `terms_of` come next (they do not use the flow output; the GPU engine runs its
   graph in this time), then `finish` gives the loads. The order of the floating-point
   operations of each value is that of one step. With `Solve.free_surface` not `"none"` the
   flow step runs at the pose of the state at the start of the step (`pose_from` of the position
   and the attitude before the update; free-surface design 5.1), as the weight and the buoyancy
   do: the water of the step is `Calm(pose)` (`sim.water`, design 19.45; `Calm(None)` with
   `"none"`). The terms of design 19.36 ("Where the
   terms enter"): the section drag of the engine step (with the section tables), and the
   junction, pod and propeller terms of `trim.terms_of` at `nu_n`, the joint and flap angles and the
   propeller speeds of the step (the one path of the trim and `linearize`; with a free surface
   also the strut drag at the waterline at the pose of the state, free-surface design 5.6). The
   terms are explicit: they use `nu_n`, the velocities at the start of the step. The propeller
   speeds and the joint angles are those after the actuator step of item 2 (`act.speeds`,
   `act.angles`), as for the lattice.
   Design 19.36 says that the terms use the state at the start of the step; the propeller speed
   after the actuator step is a call of the writer (written in "Results of 19.36", "What
   differs from the design"). With no record there is no term and the step is that of design
   19.34.
5. The second half (additions 3 and 4): `body_step`, the body update (`body.body_update`) of the
   held wrench (the lattice, the terms of item 4, the weight, the buoyancy and `outside`) with
   `M`, `K` and the step length. `K` and `Ma` are of the lattice only (`measure_inertia`).
   With a free surface, `K` and `Ma` stay those measured at the pose of the state when they
   were measured (at the start of the flight, or at the last call of `measure_inertia`); they do
   not follow the height and the attitude (a stated limit, stage 5 plan task 6; cost if wrong:
   a wrong inertia of the step near the plane, where the image changes the added mass).
6. `nu_{n+1} = nu_n + dt a_n`; then `body.pose_step` (the one update of the pose, also that of
   a prescribed march): the attitude turns by `dt` times the new rotation rate
   (`body.attitude_step`); the position moves by `dt R(q_{n+1}) v_{n+1}` in NED (the NEW
   attitude turns the new velocity, as in the test of the moving mass of `tests/sim/test_body.py`;
   the prototypes have no position). The source of the order "the new velocity moves the pose":
   `fossen2011` Eq. B.38, B.39. In a step with a wet hull the mean of the two velocities moves the
   pose, and item 5 is `body.middle_update` (mid-step body design, 2026-12-31).
7. The state is written; the momentum for the next step is `p_{n+1} = M nu_{n+1} + b` with `M`
   and `b` of THIS step.

The health lines of a step (design 19.46): each line of the step is a record
(`hydrosandbox.health`) at the step `Outputs.step`, the count of steps that the state had made
before the step (from 0; `health.at_step`). The texts of the lines hold no step number. The build
notes of the simulator come as they are. `Outputs.health` makes the texts when it is read
(`health.texts` with no step words); a step makes no text that the layers below did not make. A
fault (`Kind.fault`) is one record of its own; the engine lines of that step are records beside
it, not words in its text. A state with a fault keeps that record (`State._faulted`).

The GPU engine gives the loads of a step before its free wake has moved (`WarpEngine.finish`), and
the host updates the body in that time. So two lines come with the step after theirs: the count of
the wake nodes put on the plane (`WAKE_ON_PLANE_KIND`) and the fault of a wake that is not finite.
Those of the last step of a flight do not come. The body then made one more step, with finite loads.

A step in a sea (sea design 5.3, 5.6 and 6.3; plan C of stage 6, rulings C1, C6, C7): a call
with a sea makes one sea step after the checks of item 1 (a call that makes no step makes no
sea step) and before the `start` of item 4; nothing is written to the state before it.

- The frame of the body is that at the START of the step: the position and the attitude of the
  state before the update and the time `n dt` of the state, as `march_frames` gives it for each
  step of a march. `sea_step.sea_steps` fits the plane of `Solve.sea_surface` at the fit points
  of the build (`Simulator._sea_fit`). This host work is before `start` and is not in
  `flow_step_s`.
- The engine gets the sea step as the water of the step (the water velocity of the sea in the
  onset). Its wrapper gives the plane of the sea step as the pose of the flow step, for each
  `free_surface` value (design 19.45, change 7). With a free surface the host loads of items 3
  and 4 use the same plane object (ruling C1): the buoyancy is the loft volume below the plane,
  along gravity (sea design 5.6), and the strut drag at the waterline is at that plane. With
  `"none"` the solver only compares the pose with the plane of the sea step: no value of the
  flow reads it; the decay depth of the water velocity comes from the plane of the sea step. The
  buoyancy is then that of the whole loft volume. The terms of item 4 get the sea step: the
  junction, pod, strut and propeller terms add the water velocity of the sea at their points.
- In the host work between `start` and `finish`: the record `Outputs.sea` of the step
  (`SeaStepRecord` from `sea_report.sea_record`, the function of `Result.sea` of a march), and
  with a free surface the count of the fit points of a foil above the local sea and below the
  plane (`sea_report.above_counts`). A count above 0 gives the line
  `sea_report.POINT_ABOVE_SEA_STEP` (`POINTS_ABOVE_SEA_KIND`, the count as its number), after
  the lines of the section tables, the struts and the propellers of the step. An error in this
  work ends the pending step as in item 4.
- A state keeps no memory of a sea: each call uses the sea of the call. `K` and `Ma` stay those
  measured in calm water (ruling C8).

The low-speed steps (`sim.low_speed`): with `Solve.straight_wake_below_ms`, a step below that
speed takes its load from a captive solve in the place of the march step of item 4, and `Ma` is
in the place of `K` in item 5. `Simulator.rest_state` makes a state that starts so.

The hulls (hull contact design, 2026-12-23): when the flight has hulls (`sim.hulls`), their load
is made in the host work between `start` and `finish`, at the pose and `nu` of the start of the
step. A step with a hull in the water adds the load to the body update (item 5) and its health
lines to those of the step. A step with dry hulls changes nothing.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from types import MappingProxyType
from typing import Any, NamedTuple, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import is_real
from hydrosandbox._cross import cross
from hydrosandbox.case.result import (
    LoadsView,
    PartLoads,
    PartStrips,
    PodLoads,
    PropellerLoad,
    SeaStepRecord,
)
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import (
    BODY_NAME,
    Flap,
    Foil,
    Joint,
    LiftingPart,
    MovingPanel,
    Pod,
    Propeller,
    flap_hinge,
    frame_of,
)
from hydrosandbox.errors import InvalidDefinition, MissingKeys, TrimFailed, UnknownKeys
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control, Frame, Handle, Quantity, Signal
from hydrosandbox.health import HealthLine, Kind, at_step, health_records, texts, worst_lines
from hydrosandbox.mesh.loft import LoftClip
from hydrosandbox.sea import Sea, SeaFrame
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sensors.suite import SuiteState, sample_lines
from hydrosandbox.sensors.trajectory import StepEnd, trajectory_of
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.actuators import Command, actuator_step
from hydrosandbox.sim.cavitation_loss import LossState
from hydrosandbox.sim.engines import EngineStep, FlowFields
from hydrosandbox.sim.hulls import FlightHulls, HullContact, HullStep
from hydrosandbox.sim.linearize import VELOCITIES, velocity_steps
from hydrosandbox.sim.low_speed import march_start, straight_step, straight_wake
from hydrosandbox.sim.sea_report import (
    POINT_ABOVE_SEA_AIR_STEP,
    POINT_ABOVE_SEA_STEP,
    POINTS_ABOVE_SEA_KIND,
    above_counts,
    sea_record,
)
from hydrosandbox.sim.simulator import part_elements
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    Trim,
    TrimContext,
    context_of,
    flow_state_of,
    problem_of,
    terms_of,
)
from hydrosandbox.sim.ventilation import (
    AirState,
    FlightAir,
    StartAir,
    UnitAir,
    surface_lines,
    wet_fault_line,
)
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.load_slopes import LoadSlopes, SlopeFlow, flap_slopes, joint_slopes
from hydrosandbox.solver.sea_step import SeaFit, SeaStep, sea_steps
from hydrosandbox.solver.surface import Pose, pose_from
from hydrosandbox.solver.ventilation import AirInput
from hydrosandbox.wrench import ORIGIN, Wrench


@dataclass(frozen=True, eq=False)
class WrenchMatrix:
    """A 6 x 6 matrix of the six rows of a wrench (`hs.rows`) over the six body velocities.

    - `rows`: the six handles of `hs.rows`. `columns`: `flight.surge`, `sway`, `heave`,
      `roll_rate`, `pitch_rate`, `yaw_rate`.
    - `matrix` (6, 6): read-only. `of(row, column)`: one entry. A handle that is not a row or a
      column of this matrix gives `UnknownKeys`.
    """

    rows: tuple[Quantity, ...]
    columns: tuple[Handle, ...]
    matrix: NDArray[np.float64]

    def __post_init__(self) -> None:
        array = np.array(self.matrix, dtype=np.float64)
        array.flags.writeable = False
        object.__setattr__(self, "matrix", array)

    def of(self, row: Quantity, column: Handle) -> float:
        """The entry of `row` and `column`."""
        missing = [
            str(h) for h, known in ((row, self.rows), (column, self.columns)) if h not in known
        ]
        if missing:
            raise UnknownKeys(
                f"wrench matrix: not a row or a column of this matrix: {', '.join(missing)}",
                data={"keys": missing},
            )
        return float(self.matrix[self.rows.index(row), self.columns.index(column)])


def _matrix(values: NDArray[np.float64]) -> WrenchMatrix:
    return WrenchMatrix(ROW_ORDER, VELOCITIES, values)


def _read_only(values: NDArray[np.float64]) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.flags.writeable = False
    return array


@dataclass(frozen=True)
class JointLoad:
    """The load of a revolute joint over one step (design 19.34, "The joint load"), in N m.

    Each part is the moment about the axis of the joint, at its place at the joint angles of the
    step, of the loads on what the joint carries (its frame and each frame below it), positive
    about the axis by the right-hand rule:

    - `flow_nm`: the flow wrenches of the lifting parts (the lattice and, with the section
      tables, the section drag and the junction drag of each part) and the drag wrenches of the
      pods (design 19.36, "Where the terms enter"). The thrust of a propeller is not in it
      (design 19.36 names the drag terms only), and the joint rate is not in the advance speed
      of a propeller that the joint carries: two limits of this build. Each such propeller has
      a build note in each health (`propulsion.carried_notes`, ruling F13 of the plan
      `2026-11-27-force-balance`).
    - `buoyancy_nm`: the buoyancy of the parts with a loft (`sim.statics`).
    - `weight_nm`: the weight of the point masses.
    - `inertia_nm`: minus the mass times the acceleration in fixed axes of each point mass.
    - `total_nm`: the sum of the four. The design calls it "the moment that the servo must
      hold": this is read as the moment OF the loads about the axis; the actuator applies minus
      it. That reading is a call of the writer (an open point for the owner of the project).
    """

    flow_nm: float
    buoyancy_nm: float
    weight_nm: float
    inertia_nm: float
    total_nm: float


@dataclass(frozen=True)
class FlapLoad:
    """The load of a flap or of a moving panel over one step (design "The output"), in N m.

    - `section_nm`: the moment of the water on the flap about its hinge axis, positive in the
      direction of a positive flap angle (the trailing edge toward the lower side). It comes from
      the hinge value of the section tables (`solver.hinge`) at the flap angle of the step. It is
      None when the solve has no section tables. It is quasi-steady: the value of the tables
      for the lift coefficient and the speed of each strip at this step, with no part from the
      rate of the flap or from the added mass. It is always None for a moving panel: a panel has
      no hinge table and no section value (SiFly design F10, stated limit L14: the potential
      value only).
    - `lattice_nm`: (NaN in a step with the straight wake, `sim.low_speed`) the check value of
      the lattice, with the same sign: the moment about the
      hinge axis of the lattice forces of the rings behind the hinge, at the points where the
      engine applies them (`solver.reference.loads.flap_moments`); for a moving panel, of all
      the rings of the panel about its pivot line. The engine of the solve gives
      it at each step, also with no section tables. It has no viscous part, and at the ring
      counts of a flight a flap is one or two rows of rings, so the arm of the load comes from
      the mesh. Nothing but this output reads it.

    In normal flight (positive lift, the flap near 0) the value is negative.
    """

    section_nm: float | None
    lattice_nm: float


_NO_HULLS: Mapping[str, HullContact] = MappingProxyType({})
_NO_SLOPES: Mapping[str, LoadSlopes] = MappingProxyType({})
_NO_AIR: Mapping[str, UnitAir] = MappingProxyType({})

SPEED_RANGE_TEXT = "outside the speed range of the solve"
"""The words of the line of `speed_line`."""

SPEED_OUTSIDE_RANGE_KIND = Kind("speed_outside_range")
"""The kind of the line of `speed_line`. No subject. Its number: the distance of the speed past
the end of the speed range that it passes, in m/s."""

COMMAND_NOT_FINITE_KIND = Kind("command_not_finite", fault=True)
"""The kind of the line of the command values that are not finite: the call makes no step (the
state has no fault). Its subject: the commands (their handles as text). No number."""

OUTSIDE_NOT_FINITE_KIND = Kind("outside_not_finite", fault=True)
"""The kind of the line of the values of `outside` that are not finite: the call makes no step
(the state has no fault). Its subject: the rows (their handles as text). No number."""

STEP_STOPPED_BY_ERROR_KIND = Kind("step_stopped_by_error", fault=True)
"""The kind of the fault of a state when an error stopped the step after the flow step started.
No subject, no number."""

FLOW_FAULT_KIND = Kind("flow_fault", fault=True)
"""The kind of the fault of a flow step (the engine gives no wrench). The engine lines of that
step are lines of their own beside it. No subject, no number."""

BODY_UPDATE_NOT_FINITE_KIND = Kind("body_update_not_finite", fault=True)
"""The kind of the fault of a body update that is not finite with a finite flow wrench. No
subject, no number."""

WRENCH_NOT_FINITE_KIND = Kind("wrench_not_finite", fault=True)
"""The kind of the fault of a step whose wrench is not finite. No subject, no number."""

SENSOR_STEP_ERROR_KIND = Kind("sensor_step_error", fault=True)
"""The kind of the fault of a state when an error stopped the sensors of a step (`with_samples`)
after the body made the step: the samples of that step are lost and the sensor state is part way.
No subject, no number."""


class _Joint(NamedTuple):
    """A revolute joint for the joint load: its frame, its place and its unit axis in body axes
    at zero joint angles, and the indices of the lifting parts, the lofts, the point masses and
    the pods (in `StepTable.pods`) on the frames that it carries."""

    frame: Frame
    place_m: NDArray[np.float64]
    axis: NDArray[np.float64]
    parts: NDArray[np.int64]
    lofts: tuple[int, ...]
    masses: tuple[int, ...]
    pods: NDArray[np.int64]


class StepTable:
    """What a step needs of a craft, made one time when a state is made (the copies of a state
    share it). Internal.

    The lists of the joints, the controls, the point masses and the lofts (their volumes and
    centroids at zero joint angles: `statics.point_masses`, `statics.lofts`), the frames that
    move them, the lifting parts and their strips in the order of the lattice, the revolute
    joints, and the speed range of the solve (`Solve.speed_range_ms`, for `speed_line`).
    `surface`: True with `Solve.free_surface` not `"none"` (each flow step then gets the pose of
    the state, `State._pose`).
    The poses of a step are plain arrays (`FrameTree.motion_arrays`); they also hold the frames
    of the junction, pod and propeller items, which `trim.terms_of` reads.

    The terms of design 19.36: `pods` (the pods of the craft, in its order: the order of
    `Appendages.pods`), `propellers` (the propellers with an `OpenWater` record, in the order of
    `propeller_loads`), `junction_parts` (the index in the lattice of the strut of each junction
    item; empty with no section tables) and `terms` (True with the section tables or an
    `OpenWater` record: a step then adds the terms)."""

    def __init__(self, context: TrimContext) -> None:
        craft = context.craft
        frames = frame_tree_of(craft)
        lay = context.layout
        self.craft = craft
        self.dt_s = context.dt_s
        self.density_kgm3 = context.density_kgm3
        parts = [craft.part(name) for name in craft.part_names()]
        self.pods: tuple[Pod, ...] = tuple(p for p in parts if isinstance(p, Pod))
        self.propellers: tuple[Propeller, ...] = tuple(item.prop for item in context.propellers)
        items = context.appendages
        self.junction_parts = np.array(
            [] if items is None else [item.part_index for item in items.junctions], dtype=np.int64
        )
        # The index in the lattice of the strut of each waterline item (free-surface design 5.6).
        self.waterline_parts = np.array(
            [item.part_index for item in context.waterlines], dtype=np.int64
        )
        self.terms = context.drag_solve is not None or bool(self.propellers)
        low, high = context.mesh.solve.speed_range_ms
        self.speed_range_ms = (float(low), float(high))
        self.surface = context.free_surface != "none"
        self.wired = frozenset((*lay.joint_signals, *lay.flap_signals))
        self.flaps = frozenset(lay.flap_signals)
        # The thing of each row of `Layout.flap_signals`: a flap or a moving panel (SiFly design
        # 8.3), so that the index of a flap is its row of the flap values of a step.
        by_signal = {t.angle: t for t in craft.things() if isinstance(t, Flap | MovingPanel)}
        self.flap_things: tuple[Flap | MovingPanel, ...] = tuple(
            by_signal[s] for s in lay.flap_signals)
        # The part of the chord behind the hinge of each flap (`flap_slopes`); 1.0 for a panel.
        ratios = {flap.angle: 1.0 - flap_hinge(part, flap)
                  for part in parts if isinstance(part, Foil) for flap in part.flaps}
        self.flap_ratios = tuple(ratios.get(s, 1.0) for s in lay.flap_signals)
        self.controls: tuple[Control, ...] = tuple(craft.controls())
        rigid = craft.body
        self.rigid = statics.PointLoad(BODY_NAME, rigid.mass_kg, np.array(rigid.cg_m, float))
        self.inertia_cg = np.asarray(rigid.inertia_cg_kgm2, dtype=np.float64)
        self.point_masses = statics.point_masses(craft)
        self.lofts = statics.lofts(craft, context.mesh)
        # The tables of the clip of each loft at the calm plane (free-surface design 5.4), made
        # one time; None with `"none"`.
        self.loft_clips = (
            tuple(LoftClip.of(context.mesh.lofts[load.name]) for load in self.lofts)
            if context.free_surface != "none" else None
        )
        self.loft_volumes = np.array([load.value for load in self.lofts], dtype=np.float64)
        self.lifting: tuple[LiftingPart, ...] = tuple(
            craft.part(name) for name in lay.part_names  # type: ignore[misc]
        )
        self.strips = tuple(
            np.flatnonzero(lay.strip_part == index) for index in range(len(lay.part_names))
        )
        # The frame of each lifting part, and the part and the quarter chord of each strip
        # (`Outputs.frame_loads`).
        self.lifting_frames = tuple(frame_of(part) for part in self.lifting)
        self.strip_part, self.strip_points = lay.strip_part, lay.strip_point
        # The strips of each element of each lifting part (`Outputs.loads`, design 6.4).
        self.elements = part_elements(lay, context.mesh)
        self.joint_things = tuple(t for t in craft.things() if isinstance(t, Joint))
        joints: dict[Signal, list[_Joint]] = {}
        for frame in frames.frames()[1:]:
            joint = frames.joint(frame)
            if joint is None or joint.axis is None or joint.angle is None:
                continue
            rest = frames.pose(frame)
            carried = {frame}
            for other in frames.frames():
                if frames.parent(other) in carried:
                    carried.add(other)
            joints.setdefault(joint.angle, []).append(
                _Joint(
                    frame,
                    np.array(rest.position_m),
                    rest.rotation @ np.array(joint.axis),
                    np.array(
                        [i for i, part in enumerate(self.lifting) if frame_of(part) in carried],
                        dtype=np.int64,
                    ),
                    tuple(i for i, load in enumerate(self.lofts) if load.frame in carried),
                    tuple(i for i, load in enumerate(self.point_masses) if load.frame in carried),
                    np.array(
                        [i for i, pod in enumerate(self.pods) if frame_of(pod) in carried],
                        dtype=np.int64,
                    ),
                )
            )
        self.joints = MappingProxyType({s: tuple(v) for s, v in joints.items()})
        used = {load.frame for load in (*self.point_masses, *self.lofts)}
        used |= {joint.frame for group in self.joints.values() for joint in group}
        used |= set(self.lifting_frames)
        # The frames of the terms of design 19.36: `terms_of` reads their poses of the step.
        used |= {frame_of(item.prop) for item in context.propellers}
        if items is not None:
            used |= {item.frame for item in (*items.junctions, *items.pods)}
        used |= {item.frame for item in context.waterlines}
        turning = set()
        for frame in frames.frames()[1:]:
            joint = frames.joint(frame)
            if (joint is not None and joint.angle is not None) or frames.parent(frame) in turning:
                turning.add(frame)
        zero = dict.fromkeys(frames.joint_signals(), 0.0)
        self._fixed = MappingProxyType({
            f: frames.motion_arrays(f, zero) for f in frames.frames() if f in used - turning
        })
        self._turning: tuple[Frame, ...] = tuple(f for f in frames.frames() if f in used & turning)
        self._signals: tuple[Signal, ...] = frames.joint_signals()
        self._last: tuple[tuple[float, ...], Mapping[Frame, Any]] | None = None

    def poses(self, angles: Mapping[Signal, float]) -> Mapping[Frame, Any]:
        """The motion of each frame that a step uses at `angles`: a read-only mapping of the frame
        to `(rotation (3, 3), position (3,))` of `FrameTree.motion_arrays`. A frame with no
        revolute joint above it keeps the pose of the build. The poses of the last joint angles
        are kept: the same angles again (a joint at rest) give them with no new work."""
        key = tuple(angles[signal] for signal in self._signals)
        if self._last is not None and self._last[0] == key:
            return self._last[1]
        frames = frame_tree_of(self.craft)
        poses = MappingProxyType({
            **self._fixed, **{f: frames.motion_arrays(f, angles) for f in self._turning}
        })
        self._last = (key, poses)
        return poses

    def _placed(self, loads: Sequence[statics.RestLoad], poses: Mapping[Frame, Any]
                ) -> NDArray[np.float64]:
        out = np.empty((len(loads), 3))
        for index, load in enumerate(loads):
            rotation, position = poses[load.frame]
            out[index] = rotation @ load.at_m + position
        return out

    def mass_places(self, poses: Mapping[Frame, Any]) -> NDArray[np.float64]:
        """The places of the point masses (n, 3) in body axes at the poses `poses`."""
        return self._placed(self.point_masses, poses)

    def loft_places(self, poses: Mapping[Frame, Any]) -> NDArray[np.float64]:
        """The centroids of the lofts (n, 3) in body axes at the poses `poses`."""
        return self._placed(self.lofts, poses)

    def wet_lofts(self, poses: Mapping[Frame, Any], pose: Pose | None
                  ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The volume (n,) and the centroid (n, 3) in body axes of each loft at the frame poses
        `poses`. `pose` None (`free_surface` `"none"`): each loft wet in full (`loft_volumes`
        and `loft_places`, design 19.32). With the pose of the state against calm water: the
        volume of each loft below the plane and its centroid (`statics.wet_load`, free-surface
        design 5.4, SOURCE `newman2018` §6.16; GAP: no hydrofoil source for a partly wet part,
        the clip is the general rule). This is host work between `start` and `finish` of the
        engine (lever H1 of the step-time design): it adds no work to the graph of the step."""
        if pose is None or self.loft_clips is None:
            return self.loft_volumes, self.loft_places(poses)
        volumes = np.empty(len(self.lofts))
        places = np.empty((len(self.lofts), 3))
        for index, (load, clip) in enumerate(zip(self.lofts, self.loft_clips, strict=True)):
            rotation, position = poses[load.frame]
            volumes[index], places[index] = statics.wet_load(clip.loft, load, rotation, position,
                                                             pose, clip)
        return volumes, places

    def mass_loads(self, places: NDArray[np.float64]) -> tuple[statics.PointLoad, ...]:
        """The rigid body, then each point mass at its place in `places` (the form of
        `statics.masses`)."""
        return (self.rigid, *(
            statics.PointLoad(load.name, load.value, place)
            for load, place in zip(self.point_masses, places, strict=True)
        ))

    def mass_matrix(self, places: NDArray[np.float64]) -> NDArray[np.float64]:
        """`M` with the point masses at `places` (`body.mass_matrix_of`)."""
        return body.mass_matrix_of(self.inertia_cg, self.mass_loads(places))

    def buoyancy(self, volumes: NDArray[np.float64], places: NDArray[np.float64], roll: float,
                 pitch: float) -> NDArray[np.float64]:
        """The wrench of the buoyancy of the lofts with the volumes `volumes` at `places`
        (`wet_lofts`; `statics.buoyancy_wrench`). The lofts are given as one volume at the
        centroid of the volumes: the force and the moment are linear in each volume, so the sum
        is the same as the sum part by part that `Trim` makes."""
        volume = float(volumes.sum())
        if volume == 0.0:
            return np.zeros(6)
        centroid = (volumes @ places) / volume
        load = statics.PointLoad("lofts", volume, centroid)
        return statics.buoyancy_wrench((load,), roll, pitch, self.density_kgm3)


_VELOCITY_PLACE: Mapping[Handle, int] = MappingProxyType(
    {quantity: place for place, quantity in enumerate(VELOCITIES)})
"""The place of each body velocity in `nu` (the order of `VELOCITIES`)."""


class State:
    """A craft in flight (design 19.34). `Simulator.state(trim)` makes it; its constructor is
    internal.

    - `state[handle]`: a body velocity (`flight.surge` ... `flight.yaw_rate`), `flight.roll`,
      `flight.pitch`, `flight.height` (the height of the body origin above calm water,
      `-position_m[2]`; only with `free_surface` not `"none"`: in unbounded water a state has
      no height), `flight.speed` (the size of the linear velocity), the `angle` or
      `rate` of a joint or a flap, or the `speed` of a propeller. Any other handle:
      `UnknownKeys`.
    - `state[quantity] = value`: sets one of the six body velocities (a kick), also a held one.
      Any other handle is refused with `UnknownKeys` that names it; a value that is not finite
      is `InvalidDefinition`. The stored momentum changes by `M d(nu)` (a kick is not a change
      of the flow).
    - `time_s`, `steps`: the time and the count of steps made by `advance`.
    - `position_m` (3,) in NED, `attitude` (4,) the unit quaternion (scalar first, body to NED):
      read-only copies.
    - `held`: the held body velocities, in the order of `nu`.
    - `step_inertia`, `mass_added`: the `WrenchMatrix` of `K` and `Ma`.
    - `faulted`: True after a fault of a step (design 19.34, "A fault"); `advance` then makes no
      step.
    - `made_by`: the ids of what the state reads (`simulator.STATE_IDS`): those of its trim
      (`Trim.made_by`) and the id of the actuation layer of the craft (`Craft.ids.actuation`,
      design 6.6): the time march reads the law of each actuator.
    - `copy()`: a copy with its own flow state and its own sensor state. The two fly alone.

    The private fields that `advance` writes: the flow state; the last acceleration `a_{n-1}`;
    the stored momentum `p = M nu + b`, with `M` and `b` of the joint and flap angles that the state
    holds (those of the last step; at the start `b = 0` and `p = M nu`); the joint and flap angles
    and rates; the propeller speeds; the places of the point masses at the joint and flap angles and
    their velocities against the body over the last step (zero at the start: the things start at
    rest). The private field that `with_samples` writes: the sensor state (`SuiteState`, None
    with no sensor suite). `_hulls` are the hulls of the flight (None: the water touches no hull)
    and `_hull_step` the hull load of the last step, from which the momentum of the water goes on.
    """

    def __init__(
        self,
        *,
        context: TrimContext,
        table: StepTable,
        made_by: Mapping[str, str],
        held: tuple[Quantity, ...],
        nu: NDArray[np.float64],
        attitude: NDArray[np.float64],
        angles: Mapping[Signal, float],
        rates: Mapping[Signal, float],
        speeds: Mapping[Signal, float],
        flow: Any,
        momentum: NDArray[np.float64] | None,
    ) -> None:
        self._context = context
        self._table = table
        self._wired = table.wired
        self._made_by: Mapping[str, str] = MappingProxyType(dict(made_by))
        self._held = held
        self._held_index = tuple(VELOCITIES.index(h) for h in held)
        self._nu = np.array(nu, dtype=np.float64)
        self._attitude = np.array(attitude, dtype=np.float64)
        self._position = np.zeros(3)
        self._angles = dict(angles)
        self._rates = dict(rates)
        self._speeds = dict(speeds)
        self._flow = flow
        self._places = table.mass_places(table.poses(self._angles))
        self._mass_speeds = np.zeros_like(self._places)
        self._momentum = (
            table.mass_matrix(self._places) @ self._nu
            if momentum is None
            else np.array(momentum, dtype=np.float64)
        )
        self._accel = np.zeros(6)
        self._time_s = 0.0
        self._steps = 0
        self._faulted: HealthLine | None = None
        self._k = _matrix(np.zeros((6, 6)))
        self._ma = _matrix(np.zeros((6, 6)))
        # The added mass of the pods (6, 6) at the last measurement or step, and the water at each
        # pod in the last step (P, 3), None before the first one (pods design, item 5).
        self._pods = np.zeros((6, 6))
        self._pod_water: NDArray[np.float64] | None = None
        self._sensors: SuiteState | None = None
        self._hulls: FlightHulls | None = None
        self._hull_step: HullStep | None = None
        # The ventilation (`sim.ventilation`); None with no rule.
        self._air: AirState | None = None if context.air is None else context.air.start()
        self._wet_flow: Any = None  # the wet flow beside a ventilated one
        # The "what if" loss of lift by cavitation (`sim.cavitation_loss`); None with no loss.
        self._loss: LossState | None = None if context.loss is None else context.loss.start()
        self._straight = False  # the last step had the straight wake (`sim.low_speed`)

    @property
    def made_by(self) -> Mapping[str, str]:
        """The ids of what the state reads (`simulator.STATE_IDS`): a read-only mapping, those of
        its trim (`Trim.made_by`) and the actuation id of the craft."""
        return self._made_by

    @property
    def time_s(self) -> float:
        """The time of the state in s."""
        return self._time_s

    @property
    def steps(self) -> int:
        """The count of steps made."""
        return self._steps

    @property
    def position_m(self) -> NDArray[np.float64]:
        """The position of the body origin in NED, a read-only copy (3,)."""
        return _read_only(self._position)

    @property
    def attitude(self) -> NDArray[np.float64]:
        """The attitude, a unit quaternion, scalar first, body to NED: a read-only copy (4,)."""
        return _read_only(self._attitude)

    @property
    def held(self) -> tuple[Quantity, ...]:
        """The held body velocities, in the order of `nu`."""
        return self._held

    @property
    def step_inertia(self) -> WrenchMatrix:
        """`K`, the whole inertia of one step (kg, kg m, kg m2), with the added mass of the
        pods."""
        return _matrix(self._k.matrix + self._pods)

    @property
    def mass_added(self) -> WrenchMatrix:
        """`Ma`, the part of `K` that needs an acceleration, with the added mass of the pods."""
        return _matrix(self._ma.matrix + self._pods)

    @property
    def faulted(self) -> bool:
        """True when the state has a fault (design 19.34, "A fault"). The state keeps the record
        of the fault (a line of a fault kind at the step of the fault) in `_faulted`."""
        return self._faulted is not None

    def _values(self) -> dict[Handle, float]:
        roll, pitch = body.roll_pitch(self._attitude)
        values: dict[Handle, float] = {
            quantity: float(self._nu[place]) for place, quantity in enumerate(VELOCITIES)
        }
        values[flight.roll], values[flight.pitch] = roll, pitch
        if self._table.surface:
            values[flight.height] = -float(self._position[2])
        values[flight.speed] = float(np.linalg.norm(self._nu[:3]))
        for signals in (self._angles, self._rates, self._speeds):
            values.update(signals.items())
        return values

    def __getitem__(self, handle: Handle) -> float:
        # A direct read of a signal or a body velocity, with no table: the same floats as
        # `_values` (in which a signal comes last, so it is read first here). Any other handle
        # (roll, pitch, height, speed, an unknown handle) goes through the whole table.
        for signals in (self._speeds, self._rates, self._angles):
            if handle in signals:
                return signals[handle]
        place = _VELOCITY_PLACE.get(handle)
        if place is not None:
            return float(self._nu[place])
        return _value_of("state", self._values(), handle)

    def __setitem__(self, handle: Quantity, value: float) -> None:
        if handle not in VELOCITIES:
            raise UnknownKeys(
                f"state: {handle} cannot be set; only a body velocity can: "
                f"{', '.join(str(h) for h in VELOCITIES)}",
                data={"keys": [str(handle)]},
            )
        if not is_real(value) or not math.isfinite(float(value)):
            raise InvalidDefinition(
                f"state: the value {value!r} of {handle} is not a finite number",
                data={"keys": [str(handle)]},
            )
        place = VELOCITIES.index(handle)
        change = np.zeros(6)
        change[place] = float(value) - self._nu[place]
        self._nu[place] = float(value)
        self._momentum = self._momentum + self._table.mass_matrix(self._places) @ change

    def _pose(self) -> Pose | None:
        """The pose against calm water of the state as it is (free-surface design 5.1;
        `pose_from` of the position and the attitude). None with `free_surface` `"none"`: the
        engine then gets no pose."""
        if not self._table.surface:
            return None
        return pose_from(self._position, self._attitude)

    def start_flow(self) -> Callable[[], FlowFields] | None:
        """Begin a copy of the vortex rings of the craft and of its wake (`FlowFields`), with no
        wait; the result, called, waits for the copy and gives it. A step of this state can come
        between the two; only the newest copy of a simulator can be read. None for a state with
        no wake rows (the straight wake of a low speed, `low_speed`)."""
        return None if self._straight else self._context.engine.start_fields(self._flow)

    def copy(self) -> State:
        """A copy with its own flow state and its own sensor state (a step of one does not
        change the other)."""
        out = State(
            context=self._context, table=self._table, made_by=self._made_by, held=self._held,
            nu=self._nu, attitude=self._attitude, angles=self._angles, rates=self._rates,
            speeds=self._speeds,
            flow=None if self._straight else self._context.engine.copy_state(self._flow),
            momentum=self._momentum,
        )
        out._position = self._position.copy()
        out._accel = self._accel.copy()
        out._places, out._mass_speeds = self._places.copy(), self._mass_speeds.copy()
        out._time_s, out._steps, out._faulted = self._time_s, self._steps, self._faulted
        out._k, out._ma = self._k, self._ma
        out._pods, out._pod_water = self._pods, self._pod_water
        out._sensors = None if self._sensors is None else self._sensors.copy()
        out._hulls, out._hull_step = self._hulls, self._hull_step
        out._straight, out._air, out._loss = self._straight, self._air, self._loss
        if self._wet_flow is not None:
            out._wet_flow = self._context.engine.copy_state(self._wet_flow)
        return out


def _value_of(owner: str, values: Mapping[Handle, float], handle: Handle) -> float:
    if handle not in values:
        raise UnknownKeys(
            f"{owner}: {handle} is not a handle of this {owner}; known: "
            f"{', '.join(str(h) for h in values)}",
            data={"keys": [str(handle)]},
        )
    return values[handle]


class _StepLoads(NamedTuple):
    """What an `Outputs` of a step keeps for its loads and its joint loads. `loft_places` (n, 3)
    and `loft_volumes` (n,): the centroid and the volume of each loft of the buoyancy of the step
    (`StepTable.wet_lofts`: wet in full with `"none"`, below the calm plane with a free
    surface). `viscous` (parts, 6): the section drag, the junction drag and the strut drag at the
    waterline of each lifting part, `strip_drag` (S, 3) and
    `pod_wrench` (pods, 6): None with no section tables. `propellers`: the loads of the
    propellers with an `OpenWater` record (empty with none). `strip_moment` (S, 3): the moment of
    the lattice loads of each strip; `strip_drag_moment` (S, 3): the moment of the section drag
    of each strip, None with no section tables (`LoadsView.element` reads them).
    `flap_section_nm` (F,): the moment of each flap from the section tables, in the order of
    `Layout.flap_signals`; None with no section tables or no flap. `flap_lattice_nm` (F,): the
    check value of the lattice of each flap (`EngineStep.flap_moment_nm`), in the same order;
    None from an engine that gives none (a test seam). `strip_cl` (S,): the lift coefficient of
    each strip (`StripDrag.strip_cl`), None with no section tables."""

    table: StepTable
    part_wrench: NDArray[np.float64]
    strip_force_n: NDArray[np.float64]
    poses: Mapping[Frame, Any]
    down: NDArray[np.float64]
    mass_places: NDArray[np.float64]
    mass_accel: NDArray[np.float64]
    loft_places: NDArray[np.float64]
    loft_volumes: NDArray[np.float64]
    viscous: NDArray[np.float64] | None
    strip_drag: NDArray[np.float64] | None
    pod_wrench: NDArray[np.float64] | None
    propellers: tuple[PropellerLoad, ...]
    strip_moment: NDArray[np.float64] | None
    strip_drag_moment: NDArray[np.float64] | None
    flap_section_nm: NDArray[np.float64] | None
    flap_lattice_nm: NDArray[np.float64] | None
    strip_cl: NDArray[np.float64] | None


@dataclass(frozen=True, eq=False)
class FrameLoads:
    """The loads of the lifting parts of a step in the axes of the frame of each part
    (`Outputs.frame_loads`; live desk design 6.3). A load is the lattice load plus the viscous
    load, N and N m. It has no buoyancy, no weight and no inertia. Read-only arrays.

    - `rotation` (P, 3, 3), `origin_m` (P, 3): the motion of the frame of each part at the angles
      of the step: a point `x0` of the craft at zero angles is at `rotation @ x0 + origin_m`. The
      parts are in the order of the lattice (`Layout.part_names`).
    - `part_wrench` (P, 6): the force and the moment of each part, with the junction drag and the
      strut drag at the waterline, about the origin of its frame (`origin_m`).
    - `strip_wrench` (S, 6): the force of each strip with its section drag, and the moment about
      the quarter chord of the strip (`Layout.strip_point`), in the axes of the frame of its part.
      It has no junction drag and no waterline drag: these are not loads of a strip."""

    rotation: NDArray[np.float64]
    origin_m: NDArray[np.float64]
    part_wrench: NDArray[np.float64]
    strip_wrench: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class Outputs:
    """What one step of `Simulator.advance` gives (design 19.34, "The interface"; section 6,
    rule 8: always this type).

    - `time_s`: the time at the end of the step.
    - `step`: the step of the call, from 0: the count of steps that the state had made before
      the call (`State.steps` before the step; the first step is step 0). A call that makes no
      step has the step that it did not make (design 19.46, D9).
    - `out[handle]`: as `State` after the step: the six body velocities, `flight.roll`,
      `flight.pitch`, `flight.speed`, each joint and flap `angle` and `rate`, each propeller
      `speed`.
    - `acceleration_of(quantity)`: the acceleration `a_n` of a body velocity over the step
      (0 for a held one).
    - `loads`: the loads of the step by part, N and N m about the body origin, body axes
      (design 19.36, "Outputs"). `out.loads.of(part)` gives:
      - for a lifting part, its `PartLoads`: `wrench_body` (6,) and `strip_force_n` (strips, 3)
        of the lattice; `viscous_wrench_body` (6,), the section drag and the junction drag of the
        part, and `strip_drag_n` (strips, 3), the section drag of each strip (zero with no
        section tables);
      - for a pod, its `PodLoads`: `wrench_body` (6,), the pod drag (zero with no section
        tables);
      - for a propeller with an `OpenWater` record, its `PropellerLoad` (`case.result`): the
        thrust, the torque, the power, the advance ratio and `wrench_body` (6,). A propeller with
        no record has no loads (`UnknownKeys`).
      The wrench of the step is the sum of all these, the weight, the buoyancy and `outside`.
    - `joint_load_of(joint)`: the `JointLoad` of the joint `joint` (an `hs.Joint`).
    - `flap_load_of(flap)`: the `FlapLoad` of the flap `flap` (an `hs.Flap`).
    - `held_wrench`: the wrench that the holder gives, a read-only mapping by the rows of
      `hs.rows` (0 in a row that is not held): the held rows of
      `(M + K) a_n - f_n - K a_{n-1} + (M nu_n + b - p_n) / dt` (design 19.34, "Held degrees of
      freedom").
    - `mass_rigid`: `M` of the step; `mass_added`: `Ma` of the state (`WrenchMatrix`).
    - `health_lines`: the health lines of the call (`hydrosandbox.health.HealthLine`): the lines
      of the actuators, of the engine, of the section tables of the step (stall, Reynolds
      number, flap angle: `DragCheck`), of the hinge value (`HingeCheck`), of the cavitation
      (`sim.cavitation`, with `hs.build(..., cavitation=True)`), of the "what if" loss of lift
      (`sim.cavitation_loss`), of the struts at the
      waterline, of the propellers (`propeller_loads`), of the fit points above the sea, of a
      speed outside the speed range of the solve (`speed_line`) and of a fault, each a line of
      the step `step`; then the build notes of the simulator as they are (`Result.health` has
      the same build notes); then the lines of the samples of the step (`sensors.suite.
      sample_lines`: one line for each sensor and reason, with the count of samples). Their
      order is not a contract.
    - `health`: the texts of `health_lines`, made when it is read (`health.texts` with
      `steps=False`: no step words; the faults first, then the lines of the step, then the build
      notes).
    - `flow_step_s`: the wall time of the flow step: the time of `start` of the engine plus the
      time of `finish` (on the GPU this includes the wait for the device and the read of the
      output). The host work that `advance` does between the two halves is not in it.
    - `stepped`: True when the call made a step. False when it made none: a value of `outside`
      or of the command that is not finite, a state with a fault, or a fault of the flow step
      or of the body update in this call (ruling B11 of the run).
    - `made_by`: the identities of the state of the step (`State.made_by`: those of the trim
      and the actuation id).
    - `sea`: the record of the sea step of a call with a sea (`SeaStepRecord`, ruling C7 of
      plan C of stage 6): the sea height at the body origin and the miss of the plane of the
      step. The record is of the START of the step, at the place of the body before the update
      (as `loads`): after a step (`stepped` True) at the time `time_s - dt_s`, not at the time
      `time_s` of `out[handle]`; after a fault (`stepped` False, the time of the state as it
      is) at the time `time_s`. None with no sea and for a call that makes no sea step (a state
      with a fault, a value of the command or of `outside` that is not finite). A step with a
      fault of the flow step or of the body update has made its sea step: it has the record.
    - `samples`: the samples of the sensors (`sensors.element.Sample`) that became available in
      the step (`t_available_s` in `[time_s - dt_s, time_s)`), sorted by `(t_available_s,
      sensor)` (sensors design 6.1). Empty with no sensor suite and for a call that makes no
      step.

    - `hulls`: the contact of each hull (`sim.hulls.HullContact`), by name: its wrench, the
      immersion of its stations and its clearance. Empty when the flight has no hulls
      (`sim.hulls.flight_hulls`) and for a call that makes no step.
    - `load_slopes`: the slopes of the load of each joint and each flap that the call asked for
      (`solver.load_slopes.LoadSlopes`), by name. The load of a joint is its flow and its inertia
      (`joint_load_of`; not the change of its weight, its buoyancy and its pods). The load of a
      flap is that of the section tables. A thing with no slopes is not in it: a joint in a step
      at low speed (the straight wake) and a flap with no section tables. Empty for a call that
      makes no step.

    When `stepped` is False the state is as before (but after a fault of the body update: the
    flow state is one step ahead of the body). Then:

    - `time_s`, `out[handle]`: the time and the values of the state as it is.
    - `acceleration_of`: the last acceleration of the state (that of its last step; zero
      before the first step).
    - `held_wrench`: zero in each row.
    - `mass_rigid`: `M` at the joint and flap angles of the state; `mass_added`: `Ma` of the state.
    - `health_lines`: the line that says why no step was made (a fault kind), with the lines of
      the actuators, of the engine and of the speed (`speed_line`) when the step had a fault.
      A call on a state with a fault gives the record of that fault again, and `step` is the
      step of the fault (after a fault of the sensors, `SENSOR_STEP_ERROR_KIND`, the body made
      the step of the fault: `step` is the next step, the record has the step of the fault).
    - `flow_step_s`: 0, or the time of a flow step that had a fault.
    - `samples`: empty. No sensor moves its clock or its noise: the next step gives the samples
      that a flight with no such call gives.
    - `loads`, `joint_load_of` and `flap_load_of` raise `UnknownKeys` ("no step was made: read
      `out.stepped` and `out.health`"): no loads exist.
    """

    time_s: float
    step: int
    held_wrench: Mapping[Quantity, float]
    mass_rigid: WrenchMatrix
    mass_added: WrenchMatrix
    health_lines: tuple[HealthLine, ...]
    flow_step_s: float
    stepped: bool
    made_by: Mapping[str, str]
    sea: SeaStepRecord | None
    _values: Mapping[Handle, float] = field(repr=False)
    _accel: NDArray[np.float64] = field(repr=False)
    _step: _StepLoads | None = field(repr=False)
    samples: tuple[Sample, ...] = ()
    hulls: Mapping[str, HullContact] = _NO_HULLS
    load_slopes: Mapping[str, LoadSlopes] = _NO_SLOPES
    _air: tuple[FlightAir, AirState] | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "health_lines",
                           health_records(self.health_lines, "an Outputs"))
        object.__setattr__(self, "samples", tuple(self.samples))

    @property
    def ventilation(self) -> Mapping[str, UnitAir]:
        """The ventilation of each strut and of each part of a foil in the step, by name
        (`sim.ventilation.UnitAir`): the air, the load, the start ratio, the stay ratio (above 1
        air can stay), the air path, the reach (above 1 air can reach the tip vortex) and if the
        user started the air. Empty with no ventilation rule and for a call that makes no step."""
        return _NO_AIR if self._air is None else self._air[0].units(self._air[1])

    @property
    def health(self) -> tuple[str, ...]:
        """The texts of `health_lines`, with no step words (`health.texts`, `steps=False`)."""
        return texts(self.health_lines, steps=False)

    def __getitem__(self, handle: Handle) -> float:
        return _value_of("outputs", self._values, handle)

    def acceleration_of(self, quantity: Quantity) -> float:
        """The acceleration of the body velocity `quantity` over the step, in m/s2 or rad/s2."""
        if quantity not in VELOCITIES:
            raise UnknownKeys(
                f"outputs: acceleration_of takes a body velocity "
                f"({', '.join(str(h) for h in VELOCITIES)}); not {quantity}",
                data={"keys": [str(quantity)]},
            )
        return float(self._accel[VELOCITIES.index(quantity)])

    def _made(self, what: str) -> _StepLoads:
        if self._step is None:
            raise UnknownKeys(
                f"outputs: no step was made: read `out.stepped` and `out.health`; there are no "
                f"{what}; health: {'; '.join(self.health)}",
                data={"health": list(self.health),
                      "health_lines": [line.document() for line in worst_lines(self.health_lines)]},
            )
        return self._step

    @cached_property
    def loads(self) -> LoadsView:
        """The loads of the step by part: `out.loads.of(part)` (the class docstring)."""
        step = self._made("loads")
        table = step.table
        parts: dict[str, PartLoads] = {}
        moment, drag_moment = step.strip_moment, step.strip_drag_moment
        for index, (part, strips) in enumerate(zip(table.lifting, table.strips, strict=True)):
            if step.viscous is None or step.strip_drag is None:
                viscous, strip_drag = np.zeros(6), np.zeros((len(strips), 3))
            else:
                viscous, strip_drag = step.viscous[index], step.strip_drag[strips]
            parts[part.name] = PartLoads(
                part, step.part_wrench[index], step.strip_force_n[strips], viscous, strip_drag,
                _strips=PartStrips(moment, drag_moment, strips, table.elements[index]),
            )
        pod_wrench = step.pod_wrench
        pods = {
            pod.name: PodLoads(pod, np.zeros(6) if pod_wrench is None else pod_wrench[row])
            for row, pod in enumerate(table.pods)
        }
        propellers = {
            prop.name: (prop, load)
            for prop, load in zip(table.propellers, step.propellers, strict=True)
        }
        return LoadsView(parts, pods, propellers, craft=table.craft)

    @property
    def strip_force_n(self) -> NDArray[np.float64]:
        """The lattice force of every strip of the step, (S, 3) in N, body axes, in the strip
        order of the layout (`strip_point` of `hs.export.scene`): the rows that `loads` gives by
        part. Read only. `UnknownKeys` when no step was made."""
        return _read_only(self._made("loads").strip_force_n)

    @property
    def strip_cl(self) -> NDArray[np.float64] | None:
        """The lift coefficient of every strip of the step, (S,), in the strip order of the layout:
        `2 Gamma / (|V| c)`, the value that the section tables read (`StripDrag.strip_cl`). None
        with no section tables. Read only. `UnknownKeys` when no step was made."""
        value = self._made("strip lift coefficients").strip_cl
        return None if value is None else _read_only(value)

    def frame_loads(self) -> FrameLoads:
        """The loads of each lifting part and of each strip in the axes of the frame of the part
        (`FrameLoads`), made at each call. `UnknownKeys` when no step was made; `MissingKeys` from
        an engine that gives no moments of the strips."""
        step = self._made("loads")
        if step.strip_moment is None:
            raise MissingKeys("outputs: frame_loads: the engine gives no moments of the strips",
                              data={"keys": ["strip_moment_nm"]})
        table = step.table
        rotation = np.array([step.poses[f][0] for f in table.lifting_frames]).reshape(-1, 3, 3)
        origin = np.array([step.poses[f][1] for f in table.lifting_frames]).reshape(-1, 3)
        part = np.array(step.part_wrench, dtype=np.float64)
        if step.viscous is not None:
            part += step.viscous
        strip = np.concatenate((step.strip_force_n, step.strip_moment), axis=1, dtype=np.float64)
        if step.strip_drag is not None and step.strip_drag_moment is not None:
            strip += np.concatenate((step.strip_drag, step.strip_drag_moment), axis=1)
        turn, at = rotation[table.strip_part], origin[table.strip_part]
        place = np.einsum("sij,sj->si", turn, table.strip_points) + at

        def in_frame(wrench: NDArray[np.float64], about: NDArray[np.float64],
                     axes: NDArray[np.float64]) -> NDArray[np.float64]:
            force = wrench[:, :3]
            moment = wrench[:, 3:] - np.cross(about, force)
            return _read_only(np.concatenate((np.einsum("nji,nj->ni", axes, force),
                                              np.einsum("nji,nj->ni", axes, moment)), axis=1))

        return FrameLoads(_read_only(rotation), _read_only(origin),
                          in_frame(part, origin, rotation), in_frame(strip, place, turn))

    def joint_load_of(self, joint: Joint) -> JointLoad:
        """The `JointLoad` of the joint `joint` (design 19.34, "The joint load"; design 6.9:
        asked by its joint), at the joint angles of the step, about the pivot of the definition
        (`joint.at_m`, moved by the joints above it). The joint is at its place and its axis
        turned by the joints above it (`FrameTree.motion_arrays`).

        - The flow: `(M_o - a x F) . e` of each lifting part and each pod on a carried frame,
          with `(F, M_o)` its wrench about the body origin (a lifting part: the lattice wrench
          plus the viscous wrench; a pod: its drag wrench; design 19.36), `a` the place and `e`
          the unit axis of the joint.
        - The buoyancy: `(r - a) x (R^T (0, 0, -rho g V)) . e` of each loft on a carried frame
          (`fossen2011` Eq. 4.4, 4.5), at the attitude of the state before the step (that of the
          weight of the step). With a free surface `V` and `r` are those of the loft below the
          calm plane at the pose before the step (`StepTable.wet_lofts`, design 5.4).
        - The weight: `(r - a) x (R^T (0, 0, m g)) . e` of each point mass on a carried frame
          (Eq. 4.3, 4.5).
        - The inertia: `(r - a) x (-m A) . e`, with `A` the acceleration of the mass in fixed
          axes from the change of its velocity over the step: `V = R (v + w x r + u)` with `u`
          its velocity against the body; `A = R_n^T (V_{n+1} - V_n) / dt`, turned back to the
          body axes of the attitude before the step (the writer's call: the design does not
          say which attitude; with no rotation rate the two are the same). `V_n` is made from
          the state before the step (its velocities, its attitude, the places of the masses
          and their velocity against the body over the step before, which is zero at the first
          step: the things start at rest). A kick changes `V_n`.

        `joint` is a joint of the craft (`craft.thing(name)`), an equal joint, or the joint as
        the craft file writes it (`Craft.own`: a craft in other axes). A flap (a flap has no
        joint load in this design, 19.34) or another object that is not a joint of the craft:
        `UnknownKeys`."""
        step = self._made("joint loads")
        table = step.table
        own: Joint | None = None
        if isinstance(joint, Joint):
            try:
                own = table.craft.own(joint)
            except UnknownKeys:
                own = None
        if own is None:
            reason = (
                "; a flap or a moving panel has no joint load in this design (19.34): ask "
                "`flap_load_of`"
                if getattr(joint, "angle", None) in table.flaps else ""
            )
            joints = (
                f"the joints are {', '.join(j.name for j in table.joint_things)}"
                if table.joint_things else "the craft has no joint"
            )
            raise UnknownKeys(
                f"outputs: joint_load_of takes a joint of the craft; not "
                f"{getattr(joint, 'name', joint)!r}{reason}; {joints}",
                data={"keys": [str(getattr(joint, "name", joint))]},
            )
        (place_of,) = table.joints[own.angle]
        rotation, position = step.poses[place_of.frame]
        place = rotation @ place_of.place_m + position
        axis = rotation @ place_of.axis
        wrench = step.part_wrench[place_of.parts]
        if step.viscous is not None:
            wrench = wrench + step.viscous[place_of.parts]
        if step.pod_wrench is not None:
            wrench = np.concatenate((wrench, step.pod_wrench[place_of.pods]))
        flow = Wrench._made(wrench[:, :3], wrench[:, 3:], ORIGIN)._moved(place)
        flow_nm = float((flow.moment_nm @ axis).sum())
        g = statics.G_MS2
        buoyancy_nm = sum(
            (float(Wrench._at(-table.density_kgm3 * g * float(step.loft_volumes[i]) * step.down,
                              step.loft_places[i], place).moment_nm @ axis)
             for i in place_of.lofts),
            0.0,
        )
        weight_nm = sum(
            (float(Wrench._at(table.point_masses[i].value * g * step.down,
                              step.mass_places[i], place).moment_nm @ axis)
             for i in place_of.masses),
            0.0,
        )
        inertia_nm = sum(
            (float(Wrench._at(-table.point_masses[i].value * step.mass_accel[i],
                              step.mass_places[i], place).moment_nm @ axis)
             for i in place_of.masses),
            0.0,
        )
        return JointLoad(
            flow_nm, buoyancy_nm, weight_nm, inertia_nm,
            flow_nm + buoyancy_nm + weight_nm + inertia_nm,
        )

    def flap_load_of(self, flap: Flap | MovingPanel) -> FlapLoad:
        """The `FlapLoad` of the flap or the moving panel `flap` over the step: the moment of
        the water about its hinge axis (the pivot line of a panel), from the section tables, and
        the check value of the lattice (`FlapLoad`). For a panel `section_nm` is None (it has no
        hinge table; SiFly design F10, stated limit L14) and `lattice_nm` is the moment of all
        its rings about its pivot line.

        `flap` is a flap or a panel of the craft (`craft.thing(name)`), an equal one, or the one
        that the craft file writes (`Craft.own`: a craft in other axes). A joint, a propeller, a
        flap or a panel of another craft and a craft with no flap and no panel: `UnknownKeys`,
        with the flaps and the panels of the craft in the text."""
        step = self._made("flap loads")
        table = step.table
        own: Flap | MovingPanel | None = None
        if isinstance(flap, Flap | MovingPanel):
            try:
                found = table.craft.own(flap)
            except UnknownKeys:
                found = None
            own = (found if isinstance(found, Flap | MovingPanel) and found in table.flap_things
                   else None)
        if own is None:
            names = [f.name for f in table.flap_things if isinstance(f, Flap)]
            panels = [f.name for f in table.flap_things if isinstance(f, MovingPanel)]
            flaps = f"the flaps are {', '.join(names)}" if names else "the craft has no flap"
            if panels:
                flaps += f"; the panels are {', '.join(panels)}"
            raise UnknownKeys(
                f"outputs: flap_load_of takes a flap of the craft or a moving panel; not "
                f"{getattr(flap, 'name', flap)!r}; {flaps}",
                data={"keys": [str(getattr(flap, "name", flap))]},
            )
        index = table.flap_things.index(own)
        lattice = step.flap_lattice_nm
        if lattice is None:
            raise MissingKeys(
                "outputs: flap_load_of: the step holds no lattice value of the flaps (the engine "
                "is not an engine of the simulator)",
                data={"keys": [own.name]},
            )
        section = step.flap_section_nm
        # A panel row of `flap_section_nm` holds 0.0 (`solver.hinge.flap_section_moments`): a
        # panel has no section value, so it gives None, never that 0.0.
        return FlapLoad(
            section_nm=(None if section is None or isinstance(own, MovingPanel)
                        else float(section[index])),
            lattice_nm=float(lattice[index]),
        )


def _held(held: Sequence[Quantity]) -> tuple[Quantity, ...]:
    """The held quantities in the order of `nu`. A quantity given two times is taken one time.
    `held` is read one time (a generator is accepted)."""
    held = tuple(held)
    wrong = [str(h) for h in held if h not in VELOCITIES]
    if wrong:
        raise UnknownKeys(
            f"state: held takes body velocities only ({', '.join(str(h) for h in VELOCITIES)}); "
            f"not: {', '.join(wrong)}",
            data={"keys": wrong},
        )
    return tuple(h for h in VELOCITIES if h in held)


def make_state(trim: Trim, held: Sequence[Quantity], sensors: SuiteState | None = None,
               hulls: FlightHulls | None = None) -> State:
    """The state at `trim`: the body at the origin of NED with roll 0, the pitch of the trim and
    yaw 0 (with `free_surface` not `"none"` the body origin is at NED z = -height, the pinned
    height of the trim: free-surface design 6; with `"none"` the height has no effect and the
    origin stays at 0); `nu` and the joint and flap angles of the trim; joint and flap rates 0;
    the propeller speeds of the trim (`Trim.speeds`; 0 for a propeller that the trim does not
    have; design 19.36: a start at 0 would give a jump of the whole thrust); a copy of the
    settled flow state; `p = M nu`; `K` and `Ma` measured. Its `made_by` is that of the trim
    with the actuation id of the craft of the trim. `sensors`: the sensor state of the flight
    (None: no sensor). `hulls`: the hulls that the flight can put in the water; the state then has
    the id of the hull layer too. The caller checked the ids of the trim."""
    held_in_order = _held(held)
    problem = problem_of(trim)
    context = context_of(problem)
    craft = context.craft
    angles: dict[Signal, float] = {}
    rates: dict[Signal, float] = {}
    speeds: dict[Signal, float] = {}
    for thing in craft.things():
        if isinstance(thing, Propeller):
            speeds[thing.speed] = float(trim.speeds.get(thing.speed, 0.0))
        else:
            angles[thing.angle] = trim.angles[thing.angle]
            rates[thing.rate] = 0.0
    made_by = {**trim.made_by, "actuation": craft.ids.actuation}
    if hulls is not None:
        made_by["hull"] = craft.ids.hull
    state = State(
        context=context, table=StepTable(context), made_by=made_by, held=held_in_order,
        nu=np.array(trim.nu, dtype=np.float64),
        attitude=body.quaternion(0.0, trim[flight.pitch]), angles=angles, rates=rates,
        speeds=speeds, flow=context.engine.copy_state(flow_state_of(trim)), momentum=None,
    )
    if state._table.surface:
        state._position[2] = -float(trim[flight.height])
    state._sensors, state._hulls = sensors, hulls
    measure_inertia(state)
    return state


def rest_state(context: TrimContext, made_by: Mapping[str, str], height_m: float,
               pitch_rad: float, sensors: SuiteState | None, hulls: FlightHulls | None) -> State:
    """The state of a craft at rest (`Simulator.rest_state`): the body at the origin of NED at
    `height_m` and `pitch_rad`, roll and yaw 0; each velocity, angle, rate and propeller speed 0;
    the straight wake (`sim.low_speed`)."""
    angles: dict[Signal, float] = {}
    speeds: dict[Signal, float] = {}
    for thing in context.craft.things():
        if isinstance(thing, Propeller):
            speeds[thing.speed] = 0.0
        else:
            angles[thing.angle] = 0.0
    rates = {thing.rate: 0.0 for thing in context.craft.things()
             if not isinstance(thing, Propeller)}
    state = State(context=context, table=StepTable(context), made_by=made_by, held=(),
                  nu=np.zeros(6), attitude=body.quaternion(0.0, pitch_rad), angles=angles,
                  rates=rates, speeds=speeds, flow=None, momentum=None)
    state._straight = True
    state._position[2] = -height_m
    state._sensors, state._hulls = sensors, hulls
    measure_inertia(state)
    return state


def _next_is_straight(state: State) -> bool:
    """True when the forward speed of `state` asks for the straight wake in the next step."""
    return straight_wake(float(state._nu[0]), state._context.straight_wake_below_ms,
                         state._straight)


def air_refusal(state: State, start: StartAir) -> str | None:
    """Why `advance` cannot start the air of `start` in the next step of `state`, or None. It writes
    nothing. The order of the causes: the setting, the unit, a fault, the straight wake, no step
    made, air. The step in which the wake of a march starts again is refused as one with the
    straight wake: the rule has no loads of the step before it."""
    rule, air = state._context.air, state._air
    if rule is None or air is None:
        return 'ventilation is off: build with hs.Solve(ventilation="on")'
    if state._faulted is not None and start.unit in rule.names:
        return "the state has a fault: make a new state"
    return rule.refusal(air, start, state._straight or _next_is_straight(state))


def _wake_model(state: State) -> bool:
    """True when the next step has the straight wake (`sim.low_speed`). At the change to the wake
    of a march the state gets its flow state (`march_start`) and `K` and `Ma` are measured there.
    With no finite start the state keeps the straight wake, and its step gives the fault."""
    context = state._context
    straight = _next_is_straight(state)
    if state._straight and not straight:
        angles = {s: v for s, v in state._angles.items() if s in state._wired}
        flow = march_start(context.engine, state._nu, angles, state._pose())
        if flow is None:
            return True
        state._flow, state._straight = flow, False
        measure_inertia(state)
    elif straight and not state._straight:
        state._flow, state._straight = None, True
    return straight


def measure_inertia(state: State) -> None:
    """`K` and `Ma` again, at the present `nu`, joint and flap angles and flow state of `state`
    (module docstring), at the pose of the state (`State._pose`). The state does not change but
    for the two matrices. A faulted state is
    refused (`InvalidDefinition`) and no flow step is made. A linear velocity of size zero is
    refused (`InvalidDefinition`) before a flow step: the step `d` is then zero; the state keeps its
    matrices. A state with the straight wake (`sim.low_speed`) has no flow state: the measurement is
    at the speed `Solve.straight_wake_below_ms` straight ahead, from the flow state of
    `march_start` there. A flow step with a fault gives `TrimFailed` with the column, the flow
    step (0 or 1, from 0), the texts of the health lines of that step (`data["health"]`) and the
    document of the worst line of each condition (`data["health_lines"]`, design 19.46, change
    14, ruling H17: one document for each text): the class name comes from the trim, and the
    measurement uses it for a fault of its flow."""
    if state._faulted is not None:
        fault = state._faulted.text
        raise InvalidDefinition(
            f"measure_inertia: this state has a fault ({fault}); make a new state",
            data={"fault": fault},
        )
    context, engine = state._context, state._context.engine
    limit = context.straight_wake_below_ms
    own, own_flow = state._nu, state._flow
    angles = {s: v for s, v in state._angles.items() if s in state._wired}
    if state._straight and limit is not None:
        own = np.array([limit, 0.0, 0.0, 0.0, 0.0, 0.0])
        own_flow = march_start(engine, own, angles, state._pose())
        if own_flow is None:
            raise TrimFailed(
                f"measure_inertia: the flow at {limit} m/s straight ahead is not finite",
                data={"speed_ms": limit})
    if not np.any(own[:3] != 0.0):
        raise InvalidDefinition(
            "measure_inertia: the linear velocity of the state is zero; the measurement needs a "
            "speed that is not zero (its step is U tan(0.1 deg))",
            data={"nu": state._nu.tolist()},
        )
    steps = velocity_steps(own, context.span_m)
    pose = state._pose()
    k_matrix = np.zeros((6, 6))
    ma_matrix = np.zeros((6, 6))
    for j, column in enumerate(VELOCITIES):
        wrench: list[list[NDArray[np.float64]]] = []
        for sign in (1.0, -1.0):
            nu = own.copy()
            nu[j] += sign * steps[j]
            flow = engine.copy_state(own_flow)
            made: list[NDArray[np.float64]] = []
            for count in (0, 1):
                out = engine.step(flow, nu, angles, Calm(pose))
                if out.part_wrench is None:
                    found = texts(out.health_lines, steps=False)
                    raise TrimFailed(
                        f"measure_inertia: flow step {count} of the {sign:+.0f} step of {column} "
                        f"has a fault; health: {'; '.join(found) or 'none'}",
                        data={"column": str(column), "sign": sign, "health": list(found),
                              "health_lines": [line.document()
                                               for line in worst_lines(out.health_lines)]},
                    )
                made.append(np.asarray(out.part_wrench, dtype=np.float64).sum(axis=0))
            wrench.append(made)
        plus, minus = wrench
        scale = context.dt_s / (2.0 * steps[j])
        k_matrix[:, j] = -(plus[0] - minus[0]) * scale
        ma_matrix[:, j] = -((plus[0] - minus[0]) - (plus[1] - minus[1])) * scale
    state._k, state._ma = _matrix(k_matrix), _matrix(ma_matrix)
    found = terms_of(context, own, state._angles, state._speeds, pose=pose).appendages
    if found is not None:
        state._pods = found.pod_added.sum(axis=0)


# One step


def body_step(
    *,
    mass: NDArray[np.float64],
    inertia: NDArray[np.float64],
    momentum_before: NDArray[np.float64],
    relative_now: NDArray[np.float64],
    nu: NDArray[np.float64],
    accel_before: NDArray[np.float64],
    wrench: NDArray[np.float64],
    held: Sequence[int],
    dt_s: float,
    wet: bool = False,
) -> body.BodyStep | None:
    """The second half of a step (design 19.34, additions 3 and 4): the body update of the held
    wrench `wrench` (the lattice, the terms of design 19.36 when there is a record: the section
    drag, the junction drag, the pod drag and the thrust of the propellers; the weight, the
    buoyancy and the wrench from outside) with the matrices `mass` (`M`) and `inertia` (`K`)
    and the step length `dt_s` (`body.body_update`, scheme C; `body.middle_update` for a step with a
    `wet` hull). None when the matrix cannot be
    solved or a value of the result is not finite."""
    try:
        out = (body.middle_update if wet else body.body_update)(
            mass=mass, inertia=inertia, momentum_before=momentum_before,
            relative_now=relative_now, nu=nu, accel_before=accel_before, wrench=wrench,
            held=held, dt_s=dt_s,
        )
    except np.linalg.LinAlgError:
        return None
    if not (np.all(np.isfinite(out.nu)) and np.all(np.isfinite(out.held_wrench))):
        return None
    return out


def _check_command(table: StepTable, command: Command) -> None:
    """A command must have a value for each control of the craft and no other control."""
    missing = [str(c) for c in table.controls if c not in command.values]
    if missing:
        raise MissingKeys(
            f"advance: the command has no value for {', '.join(missing)}; a command has a value "
            "for each control (make it with sim.command(trim))",
            data={"keys": missing},
        )
    extra = [str(c) for c in command.values if c not in table.controls]
    if extra:
        raise UnknownKeys(
            f"advance: the command has {', '.join(extra)}, not a control of the craft; the "
            f"controls are {', '.join(str(c) for c in table.controls)}",
            data={"keys": extra},
        )


def _command_line(command: Command) -> HealthLine | None:
    """The health line of the command values that are not finite (`COMMAND_NOT_FINITE_KIND`, a
    run line), or None (design 19.34, "A fault": the command is checked before the flow step)."""
    bad = [(control, value) for control, value in command.values.items()
           if not math.isfinite(value)]
    if not bad:
        return None
    return COMMAND_NOT_FINITE_KIND.line(
        f"the command value {', '.join(f'{c} = {v!r}' for c, v in bad)} is not finite; no step "
        "is made and the state does not change",
        subject=tuple(str(control) for control, _ in bad),
    )


def _outside(
    outside: Mapping[Quantity, float] | None,
) -> tuple[NDArray[np.float64], HealthLine | None]:
    """The wrench from outside (6,) in the order of `hs.rows`, and a health line
    (`OUTSIDE_NOT_FINITE_KIND`, a run line) when a value is not finite. A key that is not a row:
    `UnknownKeys`; a value that is not a real number: `InvalidDefinition`."""
    push = np.zeros(6)
    if outside is None:
        return push, None
    if not isinstance(outside, Mapping):
        raise InvalidDefinition(
            f"advance: outside is {type(outside).__name__}; give a mapping by the rows of "
            "hs.rows, or None",
            data={"type": type(outside).__name__},
        )
    unknown = [str(key) for key in outside if key not in ROW_ORDER]
    if unknown:
        raise UnknownKeys(
            f"advance: outside takes the rows of hs.rows ({', '.join(map(str, ROW_ORDER))}); "
            f"not: {', '.join(unknown)}",
            data={"keys": unknown},
        )
    for row, value in outside.items():
        if not is_real(value):
            raise InvalidDefinition(
                f"advance: the outside value of {row} is {value!r}; give a real number in N or "
                "N m",
                data={"keys": [str(row)]},
            )
        push[ROW_ORDER.index(row)] = float(value)
    bad = [(row, value) for row, value in outside.items() if not math.isfinite(value)]
    if bad:
        return push, OUTSIDE_NOT_FINITE_KIND.line(
            f"the outside value {', '.join(f'{r} = {v!r}' for r, v in bad)} is not finite; no "
            "step is made and the state does not change",
            subject=tuple(str(row) for row, _ in bad),
        )
    return push, None


def speed_line(speed_ms: float, speed_range_ms: tuple[float, float]) -> HealthLine | None:
    """The health line (`SPEED_OUTSIDE_RANGE_KIND`, a run line; `advance` makes it a line of its
    step) when `speed_ms` is below the low end or above the high end of `speed_range_ms`
    (`Solve.speed_range_ms`), or None. The two ends are in the range. Its number: the distance
    of the speed past the end that it passes, in m/s.

    Section 6, rule 13 (ruling of Denis, 2026-11-27): the mesh gates checked the step ratio
    `U dt / trailing ring chord` of the lattice (`gates.step_ratio`) for this range only. The
    line says that and nothing more: it is not a physical limit. The step is made as before.
    The low end of the range also gives the size of the wake buffer of the GPU engine
    (`solver/device/wake.py`): below it the buffer can fill, and the engine then gives its own
    line (`wake buffer full`).
    Only `advance` gives this line. `captive`, `prescribed` and the trim do not: there the user
    sets the speed, and a line there would change the health of the stored results of runs that
    stop or go astern."""
    low, high = speed_range_ms
    if low <= speed_ms <= high:
        return None
    return SPEED_OUTSIDE_RANGE_KIND.line(
        f"the speed {speed_ms:.4g} m/s is {SPEED_RANGE_TEXT} "
        f"({low:g} to {high:g} m/s); the mesh gates checked the step ratio of the lattice "
        "(U dt / trailing ring chord) for this range only",
        number=low - speed_ms if speed_ms < low else speed_ms - high,
    )


_ZERO_WRENCH: Mapping[Quantity, float] = MappingProxyType(dict.fromkeys(ROW_ORDER, 0.0))


def _no_step(state: State, health_lines: tuple[HealthLine, ...], flow_step_s: float = 0.0,
             sea: SeaStepRecord | None = None) -> Outputs:
    """The `Outputs` of a call that makes no step: the values of the state as it is, at the step
    `State._steps` (the step that the call did not make). `health_lines`: the lines of the call,
    the lines of the step already at that step (`at_step`) and the build notes. `sea`: the
    record of the sea step of a step with a fault (None with no sea step)."""
    return Outputs(
        time_s=state._time_s,
        step=state._steps,
        held_wrench=_ZERO_WRENCH,
        mass_rigid=_matrix(state._table.mass_matrix(state._places)),
        mass_added=state.mass_added,
        health_lines=health_lines,
        flow_step_s=flow_step_s,
        stepped=False,
        made_by=state._made_by,
        sea=sea,
        _values=MappingProxyType(state._values()),
        _accel=_read_only(state._accel),
        _step=None,
    )


def _stopped_by_error(at: int) -> HealthLine:
    """The fault of a state whose flow made the step `at` and whose body did not."""
    (line,) = at_step([STEP_STOPPED_BY_ERROR_KIND.line(
        "an error stopped the step after the flow step started; the flow state is one step ahead "
        "of the body; make a new state")], at)
    return line


def advance(
    state: State,
    command: Command,
    outside: Mapping[Quantity, float] | None,
    notes: tuple[HealthLine, ...],
    sea: Sea | None = None,
    fit: SeaFit | None = None,
    start_air: StartAir | None = None,
    slopes: Sequence[Joint | Flap] = (),
) -> Outputs:
    """One step of `state` with `command` held and the wrench `outside` (module docstring, "One
    step"). `notes`: the build notes of the simulator that each `Outputs` gets as they are. The
    caller checked that the state and the command are of its simulator. `sea`: the sea of the
    step, or None (calm water); with a sea, `fit` is the fit of the plane of the simulator
    (`Simulator._sea_fit`; module docstring, "A step in a sea"). The caller checked the sea (its
    type and its count of components). `start_air`: the air that the user starts in the step, or
    None; the caller checked it (`air_refusal`). A call that makes no step starts no air. `slopes`:
    the joints and the flaps of the craft whose load slopes `Outputs.load_slopes` gives.

    Errors of the user raise before anything is written: a command with a missing control
    (`MissingKeys`) or a control that is not of the craft, a key of `outside` that is not a row
    (`UnknownKeys`), a value of `outside` that is not a real number (`InvalidDefinition`). A
    command value is never refused for its size: a command outside its limits
    (of any size) is limited with a health line (`actuator_step`). A speed outside the speed
    range of the solve gives a health line and the step is made (`speed_line`).

    No step (`Outputs.stepped` False), the state as before (design 19.34, "A fault"; section 6,
    rule 13):

    - a value of `outside` or of the command that is not finite: its health line (a fault kind);
      the state is not faulted, and the next call with finite values makes a step;
    - a state with a fault: the record of its fault again, at the step of the fault;
    - a fault of the flow step (the seam gives no wrench): the state keeps its values and is
      marked as faulted with the line (`FLOW_FAULT_KIND`); the engine lines of the step are
      lines of their own beside it;
    - a body update that is not finite: the state is marked as faulted with the line
      (`BODY_UPDATE_NOT_FINITE_KIND` or `WRENCH_NOT_FINITE_KIND`); its flow state has made the
      step, so the flow is one step ahead of the body.

    An error in the host work between `start` and `finish` of the engine (module docstring,
    item 4; not an error of the user; also a `KeyboardInterrupt` in that time) ends the pending
    step with `finish` and is raised again. An error in the step of the wet flow of a ventilated
    step (`sim.ventilation`), after `finish`, is raised again too. When the flow step is done, the
    flow state is one step ahead of the body: the state is marked as faulted with a line
    (`STEP_STOPPED_BY_ERROR_KIND`). When the flow step had a fault, it did not write the flow
    state: the state stays as before, with no fault.

    Each line of the call is a line of the step `state.steps` before the call (`Outputs.step`,
    from 0; `health.at_step`); the build notes `notes` come after them as they are.
    """
    table = state._table
    _check_command(table, command)
    push, bad = _outside(outside)
    bad_command = _command_line(command)
    if state._faulted is not None:
        return _no_step(state, (state._faulted, *notes))
    at = state._steps  # the step of this call (from 0): `Outputs.step` and each line of the step
    if bad is not None or bad_command is not None:
        return _no_step(state, (
            *at_step([line for line in (bad_command, bad) if line is not None], at), *notes))
    dt = table.dt_s
    number = at + 1
    speed = speed_line(math.hypot(*state._nu[:3].tolist()), table.speed_range_ms)
    out_of_range = () if speed is None else (speed,)
    act = actuator_step(table.craft, command, state._angles, state._speeds, dt)
    angles = act.angles
    # The first half of the flow step (module docstring, item 4): `start`, then the host work
    # that does not use the flow output while the GPU runs, then `finish`.
    engine = state._context.engine
    wired = {signal: value for signal, value in angles.items() if signal in table.wired}
    straight = _wake_model(state)
    pending = None  # stays None with the straight wake: its solve is after the host work
    # The ventilation of the step, from the loads of the last step (`sim.ventilation`).
    air: AirInput | None = None
    air_lines: tuple[HealthLine, ...] = ()
    air_state, wet_flow = state._air, state._wet_flow
    can_ventilate = state._context.air is not None and not straight
    if straight and air_state is not None and state._context.air is not None:
        air_state, air_lines = state._context.air.stop(air_state)
    loss, loss_state = state._context.loss, state._loss
    if straight and loss is not None:
        loss_state = loss.start()
    sea_step: SeaStep | None = None
    if sea is None:
        began = time.perf_counter()
        pose = state._pose()  # the pose before the update (free-surface design 5.1)
        if not straight:
            if air_state is not None and state._context.air is not None and pose is not None:
                air_state, air, air_lines = state._context.air.step(
                    air_state, state._nu, wired, pose, None, start_air)
                if air is not None and wet_flow is None:
                    wet_flow = engine.copy_state(state._flow)
            given = air
            if loss is not None and loss_state is not None:
                loss_state, given = loss.step(loss_state, air)
            pending = engine.start(state._flow, state._nu, wired, Calm(pose), air=given)
    else:
        # One sea step (module docstring, "A step in a sea"): the frame at the start of the
        # step and the time `n dt`, as `march_frames` of a march. The fit is host work before
        # the flow step: it is not in `flow_step_s`.
        if fit is None:
            raise ValueError("advance: a step in a sea needs the fit of the plane (a fault of "
                             "the code, not of the input)")
        frame = SeaFrame(state._position.copy(), body.rotation(state._attitude), state._time_s)
        sea_step = sea_steps(sea, (frame,), fit.points, fit.weights, fit.surface)[0]
        # Ruling C1: the plane of the sea step is the pose of the host loads; with "none" no
        # plane. The engine gets the sea step itself: its wrapper gives the plane as the pose
        # for each `free_surface` value (design 19.45, change 7; with "none" the solver only
        # compares it with the plane of the sea step: no value of the flow reads it).
        pose = sea_step.plane if table.surface else None
        began = time.perf_counter()
        if not straight:
            if air_state is not None and state._context.air is not None and pose is not None:
                air_state, air, air_lines = state._context.air.step(
                    air_state, state._nu, wired, pose, sea_step, start_air)
                if air is not None and wet_flow is None:
                    wet_flow = engine.copy_state(state._flow)
            given = air
            if loss is not None and loss_state is not None:
                loss_state, given = loss.step(loss_state, air)
            pending = engine.start(state._flow, state._nu, wired, sea_step, air=given)
    flow_s = time.perf_counter() - began
    sea_out: SeaStepRecord | None = None
    sea_line: HealthLine | None = None
    hull_step: HullStep | None = None
    try:
        poses = table.poses(angles)
        places = table.mass_places(poses)
        loads = table.mass_loads(places)
        mass = body.mass_matrix_of(table.inertia_cg, loads)
        relative = body.relative_momentum_of(loads[1:], table.mass_loads(state._places)[1:], dt)
        roll, pitch = body.roll_pitch(state._attitude)
        # The buoyancy at the pose before the update, as the weight (free-surface design 5.4:
        # the loft below the calm plane, in a sea below the plane of the sea step, ruling C1;
        # host work while the engine runs).
        loft_volumes, loft_places = table.wet_lofts(poses, pose)
        still = (
            statics.weight_wrench(loads, roll, pitch)
            + table.buoyancy(loft_volumes, loft_places, roll, pitch)
            + push
        )
        # The junction, pod and propeller terms at `nu_n` and the angles and propeller speeds
        # of the step (after the actuator step: module docstring, item 4). The poses of the step
        # serve the terms too (the same `motion_arrays` at the same angles).
        terms = None
        if table.terms:
            terms = (terms_of(state._context, state._nu, angles, act.speeds, poses, pose=pose)
                     if sea_step is None
                     else terms_of(state._context, state._nu, angles, act.speeds, poses,
                                   pose=pose, sea=sea_step))
        if state._hulls is not None:
            hull_step = state._hulls.step(state._position, state._attitude, state._nu, dt,
                                          state._time_s, sea, state._hull_step)
        if sea_step is not None:
            # The record of the sea step (ruling C7: the function of `Result.sea`) and, with a
            # free surface, the count of the fit points above the sea (ruling C6).
            record = sea_record((sea_step,))
            sea_out = SeaStepRecord(float(record.height_m[0]), float(record.plane_miss_m[0]))
            if table.surface:
                found = cast(SeaFit, fit)  # not None: the sea branch above raises before
                count = above_counts((sea_step,), found.points, found.foil)[0]
                if count:
                    text = POINT_ABOVE_SEA_AIR_STEP if can_ventilate else POINT_ABOVE_SEA_STEP
                    sea_line = POINTS_ABOVE_SEA_KIND.line(
                        text.format(count=count), number=float(count))
    except BaseException:
        # The engine must not stay with a pending step (also after a KeyboardInterrupt). A flow
        # step that is done is one step ahead of the body: the state gets a fault. A flow step
        # with a fault did not write the flow state: flow and body agree, and the state stays.
        if pending is not None and engine.finish(pending).part_wrench is not None:
            state._faulted = _stopped_by_error(at)
        raise
    began = time.perf_counter()
    flow = (engine.finish(pending) if pending is not None else
            straight_step(engine, state._context.layout, state._nu, wired, pose))
    if can_ventilate:
        flow = flow._replace(health_lines=surface_lines(flow.health_lines))
    slope_flow: SlopeFlow | None = None
    if (flow.part_wrench is not None and pending is not None
            and any(isinstance(thing, Joint) for thing in slopes)):
        slope_flow = engine.slope_flow()  # before the wet step, which uses the same arrays
    wet_step: EngineStep | None = None
    if air is None:
        wet_flow = None
    elif flow.part_wrench is not None:
        # The wet flow makes the same step with no air. After a fault it starts again from the
        # ventilated flow of the next step.
        try:
            wet_step = engine.step(wet_flow, state._nu, wired,
                                   Calm(pose) if sea_step is None else sea_step)
        except BaseException:
            # The flow has made the step and the body has not (also after a KeyboardInterrupt).
            state._faulted = _stopped_by_error(at)
            raise
        if wet_step.part_wrench is None:
            air_lines = (*air_lines, wet_fault_line(wet_step.health_lines))
            wet_flow = wet_step = None
    flow_s += time.perf_counter() - began
    if flow.part_wrench is None:
        # The engine lines of the step are lines of their own beside the fault line (design
        # 19.46, change 6).
        (fault,) = at_step([FLOW_FAULT_KIND.line(
            "the flow step has a fault; the state keeps the values that it had before the step; "
            "make a new state")], at)
        state._faulted = fault
        return _no_step(
            state, (*at_step((*act.health_lines, *flow.health_lines, *air_lines, *out_of_range),
                             at), fault, *notes),
            flow_s, sea_out)
    part_wrench = np.asarray(flow.part_wrench, dtype=np.float64)
    flow_wrench = part_wrench.sum(axis=0)
    viscous = strip_drag = flap_section_nm = None
    pod_wrench: NDArray[np.float64] | None = None
    table_lines: tuple[HealthLine, ...] = ()
    if terms is not None:
        # Design 19.36, "Where the terms enter": the section drag of the engine step, then the
        # terms of `terms_of` above.
        if flow.drag is not None:
            at_wet, limits, loss_lines = flow.drag, None, ()
            if loss is not None and loss_state is not None and pose is not None and not straight:
                loss_state, flow, at_wet, limits, loss_lines = loss.loaded(
                    loss_state, flow, wired, pose)
            assert flow.drag is not None  # for the type checker: `loaded` keeps it
            drag_wrench = np.asarray(flow.drag.part_wrench, dtype=np.float64)
            flow_wrench = flow_wrench + drag_wrench.sum(axis=0)
            strip_drag = np.asarray(flow.drag.strip_drag_n, dtype=np.float64)
            viscous = drag_wrench.copy()
            table_lines = state._context.drag_lines(
                flow.drag, angles, flow.lift_incidence, flow.lift_stall)
            flap_section_nm, hinge_lines = state._context.flap_section(at_wet, angles,
                                                                       flow.strip_wet)
            table_lines = (*table_lines, *hinge_lines, *loss_lines)
            if state._context.cavitation is not None and pose is not None:
                check = state._context.cavitation
                if limits is None:
                    limits = check.limits(flow.drag, angles, pose)
                table_lines = (*table_lines, *check.lines(limits, flow.strip_wet, air,
                                                          loses=loss is not None))
        flow_wrench = terms.add_to(flow_wrench)
        if terms.appendages is not None and viscous is not None:
            np.add.at(viscous, table.junction_parts, terms.appendages.junction_wrench)
            if terms.struts is not None:  # the strut drag at the waterline (design 5.6)
                np.add.at(viscous, table.waterline_parts, terms.struts.wrench)
        strut_lines = () if terms.struts is None else terms.struts.health_lines
        table_lines = (*table_lines, *strut_lines, *terms.health_lines)
    if sea_line is not None:
        table_lines = (*table_lines, sea_line)
    # The lines of the step: those of the actuators, of the engine, of the section tables, the
    # hinge, the struts, the propellers, the sea and the speed, at the step `at`.
    if state._hulls is not None and hull_step is not None and hull_step.wet:
        table_lines = (*table_lines, *state._hulls.lines(hull_step))
    found = (*act.health_lines, *flow.health_lines, *air_lines, *table_lines, *out_of_range)
    step_lines = at_step(found, at) if found else ()
    wrench = flow_wrench + still
    inertia = state._k.matrix
    if straight:
        # The load has no force from an acceleration, and `body_update` adds `inertia` times the
        # last acceleration to the wrench: that part goes out here, as for the hulls below.
        inertia = state._ma.matrix
        wrench = wrench - inertia @ state._accel
    wet = hull_step is not None and hull_step.wet
    if hull_step is not None and wet:
        # The load of the hulls is `wrench - added @ a`. `body_update` multiplies `inertia` by
        # the last acceleration too, so that part goes out of the wrench here.
        inertia = inertia + hull_step.added
        wrench = wrench + hull_step.wrench - hull_step.added @ state._accel
    pods = None if terms is None else terms.appendages
    pod_added, pod_push = np.zeros((6, 6)), np.zeros((0, 6))
    if pods is not None:
        # The added mass of the pods, as the hulls: its force `-added @ (a - dw/dt)` is not in the
        # wrench of the terms, with `w` the water at the pod in body axes.
        pod_added = pods.pod_added.sum(axis=0)
        inertia = inertia + pod_added
        wrench = wrench - pod_added @ state._accel
        was = pods.pod_water if state._pod_water is None else state._pod_water
        pod_push = np.einsum("pij,pj->pi", pods.pod_added[:, :, :3], pods.pod_water - was) / dt
        wrench = wrench + pod_push.sum(axis=0)
    step = body_step(
        mass=mass, inertia=inertia, momentum_before=state._momentum,
        relative_now=relative, nu=state._nu, accel_before=state._accel, wrench=wrench,
        held=state._held_index, dt_s=dt, wet=wet,
    )
    if step is None:
        if np.all(np.isfinite(wrench)):
            kind, cause = BODY_UPDATE_NOT_FINITE_KIND, (
                "the body update is not finite with a finite flow wrench (a matrix that cannot "
                "be solved)")
        else:
            kind, cause = WRENCH_NOT_FINITE_KIND, "the wrench of the step is not finite"
        (fault,) = at_step([kind.line(
            f"{cause}; the flow state is one step ahead of the body; make a new state")], at)
        state._faulted = fault
        return _no_step(state, (*step_lines, fault, *notes), flow_s, sea_out)
    nu = step.nu
    attitude, position = body.pose_step(
        state._attitude, state._position, 0.5 * (state._nu + nu) if wet else nu, dt)
    rotation = body.rotation(attitude)
    mass_speeds = (places - state._places) / dt
    mass_accel = np.zeros_like(places)
    if len(places):
        before = body.rotation(state._attitude)
        old, new = state._nu, nu
        v_before = (old[:3] + cross(old[3:], state._places) + state._mass_speeds) @ before.T
        v_after = (new[:3] + cross(new[3:], places) + mass_speeds) @ rotation.T
        mass_accel = (v_after - v_before) / dt @ before
    state._position = position
    state._nu, state._attitude, state._accel = nu, attitude, step.accel
    state._angles, state._rates, state._speeds = dict(angles), dict(act.rates), dict(act.speeds)
    state._places, state._mass_speeds = places, mass_speeds
    state._momentum = mass @ nu + relative
    state._time_s = number * dt
    state._steps = number
    state._hull_step = hull_step
    if pods is not None:
        state._pods, state._pod_water = pod_added, pods.pod_water
        pod_wrench = pods.pod_wrench + pod_push - pods.pod_added @ step.accel
    if air_state is not None and not straight:
        air_state = replace(air_state, last=flow, wet=wet_step)
    state._air, state._wet_flow, state._loss = air_state, wet_flow, loss_state
    return Outputs(
        time_s=state._time_s,
        step=at,
        held_wrench=MappingProxyType(dict(zip(ROW_ORDER, map(float, step.held_wrench),
                                              strict=True))),
        mass_rigid=_matrix(mass),
        mass_added=state.mass_added,
        health_lines=(*step_lines, *notes),
        flow_step_s=flow_s,
        stepped=True,
        made_by=state._made_by,
        sea=sea_out,
        hulls=(_NO_HULLS if state._hulls is None or hull_step is None
               else state._hulls.contacts(hull_step, step.accel)),
        load_slopes=(_NO_SLOPES if not slopes else MappingProxyType(
            _slopes_of(slopes, table, state._context, slope_flow, flow, poses, places))),
        _air=(None if air_state is None or state._context.air is None
              else (state._context.air, air_state)),
        _values=MappingProxyType(state._values()),
        _accel=_read_only(step.accel),
        _step=_StepLoads(
            table, part_wrench, np.asarray(flow.strip_force_n, dtype=np.float64), poses,
            statics.attitude(roll, pitch).T @ np.array([0.0, 0.0, 1.0]), places, mass_accel,
            loft_places, loft_volumes, viscous, strip_drag, pod_wrench,
            () if terms is None else terms.propellers,
            flow.strip_moment_nm, flow.strip_drag_moment_nm, flap_section_nm,
            flow.flap_moment_nm, None if flow.drag is None else flow.drag.strip_cl,
        ),
    )



def _slopes_of(things: Sequence[Joint | Flap], table: StepTable, context: TrimContext,
               flow: SlopeFlow | None, step: EngineStep, poses: Mapping[Frame, Any],
               mass_places: NDArray[np.float64]) -> dict[str, LoadSlopes]:
    """`Outputs.load_slopes` of `things`. `flow`: that of the engine step `step`, None with the
    straight wake. `mass_places` (n, 3): the places of the point masses."""
    made: dict[str, LoadSlopes] = {}
    for thing in things:
        if isinstance(thing, Flap):
            if step.drag is not None:
                row = table.flap_things.index(thing)
                made[thing.name] = flap_slopes(
                    context.layout, row, table.flap_ratios[row],
                    np.asarray(step.drag.strip_speed_ms, dtype=np.float64), table.density_kgm3,
                    step.strip_wet)
        elif flow is not None:
            (joint,) = table.joints[thing.angle]
            rotation, position = poses[joint.frame]
            place, axis = rotation @ joint.place_m + position, rotation @ joint.axis
            water = joint_slopes(context.layout, flow, place, axis, joint.parts,
                                 None if step.drag is None else step.drag.strip_drag_n)
            inertia = sum(table.point_masses[i].value
                          * float(np.sum(np.cross(axis, mass_places[i] - place) ** 2))
                          for i in joint.masses)
            made[thing.name] = water._replace(per_rad_s2=water.per_rad_s2 - inertia)
    return made


def step_end(state: State) -> StepEnd:
    """The end of a step for the sensors (`sensors.trajectory.StepEnd`): the time, the position,
    the attitude and `nu` of `state`, as copies (a kick writes `nu` in place)."""
    return StepEnd(state._time_s, state._position.copy(), state._attitude.copy(),
                   state._nu.copy())


def sensor_start(state: State) -> StepEnd | None:
    """`step_end(state)` before a step when the state has a sensor state, else None: a flight
    with no sensor pays nothing."""
    return None if state._sensors is None else step_end(state)


def with_samples(state: State, before: StepEnd, out: Outputs, sea: Sea | None) -> Outputs:
    """`out` with the samples of the sensor state of `state` in the step that `out` made and the
    health lines of the samples after its lines (sensors design 6.8). `before`: `step_end` of
    the state before the step. The trajectory of the step is that of `before` and the state
    after the step, with the acceleration `a_n` of the step. A call that made no step
    (`out.stepped` False) runs no sensor: `out` as it is. The sensors only read: the state does
    not change but for its sensor state.

    An error of the sensors (also a `KeyboardInterrupt`) comes after the body made the step: the
    samples of the step are lost and the sensor state can be part way (some sensors stepped,
    some not). The state is marked as faulted with a line (`SENSOR_STEP_ERROR_KIND`, at the step
    `out.step`), and the error is raised again. A faulted state makes no step and runs no
    sensor, so no sample is given two times or lost without a record."""
    if state._sensors is None or not out.stepped:
        return out
    try:
        trajectory = trajectory_of(before, step_end(state), np.asarray(out._accel))
        samples = state._sensors.step(trajectory, sea)
        lines = sample_lines(samples, out.step)
    except BaseException:
        (state._faulted,) = at_step([SENSOR_STEP_ERROR_KIND.line(
            "an error stopped the sensors after the step; the samples of the step are lost and "
            "the sensor state is part way; make a new state")], out.step)
        raise
    if not samples:
        return out
    return replace(out, samples=samples, health_lines=(*out.health_lines, *lines))
