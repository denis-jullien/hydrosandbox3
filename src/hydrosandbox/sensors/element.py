"""The sample element of the sensors (sensors design, sections 3 and 6).

- `Status`: the status of a sample. The first three values are the firmware values 0, 1, 2.
- `Sample`: one time-stamped value of one sensor.
- `Clock`: the instants of a sensor in a step. It keeps no state.
- `DelayQueue`: the samples that wait for their time of availability.
- `NoiseSource`: white noise and a bias random walk, one independent stream for each name.
- `quantize`, `density_to_sigma`: two small helpers.

No number here has a source from a datasheet: each sensor gives its own numbers.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from enum import Enum
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.health import Kind

_TOLERANCE = 1e-12
"""One part in 1e12 on the clock index. No source: a setting. It stops a float error from moving
an instant that is on a step edge into the wrong step."""


class Status(Enum):
    """The status of a sample. `MEASURED`, `COASTING`, `ACQUIRING` are the firmware values 0, 1,
    2 of the tracker. `OK` and `INVALID` are for the sensors that have no tracker."""

    MEASURED = 0
    COASTING = 1
    ACQUIRING = 2
    OK = 3
    INVALID = 4


@dataclass(frozen=True)
class Sample:
    """One value of one sensor with its two times (s, from the start of the run).

    `t_sample_s` is the time of the measurement. `t_available_s` is the time when the value
    can be read: `t_sample_s` plus the delay. `reason` is the health kind that explains a status
    that is not good, or None."""

    sensor: str
    t_sample_s: float
    t_available_s: float
    value: Any
    status: Status
    reason: Kind | None = None


class Clock:
    """The instants `phase_s + k * period_s` for whole `k`. It keeps no state."""

    def __init__(self, period_s: float, phase_s: float = 0.0) -> None:
        if not period_s > 0.0:
            raise ValueError(f"Clock: give a period_s above 0, not {period_s!r}")
        self.period_s = float(period_s)
        self.phase_s = float(phase_s)

    def _index(self, t_s: float) -> int:
        """The first `k` with `phase + k * period` at or after `t_s` (to the tolerance)."""
        return math.ceil((t_s - self.phase_s) / self.period_s - _TOLERANCE)

    def times(self, t_start_s: float, t_end_s: float) -> tuple[float, ...]:
        """The instants with `t_start_s <= t < t_end_s`. The same edge gives the same `k` in
        both steps, so no instant is lost or doubled."""
        return tuple(
            self.phase_s + k * self.period_s
            for k in range(self._index(t_start_s), self._index(t_end_s))
        )


class DelayQueue:
    """Samples that wait for their time of availability. `release` removes what it gives."""

    def __init__(self) -> None:
        self._samples: list[Sample] = []

    def push(self, sample: Sample) -> None:
        """Add one sample."""
        self._samples.append(sample)

    def release(self, t_start_s: float, t_end_s: float) -> tuple[Sample, ...]:
        """Remove and give the samples with `t_start_s <= t_available_s < t_end_s`, in order of
        `t_available_s` (a tie: by `t_sample_s`)."""
        due = [s for s in self._samples if t_start_s <= s.t_available_s < t_end_s]
        self._samples = [s for s in self._samples if not t_start_s <= s.t_available_s < t_end_s]
        due.sort(key=lambda s: (s.t_available_s, s.t_sample_s))
        return tuple(due)

    def copy(self) -> DelayQueue:
        """A queue with the same samples. The samples are immutable."""
        other = DelayQueue()
        other._samples = list(self._samples)
        return other


class NoiseSource:
    """One noise stream. The stream name is part of the seed (`SeedSequence` with the seed and
    the bytes of the name as entropy), so two streams are independent."""

    def __init__(self, seed: int, stream: str) -> None:
        entropy = [int(seed), *stream.encode("utf-8")]
        self._rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy)))
        self._bias = 0.0

    def white(self, sigma: float, size: int | tuple[int, ...] = ()) -> NDArray[np.float64]:
        """Normal noise with standard deviation `sigma`; an array of shape `size`."""
        return np.asarray(self._rng.normal(0.0, sigma, size), dtype=np.float64)

    def uniform(self) -> float:
        """One number from 0 to 1, each as likely."""
        return float(self._rng.random())

    def walk(self, sigma_per_sqrt_s: float, dt_s: float) -> float:
        """One step of a bias random walk. It keeps its value. Give the new value."""
        self._bias += sigma_per_sqrt_s * math.sqrt(dt_s) * float(self._rng.normal())
        return self._bias

    def copy(self) -> NoiseSource:
        """A source with the same stream position and the same bias."""
        return copy.deepcopy(self)


def quantize(value: float, quantum: float) -> float:
    """The multiple of `quantum` nearest to `value`."""
    return round(value / quantum) * quantum


def density_to_sigma(density: float, bandwidth_hz: float) -> float:
    """The standard deviation of noise with a density (unit per sqrt(Hz)) in a bandwidth."""
    return density * math.sqrt(bandwidth_hz)
