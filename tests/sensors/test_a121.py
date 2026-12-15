"""The A121 height radar sensor (sensors design 6.4, 6.7 and 7; plan task 8; Review Focus 2, 4
and 5).

Most tests drive the state of the model with step trajectories made here (no simulator): a
craft at a constant velocity and attitude, steps of 5 ms from 0 as `sim.advance` makes them. The
last test flies the coarse reference boat (NumPy engine) in a sea.

The numbers of a212sim (noise, bias, profile, SNR) are copied in
`tests/data/sensors/a212sim_a121.json`; their origin is in `tests/data/sensors/SOURCE.md`. The
other settings of the tests are test values: the range grid of the golden run of the tracker
(start 0.2 m here, step 10 mm, 120 points), the E-plane half angle 26.5 deg (A121 datasheet,
table 8), a frame measurement time of 1 ms.
"""

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from a121_golden import depth_filter
from flight_craft import with_parts
from trim_craft import boat_craft, coarse_boat_solve

import hydrosandbox as hs
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.sea import Sea
from hydrosandbox.sensors.a121 import (
    RECOVERY_BACKOFF_MAX_S,
    RECOVERY_BACKOFF_MIN_S,
    A121Model,
    A121Value,
    recovery_backoff_s,
)
from hydrosandbox.sensors.a121_tracker import TrackerConfig, tracker_at_period
from hydrosandbox.sensors.element import Sample, Status
from hydrosandbox.sensors.kinds import (
    ACQUIRING_KIND,
    COASTING_KIND,
    DELAYED_KIND,
    FRAME_FAILED_KIND,
    HOUSING_UNDER_WATER_KIND,
    LOCKED_ON_HULL_ECHO_KIND,
    NO_ECHO_KIND,
    OUT_OF_RANGE_KIND,
    RADAR_POINTS_AWAY_KIND,
    RECOVERY_KIND,
    SATURATED_KIND,
)
from hydrosandbox.sensors.radar_echoes import Footprint, echoes_of
from hydrosandbox.sensors.suite import SensorSuite, sample_lines
from hydrosandbox.sensors.trajectory import StepEnd, trajectory_of

DT_S = 0.005
A212SIM: dict[str, Any] = json.loads(
    (Path(__file__).parents[1] / "data" / "sensors" / "a212sim_a121.json").read_text())
RANGE_NOISE_M = A212SIM["clr_rmse_debiased_m"]
"""The standard deviation of the per-frame clearance error of the A121 emulation (a212sim)."""


def _echo_width_m() -> float:
    """The standard deviation of the echo after the depth filter: the profile 3 envelope (FWHM
    of a212sim, SDK docs) and the triangle of the depth filter of the golden run (27 taps of
    10 mm), added as variances (a Gaussian approximation of the filtered echo)."""
    envelope = A212SIM["profile3_fwhm_m"] / (2.0 * math.sqrt(2.0 * math.log(2.0)))
    weights = depth_filter().astype(np.float64)
    offsets = (np.arange(weights.size) - weights.size // 2) * 0.01
    return math.sqrt(envelope**2 + float(np.sum(weights * offsets**2)))


ECHO_WIDTH_M = _echo_width_m()
NOISE_FLOOR = 10.0 ** (-(A212SIM["snr_ref_db"] + 10.0 * math.log10(A212SIM["hwaas"])) / 20.0)
"""The SNR of the golden configuration (a212sim: 25 dB at HWAAS 1 plus 10 log10(40)) as an
amplitude below the peak of calm water at normal incidence (the unit of the amplitudes; a212sim
refers its SNR to the same peak at 1 m)."""


def _model(**changes: Any) -> A121Model:
    """The model of the tests; `changes` replace its settings."""
    settings: dict[str, Any] = {
        "frame_period_s": 1.0 / 380.0, "frame_measure_s": 0.001,
        "footprint": Footprint(half_angle_deg=26.5), "start_m": 0.2, "step_m": 0.01,
        "num_points": 120, "range_noise_m": RANGE_NOISE_M, "echo_width_m": ECHO_WIDTH_M,
        "noise_floor": NOISE_FLOOR, "saturation_amplitude": 100.0, **changes}
    return A121Model("radar", "radar", **settings)


PENCIL = Footprint(half_angle_deg=0.0, rays=1)
"""One ray along the boresight: one echo at the exact range."""


def _craft(position=(0.0, 0.0, 0.0), boresight=(0.0, 0.0, 1.0)) -> hs.Craft:
    af = hs.Airfoil.naca4("0012")
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, af),
                                        hs.Section((0.0, 0.0, 0.5), 0.1, af)))
    body = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, 2.0, 3.0))
    return hs.Craft("c", [strut, hs.HeightRadar("radar", position, boresight)], body=body)


