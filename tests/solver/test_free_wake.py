"""The free ring wake of the reference (design 19.31): the functions of a wake node (rules 3 to
5: the node list from the layout, the move of the corners of a node, the core radii at a wake
node, the node velocity and the free nodes) and the phase `wake_free` of the step."""

import copy
import dataclasses
import math

import numpy as np
import pytest
from helpers import plate, small_reference_boat, tee

import hydrosandbox as hs
from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.sim.simulator import default_wake_length_m
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference import free_wake
from hydrosandbox.solver.reference.free_wake import (
    bound_node_core,
    moved_wake,
    node_lines,
    node_velocity,
    node_wake_core,
    node_weights,
    wake_nodes,
)
from hydrosandbox.solver.reference.kernels import induced_velocity
from hydrosandbox.solver.reference.march import MarchInput, march
from hydrosandbox.solver.reference.step import (
    FlowSettings,
    FlowState,
    StepFault,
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
    every = np.ones(12, dtype=bool)
    shift = np.zeros((12, 3))
    shift[1 * 3 + 1] = (0.0, 0.0, 0.01)   # wake node (1, middle line)
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift, every)
    moved = np.argwhere(np.any(new_rows != rows, axis=-1))
    assert {tuple(i) for i in moved} == {(1, 0, 1), (1, 1, 0), (0, 0, 2), (0, 1, 3)}
    np.testing.assert_array_equal(new_lead, lead)
    back_rows, back_lead = moved_wake(strip_line, rows, lead, np.zeros((12, 3)), every)
    assert back_rows.tobytes() == rows.tobytes() and back_lead.tobytes() == lead.tobytes()
    # Each corner is at the place of its node: the node places put on zero corners give the
    # rows and the start corners again.
    at_rows, at_lead = moved_wake(strip_line, np.zeros_like(rows), np.zeros_like(lead), points,
                                  every)
    np.testing.assert_array_equal(at_rows, rows)
    np.testing.assert_array_equal(at_lead, lead)
    # A shift of a lead node moves the start corners of that line only.
    shift = np.zeros((12, 3))
    shift[3 * 3 + 2] = (0.0, 0.01, 0.0)   # lead node of the last line
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift, every)
    np.testing.assert_array_equal(new_rows, rows)
    assert np.argwhere(np.any(new_lead != lead, axis=-1)).tolist() == [[1, 1]]


def test_with_no_row_the_node_list_is_the_start_corners(two_strips):
    strip_line, rows, lead = two_strips
    points = wake_nodes(strip_line, rows[:0], lead)
    assert points.shape == (3, 3)
    np.testing.assert_array_equal(points, [lead[0, 0], lead[0, 1], lead[1, 1]])
    new_rows, new_lead = moved_wake(strip_line, rows[:0], lead, np.ones((3, 3)),
                                    np.ones(3, dtype=bool))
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
    # Measured: 0.349 against 4.49 m/s.
    assert np.linalg.norm(with_core[0]) < 0.5 * np.linalg.norm(no_core[0])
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
    with pytest.raises(InvalidGeometry) as error:
        node_velocity(nodes, lay, out.geometry, out.gamma, wake, out.wake_gamma, 1.0)
    assert error.value.data["field"] == "core_m"


def test_the_weight_is_zero_at_the_limit_one_ahead_of_the_ramp_and_linear_between():
    te = np.array([[[-0.1, -1.0, 0.0], [-0.1, 0.0, 0.0]], [[-0.9, 0.0, 0.0], [-0.9, 1.0, 0.0]]])
    xs = np.array([-0.5, -0.84, -0.855, -0.87, -0.885, -0.9, -1.0])
    x = np.zeros((len(xs), 3))
    x[:, 0] = xs
    expected = np.array([1.0, 1.0, 0.75, 0.5, 0.25, 0.0, 0.0])
    # L = 2 * 0.03 = 0.06 m. The ramp is ahead of the limit: x from -0.9 to -0.84.
    weight = node_weights(x, te, 0.0, 0.03)
    assert weight.dtype == np.float64
    assert weight[[0, 1]].tolist() == [1.0, 1.0]        # at and ahead of x_lim + L: exactly 1
    assert weight[[5, 6]].tolist() == [0.0, 0.0]        # at and behind the limit: exactly 0
    assert np.allclose(weight[2:5], expected[2:5], rtol=0.0, atol=1e-12)
    # The same pattern 0.4 m farther aft.
    x[:, 0] = xs - 0.4
    weight = node_weights(x, te, 0.4, 0.03)
    assert np.allclose(weight[[0, 1]], 1.0, rtol=0.0, atol=1e-12)
    assert weight[6] == 0.0
    assert np.allclose(weight[2:6], expected[2:6], rtol=0.0, atol=1e-12)   # x + 0.4 rounds
    assert node_weights(x, te, math.inf, 0.03).tolist() == [1.0] * len(xs)


