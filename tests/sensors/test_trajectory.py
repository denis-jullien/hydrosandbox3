# tests/sensors/test_trajectory.py
import numpy as np
import pytest

from hydrosandbox.sensors.trajectory import StepEnd, trajectory_of


def _yaw_q(angle):
    return np.array([np.cos(angle / 2), 0.0, 0.0, np.sin(angle / 2)])


def _yaw_matrix(angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _straight(speed=3.0, dt=0.005):
    start = StepEnd(1.0, np.array([1.0, 2.0, 3.0]), _yaw_q(0.0), np.array([speed, 0, 0, 0, 0, 0.0]))
    end = StepEnd(1.0 + dt, np.array([1.0 + speed * dt, 2.0, 3.0]), _yaw_q(0.0), start.nu.copy())
    return start, end, np.zeros(6)


def _turning(rate=0.2, dt=0.005):
    nu = np.array([0.0, 0.0, 0.0, 0.0, 0.0, rate])
    start = StepEnd(0.0, np.zeros(3), _yaw_q(0.0), nu)
    end = StepEnd(dt, np.zeros(3), _yaw_q(rate * dt), nu.copy())
    return start, end, np.zeros(6)


def test_constant_velocity_exact():
    start, end, acc = _straight()
    traj = trajectory_of(start, end, acc)
    for t in np.linspace(start.time_s, end.time_s, 7):
        expected = start.position_ned + np.array([3.0 * (t - start.time_s), 0.0, 0.0])
        assert np.allclose(traj.position_ned(t), expected, atol=1e-12)
    last = traj.at_point([0.0, 0.0, 0.0], end.time_s)
    assert np.allclose(last.position_ned, end.position_ned, atol=1e-12)
    assert np.allclose(last.velocity_body, end.nu[:3])


def test_constant_rate_attitude():
    start, end, acc = _turning()
    traj = trajectory_of(start, end, acc)
    mid = 0.5 * (start.time_s + end.time_s)
    assert np.allclose(traj.rotation(mid), _yaw_matrix(0.2 * (mid - start.time_s)), atol=1e-9)


def test_ends_match():
    q0 = _yaw_q(0.3)
    q1 = _yaw_q(0.31)
    start = StepEnd(2.0, np.array([0.0, 1.0, 2.0]), q0, np.array([2.0, 0.1, 0.0, 0.0, 0.1, 0.3]))
    end = StepEnd(2.01, np.array([0.02, 1.0, 2.0]), q1, np.array([2.1, 0.0, 0.1, 0.0, 0.2, 0.3]))
    traj = trajectory_of(start, end, np.zeros(6))
    assert (traj.t_start_s, traj.t_end_s) == (2.0, 2.01)
    for step_end, t in ((start, 2.0), (end, 2.01)):
        assert np.array_equal(traj.position_ned(t), step_end.position_ned)
        assert np.allclose(traj.rotation(t), _yaw_matrix(2 * np.arctan2(step_end.attitude[3],
                                                                         step_end.attitude[0])),
                           atol=1e-15)
        assert np.array_equal(traj.nu(t), step_end.nu)


def test_lever_arm_velocity():
    start, end, acc = _turning(rate=1.0)
    traj = trajectory_of(start, end, acc)
    point = traj.at_point([1.0, 0.0, 0.0], 0.0025)
    assert np.allclose(point.velocity_body, [0.0, 1.0, 0.0])
    assert np.allclose(point.velocity_ned, traj.rotation(0.0025) @ [0.0, 1.0, 0.0])
    assert np.array_equal(point.body_to_ned, traj.rotation(0.0025))


def test_lever_arm_acceleration_centripetal():
    start, end, acc = _turning(rate=1.0)
    traj = trajectory_of(start, end, acc)
    point = traj.at_point([1.0, 0.0, 0.0], 0.0025)
    assert np.allclose(point.acceleration_body, [-1.0, 0.0, 0.0])


def test_lever_arm_acceleration_angular_part():
    # a yaw rate that grows by 0.5 rad/s in 0.005 s: alpha = 100 rad/s^2; alpha x r = (0,100,0)
    start = StepEnd(0.0, np.zeros(3), _yaw_q(0.0), np.zeros(6))
    end = StepEnd(0.005, np.zeros(3), _yaw_q(0.0), np.array([0, 0, 0, 0, 0, 0.5]))
    traj = trajectory_of(start, end, np.array([0, 0, 0, 0, 0, 100.0]))
    point = traj.at_point([1.0, 0.0, 0.0], 0.0)
    assert np.allclose(point.acceleration_body, [0.0, 100.0, 0.0])


def test_time_outside_step_refused():
    start, end, acc = _straight()
    traj = trajectory_of(start, end, acc)
    with pytest.raises(ValueError, match="inside"):
        traj.position_ned(start.time_s - 1e-9)
    with pytest.raises(ValueError, match="inside"):
        traj.at_point([0.0, 0.0, 0.0], end.time_s + 1e-9)
    traj.rotation(end.time_s + 1e-13)  # inside the tolerance


def test_step_without_length_refused():
    start, _, acc = _straight()
    with pytest.raises(ValueError, match="after"):
        trajectory_of(start, start, acc)


def test_steady_turn_acceleration_has_the_transport_term():
    # A steady turn: surge 6 m/s, yaw rate 0.2 rad/s, d(nu)/dt = 0. The inertial acceleration of the
    # body origin is w x v = (0, u r, 0) = (0, 1.2, 0) m/s^2 in body axes (toward the centre of the
    # turn, starboard for a positive yaw rate). The finite difference of the NED velocity, turned
    # to body axes, gives the same value to O(h^2) of the Hermite curve: 1e-6 m/s^2 is the band.
    u, r, h = 6.0, 0.2, 0.005
    nu = np.array([u, 0.0, 0.0, 0.0, 0.0, r])
    end_place = np.array([u * np.sin(r * h) / r, u * (1 - np.cos(r * h)) / r, 0.0])
    traj = trajectory_of(StepEnd(0.0, np.zeros(3), _yaw_q(0.0), nu),
                         StepEnd(h, end_place, _yaw_q(r * h), nu.copy()), np.zeros(6))
    t, eps = 0.5 * h, 1e-5
    for lever in ([0.0, 0.0, 0.0], [1.0, -0.5, 0.3]):
        point = traj.at_point(lever, t)
        rate = (traj.at_point(lever, t + eps).velocity_ned
                - traj.at_point(lever, t - eps).velocity_ned) / (2 * eps)
        assert np.allclose(point.acceleration_body, traj.rotation(t).T @ rate, atol=1e-6)
    assert np.allclose(traj.at_point([0.0, 0.0, 0.0], t).acceleration_body, [0.0, u * r, 0.0],
                       atol=1e-12)


def _numpy_rotation(q0, q1, s):
    """The slerp and the matrix of the trajectory in their NumPy form (`np.arccos`, `np.sin`,
    `np.linalg.norm`, NumPy arrays)."""
    dot = float(q0 @ q1)
    if dot < 0.0:
        q1, dot = -q1, -dot
    angle = np.arccos(dot)
    q = (np.sin((1 - s) * angle) * q0 + np.sin(s * angle) * q1) / np.sin(angle)
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


BAND = 1e-12
"""The relative and absolute band of `test_point_motion_is_the_numpy_vector_form_to_the_rounding`."""


def test_point_motion_is_the_numpy_vector_form_to_the_rounding():
    """`at_point` is the compiled kernel `kernels.point_motion` (sensors design 10.2): its own
    order of the sums, so its values are the vector form with `np.cross`, `np.arccos`, `np.sin`,
    `np.linalg.norm` and NumPy arrays to the rounding (a few units of 1e-16 of the size of each
    term; the band 1e-12 relative and 1e-12 absolute), on random steps, levers and times."""
    rng = np.random.default_rng(20261215)
    for _ in range(200):
        q0, q1 = rng.normal(size=4), rng.normal(size=4)
        nu0, nu1, acc = rng.normal(size=6) * 3.0, rng.normal(size=6) * 3.0, rng.normal(size=6)
        p0, p1 = rng.normal(size=3) * 10.0, rng.normal(size=3) * 10.0
        h = 0.0025
        q0, q1 = q0 / np.linalg.norm(q0), q1 / np.linalg.norm(q1)
        traj = trajectory_of(StepEnd(1.0, p0, q0, nu0), StepEnd(1.0 + h, p1, q1, nu1), acc)
        lever, t = rng.normal(size=3), 1.0 + h * float(rng.uniform())
        length = traj.t_end_s - traj.t_start_s
        s = (t - traj.t_start_s) / length
        nu = (1 - s) * nu0 + s * nu1
        rates, alpha = nu[3:], (nu1[3:] - nu0[3:]) / length
        rotation = _numpy_rotation(q0, q1, s)
        v0 = _numpy_rotation(q0, q1, 0.0) @ nu0[:3]
        v1 = _numpy_rotation(q0, q1, 1.0) @ nu1[:3]
        h00, h10 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s
        h01, h11 = -2 * s**3 + 3 * s**2, s**3 - s**2
        place = h00 * p0 + h10 * length * v0 + h01 * p1 + h11 * length * v1 + rotation @ lever
        point = traj.at_point(lever, t)
        assert np.allclose(point.position_ned, place, rtol=BAND, atol=BAND)
        assert np.allclose(point.velocity_body, nu[:3] + np.cross(rates, lever), rtol=BAND, atol=BAND)
        assert np.allclose(point.acceleration_body,
                           acc[:3] + np.cross(rates, nu[:3]) + np.cross(alpha, lever)
                           + np.cross(rates, np.cross(rates, lever)), rtol=BAND, atol=BAND)
        assert np.allclose(point.rates, rates, rtol=BAND, atol=BAND)
        assert np.allclose(traj.nu(t), nu, rtol=BAND, atol=BAND)
        assert np.array_equal(point.body_to_ned, traj.rotation(t))
        assert np.allclose(point.body_to_ned, rotation, rtol=BAND, atol=BAND)
        assert np.allclose(point.velocity_ned, rotation @ point.velocity_body, rtol=BAND, atol=BAND)
