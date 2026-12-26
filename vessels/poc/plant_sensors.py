"""The run file of the POC with its hydraulics and its sensors: six A212 radars and a VN-300.

    run = hs.plant.load_run("vessels/poc/plant_sensors.py")   # needs HS_STORE

It is the run of `plant_hydraulic.py` with the sensor suite, for a controller that flies from the
sensors (the FS2 strategy `mpc_waves`). The plant node publishes each sample on
`/fcs/sensors/<name>`.

Limits:

- The boat is to have six radars of the type A212 (Denis, 2026-12-26). Their places are not known
  here. The places are the best layout of the calculation in `docs/validation/poc_radar_layout.md`:
  three pairs, 14, 9.5 and 1 m from the transom, 3.029 m to each side (half of the distance between
  the demihulls, FS2 `poc/physical.py` CLBEAM), 0.10 m above the base line. FS2 has the same places
  in `fcs_vessels/poc/waves.py`.
- The errors of the A212 are those of its simulator (`hs.A212Model`). None was measured above water.
- The VN-300 is at the origin of the FS2 model. No source: the place on the boat is not known.
"""

import runpy
from dataclasses import replace
from pathlib import Path

import hydrosandbox as hs

SHARED = runpy.run_path(str(Path(__file__).resolve().with_name("trimmed.py")))
# Name -> place in body axes (forward, starboard, down) from the body origin.
RADARS = {f"radar_{end}_{side}": (x_m, sign * 6.057625 / 2, -0.10)
          for end, x_m in (("bow", 14.0), ("mid", 9.5), ("aft", 1.0))
          for side, sign in (("port", -1.0), ("stbd", 1.0))}


def a212(name: str) -> hs.A212Model:
    """The A212 of the radar part `name`. Each number is one that the docstring of `hs.A212Model`
    gives, with its origin in `tests/data/sensors/SOURCE.md`."""
    return hs.A212Model(
        name, name,
        frame_period_s=0.01, frame_measure_s=0.00925,
        range_noise_m=0.001962, closing_noise_ms=0.05198,
        slope_spread=0.08797, slope_floor=0.020, slope_noise_across=0.0245,
        min_m=0.30, max_m=2.38, max_angle_deg=30.0)


run = replace(
    SHARED["trimmed"](lagged=False, sensors=(
        (*(hs.HeightRadar(name, at) for name, at in RADARS.items()),
         hs.Vn300("imu", SHARED["CONTROLLER_POINT_M"])),
        hs.SensorSuite((*map(a212, RADARS), hs.Vn300Model("imu", "imu")), seed=1))),
    drive=SHARED["hydraulics"])
