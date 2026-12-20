"""The command gate of the plant (`hydrosandbox.plant.gate`; ROS node design 5.1, "Command gate").

A real `Command` comes from the frozen typed MiniPOC and one trim of it, built one time.
"""

import dataclasses
import math

import pytest
from trim_craft import minipoc_craft, solve

import hydrosandbox as hs
from hydrosandbox.plant.gate import CommandMessage, Refusal, checked

pytestmark = pytest.mark.gpu

EPOCH = 3
TIMEOUT_S = 0.5


@pytest.fixture(scope="module")
def base() -> hs.Command:
    setup = minipoc_craft()
    return setup.sim.command(solve(setup).trim)


def _names(base: hs.Command) -> tuple[str, ...]:
    return tuple(control.name for control in base.values)


def _message(base: hs.Command, **fields: object) -> CommandMessage:
    names = _names(base)
    data: dict[str, object] = {
        "stamp_s": 10.0, "epoch": EPOCH, "answers_step": -1,
        "names": names, "values": tuple(0.01 * (i + 1) for i in range(len(names))),
    }
    data.update(fields)
    return CommandMessage(**data)  # type: ignore[arg-type]


def _gate(base: hs.Command, message: CommandMessage, **fields: object):
    args: dict[str, object] = {"epoch": EPOCH, "now_s": 10.1,
                               "timeout_s": TIMEOUT_S, "base": base}
    args.update(fields)
    return checked(message, **args)  # type: ignore[arg-type]


def test_a_valid_command_gives_each_value(base):
    message = _message(base)
    got = _gate(base, message)
    assert isinstance(got, hs.Command)
    for name, value in zip(message.names, message.values, strict=True):
        assert got[hs.Control(name)] == value
    assert got.made_by == base.made_by


def test_a_value_outside_a_limit_is_accepted(base):
    names = _names(base)
    message = _message(base, values=(1e6,) * len(names))
    got = _gate(base, message)
    assert isinstance(got, hs.Command)
    assert all(got[hs.Control(name)] == 1e6 for name in names)


def test_the_order_of_names_in_the_message_does_not_matter(base):
    message = _message(base)
    reversed_message = _message(base, names=message.names[::-1], values=message.values[::-1])
    got, want = _gate(base, reversed_message), _gate(base, message)
    assert isinstance(got, hs.Command)
    assert isinstance(want, hs.Command)
    assert got.values == want.values


def test_a_command_of_the_old_epoch_after_a_reset_is_refused(base):
    # a reset makes the epoch larger; a late command of the old run has the old epoch
    assert _gate(base, _message(base, epoch=EPOCH - 1)) is Refusal.OLD_EPOCH
    assert _gate(base, _message(base, epoch=EPOCH + 1)) is Refusal.OLD_EPOCH


def test_the_command_message_has_no_sequence():
    # command order design (2026-12-20): a controller keeps no number between two commands
    assert [f.name for f in dataclasses.fields(CommandMessage)] == [
        "stamp_s", "epoch", "answers_step", "names", "values"]


def test_the_refusals_are_epoch_names_finite_age():
    assert [r.name for r in Refusal] == ["OLD_EPOCH", "NAMES", "NOT_FINITE", "TOO_OLD"]


def test_the_same_command_two_times_is_accepted_two_times(base):
    message = _message(base)
    first, second = _gate(base, message), _gate(base, message)
    assert isinstance(first, hs.Command) and isinstance(second, hs.Command)
    assert first.values == second.values


def test_names_that_are_not_the_controls_are_refused(base):
    names = _names(base)
    values = _message(base).values
    for wrong in (names[:-1], (*names, "extra"), (*names[:-1], names[0]),
                  (*names[:-1], "not_a_control")):
        message = _message(base, names=wrong, values=values[: len(wrong)] if len(wrong) <= len(values)
                           else (*values, 0.0))
        assert _gate(base, message) is Refusal.NAMES


def test_a_length_of_values_that_differs_from_the_names_is_refused(base):
    message = _message(base, values=_message(base).values[:-1])
    assert _gate(base, message) is Refusal.NAMES


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_a_value_that_is_not_finite_is_refused(base, bad):
    values = list(_message(base).values)
    values[0] = bad
    assert _gate(base, _message(base, values=tuple(values))) is Refusal.NOT_FINITE


def test_a_command_older_than_the_timeout_is_refused(base):
    assert _gate(base, _message(base, stamp_s=10.0), now_s=10.0 + TIMEOUT_S + 1e-3) is Refusal.TOO_OLD
    assert isinstance(_gate(base, _message(base, stamp_s=10.0), now_s=10.0 + TIMEOUT_S), hs.Command)


def test_the_first_refusal_in_the_order_of_the_enum_wins(base):
    values = list(_message(base).values)
    values[0] = math.nan
    bad = _message(base, epoch=EPOCH - 1, names=("x",), values=tuple(values),
                   stamp_s=0.0)
    assert _gate(base, bad) is Refusal.OLD_EPOCH
    assert _gate(base, _message(base, names=("x",), stamp_s=0.0)) is Refusal.NAMES
    assert _gate(base, _message(base, values=tuple(values), stamp_s=0.0)) is Refusal.NOT_FINITE
