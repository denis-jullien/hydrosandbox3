"""The A121 height radar: its frames on the step trajectory and the sea, with the tracker of the
firmware (sensors design 6.4 and 6.7; plan task 8).

- `A121Value`: the value of one valid sample.
- `A121Model`: the settings (`hs.A121Model`), a `SensorModel` of `hs.SensorSuite`.
- `RECOVERY_BACKOFF_MIN_S`, `RECOVERY_BACKOFF_MAX_S`: the waits between recovery attempts.

One frame (the order of the steps):

1. Time. The stamp `t_stamp` is the end of the frame (the data-ready interrupt of the firmware).
   The stamps are `frame_measure_s + k * frame_period_s`: the first frame starts at the start of
   the flight. The value is read at the start of the frame, `t_read = t_stamp -
   frame_measure_s` (sweep 0 starts there). The sample is available at `t_stamp + bus_delay_s`.
2. Pose. The place and the boresight of the `HeightRadar` part at `t_read` from the step
   trajectory (`StepTrajectory.at_point`). The read can fall in an earlier step than the stamp:
   the state keeps the last `ceil(frame_measure_s / dt) + 1` trajectories. A read time before
   the oldest kept trajectory (only when the flight starts after its first frame started) reads
   the start of the oldest trajectory, with the reason `DELAYED_KIND`.
3. Echoes. `echoes_of` on the sea at `t_read` (the calm water with no sea), with the hull echo of
   `hull_strength`.
4. Sweep. On the range grid `start_m + i * step_m`, i = 0 .. `num_points` - 1, the amplitude is
   `sqrt(sum w_j (a_j g(r - R_j))^2)` with `g(x) = exp(-x^2 / (2 echo_width_m^2))` and `w_j` the
   weight of the echo (the quadrature of the cone, `Footprint`): the echoes add in
   power. Origin a212sim (`a212sim/radar.py`, `_facets` and `_frame_iq`: each facet has a
   unit-power complex Gaussian gain, so the mean power of a sum is the sum of the powers; the
   envelope is a Gaussian of the profile width). Then the noise: a complex Gaussian of RMS
   amplitude `noise_floor` on each point (`|clean + n|`), white over the points.
5. Tracker. `a121_distance_process` with the constants of `tracker` changed to the frame period
   (`tracker_at_period`, once at `make_state`).
6. Value. The distance of the tracker plus `range_bias_m` and the range noise (`range_noise_m`,
   one draw per frame) when the tracker measured or acquired a peak; a COASTING value is the
   prediction of the tracker and gets no noise. `saturated` when the largest amplitude of the
   sweep (with its noise) is above `saturation_amplitude`.

Failed frames and the recovery (firmware `drivers/a121/example_processing_peak_interpolation.c`
of `fcs-radar-firmware-a121-ethernet`: `frame_failed`, `recovery_step` and `recover`). A frame
fails only when its read time is in a dropout (`A121Model.dropouts`; the model has no other cause
of a failed measurement). A failed frame is INVALID with `FRAME_FAILED_KIND`. After
`recovery_failed_frames` failed frames in a row the sensor recovers, and each frame is INVALID
with `RECOVERY_KIND` until the first measured frame:

1. The first attempt is at the next frame. An attempt in a dropout fails. The next attempt waits
   `recovery_backoff_s(n)` after failed attempt n (0.1 s, 0.2 s, 0.4 s, 0.8 s, then 1 s).
2. The first attempt out of a dropout succeeds. The init of the radar software runs again, so
   the tracker starts again from its reset state (`recover` runs the init,
   `a121_distance_init` calls `peak_tracker_reset`, `a121_distance.c` line 41). The frames of
   the next `recovery_frames` stamps are in recovery too (the time of the init).
3. Then the frames are measured again, ACQUIRING first.

A failed frame or a frame in recovery has no measurement, so these two reasons come before the
reasons of the water. A frame with no value because of the water (the reasons below) is a frame
that the firmware measured: it never counts toward a recovery, and it sets the count of failed
frames to 0 (`consecutive_failures = 0` after a measured frame).

Invalid frames of the water (status `INVALID`, value None). The reasons, the first that holds:

1. `HOUSING_UNDER_WATER_KIND`, `RADAR_POINTS_AWAY_KIND` (from `echoes_of`);
2. `OUT_OF_RANGE_KIND`: the nearest direct echo is outside the window, from `start_m` to the last
   point of the grid (a truth check: the firmware sees only the tail of the echo);
3. `NO_ECHO_KIND`: the sweep with no noise is below `noise_floor` at each point.

The tracker does not run on an invalid frame, so its state does not change. Limit (stated): the
firmware runs its tracker on each frame it measures, also on a sweep of noise or of the tail of
an echo, so after a gap of frames with no echo its path of COASTING and ACQUIRING statuses
differs from that of the model.

The reason of a valid sample, the first that holds: `LOCKED_ON_HULL_ECHO_KIND` (a fault: the
tracker is locked (MEASURED) and the echo nearest to the peak that it selected, at its
interpolated range, is the hull echo, inside one `echo_width_m` of it; an ACQUIRING frame has no
lock, its value is the largest point of one sweep and the lock comes from the median of the
acquisition frames), `SATURATED_KIND`, `DELAYED_KIND`, then the tracker status
(`COASTING_KIND`, `ACQUIRING_KIND`; none for MEASURED). A sample has one reason, so a frame with
two conditions gives the line of the first only.

Units of the amplitudes (`hull_strength`, `noise_floor`, `saturation_amplitude`,
`A121Value.amplitude`): the peak of the sweep of calm water at normal incidence, with a cone that
holds the glistening zone (about 1 from 12 rays: 1.03 with 12 rays, 0.995 with 192; the
weights of `Footprint`; larger with fewer rays, see `Footprint`). The a212sim SNR is given
against the same peak (flat water, 1 m, nadir).

Not modelled (stated): the amplitude does not change with the range (no `1 / R` law), so the
saturation and the noise floor do not depend on the height; the phases of the echoes (no speckle:
the range noise stands for the per-frame scatter); the correlation of the noise over the points
by the depth filter; the flags `delayed`, `calibration needed`, `recalibrated` of the firmware and
the temperature; a joint angle of a `HeightRadar` on a joint (the part is read at zero joint
angles); the time of a failed fetch. The firmware bench (`doc/a121_stream.rst` lines 603 to 624
of `fcs-radar-firmware-a121-ethernet`) records that a failed fetch blocks about 0.6 s (a failed
recalibration) or 1.02 s (the measure wait runs out), and that a failing recovery attempt takes
30 ms to 0.6 s. The model puts the failed frames on the frame clock and a failed attempt takes
no time, so a short dropout can start a recovery that the firmware would never start.

Each noise stream is a `NoiseSource(seed, ...)`: `name` (the range noise) and `name + ".sweep"`
(the sweep noise). A sensor name cannot hold ".", so no other sensor has these streams.
"""

