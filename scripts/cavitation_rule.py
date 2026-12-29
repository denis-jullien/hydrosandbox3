"""Test of one rule for lift, drag and moment after the start of cavitation (design of 2026-12-28,
section 18), and a check of `K_start` and `K_fall` with the test of Baloga.

    pixi run -e tables python scripts/cavitation_rule.py [--rows]
    pixi run -e tables python scripts/cavitation_rule.py --curves

`--curves` prints the mean curves of the 64A309 and of the 16-309 over `K / K_fall`, for the
"what if" loss of lift of the simulator (`hydrosandbox.sim.cavitation_loss`).

`x = K / K_ref`, with three choices of `K_ref`: the wet lift (L), `K_fall` (F), `K_start` (S). The
curve of a quantity over `x` is the mean of the other sections; the section that is left out is then
predicted. The curves are fits and have no source. The simulator does not read them.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the runner of XFOIL is beside this file
import xfoil_hinge
from hydrosandbox_cfd import baloga, flap_tests, kermeen  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.shape import flap_shape  # pyright: ignore[reportMissingImports]
from lift_ceiling import ALPHA, FALL, FALL_LIMIT, HINGES, OLDEST_K, sections
from section_pressure import Wet, wet_flow

WET_LIFT = 0.2
"""Cases with a smaller wet lift are not in the test."""
CHANGED_DRAG = 0.0025
"""A row has an effect of cavitation when its drag has changed by more than this, or its lift by
more than `FALL`."""
PART = 0.9
"""The part of the rows of each section for "useful"."""
LIFT, DRAG, DRAG_FLOOR, MOMENT = 0.05, 0.20, 0.005, 0.015
"""The limits for "good"; two times these for "useful"."""


@dataclass(frozen=True)
class Case:
    section: str
    alpha: float
    flap: float
    re: float
    k: NDArray[np.float64]
    """From high to low; the first row is the wet one."""
    cl: NDArray[np.float64]
    cd: NDArray[np.float64]
    """NaN: not measured, or not used."""
    cm: NDArray[np.float64]
    """About 0.25 chord."""
    ref: dict[str, float] = field(default_factory=dict)
    """`K_ref` of L, F and S."""
    low_k: float = 0.0
    """`K_fall` of the lower side: rows below it do not count."""
    height: float = 0.0
    """`h` of the rule D2."""

    @property
    def wet_cd(self) -> float:
        return float(self.cd[np.isfinite(self.cd)][0]) if np.isfinite(self.cd).any() else np.nan


type Shape = Callable[[Case], NDArray[np.float64]]
"""The quantity that the curve holds, for each row of a case."""

SHAPES: dict[str, Shape] = {
    "lift": lambda c: c.cl / c.cl[0],
    "drag D1": lambda c: (c.cd - c.wet_cd) / c.k,
    "drag D2": lambda c: (c.cd - c.wet_cd) / c.k / c.height,
    "moment": lambda c: (c.cm - c.cm[0]) / c.cl[0],
}


def cases() -> list[Case]:
    out = []
    for name, re, table in (("4412", kermeen.RE, kermeen.TABLE),
                            ("66(1)-012", kermeen.RE_66, kermeen.TABLE_66)):
        for alpha, rows in table.items():
            out.append(Case(name, alpha, 0.0, re, *np.array(rows).T))
    for (alpha, flap), rows in flap_tests.LIFT_16.items():
        k, cl = np.array(rows).T
        none = np.full(len(k), np.nan)
        out.append(Case("16-309", alpha, flap, flap_tests.RE_16, k, cl, none, none))
    for alpha, flap in baloga.lift_rows():
        rows = baloga.falling(alpha, flap)
        out.append(Case(
            "64A309", alpha, flap, baloga.RE, np.array([row.k for row in rows]),
            np.array([row.cl for row in rows]),
            np.array([np.nan if row.card in baloga.NO_DRAG else row.cd for row in rows]),
            np.array([baloga.quarter(alpha, row) for row in rows])))
    return out


def height(points: NDArray[np.float64], alpha_deg: float) -> float:
    """From the trailing edge to the highest point of the foil, across the flow, in chords."""
    a = np.radians(alpha_deg)
    y = points[:, 1] * np.cos(a) - points[:, 0] * np.sin(a)
    return float(np.max(y) - 0.5 * (y[0] + y[-1]))


def curve(shape: Shape, ref: str, others: Sequence[Case], x: NDArray[np.float64]
          ) -> NDArray[np.float64]:
    """The mean curve of `others` at `x`: the mean of the cases of each section, then of the
    sections. Above the highest `x` of a case it has the value of its wet row, below its lowest `x`
    it has none. NaN: no case has a value there."""
    by_section: dict[str, list[NDArray[np.float64]]] = {}
    for case in others:
        y = shape(case)
        known = np.isfinite(y)
        if known.any():
            own = case.k[known] / case.ref[ref]
            by_section.setdefault(case.section, []).append(
                np.interp(x, own[::-1], y[known][::-1], left=np.nan))
    return _mean([_mean(rows) for rows in by_section.values()])


def _mean(rows: Sequence[NDArray[np.float64]]) -> NDArray[np.float64]:
    values = np.array(rows)
    known = np.isfinite(values)
    count = known.sum(axis=0)
    return np.where(count > 0, np.where(known, values, 0.0).sum(axis=0) / np.maximum(count, 1),
                    np.nan)


def errors(case: Case, quantity: str, value: NDArray[np.float64]
           ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The error of the prediction and its limit for "good", for each row."""
    if quantity == "lift":
        return value - case.cl / case.cl[0], np.full(len(value), LIFT)
    if quantity == "moment":
        return case.cl[0] * value - (case.cm - case.cm[0]), np.full(len(value), MOMENT)
    scale = case.k * (case.height if quantity == "drag D2" else 1.0)
    change = case.cd - case.wet_cd
    return scale * value - change, np.maximum(DRAG * np.abs(change), DRAG_FLOOR)


