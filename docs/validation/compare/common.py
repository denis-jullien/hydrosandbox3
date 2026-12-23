"""The parts that the comparison pages share: the files, the styles and the tables. A page reads
the JSON files and runs no solver."""

import json
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np
from IPython.display import Markdown

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "pixi.toml").exists())
DATA = ROOT / "tests" / "validation" / "data"
RECORDS = ROOT / "docs" / "validation"
RESULTS = RECORDS / "compare" / "results"
HS = {"HS, tripped (default)": "tripped", "HS, natural": "free"}
LL = {"LL, n_crit 0 (default)": "n_crit 0", "LL, n_crit 9": "n_crit 9"}
STYLE: dict[str, dict[str, Any]] = {
    "HS, tripped (default)": {"color": "C0"}, "HS, natural": {"color": "C0", "ls": "--"},
    "HS, lattice alone": {"color": "C0", "ls": ":"},
    "LL, n_crit 0 (default)": {"color": "C1"}, "LL, n_crit 9": {"color": "C1", "ls": "--"}}
MEASURED: dict[str, Any] = {"color": "k", "mfc": "w", "ms": 5, "ls": "none"}
plt.rcParams.update({"axes.grid": True, "grid.alpha": 0.3, "legend.fontsize": 8})


def read(path: Path) -> Any:
    return json.loads(path.read_text())


def data(name: str) -> Any:
    return read(DATA / f"{name}.json")


def record(name: str) -> Any:
    return read(RECORDS / f"{name}.json")


def runs(case: str) -> dict[str, list[dict[str, Any]]]:
    """The rows of each model of `case`, by the name in the legend."""
    found = {}
    for code, names in (("hs", HS | {"HS, lattice alone": "lattice"}), ("ll", LL)):
        rows = read(RESULTS / f"{case}_{code}.json")["runs"]
        found |= {name: rows[run] for name, run in names.items()}
    return found


def column(rows: list[dict[str, Any]], key: str) -> np.ndarray:
    return np.array([r[key] for r in rows])


def line(x: Any, y: Any) -> tuple[float, float]:
    """The slope of the line fit and its zero."""
    slope, start = np.polyfit(x, y, 1)
    return float(slope), float(-start / slope)


def table(head: list[str], rows: list[list[Any]]) -> Markdown:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return Markdown("\n".join(lines + ["| " + " | ".join(map(str, r)) + " |" for r in rows]))
