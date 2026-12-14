"""Measure the step time of the Warp engine in a sea on two bases, and write the record page.

    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run python scripts/measure_sea_step.py [--runs 3] [--steps 1000] [--out FOLDER] \
        [--store FOLDER] [--page]

The case is the MiniPOC at 6 m/s (lift factors, `free_surface="wave"`, body held at 0.15 m, step
5 ms). The body is held, so the only motion is the wave plane of the sea.

The basis `engine.step` (the device step alone; the host work of the sea in series is not in the
time): each run makes 100 warm steps, then `--steps` counted steps. Six cases, `--runs` runs of
each:

- `no sea`: calm water, the held pose. The rule never fires; the time is the step time with a
  kernel that has nothing to do.
- `450 x0.5`, `450 x1`, `450 x2`: a wind sea (0.2 m, 2.5 s, from 0 deg) and a swell (0.1 m, 4 s,
  from 40 deg), seed 1; 450 components; the heights are scaled by 0.5, 1 and 2. `450 x1` is the
  gate case of the design.
- `675 x1`: the same and a swell (0.1 m, 5 s, from 200 deg); 675 components.
- `calm heave`: calm water, a heave of 120 mm at 1 Hz of the held pose. 1000 counted steps, no
  warm steps (the held state is warm after the build).

For each run: the steps that ran again (a line of `PRECONDITIONER_MADE_AGAIN_KIND`, the kind of
`PRECONDITIONER_LINE`, in the health lines of the step), the steps with a block made and no
second run (`blocks_made > 0`, no line), the steps left outside `RESIDUAL_BAND`, the median, the
99th percentile and the largest step time, and the largest lag behind real time (the running
sum of step time minus 5 ms, never below 0).

The basis `sim.advance` (check S1 of the sea design, the verdict of record of D1; plan C of stage
6, ruling C10): the state of the trim with the six velocities held (`sim.state(trim,
held=...)`; the MiniPOC has no controller before stage 7), 100 warm steps, then `--steps` steps
timed around `sim.advance(state, command, sea=sea)`, with the host work of the sea in series. One
simulator for each run, a new state for each case. Four cases (`ADVANCE_CASES`): `no sea`, `225`
(the wind sea alone), `450` (the gate case) and `675`. For each run: the median, the 99th
percentile and the largest step time, the largest lag, the steps that ran again (a line of
`PRECONDITIONER_MADE_AGAIN_KIND` in `Outputs.health_lines`), the steps with a line of
`SOLVE_RESIDUAL_KIND`, and the faults (steps with `Outputs.stepped` False, warm steps too).

`--out FOLDER` also writes `sea_step_time.json` there (the key `advance` holds the basis
`sim.advance`). `--store FOLDER` is the store of the kept trims of `measure_step` (default
`STORE`, `~/claude-scratch/2026-12-07/step-time/kept`). The page
`docs/validation/sea_step_time.md` is written only with the default `--runs` and `--steps`, or
with `--page`: a short run does not replace the record. Each number of the page is measured on
this machine; the numbers of `main` before the change come from section 4 of the design
`docs/superpowers/specs/2026-12-12-preconditioner-on-device-design.md` (prototype, 3 runs).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure_step

STORE = Path.home() / "claude-scratch/2026-12-07/step-time/kept"
PAGE = ROOT / "docs" / "validation" / "sea_step_time.md"
HEIGHT_M = 0.15
WARM = 100
HEAVE_M = 0.12
HEAVE_HZ = 1.0
RUNS = 3
STEPS = 1000
# The gate case and the band of D1 (design section 7, approved by Denis 2026-12-13).
GATE_CASE = "450 x1"
ADVANCE_GATE = "450"
# Reported with the three parts of the band, not gated (decision of Denis 2026-12-12).
ADVANCE_REPORTED = "675"
# (name, sea or None) of the basis `sim.advance`; the sea names are those of `_seas`.
ADVANCE_CASES: tuple[tuple[str, str | None], ...] = (
    ("no sea", None), ("225", "225"), ("450", "450"), ("675", "675"))
BAND_MEDIAN_MS = 4.0
BAND_STEP_MS = 10.0
BAND_LAG_MS = 10.0
# (name, sea or None, scale, heave m); the sea names are those of `_seas`.
CASES: tuple[tuple[str, str | None, float, float], ...] = (
    ("no sea", None, 1.0, 0.0),
    ("450 x0.5", "450", 0.5, 0.0),
    ("450 x1", "450", 1.0, 0.0),
    ("450 x2", "450", 2.0, 0.0),
    ("675 x1", "675", 1.0, 0.0),
    ("calm heave", None, 1.0, HEAVE_M),
)
# The count of components of each sea of `_seas` (the gate case is the 450).
COMPONENTS = {"225": 225, "450": 450, "675": 675}
# Section 4 of the design: the prototype counts and times (3 runs), and `main` before the change.
# (steps that ran again, worst step ms, largest lag ms)
MAIN_BEFORE = {
    "450 x1": (31, 151.0, 1529.0),
    "450 x2": (114, 186.0, 8209.0),
    "675 x1": (54, 170.0, 2999.0),
    "calm heave": (10, 131.0, 126.0),
}
PROTOTYPE = {
    "450 x1": (10, 7.5, 2.5),
    "450 x2": (21, 8.2, 3.2),
    "675 x1": (15, 7.6, 2.6),
    "calm heave": (10, 6.9, 1.9),
}


def _seas() -> dict[str, Any]:
    import hydrosandbox as hs

    wind, swell = hs.WindSea(0.2, 2.5, from_deg=0.0), hs.Swell(0.1, 4.0, from_deg=40.0)
    return {
        "225": hs.Sea.of(wind, seed=1),
        "450": hs.Sea.of(wind, swell, seed=1),
        "675": hs.Sea.of(wind, swell, hs.Swell(0.1, 5.0, from_deg=200.0), seed=1),
    }


def _build(total: int, store: Path) -> SimpleNamespace:
    """The held MiniPOC case (kept trims in `store`): warm 100 steps with `sim.advance`, then the
    engine, the held flow state, the pose and the sea frames of `total` steps (as the study of the
    brief)."""
    import hydrosandbox as hs
    from hydrosandbox.sea import SeaFrame
    from hydrosandbox.sim.body import rotation
    from hydrosandbox.solver.device.step import DeviceEngine
    from hydrosandbox.solver.sea_step import fit_points

    ((_, case),) = measure_step._minipoc(store, [6.0], "factors", "wave", HEIGHT_M)
    sim, trim = case.sim, case.trim
    held = (hs.flight.surge, hs.flight.sway, hs.flight.heave,
            hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate)
    state, command = sim.state(trim, held=held), sim.command(trim)
    seen: dict[str, Any] = {}
    real_start = DeviceEngine.start

    def spy(self: Any, flow: Any, nu: Any, angles: Any, *rest: Any, **keywords: Any) -> Any:
        seen.update(engine=self, flow=flow, nu=np.array(nu, dtype=np.float64),
                    angles=dict(angles), pose=keywords.get("pose"))
        return real_start(self, flow, nu, angles, *rest, **keywords)

    DeviceEngine.start = spy  # type: ignore[method-assign]
    try:
        for _ in range(WARM):
            sim.advance(state, command, outside=case.outside)
    finally:
        DeviceEngine.start = real_start  # type: ignore[method-assign]
    engine = seen["engine"]
    layout, dt_s = engine._layout, engine._settings.dt_s
    turn = rotation(np.asarray(state._attitude, dtype=np.float64))
    earth = turn @ seen["nu"][:3]
    place = np.array(state._position, dtype=np.float64)
    points, weights = fit_points(layout)
    frames = [SeaFrame(place + earth * n * dt_s, turn, n * dt_s) for n in range(total)]
    return SimpleNamespace(engine=engine, flow=seen["flow"], nu=seen["nu"],
                           angles=seen["angles"], pose=seen["pose"], frames=frames,
                           points=points, weights=weights, dt_s=dt_s)


def _lag_ms(wall_ms: np.ndarray, dt_ms: float) -> float:
    lag, worst = 0.0, 0.0
    for value in wall_ms:
        lag = max(0.0, lag + float(value) - dt_ms)
        worst = max(worst, lag)
    return worst


def run_case(name: str, sea_name: str | None, scale: float, heave_m: float,
             steps: int, store: Path) -> dict[str, Any]:
    """One run of one case: `WARM` warm steps (none for the heave) and `steps` counted steps."""
    from hydrosandbox.solver.device.compare import RESIDUAL_BAND
    from hydrosandbox.solver.device.step import DeviceStepOutput
    from hydrosandbox.solver.sea_step import sea_steps
    from hydrosandbox.solver.surface import PRECONDITIONER_MADE_AGAIN_KIND, pose_of

    warm = 0 if heave_m else WARM
    total = warm + steps
    ns = _build(total, store)
    engine = ns.engine
    made = None
    if sea_name is not None:
        sea = _seas()[sea_name]
        sea = sea.scaled(scale) if scale != 1.0 else sea
        if len(sea) != COMPONENTS[sea_name]:
            raise ValueError(
                f"case {name!r}: the sea has {len(sea)} components, not {COMPONENTS[sea_name]}"
            )
        made = sea_steps(sea, ns.frames, ns.points, ns.weights, "plane")
    z0, down = ns.pose.z0_m, np.asarray(ns.pose.down)
    pitch0, roll0 = float(-np.arcsin(down[0])), float(np.arctan2(down[1], down[2]))
    flow = engine.copy_state(ns.flow)
    wall, again, blocks, outside = [], [], [], []
    for n in range(total):
        if made is not None:
            pose, sea_step = made[n].plane, made[n]
        elif heave_m:
            pose = pose_of(-z0 + heave_m * np.sin(2 * np.pi * HEAVE_HZ * n * ns.dt_s),
                           roll0, pitch0)
            sea_step = None
        else:
            pose, sea_step = ns.pose, None
        started = time.perf_counter()
        if sea_step is None:
            out = engine.step(flow, ns.nu, ns.angles, pose=pose)
        else:
            out = engine.step(flow, ns.nu, ns.angles, pose=pose, sea=sea_step)
        elapsed = 1e3 * (time.perf_counter() - started)
        assert isinstance(out, DeviceStepOutput), out
        if n < warm:
            continue
        wall.append(elapsed)
        again.append(any(line.kind == PRECONDITIONER_MADE_AGAIN_KIND
                         for line in out.health_lines))
        blocks.append(out.blocks_made > 0)
        outside.append(not out.residual <= RESIDUAL_BAND)
    times = np.asarray(wall)
    ran_again = np.asarray(again)
    made_only = np.asarray(blocks) & np.logical_not(ran_again)
    result: dict[str, Any] = {
        "case": name,
        "steps": steps,
        "ran_again": int(ran_again.sum()),
        "block_no_rerun": int(made_only.sum()),
        "outside_band": int(np.sum(outside)),
        "median_ms": float(np.median(times)),
        "p99_ms": float(np.percentile(times, 99)),
        "max_ms": float(times.max()),
        "lag_ms": _lag_ms(times, 1e3 * ns.dt_s),
        "block_no_rerun_median_ms": float(np.median(times[made_only])) if made_only.any()
        else None,
        "block_no_rerun_max_ms": float(times[made_only].max()) if made_only.any() else None,
        "ran_again_steps": [int(i) for i in np.flatnonzero(ran_again)],
    }
    del engine, ns, flow
    return result


def _advance_sim(store: Path) -> tuple[Any, Any]:
    """The held MiniPOC case of the basis `sim.advance` (kept trims in `store`): (sim, trim)."""
    ((_, case),) = measure_step._minipoc(store, [6.0], "factors", "wave", HEIGHT_M)
    return case.sim, case.trim


def run_advance(name: str, sea_name: str | None, sim: Any, trim: Any, steps: int
                ) -> dict[str, Any]:
    """One run of one case on the basis `sim.advance`: a new state of the trim with the six
    velocities held, `WARM` warm steps, then `steps` steps timed around `sim.advance`."""
    import hydrosandbox as hs
    from hydrosandbox.solver.device.step import SOLVE_RESIDUAL_KIND
    from hydrosandbox.solver.surface import PRECONDITIONER_MADE_AGAIN_KIND

    sea = None
    if sea_name is not None:
        sea = _seas()[sea_name]
        if len(sea) != COMPONENTS[sea_name]:
            raise ValueError(
                f"case {name!r}: the sea has {len(sea)} components, not {COMPONENTS[sea_name]}"
            )
    held = (hs.flight.surge, hs.flight.sway, hs.flight.heave,
            hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate)
    state, command = sim.state(trim, held=held), sim.command(trim)
    faults = 0
    for _ in range(WARM):
        faults += not sim.advance(state, command, sea=sea).stepped
    wall, again, residual = [], 0, 0
    for _ in range(steps):
        started = time.perf_counter()
        out = sim.advance(state, command, sea=sea)
        wall.append(1e3 * (time.perf_counter() - started))
        again += any(line.kind == PRECONDITIONER_MADE_AGAIN_KIND for line in out.health_lines)
        residual += any(line.kind == SOLVE_RESIDUAL_KIND for line in out.health_lines)
        faults += not out.stepped
    times = np.asarray(wall)
    return {
        "case": name,
        "steps": steps,
        "median_ms": float(np.median(times)),
        "p99_ms": float(np.percentile(times, 99)),
        "max_ms": float(times.max()),
        "lag_ms": _lag_ms(times, 1e3 * sim.solve.dt_s),
        "ran_again": again,
        "residual_lines": residual,
        "faults": faults,
    }


def _git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True,
                          check=False).stdout.strip()


def machine() -> dict[str, str]:
    gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
                         capture_output=True, text=True, check=False).stdout.strip()
    import warp as wp

    return {"gpu": gpu.splitlines()[0] if gpu else "unknown", "warp": wp.config.version,
            "commit": _git("rev-parse", "--short", "HEAD"),
            "dirty": "yes" if _git("status", "--porcelain", "--", "src") else "no"}


def verdict(rows: list[dict[str, Any]], case: str = GATE_CASE) -> dict[str, Any]:
    """The band of D1 for `case` (default: the gate case of the basis `engine.step`), worst of
    the runs."""
    gate = [r for r in rows if r["case"] == case]
    worst = {"median_ms": max(r["median_ms"] for r in gate),
             "max_ms": max(r["max_ms"] for r in gate),
             "lag_ms": max(r["lag_ms"] for r in gate)}
    checks = {"median": worst["median_ms"] < BAND_MEDIAN_MS,
              "step": worst["max_ms"] <= BAND_STEP_MS,
              "lag": worst["lag_ms"] <= BAND_LAG_MS}
    return {"worst": worst, "checks": checks, "pass": all(checks.values())}


def advance_verdict(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The verdict of record of D1 (ruling P12 of plan C): the band of `verdict` for the gate case
    `ADVANCE_GATE` of the basis `sim.advance`, and 0 faults in its runs (a step with a fault makes
    no flow step, so its short time is not a timed step of the flow)."""
    found = verdict(rows, ADVANCE_GATE)
    faults = sum(r["faults"] for r in rows if r["case"] == ADVANCE_GATE)
    return {**found, "faults": faults, "pass": found["pass"] and faults == 0}


