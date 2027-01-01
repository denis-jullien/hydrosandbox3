"""The part that the run files of the POC share: `trimmed` gives the run at the trim (POC craft
design 6.10, `docs/superpowers/specs/2026-12-21-poc-craft-design.md`; POC hydraulics design 5.6,
`docs/superpowers/specs/2026-12-22-poc-hydraulics-design.md`).

    trimmed = runpy.run_path(str(HERE / "trimmed.py"))["trimmed"]   # in a run file beside it

`hs.plant.load_run` does not change `sys.path`, so a run file cannot import this file.

`trimmed` loads the craft file `poc.py` beside it, builds the simulator with the kept section
tables and the sensors that the run file gives (none by default), and trims the craft as the
acceptance of the craft does (design 6.9 item 5): 25 kt (12.861 m/s), pitch 0, the body origin
1.0 m above calm water, the two sides tied, yaw 0;
the flaps, the rakes and the shafts are free. The controller period is 0.05 s (4 steps of
0.0125 s), the period of the FS2 POC controller. The controller point is the origin of the FS2
POC model, the Gomboc point (6.495, 0, 1.72875): at pitch 0 and the 1.0 m trim it is 2.72875 m
above the water. It is not the centre of gravity. The environment variable `HS_STORE` gives the
folder of the store with the kept section tables of the POC (the solve of the craft file has
`tables="kept"`) and the tables of its hulls (`hs hull vessels/poc/poc.py --kept <folder>`).

`hydraulics` gives a new drive with the Hopsan model `hydraulics/poc_fmu.fmu`, for a run with
`lagged=False` (POC hydraulics design 5.3). `FAILURES`: what can fail in that model.

Each value below has its origin, or the words "no source".
"""

import math
import os
from collections.abc import Sequence
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.plant import fmu_drive

HERE = Path(__file__).resolve().parent
KNOT_MS = 1852.0 / 3600.0  # one knot in m/s (1852 m in one nautical mile, 3600 s in one hour)
SPEED_MS = 25 * KNOT_MS  # decision 5 of Denis, 2026-12-20: the first flight at 25 kt and 1.0 m
HEIGHT_M = 1.0  # the same decision; at pitch 0 the base line is 1.0 m above the water at each x

# The origin of the FS2 POC model: the Gomboc point (6.495, 0, 1.72875) (FS2 `poc/physical.py`
# `MODEL_ORIGIN`; Gomboc axes z up), in body axes (forward, starboard, down) from the body origin.
CONTROLLER_POINT_M = (6.495, 0.0, -1.72875)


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


# The failures of the model (hydraulic safe state design, 2027-01-01). A rod retracts for + flap and
# extends for + rake, so the port that the servo valve opens to the pressure is not the same one:
# +1 is P to A (extend), -1 is P to B (retract). `<thing>_enable` `off` wins over a
# valve that is driven open: the spool goes to its spring position (section 11 of the design).
FAILURES = {
    "pump": {"off": fmu_drive.InputFailure("pump_off_in", 1.0, "gives no flow")},
    **{f"{kind}_{side}_enable": {"off": fmu_drive.InputFailure(
        f"{kind}_{letter}_off_in", 1.0, "is off: the servo valve goes to its spring position")}
       for kind in ("flap", "rake", "yaw") for side, letter in (("port", "P"), ("stbd", "S"))},
    **{f"{kind}_{side}": {
        mode: fmu_drive.InputFailure(f"{kind}_{letter}_stuck_in", sign * up,
                                     f"has its servo valve driven open to its {end} limit")
        for mode, sign, end in (("valve_low", -1.0, "lower"), ("valve_high", 1.0, "upper"))}
       for kind, up in (("flap", -1.0), ("rake", 1.0), ("yaw", 1.0))
       for side, letter in (("port", "P"), ("stbd", "S"))},
}


