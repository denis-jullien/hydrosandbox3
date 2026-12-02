# tests/definition/test_frames.py
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import (
    DuplicateName,
    InvalidDefinition,
    MissingKeys,
    UnitMismatch,
    UnknownKeys,
)

RAKE = hs.Servo("rake", time_constant_s=0.05, limits_rad=(-0.26, 0.26))
YAW = hs.Servo("yaw", time_constant_s=0.05, limits_rad=(-0.35, 0.35))

def test_revolute_joint_follows_the_right_hand_rule():
    tree = hs.FrameTree()
    aft = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    point_in_frame = np.array([-0.02, 0.0, 0.45])       # the body point (-0.85, 0, 0.45) at zero angle
    assert np.allclose(tree.pose(aft).apply(point_in_frame), [-0.85, 0.0, 0.45])
    moved = tree.pose(aft, {RAKE.angle: 0.1}).apply(point_in_frame)
    assert np.allclose(moved, [-0.8049751, 0.0, 0.4497486], atol=1e-7)

def test_chained_joints_and_order():
    tree = hs.FrameTree()
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    yaw = tree.revolute("aft_yaw", parent=rake, at_m=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), angle=YAW.angle)
    assert tree.frames() == (hs.BODY, rake, yaw)
    assert tree.parent(yaw) == rake and tree.joint_signals() == (RAKE.angle, YAW.angle)
    both = tree.pose(yaw, {RAKE.angle: 0.1, YAW.angle: 0.2})
    by_hand = tree.pose(rake, {RAKE.angle: 0.1}).compose(
        hs.Pose(np.array([[np.cos(0.2), -np.sin(0.2), 0], [np.sin(0.2), np.cos(0.2), 0], [0, 0, 1]]), np.zeros(3)))
    assert np.allclose(both.rotation, by_hand.rotation) and np.allclose(both.position_m, by_hand.position_m)
    with pytest.raises(MissingKeys, match="yaw.angle"):
        tree.pose(yaw, {RAKE.angle: 0.1})

def test_tree_errors_and_print():
    tree = hs.FrameTree()
    tree.fixed("mast_top", at_m=(0.2, 0.0, -0.9))
    with pytest.raises(DuplicateName, match="mast_top"):
        tree.fixed("mast_top", at_m=(0.0, 0.0, 0.0))
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.fixed("x", parent=hs.Frame("nowhere"), at_m=(0.0, 0.0, 0.0))
    tree.freeze()
    with pytest.raises(InvalidDefinition, match="frozen"):
        tree.fixed("late", at_m=(0.0, 0.0, 0.0))
    assert "mast_top" in str(tree) and str(tree).splitlines()[0].startswith("body")


SHAFT = hs.Shaft("prop", time_constant_s=0.1, limits_revps=(0.0, 50.0))


def test_revolute_refuses_a_zero_axis_and_a_signal_not_in_rad():
    tree = hs.FrameTree()
    with pytest.raises(InvalidDefinition, match="zero vector"):
        tree.revolute("j", at_m=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 0.0), angle=RAKE.angle)
    with pytest.raises(UnitMismatch, match="prop.speed"):
        tree.revolute("j", at_m=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=SHAFT.speed)
    assert tree.frames() == (hs.BODY,)


