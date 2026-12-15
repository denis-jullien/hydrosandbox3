"""The state of a flight and the inertia of one step (design 19.34, "The inertia of one step").

All tests run a trim on the GPU, shared by the module. A trim takes about 1 s on the boat and
1.6 s on the MiniPOC.
"""

import dataclasses
from typing import Any, cast

import numpy as np
import pytest
from trim_craft import TEST_FAULT, Fault, Solved, TrimSetup, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.health import at_step
from hydrosandbox.sim import advance, body
from hydrosandbox.sim.trim import ROW_ORDER, flow_state_of
from hydrosandbox.sim.water import Calm

pytestmark = pytest.mark.gpu

VELOCITIES = (
    hs.flight.surge, hs.flight.sway, hs.flight.heave,
    hs.flight.roll_rate, hs.flight.pitch_rate, hs.flight.yaw_rate,
)


@pytest.fixture(scope="module")
def boat() -> TrimSetup:
    return boat_craft()


@pytest.fixture(scope="module")
def minipoc() -> TrimSetup:
    return minipoc_craft()


@pytest.fixture(scope="module")
def boat_solved(boat: TrimSetup) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="module")
def minipoc_solved(minipoc: TrimSetup) -> Solved:
    return _solve(minipoc)


def _engine(craft: TrimSetup) -> Any:
    return craft.sim._engine  # pyright: ignore[reportPrivateUsage]


def _flow(state: hs.State) -> Any:
    return state._flow  # pyright: ignore[reportPrivateUsage]


def _wrench_of_a_step(craft: TrimSetup, flow: Any, trim: hs.Trim) -> bytes:
    """The bytes of the part wrenches of one step on a COPY of `flow` at the point of `trim`."""
    engine = _engine(craft)
    step = engine.step(engine.copy_state(flow), trim.nu, dict(trim.angles), Calm(None))
    assert step.part_wrench is not None
    return bytes(step.part_wrench.tobytes())


def _growth(craft: TrimSetup, trim: hs.Trim, state: hs.State) -> float:
    mass = body.mass_matrix(craft.craft, trim.angles)
    return float(np.abs(np.linalg.eigvals(np.linalg.solve(mass, state.step_inertia.matrix))).max())


# 1. The inertia of one step (design test 5)


@pytest.mark.parametrize(
    ("name", "k_heave", "ma_heave", "growth"),
    [("boat", 16.23, 8.95, 0.274), ("minipoc", 18.31, 9.71, 0.439)],
)
def test_the_inertia_of_one_step(
    name: str, k_heave: float, ma_heave: float, growth: float,
    boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup, minipoc_solved: Solved,
) -> None:
    craft, solved = (boat, boat_solved) if name == "boat" else (minipoc, minipoc_solved)
    state = craft.sim.state(solved.trim)
    z, w = hs.rows.force_z, hs.flight.heave
    np.set_printoptions(precision=4, linewidth=160, suppress=True)
    print(f"\n{name} K:\n{state.step_inertia.matrix}\nMa:\n{state.mass_added.matrix}")
    print(f"K heave {state.step_inertia.of(z, w):.4f} Ma heave {state.mass_added.of(z, w):.4f} "
          f"growth {_growth(craft, solved.trim, state):.4f}")
    assert state.step_inertia.of(z, w) == pytest.approx(k_heave, rel=0.02)
    assert state.mass_added.of(z, w) == pytest.approx(ma_heave, rel=0.02)
    assert abs(_growth(craft, solved.trim, state) - growth) < 0.01
    # A second measurement from the same state gives the same bytes, and the flow state of the
    # state is as it was: a step of a copy of it gives the same wrench before and after.
    before = _wrench_of_a_step(craft, _flow(state), solved.trim)
    first = (state.step_inertia.matrix.tobytes(), state.mass_added.matrix.tobytes())
    craft.sim.measure_inertia(state)
    assert (state.step_inertia.matrix.tobytes(), state.mass_added.matrix.tobytes()) == first
    assert _wrench_of_a_step(craft, _flow(state), solved.trim) == before
    assert state.steps == 0 and state.time_s == 0.0


