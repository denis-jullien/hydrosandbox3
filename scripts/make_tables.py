"""Make the drag tables of a file of jobs with NeuralFoil and keep them in the store (design 6.5,
19.36). It runs in the pixi environment `tables`:

    pixi run -e tables make-tables <jobs file>

A build with `hs.Solve(tables="kept")` that misses a table writes the jobs file and prints this
command (`hydrosandbox.solver.table_jobs.kept_solve`); `hydrosandbox.solver.table_jobs.write_jobs`
writes such a file for the jobs of `hs.tables_needed(craft, solve, store=store)`. The file names
the store folder. For each job that the store does not keep, the script makes one table and keeps
it under the key of the job (`<store>/drag_table/<key>.npz`, the table file of `hs.SectionTable`):

- incidence: `TABLE_ALPHA_DEG` (-16 to +20 deg in steps of 0.5);
- Reynolds axis: `table_re_axis` over the Reynolds range of the job (uniform in `log10`, a ratio
  of 1.5 at most between nodes);
- flap axis, for a job with a hinge: `table_flap_axis` over the flap range of the job (uniform,
  a step of 5 deg at most); a job with no hinge has the one flap value 0;
- two settings, in the order of `SETTINGS`: free (`xtr` `TABLE_FREE_XTR`, 1.0) and tripped
  (`xtr` `trip_x_over_c` of the job on the two sides), `n_crit` of the job, the NeuralFoil model
  `TABLE_MODEL` (numbers of design 19.36).

It also keeps the highest and the lowest lift of the section with no flap (`lift_ends`), at each
Reynolds node of the table and at 9 million (`section_stall.HOLD_RE`), on its own, so a table that
the store keeps is not made again for it. One run adds it to each table of the store that does not
have it, also to those of other crafts.

A jobs file of the kind `cavitation_table` (`hs.build(..., cavitation=True)` writes it) asks for
the cavitation tables of the same sections: XFOIL makes them (`main_cavitation`).

The flap is `aerosandbox.Airfoil.add_control_surface(deflection=<deg, down positive>,
hinge_point_x=<hinge>)`. A positive flap angle of `hs` moves the trailing edge toward the lower
side, so the two signs are the same; the script checks it with `cl` and stops when it fails.

A table with a hinge has the hinge value too (`ch`, `ch_cl`): XFOIL makes it, one process for each
sweep of the incidence at one flap node and Reynolds node (`scripts/xfoil_hinge.py`; no screen
opens). The hinge value is of the tripped setting only (transition forced at `trip_x_over_c` on
the two sides, `n_crit` of the job): XFOIL tripped is 6 to 16 % above the measured slopes of Toll
on the NACA 0009, the free setting is far off on the slope with the incidence, and XFOIL fails on
many cells of it. The sweeps of one table run at the same time in threads: the cores of the machine
less 2, 12 at most. XFOIL (`xfoil`) and the C compiler (`cc`) are programs of the system; the
script needs them only for a job with a hinge, and it stops at the start, with their names,
when one is missing. Rules of the hinge value:

- The coordinates of a sweep are the coordinates that NeuralFoil gets for that flap angle
  (`hydrosandbox_cfd.shape.flap_shape`, also the shape of the CFD tool), so the lift, the
  drag and the hinge moment of a table are of one shape.
- The hinge point given to XFOIL is `(hinge, y)`: `y` is the camber line of the section with no
  flap at the hinge place, for each flap angle. Aerosandbox turns the aft part about a point of
  the lower side for a positive angle and of the upper side for a negative angle, so the point of
  the turn is two points. A flap has one hinge axis, and the hinge axis of XFOIL is on the mean
  surface.
- A point that did not converge is a hole. A hole between two converged points of its sweep gets
  the value on the line between them in the incidence (`fill_holes`), and the table counts them
  (`ch_filled`). A hole at an end of a sweep stays a hole. Nothing is extrapolated. A sweep
  with fewer than `LEAST_POINTS` converged points is an empty cell: all NaN, no failure, and the
  table counts it (`ch_empty`). The job fails only when no cell of the flap node nearest 0
  has a value; the message names the section.
- A point did not converge when XFOIL prints `VISCAL:  Convergence failed` for it. The warnings
  of the boundary-layer march (`MRCHDU: Convergence failed at ...`) are not a failure.
- XFOIL is killed at a line with NaN, after 3 failed points in a row (the count starts again at
  the downward part), at the output limit, after 3 s of silence and at the time limit
  (`scripts/xfoil_hinge.py`); a process that ends by itself before its last point is a kill of
  the kind "ended". The points not reached are holes.
- `ch_cl_gap` is the largest `abs(ch_cl - cl[tripped])` at the flap node nearest 0 from -5 to
  +5 deg; NaN when no point there has the two values (the gap is not checked).
  The script prints it and the largest value of the whole table with its cell.

It prints, for each table: the time, the count of holes filled, the count of holes left in `ch`,
and the largest `abs(ch_cl - cl)` with its cell. It prints, for each table and setting, the
smallest confidence of all cells and of the cells at the flap node nearest 0, and the ends of
the sweep that are open. The rules are in the package
(`hydrosandbox.definition.section_table`) beside `TABLE_MAKER_VERSION`: raise the version when
this script or a rule changes. Each table has the tool text `TABLE_TOOL`; the script stops before
it makes a table when the installed NeuralFoil and aerosandbox are not the versions of that text
(the docstring of `TABLE_MAKER_VERSION` says what to do after an update). NeuralFoil is not a
dependency of `src/` or `tests/`.
"""

