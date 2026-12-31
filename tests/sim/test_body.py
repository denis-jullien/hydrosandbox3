# tests/sim/test_body.py
"""The algebra of the rigid body (design 19.34, tests 1, 2, 3, 16 and the held rows).

Sources: `fossen2011` Eq. 3.44 (mass matrix), `perez2005` Eq. 4.40 (the six component
equations), Eq. 2.58 (rotation of a quaternion), `uicker2017` section 12.14 (a mass that moves).
"""
import itertools

import numpy as np
import pytest
from flight_craft import mass_on_joint, with_parts

import hydrosandbox as hs
from hydrosandbox.sim import body, statics
from hydrosandbox.sim.body import mass_matrix_of, totals_of
from hydrosandbox.sim.statics import PointLoad


def _with_body(rigid_body):
    """The craft of `mass_on_joint` with another rigid body."""
    vessel, rake = mass_on_joint()
    return with_parts(vessel, body=rigid_body, name="test"), rake


def _hand_body():
    """70 kg, centre of gravity off the origin, a full inertia matrix about the centre of gravity."""
    inertia = ((20.0, 1.5, -2.0), (1.5, 35.0, 3.0), (-2.0, 3.0, 40.0))
    return hs.Body(mass_kg=70.0, cg_m=(0.1, 0.02, -0.3), inertia_cg_kgm2=inertia)


def _hand_matrix(m, r, inertia_cg):
    """`fossen2011` Eq. 3.44 entry by entry. `r` is the centre of gravity, `inertia_cg` the
    matrix of the inertia about it (its off-diagonal entries are minus the products of inertia).
    The parallel axis law gives the block `I_o`."""
    x, y, z = r
    out = np.zeros((6, 6))
    for i in range(3):
        out[i, i] = m
    # S(r) = [[0,-z,y],[z,0,-x],[-y,x,0]]: the upper right block is -m S(r).
    out[0, 3:] = [0.0, m * z, -m * y]
    out[1, 3:] = [-m * z, 0.0, m * x]
    out[2, 3:] = [m * y, -m * x, 0.0]
    # The lower left block is m S(r).
    out[3, :3] = [0.0, -m * z, m * y]
    out[4, :3] = [m * z, 0.0, -m * x]
    out[5, :3] = [-m * y, m * x, 0.0]
    out[3, 3] = inertia_cg[0][0] + m * (y * y + z * z)
    out[4, 4] = inertia_cg[1][1] + m * (x * x + z * z)
    out[5, 5] = inertia_cg[2][2] + m * (x * x + y * y)
    out[3, 4] = out[4, 3] = inertia_cg[0][1] - m * x * y
    out[3, 5] = out[5, 3] = inertia_cg[0][2] - m * x * z
    out[4, 5] = out[5, 4] = inertia_cg[1][2] - m * y * z
    return out


def _relative(a, b):
    return float(np.max(np.abs(a - b)) / np.max(np.abs(b)))


