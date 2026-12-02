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
- Each part with a loft is wet in full, in unbounded water. This is a limit until stage 5
  cuts the struts at the waterline.

This module does not import the solver. It is plain NumPy.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.definition.craft import Craft, frame_tree_of
from hydrosandbox.definition.parts import BODY_NAME, Foil, Pod, PointMass, Strut, frame_of
from hydrosandbox.handles import Frame, Signal
from hydrosandbox.mesh.mesh import Mesh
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
    craft: Craft, mesh: Mesh, angles: Mapping[Signal, float]
) -> tuple[PointLoad, ...]:
    """The volume and the centroid of each part that has a loft in `mesh.lofts`, at `angles`.

    A call of design 19.32: each part is wet in full (a limit until stage 5). A part with no
    loft has no buoyancy.
    """
    return tuple(
        PointLoad(load.name, load.value, _moved(craft, load.frame, load.at_m, angles))
        for load in lofts(craft, mesh)
    )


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
