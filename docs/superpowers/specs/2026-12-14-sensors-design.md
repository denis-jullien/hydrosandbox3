# Sensors design (stage 6, second design)

Date: 2026-12-14. Status: draft, waits for approval by Denis.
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
- The sea is read only through `sea.height_m(points_ne, time_s)`, `sea.velocity_ms(...)`
  and the frame helpers in `sea/frame.py`. They are analytic in time.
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
| A121 beam width, range window, mount, HWAAS, frame measurement time | A121 datasheet in `radar-workspace/docs`, firmware config; the builder reads them | to read |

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

`status` is a small enum per sensor. The A121 has `MEASURED`, `COASTING`, `ACQUIRING`
(the firmware values 0, 1, 2) and `INVALID` with a reason. The VN-300 has `OK` and
`INVALID` with a reason. A reason is a health-line `Kind`.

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

The sensor keeps a short list of samples that are not yet available. At each step it
returns the ones whose `t_available_s` is inside the step.

### 6.3 The trajectory of a step

`advance` gives each sensor an object with: the start and end time, the pose, the velocity
and the angular rate at both ends, and the acceleration of the step. Inside the step the
position uses a cubic Hermite curve; the attitude uses the rotation between the ends, with
the angular rate at both ends. The sea is read at the exact time. The sensor never reads
the plant state of a later step.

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
   set of rays. Each ray meets the sea surface by a few fixed-point iterations on the sea
   height at the hit point. Each hit is an echo with a range and an amplitude (the
   amplitude falls with the angle between the surface normal and the ray: no source for
   the law; the builder uses the simplest shape that gives the closest-point bias of
   `a212sim` and marks it "a212sim"). A second echo is added at twice the height: the water,
   hull, water path (range window and strength are "no source"; the minipoc log gives only
   the rate of the fault).
3. Sweep. The echoes become an amplitude sweep on the range grid of the firmware
   (`start_m`, `step_m`, `num_points`) with a Gaussian echo shape and the depth filter.
4. Tracker. A Python copy of `a121_distance_process` in `TRACK` mode: peaks above the level
   (30 % of the maximum), the one nearest to the alpha-beta prediction, gate, coast, acquire,
   parabolic interpolation. Its constants are given at 329 Hz and rescaled to the frame
   period as in `a121_tracker_at_period`.
5. Errors. The range noise and bias come from the `a212sim` results for the A121 (a bias of
   about `h * mss / 2` is a result of the geometry and must not be added a second time).
6. Invalid. No sample value when: the housing is under the surface, the range is outside
   the window (the firmware window), all echoes are below the noise, or the sensor is in
   recovery (5 failed frames). The reason is a `Kind` on the health line.

The status of the sample is the tracker status. The amplitude is a second value.

The A121 has its own flags: saturated, delayed, calibration needed, recalibrated, and the
temperature. The first build gives only `saturated` (from the amplitude) and leaves the
others as fields that are always false. Mark them "not modelled".

### 6.5 The VN-300

A new part, like `HeightRadar`: a name, a position (the lever arm), an orientation and a
mount. The sensor gives, at the IMU rate (400 Hz) and with the datasheet filter:

- the quaternion (scalar last), the body rates, the body and NED velocity, the linear
  acceleration in body and NED axes (gravity removed), and the INS status, the same fields as
  the old ROS contract;
- an option for the raw IMU (acceleration with gravity, angular rate), at the same rate.

Truth values come from the trajectory at the lever arm: velocity `v + omega x r`,
acceleration `a + alpha x r + omega x (omega x r)`. Errors: white noise from the density
times the bandwidth (a bias walk from the stability; the attitude error from the stated
accuracy as a slow random process). The attitude error is a heading and tilt error about NED
axes, a heading error about the vertical for any mount. No Kalman filter: the INS error is a
stated process, not an estimate. The VN-300 delay is "no source" and its default is zero, with a setting.

### 6.6 Sensors inside a hydraulic block (later)

A pressure sensor and a cylinder position sensor use the same element with a period of 1 ms.
They are made and read inside the hydraulic block, which has its own solver step. This
design only requires that the element needs no flow step. The block, its exchange interval
with the flow step and its cost belong to the hydraulics design.

### 6.7 Health line

New kinds (names are the builder's; each has a record with the sensor name and the step):
radar housing under water, radar out of range, radar no echo, radar coasting (a note, not
a fault), radar acquiring, radar locked on hull echo (known only to the sim: a truth check,
shown as a fault), sample delayed beyond a stated limit, sensor saturated. Run limits of
the sensors (for example a seed or period not valid) are build notes.

### 6.8 Where it lives

A new package for sensors above the sea and the craft frame, and below the simulator that
owns it. The simulator calls the sensors at the end of `advance` with the step trajectory
and puts the samples in `Outputs.samples`. `SIMULATOR_LAYERS` and its statement that no code
reads a radar must be changed. Both engines (NumPy and Warp) give the same trajectory data,
so the sensors do not depend on the engine.

## 7. Tests and gates

- Sample element: the period and phase of a sample list; a delay moves the sample to a
  later step; a step without a sample; the noise density gives the stated spectrum;
  quantization and range limits; the seed repeats the samples and another sensor does not
  change them.
- Trajectory: a constant velocity and a constant rate give exact values; the sea read at
  `t_sample` equals the analytic sea.
- Radar geometry: flat sea and a tilted craft give the exact vertical clearance
  (perpendicular range / cos); a plane wave of known slope gives the closest-point bias that
  `a212sim` states (a stated band); the housing under the surface is invalid.
- Tracker: the Python tracker equals `a121_distance_process` (cffi) on the golden data of the
  radar repository; the rescale of the constants equals `a121_tracker_at_period`; with a
  strong 2h echo and the tracker acquired on it, the fault appears and the health line
  shows it.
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
   branch `A212` for `tools/a212sim`). The cffi test of the C function is marked as a tier
   that runs only when the C source path is given; the default tier compares the Python
   tracker with the copied golden data.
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
