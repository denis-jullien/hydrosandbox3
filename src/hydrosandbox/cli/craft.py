"""The commands on the mesh of a craft or a project: `hs check`, `build`, `mesh` and
`stations`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from hydrosandbox.cli.output import GATE_FAILED, SUCCESS, emit, line
from hydrosandbox.cli.project import is_top
from hydrosandbox.craft.build import Craft, load
from hydrosandbox.craft.output import build_folder, first_table, overrides
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import GateFailed, InvalidDefinition
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.project.project import Project

NO_MESH_NOTE = "no mesh key: the mesh gates did not run"
"""The note of `hs check` for a craft with no `mesh` key."""


def run_check(args: argparse.Namespace) -> int:
    if is_top(args.folder):
        return _check_craft(args.folder, as_json=args.json, write=False)
    project = Project.load(args.folder)
    report = mesh_unchecked(
        project.vessel, project.plan, import_report=project.import_report
    ).report
    if args.json:
        emit(report.document())
    else:
        print(report.table())
        failed = len(report.failed())
        print("all gates passed" if report.passed else f"{failed} gate result(s) failed")
    return SUCCESS if report.passed else GATE_FAILED


def run_build(args: argparse.Namespace) -> int:
    if not is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs build takes a top file (a .yaml file); a "
                                "project folder is built already", data={"file": str(args.top)})
    return _check_craft(args.top, as_json=args.json, write=True)


def _check_craft(top: Path, *, as_json: bool, write: bool) -> int:
    """`hs check <top>`, and with `write` `hs build <top>`: the changed sources are read before
    the build folder is written."""
    craft = load(top)
    earlier = build_folder(craft.top).is_dir()
    changed = craft.changed_sources()
    count = len(overrides(craft))
    report = None
    if craft.plan is not None:
        report = mesh_unchecked(craft.vessel, craft.plan, import_report=craft.import_report).report
    build = craft.write() if write else None
    if as_json:
        document: dict[str, Any] = {
            "vessel": {"name": craft.vessel.name, "id": craft.vessel.id},
            "gates": None if report is None else report.document(),
            "note": NO_MESH_NOTE if report is None else None,
            "changed_sources": list(changed), "overrides": count}
        if build is not None:
            document["build"] = str(build)
        emit(document)
    else:
        print(f"vessel {craft.vessel.name} ({craft.vessel.id})")
        if not earlier:
            print("no earlier hs build: no source file to compare")
        else:
            print(f"changed sources since the last hs build: {', '.join(changed)}" if changed
                  else "no source file changed since the last hs build")
        if count:
            print(f"{count} overridden value(s): hs describe {top} --overrides")
        if build is not None:
            print(f"build folder {build}")
        if report is None:
            print(NO_MESH_NOTE)
        else:
            print(report.table())
            failed = len(report.failed())
            print("all gates passed" if report.passed else f"{failed} gate result(s) failed")
    return SUCCESS if report is None or report.passed else GATE_FAILED


def run_mesh(args: argparse.Namespace) -> int:
    vessel, plan, import_report = _mesh_input(args.folder)
    made = mesh_unchecked(vessel, plan, import_report=import_report)
    report = made.report
    if not report.passed:
        error = GateFailed(
            f"{len(report.failed())} gate result(s) failed; no file written to {args.out}",
            data=report.document(),
        )
        if args.json:
            emit({"error": error.document()})
        else:
            print(report.table())
            print(line(error.kind, error.message), file=sys.stderr)
        return GATE_FAILED
    files = paraview(made, args.out)
    if args.pictures:
        files += pictures(args.out)
    if args.json:
        emit({"files": [str(path) for path in files], "made_by": made.made_by})
    else:
        print("\n".join(str(path) for path in files))
    return SUCCESS


def _mesh_input(path: Path) -> tuple[Vessel[Any], MeshPlan, ImportReport | None]:
    """The vessel, the plan and the import report of a project folder or of a top file."""
    if not is_top(path):
        project = Project.load(path)
        return project.vessel, project.plan, project.import_report
    craft: Craft = load(path)
    if craft.plan is None:
        raise InvalidDefinition(
            f"{path}: the craft has no `mesh` key, so it has no mesh plan. Add it to the top "
            "file, as `mesh: {dt_s: 0.005, reference_speed_ms: 6.0, speed_range_ms: [4.0, "
            "10.0]}`.", data={"file": str(path)})
    return craft.vessel, craft.plan, craft.import_report


def run_stations(args: argparse.Namespace) -> int:
    elements = None if args.elements is None else [
        name.strip() for name in str(args.elements).split(",") if name.strip()]
    file, rows = first_table(args.top, args.part, args.count, args.spacing, elements)
    if args.json:
        emit({"file": str(file), "rows": rows})
    else:
        print(file)
    return SUCCESS

