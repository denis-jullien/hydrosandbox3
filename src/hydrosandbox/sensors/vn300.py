"""The VN-300 sensor: the INS solution of a VectorNav VN-300 as truth plus the errors of its
datasheet (sensors design 6.5; numbers and documents in `tests/data/sensors/SOURCE.md`).

- `Vn300Value`: the value of one sample, the fields of the old ROS contract.
- `Vn300Model`: the settings (`hs.Vn300Model`), a `SensorModel` of `hs.SensorSuite`.
- `ImuErrors`, `imu_errors`: the white noise and the bias walk of the gyro and the accelerometer.

Axes. The values are in the axes of the case of the unit. The `Vn300` part gives the case axes x
and z in body axes; the model makes them unit vectors (the part accepts any length), and case
y = z x x. The quaternion is the attitude of the case (case to NED). The words "body" in the field
names are the ROS names: they mean the case axes. With the default axes the case axes are the
body axes. The lever arm is `Vn300.position_m`, in body axes from the body origin.

Limit (stated): a `Vn300` on a joint is read at its place at zero joint angles. The model has no
joint angle.

The read at a sample time `t` (spec 6.2 order: read, filter, then noise):

1. The truth at the lever arm from the step trajectory (`StepTrajectory.at_point`): the rates,
   the specific force (the inertial acceleration minus gravity), the NED velocity and the
   attitude.
2. The window (`filter_window` n, a moving average as the plan names register 85; the
   register was not read): the mean of the exact IMU
   quantities (the rates and the specific force in case axes) at the n internal instants
   `t - k / 400`, k = 0..n-1. The values of earlier steps are kept. At the start of a flight the
   mean uses the values that exist. The quaternion and the velocity are the INS solution: no
   window. The default window is 1 (no window).
3. The errors: white noise (`density_to_sigma` of the density and the bandwidth) and a bias walk
   on the rates and the accelerations; a first-order Gauss-Markov process on the attitude and the
   NED velocity, with a stationary start. Limit (stated): the noise comes after the window, so
   with `filter_window` n > 1 the output white noise is the datasheet value, not divided by
   sqrt(n) as it is when the unit filters its noisy samples.
4. The INS output: each frame change uses the attitude with its error (the output quaternion).
   The velocity in case axes is `R(q)^T` times the NED velocity with its error; the linear
   acceleration is the specific force plus gravity turned by `R(q)^T`, so a tilt error d puts
   about g d in it; its NED value is `R(q)` times it.

Each error stream is a `NoiseSource(seed, ...)`: `name` (gyro and accelerometer), `name +
".attitude"` and `name + ".velocity"`. A sensor name cannot hold ".", so no other sensor has the
stream of these two. The raw IMU (`raw_imu`) has the same errors as the INS
rates and accelerations: `imu_accel_body_ms2` is the specific force with its errors (no INS frame
change), `imu_gyro_rad` equals `omega_rad`.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_name, check_positive, check_real, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import Vn300
from hydrosandbox.sea import Sea
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sensors.element import (
    Clock,
    DelayQueue,
    NoiseSource,
    Sample,
    Status,
    density_to_sigma,
)
from hydrosandbox.sensors.suite import clock_times
from hydrosandbox.sensors.trajectory import StepTrajectory

IMU_RATE_HZ: Final = 400.0
"""The internal rate of the unit, the rate of the IMU and of the navigation output. Origin:
datasheet (UM005, section 3)."""

INS_STATUS_ALIGNED: Final = 0x02
"""The INS status "aligned" in `Vn300Value.ins_status`. The model has no alignment phase: each
sample has this status. Origin: the old ROS contract, as the plan (task 5) gives it ("0x02
aligned"); the INS status register of the unit was not read."""

_WHOLE_TOLERANCE = 1e-9
"""The largest distance of `400 / rate_hz` from a whole number that counts as whole. No source: a
setting."""

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class Vn300Value:
    """The value of one VN-300 sample: the fields of the old ROS contract, in case axes.

    - `quaternion_xyzw`: the attitude of the case, case to NED, scalar last, scalar >= 0.
    - `omega_rad`: the angular rate, rad/s.
    - `vel_ned_ms`, `vel_body_ms`: the velocity of the unit in NED and in case axes, m/s.
    - `linear_accel_ned_ms2`, `linear_accel_body_ms2`: the inertial acceleration of the unit with
      no gravity, m/s^2.
    - `ins_status`: `INS_STATUS_ALIGNED`.
    - `acceleration_valid`: False for the first sample of a flight (no earlier time), True after.
    - `imu_accel_body_ms2`, `imu_gyro_rad`: the raw IMU (the specific force, with gravity, and the
      rate) when the model has `raw_imu`, else None.
    """

    quaternion_xyzw: tuple[float, float, float, float]
    omega_rad: Vec3
    vel_ned_ms: Vec3
    vel_body_ms: Vec3
    linear_accel_ned_ms2: Vec3
    linear_accel_body_ms2: Vec3
    ins_status: int
    acceleration_valid: bool
    imu_accel_body_ms2: Vec3 | None = None
    imu_gyro_rad: Vec3 | None = None


@dataclass(frozen=True)
class Vn300Model:
    """The settings of one VN-300 (`hs.Vn300Model`). `name`: the sensor name of its samples;
    `part`: the name of the `Vn300` part of the craft that gives its place and its axes.

    | Setting | Default | Origin |
    | --- | --- | --- |
    | `rate_hz` | 400 Hz | datasheet (UM005, section 3); the rule `400 / m` for a whole m: a
      rule of this simulator (ruling R4), no source |
    | `delay_s` | 0 s | no source (bench item 6 of the radar roadmap) |
    | `filter_window` | 1 sample (no window) | a setting; register 85 of the unit not read |
    | `gyro_density_dps_rthz` | 0.0035 deg/s/sqrt(Hz) | datasheet |
    | `gyro_bandwidth_hz` | 256 Hz | datasheet |
    | `accel_density_mg_rthz` | 0.14 mg/sqrt(Hz) | datasheet |
    | `accel_bandwidth_hz` | 260 Hz | datasheet |
    | `gyro_bias_stability_dph` | 10 deg/h | datasheet |
    | `accel_bias_stability_mg` | 0.04 mg | datasheet |
    | `pitch_roll_accuracy_deg` | 0.1 deg | datasheet (dynamic) |
    | `heading_accuracy_deg` | 0.3 deg | datasheet |
    | `velocity_accuracy_ms` | 0.05 m/s | datasheet |
    | `raw_imu` | False | a setting |
    | `attitude_tau_s` | 10 s | no source |
    | `velocity_tau_s` | 10 s | no source |

    The white noise sigma is the density times the square root of the bandwidth. The bias walk
    grows by the bias stability (1 sigma) in 3600 s: its sigma per sqrt(s) is the stability
    divided by 60. The 3600 s horizon is a setting; origin: the plan (task 5), no source (the
    datasheet gives a stability, not a horizon). The bias starts at 0 (no source). The attitude
    error is a rotation vector in NED axes, sigmas (pitch and roll, pitch and roll, heading):
    a heading error about the vertical for any mount. The two horizontal sigmas are equal, so
    the tilt error is the same in each heading. The velocity error is in NED axes, sigma
    `velocity_accuracy_ms` on each axis.

    Refused (`InvalidDefinition`): a name that is empty or has '.', a part that is not a text, a
    rate that is not `400 / m`, a negative or not finite number, a bandwidth or a time constant
    that is not above 0, a window that is not a whole number of 1 or more, a `raw_imu` that is not
    a bool. `make_state` refuses a part of the craft that is not a `Vn300`.
    """

    name: str
    part: str
    rate_hz: float = 400.0
    delay_s: float = 0.0
    filter_window: int = 1
    gyro_density_dps_rthz: float = 0.0035
    gyro_bandwidth_hz: float = 256.0
    accel_density_mg_rthz: float = 0.14
    accel_bandwidth_hz: float = 260.0
    gyro_bias_stability_dph: float = 10.0
    accel_bias_stability_mg: float = 0.04
    pitch_roll_accuracy_deg: float = 0.1
    heading_accuracy_deg: float = 0.3
    velocity_accuracy_ms: float = 0.05
    raw_imu: bool = False
    attitude_tau_s: float = 10.0
    velocity_tau_s: float = 10.0

    def __post_init__(self) -> None:
        site = caller_site()
        check_name("VN-300 model", self.name, site)
        owner = owner_text("VN-300 model", self.name)
        if not isinstance(self.part, str):
            raise refused(owner, f"part={self.part!r} is not a text; give the name of a Vn300 "
                          "part", site, field="part")
        rate = check_positive(owner, "rate_hz", self.rate_hz, site)
        every = IMU_RATE_HZ / rate
        if abs(every - round(every)) > _WHOLE_TOLERANCE or round(every) < 1:
            raise refused(owner, f"rate_hz={rate:g} is not 400 / m for a whole m; give 400, 200, "
                          "100, 50, ...", site, field="rate_hz", value=rate)
        if type(self.filter_window) is not int or self.filter_window < 1:
            raise refused(owner, f"filter_window={self.filter_window!r} is not a whole number of "
                          "1 or more", site, field="filter_window")
        if type(self.raw_imu) is not bool:
            raise refused(owner, f"raw_imu={self.raw_imu!r} is not a bool", site, field="raw_imu")
        for label in ("delay_s", "gyro_density_dps_rthz", "accel_density_mg_rthz",
                      "gyro_bias_stability_dph", "accel_bias_stability_mg",
                      "pitch_roll_accuracy_deg", "heading_accuracy_deg", "velocity_accuracy_ms"):
            number = check_real(owner, label, getattr(self, label), site)
            if number < 0.0:
                raise refused(owner, f"{label}={number:g} must be >= 0", site, field=label,
                              value=number)
            object.__setattr__(self, label, number)
        for label in ("gyro_bandwidth_hz", "accel_bandwidth_hz", "attitude_tau_s",
                      "velocity_tau_s"):
            object.__setattr__(self, label, check_positive(owner, label, getattr(self, label),
                                                           site))
        object.__setattr__(self, "rate_hz", rate)

    def make_state(self, craft: Craft, seed: int) -> Vn300State:
        """The state of the sensor at the start of a flight of `craft`."""
        part = craft.part(self.part, Vn300)
        return Vn300State(self, case_to_body(part.x_axis, part.z_axis),
                          np.array(part.position_m, dtype=np.float64), seed)


def case_to_body(x_axis: Vec3, z_axis: Vec3) -> NDArray[np.float64]:
    """The rotation case to body (3, 3): the columns are the unit case axes x, y = z x x, z."""
    x = np.asarray(x_axis, dtype=np.float64)
    z = np.asarray(z_axis, dtype=np.float64)
    x = x / np.linalg.norm(x)
    z = z / np.linalg.norm(z)
    return np.column_stack((x, np.cross(z, x), z))


class ImuErrors:
    """The errors of the gyro and the accelerometer on three axes each: white noise of sigma
    `gyro_sigma` (rad/s) and `accel_sigma` (m/s^2), plus a bias random walk of `gyro_walk`
    (rad/s per sqrt(s)) and `accel_walk` (m/s^2 per sqrt(s)). The bias starts at 0."""

    def __init__(self, noise: NoiseSource, *, gyro_sigma: float, accel_sigma: float,
                 gyro_walk: float, accel_walk: float) -> None:
        self._noise = noise
        self._sigma = np.repeat([gyro_sigma, accel_sigma], 3)
        self._walk = np.repeat([gyro_walk, accel_walk], 3)
        self._bias = np.zeros(6)

    @property
    def gyro_bias(self) -> NDArray[np.float64]:
        """The bias of the gyro now (3,), rad/s."""
        return self._bias[:3].copy()

    @property
    def accel_bias(self) -> NDArray[np.float64]:
        """The bias of the accelerometer now (3,), m/s^2."""
        return self._bias[3:].copy()

    def draw(self, count: int, dt_s: float) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """The errors of `count` instants `dt_s` apart (the bias walks by `dt_s` before each):
        gyro (count, 3) and accelerometer (count, 3)."""
        draws = self._noise.white(1.0, (count, 12))  # one call: the walk, then the white noise
        walk = draws[:, :6] * (self._walk * math.sqrt(dt_s))
        # The sum of one row is the row (bit equal): no `cumsum` (about 2 us) for one instant.
        path = self._bias + (walk if count == 1 else np.cumsum(walk, axis=0))
        self._bias = path[-1].copy()
        total = path + draws[:, 6:] * self._sigma
        return total[:, :3], total[:, 3:]

    def copy(self) -> ImuErrors:
        """A copy with the same stream position and bias."""
        return copy.deepcopy(self)


def imu_errors(model: Vn300Model, seed: int) -> ImuErrors:
    """The gyro and accelerometer errors of `model` in SI units, on the stream
    `NoiseSource(seed, model.name)`: white sigma = density x sqrt(bandwidth) (deg/s to rad/s, mg
    to m/s^2), walk sigma per sqrt(s) = bias stability / sqrt(3600 s) (deg/h to rad/s; the
    3600 s horizon: plan, no source)."""
    return ImuErrors(
        NoiseSource(seed, model.name),
        gyro_sigma=math.radians(density_to_sigma(model.gyro_density_dps_rthz,
                                                 model.gyro_bandwidth_hz)),
        accel_sigma=density_to_sigma(model.accel_density_mg_rthz,
                                     model.accel_bandwidth_hz) * 1e-3 * G_MS2,
        gyro_walk=math.radians(model.gyro_bias_stability_dph / 3600.0) / 60.0,
        accel_walk=model.accel_bias_stability_mg * 1e-3 * G_MS2 / 60.0,
    )


class _GaussMarkov:
    """A first-order Gauss-Markov process on three axes: stationary sigma `sigma` (3,) and time
    constant `tau_s`. Exact step: x = phi x + sigma sqrt(1 - phi^2) w, phi = exp(-dt / tau). It
    starts with a draw of the stationary law."""

    def __init__(self, noise: NoiseSource, sigma: NDArray[np.float64], tau_s: float) -> None:
        self._noise, self._sigma, self._tau_s = noise, sigma, tau_s
        self.value = noise.white(1.0, 3) * sigma

    def advance(self, dt_s: float) -> NDArray[np.float64]:
        phi = math.exp(-dt_s / self._tau_s)
        shock = self._sigma * math.sqrt(1.0 - phi * phi) * self._noise.white(1.0, 3)
        self.value = phi * self.value + shock
        return self.value

    def copy(self) -> _GaussMarkov:
        return copy.deepcopy(self)


def _turned_xyzw(rotvec: NDArray[np.float64],
                 q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """The quaternion (scalar last, scalar >= 0) of the rotation of the rotation vector `rotvec`
    after the rotation `q`: the matrix `Exp(rotvec) @ R(q)` (Hamilton product `p q`)."""
    e0, e1, e2 = rotvec.tolist()
    angle = math.sqrt(e0 * e0 + e1 * e1 + e2 * e2)
    pw = math.cos(0.5 * angle)
    k = 0.5 if angle == 0.0 else math.sin(0.5 * angle) / angle
    px, py, pz = k * e0, k * e1, k * e2
    qx, qy, qz, qw = q
    w = pw * qw - px * qx - py * qy - pz * qz
    x = pw * qx + qw * px + py * qz - pz * qy
    y = pw * qy + qw * py + pz * qx - px * qz
    z = pw * qz + qw * pz + px * qy - py * qx
    sign = -1.0 if w < 0.0 else 1.0
    norm = sign / math.sqrt(w * w + x * x + y * y + z * z)
    return (x * norm, y * norm, z * norm, w * norm)


def quaternion_xyzw(matrix: NDArray[np.float64]) -> tuple[float, float, float, float]:
    """The unit quaternion of a rotation matrix, scalar last, with the scalar >= 0 (Shepperd: the
    largest of the four squares first, so no division by a small number)."""
    # Python floats: the same IEEE operations as on NumPy scalars (bit equal), with no cost of a
    # NumPy scalar per operation (sensors design 10.2).
    (m00, m01, m02), (m10, m11, m12), (m20, m21, m22) = matrix.tolist()
    trace = m00 + m11 + m22
    squares = (trace, m00, m11, m22)
    largest = max(range(4), key=lambda i: squares[i])
    # The four products 4 w (x, y, z) and 4 (x y, x z, y z) from the matrix.
    wx, wy, wz = m21 - m12, m02 - m20, m10 - m01
    xy, xz, yz = m01 + m10, m02 + m20, m12 + m21
    if largest == 0:
        s = 2.0 * math.sqrt(1.0 + trace)
        w, x, y, z = 0.25 * s, wx / s, wy / s, wz / s
    elif largest == 1:
        s = 2.0 * math.sqrt(1.0 + 2.0 * squares[1] - trace)
        w, x, y, z = wx / s, 0.25 * s, xy / s, xz / s
    elif largest == 2:
        s = 2.0 * math.sqrt(1.0 + 2.0 * squares[2] - trace)
        w, x, y, z = wy / s, xy / s, 0.25 * s, yz / s
    else:
        s = 2.0 * math.sqrt(1.0 + 2.0 * squares[3] - trace)
        w, x, y, z = wz / s, xz / s, yz / s, 0.25 * s
    sign = -1.0 if w < 0.0 else 1.0
    norm = math.sqrt(w * w + x * x + y * y + z * z)
    return (sign * x / norm, sign * y / norm, sign * z / norm, sign * w / norm)


def _matrix_xyzw(q: tuple[float, float, float, float]) -> NDArray[np.float64]:
    """The rotation matrix of a unit quaternion, scalar last."""
    x, y, z, w = q
    return np.array((
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - w * z), 2.0 * (x * z + w * y)),
        (2.0 * (x * y + w * z), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - w * x)),
        (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y)),
    ))


