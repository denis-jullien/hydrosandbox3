"""A craft file in the axes of its CAD model (design 7.1, 6.9; stage 2 of the craft in Python,
Task 8).

`hs.Craft(..., axes=hs.Axes(forward, starboard, down))` says in which axes the numbers of the
craft are written. The craft turns each place, direction, axis and inertia to body axes, by index
and sign, and holds the turned objects.

The numbers of a craft in other axes are written here from the body numbers by a sign change
(`0.0 - v`) and by the order of the axes (`zup`, `turned`, `y_up`, and their matrix forms), with
no call of the turn of the package. A sign change is exact, so the turn of the craft must give
the body numbers back, bit for bit. A zero is a plain 0.0 in the file and in body axes: the turn
(`0.0 - v`) gives +0.0 for a zero.

Three sets of axes: `Z_UP` (x forward, y to port, z up: a common CAD model), `TURNED` (x to
starboard, y forward, z up: a set that changes the order of the axes) and `Y_UP` (x to starboard,
y up, z aft). `Z_UP` and `TURNED` are their own inverse (`R = R^T`); `Y_UP` is not, so a turn by
the inverse map gives other numbers there.
"""

import dataclasses
import inspect
import json
import math
import pickle
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from helpers import BODY_PART
from trim_craft import boat_craft
from trim_craft import solve as trim_solve

import hydrosandbox as hs
from hydrosandbox.definition.craft import frame_tree_of
from hydrosandbox.definition.parts import BodyDirection
from hydrosandbox.definition.reflection import reflect
from hydrosandbox.errors import InvalidDefinition
from tests.baseline import record
from tests.baseline.crafts import (
    HARD_BEND_RAD,
    HARD_SECOND_BEND_RAD,
    HARD_SWEEP_RAD,
    KQ,
    KT,
    NACA0012,
    NACA4412,
)

Z_UP = hs.Axes("+x", "-y", "-z")
"""x forward, y to port, z up."""

TURNED = hs.Axes("+y", "+x", "-z")
"""x to starboard, y forward, z up: body forward is file +y, body starboard is file +x, body
down is file -z. One swap and one minus sign: a rotation."""

Y_UP = hs.Axes("-z", "+x", "-y")
"""x to starboard, y up, z aft: body forward is file -z, body starboard is file +x, body down is
file -y. A signed 3-cycle (two swaps, two minus signs): a rotation that is not its own inverse.
`R` = ((0, 0, -1), (1, 0, 0), (0, -1, 0)): body = (-file z, file x, -file y)."""

AF = hs.Airfoil.naca4("0012")

type Vec = tuple[float, float, float]
type Mat = tuple[Vec, Vec, Vec]


def body_axes(vector: Vec) -> Vec:
    return vector


def zup(vector: Vec) -> Vec:
    """A body vector written in `Z_UP`: y and z change sign."""
    return (vector[0], 0.0 - vector[1], 0.0 - vector[2])


def turned(vector: Vec) -> Vec:
    """A body vector written in `TURNED`: file x is body y, file y is body x, file z is -body z."""
    return (vector[1], vector[0], 0.0 - vector[2])


def y_up(vector: Vec) -> Vec:
    """A body vector written in `Y_UP` (`R^T` of the body vector): file x is body y, file y is
    -body z, file z is -body x."""
    return (vector[1], 0.0 - vector[2], 0.0 - vector[0])


def body_matrix(matrix: Mat) -> Mat:
    return matrix


def _file_matrix(matrix: Mat, order: tuple[int, int, int], sign: tuple[int, int, int]) -> Mat:
    """A body matrix written in a file whose axis a is body axis `order[a]` with the sign
    `sign[a]`: the term (a, c) is the body term of these axes, with the two signs."""
    return tuple(  # type: ignore[return-value]
        tuple(matrix[order[a]][order[c]] if sign[a] * sign[c] > 0
              else 0.0 - matrix[order[a]][order[c]] for c in range(3))
        for a in range(3))


def zup_matrix(matrix: Mat) -> Mat:
    """A body matrix written in `Z_UP`: the term (i, k) changes sign when one of i and k is x."""
    return _file_matrix(matrix, (0, 1, 2), (1, -1, -1))


def turned_matrix(matrix: Mat) -> Mat:
    """A body matrix written in `TURNED`: file axis a is body axis (1, 0, 2)[a], with the sign
    (+, +, -)[a]."""
    return _file_matrix(matrix, (1, 0, 2), (1, 1, -1))


def y_up_matrix(matrix: Mat) -> Mat:
    """A body matrix written in `Y_UP`: file axis a is body axis (1, 2, 0)[a], with the sign
    (+, -, -)[a]."""
    return _file_matrix(matrix, (1, 2, 0), (1, -1, -1))


def _bits(value: object) -> bytes:
    return np.array(value, dtype=np.float64).tobytes()


# The axes


def test_the_three_sets_of_axes_of_these_tests_are_rotations():
    assert Z_UP.forward == "+x" and Z_UP.starboard == "-y" and Z_UP.down == "-z"
    assert TURNED.forward == "+y" and TURNED.starboard == "+x" and TURNED.down == "-z"
    assert Y_UP.forward == "-z" and Y_UP.starboard == "+x" and Y_UP.down == "-y"
    # The hand forms of the vectors are rotations: the body x, y, z of the file x, y, z (the
    # columns of the matrix of each hand form) make a right-handed set.
    for hand in (zup, turned, y_up):
        columns = np.array([hand((1.0, 0.0, 0.0)), hand((0.0, 1.0, 0.0)), hand((0.0, 0.0, 1.0))])
        assert np.linalg.det(columns) == pytest.approx(1.0)
    # Z_UP and TURNED are their own inverse; Y_UP is not: two hand forms do not give the vector.
    vector = (0.3, -0.2, -0.1)
    assert zup(zup(vector)) == vector and turned(turned(vector)) == vector
    assert y_up(y_up(vector)) != vector and y_up(y_up(y_up(vector))) == vector


def test_a_mirror_is_refused_also_past_the_constructor_of_the_axes():
    foil = hs.Foil("foil", sections=(hs.Section((0.0, -0.4, 0.6), 0.1, AF),
                                     hs.Section((0.0, 0.4, 0.6), 0.1, AF)))
    with pytest.raises(InvalidDefinition, match="reflection"):
        hs.Axes("+x", "+y", "-z")
    mirror = tuple.__new__(hs.Axes, ("+x", "+y", "-z"))  # past the check of `hs.Axes`
    with pytest.raises(InvalidDefinition, match=r"craft 'v': axes .* reflection") as caught:
        hs.Craft("v", [foil], body=BODY_PART, axes=mirror)
    assert "test_craft_axes.py" in str(caught.value)
    with pytest.raises(InvalidDefinition, match="axes is tuple, give hs.Axes"):
        hs.Craft("v", [foil], body=BODY_PART, axes=("+x", "-y", "-z"))  # type: ignore[arg-type]
    doc = hs.to_document(hs.Craft("v", [foil], body=BODY_PART))
    doc["axes"] = ["+x", "+y", "-z"]
    with pytest.raises(InvalidDefinition, match="reflection"):
        hs.from_document(doc)


