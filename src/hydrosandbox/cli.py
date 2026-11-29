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
- `hs distance <top> [--tolerance-mm X] [--cap-mm Y]`: measure each foil, strut and pod of the
  craft against the references with `measure: true` (`hs.craft.distances`): the vertices of
  each loft, at zero joint angles, to the nearest triangle. One row for each part: the part,
  the points in the numbers, the mean, the 95th percentile (linear interpolation between the
  two ordered distances next to it) and the largest distance (mm), the share within the
  tolerance (default 1 mm), the count with no counterpart and what it was measured against
  (the groups that `match` names, or the groups that hold the nearest triangles with their
  share); a part that is not measured says why. The cap applies only to a part that `match`
  does not limit: a point of it farther than the cap (default 5 % of the longest side of the
  box of the lofts) has no counterpart. Under the table: the notes, and the tolerance of the
  triangles of each reference (a difference under it can come from the triangles). A craft
  with no reference with `measure: true` gives one line. The triangles are kept as for `hs
  references`. A craft that fails a gate is measured all the same (the output names each failed
  gate); the exit code is 0: a distance is a measure, not a gate.
- `hs pose <top> [--set <name>=<number><deg|rad> ...]`: move the servos and print, in body axes,
  the position and the three axes of each frame, the points `first.le`, `first.te`, `last.le`,
  `last.te` of each foil and strut (`hs.craft.points`, as a formula of the top file names them)
  moved by the frame of their part, and for each flap that is not at 0 how far the middle of
  its trailing edge moved (`hs.export.pose`). `<name>` is the final name of a servo or its
  angle signal (`flap_stbd` or `flap_stbd.angle`), or the name of a servo of a mirrored piece
  without its side (both copies get the value). A flap moves through its servo. A servo that is
  not set is at 0. A craft with no `mesh` key uses the display plan
  (`hs.export.display_plan`). A craft that fails a gate is shown all the same: the output names
  each failed gate, and the exit code is 0 (a pose is a picture; `hs check` is the gate).
- `hs export rhino <top> [--out FILE] [--axes NAME] [--unit mm|m|inch]`: write the built craft
  at zero joint angles as a Rhino file (`hs.export.rhino.write`), in the axes and the unit of a
  CAD model, so that it lies on that model in Rhino. The default axes and unit are those of the
  first reference of the craft; with no reference, body axes and metres (a note says how to
  lay the file on a CAD model). `--axes` names an axes map of the top file (or `body`); its unit
  is that of the first reference that uses the map, else metres. `--unit` wins. `--out` must end
  with `.3dm`. The default file is `build/<stem>/<stem>.3dm` (the command can make the folder
  and `build/.gitignore`). It prints the file, the axes in words (the body direction of each
  file axis, the body origin in the file) and the unit with where each comes from, and the count
  of layers and objects; for a craft with no `mesh` key (display plan) or a failed gate, the
  same lines as `hs pose`. The file is an output: nothing reads it back as a craft.

An `InvalidCraft` error without `--json` is one line for each of its errors on stderr:
`<file>:<line>: <message>`.

An object that a command makes itself has the command text as its declaration site (`hs
new-reference`, `hs cad solids`), not the line of the launcher script of one machine.

`--json` is accepted before and after the command. With `--json`, stdout holds one JSON
document and nothing else; an error is `{"error": HsError.document()}`. Without `--json`, an
error goes to stderr as one line: the kind and the message.

Exit codes: 0 success, 1 a gate failed, 2 a definition error, a usage error, or a file or folder
that cannot be read or written. Three exceptions: `hs pose`, `hs distance` and `hs export rhino`
give 0 when a gate fails (they name the gate; a pose and a Rhino file are pictures and a
distance is a measure, not a gate). A fault
that is not one of these is a bug: it is not caught.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import re
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, NoReturn, cast

