"""The cavitation margin of a section: the cavitation number at which cavitation starts, over the
incidence, the flap angle and the Reynolds number (design of 2026-12-28, part 1).

    pixi run -e tables python scripts/cavitation_margin.py check
    pixi run -e tables python scripts/cavitation_margin.py table <jobs file> <folder> --speeds 8 12

Cavitation starts where the lowest pressure of the wet flow is the vapour pressure
(`kermeen1956`, `godo2023` 2.7):

    K = (p - p_v) / (rho U^2 / 2)        K_start = -Cp_min

`Cp_min` is the lowest value on the two sides, from the viscous solution of XFOIL
(`scripts/xfoil_hinge.py`), with the transition forced as in the hinge tables. A strip cavitates
when its K is below `K_start`. There is no factor and no smooth step.

`check` compares `K_start` with the water tunnel test of `kermeen1956` on the NACA 4412, at the same
incidence and at the same lift, and then with that of `kermeen1956a` on the NACA 66(1)-012 at the
same lift, which is how the margin is read. `table` reads a jobs file of
`hydrosandbox.solver.table_jobs.write_jobs` and writes `<folder>/<airfoil>.npz` for each job, with
the axes and the rules for holes of `scripts/make_tables.py`. The simulator does not read these
files.

Limits: the flow of XFOIL is 2-D, with no waves and no walls. The test starts later than the lowest
pressure says at low speed, and earlier between 5 and 10 deg (`kermeen1956`). On a smooth model a
narrow peak at the nose starts later too; with a rough nose it agrees (`shen1989`).
"""

from __future__ import annotations

import argparse
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the runner of XFOIL is beside this file
import xfoil_hinge
from hydrosandbox_cfd import kermeen  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.shape import flap_shape, hinge_point  # pyright: ignore[reportMissingImports]
from make_tables import LEAST_POINTS, MAX_WORKERS, fill_holes

