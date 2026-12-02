"""A CAD session: read a STEP file, list its solids, cut a solid with a plane, measure a distance.

`open_step(path, unit=..., axes=...)` checks the unit of the file and reads the file into a
model of the kernel (`hydrosandbox.cad.kernel`). The session keeps the model. The session is a
context manager; `close()` (or the end of the `with` block, also after an error) lets the model
go. Each session has its own model: two sessions can be open at one time.

Units and axes. The caller gives the unit of the file (`"mm"`, `"m"` or `"inch"`); the session
reads the unit from the text of the file and refuses a file with a different unit. An `AxesMap`
says which CAD axis is body x (forward), body y (starboard) and body z (down), and which CAD point
is the body origin (in the unit of the file). Everything that the session gives is in metres and
in body axes: the solid table, the cuts, the distances, the surface points. A plane and a point
that the caller gives are in body axes and metres.

A loop (`CadSession.section_loop`) is the one closed loop of the section of a solid by a plane,
as the kernel gives it. A cut (`CadSession.cut`, or `section_of` of a loop) is that loop read as
the section of a lifting part. The trailing-edge point of a cut is the middle of the
trailing-edge base (a blunt section) or the aft one of the two points of the loop farthest apart
(a sharp section); the leading edge is the point of the loop farthest from it (`SectionCut`).
The twist and the shape follow the station rule of `hydrosandbox.definition.typed_shape`: the twist
is the angle of the chord line in the cut plane from the direction of -X in that plane, positive
when the trailing edge is toward the lower side; `xy` is in the unit-chord axes of the section,
in Selig order, so that `Airfoil.from_points(name, cut.xy)` makes the airfoil of the cut. The
side of the loop that comes first is chosen by the sign of its area in these axes, not by the
direction of the loop that the kernel gives.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType, TracebackType
from typing import Self

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import check_direction, check_positive, check_vec3, refused
from hydrosandbox._site import caller_site
from hydrosandbox.cad import kernel
from hydrosandbox.definition.parts import Vec3
from hydrosandbox.errors import InvalidGeometry, UnknownKeys
from hydrosandbox.mesh.import_report import SourceFile

UNITS = MappingProxyType({"mm": 1e-3, "m": 1.0, "inch": 0.0254})
"""The units that a caller can give, and their length in metres."""

AXES = ("+x", "-x", "+y", "-y", "+z", "-z")
"""The names of the CAD axes in an `AxesMap`."""

DENSE_POINTS = 50
"""Points of the kernel along a cut for each point of the result. The chord, the twist and the
selection of the result points are made on these points. A first setting of a sampling guard,
not physics: at 200 result points the step is 1e-4 of the loop length."""

CORNER_TURN = math.radians(45.0)
"""A vertex of a cut where the loop turns more than this is a corner. The two corners at the
trailing edge of a blunt section are kept as its ends. The value of the CAD spike
(`section_spike.py`, `section_metrics`): a first setting, not physics."""

TE_BASE = 0.1
"""The largest length of the trailing-edge base, as a fraction of the chord: a corner farther
than this along the loop is not on the base. The value of the CAD spike (corners within 0.1 of
the extent): a first setting, not physics."""

CHORD_LIMIT = math.radians(45.0)
"""The largest angle between the chord line of a cut and the body x axis. No part of stage 1b
needs more."""

MIN_SAMPLES = 5
"""The fewest points of a cut: `Airfoil.from_points` needs 5."""

UPPER_LIMIT = 1e-6
"""An `upper` whose component across the chord line (along the upper normal u0) is below this
fraction of its length chooses no side and is refused. A first setting of a guard, not physics."""

_UNIT_NAMES = MappingProxyType({
    "": "m", ".MILLI.": "mm", ".CENTI.": "cm", ".MICRO.": "um", ".KILO.": "km",
})
_CONVERSION_NAMES = MappingProxyType({
    "INCH": "inch", "FOOT": "foot", "MILLIMETRE": "mm", "METRE": "m",
})
_CONTEXT = re.compile(r"GLOBAL_UNIT_ASSIGNED_CONTEXT\s*\(\s*\(([^)]*)\)")
_LENGTH_UNIT = re.compile(r"#\d+\s*=[^;]*LENGTH_UNIT[^;]*;")
_SI_UNIT = re.compile(r"SI_UNIT\(([^,]*),\.METRE\.\)")
_CONVERSION = re.compile(r"CONVERSION_BASED_UNIT\('([^']*)'")


def _rotation(forward: str, starboard: str, down: str) -> NDArray[np.float64]:
    rows = []
    for name in (forward, starboard, down):
        row = np.zeros(3)
        row["xyz".index(name[1])] = 1.0 if name[0] == "+" else -1.0
        rows.append(row)
    return np.array(rows)


def rotation_problem(forward: str, starboard: str, down: str) -> str | None:
    """None when the three CAD axes (each one of `AXES`) of body x, y and z make a rotation
    (determinant +1); else the problem in words. The rule of `AxesMap`.
    `hydrosandbox.axes.turn_of` has the same rule for `hs.Axes`; stage 3 removes `AxesMap`."""
    determinant = round(float(np.linalg.det(_rotation(forward, starboard, down))))
    if determinant == 1:
        return None
    what = ("a reflection, not a rotation" if determinant == -1
            else "not a rotation: a CAD axis is used two times")
    return f"({forward}, {starboard}, {down}) is {what} (determinant {determinant}, give +1)"


@dataclass(frozen=True)
class AxesMap:
    """How the axes of a CAD file map to body axes.

    `forward`, `starboard` and `down` each name the CAD axis (one of `AXES`) that is body x,
    body y and body z. `origin` is the CAD point, in the unit of the file, that is the body
    origin. The map must be a rotation (determinant +1): a mirror image of the CAD is refused.
    """

    forward: str
    starboard: str
    down: str
    origin: Vec3
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "axes map", self.declared_at
        for label in ("forward", "starboard", "down"):
            value = getattr(self, label)
            if value not in AXES:
                raise refused(
                    owner, f"{label}={value!r} is not one of {', '.join(AXES)}", site, field=label
                )
        object.__setattr__(self, "origin", check_vec3(owner, "origin", self.origin, site))
        problem = rotation_problem(self.forward, self.starboard, self.down)
        if problem is not None:
            determinant = round(float(np.linalg.det(self.rotation)))
            raise refused(owner, problem, site, determinant=determinant)

    @property
    def rotation(self) -> NDArray[np.float64]:
        """The 3 x 3 matrix whose rows are body x, y and z in CAD axes: body = R (cad - origin)."""
        return _rotation(self.forward, self.starboard, self.down)

    def to_body(self, points_cad_m: ArrayLike, *, unit: str) -> NDArray[np.float64]:
        """Points in CAD axes and metres to body axes and metres. `unit` is the unit of the
        file, the unit of `origin`."""
        cad = np.asarray(points_cad_m, dtype=float)
        return (cad - self._origin_m(unit)) @ self.rotation.T

    def to_cad(self, points_body_m: ArrayLike, *, unit: str) -> NDArray[np.float64]:
        """Points in body axes and metres to CAD axes and metres (the inverse of `to_body`)."""
        body = np.asarray(points_body_m, dtype=float)
        return body @ self.rotation + self._origin_m(unit)

    def in_unit(self, unit_of_origin: str, unit: str) -> AxesMap:
        """This map with its origin in `unit` (it is given in `unit_of_origin`): the same points
        in metres map to the same points."""
        self._origin_m(unit)  # the error of a wrong unit
        x, y, z = (float(v) / UNITS[unit] for v in self._origin_m(unit_of_origin))
        return replace(self, origin=(x, y, z))

    def _origin_m(self, unit: str) -> NDArray[np.float64]:
        if unit not in UNITS:
            raise refused(
                "axes map",
                f"unit={unit!r} is not one of {', '.join(map(repr, UNITS))}",
                self.declared_at,
                field="unit",
            )
        return np.asarray(self.origin, dtype=float) * UNITS[unit]


@dataclass(frozen=True)
class SolidInfo:
    """One row of the solid table of a file, in body axes and metres.

    `index` is the position of the solid in the table (from 0). The box is the box of the
    kernel, turned to body axes; it can be a little larger than the solid.
    """

    index: int
    bbox_min_m: Vec3
    bbox_max_m: Vec3
    volume_m3: float
    faces: int
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = f"solid {self.index!r}", self.declared_at
        for label in ("index", "faces"):
            value = getattr(self, label)
            if isinstance(value, bool) or not isinstance(value, int | np.integer) or value < 0:
                raise refused(owner, f"{label}={value!r} must be an integer >= 0", site,
                              field=label)
            object.__setattr__(self, label, int(value))
        low = check_vec3(owner, "bbox_min_m", self.bbox_min_m, site)
        high = check_vec3(owner, "bbox_max_m", self.bbox_max_m, site)
        if any(a > b for a, b in zip(low, high, strict=True)):
            raise refused(owner, "bbox_min_m is above bbox_max_m", site, field="bbox_min_m")
        object.__setattr__(self, "bbox_min_m", low)
        object.__setattr__(self, "bbox_max_m", high)
        object.__setattr__(self, "volume_m3", check_positive(owner, "volume_m3",
                                                             self.volume_m3, site))

    @property
    def extent_m(self) -> Vec3:
        """The size of the box along body x, y and z."""
        low, high = self.bbox_min_m, self.bbox_max_m
        return (high[0] - low[0], high[1] - low[1], high[2] - low[2])

    def as_row(self) -> dict[str, object]:
        """The row as plain values (JSON): index, box, extent, volume and face count."""
        return {"index": self.index, "bbox_min_m": list(self.bbox_min_m),
                "bbox_max_m": list(self.bbox_max_m), "extent_m": list(self.extent_m),
                "volume_m3": self.volume_m3, "faces": self.faces}

    def matches(self, other: SolidInfo, rel: float = 1e-3) -> bool:
        """True when `other` is the same solid: each corner of the box within `rel` times the
        largest extent, and the volume within `rel` of the larger volume. The index and the
        face count are not compared.

        `rel` = 1e-3 is a first setting of a guard, not physics: far above the round-off of the
        box and the volume of the kernel (the kernel box can be a little larger than the solid),
        and below a change of size that a user makes on purpose (a copy scaled by 1.01 does not
        match)."""
        if not isinstance(other, SolidInfo):
            return False
        size = max(*self.extent_m, *other.extent_m)
        corners = np.array([self.bbox_min_m, self.bbox_max_m]) - np.array(
            [other.bbox_min_m, other.bbox_max_m])
        volume = abs(self.volume_m3 - other.volume_m3)
        return bool(np.all(np.abs(corners) <= rel * size)) and volume <= rel * max(
            self.volume_m3, other.volume_m3)


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=float)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class SectionCut:
    """The section of a solid by a plane, in body axes and metres.

    The trailing-edge point is the middle of the trailing-edge base: a straight curve of the
    loop at its aft end, between two corners (one curve of the CAD, from one vertex to the next,
    no longer than 0.1 of the section). A section with no such base (a sharp trailing edge, or
    a rounded base, or a base of two curves) has its trailing-edge point at the aft point of the
    two points farthest apart. The leading edge is the point of the loop farthest from the
    trailing-edge point. The chord line goes from the leading edge to the trailing-edge point.

    - `plane_point_m`, `plane_normal`: the plane as the caller gave it (the normal made unit).
    - `loop_m` (m, 3): the closed loop, each point one time (no point repeated at the end), in
      the order of `xy`. It closes from its last point to its first: over the base of a blunt
      trailing edge, or by the last segment of the lower side into the sharp trailing edge.
    - `leading_edge_m`, `trailing_edge_m`: the two ends of the chord line. The trailing edge of
      a blunt section is not a point of the loop.
    - `chord_m`: the length of the chord line. `twist_rad`: the angle of the chord line from -X
      in the plane, positive when the trailing edge is toward the lower side (station rule).
    - `xy` (n, 2): the points in the unit-chord axes of the section, in Selig order: x along the
      chord line from the leading edge, y along the normal in the plane toward the upper side,
      both over the chord. It starts at the trailing edge on the upper side and ends at the
      trailing edge on the lower side: for a sharp trailing edge it is the points of `loop_m`
      and the first point again (n = m + 1); for a blunt one it is the points of `loop_m`
      (n = m), and the two corners are at x = 1, y = +te_gap / 2 and -te_gap / 2 (to first
      order). `Airfoil.from_points(name, xy)`, placed at `leading_edge_m` with `chord_m` and
      `twist_rad` by the station rule (no bend), gives the loop back.
    - `te_gap`: the distance from the first point of `xy` to its last, over the chord (0 when
      sharp).

    The arrays are read-only copies.
    """

    plane_point_m: Vec3
    plane_normal: Vec3
    loop_m: NDArray[np.float64]
    leading_edge_m: Vec3
    trailing_edge_m: Vec3
    chord_m: float
    twist_rad: float
    xy: NDArray[np.float64]
    te_gap: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "loop_m", _read_only(self.loop_m))
        object.__setattr__(self, "xy", _read_only(self.xy))


@dataclass(frozen=True, eq=False)
class SectionLoop:
    """The one closed loop of the section of a solid by a plane, as the kernel gives it (body
    axes, metres). `section_of` reads it as the section of a lifting part.

    - `plane_point_m`, `plane_normal`: the plane as the caller gave it (the normal made unit).
    - `loop_m` (n, 3): the points of the kernel along the loop, about `DENSE_POINTS` for each
      point of a cut; each point one time (no point repeated at the end).
    - `joints`: the indices in `loop_m` of the vertices of the CAD (the ends of its curves).

    The array is a read-only copy.
    """

    plane_point_m: Vec3
    plane_normal: Vec3
    loop_m: NDArray[np.float64]
    joints: tuple[int, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "loop_m", _read_only(self.loop_m))
        object.__setattr__(self, "joints", tuple(int(j) for j in self.joints))


def section_of(loop: SectionLoop, *, upper: Vec3, samples: int = 200) -> SectionCut:
    """The section of a lifting part in a loop: the chord line, the twist and the shape, by the
    rules of `SectionCut`. `upper` is a direction toward the upper side; the result has about
    `samples` points. Numpy only: no kernel. `CadSession.cut` is `section_of` of
    `CadSession.section_loop`.

    Refused: a chord line more than 45 degrees from body x, an `upper` that chooses no side."""
    site = caller_site()
    owner = "section"
    if not isinstance(loop, SectionLoop):
        raise refused(owner, f"loop is {type(loop).__name__}, give a SectionLoop", site,
                      field="loop")
    up = np.array(check_direction(owner, "upper", upper, site))
    _check_samples(owner, samples, site)
    plane = (loop.plane_point_m, loop.plane_normal)
    data: dict[str, object] = {"owner": owner, "plane_point_m": plane[0],
                               "plane_normal": plane[1], "site": site}
    return _section(loop.loop_m, list(loop.joints), plane, up, samples, owner, _where(plane),
                    data)


def _check_samples(owner: str, samples: object, site: str) -> None:
    if isinstance(samples, bool) or not isinstance(samples, int) or samples < MIN_SAMPLES:
        raise refused(owner, f"samples={samples!r} must be an integer >= {MIN_SAMPLES}",
                      site, field="samples")


def _vec3(values: NDArray[np.float64]) -> Vec3:
    return (float(values[0]), float(values[1]), float(values[2]))


def read_unit(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The length units of the text of a STEP file, and the statements that gave them.

    The unit is the `LENGTH_UNIT` of each `GLOBAL_UNIT_ASSIGNED_CONTEXT`: an `SI_UNIT` of metres
    with its prefix (`"mm"`, `"m"`, ...), or a `CONVERSION_BASED_UNIT` by its name (`"inch"`,
    ...). A file has one unit when the result has one item. The statements show what was found:
    the contexts and their length units, or, with no unit, each statement with `LENGTH_UNIT`."""
    found: list[str] = []
    units: set[str] = set()
    for context in _CONTEXT.finditer(text):
        found.append("".join(context.group(0).split()))
        for ref in re.findall(r"#\d+", context.group(1)):
            statement = re.search(rf"{ref}\s*=[^;]*;", text)
            if statement is None or "LENGTH_UNIT" not in statement.group(0):
                continue
            plain = "".join(statement.group(0).split())
            found.append(plain)
            units.add(_unit_of(plain))
    if not units:
        found += ["".join(m.group(0).split()) for m in _LENGTH_UNIT.finditer(text)]
    return tuple(sorted(units)), tuple(found)