# Each kind of argument is turned (inventory C.3), with numbers written by hand.


def _each_place(axes: hs.Axes) -> hs.Craft:
    """A craft with the file place (0.3, -0.2, -0.1) in each argument that is a place."""
    place = (0.3, -0.2, -0.1)
    joint = hs.Joint("joint", place, (0.0, 0.0, 1.0), limits_rad=(-0.1, 0.1))
    mount = hs.Mount("mount", place, parent=joint)
    return hs.Craft("places", [
        hs.Strut("strut", sections=(hs.Section(place, 0.1, AF),
                                    hs.Section((0.5, 0.5, 0.5), 0.1, AF)), on=mount),
        hs.Pod("pod", nose_m=place, stations=((0.0, 0.0), (0.2, 0.0))),
        hs.Propeller("prop", place, 0.1, limits_revps=(0.0, 50.0), on=joint),
        hs.PointMass("mass", 1.0, place),
        hs.HeightRadar("radar", place),
    ], body=hs.Body(70.0, place, gyradius_m=(1.0, 2.0, 3.0)), axes=axes)


@pytest.mark.parametrize(("axes", "expected", "second"), [
    (Z_UP, (0.3, 0.2, 0.1), (0.5, -0.5, -0.5)),       # y and z change sign
    (TURNED, (-0.2, 0.3, 0.1), (0.5, 0.5, -0.5)),     # forward is file y, starboard file x
    # body = (-file z, file x, -file y); the inverse map gives (-0.2, 0.1, -0.3).
    (Y_UP, (0.1, 0.3, 0.2), (-0.5, 0.5, -0.5)),
], ids=["z_up", "turned", "y_up"])
def test_each_place_is_turned(axes, expected, second):
    craft = _each_place(axes)
    joint = craft.thing("joint", hs.Joint)
    mount = craft.part("strut", hs.Strut).on
    assert isinstance(mount, hs.Mount) and mount.parent is joint
    places = [
        craft.part("strut", hs.Strut).sections[0].le_m,
        craft.part("pod", hs.Pod).nose_m,
        craft.part("prop", hs.Propeller).position_m,
        craft.part("mass", hs.PointMass).position_m,
        craft.part("radar", hs.HeightRadar).position_m,
        joint.at_m,
        mount.at_m,
        craft.body.cg_m,
    ]
    for place in places:
        assert _bits(place) == _bits(expected)
    assert _bits(craft.part("strut", hs.Strut).sections[1].le_m) == _bits(second)
    # The pod stations, the chord, the masses: as written.
    assert craft.part("pod", hs.Pod).stations == ((0.0, 0.0), (0.2, 0.0))
    assert craft.part("strut", hs.Strut).sections[0].chord_m == 0.1
    assert craft.part("mass", hs.PointMass).mass_kg == 1.0 and craft.body.mass_kg == 70.0
    assert craft.axes == axes


@pytest.mark.parametrize(("axes", "expected"), [
    (Z_UP, (0.0, -1.0, 0.0)),
    (TURNED, (1.0, 0.0, 0.0)),
    (Y_UP, (0.0, 0.0, -1.0)),   # file y is up: body -z; the inverse map gives (1, 0, 0)
], ids=["z_up", "turned", "y_up"])
def test_each_given_direction_is_turned(axes, expected):
    joint = hs.Joint("joint", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.1))
    craft = hs.Craft("directions", [
        hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 50.0),
                     axis=(0.0, 1.0, 0.0), on=joint),
        hs.HeightRadar("radar", (0.0, 0.0, 0.0), boresight=(0.0, 1.0, 0.0)),
    ], body=BODY_PART, axes=axes)
    for direction in (craft.thing("joint", hs.Joint).axis, craft.part("prop", hs.Propeller).axis,
                      craft.part("radar", hs.HeightRadar).boresight):
        assert _bits(direction) == _bits(expected)
    assert craft.thing("joint", hs.Joint).limits_rad == (-0.1, 0.1)   # not turned


@pytest.mark.parametrize(("axes", "expected"), [
    # R Q R^T of a turn of 0.6 rad-ish (cos 0.8, sin 0.6) about file z (up): about body z
    # (down) by the opposite angle.
    (Z_UP, ((0.8, 0.6, 0.0), (-0.6, 0.8, 0.0), (0.0, 0.0, 1.0))),
    (TURNED, ((0.8, 0.6, 0.0), (-0.6, 0.8, 0.0), (0.0, 0.0, 1.0))),
    # Y_UP: file z is body aft (-x), so the turn is about body x by the opposite angle. The
    # inverse map gives ((0.8, 0, -0.6), (0, 1, 0), (0.6, 0, 0.8)).
    (Y_UP, ((1.0, 0.0, 0.0), (0.0, 0.8, 0.6), (0.0, -0.6, 0.8))),
], ids=["z_up", "turned", "y_up"])
def test_the_rotation_of_a_mount_is_turned_on_its_rows_and_its_columns(axes, expected):
    mount = hs.Mount("fuselage", (0.0, 0.0, 0.0),
                     ((0.8, -0.6, 0.0), (0.6, 0.8, 0.0), (0.0, 0.0, 1.0)))
    pod = hs.Pod("pod", nose_m=(0.1, 0.0, 0.0), stations=((0.0, 0.0), (0.2, 0.0)), on=mount)
    craft = hs.Craft("mounted", [pod], body=BODY_PART, axes=axes)
    rotation = craft.part("pod", hs.Pod).on.rotation  # type: ignore[union-attr]
    assert _bits(rotation) == _bits(expected)
    assert np.allclose(np.array(rotation) @ np.array(rotation).T, np.eye(3))


@pytest.mark.parametrize(("axes", "expected"), [
    (Z_UP, ((20.0, -0.5, 1.2), (-0.5, 35.0, 0.3), (1.2, 0.3, 35.0))),
    (TURNED, ((35.0, 0.5, -0.3), (0.5, 20.0, 1.2), (-0.3, 1.2, 35.0))),
    # Y_UP: the term (i, k) is s_i s_k I[j_i][j_k], j = (2, 0, 1), s = (-, +, -). The inverse map
    # gives ((35, -0.3, -1.2), (-0.3, 35, 0.5), (-1.2, 0.5, 20)).
    (Y_UP, ((35.0, 1.2, 0.3), (1.2, 20.0, -0.5), (0.3, -0.5, 35.0))),
], ids=["z_up", "turned", "y_up"])
def test_an_inertia_with_terms_off_the_diagonal_is_turned(axes, expected):
    body = hs.Body(70.0, (0.0, 0.0, 0.0),
                   inertia_cg_kgm2=((20.0, 0.5, -1.2), (0.5, 35.0, 0.3), (-1.2, 0.3, 35.0)))
    craft = hs.Craft("heavy", [hs.PointMass("mass", 1.0, (0.0, 0.0, 0.0))], body=body, axes=axes)
    assert _bits(craft.body.inertia_cg_kgm2) == _bits(expected)


