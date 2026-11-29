"""What the loader writes and shows: the build folder, the changed sources, the merged
description, the list of overrides, the first table of a part (design 6, 7 and 10).

- `write(craft)` writes `build/<stem of the top file>/` next to the top file: `vessel.json`,
  `import_report.json` and `cad_binding.json` when the craft has them, `mesh_plan.json` when it
  has a `mesh` key, and `merged.yaml`. The JSON files are those of `hs.Project.save`: with a plan
  the folder is a project folder (`hs.Project.load` reads it). A file of an earlier write that no
  longer applies is removed. It also writes `build/.gitignore` (the one line `*`), so that the
  derived folder does not show in `git status`. Nothing else is written. The command is
  `hs build <top file>`.
- `kept_folder(top)`: `build/<stem>/kept/`, the folder of the kept results of the craft; it
  writes `build/.gitignore` too (`ignored_build_folder`).
- `changed_sources(craft)`: the source files whose SHA-256 is not the one in the
  `import_report.json` of the build folder.
- `merged(craft)` and `merged_yaml(craft)`: the merged top file (after its includes, with the
  values of the whole craft) and each placed piece (after its includes), with the place of each
  value. The YAML text is for reading: the loader does not read it.
- `overrides(craft)`: the values that a later file replaced or removed, with both sides.
- `first_table(top, part, ...)`: the command `hs stations`. It writes the table of a part from a
  `.foil` source, and never replaces a file. Other parts from a `.foil` source can have no table
  yet.

A place is `<file>:<line>`, with the path of the file from the folder of the top file.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

from hydrosandbox.craft.files import (
    Description,
    KeyPath,
    Origin,
    Override,
    Reader,
    load_description,
)
from hydrosandbox.craft.keys import GOMBOC, STEP, table_kind
from hydrosandbox.craft.place import placed
from hydrosandbox.craft.sources import Spacing, first_rows
from hydrosandbox.craft.text import element_names, entry, named, source_foil
from hydrosandbox.errors import InvalidCraft, InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.project.document import from_document, to_document
from hydrosandbox.project.project import (
    BINDING_FILE,
    PLAN_FILE,
    REPORT_FILE,
    VESSEL_FILE,
    Project,
)

if TYPE_CHECKING:
    from hydrosandbox.craft.build import Craft

__all__ = ["IGNORE_FILE", "IGNORE_TEXT", "KEPT_FOLDER", "MERGED_FILE", "build_folder",
           "changed_sources", "first_table", "ignored_build_folder", "kept_folder", "merged",
           "merged_yaml", "overrides", "write"]

MERGED_FILE = "merged.yaml"
"""The merged description in the build folder."""
IGNORE_FILE = ".gitignore"
IGNORE_TEXT = "*\n"
"""`build/.gitignore`: git ignores all of `build/`."""
KEPT_FOLDER = "kept"
"""The folder in `build/<stem>/` that holds the kept results of the craft (`hs.store.Store`)."""

_PLAIN_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_PLAIN_TEXT = re.compile(r"[A-Za-z_][A-Za-z0-9_./-]*")
"""A text written with no quotes: a name, a point, a file name."""
_NOT_PLAIN = frozenset({"true", "false", "null", "yes", "no", "on", "off", "y", "n", "nan",
                        "inf"})
"""Words that a YAML reader can take as a value: such a key or text is written in quotes."""
_PIECE_VALUES: Mapping[KeyPath, str] = MappingProxyType({("values",): (
    "the values of the whole craft are in the craft block; a value of the top file wins")})
"""The note on the `values` of a piece in `merged.yaml`."""


# The build folder


def build_folder(top: Path) -> Path:
    """`<folder of the top file>/build/<stem of the top file>`."""
    return top.parent / "build" / top.stem


def kept_folder(top: Path) -> Path:
    """`build/<stem>/kept/` of a top file: the folder of its kept results (`hs.store.Store`),
    for `hs references`, `hs distance` and the studio. It writes `build/.gitignore` (as `hs
    build`), so that git does not see the kept files; the store makes the folder when it keeps
    a result. A file in the place of a folder is an error (`ignored_build_folder`)."""
    return ignored_build_folder(top, KEPT_FOLDER) / KEPT_FOLDER


def ignored_build_folder(top: Path, *inside: str) -> Path:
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


def write(craft: Craft) -> Path:
    """Write the build folder of `craft` (module docstring) and return it."""
    folder = build_folder(craft.top)
    for each in (folder.parent, folder):
        if each.exists() and not each.is_dir():
            raise InvalidDefinition(f"{each} is not a folder: delete the file, then run hs "
                                    "build again", data={"folder": str(each)})
    folder.mkdir(parents=True, exist_ok=True)
    (folder.parent / IGNORE_FILE).write_text(IGNORE_TEXT)
    if craft.plan is not None:
        Project(craft.vessel, craft.plan, craft.import_report, craft.binding).save(folder)
    else:
        (folder / PLAN_FILE).unlink(missing_ok=True)
        for name, obj in ((VESSEL_FILE, craft.vessel), (REPORT_FILE, craft.import_report),
                          (BINDING_FILE, craft.binding)):
            if obj is None:
                (folder / name).unlink(missing_ok=True)
            else:  # the form of `Project.save`
                text = json.dumps(to_document(obj), indent=1, sort_keys=True)
                (folder / name).write_text(text + "\n")
    (folder / MERGED_FILE).write_text(merged_yaml(craft))
    return folder


def changed_sources(craft: Craft) -> tuple[str, ...]:
    """The paths (from the folder of the top file) of the source files of the craft whose
    SHA-256 is not the one in `build/<stem>/import_report.json`. A source that the earlier report
    does not have is not listed. `()` when the file does not exist."""
    file = build_folder(craft.top) / REPORT_FILE
    if not file.is_file() or craft.import_report is None:
        return ()
    try:
        report = from_document(json.loads(file.read_text(encoding="utf-8")))
    except ValueError as error:
        raise InvalidDefinition(f"{file}: not an import report ({error}). The build folder is "
                                "derived: delete it, then run hs build <top file>.",
                                data={"file": str(file)}) from error
    if not isinstance(report, ImportReport):
        raise InvalidDefinition(f"{file}: a {type(report).__name__} document, not an import "
                                "report. The build folder is derived: delete it, then run hs "
                                "build <top file>.",
                                data={"file": str(file)})
    before = {source.path: source.sha256 for source in report.sources}
    return tuple(source.path for source in craft.import_report.sources
                 if source.path in before and before[source.path] != source.sha256)


# The merged description


def _place(origin: Origin, folder: Path) -> str:
    return f"{os.path.relpath(origin.file, folder)}:{origin.line}"


def _dotted(path: KeyPath) -> str:
    return ".".join(str(key) for key in path)


def _scopes(craft: Craft) -> list[tuple[str | None, Mapping[str, Any],
                                         Mapping[KeyPath, Origin], Sequence[Override]]]:
    """The craft (None) and each placed piece (the name of its `use` entry): its data, its
    origins and its overrides."""
    scopes: list[tuple[str | None, Mapping[str, Any], Mapping[KeyPath, Origin],
                       Sequence[Override]]] = [
        (None, craft.description, craft.origins, craft.overrides)]
    scopes += [(use, piece.data, piece.origins, piece.overrides)
               for use, piece in craft.pieces.items()]
    return scopes


def merged(craft: Craft) -> dict[str, Any]:
    """`{"merged": {"craft": ..., "pieces": {<use>: ...}}, "origins": {"craft": {<key path>:
    <file>:<line>}, "pieces": {<use>: {...}}}}`. A key path is dotted: `body.cg_m.0`."""
    folder = craft.top.parent
    origins = [{_dotted(path): _place(origin, folder) for path, origin in scope.items()}
               for _, _, scope, _ in _scopes(craft)]
    return {
        "merged": {"craft": craft.description,
                   "pieces": {use: piece.data for use, piece in craft.pieces.items()}},
        "origins": {"craft": origins[0],
                    "pieces": dict(zip(craft.pieces, origins[1:], strict=True))},
    }


def merged_yaml(craft: Craft) -> str:
    """The text of `merged.yaml`: `merged(craft)["merged"]` as YAML, each key with the comment
    `# <file>:<line>` of its origin. A list is written on one line. The `values` of a piece get
    a comment: the values of the whole craft are in the `craft` block, and a value of the top
    file wins."""
    folder = craft.top.parent
    lines = [(f"# The merged description of {craft.top.name}: for reading, the loader does not "
              "read this file."),
             "# Each key has the file and the line that set it, from the folder of the top file.",
             f"craft:  # {craft.top.name}, after its includes, with the values of the whole craft"]
    _emit(craft.description, (), craft.origins, folder, 1, lines)
    lines.append("pieces:" if craft.pieces else "pieces: {}")
    for use, piece in craft.pieces.items():
        lines.append(f"  {_key(use)}:  # {os.path.relpath(piece.top, folder)} after its "
                     f"includes, placed at {_place(craft.origin(('use', use)), folder)}")
        _emit(piece.data, (), piece.origins, folder, 2, lines, _PIECE_VALUES)
    return "\n".join(lines) + "\n"


def _key(key: str) -> str:
    plain = _PLAIN_KEY.fullmatch(key) is not None and key.lower() not in _NOT_PLAIN
    return key if plain else json.dumps(key)


def _emit(data: Mapping[str, Any], path: KeyPath, origins: Mapping[KeyPath, Origin],
          folder: Path, depth: int, lines: list[str],
          notes: Mapping[KeyPath, str] | None = None) -> None:
    """Write `data` as YAML lines at `depth`, each key with its place; `notes` puts a text
    before the place in the comment of a key path."""
    indent = "  " * depth
    for key, value in data.items():
        here = (*path, key)
        origin = origins.get(here)
        words = [notes[here]] if notes and here in notes else []
        words += [_place(origin, folder)] if origin is not None else []
        comment = f"  # {'; '.join(words)}" if words else ""
        if isinstance(value, dict) and value:
            lines.append(f"{indent}{_key(key)}:{comment}")
            _emit(value, here, origins, folder, depth + 1, lines)
        else:
            lines.append(f"{indent}{_key(key)}: {_flow(value)}{comment}")


def _flow(value: Any) -> str:
    """A scalar, a list (on one line) or an empty map as YAML. A text that a reader takes as
    another text or as a number is written in quotes (JSON is YAML)."""
    if isinstance(value, list):
        return "[" + ", ".join(_flow(item) for item in value) + "]"
    if isinstance(value, str) and _PLAIN_TEXT.fullmatch(value) and (
            value.lower() not in _NOT_PLAIN):
        return value
    return json.dumps(value)


def overrides(craft: Craft) -> list[dict[str, Any]]:
    """The values that a later file replaced or removed: for each key path (in the order of the
    first override), the winner (its place and its value; `removed` for a `null`), and the place
    of each value that it replaced, first to last. `piece` is the `use` entry of a piece whose
    includes override a value, else None."""
    folder = craft.top.parent
    found: list[dict[str, Any]] = []
    for use, data, origins, listed in _scopes(craft):
        groups: dict[KeyPath, list[Override]] = {}
        for override in listed:
            groups.setdefault(override.path, []).append(override)
        for path, group in groups.items():
            value, present = _value_at(data, path)
            winner = origins[path] if present else group[-1].winner
            found.append({"path": _dotted(path), "piece": use, "removed": not present,
                          "winner": {"at": _place(winner, folder), "value": value},
                          "losers": [_place(each.loser, folder) for each in group]})
    return found


def _value_at(data: Mapping[str, Any], path: KeyPath) -> tuple[Any, bool]:
    node: Any = data
    for key in path:
        items: Mapping[Any, Any] = dict(enumerate(node)) if isinstance(node, list) else (
            node if isinstance(node, dict) else {})
        if key not in items:
            return None, False
        node = items[key]
    return node, True


# The first table (hs stations)


def first_table(top: str | Path, part: str, count: int, spacing: Spacing,
                elements: Sequence[str] | None = None) -> tuple[Path, int]:
    """Write the first table of a lifting part from a `.foil` source (design 10, "The first
    table"): the columns `element` and `t`, `count` stations on each element (`first_rows`).
    Return the file and the number of rows.

    `part` is a final name (a part of a mirrored piece: `elevator_stbd` or `elevator_port`; the
    two copies have one table). `elements` are names of the source file in the order of the
    span; None takes the one element of the file. The part needs `from: {source}` and a
    `stations` key that names a file that does not exist. The text of the craft is checked first:
    a missing table of a part from a `.foil` source (this part or another) is the one error that
    is allowed.
    """
    description = load_description(top)
    file, written = _owner(description, part)
    spec = file.data["parts"][written]
    path: KeyPath = ("parts", written)
    if not isinstance(spec, dict):
        _text_pass(description, missing=False)
        raise InvalidCraft.from_errors([entry(file, "WrongKind", path, "the part is not a map.")])
    origin, sources = spec.get("from"), named(file.data, "sources")
    name = origin.get("source") if isinstance(origin, dict) else None
    source = sources.get(name) if isinstance(name, str) else None
    suffix = Path(source["file"]).suffix.lower() if isinstance(source, dict) and isinstance(
        source.get("file"), str) else ""
    if isinstance(origin, dict) and ("solid" in origin or suffix in STEP):
        raise InvalidCraft.from_errors([entry(
            file, "NotGomboc", (*path, "from"), "the part is cut from a solid of a STEP file. "
            "hs stations writes the table of a part from a .foil source only. Write the table "
            "by hand: one column station_m, the place of each station along the axis `lateral` "
            "of the part, in metres. `hs cad solids <file> --unit <unit>` prints the box of each "
            "solid of the file.")])
    if not isinstance(origin, dict):
        raise InvalidCraft.from_errors([entry(
            file, "NoSource", path, f"the part `{written}` has no `from`. hs stations writes the "
            "table of a part from a .foil source (`from: {source: <name>}`). Write the table of "
            "a typed part by hand: columns le_x_m, le_y_m, le_z_m, chord_m, twist_deg, "
            "section.")])
    stations = spec.get("stations")
    if not isinstance(stations, str) or table_kind(spec, sources) != "stations_gomboc" or (
            suffix not in GOMBOC):
        _text_pass(description, missing=False)  # the key check names the error
        raise InvalidCraft.from_errors([entry(
            file, "MissingKey", path, f"write `stations: {written}.stations.csv` in the part: "
            "hs stations writes the table in that file.")])
    table = file.folder_of((*path, "stations")) / stations
    if table.exists():
        raise InvalidCraft.from_errors([entry(
            file, "TableExists", (*path, "stations"), f"the table {stations!r} exists "
            f"({table}). hs stations does not replace a file: delete it or rename it, or name "
            "another file in `stations`.")])
    _text_pass(description, missing=True)
    errors: list[dict[str, Any]] = []
    foil = source_foil(file, written, {}, errors, Reader())
    if foil is None:
        raise InvalidCraft.from_errors(errors)
    source_path: KeyPath = ("sources", spec["from"]["source"], "file")
    if elements is None:
        if len(foil.elements) != 1:
            names = foil.names()
            raise InvalidCraft.from_errors([entry(
                file, "Elements", source_path, f"the source file has {len(names)} element "
                f"names: {element_names(foil)}. Give the elements of the part with --elements "
                "<name>,<name>, in the order of the span.")])
        elements = [foil.elements[0].name]
    for name in elements:
        if foil.find(name) is None:
            near = nearest(name, list(foil.names()))
            hint = f" Did you mean {near}?" if near is not None else ""
            found = entry(file, "UnknownName", source_path, f"--elements: the source file has "
                          f"no element {name!r}.{hint} Its element names are "
                          f"{element_names(foil)}.")
            if near is not None:
                found["nearest"] = near
            raise InvalidCraft.from_errors([found])
    if isinstance(count, bool) or count < 2:
        raise InvalidDefinition(f"--count {count}: give 2 or more stations on each element",
                                data={"count": count})
    rows = first_rows(foil, list(elements), count, spacing)
    text = "element,t\n" + "".join(f"{name},{t:.6g}\n" for name, t in rows)
    with table.open("x", encoding="utf-8") as out:  # "x": never replace a file
        out.write(text)
    return table, len(rows)


def _owner(description: Description, part: str) -> tuple[Description, str]:
    """The file that holds the part with the final name `part`, and its name as written."""
    names: list[str] = []
    for written in named(description.data, "parts"):
        if written == part:
            return description, written
        names.append(written)
    for use, spec in named(description.data, "use").items():
        given = spec.get("file") if isinstance(spec, dict) else None
        if not isinstance(given, str):
            continue
        file = (description.folder_of(("use", use, "file")) / given).resolve()
        if not file.is_file():
            continue  # the text pass reports it
        piece = load_description(file)
        sides = ("_stbd", "_port") if spec.get("mirror") is True else ("",)
        for written in named(piece.data, "parts"):
            for side in sides:
                if written + side == part:
                    return piece, written
                names.append(written + side)
    near = nearest(part, names)
    hint = f" Did you mean {near}?" if near is not None else ""
    raise UnknownKeys(f"the craft {description.top.name} has no part {part!r}.{hint} Its parts "
                      f"are {', '.join(names)}.", data={"part": part, "nearest": near})


def _text_pass(description: Description, *, missing: bool) -> None:
    """The text pass of the craft (`placed`). With `missing`, a missing table of a part from a
    `.foil` source (`TableNotFound`, of this part or of another) is allowed: two such parts can
    each get their table. Each other error of the text stops the command (a missing table of
    another kind too)."""
    listed = placed(description).errors
    allowed = _foil_tables(description) if listed and missing else set()
    left = [e for e in listed if not (e["kind"] == "TableNotFound"
                                      and (e["file"], e["line"]) in allowed)]
    if left:
        raise InvalidCraft.from_errors(left)


def _foil_tables(description: Description) -> set[tuple[str, int]]:
    """The place (file, line) of the `stations` key of each part from a `.foil` source, in the
    top file and in each piece that can be read."""
    files = [description]
    for use, spec in named(description.data, "use").items():
        given = spec.get("file") if isinstance(spec, dict) else None
        if isinstance(given, str):
            file = (description.folder_of(("use", use, "file")) / given).resolve()
            try:
                files.append(load_description(file))
            except InvalidCraft:
                continue  # the text pass reports it
    found: set[tuple[str, int]] = set()
    for file in files:
        sources = named(file.data, "sources")
        for name, part in named(file.data, "parts").items():
            if isinstance(part, dict) and table_kind(part, sources) == "stations_gomboc" and (
                    ("parts", name, "stations") in file.origins):
                where = file.origin(("parts", name, "stations"))
                found.add((where.file, where.line))
    return found
