"""The sample element: clock, delay queue, noise streams (sensors design, sections 3 and 6)."""

from __future__ import annotations

import math

import numpy as np

from hydrosandbox.sensors.element import (
    Clock,
    DelayQueue,
    NoiseSource,
    Sample,
    Status,
    density_to_sigma,
    quantize,
)


def _sample(t_sample: float, t_available: float) -> Sample:
    return Sample("s", t_sample, t_available, 0.0, Status.OK)


def test_status_firmware_values() -> None:
    assert [Status.MEASURED.value, Status.COASTING.value, Status.ACQUIRING.value] == [0, 1, 2]


def test_clock_times_no_loss_no_double() -> None:
    clock = Clock(period_s=1 / 380, phase_s=0.0013)
    dt, n = 0.005, 1000
    instants: list[float] = []
    for i in range(n):
        instants.extend(clock.times(i * dt, (i + 1) * dt))
    assert len(set(instants)) == len(instants)
    assert instants == sorted(instants)
    expected = math.floor((n * dt - 0.0013) * 380)
    assert abs(len(instants) - expected) <= 1


def test_clock_edge() -> None:
    clock = Clock(0.005)
    assert clock.times(0.0, 0.005) == (0.0,)
    assert clock.times(0.005, 0.010) == (0.005,)


def test_clock_slower_than_step() -> None:
    clock = Clock(0.020)
    counts = [len(clock.times(i * 0.005, (i + 1) * 0.005)) for i in range(4)]
    assert sorted(counts) == [0, 0, 0, 1]


def test_delay_queue_orders_and_releases_once() -> None:
    queue = DelayQueue()
    queue.push(_sample(0.0, 0.012))
    queue.push(_sample(0.002, 0.007))
    queue.push(_sample(0.001, 0.007))
    first = queue.release(0.005, 0.010)
    assert [s.t_sample_s for s in first] == [0.001, 0.002]
    assert queue.release(0.005, 0.010) == ()
    second = queue.release(0.010, 0.015)
    assert [s.t_available_s for s in second] == [0.012]


def test_delay_longer_than_many_steps() -> None:
    queue = DelayQueue()
    queue.push(_sample(0.0, 0.052))
    seen = [i for i in range(20) if queue.release(i * 0.005, (i + 1) * 0.005)]
    assert seen == [10]


def test_delay_queue_copy_is_independent() -> None:
    queue = DelayQueue()
    queue.push(_sample(0.0, 0.007))
    other = queue.copy()
    assert len(queue.release(0.005, 0.010)) == 1
    assert len(other.release(0.005, 0.010)) == 1


def test_noise_streams_independent_and_repeatable() -> None:
    a = NoiseSource(7, "gyro").white(1.0, 8)
    assert np.array_equal(a, NoiseSource(7, "gyro").white(1.0, 8))
    assert not np.array_equal(a, NoiseSource(7, "accel").white(1.0, 8))
    assert not np.array_equal(a, NoiseSource(8, "gyro").white(1.0, 8))
    NoiseSource(7, "accel").white(1.0, 8)
    assert np.array_equal(a, NoiseSource(7, "gyro").white(1.0, 8))


def test_noise_density() -> None:
    sigma = density_to_sigma(0.14e-3 * 9.81, 260.0)
    assert math.isclose(sigma, 0.14e-3 * 9.81 * math.sqrt(260.0))
    values = NoiseSource(1, "accel").white(sigma, 200000)
    assert abs(values.std() / sigma - 1.0) < 0.02


def test_white_shape() -> None:
    assert NoiseSource(1, "x").white(1.0).shape == ()
    assert NoiseSource(1, "x").white(1.0, (3, 2)).shape == (3, 2)


def test_walk_is_continuous() -> None:
    still = NoiseSource(3, "bias")
    assert [still.walk(0.0, 0.005) for _ in range(5)] == [0.0] * 5
    walker = NoiseSource(3, "bias")
    walker.walk(1.0, 0.005)
    other = walker.copy()
    a = [walker.walk(1.0, 0.005) for _ in range(5)]
    b = [other.walk(1.0, 0.005) for _ in range(5)]
    assert a == b
    other.walk(1.0, 0.005)
    assert walker.walk(1.0, 0.005) != other.walk(1.0, 0.005)


def test_quantize() -> None:
    assert quantize(0.1234, 0.01) == 0.12