def _unit_of(statement: str) -> str:
    conversion = _CONVERSION.search(statement)
    if conversion is not None:
        name = conversion.group(1).upper()
        return _CONVERSION_NAMES.get(name, name.lower())
    si = _SI_UNIT.search(statement)
    if si is not None:
        prefix = si.group(1).replace("$", "")
        return _UNIT_NAMES.get(prefix, prefix.strip(".").lower() + " metre")
    return "unknown"


def open_step(
    path: str | Path, *, unit: str, axes: AxesMap, declared_at: str | None = None
) -> CadSession:
    """Open a STEP file in the CAD kernel. `unit` is the unit of the file (`"mm"`, `"m"`,
    `"inch"`); a file whose text declares another unit, or no unit that can be read, is refused.
    Two sessions can be open at one time. `declared_at` is the site that the errors name: None
    takes the line of user code that calls `open_step` (the `hs` command gives its text)."""
    site = caller_site() if declared_at is None else str(declared_at)
    owner = f"STEP file {str(path)!r}"
    if unit not in UNITS:
        raise refused(owner, f"unit={unit!r} is not one of {', '.join(map(repr, UNITS))}", site,
                      field="unit")
    if not isinstance(axes, AxesMap):
        raise refused(owner, f"axes is {type(axes).__name__}, give an AxesMap", site,
                      field="axes")
    file = Path(path)
    if not file.is_file():
        raise refused(owner, "there is no file at this path", site, path=str(file))
    kernel.size_guard(file, kernel.LARGEST_STEP_FILE_MB, "a STEP file",
                      "export only the solids that the craft cuts")
    raw = file.read_bytes()
    units, found = read_unit(raw.decode("latin-1"))
    if len(units) != 1:
        what = ("no length unit can be read from the file" if not units else
                f"the file declares {len(units)} length units ({', '.join(map(repr, units))})")
        raise refused(
            owner,
            f"{what}; statements found: {'; '.join(found) if found else 'none'}",
            site,
            unit=unit,
            file_units=list(units),
            found=list(found),
        )
    declared = units[0]
    if declared != unit:
        raise refused(
            owner,
            f"the file declares the unit {declared!r} and the caller gives unit={unit!r}",
            site,
            unit=unit,
            file_unit=declared,
            found=list(found),
        )
    source = SourceFile(str(path), hashlib.sha256(raw).hexdigest())
    return CadSession(source, unit, axes, kernel.load(str(file), site), site)


