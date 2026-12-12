"""The climate of a site: joint tables of the share of the time.

The tables of a site are typed by the user from the report of the site and stay outside the
repository. A share in the interface is a fraction (0 to 1). The files give percent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from hydrosandbox._checks import check_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.sea._text_file import data_rows, located, parse_number
from hydrosandbox.sea.sea import Sea

PERIOD_HEADER = "hs_low_m,hs_high_m,tp_low_s,tp_high_s,share_percent"
DIRECTION_HEADER = "hs_low_m,hs_high_m,from_low_deg,from_high_deg,share_percent"
# A table may add to a little more than 100 % because the report rounds each cell. The limit is
# a choice of the designer, from the plan "the sea on the host" (task 7).
_TOTAL_LIMIT_PERCENT = 100.5

# One cell: (hs_low, hs_high, x_low, x_high, share as a fraction). x is the period or the direction.
_Cell = tuple[float, float, float, float, float]


@dataclass(frozen=True)
class Case:
    """One cell of the period table: the sea it stands for and the share of the time."""

    significant_height_m: float
    peak_period_s: float
    share: float


def _middle(low: float, high: float) -> float:
    """The middle of a cell, or the low edge when the high edge is `inf`."""
    return low if math.isinf(high) else 0.5 * (low + high)


def _pieces(low: float, high: float) -> tuple[tuple[float, float], ...]:
    """The direction interval as plain intervals. A cell with low > high passes north."""
    if low > high:
        return ((low, 360.0), (0.0, high))
    return ((low, high),)


def _overlap(a: _Cell, b: _Cell, *, direction: bool) -> bool:
    if not (a[0] < b[1] and b[0] < a[1]):
        return False
    if direction:
        return any(
            p[0] < q[1] and q[0] < p[1] for p in _pieces(a[2], a[3]) for q in _pieces(b[2], b[3])
        )
    return a[2] < b[3] and b[2] < a[3]


def _read_cells(
    path: str | Path, header: str, x_names: tuple[str, str], *, direction: bool
) -> tuple[_Cell, ...]:
    site, owner = caller_site(), "Climate.read"
    cells: list[_Cell] = []
    total = 0.0
    found = located(path, owner, site)
    # The name as the user wrote it, not the name of a link target.
    for place, fields in data_rows(found, header, 5, owner, site, name=Path(path).name):
        try:
            # `inf` is read here; the checks below allow it as a high edge only.
            h0, h1, x0, x1, percent = (parse_number(f, infinity=True) for f in fields)
        except ValueError:
            raise refused(owner, f"{place}: a field is not a number", site) from None
        # Low edges are finite and not negative. `inf` is only a high edge.
        for column, low in (("hs_low_m", h0), (x_names[0], x0)):
            if math.isinf(low) or low < 0.0:
                raise refused(
                    owner, f"{place}: {column}={low} must be finite and not below 0", site
                )
        if not h0 < h1:
            raise refused(owner, f"{place}: hs_low_m={h0} must be below hs_high_m={h1}", site)
        if direction:
            if not (0.0 <= x0 <= 360.0 and 0.0 <= x1 <= 360.0) or x0 == x1:
                raise refused(
                    owner,
                    f"{place}: {x_names[0]}={x0} and {x_names[1]}={x1} must be in [0, 360] "
                    "and not equal",
                    site,
                )
        elif not x0 < x1:
            raise refused(
                owner, f"{place}: {x_names[0]}={x0} must be below {x_names[1]}={x1}", site
            )
        if math.isinf(percent) or percent < 0.0:
            raise refused(owner, f"{place}: share_percent={percent} must be finite and >= 0", site)
        cell = (h0, h1, x0, x1, percent / 100.0)
        if any(_overlap(cell, other, direction=direction) for other in cells):
            raise refused(owner, f"{place}: this cell has an overlap with an earlier cell", site)
        total += percent
        if total > _TOTAL_LIMIT_PERCENT:
            raise refused(
                owner,
                f"{place}: the total share is {total:g} %, above {_TOTAL_LIMIT_PERCENT} % (100 % "
                "and the rounding of the report)",
                site,
            )
        cells.append(cell)
    return tuple(cells)


@dataclass(frozen=True)
class Climate:
    """The joint tables of a site: height and period, and height and direction.

    The tables of a site are typed by the user from the report of the site and stay outside the
    repository. A cell holds low <= value < high. A total below 100 % is kept (calms and
    rounding).
    """

    periods: tuple[_Cell, ...]
    directions: tuple[_Cell, ...] = ()
    name: str = ""

    @classmethod
    def read(
        cls,
        periods_path: str | Path,
        directions_path: str | Path | None = None,
        *,
        name: str = "",
    ) -> Climate:
        """Read the period table and, if given, the direction table (CSV, percent).

        A relative path is from the folder of the calling file (the current folder when the
        caller has no file).
        """
        periods = _read_cells(
            periods_path, PERIOD_HEADER, ("tp_low_s", "tp_high_s"), direction=False
        )
        directions = ()
        if directions_path is not None:
            directions = _read_cells(
                directions_path,
                DIRECTION_HEADER,
                ("from_low_deg", "from_high_deg"),
                direction=True,
            )
        return cls(periods, directions, name)

    @property
    def total_share(self) -> float:
        """The sum of the period table, as a fraction."""
        return math.fsum(cell[4] for cell in self.periods)

    def share_of(self, significant_height_m: float, peak_period_s: float) -> float:
        """The share of the time of the cell that holds the pair; 0 when no cell holds it.

        A height or a period that is not a finite number is refused: 0 means "not seen".
        """
        site, owner = caller_site(), "Climate.share_of"
        height = check_real(owner, "significant_height_m", significant_height_m, site)
        period = check_real(owner, "peak_period_s", peak_period_s, site)
        for h0, h1, t0, t1, share in self.periods:
            if h0 <= height < h1 and t0 <= period < t1:
                return share
        return 0.0

    def share(self, sea: Sea) -> float:
        """The share for the height of the sea and the peak period of its largest system."""
        if not sea.systems:
            raise refused(
                "Climate.share",
                "the sea has no system, use share_of(height, period)",
                caller_site(),
            )
        largest = max(sea.systems, key=lambda s: s.significant_height_m)
        return self.share_of(sea.significant_height_m, largest.peak_period_s)

    def direction_share_of(self, significant_height_m: float, from_deg: float) -> float:
        """The share of the time of the height and direction cell; 0 when no cell holds them.

        A height or a direction that is not a finite number is refused: 0 means "not seen".
        """
        site, owner = caller_site(), "Climate.direction_share_of"
        if not self.directions:
            raise refused(
                owner,
                "this climate has no direction table, give directions_path to Climate.read",
                site,
            )
        height = check_real(owner, "significant_height_m", significant_height_m, site)
        direction = check_real(owner, "from_deg", from_deg, site) % 360.0
        for h0, h1, d0, d1, share in self.directions:
            if not h0 <= height < h1:
                continue
            if any(lo <= direction < hi for lo, hi in _pieces(d0, d1)):
                return share
        return 0.0

    def cases(self, least_share: float = 0.0) -> tuple[Case, ...]:
        """The cells with a share above `least_share`, the largest share first.

        Cells with the same share keep the order of the file.
        """
        chosen = [
            Case(_middle(h0, h1), _middle(t0, t1), share)
            for h0, h1, t0, t1, share in self.periods
            if share > least_share
        ]
        return tuple(sorted(chosen, key=lambda c: -c.share))
