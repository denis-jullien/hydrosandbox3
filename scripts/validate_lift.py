"""Make the record of the lift corrections (lift-corrections design 6.4: checks C4 to C11) in
`docs/validation/lift.json`, and the page `docs/validation/lift.md` from that file.

Run it as one heavy job (house rules: read the free GPU memory first, leave 1 GB):

    nvidia-smi --query-gpu=memory.free --format=csv
    systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 \\
        pixi run python scripts/validate_lift.py --store ~/claude-scratch/2026-12-07/step-time/kept

Options:

- `--parts c8 c4 ...`: run these parts only (default: all of `PARTS`, in that order). The file
  keeps the parts that the run does not make.
- `--store FOLDER`: the store of the kept tables of the MiniPOC craft file (C8 needs it).
- `--out FILE`: write the record to `FILE` (default `RECORD`), and no page.
- `--coarse`: short runs, to see that the script runs. Use it with `--out`; never for the record.
- `--page`: make the page from the record file again (no case runs).

The parts (one function each; a part that fails does not stop the others, the exit code is 1):

- C8 `c8_step_time`: `scripts/measure_step.py` two times in its own process (`--lift factors`,
  `--lift coupled`), the MiniPOC, the boat and the kitefoil at their speed. Gate: the MiniPOC
  median under `STEP_GATE_MS` with each mode (decision D5). It runs first, before this process
  makes a GPU engine.
- C4 `c4_a_against_b`: the boat, the MiniPOC and the kitefoil in captive cases (`C4_CASES`) on
  the reference engine with `lift` `"lattice"`, `"factors"` and `"coupled"`: the body `Fz` of
  the whole craft and of each lifting part. No band.
- C5 `c5_table_slopes`: the lift slopes of the stored section tables (`fit_viscous_line`, the fit
  of part A) against the 2-D RANS slopes of `docs/validation/rans_section.md`. No new CFD run.
  No band.
- C6 `c6_twins`: the twin tests of the two engines (`tests/solver/device/test_lift_a.py` and
  `test_lift_b.py`, `-k twin`) in a child process; the values that they print. Band `TWIN_BAND`.
- C7 `c7_free_flights`: the flights of design 19.34 (test 7, the release of the trim; test 8,
  the kick in heave; test 10, the flight of the boat with the controller) with
  `lift="coupled"` and the section tables, on the GPU engine. Faults, health lines, and the
  residual of part B of each step. No band on the residual (its health line is the band).
- C9 `c9_kitefoil`: the tank rows of design 19.36 (`martinezbarbera2025`) with each lift mode,
  through `validate_stage2a._kitefoil_case`. No band.
- `axis_flap_slope`: ruling R22 (part B past the flap axis of a table) measured on the kitefoil:
  the coupled trims from zero, the flap slope of the stabiliser at the axis ends. No band.
- `stall` (`past_stall`): no case runs. The limit of part B past stall (design 6.3): the values
  of the task 6 probe (`PAST_STALL_PROBE`) go into the record; the page counts the stall lines
  of the coupled runs of C7 and C9 from the record.

At the end a run of all parts compares C4, C7 and C9 with the record file of a commit
(`--against`, default the last commit of the file; read with `git show`), and the C8 medians
(`moved`): the page names each value that moved. A run of some parts keeps the comparison of the
record file.

The residual of part B is not in the result of `Simulator`: the script reads it below the
simulator. C4 and C9 wrap `sim.engines.captive_solve` (the reference engine calls it; its result
has `lift_residual`). C7 wraps `DeviceEngine.finish` of the engine of the simulator (its
output has `lift_residual`). The wraps read the value only; they change no number.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs" / "validation" / "lift.json"
PAGE = ROOT / "docs" / "validation" / "lift.md"
RANS_RECORD = ROOT / "tests" / "validation" / "data" / "rans_section" / "record.json"

PARTS = ("c8", "c4", "c5", "c6", "c7", "c9", "axis", "c10", "c11", "stall")
MODES = ("lattice", "factors", "coupled")
TWIN_BAND = 1e-4
"""`RUN_BAND` of `solver/device/compare.py` (decision D5, C6)."""
STEP_GATE_MS = 4.0
"""The gate of C8 (decision D5): the MiniPOC median of `sim.advance` at 6 m/s."""
COUPLING_BAND = 0.005
"""`lift_tables.COUPLING_BAND` (decision D5): the residual band of part B in `cl`."""
DIGITS = 12

WRAP = "systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0"
RUN = f"{WRAP} pixi run python scripts/validate_lift.py --store <kept tables>"

C4_SPEED_MS = {"boat": 6.0, "minipoc": 6.0, "kitefoil": 5.0}
"""The speed of the captive cases of C4: the reference speed of the boat and the MiniPOC, and
the speed of the twin tests for the kitefoil (inside its speed range, 3 to 5 m/s)."""
C4_CASES = ((-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (4.0, 0.0), (2.0, 3.0))
"""(incidence, flap angle of each flap), deg. No source: a few points of the attached range
(spec 6.4 asks for "the attached range" and gives no points); the flap case is that of the
twin tests. Cost if wrong: a point past the stall of a strip is left out of the comparison (the
rule of `_attached`), so fewer points."""

C7_STEPS = 400
"""Steps of the release and of the kick (design 19.34, tests 7 and 8: 400 steps, 2 s)."""
C7_KICK_MS = 0.05
"""The kick in heave of test 8 (`tests/sim/test_advance.py`, `KICK_MS`)."""
C7_CONTROL_STEPS = 2000
C7_ROLL_KICK_RAD_S = 0.02
"""Test 10 (`tests/sim/test_flight_control.py`): 2000 steps, a kick of 0.02 rad/s in roll rate."""

C8_SPEEDS = ("6",)
C8_CRAFT = ("minipoc", "boat", "kitefoil")

STALL_TEXTS = ("is past the stall incidence", "is outside the range of the section table")
"""The texts of the stall line of `DragCheck` with `"coupled"` and with the other modes (the
coupled text before and after "or the end of the section table" was added). The page reads them
in the text record; a run reads the kind (`SECTION_STALL_KIND`, `_attached`)."""
COUPLING_TEXT = "lift coupling: residual"
"""The text of `lift_tables.coupling_line` (`LIFT_COUPLING_RESIDUAL_KIND`). The page reads it in
the text record; a run reads the kind (`_attached`)."""


# The file


def rounded(value: Any) -> Any:
    """`value` with each float to `DIGITS` significant digits (lists and dicts too)."""
    if isinstance(value, float):
        return float(f"{value:.{DIGITS}g}") if math.isfinite(value) else value
    if isinstance(value, dict):
        return {str(k): rounded(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [rounded(v) for v in value]
    return value


def _write(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rounded(record), indent=1, sort_keys=True) + "\n")


def _version() -> dict[str, Any]:
    """The tree and the machine of the run: the commit, the tracked files that differ from it,
    the GPU and the Warp version, the load."""
    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=False).stdout.rstrip("\n")

    changed = [line[3:] for line in git("status", "--porcelain").splitlines()
               if not line.startswith("??")]
    new = [line[3:] for line in git("status", "--porcelain").splitlines()
           if line.startswith(("?? scripts/", "?? tests/validation/", "?? docs/validation/"))]
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.free", "--format=csv,noheader"],
                         capture_output=True, text=True, check=False).stdout.strip()
    return {"commit": git("rev-parse", "--short", "HEAD"), "changed": changed, "new": new,
            "gpu": gpu, "load_average": list(os.getloadavg()),
            "date": time.strftime("%Y-%m-%d %H:%M")}


def _path() -> None:
    for folder in (str(ROOT), str(ROOT / "tests")):
        if folder not in sys.path:
            sys.path.insert(0, folder)


def _module(name: str) -> Any:
    """A module of `tests/` (`trim_craft`, `built_crafts`, `flight_craft`) or of the repository
    (`scripts.validate_stage2a`), as pytest finds them."""
    import importlib

    _path()
    return importlib.import_module(name)


# The residual of part B, read below the simulator


@contextmanager
def _captive_solves() -> Iterator[list[Any]]:
    """Each captive solve of the reference engine in the block (`CaptiveSolve`: it has
    `lift_residual`, 0.0 with no part B, and `lift_incidence`, the `D` of part B)."""
    from hydrosandbox.sim import engines

    found: list[Any] = []
    original = engines.captive_solve

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        solved = original(*args, **kwargs)
        found.append(solved)
        return solved

    engines.captive_solve = wrapped
    try:
        yield found
    finally:
        engines.captive_solve = original


@contextmanager
def _step_residuals(sim: Any) -> Iterator[list[float]]:
    """The residual of part B of each step of the GPU engine of `sim` in the block
    (`DeviceStepOutput.lift_residual`; NaN for a step with a fault)."""
    device = sim._engine._engine  # WarpEngine, then its DeviceEngine
    found: list[float] = []
    original = device.finish

    def wrapped(pending: Any) -> Any:
        out = original(pending)
        found.append(float(getattr(out, "lift_residual", math.nan)))
        return out

    device.finish = wrapped
    try:
        yield found
    finally:
        del device.finish


# C8


def c8_step_time(store: Path | None, coarse: bool) -> dict[str, Any]:
    """C8: `scripts/measure_step.py` with `--lift factors`, then `--lift coupled`, each in its
    own process: the MiniPOC craft file with its kept tables at 6 m/s, the boat and the kitefoil
    with their section tables (1000 steps after 100; `--coarse`: 100 after 20)."""
    if store is None:
        raise ValueError("C8 needs --store (the kept tables of the MiniPOC craft file)")
    found: dict[str, Any] = {"gate_ms": STEP_GATE_MS}
    with tempfile.TemporaryDirectory() as folder:
        for mode in ("factors", "coupled"):
            out = Path(folder) / f"{mode}.json"
            command = [sys.executable, str(ROOT / "scripts" / "measure_step.py"),
                       "--store", str(store), "--out", str(out), "--craft", *C8_CRAFT,
                       "--speeds", *C8_SPEEDS, "--lift", mode]
            if coarse:
                command += ["--steps", "100", "--warm", "20"]
            print(f"c8: {mode}", flush=True)
            subprocess.run(command, cwd=ROOT, check=True)
            found[mode] = json.loads(out.read_text())
    found["command"] = ("pixi run python scripts/measure_step.py --store <kept tables> --out "
                        f"<file> --craft {' '.join(C8_CRAFT)} --speeds {' '.join(C8_SPEEDS)} "
                        "--lift <mode>")
    found["store"] = str(store).replace(str(Path.home()), "~")
    return found


# C4


def _craft(name: str, lift: str, engine: str = "reference") -> tuple[Any, Any]:
    """The craft `name` and a simulator with its section tables (setting `tripped`, the default)
    and `lift`: the reference boat with `tests/data/tables/boat` (the solve of
    `trim_craft.boat_solve`), or the frozen typed MiniPOC or kitefoil with its tables."""
    import hydrosandbox as hs

    if name == "boat":
        craft = hs.reference_boat()
        solve = _module("trim_craft").boat_solve("tripped")
    else:
        typed = _module("built_crafts")
        project = typed.typed_project(name)
        craft = project.craft
        solve = project.solve.with_(tables=typed.typed_tables(name), transition="tripped")
    solve = solve.with_(lift=lift, engine=engine)
    return craft, hs.build(craft, hs.mesh(craft, solve), solve)


def stated_kinds() -> tuple[Any, ...]:
    """The kinds of origin `"build"` that `run_lines` keeps: `WAVE_PART_UNSTEADY_KIND`,
    `HULL_NOT_IN_FLIGHT_KIND`, `CAVITATION_TABLE_HOLES_KIND`, `CAVITATION_LOSS_ON_KIND` and
    `FP32_DIFFERS_KIND` (ruling H19).

    These five kinds have the origin "build", but they are stated limits of a run, not notes of
    the build of the tables: the steady wave part in unsteady motion (the wave model in a march
    or a flight step with "wave"), the hulls that a flight does not put in the water, the empty
    cells of the cavitation tables of a flight with the cavitation warning, the "what if" loss of
    lift by cavitation, and the fp32 test solve of the Warp engine outside its band.
    They are the only lines of origin "build" that are not in `Simulator._build_notes`, so the
    selection of `run_lines` is that of the old set difference with the build notes.
    `tests/test_health.py` fails when the package makes another such kind and this tuple does
    not name it. The import is in the function, as in the other functions of this script."""
    from hydrosandbox.sim.cavitation_loss import CAVITATION_LOSS_ON_KIND
    from hydrosandbox.sim.hulls import HULL_NOT_IN_FLIGHT_KIND
    from hydrosandbox.sim.simulator import FP32_DIFFERS_KIND
    from hydrosandbox.solver.cavitation_tables import CAVITATION_TABLE_HOLES_KIND
    from hydrosandbox.solver.reference.waves import WAVE_PART_UNSTEADY_KIND

    return (WAVE_PART_UNSTEADY_KIND, FP32_DIFFERS_KIND, HULL_NOT_IN_FLIGHT_KIND,
            CAVITATION_TABLE_HOLES_KIND, CAVITATION_LOSS_ON_KIND)


def run_lines(lines: Iterable[Any]) -> tuple[Any, ...]:
    """The health lines of a run that a validation record keeps (ruling H19), in their order:
    each line whose origin is not `"build"`, and the lines of the kinds of `stated_kinds`. The
    one selection of `validate_lift.py`, `validate_sea.py`, `validate_free_surface.py` and
    `validate_stage2a.py`."""
    stated = stated_kinds()
    return tuple(line for line in lines if line.origin != "build" or line.kind in stated)


def _lines(result: Any) -> list[str]:
    """The health texts of the lines of `result` that `run_lines` keeps."""
    from hydrosandbox.health import texts

    return list(texts(run_lines(result.health_lines)))


def _has(lines: Sequence[str], texts: Sequence[str]) -> bool:
    return any(text in line for line in lines for text in texts)


def _attached(kinds: Mapping[str, frozenset[Any]]) -> bool:
    """A case is in the attached range: no stall line with `"factors"` (the lift coefficient of
    each strip inside the range of its table) and with `"coupled"` (the effective incidence of
    each strip inside the attached branch, ruling R16), and no line of the coupling. `kinds`: the
    kinds of the health lines of the result of each lift mode (read by kind, not by text; the
    texts of `STALL_TEXTS` and `COUPLING_TEXT` are the words of these two kinds)."""
    from hydrosandbox.sim.validity import SECTION_STALL_KIND
    from hydrosandbox.solver.lift_tables import LIFT_COUPLING_RESIDUAL_KIND

    return not any(SECTION_STALL_KIND in kinds[mode] for mode in ("factors", "coupled")) \
        and LIFT_COUPLING_RESIDUAL_KIND not in kinds["coupled"]


def _error(a: float, b: float) -> float:
    """The error of part A against part B in per cent: `100 (A - B) / |B|`."""
    return 100.0 * (a - b) / abs(b)


def c4_a_against_b(coarse: bool) -> dict[str, Any]:
    """C4: for each craft and each case of `C4_CASES` (`--coarse`: the first two), the body
    `Fz` of the whole craft and of each lifting part with each lift mode on the reference
    engine, the health lines, the residual of part B and the error of A against B."""
    import hydrosandbox as hs

    cases = C4_CASES[:2] if coarse else C4_CASES
    crafts: dict[str, Any] = {}
    for name, speed in C4_SPEED_MS.items():
        found: dict[str, Any] = {}
        kinds: dict[str, dict[str, frozenset[Any]]] = {}
        for mode in MODES:
            craft, sim = _craft(name, mode)
            parts = craft.lifting_parts()
            for alpha_deg, flap_deg in cases:
                alpha = math.radians(alpha_deg)
                motion = {hs.flight.surge: speed * math.cos(alpha),
                          hs.flight.heave: speed * math.sin(alpha)}
                angles = {s: math.radians(flap_deg) for s in sim.layout.flap_signals}
                with _captive_solves() as solves:
                    result = sim.captive(hs.Captive(motion, angles))
                label = f"incidence {alpha_deg:g} deg, flap {flap_deg:g} deg"
                found.setdefault(label, {"alpha_deg": alpha_deg, "flap_deg": flap_deg})
                kinds.setdefault(label, {})[mode] = frozenset(
                    line.kind for line in run_lines(result.health_lines))
                found[label][mode] = {
                    "fz_n": float(result.total_wrench_body[2]),
                    "parts_fz_n": {p.name: float(result.loads.of(p).wrench_body[2])
                                   for p in parts},
                    "health": _lines(result),
                    "residual": float(solves[-1].lift_residual),
                }
        for label, case in found.items():
            a, b = case["factors"], case["coupled"]
            case["attached"] = _attached(kinds[label])
            case["error_pct"] = _error(a["fz_n"], b["fz_n"])
            case["parts_error_pct"] = {p: _error(a["parts_fz_n"][p], b["parts_fz_n"][p])
                                       for p in a["parts_fz_n"]}
        crafts[name] = found
        print(f"c4: {name} done", flush=True)
    return {"speed_ms": C4_SPEED_MS, "crafts": crafts}


# C5


def c5_table_slopes() -> dict[str, Any]:
    """C5: for each owner case of the RANS record (`record.json`, `owner_checks`), the lift
    slope and the flap slope (per deg) of the RANS record and of the stored section table that
    the record names (the `tripped` setting: the RANS is fully turbulent). The table values come
    from `fit_viscous_line` (the fit of part A: least squares over incidence +-4 deg and flap
    +-5 deg) at each Reynolds node, read linearly in `log10 Re` and clamped at the axis end, as
    `read_factors` reads them. For the MiniPOC also the frozen typed table of the craft of C4
    and C7 (another table of the same section). No RANS case runs."""
    import numpy as np

    from hydrosandbox.definition.section_table import SETTINGS, SectionTable
    from hydrosandbox.health import texts
    from hydrosandbox.solver.drag_tables import node_cell
    from hydrosandbox.solver.lift_tables import fit_viscous_line, lift_branch_of

    rans = json.loads(RANS_RECORD.read_text())
    tables = {(entry["airfoil"], entry["hinge"]): entry for entry in rans["tables"].values()}
    typed = {"YAN_Minipoc_v6": ROOT / "tests" / "data" / "crafts" / "minipoc_typed" / "tables"
             / "8a77d3465f72688d.npz"}
    setting = "tripped"

    def table_values(path: Path, reynolds: float) -> dict[str, Any]:
        table = SectionTable.read(path)
        branch = lift_branch_of(table, setting)
        fit = fit_viscous_line(branch, table.confidence[SETTINGS.index(setting)], table.name,
                               section=(table.name, table.section))
        x = (math.log10(reynolds) - branch.log_re0) / branch.dlog_re
        i0, i1, w = node_cell(np.clip(np.array([x]), 0, branch.n_re - 1), branch.n_re)
        a_v = float((1.0 - w[0]) * fit.a_v[i0[0]] + w[0] * fit.a_v[i1[0]])
        tau_v = float((1.0 - w[0]) * fit.tau_v[i0[0]] + w[0] * fit.tau_v[i1[0]])
        alpha_0v = float((1.0 - w[0]) * fit.alpha_0v[i0[0]] + w[0] * fit.alpha_0v[i1[0]])
        per_deg = math.pi / 180.0
        shown = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        return {"file": str(shown).replace(str(Path.home()), "~"), "tool": table.tool,
                "section": table.section, "re_axis": [float(table.re[0]), float(table.re[-1])],
                "clamped": bool(x < 0.0 or x > branch.n_re - 1),
                "dcl_dalpha": a_v * per_deg, "dcl_ddelta": a_v * tau_v * per_deg,
                "tau_v": tau_v, "alpha_0v_deg": math.degrees(alpha_0v),
                "notes": list(texts(fit.notes, steps=False))}

    rows: dict[str, Any] = {}
    for key in rans["owner_checks"]:
        airfoil, hinge, reynolds = key.split()
        slope = rans["slopes"].get(key, {}).get("rans")
        row: dict[str, Any] = {"airfoil": airfoil, "hinge": float(hinge), "re": float(reynolds),
                               "rans": None, "tables": {}}
        if slope is None or slope.get("dcl_dalpha") is None:
            row["rans"] = "not in the RANS record"
        else:
            row["rans"] = {"dcl_dalpha": slope["dcl_dalpha"], "dcl_ddelta": slope["dcl_ddelta"]}
        entry = tables.get((airfoil, float(hinge)))
        stored = (None if entry is None else
                  Path(entry["store"]).expanduser() / "drag_table" / f"{entry['key']}.npz")
        if stored is not None and stored.exists():
            row["tables"]["store"] = table_values(stored, float(reynolds))
        else:
            row["tables"]["store"] = "no stored table"
        if airfoil in typed:
            row["tables"]["typed"] = table_values(typed[airfoil], float(reynolds))
        rows[key] = row
    return {"setting": setting, "rows": rows}


# C6


TWIN_LINE = re.compile(r"^(\w+) (captive|march) with part (A|B): force ([0-9.e+-]+), moment "
                       r"([0-9.e+-]+)(?:, D ([0-9.e+-]+))?")


def c6_twins() -> dict[str, Any]:
    """C6: the twin tests in a child process (`pytest -s -k twin`), and the force, moment and
    `D` differences that they print (`test_lift_a.wrench_errors`, the measure of `RUN_BAND`)."""
    command = [sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
               "tests/solver/device/test_lift_a.py", "tests/solver/device/test_lift_b.py",
               "-k", "twin"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    cases: dict[str, Any] = {}
    for line in done.stdout.splitlines():
        match = TWIN_LINE.match(line.strip())
        if match:
            craft, kind, part, force, moment, incidence = match.groups()
            cases[f"{craft} {kind} {part}"] = {
                "force": float(force), "moment": float(moment),
                "d_rad": None if incidence is None else float(incidence)}
    summary = [line for line in done.stdout.splitlines() if " passed" in line or " failed" in line]
    return {"exit_code": done.returncode, "cases": cases, "summary": summary[-1:],
            "band": TWIN_BAND,
            "command": "pixi run pytest -q -s tests/solver/device/test_lift_a.py "
                       "tests/solver/device/test_lift_b.py -k twin"}


# C7


def _setup(name: str) -> Any:
    """The `TrimSetup` of `tests/trim_craft.py` on the GPU engine with the section tables
    (`tripped`) and `lift="coupled"`: the reference boat (`boat_craft`, the solve of
    `boat_solve`) or the frozen typed MiniPOC (`minipoc_craft`, built again with the lift)."""
    import hydrosandbox as hs

    trim_craft = _module("trim_craft")
    if name == "boat":
        return trim_craft.boat_craft(settings=trim_craft.boat_solve("tripped", lift="coupled"))
    setup = trim_craft.minipoc_craft(transition="tripped")
    sim = hs.build(setup.craft, setup.sim.mesh, setup.sim.solve.with_(lift="coupled"))
    return setup._replace(sim=sim)


def _fly(setup: Any, trim: Any, steps: int, kick: Callable[[Any], None] | None = None,
         controller: Callable[[Any], Any] | None = None) -> dict[str, Any]:
    """`steps` of `advance` from `trim` (`kick` changes the state first; `controller` gives the
    command of each step, else the command of the trim). Faults, health lines and the residual
    of part B of each step.

    The health: the lines of `run_lines` of all steps, one text for each condition with the count
    of its lines, `"T (steps: N)"`. For a run line or a step line, T is the text of the worst
    line of its group; `Group.count` is a count of lines, and it is the count of steps because a
    condition has one line at a step. A kept line of origin `"build"` (it is in each step) is
    counted by its condition too, and T is the text of its first line (`grouped` makes one group
    of each build note, so it is not used for these)."""
    import numpy as np

    from hydrosandbox.health import condition, grouped

    sim = setup.sim
    state = sim.state(trim)
    if kick is not None:
        kick(state)
    command, push = sim.command(trim), sim.thrust_of(trim)
    found: list[Any] = []
    faults, done, worst = 0, 0, np.zeros(6)
    with _step_residuals(sim) as residuals:
        for _ in range(steps):
            out = sim.advance(state, controller(state) if controller else command, outside=push)
            if state.faulted or not out.stepped:
                faults += 1
                break
            done += 1
            found.extend(out.health_lines)
            nu = np.array([out[q] for q in _nu_quantities()])
            worst = np.maximum(worst, np.abs(nu - np.asarray(trim.nu)))
    values = [float(v) for v in residuals]
    kept = run_lines(found)
    groups = grouped(line for line in kept if line.origin != "build")
    stated: dict[Any, list[Any]] = {}
    for line in kept:
        if line.origin == "build":
            stated.setdefault(condition(line), []).append(line)
    return {"steps": steps, "steps_done": done, "faults": faults,
            "health": [*(f"{group.line.text} (steps: {group.count})" for group in groups),
                       *(f"{lines[0].text} (steps: {len(lines)})" for lines in stated.values())],
            "residual": values,
            "residual_max": max(values) if values else math.nan,
            "residual_median": float(np.median(values)) if values else math.nan,
            "steps_above_band": int(sum(v > COUPLING_BAND for v in values)),
            "largest_change_of_nu": worst.tolist()}


def _nu_quantities() -> tuple[Any, ...]:
    import hydrosandbox as hs

    f = hs.flight
    return (f.surge, f.sway, f.heave, f.roll_rate, f.pitch_rate, f.yaw_rate)


def _controller_flight(setup: Any, trim: Any, record: dict[str, Any]) -> dict[str, Any]:
    """Test 10 of design 19.34: the gains of `flight_craft.controller_gains` from `linearize`
    of `trim` (its wall time goes in `record`), the pitch and roll loops with the pitch step of
    `flight_craft.pitch_step`, a kick in roll rate, `C7_CONTROL_STEPS` steps."""
    import hydrosandbox as hs

    flight = _module("flight_craft")
    start = time.perf_counter()
    jac = setup.sim.linearize(trim)
    record["linearize_s"] = time.perf_counter() - start
    gains = flight.controller_gains(setup.sim, trim, jac)
    controller = flight.pitch_and_roll_loops(gains, setup.craft, setup.sim.command(trim),
                                             flight.pitch_step(trim))

    def roll_kick(state: Any) -> None:
        state[hs.flight.roll_rate] = C7_ROLL_KICK_RAD_S

    return _fly(setup, trim, C7_CONTROL_STEPS, kick=roll_kick, controller=controller)


def c7_free_flights(coarse: bool) -> dict[str, Any]:
    """C7: for the boat and the MiniPOC with `lift="coupled"`: the trim, then the release of the
    trim (design 19.34 test 7) and the kick of `C7_KICK_MS` in heave (test 8); for the boat also
    the flight with the controller of test 10 (its gains from `linearize` of the trim). Each on
    the GPU engine (`--coarse`: 40 steps, no controller flight)."""
    import hydrosandbox as hs
    from hydrosandbox.health import texts

    trim_craft = _module("trim_craft")
    steps = 40 if coarse else C7_STEPS
    flights: dict[str, Any] = {}
    trims: dict[str, Any] = {}
    for name in ("boat", "minipoc"):
        setup = _setup(name)
        solved = trim_craft.solve(setup)
        trim = solved.trim
        trims[name] = {"pitch_deg": math.degrees(trim[hs.flight.pitch]),
                       "rake_deg": math.degrees(trim[setup.rake]),
                       "solve_s": solved.wall_s,
                       "health": list(texts(run_lines(trim.health_lines))),
                       "viscous_id": setup.sim.solve.viscous_id}

        def kick(state: Any, nu: Any = trim.nu) -> None:
            state[hs.flight.heave] = nu[2] + C7_KICK_MS

        flights[f"{name} release"] = _fly(setup, trim, steps)
        flights[f"{name} kick"] = _fly(setup, trim, steps, kick=kick)
        print(f"c7: {name} release and kick done", flush=True)
        if name == "boat" and not coarse:
            try:
                flights["boat controller"] = _controller_flight(setup, trim, trims[name])
            except Exception as error:  # noqa: BLE001 - a record: the release and the kick stay
                trims[name]["controller_error"] = f"{type(error).__name__}: {error}"
            print("c7: boat controller done", flush=True)
    return {"trims": trims, "flights": flights, "band": COUPLING_BAND}


# C9


def c9_kitefoil(coarse: bool) -> dict[str, Any]:
    """C9: the kitefoil of item 18 of the record of stage 2a (design 19.36), each tank row of
    `martinezbarbera2025` with each lift mode and each transition setting, on the reference
    engine (`validate_stage2a._kitefoil_case`; `--coarse`: two rows, `tripped` only). The
    residual of part B of each row; the largest difference of `cl` and `cd` of the `"factors"`
    rows against item 18 of `docs/validation/stage2a.json` (made with `lift="factors"`)."""
    import hydrosandbox as hs

    stage2a = _module("scripts.validate_stage2a")
    tank = json.loads(stage2a.MARTINEZ_FILE.read_text())
    water = tank["water"]
    rows = tank["rows"][:2] if coarse else tank["rows"]
    typed = _module("built_crafts")
    project = typed.typed_project("kitefoil")
    craft, solve = project.craft, project.solve
    tables = typed.typed_tables("kitefoil")
    wet_m = tank["submergence_h_over_c"] * tank["mean_chord_m"]
    item_18 = json.loads(stage2a.RECORD_FILE.read_text())["kitefoil_drag"]
    found: dict[str, Any] = {"tank": [{k: row[k] for k in ("alpha_deg", "speed_ms", "cl", "u_cl",
                                                           "cd", "u_cd")} for row in rows]}
    for transition in ("tripped",) if coarse else ("tripped", "free"):
        found[transition] = {}
        for mode in MODES:
            viscous = solve.with_(
                density_kgm3=water["density_kgm3"], free_wake_m=stage2a.FREE_WAKE_M,
                tables=tables, transition=transition, viscosity_m2s=water["viscosity_m2s"],
                engine="reference", lift=mode)
            sim = hs.build(craft, hs.mesh(craft, solve), viscous)
            cases = []
            for row in rows:
                with _captive_solves() as solves:
                    case = stage2a._kitefoil_case(sim, craft, row["speed_ms"], row["alpha_deg"],
                                                  water, tank["reference_area_m2"], wet_m)
                cases.append({"cl": case["cl"], "cd": case["cd"], "health": case["health"],
                              "residual": float(solves[-1].lift_residual)})
            found[transition][mode] = cases
            print(f"c9: {transition} {mode} done", flush=True)
        kept = item_18[transition]["tank"][:len(rows)]
        found[transition]["factors_against_item_18"] = {
            key: max(abs(a[key] - b[key]) for a, b in
                     zip(found[transition]["factors"], kept, strict=True))
            for key in ("cl", "cd")}
    return found


# R22: part B past the flap axis of a table


AXIS_SPEEDS_MS = (4.0, 5.0)
"""The kitefoil trims of the axis part: the speed of the C8 case (4 m/s) and the end of its speed
range (5 m/s)."""
AXIS_FLAP_DEG = (0.0, 20.0)
"""The ends of the flap axis of the stabiliser tables of the kitefoil (nodes 0 to 20 deg)."""
AXIS_PAST_DEG = 28.6
"""A flap angle past the axis: the last flap point of the task 9 probe (`BEFORE_R22_PROBE`)."""
BEFORE_R22_COMMIT = "a81bedf"
"""The commit of the lift record before R22: its C8 note gives the failed coupled kitefoil trim."""
BEFORE_R22_PROBE: Final = MappingProxyType({
    "source": ("~/claude-scratch/2026-12-08/lift/task9/flap_probe.log, lines 49 and 50 (scratch "
               "run records, not kept for ever; the values are in this record)"),
    "command": ("pixi run python ~/claude-scratch/2026-12-08/lift/task9/flap_probe.py, on the tree "
                "a81bedf (before R22; scratch run records, not kept for ever)"),
    "surge_ms": 4.987572479282122, "heave_ms": -0.35230776873011627,
    "coupled_central_n_per_rad": -246.69, "coupled_inside_n_per_rad": -488.06})
"""The coupled flap slope of the stabiliser at flap 0 deg before R22, from the task 9 probe (a
file of the run records, not of the repository; reference engine, step 0.1 deg, at the motion
of the factors trim at 5 m/s of a81bedf). The code before R22 is not in this tree, so this run
cannot measure it again."""


def _before_r22() -> dict[str, Any]:
    """The values before R22: the failed coupled kitefoil trim of the C8 note of the record of
    `BEFORE_R22_COMMIT` (read from git), and `BEFORE_R22_PROBE`."""
    shown = subprocess.run(["git", "show", f"{BEFORE_R22_COMMIT}:docs/validation/lift.json"],
                           cwd=ROOT, capture_output=True, text=True, check=True).stdout
    note = json.loads(shown)["c8"]["coupled"]["cases"]["kitefoil 4 m/s"]["note"]
    found = re.search(r"angles\[elevator\.angle\]=([-0-9.]+)", note)
    if found is None:
        raise ValueError(f"no elevator angle in the C8 note of {BEFORE_R22_COMMIT}: {note}")
    return {"trim_4ms": {"source": f"git show {BEFORE_R22_COMMIT}:docs/validation/lift.json, "
                         "c8/coupled/cases/kitefoil 4 m/s/note", "note": note,
                         "elevator_rad": float(found.group(1))},
            "probe": dict(BEFORE_R22_PROBE)}


PAST_STALL_PROBE: Final = MappingProxyType({
    "source": ("~/claude-scratch/2026-12-08/lift/sdd/task-6-report.md, concern 7 (scratch run "
               "records, not kept for ever; the values are in this record)"),
    "command": "none kept: a probe of task 6 of the plan, not a test of the repository",
    "case": ("a test wing of aspect ratio 8 at 14 deg, a section table with a negative lift "
             "slope above its knee, a march on the reference engine"),
    "omega": 1.0,
    "march_residual_low": 0.04,
    "march_residual_high": 0.6,
    "converged": False})
"""Part B past stall with `omega = 1` (design 6.3; task 6 of the plan, concern 7): the march
residual moves between 0.04 and 0.6 and does not converge. No command was kept, and no case of
the record (C7, C9) left attached flow, so the rule of 6.3 (`omega` 0.1 to 0.3, measured past
stall) is not measured (design 9.5, item 4: a decision for Denis)."""
PAST_STALL_TEST = ("tests/solver/reference/test_lift_b.py::"
                   "test_coupled_stall_line_is_on_the_effective_incidence")
"""The test of the stall line of part B past the attached branch (ruling R16)."""


def past_stall() -> dict[str, Any]:
    """The `stall` part: no case runs. The values of `PAST_STALL_PROBE`."""
    return {"probe": dict(PAST_STALL_PROBE), "test": PAST_STALL_TEST}


def axis_flap_slope() -> dict[str, Any]:
    """Ruling R22 (lift-corrections plan): past the flap axis of a table, part B reads the table
    at the axis end and adds `a_v tau_v (delta - delta_c)`. Measured on the frozen typed kitefoil
    (stabiliser tables, flap nodes 0 to 20 deg; tables `tripped`):

    - the trims of `AXIS_SPEEDS_MS` with `lift="coupled"` from zero (no guess) and with
      `"factors"`, on the GPU engine;
    - `d Fz / d flap` of the lattice of the stabiliser at each end of `AXIS_FLAP_DEG`, central
      (the step of the trim, 0.1 deg) and one-sided into the axis, with each mode, on the
      reference engine through the captive solve of the trim (no travel check), at the motion of
      the factors trim at the largest speed of `AXIS_SPEEDS_MS` of this run; the `Fz` at
      `AXIS_PAST_DEG`, and the table lines there;
    - the values before R22 (`_before_r22`), with their sources."""
    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.health import texts

    typed = _module("built_crafts")
    project = typed.typed_project("kitefoil")
    craft, solve = project.craft, project.solve
    tables = typed.typed_tables("kitefoil")
    elevator = craft.thing("elevator")
    mesh = hs.mesh(craft, solve)
    trims: dict[str, Any] = {}
    nu = np.zeros(6)
    for mode in ("factors", "coupled"):
        sim = hs.build(craft, mesh, solve.with_(tables=tables, lift=mode, engine="warp"))
        for speed in AXIS_SPEEDS_MS:
            trim = sim.trim_problem(motion=hs.STRAIGHT, ties={}).solve({hs.flight.speed: speed})
            if mode == "factors" and speed == max(AXIS_SPEEDS_MS):
                nu = np.asarray(trim.nu, dtype=float)
            trims[f"{mode} {speed:g} m/s"] = {
                "pitch_deg": math.degrees(trim[hs.flight.pitch]),
                "elevator_deg": math.degrees(trim[elevator.command]),
                "health": list(texts(run_lines(trim.health_lines)))}
    step = math.radians(0.1)
    slopes: dict[str, Any] = {}
    for mode in ("factors", "coupled"):
        sim = hs.build(craft, mesh, solve.with_(tables=tables, lift=mode, engine="reference"))
        part = sim.layout.part_names.index("stabiliser")
        context = sim.trim_problem(motion=hs.STRAIGHT, ties={})._context

        def fz(flap: float, context: Any = context, part: int = part) -> float:
            return float(context.captive(nu, {elevator.angle: flap}, None)[0][part, 2])

        found: dict[str, Any] = {}
        for end_deg, inward in zip(AXIS_FLAP_DEG, (1.0, -1.0), strict=True):
            end = math.radians(end_deg)
            central = (fz(end + step) - fz(end - step)) / (2.0 * step)
            inside = inward * (fz(end + inward * step) - fz(end)) / step
            found[f"{end_deg:g}"] = {"central": central, "inside": inside,
                                     "ratio": central / inside}
        past = math.radians(AXIS_PAST_DEG)
        with _captive_solves() as solves:
            part_wrench, drag, _ = context.captive(nu, {elevator.angle: past}, None)
        incidence = solves[-1].lift_incidence if mode == "coupled" else None
        lines = ([] if drag is None else list(texts(
            context.drag_lines(drag, {elevator.angle: past}, incidence, None), steps=False)))
        found["past"] = {"flap_deg": AXIS_PAST_DEG, "fz_n": float(part_wrench[part, 2]),
                         "lines": lines}
        slopes[mode] = found
    return {"trims": trims, "slopes": slopes, "nu": nu.tolist(), "before_r22": _before_r22()}


# C10: wadlin1955, the rectangular foil of aspect ratio 10


C10_CRAFT = ROOT / "tests" / "data" / "crafts" / "wadlin_ar10.py"
C10_DATA = ROOT / "tests" / "validation" / "data" / "wadlin1955_ar10.json"
FPS = 0.3048
C10_SPEEDS_FPS = (5.0, 7.0, 9.0, 11.0, 13.0, 15.0, 17.0, 20.0, 25.0, 30.0, 35.0, 40.0)
"""The speeds of C10: the test speeds of tank no. 1 of `wadlin1955` Fig. 10 (but 18.5 and 22 fps),
which hold the speeds of the lift panel of Fig. 7(b) (5, 11, 20, 25, 30, 35 fps), and 40 fps (tank
no. 2). With the water of tank no. 1 a speed gives the Reynolds number of its square in Fig. 10."""
C10_FIG7_SPEEDS_FPS = (5.0, 11.0, 20.0, 25.0, 30.0, 35.0)
C10_ALPHA_DEG = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)
"""The incidences of each speed and the window of the line fit of the slope and the zero-lift
angle. No source: `wadlin1955` takes them from the faired lines of Fig. 7 and gives no window;
the lines of Fig. 7(b) are straight from -3.5 to about 5 deg. Cost if wrong: a slope that is not
the slope of the straight part of the curve, if a mode bends inside the window."""
C10_RUNS = (("lattice", "lattice", "tripped"), ("factors tripped", "factors", "tripped"),
            ("factors free", "factors", "free"), ("coupled tripped", "coupled", "tripped"),
            ("coupled free", "coupled", "free"))
"""(name, lift mode, transition). The lattice mode does not read the transition for the lift
(its section drag does)."""
C10_DEPTH_C = 3.84
"""The depth of the quarter-chord point of the runs of C10 in chords: that of the points of
Fig. 10 (`wadlin1955`)."""
C10_MESH = ((6, 40), (6, 80), (10, 40))
"""(chordwise rings, strips) of the mesh check of the lattice slope at 20 fps; the first is the
mesh of the craft file."""


def _c10_case(sim: Any, speed: float, alpha_deg: float, area: float,
              density: float, z_c: float, depth: float) -> tuple[float, list[str], float]:
    """The lift coefficient of the craft (body wrench: the force normal to the flow, over
    `q S`), the health lines and the residual of part B of one captive case. The incidence is
    the pitch of the pose (free-surface decision D3: the earth velocity is level) and the
    height puts the quarter-chord point, `z_c` below the body origin on the z axis, at the depth
    `depth` (m) at that pitch."""
    import hydrosandbox as hs

    alpha = math.radians(alpha_deg)
    motion = {hs.flight.surge: speed * math.cos(alpha), hs.flight.heave: speed * math.sin(alpha)}
    pose = {hs.flight.height: z_c * math.cos(alpha) - depth, hs.flight.pitch: alpha}
    with _captive_solves() as solves:
        result = sim.captive(hs.Captive(motion, {}, pose=pose))
    force = result.total_wrench_body
    lift = -float(force[2]) * math.cos(alpha) + float(force[0]) * math.sin(alpha)
    return (lift / (0.5 * density * speed * speed * area), _lines(result),
            float(solves[-1].lift_residual))


def _line_fit(alpha_deg: Sequence[float], cl: Sequence[float]) -> tuple[float, float]:
    """The least-squares line `cl = a (alpha - alpha0)`: (a per deg, alpha0 deg)."""
    n = len(alpha_deg)
    mx, my = sum(alpha_deg) / n, sum(cl) / n
    a = (sum((x - mx) * (y - my) for x, y in zip(alpha_deg, cl, strict=True))
         / sum((x - mx) ** 2 for x in alpha_deg))
    return a, mx - my / a


def _at_re(speeds: Sequence[dict[str, Any]], re: float, key: str) -> tuple[float, bool]:
    """`key` of the speeds of a run, read linearly in `log10 Re` at `re`; held at the end speed
    outside their range (the flag is then True)."""
    xs = [math.log10(s["re"]) for s in speeds]
    x = math.log10(re)
    if x <= xs[0] or x >= xs[-1]:
        return float(speeds[0 if x <= xs[0] else -1][key]), True
    i = next(k for k in range(1, len(xs)) if xs[k] >= x)
    w = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
    return float((1.0 - w) * speeds[i - 1][key] + w * speeds[i][key]), False


def _c10_fig_10(runs: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Each run against each digitised point of Fig. 10 (3.84 chords): the run read at the
    Reynolds number of the point."""
    found: dict[str, Any] = {}
    for name, run in runs.items():
        rows: dict[str, Any] = {}
        for panel, key, value in (("slope", "slope_per_deg", "a2_per_deg"),
                                  ("zero_lift", "alpha0_deg", "alpha0_deg")):
            points = []
            for point in data["fig_10"][panel]["points"]:
                ours, held = _at_re(run["speeds"], point["re"], key)
                points.append({"tank": point["tank"], "re": point["re"],
                               "measured": point[value], "run": ours,
                               "difference": ours - point[value], "held_at_end": held})
            values = [p["difference"] for p in points]
            rows[panel] = {"points": points,
                           "difference": {"mean": sum(values) / len(values),
                                          "smallest": min(values), "largest": max(values)}}
        found[name] = rows
    return found


