# tests/mesh/test_lattice.py
import numpy as np
import pytest
from helpers import SERVO as SMALL_SERVO
from helpers import small

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition, InvalidGeometry
from hydrosandbox.mesh.lattice import (
    KINK_RAD,
    MIN_WIDTH_FRACTION,
    SAME_ETA,
    STRIP_LIMIT,
    WIDTH_TOLERANCE,
    _short_ends,
    hard_points,
    lattice,
)
from hydrosandbox.mesh.stations import mean_surface

V = hs.reference_boat(); P = V.parts

@pytest.mark.parametrize("n", range(2, 9))
def test_the_hinge_is_always_on_a_ring_edge(n):
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=n))
    assert np.isclose(lat.x_over_c, 0.75).any() and lat.x_over_c[0] == 0.0 and lat.x_over_c[-1] == 1.0
    assert lat.nodes.shape == (len(lat.eta), n + 1, 3)

def test_flap_rings_and_span_breaks():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    assert np.isclose(lat.eta, 0.5).any()                       # root station and flap ends
    mid = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    aft = 0.5 * (lat.x_over_c[:-1] + lat.x_over_c[1:]) > 0.75
    assert (lat.flap[mid < 0.5][:, aft] == 0).all() and (lat.flap[mid > 0.5][:, aft] == 1).all()
    assert (lat.flap[:, ~aft] == -1).all()

def test_rings_and_collocation_points_follow_the_quarter_and_three_quarter_rule():
    lat = lattice(P.front_strut, hs.PartPlan(chordwise=4, tip_inset=0.0))   # chord 0.10, LE at x = -0.01
    panel = 0.10 / 4
    assert np.allclose(lat.nodes[0, :, 0], -0.01 - panel * np.arange(5))
    assert np.allclose(lat.ring_nodes[0, :, 0], lat.nodes[0, :, 0] - 0.25 * panel)
    assert np.allclose(lat.collocation[0, :, 0], -0.01 - panel * (np.arange(4) + 0.75))
    assert np.allclose(np.linalg.norm(lat.normals, axis=-1), 1.0)

def test_normals_point_to_the_upper_side_and_nodes_are_on_the_camber_line():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    assert (lat.normals[..., 2] < 0).all()                      # up is -z
    root = int(np.argmin(np.abs(lat.eta - 0.5)))
    camber = P.front_foil.sections[1].airfoil.camber(lat.x_over_c) * 0.14
    assert np.allclose(lat.nodes[root, :, 2], 0.45 - camber, atol=1e-9)

def test_ring_aspect_is_limited():
    lat = lattice(P.elevator, hs.PartPlan(chordwise=3, max_ring_aspect=2.0))
    widths = np.diff(lat.eta) * 0.44
    assert widths.max() <= 2.0 * (0.08 / 3) + 1e-12


# Tests added after the brief: the behaviours that the brief mandates and its tests do not cover.

AF = hs.Airfoil.naca4("0012")
SERVO = P.flap_port


def flat(*, twist=(0.0, 0.0), airfoils=(AF, AF), flaps=(), y=(-0.4, 0.4)):
    sections = tuple(hs.Section((0.0, y_m, 0.45), 0.10, af, twist_rad=t)
                     for y_m, af, t in zip(y, airfoils, twist, strict=True))
    return hs.Foil("flat", sections=sections, flaps=flaps)


def test_twist_turns_the_chord_in_the_section_plane_by_the_right_hand_rule():
    lat = lattice(flat(twist=(0.0, 0.2)), hs.PartPlan(chordwise=4))
    t = lat.eta                                                 # one segment: t is eta
    chord_line = lat.nodes[:, -1] - lat.nodes[:, 0]             # the camber of a NACA 0012 is zero
    # The chord turns about the lateral direction +y at each section; between the two sections
    # the surface is ruled: the chord line is the straight blend of the two section chords.
    assert np.allclose(chord_line[:, 0], -0.10 * ((1.0 - t) + t * np.cos(0.2)), atol=1e-9)
    assert np.allclose(chord_line[:, 2], 0.10 * t * np.sin(0.2), atol=1e-9)   # nose up about +y: TE down
    assert (lat.normals[..., 2] < 0).all() and np.allclose(np.linalg.norm(lat.normals, axis=-1), 1.0)


def test_a_foil_listed_from_starboard_to_port_has_its_upper_side_down():
    lat = lattice(hs.Foil("f", sections=P.front_foil.sections[::-1]), hs.PartPlan(chordwise=4))
    assert (lat.normals[..., 2] > 0).all()
    camber = P.front_foil.sections[1].airfoil.camber(lat.x_over_c) * 0.14
    root = int(np.argmin(np.abs(lat.eta - 0.5)))
    assert np.allclose(lat.nodes[root, :, 2], 0.45 + camber, atol=1e-9)


def test_the_camber_is_the_blend_of_the_two_sections():
    af = hs.Airfoil.naca4("4412")
    lat = lattice(flat(airfoils=(af, AF)), hs.PartPlan(chordwise=4, tip_inset=0.0))
    assert lat.eta.size > 4
    blend = (1.0 - lat.eta)[:, None] * af.camber(lat.x_over_c)[None, :]   # one segment: t is eta
    assert np.allclose(lat.nodes[:, :, 2], 0.45 - 0.10 * blend, atol=1e-9)


def test_a_flap_on_part_of_the_span_gets_its_own_strips():
    flap = hs.Flap(SERVO.angle, hinge_x_over_c=0.7, eta_from=0.2, eta_to=0.6)
    lat = lattice(flat(flaps=(flap,)), hs.PartPlan(chordwise=5))
    assert np.isclose(lat.eta, 0.2).any() and np.isclose(lat.eta, 0.6).any()
    assert np.isclose(lat.x_over_c, 0.7).any() and lat.x_over_c.size == 6
    mid = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    aft = 0.5 * (lat.x_over_c[:-1] + lat.x_over_c[1:]) > 0.7
    inside = (mid > 0.2) & (mid < 0.6)
    assert (lat.flap[np.ix_(inside, aft)] == 0).all()
    assert (lat.flap[~inside] == -1).all() and (lat.flap[:, ~aft] == -1).all()


