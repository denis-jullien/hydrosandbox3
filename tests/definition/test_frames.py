# tests/definition/test_frames.py
"""The frame tree (internal): made by the craft from its joints and mounts (`frame_tree`), with
each place and axis given in the axes of the craft at zero joint angles (design 7.2)."""

import numpy as np
import pytest
from built_crafts import typed_minipoc

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.frames import FrameJoint, FrameTree, Pose, frame_tree
from hydrosandbox.definition.parts import frame_of
from hydrosandbox.errors import InvalidDefinition, MissingKeys, UnknownKeys
from hydrosandbox.handles import BODY, Frame

TURN = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
"""A quarter turn about +z: frame x is parent y."""


def _joint(name, at_m, axis, parent=None, **more):
    return hs.Joint(name, at_m, axis, limits_rad=(-0.35, 0.35), parent=parent, **more)


def _rake_yaw(yaw_at=(-0.83, 0.0, 0.0)):
    rake = _joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0))
    yaw = _joint("yaw", yaw_at, (0.0, 0.0, 1.0), parent=rake)
    return rake, yaw, frame_tree([rake, yaw])


def test_revolute_joint_follows_the_right_hand_rule():
    rake = _joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0))
    tree, aft = frame_tree([rake]), Frame("rake")
    point_in_frame = np.array([-0.02, 0.0, 0.45])       # the body point (-0.85, 0, 0.45) at zero angle
    assert np.allclose(tree.pose(aft).apply(point_in_frame), [-0.85, 0.0, 0.45])
    moved = tree.pose(aft, {rake.angle: 0.1}).apply(point_in_frame)
    assert np.allclose(moved, [-0.8049751, 0.0, 0.4497486], atol=1e-7)


def test_chained_joints_and_order():
    rake_joint, yaw_joint, tree = _rake_yaw()
    rake, yaw = Frame("rake"), Frame("yaw")
    assert tree.frames() == (BODY, rake, yaw)
    assert tree.parent(yaw) == rake and tree.joint_signals() == (rake_joint.angle, yaw_joint.angle)
    both = tree.pose(yaw, {rake_joint.angle: 0.1, yaw_joint.angle: 0.2})
    by_hand = tree.pose(rake, {rake_joint.angle: 0.1}).compose(
        Pose(np.array([[np.cos(0.2), -np.sin(0.2), 0], [np.sin(0.2), np.cos(0.2), 0], [0, 0, 1]]), np.zeros(3)))
    assert np.allclose(both.rotation, by_hand.rotation) and np.allclose(both.position_m, by_hand.position_m)
    with pytest.raises(MissingKeys, match="yaw.angle"):
        tree.pose(yaw, {rake_joint.angle: 0.1})


def test_tree_order_checks_and_print():
    """The tree refuses a frame two times and a parent after its child (the craft gives the
    order); it prints each frame below its parent."""
    _, _, tree = _rake_yaw()
    records = [tree.joint(Frame("rake")), tree.joint(Frame("yaw"))]
    assert all(isinstance(r, FrameJoint) for r in records)
    with pytest.raises(InvalidDefinition, match="frame rake two times"):
        FrameTree([records[0], records[0]])  # type: ignore[list-item]
    with pytest.raises(InvalidDefinition, match="the parent rake of yaw is not before it"):
        FrameTree([records[1], records[0]])  # type: ignore[list-item]
    assert str(tree).splitlines() == [
        "body",
        "  rake: revolute at (-0.83, 0, 0) m, axis (0, 1, 0), angle rake.angle",
        "    yaw: revolute at (0, 0, 0) m, axis (0, 0, 1), angle yaw.angle",
    ]


def test_a_joint_refuses_a_zero_axis_and_a_parent_that_is_not_a_frame():
    with pytest.raises(InvalidDefinition, match="zero vector"):
        _joint("j", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    with pytest.raises(InvalidDefinition, match="parent is Frame, give hs.Joint, hs.Mount or None"):
        _joint("j", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), parent=Frame("nowhere"))