def _vec(array: NDArray[np.float64]) -> Vec3:
    x, y, z = array.tolist()
    return (x, y, z)


class Vn300State:
    """The state of one VN-300 in one flight: the internal clock, the window, the error
    processes, the delay queue."""

    def __init__(self, model: Vn300Model, case_to_body: NDArray[np.float64],
                 lever_m: NDArray[np.float64], seed: int) -> None:
        self._model = model
        self._case_to_body = case_to_body
        self._lever = lever_m
        self._clock = Clock(1.0 / IMU_RATE_HZ)
        self._every = round(IMU_RATE_HZ / model.rate_hz)
        self._queue = DelayQueue()
        self._window: list[NDArray[np.float64]] = []
        self._last_s: float | None = None
        self._imu = imu_errors(model, seed)
        tilt = math.radians(model.pitch_roll_accuracy_deg)
        self._attitude = _GaussMarkov(
            NoiseSource(seed, model.name + ".attitude"),
            np.array([tilt, tilt, math.radians(model.heading_accuracy_deg)]), model.attitude_tau_s)
        self._velocity = _GaussMarkov(
            NoiseSource(seed, model.name + ".velocity"),
            np.full(3, model.velocity_accuracy_ms), model.velocity_tau_s)

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """Sample the step at the instants of the 400 Hz clock that are output instants, and give
        the samples that become available in the step."""
        del sea
        window = self._model.filter_window
        period = self._clock.period_s
        for t in clock_times(self._clock, trajectory):
            output = round(t / period) % self._every == 0
            if not output and window == 1:
                continue
            exact, case_to_ned, velocity_ned = self._truth(trajectory, t)
            self._window.append(exact)
            del self._window[:-window]
            if output:
                self._queue.push(self._sample(t, case_to_ned, velocity_ned))
        return self._queue.release(trajectory.t_start_s, trajectory.t_end_s)

    def _truth(self, trajectory: StepTrajectory, t: float) -> tuple[
            NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
        """The exact IMU quantities at `t` in case axes (2, 3): the rates and the specific force
        (the inertial acceleration minus gravity); the rotation case to NED; the NED velocity."""
        point = trajectory.at_point(self._lever, t)
        body_to_ned = point.body_to_ned
        # Rows v^T C are the case components C^T v. Gravity in body axes is G times the third
        # row of the body to NED rotation.
        in_body = np.array((point.rates, point.acceleration_body - G_MS2 * body_to_ned[2]))
        return in_body @ self._case_to_body, body_to_ned @ self._case_to_body, point.velocity_ned

    def _sample(self, t: float, case_to_ned: NDArray[np.float64],
                velocity_ned: NDArray[np.float64]) -> Sample:
        model = self._model
        first = self._last_s is None
        dt = 0.0 if self._last_s is None else t - self._last_s
        self._last_s = t
        window = self._window
        mean = window[0] if len(window) == 1 else np.mean(window, axis=0)
        gyro_error, accel_error = self._imu.draw(1, dt)
        attitude_error = self._attitude.advance(dt)
        velocity = velocity_ned + self._velocity.advance(dt)
        omega = mean[0] + gyro_error[0]
        specific = mean[1] + accel_error[0]
        # The INS output: each frame change uses the attitude with its error (`estimate`, case to
        # NED). Gravity is removed with it too, so a tilt error d leaks g d into the linear
        # acceleration, as in an INS.
        quaternion = _turned_xyzw(attitude_error, quaternion_xyzw(case_to_ned))
        estimate = _matrix_xyzw(quaternion)
        linear = specific + G_MS2 * estimate[2]
        raw = model.raw_imu
        value = Vn300Value(
            quaternion_xyzw=quaternion,
            omega_rad=_vec(omega),
            vel_ned_ms=_vec(velocity),
            vel_body_ms=_vec(estimate.T @ velocity),
            linear_accel_ned_ms2=_vec(estimate @ linear),
            linear_accel_body_ms2=_vec(linear),
            ins_status=INS_STATUS_ALIGNED,
            acceleration_valid=not first,
            imu_accel_body_ms2=_vec(specific) if raw else None,
            imu_gyro_rad=_vec(omega) if raw else None,
        )
        return Sample(model.name, t, t + model.delay_s, value, Status.OK)

    def copy(self) -> Vn300State:
        """A copy that shares no changing value with this state (the window arrays are not
        changed in place)."""
        other = copy.copy(self)
        other._queue = self._queue.copy()
        other._window = list(self._window)
        other._imu = self._imu.copy()
        other._attitude = self._attitude.copy()
        other._velocity = self._velocity.copy()
        return other