def test_the_mass_matrix_against_fossen_by_hand():
    vessel, rake = _with_body(_hand_body())
    angles = {rake.angle: 0.2, vessel.thing("yaw", hs.Joint).angle: 0.0}
    mass = body.mass_matrix(vessel, angles)
    # The point mass at its place at 0.2 rad, by hand: a turn about +y at (-0.83, 0, 0).
    arm = 0.3
    at = (-0.83 - arm * np.cos(0.2), 0.0, arm * np.sin(0.2))
    hand = _hand_matrix(70.0, (0.1, 0.02, -0.3), np.array(_hand_body().inertia_cg_kgm2)) \
        + _hand_matrix(1.5, at, np.zeros((3, 3)))
    assert _relative(mass, hand) < 1e-12
    assert np.allclose(mass, mass.T, rtol=0, atol=1e-12)

    # M nu and the rotating-axes term against the six equations of perez2005 Eq. 4.40.
    nu = np.array([0.9, -0.4, 0.3, 0.25, -0.35, 0.45])
    accel = np.array([0.3, 0.2, -0.5, 0.1, -0.2, 0.15])
    tau = mass @ accel + body.rotating_axes_term(mass @ nu, nu)
    m_all = 71.5
    xg, yg, zg = (70.0 * np.array([0.1, 0.02, -0.3]) + 1.5 * np.array(at)) / m_all
    io = _hand_matrix(70.0, (0.1, 0.02, -0.3), np.array(_hand_body().inertia_cg_kgm2))[3:, 3:] \
        + _hand_matrix(1.5, at, np.zeros((3, 3)))[3:, 3:]
    ix, iy, iz = io[0, 0], io[1, 1], io[2, 2]
    ixy, ixz, iyz = -io[0, 1], -io[0, 2], -io[1, 2]  # the products of inertia of the book
    u, v, w, p, q, r = nu
    ud, vd, wd, pd, qd, rd = accel
    m = m_all
    book = np.array([
        m * (ud - v * r + w * q - xg * (q * q + r * r) + yg * (p * q - rd) + zg * (p * r + qd)),
        m * (vd - w * p + u * r - yg * (r * r + p * p) + zg * (q * r - pd) + xg * (q * p + rd)),
        m * (wd - u * q + v * p - zg * (p * p + q * q) + xg * (r * p - qd) + yg * (r * q + pd)),
        ix * pd + (iz - iy) * q * r - (rd + p * q) * ixz + (r * r - q * q) * iyz
        + (p * r - qd) * ixy + m * (yg * (wd - u * q + v * p) - zg * (vd - w * p + u * r)),
        iy * qd + (ix - iz) * r * p - (pd + q * r) * ixy + (p * p - r * r) * ixz
        + (q * p - rd) * iyz + m * (zg * (ud - v * r + w * q) - xg * (wd - u * q + v * p)),
        iz * rd + (iy - ix) * p * q - (qd + r * p) * iyz + (q * q - p * p) * ixy
        + (r * q - pd) * ixz + m * (xg * (vd - w * p + u * r) - yg * (ud - v * r + w * q)),
    ])
    assert _relative(tau, book) < 1e-12


def _rodrigues(axis, angle):
    k = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + np.sin(angle) * k + (1 - np.cos(angle)) * k @ k


def test_a_constant_rate_turns_about_a_fixed_axis():
    omega = np.array([0.3, -0.2, 0.5])
    axis = omega / np.linalg.norm(omega)
    dt = 0.005
    q = np.array([1.0, 0.0, 0.0, 0.0])
    worst_rotation = worst_length = 0.0
    for step in range(1, 1001):
        q = body.attitude_step(q, omega, dt)
        exact = _rodrigues(axis, np.linalg.norm(omega) * dt * step)
        worst_rotation = max(worst_rotation, float(np.max(np.abs(body.rotation(q) - exact))))
        worst_length = max(worst_length, abs(float(np.linalg.norm(q)) - 1.0))
    assert worst_rotation < 1e-12
    assert worst_length < 1e-15
    # A rate of zero and a very small rate: no division by zero, an exact result.
    q0 = np.array([0.5, 0.5, 0.5, 0.5])
    assert np.array_equal(body.attitude_step(q0, np.zeros(3), dt), q0)
    tiny = body.attitude_step(q0, np.array([1e-9, 0.0, 0.0]), dt)
    assert np.max(np.abs(tiny - q0)) < 1e-11


def test_the_increment_of_the_attitude_multiplies_on_the_right():
    # The rate is in body axes, so the turn of the step comes after the attitude:
    # R(q_new) = R(q) Rodrigues(axis, |omega| dt). The product on the left is another rotation.
    q = body.quaternion(0.3, 0.2, 0.5)
    omega = np.array([0.0, 4.0, 0.0])
    dt = 0.05
    turn = _rodrigues(np.array([0.0, 1.0, 0.0]), 0.2)
    new = body.rotation(body.attitude_step(q, omega, dt))
    assert np.max(np.abs(new - body.rotation(q) @ turn)) < 1e-14
    assert np.max(np.abs(new - turn @ body.rotation(q))) > 1e-3


