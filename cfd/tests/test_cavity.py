"""The panel method of `hydrosandbox_cfd.cavity` against exact and linear solutions."""

import numpy as np
import pytest
from hydrosandbox_cfd import cavity, kermeen, panels

import hydrosandbox as hs

PLATE = np.array([[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]])


def _section(code: str) -> np.ndarray:
    airfoil = hs.Airfoil.naca4(code)
    return np.concatenate([airfoil.upper[::-1], airfoil.lower[1:]])


def _joukowski(e: float, n: int = 200) -> np.ndarray:
    """A symmetric Joukowski section, chord 1, upper trailing edge first."""
    t = np.linspace(0.0, 2.0 * np.pi, 2 * n + 1)
    circle = -e + (1.0 + e) * np.exp(1j * t)
    z = circle + 1.0 / circle
    z = (z - z.real.min()) / np.ptp(z.real)
    return np.stack([z.real, z.imag], axis=1)


def _tulin(length: float, alpha: float) -> tuple[float, float]:
    """K and lift of the linear solution for a plate (`brennen2014` eq. 8.46 and 8.47)."""
    k = 2.0 / (np.sqrt(length - 1.0) / alpha - 1.0)
    return k, np.pi * alpha * length * (np.sqrt(length / (length - 1.0)) - 1.0)


def test_the_wet_lift_of_a_joukowski_section_is_exact():
    e = 0.1
    chord = 2.0 + (1.0 + 2.0 * e) + 1.0 / (1.0 + 2.0 * e)
    flow = cavity.wet(_joukowski(e), 5.0)
    assert flow.cl == pytest.approx(8.0 * np.pi * (1.0 + e) / chord * np.sin(np.radians(5.0)),
                                    rel=0.01)
    assert flow.cd_pressure == pytest.approx(0.0, abs=1e-3)


def test_the_walls_of_the_channel_are_streamlines_and_far_walls_have_no_effect():
    section = _section("4412")
    free = cavity.wet(section, 4.0)
    assert cavity.wet(section, 4.0, height=200.0).cl == pytest.approx(free.cl, rel=1e-3)
    # The influence of a source panel in the channel has no flow through the walls.
    z1, z2 = np.array([0.1 + 1.0j]), np.array([0.3 + 1.1j])
    for wall in (0.0, 2.0):
        x = np.array([-0.7, 0.2, 1.5]) + 1j * wall
        up, down = (panels.influence(x + 1j * s, z1, z2, 2.0) for s in (1e-5, -1e-5))
        for a, b in zip(up, down, strict=True):
            assert (a - b) / 2e-5 == pytest.approx(np.zeros((3, 1)), abs=1e-4)


@pytest.mark.parametrize("length", [1.5, 2.0, 4.0])
def test_gate_f1_a_thin_plate_has_the_linear_solution(length):
    flow = cavity.full_cavity(PLATE, 1.0, length=length, start=0.0)
    k, cl = _tulin(length, np.radians(1.0))
    assert flow.k == pytest.approx(k, rel=0.05)
    assert flow.cl == pytest.approx(cl, rel=0.05)


@pytest.mark.parametrize("alpha", [5.0, 20.0])
def test_a_very_long_cavity_has_the_exact_force_at_k_0(alpha):
    s = np.sin(np.radians(alpha))
    exact = 2.0 * np.pi * s / (4.0 + np.pi * s)  # `hydrofoilhandbook1954vol2` eq. 3.5
    ratio = [np.hypot(f.cl, f.cd_pressure) / (1.0 + f.k) / exact for f in (
        cavity.full_cavity(PLATE, alpha, length=n, start=0.0) for n in (10.0, 20.0))]
    assert ratio[1] == pytest.approx(1.0, abs=0.03)
    assert abs(ratio[1] - 1.0) < abs(ratio[0] - 1.0)


def test_the_force_on_a_plate_is_normal_to_it():
    flow = cavity.full_cavity(PLATE, 10.0, length=2.0, start=0.0)
    assert flow.cd_pressure == pytest.approx(flow.cl * np.tan(np.radians(10.0)), rel=1e-9)


def test_the_length_of_the_end_plate_has_almost_no_effect():
    flows = [cavity.full_cavity(PLATE, 6.0, length=2.0, start=0.0, end=(e, 1.4 * e))
             for e in (0.03, 0.07, 0.12)]
    assert [f.k for f in flows] == pytest.approx([flows[0].k] * 3, rel=0.01)
    assert [f.cl for f in flows] == pytest.approx([flows[0].cl] * 3, rel=0.01)


def test_a_shape_with_sides_that_cross_is_not_a_solution():
    problem = cavity._Problem(PLATE, 6.0, None, 2.0, None, None, cavity.END)
    problem.at(0.0)
    assert problem.last is not None
    body, state = problem._cavity(0.0, 6.0), problem.last[1]
    assert body.is_open(state)
    crossed = state.copy()
    crossed[-3] -= 1.0
    crossed[cavity.N_WET + cavity.N_BEHIND - 3: cavity.N_WET + cavity.N_BEHIND] -= 1.2
    assert not body.is_open(crossed)


def test_the_length_for_a_given_k_is_the_inverse_of_k_for_a_given_length():
    section = _section("4412")
    first = cavity.full_cavity(section, 8.0, length=2.0, start=0.02)
    again = cavity.full_cavity(section, 8.0, k=first.k, start=0.02)
    assert again.length == pytest.approx(2.0, abs=1e-4)
    assert (again.cl, again.cm) == pytest.approx((first.cl, first.cm), rel=1e-4)


def test_the_smooth_start_has_no_pressure_below_vapour_and_no_cut_of_the_section():
    section = _section("4412")
    flow = cavity.full_cavity(section, 8.0, k=0.4)
    assert 0.0 < flow.start < 0.3
    assert flow.lowest_before_start > -0.01
    assert flow.clearance > -1e-4
    forward = cavity.full_cavity(section, 8.0, k=0.4, start=0.3 * flow.start)
    assert forward.clearance < flow.clearance
    back = cavity.full_cavity(section, 8.0, k=0.4, start=flow.start + 0.05)
    assert back.lowest_before_start < -0.02


def test_the_smooth_start_can_be_very_near_the_nose():
    flow = cavity.full_cavity(kermeen.points_66(), 8.0, k=0.3)
    assert flow.start is not None and flow.lowest_before_start is not None
    assert 0.0005 < flow.start < 0.005
    assert flow.lowest_before_start > -0.02


def test_the_friction_is_the_ittc_line_on_the_wet_length():
    flow = cavity.full_cavity(PLATE, 10.0, length=2.0, start=0.0, re=1e6)
    assert flow.cd_friction == pytest.approx(0.075 / 16.0)
    assert cavity.wet(_joukowski(0.05), 0.0, re=1e6).cd_friction == pytest.approx(
        2.0 * 0.075 / 16.0, rel=0.03)


def test_wrong_input_is_refused():
    with pytest.raises(ValueError, match="one of"):
        cavity.full_cavity(PLATE, 5.0, start=0.0)
    with pytest.raises(ValueError, match="longer than"):
        cavity.full_cavity(PLATE, 5.0, length=1.1, start=0.0)
    with pytest.raises(ValueError, match="trailing edge"):
        cavity.wet(PLATE + [[0.0, 0.01], [0.0, 0.0], [0.0, 0.0]], 5.0)