def test_flaps_that_do_not_share_a_hinge_or_one_chordwise_ring_are_refused():
    a = hs.Flap(P.flap_port.angle, hinge_x_over_c=0.75, eta_from=0.0, eta_to=0.5)
    b = hs.Flap(P.flap_stbd.angle, hinge_x_over_c=0.70, eta_from=0.5, eta_to=1.0)
    with pytest.raises(InvalidDefinition, match="share one hinge_x_over_c.*test_lattice.py"):
        lattice(flat(flaps=(a, b)), hs.PartPlan(chordwise=4))
    with pytest.raises(InvalidDefinition, match="chordwise >= 2.*test_lattice.py"):
        lattice(flat(flaps=(a,)), hs.PartPlan(chordwise=1))
    assert np.array_equal(lattice(P.rudder, hs.PartPlan(chordwise=1)).x_over_c, [0.0, 1.0])


def test_a_section_on_the_previous_leading_edge_is_refused():
    foil = hs.Foil("f", sections=(*P.front_foil.sections[:2], P.front_foil.sections[1]))
    with pytest.raises(InvalidGeometry, match="sections 1 and 2 have the same leading edge.*test_lattice.py"):
        lattice(foil, hs.PartPlan(chordwise=4))


def test_ring_nodes_follow_the_cambered_panel_and_the_last_ring_passes_the_trailing_edge():
    lat = lattice(P.front_foil, hs.PartPlan(chordwise=4))
    along = np.diff(lat.nodes, axis=1)
    assert np.allclose(lat.ring_nodes[:, :-1], lat.nodes[:, :-1] + 0.25 * along)
    assert np.allclose(lat.ring_nodes[:, -1], lat.nodes[:, -1] + 0.25 * along[:, -1])
    three_quarter = lat.nodes[:, :-1] + 0.75 * along
    assert np.allclose(lat.collocation, 0.5 * (three_quarter[:-1] + three_quarter[1:]))


def test_a_part_on_a_moving_frame_keeps_body_coordinates_at_zero_angle_and_arrays_are_read_only():
    lat = lattice(P.elevator, hs.PartPlan(chordwise=3, least_strips=1), junctions=(0.5,))
    assert lat.part == "elevator" and np.allclose(lat.nodes[:, 0, 0], -0.85)
    inset = 0.25 * 0.22 / 2.25                                  # 2 strips in each half: 0.22 / 2.25 m wide
    assert np.allclose(lat.nodes[[0, -1], 0, 1], [-0.22 + inset, 0.22 - inset])
    for array in (lat.nodes, lat.ring_nodes, lat.collocation, lat.normals, lat.flap, lat.eta, lat.x_over_c):
        with pytest.raises(ValueError, match="read-only"):
            array[...] = 0


# Added in the fix wave: the ring winding and the hinge index are part of the record (review issue 2).

def winding_dots(lat):
    """The dot of `normals` with the right-hand normal of the stated corner order, and of the
    katz1991 §12.3 order, for each ring."""
    r = lat.ring_nodes
    a, b, c, d = r[:-1, :-1], r[:-1, 1:], r[1:, 1:], r[1:, :-1]       # [i,j], [i,j+1], [i+1,j+1], [i+1,j]
    stated = np.cross(c - a, d - b)                                   # the normal of the polygon a b c d
    katz = np.cross(c - a, b - d)                                     # the polygon a d c b
    unit = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True)
    return np.sum(unit(stated) * lat.normals, -1), np.sum(unit(katz) * lat.normals, -1)


def test_the_ring_winding_of_the_four_reference_parts_is_the_stated_one():
    assert hs.LatticeMesh is lattice(P.rudder, hs.PartPlan(chordwise=2)).__class__
    for part in V.lifting_parts():
        stated, katz = winding_dots(lattice(part, hs.PartPlan(chordwise=4)))
        assert (stated > 0.99).all() and (katz < -0.99).all(), part.name


def test_the_hinge_index_names_the_hinge_node():
    for n in range(2, 9):
        lat = lattice(P.front_foil, hs.PartPlan(chordwise=n))
        assert lat.x_over_c[lat.hinge_index] == 0.75 and 0 < lat.hinge_index < n
        assert (lat.flap[:, lat.hinge_index:] >= 0).all() and (lat.flap[:, :lat.hinge_index] == -1).all()
    assert lattice(P.rudder, hs.PartPlan(chordwise=3)).hinge_index == -1


# Added in the fix wave: a folded section order and a units error give an error by name.

def test_sections_out_of_order_along_the_span_are_refused():
    folded = flat(y=(-0.4, 0.4))
    folded = hs.Foil("f", sections=(*folded.sections, hs.Section((0.0, 0.0, 0.45), 0.10, AF)))
    with pytest.raises(InvalidDefinition,
                       match=r"section 1: the part bends by 180 degrees .* bend limit .*test_lattice.py"):
        lattice(folded, hs.PartPlan(chordwise=4))
    from hydrosandbox.mesh.loft import loft
    with pytest.raises(InvalidDefinition, match="bends by 180 degrees"):
        loft(folded)


@pytest.mark.parametrize("half_span_m", [400.0, 1e7])
def test_a_span_in_the_wrong_unit_gives_an_error_at_once(half_span_m):
    import time
    foil = flat(y=(-half_span_m, half_span_m))
    begin = time.perf_counter()
    with pytest.raises(InvalidDefinition, match="check the units") as caught:
        lattice(foil, hs.PartPlan(chordwise=4))
    assert time.perf_counter() - begin < 0.5
    assert f"span {2 * half_span_m:.4g} m, mean chord 0.1 m" in caught.value.message
    assert caught.value.data["limit"] == 2000


