"""The run file of the POC: the craft of the ROS plant node (POC craft design 6.10,
`docs/superpowers/specs/2026-12-21-poc-craft-design.md`).

    run = hs.plant.load_run("vessels/poc/plant.py")   # needs HS_STORE

The run is that of `trimmed.py` beside it: 25 kt, the body origin 1.0 m above calm water, each
flap, joint and propeller behind the first-order lag of `poc.py`. The values and their origins are
in that file. `plant_hydraulic.py` is the same run with the hydraulics in place of six lags.
"""

import runpy
from pathlib import Path

run = runpy.run_path(str(Path(__file__).resolve().parent / "trimmed.py"))["trimmed"]()
