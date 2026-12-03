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

The flap is `aerosandbox.Airfoil.add_control_surface(deflection=<deg, down positive>,
hinge_point_x=<hinge>)`. A positive flap angle of `hs` moves the trailing edge toward the lower
side, so the two signs are the same; the script checks it with `cl` and stops when it fails.

It prints, for each table and setting, the smallest confidence of all cells and of the cells at
the flap node nearest 0, and the ends of the sweep that are open. The rules are in the package
(`hydrosandbox.definition.section_table`) beside `TABLE_MAKER_VERSION`: raise the version when
this script or a rule changes. Each table has the tool text `TABLE_TOOL`; the script stops before
it makes a table when the installed NeuralFoil and aerosandbox are not the versions of that text
(the docstring of `TABLE_MAKER_VERSION` says what to do after an update). NeuralFoil is not a
dependency of `src/` or `tests/`.
"""

import argparse
import math
import time
from pathlib import Path

import aerosandbox as asb  # pyright: ignore[reportMissingImports]
import neuralfoil  # pyright: ignore[reportMissingImports]
import numpy as np

import hydrosandbox as hs
from hydrosandbox.definition.section_table import (
    SETTINGS,
    TABLE_ALPHA_DEG,
    TABLE_FREE_XTR,
    TABLE_MODEL,
    TABLE_TOOL,
    table_flap_axis,
    table_re_axis,
)
from hydrosandbox.solver.drag_tables import branch_of
from hydrosandbox.solver.table_jobs import TableJob, keep_table, kept_table, read_jobs
from hydrosandbox.store import Store


def installed_tool() -> str:
    """The tool text of the installed maker (the form of `TABLE_TOOL`)."""
    return (f"scripts/make_tables.py, neuralfoil {neuralfoil.__version__} {TABLE_MODEL}, "
            f"aerosandbox {asb.__version__}")


def selig(airfoil: hs.Airfoil) -> np.ndarray:
    """Coordinates in Selig order: upper surface from the trailing edge to the leading edge, then
    the lower surface to the trailing edge."""
    upper, lower = np.array(airfoil.upper, float), np.array(airfoil.lower, float)
    return np.vstack([upper[::-1], lower[1:]])


def aero(airfoil: hs.Airfoil, hinge: float | None, flap_rad: float, re: float, xtr: float,
         n_crit: float):
    shape = asb.Airfoil(name=airfoil.name, coordinates=selig(airfoil))
    if hinge is not None and flap_rad != 0.0:
        shape = shape.add_control_surface(deflection=math.degrees(flap_rad), hinge_point_x=hinge)
    out = neuralfoil.get_aero_from_airfoil(
        shape, TABLE_ALPHA_DEG, re, n_crit=n_crit, xtr_upper=xtr, xtr_lower=xtr,
        model_size=TABLE_MODEL,
    )
    return {k: np.asarray(out[k], float) for k in ("CL", "CD", "CM", "analysis_confidence")}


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
    return hs.SectionTable(
        section=job.section, name=airfoil.name, hinge_x_over_c=hinge,
        tool=TABLE_TOOL, n_crit=n_crit,
        trip_x_over_c=job.trip_x_over_c, alpha_deg=TABLE_ALPHA_DEG, re=re, flap_rad=flaps,
        **arrays,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("jobs", type=Path, help="the jobs file (table_jobs.write_jobs)")
    args = parser.parse_args()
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
    for job in jobs:
        if kept_table(store, job) is not None:
            print(f"{job.key} {job.airfoil.name}: kept already")
            continue
        start = time.perf_counter()
        table = make_table(job)
        keep_table(store, job, table)
        print(f"{job.key} {job.airfoil.name}: hinge {table.hinge_x_over_c}, "
              f"Re {table.re[0]:.4g}..{table.re[-1]:.4g} ({table.re.size}), "
              f"flap nodes {table.flap_rad.size}, digest {table.digest}, "
              f"{time.perf_counter() - start:.1f} s")
        for setting in SETTINGS:
            branch = branch_of(table, setting)
            near = int(np.argmin(abs(table.flap_rad)))
            print(f"  {setting:8} confidence min {branch.confidence_min:.3f} "
                  f"(flap node {near}, nearest 0: {branch.confidence[near].min():.3f}), "
                  f"open low {int(branch.open_low.sum())}/{branch.open_low.size}, "
                  f"open high {int(branch.open_high.sum())}/{branch.open_high.size}")


if __name__ == "__main__":
    main()
