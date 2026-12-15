# Sensors design (stage 6, second design)

Date: 2026-12-14. Status: approved by Denis 2026-12-14 ("ok"); built 2026-12-15 on the branch
`sensors` (section 10, "Built"). Where the build changed the design, the text of sections 3 to
7 now says what was built (the main changes: 6.3, 6.4 items 2, 3 and 6, 6.5, 6.7, 7); section 10
gives the calls and the gates.
Follows the sea design (`2026-12-11-sea-design.md`) and the health line (design 19.46).
Hydraulics and the ROS node are other designs; this one only prepares their seams.

## 1. Intent

The simulator must give a controller what the real sensors give it, with their errors,
their rates and their delays, in a sea. The first use is the height estimate: the radar
height and the VN-300 attitude and acceleration feed it. Today no code reads a
`HeightRadar` and there is no IMU part.

Why Denis wants it: to test a height controller on faults that happen on the real boat
(the radar locks on the hull echo, the tracker coasts, a wet housing) before a flight.
The ROS node (stage 7) will publish the same samples. The hydraulics design (later)
needs a sensor that is read faster than the flow step.

## 2. Goals, non-goals, anti-goals

Goals
- One small sample element (period, phase, read, filter, noise, bias, quantization,
  delay) that all sensors use. It works at any rate, also faster than the flow step.
- The A121 height radar with the firmware tracker (the latest firmware, branch
  `a121-ethernet`, tracker mode only).
- The VN-300 as a sensor that gives the INS solution: truth plus the errors of the datasheet.
- Samples carry a time stamp, an availability time and a validity status. A late sample
  is seen in a later step.
- Every number has an origin: datasheet, firmware, `a212sim`, corpus, or "no source".

Non-goals
- No Kalman filter, no estimator, no sensor fusion.
- No GNSS (no position output from the VN-300 yet).
- No spray, foam or breaking wave (no source for a rule). The sea design keeps them out too.
- No ROS message format (stage 7). The sample fields follow the old ROS contract of
  fcs-sandbox2 so that stage 7 needs no change.
- No A212 in the first build. The sample element must not block it (section 8).
- No IQ-level radar. `tools/a212sim` in the radar workspace does that. A seam stays
  open so that it can be used for one run later.

Anti-goals (the work fails even if tests pass)
- A radar that is right in calm water but cannot show the hull echo, the coasting or the
  invalid readings.
- A number that looks like data but has no source and no mark.
- A sensor that changes the dynamics of the craft. Sensors only read.
- A slower flight step when no sensor is defined.

## 3. Constraints

- Project rules: no invented physics; each equation or threshold traces to a source or is
  marked "no source". Text is 80 % ASD-STE100. Commits are one line.
- Body axes: +x forward, +y starboard, +z down. Steps count from 0.
- The flow step is 5 ms (`dt_s=0.005`). Sensor times are exact in seconds, not in steps.
- A run must be repeatable: each sensor has its own random stream from a seed; the same
  seed gives the same samples, also if another sensor is added.
- Sensors use the health line (design 19.46): a fault is a `Kind` with a record, not a
  new text path.
- The sea is read only through `sea.height_m(points_ne, time_s)`, `sea.velocity_ms(...)`,
  `sea.height_and_slope(points_ne, time_s, half_base_m)` (the height and the slope from one
  evaluation of the phases; added by the build for the cost of the radar) and the frame helpers
  in `sea/frame.py`. They are analytic in time.
- The craft trajectory in a step is given by the `State` before and after the step
  (`position_m` in NED, `attitude` as a quaternion, both already integrated by `pose_step`
  in `sim/advance.py`) and by the velocities and accelerations that `Outputs` already holds.
  No new solver output and no new pose integrator is needed. `Outputs` is made by the host
  for both engines, so the sensors are equal on NumPy and Warp.

## 4. Sources

| Item | Source | Origin mark |
| --- | --- | --- |
| VN-300 rates (IMU and nav 400 Hz, filter 200 Hz, GNSS 5 Hz) | VN-300 user manual UM005, section 3 | datasheet |
| Gyro noise 0.0035 deg/s/sqrt(Hz), bandwidth 256 Hz, bias stability < 10 deg/h | VN-300 datasheet (product brief) | datasheet |
| Accelerometer noise 0.14 mg/sqrt(Hz), bandwidth 260 Hz, bias stability < 0.04 mg, range 16 g | same | datasheet |
| Attitude accuracy: pitch and roll 0.1 deg dynamic, heading 0.3 deg | same | datasheet |
| Velocity 0.05 m/s, GNSS 5 Hz, barometer 200 Hz bandwidth | same | datasheet |
| VN-300 output delay, time base offset to the radar | no source; bench item 6 of the radar roadmap (target < 0.2 ms) | no source |
| A121 peak modes, tracker, status, frame time, frame rate probe, flags | `fcs-radar-firmware-a121-ethernet`: `drivers/a121/a121_distance.[ch]`, `peak_select.h`, `Kconfig`, `doc/a121_stream.rst` | firmware |
| Hull echo at 2h picks the wrong peak: 13 % port, 4 % starboard foilborne samples | minipoc log 2026-03-25, quoted in `peak_select.h` | firmware |
| A121 and A212 error statistics in a sea (A121 per frame about 17 mm, bias about +8 mm, spikes; A212 about 3 mm) | `tools/a212sim`, `doc/a212/simulation.rst` | a212sim |
| Wave radar footprint and peak picking, tangent-plane approximation | corpus `ewans2014` | corpus |
| Wetted ultrasonic altitude sensor fails in small waves on a foil craft | corpus `wehrli2025` | corpus |
| IMU noise and bias model | corpus `rogne2018`, `fossen2011` | corpus |
| A121 beam width, range window, mount, HWAAS, frame measurement time | A121 datasheet table 8 (beam: 53 deg E-plane, 65 deg H-plane); the others from the firmware config of the real boat | datasheet (beam); the others are settings with no default (section 9) |

fcs-sandbox2 sensors (`fcs_sim/sensors`) were read for design ideas only. None of their
numbers is used (they have no source, and the gyro noise looks like a unit slip).

## 5. Approaches

A. Readers over the output history. A function takes the history of `Outputs` and makes
readings afterwards. The core stays untouched. A delay or a filter needs the history, and a
live controller (stage 7) cannot use it. Rejected.

B. Stateful sensors in the simulator. Each sensor has its own clock and state. `advance`
gives each one the trajectory of the step. Fits the ROS node and the hydraulic block.

C. A queue of time-stamped samples. A sample is `(sensor, t_sample, t_available, value,
status)`. One step gives zero, one or many samples. A delayed sample appears in a later step.

Chosen by Denis: B with the queue of C (the sensor is stateful, the step output is the
queue). A reader over the history is then only a view of the queue.

Radar fidelity (chosen by Denis): a reduced model in hydrosandbox, calibrated on the
`a212sim` results. Coupling `a212sim` itself was rejected for now: it needs a second sea
that matches ours and it uses the shared GPU. The seam for it stays open.

Radar peak mode (chosen by Denis): tracker only. `ARGMAX` and `NEAREST` are not built.

## 6. Design

### 6.1 The sample

```
Sample(sensor: str, t_sample_s: float, t_available_s: float,
       value: <per sensor>, status: Status)
```

`status` is one enum for all the sensors (as built: `Status`). The A121 gives `MEASURED`,
`COASTING`, `ACQUIRING` (the firmware values 0, 1, 2) and `INVALID` with a reason. The VN-300
gives `OK` (as built it never gives `INVALID`). A reason is a health-line `Kind`.

`Outputs.samples` is a tuple of the samples that became available during the step, in
order of `t_available_s`. It is empty when no sensor is defined.

### 6.2 The sample element

An object made once per sensor with its settings and a seed. For each sample time it does:

1. the time grid: `t_sample = phase + k * period` (a fixed period, or a measured one);
2. the read: the true quantity at `t_sample` from the step trajectory;
3. the low-pass (first or second order, or a moving average like the VN-300 filter);
4. the noise: white noise from a density and a bandwidth, plus a bias walk from the
   bias stability;
5. the quantization and the range limits;
6. the delay: `t_available = t_sample + delay`.

As built, the element gives the clock, the noise (white and a bias walk), `quantize` and the
delay queue. The window filter is in the VN-300 model. No sensor uses a low-pass, the
quantization or range limits yet.

The sensor keeps a short list of samples that are not yet available. At each step it
returns the ones whose `t_available_s` is inside the step.

### 6.3 The trajectory of a step

`advance` gives each sensor an object with: the start and end time, the pose, the velocity
and the angular rate at both ends, and the acceleration of the step. Inside the step the
position uses a cubic Hermite curve; the attitude uses the rotation between the ends, with
the angular rate at both ends. The sea is read at the exact time. The sensor never reads
the plant state of a later step.

The acceleration of a point is the inertial acceleration in body axes, with no gravity:
`a_n + omega x v + alpha x r + omega x (omega x r)`, where `a_n` is the mean `d(nu)/dt` of the
step (body components), `v` the velocity of the body origin and `r` the lever arm. The term
`omega x v` is the transport term of body axes (in a steady turn at 6 m/s and 0.2 rad/s it is
1.2 m/s^2). One formula for all the sensors.

The sample times of a step are those in `[t_start, t_end)`. A sensor whose period is longer
than the step gives no sample in most steps.