from __future__ import annotations

import copy
import math
from dataclasses import KW_ONLY, dataclass, field
from typing import Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_name, check_positive, check_real, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import HeightRadar
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.a121_tracker import (
    A121_TRACKER_REF_PERIOD_S,
    MAX_ACQ,
    TrackerConfig,
    tracker_arrays,
    tracker_at_period,
)
from hydrosandbox.sensors.element import Clock, DelayQueue, NoiseSource, Sample, Status
from hydrosandbox.sensors.kinds import (
    ACQUIRING_KIND,
    COASTING_KIND,
    DELAYED_KIND,
    FRAME_FAILED_KIND,
    LOCKED_ON_HULL_ECHO_KIND,
    NO_ECHO_KIND,
    OUT_OF_RANGE_KIND,
    RECOVERY_KIND,
    SATURATED_KIND,
)
from hydrosandbox.sensors.radar_echoes import Echo, Footprint, echoes_of
from hydrosandbox.sensors.suite import clock_times
from hydrosandbox.sensors.trajectory import StepTrajectory

__all__ = [
    "RECOVERY_BACKOFF_MAX_S",
    "RECOVERY_BACKOFF_MIN_S",
    "A121Model",
    "A121State",
    "A121Value",
    "recovery_backoff_s",
]

_FIRMWARE = "fcs-radar-firmware-a121-ethernet"