def _counts(rows: list[dict[str, Any]], key: str) -> str:
    values = [r[key] for r in rows]
    return str(values[0]) if len(set(values)) == 1 else " / ".join(str(v) for v in values)


def lines(*items: str) -> list[str]:
    return list(items)


def _band_lines(v: dict[str, Any]) -> list[str]:
    """The three parts of the band D1 of a `verdict`, one item each."""
    w, mark = v["worst"], {True: "met", False: "NOT met"}
    return lines(f"- median step under {BAND_MEDIAN_MS:g} ms: {w['median_ms']:.3f} ms, "
                 f"{mark[v['checks']['median']]};",
                 f"- no step above {BAND_STEP_MS:g} ms: largest {w['max_ms']:.2f} ms, "
                 f"{mark[v['checks']['step']]};",
                 f"- never more than {BAND_LAG_MS:g} ms behind real time: largest lag "
                 f"{w['lag_ms']:.2f} ms, {mark[v['checks']['lag']]}.")


def advance_section(rows: list[dict[str, Any]], runs: int, steps: int) -> list[str]:
    """The section of the basis `sim.advance`: each run, the verdict of record of D1 (the gate
    case) and the case `ADVANCE_REPORTED` with the three parts of the band."""
    out = lines(
        "## The basis `sim.advance` (S1, the verdict of record of D1)",
        "",
        "Each time is the wall time of one call `sim.advance(state, command, sea=sea)`: the sea "
        "step on the host (the frame, the plane fit, the rows), the host loads, the device step "
        "and the body update, in series. The body is held: the state of the trim with the six "
        "velocities held (`sim.state(trim, held=...)`, ruling C10 of plan C), because the "
        "MiniPOC has no controller before stage 7. Seas: `225` is the wind sea alone (0.2 m, "
        "2.5 s, from 0 deg, seed 1), `450` the wind sea and the swell of the gate case, `675` "
        f"the three systems of `675 x1`. {WARM} warm steps (not counted, a new state for each "
        f"case), then {steps} timed steps; one simulator for each of the {runs} runs.",
        "",
        "- `ran again`: steps with a line of the kind `preconditioner_made_again` "
        "(`PRECONDITIONER_LINE`) in `Outputs.health_lines`. `residual`: steps with a line of the "
        "kind `solve_residual`. `faults`: steps with `Outputs.stepped` False, warm "
        "steps too.",
        "",
        "| case | run | ran again | residual | faults | median (ms) | p99 (ms) | largest (ms) "
        "| lag (ms) |",
        "|---|---|---|---|---|---|---|---|---|",
    )
    for name, _ in ADVANCE_CASES:
        for i, r in enumerate(x for x in rows if x["case"] == name):
            out.append(f"| {name} | {i + 1} | {r['ran_again']} | {r['residual_lines']} | "
                       f"{r['faults']} | {r['median_ms']:.3f} | {r['p99_ms']:.2f} | "
                       f"{r['max_ms']:.2f} | {r['lag_ms']:.2f} |")
    gate, reported = advance_verdict(rows), verdict(rows, ADVANCE_REPORTED)
    out += lines("", "### Verdict of record (band D1, approved by Denis 2026-12-13)", "",
                 f"Gate case: the sea of 450 components, worst of the {runs} runs, basis "
                 "`sim.advance`.", "", *_band_lines(gate), "",
                 f"Faults in the gate case: {gate['faults']}. The verdict needs 0 faults: a step "
                 "with a fault is not a timed step of the flow. Verdict of record of D1: "
                 f"**{'PASS' if gate['pass'] else 'FAIL'}**. A band that fails stays as it is: "
                 "nothing is tuned.", "",
                 "The sea of 675 components (reported, not gated; decision of Denis "
                 f"2026-12-12), worst of the {runs} runs, against the same three parts:", "",
                 *_band_lines(reported), "")
    return out


