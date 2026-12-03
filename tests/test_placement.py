"""`hs.Placement`: where an outside file is (design 7.1; stage 3, Task 7 and ruling X11).

A placement is written against the axes of the craft file. A point `p` of the file (unit of the
file, axes of the file) is at the point `turn(axes, unit_m * p) + at_m` of the craft file, by
index and sign. Out of a craft (these tests but the turn) the craft file is in body axes. A craft
in other axes turns the placement (`Placement.turned`): it composes the two turns and turns
`at_m`. The expected values are written by hand. The three real cases of the repository give the
numbers of the axes map of before (`AxesMap`, deleted in Task 7), computed here from its formula
`R (unit_m * p - unit_m * o)`, with `R` the rows of the body axes in file axes and `o` the body
origin in the file; they are compared bit for bit, the sign of a zero included.
"""

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.axes import has_mark

AFT_UP_MM = hs.Placement((1.0, 2.0, 3.0), hs.Axes("-x", "+y", "-z"), "mm")
"""A file in mm with x aft, y to starboard, z up, its origin at body (1, 2, 3) m (a craft file in
body axes)."""


def _bits(values):
    """The bits of float64 values: an equal compare of them sees the sign of a zero."""
    return np.asarray(values, dtype=np.float64).view(np.uint64)


def test_a_placement_gives_the_body_point_by_index_and_sign():
    # (file point in mm, body point in m), worked by hand: body x = 1 - x / 1000,
    # body y = 2 + y / 1000, body z = 3 - z / 1000.
    cases = [((0.0, 0.0, 0.0), (1.0, 2.0, 3.0)),
             ((1000.0, 0.0, 0.0), (0.0, 2.0, 3.0)),
             ((100.0, -200.0, 500.0), (0.9, 1.8, 2.5))]
    for file_mm, body_m in cases:
        found = AFT_UP_MM.to_body(np.array(file_mm) * AFT_UP_MM.unit_m)
        np.testing.assert_allclose(found, body_m, rtol=0, atol=1e-15)
        back = AFT_UP_MM.to_file(np.array(body_m)) / AFT_UP_MM.unit_m
        np.testing.assert_allclose(back, file_mm, rtol=0, atol=1e-12)
    # many points at once, and a body direction in the axes of the file (no move)
    many = AFT_UP_MM.to_body(np.array([c[0] for c in cases]) * 1e-3)
    np.testing.assert_allclose(many, [c[1] for c in cases], rtol=0, atol=1e-15)
    assert AFT_UP_MM.direction_to_file((1.0, 0.0, 0.0)).tolist() == [-1.0, 0.0, 0.0]
    assert AFT_UP_MM.direction_to_file((0.0, 0.0, 1.0)).tolist() == [0.0, 0.0, -1.0]
    # a zero of a turned axis is +0.0, as in the turn of a craft
    assert np.signbit(AFT_UP_MM.direction_to_file((0.0, 1.0, 0.0))).tolist() == [False] * 3


def test_the_defaults_are_the_axes_and_the_origin_of_the_craft_file_in_metres():
    # The default axes are the identity: the file has the axes of the craft file.
    assert hs.Placement() == hs.Placement((0.0, 0.0, 0.0), hs.Axes.BODY, "m")
    assert hs.Placement().to_body([0.25, -0.5, 0.75]).tolist() == [0.25, -0.5, 0.75]
    placement = hs.Placement((0.5, 0.0, -0.25))
    assert placement.axes == hs.Axes.BODY and placement.unit == "m" and placement.unit_m == 1.0
    assert placement.to_body([0.25, 0.5, 0.75]).tolist() == [0.75, 0.5, 0.5]
    # three axis words are made into hs.Axes, with its check
    words = ("+x", "-y", "-z")
    assert hs.Placement((0, 0, 0), words).axes == hs.Axes(*words)  # pyright: ignore[reportArgumentType]


