# tests/helpers.py  (shared by later tests; `tests` is on the pytest path)
from typing import NamedTuple

import hydrosandbox as hs

AF = hs.Airfoil.naca4("0012")
SEC = (hs.Section((0.0, -0.4, 0.45), 0.10, AF), hs.Section((0.0, 0.4, 0.45), 0.10, AF))
BODY_PART = hs.RigidBody("body", mass_kg=70.0, cg_m=(0.0, 0.0, 0.0),
                         inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)))
SERVO = hs.Servo("flap", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

class Small(NamedTuple):
    body: hs.RigidBody
    foil: hs.Foil
    flap: hs.Servo

def small(foil=None, servo=SERVO, frames=None):
    foil = foil or hs.Foil("foil", sections=SEC, flaps=(hs.Flap(servo.angle, hinge_x_over_c=0.75),))
    return hs.Vessel("small", Small(BODY_PART, foil, servo), frames=frames)
