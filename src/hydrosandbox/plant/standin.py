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
  `TRUTH_NAMES` (the truth of the record), a key of the actuators of the record, or
  `"<control>.applied"` (the value of `<control>` in the command of the record,
  `record.command`). A record of
  a step that has a state already gives None (a plant that waits gives the record of one step
  again).
- Sequence: the sequence of a state is the index of its controller instant in the epoch,
  `record.step // period_steps` (ROS controller design 6.1 item 2). The ROS `MpcState` has no
  sequence (ROS node design 5.3): a controller computes the same number from the `t_ns` of the
  state and the controller period, `round(t_ns / period_ns)`. So a record that the caller drops,
  or a state that the transport loses, makes a gap in the sequence, not an offset; and a
  controller that starts after step 0 names the right states.
- Fresh setpoint (an advance of the firmware monitor): its `state_seq` is the sequence of a
  state sent in this epoch and larger than that of the last fresh setpoint, and the values
  `u[:n_u]` are finite. A fresh setpoint resets the stale timer and counts in the row of
  `RECOVER_COUNT`. It is used only when, also, `status == 0`, `n_u` is the count of
  `run.controls` and `u` has `n_u` values or more. A fresh setpoint that is not used gives the
  fallback command until the next fresh setpoint. This mirrors the firmware (repository
  `fcs-poc-software` at 86d15a9): the monitor `fw/common/src/setpoint_monitor.c` lines 15-38
  sees only the sequence, so a setpoint with `status` not 0 or another `n_u` resets its timer
  and counts in its row; `fw/m7-rt/src/main.c` lines 99-113 use the setpoint only when
  `fresh && sp.status == 0 && sp.n_u == N_U`, else `fallback_compute`. The firmware does not
  check that the values are finite; the stand-in does not count a setpoint with a value that
  is not finite (the rule of the plan, no source in the firmware).
- Stale: when the time from the last fresh setpoint is more than `stale_s`
  (`run.stale_periods * run.controller_period_s`; the firmware has `FCS_MPC_STALE_MS` 50). The
  stand-in checks it at each `command` (time of the record) and at each setpoint before it
  counts it (`now_s`). The times are compared in whole nanoseconds, so a gap of exactly the
  limit is not stale.
- Recovery: at the start and when stale, the stand-in recovers. The recovery ends at the
  `RECOVER_COUNT`-th fresh setpoint in a row: each one not more than `stale_s` after the one
  before it (`setpoint_monitor.c` lines 23-38). A setpoint that is not fresh does not break
  the row.
- Fallback (`in_fallback`, the mode of the firmware): while the stand-in recovers, or when the
  last fresh setpoint is not used. The fallback command is the command of the trim
  (`sim.command(trim)`; design 9.3), because the firmware fallback gives zeros today.
- Command: out of fallback, the command of the trim with the value `scale * u[i]` for each
  entry of `run.controls`, from the last fresh setpoint; `stamp_s` is the time of the state
  that this setpoint answers. In fallback, the command of the trim; `stamp_s` is the time of
  the record (a new decision of the stand-in, ruling P8). `answers_step` is the step of the
  newest state that a setpoint answered in this epoch, fresh or not (a `state_seq` that names
  no state of this epoch does not count); -1 before the first one (ruling P1). So in lockstep
  the plant goes on only after the controller answered the instant. `epoch` is the epoch of
  the record; `sequence` starts at 0 in each epoch and goes up by one for each call.
- A record of a new epoch clears the stand-in: no state sent, no setpoint, fallback.

Limits: the ROS `MpcSetpoint` has no epoch, so a late setpoint of the old epoch whose
`state_seq` names a state of the new epoch is taken as an answer to that state. The states that
a fresh setpoint can still answer stay in memory until a fresh setpoint answers a newer state.
The first value that the firmware monitor reads is not an advance (it can be left from before a
reset); the stand-in knows each state that it sent, so its first fresh setpoint counts.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from hydrosandbox.handles import Control
from hydrosandbox.plant.core import StepRecord
from hydrosandbox.plant.gate import CommandMessage
from hydrosandbox.plant.run import Run

__all__ = ["RECOVER_COUNT", "StandIn", "StateOut"]

RECOVER_COUNT: Final = 5
"""The count of fresh setpoints in a row that ends the fallback: `fw/m7-rt/Kconfig`
`FCS_MPC_RECOVER_COUNT` (default 5)."""


_APPLIED: Final = ".applied"