@pytest.mark.parametrize(("axes", "order", "permuted"), [
    (Z_UP, (0, 1, 2), (1.0, 2.0, 3.0)),     # a radius has no sign
    (TURNED, (1, 0, 2), (2.0, 1.0, 3.0)),   # body x is file y, body y is file x
    (Y_UP, (2, 0, 1), (3.0, 1.0, 2.0)),     # body x, y, z are file z, x, y; inverse (2, 3, 1)
], ids=["z_up", "turned", "y_up"])
def test_the_radii_of_gyration_follow_the_order_of_the_body_axes(axes, order, permuted):
    # The body keeps its inertia, not its radii. The turn of the diagonal inertia (`R I R^T`,
    # `0.0 - v`) is the inertia of the body from the radii in the order of the body axes, bit
    # for bit: the same products on the diagonal, +0.0 off the diagonal.
    assert tuple((1.0, 2.0, 3.0)[j] for j in order) == permuted
    part = [hs.PointMass("mass", 1.0, (0.0, 0.0, 0.0))]
    for radii in ((1.0, 2.0, 3.0), (0.37, 0.81, 1.13)):
        body = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=radii)
        craft = hs.Craft("heavy", part, body=body, axes=axes)
        want = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(radii[order[0]], radii[order[1]],
                                                          radii[order[2]]))
        assert _bits(craft.body.inertia_cg_kgm2) == _bits(want.inertia_cg_kgm2)
        assert craft.body == want
        assert craft.body.declared_at == f"{body.declared_at}, turned to body axes"  # (I3)


def test_a_default_direction_is_a_body_direction_and_a_given_one_is_turned():
    def craft(axes, **given):
        return hs.Craft("defaults", [
            hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 50.0),
                         **({"axis": given["axis"]} if "axis" in given else {})),
            hs.HeightRadar("radar", (0.0, 0.0, 0.0),
                           **({"boresight": given["boresight"]} if "boresight" in given else {})),
        ], body=BODY_PART, axes=axes)

    # No axis: forward in each file. The given (1, 0, 0) of TURNED is file x: body starboard.
    assert _bits(craft(TURNED).part("prop", hs.Propeller).axis) == _bits((1.0, 0.0, 0.0))
    assert _bits(craft(TURNED, axis=(1.0, 0.0, 0.0)).part("prop", hs.Propeller).axis) == _bits(
        (0.0, 1.0, 0.0))
    # No boresight: down in each file. The given (0, 0, 1) of Z_UP is up.
    assert _bits(craft(Z_UP).part("radar", hs.HeightRadar).boresight) == _bits((0.0, 0.0, 1.0))
    assert _bits(craft(Z_UP, boresight=(0.0, 0.0, 1.0)).part(
        "radar", hs.HeightRadar).boresight) == _bits((0.0, 0.0, -1.0))
    # A default copied from another part is the same default: it is not turned (M9).
    copied = hs.Propeller("copied", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 50.0),
                          axis=craft(TURNED).part("prop", hs.Propeller).axis)
    assert _bits(hs.Craft("c", [copied], body=BODY_PART, axes=TURNED).part(
        "copied", hs.Propeller).axis) == _bits((1.0, 0.0, 0.0))
    # A default has the document and the identity of before: the plain tuple.
    prop = hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 50.0))
    given = hs.Propeller("prop", (0.0, 0.0, 0.0), 0.1, limits_revps=(0.0, 50.0),
                         axis=(1.0, 0.0, 0.0))
    assert prop == given and hs.compare(prop, given) == []
    assert hs.to_document(prop)["axis"] == [1.0, 0.0, 0.0]
    assert hs.identity(hs.to_document(prop)) == hs.identity(hs.to_document(given))
    # `dataclasses.replace` keeps a default a default.
    moved = dataclasses.replace(prop, position_m=(1.0, 0.0, 0.0))
    assert _bits(hs.Craft("d", [moved], body=BODY_PART, axes=TURNED).part(
        "prop", hs.Propeller).axis) == _bits((1.0, 0.0, 0.0))


def test_a_segment_along_body_x_is_refused_after_the_turn():
    # A strut written along file y: body y in the body axes, body x in TURNED.
    sections = (hs.Section((0.0, 0.0, 0.3), 0.1, AF), hs.Section((0.0, 0.4, 0.3), 0.1, AF))
    good = hs.Craft("good", [hs.Strut("strut", sections=sections)], body=BODY_PART)
    assert set(hs.export.points(good)) >= {"strut.first.le", "strut.last.te"}
    # The craft is made; the first ask of the station rule refuses it, with the error of today.
    # The error names the line of the person (the strut as the file writes it).
    strut_line = inspect.currentframe().f_lineno + 1  # type: ignore[union-attr]
    strut = hs.Strut("strut", sections=sections)
    craft = hs.Craft("bad", [strut], body=BODY_PART, axes=TURNED)
    with pytest.raises(InvalidDefinition, match="sections 0 and 1: the segment between them is "
                                                "along x .* goes across the body x axis") as caught:
        hs.export.points(craft)
    assert strut.declared_at.endswith(f"test_craft_axes.py:{strut_line}")
    assert strut.declared_at in str(caught.value)
    # Written along file x it goes across body x in TURNED: along body y.
    across = (hs.Section((0.0, 0.0, 0.3), 0.1, AF), hs.Section((0.4, 0.0, 0.3), 0.1, AF))
    craft = hs.Craft("ok", [hs.Strut("strut", sections=across)], body=BODY_PART, axes=TURNED)
    assert _bits(hs.export.points(craft)["strut.last.le"]) == _bits((0.0, 0.4, -0.3))


