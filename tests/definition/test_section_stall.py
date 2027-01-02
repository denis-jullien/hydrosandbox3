"""The highest lift of a section by `roskam2004` eq. 8.3, and the correction of a lift table."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.definition.section_stall import (
    LINE_LEAST_DEG,
    PAST_STALL_END_DEG,
    SEPARATED_AT,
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


def _ends(raw):
    """The highest and the lowest lift of `raw` `(F, R, A)` at each Reynolds node, then those at 9
    million: here `RE` is 9 million."""
    each = np.stack([raw.max(axis=(0, 2)), raw.min(axis=(0, 2))], axis=-1)
    return np.concatenate([each, each[-1:]])


def test_the_correction_gives_the_highest_lift_of_the_rule_and_keeps_the_slope():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    goal = highest_lift(shape, 9e6)
    raw = _curve()[None, None, :]
    new = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))[0]
    assert goal < 1.8
    assert new.max() == pytest.approx(goal, rel=2e-3)   # the grid of the incidence
    assert new.min() == pytest.approx(-goal, rel=2e-3)  # a section with no camber: two equal sides
    small = np.abs(ALPHA) <= np.radians(0.5)
    assert np.allclose(new[0, 0, small], raw[0, 0, small], atol=1e-3)


def test_half_of_the_correction_is_in_the_angle_and_half_bends_the_curve():
    """`m = t b` with `t = sqrt(m)`: the stall comes at `1 / t` of its angle from zero lift, and the
    lift loses a part that grows with the lift, to `1 - 1 / b` at the top."""
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None]
    half = np.sqrt(raw.max() / highest_lift(shape, 9e6))
    new = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))[0][0, 0]
    assert half > 1.05
    assert ALPHA[new.argmax()] == pytest.approx(ALPHA[raw.argmax()] / half, abs=ALPHA[1] - ALPHA[0])
    x = np.radians(np.array([-8.0, -4.0, 3.0, 6.0, 9.0]))
    shifted = np.interp(half * x, ALPHA, raw[0, 0]) / half
    part = np.abs(shifted) / (raw.max() / half)
    assert np.interp(x, ALPHA, new) == pytest.approx(
        shifted * (1.0 - (1.0 - 1.0 / half) * part), abs=3e-3)
    rising = new[(ALPHA >= 0.0) & (ALPHA <= ALPHA[new.argmax()])]
    assert (np.diff(rising) > 0.0).all()


def test_the_correction_never_raises_the_lift():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve(top=0.9)[None, None, :]
    assert np.array_equal(corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))[0], raw)


def test_below_9_million_the_factor_is_that_of_9_million():
    """`loftin1949`: the tables are too high by nearly the same factor at each Reynolds number. The
    chart of eq. 8.3 is read at 9 million or more only."""
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    re = np.array([1e5, 2e6, 8.9e6, 9e6, 25e6])
    tops = np.array([1.1, 1.5, 1.79, 1.8, 2.0])
    raw = np.stack([_curve(top=top) for top in tops])[None]
    drag = np.repeat(DRAG, re.size, axis=1)
    ends = np.append(np.stack([tops, -tops], axis=-1), [[1.8, -1.9]], axis=0)
    new = corrected_sweeps(raw, drag, ALPHA, re, np.zeros(1), shape, ends)[0][0]
    up, down = 1.8 / highest_lift(shape, 9e6), 1.9 / highest_lift(shape, 9e6)
    assert new[:3].max(axis=-1) == pytest.approx(tops[:3] / up, rel=2e-3)
    assert new[:3].min(axis=-1) == pytest.approx(-tops[:3] / down, rel=2e-3)
    assert new[3:].max(axis=-1) == pytest.approx(
        [highest_lift(shape, 9e6), highest_lift(shape, 25e6)], rel=2e-3)


def test_a_section_that_is_not_too_high_at_9_million_stays_below_it():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve(top=1.8)[None, None]
    new = corrected_sweeps(raw, DRAG, ALPHA, np.array([2e6]), np.zeros(1), shape,
                           np.array([[1.8, -1.8], [0.9, -0.9]]))[0]
    assert np.array_equal(new, raw)


def test_past_the_end_of_the_table_the_lift_is_held():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = (5.5 * ALPHA)[None, None, :]  # no stall in the sweep: the end is the highest lift
    new = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))[0][0, 0]
    top = new.max()
    assert top == pytest.approx(highest_lift(shape, 9e6), rel=1e-9)
    assert np.allclose(new[ALPHA > np.radians(18.5)], top)


def test_the_two_sides_of_a_section_with_no_camber_are_equal_when_the_sweep_ends_before_a_stall():
    """The sweep goes from -16 to 20 deg and the section stalls at 18.5 deg: the lift of the lower
    side is cut, and its scale and its bend come from `ends`, a wider sweep."""
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve(a=2.2 * 0.5 * np.pi / np.radians(18.5), top=2.2)[None, None]
    top = float(raw.max())
    assert raw[..., 0] > -0.99 * top and raw.argmin() == 0
    for re in (4e6, 9e6, 14e6):
        new, drag = corrected_sweeps(raw, DRAG, ALPHA, np.array([re]), np.zeros(1), shape,
                                     np.array([[top, -top], [top, -top]]))
        x = np.radians(np.arange(1.0, 13.5, 0.5))  # past it the table has no lower side
        for sweep, sign in ((new[0, 0], -1.0), (drag[0, 0], 1.0)):
            assert np.interp(x, ALPHA, sweep) == pytest.approx(
                sign * np.interp(-x, ALPHA, sweep), rel=1e-9)
        assert np.interp(0.2, ALPHA, new[0, 0]) < 0.97 * np.interp(0.2, ALPHA, raw[0, 0])


def test_each_flap_angle_has_the_scale_of_flap_0():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    flap = np.radians([-5.0, 5.0])  # no node at 0: the scale comes from the line between
    raw = np.stack([_curve(flap_shift=-0.04), _curve(flap_shift=0.04)])[:, None, :]
    new = corrected_sweeps(raw, np.repeat(DRAG, flap.size, axis=0), ALPHA, RE, flap, shape,
                           _ends(raw.mean(axis=0, keepdims=True)))[0]
    scale = raw.max(axis=-1) / new.max(axis=-1)
    assert scale[0, 0] == pytest.approx(scale[1, 0], rel=5e-3)
    assert scale[0, 0] > 1.1


def test_the_table_given_is_not_changed():
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None, :]
    kept = raw.copy()
    corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))[0]
    assert np.array_equal(raw, kept)


def test_the_drag_gets_the_shift_of_the_lift():
    """`cd_new(a0 + x) = cd(a0 + t x)` with the angle part `t` of the lift: the same state of the
    flow."""
    shape = stall_shape(hs.Airfoil.naca4("0012", n=201))
    raw = _curve()[None, None]
    t = np.sqrt(raw.max() / highest_lift(shape, 9e6))
    _, drag = corrected_sweeps(raw, DRAG, ALPHA, RE, np.zeros(1), shape, _ends(raw))
    x = np.radians(np.array([-9.0, -4.0, 0.0, 4.0, 9.0]))
    assert t > 1.0
    assert np.interp(x, ALPHA, drag[0, 0]) == pytest.approx(0.01 + (t * x) ** 2, rel=2e-3)


def _past(cl, cd, alpha=ALPHA, flap=0.0, chord=0.0):
    axis, lift, drag = past_stall(cl[None, None], cd[None, None], alpha, np.array([flap]), chord)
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


def test_in_separated_flow_the_fits_read_the_incidence_of_the_chord():
    """`leishman2006` eq. 7.109 and 7.113: a zero-lift angle of -2 deg does not move them."""
    axis, lift, drag = _past(_curve(top=1.3, flap_shift=np.radians(2.0)), DRAG[0, 0])
    for deg in (-165.0, -160.0, -90.0, -45.0, -30.0, 30.0, 45.0, 90.0, 150.0):
        x = np.radians(np.clip(deg, -PAST_STALL_END_DEG, PAST_STALL_END_DEG))
        assert np.interp(np.radians(deg), axis, lift) == pytest.approx(
            1.175 * np.sin(2 * x), abs=2e-3)
        assert np.interp(np.radians(deg), axis, drag) == pytest.approx(
            1.135 - 1.05 * np.cos(2 * x), abs=2e-3)


def test_between_stall_and_full_separation_the_two_are_straight_lines():
    """Full separation is at `SEPARATED_AT` times the stall incidence, from zero lift."""
    cl, cd = _curve(a=8.0, top=1.3, flap_shift=np.radians(2.0)), DRAG[0, 0]
    axis, lift, drag = _past(cl, cd)
    zero = np.radians(-2.0)
    stall = ALPHA[np.argmax(cl)]
    end = zero + SEPARATED_AT * (stall - zero)
    assert end - stall > np.radians(LINE_LEAST_DEG)
    middle = 0.5 * (stall + end)
    assert np.interp(middle, axis, lift) == pytest.approx(
        0.5 * (cl.max() + 1.175 * np.sin(2 * end)), abs=5e-3)
    assert np.interp(middle, axis, drag) == pytest.approx(
        0.5 * (np.interp(stall, ALPHA, cd) + 1.135 - 1.05 * np.cos(2 * end)), abs=5e-3)


def test_an_early_stall_has_a_line_of_the_least_length():
    """A stall at 6 deg: 1.4 times that is 2.4 deg farther, less than `LINE_LEAST_DEG`."""
    cl, cd = _curve(top=0.6), DRAG[0, 0]
    stall = ALPHA[np.argmax(cl)]
    assert (SEPARATED_AT - 1.0) * stall < np.radians(LINE_LEAST_DEG)
    axis, lift, _ = _past(cl, cd)
    end = stall + np.radians(LINE_LEAST_DEG)
    assert np.interp(0.5 * (stall + end), axis, lift) == pytest.approx(
        0.5 * (cl.max() + 1.175 * np.sin(2 * end)), abs=5e-3)


def test_a_flap_turns_the_chord_line_for_the_drag():
    """Nose to trailing edge: a flap of 36 % chord at 20 deg turns the chord by 7.2 deg."""
    flap, e = np.radians(20.0), 0.36
    turn = np.arctan2(e * np.sin(flap), 1.0 - e + e * np.cos(flap))
    assert np.degrees(turn) == pytest.approx(7.2, abs=0.1)
    axis, _, drag = _past(_curve(top=1.3), DRAG[0, 0], flap=flap, chord=e)
    for deg in (-60.0, -35.0, 35.0, 60.0):
        assert np.interp(np.radians(deg), axis, drag) == pytest.approx(
            1.135 - 1.05 * np.cos(2 * (np.radians(deg) + turn)), abs=2e-3)


def test_the_two_sides_of_a_section_are_mirror_images():
    """A section turned over with its flap the other way has the lift the other way."""
    cl, cd = _curve(top=1.3), DRAG[0, 0]
    axis, lift, drag = _past(cl, cd, flap=np.radians(15.0), chord=0.3)
    other, mirror, same = _past(-cl[::-1], cd[::-1], -ALPHA[::-1],
                                np.radians(-15.0), 0.3)
    at = np.radians(np.linspace(-150.0, 150.0, 61))
    assert np.interp(at, axis, lift) == pytest.approx(-np.interp(-at, other, mirror), abs=5e-3)
    assert np.interp(at, axis, drag) == pytest.approx(np.interp(-at, other, same), abs=5e-3)


S809_FLAP = (
    # flap (deg, + toward the lower side), incidence (deg): change of lift and of drag
    (5.0, 24.0, 0.127, 0.046), (5.0, 27.0, 0.155, 0.065),
    (-5.0, 24.0, -0.092, -0.060), (-5.0, 27.0, -0.115, -0.086),
    (-10.0, 24.0, -0.248, -0.115), (-10.0, 27.0, -0.266, -0.150),
    (-20.0, 24.0, -0.56, -0.19), (-20.0, 27.0, -0.62, -0.26),
)
"""`ramsay1996`, appendix B, tables 2 to 6: the sealed flap of 36 % chord on the S809, clean, Re 1
million, against the same section at flap 0."""


def test_the_flap_in_separated_flow_is_that_of_the_s809_test():
    cl, cd = _curve(top=1.0), DRAG[0, 0]
    axis, lift0, drag0 = _past(cl, cd, chord=0.36)
    miss = []
    for flap, deg, dl, dd in S809_FLAP:
        _, lift, drag = _past(cl, cd, flap=np.radians(flap), chord=0.36)
        at = np.radians(deg)
        miss.append((np.interp(at, axis, lift - lift0) - dl, np.interp(at, axis, drag - drag0) - dd))
    rms = np.sqrt(np.mean(np.square(miss), axis=0))
    assert rms[0] < 0.07 and rms[1] < 0.05


def test_a_sweep_on_one_side_of_zero_lift_has_finite_curves():
    """A flap at a large angle: each incidence of the sweep has lift to one side."""
    _, lift, drag = _past(3.0 + 2.0 * ALPHA, DRAG[0, 0])
    assert np.isfinite(lift).all() and np.isfinite(drag).all() and (drag > 0.0).all()
