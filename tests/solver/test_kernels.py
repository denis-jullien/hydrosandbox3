import importlib

import numpy as np
import pytest
from helpers import plate as _plate

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import (
    PAIRS_PER_CHUNK,
    assemble,
    induced_velocity,
    ring_velocity,
    segment_velocity,
    solve_steady,
    straight_wake,
)


def test_long_segment_gives_the_line_vortex_velocity():
    # an infinite line vortex: |v| = gamma / (2 pi r), katz1991 Eq. 2.70 (3.8 in 2-D form)
    start, end = np.array([[0.0, -1e4, 0.0]]), np.array([[0.0, 1e4, 0.0]])
    v = segment_velocity(np.array([[0.3, 0.0, 0.0]]), start, end)[0, 0]
    assert np.linalg.norm(v) == pytest.approx(1.0 / (2.0 * np.pi * 0.3), rel=1e-7)
    assert abs(v[0]) < 1e-15 and abs(v[1]) < 1e-15


def test_square_ring_centre_velocity():
    # four segments of side a seen from the centre: |v| = 2 sqrt(2) gamma / (pi a)
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    v = ring_velocity(np.array([[-a / 2, a / 2, 0.0]]), ring)[0, 0]
    assert np.linalg.norm(v) == pytest.approx(2.0 * np.sqrt(2.0) / (np.pi * a), rel=1e-12)


def test_positive_gamma_induces_downwash_behind_the_leading_segment():
    # a ring in the plane z = 0, leading segment first along +y, body z down: positive gamma
    # (lift toward -z) gives a velocity toward +z (down) at the ring centre.
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    assert ring_velocity(np.array([[-a / 2, a / 2, 0.0]]), ring)[0, 0, 2] > 0.0


def test_a_point_on_a_segment_line_gets_no_velocity_from_it():
    v = segment_velocity(np.array([[0.0, 0.5, 0.0], [0.0, 2.0, 0.0]]),
                         np.array([[0.0, 0.0, 0.0]]), np.array([[0.0, 1.0, 0.0]]))
    assert np.all(v == 0.0) and np.all(np.isfinite(v))


def test_induced_velocity_is_the_sum_of_ring_velocity_over_chunks():
    # more than one chunk, a point at a corner and a point on the line of a segment
    rng = np.random.default_rng(5)
    rings = 2 * PAIRS_PER_CHUNK // 40 + 7
    corners = rng.uniform(-1.0, 1.0, (rings, 4, 3))
    points = rng.uniform(-1.0, 1.0, (40, 3))
    points[0] = corners[3, 2]
    points[1] = 0.3 * corners[5, 0] + 0.7 * corners[5, 1]
    gamma = rng.uniform(-1.0, 1.0, rings)
    expected = np.einsum("pqx,q->px", ring_velocity(points, corners), gamma)
    np.testing.assert_allclose(induced_velocity(points, corners, gamma), expected,
                               rtol=0.0, atol=1e-12 * np.abs(expected).max())


def test_induced_velocity_chunks_the_points_too(monkeypatch):
    # with more points than PAIRS_PER_CHUNK: chunks of points and one ring a chunk; each chunk
    # holds at most PAIRS_PER_CHUNK pairs
    kernels = importlib.import_module("hydrosandbox.solver.reference.kernels")
    sizes = []
    real = kernels._ring_sum

    def counted(p, ring, strength, size):
        sizes.append(len(p) * min(size, len(ring)))
        return real(p, ring, strength, size)

    monkeypatch.setattr(kernels, "PAIRS_PER_CHUNK", 7)
    monkeypatch.setattr(kernels, "_ring_sum", counted)
    rng = np.random.default_rng(6)
    corners = rng.uniform(-1.0, 1.0, (5, 4, 3))
    points = rng.uniform(-1.0, 1.0, (40, 3))
    gamma = rng.uniform(-1.0, 1.0, 5)
    expected = np.einsum("pqx,q->px", ring_velocity(points, corners), gamma)
    np.testing.assert_allclose(induced_velocity(points, corners, gamma), expected,
                               rtol=0.0, atol=1e-12 * np.abs(expected).max())
    assert len(sizes) == 6 and max(sizes) <= 7


def test_far_field_of_a_ring_is_a_dipole():
    # at distance d >> a on the axis: |v| = gamma * area / (2 pi d^3)
    a, d = 0.1, 50.0
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    v = ring_velocity(np.array([[-a / 2, a / 2, d]]), ring)[0, 0]
    assert abs(v[2]) == pytest.approx(a * a / (2.0 * np.pi * d**3), rel=1e-4)