def test_the_body_axes_give_the_objects_back_and_other_axes_give_turned_objects():
    joint = hs.Joint("joint", (-0.8, 0.0, 0.0), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.1))
    foil = hs.Foil("foil", sections=(hs.Section((-0.8, -0.2, 0.5), 0.1, AF),
                                     hs.Section((-0.8, 0.2, 0.5), 0.1, AF)), on=joint)
    strut = hs.Strut("strut", sections=(hs.Section((-0.8, 0.0, 0.0), 0.1, AF),
                                        hs.Section((-0.8, 0.0, 0.5), 0.1, AF)), on=joint,
                     ends_on={"last": foil})
    actuator = hs.FirstOrder("joint", joint, 0.05)
    same = hs.Craft("same", [foil, strut], body=BODY_PART, actuators=[actuator])
    assert same.parts[0] is foil and same.parts[1] is strut and same.body is BODY_PART
    assert same.actuators[0] is actuator and same.thing("joint") is joint
    craft = hs.Craft("cad", [foil, strut], body=BODY_PART, axes=Z_UP, actuators=[actuator])
    # One turned joint for the two parts, the actuator and the thing; the end on the turned foil.
    turned_joint = craft.thing("joint", hs.Joint)
    assert turned_joint != joint and _bits(turned_joint.at_m) == _bits((-0.8, 0.0, 0.0))
    assert craft.part("foil").on is turned_joint and craft.part("strut").on is turned_joint
    assert craft.actuators[0].drives == (turned_joint,) and craft.actuators[0].name == "joint"
    assert craft.actuators[0].declared_at == actuator.declared_at
    assert craft.part("strut", hs.Strut).ends_on == {"last": craft.part("foil")}
    # The turned objects carry the mark of the turn after the site of the person (review I3).
    assert craft.part("foil").declared_at == f"{foil.declared_at}, turned to body axes"
    assert turned_joint.declared_at == f"{joint.declared_at}, turned to body axes"
    assert craft.controls() == same.controls() and craft.signals() == same.signals()


def test_the_turn_of_the_axes_keeps_the_end_gap():
    # Rule 3 of the POC craft design (6.3): a length does not turn.
    foil = hs.Foil("foil", sections=(hs.Section((-0.8, -0.2, -0.5), 0.1, AF),
                                     hs.Section((-0.8, 0.2, -0.5), 0.1, AF)))
    strut = hs.Strut("strut", sections=(hs.Section((-0.8, 0.0, 0.0), 0.1, AF),
                                        hs.Section((-0.8, 0.0, -0.4), 0.1, AF)),
                     ends_on={"last": foil}, end_gap_m={"last": 0.12})
    craft = hs.Craft("cad", [foil, strut], body=BODY_PART, axes=Z_UP)
    turned = craft.part("strut", hs.Strut)
    assert turned is not strut and turned.end_gap_m == (("last", 0.12),)
    assert turned.ends_on == {"last": craft.part("foil")}
    assert _bits(turned.sections[1].le_m) == _bits((-0.8, 0.0, 0.4))


# THE MAIN TEST: the baseline craft `hard_part` written in Z_UP gives the baseline of today.


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / np.linalg.norm(vector)


def _toward(direction: np.ndarray, toward: np.ndarray, angle_rad: float) -> np.ndarray:
    """`direction` turned by `angle_rad` in the plane of `direction` and `toward`
    (`tests.baseline.crafts._turned`)."""
    normal = _unit(toward - np.dot(toward, direction) * direction)
    return math.cos(angle_rad) * direction + math.sin(angle_rad) * normal


def hard_part_in_z_up() -> tuple[hs.Craft, hs.Solve]:
    """`tests.baseline.crafts.hard_part` written in Z_UP (x forward, y to port, z up): each
    vector of its geometry with y and z of the other sign, as a person writes it from a CAD model
    in these axes. The geometry is made with the operations of `hard_part` on these vectors: a
    sign change goes through each of them exactly. Each zero is a plain 0.0, as a person writes
    it: the turn (`0.0 - v`) gives the +0.0 of the body axes."""
    root = np.array([0.0, 0.0, -0.5])
    inboard = np.array([math.sin(HARD_SWEEP_RAD), -math.cos(HARD_SWEEP_RAD), 0.0])
    outboard = _toward(inboard, np.array([-0.5, 0.0, -1.0]), HARD_BEND_RAD)
    tip = _toward(outboard, np.array([0.0, -1.0, 0.0]), HARD_SECOND_BEND_RAD)
    edges = (root - 0.4 * inboard, root - 0.2 * inboard, root, root + 0.2 * outboard,
             root + 0.2 * outboard + 0.2 * tip)
    chords = (0.10, 0.12, 0.14, 0.11, 0.08)
    twists = (0.01, 0.03, 0.05, 0.02, -0.01)
    airfoils = (NACA4412, NACA4412, NACA4412, NACA0012, NACA0012)
    wing = hs.Foil("wing", sections=tuple(
        hs.Section((float(e[0]), float(e[1]), float(e[2])), chord, airfoil, twist_rad=twist)
        for e, chord, twist, airfoil in zip(edges, chords, twists, airfoils, strict=True)))
    foot = edges[1]
    mast = hs.Strut("mast", sections=(
        hs.Section((float(foot[0]) + 0.02, float(foot[1]), 0.0), chords[1], NACA0012),
        hs.Section((float(foot[0]), float(foot[1]), float(foot[2])), chords[1], NACA0012)),
        ends_on={"last": wing})
    body = hs.Body(BODY_PART.mass_kg, zup(BODY_PART.cg_m),
                   inertia_cg_kgm2=zup_matrix(BODY_PART.inertia_cg_kgm2))
    craft = hs.Craft("hard_part", [wing, mast], body=body, axes=Z_UP)
    # "none": as `hard_part` of the baseline (`crafts.NO_HEIGHT`).
    return craft, record.adapter.plan_for(craft, dt_s=0.005, reference_speed_ms=6.0,
                                          speed_range_ms=(4.0, 10.0)).with_(free_surface="none")


def _stored(values: dict[str, record.Value]) -> dict[str, object]:
    return {key: record.stored(value) for key, value in values.items()}


def _differences(found: dict[str, object], want: dict[str, object]) -> list[str]:
    keys = set(found) | set(want)
    return sorted(key for key in keys if key not in found or key not in want
                  or (type(found[key]), found[key]) != (type(want[key]), want[key]))


ONLY_THE_FILE = ["describe/vessel/id", "ids/vessel"]
"""The keys of the recorder that read the axes of the file: the id of the whole craft (in
`ids/` and in the description). Each other key is the same, bit for bit."""


@pytest.mark.record_blas_threads  # it compares bits with the stored baseline
def test_hard_part_written_in_z_up_gives_the_baseline_of_hard_part(monkeypatch):
    # The recorder of the baseline makes each key of `hard_part` (the shape, the station rule,
    # the lofts, the lattices, the junction, the named points, the layout, the captive solves
    # with and with no section tables, the ids of the layers) from the craft written in Z_UP.
    monkeypatch.setattr(record, "crafts", lambda: {"hard_part": hard_part_in_z_up})
    found = _stored(record.arrays("hard_part"))
    baseline = json.loads(record.JSON_PATH.read_text())["hard_part"]
    want = {key: value for key, value in baseline.items()
            if not record.update.under(key, record.SLOW_PREFIXES)}
    assert _differences(found, want) == ONLY_THE_FILE
    for key in ("mesh/lattice/wing/nodes", "mesh/loft/wing/points", "ids/shape", "ids/mechanism",
                "ids/mass"):
        assert found[key] == want[key]
    assert any(key.startswith("points/") for key in found)
    assert any(key.startswith("captive/tables/") for key in found)


