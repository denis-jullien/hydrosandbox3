"""The junction drag, the pod drag and the strut drag at the waterline of a craft, as host
functions (design 19.36; free-surface design 5.6).

`appendages` makes the items of a craft: one for each junction of a strut and one for each pod.
`appendage_loads` gives their wrenches for a body velocity and joint angles. With a free surface
`waterline_items` makes one item for each strut (its section table), and `strut_loads` gives the
strut drag at the waterline for a body velocity, joint angles and a plane (the pose against calm
water, or in a sea the plane of the sea step). In a sea the onset at each point gets the water
velocity of the sea (`sea=`).
The captive and prescribed results, the trim (its rows), `linearize` (each difference) and
`advance` (each step) use them; the last three through `sim.trim.terms_of` (design 19.36).

- Junction drag: `walree1999` eq. 2.114, from `hoerner1965` chapter VIII eq. 13:
  `D = 1/2 rho |V|^2 t^2 (17 (t/c)^2 - 0.05)`, with `t` and `t/c` of the section of the strut at
  the welded end. The source gives wind tunnel data of aircraft junctions with no fairing, and
  the term has no fairing factor. The formula is negative below `t/c = 0.054`: there the term is
  zero and the build gives a note (a call of design 19.36). A junction whose part is a foil has
  no term (design 19.36: the force goes to the strut) and the build gives a note.
- Pod drag: `walree1999` eq. 2.116, from `hoerner1965` eq. 28:
  `C_D = C_F (1 + 1.5 (d/l)^1.5 + 7 (d/l)^3)` on the wetted area. `C_F` is the ITTC 57 line
  (tripped) or the Prandtl-Schlichting transition line (free), the lines of `walree1999`
  section 2.7. The Reynolds number is `|V| l / nu`. The wetted area is that of the surface of
  revolution of the stations (frusta). There is no cross-flow term.
- Strut drag at the waterline (free-surface design 5.6; `strut_loads`, only with a pose, that is
  with `free_surface` not `"none"`): on each strut that the plane crosses, the spray drag of
  `walree1999` eq. 2.111 and the wave drag of eq. 2.112 (`strut_waterline_drag`), with `t` the
  thickness and `c` the chord of the strut section at the waterline (`WaterlineItem`,
  `waterline_of`). The force acts at the middle of the chord of that section.
- Each force is along the onset `V` at its point, with the point moved by the joint angles.
  There is no joint rate and no gust. Body axes: a drag has `force_x < 0` for a craft that moves
  forward. A wrench is `(force (3), moment (3))` about the body origin.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import Pod, Strut, frame_of
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.health import HealthLine, Kind
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.statics import G_MS2
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import onset_of_body
from hydrosandbox.solver.sea_step import SeaStep, water_velocity
from hydrosandbox.solver.surface import Pose
from hydrosandbox.wrench import Wrench

THIN_STRUT = 0.054
"""Below this `t/c` the junction formula is negative (design 19.36)."""

_Array = NDArray[np.float64]


TRIPPED_FLOOR_RE = 1.0e4
"""Below this Reynolds number the ITTC 57 line is held at its value here (ruling F10 of the
coordinator of the plan `2026-11-27-force-balance`). A numerical floor, not physics
(`friction_tripped`)."""

LAMINAR_CROSSING_RE = 4.87e5
"""The Reynolds number where the Blasius laminar line and the Prandtl-Schlichting transition
line have the same value, `C_F` 0.00190 (computed, `friction_free`). For information only: the
code takes the larger line and does not read this value."""


def friction_tripped(re: float) -> float:
    """The ITTC 57 line, `0.075 / (log10 Re - 2)^2` (`walree1999` section 2.7).

    Below `TRIPPED_FLOOR_RE` (1e4) the line is held at its value at 1e4, 0.01875. This is a
    numerical floor against the singular point of the line at `Re` 100, not physics: a call of
    the coordinator (ruling F10). The source gives no lower limit of the line. Its size on a pod
    of the MiniPOC (length 0.377 m, viscosity 1.189e-6 m2/s): `Re` 1e4 is at 0.0315 m/s, where
    the pod drag is 6.3e-4 N, and at `Re` 100 (3.2e-4 m/s) it is 6.3e-8 N (computed with
    `appendage_loads`). `Re` 0 (no flow) gives 0, so no force and no error.
    """
    if re <= 0.0:
        return 0.0
    return 0.075 / (float(np.log10(max(re, TRIPPED_FLOOR_RE))) - 2.0) ** 2


def friction_free(re: float) -> float:
    """The larger of the Blasius laminar line `1.327 / sqrt(Re)` and the Prandtl-Schlichting
    transition line `0.074 / Re^0.2 - 1700 / Re` (`walree1999` section 2.7, which gives the two
    lines "depending on the flow regime").

    The source gives no Reynolds number for the change from one line to the other. "The larger
    of the two" is a call of the coordinator (ruling F10). The two lines cross at `Re` 4.87e5
    (`LAMINAR_CROSSING_RE`, `C_F` 0.00190), so the value is continuous there. Above the
    crossing the value is that of the transition line. Below it the transition line falls and
    is negative below `Re` 2.8e5: there the laminar line is used. `Re` 0 (no flow) gives 0, so
    no force and no error.
    """
    if re <= 0.0:
        return 0.0
    return max(1.327 / re**0.5, 0.074 / re**0.2 - 1700.0 / re)


SPRAY_COEFFICIENT = 0.24
"""`C_Ds` of the spray drag of a surface-piercing strut, on the area `t^2` (`walree1999` eq.
2.111)."""

WAVE_FROUDE_RANGE = (0.5, 2.0)
"""The chord Froude numbers `Fn_c = V / sqrt(g c)` between which `walree1999` eq. 2.112 gives
the strut wave drag `C_Dw = 2.0 - Fn_c` (on `t^2`): "a wave drag is present for a chord Froude
number between 0.50 and 2.0"."""

