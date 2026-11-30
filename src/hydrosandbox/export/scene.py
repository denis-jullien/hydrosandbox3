"""The picture and the motion of a vessel as arrays, for display.

These arrays are for display only. No physics is here: nothing in this module changes what the
simulator computes. Each number comes from the core: the loft and the lattice of `Mesh`, the
flat arrays of `hydrosandbox.solver.layout.layout` and the frame tree (`FrameTree.pose` and
`FrameTree.motion`). A viewer draws the arrays and applies the motion; it holds no rule of
geometry.

- `scene(vessel, mesh)`: the picture at zero joint angles, body axes (+x forward, +y starboard,
  +z down), metres. One record for each part with a loft, each frame, each propeller, each point
  mass and each height radar, by its final name, and one record for the rigid body.
- `pose(scene, angles)`: the motion for a set of servo angles. The rotation `R` and the
  position `p` of each frame are `FrameTree.motion`: a point `x0` (3,) of a thing of that frame,
  in body axes at zero joint angles, moves to `x = R @ x0 + p`; rows of points `P0` (n, 3) move
  to `P0 @ R.T + p`. A flap does not move a panel in the simulator: the simulator turns the
  normals of the rings behind the hinge in its boundary condition and does not move their
  corners (`hydrosandbox.solver.layout`). For display, `pose` also gives those rings turned
  about the hinge line of the layout.
- `mass_totals(scene, angles)`: the totals of the mass of the vessel of `scene`
  (`hydrosandbox.sim.body.totals_of` of the mass matrix of the simulator).
- `piece_scene(scene, craft, use)`: the picture of one piece of a craft as its file writes it
  (`PieceScene`): the things of the copy as written, moved by minus the offset of the piece,
  under their written names. No physics: a translation and a rename.
- `display_plan(vessel)`: the mesh plan of a craft with no `mesh` key (the values of the
  reference boat).

A point of a part by the name of a formula (`rudder.first.le`) is not here: on a symmetric foil
and on the reflected copy of a mirrored piece, the rows that the name follows are known only to
the craft loader (`hs.craft.points`).

The records are frozen. Their arrays are read-only and their mappings are read-only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import is_real, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.frames import Joint
from hydrosandbox.definition.parts import (
    Foil,
    HeightRadar,
    LiftingPart,
    Pod,
    Propeller,
    Servo,
    Strut,
)
from hydrosandbox.definition.vessel import Vessel
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys, nearest
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.mesh.plan import MeshPlan
from hydrosandbox.sim.body import MassTotals, mass_matrix, totals_of
from hydrosandbox.sim.statics import point_masses
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.units import angle_rad

__all__ = [
    "DISPLAY_DT_S",
    "DISPLAY_REFERENCE_SPEED_MS",
    "DISPLAY_SPEED_RANGE_MS",
    "BodyScene",
    "FlapPose",
    "FlapScene",
    "FrameScene",
    "PartScene",
    "PieceScene",
    "PointMassScene",
    "Poses",
    "PropellerScene",
    "RadarScene",
    "Scene",
    "display_plan",
    "mass_totals",
    "piece_scene",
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
    - `trailing_edge` (s + 1, 3): the lattice nodes on the trailing edge at the span ends of the
      `s` strips of the flap (`LatticeMesh.nodes[:, -1]`, chord fraction 1).

    After a motion the hinge moves with the frame of its part, as the other points of the part.
    """

    signal: str
    hinge_a: NDArray[np.float64]
    hinge_b: NDArray[np.float64]
    eta: tuple[float, float]
    rings: NDArray[np.int64]
    trailing_edge: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class PartScene:
    """A foil, a strut or a pod, body axes at zero joint angles.

    - `name`, `kind` (`"foil"`, `"strut"` or `"pod"`), `frame`: the name of the frame that
      moves the part.
    - `loft_points` (n, 3), `loft_quads` (m, 4), `loft_tris` (k, 3): the arrays of
      `Mesh.lofts[name]` as they are (`hydrosandbox.mesh.loft`).
    - `loft_station` (n,): the loop of each point (`Loft.places`): the span station of a lifting
      part, from 0 at the first section; the ring of a pod. The nose point of a pod has the
      first ring and its tail point the last ring.
    - `loft_around` (n,): the place of each point on its loop (`Loft.places`): the fraction of
      the point index around the loop, not a chord fraction. A lifting part: 0 at the upper
      trailing edge, 0.5 at the leading edge, 1 at the lower trailing edge of an open trailing
      edge; the upper side comes first. A pod: `i / around` for point `i` of a ring, 0 for the
      nose and the tail point.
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

    After a motion, with `rotation, position = Poses.frames[frame]`, the points of the part
    (`loft_points`, `lattice_corners`, `outlines`, the hinge ends) move to
    `points @ rotation.T + position`.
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

    After a motion, move the pivot and the axis with the pose of the PARENT frame: with
    `rotation, position = Poses.frames[parent]`, the pivot is at `rotation @ pivot + position`
    and the axis is `rotation @ axis`. (The joint turns the frame about its own pivot and axis,
    so the pose of the frame itself gives the same pivot and axis.)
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
    thrust direction, the diameter and the frame that moves it. `signal` is the name of its shaft
    speed signal, as `shaft_port.speed`. After a motion the centre moves to
    `rotation @ centre_m + position` and the axis to `rotation @ axis`, with the pose of the
    frame."""

    name: str
    centre_m: NDArray[np.float64]
    axis: NDArray[np.float64]
    diameter_m: float
    frame: str
    signal: str


