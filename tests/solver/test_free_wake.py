"""The reference functions of a wake node (design 19.31, rules 3 to 5): the node list from the
layout, the move of the corners of a node, the core radii at a wake node, the node velocity and
the free nodes."""

import math

import numpy as np
import pytest
from helpers import plate, small_reference_boat

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.reference.free_wake import (
    bound_node_core,
    free_nodes,
    moved_wake,
    node_lines,
    node_velocity,
    node_wake_core,
    wake_nodes,
)
from hydrosandbox.solver.reference.kernels import induced_velocity
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepInput,
    StepOutput,
    step,
)
from hydrosandbox.solver.reference.wake import StepWake

SETTINGS = FlowSettings(dt_s=0.005, te_fraction=0.2, wake_length_m=3.0, density_kgm3=1025.0,
                        wake_core=1.0, free_wake_m=None)
NU = np.array([6.0, 0.5, 0.2, 0.0, 0.0, 0.0])


def _marched(lay, steps):
    """The wake rows and the start corners of the state, and the last `StepOutput`, after
    `steps` steps at `NU`."""
    state = FlowState.start(lay)
    outs = [step(lay, SETTINGS, state, StepInput(NU, {})) for _ in range(steps)]
    out, lead = outs[-1], state.lead
    assert isinstance(out, StepOutput) and lead is not None
    return state.wake_rows, lead, out


@pytest.fixture(scope="module")
def two_strips():
    """A plate of 2 strips marched 3 steps: rows (2, 2, 4, 3), lead (2, 2, 3)."""
    _, lay = plate(2.0, 0.1, 2, 2)
    rows, lead, _ = _marched(lay, 3)
    assert rows.shape == (2, 2, 4, 3)
    return lay.strip_line, rows, lead


@pytest.fixture(scope="module")
def boat():
    """The small reference boat marched 6 steps (a junction with a patch): the layout, the last
    `StepOutput` and the nodes of the state after the step."""
    _, lay = small_reference_boat()
    rows, lead, out = _marched(lay, 6)
    assert out.wake.patched
    return lay, out, wake_nodes(lay.strip_line, rows, lead)


def test_bound_node_core_is_half_the_factor_times_the_size_across_the_segment():
    ring = np.array([[[0.0, 0.0, 0.0], [0.0, 0.5, 0.0], [-0.2, 0.5, 0.0], [-0.2, 0.0, 0.0]]])
    np.testing.assert_allclose(bound_node_core(ring, 1.0), [[0.1, 0.25, 0.1, 0.25]])
    np.testing.assert_allclose(bound_node_core(ring, 0.5), [[0.05, 0.125, 0.05, 0.125]])


def test_the_leading_segment_of_the_newest_row_gets_the_radius_of_the_aft_bound_segment():
    wake_core_m = np.full((6, 4), 0.01)              # 2 rows of 3 strips
    bound = np.arange(40.0).reshape(10, 4)
    te_ring = np.array([3, 6, 9])
    out = node_wake_core(wake_core_m, bound, te_ring)
    np.testing.assert_array_equal(out[:3, 0], bound[te_ring, 2])
    np.testing.assert_array_equal(out[3:], wake_core_m[3:])
    np.testing.assert_array_equal(out[:3, 1:], wake_core_m[:3, 1:])
    assert not np.shares_memory(out, wake_core_m)
    assert node_wake_core(np.zeros((0, 4)), bound, te_ring).shape == (0, 4)


def test_node_lines_give_the_first_strip_side_of_each_line():
    line_strip, line_side = node_lines(np.array([[0, 1], [1, 2], [3, 4]]))
    assert line_strip.tolist() == [0, 0, 1, 2, 2]
    assert line_side.tolist() == [0, 1, 1, 0, 1]


def test_the_node_list_has_each_node_one_time_and_moved_wake_moves_each_corner_of_a_node(
    two_strips,
):
    # rows (2, 2, 4, 3) of a plate of 2 strips: L = 3, N = (3 + 1) * 3 = 12.
    strip_line, rows, lead = two_strips
    points = wake_nodes(strip_line, rows, lead)
    assert points.shape == (12, 3)
    shift = np.zeros((12, 3))
    shift[1 * 3 + 1] = (0.0, 0.0, 0.01)   # wake node (1, middle line)
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift)
    moved = np.argwhere(np.any(new_rows != rows, axis=-1))
    assert {tuple(i) for i in moved} == {(1, 0, 1), (1, 1, 0), (0, 0, 2), (0, 1, 3)}
    np.testing.assert_array_equal(new_lead, lead)
    back_rows, back_lead = moved_wake(strip_line, rows, lead, np.zeros((12, 3)))
    assert back_rows.tobytes() == rows.tobytes() and back_lead.tobytes() == lead.tobytes()
    # Each corner is at the place of its node: the node places put on zero corners give the
    # rows and the start corners again.
    at_rows, at_lead = moved_wake(strip_line, np.zeros_like(rows), np.zeros_like(lead), points)
    np.testing.assert_array_equal(at_rows, rows)
    np.testing.assert_array_equal(at_lead, lead)
    # A shift of a lead node moves the start corners of that line only.
    shift = np.zeros((12, 3))
    shift[3 * 3 + 2] = (0.0, 0.01, 0.0)   # lead node of the last line
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift)
    np.testing.assert_array_equal(new_rows, rows)
    assert np.argwhere(np.any(new_lead != lead, axis=-1)).tolist() == [[1, 1]]