def counted(case: Case, lift: NDArray[np.float64]) -> NDArray[np.bool_]:
    """The rows that count (section 18.3). `lift` is the lift part of the rule."""
    part, drag = case.cl / case.cl[0], case.cd - case.wet_cd
    # A rule with no value at a row cannot say that the row is wet.
    effect = (np.abs(part - 1.0) > FALL) | ~(np.abs(lift - 1.0) <= FALL) | (
        np.abs(np.nan_to_num(drag)) > CHANGED_DRAG)
    in_range = case.k < OLDEST_K if case.section in HINGES else np.ones(len(part), bool)
    return effect & in_range & (case.k > case.low_k) & (np.arange(len(part)) > 0)


def filled(case: Case, flow: Wet, points: NDArray[np.float64]) -> Case:
    def at(values: NDArray[np.float64]) -> float:
        return float(np.interp(case.cl[0], flow.cl, values))

    return Case(case.section, case.alpha, case.flap, case.re, case.k, case.cl, case.cd, case.cm,
                {"L": float(case.cl[0]), "F": at(flow.fall), "S": at(flow.start)},
                at(flow.fall_low), height(points, case.alpha))


def rule_test(tests: list[Case], show: bool) -> None:
    print("\n| Quantity | K_ref | Section | Rows | Good | Useful | No value | Mean | RMS | "
          "Largest |\n|---|---|---|---|---|---|---|---|---|---|")
    verdict = {}
    for quantity, shape in SHAPES.items():
        for ref in ("L", "F", "S"):
            good = useful = True
            for section in ("4412", "66(1)-012", "16-309", "64A309"):
                found, limits = [], []
                for case in (c for c in tests if c.section == section):
                    others = [c for c in tests if c.section != section]
                    x = case.k / case.ref[ref]
                    lift = curve(SHAPES["lift"], ref, others, x)
                    error, limit = errors(case, quantity, curve(shape, ref, others, x))
                    use = counted(case, lift) & np.isfinite(shape(case))
                    found.extend(error[use])
                    limits.extend(limit[use])
                    if show:
                        for i in np.flatnonzero(use):
                            print(f"  {quantity} {ref} {section} a {case.alpha:g} flap "
                                  f"{case.flap:g} K {case.k[i]:.2f} x {x[i]:.2f}: "
                                  f"{error[i]:+.4f} ({abs(error[i]) / limit[i]:.1f} limits)")
                if not found:
                    continue
                e, m = np.array(found), np.array(limits)
                fine, near = np.abs(e) <= m, np.abs(e) <= 2.0 * m
                good, useful = good and bool(fine.all()), useful and near.mean() >= PART
                known = e[np.isfinite(e)]
                print(f"| {quantity} | {ref} | {section} | {len(e)} | {fine.mean():.0%} | "
                      f"{near.mean():.0%} | {len(e) - len(known)} | {known.mean():+.3f} | "
                      f"{np.sqrt(np.mean(known**2)):.3f} | "
                      f"{known[np.argmax(np.abs(known))]:+.3f} |")
            verdict[f"{quantity} {ref}"] = "good" if good else "useful" if useful else "miss"
    print("\nResult:", verdict)