from hydrosandbox.cad.session import UNITS, AxesMap, open_step
from hydrosandbox.craft.build import Craft, load
from hydrosandbox.craft.build import points as craft_points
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
from hydrosandbox.craft.references import distances, reference
from hydrosandbox.craft.sources import SPACINGS
from hydrosandbox.definition.parts import Servo
from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.describe import describe
from hydrosandbox.errors import (
    GateFailed,
    HsError,
    InvalidCraft,
    InvalidDefinition,
    UnknownKeys,
    nearest,
)
from hydrosandbox.export import rhino as rhino_export
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.export.scene import (
    DISPLAY_DT_S,
    DISPLAY_REFERENCE_SPEED_MS,
    DISPLAY_SPEED_RANGE_MS,
    display_plan,
    pose,
    scene,
)
from hydrosandbox.handles import Frame
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.mesh import mesh_unchecked
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.project.project import PLAN_FILE, REPORT_FILE, VESSEL_FILE, Project
from hydrosandbox.project.typegen import typed_craft_module, typed_module
from hydrosandbox.reference import Reference
from hydrosandbox.rhino import open_file
from hydrosandbox.store import Store

REFERENCE_DT_S = 0.005
REFERENCE_SPEED_MS = 6.0
REFERENCE_SPEED_RANGE_MS = (4.0, 10.0)
"""The mesh plan settings of `hs new-reference`."""
REFERENCE_SITE = "hs new-reference"
"""The declaration site of each record of a project that `hs new-reference` writes."""
EXPORT_RHINO_SITE = "hs export rhino"
"""The declaration site of the axes map and the file read of `hs export rhino`."""
CAD_SOLIDS_SITE = "hs cad solids"
"""The declaration site of the axes map and the CAD session that `hs cad solids` makes: the
command, not the line of the launcher script of one machine."""

SUCCESS, GATE_FAILED, ERROR = 0, 1, 2
"""The exit codes."""
NO_MESH_NOTE = "no mesh key: the mesh gates did not run"
"""The note of `hs check` for a craft with no `mesh` key."""
NO_REFERENCE_NOTE = "the craft has no reference (no references key in the top file)"
"""The note of `hs references` for a craft with no reference."""
NO_MEASURED_NOTE = "the craft has no reference with measure: true: nothing is measured"
"""The line of `hs distance` for a craft with no reference that has `measure: true`."""
DEFAULT_TOLERANCE_MM = 1.0
"""The default tolerance of `hs distance`, in millimetres."""
_MM_PER_M = 1000.0
KEPT_FOLDER = "kept"
"""The folder in `build/<stem>/` where `hs references` keeps the triangles of the references."""
TOP_SUFFIXES = (".yaml", ".yml")
"""A path with one of these suffixes is a top file of a craft; another path is a folder."""
_TARGET = "a project folder, or the top file of a craft (a .yaml or .yml file)"
DISPLAY_PLAN_NOTE = (
    f"display plan: the file has no mesh key (step {DISPLAY_DT_S * 1000.0:g} ms, reference "
    f"speed {DISPLAY_REFERENCE_SPEED_MS:g} m/s, range {DISPLAY_SPEED_RANGE_MS[0]:g} to "
    f"{DISPLAY_SPEED_RANGE_MS[1]:g} m/s)")
"""The plan line of `hs pose` for a craft with no `mesh` key."""
_SET = re.compile(r"(?P<name>[^=\s]+)=(?P<number>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
                  r"(?P<unit>deg|rad)?")