WATERLINE_STATIONS = 64
"""The equal steps in `eta` of the table of the strut sections that `waterline_of` reads (the
own stations of the shape are added). No source, a sampling setting: the chord and the
thickness are linear between two stations of the table. Cost if wrong: on a strut whose chord or
thickness is not linear in `eta` between two own stations, an error of the order of the change
of the section over 1/64 of the span."""

WATERLINE_POINTS = 201
"""The chordwise points (equal steps of the chordwise parameter `s`) at which the table
measures the thickness of a section: the largest distance of the upper and the lower surface
point at the same `s`. No source, a sampling setting. Cost if wrong: the largest thickness is
missed by the change of the thickness over 1/200 of the chord (about 1e-4 of `t` for a NACA
section)."""


STRUT_LOW_FROUDE_KIND = Kind("strut_low_froude")
"""The kind of the line of `strut_waterline_drag`: the chord Froude number at the waterline is
at or below the low end of `WAVE_FROUDE_RANGE`. Its subject: the strut (`strut_loads` gives the
name). Its number: the distance of the Froude number below the low end."""


def strut_waterline_drag(
    t_m: float, speed_ms: float, chord_m: float, density_kgm3: float
) -> tuple[float, HealthLine | None]:
    """The drag (N) of a strut that pierces the calm-water surface, with the thickness `t_m` and
    the chord `chord_m` of its section at the waterline and the speed `speed_ms` of the water
    there, and a health line or None (free-surface design 5.6). The line
    (`STRUT_LOW_FROUDE_KIND`) does not name the strut: `strut_loads` adds the name.

    - SOURCE `walree1999` eq. 2.111: the spray drag of surface-piercing struts and foil parts,
      `C_Ds = 0.24` on the area `t^2`.
    - SOURCE `walree1999` eq. 2.112: the wave drag `C_Dw = 2.0 - Fn_c` on `t^2`, with the chord
      Froude number `Fn_c = V / sqrt(g c)`, for `Fn_c` between 0.5 and 2.0 (`WAVE_FROUDE_RANGE`).
      Outside that range the source gives no value. At 2.0 and above the wave drag is 0 (the
      formula goes to 0 there). At 0.5 and below the wave drag is 0 and the health line says
      that the source gives no value there (the range rule of the stage 5 plan; the drag steps
      from 0 to 1.5 q t^2 at 0.5, a limit of the source).

    `D = 1/2 rho V^2 t^2 (C_Ds + C_Dw)`. A speed of 0 gives 0 and no line (no flow). The
    ventilation drag of eq. 2.108-2.109 is not here (stage 8)."""
    if speed_ms <= 0.0:
        return 0.0, None
    froude = speed_ms / float(np.sqrt(G_MS2 * chord_m))
    low, high = WAVE_FROUDE_RANGE
    wave: float = 0.0
    line: HealthLine | None = None
    if froude <= low:
        line = STRUT_LOW_FROUDE_KIND.line(
            f"the chord Froude number at the waterline is {froude:.3g}, not above {low:g}: "
            f"walree1999 eq. 2.112 gives no strut wave drag there, so the wave drag is 0 (the "
            "spray drag of eq. 2.111 stays)",
            number=abs(froude - low),
        )
    elif froude < high:
        wave = 2.0 - froude
    drag = 0.5 * density_kgm3 * speed_ms**2 * t_m**2 * (SPRAY_COEFFICIENT + wave)
    return drag, line


