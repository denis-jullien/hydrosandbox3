"""The M7 stand-in rule (ROS node design 5.3, 5.4 and 9): the logic of the M7 processor of the
boat between the plant and the controller, with no clock and no ROS.

`StandIn(run)` makes the state vector `x` of each controller instant (`state_due`), takes the
setpoints of the controller (`setpoint`) and gives the command for the plant (`command`). The
caller gives the times: the time of a record and the `now_s` of a setpoint are the same clock,
the sim time of the plant.

The rules:

- State: at each controller instant of the epoch of the record (a step whose index is a
  multiple of `round(controller_period_s / dt_s)`; step 0 also), one `StateOut` with
  `x[i] = scale * value of source` for each entry of `run.states`. A source is a name of
  `TRUTH_NAMES` (the truth of the record) or a key of the actuators of the record. The sequence
  of the states starts at 0 in each epoch and goes up by one for each state (the ROS `MpcState`
  has no sequence; design 5.3). A record of a step that has a state already gives None (a
  plant that waits gives the record of one step again).
- Fresh setpoint: its `state_seq` is the sequence of a state sent in this epoch and larger than
  that of the last fresh setpoint, `n_u` is the count of `run.controls`, `u` has `n_u` values
  or more and the first `n_u` values are finite. A setpoint with `status` not 0 is used and
  counted: no source. (The firmware counts it, because its monitor sees only the sequence, but
  sends its fallback for that tick: `fw/m7-rt/src/main.c` uses the MPC only when `status == 0`
  and `n_u == N_U`.)
- Stale: when the time from the last fresh setpoint is more than `STALE_S`. The stand-in checks
  it at each `command` (time of the record) and at each setpoint before it counts it (`now_s`).
  The times are compared in whole nanoseconds, so a gap of exactly 50 ms between two states
  of a 50 ms period is not stale.
- Fallback: at the start and when stale. It ends at the `RECOVER_COUNT`-th fresh setpoint in a
  row: each one not more than `STALE_S` after the one before it (the rule of the firmware
  monitor, `fw/common/include/fcs/setpoint_monitor.h`). A setpoint that is not fresh does not
  break the row. The fallback command is the command of the trim (`sim.command(trim)`; design
  9.3), because the firmware fallback gives zeros today.
- Command: out of fallback, the command of the trim with the value `scale * u[i]` for each
  entry of `run.controls`, from the last fresh setpoint; in fallback, the command of the trim.
  `answers_step` is the step of the newest state that a setpoint answered in this epoch, fresh
  or not (a `state_seq` that names no state of this epoch does not count); -1 before the first
  one. `stamp_s` is the time of that state (before the first one: the time of the record). So
  in lockstep the plant goes on only after the controller answered the instant (ruling P1).
  `epoch` is the epoch of the record; `sequence` starts at 0 in each epoch and goes up by one
  for each call.
- A record of a new epoch clears the stand-in: no state sent, no setpoint, fallback.

Limits: the ROS `MpcSetpoint` has no epoch, so a late setpoint of the old epoch whose
`state_seq` names a state of the new epoch is taken as an answer to that state. The states that
a fresh setpoint can still answer stay in memory until a fresh setpoint answers a newer state.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from hydrosandbox.handles import Control
from hydrosandbox.plant.core import StepRecord
from hydrosandbox.plant.gate import CommandMessage
from hydrosandbox.plant.run import Run

__all__ = ["RECOVER_COUNT", "STALE_S", "StandIn", "StateOut"]

STALE_S: Final = 0.050
"""The stale limit of a setpoint in s: `fw/m7-rt/Kconfig` `FCS_MPC_STALE_MS` (default 50)."""

RECOVER_COUNT: Final = 5
"""The count of fresh setpoints in a row that ends the fallback: `fw/m7-rt/Kconfig`
`FCS_MPC_RECOVER_COUNT` (default 5)."""


def _ns(time_s: float) -> int:
    """`time_s` in whole nanoseconds."""
    return round(time_s * 1e9)


@dataclass(frozen=True)
class StateOut:
    """The content of one `MpcState` and its sequence: `seq` (the sequence in the epoch), `t_ns`
    (the time of the record in ns), `x` (one value for each entry of `run.states`)."""

    seq: int
    t_ns: int
    x: tuple[float, ...]


@dataclass(frozen=True)
class _Sent:
    """A state that the stand-in sent: its sequence, and the step and the time of its record."""

    seq: int
    step: int
    time_s: float


class StandIn:
    """The M7 stand-in rule (module docstring)."""

    def __init__(self, run: Run) -> None:
        self._run = run
        sim = run.simulator
        self._period_steps = round(run.controller_period_s / sim.solve.dt_s)
        self._trim = sim.command(run.trim)
        self._names = tuple(control.name for control in self._trim.values)
        self._trim_values = tuple(self._trim.values.values())
        self._stale_ns = _ns(STALE_S)
        period_s = run.controller_period_s
        self._warning = (
            f"the stale limit {STALE_S:g} s is less than two periods ({period_s:g} s)"
            if self._stale_ns < 2 * _ns(period_s) else None)
        self._clear(0)

    def _clear(self, epoch: int) -> None:
        """The start of an epoch: no state sent, no setpoint, fallback."""
        self._epoch = epoch
        self._sent: dict[int, _Sent] = {}
        self._next_seq = 0
        self._last_step = -1
        self._used: _Sent | None = None
        self._values = self._trim_values
        self._answered: _Sent | None = None
        self._last_fresh_ns: int | None = None
        self._row = 0
        self._fallback = True
        self._sequence = 0

    @property
    def warning(self) -> str | None:
        """A text when `STALE_S` is less than two controller periods (design 9.4), else None."""
        return self._warning

    @property
    def in_fallback(self) -> bool:
        """True when `command` gives the command of the trim (module docstring)."""
        return self._fallback

    def state_due(self, record: StepRecord) -> StateOut | None:
        """The state of `record` at a controller instant that has no state yet, else None."""
        self._follow(record.epoch)
        if record.step % self._period_steps != 0 or record.step <= self._last_step:
            return None
        named = record.truth.named()
        x = tuple(
            entry.scale * (named[entry.source] if entry.source in named
                           else record.actuators[entry.source])
            for entry in self._run.states
        )
        sent = _Sent(self._next_seq, record.step, record.time_s)
        self._sent[sent.seq] = sent
        self._next_seq += 1
        self._last_step = record.step
        return StateOut(sent.seq, _ns(record.time_s), x)

    def setpoint(self, *, state_seq: int, u: Sequence[float], n_u: int, status: int,
                 now_s: float) -> None:
        """One `MpcSetpoint` that arrived at the time `now_s` (module docstring). `status` is not
        read: a setpoint with `status` not 0 is used (no source)."""
        del status
        sent = self._sent.get(state_seq)
        if sent is None:
            return
        if self._answered is None or sent.seq > self._answered.seq:
            self._answered = sent
        now_ns = _ns(now_s)
        self._age(now_ns)
        controls = self._run.controls
        fresh = ((self._used is None or sent.seq > self._used.seq)
                 and n_u == len(controls) and len(u) >= n_u
                 and all(math.isfinite(value) for value in u[:n_u]))
        if not fresh:
            return
        command = self._trim
        for entry, value in zip(controls, u[:n_u], strict=True):
            command = command.with_(Control(entry.control), entry.scale * float(value))
        self._values = tuple(command.values.values())
        self._used = sent
        self._sent = {seq: kept for seq, kept in self._sent.items() if seq > sent.seq}
        self._last_fresh_ns = now_ns
        self._row += 1
        if self._row >= RECOVER_COUNT:
            self._fallback = False

    def command(self, record: StepRecord) -> CommandMessage:
        """The command for the plant at the time of `record` (module docstring)."""
        self._follow(record.epoch)
        self._age(_ns(record.time_s))
        answered = self._answered
        message = CommandMessage(
            stamp_s=record.time_s if answered is None else answered.time_s,
            epoch=record.epoch,
            sequence=self._sequence,
            answers_step=-1 if answered is None else answered.step,
            names=self._names,
            values=self._trim_values if self._fallback else self._values,
        )
        self._sequence += 1
        return message

    def _follow(self, epoch: int) -> None:
        """Clear the stand-in for a record of a new epoch."""
        if epoch != self._epoch:
            self._clear(epoch)

    def _age(self, now_ns: int) -> None:
        """Go to fallback, with no fresh setpoint in the row, when stale at `now_ns`."""
        if self._last_fresh_ns is not None and now_ns - self._last_fresh_ns > self._stale_ns:
            self._fallback = True
            self._row = 0