### 6.4 The A121 height radar (tracker only)

It is the existing `HeightRadar` part, with `on=` and the boresight. New settings are on the
sensor object, not on the part.

Per frame:

1. Time. The firmware stamps the end of the frame (the data-ready interrupt). The estimate
   is made from sweep 0, which starts at the beginning of the frame. So the value is read
   at `t_stamp - frame_measurement_time` and the stamp is `t_stamp` (plus the delay of the
   bus, "no source"). The frame period is a setting; the firmware measures it over 16
   frames and runs 5 % under it (about 380 Hz on the bench; the builder reads the value
   of the real boat).
2. Echoes. The beam cone (half width from the A121 datasheet) is sampled with a small fixed
   set of rays (default 12, at equal steps of `cos` of the angle from the boresight). Each ray
   meets the sea surface by a few fixed-point iterations on the sea height at the hit point
   (default 4). A ray more than 50 deg from the downward vertical gives no echo (the facet
   bound `max_incidence_deg` of `a212sim`), so a radar that points to the side gives no echo.
   Each hit is an echo with a range, an amplitude and a weight. The amplitude falls with the
   angle `th` between the surface normal and the ray: `sec(th)^2 exp(-tan(th)^2 / (2 mss))`,
   the square root of the geometric-optics backscatter of `a212sim`, with `mss` 0.02 of its
   reference scenario. The weight of a ray is its solid angle divided by `pi mss` (a quadrature
   of the cone): the sum of `weight * amplitude^2` on calm water at normal incidence is about 1
   from 12 rays, so the unit of the amplitudes does not change with the ray count. A second
   echo is added at twice the nearest range: the water, hull, water path (range factor and
   strength are "no source"; the minipoc log gives only the rate of the fault). It is added
   only when a direct echo exists, and it does not fall with the direct echo.
3. Sweep. The echoes become an amplitude sweep on the range grid of the firmware
   (`start_m`, `step_m`, `num_points`) with a Gaussian echo shape of the profile width and the
   depth filter. The echoes add in power (`sqrt(sum w_j a_j^2 g_j^2)`; origin `a212sim`: each
   facet has a unit-power random complex gain, so the mean power of a sum is the sum of the
   powers). Then a complex noise of RMS `noise_floor` on each point.
4. Tracker. A Python copy of `a121_distance_process` in `TRACK` mode: peaks above the level
   (30 % of the maximum), the one nearest to the alpha-beta prediction, gate, coast, acquire,
   parabolic interpolation. Its constants are given at 329 Hz and rescaled to the frame
   period as in `a121_tracker_at_period`.
5. Errors. The range noise and bias come from the `a212sim` results for the A121 (a bias of
   about `h * mss / 2` is a result of the geometry and must not be added a second time).
6. Invalid. No sample value when: the housing is under the surface, the radar points away
   (no ray meets the water), the nearest direct echo is outside the window (the firmware
   window; a truth check), all echoes are below the noise, the frame failed, or the sensor is
   in recovery. The reason is a `Kind` on the health line. The tracker does not run on an
   invalid frame (stated limit: the firmware runs it on each frame it measures, also on noise).

   Failed frames and the recovery follow the firmware (`example_processing_peak_interpolation.c`:
   `frame_failed`, `recovery_step`, `recover`). Only a failed frame counts: a frame fails only
   when its read time is in a dropout (the setting `dropouts`, a list of start and duration;
   no source: a scheduled loss for a test or a bench replay; the model has no other cause of a
   failed measurement). A failed frame is INVALID with the kind `radar_frame_failed`. A frame
   with no value because of the water is a frame that the firmware measured: it never counts,
   and it sets the count of failed frames to 0. After 5 failed frames in a row
   (`A121_RECOVERY_FAILURES`, `Kconfig`, a setting) the sensor recovers: the first attempt at
   the next frame; an attempt in a dropout fails and the next one waits 0.1 s, doubling to
   1 s (`a121_policy.h`, `a121_policy.c`). The first attempt out of the dropout succeeds; the
   tracker starts again from its reset state (`recover` runs the init, which calls
   `peak_tracker_reset`), and that frame and `recovery_frames` more (default 10, no source: the
   time of the init) are INVALID with the kind `radar_recovery`. Then ACQUIRING.

The status of the sample is the tracker status. The amplitude is a second value.

The hull-echo fault (a truth check): a MEASURED frame whose selected peak, at its
interpolated range, is nearest to the hull echo and inside one echo width of it. An ACQUIRING
frame carries no hull fault: its value is the largest point of one sweep and the lock comes
from the median of the acquisition frames. A consumer must not use the value of an ACQUIRING
sample.

The A121 has its own flags: saturated, delayed, calibration needed, recalibrated, and the
temperature. The first build gives only `saturated` (from the amplitude) and a temperature that
is always None. The flags `delayed`, `calibration needed` and `recalibrated` are not modelled
and are not in the value (the plan; the ROS node of stage 7 must give them as false).

### 6.5 The VN-300

A new part, like `HeightRadar`: a name, a position (the lever arm), an orientation and a
mount. The sensor gives, at the IMU rate (400 Hz) and with the datasheet filter:

- the quaternion (scalar last), the body rates, the body and NED velocity, the linear
  acceleration in body and NED axes (gravity removed), and the INS status, the same fields as
  the old ROS contract;
- an option for the raw IMU (acceleration with gravity, angular rate), at the same rate.

Truth values come from the trajectory at the lever arm: velocity `v + omega x r`,
acceleration `a + alpha x r + omega x (omega x r)`, where `a = a_n + omega x v` is the inertial
acceleration of the body origin (section 6.3). The values are in the axes of the sensor (the
`x_axis` and `z_axis` of the part; default: the body axes). Errors: white noise from the
density times the bandwidth (a bias walk from the stability; the attitude error from the
stated accuracy as a slow random process; the velocity error as a slow random process of
sigma 0.05 m/s per NED axis, time constant 10 s, no source). The attitude error is a heading
and tilt error about NED axes, a heading error about the vertical for any mount. Each frame
change of the INS output uses the attitude with its error (no source; a ruling of the build):
the body velocity is `R(q)^T` times the NED velocity, and gravity is removed with `R(q)`, so a
tilt error `d` leaks `g d` into the linear acceleration. No Kalman filter: the INS error is a stated
process, not an estimate. The VN-300 delay is "no source" and its default is zero, with a
setting. The window filter is applied before the noise, so with a window of n > 1 the white
noise is not divided by `sqrt(n)` as in the unit (stated limit; the default window is 1).

### 6.6 Sensors inside a hydraulic block (later)

A pressure sensor and a cylinder position sensor use the same element with a period of 1 ms.
They are made and read inside the hydraulic block, which has its own solver step. This
design only requires that the element needs no flow step. The block, its exchange interval
with the flow step and its cost belong to the hydraulics design.

### 6.7 Health line

