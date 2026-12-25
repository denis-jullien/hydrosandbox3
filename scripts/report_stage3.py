"""The report of stage 3 (design section 11; plan task 11): the MiniPOC and the kitefoil as craft
files against the frozen typed crafts of stage 2, step by step.

    pixi run python -m scripts.report_stage3 STORE_FOLDER [--fresh] [--against CACHE_FILE]

Run it from the root of the repository, in the default environment (`-m`: the script reads the
baseline cases of `tests/baseline`). It writes `docs/validation/stage3.md`, the appendix
`docs/validation/stage3-parts.md` and `docs/validation/stage3.json`. The store folder keeps the
cuts of the kitefoil, the made drag tables, the jobs files and a cache of the records of a run
(`--fresh` empties it; a cache made by another code id, other report scripts or other inputs, the
files of the two craft folders, of `tests/baseline` and of the frozen fixtures, is refused); it
is not a folder of the repository. When a drag table is missing, the script writes the jobs file
and stops with the one command that makes the tables (NeuralFoil, the pixi environment
`tables`), as `hs.build` does for `tables="kept"`; run that command, then this script again.
`--against` compares each number of the records with the cache file of an earlier run, bit for
bit (+0.0 and -0.0 differ), and writes the result into the record, with the number paths that
only one of the two runs has.

The kept trims (stage 4). A simulator of the script that is built with the store (the variants
MiniPOC 4k and kitefoil 1 and 1k; the others are built with no store) keeps each trim that it
makes in the store folder (`hs.build(..., store=)`), and a later run on the same folder reads
these trims and makes no step: the numbers are the same, but `time_s` of such a trim is then the
time of a read. `--fresh` empties the cache of the records only, not the kept trims. To
measure the trims, run on a new store folder with a copy of the `drag_table` folder of an old
store.

The tooling of the comparison (one physical motion on two crafts, rulings W3 and W12) is in
`scripts/report_tools.py`.

Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import importlib.util
import json
import re
import shutil
import struct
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
from hydrosandbox.definition.section_table import make_command, section_id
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
    - `1c`: `1b` with its plane of symmetry on the centre plane of the craft (the front unit
      0.125 mm to starboard): a craft symmetric about the centre plane;
    - `2`: `1a` with the joints of the file (the pivot at the origin of the aft file);
    - `3`: `2` with the flaps of the file (the hinge of the file, 0.5948);
    - `4`: `3` with the body of the file: the craft file as `hs.load` gives it.
    """
    file = hs.load(MINIPOC_FILE, params={})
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
    # The same mirrored file with its plane of symmetry on the centre plane of the craft: the
    # whole front unit moves 0.125 mm to starboard (`1c`).
    centred = hs.FoilFile(path, at_m=(0.86759, 0.0, 0.04861))
    _, mirrored = module.front_parts(centred, incidence_deg)
    centred_parts = {part.name: part for part in turned_parts(MINIPOC_AXES, mirrored)}
    step1 = Change(joints=today_joints, flaps=today_flaps, body=today_body)
    return {
        "1a": rebuilt(loaded, step1, name="minipoc_1a"),
        "1b": rebuilt(loaded, dataclasses.replace(step1, parts=half_parts), name="minipoc_1b"),
        "1c": rebuilt(loaded, dataclasses.replace(step1, parts=centred_parts),
                      name="minipoc_1c"),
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
    sim = hs.build(craft, made, solve, store=variant.store, hulls=False)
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
    second run after a stop (a missing table) does not make them again. `--fresh` empties it.

    The cache holds the code that made its records (`_code`: the commit, `hs.code_id()` of the
    package, the SHA-256 of the two report scripts and the SHA-256 of the other inputs,
    `INPUTS`). A cache of another code id, of other report scripts or of other inputs is
    refused: run with `--fresh`. So a record is never the mix of two codes or of two sets of
    inputs. A file that the script reads outside these (an installed package) is not in the
    key."""

    def __init__(self, path: Path, fresh: bool) -> None:
        self.path = path
        self.items: dict[str, Any] = {}
        self.made = 0
        code = code_key()
        if path.is_file() and not fresh:
            self.items = json.loads(path.read_text(encoding="utf-8"))
            kept = self.items.get("_code", {})
            if {k: kept.get(k) for k in ("code_id", "scripts", "inputs")} != {
                    k: code[k] for k in ("code_id", "scripts", "inputs")}:
                raise SystemExit(
                    f"report: the cache {path} was made by other code ({kept}); this code is "
                    f"{code}. Run again with --fresh.")
        else:
            self.items = {"_code": code}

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


INPUTS = ("vessels/minipoc", "vessels/kitefoil", "tests/baseline", "tests/data/crafts")
"""The folders whose files the script reads besides `src/` and the two scripts: the craft files
and their `.foil` and STEP files, the cases and the adapter of the baseline (`NU`, `MOVED`, the
trims), the baseline file and the frozen fixtures."""


def inputs_key() -> str:
    """The SHA-256 of the files of `INPUTS` (each path, sorted, then its bytes); `__pycache__`
    left out."""
    found = hashlib.sha256()
    for folder in INPUTS:
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                found.update(str(path.relative_to(ROOT)).encode())
                found.update(path.read_bytes())
    return found.hexdigest()[:16]


def code_key() -> dict[str, str]:
    """The commit of the worktree, `hs.code_id()`, the SHA-256 of the two report scripts and
    the SHA-256 of the files of `INPUTS`."""
    run = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                         check=False)
    scripts = hashlib.sha256()
    for name in ("report_stage3.py", "report_tools.py"):
        scripts.update((ROOT / "scripts" / name).read_bytes())
    return {"commit": run.stdout.strip(), "code_id": hs.code_id(),
            "scripts": scripts.hexdigest()[:16], "inputs": inputs_key()}


def _plain(value: object) -> object:
    if isinstance(value, np.ndarray):
        return cast(Array, value).tolist()
    if isinstance(value, np.generic):
        return cast(Any, value).item()
    return str(value)


# The MiniPOC.

MINIPOC_STEPS = ("today", "0", "1a", "1b", "1c", "2", "3", "4", "4k")
MADE_FRONT_FILE = ("1b", "1c")
"""The steps whose front foil is the `.foil` file that the script writes into the store folder
(`half_mirror_file`)."""
IDS_NOTE = ("The whole ids of 1b and 1c are left out (null): the whole id holds the path of each "
            "source as written, and the front file of these steps is a file that the script "
            "writes into the store folder, so their whole id changes with the folder. Their layer "
            "ids are given.")
"""The rows of the MiniPOC: the typed MiniPOC of stage 2, then the steps. `1b` (the front file as
its starboard half and the mirror of it) is compared with `1a`; `2` follows `1a`; `4k` (the kept
tables of the craft file, the route of `tables="kept"`) is compared with `4`."""
MINIPOC_BEFORE = {"0": "today", "1a": "0", "1b": "1a", "1c": "1b", "2": "1a", "3": "2", "4": "3",
                  "4k": "4"}


def minipoc_tables(store: Store) -> dict[str, Any]:
    """The tables of the MiniPOC: those of the typed MiniPOC (`tests/data/crafts/minipoc_typed`),
    the jobs of the table of the hinge of the file (0.5948) and of a control table at the hinge of
    today (0.618), both on the Reynolds range of today's table of that airfoil (not on the grid),
    and the kept jobs of the craft file (`tables="kept"`)."""
    today = adapter.saved_tables("minipoc")
    loaded = hs.load(MINIPOC_FILE, params={})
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
    # "none": the record of stage 3 is in unbounded water (free-surface design D1).
    solve = cast(hs.Solve, tables["solve"]).with_(tables=None, free_surface="none")
    zero = (0.0, 0.0, 0.0)
    flipped = tuple(YAW)
    return {
        "today": Variant(typed, typed_solve, today, zero, ()),
        "0": Variant(moved_craft(typed, MINIPOC_DR, MINIPOC_AXES, YAW), typed_solve, today,
                     MINIPOC_DR, flipped),
        "1a": Variant(crafts["1a"], solve, today, MINIPOC_DR, flipped),
        "1b": Variant(crafts["1b"], solve, today, MINIPOC_DR, flipped),
        "1c": Variant(crafts["1c"], solve, today, MINIPOC_DR, flipped),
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
    loaded = hs.load(KITEFOIL_FILE, params={})
    # "none": the record of stage 3 is in unbounded water (free-surface design D1).
    solve = cast(hs.Solve, loaded.solve).with_(tables=None, free_surface="none")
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
    loaded = hs.load(KITEFOIL_FILE, params={})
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
    loaded = hs.load(MINIPOC_FILE, params={}).craft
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
        "step4_trim": trim_check("file_minipoc_gomboc", "sim/warp/trim", results["4"]["trim"]),
    })
    craft_ids = {step: dict(v.craft.ids._asdict()) for step, v in variants.items()}
    for step in MADE_FRONT_FILE:
        craft_ids[step]["whole"] = None
    straight = {step: cache.get(f"minipoc/{step}/captive/straight",
                                lambda v=variants[step]: captive_case(v, STRAIGHT, {}, False))
                for step in ("today", "0", "1a", "1b", "1c", "2", "3", "4")}
    strips = {}
    for step in ("0", "1a"):
        for count in STRIP_COUNTS:
            variant = variants[step]
            if count is not None:
                variant = variant._replace(
                    solve=variant.solve.with_part("front_foil", least_strips=count))
            for case, nu, angles in (("straight", STRAIGHT, {}), ("NU", np.asarray(NU), {}),
                                     ("moved", np.asarray(NU), moved)):
                strips[f"{step}/{count}/{case}"] = cache.get(
                    f"minipoc/{step}/strips/{count}/{case}",
                    lambda v=variant, n=nu, a=angles: captive_case(v, n, a, False))
    def ends_of() -> dict[str, dict[str, dict[str, list[float]]]]:
        found: dict[str, dict[str, dict[str, list[float]]]] = {}
        for step in ("0", "1a"):
            foil = variants[step].craft.part("front_foil", hs.Foil)
            for flap in foil.flaps:
                ends = flap_range(foil, flap)
                found.setdefault(step, {})[flap.name] = {
                    "eta": [float(e) for e in ends],
                    "y_m": [float(foil.shape.station(e).le_m[1]) for e in ends]}
        return found

    flap_ends = cache.get("minipoc/flap_ends", ends_of)
    strips_difference = {
        f"{count}/{case}": case_difference(strips[f"0/{count}/{case}"],
                                           strips[f"1a/{count}/{case}"], scale)
        for count in STRIP_COUNTS for case in ("straight", "NU", "moved")}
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
            "ids": craft_ids, "ids_note": IDS_NOTE, "straight": straight, "strips": strips,
            "swaps": swaps,
            "flap_ends_y_m": flap_ends, "strips_difference": strips_difference,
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
            "ids": {step: dict(v.craft.ids._asdict()) for step, v in variants.items()},
            "solve_ids": {step: {"mesh": v.solve.mesh_id, "flow": v.solve.flow_id}
                          for step, v in variants.items()}}


SKIPPED = ("_code", "listing_s", "measure_s", "kitefoil/build_times")
"""The cache keys that `compared` does not compare: the code key and the times."""
TIMES = ("time_s", "seconds", "edges_s")


def _numbers(value: Any, path: str, found: dict[str, float]) -> None:
    """Each number of `value` by its path (times left out)."""
    if isinstance(value, dict):
        for key, item in cast(dict[str, Any], value).items():
            if key not in TIMES:
                _numbers(item, f"{path}/{key}", found)
    elif isinstance(value, list):
        for index, item in enumerate(cast(list[Any], value)):
            _numbers(item, f"{path}/{index}", found)
    elif isinstance(value, int | float):
        found[path] = float(value)


def same_bits(a: float, b: float) -> bool:
    """True when `a` and `b` have the same bits as float64 (+0.0 and -0.0 differ); a NaN equals a
    NaN."""
    if np.isnan(a) and np.isnan(b):
        return True
    return struct.pack("<d", a) == struct.pack("<d", b)


def compared(now: Mapping[str, Any], path: Path, label: str | None = None) -> dict[str, Any]:
    """The records of this run against the cache `path` of an earlier run: each number of the
    records that both have, bit for bit (`same_bits`); the number paths of these records that
    only one run has; the records that only one has."""
    other = json.loads(path.read_text(encoding="utf-8"))
    mine: dict[str, float] = {}
    theirs: dict[str, float] = {}
    keys = [k for k in now if k in other and k not in SKIPPED]
    for key in keys:
        _numbers(now[key], key, mine)
        _numbers(other[key], key, theirs)
    common = [p for p in mine if p in theirs]
    paths_now = sorted(p for p in mine if p not in theirs)
    paths_before = sorted(p for p in theirs if p not in mine)
    moved = []
    for p in common:
        a, b = theirs[p], mine[p]
        if not same_bits(a, b):
            moved.append({"path": p, "before": a, "now": b, "difference": b - a})
    moved.sort(key=lambda item: -abs(item["difference"]))
    return {"cache": str(path), "code": other.get("_code"), "label": label,
            "records": len(keys),
            "numbers": len(common), "equal": len(common) - len(moved), "moved": moved[:40],
            "moved_count": len(moved),
            "paths_only_now_count": len(paths_now), "paths_only_now": paths_now[:40],
            "paths_only_before_count": len(paths_before), "paths_only_before": paths_before[:40],
            "only_now": sorted(k for k in now if k not in other and k not in SKIPPED),
            "only_before": sorted(k for k in other if k not in now and k not in SKIPPED)}


def shared_health(record: dict[str, Any]) -> dict[str, Any]:
    """`record` with each list of health lines replaced by the indices of its lines in one list
    `health_lines` (each line one time): the JSON keeps each line one time."""
    lines: list[str] = []
    index: dict[str, int] = {}

    def walk(value: Any) -> Any:
        if isinstance(value, dict):
            items = cast(dict[str, Any], value)
            out: dict[str, Any] = {}
            for key, item in items.items():
                if key == "health" and isinstance(item, list):
                    out[key] = [index.setdefault(str(line), len(index))
                                for line in cast(list[Any], item)]
                else:
                    out[key] = walk(item)
            return out
        if isinstance(value, list):
            return [walk(item) for item in cast(list[Any], value)]
        return value

    found = cast(dict[str, Any], walk(record))
    lines = sorted(index, key=lambda line: index[line])
    found["health_lines"] = lines
    return found


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("store", type=Path, nargs="?",
                        help="the store folder (cuts, drag tables, jobs files, the cache)")
    parser.add_argument("--fresh", action="store_true",
                        help="make each record again (the cache of the store folder is emptied)")
    parser.add_argument("--out", type=Path, default=OUT, help="the folder of stage3.md and .json")
    parser.add_argument("--against", type=Path, action="append", default=[],
                        help="the cache file of an earlier run: compare each number by bits")
    parser.add_argument("--against-label", action="append", default=[],
                        help="the commit of the run of each --against (a cache with no code key)")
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
    record["measured_at"] = cache.items.get("_code")
    record["fresh"] = bool(args.fresh)
    record["kernel"] = solid_file.kernel_counts()
    labels = [*args.against_label, *([None] * len(args.against))]
    record["against"] = [compared(cache.items, cast(Path, p), labels[i])
                         for i, p in enumerate(args.against)]
    out = cast(Path, args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "stage3.json").write_text(json.dumps(shared_health(record), indent=1,
                                                default=_plain) + "\n",
                                     encoding="utf-8")
    (out / "stage3.md").write_text(markdown(record), encoding="utf-8")
    (out / "stage3-parts.md").write_text(parts_markdown(record), encoding="utf-8")
    print(f"wrote {out / 'stage3.md'} and {out / 'stage3.json'} ({record['run_s']:.0f} s)")
    return 0


# The text of the record.

MINIPOC_CHANGES = {
    "0": "the typed MiniPOC moved to the CAD origin, written in CAD axes, yaw axis up",
    "1a": "the spline parts of the two `.foil` files (whole front file); pivot, hinge 0.618 "
          "and body of today",
    "1b": "1a with the front file as its starboard half and its mirror about the meet plane "
          "(against 1a)",
    "1c": "1b with the plane of symmetry on the centre plane (against 1b)",
    "2": "the pivot at the origin of the aft file (against 1a)",
    "3": "the hinge of the file, 0.5948",
    "4": "the mass and the centre of gravity of `Parameters.bic`: the craft file",
    "4k": "the kept tables of the craft file (against 4)",
}
MINIPOC_TABLES = {
    "0": "today", "1a": "today", "1b": "today", "1c": "today", "2": "today",
    "3": "today + YAN 0.5948", "4": "today + YAN 0.5948", "4k": "kept",
}
KITEFOIL_CHANGES = {
    "0": "the typed kitefoil moved 88 mm to the CAD origin, written in CAD axes",
    "1": "the craft file: solid parts cut from the STEP file",
    "1k": "the kept tables of the craft file (against 1)",
}
KITEFOIL_TABLES = {"0": "today", "1": "53 on today's range", "1k": "kept"}


def _g(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "-"
    if value == 0.0:
        return "0"
    return f"{value:.{digits}g}"


def _deg(value: float | None) -> str:
    return "-" if value is None else f"{np.degrees(value):.3g}"


def _largest(cases: Mapping[str, Any], field: str) -> tuple[str | None, float | None]:
    found = [(case, cases[case][field]) for case in CAPTIVE_CASES
             if case in cases and cases[case][field] is not None]
    if not found:
        return None, None
    case, value = max(found, key=lambda item: item[1])
    return case, value


def _trim_words(cases: Mapping[str, Any]) -> str:
    trims = [cases[t] for t in ("trim", "trim_tables") if t in cases]
    angles = [t for t in trims if t.get("converged") and t.get("angle")]
    if not angles:
        return "-"
    worst = max(angles, key=lambda t: abs(t["angle_rad"]))
    if worst["angle_rad"] == 0.0:
        return "0"
    words = f"{_deg(worst['angle_rad'])} deg {worst['angle'].split('/')[-1]}"
    speeds = [t for t in trims if t.get("converged") and t.get("speed")]
    if speeds:
        shaft = max(speeds, key=lambda t: abs(t["speed_revps"]))
        words += f"; shaft {_g(shaft['speed_revps'])} rev/s"
    return words


def _summary_rows(name: str, part: Mapping[str, Any], changes: Mapping[str, str],
                  tables: Mapping[str, str]) -> list[str]:
    rows = []
    for step, change in changes.items():
        cases = part["differences"][step]["before"]["cases"]
        today = part["differences"][step]["today"]["cases"]
        case, force = _largest(cases, "force_n")
        rel = cases[case]["force_rel"] if case else None
        mcase, moment = _largest(cases, "moment_nm")
        pcase, pforce = _largest(cases, "part_force_n")
        part_words = "-" if not pforce else (
            f"{_g(pforce)} N {cases[pcase]['part']} ({pcase})")
        tcase, tforce = _largest(today, "force_rel")
        note = " **(mostly the lattice: see 1a)**" if (name, step) == ("MiniPOC", "1a") else ""
        rows.append(
            f"| {name} {step} | {change}{note} | {tables[step]} | "
            + ("0 (the captive cases do not read the mass)" if not force else
               f"{_g(force)} N, {_g(rel)} ({case})")
            + " | " + ("0" if not moment else f"{_g(moment)} N m ({mcase})")
            + f" | {part_words} | {_trim_words(cases)} | {_g(tforce)} ({tcase}) |")
    return rows


def _step_table(part: Mapping[str, Any], step: str) -> list[str]:
    """The difference of one step against the step before, case by case."""
    block = part["differences"][step]["before"]
    lines = [(f"| Case (against {block['against']}) | dF (N) | dF / F | dM (N m) | dM / (F L) | "
              "dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |"),
             "|---|---|---|---|---|---|---|---|"]
    for case in CAPTIVE_CASES:
        row = block["cases"].get(case)
        if row is None:
            continue
        v = row["vector"]
        largest = "-" if not row["part_force_n"] else (
            f"{_g(row['part_force_n'])} ({row['part']})")
        lines.append(f"| {case} | {_g(row['force_n'])} | {_g(row['force_rel'])} | "
                     f"{_g(row['moment_nm'])} | {_g(row['moment_rel'])} | "
                     f"{_g(v[0])}, {_g(v[1])}, {_g(v[2])} | {_g(v[3])}, {_g(v[4])}, "
                     f"{_g(v[5])} | {largest} |")
    lines.append("")
    return lines


def _trim_table(part: Mapping[str, Any], steps: Sequence[str], keys: Sequence[str],
                rows: Sequence[str]) -> list[str]:
    lines = ["| Step | Trim | " + " | ".join(k.split("/")[-1] for k in keys) + " | "
             + " | ".join(f"{row} left" for row in rows) + " |",
             "|---|---|" + "---|" * (len(keys) + len(rows))]
    for step in steps:
        for label in ("trim", "trim_tables"):
            trim = part["results"][step].get(label)
            if trim is None:
                continue
            words = "none" if label == "trim" else "tripped"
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
            for row in rows:
                here = trim["rows_left"][row]
                own = trim["rows_left_own_origin"][row]
                cells.append(f"{here:.3g}" if here == own or row.startswith("force")
                             else f"{here:.3g} ({own:.3g})")
            lines.append(f"| {step} | {words} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _joint_table(part: Mapping[str, Any], steps: Sequence[str]) -> list[str]:
    joints = ("yaw_port", "rake_port")
    lines = ["| Step | " + " | ".join(f"{j}: flow, buoyancy, total" for j in joints) + " |",
             "|---|" + "---|" * len(joints)]
    for step in steps:
        trim = part["results"][step].get("trim")
        if not trim or not trim.get("converged"):
            continue
        cells = []
        for joint in joints:
            load = trim["joint_loads"][joint]
            cells.append(f"{load['flow_nm']:.4f}, {load['buoyancy_nm']:.4f}, "
                         f"{load['total_nm']:.4f}")
        lines.append(f"| {step} | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def _strip_numbers(part: Mapping[str, Any]) -> dict[str, Any]:
    """The numbers of the strip diagnostic that the text quotes."""
    diff = part["strips_difference"]
    top = STRIP_COUNTS[-1]
    typed = part["strips"]

    def fz(count: int | None, case: str) -> float:
        return float(typed[f"0/{count}/{case}"]["total"][2])

    lattice = abs(fz(top, "straight") - fz(None, "straight"))
    before = STRIP_COUNTS[-2]
    return {"diff": diff, "top": top, "lattice_n": lattice, "before": before,
            "last_step_n": abs(fz(top, "straight") - fz(before, "straight")),
            "strut": [float(diff[f"{n}/moved"]["parts"]["front_strut_port"]["force_n"])
                      for n in STRIP_COUNTS[2:]],
            "lattice_rel": lattice / abs(fz(None, "straight")),
            "lattice_nu_n": abs(fz(top, "NU") - fz(None, "NU")),
            "lattice_nu_rel": abs(fz(top, "NU") - fz(None, "NU")) / abs(fz(None, "NU"))}


def _strips_table(part: Mapping[str, Any]) -> list[str]:
    diff = part["strips_difference"]
    lines = [
        ("| least_strips | Foil strips (0, 1a) | 1a - 0, straight: dF, dM | plain: dF, dM | "
        "moved: dF, dM | moved, strut port, stbd: dF | Fz of 0, straight |"),
        "|---|---|---|---|---|---|---|",
    ]
    for count in STRIP_COUNTS:
        zero = part["strips"][f"0/{count}/straight"]
        one = part["strips"][f"1a/{count}/straight"]
        cells = []
        for case in ("straight", "NU", "moved"):
            row = diff[f"{count}/{case}"]
            cells.append(f"{_g(row['force_n'])}, {_g(row['moment_nm'])}")
        moved = diff[f"{count}/moved"]["parts"]
        struts = (f"{_g(moved['front_strut_port']['force_n'])}, "
                  f"{_g(moved['front_strut_stbd']['force_n'])}")
        lines.append(f"| {count or 'rule (16)'} | {zero['strips']['front_foil']}, "
                     f"{one['strips']['front_foil']} | " + " | ".join(cells)
                     + f" | {struts} | {zero['total'][2]:.2f} |")
    lines.append("")
    return lines


def _step0_table(part: Mapping[str, Any]) -> list[str]:
    against = part["differences"]["0"]["today"]["cases"]
    lines = [("| Case | `NU` (rates 0.02, 0.03, 0.04 rad/s) | rates 0 | `NU`, the wake of the old "
             "origin |"), "|---|---|---|---|"]
    for case in CAPTIVE_CASES:
        a, b, c = against[case], part["step0"][case]["norate"], part["step0"][case]["wake"]
        lines.append(f"| {case} | {_g(a['force_rel'])}, {_g(a['moment_rel'])} | "
                     f"{_g(b['force_rel'])}, {_g(b['moment_rel'])} | {_g(c['force_rel'])}, "
                     f"{_g(c['moment_rel'])} |")
    lines.append("")
    return lines


def _trims_count(record: Mapping[str, Any]) -> tuple[int, int]:
    trims = [item for boat in ("minipoc", "kitefoil")
             for step in record[boat]["results"].values()
             for label, item in step.items() if label.startswith("trim")]
    return sum(1 for t in trims if t.get("converged")), len(trims)


def _check_counts(record: Mapping[str, Any]) -> tuple[int, int]:
    """The checks of the today column against the baseline: equal, of."""
    found: list[Mapping[str, Any]] = []
    for boat in ("minipoc", "kitefoil"):
        checks = record[boat]["checks"]
        found += list(checks["captive"]["captive"].values())
        found.append(checks["captive"]["tie_plain"])
        if "result" in checks["captive"]:
            found.append(checks["captive"]["result"])
        found += [checks[k] for k in ("trim", "trim_tables") if k in checks]
    return sum(c.get("equal", 0) for c in found), sum(c.get("of", 0) for c in found)


NOT_SYMMETRIC = "not symmetric"
"""The words of the health line of a trim that cannot trim a craft that is not symmetric."""


def _flagged(trim: Mapping[str, Any]) -> bool:
    return any(NOT_SYMMETRIC in str(line) for line in trim.get("health", ()))


def _side_tolerances(part: Mapping[str, Any], steps: Sequence[str]) -> dict[str, float]:
    """The tolerance of the side-force row of each trim of `steps` with the health line "not
    symmetric" (from the text of the line), by step."""
    found: dict[str, float] = {}
    for step in steps:
        for label in ("trim", "trim_tables"):
            for line in part["results"][step].get(label, {}).get("health", ()):
                hit = re.search(r"force_y is \S+, above its tolerance (\S+):", str(line))
                if hit:
                    found[step] = float(hit.group(1))
    return found


def _repeat_words(record: Mapping[str, Any]) -> str:
    """The comparison with each earlier run (`--against`), and how this run was made."""
    how = []
    if record.get("fresh"):
        how.append("with `--fresh`")
    if record.get("listing_s") is None:
        how.append(f"the store held the {record['tables_made']} drag tables before the run: no "
                   "table was made")
    cuts = (record.get("kernel") or {}).get("cut")
    if cuts is not None:
        how.append(f"the cuts of the kitefoil were made in this run: {cuts} kernel cuts in the "
                   "whole process, the measures of the geometry section included" if cuts else
                   "the cuts of the kitefoil read from the store")
    found = []
    for r in record.get("against", []):
        words = (f"this run ({'; '.join(how)}) and the run at `{_run_name(r)}` give "
                 f"{r['equal']} of {r['numbers']} equal numbers in {r['records']} common "
                 "records, compared bit by bit")
        if r["moved_count"]:
            words += (f"; {r['moved_count']} moved (the largest by "
                      f"{_g(r['moved'][0]['difference'])} at `{r['moved'][0]['path']}`)")
        words += (f"; number paths only in this run: {r.get('paths_only_now_count', '-')}, only "
                  f"in the run before: {r.get('paths_only_before_count', '-')}; records only in "
                  f"this run: {len(r['only_now'])}, only in the run before: "
                  f"{len(r['only_before'])}")
        found.append(words)
    return "; ".join(found) or "no earlier run compared"


def _run_name(run: Mapping[str, Any]) -> str:
    return str(run.get("label") or (run.get("code") or {}).get("commit"))[:7]


def _results(record: Mapping[str, Any]) -> list[str]:
    mini, kite = record["minipoc"], record["kitefoil"]
    step0 = mini["differences"]["0"]["today"]["cases"]
    k0 = kite["differences"]["0"]["today"]["cases"]
    zero_m = max(step0[c]["force_rel"] for c in CAPTIVE_CASES)
    zero_k = max(k0[c]["force_rel"] for c in CAPTIVE_CASES)
    norate = max(mini["step0"][c]["norate"]["force_rel"] for c in CAPTIVE_CASES)
    norate_k = max(kite["step0"][c]["norate"]["force_rel"] for c in CAPTIVE_CASES)
    wake = max(mini["step0"][c]["wake"]["force_rel"] for c in CAPTIVE_CASES)
    wake_k = max(kite["step0"][c]["wake"]["force_rel"] for c in CAPTIVE_CASES)

    def today_of(step: str) -> Mapping[str, Any]:
        return mini["differences"][step]["today"]["cases"]

    one_a = today_of("1a")
    shares = "; ".join(f"{c} {_g(step0[c]['force_rel'])} and {_g(one_a[c]['force_rel'])}"
                       for c in CAPTIVE_CASES)
    later = [today_of(s)[c]["force_rel"] for s in ("2", "3", "4", "4k") for c in CAPTIVE_CASES
             if c in today_of(s)]
    made_case = {s: max((c for c in CAPTIVE_CASES if c in today_of(s)),
                        key=lambda c, s=s: today_of(s)[c]["force_rel"])
                 for s in MADE_FRONT_FILE}
    made = {s: today_of(s)[made_case[s]]["force_rel"] for s in MADE_FRONT_FILE}
    made_words = (f"1b and 1c ({made_case['1b']}, the largest case)"
                  if made_case["1b"] == made_case["1c"] else
                  f"1b ({made_case['1b']}) and 1c ({made_case['1c']}), the largest case of each")
    s = _strip_numbers(mini)
    d = s["diff"]
    plain = ", ".join(f"{_g(d[f'{n}/NU']['force_n'])}" for n in STRIP_COUNTS[1:])
    moved = ", ".join(f"{_g(d[f'{n}/moved']['force_n'])}" for n in STRIP_COUNTS[1:])
    strut = ", ".join(_g(v) for v in s["strut"])
    strut_words = (
        f"The strut differences do not fall after {STRIP_COUNTS[2]} strips (moved, port strut: "
        f"{strut} N)." if all(a <= b for a, b in zip(s["strut"], s["strut"][1:], strict=False))
        else f"The strut differences from {STRIP_COUNTS[2]} strips (moved, port strut): {strut} "
        "N.")
    four = mini["differences"]["4"]["before"]["cases"]["trim"]["values"]
    trim4 = mini["results"]["4"]["trim"]["values"]
    file_today = {label: mini["differences"]["4"]["today"]["cases"][label]["values"]
                  for label in ("trim", "trim_tables")}

    def trim_move(values: Mapping[str, float]) -> str:
        return (f"pitch {_deg(values['flight/pitch'])} deg, rake "
                f"{_deg(values['command/rake_port'])} deg, shaft "
                f"{_g(values['command/shaft_port'])} rev/s and heave "
                f"{_g(values['flight/heave'])} m/s")

    k1 = kite["differences"]["1"]["before"]["cases"]
    geo = kite["geometry"]
    edge = max(max(item["edges_400"]["leading"]["over_mean_chord"],
                   item["edges_400"]["trailing"]["over_mean_chord"]) for item in geo.values())
    gate = max(item["gate_over_mean_chord"] for item in geo.values())
    elevator = {label: k1[label]["values"]["command/elevator"]
                for label in ("trim", "trim_tables")}
    whole = ("1a", "2", "3", "4", "4k")
    trims = {s: [mini["results"][s][label] for label in ("trim", "trim_tables")
                 if label in mini["results"][s]] for s in (*whole, *MADE_FRONT_FILE)}
    side = [abs(t["rows_left"]["force_y"]) for s in whole for t in trims[s]]
    flagged = all(_flagged(t) for s in whole for t in trims[s])

    def side_words(step: str) -> str:
        value = max(abs(t["rows_left"]["force_y"]) for t in trims[step])
        line = ("with the line" if all(_flagged(t) for t in trims[step]) else
                "and no such line" if not any(_flagged(t) for t in trims[step]) else
                "with the line in one of its two trims")
        return f"{value:.2g} N, {line}"

    yaw = {step: mini["results"][step]["trim"]["joint_loads"]["yaw_port"]["total_nm"]
           for step in ("1a", "2", "4")}
    turns = np.sign(yaw["1a"]) != np.sign(yaw["2"])
    done, count = _trims_count(record)
    equal, checked = _check_counts(record)
    four_check = mini["checks"]["step4_trim"]
    return [
        "## The results in short",
        "",
        (f"1. **The origin.** Step 0 moves the body origin to the CAD origin. With the rotation "
         f"rates of `NU` this alone moves the captive loads by up to {_g(zero_m)} of F (MiniPOC, "
         f"0.86 m) and {_g(zero_k)} of F (kitefoil, 88 mm). The cause: the straight wake of a "
         "captive solve runs along the velocity of the body origin "
         "(`solver/reference/step.py`, about line 612). With the rates at 0 the difference is "
         f"{_g(norate)} and {_g(norate_k)}; with the wake of the old origin {_g(wake)} and "
         f"{_g(wake_k)}: round-off. So each number \"against the step before\" is free of it. "
         "Each MiniPOC number \"against today\" of a case with rates holds it. Against today, "
         f"step 0 alone and step 1a: {shares} (of F). Steps 2 to 4k: {_g(min(later))} to "
         f"{_g(max(later))}; {made_words}: {_g(made['1b'])} and {_g(made['1c'])}. The Warp "
         "engine has the same wake rule (`solver/device/captive.py`, by a reading of the code); "
         "its effect there is not measured. The trims have no rate."),
        (f"2. **Step 1a is mostly the lattice.** At the strip rule 1a differs from step 0 by "
         f"{_g(d['None/NU']['force_n'])} N (plain), {_g(d['None/moved']['force_n'])} N (moved) "
         f"and {_g(d['None/straight']['force_n'])} N (straight ahead). With 24, 32, 48 and "
         f"{s['top']} strips on the front foil: {plain} N (plain) and {moved} N (moved). The "
         "rest of step 1a (the shapes, the incidence, the flap ends, the wake length) at a "
         f"converged lattice is not measured: the total difference still falls at {s['top']} "
         f"strips. {strut_words} The strip rule is not converged: the vertical force of the "
         f"typed craft moves by {_g(s['lattice_n'])} N ({_g(100 * s['lattice_rel'])} %) from "
         f"the rule to {s['top']} strips straight ahead ({_g(s['lattice_nu_n'])} N at `NU`). It "
         f"still moves by {_g(s['last_step_n'], 2)} N from {s['before']} to {s['top']} strips: "
         f"the converged value is not known. The {_g(s['lattice_n'])} N is more than each other "
         "step of this report, except 1a. It is a fact of the lattice of today, not a change of "
         "this stage."),
        (f"3. **Step 4 is the largest trim move.** The mass and the centre of gravity of "
         f"`Parameters.bic` move the trim at 6 m/s (no tables) by pitch "
         f"{_deg(four['flight/pitch'])} deg, rake {_deg(four['command/rake_port'])} deg, shaft "
         f"{_g(four['command/shaft_port'])} rev/s. The craft file trims at pitch "
         f"{_deg(trim4['flight/pitch'])} deg, rake {_deg(trim4['command/rake_port'])} deg, shaft "
         f"{_g(trim4['command/shaft_port'])} rev/s. Against today the craft file trims by "
         f"{trim_move(file_today['trim'])} (no tables); {trim_move(file_today['trim_tables'])} "
         "(tripped)."),
        (f"4. **The kitefoil as a solid craft** moves the loads by {_g(k1['plain']['force_rel'])} "
         f"of F with no tables and {_g(k1['tables']['force_rel'])} of F with the tables, and the "
         f"trimmed elevator by {_deg(elevator['trim'])} deg (no tables) and "
         f"{_deg(elevator['trim_tables'])} deg (tripped). Its blend is within {edge:.4f} of the "
         f"mean chord at the edges at 400 places (gate {gate:.4f}; the tolerance is 0.01)."),
        (f"5. **The craft file is not symmetric** (ruling W2: the two halves of the front file "
         "meet 0.125 mm to port of the centre plane). Each trim of a step with the whole front "
         f"file ({', '.join(whole)}) leaves a side force of {min(side):.2g} to {max(side):.2g} N"
         + (f", with the health line \"{NOT_SYMMETRIC}\"." if flagged else
            f"; not each of them has the health line \"{NOT_SYMMETRIC}\".")
         + f" 1b (the starboard half and its mirror about the meet plane): {side_words('1b')}. "
         f"1c (the same craft with its plane on the centre plane): {side_words('1c')}."),
        (f"6. **The yaw hinge moment {'changes sign' if turns else 'keeps its sign'}** with "
         f"the pivot of the file (step 2): {yaw['1a']:+.3f} N m (1a) to {yaw['2']:+.3f} N m (2), "
         f"{yaw['4']:+.3f} N m at step 4"
         + (". The yaw actuator holds a moment of the other sign." if turns else ".")),
        f"7. **All {done} of {count} trims converged.**",
        (f"8. **The today column is the baseline** where the baseline can check it: {equal} of "
         f"{checked} digests and trim values are equal. The trim of step 4 equals the baseline "
         f"of the craft file (`file_minipoc_gomboc`): {four_check.get('equal', 0)} of "
         f"{four_check.get('of', 0)}. Repeat: {_repeat_words(record)}."),
        "",
    ]


def markdown(record: Mapping[str, Any]) -> str:
    """The record as text (`docs/validation/stage3.md`)."""
    mini, kite = record["minipoc"], record["kitefoil"]
    m = record["machine"]
    measured = record.get("measured_at") or {}
    lines = [
        "# Stage 3: the craft files against the typed crafts of stage 2",
        "",
        ("Axes: body axes, +x forward, +y starboard, +z down. Point: each wrench and each moment "
        "is about the body origin of the typed craft of stage 2 (MiniPOC: CAD point (0.85, 0, "
        "0.135) m; kitefoil: CAD point (0, 0.088, 0) m), where no other point is named."),
        "",
        *_results(record),
        "## The run",
        "",
        (f"Measured at commit `{str(measured.get('commit', '?'))[:7]}` (code id "
         f"`{measured.get('code_id')}`); text written at `{m['commit'][:7]}`. Warp trims on "
         f"{m['gpu']}, Warp {m['warp']}. Command: `pixi run python -m scripts.report_stage3 "
         "STORE_FOLDER`. "
         + (f"A first run in an empty store lists the {record['tables_made']} drag tables and "
            f"stops ({record['listing_s']:.0f} s; it cuts the kitefoil); the maker makes them "
            "(`pixi run -e tables make-tables <jobs file>`, about 9 s). "
            if record.get("listing_s") is not None else
            f"In an empty store a first run lists the {record['tables_made']} drag tables and "
            "stops with the one command that makes them. ")
         + f"The run that made the records took {record['run_s']:.0f} s. The comparison with "
         "an earlier run: the same command with `--fresh --against OLD_CACHE` (the "
         "`report_cache.json` of the store folder of that run)."),
        "",
        ("Cases: the captive cases of the baseline on the reference engine at `NU` = "
         f"{tuple(record['nu'])} (u, v, w m/s; p, q, r rad/s): `plain`, `moved` (the angles of "
         "`crafts.MOVED`), `tables` (drag tables, tripped). The Warp trims of the baseline "
         "(MiniPOC 6 m/s: pitch, `rake_port`, `shaft_port` solved; kitefoil 4 m/s: pitch and "
         "`elevator`), with no tables and with the tables (tripped). The cases of a craft file "
         "are the same physical motion (ruling W3): `v + omega x dr` at its origin, the yaw angles "
         "and commands negated (the yaw axis of the MiniPOC craft file points up)."),
        "",
        (f"Scales: F is the total force of the case compared against (MiniPOC about 1600 N, "
         f"kitefoil about 690 N). L is the largest lattice span of the typed craft (MiniPOC "
         f"{mini['scale_m']:.4f} m, kitefoil {kite['scale_m']:.4f} m). Each part number: "
         "`stage3-parts.md`; each number: `stage3.json`."),
        "",
        "## Summary: each step against the step before",
        "",
        ("dF, dM: the total force and moment difference, the largest of the three cases (the "
         "case named). Trim: the largest change of the pitch or of a joint or flap command, and "
         "of a shaft, over the two trims. Today: dF / F against the typed craft (the largest "
         "case; it holds step 0, result 1)."),
        "",
        "| Step | What changes | Tables | dF, dF / F | dM | Largest part | Trim | Today |",
        "|---|---|---|---|---|---|---|---|",
        *_summary_rows("MiniPOC", mini, MINIPOC_CHANGES, MINIPOC_TABLES),
        *_summary_rows("kitefoil", kite, KITEFOIL_CHANGES, KITEFOIL_TABLES),
        "",
    ]
    lines += _minipoc_sections(record)
    lines += _kitefoil_sections(record)
    lines += _not_known(record)
    return "\n".join(lines) + "\n"


def _minipoc_sections(record: Mapping[str, Any]) -> list[str]:
    mini = record["minipoc"]
    keys = ("flight/pitch", "command/rake_port", "command/shaft_port", "flight/heave")
    identity = mini["identity"]
    table = mini["tables"]
    ends = mini["flap_ends_y_m"]
    straight = mini["straight"]

    def flap_words(step: str) -> str:
        item = ends[step]["flap_port"]
        return (f"eta {item['eta'][0]:.5f} to {item['eta'][1]:.5f} (y {item['y_m'][0]:.6f} to "
                f"{item['y_m'][1]:.6f} m)")

    two = mini["differences"]["2"]["before"]["cases"]["moved"]
    joints = {s: mini["results"][s]["trim"]["joint_loads"]["yaw_port"]["total_nm"]
              for s in ("today", "1a", "2", "4")}
    flagged = {s: any(_flagged(mini["results"][s][label])
                      for label in ("trim", "trim_tables") if label in mini["results"][s])
               for s in MINIPOC_STEPS}
    tolerance_steps: dict[float, list[str]] = {}
    for step, value in _side_tolerances(mini, MINIPOC_STEPS).items():
        tolerance_steps.setdefault(value, []).append(step)
    lines = [
        "## The MiniPOC",
        "",
        ("Each step is a craft that the script makes from `vessels/minipoc/minipoc.py` (ruling "
         "W12): the pivot (the rudder root, CAD x 0.106091 m), the hinge (0.618) and the body "
         "(71.1 kg, centre of gravity CAD (0.85, 0, 0.135) m) of today are given by hand, then "
         "they go one by one. The propellers, pods, radars, travels and actuators of the file "
         "equal today's after the move of the origin (checked by reading the file, not "
         "measured). Step 4 is the craft of `hs.load`: "
         "the layer ids are "
         f"{'all equal' if all(identity['layers_equal'].values()) else 'NOT all equal'}"
         ", the plain case is "
         f"{'equal bit for bit' if identity['plain_bits_equal'] else 'NOT equal'} (the whole id "
         "differs by the axes only)."),
        "",
        ("The table of step 3: the maker on the Reynolds range of today's YAN table "
         f"({mini['new_table']['re_range'][0]:.6g} to {mini['new_table']['re_range'][1]:.6g}, "
         f"not on the grid), hinge {mini['new_table']['hinge']}. A control table at the hinge of "
         "today on that range equals today's table in each array: "
         + ("yes" if all(table["equal"].values()) else "NO")
         + ". So step 3 is the hinge alone."),
        "",
        "### Step 0: the typed MiniPOC at the CAD origin",
        "",
        "dF / F and dM / (F L) against today (result 1):",
        "",
        *_step0_table(mini),
        "### Step 1a: the spline shapes",
        "",
        ("The lifting parts from the two `.foil` files, the whole front file (ruling W2: the "
         "halves meet 0.125 mm off the centre plane, the tips differ by 0.77 mm). The flaps have "
         "today's hinge; their ends come from `span_m` (ruling W10): flap_port "
         f"{flap_words('1a')} against today's {flap_words('0')}. A flap end is a hard point of "
         "the lattice. The spline foil also has two more hard points (its element breaks), so "
         "20 strips against 18."),
        "",
        *_step_table(mini, "1a"),
        ("The strip diagnostic (result 2): the same cases with more strips on the front foil "
         "(`hs.Solve.with_part(\"front_foil\", least_strips=n)`), no tables; 1a minus 0, dF (N) "
         "and dM (N m):"),
        "",
        *_strips_table(mini),
    ]
    swaps = mini["swaps"]
    def struts(item: Mapping[str, Any]) -> str:
        return (f"{item['parts']['front_strut_port'][1]:.2f} / "
                f"{item['parts']['front_strut_stbd'][1]:.2f} N")

    words = {"0, spline front foil": "Step 0 with the spline front foil",
             "1a, typed front struts": "Step 1a with the typed front struts"}
    lines += [("Two more crafts, straight ahead, at the rule (the side force of the port and of "
               "the starboard front strut). "
               + " ".join(f"{words.get(k, k)}: {struts(swaps[k])}." for k in swaps)
               + f" Step 1a: {struts(straight['1a'])}; step 0: {struts(straight['0'])}. So the "
               "strut side loads follow the front foil, not the struts."), ""]
    mx = {s: straight[s]["total"][3] for s in ("1a", "1b", "1c")}
    lift = abs(straight["1b"]["total"][2])
    lines += [
        "### Step 1b and step 1c: the front file made symmetric",
        "",
        ("1b: the starboard half of the front file and its mirror about the plane where the "
         "two halves meet (a copy of the file, each starboard element marked "
         "`DuplicatedAndReflected`: the rule of the reader, as in the aft file). That plane is "
         "0.125 mm to port of the centre plane. So 1b is symmetric about the meet plane, not "
         "about the centre plane: straight ahead it has a roll moment Mx "
         f"{mx['1b']:.3f} N m (1a: {mx['1a']:.3f} N m); lift times 0.125 mm is "
         f"{lift * 0.000125:.3f} N m (estimated). 1b against 1a measures the difference "
         "between the two halves of the file. The offset of the meet plane is in 1a and in 1b, "
         "so it is not in this difference; 1c against 1b measures it."),
        "",
        *_step_table(mini, "1b"),
        ("1c: 1b with its plane of symmetry on the centre plane (the whole front unit 0.125 mm "
         f"to starboard): a craft symmetric about the centre plane. Straight ahead Mx "
         f"{mx['1c']:.3g} N m; its trims have no \"not symmetric\" line. 1c against 1b "
         "measures the offset of the meet plane."),
        "",
        *_step_table(mini, "1c"),
        "### Step 2: the pivot at the origin of the aft file",
        "",
        ("The joints at the origin of the aft file, CAD x 0.084641 m: 21.45 mm aft of the rudder "
         "root. At zero angles the pivot has no effect (plain and tables: 0). The joint loads "
         "(one `advance` step from the Warp trim with no tables; the moment about the joint "
         "axis, N m; yaw in the sign of the typed craft):"),
        "",
        *_joint_table(mini, ("today", "1a", "2", "4")),
        (f"The yaw hinge moment changes sign at step 2: {joints['1a']:.3f} N m (1a) to "
         f"{joints['2']:.3f} N m (2), {joints['4']:.3f} N m (4). The load on the yaw joint turns "
         "the other way when the pivot moves to the origin of the aft file: the yaw actuator "
         "holds a moment of the other sign."),
        "",
        (f"Captive cases against 1a: plain and tables 0 exactly; moved dF "
         f"{_g(two['force_n'])} N ({_g(two['force_rel'])} of F), dM {_g(two['moment_nm'])} N m, "
         f"largest part {two['part']} {_g(two['part_force_n'])} N."),
        "",
        "### Step 3: the hinge of the file",
        "",
        *_step_table(mini, "3"),
        "### Step 4: the mass and the centre of gravity of the file",
        "",
        ("55.54 kg, centre of gravity CAD (0.794, 0, 0.185) m, the inertia from the radii of the "
         "file. The captive cases do not read the mass: each captive difference is 0 exactly. "
         "The trims move (result 3; the table below)."),
        "",
        "### Step 4k: the kept tables of the craft file",
        "",
        ("`tables=\"kept\"`: the four kept tables on the Reynolds range rounded outward on the "
         "grid of factor 2 ** 0.25. Against 4 this is the effect of the Reynolds axis alone."),
        "",
        *_step_table(mini, "4k"),
        "### The trims of the MiniPOC",
        "",
        ("Angles in degrees, shaft in rev/s, heave in m/s. Tables: none or tripped. The last "
         "three columns: the rows that a straight trim does not solve (side force N, roll and "
         "yaw moment N m), about the point of this record; in brackets, the same rows about the "
         "body origin of the craft. Each trim of "
         f"{', '.join(s for s in MINIPOC_STEPS if flagged[s])} has the health line \"the craft "
         "or its commands are not symmetric; this motion cannot trim it\" (the tolerance of the "
         "side-force row, about the body origin of the craft: "
         + "; ".join(f"{value:.2g} N for {', '.join(steps)}"
                     for value, steps in tolerance_steps.items())
         + "; each row has its own tolerance, in its health line); the trims of "
         f"{', '.join(s for s in MINIPOC_STEPS if not flagged[s])} have none."),
        "",
        *_trim_table(mini, MINIPOC_STEPS, keys, ("force_y", "moment_x", "moment_z")),
        ("The asymmetry (ruling W2): straight ahead at 6 m/s, no tables (N, N m):"),
        "",
        "| Step | Fy | Mx | Mz | Fz |",
        "|---|---|---|---|---|",
    ]
    for step, item in straight.items():
        if step in ("0", "2", "4"):
            continue  # equal to today, 1a and 3 in each digit shown (the JSON has them)
        total = item["total"]
        lines.append(f"| {step} | {total[1]:.4f} | {total[3]:.4f} | {total[5]:.4f} | "
                     f"{total[2]:.2f} |")
    lines.append("")
    return lines


def _kitefoil_sections(record: Mapping[str, Any]) -> list[str]:
    kite = record["kitefoil"]
    geo = kite["geometry"]
    first, kept = kite["times"]["first"], kite["times"]["kept"]
    lines = [
        "## The kitefoil",
        "",
        ("Step 1 is `vessels/kitefoil/kitefoil.py` as `hs.load` gives it: the front wing, the "
         "stabiliser and the mast cut from the STEP file (the tolerance rule, 0.01 of the mean "
         "chord). It also differs from the typed kitefoil by the flap given by `span_m`, the "
         "fuselage nose rounded to 0.1 micrometre, and the body made again from the same "
         f"numbers. Its tables: {kite['jobs']['raw']} made for the airfoils of the solid craft "
         "on the range of the maker of today (0.8 x 3 m/s x c / nu to 1.25 x 10 m/s x c / nu, "
         "c the chords of the strips; not on the grid). Step 1k: the "
         f"{kite['jobs']['kept']} kept tables (3 to 5 m/s, on the grid)."),
        "",
        "### Step 0",
        "",
        *_step0_table(kite),
        "### Step 1: the solid craft file",
        "",
        *_step_table(kite, "1"),
        "### Step 1k: the kept tables",
        "",
        *_step_table(kite, "1k"),
        "### The trims of the kitefoil",
        "",
        ("No propeller: the trim does not solve the force along x (force_x left: the drag that a "
         "kite pull holds). The typed kitefoil already leaves a side force and a roll moment, "
         "with the health line \"not symmetric\": cause not shown."),
        "",
        *_trim_table(kite, KITEFOIL_STEPS, ("flight/pitch", "command/elevator", "flight/heave"),
                     ("force_x", "force_y", "moment_x")),
        "### The geometry of the solid kind",
        "",
        ("The cuts that the rule chose; the gate (the distance of the blend to the solid over "
         "the mean chord); the leading-edge and trailing-edge points of the blend against exact "
         "cuts at 400 equal steps of `eta` (ruling X24), over the mean chord, at the `eta` "
         "given:"),
        "",
        "| Part | Cuts | Gate | Leading edge (eta) | Trailing edge (eta) |",
        "|---|---|---|---|---|",
    ]
    for name, item in geo.items():
        le, te = item["edges_400"]["leading"], item["edges_400"]["trailing"]
        lines.append(f"| {name} | {item['cuts']} | {item['gate_over_mean_chord']:.4f} | "
                     f"{le['over_mean_chord']:.4f} ({le['eta']:.4f}) | "
                     f"{te['over_mean_chord']:.4f} ({te['eta']:.4f}) |")
    lines += [
        "",
        (f"Build of the solid parts, a new process each: first build in an empty store "
         f"{first['seconds']:.1f} s ({first['kernel'].get('cut')} cuts); kept build "
         f"{kept['seconds']:.2f} s (no kernel call)."),
        "",
    ]
    return lines


def _not_known(record: Mapping[str, Any]) -> list[str]:
    mini = record["minipoc"]
    step0 = [mini["differences"]["0"]["today"]["cases"][label]["values"]
             for label in ("trim", "trim_tables")]
    angle = max(abs(v) for values in step0 for k, v in values.items()
                if k in ("flight/pitch", "flight/roll")
                or (k.startswith("command/") and "shaft" not in k))
    velocity = max(abs(v) for values in step0 for k, v in values.items()
                   if k in ("flight/surge", "flight/heave"))
    shaft = max(abs(v) for values in step0 for k, v in values.items() if "shaft" in k)
    joint_names = sorted({name for step in mini["results"].values()
                          for label in ("trim", "trim_tables")
                          for name in (step.get(label) or {}).get("joint_loads", {})})
    return [
        "## What is measured and what is not known",
        "",
        ("- Each number is measured on the machine above. Only one number is estimated: the "
         "lift times the offset of 1b (said there). No band and no verdict: step 4 gives the "
         "new values, with the lattice of result 2."),
        (f"- The Warp trims are fp32: step 0 moves a trim angle by up to {_g(angle)} rad, a "
         f"body velocity by up to {_g(velocity)} m/s and a shaft by up to {_g(shaft)} rev/s. "
         "That is the floor of a trim difference."),
        ("- The joint loads are those of one `advance` step from each Warp trim (fp32). A "
         "captive result has no joint load. `stage3.json` has the "
         f"{len(joint_names)} joints ({', '.join(joint_names)}) of each MiniPOC trim; the text "
         "gives yaw_port and rake_port of today, 1a, 2 and 4. No flap hinge moment is measured, "
         "and no load of the kitefoil flap."),
        ("- Steps 1b, 1c, 2, 3, 4 and 4k change one thing each. Step 1a changes several: the "
         "splines, the incidence about the quarter chord, the flap ends from `span_m`, the "
         "lattice that the new shape gives, the wake length from the span. Result 2 shows the "
         "lattice share; the rest of 1a is not split further. Kitefoil step 1 also changes "
         "several (the solid shape, its airfoils, the flap by `span_m`, the nose): not split."),
        ("- The difference of the shapes alone (1a at a converged lattice) is not measured: "
         "it still falls at 64 strips."),
        ("- NeuralFoil confidence is below 0.5 in some cells of today's tables and of the new "
         "tables (the health lines, in `stage3.json`): the section drag there is not reliable. "
         "Not examined here."),
        ("- The kitefoil edges were measured at 400 places; a miss between two places is not "
         "known. The gate measures from the blend to the solid only (a stated limit)."),
        ("- Three numbers of the MiniPOC craft file follow the typed craft and disagree with "
         "Gomboc (the yaw travel, the propeller speed limit, the wake fraction). They did not "
         "change, so they are not steps: open points of the craft file."),
        ("- Not measured: a time march or a free flight of a craft file; the linear model of "
         "the trims (design section 11 does not ask for it); a trim that solves the side rows; "
         "the MiniPOC at another speed; the effect of the body origin on the Warp engine (the "
         "same wake rule, by a reading of the code)."),
        ("- The baseline holds the trim of the MiniPOC craft file with no tables only: the trims "
         "of the kitefoil craft file and the trims with tables of the MiniPOC craft file have no "
         "baseline key, so the gate does not hold them."),
        ("- One machine: the Warp trims (and the `sim/warp` keys of the baseline) hold on this "
         "GPU, driver and Warp version."),
        "",
    ]


def parts_markdown(record: Mapping[str, Any]) -> str:
    """The appendix `docs/validation/stage3-parts.md`: the difference of each part, each step,
    each case, against the step before and against today."""
    lines = ["# Stage 3: the parts", "",
             ("The appendix of `stage3.md`: for each step, the difference of each part (lattice "
              "plus viscous; the pods have the viscous wrench only) against the step before and "
              "against today, |dF| (N) / |dM| (N m), about the point of `stage3.md`, body axes. "
              "F of the part: the size of its force in the plain case (else tables) of the craft "
              "compared against."), ""]
    for boat, title in (("minipoc", "MiniPOC"), ("kitefoil", "kitefoil")):
        part = record[boat]
        for step, block in part["differences"].items():
            for label in ("before", "today"):
                against = block[label]["against"]
                if label == "today" and against == block["before"]["against"]:
                    continue
                cases = block[label]["cases"]
                present = [c for c in CAPTIVE_CASES if c in cases]
                base = part["results"][against].get("plain") or part["results"][against].get(
                    "tables")
                lines += [f"## {title} {step} against {against}", "",
                          "| Part | F of the part (N) | " + " | ".join(present) + " |",
                          "|---|---|" + "---|" * len(present)]
                names = sorted({n for c in present for n in cases[c]["parts"]})
                for name in names:
                    size = norm(np.asarray(base["parts"][name][:3])) if name in base[
                        "parts"] else None
                    cells = []
                    for case in present:
                        item = cases[case]["parts"].get(name)
                        cells.append("-" if item is None else
                                     f"{_g(item['force_n'])} / {_g(item['moment_nm'])}")
                    lines.append(f"| {name} | {_g(size)} | " + " | ".join(cells) + " |")
                lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