import hydrosandbox as hs
from hydrosandbox.definition.section_table import (
    TABLE_ALPHA_DEG,
    TABLE_N_CRIT,
    TABLE_TRIP,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.sim.ventilation import VAPOUR_MARGIN_PA
from hydrosandbox.solver.table_jobs import TableJob, read_jobs

GRAVITY = 9.81
NO_FLAP_HINGE = 0.75
"""XFOIL needs a hinge point for its print. A section with no flap gets this one: the pressure does
not depend on it."""


@dataclass(frozen=True)
class Margin:
    """`cl`, `k_start` and `x_start` (the place of the lowest pressure, x / c) have the axes flap,
    Reynolds number, incidence. NaN where XFOIL has no solution."""

    alpha_deg: NDArray[np.float64]
    re: NDArray[np.float64]
    flap_rad: NDArray[np.float64]
    cl: NDArray[np.float64]
    k_start: NDArray[np.float64]
    x_start: NDArray[np.float64]


def sweep(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float, re: float,
          alpha_deg: NDArray[np.float64], n_crit: float = TABLE_N_CRIT,
          trip: float = TABLE_TRIP) -> NDArray[np.float64]:
    """The rows `cl`, `k_start` and `x_start` over the incidences. All NaN when fewer than
    `LEAST_POINTS` points have a solution; a hole between two points is filled on a line."""
    shape = flap_shape(airfoil, hinge, flap_rad)
    point = hinge_point(airfoil, NO_FLAP_HINGE if hinge is None else hinge)
    got = xfoil_hinge.hinge_sweep(np.asarray(shape.coordinates, float), point, alpha_deg, re,
                                  n_crit, trip)
    rows = np.array([got.cl, -got.cp_min, got.x_cp_min])
    if np.isfinite(rows[1]).sum() < min(LEAST_POINTS, len(alpha_deg)):
        return np.full(rows.shape, np.nan)
    return np.array([fill_holes(alpha_deg, row)[0] for row in rows])


def margin_table(job: TableJob) -> Margin:
    """The margin of the section of `job` over the axes of its section table."""
    re = table_re_axis(*job.re_range)
    flaps = table_flap_axis(job.flap_range_rad) if job.flap_range_rad is not None else np.zeros(1)
    xfoil_hinge.programs()
    xfoil_hinge.preload_library()  # one build, before the threads start

    def one(cell: tuple[float, float]) -> NDArray[np.float64]:
        flap, value = cell
        return sweep(job.airfoil, job.hinge_x_over_c, flap, value, TABLE_ALPHA_DEG, job.n_crit,
                     job.trip_x_over_c)

    with ThreadPoolExecutor(max(1, min(MAX_WORKERS, (os.cpu_count() or 1) - 2))) as pool:
        rows = list(pool.map(one, [(float(flap), float(value)) for flap in flaps for value in re]))
    values = np.array(rows).reshape(flaps.size, re.size, 3, TABLE_ALPHA_DEG.size)
    cl, k_start, x_start = np.moveaxis(values, 2, 0)
    return Margin(TABLE_ALPHA_DEG, re, flaps, cl, k_start, x_start)


def cavitation_number(speed_ms: float, depth_m: float, density: float) -> float:
    """K of a strip at `depth_m` below the surface, with the vapour pressure of the simulator."""
    return (VAPOUR_MARGIN_PA + density * GRAVITY * depth_m) / (0.5 * density * speed_ms**2)


def start_speed(k_start: float, depth_m: float, density: float) -> float:
    """The speed (m / s) at which a strip with `k_start` starts to cavitate."""
    return math.sqrt((VAPOUR_MARGIN_PA + density * GRAVITY * depth_m) / (0.5 * density * k_start))


def free_lift(cl: NDArray[np.float64], k_start: NDArray[np.float64],
              k: float) -> tuple[float, float] | None:
    """The lift range with no cavitation at `k`, around the point of the lowest `k_start`. `None`:
    it cavitates at each lift. An end is NaN where the table ends before cavitation starts."""
    good = np.isfinite(cl) & np.isfinite(k_start)
    cl, margin = cl[good], k_start[good] - k
    best = int(np.argmin(margin))
    if margin[best] > 0.0:
        return None

    def end(step: int) -> float:
        i = best
        while 0 <= i + step < len(cl):
            if margin[i + step] > 0.0:
                part = margin[i] / (margin[i] - margin[i + step])
                return float(cl[i] + part * (cl[i + step] - cl[i]))
            i += step
        return float("nan")

    return end(-1), end(1)


def check() -> bool:
    """Print `K_start` against the test of `kermeen1956`. True when each group of speeds at 0, 2
    and 4 deg is in the limit at the same incidence. The other rows have no limit."""
    points = np.asarray(asb.Airfoil("naca4412").repanel(n_points_per_side=120).coordinates, float)
    airfoil = hs.Airfoil.from_points("naca4412", points)  # the section of the CFD trial
    alpha = np.arange(-2.0, 10.25, 0.5)
    good = True
    print("| Incidence | Speed, m/s | Re | Test K | XFOIL, same incidence | Difference | "
          "XFOIL, same lift | Difference |\n|---|---|---|---|---|---|---|---|")
    for a in kermeen.START:
        for group in kermeen.start_groups(a):
            cl, k, _ = sweep(airfoil, None, 0.0, group.re, alpha)
            same = float(np.interp(a, alpha, k))
            lift = float(np.interp(kermeen.START_CL[a], cl, k))
            passed = abs(same - group.k) <= kermeen.START_LIMIT
            good = good and (passed or a > 4.0)
            mark = "" if a > 4.0 else " good" if passed else " miss"
            print(f"| {a:g} | {group.speed:.1f} | {group.re:.3g} | {group.k:.3f} | {same:.3f} | "
                  f"{same - group.k:+.3f}{mark} | {lift:.3f} | {lift - group.k:+.3f} |")
    return good


def check_66() -> bool:
    """Print `K_start` against the test of `kermeen1956a`, at the lift of the test (design, section
    10). True when each point at 0 to 4 deg is in the limit. The other points have no limit."""
    airfoil = hs.Airfoil.from_points("naca66-012", kermeen.points_66())
    cl, k, x = sweep(airfoil, None, 0.0, kermeen.RE_66, np.arange(-2.0, 10.25, 0.5))
    good = True
    print("\n| Incidence | Lift | Test K | XFOIL, same lift | Difference | Lowest pressure, x / c |"
          "\n|---|---|---|---|---|---|")
    for a, start in kermeen.START_66.items():
        got, place = (float(np.interp(start.cl, cl, row)) for row in (k, x))
        passed = abs(got - start.k) <= kermeen.START_LIMIT
        good = good and (passed or a > 4.0)
        mark = "" if a > 4.0 else " good" if passed else " miss"
        print(f"| {a:g} | {start.cl:.3f} | {start.k:.3f} | {got:.3f} | {got - start.k:+.3f}{mark} "
              f"| {place:.2f} |")
    return good


def show(name: str, table: Margin, speeds: list[float], depth_m: float, density: float) -> None:
    """Print the lift range with no cavitation, at the middle Reynolds number."""
    r = table.re.size // 2
    print(f"\n{name}, Re {table.re[r]:.3g}, depth {depth_m:g} m; the lift coefficients with no "
          "cavitation (end: the table ends first)")
    heads = [f"{v:g} m/s (K {cavitation_number(v, depth_m, density):.2f})" for v in speeds]
    print("| Flap, deg | " + " | ".join(heads) + " |\n|---|" + "---|" * len(speeds))
    for f, flap in enumerate(table.flap_rad):
        cells = []
        for v in speeds:
            if not np.isfinite(table.k_start[f, r]).any():
                cells.append("no solution")
                continue
            got = free_lift(table.cl[f, r], table.k_start[f, r],
                            cavitation_number(v, depth_m, density))
            cells.append("none" if got is None else " to ".join(
                "end" if math.isnan(x) else f"{x:.2f}" for x in got))
        print(f"| {math.degrees(flap):.3g} | " + " | ".join(cells) + " |")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="compare with two water tunnel tests")
    make = commands.add_parser("table", help="make the margin of each section of a jobs file")
    make.add_argument("jobs", type=Path, help="the jobs file (table_jobs.write_jobs)")
    make.add_argument("folder", type=Path, help="the folder of the npz files")
    make.add_argument("--speeds", type=float, nargs="+", default=[], help="m / s, for the print")
    make.add_argument("--depth", type=float, default=0.0, help="m below the surface")
    make.add_argument("--density", type=float, default=1025.0, help="kg / m3")
    args = parser.parse_args()
    if args.command == "check":
        passed = [check(), check_66()]
        raise SystemExit(0 if all(passed) else 1)
    args.folder.mkdir(parents=True, exist_ok=True)
    for job in read_jobs(args.jobs)[1]:
        table = margin_table(job)
        np.savez(args.folder / f"{job.airfoil.name}.npz",
                 **{f.name: getattr(table, f.name) for f in fields(table)})
        holes = int(np.isnan(table.k_start).sum())
        print(f"{job.airfoil.name}: {table.k_start.size} points, {holes} with no solution")
        if args.speeds:
            show(job.airfoil.name, table, args.speeds, args.depth, args.density)


if __name__ == "__main__":
    main()