"""`--set <name>=<number><deg|rad>` of `hs pose`."""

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

    measured = commands.add_parser(
        "distance", parents=[common],
        help="measure the built parts against the references of a top file",
        description="Measure each foil, strut and pod against the references with measure: "
                    "true: the distance of each vertex of its loft, at zero joint angles, to "
                    "the nearest triangle. The measure goes one way: a surface of the "
                    "reference that no built vertex is near is not seen, so a part that is "
                    "shorter than its CAD reads as right. Print one row for each part, the "
                    "notes, and the tolerance of the triangles of each reference. A craft that "
                    "fails a gate is measured all the same and the exit code is 0: a distance "
                    "is a measure, not a gate (`hs check` is the gate).")
    measured.add_argument("top", type=Path)
    measured.add_argument(
        "--tolerance-mm", type=float, default=None,
        help=f"the share of the points within this distance is printed (default "
             f"{DEFAULT_TOLERANCE_MM:g} mm)")
    measured.add_argument(
        "--cap-mm", type=float, default=None,
        help="for a part that match does not limit: a point farther than this from each "
             "triangle has no counterpart (the reference has no surface there) and is not in "
             "the numbers (default: 5 %% of the longest side of the box of the lofts). A part "
             "with named groups has each point in the numbers")
    measured.set_defaults(run=_distance)

    moved = commands.add_parser(
        "pose", parents=[common], help="move the servos of a top file and print the frames",
        description="Move the servos and print, in body axes, the position and the axes of "
                    "each frame, the leading and trailing edges of the first and the last row "
                    "of each foil and strut (as a formula names them), and the move of the "
                    "trailing edge of each flap that is not at 0. A servo that is not set is "
                    "at 0. A craft that fails a gate is shown all the same and the exit code is "
                    "0: a pose is a picture of the craft, `hs check` is the gate.")
    moved.add_argument("top", type=Path)
    moved.add_argument(
        "--set", action="append", default=[], metavar="NAME=VALUE",
        help="a servo angle, as rake_stbd=2deg or yaw=-0.05rad: the final name of a servo or "
             "its angle signal (rake_stbd.angle), or the name of a servo of a mirrored piece "
             "without its side (both copies). A flap moves through its servo: give the name "
             "of the servo of the flap (flap_stbd, flap_stbd.angle). A later --set of a servo "
             "replaces an earlier one")
    moved.set_defaults(run=_pose)

    export = commands.add_parser("export", parents=[common],
                                 help="write the built craft for another tool")
    export_tools = export.add_subparsers(dest="tool", required=True, metavar="tool")
    to_rhino = export_tools.add_parser(
        "rhino", parents=[common], help="write the built craft as a Rhino file",
        description="Write the built craft at zero joint angles as a Rhino file (.3dm) in the "
                    "axes and the unit of a CAD model, so that it lies on that model in Rhino: "
                    "a layer for each part (the loft, the station outlines, the named points, "
                    "the flap hinges), for each propeller, and for the frames. The default axes "
                    "and unit are those of the first reference of the craft; with no reference, "
                    "body axes and metres. The file is an output: nothing reads it back. A craft "
                    "that fails a gate is written all the same and the exit code is 0.")
    to_rhino.add_argument("top", type=Path)
    to_rhino.add_argument(
        "--out", type=Path, default=None,
        help="the file to write, ending with .3dm (default: build/<name of the top "
             "file>/<name>.3dm)")
    to_rhino.add_argument(
        "--axes", default=None, metavar="NAME",
        help="the name of an axes map of the top file (its axes key), or body (default: the "
             "axes of the first reference)")
    to_rhino.add_argument(
        "--unit", choices=tuple(UNITS), default=None,
        help="the unit of the file (default: with --axes, the unit of the first reference that "
             "uses that map, else m; with no --axes, the unit of the first reference, else m)")
    to_rhino.set_defaults(run=_export_rhino)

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
        print(f"  deflection: {_deflection_text(Path(row['file']), deflection, row['groups'])}")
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


