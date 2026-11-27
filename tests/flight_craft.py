"""Craft of the flight tests, shared by the tests of the rigid body and the flight (as
`tests/trim_craft.py` is for the trim tests)."""

from typing import NamedTuple

import hydrosandbox as hs
from hydrosandbox.definition.reference import ReferenceParts

MASS_KG = 1.5
ARM_M = 0.3


class MassOnJointParts(NamedTuple):
    """The parts of the reference boat and the point mass `ballast`."""

    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut: hs.Strut
    elevator: hs.Foil
    rudder: hs.Strut
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake: hs.Servo
    yaw: hs.Servo
    motor: hs.Shaft
    prop: hs.Propeller
    ballast: hs.PointMass


def mass_on_joint() -> tuple[hs.Vessel[MassOnJointParts], hs.Servo]:
    """The reference boat with one point mass of 1.5 kg on the frame `aft_rake`, 0.3 m aft of
    the rake joint. The rigid body has 1.5 kg less. The second value is the rake servo."""
    vessel = hs.reference_boat()
    parts: ReferenceParts = vessel.parts
    old = parts.body
    body = hs.RigidBody(
        old.name,
        mass_kg=old.mass_kg - MASS_KG,
        cg_m=old.cg_m,
        inertia_cg_kgm2=old.inertia_cg_kgm2,
    )
    aft_rake = next(frame for frame in vessel.frames.frames() if frame.name == "aft_rake")
    ballast = hs.PointMass("ballast", MASS_KG, (-0.83 - ARM_M, 0.0, 0.0), frame=aft_rake)
    boat = hs.Vessel(
        vessel.name,
        MassOnJointParts(*parts._replace(body=body), ballast),
        frames=vessel.frames,
    )
    return boat, boat.parts.rake