def _c10_fig_7b(runs: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Each run at the speeds of the lift panel of Fig. 7(b) against the band of its faired
    lines (`band_cl` of the data file): the distance outside the band of each cell."""
    band = data["fig_7b"]["band_cl"]
    found: dict[str, Any] = {}
    for name, run in runs.items():
        cells = []
        for speed in run["speeds"]:
            if speed["speed_fps"] not in C10_FIG7_SPEEDS_FPS:
                continue
            for alpha, cl in zip(C10_ALPHA_DEG, speed["cl"], strict=True):
                low, high = band[f"{alpha:g}"]
                outside = cl - high if cl > high else (cl - low if cl < low else 0.0)
                cells.append({"speed_fps": speed["speed_fps"], "alpha_deg": alpha, "cl": cl,
                              "band": [low, high], "outside": outside})
        found[name] = {"cells": cells, "inside": sum(c["outside"] == 0.0 for c in cells),
                       "largest_above": max(c["outside"] for c in cells),
                       "largest_below": min(c["outside"] for c in cells)}
    return found


def _c10_confidence(table: Any) -> dict[str, Any]:
    """The lowest confidence of `table` at each Reynolds node, for each setting, over the
    incidences of the fit window of part A (-4 to 4 deg, design 6.1)."""
    import numpy as np

    from hydrosandbox.definition.section_table import SETTINGS

    window = (table.alpha_deg >= -4.0) & (table.alpha_deg <= 4.0)
    found: dict[str, Any] = {"re": [float(r) for r in table.re]}
    for k, setting in enumerate(SETTINGS):
        found[setting] = [float(np.nanmin(table.confidence[k][:, i][..., window]))
                          for i in range(len(table.re))]
    return found


def c10_wadlin(store: Path | None) -> dict[str, Any]:
    """C10 (lift-corrections design 6.4): the foil of aspect ratio 10 of `wadlin1955` (the craft
    file `C10_CRAFT`, NACA 64A412 of Table I) in captive cases on the reference engine, with its
    section table from the store (one table over 5 to 40 fps: the job of `hs.tables_needed` for
    that speed range). For each run of `C10_RUNS` and each speed of `C10_SPEEDS_FPS`: the lift
    coefficient at each incidence of `C10_ALPHA_DEG`, the line fit (slope per deg, zero-lift
    angle), the health lines and the largest residual of part B. The solve of each speed has the
    reference speed and the time step of that speed, so the mesh is the same at each speed. The
    water is that of tank no. 1 (the craft file). The free surface (stage 5): `"wave"` (the
    wave table of `wave_table.DEFAULT_FILE`) with the quarter-chord point at `C10_DEPTH_C`
    chords; the incidence is the pitch of the pose (`_c10_case`). The estimate of `wadlin1955`
    eq. (9) of the record before stage 5 (a2/a1 0.9704) is replaced by these runs. Then the
    comparison with the data file (`_c10_fig_10`, `_c10_fig_7b`) and the mesh check
    (`C10_MESH`). No band (decision D5). The tank bottom (10.64 ft mean, tank no. 1) is not
    in the model (deep water)."""
    import hydrosandbox as hs
    from hydrosandbox.health import texts
    from hydrosandbox.mesh.mesh import mesh_unchecked
    from hydrosandbox.solver.layout import layout
    from hydrosandbox.solver.table_jobs import kept_solve, table_jobs
    from hydrosandbox.store import Store

    if store is None:
        raise ValueError("C10 needs --store (the kept section table of the Wadlin foil)")
    data = json.loads(C10_DATA.read_text())
    loaded = hs.load(str(C10_CRAFT))
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise ValueError(f"C10: {C10_CRAFT} has no solve(p)")
    wide = solve.with_(speed_range_ms=(C10_SPEEDS_FPS[0] * FPS, C10_SPEEDS_FPS[-1] * FPS))
    lay = layout(craft, mesh_unchecked(craft, wide))  # the layout of the jobs (no gate)
    (job,) = table_jobs(craft, lay, wide)
    tables = kept_solve(craft, lay, wide, Store(store)).tables
    if not isinstance(tables, tuple) or len(tables) != 1:
        raise ValueError(f"C10: one section table expected, got {tables!r}")
    table = tables[0]
    foil = craft.lifting_parts()[0]
    chord = float(foil.sections[0].chord_m)
    area = chord * abs(foil.sections[1].le_m[1] - foil.sections[0].le_m[1])
    density, viscosity = solve.density_kgm3, solve.viscosity_m2s
    rings = solve.part(craft, foil.name).chordwise
    z_c = float(foil.sections[0].le_m[2])
    depth = C10_DEPTH_C * chord

    def speed_solve(speed: float, lift: str, transition: str) -> Any:
        return solve.with_(dt_s=chord / (rings * speed), reference_speed_ms=speed,
                           speed_range_ms=(0.95 * speed, 1.05 * speed), tables=tables,
                           transition=transition, lift=lift, engine="reference",
                           free_surface="wave")

    runs: dict[str, Any] = {}
    for name, lift, transition in C10_RUNS:
        speeds = []
        for fps in C10_SPEEDS_FPS:
            speed = fps * FPS
            setting = speed_solve(speed, lift, transition)
            sim = hs.build(craft, hs.mesh(craft, setting), setting)
            cls, lines, residuals = [], [], []
            for alpha in C10_ALPHA_DEG:
                cl, health, residual = _c10_case(sim, speed, alpha, area, density, z_c, depth)
                cls.append(cl)
                lines += [line for line in health if line not in lines]
                residuals.append(residual)
            slope, alpha0 = _line_fit(C10_ALPHA_DEG, cls)
            speeds.append({"speed_fps": fps, "speed_ms": speed, "re": speed * chord / viscosity,
                           "cl": cls, "slope_per_deg": slope, "alpha0_deg": alpha0,
                           "residual_max": max(residuals), "health": lines,
                           "notes": list(texts(sim._build_notes,
                                               steps=False))})
        runs[name] = {"lift": lift, "transition": transition, "speeds": speeds}
        print(f"c10: {name} done", flush=True)
    mesh: dict[str, Any] = {}
    speed = 20.0 * FPS
    for chordwise, strips in C10_MESH:
        setting = speed_solve(speed, "lattice", "tripped").with_part(
            foil.name, chordwise=chordwise, least_strips=strips).with_(
            dt_s=chord / (chordwise * speed))
        sim = hs.build(craft, hs.mesh(craft, setting), setting)
        cls = [_c10_case(sim, speed, alpha, area, density, z_c, depth)[0]
               for alpha in C10_ALPHA_DEG]
        slope, alpha0 = _line_fit(C10_ALPHA_DEG, cls)
        mesh[f"{chordwise} x {strips}"] = {"chordwise": chordwise, "strips": strips,
                                           "slope_per_deg": slope, "alpha0_deg": alpha0}
    return {
        "speeds_fps": list(C10_SPEEDS_FPS), "alpha_deg": list(C10_ALPHA_DEG),
        "fig_7_speeds_fps": list(C10_FIG7_SPEEDS_FPS),
        "table": {"key": job.key, "digest": table.digest, "name": table.name,
                  "re_axis": [float(table.re[0]), float(table.re[-1])], "tool": table.tool},
        "craft": str(C10_CRAFT.relative_to(ROOT)), "data": str(C10_DATA.relative_to(ROOT)),
        "area_m2": area, "chord_m": chord, "density_kgm3": density, "viscosity_m2s": viscosity,
        "rings": rings, "strips": int(lay.strip_chord_m.size),
        "runs": runs, "fig_10": _c10_fig_10(runs, data), "fig_7b": _c10_fig_7b(runs, data),
        "mesh": mesh,
        "free_surface": {"setting": "wave", "depth_c": C10_DEPTH_C,
                         "wave_table_key": speed_solve(20.0 * FPS, "lattice", "tripped")
                         .wave_table_key,
                         "replaces": "the estimate of wadlin1955 eq. (9), a2/a1 "
                                     f"{data['free_surface']['a2_over_a1']}, of the record "
                                     "before stage 5"},
        "fig_10_points": {panel: data["fig_10"][panel]["points"]
                          for panel in ("slope", "zero_lift")},
        "fig_10_reading_uncertainty": data["fig_10"]["reading_uncertainty"],
        "fig_7b_band": data["fig_7b"]["band_cl"],
        "table_confidence": _c10_confidence(table),
        "store": str(store).replace(str(Path.home()), "~"),
    }


# C11: grumman1965, the 2-D section NACA 64A309 with a 25 % flap


C11_DATA = ROOT / "tests" / "validation" / "data" / "grumman1965_64a309_flap.json"
C11_SCALE = 0.75
"""The scale from the 64A412 of `wadlin1955` Table I to the 64A309 (route b of controller
ruling R24): the camber (design lift coefficient 0.4 -> 0.3, the mean line is linear in its
design lift coefficient, `phillips2004` section 1.6) and the thickness (12 -> 9 %: no source; cost:
the error of the thickness form is in the slope, the zero-lift angle and the flap efficiency of
the table, the record has no band)."""
C11_HINGE = 0.75
"""The hinge of the 25 % chord flap of Fig. 3.3.5-2 (`grumman1965`)."""
C11_FLAP_DEG = (-5.0, 10.0)
"""The flap travel of the table: the flap angles of Fig. 3.3.5-2."""
C11_CHORD_M = 0.2
C11_VISCOSITY_M2S = 1.0e-6
"""The chord and the water of the solve that gives the table job. No source (the report of the
tunnel is not in the corpus): the table reads only the Reynolds number, which is that of the
figure."""


def _wadlin_table_i() -> tuple[Any, Any]:
    """The 64A412 ordinates of `wadlin1955` Table I (inches) from the craft file of C10."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("wadlin_ar10", C10_CRAFT)
    if spec is None or spec.loader is None:
        raise ValueError(f"C11: cannot load {C10_CRAFT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.UPPER_IN, module.LOWER_IN


def c11_split(upper: Sequence[tuple[float, float]], lower: Sequence[tuple[float, float]]
              ) -> tuple[list[float], list[float], list[float], list[float]]:
    """Each upper and lower pair (fractions of the chord, the same base station) split into the
    base station `x`, the mean line `y_c`, the half thickness `y_t` and the slope angle `theta`
    of the mean line (rad): the construction of `leishman2006` section 7.3 (the thickness at
    right angles to the mean line), turned round: `x_l - x_u = 2 y_t sin theta`,
    `y_u - y_l = 2 y_t cos theta`."""
    xs, camber, thickness, angles = [], [], [], []
    for (xu, yu), (xl, yl) in zip(upper, lower, strict=True):
        xs.append(0.5 * (xu + xl))
        camber.append(0.5 * (yu + yl))
        thickness.append(0.5 * math.hypot(xl - xu, yu - yl))
        angles.append(math.atan2(xl - xu, yu - yl))
    return xs, camber, thickness, angles


def c11_ordinates(scale: float = C11_SCALE) -> tuple[list[tuple[float, float]],
                                                     list[tuple[float, float]]]:
    """The upper and lower ordinates (fractions of the chord) of the 64A412 of Table I with the
    mean line, its slope and the half thickness times `scale` (`C11_SCALE`: the 64A309)."""
    upper_in, lower_in = _wadlin_table_i()
    chord = upper_in[-1][0]
    xs, camber, thickness, angles = c11_split(
        [(x / chord, y / chord) for x, y in upper_in],
        [(x / chord, y / chord) for x, y in lower_in])
    upper, lower = [], []
    for x, yc, yt, theta in zip(xs, camber, thickness, angles, strict=True):
        slope = math.atan(scale * math.tan(theta))
        yc, yt = scale * yc, scale * yt
        upper.append((x - yt * math.sin(slope), yc + yt * math.cos(slope)))
        lower.append((x + yt * math.sin(slope), yc - yt * math.cos(slope)))
    return upper, lower


def _c11_craft_and_solve() -> tuple[Any, Any]:
    """A rectangular foil of the 64A309 with a flap of 25 % of the chord over the whole span, and
    a solve at the Reynolds number of the figures: only to give the job of the section table."""
    import hydrosandbox as hs

    data = json.loads(C11_DATA.read_text())
    upper, lower = c11_ordinates()
    section = hs.Airfoil.from_points("NACA 64A309 (wadlin1955 Table I x 0.75, ruling R24)",
                                     [*reversed(upper), (0.0, 0.0), *lower])
    span = 5.0 * C11_CHORD_M
    foil = hs.Foil("section", sections=(
        hs.Section((0.25 * C11_CHORD_M, -0.5 * span, 0.0), C11_CHORD_M, section),
        hs.Section((0.25 * C11_CHORD_M, 0.5 * span, 0.0), C11_CHORD_M, section)),
        flaps=(hs.Flap("flap", C11_HINGE, limits_deg=C11_FLAP_DEG),))
    craft = hs.Craft("grumman_64a309", axes=hs.Axes.BODY, parts=[foil],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.1, 0.5)))
    speed = data["fig_3_3_5_1"]["reynolds"] * C11_VISCOSITY_M2S / C11_CHORD_M
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=C11_CHORD_M / (6 * speed), reference_speed_ms=speed,
                     speed_range_ms=(0.95 * speed, 1.05 * speed),
                     parts={"section": hs.PartMesh(6)}, density_kgm3=1000.0,
                     viscosity_m2s=C11_VISCOSITY_M2S, tables="kept", free_surface="none")
    return craft, solve


