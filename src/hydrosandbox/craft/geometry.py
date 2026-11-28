"""Geometry of a lifting part of a craft file: typed stations, the upper side, the points.

- `sections_of_table`: one `Section` for each row of a table of typed stations, in the order of
  the rows (design 10). A number cell is a number or a formula. The `section` cell is
  `naca:<4 digits>` or the path of a `.dat` file, relative to the folder of the table.
- `symmetric`: the stations of a symmetric foil. The rows give `y >= 0` from the centre plane
  outward; the reflected stations come first, in the reverse order, so that the foil runs from
  port to starboard. A first row at `y = 0` is one station.
- `upper_side`: the side that the order of the rows gives: the largest component of the mean
  `c x m` of the stations (the rule of the core, `hydrosandbox.definition.parts`).
- `point`: `<part>.first`, `.last` or `.at(eta)`, then `.le`, `.te` or `.qc`, and for one
  coordinate `.x`, `.y` or `.z` (design 11).

No function here reads a YAML file: each one works on data, so that the placed pieces and the
mirror can call them on reflected sections. An error of the core keeps its class; `placed` adds
the place in the file to its data and to the start of its message.
"""

from __future__ import annotations

import difflib
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.craft.files import Origin, Table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.keys import NAME, POINT
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, Section, Strut
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry
from hydrosandbox.mesh.plan import station_eta
from hydrosandbox.mesh.stations import station_frames

__all__ = ["cell_entry", "cell_value", "formula_entry", "parse_point", "placed", "point",
           "section_problem", "sections_of_table", "symmetric", "upper_side"]

EDGE = ("le_x_m", "le_y_m", "le_z_m")
"""The columns of the leading edge of a typed station."""
TWIST = ("twist_deg", "twist_rad")
"""The two columns of the twist. A table has one of them or none (no twist)."""
NACA = re.compile(r"naca:(\d{4})")
_POINT = re.compile(f"({NAME})" + POINT.removeprefix(NAME) + r"(?:\.([xyz]))?")
_FRACTION = MappingProxyType({"le": 0.0, "qc": 0.25, "te": 1.0})
_SHAPE = ("Write <part>.first, .last or .at(eta), then .le, .te or .qc, and for one coordinate "
          ".x, .y or .z, as in rudder.first.le or rudder.at(0.5).te.z.")


# Errors with a place


def placed(error: HsError, origin: Origin, **extra: object) -> HsError:
    """Add the place in the file to an error of the core: `file`, `line`, `column` and `extra`
    in its data, `<file>:<line>: ` at the start of its message. Return the same error."""
    error.data.update({"file": origin.file, "line": origin.line, "column": origin.column,
                       **extra})
    error.message = f"{origin.text()}: {error.message}"
    error.args = (error.message,)
    return error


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


def cell_value(table: Table, row: int, column: str, values: Values) -> float:
    """The number of a cell: a number or a formula of the values and the points. A formula with
    an error raises `InvalidCraft` with the place of the cell."""
    text = table.rows[row - 1][column].strip()
    try:
        return values.evaluate(text)
    except FormulaError as error:
        raise InvalidCraft.from_errors([formula_entry(table, row, column, error)]) from None


# Stations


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


def _airfoil(table: Table, row: int, folder: Path, airfoils: dict[str, Airfoil]) -> Airfoil:
    """The airfoil of the `section` cell of a row. One object for each section of a craft."""
    text = table.rows[row - 1]["section"].strip()
    problem = section_problem(text, folder)
    if problem is not None:
        raise InvalidCraft.from_errors([cell_entry(table, row, "section", "Section", problem)])
    naca = NACA.fullmatch(text)
    key = text if naca else str((folder / text).resolve())
    if key not in airfoils:
        try:
            airfoils[key] = Airfoil.naca4(naca[1]) if naca else Airfoil.from_dat(folder / text)
        except HsError as error:
            raise placed(error, table.origin(row, "section"), row=row,
                         column_name="section") from None
    return airfoils[key]


def _section_column(table: Table, error: HsError) -> str:
    """The column of a table that a refused field of a `Section` comes from."""
    field = error.data.get("field")
    twist = next((name for name in TWIST if name in table.columns), table.columns[0])
    return {"le_m": "le_x_m", "chord_m": "chord_m", "twist_rad": twist}.get(
        str(field), table.columns[0])