def _attitude(roll_rad: float = 0.0, pitch_rad: float = 0.0) -> np.ndarray:
    """The unit quaternion (scalar first, body to NED) of a roll then a pitch (yaw 0)."""
    cr, sr = math.cos(roll_rad / 2), math.sin(roll_rad / 2)
    cp, sp = math.cos(pitch_rad / 2), math.sin(pitch_rad / 2)
    return np.array([cr * cp, sr * cp, cr * sp, -sr * sp])


def _steps(count, height_m, climb_ms=0.0, attitude=None, first=0):
    """`count` step trajectories from step `first`: the body origin at `height_m` above the calm
    water at the start of step `first`, climbing at `climb_ms` (NED velocity (0, 0, -climb)),
    the attitude constant. The body velocity is the NED velocity in body axes, so the Hermite
    curve is exact."""
    q = _attitude() if attitude is None else attitude
    w, x, y, z = q
    rotation = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    velocity_ned = np.array([0.0, 0.0, -climb_ms])
    nu = np.concatenate((rotation.T @ velocity_ned, np.zeros(3)))

    def end(k):
        t = k * DT_S
        return StepEnd(t, np.array([0.0, 0.0, -height_m - climb_ms * (t - first * DT_S)]), q, nu)

    return [trajectory_of(end(k), end(k + 1), np.zeros(6)) for k in range(first, first + count)]


def _run(model, trajectories, sea=None, seed=0, craft=None):
    """The samples of each step."""
    state = model.make_state(_craft() if craft is None else craft, seed)
    return [state.step(trajectory, sea) for trajectory in trajectories]


def _flat(steps):
    return [sample for samples in steps for sample in samples]


def _measured(samples):
    return [s for s in samples if s.status in (Status.MEASURED, Status.ACQUIRING)]


def test_flat_calm_samples():
    """Review Focus 2: no sea (calm water at z = 0). A level radar at 0.5 m gives a sample at each
    frame stamp; after the acquiring frames each sample is MEASURED. The distance is 0.5 m plus
    the closest-point bias of the cone (a few mm, from the echoes of the rays: not added again)
    plus the range noise: the mean is inside 3 sigma / sqrt(n) of the noise-free value, the
    spread is the range noise, and each distance is inside 0.5 m +- (bias + 4 sigma)."""
    model = _model()
    steps = _steps(110, 0.5)
    samples = _flat(_run(model, steps))
    period, measure = model.frame_period_s, model.frame_measure_s
    stamps = np.array([s.t_sample_s for s in samples])
    assert len(samples) >= 200
    assert stamps == pytest.approx(measure + period * np.arange(len(samples)), abs=1e-12)
    assert all(s.t_available_s == s.t_sample_s for s in samples)
    n_acq = tracker_at_period(TrackerConfig(), 1.0 / 329.0, period).n_acq
    assert [s.status for s in samples[:n_acq]] == [Status.ACQUIRING] * n_acq
    assert all(s.status is Status.MEASURED and s.reason is None for s in samples[n_acq:])
    assert all(isinstance(s.value, A121Value) and not s.value.saturated
               and s.value.temperature_c is None for s in samples)
    clean = [s.value.distance_m for s in _flat(_run(_model(range_noise_m=0.0), steps))]
    bias, spread = float(np.mean(clean)) - 0.5, float(np.std(clean))
    assert 0.0 < bias < 0.006 and spread < 0.003  # the sweep noise moves the flat peak
    sigma = math.hypot(RANGE_NOISE_M, spread)
    distance = np.array([s.value.distance_m for s in samples])
    assert abs(float(np.mean(distance)) - 0.5 - bias) < 3.0 * sigma / math.sqrt(len(distance))
    assert float(np.std(distance)) == pytest.approx(sigma, rel=0.15)
    assert np.all(np.abs(distance - 0.5) < bias + 4.0 * sigma)


