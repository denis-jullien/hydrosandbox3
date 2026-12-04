"""The commands on a project folder: `hs new-reference` and `describe`; and `hs cad solids`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, cast

from hydrosandbox.axes import axes_of
from hydrosandbox.cad.session import open_step
from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.describe import describe
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.placement import Placement
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.project.project import (
    CRAFT_FILE,
    OLD_VESSEL_FILE,
    SOLVE_FILE,
    Project,
)
from hydrosandbox.store import Store

REFERENCE_DT_S = 0.005
REFERENCE_SPEED_MS = 6.0
REFERENCE_SPEED_RANGE_MS = (4.0, 10.0)
"""The solve settings of `hs new-reference`."""
REFERENCE_SITE = "hs new-reference"
"""The declaration site of each record of a project that `hs new-reference` writes."""
CAD_SOLIDS_SITE = "hs cad solids"
"""The declaration site of the placement and the CAD session that `hs cad solids` makes: the
command, not the line of the launcher script of one machine."""

TARGET = "a project folder (it holds craft.json and solve.json)"
"""The help text of the folder argument of `hs describe`, `check` and `mesh`."""
KEPT = ("the folder of the kept results: the cuts of a part from a STEP file (default: none, the "
        "memory of the command only). Without it a solid craft cuts again on each call (the "
        "kitefoil: about 70 s, the first build of docs/validation/stage3.md); for example the "
        "folder that hs studio uses, "
        "build/<stem>/kept/ beside the top file")
"""The help text of `--kept` of `hs describe`, `check` and `mesh`."""


def store_of(args: argparse.Namespace) -> Store | None:
    """The store of the kept results of `--kept`, or None."""
    kept: Path | None = args.kept
    return None if kept is None else Store(kept)


# Commands


def run_new_reference(args: argparse.Namespace) -> int:
    folder: Path = args.folder
    present = [
        name
        for name in (CRAFT_FILE, SOLVE_FILE, OLD_VESSEL_FILE)
        if (folder / name).exists()
    ]
    if present:
        raise InvalidDefinition(
            f"project folder {folder} holds {', '.join(present)} already; give a new folder "
            "(hs new-reference does not overwrite a project)",
            data={"folder": str(folder), "present": present},
        )
    craft = _sited(reference_boat())
    solve = _sited(
        Solve(
            dt_s=REFERENCE_DT_S,
            reference_speed_ms=REFERENCE_SPEED_MS,
            speed_range_ms=REFERENCE_SPEED_RANGE_MS,
        )
    )
    Project(craft, solve).save(folder)
    files = [str(folder / CRAFT_FILE), str(folder / SOLVE_FILE)]
    if args.json:
        emit({"files": files, "craft": craft.id, "mesh": solve.mesh_id})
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
    description = describe(project.craft, project.solve, store=store_of(args))
    if args.json:
        emit(description.document())
    else:
        print(description.text())
    return SUCCESS


def run_cad_solids(args: argparse.Namespace) -> int:
    names = [name.strip() for name in str(args.axes).split(",")]
    if len(names) != 3:
        raise InvalidDefinition(
            f"--axes {args.axes!r}: give three CAD axes separated by commas, as \"-x,+y,-z\"",
            data={"axes": args.axes},
        )
    try:
        at = tuple(float(value) for value in str(args.at_m).split(","))
    except ValueError:
        at = ()
    if len(at) != 3:
        raise InvalidDefinition(
            f"--at-m {args.at_m!r}: give three numbers separated by commas, as \"0,0,0\"",
            data={"at_m": args.at_m},
        )
    try:
        axes = axes_of(names)
    except InvalidDefinition as error:
        raise InvalidDefinition(f"--axes {args.axes!r}: {error.message}",
                                data={**error.data, "site": CAD_SOLIDS_SITE}) from None
    placement = Placement((at[0], at[1], at[2]), axes, args.unit, declared_at=CAD_SOLIDS_SITE)
    with open_step(args.file, placement, declared_at=CAD_SOLIDS_SITE) as session:
        table = session.solids()
    if args.json:
        emit({
            "file": str(args.file),
            "unit": args.unit,
            "axes": list(axes),
            "at_m": list(placement.at_m),
            "solids": [row.as_row() for row in table],
        })
    else:
        print(f"{'solid':>5}  {'box min (m)':<28}  {'box max (m)':<28}  {'extent (m)':<28}  "
              f"{'volume (m3)':>11}  {'faces':>5}")
        for row in table:
            print(f"{row.index:>5}  {vec(row.bbox_min_m):<28}  {vec(row.bbox_max_m):<28}  "
                  f"{vec(row.extent_m):<28}  {row.volume_m3:>11.4e}  {row.faces:>5}")
    return SUCCESS

