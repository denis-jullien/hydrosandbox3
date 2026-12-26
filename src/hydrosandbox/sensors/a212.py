"""The A212 surface radar: the measurement that its node sends, on the step trajectory and the sea.

- `A212Value`: the value of one frame in which the radar has the water.
- `A212Model`: the settings (`hs.A212Model`), a `SensorModel` of `hs.SensorSuite`.

The A212 (Acconeer, 60 GHz, 3 x 4 coherent channels) gives a direction for each return. Its
planned node sends one message per frame: the range to the nearest water, the direction to it and
the speed of the radar against it along the boresight (the "lag-1" speed). This model makes that
message from the exact sea and adds the errors that the simulator a212sim found (branch `A212` of
`fcs-radar-firmware`, `doc/a212/`). It makes no IQ data and does no radar processing. **The errors
come from a simulation: no A212 was measured above water.**

One frame:

1. Time. Frame k starts at `k * frame_period_s` and measures for `frame_measure_s`. Its stamp is
   the middle of the measurement (the message has the time of mid-dwell), and the pose and the sea
   are read there. The sample is available at the end of the measurement plus `bus_delay_s`.
2. The water. The point of the surface that is nearest to the radar: the foot of the radar on the
   tangent plane, `_FOOT_ITERATIONS` times. The sea has no roughness, so the radar sees each wave
   of it as a mirror sees it: `range_m` is the distance to this point, and the normal is the
   direction to it.
3. The speed. `closing_ms = b . (v_radar - v_water)` with the boresight b, the velocity of the
   radar and that of the water at the foot point, on the surface (the scatterers ride on the
   surface: a212sim, "Scatterers"). So `d eta / d t = (closing_ms - b . v_radar) / b_down`, less a
   small part from the horizontal velocity of the water.
4. The errors, each white from frame to frame: `range_noise_m`; `closing_noise_ms`;
   across the row `slope_noise_across`; along the row the law of the speckle,
   `0.344 slope_spread lambda / (2 U T) + slope_floor^2` as a variance, with the speed U of the
   radar over the water along the row and the time T of the measurement (`doc/a212/processing.rst`),
   not above `slope_spread^2` (chosen: the law has no limit at U = 0).

The range window. The radar follows the water with a short window, 12 cm to 30 cm long, so an echo
at two times the range is not in it. A frame with no water has no value (INVALID). The reasons,
the first that holds: the radar is below the water; the angle from the boresight to the normal is
above `max_angle_deg`; the range is outside `min_m` to `max_m`. At the start and after
`lose_frames` such frames in a row the radar searches: the first `acquire_frames` good frames are
ACQUIRING and have no value.

The false echo. The path water, hull, water is two times as long as the direct one. In a212sim the
window never has it. `double_echo_rate` is a stress test: the part of the frames that give this
echo, with two times the range and the speed and the status MEASURED (health kind
`LOCKED_ON_HULL_ECHO_KIND`), when two times the range is not above `max_m`.

Not modelled (stated): the errors with a longer correlation (a212sim: 0.015 m/s of the speed
error is left in a band of 3 Hz, white noise would leave less), the average over the 10 to 20 cm
footprint, the bias of the slope in wind (0.009 to 0.013 rad at 12 m/s), spray and foam, glassy
water, the speed limit of the lag-1 fit (about 20 m/s), the variances and the diagnostic fields of
the message, a joint angle of a `HeightRadar` on a joint (as `a121`).

The noise streams are `NoiseSource(seed, name)` and, for the false echo, `name + ".double"`.
"""

from __future__ import annotations

import copy
import math
from dataclasses import KW_ONLY, dataclass
from typing import Final

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import check_name, check_positive, check_real, owner_text, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.craft import Craft
from hydrosandbox.definition.parts import HeightRadar
from hydrosandbox.health import Kind
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.element import Clock, DelayQueue, NoiseSource, Sample, Status
from hydrosandbox.sensors.kinds import (
    ACQUIRING_KIND,
    HOUSING_UNDER_WATER_KIND,
    LOCKED_ON_HULL_ECHO_KIND,
    OUT_OF_RANGE_KIND,
    RADAR_POINTS_AWAY_KIND,
)
from hydrosandbox.sensors.suite import clock_times
from hydrosandbox.sensors.trajectory import StepTrajectory

__all__ = ["A212Model", "A212State", "A212Value"]

WAVELENGTH_M: Final = 299_792_458.0 / 60.5e9
"""The wavelength of the carrier, m. Origin: `doc/a212/` (60.5 GHz)."""

_SPECKLE: Final = 0.344
"""The factor of the speckle law. Origin: `doc/a212/processing.rst` (fit of 36 runs of a212sim)."""

_FOOT_ITERATIONS: Final = 5
"""The steps to the nearest point of the water. No source (numerics)."""


