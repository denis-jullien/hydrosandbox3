"""The commands `python -m hydrosandbox_cfd ...`:

    hinge ...               the hinge slopes of a part of a craft file (below)
    run <work>              run the cases of a task folder that have no result; 0, 1, 2 as below
    cloud offers            the machines that a rented task can take now; it rents nothing
    cloud list              our rented machines and disks that exist
    cloud delete <name>     delete one of them

`hinge <craft file> <part> --re <Re> [--re ...]
--work <folder> [--cores 12] [--max-cost 5]`
(pixi task `cfd-hinge`; with `--max-cost` the cases run on a rented machine).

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
from hydrosandbox_cfd.case import CASE_HOURS, CaseResult, SectionCase
from hydrosandbox_cfd.cloud import (
    PREFIX,
    SUPPLIERS,
    Cloud,
    CloudError,
    Machine,
    Tools,
    choose,
    supplier_machine,
)
from hydrosandbox_cfd.foam import NoCaps, NoSystemdSession, OpenFoamMissing, Scope
from hydrosandbox_cfd.task import (
    MAX_CASES,
    CaseFailed,
    Local,
    Runner,
    ScopeMaker,
    Task,
    attach,
    hinge_points,
    hinge_slopes,
    run_any,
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
    # The command makes only section cases.
    points = cast("tuple[SectionCase, ...]", task.cases)
    outcomes = cast("list[CaseResult | CaseFailed]", task.outcomes())
    checks = []
    complete = True
    n = 0
    for job in jobs:
        for re in res:
            found = outcomes[n:n + 5]
            cases = [{"alpha_deg": c.alpha_deg, "flap_deg": c.flap_deg,
                      **_case_line(o, folder)}
                     for c, o, folder in zip(points[n:n + 5], found, task.folders[n:n + 5],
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


def run_task(work: Path, *, runner: Runner, scope: ScopeMaker, tools: Tools | None) -> int:
    """`run`: the cases of the task folder `work` that have no result."""
    try:
        task = attach(work, runner=runner, scope=scope, tools=tools)
        task.wait()
    except (OSError, ValueError, OpenFoamMissing, NoSystemdSession, CloudError) as exc:
        print(f"run: {exc}", file=sys.stderr)
        return 2
    failed = [o for o in task.outcomes() if isinstance(o, CaseFailed)]
    for case in failed:
        print(f"run: {case}", file=sys.stderr)
    return 1 if failed else 0


def cloud_command(args: argparse.Namespace, machine: Machine) -> int:
    """`cloud offers`, `cloud list` and `cloud delete`."""
    if args.what == "offers":
        offers = machine.offers(not args.no_spot)
        for at_once in (4, 12, 40):
            fit = [o for o in offers if o.cores >= at_once]
            if not fit:
                print(f"{at_once} cores: no machine (price list, zone or quota)")
                continue
            c = choose(fit, [CASE_HOURS] * at_once, None)
            print(f"{at_once} cores: {c.offer.type} in {c.offer.zone}, {c.offer.cores} physical "
                  f"cores, {c.offer.price_per_hour:.3f} $ for one hour")
        return 0
    ours = {m.name: m for m in machine.listed()}
    if args.what == "list":
        for m in ours.values():
            print(f"{m.name}  zone {m.zone}  {m.address or 'no address (a disk, or stopped)'}")
        if not ours:
            print("no machine and no disk of ours")
        return 0
    if args.name not in ours or not args.name.startswith(PREFIX):
        print(f"cloud: there is no machine {args.name!r} of ours", file=sys.stderr)
        return 2
    machine.delete(args.name, ours[args.name].zone)
    if any(m.name == args.name for m in machine.listed()):
        print(f"cloud: {args.name} is still in the list", file=sys.stderr)
        return 1
    print(f"{args.name} is deleted")
    return 0


def main(argv: Sequence[str] | None = None, *, runner: Runner = run_any,
         scope: ScopeMaker = Scope, tools: Tools | None = None) -> int:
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
    hinge.add_argument("--cores", type=int,
                       help=f"cases at the same time, 1 to {MAX_CASES} here (default "
                            f"{MAX_CASES}); on a rented machine the default is one for each core")
    hinge.add_argument("--max-cost", type=float,
                       help="run on a rented machine, with this limit of the cost in US dollars")
    run = commands.add_parser("run", help="run the cases of a task folder that have no result")
    run.add_argument("work", type=Path, help="the folder of the task (it has a task.json)")
    run.add_argument("--no-caps", action="store_true",
                     help="no memory caps: for a rented machine, which has no systemd session")
    rented = commands.add_parser("cloud", help="our rented machines")
    kinds = rented.add_subparsers(dest="what", required=True)
    for what in ("offers", "list", "delete"):
        sub = kinds.add_parser(what)
        sub.add_argument("--supplier", choices=list(SUPPLIERS), default="google")
        if what == "offers":
            sub.add_argument("--no-spot", action="store_true", help="machines at the full price")
        if what == "delete":
            sub.add_argument("name")
    args = parser.parse_args(argv)
    if args.command == "run":
        return run_task(args.work, runner=runner, scope=NoCaps if args.no_caps else scope,
                        tools=tools)
    if args.command == "cloud":
        try:
            return cloud_command(args, tools.machine(args.supplier) if tools
                                 else supplier_machine(args.supplier))
        except CloudError as exc:
            print(f"cloud: {exc}", file=sys.stderr)
            return 2

    try:
        on = (Local(cores=MAX_CASES if args.cores is None else args.cores)
              if args.max_cost is None else Cloud(max_cost=args.max_cost, cores=args.cores))
        jobs = part_jobs(args.craft, args.part)
        cases = [case for job in jobs for re in args.re
                 for case in hinge_points(job.airfoil, cast(float, job.hinge_x_over_c), re)]
        task = submit(cases, on=on, work=args.work, runner=runner, scope=scope,
                      tools=tools)
    except (Refused, ValueError, FileExistsError) as exc:
        print(f"hinge: {exc}", file=sys.stderr)
        return 2
    try:
        task.wait()
    except (OpenFoamMissing, NoSystemdSession, CloudError) as exc:
        print(f"hinge: {exc}", file=sys.stderr)
        return 2
    data, complete = report(task, jobs, args.re)
    print(json.dumps(data, indent=1))
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
