"""Run HS on the cases of `scripts/compare_cases.py` that have no HS record yet.

    pixi run python scripts/compare_hs.py --jobs           # the section tables that are missing
    pixi run -e tables make-tables <the file that it names>
    pixi run python scripts/compare_hs.py <case> ...       # no name: all of `NAMES`

The tables are kept results of the default store. Each case writes
`docs/validation/compare/results/<case>_hs.json`. The settings, all on the reference engine with
the free surface "wave" (or "none" for a condition with no free surface):
- `lattice`: the lattice alone, no section table;
- `tripped`: lift "factors" with the section table, transition forced at 0.05 of the chord (the
  default of HS);
- `free`: the same with natural transition (n_crit 9);
- `lattice fine`: the lattice with 1.5 times the rings and two times the strips, at the middle
  speed only, `FINE_MOST` conditions or less: the mesh check.

`martinezbarbera2025` here is one row only, for the lift of each part: the full HS record is
check C9 of `lift.json` and check M4 of `free_surface.json`.
"""

import itertools
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_cases as cases
from compare_cases import Case, Condition

import hydrosandbox as hs
from hydrosandbox.cli.kept import default_kept_folder
from hydrosandbox.health import texts
from hydrosandbox.solver.table_jobs import write_jobs
from hydrosandbox.store import Store

RESULTS = cases.COMPARE / "results"
NAMES = ("day2019", "wilson1983_calm", "jacobs1936", "weber1951", "kramer2018", "perali2024",
         *(f"beaver2009_{foil}" for foil in cases.BEAVER_FOILS))