def test_a_ramp_of_length_zero_is_the_switch():
    te = np.array([[[-0.1, -1.0, 0.0], [-0.1, 0.0, 0.0]], [[-0.9, 0.0, 0.0], [-0.9, 1.0, 0.0]]])
    x = np.zeros((5, 3))
    x[:, 0] = [0.0, -0.8999, -0.9, -1.3, -5.0]
    for free_wake_m, expected in ((0.0, [1, 1, 0, 0, 0]), (0.4, [1, 1, 1, 0, 0]),
                                  (math.inf, [1] * 5)):
        weight = node_weights(x, te, free_wake_m, 0.0)
        assert np.all(np.isfinite(weight))
        assert weight.tolist() == [float(v) for v in expected]


def test_a_node_that_is_not_free_keeps_its_bits_also_a_minus_zero(two_strips):
    # Ruling R4 (design 19.31, rule 3): "A node that is no longer free keeps its place".
    strip_line, rows, lead = two_strips
    rows = rows.copy()
    rows[1, 0, 1, 2] = -0.0          # wake node (1, line 1): corner 1 of strip 0 in row 1
    rows[1, 1, 0, 2] = -0.0          # the same node: corner 0 of strip 1 in row 1
    rows[0, 0, 2, 2] = -0.0          # the same node: corner 2 of strip 0 in row 0
    rows[0, 1, 3, 2] = -0.0          # the same node: corner 3 of strip 1 in row 0
    free = np.ones(12, dtype=bool)
    free[1 * 3 + 1] = False
    shift = np.full((12, 3), 0.0)
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift, free)
    assert np.signbit(new_rows[1, 0, 1, 2]) and np.signbit(new_rows[1, 1, 0, 2])
    assert np.signbit(new_rows[0, 0, 2, 2]) and np.signbit(new_rows[0, 1, 3, 2])
    assert new_rows.tobytes() != (rows + shift[0]).tobytes()   # p + 0.0 is +0.0
    # Each other corner is `p + shift`; the fixed corners are the bits of before.
    shift = np.full((12, 3), 0.25)
    new_rows, new_lead = moved_wake(strip_line, rows, lead, shift, free)
    fixed = np.zeros(rows.shape[:3], dtype=bool)
    fixed[1, 0, 1] = fixed[1, 1, 0] = fixed[0, 0, 2] = fixed[0, 1, 3] = True
    assert new_rows[fixed].tobytes() == rows[fixed].tobytes()
    assert new_rows[~fixed].tobytes() == (rows[~fixed] + 0.25).tobytes()
    assert new_lead.tobytes() == (lead + 0.25).tobytes()
    assert not np.shares_memory(new_rows, rows) and not np.shares_memory(new_lead, lead)


def test_moved_wake_refuses_a_shift_or_a_free_mask_that_is_not_of_the_node_count(two_strips):
    strip_line, rows, lead = two_strips
    for shift, free, field in ((np.zeros((11, 3)), np.ones(12, dtype=bool), "shift"),
                               (np.zeros((12, 3)), np.ones(13, dtype=bool), "free")):
        with pytest.raises(InvalidGeometry) as error:
            moved_wake(strip_line, rows, lead, shift, free)
        assert error.value.data["field"] == field


