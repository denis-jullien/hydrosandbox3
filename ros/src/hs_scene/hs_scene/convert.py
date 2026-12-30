"""The scene and the poses of a craft as ROS messages (live desk design 6.1).

- `scene_msg(data)`: the message `CraftScene` of a scene of `hs_scene.build`. Its stamp is 0:
  the node gives the stamp when it sends.
- `transforms(poses, stamp)`: one `TransformStamped` for each frame and each moving surface,
  from `base_link_fsd` (the body axes FSD) to `hs/<name>`. A point `x0` of the frame at zero
  angles is at `R @ x0 + p` in `base_link_fsd`.
"""

from __future__ import annotations

import math
from array import array
from collections.abc import Mapping

import numpy as np
from builtin_interfaces.msg import Time
from geometry_msgs.msg import TransformStamped
from hs_interfaces.msg import (
    CraftScene,
    SceneControl,
    SceneDisplay,
    SceneFrame,
    SceneLattice,
    SceneMesh,
    ScenePropeller,
    SceneRadar,
)
from numpy.typing import NDArray

from hs_scene.build import SceneData

__all__ = ["BODY_FRAME", "PREFIX", "scene_msg", "transforms"]

BODY_FRAME = "base_link_fsd"
"""The parent frame of each transform: the body axes FSD (+x forward, +y starboard, +z down)."""
PREFIX = "hs/"
"""The start of the child frame name of each transform."""


def _vec(values: NDArray[np.float64]) -> list[float]:
    return [float(v) for v in values]


def _array(code: str, values: NDArray[np.generic]) -> array:
    """The values as an `array.array` of the type code of the message field (`"f"` float32,
    `"I"` uint32, `"i"` int32): the form that the generated message keeps, made from the bytes
    with no copy value by value."""
    return array(code, np.ascontiguousarray(values, dtype=np.dtype(code)).tobytes())


def scene_msg(data: SceneData) -> CraftScene:
    """The message `CraftScene` of `data` (module docstring)."""
    lattice = data.lattice
    return CraftScene(
        stamp=Time(), craft_file=data.craft_file, craft_name=data.craft_name,
        shape_id=data.shape_id, mechanism_id=data.mechanism_id, mesh_id=data.mesh_id,
        frames=[SceneFrame(name=f.name, parent=f.parent, kind=f.kind, pivot=_vec(f.pivot),
                           axis=_vec(f.axis), lower_rad=f.lower_rad, upper_rad=f.upper_rad,
                           signal=f.signal) for f in data.frames],
        meshes=[SceneMesh(part=m.part, kind=m.kind, frame=m.frame, points=_array("f", m.points),
                          triangles=_array("I", m.triangles), strip=_array("i", m.strip),
                          ring=_array("i", m.ring))
                for m in data.meshes],
        lattice=SceneLattice(ring_corners=_array("f", lattice.ring_corners),
                             ring_strip=_array("i", lattice.ring_strip),
                             ring_part=_array("i", lattice.ring_part),
                             part_names=list(lattice.part_names),
                             part_frames=list(lattice.part_frames),
                             strip_points=_array("f", lattice.strip_points),
                             strip_ends=_array("f", lattice.strip_ends)),
        controls=[SceneControl(control=c.control, thing=c.thing, kind=c.kind)
                  for c in data.controls],
        radars=[SceneRadar(name=r.name, frame=r.frame, point=_vec(r.point),
                           boresight=_vec(r.boresight)) for r in data.radars],
        propellers=[ScenePropeller(name=p.name, frame=p.frame, centre=_vec(p.centre),
                                   axis=_vec(p.axis), radius_m=p.radius_m)
                    for p in data.propellers],
        displays=[SceneDisplay(uri=d.uri, frame=d.frame, matrix=_vec(d.matrix))
                  for d in data.displays],
    )


def _quaternion(r: NDArray[np.float64]) -> tuple[float, float, float, float]:
    """The unit quaternion (w, x, y, z), w >= 0, of the rotation matrix `r` (Shepperd: the
    largest of the four squares first, so no division by a small number)."""
    trace = r[0, 0] + r[1, 1] + r[2, 2]
    squares = (1.0 + trace, 1.0 + 2.0 * r[0, 0] - trace, 1.0 + 2.0 * r[1, 1] - trace,
               1.0 + 2.0 * r[2, 2] - trace)  # 4 w^2, 4 x^2, 4 y^2, 4 z^2
    k = int(np.argmax(squares))
    s = 2.0 * math.sqrt(squares[k])  # 4 times the largest component
    if k == 0:
        q = (0.25 * s, (r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s)
    elif k == 1:
        q = ((r[2, 1] - r[1, 2]) / s, 0.25 * s, (r[0, 1] + r[1, 0]) / s, (r[0, 2] + r[2, 0]) / s)
    elif k == 2:
        q = ((r[0, 2] - r[2, 0]) / s, (r[0, 1] + r[1, 0]) / s, 0.25 * s, (r[1, 2] + r[2, 1]) / s)
    else:
        q = ((r[1, 0] - r[0, 1]) / s, (r[0, 2] + r[2, 0]) / s, (r[1, 2] + r[2, 1]) / s, 0.25 * s)
    sign = -1.0 if q[0] < 0.0 else 1.0
    w, x, y, z = (sign * float(v) for v in q)
    return w, x, y, z


def transforms(poses: Mapping[str, tuple[NDArray[np.float64], NDArray[np.float64]]],
               stamp: Time) -> list[TransformStamped]:
    """One transform for each pose of `poses` (`hs_scene.build.frame_poses`), in its order, with
    the stamp `stamp` (module docstring)."""
    found = []
    for name, (rotation, position) in poses.items():
        message = TransformStamped()
        message.header.stamp = stamp
        message.header.frame_id = BODY_FRAME
        message.child_frame_id = PREFIX + name
        t = message.transform.translation
        t.x, t.y, t.z = (float(v) for v in position)
        q = message.transform.rotation
        q.w, q.x, q.y, q.z = _quaternion(rotation)
        found.append(message)
    return found
