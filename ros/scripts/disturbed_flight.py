"""The MiniPOC and the POC with the FS2 controller when a hull can touch the water: section 9 of
`docs/validation/minipoc_loop.md` and section 7 of `docs/validation/hull.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the vessel> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run -e ros python ros/scripts/disturbed_flight.py fly --vessel poc --folder <folder>
    pixi run -e ros python ros/scripts/disturbed_flight.py report --vessel poc --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all of the vessel) one after the other
with the `first-loop` gate of `vessel_loop_gate.py` (lockstep, 5 s and then the time of the vessel
or of the case) and prints the tables. `--strategy` is the strategy of the node; a folder has the
flights of one strategy. `--set NAME=VALUE@T` (repeatable) goes to the gate beside the sets of each
case, for example a live knob of the node: `--set tuning.observer.time_constant=10@0.5`. A set that
the node does not take stops `fly`; the result file of the gate keeps the sets that it took. So a
folder has the flights of one strategy with the same sets. `--no-hulls` flies the same case with no
hull load: its files have `_dry` in their names. One case takes about 1 minute. `report` prints the
tables again from the files of the folder, which must be outside the repository.

A boat that is lost (`lost_at`) is a result: the next case flies, and the tables have its row, also
when the gate gave no result file. These flights have no ventilation (`hs.Solve.ventilation` is
`"off"` by default): from the first step with a foil out of the water (`FOIL_OUT`) the loads are
outside the model.

This file is also the run file of the gate: the run of the vessel with the case that the
environment variable `DISTURBED_CASE` names. The verdict of the gate is on a band of 0.05 m about
the trim height for calm water, so `holds` False is normal here: read the tables.

A stated limit: the plant node has no input for an outside force, so the push replaces the
method `advance` of the simulator of this run. The same method writes each step to
`hull_<case>.jsonl` and takes the hulls away for `--no-hulls`. A row: the time before the step in s,
the hull lift in N, the depth of the hulls in m, the kinds of the health lines with their numbers,
the angle and the distance to the nearest end of its travel of each surface in deg, and the pose
(position, attitude) and the speed before the step.
"""

import argparse
import dataclasses
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]


@dataclasses.dataclass(frozen=True)
class Case:
    """One flight. All values are chosen; no source."""

    push: tuple[float, float, float] | None = None
    """A force down at the centre of gravity: N, from s, for s."""
    sea: tuple[float, float, int] | None = None
    """JONSWAP: height m, period s, seed."""
    from_deg: float = 0.0
    """Where the sea comes from: 0 is from ahead, 90 from starboard, 180 from behind."""
    sets: tuple[tuple[str, float, float], ...] = ()
    """Parameters of the controller: name, value, at s."""
    seconds: float | None = None
    """The time after the first 5 s; None: that of the vessel."""
    from_s: float | None = None
    """The start of the measured span; None: 6 s after a new height, else after the first 5 s."""

    def event_s(self) -> float | None:
        """The time of the push or of the first turn."""
        if self.push:
            return self.push[1]
        return min((t for name, _, t in self.sets if name == "turn_rate"), default=None)


@dataclasses.dataclass(frozen=True)
class Vessel:
    run: str
    mass_kg: float
    seconds: float
    back_within_m: float
    cases: dict[str, Case]


LOW = ("height", 2.32875, 6.0)
"""The POC at the least height of the FS2 controller: the hull base line 0.6 m above calm water."""


TURN = (LOW, ("turn_rate", math.radians(8.0), 15.0), ("turn_rate", 0.0, 25.0))
"""8 deg/s is the largest turn of the POC `lqi`: with a larger value it flies the same turn."""


GROWING = {f"h{round(10 * height):02d}_{seed}": Case(sea=(height, period, seed))
           for height, period in ((0.5, 3.53), (1.0, 5.0), (1.5, 6.12), (2.0, 7.07))
           for seed in ((1, 2, 3, 4, 5, 6) if height == 1.0 else (1, 2))}
"""Head seas at the start height of the POC (flight height 1.0 m). The period is 5 sqrt(height),
the long end of the range of JONSWAP (`dnv2010` 3.5.5.3). Six seeds at 1.0 m: there one flight
says little of a controller (`docs/validation/poc_mpc_estimate.md`)."""


