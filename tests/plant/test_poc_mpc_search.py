"""The measures and the choice rule of the search for MPC settings (`scripts/poc_mpc_search.py`),
on made-up series. No flight is flown here."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from scripts.poc_mpc_search import (
    END_S,
    FLIGHTS,
    LAGS,
    PERIOD_S,
    PLANT_STEP_S,
    SETTINGS,
    TODAY,
    Series,
    check_plant,
    choose,
    dies_out,
    hull_height,
    judge,
    missing,
    numbers,
    reset,
    save_numbers,
    start_flight,
    step_answer,
    ten_hz,
)

TICKS = np.arange(round(END_S / PERIOD_S)) * PERIOD_S
TIMES = np.arange(round(END_S / PLANT_STEP_S) + 1) * PLANT_STEP_S


def made_up(flight="height", **changed):
    """A flight at rest on its set values: nothing moves."""
    height = np.full(len(TIMES), 2.72875)
    goal = np.full(len(TIMES), 2.72875)
    still = np.zeros(len(TIMES))
    series = Series(
        flight=flight, t=TIMES, height=height, height_set=goal, lowest_hull=height - 1.72875,
        surge=still + 12.861, turn=still, roll=still, pitch=still,
        angle=np.zeros((len(TIMES), 6)), tick=TICKS, command=np.zeros((len(TICKS), 6)),
        accepted=np.ones(len(TICKS), bool), solve_s=np.full(len(TICKS), 0.01))
    return replace(series, **changed)


def alternating(rate, at_40=1e-3):
    """A command whose port and starboard flaps change their sign each period (10 Hz), with the
    amplitude `at_40` deg at 40 s and the growth `rate` in 1/s."""
    command = np.zeros((len(TICKS), 6))
    wave = at_40 * np.exp(rate * (TICKS - 40.0)) * (-1.0) ** np.arange(len(TICKS))
    command[:, 0], command[:, 1] = wave, -wave
    return command


# --- the measures ---------------------------------------------------------------------------------

def test_ten_hz_gives_the_amplitude_of_a_signal_that_changes_its_sign_each_period():
    signal = 0.3 * (-1.0) ** np.arange(100)[:, None]
    np.testing.assert_allclose(ten_hz(signal), 0.3, rtol=1e-12)


def test_ten_hz_does_not_see_a_slow_signal():
    slow = np.sin(2 * np.pi * 0.5 * np.arange(200) * PERIOD_S)[:, None]
    assert ten_hz(slow).max() < 1e-9


def test_a_decaying_10_hz_signal_decays_and_a_growing_one_does_not():
    assert numbers(made_up(command=alternating(-0.5)))["lateral_decays"]
    assert not numbers(made_up(command=alternating(+0.1)))["lateral_decays"]


def test_a_10_hz_cycle_of_constant_size_does_not_decay():
    assert not numbers(made_up(command=alternating(0.0)))["lateral_decays"]


def test_a_slower_lateral_cycle_does_not_decay():
    """2 Hz: the 10 Hz part does not show it, the change of the command in one period does."""
    command = np.zeros((len(TICKS), 6))
    command[:, 4] = command[:, 5] = 0.1 * np.sin(2 * np.pi * 2.0 * TICKS)
    out = numbers(made_up(command=command))
    assert out["ten_hz_late_deg"] < 1e-4
    assert not out["lateral_decays"]


def test_a_symmetric_command_is_not_lateral():
    command = alternating(0.0)
    command[:, 1] = command[:, 0]
    assert numbers(made_up(command=command))["lateral_decays"]


def test_rounding_noise_below_the_floor_counts_as_decayed():
    assert dies_out(before=1e-7, late=9e-7, floor=1e-5)
    assert not dies_out(before=1e-4, late=9e-5, floor=1e-5)
    assert dies_out(before=1e-4, late=4e-5, floor=1e-5)
    assert not dies_out(before=1e-4, late=float("nan"), floor=1e-5)


def test_the_height_error_is_the_mean_from_the_first_set_to_the_end():
    height = np.full(len(TIMES), 2.72875)
    height[TIMES < 20.0] += 1.0                       # before the set: not counted
    height[TIMES > 20.0] += 0.002
    assert numbers(made_up(height=height))["height_error_mm"] == pytest.approx(2.0)


def test_the_sum_of_the_angle_speeds():
    """Two surfaces that move at 1 and 2 deg/s all the time, one of them back and forth."""
    angle = np.zeros((len(TIMES), 6))
    angle[:, 0] = TIMES
    angle[:, 3] = 2.0 * np.abs((TIMES % 2.0) - 1.0)
    out = numbers(made_up(angle=angle))
    assert out["angle_speed_sum_deg_s"] == pytest.approx(3.0)
    assert out["largest_speed_deg_s"] == pytest.approx([1.0, 0, 0, 2.0, 0, 0], abs=1e-9)


def test_the_lowest_height_in_the_turn_and_in_the_5_s_after_it():
    height = np.full(len(TIMES), 2.72875)
    for at, dip in ((21.0, 0.024), (41.0, 0.049), (46.0, 0.100)):     # the last one is too late
        height[np.abs(TIMES - at) < 1e-6] -= dip
    out = numbers(made_up("turn6", height=height))
    assert out["lowest_in_turn_mm"] == pytest.approx(-24.0)
    assert out["lowest_after_turn_mm"] == pytest.approx(-49.0)


def test_the_answer_of_a_step():
    """An exact lag of 1 s that starts at 20 s: 90 % after ln(10) s, no overshoot."""
    value = np.where(TIMES > 20.0, 0.2 * (1 - np.exp(-(TIMES - 20.0))), 0.0)
    answer = step_answer(TIMES, value, 20.0, 65.0, 0.0, 0.2)
    assert answer["t90_s"] == pytest.approx(np.log(10.0), abs=PLANT_STEP_S)
    assert answer["overshoot_pct"] == pytest.approx(0.0, abs=1e-9)
    value[np.abs(TIMES - 30.0) < 1e-6] = 0.21
    assert step_answer(TIMES, value, 20.0, 65.0, 0.0, 0.2)["overshoot_pct"] == pytest.approx(5.0)


def test_a_step_that_never_arrives_has_no_time():
    answer = step_answer(TIMES, np.zeros(len(TIMES)), 20.0, 65.0, 0.0, 0.2)
    assert answer["t90_s"] is None


def test_a_flight_ends_in_the_air_or_not():
    assert numbers(made_up())["in_the_air"]
    wet = np.full(len(TIMES), 1.0)
    wet[3000] = -0.01
    assert not numbers(made_up(lowest_hull=wet))["in_the_air"]
    n, k = 2001, 500                                  # stopped at 25 s
    short = made_up()
    short = replace(short, **{f: getattr(short, f)[:n] for f in (
        "t", "height", "height_set", "lowest_hull", "surge", "turn", "roll", "pitch", "angle")},
        **{f: getattr(short, f)[:k] for f in ("tick", "command", "accepted", "solve_s")})
    out = numbers(short)
    assert not out["in_the_air"] and out["end_s"] == pytest.approx(25.0)
    assert not out["lateral_decays"]


def test_the_height_of_the_hull_at_the_transom():
    """The model origin is 6.495 m forward of the transom and 1.72875 m over the base line: level
    at 2.72875 m the hull is 1.0 m over the water, and with the nose up the transom is lower."""
    origin_in_hs = (6.495, 0.0, -1.72875)
    assert hull_height(2.72875, 0.0, 0.0, origin_in_hs) == pytest.approx(1.0)
    up = hull_height(2.72875, 0.0, np.degrees(0.1), origin_in_hs)
    assert up == pytest.approx(2.72875 - 6.495 * np.sin(0.1) - 1.72875 * np.cos(0.1))


def test_the_refused_plans_are_counted():
    accepted = np.ones(len(TICKS), bool)
    accepted[[5, 700, 701]] = False
    assert numbers(made_up(accepted=accepted))["refused"] == 3


# --- the choice rule ------------------------------------------------------------------------------

def flights(error, speed=1.0, bad=None, at_worst=1.0):
    """The numbers of the 12 flights of a setting: the height error `error` in `height` and
    `turn6` at the real lag 2, `at_worst` times smaller at the others. `bad`: (lag, flight,
    key) that is false."""
    out = {}
    for lag in LAGS:
        for flight in FLIGHTS:
            out[lag, flight] = {
                "in_the_air": True, "lateral_decays": True, "angle_speed_sum_deg_s": speed,
                "height_error_mm": error if lag == 2.0 else error / at_worst}
    if bad is not None:
        out[bad[0], bad[1]][bad[2]] = False
    return out


def chosen(**settings):
    return choose({name: judge(rows) for name, rows in settings.items()}, "today")


def test_the_error_is_that_of_the_worst_real_lag():
    rows = flights(3.0, at_worst=3.0)
    rows[2.0, "height"]["height_error_mm"] = 5.0      # mean of height and turn6: 4
    rows[2.0, "speed"]["height_error_mm"] = 100.0     # not in the rule
    judged = judge(rows)
    assert judged["error_mm"] == pytest.approx(4.0) and judged["worst_lag"] == 2.0


def test_a_setting_5_percent_better_does_not_take_the_place_of_todays():
    assert chosen(today=flights(1.0), other=flights(0.95)) == "today"


def test_a_setting_15_percent_better_takes_the_place_of_todays():
    assert chosen(today=flights(1.0), other=flights(0.85)) == "other"


@pytest.mark.parametrize("bad", [(2.0, "kick", "lateral_decays"), (2.0, "turn6", "in_the_air")])
def test_the_best_that_fails_at_real_lag_2_is_not_taken(bad):
    best = flights(0.5, bad=bad)
    assert not judge(best)["good"] and judge(best)["why"]
    assert chosen(today=flights(1.0), best=best, second=flights(0.8)) == "second"


def test_between_equals_the_one_with_the_smaller_sum_of_speeds():
    assert chosen(today=flights(1.0), fast=flights(0.70, speed=2.0),
                  slow=flights(0.74, speed=1.5)) == "slow"
    # more than 10 % worse than the best: not an equal
    assert chosen(today=flights(1.0), fast=flights(0.70, speed=2.0),
                  slow=flights(0.80, speed=1.5)) == "fast"


def test_an_equal_that_is_not_10_percent_better_than_todays_is_not_taken():
    assert chosen(today=flights(1.0), best=flights(0.88, speed=2.0),
                  slow=flights(0.93, speed=1.0)) == "best"


def test_todays_that_is_not_good_gives_its_place():
    assert chosen(today=flights(1.0, bad=(2.0, "kick", "lateral_decays")),
                  other=flights(1.2)) == "other"


def test_no_good_setting_gives_none():
    assert chosen(today=flights(1.0, bad=(1.0, "kick", "in_the_air"))) is None


def test_a_setting_with_a_missing_flight_is_not_judged():
    rows = flights(1.0)
    del rows[0.5, "kick"]
    with pytest.raises(ValueError, match="kick"):
        judge(rows)


# --- the grid and the files -----------------------------------------------------------------------

def test_the_grid_has_36_settings_and_todays_is_one():
    assert len(SETTINGS) == len({s.name for s in SETTINGS}) == 36
    assert TODAY in SETTINGS
    assert (TODAY.lag_s, TODAY.command_deg, TODAY.servo_rate_deg_s) == (0.1, 5.0, 10.0)
    assert LAGS == (0.5, 1.0, 2.0)


def test_a_stopped_run_goes_on_with_the_flights_that_are_missing(tmp_path):
    whole = missing(tmp_path, TODAY)
    assert len(whole) == len(LAGS) * len(FLIGHTS)
    save_numbers(tmp_path, TODAY, 2.0, "kick", {"in_the_air": True})
    (tmp_path / f"{TODAY.name}_lag1_height.json.part").write_text("{")      # a run that was stopped
    rest = missing(tmp_path, TODAY)
    assert set(whole) - set(rest) == {(2.0, "kick")}
    assert json.loads((tmp_path / f"{TODAY.name}_lag2_kick.json").read_text())["in_the_air"]


# --- the checks before a flight --------------------------------------------------------------------

def test_a_reset_sets_the_attributes_that_exist():
    driver = SimpleNamespace(_last=1, _pending=2, other=3)
    reset(driver, _last=None, _pending=None)
    assert vars(driver) == {"_last": None, "_pending": None, "other": 3}


def test_a_reset_of_a_renamed_attribute_is_refused():
    """A plain assignment makes a new attribute, and the old target goes into the next flight."""
    driver = SimpleNamespace(_latest=1, _pending=2)
    with pytest.raises(AttributeError, match="_last"):
        reset(driver, _pending=None, _last=None)
    assert vars(driver) == {"_latest": 1, "_pending": 2}      # nothing is half done


class Driver:
    """The target driver of pycontrol, as far as the start of a flight uses it."""

    def __init__(self):
        self._executor, self.error = ThreadPoolExecutor(max_workers=1), None


class Strategy:
    """`MpcStrategy` of FS2: `start` closes the target driver and makes a new one."""

    def __init__(self):
        self._driver, self.starts = Driver(), 0

    def start(self, x, u):
        self._driver._executor.shutdown(wait=True)
        self._driver, self.starts = Driver(), self.starts + 1


def test_each_flight_has_the_executor_that_answers_in_the_next_period():
    """Not a thread, whose time depends on the load; also in the second flight of a process."""
    strategy, seen = Strategy(), []
    for flight in (1, 2):
        targets = start_flight(strategy, np.zeros(2), np.zeros(2))
        assert strategy.starts == flight
        assert strategy._driver._executor is targets and targets.solve_s == []
        assert strategy._driver._executor.submit(lambda: "a target").done()
        assert len(targets.solve_s) == 1
        seen.append(targets)
    assert seen[0] is not seen[1]


def test_a_start_that_keeps_the_old_driver_is_refused():
    """FS2 before `d2321a56`: the target of the flight before would go into the next one."""
    strategy = Strategy()
    strategy.start = lambda x, u: None
    with pytest.raises(ValueError, match="d2321a56"):
        start_flight(strategy, np.zeros(2), np.zeros(2))


LIMITS = {"flap": 0.31, "rake": 0.10, "yaw": 0.39}


def plant_parts():
    servos = [SimpleNamespace(name=name, time_constant=0.2, hard_limit=LIMITS[name[:-2]])
              for name in ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")]
    return servos, [SimpleNamespace(time_constant=0.2, hard_limit=0.31) for _ in range(4)]


def test_a_plant_with_the_real_lag_and_the_limits_is_accepted():
    check_plant(*plant_parts(), 0.2, LIMITS)


@pytest.mark.parametrize("which", [0, 1], ids=["servo", "flap rate"])
@pytest.mark.parametrize(("name", "value"), [("time_constant", 0.1), ("hard_limit", 0.5),
                                             ("hard_limit", None)])
def test_a_plant_with_another_lag_or_no_limit_is_refused(which, name, value):
    parts = plant_parts()
    if value is None:
        delattr(parts[which][0], name)            # the class of the model, without the limit
    else:
        setattr(parts[which][0], name, value)
    with pytest.raises(ValueError, match="lag" if name == "time_constant" else "limit"):
        check_plant(*parts, 0.2, LIMITS)


def test_a_plant_with_no_flap_rate_or_a_missing_servo_is_refused():
    servos, rates = plant_parts()
    with pytest.raises(ValueError, match="flap"):
        check_plant(servos, [], 0.2, LIMITS)
    with pytest.raises(ValueError, match="yaw_S"):
        check_plant(servos[:-1], rates, 0.2, LIMITS)