def test_revolute_axis_is_normalised():
    tree = hs.FrameTree()
    long = tree.revolute("long", at_m=(0.1, 0.0, 0.0), axis=(0.0, 2.0, 0.0), angle=RAKE.angle)
    unit = tree.revolute("unit", at_m=(0.1, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    a = tree.pose(long, {RAKE.angle: 0.2})
    b = tree.pose(unit, {RAKE.angle: 0.2})
    assert np.allclose(a.rotation, b.rotation, atol=1e-12)
    assert np.allclose(a.position_m, b.position_m, atol=1e-12)


def test_pose_refuses_a_matrix_that_is_not_a_rotation():
    with pytest.raises(InvalidDefinition, match="reflection"):
        hs.Pose(np.diag([1.0, 1.0, -1.0]), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="orthonormal"):
        hs.Pose(np.diag([2.0, 1.0, 1.0]), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="shape"):
        hs.Pose(np.eye(2), np.zeros(3))
    with pytest.raises(InvalidDefinition, match="shape"):
        hs.Pose(np.eye(3), np.zeros(2))


def test_pose_inverse_and_apply_to_many_points():
    tree = hs.FrameTree()
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    yaw = tree.revolute("aft_yaw", parent=rake, at_m=(0.0, 0.1, 0.2), axis=(0.0, 0.0, 1.0), angle=YAW.angle)
    pose = tree.pose(yaw, {RAKE.angle: 0.1, YAW.angle: -0.2})
    loop = pose.inverse().compose(pose)
    assert np.allclose(loop.rotation, np.eye(3), atol=1e-12)
    assert np.allclose(loop.position_m, np.zeros(3), atol=1e-12)
    points = np.array([[1.0, 2.0, 3.0], [0.0, 0.0, 0.0], [-0.5, 0.2, 0.45], [0.3, -0.1, 0.0]])
    moved = pose.apply(points)
    assert moved.shape == (4, 3)
    assert np.allclose(moved[1], pose.position_m, atol=1e-12)
    assert np.allclose(pose.inverse().apply(moved), points, atol=1e-12)


def test_no_mapping_gives_zero_angles_and_an_empty_mapping_is_refused():
    tree = hs.FrameTree()
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    yaw = tree.revolute("aft_yaw", parent=rake, at_m=(0.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0), angle=YAW.angle)
    at_zero = tree.pose(yaw)
    by_value = tree.pose(yaw, {RAKE.angle: 0.0, YAW.angle: 0.0})
    assert np.allclose(at_zero.rotation, np.eye(3), atol=1e-12)
    assert np.allclose(at_zero.rotation, by_value.rotation, atol=1e-12)
    assert np.allclose(at_zero.position_m, [-0.83, 0.0, 0.0], atol=1e-12)
    with pytest.raises(MissingKeys, match="rake.angle, yaw.angle") as caught:
        tree.pose(yaw, {})
    assert caught.value.data["missing"] == ["rake.angle", "yaw.angle"]


def test_missing_angles_are_listed_one_time():
    tree = hs.FrameTree()
    first = tree.revolute("first", at_m=(0.0, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    second = tree.revolute("second", parent=first, at_m=(0.0, 0.0, 0.0), axis=(1.0, 0.0, 0.0), angle=RAKE.angle)
    with pytest.raises(MissingKeys) as caught:
        tree.pose(second, {})
    assert caught.value.data["missing"] == ["rake.angle"]


def test_joint_signal_and_declaration_site_of_a_frame():
    tree = hs.FrameTree()
    mast = tree.fixed("mast", at_m=(0.0, 0.0, -0.5))
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    assert tree.joint_signal(rake) == RAKE.angle
    assert tree.joint_signal(mast) is None and tree.joint_signal(hs.BODY) is None
    assert tree.declared_at(hs.BODY) is None
    assert "test_frames.py:" in str(tree.declared_at(rake)) and tree.declared_at(rake) != tree.declared_at(mast)
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.joint_signal(hs.Frame("nowhere"))
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.declared_at(hs.Frame("nowhere"))


def test_joint_gives_the_public_record_of_a_frame():
    import dataclasses

    from hydrosandbox.definition.frames import Joint

    tree = hs.FrameTree()
    turn = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    mast = tree.fixed("mast", at_m=(0.0, 0.0, -0.5), rotation=turn)
    rake = tree.revolute("aft_rake", parent=mast, at_m=(-0.83, 0.0, 0.0), axis=(0.0, 2.0, 0.0),
                         angle=RAKE.angle, declared_at="boat.json:7")
    assert tree.joint(hs.BODY) is None
    fixed, revolute = tree.joint(mast), tree.joint(rake)
    assert isinstance(fixed, Joint) and isinstance(revolute, Joint)
    assert fixed.kind == "fixed" and fixed.parent == hs.BODY and fixed.rotation == turn
    assert fixed.axis is None and fixed.angle is None and "test_frames.py:" in fixed.declared_at
    assert revolute.kind == "revolute" and revolute.parent == mast and revolute.at_m == (-0.83, 0.0, 0.0)
    assert revolute.axis == (0.0, 1.0, 0.0) and revolute.angle == RAKE.angle
    assert revolute.declared_at == "boat.json:7" == tree.declared_at(rake)
    with pytest.raises(dataclasses.FrozenInstanceError):
        revolute.at_m = (0.0, 0.0, 0.0)  # type: ignore[misc]
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.joint(hs.Frame("nowhere"))


def test_a_unit_axis_is_kept_as_it_is():
    tree = hs.FrameTree()
    first = tree.joint(tree.revolute("a", at_m=(0.0, 0.0, 0.0), axis=(0.1, 0.1, 0.1), angle=RAKE.angle))
    assert first is not None and first.axis is not None
    again = tree.joint(tree.revolute("b", at_m=(0.0, 0.0, 0.0), axis=first.axis, angle=RAKE.angle))
    assert again is not None and again.axis == first.axis
    assert np.isclose(np.linalg.norm(first.axis), 1.0, rtol=0.0, atol=1e-15)


# Added in the fix wave: the tree moves a part; it does not place it (review issue 1).

def test_motion_moves_a_body_point_given_at_zero_joint_angles():
    v = hs.reference_boat()
    rake, yaw = v.part("rake", hs.Servo).angle, v.part("yaw", hs.Servo).angle
    frame = v.part("elevator", hs.Foil).frame
    moved = v.frames.motion(frame, {rake: 0.1, yaw: 0.0}).apply([-0.85, 0.0, 0.45])
    assert np.allclose(moved, [-0.8049751, 0.0, 0.4497486], atol=1e-7)
    still = v.frames.motion(frame, {rake: 0.0, yaw: 0.0})
    assert np.allclose(still.rotation, np.eye(3)) and np.allclose(still.position_m, 0.0)
    unmoved = v.frames.motion(frame)
    assert np.array_equal(unmoved.rotation, np.eye(3)) and np.array_equal(unmoved.position_m, np.zeros(3))
    with pytest.raises(MissingKeys, match="yaw"):
        v.frames.motion(frame, {rake: 0.1})


def test_a_fixed_frame_and_the_body_give_no_motion():
    tree = hs.FrameTree()
    turn = ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    pylon = tree.fixed("pylon", at_m=(-2.0, 0.0, 0.0), rotation=turn)
    arm = tree.revolute("arm", parent=pylon, at_m=(0.5, 0.0, 0.0), axis=(0.0, 0.0, 1.0), angle=RAKE.angle)
    for frame in (hs.BODY, pylon):
        motion = tree.motion(frame, {RAKE.angle: 0.2})
        assert np.allclose(motion.rotation, np.eye(3), atol=1e-15) and np.allclose(motion.position_m, 0.0, atol=1e-15)
    # The arm turns about +z of the pylon (body +z) through its joint point, body (-2, 0.5, 0).
    point = np.array([-2.0, 1.5, 0.0])                         # 1 m to starboard of the joint
    moved = tree.motion(arm, {RAKE.angle: 0.2}).apply(point)
    assert np.allclose(moved, [-2.0 - np.sin(0.2), 0.5 + np.cos(0.2), 0.0], atol=1e-12)
    with pytest.raises(UnknownKeys, match="nowhere"):
        tree.motion(hs.Frame("nowhere"))


# Added in plan 1b, task 2: a joint angle is a real number; True is not 1 rad.

def test_pose_refuses_a_bool_or_a_text_as_an_angle():
    tree = hs.FrameTree()
    rake = tree.revolute("aft_rake", at_m=(-0.83, 0.0, 0.0), axis=(0.0, 1.0, 0.0), angle=RAKE.angle)
    for value in (True, np.bool_(False), "0.1"):
        with pytest.raises(InvalidDefinition, match=r"the angle of rake\.angle is .* \((bool|str)\), give a real number in rad") as caught:
            tree.pose(rake, {RAKE.angle: value})  # pyright: ignore[reportArgumentType]
        assert caught.value.data["frame"] == "aft_rake" and caught.value.data["signal"] == "rake.angle"
    with pytest.raises(InvalidDefinition, match="rake.angle"):
        tree.motion(rake, {RAKE.angle: True})
    assert np.allclose(tree.pose(rake, {RAKE.angle: np.float64(0.1)}).rotation,
                       tree.pose(rake, {RAKE.angle: 0.1}).rotation)


# The lean form of `motion` (host path of the device inputs).

def _craft_trees():
    root = Path(__file__).resolve().parents[2]
    return {"boat": hs.reference_boat().frames,
            "minipoc": hs.Project.load(root / "vessels" / "minipoc" / "project").craft.frames}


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


def test_motion_arrays_of_the_body_and_of_a_fixed_chain_is_the_identity():
    tree = hs.FrameTree()
    pylon = tree.fixed("pylon", at_m=(-2.0, 0.0, 0.0), rotation=((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
    for frame in (hs.BODY, pylon):
        rotation, position = tree.motion_arrays(frame, {RAKE.angle: 0.2})
        assert np.array_equal(rotation, np.eye(3)) and np.array_equal(position, np.zeros(3))