@dataclass(frozen=True)
class A212Value:
    """The value of one frame, in the axes of the radar: the boresight, `along` (the row of the
    antennas, the forward axis of the body made square to the boresight) and `across` (boresight x
    along; starboard for a radar that looks down).

    - `range_m`: the distance to the nearest water (`r0` of the message).
    - `normal_along`, `normal_across`: the direction to it, as cosines (`ux`, `uz`).
    - `closing_ms`: the speed at which the radar comes to the water along the boresight (`wy`)."""

    range_m: float
    normal_along: float
    normal_across: float
    closing_ms: float


@dataclass(frozen=True)
class A212Model:
    """The settings of one A212 (`hs.A212Model`). `name`: the sensor name of its samples; `part`:
    the `HeightRadar` part of the craft that gives its place and its boresight. The module
    docstring gives the frame.

    No default. Where the value is (a212sim, `tests/data/sensors/SOURCE.md`):

    - `frame_period_s`: 0.01 s, the plan of the node; `frame_measure_s`: 9.25 ms, 19 sweeps at
      2054 Hz.
    - `range_noise_m`: 2.0 mm. `closing_noise_ms`: 0.052 m/s at 12 m/s (0.040 at 6, 0.060 at 15).
    - `slope_spread`: 0.088, the spread of the slopes that the radar sees. `slope_floor`: 0.020.
      `slope_noise_across`: 0.0245.
    - `min_m`, `max_m`: 0.30 to 2.38 m, the window of the search (`poc_wide`).
    - `max_angle_deg`: a212sim followed the water in a roll of 30 deg.

    With a default: `acquire_frames` 5 and `lose_frames` 3 (`a212sim/gate.py`); `bus_delay_s` 0 (no
    source: the node also needs some ms to process a frame); `double_echo_rate` 0.

    Refused (`InvalidDefinition`): a bad name or part, a period that is not above 0, a measurement
    longer than the period, a negative noise, spread, delay or `min_m`, `max_m` not above `min_m`,
    an angle outside (0, 90), a rate outside [0, 1], a frame count that is not a whole number of 1
    or more. `make_state` refuses a part that is not a `HeightRadar`, and one whose boresight is
    along the body."""

    name: str
    part: str
    _: KW_ONLY
    frame_period_s: float
    frame_measure_s: float
    range_noise_m: float
    closing_noise_ms: float
    slope_spread: float
    slope_floor: float
    slope_noise_across: float
    min_m: float
    max_m: float
    max_angle_deg: float
    acquire_frames: int = 5
    lose_frames: int = 3
    bus_delay_s: float = 0.0
    double_echo_rate: float = 0.0

    def __post_init__(self) -> None:
        site = caller_site()
        check_name("A212 model", self.name, site)
        owner = owner_text("A212 model", self.name)
        if not isinstance(self.part, str):
            raise refused(owner, f"part={self.part!r} is not a text; give the name of a "
                          "HeightRadar part", site, field="part")
        for label in ("frame_period_s", "frame_measure_s"):
            object.__setattr__(self, label, check_positive(owner, label, getattr(self, label),
                                                           site))
        for label in ("range_noise_m", "closing_noise_ms", "slope_spread", "slope_floor",
                      "slope_noise_across", "min_m", "bus_delay_s"):
            number = check_real(owner, label, getattr(self, label), site)
            if number < 0.0:
                raise refused(owner, f"{label}={number:g} must be >= 0", site, field=label,
                              value=number)
            object.__setattr__(self, label, number)
        for label, low, high, closed in (("max_m", self.min_m, math.inf, False),
                                         ("max_angle_deg", 0.0, 90.0, False),
                                         ("double_echo_rate", 0.0, 1.0, True)):
            number = check_real(owner, label, getattr(self, label), site)
            if not (low <= number <= high if closed else low < number < high):
                raise refused(owner, f"{label}={number:g} is not between {low:g} and {high:g}",
                              site, field=label, value=number)
            object.__setattr__(self, label, number)
        if self.frame_measure_s > self.frame_period_s:
            raise refused(owner, f"frame_measure_s={self.frame_measure_s:g} is longer than "
                          f"frame_period_s={self.frame_period_s:g}", site,
                          field="frame_measure_s")
        for label in ("acquire_frames", "lose_frames"):
            count = getattr(self, label)
            if type(count) is not int or count < 1:
                raise refused(owner, f"{label}={count!r} is not a whole number of 1 or more",
                              site, field=label)

    def make_state(self, craft: Craft, seed: int) -> A212State:
        """The state of the sensor at the start of a flight of `craft`."""
        part = craft.part(self.part, HeightRadar)
        boresight = np.array(part.boresight, dtype=np.float64)
        boresight /= np.linalg.norm(boresight)
        along = np.array([1.0, 0.0, 0.0]) - boresight[0] * boresight
        if float(np.linalg.norm(along)) < 1e-6:
            raise ValueError(f"the A212 {self.name!r} looks along the body: its row of antennas "
                             "is the forward axis made square to the boresight, so give the "
                             "part another boresight")
        along /= np.linalg.norm(along)
        across = np.cross(boresight, along).astype(np.float64)
        axes = np.stack((boresight, along, across))
        return A212State(self, np.array(part.position_m, dtype=np.float64), axes, seed)


