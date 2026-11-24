import importlib

import numpy as np
import pytest
from helpers import plate as _plate

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout
from hydrosandbox.solver.reference.kernels import (
    PAIRS_PER_CHUNK,
    assemble,
    bound_core,
    induced_velocity,
    march_wake_core,
    ring_velocity,
    segment_velocity,
    solve_steady,
    straight_wake,
    straight_wake_core,
)
from hydrosandbox.solver.reference.wake import StepWake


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

    def counted(p, ring, strength, size, *core):
        sizes.append(len(p) * min(size, len(ring)))
        return real(p, ring, strength, size, *core)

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
        wake = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], np.array([-np.cos(alpha), 0.0, -np.sin(alpha)]), 1e4)
        gamma = solve_steady(geo, lay.te_ring, onset, StepWake(wake))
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
    np.testing.assert_allclose(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], 7.0 * direction, 10.0),
                               straight_wake(geo.corners[lay.te_ring][:, [3, 2]], direction, 10.0), atol=1e-15)
    for bad in (np.zeros(3), np.array([np.nan, 0.0, 0.0]), np.array([np.inf, 0.0, 0.0]),
                np.array([-1.0, 0.0]), np.array([[-1.0, 0.0, 0.0]])):
        with pytest.raises(hs.InvalidGeometry, match="direction"):
            straight_wake(geo.corners[lay.te_ring][:, [3, 2]], bad, 10.0)


def test_steady_solve_adds_each_wake_ring_of_a_repeated_trailing_edge_ring():
    # Two wake rings one after the other on the same trailing-edge ring are the same vortex
    # system as one wake ring of the two lengths: the shared segment cancels.
    geo, lay, onset, direction = _plate_case()
    whole = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], direction, 20.0)
    near = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], direction, 5.0)
    far = whole.copy()
    far[:, :2] = near[:, [3, 2]]
    te = np.concatenate((lay.te_ring, lay.te_ring))
    np.testing.assert_allclose(solve_steady(geo, te, onset, StepWake(np.concatenate((near, far)))),
                               solve_steady(geo, lay.te_ring, onset, StepWake(whole)), rtol=1e-10)


def test_steady_solve_of_a_symmetric_wing_is_symmetric():
    geo, lay, onset, direction = _plate_case(spanwise=12, alpha_deg=4.0)
    wake = StepWake(straight_wake(geo.corners[lay.te_ring][:, [3, 2]], direction, 1e4))
    gamma = solve_steady(geo, lay.te_ring, onset, wake)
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
        wake = straight_wake(geo.corners[lay.te_ring][:, [3, 2]], np.array([-1.0, 0.0, 0.0]), 100.0)
        gammas.append(solve_steady(geo, lay.te_ring, onset, StepWake(wake)))
    rows = lay.ring_flap == lay.flap_signals.index(flap)
    flapped = np.unique(lay.ring_strip[rows])
    assert np.all(gammas[1][rows] != gammas[0][rows])
    assert np.all(gammas[1][lay.te_ring[flapped]] > gammas[0][lay.te_ring[flapped]])


def _random_rings(seed, points=30, rings=20):
    rng = np.random.default_rng(seed)
    return (rng.uniform(-1.0, 1.0, (points, 3)), rng.uniform(-1.0, 1.0, (rings, 4, 3)),
            rng.uniform(-1.0, 1.0, rings), rng)


def test_a_core_of_zero_is_the_law_with_no_core():
    points, corners, gamma, rng = _random_rings(11)
    start, end = corners[:, 0], corners[:, 1]
    np.testing.assert_array_equal(
        segment_velocity(points, start, end, core_m=np.zeros((len(points), len(start)))),
        segment_velocity(points, start, end))
    zero = np.zeros((len(corners), 4))
    point_part = rng.integers(0, 2, len(points))
    ring_part = rng.integers(0, 2, len(corners))
    np.testing.assert_array_equal(
        ring_velocity(points, corners, core_m=zero, point_part=point_part, ring_part=ring_part),
        ring_velocity(points, corners))
    np.testing.assert_array_equal(
        induced_velocity(points, corners, gamma, core_m=zero, point_part=point_part,
                         ring_part=ring_part),
        induced_velocity(points, corners, gamma))


