# ruff: noqa: C408  (the brief writes the cases as dict(...))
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
    "change",
    [
        dict(significant_height_m=0.0),
        dict(significant_height_m=float("nan")),
        dict(peak_period_s=-5.0),
        dict(peak_period_s="5"),
        dict(mean_period_s=4.0),
        dict(peak_period_s=None),
        dict(s_max=0.0),
        dict(frequencies=0),
        dict(directions=2.5),
        dict(peak_factor=0.5),
        dict(from_deg=400.0),
    ],
)
def test_a_wrong_field_is_refused_with_its_name(change):
    fields = dict(significant_height_m=1.5, peak_period_s=5.5, from_deg=60.0) | change
    with pytest.raises(hs.InvalidDefinition) as error:
        WindSea(**fields)
    assert next(iter(change)) in str(error.value) or "period" in str(error.value)
