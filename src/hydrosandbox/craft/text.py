"""The text of a craft: the checks that need more than the key table, and the error entries.

The text pass of `load` (design 13) calls, for the top file and for each piece
(`hydrosandbox.craft.place`):

- `file_errors(description, values)`: the key check (`keys.check`), the frames that are their
  own parents, two parts of the vessel with one name, the keys that a later version builds
  (`NotBuiltYet`), `mirror_command` in the top file, and each table: its header
  (`keys.check_table`) and its cells (a number or a formula, a section);
- `value_errors(description, values)`: the values of the whole craft (a loop, a division by
  zero), with `values` from `text_values`.

The caller raises all errors together in one `InvalidCraft`, sorted by file and line. A formula
that reads a point is left to the geometry: a point needs the stations of a part.

The helpers that make error entries and place an error of the core in a file are here too, so
that the geometry and the build use one form.
"""

from __future__ import annotations

import keyword
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

from hydrosandbox.craft.files import Description, KeyPath, Origin, Table, read_table
from hydrosandbox.craft.formula import FormulaError, Values, names_of
from hydrosandbox.craft.keys import NAME, POINT, check, check_table, table_kind
from hydrosandbox.errors import HsError, InvalidCraft

__all__ = ["EDGE", "LIFTING", "NACA", "TWIST", "cell_entry", "cell_value", "entry", "file_errors",
           "formula_entry", "named", "parse_point", "placed", "placed_in_table",
           "section_problem", "text_values", "value_errors"]

EDGE = ("le_x_m", "le_y_m", "le_z_m")
"""The columns of the leading edge of a typed station."""
TWIST = ("twist_deg", "twist_rad")
"""The two columns of the twist. A table has one of them or none (no twist)."""
LIFTING = ("foil", "strut")
"""The kinds of part that have points."""
NACA = re.compile(r"naca:(\d{4})")
_NUMBERS = MappingProxyType({"stations": (*EDGE, "chord_m", *TWIST), "pod": ("x_m", "radius_m")})
"""The number columns of each kind of table that this version builds."""
_POINT = re.compile(f"({NAME})" + POINT.removeprefix(NAME) + r"(?:\.([xyz]))?")
_SHAPE = ("Write <part>.first, .last or .at(eta), then .le, .te or .qc, and for one coordinate "
          ".x, .y or .z, as in rudder.first.le or rudder.at(0.5).te.z.")


# Error entries and places


