"""The one module of the baseline that names the objects that stage 2 replaces (stage 2 of the
craft in Python, Task 1).

The recorder (`record.py`) and the craft list (`crafts.py`) reach the definition, the solve
settings (`hs.Solve`; the mesh plan and the config before Task 3), the simulator and the saved
project only through the functions of this module. A later task that replaces one of these objects changes this module and `crafts.py`,
not the recorder. Each function hides one thing that changes:

- the craft and its settings: `plan_for`, `plan_with`, `dt_of`, `settings`, `viscous`. The
  "plan" of a craft is its `hs.Solve`; the keys keep the names of the mesh plan of before
  (`plan/...`, `ids/plan`, `describe/mesh_plan/...`);
- the saved project: `saved_project`, `saved_craft`, `saved_tables`;
- the mesh and the build: `mesh`, `mesh_ids`, `plan_items`, `solver_layout`,
  `layout_signals`, `build`, `captive`, `strip_tables_of`, `strip_lift_of`, `appendage_items`,
  `appendage_loads_of`, `lifting_parts`, `hard_points_of`;
- the documents: `describe_document`, `points`;
- the moved things (a servo or a shaft of today) by a neutral name, the old servo or shaft
  name: `moved`, `jointed`, `angle_of`, `rate_of`, `speed_of`, `command_of`, `limits_of`,
  `time_constant_of`, `neutral_names`, `angles_by_name`, `speeds_by_name`;
- the free surface: `surface_of`, `level_pitch` (the pose of a captive case, decision D3 of the
  free-surface design);
- the simulator: `trim`, `buoyancy_of`, `jacobian`, `linear`, `start`, `command`,
  `stepped_command`, `set_command`, `outside`, `advance`, `part_loads`, `joint_load`;
- the static loads, the actuators and the propellers: `masses`, `volumes`, `weight`,
  `buoyancy`, `mass_matrix`, `actuators`, `propulsion`.

The neutral name of a moved thing is the name of its servo or shaft before Task 5. Task 5 made
each servo a joint or a flap with the same name, and each shaft an actuator of a propeller with
another name (`SHAFT_OF`): this module maps the old name to the new objects, so that no key of
the baseline changes.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import functools
import weakref
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.case.cases import BODY_VELOCITIES
from hydrosandbox.definition.craft import command_map_of, frame_tree_of
from hydrosandbox.definition.parts import (
    Foil,
    LiftingPart,
    Pod,
    Propeller,
    Strut,
)
from hydrosandbox.handles import Control, Handle, Signal
from hydrosandbox.health import HealthLine, texts
from hydrosandbox.mesh.junctions import declared_junctions
from hydrosandbox.mesh.lattice import hard_points
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.actuators import Command, actuator_step
from hydrosandbox.sim.advance import JointLoad, Outputs, State
from hydrosandbox.sim.appendages import (
    AppendageLoads,
    Appendages,
    JunctionItem,
    PodItem,
    appendage_loads,
    appendages,
)
from hydrosandbox.sim.linear import LinearModel, linear_model
from hydrosandbox.sim.propulsion import propeller_items, propeller_loads
from hydrosandbox.sim.simulator import captive_solve, largest_span_m, wave_setup
from hydrosandbox.solver.drag_tables import StripDrag, StripTables, strip_tables
from hydrosandbox.solver.layout import Geometry, Layout, layout
from hydrosandbox.solver.lift_tables import StripLift, strip_lift
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.loads import Loads
from hydrosandbox.solver.reference.wake import StepWake
from hydrosandbox.solver.surface import pose_of
from tests.built_crafts import typed_project, typed_tables

ROOT = Path(__file__).resolve().parents[2]

type Craft = hs.Craft
type Plan = hs.Solve
type Made = tuple[Craft, Plan]
type Tables = tuple[hs.SectionTable, ...]

DT_S = 0.005
"""The time step of the captive solves and of the build of the simulator, in s."""

ENGINE = "reference"
"""The engine of the solves of the recorder: the fp64 reference on the CPU, so that a digest does
not depend on the GPU. The keys below `sim/warp/` are the one exception (`WARP`)."""

WARP = "warp"
"""The GPU engine (Warp, fp32 flow on the CUDA device `"cuda:0"`) of the keys below `sim/warp/`:
the trims, the linear models and the time march of `crafts.WARP_TRIMS`, `crafts.WARP_LINEAR`
and `crafts.WARP_MARCHES`. On the reference engine one MiniPOC trim takes more than 200 s and
one `linearize` of the reference boat 2351 s; on Warp 1.6 s and 8.1 s, bit-equal in two
processes (measured 2026-12-02 on one RTX 5060 Ti, driver 595.99.02, Warp 1.19.0)."""

ENGINES = (ENGINE, WARP)
"""The engines that `build` takes."""

OBJECT_FIELDS: dict[type, tuple[str, ...]] = {
    JunctionItem: ("part", "frame"),
    PodItem: ("pod", "frame", "body", "slices"),
}
"""Fields that hold a part or a frame of the definition, not a computed value: not recorded. Also not
recorded: the panels and the slices of a pod (their result, the added mass, is recorded)."""

SITE_FIELDS: dict[type, tuple[str, ...]] = {
    hs.Solve: ("declared_at",),
    hs.PartMesh: ("declared_at",),
}
"""Fields that hold a site (a file and a line) or prose of a person, not a computed value: not
recorded. A later task can move a line of a file with no change of the geometry."""

LAYOUT_OBJECTS = ("group_frames", "flap_signals", "joint_signals", "frames")
"""Fields of `Layout` that hold frames and signals, not arrays: not recorded."""


# The craft and its settings.


def plan_for(craft: Craft, *, dt_s: float, reference_speed_ms: float,
             speed_range_ms: tuple[float, float]) -> Plan:
    """The solve of `craft` with the counts of the rule (`hs.Solve.part`; the rule of the mesh
    plan before Task 3) and the defaults of the flow and of the viscous drag."""
    del craft  # the rule acts when the mesh asks for the counts of a part
    return hs.Solve(dt_s=dt_s, reference_speed_ms=reference_speed_ms,
                    speed_range_ms=speed_range_ms, lift="factors")  # the frozen values are of part A


def plan_with(solve: Plan, craft: Craft, part: str, **fields: Any) -> Plan:
    """`plan` with the counts of the lifting part `part` of `craft` changed by `fields`."""
    found = craft.part(part)
    if not isinstance(found, Foil | Strut):
        raise TypeError(f"adapter: {part} is not a lifting part")
    return solve.with_part(part, **fields)


def dt_of(solve: Plan) -> Plan:
    """The settings of the time step of `plan` that `settings` reads: the solve itself (the
    time step, the speeds and the counts are one object since Task 3)."""
    return solve


def settings(solve: Plan, tables: Tables | None = None) -> hs.Solve:
    """The solve of a build: `plan`, with the section tables `tables` (the defaults of the
    viscous drag), else with no tables."""
    return solve if tables is None else solve.with_(tables=tables)


def viscous(tables: Tables) -> hs.Solve:
    """A solve with the section tables `tables`, `lift="factors"` and the other defaults: the
    transition and the viscosity that the strip tables and the appendage loads read (they read
    no other field)."""
    return hs.Solve(dt_s=DT_S, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0), tables=tables,
                    lift="factors")  # the frozen values are of part A


# The saved project.


@functools.cache
def saved_project(folder: str) -> hs.Project:
    """The frozen typed project `folder` (`"minipoc"` or `"kitefoil"`: the copy of
    `vessels/<folder>/project` at commit 8f7404a in `tests/data/crafts/<folder>_typed`, ruling
    W1 of stage 3; `built_crafts.typed_project`), loaded one time in a process. The crafts keep
    the names `saved_minipoc` and `saved_kitefoil`."""
    return typed_project(folder)


def saved_craft(folder: str) -> Made:
    """The craft and the solve of the frozen typed project `folder`."""
    project = saved_project(folder)
    return project.craft, project.solve


def saved_tables(folder: str) -> Tables:
    """The section tables of the frozen typed project `folder`."""
    return typed_tables(folder)


# The mesh and the build.


def lifting_parts(craft: Craft) -> tuple[LiftingPart, ...]:
    """The lifting parts of `craft`, in the order of the craft."""
    return craft.lifting_parts()


def hard_points_of(craft: Craft) -> dict[str, NDArray[np.float64]]:
    """The hard points of each lifting part, with the junction places on the parts (the
    declared junctions of Task 6 of stage 2; the junction stations of the search before)."""
    lifting = craft.lifting_parts()
    junctions = declared_junctions(lifting)
    found: dict[str, NDArray[np.float64]] = {}
    for part in lifting:
        flaps = part.flaps if isinstance(part, Foil) else ()
        found[part.name] = np.array(hard_points(part, flaps, junctions.places(part.name)),
                                    dtype=np.float64)
    return found


_CRAFT_OF: weakref.WeakKeyDictionary[hs.Mesh, Craft] = weakref.WeakKeyDictionary()
"""The craft of each mesh that `mesh` made (a mesh hashes by its object): since Task 7 a mesh
records the shape id of its craft and not the id of the whole craft, which `mesh_ids` gives."""


def mesh(craft: Craft, solve: Plan, store: hs.store.Store | None = None) -> hs.Mesh:
    """The mesh of `craft` with no gate check (`hs.mesh_unchecked`): some crafts of the tests
    fail a gate. `store`: the store of the kept results of a solid part (`crafts.store`)."""
    made = hs.mesh_unchecked(craft, solve, store=store)
    _CRAFT_OF[made] = craft
    return made


def mesh_ids(made: hs.Mesh) -> dict[str, str]:
    """The ids of the mesh `made` and of its craft: `vessel`, the id of the whole craft
    (`hs.Craft.id`; the key name of before Task 7), `plan`, the mesh id of its solve
    (`hs.Solve.mesh_id`), then the id of each layer of the craft (`hs.Craft.ids`, Task 7). The
    shape id is the one that the mesh records."""
    craft = _CRAFT_OF[made]
    ids = craft.ids
    if made.shape_id != ids.shape:
        raise ValueError(f"adapter: the mesh of {craft.name} records the shape id "
                         f"{made.shape_id}, the craft has {ids.shape}")
    return {"vessel": ids.whole, "plan": made.solve.mesh_id, "shape": made.shape_id,
            "mechanism": ids.mechanism, "mass": ids.mass, "propulsion": ids.propulsion,
            "sensors": ids.sensors, "actuation": ids.actuation}


PLAN_FIELDS = ("dt_s", "reference_speed_ms", "speed_range_ms")
"""The mesh settings of a solve below `plan/`, before the counts of the parts; then the counts
of each part, then `step_ratio_limits` (the order of the fields of the mesh plan of before)."""


def plan_items(made: hs.Mesh) -> list[tuple[str, object]]:
    """Each mesh setting of the solve of `made`, by a key below `plan/`, and the counts of each
    lifting part by `part/<part name>` (`Mesh.part_meshes`: `hs.Solve.part` of each part), with
    no site."""
    solve = made.solve
    items: list[tuple[str, object]] = [(name, getattr(solve, name)) for name in PLAN_FIELDS]
    items += [(f"part/{part}", counts) for part, counts in made.part_meshes.items()]
    items.append(("step_ratio_limits", solve.step_ratio_limits))
    return items


def describe_document(craft: Craft, solve: Plan) -> dict[str, Any]:
    """The document of `hs.describe(craft, plan)`, with the mesh settings of the solve
    below `mesh_plan` and its mesh id as `id` (the key names of before Task 3), the craft (with
    its body) below `vessel` (the key name of before Task 4), and the mesh row of each lifting
    part (`part_mesh`) below `plan` (the key name of before the fix wave of stage 2)."""
    doc = hs.describe(craft, solve).document()

    def renamed(settings: dict[str, Any] | None) -> dict[str, Any] | None:
        if settings is None:
            return None
        return {("id" if key == "mesh_id" else key): value for key, value in settings.items()}

    names = {"solve": "mesh_plan", "craft": "vessel", "part_mesh": "plan"}
    return {names.get(key, key): (renamed(value) if key == "solve" else value)
            for key, value in doc.items()}


def points(craft: Craft) -> dict[str, Any]:
    """`hs.export.points` of `craft`."""
    return dict(hs.export.points(craft))


def solver_layout(craft: Craft, made: hs.Mesh) -> Layout:
    """The solver layout of `craft` and its mesh."""
    return layout(craft, made)


def appendage_items(craft: Craft, made: hs.Mesh, lay: Layout) -> Appendages:
    """The junction and pod items of `craft`."""
    return appendages(craft, made, lay)


def layout_signals(craft: Craft, lay: Layout) -> dict[str, tuple[str, ...]]:
    """The key text (`angle/<name>`, `neutral_names`) of each joint signal and of each flap
    signal of `lay`, in the order of the layout: `joint_signals` and `flap_signals`."""
    names = neutral_names(craft)
    return {"joint_signals": tuple(names[signal] for signal in lay.joint_signals),
            "flap_signals": tuple(names[signal] for signal in lay.flap_signals)}


class Captive(NamedTuple):
    """The fields of a captive solve that the baseline records (`simulator.CaptiveSolve` of
    before part B of the lift corrections). The fields of part B (`lift_incidence`,
    `lift_residual`) are not recorded: the baseline reads the lift tables with
    `lift="factors"` (`viscous`), also for a craft file with the default `"coupled"`, so they are
    zeros and 0.0, and a new key would change the key list of each craft."""

    geometry: Geometry
    gamma: NDArray[np.float64]
    wake: StepWake
    loads: Loads
    junction: JunctionWake
    drag: StripDrag | None


def surface_of(solve: Plan) -> str:
    """The free-surface setting of the solve of a craft (`hs.Solve.free_surface`)."""
    return solve.free_surface


def level_pitch(nu: Sequence[float] | NDArray[np.float64]) -> float:
    """The pitch (rad) that makes the earth vertical velocity of the body velocity `nu` zero at
    roll 0: `atan2(heave, surge)` (decision D3 of the free-surface design: a captive case near
    the surface takes its incidence as pitch, not as a vertical velocity)."""
    return float(np.arctan2(float(nu[2]), float(nu[0])))


def captive(lay: Layout, nu: NDArray[np.float64], strips: StripTables | None = None,
            angles: Mapping[Signal, float] | None = None, lift: StripLift | None = None,
            surface: str = "none", height_m: float | None = None) -> Captive:
    """One captive solve of the reference engine at the body velocity `nu` with the joint and
    flap angles `angles` (None: zero angles), with the strip tables `strips` or none, and the
    lift tables `lift` (`strip_lift_of`, part A of the lift corrections) or none: the call of
    `ReferenceEngine.captive`. `surface`: the free-surface setting of the solve of the craft
    (`surface_of`); with a value that is not "none", the pose is the height `height_m` and the
    pitch `level_pitch(nu)` at roll 0 (decision D3), and with "wave" the wave part of the build
    (`simulator.wave_setup`)."""
    options: dict[str, Any] = {} if strips is None else {"tables": strips, "lift": lift}
    given: Mapping[Signal, float] = {} if angles is None else angles
    solve = hs.Solve(dt_s=DT_S, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                     free_surface=surface)  # pyright: ignore[reportArgumentType]
    if surface != "none":
        if height_m is None:
            raise ValueError(f"adapter: free_surface={surface!r} needs a height")
        options["pose"] = pose_of(height_m, 0.0, level_pitch(nu))
        options["wave"] = wave_setup(lay, solve)
    solved = captive_solve(lay, solve, nu, given, largest_span_m(lay), **options)
    return Captive(solved.geometry, solved.gamma, solved.wake, solved.loads, solved.junction,
                   solved.drag)


def appendage_loads_of(craft: Craft, made: hs.Mesh, lay: Layout, nu: Sequence[float],
                       angles: Mapping[str, float], tables: Tables,
                       density_kgm3: float = 1025.0) -> AppendageLoads:
    """The junction and pod wrenches of `craft` at the body velocity `nu` and the joint angles
    `angles` (by neutral name), with the viscous record of `tables`: the call of
    `Simulator._viscous_loads` (the joint signals of the layout, a missing angle 0)."""
    items = appendages(craft, made, lay)
    given = angles_by_name(craft, angles)
    joints = {signal: float(given.get(signal, 0.0)) for signal in lay.joint_signals}
    return appendage_loads(items, lay.frames, np.array(nu, dtype=np.float64), joints,
                           viscous(tables), density_kgm3)


def strip_tables_of(craft: Craft, lay: Layout, tables: Tables
                    ) -> tuple[StripTables, tuple[HealthLine, ...]]:
    """The strip tables of `craft` from the section tables `tables`, and their notes (health
    lines)."""
    return strip_tables(craft, lay, viscous(tables))


def strip_lift_of(craft: Craft, lay: Layout, tables: Tables, strips: StripTables
                  ) -> StripLift | None:
    """The lift tables of `craft` from the section tables `tables` and their strip tables
    `strips`, with `lift="factors"` (`viscous`), as the
    simulator makes them. The notes of the fit are not kept."""
    return strip_lift(craft, lay, viscous(tables), strips)[0]


def build(craft: Craft, made: hs.Mesh, solve: hs.Solve, engine: str = ENGINE
          ) -> hs.Simulator:
    """The simulator of `craft` with the solve `config` on `engine`: `ENGINE` (the reference) or
    `WARP`. Another text is refused (`ValueError`)."""
    if engine not in ENGINES:
        raise ValueError(f"adapter: no engine {engine!r}; the engines are {', '.join(ENGINES)}")
    if engine == WARP:
        return hs.build(craft, made, solve.with_(engine="warp"))
    return hs.build(craft, made, solve.with_(engine="reference"))


# The moved things by a neutral name.


SHAFT_OF = {"prop": "motor", "prop_port": "shaft_port", "prop_stbd": "shaft_stbd",
            "shaft": "shaft"}
"""The neutral name of a propeller of a typed craft: the name of the shaft that drove it before
Task 5 (a shaft `motor` drove the propeller `prop` of the reference boat, of `two_masses`, of
`mass_on_joint` and of `tilted_propeller`; `shaft_port` and `shaft_stbd` drove `prop_port` and
`prop_stbd` of the MiniPOC). The propeller `shaft` of `file_sifly` keeps its name. A joint and a
flap keep the name of their servo: their name is their neutral name. A moving panel (`file_sifly`)
keeps its name too."""


def _neutral(thing: hs.Thing) -> str:
    if isinstance(thing, Propeller):
        return SHAFT_OF[thing.name]
    return thing.name


def _things(craft: Craft) -> dict[str, tuple[hs.Thing, Control]]:
    """The thing of each moved thing and its command, by neutral name, in the order of the
    command map. A command of several things has no neutral name (no typed craft has one)."""
    found: dict[str, tuple[hs.Thing, Control]] = {}
    for entry in command_map_of(craft):
        if len(entry.things) != 1:
            raise ValueError(f"adapter: the command {entry.command} of {craft.name} drives "
                             "several things; a typed craft has none")
        name = _neutral(entry.things[0])
        if name in found:
            raise ValueError(f"adapter: two moved things of {craft.name} have the neutral name "
                             f"{name!r} ({found[name][0].name} and {entry.things[0].name})")
        found[name] = (entry.things[0], entry.command)
    return found


def moved(craft: Craft) -> tuple[str, ...]:
    """The neutral name of each moved thing, in the order of the commands (the command map:
    the actuators in the order of their list, which each typed craft gives in the order of its
    servos and shafts of before; ruling T9)."""
    return tuple(_things(craft))


def turned(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the things that turn (a joint or a flap; a servo before Task 5), in
    the order of `moved`."""
    return tuple(name for name, (thing, _) in _things(craft).items()
                 if not isinstance(thing, Propeller))


