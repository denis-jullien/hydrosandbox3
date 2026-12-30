"""`advance` with the section drag, the junction and pod drag and the thrust of the propellers
(design 19.36, "Where the terms enter", "Outputs", "Health lines", tests 7 and 8 of "Tests and
records"; design 19.34, "One step" and "The joint load").

The craft is the propelled boat of `tests/trim_craft.py` (the tripped tables of the boat and the
cubics of the propeller), with the session fixtures of `conftest.py`. The tests of the pods use the
MiniPOC with its tripped tables (it has no open-water record: its trim has two rows and the
stand-in thrust) and the boat with a pod on a joint (`flight_craft.pod_on_joint`). The tests run the GPU engine (marker `gpu`); the test of the two engines also
runs the fp64 reference engine (markers `validation_slow` and `reference_slow`).
"""

import dataclasses
import math
from typing import Any, NamedTuple

import numpy as np
import pytest
from flight_craft import pod_on_joint
from trim_craft import (
    Linear,
    Solved,
    TrimSetup,
    boat_craft,
    boat_solve,
    minipoc_craft,
    propelled_boat_craft,
    with_parts,
)
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.case.result import PropellerLoad
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.sim import body, linear, statics
from hydrosandbox.sim.appendages import appendage_loads, appendages
from hydrosandbox.sim.engines import EngineStep
from hydrosandbox.sim.propulsion import (
    PROPELLER_MOTOR_LIMITED_KIND,
    PROPELLER_OVER_MOTOR_KIND,
    propeller_items,
    propeller_loads,
)
from hydrosandbox.sim.simulator import VISCOUS_SETTING_KIND
from hydrosandbox.sim.trim import ROW_ORDER
from hydrosandbox.sim.validity import SECTION_STALL_KIND
from hydrosandbox.sim.water import Water

pytestmark = pytest.mark.gpu

F = hs.flight
VELOCITIES = (F.surge, F.sway, F.heave, F.roll_rate, F.pitch_rate, F.yaw_rate)
LATERAL = (F.sway, F.roll_rate, F.yaw_rate)
KICK_MS = 0.05
# Test 7 of design 19.36: the bands of the release of design 19.34 (test 7).
RELEASE_BAND = 1e-3
# Test 8 of design 19.36: a call of the plan `2026-11-27-force-balance` (the size of test 9 of
# design 19.34 was 0.00029 m/s on the heave).
KICK_BAND_MS = 0.002
SHAFT_FACTOR = 1.05
# The two engines in a flight with the terms: a call of the plan `2026-11-27-force-balance` (the
# flight of test 11 of design 19.34, with no term, measured 2.7e-7 for a band of 6e-4).
ENGINE_BAND = 1e-5
# The stall case: all six held, the heave set so that the flow meets the craft at 27 degrees
# more than at the trim. Measured: from step 3 the lift coefficient of the lattice is above the
# branch of the tables of the front foil (1.61 against 1.51) and of the elevator (1.27 against
# 1.18); a heave of 1.5 m/s gives no line in 20 steps.
STALL_HEAVE_MS = 3.0


def _nu(values: Any) -> np.ndarray:
    return np.array([values[q] for q in VELOCITIES])


def _density(craft: TrimSetup) -> float:
    return craft.sim.solve.density_kgm3


def _step_lines(out: hs.Outputs) -> list[str]:
    """The texts of the lines of `out` that are not build notes (the build notes of the viscous
    record are in each result: `Simulator._build_notes`)."""
    return [line.text for line in out.health_lines if line.origin != "build"]


def _thrust_at_trim(craft: TrimSetup, trim: hs.Trim) -> PropellerLoad:
    (load,), _ = propeller_loads(propeller_items(craft.craft), frame_tree_of(craft.craft), trim.nu,
                                 dict(trim.angles), trim.speeds, _density(craft))
    return load


@pytest.fixture(scope="module")
def viscous_minipoc() -> TrimSetup:
    """The MiniPOC with its tripped tables (the pods have a drag)."""
    return minipoc_craft(transition="tripped")