def _line_speed(r, core_m=0.1):
    start, end = np.array([[-1000.0, 0.0, 0.0]]), np.array([[1000.0, 0.0, 0.0]])
    v = segment_velocity(np.array([[0.0, r, 0.0]]), start, end, core_m=core_m)[0, 0]
    return float(np.linalg.norm(v))


def test_the_core_of_a_long_line_is_the_solid_body_core_of_the_source():
    # walree1999 Fig. 5.20: Gamma / (2 pi r) outside the core, 2 r Gamma / (pi d^2) inside it,
    # with the core diameter d = 0.2 (radius 0.1).
    assert _line_speed(0.2) == pytest.approx(1.0 / (2.0 * np.pi * 0.2), rel=1e-6)
    assert _line_speed(0.1) == pytest.approx(1.0 / (2.0 * np.pi * 0.1), rel=1e-6)
    assert _line_speed(0.05) == pytest.approx(2.0 * 0.05 / (np.pi * 0.2**2), rel=1e-6)
    assert _line_speed(0.0) == 0.0
    assert _line_speed(0.1 - 1e-9) == pytest.approx(_line_speed(0.1 + 1e-9), rel=1e-6)


def test_inside_the_core_the_velocity_is_that_of_the_moved_point_times_r_over_rc():
    start, end = np.array([[0.0, 0.0, 0.0]]), np.array([[0.3, 0.0, 0.0]])
    radial = np.array([0.0, 0.6, 0.8])
    for axial in (-0.1, 0.1, 0.4):
        point = np.array([[axial, 0.0, 0.0]]) + 0.02 * radial
        moved = np.array([[axial, 0.0, 0.0]]) + 0.05 * radial
        v = segment_velocity(point, start, end, core_m=0.05)[0, 0]
        expected = 0.02 / 0.05 * segment_velocity(moved, start, end)[0, 0]
        np.testing.assert_allclose(v, expected, rtol=0.0, atol=1e-12)
        assert np.dot(v, expected) > 0.0
        assert np.linalg.norm(np.cross(v, expected)) <= 1e-12 * np.linalg.norm(v) ** 2


def test_a_point_of_the_part_of_the_ring_gets_no_core():
    # The rings are near the points, so that each point is in a core of some segments.
    points, corners, gamma, _ = _random_rings(12, points=40, rings=30)
    core = np.full((len(corners), 4), 0.5)
    ring_part = np.zeros(len(corners), dtype=np.int64)
    point_part = np.where(np.arange(len(points)) % 2 == 0, 0, 1)
    plain = induced_velocity(points, corners, gamma)
    cored = induced_velocity(points, corners, gamma, core_m=core, point_part=point_part,
                             ring_part=ring_part)
    same = point_part == 0
    np.testing.assert_array_equal(cored[same], plain[same])
    assert np.all(np.any(cored[~same] != plain[~same], axis=1))
    by_ring = ring_velocity(points, corners, core_m=core, point_part=point_part,
                            ring_part=ring_part)
    np.testing.assert_array_equal(by_ring[same], ring_velocity(points, corners)[same])
    np.testing.assert_allclose(cored, np.einsum("pqx,q->px", by_ring, gamma), rtol=0.0,
                               atol=1e-12 * np.abs(cored).max())


def test_a_core_keeps_the_chunks_of_induced_velocity(monkeypatch):
    kernels = importlib.import_module("hydrosandbox.solver.reference.kernels")
    points, corners, gamma, _ = _random_rings(13, points=40, rings=5)
    core = np.full((5, 4), 0.5)
    point_part, ring_part = np.arange(40) % 2, np.zeros(5, dtype=np.int64)
    expected = induced_velocity(points, corners, gamma, core_m=core, point_part=point_part,
                                ring_part=ring_part)
    monkeypatch.setattr(kernels, "PAIRS_PER_CHUNK", 7)
    np.testing.assert_allclose(
        induced_velocity(points, corners, gamma, core_m=core, point_part=point_part,
                         ring_part=ring_part),
        expected, rtol=0.0, atol=1e-12 * np.abs(expected).max())