def test_a_very_small_ring_aspect_gives_the_strip_limit_error():
    with pytest.raises(InvalidDefinition, match="the limit is 2000 strips"):
        lattice(flat(), hs.PartPlan(chordwise=4, max_ring_aspect=0.001))
    lat = lattice(flat(), hs.PartPlan(chordwise=4, max_ring_aspect=0.02, tip_inset=0.0))
    assert 1600 <= lat.eta.size - 1 <= 1601                     # 0.8 m / (0.02 x 0.1 / 4 m), round-off


# Added in the fix wave: a swept part, by value at one ring (review minor 22).

def test_a_swept_foil_by_value_at_one_ring():
    swept = hs.Foil("swept", sections=(hs.Section((0.0, 0.0, 0.45), 0.10, AF),
                                       hs.Section((-0.2, 0.4, 0.45), 0.10, AF)))   # tip 0.2 m aft
    lat = lattice(swept, hs.PartPlan(chordwise=4, tip_inset=0.0, least_strips=1))
    assert np.allclose(lat.eta, np.arange(6) / 5)                  # 0.447 m / 0.1 m: 5 strips
    assert np.allclose(lat.nodes[1, 2], [-0.09, 0.08, 0.45])       # LE (-0.04, 0.08), 2 panels of 0.025 aft
    assert np.allclose(lat.ring_nodes[1, 2], [-0.09625, 0.08, 0.45])   # a quarter panel aft
    assert np.allclose(lat.collocation[1, 2], [-0.12875, 0.12, 0.45])  # mid strip, 2.75 panels aft
    assert np.allclose(lat.normals[1, 2], [0.0, 0.0, -1.0])


# Design 19.11, item 1b: the normal of a ring is the normal of the aft half of its panel
# (katz1991 Eq. 11.3, walree1999 eq. 2.53).

def parabolic(f, points=401):
    """The parabolic camber line 4 f x (1 - x) with the thickness 4 t x (1 - x) around it
    (t = 0.01), cosine spaced: the formula of `hydrosandbox.validation.wings._cambered`, with
    more points, so that the linear interpolation of the camber is not the limit."""
    x = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, points)))
    shape = 4.0 * x * (1.0 - x)
    upper = np.column_stack((x, f * shape + 0.005 * shape))
    lower = np.column_stack((x, f * shape - 0.005 * shape))
    return hs.Airfoil.from_points(f"parabolic {f}", np.vstack((upper[::-1], lower[1:])))


def panel_normals(lat, part):
    """The unit diagonal normal of each whole panel, turned to the upper side: the stage 1 rule."""
    n = lat.nodes
    normals = np.cross(n[1:, 1:] - n[:-1, :-1], n[1:, :-1] - n[:-1, 1:])
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    upper = mean_surface(part, lat.eta, lat.x_over_c)[1]
    upper = 0.5 * (upper[:-1] + upper[1:])[:, None, :]
    return normals * np.where(np.sum(normals * upper, -1, keepdims=True) < 0.0, -1.0, 1.0), upper


def angle(a, b):
    return np.arccos(np.clip(np.sum(a * b, -1), -1.0, 1.0))


F = 0.025


@pytest.mark.parametrize("n", [2, 3, 4])
def test_normal_of_a_parabolic_camber_line_has_the_slope_at_the_collocation_point(n):
    af = parabolic(F)
    lat = lattice(flat(airfoils=(af, af)), hs.PartPlan(chordwise=n))
    xi = lat.x_over_c
    # The chord goes along -x and the camber goes to -z (the upper side), so a node is at
    # (x_le - c xi, y, 0.45 - c 4 f xi (1 - xi)). The tangent along the chord is
    # (-1, 0, -4 f (1 - 2 xi)), and the unit normal on the upper side (-z) is
    # (s, 0, -1) / sqrt(1 + s^2) with s = +4 f (1 - 2 xi): near the leading edge the camber
    # line rises aft, so its normal leans forward (+x).
    assert np.allclose(lat.nodes[0, :, 0], lat.nodes[0, 0, 0] - 0.10 * xi)
    assert np.allclose(lat.nodes[0, :, 2], 0.45 - 0.10 * 4 * F * xi * (1 - xi), atol=1e-7)
    x_c = xi[:-1] + 0.75 * np.diff(xi)
    s = 4 * F * (1 - 2 * x_c)
    exact = np.stack((s, np.zeros_like(s), -np.ones_like(s)), -1) / np.sqrt(1 + s * s)[:, None]
    assert np.allclose(lat.normals, np.broadcast_to(exact, lat.normals.shape), atol=2e-5)


def test_flat_panel_normal_is_not_the_normal_of_a_cambered_ring():
    af = parabolic(F)
    part = flat(airfoils=(af, af))
    lat = lattice(part, hs.PartPlan(chordwise=2))
    whole = panel_normals(lat, part)[0]
    assert np.isclose(angle(lat.normals[0, 0], whole[0, 0]), 2 * F / 2, rtol=0.05)


def test_normals_of_a_flat_twisted_tapered_part_are_unit_and_on_the_upper_side():
    sections = (hs.Section((0.0, -0.4, 0.45), 0.20, AF, twist_rad=0.0),
                hs.Section((0.0, 0.4, 0.45), 0.10, AF, twist_rad=np.radians(5.0)))
    part = hs.Foil("twisted", sections=sections)
    lat = lattice(part, hs.PartPlan(chordwise=4))
    whole, upper = panel_normals(lat, part)
    assert np.allclose(np.linalg.norm(lat.normals, axis=-1), 1.0, rtol=0.0, atol=1e-12)
    assert (np.sum(lat.normals * upper, -1) > 0).all()
    # The surface is ruled, not flat: the aft half and the whole panel do not have one normal.
    assert (angle(lat.normals, whole) < 0.01).all()


