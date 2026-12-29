"""The pressure on the two sides of a section in wet flow, from the viscous solution of XFOIL.

`pressures` runs one XFOIL process over a list of incidences and gives the lift and the pressure on
the surface. `wet_flow` makes the values that cavitation needs from it, over the lift: the start
`K_start` (the highest -Cp) and `K_fall`, where the lift may start to fall (rule R3 of the design of
2026-12-28, 15.2: the highest -Cp of fixed places on one side). Used by `scripts/lift_ceiling.py`,
`scripts/lift_fall.py` and `scripts/make_tables.py`.
"""

from __future__ import annotations

import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the runner of XFOIL is beside this file
import xfoil_hinge
from hydrosandbox_cfd.shape import flap_shape  # pyright: ignore[reportMissingImports]

import hydrosandbox as hs
from hydrosandbox.definition.section_table import TABLE_N_CRIT, TABLE_TRIP

MID = (0.30, 0.70)
NOSE_STATION = 0.15
BEFORE_HINGE = 0.05
"""The places of the rule R3, parts of the chord: mid-chord (choice), the place with no flap, and
the distance in front of the hinge with a flap."""
ZONE = 0.30
"""The place, part of the chord, between the two zones of `Wet.peaks` (choice; `K_start` does not
depend on it)."""
TIME_LIMIT_S = 20.0
"""For one XFOIL process; a sweep with no hang takes less than 15 s."""


@dataclass(frozen=True)
class Wet:
    """The wet flow of one section and flap angle over the incidence."""

    cl: NDArray[np.float64]
    low: NDArray[np.float64]
    """The mean of Cp over the lower side."""
    sides: NDArray[np.float64]
    """The lift from the pressure of the two sides, for a check against `cl`."""
    fall: NDArray[np.float64]
    """`K_fall` of R3, of the upper side."""
    fall_low: NDArray[np.float64]
    """The same rule on the lower side."""
    peaks: NDArray[np.float64]
    """(4, N): the highest -Cp of the upper side in front of `ZONE` and behind it, then that of the
    lower side. Each one is smooth over the flap angle; the highest of the four is not."""

    @property
    def start(self) -> NDArray[np.float64]:
        """`K_start`: the highest -Cp of the two sides."""
        return self.peaks.max(axis=0)


def pressures(points: NDArray[np.float64], alphas: list[float], re: float,
              env: dict[str, str]) -> list[tuple[float, NDArray[np.float64]]]:
    """The lift of XFOIL and the rows (x, Cp) from the trailing edge over the upper side and back,
    for each incidence that has a solution. One process goes through `alphas` in their order. The
    runner of the hinge moment (`xfoil_hinge._run`) stops it when XFOIL prints `NaN` without end,
    hangs, or fails at three points in a row; the points before that stay. Its text has one print of
    the hinge moment for each point: that is why this asks for it, with a hinge at mid-chord."""
    if not alphas:
        return []
    with tempfile.TemporaryDirectory(prefix="pressure-") as folder:
        Path(folder, "s.dat").write_text(
            "s\n" + "".join(f"{x:.7f} {y:+.7f}\n" for x, y in points))
        lines = ["PLOP", "G F", "", "LOAD s.dat", "PANE", "OPER", f"VISC {re:.10g}", "ITER 200",
                 "VPAR", f"N {TABLE_N_CRIT:g}", f"XTR {TABLE_TRIP:g} {TABLE_TRIP:g}", "",
                 "FNEW 0.5 0.0"]
        for i, alpha in enumerate(alphas):
            lines += [f"ALFA {alpha:.10g}", f"CPWR {i}.txt", "FMOM"]
        raw, _ = xfoil_hinge._run("\n".join([*lines, "", "QUIT"]) + "\n", folder,
                                  # A pipe in blocks would make a slow point look like a hang.
                                  {**env, "GFORTRAN_UNBUFFERED_ALL": "1"}, TIME_LIMIT_S,
                                  xfoil_hinge.OUTPUT_LIMIT_BYTES, len(alphas))
        lifts = {round(found[0], 3): found[2]
                 for found in xfoil_hinge._points(raw.decode(errors="replace"))
                 if np.isfinite(found[2])}
        out = []
        for i, alpha in enumerate(alphas):
            path = Path(folder, f"{i}.txt")
            if round(alpha, 3) in lifts and path.exists():
                rows = [line.split() for line in path.read_text().splitlines()]
                values = [(float(r[0]), float(r[-1])) for r in rows if _numbers(r)]
                out.append((lifts[round(alpha, 3)], np.array(values)))
    return out


def _numbers(row: list[str]) -> bool:
    try:
        return len([float(value) for value in row]) >= 2
    except ValueError:
        return False


def wet_flow(airfoil: hs.Airfoil, hinge: float | None, flap: float, re: float,
             alpha_deg: NDArray[np.float64], env: dict[str, str], *,
             nose_at_no_flap: bool = True) -> Wet:
    """The wet flow over the incidences `alpha_deg` with the flap at `flap` deg, from the lowest to
    the highest lift; points with no solution are not in it. A section with a hinge has the place in
    front of the hinge for `K_fall`; at a flap angle of 0 it has the place of a section with no flap
    (`nose_at_no_flap`) or stays with the hinge. No point: empty arrays."""
    points = np.asarray(flap_shape(airfoil, hinge, np.radians(flap)).coordinates, float)
    end = MID[1] if hinge is None else hinge - BEFORE_HINGE
    nose = hinge is None or (nose_at_no_flap and flap == 0.0)
    places = np.r_[NOSE_STATION if nose else end, np.linspace(MID[0], min(MID[1], end), 41)]
    rows = []
    down = pressures(points, [float(a) for a in alpha_deg[alpha_deg <= 0.0][::-1]], re, env)
    up = pressures(points, [float(a) for a in alpha_deg[alpha_deg > 0.0]], re, env)
    for cl, cp in [*down[::-1], *up]:
        nose = int(np.argmin(cp[:, 0]))
        top, low = cp[: nose + 1][::-1], cp[nose:]
        fall, fall_low = (float(np.max(-np.interp(places, side[:, 0], side[:, 1])))
                          for side in (top, low))
        low_mean, up_mean = (float(np.trapezoid(side[:, 1], side[:, 0])) for side in (low, top))
        peaks = [float(np.max(-side[part, 1])) for side in (top, low)
                 for part in (side[:, 0] <= ZONE, side[:, 0] > ZONE)]
        rows.append((cl, low_mean, low_mean - up_mean, fall, fall_low, *peaks))
    values = np.array(rows).reshape(len(rows), 9)
    if not rows:
        return _wet(values)
    values = values[int(np.argmin(values[:, 0])): int(np.argmax(values[:, 0])) + 1]
    keep = np.r_[True, values[1:, 0] > np.maximum.accumulate(values[:, 0])[:-1]]
    return _wet(values[keep])


def _wet(rows: NDArray[np.float64]) -> Wet:
    cl, low, sides, fall, fall_low = rows.T[:5]
    return Wet(cl, low, sides, fall, fall_low, rows.T[5:])