def test_the_quaternion_and_the_euler_angles_agree():
    for roll, pitch in [(0.0, 0.0), (0.1, -0.05), (-0.4, 0.3), (0.7, 0.2), (-1.0, -0.6)]:
        q = body.quaternion(roll, pitch)
        assert np.max(np.abs(body.rotation(q) - statics.attitude(roll, pitch))) < 1e-15
        got = body.roll_pitch(q)
        assert got == pytest.approx((roll, pitch), abs=1e-14)


def _free_flight(vessel, angles, dt_s, t_end_s, *, update=body.body_update, mean=False):
    """A free body, no wrench, K zero, no held row. Gives P in NED and H about the centre of
    gravity in NED at the start and at the end. The linear momentum over the mass is the
    velocity of the centre of gravity: a constant of the exact motion. So is the angular momentum
    about the centre of gravity of the whole craft (torque-free body), here `H_o - r_g x P` in
    body axes."""
    mass = body.mass_matrix(vessel, angles)
    loads = statics.masses(vessel, angles)  # the rigid body and the point mass, fixed here
    r_g = sum(load.value * load.at_m for load in loads) / sum(load.value for load in loads)
    nu = np.array([1.0, 0.3, -0.2, 0.3, -0.2, 0.5])
    q = np.array([1.0, 0.0, 0.0, 0.0])

    def invariants(nu, q):
        p = mass @ nu
        h_cg = p[3:] - np.cross(r_g, p[:3])
        rot = body.rotation(q)
        return np.concatenate([rot @ p[:3], rot @ h_cg])

    start = invariants(nu, q)
    zero, none = np.zeros(6), np.zeros((6, 6))
    for _ in range(round(t_end_s / dt_s)):
        step = update(
            mass=mass, inertia=none, momentum_before=mass @ nu, relative_now=zero, nu=nu,
            accel_before=zero, wrench=zero, held=(), dt_s=dt_s,
        )
        q = body.attitude_step(q, (0.5 * (nu + step.nu) if mean else step.nu)[3:], dt_s)
        nu = step.nu
    return start, invariants(nu, q)


def test_a_free_body_keeps_its_momentum_to_first_order():
    vessel, rake = _with_body(_hand_body())
    angles = {rake.angle: 0.0, vessel.thing("yaw", hs.Joint).angle: 0.0}
    errors = []
    for dt in (0.010, 0.005, 0.0025):
        start, end = _free_flight(vessel, angles, dt, 2.0)
        errors.append((np.linalg.norm(end[:3] - start[:3]), np.linalg.norm(end[3:] - start[3:])))
    for index in (0, 1):
        for coarse, fine in itertools.pairwise(errors):
            assert 1.8 < coarse[index] / fine[index] < 2.2, errors


def test_the_middle_update_keeps_the_momentum_to_second_order():
    """The update of a step with a wet hull (mid-step body design 3): the turning-axes term of the
    middle of the step, and the attitude moved with the mean rates."""
    vessel, rake = _with_body(_hand_body())
    angles = {rake.angle: 0.0, vessel.thing("yaw", hs.Joint).angle: 0.0}
    errors = []
    for dt in (0.010, 0.005, 0.0025):
        start, end = _free_flight(vessel, angles, dt, 2.0, update=body.middle_update, mean=True)
        errors.append((np.linalg.norm(end[:3] - start[:3]), np.linalg.norm(end[3:] - start[3:])))
    for index in (0, 1):
        for coarse, fine in itertools.pairwise(errors):
            assert 3.6 < coarse[index] / fine[index] < 4.4, errors


