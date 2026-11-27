"""The servo, the shaft and the command over one step (design 19.34, "The servo and the shaft").

A servo and a shaft are of the first order. Over a step the value goes from `value` to
`c + (value - c) exp(-dt / tau)`, with `c` the command limited to the limits of the actuator.
This is the exact answer of a first-order lag to a command held over the step. The design
gives no source for it.

- `first_order`: one actuator over one step.
- `Command`: the command of every control of a vessel (exported as `hs.Command`).
- `actuator_step`: all servos and shafts of a vessel over one step. `advance` calls it first in
  each step (`hydrosandbox.sim.advance`).

A command outside the limits is not an error, at any size. It is limited, and the step has a
health line with its value (section 6, rule 13). A command value that is not finite is not an
error of the record either: `advance` gives a health line and makes no step (design 19.34, "A
fault"). The record does not check degrees: the limits of a servo are below 1.6 rad by the
check of its definition, so a command in degrees is outside the limits and gets the line with
its value (ruling B10 of the run).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from hydrosandbox._checks import is_real
from hydrosandbox.definition.parts import Servo, Shaft
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import InvalidDefinition, UnknownKeys
from hydrosandbox.handles import Control, Signal

SHAFT_UNIT = "rev/s"


def first_order(
    value: float, command: float, time_constant_s: float, limits: tuple[float, float], dt_s: float
) -> tuple[float, float, bool]:
    """One actuator over one step: `(new value, rate, limited)`.

    The command is limited to `limits`. The new value is `c + (value - c) exp(-dt_s / tau)` with
    `c` the limited command. The rate is `(new - value) / dt_s`. `limited` is True when the
    command was outside the limits."""
    low, high = limits
    held = min(max(command, low), high)
    new = held + (value - held) * math.exp(-dt_s / time_constant_s)
    return new, (new - value) / dt_s, held != command


def _text(handles: Any) -> str:
    return ", ".join(str(handle) for handle in handles)


@dataclass(frozen=True)
class Command:
    """The command of a vessel: a value for each control, a servo command in rad and a shaft
    command in rev/s (design 19.34, "The interface").

    - `command[control]`: the value of a control. A handle that is not a control of the vessel:
      `UnknownKeys`.
    - `command.with_(control, value)`: a new record with the value changed. The old record does
      not change. The handle and the type of the value are checked at once: a handle that is
      not a control of the vessel is `UnknownKeys`; a value that is not a real number (a text, a
      bool, None) is `InvalidDefinition`. The error names the handle. Any real number is kept:
      a value outside the limits (of any size) and a value that is not finite (nan, inf) are
      not errors of the record (see below).
    - `values`: the read-only mapping of the controls to the values.
    - `made_by`: the identities of the simulator that made the record (`Simulator.command`): a
      read-only mapping of the form of `Trim.made_by`, with the key `simulator`. The step of the
      flight uses it to refuse a command of another simulator.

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
        f"command: {handle} is not a control of the vessel; the controls are {_text(known)}",
        data={"keys": [str(handle)], "known": [str(control) for control in known]},
    )


def _checked(control: Control, value: object) -> float:
    """`value` as a float, for the control `control`: a real number (also nan or inf; module
    docstring)."""
    if not isinstance(control, Control):
        raise UnknownKeys(
            f"command: {control!r} is not a control; give a control such as `servo.command`",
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
    """The actuators after one step.

    - `angles`: the new servo angles, by `servo.angle`.
    - `rates`: the rate of each servo over the step, by `servo.rate`.
    - `speeds`: the new shaft speeds, by `shaft.speed`.
    - `health`: one line for each command outside its limits, with the handle, the value and the
      limits.
    """

    angles: Mapping[Signal, float]
    rates: Mapping[Signal, float]
    speeds: Mapping[Signal, float]
    health: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("angles", "rates", "speeds"):
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


def actuator_step(
    vessel: Vessel,
    command: Command,
    angles: Mapping[Signal, float],
    speeds: Mapping[Signal, float],
    dt_s: float,
) -> ActuatorStep:
    """All servos and shafts of `vessel` over one step of `dt_s` with `command` held.

    `angles`: the servo angles before the step, by `servo.angle`. `speeds`: the shaft speeds
    before the step, by `shaft.speed`. The caller gives EACH servo angle and EACH shaft speed of
    the vessel: a missing one is a `KeyError` (an internal function). Each command value must be
    finite: `advance` checks this before it calls this function."""
    new_angles: dict[Signal, float] = {}
    rates: dict[Signal, float] = {}
    new_speeds: dict[Signal, float] = {}
    health: list[str] = []
    for name in vessel.part_names():
        part = vessel.part(name)
        if isinstance(part, Servo):
            value, rate, limited = first_order(
                angles[part.angle], command[part.command], part.time_constant_s,
                part.limits_rad, dt_s,
            )
            new_angles[part.angle], rates[part.rate] = value, rate
            limits, unit = part.limits_rad, "rad"
        elif isinstance(part, Shaft):
            value, _, limited = first_order(
                speeds[part.speed], command[part.command], part.time_constant_s,
                part.limits_revps, dt_s,
            )
            new_speeds[part.speed] = value
            limits, unit = part.limits_revps, SHAFT_UNIT
        else:
            continue
        if limited:
            health.append(
                f"the command {part.command} is {command[part.command]:g} {unit}, outside its "
                f"limits ({limits[0]:g}, {limits[1]:g}) {unit}; it is limited"
            )
    return ActuatorStep(new_angles, rates, new_speeds, tuple(health))
