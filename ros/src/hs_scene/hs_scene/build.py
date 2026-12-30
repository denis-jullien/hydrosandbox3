"""The scene of a craft for the web desk, made by the core from a craft file (live desk design 6.1
and 6.2). No ROS package, no Warp and no GPU: the scene needs the mesh of the craft (a mesh needs
a solve), not a simulator.

- `build(craft_file, params=None)`: the scene (`SceneData`), the fields of the message
  `CraftScene` as numpy arrays. All in body axes FSD (+x forward, +y starboard, +z down) at
  zero angles, m and rad.
- `frame_poses(data, angles)`: the rotation and the position of each frame and each moving
  surface for the angles of `/joint_states`.
- `Posed`: `frame_poses` for the names and the values that come on `/joint_states`: a name that
  the craft does not have, a value that is not finite and a value that the core refuses are not
  posed, and `Posed.dropped` tells why.

Rules of the scene:

- The frames: the frames of the core (`hs.export.scene`: body first, parents before children),
  then one frame of the kind `"surface"` for each flap and each moving panel, by its key
  `"<part>.flaps[<k>]"` (the key of `hs.export.moving_faces`). The parent of a surface is the
  frame of its part. Its pivot and its axis are the hinge point and the unit hinge axis of the
  layout (`Layout.hinge_point`, `Layout.hinge_axis`): the line that `surface_motion` turns about.
  A positive angle turns by the right-hand rule about the axis.
- The signal of a frame is the name in `/joint_states`: the thing name (the angle signal
  `"<thing>.angle"` with no `.angle`, as `hs_plant.convert.joint_state_msg` gives it).
- The meshes: for each part, one mesh of its fixed faces on the frame of the part, then for each
  flap and moving panel of the part one mesh of its faces (`hs.export.moving_faces`) on the
  frame of the surface. Each mesh holds only the points that its triangles use. A loft quad
  `a b c d` gives the two triangles `a b c` and `a c d`. Each triangle has the strip and the
  ring of the cell of its loft face (`hs.export.face_cells`; -1 for none).
- The controls: for each control of the craft (the names of `/fcs/actuators/command`, which
  `hs.plant` checks against `craft.controls()`), one entry for each thing that it moves. The
  kind is `"angle_rad"` for a thing in rad and `"shaft_speed_revps"` for a thing in rev/s.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs

__all__ = [
    "NOT_A_THING",
    "NOT_FINITE",
    "ControlData",
    "DisplayData",
    "FrameData",
    "LatticeData",
    "MeshData",
    "Posed",
    "PropellerData",
    "RadarData",
    "SceneData",
    "build",
    "display_matrix",
    "frame_poses",
]

NOT_A_THING = "not a thing of the craft file that turns"
"""Why a name of `/joint_states` is not posed: the craft has no joint, flap or moving panel of
that name."""
NOT_FINITE = "not a finite number"
"""Why an angle is not posed: its value is NaN or infinite."""

_KINDS = {"rad": "angle_rad", "rev/s": "shaft_speed_revps"}
"""The kind of a control by the unit of its things (`hs.describe`, `controls`)."""

Pose = tuple[NDArray[np.float64], NDArray[np.float64]]


@dataclass(frozen=True, eq=False)
class FrameData:
    """A frame of the craft or a moving surface (`SceneFrame`)."""

    name: str
    parent: str
    kind: str
    pivot: NDArray[np.float64]
    axis: NDArray[np.float64]
    lower_rad: float
    upper_rad: float
    signal: str


@dataclass(frozen=True, eq=False)
class MeshData:
    """The faces of one part that move with one frame (`SceneMesh`): `points` (3 n,) f4,
    `triangles` (3 m,) u4, `strip` and `ring` (m,) i4."""

    part: str
    kind: str
    frame: str
    points: NDArray[np.float32]
    triangles: NDArray[np.uint32]
    strip: NDArray[np.int32]
    ring: NDArray[np.int32]


@dataclass(frozen=True, eq=False)
class LatticeData:
    """The lattice of the craft (`SceneLattice`): `ring_corners` (12 R,) f4, `ring_strip` and
    `ring_part` (R,) i4, `part_names` and `part_frames` (P), `strip_points` (3 S,) and
    `strip_ends` (6 S,) f4."""

    ring_corners: NDArray[np.float32]
    ring_strip: NDArray[np.int32]
    ring_part: NDArray[np.int32]
    part_names: tuple[str, ...]
    part_frames: tuple[str, ...]
    strip_points: NDArray[np.float32]
    strip_ends: NDArray[np.float32]


@dataclass(frozen=True)
class ControlData:
    """A control and one thing that it moves (`SceneControl`)."""

    control: str
    thing: str
    kind: str


@dataclass(frozen=True, eq=False)
class RadarData:
    """A height radar (`SceneRadar`)."""

    name: str
    frame: str
    point: NDArray[np.float64]
    boresight: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class PropellerData:
    """A propeller disc (`ScenePropeller`)."""

    name: str
    frame: str
    centre: NDArray[np.float64]
    axis: NDArray[np.float64]
    radius_m: float


@dataclass(frozen=True, eq=False)
class DisplayData:
    """A display mesh (`SceneDisplay`): `matrix` (16,) row-major."""

    uri: str
    frame: str
    matrix: NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class SceneData:
    """The scene of a craft file (module docstring): the fields of `CraftScene` but the stamp
    (the node gives it when it sends). `scene` is the scene of the core that `frame_poses` reads;
    it is not in the message."""

    craft_file: str
    craft_name: str
    shape_id: str
    mechanism_id: str
    mesh_id: str
    frames: tuple[FrameData, ...]
    meshes: tuple[MeshData, ...]
    lattice: LatticeData
    controls: tuple[ControlData, ...]
    radars: tuple[RadarData, ...]
    propellers: tuple[PropellerData, ...]
    displays: tuple[DisplayData, ...]
    scene: hs.export.Scene = field(repr=False)


def build(craft_file: str | Path, params: str | None = None) -> SceneData:
    """The scene of the craft file `craft_file` (module docstring), with the solve of the file
    and the parameters of `hs.load`: `params` None takes the set in use of the params file
    beside the craft file (when there is one, else the written values); a text takes the set of
    that name. A file with no `solve` is refused (`InvalidDefinition`): the mesh of another
    solve has other strips than the mesh of the plant."""
    loaded = hs.load(craft_file, params=params)
    if loaded.solve is None:
        raise hs.InvalidDefinition(f"{loaded.path} has no solve settings: the scene needs the "
                                   "mesh of the solve of the plant")
    craft, solve = loaded.craft, loaded.solve
    scene = hs.export.scene(craft, hs.mesh(craft, solve))
    moving = hs.export.moving_faces(scene)
    return SceneData(
        craft_file=str(loaded.path),
        craft_name=craft.name,
        shape_id=craft.ids.shape,
        mechanism_id=craft.ids.mechanism,
        mesh_id=solve.mesh_id,
        frames=_frames(scene, moving),
        meshes=_meshes(scene, moving),
        lattice=_lattice(scene),
        controls=_controls(craft),
        radars=tuple(RadarData(r.name, r.frame, np.array(r.position_m), np.array(r.boresight))
                     for r in scene.radars),
        propellers=tuple(PropellerData(p.name, p.frame, np.array(p.centre_m), np.array(p.axis),
                                       0.5 * p.diameter_m) for p in scene.propellers),
        displays=tuple(DisplayData("file://" + d.located, d.frame, display_matrix(d.placement))
                       for d in craft.display),
        scene=scene,
    )


def _thing_name(signal: str | None) -> str:
    """The name in `/joint_states` of an angle signal (`"<thing>.angle"`); "" for None."""
    return "" if signal is None else signal.removesuffix(".angle")


def _frames(scene: hs.export.Scene,
            moving: Mapping[str, hs.export.MovingFaces]) -> tuple[FrameData, ...]:
    zero = np.zeros(3)
    frames = []
    for f in scene.frames:
        lower, upper = f.limits_rad if f.limits_rad is not None else (0.0, 0.0)
        frames.append(FrameData(
            name=f.name, parent=f.parent or "", kind=f.kind or "body", pivot=np.array(f.pivot),
            axis=zero.copy() if f.axis is None else np.array(f.axis),
            lower_rad=lower, upper_rad=upper, signal=_thing_name(f.signal)))
    lay, craft = scene.layout, scene.craft
    signals = [str(s) for s in lay.flap_signals]
    parts = {p.name: p for p in scene.parts}
    for key, faces in moving.items():
        row = signals.index(faces.signal)
        thing = _thing_name(faces.signal)
        lower, upper = craft.thing(thing).limits_rad  # type: ignore[union-attr]
        frames.append(FrameData(
            name=key, parent=parts[faces.part].frame, kind="surface",
            pivot=np.array(lay.hinge_point[row]), axis=np.array(lay.hinge_axis[row]),
            lower_rad=float(lower), upper_rad=float(upper), signal=thing))
    return tuple(frames)


def _mesh(part: hs.export.PartScene, frame: str, tris: NDArray[np.int64],
          quads: NDArray[np.int64], cells: hs.export.FaceCells) -> MeshData:
    """The mesh of the faces `tris` and `quads` of `part` (module docstring)."""
    q = part.loft_quads[quads]
    corners = np.concatenate([part.loft_tris[tris],
                              np.stack([q[:, [0, 1, 2]], q[:, [0, 2, 3]]], axis=1).reshape(-1, 3)])
    used, triangles = np.unique(corners.ravel(), return_inverse=True)
    return MeshData(
        part=part.name, kind=part.kind, frame=frame,
        points=part.loft_points[used].astype(np.float32).ravel(),
        triangles=triangles.astype(np.uint32),
        strip=np.concatenate([cells.tri_strip[tris],
                              np.repeat(cells.quad_strip[quads], 2)]).astype(np.int32),
        ring=np.concatenate([cells.tri_ring[tris],
                             np.repeat(cells.quad_ring[quads], 2)]).astype(np.int32))


def _meshes(scene: hs.export.Scene,
            moving: Mapping[str, hs.export.MovingFaces]) -> tuple[MeshData, ...]:
    cells = hs.export.face_cells(scene)
    fixed, turned = [], []
    for part in scene.parts:
        own = [faces for faces in moving.values() if faces.part == part.name]
        tris = np.setdiff1d(np.arange(len(part.loft_tris)),
                            np.concatenate([f.tris for f in own] or [np.empty(0, np.int64)]))
        quads = np.setdiff1d(np.arange(len(part.loft_quads)),
                             np.concatenate([f.quads for f in own] or [np.empty(0, np.int64)]))
        fixed.append(_mesh(part, part.frame, tris, quads, cells[part.name]))
        turned += [_mesh(part, f.key, f.tris, f.quads, cells[part.name]) for f in own]
    return (*fixed, *turned)


def _lattice(scene: hs.export.Scene) -> LatticeData:
    lay = scene.layout
    frames = {part.name: part.frame for part in scene.parts}
    return LatticeData(
        ring_corners=lay.corners.astype(np.float32).ravel(),
        ring_strip=lay.ring_strip.astype(np.int32),
        ring_part=lay.ring_part.astype(np.int32),
        part_names=tuple(lay.part_names),
        part_frames=tuple(frames[name] for name in lay.part_names),
        strip_points=lay.strip_point.astype(np.float32).ravel(),
        strip_ends=lay.strip_ends.astype(np.float32).ravel())


def _controls(craft: hs.Craft) -> tuple[ControlData, ...]:
    rows = hs.describe(craft).document()["controls"]
    for row in rows:
        if row["unit"] not in _KINDS:
            raise hs.InvalidDefinition(
                f"the control {row['name']} has the unit {row['unit']!r}; the scene knows the "
                f"units {', '.join(map(repr, _KINDS))} only",
                data={"control": row["name"], "unit": row["unit"]})
    return tuple(ControlData(row["name"], thing, _KINDS[row["unit"]])
                 for row in rows for thing in row["drives"])


def display_matrix(placement: hs.Placement) -> NDArray[np.float64]:
    """The 4x4 matrix (16,) row-major of a placement against the body axes: a point `p` of the
    file, in the unit of the file, is at the body point `M[:3, :3] @ p + M[:3, 3]` in m
    (`Placement.to_body` of `unit_m * p`)."""
    origin = placement.to_body(np.zeros(3))
    matrix = np.eye(4)
    matrix[:3, :3] = (placement.to_body(np.eye(3)) - origin).T * placement.unit_m
    matrix[:3, 3] = origin
    return matrix.ravel()


def frame_poses(data: SceneData, angles: Mapping[str, float]) -> dict[str, Pose]:
    """The rotation `R` (3, 3) and the position `p` (3,) of each frame and each moving surface of
    `data`, by `FrameData.name`, in the order of `data.frames`: a point `x0` of the frame at zero
    angles (body axes) moves to `R @ x0 + p`.

    `angles` maps a name of `/joint_states` (`FrameData.signal`, the thing name) to its angle in
    rad; a thing that is not given is 0. The rules of the core apply (`hs.export.frame_motion`):
    an unknown name raises `UnknownKeys`, a value above 1.6 rad raises `LooksLikeDegrees`. A
    frame is `hs.export.frame_motion`. A surface is the turn of `hs.export.surface_motion`, then
    the motion of the frame of its part: `R = R_f @ R_s`, `p = R_f @ p_s + p_f`. The scene of
    the core is `data.scene`."""
    scene = data.scene
    signals = {f"{name}.angle": value for name, value in angles.items()}
    moved = hs.export.frame_motion(scene.craft, signals)
    turned = hs.export.surface_motion(scene, signals)
    poses: dict[str, Pose] = {}
    for frame in data.frames:
        if frame.kind != "surface":
            poses[frame.name] = moved[frame.name]
            continue
        r_f, p_f = moved[frame.parent]
        r_s, p_s = turned[frame.name]
        poses[frame.name] = (r_f @ r_s, r_f @ p_s + p_f)
    return poses


class Posed:
    """`frame_poses` for the names and the values of `/joint_states`.

    A name that is not the thing name of a joint, a flap or a moving panel of the craft, a value
    that is not finite, and a value that the core refuses (`LooksLikeDegrees`) are not posed: the
    other angles still are (a thing that is not posed is at 0), and `dropped` tells why for each
    such name. The plant can send a name that the craft file does not have (another craft, an
    old plant).
    """

    def __init__(self, data: SceneData) -> None:
        self._data = data
        self._names = frozenset(f.signal for f in data.frames if f.signal)
        self._dropped: dict[str, str] = {}

    @property
    def dropped(self) -> Mapping[str, str]:
        """Each name that was not posed the last time it came, with the reason (a name goes from
        here when a later pose uses it)."""
        return dict(self._dropped)

    def pose(self, angles: Mapping[str, float]) -> tuple[dict[str, Pose], list[str]]:
        """The poses of `frame_poses` for the angles `angles` (thing names of `/joint_states`,
        rad), and the posed names whose angle is outside the travel of the thing
        (`hs.export.outside`)."""
        used: dict[str, float] = {}
        for name, value in angles.items():
            if name not in self._names:
                self._dropped[name] = NOT_A_THING
            elif not math.isfinite(value):
                self._dropped[name] = NOT_FINITE
            else:
                used[name] = float(value)
        scene = self._data.scene
        while True:
            try:
                poses = frame_poses(self._data, used)
                outside = hs.export.outside(
                    scene.craft, {f"{name}.angle": value for name, value in used.items()})
                break
            except (hs.UnknownKeys, hs.LooksLikeDegrees) as error:
                refused = _refused(error)
                if not refused or not refused <= set(used):
                    raise
                for name in refused:
                    self._dropped[name] = error.message
                    del used[name]
        for name in used:
            self._dropped.pop(name, None)
        return poses, [_thing_name(signal) for signal in outside]


def _refused(error: hs.HsError) -> set[str]:
    """The thing names that the core refused in `error`: `data["unknown"]` of `UnknownKeys`,
    `data["name"]` of `LooksLikeDegrees` (both angle signals `"<thing>.angle"`)."""
    if isinstance(error, hs.UnknownKeys):
        unknown = error.data.get("unknown")
        return {_thing_name(str(n)) for n in unknown} if isinstance(unknown, list) else set()
    name = error.data.get("name")
    return {_thing_name(str(name))} if name is not None else set()