RECOVERY_BACKOFF_MIN_S: Final = 0.1
"""The wait after the first failed recovery attempt, s. Origin: firmware
(`drivers/a121/a121_policy.h` line 47, `A121_RECOVERY_BACKOFF_MIN_MS` 100; `Kconfig` lines 82 to
84: "A failed recovery is retried after 100 ms, doubling to 1000 ms")."""

RECOVERY_BACKOFF_MAX_S: Final = 1.0
"""The longest wait between recovery attempts, s. Origin: firmware (`a121_policy.h` line 49,
`A121_RECOVERY_BACKOFF_MAX_MS` 1000)."""


def recovery_backoff_s(attempt: int) -> float:
    """The wait after failed recovery attempt `attempt` (0 for the first), s: the minimum, two
    times larger for each attempt, not above the maximum (firmware `a121_recovery_backoff_ms`,
    `a121_policy.c` lines 95 to 104)."""
    wait = RECOVERY_BACKOFF_MIN_S
    for _ in range(attempt):
        if wait >= RECOVERY_BACKOFF_MAX_S:
            break
        wait *= 2.0
    return min(wait, RECOVERY_BACKOFF_MAX_S)

_KEEP_TOLERANCE = 1e-9
"""The tolerance on the ratio of `frame_measure_s` to the step length in the count of the kept
trajectories: a ratio that is a whole number to a float error keeps no extra trajectory. No
source: a setting."""

_TIME_TOLERANCE_S = 1e-12
"""The tolerance of a read time on the edge of a kept trajectory. No source: a setting (the
tolerance of `StepTrajectory`)."""


@dataclass(frozen=True)
class A121Value:
    """The value of one valid A121 sample (the frame record of the firmware, `a121_stream.rst`).

    - `distance_m`: the distance of the tracker (the prediction while COASTING), m.
    - `amplitude`: the amplitude of the sweep at the selected point (0 while COASTING), in units
      of one echo at normal incidence.
    - `saturated`: the largest amplitude of the sweep is above the saturation amplitude.
    - `temperature_c`: not modelled, None.

    The flags `delayed`, `cal_needed` and `recalibrated` of the firmware are not modelled and
    are not in the value."""

    distance_m: float
    amplitude: float
    saturated: bool
    temperature_c: float | None = None