def sections_of_table(table: Table, values: Values, folder: Path, *,
                      airfoils: dict[str, Airfoil] | None = None) -> tuple[Section, ...]:
    """One `Section` for each row of a table of typed stations, in the order of the rows.

    `folder` is the folder of the table: the path of a `.dat` file starts there. `airfoils`
    keeps one `Airfoil` for each section text (a `.dat` file by its full path), so that the
    rows of a craft that name one section share one object. A row with no twist column has no
    twist. A section has `declared_at` = `<table>:<line of the row>`. A formula error raises
    `InvalidCraft`; a value that the core refuses raises the error of the core, placed at the
    cell (`row` and `column_name` in its data).
    """
    known = {} if airfoils is None else airfoils
    twist = next((name for name in TWIST if name in table.columns), None)
    sections: list[Section] = []
    for row in range(1, len(table.rows) + 1):
        x, y, z = (cell_value(table, row, column, values) for column in EDGE)
        chord = cell_value(table, row, "chord_m", values)
        angle = 0.0 if twist is None else cell_value(table, row, twist, values)
        angle = math.radians(angle) if twist == "twist_deg" else angle
        airfoil = _airfoil(table, row, folder, known)
        try:
            section = Section((x, y, z), chord, airfoil, angle,
                              declared_at=f"{table.path}:{table.lines[row - 1]}")
        except HsError as error:
            column = _section_column(table, error)
            raise placed(error, table.origin(row, column), row=row,
                         column_name=column) from None
        sections.append(section)
    return tuple(sections)


def symmetric(sections: Sequence[Section]) -> tuple[Section, ...]:
    """The stations of a whole symmetric foil from the stations of its starboard half.

    The rows as written give `y >= 0`, from the centre plane outward. The reflected stations
    (`y -> -y`, the same chord, twist and airfoil) come first, in the reverse order. A first row
    at `y = 0` is the centre station, one time. A row with `y < 0`, or a row that does not go
    outward, raises `InvalidGeometry` with `row` (from 1) in its data.
    """
    previous = -math.inf
    for row, section in enumerate(sections, start=1):
        y = section.le_m[1]
        if y < 0.0:
            raise InvalidGeometry(
                f"row {row}: le_y_m is {y:g}. A symmetric foil gives its stations with y >= 0, "
                "from the centre plane outward; the loader makes the port half. Delete the rows "
                "with y < 0.", data={"kind": "Symmetric", "row": row})
        if not y > previous:
            raise InvalidGeometry(
                f"row {row}: le_y_m is {y:g}, and the row before has {previous:g}. The rows of "
                "a symmetric foil go outward, from the centre plane to the tip: give each row "
                "a larger y than the row before.", data={"kind": "Symmetric", "row": row})
        previous = y
    outer = sections[1:] if sections and sections[0].le_m[1] == 0.0 else sections
    reflected = tuple(
        Section((s.le_m[0], -s.le_m[1], s.le_m[2]), s.chord_m, s.airfoil, s.twist_rad,
                declared_at=s.declared_at)
        for s in reversed(outer))
    return (*reflected, *sections)


def upper_side(sections: Sequence[Section]) -> str:
    """The upper side that the order of the sections gives: `up`, `down`, `port` or
    `starboard`. It is the direction of the largest component, y or z, of the mean of `c x m`
    over the stations (up is -z, starboard is +y). Two sections or more."""
    rows = Strut("rows", tuple(sections), declared_at=sections[0].declared_at)
    mean = station_frames(rows).u().mean(axis=0)
    if abs(mean[1]) >= abs(mean[2]):
        return "starboard" if mean[1] > 0.0 else "port"
    return "down" if mean[2] > 0.0 else "up"


# Points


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


def point(parts: Mapping[str, Foil | Strut], name: str) -> NDArray[np.float64]:
    """A point of a lifting part, in body axes at zero joint angles: the 3 coordinates, or one
    coordinate (a 0-d array) when the name ends with `.x`, `.y` or `.z`.

    `first` and `last` are the first and the last section of the part; `at(eta)` is between
    them, with `eta` the fraction of the length along the leading edges (the `eta` of a flap,
    `hydrosandbox.mesh.plan.station_eta`); between two sections each point is on the straight
    line that joins the two points of the sections. `le` is the leading edge, `te` the leading
    edge plus the chord along the twisted chord direction (`StationFrames.c`), `qc` the point at a
    quarter of the chord. Raise `FormulaError` for a wrong name or a part that is not in
    `parts`.
    """
    part_name, place, eta, edge, axis = parse_point(name)
    if part_name not in parts:
        close = difflib.get_close_matches(part_name, list(parts), n=1)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        raise FormulaError(name, f"'{name}': no foil or strut has the name '{part_name}'.{hint}")
    part = parts[part_name]
    frames = station_frames(part)
    stations = frames.edge + _FRACTION[edge] * frames.chord_m[:, None] * frames.c()
    if place == "first":
        found = stations[0]
    elif place == "last":
        found = stations[-1]
    else:
        assert eta is not None
        found = _between(station_eta(part), stations, eta)
    return np.array(found if axis is None else found["xyz".index(axis)])


def _between(eta_of: NDArray[np.float64], stations: NDArray[np.float64],
             eta: float) -> NDArray[np.float64]:
    """The point at `eta` on the straight line between the two stations around it."""
    segment = int(np.clip(np.searchsorted(eta_of, eta, side="right") - 1, 0, eta_of.size - 2))
    t = (eta - eta_of[segment]) / (eta_of[segment + 1] - eta_of[segment])
    return (1.0 - t) * stations[segment] + t * stations[segment + 1]
