"""Build a craft: from the files of a craft to the vessel of the core (design 13).

`load(path)` reads the top file and its includes, then works in two passes.

1. The text. The key check (`keys.check`), the frames that are their own parents, two things
   with one name, the keys that a later version builds (`NotBuiltYet`), the values (a loop, a
   division by zero), and each table: its header (`keys.check_table`) and its cells (a number
   or a formula, a section). All errors are raised together in one `InvalidCraft`, sorted by
   file and line.
2. The geometry. The objects of the core: servos and shafts, the stations of the lifting parts
   (a part is made when a point asks for it), the frames, the parts, the body, the vessel. The
   first error is raised alone: an error of the core keeps its class and gets the place in the
   file (`file`, `line`, and `row` and `column_name` for a table) in its data and at the start of
   its message. A formula error or a loop of points raises `InvalidCraft` with its place.

A position is three numbers, a point (`rudder.first.le`), or `{in: <axes>, at_m: [x, y, z]}` in
the axes of a source (`hs.cad.AxesMap`, unit m; `in: body` is body axes). Each position of a
file is in the axes of the file (body axes for the top file), at zero joint angles: the `at_m`
of a frame too, whatever its parent is (ruling V13). A frame with no joint is fixed, with no
rotation (ruling V9).

The fields of the vessel: the body; the foils, struts and pods in the order of `parts`; the
servos in the order of `servos`; the shafts; then the propellers, point masses and radars in
the order of `parts`. Each field has the name of its part.
"""

from __future__ import annotations

import keyword
import math
from collections import namedtuple
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.cad.session import AxesMap
from hydrosandbox.craft.files import (
    Description,
    KeyPath,
    Origin,
    Override,
    Table,
    load_description,
    read_table,
)
from hydrosandbox.craft.formula import FormulaError, Values, names_of
from hydrosandbox.craft.geometry import (
    EDGE,
    TWIST,
    cell_entry,
    cell_value,
    formula_entry,
    parse_point,
    placed,
    point,
    section_problem,
    sections_of_table,
    symmetric,
    upper_side,
)
from hydrosandbox.craft.keys import check, check_table, table_kind
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    Part,
    Pod,
    PointMass,
    Propeller,
    RigidBody,
    Section,
    Servo,
    Shaft,
    Strut,
)
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import HsError, InvalidCraft, InvalidGeometry
from hydrosandbox.handles import BODY, Frame
from hydrosandbox.mesh.import_report import ImportReport
from hydrosandbox.mesh.plan import MeshPlan

__all__ = ["Craft", "load"]

Vec3 = tuple[float, float, float]
_LIFTING = ("foil", "strut")
_TABLE_NUMBERS = MappingProxyType({"stations": (*EDGE, "chord_m", *TWIST),
                                   "pod": ("x_m", "radius_m")})
"""The number columns of each kind of table that this version builds."""


@dataclass(frozen=True)
class Craft:
    """A craft loaded from its files (`load`).

    - `vessel`: the vessel of the core.
    - `import_report`: what the importers read; None when no part comes from a source file.
    - `plan`: the mesh plan; None (the `mesh` key is not built yet).
    - `description`: the merged description as plain data.
    - `top`: the top file.
    - `overrides`: the values of an included file that a later file replaced or removed.
    """

    vessel: Vessel[Any]
    import_report: ImportReport | None
    plan: MeshPlan | None
    description: dict[str, Any]
    top: Path
    origins: Mapping[KeyPath, Origin] = field(repr=False)
    overrides: tuple[Override, ...] = ()

    def origin(self, path: KeyPath) -> Origin:
        """The place where the value at `path` was set, as `("parts", "rudder")`. Raises
        `KeyError` if there is no value."""
        try:
            return self.origins[path]
        except KeyError:
            raise KeyError(f"no value at {path!r} in the description of {self.top}") from None


