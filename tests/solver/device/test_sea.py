# tests/solver/device/test_sea.py
"""The rows of the sea on the device and the sum of the sea velocity at points (task 4 of plan
2026-12-12-sea-engines; sea design 6.4 and 7). The host twin is `row_velocity` of
`tests/sea_rows.py`; the oracle of K1 is the host function of the sea
(`sea.frame.velocity_body`). Also the one launch of a step with a sea (task 5b): its bits are
those of the sum at each of its five point sets."""

from __future__ import annotations

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
import warp as wp
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.sea import ROW_VALUES, SeaFrame, rows, velocity_body
from hydrosandbox.sim.body import quaternion, rotation
from hydrosandbox.solver.device.arrays import device_layout, floats, ints, vec3s
from hydrosandbox.solver.device.geometry import (
    launch_geometry,
    step_geometry,
    step_inputs,
    write_inputs,
)
from hydrosandbox.solver.device.sea import (
    SeaArrays,
    launch_sea_step,
    sea_arrays,
    write_rows,
)
from hydrosandbox.solver.device.wake import wake_buffer
from hydrosandbox.solver.sea_step import SEA_ROWS
from hydrosandbox.solver.surface import Pose

from .cases import craft
from .sea_points import launch_sea_points

SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=60.0), hs.Swell(0.1, 4.0, from_deg=110.0), seed=1)
FAR = SeaFrame(np.array([3912.37, -55.1, 0.25]), rotation(quaternion(0.1, -0.05, 2.0)), 1000.0)
PLANE = Pose(0.6, FAR.rotation.T @ np.array([0.0, 0.0, 1.0]))


@pytest.fixture(scope="module")
def arrays(gpu: Any) -> SeaArrays:
    _, _, lay, _ = craft("boat")
    return sea_arrays(device_layout(lay, gpu), 3, gpu)


def _surface(pose: Pose, device: Any) -> wp.array:
    """The four values of the pose slot (`StepInputs.surface`) in a (4,) fp32 device array."""
    return floats([pose.z0_m, *pose.down], device)


def _sum(arrays: SeaArrays, table: NDArray[np.float64] | None, pose: Pose,
         points: NDArray[np.float64], device: Any) -> NDArray[np.float32]:
    """The rows of `table` on the device, then one launch at `points` (..., 3)."""
    write_rows(arrays, table)
    wp.copy(arrays.packed, arrays.host)
    at = vec3s(points, device)
    out = wp.zeros(at.shape, dtype=wp.vec3, device=device)
    launch_sea_points(arrays, _surface(pose, device), at, out, device)
    return np.asarray(out.numpy(), dtype=np.float32)


@pytest.mark.gpu
def test_k1_the_sum_kernel_is_the_twin_of_the_host_function(gpu, arrays):
    # 2000 body points in a box of 3 m (PCG64(5)); the pose values of PLANE in a (4,) fp32
    # device array; write_rows(arrays, rows(SEA, FAR)); wp.copy; launch_sea_points.
    points = np.random.Generator(np.random.PCG64(5)).uniform(-1.5, 1.5, (2000, 3))
    found = _sum(arrays, rows(SEA, FAR), PLANE, points, gpu).astype(np.float64)
    want = velocity_body(SEA, FAR, points, np.maximum(PLANE.z0_m + points @ PLANE.down, 0.0))
    assert np.max(np.abs(found - want)) <= 1e-5 * np.max(np.abs(want))      # K1 and K6, fp32