SPEEDS = {f"kt{knots}_{seed}": Case(sea=(1.0, 5.0, seed), seconds=60.0, from_s=30.0,
                                    sets=(("speed", knots * 1852.0 / 3600.0, 6.0),))
          for knots in (21, 29) for seed in (1, 2)}
"""Two speeds inside the range of the FS2 controller (20 to 30 kt)."""


CALM = {"start": Case(seconds=60.0),
        "speed": Case(seconds=60.0, sets=(("speed", 27 * 1852.0 / 3600.0, 20.0),))}
"""Calm water at the start height of the POC: no change, and a change from 25 to 27 kt."""


SIDES = {"beam_1": Case(sea=(0.5, 3.53, 1), from_deg=90.0),
         "follow_1": Case(sea=(0.5, 3.53, 1), from_deg=180.0),
         "short_1": Case(sea=(0.1, 1.39, 1))}
"""The sea of `h05_1` from the side and from behind, and waves of about 3 m from ahead, which the
FS2 wave estimator cannot forecast (`docs/validation/poc_waves.md`)."""


VESSELS = {
    "minipoc": Vessel("vessels/minipoc/plant.py", 55.54, 20.0, 0.010, {
        "push": Case(push=(2000.0, 15.0, 0.15)),
        "sea1": Case(sea=(0.25, 2.5, 1)), "sea2": Case(sea=(0.25, 2.5, 2))}),
    "poc": Vessel("vessels/poc/plant_hydraulic.py", 30000.0, 30.0, 0.050, {
        "push": Case(push=(5e5, 15.0, 0.5), sets=(LOW,)),
        "turn": Case(sets=TURN), "turn_sea": Case(sea=(1.0, 5.0, 1), sets=TURN),
        "sea1": Case(sea=(1.0, 5.0, 1), sets=(LOW,)),
        "sea2": Case(sea=(1.0, 5.0, 2), sets=(LOW,)), **GROWING, **SPEEDS, **SIDES,
        **CALM}),
}
VESSELS["poc_sensors"] = dataclasses.replace(
    VESSELS["poc"], run="vessels/poc/plant_sensors.py")
"""The POC with its radars and its VN-300, for the strategy `mpc_waves`."""
SETTLE_S = 5.0
LOST_ROLL_DEG, LOST_PITCH_DEG, LOST_HEIGHT_M = 30.0, 10.0, 1.0
AT_LIMIT_DEG = 0.05
"""When a boat is lost, and when a surface is at the end of its travel. Chosen; no source."""
NO_HULL_TABLES = "the store has no tables of the hulls"
"""In the text of `hs.MissingHullTables`, which stops the load of the run file."""
FOIL_OUT = ("points_above_sea", "foil_cuts_surface")
"""The health lines of a foil out of the water: a point above the sea but below the plane that HS
fits to it, and a foil above that plane."""
G_MS2 = 9.80665


def disturbed_run(vessel: Vessel, case: Case, hulls: bool, log: Path) -> Any:
    """The run of `vessel` with the push or the sea of `case`."""
    import hydrosandbox as hs
    from hydrosandbox.definition.parts import Propeller, travel_of
    from hydrosandbox.flight import flight
    from hydrosandbox.plant import load_run
    from hydrosandbox.sim.trim import ROW_ORDER

    run = load_run(ROOT / vessel.run)
    if not hulls:
        wet = run.simulator
        run = dataclasses.replace(run, simulator=hs.build(
            wet.craft, wet.mesh, wet.solve, store=hs.Store(Path(os.environ["HS_STORE"])),
            sensors=wet.sensors, hulls=False))
    sim = run.simulator
    if case.sea is not None:
        height, period, seed = case.sea
        run = dataclasses.replace(run, sea=hs.Sea.jonswap(
            significant_height_m=height, peak_period_s=period, from_deg=case.from_deg,
            seed=seed))
    arm_m = float(sim.craft.body.cg_m[0])
    plain = sim.advance
    surfaces = [thing for thing in sim.craft.things() if not isinstance(thing, Propeller)]
    log.with_name(log.name.replace("hull_", "case_", 1)).with_suffix(".json").write_text(
        json.dumps({"controller_point_m": [float(v) for v in run.controller_point_m]}))
    file = log.open("w")

    def advance(state: Any, command: Any, outside: Any = None, sea: Any = None,
                start_air: Any = None) -> Any:
        t = state.time_s
        if case.push is not None:
            force, start, length = case.push
            if start - 1e-9 <= t < start + length - 1e-9:
                outside = {ROW_ORDER[2]: force, ROW_ORDER[4]: -arm_m * force}
        pose = [[float(v) for v in state.position_m], [float(v) for v in state.attitude],
                float(state[flight.speed])]
        out = plain(state, command, outside=outside, sea=sea, start_air=start_air)
        loads = list(out.hulls.values())
        lines = {line.kind.name: line.number or 0.0 for line in out.health_lines}
        angles = {}
        for thing in surfaces:
            angle, (low, high) = float(state[thing.angle]), travel_of(thing)
            angles[thing.name] = [math.degrees(angle),
                                  math.degrees(min(angle - low, high - angle))]
        file.write(json.dumps([t, sum(float(-h.wrench_body[2]) for h in loads),
                               max((float(h.immersion_m.max()) for h in loads), default=0.0),
                               lines, angles, *pose]) + "\n")
        file.flush()
        return out

    sim.advance = advance
    return run