def test_a_placement_that_is_not_a_rotation_is_refused():
    # The one rotation check of the package is the check of hs.Axes.
    with pytest.raises(hs.InvalidDefinition, match="reflection"):
        hs.Placement((0.0, 0.0, 0.0), ("-x", "+y", "+z"))  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="two times"):
        hs.Placement((0.0, 0.0, 0.0), ("+x", "+x", "+z"))  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="not one of"):
        hs.Placement((0.0, 0.0, 0.0), ("x", "+y", "+z"))  # pyright: ignore[reportArgumentType]
    with pytest.raises(hs.InvalidDefinition, match="unit='cm'"):
        hs.Placement((0.0, 0.0, 0.0), hs.Axes.BODY, "cm")
    with pytest.raises(hs.InvalidDefinition, match="at_m"):
        hs.Placement((0.0, float("nan"), 0.0))
    with pytest.raises(hs.InvalidDefinition, match="give hs.Axes"):
        hs.Placement((0.0, 0.0, 0.0), "+x+y+z")  # pyright: ignore[reportArgumentType]


def test_a_turn_by_the_axes_of_a_craft_file_composes_the_axes_and_turns_at_m():
    # A craft file with x aft, y to port, z down (a turn of pi about z). Slot i of the axes of
    # AFT_UP_MM names the axis of the file that is axis i of the CRAFT FILE (placement.py): craft
    # x is file -x, craft y is file +y, craft z is file -z. Slot i of the craft axes names the
    # craft-file axis that is body axis i: body x is craft -x = file +x, body y is craft -y =
    # file -y, body z is craft +z = file -z: axes against the body (+x, -y, -z). at_m (1, 2, 3)
    # in the axes of the craft file is body (-1, -2, 3).
    craft = hs.Axes("-x", "-y", "+z")
    turned = AFT_UP_MM.turned(craft)
    assert turned.axes == hs.Axes("+x", "-y", "-z") and turned.unit == "mm"
    assert turned.at_m == (-1.0, -2.0, 3.0)
    assert has_mark(turned.declared_at) and not has_mark(AFT_UP_MM.declared_at)
    # file (1000, 0, 0) mm: craft file (-1 + 1, 0 + 2, 0 + 3) = (0, 2, 3), body (0, -2, 3)
    assert turned.to_body([1.0, 0.0, 0.0]).tolist() == [0.0, -2.0, 3.0]
    # the identity of a craft file in body axes leaves the placement as it is
    same = AFT_UP_MM.turned(hs.Axes.BODY)
    assert same == AFT_UP_MM and has_mark(same.declared_at)
    # a second turn is refused, with the words of the turn of a craft
    with pytest.raises(hs.InvalidDefinition, match="would turn it a second time") as error:
        turned.turned(craft)
    assert error.value.data["field"] == "axes" and "against the body axes already" in str(error.value)


def test_a_turn_that_is_not_diagonal_composes_in_the_right_order():
    # Review of Task 7: a cycle of the three file axes in a craft file with the axes of the
    # MiniPOC sketch (FILE_AXES of tests/minipoc_reference.py: x forward, y to port, z up). A
    # wrong order of the composition or an inverse reading of the slots gives other axes. Worked
    # by hand: craft x = file y, craft y = file z, craft z = file x; body = (x, -y, -z) of the
    # craft file. All values are exact in float64.
    craft = hs.Axes(forward="+x", starboard="-y", down="-z")
    placement = hs.Placement((1.25, -0.5, 0.25), hs.Axes("+y", "+z", "+x"))
    turned = placement.turned(craft)
    assert tuple(turned.axes) == ("+y", "-z", "-x")
    assert turned.at_m == (1.25, 0.5, -0.25)
    # file (0.5, 0.25, -0.125): craft file (0.25, -0.125, 0.5) + (1.25, -0.5, 0.25)
    # = (1.5, -0.625, 0.75); body (1.5, 0.625, -0.75)
    assert turned.to_body([0.5, 0.25, -0.125]).tolist() == [1.5, 0.625, -0.75]
    # the placement out of a craft (a craft file in body axes) gives the craft-file point
    assert placement.to_body([0.5, 0.25, -0.125]).tolist() == [1.5, -0.625, 0.75]


