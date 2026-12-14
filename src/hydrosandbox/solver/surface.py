"""The pose of the craft against calm water (free-surface design 5.1): geometry, no physics.

Calm water is the plane NED z = 0. The pose of a flow step is the NED z of the body origin
`z0_m` and the down unit vector `down = R^T e_z` in body axes (`R` is the rotation from body
axes to NED). `flight.height` is positive up, so `z0_m = -height`. Yaw does not enter.

- The depth of a body point `x` is `d(x) = z0_m + down . x`: positive in the water.
- The mirror point of `x` is `x - 2 d(x) down`.
- The reflection of a vector `v` is `M v = v - 2 (down . v) down`, `M = I - 2 down down^T`.

The negative image of the vorticity (design 5.2, `young2003` eq. 19-21) uses these three: the
velocity of the image of a set of sources at `x` is `-M v(x~)`, with `x~` the mirror point and
`v` the velocity of the real sources (`solver.reference.image`).

The two engines use this module. It imports NumPy, the list of the settings `FREE_SURFACES`
from `hydrosandbox.mesh.solve` (the layer of `hs.Solve`) and `Kind` of `hydrosandbox.health`
(the kinds of its two health lines). Body axes: +x forward, +y starboard, +z down.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox.health import Kind
from hydrosandbox.mesh.solve import FREE_SURFACES

__all__ = ["FREE_SURFACES", "PRECONDITIONER_LINE", "PRECONDITIONER_MADE_AGAIN_KIND",
           "WAKE_ON_PLANE", "WAKE_ON_PLANE_KIND", "Pose", "depth", "mirror", "pose_from",
           "pose_of", "reflect"]

WAKE_ON_PLANE = ("{count} free wake nodes were above the calm-water plane and were put on the "
                 "plane (rule of free-surface design 5.7, no source)")
"""The health line of a step in which free wake nodes ended above the plane (design 5.7). The
rule (a node above the plane goes on the plane) is numerical and has no source in the corpus:
no source gives a rule for a wake node at the plane. Cost if wrong: the wake near the plane,
so the downwash on an aft foil near the surface, moves."""
WAKE_ON_PLANE_KIND = Kind("wake_on_plane")
"""The kind of `WAKE_ON_PLANE`. Its number is the count of the nodes."""

PRECONDITIONER_LINE = ("preconditioner made again at the pose of the step (the residual was above "
                       "1e-05), step ran again (no source)")
"""The health line of a Warp march step with the image whose solve missed the band: the engine
made the preconditioner again at the pose of the step and ran the step one more time
(`solver.device.step` module docstring; stage 5 decisions, item 4). The line has no number."""
PRECONDITIONER_MADE_AGAIN_KIND = Kind("preconditioner_made_again")
"""The kind of `PRECONDITIONER_LINE`."""



class Pose(NamedTuple):
    """The pose of a flow step against calm water (design 5.1).

    - `z0_m`: the NED z of the body origin, m (`-flight.height`).
    - `down` (3,): the down unit vector `R^T e_z` in body axes.
    """

    z0_m: float
    down: NDArray[np.float64]


def pose_of(height_m: float, roll_rad: float, pitch_rad: float) -> Pose:
    """The pose at the height `height_m` of the body origin above calm water (positive up; a
    negative height puts the origin under the water) and the roll and the pitch in rad.

    `down` is the last row of `R_b^n` of `fossen2011` Eq. 2.18 (zyx Euler angles):
    `(-sin(pitch), cos(pitch) sin(roll), cos(pitch) cos(roll))`. Yaw does not enter."""
    sr, cr = np.sin(roll_rad), np.cos(roll_rad)
    sp, cp = np.sin(pitch_rad), np.cos(pitch_rad)
    return Pose(-float(height_m), np.array([-sp, cp * sr, cp * cr], dtype=np.float64))


def pose_from(position_ned: ArrayLike, attitude_q: ArrayLike) -> Pose:
    """The pose of a state: the NED position of the body origin (3,), m, and the unit quaternion
    `(eta, e1, e2, e3)` from body axes to NED (4,).

    `down` is the last row of the rotation of `fossen2011` Eq. 2.58 (`sim.body.rotation`):
    `(2 (e1 e3 - e2 eta), 2 (e2 e3 + e1 eta), 1 - 2 (e1^2 + e2^2))`. Yaw does not enter."""
    position = np.asarray(position_ned, dtype=np.float64).reshape(3)
    eta, e1, e2, e3 = np.asarray(attitude_q, dtype=np.float64).reshape(4)
    down = np.array([2 * (e1 * e3 - e2 * eta), 2 * (e2 * e3 + e1 * eta),
                     1 - 2 * (e1**2 + e2**2)], dtype=np.float64)
    return Pose(float(position[2]), down)


def depth(pose: Pose, points: ArrayLike) -> NDArray[np.float64]:
    """The depth `z0_m + down . x` of each body point of `points` (..., 3), m: (...). Positive
    in the water."""
    p = np.asarray(points, dtype=np.float64)
    return pose.z0_m + p @ pose.down


def mirror(pose: Pose, points: ArrayLike) -> NDArray[np.float64]:
    """The mirror point `x - 2 d(x) down` of each body point of `points` (..., 3) about the
    plane: (..., 3)."""
    p = np.asarray(points, dtype=np.float64)
    return p - (2.0 * depth(pose, p))[..., None] * pose.down


def reflect(pose: Pose, vectors: ArrayLike) -> NDArray[np.float64]:
    """The reflection `M v = v - 2 (down . v) down` of each vector of `vectors` (..., 3) in body
    axes: (..., 3). A vector along the plane keeps its direction; a vector along `down` turns
    over."""
    v = np.asarray(vectors, dtype=np.float64)
    return v - (2.0 * (v @ pose.down))[..., None] * pose.down