def test_the_middle_update_holds_a_velocity_and_counts_a_mass_that_moves():
    mass = _hand_matrix(70.0, (0.1, 0.02, -0.3),
                        ((20.0, 1.5, -2.0), (1.5, 35.0, 3.0), (-2.0, 3.0, 40.0)))
    given = {"mass": mass, "inertia": 0.2 * mass, "momentum_before": np.arange(1.0, 7.0),
             "relative_now": np.array([0.3, -0.2, 0.1, 0.02, 0.01, -0.03]),
             "nu": np.array([3.0, 0.4, -0.5, 0.6, -0.8, 0.5]), "accel_before": np.ones(6),
             "wrench": np.arange(6.0), "held": (1, 5), "dt_s": 0.01}
    first, step = body.body_update(**given), body.middle_update(**given)
    assert step.accel[1] == step.accel[5] == 0.0 and not np.array_equal(step.accel, first.accel)
    after = mass @ first.nu + given["relative_now"]
    turn = body.rotating_axes_term(0.5 * (given["momentum_before"] + after),
                                   0.5 * (given["nu"] + first.nu))
    # The balance of the step: the rate of the whole momentum, the turn, the load.
    left = ((mass @ step.nu + given["relative_now"] - given["momentum_before"]) / 0.01 + turn
            + given["inertia"] @ (step.accel - given["accel_before"]))
    np.testing.assert_allclose(left, given["wrench"] + step.held_wrench, atol=1e-9)


def _rake_law(t):
    return 0.2 * (1.0 - np.exp(-t / 0.05))


def _rake_flight(dt_s, t_end_s, nu0):
    """The craft of `mass_on_joint`; no wrench, K zero, no held row. The rake angle follows the
    law for 0.5 s, then stays. Gives the list of whole momenta after each update, `nu`, the
    attitude and the position of the origin of the body."""
    vessel, rake = mass_on_joint()
    yaw = vessel.thing("yaw", hs.Joint).angle
    nu = np.array(nu0, dtype=np.float64)
    q = np.array([1.0, 0.0, 0.0, 0.0])
    pos = np.zeros(3)
    before = None
    mass_before = body.mass_matrix(vessel, {rake.angle: 0.0, yaw: 0.0})
    b_before = np.zeros(6)
    zero, none = np.zeros(6), np.zeros((6, 6))
    whole = []
    start = _whole_ned(mass_before @ nu + b_before, q, pos)
    before = {rake.angle: 0.0, yaw: 0.0}
    for n in range(1, round(t_end_s / dt_s) + 1):
        angles = {rake.angle: _rake_law(min(n * dt_s, 0.5)), yaw: 0.0}
        mass = body.mass_matrix(vessel, angles)
        b = body.relative_momentum(vessel, angles, before, dt_s)
        step = body.body_update(
            mass=mass, inertia=none, momentum_before=mass_before @ nu + b_before, relative_now=b,
            nu=nu, accel_before=zero, wrench=zero, held=(), dt_s=dt_s,
        )
        nu = step.nu
        q = body.attitude_step(q, nu[3:], dt_s)
        pos = pos + dt_s * body.rotation(q) @ nu[:3]
        whole.append(mass @ nu + b)
        mass_before, b_before, before = mass, b, angles
    return vessel, start, _whole_ned(whole[-1], q, pos), whole, nu


def _whole_ned(momentum, q, pos):
    """The linear momentum in NED and the angular momentum about the NED origin, in NED:
    `R H_o + pos x R P` (the body origin is at `pos`)."""
    rot = body.rotation(q)
    force = rot @ momentum[:3]
    return np.concatenate([force, rot @ momentum[3:] + np.cross(pos, force)])