def hydraulics() -> fmu_drive.FmuDrive:
    """A new drive. The internal step of 50 us and the settling of 2 s come from the measurement
    of the design, section 4: against 20 us the angles differ by 0.06 deg or less (measured with the
    actuator loop before 2026-12-23). After 2 s at the trim each surface is within 0.005 deg of its
    reference (`docs/validation/poc_actuator_loop.md`, section 3)."""
    return fmu_drive.FmuDrive(HERE / "hydraulics" / "poc_fmu.fmu", LINKS,
                              internal_step_s=5e-5, settle_s=2.0, failures=FAILURES)


def trimmed(lagged: bool = True, at_rest: bool = False,
            sensors: tuple[Sequence[hs.HeightRadar | hs.Vn300], hs.SensorSuite] | None = None,
            ) -> hs.plant.Run:
    """The run of the POC at its trim, with no drive. With `lagged` False the flaps, the rakes and
    the yaw joints have no actuator (`Craft.without_actuators`), so a drive can move them; the
    propellers keep their lags. The mechanism id of that craft is another one, so its trim is its
    own, from the same pins and ties. With `at_rest` the solve is `full_band=1` of `poc.py` and the
    plant starts with the hulls on calm water, with no speed; the store then needs the drag tables
    of that solve. `sensors`: the sensor parts that the craft gets and the suite that reads them."""
    loaded = hs.load(HERE / "poc.py", params={"full_band": 1} if at_rest else {})
    if loaded.solve is None:
        raise hs.InvalidDefinition(f"{HERE / 'poc.py'} has no solve settings")
    craft, solve = loaded.craft, loaded.solve
    store_folder = os.environ.get("HS_STORE")
    if not store_folder:
        raise hs.InvalidDefinition(
            "the run file of the POC needs the kept section tables: set the environment variable "
            "HS_STORE to the folder of a store that has them (scripts/make_tables.py makes them)")
    if not lagged:
        craft = craft.without_actuators("flap_port", "flap_stbd", "rake_port", "rake_stbd",
                                        "yaw_port", "yaw_stbd")

    parts, suite = ((), None) if sensors is None else sensors
    if parts:
        craft = craft.with_parts(*parts)
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(Path(store_folder)),
                   sensors=suite)

    # The trim of design 6.9 item 5, with the calls of `tests/vessels/test_poc_flight.py`: the
    # starboard command of each pair follows the port command; the pins are the speed, the height
    # (the free surface "wave" of the solve needs a height pin), the pitch 0 and the port yaw 0.
    # The trim solves the six rows; its health lines are listed in `docs/validation/poc_craft.md`,
    # section 5.3.
    flaps = (craft.thing("flap_port", hs.Flap), craft.thing("flap_stbd", hs.Flap))
    yaws = (craft.thing("yaw_port", hs.Joint), craft.thing("yaw_stbd", hs.Joint))
    rakes = (craft.thing("rake_port", hs.Joint), craft.thing("rake_stbd", hs.Joint))
    props = (craft.thing("prop_port", hs.Propeller), craft.thing("prop_stbd", hs.Propeller))
    ties = {stbd.command: port.command for port, stbd in (flaps, yaws, rakes, props)}
    trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(
        {hs.flight.speed: SPEED_MS, hs.flight.height: HEIGHT_M, hs.flight.pitch: 0.0,
         yaws[0].command: 0.0})

    # The controller period 0.05 s is the sample period of the FS2 POC controller (FS2
    # fcs_vessels/poc/control.py:45, SAMPLE), 4 steps of 0.0125 s. The controller point is the
    # origin of the FS2 POC model (CONTROLLER_POINT_M).
    return hs.plant.Run(
        sim, trim,
        controller_period_s=0.05,
        controller_point_m=CONTROLLER_POINT_M,
        # The float with no thrust: this plant at rest, settled (check B1 of the hull take-off and
        # landing design; docs/validation/hull.md, section 10).
        rest=(hs.plant.Rest(height_m=-0.94517, pitch_rad=math.radians(-0.2421)) if at_rest
              else None),
    )
