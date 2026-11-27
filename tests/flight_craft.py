"""Craft of the flight tests, shared by the tests of the rigid body and the flight (as
`tests/trim_craft.py` is for the trim tests)."""

import math
from collections.abc import Mapping
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.definition.reference import ReferenceParts
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.actuators import actuator_step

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


def mass_in_body(rake_rad: float) -> hs.Vessel[MassOnJointParts]:
    """The craft of `mass_on_joint` with the point mass on the body frame, at its place at the
    rake angle `rake_rad`: the mass does not move with the leg."""
    vessel, _ = mass_on_joint()
    at = (-0.83 - ARM_M * math.cos(rake_rad), 0.0, ARM_M * math.sin(rake_rad))
    parts = vessel.parts._replace(ballast=hs.PointMass("ballast", MASS_KG, at))
    return hs.Vessel(vessel.name, parts, frames=vessel.frames)


def light_boat(factor: float = 10.0) -> hs.Vessel[ReferenceParts]:
    """The reference boat with the mass and the inertia of its rigid body divided by `factor`,
    with the same centre of gravity (the light boat of design 19.34: 7 kg for 10)."""
    vessel = hs.reference_boat()
    old = vessel.parts.body

    def scaled(row: hs.Vec3) -> hs.Vec3:
        return (row[0] / factor, row[1] / factor, row[2] / factor)

    first, second, third = old.inertia_cg_kgm2
    light = hs.RigidBody(
        old.name,
        mass_kg=old.mass_kg / factor,
        cg_m=old.cg_m,
        inertia_cg_kgm2=(scaled(first), scaled(second), scaled(third)),
    )
    return hs.Vessel(vessel.name, vessel.parts._replace(body=light), frames=vessel.frames)


def scheme_d(
    state: hs.State, command: hs.Command, outside: Mapping[hs.Quantity, float], passes: int = 6
) -> NDArray[np.float64]:
    """One step of the iterated scheme D of design 19.34 ("Approaches") on the seam, for the
    tests only. It writes `state` as `advance` does and gives the acceleration of the step.

    The servos move as in `advance`. Each pass makes the flow step from a COPY of the flow state
    at the guess `g` of the end velocity, `a = M^-1 (f(g) - (M nu + b - p) / dt)` with
    `f(g) = flow(g) + weight + buoyancy + outside - c(M g + b, g)`, and `g += r (nu + dt a - g)`
    with the relaxation `r = 1 / (1 + growth)`, `growth` the largest size of an eigenvalue of
    `M^-1 K`. The first guess is `nu + dt a_before`. After the passes the flow state of the state
    makes the step at the last guess. The weight and the buoyancy are at the attitude before the
    step, as in `advance` and in the prototype (`coupling_proto.py`). No held row."""
    s: Any = state
    context = s._context
    engine, dt, vessel = context.engine, context.dt_s, context.vessel
    act = actuator_step(vessel, command, s._angles, s._speeds, dt)
    angles = dict(act.angles)
    wired = {signal: value for signal, value in angles.items() if signal in s._wired}
    mass = body.mass_matrix(vessel, angles)
    relative = body.relative_momentum(vessel, angles, s._angles, dt)
    roll, pitch = body.roll_pitch(s._attitude)
    push = np.array([outside.get(row, 0.0) for row in hs.rows])
    still = (
        statics.weight_wrench(statics.masses(vessel, angles), roll, pitch)
        + statics.buoyancy_wrench(
            statics.volumes(vessel, context.mesh, angles), roll, pitch, context.density_kgm3
        )
        + push
    )
    growth = float(np.abs(np.linalg.eigvals(np.linalg.solve(mass, s._k.matrix))).max())
    relax = 1.0 / (1.0 + growth)
    nu, momentum = s._nu.copy(), s._momentum.copy()
    change = (mass @ nu + relative - momentum) / dt
    guess = nu + dt * s._accel
    for _ in range(passes):
        trial = engine.copy_state(s._flow)
        step = engine.step(trial, guess, wired)
        assert step.part_wrench is not None, step.health
        force = (
            step.part_wrench.sum(axis=0) + still
            - body.rotating_axes_term(mass @ guess + relative, guess)
        )
        accel = np.linalg.solve(mass, force - change)
        guess = guess + relax * (nu + dt * accel - guess)
    step = engine.step(s._flow, guess, wired)
    assert step.part_wrench is not None, step.health
    accel = (guess - nu) / dt
    s._nu = guess
    s._accel = accel
    s._attitude = body.attitude_step(s._attitude, guess[3:], dt)
    s._position = s._position + dt * body.rotation(s._attitude) @ guess[:3]
    s._angles, s._rates, s._speeds = angles, dict(act.rates), dict(act.speeds)
    places = s._table.mass_places(s._table.poses(angles))
    s._places, s._mass_speeds = places, (places - s._places) / dt
    s._momentum = mass @ guess + relative
    s._steps += 1
    s._time_s = s._steps * dt
    return accel
