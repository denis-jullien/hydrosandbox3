"""The highest lift of a section by `roskam2004` eq. 8.3, and the correction of a lift table."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import (
    LINE_END_DEG,
    PAST_STALL_END_DEG,
    corrected_sweeps,
    highest_lift,
    nose_step,
    past_stall,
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
DRAG = (0.01 + ALPHA**2)[None, None]


def _curve(a=12.0, top=1.8, flap_shift=0.0):
    """A smooth lift curve with the slope `a` at zero lift and the highest lift `top`, both
    sides."""
    x = ALPHA + flap_shift
    return top * np.sin(np.clip(a * x / top, -0.75 * np.pi, 0.75 * np.pi))


def test_the_correction_gives_the_highest_lift_of_the_rule_and_keeps_the_slope():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    goal = highest_lift(shape, 9e6)
    raw = _curve()[None, None, :]
    new = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape)[0]
    assert goal < 1.8
    assert new.max() == pytest.approx(goal, rel=2e-3)   # the grid of the incidence
    assert new.min() == pytest.approx(-goal, rel=2e-3)  # a section with no camber: two equal sides
    small = np.abs(ALPHA) <= np.radians(2.0)
    assert np.allclose(new[0, 0, small], raw[0, 0, small], atol=2e-3)
    assert ALPHA[new[0, 0].argmax()] < ALPHA[raw[0, 0].argmax()]


def test_the_correction_never_raises_the_lift():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve(top=0.9)[None, None, :]
    assert np.array_equal(corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape)[0], raw)


def test_past_the_end_of_the_table_the_lift_is_held():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = (5.5 * ALPHA)[None, None, :]  # no stall in the sweep: the end is the highest lift
    new = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape)[0][0, 0]
    top = new.max()
    assert top == pytest.approx(highest_lift(shape, 9e6), rel=1e-9)
    assert np.allclose(new[ALPHA > np.radians(17.0)], top)


def test_each_flap_angle_has_the_scale_of_flap_0():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    flap = np.radians([-5.0, 5.0])  # no node at 0: the scale comes from the line between
    raw = np.stack([_curve(flap_shift=-0.04), _curve(flap_shift=0.04)])[:, None, :]
    new = corrected_sweeps(raw, np.repeat(DRAG, flap.size, axis=0), ALPHA, RE, flap, shape)[0]
    scale = raw.max(axis=-1) / new.max(axis=-1)
    assert scale[0, 0] == pytest.approx(scale[1, 0], rel=5e-3)
    assert scale[0, 0] > 1.1


def test_the_table_given_is_not_changed():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None, :]
    kept = raw.copy()
    corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape)[0]
    assert np.array_equal(raw, kept)


def test_the_drag_gets_the_shift_of_the_lift():
    """`cd_new(a0 + x) = cd(a0 + m x)` with the `m` of the lift: the same state of the flow."""
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None]
    m = raw.max() / highest_lift(shape, 9e6)
    _, drag = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape)
    x = np.radians(np.array([-9.0, -4.0, 0.0, 4.0, 9.0]))
    assert m > 1.0
    assert np.interp(x, ALPHA, drag[0, 0]) == pytest.approx(0.01 + (m * x) ** 2, rel=2e-3)


def _past(cl, cd, alpha=ALPHA):
    axis, lift, drag = past_stall(cl[None, None], cd[None, None], alpha)
    return axis, lift[0, 0], drag[0, 0]


def test_the_wide_axis_has_the_nodes_of_the_table():
    axis, _, _ = _past(_curve(), DRAG[0, 0])
    step = ALPHA[1] - ALPHA[0]
    assert np.allclose(np.diff(axis), step, rtol=1e-9)
    assert axis[0] <= -np.radians(PAST_STALL_END_DEG) and axis[-1] >= np.radians(PAST_STALL_END_DEG)
    assert np.abs(axis[:, None] - ALPHA[None]).min(axis=0).max() < 1e-12


def test_up_to_the_highest_lift_the_sweep_is_as_it_was():
    cl, cd = _curve(top=1.3), DRAG[0, 0]
    axis, lift, drag = _past(cl, cd)
    low, high = ALPHA[np.argmin(cl)], ALPHA[np.argmax(cl)]
    inside = (axis >= low - 1e-9) & (axis <= high + 1e-9)
    assert np.allclose(lift[inside], np.interp(axis[inside], ALPHA, cl), atol=1e-12)
    assert np.allclose(drag[inside], np.interp(axis[inside], ALPHA, cd), atol=1e-12)


def test_from_20_deg_the_lift_and_the_drag_are_the_fits_of_leishman():
    """`leishman2006` eq. 7.109 and 7.113, on the two sides of a zero-lift angle of -2 deg."""
    zero = np.radians(-2.0)
    axis, lift, drag = _past(_curve(top=1.3, flap_shift=-zero), DRAG[0, 0])
    for deg in (-160.0, -90.0, -45.0, -25.0, 25.0, 45.0, 90.0, 150.0):
        x = np.radians(deg) - zero
        if abs(x) > np.radians(PAST_STALL_END_DEG):
            x = np.copysign(np.radians(PAST_STALL_END_DEG), x)
        assert np.interp(np.radians(deg), axis, lift) == pytest.approx(
            1.175 * np.sin(2 * x), abs=2e-3)
        assert np.interp(np.radians(deg), axis, drag) == pytest.approx(
            1.135 - 1.05 * np.cos(2 * x), abs=2e-3)


def test_between_stall_and_20_deg_the_two_are_straight_lines():
    cl, cd = _curve(top=1.3), DRAG[0, 0]
    axis, lift, drag = _past(cl, cd)
    stall = ALPHA[np.argmax(cl)]
    end = np.radians(20.0)
    middle = 0.5 * (stall + end)
    assert np.interp(middle, axis, lift) == pytest.approx(
        0.5 * (cl.max() + 1.175 * np.sin(2 * end)), abs=5e-3)
    assert np.interp(middle, axis, drag) == pytest.approx(
        0.5 * (np.interp(stall, ALPHA, cd) + 1.135 - 1.05 * np.cos(2 * end)), abs=5e-3)


def test_a_late_stall_has_a_line_of_the_least_length():
    """A sweep that rises to its end at 20 deg: the line to the fits is `LINE_END_DEG[1]` long."""
    cl, cd = 2.0 * np.pi * ALPHA * 0.8, DRAG[0, 0]
    axis, lift, _ = _past(cl, cd)
    end = np.radians(20.0 + LINE_END_DEG[1])
    assert np.interp(np.radians(20.0), axis, lift) == pytest.approx(cl[-1], abs=1e-9)
    assert np.interp(end, axis, lift) == pytest.approx(1.175 * np.sin(2 * end), abs=2e-3)
    assert np.abs(np.diff(lift)).max() < 0.2


def test_a_sweep_on_one_side_of_zero_lift_has_finite_curves():
    """A flap at a large angle: each incidence of the sweep has lift to one side."""
    _, lift, drag = _past(3.0 + 2.0 * ALPHA, DRAG[0, 0])
    assert np.isfinite(lift).all() and np.isfinite(drag).all() and (drag > 0.0).all()