def test_read_time_is_frame_start():
    """The value is read at the start of the frame: the stamp minus `frame_measure_s`. A radar
    that climbs at 2 m/s gives (with one ray, no noise) the height at that time, which differs by
    v * frame_measure_s = 5 mm from the height at the stamp. One acquisition frame: the median
    of 39 frames of a moving water is far behind it, and the tracker would coast."""
    climb, measure = 2.0, 0.0025
    model = _model(footprint=PENCIL, range_noise_m=0.0, noise_floor=0.0, frame_measure_s=measure,
                   tracker=TrackerConfig(n_acq=1))
    samples = _measured(_flat(_run(model, _steps(40, 0.4, climb_ms=climb))))
    assert len(samples) > 60
    for s in samples:
        at_read = 0.4 + climb * (s.t_sample_s - measure)
        assert s.value.distance_m == pytest.approx(at_read, abs=2e-4)
        assert abs(s.value.distance_m - (0.4 + climb * s.t_sample_s)) > 0.0045


def _calm_bias_m(rays: int, roll_deg: float, height_m: float = 1.0) -> float:
    """The mean of the distance minus the height over calm water: no range noise and no sweep
    noise (the geometry only), one acquisition frame, the radar at `height_m` rolled `roll_deg`
    (the boresight is not the normal of the water, as in a craft that heels)."""
    model = _model(footprint=Footprint(half_angle_deg=26.5, rays=rays), range_noise_m=0.0,
                   noise_floor=0.0, tracker=TrackerConfig(n_acq=1))
    steps = _steps(20, height_m, attitude=_attitude(math.radians(roll_deg)))
    good = [s.value.distance_m for s in _flat(_run(model, steps))
            if s.status is Status.MEASURED]
    assert len(good) > 30
    return float(np.mean(good)) - height_m


def test_converged_bias_is_the_glistening_zone():
    """Fix round 1 (I1b, c). The peak of the sweep of calm water is at the power-weighted range
    of the glistening zone: a bias of about `h * mss / 2` (sensors design 6.4 item 5; a212sim
    `physics.rst`: "L = r0 mss / 2, about 1 cm at 1 m"), 10 mm at 1 m with mss 0.02. No bias is
    added (`range_bias_m` 0) and the range noise is off.

    - The converged cone (192 rays, a test setting only) gives the law to 1 mm (the stated
      tolerance, no source: the law is of first order in mss; measured 9.5 to 9.6 mm) at a roll
      of 0, 4 and 10 deg, and it does not move with the roll by more than 0.5 mm (no source).
    - The default cone (12 rays, a cost choice) gives 7 to 12 mm over the same roll (measured
      8.3, 7.7 and 11.5 mm), the numbers of the `A121Model` docstring.
    - a212sim gives 7.6 mm (`clr_bias_m`) for its A121 emulation at 1 m. This is a stated
      comparison, not a pass band: the difference of the converged model from it (about 2 mm)
      is a note for Denis."""
    law = A212SIM["sensor_height_m"] * A212SIM["mss"] / 2.0
    converged = [_calm_bias_m(192, roll) for roll in (0.0, 4.0, 10.0)]
    assert all(abs(bias - law) < 0.001 for bias in converged), converged
    assert max(converged) - min(converged) < 0.0005
    default = [_calm_bias_m(12, roll) for roll in (0.0, 4.0, 10.0)]
    assert all(0.007 < bias < 0.012 for bias in default), default
    # The stated comparison (not asserted): a212sim `clr_bias_m` 7.6 mm, the converged model
    # 9.5 to 9.6 mm (measured).


def test_acquiring_first_frames():
    """At the reference period of the tracker (329 Hz) the first 33 frames (`n_acq` of the
    firmware) are ACQUIRING with the reason `ACQUIRING_KIND`; the next frame is MEASURED."""
    model = _model(frame_period_s=1.0 / 329.0, range_noise_m=0.0)
    samples = _flat(_run(model, _steps(40, 0.5)))
    assert [s.status for s in samples[:34]] == [Status.ACQUIRING] * 33 + [Status.MEASURED]
    assert all(s.reason is ACQUIRING_KIND for s in samples[:33])


