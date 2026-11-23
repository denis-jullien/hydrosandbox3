"""Reference boat: a synthetic 70 kg T-foil craft, for tests and examples. It is not a real craft.

The values come from `fcs-sandbox2/packages/fcs-sim/src/fcs_sim/reference_vessel.py`.

- A front T-foil (NACA 4412) on a front strut, with a port flap and a starboard flap.
- An aft T-foil: an elevator (NACA 0012) on a rudder strut. The aft pair is on the frame
  `aft_yaw`, a child of `aft_rake`: the rake servo turns the pair about +y, the yaw servo
  turns it about +z.
- A motor shaft that drives a propeller.

Section order: the foils go from port to starboard (upper side up, -z). The struts go from the
top (z = 0) to the foot: z = 0.444 for the front strut (the mesh moves the foot of the lattice
onto the foil, design 19.23, rule F), z = 0.45 for the rudder. The sections of
the elevator and the rudder are in body axes at zero joint angles. Twist is zero everywhere.
"""

from __future__ import annotations

from typing import NamedTuple

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    Propeller,
    RigidBody,
    Section,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.definition.vessel import Vessel


class ReferenceParts(NamedTuple):
    """The parts of the reference boat."""

    body: RigidBody
    front_foil: Foil
    front_strut: Strut
    elevator: Foil
    rudder: Strut
    flap_port: Servo
    flap_stbd: Servo
    rake: Servo
    yaw: Servo
    motor: Shaft
    prop: Propeller


def reference_boat() -> Vessel[ReferenceParts]:
    """Make the reference boat: 11 parts, 5 controls, frames `aft_rake` and `aft_yaw`."""
    naca4412 = Airfoil.naca4("4412")
    naca0012 = Airfoil.naca4("0012")

    body = RigidBody(
        "body",
        mass_kg=70.0,
        cg_m=(0.0, 0.0, 0.0),
        inertia_cg_kgm2=((20.0, 0.0, 0.0), (0.0, 35.0, 0.0), (0.0, 0.0, 35.0)),
    )

    flap_port = Servo("flap_port", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    flap_stbd = Servo("flap_stbd", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    rake = Servo("rake", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
    yaw = Servo("yaw", time_constant_s=0.05, limits_rad=(-0.35, 0.35))
    motor = Shaft("motor", time_constant_s=0.1, limits_revps=(0.0, 100.0))

    frames = FrameTree()
    aft_rake = frames.revolute(
        "aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=rake.angle
    )
    aft_yaw = frames.revolute(
        "aft_yaw", parent=aft_rake, at_m=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), angle=yaw.angle
    )

    front_foil = Foil(
        "front_foil",
        sections=(
            Section((-0.05, -0.40, 0.45), 0.10, naca4412),
            Section((0.0, 0.0, 0.45), 0.14, naca4412),
            Section((-0.05, 0.40, 0.45), 0.10, naca4412),
        ),
        flaps=(
            Flap(flap_port.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.5),
            Flap(flap_stbd.angle, hinge_x_over_c=0.75, eta_from=0.5, eta_to=1.0),
        ),
    )
    # The front strut is defined to end at z = 0.444, above the foil. The mean line of the NACA
    # 4412 root (chord 0.14 m) rises 5.6 mm above its chord line, to z = 0.4444. A strut that is
    # defined through the mean surface of the foil puts its collocation points on the rings of
    # the foil. The mesh moves the nodes of the foot down onto the lattice of the foil, on its
    # node line at y = 0 (design 19.23, rule F; 4.34 mm at most with the default plan), so in the
    # lattice the foot is on the foil. The rudder ends at z = 0.45: the elevator is a symmetric
    # section.
    front_strut = Strut(
        "front_strut",
        sections=(
            Section((-0.01, 0.0, 0.0), 0.10, naca0012),
            Section((-0.01, 0.0, 0.444), 0.10, naca0012),
        ),
    )
    # The middle section is there because the rudder foot stands on it.
    elevator = Foil(
        "elevator",
        sections=(
            Section((-0.85, -0.22, 0.45), 0.08, naca0012),
            Section((-0.85, 0.0, 0.45), 0.08, naca0012),
            Section((-0.85, 0.22, 0.45), 0.08, naca0012),
        ),
        frame=aft_yaw,
    )
    rudder = Strut(
        "rudder",
        sections=(
            Section((-0.85, 0.0, 0.0), 0.08, naca0012),
            Section((-0.85, 0.0, 0.45), 0.08, naca0012),
        ),
        frame=aft_yaw,
    )
    prop = Propeller("prop", shaft_speed=motor.speed, diameter_m=0.1, position_m=(0.0, 0.0, 0.0))

    parts = ReferenceParts(
        body=body,
        front_foil=front_foil,
        front_strut=front_strut,
        elevator=elevator,
        rudder=rudder,
        flap_port=flap_port,
        flap_stbd=flap_stbd,
        rake=rake,
        yaw=yaw,
        motor=motor,
        prop=prop,
    )
    return Vessel("reference", parts, frames=frames)