def test_the_newest_wake_segment_and_the_aft_bound_segment_have_one_core_at_a_point_near_them(
    boat,
):
    # Rule 4, third item: near the leading segment of the newest wake row (on the aft segment of
    # a trailing-edge ring) the two segments cancel as with no core (design 19.15, item 6).
    lay, out, _ = boat
    geometry, wake = out.geometry, out.wake
    strip = 2                                         # front foil, no patch at this strip
    ring = lay.te_ring[strip]
    aft = np.stack((geometry.corners[ring, 3], geometry.corners[ring, 2]))
    assert wake.junction.lead[strip].tobytes() == aft.tobytes()
    bound = bound_node_core(geometry.corners, 1.0)
    middle = 0.5 * (geometry.corners[ring, 2] + geometry.corners[ring, 3])
    point = (middle + 0.1 * bound[ring, 2] * geometry.normals[ring])[None]
    v = node_velocity(point, lay, geometry, out.gamma, wake, out.wake_gamma, 1.0)
    # The same sum with `wake.core_m` as it is (radius 0 on that wake segment).
    outside = np.full(1, -1)
    patch = wake.junction
    unchanged = (
        induced_velocity(point, wake.corners, out.wake_gamma, core_m=wake.core_m,
                         point_part=outside, ring_part=wake.part)
        + induced_velocity(point, patch.patch_corners,
                           out.gamma[lay.te_ring[patch.patch_strip]], core_m=wake.patch_core_m,
                           point_part=outside, ring_part=wake.patch_part)
        + induced_velocity(point, geometry.corners, out.gamma, core_m=bound,
                           point_part=outside, ring_part=lay.ring_part)
    )
    # Measured: 0.65 against 15.8 m/s.
    assert np.linalg.norm(v) < 0.1 * np.linalg.norm(unchanged)


# The phase `wake_free` of the step (design 19.31, rules 1, 3, 5, 6, 8 and "The step").

BOAT = small_reference_boat()


def run(lay, free_wake_m, steps, nu=NU, wake_core=1.0):
    """`(output, rows after, lead after)` of each of `steps` steps from a new state, with
    `free_wake_m` and `wake_core`; `nu` (6,) for each step, or (steps, 6)."""
    settings = dataclasses.replace(SETTINGS, free_wake_m=free_wake_m, wake_core=wake_core)
    state = FlowState.start(lay)
    velocities = np.broadcast_to(nu, (steps, 6))
    result = []
    for n in range(steps):
        out = step(lay, settings, state, StepInput(velocities[n], {}))
        assert isinstance(out, StepOutput), out
        result.append((out, state.wake_rows, state.lead))
    return result


def _nodes_moved(lay, out, settings):
    """The rows and the start corners of `out` moved by `dt * node_velocity` at each node."""
    rows = out.wake.corners.reshape(-1, len(lay.te_ring), 4, 3)
    lead = out.wake.junction.lead
    points = wake_nodes(lay.strip_line, rows, lead)
    v = node_velocity(points, lay, out.geometry, out.gamma, out.wake, out.wake_gamma,
                      settings.wake_core)
    return moved_wake(lay.strip_line, rows, lead, settings.dt_s * v,
                      np.ones(len(points), dtype=bool))


def test_with_none_the_state_holds_the_wake_that_the_solve_used():
    _, lay = BOAT
    for out, rows, lead in run(lay, None, 6):
        assert rows.reshape(-1, 4, 3).tobytes() == out.wake.corners.tobytes()
        assert lead.tobytes() == out.wake.junction.lead.tobytes()


def test_a_lone_wing_with_a_straight_trailing_edge_has_no_free_node_at_0_in_forward_motion():
    # In forward motion. With no forward motion no node is free with each value (rule 9 of
    # design 19.31, amendment 1: the tests of rule 9 below). With the ramp ahead of the limit
    # (amendment 2) no node behind the aftmost trailing edge moves, so the bits are those of None.
    _, lay = plate(6.0, 0.1, 4, 8)
    for (a, rows_a, lead_a), (b, rows_b, lead_b) in zip(
        run(lay, None, 8), run(lay, 0.0, 8), strict=True
    ):
        assert a.loads.part_wrench.tobytes() == b.loads.part_wrench.tobytes()
        assert rows_a.tobytes() == rows_b.tobytes() and lead_a.tobytes() == lead_b.tobytes()


