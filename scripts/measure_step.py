"""Measure the wall time of `sim.advance` at a held trim, and split it.

    pixi run python scripts/measure_step.py --store FOLDER --out FILE.json \
        [--craft minipoc boat kitefoil poc] [--speeds 6 4.5 8] [--steps 1000] [--warm 100] \
        [--lift factors] [--free-surface image --height-m H]

Each case builds a craft, solves its trim and holds the body velocities (so the flight does not
drift). It makes `--warm` steps, then times `--steps` steps with `time.perf_counter`. A second
pass of the same length splits the mean step into the graph (`wp.capture_launch` and a
synchronize), the inputs (`write_inputs`) and the other host work. The synchronize after the
launch stops the host work that `advance` does while the graph runs (lever H1, `start` and
`finish` of the engine), so the second pass is serial: graph + inputs + other is more than the
mean of the timed pass. `overlap` is the difference: the host time that the graph hides. It is
an upper estimate: the patched pass adds a synchronize and timers. The cases:

- `minipoc`: the craft file `vessels/minipoc/minipoc.py` with its kept tables, at each of
  `--speeds`. The propellers give the thrust. `--lift` sets `Solve.lift` of its solve (the lift
  corrections; default: the value of the craft file).
- `boat`: the reference boat at 6 m/s. A stand-in thrust comes from outside.
- `kitefoil`: the frozen typed kitefoil at 4 m/s, a stand-in thrust from outside.
- `poc`: the craft file `vessels/poc/poc.py` with its kept section tables (the store of
  `--store`, the folder of `HS_STORE_POC`), with the solve of the file and the trim of the run
  file `vessels/poc/plant.py`: 25 kt (12.861 m/s), pitch 0, the body origin 1.0 m above calm
  water, the two sides tied, yaw 0 (POC craft design 6.9 items 5 and 8). The free surface is
  that of the solve of the file. With `--craft poc` alone the script refuses `--speeds`,
  `--lift` and `--free-surface`, because they do not change this case. The propellers give the
  thrust. Its JSON case also gives the lift setting, the free surface, the height, the wave
  table (file and key, when the free surface is `"wave"`) and the counts of the bound rings, the
  strips and the wake rows; in a run of this case alone the top fields of the file give the same
  lift setting, free surface, height and wave table. It is not in the default of `--craft`: its
  store has no tables of the MiniPOC.

With no `--lift` the boat and the kitefoil have no section tables (the cases of the step-time
record `docs/validation/step_time.md`). With `--lift` they get their section tables, so that the
lift setting acts (check C8 of the lift corrections): the boat the tables of
`tests/data/tables/boat`, the kitefoil the tables of its frozen typed folder. The transition is
the default of `hs.Solve` (`tripped`).

`--free-surface` sets `Solve.free_surface` of the MiniPOC (free-surface design, stage 5; default
`"none"`). With a value that is not `"none"`, `--height-m` is needed: the height of the body
origin above calm water, a pin of the trim (stage 5 plan task 3); the state starts at that
height and each step runs at the pose of the state. Check S1 of the design measures the MiniPOC
at 6 m/s with `--lift factors --free-surface image` and a height that puts the strut tops 0.05 m
under the plane (plan ruling P1); stage 5 plan task 11 measures it again with `--free-surface
wave` at a ride height (`--height-m 0.15`). With `"wave"` the build reads the default wave table
(`wave_table.DEFAULT_FILE`, the full table), and the JSON gives its file and key. The boat and
the kitefoil take no free surface here.

The boat, the kitefoil and the POC run at their own trim speed only. One line is printed for
each case. The JSON has the step percentiles, the split, and the run (commit, load, GPU, Warp
version). Exit code 2: the kept tables of the MiniPOC or of the POC are missing (the message
gives the command).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CASES = ("minipoc", "boat", "kitefoil", "poc")
DEFAULT_CASES = ("minipoc", "boat", "kitefoil")
KNOT_MS = 1852.0 / 3600.0  # one knot in m/s (1852 m in one nautical mile, 3600 s in one hour)
POC_SPEED_MS = 25 * KNOT_MS  # the trim of `vessels/poc/plant.py` (POC craft design 6.9 item 5)
POC_HEIGHT_M = 1.0
MINIPOC_SPEEDS_MS = [6.0, 4.5, 8.0]
BOAT_SPEED_MS = 6.0
KITEFOIL_SPEED_MS = 4.0


def percentiles(ms: Sequence[float]) -> dict[str, float]:
    """The median, the 90th and the 99th percentile and the mean of `ms`, to 3 decimals."""
    values = np.asarray(ms, dtype=np.float64)
    return {
        "p50": round(float(np.percentile(values, 50)), 3),
        "p90": round(float(np.percentile(values, 90)), 3),
        "p99": round(float(np.percentile(values, 99)), 3),
        "mean": round(float(values.mean()), 3),
    }


class Case:
    """One case: a simulator, its trim, the wrench from outside (None: no wrench) and the facts
    that the JSON case also gives (None: no facts)."""

    def __init__(self, sim: Any, trim: Any, outside: Any, speed: float,
                 facts: dict[str, Any] | None = None) -> None:
        self.sim, self.trim, self.outside, self.speed = sim, trim, outside, speed
        self.facts = facts


def _minipoc(store_folder: Path, speeds: Sequence[float], lift: str | None,
             free_surface: str = "none", height_m: float | None = None
             ) -> list[tuple[str, Case]]:
    import hydrosandbox as hs
    from hydrosandbox.store import Store

    loaded = hs.load(ROOT / "vessels" / "minipoc" / "minipoc.py", params={})
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise ValueError("measure_step: the MiniPOC craft file has no solve")
    if lift is not None:
        solve = solve.with_(lift=lift)
    solve = solve.with_(free_surface=free_surface)
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=Store(store_folder), hulls=False)
    flap, yaw = craft.thing("flap_port", hs.Flap), craft.thing("yaw_port", hs.Joint)
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: flap.command,
        craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
        craft.thing("rake_stbd", hs.Joint).command: craft.thing("rake_port", hs.Joint).command,
        craft.part("prop_stbd", hs.Propeller).command:
            craft.part("prop_port", hs.Propeller).command,
    }
    problem = sim.trim_problem(motion=hs.STRAIGHT, ties=ties)
    found = []
    height = {} if height_m is None else {hs.flight.height: height_m}
    for speed in speeds:
        trim = problem.solve({hs.flight.speed: speed, flap.command: 0.0, yaw.command: 0.0,
                              **height})
        found.append((f"minipoc {speed:g} m/s", Case(sim, trim, None, speed)))
    return found


def _boat(lift: str | None) -> list[tuple[str, Case]]:
    import hydrosandbox as hs

    craft = hs.reference_boat()
    # "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
    solve = hs.Solve(dt_s=0.005, reference_speed_ms=BOAT_SPEED_MS, speed_range_ms=(4.0, 10.0),
                     free_surface="none")
    if lift is not None:
        solve = solve.with_(tables=hs.read_section_tables(ROOT / "tests" / "data" / "tables"
                                                          / "boat"), lift=lift)
    sim = hs.build(craft, hs.mesh(craft, solve), solve.with_(engine="warp"), hulls=False)
    pins = {
        hs.flight.speed: BOAT_SPEED_MS,
        craft.thing("flap_port", hs.Flap).command: 0.0,
        craft.thing("flap_stbd", hs.Flap).command: 0.0,
        craft.thing("yaw", hs.Joint).command: 0.0,
    }
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties={}).solve(pins)
    return [(f"boat {BOAT_SPEED_MS:g} m/s", Case(sim, trim, sim.thrust_of(trim), BOAT_SPEED_MS))]


def _kitefoil(store_folder: Path, lift: str | None) -> list[tuple[str, Case]]:
    import hydrosandbox as hs
    from hydrosandbox.store import Store

    folder = ROOT / "tests" / "data" / "crafts" / "kitefoil_typed"
    project = hs.Project.load(folder)
    craft, solve = project.craft, project.solve
    if lift is not None:
        solve = solve.with_(tables=hs.read_section_tables(folder / "tables"), lift=lift)
    made = hs.mesh_unchecked(craft, solve, store=Store(store_folder))
    sim = hs.build(craft, made, solve.with_(engine="warp"), hulls=False)
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties={}).solve({hs.flight.speed: KITEFOIL_SPEED_MS})
    return [(f"kitefoil {KITEFOIL_SPEED_MS:g} m/s",
             Case(sim, trim, sim.thrust_of(trim), KITEFOIL_SPEED_MS))]


def _poc(store_folder: Path) -> list[tuple[str, Case]]:
    import hydrosandbox as hs
    from hydrosandbox.sim.simulator import default_wake_length_m
    from hydrosandbox.solver.device.wake import wake_capacity
    from hydrosandbox.solver.reference.step import FlowSettings
    from hydrosandbox.store import Store

    loaded = hs.load(ROOT / "vessels" / "poc" / "poc.py", params={})
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise ValueError("measure_step: the POC craft file has no solve")
    made = hs.mesh(craft, solve)
    sim = hs.build(craft, made, solve, store=Store(store_folder), hulls=False)
    # The trim of the run file: the starboard command of each pair follows the port command.
    pairs = [(craft.thing(f"{name}_port"), craft.thing(f"{name}_stbd"))
             for name in ("flap", "yaw", "rake", "prop")]
    ties = {stbd.command: port.command for port, stbd in pairs}
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(
        {hs.flight.speed: POC_SPEED_MS, hs.flight.height: POC_HEIGHT_M, hs.flight.pitch: 0.0,
         pairs[1][0].command: 0.0})
    # The counts of the lattice (`scripts/poc_craft_record.py`, `mesh`) and the rows of the wake
    # buffer (`scripts/identification_record.py`, `wake_rows`).
    counts = [lattice.collocation.shape[:2] for lattice in made.lattices.values()]
    wake_length = (solve.wake_length_m if solve.wake_length_m is not None
                   else default_wake_length_m(sim.layout))
    settings = FlowSettings(dt_s=solve.dt_s, te_fraction=solve.te_fraction,
                            wake_length_m=wake_length, wake_core=solve.wake_core,
                            density_kgm3=solve.density_kgm3, free_wake_m=solve.free_wake_m)
    facts: dict[str, Any] = {
        "free_surface": solve.free_surface,
        "height_m": POC_HEIGHT_M,
        "lift": solve.lift,
        "dt_s": solve.dt_s,
        "bound_rings": int(sum(a * b for a, b in counts)),
        "strips": int(sum(a for a, _ in counts)),
        "wake_rows": wake_capacity(settings, solve.speed_range_ms[0]),
    }
    if solve.free_surface == "wave":
        from hydrosandbox.solver import wave_table

        facts["wave_table"] = {"file": str(wave_table.DEFAULT_FILE),
                               "key": wave_table.stored_key(wave_table.DEFAULT_FILE)}
    return [(f"poc {POC_SPEED_MS:g} m/s", Case(sim, trim, None, POC_SPEED_MS, facts))]


def measure(case: Case, warm: int, steps: int) -> dict[str, Any]:
    """The step percentiles and the split of `case`. The split is the mean of a second pass."""
    import warp as wp

    import hydrosandbox as hs
    import hydrosandbox.solver.device.step as step_module

    sim, trim, outside = case.sim, case.trim, case.outside
    held = (hs.flight.surge, hs.flight.sway, hs.flight.heave,
            hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate)
    state, command = sim.state(trim, held=held), sim.command(trim)
    for _ in range(warm):
        sim.advance(state, command, outside=outside)
    wall = []
    for _ in range(steps):
        start = time.perf_counter()
        sim.advance(state, command, outside=outside)
        wall.append(1e3 * (time.perf_counter() - start))

    clock = {"graph": 0.0, "inputs": 0.0}
    launch, write = wp.capture_launch, step_module.write_inputs

    def timed_launch(*args: Any, **kwargs: Any) -> None:
        start = time.perf_counter()
        launch(*args, **kwargs)
        wp.synchronize()
        clock["graph"] += time.perf_counter() - start

    def timed_write(*args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        result = write(*args, **kwargs)
        clock["inputs"] += time.perf_counter() - start
        return result

    wp.capture_launch, step_module.write_inputs = timed_launch, timed_write
    try:
        start = time.perf_counter()
        for _ in range(steps):
            sim.advance(state, command, outside=outside)
        total = (time.perf_counter() - start) / steps
    finally:
        wp.capture_launch, step_module.write_inputs = launch, write
    graph, inputs = clock["graph"] / steps, clock["inputs"] / steps
    timed = percentiles(wall)
    return {
        "speed_ms": case.speed,
        "percentiles": timed,
        "split": {
            "graph_ms": round(1e3 * graph, 3),
            "inputs_ms": round(1e3 * inputs, 3),
            "other_ms": round(1e3 * (total - graph - inputs), 3),
            "overlap_ms": round(1e3 * total - timed["mean"], 3),
        },
    }


def _run_record() -> dict[str, Any]:
    import warp as wp

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True, check=False).stdout.strip()
    return {"commit": commit, "load_average": list(os.getloadavg()),
            "gpu": wp.get_device().name, "warp": wp.config.version}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--store", type=Path, required=True, help="folder of the kept tables")
    parser.add_argument("--out", type=Path, required=True, help="the JSON file to write")
    parser.add_argument("--craft", nargs="+", choices=CASES, default=list(DEFAULT_CASES))
    parser.add_argument("--speeds", nargs="+", type=float, default=None,
                        help=f"speeds of the MiniPOC (m/s; default {MINIPOC_SPEEDS_MS})")
    parser.add_argument("--steps", type=int, default=1000)
    parser.add_argument("--warm", type=int, default=100)
    parser.add_argument("--lift", choices=("lattice", "factors", "coupled"), default=None,
                        help="Solve.lift of the MiniPOC (default: that of its craft file); "
                             "the boat and the kitefoil then get their section tables")
    parser.add_argument("--free-surface", choices=("none", "image", "wave"), default="none",
                        help="Solve.free_surface of the MiniPOC (the boat and the kitefoil take "
                             "none)")
    parser.add_argument("--height-m", type=float, default=None,
                        help="the height of the body origin above calm water, a pin of the "
                             "MiniPOC trim; needed with --free-surface other than none")
    args = parser.parse_args(argv)
    if args.free_surface != "none" and (args.height_m is None or args.craft != ["minipoc"]):
        parser.error("--free-surface needs --height-m and --craft minipoc only")
    if args.craft == ["poc"] and (args.speeds is not None or args.lift is not None):
        parser.error("--speeds and --lift do not change the case poc (its speed, trim and solve "
                     "are those of the craft file and the run file); do not give them")
    speeds = MINIPOC_SPEEDS_MS if args.speeds is None else args.speeds

    from hydrosandbox.errors import MissingKeys

    builders: dict[str, Callable[[], list[tuple[str, Case]]]] = {
        "minipoc": lambda: _minipoc(args.store, speeds, args.lift, args.free_surface,
                                    args.height_m),
        "boat": lambda: _boat(args.lift),
        "kitefoil": lambda: _kitefoil(args.store, args.lift),
        "poc": lambda: _poc(args.store),
    }
    document: dict[str, Any] = {"run": None, "lift": args.lift,
                                "free_surface": args.free_surface, "height_m": args.height_m,
                                "cases": {}}
    if args.free_surface == "wave":
        from hydrosandbox.solver import wave_table

        document["wave_table"] = {"file": str(wave_table.DEFAULT_FILE),
                                  "key": wave_table.stored_key(wave_table.DEFAULT_FILE)}
    for name in args.craft:
        try:
            cases = builders[name]()
        except MissingKeys as error:
            print(f"measure_step: {name}: the kept tables are missing.\n{error}", file=sys.stderr)
            return 2
        for label, case in cases:
            result = measure(case, args.warm, args.steps)
            result["craft"] = name
            result.update(case.facts or {})
            document["cases"][label] = result
            p, s = result["percentiles"], result["split"]
            print(f"{label}: p50 {p['p50']:.3f} p90 {p['p90']:.3f} p99 {p['p99']:.3f} "
                  f"mean {p['mean']:.3f} ms; graph {s['graph_ms']:.3f} inputs {s['inputs_ms']:.3f} "
                  f"other {s['other_ms']:.3f} overlap {s['overlap_ms']:.3f} ms", flush=True)
    if args.craft == ["poc"]:
        # The top fields tell the settings of the run: here those of the solve of the POC file.
        (poc_result,) = document["cases"].values()
        for key in ("lift", "free_surface", "height_m"):
            document[key] = poc_result[key]
        if "wave_table" in poc_result:
            document["wave_table"] = poc_result["wave_table"]
    document["run"] = _run_record()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(document, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
