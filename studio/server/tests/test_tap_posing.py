"""The posing of the tap (design 6.2, 7.1 and 8.3 of the live desk): the frames of the craft
file at the angles of the plant, with the core; the calm-water plane in body axes; the match of
the craft of the plant and the craft file."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_studio.tap.posing import Posed, match, water

import hydrosandbox as hs
from hydrosandbox.sim.body import rotation

SMALL = Path(__file__).parent / "data" / "small" / "small.py"


@pytest.fixture(scope="module")
def craft() -> hs.Craft:
    return hs.load(SMALL).craft


def test_the_frames_are_those_of_the_core_in_its_order(craft):
    posed = Posed(craft)
    assert posed.frames == ["body", "rake"]
    angles = {"rake.angle": 0.05, "flap.angle": -0.1}
    rotations, positions, outside = posed.pose(angles)
    assert rotations.dtype == np.float32 and rotations.shape == (2, 3, 3)
    assert positions.dtype == np.float32 and positions.shape == (2, 3)
    assert outside == []
    core = hs.export.frame_motion(craft, angles)
    for k, name in enumerate(posed.frames):
        np.testing.assert_allclose(rotations[k], core[name][0], atol=1e-7)
        np.testing.assert_allclose(positions[k], core[name][1], atol=1e-7)


def test_the_rake_joint_turns_about_its_axis_through_its_point(craft):
    # small.py: the joint "rake" at (0, 0, 0.3) about +y. A turn by a about +y:
    # R = [[cos a, 0, sin a], [0, 1, 0], [-sin a, 0, cos a]], p = c - R c.
    a = 0.05
    rotations, positions, _ = Posed(craft).pose({"rake.angle": a})
    turn = np.array([[math.cos(a), 0.0, math.sin(a)], [0.0, 1.0, 0.0],
                     [-math.sin(a), 0.0, math.cos(a)]])
    centre = np.array([0.0, 0.0, 0.3])
    np.testing.assert_allclose(rotations[1], turn, atol=1e-7)
    np.testing.assert_allclose(positions[1], centre - turn @ centre, atol=1e-7)
    np.testing.assert_allclose(rotations[0], np.eye(3), atol=0)
    np.testing.assert_allclose(positions[0], 0.0, atol=0)


def test_a_name_that_the_craft_file_does_not_know_is_dropped_and_said(craft):
    posed = Posed(craft)
    rotations, _, _ = posed.pose({"rake.angle": 0.05, "imu_mount.angle": 0.2,
                                  "prop.speed": 30.0})
    np.testing.assert_allclose(rotations[1][0, 2], math.sin(0.05), atol=1e-7)
    assert posed.dropped == {"imu_mount.angle": "not an angle of the craft file",
                             "prop.speed": "not an angle of the craft file"}


def test_an_angle_that_the_core_refuses_is_dropped_and_the_others_still_pose(craft):
    posed = Posed(craft)
    rotations, _, _ = posed.pose({"rake.angle": 0.05, "flap.angle": 2.0})
    np.testing.assert_allclose(rotations[1][0, 2], math.sin(0.05), atol=1e-7)
    assert "flap.angle" in posed.dropped and "degrees" in posed.dropped["flap.angle"]
    rotations, _, _ = posed.pose({"rake.angle": math.nan})
    np.testing.assert_allclose(rotations[1], np.eye(3), atol=0)
    assert posed.dropped["rake.angle"] == "not a finite number"


def test_level_calm_water_is_the_plane_z_equal_minus_the_depth_of_the_body():
    normal, offset = water([1.0, 0.0, 0.0, 0.0], [12.0, 3.0, -0.152])
    assert normal == pytest.approx((0.0, 0.0, 1.0))
    assert offset == pytest.approx(0.152)


@pytest.mark.parametrize("q", [
    [math.cos(0.05), 0.0, math.sin(0.05), 0.0],  # pitch 0.1 rad
    [math.cos(0.1), math.sin(0.1), 0.0, 0.0],  # roll 0.2 rad
    [0.9, 0.1, -0.2, 0.3],
])
def test_each_point_of_the_water_plane_is_at_the_calm_water_in_ned(q):
    q = np.asarray(q) / np.linalg.norm(q)
    p = np.array([5.0, -1.0, -0.3])
    normal, offset = water(q.tolist(), p.tolist())
    n = np.asarray(normal)
    np.testing.assert_allclose(n, rotation(q).T @ np.array([0.0, 0.0, 1.0]), atol=1e-12)
    # two points of the plane n . x = offset (body axes) are at z = 0 in NED: p + R x
    for side in (np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])):
        x = offset * n + np.cross(n, side)
        assert (p + rotation(q) @ x)[2] == pytest.approx(0.0, abs=1e-12)


def test_the_match_compares_the_shape_and_the_mechanism(craft):
    ids = craft.ids
    run = {"shape_id": ids.shape, "mechanism_id": ids.mechanism}
    assert match(run, ids) == ("same", None)
    assert match({**run, "shape_id": "0" * 16}, ids) == ("other", "the shape differs")
    assert match({**run, "mechanism_id": "0" * 16}, ids) == ("other", "the mechanism differs")
    assert match({"shape_id": "0" * 16, "mechanism_id": "1" * 16}, ids) == (
        "other", "the shape and the mechanism differ")
    assert match(run, None) == ("unknown", "the tap has no craft loaded yet")


def test_outside_names_the_posed_angles_outside_their_travel(craft):
    # small.py: rake travel -5 to 5 deg, flap -10 to 10 deg
    posed = Posed(craft)
    assert posed.pose({"rake.angle": 0.1, "flap.angle": 0.1})[2] == ["rake.angle"]
    assert posed.pose({"rake.angle": 0.05, "flap.angle": -0.2})[2] == ["flap.angle"]
    assert posed.pose({})[2] == []
    # a refused angle is not posed, so it is not outside either
    assert posed.pose({"rake.angle": 2.0})[2] == []


def test_a_name_that_the_core_does_not_know_never_escapes(craft, monkeypatch):
    """`craft.signals()` named `angle` is the set of the turned things of the core by
    construction (`Craft.__init__`: each thing that is not a propeller gives its angle, and
    `Thing = Joint | Flap | MovingPanel | Propeller`), so no real craft has such a name. This
    proves the guard with a set of names that is wider than that of the core."""
    posed = Posed(craft)
    monkeypatch.setattr(posed, "_angles", posed._angles | {"ghost.angle"})
    rotations, _, outside = posed.pose({"ghost.angle": 0.1, "rake.angle": 0.05})
    np.testing.assert_allclose(rotations[1][0, 2], math.sin(0.05), atol=1e-7)
    assert outside == []
    assert "ghost.angle" in posed.dropped["ghost.angle"]


def test_a_dropped_name_goes_when_its_angle_is_good_again(craft):
    posed = Posed(craft)
    posed.pose({"rake.angle": math.nan, "flap.angle": 2.0})
    assert set(posed.dropped) == {"rake.angle", "flap.angle"}
    posed.pose({"rake.angle": 0.01, "flap.angle": 2.0})
    assert set(posed.dropped) == {"flap.angle"}