def junction_coefficient(t_over_c: float) -> float:
    """`17 (t/c)^2 - 0.05`, or 0 where this is negative (`walree1999` eq. 2.114; the zero is a
    call of design 19.36)."""
    return max(17.0 * t_over_c**2 - 0.05, 0.0)


@dataclass(frozen=True, eq=False)
class JunctionItem:
    """One junction of a strut. `part_index` is the index of the strut in `Layout.part_names`.
    `point_m` (3,) is the middle of the chord of the welded end, body axes at zero joint angles.
    `thickness_m` is `t`, `t_over_c` is `t/c` of that end section."""

    part: Strut
    part_index: int
    point_m: _Array
    frame: Frame
    thickness_m: float
    t_over_c: float
    coefficient: float


@dataclass(frozen=True, eq=False)
class PodItem:
    """One pod. `point_m` (3,) is its centre of volume, body axes at zero joint angles.
    `slender` is `d/l` and `factor` is `1 + 1.5 (d/l)^1.5 + 7 (d/l)^3` (`walree1999` eq. 2.116):
    constants of the build."""

    pod: Pod
    point_m: _Array
    frame: Frame
    wetted_m2: float
    length_m: float
    diameter_m: float
    slender: float
    factor: float


@dataclass(frozen=True, eq=False)
class WaterlineItem:
    """The section table of one strut for its drag at the waterline (free-surface design 5.6).
    `part_index` is the index of the strut in `Layout.part_names`. At each `eta` (E,) of the
    table (`WATERLINE_STATIONS` equal steps and the own stations of the shape that the mesh
    reads): `points_m` (E, 3) the middle of the chord (`Shape.chord_line` at 0.5), body axes at
    zero joint angles; `chord_m` (E,) the chord (`Station.chord_m`); `thickness_m` (E,) the
    largest distance of the upper and the lower surface at the same chordwise parameter
    (`WATERLINE_POINTS`)."""

    part: Strut
    part_index: int
    frame: Frame
    eta: _Array
    points_m: _Array
    chord_m: _Array
    thickness_m: _Array


JUNCTION_NOT_A_STRUT_KIND = Kind("junction_not_a_strut")
"""The kind of the note of `appendages` for a junction whose part is not a strut. Its subject:
the part and the other part of the junction. No number."""
JUNCTION_THIN_STRUT_KIND = Kind("junction_thin_strut")
"""The kind of the note of `appendages` for a strut with `t/c` below `THIN_STRUT`. Its subject:
the part and the other part of the junction. No number."""


@dataclass(frozen=True, eq=False)
class Appendages:
    """The junction items and the pod items of a craft, and the notes (health lines that the
    build makes build notes)."""

    junctions: tuple[JunctionItem, ...]
    pods: tuple[PodItem, ...]
    notes: tuple[HealthLine, ...]


class AppendageLoads(NamedTuple):
    """The wrenches (force, moment) in body axes: `junction_wrench` (J, 6), `pod_wrench` (P, 6)
    and their sum `total` (6,)."""

    junction_wrench: _Array
    pod_wrench: _Array
    total: _Array


class StrutLoads(NamedTuple):
    """The strut drag at the waterline (`strut_loads`): `wrench` (W, 6) of each waterline item
    (force, moment about the body origin, body axes; zero for a strut that the plane does not
    cross), their sum `total` (6,), and `health_lines`, the health lines of
    `strut_waterline_drag` with the name of the strut (its text and its subject)."""

    wrench: _Array
    total: _Array
    health_lines: tuple[HealthLine, ...]


def _wetted_m2(stations: tuple[tuple[float, float], ...]) -> float:
    """The lateral area of the frusta between the stations."""
    area = 0.0
    for (x0, r0), (x1, r1) in pairwise(stations):
        area += np.pi * (r0 + r1) * float(np.hypot(x1 - x0, r1 - r0))
    return float(area)