def test_at_0_a_node_at_or_behind_the_limit_keeps_its_bytes_and_one_ahead_of_the_ramp_moves():
    _, lay = BOAT
    out, rows, _ = run(lay, 0.0, 12)[-1]
    # The ramp is 2 * nu[0] * dt_s long ahead of the aftmost trailing-edge node.
    limit = out.geometry.te_nodes[..., 0].min()
    length = 2.0 * NU[0] * SETTINGS.dt_s
    before = out.wake.corners.reshape(-1, 3)
    after = rows.reshape(-1, 3)
    behind = before[:, 0] <= limit
    assert behind.any()
    assert before[behind].tobytes() == after[behind].tobytes()
    ahead = before[:, 0] >= limit + length
    assert ahead.any()
    assert np.any(np.any(before[ahead] != after[ahead], axis=-1))


def test_with_infinity_each_node_moves_by_dt_times_its_velocity():
    _, lay = BOAT
    settings = dataclasses.replace(SETTINGS, free_wake_m=math.inf)
    out, rows, lead = run(lay, math.inf, 6)[-1]
    expected_rows, expected_lead = _nodes_moved(lay, out, settings)
    assert rows.tobytes() == expected_rows.tobytes()
    assert lead.tobytes() == expected_lead.tobytes()
    assert rows.tobytes() != out.wake.corners.tobytes()


# The wake of the front part reaches the ramp (within two rows ahead of the aftmost trailing edge,
# 0.82 m of the boat, 27 rows of 0.03 m) after 28 steps; the tee has one trailing-edge x, so it
# has no node in the ramp.
@pytest.mark.parametrize(("craft", "free_wake_m", "steps"),
                         [("boat", math.inf, 8), ("tee", math.inf, 8), ("boat", 0.0, 30)])
def test_corners_with_equal_bits_before_the_move_have_equal_bits_after_it(
    craft, free_wake_m, steps
):
    if craft == "boat":
        _, lay = BOAT
    else:
        vessel, mesh = tee(0.0)
        lay = layout(vessel, mesh)
    in_ramp = False
    for out, rows, lead in run(lay, free_wake_m, steps):
        before = np.concatenate((out.wake.corners.reshape(-1, 3),
                                 out.wake.junction.lead.reshape(-1, 3)))
        after = np.concatenate((rows.reshape(-1, 3), lead.reshape(-1, 3)))
        assert after.tobytes() != before.tobytes()                # the nodes moved
        _, group = np.unique(before, axis=0, return_inverse=True)
        group = group.reshape(-1)
        assert len(np.unique(group)) < len(group)          # some corners share a node
        _, after_group = np.unique(after, axis=0, return_inverse=True)
        after_group = after_group.reshape(-1)
        # Each group of before has one value after the move.
        first = np.full(group.max() + 1, -1)
        first[group] = after_group
        assert np.array_equal(first[group], after_group)
        # A group with a weight between 0 and 1 and more than one corner.
        weight = node_weights(before, out.geometry.te_nodes, free_wake_m, NU[0] * SETTINGS.dt_s)
        size = np.bincount(group)
        in_ramp |= bool(np.any((weight > 0.0) & (weight < 1.0) & (size[group] > 1)))
    assert in_ramp == (free_wake_m == 0.0)


