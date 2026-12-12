"""Tests of the sea in body axes: the rows, the host evaluators and the plane."""

import numpy as np
import pytest
from sea_rows import row_height, row_velocity

import hydrosandbox as hs
from hydrosandbox.sea import (
    ROW_VALUES,
    SeaFrame,
    calm_plane,
    fit_plane,
    height_at,
    rows,
    velocity_body,
)
from hydrosandbox.sim.body import quaternion, rotation

SEA = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1)
FRAME = SeaFrame(np.array([3912.37, -55.1, 0.8]), rotation(quaternion(0.1, -0.05, 2.0)), 1000.0)
# `rotation`, `quaternion(roll, pitch, yaw)`: import them from `hydrosandbox.sim.body` (a test may
# import a higher layer; the module `sea/frame.py` may not).
POINTS = np.random.Generator(np.random.PCG64(7)).uniform(-2.0, 2.0, (40, 3))
DEPTH = np.linspace(0.0, 3.0, 40)


def test_k6_the_rows_give_the_water_velocity_of_the_host_function():
    table = rows(SEA, FRAME)
    assert table.shape == (450, ROW_VALUES)
    assert np.all((table[:, 3] >= 0.0) & (table[:, 3] < 2.0 * np.pi))
    want = velocity_body(SEA, FRAME, POINTS, DEPTH)
    scale = np.max(np.abs(want))
    assert np.max(np.abs(row_velocity(table, POINTS, DEPTH) - want)) <= 1e-9 * scale


def test_the_rows_give_the_height_of_the_host_function():
    assert row_height(rows(SEA, FRAME), POINTS) == pytest.approx(
        height_at(SEA, FRAME, POINTS), rel=1e-9, abs=1e-9
    )


def test_velocity_body_is_the_ned_velocity_turned_to_body_axes():
    ned = FRAME.position_ned + POINTS @ FRAME.rotation.T
    want = SEA.velocity_ms(ned[:, :2], DEPTH, FRAME.time_s) @ FRAME.rotation
    assert velocity_body(SEA, FRAME, POINTS, DEPTH) == pytest.approx(want, rel=1e-12, abs=1e-14)


def test_the_same_sea_from_another_place_and_yaw():
    # One fixed NED point, seen from two frames: the same NED velocity.
    world = np.array([[10.0, -4.0, 1.5]])
    found = []
    for position, yaw in (((0.0, 0.0, 0.0), 0.0), ((7.0, 3.0, 0.4), 1.3)):
        turn = rotation(quaternion(0.0, 0.0, yaw))
        frame = SeaFrame(np.array(position), turn, 12.5)
        body = (world - frame.position_ned) @ turn
        found.append(row_velocity(rows(SEA, frame), body, 1.5) @ turn.T)
    assert found[0] == pytest.approx(found[1], rel=1e-9, abs=1e-12)


def test_a_depth_below_zero_is_read_as_zero():
    table = rows(SEA, FRAME)
    assert np.array_equal(row_velocity(table, POINTS, -1.0), row_velocity(table, POINTS, 0.0))


LONG = hs.Sea.regular(height_m=0.2, period_s=12.0, from_deg=0.0)  # length 225 m


def test_the_plane_of_a_long_sea_is_the_local_sea():
    square = np.array([[1.0, 1.0, 0.0], [1.0, -1.0, 0.0], [-1.0, 1.0, 0.0], [-1.0, -1.0, 0.0]])
    frame = SeaFrame(np.zeros(3), np.eye(3), 2.0)
    plane = fit_plane(LONG, frame, square, np.ones(4))
    assert plane.miss_m <= 1e-4
    assert np.linalg.norm(plane.down) == pytest.approx(1.0, abs=1e-12)
    # the depth of each fit point below the plane is its depth below the local sea height
    eta = height_at(LONG, frame, square)
    assert plane.z0_m + square @ plane.down == pytest.approx(eta, abs=2e-4)


def test_one_point_gives_a_level_plane():
    frame = SeaFrame(np.array([5.0, 0.0, -0.3]), np.eye(3), 1.0)
    plane = fit_plane(SEA, frame, np.array([[0.5, 0.0, 0.2]]), np.ones(1))
    assert plane.down == pytest.approx(np.array([0.0, 0.0, 1.0]), abs=1e-12)
    assert plane.miss_m == pytest.approx(0.0, abs=1e-12)
    eta = float(height_at(SEA, frame, np.array([[0.5, 0.0, 0.2]]))[0])
    assert plane.z0_m == pytest.approx(-0.3 + eta, abs=1e-12)


def test_points_on_one_line_give_no_slope_across_the_line():
    line = np.column_stack((np.zeros(9), np.linspace(-2.0, 2.0, 9), np.zeros(9)))  # along east
    plane = fit_plane(SEA, SeaFrame(np.zeros(3), np.eye(3), 3.0), line, np.ones(9))
    assert plane.down[0] == pytest.approx(0.0, abs=1e-12)  # no slope along north
    assert np.all(np.isfinite(plane.down)) and np.isfinite(plane.z0_m)


def test_the_weights_of_the_fit():
    points = np.array([[1.0, 0.0, 0.0], [-1.0, 0.0, 0.0], [0.0, 30.0, 0.0]])
    frame = SeaFrame(np.zeros(3), np.eye(3), 0.5)
    two = fit_plane(SEA, frame, points[:2], np.ones(2))
    assert fit_plane(SEA, frame, points, np.array([1.0, 1.0, 0.0])).z0_m == pytest.approx(
        two.z0_m, abs=1e-12
    )


def test_the_calm_plane():
    frame = SeaFrame(np.array([0.0, 0.0, -0.15]), rotation(quaternion(0.0, -0.05, 0.7)), 4.0)
    plane = calm_plane(SEA, frame, POINTS)
    assert plane.z0_m == -0.15
    assert plane.down == pytest.approx(frame.rotation.T @ np.array([0.0, 0.0, 1.0]))
    assert plane.miss_m == pytest.approx(np.max(np.abs(height_at(SEA, frame, POINTS))))


def test_the_blocks_of_the_private_functions_give_the_values_of_one_block():
    points = np.random.Generator(np.random.PCG64(3)).uniform(-50.0, 50.0, (9000, 2))
    whole = SEA._velocity(points, 1.0, 3.0)
    assert whole.shape == (9000, 3)
    assert whole[:10] == pytest.approx(SEA._velocity(points[:10], 1.0, 3.0), rel=1e-13, abs=1e-15)
    assert whole[-10:] == pytest.approx(
        SEA.velocity_ms(points[-10:], 1.0, 3.0), rel=1e-13, abs=1e-15
    )
    assert SEA._height(points, 3.0)[-5:] == pytest.approx(SEA.height_m(points[-5:], 3.0), rel=1e-13)


def test_a_plane_holds_the_sea_height_at_its_fit_points():
    frame = SeaFrame(np.zeros(3), np.eye(3), 2.0)
    for plane in (fit_plane(SEA, frame, POINTS, np.ones(40)), calm_plane(SEA, frame, POINTS)):
        assert np.array_equal(plane.height_m, height_at(SEA, frame, POINTS))
        assert not plane.height_m.flags.writeable
