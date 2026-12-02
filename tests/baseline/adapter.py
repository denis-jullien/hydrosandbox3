"""The one module of the baseline that names the objects that stage 2 replaces (stage 2 of the
craft in Python, Task 1).

The recorder (`record.py`) and the craft list (`crafts.py`) reach the definition, the mesh
plan, the config, the simulator and the saved project only through the functions of this
module. A later task that replaces one of these objects changes this module and `crafts.py`,
not the recorder. Each function hides one thing that changes:

- the craft and its settings: `plan_for`, `plan_with`, `settings`, `viscous`;
- the saved project: `saved_project`, `saved_craft`, `saved_report`, `saved_tables`;
- the mesh and the build: `mesh`, `mesh_ids`, `plan_items`, `solver_layout`, `build`,
  `captive`, `strip_tables_of`, `appendage_items`, `lifting_parts`, `hard_points_of`;
- the documents: `describe_document`, `points`, `deviations`;
- the moved things (a servo or a shaft of today) by a neutral name, the old servo or shaft
  name: `moved`, `jointed`, `angle_of`, `rate_of`, `speed_of`, `command_of`, `neutral_names`,
  `angles_by_name`, `speeds_by_name`;
- the simulator: `trim`, `jacobian`, `linear`, `start`, `command`, `stepped_command`,
  `outside`, `advance`, `part_loads`, `joint_load`;
- the static loads, the actuators and the propellers: `masses`, `volumes`, `weight`,
  `buoyancy`, `mass_matrix`, `actuators`, `propulsion`.

The neutral name of a moved thing is the name of its servo or shaft of today. Task 5 turns a
servo into a joint or a flap with the same name, and a shaft into an actuator that drives a
propeller with another name: this module then maps the old name to the new objects, so that no
key of the baseline changes.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.definition.parts import (
    Foil,
    LiftingPart,
    Pod,
    Propeller,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.handles import Control, Handle, Signal
from hydrosandbox.mesh.junctions import junction_stations
from hydrosandbox.mesh.lattice import hard_points
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.actuators import Command, actuator_step
from hydrosandbox.sim.advance import JointLoad, Outputs, State
from hydrosandbox.sim.appendages import Appendages, JunctionItem, PodItem, appendages
from hydrosandbox.sim.linear import LinearModel, linear_model
from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
from hydrosandbox.sim.simulator import CaptiveSolve, captive_solve, largest_span_m
from hydrosandbox.solver.drag_tables import StripTables, strip_tables
from hydrosandbox.solver.layout import Layout, layout

ROOT = Path(__file__).resolve().parents[2]

type Craft = hs.Vessel[Any]
type Plan = hs.MeshPlan
type Made = tuple[Craft, Plan]
type Tables = tuple[hs.SectionTable, ...]

DT_S = 0.005
"""The time step of the captive solves and of the build of the simulator, in s."""

ENGINE = "reference"
"""The engine of the solves of the recorder: the fp64 reference on the CPU, so that a digest does
not depend on the GPU. The keys below `sim/warp/` are the one exception (`WARP`)."""

WARP = "warp"
"""The GPU engine (Warp, fp32 flow on the CUDA device `"cuda:0"`) of the keys below `sim/warp/`:
the trim of the MiniPOC with its ties and the linear model of the reference boat. On the
reference engine one MiniPOC trim takes more than 200 s and one `linearize` of the reference
boat 2351 s; on Warp 1.6 s and 8.1 s, bit-equal in two processes (measured 2026-12-02 on one
RTX 5060 Ti, driver 595.99.02, Warp 1.19.0)."""

OBJECT_FIELDS: dict[type, tuple[str, ...]] = {
    JunctionItem: ("part", "frame"),
    PodItem: ("pod", "frame"),
}
"""Fields that hold a part or a frame of the definition, not a computed value: not recorded."""

SITE_FIELDS: dict[type, tuple[str, ...]] = {
    hs.MeshPlan: ("declared_at",),
    hs.PartPlan: ("declared_at",),
    hs.PartDeviation: ("declared_at", "reference"),
}
"""Fields that hold a site (a file and a line) or prose of a person, not a computed value: not
recorded. A later task can move a line of a file with no change of the geometry."""

LAYOUT_OBJECTS = ("group_frames", "flap_signals", "joint_signals", "frames")
"""Fields of `Layout` that hold frames and signals, not arrays: not recorded."""


# The craft and its settings.


def plan_for(craft: Craft, *, dt_s: float, reference_speed_ms: float,
             speed_range_ms: tuple[float, float]) -> Plan:
    """The mesh plan of the rule of today (`MeshPlan.for_vessel`)."""
    return hs.MeshPlan.for_vessel(craft, dt_s=dt_s, reference_speed_ms=reference_speed_ms,
                                  speed_range_ms=speed_range_ms)


def plan_with(plan: Plan, craft: Craft, part: str, **fields: Any) -> Plan:
    """`plan` with the part plan of the part `part` of `craft` changed by `fields`."""
    found = craft.part(part)
    if not isinstance(found, Foil | Strut):
        raise TypeError(f"adapter: {part} is not a lifting part")
    return plan.with_(found, **fields)


def settings(dt_s: float, tables: Tables | None = None) -> hs.Config:
    """The config of a build with the time step `dt_s`; with `tables`, the viscous record of
    these tables (the defaults of today), else no viscous record."""
    return hs.Config(dt_s=dt_s, viscous=None if tables is None else viscous(tables))


def viscous(tables: Tables) -> hs.Viscous:
    """The viscous record of `tables` with the defaults of today."""
    return hs.Viscous(tables)


# The saved project.


@functools.cache
def saved_project(folder: str) -> hs.Project:
    """The saved project `vessels/<folder>/project`, loaded one time in a process."""
    return hs.Project.load(ROOT / "vessels" / folder / "project")


def saved_craft(folder: str) -> Made:
    """The craft and the plan of the saved project `vessels/<folder>/project`."""
    project = saved_project(folder)
    return project.vessel, project.plan


def saved_report(folder: str) -> hs.ImportReport | None:
    """The import report of the saved project `vessels/<folder>/project`."""
    return saved_project(folder).import_report


def saved_tables(folder: str) -> Tables:
    """The section tables of the saved project `vessels/<folder>/project`."""
    return hs.read_section_tables(ROOT / "vessels" / folder / "project" / "tables")


def project_craft(project: hs.Project) -> Made:
    """The craft and the plan of `project` (a project made by a `define.py`)."""
    return project.vessel, project.plan


def project_report(project: hs.Project) -> hs.ImportReport | None:
    """The import report of `project`."""
    return project.import_report


# The mesh and the build.


def lifting_parts(craft: Craft) -> tuple[LiftingPart, ...]:
    """The lifting parts of `craft`, in the order of the craft."""
    return craft.lifting_parts()


def hard_points_of(craft: Craft) -> dict[str, NDArray[np.float64]]:
    """The hard points of each lifting part, with the junction stations of the parts."""
    lifting = craft.lifting_parts()
    junctions = junction_stations(lifting)
    found: dict[str, NDArray[np.float64]] = {}
    for part in lifting:
        flaps = part.flaps if isinstance(part, Foil) else ()
        found[part.name] = np.array(hard_points(part, flaps, junctions[part.name]),
                                    dtype=np.float64)
    return found


def mesh(craft: Craft, plan: Plan, report: hs.ImportReport | None) -> hs.Mesh:
    """The mesh of `craft` with no gate check (`hs.mesh_unchecked`): some crafts of the tests
    fail a gate."""
    return hs.mesh_unchecked(craft, plan, import_report=report)


def mesh_ids(made: hs.Mesh) -> dict[str, str]:
    """The ids that the mesh records: `vessel` and `plan`."""
    return {"vessel": made.vessel_id, "plan": made.plan.id}


def plan_items(made: hs.Mesh) -> list[tuple[str, object]]:
    """Each setting of the plan of `made`, by a key below `plan/`, and each part plan by
    `part/<part name>`, with no site."""
    plan = made.plan
    items: list[tuple[str, object]] = []
    for field in dataclasses.fields(plan):
        if field.name == "plans":
            for part, part_plan in plan.plans:
                items.append((f"part/{part}", part_plan))
        elif field.name not in SITE_FIELDS[hs.MeshPlan]:
            items.append((field.name, getattr(plan, field.name)))
    return items


def deviations(report: hs.ImportReport | None) -> list[tuple[str, object]]:
    """Each deviation of the import report, by part name."""
    if report is None:
        return []
    return [(deviation.part, deviation) for deviation in report.deviations]


def describe_document(craft: Craft, plan: Plan, report: hs.ImportReport | None
                      ) -> dict[str, Any]:
    """The document of `hs.describe(craft, plan, report)`."""
    return hs.describe(craft, plan, report).document()


def points(craft: Craft) -> dict[str, Any]:
    """`hs.export.points` of `craft`."""
    return dict(hs.export.points(craft))


def solver_layout(craft: Craft, made: hs.Mesh) -> Layout:
    """The solver layout of `craft` and its mesh."""
    return layout(craft, made)


def appendage_items(craft: Craft, made: hs.Mesh, lay: Layout) -> Appendages:
    """The junction and pod items of `craft`."""
    return appendages(craft, made, lay)


def captive(lay: Layout, nu: NDArray[np.float64], strips: StripTables | None = None
            ) -> CaptiveSolve:
    """One captive solve of the reference engine at the body velocity `nu` with zero angles,
    with the strip tables `strips` or none."""
    options: dict[str, Any] = {} if strips is None else {"tables": strips}
    return captive_solve(lay, hs.Config(dt_s=DT_S), nu, {}, largest_span_m(lay), **options)


def strip_tables_of(craft: Craft, lay: Layout, tables: Tables
                    ) -> tuple[StripTables, tuple[str, ...]]:
    """The strip tables of `craft` from the section tables `tables`, and their notes."""
    return strip_tables(craft, lay, viscous(tables))


def build(craft: Craft, made: hs.Mesh, config: hs.Config, engine: str = ENGINE
          ) -> hs.Simulator:
    """The simulator of `craft` on `engine`: `ENGINE` (the reference) or `WARP`."""
    if engine == WARP:
        return hs.build(craft, made, config, engine="warp")
    return hs.build(craft, made, config, engine="reference")


# The moved things by a neutral name.


def _servos(craft: Craft) -> dict[str, Servo]:
    return {p.name: p for p in craft.parts if isinstance(p, Servo)}


def _shafts(craft: Craft) -> dict[str, Shaft]:
    return {p.name: p for p in craft.parts if isinstance(p, Shaft)}


def moved(craft: Craft) -> tuple[str, ...]:
    """The neutral name of each moved thing, in the order of the commands of today (the servos
    and the shafts in the order of the fields of the craft; ruling T9 keeps it)."""
    names = {**{s.command: s.name for s in _servos(craft).values()},
             **{s.command: s.name for s in _shafts(craft).values()}}
    return tuple(names[control] for control in craft.controls())


def turned(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the things that turn (a joint or a flap; a servo of today), in the
    order of `moved`."""
    servos = _servos(craft)
    return tuple(name for name in moved(craft) if name in servos)


