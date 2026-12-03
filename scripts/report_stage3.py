"""The report of stage 3 (design section 11; plan task 11): the MiniPOC and the kitefoil as craft
files against the frozen typed crafts of stage 2, step by step.

    pixi run python -m scripts.report_stage3 STORE_FOLDER [--fresh]

Run it from the root of the repository, in the default environment (`-m`: the script reads the
baseline cases of `tests/baseline`). It writes `docs/validation/stage3.md` and
`docs/validation/stage3.json`. The store folder keeps the cuts of the kitefoil, the made drag
tables, the jobs files and a cache of the records of a run (`--fresh` empties it); it is not a
folder of the repository. When a drag table is missing, the script writes the jobs file and stops
with the one command that makes the tables (NeuralFoil, the pixi environment `tables`), as
`hs.build` does for `tables="kept"`; run that command, then this script again.

The tooling of the comparison (one physical motion on two crafts, rulings W3 and W12) is in
`scripts/report_tools.py`.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

import numpy as np
from numpy.typing import ArrayLike

import hydrosandbox as hs
from hydrosandbox.cad import solid_file
from hydrosandbox.definition.parts import Body, flap_range
from hydrosandbox.definition.section_table import section_id
from hydrosandbox.errors import MissingKeys
from hydrosandbox.mesh.solve import KEPT
from hydrosandbox.sim.simulator import largest_span_m
from hydrosandbox.sim.trim import ROW_ORDER
from hydrosandbox.solver.drag_tables import strip_runs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.table_jobs import (
    RE_MARGINS,
    TableJob,
    kept_table,
    make_command,
    table_jobs,
    write_jobs,
)
from hydrosandbox.store import Store
from scripts.report_tools import (
    Array,
    Change,
    Variant,
    about_old_origin,
    captive_case,
    moved_craft,
    norm,
    rebuilt,
    turned_parts,
)
from tests.baseline import adapter
from tests.baseline.adapter import TrimCase
from tests.baseline.crafts import MINIPOC_TRIM, MOVED, RESULT_CASES
from tests.baseline.record import NU, digest

# The variants of the steps (ruling W12): made by this script from the craft files.

ROOT = Path(__file__).resolve().parents[1]
MINIPOC_FILE = ROOT / "vessels" / "minipoc" / "minipoc.py"
KITEFOIL_FILE = ROOT / "vessels" / "kitefoil" / "kitefoil.py"
MINIPOC_AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
KITEFOIL_AXES = hs.Axes(forward="-x", starboard="+y", down="-z")
MINIPOC_DR = (-0.85, 0.0, 0.135)
"""The body origin of the craft file (the CAD origin: the transom, on the base line) in the body
axes of the typed MiniPOC (whose origin is the CAD point (0.85, 0, 0.135))."""
KITEFOIL_DR = (0.0, -0.088, 0.0)
"""The body origin of the kitefoil craft file (the CAD origin) in the body axes of the typed
kitefoil (whose origin is the CAD point (0, 0.088, 0))."""
YAW = ("yaw_port", "yaw_stbd")
"""The joints whose axis points body up in the MiniPOC craft file and body down in the typed
MiniPOC: the same motion has the other sign of their angle and command."""
AFT_JOINTS = ("yaw_port", "rake_port", "yaw_stbd", "rake_stbd")
FRONT_PARTS = ("front_foil", "front_strut_port", "front_strut_stbd")


def craft_module(path: Path) -> Any:
    """The module of the craft file `path` (its functions `front_parts`, `craft`, `solve`)."""
    spec = importlib.util.spec_from_file_location(f"report_{path.stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"report: cannot read {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def half_mirror_file(folder: Path) -> tuple[Path, float]:
    """A copy of the front `.foil` file of the MiniPOC with its starboard half only, each element
    marked `DuplicatedAndReflected` with the name of its port twin: the reader makes the port half
    as the mirror of the starboard half about the plane y = 0 of the file (the rule of the aft
    file, `hydrosandbox.importers.gomboc`). The starboard half is moved in the file so that its
    root (the meet point of the two halves, file y -0.372) is on y = 0. Gives the path and the
    move in file y (m); the place of the file in the craft is moved back by it."""
    module = craft_module(MINIPOC_FILE)
    source = MINIPOC_FILE.parent / module.FRONT
    doc = json.loads(source.read_text(encoding="utf-8"))
    elements = {element["Name"]: element for element in doc["Elements"]}
    shift = -float(elements["WingIBStbd"]["Rondure"]["B"][0][0])
    kept = []
    for name, twin in (("StrutStbd", "StrutPort"), ("WingIBStbd", "WingIBPort"),
                       ("WingOBStbd", "WingOBPort")):
        element = json.loads(json.dumps(elements[name]))
        element["Rondure"]["B"] = [[y + shift, z] for y, z in element["Rondure"]["B"]]
        element["DuplicatedAndReflected"] = True
        element["DuplicatedAndReflectedName"] = twin
        kept.append(element)
    doc["Elements"] = kept
    doc["Name"] = f"{doc['Name']}_half_mirror"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "front_half_mirror.foil"
    path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return path, shift


def minipoc_variants(typed: hs.Craft, folder: Path) -> dict[str, hs.Craft]:
    """The crafts of the steps of the MiniPOC (ruling W12): the craft file with the pivot, the
    hinge, the mass and the centre of gravity of the typed MiniPOC given by hand, then one by one
    those of the file.

    - `1a`: the craft file (its spline parts: the whole front file, ruling W2) with today's pivot
      (the joints at the rudder root, the typed place moved to the new origin), today's hinge
      (0.618) and today's body (71.1 kg, the centre of gravity and the inertia of the typed craft);
    - `1b`: `1a` with the front file as its starboard half and the mirror of it
      (`half_mirror_file`);
    - `2`: `1a` with the joints of the file (the pivot at the origin of the aft file);
    - `3`: `2` with the flaps of the file (the hinge of the file, 0.5948);
    - `4`: `3` with the body of the file: the craft file as `hs.load` gives it.
    """
    file = hs.load(MINIPOC_FILE)
    loaded = file.craft
    incidence_deg = next(p.value for p in file.params if p.name == "incidence_deg")
    shift = np.asarray(MINIPOC_DR)
    pivots = {name: tuple(float(v) for v in np.asarray(typed.thing(name, hs.Joint).at_m) - shift)
              for name in AFT_JOINTS}
    today_joints = {name: {"at_m": pivots[name]} for name in AFT_JOINTS}
    typed_flaps = {flap.name: flap for flap in typed.part("front_foil", hs.Foil).flaps}
    today_flaps = {flap.name: dataclasses.replace(
        flap, hinge_x_over_c=typed_flaps[flap.name].hinge_x_over_c)
        for flap in loaded.part("front_foil", hs.Foil).flaps}
    body = typed.body
    cg = np.asarray(body.cg_m) - shift
    today_body = Body(body.mass_kg, (float(cg[0]), float(cg[1]), float(cg[2])),
                      inertia_cg_kgm2=body.inertia_cg_kgm2)
    module = craft_module(MINIPOC_FILE)
    path, move = half_mirror_file(folder)
    front = hs.FoilFile(path, at_m=(0.86759, 0.372125 - move, 0.04861))  # Parameters.bic:109-111
    _, half = module.front_parts(front, incidence_deg)
    half_parts = {part.name: part for part in turned_parts(MINIPOC_AXES, half)}
    step1 = Change(joints=today_joints, flaps=today_flaps, body=today_body)
    return {
        "1a": rebuilt(loaded, step1, name="minipoc_1a"),
        "1b": rebuilt(loaded, dataclasses.replace(step1, parts=half_parts), name="minipoc_1b"),
        "2": rebuilt(loaded, Change(flaps=today_flaps, body=today_body), name="minipoc_2"),
        "3": rebuilt(loaded, Change(body=today_body), name="minipoc_3"),
        "4": rebuilt(loaded, Change(), references=True),
    }


# The drag tables: the jobs that the report needs (made by `scripts/make_tables.py`).

TODAY_KITEFOIL_SPEEDS_MS = (3.0, 10.0)
"""The speed range of the drag tables of the typed kitefoil (its tables give Re = 0.8 x 3 m/s x c
/ nu to 1.25 x 10 m/s x c / nu for the chord c of each section; its solve has 3 to 5 m/s)."""


def raw_job(job: TableJob, re_range: tuple[float, float]) -> TableJob:
    """`job` on the Reynolds range `re_range`, not on the grid (the range of the maker of
    stage 2: no rounding)."""
    return dataclasses.replace(job, re_range=re_range, re_grid=None)


def raw_jobs(craft: hs.Craft, lay: Any, solve: hs.Solve,
             speeds_ms: tuple[float, float]) -> tuple[TableJob, ...]:
    """The jobs of the tables that `craft` reads (`table_jobs`), each on the range of the maker of
    stage 2: from `0.8 U_low c_min / nu` to `1.25 U_high c_max / nu` for the speeds `speeds_ms`
    and the chords of the strips that read the airfoil, with no rounding (the rule of
    `hydrosandbox.solver.table_jobs` before its grid)."""
    chords: dict[str, list[float]] = {}
    for p in range(len(craft.lifting_parts())):
        for s, run, _ in strip_runs(lay, p):
            read = (run.airfoil_from,) if run.step else (run.airfoil_from, run.airfoil_to)
            for sid in dict.fromkeys(section_id(airfoil) for airfoil in read):
                chords.setdefault(sid, []).append(float(lay.strip_chord_m[s]))
    nu = solve.viscosity_m2s
    found = []
    for job in table_jobs(craft, lay, solve):
        values = chords[job.section]
        found.append(raw_job(job, (RE_MARGINS[0] * speeds_ms[0] * min(values) / nu,
                                   RE_MARGINS[1] * speeds_ms[1] * max(values) / nu)))
    return tuple(found)


def made_tables(store: Store, jobs: Sequence[TableJob]) -> tuple[hs.SectionTable, ...]:
    """The kept table of each job (the store must keep them all)."""
    found = []
    for job in jobs:
        table = kept_table(store, job)
        if table is None:
            raise MissingKeys(f"report: the table {job.key} ({job.airfoil.name}) is not kept",
                              data={"key": job.key})
        found.append(dataclasses.replace(table, name=job.airfoil.name))
    return tuple(found)


def missing_jobs(store: Store, jobs: Sequence[TableJob]) -> list[TableJob]:
    """The jobs of `jobs` whose table `store` does not keep, each one time."""
    found: dict[str, TableJob] = {}
    for job in jobs:
        if job.key not in found and kept_table(store, job) is None:
            found[job.key] = job
    return list(found.values())


# The cases.

CAPTIVE_CASES = ("plain", "moved", "tables")
"""The captive cases of the baseline (`tests/baseline/record.py`): at the body velocity `NU`, with
no angle (`plain`), with the angles of `crafts.MOVED` (`moved`), with the drag tables (`tables`)."""
STRAIGHT = np.array([6.0, 0.0, 0.0, 0.0, 0.0, 0.0])
"""Straight ahead at 6 m/s: the case of the side force and the roll and yaw moments of a craft
that is not symmetric (ruling W2; the measure of stage 3, Task 9a)."""
STRIP_COUNTS = (None, 24, 32, 48, 64)
"""The `least_strips` of the front foil of the diagnostic of step 1a (None: the rule of the
solve, 16)."""


def trim_case(variant: Variant, case: TrimCase, tables: bool) -> dict[str, Any]:
    """The Warp trim of `case` (`adapter.trim`: the problem of `crafts.MINIPOC_TRIM` or of the
    kitefoil) of `variant`, with the drag tables of the variant (`tables`, the setting "tripped")
    or none; then one step of `advance` from it for the joint loads. Each value by its neutral
    key text (`flight/...`, `command/...`), in the signs of the typed craft. A trim that does not
    converge gives its reason and its rows."""
    craft = variant.craft
    made = hs.mesh_unchecked(craft, variant.solve, store=variant.store)
    solve = variant.solve.with_(tables=variant.tables if tables else None, engine="warp")
    sim = hs.build(craft, made, solve, store=variant.store)
    names = adapter.neutral_names(craft)

    def key(handle: Any) -> str:
        return names.get(handle, f"flight/{handle}")

    flipped = [f"command/{name}" for name in variant.flipped]
    try:
        start = time.perf_counter()
        solved = adapter.trim(sim, craft, case)
        took = time.perf_counter() - start
    except hs.TrimFailed as error:
        data = dict(getattr(error, "data", {}) or {})
        return {"converged": False, "error": str(error).splitlines()[0],
                "reason": data.get("reason"), "rows": data.get("rows"),
                "tolerance": data.get("tolerance")}
    values = {key(h): (-float(v) if key(h) in flipped else float(v))
              for h, v in solved.values.items()}
    roles = {key(h): str(solved.roles[h]) for h in solved.values}
    state = sim.state(solved)
    out = sim.advance(state, sim.command(solved), outside=sim.thrust_of(solved))
    joints: dict[str, dict[str, float]] = {}
    for name in adapter.jointed(craft):
        load = out.joint_load_of(craft.thing(name, hs.Joint))
        sign = -1.0 if name in variant.flipped else 1.0
        joints[name] = {"flow_nm": sign * load.flow_nm, "buoyancy_nm": sign * load.buoyancy_nm,
                        "weight_nm": sign * load.weight_nm, "inertia_nm": sign * load.inertia_nm,
                        "total_nm": sign * load.total_nm}
    own = [float(solved.row_left(row)) for row in ROW_ORDER]
    moved = about_old_origin(own, variant.dr_m)
    rows = {str(row): float(value) for row, value in zip(ROW_ORDER, moved, strict=True)}
    rows_own = {str(row): value for row, value in zip(ROW_ORDER, own, strict=True)}
    return {"converged": True, "values": values, "roles": roles, "rows_left": rows,
            "rows_left_own_origin": rows_own,
            "steps": solved.steps, "conditioning": solved.conditioning,
            "weight_n": solved.weight_n, "buoyancy_n": solved.buoyancy_n,
            "health": list(solved.health), "joint_loads": joints, "time_s": took,
            "engine": solved.made_by.get("engine")}


# The differences.


def case_difference(base: Mapping[str, Any], other: Mapping[str, Any],
                    scale_m: float) -> dict[str, Any]:
    """`other` minus `base` (two `captive_case` records about one point): the total force and
    moment (vectors and sizes), relative to the total force of `base` and to that force times
    `scale_m`, and the difference of each part that both have, the largest first."""
    a, b = np.asarray(base["total"]), np.asarray(other["total"])
    force = norm(a[:3])
    d = b - a
    parts = {}
    for name in base["parts"]:
        if name in other["parts"]:
            dp = np.asarray(other["parts"][name]) - np.asarray(base["parts"][name])
            parts[name] = {"force_n": norm(dp[:3]), "moment_nm": norm(dp[3:]),
                           "vector": dp.tolist()}
    worst = max(parts, key=lambda n: parts[n]["force_n"]) if parts else None
    worst_m = max(parts, key=lambda n: parts[n]["moment_nm"]) if parts else None
    return {
        "force_n": norm(d[:3]), "moment_nm": norm(d[3:]),
        "force_rel": norm(d[:3]) / force, "moment_rel": norm(d[3:]) / (force * scale_m),
        "vector": d.tolist(), "base_force_n": force,
        "part": worst, "part_force_n": parts[worst]["force_n"] if worst else None,
        "part_force_rel": parts[worst]["force_n"] / force if worst else None,
        "part_m": worst_m, "part_moment_nm": parts[worst_m]["moment_nm"] if worst_m else None,
        "parts": parts,
    }


def trim_difference(base: Mapping[str, Any], other: Mapping[str, Any]) -> dict[str, Any]:
    """`other` minus `base` (two `trim_case` records) for each value that both have, and for
    each joint load; the largest angle difference (rad: the flight and the commands of joints and
    flaps) and the largest speed difference (rev/s: the commands of the propellers)."""
    if not (base.get("converged") and other.get("converged")):
        return {"converged": False}
    values = {k: other["values"][k] - v for k, v in base["values"].items()
              if k in other["values"]}
    angles = {k: v for k, v in values.items()
              if k in ("flight/pitch", "flight/roll") or
              (k.startswith("command/") and "shaft" not in k)}
    speeds = {k: v for k, v in values.items() if "shaft" in k}
    joints = {name: {k: other["joint_loads"][name][k] - load[k] for k in load}
              for name, load in base["joint_loads"].items() if name in other["joint_loads"]}
    angle = max(angles, key=lambda k: abs(angles[k])) if angles else None
    speed = max(speeds, key=lambda k: abs(speeds[k])) if speeds else None
    return {"converged": True, "values": values, "joint_loads": joints,
            "angle": angle, "angle_rad": angles[angle] if angle else None,
            "speed": speed, "speed_revps": speeds[speed] if speed else None}


# The record.


class Cache:
    """The records of the sections of a run, kept in a JSON file of the store folder, so that a
    second run after a stop (a missing table) does not make them again. `--fresh` empties it."""

    def __init__(self, path: Path, fresh: bool) -> None:
        self.path = path
        self.items: dict[str, Any] = {}
        self.made = 0
        if path.is_file() and not fresh:
            self.items = json.loads(path.read_text(encoding="utf-8"))

    def put(self, key: str, value: Any) -> None:
        """Keep `value` under `key` and write the file."""
        self.items[key] = value
        self.path.write_text(json.dumps(self.items, indent=1, default=_plain) + "\n",
                             encoding="utf-8")

    def get(self, key: str, make: Callable[[], Any]) -> Any:
        """The record of `key`: kept, or made by `make` and kept."""
        if key not in self.items:
            start = time.perf_counter()
            value = make()
            print(f"{key}: {time.perf_counter() - start:.1f} s", flush=True)
            self.made += 1
            self.put(key, value)
        return self.items[key]


def _plain(value: object) -> object:
    if isinstance(value, np.ndarray):
        return cast(Array, value).tolist()
    if isinstance(value, np.generic):
        return cast(Any, value).item()
    return str(value)


# The MiniPOC.

MINIPOC_STEPS = ("today", "0", "1a", "1b", "2", "3", "4", "4k")
"""The rows of the MiniPOC: the typed MiniPOC of stage 2, then the steps. `1b` (the front file as
its starboard half and the mirror of it) is compared with `1a`; `2` follows `1a`; `4k` (the kept
tables of the craft file, the route of `tables="kept"`) is compared with `4`."""
MINIPOC_BEFORE = {"0": "today", "1a": "0", "1b": "1a", "2": "1a", "3": "2", "4": "3", "4k": "4"}


def minipoc_tables(store: Store) -> dict[str, Any]:
    """The tables of the MiniPOC: those of the typed MiniPOC (`tests/data/crafts/minipoc_typed`),
    the jobs of the table of the hinge of the file (0.5948) and of a control table at the hinge of
    today (0.618), both on the Reynolds range of today's table of that airfoil (not on the grid),
    and the kept jobs of the craft file (`tables="kept"`)."""
    today = adapter.saved_tables("minipoc")
    loaded = hs.load(MINIPOC_FILE)
    craft = loaded.craft
    solve = cast(hs.Solve, loaded.solve)
    kept = table_jobs(craft, layout(craft, hs.mesh_unchecked(craft, solve)), solve)
    hinged = [job for job in kept if job.hinge_x_over_c is not None]
    if len(hinged) != 1:
        raise ValueError(f"report: the MiniPOC has {len(hinged)} hinged tables, not 1")
    job = hinged[0]
    old = next(t for t in today if t.section == job.section)
    re_range = (float(old.re[0]), float(old.re[-1]))
    flap_range = (float(old.flap_rad[0]), float(old.flap_rad[-1]))
    new = dataclasses.replace(raw_job(job, re_range), flap_range_rad=flap_range)
    control = dataclasses.replace(new, hinge_x_over_c=old.hinge_x_over_c)
    return {"today": today, "old": old, "new": new, "control": control, "kept": kept,
            "solve": solve}


def minipoc_variant_set(store: Store, tables: Mapping[str, Any]) -> dict[str, Variant]:
    """The `Variant` of each row of `MINIPOC_STEPS`."""
    typed, typed_solve = adapter.saved_craft("minipoc")
    today = tuple(tables["today"])
    made = made_tables(store, [tables["new"]])[0]
    with_new = tuple(made if t.section == made.section else t for t in today)
    crafts = minipoc_variants(typed, store.folder or Path("."))
    solve = cast(hs.Solve, tables["solve"]).with_(tables=None)
    zero = (0.0, 0.0, 0.0)
    flipped = tuple(YAW)
    return {
        "today": Variant(typed, typed_solve, today, zero, ()),
        "0": Variant(moved_craft(typed, MINIPOC_DR, MINIPOC_AXES, YAW), typed_solve, today,
                     MINIPOC_DR, flipped),
        "1a": Variant(crafts["1a"], solve, today, MINIPOC_DR, flipped),
        "1b": Variant(crafts["1b"], solve, today, MINIPOC_DR, flipped),
        "2": Variant(crafts["2"], solve, today, MINIPOC_DR, flipped),
        "3": Variant(crafts["3"], solve, with_new, MINIPOC_DR, flipped),
        "4": Variant(crafts["4"], solve, with_new, MINIPOC_DR, flipped),
        "4k": Variant(crafts["4"], solve, None, MINIPOC_DR, flipped, store),
    }


def run_variant(cache: Cache, prefix: str, variant: Variant, moved: Mapping[str, float],
                trim: TrimCase, kept: bool = False) -> dict[str, Any]:
    """The captive cases and the two trims of one variant. `kept`: the tables are those of the
    store (`tables="kept"`): only the cases with tables."""
    found: dict[str, Any] = {}
    nu = np.asarray(NU)
    if kept:
        variant = variant._replace(tables=cast(Any, KEPT))
    for case in CAPTIVE_CASES:
        if kept and case != "tables":
            continue
        angles = moved if case == "moved" else {}
        found[case] = cache.get(f"{prefix}/captive/{case}", lambda a=angles, c=case: captive_case(
            variant, nu, a, c == "tables"))
    for label, tables in (("trim", False), ("trim_tables", True)):
        if kept and not tables:
            continue
        found[label] = cache.get(f"{prefix}/{label}",
                                 lambda t=tables: trim_case(variant, trim, t))
    return found


def step0_diagnostics(cache: Cache, prefix: str, variant: Variant,
                      moved: Mapping[str, float]) -> dict[str, Any]:
    """Step 0 without rotation rates (the case `NU` with p = q = r = 0, for the craft of today and
    for the moved craft) and with the wake of the moved craft along the velocity of the old
    origin (`wake_along`)."""
    found: dict[str, Any] = {}
    nu = np.asarray(NU)
    still = np.concatenate((nu[:3], np.zeros(3)))
    for case in CAPTIVE_CASES:
        angles = moved if case == "moved" else {}
        found[f"{case}/norate"] = cache.get(
            f"{prefix}/captive/{case}/norate",
            lambda a=angles, c=case: captive_case(variant, still, a, c == "tables"))
        found[f"{case}/wake"] = cache.get(
            f"{prefix}/captive/{case}/wake",
            lambda a=angles, c=case: captive_case(variant, nu, a, c == "tables", wake=nu))
    return found


# The kitefoil.

KITEFOIL_STEPS = ("today", "0", "1", "1k")
"""The rows of the kitefoil: the typed kitefoil of stage 2; step 0 (it moved to the CAD origin and
axes); step 1, the solid craft file (no tables, and the tables made on the range of today);
`1k`, the solid craft file with the kept tables (`tables="kept"`), compared with `1`."""
KITEFOIL_BEFORE = {"0": "today", "1": "0", "1k": "1"}
KITEFOIL_TRIM = TrimCase(4.0, {}, {})
"""The trim of the frozen kitefoil of the baseline (`crafts.WARP_TRIMS["saved_kitefoil"]`)."""


def kitefoil_craft(store: Store) -> tuple[hs.Craft, hs.Solve, Any]:
    """The solid kitefoil of the craft file, its solve with no tables and its layout (the cuts
    kept in `store`)."""
    loaded = hs.load(KITEFOIL_FILE)
    solve = cast(hs.Solve, loaded.solve).with_(tables=None)
    made = hs.mesh_unchecked(loaded.craft, solve, store=store)
    return loaded.craft, solve, layout(loaded.craft, made)


def kitefoil_jobs(store: Store) -> dict[str, tuple[TableJob, ...]]:
    """The jobs of the solid kitefoil: on the range of the maker of stage 2 (the speeds of the
    tables of the typed kitefoil, no grid) and the kept jobs (`tables="kept"`)."""
    craft, solve, lay = kitefoil_craft(store)
    return {"raw": raw_jobs(craft, lay, solve, TODAY_KITEFOIL_SPEEDS_MS),
            "kept": table_jobs(craft, lay, solve)}


def kitefoil_variant_set(store: Store, jobs: Mapping[str, Sequence[TableJob]]
                         ) -> dict[str, Variant]:
    """The `Variant` of each row of `KITEFOIL_STEPS`."""
    typed, typed_solve = adapter.saved_craft("kitefoil")
    today = tuple(adapter.saved_tables("kitefoil"))
    craft, solve, _ = kitefoil_craft(store)
    zero = (0.0, 0.0, 0.0)
    return {
        "today": Variant(typed, typed_solve, today, zero, ()),
        "0": Variant(moved_craft(typed, KITEFOIL_DR, KITEFOIL_AXES), typed_solve, today,
                     KITEFOIL_DR, ()),
        "1": Variant(craft, solve, made_tables(store, jobs["raw"]), KITEFOIL_DR, (), store),
        "1k": Variant(craft, solve, None, KITEFOIL_DR, (), store),
    }


def kitefoil_geometry(store: Store) -> dict[str, Any]:
    """For each solid part: the cuts that the rule chose, the gate value (the distance of the
    blend to the solid over the mean chord), the leading-edge and trailing-edge points of the
    blend against exact cuts of the solid at 400 places of `eta` (ruling X24)."""
    craft, solve, _ = kitefoil_craft(store)
    made = hs.mesh_unchecked(craft, solve, store=store)
    gates = {row.part: (float(row.value), bool(row.passed)) for row in made.report.results
             if row.name == "source_distance"}
    eta = np.linspace(0.0, 1.0, 400)
    found: dict[str, Any] = {}
    for part in craft.lifting_parts():
        blend = cast(Any, made.shape_of(part))
        exact = part.shape
        mean = float(exact.mean_chord_m)
        start = time.perf_counter()
        edges = {}
        for label, end in (("leading", 0.0), ("trailing", 1.0)):
            gap = np.linalg.norm(blend.chord_line(eta, end) - exact.chord_line(eta, end), axis=1)
            k = int(np.argmax(gap))
            edges[label] = {"m": float(gap[k]), "over_mean_chord": float(gap[k] / mean),
                            "eta": float(eta[k])}
        found[part.name] = {
            "cuts": int(blend.stations.size), "mean_chord_m": mean,
            "gate_over_mean_chord": gates[part.name][0], "gate_passed": gates[part.name][1],
            "edges_400": edges, "edges_s": time.perf_counter() - start,
        }
    return found


def build_time(folder: Path) -> dict[str, Any]:
    """The time of one mesh of the solid kitefoil in this process with the store `folder` (an
    empty folder: a first build; the folder of a first build: kept on disk), and the kernel
    calls (`solid_file.kernel_counts`)."""
    solid_file.forget()
    before = solid_file.kernel_counts()
    start = time.perf_counter()
    store = Store(folder)
    loaded = hs.load(KITEFOIL_FILE)
    hs.mesh_unchecked(loaded.craft, cast(hs.Solve, loaded.solve).with_(tables=None), store=store)
    took = time.perf_counter() - start
    after = solid_file.kernel_counts()
    return {"seconds": took, "kernel": {k: v - before.get(k, 0) for k, v in after.items()}}


def build_times(folder: Path) -> dict[str, Any]:
    """`build_time` in two new processes: a first build in an empty store, then a build that
    reads the kept cuts of that store (one run each)."""
    scratch = folder / "first_build"
    shutil.rmtree(scratch, ignore_errors=True)
    found = {}
    for label in ("first", "kept"):
        run = subprocess.run([sys.executable, "-m", "scripts.report_stage3", "--time-build",
                              str(scratch)], cwd=ROOT, capture_output=True, text=True,
                             check=True)
        found[label] = json.loads(run.stdout.strip().splitlines()[-1])
    shutil.rmtree(scratch, ignore_errors=True)
    return found


# The today column against the baseline.


def _digest_equal(base: Mapping[str, Any], key: str, value: ArrayLike) -> bool:
    return base.get(key) == digest(np.asarray(value))


def baseline_check(name: str, variant: Variant, moved: Mapping[str, float],
                   today: Mapping[str, Any]) -> dict[str, Any]:
    """The today column against the baseline (`tests/baseline/typed_crafts.json`, the craft
    `name`): the wrench of each part of the captive solves of the baseline (`adapter.captive`:
    digests of `captive/<case>/wrench/<part>`), the result case of `crafts.RESULT_CASES` where
    the craft has one (digests of `sim/result/captive/...`), and the tie between the two paths
    (the lattice wrench of each part of `Simulator.captive` in the plain case equals the part
    wrench of `adapter.captive`, bit for bit)."""
    base = json.loads(BASELINE.read_text(encoding="utf-8"))[name]
    craft, plan = variant.craft, variant.solve
    made = adapter.mesh(craft, plan)
    lay = adapter.solver_layout(craft, made)
    strips, _ = adapter.strip_tables_of(craft, lay, cast(Any, variant.tables))
    found: dict[str, Any] = {"captive": {}}
    for case in CAPTIVE_CASES:
        angles = adapter.angles_by_name(craft, moved) if case == "moved" else None
        solved = adapter.captive(lay, np.array(NU), strips if case == "tables" else None, angles)
        equal = [_digest_equal(base, f"captive/{case}/wrench/{part}",
                               solved.loads.part_wrench[i])
                 for i, part in enumerate(lay.part_names)]
        found["captive"][case] = {"equal": sum(equal), "of": len(equal)}
        if case == "plain":
            tie = [np.array_equal(np.asarray(today["plain"]["parts"][part]),
                                  solved.loads.part_wrench[i])
                   for i, part in enumerate(lay.part_names)]
            found["tie_plain"] = {"equal": sum(tie), "of": len(tie)}
    if name in RESULT_CASES:
        angles, _ = RESULT_CASES[name]
        sim = adapter.build(craft, made, adapter.settings(made.solve, cast(Any, variant.tables)))
        result = adapter.captive_result(sim, craft, NU, angles)
        keys = [("sim/result/captive/total_wrench_body", result.total_wrench_body)]
        for part in adapter.result_parts(craft):
            wrench = result.wrench(part)
            keys += [(f"sim/result/captive/wrench/{part.name}/origin/force_n", wrench.force_n),
                     (f"sim/result/captive/wrench/{part.name}/origin/moment_nm",
                      wrench.moment_nm)]
        equal = [_digest_equal(base, key, value) for key, value in keys]
        found["result"] = {"equal": sum(equal), "of": len(equal)}
    return found


def trim_check(name: str, prefix: str, trim: Mapping[str, Any]) -> dict[str, Any]:
    """The values of a trim against the baseline keys `<prefix>/<key>` of the craft `name` (the
    Warp trims hold numbers): the count of equal values and the largest difference."""
    base = json.loads(BASELINE.read_text(encoding="utf-8"))[name]
    if not trim.get("converged"):
        return {"converged": False}
    pairs = [(key, value, base.get(f"{prefix}/{key}")) for key, value in trim["values"].items()]
    known = [(k, v, float(b)) for k, v, b in pairs if b is not None]
    return {"equal": sum(1 for _, v, b in known if v == b), "of": len(known),
            "largest": max((abs(v - b) for _, v, b in known), default=None),
            "missing": [k for k, _, b in pairs if b is None]}


# The run.

BASELINE = ROOT / "tests" / "baseline" / "typed_crafts.json"
OUT = ROOT / "docs" / "validation"


def machine() -> dict[str, Any]:
    """The facts of the run that a number can depend on: the commit, the GPU and its driver (the
    Warp trims), the versions of Warp, NumPy and Python."""
    import platform

    import warp

    def text(command: list[str]) -> str:
        run = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
        return run.stdout.strip()

    return {
        "commit": text(["git", "rev-parse", "HEAD"]),
        "tree_clean_of_src": text(["git", "status", "--short", "--", "src"]) == "",
        "gpu": text(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"]),
        "warp": warp.__version__, "numpy": np.__version__, "python": platform.python_version(),
        "code_id": hs.code_id(),
    }


def tables_check(old: hs.SectionTable, control: hs.SectionTable) -> dict[str, Any]:
    """The control table (the maker of today at the hinge of today, on the range of today)
    against today's table: each array bit for bit, and the digests."""
    arrays = ("cl", "cd", "cm", "confidence", "re", "flap_rad", "alpha_deg")
    return {"equal": {name: bool(np.array_equal(getattr(old, name), getattr(control, name)))
                      for name in arrays},
            "digest_today": old.digest, "digest_control": control.digest}