def _value(record: StepRecord, named: Mapping[str, float], source: str) -> float:
    """The value of a state source in `record` (`StateEntry`); `named` is
    `record.truth.named()`."""
    if source in named:
        return named[source]
    if source.endswith(_APPLIED):
        return record.command[source.removesuffix(_APPLIED)]
    return record.actuators[source]


def _ns(time_s: float) -> int:
    """`time_s` in whole nanoseconds."""
    return round(time_s * 1e9)


@dataclass(frozen=True)
class StateOut:
    """The content of one `MpcState` and its sequence: `seq` (the index of the controller instant
    in the epoch), `t_ns` (the time of the record in ns), `x` (one value for each entry of
    `run.states`)."""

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
        self._stale_s = run.stale_periods * run.controller_period_s
        self._stale_ns = _ns(self._stale_s)
        self._clear(0)

    def _clear(self, epoch: int) -> None:
        """The start of an epoch: no state sent, no setpoint, fallback."""
        self._epoch = epoch
        self._sent: dict[int, _Sent] = {}  # by sequence
        self._last_step = -1
        self._fresh: _Sent | None = None  # the state of the last fresh setpoint
        self._used = False  # the last fresh setpoint is used
        self._values = self._trim_values
        self._answered: _Sent | None = None
        self._last_fresh_ns: int | None = None
        self._row = 0
        self._recovers = True
        self._sequence = 0

    @property
    def stale_s(self) -> float:
        """The stale limit in s: `stale_periods * controller_period_s` of the run."""
        return self._stale_s

    @property
    def in_fallback(self) -> bool:
        """True when `command` gives the command of the trim: the stand-in recovers, or the last
        fresh setpoint is not used (module docstring)."""
        return self._recovers or not self._used

    def state_due(self, record: StepRecord) -> StateOut | None:
        """The state of `record` at a controller instant that has no state yet, else None."""
        self._follow(record.epoch)
        if record.step % self._period_steps != 0 or record.step <= self._last_step:
            return None
        named = record.truth.named()
        x = tuple(entry.scale * _value(record, named, entry.source) for entry in self._run.states)
        sent = _Sent(record.step // self._period_steps, record.step, record.time_s)
        self._sent[sent.seq] = sent
        self._last_step = record.step
        return StateOut(sent.seq, _ns(record.time_s), x)

    def setpoint(self, *, state_seq: int, u: Sequence[float], n_u: int, status: int,
                 now_s: float) -> None:
        """One `MpcSetpoint` that arrived at the time `now_s` (module docstring)."""
        sent = self._sent.get(state_seq)
        if sent is None:
            return
        if self._answered is None or sent.seq > self._answered.seq:
            self._answered = sent
        now_ns = _ns(now_s)
        self._age(now_ns)
        # `_sent` holds only the states after the last fresh setpoint (below), so `sent` is
        # newer than the state of the last fresh setpoint.
        if not all(math.isfinite(value) for value in u[:n_u]):
            return
        controls = self._run.controls
        self._used = status == 0 and n_u == len(controls) and len(u) >= n_u
        if self._used:
            command = self._trim
            for entry, value in zip(controls, u[:n_u], strict=True):
                command = command.with_(Control(entry.control), entry.scale * float(value))
            self._values = tuple(command.values.values())
        self._fresh = sent
        self._sent = {seq: kept for seq, kept in self._sent.items() if seq > sent.seq}
        self._last_fresh_ns = now_ns
        self._row += 1
        if self._row >= RECOVER_COUNT:
            self._recovers = False

    def command(self, record: StepRecord) -> CommandMessage:
        """The command for the plant at the time of `record` (module docstring)."""
        self._follow(record.epoch)
        self._age(_ns(record.time_s))
        answered, fresh = self._answered, self._fresh
        if fresh is None or self.in_fallback:
            stamp_s, values = record.time_s, self._trim_values
        else:
            stamp_s, values = fresh.time_s, self._values
        message = CommandMessage(
            stamp_s=stamp_s,
            epoch=record.epoch,
            sequence=self._sequence,
            answers_step=-1 if answered is None else answered.step,
            names=self._names,
            values=values,
        )
        self._sequence += 1
        return message

    def _follow(self, epoch: int) -> None:
        """Clear the stand-in for a record of a new epoch."""
        if epoch != self._epoch:
            self._clear(epoch)

    def _age(self, now_ns: int) -> None:
        """Start the recovery, with no fresh setpoint in the row, when stale at `now_ns`."""
        if self._last_fresh_ns is not None and now_ns - self._last_fresh_ns > self._stale_ns:
            self._recovers = True
            self._row = 0
