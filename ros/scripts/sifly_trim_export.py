"""The HS trim of the SiFly run file as a JSON, for the trim check of the controller (controller
design 6.3 and 8.1).

    HS_STORE=<SiFly store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run python ros/scripts/sifly_trim_export.py <out.json> [--run FILE]

It loads the run file (default `vessels/sifly/plant.py`; it needs `HS_STORE`) and writes the
state of step 0 and the trim, in the form that the FS2 script
`packages/fcs-apps/ros/check_hs_trim.py` reads (branch `hs3-contract`):

- `x`: the 19 values of the state of step 0, `StandIn.state_due` of `Plant(run).record` (the
  state that the stand-in sends first): x0 to x15 the true state, the panel angles and the shaft
  speed; x16 to x18 the applied commands (at step 0, the command of the trim).
- `command`: the command of the trim in the contract order (`run.controls`), each value divided
  by the scale of its entry: the values `u` that the controller sends.
- `pitch_rad`, `height_m`: the pitch and the height of the trim.
- `speed_ms`: the speed U = |nu[0:3]| of the trim (`flight.speed`, the pin of the run file), NOT
  the surge u. `surge_ms`: the surge u of the trim (`flight.surge`; x[7]). `speed_is` says so in
  the file.
- `run_file`, `n_x`: the run file and the count of its states.

It needs only `hydrosandbox` (no ROS). It uses the GPU (the build of the simulator).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.plant import Plant, load_run
from hydrosandbox.plant.standin import StandIn

ROOT = Path(__file__).resolve().parents[2]
RUN_FILE = ROOT / "vessels" / "sifly" / "plant.py"


def trim_record(run_file: Path) -> dict[str, object]:
    """The trim of `run_file` in the form of the module docstring."""
    run = load_run(run_file)
    sim, trim = run.simulator, run.trim
    state = StandIn(run).state_due(Plant(run).record)
    if state is None:
        raise RuntimeError(f"{run_file}: the stand-in gives no state at step 0")
    values = {control.name: value for control, value in sim.command(trim).values.items()}
    return {
        "x": list(state.x),
        "command": [values[entry.control] / entry.scale for entry in run.controls],
        "pitch_rad": trim[hs.flight.pitch],
        "speed_ms": trim[hs.flight.speed],
        "height_m": trim[hs.flight.height],
        "surge_ms": trim[hs.flight.surge],
        "speed_is": "speed_ms is the speed U = |nu[0:3]| of the trim (flight.speed, the pin of "
                    "the run file), not the surge u; surge_ms is the surge u (x[7])",
        "run_file": str(run_file),
        "n_x": len(run.states),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("out", type=Path, help="the JSON file to write")
    ap.add_argument("--run", type=Path, default=RUN_FILE, help="the run file (default: SiFly)")
    a = ap.parse_args()
    a.out.write_text(json.dumps(trim_record(a.run), indent=1) + "\n")
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
