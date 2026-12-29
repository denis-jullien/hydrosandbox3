"""Test of a ceiling for the lift of a cavitating section (design of 2026-12-28, section 15).

    pixi run -e tables python scripts/lift_ceiling.py [--rows]

The pressure on the upper side is not below the vapour pressure, so that side gives a lift
coefficient of K at most. The lower side stays wet, and its mean pressure coefficient `P` comes from
the viscous solution of XFOIL, read at the lift of the test. The rules are of section 15.2:

    R1   min(wet lift, K + P(wet lift))
    R2   min(wet lift, L) with L = K + P(L)
    B    min(wet lift, K)
    R3   the lift starts to fall at the highest -Cp of fixed places on the upper side

The exit code is 0 when R1 is good or useful by section 15.4. The simulator does not read this.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import numpy as np
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the runner of XFOIL is beside this file
import xfoil_hinge
from hydrosandbox_cfd import flap_tests, kermeen  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.shape import flap_shape  # pyright: ignore[reportMissingImports]

import hydrosandbox as hs
from hydrosandbox.definition.section_table import TABLE_N_CRIT, TABLE_TRIP

GOOD, USEFUL, USEFUL_PART = 0.05, 0.10, 0.9
"""Limits of the error, as a part of the wet lift, and the part of the points for "useful"."""
READING = 0.02
"""The error in the lift coefficient that is good at each wet lift."""
FALL = 0.05
"""The lift has started to fall when it is this part below the wet lift."""
FALL_LIMIT = 0.15
"""Limit of R3, in K."""
MID = (0.30, 0.70)
NOSE_STATION = 0.15
BEFORE_HINGE = 0.05
ALPHA = np.arange(-9.0, 12.25, 0.5)
HINGES = {"16-309": flap_tests.HINGE, "64A309": flap_tests.HINGE}
TIME_LIMIT_S = 20.0
"""For one XFOIL process; a sweep with no hang takes less than 15 s."""
OLDEST_K = 1.3
"""The rows of the two flap tests above this K are not in the test (section 15.3)."""


@dataclass(frozen=True)
class Case:
    section: str
    alpha: float
    flap: float
    re: float
    wet: float
    wet_k: float
    rows: tuple[tuple[float, float], ...]
    """(K, lift), from high to low K, without the wet row."""


@dataclass(frozen=True)
class Wet:
    """The wet flow of one section and flap angle over the incidence."""

    cl: NDArray[np.float64]
    low: NDArray[np.float64]
    """The mean of Cp over the lower side."""
    sides: NDArray[np.float64]
    """The lift from the pressure of the two sides, for a check against `cl`."""
    fall: NDArray[np.float64]
    """`K_fall` of R3."""
    start: NDArray[np.float64]
    """`K_start`: the highest -Cp of the two sides."""


def section_64a() -> NDArray[np.float64]:
    """NACA 64A309: 0.9 of the thickness of the 64A010 on 0.75 of the camber of the 64A410 (choice:
    the source gives no ordinates)."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, 121)))
    thin, cambered = asb.Airfoil("naca64a010"), asb.Airfoil("naca64a410")
    half = 0.9 * np.asarray(thin.local_thickness(x), float) / 2.0
    line = 0.75 * np.asarray(cambered.local_camber(x), float)
    half[0] = line[0] = 0.0
    upper, lower = np.stack([x, line + half], axis=1), np.stack([x, line - half], axis=1)
    return np.concatenate([upper[::-1], lower[1:]])


def sections() -> dict[str, hs.Airfoil]:
    naca = np.asarray(asb.Airfoil("naca4412").repanel(n_points_per_side=120).coordinates, float)
    points = {"4412": naca, "66(1)-012": kermeen.points_66(), "16-309": flap_tests.points_16(),
              "64A309": section_64a()}
    return {name: hs.Airfoil.from_points(name, value) for name, value in points.items()}


def cases() -> list[Case]:
    out = []
    for name, re, table in (("4412", kermeen.RE, kermeen.TABLE),
                            ("66(1)-012", kermeen.RE_66, kermeen.TABLE_66)):
        for alpha, rows in table.items():
            out.append(Case(name, alpha, 0.0, re, rows[0].cl, rows[0].k,
                            tuple((row.k, row.cl) for row in rows[1:])))
    for name, re, lifts in (("16-309", flap_tests.RE_16, flap_tests.LIFT_16),
                            ("64A309", flap_tests.RE_64A, flap_tests.LIFT_64A)):
        for (alpha, flap), rows in lifts.items():
            kept = tuple(row for row in rows[1:] if row[0] < OLDEST_K)
            out.append(Case(name, alpha, flap, re, rows[0][1], rows[0][0], kept))
    return out


