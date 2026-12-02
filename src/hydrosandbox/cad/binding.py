"""The CAD binding: from the solids of a STEP file to the parts of a craft.

A `Binding` keeps the choices of the user: the file (`SourceFile`), its unit and its axes map,
and for each part the solid and the stations. A solid is known by its measured row of the solid
table (`SolidInfo`), not by its index: `find_solid` finds the one row of the file that matches.
`apply` cuts the solids and makes the parts. `deviation` measures how far the loft of a part is
from the CAD surface; an importer puts the result in its `ImportReport`. In a project folder a
binding is `cad_binding.json` (`hydrosandbox.project.project`).

A binding is for one file: `apply` and `deviation` refuse a session whose file has another
SHA-256, another unit or another axes map than the binding.

A lifting part (`LiftingBinding`: a `Foil` or a `Strut`, with no flap) is cut by the station rule
of `hydrosandbox.definition.typed_shape`:

1. First pass: at each station, a cut with the plane normal to the `lateral` axis. Its leading
   edge gives `E_k`.
2. The lateral direction `m_k`, the upper normal `u0_k`, the mitre scale `sigma_k` and the shear
   `kappa_k` of each station come from the `E_k` (station rule).
3. Second pass: at each station, the loop of the plane through `E_k` normal to `m_k`. The section
   is the inverse of the station rule applied to that loop (below), so that the loft gives the
   loop back at the station.
4. A second pass that moves a leading edge by more than `LE_MOVE` of its chord repeats one time
   from step 2. A leading edge that still moves by more than `LE_MOVE` in the repeat pass raises
   `InvalidGeometry` with the part, the station and the move.
5. The round, thick end of each section must be forward: a section whose thickness at
   `ROUND_NOSE_AT[0]` of the chord is below its thickness at `ROUND_NOSE_AT[1]` is refused
   (`InvalidGeometry`). The trailing edge of a cut is the aft end by body x, so an axes map
   whose forward axis points aft gives sections that are thick at the trailing edge. A wedge
   section (thick aft) is refused by the same rule. An axes map that turns the craft upside
   down is not found: the shape cannot tell it (a stabiliser can be inverted on purpose).

The inverse of the station rule. The rule makes the station curve `P = E + ch [a (-X) + b (sigma
u0 - kappa X)]`. In the plane of station k, a point of the loop has `alpha` along -X and `beta`
along `u0_k`, measured from a point `R` of the loop. The binding takes the mitre out: `beta' =
beta / sigma_k`, `alpha' = alpha - kappa_k beta'`. The changed loop is a section with no bend:
`section_of` gives its chord line, its chord, its twist and its unit-chord shape, by the rule of
the session (the trailing-edge point at the middle of the base, the leading edge the point
farthest from it). The leading edge of the section is `R`, and `R` must be the leading edge of
the changed loop. The change is linear, so the leading edge is the same point of the loop for
each `R`: the binding starts with the leading edge of the cut and repeats until the point does
not change (two passes). With no bend (`sigma` 1, `kappa` 0) the section is the cut.

The upper side. The station rule fixes it by the order of the sections: `u0 = (-X) x m`. A
foil listed along +y has its upper side toward -z. So `LiftingBinding.upper` must be
`(-X) x lateral`; it is a check that the user and the rule agree.

A pod (`PodBinding`) is a body of revolution about body x. Its stations are distances along -x
from the front end of the box of the solid (the nose). Each station cuts the solid with a plane
normal to x; its radius is the radius of the circle with the area of the cut. The nose point is
the centre of area of the first cut, moved to the front end of the box. The last station of the
pod is the back end of the box. A solid that is not a body of revolution about an axis along x
is only approximated. No position gate judges a pod.
"""

from __future__ import annotations

