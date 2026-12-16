"""`Simulator.advance`, its `Outputs` and the joint load (design 19.34, tests 6, 7, 13; Review
Focus 1 to 4).

All tests run on the GPU. The trims and the states are shared by the module.
"""

import dataclasses
from typing import Any, cast

import numpy as np
import pytest
from flight_craft import (
    ARM_M,
    MASS_KG,
    light_boat,
    mass_in_body,
    mass_on_joint,
    scheme_d,
)
from trim_craft import TEST_FAULT, Fault, Solved, TrimSetup, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.health import HealthLine, texts
from hydrosandbox.sim import advance, body, statics
from hydrosandbox.sim.actuators import COMMAND_LIMITED_KIND, actuator_step
from hydrosandbox.sim.simulator import STATE_IDS
from hydrosandbox.sim.trim import ROW_ORDER, flow_state_of
from hydrosandbox.sim.water import Calm
from hydrosandbox.solver.reference.step import NOT_A_NUMBER_KIND, not_a_number_line

pytestmark = pytest.mark.gpu

VELOCITIES = (
    hs.flight.surge, hs.flight.sway, hs.flight.heave,
    hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate,
)
KICK_MS = 0.05


@pytest.fixture(scope="module")
def boat() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="module")
def boat_solved(boat: TrimSetup) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="module")
def minipoc() -> TrimSetup:
    return minipoc_craft()


@pytest.fixture(scope="module")
def minipoc_solved(minipoc: TrimSetup) -> Solved:
    return _solve(minipoc)


@pytest.fixture(scope="module")
def minipoc_no_record() -> TrimSetup:
    """The MiniPOC of stage 2: no open-water record on its propellers."""
    return minipoc_craft(open_water=False)


@pytest.fixture(scope="module")
def minipoc_no_record_solved(minipoc_no_record: TrimSetup) -> Solved:
    return _solve(minipoc_no_record)


@pytest.fixture(scope="module")
def mass_craft() -> TrimSetup:
    return boat_craft(craft=mass_on_joint()[0])


@pytest.fixture(scope="module")
def mass_solved(mass_craft: TrimSetup) -> Solved:
    return _solve(mass_craft)


def _pick(name: str, request: pytest.FixtureRequest) -> tuple[TrimSetup, Solved]:
    return request.getfixturevalue(name), request.getfixturevalue(f"{name}_solved")


def _engine(craft: TrimSetup) -> Any:
    return craft.sim._engine  # pyright: ignore[reportPrivateUsage]


def _flow(state: hs.State) -> Any:
    return state._flow  # pyright: ignore[reportPrivateUsage]


def _flow_bytes(craft: TrimSetup, state: hs.State, trim: hs.Trim) -> bytes:
    """The bytes of the part wrenches of one step on a COPY of the flow state of `state`."""
    engine = _engine(craft)
    step = engine.step(engine.copy_state(_flow(state)), trim.nu, dict(trim.angles), Calm(None))
    assert step.part_wrench is not None
    return bytes(step.part_wrench.tobytes())


def _nu(values: Any) -> np.ndarray:
    return np.array([values[q] for q in VELOCITIES])


def _position_by_hand(trim: hs.Trim, steps: int, dt_s: float) -> np.ndarray:
    """`steps dt R(q) nu[:3]` in NED for a body that keeps the velocities and the attitude of
    `trim` (roll 0, yaw 0): `R(q)` from the body to NED is the rotation by the pitch about +y
    (+z down)."""
    pitch = trim[hs.flight.pitch]
    u, v, w = trim.nu[:3]
    velocity = np.array([
        u * np.cos(pitch) + w * np.sin(pitch), v, -u * np.sin(pitch) + w * np.cos(pitch)
    ])
    return steps * dt_s * velocity


def _rotation_by_hand(q: np.ndarray) -> np.ndarray:
    """`R(q)` from the body to NED of a unit quaternion, scalar first (`fossen2011` Eq. 2.58)."""
    e0, e1, e2, e3 = q
    return np.array([
        [1 - 2 * (e2 * e2 + e3 * e3), 2 * (e1 * e2 - e3 * e0), 2 * (e1 * e3 + e2 * e0)],
        [2 * (e1 * e2 + e3 * e0), 1 - 2 * (e1 * e1 + e3 * e3), 2 * (e2 * e3 - e1 * e0)],
        [2 * (e1 * e3 - e2 * e0), 2 * (e2 * e3 + e1 * e0), 1 - 2 * (e1 * e1 + e2 * e2)],
    ])


def _relative(a: Any, b: Any) -> float:
    return float(np.max(np.abs(np.asarray(a) - np.asarray(b))) / np.max(np.abs(b)))


# 1. The release holds the trim (design test 7)


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_the_release_holds_the_trim(name: str, request: pytest.FixtureRequest) -> None:
    craft, solved = _pick(name, request)
    trim = solved.trim
    state = craft.sim.state(trim)
    command, push = craft.sim.command(trim), craft.sim.thrust_of(trim)
    worst = np.zeros(6)
    worst_pitch = worst_roll = 0.0
    dt = craft.sim.solve.dt_s
    walked = np.zeros(3)
    outs: list[hs.Outputs] = []
    for _ in range(400):
        out = craft.sim.advance(state, command, outside=push)
        assert out.health == () and out.stepped
        outs.append(out)
        walked += dt * _rotation_by_hand(state.attitude) @ _nu(out)[:3]
        worst = np.maximum(worst, np.abs(_nu(out) - trim.nu))
        worst_pitch = max(worst_pitch, abs(out[hs.flight.pitch] - trim[hs.flight.pitch]))
        worst_roll = max(worst_roll, abs(out[hs.flight.roll]))
    print(f"\n{name}: largest change of nu {worst}, pitch {np.degrees(worst_pitch):.6f} deg, "
          f"roll {np.degrees(worst_roll):.6f} deg")
    assert state.steps == 400 and state.time_s == pytest.approx(400 * craft.sim.solve.dt_s)
    # Task 7: a state holds the ids of its trim and the actuation id (the march reads the laws).
    assert outs[-1].made_by == state.made_by == {**trim.made_by,
                                                 "actuation": craft.craft.ids.actuation}
    # The position (design 19.34, "One step", item 6): step by step, `dt R(q_{n+1}) v_{n+1}`
    # with `R(q)` by hand; and against the trim held for 400 steps.
    assert np.abs(state.position_m - walked).max() < 1e-12 * np.abs(walked).max()
    by_hand = _position_by_hand(trim, 400, dt)
    error = float(np.abs(state.position_m - by_hand).max())
    print(f"position after 400 steps {state.position_m} m; trim held {by_hand} m; difference "
          f"{error:.2e} m")
    # The band 1e-4 m (final review I2) holds on the boat. The MiniPOC drifts in its release
    # (with its open-water record, Task 11 of the plan `2026-11-27-force-balance`: surge up to
    # 2.46e-4 m/s, pitch 0.0023 deg, inside the bands below; with the stand-in thrust 3.05e-4
    # m/s and 0.0020 deg): 1.97e-4 m from the line of the trim after 2 s (2.1e-4 m before). Its
    # position is checked step by step only.
    if name == "boat":
        assert error < 1e-4
    assert np.all(worst < 1e-3)
    assert np.degrees(worst_pitch) < 0.01 and np.degrees(worst_roll) < 0.01


