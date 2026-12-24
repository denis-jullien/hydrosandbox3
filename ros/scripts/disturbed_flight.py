"""The MiniPOC and the POC with the FS2 controller when a hull can touch the water: section 9 of
`docs/validation/minipoc_loop.md` and section 7 of `docs/validation/hull.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the vessel> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run -e ros python ros/scripts/disturbed_flight.py fly --vessel poc --folder <folder>
    pixi run -e ros python ros/scripts/disturbed_flight.py report --vessel poc --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all of the vessel) one after the other
with the `first-loop` gate of `vessel_loop_gate.py` (lockstep, 5 s and then the time of the
vessel) and prints the tables. `--no-hulls` flies the same case with no hull load: its files have
`_dry` in their names. One case takes about 1 minute. `report` prints the tables again from the
files of the folder, which must be outside the repository.

This file is also the run file of the gate: the run of the vessel with the case that the
environment variable `DISTURBED_CASE` names. The verdict of the gate is on a band of 0.05 m about
the trim height for calm water, so `holds` False is normal here: read the tables.

A stated limit: the plant node has no input for an outside force, so the push replaces the
method `advance` of the simulator of this run. The same method writes the hull loads of each
step to `hull_<case>.jsonl`, and takes the hulls away for `--no-hulls`.
"""

import argparse
import dataclasses
import json
import math
import os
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
    """JONSWAP from ahead: height m, period s, seed."""
    sets: tuple[tuple[str, float, float], ...] = ()
    """Parameters of the controller: name, value, at s."""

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


VESSELS = {
    "minipoc": Vessel("vessels/minipoc/plant.py", 55.54, 20.0, 0.010, {
        "push": Case(push=(2000.0, 15.0, 0.15)),
        "sea1": Case(sea=(0.25, 2.5, 1)), "sea2": Case(sea=(0.25, 2.5, 2))}),
    "poc": Vessel("vessels/poc/plant_hydraulic.py", 30000.0, 30.0, 0.050, {
        "push": Case(push=(5e5, 15.0, 0.5), sets=(LOW,)),
        "turn": Case(sets=TURN), "turn_sea": Case(sea=(1.0, 5.0, 1), sets=TURN),
        "sea1": Case(sea=(1.0, 5.0, 1), sets=(LOW,)),
        "sea2": Case(sea=(1.0, 5.0, 2), sets=(LOW,))}),
}
SETTLE_S = 5.0
G_MS2 = 9.80665


def disturbed_run(vessel: Vessel, case: Case, hulls: bool, log: Path) -> Any:
    """The run of `vessel` with the push or the sea of `case`."""
    import hydrosandbox as hs
    from hydrosandbox.plant import load_run
    from hydrosandbox.sim.trim import ROW_ORDER

    run = load_run(ROOT / vessel.run)
    sim = run.simulator
    if case.sea is not None:
        height, period, seed = case.sea
        run = dataclasses.replace(run, sea=hs.Sea.jonswap(
            significant_height_m=height, peak_period_s=period, from_deg=0.0, seed=seed))
    arm_m = float(sim.craft.body.cg_m[0])
    plain = sim.advance
    file = log.open("w")

    def advance(state: Any, command: Any, outside: Any = None, sea: Any = None) -> Any:
        t = state.time_s
        if case.push is not None:
            force, start, length = case.push
            if start - 1e-9 <= t < start + length - 1e-9:
                outside = {ROW_ORDER[2]: force, ROW_ORDER[4]: -arm_m * force}
        if not hulls:
            state._hulls = None
        out = plain(state, command, outside=outside, sea=sea)
        loads = list(out.hulls.values())
        if hulls and not loads:
            raise RuntimeError("the store has no hull tables of the vessel (hs hull)")
        file.write(json.dumps([t, sum(float(-h.wrench_body[2]) for h in loads),
                               max((float(h.immersion_m.max()) for h in loads), default=0.0)])
                   + "\n")
        file.flush()
        return out

    sim.advance = advance
    return run


def fly(name: str, case: str, label: str, folder: Path) -> None:
    """One lockstep flight of the gate with this file as the run file."""
    vessel = VESSELS[name]
    command = [sys.executable, str(ROOT / "ros/scripts/vessel_loop_gate.py"), "first-loop",
               "--vessel", name, "--strategy", "lqi", "--run", str(Path(__file__).resolve()),
               "--settle", str(SETTLE_S), "--seconds", str(vessel.seconds), "--folder",
               str(folder), "--label", label]
    for parameter, value, at_s in vessel.cases[case].sets:
        command += ["--set", f"{parameter}={value!r}@{at_s:g}"]
    log = folder / f"gate_{label}.log"
    with log.open("w") as out:
        code = subprocess.run(command, check=False, cwd=ROOT, stdout=out,
                              stderr=subprocess.STDOUT, env={
                                  **os.environ, "DISTURBED_CASE": f"{name} {case} {label}",
                                  "DISTURBED_LOG": str(folder)}).returncode
    if code:
        raise SystemExit(f"{label}: the gate gave exit code {code}; see {log}")


