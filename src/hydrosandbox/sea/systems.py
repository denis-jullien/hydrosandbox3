"""The recipe of one system of a sea: a wind sea or a swell.

The records hold what the user gives. `resolved()` gives the full numbers that the synthesis
uses. Period relations: dnv2010 3.5.5.4 and 3.5.5.5.
"""

from __future__ import annotations

import math
from dataclasses import KW_ONLY, dataclass, field
from typing import ClassVar

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import spectrum

# Number of components, designer: 25 frequencies with a spreading, 100 for a long-crested
# system (the spreading gives the other directions their own components).
_FREQUENCIES_SPREAD = 25
_FREQUENCIES_LONG_CRESTED = 100
# Band of the components in w_p. Upper limit 4 w_p: dnv2010 3.3.3.3. Lower limit 0.5 w_p: designer
# (no source; faltinsen2005 3.3 gives about pi/T2 for a Pierson-Moskowitz spectrum).
_LOW_RATIO = 0.5
_HIGH_RATIO = 4.0
# Bisection for the peak period from a mean period (`_peak_period_and_factor`): designer, no
# source. The stop is an interval of 1e-13 times the mean period (about 450 fp64 steps, so fp64
# can still halve it). The start interval [T, 2 T] gets there in about 43 halvings; 200 is a
# guard only.
_BISECTION_LIMIT = 200
_BISECTION_TOLERANCE = 1e-13


def band_limits(significant_height_m: float, peak_period_s: float) -> tuple[float, float]:
    """Give (0.5 w_p, min(4 w_p, sqrt(2 g / Hs))) in rad/s.

    The upper limit sqrt(2 g / Hs) is the cut-off of dnv2010 3.3.2.4 for the second-order model.
    It is used here so that the same components stay valid for a second-order sea later.
    """
    w_p = 2.0 * math.pi / peak_period_s
    high = min(_HIGH_RATIO * w_p, math.sqrt(2.0 * spectrum.G_MS2 / significant_height_m))
    return _LOW_RATIO * w_p, high


@dataclass(frozen=True)
class Resolved:
    """The full numbers of one system, made by `resolved()` from checked fields."""

    kind: str
    significant_height_m: float
    peak_period_s: float
    peak_factor: float
    peak_factor_given: bool
    toward_rad: float
    s_max: float | None
    frequencies: int
    directions: int


def check_from_deg(owner: str, value: object, site: str) -> float:
    """`value` as a compass direction `from_deg` in [-360, 360]."""
    from_deg = check_real(owner, "from_deg", value, site)
    if not -360.0 <= from_deg <= 360.0:
        raise refused(
            owner, f"from_deg={from_deg:g} must be in [-360, 360]", site, field="from_deg"
        )
    return from_deg


def toward_from_deg(from_deg: float) -> float:
    """Where a wave goes, from north, positive to the east, in [0, 2 pi), for a wave that comes
    from the compass direction `from_deg`."""
    angle = math.radians(from_deg + 180.0) % (2.0 * math.pi)
    return 0.0 if angle >= 2.0 * math.pi else angle


def _check_count(owner: str, label: str, value: object, site: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise refused(owner, f"{label}={value!r} must be an int >= 1", site, field=label)
    return value


@dataclass(frozen=True)
class _System:
    """Fields and checks of `WindSea` and `Swell`. A subclass gives `kind` and `s_max`."""

    kind: ClassVar[str]

    significant_height_m: float
    peak_period_s: float | None = None
    _: KW_ONLY
    from_deg: float
    mean_period_s: float | None = None  # T1
    zero_crossing_period_s: float | None = None  # Tz
    peak_factor: float | None = None
    s_max: float | None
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
        put(self, "from_deg", check_from_deg(owner, self.from_deg, site))
        if self.peak_factor is not None:
            gamma = check_real(owner, "peak_factor", self.peak_factor, site)
            if not 1.0 <= gamma < 7.0:
                raise refused(
                    owner, f"peak_factor={gamma:g} must be in [1, 7)", site, field="peak_factor"
                )
            put(self, "peak_factor", gamma)
        if self.s_max is not None:
            put(self, "s_max", check_positive(owner, "s_max", self.s_max, site))
        if self.frequencies is not None:
            put(self, "frequencies", _check_count(owner, "frequencies", self.frequencies, site))
        put(self, "directions", _check_count(owner, "directions", self.directions, site))
        peak_period_s, _ = self._peak_period_and_factor()
        low, high = band_limits(self.significant_height_m, peak_period_s)
        if not high > low:
            raise refused(
                owner,
                f"peak_period_s={peak_period_s:g} is too short for significant_height_m="
                f"{self.significant_height_m:g}: sqrt(2 g / Hs) is below 0.5 w_p",
                site,
                field="peak_period_s",
            )

    @property
    def toward_rad(self) -> float:
        """Where the waves go, from north, positive to the east, in [0, 2 pi)."""
        return toward_from_deg(self.from_deg)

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
        # No peak factor: gamma follows Hs and Tp (dnv2010 3.5.5.5), Tp follows gamma. Solve
        # g(Tp) = Tp ratio(gamma(Hs, Tp)) - T = 0 by bisection on [T, 2 T]. Numerical method of the
        # designer. The rule of dnv2010 3.5.5.5 jumps at Tp / sqrt(Hs) = 3.6, so g may jump over
        # zero; there the residual is below 1e-4 T.
        low, high = mean, 2.0 * mean

        def residual(tp: float) -> float:
            return tp * spectrum.period_ratios(spectrum.peak_factor(height, tp))[index] - mean

        for _ in range(_BISECTION_LIMIT):
            if high - low <= _BISECTION_TOLERANCE * mean:
                break
            middle = 0.5 * (low + high)
            if residual(middle) < 0.0:
                low = middle
            else:
                high = middle
        tp = 0.5 * (low + high)
        return tp, spectrum.peak_factor(height, tp)


@dataclass(frozen=True)
class WindSea(_System):
    """A wind sea: JONSWAP with a spreading, default s_max 10 (goda1978 eq. 17, wind waves)."""

    kind: ClassVar[str] = "wind sea"
    s_max: float | None = field(default=10.0, kw_only=True)


@dataclass(frozen=True)
class Swell(_System):
    """A swell: JONSWAP with a narrower spreading, default s_max 25 (goda1978 eq. 17,
    swell with short to medium decay distance; 75 for a long decay distance; the default is the
    designer's choice)."""

    kind: ClassVar[str] = "swell"
    s_max: float | None = field(default=25.0, kw_only=True)
