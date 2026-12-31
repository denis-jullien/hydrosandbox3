"""Frame tree: where each frame is, relative to the body, as a function of the joint angles.

The craft makes the tree from its joints and mounts (`frame_tree`); the tree is internal and
frozen (no builder). A frame has one parent. The root is `BODY`. Inside the tree each frame has a
record (`FrameJoint`) that places it in its parent:

- a mount: a point `at_m` in the parent and a constant rotation;
- a joint: a point `at_m` in the parent and a rotation by the angle of its signal about a unit
  axis, by the right-hand rule. At zero angle the frame axes are the parent axes.

The user gives the place and the axis of a joint and the place of a mount in the axes of the
craft file at zero joint angles (design 7.2); the craft turns them to body axes
(`hydrosandbox.definition.axes`), and `frame_tree` computes the place and the axis in the parent
from the turned joints and mounts.

A pose maps coordinates of a frame to coordinates of its parent: `x_parent = R x + p`.
`FrameTree.pose(frame)` composes the records from the body down to the frame, so it maps frame
coordinates to body coordinates.

The tree MOVES the parts; it does not place them. The coordinates of a part are in body axes at
zero joint angles (`hydrosandbox.definition.parts`, "Part coordinates"). `FrameTree.motion`
gives the pose that moves such a point to its place at given joint angles:
`motion(frame, q) = pose(frame, q) o pose(frame, 0)^-1`. A mount gives no motion.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Self, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._checks import is_real
from hydrosandbox.definition.parts import IDENTITY, Joint, Mat3, Mount, Vec3, rotation_error
from hydrosandbox.errors import InvalidDefinition, MissingKeys, UnknownKeys, nearest
from hydrosandbox.handles import BODY, Frame, Signal
from hydrosandbox.units import angle_rad

_UNIT_TOL = 4.0 * float(np.finfo(np.float64).eps)
"""An axis with a length this near to 1 is a unit vector already: the tree keeps it as it is,
so that an axis read back from a document does not change in its last bit."""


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
        problem = rotation_error(rotation)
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


_IDENTITY = np.eye(3)
_IDENTITY.setflags(write=False)


def _rodrigues(axis: NDArray[np.float64], angle: float) -> NDArray[np.float64]:
    """Rotation by `angle` about the unit `axis`, right-hand rule: I + sin K + (1 - cos) K^2."""
    k = _spin(axis)
    return _turned(k, k @ k, angle)


def _spin(axis: NDArray[np.float64]) -> NDArray[np.float64]:
    """The matrix `K` of the cross product with `axis`: `K v = axis x v`."""
    x, y, z = axis
    return np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])


def _turned(k: NDArray[np.float64], square: NDArray[np.float64], angle: float
            ) -> NDArray[np.float64]:
    """`I + sin K + (1 - cos) K^2`."""
    return _IDENTITY + math.sin(angle) * k + (1.0 - math.cos(angle)) * square


def _show(vector: Vec3) -> str:
    return "(" + ", ".join(f"{value:g}" for value in vector) + ")"


@dataclass(frozen=True)
class FrameJoint:
    """How a frame sits in its parent: the record that `FrameTree.joint` gives (internal; not
    exported, ruling T16).

    The record of a mount has `axis` and `angle` None and a constant `rotation`. The record of a
    joint has a unit `axis` in the parent axes and an `angle` signal; its `rotation` is the
    identity (the pose at zero angle). `at_m` is in the parent axes.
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
        """`"mount"` (a fixed frame) or `"joint"` (a revolute joint): the words of `describe`."""
        return "mount" if self.axis is None else "joint"

    def pose(self, angle: float) -> Pose:
        if self.axis is None:
            return Pose(np.array(self.rotation), np.array(self.at_m))
        return Pose(_rodrigues(np.array(self.axis), angle), np.array(self.at_m))

    def text(self) -> str:
        at = _show(self.at_m)
        if self.axis is None:
            if self.rotation == IDENTITY:
                return f"{self.frame}: fixed at {at} m"
            rows = ", ".join(_show(row) for row in self.rotation)
            return f"{self.frame}: fixed at {at} m, rotation ({rows})"
        return f"{self.frame}: revolute at {at} m, axis {_show(self.axis)}, angle {self.angle}"


_MotionChain = tuple[
    tuple[tuple[Signal | None, NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]], ...],
    NDArray[np.float64],
    NDArray[np.float64],
]


