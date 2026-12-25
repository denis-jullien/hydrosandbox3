"""The SiFly from rest to flight and back with the take-off strategy of the FS2 controller: checks
T8 and T9 of `docs/superpowers/specs/2026-12-24-sifly-take-off-design.md`, in the section "From
rest to flight and back" of `docs/validation/sifly.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the SiFly> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run python scripts/sifly_take_off.py fly --folder <folder> [--case calm]
    pixi run python scripts/sifly_take_off.py report --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all) and writes `<case>.json`. `report`
prints the tables again from the files. The folder must be outside the repository.

The plant is the solve `full_band=2` of `vessels/sifly/sifly.py` from `Simulator.rest_state` at the
floating position `FLOAT`. The controller is the strategy `takeoff` of the FS2 composition `sifly`
with no change, in the FS2 environment `ros`: this same file, started as `controller`. The two
processes send one JSON line each way at each controller instant (50 ms), in lockstep, through the
`PlantLink` of FS2. There is no ROS here, so this script can fly a sea and a cut of the thrust; the
ROS loop is `ros/scripts/vessel_loop_gate.py --vessel sifly_take_off`.
The strategy reads the true state (the radars read wrong under water). It is armed at `ARM_S`.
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
FLOAT = (-0.05232, math.radians(-2.195))
"""Height, m, and pitch of the craft at rest with no thrust: the zero of the heave and the pitch
acceleration of the plant (check T4)."""
ARM_S = 1.0
PERIOD_S = 0.05
SETPOINT = {"height": 0.20, "speed": 6.0, "turn_rate": 0.0}
"""The setpoint of `vessels/sifly/plant.py`."""
FIELDS = ("time_s", "speed_ms", "height_m", "pitch_deg", "roll_deg", "shaft_revs", "shaft_cmd_revs",
          "elevator_deg", "hull_lift_n", "hull_depth_m", "mode")


@dataclasses.dataclass(frozen=True)
class Case:
    """One flight. All values are chosen; no source."""

    seconds: float
    sea: tuple[float, float, int] | None = None
    """JONSWAP from ahead: height m, period s, seed."""
    cut_s: float | None = None
    """From this time: shaft command 0 and elevators 0, as the mode `CUT` of the FS2 strategy."""


CASES = {
    "calm": Case(15.0),
    "sea1": Case(15.0, sea=(0.10, 3.0, 1)),
    "sea2": Case(15.0, sea=(0.10, 3.0, 2)),
    "cut": Case(20.0, cut_s=10.0),
    "cut_sea": Case(20.0, sea=(0.10, 3.0, 1), cut_s=10.0),
}


def controller(cache: Path) -> None:
    """The FS2 side (module docstring). The solvers print on stdout, so the lines go to a copy of
    it and stdout itself goes to stderr."""
    lines = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)
    from fcs_apps.compositions import load  # type: ignore[import-not-found]
    from fcs_apps.compositions.plant_link import (  # type: ignore[import-not-found]
        Actuators,
        Facts,
        PlantLink,
        Truth,
    )

    composition = load("sifly").controller()
    plan = composition.strategies["takeoff"]
    strategy = plan.build(plan.subject(cache, None, True), cache)
    facts = json.loads(sys.stdin.readline())
    link = PlantLink(composition.hs, Facts(facts["dt_s"], PERIOD_S, tuple(facts["controls"])),
                     1.0 / composition.rate_hz)
    model = composition.hs.model
    shaft = model.n_u - 1 if hasattr(model, "n_u") else len(model.controls) - 1
    lines.write("ready\n")
    for text in sys.stdin:
        got = json.loads(text)
        if got["arm"]:
            strategy.tune("takeoff.arm", 1.0)
        link.actuators(Actuators(0, got["truth"]["stamp_ns"], got["actuators"]))
        tick = link.truth(Truth(epoch=0, **got["truth"]))
        if tick.first:
            strategy.start(tick.x, tick.u[:shaft])
        # The strategy adds the shaft itself, from the measured speed (`throttle_rom` of FS2).
        out = strategy.step(tick.x, tick.u[:shaft], SETPOINT)
        command = link.command(tick, out)
        lines.write(json.dumps({"names": command.names, "values": command.values,
                                "mode": strategy.mode.value}) + "\n")


def start_controller(folder: Path, dt_s: float, controls: list[str]) -> subprocess.Popen[str]:
    """The FS2 process, ready: its environment is that of a user with no pixi activation."""
    fcs, pixi = Path(os.environ["FCS_SANDBOX2"]).expanduser(), shutil.which("pixi")
    if pixi is None:
        raise SystemExit("no pixi on the PATH")
    cache = folder / "controller"
    cache.mkdir(parents=True, exist_ok=True)
    env = {"HOME": os.environ["HOME"], "USER": os.environ.get("USER", ""),
           "PATH": f"{Path(pixi).parent}:/usr/local/bin:/usr/bin:/bin", "JAX_PLATFORMS": "cpu",
           "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    process = subprocess.Popen(
        [pixi, "run", "--manifest-path", str(fcs / "pixi.toml"), "--locked", "-e", "ros", "python",
         str(Path(__file__).resolve()), "controller", "--folder", str(cache)],
        cwd=cache, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
        stderr=(folder / "controller.log").open("a"))
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(json.dumps({"dt_s": dt_s, "controls": controls}) + "\n")
    if process.stdout.readline() != "ready\n":
        raise SystemExit(f"the controller did not start: see {folder / 'controller.log'}")
    return process


def fly(case: Case, sim: Any, folder: Path) -> list[list[Any]]:
    """One flight: a row of `FIELDS` for each step."""
    import numpy as np

    import hydrosandbox as hs
    from hydrosandbox.plant.core import _truth
    from hydrosandbox.sim.actuators import Command

    craft, flight, dt = sim.craft, hs.flight, sim.solve.dt_s
    controls = {c.name: c for c in craft.controls()}
    angle = craft.thing("elevator_p", hs.MovingPanel)
    shaft = craft.thing("shaft", hs.Propeller)
    states = [t.speed if isinstance(t, hs.Propeller) else t.angle for t in craft.things()]
    sea = None
    if case.sea is not None:
        sea = hs.Sea.jonswap(significant_height_m=case.sea[0], peak_period_s=case.sea[1],
                             from_deg=0.0, seed=case.sea[2])
    state = sim.rest_state(height_m=FLOAT[0], pitch_rad=FLOAT[1])
    process = start_controller(folder, dt, list(controls))
    assert process.stdin is not None and process.stdout is not None
    values, mode, rows = dict.fromkeys(controls, 0.0), "floating", []
    every, armed = round(PERIOD_S / dt), False
    try:
        for step in range(round(case.seconds / dt)):
            if step % every == 0:
                truth = _truth(state)
                arm = not armed and step * dt >= ARM_S - 1e-9
                process.stdin.write(json.dumps({
                    "arm": arm,
                    "actuators": {str(h): state[h] for h in states},
                    "truth": {"step": step, "stamp_ns": round(step * dt * 1e9),
                              "position_ned_m": list(truth.position_ned_m),
                              "quaternion_wxyz": list(truth.quaternion_wxyz),
                              "velocity_body_ms": list(truth.velocity_body_ms),
                              "rate_body_rads": list(truth.rate_body_rads),
                              "command": values}}) + "\n")
                armed = armed or arm
                text = process.stdout.readline()
                if not text:
                    raise SystemExit(f"the controller stopped: see {folder / 'controller.log'}")
                answer = json.loads(text)
                values = dict(zip(answer["names"], answer["values"], strict=True))
                mode = answer["mode"]
                if case.cut_s is not None and step * dt >= case.cut_s - 1e-9:
                    values, mode = dict.fromkeys(controls, 0.0), "cut"
            command = Command({controls[n]: v for n, v in values.items()}, sim._state_ids)
            out = sim.advance(state, command, sea=sea)
            if not out.stepped:
                raise SystemExit(f"fault at {state.time_s} s: "
                                 f"{[line.text for line in out.health_lines]}")
            (board,) = out.hulls.values()
            rows.append([state.time_s, state[flight.surge], state[flight.height],
                         math.degrees(state[flight.pitch]), math.degrees(state[flight.roll]),
                         state[shaft.speed], values[shaft.command.name],
                         math.degrees(state[angle.angle]), float(-board.wrench_body[2]),
                         float(np.max(board.immersion_m)), mode])
    finally:
        process.stdin.close()
        process.wait(timeout=60)
    return rows


def report(cases: list[str], folder: Path) -> None:
    """The tables of the page."""
    import numpy as np

    print("| Case | Handover: time after arming, s | Speed, m/s | Height, m | Pitch, largest "
          "before it, deg | Height, largest, m | Last touch of the board after the handover, s "
          "| Height 5 s to the end or the cut, m | Pitch there, deg | Shaft, largest, rev/s |")
    print("|" + "---|" * 10)
    cuts = []
    for name in cases:
        case, rows = CASES[name], json.loads((folder / f"{name}.json").read_text())
        a = np.array([r[:-1] for r in rows], dtype=float)
        flying = np.array([r[-1] == "flying" for r in rows])
        if not flying.any():
            print(f"| {name} | no handover: {rows[-1]} |" + " |" * 8)
            continue
        t, end = a[:, 0], case.cut_s or case.seconds
        i = int(np.argmax(flying))
        wet = np.flatnonzero((a[:, 9] > 0) & (t > t[i]) & (t <= end))
        hold = (t > ARM_S + 5.0) & (t <= end)
        print(f"| {name} | {t[i] - ARM_S:.2f} | {a[i, 1]:.2f} | {a[i, 2]:.3f} "
              f"| {a[:i + 1, 3].max():.2f} | {a[t <= end, 2].max():.3f} "
              f"| {'none' if not len(wet) else f'{t[wet[-1]] - t[i]:.2f}'} "
              f"| {a[hold, 2].min():.3f} to {a[hold, 2].max():.3f} "
              f"| {a[hold, 3].min():.2f} to {a[hold, 3].max():.2f} | {a[:, 5].max():.1f} |")
        if case.cut_s is not None:
            b = a[t > case.cut_s]
            first = int(np.argmax(b[:, 9] > 0))
            slow = np.flatnonzero(b[:, 1] < 1.0)
            cuts.append(
                f"| {name} | {b[first, 0] - case.cut_s:.2f} | {b[first, 1]:.2f} "
                f"| {b[first, 3]:.2f} | {np.convolve(b[:, 8], np.ones(4) / 4, 'valid').max():.0f} "
                f"| {1000 * b[:, 9].max():.0f} | {b[:, 3].min():.2f} to {b[:, 3].max():.2f} "
                f"| {'none' if not len(slow) else f'{b[slow[0], 0] - case.cut_s:.2f}'} "
                f"| {b[-1, 1]:.2f}, {b[-1, 2]:.3f}, {b[-1, 3]:.2f} |")
    if cuts:
        print("\n| Case | First touch after the cut, s | Speed there, m/s | Pitch there, deg "
              "| Board lift, largest, mean of 4 steps, N | Deepest, mm | Pitch, deg "
              "| Below 1 m/s, s | End: speed, height, pitch |")
        print("|" + "---|" * 9)
        print("\n".join(cuts))


def simulator() -> Any:
    """The take-off solve of the craft file with its kept tables."""
    import hydrosandbox as hs

    loaded = hs.load(ROOT / "vessels/sifly/sifly.py", params={"full_band": 2})
    if loaded.solve is None:
        raise SystemExit("the craft file has no solve")
    return hs.build(loaded.craft, hs.mesh(loaded.craft, loaded.solve), loaded.solve,
                    store=hs.Store(Path(os.environ["HS_STORE"]).expanduser()))


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report", "controller"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=tuple(CASES), default=None)
    a = parser.parse_args()
    folder, cases = a.folder.expanduser().resolve(), a.case or list(CASES)
    if a.what == "controller":
        return controller(folder)
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.what == "fly":
        sim = simulator()
        for name in cases:
            rows = fly(CASES[name], sim, folder)
            (folder / f"{name}.json").write_text(json.dumps(rows))
    report(cases, folder)


if __name__ == "__main__":
    main()