import argparse
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import neuralfoil  # pyright: ignore[reportMissingImports]
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the runner of XFOIL is beside this file
import xfoil_hinge
from hydrosandbox_cfd.shape import flap_shape, hinge_point  # pyright: ignore[reportMissingImports]
from section_pressure import wet_flow

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import HOLD_RE
from hydrosandbox.definition.section_table import (
    ENDS_ALPHA_DEG,
    HINGE_TOOL,
    SETTINGS,
    TABLE_ALPHA_DEG,
    TABLE_FREE_XTR,
    TABLE_MODEL,
    TABLE_TOOL,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.solver.cavitation_tables import KIND as CAVITATION_KIND
from hydrosandbox.solver.cavitation_tables import (
    LIMITS,
    CavitationTable,
    cavitation_axes,
    cavitation_key,
    keep_cavitation,
    kept_cavitation,
)
from hydrosandbox.solver.drag_tables import branch_of
from hydrosandbox.solver.table_jobs import (
    TableJob,
    jobs_kind,
    keep_ends,
    keep_table,
    kept_ends,
    kept_sweeps,
    kept_with_no_ends,
    read_jobs,
)
from hydrosandbox.store import Store

MAX_WORKERS = 12
"""The most XFOIL processes at the same time: a cap of 12, or the cores of the machine less 2
when there are fewer."""

LEAST_POINTS = 5
"""The least count of converged points of one sweep of the hinge value (a call of the plan). A
sweep with fewer is an empty cell (all NaN)."""

GAP_ALPHA_DEG = 5.0
"""`ch_cl_gap` is taken over the incidences from `-GAP_ALPHA_DEG` to `GAP_ALPHA_DEG`, at the flap
node nearest 0."""


def installed_tool() -> str:
    """The tool text of the installed maker (the form of `TABLE_TOOL`)."""
    return (f"scripts/make_tables.py, neuralfoil {neuralfoil.__version__} {TABLE_MODEL}, "
            f"aerosandbox {asb.__version__}")


def aero(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float, re: float, xtr: float,
         n_crit: float, alpha_deg: np.ndarray = TABLE_ALPHA_DEG):
    shape = flap_shape(airfoil, hinge, flap_rad)
    out = neuralfoil.get_aero_from_airfoil(
        shape, alpha_deg, re, n_crit=n_crit, xtr_upper=xtr, xtr_lower=xtr,
        model_size=TABLE_MODEL,
    )
    return {k: np.asarray(out[k], float) for k in ("CL", "CD", "CM", "analysis_confidence")}


def fill_holes(alpha_deg: np.ndarray, values: np.ndarray) -> tuple[np.ndarray, int]:
    """`values` with each hole (NaN) between two converged points on the line between them in
    `alpha_deg`, and the count of the holes that were filled. A hole at an end of the sweep stays
    a hole. `alpha_deg` is increasing."""
    values = np.asarray(values, float)
    alpha = np.asarray(alpha_deg, float)
    good = np.isfinite(values)
    if not good.any():
        return values.copy(), 0
    first, last = np.flatnonzero(good)[[0, -1]]
    inside = ~good & (np.arange(values.size) > first) & (np.arange(values.size) < last)
    filled = values.copy()
    filled[inside] = np.interp(alpha[inside], alpha[good], values[good])
    return filled, int(inside.sum())


class _Sweep(NamedTuple):
    ch: np.ndarray
    cl: np.ndarray
    filled: int
    version: str
    killed: str
    cell: str
    empty: bool


def _hinge_sweep(job: TableJob, flap: float, re: float) -> _Sweep:
    """One sweep of XFOIL at one flap angle and Reynolds number, with the tripped setting (the
    transition forced at `trip_x_over_c` on the two sides), holes filled. A sweep with fewer than
    `LEAST_POINTS` converged points is an empty cell: all NaN."""
    assert job.hinge_x_over_c is not None
    hinge = job.hinge_x_over_c
    shape = flap_shape(job.airfoil, hinge, flap)
    point = hinge_point(job.airfoil, hinge)
    sweep = xfoil_hinge.hinge_sweep(np.asarray(shape.coordinates, float), point, TABLE_ALPHA_DEG,
                                    re, job.n_crit, job.trip_x_over_c)
    cell = f"flap {math.degrees(flap):g} deg, Re {re:.4g}"
    if int(np.isfinite(sweep.ch).sum()) < LEAST_POINTS:  # an empty cell: no value at all
        nothing = np.full(TABLE_ALPHA_DEG.shape, np.nan)
        return _Sweep(nothing, nothing.copy(), 0, sweep.version, sweep.killed, cell, True)
    ch, filled = fill_holes(TABLE_ALPHA_DEG, sweep.ch)
    cl, _ = fill_holes(TABLE_ALPHA_DEG, sweep.cl)
    return _Sweep(ch, cl, filled, sweep.version, sweep.killed, cell, False)


def largest_gap(ch_cl: np.ndarray, cl: np.ndarray,
                limit_deg: float | None = None) -> tuple[float, tuple[int, ...] | None]:
    """The largest `abs(ch_cl - cl)` over the points that have both, and its index. With
    `limit_deg`, only the points with an incidence from `-limit_deg` to `limit_deg`. NaN and None
    when no point has both."""
    difference = np.abs(ch_cl - cl)
    if limit_deg is not None:
        difference = np.where(np.abs(TABLE_ALPHA_DEG) <= limit_deg, difference, np.nan)
    difference[~np.isfinite(difference)] = -1.0
    at = np.unravel_index(int(np.argmax(difference)), difference.shape)
    if difference[at] < 0.0:
        return float("nan"), None
    return float(difference[at]), tuple(int(i) for i in at)


def hinge_value(job: TableJob, flaps: np.ndarray, re: np.ndarray) -> dict[str, Any]:
    """The fields of the hinge value of `job` (the arguments of `hs.SectionTable` but
    `ch_cl_gap`, which needs `cl`), of the tripped setting: the sweeps run in threads, one XFOIL
    process each. `main` checks the programs one time, before the first job with a hinge; a
    sweep stops with the names of the programs when XFOIL or the C compiler is missing."""
    shape = (flaps.size, re.size, TABLE_ALPHA_DEG.size)
    ch, ch_cl = np.full(shape, np.nan), np.full(shape, np.nan)
    cells = [(f, r) for f in range(flaps.size) for r in range(re.size)]
    workers = max(1, min(MAX_WORKERS, (os.cpu_count() or 1) - 2))
    xfoil_hinge.preload_library()  # one build, before the threads start
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_hinge_sweep, job, float(flaps[f]), float(re[r]))
                   for f, r in cells]
        try:
            sweeps = [future.result() for future in futures]
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise
    for (f, r), sweep in zip(cells, sweeps, strict=True):
        ch[f, r], ch_cl[f, r] = sweep.ch, sweep.cl
    silent = [sweep.cell for sweep in sweeps if not sweep.version]
    if silent:
        raise SystemExit(
            f"the section {job.airfoil.name} ({job.section}): XFOIL printed no version text in "
            f"{len(silent)} sweeps (first: {silent[0]}); XFOIL did not start or printed nothing"
        )
    versions = {sweep.version for sweep in sweeps}
    if len(versions) != 1:
        raise SystemExit(
            f"the section {job.airfoil.name} ({job.section}): the sweeps give more than one "
            f"XFOIL version: {sorted(versions)}"
        )
    near = int(np.argmin(np.abs(flaps)))
    if all(sweep.empty for (f, _), sweep in zip(cells, sweeps, strict=True) if f == near):
        raise SystemExit(
            f"the section {job.airfoil.name} ({job.section}): no sweep at the flap node nearest "
            f"0 ({math.degrees(flaps[near]):g} deg) has a value"
        )
    kinds = Counter(reason for sweep in sweeps for reason in sweep.killed.split(",") if reason)
    count = sum(1 for sweep in sweeps if sweep.killed)
    print(f"  {job.airfoil.name}: {count} of {len(sweeps)} sweeps ended by a kill "
          f"{dict(sorted(kinds.items()))}", flush=True)
    return {"ch": ch, "ch_cl": ch_cl, "hinge_tool": f"{HINGE_TOOL}, {versions.pop()}, tripped",
            "ch_filled": sum(sweep.filled for sweep in sweeps),
            "ch_empty": sum(sweep.empty for sweep in sweeps)}