class FrameTree:
    """The frames of a craft and their records. `BODY` is the root. The craft makes it
    (`frame_tree`); it has no builder and does not change.

    The tree keeps the order of its records (ruling T9: the order of the commands, then the
    rest), so a parent comes before its children. The tree moves the parts and does not place
    them: part coordinates are in body axes at zero joint angles. `motion(frame, angles)` moves
    a point of a part on `frame`.
    """

    def __init__(self, records: Sequence[FrameJoint] = ()) -> None:
        joints: dict[Frame, FrameJoint] = {}
        for record in records:
            if record.frame == BODY or record.frame in joints:
                raise InvalidDefinition(
                    f"frame tree: frame {record.frame} two times",
                    data={"frame": str(record.frame)},
                )
            if record.parent != BODY and record.parent not in joints:
                raise InvalidDefinition(
                    f"frame tree: the parent {record.parent} of {record.frame} is not before it",
                    data={"frame": str(record.frame), "parent": str(record.parent)},
                )
            joints[record.frame] = record
        self._joints: dict[Frame, FrameJoint] = joints
        self._chains: dict[Frame, _MotionChain] = {}
        self._motions: dict[
            Frame, tuple[tuple[float, ...], NDArray[np.float64], NDArray[np.float64]]] = {}

    # Reading

    def frames(self) -> tuple[Frame, ...]:
        """All frames: `BODY` first, then in the order of the tree (parents before children)."""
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

    def joint(self, frame: Frame) -> FrameJoint | None:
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
        chain: list[FrameJoint] = []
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

        The last result of each frame is kept, and each call gives new arrays: one flight step
        asks for the same angles two times (the inputs of the engine and the loads of the host).
        """
        steps, inverse_rotation, rest_position = self._motion_chain(frame)
        turned = tuple([angles[step[0]] for step in steps if step[0] is not None])
        kept = self._motions.get(frame)
        if kept is not None and kept[0] == turned:
            return kept[1].copy(), kept[2].copy()
        rotation, position = np.eye(3), np.zeros(3)
        for signal, turn, square, at in steps:
            if signal is not None:
                turn = _turned(turn, square, angles[signal])
            position = rotation @ at + position
            rotation = rotation @ turn
        position = rotation @ -(inverse_rotation @ rest_position) + position
        rotation = rotation @ inverse_rotation
        self._motions[frame] = (turned, rotation, position)
        return rotation.copy(), position.copy()

    def _motion_chain(self, frame: Frame) -> _MotionChain:
        """The parts of `motion_arrays` that do not depend on the angles, made one time for each
        frame (the tree does not change): for each joint from the body to `frame` the angle
        signal (None for a mount), `K` of `_spin` and its square (for a mount: its constant turn,
        two times) and the place;
        then the transposed rotation and the place of the frame at zero angles."""
        made = self._chains.get(frame)
        if made is not None:
            return made
        chain: list[FrameJoint] = []
        current = frame
        while current != BODY:
            joint = self._joint(current)
            chain.append(joint)
            current = joint.parent
        steps = []
        rest_rotation, rest_position = np.eye(3), np.zeros(3)
        for joint in reversed(chain):
            at = np.array(joint.at_m)
            if joint.axis is None:
                turn = np.array(joint.rotation)
                steps.append((None, turn, turn, at))
                rest_turn = turn
            else:
                k = _spin(np.array(joint.axis))
                steps.append((cast(Signal, joint.angle), k, k @ k, at))
                rest_turn = np.eye(3)
            rest_position = rest_rotation @ at + rest_position
            rest_rotation = rest_rotation @ rest_turn
        made = (tuple(steps), rest_rotation.T, rest_position)
        self._chains[frame] = made
        return made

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

    def _joint(self, frame: Frame) -> FrameJoint:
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


def frame_tree(items: Sequence[Joint | Mount]) -> FrameTree:
    """The frame tree of the joints and mounts `items`, in this order (a parent before its
    child; the craft gives the order of ruling T9).

    A joint and a mount give their place (and a joint its axis) in body axes at zero joint
    angles; the record holds them in the parent. The rest rotation of the parent chain is the
    product of the rotations of its mounts (a joint has none at zero angle). When it turns
    nothing, the place in the parent is `at_m - parent.at_m` (component by component: equal
    places give exactly +0.0, also -0.0 and +0.0) and the axis is the given axis. Else the place is
    `R^T (at_m - parent.at_m)` and the axis `R^T axis`, with `R` that rest rotation. A root item
    keeps its `at_m` as it is. The tree keeps an axis of length 1 within 4 eps as it is, else it
    divides it by its length.
    """
    turns: dict[str, NDArray[np.float64] | None] = {}
    records: list[FrameJoint] = []
    for item in items:
        parent = item.parent
        turn: NDArray[np.float64] | None = None
        if parent is None:
            parent_frame, at = BODY, item.at_m
        else:
            parent_frame, turn = Frame(parent.name), turns[parent.name]
            if turn is None:
                at = (  # + 0.0: a child at -0.0 under a parent at +0.0 gives +0.0
                    (item.at_m[0] - parent.at_m[0]) + 0.0,
                    (item.at_m[1] - parent.at_m[1]) + 0.0,
                    (item.at_m[2] - parent.at_m[2]) + 0.0,
                )
            else:
                at = _vec(turn.T @ (np.array(item.at_m) - np.array(parent.at_m)))
        frame = Frame(item.name)
        if isinstance(item, Mount):
            rotation = IDENTITY if item.rotation is None else item.rotation
            own = turn
            if rotation != IDENTITY:
                matrix = np.array(rotation)
                own = matrix if turn is None else turn @ matrix
            records.append(FrameJoint(frame, parent_frame, at, rotation, None, None,
                                      item.declared_at))
        else:
            direction = item.axis if turn is None else _vec(turn.T @ np.array(item.axis))
            length = math.hypot(*direction)
            unit: Vec3 = direction
            if abs(length - 1.0) > _UNIT_TOL:
                unit = (direction[0] / length, direction[1] / length, direction[2] / length)
            records.append(FrameJoint(frame, parent_frame, at, IDENTITY, unit, item.angle,
                                      item.declared_at))
            own = turn
        turns[item.name] = own
    return FrameTree(records)


def _vec(values: NDArray[np.float64]) -> Vec3:
    return (float(values[0]), float(values[1]), float(values[2]))
