"""The thinning of the tap (design 6.3 of the live desk): the pose gate by sim time and wall
time, the batches of the plot channels with their cap, and the count of lost steps."""

from __future__ import annotations

import numpy as np
import pytest
from hydrosandbox_studio.tap.thin import (
    BATCH_S,
    MOST_SAMPLES,
    POSE_SIM_S,
    POSE_WALL_S,
    Batches,
    Lost,
    PoseGate,
)


def test_the_constants_are_those_of_the_design():
    assert (POSE_SIM_S, POSE_WALL_S, BATCH_S, MOST_SAMPLES) == (0.020, 0.020, 0.1, 4000)


def test_a_pose_is_due_when_20_ms_of_sim_time_and_20_ms_of_wall_time_passed():
    gate = PoseGate()
    assert gate.due(0.0, 100.0)
    assert not gate.due(0.015, 100.03)  # wall time passed, sim time not
    assert not gate.due(0.025, 100.01)  # sim time passed, wall time not
    assert gate.due(0.020, 100.02)
    assert not gate.due(0.040, 100.039)
    assert gate.due(0.040, 100.040)


def test_a_lockstep_burst_at_one_wall_instant_gives_one_pose_at_that_instant():
    gate = PoseGate()
    due = [gate.due(0.005 * k, 7.0) for k in range(1, 11)]
    assert due == [True] + [False] * 9
    # the newest record of the burst is due at the next wall period
    assert gate.due(0.050, 7.02)


def test_a_stopped_stream_sends_its_last_record_at_the_wall_period():
    gate = PoseGate()
    assert gate.due(1.000, 0.0)
    assert not gate.due(1.005, 0.5)  # one step of a paused plant: 5 ms of sim time
    assert not gate.due(1.005, 0.01, stopped=True)  # the wall gate still holds
    assert gate.due(1.005, 0.5, stopped=True)


def test_a_reset_of_the_gate_makes_the_next_record_due():
    gate = PoseGate()
    assert gate.due(5.0, 1.0)
    gate.reset()
    assert gate.due(0.0, 1.001)  # a new epoch: the sim time is back at 0


def test_a_batch_comes_each_100_ms_of_wall_time():
    batches = Batches()
    batches.add("a", 0.0, 1.0)
    first = batches.flush(10.0)
    assert first is not None and [b.channel for b in first] == ["a"]
    batches.add("a", 0.005, 2.0)
    assert batches.flush(10.05) is None
    batches.add("b", 0.010, 3.0)
    second = batches.flush(10.1)
    assert second is not None
    assert [(b.channel, b.times.tolist(), b.values.tolist(), b.thinned_by) for b in second] == [
        ("a", [0.005], [2.0], 1), ("b", [0.010], [3.0], 1)]
    assert second[0].times.dtype == np.float64 and second[0].values.dtype == np.float32
    assert batches.flush(10.2) == []  # due, with no sample


def test_the_cap_of_4000_samples_of_a_channel_takes_each_k_th_sample():
    batches = Batches()
    for k in range(4000):
        batches.add("full", k * 1e-4, float(k))
    for k in range(4002):
        batches.add("over", k * 1e-4, float(k))
    for k in range(10_001):
        batches.add("large", k * 1e-4, float(k))
    found = {b.channel: b for b in batches.flush(0.0) or []}
    assert (found["full"].thinned_by, found["full"].values.size) == (1, 4000)
    assert found["over"].thinned_by == 2 and found["over"].values.size <= 4000
    assert found["large"].thinned_by == 3 and found["large"].values.size <= 4000
    # the newest sample is kept, and the step between kept samples is k
    newest = {"full": 3999.0, "over": 4001.0, "large": 10_000.0}
    for batch in found.values():
        assert batch.values[-1] == newest[batch.channel]
        assert set(np.diff(batch.values).tolist()) == {float(batch.thinned_by)}
        assert batch.times.size == batch.values.size


def test_a_clear_drops_the_samples_that_wait_and_counts_them():
    batches = Batches()
    batches.add("a", 0.0, 1.0)
    batches.add("a", 0.005, 1.0)
    batches.add("b", 0.0, 1.0)
    assert batches.clear() == 2
    assert batches.flush(0.0) == []
    assert batches.clear() == 0


@pytest.mark.parametrize(("steps", "gaps"), [
    ([0, 1, 2, 3], [0, 0, 0, 0]),
    ([0, 1, 4, 5], [0, 0, 2, 0]),
    ([7, 7, 7, 8], [0, 0, 0, 0]),  # the repeats of a waiting plant
    ([100, 3, 4, 9], [0, 0, 0, 4]),  # a lower step: a new count
])
def test_lost_counts_the_gaps_of_the_step(steps, gaps):
    lost = Lost()
    assert [lost.count(step) for step in steps] == gaps


def test_a_reset_of_lost_starts_the_count_again():
    lost = Lost()
    lost.count(10)
    lost.reset()
    assert lost.count(20) == 0