def appendages(craft: Craft, mesh: Mesh, lay: Layout) -> Appendages:
    """The items of `craft`: a junction item for each `Junction` of `mesh` whose part is a strut,
    a pod item for each pod. A junction on a foil and a strut with `t/c` below 0.054 give a note
    (module docstring)."""
    junctions: list[JunctionItem] = []
    notes: list[HealthLine] = []
    for record in mesh.junctions:
        part = craft.part(record.part)
        pair = (record.part, record.other)
        if not isinstance(part, Strut):
            notes.append(JUNCTION_NOT_A_STRUT_KIND.line(
                f"junction of {record.part} on {record.other}: the part is not a strut, "
                "so it has no junction drag term",
                subject=pair,
            ))
            continue
        end = 0.0 if record.end == 0 else 1.0  # the junction end of the strut
        shape = mesh.shape_of(part)  # the shape that the mesh read (`Shape.sampled`)
        station = shape.station(end)
        ratio = shape.airfoil(end).thickness_ratio
        point = station.le_m + 0.5 * station.chord_m * station.chord
        coefficient = junction_coefficient(ratio)
        if ratio < THIN_STRUT:
            notes.append(JUNCTION_THIN_STRUT_KIND.line(
                f"junction of {record.part} on {record.other}: t/c {ratio:.4f} is below "
                f"{THIN_STRUT}, so the junction drag term is zero",
                subject=pair,
            ))
        junctions.append(
            JunctionItem(
                part=part,
                part_index=lay.part_names.index(part.name),
                point_m=point,
                frame=frame_of(part),
                thickness_m=ratio * station.chord_m,
                t_over_c=ratio,
                coefficient=coefficient,
            )
        )
    pods: list[PodItem] = []
    for name in craft.part_names():
        pod = craft.part(name)
        if not isinstance(pod, Pod):
            continue
        stations = pod.stations
        length = stations[-1][0] - stations[0][0]
        diameter = 2.0 * max(radius for _, radius in stations)
        slender = diameter / length
        pods.append(
            PodItem(
                pod=pod,
                point_m=mesh.lofts[pod.name].centroid_m(),
                frame=frame_of(pod),
                wetted_m2=_wetted_m2(stations),
                length_m=length,
                diameter_m=diameter,
                slender=slender,
                factor=1.0 + 1.5 * slender**1.5 + 7.0 * slender**3,
            )
        )
    return Appendages(tuple(junctions), tuple(pods), tuple(notes))


def waterline_items(craft: Craft, mesh: Mesh, lay: Layout) -> tuple[WaterlineItem, ...]:
    """The waterline item of each strut of the lattice of `craft`, in the order of
    `Layout.part_names` (free-surface design 5.6). The simulator makes them at build with the
    section tables and a free surface."""
    return tuple(
        _waterline_item(part, mesh, lay.part_names.index(part.name))
        for part in (craft.part(name) for name in lay.part_names)
        if isinstance(part, Strut)
    )


def _waterline_item(part: Strut, mesh: Mesh, index: int) -> WaterlineItem:
    """The section table of the strut `part` (`WaterlineItem`) from the shape that the mesh
    reads (`Mesh.shape_of`)."""
    shape = mesh.shape_of(part)
    eta = np.union1d(np.linspace(0.0, 1.0, WATERLINE_STATIONS + 1), shape.stations)
    upper, lower = shape.surface(eta, np.linspace(0.0, 1.0, WATERLINE_POINTS))
    return WaterlineItem(
        part=part,
        part_index=index,
        frame=frame_of(part),
        eta=eta,
        points_m=np.asarray(shape.chord_line(eta, 0.5), dtype=np.float64),
        chord_m=np.array([shape.station(float(value)).chord_m for value in eta]),
        thickness_m=np.max(np.linalg.norm(upper - lower, axis=-1), axis=1),
    )


class Waterline(NamedTuple):
    """The strut section at the waterline (`waterline_of`): `point_m` (3,) the middle of its
    chord in body axes at the joint angles, `chord_m`, `thickness_m`, and `eta` of the strut."""

    point_m: _Array
    chord_m: float
    thickness_m: float
    eta: float


