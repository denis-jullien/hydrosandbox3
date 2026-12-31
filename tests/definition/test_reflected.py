"""`hs.reflected(part, *, name)`: the reflection of a typed part about the plane y = 0 of the
axes of the craft file (design 7.2; Task 10 of the stage 3 plan).

The expected values are written by hand from the rules of `hydrosandbox.definition.reflection`:
the sections in the reverse order with y negated (`reflect`), a flap `eta` `(a, b)` that becomes
`(1.0 - b, 1.0 - a)`, each joint of the `on` chain with its place y negated and its axis by
`reflected_axis(axis, False)`, a new name for each flap and each joint by the prefix rule."""

import dataclasses
import json
import math
from typing import cast

import numpy as np
import pytest
from made_source import made

import hydrosandbox as hs
from hydrosandbox.axes import REFLECTED_MARK, has_mark
from hydrosandbox.definition.reflection import reflected_axis
from hydrosandbox.project.document import from_document, to_document

AF0012 = hs.Airfoil.naca4("0012")
AF4412 = hs.Airfoil.naca4("4412")
BODY = hs.Body(70.0, (0.0, 0.0, 0.0),
               inertia_cg_kgm2=((15.0, 0.0, 0.0), (0.0, 30.0, 0.0), (0.0, 0.0, 32.0)))
# "none": a check of stages 2 and 3 in unbounded water (free-surface design D1).
PLAN = hs.Solve(dt_s=0.002, reference_speed_ms=6.0, speed_range_ms=(4.0, 7.0),
                engine="reference", free_surface="none")


def bits(values):
    """The bits of each float of `values` (a sign of zero shows)."""
    return [float(v).hex() for v in values]


def stbd_elevator(axis=(0.0, 0.96, 0.28)):
    """A starboard elevator, listed from port to starboard (upper side up): three sections with
    a taper, a twist, a dihedral and a sweep; one flap; on a rake joint whose parent is a yaw
    joint. Each flap and each joint name starts with the part name (the prefix rule)."""
    yaw = hs.Joint("elevator_stbd_yaw", (-0.8, 0.3, 0.0), (0.0, 0.0, 1.0),
                   limits_rad=(-0.35, 0.35))
    rake = hs.Joint("elevator_stbd_rake", (-0.8, 0.3, 0.05), axis, limits_rad=(-0.1, 0.2),
                    parent=yaw)
    flap = hs.Flap("elevator_stbd_flap", 0.75, limits_rad=(-0.2, 0.3), eta=(0.0, 0.4))
    sections = (hs.Section((-0.80, 0.10, 0.45), 0.08, AF4412, 0.02),
                hs.Section((-0.79, 0.30, 0.44), 0.07, AF0012),  # flat: a strut stands here
                hs.Section((-0.78, 0.50, 0.40), 0.05, AF0012, -0.01))
    return hs.Foil("elevator_stbd", sections, flaps=(flap,), on=rake)


# What a reflected part holds


def test_the_reflection_of_a_typed_foil_with_a_flap_and_a_joint():
    part = stbd_elevator()
    port = hs.reflected(part, name="elevator_port")
    assert isinstance(port, hs.Foil)
    assert port.name == "elevator_port"
    # the sections in the reverse order, y negated; chord, twist and airfoil kept
    assert [s.le_m for s in port.sections] == [(-0.78, -0.50, 0.40), (-0.79, -0.30, 0.44),
                                               (-0.80, -0.10, 0.45)]
    assert [s.chord_m for s in port.sections] == [0.05, 0.07, 0.08]
    assert [s.twist_rad for s in port.sections] == [-0.01, 0.0, 0.02]
    assert [s.airfoil for s in port.sections] == [AF0012, AF0012, AF4412]
    # the flap: eta (0.0, 0.4) -> (1.0 - 0.4, 1.0 - 0.0) = (0.6, 1.0); hinge and travel kept
    (flap,) = port.flaps
    assert flap.name == "elevator_port_flap"
    assert flap.eta == (0.6, 1.0)
    assert flap.hinge_x_over_c == 0.75
    assert flap.limits_rad == (-0.2, 0.3)
    assert flap.span_m is None
    # the joint: place y negated, axis (-ax, ay, -az), travel kept, the parent reflected too
    rake = port.on
    assert isinstance(rake, hs.Joint)
    assert rake.name == "elevator_port_rake"
    assert rake.at_m == (-0.8, -0.3, 0.05)
    assert bits(rake.axis) == bits((-0.0, 0.96, -0.28))
    assert rake.limits_rad == (-0.1, 0.2)
    yaw = rake.parent
    assert isinstance(yaw, hs.Joint)
    assert yaw.name == "elevator_port_yaw"
    assert yaw.at_m == (-0.8, -0.3, 0.0)
    assert bits(yaw.axis) == bits((-0.0, 0.0, -1.0))
    assert yaw.limits_rad == (-0.35, 0.35)
    assert yaw.parent is None
    assert port.ends_on is None
    assert port.source is None


