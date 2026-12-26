# Sources of the sensor fixtures and numbers

Each number or file here has its origin. The table of section 4 of the sensors design
(`docs/superpowers/specs/2026-12-14-sensors-design.md`) is the list that the code cites. No number
here comes from fcs-sandbox2.

## VN-300 (VectorNav), origin `datasheet`

Taken from the table of the sensors design, section 4 (copied 2026-12-15). The design cites the
VN-300 user manual UM005, section 3, for the rates, and the VN-300 datasheet (product brief) for
the other values.

| Value | Number | Document |
| --- | --- | --- |
| IMU rate and navigation output rate | 400 Hz | UM005, section 3 |
| Filter rate | 200 Hz | UM005, section 3 (not used by the model) |
| Gyro noise density | 0.0035 deg/s/sqrt(Hz) | datasheet |
| Gyro bandwidth | 256 Hz | datasheet |
| Gyro bias stability | < 10 deg/h | datasheet |
| Accelerometer noise density | 0.14 mg/sqrt(Hz) | datasheet |
| Accelerometer bandwidth | 260 Hz | datasheet |
| Accelerometer bias stability | < 0.04 mg | datasheet |
| Accelerometer range | 16 g | datasheet (not used by the model: no saturation) |
| Pitch and roll accuracy (dynamic) | 0.1 deg | datasheet |
| Heading accuracy | 0.3 deg | datasheet |
| Velocity accuracy | 0.05 m/s | datasheet |

No source (settings with a default in `hs.Vn300Model`):

- the output delay (default 0 s; bench item 6 of the radar roadmap, target < 0.2 ms);
- the time constants of the attitude and velocity errors (default 10 s);
- the start value of the gyro and accelerometer bias (0; the walk starts at power on).
- the horizon of the bias walk: the 1-sigma growth of the walk in 3600 s equals the bias
  stability (sigma per sqrt(s) = stability / 60); origin: the plan (task 5), no source. The
  datasheet gives a stability, not a horizon;
- the rule that `rate_hz` is `400 / m` for a whole m: a rule of this simulator (ruling R4), no
  source. Only the 400 Hz rate comes from UM005.

Standard gravity 9.80665 m/s^2: the value of the project (`hydrosandbox.sea.spectrum.G_MS2`).

## A121 tracker golden data (task 7), origin `firmware`

`tests/data/sensors/a121_golden/` holds two files copied on 2026-12-15 from the radar repository
`/home/denis/chGit/radar-workspace/fcs-radar-firmware-a121-ethernet`, branch `a121-ethernet`,
commit a6ea2a5 (Tue Dec 8 2026), folder `drivers/a121/tests/`:

- `golden_a121_distance.npz`: 3400 IQ sweeps of 120 points (3000 of the scenario of
  `experiments/a121_firmware.py`, 200 with a 2h hull echo, 200 with clutter at 0.35 m), the
  range grid (`start_m`, `step_m`), and the outputs of the a212sim Python references
  (`dist_argmax`, `amp_argmax`, `dist_nearest`, `dist_track`). The firmware C code reproduces
  `dist_track` to 1e-6 m (`test_a121_distance_c.py` of the same folder). The tracker test uses
  `dist_track` only.
- `gen_golden.py`: the script that made the `.npz` (needs the a212sim package of the `A212`
  branch: not run here). It is the record of the scenario.

The filter of the sweeps in the tests (`tests/a121_golden.py`) is the depth filter of
`a121_distance_init` and `a121_distance_process` with `step_length_points` 4 and
`peak_width_points` 104 (the values of `make_cfg` in `test_a121_distance_c.py`).
The tracker constants in the golden run: gate 0.06 m, level 0.3, alpha 0.5, beta 0.1,
max_coast 20, n_acq 33 (the same file); the firmware defaults are in `Kconfig` and
`a121_production.c` (lines 43 and 44).

The numbers of `tracker_at_period` in `tests/sensors/test_a121_tracker.py` are the output of
`a121_tracker_at_period` of `a121_distance.c` (built with gcc, `-O2 -std=c99
-ffp-contract=off`, called through ctypes) on 2026-12-15.

## Pinned echoes of the radar (task 8), origin: this repository

`echoes_at_0eb4d58c.json` holds the outputs of `echoes_of` (ranges, amplitudes, hull flags,
reason) at commit 0eb4d58c of this repository (branch `sensors`, 2026-12-15), before the gradient
of the last iteration moved to `Sea.height_and_slope`. Twelve calls: four origins, boresights and
times (in the file) on the calm water (no sea), one regular wave (height 0.4 m, period 4 s, from
30 deg) and the JONSWAP sea of 225 components (`Sea.jonswap(significant_height_m=1.0,
peak_period_s=3.0, from_deg=0.0, seed=1)`), footprint half angle 26.5 deg, `hull_strength` 0.3.
The script that made it is in the task 8 report of the sensors build (not in the repository).

