"""The command `python -m hydrosandbox_cfd hinge <craft file> <part> --re <Re> [--re ...]
--work <folder> [--cores 12]` (pixi task `cfd-hinge`).

It finds the drag table jobs of the part (`hs.tables_needed` with an empty store, so the airfoil
and the hinge are exactly those of the XFOIL table), runs the 5 check points of `hinge_points`
for each hinged table of the part and each Reynolds number, and prints one JSON object: for each
check, the slopes and, for each case, the convergence class, the value, the health flags and the
error. Exit codes: 0 all cases have a value; 1 a case has no value; 2 the command cannot start
(no such part, a part with no flap, a craft file that does not load, no OpenFOAM,
no systemd user session).
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

import hydrosandbox as hs
from hydrosandbox.solver.table_jobs import TableJob
from hydrosandbox.store import Store
from hydrosandbox_cfd.case import CaseResult
from hydrosandbox_cfd.foam import NoSystemdSession, OpenFoamMissing, Scope
from hydrosandbox_cfd.run import run_case
from hydrosandbox_cfd.task import (
    MAX_CASES,
    CaseFailed,
    Local,
    Runner,
    ScopeMaker,
    Task,
    hinge_points,
    hinge_slopes,
    submit,
)


class Refused(Exception):
    """The command cannot start; the message says why."""


def part_jobs(craft_file: Path, part: str) -> tuple[TableJob, ...]:
    """The hinged table jobs that the part `part` of the craft file reads. Raises `Refused` when
    the file does not load, has no solve settings, has no lifting part `part`, or when the part
    reads no table with a hinge (no flap)."""
    try:
        loaded = hs.load(craft_file)
    except hs.HsError as exc:
        raise Refused(str(exc)) from exc
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise Refused(f"the craft file {craft_file} has no solve settings (`solve(p)`): the table "
                      "jobs need its speed range")
    parts = {p.name: p for p in craft.lifting_parts()}
    if part not in parts:
        raise Refused(f"the craft {craft.name!r} has no lifting part {part!r}; its lifting parts: "
                      f"{', '.join(parts)}")
    # A table gets the hinge of any part that reads it, and lists all the parts that read it. So
    # the flap test is on the part itself, not on its tables.
    if not getattr(parts[part], "flaps", ()):
        raise Refused(f"the part {part!r} has no flap")
    try:
        jobs = tuple(job for job in hs.tables_needed(craft, solve, store=Store())
                     if part in job.parts and job.hinge_x_over_c is not None)
    except hs.HsError as exc:
        raise Refused(str(exc)) from exc
    if not jobs:
        raise Refused(f"the part {part!r} has a flap but reads no table with a hinge")
    return jobs


def _case_line(outcome: CaseResult | CaseFailed, folder: Path) -> dict[str, Any]:
    if isinstance(outcome, CaseFailed):
        return {"folder": str(folder), "class": None, "value": None, "flags": [],
                "error": outcome.reason}
    return {"folder": str(folder), "class": outcome.convergence,
            "value": None if outcome.value is None else outcome.value._asdict(),
            "flags": list(outcome.health.get("flags", [])), "error": None}


def report(task: Task, jobs: Sequence[TableJob], res: Sequence[float]) -> tuple[dict, bool]:
    """The JSON object of the command and True when each case has a value. The cases of the task
    are in the order of `jobs`, then `res`, then `hinge_points`."""
    outcomes = task.outcomes()
    checks = []
    complete = True
    n = 0
    for job in jobs:
        for re in res:
            found = outcomes[n:n + 5]
            cases = [{"alpha_deg": c.alpha_deg, "flap_deg": c.flap_deg,
                      **_case_line(o, folder)}
                     for c, o, folder in zip(task.cases[n:n + 5], found, task.folders[n:n + 5],
                                             strict=True)]
            n += 5
            done = [o for o in found if isinstance(o, CaseResult)]
            slopes = None
            if len(done) == 5 and all(o.value is not None for o in done):
                slopes = hinge_slopes(done)._asdict()
            else:
                complete = False
            checks.append({"airfoil": job.airfoil.name, "section": job.section,
                           "table_key": job.key, "hinge": job.hinge_x_over_c, "re": re,
                           "slopes": slopes, "cases": cases})
    return {"work": str(task.work), "slopes_unit": "per degree", "checks": checks}, complete


def main(argv: Sequence[str] | None = None, *, runner: Runner = run_case,
         scope: ScopeMaker = Scope) -> int:
    parser = argparse.ArgumentParser(prog="python -m hydrosandbox_cfd",
                                     description="2-D OpenFOAM RANS checks of flapped sections.")
    commands = parser.add_subparsers(dest="command", required=True)
    hinge = commands.add_parser(
        "hinge", help="the hinge slopes of a part of a craft file (5 cases for each Re)")
    hinge.add_argument("craft", type=Path, help="the craft file (.py)")
    hinge.add_argument("part", help="the name of a lifting part with a flap")
    hinge.add_argument("--re", type=float, action="append", required=True,
                       help="a Reynolds number (give it one time or more)")
    hinge.add_argument("--work", type=Path, required=True,
                       help="the folder of the case folders (outside the repository)")
    hinge.add_argument("--cores", type=int, default=MAX_CASES,
                       help=f"cases at the same time, 1 to {MAX_CASES}")
    args = parser.parse_args(argv)

    try:
        on = Local(cores=args.cores)
        jobs = part_jobs(args.craft, args.part)
        cases = [case for job in jobs for re in args.re
                 for case in hinge_points(job.airfoil, cast(float, job.hinge_x_over_c), re)]
        task = submit(cases, on=on, work=args.work, runner=runner, scope=scope)
    except (Refused, ValueError, FileExistsError) as exc:
        print(f"hinge: {exc}", file=sys.stderr)
        return 2
    try:
        task.wait()
    except (OpenFoamMissing, NoSystemdSession) as exc:
        print(f"hinge: {exc}", file=sys.stderr)
        return 2
    data, complete = report(task, jobs, args.re)
    print(json.dumps(data, indent=1))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