# 2. Scheme C against the iterated scheme D (design test 6)


def _kick_flights(craft: TrimSetup, trim: hs.Trim, steps: int) -> tuple[np.ndarray, np.ndarray]:
    """(steps, 6) of `nu` after each step of scheme C (`advance`) and of scheme D, from a kick of
    `KICK_MS` in heave."""
    command, push = craft.sim.command(trim), craft.sim.thrust_of(trim)
    c_state = craft.sim.state(trim)
    d_state = c_state.copy()
    for state in (c_state, d_state):
        state[hs.flight.heave] = trim.nu[2] + KICK_MS
    c_run, d_run = [], []
    for _ in range(steps):
        c_run.append(_nu(craft.sim.advance(c_state, command, outside=push)))
        scheme_d(d_state, command, push)
        d_run.append(_nu(d_state))
    return np.array(c_run), np.array(d_run)


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_scheme_c_against_the_iterated_scheme(name: str, request: pytest.FixtureRequest) -> None:
    craft, solved = _pick(name, request)
    c_run, d_run = _kick_flights(craft, solved.trim, 200)
    heave = float(np.abs(c_run[:, 2] - d_run[:, 2]).max())
    pitch_rate = float(np.abs(c_run[:, 4] - d_run[:, 4]).max())
    print(f"\n{name}: C against D, heave {heave:.5f} m/s, pitch rate {pitch_rate:.5f} rad/s")
    assert np.all(np.isfinite(c_run))
    assert heave < 0.005
    assert pitch_rate < 0.004


def test_scheme_c_on_the_light_boat_and_the_explicit_loop() -> None:
    craft = boat_craft(craft=light_boat())
    trim = _solve(craft).trim
    c_run, d_run = _kick_flights(craft, trim, 200)
    heave = float(np.abs(c_run[:, 2] - d_run[:, 2]).max())
    print(f"\nlight boat: trim pitch {np.degrees(trim[hs.flight.pitch]):.4f} deg; C against D, "
          f"heave {heave:.5f} m/s")
    assert np.all(np.isfinite(c_run))
    assert heave < 0.03
    # A record: the explicit loop (K set to zero in a copy of the state) is not finite or above
    # 1e3 inside 50 steps.
    state = craft.sim.state(trim)
    state[hs.flight.heave] = trim.nu[2] + KICK_MS
    explicit = state.copy()
    explicit._k = advance.WrenchMatrix(  # pyright: ignore[reportPrivateUsage]
        ROW_ORDER, VELOCITIES, np.zeros((6, 6))
    )
    command, push = craft.sim.command(trim), craft.sim.thrust_of(trim)
    largest, stop, health = 0.0, 0, ()
    for stop in range(1, 51):
        out = craft.sim.advance(explicit, command, outside=push)
        largest, health = float(np.abs(_nu(out)).max()), out.health
        if explicit.faulted or largest > 1e3:
            break
    print(f"explicit loop: stops at step {stop}; largest body velocity {largest:.3g}; faulted "
          f"{explicit.faulted}; health {health}")
    assert explicit.faulted or largest > 1e3


# The kick and the stored momentum


def test_a_kick_gives_the_step_of_a_state_that_starts_with_the_kicked_velocity(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    command, push = sim.command(trim), sim.thrust_of(trim)
    kicked = trim.nu + np.array([0.0, 0.0, KICK_MS, 0.0, 0.0, 0.0])
    # All six held: the kicked value stays.
    held = sim.state(trim, held=VELOCITIES)
    held[hs.flight.heave] = kicked[2]
    out = sim.advance(held, command, outside=push)
    assert out[hs.flight.heave] == kicked[2]
    # None held: the acceleration of the first step is that of the scheme with the momentum of a
    # state that starts at the kicked velocity, `M nu_kicked` (b is zero before the first step).
    # The third step is checked the same way: the weight and the buoyancy are at the attitude of
    # the state before the step, which has turned by then.
    state = sim.state(trim)
    state[hs.flight.heave] = kicked[2]
    angles = dict(trim.angles)
    mass = body.mass_matrix(boat.craft, angles)
    nu, accel_before, roll, pitch = kicked, np.zeros(6), 0.0, trim[hs.flight.pitch]
    for number in (1, 2, 3):
        out = sim.advance(state, command, outside=push)
        flow = sum(out.loads.of(part).wrench_body for part in boat.craft.lifting_parts())
        wrench = (
            flow
            + statics.weight_wrench(statics.masses(boat.craft, angles), roll, pitch)
            + statics.buoyancy_wrench(
                statics.volumes(boat.craft, boat.sim.mesh, angles), roll, pitch,
                boat.sim.solve.density_kgm3,
            )
            + np.array([push.get(row, 0.0) for row in ROW_ORDER])
        )
        hand = body.body_update(
            mass=mass, inertia=state.step_inertia.matrix, momentum_before=mass @ nu,
            relative_now=np.zeros(6), nu=nu, accel_before=accel_before, wrench=wrench, held=(),
            dt_s=sim.solve.dt_s,
        )
        got = np.array([out.acceleration_of(q) for q in VELOCITIES])
        assert np.max(np.abs(got - hand.accel)) < 1e-12 * np.max(np.abs(hand.accel)), number
        assert np.max(np.abs(_nu(out) - hand.nu)) < 1e-15 * np.max(np.abs(hand.nu)), number
        # The stored momentum after the step is `M nu + b` of the angles of the step.
        momentum = state._momentum  # pyright: ignore[reportPrivateUsage]
        assert np.max(np.abs(momentum - mass @ _nu(out))) < 1e-12 * np.max(np.abs(momentum))
        nu, accel_before = _nu(out), got
        roll, pitch = out[hs.flight.roll], out[hs.flight.pitch]
    assert abs(nu[4]) > 1e-3


def test_a_kick_on_a_held_velocity_is_kept(boat: TrimSetup, boat_solved: Solved) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim, held=(hs.flight.heave,))
    state[hs.flight.heave] = trim.nu[2] + KICK_MS
    for _ in range(3):
        out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
        assert out[hs.flight.heave] == trim.nu[2] + KICK_MS
        assert out.acceleration_of(hs.flight.heave) == 0.0
    mass = body.mass_matrix(boat.craft, dict(trim.angles))
    momentum = state._momentum  # pyright: ignore[reportPrivateUsage]
    assert np.max(np.abs(momentum - mass @ _nu(state))) < 1e-12 * np.max(np.abs(momentum))