@pytest.fixture(scope="module")
def viscous_minipoc_solved(viscous_minipoc: TrimSetup) -> Solved:
    return _solve(viscous_minipoc)


# A state starts at the shaft speed of the trim


def test_a_state_starts_at_the_shaft_speed_of_the_trim(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    trim = propelled_solved.trim
    motor = propelled.craft.part("prop", hs.Propeller)
    state = propelled.sim.state(trim)
    print(f"\nshaft speed of the trim {trim[motor.command]:.4f} rev/s")
    assert trim[motor.command] > 1.0
    assert state[motor.speed] == trim.speeds[motor.speed] == trim[motor.command]


def test_the_first_step_has_the_thrust_of_the_trim(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """At the first step the shaft is at its command and the body at the trim: the thrust is that
    of the trim point (a start at 0 rev/s would give no thrust)."""
    trim = propelled_solved.trim
    sim, p = propelled.sim, propelled.craft
    state = sim.state(trim)
    out = sim.advance(state, sim.command(trim))
    load = out.loads.of(p.part("prop", hs.Propeller))
    expected = _thrust_at_trim(propelled, trim)
    print(f"\nfirst step: thrust {load.thrust_n:.6f} N, trim {expected.thrust_n:.6f} N, J "
          f"{load.advance_ratio:.5f}, torque {load.torque_nm:.5f} N m, power {load.power_w:.3f} W")
    assert isinstance(load, PropellerLoad) and load.propeller == p.part("prop", hs.Propeller).name
    assert out[p.part("prop", hs.Propeller).speed] == trim.speeds[p.part("prop", hs.Propeller).speed]
    assert load.thrust_n == pytest.approx(expected.thrust_n, rel=1e-6)
    assert load.thrust_n > 0.0 and load.wrench_body[0] > 0.0
    for name in ("torque_nm", "power_w", "advance_ratio"):
        assert getattr(load, name) == pytest.approx(getattr(expected, name), rel=1e-6)
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        out.loads.of(dataclasses.replace(p.part("prop", hs.Propeller), diameter_m=0.2))


def test_each_result_names_its_setting(propelled: TrimSetup, propelled_solved: Solved) -> None:
    """Ruling F12 (design 19.36, "The config": "A result names its setting"): one build line with
    the setting, the viscosity and the count of tables is in a captive result, a trim and a
    step."""
    sim, trim = propelled.sim, propelled_solved.trim
    tables = sim.solve.tables
    assert tables is not None
    line = (f"viscous: the tripped setting, viscosity 1.189e-06 m2/s, "
            f"{len(tables)} tables")
    print(f"\n{line}")
    captive = sim.captive({F.surge: 6.0})
    out = sim.advance(sim.state(trim), sim.command(trim))
    for health in (captive.health, trim.health, out.health):
        assert health.count(line) == 1
    free = hs.build(sim.craft, sim.mesh, boat_solve("free", engine="reference"))
    text = f"viscous: the free setting, viscosity 1.189e-06 m2/s, {len(tables)} tables"
    assert [line.text for line in free.captive({F.surge: 6.0}).health_lines
            if line.kind == VISCOUS_SETTING_KIND] == [text]


# Test 7 of design 19.36: the release


def test_a_release_holds_the_trim_with_the_real_thrust(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    trim = propelled_solved.trim
    sim = propelled.sim
    assert sim.thrust_of(trim) == {}
    state = sim.state(trim)
    command = sim.command(trim)
    worst = np.zeros(6)
    for _ in range(400):
        out = sim.advance(state, command)
        assert out.stepped and _step_lines(out) == [], out.health
        worst = np.maximum(worst, np.abs(_nu(out) - trim.nu))
    print(f"\nrelease of 2 s, largest change of each body velocity {worst.tolist()}")
    assert np.all(worst < RELEASE_BAND)


def test_a_release_of_the_minipoc_holds_its_trim(
    viscous_minipoc: TrimSetup, viscous_minipoc_solved: Solved
) -> None:
    """The MiniPOC with its tripped tables and the open-water record of its two propellers
    (Task 11 of the plan `2026-11-27-force-balance`): a release of 2 s from the trim at 6 m/s
    (the two shafts tied) holds each body velocity within the band of test 7."""
    trim = viscous_minipoc_solved.trim
    sim = viscous_minipoc.sim
    assert sim.thrust_of(trim) == {}
    state = sim.state(trim)
    command = sim.command(trim)
    worst = np.zeros(6)
    for _ in range(400):
        out = sim.advance(state, command)
        assert out.stepped and _step_lines(out) == [], out.health
        worst = np.maximum(worst, np.abs(_nu(out) - trim.nu))
    print(f"\nMiniPOC release of 2 s, largest change of each body velocity {worst.tolist()}")
    assert np.all(worst < RELEASE_BAND)


# The shaft command answers


def test_more_shaft_speed_makes_the_craft_faster(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """The shaft command 5 % above the trim, the pitch and the lateral motion held: after 4 s the
    craft is faster than the trim and slower than the trim with that shaft pinned (the speed
    mode has a time constant of about 2 s: `a(surge, surge)` -0.495 1/s)."""
    trim = propelled_solved.trim
    sim, p = propelled.sim, propelled.craft
    shaft = SHAFT_FACTOR * trim[p.part("prop", hs.Propeller).command]
    state = sim.state(trim, held=(F.pitch_rate, *LATERAL))
    command = sim.command(trim).with_(p.part("prop", hs.Propeller).command, shaft)
    out = sim.advance(state, command)
    for _ in range(799):
        out = sim.advance(state, command)
        assert out.stepped, out.health
    pins = {p.thing("flap_port", hs.Flap).command: 0.0, p.thing("flap_stbd", hs.Flap).command: 0.0, p.thing("yaw", hs.Joint).command: 0.0,
            p.part("prop", hs.Propeller).command: shaft}
    faster = sim.trim_problem(motion=hs.STRAIGHT).solve(pins, {F.surge: trim[F.surge]})
    print(f"\nshaft {shaft:.4f} rev/s: surge after 4 s {out[F.surge]:.5f} m/s (speed "
          f"{out[F.speed]:.5f}), trim surge {trim[F.surge]:.5f} m/s; the trim with the shaft "
          f"pinned: speed {faster[F.speed]:.5f} m/s, surge {faster[F.surge]:.5f} m/s, pitch "
          f"{math.degrees(faster[F.pitch]):.4f} deg; health of the last step {out.health}")
    assert not state.faulted
    assert out[F.surge] > trim[F.surge]
    assert out[F.speed] < faster[F.speed]


# Test 8 of design 19.36: a kick of the surge against the linear model


def _expm(matrix: np.ndarray) -> np.ndarray:
    """The matrix exponential by its series (the norm of `a dt` is small)."""
    out, term = np.eye(len(matrix)), np.eye(len(matrix))
    for k in range(1, 31):
        term = term @ matrix / k
        out = out + term
    return out


def test_a_kick_of_the_surge_against_the_linear_model(
    propelled: TrimSetup, propelled_linear: Linear, propelled_model: hs.LinearModel
) -> None:
    """A kick of 0.05 m/s in surge, nothing held, the commands of the trim: the surge of the march
    against `x(t) = exp(a t) x0` of the linear model."""
    trim = propelled_linear.solved.trim
    sim = propelled.sim
    dt = sim.solve.dt_s
    state = sim.state(trim)
    state[F.surge] = state[F.surge] + KICK_MS
    command = sim.command(trim)
    reference = np.array([*trim.nu, 0.0, trim[F.pitch]])
    march = []
    for _ in range(400):
        out = sim.advance(state, command)
        assert out.stepped and _step_lines(out) == [], out.health
        march.append(np.array([out[h] for h in linear.STATES]) - reference)
    phi = _expm(np.asarray(propelled_model.a) * dt)
    x = np.zeros(8)
    x[0] = KICK_MS
    model = []
    for _ in range(400):
        x = phi @ x
        model.append(x)
    diff = np.abs(np.array(march) - np.array(model))[:, 0]
    times = dt * np.arange(1, 401)
    late = times >= 0.5 - 1e-9
    print(f"\nsurge kick: largest difference from the model from 0.5 to 2 s {diff[late].max():.6f} "
          f"m/s at {times[late][diff[late].argmax()]:.3f} s; before 0.5 s {diff[~late].max():.6f} "
          f"m/s at {times[~late][diff[~late].argmax()]:.3f} s; surge left at 2 s "
          f"{march[-1][0]:.6f} m/s (model {model[-1][0]:.6f})")
    assert diff[late].max() < KICK_BAND_MS


# The loads of a step


def _parts(vessel: Any, kind: type) -> list[Any]:
    return [part for part in map(vessel.part, vessel.part_names()) if isinstance(part, kind)]


@pytest.mark.parametrize("name", ["propelled", "viscous_minipoc"])
def test_the_loads_of_a_step_add_up(name: str, request: pytest.FixtureRequest) -> None:
    """The lattice and the viscous wrench of each lifting part, the wrench of each pod and of each
    propeller, the weight, the buoyancy and the wrench from outside give the acceleration of the
    step (the body update of scheme C by hand, as the tests of 19.34 do). The junction drag and
    the thrust are those of the velocities of the state before the step (the terms are explicit,
    design 19.36)."""
    craft: TrimSetup = request.getfixturevalue(name)
    trim = request.getfixturevalue(f"{name}_solved").trim
    sim, vessel = craft.sim, craft.craft
    record = sim.solve
    assert record.tables is not None
    lay = sim.layout
    items = appendages(vessel, sim.mesh, lay)
    pods, props = _parts(vessel, hs.Pod), _parts(vessel, hs.Propeller)
    assert (len(pods) > 0) == (name == "viscous_minipoc")
    command, push = sim.command(trim), sim.thrust_of(trim)
    state = sim.state(trim)
    state[F.heave] = trim.nu[2] + KICK_MS
    angles = dict(trim.angles)
    joints = {signal: float(angles.get(signal, 0.0)) for signal in lay.joint_signals}
    mass = body.mass_matrix(vessel, angles)
    nu, accel_before, roll, pitch = _nu(state), np.zeros(6), 0.0, trim[F.pitch]
    speeds = dict(trim.speeds)
    for number in (1, 2, 3):
        out = sim.advance(state, command, outside=push)
        assert out.stepped, out.health
        lifting = [out.loads.of(part) for part in vessel.lifting_parts()]
        flow = sum(loads.wrench_body + loads.viscous_wrench_body for loads in lifting)
        pod_wrench = sum((out.loads.of(pod).wrench_body for pod in pods), np.zeros(6))
        recorded = [out.loads.of(prop) for prop in props if prop.open_water is not None]
        prop_wrench = sum((load.wrench_body for load in recorded), np.zeros(6))
        wrench = (
            flow + pod_wrench + prop_wrench
            + statics.weight_wrench(statics.masses(vessel, angles), roll, pitch)
            + statics.buoyancy_wrench(statics.volumes(vessel, sim.mesh, angles), roll, pitch,
                                      _density(craft))
            + np.array([push.get(row, 0.0) for row in ROW_ORDER])
        )
        # The added mass of the pods is in the wrench of each pod, at the acceleration of the step
        # (pods design, item 5), so the inertia of the hand sum is that of the lattice.
        terms = appendage_loads(items, lay.frames, nu, joints, record, _density(craft))
        pod_added = terms.pod_added.sum(axis=0)
        hand = body.body_update(
            mass=mass, inertia=state.step_inertia.matrix - pod_added, momentum_before=mass @ nu,
            relative_now=np.zeros(6), nu=nu, accel_before=accel_before, wrench=wrench, held=(),
            dt_s=sim.solve.dt_s,
        )
        got = np.array([out.acceleration_of(q) for q in VELOCITIES])
        print(f"\n{name} step {number}: acceleration {got.tolist()}, by hand {hand.accel.tolist()}")
        assert np.max(np.abs(got - hand.accel)) < 1e-10 * np.max(np.abs(hand.accel)), number
        # The junction and the pod terms by their own path at the velocities before the step.
        # The viscous force of a strut less the sum of the section drag of its strips is its
        # junction force; the GPU engine sums the strips in fp32, so the band is 1e-5 N (a call
        # of this test; the change of the junction force in one step after the kick is about
        # 1e-4 N).
        for row, item in enumerate(items.junctions):
            loads = out.loads.of(item.part)
            np.testing.assert_allclose(
                loads.viscous_wrench_body[:3] - loads.strip_drag_n.sum(axis=0),
                terms.junction_wrench[row, :3], rtol=0, atol=1e-5,
            )
        junction = terms.junction_wrench.sum(axis=0)
        np.testing.assert_allclose(pod_wrench, terms.pod_wrench.sum(axis=0) - pod_added @ got,
                                   rtol=1e-9, atol=1e-9)
        if recorded:
            for prop in props:
                assert out[prop.speed] == speeds[prop.speed]
            loads, _ = propeller_loads(propeller_items(vessel), frame_tree_of(vessel), nu, angles, speeds,
                                       _density(craft))
            by_hand = sum((load.wrench_body for load in loads), np.zeros(6))
            np.testing.assert_allclose(prop_wrench, by_hand, rtol=1e-12)
        assert np.abs(junction).max() > 0.1
        nu, accel_before = _nu(out), got
        roll, pitch = out[F.roll], out[F.pitch]


def test_the_loads_of_a_pod_and_a_propeller_with_no_record() -> None:
    """The MiniPOC of stage 2 with its tripped tables: each pod has its drag; its propellers have
    no open-water record, so they have no loads."""
    craft = minipoc_craft(transition="tripped", open_water=False)
    sim, vessel = craft.sim, craft.craft
    trim = _solve(craft).trim
    out = sim.advance(sim.state(trim), sim.command(trim), outside=sim.thrust_of(trim))
    for pod in _parts(vessel, hs.Pod):
        loads = out.loads.of(pod)
        assert loads.part == pod and loads.wrench_body[0] < 0.0
    prop = _parts(vessel, hs.Propeller)[0]
    with pytest.raises(hs.UnknownKeys, match="open-water record"):
        out.loads.of(prop)


# The joint load


def _rake_moment(wrench: np.ndarray) -> float:
    """The moment of `wrench` (about the body origin) about the axis of the rake joint of the
    boat: +y through (-0.83, 0, 0). The rake joint has the body as its parent, so its place and
    its axis do not move with the joint angles."""
    place, axis = np.array([-0.83, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    return float((wrench[3:] - np.cross(place, wrench[:3])) @ axis)


def test_the_joint_load_has_the_viscous_part(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """The rake joint of the boat: the flow part is the moment of the lattice and of the viscous
    wrench of the elevator and of the rudder about the axis."""
    trim = propelled_solved.trim
    sim, p = propelled.sim, propelled.craft
    state = sim.state(trim, held=VELOCITIES)
    out = sim.advance(state, sim.command(trim))
    load = out.joint_load_of(p.thing("rake", hs.Joint))
    lattice = sum(_rake_moment(out.loads.of(part).wrench_body) for part in (p.part("elevator", hs.Foil), p.part("rudder", hs.Strut)))
    viscous = sum(_rake_moment(out.loads.of(part).viscous_wrench_body)
                  for part in (p.part("elevator", hs.Foil), p.part("rudder", hs.Strut)))
    print(f"\nrake joint: flow {load.flow_nm:.6f} N m; lattice {lattice:.6f} N m, viscous "
          f"{viscous:.6f} N m")
    assert load.flow_nm == pytest.approx(lattice + viscous, rel=1e-12)
    assert abs(viscous) > 0.1
    assert load.total_nm == pytest.approx(load.flow_nm + load.buoyancy_nm, rel=1e-15, abs=0)


def test_the_joint_load_has_the_pods_of_the_joint() -> None:
    """The boat with a pod on the frame of the yaw joint (`flight_craft.pod_on_joint`) and the
    tripped tables: the flow part of the load of the rake joint has the moment of the pod drag."""
    vessel = pod_on_joint()
    craft = boat_craft(craft=vessel, settings=boat_solve("tripped"))
    trim = _solve(craft).trim
    sim, p = craft.sim, vessel
    state = sim.state(trim, held=VELOCITIES)
    out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))
    lifting = sum(
        _rake_moment(out.loads.of(part).wrench_body + out.loads.of(part).viscous_wrench_body)
        for part in (p.part("elevator", hs.Foil), p.part("rudder", hs.Strut))
    )
    pod = out.loads.of(p.part("pod", hs.Pod)).wrench_body
    load = out.joint_load_of(p.thing("rake", hs.Joint))
    print(f"\nrake joint with a pod: flow {load.flow_nm:.6f} N m, lifting parts {lifting:.6f}, "
          f"pod {_rake_moment(pod):.6f} N m (pod drag {pod[0]:.4f} N)")
    assert pod[0] < 0.0 and abs(_rake_moment(pod)) > 1e-2
    assert load.flow_nm == pytest.approx(lifting + _rake_moment(pod), rel=1e-12)


# The inertia of one step takes the lattice only


class _Engine:
    """The seam of an engine with its section drag dropped (`drop`, the step of an engine with
    no viscous record) or added to the lattice wrench (the wrong use)."""

    def __init__(self, engine: Any, mode: str) -> None:
        self._engine, self._mode = engine, mode

    def new_state(self) -> Any:
        return self._engine.new_state()

    def copy_state(self, state: Any) -> Any:
        return self._engine.copy_state(state)

    def step(self, state: Any, nu: Any, angles: Any, water: Water) -> EngineStep:
        out: EngineStep = self._engine.step(state, nu, angles, water)
        assert out.drag is not None and out.part_wrench is not None
        if self._mode == "drop":
            return out._replace(drag=None)
        return out._replace(part_wrench=out.part_wrench + out.drag.part_wrench)


def _measured(sim: hs.Simulator, state: hs.State, mode: str) -> tuple[np.ndarray, np.ndarray]:
    copy = state.copy()
    context = copy._context  # pyright: ignore[reportPrivateUsage]
    copy._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=_Engine(context.engine, mode)
    )
    sim.measure_inertia(copy)
    return copy.step_inertia.matrix, copy.mass_added.matrix


def test_the_inertia_matrices_do_not_change_with_the_record(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """`K` and `Ma` of the state with the record against those of the same state with an engine
    that gives no section drag (the step of an engine with no viscous record): equal to 1e-9.
    The section drag in the wrench of the measurement would change `K`."""
    sim = propelled.sim
    state = sim.state(propelled_solved.trim)
    k, ma = state.step_inertia.matrix, state.mass_added.matrix
    k_none, ma_none = _measured(sim, state, "drop")
    k_wrong, _ = _measured(sim, state, "add")
    print(f"\nK with and with no record {np.abs(k - k_none).max():.3e}, Ma "
          f"{np.abs(ma - ma_none).max():.3e}; K with the drag in the wrench "
          f"{np.abs(k - k_wrong).max():.3e}")
    assert np.abs(k - k_none).max() <= 1e-9 and np.abs(ma - ma_none).max() <= 1e-9
    assert np.abs(k - k_wrong).max() > 1e-3


# Test 3 of design 19.36 in a flight: the two engines


class _Flown(NamedTuple):
    trim: hs.Trim
    march: np.ndarray


def _fly(craft: TrimSetup) -> _Flown:
    trim = _solve(craft).trim
    sim = craft.sim
    state = sim.state(trim)
    state[F.heave] = state[F.heave] + KICK_MS
    command = sim.command(trim)
    rows = []
    for _ in range(100):
        out = sim.advance(state, command)
        assert out.stepped and _step_lines(out) == [], out.health
        rows.append(_nu(out))
    return _Flown(trim, np.array(rows))


@pytest.mark.validation_slow
@pytest.mark.reference_slow
def test_the_two_engines_fly_the_same_with_the_terms() -> None:
    """Each engine makes its own trim of the propelled boat and its own state; a kick of 0.05 m/s
    in heave, then 100 steps with the command of the own trim."""
    gpu = _fly(propelled_boat_craft())
    ref = _fly(propelled_boat_craft(engine="reference"))
    motor = hs.reference_boat().part("prop", hs.Propeller)
    diff = np.abs(ref.march - gpu.march)
    print(f"\nshaft of the trims: GPU {gpu.trim[motor.command]:.5f}, reference "
          f"{ref.trim[motor.command]:.5f} rev/s; largest difference of each body velocity "
          f"{diff.max(axis=0).tolist()}")
    assert np.all(np.isfinite(diff))
    assert diff.max() <= ENGINE_BAND


# The health lines of a step


def test_a_stalled_strip_gives_a_line_and_the_flight_goes_on(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """All six held at a heave of 3 m/s: the strips of the front foil leave the branch of their
    table. Each such step has the stall line at its step (`out.step`), and the flight goes on."""
    trim = propelled_solved.trim
    sim = propelled.sim
    state = sim.state(trim, held=VELOCITIES)
    state[F.heave] = STALL_HEAVE_MS
    command = sim.command(trim)
    stalled = []
    for number in range(1, 11):
        out = sim.advance(state, command)
        assert out.stepped and not state.faulted and state.steps == number
        lines = [line for line in out.health_lines if line.kind == SECTION_STALL_KIND]
        assert out.step == number - 1
        assert all(line.step == out.step for line in lines)
        if lines:
            stalled.append(number)
        if number == 10:
            print(f"\nstep {out.step}: {[line.text for line in lines]}")
            # The subject is the part, then its strips: two strips or more (the words "strips").
            assert any(line.subject[0] == "front_foil" and len(line.subject) >= 3
                       for line in lines)
    print(f"steps with a stall line: {stalled}")
    assert stalled == list(range(stalled[0], 11)) and stalled[0] <= 5


# A motor with a power limit


def test_a_trim_past_the_power_limit_is_the_free_trim_and_the_flight_is_limited(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    """The trim does not apply the limit: it finds the speed that the craft needs, and a line
    gives the power. The flight applies it."""
    free = propelled_solved.trim
    prop = propelled.craft.part("prop", hs.Propeller)
    limit = 0.5 * _thrust_at_trim(propelled, free).power_w
    weak = propelled_boat_craft(craft=with_parts(
        propelled.craft, prop=dataclasses.replace(prop, power_limit_w=limit)))
    trim = _solve(weak).trim
    motor = weak.craft.part("prop", hs.Propeller)
    assert trim[motor.command] == pytest.approx(free[prop.command], rel=1e-9)
    (line,) = [each for each in trim.health_lines if each.kind == PROPELLER_OVER_MOTOR_KIND]
    out = weak.sim.advance(weak.sim.state(trim), weak.sim.command(trim))
    load = out.loads.of(motor)
    assert load.power_w == pytest.approx(limit, rel=1e-9)
    assert line.number == pytest.approx(trim[motor.command] - load.speed_revps, rel=1e-6)
    assert load.speed_revps < out[motor.speed] == trim[motor.command]
    assert PROPELLER_MOTOR_LIMITED_KIND in {each.kind for each in out.health_lines}