def test_a_flap_on_the_whole_span_keeps_exact_ends():
    flap = hs.Flap("wing_flap", 0.7, limits_deg=(-10.0, 10.0), lift_effect=0.8)
    wing = hs.Foil("wing", (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012),
                            hs.Section((0.0, 0.5, 0.5), 0.1, AF0012)), flaps=(flap,))
    (image,) = hs.reflected(wing, name="wing_port").flaps
    assert bits(image.eta) == bits((0.0, 1.0))
    assert image.limits_rad == flap.limits_rad  # radians kept, no second conversion
    assert image.lift_effect == 0.8


def test_two_flaps_keep_their_order_in_the_tuple():
    flaps = (hs.Flap("w_in", 0.75, limits_rad=(-0.2, 0.2), eta=(0.0, 0.25)),
             hs.Flap("w_out", 0.75, limits_rad=(-0.2, 0.2), eta=(0.5, 0.75)))
    wing = hs.Foil("w", (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012),
                         hs.Section((0.0, 0.5, 0.5), 0.1, AF0012)), flaps=flaps)
    image = hs.reflected(wing, name="w2")
    assert [(f.name, f.eta) for f in image.flaps] == [("w2_in", (0.75, 1.0)),
                                                      ("w2_out", (0.25, 0.5))]


def test_ends_on_swaps_first_and_last_and_keeps_the_parts():
    centre = hs.Foil("centre", (hs.Section((0.0, -0.6, 0.6), 0.1, AF0012),
                                hs.Section((0.0, 0.6, 0.6), 0.1, AF0012)))
    strut = hs.Strut("strut_stbd", (hs.Section((0.0, 0.3, 0.0), 0.08, AF0012),
                                    hs.Section((0.0, 0.3, 0.6), 0.08, AF0012)),
                     ends_on={"last": centre})
    image = hs.reflected(strut, name="strut_port")
    assert isinstance(image, hs.Strut)
    assert [s.le_m for s in image.sections] == [(0.0, -0.3, 0.6), (0.0, -0.3, 0.0)]
    assert image.ends_on is not None
    assert dict(image.ends_on) == {"first": centre}
    assert image.ends_on["first"] is centre
    both = hs.Foil("tip", (hs.Section((0.0, 0.1, 0.6), 0.1, AF0012),
                           hs.Section((0.0, 0.3, 0.6), 0.1, AF0012)),
                   ends_on={"first": centre, "last": strut})
    swapped = hs.reflected(both, name="tip_port").ends_on
    assert swapped is not None
    assert swapped["first"] is strut and swapped["last"] is centre


def test_a_reflected_part_keeps_its_end_gap_with_the_ends_swapped():
    # Rule 3 of the POC craft design (6.3): a length does not mirror; it goes with its end.
    centre = hs.Foil("centre", (hs.Section((0.0, -0.6, 0.6), 0.1, AF0012),
                                hs.Section((0.0, 0.6, 0.6), 0.1, AF0012)))
    strut = hs.Strut("strut_stbd", (hs.Section((0.0, 0.3, 0.0), 0.08, AF0012),
                                    hs.Section((0.0, 0.3, 0.45), 0.08, AF0012)),
                     ends_on={"last": centre}, end_gap_m={"last": 0.16})
    image = hs.reflected(strut, name="strut_port")
    assert isinstance(image, hs.Strut)
    assert image.end_gap_m == (("first", 0.16),)
    assert hs.reflected(image, name="strut_stbd").end_gap_m == strut.end_gap_m
    both = hs.Foil("tip", (hs.Section((0.0, 0.1, 0.6), 0.1, AF0012),
                           hs.Section((0.0, 0.3, 0.6), 0.1, AF0012)),
                   ends_on={"first": centre, "last": strut}, end_gap_m={"first": 0.01})
    assert hs.reflected(both, name="tip_port").end_gap_m == (("last", 0.01),)
    assert hs.reflected(centre, name="centre_2").end_gap_m is None


