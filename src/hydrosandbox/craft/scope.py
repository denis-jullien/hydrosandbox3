"""One file of a craft in the geometry pass: the top file or a piece.

`FileScope` reads the numbers, the positions and the points of one file in the axes of that
file: body axes for the top file, the axes of the piece for a piece (design 12). It makes the
lifting parts of the file (`LiftingParts`, each one when a point asks for it) in the same axes.
`hydrosandbox.craft.build` moves the things of each copy of a piece to body axes.

A position is three numbers, a point (`rudder.first.le`), or `{in: <axes>, at_m: [x, y, z]}` in
the axes of a source (`hs.cad.AxesMap`, unit m; `in: body` is the axes of the file). An error
of the core keeps its class and gets the place in the file; a formula error or a loop of points
raises `InvalidCraft` with its place.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.cad.session import AxesMap
from hydrosandbox.craft.files import Description, KeyPath, Table
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.geometry import Rows, point, sections_of_table, symmetric, upper_side
from hydrosandbox.craft.text import LIFTING, entry, named, parse_point, placed, placed_in_table
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, Strut
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry

__all__ = ["FileScope", "LiftingParts"]

Vec3 = tuple[float, float, float]


class LiftingParts(Mapping[str, Rows]):
    """The lifting parts (as built, with their rows as written), each one made when it is
    asked for. A part that asks for a point of itself, through its cells and the values, is a
    loop."""

    def __init__(self, names: tuple[str, ...], make: Callable[[str], Rows]) -> None:
        self._names = names
        self._make = make
        self._made: dict[str, Rows] = {}
        self._making: list[str] = []

    def __getitem__(self, name: str) -> Rows:
        if name not in self._names:
            raise KeyError(name)
        if name in self._made:
            return self._made[name]
        if name in self._making:
            chain = (*self._making[self._making.index(name):], name)
            if len(chain) == 2:
                message = (f"the part `{name}` is placed by a point of itself: a point needs "
                           "the stations of the part. Give the position with numbers or values.")
            else:
                message = (f"the parts are placed by points of each other: "
                           f"{' -> '.join(chain)}. Give one of them with numbers or values.")
            raise FormulaError(name, message, chain)
        self._making.append(name)
        try:
            self._made[name] = self._make(name)
        finally:
            self._making.pop()
        return self._made[name]

    def __contains__(self, name: object) -> bool:
        return name in self._names

    def __iter__(self) -> Iterator[str]:
        return iter(self._names)

    def __len__(self) -> int:
        return len(self._names)


class FileScope:
    """One file of the craft in the geometry pass: the top file or a piece (the copies of a
    piece share it). Its numbers, positions and points are in the axes of the file. `others`
    answers a point of a part of another file (the top file names the parts of the pieces by
    their final names), or None."""

    def __init__(self, description: Description, tables: Mapping[str, Table], values: Values,
                 airfoils: dict[str, Airfoil],
                 others: Callable[[str], NDArray[np.float64] | None] | None = None) -> None:
        self.description = description
        self.data = description.data
        self.tables = tables
        self.parts = named(self.data, "parts")
        self.airfoils = airfoils
        self.axes: dict[str, AxesMap] = {}
        self.others = others
        self.values = values.view(self.lookup)
        self.lifting = LiftingParts(tuple(n for n, p in self.parts.items() if p["kind"] in LIFTING),
                              self._rows)

    # Places and numbers

    def site(self, path: KeyPath) -> str:
        return self.description.origin(path).text()

    @contextmanager
    def at(self, path: KeyPath) -> Iterator[None]:
        """An error of the core in the block gets the place of the key at `path`."""
        try:
            yield
        except HsError as error:
            if not isinstance(error, InvalidCraft) and "file" not in error.data:
                placed(error, self.description.origin(path), path=list(path))
            raise

    def error(self, kind: str, path: KeyPath, message: str) -> InvalidCraft:
        return InvalidCraft.from_errors([entry(self.description, kind, path, message)])

    def _formula_error(self, path: KeyPath, error: FormulaError) -> InvalidCraft:
        return self.error("Loop" if error.chain else "Formula", path, error.message)

    def number(self, raw: str | float, path: KeyPath) -> float:
        try:
            return self.values.evaluate(raw)
        except FormulaError as error:
            raise self._formula_error(path, error) from None

    def numbers(self, raw: list[Any], path: KeyPath) -> tuple[float, ...]:
        return tuple(self.number(item, (*path, k)) for k, item in enumerate(raw))

    def vec3(self, raw: list[Any], path: KeyPath) -> Vec3:
        x, y, z = self.numbers(raw, path)
        return (x, y, z)

    def angles(self, spec: Mapping[str, Any], stem: str, path: KeyPath) -> tuple[float, ...]:
        if f"{stem}_rad" in spec:
            return self.numbers(spec[f"{stem}_rad"], (*path, f"{stem}_rad"))
        degrees = self.numbers(spec[f"{stem}_deg"], (*path, f"{stem}_deg"))
        return tuple(math.radians(value) for value in degrees)

    def position(self, raw: object, path: KeyPath) -> Vec3:
        """Three numbers, a point of a part, or `{in: <axes>, at_m: [...]}`, in the axes of the
        file."""
        if isinstance(raw, str):
            try:
                x, y, z = (float(v) for v in self.point(raw))
            except FormulaError as error:
                raise self._formula_error(path, error) from None
            return (x, y, z)
        if isinstance(raw, dict):
            at = self.vec3(raw["at_m"], (*path, "at_m"))
            if raw["in"] == "body":
                return at
            x, y, z = (float(v) for v in self.axes_map(raw["in"]).to_body(at, unit="m"))
            return (x, y, z)
        assert isinstance(raw, list)
        return self.vec3(raw, path)

    def axes_map(self, name: str) -> AxesMap:
        if name not in self.axes:
            spec, path = self.data["axes"][name], ("axes", name)
            origin = self.vec3(spec["origin_m"], (*path, "origin_m"))
            with self.at(path):
                self.axes[name] = AxesMap(spec["forward"], spec["starboard"], spec["down"],
                                          origin, declared_at=self.site(path))
        return self.axes[name]

    def point(self, name: str) -> NDArray[np.float64]:
        """A point of a lifting part of the file, or of another file (`others`). An error of the
        core about the part (a segment along x) gets the place of the part."""
        part = parse_point(name)[0]
        if part not in self.lifting:
            found = self.others(name) if self.others is not None else None
            if found is not None:
                return found
            return point(self.lifting, name)  # the error names the part
        with self.at(("parts", part)):
            return point(self.lifting, name)

    def lookup(self, name: str) -> float:
        """One coordinate of a point, for a formula."""
        found = self.point(name)
        if found.shape != ():
            raise FormulaError(name, f"'{name}' is a point; a formula takes one coordinate of "
                               "it: add .x, .y or .z.")
        return float(found)

    # Lifting parts

    def _rows(self, name: str) -> Rows:
        """The lifting part as built in the axes of the file (no flap, no frame: those come
        with the part of the vessel), with the place of its rows as written. A symmetric foil
        gets its port half. The part must give its `upper` side (a foil: `up` by default)."""
        spec, path = self.parts[name], ("parts", name)
        table = self.tables[name]
        rows = sections_of_table(table, self.values, table.path.parent, airfoils=self.airfoils)
        kind = Foil if spec["kind"] == "foil" else Strut
        site = self.site(path)
        with self.at(path):
            built = kind(name, rows, declared_at=site)
        if spec.get("symmetric", False):
            try:
                sections = symmetric(rows)
            except InvalidGeometry as error:
                row = error.data["row"]
                assert isinstance(row, int)
                placed_in_table(error, table, row, "le_y_m")
                raise
            with self.at(path):
                built = kind(name, sections, declared_at=site)
        wanted = spec.get("upper", "up" if spec["kind"] == "foil" else None)
        if wanted is not None:
            with self.at(path):
                given = upper_side(built)
            if given != wanted:
                raise self._upper_error(name, wanted, given, "upper" not in spec)
        return Rows(built, len(built.sections) - len(rows), len(rows))

    def _upper_error(self, name: str, wanted: str, given: str, default: bool) -> InvalidGeometry:
        path = ("parts", name)
        why = " (the default of a foil)" if default else ""
        table = self.tables[name].path.name
        error = InvalidGeometry(
            f"the {self.parts[name]['kind']} `{name}`: the order of its rows gives the upper "
            f"side {given}, and its upper side is {wanted}{why}. The upper side is c x m: list a "
            f"foil from port to starboard to have its upper side up. To keep {wanted}, reverse "
            f"the order of the rows of {table}; or write `upper: {given}`. The loader never "
            "reorders rows.", data={"kind": "UpperSide", "upper": wanted, "rows_give": given})
        placed(error, self.description.origin(path), path=list(path))
        return error
