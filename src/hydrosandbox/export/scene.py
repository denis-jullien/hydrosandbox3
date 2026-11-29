"""The picture and the motion of a vessel as arrays, for display.

These arrays are for display only. No physics is here: nothing in this module changes what the
simulator computes. Each number comes from the core: the loft and the lattice of `Mesh`, the
flat arrays of `hydrosandbox.solver.layout.layout`, the frame tree (`FrameTree.pose` and
`FrameTree.motion`) and the station rule (`hydrosandbox.mesh.stations.station_points`). A viewer
draws the arrays and applies the motion; it holds no rule of geometry.

- `scene(vessel, mesh)`: the picture at zero joint angles, body axes (+x forward, +y starboard,
  +z down), metres. One record for each part with a loft, each frame and each propeller, by its
  final name.
- `pose(vessel, mesh, angles)`: the motion for a set of servo angles. The rotation and the
  position of each frame are `FrameTree.motion`: the viewer applies them to the things of that
  frame. A flap does not move a panel in the simulator: the simulator turns the normals of the
  rings behind the hinge in its boundary condition and does not move their corners
  (`hydrosandbox.solver.layout`). For display, `pose` also gives those rings turned about the
  hinge line of the layout.
- `display_plan(vessel)`: the mesh plan of a craft with no `mesh` key (the values of the
  reference boat).

The records are frozen. Their arrays are read-only and their mappings are read-only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.frames import Joint
from hydrosandbox.definition.parts import Foil, LiftingPart, Pod, Propeller, Servo, Strut
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import InvalidDefinition, UnknownKeys, nearest
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.mesh.stations import CHORD_POINTS, station_points
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.units import angle_rad

__all__ = [
    "DISPLAY_DT_S",
    "DISPLAY_REFERENCE_SPEED_MS",
    "DISPLAY_SPEED_RANGE_MS",
    "FlapPose",
    "FlapScene",
    "FrameScene",
    "PartScene",
    "Poses",
    "PropellerScene",
    "Scene",
    "display_plan",
    "pose",
    "scene",
]

DISPLAY_DT_S = 0.005
DISPLAY_REFERENCE_SPEED_MS = 6.0
DISPLAY_SPEED_RANGE_MS = (4.0, 10.0)
"""The values of `display_plan`: those of the reference boat (`hs new-reference`)."""

_NO_FACES = (range(0), range(0))
_IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _read_only(values: object, dtype: type = np.float64) -> NDArray[Any]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


# Records


@dataclass(frozen=True, eq=False)
class FlapScene:
    """A flap of a foil, body axes at zero joint angles.

    - `signal`: the name of its angle signal (the angle of its servo), as `flap_port.angle`.
    - `hinge_a`, `hinge_b` (3,): the two ends of the hinge line: the hinge nodes of the lattice
      at the two span ends of the strips of the flap. `hinge_a` is `Layout.hinge_point`.
    - `eta`: `(eta_from, eta_to)` of the flap, fractions of the span length.
    - `rings` (r,): the indices of the lattice rings behind the hinge, in
      `PartScene.lattice_corners`.
    """

    signal: str
    hinge_a: NDArray[np.float64]
    hinge_b: NDArray[np.float64]
    eta: tuple[float, float]
    rings: NDArray[np.int64]


@dataclass(frozen=True, eq=False)
class PartScene:
    """A foil, a strut or a pod, body axes at zero joint angles.

    - `name`, `kind` (`"foil"`, `"strut"` or `"pod"`), `frame`: the name of the frame that
      moves the part.
    - `loft_points` (n, 3), `loft_quads` (m, 4), `loft_tris` (k, 3): the arrays of
      `Mesh.lofts[name]` as they are (`hydrosandbox.mesh.loft`).
    - `loft_station` (n,): the loop of each point (`Loft.loops`): the span station of a lifting
      part, from 0 at the first section; the ring of a pod. The nose point of a pod has the
      first ring and its tail point the last ring.
    - `loft_around` (n,): the place of each point on its loop, from 0 to 1. A lifting part: 0
      at the upper trailing edge, 0.5 at the leading edge, 1 at the lower trailing edge (a
      closed trailing edge has one point, at 0); the steps follow the point order of the loop.
      A pod: `i / around` for point `i` of a ring, 0 for the nose and the tail point.
    - `end_faces`: the ranges of the triangles of `loft_tris` that close the first and the
      last end of a foil or a strut. `end_quads`: the ranges of the quads of `loft_quads` that
      close them. An end face is flat: it has the triangles next to the leading edge (and to a
      closed trailing edge) and quads between them. A pod has empty ranges: its nose and tail
      triangles are part of its surface.
    - `lattice_corners` (rings, 4, 3): the corners of the lattice rings of the part
      (`Layout.corners`, corner order of `hydrosandbox.solver.layout`); None for a pod.
    - `outlines`: one closed outline for each span station of a lifting part, the loop of loft
      points of that station (the last point joins the first); `()` for a pod.
    - `flaps`: the flaps of a foil, in the order of `Foil.flaps`.
    """

    name: str
    kind: str
    frame: str
    loft_points: NDArray[np.float64]
    loft_quads: NDArray[np.int64]
    loft_tris: NDArray[np.int64]
    loft_station: NDArray[np.int64]
    loft_around: NDArray[np.float64]
    end_faces: tuple[range, range]
    end_quads: tuple[range, range]
    lattice_corners: NDArray[np.float64] | None
    outlines: tuple[NDArray[np.float64], ...]
    flaps: tuple[FlapScene, ...]


@dataclass(frozen=True, eq=False)
class FrameScene:
    """A frame of the vessel, body axes at zero joint angles.

    - `parent`: None for `body`. `kind`: the kind of its joint, `"fixed"` or `"revolute"`
      (`Joint.kind`); None for `body`, which has no joint.
    - `pivot` (3,): the origin of the frame (`FrameTree.pose(frame).position_m`).
    - `axis` (3,): the unit axis of a revolute joint; None for the other frames. A positive
      angle turns the frame by the right-hand rule about it.
    - `limits_rad`: the limits of the servo that drives the joint; None with no servo.
    - `signal`: the name of the angle signal of the joint, as `yaw.angle`; None with none.
    """

    name: str
    parent: str | None
    kind: str | None
    pivot: NDArray[np.float64]
    axis: NDArray[np.float64] | None
    limits_rad: tuple[float, float] | None
    signal: str | None


@dataclass(frozen=True, eq=False)
class PropellerScene:
    """A propeller as a disc, body axes at zero joint angles: the centre of the disc, the unit
    thrust direction, the diameter and the frame that moves it."""

    name: str
    centre_m: NDArray[np.float64]
    axis: NDArray[np.float64]
    diameter_m: float
    frame: str


@dataclass(frozen=True, eq=False)
class Scene:
    """The picture of a vessel at zero joint angles, for display (`scene`).

    - `parts`: the foils, struts and pods, in the field order of the vessel.
    - `frames`: all frames, `body` first, parents before children.
    - `points`: `"<part>.first.le"`, `.te`, `.qc` and the same with `last`, for each foil and
      strut: on the chord line of the first and the last section of the part
      (`station_points`). For a part that is not a symmetric foil of a craft file these are the
      points of the formula `<part>.first.le`; on a symmetric foil the formula names the rows as
      written (the centre section first), and this record names the sections of the part (the
      port tip first).
    - `propellers`: a disc for each propeller.
    - `plan_is_display`: True when the mesh uses the display plan (`display_plan`), not the
      plan of the craft.
    """

    parts: tuple[PartScene, ...]
    frames: tuple[FrameScene, ...]
    points: Mapping[str, NDArray[np.float64]]
    propellers: tuple[PropellerScene, ...]
    plan_is_display: bool


@dataclass(frozen=True, eq=False)
class FlapPose:
    """The rings behind the hinge of a flap, turned about the hinge line by the flap angle, for
    display. In the frame of the part at zero joint angles: the viewer applies the motion of
    the frame of the part to them, as to the other things of that frame.

    - `corners` (r, 4, 3): the corners of the rings of `FlapScene.rings`, turned.
    - `normals` (r, 3): the normals of the same rings, turned.

    The simulator turns the normals of these rings in its boundary condition and does not move
    their corners; the turned corners are for display.
    """

    corners: NDArray[np.float64]
    normals: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class Poses:
    """The motion of a vessel for a set of servo angles, for display (`pose`).

    - `frames`: for each frame by name, the rotation (3, 3) and the position (3,) of
      `FrameTree.motion(frame, angles)`: it moves a point of a thing of that frame from its
      place at zero joint angles to its place at the angles, body axes.
    - `flaps`: for each flap, by `"<part>.flaps[<k>]"` (`k` in the order of `Foil.flaps`), its
      turned rings (`FlapPose`).
    - `outside`: the angle signals whose value is outside the limits of their servo, in the
      order of the servos of the vessel. The motion shows them all the same.
    """

    frames: Mapping[str, tuple[NDArray[np.float64], NDArray[np.float64]]]
    flaps: Mapping[str, FlapPose]
    outside: tuple[str, ...]


# The picture


def display_plan(vessel: Vessel[Any]) -> MeshPlan:
    """The mesh plan of a craft with no `mesh` key, for display: `MeshPlan.for_vessel` with the
    values of the reference boat, step 5 ms, reference speed 6 m/s, speed range 4 to 10 m/s."""
    return MeshPlan.for_vessel(
        vessel,
        dt_s=DISPLAY_DT_S,
        reference_speed_ms=DISPLAY_REFERENCE_SPEED_MS,
        speed_range_ms=DISPLAY_SPEED_RANGE_MS,
    )


def scene(vessel: Vessel[Any], mesh: Mesh, *, plan_is_display: bool = False) -> Scene:
    """The picture of `vessel` at zero joint angles, from `mesh`, for display (`Scene`).

    `mesh` can be a mesh that fails a gate (`mesh_unchecked`): the picture shows it as it is.
    A mesh made for another vessel is refused. `plan_is_display` says that the mesh uses
    `display_plan`.
    """
    _same_vessel("scene", vessel, mesh, caller_site())
    lay = layout(vessel, mesh)
    parts: list[PartScene] = []
    for part in vessel.parts:
        if isinstance(part, Foil | Strut):
            parts.append(_lifting(part, mesh, lay))
        elif isinstance(part, Pod):
            parts.append(_pod(part, mesh.loft_of(part)))
    points: dict[str, NDArray[np.float64]] = {}
    for part in vessel.lifting_parts():
        for edge, fraction in CHORD_POINTS.items():
            stations = station_points(part, fraction)
            points[f"{part.name}.first.{edge}"] = _read_only(stations[0])
            points[f"{part.name}.last.{edge}"] = _read_only(stations[-1])
    order = [f"{p.name}.{w}.{e}" for p in vessel.lifting_parts() for w in ("first", "last")
             for e in CHORD_POINTS]
    return Scene(
        parts=tuple(parts),
        frames=_frames(vessel),
        points=MappingProxyType({key: points[key] for key in order}),
        propellers=tuple(
            _propeller(part) for part in vessel.parts if isinstance(part, Propeller)
        ),
        plan_is_display=plan_is_display,
    )


def _same_vessel(owner: str, vessel: Vessel[Any], mesh: Mesh, site: str) -> None:
    if mesh.vessel_id != vessel.id:
        raise refused(
            owner,
            f"the mesh was made for the vessel {mesh.vessel_id}, not for {vessel.name!r} "
            f"({vessel.id}); make the mesh of this vessel",
            site,
            field="mesh",
            mesh_vessel=mesh.vessel_id,
            vessel=vessel.id,
        )


def _lifting(part: LiftingPart, mesh: Mesh, lay: Layout) -> PartScene:
    loft = mesh.loft_of(part)
    station = np.repeat(np.arange(len(loft.loops) - 1), np.diff(loft.loops))
    # Place on the loop: point k of a loop of 2m (closed) or 2m + 1 (open) points is at k / 2m
    # (the loop order of `hydrosandbox.mesh.loft`: upper trailing edge, leading edge at k = m,
    # lower trailing edge).
    start = loft.loops[station]
    half = np.diff(loft.loops)[station] // 2
    around = (np.arange(len(loft.points)) - start) / (2 * half)
    last = len(loft.loops) - 2
    index = lay.part_names.index(part.name)
    rings = np.flatnonzero(lay.ring_part == index)
    first_ring = int(rings[0])
    lattice = mesh.of(part)
    flaps: list[FlapScene] = []
    for number, flap in enumerate(part.flaps if isinstance(part, Foil) else ()):
        behind = lattice.flap == number
        strips = np.flatnonzero(behind.any(axis=1))
        flaps.append(FlapScene(
            signal=str(flap.angle),
            hinge_a=_read_only(lattice.nodes[strips[0], lattice.hinge_index]),
            hinge_b=_read_only(lattice.nodes[strips[-1] + 1, lattice.hinge_index]),
            eta=(flap.eta_from, flap.eta_to),
            rings=_read_only(np.flatnonzero(behind.reshape(-1)), np.int64),
        ))
    return PartScene(
        name=part.name,
        kind="foil" if isinstance(part, Foil) else "strut",
        frame=str(part.frame),
        loft_points=loft.points,
        loft_quads=loft.quads,
        loft_tris=loft.tris,
        loft_station=_read_only(station, np.int64),
        loft_around=_read_only(around),
        end_faces=(_on(station, loft.tris, 0), _on(station, loft.tris, last)),
        end_quads=(_on(station, loft.quads, 0), _on(station, loft.quads, last)),
        lattice_corners=lay.corners[first_ring:first_ring + len(rings)],
        outlines=tuple(
            loft.points[loft.loops[j]:loft.loops[j + 1]] for j in range(len(loft.loops) - 1)
        ),
        flaps=tuple(flaps),
    )


def _on(station: NDArray[np.int64], faces: NDArray[np.int64], end: int) -> range:
    """The range of the faces with all their points on the end station `end`. The loft makes
    the faces of each end after the faces between two stations, one end after the other
    (`hydrosandbox.mesh.loft`), so the range holds them all."""
    found = np.flatnonzero(np.all(station[faces] == end, axis=1))
    if found.size == 0:
        return range(0)
    return range(int(found[0]), int(found[-1]) + 1)


def _pod(part: Pod, loft: Loft) -> PartScene:
    rings = len(loft.loops) - 1
    count = int(loft.loops[-1])
    size = np.diff(loft.loops)
    station = np.repeat(np.arange(rings), size)
    around = (np.arange(count) - loft.loops[station]) / size[station]
    ends = len(loft.points) - count  # the nose point, then the tail point
    return PartScene(
        name=part.name,
        kind="pod",
        frame=str(part.frame),
        loft_points=loft.points,
        loft_quads=loft.quads,
        loft_tris=loft.tris,
        loft_station=_read_only(
            np.concatenate((station, [0, max(rings - 1, 0)][:ends])), np.int64
        ),
        loft_around=_read_only(np.concatenate((around, np.zeros(ends)))),
        end_faces=_NO_FACES,
        end_quads=_NO_FACES,
        lattice_corners=None,
        outlines=(),
        flaps=(),
    )


def _frames(vessel: Vessel[Any]) -> tuple[FrameScene, ...]:
    tree = vessel.frames
    found: list[FrameScene] = []
    for frame in tree.frames():
        joint = tree.joint(frame)
        rest = tree.pose(frame)
        if joint is None:
            found.append(FrameScene(frame.name, None, None, rest.position_m, None, None, None))
            continue
        axis = None
        if joint.axis is not None:
            # The joint axis is in the parent axes: turned to body axes at zero joint angles.
            axis = _read_only(tree.pose(joint.parent).rotation @ np.array(joint.axis))
        servo = _servo(vessel, joint.angle)
        found.append(FrameScene(
            name=frame.name,
            parent=joint.parent.name,
            kind=joint.kind,
            pivot=rest.position_m,
            axis=axis,
            limits_rad=None if servo is None else servo.limits_rad,
            signal=None if joint.angle is None else str(joint.angle),
        ))
    return tuple(found)


def _servo(vessel: Vessel[Any], signal: Signal | None) -> Servo | None:
    if signal is None:
        return None
    part = vessel.part(signal.part)
    return part if isinstance(part, Servo) else None


def _propeller(part: Propeller) -> PropellerScene:
    axis = np.array(part.axis, dtype=np.float64)
    return PropellerScene(
        name=part.name,
        centre_m=_read_only(part.position_m),
        axis=_read_only(axis / np.linalg.norm(axis)),
        diameter_m=part.diameter_m,
        frame=str(part.frame),
    )


# The motion


def pose(vessel: Vessel[Any], mesh: Mesh, angles: Mapping[str, float]) -> Poses:
    """The motion of `vessel` for the servo angles `angles`, for display (`Poses`).

    `angles` maps the name of an angle signal (the angle of a servo, as `yaw.angle`) to its
    value in rad. A flap moves through the angle of its servo. A signal that is not given is 0.
    A name that is not the angle of a servo of the vessel raises `UnknownKeys` with the nearest
    name. A value outside the limits of its servo is used, and `Poses.outside` names it. The
    rules of `FrameTree.pose` apply to each value (a real number; `LooksLikeDegrees` above 1.6
    rad).

    The rotation and the position of each frame are `FrameTree.motion(frame, angles)`. For each
    flap, the rings behind the hinge are turned about the hinge line of the layout
    (`Layout.hinge_point`, `Layout.hinge_axis`) by the flap angle, with the rotation of a
    revolute joint on that line (`Joint.pose`). The simulator turns the normals of the rings
    behind a hinge in the boundary condition and does not move their corners; the turned
    corners are for display.

    Give the vessel and the mesh that `scene` took: `pose` does not compare the identity of the
    vessel with the mesh, as `scene` does (that costs 50 ms for the MiniPOC, and `pose` runs at
    each move of a slider).
    """
    site = caller_site()
    servos = [part for part in vessel.parts if isinstance(part, Servo)]
    by_name = {str(servo.angle): servo for servo in servos}
    for name, value in angles.items():
        if name not in by_name:
            near = nearest(str(name), by_name)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(
                f"pose of vessel {vessel.name!r}: {name} is not the angle of a servo{hint}",
                data={"unknown": [str(name)], "nearest": near, "known": list(by_name),
                      "site": site},
            )
        if not is_real(value):
            raise InvalidDefinition(
                f"pose of vessel {vessel.name!r}: the angle of {name} is {value!r} "
                f"({type(value).__name__}), give a real number in rad",
                data={"signal": name, "type": type(value).__name__, "site": site},
            )
        angle_rad(float(value), name)
    values = {servo.angle: float(angles.get(str(servo.angle), 0.0)) for servo in servos}
    outside = tuple(
        str(servo.angle) for servo in servos
        if not servo.limits_rad[0] <= values[servo.angle] <= servo.limits_rad[1]
    )
    tree = vessel.frames
    joints = {signal: values[signal] for signal in tree.joint_signals()}
    frames: dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
    for frame in tree.frames():
        moved = tree.motion(frame, joints)
        frames[frame.name] = (moved.rotation, moved.position_m)

    lay = layout(vessel, mesh)
    flaps: dict[str, FlapPose] = {}
    number = 0
    for part in vessel.lifting_parts():
        for k, flap in enumerate(part.flaps if isinstance(part, Foil) else ()):
            rings = np.flatnonzero(lay.ring_flap == number)
            hinge = lay.hinge_point[number]
            turn = Joint(Frame("hinge"), BODY, _vec(hinge), _IDENTITY,
                         _vec(lay.hinge_axis[number]), flap.angle, site).pose(values[flap.angle])
            flaps[f"{part.name}.flaps[{k}]"] = FlapPose(
                corners=_read_only(turn.apply((lay.corners[rings] - hinge).reshape(-1, 3))
                                   .reshape(-1, 4, 3)),
                normals=_read_only(lay.normals[rings] @ turn.rotation.T),
            )
            number += 1
    return Poses(
        frames=MappingProxyType(frames),
        flaps=MappingProxyType(flaps),
        outside=outside,
    )


def _vec(values: NDArray[np.float64]) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))