def test_revolute_axis_is_normalised():
    long = _joint("long", (0.1, 0.0, 0.0), (0.0, 2.0, 0.0))
    unit = _joint("unit", (0.1, 0.0, 0.0), (0.0, 1.0, 0.0))
    tree = frame_tree([long, unit])
    a = tree.pose(Frame("long"), {long.angle: 0.2, unit.angle: 0.0})
    b = tree.pose(Frame("unit"), {long.angle: 0.0, unit.angle: 0.2})
    assert np.allclose(a.rotation, b.rotation, atol=1e-12)
    assert np.allclose(a.position_m, b.position_m, atol=1e-12)


def test_pose_refuses_a_matrix_that_is_not_a_rotation():
    with pytest.raises(InvalidDefinition, match="reflection"):
        Pose(np.diag([1.0, 1.0, -1.0]), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="orthonormal"):
        Pose(np.diag([2.0, 1.0, 1.0]), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="shape"):
        Pose(np.eye(2), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="shape"):
        Pose(np.eye(3), np.zeros(2))


def test_pose_inverse_and_apply_to_many_points():
    rake, yaw, tree = _rake_yaw(yaw_at=(-0.83, 0.1, 0.2))
    assert tree.joint(Frame("yaw")).at_m == (0.0, 0.1, 0.2)  # type: ignore[union-attr]
    pose = tree.pose(Frame("yaw"), {rake.angle: 0.1, yaw.angle: -0.2})
    loop = pose.inverse().compose(pose)
    assert np.allclose(loop.rotation, np.eye(3), atol=1e-12)
    assert np.allclose(loop.position_m, np.zeros(3), atol=1e-12)
    points = np.array([[1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [-0.5, 0.2, 0.45], [0.3, -0.1, 0.0]])
    moved = pose.apply(points)
    assert moved.shape == (4, 3)
    assert np.allclose(moved[1], pose.position_m, atol=1e-12)
    assert np.allclose(pose.inverse().apply(moved), points, atol=1e-12)


def test_no_mapping_gives_zero_angles_and_an_empty_mapping_is_refused():
    rake, yaw, tree = _rake_yaw()
    at_zero = tree.pose(Frame("yaw"))
    by_value = tree.pose(Frame("yaw"), {rake.angle: 0.0, yaw.angle: 0.0})
    assert np.allclose(at_zero.rotation, np.eye(3), atol=1e-12)
    assert np.allclose(at_zero.rotation, by_value.rotation, atol=1e-12)
    assert np.allclose(at_zero.position_m, [-0.83, 0.0, 0.0], atol=1e-12)
    with pytest.raises(MissingKeys, match="rake.angle, yaw.angle") as caught:
        tree.pose(Frame("yaw"), {})
    assert caught.value.data["missing"] == ["rake.angle", "yaw.angle"]


def test_missing_angles_are_listed_in_the_order_of_the_chain():
    first = _joint("first", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    second = _joint("second", (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), parent=first)
    tree = frame_tree([first, second])
    with pytest.raises(MissingKeys) as caught:
        tree.pose(Frame("second"), {})
    assert caught.value.data["missing"] == ["first.angle", "second.angle"]


def test_joint_signal_and_declaration_site_of_a_frame():
    mast = hs.Mount("mast", (0.0, 0.0, -0.5))
    rake = _joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0))
    tree = frame_tree([mast, rake])
    assert tree.joint_signal(Frame("rake")) == rake.angle
    assert tree.joint_signal(Frame("mast")) is None and tree.joint_signal(BODY) is None
    assert tree.declared_at(BODY) is None
    assert "test_frames.py:" in str(tree.declared_at(Frame("rake")))
    assert tree.declared_at(Frame("rake")) != tree.declared_at(Frame("mast"))
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.joint_signal(Frame("nowhere"))
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.declared_at(Frame("nowhere"))


