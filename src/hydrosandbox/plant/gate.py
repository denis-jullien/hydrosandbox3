"""The command gate of the plant (ROS node design 5.1, "Command gate"): the checks of one
command message before the plant uses it.

`checked` gives the command that the message makes, or the first refusal. The refusals are in
the order of `Refusal`: the epoch, the sequence, the names, the finite values, the age. A value
outside the limit of its actuator is not refused: the step limits it and writes a health line.
"""

from __future__ import annotations

import enum
import math
from dataclasses import dataclass

from hydrosandbox.handles import Control
from hydrosandbox.sim.actuators import Command

__all__ = ["CommandMessage", "Refusal", "checked"]


@dataclass(frozen=True)
class CommandMessage:
    """One command from the controller.

    - `stamp_s`: the sim time of the data that the command answers; a command of the fallback
      of the M7 stand-in has the time of the record that the stand-in used (ruling P8).
    - `epoch`: the epoch of the run that the command is for (a reset makes it larger).
    - `sequence`: the number of the message; it grows with each message of one epoch.
    - `answers_step`: the plant step that the command answers (lockstep); -1: none.
    - `names`, `values`: the control names and one value for each, in any order.
    """

    stamp_s: float
    epoch: int
    sequence: int
    answers_step: int
    names: tuple[str, ...]
    values: tuple[float, ...]


class Refusal(enum.Enum):
    OLD_EPOCH = "old epoch"
    OLD_SEQUENCE = "old sequence"
    NAMES = "names"
    NOT_FINITE = "not finite"
    TOO_OLD = "too old"


def checked(
    message: CommandMessage,
    *,
    epoch: int,
    last_sequence: int,
    now_s: float,
    timeout_s: float,
    base: Command,
) -> Command | Refusal:
    """`base` with each value of `message`, or the first refusal of `Refusal`.

    Refused: an epoch that is not `epoch`; a sequence that is not larger than `last_sequence`;
    names that are not the control names of `base`, each one time, or a count of values that
    differs from the count of names; a value that is not finite; a command with
    `now_s - stamp_s` larger than `timeout_s` (a stamp that is not finite is too old).
    """
    if message.epoch != epoch:
        return Refusal.OLD_EPOCH
    if message.sequence <= last_sequence:
        return Refusal.OLD_SEQUENCE
    wanted = {control.name for control in base.values}
    if (
        len(message.names) != len(message.values)
        or len(set(message.names)) != len(message.names)
        or set(message.names) != wanted
    ):
        return Refusal.NAMES
    if not all(math.isfinite(value) for value in message.values):
        return Refusal.NOT_FINITE
    if not now_s - message.stamp_s <= timeout_s:
        return Refusal.TOO_OLD
    command = base
    for name, value in zip(message.names, message.values, strict=True):
        command = command.with_(Control(name), value)
    return command
