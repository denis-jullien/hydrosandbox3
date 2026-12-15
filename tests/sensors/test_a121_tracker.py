"""The A121 tracker (sensors design 6.4 and 7; plan task 7).

The golden data come from the firmware repository (`tests/data/sensors/SOURCE.md`). The values of
`tracker_at_period` in `RECORDED` are the output of the C function `a121_tracker_at_period` of
commit a6ea2a5 (see `SOURCE.md`).
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest
from a121_golden import amplitude_of, load_golden

from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sensors.a121_tracker import (
    A121_TRACKER_REF_PERIOD_S,
    TrackerConfig,
    TrackerState,
    a121_distance_process,
    tracker_at_period,
    tracker_rescale,
)
from hydrosandbox.sensors.element import Status

T0 = A121_TRACKER_REF_PERIOD_S
START, STEP, LEN = 0.2, 0.0025, 200


def bump(x: float, height: float = 1.0) -> np.ndarray:
    """A noise-free amplitude profile: a Gaussian of 3 points sigma at the range `x`."""
    i = np.arange(LEN, dtype=np.float64)
    return height * np.exp(-0.5 * ((START + i * STEP - x) / (3 * STEP)) ** 2)


def run(state: TrackerState, cfg: TrackerConfig, amp: np.ndarray, n: int = 1):
    return [a121_distance_process(state, cfg, START, STEP, amp) for _ in range(n)]


def test_python_matches_golden() -> None:
    g = load_golden()
    amp = amplitude_of(g["iq"])
    start, step = float(g["start_m"]), float(g["step_m"])
    cfg, state = TrackerConfig(), TrackerState()
    out = [a121_distance_process(state, cfg, start, step, a) for a in amp]
    dist = np.array([r.distance_m for r in out])
    assert np.abs(dist - g["dist_track"]).max() < 1e-5
    status = [r.status for r in out]
    assert status[:33] == [Status.ACQUIRING] * 33
    assert set(status[33:3000]) <= {Status.MEASURED, Status.COASTING}
    for r in out:  # the index is the selected point; None only while coasting
        assert (r.index is None) == (r.status is Status.COASTING)


def test_state_copy_is_independent() -> None:
    cfg, s = TrackerConfig(), TrackerState()
    run(s, cfg, bump(0.3), 5)
    c = s.copy()
    run(s, cfg, bump(0.3), 40)
    assert c.locked is False and len(c.acq) == 5 and s.locked


# Output of `a121_tracker_at_period` (alpha 0.5, beta 0.1, 20 coast, 33 acq): ratio of the
# periods, n_acq, max_coast, alpha, beta.
RECORDED = [
    (0.5, 63, 40, 0.2928932309150696, 0.029545068740844727),
    (2.0, 17, 10, 0.75, 0.29000014066696167),
    (3.0, 11, 7, 0.875, 0.4810001254081726),
    (3.5, 9, 6, 0.9116116166114807, 0.5656198263168335),
    (329 / 50, 5, 3, 0.9895474314689636, 0.8888146877288818),
    (0.1, 63, 200, 0.06696701049804688, 0.001354813575744629),
    (100.0, 1, 1, 1.0, 1.0),
]


@pytest.mark.parametrize(("ratio", "n_acq", "coast", "alpha", "beta"), RECORDED)
def test_rescale_matches_c_values(ratio, n_acq, coast, alpha, beta) -> None:
    out = tracker_at_period(TrackerConfig(), T0, ratio * T0)
    assert (out.n_acq, out.max_coast) == (n_acq, coast)
    assert out.alpha == pytest.approx(alpha, abs=1e-6)
    assert out.beta == pytest.approx(beta, abs=1e-6)
    assert (out.gate_m, out.level, out.skip) == (0.06, 0.3, 1)


@pytest.mark.parametrize(
    ("ratio", "n_acq", "coast"),
    [(1.1, 31, 18), (0.55, 61, 36), (1.0 + 1e-3, 33, 20), (1.25, 27, 16), (1.5, 23, 13)],
)
def test_counts_equal_c_at_float32_boundaries(ratio, n_acq, coast) -> None:
    """The float32 floor and round of the C code: ratio 1.1 gives 31 (float64 gives 29) and
    0.55 gives 61 (float64 gives 59). Values from `a121_tracker_at_period` built with gcc."""
    out = tracker_at_period(TrackerConfig(), T0, ratio * T0)
    assert (out.n_acq, out.max_coast) == (n_acq, coast)


def test_real_poles_match_c() -> None:
    cfg = TrackerConfig(alpha=0.5, beta=0.05)  # two positive real poles
    out = tracker_at_period(cfg, T0, 2 * T0)
    assert (out.n_acq, out.max_coast) == (17, 10)
    assert out.alpha == pytest.approx(0.75, abs=1e-6)
    assert out.beta == pytest.approx(0.14749979972839355, abs=1e-6)
    out = tracker_at_period(cfg, T0, 1.5 * T0)
    assert out.beta == pytest.approx(0.09628164768218994, abs=1e-6)


def test_pole_mapping_matches_numpy() -> None:
    for k in (0.5, 2.0, 3.5):
        poles = np.roots([1.0, -(2.0 - 0.5 - 0.1), 1.0 - 0.5]).astype(complex) ** k
        beta = 2.0 - (1.0 - 0.5**k) - np.sum(poles).real
        assert tracker_at_period(TrackerConfig(), T0, k * T0).beta == pytest.approx(beta, abs=2e-6)


def test_equal_or_bad_periods_return_the_same_values() -> None:
    cfg = TrackerConfig(gate_m=0.05, alpha=0.4)
    assert tracker_at_period(cfg, T0, T0) == cfg
    for ref_p, p in [
        (T0, 0.0),
        (T0, -T0),
        (T0, math.nan),
        (T0, math.inf),
        (0.0, T0),
        (math.nan, T0),
    ]:
        assert tracker_at_period(cfg, ref_p, p) == cfg


def test_rescale_keeps_range_rate_and_coast_time() -> None:
    cfg = tracker_at_period(TrackerConfig(), T0, 2 * T0)  # max_coast 10
    s = TrackerState(x=0.4, v=0.004, coast=6, locked=True)
    tracker_rescale(s, cfg, T0, 2 * T0)
    assert s.x == 0.4 and s.locked
    assert s.v == pytest.approx(0.008)  # 0.004 m per T0 is 0.008 m per 2 T0
    assert s.coast == 3


def test_rescale_coast_beyond_max_reacquires() -> None:
    s = TrackerState(x=0.4, coast=12, locked=True, acq=[0.4] * 5)
    tracker_rescale(s, TrackerConfig(), 2 * T0, T0)  # 12 frames of 2 T0 is 24 frames of T0
    assert not s.locked and s.acq == []


def test_rescale_acquiring_keeps_samples() -> None:
    s = TrackerState(acq=[0.3] * 7)
    tracker_rescale(s, TrackerConfig(), T0, 3 * T0)
    assert not s.locked and s.acq == [0.3] * 7


@pytest.mark.parametrize(
    "periods", [(T0, T0), (T0, 0.0), (0.0, T0), (T0, math.inf), (math.nan, T0)]
)
def test_rescale_guard(periods) -> None:
    s = TrackerState(x=0.4, v=0.004, coast=6, locked=True)
    tracker_rescale(s, TrackerConfig(), *periods)
    assert (s.x, s.v, s.coast, s.locked) == (0.4, 0.004, 6, True)


def test_acquire_then_measure_then_coast() -> None:
    cfg, s = TrackerConfig(), TrackerState()
    acq = run(s, cfg, bump(0.30), 33)
    assert [r.status for r in acq] == [Status.ACQUIRING] * 33 and s.locked
    # a jump of 50 mm is inside the gate of 60 mm
    jump = run(s, cfg, bump(0.35))
    assert jump[0].status is Status.MEASURED
    assert jump[0].distance_m == pytest.approx(0.35, abs=1e-3)
    # a peak 0.3 m away is outside the gate: the tracker coasts on its prediction
    far = run(s, cfg, bump(0.65), 25)
    status = [r.status for r in far]
    assert status[:20] == [Status.COASTING] * 20
    assert status[20:] == [Status.ACQUIRING] * 5
    assert all(r.index is None and r.amplitude == 0.0 for r in far[:20])
    assert not s.locked and len(s.acq) == 5


def test_gate_edge() -> None:
    """A jump of exactly the gate is MEASURED, one step more is not. The values are exact in
    float32: start 0.25, step 1/32, gate 1/16 (two steps), prediction 0.5, and a sweep with one
    point (the neighbours are 0, so the parabola offset is 0). So `z - pred` is 1/16 or 3/32
    with no rounding and `best_d <= gate` is decided exactly."""
    cfg = TrackerConfig(gate_m=0.0625)
    start, step = 0.25, 0.03125

    def locked() -> TrackerState:
        return TrackerState(x=0.5, v=0.0, locked=True)

    def sweep(i: int) -> np.ndarray:
        a = np.zeros(20)
        a[i] = 1.0
        return a

    on_edge = a121_distance_process(locked(), cfg, start, step, sweep(10))  # 0.5625
    assert on_edge.status is Status.MEASURED and on_edge.distance_m == 0.5625
    beyond = a121_distance_process(locked(), cfg, start, step, sweep(11))  # 0.59375
    assert beyond.status is Status.COASTING and beyond.distance_m == 0.5


def test_hull_echo_pick_when_acquired_on_it() -> None:
    cfg, s = TrackerConfig(), TrackerState()
    # a weak first peak (20 % of the maximum) and a strong echo at twice the range
    first = bump(0.30, 0.2) + bump(0.60)
    run(s, cfg, first, 33)
    assert s.locked and s.x == pytest.approx(0.60, abs=2e-3)
    # the near peak returns above the level (50 %): the tracker stays on the far one
    both = bump(0.30, 0.5) + bump(0.60)
    out = run(s, cfg, both, 30)
    assert all(r.status is Status.MEASURED for r in out)
    assert all(abs(r.distance_m - 0.60) < 2e-3 for r in out)


def test_config_refuses_bad_values() -> None:
    bads: tuple[dict[str, Any], ...] = (
        {"level": 0.0},
        {"level": 1.5},
        {"gate_m": 0.0},
        {"gate_m": math.nan},
        {"n_acq": 32},
        {"n_acq": 65},
        {"max_coast": 0},
        {"alpha": 1.2},
        {"skip": 0},
    )
    for bad in bads:
        with pytest.raises(InvalidDefinition):
            TrackerConfig(**bad)
    assert dataclasses.is_dataclass(TrackerConfig()) and TrackerConfig().skip == 1


def test_sweep_must_be_one_dimensional() -> None:
    with pytest.raises(ValueError, match="1-D"):
        a121_distance_process(TrackerState(), TrackerConfig(), START, STEP, np.zeros((2, 5)))