def test_a_placement_in_another_unit_maps_the_same_points():
    # Restored in the place of the test of `AxesMap.in_unit` (Task 7 deleted the method: `at_m`
    # is in metres for each unit). One file written in metres and in millimetres gives the same
    # body points; `to_file` gives the same metres.
    in_m = hs.Placement((-0.85, 0.0, 0.135), hs.Axes("+x", "-y", "-z"), "m")
    in_mm = hs.Placement((-0.85, 0.0, 0.135), hs.Axes("+x", "-y", "-z"), "mm")
    file_m = np.array([[0.25, 0.5, -0.125], [1.0, -2.0, 0.0]])
    file_mm = file_m * 1000.0
    assert (file_mm * in_mm.unit_m).tolist() == file_m.tolist()  # exact for these points
    np.testing.assert_array_equal(_bits(in_mm.to_body(file_mm * in_mm.unit_m)),
                                  _bits(in_m.to_body(file_m)))
    body_m = np.array([[0.1, 0.2, 0.3]])
    np.testing.assert_array_equal(in_mm.to_file(body_m), in_m.to_file(body_m))
    assert in_mm.unit_m == 1e-3 and in_m.unit_m == 1.0


def _before(rows, origin, unit_m, points):
    """The formula of the axes map of before: `(unit_m p - unit_m o) @ R.T` (body points) and its
    inverse `body @ R + unit_m o` (file points in metres)."""
    rotation = np.array(rows, dtype=float)
    file_m = np.asarray(points, dtype=float) * unit_m
    body = (file_m - np.asarray(origin, dtype=float) * unit_m) @ rotation.T
    return body, body @ rotation + np.asarray(origin, dtype=float) * unit_m


# The three real cases: (placement, rows of R, o in the unit of the file, unit_m, file points)
REAL_CASES = {
    # (a) the MiniPOC STEP file: AxesMap("+x", "-y", "-z", origin (850, 0, 0) mm)
    "minipoc_step": (hs.Placement((-0.85, 0.0, 0.0), hs.Axes("+x", "-y", "-z"), "mm"),
                     ((1, 0, 0), (0, -1, 0), (0, 0, -1)), (850.0, 0.0, 0.0), 1e-3,
                     [(948.17, 532.0, -120.0), (850.0, 0.0, 0.0), (0.0, -10.5, 37.25),
                      # a zero of y with the other terms of its row negative (review M1)
                      (500.0, 0.0, -120.0)]),
    # (b) the MiniPOC STL hull in the Gomboc axes: AxesMap("+x", "-y", "-z",
    # origin (0.85, 0, 0.135) m)
    "minipoc_stl": (hs.Placement((-0.85, 0.0, 0.135), hs.Axes("+x", "-y", "-z"), "m"),
                    ((1, 0, 0), (0, -1, 0), (0, 0, -1)), (0.85, 0.0, 0.135), 1.0,
                    [(1.15, 0.135, 0.0024), (0.85, 0.0, 0.135), (0.0, -0.1, 0.409)]),
    # (c) the kitefoil STEP file: AxesMap("-x", "+y", "-z", origin (0, 88, 0) mm)
    "kitefoil_step": (hs.Placement((0.0, -0.088, 0.0), hs.Axes("-x", "+y", "-z"), "mm"),
                      ((-1, 0, 0), (0, 1, 0), (0, 0, -1)), (0.0, 88.0, 0.0), 1e-3,
                      [(10.0, 98.0, 5.0), (535.0, 88.0, -38.4), (-56.8, -228.9, 0.0)]),
}


@pytest.mark.parametrize("case", list(REAL_CASES))
def test_the_three_real_cases_give_the_numbers_of_the_axes_map_of_before(case):
    placement, rows, origin, unit_m, points = REAL_CASES[case]
    body, file_m = _before(rows, origin, unit_m, points)
    found = placement.to_body(np.asarray(points) * placement.unit_m)
    # the same bits, the sign of each zero included: a - b is a + (-b), and 850e-3, 88e-3 are
    # 0.85 and 0.088 in float64
    np.testing.assert_array_equal(_bits(found), _bits(body))
    np.testing.assert_array_equal(_bits(placement.to_file(body)), _bits(file_m))
    assert not np.signbit(found[found == 0.0]).any()  # each zero is +0.0, as the product gave
    assert placement.unit_m == unit_m