def fly(name: str, case: str, label: str, folder: Path, strategy: str,
        sets: tuple[tuple[str, float, float], ...] = ()) -> bool:
    """One lockstep flight of the gate with this file as the run file, with `sets` after those of
    the case. False: the gate gave no result (its log says why)."""
    vessel = VESSELS[name]
    own = {parameter for parameter, *_ in vessel.cases[case].sets}
    if twice := own & {parameter for parameter, *_ in sets}:
        raise SystemExit(f"{case} sets {', '.join(sorted(twice))} itself")
    command = [sys.executable, str(ROOT / "ros/scripts/vessel_loop_gate.py"), "first-loop",
               "--vessel", name, "--strategy", strategy,
               "--run", str(Path(__file__).resolve()),
               "--settle", str(SETTLE_S), "--seconds",
               str(vessel.cases[case].seconds or vessel.seconds), "--folder", str(folder),
               "--label", label]
    for parameter, value, at_s in (*vessel.cases[case].sets, *sets):
        command += ["--set", f"{parameter}={value!r}@{at_s:g}"]
    for old in (f"first_loop_{label}.json", f"hull_{label}.jsonl", f"case_{label}.json"):
        (folder / old).unlink(missing_ok=True)  # else the report reads the flight of before
    log = folder / f"gate_{label}.log"
    with log.open("w") as out:
        code = subprocess.run(command, check=False, cwd=ROOT, stdout=out,
                              stderr=subprocess.STDOUT, env={
                                  **os.environ, "DISTURBED_CASE": f"{name} {case} {label}",
                                  "DISTURBED_LOG": str(folder)}).returncode
    if code and NO_HULL_TABLES in log.read_text():
        # Each other case would stop there too.
        raise SystemExit(f"{label}: {NO_HULL_TABLES}; see {log}")
    bad = re.findall(r"^set .*: (?:refused.*|no answer)$", log.read_text(), re.MULTILINE)
    if code and bad:
        raise SystemExit(f"{label}: {'; '.join(bad)}")
    if code:
        print(f"{label}: the gate gave exit code {code}; see {log}", file=sys.stderr)
    return code == 0


@dataclasses.dataclass(frozen=True)
class Flight:
    """The flight of epoch 1."""

    result: dict[str, Any] | None
    """The result file of the gate; None: the gate gave none."""
    rows: np.ndarray
    """Of each step: t, the height of the controller point, pitch deg, roll deg, speed."""
    hull: np.ndarray
    """Of each step: t, the lift N and the depth m of the hulls, 1 for a foil out of the water
    (NaN in a log of before 2026-12-25)."""
    margin_deg: dict[str, np.ndarray]
    """Of each surface: the distance to the nearest end of its travel. Empty for such a log."""


