"""The text of a craft: the checks that need more than the key table, and the error entries.

The text pass of `read` and `load` (design 13) calls, for the top file and for each piece
(`hydrosandbox.craft.place`):

- `file_errors(description, values)`: the key check (`keys.check`), the frames that are their
  own parents, two parts of the vessel with one name, `mirror_command` in the top file, a
  source file that does not exist (the text pass does not open a STEP file), the file of a
  reference that does not exist (it is not opened) and a part of its `match` that is not a foil,
  a strut or a pod, a table or a curve file that does not exist, and each table: its header
  (`keys.check_table`) and its cells (a number or a formula, a section; for a table of a `.foil`
  source, an element of the file and a `t` from 0 to 1: the text pass reads the `.foil` file).
  In a piece, a formula that reads a value that reads a point is refused (`point_values`,
  ruling V22);
- `value_errors(description, values)`: the values of the whole craft (a loop, a division by
  zero), with `values` from `text_values`.

The caller keeps all errors together, sorted by file and line (`PlacedCraft.errors`). A formula
that reads a point is left to the geometry: a point needs the stations of a part.

The helpers that make error entries and place an error of the core in a file are here too, so
that the geometry and the build use one form.
"""

from __future__ import annotations

import difflib
import keyword
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np

from hydrosandbox.craft.files import Description, KeyPath, Origin, Reader, Table
from hydrosandbox.craft.formula import FormulaError, Values, names_of
from hydrosandbox.craft.keys import (
    GOMBOC,
    NAME,
    POINT,
    REFERENCE,
    STEP,
    check,
    check_table,
    point_value_message,
    table_kind,
)
from hydrosandbox.errors import HsError, InvalidCraft
from hydrosandbox.importers.gomboc import GombocFoil

__all__ = ["EDGE", "LIFTING", "NACA", "NUMBERS", "TWIST", "Deferred", "cell_entry", "cell_value",
           "core_message", "element_names", "entry", "file_errors", "formula_entry", "named",
           "parse_point", "placed", "placed_in_table", "point_values", "section_problem",
           "source_foil", "stations_command", "text_values", "value_errors"]

EDGE = ("le_x_m", "le_y_m", "le_z_m")
"""The columns of the leading edge of a typed station."""
TWIST = ("twist_deg", "twist_rad")
"""The two columns of the twist. A table has one of them or none (no twist)."""
LIFTING = ("foil", "strut")
"""The kinds of part that have points."""
NACA = re.compile(r"naca:(\d{4})")
NUMBERS = MappingProxyType({
    "stations": (*EDGE, "chord_m", *TWIST),
    "stations_gomboc": ("t", "at_y_m", "at_z_m", "chord_m", *TWIST),
    "stations_cad": ("station_m",),
    "pod": ("x_m", "radius_m"),
    "curve": ("J", "KT", "KQ", "10KQ"),
})
"""The number columns of each kind of table that this version builds."""
_SECTIONS = ("stations", "stations_gomboc")
"""The kinds of table with a `section` column."""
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


def core_message(error: HsError) -> str:
    """The message of an error of the core with no `, declared at <site>` at its end. The core
    adds the site of its caller (`data["site"]`); the loader gives the place in the file."""
    site = error.data.get("site")
    tail = f", declared at {site}"
    if isinstance(site, str) and error.message.endswith(tail):
        return error.message.removesuffix(tail)
    return error.message


def placed(error: HsError, origin: Origin, **extra: object) -> HsError:
    """Add the place in the file to an error of the core: `file`, `line`, `column` and `extra`
    in its data, `<file>:<line>: ` at the start of its message (`core_message`: the site of the
    core is cut). Return the same error."""
    error.data.update({"file": origin.file, "line": origin.line, "column": origin.column,
                       **extra})
    error.message = f"{origin.text()}: {core_message(error)}"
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


class Deferred(Exception):
    """A formula of `text_values` reads a point. The text pass leaves it to the geometry."""


def _defer(name: str) -> float:
    raise Deferred(name)


def text_values(description: Description) -> Values:
    """The values of a merged description for the text pass. A value that `Values` does not
    take is left out (the key check reports it). A point is left to the geometry."""
    return Values(_usable(named(description.data, "values")), _defer)


