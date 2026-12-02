"""Reference boat: a synthetic 70 kg T-foil craft, for tests and examples. It is not a real craft.

The values come from `fcs-sandbox2/packages/fcs-sim/src/fcs_sim/reference_vessel.py`.

- A front T-foil (NACA 4412) on a front strut, with a port flap and a starboard flap.
- An aft T-foil: an elevator (NACA 0012) on a rudder strut. The aft pair is on the joint
  `yaw`, a child of the joint `rake`: `rake` turns the pair about +y, `yaw` turns it about +z.
  The two joints are at one place, (-0.83, 0, 0).
- A propeller. Each joint, flap and the propeller has a first-order actuator, in the order
  flap_port, flap_stbd, rake, yaw, prop (the order of the servos and the shaft of the old file).

Section order: the foils go from port to starboard (upper side up, -z). The struts go from the
top (z = 0) to the foot: z = 0.444 for the front strut (the mesh moves the foot of the lattice
onto the foil, design 19.23, rule F), z = 0.45 for the rudder. The sections of
the elevator and the rudder are in body axes at zero joint angles. Twist is zero everywhere.
"""

from __future__ import annotations

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import (
    Body,
    FirstOrder,
    Flap,
    Foil,
    Joint,
    Propeller,
    Section,
    Strut,
)


def reference_boat() -> Craft:
    """Make the reference boat: a body, 5 parts, 5 actuators and 5 controls, joints `rake` and
    `yaw`."""
    naca4412 = Airfoil.naca4("4412")
    naca0012 = Airfoil.naca4("0012")

    body = Body(
        mass_kg=70.0,
        cg_m=(0.0, 0.0, 0.0),
        inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)),
    )

    flap_port = Flap("flap_port", 0.75, limits_rad=(-0.35, 0.35), eta=(0.0, 0.5))
    flap_stbd = Flap("flap_stbd", 0.75, limits_rad=(-0.35, 0.35), eta=(0.5, 1.0))
    rake = Joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.26, 0.26))
    yaw = Joint("yaw", (-0.83, 0.0, 0.0), (0.0, 0.0, 1.0), limits_rad=(-0.35, 0.35), parent=rake)

    front_foil = Foil(
        "front_foil",
        sections=(
            Section((-0.05, -0.40, 0.45), 0.10, naca4412),
            Section((0.0, 0.0, 0.45), 0.14, naca4412),
            Section((-0.05, 0.40, 0.45), 0.10, naca4412),
        ),
        flaps=(flap_port, flap_stbd),
    )
    # The front strut is defined to end at z = 0.444, above the foil. The mean line of the NACA
    # 4412 root (chord 0.14 m) rises 5.6 mm above its chord line, to z = 0.4444. A strut that is
    # defined through the mean surface of the foil puts its collocation points on the rings of
    # the foil. The mesh moves the nodes of the foot down onto the lattice of the foil, on its
    # node line at y = 0 (design 19.23, rule F; 4.34 mm at most with the default solve), so in the
    # lattice the foot is on the foil. The rudder ends at z = 0.45: the elevator is a symmetric
    # section. The foot of each strut is its last end, declared on its foil (design 6.3).
    front_strut = Strut(
        "front_strut",
        sections=(
            Section((-0.01, 0.0, 0.0), 0.10, naca0012),
            Section((-0.01, 0.0, 0.444), 0.10, naca0012),
        ),
        ends_on={"last": front_foil},
    )
    # The middle section is there because the rudder foot stands on it: the place of the foot on
    # the elevator is that section.
    elevator = Foil(
        "elevator",
        sections=(
            Section((-0.85, -0.22, 0.45), 0.08, naca0012),
            Section((-0.85, 0.0, 0.45), 0.08, naca0012),
            Section((-0.85, 0.22, 0.45), 0.08, naca0012),
        ),
        on=yaw,
    )
    rudder = Strut(
        "rudder",
        sections=(
            Section((-0.85, 0.0, 0.0), 0.08, naca0012),
            Section((-0.85, 0.0, 0.45), 0.08, naca0012),
        ),
        on=yaw,
        ends_on={"last": elevator},
    )
    prop = Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 100.0))

    actuators = [
        FirstOrder("flap_port", flap_port, 0.05),
        FirstOrder("flap_stbd", flap_stbd, 0.05),
        FirstOrder("rake", rake, 0.05),
        FirstOrder("yaw", yaw, 0.05),
        FirstOrder("prop", prop, 0.1),
    ]
    parts = [front_foil, front_strut, elevator, rudder, prop]
    return Craft("reference", parts, body=body, actuators=actuators)
