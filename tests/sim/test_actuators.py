"""The servo, the shaft and the command (design 19.34, "The servo and the shaft").

Tests 1 to 4 need no GPU. Test 5 (`Simulator.command`) runs a trim on the GPU, shared by the
module.
"""

import math
from types import MappingProxyType

import numpy as np
import pytest
from trim_craft import Craft, Solved, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim.actuators import ActuatorStep, actuator_step, first_order

DT_S = 0.005
BAND = 1e-12


@pytest.fixture(scope="module")
def vessel() -> hs.Vessel:
    return hs.reference_boat()


def _zero(vessel: hs.Vessel) -> tuple[dict[hs.Signal, float], dict[hs.Signal, float]]:
    p = vessel.parts
    angles = {s.angle: 0.0 for s in (p.flap_port, p.flap_stbd, p.rake, p.yaw)}
    return angles, {p.motor.speed: 0.0}


def _command(vessel: hs.Vessel, **values: float) -> hs.Command:
    base = hs.Command({c: 0.0 for c in vessel.controls()}, made_by={"simulator": "test"})
    by_name = {str(control): control for control in vessel.controls()}
    for name, value in values.items():
        base = base.with_(by_name[name], value)
    return base


# 1. The exact law


def test_servo_follows_the_exact_law_against_a_closed_form(vessel: hs.Vessel) -> None:
    rake = vessel.parts.rake
    target = 0.12
    command = _command(vessel, rake_cmd=target)
    angles, speeds = _zero(vessel)
    worst = 0.0
    for n in range(1, 41):
        step = actuator_step(vessel, command, angles, speeds, DT_S)
        angles, speeds = dict(step.angles), dict(step.speeds)
        closed = target * (1.0 - math.exp(-n * DT_S / rake.time_constant_s))
        worst = max(worst, abs(angles[rake.angle] - closed))
    print(f"largest error against the closed form: {worst:.3e}")
    assert worst < BAND
    # An Euler step is far from the exact law: the test can tell them apart.
    euler = target * (1.0 - (1.0 - DT_S / rake.time_constant_s) ** 40)
    closed = target * (1.0 - math.exp(-40 * DT_S / rake.time_constant_s))
    assert abs(euler - closed) > 1e-4


def test_the_rate_is_the_change_over_the_step() -> None:
    new, rate, limited = first_order(0.1, 0.3, 0.05, (-1.0, 1.0), 0.01)
    assert new == pytest.approx(0.3 + (0.1 - 0.3) * math.exp(-0.2), abs=1e-15)
    assert rate == (new - 0.1) / 0.01
    assert limited is False


def test_actuator_step_has_a_rate_by_servo_rate_handle(vessel: hs.Vessel) -> None:
    rake = vessel.parts.rake
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.1), angles, speeds, DT_S)
    assert isinstance(step, ActuatorStep)
    assert set(step.rates) == {s.rate for s in (vessel.parts.flap_port, vessel.parts.flap_stbd,
                                                 rake, vessel.parts.yaw)}
    assert step.rates[rake.rate] == (step.angles[rake.angle] - 0.0) / DT_S
    assert step.rates[vessel.parts.yaw.rate] == 0.0


# 2. The limits


def test_a_command_outside_the_limits_stops_at_the_limit_with_a_health_line(
    vessel: hs.Vessel,
) -> None:
    rake = vessel.parts.rake
    low, high = rake.limits_rad
    command = _command(vessel, rake_cmd=high + 0.1)
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, command, angles, speeds, DT_S)
    for _ in range(399):
        angles, speeds = dict(step.angles), dict(step.speeds)
        step = actuator_step(vessel, command, angles, speeds, DT_S)
    angles = dict(step.angles)
    assert angles[rake.angle] <= high
    assert angles[rake.angle] == pytest.approx(high, abs=1e-9)
    (line,) = step.health
    assert f"{high + 0.1:g}" in line and f"{low:g}" in line and f"{high:g}" in line
    assert "rake_cmd" in line


def test_a_command_inside_the_limits_has_no_line(vessel: hs.Vessel) -> None:
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.2, motor_cmd=50.0), angles, speeds, DT_S)
    assert step.health == ()


def test_the_limit_is_the_value_of_the_limit_not_a_clip_of_the_angle() -> None:
    new, _, limited = first_order(0.0, 5.0, 0.05, (-0.26, 0.26), 0.05)
    assert limited is True
    assert new == pytest.approx(0.26 * (1.0 - math.exp(-1.0)), abs=1e-15)


# 3. The command


def test_a_wrong_handle_is_an_unknown_key_that_names_it(vessel: hs.Vessel) -> None:
    command = _command(vessel)
    wrong = hs.Control("rake_cmdd", "rad")
    with pytest.raises(hs.UnknownKeys, match="rake_cmdd"):
        command[wrong]
    with pytest.raises(hs.UnknownKeys, match="rake_cmdd"):
        command.with_(wrong, 0.1)
    with pytest.raises(hs.UnknownKeys, match="rake_angle|rake.angle"):
        command[vessel.parts.rake.angle]  # type: ignore[index]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_value_that_is_not_finite_is_refused_with_the_handle(
    vessel: hs.Vessel, bad: float
) -> None:
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        _command(vessel).with_(vessel.parts.rake.command, bad)
    with pytest.raises(hs.InvalidDefinition, match="motor_cmd"):
        _command(vessel).with_(vessel.parts.motor.command, bad)


def test_an_angle_that_looks_like_degrees_is_refused_with_the_handle(vessel: hs.Vessel) -> None:
    with pytest.raises(hs.LooksLikeDegrees, match="rake_cmd"):
        _command(vessel).with_(vessel.parts.rake.command, 5.0)
    _command(vessel).with_(vessel.parts.motor.command, 80.0)  # a shaft has no degrees check


