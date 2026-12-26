"""The run file of the POC with its hydraulics and its sensors: six height radars and a VN-300.

    run = hs.plant.load_run("vessels/poc/plant_sensors.py")   # needs HS_STORE

It is the run of `plant_hydraulic.py` with the sensor suite, for a controller that flies from the
sensors (the FS2 strategy `mpc_waves`). The plant node publishes each sample on
`/fcs/sensors/<name>`.

Limits:

- The boat is to have six radars (Denis, 2026-12-26). Their places and their type are not known
  here. The places are the best layout of the calculation in `docs/validation/poc_radar_layout.md`:
  three pairs, 14, 9.5 and 1 m from the transom, 3.029 m to each side (half of the distance between
  the demihulls, FS2 `poc/physical.py` CLBEAM), 0.10 m above the base line. The type is the A121 of
  the MiniPOC. FS2 has the same places in `fcs_vessels/poc/waves.py`.
- The VN-300 is at the origin of the FS2 model. No source: the place on the boat is not known.
"""

import math
import runpy
from dataclasses import replace
from pathlib import Path

import hydrosandbox as hs

SHARED = runpy.run_path(str(Path(__file__).resolve().with_name("trimmed.py")))
# Name -> place in body axes (forward, starboard, down) from the body origin.
RADARS = {f"radar_{end}_{side}": (x_m, sign * 6.057625 / 2, -0.10)
          for end, x_m in (("bow", 14.0), ("mid", 9.5), ("aft", 1.0))
          for side, sign in (("port", -1.0), ("stbd", 1.0))}


def a121(name: str) -> hs.A121Model:
    """The A121 of the radar part `name`. The settings are those of the MiniPOC
    (`vessels/minipoc/plant.py`, with their origins), but for the range: it has 1.1 m to calm water
    here, and the trough of a 2 m sea must stay inside. No source for 0.2 to 3.2 m."""
    return hs.A121Model(
        name, name,
        frame_period_s=1 / 380, frame_measure_s=0.001,
        footprint=hs.Footprint(half_angle_deg=26.5),
        start_m=0.2, step_m=0.01, num_points=301,
        range_noise_m=0.01479,
        # The echo after the depth filter: FWHM 0.080 m and a triangle of 27 taps of 10 mm, added
        # as variances (a triangle of n taps has the variance ((n + 1)^2 / 4 - 1) / 6 taps^2).
        echo_width_m=math.hypot(0.080 / (2 * math.sqrt(2 * math.log(2))),
                                0.01 * math.sqrt((14**2 - 1) / 6)),
        noise_floor=10 ** (-41 / 20),
        saturation_amplitude=100.0,
    )


run = replace(
    SHARED["trimmed"](lagged=False, sensors=(
        (*(hs.HeightRadar(name, at) for name, at in RADARS.items()),
         hs.Vn300("imu", SHARED["CONTROLLER_POINT_M"])),
        hs.SensorSuite((*map(a121, RADARS), hs.Vn300Model("imu", "imu")), seed=1))),
    drive=SHARED["hydraulics"])
