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
- The axes of the file are x forward, y to port, z up. `leading_edge_body` turns them into body
  axes with diag(1, -1, -1) (foil.py:157).

The reader refuses what it does not know, with the key and the value: a `Version` other than 3,
a law whose count does not fit the clamped cubic rule, a law whose breaks do not cover the
rondure, `IsSectionFlipped` true, a `RotationAboutRondure` other than 0, a `SectionID` out of
the range of `Sections`. It does not guess a rule. It does not read `Structure`, `Polar`,
`iDefaultShape` and `iBearingElement`.

The names of the file (foil, element, section) are data: the reader keeps them as they are. A
file whose `Name` is empty (`""`) takes the stem of its file name.

The second part of the module cuts placed elements into sections (`GombocPiece`,
`GombocSurface`, `GombocCut`): it was the private code of `vessels/minipoc/define.py`.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_type, check_vec3, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.airfoil import Airfoil, Points
from hydrosandbox.definition.parts import Vec3
from hydrosandbox.errors import InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.mesh.import_report import SourceFile

__all__ = [
    "GombocCut",
    "GombocElement",
    "GombocFoil",
    "GombocPiece",
    "GombocSection",
    "GombocShape",
    "GombocSpline",
    "GombocStations",
    "GombocSurface",
    "clamped_bspline",
    "leading_edge_body",
    "loft_chord_parameter",
    "read_foil",
    "shape_at",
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


def clamped_bspline(
    control: ArrayLike, breaks: ArrayLike, t: ArrayLike, degree: int = DEGREE
) -> NDArray[np.float64]:
    """A clamped B-spline evaluated at `t`, by de Boor's algorithm.

    The knot vector is `[b0] * degree + breaks + [b_last] * degree`, so the curve starts at the
    first control value and ends at the last. `breaks` increase strictly. `control` is `(n,)` or
    `(n, d)` with n = len(breaks) + degree - 1. Each t is in [b0, b_last]; t = b_last is the
    end of the last span. The result has the shape `t.shape + control.shape[1:]`.
    """
    site = caller_site()
    owner = "clamped B-spline"
    if isinstance(degree, bool) or not isinstance(degree, int) or degree < 1:
        raise refused(owner, f"degree={degree!r} must be an integer >= 1", site, field="degree")
    c = np.asarray(control, dtype=float)
    b = np.asarray(breaks, dtype=float)
    x = np.asarray(t, dtype=float)
    if c.ndim not in (1, 2) or c.shape[0] < 1:
        raise refused(owner, f"control of shape {c.shape}, give (n,) or (n, d)", site)
    fault = _spline_fault(c.shape[0], b, degree)
    if fault is not None:
        raise refused(
            owner, fault, site, field="control", count=c.shape[0], needed=b.size + degree - 1
        )
    if not np.isfinite(c).all():
        raise refused(owner, "a control value is not finite", site, field="control")
    flat = x.reshape(-1)
    bad = np.flatnonzero(~np.isfinite(flat) | (flat < b[0]) | (flat > b[-1]))
    if bad.size:
        value = float(flat[bad[0]])
        raise refused(
            owner,
            f"t={value!r} is outside [{b[0]:g}, {b[-1]:g}] or not finite",
            site,
            field="t",
            value=value,
        )
    return _de_boor(c, b, flat, degree).reshape(x.shape + c.shape[1:])


def _de_boor(
    control: NDArray[np.float64], breaks: NDArray[np.float64], t: NDArray[np.float64], p: int
) -> NDArray[np.float64]:
    """De Boor's algorithm for each t at once. The inputs are checked."""
    knots = np.concatenate([np.full(p, breaks[0]), breaks, np.full(p, breaks[-1])])
    n = control.shape[0]
    points = control.reshape(n, -1)
    # The span k of each t: knots[k] <= t < knots[k + 1], with k in [p, n - 1].
    k = np.clip(np.searchsorted(knots, t, side="right") - 1, p, n - 1)
    d = np.stack([points[k - p + j] for j in range(p + 1)], axis=1)  # (m, p + 1, dim)
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            i = k - p + j
            alpha = ((t - knots[i]) / (knots[i + p + 1 - r] - knots[i]))[:, None]
            d[:, j] = (1.0 - alpha) * d[:, j - 1] + alpha * d[:, j]
    return d[:, p].reshape((t.size, *control.shape[1:]))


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

    def at(self, t: ArrayLike) -> NDArray[np.float64]:
        """The value of the law at each t."""
        return clamped_bspline(self.control, self.breaks, t, DEGREE)


# Records


@dataclass(frozen=True, eq=False)
class GombocStations:
    """The laws of one element at n values of t, in the axes of the file (x forward, y to port,
    z up), in metres and radians. Read-only arrays.

    - `t` (n,): the span parameter.
    - `quarter_chord_yz` (n, 2): y and z of the quarter-chord curve (the rondure).
    - `chord_m` (n,): the chord.
    - `sweep_m` (n,): the x of the quarter chord.
    - `twist_rad` (n,): the twist.
    - `section_id` (n,): the index of the section in `sections_of[element name]`.
    """

    t: NDArray[np.float64]
    quarter_chord_yz: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    sweep_m: NDArray[np.float64]
    twist_rad: NDArray[np.float64]
    section_id: NDArray[np.int64]

    def __post_init__(self) -> None:
        for name in ("t", "quarter_chord_yz", "chord_m", "sweep_m", "twist_rad"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))
        object.__setattr__(self, "section_id", _read_only(self.section_id, np.int64))
        n = self.t.shape[0] if self.t.ndim == 1 else -1
        shapes = {
            "t": (self.t.shape, (n,)),
            "quarter_chord_yz": (self.quarter_chord_yz.shape, (n, 2)),
            "chord_m": (self.chord_m.shape, (n,)),
            "sweep_m": (self.sweep_m.shape, (n,)),
            "twist_rad": (self.twist_rad.shape, (n,)),
            "section_id": (self.section_id.shape, (n,)),
        }
        for name, (shape, needed) in shapes.items():
            if shape != needed:
                raise refused(
                    "Gomboc stations",
                    f"{name} has shape {shape}, give {needed}",
                    caller_site(),
                    field=name,
                )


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
    mirror has the same laws; `leading_edge_body(..., mirror_y=True)` gives its points.
    """

    name: str
    reflected_name: str | None
    rondure: GombocSpline
    chord: GombocSpline
    sweep: GombocSpline
    twist: GombocSpline
    section_id: GombocSpline

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc element {self.name!r}"
        if not isinstance(self.name, str) or not self.name:
            raise refused(owner, "the name is not a text with a character", site, field="name")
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

    def station(self, t: ArrayLike) -> GombocStations:
        """The laws at each t (a number or a 1-D sequence), in the axes of the file."""
        values = np.atleast_1d(np.asarray(t, dtype=float))
        site = caller_site()
        owner = f"Gomboc element {self.name!r}"
        if values.ndim != 1:
            raise refused(owner, f"t of shape {values.shape} is not 1-D", site, field="t")
        low, high = (float(v) for v in self.rondure.breaks[[0, -1]])
        bad = np.flatnonzero(~np.isfinite(values) | (values < low) | (values > high))
        if bad.size:
            value = float(values[bad[0]])
            reason = "is not finite" if not math.isfinite(value) else "is outside"
            raise refused(
                owner,
                f"t={value!r} {reason} the rondure [{low:g}, {high:g}]",
                site,
                field="t",
                value=value,
            )
        return GombocStations(
            t=values,
            quarter_chord_yz=self.rondure.at(values),
            chord_m=self.chord.at(values),
            sweep_m=self.sweep.at(values),
            twist_rad=self.twist.at(values),
            section_id=np.rint(self.section_id.at(values)).astype(np.int64),
        )


@dataclass(frozen=True, eq=False)
class GombocFoil:
    """A `.foil` file: its name, its elements in the order of the file, the sections of each
    element (by element name; a station's `section_id` indexes them) and the file it came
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


# Leading edge in body axes


def leading_edge_body(
    stations: GombocStations, origin_m: Vec3, mirror_y: bool = False
) -> NDArray[np.float64]:
    """The leading-edge points (n, 3) in body axes (x forward, y starboard, z down).

    The point of the file (sweep + chord / 4, y, z) goes to body (x, -y, -z). With `mirror_y`,
    the body y changes sign (the mirror about the plane y = 0 of the file). Then `origin_m`,
    the body position of the origin of the file, is added.
    """
    site = caller_site()
    owner = "leading_edge_body"
    origin = np.array(check_vec3(owner, "origin_m", origin_m, site))
    check_type(owner, "mirror_y", mirror_y, bool, site)
    check_type(owner, "stations", stations, GombocStations, site)
    y, z = stations.quarter_chord_yz[:, 0], stations.quarter_chord_yz[:, 1]
    x = stations.sweep_m + 0.25 * stations.chord_m
    body = np.column_stack([x, y if mirror_y else -y, -z])
    return body + origin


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

    # Flags whose other value has no rule in the reader.
    flipped = file.get(raw, "IsSectionFlipped", at, name)
    if flipped is not False:
        raise file.refused(
            f"{at}.IsSectionFlipped", flipped, "is not false; the reader has no rule for it", name
        )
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


# Cut: sections of placed elements
#
# Body axes: x forward, y starboard, z down. A piece places one element of a file on the craft;
# a surface is the pieces of one lifting part, in the order of its span coordinate.


_SOLVE_STEPS = 80
"""Bisection steps to find the span parameter t of a span coordinate: 2^-80 of the range of t."""

_TANGENT_STEP = 1e-6
"""The step of t of the central difference that gives the lateral direction."""

_X_AXIS = cast(NDArray[np.float64], _read_only((1.0, 0.0, 0.0), np.float64))


class GombocPiece(NamedTuple):
    """One `.foil` element on the craft: the body position of the origin of its file, and the
    mirror in y, made before the move (as `leading_edge_body`)."""

    element: GombocElement
    origin_m: Vec3
    mirror_y: bool = False

    def mirrored(self) -> GombocPiece:
        """The same element mirrored about the plane y = 0 of the body."""
        x, y, z = self.origin_m
        return GombocPiece(self.element, (x, -y, z), not self.mirror_y)


@dataclass(frozen=True, eq=False)
class GombocCut:
    """Sections of a surface at n places: leading edge (n, 3), chord (n,), twist (n,) and
    lateral direction (n, 3), body axes. Read-only arrays."""

    le_m: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    twist_rad: NDArray[np.float64]
    lateral: NDArray[np.float64]

    def __post_init__(self) -> None:
        for name in ("le_m", "chord_m", "twist_rad", "lateral"):
            object.__setattr__(self, name, _read_only(getattr(self, name), np.float64))

    def points(self, xy: ArrayLike) -> NDArray[np.float64]:
        """The points (n, k, 3) of the shape `xy` (k, 2), unit chord, at each section: leading
        edge + chord (x c + y u), with c the chord direction turned by the twist (right-hand
        about the lateral direction m) and u = c x m the upper side."""
        unit = np.asarray(xy, dtype=np.float64)
        cos, sin = np.cos(self.twist_rad)[:, None], np.sin(self.twist_rad)[:, None]
        c = -_X_AXIS * cos + np.cross(self.lateral, -_X_AXIS) * sin
        u = np.cross(c, self.lateral)
        shape = unit[None, :, 0, None] * c[:, None, :] + unit[None, :, 1, None] * u[:, None, :]
        return self.le_m[:, None, :] + self.chord_m[:, None, None] * shape


@dataclass(frozen=True)
class GombocSurface:
    """A lifting surface of the source: the placed elements that make it, one section shape,
    and the turn of each section about its quarter chord (an incidence, radians).

    `axis` is the body axis of the span coordinate: 1 (y) for a foil, listed port to starboard,
    and 2 (z) for a strut, listed top to foot. The span coordinate increases along the part. The
    span coordinate of an element must change monotonically with t (the bisection of `cut`
    needs it).
    """

    name: str
    pieces: tuple[GombocPiece, ...]
    axis: int
    section: GombocSection
    incidence_rad: float = 0.0

    def __post_init__(self) -> None:
        site = caller_site()
        owner = f"Gomboc surface {self.name!r}"
        pieces = tuple(self.pieces)
        if not pieces:
            raise refused(owner, "it has no piece", site, field="pieces")
        for piece in pieces:
            check_type(owner, "piece", piece, GombocPiece, site)
        if type(self.axis) is not int or self.axis not in (1, 2):
            raise refused(
                owner, f"axis={self.axis!r} must be 1 (y, a foil) or 2 (z, a strut)", site,
                field="axis",
            )
        check_type(owner, "section", self.section, GombocSection, site)
        object.__setattr__(self, "pieces", pieces)

    def mirrored(self, name: str) -> GombocSurface:
        """This surface mirrored about the plane y = 0 of the body."""
        pieces = tuple(piece.mirrored() for piece in self.pieces)
        return GombocSurface(name, pieces, self.axis, self.section, self.incidence_rad)

    def range_m(self) -> tuple[float, float]:
        """The smallest and the largest span coordinate of the surface."""
        ends = [
            float(v)
            for piece in self.pieces
            for v in _span(piece, _t_ends(piece))[:, self.axis]
        ]
        return min(ends), max(ends)

    def cut(self, values: Sequence[float] | NDArray[np.float64]) -> GombocCut:
        """The sections of the surface at the span coordinates `values`. Each value is on one
        piece (on the first one when it is at the joint of two pieces); its t is found by
        bisection."""
        values = np.asarray(values, dtype=np.float64)
        le, lateral = np.zeros((values.size, 3)), np.zeros((values.size, 3))
        chord, twist = np.zeros(values.size), np.zeros(values.size)
        done = np.zeros(values.size, dtype=bool)
        for piece in self.pieces:
            low, high = _t_ends(piece)
            ends = _span(piece, np.array([low, high]))[:, self.axis]
            tol = 1e-12 * max(1.0, float(np.max(np.abs(ends))))
            here = ~done & (values >= ends.min() - tol) & (values <= ends.max() + tol)
            if not here.any():
                continue
            t = np.clip(_solve_t(piece, self.axis, values[here]), low, high)
            le[here], chord[here], twist[here], lateral[here] = self._at_t(piece, t)
            done |= here
        if not done.all():
            missing = values[~done].tolist()
            raise refused(
                f"Gomboc surface {self.name!r}",
                f"no element at the span coordinate(s) {missing}",
                caller_site(),
                surface=self.name,
                values=missing,
            )
        return GombocCut(le, chord, twist, lateral)

    def cut_at_t(self, piece: int, t: ArrayLike) -> GombocCut:
        """The sections of `pieces[piece]` at the span parameters `t` (a number or a 1-D
        sequence, in the range of the rondure of its element). The same rule as `cut`, with no
        bisection."""
        owner = f"Gomboc surface {self.name!r}"
        if isinstance(piece, bool) or not isinstance(piece, int) or not (
            0 <= piece < len(self.pieces)
        ):
            raise refused(
                owner,
                f"piece {piece!r} is not an index of its {len(self.pieces)} pieces",
                caller_site(),
                field="piece",
            )
        values = np.atleast_1d(np.asarray(t, dtype=np.float64))
        return GombocCut(*self._at_t(self.pieces[piece], values))

    def mid_distance(self, values: Sequence[float] | NDArray[np.float64]) -> NDArray[np.float64]:
        """For each segment between two span coordinates of `values`, the largest distance
        between the mean of its two end sections and the source section at its middle, at the
        chordwise parameter of the loops of the default loft (`loft_chord_parameter`), on the
        base shape of `section`. For a part with no bend made of these sections, this is the
        distance of its loft to the source at its mid station (the on-surface distance of the
        import report): the loft is ruled between two sections, point to point."""
        values = np.asarray(values, dtype=np.float64)
        xy = self.section.base_xy()
        ends = self.cut(values)
        middle = self.cut(0.5 * (values[:-1] + values[1:]))
        largest = np.zeros(values.size - 1)
        for shape in shape_at(xy, loft_chord_parameter()):
            points, mid = ends.points(shape), middle.points(shape)
            gap = np.linalg.norm(0.5 * (points[:-1] + points[1:]) - mid, axis=-1).max(axis=1)
            largest = np.maximum(largest, gap)
        return largest

    def _at_t(self, piece: GombocPiece, t: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """Leading edge, chord, twist and lateral direction of `piece` at each t."""
        stations = piece.element.station(t)
        if np.any(stations.twist_rad != 0.0):
            raise refused(
                f"Gomboc surface {self.name!r}",
                f"element {piece.element.name!r} has a twist that is not 0; the cut has no rule "
                "for the twist of a .foil element",
                caller_site(),
                element=piece.element.name,
            )
        # The lateral direction: the tangent of the quarter-chord curve, in the (y, z) plane,
        # turned so that the span coordinate increases.
        low, high = _t_ends(piece)
        ahead = _span(piece, np.clip(t + _TANGENT_STEP, low, high))
        behind = _span(piece, np.clip(t - _TANGENT_STEP, low, high))
        tangent = ahead - behind
        tangent[:, 0] = 0.0
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        tangent *= np.sign(tangent[:, self.axis])[:, None]
        edge = _span(piece, t)
        if self.incidence_rad != 0.0:
            # Turn about the quarter chord: the quarter-chord point stays (as the old plant,
            # fcs-sandbox2 cad/wings.py:69-98).
            quarter = edge - 0.25 * stations.chord_m[:, None] * _X_AXIS
            angle = self.incidence_rad
            turned = -_X_AXIS * math.cos(angle) + np.cross(tangent, -_X_AXIS) * math.sin(angle)
            edge = quarter - 0.25 * stations.chord_m[:, None] * turned
        twist = np.full(t.size, self.incidence_rad)
        return edge, np.array(stations.chord_m), twist, tangent


def _t_ends(piece: GombocPiece) -> NDArray[np.float64]:
    """The first and the last t of the rondure of the element of `piece`."""
    return np.array(piece.element.rondure.breaks[[0, -1]], dtype=np.float64)


def _span(piece: GombocPiece, t: NDArray[np.float64]) -> NDArray[np.float64]:
    """The leading edge of `piece` at each t (no incidence), body axes (n, 3)."""
    return leading_edge_body(piece.element.station(t), piece.origin_m, piece.mirror_y)


def _solve_t(piece: GombocPiece, axis: int, values: NDArray[np.float64]) -> NDArray[np.float64]:
    """The t of each span coordinate of `values` on `piece`, by bisection. The span coordinate
    must change monotonically with t."""
    t_low, t_high = (float(v) for v in _t_ends(piece))
    ends = _span(piece, np.array([t_low, t_high]))[:, axis]
    rising = ends[1] > ends[0]
    low, high = np.full(values.size, t_low), np.full(values.size, t_high)
    for _ in range(_SOLVE_STEPS):
        middle = 0.5 * (low + high)
        below = _span(piece, middle)[:, axis] < values
        ahead = below if rising else ~below
        low, high = np.where(ahead, middle, low), np.where(ahead, high, middle)
    return 0.5 * (low + high)


def loft_chord_parameter(around: int = 40) -> NDArray[np.float64]:
    """The chordwise parameter s of the loops of `loft(part, around=around)`
    (`hydrosandbox.mesh.loft`): cosine spacing from 0 at the leading edge to 1 at the trailing
    edge, `around / 2 + 1` values. The default is the default of `loft`."""
    m = around // 2
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0
    return s


def shape_at(xy: ArrayLike, s: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The upper and the lower points (k, 2) of the shape `xy` (Selig order) at the chordwise
    parameter `s`: x = x_le + s (1 - x_le), y by linear interpolation on each side."""
    points = np.asarray(xy, dtype=np.float64)
    fraction = np.asarray(s, dtype=np.float64)
    lead = int(np.argmin(points[:, 0]))
    upper, lower = points[: lead + 1][::-1], points[lead:]
    x = points[lead, 0] + fraction * (1.0 - points[lead, 0])
    return (
        np.column_stack([x, np.interp(x, upper[:, 0], upper[:, 1])]),
        np.column_stack([x, np.interp(x, lower[:, 0], lower[:, 1])]),
    )
