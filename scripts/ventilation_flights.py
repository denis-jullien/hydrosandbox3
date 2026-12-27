"""A turn and a beam sea of the three boats with ventilation, and a side push on the MiniPOC: check
8 of `docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md`, in section 6 of
`docs/validation/ventilation.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the tables of the boat> \\
        systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 \\
        pixi run python scripts/ventilation_flights.py fly --vessel poc --folder <folder> \\
        [--setting on] [--case turn] [--slip] [--pycontrol <pycontrol checkout>]
    pixi run python scripts/ventilation_flights.py report --folder <folder>

`fly` flies the turn and the sea for each setting of `Solve.ventilation` (`--setting` and `--case`,
repeatable; the default is all) and writes `<vessel>_<case>_<setting>.json`. `--slip` flies the case
`slip` in their place: the push `PUSH` to the side, which gives a start. `report` prints the tables
of all the files. The folder must be outside the repository.

`--pycontrol`: the FS2 process imports `fcs_poc_pycontrol` from this checkout (its folder `src`),
not the one of the FS2 environment. An FS2 checkout that imports `PlannedWater` needs a pycontrol
that has it (branch `wave-input`).

The plant is that of `vessels/<vessel>/plant.py` at its trim, with no sensors. The controller is a
strategy of the FS2 composition on the true state (`scripts/fs2_lockstep.py`): `lqi` for the
MiniPOC and the POC, `tracking` for the SiFly.
"""

import argparse
import dataclasses
import json
import math
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fs2_lockstep
from fs2_lockstep import PERIOD_S

ROOT = Path(__file__).resolve().parents[1]
CASES = ("turn", "sea")
"""`turn`: calm water; the turn rate goes from 0 to its largest value in `RAMP_S`, stays for
`HOLD_S` and goes back to 0 in `RAMP_S`. `sea`: straight flight, the sea from starboard."""
START_S, RAMP_S, HOLD_S, END_S = 2.0, 8.0, 2.0, 24.0
SETTINGS = ("off", "on")
"""The values of `Solve.ventilation`."""
FIELDS = ("time_s", "speed_ms", "height_m", "pitch_deg", "roll_deg", "turn_deg_s", "slip_deg",
          "side_n", "down_n")
UNIT_FIELDS = ("air", "load", "start_ratio", "stay_ratio")
"""What a flight keeps of each unit at each step (`hs.Outputs.ventilation`)."""


@dataclasses.dataclass(frozen=True)
class Push:
    """A force from outside to starboard in body axes, in calm water: the case `slip`."""

    force_n: float
    down_m: float
    """The height of its line of action, m below the body origin, at the centre of gravity along
    the body."""
    start_s: float
    seconds: float


@dataclasses.dataclass(frozen=True)
class Boat:
    """The values of the flights of one boat: chosen, no source."""

    strategy: str
    turn_deg_s: float
    sea: tuple[float, float]
    """JONSWAP: height m, period s; seed 1."""


BOATS = {"minipoc": Boat("lqi", 30.0, (0.25, 3.0)), "poc": Boat("lqi", 8.0, (0.50, 4.0)),
         "sifly": Boat("tracking", 45.0, (0.10, 3.0))}
PUSH = Push(force_n=1400.0, down_m=-0.1, start_s=2.0, seconds=0.5)
"""Chosen by tries on the MiniPOC, no source: at the same place 1200 N gives no start. It is 2.6
times the weight of the boat."""


def turn_rate(boat: Boat, now: float) -> float:
    """The turn rate that is asked for in the case `turn`, rad/s."""
    up = (now - START_S) / RAMP_S
    down = (START_S + 2.0 * RAMP_S + HOLD_S - now) / RAMP_S
    return math.radians(boat.turn_deg_s) * max(0.0, min(1.0, up, down))


def controller(vessel: str, cache: Path, pycontrol: Path | None) -> None:
    """The FS2 side (`fs2_lockstep.serve`)."""
    if pycontrol is not None:
        sys.path.insert(0, str(pycontrol / "src"))
    lines = fs2_lockstep.answers()
    from fcs_apps.compositions import load  # type: ignore[import-not-found]

    composition = load(vessel).controller()
    plan = composition.strategies[BOATS[vessel].strategy]
    plan = plan.hs or plan
    # `applied`: the strategy for a plant whose applied commands hold the shaft (the SiFly).
    build = plan.applied or plan.build
    strategy = build(plan.subject(cache, None, True), cache)
    setpoint = {**composition.default_setpoint, **plan.setpoint}

    def step(tick: Any, got: dict[str, Any]) -> Any:
        if tick.first:
            strategy.start(tick.x, tick.u)
        return strategy.step(tick.x, tick.u, {**setpoint, "turn_rate": got["turn_rate"]}), {}

    fs2_lockstep.serve(composition, lambda _facts: step, lines)


