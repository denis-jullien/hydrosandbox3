"""The recipe of one wave system: a wind sea or a swell.

The records hold what the user gives. `resolved()` gives the full numbers that the synthesis
uses. Period relations: dnv2010 3.5.5.4 and 3.5.5.5.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field
from typing import ClassVar, cast

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import spectrum

# Number of components, designer: 25 frequencies with a spreading, 100 for a long-crested
# system (the spreading gives the other directions their own components).
_FREQUENCIES_SPREAD = 25
_FREQUENCIES_LONG_CRESTED = 100
# Start value of the peak factor for the mean-period iteration: the dnv2010 3.5.5.1 mean value.
_GAMMA_START = 3.3
_ITERATION_LIMIT = 100
_ITERATION_TOLERANCE_S = 1e-12


class _Unset:
    """Marker: `s_max` was not given, so the class default holds (None is a real value)."""


_UNSET = cast(float, _Unset())


@dataclass(frozen=True)
class Resolved:
    """The full numbers of one system. All checked."""

    kind: str
    significant_height_m: float
    peak_period_s: float
    peak_factor: float
    peak_factor_given: bool
    toward_rad: float
    s_max: float | None
    frequencies: int
    directions: int


def _check_count(owner: str, label: str, value: object, site: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise refused(owner, f"{label}={value!r} must be an int >= 1", site, field=label)
    return value


@dataclass(frozen=True)
class _System:
    """Fields and checks of `WindSea` and `Swell`. A subclass gives `kind` and `default_s_max`."""

    kind: ClassVar[str]
    default_s_max: ClassVar[float]

    significant_height_m: float
    peak_period_s: float | None = None
    _: KW_ONLY
    from_deg: float
    mean_period_s: float | None = None  # T1
    zero_crossing_period_s: float | None = None  # Tz
    peak_factor: float | None = None
    s_max: float | None = _UNSET
    frequencies: int | None = None
    directions: int = 9
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, type(self).__name__
        put = object.__setattr__
        put(
            self,
            "significant_height_m",
            check_positive(owner, "significant_height_m", self.significant_height_m, site),
        )
        periods = {
            "peak_period_s": self.peak_period_s,
            "mean_period_s": self.mean_period_s,
            "zero_crossing_period_s": self.zero_crossing_period_s,
        }
        given = [label for label, value in periods.items() if value is not None]
        if len(given) != 1:
            raise refused(
                owner,
                "give exactly one period of peak_period_s, mean_period_s and "
                f"zero_crossing_period_s, not {len(given)}",
                site,
                field="period",
            )
        put(self, given[0], check_positive(owner, given[0], periods[given[0]], site))
        from_deg = check_real(owner, "from_deg", self.from_deg, site)
        if not -360.0 <= from_deg <= 360.0:
            raise refused(
                owner, f"from_deg={from_deg:g} must be in [-360, 360]", site, field="from_deg"
            )
        put(self, "from_deg", from_deg)
        if self.peak_factor is not None:
            gamma = check_real(owner, "peak_factor", self.peak_factor, site)
            if not 1.0 <= gamma < 7.0:
                raise refused(
                    owner, f"peak_factor={gamma:g} must be in [1, 7)", site, field="peak_factor"
                )
            put(self, "peak_factor", gamma)
        if self.s_max is _UNSET:
            put(self, "s_max", self.default_s_max)
        elif self.s_max is not None:
            put(self, "s_max", check_positive(owner, "s_max", self.s_max, site))
        if self.frequencies is not None:
            put(self, "frequencies", _check_count(owner, "frequencies", self.frequencies, site))
        put(self, "directions", _check_count(owner, "directions", self.directions, site))

    @property
    def toward_rad(self) -> float:
        """Where the waves go, from north, positive to the east, in [0, 2 pi)."""
        angle = math.radians(self.from_deg + 180.0) % (2.0 * math.pi)
        return 0.0 if angle >= 2.0 * math.pi else angle

    def resolved(self) -> Resolved:
        """The checked fields as full numbers: the peak period, the peak factor, the counts."""
        peak_period_s, gamma = self._peak_period_and_factor()
        frequencies = self.frequencies
        if frequencies is None:
            frequencies = _FREQUENCIES_LONG_CRESTED if self.s_max is None else _FREQUENCIES_SPREAD
        return Resolved(
            kind=self.kind,
            significant_height_m=self.significant_height_m,
            peak_period_s=peak_period_s,
            peak_factor=gamma,
            peak_factor_given=self.peak_factor is not None,
            toward_rad=self.toward_rad,
            s_max=self.s_max,
            frequencies=frequencies,
            directions=1 if self.s_max is None else self.directions,
        )

    def _peak_period_and_factor(self) -> tuple[float, float]:
        height = self.significant_height_m
        if self.peak_period_s is not None:
            tp = self.peak_period_s
            return tp, self.peak_factor if self.peak_factor is not None else spectrum.peak_factor(
                height, tp
            )
        # period_ratios gives (Tz/Tp, T1/Tp). Source: dnv2010 3.5.5.4.
        index, mean = (
            (1, self.mean_period_s)
            if self.mean_period_s is not None
            else (0, self.zero_crossing_period_s)
        )
        assert mean is not None
        if self.peak_factor is not None:
            return mean / spectrum.period_ratios(self.peak_factor)[index], self.peak_factor
        # No peak factor: gamma follows Hs and Tp (dnv2010 3.5.5.5), Tp follows gamma. Iterate.
        gamma, tp = _GAMMA_START, math.inf
        for _ in range(_ITERATION_LIMIT):
            new_tp = mean / spectrum.period_ratios(gamma)[index]
            gamma = spectrum.peak_factor(height, new_tp)
            if abs(new_tp - tp) < _ITERATION_TOLERANCE_S:
                return new_tp, gamma
            tp = new_tp
        raise refused(
            type(self).__name__,
            "the peak period from the mean period does not settle, give peak_factor",
            self.declared_at,
            field="peak_factor",
        )


@dataclass(frozen=True)
class WindSea(_System):
    """A wind sea: JONSWAP with a spreading, default s_max 10 (designer)."""

    kind: ClassVar[str] = "wind sea"
    default_s_max: ClassVar[float] = 10.0


@dataclass(frozen=True)
class Swell(_System):
    """A swell: JONSWAP with a narrower spreading, default s_max 25 (designer)."""

    kind: ClassVar[str] = "swell"
    default_s_max: ClassVar[float] = 25.0