def waterline_of(item: WaterlineItem, rotation: _Array, position: _Array, pose: Pose
                 ) -> Waterline | None:
    """The section of the strut of `item` at the calm-water plane of `pose`, with the frame
    motion `x -> rotation x + position` of the strut; None when the plane does not cross it.

    The plane crosses a strut when one end of the line of the middles of its chords is in the
    water (depth > 0) and the other is not. The search for the change of sign always starts at
    the first station of the table: when the first station is the wet end, the waterline is
    between the last wet station before the first dry one and that dry station; when the last
    station is the wet end, it is between the first wet station and the dry station before it.
    So the waterline is the change of sign nearest to the first station, from the wet end or
    from the dry end. The two orders (from the wet end, or from the first station) give the same
    place when the depth of the line changes sign one time; they differ when it changes sign
    three or more times (a bent mast, or a large roll that puts a middle part of the line above
    or below the plane). No source for the order; cost if wrong: in that case the drag reads the
    section at another crossing than the one nearest to the wet end. The point, the chord and
    the thickness are linear in the depth between two stations of the table. A strut with both
    ends in the water, or both above it, has no waterline (a strut with a wet middle and two dry
    ends is outside the model, design 5.3). No source for the line of the middles of the chords
    (the source gives no place on a slanted section). Cost if wrong: on a strut at a large pitch
    or roll the plane crosses the leading and the trailing edge at sections up to a chord apart,
    and the section read here is that at the middle of the chord. This test is not the end-line
    test of the cut (`reference.cut`, ruling R10), so near the switch of the cut (a wet span
    under about 1e-3 of a strip width) the drag and the cut can disagree for that small span."""
    points = item.points_m @ np.asarray(rotation).T + np.asarray(position)
    depth = pose.z0_m + points @ pose.down
    wet = depth > 0.0
    if wet[0] == wet[-1]:
        return None
    if wet[0]:
        b = int(np.argmin(wet))  # the first station above the plane from the wet end
        a = b - 1
    else:
        a = int(np.argmax(wet))  # the first wet station from the dry end
        b = a - 1
    f = float(depth[a] / (depth[a] - depth[b]))
    return Waterline(
        points[a] + f * (points[b] - points[a]),
        float(item.chord_m[a] + f * (item.chord_m[b] - item.chord_m[a])),
        float(item.thickness_m[a] + f * (item.thickness_m[b] - item.thickness_m[a])),
        float(item.eta[a] + f * (item.eta[b] - item.eta[a])),
    )


def _moved(
    frames: FrameTree, frame: Frame, angles: Mapping[Signal, float], point: _Array,
    motions: dict[Frame, tuple[_Array, _Array]],
    poses: Mapping[Frame, tuple[_Array, _Array]] | None,
) -> _Array:
    """`point` moved by the motion of `frame` at `angles`. `poses`, when given, has the motion
    of the frame already (`advance.StepTable.poses`, the same function at the same angles).
    Else `motions` keeps the motion of each frame for one call of `appendage_loads` (the items
    of one frame share it)."""
    if frame == BODY:
        return point
    if poses is not None:
        rotation, position = poses[frame]
        return rotation @ point + position
    if frame not in motions:
        motions[frame] = frames.motion_arrays(frame, angles)
    rotation, position = motions[frame]
    return rotation @ point + position


def _motion(
    frames: FrameTree, frame: Frame, angles: Mapping[Signal, float],
    motions: dict[Frame, tuple[_Array, _Array]],
    poses: Mapping[Frame, tuple[_Array, _Array]] | None,
) -> tuple[_Array, _Array]:
    """The motion `(rotation, position)` of `frame` at `angles`, from `poses` or `motions` as in
    `_moved`; BODY does not move."""
    if frame == BODY:
        return np.eye(3), np.zeros(3)
    if poses is not None:
        rotation, position = poses[frame]
        return rotation, position
    if frame not in motions:
        motions[frame] = frames.motion_arrays(frame, angles)
    return motions[frame]


def _wrench(point: _Array, onset: _Array, drag: float, speed: float) -> _Array:
    return Wrench._at(drag * onset / speed, point).as_array()


