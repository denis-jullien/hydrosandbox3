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

import math
import runpy
from dataclasses import replace
from pathlib import Path

from hydrosandbox.plant import fmu_drive

HERE = Path(__file__).resolve().parent

# The rod of each thing: the prefix of its variables in the FMU (P port, S starboard), the lever
# in m, the end angle and the sense. The origin of the levers, the end angles and the senses is
# `hydraulics/README.md`, "Interface sign conventions" (design review 2026-12-15).
LINKS = tuple(
    fmu_drive.RodLink(f"{kind}_{side}", f"{kind}_{letter}", lever_m, math.radians(end_deg),
                      retract_is_plus)
    for kind, lever_m, end_deg, retract_is_plus in (
        ("flap", 0.14, 15.0, True),
        ("rake", 0.98, 4.0, False),
        ("yaw", 0.25, 35.0, False),   # the sense is not known (module docstring)
    )
    for side, letter in (("port", "P"), ("stbd", "S"))
)


def hydraulics() -> fmu_drive.FmuDrive:
    """A new drive. The internal step of 50 us and the settling of 2 s come from the measurement
    of the design, section 4: against 20 us the angles differ by 0.06 deg or less (measured with the
    actuator loop before 2026-12-23). After 2 s at the trim each surface is within 0.005 deg of its
    reference (`docs/validation/poc_actuator_loop.md`, section 3)."""
    return fmu_drive.FmuDrive(HERE / "hydraulics" / "poc_fmu.fmu", LINKS,
                              internal_step_s=5e-5, settle_s=2.0)


run = replace(runpy.run_path(str(HERE / "trimmed.py"))["trimmed"](lagged=False), drive=hydraulics)
