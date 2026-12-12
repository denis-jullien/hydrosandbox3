"""The table file of a sea: CSV with the four arrays, after lines of comment."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import report
from hydrosandbox.sea._text_file import data_rows, located, parse_number
from hydrosandbox.sea.sea import Sea

HEADER = "amplitude_m,omega_rads,toward_rad,phase_rad"


def write_table(sea: Sea, path: str | Path) -> None:
    """Write the report as `# ` lines, the header line and one row for each component.

    `repr(float(x))` gives the same fp64 back, so the digest does not change. A relative path
    is from the folder of the calling file (the current folder when the caller has no file).
    """
    target = located(path, "Sea.write", caller_site(), must_exist=False)
    lines = [f"# {line}" for line in str(report.describe(sea)).splitlines()]
    lines.append(HEADER)
    columns = (sea.amplitude_m, sea.omega_rads, sea.toward_rad, sea.phase_rad)
    for row in zip(*columns, strict=True):
        lines.append(",".join(repr(float(x)) for x in row))
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_table(path: str | Path) -> Sea:
    """Read a table file. The lines that start with `#` and the empty lines are skipped.

    Each cell must be a plain decimal number: `nan`, `inf` and `1_0` are refused with the line.
    A relative path is from the folder of the calling file (the current folder when the caller
    has no file).
    """
    site, owner = caller_site(), "Sea.read"
    found = located(path, owner, site)
    name = Path(path).name  # as the user wrote it, not the name of a link target
    rows: list[list[float]] = []
    for place, fields in data_rows(found, HEADER, 4, owner, site, name=name):
        try:
            rows.append([parse_number(x) for x in fields])
        except ValueError as error:
            raise refused(
                owner, f"{place}: the field '{error}' is not a finite number", site
            ) from None
    if not rows:
        raise refused(owner, f"{name} has no component row", site)
    table = np.array(rows, dtype=np.float64)
    return Sea.from_table(
        table[:, 0], table[:, 1], table[:, 2], table[:, 3], note=name
    )
