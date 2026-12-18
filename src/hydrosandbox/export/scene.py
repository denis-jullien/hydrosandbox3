"""The picture and the motion of a craft as arrays, for display.

These arrays are for display only. No physics is here: nothing in this module changes what the
simulator computes. Each number comes from the core: the loft and the lattice of `Mesh`, the
flat arrays of `hydrosandbox.solver.layout.layout` and the frame tree (`FrameTree.pose` and
`FrameTree.motion`). A viewer draws the arrays and applies the motion; it holds no rule of
geometry.

- `scene(craft, mesh)`: the picture at zero joint angles, body axes (+x forward, +y starboard,
  +z down), metres. One record for each part with a loft, each frame, each propeller, each point
  mass and each height radar, by its name in the craft, and one record for the rigid body.
- `shape_scene(craft, solve)`: the same picture with no mesh: the drawn surface of each part,
  for the eye only (design 6.2). No lattice, no layout and no gate. No number of a result is read
  from it.
- `pose(scene, angles)`: the motion for a set of joint, flap and moving panel angles. The
  rotation `R` and the position `p` of each frame are `FrameTree.motion`: a point `x0` (3,) of a
  thing of that frame, in body axes at zero joint angles, moves to `x = R @ x0 + p`; rows of
  points `P0` (n, 3) move to `P0 @ R.T + p`. A flap does not move a panel in the simulator: the
  simulator turns the normals of the rings behind the hinge in its boundary condition and does
  not move their corners (`hydrosandbox.solver.layout`). For display, `pose` also gives those
  rings turned about the hinge line of the layout. A moving panel (`MovingPanel`) is the same
  with all the rings of its strips, turned about its pivot line (SiFly design 8.6).
- `mass_totals(scene, angles)`: the totals of the mass of the craft of `scene` or of a shape
  scene (`hydrosandbox.sim.body.totals_of` of the mass matrix of the simulator).
- `display_solve()`: the solve settings for display of a craft that has no solve (the values
  of the reference boat).

A named point of a part (`rudder.first.le`) is not here: `hs.export.points(craft)` gives the
named points (`hydrosandbox.export.points`).

The records are frozen. Their arrays are read-only and their mappings are read-only.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_type, is_real
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft, frame_tree_of
from hydrosandbox.definition.frames import FrameJoint, Pose
from hydrosandbox.definition.parts import (
    Flap,
    Foil,
    HeightRadar,
    Joint,
    MovingPanel,
    Pod,
    Propeller,
    Strut,
    flap_hinge,
    flap_range,
    frame_of,
)
from hydrosandbox.definition.shape import Shape
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry, UnknownKeys, nearest
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.mesh.lattice import panel_places
from hydrosandbox.mesh.loft import Loft, loft, loop_points, tolerance_eta
from hydrosandbox.mesh.mesh import Mesh, check_shape, sampled_shapes
from hydrosandbox.mesh.solve import Solve
from hydrosandbox.sim.body import MassTotals, mass_matrix, totals_of
from hydrosandbox.sim.statics import point_masses
from hydrosandbox.solver.layout import Layout, layout
from hydrosandbox.store import Store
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
    "PointMassScene",
    "Poses",
    "PropellerScene",
    "RadarScene",
    "Scene",
    "ShapeScene",
    "display_solve",
    "mass_totals",
    "pose",
    "scene",
    "shape_scene",
]

DISPLAY_DT_S = 0.005
DISPLAY_REFERENCE_SPEED_MS = 6.0
DISPLAY_SPEED_RANGE_MS = (4.0, 10.0)
"""The values of `display_solve`: those of the reference boat (`hs new-reference`)."""

_NO_FACES = (range(0), range(0))
_AROUND = 40
"""The points of each loop of the drawn surface of `shape_scene`: the count of the loft of the
mesh (`hydrosandbox.mesh.mesh`). A display setting, not physics, with no source in the corpus."""
_IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _read_only(values: object, dtype: type = np.float64) -> NDArray[Any]:
    array = np.array(values, dtype=dtype)
    array.setflags(write=False)
    return array


# Records


@dataclass(frozen=True, eq=False)
class FlapScene:
    """A flap or a moving panel of a foil (a piece that turns), body axes at zero joint angles.

    - `signal`: the name of its angle signal (the angle of the flap or of the panel), as
      `flap_port.angle`.
    - `hinge_a`, `hinge_b` (3,): the two ends of the hinge line: the hinge nodes of the lattice
      at the two span ends of the strips of the flap. `hinge_a` is `Layout.hinge_point`. In a
      shape scene (`shape_scene`): the points of the mean surface at the hinge (`flap_hinge`) at
      the two ends of `eta` (`Shape.mean_surface`). For a panel, the two ends of its pivot line
      (`LatticeMesh.pivot`; in a shape scene `Shape.chord_line` at the two ends of `eta`, the
      call of the lattice).
    - `eta`: `(eta_from, eta_to)` of the flap, fractions of the span length. For a panel, the
      `eta` of its first and of its last section (`hydrosandbox.mesh.lattice.panel_places`).
    - `rings` (r,): the indices of the lattice rings behind the hinge, in
      `PartScene.lattice_corners`; for a panel, all the rings of its strips, from the leading
      edge to the trailing edge. Empty in a shape scene.
    - `trailing_edge` (s + 1, 3): the lattice nodes on the trailing edge at the span ends of the
      `s` strips of the flap or the panel (`LatticeMesh.nodes[:, -1]`, chord fraction 1). In a
      shape scene (2, 3): the points of the mean surface at chord fraction 1 at the two ends of
      `eta`.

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
      (`Layout.corners`, corner order of `hydrosandbox.solver.layout`); None for a pod, and for
      each part of a shape scene (`shape_scene`).
    - `outlines`: one closed outline for each span station of a lifting part, the loop of loft
      points of that station (the last point joins the first); `()` for a pod.
    - `flaps`: the pieces that turn of a foil: its flaps in the order of `Foil.flaps`, then its
      moving panels in the order of `Foil.panels` (a foil has flaps or panels, not both). The
      order is that of the marks of `LatticeMesh.flap`.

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
    """A frame of the craft, body axes at zero joint angles.

    - `parent`: None for `body`. `kind`: `"joint"` for a joint, `"mount"` for a mount (the
      words of `describe`); None for `body`.
    - `pivot` (3,): the origin of the frame (`FrameTree.pose(frame).position_m`).
    - `axis` (3,): the unit axis of a revolute joint; None for the other frames. A positive
      angle turns the frame by the right-hand rule about it.
    - `limits_rad`: the travel of the joint; None for a mount and for `body`.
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
    thrust direction, the diameter and the frame that moves it. `signal` is the name of its speed
    signal, as `prop_port.speed`. After a motion the centre moves to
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
    """The rigid body, body axes (`hs.Body`): its mass, its centre of gravity `cg_m` (3,)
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
    """The picture of a craft at zero joint angles, for display (`scene`).

    - `parts`: the foils, struts and pods, in the order of the parts.
    - `frames`: all frames, `body` first, parents before children.
    - `propellers`: a disc for each propeller, in the order of the parts.
    - `body`: the rigid body.
    - `point_masses`, `radars`: each point mass and each height radar, in the order of the
      parts.
    - `solve_is_display`: True when the mesh uses the solve for display (`display_solve`), not
      the solve of the craft.

    `craft` and `layout` are what `pose` reads: the craft and the layout of its mesh, which
    `scene` made from a mesh of that craft. They are not part of the picture.
    """

    parts: tuple[PartScene, ...]
    frames: tuple[FrameScene, ...]
    propellers: tuple[PropellerScene, ...]
    body: BodyScene
    point_masses: tuple[PointMassScene, ...]
    radars: tuple[RadarScene, ...]
    solve_is_display: bool
    craft: Craft = field(repr=False, compare=False)
    layout: Layout = field(repr=False, compare=False)


