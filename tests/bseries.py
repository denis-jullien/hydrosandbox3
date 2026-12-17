"""The Wageningen B-series regression of `lewandowski2004` Appendix B (p. 136), for the tests.

The table is `tests/vessels/data/bseries_lewandowski2004_appB.csv`, transcribed from the book:
one row for each term `C J^s (P/D)^t (AE/A0)^u Z^v` of KT or KQ (column `kind`).
"""

import csv
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

BSERIES = Path(__file__).resolve().parent / "vessels" / "data" / "bseries_lewandowski2004_appB.csv"


def bseries(kind: str, j: NDArray[np.float64], pitch: float, area: float,
            blades: float) -> NDArray[np.float64]:
    """`K = sum C J^s (P/D)^t (AE/A0)^u Z^v` over the rows of `kind` (`kt` or `kq`) of the
    transcribed table, at the advance ratios `j`."""
    with BSERIES.open() as handle:
        rows = [row for row in csv.DictReader(handle) if row["kind"] == kind]
    return sum((float(row["C"]) * j ** int(row["s"]) * pitch ** int(row["t"])
                * area ** int(row["u"]) * blades ** int(row["v"]) for row in rows),
               np.zeros_like(j))
