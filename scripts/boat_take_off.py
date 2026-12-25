"""The MiniPOC and the POC from rest to flight, and back on their hulls: checks B2, B3, C2 and D2 of
`docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md`, in section 8 of
`docs/validation/hull.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the boat> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run python scripts/boat_take_off.py fly --vessel poc --folder <folder> [--case calm]
    pixi run python scripts/boat_take_off.py report --vessel poc --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all) and writes `<vessel>_<case>.json`.
`report` prints the tables again from the files. The folder must be outside the repository.

The plant is that of `vessels/<vessel>/plant_take_off.py`: at rest, with the hulls on the water.
This script holds a shaft speed and a flap angle. At the handover speed the strategy `lqi` of the
FS2 composition takes over, on the true state. It is not a take-off strategy: FS2 has none for
these boats. `scripts/fs2_lockstep.py` is the link to it.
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
FIELDS = ("time_s", "speed_ms", "height_m", "pitch_deg", "roll_deg", "shaft_revs", "flap_deg",
          "hull_lift", "hull_drag", "depth_m", "up_g", "back_g", "mode")
"""`hull_lift` and `hull_drag` are divided by the weight; `depth_m` is the largest immersion of a
station; `up_g` and `back_g` are the acceleration of the body origin in level axes, gravity not
included."""


@dataclasses.dataclass(frozen=True)
class Boat:
    """The values of the flights of one boat: chosen, no source."""

    flap_deg: float
    """The fixed flap of the run on the hulls."""
    rake_deg: float
    """The fixed rake of the run on the hulls: more lift aft, against the bow-up moment of the
    thrust below the centre of gravity."""
    shaft_revs: float
    """The shaft command of the run on the hulls."""
    handover_ms: float
    """The `lqi` of the MiniPOC has gains from 4 m/s, that of the POC from 18 kt (9.26 m/s)."""
    climb_ms: float
    """How fast the height setpoint goes up after the handover."""
    sea: tuple[float, float]
    """JONSWAP from ahead: height m, period s."""
    fly_s: float
    """The time of the loss of thrust, or of the start of the landing."""
    end_s: float


BOATS = {
    "minipoc": Boat(-4.0, 6.0, 50.0, 4.2, 0.10, (0.10, 2.0), 10.0, 18.0),
    "poc": Boat(5.0, 0.0, 29.17, 9.6, 0.30, (0.50, 4.0), 25.0, 45.0),
}
CASES = ("calm", "sea", "land", "cut", "crash")
"""`land`: the thrust goes down to 0 in 8 s. `cut`: the thrust stops, the controller stays on.
`crash`: the thrust stops and the flaps go to their stop, trailing edge up."""


def controller(vessel: str, cache: Path) -> None:
    """The FS2 side (`fs2_lockstep.serve`)."""
    lines = fs2_lockstep.answers()
    from fcs_apps.compositions import load  # type: ignore[import-not-found]

    composition = load(vessel).controller()
    plan = composition.strategies["lqi"]
    plan = plan.hs or plan
    strategy = plan.strategy(cache)
    setpoint = {**composition.default_setpoint, **plan.setpoint}

    def make(facts: dict[str, Any]) -> Any:
        height, flying = 0.0, False

        def step(tick: Any, got: dict[str, Any]) -> Any:
            nonlocal height, flying
            if not got["fly"]:
                return None
            if not flying:
                strategy.start(tick.x, tick.u)
                # The height of the origin of the FS2 model: the third row of the rotation on it.
                w, x, y, z = got["truth"]["quaternion_wxyz"]
                row = (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y))
                height, flying = -got["truth"]["position_ned_m"][2] - sum(
                    a * b for a, b in zip(row, composition.hs.origin_m, strict=True)), True
            height = min(height + facts["climb_ms"] * PERIOD_S, setpoint["height"])
            return strategy.step(tick.x, tick.u, {**setpoint, "height": height}), {}

        return step

    fs2_lockstep.serve(composition, make, lines)


def fly(vessel: str, case: str, run: Any, folder: Path) -> list[list[Any]]:
    """One flight: a row of `FIELDS` for each step."""
    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.sim import body
    from hydrosandbox.sim.statics import G_MS2

    boat, sim, flight = BOATS[vessel], run.simulator, hs.flight
    craft, dt = sim.craft, sim.solve.dt_s
    controls = {c.name: c for c in craft.controls()}
    props = [t for t in craft.things() if isinstance(t, hs.Propeller)]
    flaps = [t for t in craft.things() if isinstance(t, hs.Flap)]
    velocities = (flight.surge, flight.sway, flight.heave, flight.roll_rate, flight.pitch_rate,
                  flight.yaw_rate)
    weight = G_MS2 * (craft.body.mass_kg + sum(
        p.mass_kg for p in craft.parts if isinstance(p, hs.PointMass)))
    sea = None
    if case == "sea":
        sea = hs.Sea.jonswap(significant_height_m=boat.sea[0], peak_period_s=boat.sea[1],
                             from_deg=0.0, seed=1)
    state, command = run.start_state(), run.start_command()
    values, flying, rows = dict.fromkeys(controls, 0.0), False, []
    every, away = round(PERIOD_S / dt), case in ("land", "cut", "crash")
    with fs2_lockstep.Controller(Path(__file__), ["--vessel", vessel],
                                 folder / f"controller_{vessel}",
                                 folder / f"controller_{vessel}.log", sim,
                                 climb_ms=boat.climb_ms) as fs2:
        for step in range(round(boat.end_s / dt)):
            now = step * dt
            if step % every == 0:
                flying = flying or state[flight.surge] >= boat.handover_ms
                answer = fs2.answer(state, step, values, fly=flying)
                if answer is not None:
                    values = answer["values"]
                else:
                    values = dict.fromkeys(controls, 0.0)
                    values |= {p.command.name: boat.shaft_revs for p in props}
                    values |= {f.command.name: math.radians(boat.flap_deg) for f in flaps}
                    values |= {n: math.radians(boat.rake_deg) for n in controls if "rake" in n}
                if away and now >= boat.fly_s - 1e-9:
                    part = max(0.0, 1.0 - (now - boat.fly_s) / 8.0) if case == "land" else 0.0
                    values |= {p.command.name: part * values[p.command.name] for p in props}
                    if case == "crash":
                        values |= {f.command.name: f.limits_rad[0] for f in flaps}
                for name, value in values.items():
                    command = command.with_(controls[name], value)
            before = np.array([state[v] for v in velocities])
            out = sim.advance(state, command, sea=sea)
            if not out.stepped:
                raise SystemExit(f"fault at {state.time_s} s: "
                                 f"{[line.text for line in out.health_lines]}")
            turn = body.rotation(state.attitude)
            water = turn @ sum(h.wrench_body[:3] for h in out.hulls.values())
            after = np.array([state[v] for v in velocities])
            accel = turn @ ((after - before)[:3] / dt + np.cross(before[3:], before[:3]))
            rows.append([state.time_s, state[flight.surge], state[flight.height],
                         math.degrees(state[flight.pitch]), math.degrees(state[flight.roll]),
                         state[props[0].speed], math.degrees(state[flaps[0].angle]),
                         float(-water[2]) / weight, float(-water[0]) / weight,
                         max(float(np.max(h.immersion_m)) for h in out.hulls.values()),
                         float(-accel[2]) / G_MS2, float(-accel[0]) / G_MS2,
                         "away" if away and now >= boat.fly_s else
                         "flying" if flying else "hulls"])
    return rows


def report(vessel: str, cases: list[str], folder: Path) -> None:
    """The tables of the page."""
    import numpy as np

    boat, found = BOATS[vessel], {}
    for case in cases:
        rows = json.loads((folder / f"{vessel}_{case}.json").read_text())
        found[case] = (np.array([r[:-1] for r in rows], dtype=float), [r[-1] for r in rows])
    if "calm" in found:
        a = found["calm"][0]
        print("| Speed, m/s | Time, s | Hull drag / weight | Hull lift / weight | Pitch, deg "
              "| Force left to go faster / weight |\n|---|---|---|---|---|---|")
        for speed in np.arange(1.0, 0.98 * a[:, 1].max(), 0.5 if vessel == "minipoc" else 1.0):
            i = int(np.argmax(a[:, 1] >= speed))
            near = slice(max(i - 4, 0), i + 5)
            print(f"| {speed:g} | {a[i, 0]:.2f} | {a[near, 8].mean():.3f} "
                  f"| {a[near, 7].mean():.2f} | {a[i, 3]:.1f} | {-a[near, 11].mean():.3f} |")
        print()
    print("| Case | Handover, s | Last wet step before the end or the loss of thrust, s "
          "| Pitch to there, deg | Height in its last 5 s, m |\n|---|---|---|---|---|")
    for case, (a, mode) in found.items():
        end = boat.fly_s if case in ("land", "cut", "crash") else boat.end_s
        run = a[a[:, 0] <= end]
        wet = np.flatnonzero(run[:, 9] > 0)
        late = run[run[:, 0] > end - 5.0]
        start = f"{a[mode.index('flying'), 0]:.2f}" if "flying" in mode else "none"
        print(f"| {case} | {start} | {run[wet[-1], 0]:.2f} | {run[:, 3].min():.1f} to "
              f"{run[:, 3].max():.1f} | {late[:, 2].min():.3f} to {late[:, 2].max():.3f} |")
    print("\n| Case | First touch, s after | Speed, m/s | Pitch, deg | Up, largest, mean of 4 "
          "steps, g | Back, g | Deepest, m | Pitch, deg | Roll, largest, deg "
          "| End: speed, height, pitch |\n|" + "---|" * 10)
    for case in ("land", "cut", "crash"):
        if case not in found:
            continue
        b = found[case][0]
        b = b[b[:, 0] > boat.fly_s]
        i = int(np.argmax(b[:, 9] > 0))
        up, back = (np.convolve(b[i:, k], np.ones(4) / 4, "valid").max() for k in (10, 11))
        print(f"| {case} | {b[i, 0] - boat.fly_s:.2f} | {b[i, 1]:.2f} | {b[i, 3]:.1f} | {up:.2f} "
              f"| {back:.2f} | {b[:, 9].max():.3f} | {b[:, 3].min():.1f} to {b[:, 3].max():.1f} "
              f"| {np.abs(b[:, 4]).max():.1f} | {b[-1, 1]:.2f}, {b[-1, 2]:.3f}, {b[-1, 3]:.1f} |")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report", "controller"))
    parser.add_argument("--vessel", choices=tuple(BOATS), required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=CASES, default=None)
    a = parser.parse_args()
    folder: Path = a.folder.expanduser().resolve()
    cases: list[str] = a.case or list(CASES)
    if a.what == "controller":
        return controller(a.vessel, folder)
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.what == "fly":
        import hydrosandbox as hs

        run = hs.plant.load_run(ROOT / f"vessels/{a.vessel}/plant_take_off.py")
        for case in cases:
            rows = fly(a.vessel, case, run, folder)
            (folder / f"{a.vessel}_{case}.json").write_text(json.dumps(rows))
    report(a.vessel, cases, folder)


if __name__ == "__main__":
    main()
