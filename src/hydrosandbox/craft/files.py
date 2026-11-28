"""Read one file of a craft: a YAML file or a CSV table.

Each value comes with its origin: the file, the line and the column. A later step uses the origin
in its messages, so that a person finds the text to change. Lines and columns start at 1.

This module reads one file only. Includes and merge are in another module. It is the one module
that imports `ruamel.yaml`, and it imports it inside its functions.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hydrosandbox.errors import InvalidCraft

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


def _error(kind: str, message: str, file: str, line: int, column: int,
           path: KeyPath = ()) -> InvalidCraft:
    """An `InvalidCraft` with one error."""
    return InvalidCraft.from_errors([{"kind": kind, "message": message, "file": file,
                                      "line": line, "column": column, "path": list(path)}])


def _read_text(path: Path, name: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", newline="")
    except OSError as problem:
        raise _error("FileNotReadable", f"cannot read the file ({problem.strerror}). "
                     "Check the path and the name.", name, 1, 1) from problem
    except UnicodeDecodeError as problem:
        raise _error("FileNotText", "the file is not UTF-8 text. Save it as UTF-8.",
                     name, 1, 1) from problem


def read_yaml(path: str | Path) -> tuple[dict[str, Any], dict[KeyPath, Origin]]:
    """Read a YAML 1.2 file whose top level is a map.

    Gives plain data (dict, list, float, int, str, bool, None) and the origin of each key and of
    each list item, by its `KeyPath`. A key that comes from a merge key (`<<`) has the origin of
    the map that holds the merge. A key typed two times, a text that is not YAML and a top level
    that is not a map raise `InvalidCraft`. An anchor and a merge key work inside the file.
    """
    from ruamel.yaml import YAML
    from ruamel.yaml.comments import CommentedMap, CommentedSeq, TaggedScalar
    from ruamel.yaml.error import YAMLError
    from ruamel.yaml.scalarbool import ScalarBoolean

    file = Path(path)
    name = str(file)
    text = _read_text(file, name)
    try:
        loaded = YAML().load(text)
    except YAMLError as problem:
        mark = getattr(problem, "problem_mark", None) or getattr(problem, "context_mark", None)
        line, column = (mark.line + 1, mark.column + 1) if mark is not None else (1, 1)
        reason = getattr(problem, "problem", None) or str(problem)
        kind = "DuplicateKey" if type(problem).__name__ == "DuplicateKeyError" else "YamlSyntax"
        hint = " Type each key one time in a file." if kind == "DuplicateKey" else ""
        raise _error(kind, f"{reason}.{hint}", name, line, column) from problem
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

    def origin(self, row: int, column: str) -> Origin:
        """The place of the cell. `row` counts the data rows from 1: the header is not a row."""
        if not 1 <= row <= len(self.rows) or column not in self.columns:
            raise KeyError(f"no cell at row {row}, column {column!r} in {self.path}")
        start = self.starts[row - 1][self.columns.index(column)]
        return Origin(str(self.path), self.lines[row - 1], start)


def _cell_starts(record: str) -> list[int]:
    """The column (from 1) where each cell of a CSV record starts. A quote hides a comma."""
    starts = [1]
    quoted = False
    for index, char in enumerate(record):
        if char == '"':
            quoted = not quoted
        elif char == "," and not quoted:
            starts.append(index + 2)
    return starts


def read_table(path: str | Path) -> Table:
    """Read a CSV table. The first line has the names of the columns.

    The file may have a BOM, `\\r\\n` line ends and quoted cells (a spreadsheet makes them). Rows of
    empty cells at the end are dropped. A row is never moved. A cell with a line break is refused.
    An empty file, an empty or repeated name of a column, and a row with more or fewer cells than
    the header raise `InvalidCraft`.
    """
    import io

    file = Path(path)
    name = str(file)
    text = _read_text(file, name)
    reader = csv.reader(io.StringIO(text, newline=""))
    # Only `\r\n`, `\n` and `\r` end a line: the reader splits on the same three.
    raw_lines = re.split(r"\r\n|\n|\r", text)
    rows: list[tuple[int, list[str], list[int]]] = []
    previous = 0
    for record in reader:
        first = previous + 1
        if reader.line_num != first:
            where = "the header" if not rows else f"row {len(rows)}"
            raise _error("LineBreakInCell", f"a cell of {where} has a line break. A cell must "
                         "be on one line: delete the break.", name, first, 1)
        previous = reader.line_num
        starts = _cell_starts(raw_lines[first - 1])
        rows.append((first, record, starts))
    if not rows:
        raise _error("EmptyTable", "the table is empty. Its first line must have the names of "
                     "the columns.", name, 1, 1)
    while len(rows) > 1 and not any(cell.strip() for cell in rows[-1][1]):
        rows.pop()
    _, head, head_starts = rows[0]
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
    for line, record, starts in rows[1:]:
        if len(record) != len(columns):
            raise _error("RowWidth", f"the row has {len(record)} cells and the header has "
                         f"{len(columns)}. Give each row one cell for each column.", name, line, 1)
        body.append(dict(zip(columns, record, strict=True)))
        lines.append(line)
        all_starts.append(tuple(starts))
    return Table(file, columns, tuple(body), tuple(lines), tuple(all_starts))