# A craft with a mechanism: the same boat in the body axes, in Z_UP and in TURNED.


ROTATION: Mat = ((0.8, -0.6, 0.0), (0.6, 0.8, 0.0), (0.0, 0.0, 1.0))
"""The rotation of the mount `fuselage` in body axes (about body z)."""

INERTIA: Mat = ((20.0, 0.5, -1.2), (0.5, 35.0, 0.3), (-1.2, 0.3, 35.0))
"""The inertia of the body in body axes, with terms off the diagonal."""


def jointed(name: str, axes: hs.Axes = hs.Axes.BODY, v: Callable[[Vec], Vec] = body_axes,
            m: Callable[[Mat], Mat] = body_matrix) -> tuple[hs.Craft, hs.Solve]:
    """A craft with each kind of turned argument, written in `axes` (`v` writes a body vector in
    them, `m` a body matrix): the joint `rake` under the joint `yaw`, 0.05 m below it; the
    turned mount `fuselage` with the joint `tilt` under it, which carries a propeller with a given
    axis; a pod on the mount; a foil with two flaps and a mast whose foot stands on it; an
    elevator and a point mass on `rake`; a radar with a given boresight and one with none; a body
    with an inertia with terms off the diagonal."""
    yaw = hs.Joint("yaw", v((-0.8, 0.0, 0.0)), v((0.0, 0.0, 1.0)), limits_rad=(-0.3, 0.3))
    rake = hs.Joint("rake", v((-0.8, 0.0, 0.05)), v((0.0, 1.0, 0.0)), limits_rad=(-0.2, 0.2),
                    parent=yaw)
    fuselage = hs.Mount("fuselage", v((0.1, 0.0, 0.7)), m(ROTATION))
    tilt = hs.Joint("tilt", v((-0.3, 0.05, 0.7)), v((0.0, 1.0, 0.0)), limits_rad=(-0.5, 0.5),
                    parent=fuselage)
    flap_port = hs.Flap("flap_port", 0.75, limits_rad=(-0.3, 0.3), eta=(0.0, 0.5))
    flap_stbd = hs.Flap("flap_stbd", 0.75, limits_rad=(-0.3, 0.3), eta=(0.5, 1.0))
    front = hs.Foil("front", sections=(
        hs.Section(v((0.0, -0.4, 0.6)), 0.12, NACA4412, twist_rad=0.02),
        hs.Section(v((0.02, 0.0, 0.62)), 0.14, NACA4412, twist_rad=0.03),
        hs.Section(v((0.0, 0.4, 0.6)), 0.12, NACA4412, twist_rad=0.02)),
        flaps=(flap_port, flap_stbd))
    mast = hs.Strut("mast", sections=(hs.Section(v((0.04, 0.0, 0.0)), 0.14, NACA0012),
                                      hs.Section(v((0.02, 0.0, 0.62)), 0.14, NACA0012)),
                    ends_on={"last": front})
    elevator = hs.Foil("elevator", sections=(
        hs.Section(v((-0.8, -0.25, 0.6)), 0.08, NACA4412, twist_rad=0.01),
        hs.Section(v((-0.8, 0.25, 0.6)), 0.08, NACA4412, twist_rad=0.01)), on=rake)
    pod = hs.Pod("pod", nose_m=v((0.3, 0.0, 0.75)),
                 stations=((0.0, 0.0), (0.04, 0.025), (0.25, 0.025), (0.32, 0.0)), on=fuselage)
    prop = hs.Propeller("prop", v((-0.35, 0.05, 0.75)), 0.1, limits_revps=(0.0, 100.0),
                        axis=v((0.8, 0.0, -0.6)), on=tilt,
                        open_water=hs.OpenWater(kt=KT, kq=KQ, j_range=(0.2, 1.6)))
    battery = hs.PointMass("battery", 4.0, v((-0.85, 0.0, 0.3)), on=rake)
    radar = hs.HeightRadar("radar", v((0.5, 0.0, -0.3)), v((0.1, 0.0, 1.0)), on=fuselage)
    down = hs.HeightRadar("radar_down", v((0.4, 0.1, -0.3)))
    body = hs.Body(70.0, v((-0.1, 0.0, 0.2)), inertia_cg_kgm2=m(INERTIA))
    actuators = [hs.FirstOrder(thing.name, thing, 0.05)
                 for thing in (flap_port, flap_stbd, yaw, rake, tilt)]
    actuators.append(hs.FirstOrder("prop", prop, 0.1))
    craft = hs.Craft(name, [front, mast, elevator, pod, prop, battery, radar, down], body=body,
                     axes=axes, actuators=actuators)
    # "none": a check of the axes of the file in unbounded water (free-surface design D1).
    return craft, record.adapter.plan_for(craft, dt_s=0.005, reference_speed_ms=6.0,
                                          speed_range_ms=(4.0, 10.0)).with_(free_surface="none")


JOINTED = {
    "jointed": lambda: jointed("jointed"),
    "jointed_z_up": lambda: jointed("jointed", Z_UP, zup, zup_matrix),
    "jointed_turned": lambda: jointed("jointed", TURNED, turned, turned_matrix),
    "jointed_y_up": lambda: jointed("jointed", Y_UP, y_up, y_up_matrix),
}

MOVED = {"flap_port": 0.1, "flap_stbd": -0.07, "yaw": 0.05, "rake": 0.08, "tilt": 0.2}


@pytest.fixture
def jointed_recorder(monkeypatch):
    """The recorder of the baseline with the three crafts of `JOINTED`, each with the captive
    solve at `MOVED`, the static loads at rest and at `MOVED` (roll 0.02, pitch 0.05) and the
    propeller loads at 60 rev/s with `tilt` at 0.3 rad."""
    monkeypatch.setattr(record, "crafts", lambda: JOINTED)
    for name in JOINTED:
        monkeypatch.setitem(record.MOVED, name, MOVED)
        monkeypatch.setitem(record.STATICS, name, {"rest": ({}, 0.0, 0.0),
                                                   "moved": (MOVED, 0.02, 0.05)})
        monkeypatch.setitem(record.PROPELLED, name, ({"tilt": 0.3}, {"motor": 60.0}))
    return record


@pytest.mark.parametrize("name", ["jointed_z_up", "jointed_turned", "jointed_y_up"])
def test_a_jointed_craft_in_other_axes_gives_the_numbers_of_the_body_axes(jointed_recorder,
                                                                          name):
    found = _stored(jointed_recorder.arrays(name))
    want = _stored(jointed_recorder.arrays("jointed"))
    assert _differences(found, want) == ONLY_THE_FILE
    # The record has the keys of each turned argument.
    for key in ("sim/statics/moved/mass_matrix", "sim/statics/moved/weight",
                "captive/moved/wrench/elevator", "sim/propulsion/prop/", "appendages/pods/0/",
                "appendages/junctions/0/", "points/elevator.last.le"):
        assert any(k.startswith(key) for k in found), key