def load(path: str | Path) -> Craft:
    """Load a craft from its top file: read, check, build (module docstring).

    Raises `InvalidCraft` with all errors of the text, or the first error of the geometry.
    """
    description = load_description(path)
    tables = _check_text(description)
    vessel = _Build(description, tables).vessel()
    return Craft(vessel, None, None, description.data, description.top,
                 dict(description.origins), description.overrides)


# The text


class _Deferred(Exception):
    """Internal: a formula reads a point. The text pass leaves it to the geometry."""


def _defer(name: str) -> float:
    raise _Deferred(name)


def _entry(description: Description, kind: str, path: KeyPath, message: str) -> dict[str, Any]:
    where = description.origin(path)
    return {"kind": kind, "message": f"{'.'.join(map(str, path))}: {message}",
            "file": where.file, "line": where.line, "column": where.column, "path": list(path)}


def _named(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    """The map of named things under `key`; `{}` if it is not a map."""
    found = data.get(key)
    return found if isinstance(found, dict) else {}


def _check_text(description: Description) -> dict[str, Table]:
    """All errors of the text in one `InvalidCraft`. Give the table of each part."""
    errors = check(description)
    errors += _frame_loops(description)
    errors += _same_names(description)
    errors += _not_built_yet(description)
    values = Values(_usable(_named(description.data, "values")), _defer)
    done = {tuple(e["path"]) for e in errors}
    errors += [e for e in _value_errors(description, values) if tuple(e["path"]) not in done]
    tables: dict[str, Table] = {}
    for name, (table, kind) in _tables(description, errors).items():
        tables[name] = table
        errors += check_table(table, kind)
        errors += _cell_errors(table, kind, values, _lifting_names(description))
    if errors:
        errors.sort(key=lambda e: (e["file"], e["line"], e["column"]))
        raise InvalidCraft.from_errors(errors)
    return tables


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


def _value_errors(description: Description, values: Values) -> list[dict[str, Any]]:
    """The errors of the values that read no point: a loop, a division by zero. One entry for
    each loop and for each value with an error."""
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
            errors.append(_entry(description, kind, ("values", where), error.message))
    return errors


def _frame_loops(description: Description) -> list[dict[str, Any]]:
    """A frame that is its own parent, through other frames or not."""
    frames = _named(description.data, "frames")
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
                    errors.append(_entry(description, "Loop", ("frames", parent, "parent"),
                                         f"the frames are their own parents: {text}. Give one "
                                         "of them another parent, or body."))
                break
            chain.append(parent)
    return errors


def _same_names(description: Description) -> list[dict[str, Any]]:
    """Two parts of the vessel with one name: the rigid body, a servo, a shaft or a part."""
    data = description.data
    owners: dict[str, tuple[str, KeyPath]] = {}
    if isinstance(data.get("body"), dict):
        owners["body"] = ("the rigid body", ("body",))
    errors: list[dict[str, Any]] = []
    for key, word in (("servos", "a servo"), ("shafts", "a shaft"), ("parts", "a part")):
        for name in _named(data, key):
            if keyword.iskeyword(name):
                errors.append(_entry(description, "ReservedName", (key, name),
                                     f"the name `{name}` is a word of Python: the vessel cannot "
                                     "have a part with this name. Choose another name."))
            elif name in owners:
                first, where = owners[name]
                at = description.origin(where).text()
                errors.append(_entry(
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
    if "use" in data:
        errors.append(_entry(description, "NotBuiltYet", ("use",),
                             "`use` (placed pieces) is not built yet. Write the parts in the "
                             "top file for now."))
    for name, part in _named(data, "parts").items():
        if not isinstance(part, dict):
            continue
        if "from" in part:
            errors.append(_entry(description, "NotBuiltYet", ("parts", name, "from"),
                                 "`from` (stations from a source file) is not built yet. Give "
                                 "the stations in a table: `stations: <file>.csv`."))
        if "curve" in part:
            errors.append(_entry(description, "NotBuiltYet", ("parts", name, "curve"),
                                 "`curve` (the open-water curve of a propeller) is not built "
                                 "yet. Delete it for now: the propeller has no thrust curve."))
    return errors


def _lifting_names(description: Description) -> tuple[str, ...]:
    return tuple(name for name, part in _named(description.data, "parts").items()
                 if isinstance(part, dict) and part.get("kind") in _LIFTING)


def _tables(description: Description,
            errors: list[dict[str, Any]]) -> dict[str, tuple[Table, str]]:
    """The table of each part that has one, and its kind. A table that cannot be read adds its
    errors to `errors`."""
    data = description.data
    found: dict[str, tuple[Table, str]] = {}
    for name, part in _named(data, "parts").items():
        if not isinstance(part, dict) or "from" in part or not isinstance(
                part.get("stations"), str):
            continue
        kind = table_kind(part, _named(data, "sources"))
        if kind is None or kind not in _TABLE_NUMBERS:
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
    columns = [c for c in _TABLE_NUMBERS[kind] if c in table.columns]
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


# The geometry


class _Parts(Mapping[str, Foil | Strut]):
    """The lifting parts with their rows as written, each one made when it is asked for. A part
    that asks for a point of itself, through its cells and the values, is a loop."""

    def __init__(self, names: tuple[str, ...], make: Callable[[str], Foil | Strut]) -> None:
        self._names = names
        self._make = make
        self._made: dict[str, Foil | Strut] = {}
        self._making: list[str] = []

    def __getitem__(self, name: str) -> Foil | Strut:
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


class _Build:
    """The geometry pass. Each method makes objects of the core from a checked description."""

    def __init__(self, description: Description, tables: Mapping[str, Table]) -> None:
        self.description = description
        self.data = description.data
        self.tables = tables
        self.parts = _named(self.data, "parts")
        self.airfoils: dict[str, Airfoil] = {}
        self.axes: dict[str, AxesMap] = {}
        self.values = Values(_named(self.data, "values"), self._lookup)
        self.written = _Parts(tuple(n for n, p in self.parts.items() if p["kind"] in _LIFTING),
                              self._written)
        self.servos: dict[str, Servo] = {}
        self.shafts: dict[str, Shaft] = {}
        self.frames = FrameTree()
        self.handles: dict[str, Frame] = {"body": BODY}
        self.places: dict[str, Vec3] = {"body": (0.0, 0.0, 0.0)}
        self.full: dict[str, tuple[Section, ...]] = {}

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

    def _formula_error(self, path: KeyPath, error: FormulaError) -> InvalidCraft:
        kind = "Loop" if error.chain else "Formula"
        return InvalidCraft.from_errors([_entry(self.description, kind, path, error.message)])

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
        """Three numbers, a point of a part, or `{in: <axes>, at_m: [...]}`."""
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
        """A point of a lifting part. An error of the core about the part (a segment along x)
        gets the place of the part."""
        part = parse_point(name)[0]
        if part not in self.written:
            return point(self.written, name)  # the error names the part
        with self.at(("parts", part)):
            return point(self.written, name)

    def _lookup(self, name: str) -> float:
        found = self.point(name)
        if found.shape != ():
            raise FormulaError(name, f"'{name}' is a point; a formula takes one coordinate of "
                               "it: add .x, .y or .z.")
        return float(found)

    # Lifting parts

    def _written(self, name: str) -> Foil | Strut:
        """The part with its rows as written, for its points. A symmetric foil: the starboard
        half."""
        path = ("parts", name)
        table = self.tables[name]
        sections = sections_of_table(table, self.values, table.path.parent,
                                     airfoils=self.airfoils)
        kind = Foil if self.parts[name]["kind"] == "foil" else Strut
        with self.at(path):
            return kind(name, sections, declared_at=self.site(path))

    def sections(self, name: str) -> tuple[Section, ...]:
        """The sections of a lifting part, checked against its `upper` side."""
        spec, path = self.parts[name], ("parts", name)
        sections = self.written[name].sections
        if spec.get("symmetric", False):
            try:
                sections = symmetric(sections)
            except InvalidGeometry as error:
                row = error.data["row"]
                assert isinstance(row, int)
                placed(error, self.tables[name].origin(row, "le_y_m"), row=row,
                       column_name="le_y_m")
                raise
        default = "up" if spec["kind"] == "foil" else None
        wanted = spec.get("upper", default)
        if wanted is not None:
            with self.at(path):
                given = upper_side(sections)
            if given != wanted:
                raise self._upper_error(name, wanted, given, "upper" not in spec)
        return sections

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

    # Servos, shafts, frames

    def make_servos(self) -> None:
        for name, spec in _named(self.data, "servos").items():
            path = ("servos", name)
            time_constant = self.number(spec["time_constant_s"], (*path, "time_constant_s"))
            low, high = self.angles(spec, "limits", path)
            with self.at(path):
                self.servos[name] = Servo(name, time_constant, (low, high),
                                          declared_at=self.site(path))
        for name, spec in _named(self.data, "shafts").items():
            path = ("shafts", name)
            time_constant = self.number(spec["time_constant_s"], (*path, "time_constant_s"))
            low, high = self.numbers(spec["limits_revps"], (*path, "limits_revps"))
            with self.at(path):
                self.shafts[name] = Shaft(name, time_constant, (low, high),
                                          declared_at=self.site(path))

    def make_frames(self) -> None:
        """The frames in the order of the file; a parent that is written later comes first."""
        for name in _named(self.data, "frames"):
            self.frame(name)

    def frame(self, name: str) -> Frame:
        """Make the frame `name`, after its parent.

        The `at_m` of the file is the place of the frame in body axes at zero joint angles (a
        list of three, a point or `{in, at_m}`). `FrameTree` wants the place in the parent
        frame: the loader subtracts the place of the parent in body axes. At zero joint angles
        a frame has no rotation (ruling V9), so the subtraction is the whole change (ruling
        V13). The text pass refuses a loop of parents.
        """
        if name in self.handles:
            return self.handles[name]
        spec, path = self.data["frames"][name], ("frames", name)
        parent_name = spec.get("parent", "body")
        parent = self.frame(parent_name)
        place = self.position(spec["at_m"], (*path, "at_m"))
        base = self.places[parent_name]
        at = (place[0] - base[0], place[1] - base[1], place[2] - base[2])
        self.places[name] = place
        with self.at(path):
            joint = spec.get("joint")
            if joint is None:
                handle = self.frames.fixed(name, parent=parent, at_m=at,
                                           declared_at=self.site(path))
            else:
                axis = self.vec3(joint["axis"], (*path, "joint", "axis"))
                handle = self.frames.revolute(name, parent=parent, at_m=at, axis=axis,
                                              angle=self.servos[joint["servo"]].angle,
                                              declared_at=self.site(path))
        self.handles[name] = handle
        return handle

    # Parts

    def part(self, name: str) -> Part:
        spec, path = self.parts[name], ("parts", name)
        kind, site = spec["kind"], self.site(path)
        frame = self.handles[spec.get("frame", "body")]
        if kind in _LIFTING:
            sections = self.full[name]
            with self.at(path):
                if kind == "strut":
                    return Strut(name, sections, frame=frame, declared_at=site)
                return Foil(name, sections, self.flaps(name), frame=frame, declared_at=site)
        if kind == "pod":
            return self.pod(name, frame)
        position = self.position(spec["position_m"], (*path, "position_m"))
        if kind == "propeller":
            axis = self.vec3(spec.get("axis", [1.0, 0.0, 0.0]), (*path, "axis"))
            diameter = self.number(spec["diameter_m"], (*path, "diameter_m"))
            with self.at(path):
                return Propeller(name, self.shafts[spec["shaft"]].speed, diameter, position,
                                 axis, frame=frame, declared_at=site)
        if kind == "point_mass":
            mass = self.number(spec["mass_kg"], (*path, "mass_kg"))
            with self.at(path):
                return PointMass(name, mass, position, frame=frame, declared_at=site)
        boresight = self.vec3(spec.get("boresight", [0.0, 0.0, 1.0]), (*path, "boresight"))
        with self.at(path):
            return HeightRadar(name, position, boresight, frame=frame, declared_at=site)

    def flaps(self, name: str) -> tuple[Flap, ...]:
        flaps: list[Flap] = []
        for flap, spec in _named(self.parts[name], "flaps").items():
            path = ("parts", name, "flaps", flap)
            hinge = self.number(spec["hinge_x_over_c"], (*path, "hinge_x_over_c"))
            low, high = self.numbers(spec.get("eta", [0.0, 1.0]), (*path, "eta"))
            with self.at(path):
                flaps.append(Flap(self.servos[spec["servo"]].angle, hinge, low, high,
                                  declared_at=self.site(path)))
        return tuple(flaps)

    def pod(self, name: str, frame: Frame) -> Pod:
        spec, path, table = self.parts[name], ("parts", name), self.tables[name]
        nose = self.position(spec["nose_m"], (*path, "nose_m"))
        stations = tuple(
            (cell_value(table, row, "x_m", self.values),
             cell_value(table, row, "radius_m", self.values))
            for row in range(1, len(table.rows) + 1))
        try:
            return Pod(name, nose, stations, frame=frame, declared_at=self.site(path))
        except HsError as error:
            index = error.data.get("index")
            if isinstance(index, int):
                column = "radius_m" if "radius" in error.message else "x_m"
                placed(error, table.origin(index + 1, column), row=index + 1,
                       column_name=column)
            else:
                placed(error, self.description.origin(path), path=list(path))
            raise

    def body(self) -> RigidBody:
        spec, path = self.data["body"], ("body",)
        mass = self.number(spec["mass_kg"], (*path, "mass_kg"))
        cg = self.position(spec["cg_m"], (*path, "cg_m"))
        if "gyration_m" in spec:
            kx, ky, kz = self.vec3(spec["gyration_m"], (*path, "gyration_m"))
            inertia = ((mass * kx**2, 0.0, 0.0), (0.0, mass * ky**2, 0.0),
                       (0.0, 0.0, mass * kz**2))
        else:
            rows = spec["inertia_cg_kgm2"]
            inertia = (self.vec3(rows[0], (*path, "inertia_cg_kgm2", 0)),
                       self.vec3(rows[1], (*path, "inertia_cg_kgm2", 1)),
                       self.vec3(rows[2], (*path, "inertia_cg_kgm2", 2)))
        with self.at(path):
            return RigidBody("body", mass, cg, inertia, declared_at=self.site(path))

    # The vessel

    def vessel(self) -> Vessel[Any]:
        self.make_servos()
        self.full = {name: self.sections(name) for name in self.written}
        self.make_frames()
        made = {name: self.part(name) for name in self.parts}
        first = [p for p in made.values() if isinstance(p, Foil | Strut | Pod)]
        last = [p for p in made.values() if not isinstance(p, Foil | Strut | Pod)]
        items: list[Part] = [self.body(), *first, *self.servos.values(),
                             *self.shafts.values(), *last]
        names = [item.name for item in items]
        shape = namedtuple("Parts", names)
        top = self.description.top
        named = "name" in self.data
        site = self.site(("name",)) if named else f"{top}:1"
        try:
            return Vessel(self.data["name"] if named else top.stem, shape(*items),
                          frames=self.frames, declared_at=site)
        except HsError as error:
            placed(error, self.description.origin(("name",)) if named else Origin(str(top), 1, 1))
            raise