def make_table(job: TableJob) -> hs.SectionTable:
    airfoil, hinge, n_crit = job.airfoil, job.hinge_x_over_c, job.n_crit
    re = table_re_axis(*job.re_range)
    flaps = table_flap_axis(job.flap_range_rad) if job.flap_range_rad is not None else np.zeros(1)
    shape = (len(SETTINGS), flaps.size, re.size, TABLE_ALPHA_DEG.size)
    arrays = {key: np.zeros(shape) for key in ("cl", "cd", "cm", "confidence")}
    xtr_of = {"free": TABLE_FREE_XTR, "tripped": job.trip_x_over_c}
    for s, xtr in enumerate(xtr_of[setting] for setting in SETTINGS):
        for f, flap in enumerate(flaps):
            for r, value in enumerate(re):
                out = aero(airfoil, hinge, float(flap), float(value), xtr, n_crit)
                arrays["cl"][s, f, r], arrays["cd"][s, f, r] = out["CL"], out["CD"]
                arrays["cm"][s, f, r] = out["CM"]
                arrays["confidence"][s, f, r] = out["analysis_confidence"]
    if hinge is not None:
        mid = re.size // 2
        up = aero(airfoil, hinge, math.radians(5.0), float(re[mid]), job.trip_x_over_c,
                  n_crit)["CL"]
        zero = aero(airfoil, hinge, 0.0, float(re[mid]), job.trip_x_over_c, n_crit)["CL"]
        at = int(np.argmin(abs(TABLE_ALPHA_DEG)))
        if not up[at] > zero[at]:
            raise SystemExit(
                f"{job.key} {airfoil.name}: the flap +5 deg gives cl {up[at]:.4f} at "
                f"{TABLE_ALPHA_DEG[at]:g} deg and Re {re[mid]:.4g}, not more than cl "
                f"{zero[at]:.4f} at flap 0: a positive flap angle must give more lift (the sign "
                "of the flap of aerosandbox is not the sign of hs)"
            )
    hinge_fields: dict[str, Any] = {}
    if hinge is not None:
        hinge_fields = hinge_value(job, flaps, re)
        near = int(np.argmin(np.abs(flaps)))
        tripped = SETTINGS.index("tripped")
        hinge_fields["ch_cl_gap"] = largest_gap(hinge_fields["ch_cl"][near],
                                                arrays["cl"][tripped, near], GAP_ALPHA_DEG)[0]
    return hs.SectionTable(
        section=job.section, name=airfoil.name, hinge_x_over_c=hinge,
        tool=TABLE_TOOL, n_crit=n_crit,
        trip_x_over_c=job.trip_x_over_c, alpha_deg=TABLE_ALPHA_DEG, re=re, flap_rad=flaps,
        **arrays, **hinge_fields,
    )