def test_hull_echo_fault():
    """A strong water, hull, water echo (`hull_strength` 1) and a faded direct echo: the radar is
    rolled 45 deg, so the ray nearest the vertical is about 18.5 deg from it and the amplitude
    law gives the direct echoes less than 0.05. The tracker acquires the hull echo: the distance
    is about two times the range to the water. Each locked (MEASURED) sample has the fault
    reason `LOCKED_ON_HULL_ECHO_KIND` (the step lines have it, with the count of the samples);
    an ACQUIRING sample has no lock yet and keeps `ACQUIRING_KIND` (fix round 1, M2)."""
    model = _model(hull_strength=1.0, range_noise_m=0.0)
    steps = _steps(30, 0.5, attitude=_attitude(math.radians(45.0)))
    per_step = _run(model, steps)
    samples = _flat(per_step)
    rolled = steps[0].rotation(0.0) @ np.array([0.0, 0.0, 1.0])
    echoes, _ = echoes_of(np.array([0.0, 0.0, -0.5]), rolled, None, 0.0, model.footprint,
                          hull_strength=1.0)
    direct = min(e.range_m for e in echoes if not e.hull)
    assert 0.5 < direct < 0.5 / math.cos(math.radians(45.0 - 26.5)) + 0.01
    assert max(e.amplitude for e in echoes if not e.hull) < 0.05
    assert {s.status for s in samples} == {Status.ACQUIRING, Status.MEASURED}
    assert all(s.reason is (LOCKED_ON_HULL_ECHO_KIND if s.status is Status.MEASURED
                            else ACQUIRING_KIND) for s in samples)
    assert all(s.value.distance_m == pytest.approx(2.0 * direct, abs=0.01) for s in samples)
    assert all(s.status is Status.MEASURED for s in per_step[-1])
    lines = sample_lines(per_step[-1], len(per_step) - 1)
    assert [line.kind for line in lines] == [LOCKED_ON_HULL_ECHO_KIND]
    assert LOCKED_ON_HULL_ECHO_KIND.fault and lines[0].number == len(per_step[-1]) >= 1
    level = _flat(_run(model, _steps(30, 0.5)))
    assert not any(s.reason is LOCKED_ON_HULL_ECHO_KIND for s in level)


SEA_225 = Sea.jonswap(significant_height_m=1.0, peak_period_s=3.0, from_deg=0.0, seed=1)
"""The 225-component sea of the pinned echoes (`test_radar_echoes.py`)."""


def _sea_steps(count, height_m, speed_ms=8.0):
    """`count` level steps over the sea at `height_m`, forward at `speed_ms` (a test value)."""
    q, nu = _attitude(), np.array([speed_ms, 0.0, 0.0, 0.0, 0.0, 0.0])

    def end(k):
        return StepEnd(k * DT_S, np.array([speed_ms * k * DT_S, 0.0, -height_m]), q, nu)

    return [trajectory_of(end(k), end(k + 1), np.zeros(6)) for k in range(count)]


def test_no_hull_fault_with_a_direct_echo_on_a_sea():
    """Fix round 1 (M2), the negative control on a sea. A level radar 1.0 m above the
    225-component sea (Hs 1 m) for 4 s, with a window to 2.19 m (200 points): 1520 frames, each
    with a direct echo in the window. With
    `hull_strength` 0.3 and 1.0 no sample has `LOCKED_ON_HULL_ECHO_KIND`, and no step has its
    line. (With 1.0 the largest point of a sweep is the hull echo on some ACQUIRING frames; the
    median of the acquisition frames then locks on the direct echo.)"""
    steps = _sea_steps(800, 1.0)
    for strength in (0.3, 1.0):
        per_step = _run(_model(hull_strength=strength, num_points=200), steps, sea=SEA_225)
        samples = _flat(per_step)
        assert len(samples) == 1520
        assert all(s.status is not Status.INVALID for s in samples)
        assert not any(s.reason is LOCKED_ON_HULL_ECHO_KIND for s in samples)
        assert not any(line.kind is LOCKED_ON_HULL_ECHO_KIND
                       for k, step in enumerate(per_step) for line in sample_lines(step, k))


