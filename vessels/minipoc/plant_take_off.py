"""The run file of the MiniPOC from rest: the plant starts with the hulls on calm water, with no
speed, and a controller takes it to the flight of `plant.py` (hull take-off and landing design,
`docs/superpowers/specs/2026-12-25-hull-take-off-landing-design.md`).

    run = hs.plant.load_run("vessels/minipoc/plant_take_off.py")   # needs HS_STORE

`HS_STORE` gives the folder of the store with the kept drag tables of the solve `full_band=1` of
`minipoc.py` and the tables of the hulls (`hs hull vessels/minipoc/minipoc.py --kept <folder>`).

The run has no sensors: at rest the two radars are about 0.1 m above the water, and their range
window starts at 0.2 m. A controller of this run reads the true state. The FS2 strategies of the
MiniPOC are for 4 m/s and more: `scripts/boat_take_off.py` shows a flight that gets there.
"""

import math
import os
from pathlib import Path

import hydrosandbox as hs

HERE = Path(__file__).resolve().parent

loaded = hs.load(HERE / "minipoc.py", params={"full_band": 1})
if loaded.solve is None:
    raise hs.InvalidDefinition(f"{HERE / 'minipoc.py'} has no solve settings")
craft, solve = loaded.craft, loaded.solve
store_folder = os.environ.get("HS_STORE")
if not store_folder:
    raise hs.InvalidDefinition(
        "the run file of the MiniPOC from rest needs the kept drag tables and the hull tables: set "
        "the environment variable HS_STORE to the folder of a store that has them")
sim = hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(Path(store_folder)))

# The flight that the take-off goes to: the trim of plant.py, with its pins and ties.
yaw = craft.thing("yaw_port", hs.Joint)
ties = {
    craft.thing("flap_stbd", hs.Flap).command: craft.thing("flap_port", hs.Flap).command,
    craft.thing("yaw_stbd", hs.Joint).command: yaw.command,
    craft.thing("rake_stbd", hs.Joint).command: craft.thing("rake_port", hs.Joint).command,
    craft.thing("prop_stbd", hs.Propeller).command:
        craft.thing("prop_port", hs.Propeller).command,
}
trim = sim.trim_problem(motion=hs.STRAIGHT, ties=ties).solve(
    {hs.flight.speed: 6.0, hs.flight.height: 0.065, hs.flight.pitch: 0.0, yaw.command: 0.0})

if "hull" not in sim.state(trim).made_by:
    raise hs.InvalidDefinition(
        f"the store {store_folder} has no tables of the hulls, so nothing holds the boat up at "
        "rest: hs hull vessels/minipoc/minipoc.py --kept <folder>")

# The float with no thrust: this plant at rest, settled (check B1 of the design;
# docs/validation/hull.md, section 10). The controller point is that of plant.py.
run = hs.plant.Run(sim, trim, controller_period_s=0.05, controller_point_m=(0.85, 0.0, -0.135),
                   rest=hs.plant.Rest(height_m=-0.12659, pitch_rad=math.radians(1.1208)))