def plant(vessel: str, setting: str) -> Any:
    """The run file of the boat with the ventilation `setting`."""
    import hydrosandbox as hs

    build = hs.build

    def built(craft: Any, mesh: Any, solve: Any, **more: Any) -> Any:
        more.pop("sensors", None)
        return build(craft, mesh, solve.with_(ventilation=setting), **more)

    hs.build = built  # type: ignore[assignment]
    try:
        return hs.plant.load_run(ROOT / f"vessels/{vessel}/plant.py")
    finally:
        hs.build = build


def push_wrench(sim: Any, now: float) -> dict[Any, float] | None:
    """The wrench of `PUSH` about the body origin, or None outside its time."""
    import hydrosandbox as hs

    if not PUSH.start_s - 1e-9 <= now < PUSH.start_s + PUSH.seconds - 1e-9:
        return None
    return {hs.rows.force_y: PUSH.force_n, hs.rows.moment_x: -PUSH.down_m * PUSH.force_n,
            hs.rows.moment_z: sim.craft.body.cg_m[0] * PUSH.force_n}


def ratios(units: dict[str, list[list[float]]], dt: float) -> dict[str, dict[str, float]]:
    """From the `UNIT_FIELDS` of each unit at each step: the largest `start_ratio` and
    `stay_ratio`, the time with `stay_ratio` above 1 and the time with air (weighted with it)."""
    return {name: {"start": max(row[2] for row in rows), "stay": max(row[3] for row in rows),
                   "stay_s": dt * sum(row[3] > 1.0 for row in rows),
                   "air_s": dt * sum(abs(row[0]) for row in rows)}
            for name, rows in units.items() if rows}


def fly(vessel: str, case: str, setting: str, run: Any, folder: Path,
        pycontrol: Path | None = None) -> dict[str, Any]:
    """One flight: a row of `FIELDS` for each step, the `UNIT_FIELDS` of each unit at each step
    with their `ratios`, and the starts and returns."""
    import hydrosandbox as hs
    from hydrosandbox.sim.ventilation import VENTILATION_ENDED_KIND, VENTILATION_STARTED_KIND

    boat, sim, flight = BOATS[vessel], run.simulator, hs.flight
    dt = sim.solve.dt_s
    controls = {c.name: c for c in sim.craft.controls()}
    sea = None
    if case == "sea":
        sea = hs.Sea.jonswap(significant_height_m=boat.sea[0], peak_period_s=boat.sea[1],
                             from_deg=90.0, seed=1)
    state, command = sim.state(run.trim), sim.command(run.trim)
    values = {name: run.trim[control] for name, control in controls.items()}
    rows: list[list[float]] = []
    events: list[list[Any]] = []
    units: dict[str, list[list[float]]] = {}
    every, fault = round(PERIOD_S / dt), None
    more = [] if pycontrol is None else ["--pycontrol", str(pycontrol)]
    with fs2_lockstep.Controller(Path(__file__), ["--vessel", vessel, *more],
                                 folder / f"controller_{vessel}",
                                 folder / f"controller_{vessel}_{case}_{setting}.log", sim) as fs2:
        for step in range(round(END_S / dt)):
            now = step * dt
            if step % every == 0:
                asked = turn_rate(boat, now) if case == "turn" else 0.0
                values = fs2.answer(state, step, values, turn_rate=asked)["values"]
                for name, value in values.items():
                    command = command.with_(controls[name], value)
            out = sim.advance(state, command, sea=sea,
                              outside=push_wrench(sim, now) if case == "slip" else None)
            if not out.stepped:
                fault = [now, [line.text for line in out.health_lines if line.kind.fault]]
                break
            for name, unit in out.ventilation.items():
                units.setdefault(name, []).append([getattr(unit, f) for f in UNIT_FIELDS])
            events += [[now, line.kind.name, line.text] for line in out.health_lines
                       if line.kind in (VENTILATION_STARTED_KIND, VENTILATION_ENDED_KIND)]
            force = out.strip_force_n.sum(axis=0)
            rows.append([state.time_s, state[flight.speed], state[flight.height],
                         math.degrees(state[flight.pitch]), math.degrees(state[flight.roll]),
                         math.degrees(state[flight.yaw_rate]),
                         math.degrees(math.atan2(state[flight.sway], state[flight.surge])),
                         float(force[1]), float(force[2])])
            if abs(state[flight.roll]) > math.radians(60.0):
                fault = [now, ["the roll is larger than 60 deg: the flight stops"]]
                break
    struts = [part.name for part in sim.craft.lifting_parts() if isinstance(part, hs.Strut)]
    return {"rows": rows, "events": events, "struts": struts, "units": units,
            "ratio": ratios(units, dt), "fault": fault}