@dataclass(frozen=True)
class A121Model:
    """The settings of one A121 radar (`hs.A121Model`). `name`: the sensor name of its samples;
    `part`: the name of the `HeightRadar` part of the craft that gives its place and its
    boresight. The other settings are keywords. The module docstring gives the frame.

    No default (the values of the real boat). Where the real value is:

    - `frame_period_s`: the firmware measures it at the start (the median of 16 periods less
      5 %; `a121_stream.rst`, "Frame rate"; 380 Hz on the bench).
    - `frame_measure_s`: the time from the start of sweep 0 to the interrupt. It depends on the
      sweeps per frame, the subsweeps, the profile and HWAAS (`a121_stream.rst`, "Frame Time").
    - `footprint`: the beam. A121 datasheet table 8 (half power beam width 53 deg E-plane,
      65 deg H-plane); a lens changes it.
    - `start_m`, `step_m`, `num_points`: the production configuration of the firmware
      (`a121_production.c`, `example_processing_peak_interpolation.c`); the step is 2.5 mm times
      the step length.
    - `range_noise_m`: the standard deviation of the per-frame error. a212sim gives 14.8 mm for
      the A121 emulation at 1 m (`clr_rmse_debiased` of `a121_firmware.json`, branch `A212`).
    - `echo_width_m`: the standard deviation of the echo after the depth filter: the profile
      width (FWHM 80 mm for profile 3, a212sim `PROFILE_FWHM_MM`, SDK docs) and the triangle
      filter of `a121_distance_init`.
    - `noise_floor`: the RMS noise amplitude of the sweep. a212sim `snr_ref_db` (25 dB at HWAAS
      1, flat water, 1 m), plus 10 log10(HWAAS).
    - `saturation_amplitude`: no source. The amplitude of the saturation flag of the radar
      software in these units is not known.

    With a default (default, origin):

    - `tracker`: `TrackerConfig()`, firmware (`Kconfig`, `a121_production.c`).
    - `tracker_ref_period_s`: 1 / 329 s, firmware (`A121_TRACKER_REF_PERIOD_S`).
    - `bus_delay_s`: 0 s, no source (the delay of the bus to the reader).
    - `range_bias_m`: 0 m. In this model the bias of the geometry comes from the echoes of the
      cone (below); a bias that a bench measures on top of it goes here.
    - `hull_strength`: 0 (no hull echo), no source (`echoes_of`).
    - `dropouts`: `()` (no failed frame). Each item is (start time s, duration s): the frames
      whose read time is in [start, start + duration) fail. No source: a scheduled loss of radar
      frames for a test or a bench replay; the bench gaps are 0.5 to 2 s (`a121_stream.rst`).
    - `recovery_failed_frames`: 5, firmware (`Kconfig` lines 78 to 85,
      `A121_RECOVERY_FAILURES`, default 5, range 1 to 255).
    - `recovery_frames`: 10, no source. The firmware recovery holds the enable pin low 10 ms
      (`RECOVERY_EN_LOW_MS`) and then runs the whole init (calibration and the rate probe), whose
      time the firmware does not give.

    The footprint and the bias (the cost and the accuracy). The peak of the sweep of calm water is
    at the power-weighted range of the glistening zone, so the value has a bias of about
    `h * ECHO_MSS / 2` (10 mm at 1 m; sensors design 6.4 item 5, a212sim `physics.rst`). With
    the default of `Footprint` (12 rays) the bias at 1 m on calm water is 8.3 mm at a roll of
    0 deg and 7.7 to 11.5 mm over a roll of 0 to 10 deg; with 192 rays (the converged value) it
    is 9.6 mm, flat to 0.1 mm over the same roll (measured, `tests/sensors/test_a121.py`). The
    cost of an echo set goes up with the ray count (`echoes_of`). a212sim gives 7.6 mm
    (`clr_bias_m`) for its A121 emulation at 1 m: a stated comparison, not a target.

    Refused (`InvalidDefinition`): a name that is empty or has '.', a part that is not a text, a
    period, a reference period, a grid step, an echo width or a saturation amplitude that is not
    above 0; a measurement time that is not in [0, frame_period_s]; a negative or not finite
    delay, noise, strength or noise floor; a bias that is not finite; a footprint that is not a
    `Footprint`, a tracker that is not a `TrackerConfig`; a point count that is not a whole number
    of at least `2 tracker.skip + 1`; a recovery count that is not a whole number of 0 or more; a
    failed-frame count that is not a whole number from 1 to 255; a dropout that is not a pair of
    a finite start of 0 or more and a finite duration above 0.
    `make_state` refuses a part of the craft that is not a `HeightRadar`.
    """

    name: str
    part: str
    _: KW_ONLY
    frame_period_s: float
    frame_measure_s: float
    footprint: Footprint
    start_m: float
    step_m: float
    num_points: int
    range_noise_m: float
    echo_width_m: float
    noise_floor: float
    saturation_amplitude: float
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    tracker_ref_period_s: float = A121_TRACKER_REF_PERIOD_S
    bus_delay_s: float = 0.0
    range_bias_m: float = 0.0
    hull_strength: float = 0.0
    dropouts: tuple[tuple[float, float], ...] = ()
    recovery_failed_frames: int = 5
    recovery_frames: int = 10

    def __post_init__(self) -> None:
        site = caller_site()
        check_name("A121 model", self.name, site)
        owner = owner_text("A121 model", self.name)
        if not isinstance(self.part, str):
            raise refused(owner, f"part={self.part!r} is not a text; give the name of a "
                          "HeightRadar part", site, field="part")
        if not isinstance(self.footprint, Footprint):
            raise refused(owner, f"footprint={self.footprint!r} is not a Footprint; give "
                          "Footprint(half_angle_deg=...)", site, field="footprint")
        if not isinstance(self.tracker, TrackerConfig):
            raise refused(owner, f"tracker={self.tracker!r} is not a TrackerConfig", site,
                          field="tracker")
        for label in ("frame_period_s", "tracker_ref_period_s", "step_m", "echo_width_m",
                      "saturation_amplitude"):
            object.__setattr__(self, label, check_positive(owner, label, getattr(self, label),
                                                           site))
        for label in ("frame_measure_s", "bus_delay_s", "range_noise_m", "hull_strength",
                      "noise_floor"):
            number = check_real(owner, label, getattr(self, label), site)
            if number < 0.0:
                raise refused(owner, f"{label}={number:g} must be >= 0", site, field=label,
                              value=number)
            object.__setattr__(self, label, number)
        for label in ("start_m", "range_bias_m"):
            object.__setattr__(self, label, check_real(owner, label, getattr(self, label), site))
        if self.frame_measure_s > self.frame_period_s:
            raise refused(owner, f"frame_measure_s={self.frame_measure_s:g} is longer than "
                          f"frame_period_s={self.frame_period_s:g}; the measurement is a part of "
                          "the frame", site, field="frame_measure_s")
        least = 2 * self.tracker.skip + 1
        if type(self.num_points) is not int or self.num_points < least:
            raise refused(owner, f"num_points={self.num_points!r} is not a whole number of "
                          f"{least} or more", site, field="num_points")
        if type(self.recovery_frames) is not int or self.recovery_frames < 0:
            raise refused(owner, f"recovery_frames={self.recovery_frames!r} is not a whole "
                          "number of 0 or more", site, field="recovery_frames")
        count = self.recovery_failed_frames
        if type(count) is not int or not 1 <= count <= 255:
            raise refused(owner, f"recovery_failed_frames={count!r} is not a whole number from 1 "
                          f"to 255 (Kconfig A121_RECOVERY_FAILURES of {_FIRMWARE})", site,
                          field="recovery_failed_frames")
        object.__setattr__(self, "dropouts", self._checked_dropouts(owner, site))

    def _checked_dropouts(self, owner: str, site: str) -> tuple[tuple[float, float], ...]:
        """`dropouts` as a tuple of (start, duration) float pairs; refuses a bad item."""
        if isinstance(self.dropouts, str) or not isinstance(self.dropouts, (tuple, list)):
            raise refused(owner, f"dropouts={self.dropouts!r} is not a tuple of (start s, "
                          "duration s) pairs", site, field="dropouts")
        checked: list[tuple[float, float]] = []
        for item in self.dropouts:
            if isinstance(item, str) or not isinstance(item, (tuple, list)) or len(item) != 2:
                raise refused(owner, f"dropout {item!r} is not a (start s, duration s) pair",
                              site, field="dropouts")
            start = check_real(owner, "dropouts start", item[0], site)
            duration = check_real(owner, "dropouts duration", item[1], site)
            if start < 0.0 or not duration > 0.0:
                raise refused(owner, f"dropout {item!r} needs a start of 0 or more and a "
                              "duration above 0", site, field="dropouts")
            checked.append((start, duration))
        return tuple(checked)

    def make_state(self, craft: Craft, seed: int) -> A121State:
        """The state of the sensor at the start of a flight of `craft`."""
        part = craft.part(self.part, HeightRadar)
        boresight = np.array(part.boresight, dtype=np.float64)
        return A121State(self, np.array(part.position_m, dtype=np.float64),
                         boresight / np.linalg.norm(boresight), seed)


