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
these boats. The two processes send one JSON line each way at each controller instant (50 ms), in
lockstep, through the `PlantLink` of FS2, as in `scripts/sifly_take_off.py`.
"""

import argparse
import dataclasses
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
PERIOD_S = 0.05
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
    """The FS2 side. The solvers print on stdout, so the lines go to a copy of it."""
    lines = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    from fcs_apps.compositions import load  # type: ignore[import-not-found]
    from fcs_apps.compositions.plant_link import (  # type: ignore[import-not-found]
        Actuators,
        Facts,
        PlantLink,
        Truth,
    )

    composition = load(vessel).controller()
    plan = composition.strategies["lqi"]
    plan = plan.hs or plan
    strategy = plan.strategy(cache)
    setpoint = {**composition.default_setpoint, **plan.setpoint}
    facts = json.loads(sys.stdin.readline())
    link = PlantLink(composition.hs, Facts(facts["dt_s"], PERIOD_S, tuple(facts["controls"])),
                     1.0 / composition.rate_hz)
    height, flying = 0.0, False
    lines.write("ready\n")
    for text in sys.stdin:
        got = json.loads(text)
        link.actuators(Actuators(0, got["truth"]["stamp_ns"], got["actuators"]))
        tick = link.truth(Truth(epoch=0, **got["truth"]))
        if not got["fly"]:
            lines.write("null\n")
            continue
        if not flying:
            strategy.start(tick.x, tick.u)
            # The height of the origin of the FS2 model: the third row of the rotation on it.
            w, x, y, z = got["truth"]["quaternion_wxyz"]
            row = (2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y))
            height, flying = -got["truth"]["position_ned_m"][2] - sum(
                a * b for a, b in zip(row, composition.hs.origin_m, strict=True)), True
        height = min(height + facts["climb_ms"] * PERIOD_S, setpoint["height"])
        out = strategy.step(tick.x, tick.u, {**setpoint, "height": height})
        command = link.command(tick, out)
        lines.write(json.dumps(dict(zip(command.names, command.values, strict=True))) + "\n")


def start_controller(vessel: str, folder: Path, facts: dict[str, Any]) -> subprocess.Popen[str]:
    """The FS2 process, ready: its environment is that of a user with no pixi activation."""
    fcs, pixi = Path(os.environ["FCS_SANDBOX2"]).expanduser(), shutil.which("pixi")
    if pixi is None:
        raise SystemExit("no pixi on the PATH")
    cache = folder / f"controller_{vessel}"
    cache.mkdir(parents=True, exist_ok=True)
    env = {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", ""),
           "PATH": f"{Path(pixi).parent}:/usr/local/bin:/usr/bin:/bin", "JAX_PLATFORMS": "cpu",
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    process = subprocess.Popen(
        [pixi, "run", "--manifest-path", str(fcs / "pixi.toml"), "--locked", "-e", "ros", "python",
         str(Path(__file__).resolve()), "controller", "--vessel", vessel, "--folder", str(cache)],
        cwd=cache, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
        stderr=(folder / f"controller_{vessel}.log").open("a"))
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(json.dumps(facts) + "\n")
    if process.stdout.readline() != "ready\n":
        raise SystemExit(f"the controller did not start: see {folder}/controller_{vessel}.log")
    return process


def fly(vessel: str, case: str, run: Any, folder: Path) -> list[list[Any]]:
    """One flight: a row of `FIELDS` for each step."""
    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.plant.core import _truth
    from hydrosandbox.sim import body
    from hydrosandbox.sim.actuators import Command
    from hydrosandbox.sim.statics import G_MS2

    boat, sim, flight = BOATS[vessel], run.simulator, hs.flight
    craft, dt = sim.craft, sim.solve.dt_s
    controls = {c.name: c for c in craft.controls()}
    props = [t for t in craft.things() if isinstance(t, hs.Propeller)]
    flaps = [t for t in craft.things() if isinstance(t, hs.Flap)]
    states = [t.speed if isinstance(t, hs.Propeller) else t.angle for t in craft.things()]
    weight = G_MS2 * (craft.body.mass_kg + sum(
        p.mass_kg for p in craft.parts if isinstance(p, hs.PointMass)))
    sea = None
    if case == "sea":
        sea = hs.Sea.jonswap(significant_height_m=boat.sea[0], peak_period_s=boat.sea[1],
                             from_deg=0.0, seed=1)
    state = sim.rest_state(height_m=run.rest.height_m, pitch_rad=run.rest.pitch_rad)
    process = start_controller(vessel, folder, {"dt_s": dt, "controls": list(controls),
                                                "climb_ms": boat.climb_ms})
    assert process.stdin is not None and process.stdout is not None
    values, flying, rows = dict.fromkeys(controls, 0.0), False, []
    every, away = round(PERIOD_S / dt), case in ("land", "cut", "crash")
    try:
        for step in range(round(boat.end_s / dt)):
            now = step * dt
            if step % every == 0:
                truth = _truth(state)
                flying = flying or state[flight.surge] >= boat.handover_ms
                process.stdin.write(json.dumps({
                    "fly": flying, "actuators": {str(h): state[h] for h in states},
                    "truth": {"step": step, "stamp_ns": round(now * 1e9),
                              "position_ned_m": list(truth.position_ned_m),
                              "quaternion_wxyz": list(truth.quaternion_wxyz),
                              "velocity_body_ms": list(truth.velocity_body_ms),
                              "rate_body_rads": list(truth.rate_body_rads),
                              "command": values}}) + "\n")
                text = process.stdout.readline()
                if not text:
                    raise SystemExit(f"the controller stopped: see {folder}")
                values = json.loads(text)
                if values is None:
                    values = dict.fromkeys(controls, 0.0)
                    values |= {p.command.name: boat.shaft_revs for p in props}
                    values |= {f.command.name: math.radians(boat.flap_deg) for f in flaps}
                    values |= {n: math.radians(boat.rake_deg) for n in controls if "rake" in n}
                if away and now >= boat.fly_s - 1e-9:
                    part = max(0.0, 1.0 - (now - boat.fly_s) / 8.0) if case == "land" else 0.0
                    values |= {p.command.name: part * values[p.command.name] for p in props}
                    if case == "crash":
                        values |= {f.command.name: f.limits_rad[0] for f in flaps}
            before = state._nu.copy()
            out = sim.advance(state, Command({controls[n]: v for n, v in values.items()},
                                             sim._state_ids), sea=sea)
            if not out.stepped:
                raise SystemExit(f"fault at {state.time_s} s: "
                                 f"{[line.text for line in out.health_lines]}")
            turn = body.rotation(state._attitude)
            water = turn @ sum(h.wrench_body[:3] for h in out.hulls.values())
            accel = turn @ ((state._nu - before)[:3] / dt + np.cross(before[3:], before[:3]))
            rows.append([state.time_s, state[flight.surge], state[flight.height],
                         math.degrees(state[flight.pitch]), math.degrees(state[flight.roll]),
                         state[props[0].speed], math.degrees(state[flaps[0].angle]),
                         float(-water[2]) / weight, float(-water[0]) / weight,
                         max(float(np.max(h.immersion_m)) for h in out.hulls.values()),
                         float(-accel[2]) / G_MS2, float(-accel[0]) / G_MS2,
                         "away" if away and now >= boat.fly_s else
                         "flying" if flying else "hulls"])
    finally:
        process.stdin.close()
        process.wait(timeout=60)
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