@dataclass(frozen=True, eq=False)
class BodyScene:
    """The rigid body, body axes (`hs.RigidBody`): its mass, its centre of gravity `cg_m` (3,)
    and its inertia about that centre `inertia_cg_kgm2` (3, 3)."""

    mass_kg: float
    cg_m: NDArray[np.float64]
    inertia_cg_kgm2: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class PointMassScene:
    """A point mass, body axes at zero joint angles (`hs.PointMass`): its mass, its place
    `position_m` (3,) and the frame that moves it. After a motion the place moves to
    `rotation @ position_m + position`, with the pose of the frame."""

    name: str
    mass_kg: float
    position_m: NDArray[np.float64]
    frame: str


@dataclass(frozen=True, eq=False)
class RadarScene:
    """A height radar, body axes at zero joint angles (`hs.HeightRadar`): its place
    `position_m` (3,), the unit beam direction `boresight` (3,) and the frame that moves it.
    After a motion the place moves to `rotation @ position_m + position` and the beam direction
    to `rotation @ boresight`, with the pose of the frame."""

    name: str
    position_m: NDArray[np.float64]
    boresight: NDArray[np.float64]
    frame: str


@dataclass(frozen=True, eq=False)
class Scene:
    """The picture of a vessel at zero joint angles, for display (`scene`).

    - `parts`: the foils, struts and pods, in the field order of the vessel.
    - `frames`: all frames, `body` first, parents before children.
    - `propellers`: a disc for each propeller, in the field order of the vessel.
    - `body`: the rigid body.
    - `point_masses`, `radars`: each point mass and each height radar, in the field order of
      the vessel.
    - `plan_is_display`: True when the mesh uses the display plan (`display_plan`), not the
      plan of the craft.

    `vessel` and `layout` are what `pose` reads: the vessel and the layout of its mesh, which
    `scene` made from a mesh of that vessel. They are not part of the picture.
    """

    parts: tuple[PartScene, ...]
    frames: tuple[FrameScene, ...]
    propellers: tuple[PropellerScene, ...]
    body: BodyScene
    point_masses: tuple[PointMassScene, ...]
    radars: tuple[RadarScene, ...]
    plan_is_display: bool
    vessel: Vessel[Any] = field(repr=False, compare=False)
    layout: Layout = field(repr=False, compare=False)