New kinds (names are the builder's; each has a record with the sensor name and the step):
radar housing under water, radar points away, radar out of range, radar no echo, radar frame
failed, radar recovery, radar coasting (a note, not a fault), radar acquiring, radar locked
on hull echo (known only to the sim: a truth check, shown as a fault), sample delayed, sensor
saturated (`sensors/kinds.py`), and `sensor_step_error` (a fault: an error of the sensor code
after the step marks the state; `sim/advance.py`). As built, "sample delayed" means a read
time before the oldest kept trajectory (a flight that starts after its first frame started),
not a delay beyond a stated limit. The hull lock is the only sensor kind with `fault` True on a
step that is valid: the definition of a fault in `health.py` and `GLOSSARY.md` is widened to
"or a value is known wrong (a truth check)" (section 10, open point). Settings of the sensors
that are not valid are refused (`InvalidDefinition`) when the model or the suite is made, and a
missing part at `hs.build`; they are not build notes.

### 6.8 Where it lives

A new package for sensors above the sea and the craft frame, and below the simulator that
owns it. The simulator calls the sensors at the end of `advance` with the step trajectory
and puts the samples in `Outputs.samples`. As built, the tuple `SIMULATOR_LAYERS` does not
change (the suite is in no id) and its text says that the suite reads the parts of the
`sensors` layer. Both engines (NumPy and Warp) give the same trajectory data,
so the sensors do not depend on the engine.

## 7. Tests and gates

- Sample element: the period and phase of a sample list; a delay moves the sample to a
  later step; a step without a sample; the noise density gives the stated spectrum;
  quantization and range limits; the seed repeats the samples and another sensor does not
  change them.
- Trajectory: a constant velocity and a constant rate give exact values; the sea read at
  `t_sample` equals the analytic sea.
- Radar geometry: flat sea and a tilted craft give the exact vertical clearance
  (perpendicular range / cos); the housing under the surface is invalid. The bias test (as
  built): calm water at 1 m with a roll of 0, 4 and 10 deg, no noise; the converged cone
  (192 rays) gives the glistening-zone bias `h * mss / 2` (10 mm) to 1 mm, and the default
  cone (12 rays) gives 7 to 12 mm. The `a212sim` bias (7.6 mm) is a stated comparison, not a
  pass band. The plane wave of known slope of the first text was replaced by calm water with
  roll (fix round 1 of plan task 8): no test of the bias on a sloped sea remains.
- Tracker: the Python tracker equals `a121_distance_process` on the golden data of the radar
  repository; the C code itself is built and called with `ctypes` (not cffi, which is not in
  the environment) in a test of the mark `radar_c` that runs only when the C source path is
  given; the rescale of the constants equals `a121_tracker_at_period` (in float32, as the C
  code); with a strong 2h echo and the tracker locked (MEASURED) on it, the fault appears and
  the health line shows it.
- VN-300: lever arm velocity and acceleration; gravity removed; noise and bias from the
  datasheet values; the field set equals the ROS contract.
- No change when no sensor is defined: the flight digest over 480 steps is equal, the step
  time is inside the spread. With a radar and a VN-300: the added time per step is
  measured and written down (target, the builder's call: below 5 % of the MiniPOC flight
  step of about 2.5 ms).
- A flight in a sea with a radar and a VN-300: the samples have the stated rates and the
  craft motion is the same as without them (the digest is equal).

## 7a. Calls made after the builder check (mine, Denis can change them)

1. Declaration. The geometry stays on the parts in the craft file (`HeightRadar`, a new
   `Vn300`), as today. The settings of a sensor (seed, rate, noise, delay, tracker constants)
   are in a sensor model object that is given to the `Simulator`, not to the craft. So the craft
   identity, the layer ids and the baseline digests of the existing craft do not change.
   A craft file that adds a `Vn300` part changes only its own digest.
2. Outside sources. The default test tier must not read another repository. The golden data of
   the C tracker and the `a212sim` error numbers are copied into `tests/data/sensors/` with
   their origin, commit and date (radar repository, branch `a121-ethernet` for the C code and
   branch `A212` for `tools/a212sim`). The test of the C function (built: `ctypes`, not cffi)
   is marked as a tier that runs only when the C source path is given; the default tier
   compares the Python tracker with the copied golden data.
3. Filter input. A moving average or low-pass of the sensor is run on the trajectory at the
   internal rate of the sensor (400 Hz for the VN-300; the Hermite curve is read at the points
   of the window), not on the flow step. Cost is a few reads per sample.
4. Health records. A condition that lasts many samples gives one record per step and kind,
   with the count of samples in `number`. The grouping of the health line does the rest.
   This follows H17 as built (open point 2 of 19.46); if Denis changes H17, the sensors follow.
5. Cost gate. The "no sensor, no cost" gate is the flight digest and the calm step time. The
   cost with sensors is measured and written down; the 5 % target stays the builder's value.

## 8. Left to the builder

- Names, the module layout and the exact type of the trajectory object.
- The ray set of the footprint, the iteration count, the echo amplitude law (closest simple
  shape that gives the `a212sim` bias, marked as such).
- The A121 values from the datasheet and the firmware config (range window, beam width,
  profile, HWAAS, frame time). Where a value cannot be found: "no source" and a setting.
- The rate and the cost of the footprint in Python. If it is too slow, a vectorized NumPy
  version, not a change of the model.
- How the A212 will fit: the sample value can be a record with more fields (range, two
  slopes, surface vertical velocity); the element and the queue do not change.
- A reader view of the queue (the history of samples as arrays) for plots.

## 9. Open for Denis

1. The A121 values of the real boat (range window, beam width, mount, frame time) and the VN-300
   mount and delay. The bench measurement of the time offset is open.
2. Where the hydraulic block lives and its exchange interval (hydraulics design).
3. A datasheet of the A212 when it is available.

## 10. Built (2026-12-15)

The build of the plan `docs/superpowers/plans/2026-12-14-sensors.md` (9 tasks) on the branch
`sensors`, from `main` bda41891. Gate scripts and results (not in the repository):
`~/claude-scratch/2026-12-14/sensors-sdd/gate/`.

### 10.1 What is built

- `src/hydrosandbox/sensors/`: `element.py` (the sample, the clock, the delay queue, the noise
  streams), `trajectory.py` (the trajectory of a step), `suite.py` (`hs.SensorSuite`, the
  protocol of a sensor model, the health lines of the samples), `vn300.py` (`hs.Vn300Model`),
  `radar_echoes.py` (the cone rays on the sea, `hs.Footprint`), `a121_tracker.py` (the port of
  the firmware tracker), `a121.py` (`hs.A121Model`), `kinds.py` (the 11 kinds of the sensors).
- `hs.Vn300` (a part of the `sensors` layer, like `HeightRadar`); `Sea.height_and_slope`;
  `hs.build(..., sensors=)`, `Simulator.sensors`, `Outputs.samples`; the state keeps the sensor
  state and `State.copy` copies it.
- Tests: 177 in `tests/sensors` and `tests/definition/test_vn300_part.py` (14 of them in the
  mark `radar_c`). Copied fixtures with their origin in `tests/data/sensors/` (`SOURCE.md`):
  the golden frames of the tracker (firmware `a121-ethernet` a6ea2a5), the a212sim numbers
  (branch `A212` c4df049), the echoes of the code before `height_and_slope`.

### 10.2 The gates

Digest (design section 7: the sensors only read). The 480 steps of the health-line gate
(`flight_digest.py` of design 19.46): the MiniPOC on Warp, held, 200 steps in the 450-component
sea and 200 calm; the reference boat on Warp ("none"), held, 20 + 20; the reference boat on the
reference engine, free (pitch and roll controller), 20 in a regular sea and 20 calm. Each flight
three times: the craft as it is; the craft with a `Vn300` and two `HeightRadar` 0.8 m above the
body origin, no suite; that craft with two A121 and a VN-300. The digest of each step holds the
loads of each part, the values of `Outputs`, the accelerations, the sea record, the position,
the attitude and the six velocities.

| Comparison | Steps | Steps that differ |
| --- | --- | --- |
| craft as it is / craft with the sensor parts, no suite | 480 | 0 (trims equal) |
| craft as it is / two A121 and a VN-300 | 480 | 0 |
| control: the suite and the flap command + 1e-12 rad | 480 | 480 (all 40 steps of the free flight in loads and pose) |
| the unchanged `flight_digest.py` of 19.46 on this branch / its result on `main` | 480 | 0 (3 trims equal) |

With the suite the MiniPOC runs give 400 VN-300 samples and, for each radar, 39 ACQUIRING then
341 MEASURED samples per run; the boat runs (0.1 s) give only ACQUIRING samples.

Time. The case of the health-line time gate: the MiniPOC on Warp, lift "factors", free surface
"wave", 6 m/s, height 0.15 m, the six velocities held; calm, and a JONSWAP sea of 225
components (Hs 0.3 m, Tp 3 s). Median wall time of `Simulator.advance`, 50 steps of warm-up then
480 timed steps, 3 rounds per process, 2 processes (6 medians per case). The A121: 380 Hz
(1.9 frames per step), 12 rays, 4 iterations; all timed frames MEASURED. The VN-300: 400 Hz
(2 samples per step). The added time is against the craft with the sensor parts and no suite.

| Case | Calm, us | Added | 225 sea, us | Added |
| --- | --- | --- | --- | --- |
| `main` (bda41891), no sensor | 3059.6 (3052.5 to 3063.2) | | 3499.7 (3493.3 to 3510.9) | |
| this branch, craft as it is, no suite | 3058.9 (3053.8 to 3066.9) | | 3497.4 (3495.0 to 3511.1) | |
| this branch, sensor parts, no suite | 3058.9 (3054.0 to 3065.0) | 0 | 3499.1 (3494.5 to 3504.1) | 0 |
| VN-300 | 3266.2 | +207 us (8.3 % of 2.5 ms) | 3705.2 | +206 us (8.2 %) |
| one A121 | 3417.7 | +359 us (14.4 %) | 4558.5 | +1059 us (42.4 %) |
| one A121 and a VN-300 (third run: 3 medians, against its own no-suite 3056.4 and 3488.0) | 3580.2 | +524 us (21.0 %) | 4720.3 | +1232 us (49.3 %) |
| two A121 and a VN-300 | 3889.3 | +830 us (33.2 %) | 5728.0 | +2229 us (89.2 %) |

With no sensor the step is inside the spread of `main` (calm 3058.9 against 3059.6 us, sea
3497.4 against 3499.7 us). The target of section 7 (below 5 % of 2.5 ms, 125 us, for a radar
and a VN-300) is missed: one A121 and a VN-300 (measured in one more run of the same case, 3
rounds) add 524 us calm (21.0 % of 2.5 ms) and 1232 us on the 225 sea (49.3 %). The measured
MiniPOC step here is 3.06 ms calm, not 2.5 ms; against it the same costs are 17.1 % and 35.3 %.
The rows add less than their sum (two A121 and a VN-300: 830 us, not 925 us) because the wiring
of the suite (about 45 us per step) is paid once. The model was not cut (open point 1).

Where the time of one A121 goes (`perf_counter` wrappers on the named functions, no cProfile;
us per step, 1.9 frames per step; nested rows are in their callers too):

| Part | Calm | 225 sea |
| --- | --- | --- |
| all the sensor work after the step (`with_samples`) | 363 | 1037 |
| the sea calls in `echoes_of` (4 per frame: 3 `height_m`, 1 `height_and_slope`) | 0 | 598 |
| `echoes_of` without its sea calls (rays, hits, normals, `Echo` objects) | 81 | 158 |
| tracker (`a121_distance_process`) | 76 | 78 |
| `at_point` (the pose of the radar at the read time) | 64 | 64 |
| clean sweep | 38 | 36 |
| sweep and range noise | 15 | 14 |
| the rest of the frame (reasons, value, sample, queue) | 44 | 44 |
| the rest of the step (`trajectory_of` 21, `step_end` 4, the kept trajectories, `sample_lines`, `replace` of `Outputs`) | 45 | 45 |

On the 225 sea the sea calls are 58 % of the radar. The sea calls timed alone (measured,
`gate/sea_calls.py`, 3000 calls, median of 7 rounds, 12 and 13 points, two runs agree to 3 us per
step): `height_m` 47.3 us (12 points) and 49.8 us (13), `Sea._height` (no check) 42.2 and 44.1
us, `height_and_slope` 89.2 us (12). With the call counts of the profile that is 444 us per step,
not the 598 us of the profile: the cause of the other 154 us is not measured. The checks of
`height_m` cost about 5 us per call (30 us per step). The larger fixed part is work that a kept
constant removes: the wave numbers and the `cos` and `sin` of the 225 directions in each call,
and in `height_and_slope` also the 450 `sin(k_i d) / d` weights (kept per `Sea` and half base
`d`). A call of 1 point: `height_m` 19.8 us, `height_and_slope` 41.4 us; with kept constants 9.1
and 12.5 us.

The cuts (one A121, added us per step; "measured": a setting that exists, run in the same
case; "measured alone": the sea calls of the cut timed alone (`gate/sea_calls.py`) times the call
counts of the profile, the cut not built in the model; "estimate": not built, not run):

| Cut | Calm | 225 sea | Accuracy cost |
| --- | --- | --- | --- |
| none (12 rays, 4 iterations), measured | 365 | 1069 | the bias of 10.2 below |
| 6 rays, measured | 347 | 876 | calm bias at 1 m 4.7, 7.4, 14.8 mm at a roll of 0, 4, 10 deg (12 rays: 8.3, 7.7, 11.5; converged 9.6): the height read changes 10 mm with the roll |
| 24 rays, measured | 379 | 1415 | bias 9.3, 8.6, 9.0 mm (better) |
| 3 iterations, measured | 361 | 947 | range error on the 225 sea against 12 iterations: max 0.026 mm, RMS 0.0025 mm (4 iterations: 0.0016 mm max); 2 iterations lose echoes in 277 of 400 frames |
| 6 rays and 3 iterations, measured | 344 | 784 | the two above |
| an unchecked internal sea path for the radar (wave numbers, directions and slope weights kept per `Sea`; the same arithmetic), measured alone (built: step 1 of "The cuts built" below, -185 in the flight) | 0 | -125 (checks 30, kept constants 95) | none (bit equal to the public calls) |
| that path with the phase as one matrix product (`points @ (k cos chi, k sin chi)`, then `cos(psi) @ a`), measured alone (built: step 2 below, -288 with step 1 in the flight) | 0 | -203 | the ranges are not bit equal to `echoes_at_0eb4d58c.json` (height differs by up to 6e-17 m, the rounding) |
| one sea call for all the frames of a step (rows with their own times), estimate from the call of 1 point | 0 | -90 (about -35 after the internal path) | none |
| `at_point` of all the frames of a step in one call; arrays in place of `Echo` objects; a tracker on Python floats, estimate | -100 to -150 | -100 to -150 | none |
| the radar reads a sea of its 150 largest components, measured alone | 0 | -93 | height RMS error 8.6 mm, 25 % of the slope variance lost (computed on this sea) |
| the radar reads 56 components, measured alone | 0 | -214 | height RMS error 28 mm, 64 % of the slope variance lost |
| half the frame rate (190 Hz), estimate | -165 | -520 | not the firmware rate: the tracker constants are rescaled to 190 Hz and the latency doubles |
| a compiled kernel for the echoes (about 10 800 cos and sin per frame), estimate | -60 | -700 | none |

The VN-300 (207 us, about 100 us per sample): the review of task 5 estimates 60 to 100 us per
step with the two samples of a step in one vector read and 3-vectors on Python floats, and half
with `rate_hz` 200 (not the datasheet output rate). With all the cuts that change no value (the
internal sea path, one sea call per step, the `at_point` row, the VN-300 cut), one A121 and a
VN-300 are still about 330 us calm and 870 us on the 225 sea (estimate; the "measured alone"
rows were not checked in the flight): the 125 us target needs a compiled kernel or a cut that
changes values.

The cuts built (2026-12-15, branch `sensors-cost` from 889faaa4; scripts and results
`~/claude-scratch/2026-12-15/sensors-cost/gate/`). Three cuts that change no model setting (the
same sea components, rays, iterations and rates). The time case is the case above (`time_gate.py`,
2 processes, 3 rounds, 6 medians); the added time is against the craft with the sensor parts and
no suite, us per step:

| Step (commit) | VN-300 calm | VN-300 sea | A121 calm | A121 sea | A121 and VN-300 calm | A121 and VN-300 sea |
| --- | --- | --- | --- | --- | --- | --- |
| before, measured again (889faaa4) | +206 | +207 | +357 | +1062 | +525 | +1230 |
| 1. kept constants, no checks (090326ec) | +209 | +209 | +357 | +877 | +532 | +1058 |
| 2. matrix phase for the radar (cb4e4cf0) | +210 | +208 | +359 | +774 | +530 | +946 |
| 3. Python floats in the trajectory and the VN-300 (6a27866a) | +160 | +156 | +328 | +739 | +452 | +862 |

The step with no suite stays at 3054 to 3064 us calm and 3487 to 3495 us on the sea (the spread
of one median is about 10 to 30 us, so a change below about 10 us is not measured).

1. Kept constants (`Sea._wave`: the wavenumbers and the cos and sin of the directions;
   `Sea._slope_weight`: the slope weights per half base, at most 8 kept), used by each
   evaluation of `Sea` with the same arithmetic, and the radar calls with no check. One A121 on
   the 225 sea: -185 us per step, not the -125 us of the calls timed alone. The cause of the
   difference is not measured (a guess: in the flight a call is slower than alone, as each part
   in the profile is; it is part of the 154 us not explained above). Bit equal: the samples of
   the gate case (two A121 and a VN-300, 250 steps calm and 250 on the 225 sea, 2900 samples)
   are equal to the bit, and a test holds the formula of the sea to the bit.
2. The radar reads the sea by its own path (`Sea._matrix_height`,
   `Sea._matrix_height_and_slope`: the phase `points @ (k cos chi, k sin chi) + (phase - w t)`,
   the height `cos(psi) @ a`). The engines and `frame` keep the order of `_phase`, so a flight
   does not change. One A121 on the 225 sea: -103 us more (steps 1 and 2: -288 us; the calls
   timed alone gave -203 us). What moved: the heights of this path differ from those of
   `Sea.height_m` by the rounding, which grows with the phase (measured on the 225 sea of
   Hs 0.3 m: 1.4e-16 m at 0.5 m from the origin, 1.6e-15 m at 30 m, 6e-14 m at 1000 m and 170 s).
   The echoes of `echoes_at_0eb4d58c.json` were bit equal in range; now they differ by up to
   8.9e-16 m in range and 8.5e-14 in amplitude, and the test holds the ranges to 1e-14 m (no
   source, the rounding; call 26 of 10.3 says "bit equal": that is now "to 9e-16 m"). The 2900
   samples of the gate case are still equal to the bit. A probable cause (read in the code, not
   measured): the tracker takes the sweep in float32 (`a121_tracker.py`, as the C code), whose
   step is about 6e-8 of the value, so a change of 1e-15 m in a range almost never changes a
   float32 point of the sweep. That is not a rule for each flight. Also moved: `echoes_of`
   refuses a time that is not finite with `ValueError` (951eb627); before, `Sea.height_m`
   refused it with `InvalidDefinition`, and only with a sea.
3. The VN-300 (+197 us on 889faaa4 in the profile script, +207 in the time case). There is no
   single hot spot. The profile (`perf_counter` wrappers, us per step, 2 samples; the cost of a
   wrapper itself is in its row and is not measured) gave: the suite wiring 41 (`trajectory_of` 23, the `replace` of
   `Outputs` 7, `clock_times` 4, `sensor_start`, `release`, `sample_lines`), `at_point` 70 (the
   matrix of a quaternion 7 per call, the slerp 7, the spline 5, five cross products), the rest
   of the truth 19, the errors and the value 98 (the walk and white noise 30, the two
   Gauss-Markov processes 18, the quaternion of a matrix 10, the value and sample objects 6).
   The cause is the many NumPy operations of each sample on arrays of 3 or 4 values and on
   NumPy scalars: each costs 0.3 to 2 us alone (measured: an addition of two 3-vectors 0.3 us,
   a 3 x 3 product with a vector 0.7 us, a `cumsum` of one row 2.2 us), and more in the flight
   (the matrix of a quaternion after the cut: 2.3 us alone, 4.1 us per call in the profile; the
   walk and white noise of one sample before the cut: 6.7 us alone, 15 us in the profile). The cut moves the arithmetic of the elements to Python
   floats where it is the same IEEE operation in the same order (the matrix of a quaternion,
   the slerp, the spline, `nu`, the cross products and sums of `at_point`, the quaternion of a
   matrix, `np.linalg.norm` as `sqrt(q . q)` (its formula for a 1-D vector), no `cumsum` for one
   row), and gives `PointMotion.rates` so that the VN-300 does not compute `nu` two times.
   Bit equal: the 2900 samples of the gate case (that flight holds the six velocities of a
   straight trim, so its attitude does not change: it does not test the turning parts); the
   samples of a VN-300 (case axes not the body axes, `raw_imu`) and an A121 on 900 turning
   steps without a simulator, the code before and after the cut (`gate/turning.py`: rates to
   0.5 rad/s with echoes, calm and the 225 sea, and rates to 3 rad/s with attitudes past 90
   deg; three of the four branches of the quaternion of a matrix): 0 of 3510 samples differ;
   and a test that holds `at_point` to the bit against the NumPy form (`np.cross`, `np.arccos`,
   `np.sin`, `np.linalg.norm`) on 200 random steps. Kept in NumPy: the matrix products
   (`rotation @ vector`, 3 x 3 products, `q0 @ q1`, `q . q`): on 20 000 random 3 x 3 cases a
   Python sum in the same order differs in the last bit from the NumPy product in 70 to 97 % of
   the cases (OpenBLAS; another order or a fused multiply-add, the cause is not measured), so
   moving them changes values.
   The VN-300: -50 us (about 24 %); the A121 also gets -31 us calm from the shared trajectory.
   After the cut (profile, us per step): the suite wiring 40, `at_point` 40, the rest of the
   truth 13, the errors and the value 82 (the walk and white noise 20, the Gauss-Markov
   processes 17, the six noise draws 10 of these). What is left is mostly the NumPy calls of
   the noise (three streams, two samples), the matrix products and the objects; a larger cut
   needs a value that moves (the products on Python floats) or a compiled kernel.

With the three cuts, one A121 and a VN-300 add 452 us calm (18.1 % of 2.5 ms) and 862 us on the
225 sea (34.5 %), against 525 and 1230 us before. The 125 us target is still missed.

Gates on the tree of the three cuts (6a27866a; the check of the time of 951eb627 came later, it
changes no flight): the digest gate of this section (480 steps, the craft as it
is against the craft with two A121 and a VN-300): 0 steps differ, trims equal, the control
(flap command + 1e-12 rad) differs; the unchanged `flight_digest.py` of 19.46 against its result
on the health-line head 5ce35612: 0 of 480 steps differ, 3 trims equal (the kept constants of
step 1 are also in the host sea calls of the engines). Tests: `tests/sea`, `tests/sensors`,
`tests/definition/test_vn300_part.py`, `tests/test_import_boundary.py` 361 passed, 14 deselected
(`radar_c`); `pixi run lint` and `pixi run typecheck` no finding. `test-all` was not run.

Tiers. `pixi run test-all` ran one time, on eb8a3cf1 with the edits of `GLOSSARY.md`,
`README.md` and this design that were not yet committed (later 575369b6 and afbd2cad): 4280
passed, 1 skipped, 24 xfailed (the same skip and xfails as the health line: 4110, 1, 24), 0
failed, in 12 min 47 s. `pixi run lint` and `pixi run typecheck` then found the copied firmware
script `tests/data/sensors/a121_golden/gen_golden.py` (import order; the imports of a212sim
cannot resolve here): both tools now leave out that byte copy (550a720f, `pyproject.toml`). The
fixes of the final review (the studio and the report script read a `Vn300`, the suite refuses a
negative seed, text) came after it. `test-all` was not run again on them. On the final tree:
`pixi run lint`, `pixi run typecheck` and `pixi run typecheck-studio` pass with no finding;
`pixi run test-studio` 254 passed; `tests/sensors`, `tests/test_report_stage3.py` and the guard
set (`tests/test_import_boundary.py`, `tests/test_readme.py`,
`tests/definition/test_station_rule.py`, `tests/baseline`, not `reference_slow`, not `tables`)
316 passed, 14 skipped (the `radar_c` tests: no `HS_RADAR_C_SRC`). The mark `radar_c` (14
tests) is not in `test-all`. `test-reference` was not run (the engines do not change).

The compiled kernels (2026-12-15, branch `sensors-cost` from 3515b56f; scripts and results
`~/claude-scratch/2026-12-15/sensors-numba/`). Denis: bit equality with the old output does not
matter; a new dependency is accepted if it is the right tool; the tests keep their tolerances.
The numeric parts of the sensors are Numba kernels in one module, `sensors/kernels.py` (numba
0.68.1 from conda-forge; nopython, no fast math, `error_model="numpy"`, the machine code kept
on disk in `src/hydrosandbox/sensors/__pycache__`, the default of Numba, not in git and not in
the key of the test store; the sensor modules import the module inside their functions, so
`import hydrosandbox` does not import numba, which costs about 160 ms). The sensor modules keep
the objects: `Sample`, the values, `DelayQueue`, `NoiseSource` (the draws stay NumPy: a Numba
call that takes a `numpy.random.Generator` costs 5.5 us, a call with 6 arrays 0.3 us), the
clocks, the failed frames and the recovery, the reasons. The calls per step: the VN-300 one
(`vn300_step`, all its samples) and three draws; the A121 two per valid frame (`radar_frame`:
the pose, the echoes, the window and the clean sweep; then Python draws the noise, only for a
valid frame, as before; `radar_measure`: the noisy sweep, the tracker in float32 and the flags).
`echoes_of`, `a121_distance_process`, `ImuErrors.draw`, `quaternion_xyzw` and
`StepTrajectory.at_point` wrap the same kernels; the NumPy paths are deleted, also
`Sea._matrix_height` and `Sea._matrix_height_and_slope` (step 2 of the cuts above: no reader is
left; `Sea._wave_vectors` stays for the kernel). The kernels add their sums in their own fixed
order (plain sums from index 0), not the order of BLAS. The constants (gravity, the limits of
the echoes) come in as arguments, so the disk cache, which sees only `kernels.py`, cannot keep
an old value.

| Step (commit) | VN-300 calm | VN-300 sea | A121 calm | A121 sea | A121 and VN-300 calm | A121 and VN-300 sea |
| --- | --- | --- | --- | --- | --- | --- |
| before, measured again (3515b56f) | +164 | +161 | +329 | +748 | +453 | +871 |
| 1. trajectory kernel, `StepTrajectory.packed` (68ac1318) | +128 | +129 | +294 | +704 | +403 | +816 |
| 2. VN-300 step kernel (6434d917) | +54 | +51 | +299 | +720 | +330 | +750 |
| 3. tracker kernel, float32 (a20bfbe2) | +52 | +51 | +221 | +640 | +252 | +669 |
| 4. echo, frame and measure kernels (af5bf759) | +57 | +46 | +79 | +347 | +107 | +384 |

The case and the harness are those of "The cuts built" (`time_gate.py`, 2 processes, 3 rounds,
6 medians, us per step against the craft with the sensor parts and no suite). The step with no
suite: 3059 to 3068 us calm, 3485 to 3499 us on the 225 sea. One A121 and a VN-300 now add
107 us calm (4.3 % of 2.5 ms; 3.5 % of the 3.06 ms step): the target of section 7 (125 us) is
met in calm water. On the 225 sea they add 384 us (15.4 % of 2.5 ms): missed.

Where the time is after step 4 (profile with `perf_counter` wrappers, one A121 and a VN-300,
us per step; a wrapper costs 0.2 us per call, 44 calls per step): calm, `radar_frame` 22 (the
sweep: 120 x 12 `exp` per frame), `radar_measure` 6, `vn300_step` 3, the noise draws 16
(6.8 NumPy calls), the objects (`Sample`, values, queue, clocks, `_at`, `_down`) about 25, the
wiring (`trajectory_of` 5, `replace` of `Outputs` 8, `step_end` 7, `sample_lines` 1) about 21.
On the 225 sea `radar_frame` takes 297 (156 us per frame): the libm `cos` and `sin` of the sea
reads, 49 x 225 `cos` and 12 x 225 `sin` per frame (13 725 calls, about 7 to 11 ns each). The
rest is object handling and the libm floor, so the port stops here. Below this floor: a
vectorized trig or a cut that changes the model (fewer rays, iterations or sea components for
the radar: the cut table above). Denis chose the vectorized trig ("The vector sine and cosine"
below: no new library; the values move by up to 3.3 ulp, not "about 1 ulp").

What moved (the values move by the rounding only; the records of 3515b56f against the final
tree):

- A121 samples: 0 of 1900 differ in the gate case (`samples.py`, two A121 and a VN-300, 250
  steps calm and 250 on the 225 sea), 0 of 4419 in the branch record (`gate/branches.py`: three
  A121 settings on turning steps, calm, 225 sea and past 90 deg, with a hull echo, dropouts,
  recovery and late reads). The tracker kernel is bit equal to the Python tracker on the 3400
  golden frames and on 20 000 random frames at four frame periods (each result and the state
  after each frame); `radar_c` (the firmware C code, 14 tests) passes.
- Echoes: on the 4179 `echoes_of` calls of the branch record, 6732 of 38 909 ranges differ, by
  up to 1.8e-15 m, amplitudes up to 1.1e-14; reasons and counts equal. The 12 pinned echoes of
  `echoes_at_0eb4d58c.json`: ranges up to 1.3e-15 m (was 8.9e-16 m), amplitudes 8.5e-14; the
  test keeps its 1e-14 m and 1e-12 bands.
- VN-300 samples: all differ in the last bits. Gate case: 1000 of 1000, up to 2.8e-16 m/s^2
  and 2.2e-16 m/s. Branch record (case axes not the body axes, windows 1, 3 and 4, 400 and
  100 Hz, rates to 3 rad/s): `linear_accel_ned_ms2` up to 6.8e-13 m/s^2, the raw and body
  accelerations 1.1e-13, `vel_body_ms` 2.8e-14 m/s, `omega_rad` 3.6e-15 rad/s, the quaternion
  3.3e-16. The bias walk is now a running sum (it was a `cumsum` then the bias).
- The test that held `at_point` to the bit against the NumPy form holds it to 1e-12 relative
  and absolute (`test_point_motion_is_the_numpy_vector_form_to_the_rounding`, with the
  position too). The spy of `test_time_dependence` (the private sea calls) is gone: the test
  checks the ranges at two times. `test_the_matrix_path_is_the_height_and_slope_to_the_rounding`
  is deleted with the matrix path.
- The values no longer follow the BLAS build (the NumPy products did); they follow the libm
  of the environment and the machine code that Numba makes for the CPU (no fast math, so no
  change of the order of operations).

Gates on the final tree (af5bf759): the digest gate of this section (480 steps): 0 steps differ (the spoil control differs as it must); the
unchanged `flight_digest.py` of 19.46 against its result on 5ce35612: 0 of 480 differ, the trims equal. Tests:
`tests/sensors`, `tests/sea`, `tests/definition/test_vn300_part.py`,
`tests/test_import_boundary.py` 360 passed (two new boundary tests: only `sensors.kernels`
imports numba and only the sensor modules import it, inside functions; `import hydrosandbox`
does not import numba); `radar_c` 14 passed; `pixi run lint` and `pixi run typecheck` no
finding. `test-all` was not run. `pixi.lock` and `src` are in the key of the test store, so the
next default-tier run computes the stored references again. The compile time: the first run on a machine with an empty cache
compiles the three step kernels (`radar_frame`, `radar_measure`, `vn300_step`) in about 3.6 s
(the record of `gate/branches.py`: 4.8 s cold, 1.2 s with the cache); later runs load the
machine code (1.3 MB) from the cache. numba 0.68 needs numpy below 2.6 (the lock has 2.5.5):
a numpy upgrade past 2.5 waits for a numba release that supports it.

The vector sine and cosine (2026-12-15, branch `sensors-cost`; scripts and results
`~/claude-scratch/2026-12-15/vtrig/`). Denis: bit equality does not matter; a new dependency
is accepted if it is the right tool; the NumPy reference engine stays valid; the tests keep
their tolerances. The machine: Zen 3, AVX2, no AVX-512; numba 0.68.1, llvmlite 0.50.0
(LLVM 22.1.8), conda-forge.

| Option | Result here | Time | Error against the exact value (mpmath, 200 bits) | Needs |
| --- | --- | --- | --- | --- |
| 1. Numba with SVML (LLVM calls `__svml_cos4` in a SIMD loop) | does not work | not measured | not measured; which SVML form (accuracy) Numba would take could not be checked, as SVML does not load | an llvmlite with the SVML patch: `numba -s` gives "llvmlite Using SVML Patched LLVM: False", "SVML Operational: False" (the conda-forge build has no patch), and `intel-cmplr-lib-rt` (27 MiB, Intel proprietary licence). The LLVM option `-vector-library=SVML` (or `LIBMVEC`) is not in libllvmlite: `set_option` takes it with no error, the IR keeps `llvm.cos.v4f64` and has no `__svml_` or `_ZGV` symbol |
| 1b. glibc libmvec (`_ZGVdN4v_cos`, AVX2) | does not work (the same LLVM option) | not measured | not measured | a call written by hand to the vector symbol: an ABI for each CPU and a fallback with no AVX2; not done |
| 2. The loop shape only: for each read the phase row, then the cosine row (libm), then the sum | LLVM makes the cosine loop `llvm.cos.v4f64`, and the machine code calls the scalar libm `cos` four times for each vector (four `callq` through the address of `cos`) | `echo_set` 147.8 us per call (before: 141.2): no gain | bit equal to before | nothing |
| 2b. One reduction for the sine and the cosine of a phase | not built | the sine is in 12 of the 61 reads of a frame; all the sines of a frame cost 3.4 us (option 3), so the gain is less than that | | |
| 3. The sine and cosine of Arm Optimized Routines v20.02 (`math/v_sin.c`, `math/v_cos.c`), in the loop shape of 2, with explicit fused multiply-adds | works: the loops are SIMD (`vfmadd...pd` and `vroundpd` on `ymm`) | 1.20 ns per cosine, 1.25 ns per sine (libm 6.90 and 6.93 ns); `echo_set` 30.2 us per call | at most 3.29 ulp, 3.65e-16 (libm 0.51 ulp, 5.6e-17) | nothing: 40 lines in `kernels.py` |
| 3'. Option 3 with a multiply then an add (no fused operation) | works | 1.61 ns per cosine | the reduction is not exact: 2.7e-12 on the sea phases to 1000 m and 3600 s, 4.6e-10 near 2^23 rad | refused |
| 3 and four part sums | works | `echo_set` 24.9 us per call | the sums move by the rounding | nothing |

The choice: option 3 with the four part sums. It is the only option that runs on this stack
with no new package, its error is stated by its source and measured here, and it gives the same
bits on each CPU (the fused multiply-add is one rounding by IEEE 754 on each CPU; the other
operations are plain IEEE operations, with no fast math). The origin: Arm Optimized Routines
v20.02, as Arm contributed it to LLVM (https://reviews.llvm.org/D75355, `libc/AOR_v20.02`;
Apache-2.0 WITH LLVM-exception); the files state "worst-case error is 3.5 ulp", and the
absolute error 0x1.be222a58p-53 on [-pi/2, pi/2] for the polynomial. The constants are those of
the files, bit for bit; the operations are those of the files in the same order; the sign is a
product by +1 or -1 in place of the sign bit, and the parity of the multiple of pi is
`m / 2 - floor(m / 2)` in float (AVX2 has no packed conversion of a double to a 64-bit
integer). The files are good for |x| below 2^23 rad; at or above it (or for a value that is not
finite) `kernels._cos_sin_row` makes the whole row again with libm, as the files call the scalar
function. On the sea the phase is far below this limit: on the 225 sea the largest wave number is
6.6 rad/m and the largest frequency 8.1 rad/s, so |psi| is about 3.6e4 rad at 1000 m and
3600 s. The phase grows with the time and with the distance from the NED origin: a craft at
6 m/s into the waves adds about 6.6 x 6 + 8.1 = 48 rad/s, so it reaches 2^23 rad after about
2 days of flight (sooner when faster). After that the values stay correct (the libm rows) but
the time goes back to the libm floor. No gate case uses the libm path; a test does.

The error (40 000 values per set, `vtrig/acc_gen.py`, `vtrig/acc_ref.py`, the values made by
the compiled rows of length 225 with the scalar tail; max over the set):

| Set | Cosine: ulp, absolute | Sine: ulp, absolute | libm cos, sin: ulp | Half the spacing of psi (the rounding already in psi) |
| --- | --- | --- | --- | --- |
| uniform in [-pi, pi] | 2.96, 3.3e-16 | 3.11, 3.5e-16 | 0.51, 0.51 | 2.2e-16 |
| log-uniform to 2^23 | 3.29, 3.6e-16 | 3.06, 3.4e-16 | 0.51, 0.51 | 4.7e-10 |
| the doubles nearest to multiples of pi/2, to 2^23 | 1.50, 3.3e-16 | 1.50, 3.3e-16 | 0.50, 0.50 | 4.7e-10 |
| sea phases, hits to 30 m, t to 10 s (|psi| to 314) | 3.07, 3.4e-16 | 3.15, 3.5e-16 | 0.51, 0.51 | 2.8e-14 |
| sea phases, hits to 1000 m, t to 3600 s (|psi| to 3.6e4) | 2.92, 3.2e-16 | 3.06, 3.4e-16 | 0.51, 0.51 | 3.6e-12 |

So the error of the sine and cosine (3.7e-16 at most) is less than the error that the rounding of
psi itself gives (`|d cos / d psi|` times half the spacing of psi) for all |psi| above about 2:
100 times less at the gate phases, 10 000 times less at 1000 m and 3600 s. In the height it is
at most `sum a_j` x 3.7e-16.

Time (the case and harness of "The cuts built": one `time2.sh` run of 2 processes x 3 rounds,
6 medians, us per step added against the no-suite case of the same run; the commits measured in
one session, interleaved, as the machine was shared; the rows are the runs in which no process
was disturbed, that is the no-suite rounds of each process inside about 40 us):

| Step (commit) | VN-300 calm | VN-300 sea | A121 calm | A121 sea | A121 and VN-300 calm | A121 and VN-300 sea |
| --- | --- | --- | --- | --- | --- | --- |
| before, measured again (c416cd31) | +54 | +50 | +84 | +341 | +112 | +378 |
| 1. Arm sine and cosine, rows per read (e1d8f4b1) | +54 | +50 | +78 | +146 | +110 | +172 |
| 2. four part sums (475b76c3) | +53 | +51 | +79 | +137 | +109 | +162 |

The step with no suite in these runs: 3077 to 3081 us calm, 3509 to 3530 us on the 225 sea. The
other undisturbed processes of the session give, for one A121 and a VN-300 on the 225 sea:
170 to 176 us after step 1 and 151 to 172 us after step 2; HEAD 360 to 384 us. So the
four part sums take off 0 to 20 us in the flight (about 10 us for the A121 alone), near the
noise; the gain timed alone (below) is firm. One A121 and a VN-300 now add 109 us calm (4.4 % of
2.5 ms; the target of section 7 met) and about 162 us on the 225 sea (6.5 % of 2.5 ms; 5.3 % of
the measured 3.06 ms step; 12 us above 150 us); before 378 us. The
sea part of one A121 frame (`echo_set` timed alone, 400 frames on the 225 sea, 12 rays,
4 iterations): 141 us before, 25 us now.

The new floor. Of the 25 us per frame on the sea, the 13 725 sines and cosines take about 17 us
(1.2 ns each, measured alone); the phases, the sums, the rays and the rest take the other 8 us
(estimate, not measured one by one; the four part sums took 4.8 us off).
A loop that makes the phase and the cosine in one pass was measured slower (29.3 us against
24.5 us). Below this floor are only cuts of the model (fewer rays, iterations or sea components
for the radar; the cut table above). In calm water the floor is that of the port: the objects
and the wiring about 45 us, the NumPy noise draws about 16 us.

What moved (against c416cd31):

- Echoes, the 4179 `echoes_of` calls of the branch record (1393 on the 225 sea): 5672 of
  38 909 ranges differ, by up to 5.6e-16 m; 1432 amplitudes, by up to 1.1e-14; reasons, counts
  and weights equal. The 12 pinned echoes of `echoes_at_0eb4d58c.json`: ranges up to 6.7e-16 m
  (was 1.3e-15 m), amplitudes 8.5e-14 (was 8.5e-14); the test keeps its 1e-14 m and 1e-12
  bands, its docstring gives the new largest value.
- A121 and VN-300 samples: 0 of 2900 differ in the gate case (`samples.py`), 0 of 8469 in the
  branch record (`branches.py`).
- No test band changed. One test added: the sea sine and cosine within 4 ulp of libm (3.5 ulp
  of Arm plus 0.5 ulp of libm) on the sea phases to 4e4 rad, the multiples of pi/2 and
  [-pi, pi], and a row with a value of 2^23 rad equal to libm to the bit.
- The sea values of the echo kernel no longer follow the libm of the environment: the same
  bits on each machine (below 2^23 rad). The turns of the trajectory and the VN-300 keep libm
  (`sin`, `cos`, `acos`), the sweep keeps libm `exp`.
- The compile time: `gate/branches.py` with an empty cache 5.7 s (before 4.8 s), with the cache
  1.1 s (before 1.2 s); the cache 1.7 MB (before 1.3 MB).

No new dependency: `pixi.toml`, `pixi.lock` and CI do not change.

Gates on the final tree (475b76c3): the digest gate of this section (480 steps, the craft as it
is against the craft with the sensor parts and against two A121 and a VN-300): 0 steps
differ, trims equal; the spoil control (flap command + 1e-12 rad) differs as it must. Tests: `tests/sensors`, `tests/sea`,
`tests/definition/test_vn300_part.py`, `tests/test_import_boundary.py` 361 passed; `radar_c`
14 passed; `pixi run lint` and `pixi run typecheck` no finding. `test-all` was not run.

### 10.3 Calls of the builders

Each call: what was chosen, its origin, and what it costs if it is wrong. "Ruling" means that
the controller of the build decided it; the others are calls of the task that built them,
accepted by the review. The task reports and reviews are in
`~/claude-scratch/2026-12-14/sensors-sdd/sdd-records/` (not in the repository).

Layout and wiring

1. `step_end` lives in `sim/advance.py`, not in `sensors` (ruling: else `sensors` imports `sim`,
   a cycle). Cost if wrong: one function to move.
2. `sensors` is layer 3 of the import table (above `health`, `sea`, `definition`, `case`;
   below `sim`). Cost: none; `sim` imports `sensors`, never the reverse.
3. `SensorModel` has `name`, `part` and `make_state(craft, seed)`; `hs.build` refuses a missing
   part by name; a part of the wrong kind is refused by the model at `Simulator.state`, not at
   the build. Cost: a wrong kind is found after a trim, not before.
4. The sensors run on the sensor state of the `State`, not on the suite of the simulator that
   steps it. A state made by a simulator with no suite gives no sample on any simulator (a trim
   can be used across simulators with equal ids; the suite is in no id). Cost: a user who
   makes the state with the wrong simulator gets no sample, with no line.
5. The clock instants of a step are clamped to the step (`clock_times`): a float error of an
   instant far from t = 0 cannot fall outside the step. Cost: none measured (0 instants outside
   in scans to 100 000 s).
6. `sample_lines`: one line per step, sensor and reason, with the count in `number`; also for
   the notes of valid samples (coasting, acquiring). An INVALID sample with no reason is a
   fault of the sensor code (`ValueError`). Cost: none.
7. An error of the sensor code after the step marks the state faulted with
   `sensor_step_error` (a fault kind) and is raised again (ruling: the loss of the samples of
   the step must leave a record). Cost: a bug of a sensor stops the flight of that state.
8. `Status.OK = 3`, `Status.INVALID = 4`: values of this simulator, no source (the firmware
   gives 0, 1, 2 for MEASURED, COASTING, ACQUIRING). Cost: none, no outside use.

Trajectory

9. Position: cubic Hermite with the velocities at the two ends; attitude: slerp between the
   ends; the angular acceleration `alpha` = the change of the rates over the step; the linear
   acceleration = the mean `d(nu)/dt` of the step. No source for the order of the error inside
   a step. Cost: the values between the ends of a step are interpolated, not integrated.
10. The point acceleration is inertial: `a_n + omega x v + alpha x r + omega x (omega x r)`
    (ruling; the first build had no `omega x v`: 1.2 m/s^2 missing in a steady turn at 6 m/s and
    0.2 rad/s). Cost: one term in a read-only path.

VN-300

11. The values are in the axes of the sensor (`x_axis`, `z_axis` of the part; default the body
    axes) (ruling). Cost: one rotation if Denis wants craft axes.
12. Velocity error: first-order Gauss-Markov per NED axis, sigma 0.05 m/s (datasheet), time
    constant 10 s (no source) (ruling). Attitude error: the same process about NED axes, sigmas
    0.1, 0.1, 0.3 deg (datasheet), time constant 10 s (no source) (ruling). Both start from a
    stationary draw. Cost: the time constants set how slow the INS errors move.
13. Each frame change of the INS output uses the attitude with its error (ruling): the body
    velocity is consistent with the quaternion and a tilt error `d` leaks `g d` into the linear
    acceleration (0.017 m/s^2 at 0.1 deg). Cost: none if the unit does the same.
14. The window filter (`filter_window`, default 1) averages the IMU quantities on the internal
    400 Hz grid before the noise (spec 6.2 order); the quaternion and the velocities are not
    filtered. With a window n > 1 the white noise is not divided by `sqrt(n)` as in the unit
    (stated limit). Cost: at window 1, none.
15. `rate_hz` must be 400 / m for a whole m (a rule of this simulator, no source). The bias walks
    start at 0 (no turn-on bias) and use a walk horizon of 3600 s (the plan, no source: the
    datasheet gives a stability, not a horizon). `ins_status` is always `0x02` (aligned) and the
    status always OK: no alignment phase. The 16 g range is not checked (no saturation kind).
    Cost: no alignment or saturation case can be tested.
16. Noise streams `name`, `name.attitude`, `name.velocity` (ruling: "." because a sensor name
    cannot hold "."; "/" collided). Cost: none.
17. The quaternion has scalar >= 0, so its sign flips when the rotation passes 180 deg (for
    example a heading through 180 deg). Cost: a reader that differences quaternions must align
    the signs.
18. A `Vn300` or `HeightRadar` on a joint is read at zero joint angles. Cost: a sensor on a
    moving part reads the wrong place.

A121 echoes and sweep

19. Rays: ray 0 on the boresight, equal steps of `cos` of the angle, the golden angle in
    azimuth; 12 rays and 4 iterations (the plan). Cost: see 10.2 (the bias moves with the ray
    count; 12 rays: 7.7 to 11.5 mm over a roll of 0 to 10 deg, converged 9.6 mm).
20. Rays more than 50 deg from the vertical give no echo (ruling; a212sim `max_incidence_deg`).
    Cost: a setting.
21. The amplitude law `sec(th)^2 exp(-tan(th)^2 / (2 mss))` with the angle to the local tilted
    normal; `a212sim` uses the slope difference in the vertical frame (equal on a level surface;
    1.02 inside the glistening zone, 1.06 to 1.09 at its edge). `mss` = `ECHO_MSS` = 0.02, a
    module constant (a212sim reference scenario). Cost: the bias `h mss / 2` is fixed to one
    roughness; real water is 0.005 to 0.04.
22. Quadrature weights per ray (ruling): the solid angle over `pi mss`, so the unit of the
    amplitudes does not move with the ray count (1.03 at 12 rays, 0.995 at 192). Cost: none.
23. The echoes add in power (a212sim: unit-power random gains per facet). Cost: an amplitude
    sum gives a bias 2 to 3 times larger.
24. The hull echo: at 2 times the nearest range (`hull_factor`, no source), with the amplitude
    `hull_strength` (no source, default 0), only with a direct echo, not scaled with the direct
    echo (ruling). Cost: a faded direct echo lets the hull echo win, as the minipoc log says.
25. No range law (no `1 / R^2`), no antenna pattern in the cone, no speckle (the range noise
    stands for the scatter). Cost: saturation and no-echo do not depend on the height; the
    off-axis rays have too much weight (part of the 2 mm above a212sim, open point).
26. `Sea.height_and_slope` keeps the central difference of half base 10 mm (the old definition),
    not the analytic gradient (they differ by up to 2e-3 relative at small slopes on the 225
    sea). Cost: none (ranges bit equal to the old code, amplitudes to 9e-14; since the matrix
    phase of 10.2, step 2, ranges to 9e-16 m; since the compiled echo kernel of 10.2, to
    1.3e-15 m; since the vector sine and cosine of 10.2, to 6.7e-16 m).

A121 tracker, values and faults

27. The tracker is a port of `a121_distance_process` (TRACK) in float32 as the C code; the
    rescale `tracker_at_period` in float32 too (ruling: ratio 1.1 gives `n_acq` 31 in C, 29 in
    float64). `TrackerConfig` is stricter than C (`n_acq` odd, 1 to 63, the Kconfig range).
    Cost: none found (3239 ratios and 3400 golden frames equal).
28. The C comparison uses `ctypes` and `gcc`, not cffi (cffi is not in the environment), in the
    mark `radar_c`, which `addopts` and `test-all` leave out; it runs only with
    `HS_RADAR_C_SRC`. Cost: the C equality is checked only by hand before a merge.
29. Range noise 14.8 mm (`clr_rmse_debiased` of a212sim), not 17 mm (that is the RMS with the
    7.6 mm bias); `range_bias_m` 0 (the bias comes from the cone). Cost: none if a212sim is
    right.
30. The hull fault is a truth check: the echo nearest to the interpolated distance of the
    selected peak is the hull echo, inside one `echo_width_m`; only on MEASURED frames (an
    ACQUIRING frame has no lock) (ruling, accepted). Cost: an ACQUIRING sample near 2h has no
    fault line; consumers must not use ACQUIRING values.
31. One reason per sample, in an order: failed, recovery, then the water reasons, then hull
    lock, saturated, delayed, coasting, acquiring. Cost: a frame with two conditions shows the
    first only.
32. Recovery only from failed frames (ruling, firmware): `dropouts` (no source), 5 failed
    frames (`Kconfig`), the back-off 0.1 s doubling to 1 s (`a121_policy`), the tracker reset
    at the recovery (ruling, firmware `recover`), `recovery_frames` 10 (no source). Cost: a
    dropout is the only cause of a failed frame; the time of a failed fetch is not modelled
    (10.4).
33. Invalid frames do not run the tracker, and draw no noise (stated limit; the firmware runs
    its tracker on each frame it measures). Cost: after a gap the COASTING and ACQUIRING path
    differs from the firmware.
34. OUT_OF_RANGE is a truth check on the nearest direct echo; NO_ECHO when the sweep with no
    noise is below `noise_floor` at each point. Cost: the firmware sees only the tail of the
    echo and never says "out of range" itself.
35. The first frame starts at t = 0 (stamps at `frame_measure_s + k period`). With
    `frame_measure_s` equal to the period the first frame is DELAYED (parked Minor). Cost: one
    sample.
36. The values of the tests (echo width 66.4 mm from profile 3 and the depth filter, noise
    floor 41 dB below the calm peak from a212sim, window 0.2 m + 120 x 10 mm, half angle 26.5
    deg) are test values; the model has no default for them. The noise floor leaves out the
    gain of the depth filter (about 5 to 7 dB too much noise; parked Minor). Cost: the values
    of the real boat are open (section 9).
### 10.4 Not modelled

- GNSS: no position output of the VN-300, no GNSS rate or outage. The VN-300 has no alignment
  phase (status always OK, `ins_status` always aligned), no saturation (16 g not checked), and
  the window filter does not lower the white noise.
- The A121 flags `delayed`, `calibration needed`, `recalibrated` and the temperature (not in
  `A121Value`; the temperature is always None). Only `saturated` is modelled.
- The time of a failed fetch of the A121: the firmware bench records about 0.6 s or 1.02 s for
  a failed fetch and 30 ms to 0.6 s for a failing recovery attempt; the model puts failed frames
  on the frame clock and a failed attempt takes no time. A dropout (`dropouts`) is the only
  cause of a failed frame.
- The tracker on invalid frames (the firmware runs it on noise and on the tail of an echo).
- The range law `1 / R^2`, the antenna pattern in the cone, the phases of the echoes (speckle),
  the correlation of the sweep noise by the depth filter.
- Spray, foam, a breaking wave, a wet housing that still reads (no source; the sea design keeps
  them out too).
- The A212 (the seam is open: the value of a sample can be a record with more fields).
- The joint angles of a sensor part on a joint (read at zero joint angles).
- Sensors inside a hydraulic block (section 6.6: the element is ready, the block is not).
- A mark of a `Vn300` in the view: the studio lists it in CRAFT, group Sensors, kind `imu`,
  with its place and axes, but the scene (`export/scene.py`) draws only the `HeightRadar`
  parts, and the page has no `imu` drawing (it shows its plain dot for a name it does not know).

### 10.5 Open points for Denis

1. The cost (10.2). With the 12-ray default, on the MiniPOC step of 3.06 ms: the VN-300 adds
   207 us per step; one A121 adds 359 us in calm water and 1059 us on the 225-component sea; one
   A121 and a VN-300 add 524 us and 1232 us (21.0 % and 49.3 % of 2.5 ms); two A121 and a VN-300
   add 830 us and 2229 us. The target was below 5 % of the 2.5 ms step (125 us) for a radar and
   a VN-300. After the three cuts of 10.2 that change no setting (2026-12-15, "The cuts built"):
   the VN-300 160 us, one A121 328 us calm and 739 us on the 225 sea, one A121 and a VN-300
   452 us and 862 us (18.1 % and 34.5 %). After the compiled kernels of 10.2 (numba, your
   decision of 2026-12-15): the VN-300 57 us calm and 46 us on the sea, one A121 79 us and
   347 us, one A121 and a VN-300 107 us calm (4.3 %, the target met) and 384 us on the 225 sea
   (15.4 %, missed). After the vector sine and cosine of 10.2 (your decision of 2026-12-15;
   Arm Optimized Routines in the kernel, no new package, values move by up to 3.3 ulp of a sine
   or cosine): one A121 137 us on the 225 sea, one A121 and a VN-300 109 us calm and about
   162 us on the 225 sea (6.5 % of 2.5 ms; 5.3 % of the 3.06 ms step; 151 to 172 us over the
   undisturbed processes), against 378 us measured again in the same session. The target
   (125 us) is met in calm water and missed by about 37 us on the 225 sea. The sea floor is now the sines and cosines themselves (about 17 us per frame, 1.2 ns
   each); below it only a cut of the model (fewer rays, 3 iterations, fewer sea components or
   frames for the radar); your choice.
2. The bias. The converged model (192 rays) gives 9.6 mm at 1 m (`h mss / 2` = 10 mm), 2 mm
   above the a212sim A121 bias of 7.6 mm. The default of 12 rays gives 7.7 to 11.5 mm over a roll
   of 0 to 10 deg, so the height reads change with the roll by about 4 mm (24 rays: 8.6 to 9.3
   mm). Two questions: keep 12 rays as the default; and add the antenna pattern and `1 / R^2` of
   a212sim (they lower the weight of the off-axis rays and may close the 2 mm), or accept the
   difference. Also `ECHO_MSS` (0.02) is a module constant: a setting of the radar model would
   let the roughness of the water change.
3. The definition of a fault is wider. `health.py` and `GLOSSARY.md` now say that a fault is
   also "a value known wrong (a truth check)", for the hull lock on a step that is valid. This
   changes a definition of design 19.46 that you approved. The docstring of the field
   `Kind.fault` in `health.py` still has the narrow words (parked Minor).
4. A consumer must not use the value of an ACQUIRING sample: the hull fault is given only on
   MEASURED frames (an ACQUIRING value is the largest point of one sweep, with no lock).
   Confirm the rule; stage 7 (the ROS node) must keep the status with each value.
5. The values of the real boat (section 9, item 1): the A121 range window, beam width, mount,
   frame period and frame time, the noise floor and the echo width; the VN-300 mount and delay;
   the time offset of the bench. The model has no default for the A121 values.
6. cffi is not in the environment: the C test of the tracker uses `ctypes` and `gcc`. Adding
   cffi is a new dependency (your choice); `ctypes` works now.
7. The mark `radar_c` is in `pyproject.toml` (`addopts`) and in the `test-all` task of
   `pixi.toml`: the C comparison does not run in any tier, only by hand with
   `HS_RADAR_C_SRC=<folder drivers/a121> pixi run pytest -m radar_c
   tests/sensors/test_a121_tracker_c.py` (14 tests). A tier for it, or a run before each merge,
   is your choice.
8. "sample delayed" (`DELAYED_KIND`) means a read before the oldest kept trajectory, not a
   delay above a stated limit (section 6.7 of the first text). No sample is late by a limit.
9. The parked Minors of the reviews (none changes a flight value) are listed in the ledger
   `progress.md` of `~/claude-scratch/2026-12-14/sensors-sdd/sdd-records/`, task by task, with
   the reviews `task-N-review.md` beside it. The final review of the branch decides which to
   fix.