def named(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    """The map of named things under `key`; `{}` if it is not a map."""
    found = data.get(key)
    return found if isinstance(found, dict) else {}


def entry(description: Description, kind: str, path: KeyPath, message: str) -> dict[str, Any]:
    """The error entry of the key at `path`, for `InvalidCraft`."""
    where = description.origin(path)
    return {"kind": kind, "message": f"{'.'.join(map(str, path))}: {message}",
            "file": where.file, "line": where.line, "column": where.column, "path": list(path)}


def cell_entry(table: Table, row: int, column: str, kind: str, message: str) -> dict[str, Any]:
    """The error entry of a cell of a table, for `InvalidCraft`."""
    where = table.origin(row, column)
    return {"kind": kind, "message": f"row {row}, column `{column}`: {message}",
            "file": where.file, "line": where.line, "column": where.column, "path": [],
            "row": row, "column_name": column}


def formula_entry(table: Table, row: int, column: str, error: FormulaError) -> dict[str, Any]:
    """The error entry of a cell whose formula has an error: kind `Loop` for a loop, else
    `Formula`. A decimal comma gets the advice to write a decimal point."""
    text = table.rows[row - 1][column].strip()
    if re.fullmatch(r"[+-]?\d*,\d+", text):
        message = (f"{text!r} has a decimal comma. Write a decimal point: "
                   f"{text.replace(',', '.')}.")
        return cell_entry(table, row, column, "Formula", message)
    kind = "Loop" if error.chain else "Formula"
    return cell_entry(table, row, column, kind, f"the formula {text!r}: {error.message}")


def placed(error: HsError, origin: Origin, **extra: object) -> HsError:
    """Add the place in the file to an error of the core: `file`, `line`, `column` and `extra`
    in its data, `<file>:<line>: ` at the start of its message. Return the same error."""
    error.data.update({"file": origin.file, "line": origin.line, "column": origin.column,
                       **extra})
    error.message = f"{origin.text()}: {error.message}"
    error.args = (error.message,)
    return error


def placed_in_table(error: HsError, table: Table, row: int, column: str | None) -> HsError:
    """`placed` at a cell of a table: `row`, `column_name` and `path` (`[]`, as a cell entry).
    With `column` None, the place is the start of the row and there is no `column_name`."""
    if column is None:
        where = Origin(str(table.path), table.lines[row - 1], 1)
        return placed(error, where, row=row, path=[])
    return placed(error, table.origin(row, column), row=row, column_name=column, path=[])


def cell_value(table: Table, row: int, column: str, values: Values) -> float:
    """The number of a cell: a number or a formula of the values and the points. A formula with
    an error raises `InvalidCraft` with the place of the cell."""
    text = table.rows[row - 1][column].strip()
    try:
        return values.evaluate(text)
    except FormulaError as error:
        raise InvalidCraft.from_errors([formula_entry(table, row, column, error)]) from None


def section_problem(text: str, folder: Path) -> str | None:
    """What is wrong with the text of a `section` cell, or None. `folder` is the folder of the
    table: a path starts there."""
    text = text.strip()
    if text.startswith("naca:"):
        if NACA.fullmatch(text):
            return None
        return f"{text!r} is not a NACA section. Write naca: and 4 digits, as naca:0012."
    if not text.lower().endswith(".dat"):
        return (f"{text!r} is not a section. Write naca: and 4 digits (naca:0012) or the path "
                "of a .dat file, relative to the folder of the table.")
    if not (folder / text).is_file():
        return (f"the section file {text!r} does not exist (looked for {folder / text}). A "
                "path is relative to the folder of the table. Check the name.")
    return None


def parse_point(name: str) -> tuple[str, str, float | None, str, str | None]:
    """The pieces of a point name: the part, `first`, `last` or `at`, the eta of `at` (else
    None), `le`, `te` or `qc`, and the coordinate (`x`, `y`, `z` or None). Raise `FormulaError`
    for a name that is not a point and for an eta outside 0 to 1."""
    match = _POINT.fullmatch(name.strip())
    if match is None:
        raise FormulaError(name, f"'{name}' is not a point. {_SHAPE}")
    part, place, eta_text, edge, axis = match.groups()
    eta: float | None = None
    if eta_text is not None:
        try:
            eta = float(eta_text)
        except ValueError:
            eta = math.nan
        if not 0.0 <= eta <= 1.0:
            raise FormulaError(name, f"in '{name}', at(...) takes a number from 0 to 1, the "
                               "place along the span.")
    return part, "at" if eta is not None else place, eta, edge, axis


# The text pass


class _Deferred(Exception):
    """Internal: a formula reads a point. The text pass leaves it to the geometry."""


def _defer(name: str) -> float:
    raise _Deferred(name)


def text_values(description: Description) -> Values:
    """The values of a merged description for the text pass. A value that `Values` does not
    take is left out (the key check reports it). A point is left to the geometry."""
    return Values(_usable(named(description.data, "values")), _defer)


def file_errors(description: Description, values: Values, *, piece: bool = False,
                known: Mapping[str, Iterable[str]] | None = None,
                ) -> tuple[dict[str, Table], list[dict[str, Any]]]:
    """The errors of the text of one file of a craft, and the table of each part that has one.

    `description` is the top file or, with `piece`, a piece; `known` gives the names that exist
    outside it (`keys.check`). `values` are the values of the whole craft (`text_values`): the
    cells read them. The values themselves are checked by `value_errors`.
    """
    errors = check(description, piece=piece, known=known)
    errors += _frame_loops(description)
    errors += _same_names(description)
    errors += _not_built_yet(description)
    if not piece:
        errors += _mirror_command(description)
    lifting = tuple(name for name, part in named(description.data, "parts").items()
                    if isinstance(part, dict) and part.get("kind") in LIFTING)
    tables: dict[str, Table] = {}
    for name, (table, kind) in _tables(description, errors).items():
        tables[name] = table
        errors += check_table(table, kind)
        errors += _cell_errors(table, kind, values, lifting)
    return tables, errors


def _usable(values: Mapping[str, Any]) -> dict[str, Any]:
    """The values that `Values` takes (the key check reports the others)."""
    usable: dict[str, Any] = {}
    for name, raw in values.items():
        try:
            Values({name: raw})
        except FormulaError:
            continue
        usable[name] = raw
    return usable


def value_errors(description: Description, values: Values) -> list[dict[str, Any]]:
    """The errors of the values that read no point: a loop, a division by zero. One entry for
    each loop and for each value with an error, at the place of the value in `description`."""
    errors: list[dict[str, Any]] = []
    seen: set[object] = set()
    for name in values.names():
        try:
            values.get(name)
        except _Deferred:
            continue
        except FormulaError as error:
            where = error.name if error.name in values.names() else name
            key = frozenset(error.chain) if error.chain else where
            if key in seen:
                continue
            seen.add(key)
            kind = "Loop" if error.chain else "Formula"
            errors.append(entry(description, kind, ("values", where), error.message))
    return errors


def _frame_loops(description: Description) -> list[dict[str, Any]]:
    """A frame that is its own parent, through other frames or not."""
    frames = named(description.data, "frames")
    errors: list[dict[str, Any]] = []
    seen: set[frozenset[str]] = set()
    for name in frames:
        chain = [name]
        while isinstance(spec := frames.get(chain[-1]), dict) and isinstance(
                parent := spec.get("parent"), str) and parent in frames:
            if parent in chain:
                loop = chain[chain.index(parent):]
                if frozenset(loop) not in seen:
                    seen.add(frozenset(loop))
                    text = " -> ".join([*loop, parent])
                    errors.append(entry(description, "Loop", ("frames", parent, "parent"),
                                        f"the frames are their own parents: {text}. Give one "
                                        "of them another parent, or body."))
                break
            chain.append(parent)
    return errors


def _same_names(description: Description) -> list[dict[str, Any]]:
    """Two parts of the vessel with one name (the rigid body, a servo, a shaft or a part), and a
    name that is a word of Python (a field of the vessel cannot have it)."""
    data = description.data
    owners: dict[str, tuple[str, KeyPath]] = {}
    if isinstance(data.get("body"), dict):
        owners["body"] = ("the rigid body", ("body",))
    errors: list[dict[str, Any]] = []
    for key, word in (("servos", "a servo"), ("shafts", "a shaft"), ("parts", "a part")):
        for name in named(data, key):
            if keyword.iskeyword(name):
                errors.append(entry(description, "ReservedName", (key, name),
                                    f"the name `{name}` is a word of Python: the vessel cannot "
                                    "have a part with this name. Choose another name."))
            elif name in owners:
                first, where = owners[name]
                at = description.origin(where).text()
                errors.append(entry(
                    description, "DuplicateName", (key, name),
                    f"the name `{name}` is the name of {first} ({at}) and of {word}. The "
                    "vessel names each servo, shaft and part by its name: give each one its "
                    "own name."))
            else:
                owners[name] = (word, (key, name))
    return errors


def _not_built_yet(description: Description) -> list[dict[str, Any]]:
    """The keys that a later version of the loader builds."""
    data = description.data
    errors: list[dict[str, Any]] = []
    for name, part in named(data, "parts").items():
        if not isinstance(part, dict):
            continue
        if "from" in part:
            errors.append(entry(description, "NotBuiltYet", ("parts", name, "from"),
                                "`from` (stations from a source file) is not built yet. Give "
                                "the stations in a table: `stations: <file>.csv`."))
        if "curve" in part:
            errors.append(entry(description, "NotBuiltYet", ("parts", name, "curve"),
                                "`curve` (the open-water curve of a propeller) is not built "
                                "yet. Delete it for now: the propeller has no thrust curve."))
    return errors


def _mirror_command(description: Description) -> list[dict[str, Any]]:
    """`mirror_command` in the top file: it has an effect only in a mirrored piece."""
    errors: list[dict[str, Any]] = []
    for name, frame in named(description.data, "frames").items():
        joint = frame.get("joint") if isinstance(frame, dict) else None
        if isinstance(joint, dict) and "mirror_command" in joint:
            errors.append(entry(description, "UnknownKey",
                                ("frames", name, "joint", "mirror_command"),
                                "`mirror_command` is for a joint of a mirrored piece (a piece "
                                "that the top file places with `mirror: true`): it sets the "
                                "axis of the reflected copy. The top file has no reflected copy. "
                                "Delete it."))
    return errors


def _tables(description: Description,
            errors: list[dict[str, Any]]) -> dict[str, tuple[Table, str]]:
    """The table of each part that has one, and its kind. A table that cannot be read adds its
    errors to `errors`."""
    data = description.data
    found: dict[str, tuple[Table, str]] = {}
    for name, part in named(data, "parts").items():
        if not isinstance(part, dict) or "from" in part or not isinstance(
                part.get("stations"), str):
            continue
        kind = table_kind(part, named(data, "sources"))
        if kind is None or kind not in _NUMBERS:
            continue
        path = description.folder_of(("parts", name, "stations")) / part["stations"]
        try:
            found[name] = (read_table(path), kind)
        except InvalidCraft as problem:
            listed = problem.data["errors"]
            assert isinstance(listed, list)
            errors += listed
    return found


def _cell_errors(table: Table, kind: str, values: Values,
                 lifting: tuple[str, ...]) -> list[dict[str, Any]]:
    """The errors of the cells of a table: a cell that is not a number or a formula, a name that
    no value has, a section that is not `naca:<4 digits>` or a `.dat` file."""
    errors: list[dict[str, Any]] = []
    columns = [c for c in _NUMBERS[kind] if c in table.columns]
    for row in range(1, len(table.rows) + 1):
        for column in columns:
            text = table.rows[row - 1][column].strip()
            if text:
                errors += _cell_formula(table, row, column, values, lifting)
            elif column in TWIST:  # the key check reports the empty cells of other columns
                errors.append(cell_entry(table, row, column, "MissingKey",
                                         "the cell is empty. Write the twist, 0 for none."))
        if kind == "stations" and "section" in table.columns:
            text = table.rows[row - 1]["section"]
            problem = section_problem(text, table.path.parent) if text.strip() else None
            if problem is not None:
                errors.append(cell_entry(table, row, "section", "Section", problem))
    return errors


def _cell_formula(table: Table, row: int, column: str, values: Values,
                  lifting: tuple[str, ...]) -> list[dict[str, Any]]:
    text = table.rows[row - 1][column].strip()
    try:
        names = names_of(text)
    except FormulaError as error:
        return [formula_entry(table, row, column, error)]
    for name in sorted(names):
        if "." in name:
            try:
                part = parse_point(name)[0]
            except FormulaError as error:
                return [cell_entry(table, row, column, "Formula", error.message)]
            if part not in lifting:
                return [cell_entry(table, row, column, "UnknownName", f"no foil or strut has "
                                   f"the name `{part}` (in {text!r}).")]
        elif name not in values.names():
            return [cell_entry(table, row, column, "UnknownName",
                               f"no value has the name `{name}` (in {text!r}).")]
    try:
        values.evaluate(text)
    except _Deferred:
        pass
    except FormulaError as error:
        if error.name not in values.names():  # an error of a value is reported at the value
            return [formula_entry(table, row, column, error)]
    return []
