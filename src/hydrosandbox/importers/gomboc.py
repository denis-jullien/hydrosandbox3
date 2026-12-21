"""Reader of Gomboc `.foil` files. NumPy and the standard library only.

A `.foil` file is JSON text: `{"Version": 3, "Name": ..., "Elements": [...]}`. Each element is
one lifting surface, given by laws along a span parameter t:

- `Rondure`: the quarter-chord curve in the (y, z) plane of the file. `B` holds its control
  points, `tKU` its breaks, `tStations` the values of t where the other laws have breaks.
- `Chord`, `Sweep`, `Twist`, `SectionID`: one value at each t. `B` holds the control values,
  `stationFlags` tells which `tStations` are the breaks of the law. `Sweep` is the x of the
  quarter chord. `Twist` is in radians. `SectionID` is an index into `Sections`, rounded to the
  nearest integer.
- `Sections`: named sections. Each has one shape per flap angle (`MorphValue`, degrees), a point
  loop in unit chord from the upper trailing edge round the leading edge to the lower trailing
  edge, and an optional `HingePosition` (x/c, y/c).
- `DuplicatedAndReflected`: the file holds a second element, the mirror of this one about the
  plane y = 0 of the file, with the name `DuplicatedAndReflectedName`.

The rules come from the reader of fcs-sandbox2 (`fcs_vessels/importers/gomboc/foil.py`, commit
f465d47), and `tests/importers/test_gomboc.py` compares the two readers:

- Each law is a clamped cubic B-spline. Its knot vector is `[b0] * 3 + breaks + [b_last] * 3`,
  where the breaks are `tKU` for the rondure and the active `tStations` for a law (foil.py:59-75).
  The breaks are not uniform. A law has (number of breaks + 2) control values.
- The leading edge is at x = sweep + chord / 4 (foil.py:151; the docstring of that module says
  "-", its code says "+", and the code is what made the old craft).
- The axes of the file are x forward, y to port, z up. Body axes are diag(1, -1, -1) of them
  (foil.py:157).

The reader refuses what it does not know, with the key and the value: a `Version` other than 3,
a law whose count does not fit the clamped cubic rule, a law whose breaks do not cover the
rondure, an `IsSectionFlipped` that is not true or false, a `RotationAboutRondure` other than 0,
a `SectionID` out of the range of `Sections`. It does not guess a rule. It does not read
`Structure`, `Polar`, `iDefaultShape` and `iBearingElement`.

`IsSectionFlipped` is data of the element (`GombocElement.section_flipped`; rule 1 of the POC
craft design, 6.1). The reader does not decide where it is correct: the spline kind accepts it
only on an element that runs against the span order of its part
(`hydrosandbox.importers.foil_file`).

The names of the file (foil, element, section) are data: the reader keeps them as they are. A
file whose `Name` is empty (`""`) takes the stem of its file name.

The module reads a file; it does not place, evaluate or cut an element. The spline kind
(`hydrosandbox.importers.foil_file`, `hs.FoilFile`) makes a part from the laws that it reads, with
its own evaluation of the laws. The evaluation of stage 2 (`clamped_bspline`, the laws at a value
of t, the leading edge in body axes) and the cut of placed elements (`GombocSurface`) are the
oracle of the spline kind in the tests (`tests/importers/gomboc_surface.py`, stage 3, Task 9b and
ruling X29 of Task 12).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_type, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil, Points
from hydrosandbox.errors import InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.store import SourceFile

__all__ = [
    "GombocElement",
    "GombocFoil",
    "GombocSection",
    "GombocShape",
    "GombocSpline",
    "read_foil",
]

VERSION = 3
"""The only `Version` of a `.foil` file that the reader knows."""

DEGREE = 3
"""The degree of each law of a `.foil` file: cubic."""

LAWS = ("Chord", "Sweep", "Twist", "SectionID")
"""The laws of an element, in the order of `GombocElement`."""


# B-spline


def _spline_fault(n_control: int, breaks: NDArray[np.float64], degree: int) -> str | None:
    """Why the counts and the breaks do not make a clamped B-spline, or None."""
    if breaks.ndim != 1 or breaks.size < 2:
        return f"{breaks.size} breaks, give 2 or more"
    if not np.isfinite(breaks).all():
        return "a break is not finite"
    if not (np.diff(breaks) > 0.0).all():
        return f"the breaks {breaks.tolist()} do not increase strictly"
    needed = breaks.size + degree - 1
    if n_control != needed:
        return (
            f"{n_control} control values on {breaks.size} breaks; the clamped rule of degree "
            f"{degree} needs {needed} (breaks + {degree - 1})"
        )
    return None


def _read_only(values: ArrayLike, dtype: type) -> NDArray[np.generic]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class GombocSpline:
    """One law of an element: a clamped cubic B-spline with its breaks and its control values
    (`(n,)` for a value, `(n, 2)` for the (y, z) of the rondure). Read-only arrays."""

    breaks: NDArray[np.float64]
    control: NDArray[np.float64]

    def __post_init__(self) -> None:
        breaks = cast(NDArray[np.float64], _read_only(self.breaks, np.float64))
        control = cast(NDArray[np.float64], _read_only(self.control, np.float64))
        site = caller_site()
        fault = _spline_fault(control.shape[0] if control.ndim else 0, breaks, DEGREE)
        if control.ndim not in (1, 2) or fault is not None or not np.isfinite(control).all():
            reason = fault or f"control of shape {control.shape} is not (n,) or (n, 2), finite"
            raise refused("Gomboc spline", reason, site, field="control")
        object.__setattr__(self, "breaks", breaks)
        object.__setattr__(self, "control", control)


# Records


@dataclass(frozen=True)
class GombocShape:
    """One shape of a section: the flap angle `morph_deg` (degrees, as in the file) and the point
    loop `xy` in unit chord, from the upper trailing edge round the leading edge to the lower
    trailing edge (Selig order)."""

    morph_deg: float
    xy: Points

    def __post_init__(self) -> None:
        site = caller_site()
        owner = "Gomboc shape"
        if isinstance(self.morph_deg, bool) or not isinstance(self.morph_deg, int | float):
            raise refused(owner, f"morph_deg={self.morph_deg!r} is not a number", site)
        xy = np.asarray(self.xy, dtype=float)
        if xy.ndim != 2 or xy.shape[1] != 2 or not np.isfinite(xy).all():
            raise refused(owner, f"xy of shape {xy.shape} is not (n, 2), finite", site)
        object.__setattr__(self, "morph_deg", float(self.morph_deg))
        object.__setattr__(self, "xy", tuple((float(a), float(b)) for a, b in xy))


@dataclass(frozen=True)
class GombocSection:
    """A section of an element: its name, the hinge point (x/c, y/c) or None, and its shapes,
    one per flap angle."""

    name: str
    hinge_xy: tuple[float, float] | None
    shapes: tuple[GombocShape, ...]

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc section {self.name!r}"
        if not isinstance(self.name, str) or not self.name:
            raise refused(owner, "the name is not a text with a character", site, field="name")
        if self.hinge_xy is not None:
            hinge = np.asarray(self.hinge_xy, dtype=float)
            if hinge.shape != (2,) or not np.isfinite(hinge).all():
                raise refused(owner, f"hinge_xy={self.hinge_xy!r} is not (x/c, y/c)", site)
            object.__setattr__(self, "hinge_xy", (float(hinge[0]), float(hinge[1])))
        shapes = tuple(self.shapes)
        if not shapes:
            raise refused(owner, "it has no shape", site, field="shapes")
        for shape in shapes:
            check_type(owner, "shape", shape, GombocShape, site)
        object.__setattr__(self, "shapes", shapes)

    def base(self) -> Airfoil:
        """The shape whose flap angle is nearest 0 (the first one of a tie), as an `Airfoil`
        named after the section, through `Airfoil.from_points`. A shape that the airfoil
        checks refuse raises their error; the reader does not change a shape."""
        return Airfoil.from_points(self.name, self.base_xy())

    def base_xy(self) -> NDArray[np.float64]:
        """The points (k, 2) of the shape whose flap angle is nearest 0 (the first one of a
        tie), unit chord, Selig order, as in the file."""
        shape = min(self.shapes, key=lambda s: abs(s.morph_deg))
        return np.asarray(shape.xy, dtype=np.float64)


@dataclass(frozen=True, eq=False)
class GombocElement:
    """One element of a `.foil` file: its laws along the span parameter t.

    `reflected_name` is the name of its mirror about the plane y = 0 of the file, or None. The
    mirror has the same laws, mirrored about that plane.

    `section_flipped` is the flag `IsSectionFlipped` of the file. No document of Gomboc states
    its meaning; the evidence (design 4.2 of the POC craft) is that the flag is true on an
    element whose span runs against the order of its part. The spline kind accepts the flag
    only there (`hydrosandbox.importers.foil_file`), and the flag changes nothing in the shape.
    """

    name: str
    reflected_name: str | None
    rondure: GombocSpline
    chord: GombocSpline
    sweep: GombocSpline
    twist: GombocSpline
    section_id: GombocSpline
    section_flipped: bool = False

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc element {self.name!r}"
        if not isinstance(self.name, str) or not self.name:
            raise refused(owner, "the name is not a text with a character", site, field="name")
        if not isinstance(self.section_flipped, bool):
            raise refused(owner, f"section_flipped={self.section_flipped!r} is not True or False",
                          site, field="section_flipped")
        if self.reflected_name is not None and (
            not isinstance(self.reflected_name, str) or not self.reflected_name
        ):
            raise refused(
                owner, f"reflected_name={self.reflected_name!r} is empty", site, field="name"
            )
        labels = ("rondure", "chord", "sweep", "twist", "section_id")
        for label in labels:
            check_type(owner, label, getattr(self, label), GombocSpline, site)
        if self.rondure.control.ndim != 2 or self.rondure.control.shape[1] != 2:
            raise refused(owner, "the rondure control is not (n, 2)", site, field="rondure")
        span = self.rondure.breaks[[0, -1]]
        for label in labels[1:]:
            spline: GombocSpline = getattr(self, label)
            if spline.control.ndim != 1:
                raise refused(owner, f"the {label} control is not (n,)", site, field=label)
            if not np.array_equal(spline.breaks[[0, -1]], span):
                raise refused(
                    owner,
                    f"{label} runs on t in {spline.breaks[[0, -1]].tolist()}, the rondure on "
                    f"{span.tolist()}",
                    site,
                    field=label,
                )


@dataclass(frozen=True, eq=False)
class GombocFoil:
    """A `.foil` file: its name, its elements in the order of the file, the sections of each
    element (by element name; the rounded `SectionID` law indexes them) and the file it came
    from."""

    name: str
    elements: tuple[GombocElement, ...]
    sections_of: Mapping[str, tuple[GombocSection, ...]]
    source: SourceFile

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc foil {self.name!r}"
        elements = tuple(self.elements)
        names = [e.name for e in elements]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise refused(owner, f"element names {twice} are used twice", site, field="elements")
        sections = {name: tuple(value) for name, value in self.sections_of.items()}
        missing = [n for n in names if n not in sections]
        if missing:
            raise refused(owner, f"no sections for {missing}", site, field="sections_of")
        check_type(owner, "source", self.source, SourceFile, site)
        object.__setattr__(self, "elements", elements)
        object.__setattr__(self, "sections_of", MappingProxyType(sections))

    def names(self) -> tuple[str, ...]:
        """The names of the elements, then the name of the reflection of each element that has
        one, in the order of the file."""
        reflected = tuple(e.reflected_name for e in self.elements if e.reflected_name is not None)
        return (*(e.name for e in self.elements), *reflected)

    def find(self, name: str) -> tuple[GombocElement, bool] | None:
        """The element of a name of `names()` and its mirror flag (True for the name of a
        reflection: the same laws, mirrored about the plane y = 0 of the file), or None."""
        for element in self.elements:
            if element.name == name:
                return element, False
        for element in self.elements:
            if element.reflected_name == name:
                return element, True
        return None

    def element(self, name: str) -> GombocElement:
        """The element called `name` in the file."""
        for element in self.elements:
            if element.name == name:
                return element
        known = [e.name for e in self.elements]
        near = nearest(name, known)
        hint = f"; did you mean {near}?" if near is not None else ""
        raise UnknownKeys(
            f"Gomboc foil {self.name!r} ({self.source.path}) has no element {name!r}{hint}",
            data={"owner": "Gomboc foil", "unknown": [name], "nearest": near, "known": known},
        )


# Reader


class _File:
    """The path and the declaration site of one read; makes the errors."""

    def __init__(self, path: str, site: str) -> None:
        self.path = path
        self.site = site
        self.owner = f"Gomboc file {path!r}"

    def refused(
        self, key: str, value: object, reason: str, element: str | None = None
    ) -> InvalidDefinition:
        data: dict[str, object] = {"file": self.path, "key": key, "value": value}
        if element is not None:
            data["element"] = element
        return refused(self.owner, f"{key}={value!r} {reason}", self.site, **data)

    def get(self, mapping: object, key: str, at: str, element: str | None = None) -> object:
        """`mapping[key]`; `at` is the key of `mapping` in the file."""
        where = f"{at}.{key}" if at else key
        if not isinstance(mapping, dict):
            raise self.refused(at or "(top)", mapping, "is not a JSON object", element)
        if key not in mapping:
            data: dict[str, object] = {"owner": self.owner, "file": self.path, "key": where}
            if element is not None:
                data["element"] = element
            raise MissingKeys(
                f"{self.owner}: key {where} is missing"
                + (f" (element {element!r})" if element is not None else "")
                + f", declared at {self.site}",
                data={**data, "site": self.site},
            )
        return cast(dict[str, object], mapping)[key]

    def items(self, value: object, key: str, element: str | None) -> list[object]:
        if not isinstance(value, list):
            raise self.refused(key, value, "is not a JSON list", element)
        return cast(list[object], value)

    def number(self, value: object, key: str, element: str | None) -> float:
        if type(value) not in (int, float) or not math.isfinite(cast(float, value)):
            raise self.refused(key, value, "is not a finite number", element)
        return float(cast(float, value))

    def numbers(self, value: object, key: str, element: str | None) -> NDArray[np.float64]:
        items = self.items(value, key, element)
        return np.array(
            [self.number(v, f"{key}[{i}]", element) for i, v in enumerate(items)], dtype=float
        )

    def points(self, value: object, key: str, element: str | None) -> NDArray[np.float64]:
        rows = []
        for i, pair in enumerate(self.items(value, key, element)):
            if not isinstance(pair, list) or len(cast(list[object], pair)) != 2:
                raise self.refused(f"{key}[{i}]", pair, "is not a pair of numbers", element)
            rows.append(self.numbers(pair, f"{key}[{i}]", element))
        return np.array(rows, dtype=float).reshape(-1, 2)

    def text(self, value: object, key: str, element: str | None) -> str:
        if not isinstance(value, str) or not value:
            raise self.refused(key, value, "is not a text with a character", element)
        return value

    def increasing(self, value: object, key: str, element: str | None) -> NDArray[np.float64]:
        breaks = self.numbers(value, key, element)
        if breaks.size < 2 or not (np.diff(breaks) > 0.0).all():
            raise self.refused(key, value, "must hold 2 or more values that increase", element)
        return breaks


def read_foil(path: str | Path) -> GombocFoil:
    """Read a Gomboc `.foil` file (`Version` 3). The values stay in the axes of the file.

    A `Name` that is empty (`""`) gives the stem of the file name. A path with no file raises
    `InvalidDefinition` with the path, as `hydrosandbox.cad.open_step` does. A file that is not
    JSON, a `Version` other than 3, a missing key, a value of a wrong type and a form that the
    reader does not know (see the module docstring) raise an error with the key and the value in
    its text and in its data (`file`, `key`, `value`, `element`).
    """
    site = caller_site()
    file = _File(str(path), site)
    if not Path(path).is_file():
        raise refused(file.owner, "there is no file at this path", site, path=str(path))
    raw = Path(path).read_bytes()
    source = SourceFile(str(path), hashlib.sha256(raw).hexdigest())
    try:
        data: object = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        line = getattr(error, "lineno", None)
        column = getattr(error, "colno", None)
        raise refused(
            file.owner,
            f"the file is not JSON ({error}, line {line}, column {column})",
            site,
            file=str(path),
            key=None,
            value=str(error),
            line=line,
            column=column,
        ) from None

    version = file.get(data, "Version", "")
    if type(version) is not int or version != VERSION:
        raise file.refused("Version", version, f"is not {VERSION}, the only version known")
    raw_name = file.get(data, "Name", "")
    name = Path(path).stem if raw_name == "" else file.text(raw_name, "Name", None)
    listed = file.items(file.get(data, "Elements", ""), "Elements", None)
    if not listed:
        raise file.refused("Elements", listed, "holds no element")

    elements: list[GombocElement] = []
    sections_of: dict[str, tuple[GombocSection, ...]] = {}
    for i, raw_element in enumerate(listed):
        element, sections = _element(file, raw_element, f"Elements[{i}]")
        if element.name in sections_of:
            raise file.refused(f"Elements[{i}].Name", element.name, "is used twice", element.name)
        elements.append(element)
        sections_of[element.name] = sections
    return GombocFoil(name, tuple(elements), sections_of, source)


def _element(file: _File, raw: object, at: str) -> tuple[GombocElement, tuple[GombocSection, ...]]:
    name = file.text(file.get(raw, "Name", at), f"{at}.Name", None)

    # The flag of a reversed element is data; the spline kind decides where it is correct.
    flipped = file.get(raw, "IsSectionFlipped", at, name)
    if not isinstance(flipped, bool):
        raise file.refused(f"{at}.IsSectionFlipped", flipped, "is not true or false", name)
    # A rotation that is not 0 has no rule in the reader.
    rotation = file.number(
        file.get(raw, "RotationAboutRondure", at, name), f"{at}.RotationAboutRondure", name
    )
    if rotation != 0.0:
        raise file.refused(
            f"{at}.RotationAboutRondure", rotation, "is not 0; the reader has no rule for it", name
        )
    reflected = file.get(raw, "DuplicatedAndReflected", at, name)
    if not isinstance(reflected, bool):
        raise file.refused(f"{at}.DuplicatedAndReflected", reflected, "is not true or false", name)
    reflected_name = None
    if reflected:
        key = f"{at}.DuplicatedAndReflectedName"
        reflected_name = file.text(file.get(raw, "DuplicatedAndReflectedName", at, name), key, name)

    # Rondure: the quarter-chord curve, its breaks tKU and the stations of the laws.
    rondure = file.get(raw, "Rondure", at, name)
    r_at = f"{at}.Rondure"
    tku = file.increasing(file.get(rondure, "tKU", r_at, name), f"{r_at}.tKU", name)
    control = file.points(file.get(rondure, "B", r_at, name), f"{r_at}.B", name)
    _count(file, control.shape[0], tku.size, f"{r_at}.B", "tKU breaks", name)
    raw_stations = file.get(rondure, "tStations", r_at, name)
    stations = file.increasing(raw_stations, f"{r_at}.tStations", name)
    if stations[0] != tku[0] or stations[-1] != tku[-1]:
        raise file.refused(
            f"{r_at}.tStations", raw_stations, f"does not run from {tku[0]:g} to {tku[-1]:g}", name
        )
    splines = {"Rondure": GombocSpline(tku, control)}

    # The laws: breaks are the active stations.
    for law in LAWS:
        l_at = f"{at}.{law}"
        entry = file.get(raw, law, at, name)
        flags = file.items(
            file.get(entry, "stationFlags", l_at, name), f"{l_at}.stationFlags", name
        )
        if len(flags) != stations.size or not all(isinstance(f, bool) for f in flags):
            raise file.refused(
                f"{l_at}.stationFlags",
                len(flags),
                f"flags (true or false) for {stations.size} tStations",
                name,
            )
        breaks = stations[np.array(flags, dtype=bool)]
        if breaks.size < 2 or breaks[0] != stations[0] or breaks[-1] != stations[-1]:
            raise file.refused(
                f"{l_at}.stationFlags",
                flags,
                "does not make the first and the last station active",
                name,
            )
        values = file.numbers(file.get(entry, "B", l_at, name), f"{l_at}.B", name)
        _count(file, values.size, breaks.size, f"{l_at}.B", "active stations", name)
        splines[law] = GombocSpline(breaks, values)

    chords = splines["Chord"].control
    if (chords <= 0.0).any():
        j = int(np.flatnonzero(chords <= 0.0)[0])
        raise file.refused(f"{at}.Chord.B[{j}]", float(chords[j]), "must be > 0", name)

    sections = _sections(file, file.get(raw, "Sections", at, name), f"{at}.Sections", name)
    # A law is a convex sum of its control values: inside [-0.5, n - 0.5) each one rounds to an
    # index of `Sections`.
    ids = splines["SectionID"].control
    outside = np.flatnonzero((ids < -0.5) | (ids >= len(sections) - 0.5))
    if outside.size:
        j = int(outside[0])
        raise file.refused(
            f"{at}.SectionID.B[{j}]",
            float(ids[j]),
            f"does not round to an index of the {len(sections)} sections",
            name,
        )

    element = GombocElement(
        name,
        reflected_name,
        splines["Rondure"],
        splines["Chord"],
        splines["Sweep"],
        splines["Twist"],
        splines["SectionID"],
        flipped,
    )
    return element, sections


def _count(file: _File, count: int, n_breaks: int, key: str, what: str, element: str) -> None:
    needed = n_breaks + DEGREE - 1
    if count != needed:
        raise file.refused(
            key,
            count,
            f"control values; the clamped cubic rule with {n_breaks} {what} needs {needed}",
            element,
        )


def _sections(file: _File, raw: object, at: str, element: str) -> tuple[GombocSection, ...]:
    listed = file.items(raw, at, element)
    if not listed:
        raise file.refused(at, listed, "holds no section", element)
    sections: list[GombocSection] = []
    for i, entry in enumerate(listed):
        s_at = f"{at}[{i}]"
        name = file.text(
            file.get(entry, "SectionName", s_at, element), f"{s_at}.SectionName", element
        )
        hinge = None
        if isinstance(entry, dict) and "HingePosition" in entry:
            values = file.numbers(entry["HingePosition"], f"{s_at}.HingePosition", element)
            if values.size != 2:
                raise file.refused(
                    f"{s_at}.HingePosition", entry["HingePosition"], "is not (x/c, y/c)", element
                )
            hinge = (float(values[0]), float(values[1]))
        shapes_raw = file.items(file.get(entry, "Shapes", s_at, element), f"{s_at}.Shapes", element)
        if not shapes_raw:
            raise file.refused(f"{s_at}.Shapes", shapes_raw, "holds no shape", element)
        shapes = []
        for j, shape in enumerate(shapes_raw):
            h_at = f"{s_at}.Shapes[{j}]"
            morph = file.number(
                file.get(shape, "MorphValue", h_at, element), f"{h_at}.MorphValue", element
            )
            xy = file.points(
                file.get(shape, "xyPoints", h_at, element), f"{h_at}.xyPoints", element
            )
            shapes.append(GombocShape(morph, tuple((float(a), float(b)) for a, b in xy)))
        sections.append(GombocSection(name, hinge, tuple(shapes)))
    return tuple(sections)