def pressures(points: NDArray[np.float64], alphas: list[float], re: float,
              env: dict[str, str]) -> list[tuple[float, NDArray[np.float64]]]:
    """The lift of XFOIL and the rows (x, Cp) from the trailing edge over the upper side and back,
    for each incidence that has a solution. One process goes through `alphas` in their order. XFOIL
    can hang in deep stall (NACA 16-309): it is stopped, and the points before that stay."""
    with tempfile.TemporaryDirectory(prefix="ceiling-") as folder:
        Path(folder, "s.dat").write_text(
            "s\n" + "".join(f"{x:.7f} {y:+.7f}\n" for x, y in points))
        lines = ["PLOP", "G F", "", "LOAD s.dat", "PANE", "OPER", f"VISC {re:.10g}", "ITER 200",
                 "VPAR", f"N {TABLE_N_CRIT:g}", f"XTR {TABLE_TRIP:g} {TABLE_TRIP:g}", ""]
        for i, alpha in enumerate(alphas):
            lines += [f"ALFA {alpha:.10g}", f"CPWR {i}.txt"]
        with Path(folder, "log.txt").open("w") as log:
            try:
                subprocess.run(["xfoil"], input="\n".join([*lines, "", "QUIT"]) + "\n", text=True,
                               stdout=log, stderr=subprocess.DEVNULL, cwd=folder, env=env,
                               timeout=TIME_LIMIT_S, check=False)
                stopped = False
            except subprocess.TimeoutExpired:
                stopped = True
        text = Path(folder, "log.txt").read_text(errors="replace")
        last: dict[float, float] = {}
        now = float("nan")
        for line in text.splitlines():
            if found := xfoil_hinge._LIFT.search(line):
                now = round(float(found.group(1)), 3)
                last[now] = float(found.group(2))
            elif xfoil_hinge._FAILED.search(line):
                last.pop(now, None)
        if stopped:
            last.pop(now, None)  # the text of this point can have no end
        out = []
        for i, alpha in enumerate(alphas):
            path = Path(folder, f"{i}.txt")
            if round(alpha, 3) in last and path.exists():
                rows = [line.split() for line in path.read_text().splitlines()]
                values = [(float(r[0]), float(r[-1])) for r in rows if _numbers(r)]
                out.append((last[round(alpha, 3)], np.array(values)))
    return out


def _numbers(row: list[str]) -> bool:
    try:
        return len([float(value) for value in row]) >= 2
    except ValueError:
        return False


def wet_flow(airfoil: hs.Airfoil, hinge: float | None, flap: float, re: float,
             env: dict[str, str]) -> Wet:
    """The wet flow over `ALPHA` with the flap at `flap` deg, sorted by lift up to the highest lift;
    points with no solution are not in it."""
    points = np.asarray(flap_shape(airfoil, hinge, np.radians(flap)).coordinates, float)
    rows = []
    down = pressures(points, [float(a) for a in ALPHA[ALPHA <= 0.0][::-1]], re, env)
    up = pressures(points, [float(a) for a in ALPHA[ALPHA > 0.0]], re, env)
    for cl, cp in [*down[::-1], *up]:
        nose = int(np.argmin(cp[:, 0]))
        top, low = cp[: nose + 1][::-1], cp[nose:]
        end = MID[1] if hinge is None else hinge - BEFORE_HINGE
        first = NOSE_STATION if hinge is None or flap == 0.0 else end
        places = np.r_[first, np.linspace(MID[0], min(MID[1], end), 41)]
        fall = float(np.max(-np.interp(places, top[:, 0], top[:, 1])))
        low_mean, up_mean = (float(np.trapezoid(side[:, 1], side[:, 0])) for side in (low, top))
        rows.append((cl, low_mean, low_mean - up_mean, fall, float(-cp[:, 1].min())))
    values = np.array(rows)
    values = values[: int(np.argmax(values[:, 0])) + 1]
    keep = np.r_[True, values[1:, 0] > np.maximum.accumulate(values[:, 0])[:-1]]
    return Wet(*values[keep].T)


def ceiling(wet: Wet, k: float) -> float:
    """The lift L = K + P(L): the highest one in the range of the wet flow. NaN: none."""
    rest = k + wet.low - wet.cl
    for i in range(len(rest) - 1, 0, -1):
        if rest[i] <= 0.0 <= rest[i - 1]:
            part = rest[i - 1] / (rest[i - 1] - rest[i])
            return float(wet.cl[i - 1] + part * (wet.cl[i] - wet.cl[i - 1]))
    return float("inf") if rest[-1] > 0.0 else float("nan")