def test_a_point_at_a_corner_or_on_a_line_gives_no_nan_with_a_core():
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    # a corner, a point on segment 0, a point on the line of segment 0 outside it
    points = np.array([[0.0, a, 0.0], [0.0, 0.1, 0.0], [0.0, 0.6, 0.0]])
    start, end = ring[0], np.roll(ring[0], -1, axis=0)
    v = segment_velocity(points, start, end, core_m=0.05)
    assert np.all(np.isfinite(v))
    assert np.all(v[:, 0] == 0.0)
    assert np.all(v[0, 1] == 0.0)
    parts = {"point_part": np.ones(3, dtype=np.int64), "ring_part": np.zeros(1, dtype=np.int64)}
    by_ring = ring_velocity(points, ring, core_m=np.full((1, 4), 0.05), **parts)
    assert np.all(np.isfinite(by_ring))
    total = induced_velocity(points, ring, np.ones(1), core_m=np.full((1, 4), 0.05), **parts)
    np.testing.assert_allclose(total, by_ring[:, 0], rtol=0.0, atol=1e-12)


def test_the_three_core_inputs_come_together():
    points, corners, gamma, _ = _random_rings(14, points=4, rings=3)
    core = np.full((3, 4), 0.1)
    point_part, ring_part = np.zeros(4, dtype=np.int64), np.ones(3, dtype=np.int64)
    for call in (lambda **k: ring_velocity(points, corners, **k),
                 lambda **k: induced_velocity(points, corners, gamma, **k)):
        with pytest.raises(hs.InvalidGeometry, match="point_part"):
            call(core_m=core)
        with pytest.raises(hs.InvalidGeometry, match="core_m"):
            call(point_part=point_part, ring_part=ring_part)
        with pytest.raises(hs.InvalidGeometry, match="core_m"):
            call(core_m=np.full((3, 3), 0.1), point_part=point_part, ring_part=ring_part)
        with pytest.raises(hs.InvalidGeometry, match="point_part"):
            call(core_m=core, point_part=np.zeros(3, dtype=np.int64), ring_part=ring_part)
        with pytest.raises(hs.InvalidGeometry, match="ring_part"):
            call(core_m=core, point_part=point_part, ring_part=np.ones(4, dtype=np.int64))


def _straight_rings(y_edges, length):
    """Wake rings along -x from x = 0, one for each pair of span stations `y_edges`."""
    y = np.asarray(y_edges, dtype=float)
    lead = np.stack([np.stack([np.zeros_like(y), y, np.zeros_like(y)], axis=1)[:-1],
                     np.stack([np.zeros_like(y), y, np.zeros_like(y)], axis=1)[1:]], axis=1)
    aft = lead[:, ::-1] + np.array([-length, 0.0, 0.0])
    return np.concatenate((lead, aft), axis=1)


