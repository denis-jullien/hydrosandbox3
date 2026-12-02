"""`hs.Wrench` (design 6.9): the move of a wrench to another point, the turn to other axes, and
the refusals. The sites of `sim/` that use it give the same bits as before: `tests/baseline`."""

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.wrench import BODY

RNG = np.random.default_rng(20261202)


def _bits(array):
    return np.asarray(array, dtype=np.float64).tobytes()


def test_about_moves_the_moment_by_r_cross_f_exactly_on_integers():
    force = np.array([3.0, -2.0, 5.0])
    moment = np.array([1.0, 4.0, -6.0])
    wrench = hs.Wrench(force, moment, (1.0, 2.0, -1.0), BODY)
    moved = wrench.about((4.0, -1.0, 2.0))
    lever = np.array([4.0, -1.0, 2.0]) - np.array([1.0, 2.0, -1.0])  # (3, -3, 3)
    expected = moment - np.array([
        lever[1] * force[2] - lever[2] * force[1],
        lever[2] * force[0] - lever[0] * force[2],
        lever[0] * force[1] - lever[1] * force[0],
    ])
    assert _bits(moved.moment_nm) == _bits(expected)
    assert _bits(moved.force_n) == _bits(force)
    assert _bits(moved.about_m) == _bits([4.0, -1.0, 2.0])
    assert moved.axes == BODY


def test_about_moves_the_moment_by_r_cross_f_on_made_numbers():
    force, moment, a, p = RNG.normal(size=(4, 3))
    moved = hs.Wrench(force, moment, a, BODY).about(p)
    # The moment about p: M_a + (a - p) x F, with the cross product as the product of the
    # skew matrix of a - p (a calculation apart from that of the type).
    x, y, z = a - p
    skew = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    expected = moment + skew @ force
    scale = np.linalg.norm(a - p) * np.linalg.norm(force) + np.linalg.norm(moment)
    assert np.max(np.abs(moved.moment_nm - expected)) <= 1e-15 * scale
    # The power of the wrench on a rigid motion does not change with the point (a check
    # that does not use the cross product of the type).
    v, w = RNG.normal(size=(2, 3))
    power_a = force @ (v + np.cross(w, a)) + moment @ w
    power_p = force @ (v + np.cross(w, p)) + moved.moment_nm @ w
    assert abs(power_a - power_p) < 1e-14


def test_about_on_a_batch_and_back_is_the_first_wrench():
    force, moment = RNG.normal(size=(2, 5, 3))
    place = RNG.normal(size=3)
    wrench = hs.Wrench(force, moment, (0.0, 0.0, 0.0), BODY)
    moved = wrench.about(place)
    assert moved.moment_nm.shape == (5, 3)
    np.testing.assert_allclose(moved.about((0.0, 0.0, 0.0)).moment_nm, moment, atol=1e-14)


def test_about_from_the_origin_is_the_expression_of_the_joint_load():
    # `advance.Outputs.joint_load_of` before the wrench type:
    # `wrench[:, 3:] - np.cross(place, wrench[:, :3])`.
    rows = RNG.normal(size=(4, 6))
    rows[0, :3] = (-0.0, 0.0, -0.0)
    place = RNG.normal(size=3)
    moved = hs.Wrench(rows[:, :3], rows[:, 3:], (0.0, 0.0, 0.0), BODY).about(place)
    assert _bits(moved.moment_nm) == _bits(rows[:, 3:] - np.cross(place, rows[:, :3]))


def test_of_force_is_the_expression_of_the_sites():
    force = np.array([-0.0, 2.5, -1.25])
    at = np.array([0.3, -0.0, 0.7])
    place = np.array([0.1, 0.2, -0.0])
    # About the origin: `np.cross(at, force)` (statics, linearize, propulsion, appendages).
    about_origin = hs.Wrench.of_force(force, at)
    assert _bits(about_origin.moment_nm) == _bits(np.cross(at, force))
    assert _bits(about_origin.force_n) == _bits(force)
    assert _bits(about_origin.about_m) == _bits([0.0, 0.0, 0.0])
    assert _bits(about_origin.as_array()) == _bits(np.concatenate((force, np.cross(at, force))))
    # About a place: `np.cross(at - place, force)` (the buoyancy, weight and inertia terms of
    # the joint load).
    about_place = hs.Wrench.of_force(force, at, about_m=place)
    assert _bits(about_place.moment_nm) == _bits(np.cross(at - place, force))
    assert _bits(about_place.about_m) == _bits(place)