def test_joint_gives_the_record_of_a_frame_in_its_parent():
    """A joint on a turned mount, given in the axes of the craft: at (0, -0.83, -0.5) with the
    axis (-2, 0, 0). In the mount (the transpose of the rotation): at (-0.83, 0, 0) with the
    unit axis (0, 1, 0)."""
    import dataclasses

    mast = hs.Mount("mast", (0.0, 0.0, -0.5), TURN)
    rake = _joint("rake", (0.0, -0.83, -0.5), (-2.0, 0.0, 0.0), parent=mast,
                  declared_at="boat.json:7")
    tree = frame_tree([mast, rake])
    assert tree.joint(BODY) is None
    fixed, revolute = tree.joint(Frame("mast")), tree.joint(Frame("rake"))
    assert isinstance(fixed, FrameJoint) and isinstance(revolute, FrameJoint)
    assert fixed.kind == "mount" and fixed.parent == BODY and fixed.rotation == TURN
    assert fixed.axis is None and fixed.angle is None and "test_frames.py:" in fixed.declared_at
    assert revolute.kind == "joint" and revolute.parent == Frame("mast")
    assert revolute.at_m == (-0.83, 0.0, 0.0)
    assert revolute.axis == (0.0, 1.0, 0.0) and revolute.angle == rake.angle
    assert revolute.declared_at == "boat.json:7" == tree.declared_at(Frame("rake"))
    with pytest.raises(dataclasses.FrozenInstanceError):
        revolute.at_m = (0.0, 0.0, 0.0)  # type: ignore[misc]
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.joint(Frame("nowhere"))


def test_a_unit_axis_is_kept_as_it_is():
    a = _joint("a", (0.0, 0.0, 0.0), (0.1, 0.1, 0.1))
    first = frame_tree([a]).joint(Frame("a"))
    assert first is not None and first.axis is not None
    b = _joint("b", (0.0, 0.0, 0.0), first.axis)
    again = frame_tree([b]).joint(Frame("b"))
    assert again is not None and again.axis == first.axis
    assert np.isclose(np.linalg.norm(first.axis), 1.0, rtol=0.0, atol=1e-15)


# Added in the fix wave: the tree moves a part; it does not place it (review issue 1).

def test_motion_moves_a_body_point_given_at_zero_joint_angles():
    v = hs.reference_boat()
    rake, yaw = v.thing("rake", hs.Joint).angle, v.thing("yaw", hs.Joint).angle
    frame = frame_of(v.part("elevator", hs.Foil))
    moved = frame_tree_of(v).motion(frame, {rake: 0.1, yaw: 0.0}).apply([-0.85, 0.0, 0.45])
    assert np.allclose(moved, [-0.8049751, 0.0, 0.4497486], atol=1e-7)
    still = frame_tree_of(v).motion(frame, {rake: 0.0, yaw: 0.0})
    assert np.allclose(still.rotation, np.eye(3)) and np.allclose(still.position_m, 0.0)
    unmoved = frame_tree_of(v).motion(frame)
    assert np.array_equal(unmoved.rotation, np.eye(3)) and np.array_equal(unmoved.position_m, np.zeros(3))
    with pytest.raises(MissingKeys, match="yaw"):
        frame_tree_of(v).motion(frame, {rake: 0.1})


def test_a_mount_and_the_body_give_no_motion():
    """The arm joint is 0.5 m along x of the turned pylon: body (-2, 0.5, 0), axis +z."""
    pylon = hs.Mount("pylon", (-2.0, 0.0, 0.0), TURN)
    arm = _joint("arm", (-2.0, 0.5, 0.0), (0.0, 0.0, 1.0), parent=pylon)
    tree = frame_tree([pylon, arm])
    assert tree.joint(Frame("arm")).at_m == (0.5, 0.0, 0.0)  # type: ignore[union-attr]
    for frame in (BODY, Frame("pylon")):
        motion = tree.motion(frame, {arm.angle: 0.2})
        assert np.allclose(motion.rotation, np.eye(3), atol=1e-15) and np.allclose(motion.position_m, 0.0, atol=1e-15)
    # The arm turns about +z of the pylon (body +z) through its joint point, body (-2, 0.5, 0).
    point = np.array([-2.0, 1.5, 0.0])                         # 1 m to starboard of the joint
    moved = tree.motion(Frame("arm"), {arm.angle: 0.2}).apply(point)
    assert np.allclose(moved, [-2.0 - np.sin(0.2), 0.5 + np.cos(0.2), 0.0], atol=1e-12)
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.motion(Frame("nowhere"))


