"""The commands `hs new-reference` (it writes a project folder), `hs describe` (a craft file or a
project folder, `hydrosandbox.cli.target`) and `hs cad solids`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, cast

from hydrosandbox.axes import axes_of
from hydrosandbox.cad.session import open_step
from hydrosandbox.cli.kept import kept_folder, say_kept
from hydrosandbox.cli.output import SUCCESS, emit, vec
from hydrosandbox.cli.target import Target, as_given, load_target
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.describe import Description, describe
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

KEPT = ("the folder of the kept results: the cuts of a part from a STEP file. With "
        "--no-kept a solid craft cuts again on each call (the kitefoil: about 70 s, the first "
        "build of docs/validation/stage3.md)")
"""The help text of `--kept` of `hs describe`, `check`, `mesh`, `pose` and `export rhino`."""


def store_of(args: argparse.Namespace) -> Store | None:
    """The store of the kept results (`kept_folder`), or None with `--no-kept`. It prints one
    line on stderr that says where the results are kept."""
    kept = kept_folder(args)
    say_kept(kept)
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
    target = load_target(args.path)
    description = describe(target.craft, target.solve, store=store_of(args))
    if target.kind != "craft file":
        params = None
    else:  # the sites of a craft file by the path as given, and its parameters
        description = Description(as_given(description.document(), target))
        params = _params_document(target)
    if args.json:
        emit(description.document() if params is None
             else {**description.document(), "params": params})
    else:
        print(description.text())
        if params is not None:
            print("\n".join(["", *_params_text(params)]))
    return SUCCESS


def _params_document(target: Target) -> dict[str, Any]:
    """The parameters of a craft file: the name of the set in use (None: the written values) and
    each parameter with its value, its range and its written value."""
    return {
        "set": target.set_name,
        "parameters": [
            {"name": each.name, "value": each.value, "low": each.low, "high": each.high,
             "written": each.written}
            for each in target.params
        ],
    }


def _params_text(params: dict[str, Any]) -> list[str]:
    """The parameters as text: one line for the set, then one row for each parameter (10
    significant digits; the JSON form holds each float in full)."""
    rows: list[dict[str, Any]] = params["parameters"]
    used = ("the values written in the craft file" if params["set"] is None
            else f"the set {params['set']!r} of the params file")
    if not rows:
        return ["parameters: none"]
    table = [("parameter", "value", "range", "written"),
             *((row["name"], f"{row['value']:.10g}", f"{row['low']:.10g} to {row['high']:.10g}",
                f"{row['written']:.10g}") for row in rows)]
    widths = [max(len(row[k]) for row in table) for k in range(4)]
    return [f"parameters ({len(rows)}), from {used}:",
            *("  " + "  ".join(v.ljust(w) for v, w in zip(row, widths, strict=True)).rstrip()
              for row in table)]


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