AXES = ("-x", "+y", "-z")
"""A signed permutation (a turn of 180 degrees about y): body x is the file -x, body z the file
-z."""


def test_in_axes_with_a_signed_permutation_is_by_index_and_sign():
    force = np.array([1.5, -0.0, 0.0])
    moment = np.array([0.0, 2.0, -3.0])
    about = np.array([0.25, -0.5, -0.0])
    turned = hs.Wrench(force, moment, about, BODY).in_axes(AXES)
    assert turned.axes == AXES
    # file x = -body x, file y = body y, file z = -body z; a negative zero changes sign.
    assert _bits(turned.force_n) == _bits([-1.5, -0.0, -0.0])
    assert _bits(turned.moment_nm) == _bits([-0.0, 2.0, 3.0])
    assert _bits(turned.about_m) == _bits([-0.25, -0.5, 0.0])
    # A matrix product turns -0.0 into 0.0: the turn is not one.
    rotation = np.diag([-1.0, 1.0, -1.0])
    assert _bits(rotation @ force) != _bits(turned.force_n)


def test_in_axes_of_a_permutation_with_a_change_of_index():
    # body x = file +y, body y = file -x, body z = file +z (a turn of 90 degrees about z).
    axes = ("+y", "-x", "+z")
    force = np.array([1.0, 2.0, 3.0])
    turned = hs.Wrench(force, force, force, BODY).in_axes(axes)
    assert _bits(turned.force_n) == _bits([-2.0, 1.0, 3.0])
    back = turned.in_axes(BODY)
    assert _bits(back.force_n) == _bits(force)


def test_in_axes_round_trip_is_bit_equal_and_the_same_axes_is_the_same_object():
    force, moment, about = RNG.normal(size=(3, 4, 3))
    force[1] = (-0.0, 0.0, -0.0)
    wrench = hs.Wrench(force, moment, about[0], BODY)
    assert wrench.in_axes(BODY) is wrench
    there = wrench.in_axes(AXES)
    assert there.in_axes(AXES) is there
    back = there.in_axes(BODY)
    for name in ("force_n", "moment_nm", "about_m"):
        assert _bits(getattr(back, name)) == _bits(getattr(wrench, name)), name
    # From one turned set of axes to another, through the body axes.
    other = ("+y", "-x", "+z")
    assert _bits(there.in_axes(other).in_axes(AXES).force_n) == _bits(there.force_n)


def test_two_wrenches_add_only_in_one_set_of_axes_and_about_one_point():
    one = hs.Wrench((1.0, 2.0, 3.0), (4.0, 5.0, 6.0), (0.0, 0.0, 0.0), BODY)
    two = hs.Wrench((0.5, 0.5, 0.5), (1.0, 1.0, 1.0), (0.0, 0.0, 0.0), BODY)
    total = one + two
    assert _bits(total.force_n) == _bits([1.5, 2.5, 3.5])
    assert _bits(total.moment_nm) == _bits([5.0, 6.0, 7.0])
    with pytest.raises(hs.InvalidDefinition, match="axes"):
        _ = one + two.in_axes(AXES)
    with pytest.raises(hs.InvalidDefinition, match="about"):
        _ = one + two.about((1.0, 0.0, 0.0))


def test_two_batch_wrenches_about_one_point_in_two_shapes_add():
    # Review M3 of Task 2: about_m (3,) and (K, 3) with the same row in each row is one point.
    point = np.array([0.5, -1.0, 2.0])
    force, moment = RNG.normal(size=(2, 4, 3))
    one = hs.Wrench(force, moment, point, BODY)
    two = hs.Wrench(force, moment, np.tile(point, (4, 1)), BODY)
    total = one + two
    assert _bits(total.force_n) == _bits(force + force)
    assert _bits(total.moment_nm) == _bits(moment + moment)
    assert _bits(np.broadcast_to(total.about_m, (4, 3))) == _bits(np.tile(point, (4, 1)))
    assert _bits((two + one).force_n) == _bits(force + force)
    moved = np.tile(point, (4, 1))
    moved[2, 0] = 0.0
    with pytest.raises(hs.InvalidDefinition, match="about"):
        _ = one + hs.Wrench(force, moment, moved, BODY)
    five = RNG.normal(size=(5, 3))
    with pytest.raises(hs.InvalidDefinition, match="about"):
        _ = two + hs.Wrench(five, five, np.tile(point, (5, 1)), BODY)


