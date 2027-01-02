"""The stall delay of a strip, host part (`solver.stall_delay`; design
`docs/superpowers/specs/2027-01-01-stall-delay-design.md`, section 8)."""

import math

import numpy as np
import pytest

from hydrosandbox.solver import stall_delay as sd

SLOPE = 2.0 * math.pi
ALPHA = np.radians(np.arange(-30.0, 30.01, 0.5))
STALL = math.radians(14.0)


def _curve(zero=0.0, stall=STALL):
    """A lift curve: a line to the stall on each side of `zero`, then a fall to 60 % in 6 deg."""
    x = ALPHA - zero
    size = np.abs(x)
    past = np.clip((size - stall) / math.radians(6.0), 0.0, 1.0)
    return np.sign(x) * SLOPE * np.minimum(size, stall) * (1.0 - 0.4 * past)


def _cells(zero=0.0):
    return sd.section_cells(_curve(zero)[None], ALPHA, np.array([SLOPE]),
                            np.array([[zero - STALL, zero + STALL]]))


def _read(cells, alpha):
    return sd.SectionRead(
        zero_rad=np.full(1, cells.zero_rad[0]),
        stall_rad=np.full((1, 2), STALL),
        separation=lambda a: np.interp(a, ALPHA, cells.separation[0]),
    )


def _run(motion, rate, steps, ds=0.5, zero=0.0):
    """The lift and the state of one strip for the incidence `motion(s)` and the pitch rate
    `rate(s)`, `s` in half chords."""
    cells, state, out = _cells(zero), sd.start(1), []
    for i in range(steps):
        alpha = np.array([motion(i * ds)])
        state = sd.advance(state, alpha, _read(cells, alpha), np.array([rate(i * ds)]),
                           np.array([ds]))
        steady = np.interp(alpha, ALPHA, _curve(zero))
        attached = np.interp(alpha, ALPHA, cells.separation[0])
        gain = np.interp(alpha, ALPHA, cells.gain[0])
        out.append((alpha[0], (steady + sd.lift_change(state, attached, gain))[0], *state[0]))
    return np.array(out)


def test_the_separation_gives_the_section_curve_back():
    cells = _cells(math.radians(-3.0))
    x = ALPHA - cells.zero_rad[0]
    assert cells.zero_rad[0] == pytest.approx(math.radians(-3.0), abs=1e-6)
    separated = SLOPE * x - cells.gain[0]
    again = cells.separation[0] * SLOPE * x + (1.0 - cells.separation[0]) * separated
    assert again == pytest.approx(_curve(math.radians(-3.0)), abs=0.01)  # cl / 2 near f = 1
    assert cells.separation[0].min() >= 0.0 and cells.separation[0].max() <= 1.0
    assert cells.separation[0][np.abs(x) < STALL - 0.01] == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize("deg", [-25.0, -5.0, 0.0, 10.0, 17.0, 25.0])
def test_a_steady_strip_has_the_lift_of_its_table_from_the_first_step(deg):
    got = _run(lambda s: math.radians(deg), lambda s: 0.0, 40)
    assert got[:, 1] == pytest.approx(np.interp(math.radians(deg), ALPHA, _curve()), abs=1e-12)


def test_a_fast_pitch_up_goes_past_the_steady_highest_lift_and_comes_back():
    def motion(s):
        return math.radians(min(25.0, 5.0 + 0.5 * s))
    got = _run(motion, lambda s: math.radians(0.5) if s < 40.0 else 0.0, 400)
    top = SLOPE * STALL
    assert got[:, 1].max() > 1.1 * top
    assert got[-1, 1] == pytest.approx(np.interp(math.radians(25.0), ALPHA, _curve()), abs=1e-3)


def test_the_delay_is_the_same_on_the_two_sides():
    def up(s):
        return math.radians(18.0) * math.sin(0.05 * s)
    def rate(s):
        return math.radians(18.0) * 0.05 * math.cos(0.05 * s)
    one = _run(up, rate, 500)
    two = _run(lambda s: -up(s), lambda s: -rate(s), 500)
    assert two[:, 1] == pytest.approx(-one[:, 1], abs=1e-12)


def test_the_lift_on_the_way_down_after_stall_is_below_that_on_the_way_up():
    def motion(s):
        return math.radians(13.0 - 8.0 * math.cos(0.05 * s))
    def rate(s):
        return math.radians(8.0) * 0.05 * math.sin(0.05 * s)
    got = _run(motion, rate, 504)[252:]  # the second cycle
    half = len(got) // 2
    up = np.interp(math.radians(15.0), got[:half, 0], got[:half, 1])
    down = np.interp(math.radians(15.0), got[half:, 0][::-1], got[half:, 1][::-1])
    assert up - down > 0.3


def test_the_raised_stall_angle_follows_the_pitch_rate_with_a_quarter_of_the_lag():
    """`dossantos2021a` eq. 8: with a small `R'` the lag of `R_t` is `T_a / 4` = 1 half chord."""
    got = _run(lambda s: 0.0, lambda s: 0.5 * sd.RATE_LIMIT, 3, ds=0.5)
    first = 0.5 * (1.0 - math.exp(-0.5 / (sd.ANGLE_LAG / 4.0)))
    assert got[1, 2 + sd.RATE] == pytest.approx(first, rel=0.01)


def test_the_stalled_state_ends_when_the_flow_is_attached_again():
    def motion(s):
        return math.radians(20.0 if s < 50.0 else 2.0)
    got = _run(motion, lambda s: 0.0, 400)
    assert got[90, 2 + sd.STALLED] == 1.0
    assert got[-1, 2 + sd.STALLED] == 0.0
    assert got[-1, 1] == pytest.approx(SLOPE * math.radians(2.0), abs=1e-3)


def test_the_drag_change_is_that_of_the_separation_lag():
    """`hansen2004` eq. 26, with the drag above its value at zero lift."""
    state = sd.start(1)
    state[0, sd.SEPARATION] = 1.0
    got = sd.drag_change(state, np.array([0.25]), np.array([0.21]), np.array([0.01]))
    assert got == pytest.approx(0.2 * (0.0 - 0.0625))