@dataclass(frozen=True, eq=False)
class PieceScene:
    """The picture of one piece of a craft, as its file writes it, at zero joint angles
    (`piece_scene`): the copy as written, in the axes of the piece (parallel to body axes, from
    the origin of the piece), under the written names.

    - `use`: the name of the `use` entry of the piece. `offset_m`: the origin of the piece in
      body axes (`hs.craft.Placement.offset_m`).
    - `frame`: the final name of the frame that carries the copy as written in the craft
      (`hs.craft.Placement.frame`). In the piece scene its place is the root frame `body`.
    - `parts`, `frames`, `point_masses`, `radars`, `propellers`: the records of the scene of the
      craft for the things of the piece, in the order of that scene. Each place is the place
      in body axes less `offset_m` (the points of the loft and of the lattice, the outlines,
      the ends of a hinge, a trailing edge, a pivot, a centre, a position); a direction (an
      axis, a boresight) and the indices do not change. Each name is the written name: the
      names of the things, the `frame` of a thing, the `parent` of a frame and the signals
      (`rake.angle`, not `rake_stbd.angle`). `frames` starts with `body` at the origin of the
      piece (no parent, no joint); a frame of the piece whose parent is the frame that carries
      the piece has the parent `body`. A servo or a shaft of the top file that a piece with no
      mirror names keeps its name in a signal.
    - `final`: for each written name of a frame and of a part of the piece, the final name of
      the copy as written (`rudder` -> `rudder_stbd`; with no mirror the name itself).
      Read-only.

    Not in it: the copy that is not the one as written (the `_port` copy); the things of the
    top file and of the other pieces; the rigid body of the craft and the totals of the mass
    (they belong to the craft, not to a piece); the vessel and the layout of a `Scene`, so
    `pose` and `mass_totals` do not take a piece scene (they would give the motion and the
    totals of the craft under final names).
    """

    use: str
    offset_m: tuple[float, float, float]
    frame: str
    parts: tuple[PartScene, ...]
    frames: tuple[FrameScene, ...]
    point_masses: tuple[PointMassScene, ...]
    radars: tuple[RadarScene, ...]
    propellers: tuple[PropellerScene, ...]
    final: Mapping[str, str] = field(repr=False)


class _Maker(Protocol):
    """The key that makes a final name (`hs.craft.Made`), as `piece_scene` reads it."""

    @property
    def kind(self) -> str: ...
    @property
    def key(self) -> tuple[str | int, ...]: ...
    @property
    def piece(self) -> str | None: ...
    @property
    def copy(self) -> str | None: ...


class _Placing(Protocol):
    """The placement of a piece (`hs.craft.Placement`), as `piece_scene` reads it."""

    @property
    def offset_m(self) -> tuple[float, float, float]: ...
    @property
    def frame(self) -> str: ...


class _Craft(Protocol):
    """A built craft (`hs.craft.Craft`), as `piece_scene` reads it. `hydrosandbox.export` is
    below `hydrosandbox.craft` in the layers of the package: it does not import it."""

    @property
    def top(self) -> Path: ...
    @property
    def vessel(self) -> Vessel[Any]: ...
    @property
    def placements(self) -> Mapping[str, _Placing]: ...
    @property
    def names(self) -> Mapping[str, _Maker]: ...
    @property
    def frame_names(self) -> Mapping[str, _Maker]: ...


