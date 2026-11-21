import numpy as np
import pytest
from helpers import steady_plate as _steady_plate
from helpers import wrench_of_plate as _wrench_of_plate

from hydrosandbox.solver.reference.loads import loads


def test_two_dimensional_plate_lift_and_no_drag():
    # 2-D thin airfoil: lift rho U Gamma = pi rho U^2 c sin(alpha) for each metre of span,
    # normal to the onset flow; no force along the flow (leading-edge suction is in the
    # Kutta-Joukowski form: walree1999 §4.5).
    rho, speed, chord, alpha = 1025.0, 6.0, 0.1, np.deg2rad(2.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(2000.0, chord, 8, 1, speed, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], rho)
    span = 2000.0 * chord
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    up = np.array([-np.sin(alpha), 0.0, np.cos(alpha)]) * -1.0    # normal to it, toward -z
    force = out.total_wrench[:3]
    assert force @ up == pytest.approx(np.pi * rho * speed**2 * chord * np.sin(alpha) * span, rel=3e-3)
    assert abs(force @ wind) < 2e-3 * abs(force @ up)
    assert force[2] < 0.0                                         # lift is toward -z


def test_finite_wing_has_induced_drag_against_the_motion():
    # The plate is in the plane z = 0 and the onset flow comes from below at alpha: in body
    # axes the lift has a component +L sin(alpha) along +x. The drag is the force along the
    # direction of the onset flow (against the motion of the plate through the fluid).
    alpha = np.deg2rad(4.0)
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, alpha)
    out = loads(lay, geo, gamma, np.zeros_like(gamma), onset_at, wake, gamma[lay.te_ring], 1025.0)
    wind = np.array([-np.cos(alpha), 0.0, -np.sin(alpha)])       # direction of the onset flow
    assert out.total_wrench[:3] @ wind > 0.0 and out.total_wrench[2] < 0.0
    assert abs(out.total_wrench[1]) < 1e-9 * abs(out.total_wrench[2])   # symmetric wing
    np.testing.assert_allclose(out.strip_force_n.sum(axis=0), out.total_wrench[:3], rtol=1e-12)


def test_unsteady_term_has_the_direction_of_the_upper_normal():
    lay, geo, gamma, wake, onset_at = _steady_plate(6.0, 0.1, 4, 12, 6.0, np.deg2rad(4.0))
    rate = np.full_like(gamma, 2.0)
    out = loads(lay, geo, gamma, rate, onset_at, wake, gamma[lay.te_ring], 1025.0)
    np.testing.assert_allclose(out.ring_unsteady_n, 1025.0 * 2.0 * lay.area_m2[:, None] * geo.normals)


def test_wrench_moment_is_about_the_body_origin():
    # the same wing moved 1 m forward: the same force, pitch moment changed by -1 m * Fz
    a = _wrench_of_plate(offset_x_m=0.0)
    b = _wrench_of_plate(offset_x_m=1.0)
    # Fy of the symmetric wing is round-off (1e-15 N): compare it on the scale of Fz.
    np.testing.assert_allclose(a[:3], b[:3], rtol=1e-9, atol=1e-9 * abs(a[2]))
    assert b[4] - a[4] == pytest.approx(-1.0 * a[2], rel=1e-6)
