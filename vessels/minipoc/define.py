"""The MiniPOC as a vessel: a 71 kg foiling catamaran, from its two Gomboc `.foil` files.

`python -m vessels.minipoc.define` writes the project (`vessel.json`, `mesh_plan.json`,
`import_report.json`) to `vessels/minipoc/project/`.

Sources. The five files of `assets/` (see `assets/SOURCES.md`) and the old simulator that flies
the craft today, fcs-sandbox2 (commit f465d47). In the comments, `physical.py:N` is the line N of
`packages/fcs-vessels/src/fcs_vessels/minipoc/physical.py` of fcs-sandbox2; `wings.py` and
`definition.py` are in its folder `minipoc/cad/`. "assumed" marks a value that the old plant
calls assumed.

Axes and origin. Body axes: x forward, y starboard, z down. A point (x, y, z) of the Gomboc root
frame (x forward from the transom, z up) is at body (x - xRefLCB, y, 0.135 - z), with xRefLCB =
0.85 from `positions.json` (physical.py:23-25). A `.foil` file has its own origin and axes; the
reader turns the axes (`leading_edge_body`), and `positions.json` places the origin as the old
plant does (wings.py:109-125). Each part is given in body axes at zero joint angles.

Parts.

- Front foil: one `Foil` from port to starboard, made from the starboard half of the file
  (elements WingIBStbd and WingOBStbd) and its mirror, as the old plant does (wings.py:127-142),
  so that the craft is exactly symmetric. The old plant turns the wing 2 degrees nose up about
  its quarter-chord line (`incidence_deg` of `articulation.json`, physical.py:69-72): here the
  twist of each section is 2 degrees, and its leading edge moves so that its quarter-chord point
  stays where the file puts it. Sections: the two tips, the centre, and one section where each
  strut meets the foil.
- Flaps: one per half, hinge at 0.618 chord (physical.py:68), from the centre to the stops of
  `flap_span_stops_m` (the flap ends 0.023 m before each tip).
- Front struts: one `Strut` per side, top to foot, from the element StrutStbd; the port strut is
  its mirror (wings.py:149-158). The foot of the file is at the height of the leading edge of the
  front foil, inside the cambered foil. Here the foot moves up along the strut to the highest
  point of the mean surface of the foil under the strut chord, so that the strut does not pass
  through the foil (the `junction_clearance` gate). `import_report` gives the distance.
- Rudders and elevators: from the element AftStrut and the element AftElevatorStbd with its
  reflection, one unit per side at y = +-YRud (wings.py:160-178). Each rudder is a `Strut`, top to
  foot; each elevator is one `Foil`, port to starboard, centred on its leg, with a section at the
  leg. The rudder foot is in the plane of the elevator, its leading edge 0.98 mm forward of the
  elevator trailing edge; the old plant leaves it free (definition.py:124-127).
- Sections: each part starts with the sections that it must have, then each segment whose
  middle is too far from the source is split in two (`_refined`). The import report gives the
  distance of each part to its source. A part made from nominal sections, as here, is as a part
  written by hand: at a bend whose two sides are swept the same way the station rule is not
  exact (`hydrosandbox.mesh.stations`). No part of the MiniPOC bends; `_check_bends` refuses a
  bend whose two sides are swept the same way.
- Placement. The source surface of the import report is placed by the same script as the part,
  so a wrong origin, mirror or incidence is in both and the `source_position` row does not see
  it: that row measures the reader and the section count. The placement is tested against the
  old plant itself (`tests/vessels/test_minipoc.py`, with the values that
  `scripts/record_minipoc_placement.py` records from fcs-sandbox2).
- Propellers: each has the open-water record of the CFD curve file
  `minipoc_propeller_cfd_curves.csv` (who made the CFD is not stated): `K_T` and `K_Q` are cubics
  in `J` fitted to its 13 points (`numpy.polyfit`, design 19.36), `K_Q = 10KQ / 10`, the range
  of `J` is that of the file, and the wake fraction is 0, as in the old plant (physical.py:87,
  "a pod in clean flow"). The old plant fits a quadratic to `K_T` (physical.py:95-106); the
  cubic is closer to the points (0.19 % of the largest `K_T`, against 1.02 %).
- Frames: each side has a yaw frame (parent the body) and a rake frame (parent the yaw frame),
  both at the pivot of that side, the top leading edge of its rudder (wings.py:177-178). The
  rudder and the elevator of a side are on its rake frame.

Rake sign. A joint angle of hs is positive by the right-hand rule about its axis, here (0, 1, 0).
The old plant has the same rule: its rake axis is (0, 1, 0) (physical.py:59-66) and a mount
turns a point p to R (p - h) + h with the Rodrigues matrix R of the right-hand rule
(`packages/fcs-sim/src/fcs_sim/ll_core/core.py:414-422` and `fcs_sim/dynamics/rotations.py:62-78`
of fcs-sandbox2). The elevator is below the pivot, so a positive rake turns its nose up: its
incidence increases.

Order of the two joints. As in the old plant, the yaw joint is next to the body and the rake
joint is carried by the yaw frame. The old plant turns a point p of the rudder or the elevator to
pivot + R_yaw R_rake (p - pivot), each axis given in the body at zero angles
(`packages/fcs-sim/src/fcs_sim/articulation.py:34-45`, `ArticulationSpec`: "rake rotates first
(innermost) then yaw applies outer"; definition.py:105-115). `FrameTree.motion` of the rake
frame gives the same motion. At zero yaw the rake axis is (0, 1, 0); the yaw turns it.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple, cast

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.importers.gomboc import (
    GombocElement,
    GombocFoil,
    GombocSection,
    leading_edge_body,
    read_foil,
)
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.plan import station_eta
from hydrosandbox.mesh.position import POSITION_LIMIT, distance_to_triangles, loft_triangles
from hydrosandbox.mesh.stations import station_frames, surface_loops
from vessels._project import sited

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
PROJECT = HERE / "project"
SITE = "vessels/minipoc/define.py"
"""The declaration site of each record of the saved project: a path in the repository, not a
path of one machine."""

FRONT_FILE = "front_251017_v4.foil"  # physical.py:34
AFT_FILE = "aft_251017_v5_5cm.foil"  # physical.py:35, "the rudder 5 cm longer"
POSITIONS_FILE = "positions.json"
ARTICULATION_FILE = "articulation.json"
CURVES_FILE = "minipoc_propeller_cfd_curves.csv"  # physical.py:98-99
SOURCE_FILES = (FRONT_FILE, AFT_FILE, ARTICULATION_FILE, POSITIONS_FILE, CURVES_FILE)

DEG = math.pi / 180.0
X_AXIS = np.array([1.0, 0.0, 0.0])

# Numbers of the old plant (physical.py), each with its line.
GOMBOC_Z_DATUM_M = 0.135  # physical.py:25, the CAD z datum of the body origin
MASS_KG = 71.1  # physical.py:37, "this plant's" mass
# physical.py:39-42: "(chosen) Gomboc's estimate, not measured": I = m r^2 about the centre of
# gravity, Rx = 0.338 BOA, Ry = 0.195 LOA, Rz = 0.191 LOA, BOA 1.08 m, LOA 2 m. No product.
GYRATION_RADII_M = (0.338 * 1.08, 0.195 * 2.0, 0.191 * 2.0)
CG_M = (0.0, 0.0, 0.0)  # physical.py:38
DESIGN_SPEED_MS = 6.0  # physical.py:43
SERVO_TIME_CONSTANT_S = 0.05  # physical.py:46-47, the six servos
YAW_LIMIT_DEG = 30.0  # physical.py:56, "hitech_servo.c scales the pilot's helm to +-30 deg"
PROPELLER_DIAMETER_M = 0.1  # physical.py:86
PROPELLER_AXIS = (1.0, 0.0, 0.0)  # physical.py:85
WAKE_FRACTION = 0.0  # physical.py:87, "a pod in clean flow"
SHAFT_LIMITS_REVPS = (0.0, 120.0)  # physical.py:88, "120 is assumed"
SHAFT_TIME_CONSTANT_S = 0.1  # physical.py:91, assumed
# physical.py:108-111: the pod bulb (bulb_250915.igs), stations from the aft end (m), radii (m).
POD_STATIONS_FROM_AFT_M = (0.0, 0.0315, 0.0629, 0.0944, 0.1887, 0.2831, 0.3145, 0.3460, 0.3774)
POD_RADII_M = (0.0078, 0.0208, 0.0268, 0.0275, 0.0275, 0.0275, 0.0273, 0.0229, 0.0063)
# physical.py:119-121: the A121 radar, left unit (port, y < 0); the right one is its y mirror.
RADAR_PORT_M = (0.9401, -0.145, -0.0669)
RADAR_BORESIGHT = (0.0, 0.0, 1.0)

# Mesh plan: dt 5 ms and the design speed (physical.py:43). The speed range is the range of use:
# the speeds of the level trims at which the old plant measures its strut side-force slopes,
# 4.5 to 8.0 m/s (`SIDE_SLOPE_SPEEDS = (4.5, 5.25, 6.0, 7.0, 8.0)`, surfaces.py:64-67 of
# fcs_vessels/minipoc), the same ends as its wash sweep (`WASH_SPEEDS = (4.5, 6.0, 8.0)`,
# "chosen", surfaces.py:74-82). The `step_ratio` gate (U dt over the mean trailing ring chord
# in 0.5 to 2) passes at both ends with a margin. Top, the front foil (trailing ring 20.44 mm,
# two rings behind the hinge at 0.618 chord): 1.957, 2.2 % inside 2. Bottom, the rudders
# (trailing ring 35.20 mm): 0.639, 28 % inside 0.5.
DT_S = 0.005
SPEED_RANGE_MS = (4.5, 8.0)

# Sections. Each part starts with the sections that it must have: the ends, the junctions, and
# for a rudder 5 sections evenly along the span. Then `_refined` splits in two each segment whose
# mid station is farther from the source than `REFINE_FRACTION` x the limit of the
# `source_position` gate, until no segment is. The elevator chord and leading edge curve most
# near the root and near the tip, so its sections are nearer to each other there.
RUDDER_SECTIONS = 5
REFINE_FRACTION = 0.5
"""A choice of this script, with no source; not physics. It controls the number of sections of
each lifting part: `_refined` splits a segment while the distance of its mid station to the
source is above this fraction of the limit of the `source_position` gate. Below 1 for a margin:
the mid-station distance is one of the two measures of the gate; the other, the coverage, also
holds the error of the shape polygon of the loft and can be larger (0.547 mm against 0.501 mm
on the elevator split at the full limit). At 0.5 each elevator has 21 sections."""

STATION_FACTOR = 5
"""The source surface of the deviation has this many stations for each section of the part."""
LOFT_AROUND = 40
"""The points in a loop of `loft(part)`: its default."""

_SOLVE_STEPS = 80
"""Bisection steps to find the span parameter t of a span coordinate: 2^-80 of [0, 1]."""


class MiniPocParts(NamedTuple):
    """The parts of the MiniPOC. Lifting parts: the front foil, two front struts, two rudders and
    two elevators."""

    body: hs.RigidBody
    front_foil: hs.Foil
    front_strut_port: hs.Strut
    front_strut_stbd: hs.Strut
    pod_port: hs.Pod
    pod_stbd: hs.Pod
    rudder_port: hs.Strut
    rudder_stbd: hs.Strut
    elevator_port: hs.Foil
    elevator_stbd: hs.Foil
    flap_port: hs.Servo
    flap_stbd: hs.Servo
    rake_port: hs.Servo
    rake_stbd: hs.Servo
    yaw_port: hs.Servo
    yaw_stbd: hs.Servo
    shaft_port: hs.Shaft
    shaft_stbd: hs.Shaft
    prop_port: hs.Propeller
    prop_stbd: hs.Propeller
    radar_port: hs.HeightRadar
    radar_stbd: hs.HeightRadar


# Source surfaces: the `.foil` elements as the old plant places them


class _Piece(NamedTuple):
    """One `.foil` element on the craft: the body position of the origin of its file, and the
    mirror in y, made before the move (as `place` of the old reader)."""

    element: GombocElement
    origin_m: hs.Vec3
    mirror_y: bool

    def mirrored(self) -> _Piece:
        """The same element mirrored about the plane y = 0 of the body."""
        x, y, z = self.origin_m
        return _Piece(self.element, (x, -y, z), not self.mirror_y)


@dataclass(frozen=True)
class _Surface:
    """A lifting surface of the source: the placed elements that make it, one section shape,
    and the turn of each section about its quarter chord (the front foil incidence).

    `axis` is the body axis of the span coordinate: 1 (y) for a foil, listed port to starboard,
    and 2 (z) for a strut, listed top to foot. The span coordinate increases along the part.
    """

    name: str
    pieces: tuple[_Piece, ...]
    axis: int
    section: GombocSection
    incidence_rad: float = 0.0

    def mirrored(self, name: str) -> _Surface:
        """This surface mirrored about the plane y = 0 of the body."""
        pieces = tuple(piece.mirrored() for piece in self.pieces)
        return _Surface(name, pieces, self.axis, self.section, self.incidence_rad)

    def range_m(self) -> tuple[float, float]:
        """The smallest and the largest span coordinate of the surface."""
        ends = [
            float(v)
            for piece in self.pieces
            for v in _span(piece, np.array([0.0, 1.0]))[:, self.axis]
        ]
        return min(ends), max(ends)


@dataclass(frozen=True)
class _Cut:
    """Sections of a source surface at n span coordinates: leading edge (n, 3), chord (n,),
    twist (n,) and lateral direction (n, 3), body axes."""

    le_m: NDArray[np.float64]
    chord_m: NDArray[np.float64]
    twist_rad: NDArray[np.float64]
    lateral: NDArray[np.float64]

    def points(self, xy: NDArray[np.float64]) -> NDArray[np.float64]:
        """The points (n, k, 3) of the shape `xy` (k, 2), unit chord, at each section: leading
        edge + chord (x c + y u), with c the chord direction turned by the twist (right-hand
        about the lateral direction m) and u = c x m the upper side."""
        cos, sin = np.cos(self.twist_rad)[:, None], np.sin(self.twist_rad)[:, None]
        c = -X_AXIS * cos + np.cross(self.lateral, -X_AXIS) * sin
        u = np.cross(c, self.lateral)
        shape = xy[None, :, 0, None] * c[:, None, :] + xy[None, :, 1, None] * u[:, None, :]
        return self.le_m[:, None, :] + self.chord_m[:, None, None] * shape


def _span(piece: _Piece, t: NDArray[np.float64]) -> NDArray[np.float64]:
    """The leading edge of `piece` at each t (no incidence), body axes (n, 3)."""
    return leading_edge_body(piece.element.station(t), piece.origin_m, piece.mirror_y)


def _solve_t(piece: _Piece, axis: int, values: NDArray[np.float64]) -> NDArray[np.float64]:
    """The t of each span coordinate of `values` on `piece`, by bisection. The span coordinate
    of an element of these files changes monotonically with t."""
    ends = _span(piece, np.array([0.0, 1.0]))[:, axis]
    rising = ends[1] > ends[0]
    low, high = np.zeros(values.size), np.ones(values.size)
    for _ in range(_SOLVE_STEPS):
        middle = 0.5 * (low + high)
        below = _span(piece, middle)[:, axis] < values
        ahead = below if rising else ~below
        low, high = np.where(ahead, middle, low), np.where(ahead, high, middle)
    return 0.5 * (low + high)


def _cut(surface: _Surface, values: Sequence[float] | NDArray[np.float64]) -> _Cut:
    """The sections of `surface` at the span coordinates `values`. Each value is on one piece
    (on the first one when it is at the joint of two pieces)."""
    values = np.asarray(values, dtype=np.float64)
    le = np.zeros((values.size, 3))
    chord, twist, lateral = np.zeros(values.size), np.zeros(values.size), np.zeros((values.size, 3))
    done = np.zeros(values.size, dtype=bool)
    for piece in surface.pieces:
        ends = _span(piece, np.array([0.0, 1.0]))[:, surface.axis]
        tol = 1e-12 * max(1.0, float(np.max(np.abs(ends))))
        here = ~done & (values >= ends.min() - tol) & (values <= ends.max() + tol)
        if not here.any():
            continue
        t = np.clip(_solve_t(piece, surface.axis, values[here]), 0.0, 1.0)
        stations = piece.element.station(t)
        if np.any(stations.twist_rad != 0.0):
            raise hs.InvalidDefinition(
                f"element {piece.element.name}: a twist that is not 0; this script has no rule "
                "for the twist of a .foil element",
                data={"element": piece.element.name},
            )
        # The lateral direction: the tangent of the quarter-chord curve, in the (y, z) plane,
        # turned so that the span coordinate increases.
        step = 1e-6
        ahead = _span(piece, np.clip(t + step, 0.0, 1.0))
        behind = _span(piece, np.clip(t - step, 0.0, 1.0))
        tangent = ahead - behind
        tangent[:, 0] = 0.0
        tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
        tangent *= np.sign(tangent[:, surface.axis])[:, None]
        edge = _span(piece, t)
        if surface.incidence_rad != 0.0:
            # Turn about the quarter chord: the quarter-chord point stays (wings.py:69-98).
            quarter = edge - 0.25 * stations.chord_m[:, None] * X_AXIS
            angle = surface.incidence_rad
            turned = -X_AXIS * math.cos(angle) + np.cross(tangent, -X_AXIS) * math.sin(angle)
            edge = quarter - 0.25 * stations.chord_m[:, None] * turned
        le[here], chord[here], lateral[here] = edge, stations.chord_m, tangent
        twist[here] = surface.incidence_rad
        done |= here
    if not done.all():
        missing = values[~done].tolist()
        raise hs.InvalidDefinition(
            f"surface {surface.name}: no element at the span coordinate(s) {missing}",
            data={"surface": surface.name, "values": missing},
        )
    return _Cut(le, chord, twist, lateral)


def _sections(surface: _Surface, values: Sequence[float], airfoil: hs.Airfoil) -> tuple[
    hs.Section, ...
]:
    """The `hs.Section`s of `surface` at the span coordinates `values`."""
    cut = _cut(surface, values)
    return tuple(
        hs.Section(_vec(cut.le_m[k]), float(cut.chord_m[k]), airfoil, float(cut.twist_rad[k]))
        for k in range(len(values))
    )


def _mid_distance(surface: _Surface, values: NDArray[np.float64]) -> NDArray[np.float64]:
    """For each segment between two span coordinates of `values`, the largest distance between
    the mean of its two end sections and the source section at its middle, at the chordwise
    parameter of the loft loops. For a part with no bend this is the `on_surface` distance of
    its mid station (`_deviation`): the loft is ruled between two sections, point to point."""
    xy = _shape_xy(surface.section)
    ends = _cut(surface, values)
    middle = _cut(surface, 0.5 * (values[:-1] + values[1:]))
    largest = np.zeros(values.size - 1)
    for shape in _shape_at(xy, _loft_s()):
        points, mid = ends.points(shape), middle.points(shape)
        gap = np.linalg.norm(0.5 * (points[:-1] + points[1:]) - mid, axis=-1).max(axis=1)
        largest = np.maximum(largest, gap)
    return largest


def _refined(surface: _Surface, values: Sequence[float]) -> list[float]:
    """`values` (span coordinates of sections, increasing), with each segment split in two at
    its middle while its mid station is farther from the source than `REFINE_FRACTION` x the
    limit of the `source_position` gate (`POSITION_LIMIT` x the mean chord of the source between
    the end sections)."""
    sample = np.linspace(values[0], values[-1], 401)
    chord = float(np.mean(_cut(surface, sample).chord_m))
    limit = REFINE_FRACTION * POSITION_LIMIT * chord
    points = list(values)
    while True:
        array = np.asarray(points, dtype=np.float64)
        wide = _mid_distance(surface, array) > limit
        if not wide.any():
            return points
        points = sorted(points + (0.5 * (array[:-1] + array[1:]))[wide].tolist())


def _vec(values: NDArray[np.float64] | Sequence[float]) -> hs.Vec3:
    return (float(values[0]), float(values[1]), float(values[2]))


def _mirror(section: hs.Section) -> hs.Section:
    """`section` mirrored about the plane y = 0 of the body."""
    x, y, z = section.le_m
    return hs.Section((x, -y, z), section.chord_m, section.airfoil, section.twist_rad)


def _shape_xy(section: GombocSection) -> NDArray[np.float64]:
    """The points of the base shape of `section` (the shape nearest 0 degrees), unit chord, as
    in the file."""
    shape = min(section.shapes, key=lambda item: abs(item.morph_deg))
    return np.asarray(shape.xy, dtype=np.float64)


# The files


class _Files(NamedTuple):
    front: GombocFoil
    aft: GombocFoil
    positions: dict[str, Any]
    articulation: dict[str, Any]
    curves: NDArray[np.float64]
    """The rows of `CURVES_FILE`: `J`, `KT`, `10KQ`, `EtaO`."""


def _read_files() -> _Files:
    front = read_foil(ASSETS / FRONT_FILE)
    aft = read_foil(ASSETS / AFT_FILE)
    positions = cast(dict[str, Any], json.loads((ASSETS / POSITIONS_FILE).read_text()))
    articulation = cast(dict[str, Any], json.loads((ASSETS / ARTICULATION_FILE).read_text()))
    with (ASSETS / CURVES_FILE).open() as text:
        header = text.readline().strip().split(",")
        if header != ["J", "KT", "10KQ", "EtaO"]:
            raise hs.InvalidDefinition(
                f"{CURVES_FILE}: columns {header}, expected J, KT, 10KQ, EtaO",
                data={"file": CURVES_FILE, "columns": header},
            )
        curves = np.loadtxt(text, delimiter=",", ndmin=2)
    return _Files(front, aft, positions, articulation, curves)


def _open_water(curves: NDArray[np.float64]) -> hs.OpenWater:
    """The open-water record of the CFD curve: `K_T(J)` and `K_Q(J)` as cubics in `J` (design
    19.36, `lewandowski2004`), fitted to all points by least squares (`numpy.polyfit`), with
    `K_Q = 10KQ / 10`. The range of `J` is that of the points; the wake fraction is
    `WAKE_FRACTION`."""
    j = curves[:, 0]
    kt = np.polyfit(j, curves[:, 1], 3)[::-1]
    kq = np.polyfit(j, curves[:, 2] / 10.0, 3)[::-1]
    return hs.OpenWater(
        kt=cast(Any, tuple(float(c) for c in kt)),
        kq=cast(Any, tuple(float(c) for c in kq)),
        j_range=(float(j.min()), float(j.max())),
        wake_fraction=WAKE_FRACTION,
    )


def _section_of(foil: GombocFoil, element: GombocElement) -> GombocSection:
    """The one section that `element` uses along its whole span."""
    ids = np.unique(element.station(np.linspace(0.0, 1.0, 101)).section_id)
    if ids.size != 1:
        raise hs.InvalidDefinition(
            f"element {element.name}: sections {ids.tolist()} along the span; this script "
            "takes one section per part",
            data={"element": element.name, "sections": ids.tolist()},
        )
    return foil.sections_of[element.name][int(ids[0])]


class _Sources(NamedTuple):
    """The source surface of each lifting part, in the order of `MiniPocParts`."""

    front_foil: _Surface
    front_strut_port: _Surface
    front_strut_stbd: _Surface
    rudder_port: _Surface
    rudder_stbd: _Surface
    elevator_port: _Surface
    elevator_stbd: _Surface


def _sources(files: _Files) -> _Sources:
    """The source surfaces, placed as the old plant places the elements (wings.py:109-178)."""
    front, aft, positions = files.front, files.aft, files.positions
    x_datum = float(positions["xRefLCB"])  # physical.py:25
    # wings.py:117-123: the front origin moves the inboard edge of WingIBStbd (the centre line
    # of the front foil) to y = 0; positions.json `yFoil` (0.372125) is 0.1 mm off it.
    inboard = front.element("WingIBStbd")
    centre_y = float(np.min(leading_edge_body(inboard.station([0.0, 1.0]), (0.0, 0.0, 0.0))[:, 1]))
    front_origin = (
        float(positions["xFoil"]) - x_datum,
        -centre_y,
        GOMBOC_Z_DATUM_M - float(positions["zFoil"]),
    )
    # wings.py:124-125, 164-168: the aft unit at y = +-YRud, mirrored to port.
    aft_origin = (
        float(positions["XRud"]) - x_datum,
        float(positions["YRud"]),
        GOMBOC_Z_DATUM_M - float(positions["ZRud"]),
    )
    incidence = float(files.articulation["front"]["incidence_deg"]["init"]) * DEG  # physical.py:72
    outboard = front.element("WingOBStbd")
    foil_stbd = (_Piece(inboard, front_origin, False), _Piece(outboard, front_origin, False))
    front_foil = _Surface(
        "front_foil",
        tuple(piece.mirrored() for piece in foil_stbd) + foil_stbd,
        1,
        _section_of(front, inboard),
        incidence,
    )
    strut = front.element("StrutStbd")
    strut_stbd = _Surface(
        "front_strut_stbd", (_Piece(strut, front_origin, False),), 2, _section_of(front, strut)
    )
    rudder = aft.element("AftStrut")
    rudder_stbd = _Surface(
        "rudder_stbd", (_Piece(rudder, aft_origin, False),), 2, _section_of(aft, rudder)
    )
    elevator = aft.element("AftElevatorStbd")  # its reflection is AftElevatorPort
    elevator_stbd = _Surface(
        "elevator_stbd",
        (_Piece(elevator, aft_origin, True), _Piece(elevator, aft_origin, False)),
        1,
        _section_of(aft, elevator),
    )
    return _Sources(
        front_foil=front_foil,
        front_strut_port=strut_stbd.mirrored("front_strut_port"),
        front_strut_stbd=strut_stbd,
        rudder_port=rudder_stbd.mirrored("rudder_port"),
        rudder_stbd=rudder_stbd,
        elevator_port=elevator_stbd.mirrored("elevator_port"),
        elevator_stbd=elevator_stbd,
    )


# The trimmed strut foot


class _Foot(NamedTuple):
    """The foot of a front strut: its span coordinate (body z), and the distances that it moved
    from the foot of the file, along the strut and in z."""

    z_m: float
    moved_m: float
    rise_m: float


def _strut_foot(sources: _Sources, airfoil: hs.Airfoil) -> _Foot:
    """The foot of the starboard front strut: the highest point (smallest z) of the mean surface
    of the front foil under the chord of the strut foot of the file. The front foil is a prism
    (one chord, one twist, one section, a straight leading edge), so its mean surface is the
    same at each span station; it is `edge + chord (x c + camber(x) u)`, the rule of the mesh
    (`hydrosandbox.mesh.stations`). The strut foot is a horizontal chord line, so it then is not
    below the mean surface at any x."""
    strut = sources.front_strut_stbd
    _, deepest = strut.range_m()
    foot = _cut(strut, [deepest])
    x_le, chord = float(foot.le_m[0, 0]), float(foot.chord_m[0])
    foil = _cut(sources.front_foil, [0.0])
    x_over_c = np.linspace(0.0, 1.0, 4001)
    xy = np.column_stack([x_over_c, airfoil.camber(x_over_c)])
    mean = foil.points(xy)[0]
    under = mean[(mean[:, 0] <= x_le) & (mean[:, 0] >= x_le - chord)]
    z = float(np.min(under[:, 2]))
    trimmed = _cut(strut, [z])
    return _Foot(
        z_m=z,
        moved_m=float(np.linalg.norm(foot.le_m[0] - trimmed.le_m[0])),
        rise_m=deepest - z,
    )


# Bends

_ROUND_OFF = 1e-12
"""A lateral direction or a sweep that differs by less than this is the same. Round-off only."""


def _check_bends(part: hs.Foil | hs.Strut) -> None:
    """Refuse a bend of `part` whose two sides are swept the same way along the span. The
    station rule is exact for nominal sections at a bend with mirrored sweeps and at a bend of
    an unswept part; at other bends each point moves along x by up to 0.5 tan(bend / 2)
    |tan(sweep_in) + tan(sweep_out)| |b|max of the chord (`hydrosandbox.mesh.stations`)."""
    frames = station_frames(part)
    lateral = frames.lateral
    edges = frames.edge
    across = np.diff(edges, axis=0)
    across[:, 0] = 0.0
    tan_sweep = np.diff(edges[:, 0]) / np.linalg.norm(across, axis=1)
    for k in range(1, len(part.sections) - 1):
        cos = float(np.clip(lateral[k - 1] @ lateral[k], -1.0, 1.0))
        bend = math.acos(cos)
        same_way = abs(tan_sweep[k - 1] + tan_sweep[k]) > _ROUND_OFF
        if bend > _ROUND_OFF and same_way:
            raise hs.InvalidDefinition(
                f"{part.name}, section {k}: a bend of {math.degrees(bend):.3g} degrees whose two "
                "sides are swept the same way; the station rule is not exact there for nominal "
                "sections, and this script has no rule for it",
                data={"part": part.name, "section": k, "bend_rad": bend,
                      "tan_sweep": [float(tan_sweep[k - 1]), float(tan_sweep[k])]},
            )


# The vessel


def minipoc() -> hs.Vessel[MiniPocParts]:
    """Make the MiniPOC: 22 parts, 8 controls, a rake frame and a yaw frame on each side."""
    files = _read_files()
    sources = _sources(files)
    articulation = files.articulation
    positions = files.positions

    inertia = tuple(MASS_KG * r * r for r in GYRATION_RADII_M)
    body = hs.RigidBody(
        "body",
        mass_kg=MASS_KG,
        cg_m=CG_M,
        inertia_cg_kgm2=((inertia[0], 0.0, 0.0), (0.0, inertia[1], 0.0), (0.0, 0.0, inertia[2])),
    )

    # Servos and shafts (physical.py:46-56).
    flap_deg = articulation["front"]["flap_deg"]  # physical.py:54
    flap_limits = (float(flap_deg["min"]) * DEG, float(flap_deg["max"]) * DEG)
    rake_deg = articulation["aft"]["rake_deg"]  # physical.py:55
    rake_limits = (float(rake_deg["min"]) * DEG, float(rake_deg["max"]) * DEG)
    yaw_limits = (-YAW_LIMIT_DEG * DEG, YAW_LIMIT_DEG * DEG)
    tau = SERVO_TIME_CONSTANT_S
    flap_port = hs.Servo("flap_port", time_constant_s=tau, limits_rad=flap_limits)
    flap_stbd = hs.Servo("flap_stbd", time_constant_s=tau, limits_rad=flap_limits)
    rake_port = hs.Servo("rake_port", time_constant_s=tau, limits_rad=rake_limits)
    rake_stbd = hs.Servo("rake_stbd", time_constant_s=tau, limits_rad=rake_limits)
    yaw_port = hs.Servo("yaw_port", time_constant_s=tau, limits_rad=yaw_limits)
    yaw_stbd = hs.Servo("yaw_stbd", time_constant_s=tau, limits_rad=yaw_limits)
    shaft_tau, shaft_limits = SHAFT_TIME_CONSTANT_S, SHAFT_LIMITS_REVPS
    shaft_port = hs.Shaft("shaft_port", time_constant_s=shaft_tau, limits_revps=shaft_limits)
    shaft_stbd = hs.Shaft("shaft_stbd", time_constant_s=shaft_tau, limits_revps=shaft_limits)

    # Front struts: top to foot, the foot moved up onto the mean surface of the front foil.
    foil_airfoil = sources.front_foil.section.base()
    strut_airfoil = sources.front_strut_stbd.section.base()
    foot = _strut_foot(sources, foil_airfoil)
    strut_top, _ = sources.front_strut_stbd.range_m()
    strut_z = _refined(sources.front_strut_stbd, [strut_top, foot.z_m])
    strut_stbd_sections = _sections(sources.front_strut_stbd, strut_z, strut_airfoil)
    front_strut_stbd = hs.Strut("front_strut_stbd", sections=strut_stbd_sections)
    front_strut_port = hs.Strut(
        "front_strut_port", sections=tuple(_mirror(s) for s in strut_stbd_sections)
    )

    # Front foil: the starboard half (centre, strut junction, tip) and its mirror.
    _, tip_y = sources.front_foil.range_m()
    junction_y = strut_stbd_sections[-1].le_m[1]
    half_y = _refined(sources.front_foil, [0.0, junction_y, tip_y])
    half = _sections(sources.front_foil, half_y, foil_airfoil)
    foil_sections = tuple(_mirror(s) for s in reversed(half[1:])) + half
    # Flaps (articulation.json `flap_span_stops_m`): from the centre over the inboard element
    # and over the first part of the outboard element. The old plant puts a flap on the whole
    # half span (wings.py:143-147).
    stops = articulation["front"]["flap_span_stops_m"]
    hinge = float(articulation["front"]["flap_hinge_xc"])  # physical.py:68
    (inboard,) = [
        piece
        for piece in sources.front_foil.pieces
        if piece.element.name == "WingIBStbd" and not piece.mirror_y
    ]
    joint_y = float(_span(inboard, np.array([1.0]))[0, 1])  # the inboard and outboard elements
    inboard_stop, outboard_stop = (float(stops["IB"][1]), float(stops["OB"][1]))
    if abs(inboard_stop - joint_y) > 1e-3 or stops["IB"][0] != 0 or stops["OB"][0] != 0:
        raise hs.InvalidDefinition(
            f"flap_span_stops_m {stops}: the inboard flap does not cover the inboard element "
            f"(0 to {joint_y:.4f} m); this script has no rule for these stops",
            data={"stops": stops},
        )
    flap_end_y = joint_y + outboard_stop
    flap_eta = 0.5 + 0.5 * flap_end_y / tip_y
    front_foil = hs.Foil(
        "front_foil",
        sections=foil_sections,
        flaps=(
            hs.Flap(flap_port.angle, hinge_x_over_c=hinge, eta_from=1.0 - flap_eta, eta_to=0.5),
            hs.Flap(flap_stbd.angle, hinge_x_over_c=hinge, eta_from=0.5, eta_to=flap_eta),
        ),
    )

    # Rake and yaw axes (physical.py:59-67): Gomboc bearing axes (z up) times diag(1, -1, -1);
    # the yaw axis is signed to point down.
    bearings = articulation["aft"]["bearings_gomboc"]
    to_body = np.array([1.0, -1.0, -1.0])
    rake_axis = np.asarray(bearings["eRake"], dtype=float) * to_body
    yaw_axis = np.asarray(bearings["eYaw"], dtype=float) * to_body
    yaw_axis = -yaw_axis if yaw_axis[2] < 0.0 else yaw_axis
    rake_axis = rake_axis / np.linalg.norm(rake_axis) + 0.0  # + 0.0: no negative zero
    yaw_axis = yaw_axis / np.linalg.norm(yaw_axis) + 0.0

    # Aft units: rudder (top to foot) and elevator (port to starboard, root at the leg).
    rudder_airfoil = sources.rudder_stbd.section.base()
    elevator_airfoil = sources.elevator_stbd.section.base()
    rudder_top, rudder_foot = sources.rudder_stbd.range_m()
    rudder_z = _refined(
        sources.rudder_stbd, np.linspace(rudder_top, rudder_foot, RUDDER_SECTIONS).tolist()
    )
    rudder_stbd_sections = _sections(sources.rudder_stbd, rudder_z, rudder_airfoil)
    pivot = rudder_stbd_sections[0].le_m  # wings.py:177-178: the rudder top leading edge
    leg_y = pivot[1]
    # The elevator: the outboard half (root at the leg to the tip) and its mirror about the leg,
    # the reflection of the file.
    _, elevator_tip = sources.elevator_stbd.range_m()
    outboard = _refined(sources.elevator_stbd, [leg_y, elevator_tip])
    elevator_y = [2.0 * leg_y - y for y in reversed(outboard[1:])] + outboard
    elevator_stbd_sections = _sections(sources.elevator_stbd, elevator_y, elevator_airfoil)

    frames = hs.FrameTree()
    aft_parts: dict[str, tuple[hs.Strut, hs.Foil]] = {}
    for side, sign, rake, yaw in (("port", -1.0, rake_port, yaw_port),
                                  ("stbd", 1.0, rake_stbd, yaw_stbd)):
        at = (pivot[0], sign * pivot[1], pivot[2])
        # The yaw joint is next to the body and carries the rake joint: the old plant turns a
        # point by the rake first and then by the yaw about the body yaw axis (`ArticulationSpec`
        # in fcs_sim/articulation.py:34-45, "rake rotates first (innermost) then yaw applies
        # outer"; definition.py:105-115; core.py:414-422).
        yaw_frame = frames.revolute(
            f"aft_yaw_{side}", at_m=at, axis=_vec(yaw_axis), angle=yaw.angle
        )
        rake_frame = frames.revolute(
            f"aft_rake_{side}",
            parent=yaw_frame,
            at_m=(0.0, 0.0, 0.0),
            axis=_vec(rake_axis),
            angle=rake.angle,
        )
        if side == "stbd":
            rudder_sections, elevator_sections = rudder_stbd_sections, elevator_stbd_sections
        else:
            rudder_sections = tuple(_mirror(s) for s in rudder_stbd_sections)
            elevator_sections = tuple(_mirror(s) for s in reversed(elevator_stbd_sections))
        aft_parts[side] = (
            hs.Strut(f"rudder_{side}", sections=rudder_sections, frame=rake_frame),
            hs.Foil(f"elevator_{side}", sections=elevator_sections, frame=rake_frame),
        )

    # Pods (definition.py:194-201): the bulb runs forward from the propeller.
    prop_stbd_at = (
        float(positions["XProp"]) - float(positions["xRefLCB"]),
        float(positions["YProp"]),
        GOMBOC_Z_DATUM_M - float(positions["ZProp"]),
    )  # physical.py:79-84
    length = POD_STATIONS_FROM_AFT_M[-1]
    pod_stations = tuple(
        (round(length - x, 12), r)
        for x, r in zip(reversed(POD_STATIONS_FROM_AFT_M), reversed(POD_RADII_M), strict=True)
    )
    pods: dict[str, hs.Pod] = {}
    props: dict[str, hs.Propeller] = {}
    open_water = _open_water(files.curves)
    for side, sign, shaft in (("port", -1.0, shaft_port), ("stbd", 1.0, shaft_stbd)):
        at = (prop_stbd_at[0], sign * prop_stbd_at[1], prop_stbd_at[2])
        pods[side] = hs.Pod(f"pod_{side}", nose_m=(at[0] + length, at[1], at[2]),
                            stations=pod_stations)
        props[side] = hs.Propeller(
            f"prop_{side}",
            shaft_speed=shaft.speed,
            diameter_m=PROPELLER_DIAMETER_M,
            position_m=at,
            axis=PROPELLER_AXIS,
            open_water=open_water,
        )
    x, y, z = RADAR_PORT_M
    radar_port = hs.HeightRadar("radar_port", position_m=(x, y, z), boresight=RADAR_BORESIGHT)
    radar_stbd = hs.HeightRadar("radar_stbd", position_m=(x, -y, z), boresight=RADAR_BORESIGHT)

    parts = MiniPocParts(
        body=body,
        front_foil=front_foil,
        front_strut_port=front_strut_port,
        front_strut_stbd=front_strut_stbd,
        pod_port=pods["port"],
        pod_stbd=pods["stbd"],
        rudder_port=aft_parts["port"][0],
        rudder_stbd=aft_parts["stbd"][0],
        elevator_port=aft_parts["port"][1],
        elevator_stbd=aft_parts["stbd"][1],
        flap_port=flap_port,
        flap_stbd=flap_stbd,
        rake_port=rake_port,
        rake_stbd=rake_stbd,
        yaw_port=yaw_port,
        yaw_stbd=yaw_stbd,
        shaft_port=shaft_port,
        shaft_stbd=shaft_stbd,
        prop_port=props["port"],
        prop_stbd=props["stbd"],
        radar_port=radar_port,
        radar_stbd=radar_stbd,
    )
    for part in (front_foil, front_strut_port, front_strut_stbd, *aft_parts["port"],
                 *aft_parts["stbd"]):
        _check_bends(part)
    return hs.Vessel("minipoc", parts, frames=frames)


def mesh_plan(vessel: hs.Vessel[MiniPocParts]) -> hs.MeshPlan:
    """The mesh plan: dt 5 ms, reference speed 6 m/s (the design speed), `SPEED_RANGE_MS`."""
    return hs.MeshPlan.for_vessel(
        vessel, dt_s=DT_S, reference_speed_ms=DESIGN_SPEED_MS, speed_range_ms=SPEED_RANGE_MS
    )


# The import report


def _loft_s() -> NDArray[np.float64]:
    """The chordwise parameter of the loops of `loft(part)` (`hydrosandbox.mesh.loft`): cosine
    spacing from 0 at the leading edge to 1 at the trailing edge, `LOFT_AROUND / 2 + 1` values."""
    m = LOFT_AROUND // 2
    s = 0.5 * (1.0 - np.cos(np.pi * np.arange(m + 1) / m))
    s[-1] = 1.0
    return s


def _shape_at(xy: NDArray[np.float64], s: NDArray[np.float64]) -> tuple[
    NDArray[np.float64], NDArray[np.float64]
]:
    """The upper and the lower points (k, 2) of the shape `xy` (Selig order) at the chordwise
    parameter `s`: x = x_le + s (1 - x_le), y by linear interpolation on each side."""
    lead = int(np.argmin(xy[:, 0]))
    upper, lower = xy[: lead + 1][::-1], xy[lead:]
    x = xy[lead, 0] + s * (1.0 - xy[lead, 0])
    return (
        np.column_stack([x, np.interp(x, upper[:, 0], upper[:, 1])]),
        np.column_stack([x, np.interp(x, lower[:, 0], lower[:, 1])]),
    )


def _deviation(part: hs.Foil | hs.Strut, surface: _Surface) -> hs.PartDeviation:
    """The distance between `loft(part)` (no eta) and the source surface, in the two directions
    (`hydrosandbox.mesh.import_report`), and the uncovered distance: from the source points at
    span coordinates beyond the end sections of the part, at the same station spacing, to the
    loft."""
    values = np.array([section.le_m[surface.axis] for section in part.sections])
    xy = _shape_xy(surface.section)
    count = STATION_FACTOR * len(part.sections)
    source = _cut(surface, np.linspace(values[0], values[-1], count)).points(xy).reshape(-1, 3)
    triangles = loft_triangles(loft(part, around=LOFT_AROUND))
    coverage = distance_to_triangles(source, triangles)
    step = (values[-1] - values[0]) / (count - 1)
    first, last = surface.range_m()
    beyond = [
        np.linspace(start, end, max(2, math.ceil(abs(end - start) / step) + 1))
        for start, end in ((first, values[0]), (values[-1], last))
        if abs(end - start) > _ROUND_OFF
    ]
    uncovered = (
        float(distance_to_triangles(
            _cut(surface, np.concatenate(beyond)).points(xy).reshape(-1, 3), triangles
        ).max())
        if beyond else 0.0
    )

    eta = station_eta(part)
    mid_eta = 0.5 * (eta[:-1] + eta[1:])
    s = _loft_s()
    loft_upper, loft_lower = surface_loops(part, mid_eta, s)
    shape_upper, shape_lower = _shape_at(xy, s)
    mid = _cut(surface, 0.5 * (values[:-1] + values[1:]))
    on_surface = np.concatenate([
        np.linalg.norm(loft_upper - mid.points(shape_upper), axis=-1).ravel(),
        np.linalg.norm(loft_lower - mid.points(shape_lower), axis=-1).ravel(),
    ])
    names = ", ".join(dict.fromkeys(
        piece.element.name + (" (mirrored)" if piece.mirror_y else "") for piece in surface.pieces
    ))
    turn = (
        f", turned {math.degrees(surface.incidence_rad):g} degrees nose up about the quarter chord"
        if surface.incidence_rad else ""
    )
    reference = (
        f"Gomboc .foil elements {names}, section {surface.section.name}, read by "
        f"hydrosandbox.importers.gomboc and placed as fcs-sandbox2 cad/wings.py places them "
        f"(origin from positions.json, mirror{turn}). Coverage: {source.shape[0]} source points, "
        f"{STATION_FACTOR} x {len(part.sections)} stations between the two end sections of the "
        f"part at the {xy.shape[0]} points of the section shape, to loft(part) with no eta. On "
        f"surface: the loft points at the {mid_eta.size} mid stations, to the source points at "
        f"the same span coordinate and chord parameter (an upper bound of the true distance). "
        f"The source is placed by the same script as the part: this row measures the reader and "
        f"the section count, not the placement; tests/vessels/test_minipoc.py tests the "
        f"placement against the old plant."
    )
    return hs.PartDeviation(
        part.name,
        hs.identity(hs.to_document(part)),
        on_surface_max_m=float(on_surface.max()),
        coverage_max_m=float(coverage.max()),
        mean_m=float(on_surface.mean()),
        p95_m=float(np.percentile(on_surface, 95.0)),
        points=int(on_surface.size + coverage.size),
        reference=reference,
        uncovered_max_m=uncovered,
    )


def _source_files() -> tuple[hs.SourceFile, ...]:
    return tuple(
        hs.SourceFile(
            f"vessels/minipoc/assets/{name}",
            hashlib.sha256((ASSETS / name).read_bytes()).hexdigest(),
        )
        for name in SOURCE_FILES
    )


def _mm(value_m: float) -> str:
    return f"{value_m * 1e3:.2f} mm"


def import_report(vessel: hs.Vessel[MiniPocParts]) -> hs.ImportReport:
    """The import report of `vessel`: the five source files, the deviation of each of the seven
    lifting parts from its source, and notes on what was not imported or was changed."""
    files = _read_files()
    sources = _sources(files)
    parts = vessel.parts
    deviations = tuple(
        _deviation(cast(hs.Foil | hs.Strut, getattr(parts, name)), getattr(sources, name))
        for name in _Sources._fields
    )
    foot = _strut_foot(sources, sources.front_foil.section.base())
    _, deepest = sources.front_strut_stbd.range_m()
    rudder_top, rudder_foot = sources.rudder_stbd.range_m()
    _, tip_y = sources.front_foil.range_m()
    flap_end_y = (parts.front_foil.flaps[1].eta_to - 0.5) * 2.0 * tip_y
    root = parts.elevator_stbd.sections[len(parts.elevator_stbd.sections) // 2]
    butt_m = parts.rudder_stbd.sections[-1].le_m[0] - (root.le_m[0] - root.chord_m)
    notes = [
        (
            "Not imported (hs has no field for them in this stage): the hull (two demihulls, "
            "MINIPOC_2m_cut.stl at y = +-0.400 m, definition.py:168-187); the inertial unit "
            "(VN300, lever arm (0.8209, 0, 0.052) m, physical.py:118); the motor model of the "
            "rake and yaw servos (plant.py, a placeholder in the old plant); the ramp of a shaft "
            "(100 rev/s^2, assumed, physical.py:92)."
        ),
        (
            f"front_strut_port and front_strut_stbd are trimmed: the foot of the file is at z "
            f"{deepest:.4f} m, the height of the leading edge of the front foil before its "
            f"incidence, inside the cambered foil. The foot moved {_mm(foot.moved_m)} up along "
            f"the strut ({_mm(foot.rise_m)} in z) to the highest point of the mean surface of "
            f"the front foil under the strut chord, z {foot.z_m:.4f} m. Each strut is "
            f"{_mm(foot.moved_m)} shorter than its source; its coverage counts the source "
            f"points above that foot only, its uncovered distance the points below it."
        ),
        (
            f"rudder_port and rudder_stbd are not trimmed: top z {rudder_top:.4f} m to foot z "
            f"{rudder_foot:.4f} m, the foot in the plane of the elevator, its leading edge "
            f"{_mm(butt_m)} forward of the elevator trailing edge at the root (the old plant "
            f"says 0.8 mm and leaves the foot free, definition.py:124-127); the "
            f"junction_clearance gate passes."
        ),
        (
            f"Flaps: hinge at {parts.front_foil.flaps[0].hinge_x_over_c:g} chord "
            f"(articulation.json flap_hinge_xc, fitted to the morph shapes; the section file "
            f"says 0.5948 with a y/c of 0.0217, which hs cannot hold). Each flap goes from the "
            f"centre to y = +-{flap_end_y:.4f} m (flap_span_stops_m), {_mm(tip_y - flap_end_y)} "
            f"before the tip, on purpose; the old plant puts a flap on the whole half span "
            f"(wings.py:143-147). A positive flap angle moves the trailing edge down, as a "
            f"positive MorphValue of the file does."
        ),
        (
            "Front foil: the starboard half of the file (WingIBStbd, WingOBStbd) and its mirror, "
            "as the old plant does (wings.py:127-142); the port elements of the file "
            "(WingIBPort, WingOBPort) are not used. The 2 degree incidence (articulation.json "
            "incidence_deg init, physical.py:69-72) is the twist of each section about its "
            "quarter chord; it is not a servo, and its limits -5 to +5 degrees are not "
            "imported. The struts have no incidence."
        ),
        (
            "Front struts: the starboard element StrutStbd and its mirror (wings.py:149-158); "
            "the element StrutPort of the file (0.3 mm more chord) is not used."
        ),
        (
            "Rake sign: positive rake is the right-hand rule about +y in hs and in the old "
            "plant (rake axis (0, 1, 0), physical.py:59-66; R (p - h) + h with the Rodrigues "
            "matrix, fcs-sim ll_core/core.py:414-422): the elevator turns nose up."
        ),
        (
            "Rake and yaw pivot: the top leading edge of each rudder, as the old plant computes "
            "it (wings.py:177-178); physical.py:76 rounds it to (-0.7439, +-0.3815, 0.0687)."
        ),
        (
            "The body inertia is the estimate of the old plant, not measured "
            "(physical.py:39-42); the shaft limits and time constant are assumed "
            "(physical.py:88-91)."
        ),
        (
            "Not imported, needed by a later stage: GOMBOC_HELM = -1 (physical.py:31-32), the "
            "sign from the helm of Gomboc to the yaw servos: Gomboc's helm turns the craft to "
            "starboard, yaw_port and yaw_stbd turn it to port, so yaw = -helm. A controller "
            "that flies both plants needs it."
        ),
    ]
    return hs.ImportReport(
        kind="gomboc",
        sources=_source_files(),
        deviations=deviations,
        notes=tuple(notes),
    )


# The project


def project() -> hs.Project:
    """The MiniPOC project: the vessel, its mesh plan and its import report, each declaration
    site set to `SITE`."""
    vessel = minipoc()
    plan = mesh_plan(vessel)
    report = import_report(vessel)
    return hs.Project(sited(vessel, SITE), sited(plan, SITE), sited(report, SITE))


TABLES = PROJECT / "tables"


def tables() -> tuple[hs.SectionTable, ...]:
    """The section tables of the craft (design 19.36), one for each section shape of its lifting
    parts, from `project/tables/`. `scripts/make_section_tables.py` made them (`pixi run -e
    tables python scripts/make_section_tables.py --craft table_craft:minipoc --out
    vessels/minipoc/project/tables`), over the speed range of the plan. Use them with
    `hs.Viscous(tables())`."""
    return hs.read_section_tables(TABLES)


def main() -> int:
    """Write the project to `vessels/minipoc/project/` and print the files."""
    project().save(PROJECT)
    for name in ("vessel.json", "mesh_plan.json", "import_report.json"):
        print(PROJECT / name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
