"""Read one file of a craft: a YAML file or a CSV table.

Each value comes with its origin: the file, the line and the column of its key. A later step uses
the origin in its messages, so that a person finds the text to change. Each value also has its
span (`Span`): the place of the value itself, from its first column to one after its last.
Lines and columns start at 1.

`Reader` is the one way to read a file of a craft: it takes the text of a file from `texts` (the
unsaved buffers of an editor) before the disk, and it reads each `.foil` source file of a load
one time (`Reader.foil`). `read_yaml` and `read_table` read one file from the disk.

This module reads one file only. Includes and merge are in another module. It is the one module
that imports `ruamel.yaml`, and it imports it inside its functions.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hydrosandbox.errors import InvalidCraft
from hydrosandbox.importers.gomboc import GombocFoil, read_foil

KeyPath = tuple[str | int, ...]
"""The place of a value in a file: the keys and the list indexes from the top, e.g. `("a", 2)`."""


@dataclass(frozen=True)
class Origin:
    """The place of a text in a file. `line` and `column` start at 1."""

    file: str
    line: int
    column: int

    def text(self) -> str:
        """`"<file>:<line>"`."""
        return f"{self.file}:{self.line}"


@dataclass(frozen=True)
class Span:
    """The place of a value in a file: `line` and `column` of its first character, `end_line`
    and `end_column` one after its last character. Lines and columns count from 1. A column
    counts characters (code points), not bytes and not UTF-16 units: a character outside the
    Basic Multilingual Plane before the value on the same line is one column. `file` is
    resolved. The rules for each kind of YAML value are in `Reader.yaml`; a cell of a table is
    in `Table.span`."""

    file: Path
    line: int
    column: int
    end_line: int
    end_column: int


def _error(kind: str, message: str, file: str, line: int, column: int,
           path: KeyPath = ()) -> InvalidCraft:
    """An `InvalidCraft` with one error."""
    return InvalidCraft.from_errors([{"kind": kind, "message": message, "file": file,
                                      "line": line, "column": column, "path": list(path)}])


_LINE_BREAK = re.compile(r"\r\n|[\r\n\x85\u2028\u2029]")
"""The line breaks of YAML 1.2 (the marks of the YAML reader count lines with them)."""
_MERGE = "<<"


class Reader:
    """The one way to read a file of a craft (a YAML file, a table, a `.foil` source file).

    The text of a file is the text that `texts` gives for it (an unsaved buffer of an editor),
    else the text of the file on the disk. The paths of `texts` are compared after
    `Path.resolve()`; a path that no read asks for is not used. A file read two times gives the
    same text. `files` are the files read, resolved, in the order of the first read.

    One reader is one load: the text pass and the build use the same reader, so each `.foil`
    file of the load is read and parsed one time (`foil`).
    """

    def __init__(self, texts: Mapping[Path, str] | None = None) -> None:
        self._texts = {Path(path).resolve(): text.removeprefix("\ufeff")
                       for path, text in (texts or {}).items()}
        self._read: dict[Path, str] = {}
        self._foils: dict[Path, GombocFoil] = {}

    @property
    def files(self) -> tuple[Path, ...]:
        """The files read, resolved, in the order of the first read."""
        return tuple(self._read)

    def is_file(self, path: Path) -> bool:
        """`texts` has the file, or it is a file on the disk."""
        return path.resolve() in self._texts or path.is_file()

    def exists(self, path: Path) -> bool:
        """`texts` has the file, or the path exists on the disk."""
        return path.resolve() in self._texts or path.exists()

    def text(self, path: Path) -> str:
        """The text of the file. A file that cannot be read raises `InvalidCraft`
        (`FileNotReadable`, `FileNotText`) with the path as given."""
        file = path.resolve()
        if file not in self._read:
            if file in self._texts:
                self._read[file] = self._texts[file]
            else:
                self._read[file] = _disk_text(path)
        return self._read[file]

    def sha256(self, path: Path) -> str:
        """The SHA-256 of the file: of its text in UTF-8 when `texts` has it, else of the bytes
        on the disk. The hash of an overlay can differ from the hash of the same text on the
        disk (a BOM, other line ends): the import report then shows the file as changed."""
        file = path.resolve()
        if file in self._texts:
            return hashlib.sha256(self._texts[file].encode("utf-8")).hexdigest()
        return hashlib.sha256(file.read_bytes()).hexdigest()

    def yaml(self, path: str | Path,
             ) -> tuple[dict[str, Any], dict[KeyPath, Origin], dict[KeyPath, Span]]:
        """Read a YAML 1.2 file whose top level is a map (`read_yaml`), and the span of each
        value by its `KeyPath`.

        The span of a value:

        - a value (a number, a text with or with no quotes, a flow map or list, a text or a
          flow list wrapped over two or more lines): from its first character to one after its
          last. The quotes and the brackets are in the span; a comment and the spaces before
          it are not. An anchor or a tag before the value is in the span;
        - a block text (`|`, `>`): from its indicator to the end of its last line with text
          (the empty lines that a `|+` keeps are not in the span);
        - a map or a list after a `-` (it starts on the line of the `-`): to the end of its last
          value;
        - a map or a list under its key, and a key with no value (no `null`, no `~`): the key;
        - a key that comes from a merge key (`<<`): the span of the map that holds the merge;
        - a value given by an alias (`*name`): the span of the value of the anchor.
        """
        file = Path(path)
        text = self.text(file)
        data, origins = _yaml(text, str(file))
        return data, origins, _spans(text, file.resolve(), origins)

    def table(self, path: str | Path) -> Table:
        """Read a CSV table (`read_table`)."""
        file = Path(path)
        return _table(self.text(file), file)

    def foil(self, path: Path) -> GombocFoil:
        """The Gomboc `.foil` file at `path` (`hydrosandbox.importers.gomboc.read_foil`), read
        from the disk one time for this reader: a second call for the same file (after
        `Path.resolve()`) gives the same object. `texts` does not give a `.foil` file. A file
        that cannot be read raises the error of `read_foil` at each call."""
        file = path.resolve()
        if file not in self._foils:
            self._foils[file] = read_foil(path)
        return self._foils[file]


def _disk_text(path: Path) -> str:
    name = str(path)
    try:
        return path.read_text(encoding="utf-8-sig", newline="")
    except OSError as problem:
        raise _error("FileNotReadable", f"cannot read the file ({problem.strerror}). "
                     "Check the path and the name.", name, 1, 1) from problem
    except UnicodeDecodeError as problem:
        raise _error("FileNotText", "the file is not UTF-8 text. Save it as UTF-8.",
                     name, 1, 1) from problem


def read_yaml(path: str | Path) -> tuple[dict[str, Any], dict[KeyPath, Origin]]:
    """Read a YAML 1.2 file whose top level is a map, from the disk.

    Gives plain data (dict, list, float, int, str, bool, None) and the origin of each key and of
    each list item, by its `KeyPath`. A key that comes from a merge key (`<<`) has the origin of
    the map that holds the merge. A key typed two times, a text that is not YAML and a top level
    that is not a map raise `InvalidCraft`. An anchor and a merge key work inside the file.
    """
    data, origins, _ = Reader().yaml(path)
    return data, origins


def _yaml(text: str, name: str) -> tuple[dict[str, Any], dict[KeyPath, Origin]]:
    """The data and the origins of the YAML `text` of the file `name` (`read_yaml`)."""
    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap, CommentedSeq, TaggedScalar
    from ruamel.yaml.error import YAMLError
    from ruamel.yaml.scalarbool import ScalarBoolean

    try:
        loaded = YAML().load(text)
    except YAMLError as problem:
        mark = getattr(problem, "problem_mark", None) or getattr(problem, "context_mark", None)
        line, column = (mark.line + 1, mark.column + 1) if mark is not None else (1, 1)
        reason = getattr(problem, "problem", None) or str(problem)
        kind = "DuplicateKey" if type(problem).__name__ == "DuplicateKeyError" else "YamlSyntax"
        hint = " Type each key one time in a file." if kind == "DuplicateKey" else ""
        raise _error(kind, f"{reason}.{hint}", name, line, column) from problem
    except ValueError as problem:  # a tag of the YAML core on a value that it does not fit
        raise _error("TagNotAllowed", f"a value cannot be read ({problem}). Check the tags "
                     "(as !!int) and delete them: the format has no tags.", name, 1, 1) from None
    if loaded is None:
        loaded = CommentedMap()
    if not isinstance(loaded, CommentedMap):
        raise _error("NotAMap", "the file must be a map of keys and values at its top level. "
                     "Start it with `header:`.", name, 1, 1)

    origins: dict[KeyPath, Origin] = {}

    def refuse_tag(node: Any, path: KeyPath, near: Origin) -> None:
        """The format has no tags. A tag of the YAML core (`!!str`, `!!map`...) may stay."""
        tag = getattr(node, "tag", None)
        value = getattr(tag, "value", None)
        if value is not None and not value.startswith("tag:yaml.org,2002:"):
            raise _error("TagNotAllowed", f"the tag {value} is not allowed: the format has no "
                         "tags. Delete the tag.", near.file, near.line, near.column, path)

    def convert(node: Any, path: KeyPath, near: Origin) -> Any:
        if isinstance(node, CommentedMap | CommentedSeq | TaggedScalar):
            refuse_tag(node, path, near)
        if isinstance(node, TaggedScalar):
            return _tagged(node, path, near)
        if isinstance(node, CommentedMap):
            result: dict[str, Any] = {}
            for key in node:
                if not isinstance(key, str):
                    raise _error("KeyNotText", f"the key {key!r} must be text.", near.file,
                                 near.line, near.column, path)
                where = node.lc.data.get(key)
                here = Origin(name, where[0] + 1, where[1] + 1) if where else near
                origins[(*path, key)] = here
                result[key] = convert(node[key], (*path, key), here)
            return result
        if isinstance(node, CommentedSeq):
            items: list[Any] = []
            for index, item in enumerate(node):
                where = node.lc.data.get(index)
                here = Origin(name, where[0] + 1, where[1] + 1) if where else near
                origins[(*path, index)] = here
                items.append(convert(item, (*path, index), here))
            return items
        if node is None or isinstance(node, bool):
            return node
        if isinstance(node, ScalarBoolean):  # a boolean with an anchor: an `int` subclass
            return bool(node)
        if isinstance(node, int):
            return int(node)
        if isinstance(node, float):
            return float(node)
        return str(node)

    top = Origin(name, 1, 1)
    return convert(loaded, (), top), origins


def _tagged(node: Any, path: KeyPath, near: Origin) -> bool | int | float | str:
    """The value of a scalar with a tag of the YAML core: `!!str 5` is the text `5`."""
    kind = node.tag.value.rpartition(":")[2]
    text = str(node.value)
    try:
        if kind == "int":
            return int(text)
        if kind == "float":
            return float(text)
        if kind == "bool" and text.lower() in ("true", "false"):
            return text.lower() == "true"
    except ValueError:
        pass
    if kind != "str":
        raise _error("TagNotAllowed", f"the tag !!{kind} does not fit the value {text!r}. "
                     "Delete the tag.", near.file, near.line, near.column, path)
    return text


def _spans(text: str, file: Path, origins: Mapping[KeyPath, Origin]) -> dict[KeyPath, Span]:
    """The span of each value of `origins` in the YAML `text` of `file` (rules: `Reader.yaml`).
    The text is read again as nodes: the nodes have the first and the last place of each
    value."""
    from ruamel.yaml import YAML
    from ruamel.yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

    lines = _LINE_BREAK.split(text)
    found: dict[KeyPath, Span] = {}

    def empty(node: Node) -> bool:
        return isinstance(node, ScalarNode) and node.value == "" and node.style is None

    def block(node: Node) -> bool:
        return isinstance(node, MappingNode | SequenceNode) and node.flow_style is not True

    def end_of(node: Node) -> tuple[int, int]:
        """The line and the column (from 0) one after the last character of the value."""
        start, end = node.start_mark, node.end_mark
        if block(node) and node.value:
            last = node.value[-1]
            if isinstance(node, MappingNode) and empty(last[1]):
                line = last[0].end_mark.line
                return line, lines[line].find(":", last[0].end_mark.column) + 1
            found = end_of(last[1] if isinstance(node, MappingNode) else last)
            if found > (start.line, start.column):  # else an alias: its anchor is before
                return found
        if end.column == 0 and end.line > start.line:  # a block text: the next line
            line = end.line - 1
            while line > start.line and not lines[line].strip():
                line -= 1
            return line, len(lines[line].rstrip())
        return end.line, end.column

    def span(node: Node, key: Node | None) -> Span:
        start = node.start_mark
        if key is not None and (empty(node) or (block(node) and start.line > key.start_mark.line)):
            return Span(file, key.start_mark.line + 1, key.start_mark.column + 1,
                        key.end_mark.line + 1, key.end_mark.column + 1)
        if empty(node):
            return Span(file, start.line + 1, start.column + 1, start.line + 1, start.column + 1)
        line, column = end_of(node)
        return Span(file, start.line + 1, start.column + 1, line + 1, column + 1)

    def walk(node: Node, path: KeyPath) -> None:
        if isinstance(node, MappingNode):
            for key, item in node.value:
                if not isinstance(key, ScalarNode) or (key.value == _MERGE and key.style is None):
                    continue
                here = (*path, key.value)
                found[here] = span(item, key)
                walk(item, here)
        elif isinstance(node, SequenceNode):
            for index, item in enumerate(node.value):
                found[(*path, index)] = span(item, None)
                walk(item, (*path, index))

    top = YAML().compose(text)
    if top is not None:
        walk(top, ())
    spans: dict[KeyPath, Span] = {}
    for path in origins:
        near = path
        while near and near not in found:
            near = near[:-1]
        spans[path] = found[near] if near else Span(file, 1, 1, 1, 1)
    return spans


@dataclass(frozen=True)
class Table:
    """A CSV table. Each cell is text, `""` when empty. `rows` are in the order of the file."""

    path: Path
    columns: tuple[str, ...]
    rows: tuple[dict[str, str], ...]
    lines: tuple[int, ...]
    """The line of the file of each row. The header is on line 1."""
    starts: tuple[tuple[int, ...], ...]
    """For each row, the column (from 1) where each cell starts, on the line of the row."""
    ends: tuple[tuple[int, ...], ...]
    """For each row, the column one after the last character of each cell (its comma, or the
    end of the line)."""

    def origin(self, row: int, column: str) -> Origin:
        """The place of the cell. `row` counts the data rows from 1: the header is not a row."""
        if not 1 <= row <= len(self.rows) or column not in self.columns:
            raise KeyError(f"no cell at row {row}, column {column!r} in {self.path}")
        start = self.starts[row - 1][self.columns.index(column)]
        return Origin(str(self.path), self.lines[row - 1], start)

    def span(self, row: int, column: str | None = None) -> Span:
        """The span of the cell: all its text between the commas (its spaces and its quotes
        too); an empty cell has an empty span. With `column` None, the span of the whole row.
        The file is resolved."""
        if not 1 <= row <= len(self.rows) or (column is not None and column not in self.columns):
            raise KeyError(f"no cell at row {row}, column {column!r} in {self.path}")
        starts, ends = self.starts[row - 1], self.ends[row - 1]
        index = None if column is None else self.columns.index(column)
        start, end = (starts[0], ends[-1]) if index is None else (starts[index], ends[index])
        line = self.lines[row - 1]
        return Span(self.path.resolve(), line, start, line, end)


def _cells(record: str) -> tuple[list[int], list[int]]:
    """The column (from 1) where each cell of a CSV record starts, and the column one after its
    last character. A quote hides a comma."""
    starts, ends = [1], []
    quoted = False
    for index, char in enumerate(record):
        if char == '"':
            quoted = not quoted
        elif char == "," and not quoted:
            ends.append(index + 1)
            starts.append(index + 2)
    ends.append(len(record) + 1)
    return starts, ends


def read_table(path: str | Path) -> Table:
    """Read a CSV table from the disk. The first line has the names of the columns.

    The file may have a BOM, `\\r\\n` line ends and quoted cells (a spreadsheet makes them). Rows of
    empty cells at the end are dropped. A row is never moved. A cell with a line break is refused.
    An empty file, an empty or repeated name of a column, and a row with more or fewer cells than
    the header raise `InvalidCraft`.
    """
    return Reader().table(path)


def _table(text: str, file: Path) -> Table:
    """The table of the CSV `text` of `file` (`read_table`)."""
    import io

    name = str(file)
    reader = csv.reader(io.StringIO(text, newline=""))
    # Only `\r\n`, `\n` and `\r` end a line: the reader splits on the same three.
    raw_lines = re.split(r"\r\n|\n|\r", text)
    rows: list[tuple[int, list[str], tuple[list[int], list[int]]]] = []
    previous = 0
    for record in reader:
        first = previous + 1
        if reader.line_num != first:
            where = "the header" if not rows else f"row {len(rows)}"
            raise _error("LineBreakInCell", f"a cell of {where} has a line break. A cell must "
                         "be on one line: delete the break.", name, first, 1)
        previous = reader.line_num
        rows.append((first, record, _cells(raw_lines[first - 1])))
    if not rows:
        raise _error("EmptyTable", "the table is empty. Its first line must have the names of "
                     "the columns.", name, 1, 1)
    while len(rows) > 1 and not any(cell.strip() for cell in rows[-1][1]):
        rows.pop()
    _, head, (head_starts, _) = rows[0]
    columns = tuple(cell.strip() for cell in head)
    for index, column in enumerate(columns):
        if column == "":
            raise _error("EmptyColumnName", f"column {index + 1} has no name. Name it, or "
                         "delete it.", name, 1, head_starts[index], ())
        if column in columns[:index]:
            raise _error("DuplicateColumn", f"the column {column!r} is on the line two times. "
                         "Give each column one name.", name, 1, head_starts[index], ())
    body: list[dict[str, str]] = []
    lines: list[int] = []
    all_starts: list[tuple[int, ...]] = []
    all_ends: list[tuple[int, ...]] = []
    for line, record, (starts, ends) in rows[1:]:
        if len(record) != len(columns):
            raise _error("RowWidth", f"the row has {len(record)} cells and the header has "
                         f"{len(columns)}. Give each row one cell for each column.", name, line, 1)
        body.append(dict(zip(columns, record, strict=True)))
        lines.append(line)
        all_starts.append(tuple(starts))
        all_ends.append(tuple(ends))
    return Table(file, columns, tuple(body), tuple(lines), tuple(all_starts), tuple(all_ends))


@dataclass(frozen=True)
class Override:
    """A value of an earlier file that a later file replaced or removed."""

    path: KeyPath
    winner: Origin
    loser: Origin


@dataclass(frozen=True)
class Description:
    """The merged description of a craft, with the origin and the span of each value."""

    top: Path
    data: dict[str, Any]
    """The merged values. A key set to `null` is not here. The `header` key is not here."""
    origins: dict[KeyPath, Origin]
    overrides: tuple[Override, ...]
    files: tuple[Path, ...]
    """The files that were read, in the order of reading. The top file is the last."""
    spans: dict[KeyPath, Span]
    """The span of each value of `origins`, in the file of its origin (`Reader.yaml`)."""

    def origin(self, path: KeyPath) -> Origin:
        """The place where the value at `path` was set. Raises `KeyError` if there is no value."""
        try:
            return self.origins[path]
        except KeyError:
            raise KeyError(f"no value at {path!r} in the description of {self.top}") from None

    def folder_of(self, path: KeyPath) -> Path:
        """The folder of the file that holds the value at `path`. A relative path in that value
        starts there."""
        return Path(self.origin(path).file).parent


_FORMAT = 1
_HEADER_KEYS = ("format", "includes")


def _under(key: KeyPath, prefix: KeyPath) -> bool:
    return key[: len(prefix)] == prefix


def _copy_children(origins: dict[KeyPath, Origin], source: dict[KeyPath, Origin],
                   path: KeyPath) -> None:
    """Copy the origins of all values under `path` from `source`."""
    origins.update({k: v for k, v in source.items() if len(k) > len(path) and _under(k, path)})


def _drop_children(origins: dict[KeyPath, Origin], path: KeyPath) -> None:
    """Delete the origins of all values under `path`."""
    for gone in [k for k in origins if len(k) > len(path) and _under(k, path)]:
        del origins[gone]


def _read_header(data: dict[str, Any], origins: dict[KeyPath, Origin], file: Path) -> list[str]:
    """Check the header of a file and give its include list."""
    name = str(file)
    header = data.get("header")
    if not isinstance(header, dict):
        raise _error("HeaderMissing", "the file has no header. Start it with `header:` and "
                     "`format: 1` under it.", name, 1, 1, ("header",))
    here = origins[("header",)]
    for key in header:
        if key not in _HEADER_KEYS:
            where = origins.get(("header", key), here)
            close = difflib.get_close_matches(key, _HEADER_KEYS, n=1)
            entry: dict[str, object] = {
                "kind": "HeaderKeyUnknown", "file": name, "line": where.line,
                "column": where.column, "path": ["header", key],
                "message": f"the header key {key!r} is not known. The header has only "
                           f"{' and '.join(f'`{k}`' for k in _HEADER_KEYS)}."
                           + (f" Did you mean `{close[0]}`?" if close else "")}
            if close:
                entry["nearest"] = close[0]
            raise InvalidCraft.from_errors([entry])
    format_ = header.get("format")
    if type(format_) is not int or format_ != _FORMAT:
        where = origins.get(("header", "format"), here)
        raise _error("FormatNotSupported", f"the format {format_!r} is not known. This loader "
                     "reads `format: 1`. Write `format: 1` in the header.",
                     name, where.line, where.column, ("header", "format"))
    includes = header.get("includes", [])
    if not isinstance(includes, list):
        where = origins[("header", "includes")]
        raise _error("IncludesNotList", "`includes` must be a list of file names, e.g. "
                     "`includes: [base.yaml]`.", name, where.line, where.column,
                     ("header", "includes"))
    for index, item in enumerate(includes):
        if not isinstance(item, str):
            where = origins[("header", "includes", index)]
            raise _error("IncludeNotText", "each item of `includes` must be a file name.",
                         name, where.line, where.column, ("header", "includes", index))
    return includes


_Read = tuple[Path, dict[str, Any], dict[KeyPath, Origin], dict[KeyPath, Span]]
"""One file read for a merge: its path, its data, its origins and its spans."""


def _walk(file: Path, chain: tuple[Path, ...], seen: set[Path], order: list[_Read],
          reader: Reader) -> None:
    """Read `file` after the files that it includes (depth first). A file is read one time."""
    data, origins, spans = reader.yaml(file)
    includes = _read_header(data, origins, file)
    for index, item in enumerate(includes):
        where = origins[("header", "includes", index)]
        target = (file.parent / item).resolve()
        if target in chain or target == file:
            names = " -> ".join(p.name for p in (*chain, file, target))
            raise _error("IncludeLoop", f"the includes make a loop: {names}. Remove one of "
                         "them.", str(file), where.line, where.column,
                         ("header", "includes", index))
        if not reader.is_file(target):
            raise _error("IncludeNotFound", f"the file {item!r} does not exist (looked for "
                         f"{target}). A path is relative to the folder of this file. Check the "
                         "name.", str(file), where.line, where.column,
                         ("header", "includes", index))
        if target in seen:
            continue
        _walk(target, (*chain, file), seen, order, reader)
    seen.add(file)
    data.pop("header")
    order.append((file, data, {k: v for k, v in origins.items() if not _under(k, ("header",))},
                  spans))


def _no_value(origin: Origin, key: str | int, reader: Reader) -> bool:
    """The key at `origin` has nothing after its colon (a comment aside): no `null`, no `~`."""
    try:
        line = reader.text(Path(origin.file)).splitlines()[origin.line - 1]
    except (InvalidCraft, IndexError):
        return False
    rest = line[origin.column - 1:]
    head = f"{key}:" if not rest.startswith(("'", '"')) else None
    if head is None or not rest.startswith(head):
        return False
    return rest[len(head):].split("#", 1)[0].strip() == ""


def _merge(into: dict[str, Any], new: dict[str, Any], path: KeyPath,
           origins: dict[KeyPath, Origin], new_origins: dict[KeyPath, Origin],
           overrides: list[Override], reader: Reader) -> None:
    """Put the map `new` over the map `into`, key by key. `into` and `origins` change."""
    for key, value in new.items():
        here = (*path, key)
        mine = new_origins[here]
        if key not in into:
            if value is None:
                dotted = ".".join(map(str, here))
                if _no_value(mine, key, reader):
                    message = (f"{dotted}: the key has no value. Write its value after the "
                               "colon, or its content under it, indented; or delete the line. "
                               "(A key with no value is a null: it removes a key of an included "
                               "file, and there is none here.)")
                else:
                    message = (f"{dotted}: a null removes a key of an included file. There is "
                               "no such key here. Write a value or delete the line.")
                raise _error("NullRemovesNothing", message, mine.file, mine.line, mine.column,
                             here)
            origins[here] = mine
            if isinstance(value, dict):
                into[key] = {}
                _merge(into[key], value, here, origins, new_origins, overrides, reader)
            else:
                into[key] = value
                _copy_children(origins, new_origins, here)
            continue
        old = into[key]
        before = origins[here]
        if value is None:
            overrides.append(Override(here, mine, before))
            del into[key]
            _drop_children(origins, here)
            del origins[here]
            continue
        origins[here] = mine
        if isinstance(value, dict) and isinstance(old, dict):
            _merge(old, value, here, origins, new_origins, overrides, reader)
            continue
        overrides.append(Override(here, mine, before))
        _drop_children(origins, here)
        if isinstance(value, dict):
            into[key] = {}
            _merge(into[key], value, here, origins, new_origins, overrides, reader)
            continue
        into[key] = value
        _copy_children(origins, new_origins, here)


def load_description(top: str | Path, reader: Reader | None = None) -> Description:
    """Read a top file and its includes with `reader` (default: from the disk), and merge them
    (design 7).

    The files of `header.includes` come first, in the order of the list, depth first. The file
    comes after them, so it wins. Two maps merge key by key. Any other value replaces the value
    before it whole, whatever the two kinds are (a later step checks the kind of each key). A key
    set to `null` removes the key of an included file; a null that
    removes nothing is an error. The header is checked (`format: 1`) and is not in `data`.
    The span of a value is the span in the file of its origin.
    """
    file = Path(top).resolve()
    reader = Reader() if reader is None else reader
    order: list[_Read] = []
    _walk(file, (), set(), order, reader)
    data: dict[str, Any] = {}
    origins: dict[KeyPath, Origin] = {}
    overrides: list[Override] = []
    for _, part, part_origins, _ in order:
        _merge(data, part, (), origins, part_origins, overrides, reader)
    spans_of = {str(path): spans for path, _, _, spans in order}
    spans = {path: spans_of[origin.file][path] for path, origin in origins.items()}
    return Description(file, data, origins, tuple(overrides), tuple(p for p, *_ in order), spans)
