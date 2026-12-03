"""`hs.Placement`: where an outside file is (design 7.1; stage 3, Task 7).

A point `p` of the file (unit of the file, axes of the file) is at the body point
`turn(axes, unit_m * p) + at_m`, by index and sign. The expected values are written by hand. The
three real cases of the repository give the numbers of the axes map of before (`AxesMap`,
deleted in Task 7), computed here from its formula `R (unit_m * p - unit_m * o)`, with `R` the
rows of the body axes in file axes and `o` the body origin in the file.
"""

import numpy as np
import pytest

import hydrosandbox as hs

AFT_UP_MM = hs.Placement((1.0, 2.0, 3.0), hs.Axes("-x", "+y", "-z"), "mm")
"""A file in mm with x aft, y to starboard, z up, its origin at body (1, 2, 3) m."""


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


def test_the_defaults_are_the_body_axes_in_metres():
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


def test_a_turn_by_the_axes_of_a_craft_file_moves_at_m_only():
    # A craft file with x aft, y to port, z down (a turn of pi about z): at_m (1, 2, 3) in the
    # axes of the craft file is body (-1, -2, 3). The axes of the file do not change.
    turned = AFT_UP_MM.turned(hs.Axes("-x", "-y", "+z"))
    assert turned.at_m == (-1.0, -2.0, 3.0)
    assert turned.axes == AFT_UP_MM.axes and turned.unit == "mm"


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
                     [(948.17, 532.0, -120.0), (850.0, 0.0, 0.0), (0.0, -10.5, 37.25)]),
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
    # the same values: a - b is a + (-b), and 850e-3, 88e-3 are 0.85 and 0.088 in float64
    np.testing.assert_array_equal(found, body)
    np.testing.assert_array_equal(placement.to_file(body), file_m)
    assert placement.unit_m == unit_m