def spun(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the things that spin (a propeller; a shaft before Task 5), in the
    order of `moved`."""
    return tuple(name for name, (thing, _) in _things(craft).items()
                 if isinstance(thing, Propeller))


def jointed(craft: Craft) -> tuple[str, ...]:
    """The neutral names of the joints (a joint load exists for each), in the order of
    `moved`."""
    return tuple(name for name, (thing, _) in _things(craft).items()
                 if isinstance(thing, hs.Joint))


def _turned_thing(craft: Craft, name: str) -> hs.Joint | hs.Flap | hs.MovingPanel:
    thing = _things(craft)[name][0]
    if isinstance(thing, Propeller):
        raise KeyError(f"adapter: {name} of {craft.name} spins; it does not turn")
    return thing


def _spun_thing(craft: Craft, name: str) -> Propeller:
    thing = _things(craft)[name][0]
    if not isinstance(thing, Propeller):
        raise KeyError(f"adapter: {name} of {craft.name} turns; it does not spin")
    return thing


def angle_of(craft: Craft, name: str) -> Signal:
    """The angle signal of the turned thing `name`."""
    return _turned_thing(craft, name).angle


def rate_of(craft: Craft, name: str) -> Signal:
    """The rate signal of the turned thing `name`."""
    return _turned_thing(craft, name).rate


def speed_of(craft: Craft, name: str) -> Signal:
    """The speed signal of the spun thing `name`: the speed of the propeller that the shaft
    `name` drove before Task 5 (`prop_port.speed` for `shaft_port`); the keys keep
    `speed/shaft_port`."""
    return _spun_thing(craft, name).speed


def command_of(craft: Craft, name: str) -> Control:
    """The command of the moved thing `name`."""
    return _things(craft)[name][1]


def limits_of(craft: Craft, name: str) -> tuple[float, float]:
    """The limits of the command of the moved thing `name` (rad or rev/s): the travel of the
    thing. No actuator of a typed craft has limits of its own, and the frozen keys hold the limit
    of the servo or the shaft of before, that is the travel. An actuator with limits is refused:
    its limit has no frozen key."""
    command = command_of(craft, name)
    actuator = next((a for a in craft.actuators if a.command == command), None)
    if actuator is not None and actuator.limits is not None:
        raise ValueError(f"adapter: the actuator {actuator.name} of {craft.name} has limits of "
                         "its own; the baseline records the travel only")
    entry = next(e for e in command_map_of(craft) if e.command == command)
    return entry.travels[0]


def time_constant_of(craft: Craft, name: str) -> float:
    """The time constant of the actuator of the moved thing `name`, in s."""
    command = command_of(craft, name)
    return next(a for a in craft.actuators if a.command == command).time_constant_s


def actuator_limits_of(craft: Craft, name: str) -> tuple[float, float] | None:
    """The limits of the actuator of the moved thing `name` (rad or rev/s), or None: the
    limits of the actuator itself, not the travel of the thing (`limits_of`)."""
    command = command_of(craft, name)
    return next(a for a in craft.actuators if a.command == command).limits


def actuator_names(craft: Craft) -> dict[str, str]:
    """The neutral name of the moved thing of each actuator of `craft`, by actuator name (the
    actuator `prop` of `tilted_propeller` gives `motor`)."""
    found: dict[str, str] = {}
    for name in moved(craft):
        command = command_of(craft, name)
        actuator = next(a for a in craft.actuators if a.command == command)
        found[actuator.name] = name
    return found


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


def _known(craft: Craft, values: Mapping[str, float], names: tuple[str, ...], what: str
           ) -> None:
    """Refuse (`KeyError`) a name of `values` that is not in `names`: a typo would else give
    the value 0 with no fault."""
    unknown = sorted(set(values) - set(names))
    if unknown:
        raise KeyError(f"adapter: {', '.join(unknown)} of {craft.name} are not {what}; they are "
                       f"{', '.join(names) or 'none'}")


def angles_by_name(craft: Craft, values: Mapping[str, float]) -> dict[Signal, float]:
    """The angle of each turned thing: `values` by neutral name, 0 for another one. A name of
    `values` that is not a turned thing is refused (`KeyError`)."""
    things = turned(craft)
    _known(craft, values, things, "turned things")
    return {angle_of(craft, name): float(values.get(name, 0.0)) for name in things}


def speeds_by_name(craft: Craft, values: Mapping[str, float]) -> dict[Signal, float]:
    """The speed of each spun thing: `values` by neutral name, 0 for another one. A name of
    `values` that is not a spun thing is refused (`KeyError`)."""
    things = spun(craft)
    _known(craft, values, things, "spun things")
    return {speed_of(craft, name): float(values.get(name, 0.0)) for name in things}


# The simulator.


class TrimCase(NamedTuple):
    """A trim problem by neutral names: the speed (m/s), the pinned commands, the ties (`{a: b}`:
    the command of `a` takes the value of the command of `b`), the command step of a time
    march (the name and the value added to its command; None: no time march) and the pinned
    height of the body origin above calm water (m; None: no height, for a solve with "none")."""

    speed_ms: float
    pins: Mapping[str, float]
    ties: Mapping[str, str]
    step: tuple[str, float] | None = None
    height_m: float | None = None


def trim_case(craft: Craft, case: TrimCase) -> hs.TrimCase:
    """The public record (`hs.TrimCase`) of `case` (an `adapter.TrimCase` of neutral names) for
    `craft`: the straight motion, the speed pinned first, then each pinned command, then the
    height when the case has one; the ties; no guess. The tests and the recorder build a trim one
    way (`trim`)."""
    ties = {command_of(craft, a): command_of(craft, b) for a, b in case.ties.items()}
    pins: dict[Handle, float] = {hs.flight.speed: case.speed_ms}
    pins.update({command_of(craft, name): value for name, value in case.pins.items()})
    if case.height_m is not None:
        pins[hs.flight.height] = case.height_m
    return hs.TrimCase(pins, motion=hs.STRAIGHT, ties=ties)


def trim(sim: hs.Simulator, craft: Craft, case: TrimCase) -> hs.Trim:
    """The straight trim of `case` (`hs.STRAIGHT`), through its public record (`trim_case`)."""
    record = trim_case(craft, case)
    problem = sim.trim_problem(motion=record.motion, ties=record.ties)
    return problem.solve(record.pins, guess=record.guess)


def buoyancy_of(solved: hs.Trim, craft: Craft) -> dict[str, float]:
    """`solved.buoyancy_of(part)` (N) of each foil, strut and pod of `craft`, by part name, in
    the order of the parts."""
    return {part.name: solved.buoyancy_of(part) for part in craft.parts
            if isinstance(part, Foil | Strut | Pod)}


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


def set_command(craft: Craft, base: Command, values: Mapping[str, float]) -> Command:
    """`base` with the command of each moved thing of `values` (by neutral name) set to its
    value. A name that is not a moved thing is refused (`KeyError`)."""
    _known(craft, values, moved(craft), "moved things")
    found = base
    for name, value in values.items():
        found = found.with_(command_of(craft, name), float(value))
    return found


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
    """The joint load of one step of the joint `name` (`Outputs.joint_load_of(joint)`)."""
    return out.joint_load_of(craft.thing(name, hs.Joint))


# The cases through the simulator and their result.


def _pose(nu: Sequence[float], height_m: float | None) -> dict[hs.Quantity, float] | None:
    """The pose of a case at the body velocity `nu`: None with no height, else the height and
    the pitch `level_pitch(nu)` (decision D3 of the free-surface design)."""
    if height_m is None:
        return None
    return {hs.flight.height: height_m, hs.flight.pitch: level_pitch(nu)}


def captive_result(sim: hs.Simulator, craft: Craft, nu: Sequence[float],
                   angles: Mapping[str, float], height_m: float | None = None) -> hs.Result:
    """`Simulator.captive` of the body velocity `nu` (u, v, w in m/s, p, q, r in rad/s) with the
    joint and flap angles `angles` (by neutral name, 0 for another; `angles_by_name`), and with a
    height `height_m` the pose of `_pose` (None: no pose, for a solve with "none")."""
    motion = dict(zip(BODY_VELOCITIES, (float(value) for value in nu), strict=True))
    return sim.captive(hs.Captive(motion, angles_by_name(craft, angles),
                                  pose=_pose(nu, height_m)))


def prescribed_result(sim: hs.Simulator, craft: Craft, nu: Sequence[float],
                      angles: Mapping[str, float], steps: int,
                      height_m: float | None = None) -> hs.Result:
    """`Simulator.prescribed` of `steps` steps at the held body velocity `nu` and the held
    angles `angles` (by neutral name): the duration is `steps - 1` time steps of the solve. With
    a height `height_m` the start pose of `_pose`."""
    motion = dict(zip(BODY_VELOCITIES, (float(value) for value in nu), strict=True))
    case = hs.Prescribed(motion, angles_by_name(craft, angles),
                         duration_s=(steps - 1) * sim.solve.dt_s, pose=_pose(nu, height_m))
    return sim.prescribed(case)


def result_parts(craft: Craft) -> tuple[Foil | Strut | Pod, ...]:
    """The lifting parts, then the pods of `craft`, in the order of the parts: the parts that a
    `Result` has loads and a wrench for."""
    return (*craft.lifting_parts(), *(part for part in craft.parts if isinstance(part, Pod)))


def result_loads(result: hs.Result, craft: Craft) -> dict[str, dict[str, Any]]:
    """The arrays of `result.loads.of(part)` of each part of `result_parts`, by part name and
    field name."""
    found: dict[str, dict[str, Any]] = {}
    for part in result_parts(craft):
        if isinstance(part, Pod):
            found[part.name] = {"wrench_body": result.loads.of(part).wrench_body}
        else:
            loads = result.loads.of(part)
            found[part.name] = {
                "wrench_body": loads.wrench_body,
                "strip_force_n": loads.strip_force_n,
                "viscous_wrench_body": loads.viscous_wrench_body,
                "strip_drag_n": loads.strip_drag_n,
            }
    return found


ABOUT = ("origin", "cg")
"""The points of `Result.wrench`: the body origin and the centre of gravity."""


def result_wrench(result: hs.Result, part: Foil | Strut | Pod | None, about: str
                  ) -> dict[str, NDArray[np.float64]]:
    """`result.wrench(part, about=about)` (part None: the total) as its three arrays."""
    if about not in ABOUT:
        raise KeyError(f"adapter: about={about!r}; give one of {', '.join(ABOUT)}")
    wrench = result.wrench(part, about="origin" if about == "origin" else "cg")
    return {"force_n": wrench.force_n, "moment_nm": wrench.moment_nm, "about_m": wrench.about_m}


def result_cg(result: hs.Result) -> NDArray[np.float64]:
    """`result.cg_m`: the centre of gravity of all the masses at the angles of the case."""
    return result.cg_m


def result_lines(result: hs.Result) -> int:
    """The count of the health lines of `result`."""
    return len(result.health)


def layout_frames(lay: Layout) -> tuple[str, ...]:
    """The name of the frame of each rigid group of the solver layout (`Layout.group_frames`),
    in the order of the groups: `body`, or the name of the joint or the mount that carries the
    parts of the group."""
    return tuple(frame.name for frame in lay.group_frames)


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
    command by neutral name (a name that is not a moved thing is refused); `angles` and
    `speeds` give the values before the step (0 for a missing name)."""
    _known(craft, commands, moved(craft), "moved things")
    cmd = Command({command_of(craft, name): float(commands[name]) for name in moved(craft)}, {})
    step = actuator_step(craft, cmd, angles_by_name(craft, angles), speeds_by_name(craft, speeds),
                         dt_s)
    return Actuated(
        {name: step.angles[angle_of(craft, name)] for name in turned(craft)},
        {name: step.rates[rate_of(craft, name)] for name in turned(craft)},
        {name: step.speeds[speed_of(craft, name)] for name in spun(craft)},
        len(texts(step.health_lines, steps=False)),
    )


def propulsion(craft: Craft, nu: Sequence[float], angles: Mapping[str, float],
               speeds: Mapping[str, float], density_kgm3: float
               ) -> tuple[dict[str, dict[str, Any]], int]:
    """The loads of the propellers of `craft` with an open-water record at the body velocity
    `nu`, the joint angles `angles` and the speeds `speeds` (by neutral name), by propeller
    name, and the count of health lines (`propeller_loads`)."""
    loads, lines = propeller_loads(
        propeller_items(craft), frame_tree_of(craft), np.array(nu, dtype=np.float64),
        angles_by_name(craft, angles), speeds_by_name(craft, speeds), density_kgm3)
    found = {
        load.propeller: {
            "thrust_n": load.thrust_n, "torque_nm": load.torque_nm, "power_w": load.power_w,
            "advance_ratio": load.advance_ratio, "wrench_body": load.wrench_body,
        }
        for load in loads
    }
    return found, len(lines)
