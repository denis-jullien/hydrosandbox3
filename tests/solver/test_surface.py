"""The pose of the craft against calm water (free-surface design 5.1): `solver.surface`."""

import math

import numpy as np
import pytest

from hydrosandbox.sim.body import quaternion, rotation
from hydrosandbox.sim.statics import attitude
from hydrosandbox.solver.surface import (
    FREE_SURFACES,
    Pose,
    depth,
    mirror,
    pose_from,
    pose_of,
    reflect,
)

E_Z = np.array([0.0, 0.0, 1.0])


def test_mirror_and_depth_of_a_tilted_pose():
    pose = pose_of(height_m=0.4, roll_rad=math.radians(30), pitch_rad=math.radians(10))
    p = np.array([[0.1, -0.2, 0.7]])
    assert np.allclose(depth(pose, mirror(pose, p)), -depth(pose, p), atol=1e-15)
    assert np.allclose(mirror(pose, mirror(pose, p)), p, atol=1e-15)


def test_the_free_surface_settings():
    assert FREE_SURFACES == ("none", "image", "wave")


@pytest.mark.parametrize("angles_deg", [(0.0, 0.0), (30.0, 10.0), (-12.0, -25.0)])
def test_pose_of_gives_the_down_vector_of_the_statics(angles_deg):
    roll, pitch = (math.radians(a) for a in angles_deg)
    pose = pose_of(height_m=0.35, roll_rad=roll, pitch_rad=pitch)
    assert isinstance(pose, Pose)
    assert pose.z0_m == -0.35
    np.testing.assert_allclose(pose.down, attitude(roll, pitch).T @ E_Z, rtol=0, atol=1e-15)
    assert abs(np.linalg.norm(pose.down) - 1.0) < 1e-15


def test_pose_of_takes_a_body_origin_under_the_water():
    assert pose_of(height_m=-1.55, roll_rad=0.0, pitch_rad=0.0).z0_m == 1.55


def test_pose_from_a_state_has_no_yaw_in_it():
    q = quaternion(math.radians(20), math.radians(-7), math.radians(115))
    pose = pose_from((3.0, -4.0, -0.42), q)
    assert pose.z0_m == -0.42
    np.testing.assert_allclose(pose.down, rotation(q).T @ E_Z, rtol=0, atol=1e-15)
    level = pose_of(0.42, math.radians(20), math.radians(-7))
    np.testing.assert_allclose(pose.down, level.down, rtol=0, atol=1e-15)


def test_depth_is_positive_in_the_water_and_the_reflection_is_the_mirror_of_a_vector():
    pose = pose_of(height_m=0.5, roll_rad=0.0, pitch_rad=0.0)
    points = np.array([[0.0, 0.0, 0.0], [1.0, 2.0, 0.5], [0.0, 0.0, 0.8]])
    np.testing.assert_allclose(depth(pose, points), [-0.5, 0.0, 0.3], rtol=0, atol=1e-15)
    np.testing.assert_allclose(mirror(pose, points)[2], [0.0, 0.0, 0.2], atol=1e-15)
    np.testing.assert_array_equal(reflect(pose, [[1.0, 2.0, 3.0]]), [[1.0, 2.0, -3.0]])
    tilted = pose_of(height_m=0.5, roll_rad=0.3, pitch_rad=-0.2)
    a, b = points[1], points[2]
    np.testing.assert_allclose(reflect(tilted, [b - a])[0],
                               mirror(tilted, [b])[0] - mirror(tilted, [a])[0], atol=1e-15)
