"""Readers of sea record files: a generic CSV file and the Puertos del Estado text files.

The Puertos del Estado layout (SIMAR points, REDEXT buoys) is in the corpus keys
puertosdelestado2026 lines 202 to 236 and puertosdelestado2024 lines 211 to 290.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea._text_file import file_lines, located, parse_number, read_text
from hydrosandbox.sea.records import Partition, Record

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

_VALUES = ("hs_m", "tp_s", "tm01_s", "tm02_s", "from_deg", "spread_deg")
_PREFIXES = ("", "wind_", "swell1_", "swell2_")
_NULL_DEFAULT = -9999.9


def _number(text: str, null: float | None) -> float | None:
    """A number, or None for an empty cell, `nan` and the null value. ValueError if no number.

    `inf` and texts such as `1_0` are not numbers (see `_text_file.parse_number`).
    """
    text = text.strip()
    if not text or text.lower() == "nan":
        return None
    value = parse_number(text)
    return None if null is not None and value == null else value


def _partition(values: Mapping[str, float | None], name: str, number: int) -> Partition | None:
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
        declared_at=f"{name}:{number}",
    )


def _record(
    time_utc: datetime, groups: Mapping[str, Mapping[str, float | None]], name: str, number: int
) -> Record:
    """The record of the value groups `""`, `"wind_"`, `"swell1_"`, ... of one file line."""
    total = _partition(groups.get("", {}), name, number)
    wind = _partition(groups.get("wind_", {}), name, number)
    swells: list[Partition] = []
    numbers: list[int] = []
    for prefix, values in groups.items():
        swell = _partition(values, name, number) if prefix.startswith("swell") else None
        if swell is not None:
            swells.append(swell)
            numbers.append(int(prefix.removeprefix("swell").removesuffix("_")))
    return Record(
        time_utc, total, wind, tuple(swells), f"{name}:{number}", swell_numbers=tuple(numbers)
    )


def read_csv(path: str | Path, columns: Mapping[str, str] | None = None) -> tuple[Record, ...]:
    """Read a comma-separated file with one header line. One record for each data line.

    The standard names are `time` (ISO 8601 with `Z` or an offset), `hs_m`, `tp_s`, `tm01_s`,
    `tm02_s`, `from_deg`, `spread_deg`, and the same six with the prefixes `wind_`, `swell1_`
    and `swell2_`. `columns` maps a standard name to the title in the file. A standard name that
    is not in the map is looked for under its own name. A title that is not in the file gives
    None for the value. The file needs `time` and `hs_m`. An empty cell or `nan` is None.
    A relative path is from the folder of the calling file (the current folder when the caller
    has no file).
    """
    site, owner = caller_site(), "read_csv"
    found = located(path, owner, site)
    name = Path(path).name  # as the user wrote it, not the name of a link target
    standard = {"time", *(prefix + value for prefix in _PREFIXES for value in _VALUES)}
    titles = dict(columns or {})
    unknown = sorted(set(titles) - standard)
    if unknown:
        raise refused(owner, f"columns has no standard name {', '.join(unknown)}", site)
    # One item for each line of the file, so `reader.line_num` is the line of the file.
    reader = csv.reader(file_lines(read_text(found)))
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
        records.append(_record(moment.astimezone(UTC), groups, name, number))
    return tuple(records)


def _normal(title: str) -> str:
    """The title in lower case, with no accents and one space between the words."""
    plain = unicodedata.normalize("NFKD", title)
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return " ".join(plain.lower().split())


# The parts of a title for each value, as in the table of the layout of Puertos del Estado
# (puertosdelestado2026 lines 202 to 236). Each entry: the parts that the title holds, and the
# parts that it must not hold.
_TOTAL_PARTS: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]] = MappingProxyType(
    {
        "hs_m": (("altura signif. del oleaje",), ()),
        "tm02_s": (("periodo medio",), ("mar de",)),
        "tp_s": (("periodo de pico",), ()),
        "from_deg": (("direcc. media de proced",), ("mar de",)),
        "spread_deg": (("dispersion angular",), ()),
    }
)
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
    A relative path is from the folder of the calling file (the current folder when the caller
    has no file).
    """
    site, owner = caller_site(), "read_puertos"
    found = located(path, owner, site)
    name = Path(path).name  # as the user wrote it, not the name of a link target
    lines = file_lines(read_text(found))
    header_at = next(
        (n for n, line in enumerate(lines) if line.startswith("Fecha") and "\t" in line), None
    )
    if header_at is None:
        raise refused(owner, f"{name}: {_NOT_PUERTOS}", site)
    null = _NULL_DEFAULT
    for number, line in enumerate(lines[:header_at], start=1):
        null_match = _NULL_LINE.search(line)
        if null_match:
            try:
                null = parse_number(null_match.group(1))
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
            if all(part in text for part in holds) and not any(part in text for part in not_holds)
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
        columns[""][value] = find(f"the total {value}", holds, not_holds)
    columns["wind_"]["hs_m"] = find("the wind sea height", ("mar de viento", "altura"))
    columns["wind_"]["from_deg"] = find("the wind sea direction", ("mar de viento", "direcc"))
    swell_numbers = sorted(
        {int(m.group(1)) for text in normal if (m := re.search(r"mar de fondo (\d+)", text))}
    )
    for number in swell_numbers:
        group = f"swell{number}_"
        # A plain-text match: "mar de fondo 1" would also match swell 10; a file has 2 swells.
        base = f"mar de fondo {number}"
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
        if len(fields) != len(titles):
            raise refused(
                owner,
                f"{name} line {number}: expected {len(titles)} fields, found {len(fields)}",
                site,
            )
        try:
            parts = fields[0].split()
            if not all(part.isascii() and part.isdigit() for part in parts):
                raise ValueError(fields[0])  # `int()` takes "0_5" and digits of other scripts
            year, month, day, hour = (int(part) for part in parts)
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
        records.append(_record(moment, groups, name, number))
    return tuple(records)