def page(rows: list[dict[str, Any]], advance: list[dict[str, Any]], info: dict[str, str],
         runs: int, steps: int) -> str:
    names = [c[0] for c in CASES]
    out = lines(
        "# The step time of the Warp engine in a sea (the preconditioner made again on the "
        "device)",
        "",
        "Made by `scripts/measure_sea_step.py`. Do not edit: run the script again. Each number "
        "of the tables below is measured, on one machine, unless the text says estimate.",
        "",
        f"- Machine: {info['gpu']}; Warp {info['warp']}; code head {info['commit']} "
        f"(`src` changed since the head: {info['dirty']}).",
        f"- Case: MiniPOC, 6 m/s, lift factors, `free_surface=\"wave\"`, body held at "
        f"{HEIGHT_M} m, step 5 ms, {steps} counted steps, {runs} runs of each case. Each case "
        f"but `calm heave` (the sea cases and `no sea`) has {WARM} warm steps before the counted "
        "steps; they are not counted. The wave plane moves the foils in and out of the water, so "
        "the case is harsh.",
        "- Basis of the time in the sections before the last: `engine.step`, the device step "
        "alone. The verdict of record of D1 (check S1 of the sea design) is on the basis "
        "`sim.advance`, with the host work of the sea in series: the last section.",
        "- `ran again`: steps with a line of the kind `preconditioner_made_again` "
        "(`PRECONDITIONER_LINE`) in the health lines (a second run of the graph). `block, no "
        "rerun`: steps with a block made again in the first run and no second "
        "run. `outside band`: steps with a residual above `RESIDUAL_BAND` (1e-5) after the step.",
        "- `lag`: the running sum of (step time - 5 ms), never below 0; the largest value. "
        "`no sea` is calm water at the held pose. `calm heave` is calm water, heave of 120 mm at "
        "1 Hz, no warm steps.",
        "",
        "Command:",
        "",
        "```",
        "systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\",
        "    pixi run python scripts/measure_sea_step.py",
        "```",
        "",
        "## Each run",
        "",
        "| case | run | ran again | block, no rerun | outside band | median (ms) | p99 (ms) "
        "| largest (ms) | lag (ms) |",
        "|---|---|---|---|---|---|---|---|---|",
    )
    for name in names:
        for i, r in enumerate(x for x in rows if x["case"] == name):
            out.append(f"| {name} | {i + 1} | {r['ran_again']} | {r['block_no_rerun']} | "
                       f"{r['outside_band']} | {r['median_ms']:.3f} | {r['p99_ms']:.2f} | "
                       f"{r['max_ms']:.2f} | {r['lag_ms']:.2f} |")
    out += lines("", "## Against `main` before this change and against the prototype", "",
            "Today and prototype: section 4 of the design (3 runs of 1000 steps; the prototype "
            "time is the worst step of the 3 runs). This record: steps that ran again of each "
            "run (equal in all runs, or the 3 values), worst step and worst lag of the 3 runs.",
            "",
            "| case | ran again today | ran again, prototype | ran again, this record "
            "| worst step today / prototype / this record (ms) "
            "| lag today / prototype / this record (ms) |",
            "|---|---|---|---|---|---|")
    for name in names:
        mine = [r for r in rows if r["case"] == name]
        worst, lag = max(r["max_ms"] for r in mine), max(r["lag_ms"] for r in mine)
        if name in MAIN_BEFORE:
            b, p = MAIN_BEFORE[name], PROTOTYPE[name]
            out.append(f"| {name} | {b[0]} | {p[0]} | {_counts(mine, 'ran_again')} | "
                       f"{b[1]:g} / {p[1]:g} / {worst:.1f} | {b[2]:g} / {p[2]:g} / {lag:.1f} |")
        else:
            out.append(f"| {name} | new case | new case | {_counts(mine, 'ran_again')} | "
                       f"- / - / {worst:.1f} | - / - / {lag:.1f} |")
    out += lines("", "## Steps with a block made again and no second run", "",
            "The pivot search of the kernel runs on one thread of each block. The time of these "
            "steps includes its cost (with the read-back of the preconditioner to the host); it is "
            "not measured alone. Compare with the median step of the same case in the first "
            "table.",
            "", "| case | run | steps | median (ms) | largest (ms) |", "|---|---|---|---|---|")
    for name in names:
        for i, r in enumerate(x for x in rows if x["case"] == name):
            if r["block_no_rerun_median_ms"] is None:
                out.append(f"| {name} | {i + 1} | 0 | - | - |")
            else:
                out.append(f"| {name} | {i + 1} | {r['block_no_rerun']} | "
                           f"{r['block_no_rerun_median_ms']:.3f} | "
                           f"{r['block_no_rerun_max_ms']:.2f} |")
    v = verdict(rows)
    out += lines("", "## Band D1 on the basis `engine.step` (not the verdict of record)", "",
            f"Gate case: the sea of 450 components, scale 1, worst of the {runs} runs, basis "
            "`engine.step`.", "", *_band_lines(v), "",
            f"Result on this basis: {'PASS' if v['pass'] else 'FAIL'}. The verdict of record is "
            "on the basis `sim.advance` (the next section; ruling C10 of plan C). A band that "
            "fails stays as it is: nothing is tuned.", "")
    out += advance_section(advance, runs, steps)
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=RUNS)
    parser.add_argument("--steps", type=int, default=STEPS)
    parser.add_argument("--out", type=Path, default=None,
                        help="folder for the JSON (default: none)")
    parser.add_argument("--store", type=Path, default=STORE,
                        help="store of the kept trims of measure_step (default: %(default)s)")
    parser.add_argument("--page", action="store_true",
                        help="write the page also with other --runs or --steps")
    args = parser.parse_args()
    rows: list[dict[str, Any]] = []
    advance: list[dict[str, Any]] = []
    for name, sea_name, scale, heave in CASES:
        for run in range(args.runs):
            row = run_case(name, sea_name, scale, heave, args.steps, args.store)
            rows.append(row)
            print(f"{name} run {run + 1}: ran again {row['ran_again']}, block no rerun "
                  f"{row['block_no_rerun']}, outside {row['outside_band']}, median "
                  f"{row['median_ms']:.3f} p99 {row['p99_ms']:.2f} max {row['max_ms']:.2f} lag "
                  f"{row['lag_ms']:.2f} ms", flush=True)
    for run in range(args.runs):
        sim, trim = _advance_sim(args.store)
        for name, sea_name in ADVANCE_CASES:
            row = run_advance(name, sea_name, sim, trim, args.steps)
            advance.append(row)
            print(f"advance {name} run {run + 1}: ran again {row['ran_again']}, residual "
                  f"{row['residual_lines']}, faults {row['faults']}, median "
                  f"{row['median_ms']:.3f} p99 {row['p99_ms']:.2f} max {row['max_ms']:.2f} lag "
                  f"{row['lag_ms']:.2f} ms", flush=True)
        del sim, trim
    info = machine()
    if args.page or (args.runs, args.steps) == (RUNS, STEPS):
        PAGE.write_text(page(rows, advance, info, args.runs, args.steps))
    else:
        print(f"page not written ({args.runs} runs of {args.steps} steps; use --page)")
    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "sea_step_time.json").write_text(
            json.dumps({"machine": info, "rows": rows, "verdict": verdict(rows),
                        "advance": {"rows": advance,
                                    "verdict": advance_verdict(advance),
                                    "reported": verdict(advance, ADVANCE_REPORTED)}},
                       indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