@pytest.mark.gpu
def test_one_component_against_the_formula(gpu, arrays):
    # hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0), frame at the origin, time 0.3 s,
    # level plane 0.5 m above the origin: the kernel against a w exp(-k h) (cos psi, 0, -sin psi)
    # typed in the test (walree1999 eq. 4.23 to 4.25), band 1e-5.
    # The sea comes from the north, so it goes to the south: the heading of the frame is 180
    # degrees, and the body x axis points where the sea goes (psi = k x - w t in body axes).
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0)
    frame = SeaFrame(np.zeros(3), rotation(quaternion(0.0, 0.0, math.pi)), 0.3)
    level = Pose(0.5, np.array([0.0, 0.0, 1.0]))
    points = np.random.Generator(np.random.PCG64(7)).uniform(-1.0, 1.0, (50, 3))
    found = _sum(arrays, rows(sea, frame), level, points, gpu).astype(np.float64)
    a, w = 0.1, 2.0 * math.pi / 2.5
    k = w * w / 9.80665              # deep water, g typed (not the G_MS2 of the code)
    h = np.maximum(level.z0_m + points[:, 2], 0.0)
    psi = k * points[:, 0] - w * frame.time_s
    want = (a * w * np.exp(-k * h))[:, None] * np.column_stack(
        (np.cos(psi), np.zeros_like(psi), -np.sin(psi)))
    assert np.max(np.abs(found - want)) <= 1e-5 * np.max(np.abs(want))


@pytest.mark.gpu
def test_no_row_gives_zero(gpu, arrays):
    # write_rows(arrays, None): each output is exactly 0.0 (np.array_equal with zeros).
    points = np.random.Generator(np.random.PCG64(5)).uniform(-1.5, 1.5, (100, 3))
    write_rows(arrays, rows(SEA, FAR))  # a table before: None must clear its count
    found = _sum(arrays, None, PLANE, points, gpu)
    assert np.array_equal(found, np.zeros_like(found))


@pytest.mark.gpu
def test_a_point_above_the_plane_has_the_depth_zero(gpu, arrays):
    # the same point with z0 that puts it 0.4 m above the plane and exactly on the plane: equal bits.
    point = np.array([[0.3, -0.2, 0.1]])
    level = np.array([0.0, 0.0, 1.0])
    table = rows(SEA, FAR)
    above = _sum(arrays, table, Pose(-0.5, level), point, gpu)
    on = _sum(arrays, table, Pose(-0.1, level), point, gpu)
    assert np.array_equal(above, on)


@pytest.mark.gpu
def test_two_runs_give_the_same_bits(gpu, arrays):
    # the launch two times: np.array_equal.
    points = np.random.Generator(np.random.PCG64(5)).uniform(-1.5, 1.5, (2000, 3))
    table = rows(SEA, FAR)
    assert np.array_equal(_sum(arrays, table, PLANE, points, gpu),
                          _sum(arrays, table, PLANE, points, gpu))


@pytest.mark.gpu
def test_more_rows_than_the_capacity_is_a_fault_of_the_code(gpu, arrays):
    with pytest.raises(ValueError, match="1024"):
        write_rows(arrays, np.zeros((SEA_ROWS + 1, ROW_VALUES)))


@pytest.mark.gpu
def test_rows_with_another_column_count_are_a_fault_of_the_code(gpu, arrays):
    with pytest.raises(ValueError,
                       match=rf"shape \(3, {ROW_VALUES + 1}\), not \(3, {ROW_VALUES}\)"):
        write_rows(arrays, np.zeros((3, ROW_VALUES + 1)))


@pytest.mark.parametrize("fault, word", [
    ("surface", "surface has the shape"),
    ("packed", "packed has the shape"),
    ("dtype", "arrays of vec3"),
    ("out", "out has the shape"),
    ("axes", "points has 3 axes"),
])
@pytest.mark.gpu
def test_the_checks_of_the_point_sum_launch(gpu, arrays, fault, word):
    # The five `ValueError` checks of `launch_sea_points` (`sea_points.py`), one fault each.
    surface = _surface(PLANE, gpu)
    points = wp.zeros(4, dtype=wp.vec3, device=gpu)
    out = wp.zeros(4, dtype=wp.vec3, device=gpu)
    sea = arrays
    if fault == "surface":
        surface = floats([0.0, 0.0, 1.0], gpu)
    elif fault == "packed":
        sea = dataclasses.replace(arrays, packed=wp.zeros(5, dtype=wp.float32, device=gpu))
    elif fault == "dtype":
        points = wp.zeros(4, dtype=wp.float32, device=gpu)
    elif fault == "out":
        out = wp.zeros(5, dtype=wp.vec3, device=gpu)
    else:
        points = wp.zeros((2, 2, 1), dtype=wp.vec3, device=gpu)
        out = wp.zeros((2, 2, 1), dtype=wp.vec3, device=gpu)
    with pytest.raises(ValueError, match=word):
        launch_sea_points(sea, surface, points, out, gpu)


