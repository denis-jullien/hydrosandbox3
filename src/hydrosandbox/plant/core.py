"""The plant core (ROS node design 5.1): the run state and the rules of a step, with no clock
and no ROS. A caller asks the core to step, so one core serves real time, lockstep and tests.

`Plant(run)` holds the simulator of the run, the state, the epoch, the last accepted command
and the sea. Its record (`StepRecord`) is that of the present step: step 0 is the state of the
trim with no step.

The rules:

- Start: the plant waits at step 0 until one command is accepted (`offer`); `ready()` is False.
  The start is the trim of the run, or the craft at rest with each command 0 (`Run.rest`). In
  this text "the state of the trim" and "the command of the trim" are then those of the rest.
- A command goes through the gate (`checked`) with the present time, the epoch and the
  command of the trim as its base. A step
  uses the last accepted command.
- `realtime` (`lockstep=False`): after the first command `ready()` is True. When the age of the
  command (`time_s - stamp_s`, `time_s` of the record) is more than `command_timeout_s`, the step
  still uses it, `command_active` is False and the note is "command stale". The plant has no
  fallback command.
- `lockstep=True`: a step whose index is a multiple of `round(controller_period_s / dt_s)` is a
  controller instant (step 0 also). There `ready()` is False until the last accepted command has
  `answers_step` equal to that step. A command with another `answers_step` is accepted but does
  not free the plant.
- A call of `advance` that makes no step (`Outputs.stepped` False) puts its health lines in the
  record; the plant makes no step again until `reset`; the note is "faulted".
- The sea of a step is the sea of the fade at the time before the step. `set_sea` starts a fade
  of `sea_fade_s` from the sea of that instant; a refusal of `Fade` comes back as its text and as
  the note "sea refused: <text>", and the fade in progress goes on. When the fade is done the sea
  of a step is the new sea itself.
- `start_air` (`Simulator.advance`, `start_air`) keeps a start of air until the next step that is
  made. When `Simulator.air_refusal` has a reason at that step, the step is made with no start and
  its record has the note "start of air refused: <reason>". `warm`, the start of the drive and a
  call that makes no step do not use it; a reset takes it away.
- A failure (`hydrosandbox.plant.failures`) starts at the first step at or after its time
  (`Run.failures`), or at the next step (`fail`), and stays until the reset. It changes the command
  that the craft flies and the samples that leave the plant; `record.command` stays that of the
  controller. Each step has one line of `FAILURE_KIND` for each failure. A failure of the run that
  cannot start at its time is the note "failure refused: <name> <mode>: <reason>" of that step.
  `warm` and the start of the drive have no failure.
- `reset`: epoch + 1, a new state of the trim (`sim.state`, so the sensor noise starts again from
  the seed), step 0, the plant waits. The sea is kept: the new sea of the last `set_sea`, at once
  (the time starts again at 0, so a fade in progress does not go on).
- `warm` (ruling P19): one throwaway step on a copy of the state (`State.copy`: its own flow
  state and its own sensor state), so that the costly work of the first step of a process
  (about 150 to 165 ms; its parts were not measured) is not in the first real step. In calm
  water it makes a second one in a small sea, for the first step of a later sea. It changes
  no value of the run: the state, the epoch, the step count, the sensor state and its noise,
  the command, the sea and the record (also `record.command`) are as before.
- `record.command` is the command of the step that made the record: the command of the trim at
  step 0 (also after a reset); `offer` and the wait of the lockstep do not change it.

The rules of a run with a drive (`Run.drive`; POC hydraulics design 5.4). A run with no drive does
nothing of this.

- Start and `reset`: the plant closes the drive that it has and makes a new one. One throwaway
  step of a copy of the state (as `warm`), with the command of the trim, gives the loads at the
  trim. `Drive.start` gets the trim angles and these loads. The angles that `Drive.start` gives
  must be finite, but the plant does not use them: the record of step 0 has the angles of the
  trim. So a drive that settles a little off the trim moves its things by that difference in
  step 1. The drive does not step while the plant waits, and `warm` does not touch it.
- A step: the reference of each driven thing is its command, limited to its travel; a limited
  command gives a line of `COMMAND_LIMITED_KIND`, as with an actuator. The drive steps with the
  references and the loads of the step before. Inside the step a load follows the motion of its
  thing (`drive.LoadLaw`, from `Outputs.load_slopes`); the signal `load.<thing>` is the load of the
  step without that part. `advance` gets the angles of the drive as the
  commands of the driven things. The loads of the step are kept for the next one.
  An angle of the drive can be a little outside the travel, for example at a stop. `advance` then
  limits it, and its line of `COMMAND_LIMITED_KIND` says "the command", but the value is the angle
  of the drive and not the command of the controller (ruling P3 of the POC hydraulics).
- A thing that a failure holds: the reference is the held angle, and `advance` gets the held angle
  and not that of the drive.
- A failure that the drive has (`Drive.failures`) goes to the drive (`Drive.fail`) before the step.
  The references stay those of the command.
- A `DriveFault`, or an angle of the drive that is missing or not finite: a line of
  `DRIVE_FAULT_KIND` and no step; the plant makes no step again until `reset`; the note is
  "faulted".
- Another error in the start of the drive or in a step is raised again, and the plant is
  "faulted" too: the drive can be ahead of the craft.
- `close` closes the drive. The plant then makes no step until `reset`; the note is "drive
  closed".
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Final, Literal, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Flap, Joint, Propeller, travel_of
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.flight import flight
from hydrosandbox.handles import Control
from hydrosandbox.health import HealthLine, at_step
from hydrosandbox.plant.drive import (
    DRIVE_FAULT_KIND,
    Drive,
    DriveFault,
    DriveStep,
    LoadLaw,
    loads_of,
)
from hydrosandbox.plant.fade import Fade
from hydrosandbox.plant.failures import Failure, Failures, failure_modes
from hydrosandbox.plant.gate import CommandMessage, Refusal, checked
from hydrosandbox.plant.run import Run
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sim.actuators import COMMAND_LIMITED_KIND, Command
from hydrosandbox.sim.advance import Outputs, State
from hydrosandbox.sim.engines import FlowFields
from hydrosandbox.sim.hulls import HullContact
from hydrosandbox.sim.ventilation import StartAir, UnitAir

__all__ = ["Plant", "StepRecord", "Truth"]

_WAITS = "waits for the first command"
_STALE = "command stale"
_FAULTED = "faulted"
_CLOSED = "drive closed"
_NO_AIR: Final[Mapping[str, UnitAir]] = MappingProxyType({})
_NO_HULLS: Final[Mapping[str, HullContact]] = MappingProxyType({})
_NO_TIMES: Final[Mapping[str, float]] = MappingProxyType({})
_WARM_SEA: Final = Sea.regular(height_m=0.01, period_s=2.0, from_deg=0.0)
"""The sea of the second step of `Plant.warm`; no value of that step is kept."""


@dataclass(frozen=True)
class Truth:
    """The true state of the body: the position of the body origin in NED (m), the attitude (the
    unit quaternion, scalar first, body to NED), the body velocities (m/s) and the body rates
    (rad/s)."""

    position_ned_m: tuple[float, float, float]
    quaternion_wxyz: tuple[float, float, float, float]
    velocity_body_ms: tuple[float, float, float]
    rate_body_rads: tuple[float, float, float]


@dataclass(frozen=True)
class StepRecord:
    """The record of one plant step.

    - `epoch`: the epoch of the run (0 at the start, + 1 for each reset).
    - `step`: the count of steps made (0 at the start and after a reset); `time_s` the time.
    - `truth`: the true state after the step (`Truth`).
    - `actuators`: `"<thing>.angle"` (rad) of each joint, flap and moving panel and
      `"<thing>.speed"` (rev/s) of each propeller, a read-only mapping.
    - `command`: the command of the step that made this record, a read-only mapping from the
      control name to the value (rad or rev/s), in the order of the craft (controller design 6.1
      item 3). It is the accepted command of the controller, before the actuator limits of the
      step and before a drive (the angles of a drive are in `actuators`). At step 0 (also after a
      reset) it is the command of the start (`Run.start_command`). A command that the plant
      accepts after the step has not flown, so the record keeps the command before it.
      A record of a fault has the command of the step that was not made.
    - `drive`: the signals of the drive in the step, a read-only mapping, with `"load.<thing>"`
      (N m, positive toward a positive angle): the load of each driven thing that the plant gave
      to the drive. At step 0 they are those of the start of the drive. After a fault of the drive
      they are those of the step before. Empty for a run with no drive.
    - `samples`: the samples that the sensor suite gives in the step, after the failures.
    - `strip_force_n`: the lattice force of every strip in the step
      (`Outputs.strip_force_n`: (S, 3), N, body axes); None at step 0 and in the record of a
      fault. `==` of two records leaves it out.
    - `outputs`: the `Outputs` of the step, for the values that a reader asks for (`frame_loads`);
      None at step 0 and in the record of a fault. `==` leaves it out.
    - `hulls`: the contact of each hull with the water in the step (`Outputs.hulls`), by name; empty
      for a craft with none, at step 0 and in the record of a fault. `==` leaves it out.
    - `health_lines`: the health lines of the drive and of the call of `advance` (also those of a
      fault).
    - `command_active`: False while the plant waits, after a fault, or when the command is stale.
    - `notes`: "waits for the first command", "waits for the answer of step N", "command stale",
      "faulted", "drive closed", "sea refused: <reason>", "start of air refused: <reason>" and
      "failure refused: <name> <mode>: <reason>". The last
      three are for one event: they are in the record of that step only (a command that the plant
      accepts before the next step makes a record without them). A caller that sends notes at a
      slower pace keeps them.
    - `ventilation`: the ventilation of each unit in the step (`Outputs.ventilation`). Empty with
      `ventilation="off"`, at step 0 and in the record of a fault.
    - `air_since_s`: for each unit with air in this step, the time of the record in which its air
      began (`UnitAir.air` not 0), a read-only mapping. Empty when `ventilation` is empty.
    - `failures`: the failures that act in the step, in the order of their starts.
    """

    epoch: int
    step: int
    time_s: float
    truth: Truth
    actuators: Mapping[str, float]
    command: Mapping[str, float]
    drive: Mapping[str, float]
    samples: tuple[Sample, ...]
    health_lines: tuple[HealthLine, ...]
    command_active: bool
    notes: tuple[str, ...]
    strip_force_n: NDArray[np.float64] | None = field(default=None, compare=False, repr=False)
    outputs: Outputs | None = field(default=None, compare=False, repr=False)
    hulls: Mapping[str, HullContact] = field(default=_NO_HULLS, compare=False, repr=False)
    ventilation: Mapping[str, UnitAir] = _NO_AIR
    air_since_s: Mapping[str, float] = _NO_TIMES
    failures: tuple[Failure, ...] = ()


class Plant:
    """The core of the plant node (module docstring). `command_timeout_s` 0.2 s is the default
    of the old node (fcs-sandbox2 `fcs_apps/ros/simulator.py`, parameter `command_timeout`);
    `sea_fade_s` 5.0 s has no source.

    Refused (`InvalidDefinition`): a `command_timeout_s` that is not finite or not above 0, a
    `sea_fade_s` that is not finite or is below 0 (field of the parameter), and a sea of the run
    that `Fade` refuses (field `sea`)."""

    def __init__(self, run: Run, *, command_timeout_s: float = 0.2, sea_fade_s: float = 5.0,
                 lockstep: bool = False) -> None:
        site = caller_site()
        if not (math.isfinite(command_timeout_s) and command_timeout_s > 0.0):
            raise refused("plant", f"command_timeout_s={command_timeout_s!r}; give a finite "
                          "value above 0", site, field="command_timeout_s")
        if not (math.isfinite(sea_fade_s) and sea_fade_s >= 0.0):
            raise refused("plant", f"sea_fade_s={sea_fade_s!r}; give a finite value of 0 or "
                          "more", site, field="sea_fade_s")
        self._run = run
        self._sim = run.simulator
        self._timeout_s = float(command_timeout_s)
        self._lockstep = lockstep
        self._period_steps = round(run.controller_period_s / self._sim.solve.dt_s)
        self._base = run.start_command()
        self._things = tuple(
            thing.speed if isinstance(thing, Propeller) else thing.angle
            for thing in self._sim.craft.things()
        )
        self._drive: Drive | None = None
        # A fade that is done before the start: the sea of the run from time 0, and a later
        # change fades over `sea_fade_s` (`Fade.changed` keeps the length).
        self._fade = Fade(None, run.sea, -sea_fade_s, sea_fade_s)
        self._epoch = 0
        self._start()

    def _start(self) -> None:
        """Step 0 of a run: a new state of the start (`Run.start_state`), no command,
        a new drive, the plant waits."""
        self._state: State = self._run.start_state()
        self._command: Command | None = None
        self._stamp_s = 0.0
        self._answers_step = -1
        self._faulted = False
        self._events: tuple[str, ...] = ()
        self._signals: Mapping[str, float] = MappingProxyType({})
        self._waiting_air: StartAir | None = None
        self._failures = Failures(self._sim, self._run.drive_failures)
        self._planned = sorted(self._run.failures, key=lambda item: item[0])
        lines = () if self._run.drive is None else self._start_drive(self._run.drive)
        self._record = self._made((), lines, self._base)

    def _start_drive(self, make: Callable[[], Drive]) -> tuple[HealthLine, ...]:
        """Close the drive, make a new one and start it at the trim (module docstring). It gives
        the health lines of the start. An error that is not a `DriveFault` leaves the plant
        faulted at step 0 of this epoch and is raised again."""
        limited: list[HealthLine] = []
        try:
            self.close()
            out = self._sim.advance(self._state.copy(), self._base, sea=self._sea_now())
            if not out.stepped:
                self._faulted = True
                return out.health_lines
            self._drive = drive = make()
            self._driven = {name: self._sim.craft.thing(name) for name in drive.things}
            self._loads = loads_of(self._sim.craft, tuple(self._driven), out)
            self._laws: Mapping[str, LoadLaw] = {}
            # All the driven things: `loads_of` refuses a propeller and a moving panel.
            self._loaded = {name: thing for name, thing in self._driven.items()
                            if isinstance(thing, Joint | Flap)}
            self._motion = {name: (self._state[thing.angle],) * 2
                            for name, thing in self._loaded.items()}
            references, limited = self._references(self._base)
            _, lines = self._taken(drive.start(references, self._loads))
        except DriveFault as fault:
            return self._drive_fault(fault.message, limited)
        except BaseException:
            self._faulted = True
            self._record = self._made((), (), self._base)
            self.close()
            raise
        return at_step((*limited, *lines), self._state.steps)

    def _references(self, command: Command) -> tuple[dict[str, float], list[HealthLine]]:
        """The reference of each driven thing: its command limited to its travel; and a line for
        each limited command, with the words of `actuators.actuator_step`."""
        references: dict[str, float] = {}
        lines: list[HealthLine] = []
        for name, thing in self._driven.items():
            value = command[thing.command]
            low, high = travel_of(thing)
            references[name] = held = min(max(value, low), high)
            if held != value:
                lines.append(COMMAND_LIMITED_KIND.line(
                    f"the command {thing.command} is {value:g} rad, outside its limits "
                    f"({low:g}, {high:g}) rad; it is limited",
                    subject=(str(thing.command),), number=abs(value - held)))
        return references, lines

    def _taken(self, step: DriveStep) -> tuple[dict[Control, float], tuple[HealthLine, ...]]:
        """The angles of a step of the drive as commands of the driven things, and its health
        lines. It keeps the signals. An angle that is missing or not finite is a `DriveFault`."""
        missing = [name for name in self._driven if name not in step.angles]
        if missing:
            raise DriveFault(f"it gave no angle for {', '.join(missing)}")
        bad = [f"{name} = {step.angles[name]!r}" for name in self._driven
               if not math.isfinite(step.angles[name])]
        if bad:
            raise DriveFault(f"an angle is not finite ({', '.join(bad)})")
        self._signals = MappingProxyType(
            {**step.signals, **{f"load.{name}": load for name, load in self._loads.items()}})
        return ({thing.command: step.angles[name] for name, thing in self._driven.items()},
                step.health_lines)

    def _drive_fault(self, reason: str, lines: Iterable[HealthLine] = ()
                     ) -> tuple[HealthLine, ...]:
        """Stop the plant until a reset: `lines` and the line of a fault of the drive."""
        self._faulted = True
        return at_step((*lines, DRIVE_FAULT_KIND.line(
            f"the drive has a fault: {reason}; no step is made; reset the plant",
            subject=("drive",))), self._state.steps)

    @property
    def record(self) -> StepRecord:
        """The record of the present step."""
        return self._record

    @property
    def control_names(self) -> tuple[str, ...]:
        """The names of the controls of the craft, in the order of the craft."""
        return tuple(control.name for control in self._base.values)

    @property
    def dt_s(self) -> float:
        """The time of one step of the solve in s."""
        return self._sim.solve.dt_s

    def offer(self, message: CommandMessage) -> Refusal | None:
        """Give a command to the plant: None when the gate accepts it, else the refusal."""
        got = checked(message, epoch=self._epoch,
                      now_s=self._state.time_s, timeout_s=self._timeout_s, base=self._base)
        if isinstance(got, Refusal):
            return got
        self._command = got
        self._stamp_s = message.stamp_s
        self._answers_step = message.answers_step
        self._record = self._remade()
        return None

    def set_sea(self, sea: Sea | None) -> str | None:
        """Start a fade from the sea of this instant to `sea` (None: calm water). None, or the
        reason of a refusal (the fade in progress then goes on)."""
        try:
            self._fade = self._fade.changed(sea, self._state.time_s)
        except InvalidDefinition as error:
            self._events = (*self._events, f"sea refused: {error.message}")
            self._record = self._remade()
            return error.message
        return None

    @property
    def sea_fade(self) -> Fade:
        """The sea in use: the fade from the sea before to the sea after (read only; `Fade.at`
        gives the sea at a time). A fade that is done has the sea in use as its `new`."""
        return self._fade

    @property
    def ventilation_on(self) -> bool:
        """True when the simulator of the run has a ventilation rule (`hs.Solve.ventilation`)."""
        return self._sim.solve.ventilation == "on"

    @property
    def air_units(self) -> tuple[str, ...]:
        """The units that `start_air` can name (`Simulator.air_units`)."""
        return self._sim.air_units

    @property
    def air_sides(self) -> tuple[tuple[str, str], ...]:
        """The words of the upper and the lower side of each unit (`Simulator.air_sides`)."""
        return self._sim.air_sides

    @property
    def strip_unit(self) -> NDArray[np.int64]:
        """The place in `air_units` of the unit of each strip (`Simulator.strip_unit`)."""
        return self._sim.strip_unit

    def start_flow(self) -> Callable[[], FlowFields] | None:
        """Begin a copy of the vortex rings and the wake of the present step (`State.start_flow`):
        a caller takes it after a step and reads it after the next one, so no step waits."""
        return self._state.start_flow()

    def start_air(self, unit: str, side: str | None) -> str | None:
        """Start air on `unit` at the next step (module docstring); `side` is that of
        `hs.StartAir`. None when the plant accepts it, else the reason: that of `hs.StartAir`
        (without its source position) or of `Simulator.air_refusal`, a plant that is faulted or
        whose drive is closed, or a start that waits already."""
        try:
            start = StartAir(unit, cast(Literal["upper", "lower"] | None, side))
        except InvalidDefinition as error:
            # Without the source position: the reason goes to a user of the plant.
            return error.message.removesuffix(f", declared at {error.data['site']}")
        if unit in self.air_units:
            if self._faulted:
                return "the plant is faulted: reset it"
            if self._closed():
                return "the drive is closed: reset the plant"
        reason = self._sim.air_refusal(self._state, start)
        if reason is None and self._waiting_air is not None:
            reason = "a start of air waits for the next step"
        if reason is None:
            self._waiting_air = start
        return reason

    @property
    def failure_modes(self) -> Mapping[str, tuple[str, ...]]:
        """The modes of each name that `fail` can take, those of the drive included
        (`plant.failures.failure_modes`)."""
        return failure_modes(self._sim, self._run.drive_failures)

    @property
    def failures(self) -> tuple[Failure, ...]:
        """The failures of now, in the order of their starts: also one that `fail` accepted and
        that acts from the next step."""
        return self._failures.active

    def fail(self, name: str, mode: str) -> str | None:
        """Start a failure at the next step (module docstring): `mode` of the thing or the sensor
        `name` (`failure_modes`). None when the plant accepts it, else the reason: a name or a
        mode that is not one, a thing with a failure, a sensor with no value to repeat, or a plant
        that is faulted or whose drive is closed."""
        if self._faulted:
            return "the plant is faulted: reset it"
        if self._closed():
            return "the drive is closed: reset the plant"
        return self._start_failure(Failure(name, mode))

    def _start_failure(self, failure: Failure) -> str | None:
        """Start `failure` in the next step: None, or the reason of the refusal."""
        reason = self._failures.start(failure, self._state)
        if reason is None and self._failures.in_drive(failure) and self._drive is not None:
            self._drive.fail(failure.name, failure.mode)
        return reason

    def _start_planned(self) -> None:
        """Start the failures of the run whose time has come."""
        now_s = self._state.time_s + 1e-6 * self.dt_s  # a time on a step is that step
        while self._planned and self._planned[0][0] <= now_s:
            _, failure = self._planned.pop(0)
            reason = self._start_failure(failure)
            if reason is not None:
                self._events = (
                    *self._events, f"failure refused: {failure.name} {failure.mode}: {reason}")

    def ready(self) -> bool:
        """True when `step()` makes a step."""
        return (self._command is not None and not self._faulted and not self._closed()
                and self.waits_for() is None)

    def step(self) -> StepRecord:
        """One step when `ready()`, else the present record with its note. A call with no step
        gives back the present record with the samples and the health lines of the last real
        step (none at step 0): a caller that publishes samples uses the record of a call only
        when `ready()` was True before the call."""
        command = self._command
        if command is None or not self.ready():
            self._record = self._remade()
            return self._record
        self._start_planned()
        if self._drive is None:
            self._record = self._stepped(command)
        else:
            try:
                self._record = self._driven_step(self._drive, command)
            except BaseException:
                # The drive can be ahead of the craft: the plant must not fly on.
                self._faulted = True
                self._record = self._remade()
                raise
        self._events = ()
        return self._record

    def _stepped(self, command: Command) -> StepRecord:
        """One step of a run with no drive."""
        lines = at_step(self._failures.lines(), self._state.steps)
        out = self._advanced(self._failures.command(command))
        return self._made(self._failures.samples(out.samples), (*lines, *out.health_lines),
                          command, out)

    def _advanced(self, command: Command, slopes: tuple[Joint | Flap, ...] = ()) -> Outputs:
        """The step of the state with `command`, the sea of now and the start of air that waits;
        `slopes`: as in `advance`.

        The note "start of air refused" is a guard. No real flight reaches it: `air_refusal` reads
        only the state, `start_air` asked it about the same state, and a reset takes the start
        away."""
        start = self._waiting_air
        reason = None if start is None else self._sim.air_refusal(self._state, start)
        if reason is not None:
            self._waiting_air = start = None
            self._events = (*self._events, f"start of air refused: {reason}")
        out = self._sim.advance(self._state, command, sea=self._sea_now(), start_air=start,
                                slopes=slopes)
        self._faulted = not out.stepped
        if out.stepped:
            self._waiting_air = None
        return out

    def _driven_step(self, drive: Drive, command: Command) -> StepRecord:
        """One step of a run with a drive (module docstring)."""
        flown = self._failures.command(command)
        references, limited = self._references(flown)
        limited = [*self._failures.lines(), *limited]
        try:
            angles, lines = self._taken(drive.step(references, self._loads, self.dt_s, self._laws))
        except DriveFault as fault:
            return self._made((), self._drive_fault(fault.message, limited), command)
        lines = at_step((*limited, *lines), self._state.steps)
        out = self._advanced(Command({**flown.values, **angles, **self._failures.held()},
                                     command.made_by), tuple(self._loaded.values()))
        if out.stepped:
            self._loads = loads_of(self._sim.craft, tuple(self._driven), out)
            self._laws = self._load_laws(out)
        return self._made(self._failures.samples(out.samples), (*lines, *out.health_lines),
                          command, out)

    def _load_laws(self, out: Outputs) -> dict[str, LoadLaw]:
        """The load law of each driven thing with slopes in the step `out`. The load of a joint
        has in it the motion that the flow step made from the angles of this step and of the two
        before it: backward differences."""
        laws: dict[str, LoadLaw] = {}
        for name, thing in self._loaded.items():
            last, before = self._motion[name]
            now = out[thing.angle]
            self._motion[name] = (now, last)
            if name in out.load_slopes:
                slopes = out.load_slopes[name]
                laws[name] = (LoadLaw(slopes) if isinstance(thing, Flap) else LoadLaw(
                    slopes, (now - last) / self.dt_s, (now - 2.0 * last + before) / self.dt_s**2))
        return laws

    def warm(self) -> None:
        """One throwaway step (ruling P19): `advance` of a copy of the state with the last
        accepted command (the command of the trim when there is none) in the sea of the next
        step. In calm water one more, in a small sea: a sea that comes in the flight then finds
        its kernels loaded (without it that step took 784 ms with an empty cache of Numba and
        7.9 ms with a full one, against 2.8 ms: 2026-12-30). A craft with hulls also makes one
        throwaway load of them, for its first touch of the water. The result and the copy are not
        kept, so the run does not change (module docstring). Call it before the first real
        step, for example at the end of the start of a node: the first step of a process costs
        about 150 to 165 ms (the record of the gates, `docs/validation/plant_node.md`), and the
        next steps about 2 to 5 ms."""
        command = self._base if self._command is None else self._command
        sea = self._sea_now()
        self._sim.advance(self._state.copy(), command, sea=sea)
        if sea is None:
            self._sim.advance(self._state.copy(), command, sea=_WARM_SEA)
        self._sim.warm_hulls(_WARM_SEA)

    def reset(self) -> StepRecord:
        """Epoch + 1, step 0, the state of the trim, the sea kept, a new drive, the plant
        waits."""
        self._epoch += 1
        length_s = self._fade.length_s
        self._fade = Fade(None, self._fade.new, -length_s, length_s)
        self._start()
        return self._record

    def close(self) -> None:
        """Close the drive of the run (module docstring). Call it when the plant is not used any
        more. A second call, and a call for a run with no drive, does nothing."""
        drive, self._drive = self._drive, None
        if drive is not None:
            drive.close()

    def _closed(self) -> bool:
        """True for a run with a drive whose drive is closed."""
        return self._run.drive is not None and self._drive is None

    def _sea_now(self) -> Sea | None:
        """The sea of the next step: that of the fade at the time of the state (module
        docstring)."""
        start_s = self._state.time_s
        return self._fade.new if self._fade.done(start_s) else self._fade.at(start_s)

    def waits_for(self) -> int | None:
        """In lockstep, the step whose answer the plant waits for; else None."""
        step = self._state.steps
        if self._lockstep and step % self._period_steps == 0 and self._answers_step != step:
            return step
        return None

    def _status(self) -> tuple[bool, tuple[str, ...]]:
        """`command_active` and the notes of the present step."""
        if self._faulted:
            return False, (_FAULTED, *self._events)
        if self._closed():
            return False, (_CLOSED, *self._events)
        if self._command is None:
            return False, (_WAITS, *self._events)
        waits = self.waits_for()
        if waits is not None:
            return False, (f"waits for the answer of step {waits}", *self._events)
        if not self._state.time_s - self._stamp_s <= self._timeout_s:
            return False, (_STALE, *self._events)
        return True, self._events

    def _made(self, samples: tuple[Sample, ...], health_lines: tuple[HealthLine, ...],
              command: Command, out: Outputs | None = None) -> StepRecord:
        """The record of the present state; `command` is the command of the step that made it
        (the command of the trim at step 0); `out`: the call of `advance` of that step."""
        state = self._state
        made = out if out is not None and out.stepped else None
        ventilation = _NO_AIR if made is None else made.ventilation
        since = _NO_TIMES if made is None else self._record.air_since_s
        active, notes = self._status()
        return StepRecord(
            epoch=self._epoch,
            step=state.steps,
            time_s=state.time_s,
            truth=_truth(state),
            actuators=MappingProxyType({str(h): state[h] for h in self._things}),
            command=MappingProxyType({c.name: float(v) for c, v in command.values.items()}),
            drive=self._signals,
            samples=samples,
            health_lines=health_lines,
            command_active=active,
            notes=notes,
            strip_force_n=None if made is None else made.strip_force_n,
            outputs=made,
            hulls=_NO_HULLS if made is None else made.hulls,
            ventilation=ventilation,
            air_since_s=MappingProxyType({name: since.get(name, state.time_s)
                                          for name, unit in ventilation.items() if unit.air}),
            failures=self._failures.active,
        )

    def _remade(self) -> StepRecord:
        """The present record with the status of now (a command, a sea refusal, a wait). It
        keeps `command`: a command that the plant accepts while it waits has not flown yet."""
        active, notes = self._status()
        return replace(self._record, command_active=active, notes=notes)


def _truth(state: State) -> Truth:
    x, y, z = (float(v) for v in state.position_m)
    w, qx, qy, qz = (float(v) for v in state.attitude)
    return Truth(
        position_ned_m=(x, y, z),
        quaternion_wxyz=(w, qx, qy, qz),
        velocity_body_ms=(state[flight.surge], state[flight.sway], state[flight.heave]),
        rate_body_rads=(state[flight.roll_rate], state[flight.pitch_rate],
                        state[flight.yaw_rate]),
    )