## A121 numbers of a212sim (task 8), origin `a212sim`

`a212sim_a121.json` holds numbers copied on 2026-12-15 from the radar repository
`/home/denis/chGit/radar-workspace/fcs-radar-firmware`, branch `A212`, commit c4df049 (Wed Oct 21
2026). The A121 reference of a212sim is the emulation of the firmware
(`experiments/a121_firmware.py`: one channel, profile 3, HWAAS 40, one sweep per frame at
329 Hz) in the reference scenario of `doc/a212/simulation.rst` (head seas, Hs 0.6 m, Tp 4 s,
mss 0.02, craft at 12 m/s, sensor 1.0 m above the mean water, +-10 cm heave, +-2 deg pitch,
+-4 deg roll).

| Key | Value | Where | What |
| --- | --- | --- | --- |
| `clr_rmse_m` | 0.016644 | `tools/a212sim/results/a121_firmware.json`, `clr_rmse` | RMS of the per-frame clearance error (with the bias) |
| `clr_bias_m` | 0.007638 | same file, `clr_bias` | mean of the per-frame clearance error |
| `clr_rmse_debiased_m` | 0.014788 | same file, `clr_rmse_debiased` | standard deviation of the per-frame clearance error: the range noise of the tests |
| `frame_rate_hz` | 329 | same file, `frame_rate` | frame rate of the emulation |
| `sensor_height_m` | 1.0 | `doc/a212/simulation.rst`, "Reference scenario" | mean sensor height |
| `mss` | 0.02 | same section | mean square slope of the roughness (`ECHO_MSS` of the echoes); the converged cone bias of the model is `sensor_height_m * mss / 2` (`doc/a212/physics.rst`: "about 1 cm at 1 m") |
| `profile3_fwhm_m` | 0.080 | `tools/a212sim/a212sim/radar.py`, `PROFILE_FWHM_MM[3]` ("measured amplitude FWHM of the range response per profile (SDK docs)") | width of the echo envelope, profile 3 |
| `snr_ref_db` | 25.0 | `tools/a212sim/a212sim/radar.py`, `RadarConfig.snr_ref_db` ("per-channel peak SNR at HWAAS=1: flat water, mss 0.02, 1 m, nadir") | SNR at HWAAS 1; the SNR grows by 10 log10(HWAAS) (`RadarConfig.snr_db`) |
| `hwaas` | 40 | the golden configuration (`gen_golden.py`, `RadarConfig(hwaas=40)`), and `simulation.rst` ("HWAAS 40") | hardware averaging of the emulation |

`test_converged_bias_is_the_glistening_zone` asserts the converged bias of the model against
`sensor_height_m * mss / 2` (10 mm); `clr_bias_m` (7.6 mm) is only a stated comparison. The
"about 4 mm of slope geometry" of `simulation.rst` is `h <s^2> / 2` of the long waves of its
reference sea, not of the roughness `mss`, so the tests do not use it (fix round 1 of task 8).
The a212sim per-frame error has spikes to +100 mm (later glints win the peak, `simulation.rst`);
the range noise of the model is Gaussian.

## A212 numbers of a212sim, origin `a212sim`

`a212sim_a212.json` holds numbers copied on 2026-12-26 from the same radar repository, branch `A212`,
commit c4df049. The scenario is the reference scenario of `doc/a212/simulation.rst` (above). They are
results of a simulation. No A212 was measured above water.

| Key | Value | Where | What |
| --- | --- | --- | --- |
| `r0_rmse_m` | 0.001962 | `tools/a212sim/results/covariance_consistency.json`, case `ref`, `r0_rmse` | error of the range in a frame |
| `ux_rmse` | 0.0375 | same case, `ux_rmse` | error of the normal along the row |
| `sigma_ux` | 0.08797 | same case, `sigma_ux_med` | spread of the slopes that the radar sees |
| `wy_rmse_ms` | 0.05198 | same case, `wy_rmse` | error of the boresight speed at 12 m/s |
| `clearance_rmse_m` | 0.0034 | `doc/a212/simulation.rst`, "Reference scenario" | error of the vertical clearance in a frame (a check of the model, not a setting) |
| `slope_floor` | 0.020 | `doc/a212/processing.rst`, "Measurement message" | constant part of the slope error along the row |
| `slope_noise_across` | 0.0245 | same section | slope error across the row |
| `dwell_s` | 0.00925 | `doc/a212/simulation.rst`: 19 sweeps at 2.05 kHz | time of the measurement of a frame |