def lift_ends(job: TableJob) -> np.ndarray:
    """`SectionTable.lift_ends` of the table of `job`: the ends of a sweep to `ENDS_ALPHA_DEG` with
    no flap, for each of `SETTINGS`, at each Reynolds node and then at `HOLD_RE`."""
    xtr_of = {"free": TABLE_FREE_XTR, "tripped": job.trip_x_over_c}
    sweeps = np.array([[aero(job.airfoil, None, 0.0, float(re), xtr_of[setting], job.n_crit,
                             ENDS_ALPHA_DEG)["CL"]
                        for re in (*table_re_axis(*job.re_range), HOLD_RE)]
                       for setting in SETTINGS])
    return np.stack([sweeps.max(axis=-1), sweeps.min(axis=-1)], axis=-1)


def make_cavitation(job: TableJob) -> CavitationTable:
    """The cavitation table of `job` (`hydrosandbox.solver.cavitation_tables`): one sweep of XFOIL
    for each flap angle and Reynolds number, in threads."""
    flaps, re = cavitation_axes(job)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(xfoil_hinge.preload_library())

    def one(cell: tuple[float, float]) -> np.ndarray:
        flap, reynolds = cell
        wet = wet_flow(job.airfoil, job.hinge_x_over_c, math.degrees(flap), reynolds,
                       TABLE_ALPHA_DEG, env, nose_at_no_flap=False)
        rows = np.full((1 + len(LIMITS), TABLE_ALPHA_DEG.size), np.nan)
        rows[:, : wet.cl.size] = wet.cl, *wet.peaks, wet.fall, wet.fall_low
        return rows

    workers = max(1, min(MAX_WORKERS, (os.cpu_count() or 1) - 2))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        cells = list(pool.map(one, [(float(f), float(r)) for f in flaps for r in re]))
    values = np.array(cells).reshape(flaps.size, re.size, 1 + len(LIMITS), TABLE_ALPHA_DEG.size)
    return CavitationTable(job.section, job.airfoil.name, job.hinge_x_over_c,
                           "scripts/section_pressure.py, XFOIL, tripped", re, flaps,
                           values[:, :, 0], np.moveaxis(values[:, :, 1:], 2, 0))


