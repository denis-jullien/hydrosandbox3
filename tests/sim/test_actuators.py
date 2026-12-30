"""The actuators and the command (design 19.34, "The servo and the shaft"; design 7.2).

Tests 1 to 4 need no GPU. Test 5 (`Simulator.command`) runs a trim on the GPU, shared by the
module.
"""

import math
from types import MappingProxyType
from typing import Any

import numpy as np
import pytest
from k0 import with_actuator
from trim_craft import Solved, TrimSetup, boat_craft, minipoc_craft
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.sim.actuators import (
    COMMAND_LIMITED_KIND,
    ActuatorStep,
    actuator_step,
    first_order,
)
from hydrosandbox.sim.simulator import STATE_IDS

DT_S = 0.005
BAND = 1e-12


def _texts(step: ActuatorStep) -> tuple[str, ...]:
    """The texts of the health lines of an actuator step."""
    return tuple(line.text for line in step.health_lines)


@pytest.fixture(scope="module")
def vessel() -> hs.Craft:
    return hs.reference_boat()


def _zero(vessel: hs.Craft) -> tuple[dict[hs.Signal, float], dict[hs.Signal, float]]:
    angles = {s.angle: 0.0 for s in (vessel.thing("flap_port", hs.Flap), vessel.thing("flap_stbd", hs.Flap), vessel.thing("rake", hs.Joint), vessel.thing("yaw", hs.Joint))}
    return angles, {vessel.part("prop", hs.Propeller).speed: 0.0}


def _tau(vessel: hs.Craft, name: str) -> float:
    """The time constant of the actuator `name`."""
    return next(a.time_constant_s for a in vessel.actuators if a.name == name)


MADE_BY: dict[str, str] = dict.fromkeys(STATE_IDS, "test")
"""The ids of a command with no simulator (ruling Y2 of stage 4: `STATE_IDS`, no simulator
id). `actuator_step` does not read them."""


def _command(vessel: hs.Craft, **values: float) -> hs.Command:
    base = hs.Command({c: 0.0 for c in vessel.controls()}, made_by=MADE_BY)
    by_name = {str(control): control for control in vessel.controls()}
    for name, value in values.items():
        base = base.with_(by_name[name], value)
    return base


# 1. The exact law


def test_servo_follows_the_exact_law_against_a_closed_form(vessel: hs.Craft) -> None:
    rake = vessel.thing("rake", hs.Joint)
    target = 0.12
    command = _command(vessel, rake_cmd=target)
    angles, speeds = _zero(vessel)
    worst = 0.0
    for n in range(1, 41):
        step = actuator_step(vessel, command, angles, speeds, DT_S)
        angles, speeds = dict(step.angles), dict(step.speeds)
        closed = target * (1.0 - math.exp(-n * DT_S / _tau(vessel, "rake")))
        worst = max(worst, abs(angles[rake.angle] - closed))
    print(f"largest error against the closed form: {worst:.3e}")
    assert worst < BAND
    # An Euler step is far from the exact law: the test can tell them apart.
    euler = target * (1.0 - (1.0 - DT_S / _tau(vessel, "rake")) ** 40)
    closed = target * (1.0 - math.exp(-40 * DT_S / _tau(vessel, "rake")))
    assert abs(euler - closed) > 1e-4


def test_the_rate_is_the_change_over_the_step() -> None:
    new, rate, limited = first_order(0.1, 0.3, 0.05, (-1.0, 1.0), 0.01)
    assert new == pytest.approx(0.3 + (0.1 - 0.3) * math.exp(-0.2), abs=1e-15)
    assert rate == (new - 0.1) / 0.01
    assert limited is False


def test_actuator_step_has_a_rate_by_rate_handle(vessel: hs.Craft) -> None:
    rake = vessel.thing("rake", hs.Joint)
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.1), angles, speeds, DT_S)
    assert isinstance(step, ActuatorStep)
    assert set(step.rates) == {s.rate for s in (vessel.thing("flap_port", hs.Flap), vessel.thing("flap_stbd", hs.Flap),
                                                 rake, vessel.thing("yaw", hs.Joint))}
    assert step.rates[rake.rate] == (step.angles[rake.angle] - 0.0) / DT_S
    assert step.rates[vessel.thing("yaw", hs.Joint).rate] == 0.0


# 2. The limits


def test_a_command_outside_the_limits_stops_at_the_limit_with_a_health_line(
    vessel: hs.Craft,
) -> None:
    rake = vessel.thing("rake", hs.Joint)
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
    text = (f"the command rake_cmd is {high + 0.1:g} rad, outside its limits ({low:g}, "
            f"{high:g}) rad; it is limited")
    assert _texts(step) == (text,)
    (record,) = step.health_lines
    assert record.kind == COMMAND_LIMITED_KIND and record.subject == ("rake_cmd",)
    assert record.origin == "run" and record.number == pytest.approx(0.1, abs=1e-15)


