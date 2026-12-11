"""The table file of a sea: CSV with the four arrays, after lines of comment."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea import report
from hydrosandbox.sea.sea import Sea

HEADER = "amplitude_m,omega_rads,toward_rad,phase_rad"


def write_table(sea: Sea, path: str | Path) -> None:
    """Write the report as `# ` lines, the header line and one row for each component.

    `repr(float(x))` gives the same fp64 back, so the digest does not change.
    """
    lines = [f"# {line}" for line in str(report.describe(sea)).splitlines()]
    lines.append(HEADER)
    columns = (sea.amplitude_m, sea.omega_rads, sea.toward_rad, sea.phase_rad)
    for row in zip(*columns, strict=True):
        lines.append(",".join(repr(float(x)) for x in row))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_table(path: str | Path) -> Sea:
    """Read a table file. The lines that start with `#` and the empty lines are skipped."""
    site, owner = caller_site(), "Sea.read"
    name = Path(path).name
    header_seen = False
    rows: list[list[float]] = []
    text = Path(path).read_text(encoding="utf-8")
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not header_seen:
            if line != HEADER:
                raise refused(
                    owner,
                    f"{name} line {number}: the header must be exactly '{HEADER}', not '{line}'",
                    site,
                )
            header_seen = True
            continue
        fields = line.split(",")
        if len(fields) != 4:
            raise refused(
                owner, f"{name} line {number}: expected 4 fields, found {len(fields)}", site
            )
        try:
            rows.append([float(x) for x in fields])
        except ValueError:
            raise refused(owner, f"{name} line {number}: a field is not a number", site) from None
    if not rows:
        raise refused(owner, f"{name} has no component row", site)
    table = np.array(rows, dtype=np.float64)
    return Sea.from_table(table[:, 0], table[:, 1], table[:, 2], table[:, 3], note=name)
