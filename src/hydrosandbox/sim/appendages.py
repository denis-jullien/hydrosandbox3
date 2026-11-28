"""The junction drag and the pod drag of a craft, as host functions (design 19.36).

`appendages` makes the items of a craft: one for each junction of a strut and one for each pod.
`appendage_loads` gives their wrenches for a body velocity and joint angles. The captive and
prescribed results and the trim use them (design 19.36).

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

from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.frames import FrameTree
from hydrosandbox.definition.parts import Pod, Strut
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.stations import station_frames
from hydrosandbox.sim.config import Viscous
from hydrosandbox.solver.layout import Layout
from hydrosandbox.solver.reference.step import onset_of_body

THIN_STRUT = 0.054
"""Below this `t/c` the junction formula is negative (design 19.36)."""

_Array = NDArray[np.float64]


def friction_tripped(re: float) -> float:
    """The ITTC 57 line, `0.075 / (log10 Re - 2)^2` (`walree1999` section 2.7)."""
    return 0.075 / (float(np.log10(re)) - 2.0) ** 2


def friction_free(re: float) -> float:
    """The Prandtl-Schlichting transition line, `0.074 / Re^0.2 - 1700 / Re` (`walree1999`
    section 2.7)."""
    return 0.074 / re**0.2 - 1700.0 / re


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
    """One pod. `point_m` (3,) is its centre of volume, body axes at zero joint angles."""

    pod: Pod
    point_m: _Array
    frame: Frame
    wetted_m2: float
    length_m: float
    diameter_m: float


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


def appendages(vessel: Vessel, mesh: Mesh, lay: Layout) -> Appendages:
    """The items of `vessel`: a junction item for each `Junction` of `mesh` whose part is a strut,
    a pod item for each pod. A junction on a foil and a strut with `t/c` below 0.054 give a note
    (module docstring)."""
    junctions: list[JunctionItem] = []
    notes: list[str] = []
    for record in mesh.junctions:
        part = vessel.part(record.part)
        if not isinstance(part, Strut):
            notes.append(
                f"junction of {record.part} on {record.other}: the part is not a strut, "
                "so it has no junction drag term"
            )
            continue
        k = 0 if record.end == 0 else len(part.sections) - 1
        section = part.sections[k]
        ratio = section.airfoil.thickness_ratio
        frames = station_frames(part)
        point = frames.edge[k] + 0.5 * section.chord_m * frames.c()[k]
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
                frame=part.frame,
                thickness_m=ratio * section.chord_m,
                t_over_c=ratio,
                coefficient=coefficient,
            )
        )
    pods: list[PodItem] = []
    for name in vessel.part_names():
        pod = vessel.part(name)
        if not isinstance(pod, Pod):
            continue
        stations = pod.stations
        pods.append(
            PodItem(
                pod=pod,
                point_m=mesh.lofts[pod.name].centroid_m(),
                frame=pod.frame,
                wetted_m2=_wetted_m2(stations),
                length_m=stations[-1][0] - stations[0][0],
                diameter_m=2.0 * max(radius for _, radius in stations),
            )
        )
    return Appendages(tuple(junctions), tuple(pods), tuple(notes))


def _moved(
    frames: FrameTree, frame: Frame, angles: dict[Signal, float], point: _Array,
    motions: dict[Frame, tuple[_Array, _Array]],
) -> _Array:
    """`point` moved by the motion of `frame` at `angles`. `motions` keeps the motion of each
    frame for one call of `appendage_loads` (the items of one frame share it)."""
    if frame == BODY:
        return point
    if frame not in motions:
        motions[frame] = frames.motion_arrays(frame, angles)
    rotation, position = motions[frame]
    return rotation @ point + position


def _wrench(point: _Array, onset: _Array, drag: float, speed: float) -> _Array:
    force = drag * onset / speed
    return np.concatenate((force, np.cross(point, force)))


def appendage_loads(
    items: Appendages,
    frames: FrameTree,
    nu: _Array,
    angles: dict[Signal, float],
    viscous: Viscous,
    density_kgm3: float,
) -> AppendageLoads:
    """The wrenches of the items for the body velocity `nu` (6,) and the joint `angles`.

    `viscous` gives the transition setting and the viscosity. A point with `|V| = 0` gives no
    force.
    """
    nu = np.asarray(nu, dtype=np.float64)
    line = friction_tripped if viscous.transition == "tripped" else friction_free
    motions: dict[Frame, tuple[_Array, _Array]] = {}
    junction = np.zeros((len(items.junctions), 6))
    for row, item in enumerate(items.junctions):
        point = _moved(frames, item.frame, angles, item.point_m, motions)
        onset = onset_of_body(nu, point)
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        drag = 0.5 * density_kgm3 * speed**2 * item.thickness_m**2 * item.coefficient
        junction[row] = _wrench(point, onset, drag, speed)
    pod = np.zeros((len(items.pods), 6))
    for row, item in enumerate(items.pods):
        point = _moved(frames, item.frame, angles, item.point_m, motions)
        onset = onset_of_body(nu, point)
        speed = float(np.linalg.norm(onset))
        if speed == 0.0:
            continue
        slender = item.diameter_m / item.length_m
        re = speed * item.length_m / viscous.viscosity_m2s
        factor = 1.0 + 1.5 * slender**1.5 + 7.0 * slender**3
        drag = 0.5 * density_kgm3 * speed**2 * item.wetted_m2 * line(re) * factor
        pod[row] = _wrench(point, onset, drag, speed)
    return AppendageLoads(junction, pod, junction.sum(axis=0) + pod.sum(axis=0))