class A212State:
    """The state of one A212 in one flight: the frame clock, the search and the loss of the water,
    the noise streams and the samples that wait."""

    def __init__(self, model: A212Model, lever_m: NDArray[np.float64],
                 axes_body: NDArray[np.float64], seed: int) -> None:
        self._model = model
        self._lever = lever_m
        self._axes = axes_body                      # rows: boresight, along, across
        self._clock = Clock(model.frame_period_s, model.frame_measure_s / 2)
        self._queue = DelayQueue()
        self._noise = NoiseSource(seed, model.name)
        self._double = NoiseSource(seed, model.name + ".double")
        self._search = model.acquire_frames         # good frames until the radar has the water
        self._bad = 0                               # frames with no water, in a row

    def step(self, trajectory: StepTrajectory, sea: Sea | None) -> tuple[Sample, ...]:
        """Make the frames whose middle is in the step, and give the samples that become
        available in the step."""
        for t_s in clock_times(self._clock, trajectory):
            self._queue.push(self._frame(trajectory, sea, t_s))
        return self._queue.release(trajectory.t_start_s, trajectory.t_end_s)

    def _frame(self, trajectory: StepTrajectory, sea: Sea | None, t_s: float) -> Sample:
        model = self._model
        motion = trajectory.at_point(self._lever, t_s)
        if not np.isfinite(motion.position_ned).all():
            raise ValueError(f"the A212 {model.name!r} has a pose that is not finite at {t_s} s")
        value, reason = self._measured(motion.position_ned, motion.velocity_ned,
                                       self._axes @ motion.body_to_ned.T, sea, t_s)
        available = t_s + model.frame_measure_s / 2 + model.bus_delay_s
        if value is None:
            self._bad += 1
            if self._bad >= model.lose_frames:
                self._search = model.acquire_frames
            return Sample(model.name, t_s, available, None, Status.INVALID, reason)
        self._bad = 0
        if self._search > 0:
            self._search -= 1
            return Sample(model.name, t_s, available, None, Status.ACQUIRING, ACQUIRING_KIND)
        return Sample(model.name, t_s, available, value, Status.MEASURED, reason)

    def _measured(self, place: NDArray[np.float64], velocity: NDArray[np.float64],
                  axes: NDArray[np.float64], sea: Sea | None, t_s: float
                  ) -> tuple[A212Value | None, Kind | None]:
        """The value of a frame of the radar at `place` with `velocity` and `axes` (rows, NED), or
        None and the reason."""
        model = self._model
        height = -float(place[2])                   # over calm water
        foot, water = place[:2], np.zeros(3)
        slope = np.zeros(2)
        gap = height                                # over the tangent plane, along the vertical
        if sea is not None:
            for i in range(_FOOT_ITERATIONS):
                level, slopes = sea.height_and_slope(foot[None], t_s)
                slope = slopes[0]
                if i == 0 and height <= level[0]:
                    return None, HOUSING_UNDER_WATER_KIND
                gap = height - float(level[0]) - float(slope @ (place[:2] - foot))
                foot = place[:2] + gap * slope / (1.0 + float(slope @ slope))
            water = sea.velocity_ms(foot[None], 0.0, t_s)[0]
        elif height <= 0.0:
            return None, HOUSING_UNDER_WATER_KIND
        steep = math.sqrt(1.0 + float(slope @ slope))
        cosine, along, across = (axes @ np.array([slope[0], slope[1], 1.0]) / steep).tolist()
        distance = gap / steep
        if cosine < math.cos(math.radians(model.max_angle_deg)):
            return None, RADAR_POINTS_AWAY_KIND
        if not model.min_m <= distance <= model.max_m:
            return None, OUT_OF_RANGE_KIND
        closing, speed = (axes[:2] @ (velocity - water)).tolist()
        moved = 2.0 * abs(speed) * model.frame_measure_s
        most = model.slope_spread**2
        speckle = most
        if moved > 0.0:
            speckle = min(most, _SPECKLE * model.slope_spread * WAVELENGTH_M / moved
                          + model.slope_floor**2)
        draw = self._noise.white(1.0, 4)
        distance += model.range_noise_m * float(draw[0])
        along += math.sqrt(speckle) * float(draw[1])
        across += model.slope_noise_across * float(draw[2])
        closing += model.closing_noise_ms * float(draw[3])
        reason = None
        if model.double_echo_rate > 0.0:
            false = self._double.uniform() < model.double_echo_rate
            if false and 2.0 * distance <= model.max_m:
                distance, closing, reason = 2.0 * distance, 2.0 * closing, LOCKED_ON_HULL_ECHO_KIND
        return A212Value(distance, along, across, closing), reason

    def copy(self) -> A212State:
        """A copy that shares no changing value with this state."""
        other = copy.copy(self)
        other._queue = self._queue.copy()
        other._noise = self._noise.copy()
        other._double = self._double.copy()
        return other