def test_straight_wake_core_takes_the_smaller_width_on_a_shared_line():
    wake = _straight_rings([0.0, 0.1, 0.4], 10.0)
    third = _straight_rings([1.0, 1.2], 10.0)
    wake = np.concatenate((wake, third))
    strip_part = np.array([0, 0, 1])
    expected = np.array([[0, 0.05, 0, 0.05], [0, 0.15, 0, 0.05], [0, 0.1, 0, 0.1]])
    np.testing.assert_allclose(straight_wake_core(wake, strip_part, 1.0), expected,
                               rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(straight_wake_core(wake, strip_part, 0.5), 0.5 * expected,
                               rtol=1e-12, atol=0.0)
    assert np.all(straight_wake_core(wake, strip_part, 0.0) == 0.0)


def test_march_wake_core_rows():
    row_0 = _straight_rings([0.0, 0.1, 0.4], 0.02)
    row_1 = _straight_rings([0.0, 0.1, 0.4], 0.03) + np.array([-0.02, 0.0, 0.0])
    rows = np.stack((row_0, row_1))
    core = march_wake_core(rows, np.array([0, 0]), 1.0)
    assert core.shape == (2, 2, 4)
    for j in range(2):
        np.testing.assert_allclose(core[j][:, [1, 3]],
                                   straight_wake_core(rows[j], np.array([0, 0]), 1.0)[:, [1, 3]],
                                   rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(core[0, :, 0], 0.0, atol=0.0)
    np.testing.assert_allclose(core[0, :, 2], 0.01, rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(core[1, :, 0], 0.01, rtol=1e-12, atol=0.0)
    np.testing.assert_allclose(core[1, :, 2], 0.015, rtol=1e-12, atol=0.0)


def test_a_wake_ring_of_zero_size_has_no_core():
    row_0 = _straight_rings([0.0, 0.0, 0.3], 0.0)              # strip 0 has width 0
    row_1 = _straight_rings([0.0, 0.0, 0.3], 0.02)
    core = march_wake_core(np.stack((row_0, row_1)), np.array([0, 0]), 1.0)
    assert np.all(np.isfinite(core))
    np.testing.assert_array_equal(core[0, :, 2], 0.0)          # row 0 has length 0
    np.testing.assert_array_equal(core[1, :, 0], 0.0)          # shared with row 0
    np.testing.assert_array_equal(core[:, 0, 1], 0.0)          # trailing lines of strip 0
    np.testing.assert_array_equal(core[:, 0, 3], 0.0)
    np.testing.assert_array_equal(core[:, 1, 3], 0.0)          # shared with strip 0
    straight = straight_wake_core(row_1, np.array([0, 0]), 1.0)
    assert np.all(np.isfinite(straight)) and np.all(straight[0] == 0.0)


def test_a_negative_radius_gives_no_core():
    points, corners, gamma, _ = _random_rings(15)
    start, end = corners[:, 0], corners[:, 1]
    np.testing.assert_array_equal(
        segment_velocity(points, start, end, core_m=np.full((len(points), len(start)), -0.5)),
        segment_velocity(points, start, end))
    parts = {"point_part": np.ones(len(points), dtype=np.int64),
             "ring_part": np.zeros(len(corners), dtype=np.int64)}
    np.testing.assert_array_equal(
        induced_velocity(points, corners, gamma, core_m=np.full((len(corners), 4), -0.5), **parts),
        induced_velocity(points, corners, gamma))


def test_radii_below_each_distance_to_a_line_give_the_floats_of_no_core():
    points, corners, gamma, _ = _random_rings(16, points=50, rings=40)
    start = corners.reshape(-1, 3)
    end = np.roll(corners, -1, axis=1).reshape(-1, 3)
    r1, r0 = points[:, None] - start[None], (end - start)[None]
    distance = np.linalg.norm(np.cross(r1, r0), axis=-1) / np.linalg.norm(r0, axis=-1)
    smallest = distance.reshape(len(points), len(corners), 4).min(axis=0)
    core = 0.5 * smallest                                  # above 0, below each distance
    assert np.all(core > 0.0)
    parts = {"point_part": np.ones(len(points), dtype=np.int64),
             "ring_part": np.zeros(len(corners), dtype=np.int64)}
    assert np.array_equal(induced_velocity(points, corners, gamma, core_m=core, **parts),
                          induced_velocity(points, corners, gamma))
    assert np.array_equal(ring_velocity(points, corners, core_m=core, **parts),
                          ring_velocity(points, corners))


def test_the_text_names_each_core_input_that_is_not_given():
    points, corners, gamma, _ = _random_rings(17, points=4, rings=3)
    with pytest.raises(hs.InvalidGeometry) as one:
        induced_velocity(points, corners, gamma, point_part=np.zeros(4, dtype=np.int64),
                         ring_part=np.zeros(3, dtype=np.int64))
    assert "core_m is not given" in one.value.message
    with pytest.raises(hs.InvalidGeometry) as two:
        induced_velocity(points, corners, gamma, core_m=np.zeros((3, 4)))
    assert "point_part and ring_part are not given" in two.value.message


def test_wake_core_functions_refuse_a_strip_part_of_a_wrong_shape():
    wake = _straight_rings([0.0, 0.1, 0.4], 10.0)
    rows = np.stack((wake, wake - np.array([10.0, 0.0, 0.0])))
    for bad in (np.array([0]), np.array([0, 0, 1]), np.zeros((2, 1), dtype=np.int64)):
        with pytest.raises(hs.InvalidGeometry) as straight:
            straight_wake_core(wake, bad, 1.0)
        with pytest.raises(hs.InvalidGeometry) as by_row:
            march_wake_core(rows, bad, 1.0)
        assert straight.value.data["field"] == by_row.value.data["field"] == "strip_part"


def test_core_inputs_of_one_part_take_the_path_with_no_core():
    # One part value in point_part and ring_part: no pair has two parts, so no pair has a core.
    kernels = importlib.import_module("hydrosandbox.solver.reference.kernels")
    points, corners, gamma, _ = _random_rings(18, points=40, rings=30)
    core = np.full((len(corners), 4), 5.0)                 # each pair is inside a radius of 5 m
    for value in (0, 3):
        parts = {"point_part": np.full(len(points), value),
                 "ring_part": np.full(len(corners), value)}
        assert kernels._core_inputs(len(points), len(corners), core, parts["point_part"],
                                    parts["ring_part"], "test") is None
        assert np.array_equal(induced_velocity(points, corners, gamma, core_m=core, **parts),
                              induced_velocity(points, corners, gamma))
        assert np.array_equal(ring_velocity(points, corners, core_m=core, **parts),
                              ring_velocity(points, corners))
    with pytest.raises(hs.InvalidGeometry, match="point_part"):
        kernels._core_inputs(3, len(corners), core, np.zeros(2), np.zeros(len(corners)), "test")


def test_core_inputs_with_no_point_or_no_ring_give_empty_results():
    # P = 0 or Q = 0 with the core inputs: the shapes of the calls with no core.
    _, corners, gamma, _ = _random_rings(19, points=1, rings=3)
    no_point = np.zeros((0, 3))
    parts = {"point_part": np.zeros(0, dtype=np.int64), "ring_part": np.array([0, 1, 1])}
    core = np.full((3, 4), 0.1)
    by_ring = ring_velocity(no_point, corners, core_m=core, **parts)
    assert by_ring.shape == (0, 3, 3) and by_ring.shape == ring_velocity(no_point, corners).shape
    assert induced_velocity(no_point, corners, gamma, core_m=core, **parts).shape == (0, 3)
    points = np.array([[0.1, 0.2, 0.3], [0.0, -0.1, 0.2]])
    no_ring = {"core_m": np.zeros((0, 4)), "point_part": np.array([0, 1]),
               "ring_part": np.zeros(0, dtype=np.int64)}
    assert np.array_equal(ring_velocity(points, np.zeros((0, 4, 3)), **no_ring),
                          np.zeros((2, 0, 3)))
    assert np.array_equal(induced_velocity(points, np.zeros((0, 4, 3)), np.zeros(0), **no_ring),
                          np.zeros((2, 3)))


# Design 19.17, rule C: the junction core of the loads (a pair radius; no source).


def test_no_point_radius_gives_the_floats_of_before():
    for seed, values in ((20, 2), (21, 3), (22, 4)):
        points, corners, gamma, rng = _random_rings(seed, points=40, rings=30)
        parts = {"core_m": rng.uniform(0.0, 0.6, (len(corners), 4)),
                 "point_part": rng.integers(0, values, len(points)),
                 "ring_part": rng.integers(0, values, len(corners))}
        before = induced_velocity(points, corners, gamma, **parts)
        assert np.array_equal(induced_velocity(points, corners, gamma, point_core_m=None, **parts),
                              before)
        far = np.full(len(points), np.inf)
        assert np.array_equal(induced_velocity(points, corners, gamma, point_core_m=far, **parts),
                              before)
        assert np.array_equal(ring_velocity(points, corners, point_core_m=far, **parts),
                              ring_velocity(points, corners, **parts))
        assert np.any(before != induced_velocity(points, corners, gamma))   # a core acts


def _pair_speed(r, point_core_m, core_m=0.10):
    """The speed at (0, r, 0) of a line of 2 km along x with the radius `core_m` and a point of
    another part with the radius `point_core_m`."""
    ring = np.array([[[-1000.0, 0.0, 0.0], [1000.0, 0.0, 0.0], [1000.0, 1e3, 0.0],
                      [-1000.0, 1e3, 0.0]]])
    core = np.array([[core_m, 0.0, 0.0, 0.0]])
    parts = {"point_part": np.array([1]), "ring_part": np.array([0])}
    point = np.array([[0.0, r, 0.0]])
    # The far segments of the ring are 1 km away: remove them with the same ring with no core.
    total = induced_velocity(point, ring, np.ones(1), core_m=core,
                             point_core_m=np.array([point_core_m]), **parts)
    plain = induced_velocity(point, ring, np.ones(1))
    line = segment_velocity(point, ring[:, 0], ring[:, 1])[0, 0]
    return float(np.linalg.norm(total - plain + line))


def test_the_radius_of_a_pair_is_the_smaller_of_the_two():
    r = 0.05
    plain = 1.0 / (2.0 * np.pi * r)
    assert _pair_speed(r, 0.02) == pytest.approx(plain, rel=1e-6)
    assert _pair_speed(r, 0.08) == pytest.approx(r / 0.08**2 / (2.0 * np.pi), rel=1e-6)
    assert _pair_speed(r, 0.5) == pytest.approx(r / 0.10**2 / (2.0 * np.pi), rel=1e-6)


def test_a_point_on_the_line_gets_zero_and_the_radius_gives_no_step():
    assert _pair_speed(0.0, 0.08) == 0.0
    for rc in (0.08, 0.10):                              # the point radius, the line radius
        inside = _pair_speed(rc * (1.0 - 1e-9), 0.08 if rc == 0.08 else 0.5)
        outside = _pair_speed(rc * (1.0 + 1e-9), 0.08 if rc == 0.08 else 0.5)
        assert inside == pytest.approx(outside, rel=1e-6)
    a = 0.4
    ring = np.array([[[0, 0, 0], [0, a, 0], [-a, a, 0], [-a, 0, 0]]], dtype=float)
    points = np.array([[0.0, a, 0.0], [0.0, 0.1, 0.0], [0.0, 0.6, 0.0], [-0.1, 0.1, 0.0]])
    parts = {"core_m": np.full((1, 4), 0.05), "point_part": np.ones(4, dtype=np.int64),
             "ring_part": np.zeros(1, dtype=np.int64)}
    for point_core in (np.zeros(4), np.full(4, 0.02)):
        total = induced_velocity(points, ring, np.ones(1), point_core_m=point_core, **parts)
        by_ring = ring_velocity(points, ring, point_core_m=point_core, **parts)
        assert np.all(np.isfinite(total)) and np.all(np.isfinite(by_ring))
        np.testing.assert_allclose(total, by_ring[:, 0], rtol=0.0, atol=1e-12)
    # a point radius of 0 gives no core
    np.testing.assert_array_equal(
        induced_velocity(points, ring, np.ones(1), point_core_m=np.zeros(4), **parts),
        induced_velocity(points, ring, np.ones(1)))


def test_a_point_of_the_part_of_the_ring_gets_no_core_with_a_point_radius():
    points, corners, gamma, rng = _random_rings(23, points=40, rings=30)
    core = np.full((len(corners), 4), 0.5)
    point_core = rng.uniform(0.3, 0.8, len(points))
    ring_part = np.zeros(len(corners), dtype=np.int64)
    point_part = np.where(np.arange(len(points)) % 2 == 0, 0, 1)
    parts = {"core_m": core, "point_part": point_part, "ring_part": ring_part}
    plain = induced_velocity(points, corners, gamma)
    cored = induced_velocity(points, corners, gamma, point_core_m=point_core, **parts)
    same = point_part == 0
    np.testing.assert_array_equal(cored[same], plain[same])
    assert np.all(np.any(cored[~same] != plain[~same], axis=1))
    by_ring = ring_velocity(points, corners, point_core_m=point_core, **parts)
    np.testing.assert_array_equal(by_ring[same], ring_velocity(points, corners)[same])
    np.testing.assert_allclose(cored, np.einsum("pqx,q->px", by_ring, gamma), rtol=0.0,
                               atol=1e-12 * np.abs(cored).max())
    # the pair radius: the same as the core radius min(core, point radius) of each pair
    pair = np.minimum(core, point_core[:, None, None])
    start = corners.reshape(-1, 3)
    end = np.roll(corners, -1, axis=1).reshape(-1, 3)
    radius = np.where((point_part[:, None] != ring_part[None, :])[..., None], pair, 0.0)
    expected = segment_velocity(points, start, end, core_m=radius.reshape(len(points), -1))
    expected = np.einsum("pqx,q->px", expected, np.repeat(gamma, 4))
    np.testing.assert_allclose(cored, expected, rtol=0.0, atol=1e-12 * np.abs(cored).max())


def _two_strip_plate(widths=(0.2, 0.12), lengths=(0.1, 0.06, 0.1), te_x=-0.235):
    """The flat arrays of a plate of 2 strips of `widths` and 3 chordwise rows of rings of
    `lengths`, in the conventions of `Layout`: the corners, the ring parts, the trailing-edge
    rings, the bound segments (the leading segment of each ring, then the chordwise segments
    line by line; the segments of the last row end at the trailing-edge node at x = `te_x`) and
    `seg_chordwise` (False for the 6 leading segments, True for the 9 chordwise segments)."""
    y = np.concatenate(([0.0], np.cumsum(widths)))
    x = -np.concatenate(([0.0], np.cumsum(lengths)))

    def node(i, j):
        return np.array([x[j], y[i], 0.0])

    corners = np.array([[node(i, j), node(i + 1, j), node(i + 1, j + 1), node(i, j + 1)]
                        for i in range(2) for j in range(3)])
    start, end = list(corners[:, 0]), list(corners[:, 1])
    plus = list(range(6))
    minus = [r - 1 if r % 3 else -1 for r in range(6)]
    for line in range(3):
        for j in range(3):
            aft = node(line, j + 1) if j < 2 else np.array([te_x, y[line], 0.0])
            front = node(line, j)
            start.append(aft if line < 2 else front)
            end.append(front if line < 2 else aft)
            plus.append(min(line, 1) * 3 + j)
            minus.append((line - 1) * 3 + j if 0 < line < 2 else -1)
    return (corners, np.zeros(6, dtype=np.int64), np.array([2, 5]), np.array(start),
            np.array(end), np.array(plus), np.array(minus), np.arange(15) >= 6)


def test_the_bound_radii_of_a_plate():
    arrays = _two_strip_plate()
    for factor in (1.0, 0.6):
        ring, seg = bound_core(*arrays, factor)
        half = 0.5 * factor
        expected = np.zeros((6, 4))
        # Half the ring length. A leading segment between two rows takes the smaller of the two
        # rows (0.06 m): the aft segment of row 0 and the spanwise segments of rows 1 and 2 (the
        # aft segment of a trailing-edge ring gets 0, below).
        expected[:, 0] = half * np.tile([0.1, 0.06, 0.06], 2)
        expected[:, 2] = half * 0.06
        expected[:3, 1] = expected[:3, 3] = half * 0.2  # half the strip width
        expected[3:, 1] = expected[3:, 3] = half * 0.12
        expected[:3, 1] = half * 0.12                   # the line between the strips: smaller
        expected[[2, 5], 2] = 0.0                       # the aft segment of a trailing-edge ring
        np.testing.assert_allclose(ring, expected, rtol=1e-12, atol=0.0)
        assert ring[0, 1] == ring[3, 3]
        # each chordwise bound segment: the radius of the ring segment that it lies on; a
        # leading segment: 0 (design 19.19, decision 1)
        side = [3, 3, 3, 3, 3, 3, 1, 1, 1]              # line 0, line 1, line 2 (the last)
        k = np.concatenate((np.zeros(6, dtype=np.int64), side))
        np.testing.assert_array_equal(seg, np.where(arrays[7], ring[arrays[5], k], 0.0))
    ring, seg = bound_core(*arrays, 0.0)
    assert np.all(ring == 0.0) and np.all(seg == 0.0)


def test_the_point_radius_of_a_leading_segment_is_zero():
    # Design 19.19, decision 1: the junction core acts at the load point of a chordwise bound
    # segment only. The radii of the rings do not change.
    arrays = _two_strip_plate()
    chordwise = arrays[7]
    ring, seg = bound_core(*arrays, 1.0)
    every_ring, every_seg = bound_core(*arrays[:7], np.ones(15, dtype=bool), 1.0)
    np.testing.assert_array_equal(ring, every_ring)
    assert np.all(seg[~chordwise] == 0.0)
    # The values of before (design 19.17): half the strip width on line 0 (0.2 m), the smaller
    # width on the line between the strips and the width of the second strip on line 2 (0.12 m).
    np.testing.assert_allclose(seg[chordwise], [0.1] * 3 + [0.06] * 6, rtol=1e-12, atol=0.0)
    np.testing.assert_array_equal(seg[chordwise], every_seg[chordwise])
    assert np.all(every_seg[~chordwise] > 0.0)


def test_point_core_with_no_core_is_refused():
    points, corners, gamma, _ = _random_rings(24, points=4, rings=3)
    for call in (lambda **k: ring_velocity(points, corners, **k),
                 lambda **k: induced_velocity(points, corners, gamma, **k)):
        with pytest.raises(hs.InvalidGeometry) as caught:
            call(point_core_m=np.full(4, 0.1))
        assert caught.value.data["field"] == "point_core_m"
        with pytest.raises(hs.InvalidGeometry) as shape:
            call(core_m=np.full((3, 4), 0.1), point_part=np.zeros(4, dtype=np.int64),
                 ring_part=np.ones(3, dtype=np.int64), point_core_m=np.full(3, 0.1))
        assert shape.value.data["field"] == "point_core_m"