class A121State:
    """The state of one A121 in one flight: the frame clock, the kept trajectories, the tracker,
    the count of failed frames, the recovery, the noise streams and the delay queue."""

    def __init__(self, model: A121Model, lever_m: NDArray[np.float64],
                 boresight_body: NDArray[np.float64], seed: int) -> None:
        from hydrosandbox.sensors import kernels

        self._kernels = kernels
        self._model = model
        self._lever = lever_m
        self._boresight = boresight_body
        self._clock = Clock(model.frame_period_s, model.frame_measure_s)
        self._config, self._counts = tracker_arrays(
            tracker_at_period(model.tracker, model.tracker_ref_period_s, model.frame_period_s))
        # The tracker state (`a121_tracker.TrackerState` in arrays for `kernels.track`): x and v
        # (float32), the coast, locked and the count of acquisition ranges, the acquisition
        # ranges (float32).
        self._xv = np.zeros(2, dtype=np.float32)
        self._flags = np.zeros(3, dtype=np.int64)
        self._acq = np.zeros(MAX_ACQ, dtype=np.float32)
        self._start_step = (np.float32(model.start_m), np.float32(model.step_m))
        self._track_out = np.empty(4)
        self._queue = DelayQueue()
        self._kept: tuple[StepTrajectory, ...] = ()
        self._range_noise = NoiseSource(seed, model.name)
        self._sweep_noise = NoiseSource(seed, model.name + ".sweep")
        self._failed_run = 0
        self._recovering = False
        self._attempts = 0
        self._retry_at_s = 0.0
        self._recovery_left = 0
        self._grid = model.start_m + model.step_m * np.arange(model.num_points)
        self._window = (model.start_m, float(self._grid[-1]))

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """Make the frames whose stamps are in the step, and give the samples that become
        available in the step."""
        kept = math.ceil(self._model.frame_measure_s
                         / (trajectory.t_end_s - trajectory.t_start_s) - _KEEP_TOLERANCE) + 1
        self._kept = (*self._kept, trajectory)[-kept:]
        for t_stamp in clock_times(self._clock, trajectory):
            self._queue.push(self._frame(t_stamp, sea))
        return self._queue.release(trajectory.t_start_s, trajectory.t_end_s)

    def _at(self, t_s: float) -> tuple[StepTrajectory, float, bool]:
        """The kept trajectory of the time `t_s`, the time clamped to it, and True when `t_s` is
        before the oldest kept trajectory (then the time is its start)."""
        for trajectory in reversed(self._kept):
            if t_s >= trajectory.t_start_s - _TIME_TOLERANCE_S:
                return trajectory, min(max(t_s, trajectory.t_start_s), trajectory.t_end_s), False
        oldest = self._kept[0]
        return oldest, oldest.t_start_s, True

    def _failed(self, t_read: float) -> bool:
        """True when the read time `t_read` is in a dropout."""
        return any(start <= t_read < start + duration
                   for start, duration in self._model.dropouts)

    def _down(self, t_read: float) -> Kind | None:
        """The software state of the frame read at `t_read` (module docstring, "Failed frames
        and the recovery"): `FRAME_FAILED_KIND`, `RECOVERY_KIND`, or None for a measured frame.
        """
        model = self._model
        if self._recovery_left > 0:
            self._recovery_left -= 1
            return RECOVERY_KIND
        if self._recovering:
            if t_read + _TIME_TOLERANCE_S < self._retry_at_s:
                return RECOVERY_KIND
            if self._failed(t_read):
                self._retry_at_s = t_read + recovery_backoff_s(self._attempts)
                self._attempts += 1
                return RECOVERY_KIND
            self._recovering = False
            self._xv[:] = 0.0  # the init of the radar software resets the tracker
            self._flags[:] = 0
            self._recovery_left = model.recovery_frames
            return RECOVERY_KIND
        if self._failed(t_read):
            self._failed_run += 1
            if self._failed_run >= model.recovery_failed_frames:
                self._failed_run = 0
                self._recovering = True
                self._attempts = 0
                self._retry_at_s = t_read
            return FRAME_FAILED_KIND
        self._failed_run = 0
        return None

    def _frame(self, t_stamp: float, sea: Sea | None) -> Sample:
        model = self._model
        trajectory, t_read, late = self._at(t_stamp - model.frame_measure_s)
        t_available = t_stamp + model.bus_delay_s
        down = self._down(t_stamp - model.frame_measure_s)
        if down is not None:
            return Sample(model.name, t_stamp, t_available, None, Status.INVALID, down)
        point = trajectory.at_point(self._lever, t_read)
        echoes, reason = echoes_of(point.position_ned, point.body_to_ned @ self._boresight, sea,
                                   t_read, model.footprint, hull_strength=model.hull_strength)
        clean = None
        if reason is None:
            nearest = min(echo.range_m for echo in echoes if not echo.hull)
            if not self._window[0] <= nearest <= self._window[1]:
                reason = OUT_OF_RANGE_KIND
            else:
                clean = self._sweep(echoes)
                if float(np.max(clean)) < model.noise_floor:
                    reason = NO_ECHO_KIND
        if reason is not None or clean is None:
            return Sample(model.name, t_stamp, t_available, None, Status.INVALID, reason)
        return self._measure(t_stamp, t_available, echoes, clean, late)

    def _sweep(self, echoes: tuple[Echo, ...]) -> NDArray[np.float64]:
        """The amplitude of the echoes on the range grid, with no noise (module docstring)."""
        count = len(echoes)
        ranges = np.fromiter((echo.range_m for echo in echoes), np.float64, count)
        power = np.fromiter((echo.weight * echo.amplitude * echo.amplitude for echo in echoes),
                            np.float64, count)
        z = (self._grid[:, None] - ranges[None, :]) / self._model.echo_width_m
        return np.sqrt(np.exp(-z * z) @ power)

    def _measure(self, t_stamp: float, t_available: float, echoes: tuple[Echo, ...],
                 clean: NDArray[np.float64], late: bool) -> Sample:
        """The sample of a valid frame: the noise, the tracker, the value and its reason."""
        model = self._model
        draws = self._sweep_noise.white(model.noise_floor / math.sqrt(2.0), (2, clean.size))
        sweep = np.hypot(clean + draws[0], draws[1])
        out = self._track_out
        self._kernels.track(sweep.astype(np.float32), *self._start_step, self._config,
                            self._counts, self._xv, self._flags, self._acq, out)
        tracked, amplitude, code, index = out.tolist()
        status = Status(int(code))
        noise = float(self._range_noise.white(model.range_noise_m))
        distance = tracked
        if status is not Status.COASTING:
            distance += model.range_bias_m + noise
        saturated = float(np.max(sweep)) > model.saturation_amplitude
        reason: Kind | None
        if status is Status.MEASURED and index >= 0 and self._on_hull(echoes, tracked):
            reason = LOCKED_ON_HULL_ECHO_KIND
        elif saturated:
            reason = SATURATED_KIND
        elif late:
            reason = DELAYED_KIND
        elif status is Status.COASTING:
            reason = COASTING_KIND
        elif status is Status.ACQUIRING:
            reason = ACQUIRING_KIND
        else:
            reason = None
        value = A121Value(distance, amplitude, saturated)
        return Sample(model.name, t_stamp, t_available, value, status, reason)

    def _on_hull(self, echoes: tuple[Echo, ...], peak_m: float) -> bool:
        """True when the echo nearest to the range `peak_m` of the selected peak (interpolated,
        with no range noise) is the hull echo and is inside one `echo_width_m` of it (a truth
        check: only the simulator knows the echoes). `echoes_of` gives a hull echo only with a
        direct echo, and only as the last echo. Not the range of the grid point: with an echo
        of 66 mm the noise of the sweep moves the largest point by one or two steps."""
        if not echoes[-1].hull:
            return False
        nearest = min(echoes, key=lambda echo: abs(echo.range_m - peak_m))
        return nearest.hull and abs(nearest.range_m - peak_m) <= self._model.echo_width_m

    def copy(self) -> A121State:
        """A copy that shares no changing value with this state (the kept trajectories are not
        changed)."""
        other = copy.copy(self)
        other._queue = self._queue.copy()
        other._xv = self._xv.copy()
        other._flags = self._flags.copy()
        other._acq = self._acq.copy()
        other._range_noise = self._range_noise.copy()
        other._sweep_noise = self._sweep_noise.copy()
        return other
