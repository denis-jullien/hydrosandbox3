"""The merged rows of the far wake (`reference.far_wake`)."""

import dataclasses
import itertools

import numpy as np
import pytest

from hydrosandbox.solver.reference.far_wake import merged_wake, row_groups
from hydrosandbox.solver.reference.kernels import induced_velocity
from hydrosandbox.solver.reference.wake import StepWake

ROW_M, SPAN_M = 0.1, 0.5


def _wake(count, strips=2, ahead_m=0.0):
    """`count` straight rows of `strips` rings behind a trailing edge at x = 0. `ahead_m`: the
    place of the leading side of the first row ahead of it."""
    rows = np.zeros((count, strips, 4, 3))
    for k in range(count):
        for s in range(strips):
            front, aft = ahead_m - k * ROW_M, ahead_m - (k + 1) * ROW_M
            rows[k, s] = [(front, s * SPAN_M, 0.0), (front, (s + 1) * SPAN_M, 0.0),
                          (aft, (s + 1) * SPAN_M, 0.0), (aft, s * SPAN_M, 0.0)]
    nodes = np.zeros((strips, 2, 3))
    core = np.arange(count * strips * 4, dtype=np.float64).reshape(-1, 4)
    wake = StepWake(rows.reshape(-1, 4, 3), core_m=core, part=np.tile(np.arange(strips), count))
    return rows, nodes, wake


def test_a_group_is_not_longer_than_the_share_of_its_distance_behind_the_craft():
    rows, nodes, _ = _wake(60)
    first = row_groups(rows, nodes, 0.2)
    assert first[0] == 0 and first[-1] == 60 and np.all(np.diff(first) >= 1)
    for start, end in itertools.pairwise(first):
        assert end - start == 1 or (end - start) * ROW_M <= 0.2 * start * ROW_M + 1e-9
    # Two rows together need 1 m behind the craft at the share 0.2: row 10, or row 11 by the
    # rounding of the sum.
    assert next(a for a, b in itertools.pairwise(first) if b - a > 1) in (10, 11)
    assert len(first) - 1 < 30


def test_rows_ahead_of_the_aftmost_trailing_edge_are_not_merged():
    rows, nodes, _ = _wake(60, ahead_m=3.0)
    first = row_groups(rows, nodes, 0.2)
    np.testing.assert_array_equal(first[:40], np.arange(40))
    assert len(first) - 1 < 60


@pytest.mark.parametrize("count", [0, 1, 5])
def test_with_share_0_or_no_far_row_the_wake_is_the_wake_of_the_step(count):
    rows, nodes, wake = _wake(count)
    gamma = np.arange(count * 2, dtype=np.float64).reshape(count, 2)
    for share in (0.0, 0.2):
        made, circulation = merged_wake(wake, rows, gamma, nodes, share)
        assert made is wake
        np.testing.assert_array_equal(circulation, gamma.reshape(-1))


def test_a_merged_ring_joins_its_rows_and_keeps_the_circulation_times_length():
    rows, nodes, wake = _wake(60)
    rows[:, :, :, 0] *= 1.0 + 0.1 * np.linspace(0.0, 1.0, 1)      # equal rows
    gamma = np.random.default_rng(1).uniform(0.5, 1.5, (60, 2))
    made, circulation = merged_wake(wake, rows, gamma, nodes, 0.2)
    first = row_groups(rows, nodes, 0.2)
    groups = len(first) - 1
    corners = made.corners.reshape(groups, 2, 4, 3)
    length = corners[:, :, 0, 0] - corners[:, :, 3, 0]
    np.testing.assert_allclose((circulation.reshape(groups, 2) * length).sum(axis=0),
                               (gamma * 0.1 * (rows[0, 0, 0, 0] - rows[0, 0, 3, 0]) / 0.1
                                ).sum(axis=0))
    # Closed: the aft side of a group is the leading side of the next one.
    np.testing.assert_array_equal(corners[:-1, :, 3], corners[1:, :, 0])
    np.testing.assert_array_equal(corners[:-1, :, 2], corners[1:, :, 1])
    alone = np.flatnonzero(np.diff(first) == 1)
    np.testing.assert_array_equal(circulation.reshape(groups, 2)[alone], gamma[first[alone]])
    assert made.core_m is not None and wake.core_m is not None and made.part is not None
    radii, old = made.core_m.reshape(groups, 2, 4), wake.core_m.reshape(60, 2, 4)
    np.testing.assert_array_equal(radii[:, :, [0, 1, 3]], old[first[:-1]][:, :, [0, 1, 3]])
    np.testing.assert_array_equal(radii[:, :, 2], old[first[1:] - 1][:, :, 2])
    np.testing.assert_array_equal(made.part, np.tile([0, 1], groups))


def test_the_velocity_of_the_merged_wake_at_the_craft_is_that_of_the_rows():
    rows, nodes, wake = _wake(60)
    wake = dataclasses.replace(wake, core_m=None, part=None)
    gamma = 1.0 + 0.3 * np.sin(0.7 * np.arange(60))[:, None] * np.ones((1, 2))
    points = np.array([(0.2, 0.1, 0.05), (0.5, 0.6, -0.1), (0.05, 0.9, 0.0)])
    full = induced_velocity(points, wake.corners, gamma.reshape(-1))
    errors = []
    for share in (0.4, 0.2, 0.1):
        made, circulation = merged_wake(wake, rows, gamma, nodes, share)
        got = induced_velocity(points, made.corners, circulation)
        errors.append(np.abs(got - full).max() / np.abs(full).max())
    assert errors[0] < 2e-3 and errors[1] < 5e-4 and errors[2] < errors[0], errors
