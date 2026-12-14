from collections import Counter

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.health import grouped, texts
from hydrosandbox.sea.report import SEA_NOT_DEEP_KIND, SEA_PERIOD_RANGE_KIND, SEA_STEEP_KIND
from hydrosandbox.sea.spectrum import JONSWAP_RANGE


def test_report_of_a_target_sea():
    report = hs.Sea.jonswap(
        significant_height_m=2.0, peak_period_s=6.0, from_deg=60.0, seed=1
    ).describe()
    (system,) = report.systems
    assert system.kind == "wind sea" and system.peak_factor_source == "dnv2010 3.5.5.5"
    assert system.peak_factor == pytest.approx(2.389211, rel=1e-6)
    assert system.steepness == pytest.approx(0.035595, rel=1e-5)
    assert system.steepness_limit == pytest.approx(1 / 15)
    assert system.period_over_root_height == pytest.approx(6.0 / np.sqrt(2.0))
    assert system.components == 225 and system.from_deg == pytest.approx(60.0)
    lo, hi = system.band_rads
    assert system.record_length_s == pytest.approx(2 * np.pi * 225 / (hi - lo))
    assert report.lines == () and report.shallow_energy_share is None
    assert "2.39" in str(report) and "wind sea" in str(report)


def test_a_very_steep_sea_is_made_and_the_report_says_so():  # Review Focus 4
    report = hs.Sea.jonswap(
        significant_height_m=3.0, peak_period_s=4.0, from_deg=0.0, seed=1
    ).describe()
    assert len(report.lines) == 2
    # The records (design 19.46): the kind, the system kind as the subject, and the distance
    # past the limit as the number. A line is read by its kind, not by its place (question 24).
    (system,) = report.systems
    (steep,) = [line for line in report.health_lines if line.kind == SEA_STEEP_KIND]
    (period,) = [line for line in report.health_lines if line.kind == SEA_PERIOD_RANGE_KIND]
    assert steep.text == (f"wind sea: Sp {system.steepness:.3g} is steeper than the limit of "
                          f"dnv2010 3.5.4 ({system.steepness_limit:.3g})")
    low, high = JONSWAP_RANGE
    assert period.text == (f"wind sea: Tp/sqrt(Hs) {system.period_over_root_height:.3g} is "
                           f"outside the JONSWAP range of dnv2010 3.5.5.3 ({low:.3g} to "
                           f"{high:.3g})")
    assert (steep.kind, steep.subject) == (SEA_STEEP_KIND, ("wind sea", "0"))
    assert steep.number == pytest.approx(system.steepness - system.steepness_limit, rel=1e-12)
    assert (period.kind, period.subject) == (SEA_PERIOD_RANGE_KIND, ("wind sea", "0"))
    assert system.period_over_root_height < JONSWAP_RANGE[0]
    assert period.number == pytest.approx(JONSWAP_RANGE[0] - system.period_over_root_height,
                                          rel=1e-12)


def test_two_systems_of_one_kind_past_one_limit_are_two_lines():
    """Design 19.46, H5 and review item 3 of task 4: the subject of a limit line of a system
    holds its place in the sea, so two swells that both pass the limits are two conditions: two
    records and two texts (`texts` gives one text for each condition), as before the records."""
    sea = hs.Sea.of(hs.Swell(3.0, 4.0, from_deg=0.0), hs.Swell(2.5, 4.0, from_deg=30.0), seed=1)
    report = sea.describe()
    steep = [line for line in report.health_lines if line.kind == SEA_STEEP_KIND]
    assert [line.subject for line in steep] == [("swell", "0"), ("swell", "1")]
    assert Counter(line.kind for line in report.health_lines) == {
        SEA_STEEP_KIND: 2, SEA_PERIOD_RANGE_KIND: 2}
    assert len(grouped(report.health_lines)) == len(report.health_lines)
    assert texts(report.health_lines, steps=False) == report.lines
    assert len(set(report.lines)) == 4


def test_a_given_peak_factor_and_a_depth():
    sea = hs.Sea.of(hs.Swell(1.0, 8.0, from_deg=90.0, peak_factor=3.3), seed=2, depth_m=25.0)
    report = sea.describe()
    assert report.systems[0].peak_factor_source == "given"
    shallow = sea.omega_rads**2 < np.pi * 9.80665 / 25.0
    share = np.sum(sea.amplitude_m[shallow] ** 2) / np.sum(sea.amplitude_m**2)
    assert 0.0 < share < 1.0 and report.shallow_energy_share == pytest.approx(share)
    (deep_line,) = [line for line in report.health_lines if line.kind == SEA_NOT_DEEP_KIND]
    assert deep_line.text == (
        f"{100.0 * share:.3g} % of the energy is in components that are not in deep water "
        "(depth < half the length, dnv2010 3.2.2.6); the model is for deep water")
    assert deep_line.subject == ()
    assert deep_line.number == pytest.approx(share)
    deep = hs.Sea.jonswap(
        significant_height_m=1.5, peak_period_s=5.0, from_deg=0.0, seed=2, depth_m=260.0
    )
    assert deep.describe().shallow_energy_share == 0.0 and deep.describe().lines == ()


def test_the_report_of_a_table_has_no_system():
    sea = hs.Sea.from_table([0.1, 0.2], [1.0, 2.0], [0.0, 0.5], [0.0, 1.0], note="by hand")
    report = sea.describe()
    assert report.systems == () and report.components == 2
    assert report.note == "by hand" and "by hand" in str(report)
    assert report.significant_height_m == pytest.approx(4 * np.sqrt(0.025))


def test_a_scaled_sea_is_reported_as_the_table_is():
    sea = hs.Sea.jonswap(significant_height_m=1.0, peak_period_s=4.0, from_deg=0.0, seed=1)
    assert sea.describe().lines == ()
    report = sea.scaled(3.0).describe()
    (system,) = report.systems
    assert system.significant_height_m == pytest.approx(3.0)
    assert system.recipe_height_m == pytest.approx(1.0) and system.factor == 3.0
    assert system.period_over_root_height == pytest.approx(4.0 / np.sqrt(3.0))
    assert len(report.lines) == 2
    assert "dnv2010 3.5.4" in report.lines[0] and "dnv2010 3.5.5.3" in report.lines[1]
    assert "Hs 3 m (made at 1 m, factor 3)" in str(report)
    assert "(dnv2010 3.5.5.5)" in str(report)  # the peak factor of the recipe, with its source


def test_a_sea_scaled_to_0_has_a_report_and_no_limit_line():
    report = hs.Sea.jonswap(
        significant_height_m=1.0, peak_period_s=4.0, from_deg=0.0, seed=1
    ).scaled(0.0).describe()
    assert report.lines == () and report.systems[0].significant_height_m == 0.0
    assert "Hs 0 m (made at 1 m, factor 0)" in str(report)


def test_the_text_gives_the_band_and_the_depth():
    sea = hs.Sea.jonswap(
        significant_height_m=1.5, peak_period_s=5.0, from_deg=0.0, seed=2, depth_m=260.0
    )
    report = sea.describe()
    lo, hi = report.systems[0].band_rads
    text = str(report)
    assert f"band {lo:.3g} to {hi:.3g} rad/s" in text
    assert "depth 260 m" in text.splitlines()[0]
    assert "depth" not in str(hs.Sea.jonswap(
        significant_height_m=1.5, peak_period_s=5.0, from_deg=0.0, seed=2
    ).describe()).splitlines()[0]
