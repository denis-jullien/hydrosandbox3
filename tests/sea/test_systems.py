# ruff: noqa: C408  (the brief writes the cases as dict(...))
import inspect
import math

import pytest

import hydrosandbox as hs
from hydrosandbox.sea.systems import Swell, WindSea


def test_defaults_and_direction():
    wind = WindSea(1.5, 5.5, from_deg=60.0).resolved()
    assert (wind.s_max, wind.frequencies, wind.directions) == (10.0, 25, 9)
    assert wind.kind == "wind sea"
    assert wind.toward_rad == pytest.approx(math.radians(240.0))
    assert wind.peak_factor == pytest.approx(1.796175, rel=1e-6) and not wind.peak_factor_given
    swell = Swell(0.6, 8.0, from_deg=350.0, s_max=None).resolved()
    assert (swell.frequencies, swell.directions) == (100, 1)
    assert swell.kind == "swell"
    assert swell.toward_rad == pytest.approx(math.radians(170.0))
    assert Swell(0.6, 8.0, from_deg=0.0).resolved().s_max == 25.0


def test_a_mean_period_gives_the_peak_period():  # dnv2010 3.5.5.4 with 3.5.5.5
    given = WindSea(2.0, from_deg=0.0, zero_crossing_period_s=4.5, peak_factor=3.3).resolved()
    assert given.peak_period_s == pytest.approx(4.5 / 0.777683, rel=1e-6)
    ruled = WindSea(2.0, from_deg=0.0, mean_period_s=5.0).resolved()
    from hydrosandbox.sea.spectrum import peak_factor, period_ratios

    assert ruled.peak_factor == pytest.approx(peak_factor(2.0, ruled.peak_period_s), rel=1e-9)
    assert ruled.peak_period_s * period_ratios(ruled.peak_factor)[1] == pytest.approx(5.0, rel=1e-9)


@pytest.mark.parametrize(
    "change, word",
    [
        (dict(significant_height_m=0.0), "significant_height_m="),
        (dict(significant_height_m=float("nan")), "significant_height_m="),
        (dict(peak_period_s=-5.0), "peak_period_s="),
        (dict(peak_period_s="5"), "peak_period_s="),
        (dict(mean_period_s=4.0), "exactly one period of peak_period_s, mean_period_s"),
        (dict(peak_period_s=None), "exactly one period of peak_period_s, mean_period_s"),
        (dict(s_max=0.0), "s_max="),
        (dict(frequencies=0), "frequencies="),
        (dict(directions=2.5), "directions="),
        (dict(peak_factor=0.5), "peak_factor="),
        (dict(from_deg=400.0), "from_deg="),
    ],
)
def test_a_wrong_field_is_refused_with_its_name(change, word):
    fields = dict(significant_height_m=1.5, peak_period_s=5.5, from_deg=60.0) | change
    with pytest.raises(hs.InvalidDefinition) as error:
        WindSea(**fields)
    assert word in str(error.value)


def test_a_short_period_with_an_empty_band_is_refused_at_construction():
    with pytest.raises(hs.InvalidDefinition, match="peak_period_s"):
        WindSea(1.0, 0.5, from_deg=0.0)


def test_the_rule_jump_of_the_peak_factor_still_resolves():  # dnv2010 3.5.5.5 jumps at 3.6
    from hydrosandbox.sea.spectrum import period_ratios

    t1 = 3.6 * (period_ratios(5.0)[1] + period_ratios(5.003)[1]) / 2
    r = WindSea(1.0, from_deg=0.0, mean_period_s=t1).resolved()
    assert r.peak_period_s == pytest.approx(3.6, rel=1e-9)
    assert abs(r.peak_period_s * period_ratios(r.peak_factor)[1] - t1) <= 1e-4 * t1


def test_the_signatures_show_the_default_s_max_and_no_address():
    for system, default in ((WindSea, 10.0), (Swell, 25.0)):
        text = str(inspect.signature(system))
        assert "0x" not in text
        assert inspect.signature(system).parameters["s_max"].default == default


@pytest.mark.parametrize(
    "change", [{"frequencies": True}, {"directions": True}, {"peak_factor": 7.0}]
)
def test_a_bool_count_and_a_peak_factor_of_7_are_refused(change):
    with pytest.raises(hs.InvalidDefinition, match=next(iter(change))):
        WindSea(1.5, 5.5, from_deg=0.0, **change)


def test_directions_with_a_long_crested_system_resolve_to_one():
    assert WindSea(1.5, 5.5, from_deg=0.0, s_max=None, directions=5).resolved().directions == 1