@dataclass(frozen=True, eq=False)
class ShapeScene:
    """The picture of a craft at zero joint angles with no mesh, for the eye only
    (`shape_scene`).

    The fields of `Scene` with no layout: `parts` holds the drawn surface of each foil, strut
    and pod (`PartScene` with no lattice: `lattice_corners` is None, and a flap has no ring);
    `frames`, `propellers`, `body`, `point_masses` and `radars` are the records that `scene`
    gives. `solve_is_display` is True when the surface uses `display_solve`. `part_ids` holds the
    id of the drawn part of each part of `parts` by part name: 16 hex digits of its shape id
    (`hs.part_shape_id`), of the settings of the solve that its surface reads and of the names
    of its flaps (`shape_scene`). It is the key of the argument `kept` of `shape_scene`. A
    read-only mapping.

    `craft` is the craft of the picture, for `mass_totals`. `pose` takes a `Scene` only: a
    shape scene has no lattice and no hinge of a layout.
    """

    parts: tuple[PartScene, ...]
    frames: tuple[FrameScene, ...]
    propellers: tuple[PropellerScene, ...]
    body: BodyScene
    point_masses: tuple[PointMassScene, ...]
    radars: tuple[RadarScene, ...]
    solve_is_display: bool
    craft: Craft = field(repr=False, compare=False)
    part_ids: Mapping[str, str] = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "part_ids", MappingProxyType(dict(self.part_ids)))