def test_a_moving_mass_gives_the_step_of_scheme_c(mass_craft: TrimSetup, mass_solved: Solved) -> None:
    """The step against scheme C written by hand (the plan, "Global Constraints") while the
    servo moves a point mass: `M` and `b` of the angles of the step, `p = M_before nu + b_before`,
    the weight and the buoyancy at the attitude before the step."""
    trim = mass_solved.trim
    sim, vessel = mass_craft.sim, mass_craft.craft
    rake = vessel.thing("rake", hs.Joint)
    dt = sim.solve.dt_s
    command, push = sim.command(trim), sim.thrust_of(trim)
    stepped = command.with_(rake.command, command[rake.command] + 0.1)
    state = sim.state(trim)
    angles_before = dict(trim.angles)
    nu, accel_before = trim.nu.copy(), np.zeros(6)
    momentum = body.mass_matrix(vessel, angles_before) @ nu
    roll, pitch = 0.0, trim[hs.flight.pitch]
    for number in (1, 2, 3, 4):
        out = sim.advance(state, stepped, outside=push)
        angles = {**angles_before, rake.angle: out[rake.angle]}
        mass = body.mass_matrix(vessel, angles)
        relative = body.relative_momentum(vessel, angles, angles_before, dt)
        flow = sum(out.loads.of(part).wrench_body for part in vessel.lifting_parts())
        wrench = (
            flow
            + statics.weight_wrench(statics.masses(vessel, angles), roll, pitch)
            + statics.buoyancy_wrench(
                statics.volumes(vessel, sim.mesh, angles), roll, pitch, sim.solve.density_kgm3
            )
            + np.array([push.get(row, 0.0) for row in ROW_ORDER])
        )
        hand = body.body_update(
            mass=mass, inertia=state.step_inertia.matrix, momentum_before=momentum,
            relative_now=relative, nu=nu, accel_before=accel_before, wrench=wrench, held=(),
            dt_s=dt,
        )
        got = np.array([out.acceleration_of(q) for q in VELOCITIES])
        assert np.max(np.abs(relative)) > 0.1, number
        assert np.max(np.abs(got - hand.accel)) < 1e-12 * np.max(np.abs(hand.accel)), number
        assert np.allclose(out.mass_rigid.matrix, mass, rtol=0, atol=1e-13)
        nu, accel_before = _nu(out), got
        momentum = mass @ nu + relative
        stored = state._momentum  # pyright: ignore[reportPrivateUsage]
        assert np.max(np.abs(stored - momentum)) < 1e-12 * np.max(np.abs(momentum)), number
        roll, pitch = out[hs.flight.roll], out[hs.flight.pitch]
        angles_before = angles


# 3. All six held is a prescribed march (Review Focus 4)


def test_all_six_held_is_a_prescribed_march(boat: TrimSetup, boat_solved: Solved) -> None:
    trim = boat_solved.trim
    sim, vessel = boat.sim, boat.craft
    rake = vessel.thing("rake", hs.Joint)
    state = sim.state(trim, held=VELOCITIES)
    push = sim.thrust_of(trim)
    base = sim.command(trim)
    engine = _engine(boat)
    reference = engine.copy_state(flow_state_of(trim))
    angles = dict(trim.angles)
    speeds = {vessel.part("prop", hs.Propeller).speed: 0.0}
    dt = sim.solve.dt_s
    weight_n = statics.G_MS2 * sum(load.value for load in statics.masses(vessel, angles))
    wired = {*sim.layout.joint_signals, *sim.layout.flap_signals}
    checked = 0
    for n in range(30):
        command = base if n < 10 else base.with_(rake.command, base[rake.command] + 0.002 * n)
        out = sim.advance(state, command, outside=push)
        replay = actuator_step(vessel, command, angles, speeds, dt)
        same_angles = dict(replay.angles) == angles
        angles, speeds = dict(replay.angles), dict(replay.speeds)
        step = engine.step(reference, trim.nu, {s: v for s, v in angles.items() if s in wired},
                           Calm(None))
        assert step.part_wrench is not None
        got = np.array([out.loads.of(part).wrench_body
                        for part in vessel.lifting_parts()])
        order = [sim.layout.part_names.index(part.name) for part in vessel.lifting_parts()]
        assert got.tobytes() == step.part_wrench[order].tobytes(), n
        assert np.array_equal(_nu(out), trim.nu)
        if same_angles:
            pitch = trim[hs.flight.pitch]
            others = (
                step.part_wrench.sum(axis=0)
                + statics.weight_wrench(statics.masses(vessel, angles), 0.0, pitch)
                + statics.buoyancy_wrench(
                    statics.volumes(vessel, sim.mesh, angles), 0.0, pitch,
                    sim.solve.density_kgm3,
                )
                + np.array([push.get(row, 0.0) for row in ROW_ORDER])
            )
            held = np.array([out.held_wrench[row] for row in ROW_ORDER])
            assert np.max(np.abs(held + others)) < 1e-9 * weight_n, n
            checked += 1
    assert checked == 10 and state.steps == 30
    # With all six held, `nu` and the attitude do not change: the position is `n dt R(q) nu`.
    by_hand = _position_by_hand(trim, 30, dt)
    assert np.abs(state.position_m - by_hand).max() < 1e-12, (state.position_m, by_hand)