def test_with_no_row_the_node_list_is_the_start_corners(two_strips):
    strip_line, rows, lead = two_strips
    points = wake_nodes(strip_line, rows[:0], lead)
    assert points.shape == (3, 3)
    np.testing.assert_array_equal(points, [lead[0, 0], lead[0, 1], lead[1, 1]])
    new_rows, new_lead = moved_wake(strip_line, rows[:0], lead, np.ones((3, 3)))
    assert new_rows.shape == (0, 2, 4, 3)
    np.testing.assert_array_equal(new_lead, lead + 1.0)


def test_the_node_velocity_with_no_core_is_the_sum_of_the_three_ring_sets(boat):
    lay, out, nodes = boat
    wake, geometry = out.wake, out.geometry
    v = node_velocity(nodes, lay, geometry, out.gamma, wake, out.wake_gamma, 0.0)
    patch = wake.junction.patch_corners
    expected = (
        induced_velocity(nodes, wake.corners, out.wake_gamma)
        + induced_velocity(nodes, patch, out.gamma[lay.te_ring[wake.junction.patch_strip]])
        + induced_velocity(nodes, geometry.corners, out.gamma)
    )
    np.testing.assert_allclose(v, expected, rtol=1e-12)


def test_the_cores_act_at_each_node_and_change_the_velocity_near_a_segment(boat):
    lay, out, _ = boat
    geometry = out.geometry
    ring = int(np.flatnonzero(lay.ring_chord_index == 0)[2])
    middle = 0.5 * (geometry.corners[ring, 0] + geometry.corners[ring, 1])
    near = middle + 0.001 * geometry.normals[ring]
    far = middle + np.array([0.0, 0.0, 1.0])
    points = np.stack((near, far))
    args = (lay, geometry, out.gamma, out.wake, out.wake_gamma)
    with_core = node_velocity(points, *args, 1.0)
    no_core = node_velocity(points, *args, 0.0)
    assert np.linalg.norm(with_core[0]) < np.linalg.norm(no_core[0])
    np.testing.assert_allclose(with_core[1], no_core[1], rtol=1e-9)


def test_two_equal_places_get_the_same_bits(boat):
    lay, out, nodes = boat
    points = np.concatenate((nodes, nodes[::-1]))
    v = node_velocity(points, lay, out.geometry, out.gamma, out.wake, out.wake_gamma, 1.0)
    assert v[: len(nodes)].tobytes() == v[len(nodes):][::-1].tobytes()
    # The junction: two node lines of two parts start at one place.
    _, count = np.unique(nodes, axis=0, return_counts=True)
    assert np.any(count > 1)
    same = np.all(nodes[:, None] == nodes[None], axis=-1)
    v = v[: len(nodes)]
    pairs = np.argwhere(same)
    assert v[pairs[:, 0]].tobytes() == v[pairs[:, 1]].tobytes()


def test_the_node_velocity_needs_the_wake_core_radii_when_wake_core_is_above_0(boat):
    lay, out, nodes = boat
    wake = StepWake(out.wake.corners)
    with pytest.raises(InvalidGeometry):
        node_velocity(nodes, lay, out.geometry, out.gamma, wake, out.wake_gamma, 1.0)


def test_a_node_is_free_up_to_the_aftmost_trailing_edge_node_minus_the_length():
    te = np.array([[[-0.1, -1.0, 0.0], [-0.1, 0.0, 0.0]], [[-0.9, 0.0, 0.0], [-0.9, 1.0, 0.0]]])
    x = np.array([[0.0, 0, 0], [-0.9, 0, 0], [-0.9001, 0, 0], [-1.3, 0, 0], [-5.0, 0, 0]])
    assert free_nodes(x, te, 0.0).tolist() == [True, True, False, False, False]
    assert free_nodes(x, te, 0.4).tolist() == [True, True, True, True, False]
    assert free_nodes(x, te, math.inf).tolist() == [True] * 5