SETTINGS = ("lattice", "tripped", "free", "lattice fine")
SHARE = 6
"""The largest count of conditions of one process."""
FINE_MOST = 12
"""The largest count of conditions of the mesh check, spread over the list."""
THREADS = 2
WORKERS = max(1, min(8, (os.cpu_count() or 1) // (THREADS + 1)))


def solve_of(case: Case, speed: float, surface: bool, fine: bool = False) -> hs.Solve:
    """The solve at `speed`: a time step of one ring chord of travel."""
    rings, strips = case.chordwise, case.strips
    if fine:
        rings, strips = rings * 3 // 2, strips * 2
    return hs.Solve(
        dt_s=case.chord_m / (rings * speed), reference_speed_ms=speed,
        speed_range_ms=(0.95 * speed, 1.05 * speed), step_ratio_limits=(0.2, 5.0),
        parts={p.name: hs.PartMesh(rings, least_strips=strips)
               for p in case.craft.lifting_parts()},
        density_kgm3=case.density_kgm3, viscosity_m2s=case.viscosity_m2s, engine="reference",
        free_surface="wave" if surface else "none", lift="lattice")


def wide_solve(case: Case) -> hs.Solve:
    """The solve of the table jobs: all the speeds of the case in one range."""
    speeds = cases.speeds(case)
    return solve_of(case, speeds[-1], False).with_(
        speed_range_ms=(0.95 * speeds[0], 1.05 * speeds[-1]))


def groups(case: Case, setting: str) -> list[tuple[Condition, ...]]:
    """The conditions of one setting in shares of `SHARE` or less, each with one speed and with a
    free surface or none: one build for each share."""
    speeds = cases.speeds(case)
    found = []
    for speed in speeds[len(speeds) // 2:][:1] if setting == "lattice fine" else speeds:
        for surface in (True, False):
            group = [c for c in case.conditions
                     if c.speed_ms == speed and (c.depth_m is not None) == surface]
            if setting == "lattice fine":
                group = group[::math.ceil(len(group) / FINE_MOST) or 1]
            found += itertools.batched(group, SHARE)
    return found


def run(name: str, setting: str, group: tuple[Condition, ...]) -> list[dict[str, Any]]:
    """The rows of one share. It runs in a process of its own (`main`)."""
    from hydrosandbox.mesh.mesh import mesh_unchecked
    from hydrosandbox.solver.layout import layout
    from hydrosandbox.solver.table_jobs import kept_solve

    case = cases.CASES[name]()
    solve = solve_of(case, group[0].speed_ms, group[0].depth_m is not None,
                     setting == "lattice fine")
    if setting in ("tripped", "free"):
        wide = wide_solve(case).with_(tables="kept")
        tables = kept_solve(case.craft, layout(case.craft, mesh_unchecked(case.craft, wide)),
                            wide, Store(default_kept_folder())).tables
        solve = solve.with_(tables=tables, transition=setting, lift="factors")
    sim = hs.build(case.craft, hs.mesh(case.craft, solve), solve)
    return [{**asdict(c), **forces(case, sim, c)} for c in group]


def forces(case: Case, sim: Any, c: Condition) -> dict[str, Any]:
    a, r = math.radians(c.alpha_deg), math.radians(c.roll_deg)
    ahead = np.array([math.cos(a), math.sin(r) * math.sin(a), math.cos(r) * math.sin(a)])
    up = -np.array([-math.sin(a), math.sin(r) * math.cos(a), math.cos(r) * math.cos(a)])
    motion = dict(zip((hs.flight.surge, hs.flight.sway, hs.flight.heave),
                      (float(v) for v in c.speed_ms * ahead), strict=True))
    flaps = [f for p in case.craft.lifting_parts() for f in getattr(p, "flaps", ())]
    pose = None if c.depth_m is None else {
        hs.flight.height: -c.depth_m, hs.flight.pitch: a, hs.flight.roll: r}
    result = sim.captive(hs.Captive(motion, {f.angle: math.radians(c.flap_deg) for f in flaps},
                                    pose=pose))
    pressure = 0.5 * case.density_kgm3 * c.speed_ms**2 * case.area_m2
    force = np.asarray(result.total_wrench_body[:3], float)
    side = force - (force @ ahead) * ahead
    lift = math.copysign(float(np.linalg.norm(side)), float(side @ up))
    return {"cl": lift / pressure, "cd": -float(force @ ahead) / pressure,
            "health": list(texts(result.health_lines))}


def kitefoil_parts() -> dict[str, Any]:
    """The lift of each part of the kitefoil, deep, at 4 m/s (default tables, no free surface):
    LL has the two foils only."""
    import built_crafts

    typed = built_crafts.typed_project("kitefoil")
    d = cases.data("martinezbarbera2025_deep")
    water = d["water"]
    solve = typed.solve.with_(density_kgm3=water["density_kgm3"], engine="reference",
                              viscosity_m2s=water["viscosity_m2s"], lift="factors",
                              tables=built_crafts.typed_tables("kitefoil"), transition="tripped")
    sim = hs.build(typed.craft, hs.mesh(typed.craft, typed.solve), solve)
    pressure = 0.5 * water["density_kgm3"] * 16.0 * d["reference_area_m2"]
    rows = []
    for alpha in (-2.5, 0.0, 2.5, 5.0):
        a = math.radians(alpha)
        result = sim.captive(hs.Captive({hs.flight.surge: 4.0 * math.cos(a),
                                         hs.flight.heave: 4.0 * math.sin(a)}))
        up = np.array([math.sin(a), 0.0, -math.cos(a)])
        loads: Any = result.loads
        rows.append({"alpha_deg": alpha, "cl": {
            p.name: float(np.asarray(loads.of(p).wrench_body[:3]) @ up) / pressure
            for p in typed.craft.parts},
            "cl_total": float(np.asarray(result.total_wrench_body[:3]) @ up) / pressure})
    return {"parts": rows}


def main() -> None:
    # The processes share the cores: the numeric libraries of each one get `THREADS` threads.
    for library in ("OPENBLAS", "OMP", "MKL"):
        os.environ[f"{library}_NUM_THREADS"] = str(THREADS)
    store = Store(default_kept_folder())
    if sys.argv[1:] == ["--jobs"]:
        jobs = {job.key: job for name in NAMES for case in (cases.CASES[name](),)
                for job in hs.tables_needed(case.craft, wide_solve(case), store=store)}
        if store.folder is None:
            raise ValueError("the default store has no folder")
        print(write_jobs(jobs.values(), store.folder) if jobs else "no table is missing")
        return
    RESULTS.mkdir(exist_ok=True)
    for name in sys.argv[1:] or [*NAMES, "martinezbarbera2025"]:
        start = time.perf_counter()
        if name == "martinezbarbera2025":
            found = kitefoil_parts()
        else:
            case = cases.CASES[name]()
            with ProcessPoolExecutor(WORKERS, get_context("spawn")) as pool:
                shares = {s: [pool.submit(run, name, s, g) for g in groups(case, s)]
                          for s in reversed(SETTINGS)}
                found = {"runs": {s: [row for share in found for row in share.result()]
                                  for s, found in shares.items()}}
        path = RESULTS / f"{name}_hs.json"
        path.write_text(json.dumps(found, indent=1, sort_keys=True) + "\n")
        print(f"wrote {path} in {time.perf_counter() - start:.0f} s", flush=True)


if __name__ == "__main__":
    main()