def test_the_matrices_are_read_only_and_known_by_handle(boat: TrimSetup, boat_solved: Solved) -> None:
    state = boat.sim.state(boat_solved.trim)
    matrix = state.step_inertia
    assert matrix.rows == ROW_ORDER and matrix.columns == VELOCITIES
    assert not matrix.matrix.flags.writeable
    assert matrix.of(hs.rows.force_z, hs.flight.heave) == matrix.matrix[2, 2]
    assert matrix.of(hs.rows.moment_y, hs.flight.surge) == matrix.matrix[4, 0]
    with pytest.raises(hs.UnknownKeys, match="roll"):
        matrix.of(hs.rows.force_z, hs.flight.roll)
    with pytest.raises(hs.UnknownKeys, match="heave"):
        matrix.of(hs.flight.heave, hs.flight.heave)


def test_measure_inertia_uses_the_present_velocity(boat: TrimSetup, boat_solved: Solved) -> None:
    state = boat.sim.state(boat_solved.trim)
    first = state.step_inertia.matrix.copy()
    state[hs.flight.surge] = 7.0
    boat.sim.measure_inertia(state)
    assert not np.array_equal(state.step_inertia.matrix, first)
    assert state.step_inertia.of(hs.rows.force_z, hs.flight.heave) == pytest.approx(
        first[2, 2], rel=0.1
    )