@dataclass(frozen=True, eq=False)
class FlapPose:
    """The rings behind the hinge of a flap and its trailing edge, turned about the hinge line
    by the flap angle, for display. In the frame of the part at zero joint angles: with
    `rotation, position = Poses.frames[frame of the part]`, the points move to
    `points @ rotation.T + position` and the normals to `normals @ rotation.T`, as the other
    things of that frame.

    - `corners` (r, 4, 3): the corners of the rings of `FlapScene.rings`, turned. The aft
      corners of the last ring row are a quarter of a ring chord behind the trailing edge
      (`LatticeMesh.ring_nodes`), so they move more than the trailing edge.
    - `normals` (r, 3): the normals of the same rings, turned.
    - `trailing_edge` (s + 1, 3): the nodes of `FlapScene.trailing_edge`, turned.

    The simulator turns the normals of these rings in its boundary condition and does not move
    their corners; the turned corners are for display.
    """

    corners: NDArray[np.float64]
    normals: NDArray[np.float64]
    trailing_edge: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class Poses:
    """The motion of a vessel for a set of servo angles, for display (`pose`).

    - `frames`: for each frame by name, the rotation `R` (3, 3) and the position `p` (3,) of
      `FrameTree.motion(frame, angles)`. A point `x0` (3,) of a thing of that frame, in body
      axes at zero joint angles, moves to `x = R @ x0 + p`; rows of points `P0` (n, 3) move to
      `P0 @ R.T + p`. A direction `d0` turns to `R @ d0`.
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
    A mesh made for another vessel is refused (the identity of the vessel is compared one time,
    here). `plan_is_display` says that the mesh uses `display_plan`.
    """
    site = caller_site()
    if mesh.vessel_id != vessel.id:
        raise refused(
            "scene",
            f"the mesh was made for the vessel {mesh.vessel_id}, not for {vessel.name!r} "
            f"({vessel.id}); make the mesh of this vessel",
            site,
            field="mesh",
            mesh_vessel=mesh.vessel_id,
            vessel=vessel.id,
        )
    lay = layout(vessel, mesh)
    parts: list[PartScene] = []
    for part in vessel.parts:
        if isinstance(part, Foil | Strut):
            parts.append(_lifting(part, mesh, lay))
        elif isinstance(part, Pod):
            parts.append(_pod(part, mesh.loft_of(part)))
    rigid = vessel.rigid_body()
    return Scene(
        parts=tuple(parts),
        frames=_frames(vessel),
        propellers=tuple(
            _propeller(part) for part in vessel.parts if isinstance(part, Propeller)
        ),
        body=BodyScene(
            mass_kg=rigid.mass_kg,
            cg_m=_read_only(rigid.cg_m),
            inertia_cg_kgm2=_read_only(rigid.inertia_cg_kgm2),
        ),
        point_masses=tuple(
            PointMassScene(load.name, load.value, _read_only(load.at_m), str(load.frame))
            for load in point_masses(vessel)
        ),
        radars=tuple(_radar(part) for part in vessel.parts if isinstance(part, HeightRadar)),
        plan_is_display=plan_is_display,
        vessel=vessel,
        layout=lay,
    )


def _lifting(part: LiftingPart, mesh: Mesh, lay: Layout) -> PartScene:
    loft = mesh.loft_of(part)
    station, around = loft.places()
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
            trailing_edge=_read_only(lattice.nodes[strips[0]:strips[-1] + 2, -1]),
        ))
    return PartScene(
        name=part.name,
        kind="foil" if isinstance(part, Foil) else "strut",
        frame=str(part.frame),
        loft_points=loft.points,
        loft_quads=loft.quads,
        loft_tris=loft.tris,
        loft_station=station,
        loft_around=around,
        end_faces=(_on(loft, station, loft.tris, 0), _on(loft, station, loft.tris, last)),
        end_quads=(_on(loft, station, loft.quads, 0), _on(loft, station, loft.quads, last)),
        lattice_corners=lay.corners[first_ring:first_ring + len(rings)],
        outlines=tuple(
            loft.points[loft.loops[j]:loft.loops[j + 1]] for j in range(len(loft.loops) - 1)
        ),
        flaps=tuple(flaps),
    )


def _on(loft: Loft, station: NDArray[np.int64], faces: NDArray[np.int64], end: int) -> range:
    """The range of the faces with all their points on the end station `end`. The loft makes
    the faces of each end after the faces between two stations, one end after the other
    (`hydrosandbox.mesh.loft`), so the faces of one end are together: else raise
    `InvalidGeometry`."""
    found = np.flatnonzero(np.all(station[faces] == end, axis=1))
    if found.size == 0:
        return range(0)
    if found.size != found[-1] - found[0] + 1:
        raise InvalidGeometry(
            f"the loft of {loft.part}: the faces of the end at station {end} are not together "
            "in its face array, so they are not one range",
            data={"part": loft.part, "station": end},
        )
    return range(int(found[0]), int(found[-1]) + 1)


def _pod(part: Pod, loft: Loft) -> PartScene:
    station, around = loft.places()
    return PartScene(
        name=part.name,
        kind="pod",
        frame=str(part.frame),
        loft_points=loft.points,
        loft_quads=loft.quads,
        loft_tris=loft.tris,
        loft_station=station,
        loft_around=around,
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
        signal=str(part.shaft_speed),
    )


def _radar(part: HeightRadar) -> RadarScene:
    boresight = np.array(part.boresight, dtype=np.float64)
    return RadarScene(
        name=part.name,
        position_m=_read_only(part.position_m),
        boresight=_read_only(boresight / np.linalg.norm(boresight)),
        frame=str(part.frame),
    )


# The picture of a piece