def test_a_mass_that_moves_gives_its_reaction():
    # Case 1: at rest, no wrench. The whole momentum stays zero.
    dt = 0.005
    vessel, _, _, whole, nu = _rake_flight(dt, 0.6, np.zeros(6))
    mass_kg, arm_m = 1.5, 0.3
    top_speed = arm_m * 0.2 / 0.05  # the largest rate of the law (at t = 0) times the arm
    bound = 1e-12 * mass_kg * top_speed
    assert max(float(np.max(np.abs(m))) for m in whole) < bound
    # Each body velocity at the end: the bound over the mass (linear) or the smallest inertia
    # about the origin (angular) of the craft.
    mass = body.mass_matrix(vessel, {vessel.thing("rake", hs.Joint).angle: _rake_law(0.5),
                                     vessel.thing("yaw", hs.Joint).angle: 0.0})
    scale = np.concatenate([np.full(3, mass[0, 0]), np.diag(mass)[3:]])
    assert np.all(np.abs(nu) < bound / scale)

    # Case 2: a rotation rate at the start. The whole momentum in NED: first order.
    nu0 = (0.0, 0.0, 0.0, 0.1, 0.2, 0.05)
    errors = []
    for step in (0.010, 0.005, 0.0025):
        _, start, end, _, _ = _rake_flight(step, 1.0, nu0)
        errors.append(float(np.linalg.norm(end - start)))
    assert 1.8 < errors[0] / errors[1] < 2.2, errors
    assert 1.8 < errors[1] / errors[2] < 2.2, errors


def test_a_held_row_has_no_acceleration_and_gives_its_wrench():
    rng = np.random.default_rng(3)
    a = rng.normal(size=(6, 6))
    mass = a @ a.T + 6 * np.eye(6)
    b = rng.normal(size=(6, 6))
    inertia = 0.3 * (b @ b.T)
    wrench = np.array([3.0, -2.0, 5.0, 1.0, -4.0, 2.5])
    nu = rng.normal(size=6)
    accel_before = rng.normal(size=6)
    before = mass @ nu + rng.normal(size=6) * 0.1
    now = rng.normal(size=6) * 0.1
    held = (1, 3, 5)
    step = body.body_update(
        mass=mass, inertia=inertia, momentum_before=before, relative_now=now, nu=nu,
        accel_before=accel_before, wrench=wrench, held=held, dt_s=0.01,
    )
    free = [0, 2, 4]
    assert np.all(step.accel[list(held)] == 0.0)
    assert np.array_equal(step.nu[list(held)], nu[list(held)])
    c = np.concatenate([np.cross(nu[3:], before[:3]),
                        np.cross(nu[3:], before[3:]) + np.cross(nu[:3], before[:3])])
    rhs = wrench - c + inertia @ accel_before - (mass @ nu + now - before) / 0.01
    system = mass + inertia
    expect = np.linalg.solve(system[np.ix_(free, free)], rhs[free])
    assert np.allclose(step.accel[free], expect, rtol=1e-13, atol=1e-13)
    assert np.allclose(step.held_wrench[list(held)], (system @ step.accel - rhs)[list(held)], atol=1e-12)
    assert np.all(step.held_wrench[free] == 0.0)

    # A steady case: nothing moves, K zero, the held rows apart from the free rows.
    block = np.zeros((6, 6))
    for rows in ([0, 2, 4], [1, 3, 5]):
        block[np.ix_(rows, rows)] = mass[np.ix_(rows, rows)]
    steady = body.body_update(
        mass=block, inertia=np.zeros((6, 6)), momentum_before=np.zeros(6),
        relative_now=np.zeros(6), nu=np.zeros(6), accel_before=np.zeros(6), wrench=wrench,
        held=held, dt_s=0.01,
    )
    assert np.allclose(steady.held_wrench[list(held)], -wrench[list(held)], atol=1e-12)
    assert np.all(steady.accel[list(held)] == 0.0)
    with pytest.raises(ValueError):
        body.body_update(
            mass=mass, inertia=inertia, momentum_before=before, relative_now=now, nu=nu,
            accel_before=accel_before, wrench=wrench, held=(6,), dt_s=0.01,
        )


# The totals of the mass (design 13.1). Sources: `fossen2011` Eq. 3.44 (the matrix about the
# origin), `lewandowski2004` section 5 (the parallel-axis theorem), `uicker2017` section 12.3
# (the principal axes; the radius of gyration k = sqrt(I / m)).


def _check_axes(totals, inertia):
    """The axes are unit, at right angles and right-handed; they make the inertia diagonal."""
    axes = totals.axes
    np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=1e-12)
    assert np.linalg.det(axes) == pytest.approx(1.0, abs=1e-12)
    np.testing.assert_allclose(axes @ inertia @ axes.T, np.diag(totals.principal_kgm2), atol=1e-12)
    for array in (totals.cg_m, totals.inertia_cg_kgm2, axes, totals.principal_kgm2, totals.gyration_m):
        assert np.all(np.isfinite(array))