def test_under_water_start():
    """Review Focus 5: a craft at rest with the housing 5 cm under the calm surface gives only
    INVALID samples with `HOUSING_UNDER_WATER_KIND`. These are frames that the firmware measures,
    so they never start a recovery (fix round 1, I3). After the craft rises to 0.5 m the status
    goes ACQUIRING (n_acq frames), then MEASURED to the end."""
    model = _model(range_noise_m=0.0)
    under = _steps(40, -0.05)
    rise = _steps(10, -0.05, climb_ms=11.0, first=40)  # to 0.5 m at the end of step 49
    hold = _steps(150, 0.5, first=50)
    per_step = _run(model, under + rise + hold)
    samples = _flat(per_step)
    wet = [s for s in samples if s.t_sample_s - model.frame_measure_s <= 40 * DT_S]
    assert len(wet) > 70
    assert all(s.status is Status.INVALID and s.reason is HOUSING_UNDER_WATER_KIND
               and s.value is None for s in wet)
    last = max(i for i, s in enumerate(samples) if s.status is Status.INVALID)
    n_acq = tracker_at_period(TrackerConfig(), 1.0 / 329.0, model.frame_period_s).n_acq
    after = [s.status for s in samples[last + 1:]]
    assert after[:n_acq] == [Status.ACQUIRING] * n_acq
    assert set(after[n_acq:]) == {Status.MEASURED}
    assert not any(s.reason in (RECOVERY_KIND, FRAME_FAILED_KIND) for s in samples)
    assert samples[last].t_sample_s < 0.25


def _jump(high_frames):
    """Steps whose frames (one per step, read at the start of the step) see the radar at 1.6 m
    (above the window) for `high_frames` frames, then at 0.5 m."""
    return _steps(high_frames, 1.6) + _steps(40, 0.5, first=high_frames)


def test_out_of_window():
    """A radar above the window (1.6 m against an end at 1.39 m) or below it (0.1 m against a
    start at 0.2 m) gives INVALID samples with `OUT_OF_RANGE_KIND`."""
    for height in (1.6, 0.1):
        samples = _flat(_run(_model(), _steps(20, height)))
        assert samples and all(s.status is Status.INVALID and s.reason is OUT_OF_RANGE_KIND
                               for s in samples)


def test_no_echo_above_the_noise_floor():
    """The sweep with no noise below `noise_floor` at each point gives INVALID samples with
    `NO_ECHO_KIND` (the peak of calm water at normal incidence is about 1.03 with 12 rays)."""
    samples = _flat(_run(_model(noise_floor=1.1), _steps(10, 0.5)))
    assert samples and all(s.status is Status.INVALID and s.reason is NO_ECHO_KIND
                           for s in samples)
    assert all(s.status is not Status.INVALID for s in _flat(_run(_model(noise_floor=0.95),
                                                                   _steps(10, 0.5))))


def test_frames_of_the_water_never_recover():
    """Fix round 1 (I3). The firmware recovers only after failed frames (`frame_failed`); a frame
    out of the window is a measured frame. 5 and 20 OUT_OF_RANGE frames in a row are followed by
    ACQUIRING, with no RECOVERY frame. On the 225-component sea at 0.6 m for 4 s (137 frames out
    of the window; the old rule gave 13 RECOVERY frames) no frame has `RECOVERY_KIND`."""
    model = _model(frame_period_s=DT_S, frame_measure_s=0.001)
    for high in (5, 20):
        reasons = [s.reason for s in _flat(_run(model, _jump(high)))]
        assert reasons[:high] == [OUT_OF_RANGE_KIND] * high
        assert reasons[high] is ACQUIRING_KIND
    samples = _flat(_run(_model(num_points=200), _sea_steps(800, 0.6), sea=SEA_225))
    assert sum(s.reason is OUT_OF_RANGE_KIND for s in samples) > 100
    assert not any(s.reason in (RECOVERY_KIND, FRAME_FAILED_KIND) for s in samples)