def _distance(args: argparse.Namespace) -> int:
    if not _is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs distance takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    tolerance_mm = DEFAULT_TOLERANCE_MM if args.tolerance_mm is None else args.tolerance_mm
    for option, value in (("--tolerance-mm", tolerance_mm), ("--cap-mm", args.cap_mm)):
        if value is not None and not (math.isfinite(value) and value > 0.0):
            raise InvalidDefinition(f"{option} {value:g}: give a number of millimetres > 0",
                                    data={"field": option, "value": value})
    craft = load(args.top)
    specs = [spec for spec in craft.references if spec.measure]
    if not specs:
        if args.json:
            _emit({"parts": [], "note": NO_MEASURED_NOTE})
        else:
            print(NO_MEASURED_NOTE)
        return SUCCESS
    vessel = craft.vessel
    plan = display_plan(vessel) if craft.plan is None else craft.plan
    # One build: `mesh_unchecked` gives the mesh of `hs.mesh`, and its report says which gate
    # fails. A craft that fails a gate is measured all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    store = Store(_kept_folder(craft.top))
    kept = [(spec, reference(craft, spec.name, store=store)) for spec in specs]
    found = distances(craft, made, tolerance_m=tolerance_mm / _MM_PER_M,
                      cap_m=None if args.cap_mm is None else args.cap_mm / _MM_PER_M,
                      store=store, references={spec.name: each for spec, each in kept})
    cap_m = next((d.cap_m for d, _ in found.values()
                  if d is not None and math.isfinite(d.cap_m)), None)
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    rows: list[dict[str, Any]] = []
    for _, summary in found.values():
        row = dataclasses.asdict(summary)
        row["nearest"] = [{"group": group, "share": share} for group, share in summary.nearest]
        rows.append(row)
    references = [{"name": spec.name, "file": str(spec.file),
                   "deflection_m": each.deflection_m} for spec, each in kept]
    if args.json:
        _emit({"vessel": {"name": vessel.name, "id": vessel.id},
               "gates": {"passed": not failed, "failed": failed},
               "tolerance_m": tolerance_mm / _MM_PER_M, "cap_m": cap_m, "parts": rows,
               "references": references})
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    for each in failed:
        print(f"gate failed: {each}")
    print("measured: each vertex of the loft of each part (body axes, zero joint angles) to the "
          "nearest triangle of the references with measure: true, with no sign")
    print("not seen: a surface of the reference that no built vertex is near (a part that is "
          "shorter than its CAD reads as right)")
    print(f"tolerance {tolerance_mm:g} mm ("
          + ("the default; " if args.tolerance_mm is None else "") + "--tolerance-mm)")
    if cap_m is not None:
        print(f"no counterpart (a part that match does not limit): farther than "
              f"{cap_m * _MM_PER_M:.1f} mm ("
              + ("5 % of the longest side of the box of the lofts; " if args.cap_mm is None
                 else "") + "--cap-mm); not in the numbers")
    else:
        print("no cap: match names the groups of each part measured, so each point is in the "
              "numbers")
    width = max(len("part"), *(len(row["part"]) for row in rows))
    print(f"{'part':<{width}}  {'points':>6}  {'mean mm':>8}  {'95 % mm':>8}  {'max mm':>8}  "
          f"{'within %':>8}  {'no counterpart':>14}  against")
    for row in rows:
        if not row["measured"]:
            print(f"{row['part']:<{width}}  not measured: {'; '.join(row['notes'])}")
            continue
        numbers = [_fixed_mm(row[key]) for key in ("mean_m", "p95_m", "max_m")]
        within = "-" if row["within"] is None else f"{row['within'] * 100.0:.1f}"
        print(f"{row['part']:<{width}}  {row['points']:>6}  {numbers[0]:>8}  {numbers[1]:>8}  "
              f"{numbers[2]:>8}  {within:>8}  {row['no_counterpart']:>14}  "
              f"{'; '.join(row['against'])}")
    notes = [f"  {row['part']}: {note}" for row in rows if row["measured"]
             for note in row["notes"]]
    if notes:
        print("notes:")
        print("\n".join(notes))
    print("references (a difference under this value can come from the triangles):")
    for spec, each in kept:
        print(f"  {spec.name}: {_triangle_tolerance(spec.file, each)}")
    return SUCCESS


def _fixed_mm(value_m: float | None) -> str:
    return "-" if value_m is None else f"{value_m * _MM_PER_M:.3f}"