def test_a_command_inside_the_limits_has_no_line(vessel: hs.Craft) -> None:
    angles, speeds = _zero(vessel)
    step = actuator_step(vessel, _command(vessel, rake_cmd=0.2, prop_cmd=50.0), angles, speeds, DT_S)
    assert step.health_lines == ()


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
        command[vessel.thing("rake", hs.Joint).angle]  # type: ignore[index]


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_value_that_is_not_finite_is_kept_by_the_record(vessel: hs.Craft, bad: float) -> None:
    # Ruling B10 (design 19.34, "A fault"): the record keeps the value; `advance` gives the health
    # line and makes no step (`tests/sim/test_advance.py`).
    rake = _command(vessel).with_(vessel.thing("rake", hs.Joint).command, bad)[vessel.thing("rake", hs.Joint).command]
    prop = vessel.part("prop", hs.Propeller)
    speed = _command(vessel).with_(prop.command, bad)[prop.command]
    for value in (rake, speed):
        assert (math.isnan(value) and math.isnan(bad)) or value == bad


def test_a_large_servo_command_is_kept_and_the_step_limits_it(vessel: hs.Craft) -> None:
    # Ruling B10 (design 19.34, "The servo and the shaft"): a command of any size is limited by
    # the step with a health line that gives its value; the record does not check degrees.
    rake = vessel.thing("rake", hs.Joint)
    low, high = rake.limits_rad
    for value in (5.0, 100.0, -100.0):
        command = _command(vessel).with_(rake.command, value)
        assert command[rake.command] == value
        angles, speeds = _zero(vessel)
        step = actuator_step(vessel, command, angles, speeds, DT_S)
        limit = high if value > 0.0 else low
        assert step.angles[rake.angle] == pytest.approx(
            limit * (1.0 - math.exp(-DT_S / _tau(vessel, "rake"))), abs=1e-15
        )
        (line,) = _texts(step)
        assert "rake_cmd" in line and f"{value:g}" in line and f"{high:g}" in line


@pytest.mark.parametrize("bad", ["0.1", True, None])
def test_a_value_that_is_not_a_number_is_refused(vessel: hs.Craft, bad: object) -> None:
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        _command(vessel).with_(vessel.thing("rake", hs.Joint).command, bad)  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="rake_cmd"):
        values: dict[hs.Control, Any] = {vessel.thing("rake", hs.Joint).command: bad}
        hs.Command(values, made_by=MADE_BY)


def test_with_returns_a_new_record_and_leaves_the_old_one(vessel: hs.Craft) -> None:
    old = _command(vessel, rake_cmd=0.1)
    new = old.with_(vessel.thing("rake", hs.Joint).command, -0.05)
    assert new is not old
    assert old[vessel.thing("rake", hs.Joint).command] == 0.1
    assert new[vessel.thing("rake", hs.Joint).command] == -0.05
    assert new[vessel.thing("yaw", hs.Joint).command] == old[vessel.thing("yaw", hs.Joint).command]
    assert isinstance(old.values, MappingProxyType)
    with pytest.raises(TypeError):
        old.values[vessel.thing("rake", hs.Joint).command] = 1.0  # type: ignore[index]
    with pytest.raises(AttributeError):
        old.values = {}  # type: ignore[misc]


# 4. The propeller


def test_a_propeller_follows_the_same_law_with_its_limits(vessel: hs.Craft) -> None:
    motor = vessel.part("prop", hs.Propeller)
    low, high = motor.limits_revps
    target = 60.0
    command = _command(vessel, prop_cmd=target)
    angles, speeds = _zero(vessel)
    worst = 0.0
    step = actuator_step(vessel, command, angles, speeds, DT_S)
    for n in range(1, 61):
        if n > 1:
            angles, speeds = dict(step.angles), dict(step.speeds)
            step = actuator_step(vessel, command, angles, speeds, DT_S)
        closed = target * (1.0 - math.exp(-n * DT_S / _tau(vessel, "prop")))
        worst = max(worst, abs(step.speeds[motor.speed] - closed))
    angles, speeds = dict(step.angles), dict(step.speeds)
    assert worst < BAND * 100  # a speed of 60 rev/s: the same relative band
    assert step.health_lines == ()
    over = actuator_step(vessel, _command(vessel, prop_cmd=high + 20.0), angles, speeds, DT_S)
    text = (f"the command prop_cmd is {high + 20.0:g} rev/s, outside its limits ({low:g}, "
            f"{high:g}) rev/s; it is limited")
    assert _texts(over) == (text,)
    start = speeds[motor.speed]
    expected = high + (start - high) * math.exp(-DT_S / _tau(vessel, "prop"))
    assert abs(over.speeds[motor.speed] - expected) < BAND * 100
    under = actuator_step(vessel, _command(vessel, prop_cmd=-5.0), angles, speeds, DT_S)
    assert [(line.kind, line.subject) for line in under.health_lines] == [
        (COMMAND_LIMITED_KIND, ("prop_cmd",))]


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
    controls = craft.craft.controls()
    assert set(command.values) == set(controls)
    for thing in craft.craft.things():
        if not isinstance(thing, hs.Propeller):
            assert command[thing.command] == solved.trim.angles[thing.angle]
    for control in controls:
        assert math.isfinite(command[control])
    return command