def appendage_loads(
    items: Appendages,
    frames: FrameTree,
    nu: _Array,
    angles: Mapping[Signal, float],
    solve: Solve,
    density_kgm3: float,
    poses: Mapping[Frame, tuple[_Array, _Array]] | None = None,
    *,
    sea: SeaStep | None = None,
) -> AppendageLoads:
    """The wrenches of the junction and pod items for the body velocity `nu` (6,) and the joint
    `angles`.

    `solve` gives the transition setting and the viscosity. A point with
    `|V| = 0` gives no force. `poses`: the motion of the frames at `angles`
    (`advance.StepTable.poses`), or None to compute it with `frames`.

    `sea`: the sea of the step, or None for calm water. In a sea the onset at a point is
    the onset of the body motion plus the water velocity of the sea at that point (a relative
    velocity, sea design 5.2; no paper gives a pod or a junction in a sea, so the drag models
    are not changed). The water velocity is made in one call for all the points.
    """
    nu = np.asarray(nu, dtype=np.float64)
    line = friction_tripped if solve.transition == "tripped" else friction_free
    motions: dict[Frame, tuple[_Array, _Array]] = {}
    junction_points = [_moved(frames, item.frame, angles, item.point_m, motions, poses)
                       for item in items.junctions]
    pod_points = [_moved(frames, item.frame, angles, item.point_m, motions, poses)
                  for item in items.pods]
    water = None
    if sea is not None and (junction_points or pod_points):
        water = water_velocity(sea, np.array(junction_points + pod_points))
    junction = np.zeros((len(items.junctions), 6))
    for row, item in enumerate(items.junctions):
        point = junction_points[row]
        onset = onset_of_body(nu, point)
        if water is not None:
            onset = onset + water[row]
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        drag = 0.5 * density_kgm3 * speed**2 * item.thickness_m**2 * item.coefficient
        junction[row] = _wrench(point, onset, drag, speed)
    pod = np.zeros((len(items.pods), 6))
    for row, item in enumerate(items.pods):
        point = pod_points[row]
        onset = onset_of_body(nu, point)
        if water is not None:
            onset = onset + water[len(junction_points) + row]
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        re = speed * item.length_m / solve.viscosity_m2s
        drag = 0.5 * density_kgm3 * speed**2 * item.wetted_m2 * line(re) * item.factor
        pod[row] = _wrench(point, onset, drag, speed)
    return AppendageLoads(junction, pod, junction.sum(axis=0) + pod.sum(axis=0))


def strut_loads(
    items: tuple[WaterlineItem, ...],
    frames: FrameTree,
    nu: _Array,
    angles: Mapping[Signal, float],
    density_kgm3: float,
    pose: Pose,
    poses: Mapping[Frame, tuple[_Array, _Array]] | None = None,
    *,
    sea: SeaStep | None = None,
) -> StrutLoads:
    """The strut drag at the waterline (free-surface design 5.6) of the waterline items `items`
    (`waterline_items`) for the body velocity `nu` (6,), the joint `angles` and the plane
    `pose`: the pose of the craft against calm water, or in a sea the plane of the sea step
    (`advance` and `Simulator.prescribed` give it, plan C of stage 6, rulings C1 and C2). Each
    strut that the plane crosses (`waterline_of`) gets `strut_waterline_drag` of its waterline
    section, at the middle of the chord of that section, along the onset there. `poses`: as in
    `appendage_loads`. A strut with `|V| = 0` at that point gives no force.

    `sea`: the sea of the step, or None for calm water. In a sea the onset at the section point
    is the onset of the body motion plus the water velocity at that point (as in
    `appendage_loads`; sea design 5.2), made in one call for all the section points."""
    nu = np.asarray(nu, dtype=np.float64)
    motions: dict[Frame, tuple[_Array, _Array]] = {}
    wrench = np.zeros((len(items), 6))
    lines: list[HealthLine] = []
    sections = []
    for waterline in items:
        rotation, position = _motion(frames, waterline.frame, angles, motions, poses)
        sections.append(waterline_of(waterline, rotation, position, pose))
    water = None
    if sea is not None:
        # The water velocity at the row of each strut that the plane crosses (the other rows
        # stay 0 and are not read), made in one call.
        rows = [row for row, section in enumerate(sections) if section is not None]
        if rows:
            points = np.array([section.point_m for section in sections if section is not None])
            water = np.zeros((len(items), 3))
            water[rows] = water_velocity(sea, points)
    for row, waterline in enumerate(items):
        section = sections[row]
        if section is None:
            continue
        onset = onset_of_body(nu, section.point_m)
        if water is not None:
            onset = onset + water[row]
        speed = float(np.linalg.norm(onset))
        drag, line = strut_waterline_drag(section.thickness_m, speed, section.chord_m,
                                          density_kgm3)
        if line is not None:
            name = waterline.part.name
            lines.append(replace(line, text=f"strut {name}: {line.text}", subject=(name,)))
        if speed > 0.0:
            wrench[row] = _wrench(section.point_m, onset, drag, speed)
    return StrutLoads(wrench, wrench.sum(axis=0), tuple(lines))