@pytest.mark.gpu
def test_a_2d_array_of_points(gpu, arrays):
    # points of shape (7, 4) vec3 (the wake corners): the values of the 1-D launch on the same
    # points, np.array_equal.
    points = np.random.Generator(np.random.PCG64(5)).uniform(-1.5, 1.5, (7, 4, 3))
    table = rows(SEA, FAR)
    grid = _sum(arrays, table, PLANE, points, gpu)
    line = _sum(arrays, table, PLANE, points.reshape(28, 3), gpu)
    assert grid.shape == (7, 4, 3)
    assert np.array_equal(grid.reshape(28, 3), line)


@pytest.mark.gpu
def test_the_one_launch_of_a_step_has_the_bits_of_the_sum_at_each_point_set(gpu):
    # Task 5b: `launch_sea_step` on the small boat (each angle 0, so the strip points of the
    # step are those of the layout; the path `rotation[g] * p + position[g]` with joint angles
    # is tested in test_sea_twin.py,
    # `test_the_sea_velocity_of_the_strips_is_at_the_strip_points_of_the_step`), 3 wake rows
    # with random corners. Each of the five arrays is
    # `np.array_equal` to the array of `launch_sea_points` at the same points, and each of the
    # two onsets is `onset + sea` bit for bit. Then with 2 live rows: the corners of the row
    # that is not live get 0 (`wake_shift_sea` does not read them) and the live rows keep their
    # bits.
    _, _, lay, settings = craft("boat")
    dl = device_layout(lay, gpu)
    inputs, geometry = step_inputs(dl, gpu), step_geometry(dl, gpu)
    nu = np.array([6.0, 0.2, 0.3, 0.0, 0.1, 0.0])
    write_inputs(inputs, lay, nu, {}, {}, settings, 0.0, True,
                 surface=[PLANE.z0_m, *PLANE.down])
    capacity, strips = 3, dl.strips
    random = np.random.Generator(np.random.PCG64(11))
    wake = wake_buffer(dl, capacity, gpu)
    wp.copy(wake.corners, vec3s(random.uniform(-1.5, 1.5, (capacity * strips, 4, 3)), gpu))
    last_lead = vec3s(random.uniform(-1.5, 1.5, (strips, 2, 3)), gpu)
    sea = sea_arrays(dl, capacity, gpu)
    write_rows(sea, rows(SEA, FAR))

    def want(points: wp.array) -> NDArray[np.float32]:
        out = wp.zeros(points.shape, dtype=wp.vec3, device=gpu)
        launch_sea_points(sea, inputs.surface, points, out, gpu)
        return np.asarray(out.numpy(), dtype=np.float32)

    for live in (capacity, 2):
        wp.copy(wake.live, ints([live], gpu))
        launch_geometry(dl, inputs, geometry, gpu)
        onset, middle_onset = geometry.onset.numpy().copy(), geometry.middle_onset.numpy().copy()
        launch_sea_step(sea, dl, inputs, geometry, wake, last_lead, gpu)
        ring, middle = want(geometry.collocation), want(geometry.seg_middle)
        corner = want(wake.corners)
        assert ring.any() and middle.any() and corner[live * strips - 1].any()
        corner[live * strips:] = 0.0
        assert np.array_equal(sea.ring.numpy(), ring)
        assert np.array_equal(sea.middle.numpy(), middle)
        assert np.array_equal(sea.strip.numpy(), want(dl.strip_point))
        assert np.array_equal(sea.corner.numpy(), corner)
        assert np.array_equal(sea.lead.numpy(), want(last_lead))
        assert np.array_equal(geometry.onset.numpy(), onset + ring)
        assert np.array_equal(geometry.middle_onset.numpy(), middle_onset + middle)