def _c11_fit(table: Any, setting: str, reynolds: float) -> dict[str, Any]:
    """The fit of part A (`fit_viscous_line`) of `table` and `setting`, read linearly in
    `log10 Re` at `reynolds`, as `read_factors` reads it (the pattern of C5)."""
    import numpy as np

    from hydrosandbox.definition.section_table import SETTINGS
    from hydrosandbox.health import texts
    from hydrosandbox.solver.drag_tables import node_cell
    from hydrosandbox.solver.lift_tables import fit_viscous_line, lift_branch_of

    branch = lift_branch_of(table, setting)
    fit = fit_viscous_line(branch, table.confidence[SETTINGS.index(setting)], table.name,
                           section=(table.name, table.section))
    x = (math.log10(reynolds) - branch.log_re0) / branch.dlog_re
    i0, i1, w = node_cell(np.clip(np.array([x]), 0, branch.n_re - 1), branch.n_re)

    def at(values: Any) -> float:
        return float((1.0 - w[0]) * values[i0[0]] + w[0] * values[i1[0]])

    a_v, tau_v, alpha_0v = at(fit.a_v), at(fit.tau_v), at(fit.alpha_0v)
    per_deg = math.pi / 180.0
    return {"slope_per_deg": a_v * per_deg, "alpha0_deg": math.degrees(alpha_0v), "tau": tau_v,
            "dcl_ddelta_per_deg": a_v * tau_v * per_deg, "cl0": -a_v * alpha_0v,
            "clamped": bool(x < 0.0 or x > branch.n_re - 1),
            "notes": list(texts(fit.notes, steps=False))}