@pytest.mark.gpu
def test_the_boat_command_is_complete(boat: TrimSetup, boat_solved: Solved) -> None:
    command = _check_complete(boat, boat_solved)
    print({str(c): command[c] for c in boat.craft.controls()})
    assert command[boat.craft.part("prop", hs.Propeller).command] == 0.0
    assert command[boat.rake] == boat_solved.trim[boat.rake]
    # Ruling Y2 of stage 4: the ids of the trim and the actuation id.
    assert command.made_by == {**boat_solved.trim.made_by,
                               "actuation": boat.craft.ids.actuation}


@pytest.mark.gpu
def test_the_minipoc_command_has_the_value_of_each_tie_target(
    minipoc: TrimSetup, minipoc_solved: Solved
) -> None:
    command = _check_complete(minipoc, minipoc_solved)
    print({str(c): command[c] for c in minipoc.craft.controls()})
    for tied, target in minipoc.ties.items():
        assert command[tied] == command[target]
    assert command[minipoc.craft.thing("rake_stbd", hs.Joint).command] == command[minipoc.craft.thing("rake_port", hs.Joint).command] != 0.0


@pytest.mark.gpu
def test_a_pinned_shaft_gives_its_pinned_value(boat: TrimSetup) -> None:
    pins = {**boat.pins, boat.craft.part("prop", hs.Propeller).command: 30.0}
    trim = boat.sim.trim_problem(motion=hs.STRAIGHT, ties=boat.ties).solve(pins)
    command = boat.sim.command(trim)
    assert command[boat.craft.part("prop", hs.Propeller).command] == 30.0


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


# 6. The rate limit


def _marched(value: float, command: float, tau: float, rate: float, dt: float) -> float:
    """`x' = clip((c - x) / tau, -rate, rate)` by 200000 small steps."""
    small = dt / 200000
    for _ in range(200000):
        value += small * min(max((command - value) / tau, -rate), rate)
    return value


@pytest.mark.parametrize(("value", "command"), [
    (0.0, 90.0),  # the full step is on the ramp
    (90.0, 0.0),  # the same, down
    (79.8, 90.0),  # the ramp ends inside the step
    (85.0, 90.0),  # no ramp
])
def test_the_rate_limit_is_the_exact_answer_of_the_limited_lag(value: float, command: float) -> None:
    new, rate, limited = first_order(value, command, 0.1, (0.0, 90.0), 0.005, 100.0)
    assert new == pytest.approx(_marched(value, command, 0.1, 100.0, 0.005), abs=2e-6)
    assert rate == (new - value) / 0.005 and abs(rate) <= 100.0 * (1 + 1e-9)
    assert limited is False  # the limit of the rate is a law, not a limit of the command


def test_the_answer_with_a_rate_limit_does_not_depend_on_the_step() -> None:
    one, _, _ = first_order(0.0, 30.0, 0.1, (0.0, 90.0), 0.4, 100.0)
    many = 0.0
    for _ in range(80):
        many, _, _ = first_order(many, 30.0, 0.1, (0.0, 90.0), 0.005, 100.0)
    assert many == pytest.approx(one, abs=1e-9)


def test_actuator_step_uses_the_rate_limit_of_the_actuator(vessel: hs.Craft) -> None:
    prop = vessel.part("prop", hs.Propeller)
    slow = with_actuator(vessel, "prop", rate_limit=20.0)
    angles, speeds = _zero(slow)
    step = actuator_step(slow, _command(slow, prop_cmd=80.0), angles, speeds, DT_S)
    assert step.speeds[prop.speed] == pytest.approx(20.0 * DT_S)
    assert step.health_lines == ()


@pytest.mark.parametrize("bad", [0.0, -1.0, math.inf, math.nan])
def test_a_rate_limit_that_is_not_positive_is_refused(vessel: hs.Craft, bad: float) -> None:
    with pytest.raises(hs.InvalidDefinition, match="rate_limit"):
        hs.FirstOrder("motor", vessel.part("prop", hs.Propeller), 0.1, rate_limit=bad)
