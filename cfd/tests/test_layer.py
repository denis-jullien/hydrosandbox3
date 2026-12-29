"""The integral boundary layer (`hydrosandbox_cfd.layer`) against exact solutions and XFOIL."""

import numpy as np
import pytest
from hydrosandbox_cfd import brewer, layer
from hydrosandbox_cfd.shape import selig

import hydrosandbox as hs


def _naca(code: str) -> np.ndarray:
    return selig(hs.Airfoil.naca4(code, n=161))


def test_the_laminar_layer_on_a_flat_plate_is_that_of_blasius():
    s = np.linspace(0.05, 1.0, 60)
    nu, exact = 1e-6, 0.664 * np.sqrt(1e-6 * s)  # `schlichting2017` 6.5
    side = layer.march(s, np.ones_like(s), nu, begin=(exact[0], 2.59 * exact[0]))
    assert side.theta[-1] == pytest.approx(exact[-1], rel=0.01)
    assert side.delta[-1] / side.theta[-1] == pytest.approx(2.59, rel=0.01)


def test_the_layer_at_a_stagnation_point_is_that_of_hiemenz():
    s = np.linspace(0.001, 0.05, 30)
    nu = 1e-6
    side = layer.march(s, s, nu)
    assert side.theta == pytest.approx(0.2923 * np.sqrt(nu) * np.ones(30), rel=0.02)
    assert side.delta / side.theta == pytest.approx(2.216 * np.ones(30), rel=0.02)


def test_the_wave_amplitude_starts_and_grows_as_on_a_flat_plate():
    """`drela1987` gives the growth as a fit to flat plate solutions: with n = 9 transition is near
    Re_x 3e6 on a smooth plate (`schlichting2017`)."""
    s = np.linspace(0.05, 8.0, 400)
    side = layer.march(s, np.ones_like(s), 1e-6, begin=(0.664 * np.sqrt(5e-8), None))
    assert 2.0e6 < side.transition / 1e-6 < 4.0e6


# XFOIL 6.99 with 340 panels and the finest panels at the trailing edge (T 2.0): lift, drag, and x
# of transition on the upper side. With its default panels its lift is up to 7 % lower.
XFOIL = [
    ("0012", 0.0, 1e6, (0.05, 0.05), 0.0, 0.01087, 0.05),
    ("0012", 3.25, 2.68e6, (0.05, 0.05), 0.3571, 0.00930, 0.05),
    ("0012", 6.0, 1e6, (0.05, 0.05), 0.6450, 0.01216, 0.05),
    ("4412", 3.25, 2.68e6, (0.05, 0.05), 0.7801, 0.01036, 0.05),
    ("4412", 3.25, 1e6, (1.0, 0.2), 0.8106, 0.00848, 0.4863),
    ("heavy", 3.25, 2.68e6, (1.0, 0.2), 0.3127, 0.00918, 0.0555),
    ("heavy", 3.25, 2.68e6, (0.05, 0.05), 0.3179, 0.00950, 0.05),
]


@pytest.mark.parametrize(("name", "alpha", "re", "trip", "cl", "cd", "x"), XFOIL)
def test_a_wet_section_has_the_lift_and_the_drag_of_xfoil(name, alpha, re, trip, cl, cd, x):
    points = brewer.points() if name == "heavy" else _naca(name)
    flow = layer.wet(points, alpha, re=re, trip=trip, n_crit=9.0)
    assert flow.cl == pytest.approx(cl, abs=0.015 * max(cl, 0.3))
    assert flow.cd == pytest.approx(cd, rel=0.05)
    assert flow.transition[0] == pytest.approx(x, abs=0.03)


def test_the_wet_foil_of_brewer_has_the_lift_and_the_drag_of_his_code_and_his_test():
    flow = layer.wet(brewer.points(), brewer.ALPHA_WET, re=brewer.RE, height=brewer.HEIGHT,
                     trip=(1.0, brewer.TRIP), n_crit=brewer.N_CRIT)
    assert flow.cl == pytest.approx(brewer.WET.cl, rel=0.01)
    assert flow.cd == pytest.approx(brewer.WET.cd_code, rel=0.02)


def test_the_speed_is_the_same_on_the_two_sides_of_the_trailing_edge():
    flow = layer.wet(_naca("4412"), 3.25, re=1e6, trip=(1.0, 0.2))
    last = len(flow.cp)
    assert flow.speed[last] == pytest.approx(-flow.speed[0], rel=1e-6)


def test_the_layer_on_a_cavity_lowers_the_lift_to_that_of_the_test():
    row = brewer.ROWS[0]
    flow = layer.with_cavity(brewer.points(), brewer.ALPHA, length=row.length, start=brewer.START,
                             re=brewer.RE, height=brewer.HEIGHT, trip=(1.0, brewer.TRIP),
                             n_crit=brewer.N_CRIT)
    assert flow.still.cl > 1.2 * row.cl
    assert flow.cl == pytest.approx(row.cl, rel=0.02)
    assert min(row.k) < flow.k < max(row.k)
    wet, vapour = flow.layer.friction[~flow.still.vapour], flow.layer.friction[flow.still.vapour]
    assert (vapour == 0.0).all()
    assert (wet > 0.0).any()


def test_a_laminar_layer_separates_near_the_nose_at_a_high_incidence_and_further_aft_at_a_low_one():
    low, high = (layer.separation(_naca("4412"), a, re=8e5) for a in (2.0, 8.0))
    assert low is not None and high is not None
    assert 0.0 < high < low - 0.1


def test_wrong_input_is_refused():
    with pytest.raises(ValueError, match="trailing edge"):
        layer.wet(_naca("0012") + np.linspace(0.0, 0.01, 321)[:, None], 0.0, re=1e6)
