"""The weight and the buoyancy of a craft at an attitude and at joint angles (design 19.32).

Source: `fossen2011`. The rotation of roll and pitch is section 2.2.1, Eq. 2.16 to 2.18 (the
book names the matrix of Eq. 2.18 `R_b^n`: body to NED). The weight and the buoyancy are
section 4.1, Eq. 4.1 to 4.5. Axes: +x forward, +y starboard, +z down (the axes of the book).

- The force of the weight at the place `r`, in body axes: `R^T (0, 0, m g)` (Eq. 4.2, 4.3).
- The force of the buoyancy: `R^T (0, 0, -rho g V)` (Eq. 4.2, 4.4).
- The moment of each force about the body origin: `r x f` (Eq. 4.5).

Sign. Eq. 4.5 and 4.6 give the restoring vector `g(eta)`. The book puts `g(eta)` on the left
side of the equation of motion, so `g(eta)` is MINUS the wrench of the weight and the buoyancy.
The functions here return the wrench itself (the forces that act on the craft). `g(eta)` of
Eq. 4.6 is the negative of their sum.

Two calls of design 19.32 (the writer's calls, not of the book):

- The rigid body and the point masses add: the weight is the mass of `hs.Body` plus each
  `hs.PointMass`, each at its own place.
- With no pose (`free_surface` `"none"`, unbounded water) each part with a loft is wet in full.
  With a pose against calm water (free-surface design 5.4) the volume of each part is that of
  its loft below the calm plane, at its centroid (`wet_load`, `mesh.loft.wet_volume`; SOURCE
  `newman2018` §6.16). GAP: no hydrofoil source for a partly wet part; the clip is the general
  rule. The force rule above stays.

This module is plain NumPy. It imports the plane of the pose (`solver.surface.Pose`) and the clip
of a loft (`mesh.loft.LoftClip`), not the engines.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft, frame_tree_of
from hydrosandbox.definition.parts import BODY_NAME, Foil, Pod, PointMass, Strut, frame_of
from hydrosandbox.handles import Frame, Signal
from hydrosandbox.mesh.loft import Loft, LoftClip
from hydrosandbox.mesh.mesh import Mesh
from hydrosandbox.solver.surface import Pose
from hydrosandbox.wrench import Wrench

G_MS2 = 9.80665
"""The acceleration of gravity in m/s2 (design 19.32)."""


class PointLoad(NamedTuple):
    """A load at a point: `value` is a mass in kg or a volume in m3; `at_m` is in body axes at
    the joint angles."""

    name: str
    value: float
    at_m: NDArray[np.float64]


def attitude(roll_rad: float, pitch_rad: float) -> NDArray[np.float64]:
    """The rotation from body axes to NED, with yaw 0: `R_b^n` of `fossen2011` Eq. 2.18.

    Shape (3, 3). Its transpose maps a vector from NED to body axes.
    """
    cr, sr = np.cos(roll_rad), np.sin(roll_rad)
    cp, sp = np.cos(pitch_rad), np.sin(pitch_rad)
    return np.array(
        [
            [cp, sp * sr, sp * cr],
            [0.0, cr, -sr],
            [-sp, cp * sr, cp * cr],
        ]
    )


class RestLoad(NamedTuple):
    """A load at a point of a frame: `value` is a mass in kg or a volume in m3; `at_m` is in
    body axes at zero joint angles; `frame` is the frame that moves it."""

    name: str
    value: float
    at_m: NDArray[np.float64]
    frame: Frame


def point_masses(craft: Craft) -> tuple[RestLoad, ...]:
    """Each `hs.PointMass` of `craft` at its place at zero joint angles, with its frame."""
    return tuple(
        RestLoad(part.name, part.mass_kg, np.asarray(part.position_m, dtype=np.float64),
                 frame_of(part))
        for part in craft.parts
        if isinstance(part, PointMass)
    )


def lofts(craft: Craft, mesh: Mesh) -> tuple[RestLoad, ...]:
    """The volume and the centroid at zero joint angles of each part that has a loft in
    `mesh.lofts`, with its frame. A part with no loft has no buoyancy."""
    return tuple(
        RestLoad(part.name, mesh.lofts[part.name].volume_m3(),
                 mesh.lofts[part.name].centroid_m(), frame_of(part))
        for part in craft.parts
        if isinstance(part, Foil | Strut | Pod) and part.name in mesh.lofts
    )


def masses(craft: Craft, angles: Mapping[Signal, float]) -> tuple[PointLoad, ...]:
    """The masses of `craft`: the rigid body (named `"body"`) at its `cg_m`, then each
    `hs.PointMass` at its place at `angles` (the motion of its frame). A call of design 19.32:
    they add."""
    body = craft.body
    loads = [PointLoad(BODY_NAME, body.mass_kg, np.array(body.cg_m, dtype=np.float64))]
    for load in point_masses(craft):
        loads.append(
            PointLoad(load.name, load.value, _moved(craft, load.frame, load.at_m, angles))
        )
    return tuple(loads)


def volumes(
    craft: Craft, mesh: Mesh, angles: Mapping[Signal, float], pose: Pose | None = None
) -> tuple[PointLoad, ...]:
    """The volume and the centroid of each part that has a loft in `mesh.lofts`, at `angles`.

    `pose` None (unbounded water, `free_surface` `"none"`): a call of design 19.32, each part is
    wet in full. With the pose of the craft against calm water (`solver.surface.Pose`): the
    volume of each loft below the plane and its centroid (`wet_load`; free-surface design 5.4,
    `newman2018` §6.16). A part with no loft has no buoyancy.
    """
    if pose is None:
        return tuple(
            PointLoad(load.name, load.value, _moved(craft, load.frame, load.at_m, angles))
            for load in lofts(craft, mesh)
        )
    tree = frame_tree_of(craft)
    out = []
    for load in lofts(craft, mesh):
        motion = tree.motion(load.frame, angles)
        volume, at = wet_load(mesh.lofts[load.name], load, motion.rotation, motion.position_m,
                              pose)
        out.append(PointLoad(load.name, volume, at))
    return tuple(out)


def wet_load(
    loft: Loft, rest: RestLoad, rotation: Any, position: Any, pose: Pose,
    clip: LoftClip | None = None,
) -> tuple[float, NDArray[np.float64]]:
    """The volume of `loft` below the calm plane and its centroid in body axes, for the frame
    motion `x -> rotation x + position` of the part (the motion at the joint angles) and the
    pose `pose` of the craft (free-surface design 5.4). `rest` is the load of the loft at zero
    joint angles (`lofts`: its volume and centroid). `clip`: the tables of the clip of `loft`
    (`LoftClip.of`) when the caller keeps them (a flight step), or None: they are made when the
    plane crosses the loft.

    The plane is moved into the axes of the loft (`z0 + down . position`, `rotation^T down`), the
    loft is clipped there (`LoftClip.wet`; SOURCE `newman2018` §6.16; GAP: no hydrofoil source
    for a partly wet part, the clip is the general rule) and the centroid is moved back.
    A loft with each point in the water gives `rest` at its moved centroid (the bits of the rule
    of design 19.32); a loft with no point in the water gives the volume 0."""
    rotation = np.asarray(rotation, dtype=np.float64)
    position = np.asarray(position, dtype=np.float64)
    down = np.asarray(pose.down, dtype=np.float64)
    local = Pose(float(pose.z0_m + down @ position), rotation.T @ down)
    depth = local.z0_m + loft.points @ local.down
    if np.all(depth > 0.0):
        return rest.value, rotation @ np.asarray(rest.at_m, dtype=np.float64) + position
    if not np.any(depth > 0.0):
        return 0.0, rotation @ np.asarray(rest.at_m, dtype=np.float64) + position
    volume, centroid = (LoftClip.of(loft) if clip is None else clip).wet(local)
    return volume, rotation @ centroid + position


def weight_wrench(
    loads: Sequence[PointLoad], roll_rad: float, pitch_rad: float
) -> NDArray[np.float64]:
    """The wrench of the weight about the body origin, body axes, shape (6,).

    For each mass `m` at `r`: the force `f = R^T (0, 0, m g)` (`fossen2011` Eq. 4.3) and the
    moment `r x f` (Eq. 4.5). This is the wrench on the craft, not `g(eta)` of Eq. 4.6.
    """
    return _wrench(loads, roll_rad, pitch_rad, G_MS2)


def buoyancy_wrench(
    loads: Sequence[PointLoad], roll_rad: float, pitch_rad: float, density_kgm3: float
) -> NDArray[np.float64]:
    """The wrench of the buoyancy about the body origin, body axes, shape (6,).

    For each volume `V` at `r`: the force `f = R^T (0, 0, -rho g V)` (`fossen2011` Eq. 4.4)
    and the moment `r x f` (Eq. 4.5). This is the wrench on the craft, not `g(eta)` of Eq. 4.6.
    """
    return _wrench(loads, roll_rad, pitch_rad, -density_kgm3 * G_MS2)


def _wrench(
    loads: Sequence[PointLoad], roll_rad: float, pitch_rad: float, factor: float
) -> NDArray[np.float64]:
    down = attitude(roll_rad, pitch_rad).T @ np.array([0.0, 0.0, 1.0])
    out = np.zeros(6)
    for load in loads:
        wrench = Wrench._at(factor * load.value * down, load.at_m)
        out[:3] += wrench.force_n
        out[3:] += wrench.moment_nm
    return out


def _moved(
    craft: Craft, frame: Any, at_m: Any, angles: Mapping[Signal, float]
) -> NDArray[np.float64]:
    pose = frame_tree_of(craft).motion(frame, angles)
    return np.asarray(pose.rotation @ np.asarray(at_m, dtype=np.float64) + pose.position_m)
