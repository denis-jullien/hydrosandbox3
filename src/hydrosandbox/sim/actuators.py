"""The actuators and the command over one step (design 19.34, the section on the old servo and
shaft objects; design 7.2).

A first-order actuator (`hs.FirstOrder`): over a step the value goes from `value` to
`c + (value - c) exp(-dt / tau)`, with `c` the command clipped (ruling T6): to the limits of the
actuator when it has some, else to the travel of the thing. This is the exact answer of a
first-order lag to a command held over the step. The design gives no source for it. A thing
with no actuator takes the clipped command at once (design 7.2): its value at the end of the
step is `c`, and its rate is `(c - value) / dt`, the expression of the first-order rate. The
state is not clipped.

With a `rate_limit` `r` the rate is `clip((c - x) / tau, -r, r)`: the value moves at `r` until the
distance to `c` is `r tau`, then the lag above acts. `first_order` gives the exact answer for a
command held over the step. It is the law of the speed loop of a motor drive with a ramp. The
design gives no source for it. The limit gives no health line.

- `first_order`: one first-order actuator on one thing over one step.
- `at_once`: one thing with no actuator over one step.
- `Command`: the command of every control of a craft (exported as `hs.Command`).
- `actuator_step`: all things of a craft over one step, by its command map. `advance` calls it
  first in each step (`hydrosandbox.sim.advance`).

A command outside the limits is not an error, at any size. It is limited, and the step has a
health line with its value (section 6, rule 13; `COMMAND_LIMITED_KIND`). A command value that is
not finite is not an error of the record either: `advance` gives a health line and makes no step
(design 19.34, "A fault"). The record does not check degrees: the travel of a joint or a flap is
below 1.6 rad by the check of its definition, so a command in degrees is outside the limits and
gets the line with its value (ruling B10 of the run).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from hydrosandbox._checks import is_real
from hydrosandbox.definition.craft import Craft, command_map_of, laws_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import InvalidDefinition, UnknownKeys
from hydrosandbox.handles import Control, Signal
from hydrosandbox.health import HealthLine, Kind, worst_lines

SPEED_UNIT = "rev/s"

COMMAND_LIMITED_KIND = Kind("command_limited")
"""The kind of the line of a command outside the limits of a thing that it drives. Its subject:
the command (its handle as text). Its number: the distance of the command past the limit that it
passes, in rad or rev/s."""


def first_order(
    value: float, command: float, time_constant_s: float, limits: tuple[float, float], dt_s: float,
    rate_limit: float | None = None,
) -> tuple[float, float, bool]:
    """One actuator over one step: `(new value, rate, limited)`.

    The command is limited to `limits`. The new value is `c + (value - c) exp(-dt_s / tau)` with
    `c` the limited command. The rate is `(new - value) / dt_s`. `limited` is True when the
    command was outside the limits. `rate_limit`: the largest rate, or None (module
    docstring)."""
    low, high = limits
    held = min(max(command, low), high)
    left = dt_s
    start = value
    if rate_limit is not None:
        gap = held - value
        ramp = min(max((abs(gap) - rate_limit * time_constant_s) / rate_limit, 0.0), dt_s)
        start = value + math.copysign(rate_limit * ramp, gap)
        left = dt_s - ramp
    new = held + (start - held) * math.exp(-left / time_constant_s)
    return new, (new - value) / dt_s, held != command


def at_once(
    value: float, command: float, limits: tuple[float, float], dt_s: float
) -> tuple[float, float, bool]:
    """One thing with no actuator over one step: `(new value, rate, limited)`. The new value is
    the command limited to `limits`; the rate is `(new - value) / dt_s`."""
    low, high = limits
    held = min(max(command, low), high)
    return held, (held - value) / dt_s, held != command


def _text(handles: Any) -> str:
    return ", ".join(str(handle) for handle in handles)


@dataclass(frozen=True)
class Command:
    """The command of a craft: a value for each control, a command of an angle in rad and a
    command of a speed in rev/s (design 19.34, "The interface").

    - `command[control]`: the value of a control. A handle that is not a control of the craft:
      `UnknownKeys`.
    - `command.with_(control, value)`: a new record with the value changed. The old record does
      not change. The handle and the type of the value are checked at once: a handle that is
      not a control of the craft is `UnknownKeys`; a value that is not a real number (a text, a
      bool, None) is `InvalidDefinition`. The error names the handle. Any real number is kept:
      a value outside the limits (of any size) and a value that is not finite (nan, inf) are
      not errors of the record (see below).
    - `values`: the read-only mapping of the controls to the values.
    - `made_by`: the ids of what the command is for (`Simulator.command`): a read-only mapping,
      the ids of a trim and the actuation id (`simulator.STATE_IDS`). The step of the flight
      uses it to refuse a command of a simulator with other ids (also another time constant).

    A command is complete: `Simulator.command(trim)` gives a record with all controls. A command
    outside the limits of its actuator is valid; the step limits it and writes a health line
    with its value. A command value that is not finite gives a health line in `advance` and no
    step; the state does not change (design 19.34, "A fault"). The record is not hashable (it
    holds mappings).
    """

    values: Mapping[Control, float]
    made_by: Mapping[str, str]

    def __post_init__(self) -> None:
        checked = {control: _checked(control, value) for control, value in self.values.items()}
        object.__setattr__(self, "values", MappingProxyType(checked))
        object.__setattr__(self, "made_by", MappingProxyType(dict(self.made_by)))

    def __getitem__(self, control: Control) -> float:
        if control not in self.values:
            raise _unknown(control, self.values)
        return self.values[control]

    def with_(self, control: Control, value: float) -> Command:
        """A new `Command` with `control` set to `value`."""
        if control not in self.values:
            raise _unknown(control, self.values)
        return Command({**self.values, control: value}, self.made_by)


def _unknown(handle: object, known: Mapping[Control, float]) -> UnknownKeys:
    return UnknownKeys(
        f"command: {handle} is not a control of the craft; the controls are {_text(known)}",
        data={"keys": [str(handle)], "known": [str(control) for control in known]},
    )


def _checked(control: Control, value: object) -> float:
    """`value` as a float, for the control `control`: a real number (also nan or inf; module
    docstring)."""
    if not isinstance(control, Control):
        raise UnknownKeys(
            f"command: {control!r} is not a control; give a control such as `joint.command`",
            data={"keys": [repr(control)]},
        )
    if not is_real(value):
        raise InvalidDefinition(
            f"command: the value {value!r} of {control} is a {type(value).__name__}; give a "
            "real number",
            data={"keys": [str(control)]},
        )
    return float(value)  # type: ignore[arg-type]


@dataclass(frozen=True)
class ActuatorStep:
    """The things after one step.

    - `angles`: the new angles of the joints and the flaps, by `thing.angle`.
    - `rates`: the rate of each joint and flap over the step, by `thing.rate`.
    - `speeds`: the new speeds of the propellers, by `propeller.speed`.
    - `health_lines`: one line (`COMMAND_LIMITED_KIND`, `hydrosandbox.health`) for each command
      outside its limits, with the handle, the value and the limits. A command of things with
      different limits gives the line of the limit that it passes the most (the worst line of
      its condition, design 19.46, change 9). Run lines: `advance` makes them lines of its step.
    """

    angles: Mapping[Signal, float]
    rates: Mapping[Signal, float]
    speeds: Mapping[Signal, float]
    health_lines: tuple[HealthLine, ...]

    def __post_init__(self) -> None:
        for name in ("angles", "rates", "speeds"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


def actuator_step(
    craft: Craft,
    command: Command,
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    dt_s: float,
) -> ActuatorStep:
    """All things of `craft` over one step of `dt_s` with `command` held, in the order of the
    command map (`command_map_of`).

    For each command and each thing that it drives: the command is clipped to the limits of the
    actuator when it has some, else to the travel of the thing (ruling T6); then the
    first-order law of the actuator acts (`first_order`), or, with no actuator, the thing takes
    the clipped command at once (`at_once`).

    `angles`: the angles of the joints and the flaps before the step, by `thing.angle`.
    `speeds`: the speeds of the propellers before the step, by `propeller.speed`. The caller
    gives EACH angle and EACH speed of the craft: a missing one is a `KeyError` (an internal
    function). Each command value must be finite: `advance` checks this before it calls this
    function."""
    new_angles: dict[Signal, float] = {}
    rates: dict[Signal, float] = {}
    new_speeds: dict[Signal, float] = {}
    health: list[HealthLine] = []
    for entry, actuator in zip(command_map_of(craft), laws_of(craft), strict=True):
        value_cmd = command[entry.command]
        unit = SPEED_UNIT if entry.unit == SPEED_UNIT else "rad"
        for thing, travel in zip(entry.things, entry.travels, strict=True):
            limits = (
                actuator.limits if actuator is not None and actuator.limits is not None
                else travel
            )
            if isinstance(thing, Propeller):
                before = speeds[thing.speed]
            else:
                before = angles[thing.angle]
            if actuator is None:
                value, rate, limited = at_once(before, value_cmd, limits, dt_s)
            else:
                value, rate, limited = first_order(
                    before, value_cmd, actuator.time_constant_s, limits, dt_s,
                    actuator.rate_limit,
                )
            if isinstance(thing, Propeller):
                new_speeds[thing.speed] = value
            else:
                new_angles[thing.angle], rates[thing.rate] = value, rate
            if limited:
                health.append(COMMAND_LIMITED_KIND.line(
                    f"the command {entry.command} is {value_cmd:g} {unit}, outside its "
                    f"limits ({limits[0]:g}, {limits[1]:g}) {unit}; it is limited",
                    subject=(str(entry.command),),
                    number=abs(value_cmd - min(max(value_cmd, limits[0]), limits[1])),
                ))
    lines = worst_lines(health)
    return ActuatorStep(new_angles, rates, new_speeds, lines)