@pytest.mark.parametrize(("make", "hand"), [
    (JOINTED["jointed_z_up"], zup), (JOINTED["jointed_turned"], turned),
    (JOINTED["jointed_y_up"], y_up)])
def test_the_frame_tree_of_a_craft_in_other_axes_is_that_of_the_body_axes(make, hand):
    craft, _ = make()
    body_craft, _ = jointed("jointed")
    tree, want = frame_tree_of(craft), frame_tree_of(body_craft)
    assert tree.frames() == want.frames()
    angles = {craft.thing(name).angle: value  # type: ignore[union-attr]
              for name, value in MOVED.items() if name in ("yaw", "rake", "tilt")}
    assert len(want.frames()) == 5  # the body, yaw, rake, fuselage, tilt
    for frame in want.frames():
        joint, other = tree.joint(frame), want.joint(frame)
        assert (joint is None) == (other is None)
        if joint is None or other is None:
            continue  # the body
        assert _bits(joint.at_m) == _bits(other.at_m)
        assert _bits(joint.rotation) == _bits(other.rotation)
        assert (joint.axis is None) == (other.axis is None)
        if joint.axis is not None:
            assert _bits(joint.axis) == _bits(other.axis)
        for given in (None, angles):
            pose, other_pose = tree.motion(frame, given), want.motion(frame, given)
            assert _bits(pose.rotation) == _bits(other_pose.rotation)
            assert _bits(pose.position_m) == _bits(other_pose.position_m)
    # The joint of the craft is in body axes; the joint as the file writes it is not.
    tilt = craft.thing("tilt", hs.Joint)
    assert tilt == body_craft.thing("tilt", hs.Joint) and hand(tilt.at_m) != tilt.at_m


# The document, the mesh, the result


def test_the_document_of_a_craft_in_other_axes_holds_the_turned_parts_and_the_file_axes(
        tmp_path):
    craft, solve = JOINTED["jointed_z_up"]()
    twin, _ = jointed("jointed")
    doc = hs.to_document(craft)
    assert doc["axes"] == ["+x", "-y", "-z"]
    # The parts and the body of the document are in body axes: the document of the boat in the
    # body axes, but for the axes and the mark of the turn after each site that the turn made
    # (review I3).
    text = json.dumps(doc)
    turned_records = [item for item in _records(doc) if item["type"] in (
        "Foil", "Strut", "Pod", "Propeller", "PointMass", "HeightRadar", "Section", "Joint",
        "Mount", "Body")]
    assert len(turned_records) == 24                # 8 parts, 7 sections, 8 frames, the body
    assert all(r["declared_at"].endswith(", turned to body axes") for r in turned_records)
    assert text.count(", turned to body axes") == 24
    plain = json.loads(text.replace(", turned to body axes", ""))
    assert {**plain, "axes": ["+x", "+y", "+z"]} == hs.to_document(twin)
    # A round trip through JSON gives the same craft: the same ids, the same parts, the axes of
    # the file, no second turn.
    again = hs.from_document(json.loads(json.dumps(doc)))
    assert again.axes == Z_UP and isinstance(again.axes, hs.Axes)
    assert again.ids == craft.ids and again.parts == craft.parts and again.body == craft.body
    assert hs.to_document(again) == doc                          # the mark is written one time
    assert again.mechanism == craft.mechanism and again.actuators == craft.actuators
    # A pickle and a copy keep the turned parts and the axes, with no second turn.
    copied = pickle.loads(pickle.dumps(craft))
    assert copied.ids == craft.ids and copied.axes == Z_UP and copied.parts == craft.parts
    # A saved project loads to the same craft.
    hs.Project(craft, solve).save(tmp_path / "project")
    loaded = hs.Project.load(tmp_path / "project").craft
    assert loaded.ids == craft.ids and loaded.axes == Z_UP and loaded.parts == craft.parts
    # One boat in two axes: one id for each layer, two whole ids.
    assert craft.ids._replace(whole="") == twin.ids._replace(whole="")
    assert craft.ids.whole != twin.ids.whole
    assert hs.compare(twin, craft) == ["axes[1]: \"+y\" -> \"-y\"", "axes[2]: \"+z\" -> \"-z\""]


def _records(doc: object) -> list[dict[str, Any]]:
    """Each record (a dict with a `type`) of the document `doc`, at each depth."""
    found: list[dict[str, Any]] = []
    if isinstance(doc, dict):
        if "type" in doc:
            found.append(doc)
        for value in doc.values():
            found += _records(value)
    elif isinstance(doc, list):
        for value in doc:
            found += _records(value)
    return found


def zup_wrench(vector: Vec) -> Vec:
    """A body vector in `Z_UP` by the rule of `hs.Wrench.in_axes`: unary minus (a zero can
    become -0.0)."""
    return (vector[0], -vector[1], -vector[2])


def test_a_mesh_of_the_boat_in_body_axes_is_good_for_the_boat_in_other_axes():
    craft, solve = JOINTED["jointed_z_up"]()
    twin, _ = jointed("jointed")
    reference = solve.with_(engine="reference")
    mesh = hs.mesh_unchecked(twin, reference)
    assert mesh.shape_id == craft.ids.shape
    sim = hs.build(craft, mesh, reference)
    out = sim.captive(hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.1}))
    want = hs.build(twin, mesh, reference).captive(
        hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.1}))
    assert _bits(out.total_wrench_body) == _bits(want.total_wrench_body)
    # A wrench in the axes of the file: y and z of the other sign, the force, the moment and the
    # point, bit for bit.
    front = craft.part("front", hs.Foil)
    for wrench in (out.wrench(), out.wrench(front, about="cg")):
        filed = wrench.in_axes(craft.axes)
        assert filed.axes == Z_UP
        assert _bits(filed.force_n) == _bits(zup_wrench(tuple(wrench.force_n)))
        assert _bits(filed.moment_nm) == _bits(zup_wrench(tuple(wrench.moment_nm)))
        assert _bits(filed.about_m) == _bits(zup_wrench(tuple(wrench.about_m)))
    # The mesh takes the part of the craft (in body axes) and the part of the body-axes twin
    # (the same shape), not the part as the file writes it: a mesh does not know the axes.
    assert mesh.of(front) is mesh.of(twin.part("front", hs.Foil))
    assert mesh.loft_of(craft.part("pod", hs.Pod)) is mesh.lofts["pod"]
    _, mine = written(twin, Z_UP, zup, zup_matrix)
    with pytest.raises(hs.UnknownKeys, match=r"mesh: of: the given part 'front' is not the part "
                                             r"'front' .* give craft.part\('front'\)"):
        mesh.of(mine["front"])
    with pytest.raises(hs.UnknownKeys, match=r"loft_of: .* give craft.part\('pod'\)"):
        mesh.loft_of(mine["pod"])