def main_cavitation(folder: Path, jobs: tuple[TableJob, ...]) -> None:
    """Make and keep the cavitation table of each job that the store does not keep."""
    store = Store(folder)
    xfoil_hinge.programs()
    for job in jobs:
        if kept_cavitation(store, job) is not None:
            print(f"{cavitation_key(job)} {job.airfoil.name}: kept already")
            continue
        start = time.perf_counter()
        table = make_cavitation(job)
        keep_cavitation(store, job, table)
        lifts = np.isfinite(table.cl).sum(axis=-1)
        print(f"{cavitation_key(job)} {job.airfoil.name}: hinge {table.hinge_x_over_c}, flap nodes "
              f"{table.flap_rad.size}, Reynolds nodes {table.re.size}, {int((lifts < 2).sum())} "
              f"empty cells, {int(lifts.min())} to {int(lifts.max())} points for a cell, "
              f"{time.perf_counter() - start:.1f} s", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("jobs", type=Path, help="the jobs file (table_jobs.write_jobs)")
    args = parser.parse_args()
    if jobs_kind(args.jobs) == CAVITATION_KIND:
        main_cavitation(*read_jobs(args.jobs))
        return
    tool = installed_tool()
    if tool != TABLE_TOOL:
        raise SystemExit(
            f"the installed maker is {tool!r}, the package needs {TABLE_TOOL!r}: install the "
            "versions of pixi.lock (pixi install -e tables), or, after an update, follow the "
            "docstring of TABLE_MAKER_VERSION"
        )
    folder, jobs = read_jobs(args.jobs)
    store = Store(folder)
    print(f"{len(jobs)} jobs, store {folder}")
    if any(job.hinge_x_over_c is not None and kept_sweeps(store, job) is None for job in jobs):
        xfoil_hinge.programs()
    others = [job for job in kept_with_no_ends(store) if job.key not in {j.key for j in jobs}]
    for job in (*jobs, *others):
        if kept_ends(store, job) is None:
            ends = lift_ends(job)
            keep_ends(store, job, ends)
            print(f"{job.key} {job.airfoil.name}: lift at Re {HOLD_RE:g} " + ", ".join(
                f"{low:.3f} to {high:.3f} ({setting})"
                for setting, (high, low) in zip(SETTINGS, ends[:, -1], strict=True)))
    for job in jobs:
        if kept_sweeps(store, job) is not None:
            print(f"{job.key} {job.airfoil.name}: kept already")
            continue
        start = time.perf_counter()
        table = make_table(job)
        keep_table(store, job, table)
        print(f"{job.key} {job.airfoil.name}: hinge {table.hinge_x_over_c}, "
              f"Re {table.re[0]:.4g}..{table.re[-1]:.4g} ({table.re.size}), "
              f"flap nodes {table.flap_rad.size}, digest {table.digest}, "
              f"{time.perf_counter() - start:.1f} s")
        if table.ch is not None and table.ch_cl is not None:
            whole, at = largest_gap(table.ch_cl, table.cl[SETTINGS.index("tripped")])
            cell = "no cell" if at is None else (
                f"flap {math.degrees(table.flap_rad[at[0]]):g} deg, Re {table.re[at[1]]:.4g}, "
                f"incidence {table.alpha_deg[at[2]]:g} deg")
            gap = ("not checked (no point with the two values)"
                   if table.ch_cl_gap is None or math.isnan(table.ch_cl_gap)
                   else f"{table.ch_cl_gap:.4f}")
            print(f"  hinge value (tripped): {table.ch.size} ch values, {table.ch_filled} holes "
                  f"filled, {int(np.isnan(table.ch).sum())} left, {table.ch_empty} empty cells; "
                  f"largest |ch_cl - cl| {gap} within {GAP_ALPHA_DEG:g} deg at "
                  f"the flap node nearest 0, {whole:.4f} over the whole table at {cell}")
            for f_i, r_i in zip(*np.nonzero(np.isnan(table.ch).all(axis=-1)), strict=True):
                print(f"  empty cell: flap {math.degrees(table.flap_rad[f_i]):g} deg, "
                      f"Re {table.re[r_i]:.4g}")
        for setting in SETTINGS:
            branch = branch_of(table, setting)
            near = int(np.argmin(abs(table.flap_rad)))
            print(f"  {setting:8} confidence min {branch.confidence_min:.3f} "
                  f"(flap node {near}, nearest 0: {branch.confidence[near].min():.3f}), "
                  f"open low {int(branch.open_low.sum())}/{branch.open_low.size}, "
                  f"open high {int(branch.open_high.sum())}/{branch.open_high.size}")


if __name__ == "__main__":
    main()