def test_a_node_in_the_ramp_moves_by_its_weight():
    _, lay = BOAT
    settings = dataclasses.replace(SETTINGS, free_wake_m=0.0)
    out, _, _ = run(lay, 0.0, 30)[-1]      # 30 steps: the wake of the front part is in the ramp
    row_m = NU[0] * settings.dt_s
    rows = out.wake.corners.reshape(-1, len(lay.te_ring), 4, 3)
    lead = out.wake.junction.lead
    points = wake_nodes(lay.strip_line, rows, lead)
    weight = node_weights(points, out.geometry.te_nodes, 0.0, row_m)
    ramp = (weight > 0.0) & (weight < 1.0)
    assert np.any(ramp) and np.any(weight == 0.0) and np.any(weight == 1.0)
    new_rows, new_lead = free_wake.wake_free(lay, settings, out.geometry, out.gamma, out.wake,
                                             rows, out.wake_gamma, lead, row_m)
    moved = wake_nodes(lay.strip_line, new_rows, new_lead)
    velocity = node_velocity(points[ramp], lay, out.geometry, out.gamma, out.wake,
                             out.wake_gamma, settings.wake_core)
    expected = weight[ramp, None] * settings.dt_s * velocity
    assert np.allclose(moved[ramp] - points[ramp], expected, rtol=1e-12, atol=1e-15)
    assert np.all(np.any(moved[ramp] != points[ramp], axis=-1))
    still = weight == 0.0
    assert moved[still].tobytes() == points[still].tobytes()


def test_the_start_corners_move_also_when_no_row_is_shed():
    # The first step in forward motion sheds no row. (Rule 9 of amendment 1: a step with
    # nu[0] <= 0 moves no node, see the tests of rule 9 below.)
    _, lay = BOAT
    settings = dataclasses.replace(SETTINGS, free_wake_m=math.inf)
    result = run(lay, math.inf, 6)
    out, _, lead = result[0]
    before = out.wake.junction.lead
    assert lead.tobytes() != before.tobytes()
    _, expected_lead = _nodes_moved(lay, out, settings)
    assert lead.tobytes() == expected_lead.tobytes()
    # At the first step there is no row: the nodes are the start corners only.
    assert len(out.wake.corners) == 0
    v = node_velocity(wake_nodes(lay.strip_line, np.zeros((0, len(lay.te_ring), 4, 3)),
                                 out.wake.junction.lead),
                      lay, out.geometry, out.gamma, out.wake, out.wake_gamma, 1.0)
    line_strip, line_side = node_lines(lay.strip_line)
    at_line = out.wake.junction.lead[line_strip, line_side] + SETTINGS.dt_s * v
    np.testing.assert_array_equal(lead[line_strip, line_side], at_line)


def test_a_new_row_is_closed_on_the_row_behind_it():
    _, lay = BOAT
    for out, rows, _ in run(lay, math.inf, 6)[1:]:
        if len(rows) < 2:
            continue
        assert rows[0][:, 3].tobytes() == rows[1][:, 0].tobytes()
        assert rows[0][:, 2].tobytes() == rows[1][:, 1].tobytes()
        assert rows.tobytes() != out.wake.corners.tobytes()


def test_a_wake_node_that_is_not_finite_is_a_fault_and_the_state_keeps_its_values(monkeypatch):
    _, lay = BOAT
    settings = dataclasses.replace(SETTINGS, free_wake_m=math.inf)
    state = FlowState.start(lay)
    for _ in range(3):
        assert isinstance(step(lay, settings, state, StepInput(NU, {})), StepOutput)
    before = (state.steps_done, state.wake_rows, state.lead, state.gamma)
    monkeypatch.setattr(free_wake, "node_velocity",
                        lambda *a, **k: np.full((len(a[0]), 3), np.nan))
    out = step(lay, settings, state, StepInput(NU, {}))
    assert isinstance(out, StepFault)
    assert out.health[-1] == "fault, not a number in the wake" == free_wake.WAKE_FAULT
    assert state.steps_done == before[0]
    assert state.wake_rows is before[1] and state.lead is before[2] and state.gamma is before[3]


def test_a_march_in_two_parts_equals_one_march_with_the_free_wake():
    _, lay = BOAT
    settings = dataclasses.replace(SETTINGS, free_wake_m=0.0)
    whole = march(lay, MarchInput(np.tile(NU, (10, 1)), ({},) * 10, None), settings)
    first = march(lay, MarchInput(np.tile(NU, (4, 1)), ({},) * 4, None), settings)
    second = march(lay, MarchInput(np.tile(NU, (6, 1)), ({},) * 6, None), settings,
                   state=first.state)
    assert whole.part_wrench.tobytes() == np.concatenate(
        (first.part_wrench, second.part_wrench)).tobytes()
    assert whole.gamma.tobytes() == np.concatenate((first.gamma, second.gamma)).tobytes()
    assert whole.wake_corners.tobytes() == second.wake_corners.tobytes()
    fixed = march(lay, MarchInput(np.tile(NU, (10, 1)), ({},) * 10, None),
                  dataclasses.replace(settings, free_wake_m=None))
    assert whole.wake_corners.tobytes() != fixed.wake_corners.tobytes()   # the nodes moved