# The objects of the file (ruling (a)): `Craft.own` and the readers that hold the craft.


def written(craft: hs.Craft, axes: hs.Axes, v: Callable[[Vec], Vec],
            m: Callable[[Mat], Mat]) -> tuple[hs.Craft, dict[str, Any]]:
    """The craft `craft` (in body axes) as a person writes it in `axes` (`v` writes a body
    vector in them, `m` a body matrix): new objects with each place, given direction, mount
    rotation and inertia written by the hand forms, the same chains of `on` and `parent`, the
    same `ends_on` and the same actuators. Gives the craft in `axes` and the objects of the file
    by name (the parts and the joints and mounts)."""
    done: dict[int, Any] = {}

    def frame(item):
        if item is None:
            return None
        if id(item) not in done:
            parent = frame(item.parent)
            if isinstance(item, hs.Joint):
                done[id(item)] = dataclasses.replace(item, at_m=v(item.at_m), axis=v(item.axis),
                                                     parent=parent)
            else:
                rotation = None if item.rotation is None else m(item.rotation)
                done[id(item)] = dataclasses.replace(item, at_m=v(item.at_m), rotation=rotation,
                                                     parent=parent)
        return done[id(item)]

    def given(direction):
        return direction if isinstance(direction, BodyDirection) else v(direction)

    def part(item):
        if id(item) not in done:
            on = frame(item.on)
            if isinstance(item, hs.Foil | hs.Strut):
                ends = None if item.ends_on is None else {
                    end: part(other) for end, other in item.ends_on.items()}
                sections = tuple(dataclasses.replace(s, le_m=v(s.le_m)) for s in item.sections)
                made = dataclasses.replace(item, sections=sections, on=on, ends_on=ends)
            elif isinstance(item, hs.Pod):
                made = dataclasses.replace(item, nose_m=v(item.nose_m), on=on)
            elif isinstance(item, hs.Propeller):
                made = dataclasses.replace(item, position_m=v(item.position_m),
                                           axis=given(item.axis), on=on)
            elif isinstance(item, hs.HeightRadar):
                made = dataclasses.replace(item, position_m=v(item.position_m),
                                           boresight=given(item.boresight), on=on)
            else:
                made = dataclasses.replace(item, position_m=v(item.position_m), on=on)
            done[id(item)] = made
        return done[id(item)]

    def thing(item):
        if isinstance(item, hs.Joint):
            return frame(item)
        return part(item) if isinstance(item, hs.Propeller) else item

    parts: list[Any] = [part(item) for item in craft.parts]
    actuators = [dataclasses.replace(act, drives=tuple(thing(t) for t in act.drives))
                 for act in craft.actuators]
    body = hs.Body(craft.body.mass_kg, v(craft.body.cg_m),
                   inertia_cg_kgm2=m(craft.body.inertia_cg_kgm2))
    made = hs.Craft(craft.name, parts, body=body, axes=axes, actuators=actuators)
    return made, {item.name: item for item in done.values()}


FILE_AXES = pytest.mark.parametrize(("axes", "v", "m"), [
    (Z_UP, zup, zup_matrix), (Y_UP, y_up, y_up_matrix)], ids=["z_up", "y_up"])


@FILE_AXES
def test_own_gives_the_object_of_the_craft_for_the_object_of_the_file(axes, v, m):
    twin, _ = jointed("jointed")
    craft, mine = written(twin, axes, v, m)
    assert craft.parts == twin.parts and craft.body == twin.body  # the same boat
    for name in ("front", "mast", "elevator", "pod", "prop", "battery", "radar", "radar_down"):
        held = craft.part(name)
        assert mine[name] != held                      # the file writes other numbers
        assert craft.own(mine[name]) is held           # the object of the file
        assert craft.own(held) is held                 # the object of the craft
        assert craft.own(dataclasses.replace(held)) is held   # an equal object
    for name in ("yaw", "rake", "tilt"):
        assert craft.own(mine[name]) is craft.thing(name)
    flap = craft.thing("flap_port", hs.Flap)
    assert craft.own(flap) is flap
    # Same name, other definition: refused. A body-axes craft does not turn the object.
    moved = dataclasses.replace(mine["battery"], position_m=v((-0.85, 0.0, 0.31)))
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        craft.own(moved)
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        twin.own(mine["battery"])
    with pytest.raises(hs.UnknownKeys, match="has no part"):
        craft.own(dataclasses.replace(mine["battery"], name="ballast"))
    with pytest.raises(hs.UnknownKeys, match="own takes a part or a thing"):
        craft.own(mine["fuselage"])  # a mount


@FILE_AXES
def test_a_captive_result_takes_the_object_of_the_file(axes, v, m):
    twin, solve = jointed("jointed")
    craft, mine = written(twin, axes, v, m)
    reference = solve.with_(engine="reference")
    out = hs.build(craft, hs.mesh_unchecked(craft, reference), reference).captive(
        hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.1}))
    for name in ("front", "mast", "elevator", "pod"):
        held: Any = craft.part(name)
        assert out.loads.of(mine[name]) is out.loads.of(held)
        for about in ("origin", "cg"):
            assert _bits(out.wrench(mine[name], about=about).as_array()) == _bits(
                out.wrench(held, about=about).as_array())
    other = dataclasses.replace(mine["front"], sections=tuple(
        dataclasses.replace(s, chord_m=s.chord_m + 0.01) for s in mine["front"].sections))
    with pytest.raises(hs.UnknownKeys, match="result: loads.of: .*same name, other definition"):
        out.loads.of(other)
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        out.wrench(other)
    # A pickle has no craft (the `Result` docstring): the object of the craft and an equal object
    # still find the loads, the object of the file does not.
    back = pickle.loads(pickle.dumps(out))
    for name in ("front", "pod"):
        held = craft.part(name)
        assert _bits(back.loads.of(held).wrench_body) == _bits(out.loads.of(held).wrench_body)
        with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
            back.loads.of(mine[name])


