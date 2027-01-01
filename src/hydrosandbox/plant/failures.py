"""The failures of a plant (failure events design, section 5,
`docs/superpowers/specs/2026-12-31-failure-events-design.md`).

The list of the failures is that of the HSC Code (IMO resolution MSC.97(73), annex 9, 4.3): the
control of a thing is lost, or a thing goes to its full deflection. The Code names no failure of
a sensor: `silent` and `frozen` are a choice.

The modes of a joint, a flap and a moving panel:

- `hold`: the thing stays at the angle of the start of the failure.
- `low`, `high`: the thing goes to the lower or the upper end of its travel (the limits of its
  actuator when it has some), at the speed of its actuator.

The modes of a propeller: `hold` (the shaft speed stays), `off` (the command is 0 rev/s) and
`high` (the command is the upper limit). A propeller that is off gives no force: the drag of a
propeller that is not driven is not in the model (`sim.propulsion`).

The modes of a sensor: `silent` (its samples do not leave the plant) and `frozen` (each sample has
the value, the status and the reason of the last one before the failure, and its own times). The
model of the sensor still runs, so the noise of the other sensors does not change.

The drive of a run can have failures of its own (`Drive.failures`), for example a servo valve that
stays open or a pump that stops. They act in the model of the drive, and the commands stay as they
are. The mode of a thing that is a failure of the drive is beside the modes above.

A failure acts on the command of its thing. Things with one command have one actuator, so they
fail together. `Failure` is the record, `Failures` the failures that act in one epoch of a plant
(inside the package: `hydrosandbox.plant.core` uses it)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Final

from hydrosandbox.definition.craft import command_map_of, laws_of
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.handles import Control
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import State
from hydrosandbox.sim.simulator import Simulator

__all__ = ["FAILURE_KIND", "DriveFailures", "Failure", "Failures", "clash", "failure_modes",
           "planned", "refusal"]

FAILURE_KIND: Final = Kind("failure")
"""The kind of the line of a failure that acts in a step: one line for each failure in each step.
It is not a fault: the step is valid. Its subject: the name and the mode. No number."""

_ANGLE_MODES: Final = ("hold", "low", "high")
_PROPELLER_MODES: Final = ("hold", "off", "high")
_SENSOR_MODES: Final = ("silent", "frozen")

_TEXTS: Final[Mapping[str, str]] = MappingProxyType({
    "hold": "stays where it is",
    "low": "goes to its lower limit",
    "high": "goes to its upper limit",
    "off": "is not driven",
    "silent": "gives no samples",
    "frozen": "repeats its last value",
})


@dataclass(frozen=True)
class Failure:
    """One failure: the `name` of a joint, a flap, a moving panel, a propeller, a sensor of the
    simulator or a part of the drive, and its `mode` (module docstring). `Run` and
    `Plant.fail` check the two."""

    name: str
    mode: str


type DriveFailures = Mapping[str, Mapping[str, str]]
"""`Drive.failures`: of each name its modes, each with the words of its line."""


def failure_modes(simulator: Simulator, drive: DriveFailures) -> Mapping[str, tuple[str, ...]]:
    """The modes of each name that can fail: the things of the craft in its order, the sensors of
    the suite, then the parts of the drive. A sensor or a part of the drive with the name of a
    thing adds its modes to those of the thing."""
    modes: dict[str, tuple[str, ...]] = {
        thing.name: _PROPELLER_MODES if isinstance(thing, Propeller) else _ANGLE_MODES
        for thing in simulator.craft.things()}
    if simulator.sensors is not None:
        for model in simulator.sensors.models:
            modes[model.name] = (*modes.get(model.name, ()), *_SENSOR_MODES)
    for name, own in drive.items():
        modes[name] = (*modes.get(name, ()), *own)
    return MappingProxyType(modes)


def clash(simulator: Simulator, drive: DriveFailures) -> str | None:
    """The first failure of `drive` that the plant has too, as "<name> <mode>"; None when there is
    none."""
    plant = failure_modes(simulator, {})
    return next((f"{name} {mode}" for name, modes in drive.items() for mode in modes
                 if mode in plant.get(name, ())), None)


def refusal(failure: Failure, modes: Mapping[str, tuple[str, ...]]) -> str | None:
    """Why `failure` is not one of `modes` (`failure_modes`); None when it is."""
    known = modes.get(failure.name)
    if known is None:
        return (f"there is no thing and no sensor {failure.name!r}; the names are "
                f"{', '.join(modes)}")
    if failure.mode not in known:
        return (f"{failure.name} has no mode {failure.mode!r}; give "
                f"{' or '.join(filter(None, (', '.join(known[:-1]), known[-1])))}")
    return None


class Failures:
    """The failures that act in one epoch of a plant. They stay until the epoch ends."""

    def __init__(self, simulator: Simulator, drive: DriveFailures) -> None:
        self._modes = failure_modes(simulator, drive)
        self._drive = drive
        # of each thing: its handle in the state, its control and its limits
        self._things = {
            thing.name: (thing.speed if isinstance(thing, Propeller) else thing.angle,
                         entry.command,
                         travel if law is None or law.limits is None else law.limits)
            for entry, law in zip(command_map_of(simulator.craft), laws_of(simulator.craft),
                                  strict=True)
            for thing, travel in zip(entry.things, entry.travels, strict=True)}
        self._values: dict[Control, tuple[Failure, float]] = {}
        self._in_drive: dict[Control | str, Failure] = {}   # by the control of a thing, or the name
        self._sensors: dict[str, Failure] = {}
        self._last: dict[str, Sample] = {}
        self.active: tuple[Failure, ...] = ()
        """The failures that act, in the order of their starts."""

    def start(self, failure: Failure, state: State) -> str | None:
        """Start `failure` in the step that begins at `state`: None, or the reason of the
        refusal."""
        reason = refusal(failure, self._modes)
        if reason is not None:
            return reason
        name, mode = failure.name, failure.mode
        if mode in _SENSOR_MODES:
            if name in self._sensors:
                return f"{name} has a failure already ({self._sensors[name].mode})"
            if mode == "frozen" and name not in self._last:
                return f"{name} has given no sample yet, so there is no value to repeat"
            self._sensors[name] = failure
        elif self.in_drive(failure):
            key = self._things[name][1] if name in self._things else name
            before = self._before(key)
            if before is not None:
                return f"{before.name} has a failure already ({before.mode})"
            self._in_drive[key] = failure
        else:
            handle, control, (low, high) = self._things[name]
            before = self._before(control)
            if before is not None:
                return f"{before.name} has a failure already ({before.mode})"
            value = {"low": low, "high": high, "off": 0.0}.get(mode)
            self._values[control] = failure, state[handle] if value is None else value
        self.active = (*self.active, failure)
        return None

    def _before(self, key: Control | str) -> Failure | None:
        """The failure that the thing of a control, or the part of the drive, has already."""
        if isinstance(key, Control) and key in self._values:
            return self._values[key][0]
        return self._in_drive.get(key)

    def in_drive(self, failure: Failure) -> bool:
        """True for a failure of the model of the drive."""
        return failure.mode in self._drive.get(failure.name, {})

    def _words(self, failure: Failure) -> str:
        return (self._drive[failure.name] if self.in_drive(failure) else _TEXTS)[failure.mode]

    def command(self, command: Command) -> Command:
        """`command` with the value of each failed thing; `command` itself with none."""
        if not self._values:
            return command
        failed = {control: value for control, (_, value) in self._values.items()}
        return Command({**command.values, **failed}, command.made_by)

    def held(self) -> dict[Control, float]:
        """The value of each control whose thing stays where it is (`hold`)."""
        return {control: value for control, (failure, value) in self._values.items()
                if failure.mode == "hold"}

    def samples(self, samples: tuple[Sample, ...]) -> tuple[Sample, ...]:
        """The samples of a step as they leave the plant. It keeps the last one of each sensor
        that has no failure."""
        given: list[Sample] = []
        for sample in samples:
            failure = self._sensors.get(sample.sensor)
            if failure is None:
                self._last[sample.sensor] = sample
                given.append(sample)
            elif failure.mode == "frozen":
                last = self._last[sample.sensor]
                given.append(replace(sample, value=last.value, status=last.status,
                                     reason=last.reason))
        return tuple(given)

    def lines(self) -> tuple[HealthLine, ...]:
        """One run line for each failure that acts."""
        return tuple(FAILURE_KIND.line(f"failure: {failure.name} {self._words(failure)}",
                                       subject=(failure.name, failure.mode))
                     for failure in self.active)


def planned(failures: object, simulator: Simulator, drive: DriveFailures) -> str | None:
    """Why `failures` is not a plan of a run (`Run.failures`): pairs of a time (s, finite, 0 or
    more) and a `Failure` that the simulator or the drive can have, each
    thing and each sensor one time. None when it is one."""
    if not isinstance(failures, tuple):
        return f"is a {type(failures).__name__}; give a tuple of (time_s, Failure)"
    if not failures:
        return None
    modes, seen = failure_modes(simulator, drive), set[tuple[str, bool]]()
    for item in failures:
        if not (isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], Failure)
                and isinstance(item[0], int | float) and not isinstance(item[0], bool)
                and math.isfinite(item[0]) and item[0] >= 0.0):
            return f"has {item!r}; give (time_s, Failure) with a finite time of 0 or more"
        failure = item[1]
        reason = refusal(failure, modes)
        if reason is not None:
            return f"has a failure that cannot be: {reason}"
        key = failure.name, failure.mode in _SENSOR_MODES
        if key in seen:
            return f"has two failures of {failure.name}; a failure stays until the reset"
        seen.add(key)
    return None
