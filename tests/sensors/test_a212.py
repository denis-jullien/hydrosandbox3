"""The A212 surface radar sensor (`hydrosandbox.sensors.a212`).

The numbers of a212sim that the settings stand for are in `tests/data/sensors/a212sim_a212.json`
(origin: `tests/data/sensors/SOURCE.md`)."""

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from flight_craft import with_parts

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.a212 import A212Model, A212Value
from hydrosandbox.sensors.element import Sample, Status
from hydrosandbox.sensors.kinds import (
    ACQUIRING_KIND,
    HOUSING_UNDER_WATER_KIND,
    LOCKED_ON_HULL_ECHO_KIND,
    OUT_OF_RANGE_KIND,
    RADAR_POINTS_AWAY_KIND,
)
from hydrosandbox.sensors.trajectory import StepEnd, trajectory_of

DT_S = 0.005
A212SIM: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "data" / "sensors" / "a212sim_a212.json").read_text())
EXACT = {"range_noise_m": 0.0, "closing_noise_ms": 0.0, "slope_spread": 0.0,
         "slope_floor": 0.0, "slope_noise_across": 0.0}


def _model(**changes: Any) -> A212Model:
    settings: dict[str, Any] = {
        "frame_period_s": 0.01, "frame_measure_s": A212SIM["dwell_s"],
        "range_noise_m": A212SIM["r0_rmse_m"], "closing_noise_ms": A212SIM["wy_rmse_ms"],
        "slope_spread": A212SIM["sigma_ux"], "slope_floor": A212SIM["slope_floor"],
        "slope_noise_across": A212SIM["slope_noise_across"],
        "min_m": 0.3, "max_m": 2.38, "max_angle_deg": 30.0}
    return A212Model("radar", "radar", **{**settings, **changes})


def _attitude(roll: float, pitch: float) -> np.ndarray:
    cr, sr, cp, sp = (math.cos(roll / 2), math.sin(roll / 2), math.cos(pitch / 2),
                      math.sin(pitch / 2))
    return np.array([cr * cp, sr * cp, cr * sp, -sr * sp])