def test_recovery_backoff():
    """The waits between recovery attempts of the firmware (`a121_policy.c`): 0.1 s, two times
    larger for each failed attempt, not above 1 s."""
    assert (RECOVERY_BACKOFF_MIN_S, RECOVERY_BACKOFF_MAX_S) == (0.1, 1.0)
    waits = [recovery_backoff_s(n) for n in range(7)]
    assert waits == pytest.approx([0.1, 0.2, 0.4, 0.8, 1.0, 1.0, 1.0])
    assert recovery_backoff_s(10_000) == 1.0


def _recovered_at(samples, start_s, duration_s, failed):
    """Check the frames from the dropout on: `failed` FRAME_FAILED, then RECOVERY. The firmware
    tries a recovery at the frame after the last failed frame, and after a failed attempt n at
    the first frame `recovery_backoff_s(n)` later; an attempt in the dropout fails. The frame of
    the first attempt out of the dropout and the next `recovery_frames` (10) are RECOVERY too.
    Gives the index of the frame of that attempt."""
    reads = np.array([s.t_sample_s for s in samples]) - 0.001
    first = int(np.argmax(reads >= start_s))
    attempt, n = first + failed, 0
    while reads[attempt] < start_s + duration_s:
        attempt = int(np.argmax(reads >= reads[attempt] + recovery_backoff_s(n) - 1e-12))
        n += 1
    reasons = [s.reason for s in samples]
    assert all(s.status is Status.MEASURED for s in samples[first - 50:first])
    assert reasons[first:first + failed] == [FRAME_FAILED_KIND] * failed
    back = attempt + 11
    assert reasons[first + failed:back] == [RECOVERY_KIND] * (back - first - failed)
    assert all(s.value is None and s.status is Status.INVALID for s in samples[first:back])
    return attempt


def test_dropout_gives_failed_then_recovery_then_acquiring():
    """Fix round 1 (I2, I3). A dropout of 1 s from 1.0 s, on calm water and on the
    225-component sea (radar at 1.0 m; the tracker is locked before it): 5 frames with
    `FRAME_FAILED_KIND` (`recovery_failed_frames`), then `RECOVERY_KIND` frames while the
    attempts in the dropout fail (at about 1.01, 1.11, 1.32 and 1.72 s: the back-off is 0.1, 0.2,
    0.4 and 0.8 s, so the first attempt out of the dropout is at about 2.52 s), and
    `recovery_frames` (10) more. Then the tracker starts again from its
    reset state: n_acq frames ACQUIRING, then MEASURED (the firmware `recover` runs the init, and
    `a121_distance_init` resets the tracker). A dropout of 4 frames gives 4 FRAME_FAILED frames
    and no recovery: the tracker keeps its lock (MEASURED at once)."""
    model = _model(dropouts=((1.0, 1.0),), num_points=200)
    n_acq = tracker_at_period(TrackerConfig(), 1.0 / 329.0, model.frame_period_s).n_acq
    for sea, steps in ((None, _steps(600, 1.0)), (SEA_225, _sea_steps(600, 1.0))):
        samples = _flat(_run(model, steps, sea=sea))
        attempt = _recovered_at(samples, 1.0, 1.0, 5)
        assert 2.51 < samples[attempt].t_sample_s < 2.54
        back = attempt + 11
        assert [s.status for s in samples[back:back + n_acq + 1]] == (
            [Status.ACQUIRING] * n_acq + [Status.MEASURED])
        assert all(s.status is not Status.INVALID for s in samples[back:])
    period = model.frame_period_s
    short = _model(dropouts=((1.0 - 0.5 * period, 4.0 * period),))  # four reads, k / 380
    samples = _flat(_run(short, _steps(300, 1.0)))
    reasons = [s.reason for s in samples]
    first = reasons.index(FRAME_FAILED_KIND)
    assert reasons[first:first + 5] == [FRAME_FAILED_KIND] * 4 + [None]
    assert RECOVERY_KIND not in reasons


def test_period_not_multiple_of_step():
    """Review Focus 4: a frame period of 1/380 s over 2000 steps of 5 ms gives each stamp
    `frame_measure_s + k / 380` once, in order, with none lost."""
    model = _model(footprint=PENCIL, range_noise_m=0.0)
    samples = _flat(_run(model, _steps(2000, 0.5)))
    k = np.arange(len(samples))
    assert len(samples) == math.floor((2000 * DT_S - model.frame_measure_s) * 380.0) + 1
    assert np.max(np.abs(np.array([s.t_sample_s for s in samples])
                         - (model.frame_measure_s + k / 380.0))) < 1e-12