import contextlib
import itertools
import math
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import (
    check_items,
    check_name,
    check_real,
    check_type,
    owner_text,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.cad.session import (
    UNITS,
    AxesMap,
    CadSession,
    SectionCut,
    SectionLoop,
    SolidInfo,
    section_of,
)
from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.definition.parts import Foil, Joint, LiftingPart, Mount, Pod, Section, Strut
from hydrosandbox.definition.typed_shape import StationFrames, typed_shape
from hydrosandbox.errors import DuplicateName, InvalidDefinition, InvalidGeometry, UnknownKeys
from hydrosandbox.mesh.import_report import PartDeviation, SourceFile
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.position import distance_to_triangles, loft_triangles

KINDS = ("foil", "strut")
"""The kinds of a `LiftingBinding`."""

LATERAL_AXES = MappingProxyType({
    "+y": (0.0, 1.0, 0.0), "-y": (0.0, -1.0, 0.0), "+z": (0.0, 0.0, 1.0), "-z": (0.0, 0.0, -1.0),
})
"""The body axes along which the stations of a lifting part can go, and their unit vectors.
The same names give the upper side."""

RULE_UPPER = MappingProxyType({"+y": "-z", "-y": "+z", "+z": "+y", "-z": "-y"})
"""The upper side of a section whose lateral direction is the key: `(-X) x lateral` (station
rule)."""

LE_MOVE = 1e-4
"""A second pass that moves a leading edge by more than this fraction of its chord repeats one
time. The value of the brief of Task 7: a first setting, not physics."""

DEVIATION_AROUND = 400
"""The points of each loop of the loft that `deviation` measures. The loop is cosine-spaced:
at the leading edge of a NACA 0012 its chordal error is about (2 pi / around)^2 / 16 = 1.5e-5
of the chord, far below the gate limit (1e-2 of the mean chord). A first setting of a mesh
guard, not physics."""

COVERAGE_SPACING = 0.02
"""The spacing of the CAD surface points of `deviation`, as a fraction of the mean chord of the
part. A first setting of a mesh guard, not physics."""

_GROUP = 32
"""Triangles in one group of `_to_triangles`, and points in one block of its box bound. A
speed setting only."""

ROUND_NOSE_AT = (0.05, 0.95)
"""The two chord fractions of the check of step 5 (module docstring): the thickness at the first
must not be below the thickness at the second. First setting of a guard, not physics."""

_LE_PASSES = 4
"""The most passes of the leading-edge search of the inverse. Two are enough (module
docstring); more means a fault."""


def _text(owner: str, label: str, value: object, site: str) -> str:
    if not isinstance(value, str):
        raise refused(owner, f"{label}={value!r} must be a text", site, field=label)
    return value


def _stations(owner: str, values: object, fewest: int, site: str) -> tuple[float, ...]:
    """The stations: `fewest` or more finite values that increase."""
    items = check_items(owner, "stations_m", values, None, site)
    stations = tuple(check_real(owner, "stations_m", item, site) for item in items)
    if len(stations) < fewest:
        raise refused(owner, f"stations_m has {len(stations)} value(s), give {fewest} or more",
                      site, field="stations_m")
    if any(b <= a for a, b in itertools.pairwise(stations)):
        raise refused(owner, f"stations_m={stations} must increase", site, field="stations_m")
    return stations


@dataclass(frozen=True)
class LiftingBinding:
    """A lifting part cut from a solid: a `Foil` (`kind="foil"`) or a `Strut` (`kind="strut"`).

    - `solid`: the measured row of the solid table that the user chose. `apply` finds the solid
      by it (`find_solid`), not by its index.
    - `stations_m`: positions along the body axis `lateral` (`"+y"`, `"-y"`, `"+z"` or `"-z"`),
      in metres, increasing in the order of the sections. Two or more.
    - `upper`: the body axis toward the upper side. It must be `RULE_UPPER[lateral]`, the upper
      side by the station rule (module docstring): `"-z"` for a foil listed along `"+y"`,
      `"+y"` for a strut listed along `"+z"` (from its root down).
    - `on`: the joint or the mount of the part (None: the body).
    """

    name: str
    kind: str
    solid: SolidInfo
    stations_m: tuple[float, ...]
    lateral: str
    upper: str
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("lifting binding", self.name, site)
        owner = owner_text("binding of", self.name)
        if self.kind not in KINDS:
            raise refused(owner, f"kind={self.kind!r} is not one of {', '.join(KINDS)}", site,
                          field="kind")
        check_type(owner, "solid", self.solid, SolidInfo, site)
        object.__setattr__(self, "stations_m", _stations(owner, self.stations_m, 2, site))
        names = ", ".join(LATERAL_AXES)
        for label in ("lateral", "upper"):
            value = _text(owner, label, getattr(self, label), site)
            if value not in LATERAL_AXES:
                raise refused(owner, f"{label}={value!r} is not one of {names}", site,
                              field=label)
        if self.upper[1] == self.lateral[1]:
            raise refused(owner, f"upper={self.upper!r} is along lateral={self.lateral!r}: it "
                          "chooses no side", site, field="upper")
        rule = RULE_UPPER[self.lateral]
        if self.upper != rule:
            other = {v: k for k, v in RULE_UPPER.items()}[self.upper]
            raise refused(
                owner,
                f"upper={self.upper!r} is the lower side by the station rule: the upper side of "
                f"sections listed along lateral={self.lateral!r} is {rule!r} ((-X) x lateral); "
                f"give upper={rule!r}, or list the stations along lateral={other!r}",
                site,
                field="upper",
                rule_upper=rule,
            )
        if self.on is not None and not isinstance(self.on, Joint | Mount):
            raise refused(owner, f"on is {type(self.on).__name__}, give hs.Joint, hs.Mount or None",
                          site, field="on")


@dataclass(frozen=True)
class PodBinding:
    """A pod cut from a solid: a body of revolution about body x (module docstring).

    `stations_m` are distances along -x from the front end of the box of the solid, in metres,
    increasing, each above 0 and below the length of the box. One or more. `apply` adds the nose
    and the back end, both of radius 0.
    """

    name: str
    solid: SolidInfo
    stations_m: tuple[float, ...]
    on: Joint | Mount | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site = self.declared_at
        check_name("pod binding", self.name, site)
        owner = owner_text("binding of", self.name)
        check_type(owner, "solid", self.solid, SolidInfo, site)
        stations = _stations(owner, self.stations_m, 1, site)
        if stations[0] <= 0.0:
            raise refused(owner, f"stations_m={stations} must be above 0 (the nose)", site,
                          field="stations_m")
        object.__setattr__(self, "stations_m", stations)
        if self.on is not None and not isinstance(self.on, Joint | Mount):
            raise refused(owner, f"on is {type(self.on).__name__}, give hs.Joint, hs.Mount or None",
                          site, field="on")


@dataclass(frozen=True)
class Binding:
    """The CAD binding of a craft: the STEP file, its unit, its axes map and the parts.

    `unit` and `axes` are those of `open_step`; the solid rows of the parts are in the body axes
    that `axes` gives. The parts have different names.
    """

    source: SourceFile
    unit: str
    axes: AxesMap
    parts: tuple[LiftingBinding | PodBinding, ...]
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        owner, site = "CAD binding", self.declared_at
        check_type(owner, "source", self.source, SourceFile, site)
        if self.unit not in UNITS:
            raise refused(owner, f"unit={self.unit!r} is not one of "
                          f"{', '.join(map(repr, UNITS))}", site, field="unit")
        check_type(owner, "axes", self.axes, AxesMap, site)
        parts = check_items(owner, "parts", self.parts, None, site)
        wrong = [type(p).__name__ for p in parts if not isinstance(p, LiftingBinding | PodBinding)]
        if wrong:
            raise refused(owner, f"parts holds {', '.join(wrong)}; give LiftingBinding and "
                          "PodBinding items", site, field="parts")
        names = [part.name for part in parts if isinstance(part, LiftingBinding | PodBinding)]
        twice = sorted({name for name in names if names.count(name) > 1})
        if twice:
            raise DuplicateName(
                f"{owner}: two parts named {', '.join(twice)}, declared at {site}",
                data={"owner": owner, "duplicates": twice, "site": site},
            )
        object.__setattr__(self, "parts", parts)


@dataclass(frozen=True, eq=False)
class BoundParts:
    """The result of `apply`, by part name.

    - `parts`: the `Foil`, `Strut` or `Pod` of each binding. A lifting part has no flap: add
      the flaps with `dataclasses.replace`.
    - `cuts`: for each lifting part, the cut of the last pass at each station, as the session
      gives it (`section_of` of the loop, in the plane of the station). A pod has no cuts.

    A result is a computed value: it compares and hashes by identity.
    """

    parts: Mapping[str, Foil | Strut | Pod]
    cuts: Mapping[str, tuple[SectionCut, ...]]

    def __post_init__(self) -> None:
        object.__setattr__(self, "parts", MappingProxyType(dict(self.parts)))
        object.__setattr__(self, "cuts", MappingProxyType(dict(self.cuts)))


def _row_text(row: SolidInfo) -> str:
    extent = ", ".join(f"{v:.4g}" for v in row.extent_m)
    low = ", ".join(f"{v:.4g}" for v in row.bbox_min_m)
    return (f"solid {row.index}: box from ({low}) m, extent ({extent}) m, volume "
            f"{row.volume_m3:.4g} m3, {row.faces} faces")


def find_solid(session: CadSession, wanted: SolidInfo) -> int:
    """The index of the one solid of the session that matches `wanted`: the box and the volume
    within a relative 1e-3 (`SolidInfo.matches`) and the same face count. Raises `UnknownKeys`
    with the table of the file when no solid or more than one matches."""
    site = caller_site()
    check_type("find_solid", "wanted", wanted, SolidInfo, site)
    return _find(session, wanted, "find_solid", site)


def _find(session: CadSession, wanted: SolidInfo, owner: str, site: str) -> int:
    table = session.solids()
    matches = [row.index for row in table if wanted.matches(row) and row.faces == wanted.faces]
    if len(matches) == 1:
        return matches[0]
    found = "no solid" if not matches else f"{len(matches)} solids ({matches})"
    path = session.source.path
    raise UnknownKeys(
        f"{owner}: {found} of {path!r} match the wanted {_row_text(wanted)} (box and volume "
        f"within 1e-3, the same face count); the solids of the file: "
        f"{'; '.join(_row_text(row) for row in table)}; called at {site}",
        data={"owner": owner, "file": path, "wanted": wanted.as_row(),
              "table": [row.as_row() for row in table], "matches": matches, "site": site},
    )


def _check_session(binding: Binding, session: CadSession, owner: str, site: str) -> None:
    """Refuse a session of another file (SHA-256), or with another unit or axes map."""
    check_type(owner, "session", session, CadSession, site)
    if session.source.sha256 != binding.source.sha256:
        raise refused(
            owner,
            f"the session reads {session.source.path!r} with SHA-256 {session.source.sha256}; "
            f"the binding is for {binding.source.path!r} with SHA-256 "
            f"{binding.source.sha256}: open the file of the binding, or make a binding of this "
            "file",
            site,
            field="session",
            session_file=session.source.path,
            session_sha256=session.source.sha256,
            binding_file=binding.source.path,
            binding_sha256=binding.source.sha256,
        )
    if session.unit != binding.unit or session.axes != binding.axes:
        raise refused(
            owner,
            f"the session reads {session.source.path!r} with unit {session.unit!r} and axes "
            f"{session.axes}; the binding has unit {binding.unit!r} and axes {binding.axes}: "
            "open the file with the unit and the axes of the binding",
            site,
            field="session",
        )


def apply(binding: Binding, session: CadSession) -> BoundParts:
    """Cut the solids of `session` and make the parts of `binding` (module docstring).

    Raises `InvalidDefinition` for a session of another file (SHA-256), unit or axes map,
    `UnknownKeys` when the solid of a part is not in the file (`find_solid`), and the error of
    the session, with the part and the station added (`part`, `station`, `station_m` in the
    data), when a station gives no loop or more than one. Raises `InvalidGeometry` when a
    leading edge still moves by more than `LE_MOVE` in the repeat pass."""
    site = caller_site()
    check_type("apply", "binding", binding, Binding, site)
    _check_session(binding, session, "apply", site)
    parts: dict[str, Foil | Strut | Pod] = {}
    cuts: dict[str, tuple[SectionCut, ...]] = {}
    for item in binding.parts:
        if isinstance(item, PodBinding):
            owner = owner_text("pod", item.name)
            parts[item.name] = _pod(session, _find(session, item.solid, owner, site), item, owner)
        else:
            owner = owner_text(item.kind, item.name)
            index = _find(session, item.solid, owner, site)
            parts[item.name], cuts[item.name] = _lifting(session, index, item, owner)
    return BoundParts(parts, cuts)


@contextlib.contextmanager
def _at_station(owner: str, name: str, k: int, station: float, axis: str) -> Iterator[None]:
    """Add the part and the station to an error of the session."""
    try:
        yield
    except (InvalidGeometry, InvalidDefinition) as error:
        raise type(error)(
            f"{owner}, station {k} at {station:g} m along {axis}: {error.message}",
            data={**error.data, "part": name, "station": k, "station_m": station},
        ) from None


def _lifting(
    session: CadSession, index: int, item: LiftingBinding, owner: str
) -> tuple[Foil | Strut, tuple[SectionCut, ...]]:
    axis = np.array(LATERAL_AXES[item.lateral])
    up = LATERAL_AXES[item.upper]
    edges = []
    for k, station in enumerate(item.stations_m):
        with _at_station(owner, item.name, k, station, item.lateral):
            cut = session.cut(index, _vec3(station * axis), _vec3(axis), upper=up)
        edges.append(cut.leading_edge_m)
    leading = np.array(edges)
    sections: list[Section] = []
    cuts: list[SectionCut] = []
    moves = np.zeros(len(item.stations_m))
    for _ in range(2):  # the second pass, and one repeat
        frames = _frames(item, leading)
        sections, cuts = [], []
        for k, station in enumerate(item.stations_m):
            with _at_station(owner, item.name, k, station, item.lateral):
                loop = session.section_loop(index, _vec3(leading[k]), _vec3(frames.m[k]))
                cut = section_of(loop, upper=_vec3(frames.u0[k]))
                sections.append(_inverse(loop, cut, frames, k, item))
            cuts.append(cut)
        found = np.array([section.le_m for section in sections])
        chords = np.array([section.chord_m for section in sections])
        moves = np.linalg.norm(found - leading, axis=1) / chords
        leading = found
        if float(np.max(moves)) <= LE_MOVE:
            break
    else:
        k = int(np.argmax(moves))
        station = item.stations_m[k]
        raise InvalidGeometry(
            f"{owner}, station {k} at {station:g} m along {item.lateral}: the leading edge still "
            f"moves by {moves[k]:.3g} of the chord in the repeat pass, more than LE_MOVE "
            f"{LE_MOVE:g}: the cut does not settle; move the station off a corner or a kink of "
            "the solid",
            data={"part": item.name, "station": k, "station_m": station,
                  "move": float(moves[k]), "limit": LE_MOVE},
        )
    for k, section in enumerate(sections):
        _round_nose_forward(section, k, item, session.axes, owner)
    kind = Foil if item.kind == "foil" else Strut
    part = kind(item.name, tuple(sections), on=item.on, declared_at=item.declared_at)
    return part, tuple(cuts)


def _round_nose_forward(
    section: Section, k: int, item: LiftingBinding, axes: AxesMap, owner: str
) -> None:
    """Refuse a section whose thickness near the leading edge is below its thickness near the
    trailing edge (step 5 of the module docstring)."""
    fore, aft = (float(v) for v in section.airfoil.thickness(np.array(ROUND_NOSE_AT)))
    if fore >= aft:
        return
    station = item.stations_m[k]
    raise InvalidGeometry(
        f"{owner}, station {k} at {station:g} m along {item.lateral}: the section is thinner "
        f"at {ROUND_NOSE_AT[0]:g} of the chord ({fore:.4g} of the chord) than at "
        f"{ROUND_NOSE_AT[1]:g} ({aft:.4g}): its round, thick end is aft. The likely cause is "
        f"the forward axis of the axes map (forward={axes.forward!r}, starboard="
        f"{axes.starboard!r}, down={axes.down!r}): it points aft; give the CAD axis that "
        "points forward",
        data={"part": item.name, "station": k, "station_m": station,
              "thickness_fore": fore, "thickness_aft": aft,
              "chord_fractions": list(ROUND_NOSE_AT),
              "axes": {"forward": axes.forward, "starboard": axes.starboard,
                       "down": axes.down, "origin": list(axes.origin)}},
    )


def _frames(item: LiftingBinding, edges: NDArray[np.float64]) -> StationFrames:
    """The frames of the station rule at the leading edges `edges`: the rule uses only the
    leading edges, so a part with these edges and any chord and airfoil gives them."""
    airfoil = Airfoil.naca4("0012", n=5)
    sections = tuple(Section(_vec3(edge), 1.0, airfoil, declared_at=item.declared_at)
                     for edge in edges)
    kind = Foil if item.kind == "foil" else Strut
    return typed_shape(kind(item.name, sections, declared_at=item.declared_at)).frames


def _inverse(
    loop: SectionLoop, cut: SectionCut, frames: StationFrames, k: int, item: LiftingBinding
) -> Section:
    """The section of station k whose station curve is the loop (module docstring)."""
    points = loop.loop_m
    back = np.array([-1.0, 0.0, 0.0])
    u0, sigma, kappa = frames.u0[k], float(frames.sigma[k]), float(frames.kappa[k])
    start = np.array(cut.leading_edge_m)
    edge = start
    for _ in range(_LE_PASSES):
        beta = (points - edge) @ u0 / sigma
        alpha = (points - edge) @ back - kappa * beta
        changed = edge + alpha[:, None] * back + beta[:, None] * u0
        plain = section_of(SectionLoop(_vec3(edge), _vec3(frames.m[k]), changed, loop.joints),
                           upper=_vec3(u0))
        i = int(np.argmin(np.linalg.norm(changed - np.array(plain.leading_edge_m), axis=1)))
        if np.array_equal(points[i], edge):
            airfoil = Airfoil.from_points(f"{item.name} {k}", plain.xy)
            return Section(_vec3(edge), plain.chord_m, airfoil, plain.twist_rad,
                           declared_at=item.declared_at)
        edge = points[i]
    raise InvalidGeometry(
        f"the leading edge of the section does not settle after {_LE_PASSES} passes (from "
        f"{_vec3(start)} to {_vec3(edge)})",
        data={"start_m": _vec3(start), "last_m": _vec3(edge)},
    )


def _pod(session: CadSession, index: int, item: PodBinding, owner: str) -> Pod:
    row = session.solids()[index]
    front, back = row.bbox_max_m[0], row.bbox_min_m[0]
    length = front - back
    middle = 0.5 * (np.array(row.bbox_min_m) + np.array(row.bbox_max_m))
    stations: list[tuple[float, float]] = [(0.0, 0.0)]
    nose: tuple[float, float, float] | None = None
    for k, station in enumerate(item.stations_m):
        with _at_station(owner, item.name, k, station, "-x from the nose"):
            if not station < length:
                raise InvalidGeometry(
                    f"the station is not inside the pod: the box of solid {index} is "
                    f"{length:.6g} m long",
                    data={"solid": index, "length_m": length},
                )
            point = (front - station, float(middle[1]), float(middle[2]))
            yz = session.section_loop(index, point, (1.0, 0.0, 0.0)).loop_m[:, 1:]
        area, centre = _area(yz)
        stations.append((station, math.sqrt(area / math.pi)))
        if nose is None:
            nose = (front, float(centre[0]), float(centre[1]))
    stations.append((length, 0.0))
    assert nose is not None  # one station or more (PodBinding)
    return Pod(item.name, nose, tuple(stations), on=item.on, declared_at=item.declared_at)


def _area(yz: NDArray[np.float64]) -> tuple[float, NDArray[np.float64]]:
    """The area (> 0) and the centre of area of a closed polygon (n, 2)."""
    following = np.roll(yz, -1, axis=0)
    cross = yz[:, 0] * following[:, 1] - following[:, 0] * yz[:, 1]
    signed = 0.5 * float(np.sum(cross))
    centre = np.sum((yz + following) * cross[:, None], axis=0) / (6.0 * signed)
    return abs(signed), centre


def deviation(
    part: LiftingPart, binding: Binding, session: CadSession, *, points: int = 1500
) -> PartDeviation:
    """The distance between the loft of `part` and the surface of its solid: the solid of the
    `LiftingBinding` of `binding` that has the name of the part.

    The session must read the file of the binding (the same SHA-256), with its unit and its axes
    map (`InvalidDefinition` if not). The loft is `loft(part)` at the section stations (no
    `eta`), with `DEVIATION_AROUND` points per loop.

    - `on_surface_max_m`: from the loft to the CAD faces (`CadSession.distance_m`, exact). The
      points are every loft point and the middle of each loft edge that joins two stations,
      thinned evenly to `points`.
    - `coverage_max_m`: from the CAD surface to the loft. The points are
      `CadSession.surface_points` of the solid, `COVERAGE_SPACING` x the mean chord apart, kept
      between the two end section planes of the part; the distance is `distance_to_triangles`
      to `loft_triangles` of the loft.
    - `uncovered_max_m`: the same distance for the CAD surface points outside the two end
      section planes (the tips beyond the end stations, a part cut short); 0 when there are
      none. No gate judges it.
    - `mean_m`, `p95_m`: the mean and the 95th percentile of the `on_surface` distances.
    - `points`: the number of distances, both directions (the uncovered points not counted).
    """
    site = caller_site()
    owner = "deviation"
    if not isinstance(part, Foil | Strut):
        raise refused(owner, f"part is {type(part).__name__}, give a Foil or a Strut", site,
                      field="part")
    check_type(owner, "binding", binding, Binding, site)
    items = [item for item in binding.parts if item.name == part.name]
    if not items or not isinstance(items[0], LiftingBinding):
        names = [item.name for item in binding.parts if isinstance(item, LiftingBinding)]
        raise UnknownKeys(
            f"{owner}: the binding has no lifting part named {part.name!r}; its lifting parts: "
            f"{', '.join(names) or 'none'}; called at {site}",
            data={"owner": owner, "unknown": [part.name], "known": names, "site": site},
        )
    item = items[0]
    owner = owner_text(item.kind, item.name)
    if isinstance(points, bool) or not isinstance(points, int) or points < 1:
        raise refused(owner, f"points={points!r} must be an integer >= 1", site, field="points")
    _check_session(binding, session, owner, site)
    index = _find(session, item.solid, owner, site)

    lofted = loft(part, around=DEVIATION_AROUND)
    # The middle of each loft edge that joins two stations: the loft is ruled point to point at
    # the same chordwise parameter s, the s of `loft` (cosine-spaced, around / 2 + 1 values).
    m = DEVIATION_AROUND // 2
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0
    shape = part.shape
    upper, lower = shape.surface(shape.stations, s)
    middle_upper = 0.5 * (upper[:-1] + upper[1:])
    middle_lower = 0.5 * (lower[:-1, 1:] + lower[1:, 1:])  # the leading edge is on the upper
    candidates = np.concatenate(
        (lofted.points, middle_upper.reshape(-1, 3), middle_lower.reshape(-1, 3)))
    count = min(points, len(candidates))
    pick = np.unique(np.round(np.linspace(0.0, len(candidates) - 1.0, count)).astype(np.intp))
    on_surface = session.distance_m(index, candidates[pick])

    spacing = COVERAGE_SPACING * shape.mean_chord_m
    cloud = session.surface_points(index, spacing)
    first, last = shape.station(0.0), shape.station(1.0)
    inside = ((cloud - first.le_m) @ first.lateral >= 0.0) & (
        (cloud - last.le_m) @ last.lateral <= 0.0)
    if not inside.any():
        raise InvalidGeometry(
            f"{owner}: no point of the surface of solid {index} is between the end section "
            f"planes of the part; called at {site}",
            data={"owner": owner, "solid": index, "site": site},
        )
    triangles = loft_triangles(lofted)
    coverage = _to_triangles(cloud[inside], triangles)
    outside = cloud[~inside]
    uncovered = float(_to_triangles(outside, triangles).max()) if len(outside) else 0.0

    # The identity of a part is in the document module, a higher layer: import it here, in the
    # function, as `hydrosandbox.mesh.position.source_position` does.
    from hydrosandbox.project.document import identity, to_document

    return PartDeviation(
        part=part.name,
        part_id=identity(to_document(part)),
        on_surface_max_m=float(on_surface.max()),
        coverage_max_m=float(coverage.max()),
        mean_m=float(on_surface.mean()),
        p95_m=float(np.percentile(on_surface, 95.0)),
        points=len(on_surface) + len(coverage),
        reference=f"exact distance to the CAD faces; CAD surface points at {spacing:.3g} m",
        uncovered_max_m=uncovered,
        declared_at=site,
    )


def _to_triangles(
    points: NDArray[np.float64], triangles: NDArray[np.float64]
) -> NDArray[np.float64]:
    """`distance_to_triangles(points, triangles)`, the same values, in less time for many long
    triangles. The triangles go in groups of at most `_GROUP` (split at the median of the
    centroids along the longest side of the box, again and again). The box of a group is a
    lower bound of the distance to its triangles: each point is measured against its nearest
    group first, then against each group whose box is nearer than the best distance found."""
    centroids = triangles.mean(axis=1)
    groups: list[NDArray[np.intp]] = []
    stack = [np.arange(len(triangles))]
    while stack:
        group = stack.pop()
        if len(group) <= _GROUP:
            groups.append(group)
            continue
        axis = int(np.argmax(np.ptp(centroids[group], axis=0)))
        order = group[np.argsort(centroids[group, axis], kind="stable")]
        half = len(order) // 2
        stack += [order[:half], order[half:]]
    low = np.array([triangles[group].reshape(-1, 3).min(axis=0) for group in groups])
    high = np.array([triangles[group].reshape(-1, 3).max(axis=0) for group in groups])
    bound = np.empty((len(points), len(groups)))
    for first in range(0, len(points), _GROUP):
        p = points[first:first + _GROUP, None, :]
        gap = np.maximum(0.0, np.maximum(low[None] - p, p - high[None]))
        bound[first:first + _GROUP] = np.linalg.norm(gap, axis=2)
    best = np.full(len(points), np.inf)
    nearest = np.argmin(bound, axis=1)
    for g, group in enumerate(groups):
        mine = np.flatnonzero(nearest == g)
        if mine.size:
            best[mine] = distance_to_triangles(points[mine], triangles[group])
    for g, group in enumerate(groups):
        near = np.flatnonzero((bound[:, g] < best) & (nearest != g))
        if near.size:
            best[near] = np.minimum(best[near], distance_to_triangles(points[near],
                                                                      triangles[group]))
    return best


def _vec3(values: object) -> tuple[float, float, float]:
    array = np.asarray(values, dtype=float)
    return (float(array[0]), float(array[1]), float(array[2]))
