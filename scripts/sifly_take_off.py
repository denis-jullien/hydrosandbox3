"""The SiFly from rest to flight and back with the take-off strategy of the FS2 controller: checks
T8 and T9 of `docs/superpowers/specs/2026-12-24-sifly-take-off-design.md`, in the section "From
rest to flight and back" of `docs/validation/sifly.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the SiFly> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run python scripts/sifly_take_off.py fly --folder <folder> [--case calm]
    pixi run python scripts/sifly_take_off.py report --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all) and writes `<case>.json`. `report`
prints the tables again from the files. The folder must be outside the repository.

The plant is that of `vessels/sifly/plant_take_off.py`: at rest, with the board on the water. The
controller is the strategy `takeoff` of the FS2 composition `sifly` with no change
(`scripts/fs2_lockstep.py` is the link to it). There is no ROS here, so this script can fly a sea
and a cut of the thrust; the ROS loop is `ros/scripts/vessel_loop_gate.py --vessel
sifly_take_off`.
The strategy reads the true state (the radars read wrong under water). It is armed at `ARM_S`.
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
ARM_S = 1.0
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
    """The FS2 side (`fs2_lockstep.serve`)."""
    lines = fs2_lockstep.answers()
    from fcs_apps.compositions import load  # type: ignore[import-not-found]

    composition = load("sifly").controller()
    plan = composition.strategies["takeoff"]
    strategy = plan.build(plan.subject(cache, None, True), cache)
    model = composition.hs.model
    shaft = model.n_u - 1 if hasattr(model, "n_u") else len(model.controls) - 1

    def step(tick: Any, got: dict[str, Any]) -> Any:
        if got["arm"]:
            strategy.tune("takeoff.arm", 1.0)
        if tick.first:
            strategy.start(tick.x, tick.u[:shaft])
        # The strategy adds the shaft itself, from the measured speed (`throttle_rom` of FS2).
        out = strategy.step(tick.x, tick.u[:shaft], SETPOINT)
        return out, {"mode": strategy.mode.value}

    fs2_lockstep.serve(composition, lambda _facts: step, lines)


def fly(case: Case, run: Any, folder: Path) -> list[list[Any]]:
    """One flight: a row of `FIELDS` for each step."""
    import numpy as np

    import hydrosandbox as hs

    sim, flight = run.simulator, hs.flight
    craft, dt = sim.craft, sim.solve.dt_s
    controls = {c.name: c for c in craft.controls()}
    angle = craft.thing("elevator_p", hs.MovingPanel)
    shaft = craft.thing("shaft", hs.Propeller)
    sea = None
    if case.sea is not None:
        sea = hs.Sea.jonswap(significant_height_m=case.sea[0], peak_period_s=case.sea[1],
                             from_deg=0.0, seed=case.sea[2])
    state, command = run.start_state(), run.start_command()
    values, mode, rows = dict.fromkeys(controls, 0.0), "floating", []
    every, armed = round(PERIOD_S / dt), False
    with fs2_lockstep.Controller(Path(__file__), [], folder / "controller",
                                 folder / "controller.log", sim) as fs2:
        for step in range(round(case.seconds / dt)):
            if step % every == 0:
                arm = not armed and step * dt >= ARM_S - 1e-9
                answer = fs2.answer(state, step, values, arm=arm)
                armed = armed or arm
                values, mode = answer["values"], answer["mode"]
                if case.cut_s is not None and step * dt >= case.cut_s - 1e-9:
                    values, mode = dict.fromkeys(controls, 0.0), "cut"
                for name, value in values.items():
                    command = command.with_(controls[name], value)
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
        import hydrosandbox as hs

        run = hs.plant.load_run(ROOT / "vessels/sifly/plant_take_off.py")
        for name in cases:
            rows = fly(CASES[name], run, folder)
            (folder / f"{name}.json").write_text(json.dumps(rows))
    report(cases, folder)


if __name__ == "__main__":
    main()