def c11_flap_section(store: Path | None) -> dict[str, Any]:
    """C11 (lift-corrections design 6.4): the section table of the 64A309 with a 25 % flap
    (`_c11_craft_and_solve`, geometry route in the data file) read at the Reynolds number of
    `grumman1965` Fig. 3.3.5-1 and 3.3.5-2 (`_c11_fit`, the `tripped` and the `free` setting):
    the slope, the zero-lift angle, the flap efficiency `tau` and the flap slope, against the
    printed lines of the figures and against each digitised point with no cavitation (the line
    of the fit at the incidence and flap angle of the point; Fig. 3.3.5-1 up to 8 deg, the
    window of the refit in the data file). No solver run. No band (decision D5). With no kept
    table, writes the jobs file into the store and stops with the command that makes it."""
    import numpy as np

    from hydrosandbox.mesh.mesh import mesh_unchecked
    from hydrosandbox.solver.layout import layout
    from hydrosandbox.solver.table_jobs import kept_table, table_jobs, write_jobs
    from hydrosandbox.store import Store

    if store is None:
        raise ValueError("C11 needs --store (the kept section table of the 64A309)")
    data = json.loads(C11_DATA.read_text())
    craft, solve = _c11_craft_and_solve()
    (job,) = table_jobs(craft, layout(craft, mesh_unchecked(craft, solve)), solve)
    table = kept_table(Store(store), job)
    if table is None:
        jobs = write_jobs([job], store)
        raise ValueError(f"C11: no kept table {job.key}; make it: {WRAP} pixi run -e tables "
                         f"make-tables {jobs}")
    reynolds = float(data["fig_3_3_5_1"]["reynolds"])
    lift_fig, flap_fig = data["fig_3_3_5_1"], data["fig_3_3_5_2"]
    settings: dict[str, Any] = {}
    for setting in ("tripped", "free"):
        row = _c11_fit(table, setting, reynolds)
        per_rad = 180.0 / math.pi
        slope = row["slope_per_deg"] * per_rad

        def line(alpha_deg: float, flap_deg: float, fit: dict[str, Any] = row,
                 a: float = slope) -> float:
            return a * math.radians(alpha_deg - fit["alpha0_deg"] + fit["tau"] * flap_deg)

        alpha = flap_fig["alpha_deg"]
        for name, figure, angles in (
                ("fig_3_3_5_1", lift_fig, lambda p: (p["alpha_deg"], 0.0)),
                ("fig_3_3_5_2", flap_fig, lambda p, a=alpha: (a, p["flap_deg"]))):
            rows: dict[bool | None, list[dict[str, Any]]] = {False: [], None: []}
            for p in figure["points"]:
                incidence, flap = angles(p)
                if p["cavitating"] is True or incidence > 8:
                    continue
                rows[p["cavitating"]].append({
                    "alpha_deg": incidence, "flap_deg": flap, "measured": p["cl"],
                    "table": line(incidence, flap), "difference": line(incidence, flap) - p["cl"],
                    "sigma": p["sigma"], "note": p["note"]})
            differences = [p["difference"] for p in rows[False]]
            row[name] = {"points": rows[False], "unknown": rows[None],
                         "mean": sum(differences) / len(differences),
                         "smallest": min(differences), "largest": max(differences)}
        settings[setting] = row
    printed_1, printed_2 = lift_fig["printed_lines"], flap_fig["printed_lines"]
    return {
        "re": reynolds, "hinge_x_over_c": C11_HINGE, "flap_deg": list(C11_FLAP_DEG),
        "table": {"key": job.key, "digest": table.digest, "name": table.name, "tool": table.tool,
                  "re_axis": [float(table.re[0]), float(table.re[-1])]},
        "data": str(C11_DATA.relative_to(ROOT)), "geometry": data["geometry"],
        "settings": settings,
        "figures": {"slope_per_deg": printed_1["measured_slope_per_deg"],
                    "cl0": printed_1["measured_cl0"],
                    "dcl_ddelta_per_deg": printed_2["measured_slope_per_deg"],
                    "dcl_ddelta_band": printed_2["measured_band"],
                    "alpha0_deg": data["derived"]["alpha0_deg"], "tau": data["derived"]["tau"],
                    "refit_slope_per_deg": lift_fig["refit_no_cavitation_alpha_to_8"][
                        "slope_per_deg"],
                    "refit_dcl_ddelta_per_deg": flap_fig["refit_no_cavitation"]["slope_per_deg"],
                    "other_fit": data["derived"]["other_fit"]},
        "table_holes": {name: int(np.isnan(getattr(table, name)).sum())
                        for name in ("cl", "cd", "cm", "ch")},
        "store": str(store).replace(str(Path.home()), "~"),
    }


