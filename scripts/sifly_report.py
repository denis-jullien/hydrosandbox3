"""The reports of the SiFly record (SiFly design 8.7, 12 and 13; plan Task 8):

    HS_STORE=<SiFly store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run python scripts/sifly_report.py [--only NAME ...] [--json FILE]

`HS_STORE` names the folder of a store with the kept drag tables of the SiFly (T1 and T2; the
store of Task 7). Each report prints one or more markdown tables; `--json` also writes the
numbers. The run is the run file `vessels/sifly/plant.py` (T1, way C, the Warp engine, in a plain
process: the full wave table). No report has a pass band: no source gives one (design 8.7, 12);
the numbers are facts for the owner.

Reports (`--only`):

- `trim` (R-1, R-2): the trim of the run file (pitch, the panel command and its sign, the shaft
  speed, the counts of the solve), the first step from the trim (thrust, torque, power, advance
  ratio, the hydrodynamic `F_body` without thrust), the health lines of the trim and of 100
  steps from it (each text with the count of steps that have it), and the three trim values of
  fcs-sandbox2 (S2), comparison only: S2 is another solver.
- `ways` (R-3, design 8.7 and O12): way C and way A (`elevator_way_a = 1`), both panels at 0,
  +-5, +-10, +-20 deg, then the differential row +10 / -10; captive at the pitch of the way C
  trim, U 6 m/s, height 0.20 m, roll 0. A captive case has no propeller term: the shaft speed of
  the trim changes no value. The values and the panel moments: see `ways`.
- `sliver` (B14): the wake core radius in m of the trailing lines of each 1.9 mm sliver strip
  and of its two neighbours, and their strip loads at 0 deg.
- `step_time` (R-4): the median wall time of `sim.advance` and of `Plant.step` in calm water, T1
  (the run file) and T2 (`full_band = 1`, the same sensor suite), with the ratio
  `steps per period x step time / 50 ms`. The method of `gate_time` of `scripts/plant_gate.py`
  (`docs/validation/plant_node.md`, section 2): the free flight from the trim, 50 warm steps,
  480 timed steps, the median of each round, 3 rounds.
- `mast` (R-6): the side force of the mast at the trim and at 5 deg sideslip (captive).

Body axes: +x forward, +y starboard, +z down. A positive pitch moment is nose up (about +y). A
positive panel angle and a positive panel or joint moment turn the trailing edge down (about
+y).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CRAFT_FILE = ROOT / "vessels" / "sifly" / "sifly.py"
RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"
PERIOD_S = 0.05  # the controller period of the owner (design 5.11; the run file)
S2_TRIM = {"pitch_deg": 1.1297, "panel_deg": -3.0347, "shaft_revps": 36.432}
"""The trim of S2 (`P/results/plant_trim.json`, design 5.12): comparison only; S2 is another
solver, and its validation is not trusted (CLAUDE.md of the owner; design C6)."""
WAYS_DEG = (0.0, 5.0, -5.0, 10.0, -10.0, 20.0, -20.0)
"""The panel angles of design 8.7, deg (both panels at the same angle)."""
DIFFERENTIAL_DEG = (10.0, -10.0)
"""The differential row of design O12: port +10 deg, starboard -10 deg."""
SLIVER_WIDTH_M = 0.005
"""A strip narrower than this is a sliver: the chord steps at |y| 0.1425 to 0.1444 m give strips
1.9 mm wide (design 5.4.3); the next narrowest elevator strip is wider (a plain value of the
script, no source)."""
SIDESLIP_DEG = 5.0  # design R-6
TRIM_STEPS = 100  # the steps of the health count from the trim (the count of Task 7)
WARM, STEPS, ROUNDS = 50, 480, 3  # scripts/plant_gate.py (the method of `gate_time`)
FL: Any = None  # hs.flight, set in `main`


def _hs() -> Any:
    import hydrosandbox as hs

    return hs


# The simulators.


def _store() -> Any:
    from hydrosandbox.store import Store

    folder = os.environ.get("HS_STORE")
    if not folder:
        raise SystemExit("sifly_report: set HS_STORE to the folder of the SiFly store")
    return Store(Path(folder))


_RUN: list[Any] = []


def run_of() -> Any:
    """The run of the run file (loaded one time)."""
    if not _RUN:
        from hydrosandbox.plant import load_run

        _RUN.append(load_run(RUN_FILE))
    return _RUN[0]


def built(params: dict[str, float], *, sensors: Any = None) -> tuple[Any, Any]:
    """The craft of the craft file with `params` and its simulator with the store of `HS_STORE`
    (the solve of the file, the kept tables)."""
    hs = _hs()
    loaded = hs.load(CRAFT_FILE, params=params)
    craft, solve = loaded.craft, loaded.solve
    store = _store()
    jobs = hs.tables_needed(craft, solve, store=store)
    if jobs:
        raise SystemExit(f"sifly_report: the store has no tables for {params}: {len(jobs)} jobs "
                         "(make them by the path of Task 7: hs.write_jobs, then make-tables)")
    return craft, hs.build(craft, hs.mesh(craft, solve), solve, store=store, sensors=sensors)


def _panels(craft: Any) -> tuple[Any, Any]:
    """The two moved things `elevator_p` and `elevator_s` (panels in way C, joints in way A)."""
    return craft.thing("elevator_p"), craft.thing("elevator_s")


def _deg(value: float) -> float:
    return math.degrees(value)


def _table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def cell(value: Any) -> str:
        if isinstance(value, float):
            return f"{value:.6g}"
        return str(value)

    lines = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def _counts(lines_of_steps: Sequence[Sequence[str]]) -> list[tuple[str, int]]:
    """Each text with the count of steps that have it, in the order of the first step."""
    counts: Counter[str] = Counter()
    order: list[str] = []
    for texts in lines_of_steps:
        for text in dict.fromkeys(texts):
            if text not in counts:
                order.append(text)
            counts[text] += 1
    return [(text, counts[text]) for text in order]


# trim (R-1, R-2)


def report_trim() -> dict[str, Any]:
    hs = _hs()
    from hydrosandbox.health import texts

    run = run_of()
    sim, trim = run.simulator, run.trim
    craft = sim.craft
    panel_p, panel_s = _panels(craft)
    shaft = craft.thing("shaft", hs.Propeller)
    state, command = sim.state(trim), sim.command(trim)
    first = None
    step_texts: list[tuple[str, ...]] = []
    for n in range(TRIM_STEPS):
        out = sim.advance(state, command)
        if not out.stepped:
            raise SystemExit(f"sifly_report: step {n} from the trim did not step: {out.health}")
        if n == 0:
            first = out
        step_texts.append(tuple(out.health))
    assert first is not None
    load = first.loads.of(shaft)
    hydro = sum((first.loads.of(part).wrench_body + first.loads.of(part).viscous_wrench_body
                 for part in craft.lifting_parts()), np.zeros(6))
    hydro = hydro + first.loads.of(craft.part("pod", hs.Pod)).wrench_body
    result = {
        "pitch_deg": _deg(trim[FL.pitch]),
        "panel_p_deg": _deg(trim[panel_p.command]),
        "panel_s_deg": _deg(trim[panel_s.command]),
        "shaft_revps": float(trim[shaft.command]),
        "steps": int(trim.steps), "corrections": int(trim.corrections),
        "fall_back": bool(trim.fall_back), "conditioning": float(trim.conditioning),
        "weakest": str(trim.weakest),
        "thrust_n": float(load.thrust_n), "torque_nm": float(load.torque_nm),
        "power_w": float(load.power_w), "advance_ratio": float(load.advance_ratio),
        "hydro_f_body_n": [float(v) for v in hydro[:3]],
        "height_after_m": float(state[FL.height]),
        "pitch_after_deg": _deg(state[FL.pitch]),
        "density_kgm3": float(sim.solve.density_kgm3),
        "trim_health": list(texts(trim.health_lines)),
        "step_health": _counts(step_texts),
        "s2": S2_TRIM,
    }
    rows = [
        ("pitch, deg (positive: nose up)", result["pitch_deg"], S2_TRIM["pitch_deg"]),
        ("panel command elevator_p, deg (negative: trailing edge up)", result["panel_p_deg"],
         S2_TRIM["panel_deg"]),
        ("panel command elevator_s, deg (tied)", result["panel_s_deg"], S2_TRIM["panel_deg"]),
        ("shaft speed, rev/s", result["shaft_revps"], S2_TRIM["shaft_revps"]),
    ]
    print("### trim (R-1, R-2)\n")
    print(_table(("Value", "This trim", "S2 (comparison only; S2 is another solver)"), rows))
    print()
    print(_table(("Value", "This trim"), [
        ("march steps, corrections, fall back",
         f"{result['steps']}, {result['corrections']}, {result['fall_back']}"),
        ("conditioning (weakest unknown)", f"{result['conditioning']:.4g} ({result['weakest']})"),
        ("first step: thrust, N", result["thrust_n"]),
        ("first step: torque, N m", result["torque_nm"]),
        ("first step: shaft power, W", result["power_w"]),
        ("first step: advance ratio J", result["advance_ratio"]),
        ("first step: hydrodynamic F_body without thrust, N", "(" + ", ".join(
            f"{v:.6g}" for v in result["hydro_f_body_n"]) + ")"),
        (f"after {TRIM_STEPS} steps: height, m", result["height_after_m"]),
        (f"after {TRIM_STEPS} steps: pitch, deg", result["pitch_after_deg"]),
        ("water density of the solve, kg/m3", result["density_kgm3"]),
    ]))
    print("\nHealth lines of the trim:\n")
    for text in result["trim_health"]:
        print(f"- `{text}`")
    print(f"\nHealth lines of the {TRIM_STEPS} steps from the trim (count of steps):\n")
    for text, count in result["step_health"]:
        print(f"- {count} x `{text}`")
    result["tables"] = _table_confidences(sim)
    print("\nThe smallest NeuralFoil confidence of each kept drag table (`branch_of(table, "
          "setting).confidence_min`; the build gives a health line below 0.5, "
          "`drag_tables.CONFIDENCE_NOTE`):\n")
    print(_table(("Band", "Section", "Re nodes", "free", "tripped", "open low (tripped)"),
                 [(r["band"], r["section"], r["re_nodes"], r["free"], r["tripped"],
                   r["open_low"]) for r in result["tables"]]))
    print()
    return result


def _table_confidences(t1_sim: Any) -> list[dict[str, Any]]:
    """The smallest confidence of the free and the tripped setting of each kept table of T1 (the
    run file) and T2 (`full_band = 1`)."""
    from hydrosandbox.solver.drag_tables import branch_of

    rows = []
    for band, sim in (("T1", t1_sim), ("T2", built({"full_band": 1})[1])):
        for table in sim.solve.tables:
            free, tripped = branch_of(table, "free"), branch_of(table, "tripped")
            rows.append({"band": band, "section": table.name, "re_nodes": len(table.re),
                         "free": round(free.confidence_min, 3),
                         "tripped": round(tripped.confidence_min, 3),
                         "open_low": f"{int(tripped.open_low.sum())}/{tripped.open_low.size}"})
    return rows


# ways (R-3)


@dataclasses.dataclass
class Way:
    """One way of the elevator: the craft, its simulator, the elevator parts, the two moved
    things and the trim problem (for `settle`)."""

    name: str
    craft: Any
    sim: Any
    elevator: tuple[Any, ...]
    moved: tuple[Any, Any]
    problem: Any


def _ways() -> tuple[Way, Way]:
    hs = _hs()
    run = run_of()
    sim_c = run.simulator
    craft_c = sim_c.craft
    craft_a, sim_a = built({"elevator_way_a": 1})
    ways = []
    for name, craft, sim, parts in (
            ("C", craft_c, sim_c, ("elevator",)),
            ("A", craft_a, sim_a, ("elevator_centre", "elevator_panel_p", "elevator_panel_s"))):
        moved = _panels(craft)
        problem = sim.trim_problem(motion=hs.STRAIGHT, ties={moved[1].command: moved[0].command})
        ways.append(Way(name, craft, sim, tuple(craft.part(p) for p in parts), moved, problem))
    return ways[0], ways[1]


def _case_nu(pitch: float, speed: float, sideslip: float = 0.0) -> np.ndarray:
    """The body velocities of a straight level path at `speed`, `pitch` and `sideslip` (rad):
    the onset turned by the pitch about +y and by the sideslip about +z, so the earth vertical
    velocity is 0 (decision D3 of the free-surface design)."""
    return np.array([speed * math.cos(pitch) * math.cos(sideslip), speed * math.sin(sideslip),
                     speed * math.sin(pitch) * math.cos(sideslip), 0.0, 0.0, 0.0])


def _captive(sim: Any, nu: np.ndarray, angles: dict[Any, float], height: float,
             pitch: float) -> Any:
    hs = _hs()
    velocities = (FL.surge, FL.sway, FL.heave, FL.roll_rate, FL.pitch_rate, FL.yaw_rate)
    return sim.captive(hs.Captive(dict(zip(velocities, nu.tolist(), strict=True)), angles,
                                  pose={FL.height: height, FL.pitch: pitch}))


def _settled_step(way: Way, nu: np.ndarray, angles: dict[Any, float], height: float,
                  pitch: float) -> tuple[Any, int]:
    """The step of the Warp engine after a march from a new state is settled at `nu`, `angles`
    and the pose (`sim.trim.settle`, the settle rule of the trim): the step and the count of
    steps of the march."""
    from hydrosandbox.sim.trim import context_of, settle
    from hydrosandbox.sim.water import Calm
    from hydrosandbox.solver.surface import pose_of

    context = context_of(way.problem)
    state = context.engine.new_state()
    pose = pose_of(height, 0.0, pitch)
    settled = settle(way.problem, state, nu, angles, pose)
    wired = {s: v for s, v in angles.items() if s in way.problem.wired}
    step = context.engine.step(state, nu, wired, Calm(pose))
    if step.part_wrench is None:
        raise SystemExit(f"sifly_report: way {way.name}: the step after the settle has a fault")
    return step, int(settled.steps)


def _part_index(way: Way, part: Any) -> int:
    return [p.name for p in way.craft.lifting_parts()].index(part.name)


def _panel_moments(way: Way, step: Any) -> tuple[list[float], list[float]]:
    """The moment of the water on each panel about its pivot line (way C, `flap_moment_nm`, the
    lattice only) or on each panel foil about its joint axis (way A: `(M_o - a x F) . e` of the
    lattice wrench of the part, the flow term of `Outputs.joint_load_of` with no viscous part),
    N m, positive toward a positive angle; and the viscous part of way A (zero in way C: a panel
    has no section hinge table, L14)."""
    if way.name == "C":
        lay = way.sim.layout
        rows = [lay.flap_signals.index(thing.angle) for thing in way.moved]
        return [float(step.flap_moment_nm[r]) for r in rows], [0.0, 0.0]
    lattice, viscous = [], []
    for joint, part_name in zip(way.moved, ("elevator_panel_p", "elevator_panel_s"), strict=True):
        index = _part_index(way, way.craft.part(part_name))
        place = np.asarray(joint.at_m, dtype=np.float64)
        axis = np.asarray(joint.axis, dtype=np.float64)
        axis = axis / np.linalg.norm(axis)
        for out, wrench in ((lattice, step.part_wrench),
                            (viscous, None if step.drag is None else step.drag.part_wrench)):
            if wrench is None:
                out.append(0.0)
                continue
            w = np.asarray(wrench[index], dtype=np.float64)
            moment = w[3:] - np.cross(place, w[:3])
            out.append(float(moment @ axis))
    return lattice, viscous


def _strip_rows(way: Way) -> list[tuple[str, int, int]]:
    """The strips beside each sliver: (label, part index, strip index in the part). Way C: the
    wide strip of the centre and the wide strip of the panel beside each 1.9 mm sliver. Way A:
    the end strip of the centre and the root strip of the panel at |y| 0.1435 m."""
    lay = way.sim.layout
    out: list[tuple[str, int, int]] = []
    if way.name == "C":
        part = _part_index(way, way.elevator[0])
        strips = np.flatnonzero(lay.strip_part == part)
        width = lay.strip_width_m[strips]
        y = lay.strip_point[strips, 1]
        for k in np.flatnonzero(width < SLIVER_WIDTH_M):
            side = "port" if y[k] < 0 else "stbd"
            for j in (k - 1, k + 1):
                where = "panel" if abs(y[j]) > abs(y[k]) else "centre"
                out.append((f"{side} {where}", part, int(j)))
        return out
    centre = _part_index(way, way.elevator[0])
    strips = np.flatnonzero(lay.strip_part == centre)
    y = lay.strip_point[strips, 1]
    out.append(("port centre", centre, int(np.argmin(y))))
    out.append(("stbd centre", centre, int(np.argmax(y))))
    for side, name in (("port", "elevator_panel_p"), ("stbd", "elevator_panel_s")):
        index = _part_index(way, way.craft.part(name))
        strips = np.flatnonzero(lay.strip_part == index)
        y = lay.strip_point[strips, 1]
        out.append((f"{side} panel", index, int(np.argmin(np.abs(y)))))
    order = ("port centre", "port panel", "stbd centre", "stbd panel")
    return sorted(out, key=lambda row: order.index(row[0]))


def _strip_values(way: Way, result: Any, lift_dir: np.ndarray) -> dict[str, dict[str, float]]:
    lay = way.sim.layout
    out = {}
    for label, part, k in _strip_rows(way):
        strips = np.flatnonzero(lay.strip_part == part)
        force = np.asarray(result.loads.of(way.craft.lifting_parts()[part]).strip_force_n[k])
        width = float(lay.strip_width_m[strips[k]])
        lift = float(force @ lift_dir)
        out[label] = {"y_m": float(lay.strip_point[strips[k], 1]), "width_m": width,
                      "lift_n": lift, "lift_npm": lift / width}
    return out


def _way_row(way: Way, port_deg: float, stbd_deg: float, pitch: float, height: float,
             speed: float) -> dict[str, Any]:
    nu = _case_nu(pitch, speed)
    onset = nu[:3] / np.linalg.norm(nu[:3])
    lift_dir = np.array([math.sin(pitch), 0.0, -math.cos(pitch)])  # up, normal to the onset
    angles = {way.moved[0].angle: math.radians(port_deg),
              way.moved[1].angle: math.radians(stbd_deg)}
    result = _captive(way.sim, nu, angles, height, pitch)
    force = np.zeros(3)
    lattice = np.zeros(3)
    moment_cg = np.zeros(3)
    for part in way.elevator:
        about = result.wrench(part, about="cg")
        force = force + about.force_n
        moment_cg = moment_cg + about.moment_nm
        lattice = lattice + np.asarray(result.loads.of(part).wrench_body[:3])
    step, steps = _settled_step(way, nu, angles, height, pitch)
    moments, viscous = _panel_moments(way, step)
    settled_force = np.zeros(3)
    for part in way.elevator:
        settled_force = settled_force + np.asarray(step.part_wrench[_part_index(way, part)][:3])
    return {
        "lift_n": float(force @ lift_dir),
        "pitch_moment_cg_nm": float(moment_cg[1]),
        "roll_moment_cg_nm": float(moment_cg[0]),
        "yaw_moment_cg_nm": float(moment_cg[2]),
        "lattice_drag_n": float(-lattice @ onset),
        "section_drag_n": float(-(force - lattice) @ onset),
        "panel_moment_p_nm": moments[0], "panel_moment_s_nm": moments[1],
        "panel_viscous_p_nm": viscous[0], "panel_viscous_s_nm": viscous[1],
        "settled_lattice_lift_n": float(settled_force @ lift_dir),
        "captive_lattice_lift_n": float(lattice @ lift_dir),
        "settle_steps": steps,
        "strips": _strip_values(way, result, lift_dir),
        "health": list(result.health),
    }


def _difference(c: float, a: float) -> tuple[float, float]:
    """C minus A, and (C - A) / |A| (nan when A is 0)."""
    return c - a, (c - a) / abs(a) if a != 0.0 else float("nan")


def report_ways() -> dict[str, Any]:
    run = run_of()
    trim = run.trim
    pitch, height = trim[FL.pitch], trim[FL.height]
    speed = trim[FL.speed]
    way_c, way_a = _ways()
    cases = [(f"{d:+g}", d, d) for d in WAYS_DEG]
    cases.append((f"{DIFFERENTIAL_DEG[0]:+g} / {DIFFERENTIAL_DEG[1]:+g}", *DIFFERENTIAL_DEG))
    rows: dict[str, dict[str, Any]] = {}
    for label, port, stbd in cases:
        started = time.perf_counter()
        rows[label] = {way.name: _way_row(way, port, stbd, pitch, height, speed)
                       for way in (way_c, way_a)}
        print(f"ways {label}: {time.perf_counter() - started:.1f} s", file=sys.stderr, flush=True)
    keys = (("lift_n", "elevator lift, N"),
            ("pitch_moment_cg_nm", "pitch moment about the CG, N m"),
            ("lattice_drag_n", "lattice drag, N"),
            ("panel_moment_p_nm", "moment of elevator_p, N m"),
            ("panel_moment_s_nm", "moment of elevator_s, N m"))
    print("### ways (R-3)\n")
    print(f"Captive at pitch {_deg(pitch):.6g} deg (the way C trim), U {speed:g} m/s, height "
          f"{height:g} m, roll 0. Each cell: C, A, C - A, (C - A) / |A|.\n")
    head = ("Panels, deg", *(name for _, name in keys))
    table_rows = []
    for label, row in rows.items():
        cells = [label]
        for key, _ in keys:
            c, a = row["C"][key], row["A"][key]
            d, r = _difference(c, a)
            cells.append(f"{c:.5g}; {a:.5g}; {d:+.4g}; {r:+.3g}")
        table_rows.append(cells)
    print(_table(head, table_rows))
    print("\nSection drag, the viscous part of the panel foil moments of way A, the settled "
          "march and the health lines:\n")
    print(_table(("Panels, deg", "section drag C; A, N", "way A panel viscous p; s, N m",
                  "lattice lift: captive; settled, C", "lattice lift: captive; settled, A",
                  "settle steps C; A"), [
        (label, f"{row['C']['section_drag_n']:.5g}; {row['A']['section_drag_n']:.5g}",
         f"{row['A']['panel_viscous_p_nm']:.5g}; {row['A']['panel_viscous_s_nm']:.5g}",
         f"{row['C']['captive_lattice_lift_n']:.6g}; {row['C']['settled_lattice_lift_n']:.6g}",
         f"{row['A']['captive_lattice_lift_n']:.6g}; {row['A']['settled_lattice_lift_n']:.6g}",
         f"{row['C']['settle_steps']}; {row['A']['settle_steps']}")
        for label, row in rows.items()]))
    diff = rows[cases[-1][0]]
    print("\nDifferential row (O12), elevator moments about the CG, N m:\n")
    print(_table(("Way", "roll", "pitch", "yaw"), [
        (name, diff[name]["roll_moment_cg_nm"], diff[name]["pitch_moment_cg_nm"],
         diff[name]["yaw_moment_cg_nm"]) for name in ("C", "A")]))
    print("\nStrip lift beside each sliver (way C) or at the joint ends (way A), N/m (strip "
          "lift / strip width). Each cell: C; A; C - A; (C - A) / |A|.\n")
    labels = ("port centre", "port panel", "stbd centre", "stbd panel")

    def strip_cell(row: dict[str, Any], strip: str) -> str:
        c, a = row["C"]["strips"][strip]["lift_npm"], row["A"]["strips"][strip]["lift_npm"]
        difference, relative = _difference(c, a)
        return f"{c:.5g}; {a:.5g}; {difference:+.4g}; {relative:+.3g}"

    print(_table(("Panels, deg", *labels),
                 [(label, *(strip_cell(row, s) for s in labels)) for label, row in rows.items()]))
    first = rows[cases[0][0]]
    print("\nThe strips (y and width, m):\n")
    print(_table(("Strip", "C: y; width", "A: y; width"), [
        (s, f"{first['C']['strips'][s]['y_m']:.5g}; {first['C']['strips'][s]['width_m']:.4g}",
         f"{first['A']['strips'][s]['y_m']:.5g}; {first['A']['strips'][s]['width_m']:.4g}")
        for s in labels]))
    seen = Counter(text for row in rows.values() for way in row.values() for text in way["health"])
    print("\nHealth lines of the captive cases (count of cases of the 16):\n")
    for text, count in seen.items():
        print(f"- {count} x `{text}`")
    print()
    return {"pitch_deg": _deg(pitch), "height_m": height, "speed_ms": speed, "rows": rows}


# sliver (B14)


def report_sliver() -> dict[str, Any]:
    from hydrosandbox.sim.simulator import captive_solve, largest_span_m, wave_setup
    from hydrosandbox.solver.surface import pose_of

    run = run_of()
    sim, trim = run.simulator, run.trim
    craft = sim.craft
    lay = sim.layout
    solve = sim.solve
    pitch, height = trim[FL.pitch], trim[FL.height]
    nu = np.asarray(trim.nu, dtype=np.float64)
    angles = {thing.angle: 0.0 for thing in _panels(craft)}
    # The reference captive solve gives the core radius of each wake segment (the Warp result
    # holds no core); the core does not depend on the tables.
    solved = captive_solve(lay, solve, nu, angles, largest_span_m(lay),
                           pose=pose_of(height, 0.0, pitch), wave=wave_setup(lay, solve))
    core = np.asarray(solved.wake.core_m)
    corners = np.asarray(solved.wake.corners)
    result = _captive(sim, nu, angles, height, pitch)
    lift_dir = np.array([math.sin(pitch), 0.0, -math.cos(pitch)])
    elevator = craft.part("elevator")
    part = [p.name for p in craft.lifting_parts()].index("elevator")
    strips = np.flatnonzero(lay.strip_part == part)
    width = lay.strip_width_m[strips]
    forces = np.asarray(result.loads.of(elevator).strip_force_n)
    rows = []
    for k in np.flatnonzero(width < SLIVER_WIDTH_M):
        for j in (k - 1, k, k + 1):
            s = strips[j]
            lift = float(forces[j] @ lift_dir)
            rows.append({"strip": int(j), "role": "sliver" if j == k else "neighbour",
                         "y_m": float(lay.strip_point[s, 1]), "width_m": float(width[j]),
                         "wake_width_m": float(np.linalg.norm(corners[s, 1] - corners[s, 0])),
                         "core_1_m": float(core[s, 1]), "core_3_m": float(core[s, 3]),
                         "lift_n": lift, "lift_npm": lift / float(width[j])})
    print("### sliver (B14)\n")
    print(f"`wake_core` of the solve (delta_v, a fraction of the element width): "
          f"{solve.wake_core:g}. The radius of a trailing segment is delta_v / 2 x the width "
          "|c1 - c0| of its wake ring (the distance between the two trailing-edge corners, not "
          "the span width of the strip), the smaller width on a line that two strips of one part "
          "share (`straight_wake_core`, design 19.15). Captive at the trim pose, panels 0 deg.\n")
    print(_table(("Strip of elevator", "role", "y, m", "span width, m", "wake ring width, m",
                  "core radius seg 1, m", "core radius seg 3, m", "strip lift, N", "N/m"),
                 [(r["strip"], r["role"], r["y_m"], r["width_m"], r["wake_width_m"],
                   r["core_1_m"], r["core_3_m"], r["lift_n"], r["lift_npm"]) for r in rows]))
    print()
    return {"wake_core": float(solve.wake_core), "rows": rows}


# step_time (R-4)


def _timed(step: Callable[[], Any]) -> float:
    for _ in range(WARM):
        step()
    wall = []
    for _ in range(STEPS):
        started = time.perf_counter()
        step()
        wall.append(1e6 * (time.perf_counter() - started))
    return float(np.median(wall))


def _t2_run(run: Any) -> Any:
    """The run of T2: the craft file with `full_band = 1`, the sensor suite of the run file, the
    trim of the run file (design 5.12) and its states and controls."""
    hs = _hs()
    craft, sim = built({"full_band": 1}, sensors=run.simulator.sensors)
    panel_p, panel_s = _panels(craft)
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties={panel_s.command: panel_p.command}).solve(
        {FL.speed: run.trim[FL.speed], FL.height: run.trim[FL.height]})
    return dataclasses.replace(run, simulator=sim, trim=trim)


def report_step_time() -> dict[str, Any]:
    from hydrosandbox.plant import CommandMessage, Plant

    run_t1 = run_of()
    runs = {"T1": run_t1, "T2": _t2_run(run_t1)}
    medians: dict[str, dict[str, list[float]]] = {name: {"sim.advance": [], "Plant.step": []}
                                                   for name in runs}
    for r in range(ROUNDS):
        for name, run in runs.items():
            sim, trim = run.simulator, run.trim
            command = sim.command(trim)
            plant = Plant(run)
            message = CommandMessage(0.0, 0, 0, -1, tuple(c.name for c in command.values),
                                     tuple(float(v) for v in command.values.values()))
            refusal = plant.offer(message)
            if refusal is not None:
                raise SystemExit(f"sifly_report: the command of the trim was refused: {refusal}")
            medians[name]["Plant.step"].append(_timed(plant.step))
            state = sim.state(trim)
            medians[name]["sim.advance"].append(
                _timed(lambda s=state, c=command, m=sim: m.advance(s, c)))
            print(f"step_time round {r} {name}: {medians[name]['sim.advance'][-1]:.1f} us, "
                  f"Plant.step {medians[name]['Plant.step'][-1]:.1f} us", file=sys.stderr,
                  flush=True)
    out: dict[str, Any] = {}
    rows = []
    for name, run in runs.items():
        dt = run.simulator.solve.dt_s
        per_period = round(PERIOD_S / dt)
        item: dict[str, Any] = {"dt_s": dt, "steps_per_period": per_period,
                                "pitch_deg": _deg(run.trim[FL.pitch])}
        for what, values in medians[name].items():
            median = statistics.median(values)
            item[what] = {"medians_us": values, "median_us": median,
                          "ratio": per_period * median * 1e-6 / PERIOD_S}
            rows.append((name, what, f"{dt * 1e3:g}", per_period, f"{median:.1f}",
                         f"{min(values):.1f} to {max(values):.1f}",
                         f"{item[what]['ratio']:.3f}"))
        out[name] = item
    print("### step_time (R-4)\n")
    print(_table(("Band", "Call", "dt, ms", "steps per 50 ms", "median, us (3 rounds)",
                  "range of the 3 medians, us", "steps x median / 50 ms"), rows))
    print(f"\nT2 trim pitch {out['T2']['pitch_deg']:.6g} deg (T1 {out['T1']['pitch_deg']:.6g}).\n")
    return out


# mast (R-6)


def report_mast() -> dict[str, Any]:
    run = run_of()
    sim, trim = run.simulator, run.trim
    craft = sim.craft
    mast = craft.part("mast")
    pitch, height, speed = trim[FL.pitch], trim[FL.height], trim[FL.speed]
    angles = {thing.angle: trim.angles[thing.angle] for thing in _panels(craft)}
    rows, out = [], {}
    for label, beta in (("trim", 0.0), (f"sideslip {SIDESLIP_DEG:g} deg", SIDESLIP_DEG)):
        nu = _case_nu(pitch, speed, math.radians(beta))
        result = _captive(sim, nu, angles, height, pitch)
        lattice = np.asarray(result.loads.of(mast).wrench_body)
        viscous = np.asarray(result.loads.of(mast).viscous_wrench_body)
        about = result.wrench(mast, about="cg")
        total = result.wrench(None, about="cg")
        item = {"sway_ms": float(nu[1]), "mast_lattice_fy_n": float(lattice[1]),
                "mast_viscous_fy_n": float(viscous[1]), "mast_fy_n": float(about.force_n[1]),
                "mast_yaw_cg_nm": float(about.moment_nm[2]),
                "craft_fy_n": float(total.force_n[1]), "health": list(result.health)}
        out[label] = item
        rows.append((label, item["sway_ms"], item["mast_lattice_fy_n"], item["mast_viscous_fy_n"],
                     item["mast_fy_n"], item["mast_yaw_cg_nm"], item["craft_fy_n"]))
    print("### mast (R-6)\n")
    print(f"Captive at the trim pose (pitch {_deg(pitch):.6g} deg, height {height:g} m, the panel "
          f"angles of the trim), U {speed:g} m/s. Sideslip: sway = U sin(beta), positive: the "
          "body moves to starboard.\n")
    print(_table(("Case", "sway, m/s", "mast lattice F_y, N", "mast viscous F_y, N",
                  "mast F_y, N", "mast yaw moment about the CG, N m",
                  "all lifting parts and pods F_y, N"), rows))
    print()
    return out


REPORTS = {"trim": report_trim, "ways": report_ways, "sliver": report_sliver,
           "step_time": report_step_time, "mast": report_mast}


def main() -> int:
    global FL
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--only", nargs="+", choices=tuple(REPORTS), default=list(REPORTS))
    ap.add_argument("--json", type=Path, default=None, help="also write the numbers here")
    args = ap.parse_args()
    FL = _hs().flight
    started = time.perf_counter()
    out = {}
    for name in args.only:
        begin = time.perf_counter()
        out[name] = REPORTS[name]()
        print(f"{name}: {time.perf_counter() - begin:.1f} s", file=sys.stderr, flush=True)
    print(f"all: {time.perf_counter() - started:.1f} s", file=sys.stderr, flush=True)
    if args.json is not None:
        args.json.write_text(json.dumps(out, indent=1, default=str) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
