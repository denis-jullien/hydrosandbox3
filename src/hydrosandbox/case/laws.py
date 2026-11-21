"""Laws: a value in time, for the motion and the angles of a prescribed case.

A law is a small frozen record. `law_values(law, time_s)` gives its values at the times
`time_s`. A plain number is a law that holds its value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise
from typing import cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_items, check_positive, check_real, refused
from hydrosandbox._site import caller_site


@dataclass(frozen=True)
class Hold:
    """A value that does not change."""

    value: float
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", check_real("Hold", "value", self.value, self.declared_at))


@dataclass(frozen=True)
class Sine:
    """`mean + amplitude * sin(2 pi frequency_hz t + phase_rad)`."""

    mean: float
    amplitude: float
    frequency_hz: float
    phase_rad: float = 0.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        for label in ("mean", "amplitude", "phase_rad"):
            object.__setattr__(self, label, check_real("Sine", label, getattr(self, label), site))
        frequency = check_positive("Sine", "frequency_hz", self.frequency_hz, site)
        object.__setattr__(self, "frequency_hz", frequency)


@dataclass(frozen=True)
class Step:
    """`before` for `t < at_s`, `after` from `t >= at_s`."""

    before: float
    after: float
    at_s: float
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        for label in ("before", "after", "at_s"):
            value = check_real("Step", label, getattr(self, label), self.declared_at)
            object.__setattr__(self, label, value)


@dataclass(frozen=True)
class Samples:
    """Values at the times `time_s` (they increase), linear between two samples. Before the
    first time the law holds the first value; after the last time, the last value."""

    time_s: tuple[float, ...]
    values: tuple[float, ...]
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        times = check_items("Samples", "time_s", self.time_s, None, site)
        values = check_items("Samples", "values", self.values, len(times), site)
        if not times:
            raise refused("Samples", "time_s has no items, give one or more", site, field="time_s")
        time_s = tuple(check_real("Samples", "time_s", item, site) for item in times)
        if any(b <= a for a, b in pairwise(time_s)):
            raise refused("Samples", "time_s must increase", site, field="time_s")
        object.__setattr__(self, "time_s", time_s)
        object.__setattr__(
            self, "values", tuple(check_real("Samples", "values", item, site) for item in values)
        )


Law = Hold | Sine | Step | Samples
"""A value in time."""

LAWS: tuple[type, ...] = (Hold, Sine, Step, Samples)
"""The law records, for the checks of a case."""


def law_values(law: Law | float, time_s: NDArray[np.float64]) -> NDArray[np.float64]:
    """The values of `law` at the times `time_s`, same shape."""
    t = np.asarray(time_s, dtype=np.float64)
    match law:
        case Hold():
            return np.full_like(t, law.value)
        case Sine():
            return law.mean + law.amplitude * np.sin(
                2.0 * np.pi * law.frequency_hz * t + law.phase_rad
            )
        case Step():
            return np.where(t >= law.at_s, law.after, law.before)
        case Samples():
            return np.interp(t, law.time_s, law.values)
        case _:
            return np.full_like(t, float(cast(float, law)))


def is_zero(law: Law | float) -> bool:
    """True when `law` is 0 at all times."""
    match law:
        case Hold():
            return law.value == 0.0
        case Sine():
            return law.mean == 0.0 and law.amplitude == 0.0
        case Step():
            return law.before == 0.0 and law.after == 0.0
        case Samples():
            return all(value == 0.0 for value in law.values)
        case _:
            return float(law) == 0.0