def test_normals_of_a_flat_untwisted_part_do_not_change():
    lat = lattice(P.front_strut, hs.PartPlan(chordwise=4))
    whole = panel_normals(lat, P.front_strut)[0]
    assert np.allclose(lat.normals, whole, rtol=0.0, atol=1e-12)


def aft_half_normals(lat, part):
    """The rule of item 1b written out again: the unit diagonal normal of the quadrilateral on
    the mean surface at the middle and at the aft edge of each panel, on the upper side."""
    half = mean_surface(part, lat.eta, 0.5 * (lat.x_over_c[:-1] + lat.x_over_c[1:]))[0]
    n = lat.nodes
    normals = np.cross(n[1:, 1:] - half[:-1], half[1:] - n[:-1, 1:])
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    upper = mean_surface(part, lat.eta, lat.x_over_c)[1]
    upper = 0.5 * (upper[:-1] + upper[1:])[:, None, :]
    return normals * np.where(np.sum(normals * upper, -1, keepdims=True) < 0.0, -1.0, 1.0), upper


def test_normals_on_the_two_sides_of_a_flap_hinge_follow_the_aft_half_rule():
    af = parabolic(F)
    flap = hs.Flap(SERVO.angle, hinge_x_over_c=0.7, eta_from=0.0, eta_to=1.0)
    part = flat(airfoils=(af, af), flaps=(flap,))
    lat = lattice(part, hs.PartPlan(chordwise=5))
    h = lat.hinge_index
    assert lat.x_over_c[h] == 0.7 and 0 < h < 5
    expected, upper = aft_half_normals(lat, part)
    fore, aft = lat.normals[:, h - 1], lat.normals[:, h]       # the rings in front of and behind the hinge
    assert np.allclose(fore, expected[:, h - 1], rtol=0.0, atol=1e-12)
    assert np.allclose(aft, expected[:, h], rtol=0.0, atol=1e-12)
    # The slope at each collocation point: s = 4 f (1 - 2 x_c) (see the test above).
    x_c = lat.x_over_c[:-1] + 0.75 * np.diff(lat.x_over_c)
    s = 4 * F * (1 - 2 * x_c[[h - 1, h]])
    assert np.allclose(fore[:, 0], s[0] / np.sqrt(1 + s[0] ** 2), atol=2e-5)
    assert np.allclose(aft[:, 0], s[1] / np.sqrt(1 + s[1] ** 2), atol=2e-5)
    assert (np.sum(lat.normals * upper, -1) > 0).all()


def test_normals_on_the_two_sides_of_a_bend_are_unit_and_on_the_upper_side():
    af = parabolic(F)
    kink = (hs.Section((0.0, -0.4, 0.45), 0.10, af), hs.Section((0.0, 0.0, 0.45), 0.10, af),
            hs.Section((0.0, 0.3, 0.15), 0.10, af))              # 45 degrees up at y = 0
    part = hs.Foil("kinked", sections=kink)
    lat = lattice(part, hs.PartPlan(chordwise=4))
    bend = int(np.argmin(np.abs(lat.eta - 0.4 / (0.4 + 0.3 * np.sqrt(2.0)))))
    assert np.isclose(lat.nodes[bend, 0, 1], 0.0, atol=1e-12)  # the bend is a ring edge
    expected, upper = aft_half_normals(lat, part)
    assert np.allclose(lat.normals, expected, rtol=0.0, atol=1e-12)
    assert np.allclose(np.linalg.norm(lat.normals, axis=-1), 1.0, rtol=0.0, atol=1e-12)
    assert (np.sum(lat.normals * upper, -1) > 0).all()
    inboard, outboard = lat.normals[bend - 1], lat.normals[bend]
    assert (inboard[:, 2] < -0.99).all()                        # the flat half: up is -z
    assert np.allclose(outboard[:, 1] / outboard[:, 2], 1.0, atol=1e-3)  # the 45-degree half: (0, -1, -1) / sqrt 2


# Design 19.11, item 1a: strips of one width in each segment, with a free tip width of
# `tip_inset` strips at each free tip (walree1999 §2.5, after Hough 1976).

def test_one_segment_two_free_tips():
    part = flat(y=(-0.5, 0.5))                                  # span 1.0 m, chord 0.1 m
    # 4 rings of 0.025 m along the chord; aspect 5: widest strip 0.125 m. 8 strips: 1 / 8.5 m.
    lat = lattice(part, hs.PartPlan(chordwise=4, max_ring_aspect=5.0, least_strips=1))
    assert np.allclose(lat.eta, (0.25 + np.arange(9)) / 8.5, rtol=0.0, atol=1e-12)
    assert np.allclose(np.diff(lat.nodes[:, 0, 1]), 1.0 / 8.5, rtol=0.0, atol=1e-12)
    assert np.isclose(lat.nodes[0, 0, 1] - (-0.5), 0.25 / 8.5, rtol=0.0, atol=1e-12)
    assert np.isclose(0.5 - lat.nodes[-1, 0, 1], 0.25 / 8.5, rtol=0.0, atol=1e-12)


def test_one_strip_two_free_tips():
    lat = lattice(flat(y=(-0.5, 0.5)), hs.PartPlan(chordwise=4, max_ring_aspect=100.0, least_strips=1))
    assert np.allclose(lat.eta, [0.25 / 1.5, 1.25 / 1.5], rtol=0.0, atol=1e-12)


def test_tip_inset_zero_gives_equal_strips_to_the_tips():
    lat = lattice(flat(y=(-0.5, 0.5)), hs.PartPlan(chordwise=4, max_ring_aspect=5.0, tip_inset=0.0,
                                                          least_strips=1))
    assert np.allclose(lat.eta, np.linspace(0.0, 1.0, 9), rtol=0.0, atol=1e-12)