# The comparison with the record before this run


OUTSIDE_TEXT = "is outside the axis of the section table"
"""The text of the table line of a flap outside the flap axis (`DragCheck`)."""

SKIP_KEYS = {"wall_s", "solve_s", "linearize_s", "load_average", "date", "version"}
"""Keys of the comparison that are not compared: wall times and the run of each part. The list
of the residual of each step of C7 is not compared either (its largest value and its median
are)."""


def _leaves(value: Any, path: str) -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for key, inner in value.items():
            if key not in SKIP_KEYS and not (key == "residual" and isinstance(inner, list)):
                yield from _leaves(inner, f"{path}/{key}")
    elif isinstance(value, list) and value and isinstance(value[0], dict):
        for index, inner in enumerate(value):
            yield from _leaves(inner, f"{path}/{index}")
    else:
        yield path, value


def moved(before: dict[str, Any], after: dict[str, Any], against: str) -> dict[str, Any]:
    """The values of C4, C7 and C9 that differ between the record `before` (the file of the
    commit `against`, read with `git show`) and `after` (after the rounding of the file, 12
    significant digits), and the C8 medians of both."""
    found = []
    for part in ("c4", "c7", "c9"):
        if part not in before or part not in after:
            continue
        old = dict(_leaves(before[part], part))
        for path, value in _leaves(after[part], part):
            if old.get(path) != value:
                found.append({"path": path, "before": old.get(path), "after": value})
    medians = {}
    for mode in ("factors", "coupled"):
        for label, case in after.get("c8", {}).get(mode, {}).get("cases", {}).items():
            was = before.get("c8", {}).get(mode, {}).get("cases", {}).get(label)
            medians[f"{mode} {label}"] = {
                "before": None if was is None else was["percentiles"]["p50"],
                "after": case["percentiles"]["p50"],
                "before_started_from_factors": was is not None and "note" in was}
    outside = sum(OUTSIDE_TEXT in line for part in ("c4", "c7", "c9") if part in after
                  for path, value in _leaves(after[part], part) if isinstance(value, list)
                  for line in value if isinstance(line, str))
    return {"against": against, "values": found, "flap_outside_lines": outside,
            "c8_p50": medians}


# The page


def _f(value: float, digits: int = 3) -> str:
    return f"{value:.{digits}f}"


def _g(value: float, digits: int = 3) -> str:
    return f"{value:.{digits}g}"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(row) + " |" for row in rows)]


def _c8_section(record: dict[str, Any]) -> list[str]:
    c8 = record["c8"]
    rows = []
    for label in ("minipoc 6 m/s", "boat 6 m/s", "kitefoil 4 m/s"):
        cells = [label]
        for mode in ("factors", "coupled"):
            case = c8[mode]["cases"][label]
            p, s = case["percentiles"], case["split"]
            cells.append(f"{_f(p['p50'])} / {_f(p['p99'])} (graph {_f(s['graph_ms'])})")
        rows.append(cells)
    minipoc = [c8[mode]["cases"]["minipoc 6 m/s"]["percentiles"]["p50"]
               for mode in ("factors", "coupled")]
    gate = "holds" if max(minipoc) < c8["gate_ms"] else "fails"
    runs = [c8[mode]["run"] for mode in ("factors", "coupled")]
    return [
        "## C8. Step time (gate)",
        "",
        (f"Command (two runs, one for each mode): `{WRAP} {c8['command']}`, with the store "
        f"`{c8['store']}`. 1000 steps after 100 warm steps, from the trim, with the six body "
        "velocities held. The MiniPOC is the craft file `vessels/minipoc/minipoc.py` with its "
        "kept tables. The boat (`tests/data/tables/boat`) and the kitefoil (its frozen typed "
        "tables) get their section tables from `--lift`. `lift_passes` is 2 (the default)."),
        "",
        *_table(("Case", "factors: p50 / p99 ms (graph mean)", ("coupled: p50 / p99 ms "
                 "(graph mean)")), rows),
        "",
        (f"Gate (decision D5): the MiniPOC median under {c8['gate_ms']:g} ms with each mode: "
        f"{_f(minipoc[0])} ms and {_f(minipoc[1])} ms. The gate {gate}. The boat and the "
        "kitefoil are records with no band."),
        "",
        (f"The runs: commit {runs[0]['commit']}, {runs[0]['gpu']}, Warp {runs[0]['warp']}; load "
        f"average before {_f(runs[0]['load_average'][0], 2)} and "
        f"{_f(runs[1]['load_average'][0], 2)}."),
        "",
    ]


def _part_difference(case: dict[str, Any], part: str) -> float:
    """A minus B of the `Fz` of `part` (N)."""
    return case["factors"]["parts_fz_n"][part] - case["coupled"]["parts_fz_n"][part]


def _c4_section(record: dict[str, Any]) -> list[str]:
    c4 = record["c4"]
    lines = [
        "## C4. Part A against part B (captive, attached range)",
        "",
        f"Command: `{RUN} --parts c4`. Reference engine, section tables in the `tripped` "
        "setting, `lift_passes` 2. Speeds: " + ", ".join(
            f"{name} {speed:g} m/s" for name, speed in c4["speed_ms"].items()) + ". The motion "
        "is a surge `U cos(alpha)` and a heave `U sin(alpha)`; each flap of the craft is at the "
        "flap angle of the case. The values are the body `Fz` (N, +z down, so a lift is "
        "negative) of the whole craft (lattice, section drag and pods), and of the lattice of "
        "each lifting part (with A minus B in N: a part with a small `Fz` has a large per "
        "cent). The error of A is "
        "`100 (A - B) / |B|` with A the `factors` value and B the `coupled` value. No band "
        "(decision D5). A case is in the attached range when no lift mode of A or B gives a "
        "stall line and B gives no coupling line; the other cases are listed apart.",
        "",
    ]
    for name, cases in c4["crafts"].items():
        rows, outside = [], []
        for label, case in cases.items():
            row = [label, _f(case["lattice"]["fz_n"], 2), _f(case["factors"]["fz_n"], 2),
                   _f(case["coupled"]["fz_n"], 2), f"{case['error_pct']:+.2f} %",
                   ", ".join(f"{p} {e:+.2f} % ({_part_difference(case, p):+.2f} N)"
                             for p, e in case["parts_error_pct"].items()),
                   _g(case["coupled"]["residual"], 2)]
            (rows if case["attached"] else outside).append(row)
        lines += [f"**{name}**", ""]
        header = ("Case", "lattice Fz", "factors Fz", "coupled Fz", "error of A",
                  "error of A, each part", "residual of B")
        lines += _table(header, rows) if rows else ["No case in the attached range."]
        if outside:
            lines += ["", "Not in the attached range (a stall line or a coupling line):", "",
                      *_table(header, outside)]
        lines.append("")
    attached = [case["error_pct"] for cases in c4["crafts"].values() for case in cases.values()
                if case["attached"]]
    if attached:
        lines += [(f"Over all the cases in the attached range, the error of A is "
                  f"{min(attached):+.2f} % to {max(attached):+.2f} % of the total `Fz`."), ""]
    lines += ["The limit of C4: it uses the section tables in the `tripped` setting only, at low "
              "incidence. " + _free_gap_text(record), ""]
    return lines



