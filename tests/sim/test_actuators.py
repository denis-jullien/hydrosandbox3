"""The servo, the shaft and the command (design 19.34, "The servo and the shaft").

Tests 1 to 4 need no GPU. Test 5 (`Simulator.command`) runs a trim on the GPU, shared by the
module.
"""

import math
from types import MappingProxyType
from typing import Any

import numpy as np
import pytest
from trim_craft import Solved, TrimSetup, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim.actuators import ActuatorStep, actuator_step, first_order

DT_S = 0.005
BAND = 1e-12


@pytest.fixture(scope="module")
def vessel() -> hs.Craft:
    return hs.reference_boat()


def _zero(vessel: hs.Craft) -> tuple[dict[hs.Signal, float], dict[hs.Signal, float]]:
    angles = {s.angle: 0.0 for s in (vessel.part("flap_port", hs.Servo), vessel.part("flap_stbd", hs.Servo), vessel.part("rake", hs.Servo), vessel.part("yaw", hs.Servo))}
    return angles, {vessel.part("motor", hs.Shaft).speed: 0.0}


def _command(vessel: hs.Craft, **values: float) -> hs.Command:
    base = hs.Command({c: 0.0 for c in vessel.controls()}, made_by={"simulator": "test"})
    by_name = {str(control): control for control in vessel.controls()}
    for name, value in values.items():
        base = base.with_(by_name[name], value)
    return base


# 1. The exact law


def test_servo_follows_the_exact_law_against_a_closed_form(vessel: hs.Craft) -> None:
    rake = vessel.part("rake", hs.Servo)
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


def test_actuator_step_has_a_rate_by_servo_rate_handle(vessel: hs.Craft) -> None:
    rake = vessel.part("rake", hs.Servo)
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.1), angles, speeds, DT_S)
    assert isinstance(step, ActuatorStep)
    assert set(step.rates) == {s.rate for s in (vessel.part("flap_port", hs.Servo), vessel.part("flap_stbd", hs.Servo),
                                                 rake, vessel.part("yaw", hs.Servo))}
    assert step.rates[rake.rate] == (step.angles[rake.angle] - 0.0) / DT_S
    assert step.rates[vessel.part("yaw", hs.Servo).rate] == 0.0


# 2. The limits


def test_a_command_outside_the_limits_stops_at_the_limit_with_a_health_line(
    vessel: hs.Craft,
) -> None:
    rake = vessel.part("rake", hs.Servo)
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


def test_a_command_inside_the_limits_has_no_line(vessel: hs.Craft) -> None:
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.2, motor_cmd=50.0), angles, speeds, DT_S)
    assert step.health == ()


def test_the_limit_is_the_value_of_the_limit_not_a_clip_of_the_angle() -> None:
    new, _, limited = first_order(0.0, 5.0, 0.05, (-0.26, 0.26), 0.05)
    assert limited is True
    assert new == pytest.approx(0.26 * (1.0 - math.exp(-1.0)), abs=1e-15)


# 3. The command


def test_a_wrong_handle_is_an_unknown_key_that_names_it(vessel: hs.Craft) -> None:
    command = _command(vessel)
    wrong = hs.Control("rake_cmdd", "rad")
    with pytest.raises(hs.UnknownKeys, match="rake_cmdd"):
        command[wrong]
    with pytest.raises(hs.UnknownKeys, match="rake_cmdd"):
        command.with_(wrong, 0.1)
    with pytest.raises(hs.UnknownKeys, match="rake_angle|rake.angle"):
        command[vessel.part("rake", hs.Servo).angle]  # type: ignore[index]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_value_that_is_not_finite_is_kept_by_the_record(vessel: hs.Craft, bad: float) -> None:
    # Ruling B10 (design 19.34, "A fault"): the record keeps the value; `advance` gives the health
    # line and makes no step (`tests/sim/test_advance.py`).
    rake = _command(vessel).with_(vessel.part("rake", hs.Servo).command, bad)[vessel.part("rake", hs.Servo).command]
    motor = _command(vessel).with_(vessel.part("motor", hs.Shaft).command, bad)[vessel.part("motor", hs.Shaft).command]
    for value in (rake, motor):
        assert (math.isnan(value) and math.isnan(bad)) or value == bad


