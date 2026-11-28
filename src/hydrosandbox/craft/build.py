"""Build a craft: from the files of a craft to the vessel of the core (design 13).

`load(path)` reads the top file and its includes, then works in two passes.

1. The text (`hydrosandbox.craft.text.check_text`): all errors of the text in one
   `InvalidCraft`.
2. The geometry. The objects of the core: servos and shafts, the lifting parts (a part is made
   when a point asks for it), the frames, the other parts, the body, the vessel. The first error
   is raised alone: an error of the core keeps its class and gets the place in the file
   (`file`, `line`, and `row`, `column_name` and `path` for a table) in its data and at the start
   of its message. A formula error or a loop of points raises `InvalidCraft` with its place.

A position is three numbers, a point (`rudder.first.le`), or `{in: <axes>, at_m: [x, y, z]}` in
the axes of a source (`hs.cad.AxesMap`, unit m; `in: body` is body axes). The parts, pods,
propellers and all other positions are in body axes at zero joint angles (the rule of the core).
A frame is the one exception for three numbers: its `at_m` as three numbers is in its parent
frame, as `FrameTree` takes it; as a point or `{in, at_m}` it is a place in body axes (`frame`).
A frame with no joint is fixed, with no rotation (ruling V9).

The fields of the vessel: the body; the foils, struts and pods in the order of `parts`; the
servos in the order of `servos`; the shafts; then the propellers, point masses and radars in
the order of `parts`. Each field has the name of its part.
"""

from __future__ import annotations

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
from hydrosandbox.craft.files import Description, KeyPath, Origin, Override, Table, load_description
from hydrosandbox.craft.formula import FormulaError, Values
from hydrosandbox.craft.geometry import Rows, point, sections_of_table, symmetric, upper_side
from hydrosandbox.craft.text import (
    LIFTING,
    cell_value,
    check_text,
    entry,
    named,
    parse_point,
    placed,
    placed_in_table,
)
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


@dataclass(frozen=True)
class Craft:
    """A craft loaded from its files (`load`).

    - `vessel`: the vessel of the core.
    - `import_report`: what the importers read; None when no part comes from a source file.
    - `plan`: the mesh plan; None (the `mesh` key is not built yet).
    - `description`: the merged description as plain data.
    - `top`: the top file.
    - `origins`: the place of each value (read-only).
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
    tables = check_text(description)
    vessel = _Build(description, tables).vessel()
    return Craft(vessel, None, None, description.data, description.top,
                 MappingProxyType(dict(description.origins)), description.overrides)


# The geometry


class _Parts(Mapping[str, Rows]):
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


class _Build:
    """The geometry pass. Each method makes objects of the core from a checked description."""

    def __init__(self, description: Description, tables: Mapping[str, Table]) -> None:
        self.description = description
        self.data = description.data
        self.tables = tables
        self.parts = named(self.data, "parts")
        self.airfoils: dict[str, Airfoil] = {}
        self.axes: dict[str, AxesMap] = {}
        self.values = Values(named(self.data, "values"), self._lookup)
        self.lifting = _Parts(tuple(n for n, p in self.parts.items() if p["kind"] in LIFTING),
                              self._rows)
        self.servos: dict[str, Servo] = {}
        self.shafts: dict[str, Shaft] = {}
        self.frames = FrameTree()
        self.handles: dict[str, Frame] = {"body": BODY}
        self.places: dict[str, Vec3] = {"body": (0.0, 0.0, 0.0)}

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
        return InvalidCraft.from_errors([entry(self.description, kind, path, error.message)])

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
        if part not in self.lifting:
            return point(self.lifting, name)  # the error names the part
        with self.at(("parts", part)):
            return point(self.lifting, name)

    def _lookup(self, name: str) -> float:
        found = self.point(name)
        if found.shape != ():
            raise FormulaError(name, f"'{name}' is a point; a formula takes one coordinate of "
                               "it: add .x, .y or .z.")
        return float(found)

    # Lifting parts

    def _rows(self, name: str) -> Rows:
        """The lifting part as built (no flap, no frame: those come with `part`), with the
        place of its rows as written. A symmetric foil gets its port half. The part must give
        its `upper` side (a foil: `up` by default)."""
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

    # Servos, shafts, frames

    def make_servos(self) -> None:
        for name, spec in named(self.data, "servos").items():
            path = ("servos", name)
            time_constant = self.number(spec["time_constant_s"], (*path, "time_constant_s"))
            low, high = self.angles(spec, "limits", path)
            with self.at(path):
                self.servos[name] = Servo(name, time_constant, (low, high),
                                          declared_at=self.site(path))
        for name, spec in named(self.data, "shafts").items():
            path = ("shafts", name)
            time_constant = self.number(spec["time_constant_s"], (*path, "time_constant_s"))
            low, high = self.numbers(spec["limits_revps"], (*path, "limits_revps"))
            with self.at(path):
                self.shafts[name] = Shaft(name, time_constant, (low, high),
                                          declared_at=self.site(path))

    def make_frames(self) -> None:
        """The frames in the order of the file; a parent that is written later comes first."""
        for name in named(self.data, "frames"):
            self.frame(name)

    def frame(self, name: str) -> Frame:
        """Make the frame `name`, after its parent (a parent can be written later).

        The `at_m` of a frame as three numbers (or formulas) is relative to its parent frame,
        as `FrameTree` takes it. As a point name (`rudder.first.le`) or `{in, at_m}`, it is a
        place in the axes of the file (body axes), at zero joint angles: the loader subtracts
        the place of the parent in body axes. At zero joint angles a frame has no rotation
        (ruling V9), so the subtraction is the whole change. The text pass refuses a loop of
        parents.
        """
        if name in self.handles:
            return self.handles[name]
        spec, path = self.data["frames"][name], ("frames", name)
        parent_name = spec.get("parent", "body")
        parent = self.frame(parent_name)
        raw, base = spec["at_m"], self.places[parent_name]
        if isinstance(raw, list):
            at = self.vec3(raw, (*path, "at_m"))
            place = (base[0] + at[0], base[1] + at[1], base[2] + at[2])
        else:
            place = self.position(raw, (*path, "at_m"))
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
        if kind in LIFTING:
            sections = self.lifting[name].part.sections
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
        for flap, spec in named(self.parts[name], "flaps").items():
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
                placed_in_table(error, table, index + 1, column)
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
        for name in self.lifting:
            _ = self.lifting[name]  # each part in the order of `parts`: its first error first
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