def test_a_wrench_is_frozen_and_its_arrays_are_read_only():
    force = np.array([1.0, 2.0, 3.0])
    wrench = hs.Wrench(force, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), BODY)
    with pytest.raises(AttributeError):
        wrench.axes = AXES  # type: ignore[misc]
    with pytest.raises(ValueError):
        wrench.force_n[0] = 2.0
    force[0] = 7.0  # the array of the caller stays writeable
    assert wrench.force_n[0] == 1.0  # and the wrench holds a copy (review M2 of Task 2)
    point = np.array([1.0, 0.0, 0.0])
    moved = wrench.about(point)
    point[0] = 5.0
    assert _bits(moved.about_m) == _bits([1.0, 0.0, 0.0])
    assert hs.Wrench((1.0, 2.0, 3.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)).axes == BODY


def test_the_copy_keeps_each_bit_and_casts_to_float64():
    # Review M2 of Task 2: the copy changes no value and no bit (-0.0, inf, nan stay).
    force = np.array([-0.0, np.inf, np.nan])
    moment = np.array([[-0.0, 1e-308, -3.5]], dtype=np.float32)
    wrench = hs.Wrench(force, force, (0, 0, 0), BODY)
    assert _bits(wrench.force_n) == force.tobytes() and wrench.force_n is not force
    assert wrench.force_n.dtype == np.float64 and wrench.about_m.dtype == np.float64
    batch = hs.Wrench(moment, moment, (0.0, 0.0, 0.0), BODY)
    assert _bits(batch.moment_nm) == moment.astype(np.float64).tobytes()
    assert np.signbit(batch.moment_nm[0, 0])


@pytest.mark.parametrize(("axes", "reason"), [
    (("+x", "+y", "-z"), "reflection"),
    (("+x", "+x", "+z"), "two times"),
    (("x", "+y", "+z"), "not one of"),
    (("+x", "+y"), "three"),
])
def test_axes_that_are_not_a_signed_rotation_are_refused(axes, reason):
    # Each refusal names the site of the call (review M9 of Task 2), also a second time (the
    # check is cached).
    for _ in range(2):
        with pytest.raises(hs.InvalidDefinition, match=reason) as made:
            hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), axes)
        assert f"made at {__file__}:" in str(made.value)
        assert str(made.value.data["site"]).startswith(f"{__file__}:")
        with pytest.raises(hs.InvalidDefinition, match=reason) as turned:
            hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)).in_axes(axes)
        assert f"turned at {__file__}:" in str(turned.value)
        with pytest.raises(hs.InvalidDefinition, match=reason) as of_force:
            hs.Wrench.of_force((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), axes=axes)
        assert f"made at {__file__}:" in str(of_force.value)


def test_arrays_of_the_wrong_shape_are_refused():
    with pytest.raises(hs.InvalidDefinition, match="shape"):
        hs.Wrench((1.0, 0.0, 0.0), np.zeros((2, 3)), (0.0, 0.0, 0.0), BODY)
    with pytest.raises(hs.InvalidDefinition, match="shape"):
        hs.Wrench((1.0, 0.0), (0.0, 0.0), (0.0, 0.0, 0.0), BODY)
    with pytest.raises(hs.InvalidDefinition, match="shape"):
        hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0), BODY)
    # Review M3 of Task 2: an about_m that does not broadcast to the force.
    with pytest.raises(hs.InvalidDefinition, match="broadcasts"):
        hs.Wrench(np.zeros((4, 3)), np.zeros((4, 3)), np.zeros((5, 3)), BODY)
    with pytest.raises(hs.InvalidDefinition, match="broadcasts"):
        hs.Wrench((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), np.zeros((2, 3)), BODY)