def test_delay_and_late_read():
    """The bus delay moves a sample to `t_sample + bus_delay_s`, also into a later step. A read
    time before the oldest kept trajectory (a flight that starts at 1.0 s with a first frame
    that started before it) reads the oldest end and has the reason `DELAYED_KIND`."""
    model = _model(bus_delay_s=0.012, range_noise_m=0.0)
    per_step = _run(model, _steps(20, 0.5))
    samples = _flat(per_step)
    assert all(s.t_available_s == pytest.approx(s.t_sample_s + 0.012, abs=1e-15)
               for s in samples)
    for k, step in enumerate(per_step):
        assert all(k * DT_S <= s.t_available_s < (k + 1) * DT_S for s in step)
    # read times are k * 0.0045 s: the stamp 1.002 s of the first step reads at 0.999 s
    late = _model(frame_measure_s=0.003, frame_period_s=0.0045, range_noise_m=0.0)
    first = _run(late, _steps(3, 0.5, first=200))[0]
    assert first[0].reason is DELAYED_KIND and first[0].t_sample_s == pytest.approx(1.002)
    # the cone bias at 0.5 m and the late read: measured 506.8 mm
    assert first[0].value.distance_m == pytest.approx(0.5, abs=0.008)


def test_saturated():
    """A peak amplitude above `saturation_amplitude` sets `saturated` and the reason
    `SATURATED_KIND`, also on the ACQUIRING frames (the reason of the tracker status comes
    last)."""
    samples = _flat(_run(_model(saturation_amplitude=0.5), _steps(30, 0.5)))
    assert all(s.value.saturated and s.reason is SATURATED_KIND for s in samples)
    assert all(s.value.amplitude > 0.5 for s in samples)


def test_points_away_and_coasting_reasons():
    """A radar that points up gives INVALID samples with `RADAR_POINTS_AWAY_KIND`. A tracker that
    loses its echo (the water drops by 0.3 m, more than the gate, in one step) COASTS with
    `COASTING_KIND`, and the value is the prediction (near the last locked value, far from
    0.8 m)."""
    up = _flat(_run(_model(), _steps(10, 0.5), craft=_craft(boresight=(0.0, 0.0, -1.0))))
    assert up and all(s.reason is RADAR_POINTS_AWAY_KIND and s.value is None for s in up)
    model = _model(range_noise_m=0.0, frame_period_s=1.0 / 329.0)
    near = _steps(30, 0.5)
    samples = _flat(_run(model, near + _steps(5, 0.8, first=30)))
    coasting = [s for s in samples if s.status is Status.COASTING]
    assert coasting and all(s.reason is COASTING_KIND for s in coasting)
    locked = [s.value.distance_m for s in samples
              if s.status is Status.MEASURED and s.t_sample_s < coasting[0].t_sample_s]
    assert all(s.value.distance_m == pytest.approx(locked[-1], abs=0.01) for s in coasting)


def test_seed_repeats_and_copy_is_independent():
    """The same seed gives the same samples; another seed other noise. A copy of the state runs
    apart from its source."""
    model = _model()
    steps = _steps(40, 0.5)
    first, again, other = (_flat(_run(model, steps, seed=s)) for s in (3, 3, 4))
    assert first == again and first != other
    state = model.make_state(_craft(), 3)
    for trajectory in steps[:20]:
        state.step(trajectory, None)
    twin = state.copy()
    rest = [state.step(t, None) for t in steps[20:]]
    assert [twin.step(t, None) for t in steps[20:]] == rest
    assert _flat(rest) == first[len(first) - len(_flat(rest)):]