def report(folder: Path) -> None:
    """The tables of the page."""
    import numpy as np

    print("| Boat | Case | Setting | Starts | Returns | First start, s | Height, m | Roll, deg "
          "| Pitch, deg | Slip, deg | Slowest, m/s | Same as off | End |\n|" + "---|" * 13)
    units, groups = [], []
    for vessel in BOATS:
        for case in (*CASES, "slip"):
            off = None
            for setting in SETTINGS:
                path = folder / f"{vessel}_{case}_{setting}.json"
                if not path.exists():
                    continue
                found = json.loads(path.read_text())
                off = found["rows"] if setting == "off" else off
                same = "" if off is None or setting == "off" else (
                    "each bit" if found["rows"] == off else "no")
                a = np.array(found["rows"])
                starts = [e for e in found["events"] if e[1].endswith("started")]
                span = [f"{a[:, k].min():.{n}f} to {a[:, k].max():.{n}f}"
                        for k, n in ((2, 3), (4, 1), (3, 1), (6, 1))]
                fault = found["fault"]
                print(f"| {vessel} | {case} | {setting} | {len(starts)} "
                      f"| {len(found['events']) - len(starts)} "
                      f"| {f'{starts[0][0]:.2f}' if starts else 'none'} | {' | '.join(span)} "
                      f"| {a[:, 1].min():.2f} | {same} "
                      f"| {'flown' if fault is None else f'{fault[0]:.2f} s: {fault[1]}'} |")
                units += [f"| {vessel} | {case} | {setting} | {name} | {value['start']:.2f} "
                          f"| {value['stay']:.2f} | {value['stay_s']:.2f} | {value['air_s']:.2f} |"
                          for name, value in found["ratio"].items()]
                for word, strut in (("struts", True), ("foils", False)):
                    of = [v for n, v in found["ratio"].items() if (n in found["struts"]) == strut]
                    if of:
                        most = [f"{max(v[key] for v in of):.2f}" for key in ("start", "stay")]
                        times = sorted(v["stay_s"] for v in of)
                        groups.append(f"| {vessel} | {case} | {word} | {' | '.join(most)} "
                                      f"| {times[0]:.1f} to {times[-1]:.1f} |")
    print("\n| Boat | Case | Units | Largest start_ratio | Largest stay_ratio "
          "| stay_ratio above 1, s, of one unit |\n|" + "---|" * 6)
    print("\n".join(groups))
    print("\n| Boat | Case | Setting | Unit | Largest start_ratio | Largest stay_ratio "
          "| stay_ratio above 1, s | Air, s |\n|" + "---|" * 8)
    print("\n".join(units))


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report", "controller"))
    parser.add_argument("--vessel", choices=tuple(BOATS))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=CASES, default=None)
    parser.add_argument("--setting", action="append", choices=SETTINGS, default=None)
    parser.add_argument("--slip", action="store_true",
                        help="fly the case `slip`, not the turn and the sea (MiniPOC only)")
    parser.add_argument("--pycontrol", type=Path, default=None,
                        help="a pycontrol checkout for the FS2 process")
    a = parser.parse_args()
    pycontrol = None if a.pycontrol is None else a.pycontrol.expanduser().resolve()
    if pycontrol is not None and not (pycontrol / "src/fcs_poc_pycontrol").is_dir():
        raise SystemExit(f"--pycontrol: {pycontrol} has no src/fcs_poc_pycontrol")
    folder: Path = a.folder.expanduser().resolve()
    if a.what == "report":
        return report(folder)
    if a.vessel is None:
        raise SystemExit("--vessel is necessary")
    if a.what == "controller":
        return controller(a.vessel, folder, pycontrol)
    if a.slip and a.vessel != "minipoc":
        raise SystemExit("--slip: the push is chosen for the MiniPOC")
    if a.slip and a.case:
        raise SystemExit("--slip flies one case of its own: give no --case")
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    for setting in a.setting or SETTINGS:
        run = plant(a.vessel, setting)
        for case in ("slip",) if a.slip else a.case or CASES:
            made = fly(a.vessel, case, setting, run, folder, pycontrol)
            (folder / f"{a.vessel}_{case}_{setting}.json").write_text(json.dumps(made))
            print(a.vessel, case, setting, "steps", len(made["rows"]), "events",
                  len(made["events"]), "fault", made["fault"], flush=True)


if __name__ == "__main__":
    main()