def read_flight(label: str, folder: Path) -> Flight | None:
    """The flight `label` of the folder; None when it has no log or an empty one. With no result
    file of the gate the motion comes from the log."""
    from vessel_loop_gate import point_height_m

    log, path = folder / f"hull_{label}.jsonl", folder / f"first_loop_{label}.json"
    lines = [json.loads(line) for line in log.read_text().splitlines()] if log.is_file() else []
    if not lines:
        return None
    t = np.array([line[0] for line in lines])
    lines = lines[int(np.flatnonzero(t <= t.min() + 1e-9)[-1]):]  # after the reset
    result = json.loads(path.read_text()) if path.is_file() else None
    if result is not None:
        point = result["controller_point_m"]
        states = [(step * result["dt_s"], position, quaternion, math.hypot(*velocity))
                  for step, position, quaternion, velocity, *_ in result["series"]["truth"]]
    else:
        point = json.loads((folder / f"case_{label}.json").read_text())["controller_point_m"]
        states = [(line[0], *line[5:8]) for line in lines]
    rows = []
    for time_s, position, quaternion, speed in states:
        w, x, y, z = quaternion
        rows.append((time_s, point_height_m(position, quaternion, point),
                     math.degrees(math.asin(min(max(2.0 * (w * y - z * x), -1.0), 1.0))),
                     math.degrees(math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))),
                     speed))
    whole = len(lines[0]) > 3
    return Flight(result, np.array(rows),
                  np.array([[*line[:3], float(any(kind in line[3] for kind in FOIL_OUT))
                             if whole else math.nan] for line in lines]),
                  {name: np.array([line[4][name][1] for line in lines]) for name in lines[0][4]}
                  if whole else {})


def lost_at(rows: np.ndarray, target_m: float, end_s: float) -> tuple[float, str] | None:
    """The time and the cause of the first row of a boat that is lost; None: it is not lost.
    `rows` as `Flight.rows`. A flight whose last row is more than 0.5 s before `end_s` ended
    early."""
    for t, height, pitch, roll, speed in rows:
        for cause, lost in (("not finite", not np.isfinite([height, pitch, roll, speed]).all()),
                            ("roll", abs(roll) > LOST_ROLL_DEG),
                            ("pitch", abs(pitch) > LOST_PITCH_DEG),
                            ("height", abs(height - target_m) > LOST_HEIGHT_M)):
            if lost:
                return float(t), cause
    last = float(rows[-1, 0])
    return (last, "ended early") if last < end_s - 0.5 else None


def _kept_row(shown: str, flight: Flight, target_m: float, end_s: float) -> str:
    """The row of a flight in the table of what the boat kept."""
    lost = lost_at(flight.rows, target_m, end_s)
    out = flight.hull[:, 3]
    first = flight.hull[out > 0, 0]
    if np.isnan(out).any():
        foils = surface = "not logged"
    else:
        foils = f"{first[0]:.1f} s, {100 * len(first) / len(out):.0f} %" if len(first) else "none"
        share = {name: float(np.mean(margin <= AT_LIMIT_DEG))
                 for name, margin in flight.margin_deg.items()}
        worst = max(share, key=lambda name: share[name], default=None)
        surface = "none" if worst is None or not share[worst] else \
            f"{worst} {100 * share[worst]:.0f} %"
    result = flight.result
    if result is not None and result.get("sets_done") is False:
        shown += " (a set was not taken)"
    missing, refused = ("no result", "no result") if result is None else (
        result["commands"]["instants_with_no_command_count"] + result["ticks"]["no_command_count"],
        result["ticks"]["not_accepted"])
    return (f"| {shown} | {'no' if lost is None else f'{lost[0]:.1f} s, {lost[1]}'} | {foils} "
            f"| {surface} | {missing} | {refused} |")


