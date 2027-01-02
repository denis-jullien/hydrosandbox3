"""The highest lift of a section by `roskam2004` eq. 8.3, and the correction of a lift table."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import (
    corrected_lift,
    highest_lift,
    nose_step,
    stall_shape,
)

MEASURED_9E6 = {  # roskam2004, Table 8.1a: smooth leading edge, Re 9 million
    "0006": 0.92, "0009": 1.32, "1408": 1.35, "1410": 1.50, "1412": 1.58, "2412": 1.68,
    "2415": 1.63, "2418": 1.47, "2421": 1.47, "2424": 1.29, "4412": 1.67, "4415": 1.64,
    "4418": 1.53, "4421": 1.47, "4424": 1.38,
}


@pytest.mark.parametrize(("code", "dy"), [("0009", 2.35), ("1410", 2.60), ("2415", 3.80),
                                          ("4412", 3.08)])
def test_the_nose_step_is_that_of_table_8_2(code, dy):
    assert nose_step(hs.Airfoil.naca4(code, n=201)) == pytest.approx(dy, abs=0.15)


def test_the_highest_lift_is_near_the_measured_one():
    ratio = np.array([highest_lift(stall_shape(hs.Airfoil.naca4(code, n=201)), 9e6) / measured
                      for code, measured in MEASURED_9E6.items()])
    assert 0.98 <= ratio.mean() <= 1.06
    assert ratio.std() <= 0.08


def test_the_reynolds_step_is_held_below_3_million_and_above_25_million():
    shape = stall_shape(hs.Airfoil.naca4("0015", n=201))
    assert highest_lift(shape, 1e5) == highest_lift(shape, 3e6)
    assert highest_lift(shape, 1e8) == highest_lift(shape, 25e6)
    assert highest_lift(shape, 3e6) < highest_lift(shape, 9e6) < highest_lift(shape, 25e6)


def test_camber_helps_the_side_it_bends_to_and_not_the_other_side():
    shape = stall_shape(hs.Airfoil.naca4("4412", n=201))
    flat = dataclasses.replace(shape, camber_pct=0.0)
    assert highest_lift(shape, 9e6) > highest_lift(flat, 9e6)
    assert highest_lift(shape.turned_over(), 9e6) == highest_lift(flat, 9e6)


ALPHA = np.radians(np.arange(-16.0, 20.5, 0.5))
RE = np.array([9e6])


def _curve(a=12.0, top=1.8, flap_shift=0.0):
    """A smooth lift curve with the slope `a` at zero lift and the highest lift `top`, both
    sides."""
    x = ALPHA + flap_shift
    return top * np.sin(np.clip(a * x / top, -0.75 * np.pi, 0.75 * np.pi))


def test_the_correction_gives_the_highest_lift_of_the_rule_and_keeps_the_slope():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    goal = highest_lift(shape, 9e6)
    raw = _curve()[None, None, :]
    new = corrected_lift(raw, ALPHA, RE, np.zeros(1), shape)
    assert goal < 1.8
    assert new.max() == pytest.approx(goal, rel=2e-3)   # the grid of the incidence
    assert new.min() == pytest.approx(-goal, rel=2e-3)  # a section with no camber: two equal sides
    small = np.abs(ALPHA) <= np.radians(2.0)
    assert np.allclose(new[0, 0, small], raw[0, 0, small], atol=2e-3)
    assert ALPHA[new[0, 0].argmax()] < ALPHA[raw[0, 0].argmax()]


def test_the_correction_never_raises_the_lift():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve(top=0.9)[None, None, :]
    assert np.array_equal(corrected_lift(raw, ALPHA, RE, np.zeros(1), shape), raw)


def test_past_the_end_of_the_table_the_lift_is_held():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = (5.5 * ALPHA)[None, None, :]  # no stall in the sweep: the end is the highest lift
    new = corrected_lift(raw, ALPHA, RE, np.zeros(1), shape)[0, 0]
    top = new.max()
    assert top == pytest.approx(highest_lift(shape, 9e6), rel=1e-9)
    assert np.allclose(new[ALPHA > np.radians(17.0)], top)


def test_each_flap_angle_has_the_scale_of_flap_0():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    flap = np.radians([-5.0, 5.0])  # no node at 0: the scale comes from the line between
    raw = np.stack([_curve(flap_shift=-0.04), _curve(flap_shift=0.04)])[:, None, :]
    new = corrected_lift(raw, ALPHA, RE, flap, shape)
    scale = raw.max(axis=-1) / new.max(axis=-1)
    assert scale[0, 0] == pytest.approx(scale[1, 0], rel=5e-3)
    assert scale[0, 0] > 1.1


def test_the_table_given_is_not_changed():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None, :]
    kept = raw.copy()
    corrected_lift(raw, ALPHA, RE, np.zeros(1), shape)
    assert np.array_equal(raw, kept)