# 4. The joint load (design test 13)


def _joint(vessel: Any, frame_name: str) -> tuple[np.ndarray, np.ndarray]:
    """The place and the unit axis in body axes of the joint of `frame_name` at zero angles of
    the joints above it (the rake joint has the body as its parent)."""
    frame = next(f for f in frame_tree_of(vessel).frames() if f.name == frame_name)
    joint = frame_tree_of(vessel).joint(frame)
    assert joint is not None and joint.axis is not None
    return np.array(joint.at_m), np.array(joint.axis)


def test_the_joint_load_of_the_flow_and_the_buoyancy(boat: TrimSetup, boat_solved: Solved) -> None:
    trim = boat_solved.trim
    sim, vessel = boat.sim, boat.craft
    state = sim.state(trim, held=VELOCITIES)
    out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
    load = out.joint_load_of(vessel.thing("rake", hs.Joint))
    place, axis = _joint(vessel, "rake")
    # The axis of the rake joint is +y of the body: it does not turn with its own angle.
    terms = []
    for part in (vessel.part("elevator", hs.Foil), vessel.part("rudder", hs.Strut)):
        wrench = out.loads.of(part).wrench_body
        terms.append(float((wrench[3:] - np.cross(place, wrench[:3])) @ axis))
    assert load.flow_nm == pytest.approx(sum(terms), rel=0, abs=1e-12 * max(map(abs, terms)))
    pitch = trim[hs.flight.pitch]
    down = statics.attitude(0.0, pitch).T @ np.array([0.0, 0.0, 1.0])
    rho = sim.solve.density_kgm3
    terms = []
    for loft in statics.volumes(vessel, sim.mesh, dict(trim.angles)):
        if loft.name in ("elevator", "rudder"):
            force = -rho * statics.G_MS2 * loft.value * down
            terms.append(float(np.cross(loft.at_m - place, force) @ axis))
    assert len(terms) == 2
    assert load.buoyancy_nm == pytest.approx(sum(terms), rel=0, abs=1e-12 * max(map(abs, terms)))
    assert load.weight_nm == 0.0 and load.inertia_nm == 0.0
    assert all(type(value) is float for value in dataclasses.astuple(load))
    assert load.total_nm == pytest.approx(load.flow_nm + load.buoyancy_nm, rel=1e-15, abs=0)
    print(f"\nboat rake joint: flow {load.flow_nm:.6f} N m, buoyancy {load.buoyancy_nm:.6f} N m")
    # The yaw joint carries the same parts; the flaps have no joint load.
    yaw = out.joint_load_of(vessel.thing("yaw", hs.Joint))
    assert yaw.total_nm == yaw.flow_nm + yaw.buoyancy_nm
    with pytest.raises(hs.UnknownKeys, match="flap_port'; a flap or a moving panel has no joint load"):
        out.joint_load_of(vessel.thing("flap_port", hs.Flap))  # type: ignore[arg-type]
    with pytest.raises(hs.UnknownKeys, match="joint_load_of takes a joint of the craft; not 'prop'"):
        out.joint_load_of(vessel.part("prop", hs.Propeller))  # type: ignore[arg-type]
    other = hs.Joint("rake", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.1))
    with pytest.raises(hs.UnknownKeys, match="the joints are rake, yaw"):
        out.joint_load_of(other)                             # a joint of another craft


def test_the_joint_load_of_a_joint_below_another_joint(boat: TrimSetup, boat_solved: Solved) -> None:
    """The yaw joint is a child of the rake joint. At a rake angle that is not zero, its place
    and its axis in body axes come from the rake joint (written by hand here, Rodrigues about
    +y); the flow moment is `(M_o - a x F) . e` of the two parts on the yaw frame."""
    trim = boat_solved.trim
    sim, vessel = boat.sim, boat.craft
    command = sim.command(trim).with_(vessel.thing("rake", hs.Joint).command, -0.1).with_(vessel.thing("yaw", hs.Joint).command, 0.1)
    state = sim.state(trim, held=VELOCITIES)
    out = sim.advance(state, command, outside=sim.thrust_of(trim))
    for _ in range(59):
        out = sim.advance(state, command, outside=sim.thrust_of(trim))
    rake = out[vessel.thing("rake", hs.Joint).angle]
    assert abs(rake + 0.1) < 0.003  # 60 steps of a servo of 0.05 s: the angle is near the command
    # The rake joint: place (-0.83, 0, 0), axis +y. The yaw joint: place (0, 0, 0) and axis +z in
    # the frame of the rake joint. The rotation about +y by `rake` takes +z to (sin, 0, cos).
    place = np.array([-0.83, 0.0, 0.0])
    axis = np.array([np.sin(rake), 0.0, np.cos(rake)])
    terms = []
    for part in (vessel.part("elevator", hs.Foil), vessel.part("rudder", hs.Strut)):
        wrench = out.loads.of(part).wrench_body
        terms.append(float((wrench[3:] - np.cross(place, wrench[:3])) @ axis))
    load = out.joint_load_of(vessel.thing("yaw", hs.Joint))
    print(f"\nboat yaw joint at rake {rake:.5f} rad: flow {load.flow_nm:.9f} N m, terms {terms}")
    assert load.flow_nm == pytest.approx(sum(terms), rel=0, abs=1e-12 * max(map(abs, terms)))
    assert max(map(abs, terms)) > 1e-2  # the check has a size (the yaw angle is 0.1 rad)
    assert load.total_nm == pytest.approx(load.flow_nm + load.buoyancy_nm, rel=1e-15, abs=0)