# Added in plan 1b, task 2: a joint angle is a real number; True is not 1 rad.

def test_pose_refuses_a_bool_or_a_text_as_an_angle():
    rake = _joint("rake", (-0.83, 0.0, 0.0), (0.0, 1.0, 0.0))
    tree, frame = frame_tree([rake]), Frame("rake")
    for value in (True, np.bool_(False), "0.1"):
        with pytest.raises(InvalidDefinition, match=r"the angle of rake\.angle is .* \((bool|str)\), give a real number in rad") as caught:
            tree.pose(frame, {rake.angle: value})  # pyright: ignore[reportArgumentType]
        assert caught.value.data["frame"] == "rake" and caught.value.data["signal"] == "rake.angle"
    with pytest.raises(InvalidDefinition, match="rake.angle"):
        tree.motion(frame, {rake.angle: True})
    assert np.allclose(tree.pose(frame, {rake.angle: np.float64(0.1)}).rotation,
                       tree.pose(frame, {rake.angle: 0.1}).rotation)


# The lean form of `motion` (host path of the device inputs).

def _craft_trees():
    return {"boat": frame_tree_of(hs.reference_boat()),
            "minipoc": frame_tree_of(typed_minipoc()[0])}


@pytest.mark.parametrize("name", ["boat", "minipoc"])
def test_motion_arrays_gives_the_values_of_motion_for_each_frame(name):
    tree = _craft_trees()[name]
    rng = np.random.default_rng(7)
    assert tree.joint_signals()
    # A chain of two revolute joints tests the order of the products.
    chain = [(f, tree.parent(f)) for f in tree.frames() if tree.joint(f) is not None]
    assert any(p is not None and tree.joint(p) is not None for _, p in chain)
    for _ in range(20):
        angles = {signal: float(rng.uniform(-0.25, 0.25)) for signal in tree.joint_signals()}
        for frame in tree.frames():
            pose = tree.motion(frame, angles)
            rotation, position = tree.motion_arrays(frame, angles)
            assert rotation.shape == (3, 3) and position.shape == (3,)
            assert np.max(np.abs(rotation - pose.rotation)) <= 1e-15
            assert np.max(np.abs(position - pose.position_m)) <= 1e-15


def test_motion_arrays_of_the_body_and_of_a_mount_is_the_identity():
    pylon = hs.Mount("pylon", (-2.0, 0.0, 0.0), TURN)
    tree = frame_tree([pylon])
    for frame in (BODY, Frame("pylon")):
        rotation, position = tree.motion_arrays(frame, {})
        assert np.array_equal(rotation, np.eye(3)) and np.array_equal(position, np.zeros(3))


def test_motion_arrays_cache_gives_new_arrays_for_each_call():
    tree = _craft_trees()["minipoc"]
    angles = {signal: 0.1 for signal in tree.joint_signals()}
    frame = next(f for f in tree.frames() if tree.joint_signal(f) is not None)
    first = tree.motion_arrays(frame, angles)
    second = tree.motion_arrays(frame, angles)
    for one, two in zip(first, second, strict=True):
        assert np.array_equal(one, two) and one is not two
    saved = [array.copy() for array in first]
    for array in first:
        array += 1.0
    third = tree.motion_arrays(frame, angles)
    for got, want in zip(third, saved, strict=True):
        assert np.array_equal(got, want)
