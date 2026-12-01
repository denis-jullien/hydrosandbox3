"""The commands on a project folder: `hs new-reference`, `describe` and `project types`; and
`hs cad solids`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, cast

from hydrosandbox.cad.session import AxesMap, open_step
from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.describe import describe
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.project.project import PLAN_FILE, REPORT_FILE, VESSEL_FILE, Project
from hydrosandbox.project.typegen import typed_module

REFERENCE_DT_S = 0.005
REFERENCE_SPEED_MS = 6.0
REFERENCE_SPEED_RANGE_MS = (4.0, 10.0)
"""The mesh plan settings of `hs new-reference`."""
REFERENCE_SITE = "hs new-reference"
"""The declaration site of each record of a project that `hs new-reference` writes."""
CAD_SOLIDS_SITE = "hs cad solids"
"""The declaration site of the axes map and the CAD session that `hs cad solids` makes: the
command, not the line of the launcher script of one machine."""

TARGET = "a project folder (it holds vessel.json and mesh_plan.json)"
"""The help text of the folder argument of `hs describe`, `check`, `mesh` and `project types`."""


# Commands


def run_new_reference(args: argparse.Namespace) -> int:
    folder: Path = args.folder
    present = [
        name for name in (VESSEL_FILE, PLAN_FILE, REPORT_FILE) if (folder / name).exists()
    ]
    if present:
        raise InvalidDefinition(
            f"project folder {folder} holds {', '.join(present)} already; give a new folder "
            "(hs new-reference does not overwrite a project)",
            data={"folder": str(folder), "present": present},
        )
    vessel = _sited(reference_boat())
    plan = _sited(
        MeshPlan.for_vessel(
            vessel,
            dt_s=REFERENCE_DT_S,
            reference_speed_ms=REFERENCE_SPEED_MS,
            speed_range_ms=REFERENCE_SPEED_RANGE_MS,
        )
    )
    Project(vessel, plan).save(folder)
    files = [str(folder / VESSEL_FILE), str(folder / PLAN_FILE)]
    if args.json:
        emit({"files": files, "vessel": vessel.id, "plan": plan.id})
    else:
        print("\n".join(files))
    return SUCCESS


def _sited[T](obj: T) -> T:
    """`obj` made again from its document, with each `declared_at` set to `REFERENCE_SITE` (the
    line of the launcher script means nothing in a project file)."""

    def site(value: object) -> object:
        if isinstance(value, dict):
            record = cast(dict[str, object], value)
            return {
                key: REFERENCE_SITE if key == "declared_at" else site(item)
                for key, item in record.items()
            }
        if isinstance(value, list):
            return [site(item) for item in cast(list[object], value)]
        return value

    return cast(T, from_document(cast(dict[str, Any], site(to_document(obj)))))


def run_describe(args: argparse.Namespace) -> int:
    project = Project.load(args.folder)
    description = describe(project.vessel, project.plan, project.import_report)
    if args.json:
        emit(description.document())
    else:
        print(description.text())
    return SUCCESS


def run_types(args: argparse.Namespace) -> int:
    source = typed_module(Project.load(args.folder), folder=str(args.folder))
    if args.json:
        emit({"module": source})
    else:
        print(source, end="")
    return SUCCESS


def run_cad_solids(args: argparse.Namespace) -> int:
    names = [name.strip() for name in str(args.axes).split(",")]
    if len(names) != 3:
        raise InvalidDefinition(
            f"--axes {args.axes!r}: give three CAD axes separated by commas, as \"-x,+y,-z\"",
            data={"axes": args.axes},
        )
    try:
        origin = tuple(float(value) for value in str(args.origin).split(","))
    except ValueError:
        origin = ()
    if len(origin) != 3:
        raise InvalidDefinition(
            f"--origin {args.origin!r}: give three numbers separated by commas, as \"0,88,0\"",
            data={"origin": args.origin},
        )
    axes = AxesMap(names[0], names[1], names[2], (origin[0], origin[1], origin[2]),
                   declared_at=CAD_SOLIDS_SITE)
    with open_step(args.file, unit=args.unit, axes=axes, declared_at=CAD_SOLIDS_SITE) as session:
        table = session.solids()
    if args.json:
        emit({
            "file": str(args.file),
            "unit": args.unit,
            "axes": {"forward": axes.forward, "starboard": axes.starboard, "down": axes.down,
                     "origin": list(axes.origin)},
            "solids": [row.as_row() for row in table],
        })
    else:
        print(f"{'solid':>5}  {'box min (m)':<28}  {'box max (m)':<28}  {'extent (m)':<28}  "
              f"{'volume (m3)':>11}  {'faces':>5}")
        for row in table:
            print(f"{row.index:>5}  {vec(row.bbox_min_m):<28}  {vec(row.bbox_max_m):<28}  "
                  f"{vec(row.extent_m):<28}  {row.volume_m3:>11.4e}  {row.faces:>5}")
    return SUCCESS