def test_a_large_servo_command_is_kept_and_the_step_limits_it(vessel: hs.Craft) -> None:
    # Ruling B10 (design 19.34, "The servo and the shaft"): a command of any size is limited by
    # the step with a health line that gives its value; the record does not check degrees.
    rake = vessel.part("rake", hs.Servo)
    low, high = rake.limits_rad
    for value in (5.0, 100.0, -100.0):
        command = _command(vessel).with_(rake.command, value)
        assert command[rake.command] == value
        angles, speeds = _zero(vessel)
        step = actuator_step(vessel, command, angles, speeds, DT_S)
        limit = high if value > 0.0 else low
        assert step.angles[rake.angle] == pytest.approx(
            limit * (1.0 - math.exp(-DT_S / rake.time_constant_s)), abs=1e-15
        )
        (line,) = step.health
        assert "rake_cmd" in line and f"{value:g}" in line and f"{high:g}" in line


@pytest.mark.parametrize("bad", ["0.1", True, None])
def test_a_value_that_is_not_a_number_is_refused(vessel: hs.Craft, bad: object) -> None:
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        _command(vessel).with_(vessel.part("rake", hs.Servo).command, bad)  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        values: dict[hs.Control, Any] = {vessel.part("rake", hs.Servo).command: bad}
        hs.Command(values, made_by={"simulator": "test"})


def test_with_returns_a_new_record_and_leaves_the_old_one(vessel: hs.Craft) -> None:
    old = _command(vessel, rake_cmd=0.1)
    new = old.with_(vessel.part("rake", hs.Servo).command, -0.05)
    assert new is not old
    assert old[vessel.part("rake", hs.Servo).command] == 0.1
    assert new[vessel.part("rake", hs.Servo).command] == -0.05
    assert new[vessel.part("yaw", hs.Servo).command] == old[vessel.part("yaw", hs.Servo).command]
    assert isinstance(old.values, MappingProxyType)
    with pytest.raises(TypeError):
        old.values[vessel.part("rake", hs.Servo).command] = 1.0  # type: ignore[index]
    with pytest.raises(AttributeError):
        old.values = {}  # type: ignore[misc]


# 4. The shaft


def test_a_shaft_follows_the_same_law_with_its_limits(vessel: hs.Craft) -> None:
    motor = vessel.part("motor", hs.Shaft)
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


def _check_complete(craft: TrimSetup, solved: Solved) -> hs.Command:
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
def test_the_boat_command_is_complete(boat: TrimSetup, boat_solved: Solved) -> None:
    command = _check_complete(boat, boat_solved)
    print({str(c): command[c] for c in boat.vessel.controls()})
    assert command[boat.vessel.part("motor", hs.Shaft).command] == 0.0
    assert command[boat.rake] == boat_solved.trim[boat.rake]
    assert command.made_by == boat_solved.trim.made_by


@pytest.mark.gpu
def test_the_minipoc_command_has_the_value_of_each_tie_target(
    minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    command = _check_complete(minipoc, minipoc_solved)
    print({str(c): command[c] for c in minipoc.vessel.controls()})
    for tied, target in minipoc.ties.items():
        assert command[tied] == command[target]
    assert command[minipoc.vessel.part("rake_stbd", hs.Servo).command] == command[minipoc.vessel.part("rake_port", hs.Servo).command] != 0.0


@pytest.mark.gpu
def test_a_pinned_shaft_gives_its_pinned_value(boat: TrimSetup) -> None:
    pins = {**boat.pins, boat.vessel.part("motor", hs.Shaft).command: 30.0}
    trim = boat.sim.trim_problem(motion=hs.STRAIGHT, ties=boat.ties).solve(pins)
    command = boat.sim.command(trim)
    assert command[boat.vessel.part("motor", hs.Shaft).command] == 30.0


@pytest.mark.gpu
def test_a_trim_of_another_simulator_is_refused(
    boat: TrimSetup, minipoc_solved: Solved
) -> None:
    with pytest.raises(hs.InvalidDefinition, match="simulator"):
        boat.sim.command(minipoc_solved.trim)


@pytest.mark.gpu
def test_the_command_of_a_trim_is_a_valid_input_for_with(
    boat: TrimSetup, boat_solved: Solved
) -> None:
    command = boat.sim.command(boat_solved.trim)
    new = command.with_(boat.rake, -0.012)
    assert new[boat.rake] == -0.012
    assert command[boat.rake] == boat_solved.trim[boat.rake]
    assert np.isfinite(list(new.values.values())).all()
