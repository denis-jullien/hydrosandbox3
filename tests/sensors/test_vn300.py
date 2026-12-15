"""The VN-300 sensor model (sensors design 6.5 and 7; plan task 5).

The tests drive the state of the model with step trajectories made here (no simulator, no GPU).
The step edges are `k * 0.005` s, as `sim.advance` makes them. The datasheet numbers are in
`tests/data/sensors/SOURCE.md`.
"""

import dataclasses
import math
from typing import Any

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sensors.element import NoiseSource, Sample, Status
from hydrosandbox.sensors.trajectory import StepEnd, trajectory_of
from hydrosandbox.sensors.vn300 import Vn300Model, Vn300Value, imu_errors, quaternion_xyzw

DT_S = 0.005
G_MS2 = 9.80665
AF = hs.Airfoil.naca4("0012")
QUIET: dict[str, Any] = {
    "gyro_density_dps_rthz": 0.0, "accel_density_mg_rthz": 0.0, "gyro_bias_stability_dph": 0.0,
    "accel_bias_stability_mg": 0.0, "pitch_roll_accuracy_deg": 0.0, "heading_accuracy_deg": 0.0,
    "velocity_accuracy_ms": 0.0,
}
"""The settings of a model with no error."""


def _craft(position=(0.0, 0.0, 0.0), **axes):
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.0, 0.5), 0.1, AF)))
    body = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, 2.0, 3.0))
    return hs.Craft("c", [strut, hs.Vn300("imu", position, **axes)], body=body)


def _yaw_q(angle):
    return np.array([np.cos(angle / 2), 0.0, 0.0, np.sin(angle / 2)])


def _yaw_end(time_s, rate0, alpha):
    """The end of a step of a yaw turn about the body origin with the yaw rate
    `rate0 + alpha t`."""
    angle = rate0 * time_s + 0.5 * alpha * time_s ** 2
    nu = np.array([0.0, 0.0, 0.0, 0.0, 0.0, rate0 + alpha * time_s])
    return StepEnd(time_s, np.zeros(3), _yaw_q(angle), nu)


def _yaw_steps(count, rate0=0.0, alpha=0.0):
    """`count` step trajectories of the yaw turn, from step 0."""
    accel = np.array([0.0, 0.0, 0.0, 0.0, 0.0, alpha])
    return [trajectory_of(_yaw_end(k * DT_S, rate0, alpha), _yaw_end((k + 1) * DT_S, rate0, alpha),
                          accel) for k in range(count)]


def _rest(duration_s):
    """One trajectory of a craft at rest, level, from 0 to `duration_s`."""
    end = StepEnd(0.0, np.zeros(3), _yaw_q(0.0), np.zeros(6))
    return trajectory_of(end, end._replace(time_s=duration_s), np.zeros(6))


def _run(model, trajectories, seed=0, craft=None):
    """The samples of each step."""
    state = model.make_state(_craft() if craft is None else craft, seed)
    return [state.step(trajectory, None) for trajectory in trajectories]


def _flat(steps):
    return [sample for samples in steps for sample in samples]


def _rotvec(matrix):
    """The rotation vector of a small rotation matrix."""
    return 0.5 * np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0],
                           matrix[1, 0] - matrix[0, 1]])


