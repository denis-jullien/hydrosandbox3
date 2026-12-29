"""The method for a cavity that closes on the foil, with a boundary layer, against two water tunnel
tests (design of 2026-12-28, section 14).

    pixi run -e cfd python scripts/partial_cavity.py {B,3} [--jobs 8]

B: the section of `brewer1995` in its channel, with the length of the cavity as input. 3: NACA 4412
in the channel of `kermeen1956`, with K as input: the length is the one that gives this K. The
cavity starts where a laminar layer separates, or before it where the wet pressure falls to the
vapour pressure. The incidence is the one with the measured wet lift
(this counts), and the angle of the test (for information).
"""

from __future__ import annotations

import argparse
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from itertools import pairwise
from typing import Any

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")

import numpy as np
from hydrosandbox_cfd import brewer, kermeen, layer, partial
from scipy.optimize import brentq

import hydrosandbox as hs

POINTS = (4.0, 0.736), (4.0, 0.705), (4.0, 0.661), (8.0, 1.684), (8.0, 1.506), (8.0, 1.331)
LONGEST_STEADY = 0.75
"""A longer cavity is not steady (`brennen2014` 8.8)."""
SHORTEST = 0.05
"""The shortest cavity that is tried, in chords."""
LENGTHS = 8
"""Lengths at which K is calculated before the root is found between two of them."""


def good(value: float, low: float, high: float) -> str:
    return "good" if low <= value <= high else "MISS"


def source(row: brewer.Row) -> str:
    settings: dict[str, Any] = {"re": brewer.RE, "height": brewer.HEIGHT, "n_crit": brewer.N_CRIT}
    trip = (1.0, brewer.TRIP)
    if row.length == 0.0:
        flow = layer.wet(brewer.points(), brewer.ALPHA_WET, trip=trip, **settings)
        k, own = "", ""
    else:
        flow = layer.with_cavity(brewer.points(), brewer.ALPHA, length=row.length,
                                 start=brewer.START, trip=trip, **settings)
        low, high = min(row.k) - brewer.K_LIMIT, max(row.k) + brewer.K_LIMIT
        k = f"  K {flow.k:.3f} ({min(row.k):.3f} to {max(row.k):.3f}) {good(flow.k, low, high)}"
        own = f", of it cavity {flow.cd_cavity:.4f}"
    counted = "" if row.length < 0.35 else "  NOT COUNTED"
    return (f"  length {row.length:.1f}  lift {flow.cl:.4f} ({row.cl:.4f}, code {row.cl_code:.4f}) "
            f"{good(flow.cl / row.cl - 1.0, -brewer.LIFT_LIMIT, brewer.LIFT_LIMIT)}  "
            f"drag {flow.cd:.4f} ({row.cd:.4f}, code {row.cd_code:.4f}{own}) "
            f"{good(flow.cd / row.cd - 1.0, -brewer.DRAG_LIMIT, brewer.DRAG_LIMIT)}{k}{counted}")


def root(function: Any, low: float, high: float) -> float:
    result: Any = brentq(function, low, high, xtol=1e-3)
    return float(result)


def naca_4412() -> np.ndarray:
    airfoil = hs.Airfoil.naca4("4412", n=161)
    return np.concatenate([np.asarray(airfoil.upper)[::-1], np.asarray(airfoil.lower)[1:]])


def point(job: tuple[float, float, bool]) -> str:
    alpha, k, same_lift = job
    points, first = naca_4412(), kermeen.TABLE[alpha][0]
    settings: dict[str, Any] = {"re": kermeen.RE, "height": kermeen.HEIGHT}
    angle = alpha
    if same_lift:
        angle = root(lambda a: layer.wet(points, a, **settings).cl - first.cl, alpha - 3.0,
                     alpha + 1.0)
    head = f"  {alpha:g} deg  K {k:.3f}  {'same lift' if same_lift else 'same angle'} {angle:5.2f}"
    wet = layer.wet(points, angle, **settings)
    start = layer.separation(points, angle, **settings)
    nose = int(np.argmax(wet.speed > 0.0))
    below = np.flatnonzero(-wet.cp[nose:] >= k)
    if len(below):
        place = max(float(wet.x[nose + below[0]]), 0.0)
        start = place if start is None else min(start, place)
    if start is None:
        return f"{head}  NO RESULT: no laminar separation, and no pressure below vapour"

    def at(length: float) -> layer.CavityLayer:
        return layer.with_cavity(points, angle, length=length, start=start, **settings)

    found: list[tuple[float, float]] = []
    failed: Counter[str] = Counter()
    for length in np.linspace(start + SHORTEST, LONGEST_STEADY, LENGTHS):
        try:
            found.append((float(length), at(float(length)).k))
        except (layer.NoLayer, partial.NoCavity) as error:
            failed[f"{type(error).__name__}, {error}"] += 1
    head += f"  start {start:.3f}"
    pairs = [(a, b) for (a, ka), (b, kb) in pairwise(found)
             if (ka - k) * (kb - k) <= 0.0]
    if not pairs:
        text = ", ".join(f"{b:.3f} at {a:.2f}" for a, b in found) or "none"
        why = "; ".join(f"{n} x {reason}" for reason, n in failed.items()) or "none"
        return f"{head}  NO RESULT. K found: {text}. Lengths with no flow: {why}"
    try:
        flow = at(root(lambda a: at(a).k - k, *pairs[-1]))
    except (layer.NoLayer, partial.NoCavity) as error:
        return f"{head}  NO RESULT: {error}"
    result = kermeen.compare(alpha, {"cl": wet.cl, "cd": wet.cd, "cm": wet.cm},
                             {"k": k, "cl": flow.cl, "cd": flow.cd, "cm": flow.cm}, kermeen.TABLE)
    text = "  ".join(f"{q} {result[q]['cfd']:+.4f} ({result[q]['test']:+.4f}) "
                     f"{'good' if result[q]['good'] else 'MISS'}"
                     for q in ("lift part", "drag change", "moment change"))
    row = kermeen.at(alpha, k, kermeen.TABLE)
    return (f"{head}  length {flow.still.length:.3f}  {text}  | lift {flow.cl:.3f} ({row.cl:.3f})  "
            f"drag {flow.cd:.4f} ({row.cd:.4f})")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("gate", choices=("B", "3"))
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    print(f"gate {args.gate}: value (test)", flush=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        if args.gate == "B":
            jobs = [pool.submit(source, row) for row in (brewer.WET, *brewer.ROWS)]
        else:
            jobs = [pool.submit(point, (a, k, same)) for same in (True, False) for a, k in POINTS]
        for done in as_completed(jobs):
            print(done.result(), flush=True)


if __name__ == "__main__":
    main()