def _triangle_tolerance(file: Path, made: Reference) -> str:
    """The tolerance of the triangles of a reference, as `hs distance` prints it."""
    deflection_m = made.deflection_m
    stored = "the meshes that the file stored: their distance to the surface is not known"
    if file.suffix.lower() == ".3dm" and deflection_m is not None:
        evaluated = sum(group.faces_evaluated for group in made.groups)
        return (f"{evaluated} faces within {deflection_m * _MM_PER_M:.4g} mm of the CAD surface "
                f"(deflection); for the other faces {stored}")
    if deflection_m is not None:
        return (f"triangles within {deflection_m * _MM_PER_M:.4g} mm of the CAD surface "
                "(deflection)")
    if file.suffix.lower() == ".stl":
        return "a mesh file (STL): its triangles are the surface"
    return stored


def _deflection_text(file: Path, deflection_m: float | None,
                     groups: list[dict[str, Any]]) -> str:
    """The deflection line of `hs references`. For a Rhino file: the faces made from their
    exact surface at the deflection, and the faces and mesh objects that use the meshes that
    Rhino stored."""
    if file.suffix.lower() != ".3dm":
        return "none (a mesh file)" if deflection_m is None else (
            f"{deflection_m * _MM_PER_M:.4g} mm")
    evaluated = sum(group["faces_evaluated"] for group in groups)
    stored = sum(group["faces"] - group["faces_evaluated"] - group["faces_with_no_triangles"]
                 for group in groups)
    meshes = sum(1 for group in groups if group["faces"] == 0 and group["count"])
    kept = f"the meshes stored in the file for {stored} faces and {meshes} mesh objects"
    if deflection_m is None:
        return f"none: {kept}"
    return (f"{deflection_m * _MM_PER_M:.4g} mm for {evaluated} faces made from their exact "
            f"surface; {kept}")


def _kept_folder(top: Path) -> Path:
    """`build/<stem>/kept/` of a top file. It writes `build/.gitignore` (as `hs build`), so that
    git does not see the kept files; the store makes the folder when it keeps a result."""
    return _ignored_build_folder(top, KEPT_FOLDER) / KEPT_FOLDER


def _ignored_build_folder(top: Path, *inside: str) -> Path:
    """`build/<stem>/` of a top file. It makes `build/` and writes `build/.gitignore` (as `hs
    build`), so that git does not see the files. A file in the place of the folder or of a
    folder of `inside` is an error."""
    folder = build_folder(top)
    for each in (folder.parent, folder, *(folder / name for name in inside)):
        if each.exists() and not each.is_dir():
            raise InvalidDefinition(f"{each} is not a folder: delete the file, then run the "
                                    "command again", data={"folder": str(each)})
    folder.parent.mkdir(parents=True, exist_ok=True)
    (folder.parent / IGNORE_FILE).write_text(IGNORE_TEXT)
    return folder


def _reference_row(made: Reference, file: str, unit: str) -> dict[str, Any]:
    low, high = made.points.min(axis=0), made.points.max(axis=0)
    return {
        "name": made.name, "file": file, "unit": unit,
        "deflection_m": made.deflection_m, "triangles": len(made.triangles),
        "points": len(made.points),
        "box_min_m": [float(v) for v in low], "box_max_m": [float(v) for v in high],
        "groups": [{"name": g.name, "first": g.first, "count": g.count, "faces": g.faces,
                    "faces_with_no_triangles": g.faces_with_no_triangles,
                    "faces_evaluated": g.faces_evaluated}
                   for g in made.groups],
        "notes": list(made.notes),
    }