def _fly(model: A212Model, *, height: float = 1.0, velocity: tuple[float, float, float] =
         (12.0, 0.0, 0.0), roll: float = 0.0, pitch: float = 0.0, sea: Sea | None = None,
         time_s: float = 1.0, state: Any = None, start: int = 0) -> tuple[list[Sample], Any, Any]:
    """The samples of a radar at the origin of a craft with the NED `velocity`, the state, and
    the motion: time -> (place NED, rotation)."""
    craft = with_parts(hs.reference_boat(), hs.HeightRadar("radar", (0.0, 0.0, 0.0)))
    state = model.make_state(craft, 1) if state is None else state
    q, v = _attitude(roll, pitch), np.array(velocity)

    def place(t: float) -> np.ndarray:
        return np.array([0.0, 0.0, -height]) + v * t

    def end(i: int) -> StepEnd:
        w, x, y, z = q
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                         [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                         [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
        return StepEnd(i * DT_S, place(i * DT_S), q, np.r_[turn.T @ v, 0.0, 0.0, 0.0])

    samples: list[Sample] = []
    for i in range(start, start + round(time_s / DT_S)):
        samples += state.step(trajectory_of(end(i), end(i + 1), np.zeros(6)), sea)
    return samples, state, place


def _values(samples: list[Sample]) -> list[A212Value]:
    return [s.value for s in samples if s.status is Status.MEASURED]


def test_level_over_calm_water_it_gives_the_height_and_the_sink_speed():
    samples, _, place = _fly(_model(**EXACT), velocity=(12.0, 0.0, 0.2))
    for s in samples[5:]:
        assert s.value.range_m == pytest.approx(-place(s.t_sample_s)[2], abs=1e-9)
        assert s.value.closing_ms == pytest.approx(0.2, abs=1e-9)
        assert (s.value.normal_along, s.value.normal_across) == pytest.approx((0, 0), abs=1e-12)


def test_a_tilted_radar_gives_the_shortest_distance_the_tilt_and_a_part_of_the_speed():
    # The bow up by 5 deg, the starboard side down by 10 deg: the way down in body axes is
    # R^T (0, 0, 1) = (-sin p, sin r cos p, cos r cos p).
    roll, pitch = math.radians(10), math.radians(5)
    value = _values(_fly(_model(**EXACT), roll=roll, pitch=pitch)[0])[-1]
    assert value.range_m == pytest.approx(1.0, abs=1e-9)
    assert value.normal_along == pytest.approx(-math.sin(pitch), abs=1e-9)
    assert value.normal_across == pytest.approx(math.sin(roll) * math.cos(pitch), abs=1e-9)
    # the boresight points forward by cos(roll) sin(pitch): it closes on the water at that part
    assert value.closing_ms == pytest.approx(12 * math.cos(roll) * math.sin(pitch), abs=1e-9)


def test_in_a_sea_it_gives_the_nearest_water_its_slope_and_its_speed():
    sea = Sea.regular(height_m=0.3, period_s=2.5, from_deg=30.0)
    samples, _, place = _fly(_model(**EXACT), sea=sea)
    offsets = np.linspace(-0.4, 0.4, 161)
    grid = np.stack(np.meshgrid(offsets, offsets), -1).reshape(-1, 2)
    checked = 0
    for s in samples[5::10]:
        t, p = s.t_sample_s, place(s.t_sample_s)
        points = p[:2] + grid
        distance = np.hypot(np.hypot(*grid.T), -p[2] - sea.height_m(points, t))
        assert s.value.range_m == pytest.approx(distance.min(), abs=2e-4)
        foot = points[[distance.argmin()]]
        slope = sea.height_and_slope(foot, t)[1][0]
        down = math.sqrt(1 - s.value.normal_along**2 - s.value.normal_across**2)
        found = np.array([s.value.normal_along, s.value.normal_across]) / down
        np.testing.assert_allclose(found, slope, atol=0.006)          # the step of the grid
        water = sea.velocity_ms(foot, 0.0, t)[0]
        assert s.value.closing_ms == pytest.approx(-water[2], abs=0.01)
        checked += 1
    assert checked > 5


def test_the_errors_are_those_of_a212sim_in_its_reference_sea():
    sea = Sea.jonswap(significant_height_m=0.6, peak_period_s=4.0, from_deg=0.0, seed=3)
    samples = _fly(_model(), sea=sea, time_s=20.0)[0]
    exact = _fly(_model(**EXACT), sea=sea, time_s=20.0)[0]
    pairs = [(a.value, b.value) for a, b in zip(samples, exact, strict=True) if a.value]
    assert len(pairs) > 1900
    down = [math.sqrt(1 - v.normal_along**2 - v.normal_across**2) for v, _ in pairs]
    truth = [math.sqrt(1 - v.normal_along**2 - v.normal_across**2) for _, v in pairs]
    clearance = [a.range_m / d - b.range_m / e
                 for (a, b), d, e in zip(pairs, down, truth, strict=True)]
    # a212sim: 3.4 mm per frame, from 2 mm of range and the slope errors
    assert np.sqrt(np.mean(np.square(clearance))) == pytest.approx(
        A212SIM["clearance_rmse_m"], rel=0.2)
    assert np.std([a.closing_ms - b.closing_ms for a, b in pairs]) == pytest.approx(
        A212SIM["wy_rmse_ms"], rel=0.05)
    assert np.std([a.normal_along - b.normal_along for a, b in pairs]) == pytest.approx(
        A212SIM["ux_rmse"], rel=0.2)


def test_the_slope_noise_grows_at_low_speed_up_to_the_spread():
    def noise(speed: float) -> float:
        found = _values(_fly(_model(), velocity=(speed, 0.0, 0.0), time_s=10.0)[0])
        return float(np.std([v.normal_along for v in found]))

    slow, fast = noise(0.0), noise(12.0)
    assert slow == pytest.approx(A212SIM["sigma_ux"], rel=0.1)
    assert fast < 0.5 * slow


def test_a_frame_is_stamped_in_its_middle_and_comes_at_its_end():
    samples = _fly(_model(bus_delay_s=0.002))[0]
    dwell = A212SIM["dwell_s"]
    for k, s in enumerate(samples[:20]):
        assert s.t_sample_s == pytest.approx(k * 0.01 + dwell / 2)
        assert s.t_available_s == pytest.approx(s.t_sample_s + dwell / 2 + 0.002)


def test_it_acquires_loses_the_water_after_three_bad_frames_and_acquires_again():
    model = _model(**EXACT)
    samples, state, _ = _fly(model, time_s=0.1)
    assert [s.status for s in samples[:6]] == [Status.ACQUIRING] * 5 + [Status.MEASURED]
    assert samples[0].value is None and samples[0].reason is ACQUIRING_KIND
    two, state, _ = _fly(model, height=3.0, time_s=0.02, state=state, start=20)
    assert [s.reason for s in two] == [OUT_OF_RANGE_KIND] * 2
    back, state, _ = _fly(model, time_s=0.02, state=state, start=24)
    assert back[-1].status is Status.MEASURED                       # two bad frames: still locked
    _, state, _ = _fly(model, height=3.0, time_s=0.04, state=state, start=28)
    again, _, _ = _fly(model, time_s=0.1, state=state, start=36)
    assert [s.status for s in again].count(Status.ACQUIRING) == 5


@pytest.mark.parametrize(("flight", "reason"), [
    ({"height": -0.1}, HOUSING_UNDER_WATER_KIND),
    ({"height": 0.2}, OUT_OF_RANGE_KIND),
    ({"roll": math.radians(40)}, RADAR_POINTS_AWAY_KIND),
    ({"roll": math.radians(120)}, RADAR_POINTS_AWAY_KIND)])
def test_a_frame_with_no_water_has_no_value(flight: dict[str, float], reason: Any):
    samples = _fly(_model(), time_s=0.05, **flight)[0]  # pyright: ignore[reportArgumentType]
    assert {(s.status, s.reason, s.value) for s in samples} == {(Status.INVALID, reason, None)}


def test_a_false_echo_has_two_times_the_range_and_the_speed_and_only_inside_the_window():
    samples = _fly(_model(**EXACT, double_echo_rate=0.13), velocity=(12.0, 0.0, 0.01),
                   time_s=20.0)[0]
    false = [s for s in samples if s.reason is LOCKED_ON_HULL_ECHO_KIND]
    assert len(false) / len(samples) == pytest.approx(0.13, abs=0.025)
    assert false[0].status is Status.MEASURED
    assert false[0].value.range_m == pytest.approx(2.0, abs=0.01)
    assert false[0].value.closing_ms == pytest.approx(0.02, abs=1e-9)
    far = _fly(_model(**EXACT, double_echo_rate=0.13), height=1.3, time_s=5.0)[0]
    assert not [s for s in far if s.reason is LOCKED_ON_HULL_ECHO_KIND]


def test_a_copy_flies_on_alone_and_the_noise_follows_the_seed():
    state = _fly(_model(), time_s=0.2)[1]
    twin = state.copy()
    a = _fly(_model(), time_s=0.2, state=state, start=40)[0]
    b = _fly(_model(), time_s=0.2, state=twin, start=40)[0]
    assert a == b and len(a) == 20


@pytest.mark.parametrize(("field", "value"), [
    ("frame_period_s", 0.0), ("frame_measure_s", 0.02), ("range_noise_m", -1.0),
    ("min_m", -0.1), ("max_m", 0.2), ("max_angle_deg", 90.0), ("double_echo_rate", 1.5),
    ("acquire_frames", 0), ("lose_frames", 0), ("closing_noise_ms", math.nan)])
def test_a_setting_out_of_its_range_is_refused(field: str, value: float):
    with pytest.raises(InvalidDefinition, match=field):
        _model(**{field: value})
