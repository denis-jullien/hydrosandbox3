"""The recorder of the baseline of the typed crafts (stage 1 of the craft in Python, Task 1).

`arrays(name)` gives the values that the geometry of the craft `name` of `crafts()` gives, by a
key such as `mesh/lattice/front_foil/nodes`:

- `shape/<part>/...`: the span measure and the station rule of each lifting part
  (`shape_arrays`), and `shape/<part>/hard_points` with the junction stations of the parts;
- `bends/<part>`: for a part with 3 sections or more, `loft` with the two ends only: "refused"
  with the `eta` of each missing bent station, or "not refused";
- `loft_default/<part>/...`: `loft(part)` with no `eta` (the section stations);
- `ids/vessel` and `ids/plan`: the vessel id and the plan id of the mesh;
- `plan/...`: each setting of the plan and each part plan, with no site;
- `import/deviation/<part>/...`: each deviation of the import report, with no site and no
  reference text;
- `mesh/...`: each array and number of each lattice, each loft and each junction record of the
  mesh, the snapped ends and the junction notes, and each field of each gate result;
- `describe/...`: each value of the document of `hs.describe(vessel, plan, report)`, with no
  `declared_at`;
- `points/...`: `hs.export.points`;
- `layout/...`: each array of the solver layout, and its part names;
- `appendages/...`: each number, text and array of `appendages`;
- `tables/...`: `strip_table`, `strip_mix` and the notes of `strip_tables`, for a craft with
  tables;
- `captive/plain/...` and `captive/tables/...`: each array of one captive solve of the reference
  engine, and the wrench of each part.

The mesh is `hs.mesh_unchecked`: some crafts of the tests fail a gate (`twin_elevators`, the
T and the tip plates). Each field of each gate result is in the record.

`digest(array)` is the SHA-256 of `dtype.str`, the shape and the bytes of the C-contiguous array.
The JSON keeps a text, an int and a bool as it is, a float as its `repr`, and None as null.

Command: `pixi run python -m tests.baseline.record --write` writes `typed_crafts.json`;
`--npz DIR` also writes one `.npz` of the values of each craft (a None is not in the file).
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.definition.parts import Foil, LiftingPart
from hydrosandbox.mesh.junctions import junction_stations
from hydrosandbox.mesh.lattice import hard_points
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.plan import mean_chord_m, segment_lengths_m, station_eta
from hydrosandbox.mesh.stations import mean_surface, station_frames, station_points, surface_loops
from hydrosandbox.sim.appendages import JunctionItem, PodItem, appendages
from hydrosandbox.sim.simulator import captive_solve, largest_span_m
from hydrosandbox.solver.drag_tables import strip_tables
from hydrosandbox.solver.layout import Layout, layout
from tests.baseline.crafts import crafts, import_report, tables

JSON_PATH = Path(__file__).with_name("typed_crafts.json")

type Value = NDArray[Any] | str | int | float | bool | None

NU = (6.0, 0.3, 0.2, 0.02, 0.03, 0.04)
"""The body velocity of the captive solves: u, v, w (m/s), p, q, r (rad/s)."""

FRAME_ARRAYS = ("edge", "chord_m", "twist_rad", "m", "u0", "sigma", "kappa", "lateral")
"""The 8 arrays of a `StationFrames` record."""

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


def shape_arrays(part: LiftingPart) -> dict[str, Value]:
    """The span measure and the station rule of `part`, by a key below `shape/<part>/`. This is
    the one block of the recorder that calls the functions of `mesh/stations.py` and the span
    functions of `mesh/plan.py`."""
    stations = station_eta(part)
    found: dict[str, Value] = {
        "station_eta": stations,
        "mean_chord_m": mean_chord_m(part),
        "length_m": float(np.sum(segment_lengths_m(part))),
    }
    frames = station_frames(part)
    for name in FRAME_ARRAYS:
        found[f"frames/{name}"] = getattr(frames, name)
    found["frames/c"] = frames.c()
    found["frames/u"] = frames.u()
    eta = np.union1d(np.linspace(0, 1, 17), stations)
    x = np.linspace(0, 1, 9)
    s = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 21)))
    nodes, upper = mean_surface(part, eta, x)
    found["mean_surface/nodes"] = nodes
    found["mean_surface/upper"] = upper
    upper_side, lower_side = surface_loops(part, eta, s)
    found["surface/upper"] = upper_side
    found["surface/lower"] = lower_side
    for fraction in (0.0, 0.25, 1.0):
        found[f"station_points/{fraction!r}"] = station_points(part, fraction)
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


def _plan(found: dict[str, Value], plan: hs.MeshPlan) -> None:
    """Each setting of `plan`, and each part plan by part name, with no site."""
    for field in dataclasses.fields(plan):
        if field.name == "plans":
            for part, part_plan in plan.plans:
                _walk(found, f"plan/part/{part}", part_plan)
        elif field.name not in SITE_FIELDS[hs.MeshPlan]:
            _walk(found, f"plan/{field.name}", getattr(plan, field.name))


def _bends(found: dict[str, Value], part: LiftingPart) -> None:
    """`loft` with the two ends only: the eta of each bent station that it refuses as
    missing, or "not refused". Only for a part with 3 sections or more."""
    if len(part.sections) < 3:
        return
    try:
        loft(part, around=8, eta=[0.0, 1.0])
    except hs.InvalidDefinition as error:
        found[f"bends/{part.name}"] = "refused"
        _walk(found, f"bends/{part.name}/missing", tuple(cast(list[float], error.data["missing"])))
    else:
        found[f"bends/{part.name}"] = "not refused"


def _layout(found: dict[str, Value], lay: Layout) -> None:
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


def _captive(found: dict[str, Value], key: str, lay: Layout, **options: Any) -> None:
    solved = captive_solve(lay, hs.Config(dt_s=0.005), np.array(NU), {}, largest_span_m(lay),
                           **options)
    _walk(found, key, solved)
    for index, name in enumerate(lay.part_names):
        found[f"{key}/wrench/{name}"] = solved.loads.part_wrench[index]


def arrays(name: str) -> dict[str, Value]:
    """The values of the craft `name` of `crafts()`, by key (module docstring)."""
    vessel, plan = crafts()[name]()
    found: dict[str, Value] = {}
    lifting = vessel.lifting_parts()
    junctions = junction_stations(lifting)
    for part in lifting:
        for key, value in shape_arrays(part).items():
            _walk(found, f"shape/{part.name}/{key}", value)
        flaps = part.flaps if isinstance(part, Foil) else ()
        found[f"shape/{part.name}/hard_points"] = np.array(
            hard_points(part, flaps, junctions[part.name]), dtype=np.float64)
        _bends(found, part)
        _walk(found, f"loft_default/{part.name}", loft(part))
    report = import_report(name, vessel)
    made = hs.mesh_unchecked(vessel, plan, import_report=report)
    found["ids/vessel"] = made.vessel_id
    found["ids/plan"] = made.plan.id
    _plan(found, made.plan)
    if report is not None:
        for deviation in report.deviations:
            _walk(found, f"import/deviation/{deviation.part}", deviation)
    _mesh(found, made)
    _document(found, "describe", hs.describe(vessel, plan, report).document())
    for key, point in hs.export.points(vessel).items():
        found[f"points/{key}"] = point
    lay = layout(vessel, made)
    _layout(found, lay)
    _walk(found, "appendages", appendages(vessel, made, lay))
    _captive(found, "captive/plain", lay)
    section_tables = tables(name)
    if section_tables is not None:
        strips, notes = strip_tables(vessel, lay, hs.Viscous(section_tables))
        found["tables/strip_table"] = strips.strip_table
        found["tables/strip_mix"] = strips.strip_mix
        _walk(found, "tables/notes", notes)
        _captive(found, "captive/tables", lay, tables=strips)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--write", action="store_true", help=f"write {JSON_PATH.name}")
    parser.add_argument("--npz", type=Path, help="also write one .npz of each craft here")
    args = parser.parse_args(argv)
    if args.npz is not None:
        args.npz.mkdir(parents=True, exist_ok=True)
    record: dict[str, dict[str, object]] = {}
    for name in crafts():
        start = time.perf_counter()
        found = arrays(name)
        print(f"{name}: {len(found)} keys, {time.perf_counter() - start:.1f} s", flush=True)
        record[name] = {key: stored(value) for key, value in found.items()}
        if args.npz is not None:
            kept: dict[str, Any] = {
                key: np.asarray(value) for key, value in found.items() if value is not None
            }
            np.savez(args.npz / f"{name}.npz", **kept)
    if args.write:
        JSON_PATH.write_text(json.dumps(record, indent=1) + "\n")
        print(JSON_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
