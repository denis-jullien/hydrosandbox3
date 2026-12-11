"""Wave records from files, and the step from one record row to a sea.

Two readers: a generic CSV file (`read_csv`) and the text files that Puertos del Estado documents
for SIMAR points and REDEXT buoys (`read_puertos`; corpus keys puertosdelestado2026 lines 202 to
236 and puertosdelestado2024 lines 211 to 290).
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import KW_ONLY, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

from hydrosandbox._checks import check_positive, check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea.sea import Sea
from hydrosandbox.sea.spreading import s_max_from_spread
from hydrosandbox.sea.systems import Swell, WindSea

# The names of the totals are those of the sample of Denis. The names of the partition periods
# and directions are from the web study of 2026-12-11. They are not checked on a real file.
COPERNICUS: Mapping[str, str] = MappingProxyType(
    {
        "hs_m": "VHM0",
        "tp_s": "VTPK",
        "tm02_s": "VTM02",
        "from_deg": "VMDR",
        "wind_hs_m": "VHM0_WW",
        "wind_tm01_s": "VTM01_WW",
        "wind_from_deg": "VMDR_WW",
        "swell1_hs_m": "VHM0_SW1",
        "swell1_tm01_s": "VTM01_SW1",
        "swell1_from_deg": "VMDR_SW1",
        "swell2_hs_m": "VHM0_SW2",
        "swell2_tm01_s": "VTM01_SW2",
        "swell2_from_deg": "VMDR_SW2",
    }
)

_WIND_NOTE = "wind sea: the peak period of the total (the record has no period of the wind sea)"
_VALUES = ("hs_m", "tp_s", "tm01_s", "tm02_s", "from_deg", "spread_deg")
_PREFIXES = ("", "wind_", "swell1_", "swell2_")
_NULL_DEFAULT = -9999.9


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
    """The `s_max` of a partition with a spread. Source: innocenti2021 eq. A4, goda1978 eq. 15
    (S = S_max at the spectral peak). A partition with no spread gives the default of the class."""
    if partition.spread_deg is None:
        return {}
    try:
        return {"s_max": s_max_from_spread(partition.spread_deg)}
    except ValueError as error:
        raise refused("Record", f"spread_deg={partition.spread_deg:g}: {error}", source) from None


@dataclass(frozen=True)
class Record:
    """One row of a wave record: the total, the wind sea and the swells at one time.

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
        put(self, "swells", tuple(self.swells))
        if not all(isinstance(part, Partition) for part in self.swells):
            raise refused(owner, "swells must be Partitions", site, field="swells")
        numbers = tuple(self.swell_numbers) or tuple(range(1, len(self.swells) + 1))
        if len(numbers) != len(self.swells):
            raise refused(owner, "swell_numbers needs one number for each swell", site)
        put(self, "swell_numbers", numbers)

    # systems ---------------------------------------------------------------------------------

    def _make_systems(self, drop_incomplete: bool) -> tuple[tuple[WindSea | Swell, ...], bool]:
        """Give the systems and whether the wind sea took the peak period of the total."""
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
        inherited = False
        for label, part in parts:
            if part is None or part.significant_height_m == 0.0:
                continue
            period = part._period()
            took_total = False
            if not period and label == "wind sea" and largest and total_peak is not None:
                period, took_total = {"peak_period_s": total_peak}, True
            lacks = [
                text
                for text, missing in (("period", not period), ("direction", part.from_deg is None))
                if missing
            ]
            if lacks:
                incomplete.append(f"{label}: " + ", ".join(f"no {text}" for text in lacks))
                continue
            assert part.from_deg is not None
            kind = WindSea if label == "wind sea" else Swell
            systems.append(
                kind(
                    part.significant_height_m,
                    from_deg=part.from_deg,
                    **period,
                    **_spread(part, self.source),
                    declared_at=self.source,
                )
            )
            inherited = inherited or took_total
        if incomplete and not drop_incomplete:
            raise refused(
                "Record",
                "; ".join(incomplete) + ". Give drop_incomplete=True to leave them out, "
                "or split=False to use the total",
                self.source,
            )
        return tuple(systems), inherited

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
        lacks = [
            f"no {text}"
            for text, missing in (("period", not period), ("direction", total.from_deg is None))
            if missing
        ]
        if lacks:
            raise refused("Record", f"total: {', '.join(lacks)}", site)
        if total.significant_height_m == 0.0:
            raise refused("Record", "total: the significant height is 0", site)
        assert total.from_deg is not None
        return WindSea(
            total.significant_height_m,
            from_deg=total.from_deg,
            **period,
            **_spread(total, site),
            declared_at=site,
        )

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
        sea of the total with `split=True` too. The `note` gives the source of the record.
        """
        note = f"record {self.source}, {self.time_utc:%Y-%m-%d %H:%M} UTC"
        if not split or (self.wind_sea is None and not self.swells):
            return Sea.of(self.total_system(), seed=seed, depth_m=depth_m, note=note)
        systems, inherited = self._make_systems(drop_incomplete)
        if not systems:
            raise refused(
                "Record",
                "no wind sea and no swell gives a system. Give split=False to use the total",
                self.source,
            )
        if inherited:
            note = f"{note}; {_WIND_NOTE}"
        return Sea.of(*systems, seed=seed, depth_m=depth_m, note=note)


# readers ---------------------------------------------------------------------------------------


def _read_text(path: str | Path) -> str:
    """The text of the file as UTF-8, or as latin-1 when UTF-8 fails (a Spanish text file)."""
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _number(text: str, null: float | None) -> float | None:
    """A number, or None for an empty cell, `nan` and the null value. ValueError if no number."""
    text = text.strip()
    if not text or text.lower() == "nan":
        return None
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return None if null is not None and value == null else value


def _partition(values: Mapping[str, float | None], place: str) -> Partition | None:
    """The partition of the values with the prefix already taken off; None with no height."""
    height = values.get("hs_m")
    if height is None:
        return None
    return Partition(
        height,
        from_deg=values.get("from_deg"),
        peak_period_s=values.get("tp_s"),
        mean_period_s=values.get("tm01_s"),
        zero_crossing_period_s=values.get("tm02_s"),
        spread_deg=values.get("spread_deg"),
        declared_at=place.replace(":", " line "),
    )


def _record(
    time_utc: datetime, groups: Mapping[str, Mapping[str, float | None]], place: str
) -> Record:
    """The record of the value groups `""`, `"wind_"`, `"swell1_"`, ... of one file line."""
    total = _partition(groups.get("", {}), place)
    wind = _partition(groups.get("wind_", {}), place)
    swells: list[Partition] = []
    numbers: list[int] = []
    for prefix, values in groups.items():
        swell = _partition(values, place) if prefix.startswith("swell") else None
        if swell is not None:
            swells.append(swell)
            numbers.append(int(prefix.removeprefix("swell").removesuffix("_")))
    return Record(time_utc, total, wind, tuple(swells), place, swell_numbers=tuple(numbers))


def read_csv(path: str | Path, columns: Mapping[str, str] | None = None) -> tuple[Record, ...]:
    """Read a comma-separated file with one header line. One record for each data line.

    The standard names are `time` (ISO 8601 with `Z` or an offset), `hs_m`, `tp_s`, `tm01_s`,
    `tm02_s`, `from_deg`, `spread_deg`, and the same six with the prefixes `wind_`, `swell1_`
    and `swell2_`. `columns` maps a standard name to the title in the file. A standard name that
    is not in the map is looked for under its own name. A title that is not in the file gives
    None for the value. The file needs `time` and `hs_m`. An empty cell or `nan` is None.
    """
    site, owner, name = caller_site(), "read_csv", Path(path).name
    standard = {"time", *(prefix + value for prefix in _PREFIXES for value in _VALUES)}
    titles = dict(columns or {})
    unknown = sorted(set(titles) - standard)
    if unknown:
        raise refused(owner, f"columns has no standard name {', '.join(unknown)}", site)
    reader = csv.reader(_read_text(path).splitlines())
    header = [title.strip() for title in next(reader, [])]
    index = {
        key: header.index(titles.get(key, key))
        for key in standard
        if titles.get(key, key) in header
    }
    for needed in ("time", "hs_m"):
        if needed not in index:
            raise refused(
                owner,
                f"{name}: no column for {needed} "
                f"(looked for the title '{titles.get(needed, needed)}')",
                site,
            )
    records: list[Record] = []
    for fields in reader:
        number = reader.line_num
        if not any(field.strip() for field in fields):
            continue
        place = f"{name}:{number}"
        if len(fields) != len(header):
            raise refused(
                owner,
                f"{name} line {number}: expected {len(header)} fields, found {len(fields)}",
                site,
            )
        try:
            moment = datetime.fromisoformat(fields[index["time"]].strip())
        except ValueError:
            raise refused(owner, f"{name} line {number}: the time is not ISO 8601", site) from None
        if moment.utcoffset() is None:
            raise refused(
                owner, f"{name} line {number}: the time has no zone (give Z or an offset)", site
            )
        groups: dict[str, dict[str, float | None]] = {prefix: {} for prefix in _PREFIXES}
        for prefix in _PREFIXES:
            for value in _VALUES:
                if prefix + value in index:
                    try:
                        groups[prefix][value] = _number(fields[index[prefix + value]], None)
                    except ValueError:
                        raise refused(
                            owner,
                            f"{name} line {number}: {prefix + value} is not a number",
                            site,
                        ) from None
        records.append(_record(moment.astimezone(UTC), groups, place))
    return tuple(records)


def _normal(title: str) -> str:
    """The title in lower case, with no accents and one space between the words."""
    plain = unicodedata.normalize("NFKD", title)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return " ".join(plain.lower().split())


# The parts of a title for each value, as in the table of the layout of Puertos del Estado
# (puertosdelestado2026 lines 202 to 236). Each entry: the parts that the title holds, and the
# parts that it must not hold.
_TOTAL_PARTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "hs_m": (("altura signif. del oleaje",), ()),
    "tm02_s": (("periodo medio",), ("mar de",)),
    "tp_s": (("periodo de pico",), ()),
    "from_deg": (("direcc. media de proced",), ("mar de",)),
    "spread_deg": (("dispersion angular",), ()),
}
_NULL_LINE = re.compile(r"valor nulo:\s*([^\t]*)", re.IGNORECASE)
_NOT_PUERTOS = (
    "not the layout of a Puertos del Estado download (tab-separated, a header line that "
    "starts with 'Fecha (GMT)'); title not found: Fecha (GMT)"
)


def read_puertos(path: str | Path) -> tuple[Record, ...]:
    """Read a SIMAR or REDEXT download in the layout that Puertos del Estado documents.

    Text with tabs. A line with `Valor nulo:` gives the null value (default -9999.9). The header
    line starts with `Fecha`. Each data line starts with `AAAA MM DD HH` (UTC). A column is found
    by its title, with case, accents and the spaces around it ignored. The mean period of a swell,
    when a file has one, is read as Tm02 (ruling of the plan: the document does not say which mean
    period it is, and the mean period of the total is Tm02, puertosdelestado2026 line 225).
    """
    site, owner, name = caller_site(), "read_puertos", Path(path).name
    lines = [line.rstrip("\r") for line in _read_text(path).split("\n")]
    header_at = next(
        (n for n, line in enumerate(lines) if line.startswith("Fecha") and "\t" in line), None
    )
    if header_at is None:
        raise refused(owner, f"{name}: {_NOT_PUERTOS}", site)
    null = _NULL_DEFAULT
    for number, line in enumerate(lines[:header_at], start=1):
        found = _NULL_LINE.search(line)
        if found:
            try:
                null = float(found.group(1))
            except ValueError:
                raise refused(
                    owner, f"{name} line {number}: the null value is not a number", site
                ) from None
    titles = [field.strip() for field in lines[header_at].split("\t")]
    normal = [_normal(title) for title in titles]

    def find(label: str, holds: tuple[str, ...], not_holds: tuple[str, ...] = ()) -> int | None:
        hits = [
            n
            for n, text in enumerate(normal)
            if all(re.search(part, text) for part in holds)
            and not any(part in text for part in not_holds)
        ]
        if len(hits) > 1:
            raise refused(
                owner,
                f"{name}: {label} matches two titles: '{titles[hits[0]]}' and '{titles[hits[1]]}'",
                site,
            )
        return hits[0] if hits else None

    columns: dict[str, dict[str, int | None]] = {"": {}, "wind_": {}}
    for value, (holds, not_holds) in _TOTAL_PARTS.items():
        columns[""][value] = find(f"the total {value}", tuple(map(re.escape, holds)), not_holds)
    columns["wind_"]["hs_m"] = find("the wind sea height", ("mar de viento", "altura"))
    columns["wind_"]["from_deg"] = find("the wind sea direction", ("mar de viento", "direcc"))
    swell_numbers = sorted(
        {int(m.group(1)) for text in normal if (m := re.search(r"mar de fondo (\d+)", text))}
    )
    for number in swell_numbers:
        group = f"swell{number}_"
        base = f"mar de fondo {number}(?!\\d)"
        columns[group] = {
            "hs_m": find(f"the height of swell {number}", (base, "altura")),
            "tm02_s": find(f"the period of swell {number}", (base, "periodo medio")),
            "from_deg": find(f"the direction of swell {number}", (base, "direcc")),
        }
    total = columns[""]
    if total["hs_m"] is None:
        raise refused(owner, f"{name}: title not found: Altura Signif. del Oleaje", site)
    if all(total[value] is None for value in _TOTAL_PARTS if value != "hs_m"):
        raise refused(
            owner, f"{name}: the file needs one more total column besides the height", site
        )
    records: list[Record] = []
    for number, line in enumerate(lines[header_at + 1 :], start=header_at + 2):
        if not line.strip():
            continue
        fields = line.split("\t")
        place = f"{name}:{number}"
        if len(fields) != len(titles):
            raise refused(
                owner,
                f"{name} line {number}: expected {len(titles)} fields, found {len(fields)}",
                site,
            )
        try:
            year, month, day, hour = (int(part) for part in fields[0].split())
            moment = datetime(year, month, day, hour, tzinfo=UTC)
        except ValueError:
            raise refused(
                owner, f"{name} line {number}: the date must be 'AAAA MM DD HH' (UTC)", site
            ) from None
        groups: dict[str, dict[str, float | None]] = {}
        for group, wanted in columns.items():
            groups[group] = {}
            for value, column in wanted.items():
                if column is None:
                    continue
                try:
                    groups[group][value] = _number(fields[column], null)
                except ValueError:
                    raise refused(
                        owner,
                        f"{name} line {number}: '{titles[column]}' is not a number",
                        site,
                    ) from None
        records.append(_record(moment, groups, place))
    return tuple(records)
