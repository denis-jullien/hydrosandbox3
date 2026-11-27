"""Frame tree: where each frame is, relative to the body, as a function of the joint angles.

A frame has one parent. The root is `BODY`. A joint places a frame in its parent:

- a fixed joint: a point `at_m` in the parent and a constant rotation;
- a revolute joint: a point `at_m` in the parent and a rotation by the angle of a signal about
  a unit axis, by the right-hand rule. At zero angle the frame axes are the parent axes.

A pose maps coordinates of a frame to coordinates of its parent: `x_parent = R x + p`.
`FrameTree.pose(frame)` composes the joints from the body down to the frame, so it maps frame
coordinates to body coordinates.

The tree MOVES the parts; it does not place them. The coordinates of a part are in body axes at
zero joint angles (`hydrosandbox.definition.parts`, "Part coordinates"). `FrameTree.motion`
gives the pose that moves such a point to its place at given joint angles:
`motion(frame, q) = pose(frame, q) o pose(frame, 0)^-1`. A fixed joint gives no motion.

The tree is a builder. The vessel freezes it; after that it refuses new frames.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Self, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import (
    check_direction,
    check_items,
    check_name,
    check_vec3,
    check_wired,
    is_real,
    refused,
)
from hydrosandbox._site import caller_site
from hydrosandbox.definition.parts import Mat3, Vec3
from hydrosandbox.errors import DuplicateName, InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.units import angle_rad

_ROTATION_TOL = 1e-9
"""Largest term of `R^T R - I` that a rotation matrix can have."""

_UNIT_TOL = 4.0 * float(np.finfo(np.float64).eps)
"""An axis with a length this near to 1 is a unit vector already: the tree keeps it as it is,
so that an axis read back from a document does not change in its last bit."""


def _rotation_error(matrix: NDArray[np.float64]) -> str | None:
    """Why `matrix` is not a proper rotation, or None if it is one."""
    if matrix.shape != (3, 3):
        return f"has the shape {matrix.shape}, give (3, 3)"
    if not np.all(np.isfinite(matrix)):
        return "has a term that is not finite"
    deviation = float(np.max(np.abs(matrix.T @ matrix - np.eye(3))))
    if deviation > _ROTATION_TOL:
        return f"is not orthonormal (largest term of R^T R - I is {deviation:g})"
    if np.linalg.det(matrix) < 0.0:
        return "has determinant -1: it is a reflection"
    return None


def _read_only(values: ArrayLike) -> NDArray[np.float64]:
    array = np.array(values, dtype=np.float64)
    array.setflags(write=False)
    return array


@dataclass(frozen=True, eq=False)
class Pose:
    """A rigid placement: it maps coordinates of a frame to coordinates of its parent.

    `x_parent = rotation @ x + position_m`. The arrays are read-only copies. A pose is a
    computed value: it compares and hashes by identity.
    """

    rotation: NDArray[np.float64]
    position_m: NDArray[np.float64]

    def __post_init__(self) -> None:
        rotation = _read_only(self.rotation)
        problem = _rotation_error(rotation)
        if problem is not None:
            raise InvalidDefinition(f"pose: rotation {problem}", data={"field": "rotation"})
        position = _read_only(self.position_m)
        if position.shape != (3,) or not np.all(np.isfinite(position)):
            raise InvalidDefinition(
                f"pose: position_m has the shape {position.shape}, give 3 finite numbers",
                data={"field": "position_m"},
            )
        object.__setattr__(self, "rotation", rotation)
        object.__setattr__(self, "position_m", position)

    @classmethod
    def identity(cls) -> Self:
        """The pose that changes nothing."""
        return cls(np.eye(3), np.zeros(3))

    def compose(self, other: Pose) -> Pose:
        """`other` (child to this frame) then this pose (this frame to its parent)."""
        return Pose(
            self.rotation @ other.rotation, self.rotation @ other.position_m + self.position_m
        )

    def apply(self, points: ArrayLike) -> NDArray[np.float64]:
        """The points, given in this frame, in the parent frame. Shape `(3,)` or `(n, 3)`."""
        array = np.asarray(points, dtype=np.float64)
        if array.ndim == 0 or array.shape[-1] != 3:
            raise InvalidDefinition(
                f"pose: points have the shape {array.shape}, give (3,) or (n, 3)",
                data={"shape": array.shape},
            )
        return array @ self.rotation.T + self.position_m

    def inverse(self) -> Pose:
        """The pose that maps parent coordinates back to this frame."""
        return Pose(self.rotation.T, -(self.rotation.T @ self.position_m))


def _angle(frame: Frame, signal: Signal, value: object) -> float:
    """A joint angle given to `FrameTree.pose`, as a float. A `bool` and a text are refused."""
    if not is_real(value):
        raise InvalidDefinition(
            f"the pose of frame {frame}: the angle of {signal} is {value!r} "
            f"({type(value).__name__}), give a real number in rad",
            data={"frame": str(frame), "signal": str(signal), "type": type(value).__name__},
        )
    return float(cast(float, value))


def _rodrigues(axis: NDArray[np.float64], angle: float) -> NDArray[np.float64]:
    """Rotation by `angle` about the unit `axis`, right-hand rule: I + sin K + (1 - cos) K^2."""
    x, y, z = axis
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


_IDENTITY: Mat3 = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _show(vector: Vec3) -> str:
    return "(" + ", ".join(f"{value:g}" for value in vector) + ")"


@dataclass(frozen=True)
class Joint:
    """How a frame sits in its parent: the record that `FrameTree.joint` gives.

    A fixed joint has `axis` and `angle` None and a constant `rotation`. A revolute joint has a
    unit `axis` and an `angle` signal; its `rotation` is the identity (the pose at zero angle).
    """

    frame: Frame
    parent: Frame
    at_m: Vec3
    rotation: Mat3
    axis: Vec3 | None
    angle: Signal | None
    declared_at: str = field(compare=False, repr=False)

    @property
    def kind(self) -> str:
        """`"fixed"` or `"revolute"`."""
        return "fixed" if self.axis is None else "revolute"

    def pose(self, angle: float) -> Pose:
        if self.axis is None:
            return Pose(np.array(self.rotation), np.array(self.at_m))
        return Pose(_rodrigues(np.array(self.axis), angle), np.array(self.at_m))

    def text(self) -> str:
        at = _show(self.at_m)
        if self.axis is None:
            if self.rotation == _IDENTITY:
                return f"{self.frame}: fixed at {at} m"
            rows = ", ".join(_show(row) for row in self.rotation)
            return f"{self.frame}: fixed at {at} m, rotation ({rows})"
        return f"{self.frame}: revolute at {at} m, axis {_show(self.axis)}, angle {self.angle}"


class FrameTree:
    """The frames of a craft and their joints. `BODY` is the root.

    Add a frame with `fixed` or `revolute`; the parent must already be in the tree. The tree
    keeps the order of declaration, so a parent comes before its children.

    The tree moves the parts and does not place them: part coordinates are in body axes at zero
    joint angles. `motion(frame, angles)` moves a point of a part on `frame`.
    """

    def __init__(self) -> None:
        self._joints: dict[Frame, Joint] = {}
        self._frozen: bool = False

    # Building

    def fixed(
        self,
        name: str,
        *,
        parent: Frame = BODY,
        at_m: Vec3,
        rotation: Mat3 | None = None,
        declared_at: str | None = None,
    ) -> Frame:
        """Add a frame at `at_m` in `parent`, turned by a constant `rotation` (frame to parent).

        `declared_at` is the declaration site; None gives the line of the caller.
        """
        site = caller_site() if declared_at is None else declared_at
        owner = self._check_new(name, parent, site)
        at = check_vec3(owner, "at_m", at_m, site)
        matrix = _IDENTITY if rotation is None else self._rotation(owner, rotation, site)
        return self._add(Joint(Frame(name), parent, at, matrix, None, None, site))

    def revolute(
        self,
        name: str,
        *,
        parent: Frame = BODY,
        at_m: Vec3,
        axis: Vec3,
        angle: Signal,
        declared_at: str | None = None,
    ) -> Frame:
        """Add a frame at `at_m` in `parent` that turns by `angle` about `axis` (right-hand rule).

        `axis` is in the parent axes; the tree keeps it as a unit vector. `angle` must be a
        signal in rad. `declared_at` is the declaration site; None gives the line of the caller.
        """
        site = caller_site() if declared_at is None else declared_at
        owner = self._check_new(name, parent, site)
        at = check_vec3(owner, "at_m", at_m, site)
        direction = check_direction(owner, "axis", axis, site)
        length = math.hypot(*direction)
        unit: Vec3 = direction
        if abs(length - 1.0) > _UNIT_TOL:
            unit = (direction[0] / length, direction[1] / length, direction[2] / length)
        check_wired(owner, angle, "rad", site)
        return self._add(Joint(Frame(name), parent, at, _IDENTITY, unit, angle, site))

    def freeze(self) -> None:
        """Refuse new frames from now on."""
        self._frozen = True

    @property
    def frozen(self) -> bool:
        """True after `freeze`."""
        return self._frozen

    # Reading

    def frames(self) -> tuple[Frame, ...]:
        """All frames: `BODY` first, then in the order of declaration (parents before children)."""
        return (BODY, *self._joints)

    def parent(self, frame: Frame) -> Frame | None:
        """The parent of `frame`; None for `BODY`."""
        if frame == BODY:
            return None
        return self._joint(frame).parent

    def joint_signals(self) -> tuple[Signal, ...]:
        """The angle signals of the revolute joints, in frame order, each one time."""
        signals = (joint.angle for joint in self._joints.values() if joint.angle is not None)
        return tuple(dict.fromkeys(signals))

    def joint_signal(self, frame: Frame) -> Signal | None:
        """The angle signal of the joint of `frame`; None for `BODY` and for a fixed joint."""
        if frame == BODY:
            return None
        return self._joint(frame).angle

    def joint(self, frame: Frame) -> Joint | None:
        """The joint record of `frame`; None for `BODY`."""
        if frame == BODY:
            return None
        return self._joint(frame)

    def declared_at(self, frame: Frame) -> str | None:
        """The declaration site of the joint of `frame`; None for `BODY`."""
        if frame == BODY:
            return None
        return self._joint(frame).declared_at

    def pose(self, frame: Frame, angles: Mapping[Signal, float] | None = None) -> Pose:
        """The pose of `frame` in the body: it maps frame coordinates to body coordinates.

        With `angles` None, each joint angle is 0. With a mapping, it must give the angle of
        each revolute joint between the body and `frame`, as a real number in rad (a `bool` or
        a text is refused: `True` is not 1 rad); other keys are not read.
        """
        chain: list[Joint] = []
        current = frame
        while current != BODY:
            joint = self._joint(current)
            chain.append(joint)
            current = joint.parent
        chain.reverse()
        if angles is not None:
            missing = list(
                dict.fromkeys(
                    str(joint.angle)
                    for joint in chain
                    if joint.angle is not None and joint.angle not in angles
                )
            )
            if missing:
                raise MissingKeys(
                    f"the pose of frame {frame} needs the angle of {', '.join(missing)}",
                    data={"frame": str(frame), "missing": missing},
                )
        result = Pose.identity()
        for joint in chain:
            value = 0.0
            if joint.angle is not None and angles is not None:
                value = angle_rad(_angle(frame, joint.angle, angles[joint.angle]), str(joint.angle))
            result = result.compose(joint.pose(value))
        return result

    def motion(self, frame: Frame, angles: Mapping[Signal, float] | None = None) -> Pose:
        """The pose that moves a point of a part on `frame` from its place at zero joint angles
        (body axes) to its place at `angles` (body axes).

        `motion(frame, angles) = pose(frame, angles) o pose(frame, None)^-1`. With `angles` None
        the result is the identity. A chain of fixed joints gives the identity too. `angles`
        follows the rules of `pose`.
        """
        moved = self.pose(frame, angles)
        if angles is None:
            return Pose.identity()
        return moved.compose(self.pose(frame).inverse())

    def motion_arrays(
        self, frame: Frame, angles: Mapping[Signal, float]
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The rotation (3, 3) and the position (3,) of `motion(frame, angles)`, as plain arrays.

        The products are the same as in `motion`, in the same order, so the values are the same.
        No `Pose` record is made and no check is done: the caller has checked the angles (a
        real number in rad for each revolute joint on the chain of `frame`; a missing one
        raises `KeyError`). For `BODY` the result is the identity and zeros.
        """
        chain: list[Joint] = []
        current = frame
        while current != BODY:
            joint = self._joint(current)
            chain.append(joint)
            current = joint.parent
        rotation, position = np.eye(3), np.zeros(3)
        rest_rotation, rest_position = np.eye(3), np.zeros(3)
        for joint in reversed(chain):
            if joint.axis is None:
                turn = np.array(joint.rotation)
                rest_turn = turn
            else:
                axis = np.array(joint.axis)
                turn = _rodrigues(axis, angles[cast(Signal, joint.angle)])
                rest_turn = np.eye(3)
            at = np.array(joint.at_m)
            position = rotation @ at + position
            rotation = rotation @ turn
            rest_position = rest_rotation @ at + rest_position
            rest_rotation = rest_rotation @ rest_turn
        inverse_rotation = rest_rotation.T
        return (
            rotation @ inverse_rotation,
            rotation @ -(inverse_rotation @ rest_position) + position,
        )

    def __str__(self) -> str:
        lines = [str(BODY)]

        def children(parent: Frame, depth: int) -> None:
            for joint in self._joints.values():
                if joint.parent == parent:
                    lines.append("  " * depth + joint.text())
                    children(joint.frame, depth + 1)

        children(BODY, 1)
        return "\n".join(lines)

    # Checks

    def _joint(self, frame: Frame) -> Joint:
        joint = self._joints.get(frame)
        if joint is None:
            raise self._unknown(frame, None)
        return joint

    def _unknown(self, frame: Frame, site: str | None) -> UnknownKeys:
        known = [str(known) for known in self.frames()]
        near = nearest(str(frame), known)
        hint = f"; did you mean {near}?" if near is not None else ""
        where = f", declared at {site}" if site is not None else ""
        data: dict[str, object] = {"unknown": [str(frame)], "known": known}
        if site is not None:
            data["site"] = site
        return UnknownKeys(f"frame {frame} is not in the tree{where}{hint}", data=data)

    def _check_new(self, name: str, parent: object, site: str) -> str:
        if self._frozen:
            raise InvalidDefinition(
                f"the frame tree is frozen: frame {name!r} is refused, declared at {site}",
                data={"name": name, "site": site},
            )
        check_name("frame", name, site)
        owner = f"frame {name!r}"
        if not isinstance(parent, Frame):
            raise refused(
                owner, f"parent is {type(parent).__name__}, give a Frame", site, field="parent"
            )
        frame = Frame(name)
        if frame == BODY or frame in self._joints:
            first = "the root" if frame == BODY else self._joints[frame].declared_at
            raise DuplicateName(
                f"frame {name!r} is already in the tree ({first}), declared again at {site}",
                data={"name": name, "first": first, "site": site},
            )
        if parent != BODY and parent not in self._joints:
            raise self._unknown(parent, site)
        return owner

    def _rotation(self, owner: str, rotation: object, site: str) -> Mat3:
        rows = check_items(owner, "rotation", rotation, 3, site)
        matrix: Mat3 = (
            check_vec3(owner, "rotation", rows[0], site),
            check_vec3(owner, "rotation", rows[1], site),
            check_vec3(owner, "rotation", rows[2], site),
        )
        problem = _rotation_error(np.array(matrix))
        if problem is not None:
            raise refused(owner, f"rotation {problem}", site, field="rotation", rotation=matrix)
        return matrix

    def _add(self, joint: Joint) -> Frame:
        self._joints[joint.frame] = joint
        return joint.frame