def test_totals_of_a_body_and_one_point_mass():
    # body 10 kg at (1, 0, 0) with inertia diag(2, 3, 4); a point mass 5 kg at (4, 0, 0)
    matrix = mass_matrix_of(np.diag([2.0, 3.0, 4.0]),
                            (PointLoad("body", 10.0, np.array([1.0, 0.0, 0.0])),
                             PointLoad("p", 5.0, np.array([4.0, 0.0, 0.0]))))
    totals = totals_of(matrix)
    assert totals.mass_kg == pytest.approx(15.0)
    np.testing.assert_allclose(totals.cg_m, [2.0, 0.0, 0.0], atol=1e-12)
    # about the total centre: the body is 1 m away, the point 2 m away, both on x
    np.testing.assert_allclose(totals.inertia_cg_kgm2,
                               np.diag([2.0, 3.0 + 10.0 + 20.0, 4.0 + 10.0 + 20.0]), atol=1e-12)
    np.testing.assert_allclose(totals.axes, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(totals.principal_kgm2, [2.0, 33.0, 34.0], atol=1e-12)
    np.testing.assert_allclose(totals.gyration_m,
                               np.sqrt(np.array([2.0, 33.0, 34.0]) / 15.0), atol=1e-12)


def test_totals_of_a_point_mass_off_the_axes_gives_the_products_by_hand():
    # body 2 kg, cg at the origin, I_cg = diag(1, 2, 3); a point mass 1 kg at (1, 2, 0).
    # Total m = 3; cg = (2 (0, 0, 0) + 1 (1, 2, 0)) / 3 = (1/3, 2/3, 0).
    # About the total cg: the body is at d = (-1/3, -2/3, 0), |d|^2 = 5/9; the point mass is at
    # d = (2/3, 4/3, 0), |d|^2 = 20/9. Each item adds m (|d|^2 I3 - d d^T):
    #   body:  2 [[4/9, -2/9, 0], [-2/9, 1/9, 0], [0, 0, 5/9]]
    #   point: 1 [[16/9, -8/9, 0], [-8/9, 4/9, 0], [0, 0, 20/9]]
    # Sum [[8/3, -4/3, 0], [-4/3, 2/3, 0], [0, 0, 10/3]], plus the body diag(1, 2, 3):
    # I = [[11/3, -4/3, 0], [-4/3, 8/3, 0], [0, 0, 19/3]]. The product Ixy = sum m dx dy
    # = 2 (1/3)(2/3) + 1 (2/3)(4/3) = 4/3, and the term (0, 1) is -Ixy (`fossen2011` Eq. 3.44).
    matrix = (_hand_matrix(2.0, (0.0, 0.0, 0.0), np.diag([1.0, 2.0, 3.0]))
              + _hand_matrix(1.0, (1.0, 2.0, 0.0), np.zeros((3, 3))))
    totals = totals_of(matrix)
    expected = np.array([[11.0, -4.0, 0.0], [-4.0, 8.0, 0.0], [0.0, 0.0, 19.0]]) / 3.0
    assert totals.mass_kg == pytest.approx(3.0, abs=1e-12)
    np.testing.assert_allclose(totals.cg_m, [1.0 / 3.0, 2.0 / 3.0, 0.0], rtol=0.0, atol=1e-12)
    np.testing.assert_allclose(totals.inertia_cg_kgm2, expected, rtol=0.0, atol=1e-12)
    _check_axes(totals, expected)


def test_totals_of_the_body_alone_gives_its_own_numbers():
    rigid = _hand_body()                                   # cg off the origin, a full inertia
    inertia = np.array(rigid.inertia_cg_kgm2)
    totals = totals_of(mass_matrix_of(inertia, (PointLoad("body", rigid.mass_kg, np.array(rigid.cg_m)),)))
    assert totals.mass_kg == rigid.mass_kg
    np.testing.assert_allclose(totals.cg_m, rigid.cg_m, rtol=0.0, atol=1e-14)
    np.testing.assert_allclose(totals.inertia_cg_kgm2, inertia, rtol=0.0, atol=1e-12)
    _check_axes(totals, inertia)


def test_totals_axes_with_products_of_inertia():
    # A known rotation R of diag(1, 2, 3): column k of R is the principal axis of value k + 1.
    # The rotation is small, so column k is largest and positive along body axis k: the rule
    # gives the columns of R in their order.
    axis = np.array([1.0, 2.0, 3.0]) / np.sqrt(14.0)
    rotation = _rodrigues(axis, 0.4)
    inertia = rotation @ np.diag([1.0, 2.0, 3.0]) @ rotation.T
    totals = totals_of(mass_matrix_of(inertia, (PointLoad("body", 4.0, np.zeros(3)),)))
    np.testing.assert_allclose(totals.inertia_cg_kgm2, inertia, atol=1e-12)
    np.testing.assert_allclose(totals.axes, rotation.T, atol=1e-12)
    np.testing.assert_allclose(totals.principal_kgm2, [1.0, 2.0, 3.0], atol=1e-12)
    np.testing.assert_allclose(totals.gyration_m, np.sqrt(np.array([1.0, 2.0, 3.0]) / 4.0), atol=1e-12)
    _check_axes(totals, inertia)
    # The same axes with other values: the axis of value 3 is near x, so it is axes[0]. The
    # order follows the body axes, not the size of the values.
    inertia = rotation @ np.diag([3.0, 1.0, 2.0]) @ rotation.T
    totals = totals_of(mass_matrix_of(inertia, (PointLoad("body", 4.0, np.zeros(3)),)))
    np.testing.assert_allclose(totals.axes, rotation.T, atol=1e-12)
    np.testing.assert_allclose(totals.principal_kgm2, [3.0, 1.0, 2.0], atol=1e-12)
    _check_axes(totals, inertia)


def test_totals_axes_with_equal_principal_values():
    for values in ([2.0, 2.0, 5.0], [3.0, 3.0, 3.0]):
        inertia = np.diag(values)
        runs = [totals_of(mass_matrix_of(inertia, (PointLoad("body", 2.0, np.zeros(3)),))) for _ in range(2)]
        np.testing.assert_array_equal(runs[0].axes, np.eye(3))
        np.testing.assert_array_equal(runs[0].principal_kgm2, values)
        for name in ("cg_m", "inertia_cg_kgm2", "axes", "principal_kgm2", "gyration_m"):
            np.testing.assert_array_equal(getattr(runs[0], name), getattr(runs[1], name))
        _check_axes(runs[0], inertia)
    # Two equal values and products of inertia: the eigen path. The axes stay unit, at right
    # angles and the same at each run.
    rotation = _rodrigues(np.array([0.0, 0.6, 0.8]), 0.3)
    inertia = rotation @ np.diag([2.0, 2.0, 5.0]) @ rotation.T
    runs = [totals_of(mass_matrix_of(inertia, (PointLoad("body", 2.0, np.zeros(3)),))) for _ in range(2)]
    np.testing.assert_allclose(np.sort(runs[0].principal_kgm2), [2.0, 2.0, 5.0], atol=1e-12)
    np.testing.assert_allclose(runs[0].axes[2], rotation[:, 2], atol=1e-12)   # the axis of 5
    for name in ("axes", "principal_kgm2", "gyration_m"):
        np.testing.assert_array_equal(getattr(runs[0], name), getattr(runs[1], name))
    _check_axes(runs[0], inertia)


def test_the_totals_are_read_only():
    totals = totals_of(mass_matrix_of(np.eye(3), (PointLoad("body", 1.0, np.zeros(3)),)))
    for name in ("cg_m", "inertia_cg_kgm2", "axes", "principal_kgm2", "gyration_m"):
        assert not getattr(totals, name).flags.writeable