def test_a_reflection_of_a_reflection_is_the_part_by_bits():
    # 1.0 - (1.0 - a) is a for each eta of this part: 0.0 and 0.4 (1.0 - 0.4 is 0.6 exactly, and
    # 1.0 - 0.6 is 0.4 exactly). It is not so for each a: 1.0 - (1.0 - 0.1) is
    # 0.09999999999999998.
    part = stbd_elevator(axis=(0.1, 0.96, 0.28))
    twice = hs.reflected(hs.reflected(part, name="elevator_port"), name="elevator_stbd")
    assert twice == part
    assert [bits(s.le_m) for s in twice.sections] == [bits(s.le_m) for s in part.sections]
    assert bits(twice.flaps[0].eta) == bits(part.flaps[0].eta)
    for one, two in ((twice.on, part.on), (twice.on.parent, part.on.parent)):  # type: ignore[union-attr]
        assert isinstance(one, hs.Joint) and isinstance(two, hs.Joint)
        assert bits(one.at_m) == bits(two.at_m)
    assert bits(twice.on.axis) == bits(part.on.axis)  # type: ignore[union-attr]
    assert 1.0 - (1.0 - 0.1) != 0.1  # the stated limit


def test_a_mount_with_no_rotation_is_reflected_and_a_turned_mount_is_refused():
    tray = hs.Mount("w_tray", (0.2, 0.1, -0.1))
    wing = hs.Foil("w", (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012),
                         hs.Section((0.0, 0.5, 0.5), 0.1, AF0012)), on=tray)
    image = hs.reflected(wing, name="w2")
    assert image.on == hs.Mount("w2_tray", (0.2, -0.1, -0.1))
    turned = dataclasses.replace(wing, on=hs.Mount("w_tray", (0.2, 0.1, -0.1),
                                                   ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0),
                                                    (0.0, 0.0, 1.0))))
    with pytest.raises(hs.InvalidDefinition, match="mount 'w_tray' has a rotation") as caught:
        hs.reflected(turned, name="w2")
    assert "no reflection rule" in caught.value.message


# The lattice of the reflected part


def _pair():
    """The starboard elevator, a strut on it (on the body) and their reflections; the reflected
    strut stands on the reflected elevator (`dataclasses.replace` of its `ends_on`)."""
    wing = stbd_elevator(axis=(0.0, 1.0, 0.0))
    strut = hs.Strut("strut_stbd", (hs.Section((-0.79, 0.3, 0.05), 0.06, AF0012),
                                    hs.Section((-0.79, 0.3, 0.44), 0.06, AF0012)),
                     ends_on={"last": wing})
    wing_port = hs.reflected(wing, name="elevator_port")
    strut_port = hs.reflected(strut, name="strut_port")
    assert strut_port.ends_on is not None and strut_port.ends_on["first"] is wing
    strut_port = dataclasses.replace(strut_port, ends_on={"first": wing_port})
    return (wing, strut), (wing_port, strut_port)


def mirror(points):
    """`points` (..., 3) with y negated."""
    return points * np.array([1.0, -1.0, 1.0])