def _c5_section(record: dict[str, Any]) -> list[str]:
    c5 = record["c5"]
    rows = []
    for key, row in c5["rows"].items():
        rans = row["rans"]
        for which, table in row["tables"].items():
            if isinstance(table, str):
                rows.append([key, which, table, "", "", ""])
                continue
            if isinstance(rans, str):
                incidence, flap = (f"{_f(table['dcl_dalpha'], 4)} / {rans}",
                                   f"{_f(table['dcl_ddelta'], 4)} / {rans}")
            else:
                incidence = (f"{_f(table['dcl_dalpha'], 4)} / {_f(rans['dcl_dalpha'], 4)} = "
                             f"{_f(table['dcl_dalpha'] / rans['dcl_dalpha'])}")
                flap = (f"{_f(table['dcl_ddelta'], 4)} / {_f(rans['dcl_ddelta'], 4)} = "
                        f"{_f(table['dcl_ddelta'] / rans['dcl_ddelta'])}")
            axis = f"{_g(table['re_axis'][0])} to {_g(table['re_axis'][1])}"
            rows.append([key, f"{which}: `{Path(table['file']).name}`", incidence, flap,
                         f"{axis}{' (read at the end node)' if table['clamped'] else ''}",
                         str(len(table["notes"]))])
    tool = sorted({t["tool"] for row in c5["rows"].values() for t in row["tables"].values()
                   if not isinstance(t, str)})
    return [
        "## C5. Lift slopes of the tables against the 2-D RANS",
        "",
        f"Command: `{RUN} --parts c5`. No CFD case runs: the RANS slopes are those of "
        "`docs/validation/rans_section.md` section 3 (file "
        "`tests/validation/data/rans_section/record.json`, key `slopes`, the cases of "
        "`owner_checks`). The table slopes come from `fit_viscous_line` (the fit of part A) on "
        f"the `{c5['setting']}` setting (the RANS is fully turbulent), at the Reynolds number "
        "of the case, read linearly in `log10 Re` between the Reynolds nodes and at the end node "
        "outside the axis (as `read_factors`). Slopes per degree. The flap slope of a table is "
        "`a_v tau_v`. `store` is the table that the RANS record names (the store of the "
        "hinge tables, the same file as the kept table of the MiniPOC craft file); `typed` is the "
        "frozen typed table of the MiniPOC of C4 and C7 (the same section, another make). Tool "
        "of the tables: " + "; ".join(f"`{t}`" for t in tool) + ".",
        "",
        ("The POC rows are the section of the front-foil craft "
         "`tests/data/crafts/poc_front_b/poc_front_b.py` (file B; it was `vessels/poc/poc.py` "
         "until 2026-12-21, when that file became the full POC on file C)."),
        "",
        ("The two methods differ: the RANS slope is a central difference over +-2 deg about 0; "
        "the table slope is a least-squares line over incidence -4 to +4 deg and flap -5 to "
        "+5 deg. No band (decision D5): this is a record of the input that A and B use."),
        "",
        *_table(("RANS case (section, hinge, Re)", "Table", "Lift slope: table / RANS = ratio",
                 "Flap slope: table / RANS = ratio", "Reynolds axis of the table",
                 "Fit notes"), rows),
        "",
    ]


def _c6_section(record: dict[str, Any]) -> list[str]:
    c6 = record["c6"]
    rows = [[name, _g(case["force"], 2), _g(case["moment"], 2),
             "" if case["d_rad"] is None else _g(case["d_rad"], 2)]
            for name, case in sorted(c6["cases"].items())]
    worst = max(max(c["force"], c["moment"]) for c in c6["cases"].values())
    return [
        "## C6. The two engines (twins)",
        "",
        f"Command: `{c6['command']}` (run by `{RUN} --parts c6`). Exit code "
        f"{c6['exit_code']}; " + " ".join(c6["summary"]) + ". The values are those that the "
        "tests print: the largest force and moment difference over the largest part force and "
        "moment of the reference (`RUN_BAND`), and the largest difference of `D` (rad, part B). "
        "Captive: each flap at 3 deg, incidence 2 deg (the boat also rake 1 deg); march: the "
        "boat, 20 steps with the flaps in motion.",
        "",
        *_table(("Case", "Force", "Moment", "D (rad)"), rows),
        "",
        (f"Band `RUN_BAND` {c6['band']:g} (decision D5): the largest value is {_g(worst, 2)}; "
        f"the band {'holds' if worst <= c6['band'] else 'fails'}."),
        "",
    ]


def _c7_section(record: dict[str, Any]) -> list[str]:
    c7 = record["c7"]
    trims = [[name, _f(t["pitch_deg"]), _f(t["rake_deg"]), _f(t["solve_s"], 1),
              "; ".join(t["health"]) or "none"] for name, t in c7["trims"].items()]
    rows = []
    for name, flight in c7["flights"].items():
        rows.append([name, f"{flight['steps_done']} of {flight['steps']}", str(flight["faults"]),
                     _g(flight["residual_max"], 3), _g(flight["residual_median"], 3),
                     str(flight["steps_above_band"]), _g(max(flight["largest_change_of_nu"]), 3),
                     "; ".join(flight["health"]) or "none"])
    linearize = c7["trims"].get("boat", {}).get("linearize_s")
    error = c7["trims"].get("boat", {}).get("controller_error")
    failed = [] if error is None else [f"The flight of test 10 did not run: {error}", ""]
    return [
        "## C7. Free flights with part B",
        "",
        f"Command: `{RUN} --parts c7`. GPU engine, section tables in the `tripped` setting, "
        "`lift=\"coupled\"`, `lift_passes` 2. The craft are those of `tests/trim_craft.py` (the "
        "reference boat with `tests/data/tables/boat`; the frozen typed MiniPOC with its tables), "
        "at 6 m/s. The flights are those of design 19.34: test 7 (release of the trim, "
        f"{C7_STEPS} steps), test 8 (a kick of {C7_KICK_MS:g} m/s in heave, {C7_STEPS} steps) "
        f"and, for the boat, test 10 (the controller of `tests/flight_craft.py`, a kick of "
        f"{C7_ROLL_KICK_RAD_S:g} rad/s in roll rate, {C7_CONTROL_STEPS} steps; gains from "
        "`linearize` of the trim"
        + (f", {_f(linearize, 1)} s" if linearize is not None else "") + "). The residual of "
        "part B is the largest `|cl_t - cl_l|` of the strips after the last pass of a step "
        "(`DeviceStepOutput.lift_residual`). Its band is the health line of part B "
        f"({c7['band']:g} in `cl`, decision D5).",
        "",
        "The trims (`lift=\"coupled\"`):",
        "",
        *_table(("Craft", "Pitch deg", "Rake deg", "Solve s", "Health"), trims),
        "",
        *_table(("Flight", "Steps", "Faults", "Residual max", "Residual median",
                 "Steps above band", "Largest change of nu", "Health lines"), rows),
        "",
        *failed,
    ]


def _c9_against(found: dict[str, Any], tank: Sequence[dict[str, Any]]) -> str:
    """The rows of each mode that go against the expectation of the C9 text (a correction that
    lowers the lift and moves the row away from the tank)."""
    parts = []
    for mode in ("factors", "coupled"):
        above = closer = 0
        for k, row in enumerate(tank):
            lattice, value = found["lattice"][k]["cl"], found[mode][k]["cl"]
            above += value > lattice
            closer += abs(value - row["cl"]) < abs(lattice - row["cl"])
        parts.append(f"`{mode}` is above the lattice in {above} of {len(tank)} rows and nearer "
                     f"to the tank than the lattice in {closer} of {len(tank)}")
    return ("Rows against the expectation: " + "; ".join(parts) + ". The cause is not "
            "measured.")


FREE_GAP_MIN_CL = 0.05
"""C9 `free` rows with `|cl|` of B below this value have no percent difference of A against B
(near zero lift a percent has no meaning)."""


def _free_gap(record: dict[str, Any]) -> dict[str, Any] | None:
    """The difference of A against B in `cl` over the `free` rows of C9: the largest in percent
    of B (rows with `|cl|` of B at or above `FREE_GAP_MIN_CL`), the largest in `cl`, each with
    its row, and the number of health lines of B over the rows; None with no `free` rows."""
    free = record.get("c9", {}).get("free")
    if free is None:
        return None
    rows = [(a["cl"] - b["cl"], b["cl"], row, len(b["health"]))
            for a, b, row in zip(free["factors"], free["coupled"], record["c9"]["tank"],
                                 strict=True)]
    percent = max((r for r in rows if abs(r[1]) >= FREE_GAP_MIN_CL),
                  key=lambda r: abs(r[0] / r[1]))
    largest = max(rows, key=lambda r: abs(r[0]))
    return {"percent": (100.0 * percent[0] / abs(percent[1]), percent[2]),
            "cl": (largest[0], largest[2]), "lines": sum(r[3] for r in rows)}


def _free_gap_text(record: dict[str, Any]) -> str:
    gap = _free_gap(record)
    if gap is None:
        return "C9 has no `free` rows in this record."
    (pct, row_p), (dcl, row_c) = gap["percent"], gap["cl"]
    return (f"With the `free` setting, C9 shows a difference of A against B in `cl` of "
            f"{pct:+.1f} % at incidence {row_p['alpha_deg']:g} deg, {row_p['speed_ms']:g} m/s (the "
            f"largest in percent, rows with `|cl|` of B at or above {FREE_GAP_MIN_CL:g}), and of "
            f"{dcl:+.4f} at {row_c['alpha_deg']:g} deg, {row_c['speed_ms']:g} m/s (the largest in "
            f"`cl`); the coupled `free` rows have {gap['lines']} health line(s) of B.")


def _c9_section(record: dict[str, Any]) -> list[str]:
    c9 = record["c9"]
    tank = c9["tank"]
    lines = [
        "## C9. The kitefoil against the tank",
        "",
        (f"Command: `{RUN} --parts c9`. The rows of item 18 of `docs/validation/stage2a.md` "
        "(design 19.36): the kitefoil of `martinezbarbera2025` (Tables B1 to B3, h/c 9.5), the "
        "reference engine, `validate_stage2a._kitefoil_case`, each lift mode. `cl` on the "
        "planform of the main wing. No band."),
        "",
        ("Why the rows move: the tank lift of this kitefoil is above the potential code and the "
        "RANS of the same geometry; the authors name transition (Re 5e5 or less), "
        "hydroelasticity and tank blockage (`martinezbarbera2025` section 4.2, spec section 4). "
        "So a viscous correction that lowers the lift moves the rows away from the tank. The "
        "columns \"factors against lattice\" and \"coupled against lattice\" give the measured "
        "direction of each row: \"closer\" when the value of the mode is nearer to the tank "
        "value than the `lattice` value, else \"away\"."),
        "",
    ]
    for transition in ("tripped", "free"):
        if transition not in c9:
            continue
        found = c9[transition]
        rows = []
        for k, row in enumerate(tank):
            cells = [f"{row['alpha_deg']:g}", f"{row['speed_ms']:g}", _f(row["cl"], 4)]
            for mode in MODES:
                cells.append(_f(found[mode][k]["cl"], 4))
            lattice = found["lattice"][k]["cl"]
            for mode in ("factors", "coupled"):
                closer = abs(found[mode][k]["cl"] - row["cl"]) < abs(lattice - row["cl"])
                cells.append("closer" if closer else "away")
            cells.append(_g(found["coupled"][k]["residual"], 2))
            lines_b = found["coupled"][k]["health"]
            cells.append(f"{len(lines_b)} line(s)" + (
                ", stall" if _has(lines_b, STALL_TEXTS) else "")
                + (", coupling" if _has(lines_b, (COUPLING_TEXT,)) else ""))
            rows.append(cells)
        check = found["factors_against_item_18"]
        lines += [
            f"**{transition}**", "",
            *_table(("alpha deg", "U m/s", "tank cl", "lattice cl", "factors cl", "coupled cl",
                     "factors against lattice, to the tank", "coupled against lattice, to the tank",
                     "residual of B", "health of B"), rows),
            "",
            _c9_against(found, tank),
            "",
            (f"The `factors` rows against item 18 of `docs/validation/stage2a.json` (made with "
            f"`lift=\"factors\"`): largest difference {_g(check['cl'], 2)} in `cl`, "
            f"{_g(check['cd'], 2)} in `cd`."),
            "",
        ]
    lines += [_free_gap_text(record) + " C4 does not cover this case (`tripped` tables only).",
              ""]
    return lines


def _stall_lines(lines: Sequence[str]) -> int:
    return sum(any(text in line for text in STALL_TEXTS) for line in lines)


