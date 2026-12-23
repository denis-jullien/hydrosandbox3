"""The `hs` command.

Commands:

- `hs new-reference <folder>`: write the reference boat project (`dt_s` 0.005 s, reference
  speed 6 m/s, speed range 4 to 10 m/s). Each `declared_at` in the files is the text
  `hs new-reference`. Refuse a folder that holds a project file already (`craft.json` or
  `solve.json`).
- `hs describe <path> [--kept F | --no-kept] [--json]`: the description of the craft and the mesh
  settings of its solve. For a craft file, also its parameters: the value, the range and the
  written value of each, and the set in use of its params file. A craft file with no
  `solve(p)` is described with no solve.
- `hs check <path> [--kept F | --no-kept] [--json]`: make the mesh and print the gate report.
- `hs mesh <path> --out <dir> [--pictures] [--kept F | --no-kept] [--json]`: make the mesh; when all
  gates pass, write the ParaView files (and with `--pictures` the PNG files) and print the list of
  files. When a gate fails, print the report and write no file.
- `hs status <path> [--kept F | --no-kept] [--json]`: list the kept results of the craft in
  the store of `--kept` (`hs.status` with the solve of the path): one line for each kind and
  label, current or out of date with the ids that changed, and the drag tables that the store does
  not keep. The first line names the path and, for a craft file, the values of its parameters (a
  set of the params file or the written values). With `--no-kept`, a folder that does not exist
  or a path that is not a folder (a file), it says so (exit 0; no folder is made). A mesh is kept in
  the memory of one process only: the command lists no mesh. It writes no file (but the cuts of a
  solid part when its solve takes the kept tables).
- `hs references <path> [--kept F | --no-kept] [--json]`: read each reference file of the craft
  (`hs.Craft(references=...)`, `hs.reference.read`) and print its path as the craft gives it,
  its unit, its axes (against the body axes), whether it is measured, the deflection used, its
  triangle count, its box in body axes, its groups with their counts (a group with faces that
  gave no triangles is marked) and the notes.
- `hs hull <path> [--workers N] [--kept F | --no-kept] [--json]`: make the station tables of each
  hull of the craft (`hs.Craft(hulls=...)`, `hydrosandbox.hull.kept`) and keep them, or read the
  kept ones; print the file, the place and the volume of the tables of each hull.
- `hs distance <path> [--tolerance-mm X] [--cap-mm Y] [--kept F | --no-kept] [--json]`: measure each
  foil, strut and pod of the craft against the references with `measure=True`
  (`hs.reference.distances`): the vertices of each loft, at zero joint angles, to the nearest
  triangle. One row for each part: the part, the points in the numbers, the mean, the 95th
  percentile and the largest distance (mm), the share within the tolerance (default 1 mm), the
  count with no counterpart and what it was measured against (the groups that `match` names,
  or the groups that hold the nearest triangles with their share); a part that is not measured
  says why. The cap applies only to a part that `match` does not limit: a point of it farther
  than the cap (default 5 % of the longest side of the box of the lofts) has no counterpart.
  Under the table: the notes, and the tolerance of the triangles of each reference. A craft
  with no reference with `measure=True` gives one line. A craft that fails a gate is measured
  all the same (the output names each failed gate); the exit code is 0: a distance is a
  measure, not a gate.
- `hs pose <path> [--set NAME=VALUE ...] [--kept F | --no-kept] [--json]`: move the joints and the
  flaps and print, in body axes, the position and the three axes of each frame, the points
  `first.le`, `first.te`, `last.le`, `last.te` of each foil and strut (`hs.export.points`) moved
  by the frame of their part, and for each flap that is not at 0 how far the middle of its
  trailing edge moved (`hs.export.pose`). `NAME` is a command (`rake_cmd`; the command of an
  actuator gives the value to each thing that it drives) or a joint or a flap by its name
  (`rake`) or its angle signal (`rake.angle`); `VALUE` is `<number>deg` or `<number>rad`. A
  propeller is refused. A later `--set` of a thing replaces an earlier one; a thing that no
  `--set` names is at 0. A value outside the travel is shown all the same, and named. A craft
  that fails a gate is shown all the same: the output names each failed gate, and the exit code
  is 0 (a pose is a picture; `hs check` is the gate).
- `hs export rhino <path> --out FILE.3dm [--reference NAME | --body] [--unit mm|m|inch]
  [--kept F | --no-kept] [--json]`: write the built craft at zero joint angles as a Rhino file
  (`hs.export.rhino.write`), in the axes and the unit of a CAD model, so that it lies on that
  model in Rhino. `--reference NAME` takes the placement of that reference of the craft (its
  axes, its origin and its unit); the default is the first reference; with no reference, or
  with `--body`, the body axes and metres (with no reference a note says how to lay the file on
  a CAD model). `--unit` wins. `--out` is required and must end with `.3dm`; a file that the
  craft reads (a reference, the source of a part) is not replaced. It prints the file, the axes
  in words and the unit with where each comes from, and the count of layers and objects. A
  craft that fails a gate is written all the same (exit code 0). The file is an output: nothing
  reads it back as a craft.
- `hs cad solids <file> --unit <u> [--axes "-x,+y,-z"] [--at-m "0,0,0"]`: print the solid
  table of a STEP file in body axes and metres: index, box, extent, volume and face count. The
  options make the placement of the file (`hs.Placement`): `--axes` names the CAD axes that are
  body x, y and z; `--at-m` is the place of the origin of the file in body axes, in metres. The
  default placement is the body axes, at 0.
- `hs studio <craft.py> [--port N] [--no-open] [--kept F | --no-kept] [--memory-gb N]
  [--load-limit-s N]`: start the studio server of the craft file (the package of
  `studio/server`, environment `studio` of pixi) as a child process and wait for it. The studio
  shows the craft and makes a new picture when a file of the craft changes. The server prints
  the address `http://127.0.0.1:<port>` and opens the page in the browser. Ctrl-C ends it. A
  path that does not end with `.py` is refused with the words of `hs.load` (exit 2); `hs
  studio` reads no file. `--kept` is the store folder of the kept results (default: the
  default folder, see below); with `--no-kept` the store is in memory and nothing is kept.
  `--memory-gb` is the memory limit of the worker process of the server, in GB of address space
  (default 8, at least 4). `--load-limit-s` is the time limit of a load of the craft file, in
  seconds (default 10). Outside the environment `studio`, it says so (exit 2). `hs studio` takes
  no `--json`. Its exit code is that of the server (2 for a wrong option, a path that is not a
  file or a port that cannot be bound), 0 after Ctrl-C, or 128 + the signal number after SIGTERM
  or SIGHUP. When a server of the craft file runs already (the registry of the studio servers),
  `hs studio` with no option but `--no-open` (the default folder is no option) opens the page
  of that server and ends with 0: it starts no second server. `--kept`, `--no-kept`, `--port`,
  `--memory-gb` and `--load-limit-s` start a server of their own.
- `hs lsp [--kept F | --no-kept] [--editor COMMAND] [--alone-s N]`: the language server of craft
  files for an editor (the package of `studio/server`, environment `studio` of pixi). The
  editor starts it; it talks the Language Server Protocol on stdin and stdout. `hs lsp`
  replaces its process with the language server of that package, with the same options (it
  adds `--kept <default folder>` unless `--no-kept` is given). For
  each open craft file it uses the studio server that runs, or starts one with no window.
  `--kept` is the store folder of a studio server that it starts (default: the default
  folder; `--no-kept`: a store in memory); `--editor` is the command that shows a line in the
  editor (it gets `FILE:LINE:COLUMN`); `--alone-s` is the time after the last page and editor at
  which a studio server that it started ends (default 10). Outside the environment `studio`, it
  says so (exit 2). `hs lsp` takes no `--json`.
- `hs desk <craft.py> [--port N] [--bridge-port N] [--bridge-address A] [--no-open]`: the live
  desk of the craft file (environment `studio` of pixi). It loads the craft file (a file that does
  not load is refused with the words of `hs.load`, exit 2), then replaces its process with the
  desk of the package of `studio/server`. The desk starts the scene node `hs_scene` and
  `foxglove_bridge` (`ros2 launch hs_scene desk.launch.py`, environment `ros`) as one new process
  group, builds the page `desk/web` when its build is missing or older than its sources (`pixi run
  -e desk build-desk`), serves the page at `http://127.0.0.1:<port>/?port=<bridge port>` and opens
  it in the browser. `--port` is the port of the page (default 0: a free port); `--bridge-port` is
  the port of the bridge (default 8865); `--bridge-address` is the address that the bridge listens
  on: 127.0.0.1 (default) or 0.0.0.0 (one line of warning: no Origin check, any client can
  publish; the page of `hs desk` stays at 127.0.0.1). Any other address is refused (one line, exit
  1). It starts no router, no plant and no controller: start them before or after it
  (ros/README.md). A bridge port in use (a second `hs desk`), a bridge address that cannot be
  used, a failed check of pixi or of the environment `ros`, a page port that cannot be bound, a
  failed build or a ROS side that ends gives one line and exit code 1, and no child is left.
  Ctrl-C ends it (exit 0) and stops the group (SIGTERM, then SIGKILL after 5 s); SIGTERM or SIGHUP
  gives 128 + the signal number. Outside the environment `studio`, it says so (exit 2). `hs desk`
  takes no `--json`.

The `<path>` of each command on a craft is a craft file (`.py`, `hs.load`) or a saved project
folder (`hs.Project.load`), `hydrosandbox.cli.target`. A craft file takes the set in use of its
params file `<stem>.params.json`, when there is one. `check`, `mesh` and `status` refuse a craft
file with no `solve(p)`; `distance`, `pose` and `export rhino` mesh it with the display solve
(`hs.export.display_solve`) and print one line that says so. In the output of `describe`, the
sites of a craft file name it by the path that the command was given. The text of `check`,
`mesh`, `status`, `references`, `distance`, `pose` and `export rhino` starts with one line that
names the path and the values of the parameters: `<path> (craft file, the set 'NAME' of the
params file)`, `<path> (craft file, the values written in the craft file)` or `<path>
(project)`. Their `--json` document holds the name of that set under `"set"` (null: the
written values, or a project); `describe` gives it under `"params"`.

`--kept FOLDER` of `describe`, `check`, `mesh`, `references`, `distance`, `pose` and
`export rhino` is the folder of the kept results (`hs.Store`): a part cut from a STEP file keeps
its cuts there, and a reference its triangles and the distances of the parts, so a second run
cuts and reads nothing. With `--no-kept` the cuts are kept in the memory of the command only (a
first build of the kitefoil cuts for about one minute: `docs/validation/stage3.md`). The
commands that use kept results (the commands above and `hs studio`, `hs lsp`) have one default
folder: `$HYDROSANDBOX_KEPT` when it is set and not empty, else
`$XDG_CACHE_HOME/hydrosandbox/kept`, else `~/.cache/hydrosandbox/kept`. `--kept` and `--no-kept`
cannot be used together. The folder can be deleted at any time. Each of these commands but
`hs lsp` prints one line on stderr (`hs: kept results in <folder>` or `hs: kept results in
memory (--no-kept)`); stdout and `--json` do not change. The Python API has no default folder.
No command writes into the tree by default. The relative paths of the outside files of a
project folder are read from the parent of the folder (`hs.Project.load`); those of a craft file
from the folder of the craft file (`hs.load`).

An object that a command makes itself has the command text as its declaration site (`hs
new-reference`, `hs cad solids`), not the line of the launcher script of one machine.

`--json` is accepted before and after each command but `hs studio`, `hs lsp` and `hs desk`. With
`--json`, stdout holds one JSON document and nothing else; an error is `{"error":
HsError.document()}`, and an error document holds no `"set"`. Without `--json`, an error goes
to stderr as one line: the kind and the message.

Exit codes: 0 success, 1 a gate failed, 2 a definition error, a usage error, or a file or folder
that cannot be read or written. Five exceptions: `hs pose`, `hs distance` and `hs export rhino`
give 0 when a gate fails (they name the gate; a pose, a measure and a file are not gates),
`hs studio` gives the exit code of its server, or 128 + a signal number, and `hs desk` gives 1
when it cannot start or its ROS side ends, or 128 + a signal number (see above). A fault
that is not one of these is a bug: it is not caught.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn

from hydrosandbox.cli.craft import run_check, run_mesh
from hydrosandbox.cli.desk import BRIDGE_ADDRESS, BRIDGE_PORT, run_desk
from hydrosandbox.cli.export import EXPORT_RHINO_HELP, run_export_rhino
from hydrosandbox.cli.hull import HULL_HELP, default_workers, run_hull
from hydrosandbox.cli.hull import KEPT as HULL_KEPT
from hydrosandbox.cli.kept import add_kept
from hydrosandbox.cli.motion import POSE_HELP, SET_HELP, run_pose
from hydrosandbox.cli.output import ERROR, GATE_FAILED, emit, fail
from hydrosandbox.cli.project import (
    KEPT,
    run_cad_solids,
    run_describe,
    run_new_reference,
)
from hydrosandbox.cli.reference import (
    DEFAULT_TOLERANCE_MM,
    DISTANCE_HELP,
    REFERENCES_HELP,
    run_distance,
    run_references,
)
from hydrosandbox.cli.reference import KEPT as REFERENCE_KEPT
from hydrosandbox.cli.status import HELP as STATUS_HELP
from hydrosandbox.cli.status import KEPT as STATUS_KEPT
from hydrosandbox.cli.status import run_status
from hydrosandbox.cli.studio import run_lsp, run_studio
from hydrosandbox.cli.target import TARGET
from hydrosandbox.errors import GateFailed, HsError
from hydrosandbox.placement import UNITS

_VALUE_OPTIONS = ("--axes", "--at-m")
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
    parser = _Parser(prog="hs", description="hydrosandbox: craft definition and mesh.")
    parser.add_argument("--json", action="store_true", help="print one JSON document")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    new = commands.add_parser(
        "new-reference", parents=[common], help="write the reference boat project"
    )
    new.add_argument("folder", type=Path)
    new.set_defaults(run=run_new_reference)

    show = commands.add_parser("describe", parents=[common], help="describe the craft")
    show.add_argument("path", type=Path, help=TARGET)
    add_kept(show, KEPT)
    show.set_defaults(run=run_describe)

    check = commands.add_parser("check", parents=[common], help="run the mesh gates")
    check.add_argument("path", type=Path, help=TARGET)
    add_kept(check, KEPT)
    check.set_defaults(run=run_check)

    make = commands.add_parser("mesh", parents=[common], help="write the mesh files")
    make.add_argument("path", type=Path, help=TARGET)
    make.add_argument("--out", type=Path, required=True, help="folder for the files")
    make.add_argument("--pictures", action="store_true", help="also write the PNG files")
    add_kept(make, KEPT)
    make.set_defaults(run=run_mesh)

    state = commands.add_parser("status", parents=[common], help="list the kept results",
                                description=STATUS_HELP)
    state.add_argument("path", type=Path, help=TARGET)
    add_kept(state, STATUS_KEPT)
    state.set_defaults(run=run_status)

    references = commands.add_parser("references", parents=[common],
                                     help="read the reference files of the craft",
                                     description=REFERENCES_HELP)
    references.add_argument("path", type=Path, help=TARGET)
    add_kept(references, REFERENCE_KEPT)
    references.set_defaults(run=run_references)

    hulls = commands.add_parser("hull", parents=[common],
                                help="make the station tables of the hulls",
                                description=HULL_HELP)
    hulls.add_argument("path", type=Path, help=TARGET)
    hulls.add_argument("--workers", type=int, default=default_workers(), metavar="N",
                       help="the count of worker processes (default: %(default)s)")
    add_kept(hulls, HULL_KEPT)
    hulls.set_defaults(run=run_hull)

    measured = commands.add_parser("distance", parents=[common],
                                   help="measure the built parts against the references",
                                   description=DISTANCE_HELP)
    measured.add_argument("path", type=Path, help=TARGET)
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
    add_kept(measured, REFERENCE_KEPT)
    measured.set_defaults(run=run_distance)

    moved = commands.add_parser("pose", parents=[common],
                                help="move the joints and the flaps and print the frames",
                                description=POSE_HELP)
    moved.add_argument("path", type=Path, help=TARGET)
    moved.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help=SET_HELP)
    add_kept(moved, KEPT)
    moved.set_defaults(run=run_pose)

    export = commands.add_parser("export", parents=[common],
                                 help="write the built craft for another tool")
    export_tools = export.add_subparsers(dest="tool", required=True, metavar="tool")
    to_rhino = export_tools.add_parser("rhino", parents=[common],
                                       help="write the built craft as a Rhino file",
                                       description=EXPORT_RHINO_HELP)
    to_rhino.add_argument("path", type=Path, help=TARGET)
    to_rhino.add_argument("--out", type=Path, required=True,
                          help="the file to write, ending with .3dm (required: no command "
                               "writes into the tree by default)")
    axes = to_rhino.add_mutually_exclusive_group()
    axes.add_argument("--reference", default=None, metavar="NAME",
                      help="the name of a reference of the craft: its placement gives the axes, "
                           "the origin and the unit of the file (default: the first reference)")
    axes.add_argument("--body", action="store_true",
                      help="the body axes (x forward, y starboard, z down) and metres")
    to_rhino.add_argument("--unit", choices=tuple(UNITS), default=None,
                          help="the unit of the file (default: the unit of the placement of the "
                               "reference; m for the body axes)")
    add_kept(to_rhino, KEPT)
    to_rhino.set_defaults(run=run_export_rhino)

    studio = commands.add_parser(
        "studio", help="show a craft file in the studio page",
        description="Start the studio server of the craft file (environment studio of pixi) "
                    "and wait for it. The server binds 127.0.0.1 only, prints its address and "
                    "opens the page in the browser. Ctrl-C ends it.")
    studio.add_argument("craft", type=Path, help="the craft file (.py)")
    studio.add_argument("--port", type=int, default=0, help="the port (default 0: a free port)")
    studio.add_argument("--no-open", action="store_true", help="do not open the browser")
    add_kept(studio, "the store folder of the kept results")
    studio.add_argument("--memory-gb", default=None, metavar="N",
                        help="the memory limit of the worker process of the server, GB of "
                             "address space (default 8, at least 4)")
    studio.add_argument("--load-limit-s", default=None, metavar="N",
                        help="the time limit of a load of the craft file in seconds (default "
                             "10)")
    studio.set_defaults(run=run_studio)

    lsp = commands.add_parser(
        "lsp", help="the language server of craft files for an editor",
        description="Start the language server of craft files (environment studio of pixi). "
                    "An editor starts it and talks to it on stdin and stdout. For each open "
                    "craft file it uses the studio server that runs, or starts one with no "
                    "window.")
    add_kept(lsp, "the store folder of the kept results of a studio server that it starts")
    lsp.add_argument("--editor", default=None, metavar="COMMAND",
                     help="the command that shows a line in the editor, as 'zed -e'; it gets "
                          "FILE:LINE:COLUMN (default: the editor shows the line)")
    lsp.add_argument("--alone-s", default=None, metavar="N",
                     help="a studio server that it starts ends N seconds after its last page "
                          "and editor (default 10)")
    lsp.set_defaults(run=run_lsp)

    live = commands.add_parser(
        "desk", help="show the running plant of a craft file in the live desk",
        description="Load the craft file, start the scene node and foxglove_bridge "
                    "(environment ros of pixi) and serve the page desk/web (environment studio "
                    "of pixi). It starts no router, no plant and no controller. Ctrl-C ends it "
                    "and its children.")
    live.add_argument("craft", type=Path, help="the craft file (.py)")
    live.add_argument("--port", type=int, default=0,
                      help="the port of the page (default 0: a free port)")
    live.add_argument("--bridge-port", type=int, default=BRIDGE_PORT,
                      help=f"the port of foxglove_bridge (default {BRIDGE_PORT})")
    live.add_argument("--bridge-address", default=BRIDGE_ADDRESS,
                      help=f"the address that foxglove_bridge listens on: 127.0.0.1 (default "
                           f"{BRIDGE_ADDRESS}) or 0.0.0.0 (each interface, with a warning)")
    live.add_argument("--no-open", action="store_true", help="do not open the browser")
    live.set_defaults(run=run_desk)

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
        "--at-m", default="0,0,0",
        help='the origin of the file in body axes, metres, as "0,0,0"'
    )
    solids.set_defaults(run=run_cad_solids)
    return parser

