"""The servo, the shaft and the command over one step (design 19.34, "The servo and the shaft").

A servo and a shaft are of the first order. Over a step the value goes from `value` to
`c + (value - c) exp(-dt / tau)`, with `c` the command limited to the limits of the actuator.
This is the exact answer of a first-order lag to a command held over the step. The design
gives no source for it.

- `first_order`: one actuator over one step.
- `Command`: the command of every control of a vessel (exported as `hs.Command`).
- `actuator_step`: all servos and shafts of a vessel over one step. `advance` calls it first in
  each step (`hydrosandbox.sim.advance`).

A command outside the limits is not an error. It is limited, and the step has a health line
(section 6, rule 13).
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
from hydrosandbox.units import angle_rad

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
      not change. The handle and the value are checked at once: an unknown handle is
      `UnknownKeys`; a value that is not a finite number is `InvalidDefinition`; a servo command
      that looks like degrees is `LooksLikeDegrees`. The error names the handle.
    - `values`: the read-only mapping of the controls to the values.
    - `made_by`: the identities of the simulator that made the record (`Simulator.command`): a
      read-only mapping of the form of `Trim.made_by`, with the key `simulator`. The step of the
      flight uses it to refuse a command of another simulator.

    A command is complete: `Simulator.command(trim)` gives a record with all controls. A command
    outside the limits of its actuator is valid; the step limits it and writes a health line.
    The record is not hashable (it holds mappings).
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
    """`value` as a float, for the control `control`: a finite number; for a servo command, not
    in degrees."""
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
    number = float(value)  # type: ignore[arg-type]
    if not math.isfinite(number):
        raise InvalidDefinition(
            f"command: the value of {control} is {number!r}, not a finite number",
            data={"keys": [str(control)]},
        )
    if control.unit != SHAFT_UNIT:
        angle_rad(number, f"command {control}")
    return number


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
    the vessel: a missing one is a `KeyError` (an internal function)."""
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