def piece_scene(scene: Scene, craft: _Craft, use: str) -> PieceScene:
    """The picture of the piece of the `use` entry `use` of `craft`, from `scene`: the scene
    that `scene` gave for the vessel of `craft` (`PieceScene`). No build and no mesh: each
    number is a number of `scene`, moved by minus the offset of the piece, and each name is a
    written name. A thing is of the piece when the key that makes it (`Craft.names`,
    `Craft.frame_names`) is of this piece and of the copy as written (`stbd`, or the one copy).

    A name that is not a `use` entry of `craft` raises `InvalidDefinition` with the nearest
    name and the names of the pieces. A scene of another vessel is refused
    (`InvalidDefinition`).
    """
    site = caller_site()
    pieces = list(craft.placements)
    if use not in craft.placements:
        near = nearest(use, pieces)
        raise InvalidDefinition(
            f"the craft {craft.top.name} has no piece {use!r}"
            + (f"; did you mean {near!r}?" if near else "")
            + (f" Its pieces are {', '.join(pieces)}." if pieces else ": it has no piece. A "
               "piece is a file that the top file places under `use`."),
            data={"use": use, "nearest": near, "pieces": pieces, "site": site})
    if scene.vessel is not craft.vessel and scene.vessel.id != craft.vessel.id:
        raise refused(
            "piece_scene",
            f"the scene was made for the vessel {scene.vessel.id}, not for the vessel of the "
            f"craft {craft.top.name} ({craft.vessel.id}); make the scene of this craft",
            site,
            field="scene",
        )
    placing = craft.placements[use]
    offset = np.array(placing.offset_m, dtype=np.float64)

    def written(names: Mapping[str, _Maker]) -> dict[str, _Maker]:
        return {final: made for final, made in names.items()
                if made.piece == use and made.copy in (None, "stbd")}

    things, frames = written(craft.names), written(craft.frame_names)
    thing_names = {final: str(made.key[1]) for final, made in things.items()}
    frame_names = {placing.frame: "body",
                   **{final: str(made.key[1]) for final, made in frames.items()}}

    def moved(points: NDArray[np.float64]) -> NDArray[np.float64]:
        return _read_only(points - offset)

    def signal(name: str) -> str:
        part, _, quantity = name.rpartition(".")
        return f"{thing_names.get(part, part)}.{quantity}"

    parts = tuple(
        replace(
            part,
            name=thing_names[part.name],
            frame=frame_names[part.frame],
            loft_points=moved(part.loft_points),
            lattice_corners=None if part.lattice_corners is None else moved(
                part.lattice_corners),
            outlines=tuple(moved(outline) for outline in part.outlines),
            flaps=tuple(
                replace(flap, signal=signal(flap.signal), hinge_a=moved(flap.hinge_a),
                        hinge_b=moved(flap.hinge_b), trailing_edge=moved(flap.trailing_edge))
                for flap in part.flaps),
        )
        for part in scene.parts if part.name in thing_names)
    root = FrameScene("body", None, None, _read_only((0.0, 0.0, 0.0)), None, None, None)
    piece_frames = tuple(
        replace(frame, name=frame_names[frame.name],
                parent=None if frame.parent is None else frame_names[frame.parent],
                pivot=moved(frame.pivot),
                signal=None if frame.signal is None else signal(frame.signal))
        for frame in scene.frames if frame.name in frames)
    return PieceScene(
        use=use,
        offset_m=placing.offset_m,
        frame=placing.frame,
        parts=parts,
        frames=(root, *piece_frames),
        point_masses=tuple(
            replace(mass, name=thing_names[mass.name], frame=frame_names[mass.frame],
                    position_m=moved(mass.position_m))
            for mass in scene.point_masses if mass.name in thing_names),
        radars=tuple(
            replace(radar, name=thing_names[radar.name], frame=frame_names[radar.frame],
                    position_m=moved(radar.position_m))
            for radar in scene.radars if radar.name in thing_names),
        propellers=tuple(
            replace(propeller, name=thing_names[propeller.name],
                    frame=frame_names[propeller.frame], centre_m=moved(propeller.centre_m),
                    signal=signal(propeller.signal))
            for propeller in scene.propellers if propeller.name in thing_names),
        final=MappingProxyType({
            **{name: final for final, name in frame_names.items() if final in frames},
            **{thing_names[final]: final for final, made in things.items()
               if made.kind == "part"}}),
    )