def test_wake_core_0_with_the_free_wake_is_finite_on_a_lone_wing():
    _, lay = plate(6.0, 0.1, 4, 8)
    alpha = math.radians(5.0)
    nu = np.array([6.0 * math.cos(alpha), 0.0, 6.0 * math.sin(alpha), 0.0, 0.0, 0.0])
    for out, rows, lead in run(lay, math.inf, 12, nu=nu, wake_core=0.0):
        assert np.all(np.isfinite(out.loads.part_wrench))
        assert np.all(np.isfinite(rows)) and np.all(np.isfinite(lead))
        assert lead.tobytes() != out.wake.junction.lead.tobytes()         # the nodes moved


# Rule 9 of amendment 1 (design 19.31): no node is free on a step with nu[0] <= 0.


def _march_with(lay, free_wake_m, nus, stop_none=False):
    """Steps with the `nus` (n, 6) from a new state; `free_wake_m` for each step. With
    `stop_none`, a step with `nu[0] <= 0` gets None (rule 9 made by hand). Returns the state
    after each step as `(output, rows, lead)`."""
    state = FlowState.start(lay)
    result = []
    for nu in nus:
        value = None if stop_none and not nu[0] > 0.0 else free_wake_m
        settings = dataclasses.replace(SETTINGS, free_wake_m=value)
        out = step(lay, settings, state, StepInput(nu, {}))
        assert isinstance(out, StepOutput), out
        result.append((out, state.wake_rows, state.lead))
    return result


def _with_surge(surge):
    nu = NU.copy()
    nu[0] = surge
    return nu


@pytest.mark.parametrize("surge", [0.0, -0.0, -1.0])
def test_no_node_moves_on_a_step_with_no_forward_motion(surge):
    _, lay = BOAT
    nu = _with_surge(surge)
    base = FlowState.start(lay)
    for _ in range(6):
        out = step(lay, dataclasses.replace(SETTINGS, free_wake_m=0.0), base, StepInput(NU, {}))
        assert isinstance(out, StepOutput)
    # The 6 forward steps moved a node: the test cannot pass with no free node.
    none = _march_with(lay, None, [NU] * 6)
    assert base.wake_rows.tobytes() != none[-1][1].tobytes()
    results = []
    for value in (0.0, None):
        state = copy.deepcopy(base)
        out = step(lay, dataclasses.replace(SETTINGS, free_wake_m=value), state,
                   StepInput(nu, {}))
        assert isinstance(out, StepOutput)
        results.append((out, state))
    (out_a, st_a), (out_b, st_b) = results
    assert st_a.wake_rows.tobytes() == st_b.wake_rows.tobytes()
    assert st_a.lead.tobytes() == st_b.lead.tobytes()
    assert out_a.loads.part_wrench.tobytes() == out_b.loads.part_wrench.tobytes()


def test_the_nodes_are_free_again_after_a_stop():
    _, lay = BOAT
    nus = [NU] * 6 + [_with_surge(0.0)] * 3 + [NU] * 2
    free = _march_with(lay, 0.0, nus)
    by_hand = _march_with(lay, 0.0, nus, stop_none=True)
    for (out_a, rows_a, lead_a), (out_b, rows_b, lead_b) in zip(free, by_hand, strict=True):
        assert rows_a.tobytes() == rows_b.tobytes()
        assert lead_a.tobytes() == lead_b.tobytes()
        assert out_a.loads.part_wrench.tobytes() == out_b.loads.part_wrench.tobytes()
    # Strong form: from the state after the stop steps, one forward step with the default
    # moves nodes, and one with None does not. A march with no free node after the stop fails.
    state = FlowState.start(lay)
    for nu in nus[:9]:
        out = step(lay, dataclasses.replace(SETTINGS, free_wake_m=0.0), state,
                   StepInput(nu, {}))
        assert isinstance(out, StepOutput), out
    after = []
    for value in (0.0, None):
        copied = copy.deepcopy(state)
        out = step(lay, dataclasses.replace(SETTINGS, free_wake_m=value), copied,
                   StepInput(NU, {}))
        assert isinstance(out, StepOutput), out
        after.append(copied)
    assert after[0].wake_rows.tobytes() != after[1].wake_rows.tobytes()
    assert after[0].lead.tobytes() != after[1].lead.tobytes()


