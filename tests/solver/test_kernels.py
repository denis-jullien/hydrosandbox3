import numpy as np
import pytest
from helpers import plate as _plate

from hydrosandbox.solver.reference.kernels import (
    ring_velocity,
    segment_velocity,
    solve_steady,
    straight_wake,
)


def test_long_segment_gives_the_line_vortex_velocity():
    # an infinite line vortex: |v| = gamma / (2 pi r), katz1991 Eq. 2.69 (3.8 in 2-D form)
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