def fall_k(k: NDArray[np.float64], cl: NDArray[np.float64]) -> tuple[float, float, float] | None:
    """The K at which the lift is `FALL` below the wet lift for the last time, on a line between two
    rows, and the K of these rows. `None`: the test does not get there."""
    level = (1.0 - FALL) * cl[0]
    for i in range(len(k) - 1, 0, -1):
        if cl[i] < level <= cl[i - 1]:
            part = (level - cl[i]) / (cl[i - 1] - cl[i])
            return float(k[i] + part * (k[i - 1] - k[i])), float(k[i]), float(k[i - 1])
    return None


def start_test(flows: dict[tuple[str, float, float], Wet]) -> None:
    """Section 18.4: the two limits of the warning against the test of Baloga."""
    print("\n| Incidence | Flap | Wet lift | K_start, test | Place | Gone at K | K_start, XFOIL | "
          "Difference |\n|---|---|---|---|---|---|---|---|")
    off = []
    for (alpha, flap), rows in baloga.TABLE.items():
        flow, wet = flows["64A309", flap, baloga.RE], baloga.falling(alpha, flap)[0]
        starts = [(row.k, mark[1:]) for row in rows for mark in row.mark.split(",")
                  if mark.startswith("+")]
        if not starts or not flow.cl[0] <= wet.cl <= flow.cl[-1]:
            print(f"| {alpha:g} | {flap:g} | {wet.cl:.3f} | no value | | | | |")
            continue
        k, place = max(starts)
        gone = max((row.k for row in rows if f"-{place[0]}" in row.mark), default=float("nan"))
        value = float(np.interp(wet.cl, flow.cl, flow.start))
        off.append(value - k)
        print(f"| {alpha:g} | {flap:g} | {wet.cl:.3f} | {k:.2f} | {place} | {gone:.2f} | "
              f"{value:.2f} | {value - k:+.2f} {'good' if abs(value - k) <= FALL_LIMIT else 'miss'}"
              " |")
    e = np.array(off)
    print(f"\nK_start: {np.sum(np.abs(e) <= FALL_LIMIT)} of {len(e)} in {FALL_LIMIT:g}; mean "
          f"{e.mean():+.2f}, lowest {e.min():+.2f}, highest {e.max():+.2f}; too low (warning late) "
          f"by more than the limit: {np.sum(e < -FALL_LIMIT)}")


