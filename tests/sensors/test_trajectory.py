# tests/sensors/test_trajectory.py
import numpy as np
import pytest

from hydrosandbox.sensors.trajectory import StepEnd, _cross, trajectory_of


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


def test_cross_is_bit_equal_to_numpy_cross():
    rng = np.random.default_rng(20261215)
    for a, b in zip(rng.normal(size=(1000, 3)) * 10.0, rng.normal(size=(1000, 3)) * 10.0,
                    strict=True):
        assert np.array_equal(_cross(a, b), np.cross(a, b))