def series(label: str, folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """The flight of epoch 1: `(t, height of the controller point, pitch deg, roll deg, speed)`
    of each step, and `(t, lift N, depth m)` of the hulls."""
    from vessel_loop_gate import point_height_m

    result = json.loads((folder / f"first_loop_{label}.json").read_text())
    rows = []
    for step, position, quaternion, velocity, *_ in result["series"]["truth"]:
        w, x, y, z = quaternion
        rows.append((step * result["dt_s"],
                     point_height_m(position, quaternion, result["controller_point_m"]),
                     math.degrees(math.asin(2.0 * (w * y - z * x))),
                     math.degrees(math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))),
                     math.sqrt(sum(v * v for v in velocity))))
    hull = np.array([json.loads(line)
                     for line in (folder / f"hull_{label}.jsonl").read_text().splitlines()])
    start = int(np.flatnonzero(hull[:, 0] <= hull[:, 0].min() + 1e-9)[-1])  # after the reset
    return np.array(rows), hull[start:]


def report(name: str, cases: list[str], hulls: list[bool], folder: Path) -> None:
    """The tables of the sections."""
    vessel = VESSELS[name]
    weight, end = vessel.mass_kg * G_MS2, SETTLE_S + vessel.seconds
    print("| Case | Span, s | Height, m | Height error, mm rms | Pitch, deg | Roll, deg "
          "| Speed, m/s | Hull steps in water | Deepest, mm | Hull lift, 4 steps, weights |")
    print("|" + "---|" * 10)
    last = []
    for case in cases:
        given = vessel.cases[case]
        event = given.event_s()
        for wet in hulls:
            label = case if wet else f"{case}_dry"
            result = json.loads((folder / f"first_loop_{label}.json").read_text())
            target = next((v for key, v, _ in given.sets if key == "height"),
                          result["setpoint"]["height"])
            rows, hull = series(label, folder)
            # A new height needs some seconds: the span of the flight starts 6 s after it.
            calm = max((t + 6.0 for key, _, t in given.sets if key == "height"), default=0.0)
            spans = [("flight", max(calm, SETTLE_S), end)]
            if not calm:
                spans.insert(0, ("start", 0.0, SETTLE_S))
            if event is not None:
                spans = [("before", calm, event), ("after", event, end)]
            shown = case if wet else f"{case}, no hulls"
            for part, low, high in spans:
                a = rows[(rows[:, 0] >= low - 1e-9) & (rows[:, 0] < high - 1e-9)]
                b = hull[(hull[:, 0] >= low - 1e-9) & (hull[:, 0] < high - 1e-9)]
                lift = np.convolve(b[:, 1], np.ones(4) / 4, "valid") / weight
                rms = 1000.0 * math.sqrt(float(np.mean((a[:, 1] - target) ** 2)))
                print(f"| {shown}, {part} | {low:g} to {high:g} | {a[:, 1].min():.3f} to "
                      f"{a[:, 1].max():.3f} | {rms:.1f} | {a[:, 2].min():.2f} to "
                      f"{a[:, 2].max():.2f} | {np.abs(a[:, 3]).max():.2f} | {a[:, 4].min():.2f} to "
                      f"{a[:, 4].max():.2f} | {int((b[:, 2] > 0).sum())} of {len(b)} "
                      f"| {1000 * b[:, 2].max():.0f} | {lift.min():.2f} to {lift.max():.2f} |")
            if given.push is not None:
                after = rows[rows[:, 0] >= given.push[1] - 1e-9]
                out = np.flatnonzero(np.abs(after[:, 1] - target) > vessel.back_within_m)
                back = after[out[-1], 0] - given.push[1] if len(out) else 0.0
                last.append(f"{shown}: back within {1000 * vessel.back_within_m:g} mm of "
                            f"{target:.2f} m {back:.2f} s after the start of the push.")
    print("\n" + "\n".join(last))


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report"))
    parser.add_argument("--vessel", choices=tuple(VESSELS), required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", default=None)
    parser.add_argument("--no-hulls", action="store_true",
                        help="fly: the cases with no hull load; report: these beside the others")
    a = parser.parse_args()
    folder, cases = a.folder.expanduser().resolve(), a.case or list(VESSELS[a.vessel].cases)
    if unknown := set(cases) - set(VESSELS[a.vessel].cases):
        parser.error(f"the {a.vessel} has no case {', '.join(sorted(unknown))}")
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.what == "fly":
        for case in cases:
            fly(a.vessel, case, f"{case}_dry" if a.no_hulls else case, folder)
        return report(a.vessel, cases, [not a.no_hulls], folder)
    report(a.vessel, cases, [True, False] if a.no_hulls else [True], folder)


if __name__ == "__main__":
    main()
elif "DISTURBED_CASE" in os.environ:
    _name, _case, _label = os.environ["DISTURBED_CASE"].split()
    run = disturbed_run(VESSELS[_name], VESSELS[_name].cases[_case], not _label.endswith("_dry"),
                        Path(os.environ["DISTURBED_LOG"]) / f"hull_{_label}.jsonl")
