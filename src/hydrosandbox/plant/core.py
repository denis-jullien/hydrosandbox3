"""The plant core (ROS node design 5.1): the run state and the rules of a step, with no clock
and no ROS. A caller asks the core to step, so one core serves real time, lockstep and tests.

`Plant(run)` holds the simulator of the run, the state, the epoch, the last accepted command
and the sea. Its record (`StepRecord`) is that of the present step: step 0 is the state of the
trim with no step.

The rules:

- Start: the plant waits at step 0 until one command is accepted (`offer`); `ready()` is False.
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
- `reset`: epoch + 1, a new state of the trim (`sim.state`, so the sensor noise starts again from
  the seed), step 0, the plant waits. The sea is kept: the new sea of the last `set_sea`, at once
  (the time starts again at 0, so a fade in progress does not go on).
- `warm` (ruling P19): one throwaway step on a copy of the state (`State.copy`: its own flow
  state and its own sensor state), so that the costly work of the first step of a process
  (about 150 to 165 ms; its parts were not measured) is not in the first real step. It changes
  no value of the run: the state, the epoch, the step count, the sensor state and its noise,
  the command, the sea and the record (also `record.command`) are as before.
- `record.command` is the command of the step that made the record: the command of the trim at
  step 0 (also after a reset); `offer` and the wait of the lockstep do not change it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Propeller
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.flight import flight
from hydrosandbox.health import HealthLine
from hydrosandbox.plant.fade import Fade
from hydrosandbox.plant.gate import CommandMessage, Refusal, checked
from hydrosandbox.plant.run import Run
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.element import Sample
from hydrosandbox.sim.actuators import Command
from hydrosandbox.sim.advance import State

__all__ = ["Plant", "StepRecord", "Truth"]

_WAITS = "waits for the first command"
_STALE = "command stale"
_FAULTED = "faulted"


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
      item 3). It is the `Command` that the plant gave to `advance`, before the actuator limits
      of the step. At step 0 (also after a reset) it is the command of the trim. A command that
      the plant accepts after the step has not flown, so the record keeps the command before it.
      A record of a fault has the command of the call of `advance` that did not step.
    - `samples`: the samples that the sensor suite gives in the step.
    - `strip_force_n`: the lattice force of every strip in the step
      (`Outputs.strip_force_n`: (S, 3), N, body axes); None at step 0 and in the record of a
      fault. `==` of two records leaves it out.
    - `health_lines`: the health lines of the call of `advance` (also those of a fault).
    - `command_active`: False while the plant waits, after a fault, or when the command is stale.
    - `notes`: "waits for the first command", "waits for the answer of step N", "command stale",
      "faulted" and "sea refused: <reason>".
    """

    epoch: int
    step: int
    time_s: float
    truth: Truth
    actuators: Mapping[str, float]
    command: Mapping[str, float]
    samples: tuple[Sample, ...]
    health_lines: tuple[HealthLine, ...]
    command_active: bool
    notes: tuple[str, ...]
    strip_force_n: NDArray[np.float64] | None = field(default=None, compare=False, repr=False)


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
        self._base = self._sim.command(run.trim)
        self._things = tuple(
            thing.speed if isinstance(thing, Propeller) else thing.angle
            for thing in self._sim.craft.things()
        )
        # A fade that is done before the start: the sea of the run from time 0, and a later
        # change fades over `sea_fade_s` (`Fade.changed` keeps the length).
        self._fade = Fade(None, run.sea, -sea_fade_s, sea_fade_s)
        self._epoch = 0
        self._start()

    def _start(self) -> None:
        """Step 0 of a run: a new state of the trim, no command, the plant waits."""
        self._state: State = self._sim.state(self._run.trim)
        self._command: Command | None = None
        self._stamp_s = 0.0
        self._answers_step = -1
        self._faulted = False
        self._events: tuple[str, ...] = ()
        self._record = self._made((), (), self._base)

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

    def ready(self) -> bool:
        """True when `step()` makes a step."""
        return self._command is not None and not self._faulted and self.waits_for() is None

    def step(self) -> StepRecord:
        """One step when `ready()`, else the present record with its note. A call with no step
        gives back the present record with the samples and the health lines of the last real
        step (none at step 0): a caller that publishes samples uses the record of a call only
        when `ready()` was True before the call."""
        command = self._command
        if command is None or not self.ready():
            self._record = self._remade()
            return self._record
        out = self._sim.advance(self._state, command, sea=self._sea_now())
        self._faulted = not out.stepped
        self._record = self._made(out.samples, out.health_lines, command,
                                  out.strip_force_n if out.stepped else None)
        self._events = ()
        return self._record

    def warm(self) -> None:
        """One throwaway step (ruling P19): `advance` of a copy of the state with the last
        accepted command (the command of the trim when there is none) in the sea of the next
        step. The result and the copy are not kept, so the run does not change (module
        docstring). Call it before the first real step, for example at the end of the start of
        a node: the first step of a process costs about 150 to 165 ms (the record of the gates,
        `docs/validation/plant_node.md`), and the next steps about 3 to 4 ms."""
        command = self._base if self._command is None else self._command
        self._sim.advance(self._state.copy(), command, sea=self._sea_now())

    def reset(self) -> StepRecord:
        """Epoch + 1, step 0, the state of the trim, the sea kept, the plant waits."""
        self._epoch += 1
        length_s = self._fade.length_s
        self._fade = Fade(None, self._fade.new, -length_s, length_s)
        self._start()
        return self._record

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
        if self._command is None:
            return False, (_WAITS, *self._events)
        waits = self.waits_for()
        if waits is not None:
            return False, (f"waits for the answer of step {waits}", *self._events)
        if not self._state.time_s - self._stamp_s <= self._timeout_s:
            return False, (_STALE, *self._events)
        return True, self._events

    def _made(self, samples: tuple[Sample, ...], health_lines: tuple[HealthLine, ...],
              command: Command,
              strip_force_n: NDArray[np.float64] | None = None) -> StepRecord:
        """The record of the present state; `command` is the command of the step that made it
        (the command of the trim at step 0)."""
        state = self._state
        active, notes = self._status()
        return StepRecord(
            epoch=self._epoch,
            step=state.steps,
            time_s=state.time_s,
            truth=_truth(state),
            actuators=MappingProxyType({str(h): state[h] for h in self._things}),
            command=MappingProxyType({c.name: float(v) for c, v in command.values.items()}),
            samples=samples,
            health_lines=health_lines,
            command_active=active,
            notes=notes,
            strip_force_n=strip_force_n,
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