def test_a_value_that_is_not_a_number_is_refused(vessel: hs.Vessel) -> None:
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        _command(vessel).with_(vessel.parts.rake.command, "0.1")  # type: ignore[arg-type]


def test_with_returns_a_new_record_and_leaves_the_old_one(vessel: hs.Vessel) -> None:
    old = _command(vessel, rake_cmd=0.1)
    new = old.with_(vessel.parts.rake.command, -0.05)
    assert new is not old
    assert old[vessel.parts.rake.command] == 0.1
    assert new[vessel.parts.rake.command] == -0.05
    assert new[vessel.parts.yaw.command] == old[vessel.parts.yaw.command]
    assert isinstance(old.values, MappingProxyType)
    with pytest.raises(TypeError):
        old.values[vessel.parts.rake.command] = 1.0  # type: ignore[index]
    with pytest.raises(AttributeError):
        old.values = {}  # type: ignore[misc]


def test_a_command_with_a_wrong_value_in_its_mapping_is_refused(vessel: hs.Vessel) -> None:
    with pytest.raises(hs.LooksLikeDegrees, match="rake_cmd"):
        hs.Command({vessel.parts.rake.command: 20.0}, made_by={"simulator": "test"})


# 4. The shaft


def test_a_shaft_follows_the_same_law_with_its_limits(vessel: hs.Vessel) -> None:
    motor = vessel.parts.motor
    low, high = motor.limits_revps
    target = 60.0
    command = _command(vessel, motor_cmd=target)
    angles, speeds = _zero(vessel)
    worst = 0.0
    step = actuator_step(vessel, command, angles, speeds, DT_S)
    for n in range(1, 61):
        if n > 1:
            angles, speeds = dict(step.angles), dict(step.speeds)
            step = actuator_step(vessel, command, angles, speeds, DT_S)
        closed = target * (1.0 - math.exp(-n * DT_S / motor.time_constant_s))
        worst = max(worst, abs(step.speeds[motor.speed] - closed))
    angles, speeds = dict(step.angles), dict(step.speeds)
    assert worst < BAND * 100  # a speed of 60 rev/s: the same relative band
    assert step.health == ()
    over = actuator_step(vessel, _command(vessel, motor_cmd=high + 20.0), angles, speeds, DT_S)
    (line,) = over.health
    assert "motor_cmd" in line and f"{high:g}" in line and f"{low:g}" in line
    start = speeds[motor.speed]
    expected = high + (start - high) * math.exp(-DT_S / motor.time_constant_s)
    assert abs(over.speeds[motor.speed] - expected) < BAND * 100
    under = actuator_step(vessel, _command(vessel, motor_cmd=-5.0), angles, speeds, DT_S)
    assert len(under.health) == 1


# 5. Simulator.command



@pytest.fixture(scope="module")
def boat() -> Craft:
    return boat_craft()


@pytest.fixture(scope="module")
def minipoc() -> Craft:
    return minipoc_craft()


@pytest.fixture(scope="module")
def boat_solved(boat: Craft) -> Solved:
    return _solve(boat)


@pytest.fixture(scope="module")
def minipoc_solved(minipoc: Craft) -> Solved:
    return _solve(minipoc)


def _check_complete(craft: Craft, solved: Solved) -> hs.Command:
    command = craft.sim.command(solved.trim)
    controls = craft.vessel.controls()
    assert set(command.values) == set(controls)
    for name in craft.vessel.part_names():
        part = craft.vessel.part(name)
        if isinstance(part, hs.Servo):
            assert command[part.command] == solved.trim.angles[part.angle]
    for control in controls:
        assert math.isfinite(command[control])
    return command


@pytest.mark.gpu
def test_the_boat_command_is_complete(boat: Craft, boat_solved: Solved) -> None:
    command = _check_complete(boat, boat_solved)
    print({str(c): command[c] for c in boat.vessel.controls()})
    assert command[boat.vessel.parts.motor.command] == 0.0
    assert command[boat.rake] == boat_solved.trim[boat.rake]
    assert command.made_by == boat_solved.trim.made_by


@pytest.mark.gpu
def test_the_minipoc_command_has_the_value_of_each_tie_target(
    minipoc: Craft, minipoc_solved: Solved
) -> None:
    command = _check_complete(minipoc, minipoc_solved)
    print({str(c): command[c] for c in minipoc.vessel.controls()})
    for tied, target in minipoc.ties.items():
        assert command[tied] == command[target]
    p = minipoc.vessel.parts
    assert command[p.rake_stbd.command] == command[p.rake_port.command] != 0.0


@pytest.mark.gpu
def test_a_pinned_shaft_gives_its_pinned_value(boat: Craft) -> None:
    pins = {**boat.pins, boat.vessel.parts.motor.command: 30.0}
    trim = boat.sim.trim_problem(motion=hs.STRAIGHT, ties=boat.ties).solve(pins)
    command = boat.sim.command(trim)
    assert command[boat.vessel.parts.motor.command] == 30.0


@pytest.mark.gpu
def test_a_trim_of_another_simulator_is_refused(
    boat: Craft, minipoc_solved: Solved
) -> None:
    with pytest.raises(hs.InvalidDefinition, match="simulator"):
        boat.sim.command(minipoc_solved.trim)


@pytest.mark.gpu
def test_the_command_of_a_trim_is_a_valid_input_for_with(
    boat: Craft, boat_solved: Solved
) -> None:
    command = boat.sim.command(boat_solved.trim)
    new = command.with_(boat.rake, -0.012)
    assert new[boat.rake] == -0.012
    assert command[boat.rake] == boat_solved.trim[boat.rake]
    assert np.isfinite(list(new.values.values())).all()