def test_three_segments():
    # Junctions at the two inner sections: hard points (design 19.13, item 1).
    sections = tuple(hs.Section((0.0, y, 0.45), 0.10, AF) for y in (0.0, 0.2, 0.7, 1.0))
    lat = lattice(hs.Foil("three", sections=sections), hs.PartPlan(chordwise=4, least_strips=1),
                  junctions=(0.2, 0.7))                        # widest 0.1 m
    y = lat.nodes[:, 0, 1]
    assert np.isclose(y, 0.2, rtol=0.0, atol=1e-12).sum() == 1
    assert np.isclose(y, 0.7, rtol=0.0, atol=1e-12).sum() == 1
    first, middle, last = y[y <= 0.2 + 1e-12], y[(y >= 0.2 - 1e-12) & (y <= 0.7 + 1e-12)], y[y >= 0.7 - 1e-12]
    # Middle (0.5 m, no free tip): 5 strips of 0.1 m. First (0.2 m, one free tip): 0.2 / 2.25 m
    # (2 strips; 1 strip gives 0.2 / 1.25 = 0.16 m). Last (0.3 m): 0.3 / 3.25 m (2 gives 0.109 m).
    assert np.allclose(np.diff(middle), 0.5 / 5, rtol=0.0, atol=1e-12)
    assert np.allclose(np.diff(first), 0.2 / 2.25, rtol=0.0, atol=1e-12) and first.size == 3
    assert np.allclose(np.diff(last), 0.3 / 3.25, rtol=0.0, atol=1e-12) and last.size == 4
    assert np.isclose(first[0], 0.25 * 0.2 / 2.25, rtol=0.0, atol=1e-12)
    assert np.isclose(1.0 - last[-1], 0.25 * 0.3 / 3.25, rtol=0.0, atol=1e-12)
    assert np.allclose(lat.eta * 1.0, y, rtol=0.0, atol=1e-12)  # a straight part: eta is y over 1 m


def test_flap_to_the_tip():
    flap = hs.Flap(SERVO.angle, hinge_x_over_c=0.7, eta_from=0.5, eta_to=1.0)
    lat = lattice(flat(flaps=(flap,)), hs.PartPlan(chordwise=5))
    assert 0.0 < lat.eta[0] and lat.eta[-1] < 1.0 and np.isclose(lat.eta, 0.5, rtol=0.0, atol=1e-12).any()
    mid = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    aft = 0.5 * (lat.x_over_c[:-1] + lat.x_over_c[1:]) > 0.7
    assert (lat.flap[np.ix_(mid > 0.5, aft)] == 0).all() and (mid > 0.5)[-1]
    assert (lat.flap[mid < 0.5] == -1).all() and (lat.flap[:, ~aft] == -1).all()


@pytest.mark.parametrize("aspect", [0.7, 1.3, 2.0, 3.1, 4.6])
def test_strip_count_is_the_smallest_within_the_aspect_limit(aspect):
    sections = tuple(hs.Section((0.0, y, 0.45), 0.10, AF) for y in (-0.5, 0.1, 0.5))
    lat = lattice(hs.Foil("two", sections=sections),
                  hs.PartPlan(chordwise=4, max_ring_aspect=aspect, least_strips=1), junctions=(0.6,))
    widest = aspect * 0.10 / 4
    y = lat.nodes[:, 0, 1]
    assert np.diff(y).max() <= widest * (1.0 + 1e-12)
    for length, inside in ((0.6, y <= 0.1 + 1e-12), (0.4, y >= 0.1 - 1e-12)):
        count = int(np.sum(inside)) - 1                              # the strips of the segment
        assert np.allclose(np.diff(y[inside]), length / (count + 0.25), rtol=0.0, atol=1e-12)
        assert count == 1 or length / (count - 1 + 0.25) > widest      # one strip less is too wide


# Design 19.13, items 1 to 4: ring edges at the hard points only, strips of one width between two
# hard points, the least strip count, the free tip width and the short end segment. The expected
# stations come from the formulas of design 19.13: a segment of length L with t free tips has the
# smallest count n, 1 or more, with w = L / (n + t * tip_inset) not wider than the strip limit;
# the strip limit is min(max_ring_aspect x mean ring chord, span length / least_strips).


def straight(y=(-0.5, 0.5), flaps=(), x=None):
    """A straight foil along y, chord 0.1 m, sections at `y` (leading edges at `x`, 0 by
    default): span 1.0 m for the default `y`."""
    x = (0.0,) * len(y) if x is None else x
    return hs.Foil("straight", sections=tuple(hs.Section((x_m, y_m, 0.45), 0.10, AF)
                                              for x_m, y_m in zip(x, y, strict=True)), flaps=flaps)


def count(length, free, limit):
    """The smallest strip count n, 1 or more, with length / (n + free) <= limit."""
    n = 1
    while length / (n + free) > limit * (1.0 + 1e-12):
        n += 1
    return n


def stations(start, end, n, fore=0.0, aft=0.0):
    """The ring edges of a segment: n strips of one width, `fore` and `aft` free tip widths (in
    strip widths) at its two ends."""
    return start + (end - start) * (fore + np.arange(n + 1)) / (n + fore + aft)


def layout(*segments):
    """The stations of several segments, each `(start, end, n, fore, aft)`, joined."""
    parts = [stations(*segment) for segment in segments]
    return np.concatenate([parts[0]] + [part[1:] for part in parts[1:]])


def a_flap(eta_from, eta_to):
    return hs.Flap(SERVO.angle, hinge_x_over_c=0.75, eta_from=eta_from, eta_to=eta_to)


RING_CHORD = 0.10 / 4                                           # chordwise=4
LEAST_WIDTH = MIN_WIDTH_FRACTION * RING_CHORD