def test_model_settings_refused():
    bads: tuple[dict[str, Any], ...] = (
        {"frame_period_s": 0.0}, {"frame_measure_s": -0.001}, {"frame_measure_s": 0.01},
        {"footprint": 26.5}, {"step_m": 0.0}, {"num_points": 2}, {"num_points": 10.0},
        {"tracker": "track"}, {"tracker_ref_period_s": 0.0}, {"bus_delay_s": -1.0},
        {"range_noise_m": -0.01}, {"range_bias_m": math.inf}, {"hull_strength": -1.0},
        {"echo_width_m": 0.0}, {"noise_floor": -1.0}, {"saturation_amplitude": 0.0},
        {"recovery_frames": -1}, {"recovery_frames": 1.5}, {"recovery_failed_frames": 0},
        {"recovery_failed_frames": 256}, {"recovery_failed_frames": 5.0}, {"dropouts": "x"},
        {"dropouts": ((-1.0, 1.0),)}, {"dropouts": ((0.0, 0.0),)}, {"dropouts": ((0.0,),)},
        {"dropouts": ((0.0, math.inf),)}, {"dropouts": (("a", 1.0),)})
    for bad in bads:
        with pytest.raises(InvalidDefinition):
            _model(**bad)
    with pytest.raises(InvalidDefinition, match="'.'"):
        dataclasses.replace(_model(), name="a.b")
    with pytest.raises(InvalidDefinition):
        _model().make_state(_imu_craft(), 0)


def _imu_craft() -> hs.Craft:
    """A craft whose part `radar` is a `Vn300`, not a `HeightRadar`."""
    af = hs.Airfoil.naca4("0012")
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, af),
                                        hs.Section((0.0, 0.0, 0.5), 0.1, af)))
    body = hs.Body(70.0, (0.0, 0.0, 0.0), gyradius_m=(1.0, 2.0, 3.0))
    return hs.Craft("c", [strut, hs.Vn300("radar", (0.0, 0.0, 0.0))], body=body)


def test_model_is_exported():
    assert hs.A121Model is A121Model and hs.Footprint is Footprint


FLIGHT_SEA = Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0, frequencies=4, directions=4), seed=2)
"""The sea of `tests/sim/test_sea_flight.py` (16 components)."""


def test_flight_in_sea_samples_and_digest():
    """A flight of 60 steps of 15 ms of the coarse reference boat (NumPy engine) in a sea with an
    A121 and a VN-300: 360 VN-300 samples (400 Hz over 0.9 s) and the A121 stamps
    `frame_measure_s + k / 380` in [0, 0.9 s) (342), all valid; the state of each step
    (velocities, position, attitude) equals the flight with no sensors to the bit."""
    radar = hs.HeightRadar("radar", (0.3, 0.0, -0.4))
    craft = with_parts(hs.reference_boat(), radar, hs.Vn300("imu", (0.0, 0.0, 0.0)))
    boat = boat_craft(craft, engine="reference", settings=coarse_boat_solve("none"))
    suite = SensorSuite((_model(), hs.Vn300Model("imu", "imu")), seed=1)
    sensed = hs.build(boat.sim.craft, boat.sim.mesh, boat.sim.solve, sensors=suite)
    trim = boat.sim.trim_problem(motion=hs.STRAIGHT).solve({**boat.pins, hs.flight.height: 0.35})
    flown = []
    for sim in (boat.sim, sensed):
        state = sim.state(trim)
        command, push = sim.command(trim), sim.thrust_of(trim)
        outs, values = [], []
        for _ in range(60):
            outs.append(sim.advance(state, command, outside=push, sea=FLIGHT_SEA))
            values.append(state.position_m.tobytes() + state.attitude.tobytes()
                          + np.array([outs[-1][q] for q in (
                              hs.flight.surge, hs.flight.sway, hs.flight.heave,
                              hs.flight.roll_rate, hs.flight.pitch_rate,
                              hs.flight.yaw_rate)]).tobytes())
        flown.append((outs, values))
    (plain, plain_values), (outs, values) = flown
    assert values == plain_values
    assert all(out.samples == () for out in plain)
    samples: list[Sample] = [s for out in outs for s in out.samples]
    radar_samples = [s for s in samples if s.sensor == "radar"]
    assert boat.sim.solve.dt_s == 0.015
    assert sum(s.sensor == "imu" for s in samples) == 360
    assert len(radar_samples) == math.floor((0.9 - 0.001) * 380.0) + 1 == 342
    assert all(s.status is not Status.INVALID for s in radar_samples)
