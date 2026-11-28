"""Craft of the flight tests, shared by the tests of the rigid body and the flight (as
`tests/trim_craft.py` is for the trim tests)."""

import math
from collections.abc import Callable, Mapping
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.definition.reference import ReferenceParts
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.actuators import actuator_step
from hydrosandbox.sim.trim import terms_of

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


class PodOnJointParts(NamedTuple):
    """The parts of the reference boat and the pod `pod`."""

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
    pod: hs.Pod


def pod_on_joint() -> hs.Vessel[PodOnJointParts]:
    """The reference boat with a pod of 0.2 m (diameter 0.03 m) on the frame `aft_yaw`, beside
    the rudder at y 0.12 m and z 0.40 m: the rake and the yaw joints carry it (the joint load of
    the pod drag, design 19.36). No saved craft has a pod on a joint."""
    vessel = hs.reference_boat()
    aft_yaw = next(frame for frame in vessel.frames.frames() if frame.name == "aft_yaw")
    pod = hs.Pod(
        "pod",
        nose_m=(-0.80, 0.12, 0.40),
        stations=((0.0, 0.0), (0.04, 0.015), (0.16, 0.015), (0.2, 0.0)),
        frame=aft_yaw,
    )
    return hs.Vessel(vessel.name, PodOnJointParts(*vessel.parts, pod), frames=vessel.frames)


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
    step, as in `advance` and in the prototype (`coupling_proto.py`). No held row.

    With a record of design 19.36, `flow(g)` also has the section drag of the engine step and
    the junction, pod and propeller terms of `trim.terms_of` at the guess `g` (implicit, as the
    lattice of this scheme; `advance` takes them at `nu_n`). With no record there is no term."""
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
        flow = step.part_wrench.sum(axis=0)
        if step.drag is not None:
            flow = flow + np.asarray(step.drag.part_wrench).sum(axis=0)
        flow = terms_of(context, guess, angles, act.speeds).add_to(flow)
        force = flow + still - body.rotating_axes_term(mass @ guess + relative, guess)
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


# The simple controller of the flight tests (design 19.34, test 10). It is a helper of the
# tests: a pitch loop on the rake and a roll loop on the two flaps in opposite senses.

DAMPING = 0.7
PITCH_RAD_S = 5.0
ROLL_RAD_S = 6.0


class Loop(NamedTuple):
    """One loop: `u = sign (kp angle + kd rate)`. `authority` is `G / I`: the acceleration of
    the rate for each radian of the command, in rad/s2 (`G` the moment for each radian, `I` the
    inertia). `sign` is minus the sign of `G`: a positive error then gives a moment that brings
    the angle back."""

    kp: float
    kd: float
    sign: float
    authority: float


class Gains(NamedTuple):
    pitch: Loop
    roll: Loop


def _loop(authority: float, moment: float, inertia: float, omega: float) -> Loop:
    """The loop of the rule `kp = I w^2 / |G|`, `kd = 2 z w I / |G|`."""
    size = abs(moment)
    return Loop(
        kp=inertia * omega**2 / size,
        kd=2.0 * DAMPING * omega * inertia / size,
        sign=-math.copysign(1.0, moment),
        authority=authority,
    )


def controller_gains(sim: hs.Simulator, trim: hs.Trim, jacobian: hs.Jacobian) -> Gains:
    """The gains of the rule of the design. `I` is the diagonal entry of `M + Ma` for the pitch
    rate and for the roll rate. `G` comes from the Jacobian: the `moment_y` for each radian of
    the rake command, and the `moment_x` for each radian of the difference of the two flap
    commands (port by +x, starboard by -x)."""
    p = sim.vessel.parts
    inertia = body.mass_matrix(sim.vessel, trim.angles) + sim.state(trim).mass_added.matrix
    g_pitch = jacobian.of(hs.rows.moment_y, p.rake.command)
    g_roll = jacobian.of(hs.rows.moment_x, p.flap_port.command) - jacobian.of(
        hs.rows.moment_x, p.flap_stbd.command
    )
    i_pitch, i_roll = float(inertia[4, 4]), float(inertia[3, 3])
    return Gains(
        _loop(g_pitch / i_pitch, g_pitch, i_pitch, PITCH_RAD_S),
        _loop(g_roll / i_roll, g_roll, i_roll, ROLL_RAD_S),
    )


def model_gains(model: hs.LinearModel, vessel: Any) -> Gains:
    """The same rule from the linear model only: with `b = (M + Ma)^-1 G` of the rate row,
    `kp = w^2 / |b|` and `kd = 2 z w / |b|`. The cross terms of `(M + Ma)^-1` make `b` differ a
    little from `G / I`."""
    p = vessel.parts
    b_pitch = model.b_of(hs.flight.pitch_rate, p.rake.angle)
    b_roll = model.b_of(hs.flight.roll_rate, p.flap_port.angle) - model.b_of(
        hs.flight.roll_rate, p.flap_stbd.angle
    )
    return Gains(
        _loop(b_pitch, b_pitch, 1.0, PITCH_RAD_S),
        _loop(b_roll, b_roll, 1.0, ROLL_RAD_S),
    )


def pitch_step(
    trim: hs.Trim, step_rad: float = math.radians(0.5), at_s: float = 0.5
) -> Callable[[float], float]:
    """The pitch reference in rad as a function of the time: the pitch of the trim, then
    `step_rad` more from `at_s`."""
    pitch = trim[hs.flight.pitch]
    return lambda time_s: pitch + (step_rad if time_s >= at_s else 0.0)


def pitch_and_roll_loops(
    gains: Gains, vessel: Any, base: hs.Command, reference_of_time: Callable[[float], float]
) -> Callable[[hs.State], hs.Command]:
    """The controller: a function from the state to the command of the next step. `base` is the
    command of the trim (`sim.command(trim)`).

    - `rake = rake_trim + s (kp (pitch - reference) + kd q)`.
    - `flap_port = flap_port_trim + d`, `flap_stbd = flap_stbd_trim - d`, with
      `d = s (kp roll + kd p)`.
    """
    p = vessel.parts
    rake0, port0, stbd0 = base[p.rake.command], base[p.flap_port.command], base[p.flap_stbd.command]
    pitch_loop, roll_loop = gains.pitch, gains.roll
    flight = hs.flight

    def controller(state: hs.State) -> hs.Command:
        pitch = pitch_loop.sign * (
            pitch_loop.kp * (state[flight.pitch] - reference_of_time(state.time_s))
            + pitch_loop.kd * state[flight.pitch_rate]
        )
        roll = roll_loop.sign * (
            roll_loop.kp * state[flight.roll] + roll_loop.kd * state[flight.roll_rate]
        )
        return (
            base.with_(p.rake.command, rake0 + pitch)
            .with_(p.flap_port.command, port0 + roll)
            .with_(p.flap_stbd.command, stbd0 - roll)
        )

    return controller