def test_a_lone_wing_with_the_default_has_the_bits_of_none_in_a_stop_and_in_reverse():
    # This test passes because the reverse is short (3 steps at -1 m/s: 15 mm, under the
    # about 36 mm that the first forward step takes back). It does not show the bits of None
    # after a longer reverse: a wake node ahead of the trailing edge is free by rule 3, also
    # on a lone wing (10 steps at -1 m/s: 1.611 N of 229 N; ruling A2, a stated limit).
    _, lay = plate(6.0, 0.1, 4, 8)
    forward = np.array([6.0, 0.0, 0.3, 0.0, 0.0, 0.0])
    stop = forward.copy()
    stop[0] = 0.0
    reverse = forward.copy()
    reverse[0] = -1.0
    nus = [forward] * 5 + [stop] * 3 + [reverse] * 3 + [forward] * 4
    a = _march_with(lay, 0.0, nus)
    b = _march_with(lay, None, nus)
    for (out_a, _, _), (out_b, _, _) in zip(a, b, strict=True):
        assert out_a.loads.part_wrench.tobytes() == out_b.loads.part_wrench.tobytes()
    assert a[-1][1].tobytes() == b[-1][1].tobytes()
    assert a[-1][2].tobytes() == b[-1][2].tobytes()


@pytest.mark.reference_slow
@pytest.mark.validation_slow
def test_the_settled_load_is_smooth_in_the_rake():
    """Design 19.31, amendment 2, test C1: the reference boat at its trim pitch and 6 m/s, the
    rake from -0.74 to -0.64 deg in steps of 0.01 deg in one running march. The settled vertical
    force and pitch moment are within 0.002 N and 0.002 N m of a parabola in the rake. The
    switch of the free limit gave 0.0175 N and 0.0133 N m (a jump of one row of nodes)."""
    speed, theta = 6.0, np.radians(1.1672874354548317)
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=speed,
                                  speed_range_ms=(4.0, 10.0))
    model = hs.Config(dt_s=0.005).model
    lay = layout(vessel, hs.mesh(vessel, plan))
    settings = FlowSettings(dt_s=0.005, te_fraction=model.te_fraction,
                            wake_length_m=default_wake_length_m(lay), density_kgm3=1025.0,
                            wake_core=model.wake_core, free_wake_m=model.free_wake_m)
    assert settings.free_wake_m == 0.0
    rake_part = vessel.parts.rake.angle
    nu = np.array([speed * np.cos(theta), 0.0, speed * np.sin(theta), 0.0, 0.0, 0.0])
    rakes = np.arange(-0.74, -0.6399, 0.01)
    state = FlowState.start(lay)
    loads = []
    for k, rake in enumerate(np.radians(rakes)):
        wrenches = []
        for _ in range(250 if k == 0 else 120):
            out = step(lay, settings, state, StepInput(nu, {rake_part: float(rake)}, None))
            assert isinstance(out, StepOutput), out
            wrenches.append(np.asarray(out.loads.part_wrench))
        loads.append(np.mean(wrenches[-20:], axis=0).sum(axis=0)[[2, 4]])
    loads = np.array(loads)
    distance = []
    for column in (0, 1):
        fit = np.polyval(np.polyfit(rakes, loads[:, column], 2), rakes)
        distance.append(float(np.abs(loads[:, column] - fit).max()))
    print(f"C1 reference: off the parabola Fz {distance[0]:.5f} N, My {distance[1]:.5f} N m")
    assert max(distance) < 0.002, f"Fz {distance[0]:.5f} N, My {distance[1]:.5f} N m from a parabola"