def _stall_section(record: dict[str, Any]) -> list[str]:
    probe = record["stall"]["probe"]
    flights = record.get("c7", {}).get("flights", {})
    trims = record.get("c7", {}).get("trims", {})
    c7_lines = (sum(_stall_lines(f["health"]) for f in flights.values())
                + sum(_stall_lines(t["health"]) for t in trims.values()))
    c7_steps = sum(f["steps_done"] for f in flights.values())
    c9 = record.get("c9", {})
    c9_rows = {tr: c9[tr]["coupled"] for tr in ("tripped", "free") if tr in c9}
    c9_lines = sum(_stall_lines(row["health"]) for rows in c9_rows.values() for row in rows)
    c9_count = ", ".join(f"{len(rows)} {tr}" for tr, rows in c9_rows.items())
    attached = c7_lines == 0 and c9_lines == 0
    return [
        "## Part B past stall: the limit (design 6.3)",
        "",
        ("No case runs in this part. Part B is shown in attached flow only. Past the attached "
         "branch of a table the stall line of part B says that it is checked on one wing in "
         "steady flow up to stall and that the lift past it is not validated. Test of that line: "
         f"`{record['stall']['test']}` (`pixi run pytest -q tests/solver/reference/"
         "test_lift_b.py`)."),
        "",
        (f"With `omega` {_g(probe['omega'])} past stall ({probe['case']}): the march residual "
         f"moves between {_g(probe['march_residual_low'])} and "
         f"{_g(probe['march_residual_high'])} and "
         + ("converges" if probe["converged"] else "does not converge")
         + f". Source: `{probe['source']}`; command: {probe['command']}."),
        "",
        ("Dated note, 2027-01-01: this holds for that wing and table only. The wing of "
         "`docs/validation/dynamic_stall.md` (aspect ratio 10, 32 strips) settles at each steady "
         "angle from 2 to 20 deg; a pitching wing does not converge past stall."),
        "",
        ("The coupled runs of this record "
         + ("stay in attached flow" if attached else "do not all stay in attached flow")
         + f": C7 has {c7_lines} stall lines "
         f"in {len(flights)} flights ({c7_steps} steps) and {len(trims)} trims; C9 has "
         f"{c9_lines} stall lines in its coupled rows ({c9_count}). The count is of the lines "
         "of the record that hold a stall text of `DragCheck`"
         + (". So the rule of design 6.3 (`omega` 0.1 to 0.3, measured past stall) is not "
            "measured: a decision for Denis (design 9.5, item 4)." if attached else
            ". The rule of design 6.3 (`omega` 0.1 to 0.3, measured past stall) is not "
            "measured in this record either: a decision for Denis (design 9.5, item 4).")),
        "",
    ]


def _trim_health(lines: Sequence[str]) -> str:
    """The health lines of a trim; the lines of the rows that the straight motion cannot trim (a
    craft that is not symmetric) in one short line."""
    text = "the craft or its commands are not symmetric"
    if lines and all(text in line for line in lines):
        rows = ", ".join(line.split(" is ")[0] for line in lines)
        return f"{rows} above their tolerance ({text}; the straight motion does not solve them)"
    return "; ".join(lines) or "none"


def _axis_section(record: dict[str, Any]) -> list[str]:
    axis = record["axis"]
    trims = [[label, _f(t["pitch_deg"]), _f(t["elevator_deg"]), _trim_health(t["health"])]
             for label, t in axis["trims"].items()]
    slopes = []
    for mode, found in axis["slopes"].items():
        for end in (f"{d:g}" for d in AXIS_FLAP_DEG):
            value = found[end]
            slopes.append([mode, end, _f(value["central"], 2), _f(value["inside"], 2),
                           _f(value["ratio"], 4)])
    past = {mode: found["past"] for mode, found in axis["slopes"].items()}
    trim_4ms, probe = axis["before_r22"]["trim_4ms"], axis["before_r22"]["probe"]
    nu = axis["nu"]
    return [
        "## Part B past the flap axis of a table (ruling R22)",
        "",
        ("The rule. Inside the flap axis of a table, part B reads `cl_t` from the table. Past the "
        "axis (flap angle `delta` outside it), part B reads the table at the axis end "
        "`delta_c` and adds the flap term of the viscous line of the fit: "
        "`cl_t = cl_table(alpha_e, Re, delta_c) + a_v tau_v (delta - delta_c)`. The viscous "
        "line is `walree1999` eq. 2.86; its flap term is the flap increment of eq. 2.84. The "
        "two terms are continuous at the axis ends. The composition has no source. Before R22 "
        "(a81bedf), part B held the lift at the value of the axis end, so the flap had no lift "
        "past the axis. In coupled mode the health line of a flap outside the axis also names "
        "the lift of part B."),
        "",
        ("The likely direction of the error: `walree1999` section 2.6 (Table 2.10, Fig. 2.26) "
        "gives flap data that hold below about 15 deg of flap, and the flap efficiency falls "
        "as the deflection grows. So the linear term past the axis of a table likely gives too "
        "much flap lift."),
        "",
        (f"Command: `{RUN} --parts axis`. The frozen typed kitefoil, tables `tripped`; its "
        "stabiliser tables have the flap nodes 0, 5, 10, 15 and 20 deg, and the travel of the "
        "elevator flap is 0 to 20 deg, so the trim starts at an axis end. The trims are from "
        "zero (no guess), on the GPU engine."),
        "",
        (f"Before R22: the coupled trim from zero at 4 m/s failed, with the elevator at "
         f"{_g(trim_4ms['elevator_rad'], 6)} rad ({_f(math.degrees(trim_4ms['elevator_rad']), 0)}"
         f" deg). Source: `{trim_4ms['source']}`. That record did not keep a trim at 5 m/s."),
        "",
        *_table(("Trim", "Pitch deg", "Elevator deg", "Health"), trims),
        "",
        ("The flap slope `d Fz / d delta` of the lattice of the stabiliser (N/rad) at the axis "
        "ends, on the reference engine through the captive solve of the trim, at the motion of "
        f"the factors trim at {_g(max(AXIS_SPEEDS_MS))} m/s of this run (surge {_f(nu[0], 4)}, "
        f"heave {_f(nu[2], 4)} m/s). Central: the difference of the trim (step 0.1 deg), one "
        "side outside the axis. Inside: one-sided, into the axis."),
        "",
        (f"Before R22: the coupled central slope at 0 deg was "
         f"{_f(probe['coupled_central_n_per_rad'], 2)} N/rad against "
         f"{_f(probe['coupled_inside_n_per_rad'], 2)} N/rad inside, at surge "
         f"{_f(probe['surge_ms'], 4)}, heave {_f(probe['heave_ms'], 4)} m/s. Source: "
         f"`{probe['source']}`; command: `{probe['command']}`. This run cannot measure it again "
         "(the code before R22 is not in this tree)."),
        "",
        *_table(("Mode", "Flap deg", "Central", "Inside", "Central / inside"), slopes),
        "",
        f"At {_g(past['factors']['flap_deg'])} deg: stabiliser `Fz` "
        f"{_f(past['factors']['fz_n'], 2)} N with factors, {_f(past['coupled']['fz_n'], 2)} N "
        "with coupled. The table lines there: factors \"" + "; ".join(
            past["factors"]["lines"]) + "\"; coupled \"" + "; ".join(
            past["coupled"]["lines"]) + "\".",
        "",
    ]


def _c10_measured(record: dict[str, Any], panel: str, value: str) -> dict[float, float]:
    """The digitised value of tank no. 1 (squares) at each test speed (the copy of the data
    file in the record)."""
    return {p["speed_fps_nearest_test"]: p[value]
            for p in record["c10"]["fig_10_points"][panel] if p["tank"] == 1}


def _c10_section(record: dict[str, Any]) -> list[str]:
    c10 = record["c10"]
    runs = c10["runs"]
    names = [name for name, _, _ in C10_RUNS if name in runs]  # the file sorts its keys
    free = c10["free_surface"]
    table = c10["table"]

    def by_speed(key: str, digits: int, measured: dict[float, float]) -> list[list[str]]:
        rows = []
        for k, fps in enumerate(c10["speeds_fps"]):
            speed = runs[names[0]]["speeds"][k]
            rows.append([f"{fps:g}", f"{speed['re'] / 1e6:.3f}",
                         *(_f(runs[n]["speeds"][k][key], digits) for n in names),
                         _f(measured[fps], digits) if fps in measured else "-"])
        return rows

    def spread(block: dict[str, Any], digits: int) -> str:
        return (f"{_f(block['mean'], digits)} ({_f(block['smallest'], digits)} to "
                f"{_f(block['largest'], digits)})")

    summary = []
    for name in names:
        fig_10, fig_7b = c10["fig_10"][name], c10["fig_7b"][name]
        summary.append([
            name, spread(fig_10["slope"]["difference"], 4),
            spread(fig_10["zero_lift"]["difference"], 2),
            f"{fig_7b['inside']} of {len(fig_7b['cells'])}",
            f"{_f(fig_7b['largest_below'], 3)} / {_f(fig_7b['largest_above'], 3)}"])
    held = sorted({p["re"] for run in c10["fig_10"].values() for panel in run.values()
                   for p in panel["points"] if p["held_at_end"]})
    residual = max(s["residual_max"] for n in names if n.startswith("coupled")
                   for s in runs[n]["speeds"])
    lines = sorted({line for n in names for s in runs[n]["speeds"] for line in s["health"]})
    notes: dict[str, list[str]] = {}
    for n in names:
        for s in runs[n]["speeds"]:
            for note in s["notes"]:
                where = notes.setdefault(note, [])
                where += [] if n in where else [n]
    points = c10["fig_10_points"]
    slopes = [p["a2_per_deg"] for p in points["slope"]]
    zeros = [p["alpha0_deg"] for p in points["zero_lift"]]
    band = c10["fig_7b_band"]
    widths = [high - low for low, high in band.values()]
    confidence = c10["table_confidence"]
    low_nodes = {setting: min(range(len(confidence["re"])), key=lambda i, s=setting:
                              confidence[s][i]) for setting in ("tripped", "free")}
    first = [f"{n}: slope {_f(runs[n]['speeds'][0]['slope_per_deg'], 4)} and "
             f"{_f(runs[n]['speeds'][1]['slope_per_deg'], 4)}, zero-lift angle "
             f"{_f(runs[n]['speeds'][0]['alpha0_deg'], 2)} and "
             f"{_f(runs[n]['speeds'][1]['alpha0_deg'], 2)} deg" for n in names]
    mesh = [c10["mesh"][f"{rings} x {strips}"] for rings, strips in C10_MESH]
    mesh_spread = 100 * max(abs(m["slope_per_deg"] / mesh[0]["slope_per_deg"] - 1) for m in mesh)
    header = ("Speed (fps)", "Re (1e6)", *names, "Fig. 10, tank no. 1")
    return [
        "## C10. wadlin1955: the foil of aspect ratio 10 (recorded, no band)",
        "",
        (f"Command: `{RUN} --parts c10`. The craft is `{c10['craft']}`: rectangular, aspect "
         "ratio 10, "
         f"chord {c10['chord_m']:.4f} m, NACA 64A412 from Table I of `wadlin1955`, no twist, no "
         "strut. The data are in "
         f"`{c10['data']}`: each point is read again from the figure image of the corpus "
         "(the data file gives the calibration of each figure, the pixels and the scatter). The "
         "section table is made by `scripts/make_tables.py` for 5 to 40 fps (key "
         f"`{table['key']}`, digest `{table['digest']}`, Reynolds axis "
         f"{_g(table['re_axis'][0])} to {_g(table['re_axis'][1])}, {table['tool']}; store "
         f"`{c10['store']}`). The jobs file is the job of `hs.tables_needed(craft, solve)` "
         "with the speed range 5 to 40 fps (`write_jobs`); the command of the table: "
         f"`{WRAP} pixi run -e tables make-tables <jobs file>`."),
        "",
        ("The cases: captive, reference engine, the water of tank no. 1 at 44 F (density "
         f"{_f(c10['density_kgm3'], 1)} kg/m3, viscosity {_g(c10['viscosity_m2s'], 4)} m2/s), so "
         "each speed has the Reynolds number of its square in Fig. 10. The mesh is "
         f"{c10['rings']} rings along the chord and {c10['strips']} strips at each speed (the "
         "time step of each speed gives one ring chord of travel). `CL` is the force of the "
         "craft normal to the flow over `q S`, S the plan area. The slope (per deg) and the "
         "zero-lift angle (deg) are the least-squares line of `CL` at incidence "
         f"{_g(c10['alpha_deg'][0])} to {_g(c10['alpha_deg'][-1])} deg in steps of 1 deg (no "
         "source for this window: `wadlin1955` reads its lines of Fig. 7). Runs: `lattice` (no "
         "correction), `factors` (part A) and `coupled` (part A then B), each with the "
         "`tripped` and the `free` transition of the table. The model of the report was "
         "polished stainless steel (no trip)."),
        "",
        ("Which values are measured: the Fig. 10 and Fig. 7(b) values are measured in the tank "
         "by `wadlin1955` and read from its figures here; the run values come from the solver "
         "in this run, with the free surface (below)."),
        "",
        "**Slope per deg against the Reynolds number**",
        "",
        *_table(header, by_speed("slope_per_deg", 4,
                                 _c10_measured(record, "slope", "a2_per_deg"))),
        "",
        "**Zero-lift angle (deg) against the Reynolds number**",
        "",
        *_table(header, by_speed("alpha0_deg", 2,
                                 _c10_measured(record, "zero_lift", "alpha0_deg"))),
        "",
        ("Fig. 10 column: the square of tank no. 1 at the same speed (the same Reynolds number), "
         "\"-\" where the square cannot be read (the zero-lift panel) or was not tested."),
        "",
        "**Each run against all the digitised points at 3.84 chords (both tanks)**",
        "",
        *_table(("Run", "Slope: run - Fig. 10, mean (smallest to largest)",
                 "Zero-lift angle: run - Fig. 10 (deg)",
                 "Fig. 7(b) cells inside the band", "Fig. 7(b) farthest below / above"),
                summary),
        "",
        ("The run is read at the Reynolds number of each point, linearly in `log10 Re`, and held "
         "at the end speed outside the speeds of the run"
         + (f" (Re {', '.join(_g(r) for r in held)})" if held else "") + f". Fig. 10 has "
         f"{len(slopes)} slope points and {len(zeros)} zero-lift points at 3.84 chords. The "
         f"measured points: slope {_f(min(slopes), 4)} to {_f(max(slopes), 4)} per deg, "
         f"zero-lift angle {_f(max(zeros), 2)} to {_f(min(zeros), 2)} deg; the reading "
         f"uncertainty is {_g(c10['fig_10_reading_uncertainty']['a2_per_deg'])} per deg and "
         f"{_g(c10['fig_10_reading_uncertainty']['alpha0_deg'])} deg (the data file gives the "
         "scatter). Fig. 7(b): the record keeps the band of the faired lines of the lift "
         f"panel, {_f(min(widths), 3)} to {_f(max(widths), 3)} in `CL` wide, and counts the "
         f"cells (the {len(c10['fig_7_speeds_fps'])} speeds of the lift panel x the "
         f"{len(c10['alpha_deg'])} incidences) inside it; the distance outside is in `CL`."),
        "",
        ("Free surface (stage 5): each run has the wave part (`free_surface=\"wave\"`, wave "
         f"table key `{free['wave_table_key'][:16]}`) with the quarter-chord point "
         f"{_g(free['depth_c'])} chords under calm water at each incidence (the incidence is "
         "the pitch of the pose, decision D3). This replaces "
         f"{free['replaces']}. The tank bottom is not in the model (deep water)."),
        "",
        ("Mesh check of the lattice slope at 20 fps: " + "; ".join(
             f"{m['chordwise']} rings x {m['strips']} strips: {_f(m['slope_per_deg'], 5)} per "
             f"deg, {_f(m['alpha0_deg'], 3)} deg" for m in mesh)
         + " (the first is the mesh of the runs; the slopes differ from it by "
         f"{_f(mesh_spread, 2)} % at most). Largest residual of part B: "
         f"{_g(residual, 2)}. Health lines of the runs: "
         + ("none." if not lines else "; ".join(f"\"{line}\"" for line in lines) + ".")),
        "",
        ("Build notes of the runs (the notes of the section table at the build, at each speed "
         "of the runs named; not in the health lines above): " + ("none." if not notes else
         "; ".join(f"\"{note}\" ({', '.join(where)})" for note, where in sorted(notes.items()))
         + ".") + " The lowest confidence of the table at each Reynolds node, incidence -4 to "
         "4 deg: " + "; ".join(
             f"{setting} " + ", ".join(f"{_f(c, 2)} at Re {_g(r)}" for r, c in zip(
                 confidence["re"], confidence[setting], strict=True))
             + f" (lowest at Re {_g(confidence['re'][low_nodes[setting]])})"
             for setting in ("tripped", "free"))
         + f". The two lowest speeds ({_g(c10['speeds_fps'][0])} and "
         f"{_g(c10['speeds_fps'][1])} fps) of each run: " + "; ".join(first) + "."),
        "",
    ]


