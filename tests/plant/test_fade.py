"""The sea fade of the plant (`hydrosandbox.plant.fade`; ROS node design 5.1, "Sea change"): a
change of sea is a weighted sum of the old and the new sea, so the surface has no jump."""

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.plant.fade import Fade, joined
from hydrosandbox.solver.sea_step import SEA_ROWS

POINT = np.array([[12.0, -7.0]])
A = hs.Sea.regular(height_m=0.4, period_s=3.0, from_deg=0.0)
B = hs.Sea.regular(height_m=0.2, period_s=5.0, from_deg=90.0)


def height(sea: hs.Sea | None, point: np.ndarray, time_s: float) -> float:
    return 0.0 if sea is None else float(sea.height_m(point, time_s)[0])


def _big(n: int) -> hs.Sea:
    return hs.Sea.from_table(np.full(n, 0.01), np.linspace(1.0, 3.0, n), np.zeros(n), np.zeros(n))


def test_the_surface_of_a_fade_is_the_weighted_sum_of_the_two_seas():
    fade = Fade(A, B, start_s=10.0, length_s=4.0)
    for t, f in ((10.0, 0.0), (11.0, 0.25), (14.0, 1.0), (20.0, 1.0)):
        want = (1 - f) * height(A, POINT, t) + f * height(B, POINT, t)
        assert height(fade.at(t), POINT, t) == pytest.approx(want, abs=1e-12)


def test_before_the_start_the_old_sea_is_there():
    fade = Fade(A, B, start_s=10.0, length_s=4.0)
    assert height(fade.at(5.0), POINT, 5.0) == pytest.approx(height(A, POINT, 5.0), abs=1e-12)


def test_done_is_true_from_the_end_of_the_fade():
    fade = Fade(A, B, start_s=10.0, length_s=4.0)
    assert [fade.done(t) for t in (9.0, 10.0, 13.9, 14.0, 20.0)] == [False, False, False, True, True]


def test_a_change_in_the_middle_starts_from_the_sea_of_that_instant():
    fade = Fade(A, B, start_s=10.0, length_s=4.0)
    c = hs.Sea.regular(height_m=0.3, period_s=4.0, from_deg=45.0)
    t = 11.0
    again = fade.changed(c, t)
    assert again.start_s == t and again.length_s == fade.length_s
    # no jump of the surface at the instant of the change
    for time_s in (t, t + 0.3):
        assert height(again.at(t), POINT, time_s) == pytest.approx(
            height(fade.at(t), POINT, time_s), abs=1e-12)
    assert height(again.at(t + 4.0), POINT, t + 4.0) == pytest.approx(
        height(c, POINT, t + 4.0), abs=1e-12)


def test_a_fade_from_no_sea_and_to_no_sea():
    up = Fade(None, B, start_s=0.0, length_s=2.0)
    assert up.at(0.0) is None
    assert height(up.at(1.0), POINT, 3.0) == pytest.approx(0.5 * height(B, POINT, 3.0), abs=1e-12)
    assert height(up.at(2.0), POINT, 3.0) == pytest.approx(height(B, POINT, 3.0), abs=1e-12)
    down = Fade(A, None, start_s=0.0, length_s=2.0)
    assert height(down.at(0.5), POINT, 3.0) == pytest.approx(0.75 * height(A, POINT, 3.0), abs=1e-12)
    assert down.at(2.0) is None
    assert Fade(None, None, start_s=0.0, length_s=2.0).at(1.0) is None


def test_more_than_sea_rows_components_is_refused_and_names_the_two_counts():
    first, second = _big(SEA_ROWS - 10), _big(20)
    with pytest.raises(InvalidDefinition) as caught:
        joined(((first, 1.0), (second, 1.0)))
    assert caught.value.data["field"] == "sea"
    assert str(SEA_ROWS - 10) in caught.value.message and "20" in caught.value.message
    assert str(SEA_ROWS) in caught.value.message


def test_a_change_that_is_too_large_is_refused_and_the_fade_goes_on():
    fade = Fade(_big(SEA_ROWS - 10), B, start_s=0.0, length_s=2.0)
    with pytest.raises(InvalidDefinition):
        fade.changed(_big(SEA_ROWS - 10), 1.0)
    assert height(fade.at(1.0), POINT, 1.0) == pytest.approx(
        0.5 * height(fade.old, POINT, 1.0) + 0.5 * height(B, POINT, 1.0), abs=1e-12)


def test_a_factor_zero_or_no_sea_is_left_out():
    assert joined(()) is None
    assert joined(((None, 1.0), (A, 0.0))) is None
    one = joined(((A, 1.0), (B, 0.0), (None, 1.0)))
    assert one is not None and len(one) == len(A)


def test_two_seas_of_different_depths_are_refused():
    shallow, deep = A.__class__.regular(height_m=0.4, period_s=3.0, from_deg=0.0, depth_m=20.0), A
    with pytest.raises(InvalidDefinition) as caught:
        joined(((shallow, 0.5), (deep, 0.5)))
    assert caught.value.data["field"] == "sea"
    same = joined(((shallow, 0.5), (shallow, 0.5)))
    assert same is not None and same.depth_m == 20.0


def test_length_zero_gives_the_new_sea_at_once():
    fade = Fade(A, B, start_s=10.0, length_s=0.0)
    for t in (5.0, 10.0, 12.0):
        assert height(fade.at(t), POINT, t) == pytest.approx(height(B, POINT, t), abs=1e-12)
    assert fade.done(10.0)