# 2. A state starts at the trim


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_a_state_starts_at_the_trim(
    name: str, boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    craft, solved = (boat, boat_solved) if name == "boat" else (minipoc, minipoc_solved)
    trim = solved.trim
    state = craft.sim.state(trim)
    for place, quantity in enumerate(VELOCITIES):
        assert state[quantity] == trim.nu[place]
    assert state[hs.flight.roll] == 0.0
    assert state[hs.flight.pitch] == pytest.approx(trim[hs.flight.pitch], abs=1e-15)
    assert state[hs.flight.speed] == pytest.approx(float(np.linalg.norm(trim.nu[:3])), abs=1e-15)
    assert np.linalg.norm(state.attitude) == pytest.approx(1.0, abs=1e-15)
    assert body.roll_pitch(state.attitude)[1] == pytest.approx(trim[hs.flight.pitch], abs=1e-15)
    assert not state.position_m.any() and state.position_m.shape == (3,)
    assert not state.position_m.flags.writeable and not state.attitude.flags.writeable
    assert state.time_s == 0.0 and state.steps == 0 and not state.faulted
    # Task 7: the ids of the trim and the actuation id (the march reads the laws).
    assert state.held == () and state.made_by == {**trim.made_by,
                                                  "actuation": craft.craft.ids.actuation}
    for thing in craft.craft.things():
        if not isinstance(thing, hs.Propeller):
            assert state[thing.angle] == trim.angles[thing.angle]
            assert state[thing.rate] == 0.0
        else:
            # A state starts at the propeller speeds of the trim (design 19.36). The boat has two
            # rows and no pin on the speed: the speed is 0. The MiniPOC has an open-water record
            # on its two propellers: three rows, the speed is solved.
            assert state[thing.speed] == trim.speeds[thing.speed]
            if name == "boat":
                assert state[thing.speed] == 0.0
            else:
                assert state[thing.speed] == trim[thing.command] > 0.0
    mass = body.mass_matrix(craft.craft, trim.angles)
    assert np.array_equal(state._momentum, mass @ trim.nu)  # pyright: ignore[reportPrivateUsage]
    assert not state._accel.any()  # pyright: ignore[reportPrivateUsage]


def test_the_flow_state_of_a_state_is_a_copy_of_the_trim(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    trim = boat_solved.trim
    before = _wrench_of_a_step(boat, flow_state_of(trim), trim)
    state = boat.sim.state(trim)
    assert _flow(state) is not flow_state_of(trim)
    engine = _engine(boat)
    for _ in range(10):
        step = engine.step(_flow(state), trim.nu + np.array([0.0, 0.0, 0.3, 0, 0, 0]),
                           dict(trim.angles), Calm(None))
        assert step.part_wrench is not None
    assert _wrench_of_a_step(boat, flow_state_of(trim), trim) == before
    # A second state of the same trim starts the same way.
    other = boat.sim.state(trim)
    assert _wrench_of_a_step(boat, _flow(other), trim) == before


def test_a_kick_sets_one_velocity_and_keeps_the_momentum_of_the_step_before(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    trim = boat_solved.trim
    state = boat.sim.state(trim)
    state[hs.flight.heave] = 0.05
    assert state[hs.flight.heave] == 0.05 and state[hs.flight.surge] == trim.nu[0]
    mass = body.mass_matrix(boat.craft, trim.angles)
    expected = mass @ np.array([trim.nu[0], 0, 0.05, 0, 0, 0])
    assert state._momentum == pytest.approx(expected, abs=1e-12)  # pyright: ignore[reportPrivateUsage]
    assert state.step_inertia.matrix.tobytes() == boat.sim.state(trim).step_inertia.matrix.tobytes()


# 3. Refusals


def test_wrong_trims_and_wrong_held_keys_are_refused(
    boat: TrimSetup, boat_solved: Solved, minipoc_solved: Solved
) -> None:
    sim, trim = boat.sim, boat_solved.trim
    with pytest.raises(hs.InvalidDefinition, match="simulator") as other:
        sim.state(minipoc_solved.trim)
    # Ruling Y2 of stage 4: the refusal names each id that differs, with the two values.
    for name in ("shape", "mass", "mesh"):
        assert name in cast(list[str], other.value.data["differ"])
        assert minipoc_solved.trim.made_by[name] in str(other.value)
        assert trim.made_by[name] in str(other.value)
    rake = boat.craft.thing("rake", hs.Joint)
    for wrong in (hs.flight.roll, hs.flight.speed, rake.angle, hs.rows.force_x):
        with pytest.raises(hs.UnknownKeys, match=str(wrong)):
            sim.state(trim, held=(hs.flight.sway, wrong))
    with pytest.raises(hs.UnknownKeys, match="roll"):
        boat.sim.state(trim, held=(hs.flight.roll,))
    state = sim.state(trim)
    for handle in (hs.flight.roll, hs.flight.pitch, hs.flight.speed, rake.angle, rake.rate):
        with pytest.raises(hs.UnknownKeys, match=str(handle)):
            state[handle] = 0.1
    with pytest.raises(hs.UnknownKeys, match="height"):
        state[hs.flight.height]
    with pytest.raises(hs.InvalidDefinition, match="heave"):
        state[hs.flight.heave] = float("nan")
    assert state[hs.flight.heave] == trim.nu[2]


def test_each_read_of_a_state_gives_the_value_of_its_whole_table(
    minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    # The final review of the ROS node (I3): `state[handle]` reads a velocity or a signal at once,
    # with no table. Each handle gives the same float as the whole table of the state, also after
    # steps, and the text of a refusal does not change.
    sim, trim = minipoc.sim, minipoc_solved.trim
    state = sim.state(trim)
    command = sim.command(trim)
    for _ in range(5):
        sim.advance(state, command)
    table = state._values()  # pyright: ignore[reportPrivateUsage]
    assert set(VELOCITIES) < set(table) and hs.flight.roll in table
    assert any(isinstance(handle, hs.Signal) for handle in table)
    for handle, value in table.items():
        got = state[handle]
        assert type(got) is type(value) and float(got).hex() == float(value).hex(), handle
    with pytest.raises(hs.UnknownKeys) as caught:
        state[hs.Control("no_control")]
    assert caught.value.message == (
        "state: no_control is not a handle of this state; known: "
        + ", ".join(str(handle) for handle in table))


def test_held_quantities_are_kept_once_in_the_order_of_the_velocities(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    state = boat.sim.state(
        boat_solved.trim,
        held=(hs.flight.yaw_rate, hs.flight.sway, hs.flight.yaw_rate, hs.flight.roll_rate),
    )
    assert state.held == (hs.flight.sway, hs.flight.roll_rate, hs.flight.yaw_rate)
    assert state.copy().held == state.held
    # A generator is read one time, as a tuple (final review M11).
    given = (h for h in (hs.flight.yaw_rate, hs.flight.sway))
    assert boat.sim.state(boat_solved.trim, held=given).held == (  # type: ignore[arg-type]
        hs.flight.sway, hs.flight.yaw_rate,
    )


def test_measure_inertia_refuses_a_state_of_another_simulator_or_a_fault(
    boat: TrimSetup, boat_solved: Solved, minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    state = boat.sim.state(boat_solved.trim)
    with pytest.raises(hs.InvalidDefinition, match="simulator"):
        minipoc.sim.measure_inertia(state)
    flow_before = _wrench_of_a_step(boat, _flow(state), boat_solved.trim)
    fault = at_step([advance.FLOW_FAULT_KIND.line("a test fault")], 0)[0]
    state._faulted = fault  # pyright: ignore[reportPrivateUsage]
    assert state.faulted
    with pytest.raises(hs.InvalidDefinition, match="a test fault") as error:
        boat.sim.measure_inertia(state)
    assert error.value.data["fault"] == "a test fault"
    assert _wrench_of_a_step(boat, _flow(state), boat_solved.trim) == flow_before


def test_measure_inertia_counts_its_flow_steps_from_0(boat: TrimSetup, boat_solved: Solved) -> None:
    # Change 12 of design 19.46: the flow step with a fault counts from 0 in the text. The seam
    # `Fault` gives a fault at its first or its second flow step (the + step of surge).
    for at, count in ((1, 0), (2, 1)):
        state = boat.sim.state(boat_solved.trim)
        context = state._context  # pyright: ignore[reportPrivateUsage]
        state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
            context, engine=Fault(context.engine, at))
        with pytest.raises(hs.TrimFailed, match=rf"flow step {count} of the \+1 step of ") as error:
            boat.sim.measure_inertia(state)
        assert error.value.data["health"] == ["the engine had a fault: a test line"]
        assert error.value.data["health_lines"] == [  # change 14 of design 19.46
            TEST_FAULT.line("the engine had a fault: a test line").document()]


def test_the_error_data_of_measure_inertia_has_one_record_for_each_text(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    # Ruling H17 (final review, Minor 1): `data["health_lines"]` holds the worst line of each
    # condition, so it has one record for each text of `data["health"]`. The flow step with the
    # fault gives two lines of one condition (one kind, one subject, two numbers).
    state = boat.sim.state(boat_solved.trim)
    lines = (TEST_FAULT.line("a test line, 1", number=1.0),
             TEST_FAULT.line("a test line, 2", number=2.0))
    context = state._context  # pyright: ignore[reportPrivateUsage]
    state._context = dataclasses.replace(  # pyright: ignore[reportPrivateUsage]
        context, engine=Fault(context.engine, 1, lines))
    with pytest.raises(hs.TrimFailed, match=r"flow step 0 of the \+1 step of ") as error:
        boat.sim.measure_inertia(state)
    data = error.value.data
    found = cast(list[str], data["health"])
    documents = cast(list[dict[str, object]], data["health_lines"])
    assert "a test line, 2" in found and "a test line, 1" not in found
    assert len(documents) == len(found)
    (record,) = [document for document in documents if document["kind"] == TEST_FAULT.name]
    assert (record["text"], record["number"], record["fault"]) == ("a test line, 2", 2.0, True)


def test_measure_inertia_refuses_a_state_at_rest(boat: TrimSetup, boat_solved: Solved) -> None:
    state = boat.sim.state(boat_solved.trim)
    first = state.step_inertia.matrix.tobytes()
    for quantity in (hs.flight.surge, hs.flight.heave):
        state[quantity] = 0.0
    with pytest.raises(hs.InvalidDefinition, match="speed that is not zero"):
        boat.sim.measure_inertia(state)
    assert state.step_inertia.matrix.tobytes() == first


def test_made_by_of_a_state_is_read_only(boat: TrimSetup, boat_solved: Solved) -> None:
    state = boat.sim.state(boat_solved.trim)
    with pytest.raises(AttributeError):
        state.made_by = {"actuation": "another"}  # type: ignore[misc]
    with pytest.raises(TypeError):
        state.made_by["actuation"] = "another"  # type: ignore[index]
    assert state.made_by == {**boat_solved.trim.made_by,
                             "actuation": boat.craft.ids.actuation}


def test_thrust_of_gives_the_thrust_needed_in_a_new_dict(
    boat: TrimSetup, boat_solved: Solved, minipoc_solved: Solved
) -> None:
    push = boat.sim.thrust_of(boat_solved.trim)
    assert push == {hs.rows.force_x: boat_solved.trim.thrust_needed_n}
    push[hs.rows.force_y] = 1.0
    assert boat.sim.thrust_of(boat_solved.trim) == {
        hs.rows.force_x: boat_solved.trim.thrust_needed_n
    }
    with pytest.raises(hs.InvalidDefinition, match="simulator"):
        boat.sim.thrust_of(minipoc_solved.trim)


# 4. A copy flies alone (seam form; Task 6 adds the same with `advance`)


def test_a_copy_flies_alone(boat: TrimSetup, boat_solved: Solved) -> None:
    trim = boat_solved.trim
    state = boat.sim.state(trim, held=(hs.flight.sway,))
    copy = state.copy()
    assert _flow(copy) is not _flow(state)
    assert copy.step_inertia.matrix.tobytes() == state.step_inertia.matrix.tobytes()
    assert copy.position_m is not state.position_m
    engine = _engine(boat)
    kicked = trim.nu + np.array([0.0, 0.0, 0.2, 0, 0, 0])
    for _ in range(5):
        engine.step(_flow(copy), kicked, dict(trim.angles), Calm(None))
    copy[hs.flight.heave] = 0.3
    assert state[hs.flight.heave] == trim.nu[2]
    assert _wrench_of_a_step(boat, _flow(state), trim) == _wrench_of_a_step(
        boat, boat.sim.state(trim)._flow, trim  # pyright: ignore[reportPrivateUsage]
    )
    assert copy[hs.flight.heave] == 0.3
    # The matrices of the copy are its own: a new measurement on the copy leaves the state alone.
    first = state.step_inertia.matrix.tobytes()
    boat.sim.measure_inertia(copy)
    assert state.step_inertia.matrix.tobytes() == first
    # The servo angles, the momentum and the attitude of the copy are its own: a change of the
    # source after the copy does not show in the copy.
    rake = boat.craft.thing("rake", hs.Joint)
    other = state.copy()
    kept = (other[rake.angle], other._momentum.copy(), other.attitude.copy())  # pyright: ignore[reportPrivateUsage]
    state._angles[rake.angle] += 0.01  # pyright: ignore[reportPrivateUsage]
    state._momentum[2] += 1.0  # pyright: ignore[reportPrivateUsage]
    state._attitude[0] = 0.0  # pyright: ignore[reportPrivateUsage]
    assert other[rake.angle] == kept[0]
    assert np.array_equal(other._momentum, kept[1])  # pyright: ignore[reportPrivateUsage]
    assert np.array_equal(other.attitude, kept[2])


def test_the_state_is_exported() -> None:
    assert advance.State is hs.State