def spun(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the things that spin (a shaft of today), in the order of `moved`."""
    shafts = _shafts(craft)
    return tuple(name for name in moved(craft) if name in shafts)


def jointed(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the things that turn exactly one revolute joint (a joint load
    exists for each), in the order of `moved`."""
    frames = craft.frames
    count: dict[Signal, int] = {}
    for frame in frames.frames()[1:]:
        joint = frames.joint(frame)
        if joint is not None and joint.axis is not None and joint.angle is not None:
            count[joint.angle] = count.get(joint.angle, 0) + 1
    servos = _servos(craft)
    return tuple(name for name in turned(craft) if count.get(servos[name].angle) == 1)


def angle_of(craft: Craft, name: str) -> Signal:
    """The angle signal of the turned thing `name`."""
    return _servos(craft)[name].angle


def rate_of(craft: Craft, name: str) -> Signal:
    """The rate signal of the turned thing `name`."""
    return _servos(craft)[name].rate


def speed_of(craft: Craft, name: str) -> Signal:
    """The speed signal of the spun thing `name`."""
    # Task 5 maps the neutral name (the shaft of today, `shaft_port`) to the speed of the
    # propeller that its actuator drives (`prop_port.speed`): the keys keep `speed/shaft_port`.
    return _shafts(craft)[name].speed


def command_of(craft: Craft, name: str) -> Control:
    """The command of the moved thing `name`."""
    servos, shafts = _servos(craft), _shafts(craft)
    return servos[name].command if name in servos else shafts[name].command


def limits_of(craft: Craft, name: str) -> tuple[float, float]:
    """The limits of the command of the moved thing `name` (rad or rev/s)."""
    servos, shafts = _servos(craft), _shafts(craft)
    return servos[name].limits_rad if name in servos else shafts[name].limits_revps


def neutral_names(craft: Craft) -> dict[Handle, str]:
    """A key text for each handle of a moved thing: `command/<name>`, `angle/<name>`,
    `rate/<name>` or `speed/<name>`, with the neutral name."""
    names: dict[Handle, str] = {}
    for name in turned(craft):
        names[command_of(craft, name)] = f"command/{name}"
        names[angle_of(craft, name)] = f"angle/{name}"
        names[rate_of(craft, name)] = f"rate/{name}"
    for name in spun(craft):
        names[command_of(craft, name)] = f"command/{name}"
        names[speed_of(craft, name)] = f"speed/{name}"
    return names


def angles_by_name(craft: Craft, values: Mapping[str, float]) -> dict[Signal, float]:
    """The angle of each turned thing: `values` by neutral name, 0 for another one."""
    return {angle_of(craft, name): float(values.get(name, 0.0)) for name in turned(craft)}


def speeds_by_name(craft: Craft, values: Mapping[str, float]) -> dict[Signal, float]:
    """The speed of each spun thing: `values` by neutral name, 0 for another one."""
    return {speed_of(craft, name): float(values.get(name, 0.0)) for name in spun(craft)}


# The simulator.


class TrimCase(NamedTuple):
    """A trim problem by neutral names: the speed (m/s), the pinned commands, the ties (`{a: b}`:
    the command of `a` takes the value of the command of `b`) and the command step of a time
    march (the name and the value added to its command; None: no time march)."""

    speed_ms: float
    pins: Mapping[str, float]
    ties: Mapping[str, str]
    step: tuple[str, float] | None = None


def trim(sim: hs.Simulator, craft: Craft, case: TrimCase) -> hs.Trim:
    """The straight trim of `case` (`hs.STRAIGHT`)."""
    ties = {command_of(craft, a): command_of(craft, b) for a, b in case.ties.items()}
    pins: dict[Handle, float] = {hs.flight.speed: case.speed_ms}
    pins.update({command_of(craft, name): value for name, value in case.pins.items()})
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
    return problem.solve(pins)


def jacobian(sim: hs.Simulator, solved: hs.Trim) -> hs.Jacobian:
    """The Jacobian of `solved`."""
    return sim.linearize(solved)


def linear(solved: hs.Trim, jac: hs.Jacobian) -> LinearModel:
    """The linear model of `solved` from its Jacobian `jac`: the function that
    `Simulator.linear_model` calls with the Jacobian that it makes (one `linearize` less)."""
    return linear_model(solved, jac)


def start(sim: hs.Simulator, solved: hs.Trim) -> State:
    """The state of a flight that starts at `solved`, with no held velocity."""
    return sim.state(solved)


def command(sim: hs.Simulator, solved: hs.Trim) -> Command:
    """The command of `solved`."""
    return sim.command(solved)


def stepped_command(craft: Craft, base: Command, name: str, added: float) -> Command:
    """`base` with `added` added to the command of the moved thing `name`."""
    control = command_of(craft, name)
    return base.with_(control, base[control] + added)


def outside(sim: hs.Simulator, solved: hs.Trim) -> dict[Any, float]:
    """The wrench from outside of a flight from `solved`: the stand-in thrust of the trim."""
    return sim.thrust_of(solved)


def advance(sim: hs.Simulator, state: State, cmd: Command, push: Mapping[Any, float]
            ) -> Outputs:
    """One step of the flight of `state`."""
    return sim.advance(state, cmd, outside=push)


def part_loads(out: Outputs, craft: Craft) -> dict[str, dict[str, Any]]:
    """The arrays of the loads of each lifting part, each pod and each propeller with an
    open-water record of one step, by part name and field name."""
    found: dict[str, dict[str, Any]] = {}
    for part in craft.lifting_parts():
        loads = out.loads.of(part)
        found[part.name] = {
            "wrench_body": loads.wrench_body,
            "strip_force_n": loads.strip_force_n,
            "viscous_wrench_body": loads.viscous_wrench_body,
            "strip_drag_n": loads.strip_drag_n,
        }
    for part in craft.parts:
        if isinstance(part, Pod):
            found[part.name] = {"wrench_body": out.loads.of(part).wrench_body}
        elif isinstance(part, Propeller) and part.open_water is not None:
            load = out.loads.of(part)
            found[part.name] = {
                "thrust_n": np.float64(load.thrust_n), "torque_nm": np.float64(load.torque_nm),
                "power_w": np.float64(load.power_w),
                "advance_ratio": np.float64(load.advance_ratio),
                "wrench_body": load.wrench_body,
            }
    return found


def joint_load(out: Outputs, craft: Craft, name: str) -> JointLoad:
    """The joint load of one step of the joint that the turned thing `name` turns."""
    return out.joint_load_of(_servos(craft)[name])


# The static loads, the actuators and the propellers.


class Load(NamedTuple):
    """A static load: a mass (kg) or a volume (m3) at a point (body axes)."""

    value: float
    at_m: NDArray[np.float64]


def masses(craft: Craft, angles: Mapping[str, float]) -> tuple[Load, dict[str, Load]]:
    """The masses of `craft` at the joint angles `angles` (by neutral name, 0 for another): the
    rigid body, then each point mass by its name (`statics.masses`)."""
    loads = statics.masses(craft, angles_by_name(craft, angles))
    rigid, *others = loads
    return Load(rigid.value, rigid.at_m), {load.name: Load(load.value, load.at_m)
                                           for load in others}


def volumes(craft: Craft, made: hs.Mesh, angles: Mapping[str, float]) -> dict[str, Load]:
    """The volume and the centroid of each part with a loft, at the joint angles `angles`
    (`statics.volumes`), by part name."""
    loads = statics.volumes(craft, made, angles_by_name(craft, angles))
    return {load.name: Load(load.value, load.at_m) for load in loads}


def weight(craft: Craft, angles: Mapping[str, float], roll_rad: float, pitch_rad: float
           ) -> NDArray[np.float64]:
    """The wrench of the weight of `craft` at the joint angles `angles`
    (`statics.weight_wrench`)."""
    loads = statics.masses(craft, angles_by_name(craft, angles))
    return statics.weight_wrench(loads, roll_rad, pitch_rad)


def buoyancy(craft: Craft, made: hs.Mesh, angles: Mapping[str, float], roll_rad: float,
             pitch_rad: float, density_kgm3: float) -> NDArray[np.float64]:
    """The wrench of the buoyancy of `craft` at the joint angles `angles`
    (`statics.buoyancy_wrench`)."""
    loads = statics.volumes(craft, made, angles_by_name(craft, angles))
    return statics.buoyancy_wrench(loads, roll_rad, pitch_rad, density_kgm3)


def mass_matrix(craft: Craft, angles: Mapping[str, float]) -> NDArray[np.float64]:
    """The rigid mass matrix of `craft` at the joint angles `angles` (`body.mass_matrix`)."""
    return body.mass_matrix(craft, angles_by_name(craft, angles))


class Actuated(NamedTuple):
    """The actuators after one step, by neutral name, and the count of health lines."""

    angles: dict[str, float]
    rates: dict[str, float]
    speeds: dict[str, float]
    lines: int


def actuators(craft: Craft, commands: Mapping[str, float], angles: Mapping[str, float],
              speeds: Mapping[str, float], dt_s: float) -> Actuated:
    """One step of all the actuators of `craft` (`actuator_step`). `commands` gives each
    command by neutral name; `angles` and `speeds` give the values before the step (0 for a
    missing name)."""
    cmd = Command({command_of(craft, name): float(commands[name]) for name in moved(craft)}, {})
    step = actuator_step(craft, cmd, angles_by_name(craft, angles), speeds_by_name(craft, speeds),
                         dt_s)
    return Actuated(
        {name: step.angles[angle_of(craft, name)] for name in turned(craft)},
        {name: step.rates[rate_of(craft, name)] for name in turned(craft)},
        {name: step.speeds[speed_of(craft, name)] for name in spun(craft)},
        len(step.health),
    )


def propulsion(craft: Craft, nu: Sequence[float], angles: Mapping[str, float],
               speeds: Mapping[str, float], density_kgm3: float
               ) -> tuple[dict[str, dict[str, Any]], int]:
    """The loads of the propellers of `craft` with an open-water record at the body velocity
    `nu`, the joint angles `angles` and the speeds `speeds` (by neutral name), by propeller
    name, and the count of health lines (`propeller_loads`)."""
    loads, lines = propeller_loads(
        propeller_items(craft), craft.frames, np.array(nu, dtype=np.float64),
        angles_by_name(craft, angles), speeds_by_name(craft, speeds), density_kgm3)
    found = {
        load.propeller: {
            "thrust_n": load.thrust_n, "torque_nm": load.torque_nm, "power_w": load.power_w,
            "advance_ratio": load.advance_ratio, "wrench_body": load.wrench_body,
        }
        for load in loads
    }
    return found, len(lines)