def report(name: str, cases: list[str], hulls: list[bool], folder: Path) -> None:
    """The tables of the sections."""
    vessel = VESSELS[name]
    weight = vessel.mass_kg * G_MS2
    print("| Case | Span, s | Height, m | Height error, mm rms | Pitch, deg | Roll, deg "
          "| Speed, m/s | Hull steps in water | Deepest, mm | Hull lift, 4 steps, weights |")
    print("|" + "---|" * 10)
    last, kept = [], []
    for case in cases:
        given = vessel.cases[case]
        end = SETTLE_S + (given.seconds or vessel.seconds)
        event = given.event_s()
        for wet in hulls:
            label = case if wet else f"{case}_dry"
            shown = case if wet else f"{case}, no hulls"
            flight = read_flight(label, folder)
            if flight is None:
                kept.append(f"| {shown} | no flight |" + " |" * 4)
                continue
            rows, hull = flight.rows, flight.hull
            target = next((v for key, v, _ in given.sets if key == "height"), rows[0, 1])
            kept.append(_kept_row(shown, flight, target, end))
            # A new height needs some seconds: the span of the flight starts 6 s after it.
            calm = given.from_s or max((t + 6.0 for key, _, t in given.sets if key == "height"),
                                       default=0.0)
            spans = [("flight", max(calm, SETTLE_S), end)]
            if not calm:
                spans.insert(0, ("start", 0.0, SETTLE_S))
            if event is not None:
                spans = [("before", calm, event), ("after", event, end)]
            for part, low, high in spans:
                a = rows[(rows[:, 0] >= low - 1e-9) & (rows[:, 0] < high - 1e-9)]
                b = hull[(hull[:, 0] >= low - 1e-9) & (hull[:, 0] < high - 1e-9)]
                if len(b) < 4 or not len(a):
                    print(f"| {shown}, {part} | {low:g} to {high:g} | ended before |" + " |" * 7)
                    continue
                lift = np.convolve(b[:, 1], np.ones(4) / 4, "valid") / weight
                rms = 1000.0 * math.sqrt(float(np.mean((a[:, 1] - target) ** 2)))
                print(f"| {shown}, {part} | {low:g} to {high:g} | {a[:, 1].min():.3f} to "
                      f"{a[:, 1].max():.3f} | {rms:.1f} | {a[:, 2].min():.2f} to "
                      f"{a[:, 2].max():.2f} | {np.abs(a[:, 3]).max():.2f} | {a[:, 4].min():.2f} to "
                      f"{a[:, 4].max():.2f} | {int((b[:, 2] > 0).sum())} of {len(b)} "
                      f"| {1000 * b[:, 2].max():.0f} | {lift.min():.2f} to {lift.max():.2f} |")
            if given.push is not None and rows[-1, 0] >= given.push[1]:
                after = rows[rows[:, 0] >= given.push[1] - 1e-9]
                out = np.flatnonzero(np.abs(after[:, 1] - target) > vessel.back_within_m)
                back = after[out[-1], 0] - given.push[1] if len(out) else 0.0
                last.append(f"{shown}: back within {1000 * vessel.back_within_m:g} mm of "
                            f"{target:.2f} m {back:.2f} s after the start of the push.")
    print("\n| Case | Lost | First foil out of the water, share of steps | Surface most at its "
          "limit, share of steps | Instants with no command | Plans not accepted |")
    print("|" + "---|" * 6)
    print("\n".join([*kept, "", *last]))


def main() -> None:
    from vessel_loop_gate import _set_argument

    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report"))
    parser.add_argument("--vessel", choices=tuple(VESSELS), required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", default=None)
    parser.add_argument("--no-hulls", action="store_true",
                        help="fly: the cases with no hull load; report: these beside the others")
    parser.add_argument("--strategy", choices=("lqi", "mpc", "mpc_waves"), default="lqi",
                        help="fly: the strategy of the node (default: %(default)s)")
    parser.add_argument("--set", type=_set_argument, action="append", default=[],
                        metavar="NAME=VALUE@T",
                        help="fly: a parameter of the node beside those of the case")
    a = parser.parse_args()
    folder, cases = a.folder.expanduser().resolve(), a.case or list(VESSELS[a.vessel].cases)
    if unknown := set(cases) - set(VESSELS[a.vessel].cases):
        parser.error(f"the {a.vessel} has no case {', '.join(sorted(unknown))}")
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.what == "fly":
        done = [fly(a.vessel, case, f"{case}_dry" if a.no_hulls else case, folder, a.strategy,
                    tuple(a.set))
                for case in cases]
        report(a.vessel, cases, [not a.no_hulls], folder)
        if not all(done):
            raise SystemExit(1)
        return
    report(a.vessel, cases, [True, False] if a.no_hulls else [True], folder)


if __name__ == "__main__":
    main()
elif "DISTURBED_CASE" in os.environ:
    _name, _case, _label = os.environ["DISTURBED_CASE"].split()
    run = disturbed_run(VESSELS[_name], VESSELS[_name].cases[_case], not _label.endswith("_dry"),
                        Path(os.environ["DISTURBED_LOG"]) / f"hull_{_label}.jsonl")
