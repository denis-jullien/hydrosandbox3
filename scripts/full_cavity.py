"""The panel method for a full cavity against its source and against a water tunnel test (design of
2026-12-28, section 11.5: gates F2 and F3).

    pixi run -e cfd python scripts/full_cavity.py [--jobs 8]

F2: NACA 16005 on an a = 0.8 mean line, camber 0.03, 4 deg, length 1.5, start 0.01, against
`fine1992` Table C.2. F3: NACA 4412 in the channel of `kermeen1956`, at the incidence where the wet
potential lift is the measured wet lift (this counts), and at the same angle (for information).

The changes of drag and moment are from the wet flow of the same method, as for the CFD. Each point
runs in its own process.
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ProcessPoolExecutor

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")

import numpy as np
from hydrosandbox_cfd import cavity, kermeen
from numpy.typing import NDArray

import hydrosandbox as hs

POINTS = ((4.0, 0.407), (4.0, 0.345), (4.0, 0.260), (8.0, 0.510), (8.0, 0.358), (8.0, 0.218))
SHORTEST_STEADY = 4.0 / 3.0
"""A shorter cavity is not steady (`brennen2014` 8.8): the point is shown and not counted."""


def naca_16005(n: int = 200) -> NDArray[np.float64]:
    """The section of `fine1992` Table C.2, with a closed trailing edge (its Kutta condition)."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, n + 1)))
    front = 0.989665 * np.sqrt(x) - 0.23925 * x - 0.041 * x**2 - 0.5594 * x**3
    b = 1.0 - x
    thick = 0.05 * np.where(x < 0.5, front, 0.01 + 2.325 * b - 3.42 * b**2 + 1.46 * b**3)
    thick -= x * thick[-1]
    a, s = 0.8, np.clip(x, 1e-12, 1.0 - 1e-12)
    g = -(a**2 * (0.5 * np.log(a) - 0.25) + 0.25) / (1.0 - a)
    h = (0.5 * (1.0 - a) ** 2 * np.log(1.0 - a) - 0.25 * (1.0 - a) ** 2) / (1.0 - a) + g
    d = np.abs(a - s) + 1e-12
    mean = ((0.5 * d**2 * np.log(d) - 0.5 * (1.0 - s) ** 2 * np.log(1.0 - s)
             + 0.25 * (1.0 - s) ** 2 - 0.25 * d**2) / (1.0 - a) - s * np.log(s) + g - h * s)
    mean *= 0.03 / mean.max()
    slope = np.gradient(mean, x, edge_order=2)
    slope[0] = slope[1]
    normal = np.stack([-slope, np.ones_like(x)], axis=1) / np.hypot(1.0, slope)[:, None]
    line = np.stack([x, mean], axis=1)
    upper, lower = line + thick[:, None] * normal, line - thick[:, None] * normal
    return np.concatenate([upper[::-1], lower[1:]])


def naca_4412() -> NDArray[np.float64]:
    airfoil = hs.Airfoil.naca4("4412", n=161)
    return np.concatenate([np.asarray(airfoil.upper)[::-1], np.asarray(airfoil.lower)[1:]])


def source() -> str:
    flow = cavity.full_cavity(naca_16005(), 4.0, length=1.5, start=0.01)
    assert flow.k is not None
    lines = ["F2, NACA 16005, 4 deg, length 1.5 (`fine1992` Table C.2)"]
    for name, value, ref, limit in (("K", flow.k, 0.205, 0.02 * 0.205),
                                    ("lift", flow.cl, 0.230, 0.02 * 0.230),
                                    ("drag", flow.cd_pressure, 0.021, 0.001)):
        lines.append(f"  {name:5s} {value:.4f}  source {ref:.3f}  "
                     f"{'good' if abs(value - ref) <= limit else 'MISS'}")
    return "\n".join(lines)


def point(job: tuple[float, float, bool]) -> str:
    alpha, k, same_lift = job
    section, first = naca_4412(), kermeen.TABLE[alpha][0]
    angle = cavity.incidence(section, first.cl, height=kermeen.HEIGHT) if same_lift else alpha
    head = f"  {alpha:g} deg  K {k:.3f}  {'same lift' if same_lift else 'same angle'} {angle:5.2f}"
    wet = cavity.wet(section, angle, height=kermeen.HEIGHT, re=kermeen.RE)
    try:
        flow = cavity.full_cavity(section, angle, k=k, height=kermeen.HEIGHT, re=kermeen.RE)
    except cavity.NoSolution as error:
        return f"{head}  NO RESULT: {error}"
    assert flow.length is not None and flow.lowest is not None
    result = kermeen.compare(alpha, {"cl": wet.cl, "cd": wet.cd, "cm": wet.cm},
                             {"k": k, "cl": flow.cl, "cd": flow.cd, "cm": flow.cm})
    text = "  ".join(f"{q} {result[q]['cfd']:+.4f} ({result[q]['test']:+.4f}) "
                     f"{'good' if result[q]['good'] else 'MISS'}"
                     for q in ("lift part", "drag change", "moment change"))
    row = kermeen.at(alpha, k)
    notes = ("" if flow.length >= SHORTEST_STEADY else "  NOT COUNTED: short") + (
        "  lower side cavitates" if flow.lowest < -0.01 else "")
    return (f"{head}  length {flow.length:.2f}  start {flow.start:.3f}  {text}  | lift "
            f"{flow.cl:.3f} ({row.cl:.3f})  drag {flow.cd:.4f} ({row.cd:.4f})  moment "
            f"{flow.cm:+.3f} ({row.cm:+.3f}){notes}")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--jobs", type=int, default=8)
    jobs = [(a, k, same) for same in (True, False) for a, k in POINTS]
    with ProcessPoolExecutor(parser.parse_args().jobs) as pool:
        first, rows = pool.submit(source), pool.map(point, jobs)
        print(first.result(), "\nF3, NACA 4412 in the channel: value (test)", flush=True)
        for row in rows:
            print(row, flush=True)


if __name__ == "__main__":
    main()