def test_the_lattice_of_the_reflected_part_is_the_mirror_of_the_lattice_of_the_part():
    # Mirror: node [i, j] of the part is node [n - i, j] of the reflection with y negated (the
    # strips in the reverse order, the chordwise order kept); a collocation point and a normal
    # [i, j] are [n - 1 - i, j] (a normal is a direction: y negated too); the flap index of a
    # panel is kept; eta of the reflection is 1 - eta, reversed.
    #
    # The points: to 1e-15 m. The normals: the bound that the points give. A normal is the unit
    # cross product of the two diagonals a and b of the aft half of a panel (`lattice`), from
    # the nodes and from `half` (the mean surface at the mid chord of each panel). Each of those
    # points is the mirror to e = 1e-15 m in each component (checked below for `half` too), so
    # a point moves by at most sqrt(3) e, a diagonal by at most 2 sqrt(3) e, and the normal by at
    # most 2 sqrt(3) e (|a| + |b|) / |a x b| (first order).
    #
    # The cause of the difference of the normals: the cross product of the lattice is mirrored
    # bit for bit when its inputs are exactly mirrored, so the difference is only the error of
    # the points (about 2e-16 m) spread over a small panel (measured 8.84e-15 at most).
    (wing, strut), (wing_port, strut_port) = _pair()
    one = hs.Craft("stbd", [wing, strut], body=BODY)
    two = hs.Craft("port", [wing_port, strut_port], body=BODY)
    mesh_one = hs.mesh(one, PLAN)
    mesh_two = hs.mesh(two, PLAN)
    points = 0.0
    normals = 0.0
    for name, image_name, kind in (("elevator_stbd", "elevator_port", hs.Foil),
                                   ("strut_stbd", "strut_port", hs.Strut)):
        part = one.part(name, kind)
        a = mesh_one.of(part)
        b = mesh_two.of(two.part(image_name, kind))
        assert a.nodes.shape == b.nodes.shape
        for field in ("nodes", "ring_nodes", "collocation"):
            got = getattr(b, field)
            want = mirror(getattr(a, field))[::-1]
            points = max(points, float(np.max(np.abs(got - want))))
        mid = 0.5 * (a.x_over_c[:-1] + a.x_over_c[1:])
        half = mesh_one.shape_of(part).mean_surface(a.eta, mid)[0]
        half_b = mesh_two.shape_of(two.part(image_name, kind)).mean_surface(b.eta, mid)[0]
        points = max(points, float(np.max(np.abs(half_b - mirror(half)[::-1]))))
        first = a.nodes[1:, 1:] - half[:-1]
        second = half[1:] - a.nodes[:-1, 1:]
        size = lambda v: np.linalg.norm(v, axis=-1)
        bound = 2.0 * math.sqrt(3.0) * 1e-15 * (size(first) + size(second)) / size(
            np.cross(first, second))
        error = size(b.normals - mirror(a.normals)[::-1])
        assert np.all(error <= bound[::-1])
        normals = max(normals, float(np.max(error)))
        assert np.array_equal(b.flap, a.flap[::-1])
        assert float(np.max(np.abs(b.eta - (1.0 - a.eta[::-1])))) <= 1e-15
        assert np.array_equal(b.x_over_c, a.x_over_c) and b.hinge_index == a.hinge_index
    print(f"mirror lattice: points {points:.3g} m, normals {normals:.3g}")
    assert points <= 1e-15


# A plane of symmetry that is not y = 0 of the file (`plane_y_m`)

PLANE_Y_M = 0.088
"""The y of the centre plane of the kitefoil file: its y = 0 is 0.088 m off that plane."""


def test_a_reflection_about_another_plane_mirrors_each_section_and_each_joint_place():
    part = stbd_elevator()
    port = hs.reflected(part, name="elevator_port", plane_y_m=PLANE_Y_M)
    assert [s.le_m for s in port.sections] == [
        (s.le_m[0], 2.0 * PLANE_Y_M - s.le_m[1], s.le_m[2]) for s in reversed(part.sections)]
    for one, two in ((port.on, part.on), (port.on.parent, part.on.parent)):  # type: ignore[union-attr]
        assert isinstance(one, hs.Joint) and isinstance(two, hs.Joint)
        x, y, z = two.at_m
        assert one.at_m == (x, 2.0 * PLANE_Y_M - y, z)
        assert one.axis == reflected_axis(two.axis, False)   # an axis is a direction
    assert port.flaps[0].eta == (0.6, 1.0)
    mount = hs.Mount("w_mount", (-0.8, 0.3, 0.0))
    wing = hs.Foil("w", (hs.Section((-0.8, 0.1, 0.45), 0.08, AF0012),
                         hs.Section((-0.8, 0.3, 0.45), 0.08, AF0012)), on=mount)
    assert hs.reflected(wing, name="w2", plane_y_m=PLANE_Y_M).on.at_m == (  # type: ignore[union-attr]
        -0.8, 2.0 * PLANE_Y_M - 0.3, 0.0)
    # The guard on the starboard axis stays: a craft with starboard along z refuses it.
    with pytest.raises(hs.InvalidDefinition, match="made by hs.reflected"):
        hs.Craft("c", [part, port], body=BODY, axes=hs.Axes(forward="+x", starboard="+z",
                                                            down="-y"))
    for bad in (math.nan, "0.088", True):
        with pytest.raises(hs.InvalidDefinition, match="plane_y_m="):
            hs.reflected(part, name="elevator_port", plane_y_m=bad)  # type: ignore[arg-type]