def _pose(args: argparse.Namespace) -> int:
    if not _is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs pose takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    craft = load(args.top)
    vessel = craft.vessel
    display = craft.plan is None
    plan = display_plan(vessel) if display else craft.plan
    assert plan is not None
    # One build: the mesh of `mesh_unchecked` is the mesh of `hs.mesh`, and its report says
    # which gate fails. A craft that fails a gate is shown all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    angles = _pose_angles(craft, args.set)
    picture = scene(vessel, made, plan_is_display=display)
    moved = pose(picture, angles)
    signals = [str(part.angle) for part in vessel.parts if isinstance(part, Servo)]
    frames: dict[str, Any] = {}
    for item in picture.frames:
        rotation, position = moved.frames[item.name]
        axes = rotation @ vessel.frames.pose(Frame(item.name)).rotation
        frames[item.name] = {"position_m": _fixed(rotation @ item.pivot + position),
                             "axes": {name: _fixed(axes[:, k]) for k, name in enumerate("xyz")}}
    named = craft_points(craft)
    points: dict[str, list[float]] = {}
    flaps: dict[str, Any] = {}
    for part in picture.parts:
        if part.kind == "pod":
            continue
        rotation, position = moved.frames[part.frame]
        for key in (f"{part.name}.{w}.{e}" for w in ("first", "last") for e in ("le", "te")):
            points[key] = _fixed(rotation @ named[key] + position)
        for k, flap in enumerate(part.flaps):
            value = angles.get(flap.signal, 0.0)
            if value == 0.0:
                continue
            # The mean of the lattice nodes on the trailing edge of the flap, at zero and turned;
            # the frame turns the move. Geometry for the person: the simulator moves no panel.
            turned = moved.flaps[f"{part.name}.flaps[{k}]"].trailing_edge
            shift = rotation @ (turned.mean(axis=0) - flap.trailing_edge.mean(axis=0))
            flaps[f"{part.name}.flaps[{k}]"] = {
                "part": part.name, "signal": flap.signal, "angle_rad": round(value, 6) + 0.0,
                "trailing_edge_moved_m": _fixed(shift)}
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    document: dict[str, Any] = {
        "vessel": {"name": vessel.name, "id": vessel.id},
        "plan": {"display": display, "dt_s": plan.dt_s,
                 "reference_speed_ms": plan.reference_speed_ms,
                 "speed_range_ms": list(plan.speed_range_ms)},
        "gates": {"passed": not failed, "failed": failed},
        "angles": {name: round(angles.get(name, 0.0), 6) + 0.0 for name in signals},
        "outside": list(moved.outside),
        "frames": frames,
        "points": points,
        "flaps": flaps,
    }
    if args.json:
        _emit(document)
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    print(f"plan: {DISPLAY_PLAN_NOTE if display else 'the mesh key of the file'}")
    print("gates: all passed" if not failed else "\n".join(f"gate failed: {f}" for f in failed))
    print("angles:")
    width = max((len(name) for name in signals), default=0)
    for name, value in document["angles"].items():
        print(f"  {name:<{width}}  {value:>9.6f} rad {math.degrees(value):>8.3f} deg")
    if moved.outside:
        print(f"outside the servo limits (shown all the same): {', '.join(moved.outside)}")
    print("frames after the motion (body axes; position in m, the axes are unit vectors):")
    width = max(len(name) for name in frames)
    print(f"  {'frame':<{width}}  {'position (m)':<26}  {'x axis':<26}  {'y axis':<26}  z axis")
    for name, item in frames.items():
        cells = [item["position_m"], *(item["axes"][axis] for axis in "xyz")]
        print(f"  {name:<{width}}  " + "  ".join(f"{_vec(cell):<26}" for cell in cells).rstrip())
    if points:
        print("points after the motion (body axes, m):")
        width = max(len(name) for name in points)
        for name, value in points.items():
            print(f"  {name:<{width}}  {_vec(value)}")
    for name, item in flaps.items():
        print(f"flap {name} ({item['signal']} {math.degrees(item['angle_rad']):.3f} deg): the "
              f"mean of its trailing-edge nodes moved {_vec(item['trailing_edge_moved_m'])} m "
              "(body axes)")
    return SUCCESS