def differences(results: Mapping[str, Any], before: Mapping[str, str], scale_m: float
                ) -> dict[str, Any]:
    """For each step: its difference from the step before and from today, for each captive case
    and each trim that both have."""
    found: dict[str, Any] = {}
    for step, prior in before.items():
        found[step] = {}
        for label, other in (("before", prior), ("today", "today")):
            rows: dict[str, Any] = {}
            for case, record in results[step].items():
                if case not in results[other]:
                    continue
                if case.startswith("trim"):
                    rows[case] = trim_difference(results[other][case], record)
                else:
                    rows[case] = case_difference(results[other][case], record, scale_m)
            found[step][label] = {"against": other, "cases": rows}
    return found


def minipoc_part(cache: Cache, store: Store, tables: Mapping[str, Any]) -> dict[str, Any]:
    """The MiniPOC: each step, its differences, the diagnostics of step 0, the checks."""
    variants = minipoc_variant_set(store, tables)
    moved = MOVED["saved_minipoc"]
    results = {step: run_variant(cache, f"minipoc/{step}", variants[step], moved, MINIPOC_TRIM,
                                 kept=step == "4k")
               for step in MINIPOC_STEPS}
    today = variants["today"]
    scale = largest_span_m(layout(today.craft, hs.mesh_unchecked(today.craft, today.solve)))
    still = np.concatenate((np.asarray(NU)[:3], np.zeros(3)))
    diagnostics = step0_diagnostics(cache, "minipoc/0", variants["0"], moved)
    zero: dict[str, Any] = {}
    for case in CAPTIVE_CASES:
        angles = moved if case == "moved" else {}
        base = cache.get(f"minipoc/today/captive/{case}/norate",
                         lambda a=angles, c=case: captive_case(today, still, a, c == "tables"))
        zero[case] = {
            "norate": case_difference(base, diagnostics[f"{case}/norate"], scale),
            "wake": case_difference(results["today"][case], diagnostics[f"{case}/wake"], scale),
        }
    loaded = hs.load(MINIPOC_FILE).craft
    four = variants["4"].craft
    as_loaded = variants["4"]._replace(craft=loaded)
    plain = cache.get("minipoc/4/loaded/captive/plain",
                      lambda: captive_case(as_loaded, np.asarray(NU), {}, False))
    identity = {
        "layers_equal": {f: getattr(four.ids, f) == getattr(loaded.ids, f)
                         for f in four.ids._fields if f != "whole"},
        "whole": [four.ids.whole, loaded.ids.whole],
        "plain_bits_equal": plain["total"] == results["4"]["plain"]["total"] and
        plain["parts"] == results["4"]["plain"]["parts"],
    }
    checks = cache.get("minipoc/checks", lambda: {
        "captive": baseline_check("saved_minipoc", today, moved, results["today"]),
        "trim": trim_check("saved_minipoc", "sim/warp/trim", results["today"]["trim"]),
        "trim_tables": trim_check("saved_minipoc", "sim/warp/viscous/trim",
                                  results["today"]["trim_tables"]),
        "step4_trim": trim_check("file_minipoc", "sim/warp/trim", results["4"]["trim"]),
    })
    craft_ids = {step: dict(v.craft.ids._asdict()) for step, v in variants.items()}
    straight = {step: cache.get(f"minipoc/{step}/captive/straight",
                                lambda v=variants[step]: captive_case(v, STRAIGHT, {}, False))
                for step in ("today", "0", "1a", "1b", "2", "3", "4")}
    strips = {}
    for step in ("0", "1a"):
        for count in STRIP_COUNTS:
            variant = variants[step]
            if count is not None:
                variant = variant._replace(
                    solve=variant.solve.with_part("front_foil", least_strips=count))
            for case, nu in (("straight", STRAIGHT), ("NU", np.asarray(NU))):
                strips[f"{step}/{count}/{case}"] = cache.get(
                    f"minipoc/{step}/strips/{count}/{case}",
                    lambda v=variant, n=nu: captive_case(v, n, {}, False))
    flap_ends: dict[str, dict[str, dict[str, list[float]]]] = {}
    for step in ("0", "1a"):
        foil = variants[step].craft.part("front_foil", hs.Foil)
        for flap in foil.flaps:
            ends = flap_range(foil, flap)
            flap_ends.setdefault(step, {})[flap.name] = {"eta": [float(e) for e in ends], "y_m": [
                float(foil.shape.station(e).le_m[1]) for e in ends]}
    zero_craft, one_craft = variants["0"].craft, variants["1a"].craft
    swapped = {
        "0, spline front foil": variants["0"]._replace(craft=rebuilt(
            zero_craft, Change(parts={"front_foil": one_craft.part("front_foil")}),
            name="minipoc_0_spline_foil")),
        "1a, typed front struts": variants["1a"]._replace(craft=rebuilt(
            one_craft, Change(parts={n: zero_craft.part(n) for n in FRONT_PARTS[1:]}),
            name="minipoc_1a_typed_struts")),
    }
    swaps = {label: cache.get(f"minipoc/swap/{label}",
                              lambda v=variant: captive_case(v, STRAIGHT, {}, False))
             for label, variant in swapped.items()}
    return {"results": results, "differences": differences(results, MINIPOC_BEFORE, scale),
            "step0": zero, "scale_m": scale, "identity": identity, "checks": checks,
            "ids": craft_ids, "straight": straight, "strips": strips, "swaps": swaps,
            "flap_ends_y_m": flap_ends,
            "solve_ids": {step: {"mesh": v.solve.mesh_id, "flow": v.solve.flow_id}
                          for step, v in variants.items()},
            "tables": tables_check(tables["old"], made_tables(store, [tables["control"]])[0]),
            "new_table": {"key": tables["new"].key, "re_range": list(tables["new"].re_range),
                          "flap_range_rad": list(cast(Any, tables["new"].flap_range_rad)),
                          "hinge": tables["new"].hinge_x_over_c,
                          "digest": made_tables(store, [tables["new"]])[0].digest}}


