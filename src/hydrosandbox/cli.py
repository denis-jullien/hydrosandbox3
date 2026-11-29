"""The `hs` command.

Commands:

- `hs new-reference <folder>`: write the reference boat project (`dt_s` 0.005 s, reference
  speed 6 m/s, speed range 4 to 10 m/s). Each `declared_at` in the files is the text
  `hs new-reference`. Refuse a folder that holds a project file already (`vessel.json`,
  `mesh_plan.json` or `import_report.json`).
- `hs describe <folder>`: the description of the vessel, its mesh plan and its import report.
- `hs check <folder>`: make the mesh and print the gate report. With an import report in the
  project, the gate `source_position` runs too (also for `hs mesh`).
- `hs mesh <folder> --out <dir> [--pictures]`: make the mesh; when all gates pass, write the
  ParaView files (and with `--pictures` the PNG files) and print the list of files. When a gate
  fails, print the report and write no file.
- `hs project types <folder>`: print the module of the typed parts class.
- `hs cad solids <file> --unit <u> [--axes "-x,+y,-z"] [--origin "0,88,0"]`: print the solid
  table of a STEP file in body axes and metres: index, box, extent, volume and face count.
  `--axes` names the CAD axes that are body x, y and z; `--origin` is the CAD point of the body
  origin, in the unit of the file. The default map is the identity, origin 0.

A craft of files (`hydrosandbox.craft`): `describe`, `check`, `mesh` and `project types` also
take a top file, a path that ends with `.yaml` or `.yml` (a folder is a project folder).

- `hs check <top>`: load the craft; with a `mesh` key, make the mesh and run the gates (exit 1
  when a gate fails); with none, say so. Also list the source files that changed since the last
  `hs build` and count the overridden values. It writes nothing (ruling V20).
- `hs build <top>`: as `hs check`, then write the build folder `build/<stem>/` (`Craft.write`),
  also when a gate fails. When the craft does not load, write nothing.
- `hs describe <top> [--merged | --overrides]`: the description of the vessel of the craft; the
  merged description with the origin of each value; the overridden values with both sides.
- `hs mesh <top> --out <dir>`: as for a folder: it writes only in `<dir>`. The craft needs a
  `mesh` key.
- `hs project types <top>`: the module of the typed parts class; its `load` reads the top file.
- `hs stations <top> <part> --count N --spacing uniform|cosine|shape [--elements a,b]`: write the
  first table of a part from a `.foil` source. It never replaces a file.
- `hs schema [--piece]`: the JSON Schema of a top file (of a piece).
- `hs references <top>`: read each reference file of the craft (`hs.craft.reference`: an error
  is placed in the craft file) and print its file, its unit, the deflection used, its triangle
  count, its box in body axes, its groups with their counts (a group with faces that gave no
  triangles is marked) and the notes. The triangles are kept in `build/<stem>/kept/`: the first
  run can make that folder (and `build/.gitignore`); a later run reads them from it.

An `InvalidCraft` error without `--json` is one line for each of its errors on stderr:
`<file>:<line>: <message>`.

An object that a command makes itself has the command text as its declaration site (`hs
new-reference`, `hs cad solids`), not the line of the launcher script of one machine.

`--json` is accepted before and after the command. With `--json`, stdout holds one JSON
document and nothing else; an error is `{"error": HsError.document()}`. Without `--json`, an
error goes to stderr as one line: the kind and the message.

Exit codes: 0 success, 1 a gate failed, 2 a definition error, a usage error, or a file or folder
that cannot be read or written. A fault that is not one of these is a bug: it is not caught.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NoReturn, cast

from hydrosandbox.cad.session import AxesMap, open_step
from hydrosandbox.craft.build import Craft, load
from hydrosandbox.craft.keys import json_schema, piece_schema
from hydrosandbox.craft.output import (
    IGNORE_FILE,
    IGNORE_TEXT,
    build_folder,
    first_table,
    merged,
    merged_yaml,
    overrides,
)
from hydrosandbox.craft.references import reference
from hydrosandbox.craft.sources import SPACINGS
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.describe import describe
from hydrosandbox.errors import GateFailed, HsError, InvalidCraft, InvalidDefinition
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.project.project import PLAN_FILE, REPORT_FILE, VESSEL_FILE, Project
from hydrosandbox.project.typegen import typed_craft_module, typed_module
from hydrosandbox.reference import Reference
from hydrosandbox.store import Store

REFERENCE_DT_S = 0.005
REFERENCE_SPEED_MS = 6.0
REFERENCE_SPEED_RANGE_MS = (4.0, 10.0)
"""The mesh plan settings of `hs new-reference`."""
REFERENCE_SITE = "hs new-reference"
"""The declaration site of each record of a project that `hs new-reference` writes."""
CAD_SOLIDS_SITE = "hs cad solids"
"""The declaration site of the axes map and the CAD session that `hs cad solids` makes: the
command, not the line of the launcher script of one machine."""

SUCCESS, GATE_FAILED, ERROR = 0, 1, 2
"""The exit codes."""
NO_MESH_NOTE = "no mesh key: the mesh gates did not run"
"""The note of `hs check` for a craft with no `mesh` key."""
NO_REFERENCE_NOTE = "the craft has no reference (no references key in the top file)"
"""The note of `hs references` for a craft with no reference."""
KEPT_FOLDER = "kept"
"""The folder in `build/<stem>/` where `hs references` keeps the triangles of the references."""
TOP_SUFFIXES = (".yaml", ".yml")
"""A path with one of these suffixes is a top file of a craft; another path is a folder."""
_TARGET = "a project folder, or the top file of a craft (a .yaml or .yml file)"

_VALUE_OPTIONS = ("--axes", "--origin")
"""Options whose value can start with "-" ("-x,+y,-z"): `main` joins them to their value
("--axes=-x,+y,-z"), so that argparse does not read the value as an option."""


class _UsageError(Exception):
    """A usage error of the command line. `message` is the argparse text, `usage` the usage."""

    def __init__(self, message: str, usage: str) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage


class _Parser(argparse.ArgumentParser):
    """An argument parser that raises `_UsageError` and does not exit on a usage error."""

    def error(self, message: str) -> NoReturn:
        raise _UsageError(message, self.format_usage())


def main(argv: Sequence[str] | None = None) -> int:
    """Run the `hs` command with `argv` (default: `sys.argv[1:]`). Return the exit code."""
    args_in = _joined(list(sys.argv[1:] if argv is None else argv))
    as_json = "--json" in args_in
    try:
        args = _parser().parse_args(args_in)
    except _UsageError as error:
        if as_json:
            _emit({"error": {"kind": "UsageError", "message": error.message,
                             "data": {"usage": error.usage.strip()}}})
        else:
            print(f"{error.usage.rstrip()}\nhs: error: {error.message}", file=sys.stderr)
        return ERROR
    except SystemExit as stop:  # --help
        return stop.code if isinstance(stop.code, int) else ERROR
    try:
        return args.run(args)
    except HsError as error:
        code = GATE_FAILED if isinstance(error, GateFailed) else ERROR
        return _fail(error.document(), as_json=args.json, code=code)
    except OSError as error:
        document = {
            "kind": type(error).__name__,
            "message": str(error),
            "data": {"file": None if error.filename is None else str(error.filename)},
        }
        return _fail(document, as_json=args.json)


def _joined(args: list[str]) -> list[str]:
    """`args` with each option of `_VALUE_OPTIONS` joined to the value that follows it."""
    out: list[str] = []
    k = 0
    while k < len(args):
        if args[k] in _VALUE_OPTIONS and k + 1 < len(args):
            out.append(f"{args[k]}={args[k + 1]}")
            k += 2
        else:
            out.append(args[k])
            k += 1
    return out


def _parser() -> argparse.ArgumentParser:
    # `--json` on each command; SUPPRESS keeps a value given before the command.
    common = _Parser(add_help=False)
    common.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON document"
    )
    parser = _Parser(prog="hs", description="hydrosandbox: vessel definition and mesh.")
    parser.add_argument("--json", action="store_true", help="print one JSON document")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    new = commands.add_parser(
        "new-reference", parents=[common], help="write the reference boat project"
    )
    new.add_argument("folder", type=Path)
    new.set_defaults(run=_new_reference)

    show = commands.add_parser("describe", parents=[common], help="describe the project")
    show.add_argument("folder", type=Path, metavar="folder_or_top", help=_TARGET)
    views = show.add_mutually_exclusive_group()
    views.add_argument("--merged", action="store_true",
                       help="a top file: the merged description with the origin of each value")
    views.add_argument("--overrides", action="store_true",
                       help="a top file: the overridden values with both sides")
    show.set_defaults(run=_describe)

    check = commands.add_parser("check", parents=[common], help="run the mesh gates")
    check.add_argument("folder", type=Path, metavar="folder_or_top", help=_TARGET)
    check.set_defaults(run=_check)

    build = commands.add_parser("build", parents=[common],
                                help="check a top file and write its build folder")
    build.add_argument("top", type=Path)
    build.set_defaults(run=_build)

    make = commands.add_parser("mesh", parents=[common], help="write the mesh files")
    make.add_argument("folder", type=Path, metavar="folder_or_top", help=_TARGET)
    make.add_argument("--out", type=Path, required=True, help="folder for the files")
    make.add_argument("--pictures", action="store_true", help="also write the PNG files")
    make.set_defaults(run=_mesh)

    stations = commands.add_parser(
        "stations", parents=[common], help="write the first table of a part from a .foil source"
    )
    stations.add_argument("top", type=Path)
    stations.add_argument("part")
    stations.add_argument(
        "--count", type=int, required=True,
        help="the stations on each element (2 or more); the station that two elements share is "
             "listed one time")
    stations.add_argument("--spacing", choices=SPACINGS, required=True)
    stations.add_argument("--elements", help="the elements in the order of the span, as a,b")
    stations.set_defaults(run=_stations)

    references = commands.add_parser(
        "references", parents=[common], help="read the reference files of a top file",
        description="Read each reference file of the craft and print its file, its unit, the "
                    "deflection used, its triangle count, its box in body axes and its groups. "
                    "The triangles are kept in build/<name of the top file>/kept/: the command "
                    "can make that folder and build/.gitignore.")
    references.add_argument("top", type=Path)
    references.set_defaults(run=_references)

    schema = commands.add_parser("schema", parents=[common], help="print the JSON Schema")
    schema.add_argument("--piece", action="store_true", help="the schema of a piece")
    schema.set_defaults(run=_schema)

    project = commands.add_parser("project", parents=[common], help="project tools")
    tools = project.add_subparsers(dest="tool", required=True, metavar="tool")
    types = tools.add_parser("types", parents=[common], help="print the typed parts module")
    types.add_argument("folder", type=Path, metavar="folder_or_top", help=_TARGET)
    types.set_defaults(run=_types)

    cad = commands.add_parser("cad", parents=[common], help="CAD tools")
    cad_tools = cad.add_subparsers(dest="tool", required=True, metavar="tool")
    solids = cad_tools.add_parser(
        "solids", parents=[common], help="print the solid table of a STEP file"
    )
    solids.add_argument("file", type=Path)
    solids.add_argument("--unit", required=True, help="the unit of the file: mm, m or inch")
    solids.add_argument(
        "--axes", default="+x,+y,+z", help='the CAD axes of body x, y and z, as "-x,+y,-z"'
    )
    solids.add_argument(
        "--origin", default="0,0,0", help="the CAD point of the body origin, unit of the file"
    )
    solids.set_defaults(run=_cad_solids)
    return parser


# Commands


def _new_reference(args: argparse.Namespace) -> int:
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
        _emit({"files": files, "vessel": vessel.id, "plan": plan.id})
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


def _is_top(path: Path) -> bool:
    return path.suffix.lower() in TOP_SUFFIXES


def _describe(args: argparse.Namespace) -> int:
    if not _is_top(args.folder):
        if args.merged or args.overrides:
            raise InvalidDefinition(
                f"{args.folder}: --merged and --overrides take a top file (a .yaml file), not "
                "a project folder", data={"folder": str(args.folder)})
        project = Project.load(args.folder)
        description = describe(project.vessel, project.plan, project.import_report)
    else:
        craft = load(args.folder)
        if args.merged:
            if args.json:
                _emit(merged(craft))
            else:
                print(merged_yaml(craft), end="")
            return SUCCESS
        if args.overrides:
            listed = overrides(craft)
            if args.json:
                _emit({"overrides": listed})
            else:
                print("\n".join(_override_lines(listed)) or "no value is overridden")
            return SUCCESS
        description = describe(craft.vessel, craft.plan, craft.import_report)
    if args.json:
        _emit(description.document())
    else:
        print(description.text())
    return SUCCESS


def _override_lines(listed: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for item in listed:
        where = f"piece {item['piece']}: " if item["piece"] is not None else ""
        winner = item["winner"]
        value = "removed" if item["removed"] else json.dumps(winner["value"])
        lines.append(f"{where}{item['path']} = {value} at {winner['at']}")
        lines += [f"  replaces {loser}" for loser in item["losers"]]
    return lines


def _check(args: argparse.Namespace) -> int:
    if _is_top(args.folder):
        return _check_craft(args.folder, as_json=args.json, write=False)
    project = Project.load(args.folder)
    report = mesh_unchecked(
        project.vessel, project.plan, import_report=project.import_report
    ).report
    if args.json:
        _emit(report.document())
    else:
        print(report.table())
        failed = len(report.failed())
        print("all gates passed" if report.passed else f"{failed} gate result(s) failed")
    return SUCCESS if report.passed else GATE_FAILED


def _build(args: argparse.Namespace) -> int:
    if not _is_top(args.top):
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
        _emit(document)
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


def _mesh(args: argparse.Namespace) -> int:
    vessel, plan, import_report = _mesh_input(args.folder)
    made = mesh_unchecked(vessel, plan, import_report=import_report)
    report = made.report
    if not report.passed:
        error = GateFailed(
            f"{len(report.failed())} gate result(s) failed; no file written to {args.out}",
            data=report.document(),
        )
        if args.json:
            _emit({"error": error.document()})
        else:
            print(report.table())
            print(_line(error.kind, error.message), file=sys.stderr)
        return GATE_FAILED
    files = paraview(made, args.out)
    if args.pictures:
        files += pictures(args.out)
    if args.json:
        _emit({"files": [str(path) for path in files], "made_by": made.made_by})
    else:
        print("\n".join(str(path) for path in files))
    return SUCCESS


def _mesh_input(path: Path) -> tuple[Vessel[Any], MeshPlan, ImportReport | None]:
    """The vessel, the plan and the import report of a project folder or of a top file."""
    if not _is_top(path):
        project = Project.load(path)
        return project.vessel, project.plan, project.import_report
    craft: Craft = load(path)
    if craft.plan is None:
        raise InvalidDefinition(
            f"{path}: the craft has no `mesh` key, so it has no mesh plan. Add it to the top "
            "file, as `mesh: {dt_s: 0.005, reference_speed_ms: 6.0, speed_range_ms: [4.0, "
            "10.0]}`.", data={"file": str(path)})
    return craft.vessel, craft.plan, craft.import_report


def _stations(args: argparse.Namespace) -> int:
    elements = None if args.elements is None else [
        name.strip() for name in str(args.elements).split(",") if name.strip()]
    file, rows = first_table(args.top, args.part, args.count, args.spacing, elements)
    if args.json:
        _emit({"file": str(file), "rows": rows})
    else:
        print(file)
    return SUCCESS


def _references(args: argparse.Namespace) -> int:
    if not _is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs references takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    craft = load(args.top)
    if not craft.references:
        if args.json:
            _emit({"references": [], "note": NO_REFERENCE_NOTE})
        else:
            print(NO_REFERENCE_NOTE)
        return SUCCESS
    store = Store(_kept_folder(craft.top))
    rows = [_reference_row(reference(craft, spec.name, store=store), str(spec.file), spec.unit)
            for spec in craft.references]
    if args.json:
        _emit({"references": rows})
        return SUCCESS
    for row in rows:
        deflection = row["deflection_m"]
        print(f"reference {row['name']}")
        print(f"  file: {row['file']}")
        print(f"  unit: {row['unit']}")
        print("  deflection: " + ("none (a mesh file)" if deflection is None
                                  else f"{deflection * 1000.0:.4g} mm"))
        print(f"  triangles: {row['triangles']}")
        print(f"  box min (m): {_vec(row['box_min_m'])}")
        print(f"  box max (m): {_vec(row['box_max_m'])}")
        print(f"  groups: {len(row['groups'])}")
        width = max(len(group["name"]) for group in row["groups"])
        for group in row["groups"]:
            lacking = group["faces_with_no_triangles"]
            mark = (f"  ({lacking} of {group['faces']} faces gave no triangles)" if lacking
                    else "")
            print(f"    {group['name']:<{width}}  {group['count']}{mark}")
        for note in row["notes"]:
            print(f"  note: {note}")
    return SUCCESS


def _kept_folder(top: Path) -> Path:
    """`build/<stem>/kept/` of a top file. It writes `build/.gitignore` (as `hs build`), so that
    git does not see the kept files; the store makes the folder when it keeps a result."""
    folder = build_folder(top)
    for each in (folder.parent, folder, folder / KEPT_FOLDER):
        if each.exists() and not each.is_dir():
            raise InvalidDefinition(f"{each} is not a folder: delete the file, then run the "
                                    "command again", data={"folder": str(each)})
    folder.parent.mkdir(parents=True, exist_ok=True)
    (folder.parent / IGNORE_FILE).write_text(IGNORE_TEXT)
    return folder / KEPT_FOLDER


def _reference_row(made: Reference, file: str, unit: str) -> dict[str, Any]:
    low, high = made.points.min(axis=0), made.points.max(axis=0)
    return {
        "name": made.name, "file": file, "unit": unit,
        "deflection_m": made.deflection_m, "triangles": len(made.triangles),
        "points": len(made.points),
        "box_min_m": [float(v) for v in low], "box_max_m": [float(v) for v in high],
        "groups": [{"name": g.name, "first": g.first, "count": g.count, "faces": g.faces,
                    "faces_with_no_triangles": g.faces_with_no_triangles}
                   for g in made.groups],
        "notes": list(made.notes),
    }


def _schema(args: argparse.Namespace) -> int:
    _emit(piece_schema() if args.piece else json_schema())
    return SUCCESS


def _types(args: argparse.Namespace) -> int:
    if _is_top(args.folder):
        source = typed_craft_module(load(args.folder).vessel, top=str(args.folder))
    else:
        source = typed_module(Project.load(args.folder), folder=str(args.folder))
    if args.json:
        _emit({"module": source})
    else:
        print(source, end="")
    return SUCCESS


def _cad_solids(args: argparse.Namespace) -> int:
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
        _emit({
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
            print(f"{row.index:>5}  {_vec(row.bbox_min_m):<28}  {_vec(row.bbox_max_m):<28}  "
                  f"{_vec(row.extent_m):<28}  {row.volume_m3:>11.4e}  {row.faces:>5}")
    return SUCCESS


def _vec(values: tuple[float, float, float]) -> str:
    return "(" + ", ".join(f"{value:.4f}" for value in values) + ")"


# Output


def _emit(document: dict[str, Any]) -> None:
    """Print one JSON document to stdout."""
    print(json.dumps(document, indent=1))


def _line(kind: str, message: str) -> str:
    """`kind: message` on one line."""
    return f"{kind}: " + " ".join(part.strip() for part in message.splitlines() if part.strip())


def _fail(document: dict[str, Any], *, as_json: bool, code: int = ERROR) -> int:
    if as_json:
        _emit({"error": document})
    elif document["kind"] == InvalidCraft.__name__:
        for item in document["data"]["errors"]:
            message = " ".join(part.strip() for part in item["message"].splitlines())
            print(f"{item['file']}:{item['line']}: {message}", file=sys.stderr)
    else:
        print(_line(document["kind"], document["message"]), file=sys.stderr)
    return code