def test_two_dimensional_flat_plate_has_the_thin_airfoil_circulation():
    # One strip of aspect ratio 2000, a straight wake of 1e5 chords. The lumped-vortex plate
    # (vortex at the quarter, collocation at three quarters of each panel: katz1991 §9.8,
    # §11.1.1) gives the thin-airfoil circulation pi c U sin(alpha). Finite span of the
    # stand-in: c / b = 5e-4. If one count of rings fails and the others pass, report it.
    for chordwise in (1, 4, 8):
        geo, lay = _plate(aspect_ratio=2000.0, chord_m=0.1, chordwise=chordwise, spanwise=1)
        alpha, speed = np.deg2rad(2.0), 6.0
        onset = np.tile(-speed * np.array([np.cos(alpha), 0.0, np.sin(alpha)]), (len(lay.corners), 1))
        wake = straight_wake(geo, lay.te_ring, np.array([-np.cos(alpha), 0.0, -np.sin(alpha)]), 1e4)
        gamma = solve_steady(geo, lay.te_ring, onset, wake)
        assert gamma[lay.te_ring[0]] == pytest.approx(np.pi * 0.1 * speed * np.sin(alpha), rel=2e-3)
        assert np.all(gamma > 0.0)


def _plate_case(spanwise=1, alpha_deg=2.0, speed=6.0):
    alpha = np.deg2rad(alpha_deg)
    geo, lay = _plate(aspect_ratio=6.0 if spanwise > 1 else 2000.0, chord_m=0.1, chordwise=4,
                      spanwise=spanwise)
    onset = np.tile(-speed * np.array([np.cos(alpha), 0.0, np.sin(alpha)]), (len(lay.corners), 1))
    return geo, lay, onset, np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])


def test_straight_wake_makes_the_direction_a_unit_vector():
    geo, lay, _, direction = _plate_case()
    np.testing.assert_allclose(straight_wake(geo, lay.te_ring, 7.0 * direction, 10.0),
                               straight_wake(geo, lay.te_ring, direction, 10.0), atol=1e-15)
    for bad in (np.zeros(3), np.array([np.nan, 0.0, 0.0]), np.array([np.inf, 0.0, 0.0]),
                np.array([-1.0, 0.0]), np.array([[-1.0, 0.0, 0.0]])):
        with pytest.raises(hs.InvalidGeometry, match="direction"):
            straight_wake(geo, lay.te_ring, bad, 10.0)


def test_steady_solve_adds_each_wake_ring_of_a_repeated_trailing_edge_ring():
    # Two wake rings one after the other on the same trailing-edge ring are the same vortex
    # system as one wake ring of the two lengths: the shared segment cancels.
    geo, lay, onset, direction = _plate_case()
    whole = straight_wake(geo, lay.te_ring, direction, 20.0)
    near = straight_wake(geo, lay.te_ring, direction, 5.0)
    far = whole.copy()
    far[:, :2] = near[:, [3, 2]]
    te = np.concatenate((lay.te_ring, lay.te_ring))
    np.testing.assert_allclose(solve_steady(geo, te, onset, np.concatenate((near, far))),
                               solve_steady(geo, lay.te_ring, onset, whole), rtol=1e-10)


def test_steady_solve_of_a_symmetric_wing_is_symmetric():
    geo, lay, onset, direction = _plate_case(spanwise=12, alpha_deg=4.0)
    gamma = solve_steady(geo, lay.te_ring, onset, straight_wake(geo, lay.te_ring, direction, 1e4))
    by_strip = gamma.reshape(12, 4)                 # strips from -y to +y, leading edge first
    np.testing.assert_allclose(by_strip, by_strip[::-1], rtol=1e-10)
    assert np.all(by_strip[:, -1] > 0.0)
    assert by_strip[6, -1] > by_strip[0, -1]       # more circulation at the root than the tip


def test_flap_angle_changes_the_right_side_only():
    # design 9.1, walree1999 §5.3: a flap turns the kinematic normals, not the matrix. A
    # positive angle moves the trailing edge toward the lower side: more lift circulation.
    vessel = hs.reference_boat()
    plan = hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0,
                                  speed_range_ms=(4.0, 10.0))
    lay = layout(vessel, hs.mesh(vessel, plan))
    flap = vessel.parts.flap_port.angle
    base, turned = lay.geometry(), lay.geometry({flap: 0.1})
    onset = np.tile([-6.0, 0.0, 0.0], (len(lay.corners), 1))
    np.testing.assert_array_equal(assemble(turned.collocation, turned.normals, turned.corners),
                                  assemble(base.collocation, base.normals, base.corners))
    gammas = []
    for geo in (base, turned):
        wake = straight_wake(geo, lay.te_ring, np.array([-1.0, 0.0, 0.0]), 100.0)
        gammas.append(solve_steady(geo, lay.te_ring, onset, wake))
    rows = lay.ring_flap == lay.flap_signals.index(flap)
    flapped = np.unique(lay.ring_strip[rows])
    assert np.all(gammas[1][rows] != gammas[0][rows])
    assert np.all(gammas[1][lay.te_ring[flapped]] > gammas[0][lay.te_ring[flapped]])
