"""The spline kind of shape: a lifting part made from the laws of a Gomboc `.foil` file (design
6.1, 7.2; stage 3, Task 3).

`hs.FoilFile(path, at_m)` reads a `.foil` file as it is (`hydrosandbox.importers.gomboc`).
`file.foil(name, elements, ...)` and `file.strut(name, elements, ...)` give a `hs.Foil` and a
`hs.Strut` with a shape source of kind `"foil_file"` (`FoilSource`). Its shape (`SplineShape`)
follows the laws of the elements, with no cut to sections.

The axes. The axes of a `.foil` file are fixed by the format: x forward, y to port, z up (the
axes of the Gomboc frame; `hydrosandbox.importers.gomboc`). A point `p` of the file is at the
body point `diag(1, -1, -1) p + at_m`, with `at_m` in body axes. The mirror of an element (the
reflection that the file names, `DuplicatedAndReflectedName`) first changes the sign of the y of
the file. `at_m` is where the origin of the file is, in the axes of the craft file: when the
craft file is in other axes, the turn of the craft turns `at_m` to body axes
(`FoilSource.to_body_axes`); the laws of the file need no turn, because their axes are fixed.
Before that turn (a part that is not in a craft in other axes), the shape reads `at_m` as body
axes. This rule is not the rule of an `hs.Placement` (`hydrosandbox.placement`, ruling X11 of
stage 3): the axes of a placement are against the axes of the craft file, so a craft turns them;
the axes of a `.foil` file are fixed by the format against the boat, so a craft does not.

The shape of a part (`SplineShape`), for the elements in the order of the span:

- The quarter-chord point of an element at its parameter `t` is `(sweep, y, z)` of the file;
  the leading edge of the file is `(sweep + chord / 4, y, z)` (`hydrosandbox.importers.gomboc`).
- The lateral direction `m` is the unit tangent of the quarter-chord curve in the (y, z) plane
  (the rondure), in the direction of the span, in body axes: the tangent of the leading-edge
  line of the file with its x removed, as the typed rule defines the lateral direction of a
  segment (`hydrosandbox.definition.typed_shape`). It comes from the exact derivative of the
  law. `u0 = (-X) x m` is the upper side of a section with no twist. So the upper side of a
  foil follows the order of its elements: list a foil from port to starboard to have its upper
  side up, as a typed foil (`hydrosandbox.definition.parts`). The lateral direction does not
  change with the incidence (ruling X5, `SplineShape`).
- The twist law of each element must be zero (ruling W11): no file here says how Gomboc
  applies it. A foil has an incidence `a` (`incidence_deg`), applied to each section of each
  element about its quarter-chord point, as the twist of the typed rule: the chord direction is
  `d = -X cos(a) + (m x -X) sin(a)` (right-hand about `m`; a positive incidence moves the
  trailing edge toward the lower side), and the quarter-chord point stays. So the leading edge
  of the part is `E = Q - (c / 4) d`, with `Q` the quarter-chord point. This is the rule of
  `GombocSurface` of stage 2 (the turn of each section about its quarter chord; the oracle of
  the tests, `tests/importers/gomboc_surface.py`), and the ruling W11 ("for each element about
  its quarter-chord line, as Gomboc's `SpanwiseElementRotation`"). A strut has no incidence.
- A point of the section at `(x, y)` of the airfoil (unit chord) is
  `E + c [(x cos(a) + y sin(a)) (-X) + (y cos(a) - x sin(a)) u0]`: the typed rule with a mitre
  scale of 1 and no shear (a spline has no mitre: each place has its own section plane).
- `eta` is the fraction of the arc length of the leading-edge line `E` of the part (design 6.1),
  over the elements joined end to end. The length of each knot piece of an element (the union
  of the breaks of its rondure, chord and sweep laws) is a Gauss-Legendre sum with 16 points on
  the exact speed `|dE/dt|`; the inverse (`t` of an arc length) is a Newton iteration on that
  sum, inside the knot piece.
- An element runs against the span (its `t` decreases along the span) when its end at `t = 1`
  meets the element before it, or the element after it meets its end at `t = 0`. A part of one
  element always runs from its `t = 0` end to its `t = 1` end: only the order of the elements
  of a part can show that an element is reversed. Two neighbour elements whose leading edges do
  not meet within `joint_gap_m` (default `JOINT_M`) are refused.
- The flag `IsSectionFlipped` (rule 1 of the POC craft design, 6.1;
  `GombocElement.section_flipped`). No document of Gomboc states its meaning; the evidence
  (design 4.2) is that Gomboc sets it on an element whose span runs against the order of its
  part. HS finds that direction from the ends, and the upper side follows the order of the
  elements, so a reversed element needs no mirror: the flag changes nothing in the shape. A
  flagged element is accepted only when it runs against the span order of a part of 2 or more
  elements and it is not a reflection. Else it is refused, in this order of the checks: a
  reflection of a flagged element (no evidence tells what the flag means there), a part of one
  element (it always runs with its span), an element that runs with the span order. An element
  that runs against the span with the flag false is accepted, as before.
- Ruling X4: at the joint of two elements the shape must be continuous. A joint where the two
  lateral directions differ (a component difference above `SAME_LATERAL`: a kink of the
  dihedral), where the two chords differ by more than `JOINT_M`, or where the leading edges or
  the trailing edges of the part are more than `JOINT_M` apart, is refused. The chord direction
  and the upper side of a section follow from the lateral direction and the one incidence of
  the part (the twist law is zero, W11), so they are continuous when the lateral direction is.
  No source gives a rule to join two sections in different planes (the source of the Gomboc
  engine is not here; a mitre as the typed kind has needs a blend rule that no source gives),
  so the file must be cut into two parts or changed. The slope of the sweep or the chord law
  can change at a joint: the leading-edge line then turns in the plane of x and the lateral
  direction, and the surface stays continuous.
- A declared tolerance at the joints (rule 2 of the POC craft design, 6.2). A real file can
  have joints that are not exact: the POC aft file has its two elevator halves 1.26e-5 m apart
  at 0.0304 degrees. A part can declare `joint_gap_m` (in place of `JOINT_M`: the largest
  distance of the leading edges, of the trailing edges and the largest difference of the
  chords) and `joint_angle_deg` (in place of the component test of `SAME_LATERAL`: the largest
  turn of the lateral direction, the `atan2` of the two unit directions; the turn of the upper
  side has the same limit). At their defaults (`JOINT_M` and 0.0) the rule is the strict rule
  above, with the same refusal texts. At a permitted joint the shape does what it does at each
  break: each call at the `eta` of the break gives the value of the element after it, with no
  blend. So the step of the shape at the break is not larger than the declared values. The node
  line of the lattice at such a joint (`SplineShape.node_surface`; Denis 2026-12-21, POC craft
  design 6.2) is a mesh rule with no source: of a part with `n` elements, the joint `j` (from 1
  to `n - 1` in the order of the span, between the elements `j` and `j + 1`) takes the element
  before it when `2 j > n`, else the element after it. So each joint that is not the middle
  joint takes the element on the side of the middle of the part, and a part that is a mirror
  about its middle gets a mirror lattice. The middle joint of an even count (`2 j = n`) keeps the
  element after it. The rule counts elements to find the side and has no threshold in `eta` for
  the side: the middle joint of the POC wing is at `eta` 0.5000036, so a rule on `eta > 0.5` would
  be decided by 3.6e-6. A node line is AT a joint when its `eta` is within `SAME_ETA` of the
  joint: the lattice merges two hard points nearer than that into one and can keep a flap end in
  place of the joint (final review of the POC craft, Important 1). There is no blend: the node
  line has the value of the one element at its end. So at such a joint the node line and the
  shape can differ by the declared values (0.52 mm of chord on the POC wing). A part with no
  declared tolerance does not change: its node lines are its shape. With an incidence `a`, a
  permitted angle `g` also moves the two leading edges apart by `(c / 4) sin(a) 2 sin(g / 2)`:
  that joint then needs `joint_gap_m` too. A permitted angle makes a corner that the loft and
  the gate `normals` count as bent (`SplineShape.corners`).
  Each joint above the strict values gives one build note (`SplineShape.build_notes`), with
  the measured values (`SplineShape.joint_measures`): not a warning and not a health line. A
  value above a declared tolerance is refused, with the measured value and the argument.
- The airfoil at a place is the section of the file at the rounded section index (`SectionID`),
  as the file gives it: it changes in steps, with no mix (`AirfoilRun(..., step=True)`, ruling
  W14). The airfoil of a section is its shape whose flap angle is nearest 0
  (`GombocSection.base`).

The read of a file is kept in memory by the SHA-256 of its bytes (design 6.7), for at most
`KEPT_FILES` files: a second `hs.FoilFile` of the same bytes reads the bytes and their hash, and
does not parse them again.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import itertools
import math
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from types import MappingProxyType
from typing import Any, Self, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_positive, check_real, check_vec3, owner_text, refused
from hydrosandbox._site import absolute_path, caller_folder, caller_site, files_from_hint
from hydrosandbox.axes import Axes, turn_of
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.axes import turn_vector
from hydrosandbox.definition.parts import Flap, Foil, Joint, Mount, Strut, Vec3
from hydrosandbox.definition.shape import (
    AirfoilRun,
    Break,
    Corner,
    Element,
    Shape,
    Station,
)
from hydrosandbox.definition.source import ShapeSource
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys, nearest
from hydrosandbox.importers.gomboc import (
    DEGREE,
    GombocElement,
    GombocFoil,
    GombocSection,
    GombocSpline,
    read_foil,
)
from hydrosandbox.mesh.lattice import SAME_ETA

__all__ = ["JOINT_M", "KEPT_FILES", "SAME_LATERAL", "FoilFile", "FoilSource", "JointMeasure",
           "SplineShape", "parse_count"]

JOINT_M = 1e-9
"""Two neighbour elements meet when the leading edges of their ends are nearer than this (m)
(design 6.1). Also the largest difference of their chords and of their trailing edges at the
joint (ruling X4). Round-off only. The default of `joint_gap_m` of a part: a part can declare a
larger value (module docstring)."""

SAME_LATERAL = 1e-12
"""Two neighbour elements have one lateral direction at their joint when each component of the
two unit lateral directions differs by this value or less (ruling X4). It is the value of
`_STRAIGHT` of `hydrosandbox.mesh.loft` (the loft has no bend where the two lateral directions
differ by this value or less); a test keeps the two values equal. Round-off only. Do not use a
cosine for this test: a cosine within 1e-12 of 1 lets a turn of 1.4e-6 rad through. The test of
a part with `joint_angle_deg` 0.0 (the default); a part with a larger value has the angle test in
place of this one (module docstring)."""

KEPT_FILES = 16
"""The reads of `.foil` files that the memory keeps, by the SHA-256 of their bytes (design 6.7)."""

_GAUSS_POINTS = 16
"""The points of the Gauss-Legendre sum on each knot piece (inventory B.3: equal to the sum with
64 points within 2.2e-16 m on the MiniPOC elements)."""

_ARC_SAMPLES = 32
"""The steps of `t` of each knot piece where `_Arc` keeps the arc length and the speed: the start
of the Newton iteration of the inverse."""

_NEWTON_STEPS = 40
"""The most Newton steps of the inverse of the arc length. It stops when a step is below
`_NEWTON_TOL`; 2 or 3 steps are usual."""

_NEWTON_TOL = 1e-12
"""The Newton iteration of the arc length stops after a step of `t` below this fraction of the
range of `t` of the element. The convergence is quadratic, so the error after that step is near
the square of it: round-off."""

_SAME_DISTANCE_M = 1e-9
"""Two ends of an element are at one distance from the plane y = 0 when their distances differ
by less than this (m) (ruling W10). Round-off only."""

_SPAN_M = 1e-9
"""A flap range `span_m` that ends beyond the end of its element by less than this length (m)
ends at the end of the element. Round-off only."""

_SHA256 = re.compile(r"[0-9a-f]{64}")


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


_X = _read_only([1.0, 0.0, 0.0])
"""The body x axis. Read-only."""

_NODES, _WEIGHTS = (_read_only(values) for values in np.polynomial.legendre.leggauss(_GAUSS_POINTS))
"""The Gauss-Legendre points on [-1, 1] and their weights. Read-only."""


# The memory of the reads


@dataclass(frozen=True)
class _Ticket:
    """The key of a read in the memory: the SHA-256 of the bytes. `path` (not in the key) is
    where the bytes are, for a read that is not kept."""

    sha256: str
    path: str = field(compare=False)


@functools.lru_cache(maxsize=KEPT_FILES)
def _parsed(ticket: _Ticket) -> GombocFoil:
    """The read of the file of `ticket`, kept by its SHA-256. A file whose bytes are not the
    bytes of the hash (it changed since the hash was made) is refused."""
    foil = read_foil(ticket.path)
    if foil.source.sha256 != ticket.sha256:
        raise InvalidDefinition(
            f"the .foil file {ticket.path} changed: the SHA-256 of its bytes is "
            f"{foil.source.sha256}, not {ticket.sha256}",
            data={"file": ticket.path, "sha256": foil.source.sha256, "expected": ticket.sha256},
        )
    return foil


def parse_count() -> int:
    """The count of the `.foil` files that the memory parsed in this process (a read that was
    not kept). A second `hs.FoilFile` of the same bytes does not add one."""
    return _parsed.cache_info().misses


# The source


def _element_names(owner: str, elements: object, site: str) -> tuple[str, ...]:
    """`elements` (one name or a sequence of names) as a tuple of names. Refuses no name, a
    value that is not a text, and a name that comes two times."""
    items: tuple[object, ...]
    if isinstance(elements, str):
        items = (elements,)
    elif isinstance(elements, Sequence):
        items = tuple(cast(Sequence[object], elements))
    else:
        raise refused(owner, f"elements={elements!r}: give an element name or a sequence of "
                      "element names, in the order of the span", site, field="elements")
    if not items:
        raise refused(owner, "elements is empty: give one element name or more", site,
                      field="elements")
    names: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item:
            raise refused(owner, f"elements: {item!r} is not an element name", site,
                          field="elements")
        if item in names:
            raise refused(owner, f"elements: the element {item!r} comes two times", site,
                          field="elements", element=item)
        names.append(item)
    return tuple(names)


def _tolerances(owner: str, gap_m: object, angle_deg: object, site: str) -> tuple[float, float]:
    """`joint_gap_m` and `joint_angle_deg` as floats (module docstring). Refuses a value that is
    not a finite number, a gap that is not above 0 and an angle below 0."""
    gap = check_positive(owner, "joint_gap_m", gap_m, site)
    angle = check_real(owner, "joint_angle_deg", angle_deg, site)
    if angle < 0.0:
        raise refused(owner, f"joint_angle_deg={angle:g} must be >= 0", site,
                      field="joint_angle_deg", value=angle)
    return gap, angle


@dataclass(frozen=True)
class JointMeasure:
    """The measured values at the joint of two neighbour elements of a spline part, after the
    incidence (`SplineShape.joint_measures`).

    - `before`, `after`: the names of the two elements, in the order of the span.
    - `edge_gap_m`: the distance of the two leading edges.
    - `chord_gap_m`: the difference of the two chords.
    - `trailing_gap_m`: the distance of the two trailing edges.
    - `angle_deg`: the turn of the lateral direction (the `atan2` of the two unit directions), in
      degrees.
    """

    before: str
    after: str
    edge_gap_m: float
    chord_gap_m: float
    trailing_gap_m: float
    angle_deg: float


@dataclass(frozen=True)
class FoilSource(ShapeSource, kind="foil_file"):
    """The shape source of a part made from the elements of a `.foil` file (ruling W6).

    - `path`: the path of the file as the craft file wrote it.
    - `sha256`: the SHA-256 of the bytes of the file.
    - `elements`: the names of the elements, in the order of the span (a reflection by the name
      that the file gives it).
    - `at_m`: the place of the origin of the file (module docstring, "The axes").
    - `incidence_deg`: the incidence of a foil (module docstring); 0 for a strut.
    - `joint_gap_m`: the largest distance of the leading edges and of the trailing edges and the
      largest difference of the chords at a joint of two elements (module docstring). A finite
      number above 0; default `JOINT_M`.
    - `joint_angle_deg`: the largest turn of the lateral direction at a joint, in degrees. A
      finite number, 0 or more; default 0.0, the strict test of `SAME_LATERAL`. No upper limit
      for the two values: no source gives one.
    - `located`: where the bytes were read (an absolute path), for a read that the memory does
      not keep. Not in equality, the hash, the document or an id. A source from a document gets
      it from the folder that `hs.Project.load` gives (`files_from`,
      `hydrosandbox.definition.source.read_from`); with no folder it is empty: `path` from the
      current folder. `hs.Reference` has
      the same field (`hydrosandbox._site.absolute_path` makes both).
    - `declared_at`: the declaration site (`ShapeSource`).

    The document holds `path`, `sha256` and the values `elements`, `at_m`, `incidence_deg`;
    not the laws (ruling W6). Each of these keys is always in the document. `joint_gap_m` and
    `joint_angle_deg` are in the document only when they are not at their defaults, so the
    document and the ids of a part at the defaults do not change.
    """

    path: str
    sha256: str
    elements: tuple[str, ...]
    at_m: tuple[float, float, float]
    incidence_deg: float = 0.0
    joint_gap_m: float = JOINT_M
    joint_angle_deg: float = 0.0
    located: str = field(default="", compare=False, repr=False)
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False,
                             kw_only=True)

    def __post_init__(self) -> None:
        site = self.declared_at
        owner = "the .foil source"
        if not isinstance(self.path, str) or not self.path:
            raise refused(owner, f"path={self.path!r} is not a path", site, field="path")
        if not isinstance(self.sha256, str) or _SHA256.fullmatch(self.sha256) is None:
            raise refused(owner, f"sha256={self.sha256!r} is not 64 hex digits", site,
                          field="sha256")
        object.__setattr__(self, "elements", _element_names(owner, self.elements, site))
        object.__setattr__(self, "at_m", check_vec3(owner, "at_m", self.at_m, site))
        incidence = check_real(owner, "incidence_deg", self.incidence_deg, site)
        object.__setattr__(self, "incidence_deg", incidence)
        gap, angle = _tolerances(owner, self.joint_gap_m, self.joint_angle_deg, site)
        object.__setattr__(self, "joint_gap_m", gap)
        object.__setattr__(self, "joint_angle_deg", angle)
        if not isinstance(self.located, str):
            raise refused(owner, f"located={self.located!r} is not a path", site,
                          field="located")

    def values(self) -> Mapping[str, Any]:
        """The elements, the place and the incidence, as plain data; then each joint tolerance
        that is not at its default."""
        values: dict[str, Any] = {"elements": list(self.elements), "at_m": list(self.at_m),
                                  "incidence_deg": self.incidence_deg}
        if self.joint_gap_m != JOINT_M:
            values["joint_gap_m"] = self.joint_gap_m
        if self.joint_angle_deg != 0.0:
            values["joint_angle_deg"] = self.joint_angle_deg
        return values

    @classmethod
    def from_document(cls, path: str, sha256: str, values: Mapping[str, Any]) -> Self:
        """The source of a document. Refuses a key that is not one of the five values, and a
        missing one of the first three (the two joint tolerances are optional)."""
        required = ("elements", "at_m", "incidence_deg")
        optional = ("joint_gap_m", "joint_angle_deg")
        known = (*required, *optional)
        unknown = sorted(key for key in values if key not in known)
        missing = [key for key in required if key not in values]
        if unknown or missing:
            raise InvalidDefinition(
                f"the .foil source document has the unknown key(s) {unknown} and lacks "
                f"{missing}; its keys are {', '.join(known)} (joint_gap_m and "
                "joint_angle_deg when given)",
                data={"unknown": unknown, "missing": missing},
            )
        elements = values["elements"]
        at_m = values["at_m"]
        return cls(
            path,
            sha256,
            tuple(elements) if isinstance(elements, list) else elements,
            tuple(at_m) if isinstance(at_m, list) else at_m,
            values["incidence_deg"],
            values.get("joint_gap_m", JOINT_M),
            values.get("joint_angle_deg", 0.0),
        )

    def shape(self, owner: str, name: str, declared_at: str) -> Shape:
        """The spline shape of the part (`SplineShape`). A strut with an incidence is refused:
        a strut has none (ruling W11)."""
        if owner.startswith("strut ") and self.incidence_deg != 0.0:
            raise refused(owner, f"the .foil source has incidence_deg={self.incidence_deg:g}; "
                          "a strut has no incidence", declared_at, field="source")
        return SplineShape(self, owner, declared_at)

    def to_body_axes(self, axes: Axes) -> FoilSource:
        """This source with `at_m` turned from `axes` to body axes (`turn_vector`, index and
        sign). The laws of the file need no turn (module docstring)."""
        return dataclasses.replace(self, at_m=turn_vector(turn_of(tuple(axes)), self.at_m))

    def flap_hinge(self, shape: Shape, eta: tuple[float, float]) -> float:
        """The hinge of the section of the file over `eta` (`SplineShape.hinge_over`)."""
        return _spline(shape).hinge_over(eta)

    def flap_range(
        self, shape: Shape, span_m: tuple[tuple[str, tuple[float, float]], ...]
    ) -> tuple[float, float]:
        """The `eta` range of `span_m` (`SplineShape.span_range`, ruling W10)."""
        return _spline(shape).span_range(span_m)

    def read(self) -> GombocFoil:
        """The read of the file, from the memory (`located`, else `path` from the current
        folder). A read that is not kept and finds no file is refused with the folder that the
        path was read from (`files_from_hint`)."""
        file = self.located or absolute_path(self.path, None)
        try:
            return _parsed(_Ticket(self.sha256, file))
        except InvalidDefinition as error:
            if Path(file).is_file():
                raise
            raise InvalidDefinition(f"{error.message}{files_from_hint(self.path, file)}",
                                    data={**error.data, "located": file}) from None


def _spline(shape: Shape) -> SplineShape:
    if not isinstance(shape, SplineShape):
        raise InvalidDefinition(
            f"the .foil source got a shape of kind {type(shape).__name__}, not a spline shape",
            data={"kind": type(shape).__name__},
        )
    return shape


# The file


class FoilFile:
    """A Gomboc `.foil` file placed on a craft: `hs.FoilFile(path, at_m)`.

    - `path`: the path of the file. A relative path is from the folder of the Python file that
      calls `hs.FoilFile` (so a craft file can write `"assets/front.foil"`); a call with no file
      (an interactive line) takes the current folder. The source document holds the path as it
      is written.
    - `at_m`: where the origin of the file is, in the axes of the craft file (module docstring,
      "The axes"). The axes of the file are fixed by the format: x forward, y to port, z up.

    The read is kept in memory by the SHA-256 of the bytes (module docstring).
    `foil(name, elements, ...)` and `strut(name, elements, ...)` give the parts.
    """

    def __init__(self, path: str | os.PathLike[str], at_m: Vec3) -> None:
        site = caller_site()
        owner = "hs.FoilFile"
        if not isinstance(path, str | os.PathLike) or not os.fspath(path):
            raise refused(owner, f"path={path!r} is not a path", site, field="path")
        written = os.fspath(path)
        self._path = written
        self._at_m = check_vec3(owner, "at_m", at_m, site)
        self._located = absolute_path(written, caller_folder())
        if not Path(self._located).is_file():
            raise refused(owner, f"there is no file at {written!r} ({self._located})", site,
                          path=written, located=self._located)
        self._sha256 = hashlib.sha256(Path(self._located).read_bytes()).hexdigest()
        self._foil = _parsed(_Ticket(self._sha256, self._located))
        self.declared_at = site

    @property
    def path(self) -> str:
        """The path as it is written."""
        return self._path

    @property
    def at_m(self) -> tuple[float, float, float]:
        """The place of the origin of the file, in the axes of the craft file."""
        return self._at_m

    @property
    def sha256(self) -> str:
        """The SHA-256 of the bytes of the file."""
        return self._sha256

    @property
    def name(self) -> str:
        """The name of the foil of the file."""
        return self._foil.name

    @property
    def elements(self) -> tuple[str, ...]:
        """The names of the elements of the file, then the names of their reflections."""
        return self._foil.names()

    def __repr__(self) -> str:
        return f"FoilFile({self._path!r}, at_m={self._at_m})"

    def foil(
        self,
        name: str,
        elements: str | Sequence[str],
        *,
        incidence_deg: float = 0.0,
        flaps: Sequence[Flap] = (),
        on: Joint | Mount | None = None,
        ends_on: Mapping[str, Foil | Strut] | None = None,
        end_gap_m: Mapping[str, float] | None = None,
        joint_gap_m: float = JOINT_M,
        joint_angle_deg: float = 0.0,
    ) -> Foil:
        """A foil made from `elements` (the order of the span), with the incidence
        `incidence_deg` (module docstring) and its flaps. A flap with no hinge takes the hinge
        of the section of the file; a flap with `span_m` gives a range in metres along the
        leading-edge line of each element, from its end that is nearer to the plane y = 0 of
        the craft axes (ruling W10).

        List the elements from port to starboard. The upper side of the airfoil follows the
        order of the span, so the other order puts the upper side down (as a typed foil,
        `hydrosandbox.definition.parts`). A foil of one element always runs from the `t = 0`
        end of the element to its `t = 1` end: only the order of two elements or more can show
        that an element is reversed. An element with `IsSectionFlipped` true must run against
        the span order of a part of 2 or more elements, and it must not be a reflection (module
        docstring); the flag changes nothing in the shape.

        `joint_gap_m` and `joint_angle_deg`: the declared tolerance at the joints of the
        elements (module docstring; `FoilSource`). At their defaults the joints must be exact
        to round-off. Write the smallest round value above the measured value
        (`SplineShape.joint_measures`, or the value in the refusal), with the measured value in
        a comment: a value that is too large lets a real fault of the file through with a note
        only.

        `ends_on` and `end_gap_m`: the junctions of the foil and a stated length for a declared
        end (`hs.Foil`)."""
        site = caller_site()
        source = self._source(owner_text("foil", str(name)), elements, incidence_deg,
                              joint_gap_m, joint_angle_deg, site)
        return Foil(name, source=source, flaps=tuple(flaps), on=on, ends_on=ends_on,
                    end_gap_m=end_gap_m, declared_at=site)

    def strut(
        self,
        name: str,
        elements: str | Sequence[str],
        *,
        on: Joint | Mount | None = None,
        ends_on: Mapping[str, Foil | Strut] | None = None,
        end_gap_m: Mapping[str, float] | None = None,
        faired_ends: tuple[str, ...] = (),
        joint_gap_m: float = JOINT_M,
        joint_angle_deg: float = 0.0,
    ) -> Strut:
        """A strut made from `elements` (the order of the span). A strut has no incidence. A
        strut of one element always runs from the `t = 0` end of the element to its `t = 1`
        end: only the order of two elements or more can show that an element is reversed.
        `ends_on`, `end_gap_m`, `joint_gap_m` and `joint_angle_deg`: as for `foil`. `faired_ends`:
        as for `hs.Strut`."""
        site = caller_site()
        source = self._source(owner_text("strut", str(name)), elements, 0.0, joint_gap_m,
                              joint_angle_deg, site)
        return Strut(name, source=source, on=on, ends_on=ends_on, end_gap_m=end_gap_m,
                     faired_ends=faired_ends, declared_at=site)

    def _source(self, owner: str, elements: object, incidence_deg: object,
                joint_gap_m: object, joint_angle_deg: object, site: str) -> FoilSource:
        names = _element_names(owner, elements, site)
        for item in names:
            found = self._foil.find(item)
            if found is None:
                known = list(self._foil.names())
                near = nearest(item, known)
                hint = f"; did you mean {near}?" if near is not None else ""
                raise UnknownKeys(
                    f"{owner}: the file {self._path} has no element {item!r}{hint} (elements: "
                    f"{', '.join(known)}), declared at {site}",
                    data={"owner": owner, "unknown": [item], "nearest": near, "known": known,
                          "site": site},
                )
            _check_twist(owner, item, found[0], site)
        incidence = check_real(owner, "incidence_deg", incidence_deg, site)
        gap, angle = _tolerances(owner, joint_gap_m, joint_angle_deg, site)
        return FoilSource(self._path, self._sha256, names, self._at_m, incidence, gap, angle,
                          located=self._located, declared_at=site)


def _check_twist(owner: str, name: str, element: GombocElement, site: str) -> None:
    """Refuse a twist law that is not zero (ruling W11). A clamped B-spline is zero when each of
    its control values is zero."""
    if np.any(element.twist.control != 0.0):
        raise refused(
            owner,
            f"the element {name!r} has a twist law that is not zero (largest control value "
            f"{float(np.max(np.abs(element.twist.control))):.3g} rad); no file of Gomboc says "
            "how the twist law is applied, so the spline kind refuses it: set the twist law "
            "of the element to zero in the file, or make the part typed (hs.Foil or hs.Strut "
            "with hs.Section items)",
            site, field="elements", element=name,
        )


# Laws


@dataclass(frozen=True, eq=False)
class _Law:
    """A clamped B-spline with its knot vector, ready for de Boor on arrays of `t`."""

    knots: NDArray[np.float64]
    control: NDArray[np.float64]  # (n, d)
    degree: int

    @classmethod
    def of(cls, spline: GombocSpline) -> _Law:
        breaks = spline.breaks
        knots = np.concatenate((np.full(DEGREE, breaks[0]), breaks, np.full(DEGREE, breaks[-1])))
        control = spline.control.reshape(spline.control.shape[0], -1)
        return cls(_read_only(knots), _read_only(control), DEGREE)

    def derivative(self) -> _Law:
        """The derivative: a clamped B-spline of one degree less on the same breaks."""
        p, u, c = self.degree, self.knots, self.control
        n = c.shape[0]
        span = (u[p + 1 : p + n] - u[1:n])[:, None]
        return _Law(_read_only(u[1:-1]), _read_only(p * (c[1:] - c[:-1]) / span), p - 1)

    def at(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The value at each `t` (m, d), by de Boor's algorithm on all `t` at one time."""
        p, knots, points = self.degree, self.knots, self.control
        n = points.shape[0]
        k = np.clip(np.searchsorted(knots, t, side="right") - 1, p, n - 1)
        d = np.stack([points[k - p + j] for j in range(p + 1)], axis=1)
        for r in range(1, p + 1):
            for j in range(p, r - 1, -1):
                i = k - p + j
                alpha = ((t - knots[i]) / (knots[i + p + 1 - r] - knots[i]))[:, None]
                d[:, j] = (1.0 - alpha) * d[:, j - 1] + alpha * d[:, j]
        return d[:, p]