@dataclass(frozen=True, eq=False)
class FlapPose:
    """The rings behind the hinge of a flap and its trailing edge, turned about the hinge line
    by the flap angle, for display. For a moving panel: all the rings of its strips and its
    trailing edge, turned about its pivot line by the panel angle. In the frame of the part at
    zero joint angles: with `rotation, position = Poses.frames[frame of the part]`, the points
    move to `points @ rotation.T + position` and the normals to `normals @ rotation.T`, as the
    other things of that frame.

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
    """The motion of a craft for a set of joint and flap angles, for display (`pose`).

    - `frames`: for each frame by name, the rotation `R` (3, 3) and the position `p` (3,) of
      `FrameTree.motion(frame, angles)`. A point `x0` (3,) of a thing of that frame, in body
      axes at zero joint angles, moves to `x = R @ x0 + p`; rows of points `P0` (n, 3) move to
      `P0 @ R.T + p`. A direction `d0` turns to `R @ d0`.
    - `flaps`: for each flap and moving panel, by `"<part>.flaps[<k>]"` (`k` its index in
      `PartScene.flaps`: the flaps of the foil, then its panels), its turned rings (`FlapPose`).
    - `outside`: the angle signals whose value is outside the travel of their joint, flap or
      panel, in the order of the things of the craft. The motion shows them all the same.
    """

    frames: Mapping[str, tuple[NDArray[np.float64], NDArray[np.float64]]]
    flaps: Mapping[str, FlapPose]
    outside: tuple[str, ...]


# The picture


def display_solve() -> Solve:
    """The solve settings for display of a craft that has no solve: the values of the
    reference boat, step 5 ms, reference speed 6 m/s, speed range 4 to 10 m/s, and the counts
    of the rule of `Solve.part` for each lifting part."""
    return Solve(
        dt_s=DISPLAY_DT_S,
        reference_speed_ms=DISPLAY_REFERENCE_SPEED_MS,
        speed_range_ms=DISPLAY_SPEED_RANGE_MS,
    )


def scene(craft: Craft, mesh: Mesh, *, solve_is_display: bool = False) -> Scene:
    """The picture of `craft` at zero joint angles, from `mesh`, for display (`Scene`).

    `mesh` can be a mesh that fails a gate (`mesh_unchecked`): the picture shows it as it is.
    A mesh made for another shape is refused (`check_shape`: the shape id of the mesh and of
    the craft are compared one time, here). The scene reads the lofts and the lattices from the
    mesh, and the mechanism, the masses, the propellers and the radars from `craft`: a mesh of
    a craft with the same shape and another mass is good. `solve_is_display` says that the mesh
    uses `display_solve`.
    """
    site = caller_site()
    check_shape("scene", mesh, craft, site)
    lay = layout(craft, mesh)
    parts: list[PartScene] = []
    for part in craft.parts:
        if isinstance(part, Foil | Strut):
            parts.append(_lifting(part, mesh, lay))
        elif isinstance(part, Pod):
            parts.append(_pod(part, mesh.loft_of(part)))
    frames, propellers, body, masses, radars = _records(craft)
    return Scene(
        parts=tuple(parts),
        frames=frames,
        propellers=propellers,
        body=body,
        point_masses=masses,
        radars=radars,
        solve_is_display=solve_is_display,
        craft=craft,
        layout=lay,
    )


def shape_scene(
    craft: Craft,
    solve: Solve | None = None,
    *,
    store: Store | None = None,
    kept: Mapping[str, PartScene] | None = None,
) -> ShapeScene:
    """The picture of `craft` at zero joint angles with no mesh, for the eye only
    (`ShapeScene`; design 6.2).

    Each foil and strut is the loft of its shape at the stations of `tolerance_eta` on the own
    stations of the shape (`Shape.stations`), with the loft tolerance of `solve`: the corners,
    the breaks and the places by the same tolerance as the loft of the mesh, with no lattice
    station. The shape is the shape that the mesh reads (`sampled_shapes`, the sampling of
    `solve`): a solid part is cut one time for the surface and for the mesh when the two calls
    get the same `store`. A typed part gets the loft of its own stations. A pod is the loft of
    the mesh (`loft`). The frames, the propellers, the body, the point masses and the radars are
    those of `scene`.

    The hinge line of a flap is on the mean surface of the shape, at the hinge of the flap
    (`flap_hinge`), and it goes to the two ends of the flap on the shape (`flap_range`). So at a
    free tip it goes to the tip itself. The lattice of a mesh starts inside a free tip (the tip
    inset), so there the hinge of `scene` is nearer to mid-span. At the other ends of a flap the
    two are one point. Each flap has its own hinge.

    `solve`: the solve of the craft, or None for `display_solve` (then `solve_is_display` is
    True). `store`: as for `hs.mesh` (the samples of a costly shape). `kept`: the part pictures
    of an earlier call by the id of the drawn part (`ShapeScene.part_ids`); a part whose id is a
    key of `kept` gets that picture and is not made again. The id of a drawn part is the
    identity of its shape id (`hs.part_shape_id`) and, for a foil or a strut, of the sampling
    settings of the solve (`Solve.sampling`: the loft tolerance, the solid cuts and the solid
    tolerance), which are the settings that its surface reads, and of the signal name of each
    flap (`FlapScene.signal`: the shape id does not hold the name of a flap). A pod reads no
    setting of the solve. So a change of these settings or a new flap name gives a new id and a
    new picture; a change of another setting (for example `dt_s`) keeps the id. As each id, it
    holds 9 significant digits.

    No lattice, no layout, no junction and no gate: no number of a result is read from this
    picture. `mesh` and `scene` give the picture with the lattice.
    """
    site = caller_site()
    check_type("shape_scene", "craft", craft, Craft, site)
    if solve is not None:
        check_type("shape_scene", "solve", solve, Solve, site)
    used = display_solve() if solve is None else solve
    # The shape id of a part is in the document module, a layer beside this one: import it here,
    # in the function.
    from hydrosandbox.project.document import identity, part_shape_id

    drawn = [part for part in craft.parts if isinstance(part, Foil | Strut | Pod)]
    sampling = used.sampling
    settings = {"loft_tolerance": sampling.loft_tolerance, "solid_cuts": sampling.solid_cuts,
                "solid_tolerance": sampling.solid_tolerance}
    ids = {part.name: identity({"part": part_shape_id(part)} if isinstance(part, Pod) else {
        "part": part_shape_id(part), "sampling": settings,
        "flaps": [str(thing.angle) for thing in _pieces(part)]})
        for part in drawn}
    held: Mapping[str, PartScene] = {} if kept is None else kept
    new = [part for part in drawn
           if isinstance(part, Foil | Strut) and ids[part.name] not in held]
    shapes = sampled_shapes(new, used, store=store)
    parts: list[PartScene] = []
    for part in drawn:
        picture = held.get(ids[part.name])
        if picture is not None:
            parts.append(picture)
        elif isinstance(part, Pod):
            parts.append(_pod(part, loft(part, around=_AROUND)))
        else:
            parts.append(_drawn(part, shapes[part.name], sampling.loft_tolerance))
    frames, propellers, body, masses, radars = _records(craft)
    return ShapeScene(
        parts=tuple(parts),
        frames=frames,
        propellers=propellers,
        body=body,
        point_masses=masses,
        radars=radars,
        solve_is_display=solve is None,
        craft=craft,
        part_ids=ids,
    )


def _drawn(part: Foil | Strut, shape: Shape, tolerance: float) -> PartScene:
    """The drawn surface of the lifting part `part` with the shape `shape` (`shape_scene`)."""
    eta = tolerance_eta(shape, shape.stations, loop_points(shape, _AROUND), tolerance,
                        surface="the drawn surface")
    made = loft(part, around=_AROUND, eta=eta, shape=shape)
    flaps: list[FlapScene] = []
    for flap in part.flaps if isinstance(part, Foil) else ():
        place = flap_range(part, flap)
        ends = np.array(place, dtype=np.float64)
        hinge = shape.mean_surface(ends, [flap_hinge(part, flap)])[0][:, 0]
        edge = shape.mean_surface(ends, [1.0])[0][:, 0]
        flaps.append(FlapScene(
            signal=str(flap.angle),
            hinge_a=_read_only(hinge[0]),
            hinge_b=_read_only(hinge[1]),
            eta=place,
            rings=_read_only((), np.int64),
            trailing_edge=_read_only(edge),
        ))
    panels = part.panels if isinstance(part, Foil) else ()
    for panel, place in zip(panels, panel_places(panels, shape), strict=True):
        ends = np.array(place, dtype=np.float64)
        pivot = shape.chord_line(ends, panel.pivot_x_over_c)
        edge = shape.mean_surface(ends, [1.0])[0][:, 0]
        flaps.append(FlapScene(
            signal=str(panel.angle),
            hinge_a=_read_only(pivot[0]),
            hinge_b=_read_only(pivot[1]),
            eta=place,
            rings=_read_only((), np.int64),
            trailing_edge=_read_only(edge),
        ))
    return _lofted(part, made, None, tuple(flaps))


def _records(craft: Craft) -> tuple[tuple[FrameScene, ...], tuple[PropellerScene, ...],
                                    BodyScene, tuple[PointMassScene, ...],
                                    tuple[RadarScene, ...]]:
    """The records of a picture that are not parts: the frames, the propellers, the body, the
    point masses and the radars of `craft`."""
    rigid = craft.body
    return (
        _frames(craft),
        tuple(_propeller(part) for part in craft.parts if isinstance(part, Propeller)),
        BodyScene(
            mass_kg=rigid.mass_kg,
            cg_m=_read_only(rigid.cg_m),
            inertia_cg_kgm2=_read_only(rigid.inertia_cg_kgm2),
        ),
        tuple(
            PointMassScene(load.name, load.value, _read_only(load.at_m), str(load.frame))
            for load in point_masses(craft)
        ),
        tuple(_radar(part) for part in craft.parts if isinstance(part, HeightRadar)),
    )


def _lifting(part: Foil | Strut, mesh: Mesh, lay: Layout) -> PartScene:
    made = mesh.loft_of(part)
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
            eta=flap_range(part, flap),
            rings=_read_only(np.flatnonzero(behind.reshape(-1)), np.int64),
            trailing_edge=_read_only(lattice.nodes[strips[0]:strips[-1] + 2, -1]),
        ))
    # A moving panel: its mark follows the marks of the flaps, and all the rings of its strips
    # turn (`LatticeMesh.flap`); its hinge line is its pivot line (SiFly design 8.6).
    panels = part.panels if isinstance(part, Foil) else ()
    places = panel_places(panels, mesh.shape_of(part))
    first = len(flaps)
    for k, (panel, place) in enumerate(zip(panels, places, strict=True)):
        turned = lattice.flap == first + k
        strips = np.flatnonzero(turned.any(axis=1))
        flaps.append(FlapScene(
            signal=str(panel.angle),
            hinge_a=_read_only(lattice.pivot[k, 0]),
            hinge_b=_read_only(lattice.pivot[k, 1]),
            eta=place,
            rings=_read_only(np.flatnonzero(turned.reshape(-1)), np.int64),
            trailing_edge=_read_only(lattice.nodes[strips[0]:strips[-1] + 2, -1]),
        ))
    return _lofted(part, made, lay.corners[first_ring:first_ring + len(rings)], tuple(flaps))


def _lofted(part: Foil | Strut, made: Loft, corners: NDArray[np.float64] | None,
            flaps: tuple[FlapScene, ...]) -> PartScene:
    """The picture of the lifting part `part` with the loft `made`, the lattice corners
    `corners` (None: no lattice) and the flaps `flaps`."""
    station, around = made.places()
    last = len(made.loops) - 2
    return PartScene(
        name=part.name,
        kind="foil" if isinstance(part, Foil) else "strut",
        frame=str(frame_of(part)),
        loft_points=made.points,
        loft_quads=made.quads,
        loft_tris=made.tris,
        loft_station=station,
        loft_around=around,
        end_faces=(_on(made, station, made.tris, 0), _on(made, station, made.tris, last)),
        end_quads=(_on(made, station, made.quads, 0), _on(made, station, made.quads, last)),
        lattice_corners=corners,
        outlines=tuple(
            made.points[made.loops[j]:made.loops[j + 1]] for j in range(len(made.loops) - 1)
        ),
        flaps=flaps,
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
        frame=str(frame_of(part)),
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


def _frames(craft: Craft) -> tuple[FrameScene, ...]:
    tree = frame_tree_of(craft)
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
        thing = _joint(craft, joint.angle)
        found.append(FrameScene(
            name=frame.name,
            parent=joint.parent.name,
            kind=joint.kind,
            pivot=rest.position_m,
            axis=axis,
            limits_rad=None if thing is None else thing.limits_rad,
            signal=None if joint.angle is None else str(joint.angle),
        ))
    return tuple(found)


def _joint(craft: Craft, signal: Signal | None) -> Joint | None:
    if signal is None:
        return None
    return craft.thing(signal.part, Joint)


def _propeller(part: Propeller) -> PropellerScene:
    axis = np.array(part.axis, dtype=np.float64)
    return PropellerScene(
        name=part.name,
        centre_m=_read_only(part.position_m),
        axis=_read_only(axis / np.linalg.norm(axis)),
        diameter_m=part.diameter_m,
        frame=str(frame_of(part)),
        signal=str(part.speed),
    )


def _radar(part: HeightRadar) -> RadarScene:
    boresight = np.array(part.boresight, dtype=np.float64)
    return RadarScene(
        name=part.name,
        position_m=_read_only(part.position_m),
        boresight=_read_only(boresight / np.linalg.norm(boresight)),
        frame=str(frame_of(part)),
    )


# The motion


def pose(scene: Scene, angles: Mapping[str, float]) -> Poses:
    """The motion of the craft of `scene` for the joint and flap angles `angles`, for display
    (`Poses`).

    `angles` maps the name of an angle signal (the angle of a joint, a flap or a moving panel,
    as `yaw.angle`) to its value in rad. A signal that is not given is 0. A name that is not the
    angle of a joint, a flap or a moving panel of the craft raises `UnknownKeys` with the
    nearest name. A value outside the travel of its joint, flap or panel is used, and
    `Poses.outside` names it. The
    rules of `FrameTree.pose` apply to each value (a real number; `LooksLikeDegrees` above 1.6
    rad).

    The rotation `R` and the position `p` of each frame are `FrameTree.motion(frame, angles)`:
    a point `x0` of a thing of that frame moves to `R @ x0 + p`. For each flap, the rings behind
    the hinge and the trailing-edge nodes are turned about the hinge line of the layout
    (`Layout.hinge_point`,
    `Layout.hinge_axis`) by the flap angle, with the rotation of a revolute joint on that line
    (`FrameJoint.pose`). The simulator turns the normals of the rings behind a hinge in the boundary
    condition and does not move their corners; the turned corners are for display. A moving
    panel is the same: its rings are all the rings of its strips, its hinge line is its pivot
    line, and its angle is the panel angle.

    `pose` reads the craft and the layout that `scene` made, so the mesh and the craft always
    belong together. It takes a `Scene` only: a `ShapeScene` has no layout.
    """
    site = caller_site()
    craft, lay = scene.craft, scene.layout
    values = thing_angles(craft, angles, "pose", site)
    frames = _frame_poses(craft, values)

    flaps: dict[str, FlapPose] = {}
    pictures = {item.name: item for item in scene.parts}
    for part in craft.lifting_parts():
        for k, flap in enumerate(_pieces(part)):
            # The row of the flap or the panel in the layout: a moving panel of an earlier part
            # has a row too.
            number = lay.flap_signals.index(flap.angle)
            rings = np.flatnonzero(lay.ring_flap == number)
            hinge, turn = flap_turn(lay, number, values[flap.angle], site)
            flaps[f"{part.name}.flaps[{k}]"] = FlapPose(
                corners=_read_only(turn.apply((lay.corners[rings] - hinge).reshape(-1, 3))
                                   .reshape(-1, 4, 3)),
                normals=_read_only(lay.normals[rings] @ turn.rotation.T),
                trailing_edge=_read_only(
                    turn.apply(pictures[part.name].flaps[k].trailing_edge - hinge)),
            )
    return Poses(
        frames=MappingProxyType(frames),
        flaps=MappingProxyType(flaps),
        outside=_outside(craft, values),
    )


def flap_turn(
    lay: Layout, number: int, angle: float, site: str
) -> tuple[NDArray[np.float64], Pose]:
    """The turn of the flap or the moving panel of row `number` of `lay` by `angle` (rad): the
    hinge point `Layout.hinge_point[number]` and the pose of a revolute joint on the hinge line
    (`Layout.hinge_axis[number]`) at that point (`FrameJoint.pose`). A point `x0` moves to
    `pose.apply(x0 - hinge)`. `pose` and `hydrosandbox.export.surfaces.surface_motion` use this
    one function, so the two turns cannot differ. Not in `__all__`: for `scene.py` and
    `surfaces.py` only."""
    hinge = lay.hinge_point[number]
    turn = FrameJoint(Frame("hinge"), BODY, _vec(hinge), _IDENTITY,
                      _vec(lay.hinge_axis[number]), lay.flap_signals[number], site).pose(angle)
    return hinge, turn


def frame_motion(
    craft: Craft, angles: Mapping[str, float]
) -> Mapping[str, tuple[NDArray[np.float64], NDArray[np.float64]]]:
    """The motion of each frame of `craft` for the joint and flap angles `angles`, with no mesh.

    The result maps `Frame.name` to the rotation `R` (3, 3) and the position `p` (3,) of
    `FrameTree.motion(frame, angles)`: a point `x0` of a thing of that frame moves to
    `R @ x0 + p`. These are the same values as `Poses.frames` of `pose`. The mapping is
    read-only. `angles` follows the rules of `pose`: a signal that is not given is 0, an unknown
    name raises `UnknownKeys` with the nearest name, a value above 1.6 rad raises
    `LooksLikeDegrees`.
    """
    values = thing_angles(craft, angles, "frame_motion", caller_site())
    return MappingProxyType(_frame_poses(craft, values))


def outside(craft: Craft, angles: Mapping[str, float]) -> tuple[str, ...]:
    """The names of the angle signals of `angles` whose value is outside the travel
    (`limits_rad`) of their joint, flap or moving panel, in the order of the things of `craft`,
    with no mesh. These are the names of `Poses.outside` of `pose`. `angles` follows the rules of
    `pose`: a signal that is not given is 0, an unknown name raises `UnknownKeys` with the
    nearest name, a value above 1.6 rad raises `LooksLikeDegrees`.
    """
    return _outside(craft, thing_angles(craft, angles, "outside", caller_site()))


def _outside(craft: Craft, values: Mapping[Signal, float]) -> tuple[str, ...]:
    """The angle signals whose value in the checked angles `values` (as `thing_angles` gives
    them) is outside the travel of their thing, in the order of the things."""
    return tuple(
        str(thing.angle) for thing in _turned(craft)
        if not thing.limits_rad[0] <= values[thing.angle] <= thing.limits_rad[1]
    )


def _frame_poses(
    craft: Craft, values: Mapping[Signal, float]
) -> dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]]:
    """The rotation and the position of each frame of `craft` by frame name, for the checked
    angles `values` (as `thing_angles` gives them)."""
    tree = frame_tree_of(craft)
    joints = {signal: values[signal] for signal in tree.joint_signals()}
    frames: dict[str, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
    for frame in tree.frames():
        moved = tree.motion(frame, joints)
        frames[frame.name] = (moved.rotation, moved.position_m)
    return frames


def thing_angles(
    craft: Craft, angles: Mapping[str, float], caller: str, site: str
) -> dict[Signal, float]:
    """The angle of each joint, flap and moving panel of `craft` from `angles` by signal name; 0
    for a signal that is not given. The rules of `pose`: a name that is not the angle of a joint,
    a flap or a moving panel raises `UnknownKeys` with the nearest name; a value that is not a
    real number raises `InvalidDefinition`; each value follows `angle_rad` (`LooksLikeDegrees`
    above 1.6 rad). Not in `__all__`: for `scene.py` and `surfaces.py` only."""
    things = _turned(craft)
    by_name = {str(thing.angle): thing for thing in things}
    for name, value in angles.items():
        if name not in by_name:
            near = nearest(str(name), by_name)
            hint = f"; did you mean {near}?" if near is not None else ""
            raise UnknownKeys(
                f"{caller} of craft {craft.name!r}: {name} is not the angle of a joint, a flap "
                f"or a moving panel{hint}",
                data={"unknown": [str(name)], "nearest": near, "known": list(by_name),
                      "site": site},
            )
        if not is_real(value):
            raise InvalidDefinition(
                f"{caller} of craft {craft.name!r}: the angle of {name} is {value!r} "
                f"({type(value).__name__}), give a real number in rad",
                data={"signal": name, "type": type(value).__name__, "site": site},
            )
        angle_rad(float(value), name)
    return {thing.angle: float(angles.get(str(thing.angle), 0.0)) for thing in things}


def _turned(craft: Craft) -> list[Joint | Flap | MovingPanel]:
    """The joints, the flaps and the moving panels of `craft`, in the order of its things."""
    return [thing for thing in craft.things() if isinstance(thing, Joint | Flap | MovingPanel)]


def _pieces(part: Foil | Strut) -> tuple[Flap | MovingPanel, ...]:
    """The pieces that turn of the lifting part `part`, in the order of `PartScene.flaps`: the
    flaps of a foil, then its moving panels. None for a strut."""
    return (*part.flaps, *part.panels) if isinstance(part, Foil) else ()


# The totals of the mass


def mass_totals(
    scene: Scene | ShapeScene, angles: Mapping[str, float] | None = None
) -> MassTotals:
    """The totals of the mass of `scene.craft` (a scene or a shape scene): the total mass, the
    total centre of gravity, the inertia about it, its principal axes and the radius of
    gyration about each (`hs.export.MassTotals`).

    The numbers are `totals_of` of the mass matrix of the simulator (`mass_matrix`: the rigid
    body and each point mass at the joint angles), so the picture and the simulator agree.
    `angles` maps the name of an angle signal to its value in rad, with the rules of `pose`;
    None is zero joint angles.
    """
    craft = scene.craft
    values = thing_angles(craft, angles or {}, "mass_totals", caller_site())
    joints = {signal: values[signal] for signal in frame_tree_of(craft).joint_signals()}
    return totals_of(mass_matrix(craft, joints))


def _vec(values: NDArray[np.float64]) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))