def _export_rhino(args: argparse.Namespace) -> int:
    if not _is_top(args.top):
        raise InvalidDefinition(f"{args.top}: hs export rhino takes a top file (a .yaml file)",
                                data={"file": str(args.top)})
    if args.out is not None and args.out.suffix.lower() != rhino_export.SUFFIX:
        raise InvalidDefinition(f"--out {args.out}: a Rhino file ends with {rhino_export.SUFFIX}; "
                                f"give a file that ends with {rhino_export.SUFFIX}",
                                data={"field": "--out", "file": str(args.out)})
    craft = load(args.top)
    file = build_folder(args.top) / f"{args.top.stem}.3dm" if args.out is None else args.out
    read = _key_that_reads(craft, file.resolve())
    if read is not None:
        key, place = read
        raise InvalidDefinition(f"--out {file}: the craft reads this file ({key}{place}); give "
                                "another file", data={"field": "--out", "file": str(file),
                                                      "key": key})
    axes, unit, axes_from, unit_from = _export_axes(craft, args)
    vessel = craft.vessel
    display = craft.plan is None
    plan = display_plan(vessel) if display else craft.plan
    assert plan is not None
    # The mesh of `hs.mesh`; its report says which gate fails. The file is written all the same.
    made = mesh_unchecked(vessel, plan, import_report=craft.import_report)
    if args.out is None:
        _ignored_build_folder(args.top).mkdir(exist_ok=True)
    else:
        file.parent.mkdir(parents=True, exist_ok=True)
    rhino_export.write(vessel, made, file, axes=axes, unit=unit, points=craft_points(craft),
                       text={"top_file": args.top.name})
    opened = open_file(file, EXPORT_RHINO_SITE)
    layers, objects = len(opened.layers), sum(1 for _ in opened.objects())
    failed = [f"{result.name} on {result.part}" for result in made.report.failed()]
    words = rhino_export.axes_text(axes, unit)
    if args.json:
        _emit({"vessel": {"name": vessel.name, "id": vessel.id},
               "plan": {"display": display, "dt_s": plan.dt_s,
                        "reference_speed_ms": plan.reference_speed_ms,
                        "speed_range_ms": list(plan.speed_range_ms)},
               "gates": {"passed": not failed, "failed": failed},
               "file": str(file), "axes": words, "unit": unit, "layers": layers,
               "objects": objects})
        return SUCCESS
    print(f"vessel {vessel.name} ({vessel.id})")
    if display:
        print(f"plan: {DISPLAY_PLAN_NOTE}")
    for each in failed:
        print(f"gate failed: {each}")
    print(f"file {file}")
    print(f"axes: {words} ({axes_from})")
    print(f"unit: {unit} ({unit_from})")
    if args.axes is None and not craft.references:
        print("note: to lay the file on a CAD model, " + (
            "add a references entry to the top file, or give --axes with one of its axes maps: "
            + ", ".join(craft.axes) if craft.axes else
            "add an axes map and a references entry to the top file"))
    print(f"layers {layers}, objects {objects}")
    return SUCCESS


def _key_that_reads(craft: Craft, file: Path) -> tuple[str, str] | None:
    """The key of the craft text that reads `file` (resolved) and its place (`", cat.yaml line
    12"`), or None when the craft does not read the file. A text value of a key is a path from
    the folder of its file: a reference, a source, a table or a piece. The top file gives `the
    top file`, an include `header.includes`, each with no place."""
    text = craft.text
    for description in (text.description, *text.pieces.values()):
        for path, value in _texts(description.data, ()):
            if path in description.origins and (
                    description.folder_of(path) / value).resolve() == file:
                where = description.origin(path)
                return ".".join(map(str, path)), f", {Path(where.file).name} line {where.line}"
    if file == text.top:
        return "the top file", ""
    return ("header.includes", "") if file in text.files else None