def file_errors(description: Description, values: Values, reader: Reader, *,
                piece: bool = False, known: Mapping[str, Iterable[str]] | None = None,
                lifting: Iterable[str] = (), shapes: Iterable[str] = (),
                point_values: Mapping[str, tuple[str, ...]] | None = None,
                ) -> tuple[dict[str, Table], list[dict[str, Any]]]:
    """The errors of the text of one file of a craft, and the table of each part that has one
    (read with `reader`).

    `description` is the top file or, with `piece`, a piece; `known` gives the names that exist
    outside it (`keys.check`). `values` are the values of the whole craft (`text_values`): the
    cells read them. The values themselves are checked by `value_errors`. `lifting` gives the
    final names of the foils and struts outside the file whose points a cell can read (the top
    file reads the parts of the pieces). `shapes` gives the final names of the foils, struts
    and pods outside the file: the `match` of a reference of the top file can name them.
    `point_values` gives the values that read a point (`point_values`); a formula of a piece that
    reads one of them is `PointValueInPiece`.
    """
    reads_points = point_values or {}
    errors = check(description, piece=piece, known=known, point_values=reads_points)
    errors += _frame_loops(description)
    errors += _same_names(description)
    errors += _source_files(description)
    if not piece:
        errors += _mirror_command(description)
        errors += _references(description, known or {}, shapes)
    points = (*(name for name, part in named(description.data, "parts").items()
                if isinstance(part, dict) and part.get("kind") in LIFTING), *lifting)
    tables: dict[str, Table] = {}
    elements: dict[str, GombocFoil | None] = {}
    for name, (table, kind) in _tables(description, errors, elements, reader).items():
        tables[name] = table
        errors += check_table(table, kind)
        errors += _cell_errors(table, kind, values, points, reads_points)
        if kind == "stations_gomboc" and "element" in table.columns:
            foil = source_foil(description, name, elements, errors, reader)
            errors += _element_errors(table, foil) if foil is not None else []
    return tables, errors