def test_the_plane_0_gives_the_bits_of_a_reflection_with_no_plane():
    # A section and a joint at y 0.0 get -0.0, as before the keyword came.
    rake = hs.Joint("w_rake", (-0.8, 0.0, 0.05), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.2))
    part = hs.Foil("w", (hs.Section((-0.8, 0.0, 0.45), 0.08, AF0012),
                         hs.Section((-0.8, 0.3, 0.45), 0.08, AF0012)), on=rake)
    default = hs.reflected(part, name="w2")
    zero = hs.reflected(part, name="w2", plane_y_m=0.0)
    assert [bits(s.le_m) for s in zero.sections] == [bits(s.le_m) for s in default.sections]
    assert bits(zero.sections[1].le_m) == bits((-0.8, -0.0, 0.45))
    assert bits(zero.on.at_m) == bits(default.on.at_m) == bits((-0.8, -0.0, 0.05))  # type: ignore[union-attr]
    assert zero == default


def test_the_lattice_about_another_plane_is_the_mirror_about_that_plane():
    # The mirror of the lattice of the starboard pair about y = PLANE_Y_M, to 1e-15 m (the rule
    # of the lattice test above, with the plane moved).
    wing = stbd_elevator(axis=(0.0, 1.0, 0.0))
    strut = hs.Strut("strut_stbd", (hs.Section((-0.79, 0.3, 0.05), 0.06, AF0012),
                                    hs.Section((-0.79, 0.3, 0.44), 0.06, AF0012)),
                     ends_on={"last": wing})
    wing_port = hs.reflected(wing, name="elevator_port", plane_y_m=PLANE_Y_M)
    strut_port = dataclasses.replace(
        hs.reflected(strut, name="strut_port", plane_y_m=PLANE_Y_M), ends_on={"first": wing_port})
    one = hs.Craft("stbd", [wing, strut], body=BODY)
    two = hs.Craft("port", [wing_port, strut_port], body=BODY)
    mesh_one, mesh_two = hs.mesh(one, PLAN), hs.mesh(two, PLAN)
    worst = 0.0
    for name, image_name, kind in (("elevator_stbd", "elevator_port", hs.Foil),
                                   ("strut_stbd", "strut_port", hs.Strut)):
        a = mesh_one.of(one.part(name, kind))
        b = mesh_two.of(two.part(image_name, kind))
        assert a.nodes.shape == b.nodes.shape
        for field in ("nodes", "ring_nodes", "collocation"):
            want = getattr(a, field) * np.array([1.0, -1.0, 1.0]) + np.array(
                [0.0, 2.0 * PLANE_Y_M, 0.0])
            worst = max(worst, float(np.max(np.abs(getattr(b, field) - want[::-1]))))
        assert np.array_equal(b.flap, a.flap[::-1])
    print(f"mirror lattice about y = {PLANE_Y_M} m: points {worst:.3g} m")
    assert worst <= 1e-15


# A symmetric pair in a captive case


def test_a_symmetric_pair_has_no_side_force_roll_or_yaw_moment():
    (wing, strut), (wing_port, strut_port) = _pair()
    craft = hs.Craft("pair", [wing, strut, wing_port, strut_port], body=BODY)
    made_mesh = hs.mesh(craft, PLAN)
    result = hs.build(craft, made_mesh, PLAN).captive(
        hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2}))
    force = np.asarray(result.total_wrench_body)[:3]
    moment = np.asarray(result.total_wrench_body)[3:]
    size = float(np.linalg.norm(force))
    span = 1.0  # m: the y range of the pair is -0.5 .. 0.5
    print(f"pair: |F| {size:.6g} N, Fy {force[1]:.3g} N, Mx {moment[0]:.3g} N m, "
          f"Mz {moment[2]:.3g} N m, Fz {force[2]:.6g} N")
    assert force[2] < 0.0  # lift toward -z at a positive angle of attack
    # round-off bound: 1e-12 of |F| (and of |F| x 1 m for a moment). Measured Fy -3.8e-13 N of
    # |F| 233.6 N (1.6e-15 of |F|), Mx -1.8e-13 N m, Mz 3.1e-13 N m: the bound is about 600 times
    # the measure, and far below a real asymmetry.
    assert abs(force[1]) <= 1e-12 * size
    assert abs(moment[0]) <= 1e-12 * size * span
    assert abs(moment[2]) <= 1e-12 * size * span


# A craft file in other axes


