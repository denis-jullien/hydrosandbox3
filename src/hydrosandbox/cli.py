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

from hydrosandbox.definition.reference import reference_boat
from hydrosandbox.describe import describe
from hydrosandbox.errors import GateFailed, HsError, InvalidDefinition
from hydrosandbox.export.paraview import paraview
from hydrosandbox.export.pictures import pictures
from hydrosandbox.mesh.mesh import mesh_unchecked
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

SUCCESS, GATE_FAILED, ERROR = 0, 1, 2
"""The exit codes."""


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
    args_in = list(sys.argv[1:] if argv is None else argv)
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
    show.add_argument("folder", type=Path)
    show.set_defaults(run=_describe)

    check = commands.add_parser("check", parents=[common], help="run the mesh gates")
    check.add_argument("folder", type=Path)
    check.set_defaults(run=_check)

    make = commands.add_parser("mesh", parents=[common], help="write the mesh files")
    make.add_argument("folder", type=Path)
    make.add_argument("--out", type=Path, required=True, help="folder for the files")
    make.add_argument("--pictures", action="store_true", help="also write the PNG files")
    make.set_defaults(run=_mesh)

    project = commands.add_parser("project", parents=[common], help="project tools")
    tools = project.add_subparsers(dest="tool", required=True, metavar="tool")
    types = tools.add_parser("types", parents=[common], help="print the typed parts module")
    types.add_argument("folder", type=Path)
    types.set_defaults(run=_types)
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


def _describe(args: argparse.Namespace) -> int:
    project = Project.load(args.folder)
    description = describe(project.vessel, project.plan, project.report)
    if args.json:
        _emit(description.document())
    else:
        print(description.text())
    return SUCCESS


def _check(args: argparse.Namespace) -> int:
    project = Project.load(args.folder)
    report = mesh_unchecked(project.vessel, project.plan, report=project.report).report
    if args.json:
        _emit(report.document())
    else:
        print(report.table())
        failed = len(report.failed())
        print("all gates passed" if report.passed else f"{failed} gate result(s) failed")
    return SUCCESS if report.passed else GATE_FAILED


def _mesh(args: argparse.Namespace) -> int:
    project = Project.load(args.folder)
    made = mesh_unchecked(project.vessel, project.plan, report=project.report)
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


def _types(args: argparse.Namespace) -> int:
    source = typed_module(Project.load(args.folder), folder=str(args.folder))
    if args.json:
        _emit({"module": source})
    else:
        print(source, end="")
    return SUCCESS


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
    else:
        print(_line(document["kind"], document["message"]), file=sys.stderr)
    return code
