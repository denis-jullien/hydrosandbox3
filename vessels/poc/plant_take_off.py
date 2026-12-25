"""The run file of the POC from rest: the plant starts with the hulls on calm water, with no speed,
and a controller takes it to the flight of `plant.py` (hull take-off and landing design,
`docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md`).

    run = hs.plant.load_run("vessels/poc/plant_take_off.py")   # needs HS_STORE

The run is that of `trimmed.py` beside it with `at_rest=True`. A controller of this run reads the
true state. The FS2 `lqi` of the POC is for 18 kt and more: `scripts/boat_take_off.py` shows a
flight that gets there.
"""

import runpy
from pathlib import Path

run = runpy.run_path(str(Path(__file__).resolve().parent / "trimmed.py"))["trimmed"](at_rest=True)