def test_a_reflection_in_the_file_then_the_turn_equals_the_turn_then_a_reflection_in_body():
    z_up = hs.Axes(forward="+x", starboard="-y", down="-z")  # x forward, y to port, z up
    yaw = hs.Joint("w_yaw", (-0.8, -0.3, 0.1), (0.1, 0.2, 0.9), limits_rad=(-0.3, 0.3))
    rake = hs.Joint("w_rake", (-0.8, -0.3, -0.05), (0.05, -0.96, 0.28), limits_rad=(-0.1, 0.2),
                    parent=yaw)
    flap = hs.Flap("w_flap", 0.75, limits_rad=(-0.2, 0.3), eta=(0.25, 0.75))
    sections = (hs.Section((-0.80, -0.10, -0.45), 0.08, AF4412, 0.02),  # body y 0.10: port side
                hs.Section((-0.79, -0.30, -0.44), 0.07, AF4412, 0.01),  # first, upper side up
                hs.Section((-0.78, -0.50, -0.40), 0.05, AF0012, -0.01))
    part = hs.Foil("w", sections, flaps=(flap,), on=rake)
    first = hs.Craft("a", [hs.reflected(part, name="w2")], body=BODY, axes=z_up).part("w2", hs.Foil)
    turned = hs.Craft("b", [part], body=BODY, axes=z_up).part("w", hs.Foil)
    then = hs.reflected(turned, name="w2")
    assert first == then
    assert isinstance(first, hs.Foil) and isinstance(then, hs.Foil)
    assert [bits(s.le_m) for s in first.sections] == [bits(s.le_m) for s in then.sections]
    assert [s.le_m for s in first.sections] == [(-0.78, -0.50, 0.40), (-0.79, -0.30, 0.44),
                                                (-0.80, -0.10, 0.45)]
    assert bits(first.flaps[0].eta) == bits(then.flaps[0].eta) == bits((0.25, 0.75))
    for one, two in ((first.on, then.on), (first.on.parent, then.on.parent)):  # type: ignore[union-attr]
        assert isinstance(one, hs.Joint) and isinstance(two, hs.Joint)
        assert (one.name, one.limits_rad) == (two.name, two.limits_rad)
        assert bits(one.at_m) == bits(two.at_m)
        assert bits(one.axis) == bits(two.axis)


def test_a_zero_of_the_file_can_differ_in_its_sign_between_the_two_routes():
    # The turn makes a sign change as 0.0 - v (+0.0 for a zero); the reflection as -v (-0.0 for
    # +0.0). So a zero gives +0.0 by one route and -0.0 by the other. The values are equal (==).
    z_up = hs.Axes(forward="+x", starboard="-y", down="-z")
    rake = hs.Joint("w_rake", (-0.8, 0.0, -0.05), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.2))
    part = hs.Foil("w", (hs.Section((-0.8, 0.0, -0.45), 0.08, AF0012),
                         hs.Section((-0.8, -0.3, -0.45), 0.08, AF0012)), on=rake)
    first = hs.Craft("a", [hs.reflected(part, name="w2")], body=BODY, axes=z_up).part("w2", hs.Foil)
    then = hs.reflected(hs.Craft("b", [part], body=BODY, axes=z_up).part("w", hs.Foil), name="w2")
    assert first == then
    assert isinstance(first.on, hs.Joint) and isinstance(then.on, hs.Joint)
    # the place of the joint: y 0.0 of the file
    assert bits(first.on.at_m) == bits((-0.8, 0.0, 0.05))
    assert bits(then.on.at_m) == bits((-0.8, -0.0, 0.05))
    # the axis (0, 1, 0) of the file: reflected (-0.0, 1.0, -0.0), turned (-0.0, -1.0, 0.0)
    assert bits(first.on.axis) == bits((-0.0, -1.0, 0.0))
    assert bits(then.on.axis) == bits((-0.0, -1.0, -0.0))
    # the section at y 0.0 of the file is the last section of the reflection
    assert bits(first.sections[1].le_m) == bits((-0.8, 0.0, 0.45))
    assert bits(then.sections[1].le_m) == bits((-0.8, -0.0, 0.45))


def test_a_reflection_of_a_turned_part_keeps_the_mark_and_a_craft_in_other_axes_refuses_it():
    z_up = hs.Axes(forward="+x", starboard="-y", down="-z")
    rake = hs.Joint("w_rake", (-0.8, -0.3, -0.05), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.2))
    part = hs.Foil("w", (hs.Section((-0.8, -0.1, -0.45), 0.08, AF0012),
                         hs.Section((-0.8, -0.3, -0.45), 0.08, AF0012)), on=rake)
    turned = hs.Craft("b", [part], body=BODY, axes=z_up).part("w", hs.Foil)
    image = hs.reflected(turned, name="w2")
    assert has_mark(image.declared_at) and has_mark(image.on.declared_at)  # type: ignore[union-attr]
    assert not has_mark(hs.reflected(part, name="w2").declared_at)
    with pytest.raises(hs.InvalidDefinition, match="already in body axes"):
        hs.Craft("c", [image], body=BODY, axes=z_up)
    hs.Craft("c", [image], body=BODY)  # in body axes it is the reflected boat


