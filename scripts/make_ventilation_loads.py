"""Make the calculated wet loads of `tests/data/ventilation/starts_returns.json` again.

    OPENBLAS_NUM_THREADS=1 pixi run python scripts/make_ventilation_loads.py [--write]

The file has the measured rows (depth ratio, `Fn_h`, `sigma_v`, angle) and, after them, the wet
load coefficients that `tests/sim/test_ventilation_limits.py` reads. The script reads the measured
rows and the header from the file, calculates each load again and says if the text is the same;
`--write` writes it. The solves are those of `strut` in `scripts/validate_ventilation.py`
(reference engine, wave table, 20 strips).

- Where: a start at its angle / 1.25 and x 1.25; a return at its `Fn_h` x 1.25 and / 1.25; the other
  rows as they are (`STEP`).
- NACA 4412: one solve for each load. An angle below 0 (-0.03 deg at the least) is taken as 0.
- Each symmetric section and each arc: the table of NACA 0012 at `RATIOS`, `FROUDES` and `ANGLES`,
  linear in the depth ratio, in log `Fn_h` and in the angle, with the end values held.
- `wedge 30 deg dihedral`: the line 0.107 (angle - 2.5) of `fridsma1963` fig. 6.
"""

import argparse
import copy
import json
import math
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import numpy as np
from validate_ventilation import DATA, STEP, strut

PATH = DATA / "starts_returns.json"
RATIOS = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
FROUDES = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.5, 7.0, 12.0)
ANGLES = (0.0, 2.5, 5.0, 10.0, 15.0, 20.0, 25.0, 30.0)
WIDTH = 118
"""The longest line of the rows in the file."""


def wet(case: tuple[str, float, float, tuple[float, ...]]) -> list[float]:
    """The wet loads of the section `case[0]` at a depth ratio, an `Fn_h` and some angles (deg)."""
    name, ratio, froude, angles = case
    solved = strut(("", name, ratio, froude * math.sqrt(ratio), [(a, 0.0) for a in angles], 20))
    return [load for load, _ in solved]


def places(event: str, froude: float, angle: float) -> list[tuple[float, float]]:
    """`(Fn_h, angle)` of each load of a row."""
    if event == "start":
        return [(froude, angle / STEP), (froude, angle * STEP)]
    if event == "return":
        return [(froude * STEP, angle), (froude / STEP, angle)]
    return [(froude, angle)]


def between(values: tuple[float, ...], x: float) -> tuple[int, float, float]:
    """The interval of `values` that holds `x` (held at the ends), and its two ends."""
    k = min(int(np.searchsorted(values, x, "right")) - 1, len(values) - 2)
    return k, values[k], values[k + 1]


def read(table: np.ndarray, ratio: float, froude: float, angle: float) -> float:
    """The load of a symmetric section from `table` (`RATIOS`, `FROUDES`, `ANGLES`)."""
    ratio = min(max(ratio, RATIOS[0]), RATIOS[-1])
    froude = min(max(froude, FROUDES[0]), FROUDES[-1])
    i, a0, a1 = between(RATIOS, ratio)
    j, f0, f1 = between(FROUDES, froude)
    u, t = (ratio - a0) / (a1 - a0), math.log(froude / f0) / math.log(f1 / f0)
    loads = ((1 - u) * ((1 - t) * table[i, j] + t * table[i, j + 1])
             + u * ((1 - t) * table[i + 1, j] + t * table[i + 1, j + 1]))
    return math.copysign(1.0, angle) * float(np.interp(abs(angle), ANGLES, loads))


def text_of(data: dict[str, Any]) -> str:
    """The text of the file."""
    dump = json.dumps
    lines = ["{", f' "about": {dump(data["about"])},', f' "columns": {dump(data["columns"])},',
             ' "series": [']
    for i, one in enumerate(data["series"]):
        lines.append("  {" + ", ".join(f"{dump(key)}: {dump(value)}" for key, value in one.items()
                                       if key != "rows") + ', "rows": [')
        line = "   "
        for k, row in enumerate(one["rows"]):
            text = dump(row) + ("," if k < len(one["rows"]) - 1 else "")
            if len(line) + len(text) > WIDTH:
                lines.append(line.rstrip())
                line = "   "
            line += text + " "
        lines += [line.rstrip(), "  ]}" + ("," if i < len(data["series"]) - 1 else "")]
    return "\n".join([*lines, " ]", "}"]) + "\n"


def loads(data: dict[str, Any]) -> Iterator[tuple[list[Any], int, str, float, float, float]]:
    """`(row, column, section, depth ratio, Fn_h, angle)` of each load of the file."""
    for one in data["series"]:
        for row in one["rows"]:
            ratio, froude, _, angle = row[:4]
            found = places(one["event"], froude, angle)
            if len(found) != len(row) - 4:
                raise ValueError(f"{one['event']}: {len(found)} loads for the row {row}")
            for k, (f, a) in enumerate(found):
                yield row, 4 + k, one["section"], ratio, f, a


def main() -> None:
    parser = argparse.ArgumentParser(description="The calculated loads of starts_returns.json.")
    parser.add_argument("--write", action="store_true", help="write the file")
    write = parser.parse_args().write
    old = PATH.read_text()
    data = copy.deepcopy(json.loads(old))
    every = list(loads(data))
    cambered = [one for one in every if one[2].startswith("NACA 4412")]
    grid = [("0012", ratio, froude, ANGLES) for ratio in RATIOS for froude in FROUDES]
    with ProcessPoolExecutor(6) as pool:
        # 5 decimals: the table that the loads of the file were made from.
        table = np.round(np.array(list(pool.map(wet, grid))), 5).reshape(
            len(RATIOS), len(FROUDES), len(ANGLES))
        own = list(pool.map(wet, [("4412", ratio, froude, (max(angle, 0.0),))
                                  for *_, ratio, froude, angle in cambered], chunksize=4))
    for (row, column, *_), (load,) in zip(cambered, own, strict=True):
        row[column] = round(load, 4)
    for row, column, section, ratio, froude, angle in every:
        if section.startswith("wedge 30 deg"):
            row[column] = round(0.107 * (angle - 2.5), 4)
        elif not section.startswith("NACA 4412"):
            row[column] = round(read(table, ratio, froude, angle), 4)
    new = text_of(data)
    change = [abs(a[0][a[1]] - b[0][b[1]])
              for a, b in zip(every, loads(json.loads(old)), strict=True)]
    print(f"{len(every)} loads ({len(cambered)} with a solve of their own), "
          f"{sum(c > 0.0 for c in change)} changed, by {max(change):.4f} at most; the text is "
          f"{'the same' if new == old else 'not the same'}")
    if write:
        PATH.write_text(new)


if __name__ == "__main__":
    main()