# The motion


def pose(scene: Scene, angles: Mapping[str, float]) -> Poses:
    """The motion of the vessel of `scene` for the servo angles `angles`, for display (`Poses`).

    `angles` maps the name of an angle signal (the angle of a servo, as `yaw.angle`) to its
    value in rad. A flap moves through the angle of its servo. A signal that is not given is 0.
    A name that is not the angle of a servo of the vessel raises `UnknownKeys` with the nearest
    name. A value outside the limits of its servo is used, and `Poses.outside` names it. The
    rules of `FrameTree.pose` apply to each value (a real number; `LooksLikeDegrees` above 1.6
    rad).

    The rotation `R` and the position `p` of each frame are `FrameTree.motion(frame, angles)`:
    a point `x0` of a thing of that frame moves to `R @ x0 + p`. For each flap, the rings behind
    the hinge and the trailing-edge nodes are turned about the hinge line of the layout
    (`Layout.hinge_point`,
    `Layout.hinge_axis`) by the flap angle, with the rotation of a revolute joint on that line
    (`Joint.pose`). The simulator turns the normals of the rings behind a hinge in the boundary
    condition and does not move their corners; the turned corners are for display.

    `pose` reads the vessel and the layout that `scene` made, so the mesh and the vessel always
    belong together.
    """
    site = caller_site()
    vessel, lay = scene.vessel, scene.layout
    values = _servo_angles(vessel, angles, "pose", site)
    servos = [part for part in vessel.parts if isinstance(part, Servo)]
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

    flaps: dict[str, FlapPose] = {}
    pictures = {item.name: item for item in scene.parts}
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
                trailing_edge=_read_only(
                    turn.apply(pictures[part.name].flaps[k].trailing_edge - hinge)),
            )
            number += 1
    return Poses(
        frames=MappingProxyType(frames),
        flaps=MappingProxyType(flaps),
        outside=outside,
    )


def _servo_angles(
    vessel: Vessel[Any], angles: Mapping[str, float], caller: str, site: str
) -> dict[Signal, float]:
    """The angle of each servo of `vessel` from `angles` by signal name; 0 for a signal that is
    not given. The rules of `pose`: a name that is not the angle of a servo raises `UnknownKeys`
    with the nearest name; a value that is not a real number raises `InvalidDefinition`; each
    value follows `angle_rad` (`LooksLikeDegrees` above 1.6 rad)."""
    servos = [part for part in vessel.parts if isinstance(part, Servo)]
    by_name = {str(servo.angle): servo for servo in servos}
    for name, value in angles.items():
        if name not in by_name:
            near = nearest(str(name), by_name)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(
                f"{caller} of vessel {vessel.name!r}: {name} is not the angle of a servo{hint}",
                data={"unknown": [str(name)], "nearest": near, "known": list(by_name),
                      "site": site},
            )
        if not is_real(value):
            raise InvalidDefinition(
                f"{caller} of vessel {vessel.name!r}: the angle of {name} is {value!r} "
                f"({type(value).__name__}), give a real number in rad",
                data={"signal": name, "type": type(value).__name__, "site": site},
            )
        angle_rad(float(value), name)
    return {servo.angle: float(angles.get(str(servo.angle), 0.0)) for servo in servos}


# The totals of the mass


def mass_totals(scene: Scene, angles: Mapping[str, float] | None = None) -> MassTotals:
    """The totals of the mass of `scene.vessel`: the total mass, the total centre of gravity,
    the inertia about it, its principal axes and the radius of gyration about each
    (`hs.export.MassTotals`).

    The numbers are `totals_of` of the mass matrix of the simulator (`mass_matrix`: the rigid
    body and each point mass at the joint angles), so the picture and the simulator agree.
    `angles` maps the name of an angle signal to its value in rad, with the rules of `pose`;
    None is zero joint angles.
    """
    vessel = scene.vessel
    values = _servo_angles(vessel, angles or {}, "mass_totals", caller_site())
    joints = {signal: values[signal] for signal in vessel.frames.joint_signals()}
    return totals_of(mass_matrix(vessel, joints))


def _vec(values: NDArray[np.float64]) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))