def fall_k(case: Case) -> tuple[float, float, float] | None:
    """The K at which the lift of the test is `FALL` below the wet lift, on a line between two rows,
    and the K of these two rows (low, high). `None`: the test does not get there."""
    level = (1.0 - FALL) * case.wet
    rows = [(case.wet_k, case.wet), *case.rows]
    for i in range(len(rows) - 1, 0, -1):
        (k0, c0), (k1, c1) = rows[i - 1], rows[i]
        if c1 < level <= c0:
            return k1 + (k0 - k1) * (level - c1) / (c0 - c1), k1, k0
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--rows", action="store_true", help="print each point")
    args = parser.parse_args()
    xfoil_hinge.programs()
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(xfoil_hinge.preload_library())
    shapes, tests = sections(), cases()
    keys = sorted({(c.section, c.flap, c.re) for c in tests})
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        flows = dict(zip(keys, pool.map(
            lambda key: wet_flow(shapes[key[0]], HINGES.get(key[0]), key[1], key[2], env), keys),
            strict=True))
    worst = max(float(np.max(np.abs(flow.sides - flow.cl))) for flow in flows.values())
    print(f"XFOIL: {len(flows)} sweeps; largest difference between the lift of XFOIL and the lift "
          f"from its pressures: {worst:.3f}")
    errors: dict[str, dict[str, list[float]]] = {}
    lost: dict[tuple[str, str], list[float]] = {}
    falls: list[tuple[Case, tuple[float, float, float], float]] = []
    for case in tests:
        flow = flows[case.section, case.flap, case.re]
        if not flow.cl[0] <= case.wet <= flow.cl[-1]:
            print(f"no result: {case.section} {case.alpha:g} deg, flap {case.flap:g} deg: "
                  f"XFOIL has no lift of {case.wet:g} (up to {flow.cl[-1]:.3f})")
            continue
        low = float(np.interp(case.wet, flow.cl, flow.low))
        measured = fall_k(case)
        if measured is not None:
            falls.append((case, measured, float(np.interp(case.wet, flow.cl, flow.fall))))
        for k, lift in case.rows:
            rules = {"R1": min(case.wet, k + low),
                     "R2": float(np.minimum(case.wet, ceiling(flow, k))), "B": min(case.wet, k)}
            for name, value in rules.items():
                if np.isnan(value):
                    print(f"no result: {name}, {case.section} {case.alpha:g} deg, flap "
                          f"{case.flap:g} deg, K {k:g}: the wet flow of XFOIL does not go so low")
                    continue
                if lift < (1.0 - FALL) * case.wet:
                    lost.setdefault((name, case.section), []).append((value - lift) / case.wet)
                errors.setdefault(name, {}).setdefault(case.section, []).append(
                    (value - lift) / case.wet)
                errors.setdefault(name + " good", {}).setdefault(case.section, []).append(
                    abs(value - lift) <= max(GOOD * case.wet, READING))
            if args.rows:
                print(f"{case.section:10} a {case.alpha:4g} flap {case.flap:4g} K {k:5.3f} "
                      f"wet {case.wet:.3f} test {lift:+.3f} P {low:+.3f} | " + "  ".join(
                          f"{n} {v:+.3f} ({(v - lift) / case.wet:+.2f})" for n, v in rules.items()))
    result = {}
    print("\n| Rule | Section | Points | Good (0.05) | In 0.10 | Mean | RMS | Largest |\n"
          "|---|---|---|---|---|---|---|---|")
    for rule in ("R1", "R2", "B"):
        good = useful = True
        for section, row in errors[rule].items():
            e, ok = np.array(row), np.array(errors[rule + " good"][section])
            part = float(np.mean(np.abs(e) <= USEFUL))
            good, useful = good and bool(ok.all()), useful and part >= USEFUL_PART
            largest = float(e[np.argmax(np.abs(e))])
            print(f"| {rule} | {section} | {len(e)} | {int(ok.sum())} | {part:.0%} | "
                  f"{np.mean(e):+.3f} | {np.sqrt(np.mean(e**2)):.3f} | {largest:+.3f} |")
        result[rule] = "good" if good else "useful" if useful else "miss"
    print(f"\nOnly the points where the test has lost more than {FALL:.0%} of the wet lift:\n"
          "| Rule | Section | Points | In 0.10 | Mean | RMS | Largest |\n"
          "|---|---|---|---|---|---|---|")
    for (rule, section), row in sorted(lost.items()):
        e = np.array(row)
        print(f"| {rule} | {section} | {len(e)} | {int(np.sum(np.abs(e) <= USEFUL))} | "
              f"{np.mean(e):+.3f} | {np.sqrt(np.mean(e**2)):.3f} | "
              f"{e[np.argmax(np.abs(e))]:+.3f} |")
    print("\n| Section | Incidence | Flap | Lift | K_fall, test | between K | R3 | Difference |\n"
          "|---|---|---|---|---|---|---|---|")
    hits = 0
    for case, (measured, below, above), value in falls:
        hit = abs(value - measured) <= FALL_LIMIT
        hits += hit
        print(f"| {case.section} | {case.alpha:g} | {case.flap:g} | {case.wet:.3f} | "
              f"{measured:.2f} | {below:g} and {above:g} | {value:.2f} | {value - measured:+.3f} "
              f"{'good' if hit else 'miss'} |")
    result["R3"] = f"{hits} of {len(falls)}: " + ("good" if hits == len(falls) else "miss")
    print("\nResult:", result)
    raise SystemExit(0 if result["R1"] != "miss" else 1)


if __name__ == "__main__":
    main()