_POWER_OF_BEZIER = MappingProxyType({
    3: _read_only([[1, 0, 0, 0], [-3, 3, 0, 0], [3, -6, 3, 0], [-1, 3, -3, 1]]),
    2: _read_only([[1, 0, 0], [-2, 2, 0], [1, -2, 1]]),
    1: _read_only([[1, 0], [-1, 1]]),
})
"""The power coefficients in `u` of a Bezier curve of degree 1, 2 or 3 from its points (the rows:
the coefficient of `u^k`). Read-only."""


def _power(law: _Law, start: NDArray[np.float64], end: NDArray[np.float64]) -> NDArray[np.float64]:
    """The power coefficients (pieces, degree + 1, d) in `u = (t - a) / (b - a)` of `law` on each
    piece `[a, b]` (inside one knot span of the law). The Bezier points of a piece are the
    blossom of the law at `(a, .., a, b, .., b)` (de Boor's algorithm with one argument at each
    level); a law with equal control values (a derivative that is zero) gives zero
    coefficients exactly."""
    p, knots, points = law.degree, law.knots, law.control
    n = points.shape[0]
    k = np.clip(np.searchsorted(knots, start, side="right") - 1, p, n - 1)
    bezier = []
    for count in range(p + 1):  # `count` arguments b, the others a
        arguments = [start] * (p - count) + [end] * count
        d = np.stack([points[k - p + j] for j in range(p + 1)], axis=1)
        for r in range(1, p + 1):
            u = arguments[r - 1]
            for j in range(p, r - 1, -1):
                i = k - p + j
                alpha = ((u - knots[i]) / (knots[i + p + 1 - r] - knots[i]))[:, None]
                d[:, j] = (1.0 - alpha) * d[:, j - 1] + alpha * d[:, j]
        bezier.append(d[:, p])
    if p == 0:
        return np.stack(bezier, axis=1)
    return np.einsum("kj,pjd->pkd", _POWER_OF_BEZIER[p], np.stack(bezier, axis=1))


