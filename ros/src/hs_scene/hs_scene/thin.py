"""The thinning of the scene node (design 6.1 and 6.3 of the live desk; moved from the tap of
the studio live layer). It thins by SIM time, not by arrival, because in lockstep one controller
period arrives at once.

Each time is compared in whole nanoseconds, the resolution of a `builtin_interfaces/Time`
stamp, so that 4 steps of 5 ms are 20 ms also with the rounding of a float.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

POSE_SIM_S = 0.020
"""The sim time between two poses (design 6.3, no source: one controller period of the default
run, `Run.controller_period_s`, ruling P18)."""
POSE_WALL_S = 0.020
"""The wall time between two poses, so at most 50 poses each second (design 6.3, no source)."""
BATCH_S = 0.1
"""The wall time between two batches of the plot channels (design 6.3, no source)."""
MOST_SAMPLES = 4000
"""The most samples of one channel in one batch (design 6.3, no source: 1 s of a 400 Hz sensor
in 0.1 s, so up to 10 times real time). Above, each k-th sample, with `thinned_by: k`."""


def _ns(seconds: float) -> int:
    return round(seconds * 1e9)


class PoseGate:
    """The newest record goes as a pose when `sim_s` of sim time AND `wall_s` of wall time
    passed since the last pose (design 6.3)."""

    def __init__(self, sim_s: float = POSE_SIM_S, wall_s: float = POSE_WALL_S) -> None:
        self.sim_s, self.wall_s = sim_s, wall_s
        self._last: tuple[float, float] | None = None

    def due(self, time_s: float, now_s: float, *, stopped: bool = False) -> bool:
        """True when the record of the sim time `time_s` goes as a pose at the wall time
        `now_s`; the gate then keeps these two times as those of the last pose.

        `stopped`: the plant makes no more records now (paused, waiting, or no record for a
        while): its last record goes when the wall time allows, also with less sim time, so
        the view shows the pose where the plant stopped. A sim time below that of the last pose
        (a new epoch) is due."""
        if self._last is not None:
            sim, wall = self._last
            if _ns(now_s - wall) < _ns(self.wall_s):
                return False
            if not stopped and 0 <= _ns(time_s - sim) < _ns(self.sim_s):
                return False
        self._last = (time_s, now_s)
        return True

    def reset(self) -> None:
        """Forget the last pose: the next record is due (a new epoch, a new craft)."""
        self._last = None


@dataclass(frozen=True)
class Batch:
    """The samples of one channel of one batch: the sim times (f8), the values (f4), and `k`
    of "each k-th sample" (1: each sample)."""

    channel: str
    times: NDArray[np.float64]
    values: NDArray[np.float32]
    thinned_by: int


class Batches:
    """The samples of the plot channels, sent in batches each `period_s` of wall time, with at
    most `cap` samples of one channel in one batch (design 6.3)."""

    def __init__(self, period_s: float = BATCH_S, cap: int = MOST_SAMPLES) -> None:
        self.period_s, self.cap = period_s, cap
        self._samples: dict[str, tuple[list[float], list[float]]] = {}
        self._flushed_s: float | None = None

    def add(self, channel: str, time_s: float, value: float) -> None:
        """Add one sample of the channel `channel`."""
        times, values = self._samples.setdefault(channel, ([], []))
        times.append(time_s)
        values.append(value)

    def flush(self, now_s: float) -> list[Batch] | None:
        """None when less than `period_s` passed since the last flush; else the batch of each
        channel that has samples, in the order of their first sample (an empty list when no
        channel has one). Above `cap` samples, the batch has each k-th sample (k the smallest
        whole number that gives at most `cap`), up to the newest one."""
        if self._flushed_s is not None and _ns(now_s - self._flushed_s) < _ns(self.period_s):
            return None
        self._flushed_s = now_s
        batches = []
        for channel, (times, values) in self._samples.items():
            if not times:
                continue
            k = max(1, math.ceil(len(times) / self.cap))
            start = (len(times) - 1) % k
            batches.append(Batch(channel, np.asarray(times[start::k], dtype=np.float64),
                                 np.asarray(values[start::k], dtype=np.float32), k))
        self._samples = {}
        return batches

    def clear(self) -> int:
        """Drop the samples that wait (a new epoch). The most samples of one channel that were
        dropped."""
        dropped = max((len(times) for times, _ in self._samples.values()), default=0)
        self._samples = {}
        return dropped


class Lost:
    """The steps that did not come: the gaps of the `step` field of `PlantTruth`."""

    def __init__(self) -> None:
        self._last: int | None = None

    def count(self, step: int) -> int:
        """The steps lost between the last step and `step`: 0 for the first step, for the next
        one, for the same step again (a waiting plant repeats step 0) and for a lower step (a
        new count starts there)."""
        last, self._last = self._last, step
        return 0 if last is None or step <= last else step - last - 1

    def reset(self) -> None:
        """Start the count again (a new epoch)."""
        self._last = None