class CadSession:
    """An open STEP file in the CAD kernel. Make it with `open_step`.

    `source` is the file and its SHA-256. The solids are known by their index in `solids()`.
    All values are in body axes and metres.
    """

    __slots__ = ("_model", "axes", "declared_at", "source", "unit")

    def __init__(
        self, source: SourceFile, unit: str, axes: AxesMap, model: kernel.Model, site: str
    ) -> None:
        self.source: SourceFile = source
        self.unit: str = unit
        self.axes: AxesMap = axes
        self.declared_at: str = site
        self._model: kernel.Model | None = model

    def __repr__(self) -> str:
        state = "open" if self._model is not None else "closed"
        return f"CadSession({self.source.path!r}, unit={self.unit!r}, {state})"

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Let the model of the kernel go. A second call does nothing."""
        self._model = None

    @property
    def _owner(self) -> str:
        return f"CAD session of {self.source.path!r}"

    def _check_open(self, site: str) -> kernel.Model:
        """The model; refused on a closed session."""
        if self._model is None:
            raise refused(self._owner, "the session is closed; open the file again with "
                          "open_step", site)
        return self._model

    def _solid(self, solid: object, site: str) -> tuple[kernel.Model, int]:
        """The model and the index of a solid; refused on a closed session."""
        model = self._check_open(site)
        known = list(range(len(model.solids)))
        if isinstance(solid, bool) or not isinstance(solid, int | np.integer) or not (
            0 <= int(solid) < len(model.solids)
        ):
            raise UnknownKeys(
                f"{self._owner}: no solid {solid!r}; the solids are {known}, called at {site}",
                data={"owner": self._owner, "solid": str(solid), "known": known, "site": site},
            )
        return model, int(solid)

    def solids(self) -> tuple[SolidInfo, ...]:
        """The solid table: one row per solid of the file, in body axes."""
        site = caller_site()
        model = self._check_open(site)
        rows = []
        for index in range(len(model.solids)):
            body, volume, faces = self._box(index, site)
            rows.append(SolidInfo(index, _vec3(body.min(axis=0)), _vec3(body.max(axis=0)),
                                  volume, faces, declared_at=site))
        return tuple(rows)

    def distance_m(self, solid: int, points_m: ArrayLike) -> NDArray[np.float64]:
        """The exact distance of each point (body axes, m) to the faces of the solid: shape
        (n,) for n points, (1,) for one point. A point inside the solid gets its distance to
        the surface, not 0. A distance that the kernel fails to compute raises
        `InvalidGeometry` with the solid, the face and the point."""
        site = caller_site()
        model, index = self._solid(solid, site)
        points = self._points(points_m, site)
        try:
            return kernel.distances(model, index, self.axes.to_cad(points, unit=self.unit), site)
        except InvalidGeometry as error:
            k = int(str(error.data["point"]))
            point = _vec3(points[k])
            raise InvalidGeometry(
                f"{self._owner}: the kernel could not measure the distance of point {point} "
                f"(body axes, m) to face {error.data['face']} of solid {solid}, called at {site}",
                data={**error.data, "owner": self._owner, "solid": int(solid), "point_m": point},
            ) from None

    def surface_points(self, solid: int, spacing_m: float) -> NDArray[np.float64]:
        """Points on the faces of the solid, `spacing_m` or less apart (body axes, m): a grid
        on each face and points along each edge (`kernel.surface_nodes` gives the rule)."""
        site = caller_site()
        model, index = self._solid(solid, site)
        spacing = check_positive(self._owner, "spacing_m", spacing_m, site)
        return self.axes.to_body(kernel.surface_nodes(model, index, spacing, site),
                                 unit=self.unit)

    def _points(self, points_m: ArrayLike, site: str) -> NDArray[np.float64]:
        try:
            points = np.asarray(points_m, dtype=float)
        except (TypeError, ValueError):
            points = np.zeros((0, 0))
        points = points.reshape(1, -1) if points.ndim == 1 else points
        if points.ndim != 2 or points.shape[1] != 3 or not np.all(np.isfinite(points)):
            raise refused(self._owner, "points_m must be finite points of 3 coordinates, "
                          "shape (3,) or (n, 3)", site, field="points_m")
        return points

    def section_loop(
        self, solid: int, point_m: Vec3, normal: Vec3, *, samples: int = 200
    ) -> SectionLoop:
        """The one closed loop of the section of the solid by the plane through `point_m`
        normal to `normal` (body axes): about `DENSE_POINTS * samples` points of the kernel.

        Refused: a plane that gives no loop or more than one."""
        site = caller_site()
        self._solid(solid, site)
        owner = self._owner
        point = check_vec3(owner, "point_m", point_m, site)
        given = np.array(check_direction(owner, "normal", normal, site))
        _check_samples(owner, samples, site)
        return self._loop(int(solid), point, _vec3(given / np.linalg.norm(given)), samples,
                          site)

    def cut(
        self,
        solid: int,
        point_m: Vec3,
        normal: Vec3,
        *,
        upper: Vec3,
        samples: int = 200,
    ) -> SectionCut:
        """The section of the solid by the plane through `point_m` normal to `normal` (body
        axes). `upper` is a direction toward the upper side of the section. The result has about
        `samples` points, more where the loop bends (the leading edge); its corners are kept.

        Refused: a plane that gives no loop or more than one, a chord line more than 45 degrees
        from body x, an `upper` that chooses no side."""
        site = caller_site()
        self._solid(solid, site)
        owner = self._owner
        point = check_vec3(owner, "point_m", point_m, site)
        given = np.array(check_direction(owner, "normal", normal, site))
        up = np.array(check_direction(owner, "upper", upper, site))
        _check_samples(owner, samples, site)
        loop = self._loop(int(solid), point, _vec3(given / np.linalg.norm(given)), samples,
                          site)
        plane = (loop.plane_point_m, loop.plane_normal)
        return _section(loop.loop_m, list(loop.joints), plane, up, samples, owner,
                        _where(plane), self._data(int(solid), plane, site))

    def _data(self, solid: int, plane: tuple[Vec3, Vec3], site: str) -> dict[str, object]:
        return {"owner": self._owner, "solid": solid, "plane_point_m": plane[0],
                "plane_normal": plane[1], "site": site}

    def _loop(self, solid: int, point: Vec3, unit_normal: Vec3, samples: int,
              site: str) -> SectionLoop:
        """The loop of a plane (a unit normal) whose values are checked."""
        model, index = self._solid(solid, site)
        owner = self._owner
        plane = (point, unit_normal)
        where = _where(plane)
        data = self._data(solid, plane, site)
        box, _, _ = self._box(solid, site)
        side = (box - np.array(point)) @ np.array(unit_normal)
        loops: list[tuple[NDArray[np.float64], list[int]]] = []
        if side.min() < 0.0 < side.max():
            rotation = self.axes.rotation
            curves = kernel.section(
                model, index, self.axes.to_cad(point, unit=self.unit),
                np.array(unit_normal) @ rotation, DENSE_POINTS * samples, site)
            body = [(a, b, self.axes.to_body(xyz, unit=self.unit)) for a, b, xyz in curves]
            loops = _chain(body, owner, where, data)
        if len(loops) != 1:
            text = "misses the solid: no loop" if not loops else f"gives {len(loops)} loops"
            raise InvalidGeometry(
                f"{owner}: {where} {text} on solid {solid}; a cut needs one closed loop, "
                f"called at {site}",
                data={**data, "loops": len(loops)},
            )
        loop, joints = loops[0]
        return SectionLoop(point, unit_normal, loop, tuple(joints))

    def _box(self, solid: int, site: str) -> tuple[NDArray[np.float64], float, int]:
        """The 8 corners of the box of a solid in body axes, its volume and its face count."""
        box, volume, faces = kernel.volume_info(*self._solid(solid, site), site)
        corners = np.array([[box[3 * i], box[3 * j + 1], box[3 * k + 2]]
                            for i in (0, 1) for j in (0, 1) for k in (0, 1)])
        return self.axes.to_body(corners, unit=self.unit), volume, faces


def _where(plane: tuple[Vec3, Vec3]) -> str:
    return f"the plane through {plane[0]} normal to {plane[1]}"


def _chain(
    curves: list[tuple[int, int, NDArray[np.float64]]],
    owner: str,
    where: str,
    data: dict[str, object],
) -> list[tuple[NDArray[np.float64], list[int]]]:
    """Join the curves of a cut into closed loops by their vertex ids. Each loop is its points
    (the first point not repeated at the end) and the indices of its vertices (the joints of
    two curves)."""
    at: dict[int, list[int]] = {}
    for k, (a, b, _) in enumerate(curves):
        at.setdefault(a, []).append(k)
        if b != a:
            at.setdefault(b, []).append(k)
    unused = set(range(len(curves)))
    loops = []
    while unused:
        k = min(unused)
        unused.remove(k)
        start, end, first = curves[k]
        pieces = [first]
        while end != start:
            following = [j for j in at[end] if j in unused]
            if not following:
                raise InvalidGeometry(
                    f"{owner}: {where} gives a loop that is not closed (at vertex {end}), called "
                    f"at {data['site']}",
                    data={**data, "vertex": end},
                )
            j = following[0]
            unused.remove(j)
            a, b, xyz = curves[j]
            pieces.append(xyz if a == end else xyz[::-1])
            end = b if a == end else a
        points = np.vstack([piece[:-1] for piece in pieces])
        joints = np.cumsum([0] + [len(piece) - 1 for piece in pieces[:-1]])
        # remove repeated points (a curve of zero length); keep the joints on the points left
        step = np.linalg.norm(points - np.roll(points, 1, axis=0), axis=1)
        keep = step > 0.0
        keep[0] = True
        new_index = np.cumsum(keep) - 1
        loops.append((points[keep], sorted({int(new_index[j]) for j in joints})))
    return loops


def _hull(points: NDArray[np.float64]) -> NDArray[np.intp]:
    """The indices of the convex hull of 2-D points, counterclockwise (monotone chain)."""
    order = np.lexsort((points[:, 1], points[:, 0]))
    xy = [(float(x), float(y)) for x, y in points]

    def half(indices: NDArray[np.intp]) -> list[int]:
        chain: list[int] = []
        for i in indices.tolist():
            bx, by = xy[i]
            while len(chain) >= 2:
                (ox, oy), (ax, ay) = xy[chain[-2]], xy[chain[-1]]
                if (ax - ox) * (by - oy) - (ay - oy) * (bx - ox) > 0.0:
                    break
                chain.pop()
            chain.append(i)
        return chain

    lower, upper = half(order), half(order[::-1])
    return np.array(lower[:-1] + upper[:-1], dtype=np.intp)


def _farthest_pair(points: NDArray[np.float64]) -> tuple[int, int]:
    """The two points farthest apart: rotating calipers over the convex hull (exact). Plain
    floats in the loop: numpy calls on two values cost more than the arithmetic."""
    hull = _hull(points)
    h = [(float(x), float(y)) for x, y in points[hull]]
    m = len(h)
    if m < 3:
        return int(hull[0]), int(hull[-1])

    def area(i: int, j: int, k: int) -> float:
        (ax, ay), (bx, by), (cx, cy) = h[i], h[j], h[k]
        return abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax))

    best, pair = -1.0, (0, 0)
    j = 1
    for i in range(m):
        i2 = (i + 1) % m
        while area(i, i2, (j + 1) % m) > area(i, i2, j):
            j = (j + 1) % m
        for a in (i, i2):
            d = (h[a][0] - h[j][0]) ** 2 + (h[a][1] - h[j][1]) ** 2
            if d > best:
                best, pair = d, (a, j)
    return int(hull[pair[0]]), int(hull[pair[1]])


def _turn(points: NDArray[np.float64]) -> NDArray[np.float64]:
    """The turning angle at each vertex of a closed loop."""
    into = points - np.roll(points, 1, axis=0)
    out = np.roll(points, -1, axis=0) - points
    cos = np.sum(into * out, axis=1) / (np.linalg.norm(into, axis=1) * np.linalg.norm(out, axis=1))
    return np.arccos(np.clip(cos, -1.0, 1.0))


def _base(
    loop: NDArray[np.float64],
    joint_set: set[int],
    turn: NDArray[np.float64],
    i_far: int,
    size: float,
) -> tuple[int, int] | None:
    """The other corner of the trailing-edge base, and the way (+1 or -1 along the loop) from
    the far corner `i_far` to it; None when the far point has no base.

    A base is one curve of the loop (from one vertex to the next) that starts at `i_far`, has a
    corner (a turn above `CORNER_TURN`) at each end, and is not longer than `TE_BASE` times
    `size` (the distance of the farthest pair). A rounded base, or a base of two curves, is not
    found: the farthest-pair rule then holds."""
    if i_far not in joint_set or turn[i_far] <= CORNER_TURN:
        return None
    n = len(loop)
    arc = np.linalg.norm(np.roll(loop, -1, axis=0) - loop, axis=1)  # from k to k + 1
    best, found = math.inf, None
    for way in (1, -1):
        k, length = i_far, 0.0
        while True:
            length += float(arc[k] if way == 1 else arc[(k - 1) % n])
            k = (k + way) % n
            if k in joint_set or k == i_far:
                break
        if k != i_far and turn[k] > CORNER_TURN and length <= TE_BASE * size and length < best:
            best, found = length, (k, way)
    return found


def _section(
    loop: NDArray[np.float64],
    joints: list[int],
    plane: tuple[Vec3, Vec3],
    up: NDArray[np.float64],
    samples: int,
    owner: str,
    where: str,
    data: dict[str, object],
) -> SectionCut:
    """Chord line, twist and shape of one closed loop in a plane (body axes)."""
    site = str(data["site"])
    normal = np.array(plane[1])
    n = len(loop)
    # 2-D coordinates in the plane for the hull
    along = np.eye(3)[int(np.argmin(np.abs(normal)))]
    a = np.cross(normal, along)
    a /= np.linalg.norm(a)
    b = np.cross(normal, a)
    flat = np.column_stack([loop @ a, loop @ b])
    i, j = _farthest_pair(flat)
    i_far = j if loop[i][0] > loop[j][0] else i  # the aft one of the farthest pair

    # the trailing-edge base: a straight curve of the loop at the aft end, between two corners
    turn = _turn(loop)
    joint_set = set(joints)
    base = _base(loop, joint_set, turn, i_far, float(np.linalg.norm(flat[i] - flat[j])))
    if base is None:
        te = loop[i_far]
    else:
        te = 0.5 * (loop[i_far] + loop[base[0]])
    i_le = int(np.argmax(np.linalg.norm(loop - te, axis=1)))
    le = loop[i_le]
    chord = float(np.linalg.norm(te - le))
    c = (te - le) / chord
    angle = math.acos(min(1.0, abs(float(c[0]))))
    if angle > CHORD_LIMIT:
        raise InvalidGeometry(
            f"{owner}: {where} gives a chord line {math.degrees(angle):.1f} degrees from the body "
            f"x axis; the limit is {math.degrees(CHORD_LIMIT):.0f} degrees, called at {site}",
            data={**data, "chord_angle_rad": angle},
        )
    # the station rule: -X in the plane, the upper normal u0, the normal of the chord u_c
    back = np.array([-1.0, 0.0, 0.0])
    e1 = back - float(back @ normal) * normal
    e1 /= np.linalg.norm(e1)
    u0 = np.cross(normal, e1)
    side = float(u0 @ up)
    if abs(side) < UPPER_LIMIT * float(np.linalg.norm(up)):
        raise refused(
            owner,
            f"upper={_vec3(up)} is (almost) in the plane spanned by -X and the plane normal, so "
            f"it chooses no side: give a direction toward the upper side, across the chord line",
            site,
            field="upper",
        )
    sign = 1.0 if side > 0.0 else -1.0
    u0 *= sign
    u_c = sign * np.cross(normal, c)
    twist = math.atan2(-float(c @ u0), float(c @ e1))

    # Selig order: from the trailing edge over the upper side to the leading edge and back. In
    # the axes (c, u_c) this is counterclockwise: go the way of positive signed area.
    x, y = (loop - le) @ c, (loop - le) @ u_c
    area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    way = 1 if area > 0.0 else -1
    n = len(loop)
    if base is None:  # start and end at the trailing edge
        first, steps = i_far, n
    else:  # from one corner round the leading edge to the other, not over the base
        corner, base_way = base
        first, last = (corner, i_far) if base_way == way else (i_far, corner)
        steps = (way * (last - first)) % n
    order_array = np.array([(first + way * s) % n for s in range(steps + 1)])
    position_le = int(np.flatnonzero(order_array == i_le)[0])
    line = loop[order_array]

    # the result points: the ends, the leading edge and the joints, then points at equal steps
    # of half length and half turning (the turning at the joints left out)
    keep = {0, len(line) - 1, position_le}
    keep |= {s for s, k in enumerate(order_array) if int(k) in joint_set}
    step = np.linalg.norm(np.diff(line, axis=0), axis=1)
    bend = np.zeros(len(line))
    bend[1:-1] = turn[order_array[1:-1]]
    bend[[s for s in keep if 0 < s < len(line) - 1]] = 0.0
    measure = np.concatenate([[0.0], np.cumsum(step)]) / step.sum()
    if bend.sum() > 0.0:
        measure = 0.5 * measure + 0.5 * np.cumsum(bend) / bend.sum()
    targets = np.linspace(0.0, 1.0, max(2, samples - len(keep) + 2))[1:-1]
    nearest = np.clip(np.searchsorted(measure, targets), 0, len(line) - 1)
    chosen = np.array(sorted(keep | {int(s) for s in nearest}))
    points = line[chosen]
    xy = np.column_stack([(points - le) @ c, (points - le) @ u_c]) / chord
    return SectionCut(
        plane_point_m=plane[0],
        plane_normal=plane[1],
        loop_m=points if base is not None else points[:-1],
        leading_edge_m=_vec3(le),
        trailing_edge_m=_vec3(te),
        chord_m=chord,
        twist_rad=twist,
        xy=xy,
        te_gap=float(np.linalg.norm(xy[0] - xy[-1])),
    )