def point_values(values: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    """The values that read a point, directly or through other values (ruling V22), each with
    the chain to the first point that it reads: `{"z_foot_m": ("z_r_m",
    "rudder_stbd.last.le.z")}` for `z_foot_m: z_r_m + 0` and `z_r_m: rudder_stbd.last.le.z`. A
    value that does not parse, and a loop, are left to the other checks."""
    found: dict[str, tuple[str, ...] | None] = {}

    def chain(name: str, path: tuple[str, ...]) -> tuple[str, ...] | None:
        if name in found:
            return found[name]
        raw = values.get(name)
        if name in path or not isinstance(raw, str):
            return None
        try:
            reads = sorted(names_of(raw))
        except FormulaError:
            return None
        result = next(((each,) for each in reads if "." in each), None)
        for each in reads if result is None else ():
            below = chain(each, (*path, name)) if each in values else None
            if below is not None:
                result = (each, *below)
                break
        found[name] = result
        return result

    return {name: link for name in values if (link := chain(name, ())) is not None}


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
        except Deferred:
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


def _source_files(description: Description) -> list[dict[str, Any]]:
    """The file of each source (a `.foil` or a STEP file) that does not exist, also when no part
    uses the source: a typo in a path shows before the part is added. The text pass does not
    open a STEP file."""
    errors: list[dict[str, Any]] = []
    for name, spec in named(description.data, "sources").items():
        given = spec.get("file") if isinstance(spec, dict) else None
        if not isinstance(given, str) or not given.lower().endswith((*STEP, *GOMBOC)):
            continue  # the key check reports it
        path = ("sources", name, "file")
        if not (description.folder_of(path) / given).is_file():
            errors.append(_source_not_found(description, path, given))
    return errors


def _source_not_found(description: Description, path: KeyPath, given: str,
                      what: str = "source file") -> dict[str, Any]:
    """The entry `SourceNotFound` of the file `given` at `path` (a source file, or `what`)."""
    file = description.folder_of(path) / given
    return entry(description, "SourceNotFound", path, f"the {what} {given!r} does not exist "
                 f"(looked for {file}). A path is relative to the folder of the file that names "
                 "it. Check the name.")


def _references(description: Description, known: Mapping[str, Iterable[str]],
                shapes: Iterable[str]) -> list[dict[str, Any]]:
    """The file of each reference that does not exist (the text pass does not open it), and a
    part of a `match` that is not a foil, a strut or a pod. `known` gives the final names of the
    parts of the pieces, `shapes` those of their foils, struts and pods. A name that no part has
    is left to the key check."""
    parts = named(description.data, "parts")
    every = set(parts) | set(known.get("parts", ()))
    measured = {name for name, part in parts.items()
                if isinstance(part, dict) and part.get("kind") in (*LIFTING, "pod")}
    measured |= set(shapes)
    errors: list[dict[str, Any]] = []
    for name, spec in named(description.data, "references").items():
        if not isinstance(spec, dict):
            continue  # the key check reports it
        given = spec.get("file")
        path = ("references", name, "file")
        if isinstance(given, str) and given.lower().endswith(REFERENCE) and not (
                description.folder_of(path) / given).is_file():
            errors.append(_source_not_found(description, path, given, "reference file"))
        for part in named(spec, "match"):
            if part in every and part not in measured:
                kind = parts[part].get("kind") if isinstance(parts.get(part), dict) else None
                what = f"a {kind}" if isinstance(kind, str) else "not a foil, a strut or a pod"
                close = difflib.get_close_matches(part, sorted(measured), n=1)
                hint = f" Did you mean `{close[0]}`?" if close else ""
                found = entry(description, "WrongKind", ("references", name, "match", part),
                              f"the part `{part}` is {what}: a reference measures a foil, a "
                              f"strut or a pod. Delete the entry.{hint}")
                if close:
                    found["nearest"] = close[0]
                errors.append(found)
    return errors


def _mirror_command(description: Description) -> list[dict[str, Any]]:
    """`mirror_command` in the top file: it has an effect only in a mirrored piece."""
    errors: list[dict[str, Any]] = []
    for name, frame in named(description.data, "frames").items():
        joint = frame.get("joint") if isinstance(frame, dict) else None
        if isinstance(joint, dict) and "mirror_command" in joint:
            errors.append(entry(description, "TopFileKey",
                                ("frames", name, "joint", "mirror_command"),
                                "`mirror_command` is for a joint of a mirrored piece (a piece "
                                "that the top file places with `mirror: true`): it sets the "
                                "axis of the reflected copy. The top file has no reflected copy. "
                                "Delete it."))
    return errors


def _tables(description: Description, errors: list[dict[str, Any]],
            elements: dict[str, GombocFoil | None],
            reader: Reader) -> dict[str, tuple[Table, str]]:
    """The table of each part that has one, and its kind: the stations of a foil, a strut or a
    pod, the curve of a propeller. A table that cannot be read adds its errors to `errors`. A
    missing table is `TableNotFound` at the key that names it; for a part from a `.foil` source
    the message has the `hs stations` command that writes it (`stations_command`). `elements`
    keeps each `.foil` file read."""
    data = description.data
    found: dict[str, tuple[Table, str]] = {}
    for name, part in named(data, "parts").items():
        if not isinstance(part, dict):
            continue
        if part.get("kind") == "propeller" and isinstance(part.get("curve"), str):
            key, kind = "curve", "curve"
        elif isinstance(part.get("stations"), str):
            key, kind = "stations", table_kind(part, named(data, "sources"))
        else:
            continue
        if kind is None or kind not in NUMBERS:
            continue
        here = ("parts", name, key)
        folder = description.folder_of(here)
        path = folder / part[key]
        if not reader.exists(path):
            what = "curve file" if kind == "curve" else "table"
            message = (f"the {what} {part[key]!r} does not exist (looked for it in {folder}). A "
                       "path is relative to the folder of the file that names it.")
            if kind == "stations_gomboc":
                foil = source_foil(description, name, elements, errors, reader)
                message += (f" {stations_command(name, foil)} writes a first table there (for a "
                            "part of a mirrored piece, give the name with _stbd or _port).")
            else:
                message += " Check the name."
            errors.append(entry(description, "TableNotFound", here, message))
            continue
        try:
            found[name] = (reader.table(path), kind)
        except InvalidCraft as problem:
            listed = problem.data["errors"]
            assert isinstance(listed, list)
            errors += listed
    return found


def _cell_errors(table: Table, kind: str, values: Values, lifting: tuple[str, ...],
                 reads_points: Mapping[str, tuple[str, ...]]) -> list[dict[str, Any]]:
    """The errors of the cells of a table: a cell that is not a number or a formula, a name that
    no value has, a value of `reads_points` (`point_values`), a section that is not
    `naca:<4 digits>` or a `.dat` file."""
    errors: list[dict[str, Any]] = []
    columns = [c for c in NUMBERS[kind] if c in table.columns]
    for row in range(1, len(table.rows) + 1):
        for column in columns:
            text = table.rows[row - 1][column].strip()
            if text:
                errors += _cell_formula(table, row, column, values, lifting, reads_points)
                if column == "t":
                    errors += _place_errors(table, row, values)
            elif column in TWIST and kind == "stations":  # the key check reports the empty
                errors.append(cell_entry(table, row, column, "MissingKey",  # required cells
                                         "the cell is empty. Write the twist, 0 for none."))
        if kind in _SECTIONS and "section" in table.columns:
            text = table.rows[row - 1]["section"]
            problem = section_problem(text, table.path.parent) if text.strip() else None
            if problem is not None:
                errors.append(cell_entry(table, row, "section", "Section", problem))
    return errors


def _cell_formula(table: Table, row: int, column: str, values: Values, lifting: tuple[str, ...],
                  reads_points: Mapping[str, tuple[str, ...]]) -> list[dict[str, Any]]:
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
        elif name in reads_points:
            return [cell_entry(table, row, column, "PointValueInPiece",
                               point_value_message(name, reads_points[name]))]
    try:
        values.evaluate(text)
    except Deferred:
        pass
    except FormulaError as error:
        if error.name not in values.names():  # an error of a value is reported at the value
            return [formula_entry(table, row, column, error)]
    return []


def _place_errors(table: Table, row: int, values: Values) -> list[dict[str, Any]]:
    """A `t` cell outside 0 to 1. A formula that reads a point is left to the geometry."""
    try:
        value = values.evaluate(table.rows[row - 1]["t"].strip())
    except (Deferred, FormulaError):
        return []
    if 0.0 <= value <= 1.0:
        return []
    return [cell_entry(table, row, "t", "OutOfRange", f"t = {value:g} is outside 0 to 1. t is "
                       "the place along the laws of the element: 0 at its first end, 1 at its "
                       "last.")]


def element_names(foil: GombocFoil) -> str:
    """The names of the elements of a `.foil` file, each reflection with the element that it
    mirrors: `AftStrut, AftElevatorStbd, AftElevatorPort (the mirror of AftElevatorStbd)`."""
    mirrors = {e.reflected_name: e.name for e in foil.elements if e.reflected_name is not None}
    return ", ".join(f"{name} (the mirror of {mirrors[name]})" if name in mirrors else name
                     for name in foil.names())


def stations_command(part: str, foil: GombocFoil | None) -> str:
    """The `hs stations` command that writes the first table of `part`, in backquotes. A file
    with more than one element needs `--elements`: the command has a pattern and the names."""
    command = f"`hs stations <top file> {part} --count 7 --spacing cosine"
    if foil is None or len(foil.elements) == 1:
        return command + "`"
    return (command + " --elements <name>,<name>` (the elements of the part in the order of "
            f"the span; the source file has {element_names(foil)})")


def source_foil(description: Description, part: str, read: dict[str, GombocFoil | None],
                errors: list[dict[str, Any]], reader: Reader) -> GombocFoil | None:
    """The `.foil` file of the source of a part (`read` keeps it for each source; `reader`
    reads each file of a load one time), or None when the file cannot be read: its error goes
    to `errors` one time."""
    source = description.data["parts"][part]["from"]["source"]
    if source not in read:
        path = ("sources", source, "file")
        given = description.data["sources"][source]["file"]
        file = description.folder_of(path) / given
        read[source] = None
        if not file.is_file():
            errors.append(_source_not_found(description, path, given))
        else:
            try:
                read[source] = reader.foil(file)
            except HsError as error:
                errors.append(entry(description, "Source", path, f"the source file {given!r} "
                                    f"cannot be read: {core_message(error)}"))
    return read[source]


def _element_errors(table: Table, foil: GombocFoil) -> list[dict[str, Any]]:
    """An `element` cell that is not a name of the file, with the nearest name; the first row
    that names an element with a twist law (the cut of this version takes none)."""
    names = list(foil.names())
    errors: list[dict[str, Any]] = []
    twisted: set[str] = set()
    for row in range(1, len(table.rows) + 1):
        text = table.rows[row - 1]["element"].strip()
        found = foil.find(text) if text else None
        if found is not None:
            element = found[0]
            if np.any(element.twist.control != 0.0) and element.name not in twisted:
                twisted.add(element.name)
                errors.append(cell_entry(
                    table, row, "element", "TwistLaw", f"the element `{text}` has a twist law "
                    "(its Twist is not 0 along its span). The cut of this version takes "
                    "elements with no twist law. Make the twist law 0 in the source file and "
                    "give the twist in a `twist_deg` column of this table, or as "
                    "`incidence_deg` of `from` for one turn of the whole part."))
            continue
        if not text:
            continue
        close = difflib.get_close_matches(text, names, n=1)
        hint = f" Did you mean `{close[0]}`?" if close else ""
        found = cell_entry(table, row, "element", "UnknownName", f"the source file has no "
                           f"element `{text}`. Its elements are {', '.join(names)}.{hint}")
        if close:
            found["nearest"] = close[0]
        errors.append(found)
    return errors

