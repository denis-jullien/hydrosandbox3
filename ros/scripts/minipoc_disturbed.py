"""The MiniPOC with the FS2 controller, in a push and in a head sea: section 9 of
`docs/validation/minipoc_loop.md`.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store with the drag and hull tables of the MiniPOC> \\
        systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \\
        pixi run -e ros python ros/scripts/minipoc_disturbed.py fly --folder <folder>
    pixi run -e ros python ros/scripts/minipoc_disturbed.py report --folder <folder>

`fly` flies the cases (`--case`, repeatable; the default is all) one after the other with the
`first-loop` gate of `vessel_loop_gate.py` (lockstep, 5 s and then 20 s) and prints the tables.
One case takes about 1 minute. `report` prints the tables again from the files of the folder,
which must be outside the repository.

This file is also the run file of the gate: `vessels/minipoc/plant.py` with the case that the
environment variable `MINIPOC_CASE` names. The verdict of the gate is on a band of 0.05 m about
the trim height for calm water, so `holds` False is normal here: read the tables.

A stated limit: the plant node has no input for an outside force, so the push replaces the
method `advance` of the simulator of this run. The same method writes the hull loads of each
step to `hull_<case>.jsonl`.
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
# The push: an impulse of 300 N s down at the centre of gravity. All values are chosen; no source.
PUSH_N, PUSH_AT_S, PUSH_S = 2000.0, 15.0, 0.15
# The sea: JONSWAP from ahead. The height and the period are chosen; no source.
SEA_HEIGHT_M, SEA_PERIOD_S = 0.25, 2.5
CASES: dict[str, int | None] = {"push": None, "sea1": 1, "sea2": 2}  # the seed of the sea
SETTLE_S, SECONDS = 5.0, 20.0
BACK_WITHIN_M = 0.010
WEIGHT_N = 55.54 * 9.80665


def disturbed_run(case: str, log: Path) -> Any:
    """The run of `vessels/minipoc/plant.py` with the push or the sea of `case`."""
    import hydrosandbox as hs
    from hydrosandbox.plant import load_run
    from hydrosandbox.sim.trim import ROW_ORDER

    seed = CASES[case]
    run = load_run(ROOT / "vessels/minipoc/plant.py")
    sim = run.simulator
    if seed is not None:
        run = dataclasses.replace(run, sea=hs.Sea.jonswap(
            significant_height_m=SEA_HEIGHT_M, peak_period_s=SEA_PERIOD_S, from_deg=0.0,
            seed=seed))
    arm_m = float(sim.craft.body.cg_m[0])
    plain = sim.advance
    file = log.open("w")

    def advance(state: Any, command: Any, outside: Any = None, sea: Any = None) -> Any:
        t = state.time_s
        if seed is None and PUSH_AT_S - 1e-9 <= t < PUSH_AT_S + PUSH_S - 1e-9:
            outside = {ROW_ORDER[2]: PUSH_N, ROW_ORDER[4]: -arm_m * PUSH_N}
        out = plain(state, command, outside=outside, sea=sea)
        hulls = list(out.hulls.values())
        if not hulls:
            raise RuntimeError("the store has no hull tables of the MiniPOC (hs hull)")
        file.write(json.dumps([t, sum(float(-h.wrench_body[2]) for h in hulls),
                               max(float(h.immersion_m.max()) for h in hulls)]) + "\n")
        file.flush()
        return out

    sim.advance = advance
    return run


def fly(case: str, folder: Path) -> None:
    """One lockstep flight of the gate with this file as the run file."""
    command = [sys.executable, str(ROOT / "ros/scripts/vessel_loop_gate.py"), "first-loop",
               "--vessel", "minipoc", "--strategy", "lqi", "--run", str(Path(__file__).resolve()),
               "--settle", str(SETTLE_S), "--seconds", str(SECONDS), "--folder", str(folder),
               "--label", case]
    log = folder / f"gate_{case}.log"
    with log.open("w") as out:
        code = subprocess.run(command, check=False, cwd=ROOT, stdout=out,
                              stderr=subprocess.STDOUT, env={
                                  **os.environ, "MINIPOC_CASE": case,
                                  "MINIPOC_LOG": str(folder)}).returncode
    if code:
        raise SystemExit(f"{case}: the gate gave exit code {code}; see {log}")


def series(case: str, folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """The flight of epoch 1: `(t, height of the controller point, pitch deg, roll deg, speed)`
    of each step, and `(t, lift N, depth m)` of the hulls."""
    from vessel_loop_gate import point_height_m

    result = json.loads((folder / f"first_loop_{case}.json").read_text())
    rows = []
    for step, position, quaternion, velocity, *_ in result["series"]["truth"]:
        w, x, y, z = quaternion
        rows.append((step * result["dt_s"],
                     point_height_m(position, quaternion, result["controller_point_m"]),
                     math.degrees(math.asin(2.0 * (w * y - z * x))),
                     math.degrees(math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))),
                     math.sqrt(sum(v * v for v in velocity))))
    hull = np.array([json.loads(line)
                     for line in (folder / f"hull_{case}.jsonl").read_text().splitlines()])
    start = int(np.flatnonzero(hull[:, 0] <= hull[:, 0].min() + 1e-9)[-1])  # after the reset
    return np.array(rows), hull[start:]


def report(cases: list[str], folder: Path) -> None:
    """The tables of section 9."""
    target = json.loads((folder / f"first_loop_{cases[0]}.json").read_text())["setpoint"]["height"]
    print("| Case | Span, s | Height, m | Height error, mm rms | Pitch, deg | Roll, deg "
          "| Speed, m/s | Hull steps in water | Deepest, mm | Hull lift, 20 ms, weights |")
    print("|" + "---|" * 10)
    last = ""
    for case in cases:
        rows, hull = series(case, folder)
        spans = [("start", 0.0, SETTLE_S), ("flight", SETTLE_S, SETTLE_S + SECONDS)]
        if case == "push":
            spans = [("calm", 0.0, PUSH_AT_S), ("push", PUSH_AT_S, SETTLE_S + SECONDS)]
        for name, low, high in spans:
            a = rows[(rows[:, 0] >= low - 1e-9) & (rows[:, 0] < high - 1e-9)]
            b = hull[(hull[:, 0] >= low - 1e-9) & (hull[:, 0] < high - 1e-9)]
            lift = np.convolve(b[:, 1], np.ones(4) / 4, "valid") / WEIGHT_N
            rms = 1000.0 * math.sqrt(float(np.mean((a[:, 1] - target) ** 2)))
            print(f"| {case}, {name} | {low:g} to {high:g} | {a[:, 1].min():.3f} to "
                  f"{a[:, 1].max():.3f} | {rms:.1f} | {a[:, 2].min():.2f} to {a[:, 2].max():.2f} "
                  f"| {np.abs(a[:, 3]).max():.2f} | {a[:, 4].min():.2f} to {a[:, 4].max():.2f} "
                  f"| {int((b[:, 2] > 0).sum())} of {len(b)} | {1000 * b[:, 2].max():.0f} "
                  f"| {lift.min():.2f} to {lift.max():.2f} |")
        if case == "push":
            after = rows[rows[:, 0] >= PUSH_AT_S - 1e-9]
            out = np.flatnonzero(np.abs(after[:, 1] - target) > BACK_WITHIN_M)
            back = after[out[-1], 0] - PUSH_AT_S if len(out) else 0.0
            last = (f"\nBack within {1000 * BACK_WITHIN_M:g} mm of {target:.2f} m: {back:.2f} s "
                    "after the start of the push.")
    print(last)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("what", choices=("fly", "report"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--case", action="append", choices=tuple(CASES), default=None)
    a = parser.parse_args()
    folder, cases = a.folder.expanduser().resolve(), a.case or list(CASES)
    if folder.is_relative_to(ROOT):
        raise SystemExit("--folder must be outside the repository")
    folder.mkdir(parents=True, exist_ok=True)
    if a.what == "fly":
        for case in cases:
            fly(case, folder)
    report(cases, folder)


if __name__ == "__main__":
    main()
elif "MINIPOC_CASE" in os.environ:
    run = disturbed_run(os.environ["MINIPOC_CASE"], Path(os.environ["MINIPOC_LOG"])
                        / f"hull_{os.environ['MINIPOC_CASE']}.jsonl")