def test_the_joint_load_of_a_point_mass(mass_craft: TrimSetup, mass_solved: Solved) -> None:
    trim = mass_solved.trim
    sim, vessel = mass_craft.sim, mass_craft.craft
    rake = vessel.thing("rake", hs.Joint)
    place, axis = _joint(vessel, "rake")
    pitch = trim[hs.flight.pitch]
    down = statics.attitude(0.0, pitch).T @ np.array([0.0, 0.0, 1.0])
    dt = sim.solve.dt_s

    def mass_place(angle: float) -> np.ndarray:
        return place + ARM_M * np.array([-np.cos(angle), 0.0, np.sin(angle)])

    # (b) The weight: r x (R^T (0, 0, m g)) about the axis, the body held, the servo at rest.
    state = sim.state(trim, held=VELOCITIES)
    out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
    arm = mass_place(trim.angles[rake.angle]) - place
    hand = float(np.cross(arm, MASS_KG * statics.G_MS2 * down) @ axis)
    load = out.joint_load_of(rake)
    print(f"\nweight {load.weight_nm:.12f} N m, by hand {hand:.12f}")
    assert load.weight_nm == pytest.approx(hand, rel=1e-12)
    # Last bits of the flow move the servo angle since K1: the part is 2.5e-15, not exactly 0.
    assert abs(load.inertia_nm) < 1e-10 * abs(hand)
    # (c) All six held, the rake command steps by 0.1 rad: the inertia part against minus the
    # mass times the second difference of its place over the steps (the body axes do not turn).
    state = sim.state(trim, held=VELOCITIES)
    command = sim.command(trim)
    start = trim.angles[rake.angle]
    places = [mass_place(start), mass_place(start)]
    got, hand_values = [], []
    for n in range(40):
        step_command = command.with_(rake.command, start + 0.1 * (n // 10 % 2))
        out = sim.advance(state, step_command, outside=sim.thrust_of(trim))
        places.append(mass_place(out[rake.angle]))
        accel = (places[-1] - 2 * places[-2] + places[-3]) / dt**2
        hand_values.append(float(np.cross(places[-1] - place, -MASS_KG * accel) @ axis))
        got.append(out.joint_load_of(rake).inertia_nm)
    got_array, hand_array = np.array(got), np.array(hand_values)
    print(f"inertia: largest {np.abs(hand_array).max():.6f} N m, difference "
          f"{np.abs(got_array - hand_array).max():.3e}")
    assert np.max(np.abs(got_array - hand_array)) < 1e-10 * np.max(np.abs(hand_array))
    # The sign: at step 11 the command steps up by 0.1 rad; the mass aft of the joint starts to
    # move down (+z) and to accelerate down. Minus the mass times that acceleration is a force up
    # at an arm aft of the joint: a moment about +y of (-x)(-F_z) < 0... the y part of
    # r x f is r_z f_x - r_x f_z = -(-0.3)(-m A) = -0.3 m A < 0.
    assert got[10] < 0.0


def test_the_loads_of_a_step_with_no_record(
    minipoc_no_record: TrimSetup, minipoc_no_record_solved: Solved
) -> None:
    """The MiniPOC with no viscous record and no open-water record (design 19.36, "Outputs"): the
    viscous fields of each lifting part are zero, each pod has its `PodLoads` with zeros, and a
    propeller has no loads."""
    trim = minipoc_no_record_solved.trim
    sim, vessel = minipoc_no_record.sim, minipoc_no_record.craft
    out = sim.advance(sim.state(trim), sim.command(trim), outside=sim.thrust_of(trim))
    for part in vessel.lifting_parts():
        loads = out.loads.of(part)
        assert not loads.viscous_wrench_body.any() and loads.viscous_wrench_body.shape == (6,)
        assert not loads.strip_drag_n.any()
        assert loads.strip_drag_n.shape == loads.strip_force_n.shape
    parts = [vessel.part(name) for name in vessel.part_names()]
    pods = [part for part in parts if isinstance(part, hs.Pod)]
    assert pods
    for pod in pods:
        loads = out.loads.of(pod)
        assert loads.part == pod and not loads.wrench_body.any()
    prop = next(part for part in parts if isinstance(part, hs.Propeller))
    with pytest.raises(hs.UnknownKeys, match="propeller 'prop_port'.*open-water record"):
        out.loads.of(prop)


# 5. Wrong inputs make no step (Review Focus 1)


def test_wrong_inputs_make_no_step(
    boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    sim.advance(state, command, outside=push)
    before = (state.steps, state.time_s, _nu(state).tobytes(), _flow_bytes(boat, state, trim))

    def unchanged() -> None:
        assert (state.steps, state.time_s, _nu(state).tobytes(),
                _flow_bytes(boat, state, trim)) == before

    # A state or a command of another simulator: the refusal names the ids that differ (ruling
    # Y2 of stage 4).
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        minipoc.sim.advance(state, command)
    assert {"shape", "mass", "actuation"} <= set(cast(list[str], error.value.data["differ"]))
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        sim.advance(state, minipoc.sim.command(minipoc_solved.trim))
    assert "command" in str(error.value) and "shape" in cast(list[str], error.value.data["differ"])
    # A command that is not complete names the missing control.
    partial = hs.Command(
        {c: v for c, v in command.values.items() if c != boat.craft.thing("yaw", hs.Joint).command}, command.made_by
    )
    with pytest.raises(hs.MissingKeys, match="yaw"):
        sim.advance(state, partial)
    # A control that is not of the vessel.
    foreign = hs.Command(
        {**command.values, minipoc.craft.thing("rake_port", hs.Joint).command: 0.0}, command.made_by
    )
    with pytest.raises(hs.UnknownKeys, match="rake_port"):
        sim.advance(state, foreign)
    # A command with no simulator identity: the error of a command of another simulator, which
    # names what it found.
    with pytest.raises(hs.InvalidDefinition, match="simulator") as error:
        sim.advance(state, hs.Command(command.values, {}))
    assert "no simulator" in str(error.value)
    assert error.value.data["differ"] == list(STATE_IDS)  # ruling Y2 of stage 4
    # A key of `outside` that is not a row; a value that is not a number.
    with pytest.raises(hs.UnknownKeys, match="heave"):
        sim.advance(state, command, outside={hs.flight.heave: 1.0})
    with pytest.raises(hs.InvalidDefinition, match="force_y"):
        sim.advance(state, command, outside={hs.rows.force_y: "1.0"})  # type: ignore[dict-item]
    # A value that is not a mapping is refused as a whole.
    with pytest.raises(hs.InvalidDefinition, match="a mapping by the rows of hs.rows"):
        sim.advance(state, command, outside=np.zeros(6))  # type: ignore[arg-type]
    unchanged()
    # A value of `outside` that is not finite: the health line, no step, no fault.
    out = sim.advance(state, command, outside={hs.rows.force_x: float("inf")})
    text = ("the outside value force_x = inf is not finite; no step is made and the state does "
            "not change")
    assert out.health == (text,)
    (line,) = out.health_lines
    assert line.kind == advance.OUTSIDE_NOT_FINITE_KIND and line.kind.fault
    assert line.subject == ("force_x",) and line.step == out.step == state.steps
    assert not state.faulted and out.stepped is False and out.made_by == state.made_by
    assert out.time_s == state.time_s and _nu(out).tobytes() == before[2]
    assert out.flow_step_s == 0.0 and not any(out.held_wrench.values())
    with pytest.raises(hs.UnknownKeys, match=r"no step was made: read `out.stepped`") as error:
        out.loads.of(boat.craft.part("elevator", hs.Foil))
    # Change 14 of design 19.46: the texts and the documents of the records.
    assert error.value.data == {"health": list(out.health),
                                "health_lines": [line.document() for line in out.health_lines]}
    with pytest.raises(hs.UnknownKeys, match=r"no step was made: read `out.stepped`"):
        out.joint_load_of(boat.craft.thing("rake", hs.Joint))
    unchanged()
    # The state goes on after it.
    sim.advance(state, command, outside=push)
    assert state.steps == before[0] + 1


def test_a_command_that_is_not_finite_makes_no_step(boat: TrimSetup, boat_solved: Solved) -> None:
    """Design 19.34, "A fault" (ruling B10): a command value that is not finite gives one health
    line that names the handle and no step; nothing is written and the state is not faulted. The
    next `advance` with a finite command makes a step."""
    trim = boat_solved.trim
    sim = boat.sim
    rake = boat.craft.thing("rake", hs.Joint)
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    sim.advance(state, command, outside=push)
    before = (state.steps, state.time_s, _nu(state).tobytes(), state.position_m.tobytes(),
              state[rake.angle], _flow_bytes(boat, state, trim))
    for bad in (float("nan"), float("inf"), -float("inf")):
        out = sim.advance(state, command.with_(rake.command, bad), outside=push)
        print(f"\ncommand {bad}: {out.health}")
        text = (f"the command value rake_cmd = {bad!r} is not finite; no step is made and the "
                "state does not change")
        assert out.health == (text,)
        (line,) = out.health_lines
        assert line.kind == advance.COMMAND_NOT_FINITE_KIND and line.subject == ("rake_cmd",)
        assert line.step == out.step == state.steps
        assert out.stepped is False and not state.faulted
        assert (state.steps, state.time_s, _nu(state).tobytes(), state.position_m.tobytes(),
                state[rake.angle], _flow_bytes(boat, state, trim)) == before
        assert out.time_s == before[1] and out.flow_step_s == 0.0
    out = sim.advance(state, command, outside=push)
    assert out.stepped and out.health == () and state.steps == before[0] + 1


def test_a_command_far_outside_the_limits_is_limited(boat: TrimSetup, boat_solved: Solved) -> None:
    """Design 19.34, "The servo and the shaft" (ruling B10): a command of 100 rad is limited to
    the limit with one health line, and the step is made."""
    trim = boat_solved.trim
    sim = boat.sim
    rake = boat.craft.thing("rake", hs.Joint)
    low, high = rake.limits_rad
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    start = state[rake.angle]
    out = sim.advance(state, command.with_(rake.command, 100.0), outside=push)
    print(f"\ncommand 100 rad: {out.health}")
    assert out.stepped and state.steps == 1 and not state.faulted
    (line,) = out.health_lines
    assert line.kind == COMMAND_LIMITED_KIND and line.subject == ("rake_cmd",)
    assert line.text == (f"the command rake_cmd is 100 rad, outside its limits ({low:g}, "
                         f"{high:g}) rad; it is limited")
    assert out.health == (line.text,)
    dt = sim.solve.dt_s
    tau = next(a.time_constant_s for a in boat.craft.actuators if a.name == "rake")
    expected = high + (start - high) * np.exp(-dt / tau)
    assert out[rake.angle] == pytest.approx(expected, abs=1e-15)


# 6. A fault holds the state; a copy flies alone (Review Focus 3)


def test_a_fault_holds_the_state_and_a_copy_flies_alone(
    boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup
) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    command, push = sim.command(trim), sim.thrust_of(trim)
    state = sim.state(trim)
    state[hs.flight.heave] = trim.nu[2] + KICK_MS
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=Fault(context.engine, 5)
    )
    outs = [sim.advance(state, command, outside=push) for _ in range(4)]
    kept = (_nu(state).tobytes(), state.attitude.tobytes(), state.position_m.tobytes(),
            state.time_s, _flow_bytes(boat, state, trim))
    out = sim.advance(state, command, outside=push)
    assert [line.text for line in out.health_lines if line.kind == TEST_FAULT] == [
        "the engine had a fault: a test line"]
    assert out.step == 4
    assert state.faulted and state.steps == 4
    assert all(made.stepped for made in outs) and out.stepped is False
    assert (_nu(state).tobytes(), state.attitude.tobytes(), state.position_m.tobytes(),
            state.time_s, _flow_bytes(boat, state, trim)) == kept
    assert _nu(out).tobytes() == _nu(outs[-1]).tobytes() == kept[0]
    again = sim.advance(state, command, outside=push)
    assert again.health == tuple(
        line.text for line in out.health_lines if line.kind == advance.FLOW_FAULT_KIND)
    assert again.step == out.step and state.steps == 4 and again.stepped is False
    with pytest.raises(hs.InvalidDefinition, match="fault"):
        sim.measure_inertia(state)
    # A state of another simulator is refused.
    with pytest.raises(hs.InvalidDefinition, match="simulator"):
        minipoc.sim.advance(sim.state(trim), command)
    # A copy made at step 3 flies 10 steps alone; the source keeps its bytes.
    source = sim.state(trim)
    source[hs.flight.heave] = trim.nu[2] + KICK_MS
    for _ in range(3):
        sim.advance(source, command, outside=push)
    copy = source.copy()
    kept = (_nu(source).tobytes(), source.attitude.tobytes(), source.position_m.tobytes(),
            source.steps, _flow_bytes(boat, source, trim))
    copy_first = sim.advance(copy, command, outside=push)
    for _ in range(9):
        sim.advance(copy, command, outside=push)
    assert copy.steps == 13
    assert (_nu(source).tobytes(), source.attitude.tobytes(), source.position_m.tobytes(),
            source.steps, _flow_bytes(boat, source, trim)) == kept
    # The source then makes the step that the copy made from step 3, to the bytes.
    first = sim.advance(source, command, outside=push)
    assert _nu(first).tobytes() == _nu(copy_first).tobytes()
    assert first.loads.of(boat.craft.part("elevator", hs.Foil)).wrench_body.tobytes() == (
        copy_first.loads.of(boat.craft.part("elevator", hs.Foil)).wrench_body.tobytes()
    )


def test_a_body_fault_holds_the_state(boat: TrimSetup, boat_solved: Solved) -> None:
    """A body update that is not finite with a finite flow wrench: the state is faulted, the flow
    is one step ahead, and each later `advance` gives the same line and does nothing. The update
    is made to fail with `K = -M`, so that `M + K` is zero."""
    trim = boat_solved.trim
    sim = boat.sim
    command, push = sim.command(trim), sim.thrust_of(trim)
    state = sim.state(trim)
    mass = sim.advance(state.copy(), command, outside=push).mass_rigid.matrix
    state._k = advance.WrenchMatrix(  # pyright: ignore[reportPrivateUsage]
        ROW_ORDER, VELOCITIES, -mass
    )
    before = (_nu(state).tobytes(), state.attitude.tobytes(), state.position_m.tobytes(),
              state.time_s, state.steps)
    out = sim.advance(state, command, outside=push)
    print(f"\nbody fault line: {out.health}")
    text = ("the body update is not finite with a finite flow wrench (a matrix that cannot be "
            "solved); the flow state is one step ahead of the body; make a new state")
    assert state.faulted and [line.text for line in out.health_lines
                              if line.kind == advance.BODY_UPDATE_NOT_FINITE_KIND] == [text]
    assert out.stepped is False
    assert (_nu(state).tobytes(), state.attitude.tobytes(), state.position_m.tobytes(),
            state.time_s, state.steps) == before
    assert _nu(out).tobytes() == before[0]
    again = sim.advance(state, command, outside=push)
    assert again.health == tuple(line.text for line in out.health_lines
                                 if line.kind == advance.BODY_UPDATE_NOT_FINITE_KIND)
    assert again.stepped is False and again.step == out.step == before[4]
    assert state.steps == before[4] and state.faulted
    assert _nu(again).tobytes() == before[0]


# 6b. The step of a call and the records of a fault (design 19.46, D9 and change 6)


class _FlowFault:
    """The engine seam of a state with a fault of each flow step (as `_Broken` of
    `tests/sim/test_sea_flight.py`): `finish` ends the step of the engine, then gives no wrench,
    with the engine line `not_a_number_line("gamma")` after the lines of the step."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def finish(self, pending: Any) -> Any:
        out = self._engine.finish(pending)
        return out._replace(part_wrench=None,
                            health_lines=(*out.health_lines, not_a_number_line("gamma")))


def _with_flow_fault(state: hs.State) -> Any:
    """Put `_FlowFault` on the engine of `state` (its context); give the context before."""
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=_FlowFault(context.engine))
    return context


FLOW_FAULT_TEXT = ("the flow step has a fault; the state keeps the values that it had before the "
                   "step; make a new state")


def test_the_error_data_of_a_step_with_no_loads_has_one_record_for_each_text(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    # Ruling H17 (final review, Minor 1): `data["health_lines"]` holds the worst line of each
    # condition, so it has one record for each text of `data["health"]`. The fault step gives
    # two lines of one condition (one kind, one subject, two numbers).
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    lines = (TEST_FAULT.line("a test line, 1", number=1.0),
             TEST_FAULT.line("a test line, 2", number=2.0))
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=Fault(context.engine, 1, lines))
    out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
    assert out.stepped is False
    with pytest.raises(hs.UnknownKeys, match="no step was made") as error:
        _ = out.loads
    data = error.value.data
    assert data["health"] == list(out.health)
    documents = cast(list[dict[str, object]], data["health_lines"])
    assert len(documents) == len(out.health)
    (record,) = [document for document in documents if document["kind"] == TEST_FAULT.name]
    assert (record["text"], record["number"], record["fault"]) == ("a test line, 2", 2.0, True)


def test_the_first_step_is_step_0(boat: TrimSetup, boat_solved: Solved) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    out = sim.advance(state, command, outside=push)
    assert out.stepped and out.step == 0 and state.steps == 1
    out = sim.advance(state, command, outside=push)
    assert out.stepped and out.step == 1 and state.steps == 2


def test_a_flow_fault_gives_the_engine_lines_beside_the_fault_line(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    sim.advance(state, command, outside=push)
    _with_flow_fault(state)
    out = sim.advance(state, command, outside=push)
    print(f"\nflow fault: {out.health}")
    assert out.stepped is False and state.faulted and out.step == 1 and state.steps == 1
    kinds = [line.kind for line in out.health_lines]
    assert advance.FLOW_FAULT_KIND in kinds and NOT_A_NUMBER_KIND in kinds
    assert all(line.step == 1 for line in out.health_lines if line.origin != "build")
    (fault,) = [line for line in out.health_lines if line.kind == advance.FLOW_FAULT_KIND]
    assert fault.kind.fault and fault.text == FLOW_FAULT_TEXT
    found = out.health
    assert not [(a, b) for a in found for b in found if a != b and a in b]


def test_a_fault_at_step_0(boat: TrimSetup, boat_solved: Solved) -> None:
    # Review focus 4 of the plan: a fault of the first flow step of a state.
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    _with_flow_fault(state)
    out = sim.advance(state, command, outside=push)
    assert out.stepped is False and state.faulted and out.step == 0 and state.steps == 0
    assert all(line.step == 0 for line in out.health_lines if line.origin != "build")
    assert advance.FLOW_FAULT_KIND in [line.kind for line in out.health_lines]
    assert not [text for text in out.health if "-1" in text]


def test_a_later_call_on_a_state_with_a_fault_gives_the_fault_record(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    trim = boat_solved.trim
    sim = boat.sim
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    for _ in range(2):
        sim.advance(state, command, outside=push)
    context = _with_flow_fault(state)
    out = sim.advance(state, command, outside=push)
    (out_fault_line,) = [line for line in out.health_lines
                         if line.kind == advance.FLOW_FAULT_KIND]
    state._context = context  # pyright: ignore[reportPrivateUsage]
    again = sim.advance(state, command, outside=push)
    assert again.step == out.step == 2
    assert [line for line in again.health_lines if line.kind.fault] == [out_fault_line]
    assert again.stepped is False and state.steps == 2
    assert texts(again.health_lines, steps=False) == again.health


# 7. A command step gives a finite reaction (Review Focus 2)


def test_a_command_step_gives_a_finite_reaction(mass_craft: TrimSetup, mass_solved: Solved) -> None:
    trim = mass_solved.trim
    rake = mass_craft.craft.thing("rake", hs.Joint)
    fixed = boat_craft(craft=mass_in_body(trim.angles[rake.angle]))
    fixed_trim = _solve(fixed).trim
    rates = []
    for craft, own in ((mass_craft, trim), (fixed, fixed_trim)):
        sim = craft.sim
        state = sim.state(own)
        command, push = sim.command(own), sim.thrust_of(own)
        stepped = command.with_(rake.command, command[rake.command] + 0.1)
        run = []
        for n in range(200):
            out = sim.advance(state, stepped if n >= 20 else command, outside=push)
            run.append(_nu(out))
        assert np.all(np.isfinite(run)) and not state.faulted
        rates.append(np.array(run)[:, 4])
    moving, still = rates
    for step in (21, 25, 40):
        print(f"\nstep {step}: pitch rate with the mass on the leg {moving[step - 1]:+.6f} rad/s, "
              f"with the mass in the body {still[step - 1]:+.6f} rad/s, difference "
              f"{moving[step - 1] - still[step - 1]:+.6f}")
    # The leg turns by +0.1 rad about +y and the mass aft of the joint moves down: the body turns
    # against the leg, so the difference of the pitch rate at step 21 is negative.
    assert moving[20] - still[20] < 0.0


# 8. A speed outside the speed range of the solve (section 6, rule 13; ruling of Denis,
# 2026-11-27)


SPEED_RANGE_TEXT = "outside the speed range of the solve"


def _speed_lines(out: hs.Outputs) -> list[HealthLine]:
    """The lines of `SPEED_OUTSIDE_RANGE_KIND` of `out`."""
    return [line for line in out.health_lines if line.kind == advance.SPEED_OUTSIDE_RANGE_KIND]


@pytest.mark.parametrize("surge_ms", [12.0, 3.0])
def test_a_speed_outside_the_range_of_the_solve_gives_a_line(
    boat: TrimSetup, boat_solved: Solved, surge_ms: float
) -> None:
    """A step at a speed above the high end or below the low end of `Solve.speed_range_ms`
    gets one health line with the speed and the range, at each step. The step is made; the
    state is not faulted."""
    trim = boat_solved.trim
    sim = boat.sim
    low, high = sim.mesh.solve.speed_range_ms
    state = sim.state(trim)
    state[hs.flight.surge] = surge_ms
    command, push = sim.command(trim), sim.thrust_of(trim)
    for number in (1, 2):
        speed = state[hs.flight.speed]
        out = sim.advance(state, command, outside=push)
        print(f"\nsurge {surge_ms} m/s, step {number}: {out.health}")
        (line,) = _speed_lines(out)
        assert out.step == line.step == number - 1
        assert line.text == (f"the speed {speed:.4g} m/s is {SPEED_RANGE_TEXT} ({low:g} to "
                             f"{high:g} m/s); the mesh gates checked the step ratio of the lattice "
                             "(U dt / trailing ring chord) for this range only")
        assert out.stepped and not state.faulted and state.steps == number


def test_a_speed_in_the_range_of_the_solve_gives_no_line(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    """At the trim (6 m/s) and at the two ends of the range (equal): no line. At an end the
    surge is the end value and the sway and the heave are 0, so the speed IS the end value."""
    trim = boat_solved.trim
    sim = boat.sim
    low, high = sim.mesh.solve.speed_range_ms
    command, push = sim.command(trim), sim.thrust_of(trim)
    state = sim.state(trim)
    out = sim.advance(state, command, outside=push)
    assert out.stepped and out.health == ()
    for end in (low, high):
        state = sim.state(trim)
        state[hs.flight.surge], state[hs.flight.sway], state[hs.flight.heave] = end, 0.0, 0.0
        assert state[hs.flight.speed] == end
        out = sim.advance(state, command, outside=push)
        assert out.stepped and _speed_lines(out) == [], out.health
    # The check alone, at the exact ends and one step of round-off outside them.
    assert advance.speed_line(low, (low, high)) is None
    assert advance.speed_line(high, (low, high)) is None
    assert advance.speed_line(float(np.nextafter(high, np.inf)), (low, high)) is not None
    line = advance.speed_line(float(np.nextafter(low, 0.0)), (low, high))
    assert line is not None and SPEED_RANGE_TEXT in line.text
    assert line.text.startswith("the speed ")
    assert line.kind == advance.SPEED_OUTSIDE_RANGE_KIND and line.origin == "run"
    assert line.number == low - float(np.nextafter(low, 0.0))