@pytest.mark.gpu
@FILE_AXES
def test_a_step_and_a_trim_take_the_object_of_the_file(axes, v, m):
    craft, mine = written(hs.reference_boat(), axes, v, m)
    setup = boat_craft(craft)
    sim = setup.sim
    trim = trim_solve(setup).trim
    out = sim.advance(sim.state(trim), sim.command(trim), outside=sim.thrust_of(trim))
    for name in ("front_foil", "front_strut", "elevator", "rudder"):
        part: Any = craft.part(name)
        assert trim.buoyancy_of(mine[name]) == trim.buoyancy_of(part)
        assert out.loads.of(mine[name]) is out.loads.of(part)
    for name in ("rake", "yaw"):
        assert out.joint_load_of(mine[name]) == out.joint_load_of(craft.thing(name, hs.Joint))
    # Same name, other definition: refused.
    other = dataclasses.replace(mine["elevator"], sections=tuple(
        dataclasses.replace(s, chord_m=s.chord_m + 0.01) for s in mine["elevator"].sections))
    with pytest.raises(hs.UnknownKeys, match="trim: buoyancy_of: .*same name, other definition"):
        trim.buoyancy_of(other)
    with pytest.raises(hs.UnknownKeys, match="same name, other definition"):
        out.loads.of(other)
    rake = dataclasses.replace(mine["rake"], limits_rad=(-0.05, 0.05))
    with pytest.raises(hs.UnknownKeys, match="joint_load_of takes a joint of the craft; not 'rake'"):
        out.joint_load_of(rake)
    with pytest.raises(hs.UnknownKeys, match=r"give craft.part\('elevator'\)"):
        sim.mesh.of(mine["elevator"])


# A second turn (ruling (c))


def test_a_craft_in_body_axes_from_the_turned_parts_is_the_same_boat():
    # The parts and the body of a craft in other axes are in body axes: a craft made from them
    # with the body axes holds the same objects (no copy, no turn) and is the same boat.
    twin, _ = jointed("jointed")
    craft, _ = written(twin, Z_UP, zup, zup_matrix)
    again = hs.Craft("again", list(craft.parts), body=craft.body, actuators=list(craft.actuators))
    assert all(a is b for a, b in zip(again.parts, craft.parts, strict=True))
    assert again.body is craft.body and again.mechanism == craft.mechanism
    assert again.ids._replace(whole="") == craft.ids._replace(whole="")
    assert again.ids._replace(whole="") == twin.ids._replace(whole="")


MARK = ", turned to body axes"


def _second_turn(make: Callable[[], object]) -> str:
    """The text of the error of a second turn that `make()` raises."""
    with pytest.raises(InvalidDefinition, match="already in body axes") as caught:
        make()
    text = str(caught.value)
    assert "give the objects as the file writes them, or give axes=hs.Axes.BODY" in text
    assert caught.value.data["field"] == "axes"
    return text


def test_a_second_turn_is_refused_on_each_route_with_the_mark(tmp_path):
    # Review I3 (ruling U12): the turn writes a mark after the site of each object that it
    # makes. A craft in other axes refuses an object with the mark: a second turn of a z-up map
    # (its own inverse) would give an upside-down boat with no error.
    twin, solve = jointed("jointed")
    craft, mine = written(twin, Z_UP, zup, zup_matrix)
    front = craft.part("front", hs.Foil)
    assert front.declared_at.endswith(MARK) and front.sections[0].declared_at.endswith(MARK)
    # 1. The parts of the craft, with the same axes.
    text = _second_turn(lambda: hs.Craft("again", list(craft.parts), body=craft.body, axes=Z_UP,
                                         actuators=list(craft.actuators)))
    assert f"the foil 'front' (declared at {front.declared_at})" in text
    assert f"the joint 'rake' (declared at {craft.thing('rake').declared_at})" in text
    assert f"the body (declared at {craft.body.declared_at})" in text
    # 2. `dataclasses.replace` of a part of the craft: the site stays, so the mark stays.
    lighter = dataclasses.replace(craft.part("battery", hs.PointMass), mass_kg=3.0)
    assert lighter.declared_at == craft.part("battery").declared_at
    text = _second_turn(lambda: hs.Craft("lighter", [lighter], body=mine_body(twin), axes=Z_UP))
    assert "the pointmass 'battery'" in text and "the joint 'rake'" in text
    # 3. The reflection of the sections of a part of the craft keeps their sites.
    mirrored = hs.Foil("mirrored", sections=reflect(front.sections))
    text = _second_turn(lambda: hs.Craft("m", [mirrored], body=mine_body(twin), axes=Z_UP))
    assert "section 0 of the foil 'mirrored'" in text
    # 4. The parts of a loaded project: the reader writes the mark again, also after a site was
    # written again (`vessels/_project.sited` writes one site in each record).
    hs.Project(craft, solve).save(tmp_path / "project")
    loaded = hs.Project.load(tmp_path / "project").craft
    assert loaded.part("front").declared_at == front.declared_at
    _second_turn(lambda: hs.Craft("loaded", list(loaded.parts), body=loaded.body, axes=Z_UP))
    doc = hs.to_document(craft)
    for item in _records(doc):
        if "declared_at" in item:
            item["declared_at"] = "define.py"
    resited = hs.from_document(doc)
    assert resited.part("front").declared_at == "define.py" + MARK
    assert resited.ids == craft.ids
    _second_turn(lambda: hs.Craft("resited", [resited.part("front")], body=BODY_PART,
                                  axes=Z_UP))
    # A craft in body axes from the turned objects is accepted: the same boat, no second turn.
    again = hs.Craft("again", list(craft.parts), body=craft.body, actuators=list(craft.actuators))
    assert again.ids._replace(whole="") == twin.ids._replace(whole="")
    # The objects as the person writes them are accepted, and `own` finds them.
    assert craft.own(mine["front"]) is front and craft.own(mine["rake"]) is craft.thing("rake")
    assert hs.Craft("written", [mine["front"], mine["mast"]], body=mine_body(twin),
                    axes=Z_UP).part("front") == front
    # The route that stays open: an object made again field by field has a new site.
    joint = craft.thing("rake", hs.Joint)
    rebuilt = hs.Joint("rake", joint.at_m, joint.axis, limits_rad=joint.limits_rad)
    assert not rebuilt.declared_at.endswith(MARK)


def mine_body(craft: hs.Craft) -> hs.Body:
    """The body of `craft` (body axes) as a file in Z_UP writes it."""
    return hs.Body(craft.body.mass_kg, zup(craft.body.cg_m),
                   inertia_cg_kgm2=zup_matrix(craft.body.inertia_cg_kgm2))


def test_the_mark_changes_no_document_and_no_id_of_a_craft_in_body_axes():
    # The body axes make no object, so no mark: the document of a craft in body axes has none.
    craft, _ = jointed("jointed")
    assert ", turned to body axes" not in json.dumps(hs.to_document(craft))
    assert ", turned to body axes" not in json.dumps(hs.to_document(hs.reference_boat()))


def test_a_force_down_in_the_body_is_minus_z_in_a_file_with_z_up():
    down = hs.Wrench((0.0, 0.0, 10.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
    filed = down.in_axes(Z_UP)
    assert filed.force_n.tolist() == [0.0, -0.0, -10.0] and filed.axes == Z_UP
    assert filed.in_axes(hs.Axes.BODY).force_n.tolist() == [0.0, 0.0, 10.0]
    # In TURNED a forward force is along file +y.
    ahead = hs.Wrench((5.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)).in_axes(TURNED)
    assert _bits(ahead.force_n) == _bits((0.0, 5.0, -0.0))
