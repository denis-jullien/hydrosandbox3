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
- `hs studio <top> [--port N] [--no-open] [--kept FOLDER] [--memory-gb N]`: start the studio
  server of the top file (the package of `studio/server`, environment `studio` of pixi) as a
  child process and wait for it. It prints the address `http://127.0.0.1:<port>` and opens the
  page in the browser. Ctrl-C ends it. `--kept` is the folder of the kept results (default
  `build/<stem>/kept/` beside the top file). `--memory-gb` is the memory limit of the worker
  process of the server, in GB of address space (default 8). Outside the environment `studio`,
  it says so (exit 2). `hs studio` takes no `--json`. Its exit code is that of the server (2
  for a wrong option or a port that cannot be bound), 0 after Ctrl-C, or 128 + the signal
  number after SIGTERM or SIGHUP.

An `InvalidCraft` error without `--json` is one line for each of its errors on stderr:
`<file>:<line>: <message>`.

An object that a command makes itself has the command text as its declaration site (`hs
new-reference`, `hs cad solids`), not the line of the launcher script of one machine.

`--json` is accepted before and after each command but `hs studio`. With `--json`, stdout
holds one JSON document and nothing else; an error is `{"error": HsError.document()}`. Without
`--json`, an error goes to stderr as one line: the kind and the message.

Exit codes: 0 success, 1 a gate failed, 2 a definition error, a usage error, or a file or folder
that cannot be read or written. Three exceptions: `hs pose`, `hs distance` and `hs export rhino`
give 0 when a gate fails (they name the gate; a pose and a Rhino file are pictures and a
distance is a measure, not a gate). `hs studio` gives the exit code of its server, or
128 + a signal number (see above). A fault that is not one of these is a bug: it is not
caught.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from hydrosandbox.cad.session import UNITS
from hydrosandbox.cli.craft import run_build, run_check, run_mesh, run_stations
from hydrosandbox.cli.export import run_export_rhino
from hydrosandbox.cli.motion import run_pose
from hydrosandbox.cli.output import ERROR, GATE_FAILED, emit, fail
from hydrosandbox.cli.project import (
    TARGET,
    run_cad_solids,
    run_describe,
    run_new_reference,
    run_schema,
    run_types,
)
from hydrosandbox.cli.reference import DEFAULT_TOLERANCE_MM, run_distance, run_references
from hydrosandbox.cli.studio import run_studio
from hydrosandbox.craft.sources import SPACINGS
from hydrosandbox.errors import GateFailed, HsError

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
            emit({"error": {"kind": "UsageError", "message": error.message,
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
        return fail(error.document(), as_json=args.json, code=code)
    except OSError as error:
        document = {
            "kind": type(error).__name__,
            "message": str(error),
            "data": {"file": None if error.filename is None else str(error.filename)},
        }
        return fail(document, as_json=args.json)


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
    new.set_defaults(run=run_new_reference)

    show = commands.add_parser("describe", parents=[common], help="describe the project")
    show.add_argument("folder", type=Path, metavar="folder_or_top", help=TARGET)
    views = show.add_mutually_exclusive_group()
    views.add_argument("--merged", action="store_true",
                       help="a top file: the merged description with the origin of each value")
    views.add_argument("--overrides", action="store_true",
                       help="a top file: the overridden values with both sides")
    show.set_defaults(run=run_describe)

    check = commands.add_parser("check", parents=[common], help="run the mesh gates")
    check.add_argument("folder", type=Path, metavar="folder_or_top", help=TARGET)
    check.set_defaults(run=run_check)

    build = commands.add_parser("build", parents=[common],
                                help="check a top file and write its build folder")
    build.add_argument("top", type=Path)
    build.set_defaults(run=run_build)

    make = commands.add_parser("mesh", parents=[common], help="write the mesh files")
    make.add_argument("folder", type=Path, metavar="folder_or_top", help=TARGET)
    make.add_argument("--out", type=Path, required=True, help="folder for the files")
    make.add_argument("--pictures", action="store_true", help="also write the PNG files")
    make.set_defaults(run=run_mesh)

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
    stations.set_defaults(run=run_stations)

    references = commands.add_parser(
        "references", parents=[common], help="read the reference files of a top file",
        description="Read each reference file of the craft and print its file, its unit, the "
                    "deflection used, its triangle count, its box in body axes and its groups. "
                    "The triangles are kept in build/<name of the top file>/kept/: the command "
                    "can make that folder and build/.gitignore.")
    references.add_argument("top", type=Path)
    references.set_defaults(run=run_references)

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
    measured.set_defaults(run=run_distance)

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
    moved.set_defaults(run=run_pose)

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
    to_rhino.set_defaults(run=run_export_rhino)

    studio = commands.add_parser(
        "studio", help="show a top file in the studio page",
        description="Start the studio server of the top file (environment studio of pixi) and "
                    "wait for it. The server binds 127.0.0.1 only, prints its address and opens "
                    "the page in the browser. Ctrl-C ends it.")
    studio.add_argument("top", type=Path)
    studio.add_argument("--port", type=int, default=0, help="the port (default 0: a free port)")
    studio.add_argument("--no-open", action="store_true", help="do not open the browser")
    studio.add_argument("--kept", type=Path, default=None,
                        help="the folder of the kept results (default: build/<stem>/kept/ beside "
                             "the top file)")
    studio.add_argument("--memory-gb", default=None, metavar="N",
                        help="the memory limit of the worker process of the server, GB of "
                             "address space (default 8)")
    studio.set_defaults(run=run_studio)

    schema = commands.add_parser("schema", parents=[common], help="print the JSON Schema")
    schema.add_argument("--piece", action="store_true", help="the schema of a piece")
    schema.set_defaults(run=run_schema)

    project = commands.add_parser("project", parents=[common], help="project tools")
    tools = project.add_subparsers(dest="tool", required=True, metavar="tool")
    types = tools.add_parser("types", parents=[common], help="print the typed parts module")
    types.add_argument("folder", type=Path, metavar="folder_or_top", help=TARGET)
    types.set_defaults(run=run_types)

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
    solids.set_defaults(run=run_cad_solids)
    return parser