def test_sections_are_not_ring_edges():
    part = straight(y=(-0.5, -0.2, 0.1, 0.5))
    lat = lattice(part, hs.PartPlan(chordwise=4, max_ring_aspect=100.0, least_strips=8))
    limit = min(100.0 * RING_CHORD, 1.0 / 8)
    n = count(1.0, 0.5, limit)
    assert n == 8
    assert np.allclose(lat.eta, (0.25 + np.arange(9)) / 8.5, rtol=0.0, atol=1e-12)
    assert np.allclose(lat.eta, stations(0.0, 1.0, n, 0.25, 0.25), rtol=0.0, atol=1e-12)
    for value in (0.3, 0.6):                                    # the two inner section stations
        assert np.min(np.abs(lat.eta - value)) > 1e-3


def test_the_least_strip_count_sets_the_strip_limit():
    lat = lattice(straight(), hs.PartPlan(chordwise=4))         # least_strips 16: limit 1 / 16 m
    assert count(1.0, 0.5, min(4.0 * RING_CHORD, 1.0 / 16)) == 16
    assert np.allclose(lat.eta, (0.25 + np.arange(17)) / 16.5, rtol=0.0, atol=1e-12)
    lat = lattice(straight(), hs.PartPlan(chordwise=4, max_ring_aspect=4.0, least_strips=1))
    assert count(1.0, 0.5, 4.0 * RING_CHORD) == 10              # w = 1 / 10.5 <= 0.1 m
    assert np.allclose(lat.eta, (0.25 + np.arange(11)) / 10.5, rtol=0.0, atol=1e-12)


def test_a_flap_end_is_a_ring_edge_and_each_segment_has_one_width():
    lat = lattice(straight(flaps=(a_flap(0.3, 0.7),)), hs.PartPlan(chordwise=4))
    limit = min(4.0 * RING_CHORD, 1.0 / 16)
    n_end, n_mid = count(0.3, 0.25, limit), count(0.4, 0.0, limit)
    expected = layout((0.0, 0.3, n_end, 0.25, 0.0), (0.3, 0.7, n_mid, 0.0, 0.0),
                      (0.7, 1.0, n_end, 0.0, 0.25))
    assert np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12)
    assert 0.3 in lat.eta and 0.7 in lat.eta                    # exactly on the flap ends
    mid = 0.5 * (lat.eta[:-1] + lat.eta[1:])
    inside = (mid > 0.3) & (mid < 0.7)
    assert inside.sum() == n_mid
    assert (lat.flap[inside, lat.hinge_index:] == 0).all() and (lat.flap[~inside] == -1).all()


def test_a_junction_is_a_ring_edge():
    plan = hs.PartPlan(chordwise=4)
    limit = min(4.0 * RING_CHORD, 1.0 / 16)
    lat = lattice(straight(), plan, junctions=(0.3,))
    expected = layout((0.0, 0.3, count(0.3, 0.25, limit), 0.25, 0.0),
                      (0.3, 1.0, count(0.7, 0.25, limit), 0.0, 0.25))
    assert np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12) and 0.3 in lat.eta
    plain = lattice(straight(), plan).eta
    for ends in ((0.0,), (1.0,), (0.0, 1.0)):                   # an end is a hard point already
        assert np.array_equal(lattice(straight(), plan, junctions=ends).eta, plain)
    flapped = straight(flaps=(a_flap(0.3, 0.7),))
    with_flap = lattice(flapped, plan).eta
    near = lattice(flapped, plan, junctions=(0.3 + 0.5 * SAME_ETA, 0.7 - 0.5 * SAME_ETA)).eta
    assert np.array_equal(near, with_flap)                      # one hard point, not two


@pytest.mark.parametrize("bad", [-0.1, 1.5, float("nan"), float("inf")])
def test_a_junction_outside_0_to_1_or_not_finite_is_refused(bad):
    with pytest.raises(InvalidDefinition, match="junctions.*test_lattice.py") as caught:
        lattice(straight(), hs.PartPlan(chordwise=4), junctions=(0.5, bad))
    assert caught.value.data["field"] == "junctions"


def swept(turn_deg):
    """A wing with its root section at y = 0 and its tips 0.5 m out: the sweep turns the
    leading-edge line by `turn_deg` at the root (the two halves are swept back by half of it)."""
    back = 0.5 * np.tan(np.radians(0.5 * turn_deg))
    return straight(y=(-0.5, 0.0, 0.5), x=(-back, 0.0, -back))


@pytest.mark.parametrize("turn_deg", [29.0, 31.0])
def test_a_kink_above_30_degrees_is_a_ring_edge(turn_deg):
    assert KINK_RAD == pytest.approx(np.radians(30.0), abs=0.0)
    part = swept(turn_deg)
    half_m = 0.5 / np.cos(np.radians(0.5 * turn_deg))
    plan = hs.PartPlan(chordwise=4, max_ring_aspect=100.0, least_strips=5)
    limit = 2.0 * half_m / 5                                    # 5 strips asked by the limits
    assert count(2.0 * half_m, 0.5, limit) == 5
    lat = lattice(part, plan)
    if turn_deg > 30.0:
        assert hard_points(part, (), ()) == (0.0, 0.5, 1.0)
        n = count(half_m, 0.25, limit)
        expected = layout((0.0, 0.5, n, 0.25, 0.0), (0.5, 1.0, n, 0.0, 0.25))
        assert 0.5 in lat.eta
    else:
        assert hard_points(part, (), ()) == (0.0, 1.0)
        expected = stations(0.0, 1.0, 5, 0.25, 0.25)           # an odd count: 0.5 is not a station
        assert np.min(np.abs(lat.eta - 0.5)) > 0.05
    assert np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12)


