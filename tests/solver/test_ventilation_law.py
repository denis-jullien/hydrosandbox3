# tests/solver/test_ventilation_law.py
"""The load law of a ventilated strip (`solver.ventilation`; ventilation design 3)."""

from __future__ import annotations

import math

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.ventilation import (
    StripFaces,
    cavity_number,
    face_angle,
    face_flap,
    strip_faces,
    strip_thickness,
    ventilated_cl,
)


def _arc(thickness: float) -> hs.Airfoil:
    """A section with two parabolic faces."""
    x = np.linspace(0.0, 1.0, 81)
    y = 2.0 * thickness * x * (1.0 - x)
    return hs.Airfoil.from_points(
        "arc", np.vstack([np.column_stack([x, y])[::-1], np.column_stack([x, -y])[1:]]))


def _faces(lower: float = 0.0, upper: float = 0.0, flap: float = 0.0) -> StripFaces:
    return StripFaces(np.array([lower]), np.array([upper]), np.array([flap]), np.array([False]))


def _thick_and_thin(angle: float) -> StripFaces:
    """Two strips with the face angle `angle`: the first thick, the second not."""
    both = np.full(2, angle)
    return StripFaces(both, both, np.zeros(2), np.array([True, False]))


def test_face_angle_of_a_parabolic_face():
    """By hand: slope of the lower face `-2 t (1 - 2 x)`, `x = xi^2`, `xi = (1 - c) / 2`:
    `x = 3/8 - c/2 + cos(2 theta)/8`, so the means over theta of slope times 1, c, cos(2 theta)
    are `-t/2`, `-t` and `t/4`: `alpha_f = t/2 - 2 t - t/4 = -7 t / 4`."""
    for side in ("lower", "upper"):
        assert face_angle(_arc(0.1), side) == pytest.approx(-0.175, abs=1e-3)


def test_a_camber_makes_the_lower_face_less_convex():
    wing = hs.Airfoil.naca4("4412")
    assert face_angle(wing, "lower") > face_angle(hs.Airfoil.naca4("0012"), "lower")
    assert face_angle(wing, "upper") < face_angle(hs.Airfoil.naca4("0012"), "upper")


@pytest.mark.parametrize("hinge", [0.0, 0.25, 0.5, 0.8])
def test_the_flap_turns_the_wet_face_behind_the_hinge(hinge):
    """By hand, the slope -1 for `theta > theta_h`, `cos theta_h = 1 - 2 sqrt(hinge)`:
    `[(pi - theta_h) + 2 sin theta_h - sin(2 theta_h) / 2] / pi`. It can be more than 1: a load
    near the trailing edge has a large moment about the leading edge."""
    at = math.acos(1.0 - 2.0 * math.sqrt(hinge))
    hand = (math.pi - at + 2.0 * math.sin(at) - 0.5 * math.sin(2.0 * at)) / math.pi
    assert face_flap(hinge) == pytest.approx(hand, abs=1e-3)


def test_the_law_and_its_mirror():
    """`(pi/2) (alpha + alpha_f) + 2 g z / U^2`, mirrored for air on the lower side."""
    sigma = cavity_number([0.5], [10.0])
    assert sigma[0] == pytest.approx(2.0 * 9.80665 * 0.5 / 100.0)
    cavity = 0.5 * math.pi * (0.1 - 0.05) + sigma[0]
    faces = _faces(lower=-0.05, upper=-0.05)
    up, margin = ventilated_cl([0.6], [0.1], [0.0], sigma, [1.0], faces)
    down, mirrored = ventilated_cl([-0.6], [-0.1], [0.0], sigma, [-1.0], faces)
    assert up[0] == pytest.approx(cavity) and margin[0] == pytest.approx(0.6 - cavity)
    assert down[0] == pytest.approx(-cavity) and mirrored[0] == pytest.approx(margin[0])


def test_a_strip_with_a_small_wet_load_stays_wet_and_no_air_is_exact():
    faces = _faces()
    small, margin = ventilated_cl([0.1], [0.05], [0.0], [0.3], [1.0], faces)
    assert small[0] == 0.1 and margin[0] < 0.0
    exact, _ = ventilated_cl([0.1 + 0.2], [0.05], [0.0], [0.0], [0.0], faces)
    assert exact[0] == 0.1 + 0.2
    half, _ = ventilated_cl([0.6], [0.0], [0.0], [0.2], [0.5], faces)
    assert half[0] == pytest.approx(0.4)


@pytest.mark.parametrize("side", [1.0, -1.0])
def test_a_thick_section_with_air_has_no_reversed_load(side):
    """The cavity load `(pi/2) (0.1 - 0.3) + 0.02` is below 0: the thick strip gives 0, the
    other one the law. Mirrored for air on the lower side."""
    faces = _thick_and_thin(-0.3)
    cl, margin = ventilated_cl([side * 0.6] * 2, [side * 0.1] * 2, [0.0] * 2, [0.02] * 2,
                               [side] * 2, faces)
    law = 0.5 * math.pi * (0.1 - 0.3) + 0.02
    assert cl[0] == 0.0 and cl[1] == pytest.approx(side * law)
    assert margin.tolist() == pytest.approx([0.6, 0.6 - law])
    flat, _ = ventilated_cl([side * 0.6] * 2, [-side * 0.1] * 2, [0.0] * 2, [0.0] * 2,
                            [side] * 2, faces.flat())
    assert flat[0] == 0.0 and flat[1] == pytest.approx(-side * 0.05 * math.pi)


def test_a_thick_section_above_zero_keeps_the_law():
    cl, _ = ventilated_cl([0.6] * 2, [0.5] * 2, [0.0] * 2, [0.02] * 2, [1.0] * 2,
                          _thick_and_thin(-0.3))
    assert cl.tolist() == pytest.approx([0.5 * math.pi * 0.2 + 0.02] * 2)


@pytest.mark.parametrize("code, thick", [("0012", False), ("0016", True)])
def test_the_thickness_of_the_strips(code, thick):
    wing = hs.Airfoil.naca4(code)
    foil = hs.Foil("foil", (hs.Section((0.0, -0.5, 0.3), 0.1, wing),
                            hs.Section((0.0, 0.5, 0.3), 0.1, wing)))
    craft = hs.Craft("thick", axes=hs.Axes.BODY, parts=[foil],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.5, 0.5, 0.5)))
    solve = hs.Solve(dt_s=0.004, reference_speed_ms=6.0, speed_range_ms=(5.0, 7.0),
                     step_ratio_limits=(0.1, 10.0))
    lay = layout(craft, hs.mesh(craft, solve))
    assert strip_thickness(lay) == pytest.approx(int(code[2:]) / 100.0, abs=1e-3)
    found = strip_faces(craft, lay).thick
    assert len(found) and (found == thick).all()


def test_the_cavity_number_at_rest_and_above_the_water():
    assert cavity_number([1.0, -1.0], [0.0, 5.0]).tolist() == [0.0, 0.0]


def test_the_load_of_a_ventilated_strut_is_that_of_the_measurement():
    """`breslin1959` fig. 12c, NACA 4412, 2 chords deep, `U / sqrt(g c)` 6: 8 points of the 62 of
    `docs/validation/ventilation.md`, section 1 (rms 0.020 there)."""
    from scripts.validate_ventilation import points, strut

    one = next(s for s in points() if s[0] == "breslin1959 fig. 12c" and s[3] == 6.0)
    error = [air - c for (_, air), (_, c) in zip(strut((*one, 20)), one[4], strict=True)]
    assert len(error) == 8 and np.sqrt(np.mean(np.square(error))) < 0.03
