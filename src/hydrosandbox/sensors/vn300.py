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
    (rad/s per sqrt(s)) and `accel_walk` (m/s^2 per sqrt(s)). The bias starts at 0. The compiled
    kernel `kernels.imu_errors_into` makes the errors; `Vn300State` gives the same arrays to
    `kernels.vn300_step`."""

    def __init__(self, noise: NoiseSource, *, gyro_sigma: float, accel_sigma: float,
                 gyro_walk: float, accel_walk: float) -> None:
        self._noise = noise
        self._sigma = np.repeat([gyro_sigma, accel_sigma], 3).astype(np.float64)
        self._walk = np.repeat([gyro_walk, accel_walk], 3).astype(np.float64)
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
        from hydrosandbox.kernels import imu_errors_into

        draws = self._noise.white(1.0, (count, 12))  # one call: the walk, then the white noise
        out = np.empty((count, 6))
        imu_errors_into(draws, self._walk, self._sigma, float(dt_s), self._bias, out)
        return out[:, :3], out[:, 3:]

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


def quaternion_xyzw(matrix: NDArray[np.float64]) -> tuple[float, float, float, float]:
    """The unit quaternion of a rotation matrix, scalar last, with the scalar >= 0 (Shepperd: the
    largest of the four squares first, so no division by a small number; the compiled kernel
    `kernels.quaternion_xyzw`)."""
    from hydrosandbox.kernels import quaternion_xyzw

    out = np.empty(4)
    quaternion_xyzw(np.ascontiguousarray(matrix, dtype=np.float64), out)
    x, y, z, w = out.tolist()
    return (x, y, z, w)


class Vn300State:
    """The state of one VN-300 in one flight: the internal clock, the window, the error
    processes, the delay queue. The compiled kernel `kernels.vn300_step` makes the samples of
    one step; this class keeps the clock, the noise draws (NumPy, one call per stream and step),
    the values and the queue."""

    def __init__(self, model: Vn300Model, case_to_body: NDArray[np.float64],
                 lever_m: NDArray[np.float64], seed: int) -> None:
        from hydrosandbox.kernels import vn300_step

        self._samples_of_step = vn300_step
        self._model = model
        self._case_to_body = np.ascontiguousarray(case_to_body, dtype=np.float64)
        self._lever = np.ascontiguousarray(lever_m, dtype=np.float64)
        self._clock = Clock(1.0 / IMU_RATE_HZ)
        self._every = round(IMU_RATE_HZ / model.rate_hz)
        self._queue = DelayQueue()
        self._window = np.zeros((model.filter_window, 6))
        self._window_state = np.zeros(2, dtype=np.int64)
        self._last = np.array([math.nan])
        self._imu = imu_errors(model, seed)
        tilt = math.radians(model.pitch_roll_accuracy_deg)
        attitude_sigma = np.array([tilt, tilt, math.radians(model.heading_accuracy_deg)])
        velocity_sigma = np.full(3, model.velocity_accuracy_ms)
        self._attitude_noise = NoiseSource(seed, model.name + ".attitude")
        self._velocity_noise = NoiseSource(seed, model.name + ".velocity")
        # The two first-order Gauss-Markov errors (attitude, velocity) start with a draw of the
        # stationary law. Exact step in the kernel: x = phi x + sigma sqrt(1 - phi^2) w,
        # phi = exp(-dt / tau).
        self._errors = np.concatenate((self._attitude_noise.white(1.0, 3) * attitude_sigma,
                                       self._velocity_noise.white(1.0, 3) * velocity_sigma))
        self._params = np.array([*attitude_sigma.tolist(), model.attitude_tau_s,
                                 *velocity_sigma.tolist(), model.velocity_tau_s, G_MS2])

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """Sample the step at the instants of the 400 Hz clock that are output instants, and give
        the samples that become available in the step."""
        del sea
        model = self._model
        period, every = self._clock.period_s, self._every
        times = clock_times(self._clock, trajectory)
        outputs = [round(t / period) % every == 0 for t in times]
        if model.filter_window == 1:  # only the output instants are read
            times = tuple(t for t, output in zip(times, outputs, strict=True) if output)
            outputs = [True] * len(times)
        if times:
            first = math.isnan(self._last[0])
            count = sum(outputs)
            out = np.empty((count, 22))
            self._samples_of_step(
                trajectory.packed, self._lever, self._case_to_body, np.array(times),
                np.array(outputs, dtype=np.int64), self._window, self._window_state,
                self._imu._walk, self._imu._sigma, self._imu._bias, self._errors, self._params,
                self._last, self._imu._noise.white(1.0, (count, 12)),
                self._attitude_noise.white(1.0, (count, 3)),
                self._velocity_noise.white(1.0, (count, 3)), out)
            stamps = (t for t, output in zip(times, outputs, strict=True) if output)
            raw = model.raw_imu
            for t, row in zip(stamps, out.tolist(), strict=True):
                omega = (row[4], row[5], row[6])
                value = Vn300Value(
                    quaternion_xyzw=(row[0], row[1], row[2], row[3]),
                    omega_rad=omega,
                    vel_ned_ms=(row[7], row[8], row[9]),
                    vel_body_ms=(row[10], row[11], row[12]),
                    linear_accel_ned_ms2=(row[13], row[14], row[15]),
                    linear_accel_body_ms2=(row[16], row[17], row[18]),
                    ins_status=INS_STATUS_ALIGNED,
                    acceleration_valid=not first,
                    imu_accel_body_ms2=(row[19], row[20], row[21]) if raw else None,
                    imu_gyro_rad=omega if raw else None,
                )
                first = False
                self._queue.push(Sample(model.name, t, t + model.delay_s, value, Status.OK))
        return self._queue.release(trajectory.t_start_s, trajectory.t_end_s)

    def copy(self) -> Vn300State:
        """A copy that shares no changing value with this state."""
        other = copy.copy(self)
        other._queue = self._queue.copy()
        other._window = self._window.copy()
        other._window_state = self._window_state.copy()
        other._last = self._last.copy()
        other._errors = self._errors.copy()
        other._imu = self._imu.copy()
        other._attitude_noise = self._attitude_noise.copy()
        other._velocity_noise = self._velocity_noise.copy()
        return other