LIMIT_ONE = 4.0 * RING_CHORD                                    # least_strips 1, max_ring_aspect 4
ONE = hs.PartPlan(chordwise=4, max_ring_aspect=4.0, least_strips=1)


def short_end_kept():
    """Flap from 0.04 to 0.5: the end segment 0 to 0.04 is shorter than 1.25 strips of the next
    segment, so its free tip width is 0.25 strips of the next segment and it is one strip."""
    w_next = 0.46 / count(0.46, 0.0, LIMIT_ONE)
    assert 0.04 < 1.25 * w_next and 0.04 - 0.25 * w_next >= LEAST_WIDTH
    return np.concatenate(([0.25 * w_next], layout((0.04, 0.5, count(0.46, 0.0, LIMIT_ONE), 0.0, 0.0),
                                                   (0.5, 1.0, count(0.5, 0.25, LIMIT_ONE), 0.0, 0.25))))


def short_end_left_out():
    """Flap from 0.02 to 0.5: the rest of the end segment (0.02 less 0.25 strips of the next
    segment) is narrower than the least ring width, so 0.02 is left out: one segment 0 to 0.5."""
    w_next = 0.48 / count(0.48, 0.0, LIMIT_ONE)
    assert 0.02 - 0.25 * w_next < LEAST_WIDTH
    n = count(0.5, 0.25, LIMIT_ONE)
    return layout((0.0, 0.5, n, 0.25, 0.0), (0.5, 1.0, n, 0.0, 0.25))


def test_a_short_end_segment_takes_the_free_tip_width_of_the_next_segment():
    lat = lattice(straight(flaps=(a_flap(0.04, 0.5),)), ONE)
    expected = short_end_kept()
    assert np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12)
    assert lat.eta[1] == 0.04
    assert (lat.flap[0] == -1).all() and (lat.flap[1, lat.hinge_index:] == 0).all()


def test_a_short_end_segment_narrower_than_the_least_ring_is_left_out():
    lat = lattice(straight(flaps=(a_flap(0.02, 0.5),)), ONE)
    assert np.allclose(lat.eta, short_end_left_out(), rtol=0.0, atol=1e-12)
    assert np.min(np.abs(lat.eta - 0.02)) > 1e-3
    assert (lat.flap[0, lat.hinge_index:] == 0).all()          # the first strip is a flap strip
    assert hard_points(straight(flaps=(a_flap(0.02, 0.5),)), (a_flap(0.02, 0.5),), ()) == (0.0, 0.02, 0.5, 1.0)


def test_the_short_end_rule_at_the_other_end_and_on_a_part_listed_from_starboard_to_port():
    kept = lattice(straight(flaps=(a_flap(0.5, 0.96),)), ONE)
    assert np.allclose(kept.eta, 1.0 - short_end_kept()[::-1], rtol=0.0, atol=1e-12)
    assert kept.eta[-2] == 0.96
    left_out = lattice(straight(flaps=(a_flap(0.5, 0.98),)), ONE)
    assert np.allclose(left_out.eta, 1.0 - short_end_left_out()[::-1], rtol=0.0, atol=1e-12)
    assert (left_out.flap[-1, left_out.hinge_index:] == 0).all()
    for flap, expected in ((a_flap(0.04, 0.5), short_end_kept()), (a_flap(0.02, 0.5), short_end_left_out())):
        port_first = lattice(straight(flaps=(flap,)), ONE)
        starboard_first = lattice(straight(y=(0.5, -0.5), flaps=(flap,)), ONE)
        assert np.allclose(starboard_first.eta, expected, rtol=0.0, atol=1e-12)
        assert np.allclose(starboard_first.nodes[:, 0, 1], -port_first.nodes[:, 0, 1], rtol=0.0, atol=1e-12)


# Fix round 1 of the review of task 2: the short end rule tests the two ends against the same
# layout, so the layout does not depend on the order of the sections.

def test_the_short_end_rule_gives_a_symmetric_part_symmetric_stations():
    # At each end the flap end is 0.021666 from the tip. Before the fix the first end left out its
    # flap end and the last end, tested against the new layout, kept its flap end.
    a = 0.021666
    lat = lattice(straight(flaps=(a_flap(a, 1.0 - a),)), hs.PartPlan(chordwise=4, max_ring_aspect=3.1897, least_strips=1))
    assert np.allclose(lat.eta, 1.0 - lat.eta[::-1], rtol=0.0, atol=1e-12)


# Design 19.13, items 2 and 4, and `WIDTH_TOLERANCE`: at an exact tie the two end segments of a
# symmetric part differ by round-off (`a` against `1 - (1 - a)`). A width within the tolerance of
# a strip limit, or of the end segment limit of the short end rule, is at the limit; a rest within
# the tolerance above the least width is too narrow.

@pytest.mark.parametrize("least_strips", [1, 4, 8, 16])
@pytest.mark.parametrize("a, aspect", [(0.037500000000000006, 1.2), (0.05, 1.6)])  # a: 0.0375 + 1 ulp
def test_a_tie_at_a_limit_gives_symmetric_and_mirrored_stations(a, aspect, least_strips):
    plan = hs.PartPlan(chordwise=4, max_ring_aspect=aspect, least_strips=least_strips)
    lat = lattice(straight(flaps=(a_flap(a, 1.0 - a),)), plan)
    assert np.allclose(lat.eta, 1.0 - lat.eta[::-1], rtol=0.0, atol=1e-12)
    other = lattice(straight(y=(0.5, -0.5), flaps=(a_flap(a, 1.0 - a),)), plan)
    assert np.allclose(lat.eta, 1.0 - other.eta[::-1], rtol=0.0, atol=1e-12)
    # Flap ends a and 1.1 a from the two tips, and the same part listed from starboard to port.
    one = lattice(straight(flaps=(a_flap(a, 1.0 - 1.1 * a),)), plan)
    two = lattice(straight(y=(0.5, -0.5), flaps=(a_flap(1.1 * a, 1.0 - a),)), plan)
    assert one.eta.size == two.eta.size
    assert np.allclose(one.eta, 1.0 - two.eta[::-1], rtol=0.0, atol=1e-12)


