"""The junction drag and the pod drag of a craft, as host functions (design 19.36).

`appendages` makes the items of a craft: one for each junction of a strut and one for each pod.
`appendage_loads` gives their wrenches for a body velocity and joint angles. The captive and
prescribed results, the trim (its rows), `linearize` (each difference) and `advance` (each
step) use them; the last three through `sim.trim.terms_of` (design 19.36).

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
- Each force is along the onset `V` at its point, with the point moved by the joint angles.
  There is no joint rate and no gust. Body axes: a drag has `force_x < 0` for a craft that moves
  forward. A wrench is `(force (3), moment (3))` about the body origin.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import Pod, Strut, frame_of
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import onset_of_body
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
class Appendages:
    """The junction items and the pod items of a craft, and the notes of the build."""

    junctions: tuple[JunctionItem, ...]
    pods: tuple[PodItem, ...]
    notes: tuple[str, ...]


class AppendageLoads(NamedTuple):
    """The wrenches (force, moment) in body axes: `junction_wrench` (J, 6), `pod_wrench` (P, 6)
    and their sum `total` (6,)."""

    junction_wrench: _Array
    pod_wrench: _Array
    total: _Array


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
    notes: list[str] = []
    for record in mesh.junctions:
        part = craft.part(record.part)
        if not isinstance(part, Strut):
            notes.append(
                f"junction of {record.part} on {record.other}: the part is not a strut, "
                "so it has no junction drag term"
            )
            continue
        end = 0.0 if record.end == 0 else 1.0  # the junction end of the strut
        shape = mesh.shape_of(part)  # the shape that the mesh read (`Shape.sampled`)
        station = shape.station(end)
        ratio = shape.airfoil(end).thickness_ratio
        point = station.le_m + 0.5 * station.chord_m * station.chord
        coefficient = junction_coefficient(ratio)
        if ratio < THIN_STRUT:
            notes.append(
                f"junction of {record.part} on {record.other}: t/c {ratio:.4f} is below "
                f"{THIN_STRUT}, so the junction drag term is zero"
            )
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
) -> AppendageLoads:
    """The wrenches of the items for the body velocity `nu` (6,) and the joint `angles`.

    `solve` gives the transition setting and the viscosity. A point with
    `|V| = 0` gives no force. `poses`: the motion of the frames at `angles`
    (`advance.StepTable.poses`), or None to compute it with `frames`.
    """
    nu = np.asarray(nu, dtype=np.float64)
    line = friction_tripped if solve.transition == "tripped" else friction_free
    motions: dict[Frame, tuple[_Array, _Array]] = {}
    junction = np.zeros((len(items.junctions), 6))
    for row, item in enumerate(items.junctions):
        point = _moved(frames, item.frame, angles, item.point_m, motions, poses)
        onset = onset_of_body(nu, point)
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        drag = 0.5 * density_kgm3 * speed**2 * item.thickness_m**2 * item.coefficient
        junction[row] = _wrench(point, onset, drag, speed)
    pod = np.zeros((len(items.pods), 6))
    for row, item in enumerate(items.pods):
        point = _moved(frames, item.frame, angles, item.point_m, motions, poses)
        onset = onset_of_body(nu, point)
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        re = speed * item.length_m / solve.viscosity_m2s
        drag = 0.5 * density_kgm3 * speed**2 * item.wetted_m2 * line(re) * item.factor
        pod[row] = _wrench(point, onset, drag, speed)
    return AppendageLoads(junction, pod, junction.sum(axis=0) + pod.sum(axis=0))
