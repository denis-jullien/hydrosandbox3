"""The kitefoil as a craft: a front wing, a stabiliser, a mast and a fuselage, from one STEP file.

`python -m vessels.kitefoil.define` opens the STEP file, cuts the parts and writes the project
(`craft.json`, `solve.json`, `import_report.json`, `cad_binding.json`) to
`vessels/kitefoil/project/`. When the pixi lock moves the version of the CAD kernel, write the
project again: the cuts change at the ninth digit and the import report goes stale (the
`source_position` gate fails with "stale").

Sources. The STEP file of `assets/` (see `assets/SOURCES.md`) and the earlier project
hydrosandbox2 (commit 5e6663e), which simulated this craft. In the comments, `contributors.py:N`,
`eom.py:N` and `servo.py:N` are the line N of `src/hydrosandbox/dynamics/<file>` of
hydrosandbox2; `kitefoil.py:N` is `src/hydrosandbox/definition/kitefoil.py`; `free_surface.py:N`
and `kitefoil_drag.py:N` are in `src/hydrosandbox/validation/`. "assumed" marks a value that
hydrosandbox2 calls estimated or unmeasured.

Axes and origin. The file is in millimetres; its x axis points aft, its z axis up, and the craft
is symmetric about the plane y = 88 mm. Body axes: x forward, y starboard, z down; the origin is
the CAD origin moved to the plane of symmetry (`PLACEMENT`). Which side is starboard cannot be seen
on a symmetric craft: +y of the file is starboard, as in the earlier projects.

Parts. Each solid is found by its measured row of the solid table (`SOLIDS`), not by its index.

- Front wing and stabiliser: each a `Foil` over its full span, port to starboard, cut by the
  station rule (`hydrosandbox.cad.binding`). The cuts are exact, so neither half is a mirror of
  the other. The end stations are 0.005 of the span inside each tip: a plane through the rounded
  tip cuts nothing. The station rule sets the upper side of a foil listed port to starboard to
  -z. The stabiliser is cambered toward +z (down), so its airfoil has a negative camber.
- Stations. Each part has a station at each corner of its planform (`_WING_CORNERS`,
  `_STABILISER_CORNERS`, `_MAST_CORNERS`), where its chord law has a kink. Where the leading and
  the trailing edge are straight between two corners, the CAD surface is ruled, as the loft is,
  and no station is needed between them (the wing and the stabiliser near the centre, the
  whole mast). Toward the tips the
  leading edge curves and the foil bends down; there the stations were chosen with the fewest
  segments for which every segment is within the `source_position` limit (`_WING_CURVED`,
  `_STABILISER_CURVED`; the import report gives the distances).
- Elevator: one flap on the stabiliser, hinge at 0.65 chord, from y = -0.08471 m to +0.08471 m,
  the hinge of hydrosandbox2 (kitefoil.py:109-112, `node_1` and `node_2` at 0.08471 m and
  0.25413 m from the port station, which is 0.005 of the span inside the port tip). The
  stabiliser has a station at each end of the flap.
- Mast: a `Strut`, top to foot. The solid ends in a board plate at its top (z above -0.9000 m);
  the first station is 0.5 mm below the plate. The foot of the solid is a flat face at
  z = -0.0025 m inside the fuselage; the last station is 0.5 mm above it. The mast does not meet
  the front wing: its leading edge is 24.7 mm aft of the trailing edge of the wing.
- Fuselage: a `Pod` with the radius of the circle of equal area at each station. It is not a
  body of revolution (its aft part is a keyhole with a keel down to the stabiliser), and no gate
  judges a pod; the import report gives its distance to the CAD surface.
- Body: the mass, the centre of gravity and the inertia of hydrosandbox2: the four solids at one
  bulk density (`_body`).
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
import sys
import time
from pathlib import Path
from typing import NamedTuple, cast

import numpy as np

import hydrosandbox as hs
from hydrosandbox.axes import turn_of
from hydrosandbox.cad import (
    Binding,
    CadSession,
    LiftingBinding,
    PodBinding,
    SolidInfo,
    apply,
    deviation,
    find_solid,
    open_step,
)
from hydrosandbox.definition.axes import turn_matrix
from hydrosandbox.mesh.loft import loft
from hydrosandbox.mesh.position import distance_to_triangles, loft_triangles
from vessels._project import sited

HERE = Path(__file__).parent
ASSETS = HERE / "assets"
PROJECT = HERE / "project"
SITE = "vessels/kitefoil/define.py"
"""The declaration site of each record of the saved project: a path in the repository, not a
path of one machine."""

STEP_NAME = "V05_final_view_003_clean2.STEP"
STEP_PATH = f"vessels/kitefoil/assets/{STEP_NAME}"
"""The STEP file, as a path from the root of the repository (the binding and the report)."""
# The placement of the file: x aft, y starboard, z up, in mm. Body point = turn(axes, 1e-3 p)
# + at_m. The plane of symmetry y = 88 mm of the file is body y = 0: at_m = (0, -0.088, 0). This
# is the axes map of before ("-x", "+y", "-z", body origin at file (0, 88, 0) mm): it gave
# body = R (1e-3 p - 1e-3 (0, 88, 0)), and at_m = -turn(axes, 1e-3 (0, 88, 0)) = (-0.0, -0.088,
# -0.0), written with +0.0. 88 * 1e-3 == 0.088 in float64, so the numbers are the same. The
# craft is in body axes and the CAD session reads a placement against the body axes.
PLACEMENT = hs.Placement((0.0, -0.088, 0.0), hs.Axes("-x", "+y", "-z"), "mm", declared_at=SITE)
DEG = math.pi / 180.0

# The solid table of the file in body axes (`hs cad solids <file> --unit mm --axes -x,+y,-z
# --at-m 0,-0.088,0`), as `find_solid` matches it: box and volume within 1e-3, the same faces.
SOLIDS = {
    "front_wing": SolidInfo(0, (-0.0552465, -0.3169689, 0.0015323),
                            (0.0651626, 0.3169716, 0.0422792), 3.9339444530674e-04, 367,
                            declared_at=SITE),
    "stabiliser": SolidInfo(1, (-0.534997, -0.1711276, 0.0198606),
                            (-0.4549836, 0.1711304, 0.0383847), 8.142290121737e-05, 332,
                            declared_at=SITE),
    "fuselage": SolidInfo(2, (-0.5350012, -0.0150961, -0.012206),
                          (0.0568324, 0.0150989, 0.0230015), 2.476180133379e-04, 400,
                          declared_at=SITE),
    "mast": SolidInfo(3, (-0.2945281, -0.0662355, -0.9086245),
                      (-0.0369213, 0.0662382, -0.002499), 1.3984491639640e-03, 177,
                      declared_at=SITE),
}

END_STATION_INSET = 0.005
"""The end stations of a foil are this fraction of its span inside each tip: a plane through
the rounded tip cuts nothing (kitefoil.py:70-76, `WING_STATION_INSET`)."""

# Stations, metres along body y (foils, the starboard half; the port half is its mirror) or
# body z (mast, top to foot). Corners of the planform, measured with plane cuts normal to the
# station axis at steps of 0.05 mm to 0.1 mm:
# - front wing: the chord is 105.53 mm and constant from the centre to y = 0.01475; the trailing
#   edge then goes aft in a straight line to y = 0.03500 (chord 119.85 mm); from there the
#   planform is curved. The station is at 0.03505: with its plane through the corner line the
#   CAD kernel of stage 1b found no loop (`apply`, "misses the solid"); the kernel of today
#   (OCP) finds one there, and the station stays; 0.05 mm off it moves the trailing edge of the
#   loft by less than 0.04 mm;
# - stabiliser: the trailing edge and the leading edge are straight from the centre to
#   y = 0.02000 (chord 80.00 mm to 79.16 mm); from there the planform is curved;
# - mast: the leading edge is straight at x = -0.065; the chord is 105.08 mm and constant from
#   the foot to z = -0.0125, then grows in a straight line to z = -0.31093 (121.06 mm), then in a
#   steeper straight line to z = -0.89975 (199.68 mm); the plate starts at z = -0.9000.
_WING_CORNERS = (0.01475, 0.03505)
_STABILISER_CORNERS = (0.02000,)
_FLAP_END_Y = 0.08471  # kitefoil.py:109-112, see the module docstring
_MAST_CORNERS = (-0.31093, -0.0125)
_MAST_TOP_Z = -0.8995  # 0.5 mm below the plate face at z = -0.9000
_MAST_FOOT_Z = -0.0030  # 0.5 mm above the flat foot face at z = -0.0025
# The curved part of each foil, from its last corner to its end station (`_tip_y`): the fewest
# stations for which each segment is within the `source_position` limit (0.01 x the mean
# chord: 0.885 mm on the wing, 0.571 mm on the stabiliser). Found with a dense binding of the
# half foil (166 and 112 stations, 1 mm to 2.5 mm apart) as the reference surface: the
# distance of each candidate segment to it in the two directions, and the fewest segments by
# dynamic programming; then measured on the CAD (import report). On the reference surface, no
# set with one station fewer on a half has each segment within the limit.
_WING_CURVED = (0.0975, 0.1525, 0.2075, 0.26, 0.287, 0.305)
_STABILISER_CURVED = (0.052, 0.122, 0.139, 0.154, 0.164)

# The fuselage: stations along -x from the front of its box, metres. Close at the blunt nose,
# then every 0.02 m to the tail.
FUSELAGE_STATIONS = (0.001, 0.003, 0.006, 0.010) + tuple(
    round(0.02 * k, 3) for k in range(1, 30)
)

# The elevator (kitefoil.py:109-112; servo.py:338-376).
HINGE_X_OVER_C = 0.65  # kitefoil.py:91-99: "65% chord"
# servo.py:353, `lag_s = 0.020`: assumed (servo.py:357-364, "UNMEASURED ... a declared shape").
ELEVATOR_TIME_CONSTANT_S = 0.020
# servo.py:350-354: the travel is (deck - 10, deck + 10) degrees with the deck angle
# `ELEVATOR.rotation_amplitude_deg` = 10 (kitefoil.py:112): 0 to 20 degrees. It is the interval
# on which hydrosandbox2 solved its added-mass schedule, not a measured stop (servo.py:373-376).
# hydrosandbox2 turns the elevator right-hand about the hinge from node_1 to node_2, body +y
# (solver/hinges.py:150-164, 527-538): a positive angle moves the trailing edge down, as a
# positive flap angle of hs does.
ELEVATOR_LIMITS_RAD = (0.0, 20.0 * DEG)

# The body (eom.py:1984-2013, `kitefoil_rigid_bodies`): one rigid body, the four solids at one
# bulk density. Values in the axes of the file and metres: x aft, y with the plane of symmetry
# at 0.088, z up.
BULK_DENSITY_KGM3 = 1500.0  # contributors.py:1562, assumed ("ESTIMATED", contributors.py:1558)
SOLID_VOLUMES_M3 = {  # contributors.py:1532-1537, measured
    "front_wing": 3.9339445345166167e-04,
    "stabilizer": 8.142291342642688e-05,
    "fuselage": 2.476180134255225e-04,
    "mast": 1.398449166063986e-03,
}
SOLID_CENTROIDS_M = {  # contributors.py:1547-1556, measured centres of volume
    "front_wing": (-1.0806117538087835e-02, 8.799499741529455e-02, -1.1917189692714335e-02),
    "stabilizer": (4.917599450847008e-01, 8.800922787341899e-02, -2.346196679157098e-02),
    "fuselage": (1.9236382549940392e-01, 8.800267523193722e-02, -3.153315915447494e-03),
    "mast": (1.365309387706906e-01, 8.800084417520201e-02, 6.051480340861535e-01),
}
SOLID_SECOND_MOMENTS_M5 = {  # eom.py:1894-1915, measured, about each centre of volume
    "front_wing": ((7.7161379578e-06, 1.9472463314e-10, 1.9066659182e-08),
                   (1.9472463314e-10, 2.5786475397e-07, -9.2114723881e-11),
                   (1.9066659182e-08, -9.2114723881e-11, 7.9400058150e-06)),
    "stabilizer": ((4.4517492269e-07, -2.8979602514e-11, 3.0707570760e-10),
                   (-2.8979602514e-11, 2.2077595885e-08, 1.2899113699e-11),
                   (3.0707570760e-10, 1.2899113699e-11, 4.6661281911e-07)),
    "fuselage": ((2.2490818377e-08, 4.0344000570e-11, 8.7273344341e-09),
                 (4.0344000570e-11, 5.6187401125e-06, 5.0786896497e-12),
                 (8.7273344341e-09, 5.0786896497e-12, 5.6156854286e-06)),
    "mast": ((9.5546842461e-05, -1.2668068287e-10, -5.6893612366e-06),
             (-1.2668068287e-10, 9.8066488469e-05, -3.7945998813e-10),
             (-5.6893612366e-06, -3.7945998813e-10, 3.0199460645e-06)),
}

# Solve settings. The towing-tank runs of this design are at 3.5 m/s and 4.0 m/s, and the carriage
# tops out at 4 m/s (martinezbarbera2025 Table B2, free_surface.py:446-460; "4 m/s (laboratory
# conditions)", free_surface.py:550-566). Reference speed: 4.0 m/s. dt 5 ms is a first setting
# of a mesh choice, not physics, with no source: it gives 4, 3 and 7 chordwise rings (wing,
# stabiliser, mast; the rule of `hs.Solve.part`).
# The speed range is the range of use: 3.0 to 5.0 m/s, a round range about the tank speeds
# 3.5 m/s and 4.0 m/s above. The step ratio of the `step_ratio` gate (U dt over the mean
# trailing ring chord, limits 0.5 to 2) at 3.0 and 5.0 m/s: front wing (trailing ring 22.87 mm)
# 0.656 and 1.093; stabiliser (20.64 mm) 0.727 and 1.211; mast (20.58 mm) 0.729 and 1.215. The
# sailing speed of 10 m/s (kitefoil_drag.py:114-117) is not in the range.
DT_S = 0.005
REFERENCE_SPEED_MS = 4.0
SPEED_RANGE_MS = (3.0, 5.0)


# The binding


def _span_m(name: str) -> float:
    """The span of a foil: the y extent of the box of its solid."""
    return SOLIDS[name].extent_m[1]


def _tip_y(name: str) -> float:
    """The y of the starboard end station of a foil: `END_STATION_INSET` of the span inside the
    tip."""
    return SOLIDS[name].bbox_max_m[1] - END_STATION_INSET * _span_m(name)


def _full_span(half: tuple[float, ...]) -> tuple[float, ...]:
    """The stations of a foil, port to starboard, from the stations of its starboard half
    (the centre first)."""
    return tuple(-y for y in reversed(half[1:])) + half


def _wing_stations() -> tuple[float, ...]:
    return _full_span((0.0, *_WING_CORNERS, *_WING_CURVED, round(_tip_y("front_wing"), 5)))


def _stabiliser_stations() -> tuple[float, ...]:
    half = sorted({0.0, *_STABILISER_CORNERS, _FLAP_END_Y, *_STABILISER_CURVED})
    return _full_span((*half, round(_tip_y("stabiliser"), 5)))


def _mast_stations() -> tuple[float, ...]:
    return (_MAST_TOP_Z, *_MAST_CORNERS, _MAST_FOOT_Z)


def binding() -> Binding:
    """The CAD binding of the kitefoil: the file, its placement, and the four parts. Reads the
    STEP file once for its SHA-256."""
    sha256 = hashlib.sha256((ASSETS / STEP_NAME).read_bytes()).hexdigest()
    parts = (
        LiftingBinding("front_wing", "foil", SOLIDS["front_wing"], _wing_stations(), "+y", "-z",
                       declared_at=SITE),
        LiftingBinding("stabiliser", "foil", SOLIDS["stabiliser"], _stabiliser_stations(), "+y",
                       "-z", declared_at=SITE),
        LiftingBinding("mast", "strut", SOLIDS["mast"], _mast_stations(), "+z", "+y",
                       declared_at=SITE),
        PodBinding("fuselage", SOLIDS["fuselage"], FUSELAGE_STATIONS, declared_at=SITE),
    )
    return Binding(hs.SourceFile(STEP_PATH, sha256, declared_at=SITE), PLACEMENT, parts,
                   declared_at=SITE)


# The craft


def _body() -> hs.Body:
    """The rigid body of hydrosandbox2 (eom.py:1984-2013): the mass of each solid is its volume
    times `BULK_DENSITY_KGM3`; the centre of gravity is the centre of the masses; the inertia is
    the sum of the second moment of each solid times the density and of its parallel-axis term
    about the centre of gravity. Then turned to body axes by `PLACEMENT`, by index and sign
    (the centre of gravity is moved by `at_m` too)."""
    names = tuple(SOLID_VOLUMES_M3)
    masses = np.array([BULK_DENSITY_KGM3 * SOLID_VOLUMES_M3[name] for name in names])
    centres = np.array([SOLID_CENTROIDS_M[name] for name in names])
    mass = float(masses.sum())
    cg = masses @ centres / mass
    inertia = np.zeros((3, 3))
    for k, name in enumerate(names):
        d = centres[k] - cg
        inertia += BULK_DENSITY_KGM3 * np.array(SOLID_SECOND_MOMENTS_M5[name])
        inertia += masses[k] * (float(d @ d) * np.eye(3) - np.outer(d, d))
    turn = turn_of(tuple(PLACEMENT.axes))
    cg_body = PLACEMENT.to_body(cg)
    rows = cast(hs.Mat3, tuple(tuple(float(v) for v in row) for row in inertia))
    return hs.Body(
        mass_kg=mass,
        cg_m=(float(cg_body[0]), float(cg_body[1]), float(cg_body[2])),
        inertia_cg_kgm2=turn_matrix(turn, rows),
    )


def _flap_eta(foil: hs.Foil) -> tuple[float, float]:
    """The `eta` of the two stations at the ends of the elevator."""
    eta = foil.shape.stations
    y = np.array([section.le_m[1] for section in foil.sections])
    ends = []
    for value in (-_FLAP_END_Y, _FLAP_END_Y):
        k = int(np.argmin(np.abs(y - value)))
        if abs(y[k] - value) > 1e-4:
            raise hs.InvalidDefinition(
                f"stabiliser: no station at the end of the elevator, y = {value} m",
                data={"y_m": value},
            )
        ends.append(float(eta[k]))
    return ends[0], ends[1]


def kitefoil(session: CadSession, the_binding: Binding | None = None) -> hs.Craft:
    """Make the kitefoil from its STEP file, open in `session` with `PLACEMENT`.
    `the_binding` is `binding()` when not given. The parts: three lifting parts (front wing,
    stabiliser with the flap `elevator`, mast) and the fuselage; one actuator, on the flap."""
    bound = apply(binding() if the_binding is None else the_binding, session)
    stabiliser = cast(hs.Foil, bound.parts["stabiliser"])
    elevator = hs.Flap("elevator", HINGE_X_OVER_C, limits_rad=ELEVATOR_LIMITS_RAD,
                       eta=_flap_eta(stabiliser))
    stabiliser = dataclasses.replace(stabiliser, flaps=(elevator,))
    parts = [
        cast(hs.Foil, bound.parts["front_wing"]),
        stabiliser,
        cast(hs.Strut, bound.parts["mast"]),
        cast(hs.Pod, bound.parts["fuselage"]),
    ]
    actuators = [hs.FirstOrder("elevator", elevator, ELEVATOR_TIME_CONSTANT_S)]
    return hs.Craft("kitefoil", parts, body=_body(), actuators=actuators)


def solve() -> hs.Solve:
    """The solve settings: dt 5 ms, reference speed 4 m/s (the towing tank), `SPEED_RANGE_MS`;
    the counts of each lifting part from the rule of `hs.Solve.part`; the defaults of the flow;
    no section tables (`tables()` gives them)."""
    return hs.Solve(dt_s=DT_S, reference_speed_ms=REFERENCE_SPEED_MS,
                    speed_range_ms=SPEED_RANGE_MS)


# The import report


class PodDistance(NamedTuple):
    """The distance between the loft of the fuselage and its CAD surface, metres."""

    on_surface_max_m: float
    on_surface_mean_m: float
    coverage_max_m: float
    coverage_mean_m: float


POD_AROUND = 40
"""The points of each ring of the loft of the fuselage that `pod_distance` measures: the
default of `loft`."""
POD_SPACING_M = 0.002
"""The spacing of the CAD surface points of the fuselage that `pod_distance` measures."""


def pod_distance(pod: hs.Pod, session: CadSession) -> PodDistance:
    """The distance from the loft of `pod` to the faces of its solid (exact), and from points of
    those faces `POD_SPACING_M` apart to the loft (to its triangles)."""
    index = find_solid(session, SOLIDS["fuselage"])
    lofted = loft(pod, around=POD_AROUND)
    on_surface = session.distance_m(index, lofted.points)
    cloud = session.surface_points(index, POD_SPACING_M)
    coverage = distance_to_triangles(cloud, loft_triangles(lofted))
    return PodDistance(float(on_surface.max()), float(on_surface.mean()),
                       float(coverage.max()), float(coverage.mean()))


def _mm(value_m: float) -> str:
    return f"{value_m * 1e3:.2f} mm"


def _repository_path(path: str) -> str:
    """`path` from the root of the repository, with "/" between the names; a path outside the
    repository as it is."""
    root = HERE.parents[1].resolve()
    full = Path(path).resolve()
    return full.relative_to(root).as_posix() if full.is_relative_to(root) else path


def import_report(
    craft: hs.Craft, session: CadSession, the_binding: Binding | None = None
) -> hs.ImportReport:
    """The import report of `craft`: the STEP file, the deviation of each of the three lifting
    parts from the CAD surface, and notes on what was not imported or was changed."""
    the_binding = binding() if the_binding is None else the_binding
    deviations = tuple(
        deviation(craft.part(name, kind), the_binding, session)
        for name, kind in (("front_wing", hs.Foil), ("stabiliser", hs.Foil), ("mast", hs.Strut))
    )
    pod = pod_distance(craft.part("fuselage", hs.Pod), session)
    body = craft.body
    notes = [
        (
            "Not imported: the board plate at the top of the mast (z above -0.9000 m); the "
            "rounded tips of the two foils outside the end stations "
            f"({END_STATION_INSET:g} of the span inside each tip); the board and the rider (not "
            "in the file). The uncovered "
            "distance of each part (CAD points outside its end section planes) measures what "
            "is left out; no gate judges it."
        ),
        (
            f"fuselage: a Pod with the radius of equal area at {len(FUSELAGE_STATIONS)} "
            "stations, on an axis along -x through the centre of area of its first cut. The "
            "solid is not a body of revolution: its sections are about round at the front, and "
            "its aft part is a keyhole with a keel down to the stabiliser; the centres of its "
            "sections are not on one line. No gate judges a pod. Distance between the loft "
            f"and the CAD surface: from the loft to the CAD faces {_mm(pod.on_surface_max_m)} "
            f"at most, {_mm(pod.on_surface_mean_m)} mean; from CAD surface points "
            f"{POD_SPACING_M * 1e3:g} mm apart to the loft {_mm(pod.coverage_max_m)} at most, "
            f"{_mm(pod.coverage_mean_m)} mean."
        ),
        (
            f"body: mass {body.mass_kg:.4g} kg, centre of gravity and inertia of hydrosandbox2 "
            "(dynamics/eom.py:1984-2013): the four solids at one bulk density of "
            f"{BULK_DENSITY_KGM3:g} kg/m3, assumed (contributors.py:1558-1562, 'ESTIMATED'). "
            "The volumes, the centres of volume and the second moments are measured on this "
            "file (contributors.py:1532-1556, eom.py:1894-1915). The board, the rider and the "
            "structure inside the mast are not in it; with one density the centre of gravity "
            "is the centre of buoyancy."
        ),
        (
            f"elevator: a flap of the stabiliser, hinge at {HINGE_X_OVER_C:g} chord, from "
            f"y = -{_FLAP_END_Y} m to +{_FLAP_END_Y} m (kitefoil.py:109-112). hydrosandbox2 "
            "gives a straight hinge line at 64.8 % to 66.7 % of the chord and a blending band "
            "of 0.006 m; hs has one hinge fraction per foil and no band. Time constant "
            f"{ELEVATOR_TIME_CONSTANT_S:g} s, assumed (servo.py:353-364, 'UNMEASURED'); limits "
            "0 to 20 degrees, the interval of the added-mass schedule of hydrosandbox2 "
            "(servo.py:350-354, 373-376), not a measured stop. A positive angle moves the "
            "trailing edge down in both projects."
        ),
        (
            "Axes: +y of the file is starboard, as in the earlier projects; the craft is "
            "symmetric, so the file cannot show which side is starboard."
        ),
        (
            f"mast: from z {_MAST_TOP_Z} m (0.5 mm below the board plate) to z {_MAST_FOOT_Z} m "
            "(0.5 mm above the flat foot face of the solid, inside the fuselage). The mast "
            "stands on the fuselage, 24.7 mm aft of the trailing edge of the front wing, so no "
            "station is set by the front wing; the junction_clearance gate passes."
        ),
        (
            "Between its two end sections no point of a part was left out of its deviation: "
            "each part has a station at each corner of its planform, so its loft follows the "
            "CAD surface there, inside the fuselage too. The CAD surface outside the two end "
            "sections (the rounded tips, the board plate on the mast) is not in the coverage: "
            "uncovered_max_m of each part measures it, and no gate judges it."
        ),
    ]
    # The file that the session cut (`deviation` refused another SHA-256), its path from the root
    # of the repository: a path of this machine means nothing in a saved project.
    source = hs.SourceFile(_repository_path(session.source.path), session.source.sha256)
    return hs.ImportReport(kind="cad", sources=(source,), deviations=deviations,
                           notes=tuple(notes))


# The project


def project() -> hs.Project:
    """The kitefoil project: the craft, its solve settings, its import report and its CAD
    binding, each declaration site set to `SITE`. Opens the STEP file."""
    the_binding = binding()
    with open_step(ASSETS / STEP_NAME, PLACEMENT) as session:
        craft = kitefoil(session, the_binding)
        report = import_report(craft, session, the_binding)
    return hs.Project(sited(craft, SITE), sited(solve(), SITE), sited(report, SITE),
                      sited(the_binding, SITE))


TABLES = PROJECT / "tables"


def tables() -> tuple[hs.SectionTable, ...]:
    """The section tables of the craft (design 19.36), one for each section shape of its lifting
    parts, from `project/tables/`. A script of stage 2 (`make_section_tables.py`, now deleted;
    `scripts/make_tables.py` replaces it) made them with NeuralFoil up to 10 m/s: the speed range
    of the solve is 3 to 5 m/s, the tables go to 10 m/s for the record at 10 m/s (design 19.36,
    test 10). Use them with `hs.Solve(..., tables=tables())`."""
    return hs.read_section_tables(TABLES)


def main() -> int:
    """Write the project to `vessels/kitefoil/project/`, print the files and the time."""
    start = time.perf_counter()
    project().save(PROJECT)
    for name in ("craft.json", "solve.json", "import_report.json", "cad_binding.json"):
        print(PROJECT / name)
    print(f"{time.perf_counter() - start:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