def _texts(data: Any, path: tuple[str | int, ...]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    """Each text value of `data` (maps and lists in it) with its key path."""
    if isinstance(data, str):
        yield path, data
    elif isinstance(data, dict):
        for key, value in data.items():
            yield from _texts(value, (*path, key))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            yield from _texts(value, (*path, index))


def _export_axes(craft: Craft, args: argparse.Namespace) -> tuple[AxesMap | None, str, str, str]:
    """The axes map and the unit of `hs export rhino`, and where each comes from, in words.

    `--unit` wins. With `--axes NAME` the unit is that of the first reference whose axes map is
    NAME, else metres; with no `--axes`, the axes and the unit of the first reference; with no
    reference, body axes and metres. The origin of the map is in the unit."""
    if args.axes is not None and args.axes != "body" and args.axes not in craft.axes:
        known = ["body", *craft.axes]
        near = nearest(args.axes, known)
        hint = f"; did you mean {near}?" if near is not None else ""
        raise UnknownKeys(
            f"--axes {args.axes}: the axes key of {args.top} has no axes map {args.axes} "
            f"(give one of {', '.join(known)}){hint}",
            data={"field": "--axes", "file": str(args.top), "unknown": [args.axes],
                  "nearest": near, "known": known})
    listed = craft.description.get("references") or {}
    if args.axes is not None:
        users = [spec for spec in craft.references
                 if listed.get(spec.name, {}).get("axes") == args.axes]
        source = users[0] if users else None
        unit = args.unit or (source.unit if source is not None else "m")
        unit_from = ("--unit" if args.unit else f"reference {source.name}, which uses the axes "
                     f"map {args.axes}" if source is not None else
                     f"no reference uses the axes map {args.axes}")
        axes = None if args.axes == "body" else craft.axes[args.axes].in_unit("m", unit)
        return axes, unit, f"--axes {args.axes}", unit_from
    if craft.references:
        first = craft.references[0]
        unit = args.unit or first.unit
        axes = first.axes if unit == first.unit else first.axes.in_unit(first.unit, unit)
        return (axes, unit, f"reference {first.name}",
                "--unit" if args.unit else f"reference {first.name}")
    return (None, args.unit or "m", "the craft has no reference",
            "--unit" if args.unit else "the craft has no reference")


def _pose_angles(craft: Craft, items: Sequence[str]) -> dict[str, float]:
    """The angle of each servo that `--set` names, in rad, by the name of its angle signal."""
    servos = {name: made for name, made in craft.names.items() if made.kind == "servo"}
    pairs: dict[str, list[list[str]]] = {}
    groups: dict[tuple[object, ...], list[str]] = {}
    for name, made in servos.items():
        if made.copy is not None:
            groups.setdefault((made.key, made.piece), []).append(name)
    for (key, _), names in groups.items():
        pairs.setdefault(str(cast(tuple[str, ...], key)[-1]), []).append(names)
    angles: dict[str, float] = {}
    for item in items:
        found = _SET.fullmatch(item.strip())
        if found is None:
            raise InvalidDefinition(f"--set {item}: give <name>=<number><deg|rad>, as rake=2deg",
                                    data={"field": "--set", "value": item})
        name, number, unit = found["name"], float(found["number"]), found["unit"]
        name = name.removesuffix(".angle")
        if unit is None:
            raise InvalidDefinition(f"--set {item}: the number has no unit; write deg or rad, as "
                                    f"{name}={found['number']}deg",
                                    data={"field": "--set", "value": item})
        value = math.radians(number) if unit == "deg" else number
        if name in servos:
            finals = [name]
        elif len(pairs.get(name, ())) == 1:
            finals = pairs[name][0]
        elif name in pairs:
            listed = ", ".join(n for names in pairs[name] for n in names)
            raise InvalidDefinition(f"--set {item}: two or more mirrored pieces have a servo "
                                    f"{name} ({listed}); give the final name of each",
                                    data={"field": "--set", "value": item})
        else:
            known = [*servos, *pairs]
            near = nearest(name, known)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(f"--set {item}: {name} is not a servo of the craft{hint}",
                              data={"field": "--set", "unknown": [name], "nearest": near,
                                    "known": known})
        for final in finals:
            servo = craft.vessel.part(final)
            assert isinstance(servo, Servo)
            angles[str(servo.angle)] = value
    return angles


def _fixed(values: Any) -> list[float]:
    """The 3 numbers with 4 decimals (0.1 mm, or 1e-4 of a unit vector), with no -0.0."""
    return [round(float(value), 4) + 0.0 for value in values]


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


def _vec(values: Sequence[float]) -> str:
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
