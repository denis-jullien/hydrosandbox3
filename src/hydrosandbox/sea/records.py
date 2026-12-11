"""A row of a sea record (total, wind sea, swells) and the step from the row to a sea.

The readers of the files are in `record_files`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import KW_ONLY, dataclass, field
from datetime import UTC, datetime
from typing import Any

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea.sea import Sea
from hydrosandbox.sea.spreading import s_max_from_spread
from hydrosandbox.sea.systems import Swell, WindSea

_WIND_NOTE = "wind sea: the peak period of the total (the record has no period of the wind sea)"


@dataclass(frozen=True)
class Partition:
    """The numbers of one part of a sea state: the total, the wind sea or one swell.

    `mean_period_s` is T1 (Tm01). `zero_crossing_period_s` is Tz (Tm02).
    """

    significant_height_m: float
    _: KW_ONLY
    from_deg: float | None = None
    peak_period_s: float | None = None
    mean_period_s: float | None = None
    zero_crossing_period_s: float | None = None
    spread_deg: float | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Partition"
        put = object.__setattr__
        height = check_real(owner, "significant_height_m", self.significant_height_m, site)
        if height < 0.0:
            raise refused(
                owner,
                f"significant_height_m={height:g} must be >= 0",
                site,
                field="significant_height_m",
            )
        put(self, "significant_height_m", height)
        if self.from_deg is not None:
            origin = check_real(owner, "from_deg", self.from_deg, site)
            if not 0.0 <= origin <= 360.0:
                raise refused(
                    owner, f"from_deg={origin:g} must be in [0, 360]", site, field="from_deg"
                )
            put(self, "from_deg", origin)
        for label in (
            "peak_period_s",
            "mean_period_s",
            "zero_crossing_period_s",
            "spread_deg",
        ):
            value = getattr(self, label)
            if value is not None:
                put(self, label, check_positive(owner, label, value, site))

    def _period(self) -> dict[str, Any]:
        """The period that a system takes: the peak period, else T1, else Tz."""
        if self.peak_period_s is not None:
            return {"peak_period_s": self.peak_period_s}
        if self.mean_period_s is not None:
            return {"mean_period_s": self.mean_period_s}
        if self.zero_crossing_period_s is not None:
            return {"zero_crossing_period_s": self.zero_crossing_period_s}
        return {}


def _spread(partition: Partition, source: str) -> dict[str, Any]:
    """The `s_max` of a partition with a spread. A partition with no spread gives the default
    of the class.

    Ruling of the plan: the spread is read as the spread of innocenti2021 eq. A4 at the spectral
    peak, so S = S_max at the peak (goda1978 eq. 15). The document of Puertos del Estado does not
    say how the buoy computes it.
    """
    if partition.spread_deg is None:
        return {}
    try:
        return {"s_max": s_max_from_spread(partition.spread_deg)}
    except ValueError as error:
        raise refused("Record", f"spread_deg={partition.spread_deg:g}: {error}", source) from None


def _lacks(part: Partition, period: Mapping[str, float]) -> list[str]:
    """What a partition lacks to make a system: "no period", "no direction"."""
    return [
        f"no {text}"
        for text, missing in (("period", not period), ("direction", part.from_deg is None))
        if missing
    ]


def _system(
    kind: type[WindSea | Swell], part: Partition, period: Mapping[str, float], source: str
) -> WindSea | Swell:
    """The system of a complete partition (`_lacks` gives no text) with the given period."""
    assert part.from_deg is not None
    return kind(
        part.significant_height_m,
        from_deg=part.from_deg,
        **period,
        **_spread(part, source),
        declared_at=source,
    )


@dataclass(frozen=True)
class Record:
    """One row of a sea record: the total, the wind sea and the swells at one time.

    A swell whose height is the null value is not in `swells`. `swell_numbers` gives the number
    of the column group in the file for each swell (default 1, 2, ...). `source` is the file name
    and the line, `"name.csv:3"`.
    """

    time_utc: datetime
    total: Partition | None
    wind_sea: Partition | None
    swells: tuple[Partition, ...]
    source: str
    _: KW_ONLY
    swell_numbers: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        site, owner = self.source, "Record"
        put = object.__setattr__
        if not isinstance(self.time_utc, datetime) or self.time_utc.utcoffset() is None:
            raise refused(owner, "time_utc must be a datetime with a time zone", site)
        put(self, "time_utc", self.time_utc.astimezone(UTC))
        for label, part in (("total", self.total), ("wind_sea", self.wind_sea)):
            if part is not None and not isinstance(part, Partition):
                raise refused(owner, f"{label} must be a Partition or None", site, field=label)
        if not isinstance(self.swells, tuple | list) or not all(
            isinstance(part, Partition) for part in self.swells
        ):
            raise refused(owner, "swells must be a tuple of Partitions", site, field="swells")
        put(self, "swells", tuple(self.swells))
        numbers = (
            tuple(self.swell_numbers) if isinstance(self.swell_numbers, tuple | list) else None
        )
        if numbers == ():
            numbers = tuple(range(1, len(self.swells) + 1))
        if (
            numbers is None
            or len(numbers) != len(self.swells)
            or not all(isinstance(n, int) and not isinstance(n, bool) and n >= 1 for n in numbers)
        ):
            raise refused(
                owner,
                "swell_numbers needs one int >= 1 for each swell",
                site,
                field="swell_numbers",
            )
        put(self, "swell_numbers", numbers)

    # systems ---------------------------------------------------------------------------------

    def _make_systems(
        self, drop_incomplete: bool
    ) -> tuple[tuple[WindSea | Swell, ...], bool, tuple[str, ...]]:
        """Give the systems, whether the wind sea took the peak period of the total, and the
        partitions that were left out as incomplete ("swell 1 (no period)")."""
        wind = self.wind_sea
        largest = wind is not None and all(
            wind.significant_height_m >= swell.significant_height_m for swell in self.swells
        )
        total_peak = None if self.total is None else self.total.peak_period_s
        parts: list[tuple[str, Partition | None]] = [("wind sea", wind)]
        parts += [
            (f"swell {number}", swell)
            for number, swell in zip(self.swell_numbers, self.swells, strict=True)
        ]
        systems: list[WindSea | Swell] = []
        incomplete: list[str] = []
        left_out: list[str] = []
        inherited = False
        for label, part in parts:
            if part is None or part.significant_height_m == 0.0:
                continue
            period = part._period()
            took_total = False
            # The wind sea takes the peak period of the total when it has none and is the largest
            # partition: designer (design 6.2); no source.
            if not period and label == "wind sea" and largest and total_peak is not None:
                period, took_total = {"peak_period_s": total_peak}, True
            lacks = _lacks(part, period)
            if lacks:
                incomplete.append(f"{label}: " + ", ".join(lacks))
                left_out.append(f"{label} ({', '.join(lacks)})")
                continue
            kind = WindSea if label == "wind sea" else Swell
            systems.append(_system(kind, part, period, self.source))
            inherited = inherited or took_total
        if incomplete and not drop_incomplete:
            raise refused(
                "Record",
                "; ".join(incomplete) + ". Give drop_incomplete=True to leave them out, "
                "or split=False to use the total",
                self.source,
            )
        return tuple(systems), inherited, tuple(left_out)

    def systems(self, *, drop_incomplete: bool = False) -> tuple[WindSea | Swell, ...]:
        """The wind sea and the swells of the record as systems, in the order of the file.

        A partition makes a system when its height is above 0 and it has a direction and one
        period. A partition of height 0, or None, is left out with no message. Another partition
        is incomplete: it is refused, or left out with `drop_incomplete=True`.
        """
        return self._make_systems(drop_incomplete)[0]

    def total_system(self) -> WindSea:
        """The total as one wind sea (it needs a direction and one period)."""
        total, site = self.total, self.source
        if total is None:
            raise refused("Record", f"no data at {self.time_utc.isoformat()}", site)
        period = total._period()
        lacks = _lacks(total, period)
        if lacks:
            raise refused("Record", f"total: {', '.join(lacks)}", site)
        if total.significant_height_m == 0.0:
            raise refused("Record", "total: the significant height is 0", site)
        system = _system(WindSea, total, period, site)
        assert isinstance(system, WindSea)
        return system

    def sea(
        self,
        *,
        seed: int,
        split: bool = True,
        drop_incomplete: bool = False,
        depth_m: float | None = None,
    ) -> Sea:
        """The sea of the record: of the wind sea and the swells, or of the total.

        `split=False` gives the sea of the total. A record with no partition (a buoy) gives the
        sea of the total with `split=True` too. The `note` gives the source of the record and the
        partitions that `drop_incomplete=True` left out.
        """
        note = f"record {self.source}, {self.time_utc:%Y-%m-%d %H:%M} UTC"
        if not split or (self.wind_sea is None and not self.swells):
            return Sea.of(self.total_system(), seed=seed, depth_m=depth_m, note=note)
        systems, inherited, left_out = self._make_systems(drop_incomplete)
        if not systems:
            raise refused(
                "Record",
                "no wind sea and no swell gives a system. Give split=False to use the total",
                self.source,
            )
        if inherited:
            note = f"{note}; {_WIND_NOTE}"
        if left_out:
            note = f"{note}; left out: {', '.join(left_out)}"
        return Sea.of(*systems, seed=seed, depth_m=depth_m, note=note)
