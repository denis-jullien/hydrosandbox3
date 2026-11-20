# tests/definition/test_frames.py
import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import DuplicateName, InvalidDefinition, MissingKeys, UnknownKeys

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