def test_a_craft_whose_starboard_axis_is_not_y_refuses_a_reflected_part_and_its_joints():
    # A CAD model with y up and z to starboard: the plane y = 0 of the file is a water plane,
    # so the reflection of the file numbers is a mirror top to bottom, not the other side.
    y_up = hs.Axes(forward="+x", starboard="+z", down="-y")
    part = stbd_elevator()
    image = hs.reflected(part, name="elevator_port")
    assert REFLECTED_MARK in image.declared_at and REFLECTED_MARK in image.on.declared_at  # type: ignore[union-attr]
    assert REFLECTED_MARK not in part.declared_at
    with pytest.raises(hs.InvalidDefinition, match="made by hs.reflected") as caught:
        hs.Craft("c", [part, image], body=BODY, axes=y_up)
    message = caught.value.message
    assert "the starboard axis of the file is '+z', not '+y' or '-y'" in message
    assert "write the part of the other side (and its joints and mounts) by its numbers" in message
    found = cast(list[str], caught.value.data["reflected"])
    assert [text.split(" (declared at")[0] for text in found] == [
        "the joint 'elevator_port_yaw'", "the joint 'elevator_port_rake'",
        "the foil 'elevator_port'"]
    # A reflected mount on a part that is not reflected is refused too.
    mount = hs.Mount("w_mount", (-0.8, 0.3, 0.0))
    wing = hs.Foil("w", (hs.Section((-0.8, 0.1, 0.45), 0.08, AF0012),
                         hs.Section((-0.8, 0.3, 0.45), 0.08, AF0012)), on=mount)
    other = dataclasses.replace(wing, name="v", on=hs.reflected(wing, name="w2").on)
    with pytest.raises(hs.InvalidDefinition, match="the mount 'w2_mount'"):
        hs.Craft("c", [other], body=BODY, axes=y_up)
    # Starboard along -y (a CAD model with y to port) and the body axes: as before.
    hs.Craft("c", [part, image], body=BODY, axes=hs.Axes(forward="+x", starboard="-y", down="-z"))
    hs.Craft("c", [part, image], body=BODY, axes=hs.Axes.BODY)


def test_the_mark_of_the_reflection_is_in_no_document_and_no_id():
    part = stbd_elevator()
    image = hs.reflected(part, name="elevator_port")
    craft = hs.Craft("c", [part, image], body=BODY, axes=hs.Axes.BODY)
    document = to_document(craft)
    assert REFLECTED_MARK not in json.dumps(document)
    again = from_document(document)
    assert REFLECTED_MARK not in again.part("elevator_port").declared_at
    assert again.ids == craft.ids and again.id == craft.id
    assert image == dataclasses.replace(image, declared_at="x.py:1")


# What is refused


def test_a_part_with_a_shape_source_is_refused_with_the_reason():
    wing = made(hs.Foil("wing", (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012),
                                 hs.Section((0.0, 0.5, 0.5), 0.1, AF0012))))
    with pytest.raises(hs.InvalidDefinition, match="shape source") as caught:
        hs.reflected(wing, name="wing_port")
    assert "the other side" in caught.value.message


def test_a_pod_and_a_part_with_no_sections_are_refused():
    pod = hs.Pod("pod_stbd", (0.1, 0.3, 0.6), ((0.0, 0.0), (0.2, 0.03), (0.4, 0.0)))
    with pytest.raises(hs.InvalidDefinition, match="no reflection rule for a pod"):
        hs.reflected(pod, name="pod_port")  # pyright: ignore[reportCallIssue, reportArgumentType]
    prop = hs.Propeller("prop", (-0.3, 0.3, 0.3), 0.1, limits_revps=(0.0, 100.0))
    with pytest.raises(hs.InvalidDefinition, match="give a typed hs.Foil or hs.Strut"):
        hs.reflected(prop, name="prop_port")  # pyright: ignore[reportCallIssue, reportArgumentType]


def test_a_name_must_be_given_and_new():
    part = stbd_elevator()
    with pytest.raises(TypeError, match="name"):  # a keyword with no default: the type gate too
        hs.reflected(part)  # pyright: ignore[reportCallIssue]
    with pytest.raises(hs.InvalidDefinition, match="the name of the part"):
        hs.reflected(part, name="elevator_stbd")
    with pytest.raises(hs.InvalidDefinition, match="must not be empty"):
        hs.reflected(part, name="")


