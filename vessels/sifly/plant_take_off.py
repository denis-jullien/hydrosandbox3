"""The run file of the SiFly from rest: the plant starts with the board on calm water, with no
speed, and a controller takes it to the flight of `plant.py` (take-off design,
`docs/superpowers/specs/2026-12-24-sifly-take-off-design.md`).

    run = hs.plant.load_run("vessels/sifly/plant_take_off.py")   # needs HS_STORE

`HS_STORE` gives the folder of the store with the kept drag tables of the solve `full_band=2` of
`sifly.py` and the tables of the board (`hs hull vessels/sifly/sifly.py --kept <folder>`).

A step takes about 24 ms at 1 m/s and 4 ms at 6 m/s, for 5 ms of flight: fly it in lockstep. The
VN-300 is the only sensor: the radars `a121_left` and `a121_right` are in the water at the start,
and their model is for clear air below them. A controller of this run reads the true state.
"""

import math
import os
from pathlib import Path

import hydrosandbox as hs

HERE = Path(__file__).resolve().parent

loaded = hs.load(HERE / "sifly.py", params={"full_band": 2})
if loaded.solve is None:
    raise hs.InvalidDefinition(f"{HERE / 'sifly.py'} has no solve settings")
craft, solve = loaded.craft, loaded.solve
store_folder = os.environ.get("HS_STORE")
if not store_folder:
    raise hs.InvalidDefinition(
        "the run file of the SiFly from rest needs the kept drag tables and the board tables: set "
        "the environment variable HS_STORE to the folder of a store that has them")
sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(Path(store_folder)),
               sensors=hs.SensorSuite((hs.Vn300Model("vn300", "vn300"),), seed=1))

# The flight that the take-off goes to: the speed and the height of the trim of plant.py.
panel_p = craft.thing("elevator_p", hs.MovingPanel)
panel_s = craft.thing("elevator_s", hs.MovingPanel)
trim = sim.trim_problem(motion=hs.STRAIGHT, ties={panel_s.command: panel_p.command}).solve(
    {hs.flight.speed: 6.0, hs.flight.height: 0.20})

if "hull" not in sim.state(trim).made_by:
    raise hs.InvalidDefinition(
        f"the store {store_folder} has no tables of the board, so nothing holds the craft up at "
        "rest: hs hull vessels/sifly/sifly.py --kept <folder>")

# The float with no thrust: the zero of the heave and the pitch acceleration of this plant (check
# T4 of the take-off design; docs/validation/sifly.md, "From rest to flight and back").
run = hs.plant.Run(sim, trim, controller_period_s=0.05,
                   rest=hs.plant.Rest(height_m=-0.05232, pitch_rad=math.radians(-2.195)))
