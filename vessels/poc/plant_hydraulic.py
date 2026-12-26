"""The run file of the POC with its flight-control hydraulics (POC hydraulics design 5.3 and 5.6,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`).

    run = hs.plant.load_run("vessels/poc/plant_hydraulic.py")   # needs HS_STORE

The run is that of `trimmed.py` beside it, as `plant.py`, but the Hopsan model
`hydraulics/poc_fmu.fmu` moves the two flaps, the two rakes and the two yaw joints in place of
their lags. The propellers keep their lags. The craft has another mechanism id than that of
`plant.py`, so this run makes its own trim, from the same pins and ties.

Limits:

- The sheets of the model have placeholders (design 7), so this run shows how the boat reacts to
  hydraulics of this kind. It does not show the performance of the boat.
- Which way a yaw rod moves for a positive yaw, on each side of the boat, is not known. The README
  of the sheets takes "extend is plus" for the two sides, and so does this file.
"""

import runpy
from dataclasses import replace
from pathlib import Path

SHARED = runpy.run_path(str(Path(__file__).resolve().with_name("trimmed.py")))

run = replace(SHARED["trimmed"](lagged=False), drive=SHARED["hydraulics"])