def _c11_section(record: dict[str, Any]) -> list[str]:
    c11 = record["c11"]
    figures, table, geometry = c11["figures"], c11["table"], c11["geometry"]
    settings = c11["settings"]
    rows = []
    for label, key, digits, measured in (
            ("Slope per deg", "slope_per_deg", 4,
             f"{_f(figures['slope_per_deg'], 4)} (refit {_f(figures['refit_slope_per_deg'], 4)})"),
            ("Zero-lift angle (deg)", "alpha0_deg", 3, _f(figures["alpha0_deg"], 3)),
            ("`cl` at 0 deg, flap 0", "cl0", 4, _f(figures["cl0"], 4)),
            ("Flap slope per deg", "dcl_ddelta_per_deg", 4,
             (f"{_f(figures['dcl_ddelta_per_deg'], 4)} +- {_f(figures['dcl_ddelta_band'], 4)} "
              f"(refit {_f(figures['refit_dcl_ddelta_per_deg'], 4)})")),
            ("Flap efficiency `tau`", "tau", 3, _f(figures["tau"], 3))):
        rows.append([label, *(_f(settings[s][key], digits) for s in ("tripped", "free")),
                     measured])

    def spread(block: dict[str, Any]) -> str:
        return (f"{_f(block['mean'], 3)} ({_f(block['smallest'], 3)} to "
                f"{_f(block['largest'], 3)}), {len(block['points'])} points")

    points = [[name, *(spread(settings[s][key]) for s in ("tripped", "free"))]
              for name, key in (("Fig. 3.3.5-1 (incidence to 8 deg, flap 0)", "fig_3_3_5_1"),
                                ("Fig. 3.3.5-2 (incidence 0, flap -5 to 10 deg)",
                                 "fig_3_3_5_2"))]
    notes = sorted({note for s in settings.values() for note in s["notes"]})
    unknown = [f"{name}: incidence {_g(p['alpha_deg'])} deg, flap {_g(p['flap_deg'])} deg, "
               f"`cl` {_f(p['measured'], 3)} (sigma {p['sigma']}; {p['note']}), table - figure "
               + " / ".join(_f(settings[s][key]["unknown"][k]["difference"], 3)
                            for s in ("tripped", "free"))
               for name, key in (("Fig. 3.3.5-1", "fig_3_3_5_1"), ("Fig. 3.3.5-2", "fig_3_3_5_2"))
               for k, p in enumerate(settings["tripped"][key]["unknown"])]
    holes = c11["table_holes"]
    return [
        "## C11. grumman1965: the section NACA 64A309 with a 25 % flap (recorded, no band)",
        "",
        (f"Command: `{RUN} --parts c11`. No solver run: the values are the fit of part A "
         "(`fit_viscous_line`, incidence -4 to 4 deg, flap -5 to 5 deg) of the section table, "
         f"read at Re {_g(c11['re'])}, the Reynolds number of the figures. The table: hinge "
         f"{_g(c11['hinge_x_over_c'])} of the chord, flap {_g(c11['flap_deg'][0])} to "
         f"{_g(c11['flap_deg'][1])} deg, key `{table['key']}`, digest `{table['digest']}`, "
         f"Reynolds axis {_g(table['re_axis'][0])} to {_g(table['re_axis'][1])}, "
         f"{table['tool']}, with the hinge values of `scripts/xfoil_hinge.py` (ruling R24); "
         f"store `{c11['store']}`. When the store has no table, `--parts c11` writes the jobs "
         f"file and gives the command: `{WRAP} pixi run -e tables make-tables <jobs file>`. "
         "C11 reads no hinge value: the XFOIL sweeps that end (failed or nan) give holes in "
         f"`ch` only (empty values of the table: `ch` {holes['ch']}, `cl` {holes['cl']}, `cd` "
         f"{holes['cd']}, `cm` {holes['cm']})."),
        "",
        ("The geometry is estimated, not measured: the corpus has no ordinates of the 64A309. "
         f"{geometry['route']} Camber: {geometry['camber']} Thickness: {geometry['thickness']} "
         f"Cost: {geometry['cost'][0].lower()}{geometry['cost'][1:]}"),
        "",
        (f"The data are in `{c11['data']}`: each point is read again from the figure image of "
         "the corpus (the file gives the calibration of each figure and the scatter). The "
         "figure values are measured in the water tunnel (Baloga 1979, as `grumman1965` "
         "section 3.3.5 cites it): the printed lines of the figures, the refit of the "
         "digitised points with no cavitation, and the zero-lift angle and `tau` of the "
         "printed lines (`tau` = flap slope / slope). The table values are computed."),
        "",
        *_table(("Value", "Table, tripped", "Table, free", "Figures (printed line)"), rows),
        "",
        ("**The line of the table against each digitised point with no cavitation (`cl`; "
         "incidence up to 8 deg, the window of the refit)**"),
        "",
        *_table(("Figure", "Tripped: table - figure, mean (smallest to largest)",
                 "Free: table - figure"), points),
        "",
        ("Points that may have cavitation (not in the rows above; table - figure, tripped / "
         "free): " + ("none." if not unknown else "; ".join(unknown) + ".")),
        "",
        ("The line of the table is `cl = a (alpha - alpha0 + tau delta)`, with `a` the slope. "
         f"In `grumman1965`, {figures['other_fit']}. Fit "
         "notes of the table (confidence below 0.5 inside the window of the fit): "
         + ("none." if not notes else "; ".join(f"\"{note}\"" for note in notes) + ".")),
        "",
    ]


def _moved_section(record: dict[str, Any]) -> list[str]:
    found = record["moved"]
    against = found["against"]
    rows = [[item["path"], str(item["before"]), str(item["after"])]
            for item in found["values"]]
    medians = [[label, _g(value["before"], 4) if value["before"] is not None else "-",
                _g(value["after"], 4)] for label, value in found["c8_p50"].items()]
    started = [label for label, value in found["c8_p50"].items()
               if value["before_started_from_factors"]]
    return [
        f"## What moved against the record of {against}",
        "",
        f"The values of C4, C7 and C9 of this run against the record file of {against}, at the "
        "12 significant digits of the file (the wall times and the list of the residual of "
        "each step are not compared; its largest value and its median are). "
        + (f"{len(rows)} values moved:" if rows else "No value moved.")
        + f" Lines of a flap outside the axis of its table in C4, C7 and C9 of this run: "
        f"{found['flap_outside_lines']}. R22 changes part B only past the flap axis, so a value "
        "with no flap past the axis cannot move.",
        "",
        *(_table(("Value", "Before", "After"), rows) + [""] if rows else []),
        "C8 medians (ms; a time of the machine, not a value of the solver):",
        "",
        *_table(("Case", "Before", "After"), medians),
        "",
        *([f"In {against} the trim of " + ", ".join(started) + " started from the factors trim "
           "(its trim from zero failed). In this run it starts from zero.", ""]
          if started else []),
    ]


def _run_line(version: dict[str, Any]) -> str:
    """The run of a part: the commit, the files that differ from it, the date, the GPU, the
    load."""
    changed = version["changed"] + version["new"]
    return (f"The run: commit {version['commit']}"
            + (f" with the changes of the commit of this record ({', '.join(changed)})"
               if changed else "") + f", {version['date']}, GPU {version['gpu']}, load average "
            f"{_f(version['load_average'][0], 2)}.")


def page(record: dict[str, Any]) -> str:
    """The page `docs/validation/lift.md`, made from the record only."""
    lines = [
        "# The lift corrections: the record of checks C4 to C11",
        "",
        ("This page is made by `scripts/validate_lift.py` from `docs/validation/lift.json`. Do "
        "not edit it by hand: `pixi run python scripts/validate_lift.py --page`. The design is "
        "`docs/superpowers/specs/2026-12-08-lift-corrections-design.md` (section 6.4 for the "
        "checks, section 7 decision D5 for the bands). C1 to C3 are tests of the plan."),
        "",
        ("Each value on this page is measured by a run, except the values that a section names "
         "as read from a figure or as estimated. Each section gives the command and the run "
         "that made it (each part can run alone: `--parts`)."),
        "",
        ("Bands (decision D5): C6 `RUN_BAND` 1e-4; C8 4 ms; the residual of part B 0.005 in `cl` "
        "(a health line). C4, C5, C9, C10 and C11 are records with no band. The test "
        "`tests/validation/test_lift_record.py` reads the record file and checks the bands."),
        "",
    ]
    for key, make in (("c4", _c4_section), ("c5", _c5_section), ("c6", _c6_section),
                      ("c7", _c7_section), ("c8", _c8_section), ("c9", _c9_section),
                      ("stall", _stall_section), ("axis", _axis_section),
                      ("c10", _c10_section),
                      ("c11", _c11_section),
                      ("moved", _moved_section)):
        if key in record:
            made = make(record)
            if "version" in record[key]:
                made[2:2] = [_run_line(record[key]["version"]), ""]
            lines += made
    return "\n".join(lines).rstrip("\n") + "\n"


# The run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--parts", nargs="+", choices=PARTS, default=list(PARTS))
    parser.add_argument("--store", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--coarse", action="store_true")
    parser.add_argument("--page", action="store_true")
    parser.add_argument("--against", default=None,
                        help="the commit of the record file that `moved` compares with (default: "
                             "the last commit of docs/validation/lift.json)")
    args = parser.parse_args(argv)
    if args.page:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
        return 0
    if args.coarse and args.out is None:
        parser.error("--coarse writes a test file only: give --out")
    out = RECORD if args.out is None else args.out
    record: dict[str, Any] = json.loads(out.read_text()) if out.exists() else {}
    every = set(args.parts) == set(PARTS) and args.out is None
    if every:
        record.pop("moved", None)
    record.pop("version", None)  # the run is kept in each part
    run = _version()
    makers: dict[str, Callable[[], dict[str, Any]]] = {
        "c8": lambda: c8_step_time(args.store, args.coarse),
        "c4": lambda: c4_a_against_b(args.coarse),
        "c5": c5_table_slopes,
        "c6": c6_twins,
        "c7": lambda: c7_free_flights(args.coarse),
        "c9": lambda: c9_kitefoil(args.coarse),
        "axis": axis_flap_slope,
        "stall": past_stall,
        "c10": lambda: c10_wadlin(args.store),
        "c11": lambda: c11_flap_section(args.store),
    }
    failed = []
    for part in PARTS:
        if part not in args.parts:
            continue
        start = time.perf_counter()
        try:
            record[part] = makers[part]()
            record[part]["wall_s"] = time.perf_counter() - start
            record[part]["version"] = run
        except Exception:  # noqa: BLE001 - each failed part is named at the end
            traceback.print_exc()
            failed.append(part)
            continue
        print(f"{part}: done in {time.perf_counter() - start:.1f} s", flush=True)
        _write(out, record)
    if every:
        against = args.against or subprocess.run(
            ["git", "log", "-1", "--format=%h", "--", str(RECORD)], cwd=ROOT,
            capture_output=True, text=True, check=True).stdout.strip()
        shown = subprocess.run(["git", "show", f"{against}:docs/validation/lift.json"], cwd=ROOT,
                               capture_output=True, text=True, check=True).stdout
        record["moved"] = moved(json.loads(shown), json.loads(json.dumps(rounded(record))),
                                against)
    _write(out, record)
    if args.out is None:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
    if failed:
        print(f"failed parts: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