def _matrix_xyzw(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def test_rate_and_delay():
    steps = _run(Vn300Model("imu", "imu", **QUIET), _yaw_steps(6))
    assert [len(samples) for samples in steps] == [2] * 6
    assert [s.t_sample_s for s in steps[0]] == [0.0, 0.0025]
    late = _run(Vn300Model("imu", "imu", delay_s=0.01, **QUIET), _yaw_steps(6))
    assert [len(samples) for samples in late] == [0, 0, 2, 2, 2, 2]
    assert [s.t_sample_s for s in late[2]] == [0.0, 0.0025]
    assert [s.t_available_s for s in late[2]] == pytest.approx([0.01, 0.0125])
    times = [s.t_sample_s for s in _flat(late)]
    assert times == sorted(set(times)) and len(times) == 8  # none lost, none twice
    assert all(isinstance(s, Sample) and s.status is Status.OK and s.reason is None
               for s in _flat(steps))


def test_rate_divides_the_imu_rate():
    steps = _run(Vn300Model("imu", "imu", rate_hz=100.0, **QUIET), _yaw_steps(8))
    assert [s.t_sample_s for s in _flat(steps)] == pytest.approx([0.0, 0.01, 0.02, 0.03])
    with pytest.raises(InvalidDefinition, match="rate_hz"):
        Vn300Model("imu", "imu", rate_hz=300.0)


def test_truth_at_lever_arm():
    # Yaw rate 1 rad/s about the body origin, the unit 1 m forward: v = w x r = (0, 1, 0) m/s and
    # a = w x (w x r) = (-1, 0, 0) m/s^2 (toward the axis of the turn).
    craft = _craft(position=(1.0, 0.0, 0.0))
    samples = _flat(_run(Vn300Model("imu", "imu", **QUIET), _yaw_steps(3, rate0=1.0), craft=craft))
    for sample in samples:
        value = sample.value
        angle = 1.0 * sample.t_sample_s
        assert np.allclose(value.vel_body_ms, [0.0, 1.0, 0.0], atol=1e-12)
        assert np.allclose(value.vel_ned_ms, [-np.sin(angle), np.cos(angle), 0.0], atol=1e-9)
        assert np.allclose(value.linear_accel_body_ms2, [-1.0, 0.0, 0.0], atol=1e-12)
        assert np.allclose(value.linear_accel_ned_ms2, [-np.cos(angle), -np.sin(angle), 0.0],
                           atol=1e-9)
        assert np.allclose(value.omega_rad, [0.0, 0.0, 1.0], atol=1e-12)
        truth = _yaw_q(angle)  # scalar first
        assert np.allclose(value.quaternion_xyzw, [*truth[1:], truth[0]], atol=1e-9)
        assert value.ins_status == 0x02


def test_values_are_in_the_sensor_axes_from_axes_of_any_length():
    # Case x along body +y, case z along body +z (lengths 2 and 3: the model makes them unit).
    # Case y = z x x = body -x. A roll rate p (body x) reads -p on case y.
    craft = _craft(x_axis=(0.0, 2.0, 0.0), z_axis=(0.0, 0.0, 3.0))
    p = 0.4
    end0 = StepEnd(0.0, np.zeros(3), _yaw_q(0.0), np.array([2.0, 0.0, 0.0, p, 0.0, 0.0]))
    end1 = StepEnd(DT_S, np.array([2.0 * DT_S, 0.0, 0.0]),
                   np.array([np.cos(p * DT_S / 2), np.sin(p * DT_S / 2), 0.0, 0.0]), end0.nu)
    (first, _), = _run(Vn300Model("imu", "imu", **QUIET), [trajectory_of(end0, end1, np.zeros(6))],
                       craft=craft)
    value = first.value
    assert np.allclose(value.omega_rad, [0.0, -p, 0.0], atol=1e-12)
    assert np.allclose(value.vel_body_ms, [0.0, -2.0, 0.0], atol=1e-12)
    # The attitude of the case: case to NED is the body to NED (identity at t = 0) times the
    # case to body matrix with the columns x = (0,1,0), y = (-1,0,0), z = (0,0,1).
    case_to_ned = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert np.allclose(_matrix_xyzw(value.quaternion_xyzw), case_to_ned, atol=1e-12)
    # The raw accelerometer of a level case: gravity on case z.
    raw = Vn300Model("imu", "imu", raw_imu=True, **QUIET)
    (first, _), = _run(raw, [trajectory_of(end0, end1, np.zeros(6))], craft=craft)
    assert np.allclose(first.value.imu_accel_body_ms2, [0.0, 0.0, -G_MS2], atol=1e-12)


def test_gravity_removed_and_raw():
    # A level unit at rest. An accelerometer reads the specific force, the acceleration minus
    # gravity: the support pushes the unit up, so the raw z (down) is -9.80665 m/s^2. The linear
    # acceleration has gravity removed: 0.
    (first, second), = _run(Vn300Model("imu", "imu", raw_imu=True, **QUIET), [_rest(DT_S)])
    for value in (first.value, second.value):
        assert value.linear_accel_body_ms2 == (0.0, 0.0, 0.0)
        assert value.linear_accel_ned_ms2 == (0.0, 0.0, 0.0)
        assert value.imu_accel_body_ms2 == (0.0, 0.0, -G_MS2)
        assert value.imu_gyro_rad == (0.0, 0.0, 0.0)
    (plain, _), = _run(Vn300Model("imu", "imu", **QUIET), [_rest(DT_S)])
    assert plain.value.imu_accel_body_ms2 is None and plain.value.imu_gyro_rad is None


def test_acceleration_valid_after_the_first_sample():
    samples = _flat(_run(Vn300Model("imu", "imu", **QUIET), _yaw_steps(2)))
    assert [s.value.acceleration_valid for s in samples] == [False, True, True, True]


def test_noise_matches_datasheet():
    # 20000 samples (50 s) at zero motion. Gyro white noise: 0.0035 deg/s/sqrt(Hz) in 256 Hz
    # (datasheet): 0.056 deg/s. The bias walk adds about 3e-4 deg/s in 50 s: below the band.
    # The accelerometer is read on the raw IMU: the INS linear acceleration also has the tilt
    # leak of the attitude error (g times 0.1 deg, about 0.017 m/s^2).
    (samples,) = _run(Vn300Model("imu", "imu", raw_imu=True), [_rest(50.0)], seed=3)
    gyro = np.degrees(np.array([s.value.omega_rad for s in samples]))
    assert len(samples) == 20000
    expected = 0.0035 * math.sqrt(256.0)
    assert np.std(gyro, axis=0) == pytest.approx([expected] * 3, rel=0.03)
    accel = np.array([s.value.imu_accel_body_ms2 for s in samples])
    expected_accel = 0.14e-3 * G_MS2 * math.sqrt(260.0)
    assert np.std(accel, axis=0) == pytest.approx([expected_accel] * 3, rel=0.03)


def test_bias_stability():
    # The bias walk: 1-sigma growth over 1 h equals the bias stability (10 deg/h, 0.04 mg). The
    # walk is driven directly at 400 Hz for 3600 s (1.44 M instants; the truth is not needed).
    # Band: 10 seeds x 3 axes give 30 values; the sample sigma is inside a factor 2 of the
    # stability (about 5 sigma of the sample spread).
    # The errors are those that the state of the model uses (`imu_errors`), with the white
    # noise off so that the bias is read alone.
    model = Vn300Model("imu", "imu", gyro_density_dps_rthz=0.0, accel_density_mg_rthz=0.0)
    gyro_end, accel_end = [], []
    for seed in range(10):
        errors = imu_errors(model, seed)
        for _ in range(10):  # 10 parts of 144000 instants: less memory
            errors.draw(144_000, 1.0 / 400.0)
        gyro_end.append(errors.gyro_bias)
        accel_end.append(errors.accel_bias)
    gyro_dph = math.degrees(float(np.sqrt(np.mean(np.square(gyro_end))))) * 3600.0
    accel_mg = float(np.sqrt(np.mean(np.square(accel_end)))) / G_MS2 * 1e3
    assert 5.0 < gyro_dph < 20.0
    assert 0.02 < accel_mg < 0.08


def test_attitude_error_sigma():
    # The attitude error is a first-order Gauss-Markov process: its stationary sigma does not
    # depend on the time constant. A short time constant (2.5 ms, one sample) makes the 4000
    # samples nearly independent. Pitch and roll 0.1 deg, yaw 0.3 deg (datasheet).
    (samples,) = _run(Vn300Model("imu", "imu", attitude_tau_s=0.0025), [_rest(10.0)], seed=5)
    error = np.degrees([_rotvec(_matrix_xyzw(s.value.quaternion_xyzw)) for s in samples])
    roll, pitch, yaw = np.std(error, axis=0)
    assert pitch == pytest.approx(0.1, rel=0.10)
    assert roll == pytest.approx(0.1, rel=0.10)
    assert yaw == pytest.approx(0.3, rel=0.10)


def test_velocity_error_sigma():
    # Gauss-Markov per NED axis, sigma 0.05 m/s (datasheet), a short time constant as above.
    (samples,) = _run(Vn300Model("imu", "imu", velocity_tau_s=0.0025), [_rest(10.0)], seed=6)
    velocity = np.array([s.value.vel_ned_ms for s in samples])
    assert np.std(velocity, axis=0) == pytest.approx([0.05] * 3, rel=0.10)


def test_filter_window_average():
    # A yaw rate that grows (alpha 2 rad/s^2): the rate and the lever acceleration change at each
    # internal instant. Window 4: the mean of the exact values at t - k/400, k = 0..3, read
    # across the step edges. The first samples of a flight use the values that exist.
    craft = _craft(position=(1.0, 0.5, 0.0))
    steps = _yaw_steps(6, rate0=0.5, alpha=2.0)
    exact = _flat(_run(Vn300Model("imu", "imu", **QUIET), steps, craft=craft))
    window = _flat(_run(Vn300Model("imu", "imu", filter_window=4, **QUIET), steps, craft=craft))
    assert [s.t_sample_s for s in window] == [s.t_sample_s for s in exact]
    for i, sample in enumerate(window):
        used = exact[max(0, i - 3): i + 1]
        for field in ("omega_rad", "linear_accel_body_ms2"):
            mean = np.mean([getattr(s.value, field) for s in used], axis=0)
            assert np.allclose(getattr(sample.value, field), mean, atol=1e-12), (i, field)
        # The INS solution is not filtered.
        assert sample.value.quaternion_xyzw == exact[i].value.quaternion_xyzw
        assert sample.value.vel_ned_ms == exact[i].value.vel_ned_ms
    assert not np.allclose(window[-1].value.linear_accel_body_ms2,
                           exact[-1].value.linear_accel_body_ms2)


def test_ins_outputs_use_the_attitude_with_its_error():
    # One rule for the INS output: each frame change uses the output attitude (with its error).
    # So the case-axes velocity and the NED linear acceleration follow from the output
    # quaternion and the other output values. All errors on, a turn with a lever arm.
    craft = _craft(position=(1.0, 0.5, -0.2))
    model = Vn300Model("imu", "imu", attitude_tau_s=0.01)
    samples = _flat(_run(model, _yaw_steps(4, rate0=0.5, alpha=2.0), seed=4, craft=craft))
    for sample in samples:
        value = sample.value
        case_to_ned = _matrix_xyzw(value.quaternion_xyzw)
        assert np.allclose(value.vel_body_ms, case_to_ned.T @ value.vel_ned_ms, atol=1e-9)
        assert np.allclose(value.linear_accel_ned_ms2,
                           case_to_ned @ value.linear_accel_body_ms2, atol=1e-9)


def test_tilt_error_leaks_gravity_into_the_linear_acceleration():
    # A level unit at rest with an attitude error d (a long time constant: d is about constant).
    # The INS removes gravity with its own attitude, so the linear acceleration in case axes is
    # g (-d_y, d_x, 0) to first order (a pitch error d_y > 0 makes the INS expect gravity on -x).
    # Here 1 deg tilt sigmas give |d| of about 0.02 rad: a leak of about 0.2 m/s^2. No heading
    # error: with d_z = 0 the next term of the case x and y leak is of third order.
    errors_only = {**QUIET, "pitch_roll_accuracy_deg": 1.0}
    model = Vn300Model("imu", "imu", attitude_tau_s=1e6, raw_imu=True, **errors_only)
    for seed in range(3):
        (first, _), = _run(model, [_rest(DT_S)], seed=seed)
        value = first.value
        case_to_ned = _matrix_xyzw(value.quaternion_xyzw)
        d = _rotvec(case_to_ned)  # the truth is the identity
        assert np.linalg.norm(d[:2]) > 1e-3
        assert np.allclose(value.linear_accel_body_ms2,
                           G_MS2 * case_to_ned[2] - np.array([0.0, 0.0, G_MS2]), atol=1e-12)
        assert np.allclose(value.linear_accel_body_ms2[:2], G_MS2 * np.array([-d[1], d[0]]),
                           rtol=2e-3, atol=1e-6)
        assert value.imu_accel_body_ms2 == (0.0, 0.0, -G_MS2)  # the raw IMU has no INS frame


def test_seed_repeats_and_copy_is_independent():
    model = Vn300Model("imu", "imu")
    craft = _craft()
    steps = _yaw_steps(4, rate0=0.3)
    first = _flat(_run(model, steps, seed=11))
    assert first == _flat(_run(model, steps, seed=11))
    assert first != _flat(_run(model, steps, seed=12))
    state = model.make_state(craft, 11)
    state.step(steps[0], None)
    twin = state.copy()
    ahead = [state.step(trajectory, None) for trajectory in steps[1:]]
    assert [twin.step(trajectory, None) for trajectory in steps[1:]] == ahead
    assert _flat([first[:2], *ahead]) == first


def test_error_streams_cannot_collide_with_another_sensor():
    # The attitude error of the sensor "imu" uses the stream "imu.attitude". A sensor name cannot
    # hold ".", so no other sensor has that stream. The pair that collided with the old
    # separator "/": the sensor "imu/attitude" (a valid name) and the attitude stream of "imu".
    attitude_only = {**QUIET, "pitch_roll_accuracy_deg": 1.0, "heading_accuracy_deg": 1.0}
    model = Vn300Model("imu", "imu", attitude_tau_s=1e6, **attitude_only)
    (first, _), = _run(model, [_rest(DT_S)], seed=9)
    drawn = np.degrees(_rotvec(_matrix_xyzw(first.value.quaternion_xyzw)))
    assert np.allclose(drawn, NoiseSource(9, "imu.attitude").white(1.0, 3), rtol=1e-3)
    # The first draws of the stream of the sensor "imu/attitude" (its gyro and accelerometer
    # stream) are not the attitude error of "imu".
    assert not np.allclose(drawn, NoiseSource(9, "imu/attitude").white(1.0, 3), rtol=0.1)
    with pytest.raises(InvalidDefinition, match="name"):
        Vn300Model("imu.attitude", "imu")


def test_field_set_equals_ros_contract():
    # The fields of the old ROS contract (the list of the plan, task 5), in this order.
    contract = ["quaternion_xyzw", "omega_rad", "vel_ned_ms", "vel_body_ms", "linear_accel_ned_ms2",
                "linear_accel_body_ms2", "ins_status", "acceleration_valid", "imu_accel_body_ms2",
                "imu_gyro_rad"]
    assert [f.name for f in dataclasses.fields(Vn300Value)] == contract


@pytest.mark.parametrize(("field", "value"), [
    ("rate_hz", 0.0), ("rate_hz", 399.0), ("delay_s", -0.001), ("filter_window", 0),
    ("filter_window", 2.0), ("gyro_density_dps_rthz", -1.0), ("gyro_bandwidth_hz", 0.0),
    ("heading_accuracy_deg", float("nan")), ("attitude_tau_s", 0.0), ("velocity_tau_s", -1.0),
    ("raw_imu", 1), ("name", ""), ("part", 3),
])
def test_bad_settings_refused(field, value):
    settings = {"name": "imu", "part": "imu", field: value}
    with pytest.raises(InvalidDefinition, match=field):
        Vn300Model(**settings)


def test_part_must_be_a_vn300():
    with pytest.raises(InvalidDefinition, match="not a Vn300"):
        Vn300Model("imu", "strut").make_state(_craft(), 0)


def test_model_is_exported():
    assert hs.Vn300Model is Vn300Model and "Vn300Model" in hs.__all__


@pytest.mark.parametrize("axis", [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
                                  (0.3, -0.8, 0.5)])
@pytest.mark.parametrize("angle", [0.0, 0.4, 2.0, np.pi])
def test_quaternion_of_a_matrix(axis, angle):
    # Each branch of the conversion (the largest of w, x, y, z): the matrix of the result is the
    # matrix, and the scalar is >= 0.
    k = np.array(axis) / np.linalg.norm(axis)
    q = (*(np.sin(angle / 2) * k), np.cos(angle / 2))
    found = quaternion_xyzw(_matrix_xyzw(q))
    assert np.allclose(_matrix_xyzw(found), _matrix_xyzw(q), atol=1e-12)
    assert found[3] >= 0.0 and np.isclose(np.linalg.norm(found), 1.0)