def nudged(value, ulps):
    """`value` moved by `ulps` units in the last place (down when `ulps` is below 0)."""
    for _ in range(abs(ulps)):
        value = float(np.nextafter(value, 1.0 if ulps > 0 else 0.0))
    return value


def test_a_rest_at_the_least_width_is_left_out_and_the_gate_passes():
    # Span 1 m, ring chord 0.025 m, least_strips 16: the next segment has strips of 1/16.5 m and
    # the rest of the end segment a - 0.25/16.5 is the least width 0.0025 m at this a. The rest is
    # left out (one segment of 16 strips) at the tie and within -+ 4 ulps of it, so each kept rest
    # is wider than the least width by more than the round-off of the gate measure.
    plan = hs.PartPlan(chordwise=4, max_ring_aspect=100.0, least_strips=16)
    tie = (LEAST_WIDTH * 16 + 0.25) / 16.5
    expected = stations(0.0, 1.0, 16, 0.25, 0.25)
    for ulps in range(-4, 5):
        a = nudged(tie, ulps)
        foil = hs.Foil("foil", sections=straight().sections,
                       flaps=(hs.Flap(SMALL_SERVO.angle, hinge_x_over_c=0.75, eta_from=a, eta_to=1.0 - a),))
        lat = lattice(foil, plan)
        assert lat.eta.size == 17 and np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12), ulps
        vessel = small(foil=foil, servo=SMALL_SERVO)
        mesh_plan = hs.MeshPlan(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                                plans=(("foil", plan),))
        gate = [g for g in hs.mesh_unchecked(vessel, mesh_plan).report.results if g.name == "ring_min_width"]
        assert len(gate) == 1 and gate[0].passed, (ulps, gate)


def test_the_short_end_rule_compares_within_the_width_tolerance():
    # The two comparisons of `_short_ends` (design 19.13, item 4) with `WIDTH_TOLERANCE` 1e-9.
    # Segments in eta of a span of 1 m: an end segment [0, length] and the next one of width 0.1.
    inset, next_m, least_m = 0.25, 0.1, 0.0025

    def rule(length):
        segments = [(0.0, length, inset, 0.0), (length, 1.0 - length, 0.0, 0.0), (1.0 - length, 1.0, 0.0, inset)]
        return _short_ends(segments, [length, next_m, length], 1.0, inset, least_m)

    assert WIDTH_TOLERANCE == 1e-9
    # Not short: the end segment is within the tolerance below (1 + inset) strips of the next one.
    assert rule((1.0 + inset) * next_m * (1.0 - 5e-10)) == ((False, False), set())
    # A rest within the tolerance above the least width is left out; a wider rest is kept.
    assert rule(inset * next_m + least_m * (1.0 + 5e-10)) == ((False, False), {1, 2})
    assert rule(inset * next_m + least_m * (1.0 + 5e-9)) == ((True, True), set())


def test_the_short_end_rule_gives_a_part_listed_in_the_other_order_the_mirrored_stations():
    # Flap ends 0.01 and 0.011 from the two tips; the same part listed from starboard to port.
    plan = hs.PartPlan(chordwise=4, max_ring_aspect=1.4, least_strips=1)
    port_first = lattice(straight(flaps=(a_flap(0.01, 1.0 - 0.011),)), plan)
    starboard_first = lattice(straight(y=(0.5, -0.5), flaps=(a_flap(0.011, 1.0 - 0.01),)), plan)
    assert port_first.eta.size == starboard_first.eta.size
    assert np.allclose(port_first.eta, 1.0 - starboard_first.eta[::-1], rtol=0.0, atol=1e-12)
    assert np.allclose(port_first.nodes[:, 0, 1], starboard_first.nodes[::-1, 0, 1], rtol=0.0, atol=1e-12)


def test_no_short_end_rule_with_no_free_tip_width():
    part = straight(flaps=(a_flap(0.02, 0.5),))
    lat = lattice(part, hs.PartPlan(chordwise=4, max_ring_aspect=4.0, tip_inset=0.0, least_strips=1))
    assert lat.eta[0] == 0.0 and lat.eta[1] == 0.02
    expected = layout((0.0, 0.02, 1, 0.0, 0.0), (0.02, 0.5, count(0.48, 0.0, LIMIT_ONE), 0.0, 0.0),
                      (0.5, 1.0, count(0.5, 0.0, LIMIT_ONE), 0.0, 0.0))
    assert np.allclose(lat.eta, expected, rtol=0.0, atol=1e-12)


def test_a_flap_that_gets_no_strip_is_refused():
    part = straight(flaps=(a_flap(0.0, 0.01),))
    # 0.01 is left out (0.01 m is less than 0.25 strips of the next segment): one segment.
    w = 1.0 / (count(1.0, 0.5, 1.0 / 16) + 0.5)
    with pytest.raises(InvalidDefinition, match=r"flap 0 \(eta 0 to 0\.01\) gets no strip.*test_lattice.py") as caught:
        lattice(part, hs.PartPlan(chordwise=4))
    text = caught.value.message
    assert f"the free tip width at eta 0 is {0.25 * w:.3g} m" in text and caught.value.data["field"] == "flaps"
    assert "left out the hard point(s) at eta 0.01" in text


def test_more_strips_than_the_strip_limit_by_the_least_strip_count_are_refused():
    with pytest.raises(InvalidDefinition, match=r"the limit is 2000 strips.*least_strips") as caught:
        lattice(straight(), hs.PartPlan(chordwise=4, least_strips=STRIP_LIMIT + 1))
    assert caught.value.data["limit"] == STRIP_LIMIT
