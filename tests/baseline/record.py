"""The recorder of the baseline of the typed crafts (stage 1 of the craft in Python, Task 1; the
simulator keys and the update tool: stage 2, Task 1).

`arrays(name)` gives the values that the geometry and the static loads of the craft `name` of
`crafts()` give, by a key such as `mesh/lattice/front_foil/nodes`:

- `shape/<part>/...`: the span measure and the station rule of each lifting part
  (`shape_arrays`, through the `Shape` interface of the shape that the mesh read,
  `Mesh.shape_of`: the shape of a typed or a spline part, the blend of a solid part;
  `frames/...` for a typed shape only), and `shape/<part>/hard_points` with the junction
  stations of the parts;
- `bends/<part>`: for a part with 3 own stations or more (`Shape.stations`; for a typed part, 3
  sections or more), `loft` with the two ends only: "refused" with the `eta` of each missing
  bent station, or "not refused";
- `loft_default/<part>/...`: `loft(part)` with no `eta` (the section stations);
- `ids/vessel` and `ids/plan`: the vessel id and the plan id of the mesh;
- `plan/...`: each setting of the plan and each part plan, with no site;
- `mesh/...`: each array and number of each lattice, each loft and each junction record of the
  mesh, the snapped ends and the junction notes, and each field of each gate result;
- `describe/...`: each value of the document of `hs.describe(vessel, plan)`, with no
  `declared_at`;
- `points/...`: `hs.export.points`;
- `layout/...`: each array of the solver layout, and its part names; `layout/joint_signals/<i>`
  and `layout/flap_signals/<i>`: the key text (`angle/<name>`) of each signal, in its order;
  `layout/group_frames/<i>`: the name of the frame of each rigid group, in its order (`body`, or
  the name of the joint or the mount as the craft gives it, not mapped to a neutral name;
  stage 3, Task 1);
- `appendages/...`: each number, text and array of `appendages`;
- `tables/...`: `strip_table`, `strip_mix` and the notes of `strip_tables`, for a craft with
  tables;
- `captive/plain/...` and `captive/tables/...`: each array of one captive solve of the reference
  engine, and the wrench of each part; `captive/moved/...`: the same at the angles of
  `crafts.MOVED`, for each craft with a joint or a flap;
- `sim/order/commands/<i>` (`command/<name>`), `sim/limits/<name>/{0,1}` and
  `sim/time_constant/<name>`: the order of the commands (ruling T9), the limits (rad or rev/s)
  and the time constant (s) of each moved thing. `sim/limits` reads the travel of the thing (no
  actuator of a typed craft has limits of its own); `sim/actuator_limits` has the clip to the
  limits of an actuator;
- `sim/statics/<case>/...`: the masses, the volumes, the weight and the buoyancy wrenches and
  the rigid mass matrix at set joint angles (`crafts.STATICS`);
- `sim/actuators/...`: one step of the actuators with a command outside the limits
  (`crafts.ACTUATED`);
- `sim/actuator_limits/...`: the limits of the actuator of each moved thing (by neutral name) of
  a craft made again with limits of its own inside the travel, and one step of its actuators
  with each command between the limit of its actuator and the travel
  (`crafts.ACTUATOR_LIMITS`, `crafts.with_actuator_limits`);
- `sim/propulsion/...`: the loads of the propellers at a set speed (`crafts.PROPELLED`);
- `sim/appendage_loads/<case>/...`: the junction and pod wrenches at `NU`
  (`crafts.APPENDAGE_CASES`);
- `sim/result/captive/...` and `sim/result/prescribed/...`: a captive case and a prescribed case
  through `Simulator` (reference engine, the section tables of the craft) and each value of its
  `Result`: the loads of each part, `cg_m`, `wrench(part, about=...)` about the origin and the
  centre of gravity (`crafts.RESULT_CASES`; stage 3, Task 1).

`flight_arrays(name)` gives the keys of a craft of `crafts.TRIMS`, all on the reference engine
(`adapter.ENGINE`): `sim/trim/...` (the trim, its count of steps and corrections, the rows
left, the order of its values, the buoyancy of each part and the count of health lines),
`sim/advance/...` (the state at the trim, then 5 steps of the time march with a command step:
the state, each output and the count of health lines after each step, and the joint load of
each jointed thing after steps 1 and 5). These keys are slow (a trim of 2.5 minutes on the
reference engine): `FLIGHT_PREFIXES`.

`warp_arrays(name)` gives the keys of a craft of `crafts.WARP_TRIMS` on the Warp engine
(`adapter.WARP`, the GPU, fp32 flow): `sim/warp/trim/...` (the keys of `sim/trim/...`), for
a craft of `crafts.WARP_LINEAR` `sim/warp/jacobian/...` and `sim/warp/linear/...` (the
matrices by position, in the order of the servos and shafts of today), and for a craft of
`crafts.WARP_MARCHES` `sim/warp/advance/...` (the keys of `sim/advance/...`), and for a craft of
`crafts.WARP_VISCOUS` `sim/warp/viscous/trim/...` and `sim/warp/viscous/advance/...` (the trim
with the section tables and 5 steps; stage 3, Task 1). On the reference engine these take 3 to
40 minutes. The digests hold on the GPU, the driver and the Warp version
of the record (`adapter.WARP`): `WARP_PREFIXES`.

The keys of a moved thing (a servo or a shaft of today) hold its neutral name, the name of the
servo or the shaft (`adapter.neutral_names`): `sim/trim/angle/rake`,
`sim/advance/step3/speed/shaft_port`. A flight quantity is `flight/<name>`, a row is its name.

The recorder reaches the definition, the plan, the config, the simulator and the saved project
only through `tests/baseline/adapter.py`. The mesh is unchecked: some crafts of the tests fail
a gate (`twin_elevators`, the T and the tip plates). Each field of each gate result is in the
record.

`digest(array)` is the SHA-256 of `dtype.str`, the shape and the bytes of the C-contiguous array.
The JSON keeps a text, an int and a bool as it is, a float as its `repr`, and None as null.

The file `typed_crafts.json` changes only through `tests/baseline/update.py`, by this command:

- `pixi run python -m tests.baseline.record --add`: write the new keys only; fail when an old
  key differs or is gone.
- `pixi run python -m tests.baseline.record --update PREFIX [PREFIX ...]`: write again only the
  keys below the prefixes that the plan of the task names; fail with the list when a key
  outside them differs, is new or is gone. Nothing is written when it fails.
- `--dry-run`: give the counts (changed, new, gone) by prefix and write nothing.

`--craft NAME ...` records only these crafts (the other crafts of the file are not read and do
not change). `--no-flight` does not record the keys of `SLOW_PREFIXES` (the reference flights
and the Warp keys); the keys of the file below them are then not compared and do not change. `--out PATH` writes the record of the run
to PATH (to compare two runs); `--npz DIR` also writes one `.npz` of the values of each craft (a
None is not in the file);
`--keys PREFIX ...` keeps only the keys below these prefixes for `--out` and `--npz`.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.definition.parts import LiftingPart
from hydrosandbox.definition.shape import Shape
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.mesh.loft import loft
from hydrosandbox.sim.trim import ROW_ORDER
from tests.baseline import adapter, update
from tests.baseline.adapter import LAYOUT_OBJECTS, OBJECT_FIELDS, SITE_FIELDS
from tests.baseline.crafts import (
    ACTUATED,
    ACTUATOR_LIMITS,
    APPENDAGE_CASES,
    HEIGHTS,
    MOVED,
    PROPELLED,
    RESULT_CASES,
    STATICS,
    TRIMS,
    WARP_LINEAR,
    WARP_MARCHES,
    WARP_TRIMS,
    WARP_VISCOUS,
    crafts,
    store,
    tables,
    with_actuator_limits,
)
from tests.wave_fixture import use_coarse_table

JSON_PATH = Path(__file__).with_name("typed_crafts.json")

type Value = NDArray[Any] | str | int | float | bool | None

NU = (6.0, 0.3, 0.2, 0.02, 0.03, 0.04)
"""The body velocity of the captive solves and of the propellers: u, v, w (m/s), p, q, r
(rad/s)."""

FRAME_ARRAYS = ("edge", "chord_m", "twist_rad", "m", "u0", "sigma", "kappa", "lateral")
"""The 8 arrays of a `StationFrames` record."""

FLIGHT_PREFIXES = ("sim/trim", "sim/advance")
"""The key prefixes of `flight_arrays`: a trim and a time march on the reference engine."""


WARP_PREFIXES = ("sim/warp",)
"""The key prefix of `warp_arrays`: a trim and a linear model on the Warp engine."""

SLOW_PREFIXES = FLIGHT_PREFIXES + WARP_PREFIXES
"""The keys that `arrays` does not make (their own tests: the reference flight with the mark
`reference_slow`, the Warp keys with the mark `gpu`)."""

STEPS = 5
"""The steps of the time march from the trim."""

JOINT_LOAD_STEPS = (1, 5)
"""The steps after which the joint loads are recorded."""

FLIGHT = (hs.flight.surge, hs.flight.sway, hs.flight.heave, hs.flight.roll_rate,
          hs.flight.pitch_rate, hs.flight.yaw_rate, hs.flight.roll, hs.flight.pitch,
          hs.flight.speed)
"""The flight quantities of a state and of the outputs of a step."""

VELOCITIES = FLIGHT[:6]


def shape_arrays(part: LiftingPart, shape: Shape | None = None) -> dict[str, Value]:
    """The span measure and the station rule of `part`, by a key below `shape/<part>/`. This is
    the one block of the recorder that asks the shape of the part. It reads the calls of the
    `Shape` interface: of `shape`, the shape that the mesh read (`Mesh.shape_of(part)`), else of
    `part.shape`. A typed and a spline shape are the shape of the part (`Shape.sampled` gives them
    back); a solid shape is the blend of its chosen cuts (stage 3, Task 9: the exact solid shape
    cuts at each asked place, and a place within micrometres of the seam of the kitefoil
    stabiliser is not an airfoil). Only for a typed shape (`TypedShape`) it also reads the
    frames, which no other kind has (`shape/<part>/frames/...`). The keys keep the names of the
    functions of stage 0."""
    shape = part.shape if shape is None else shape
    stations = shape.stations
    found: dict[str, Value] = {
        "station_eta": stations,
        "mean_chord_m": shape.mean_chord_m,
        "length_m": shape.length_m,
    }
    if isinstance(shape, TypedShape):
        frames = shape.frames
        for name in FRAME_ARRAYS:
            found[f"frames/{name}"] = getattr(frames, name)
        found["frames/c"] = frames.c()
        found["frames/u"] = frames.u()
    eta = np.union1d(np.linspace(0, 1, 17), stations)
    x = np.linspace(0, 1, 9)
    s = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 21)))
    nodes, upper = shape.mean_surface(eta, x)
    found["mean_surface/nodes"] = nodes
    found["mean_surface/upper"] = upper
    upper_side, lower_side = shape.surface(eta, s)
    found["surface/upper"] = upper_side
    found["surface/lower"] = lower_side
    for fraction in (0.0, 0.25, 1.0):
        found[f"station_points/{fraction!r}"] = shape.chord_line(stations, fraction)
    return found


def digest(array: NDArray[Any]) -> str:
    """The SHA-256 of `dtype.str`, the shape and `tobytes()` of the C-contiguous `array`."""
    contiguous = np.array(array, order="C")
    if contiguous.dtype.hasobject:
        raise TypeError(f"recorder: an array of objects has no digest, dtype {contiguous.dtype}")
    found = hashlib.sha256()
    found.update(contiguous.dtype.str.encode())
    found.update(repr(contiguous.shape).encode())
    found.update(contiguous.tobytes())
    return found.hexdigest()


def stored(value: Value) -> object:
    """The JSON form of a value: the digest of an array, `repr` of a float, else the value."""
    if isinstance(value, np.ndarray):
        return digest(value)
    if isinstance(value, float):
        return repr(float(value))
    return value


def _walk(found: dict[str, Value], key: str, value: object) -> None:
    """Put each array, number and text of `value` in `found`, below `key`. A dataclass and a
    named tuple give one key for each field, a tuple one key for each item. A numpy scalar is a
    Python number. Another type is an error of the recorder."""
    if value is None or isinstance(value, np.ndarray | str):
        found[key] = value
    elif isinstance(value, bool | np.bool_):
        found[key] = bool(value)
    elif isinstance(value, int | np.integer):
        found[key] = int(value)
    elif isinstance(value, float | np.floating):
        found[key] = float(value)
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        skipped = OBJECT_FIELDS.get(type(value), ()) + SITE_FIELDS.get(type(value), ())
        for field in dataclasses.fields(value):
            if field.name not in skipped:
                _walk(found, f"{key}/{field.name}", getattr(value, field.name))
    elif isinstance(value, tuple) and hasattr(value, "_fields"):
        for name in value._fields:  # pyright: ignore[reportAttributeAccessIssue]
            _walk(found, f"{key}/{name}", getattr(value, name))
    elif isinstance(value, tuple):
        for index, item in enumerate(value):  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
            _walk(found, f"{key}/{index}", item)
    else:
        raise TypeError(f"recorder: {key} is a {type(value).__name__}, not a value to record")


def _document(found: dict[str, Value], key: str, value: object) -> None:
    """Put each value of a JSON document (dicts, lists and plain values) in `found`, below `key`.
    A `declared_at` key is not recorded (a site)."""
    if isinstance(value, dict):
        for name, item in value.items():  # pyright: ignore[reportUnknownVariableType]
            if name != "declared_at":
                _document(found, f"{key}/{name}", item)
    elif isinstance(value, list):
        for index, item in enumerate(value):  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
            _document(found, f"{key}/{index}", item)
    else:
        _walk(found, key, value)


def _bends(found: dict[str, Value], part: LiftingPart) -> None:
    """`loft` with the two ends only: the eta of each bent station that it refuses as
    missing, or "not refused". Only for a part with 3 own stations or more (`Shape.stations`:
    a station between the two ends; a typed shape has one station at each section, so this is
    the part with 3 sections or more of before)."""
    if len(part.shape.stations) < 3:
        return
    try:
        loft(part, around=8, eta=[0.0, 1.0])
    except hs.InvalidDefinition as error:
        found[f"bends/{part.name}"] = "refused"
        _walk(found, f"bends/{part.name}/missing", tuple(cast(list[float], error.data["missing"])))
    else:
        found[f"bends/{part.name}"] = "not refused"


def _layout(found: dict[str, Value], lay: Any) -> None:
    for field in dataclasses.fields(lay):
        if field.name not in LAYOUT_OBJECTS:
            _walk(found, f"layout/{field.name}", getattr(lay, field.name))


def _mesh(found: dict[str, Value], made: hs.Mesh) -> None:
    for name, lat in made.lattices.items():
        _walk(found, f"mesh/lattice/{name}", lat)
    for name, made_loft in made.lofts.items():
        _walk(found, f"mesh/loft/{name}", made_loft)
    _walk(found, "mesh/junctions", made.junctions)
    _walk(found, "mesh/junction_notes", made.junction_notes)
    _walk(found, "mesh/snapped_ends", made.snapped_ends)
    for result in made.report.results:
        key = f"mesh/gate/{result.name}/{result.part}"
        if f"{key}/value" in found:
            raise ValueError(f"recorder: two gate results {key}")
        found[f"{key}/value"] = float(result.value)
        found[f"{key}/passed"] = bool(result.passed)
        found[f"{key}/limit"] = result.limit
        found[f"{key}/message"] = result.message


def _captive(found: dict[str, Value], key: str, lay: Any, strips: Any = None,
             angles: Any = None, lift: Any = None, surface: str = "none",
             height_m: float | None = None) -> None:
    solved = adapter.captive(lay, np.array(NU), strips, angles, lift, surface, height_m)
    _walk(found, key, solved)
    for index, name in enumerate(lay.part_names):
        found[f"{key}/wrench/{name}"] = solved.loads.part_wrench[index]


def _statics(found: dict[str, Value], name: str, craft: adapter.Craft, made: hs.Mesh) -> None:
    """The static loads of `crafts.STATICS[name]`: for each case, the masses, the volumes, the
    weight and the buoyancy wrenches at its roll and pitch, and the rigid mass matrix."""
    for case, (angles, roll, pitch) in STATICS.get(name, {}).items():
        key = f"sim/statics/{case}"
        rigid, others = adapter.masses(craft, angles)
        _walk(found, f"{key}/mass/body", rigid)
        for part, load in others.items():
            _walk(found, f"{key}/mass/{part}", load)
        for part, load in adapter.volumes(craft, made, angles).items():
            _walk(found, f"{key}/volume/{part}", load)
        found[f"{key}/weight"] = adapter.weight(craft, angles, roll, pitch)
        found[f"{key}/buoyancy"] = adapter.buoyancy(craft, made, angles, roll, pitch, 1025.0)
        found[f"{key}/mass_matrix"] = adapter.mass_matrix(craft, angles)


def _actuators(found: dict[str, Value], name: str, craft: adapter.Craft) -> None:
    """One step of the actuators of `crafts.ACTUATED[name]` (some commands outside the limits)."""
    if name not in ACTUATED:
        return
    commands, angles, speeds = ACTUATED[name]
    step = adapter.actuators(craft, commands, angles, speeds, adapter.DT_S)
    for thing, value in step.angles.items():
        found[f"sim/actuators/angle/{thing}"] = value
    for thing, value in step.rates.items():
        found[f"sim/actuators/rate/{thing}"] = value
    for thing, value in step.speeds.items():
        found[f"sim/actuators/speed/{thing}"] = value
    found["sim/actuators/lines"] = step.lines


def _actuator_limits(found: dict[str, Value], name: str, craft: adapter.Craft) -> None:
    """The limits and one step of the actuators of `crafts.ACTUATOR_LIMITS[name]`: the craft
    made again with actuators that have limits of their own inside the travel."""
    if name not in ACTUATOR_LIMITS:
        return
    limits, commands, angles, speeds = ACTUATOR_LIMITS[name]
    limited = with_actuator_limits(craft, limits)
    for thing in adapter.moved(limited):
        _walk(found, f"sim/actuator_limits/limits/{thing}",
              adapter.actuator_limits_of(limited, thing))
    step = adapter.actuators(limited, commands, angles, speeds, adapter.DT_S)
    for thing, value in step.angles.items():
        found[f"sim/actuator_limits/angle/{thing}"] = value
    for thing, value in step.rates.items():
        found[f"sim/actuator_limits/rate/{thing}"] = value
    for thing, value in step.speeds.items():
        found[f"sim/actuator_limits/speed/{thing}"] = value
    found["sim/actuator_limits/lines"] = step.lines


def _propulsion(found: dict[str, Value], name: str, craft: adapter.Craft) -> None:
    """The loads of the propellers of `crafts.PROPELLED[name]` at the body velocity `NU`."""
    if name not in PROPELLED:
        return
    angles, speeds = PROPELLED[name]
    loads, lines = adapter.propulsion(craft, NU, angles, speeds, 1025.0)
    for prop, fields in loads.items():
        for field, value in fields.items():
            _walk(found, f"sim/propulsion/{prop}/{field}", value)
    found["sim/propulsion/lines"] = lines


def _moved_things(found: dict[str, Value], craft: adapter.Craft) -> None:
    """The order of the commands, and the limits and the time constant of each moved thing."""
    for index, thing in enumerate(adapter.moved(craft)):
        found[f"sim/order/commands/{index}"] = f"command/{thing}"
        _walk(found, f"sim/limits/{thing}", adapter.limits_of(craft, thing))
        found[f"sim/time_constant/{thing}"] = adapter.time_constant_of(craft, thing)


def _layout_signals(found: dict[str, Value], craft: adapter.Craft, lay: Any) -> None:
    """The key text of each joint signal and of each flap signal of the layout, in its order;
    the name of the frame of each rigid group of the layout, in its order
    (`layout/group_frames/<i>`). These values are the frame names as the craft gives them (the
    names of its joints and mounts, or `body`), not neutral names: the adapter does not map
    them. Today each joint name is equal to its neutral name; a craft that renames a joint or a
    mount moves these keys."""
    for field, texts in adapter.layout_signals(craft, lay).items():
        for index, text in enumerate(texts):
            found[f"layout/{field}/{index}"] = text
    for index, frame in enumerate(adapter.layout_frames(lay)):
        found[f"layout/group_frames/{index}"] = frame


def _captive_moved(found: dict[str, Value], name: str, craft: adapter.Craft, lay: Any,
                   surface: str = "none") -> None:
    """The captive solve at the angles of `crafts.MOVED[name]`, for a craft with a joint or a
    flap. Each turned thing must have an angle that is not 0 there. `surface`: the free-surface
    setting of the solve of the craft (the height of `crafts.HEIGHTS`)."""
    things = adapter.turned(craft)
    if not things:
        return
    angles = MOVED.get(name, {})
    zero = [thing for thing in things if angles.get(thing, 0.0) == 0.0]
    if zero:
        raise ValueError(f"recorder: crafts.MOVED[{name!r}] has no angle for {', '.join(zero)}")
    _captive(found, "captive/moved", lay, angles=adapter.angles_by_name(craft, angles),
             surface=surface, height_m=HEIGHTS.get(name))


def _appendage_loads(found: dict[str, Value], name: str, craft: adapter.Craft, made: hs.Mesh,
                     lay: Any, section_tables: adapter.Tables | None) -> None:
    """The junction and pod wrenches of `crafts.APPENDAGE_CASES[name]` at the body velocity
    `NU`, with the viscous record of the section tables of the craft."""
    cases = APPENDAGE_CASES.get(name, ())
    if cases and section_tables is None:
        raise ValueError(f"recorder: {name} has appendage cases and no section tables")
    for case in cases:
        angles = {} if case == "rest" else MOVED[name]
        assert section_tables is not None
        _walk(found, f"sim/appendage_loads/{case}",
              adapter.appendage_loads_of(craft, made, lay, NU, angles, section_tables))


def arrays(name: str) -> dict[str, Value]:
    """The values of the craft `name` of `crafts()`, by key, with no key of `flight_arrays`
    (module docstring)."""
    craft, plan = crafts()[name]()
    found: dict[str, Value] = {}
    made = adapter.mesh(craft, plan, store(name))
    hard = adapter.hard_points_of(craft)
    for part in adapter.lifting_parts(craft):
        for key, value in shape_arrays(part, made.shape_of(part)).items():
            _walk(found, f"shape/{part.name}/{key}", value)
        found[f"shape/{part.name}/hard_points"] = hard[part.name]
        _bends(found, part)
        _walk(found, f"loft_default/{part.name}", loft(part))
    for key, value in adapter.mesh_ids(made).items():
        found[f"ids/{key}"] = value
    for key, value in adapter.plan_items(made):
        _walk(found, f"plan/{key}", value)
    _mesh(found, made)
    _document(found, "describe", adapter.describe_document(craft, plan))
    for key, point in adapter.points(craft).items():
        found[f"points/{key}"] = point
    lay = adapter.solver_layout(craft, made)
    _layout(found, lay)
    # The notes are health lines: the keys hold the text of each note (design 19.46, the gate).
    items = adapter.appendage_items(craft, made, lay)
    _walk(found, "appendages",
          dataclasses.replace(items, notes=tuple(line.text for line in items.notes)))
    surface, height = adapter.surface_of(plan), HEIGHTS.get(name)
    _captive(found, "captive/plain", lay, surface=surface, height_m=height)
    section_tables = tables(name)
    if section_tables is not None:
        strips, notes = adapter.strip_tables_of(craft, lay, section_tables)
        found["tables/strip_table"] = strips.strip_table
        found["tables/strip_mix"] = strips.strip_mix
        _walk(found, "tables/notes", tuple(line.text for line in notes))
        _captive(found, "captive/tables", lay, strips,
                 lift=adapter.strip_lift_of(craft, lay, section_tables, strips),
                 surface=surface, height_m=height)
    _statics(found, name, craft, made)
    _actuators(found, name, craft)
    _actuator_limits(found, name, craft)
    _propulsion(found, name, craft)
    _moved_things(found, craft)
    _layout_signals(found, craft, lay)
    _captive_moved(found, name, craft, lay, surface)
    _appendage_loads(found, name, craft, made, lay, section_tables)
    _results(found, name, craft, made, section_tables)
    return found


def _key(names: Mapping[Any, str], handle: Any) -> str:
    """The key text of `handle`: the neutral name of a handle of a moved thing, else
    `flight/<name>` of a flight quantity or of the height (the pin of a trim with a free
    surface)."""
    if handle in names:
        return names[handle]
    pins = (*FLIGHT, hs.flight.height)
    if handle in pins or str(handle) in {str(q) for q in pins}:
        return f"flight/{handle}"
    raise KeyError(f"recorder: no key for the handle {handle}")


def _trim(found: dict[str, Value], key: str, names: Mapping[Any, str], craft: adapter.Craft,
          solved: hs.Trim) -> None:
    for handle, value in solved.values.items():
        found[f"{key}/{_key(names, handle)}"] = float(value)
        found[f"{key}/role/{_key(names, handle)}"] = str(solved.roles[handle])
    for handle, value in solved.straight_wake.items():
        found[f"{key}/straight_wake/{_key(names, handle)}"] = float(value)
    for thing in adapter.turned(craft):
        found[f"{key}/angle/{thing}"] = float(solved.angles[adapter.angle_of(craft, thing)])
    for thing in adapter.spun(craft):
        signal = adapter.speed_of(craft, thing)
        if signal in solved.speeds:
            found[f"{key}/speed/{thing}"] = float(solved.speeds[signal])
    found[f"{key}/nu"] = solved.nu
    for row in ROW_ORDER:
        found[f"{key}/row/{row}"] = solved.row_left(row)
        found[f"{key}/tolerance/{row}"] = solved.tolerance_of(row)
    found[f"{key}/steps"] = solved.steps
    found[f"{key}/corrections"] = solved.corrections
    found[f"{key}/fall_back"] = solved.fall_back
    found[f"{key}/thrust_needed_n"] = solved.thrust_needed_n
    found[f"{key}/weight_n"] = solved.weight_n
    found[f"{key}/weight_at_m"] = solved.weight_at_m
    found[f"{key}/buoyancy_n"] = solved.buoyancy_n
    found[f"{key}/buoyancy_at_m"] = solved.buoyancy_at_m
    found[f"{key}/conditioning"] = solved.conditioning
    found[f"{key}/weakest"] = _key(names, solved.weakest)
    for index, handle in enumerate(solved.values):
        found[f"{key}/order/{index}"] = _key(names, handle)
    for part, value in adapter.buoyancy_of(solved, craft).items():
        found[f"{key}/buoyancy_of/{part}"] = value
    found[f"{key}/lines"] = len(solved.health)


def _state(found: dict[str, Value], key: str, names: Mapping[Any, str], craft: adapter.Craft,
           values: Any) -> None:
    """Each flight quantity and each angle, rate and speed of a moved thing of `values` (a
    `State` or an `Outputs`)."""
    for quantity in FLIGHT:
        found[f"{key}/flight/{quantity}"] = float(values[quantity])
    for thing in adapter.turned(craft):
        for signal in (adapter.angle_of(craft, thing), adapter.rate_of(craft, thing)):
            found[f"{key}/{names[signal]}"] = float(values[signal])
    for thing in adapter.spun(craft):
        signal = adapter.speed_of(craft, thing)
        found[f"{key}/{names[signal]}"] = float(values[signal])


def _linear(found: dict[str, Value], key: str, names: Mapping[Any, str], sim: hs.Simulator,
            solved: hs.Trim) -> None:
    """The Jacobian and the linear model of `solved`, below `key`. The matrices are by position:
    the columns and the inputs are in the order of the servos and the shafts of today (ruling
    T9); `columns/<i>` and `inputs/<i>` give the key text of each."""
    jac = adapter.jacobian(sim, solved)
    found[f"{key}/jacobian/matrix"] = jac.matrix
    found[f"{key}/jacobian/spread"] = jac.spread
    found[f"{key}/jacobian/steps"] = jac.steps
    for index, column in enumerate(jac.columns):
        found[f"{key}/jacobian/columns/{index}"] = _key(names, column)
    model = adapter.linear(solved, jac)
    found[f"{key}/linear/a"] = model.a
    found[f"{key}/linear/b"] = model.b
    found[f"{key}/linear/eigenvalues"] = model.eigenvalues
    for index, state in enumerate(model.states):
        found[f"{key}/linear/states/{index}"] = _key(names, state)
    for index, signal in enumerate(model.inputs):
        found[f"{key}/linear/inputs/{index}"] = _key(names, signal)


def _march(found: dict[str, Value], key: str, names: Mapping[Any, str], sim: hs.Simulator,
           craft: adapter.Craft, solved: hs.Trim, change: Callable[[Any], Any], steps: int,
           joint_load_steps: tuple[int, ...]) -> None:
    """The time march from `solved`, below `key`: the state at the trim (`start/...`), then
    `steps` steps with the command `change(command of the trim)`; the joint load of each jointed
    thing after each step of `joint_load_steps`."""
    state = adapter.start(sim, solved)
    start = f"{key}/start"
    _state(found, start, names, craft, state)
    found[f"{start}/step_inertia"] = state.step_inertia.matrix
    found[f"{start}/mass_added"] = state.mass_added.matrix
    base = adapter.command(sim, solved)
    for thing in adapter.moved(craft):
        found[f"{start}/command/{thing}"] = base[adapter.command_of(craft, thing)]
    stepped = change(base)
    push = adapter.outside(sim, solved)
    for number in range(1, steps + 1):
        out = adapter.advance(sim, state, stepped, push)
        step = f"{key}/step{number}"
        found[f"{step}/stepped"] = out.stepped
        found[f"{step}/time_s"] = out.time_s
        _state(found, step, names, craft, out)
        for quantity in VELOCITIES:
            found[f"{step}/acceleration/{quantity}"] = out.acceleration_of(quantity)
        for row, value in out.held_wrench.items():
            found[f"{step}/held_wrench/{row}"] = float(value)
        found[f"{step}/mass_rigid"] = out.mass_rigid.matrix
        found[f"{step}/mass_added"] = out.mass_added.matrix
        found[f"{step}/position_m"] = state.position_m
        found[f"{step}/attitude"] = state.attitude
        found[f"{step}/steps"] = state.steps
        found[f"{step}/lines"] = len(out.health)
        for part, fields in adapter.part_loads(out, craft).items():
            for field, value in fields.items():
                _walk(found, f"{step}/loads/{part}/{field}", value)
        if number in joint_load_steps:
            for thing in adapter.jointed(craft):
                _walk(found, f"{step}/joint_load/{thing}", adapter.joint_load(out, craft, thing))


def warp_arrays(name: str) -> dict[str, Value]:
    """The keys of `WARP_PREFIXES` of the craft `name` of `crafts.WARP_TRIMS`, on the Warp engine
    (`adapter.WARP`): `sim/warp/trim/...` (the keys of `sim/trim/...`), for a craft of
    `crafts.WARP_LINEAR` `sim/warp/jacobian/...` and `sim/warp/linear/...`, and for a craft of
    `crafts.WARP_MARCHES` `sim/warp/advance/...` (after the linear model)."""
    craft, plan = crafts()[name]()
    made = adapter.mesh(craft, plan, store(name))
    sim = adapter.build(craft, made, adapter.settings(adapter.dt_of(plan)), adapter.WARP)
    names = adapter.neutral_names(craft)
    found: dict[str, Value] = {}
    solved = adapter.trim(sim, craft, WARP_TRIMS[name])
    _trim(found, "sim/warp/trim", names, craft, solved)
    if name in WARP_LINEAR:
        _linear(found, "sim/warp", names, sim, solved)
    if name in WARP_MARCHES:
        march = WARP_MARCHES[name]

        def change(base: Any) -> Any:
            found_command = adapter.set_command(craft, base, march.commands)
            if march.step is None:
                return found_command
            return adapter.stepped_command(craft, found_command, *march.step)

        _march(found, "sim/warp/advance", names, sim, craft, solved, change, march.steps,
               march.joint_load_steps)
    if name in WARP_VISCOUS:
        _viscous_flight(found, "sim/warp/viscous", name, craft, made, WARP_VISCOUS[name],
                        adapter.WARP)
    return found


def _viscous_flight(found: dict[str, Value], key: str, name: str, craft: adapter.Craft,
                    made: hs.Mesh, case: adapter.TrimCase, engine: str) -> None:
    """The trim of `case` with the section tables of the craft `name` (`crafts.tables`, the
    setting "tripped" of `hs.Solve`) on `engine`, then the time march of `STEPS` steps with the
    command step of `case`: the keys of `_trim` below `<key>/trim` and of `_march` below
    `<key>/advance`."""
    section_tables = tables(name)
    if section_tables is None:
        raise ValueError(f"recorder: {name} has a viscous flight and no section tables")
    step = case.step
    if step is None:
        raise ValueError(f"recorder: the viscous trim case of {name} has no command step")
    sim = adapter.build(craft, made, adapter.settings(adapter.dt_of(made.solve), section_tables),
                        engine)
    names = adapter.neutral_names(craft)
    solved = adapter.trim(sim, craft, case)
    _trim(found, f"{key}/trim", names, craft, solved)
    _march(found, f"{key}/advance", names, sim, craft, solved,
           lambda base: adapter.stepped_command(craft, base, *step), STEPS, JOINT_LOAD_STEPS)


def _result(found: dict[str, Value], key: str, craft: adapter.Craft, result: hs.Result) -> None:
    """The values of `result` below `key`: `time_s` (None for a settled result), the total
    wrench, the loads of each part (`adapter.result_loads`), the centre of gravity, the wrench of
    the craft (`wrench_total`) and of each part about the body origin and about the centre of
    gravity (`Result.wrench`), and the count of health lines. A `Result` has no joint load: the
    joint loads are those of a step of `advance` (`sim/advance`, `sim/warp/advance`)."""
    found[f"{key}/time_s"] = result.time_s
    found[f"{key}/total_wrench_body"] = result.total_wrench_body
    for part, fields in adapter.result_loads(result, craft).items():
        for field, value in fields.items():
            found[f"{key}/loads/{part}/{field}"] = value
    found[f"{key}/cg_m"] = adapter.result_cg(result)
    for about in adapter.ABOUT:
        for field, value in adapter.result_wrench(result, None, about).items():
            found[f"{key}/wrench_total/{about}/{field}"] = value
        for part in adapter.result_parts(craft):
            for field, value in adapter.result_wrench(result, part, about).items():
                found[f"{key}/wrench/{part.name}/{about}/{field}"] = value
    found[f"{key}/lines"] = adapter.result_lines(result)


def _results(found: dict[str, Value], name: str, craft: adapter.Craft, made: hs.Mesh,
             section_tables: adapter.Tables | None) -> None:
    """The cases through the simulator of `crafts.RESULT_CASES[name]`, on the reference engine
    with the section tables of the craft: `sim/result/captive/...` (one captive case at the body
    velocity `NU` and the angles of the case) and `sim/result/prescribed/...` (a prescribed case
    of the steps of the case at the same held velocity and angles), the keys of `_result`. With a
    free surface the cases have the height of `crafts.HEIGHTS` and the pitch of
    `adapter.level_pitch` (decision D3). About 1 s for each craft (measured 2026-12-03)."""
    if name not in RESULT_CASES:
        return
    angles, steps = RESULT_CASES[name]
    sim = adapter.build(craft, made, adapter.settings(adapter.dt_of(made.solve), section_tables))
    height = HEIGHTS.get(name) if adapter.surface_of(made.solve) != "none" else None
    _result(found, "sim/result/captive", craft,
            adapter.captive_result(sim, craft, NU, angles, height))
    _result(found, "sim/result/prescribed", craft,
            adapter.prescribed_result(sim, craft, NU, angles, steps, height))


def flight_arrays(name: str) -> dict[str, Value]:
    """The keys of `FLIGHT_PREFIXES` of the craft `name` of `crafts.TRIMS` (module docstring),
    on the reference engine."""
    case = TRIMS[name]
    craft, plan = crafts()[name]()
    made = adapter.mesh(craft, plan, store(name))
    sim = adapter.build(craft, made, adapter.settings(adapter.dt_of(plan)))
    names = adapter.neutral_names(craft)
    found: dict[str, Value] = {}
    solved = adapter.trim(sim, craft, case)
    _trim(found, "sim/trim", names, craft, solved)
    step = case.step
    if step is None:
        raise ValueError(f"recorder: the trim case of {name} has no command step")
    _march(found, "sim/advance", names, sim, craft, solved,
           lambda base: adapter.stepped_command(craft, base, *step), STEPS, JOINT_LOAD_STEPS)
    return found


def record_of(name: str, flight: bool = True) -> dict[str, Value]:
    """Each key of the craft `name`: `arrays(name)`, then (with `flight`) `flight_arrays(name)`
    for a craft of `crafts.TRIMS` and `warp_arrays(name)` for a craft of `crafts.WARP_TRIMS`."""
    found = arrays(name)
    if flight and name in TRIMS:
        start = time.perf_counter()
        found.update(flight_arrays(name))
        print(f"{name}: flight keys {time.perf_counter() - start:.1f} s", flush=True)
    if flight and name in WARP_TRIMS:
        start = time.perf_counter()
        found.update(warp_arrays(name))
        print(f"{name}: warp keys {time.perf_counter() - start:.1f} s", flush=True)
    return found


def _kept(found: Mapping[str, Value], prefixes: list[str] | None) -> dict[str, Value]:
    if not prefixes:
        return dict(found)
    return {key: value for key, value in found.items() if update.under(key, prefixes)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--add", action="store_true",
                      help=f"write the new keys into {JSON_PATH.name}; fail when an old key "
                           "differs or is gone")
    mode.add_argument("--update", nargs="+", metavar="PREFIX",
                      help=f"write again the keys below these prefixes into {JSON_PATH.name}; "
                           "fail when a key outside them differs, is new or is gone")
    parser.add_argument("--remove", nargs="+", metavar=("CRAFT", "PREFIX"),
                        help=f"delete the keys of the craft CRAFT below the prefixes (frozen "
                             f"families too) from {JSON_PATH.name}, alone or with --update; "
                             "fail when any other key differs, is new or is gone; needs "
                             "--ruling; writes the record to rulings.md")
    parser.add_argument("--change", nargs="+", metavar="PREFIX",
                        help=f"write the new values of the keys below these prefixes (frozen "
                             f"families too) into {JSON_PATH.name}; fail when a key below them "
                             "is new or gone, or when a key outside them differs, is new or is "
                             "gone; needs --ruling; writes the record (with a digest of each "
                             "changed craft) to rulings.md; cannot be used with --add, --update "
                             "or --remove")
    parser.add_argument("--ruling", metavar="TEXT",
                        help="with --remove or --change: the text of the ruling")
    parser.add_argument("--dry-run", action="store_true",
                        help="with --add, --update or --remove: give the counts, write nothing")
    parser.add_argument("--craft", nargs="+", metavar="NAME", help="only these crafts")
    parser.add_argument("--no-flight", action="store_true",
                        help="do not record the slow keys (SLOW_PREFIXES); the keys of the "
                             "file below them are not compared and do not change")
    parser.add_argument("--out", type=Path, help="write the record of this run here (JSON)")
    parser.add_argument("--npz", type=Path, help="also write one .npz of each craft here")
    parser.add_argument("--keys", nargs="+", metavar="PREFIX",
                        help="with --out or --npz: keep only the keys below these prefixes")
    args = parser.parse_args(argv)
    use_coarse_table()  # plan ruling P3: the keys of the tests use the coarse wave table
    if args.dry_run and not (args.add or args.update or args.remove or args.change):
        parser.error("--dry-run needs --add, --update, --remove or --change")
    if args.change is not None and (args.add or args.update or args.remove):
        parser.error("--change cannot be used with --add, --update or --remove")
    if args.change is not None and not (args.ruling and args.ruling.strip()):
        parser.error("--change needs --ruling")
    if args.remove is not None and (args.add or len(args.remove) < 2):
        parser.error("--remove takes a craft and one prefix or more, and no --add")
    if args.ruling is not None and args.remove is None and args.change is None:
        parser.error("--ruling needs --remove or --change")
    names = list(crafts()) if args.craft is None else args.craft
    unknown = [name for name in names if name not in crafts()]
    if unknown:
        parser.error(f"no craft {', '.join(unknown)}; the crafts are {', '.join(crafts())}")
    if args.npz is not None:
        args.npz.mkdir(parents=True, exist_ok=True)
    record: dict[str, dict[str, object]] = {}
    begin = time.perf_counter()
    for name in names:
        start = time.perf_counter()
        found = record_of(name, flight=not args.no_flight)
        print(f"{name}: {len(found)} keys, {time.perf_counter() - start:.1f} s", flush=True)
        record[name] = {key: stored(value) for key, value in found.items()}
        if args.npz is not None:
            kept: dict[str, Any] = {
                key: np.asarray(value)
                for key, value in _kept(found, args.keys).items() if value is not None
            }
            np.savez(args.npz / f"{name}.npz", **kept)
    print(f"all: {time.perf_counter() - begin:.1f} s", flush=True)
    if args.out is not None:
        out = {name: _kept(values, args.keys) for name, values in record.items()}  # pyright: ignore[reportArgumentType]
        args.out.write_text(json.dumps(out, indent=1) + "\n")
        print(args.out)
    if args.add or args.update or args.remove or args.change:
        skipped = SLOW_PREFIXES if args.no_flight else ()
        remove = None if args.remove is None else (args.remove[0], args.remove[1:])
        prefixes = (args.update if args.update or args.add
                    else ([] if remove or args.change else None))
        return update.apply(JSON_PATH, record, prefixes=prefixes, dry_run=args.dry_run,
                            skipped=skipped, remove=remove, ruling=args.ruling,
                            change=args.change, known=tuple(crafts()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