def kitefoil_part(cache: Cache, store: Store, jobs: Mapping[str, Sequence[TableJob]]
                  ) -> dict[str, Any]:
    """The kitefoil: each step, its differences, the diagnostics of step 0, the checks, the
    geometry of the solid kind and the build times."""
    variants = kitefoil_variant_set(store, jobs)
    moved = MOVED["saved_kitefoil"]
    results = {step: run_variant(cache, f"kitefoil/{step}", variants[step], moved, KITEFOIL_TRIM,
                                 kept=step == "1k")
               for step in KITEFOIL_STEPS}
    today = variants["today"]
    scale = largest_span_m(layout(today.craft, hs.mesh_unchecked(today.craft, today.solve)))
    still = np.concatenate((np.asarray(NU)[:3], np.zeros(3)))
    diagnostics = step0_diagnostics(cache, "kitefoil/0", variants["0"], moved)
    zero: dict[str, Any] = {}
    for case in CAPTIVE_CASES:
        angles = moved if case == "moved" else {}
        base = cache.get(f"kitefoil/today/captive/{case}/norate",
                         lambda a=angles, c=case: captive_case(today, still, a, c == "tables"))
        zero[case] = {
            "norate": case_difference(base, diagnostics[f"{case}/norate"], scale),
            "wake": case_difference(results["today"][case], diagnostics[f"{case}/wake"], scale),
        }
    checks = cache.get("kitefoil/checks", lambda: {
        "captive": baseline_check("saved_kitefoil", today, moved, results["today"]),
        "trim": trim_check("saved_kitefoil", "sim/warp/trim", results["today"]["trim"]),
    })
    geometry = cache.get("kitefoil/geometry", lambda: kitefoil_geometry(store))
    times = cache.get("kitefoil/build_times", lambda: build_times(store.folder or Path(".")))
    return {"results": results, "differences": differences(results, KITEFOIL_BEFORE, scale),
            "step0": zero, "scale_m": scale, "checks": checks, "geometry": geometry,
            "times": times, "jobs": {"raw": len(jobs["raw"]), "kept": len(jobs["kept"])},
            "ids": {step: dict(v.craft.ids._asdict()) for step, v in variants.items()}}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("store", type=Path, nargs="?",
                        help="the store folder (cuts, drag tables, jobs files, the cache)")
    parser.add_argument("--fresh", action="store_true",
                        help="make each record again (the cache of the store folder is emptied)")
    parser.add_argument("--out", type=Path, default=OUT, help="the folder of stage3.md and .json")
    parser.add_argument("--time-build", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.time_build is not None:
        print(json.dumps(build_time(args.time_build)))
        return 0
    if args.store is None:
        parser.error("give the store folder")
    start = time.perf_counter()
    folder = cast(Path, args.store).resolve()
    store = Store(folder)
    cache = Cache(folder / "report_cache.json", args.fresh)
    tables = minipoc_tables(store)
    kite_jobs = kitefoil_jobs(store)
    needed = [tables["new"], tables["control"], *tables["kept"], *kite_jobs["raw"],
              *kite_jobs["kept"]]
    missing = missing_jobs(store, needed)
    if missing:
        path = write_jobs(missing, folder)
        cache.put("listing_s", time.perf_counter() - start)
        print(f"{len(missing)} of {len(needed)} drag tables are not in the store {folder}. Make "
              f"them with this command, then run this script again:\n  {make_command(path)}")
        return 3
    record = {
        "machine": machine(),
        "nu": list(NU),
        "minipoc": minipoc_part(cache, store, tables),
        "kitefoil": kitefoil_part(cache, store, kite_jobs),
    }
    elapsed = time.perf_counter() - start
    if cache.made:
        cache.put("measure_s", elapsed)
    record["run_s"] = cache.items.get("measure_s", elapsed)
    record["listing_s"] = cache.items.get("listing_s")
    record["tables_made"] = len(needed)
    out = cast(Path, args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "stage3.json").write_text(json.dumps(record, indent=1, default=_plain) + "\n",
                                     encoding="utf-8")
    (out / "stage3.md").write_text(markdown(record), encoding="utf-8")
    print(f"wrote {out / 'stage3.md'} and {out / 'stage3.json'} ({record['run_s']:.0f} s)")
    return 0


# The text of the record.

MINIPOC_CHANGES = {
    "0": "the typed MiniPOC moved to the CAD origin, written in CAD axes, yaw axis up",
    "1a": "the spline parts of the two `.foil` files (whole front file); pivot, hinge 0.618, "
          "body and tables of today",
    "1b": "as 1a, the front file as its starboard half and its mirror (against 1a)",
    "2": "the pivot at the origin of the aft file (against 1a)",
    "3": "the hinge of the file, 0.5948, and its table on today's Reynolds range",
    "4": "the mass and the centre of gravity of `Parameters.bic`: the craft file",
    "4k": "the kept tables of the craft file (`tables=\"kept\"`, the rounded Reynolds range; "
          "against 4)",
}
KITEFOIL_CHANGES = {
    "0": "the typed kitefoil moved 88 mm to the CAD origin, written in CAD axes",
    "1": "the craft file: solid parts cut from the STEP file; tables made on today's Reynolds "
         "range",
    "1k": "the kept tables of the craft file (`tables=\"kept\"`; against 1)",
}
CASE_WORDS = {"plain": "plain", "moved": "moved", "tables": "tables"}


def _g(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "-"
    if value == 0.0:
        return "0"
    return f"{value:.{digits}g}"


def _deg(value: float | None) -> str:
    return "-" if value is None else f"{np.degrees(value):.3g}"


def _largest(cases: Mapping[str, Any], field: str) -> tuple[str | None, float | None]:
    found = [(case, cases[case][field]) for case in CAPTIVE_CASES if case in cases]
    if not found:
        return None, None
    case, value = max(found, key=lambda item: item[1])
    return case, value


def _summary_rows(name: str, part: Mapping[str, Any], changes: Mapping[str, str]) -> list[str]:
    rows = []
    for step, change in changes.items():
        before = part["differences"][step]["before"]
        today = part["differences"][step]["today"]["cases"]
        cases = before["cases"]
        case, force = _largest(cases, "force_n")
        rel = cases[case]["force_rel"] if case else None
        mcase, moment = _largest(cases, "moment_nm")
        mrel = cases[mcase]["moment_rel"] if mcase else None
        pcase, pforce = _largest(cases, "part_force_n")
        pname = cases[pcase]["part"] if pcase else None
        trims = [cases[t] for t in ("trim", "trim_tables") if t in cases]
        angles = [t for t in trims if t.get("converged") and t.get("angle")]
        worst = max(angles, key=lambda t: abs(t["angle_rad"])) if angles else None
        speeds = [t for t in trims if t.get("converged") and t.get("speed")]
        shaft = max(speeds, key=lambda t: abs(t["speed_revps"])) if speeds else None
        tcase, tforce = _largest(today, "force_rel")
        rows.append(
            f"| {name} | {step} | {change} | {_g(force)} N ({_g(rel)}, {case}) | {_g(moment)} N m "
            f"({_g(mrel)}) | {_g(pforce)} N ({pname}, {pcase}) | "
            + (f"{_deg(worst['angle_rad'])} deg ({worst['angle']})" if worst else "-")
            + " | " + (f"{_g(shaft['speed_revps'])}" if shaft else "-")
            + f" | {_g(tforce)} ({tcase}) |")
    return rows


def _step_table(part: Mapping[str, Any], step: str) -> list[str]:
    """The table of one step: each captive case against the step before and against today (one
    table when the step before is today), then each part against the step before, with the size
    of the force of that part in the plain case of the step before."""
    lines = []
    labels = ("before",) if part["differences"][step]["before"]["against"] == "today" else (
        "before", "today")
    for label in labels:
        block = part["differences"][step][label]
        lines.append(f"Against {block['against']}:")
        lines.append("")
        lines.append("| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three "
                     "axes | dM (N m), the three axes |")
        lines.append("|---|---|---|---|---|---|---|")
        for case in CAPTIVE_CASES:
            row = block["cases"].get(case)
            if row is None:
                continue
            v = row["vector"]
            lines.append(f"| {case} | {_g(row['force_n'])} | {_g(row['force_rel'])} | "
                         f"{_g(row['moment_nm'])} | {_g(row['moment_rel'])} | "
                         f"{_g(v[0])}, {_g(v[1])}, {_g(v[2])} | {_g(v[3])}, {_g(v[4])}, "
                         f"{_g(v[5])} |")
        lines.append("")
    prior = part["differences"][step]["before"]["against"]
    block = part["differences"][step]["before"]["cases"]
    names = sorted({n for case in CAPTIVE_CASES if case in block for n in block[case]["parts"]})
    present = [case for case in CAPTIVE_CASES if case in block]
    base = part["results"][prior].get("plain") or part["results"][prior].get("tables")
    lines.append(f"Each part against {prior}, |dF| (N) / |dM| (N m); |F| of the part in the "
                 f"{'plain' if 'plain' in part['results'][prior] else 'tables'} case of {prior} "
                 "for its size:")
    lines.append("")
    lines.append("| Part | F of the part (N) | " + " | ".join(present) + " |")
    lines.append("|---|---|" + "---|" * len(present))
    for name in names:
        cells = []
        for case in present:
            item = block[case]["parts"].get(name)
            cells.append("-" if item is None else
                         f"{_g(item['force_n'])} / {_g(item['moment_nm'])}")
        size = norm(np.asarray(base["parts"][name][:3])) if name in base["parts"] else None
        lines.append(f"| {name} | {_g(size)} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _trim_table(part: Mapping[str, Any], steps: Sequence[str], keys: Sequence[str],
                rows: Sequence[str]) -> list[str]:
    lines = ["| Step | Trim | " + " | ".join(keys) + " | " +
             " | ".join(f"{row} left" for row in rows) + " |",
             "|---|---|" + "---|" * (len(keys) + len(rows))]
    for step in steps:
        for label in ("trim", "trim_tables"):
            trim = part["results"][step].get(label)
            if trim is None:
                continue
            words = "no tables" if label == "trim" else "tables, tripped"
            if not trim.get("converged"):
                lines.append(f"| {step} | {words} | did not converge: {trim.get('error')} |")
                continue
            cells = []
            for key in keys:
                value = trim["values"].get(key)
                if value is None:
                    cells.append("-")
                elif "shaft" in key or "surge" in key or "heave" in key:
                    cells.append(f"{value:.5g}")
                else:
                    cells.append(f"{np.degrees(value):.4f}")
            cells += [f"{trim['rows_left'][row]:.3g}" for row in rows]
            lines.append(f"| {step} | {words} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _joint_table(part: Mapping[str, Any], steps: Sequence[str]) -> list[str]:
    joints = ("yaw_port", "rake_port", "yaw_stbd", "rake_stbd")
    lines = ["| Step | " + " | ".join(f"{j} flow / buoyancy / total" for j in joints) + " |",
             "|---|" + "---|" * len(joints)]
    for step in steps:
        trim = part["results"][step].get("trim")
        if not trim or not trim.get("converged"):
            continue
        cells = []
        for joint in joints:
            load = trim["joint_loads"][joint]
            cells.append(f"{load['flow_nm']:.4f} / {load['buoyancy_nm']:.4f} / "
                         f"{load['total_nm']:.4f}")
        lines.append(f"| {step} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _strips_table(part: Mapping[str, Any]) -> list[str]:
    """The diagnostic of step 1a: the side force of the two front struts and the total lift
    against the count of strips of the front foil, for step 0 and step 1a."""
    lines = [
        ("The front struts. In 1a the side force moves between the two front struts (the parts "
         "table above). A diagnostic of this script: the same cases with more strips on the "
         "front foil (`hs.Solve.with_part(\"front_foil\", least_strips=n)`; the rule gives 16). "
         "Side force Fy of each strut and the total Fz (N), straight ahead at 6 m/s and at `NU`, "
         "no tables:"),
        "",
        ("| Step | least_strips | Foil strips | Straight: port Fy, stbd Fy, total Fz | NU: port "
        "Fy, stbd Fy, total Fz |"),
        "|---|---|---|---|---|",
    ]
    for step in ("0", "1a"):
        for count in STRIP_COUNTS:
            cells = []
            strips = None
            for case in ("straight", "NU"):
                item = part["strips"][f"{step}/{count}/{case}"]
                strips = item["strips"]["front_foil"]
                port, stbd = (item["parts"][n][1] for n in ("front_strut_port",
                                                            "front_strut_stbd"))
                cells.append(f"{port:.2f}, {stbd:.2f}, {item['total'][2]:.2f}")
            lines.append(f"| {step} | {count or 'rule'} | {strips} | " + " | ".join(cells) + " |")
    lines += ["", ("Two more crafts of this diagnostic, straight ahead, the counts of the rule: "
                   "step 0 with the spline front foil of 1a, and 1a with the typed front struts "
                   "of step 0 (port Fy, stbd Fy, total Fz, N):"), ""]
    for label, item in part["swaps"].items():
        port, stbd = (item["parts"][n][1] for n in ("front_strut_port", "front_strut_stbd"))
        lines.append(f"- {label}: {port:.2f}, {stbd:.2f}, {item['total'][2]:.2f}")
    lines.append("")
    return lines


def _step0_table(part: Mapping[str, Any]) -> list[str]:
    against = part["differences"]["0"]["today"]["cases"]
    lines = [("| Case | NU as the baseline (rates 0.02, 0.03, 0.04 rad/s): dF / F, dM / (F L) | "
             "rates 0: dF / F, dM / (F L) | NU, the wake of the old origin: dF / F, dM / (F L) |"),
             "|---|---|---|---|"]
    for case in CAPTIVE_CASES:
        a, b, c = against[case], part["step0"][case]["norate"], part["step0"][case]["wake"]
        lines.append(f"| {case} | {_g(a['force_rel'])}, {_g(a['moment_rel'])} | "
                     f"{_g(b['force_rel'])}, {_g(b['moment_rel'])} | {_g(c['force_rel'])}, "
                     f"{_g(c['moment_rel'])} |")
    lines.append("")
    return lines


def markdown(record: Mapping[str, Any]) -> str:
    """The record as text (`docs/validation/stage3.md`)."""
    mini, kite = record["minipoc"], record["kitefoil"]
    m = record["machine"]
    lines = [
        "# Stage 3: the craft files against the typed crafts of stage 2",
        "",
        (f"Made by `pixi run python -m scripts.report_stage3 STORE_FOLDER` at commit "
         f"`{m['commit'][:7]}` (code id `{m['code_id']}`). GPU of the Warp trims: {m['gpu']}, "
         f"Warp {m['warp']}. All numbers: `stage3.json`. One run each. Time: "
         + (f"a first run in an empty store lists the {record['tables_made']} drag tables and "
            f"stops ({record['listing_s']:.0f} s; it cuts the kitefoil), the maker makes them "
            "(`pixi run -e tables make-tables <jobs file>`, about 9 s, measured one time), then "
            if record.get("listing_s") is not None else "")
         + f"this run made the record ({record['run_s']:.0f} s)."),
        "",
        ("**Axes and point.** Body axes: +x forward, +y starboard, +z down. Each wrench is about "
        "one fixed physical point: the body origin of the typed craft of stage 2 (MiniPOC: the "
        "CAD point (0.85, 0, 0.135) m; kitefoil: the CAD point (0, 0.088, 0) m). The craft files "
        "have their body origin at the CAD origin. A case of a craft file is the same physical "
        "motion as the case of the typed craft (ruling W3): the velocity of its origin is "
        "`v + omega x dr`, and its yaw angles and yaw commands have the other sign (the yaw axis "
        "of the MiniPOC craft file points up)."),
        "",
        ("**Cases.** The captive cases of the baseline (`tests/baseline/record.py`), on the "
        f"reference engine: `NU` = {tuple(record['nu'])} (u, v, w in m/s; p, q, r in rad/s), "
        "`plain` (no angle), `moved` (the angles of `crafts.MOVED`), `tables` (the drag tables, "
        "tripped). The trims: the Warp trim of the baseline (MiniPOC 6 m/s: the port flap and "
        "yaw pinned at 0, the starboard commands tied to the port commands, the pitch, "
        "`rake_port` and `shaft_port` solved; kitefoil 4 m/s: the pitch and `elevator` solved), "
        "with no tables and with the tables (tripped)."),
        "",
        ("**Scales.** F: the size of the total force of the case of the craft that is compared "
        f"against. L: the largest span of the lattice of the typed craft (MiniPOC "
        f"{mini['scale_m']:.4f} m, kitefoil {kite['scale_m']:.4f} m). The largest part "
        "difference is in N; divide by F for a fraction of the total."),
        "",
        "## Summary: each step against the step before",
        "",
        ("dF, dM: the total force and moment difference, the largest of the three captive cases "
        "(that case named). Largest part: the part with the largest force difference. Trim: the "
        "largest difference of the pitch or of a joint or flap command, of the two trims; shaft: "
        "the largest difference of a propeller command (rev/s). Today: dF / F against the typed "
        "craft, the largest of the three cases. Each number against today has the difference of "
        "step 0 in it (the next section)."),
        "",
        ("| Boat | Step | What changes | dF (dF / F) | dM (dM / (F L)) | Largest part | Trim | "
        "Shaft | Today |"),
        "|---|---|---|---|---|---|---|---|---|",
        *_summary_rows("MiniPOC", mini, MINIPOC_CHANGES),
        *_summary_rows("kitefoil", kite, KITEFOIL_CHANGES),
        "",
    ]
    lines += _record_sections(record)
    return "\n".join(lines) + "\n"


def _check_line(check: Mapping[str, Any]) -> str:
    if "equal" in check:
        return f"{check['equal']} of {check['of']} equal"
    return "not converged"


def _record_sections(record: Mapping[str, Any]) -> list[str]:
    mini, kite = record["minipoc"], record["kitefoil"]
    mc, kc = mini["checks"], kite["checks"]
    keys = ("flight/pitch", "command/rake_port", "command/shaft_port", "flight/heave")
    lines = [
        "## The today column against the baseline",
        "",
        ("The values of the typed crafts of this report are those of the baseline "
        "(`tests/baseline/typed_crafts.json`):"),
        "",
        "| Craft | Check | Result |",
        "|---|---|---|",
    ]
    for name, checks in (("saved_minipoc", mc), ("saved_kitefoil", kc)):
        cap = checks["captive"]
        for case in CAPTIVE_CASES:
            lines.append(f"| {name} | digest of each part wrench, `captive/{case}` "
                         f"(`adapter.captive`) | {_check_line(cap['captive'][case])} |")
        lines.append(f"| {name} | each lattice part wrench of `Simulator.captive` (this report) "
                     "= that of `adapter.captive`, plain, bit for bit | "
                     f"{_check_line(cap['tie_plain'])} |")
        if "result" in cap:
            lines.append(f"| {name} | digests of `sim/result/captive` (moved, tables) | "
                         f"{_check_line(cap['result'])} |")
        lines.append(f"| {name} | each value of the Warp trim, `sim/warp/trim` | "
                     f"{_check_line(checks['trim'])}, largest difference "
                     f"{_g(checks['trim'].get('largest'))} |")
    lines += [
        (f"| saved_minipoc | each value of the Warp trim with tables, `sim/warp/viscous/trim` | "
        f"{_check_line(mc['trim_tables'])}, largest difference "
        f"{_g(mc['trim_tables'].get('largest'))} |"),
        (f"| file_minipoc | each value of the Warp trim of step 4 against `sim/warp/trim` of the "
        f"craft file | {_check_line(mc['step4_trim'])}, largest difference "
        f"{_g(mc['step4_trim'].get('largest'))} |"),
        "",
    ]
    identity = mini["identity"]
    same = all(identity["layers_equal"].values())
    table = mini["tables"]
    lines += [
        "## The MiniPOC",
        "",
        ("Each step is a craft that this script makes from the craft file "
        "`vessels/minipoc/minipoc.py` (ruling W12): the things of today are given by hand, then "
        "they go one by one. The pivot of today: the joints at the rudder root (the typed place "
        "moved to the new origin, CAD x 0.106091 m). The hinge of today: 0.618. The body of today: "
        "71.1 kg, the centre of gravity at the CAD point (0.85, 0, 0.135) m, the inertia of the "
        "typed craft. The tables of today: the four tables of `tests/data/crafts/minipoc_typed`. "
        "The propellers, the pods, the radars, the travels of the joints and flaps and the "
        "actuators of the craft file are those of the typed craft (read: the places are equal "
        "after the move of the origin). Three numbers of the craft file follow the typed craft "
        "and not Gomboc (the yaw travel, the propeller limit, the wake fraction): they did not "
        "change, so they are not steps."),
        "",
        (f"Step 4 is the craft of `hs.load`: the layer ids (shape, mechanism, mass, propulsion, "
        f"sensors, actuation, references) are {'all equal' if same else 'NOT all equal'}; the "
        f"whole id differs ({identity['whole'][0]} against {identity['whole'][1]}) because the "
        "variant is written in body axes and the craft file in CAD axes; the plain captive case "
        f"of the two is {'equal bit for bit' if identity['plain_bits_equal'] else 'NOT equal'}."),
        "",
        "The table of step 3: the maker (`scripts/make_tables.py`) on the Reynolds range of "
        f"today's table of `YAN_Minipoc_v6` ({mini['new_table']['re_range'][0]:.6g} to "
        f"{mini['new_table']['re_range'][1]:.6g}, not on the grid), its flap range, the hinge "
        f"{mini['new_table']['hinge']} (digest {mini['new_table']['digest']}). A control table at "
        "the hinge of today on that range: its arrays against today's table: "
        + ", ".join(f"{k} {'equal' if v else 'NOT equal'}" for k, v in table["equal"].items())
        + f" (digests {table['digest_today']} today, {table['digest_control']} control: the "
        "digest also holds the tool text).",
        "",
        "### Step 0: the typed MiniPOC at the CAD origin",
        "",
        ("The typed MiniPOC with each place moved by `-dr`, written in CAD axes, its yaw axis "
        "negated (the yaw angles negated), against the typed MiniPOC. With the rotation rates of "
        "`NU` the difference is not round-off: the straight wake of a captive solve runs along "
        "the velocity of the body origin (`straight_step_wake`, `hydrosandbox.sim.simulator`), "
        "and the two origins have two velocities. Each result has the health line `captive: "
        "rotation rate with a straight wake`. With the rates at 0, or with the wake of the moved "
        "craft along the velocity of the old origin (a diagnostic of this script, `wake_along`), "
        "the difference is round-off:"),
        "",
        *_step0_table(mini),
        *_step_table(mini, "0"),
    ]
    titles = {"1a": "Step 1a: the spline shapes (the whole front file)",
              "1b": "Step 1b: the front file as one half and its mirror",
              "2": "Step 2: the pivot at the origin of the aft file",
              "3": "Step 3: the hinge of the file",
              "4": "Step 4: the mass and the centre of gravity of the file",
              "4k": "Step 4k: the kept tables of the craft file"}
    ends = mini["flap_ends_y_m"]

    def flap_words(step: str) -> str:
        return "; ".join(
            f"{name} eta {item['eta'][0]:.5f} to {item['eta'][1]:.5f} (y {item['y_m'][0]:.6f} to "
            f"{item['y_m'][1]:.6f} m)" for name, item in ends[step].items())

    words = {
        "1a": ("The lifting parts from the two `.foil` files (spline kind), with the pivot, the "
               "hinge, the body and the tables of today. The front file is the whole file "
               "(ruling W2): its halves meet 0.125 mm off the centre plane, the tips differ by "
               "0.77 mm. The flaps are those of the craft file with the hinge of today: their "
               "ends come from `span_m` (ruling W10), not from the `eta` of the typed craft. "
               f"Step 0: {flap_words('0')}. Step 1a: {flap_words('1a')}. A flap end is a hard "
               "point of the lattice."),
        "1b": "The front file as its starboard half and the mirror of it about the plane where "
              "the halves meet (file y -0.372; craft y 0.125 mm to port of the centre plane): a "
              "copy of the file with the starboard elements only, each marked "
              "`DuplicatedAndReflected` with the name of its port twin (the rule of the reader "
              "and of the aft file), written by this script to the store folder. Against 1a, "
              "this is the effect of the asymmetry of the file.",
        "2": "The joints at the origin of the aft file (CAD x 0.084641 m, 21.45 mm aft of the "
             "rudder root). At zero angles the pivot has no effect; in the moved case and in the "
             "trims it has. The joint loads (one step of `advance` from the Warp trim with no "
             "tables, the moment about each joint axis, N m; the yaw loads in the sign of the "
             "typed craft):",
        "3": "The flaps with the hinge of the file (0.5948 in place of 0.618) and the table of "
             "that hinge on today's Reynolds range.",
        "4": "The body of the file: 55.54 kg, the centre of gravity at the CAD point (0.794, 0, "
             "0.185) m, the inertia from the radii of the file with that mass.",
        "4k": "The route of the craft file: `tables=\"kept\"`, the four kept tables on the "
              "Reynolds range rounded outward on the grid of factor 2 ** 0.25. Against 4 this is "
              "the effect of the Reynolds axis alone.",
    }
    for step in ("1a", "1b", "2", "3", "4", "4k"):
        lines += [f"### {titles[step]}", "", words[step], ""]
        if step == "2":
            lines += _joint_table(mini, ("today", "0", "1a", "2", "3", "4"))
        lines += _step_table(mini, step)
        if step == "1a":
            lines += _strips_table(mini)
    lines += [
        "### The trims of the MiniPOC",
        "",
        ("Angles in degrees, the shaft in rev/s, the heave in m/s (the body velocity of the "
         "trim). The last three columns: the side force (N) and the roll and yaw moments (N m) "
         "that the straight trim leaves, about the point of this record (rows that it does not "
         "solve; each step from 1a has the "
         "health line \"the craft or its commands are not symmetric; this motion cannot trim "
         "it\" for the rows above their tolerance)."),
        "",
        *_trim_table(mini, MINIPOC_STEPS, keys, ("force_y", "moment_x", "moment_z")),
        ("The asymmetry (ruling W2): the side force and the roll and yaw moments straight ahead "
         "at 6 m/s (no sway, no rate, no angle, no tables; N and N m, about the point of this "
         "record):"),
        "",
        "| Step | Fy | Mx | Mz | Fz |",
        "|---|---|---|---|---|",
    ]
    for step, item in mini["straight"].items():
        total = item["total"]
        lines.append(f"| {step} | {total[1]:.4f} | {total[3]:.4f} | {total[5]:.4f} | "
                     f"{total[2]:.2f} |")
    lines.append("")
    geo = kite["geometry"]
    times = kite["times"]
    lines += [
        "## The kitefoil",
        "",
        ("Step 1 is the craft file `vessels/kitefoil/kitefoil.py` as `hs.load` gives it: the "
        "front wing, the stabiliser and the mast cut from the STEP file (solid kind, the cuts "
        "chosen by the tolerance rule, 0.01 of the mean chord). It also differs from the typed "
        "kitefoil by: the flap `elevator` given by `span_m` in place of `eta`; the nose of the "
        "fuselage rounded to 0.1 micrometre; the body made from the same numbers. Its tables: "
        f"{kite['jobs']['raw']} tables made by the maker for the airfoils of the solid craft, on "
        "the range of the maker of today (0.8 x 3 m/s x c / nu to 1.25 x 10 m/s x c / nu, the "
        "speeds of today's kitefoil tables, c the chords of the strips that read the airfoil; not "
        "on the grid), so that the difference is the shape and its airfoils. Step 1k: the "
        f"{kite['jobs']['kept']} kept tables of the craft file (speed range 3 to 5 m/s, rounded "
        "on the grid)."),
        "",
        "### Step 0: the typed kitefoil at the CAD origin",
        "",
        *_step0_table(kite),
        *_step_table(kite, "0"),
        "### Step 1: the solid craft file",
        "",
        *_step_table(kite, "1"),
        "### Step 1k: the kept tables",
        "",
        *_step_table(kite, "1k"),
        "### The trims of the kitefoil",
        "",
        ("The kitefoil has no propeller: the trim does not solve the force along x (the row "
         "left in the column force_x is the drag that a kite pull holds). The side force and "
         "the roll moment left come with the health line \"not symmetric\"."),
        "",
        *_trim_table(kite, KITEFOIL_STEPS, ("flight/pitch", "command/elevator", "flight/heave"),
                     ("force_x", "force_y", "moment_x", "moment_z")),
        "### The geometry of the solid kind",
        "",
        ("For each solid part: the cuts that the rule chose; the gate (the distance of the blend "
        "to the solid over the mean chord, `source_distance`); the leading-edge and the "
        "trailing-edge point of the blend against an exact cut of the solid at 400 equal steps "
        "of `eta` (ruling X24), over the mean chord, with the `eta` of the largest."),
        "",
        "| Part | Cuts | Mean chord (m) | Gate | Leading edge (eta) | Trailing edge (eta) |",
        "|---|---|---|---|---|---|",
    ]
    for name, item in geo.items():
        le, te = item["edges_400"]["leading"], item["edges_400"]["trailing"]
        lines.append(f"| {name} | {item['cuts']} | {item['mean_chord_m']:.6f} | "
                     f"{item['gate_over_mean_chord']:.4f} "
                     f"({'pass' if item['gate_passed'] else 'FAIL'}) | "
                     f"{le['over_mean_chord']:.4f} ({le['eta']:.4f}) | "
                     f"{te['over_mean_chord']:.4f} ({te['eta']:.4f}) |")
    first, kept = times["first"], times["kept"]
    lines += [
        "",
        (f"The build of the solid parts (one mesh, a new process each): first build, empty store, "
        f"{first['seconds']:.1f} s (kernel: {first['kernel']}); kept build from that store "
        f"{kept['seconds']:.2f} s (kernel: {kept['kernel']})."),
        "",
    ]
    lines += _not_known(record)
    return lines


def _not_known(record: Mapping[str, Any]) -> list[str]:
    mini, kite = record["minipoc"], record["kitefoil"]
    step0 = [mini["differences"]["0"]["today"]["cases"][label]["values"]
             for label in ("trim", "trim_tables")]
    angle = max(abs(v) for values in step0 for k, v in values.items()
                if k in ("flight/pitch", "flight/roll")
                or (k.startswith("command/") and "shaft" not in k))
    velocity = max(abs(v) for values in step0 for k, v in values.items()
                   if k in ("flight/surge", "flight/heave"))
    shaft = max(abs(v) for values in step0 for k, v in values.items() if "shaft" in k)
    top = STRIP_COUNTS[-1]

    def struts(step: str, count: int | None) -> tuple[float, float]:
        item = mini["strips"][f"{step}/{count}/straight"]
        return (item["parts"]["front_strut_port"][1], item["parts"]["front_strut_stbd"][1])

    rule0, rule1 = struts("0", None), struts("1a", None)
    top0, top1 = struts("0", top), struts("1a", top)
    left = {step: mini["results"][step]["trim"]["rows_left"] for step in ("1a", "1b", "4")}
    geo = kite["geometry"]
    edge = max(max(item["edges_400"]["leading"]["over_mean_chord"],
                   item["edges_400"]["trailing"]["over_mean_chord"]) for item in geo.values())
    gate = max(item["gate_over_mean_chord"] for item in geo.values())
    return [
        "## What is measured and what is not known",
        "",
        ("- Each number of this record is measured, one run, on the machine above. No number is "
         "estimated. No band and no verdict: the last step gives the new values."),
        ("- Step 0 with the rates of `NU`: the difference is the straight wake of a captive "
         "solve, which runs along the velocity of the body origin. Measured: with the rates at "
         "0, or with the wake of the old origin, it falls to round-off. So each number against "
         "today with these cases holds it. The trims have no rate. Ruling W3 expected round-off "
         "for step 0; with rates the model does not give it."),
        (f"- The Warp trims are fp32: step 0 of the MiniPOC moves an angle of a trim by up to "
         f"{_g(angle)} rad (the pitch and the commands of the joints and flaps), a body velocity "
         f"of the trim (surge, heave) by up to {_g(velocity)} m/s and a shaft speed by up to "
         f"{_g(shaft)} rev/s against today. That is the floor of a trim difference."),
        ("- The joint loads are those of one step of `advance` from each Warp trim (fp32). A "
         "captive result has no joint load."),
        (f"- Step 1a, the front struts: at the strip count of the rule the side force of each "
         f"front strut straight ahead is {rule0[0]:.2f} / {rule0[1]:.2f} N (step 0) and "
         f"{rule1[0]:.2f} / {rule1[1]:.2f} N (1a); with {top} strips at least on the front foil "
         f"it is {top0[0]:.2f} / {top0[1]:.2f} N and {top1[0]:.2f} / {top1[1]:.2f} N. The spline "
         "front foil has two more hard points (the element breaks), so its lattice near the "
         "strut feet is not that of the typed foil. Measured: the strut loads of 1a follow the "
         "front foil, not the struts (the two crafts of the diagnostic of step 1a). So a part of "
         "the difference of 1a at the counts of the rule is the lattice near the junctions; how "
         "much of each total: cause not shown."),
        (f"- The straight trims of the craft file leave the rows that they do not solve: step "
         f"1a Fy {left['1a']['force_y']:.3g} N, Mx {left['1a']['moment_x']:.3g} N m, Mz "
         f"{left['1a']['moment_z']:.3g} N m (the whole front file, ruling W2); 1b "
         f"{left['1b']['force_y']:.3g} N, {left['1b']['moment_x']:.3g} N m, "
         f"{left['1b']['moment_z']:.3g} N m; step 4 {left['4']['force_y']:.3g} N, "
         f"{left['4']['moment_x']:.3g} N m, {left['4']['moment_z']:.3g} N m. Each such trim "
         "has the health line \"not symmetric\". A trim that solves the side rows is not in "
         "this record."),
        ("- The cause of each difference of steps 1 to 4 is the change of that step: the steps "
         "change one thing each. Which part of the shape (the splines, the incidence about the "
         "quarter chord, the lattice that the new shape gives, the flap ends from `span_m`, the "
         "wake length from the span) "
         "gives which part of a difference of step 1: cause not shown."),
        ("- The kitefoil step 1 holds the solid shape, its airfoils (the strip airfoils of the "
         "cuts), the flap by `span_m` and the rounded nose of the fuselage together: which of "
         "these gives which part: cause not shown."),
        ("- The confidence of NeuralFoil is below 0.5 in some cells of the tables of today and "
         "of the new tables (the health lines of each result, in `stage3.json`): the section "
         "drag there is not reliable. Not examined here."),
        (f"- The kitefoil solid kind: the largest gate value is {gate:.4f} and the largest edge "
         f"difference at 400 places is {edge:.4f} of the mean chord (the tolerance is 0.01). A "
         "miss between two of the 400 places is not known. The gate measures from the blend to "
         "the solid only (a stated limit of the solid kind)."),
        ("- Not measured: the linear model of the trims (design section 11 does not ask for it); "
         "the MiniPOC at another speed; the kitefoil with joints (it has none)."),
    ]


if __name__ == "__main__":
    raise SystemExit(main())