class _Table:
    """The laws of an element (the channels: y and z of the rondure, the chord, the sweep) as
    polynomials in `u = (t - a) / (b - a)` on each knot piece `[a, b]` of the union of their
    breaks: the law (a cubic), its derivative (a quadratic) and its second derivative (a line),
    each from its Bezier points on the piece (`_power`). So an evaluation is one look-up and
    three Horner steps for all channels and all places at one time. The derivatives are the
    exact derivatives of the laws (in `t`)."""

    def __init__(self, laws: Sequence[_Law], knots: NDArray[np.float64]) -> None:
        a, b = knots[:-1], knots[1:]
        self.knots = knots
        self.start = _read_only(a)
        self.width = _read_only(b - a)
        tables = []
        for order in range(3):
            parts = []
            for law in laws:
                for _ in range(order):
                    law = law.derivative()
                parts.append(_power(law, a, b))
            table = np.concatenate(parts, axis=2)
            table.setflags(write=False)
            tables.append(table)
        self.value, self.first, self.second = tables

    def at(self, t: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """The values, the first and the second derivatives in `t` at each `t` (m, channels)."""
        j = np.clip(np.searchsorted(self.knots, t, side="right") - 1, 0, self.start.size - 1)
        u = ((t - self.start[j]) / self.width[j])[:, None]
        c, d, e = self.value[j], self.first[j], self.second[j]
        value = ((c[:, 3] * u + c[:, 2]) * u + c[:, 1]) * u + c[:, 0]
        first = (d[:, 2] * u + d[:, 1]) * u + d[:, 0]
        second = e[:, 1] * u + e[:, 0]
        return value, first, second


class _Piece:
    """One element of a part, placed: its laws, its orientation along the span and the mirror of
    a reflection. Each method takes an array of `t` (the parameter of the file)."""

    def __init__(self, name: str, element: GombocElement, sections: tuple[GombocSection, ...],
                 mirror: bool, at_m: NDArray[np.float64], incidence_rad: float) -> None:
        self.name = name
        self.element = element
        self.catalogue = sections
        self.mirror = mirror
        self.at_m = at_m
        self.incidence = incidence_rad
        self.reversed = False
        self.t0, self.t1 = (float(v) for v in element.rondure.breaks[[0, -1]])
        self._y = 1.0 if mirror else -1.0  # body y of the y of the file
        self.section_id = _Law.of(element.section_id)
        pieces = np.unique(np.concatenate(
            (element.rondure.breaks, element.chord.breaks, element.sweep.breaks)))
        self.knots = _read_only(pieces)
        laws = (_Law.of(element.rondure), _Law.of(element.chord), _Law.of(element.sweep))
        self.table = _Table(laws, self.knots)

    @property
    def sign(self) -> float:
        """+1 when `t` increases along the span, -1 for an element that runs against it."""
        return -1.0 if self.reversed else 1.0

    def _yz(self, values: NDArray[np.float64]) -> NDArray[np.float64]:
        """(y, z) of the file to (y, z) of the body (m, 2)."""
        return np.column_stack((self._y * values[:, 0], -values[:, 1]))

    def chord(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The chord at each `t` (m,)."""
        return self.table.at(t)[0][:, 2]

    def _lateral(self, d_yz: NDArray[np.float64], t: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """The unit lateral direction `m` (m, 3) in the direction of the span, the upper side
        `u0 = (-X) x m` (m, 3) and `|r'|` (m,), from `d_yz`, the derivative of the (y, z) of
        the body. Refuses a place where the quarter-chord curve has no direction in the (y, z)
        plane."""
        size = np.hypot(d_yz[:, 0], d_yz[:, 1])
        if not np.all(size > 0.0):
            raise InvalidGeometry(
                f"the element {self.name!r}: the quarter-chord curve has no direction in the "
                f"(y, z) plane at t={float(t[np.argmin(size)]):.6g}, so it has no lateral "
                "direction",
                data={"element": self.name},
            )
        unit = self.sign * d_yz / size[:, None]
        zero = np.zeros(t.size)
        m = np.column_stack((zero, unit)) + 0.0
        u0 = np.column_stack((zero, unit[:, 1], -unit[:, 0])) + 0.0
        return m, u0, size

    def lateral(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The unit lateral direction `m` (m, 3) at each `t`."""
        return self._lateral(self._yz(self.table.at(t)[1]), t)[0]

    def file_edge(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The leading edge of the file `(sweep + c / 4, y, z)` (no incidence) (m, 3), body
        axes."""
        value = self.table.at(t)[0]
        x = value[:, 3] + 0.25 * value[:, 2]
        return np.column_stack((x, self._yz(value))) + self.at_m

    def frame(self, t: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """The leading edge `E` (m, 3), the chord (m,), the lateral direction `m` (m, 3) and the
        upper side `u0 = (-X) x m` (m, 3) at each `t`."""
        value, first, _ = self.table.at(t)
        m, u0, _ = self._lateral(self._yz(first), t)
        chord = value[:, 2]
        quarter = np.column_stack((value[:, 3], self._yz(value))) + self.at_m
        a = self.incidence
        # E = Q - (c / 4) d, d = -X cos(a) - u0 sin(a).
        edge = quarter + (0.25 * chord)[:, None] * (_X * math.cos(a) + u0 * math.sin(a))
        return edge, chord, m, u0

    def d_edge(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """`dE/dt` (m, 3) at each `t`, from the exact derivatives of the laws:
        `dQ/dt + (c' / 4) (X cos(a) + u0 sin(a)) + (c / 4) sin(a) du0/dt`, with
        `dm/dt = sign (r'' - r^ (r^ . r'')) / |r'|` (r: the (y, z) of the body, r^ = r' / |r'|).
        """
        value, first, second = self.table.at(t)
        d_yz = self._yz(first)
        a = self.incidence
        _, u0, size = self._lateral(d_yz, t)
        d_edge = np.column_stack((first[:, 3], d_yz))
        d_edge += (0.25 * first[:, 2])[:, None] * (_X * math.cos(a) + u0 * math.sin(a))
        if a != 0.0:
            dd = self._yz(second)
            unit = d_yz / size[:, None]
            dm = self.sign * (dd - unit * np.sum(unit * dd, axis=1)[:, None]) / size[:, None]
            du0 = np.column_stack((np.zeros(t.size), dm[:, 1], -dm[:, 0]))
            d_edge += (0.25 * value[:, 2] * math.sin(a))[:, None] * du0
        return d_edge

    def speed(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """`|dE/dt|` at each `t`."""
        return np.linalg.norm(self.d_edge(t), axis=1)

    def section_index(self, t: NDArray[np.float64]) -> NDArray[np.int64]:
        """The rounded section index at each `t` (`np.rint`, as the reader)."""
        return np.rint(self.section_id.at(t)[:, 0]).astype(np.int64)


class _Arc:
    """The arc length of the leading-edge line of a piece, from `t0`, and its inverse.

    Each knot piece is cut in `_ARC_SAMPLES` equal steps of `t`. The arc length of each step is a
    Gauss-Legendre sum with 16 points on the exact speed (the speed is smooth inside a knot
    piece). The inverse starts from the cubic Hermite guess between the two samples (`dt/ds` is
    `1 / speed` at each sample) and makes Newton steps on the Gauss-Legendre sum from the
    sample, inside the step."""

    def __init__(self, piece: _Piece) -> None:
        self.piece = piece
        knots = piece.knots
        fractions = np.linspace(0.0, 1.0, _ARC_SAMPLES + 1)[:-1]
        inner = (knots[:-1, None] + (knots[1:] - knots[:-1])[:, None] * fractions).ravel()
        t = np.concatenate((inner, knots[-1:]))
        steps = self._integral(t[:-1], t[1:])
        self.t = _read_only(t)
        self.s = _read_only(np.concatenate(([0.0], np.cumsum(steps))))
        self.speed = _read_only(piece.speed(t))
        self.length_m = float(self.s[-1])

    def _integral(self, a: NDArray[np.float64], b: NDArray[np.float64],
                  also: NDArray[np.float64] | None = None) -> NDArray[np.float64]:
        """The arc length from each `a` to each `b` (inside one knot piece), Gauss-Legendre with
        16 points. With `also`, the speed at `also` too, from the same evaluation: the result is
        then `(2, m)`."""
        half = 0.5 * (b - a)
        t = (0.5 * (a + b))[:, None] + half[:, None] * _NODES[None, :]
        flat = t.ravel() if also is None else np.concatenate((t.ravel(), also))
        speed = self.piece.speed(flat)
        length = half * (speed[: t.size].reshape(t.shape) @ _WEIGHTS)
        return length if also is None else np.stack((length, speed[t.size :]))

    def of_t(self, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The arc length from `t0` to each `t`."""
        j = np.clip(np.searchsorted(self.t, t, side="right") - 1, 0, self.t.size - 2)
        return self.s[j] + self._integral(self.t[j], t)

    def t_of(self, s: NDArray[np.float64]) -> NDArray[np.float64]:
        """The `t` of each arc length `s` from `t0` (in [0, length]) (class docstring)."""
        s = np.clip(s, 0.0, self.length_m)
        j = np.clip(np.searchsorted(self.s, s, side="right") - 1, 0, self.t.size - 2)
        a, b = self.t[j], self.t[j + 1]
        ds = self.s[j + 1] - self.s[j]
        x = (s - self.s[j]) / ds
        # Cubic Hermite of t(s) on the step: t' = 1 / speed at each end.
        slope_a, slope_b = ds / self.speed[j], ds / self.speed[j + 1]
        x2, x3 = x * x, x * x * x
        t = (a * (2 * x3 - 3 * x2 + 1) + slope_a * (x3 - 2 * x2 + x)
             + b * (-2 * x3 + 3 * x2) + slope_b * (x3 - x2))
        target = s - self.s[j]
        for _ in range(_NEWTON_STEPS):
            t = np.clip(t, a, b)
            length, speed = self._integral(a, t, also=t)
            step = (length - target) / speed
            t = np.clip(t - step, a, b)
            if np.all(np.abs(step) <= _NEWTON_TOL * (self.piece.t1 - self.piece.t0)):
                break
        else:
            raise InvalidGeometry(
                f"the element {self.piece.name!r}: the inverse of the arc length did not "
                f"converge in {_NEWTON_STEPS} steps",
                data={"element": self.piece.name},
            )
        t[s <= 0.0] = self.piece.t0
        t[s >= self.length_m] = self.piece.t1
        return t


@dataclass(frozen=True)
class _Segment:
    """A range of `eta` of one element with one section of the file."""

    element: str
    eta_from: float
    eta_to: float
    section: GombocSection
    airfoil: Airfoil


class SplineShape(Shape):
    """The shape of a part made from the elements of a `.foil` file (module docstring).

    Each value is computed at its first ask and kept; a geometry error (two elements that do not
    meet, a joint where the shape is not continuous (ruling X4), a curve with no lateral
    direction) is raised by the first call that needs it. `sampled` gives the shape itself: it
    is exact at each `eta` (ruling W13).

    At the `eta` of a break the calls give the value of the element after the break. The two
    elements have one section there: the leading edges, the trailing edges and the chords agree
    within `JOINT_M` and the lateral directions within `SAME_LATERAL` (ruling X4), or within the
    declared `joint_gap_m` and `joint_angle_deg` of the source (module docstring). With a
    declared tolerance the two sections can differ by the declared values: there is no blend.
    `joint_measures` gives the measured values at each joint and `build_notes` one text for each
    joint above the strict values. `node_surface` (the node lines of the lattice) gives the
    element before a joint past the middle joint of a part with a declared tolerance, with no
    source (module docstring); each other call gives the element after.

    The lateral direction `m` of a station (ruling X5) is the unit tangent of the quarter-chord
    line of the file in the (y, z) plane, as `GombocSurface` of stage 2 has it (the oracle of
    the tests, `tests/importers/gomboc_surface.py`). It does not change with the incidence: the
    incidence turns each section rigidly about `m`. With an incidence `a` on an element whose
    chord changes, `m` is not the (y, z) tangent of the leading-edge line `E` of the part: the
    two differ by `atan(0.25 |dc/ds| sin(a))`, with `s` the arc length of the quarter-chord line
    in the (y, z) plane (8.7e-4 rad on the made tapered wing of the tests at 2 degrees; 0 for a
    constant chord). This value is exact for a straight quarter-chord line; a curved line adds a
    term of its curvature. A typed part made from the stations of this shape takes its lateral
    direction from its turned leading edges, so it differs by that angle.
    """

    def __init__(self, source: FoilSource, owner: str, declared_at: str) -> None:
        super().__init__(owner, declared_at)
        self.source = source

    def __getstate__(self) -> dict[str, object]:
        """The state for `pickle` and `copy`: the source, the owner and the site. A copy reads
        the file from the memory (or the file) and computes each value again."""
        return {"source": self.source, "owner": self.owner, "declared_at": self.declared_at}

    def __repr__(self) -> str:
        return f"SplineShape({self.owner}, {', '.join(self.source.elements)})"

    # The pieces and the span measure

    @cached_property
    def _pieces(self) -> tuple[_Piece, ...]:
        foil = self.source.read()
        at_m = _read_only(self.source.at_m)
        incidence = math.radians(self.source.incidence_deg)
        pieces: list[_Piece] = []
        for name in self.source.elements:
            found = foil.find(name)
            if found is None:
                raise refused(self.owner, f"the file {self.source.path} has no element {name!r}",
                              self.declared_at, field="source", element=name)
            element, mirror = found
            _check_twist(self.owner, name, element, self.declared_at)
            pieces.append(_Piece(name, element, foil.sections_of[element.name], mirror, at_m,
                                 incidence))
        self._orient(pieces)
        self._check_flags(pieces)
        return tuple(pieces)

    def _file_ends(self, piece: _Piece) -> NDArray[np.float64]:
        """The leading edges of the file (no incidence) at `t0` and `t1` (2, 3), body axes."""
        return piece.file_edge(np.array([piece.t0, piece.t1]))

    def _orient(self, pieces: list[_Piece]) -> None:
        """Set the orientation of each piece so that the end of each piece meets the start of
        the next (module docstring), on the leading edges of the file. Refuses two neighbours
        that do not meet within `joint_gap_m` of the source (`_joint`)."""
        if len(pieces) < 2:
            return
        ends = [self._file_ends(piece) for piece in pieces]
        gaps = np.linalg.norm(ends[0][:, None, :] - ends[1][None, :, :], axis=-1)
        first, second = np.unravel_index(int(np.argmin(gaps)), gaps.shape)
        pieces[0].reversed = first == 0
        self._joint(pieces[0], pieces[1], float(gaps[first, second]))
        pieces[1].reversed = second == 1
        for k in range(1, len(pieces) - 1):
            end = ends[k][0 if pieces[k].reversed else 1]
            gaps_next = np.linalg.norm(ends[k + 1] - end, axis=1)
            nearer = int(np.argmin(gaps_next))
            self._joint(pieces[k], pieces[k + 1], float(gaps_next[nearer]))
            pieces[k + 1].reversed = nearer == 1

    def _check_flags(self, pieces: list[_Piece]) -> None:
        """Refuse an element with `IsSectionFlipped` true that does not run against the span
        order of a part of 2 or more elements, or that is a reflection (module docstring). Call
        it after `_orient`: it reads `reversed`. The order of the checks: reflection, one
        element, with the span. The data `flipped` gives the case."""
        for piece in pieces:
            element = piece.element
            if not element.section_flipped:
                continue
            if piece.mirror:
                case = "reflection"
                cause = (f"the element {piece.name!r} (the reflection of {element.name!r}, which "
                         f"has IsSectionFlipped true) is a reflection, and no evidence tells what "
                         f"the flag means on a reflection")
            elif len(pieces) < 2:
                case = "one element"
                cause = (f"the element {piece.name!r} has IsSectionFlipped true, but a part of "
                         f"one element always runs with its span")
            elif not piece.reversed:
                case = "with the span"
                cause = (f"the element {piece.name!r} has IsSectionFlipped true and runs with "
                         f"the span order of the part")
            else:
                continue
            raise refused(
                self.owner,
                f"{cause}; HS accepts the flag only on an element that runs against the span "
                f"order of a part of 2 or more elements, not on a reflection: give the elements in "
                f"an order of the span in which each flagged element that is not a reflection runs "
                f"against it (list a foil from port to starboard to have its upper side up)",
                self.declared_at, field="source", element=piece.name, flipped=case,
            )

    @property
    def _strict(self) -> bool:
        """True when the source has the two default tolerances (`JOINT_M`, 0.0)."""
        return self.source.joint_gap_m == JOINT_M and self.source.joint_angle_deg == 0.0

    @property
    def _gap_text(self) -> str:
        """The limit of a gap in a refusal: the text of today at the two defaults, else the
        argument and its value."""
        return f"{JOINT_M:g} m" if self._strict else f"joint_gap_m={self.source.joint_gap_m:g} m"

    def _joint(self, before: _Piece, after: _Piece, gap_m: float) -> None:
        """Refuse two neighbours whose leading edges are more than `joint_gap_m` apart. At the
        two defaults the text is the text of today. Else the text also tells the other fix: a
        part with the right order needs a larger `joint_gap_m` (a declared angle with an
        incidence moves the two leading edges apart, module docstring)."""
        if gap_m > self.source.joint_gap_m:
            hint = "" if self._strict else (
                f"; when the order is right, the joint needs joint_gap_m={gap_m:.6g} m or more "
                "(with joint_angle_deg and an incidence the two leading edges move apart)")
            raise refused(
                self.owner,
                f"the elements {before.name!r} and {after.name!r} do not meet: the nearest ends "
                f"of their leading edges are {gap_m:.6g} m apart, more than {self._gap_text}; "
                f"give the elements in the order of the span, each next to the one before it"
                f"{hint}",
                self.declared_at, field="source", elements=[before.name, after.name],
                distance_m=gap_m,
            )

    def _continuous(self, before: _Piece, after: _Piece) -> tuple[JointMeasure, bool]:
        """Refuse a joint where the shape is not continuous (ruling X4, module docstring): the
        lateral directions, then the chords, then the leading edges and the trailing edges of
        the part (after the incidence), then the upper sides. Each limit is the declared
        tolerance of the source (`joint_gap_m`, `joint_angle_deg`); at the defaults it is the
        strict rule of today, with its texts. Gives the measured values and True when a value
        is above the strict values (a build note)."""
        one = before.frame(np.array([before.t0 if before.reversed else before.t1]))
        two = after.frame(np.array([after.t1 if after.reversed else after.t0]))
        (edge_1,), (chord_1,), (lateral_1,), (u0_1,) = one
        (edge_2,), (chord_2,), (lateral_2,), (u0_2,) = two
        names = (before.name, after.name)
        gap_limit, angle_deg = self.source.joint_gap_m, self.source.joint_angle_deg
        difference = float(np.abs(lateral_1 - lateral_2).max())
        angle = math.atan2(float(np.linalg.norm(np.cross(lateral_1, lateral_2))),
                           float(lateral_1 @ lateral_2))
        if angle_deg == 0.0 and difference > SAME_LATERAL:
            raise self._not_continuous(
                names, f"the lateral direction (the (y, z) tangent of the quarter-chord line) "
                f"turns by {math.degrees(angle):.6g} degrees ({angle:.3g} rad; largest component "
                f"difference {difference:.3g}, more than {SAME_LATERAL:g}): the elements meet at "
                "an angle", "lateral", angle_rad=angle)
        if angle_deg != 0.0 and angle > math.radians(angle_deg):
            raise self._not_continuous(
                names, f"the lateral direction (the (y, z) tangent of the quarter-chord line) "
                f"turns by {math.degrees(angle):.6g} degrees ({angle:.3g} rad), more than "
                f"joint_angle_deg={angle_deg:g}: the elements meet at an angle", "lateral",
                angle_rad=angle)
        chord_gap = abs(chord_1 - chord_2)
        if chord_gap > gap_limit:
            raise self._not_continuous(
                names, f"the chord jumps from {chord_1:.9g} m to {chord_2:.9g} m (by "
                f"{chord_gap:.3g} m, more than {self._gap_text})", "chord",
                chord_m=[float(chord_1), float(chord_2)])
        # With an incidence the leading edges move: they must still meet.
        edge_gap = float(np.linalg.norm(edge_1 - edge_2))
        self._joint(before, after, edge_gap)
        a = before.incidence
        trailing_1 = edge_1 + chord_1 * (-_X * math.cos(a) - u0_1 * math.sin(a))
        trailing_2 = edge_2 + chord_2 * (-_X * math.cos(a) - u0_2 * math.sin(a))
        gap = float(np.linalg.norm(trailing_1 - trailing_2))
        if gap > gap_limit:
            raise self._not_continuous(
                names, f"the trailing edges are {gap:.3g} m apart (more than {self._gap_text})",
                "trailing edge", distance_m=gap)
        # A guard of the algebra: `u0 = (-X) x m` has no component larger than the same
        # component of `m`, so after the lateral check this difference is at most SAME_LATERAL
        # x cos(a). The trailing-edge check can fail alone: it is the sum of the leading-edge gap
        # and the chord difference, up to about 2 x `joint_gap_m` (tested). With a declared
        # angle, `u0` is `m` turned by 90 degrees in the (y, z) plane, so the two upper sides
        # turn by the angle of the two lateral directions: the guard takes the same limit.
        upper = float(np.abs(math.cos(a) * (u0_1 - u0_2)).max())
        if angle_deg == 0.0 and upper > SAME_LATERAL:
            raise self._not_continuous(
                names, f"the upper side of the section turns (largest component difference "
                f"{upper:.3g}, more than {SAME_LATERAL:g})", "upper side")
        upper_angle = math.atan2(float(np.linalg.norm(np.cross(u0_1, u0_2))), float(u0_1 @ u0_2))
        if angle_deg != 0.0 and upper_angle > math.radians(angle_deg):
            raise self._not_continuous(
                names, f"the upper side of the section turns by {math.degrees(upper_angle):.6g} "
                f"degrees, more than joint_angle_deg={angle_deg:g}", "upper side")
        measure = JointMeasure(before.name, after.name, edge_gap, float(chord_gap), gap,
                               math.degrees(angle))
        above = (difference > SAME_LATERAL or upper > SAME_LATERAL
                 or max(edge_gap, float(chord_gap), gap) > JOINT_M)
        return measure, above

    def _not_continuous(self, names: tuple[str, str], what: str, jump: str,
                        **data: object) -> InvalidDefinition:
        return refused(
            self.owner,
            f"the shape is not continuous at the joint of the elements {names[0]!r} and "
            f"{names[1]!r}: {what}. No rule joins two elements that meet at an angle or with a "
            "jump of the section (no file of Gomboc says how two such sections join), so the "
            "spline kind refuses it: cut the file into two parts (each a part of "
            "the craft, with a declared junction), or change the file",
            self.declared_at, field="source", elements=list(names), jump=jump, **data,
        )

    @cached_property
    def _checked(self) -> tuple[tuple[JointMeasure, bool], ...]:
        """The measured values of each joint and True when one is above the strict values
        (`_continuous`), in the order of the span. Each joint is checked here one time."""
        return tuple(self._continuous(before, after)
                     for before, after in itertools.pairwise(self._pieces))

    @cached_property
    def _arcs(self) -> tuple[_Arc, ...]:
        _ = self._checked
        return tuple(_Arc(piece) for piece in self._pieces)

    @property
    def joint_measures(self) -> tuple[JointMeasure, ...]:
        """The measured values at each joint of two elements, after the incidence, in the order
        of the span (one for each break). A joint above the declared tolerance is refused here."""
        return tuple(measure for measure, _ in self._checked)

    @property
    def build_notes(self) -> tuple[str, ...]:
        """One text for each joint with a measured value above the strict values (`JOINT_M`,
        `SAME_LATERAL`): the two element names, the four measured values and the two declared
        values (module docstring). Not a warning and not a health line. A source at the two
        defaults gives none, and this property then reads no geometry: each joint above the
        strict values is refused there."""
        source = self.source
        if self._strict:
            return ()
        return tuple(
            f"the joint of the elements {m.before!r} and {m.after!r} is inside its declared "
            f"tolerance: leading edges {m.edge_gap_m:.3g} m apart, chords differ by "
            f"{m.chord_gap_m:.3g} m, trailing edges {m.trailing_gap_m:.3g} m apart, lateral "
            f"direction turns by {m.angle_deg:.3g} degrees (joint_gap_m={source.joint_gap_m:g} "
            f"m, joint_angle_deg={source.joint_angle_deg:g})"
            for m, above in self._checked if above
        )

    @cached_property
    def _bounds(self) -> NDArray[np.float64]:
        """The `eta` of the start of each element, then 1.0."""
        lengths = np.array([arc.length_m for arc in self._arcs])
        bounds = np.concatenate(([0.0], np.cumsum(lengths) / np.sum(lengths)))
        bounds[-1] = 1.0
        if not np.all(np.diff(bounds) > 0.0):
            raise refused(self.owner, "an element has no length along the span",
                          self.declared_at, field="source")
        return _read_only(bounds)

    @property
    def length_m(self) -> float:
        """The length of the leading-edge line of the part: the sum of the element lengths."""
        return float(sum(arc.length_m for arc in self._arcs))

    def place(self, eta: ArrayLike) -> tuple[NDArray[np.intp], NDArray[np.float64]]:
        """The element (its index in the order of the span) and its parameter `t` of the file at
        each `eta` (design 6.1). At a break: the element after it."""
        values = np.atleast_1d(np.asarray(eta, dtype=np.float64))
        bounds = self._bounds
        index = np.clip(np.searchsorted(bounds, values, side="right") - 1, 0, bounds.size - 2)
        t = np.empty(values.size)
        length = self.length_m
        for k in np.unique(index):
            here = index == k
            arc = self._arcs[int(k)]
            local = (values[here] - bounds[k]) * length
            local = np.clip(local, 0.0, arc.length_m)
            from_t0 = arc.length_m - local if self._pieces[int(k)].reversed else local
            t[here] = arc.t_of(from_t0)
        return index, t

    def eta_of(self, index: int, t: ArrayLike) -> NDArray[np.float64]:
        """The `eta` of the parameters `t` of the element `index` (the inverse of `place`)."""
        values = np.atleast_1d(np.asarray(t, dtype=np.float64))
        arc = self._arcs[index]
        s = arc.of_t(values)
        local = arc.length_m - s if self._pieces[index].reversed else s
        return self._bounds[index] + local / self.length_m

    @property
    def mean_chord_m(self) -> float:
        """The mean chord over the length of the leading-edge line: `integral(c ds) / length`,
        a Gauss-Legendre sum with 16 points on each knot piece of the speed times the chord
        (the rule and the accuracy of the arc length)."""
        return self._mean_chord_m

    @cached_property
    def _mean_chord_m(self) -> float:
        total = 0.0
        for piece in self._pieces:
            a, b = piece.knots[:-1], piece.knots[1:]
            half = 0.5 * (b - a)
            t = (0.5 * (a + b))[:, None] + half[:, None] * _NODES[None, :]
            flat = t.ravel()
            product = (piece.speed(flat) * piece.chord(flat)).reshape(t.shape)
            total += float(np.sum(half * (product @ _WEIGHTS)))
        return total / self.length_m

    # Elements, breaks, corners, stations

    @property
    def elements(self) -> tuple[Element, ...]:
        """One element for each element of the file, in the order of the span, with its range
        of `eta` (design 6.4)."""
        bounds = self._bounds
        return tuple(Element(piece.name, float(bounds[k]), float(bounds[k + 1]))
                     for k, piece in enumerate(self._pieces))

    @property
    def breaks(self) -> tuple[Break, ...]:
        """One break at each joint of two elements."""
        bounds = self._bounds
        return tuple(Break(float(bounds[k + 1]), self._pieces[k].name, self._pieces[k + 1].name)
                     for k in range(len(self._pieces) - 1))

    @property
    def stations(self) -> NDArray[np.float64]:
        """The own stations: the two ends and each break. Read-only."""
        return self._bounds

    @property
    def corners(self) -> tuple[Corner, ...]:
        """One corner at each break where the tangent of the leading-edge line jumps (`turn_rad`
        is not 0) or where the two lateral directions differ in one bit or more (the convention
        of the typed kind: a corner can be of round-off size). `turn_rad` is the angle of the
        two unit tangents of the 3-D leading-edge line (`atan2` of the cross and the dot
        product); `lateral` the lateral directions of the two elements at the joint; `mitre`
        1.0 (a spline has no mitre); `lateral_cos` the dot product of the two lateral
        directions, clipped to [-1, 1].

        At the defaults a corner of two section planes cannot exist: ruling X4 refuses a joint
        whose two lateral directions differ by more than `SAME_LATERAL`, so the lateral
        directions of a corner differ by round-off only (the MiniPOC files: 2.7e-15 or less). A
        part with a declared `joint_angle_deg` can have a corner of two section planes, up to
        that angle (the POC aft file: 0.0304 degrees): the loft and the gate `normals` count it
        as bent, and the loft has its station at the break. `turn_rad` can be more
        than round-off: where the slope of the sweep or the chord law changes at a joint, the
        leading-edge line turns in the plane of x and the lateral direction, and the surface
        stays continuous (`aft_250915.foil` of the tests: 0.0104 rad at the elevator root).
        Each reader applies its own limits to the corners."""
        return self._corners

    @cached_property
    def _corners(self) -> tuple[Corner, ...]:
        found: list[Corner] = []
        pieces = self._pieces
        _ = self._arcs  # the joints are checked (ruling X4)
        for k, item in enumerate(self.breaks):
            before, after = pieces[k], pieces[k + 1]
            t_end = np.array([before.t0 if before.reversed else before.t1])
            t_start = np.array([after.t1 if after.reversed else after.t0])
            tangents = (self._tangent(before, t_end), self._tangent(after, t_start))
            turn = math.atan2(float(np.linalg.norm(np.cross(*tangents))),
                              float(np.dot(*tangents)))
            lateral = np.concatenate((before.lateral(t_end), after.lateral(t_start)))
            lateral.setflags(write=False)
            cos = float(np.clip(np.dot(lateral[0], lateral[1]), -1.0, 1.0))
            if turn != 0.0 or lateral[0].tobytes() != lateral[1].tobytes():
                where = f"the break of {item.before!r} and {item.after!r}"
                found.append(Corner(item.eta, where, turn, lateral, 1.0, cos))
        return tuple(found)

    @staticmethod
    def _tangent(piece: _Piece, t: NDArray[np.float64]) -> NDArray[np.float64]:
        """The unit tangent (3,) of the leading-edge line along the span at the one `t`."""
        vector = piece.sign * piece.d_edge(t)[0]
        return vector / np.linalg.norm(vector)

    # Airfoils

    @cached_property
    def _segments(self) -> tuple[_Segment, ...]:
        """The ranges of one section, in the order of the span: a new range at each break and at
        each place where the rounded section index changes."""
        found: list[_Segment] = []
        bounds = self._bounds
        airfoils: dict[tuple[str, int], Airfoil] = {}
        for k, piece in enumerate(self._pieces):
            crossings = _crossings(piece)
            etas = self.eta_of(k, crossings) if crossings.size else np.empty(0)
            inner = np.sort(etas[(etas > bounds[k]) & (etas < bounds[k + 1])])
            edges = [float(bounds[k]), *(float(v) for v in inner), float(bounds[k + 1])]
            _, t_mid = self.place(0.5 * (np.array(edges[:-1]) + np.array(edges[1:])))
            ids = piece.section_index(t_mid)
            for j, index in enumerate(ids):
                section = piece.catalogue[int(index)]
                key = (piece.element.name, int(index))
                if key not in airfoils:
                    airfoils[key] = section.base()
                found.append(_Segment(piece.name, edges[j], edges[j + 1], section, airfoils[key]))
        return tuple(found)

    @property
    def airfoils(self) -> tuple[AirfoilRun, ...]:
        """One run (`step=True`, ruling W14) for each range of one airfoil: the steps of the
        rounded section index and the breaks; two neighbour ranges with one airfoil are one
        run. From exactly 0.0 to exactly 1.0, each run from the end of the run before it."""
        return self._runs

    @cached_property
    def _runs(self) -> tuple[AirfoilRun, ...]:
        runs: list[AirfoilRun] = []
        for segment in self._segments:
            if runs and runs[-1].airfoil_from == segment.airfoil:
                last = runs[-1]
                runs[-1] = AirfoilRun(last.eta_from, segment.eta_to, last.airfoil_from,
                                      last.airfoil_to, step=True)
            else:
                runs.append(AirfoilRun(segment.eta_from, segment.eta_to, segment.airfoil,
                                       segment.airfoil, step=True))
        return tuple(runs)

    @cached_property
    def _run_starts(self) -> NDArray[np.float64]:
        return _read_only([run.eta_from for run in self._runs])

    def _run_of(self, eta: NDArray[np.float64]) -> NDArray[np.intp]:
        starts = self._run_starts
        return np.clip(np.searchsorted(starts, eta, side="right") - 1, 0, starts.size - 1)

    def airfoil(self, eta: float) -> Airfoil:
        """The airfoil of the run at `eta` (at a step: the run after it)."""
        value = self._fraction("eta", eta, caller_site())
        return self._runs[int(self._run_of(np.array([value]))[0])].airfoil_from

    # The geometry at many places

    def _frames(self, eta: NDArray[np.float64]) -> tuple[
        NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]
    ]:
        """`E`, the chord, `m` and `u0` at each `eta`: one evaluation for each element."""
        index, t = self.place(eta)
        edge, chord = np.empty((eta.size, 3)), np.empty(eta.size)
        lateral, upper = np.empty((eta.size, 3)), np.empty((eta.size, 3))
        for k in np.unique(index):
            here = index == k
            edge[here], chord[here], lateral[here], upper[here] = self._pieces[int(k)].frame(
                t[here])
        return edge, chord, lateral, upper

    def _points(
        self, frames: tuple[NDArray[np.float64], ...], x: NDArray[np.float64],
        y: NDArray[np.float64],
    ) -> NDArray[np.float64]:
        """`E + c [(x cos + y sin)(-X) + (y cos - x sin) u0]` (e, p, 3) on the frames of
        `_frames`; `x`, `y` are (e, p)."""
        edge, chord, _, u0 = frames
        a = math.radians(self.source.incidence_deg)
        cos, sin = math.cos(a), math.sin(a)
        along = x * cos + y * sin
        normal = y * cos - x * sin
        shape = along[:, :, None] * -_X + normal[:, :, None] * u0[:, None, :]
        return edge[:, None, :] + chord[:, None, None] * shape

    def mean_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The nodes of the mean surface `(e, x, 3)` (`y = camber(x)` of the airfoil at each
        `eta`) and the upper vector `sin(a) (-X) + cos(a) u0` `(e, 3)`."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        x = self._fractions("x_over_c", x_over_c, site)
        run = self._run_of(values)
        camber = np.empty((values.size, x.size))
        for r in np.unique(run):
            camber[run == r] = self._runs[int(r)].airfoil_from.camber(x)
        frames = self._frames(values)
        nodes = self._points(frames, np.broadcast_to(x, camber.shape), camber)
        u0 = frames[3]
        a = math.radians(self.source.incidence_deg)
        upper = math.sin(a) * -_X + math.cos(a) * u0
        return nodes, upper

    def node_surface(
        self, eta: ArrayLike, x_over_c: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """`mean_surface`, with the rule of the node line at a joint (module docstring; a mesh
        rule with no source): for a part with a declared tolerance and `n` elements, at an `eta`
        within `SAME_ETA` of the joint `j` (the lattice merges hard points by that value), the
        value of the element `j` (before the joint) at its end, exactly, when `2 j > n`, else the
        value of `mean_surface` at the `eta` of the joint, exactly (the element after). An `eta`
        that is exactly at the joint with `2 j <= n` keeps its `mean_surface` row bit for bit.
        Each other `eta`, and each `eta` of a part with no declared tolerance, gives
        `mean_surface` bit for bit. The count rule decides the side with no threshold in `eta`."""
        nodes, upper = self.mean_surface(eta, x_over_c)
        if self._strict:
            return nodes, upper
        values = np.atleast_1d(np.asarray(eta, dtype=np.float64))
        x = np.asarray(x_over_c, dtype=np.float64)
        bounds, count = self._bounds, len(self._pieces)
        a = math.radians(self.source.incidence_deg)
        for joint in range(1, count):
            here = np.abs(values - bounds[joint]) <= SAME_ETA
            if not here.any():
                continue
            if 2 * joint <= count:
                # The element after: only the rows beside the joint change, to the row at it.
                near = here & (values != bounds[joint])
                if near.any():
                    at_nodes, at_upper = self.mean_surface([bounds[joint]], x)
                    nodes[near] = at_nodes[0]
                    upper[near] = at_upper[0]
                continue
            before = self._pieces[joint - 1]
            frames = before.frame(np.array([before.t0 if before.reversed else before.t1]))
            # The run of the element before: at a step at the break, `_run_of` gives the run after.
            run = int(np.searchsorted(self._run_starts, bounds[joint], side="left")) - 1
            camber = self._runs[run].airfoil_from.camber(x)[None, :]
            nodes[here] = self._points(frames, np.broadcast_to(x, camber.shape), camber)[0]
            upper[here] = math.sin(a) * -_X + math.cos(a) * frames[3][0]
        return nodes, upper

    def surface(
        self, eta: ArrayLike, s: ArrayLike
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The upper and the lower surface `(e, s, 3)` each: the airfoil at each `eta` at
        `x = x_le + s (1 - x_le)`, as the typed shape."""
        site = caller_site()
        values = self._fractions("eta", eta, site)
        fraction = self._fractions("s", s, site)
        run = self._run_of(values)
        x = np.empty((values.size, fraction.size))
        upper, lower = np.empty_like(x), np.empty_like(x)
        for r in np.unique(run):
            airfoil = self._runs[int(r)].airfoil_from
            here = run == r
            xs = fraction + airfoil.upper[0][0] * (1.0 - fraction)
            x[here] = xs
            upper[here] = airfoil.surface(xs, "upper")
            lower[here] = airfoil.surface(xs, "lower")
        frames = self._frames(values)
        return self._points(frames, x, upper), self._points(frames, x, lower)

    def chord_line(self, eta: ArrayLike, fraction: float) -> NDArray[np.float64]:
        """`E + fraction c d` at each `eta` `(e, 3)`, with `d` the chord direction."""
        values = self._fractions("eta", eta, caller_site())
        points = self._points(self._frames(values), np.full((values.size, 1), float(fraction)),
                              np.zeros((values.size, 1)))
        return points[:, 0]

    def station(self, eta: float) -> Station:
        """The frame at `eta`: the leading edge, the chord, the twist (the incidence), the
        lateral direction `m` and the chord direction `d`."""
        value = self._fraction("eta", eta, caller_site())
        edge, chord, lateral, u0 = self._frames(np.array([value]))
        a = math.radians(self.source.incidence_deg)
        direction = -_X * math.cos(a) - u0[0] * math.sin(a)
        return Station(eta=value, le_m=_read_only(edge[0]), chord_m=float(chord[0]),
                       twist_rad=a, lateral=_read_only(lateral[0]),
                       chord=_read_only(direction))

    # The flaps

    def hinge_over(self, eta: tuple[float, float]) -> float:
        """The hinge (x/c of `HingePosition`) of the sections of the file from `eta[0]` to
        `eta[1]`. Refuses a section with no hinge and two different hinges."""
        low, high = eta
        found: dict[float, list[str]] = {}
        for segment in self._segments:
            if segment.eta_to <= low or segment.eta_from >= high:
                continue
            where = f"the section {segment.section.name!r} of the element {segment.element!r}"
            if segment.section.hinge_xy is None:
                raise InvalidDefinition(
                    f"{where} has no hinge (HingePosition) in the file; give hinge_x_over_c",
                    data={"element": segment.element, "section": segment.section.name},
                )
            found.setdefault(segment.section.hinge_xy[0], []).append(where)
        if len(found) != 1:
            text = "; ".join(f"{hinge:g} ({', '.join(places)})" for hinge, places in found.items())
            raise InvalidDefinition(
                f"the file gives {len(found)} hinges over eta ({low:g}, {high:g}): {text}; give "
                "hinge_x_over_c",
                data={"hinges": list(found), "eta": [low, high]},
            )
        return next(iter(found))

    def span_range(self, span_m: tuple[tuple[str, tuple[float, float]], ...]) -> tuple[
        float, float
    ]:
        """The `eta` range of a flap given by `span_m` (ruling W10): for each element, metres
        along its leading-edge line from its end that is nearer to the plane y = 0 (the body y of
        its leading edge; for two ends at one distance, from its first end in the order of the
        part). The elements must be neighbours and their ranges must join into one range."""
        names = [piece.name for piece in self._pieces]
        bounds, length = self._bounds, self.length_m
        ranges: list[tuple[int, float, float]] = []
        for name, (start_m, end_m) in span_m:
            if name not in names:
                near = nearest(name, names)
                hint = f"; did you mean {near}?" if near is not None else ""
                raise InvalidDefinition(
                    f"span_m names the element {name!r}, which is not an element of the part "
                    f"(elements: {', '.join(names)}){hint}",
                    data={"element": name, "known": names},
                )
            k = names.index(name)
            element_m = self._arcs[k].length_m
            if end_m > element_m + _SPAN_M:
                raise InvalidDefinition(
                    f"span_m[{name!r}]=({start_m:g}, {end_m:g}) m goes beyond the element: its "
                    f"leading-edge line is {element_m:.9g} m long",
                    data={"element": name, "length_m": element_m},
                )
            ends = self.chord_line(bounds[k : k + 2], 0.0)
            near_first = abs(abs(ends[0, 1]) - abs(ends[1, 1])) <= _SAME_DISTANCE_M or (
                abs(ends[0, 1]) < abs(ends[1, 1]))

            def at(metres: float, k: int = k, near_first: bool = near_first,
                   element_m: float = element_m) -> float:
                if metres <= 0.0:
                    return float(bounds[k] if near_first else bounds[k + 1])
                if metres >= element_m - _SPAN_M:
                    return float(bounds[k + 1] if near_first else bounds[k])
                offset = metres / length
                return float(bounds[k] + offset if near_first else bounds[k + 1] - offset)

            one, two = at(start_m), at(end_m)
            ranges.append((k, min(one, two), max(one, two)))
        ranges.sort()
        for (k, _, high), (j, low, _) in itertools.pairwise(ranges):
            if j != k + 1:
                raise InvalidDefinition(
                    f"span_m names the elements {names[k]!r} and {names[j]!r}, which are not "
                    "neighbours along the span; a flap is one range",
                    data={"elements": [names[k], names[j]]},
                )
            if high != low:
                raise InvalidDefinition(
                    f"span_m: the ranges on {names[k]!r} and {names[j]!r} do not join (eta "
                    f"{high:.9g} and {low:.9g}); a flap is one range: each range must reach the "
                    "joint of the two elements",
                    data={"elements": [names[k], names[j]], "eta": [high, low]},
                )
        return (ranges[0][1], ranges[-1][2])


def _crossings(piece: _Piece) -> NDArray[np.float64]:
    """Each `t` where the section index law of `piece` crosses a value `k + 0.5` (where the
    rounded index changes). On each knot piece the law is a cubic: its roots from the cubic
    through four values, then Newton steps on the law."""
    law = piece.section_id
    derivative = law.derivative()
    breaks = np.unique(law.knots)
    found: list[float] = []
    for a, b in itertools.pairwise(breaks):
        sample = np.linspace(a, b, 4)
        values = law.at(sample)[:, 0]
        low, high = float(np.min(values)), float(np.max(values))
        # The cubic between two samples can go outside them: widen by the full range.
        span = high - low
        levels = np.arange(math.floor(low - span), math.ceil(high + span) + 1) + 0.5
        coefficients = np.polynomial.polynomial.polyfit((sample - a) / (b - a), values, 3)
        for level in levels:
            shifted = coefficients.copy()
            shifted[0] -= level
            for root in np.polynomial.polynomial.polyroots(shifted):
                if abs(root.imag) > 1e-9 or not -1e-9 <= root.real <= 1.0 + 1e-9:
                    continue
                t = np.array([a + (b - a) * min(max(root.real, 0.0), 1.0)])
                for _ in range(8):
                    slope = derivative.at(t)[:, 0]
                    if slope[0] == 0.0:
                        break
                    t = np.clip(t - (law.at(t)[:, 0] - level) / slope, a, b)
                found.append(float(t[0]))
    inner = [t for t in found if piece.t0 < t < piece.t1]
    return np.unique(np.array(inner, dtype=np.float64))