def fall_test(tests: list[Case]) -> None:
    print("\n| Incidence | Flap | Wet lift | K_fall, test | between K | R3 | R3, lower side | "
          "Difference |\n|---|---|---|---|---|---|---|---|")
    off = []
    for case in (c for c in tests if c.section == "64A309"):
        found = fall_k(case.k, case.cl)
        if found is None:
            print(f"| {case.alpha:g} | {case.flap:g} | {case.cl[0]:.3f} | no fall down to K "
                  f"{case.k[-1]:.2f} | | {case.ref['F']:.2f} | {case.low_k:.2f} | |")
            continue
        k, below, above = found
        off.append(case.ref["F"] - k)
        print(f"| {case.alpha:g} | {case.flap:g} | {case.cl[0]:.3f} | {k:.2f} | {below:.2f} and "
              f"{above:.2f} | {case.ref['F']:.2f} | {case.low_k:.2f} | {off[-1]:+.2f} "
              f"{'good' if abs(off[-1]) <= FALL_LIMIT else 'miss'} |")
    e = np.array(off)
    print(f"\nK_fall: {np.sum(np.abs(e) <= FALL_LIMIT)} of {len(e)} in {FALL_LIMIT:g}; mean "
          f"{e.mean():+.2f}, lowest {e.min():+.2f}, highest {e.max():+.2f}")


def section_curve(tests: Sequence[Case], section: str, quantity: str, x: NDArray[np.float64]
                  ) -> NDArray[np.float64]:
    """The mean of the cases of `section` over `x = K / K_fall`, only where K is above `K_fall` of
    the lower side."""
    rows = []
    for case in (c for c in tests if c.section == section):
        y = SHAPES[quantity](case)
        known = np.isfinite(y)
        found = np.interp(x, case.k[known][::-1] / case.ref["F"], y[known][::-1], left=np.nan)
        rows.append(np.where(x * case.ref["F"] > case.low_k, found, np.nan))
    return _mean(rows)


def print_curves(tests: Sequence[Case]) -> None:
    x = np.arange(4, 13) / 10.0
    print("x", x.tolist())
    for section, quantity in (("64A309", "lift"), ("16-309", "lift"), ("64A309", "drag D1"),
                              ("64A309", "moment")):
        values = np.round(section_curve(tests, section, quantity, x), 3)
        print(section, quantity, values.tolist())


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--rows", action="store_true", help="print each point")
    parser.add_argument("--curves", action="store_true",
                        help="print the mean curves of the two flapped sections only")
    args = parser.parse_args()
    flows, ready = filled_cases()
    if args.curves:
        print_curves(ready)
        return
    rule_test(ready, args.rows)
    start_test(flows)
    fall_test(ready)


def filled_cases() -> tuple[dict[tuple[str, float, float], Wet], list[Case]]:
    """The wet flows of XFOIL by section, flap angle and Reynolds number, and the cases with their
    limits."""
    xfoil_hinge.programs()
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(xfoil_hinge.preload_library())
    shapes, tests = sections(), cases()
    keys = sorted({(c.section, c.flap, c.re) for c in tests}
                  | {("64A309", flap, baloga.RE) for _, flap in baloga.TABLE})
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        flows = dict(zip(keys, pool.map(
            lambda key: wet_flow(shapes[key[0]], HINGES.get(key[0]), key[1], key[2], ALPHA, env),
            keys), strict=True))
    ready = []
    for case in tests:
        flow = flows[case.section, case.flap, case.re]
        if not flow.cl[0] <= case.cl[0] <= flow.cl[-1]:
            print(f"no result: {case.section} {case.alpha:g} deg, flap {case.flap:g} deg: XFOIL "
                  f"has no lift of {case.cl[0]:.3f} (up to {flow.cl[-1]:.3f})")
            continue
        points = np.asarray(flap_shape(shapes[case.section], HINGES.get(case.section),
                                       np.radians(case.flap)).coordinates, float)
        ready.append(filled(case, flow, points))
    return flows, ready


if __name__ == "__main__":
    main()
