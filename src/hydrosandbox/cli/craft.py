"""The commands on the mesh of a craft file or a project folder: `hs check` and `hs mesh`.

The text starts with the line `head_line` (the path and the values of the parameters); the JSON
document holds the set of the values under `"set"` (`hydrosandbox.cli.target`)."""

from __future__ import annotations

import argparse
import sys

from hydrosandbox.cli.output import GATE_FAILED, SUCCESS, emit, line
from hydrosandbox.cli.project import store_of
from hydrosandbox.cli.target import head_line, load_target, solve_of
from hydrosandbox.errors import GateFailed
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.mesh.mesh import mesh_unchecked


def run_check(args: argparse.Namespace) -> int:
    target = load_target(args.path)
    solve = solve_of(target, "check")
    report = mesh_unchecked(target.craft, solve, store=store_of(args)).report
    if args.json:
        emit({**report.document(), "set": target.set_name})
    else:
        print(head_line(target))
        print(report.table())
        failed = len(report.failed())
        print("all gates passed" if report.passed else f"{failed} gate result(s) failed")
    return SUCCESS if report.passed else GATE_FAILED


def run_mesh(args: argparse.Namespace) -> int:
    target = load_target(args.path)
    solve = solve_of(target, "mesh")
    made = mesh_unchecked(target.craft, solve, store=store_of(args))
    report = made.report
    if not report.passed:
        error = GateFailed(
            f"{len(report.failed())} gate result(s) failed; no file written to {args.out}",
            data=report.document(),
        )
        if args.json:
            emit({"error": error.document()})
        else:
            print(head_line(target))
            print(report.table())
            print(line(error.kind, error.message), file=sys.stderr)
        return GATE_FAILED
    files = paraview(made, args.out)
    if args.pictures:
        files += pictures(args.out)
    if args.json:
        emit({"files": [str(path) for path in files], "made_by": made.made_by,
              "set": target.set_name})
    else:
        print(head_line(target))
        print("\n".join(str(path) for path in files))
    return SUCCESS