def test_a_flap_or_a_joint_whose_name_does_not_start_with_the_part_name_is_refused():
    wing = hs.Foil("wing", (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012),
                            hs.Section((0.0, 0.5, 0.5), 0.1, AF0012)),
                   flaps=(hs.Flap("flap_stbd", 0.75, limits_rad=(-0.2, 0.2)),))
    with pytest.raises(hs.InvalidDefinition, match="the flap 'flap_stbd'") as caught:
        hs.reflected(wing, name="wing_port")
    assert "is the part name 'wing' or starts with it and '_'" in caught.value.message
    rake = hs.Joint("rake_stbd", (-0.8, 0.3, 0.05), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.2))
    with pytest.raises(hs.InvalidDefinition, match="the joint 'rake_stbd'") as caught:
        hs.reflected(dataclasses.replace(wing, flaps=(), on=rake), name="wing_port")
    assert "dataclasses.replace" in caught.value.message


def test_the_part_name_must_end_a_word_of_the_flap_name():
    # The part "w" and the flap "wing_flap": "w" is only the start of the word "wing". The rule
    # takes the part name alone or the part name and "_"; it does not make "w2ing_flap".
    sections = (hs.Section((0.0, 0.1, 0.5), 0.1, AF0012), hs.Section((0.0, 0.5, 0.5), 0.1, AF0012))
    wing = hs.Foil("w", sections, flaps=(hs.Flap("wing_flap", 0.75, limits_rad=(-0.2, 0.2)),))
    with pytest.raises(hs.InvalidDefinition, match="the flap 'wing_flap'") as caught:
        hs.reflected(wing, name="w2")
    assert "is the part name 'w' or starts with it and '_'" in caught.value.message
    alone = hs.Foil("w", sections, flaps=(hs.Flap("w", 0.75, limits_rad=(-0.2, 0.2)),))
    assert [flap.name for flap in hs.reflected(alone, name="w2").flaps] == ["w2"]


def test_a_joint_shared_by_two_parts_is_reflected_through_the_part_it_is_named_after():
    # The rudder and the elevator of one side on one rake joint. The joint is named after the
    # rudder: the rudder gives the reflected joint, the elevator is refused (it does not make a
    # second joint), and the route of the message puts the elevator on the joint of the rudder.
    rake = hs.Joint("rudder_stbd_rake", (-0.8, 0.3, 0.05), (0.0, 1.0, 0.0),
                    limits_rad=(-0.1, 0.2))
    rudder = hs.Strut("rudder_stbd", (hs.Section((-0.8, 0.3, 0.05), 0.06, AF0012),
                                      hs.Section((-0.8, 0.3, 0.44), 0.06, AF0012)), on=rake)
    elevator = stbd_elevator()
    elevator = dataclasses.replace(elevator, on=rake)
    rudder_port = hs.reflected(rudder, name="rudder_port")
    assert rudder_port.on is not None and rudder_port.on.name == "rudder_port_rake"
    with pytest.raises(hs.InvalidDefinition, match="the joint 'rudder_stbd_rake'"):
        hs.reflected(elevator, name="elevator_port")
    elevator_port = dataclasses.replace(
        hs.reflected(dataclasses.replace(elevator, on=None), name="elevator_port"),
        on=rudder_port.on)
    craft = hs.Craft("aft", [rudder, elevator, rudder_port, elevator_port], body=BODY)
    assert sorted(j.name for j in craft.mechanism) == ["rudder_port_rake",
                                                             "rudder_stbd_rake"]


def test_reflected_is_a_name_of_the_package():
    assert "reflected" in hs.__all__
    assert math.isclose(hs.reflected(stbd_elevator(), name="p").sections[0].le_m[1], -0.5)


def test_a_reflected_strut_keeps_its_fairing_on_the_same_end_of_the_boat():
    strut = hs.Strut("strut_stbd", (hs.Section((0.0, 0.3, 0.0), 0.08, AF0012),
                                    hs.Section((0.0, 0.3, 0.6), 0.08, AF0012)),
                     faired_ends=("last",))
    image = hs.reflected(strut, name="strut_port")
    assert isinstance(image, hs.Strut) and image.faired_ends == ("first",)
    assert hs.reflected(image, name="strut_stbd").faired_ends == ("last",)
