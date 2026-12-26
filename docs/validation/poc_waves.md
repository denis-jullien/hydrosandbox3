# The POC flown from six radars and a VN-300, with the waves ahead of it

2026-12-26. FS2 strategy `mpc_waves` (branch `poc-waves`, `0bc4adb4`), pycontrol branch `wave-input` (`b33ab5d`), HS `vessels/poc/plant_sensors.py`. The method: FS2 `docs/architecture/poc_wave_estimator.md`.

**Result: from the simulated sensors, `mpc_waves` has 48 % less height error in 1.0 m seas (mean of three) and 59 % less in one 2.0 m sea than `mpc` with the true state. The vertical acceleration is about half in both. In 0.5 m seas the height error is 15 % larger, with half of the vertical acceleration. In calm water the sensors cost about 20 mm rms. The solver refused no plan in 13 flights.**

All flights: hydraulics, 25 kt if not given, 30 s or more, in lockstep. `mpc` gets the true height, attitude and velocity. `mpc_waves` gets only the samples of the sensors.

| Case | Sea | Height error, mm rms: `mpc`, true state | `mpc_waves`, sensors | Vertical acceleration, m/s² rms | Pitch, deg rms | Flap speed, deg/s rms |
|---|---|---|---|---|---|---|
| `h05_1` | 0.5 m, ahead | 29.4 | 29.9 | 0.80, 0.40 | 0.33, 0.15 | 6.1, 5.6 |
| `h05_2` | 0.5 m, ahead | 22.1 | 29.2 | 0.79, 0.36 | 0.27, 0.16 | 6.1, 5.8 |
| `h10_1` | 1.0 m, ahead | 117.5 | 60.6 | 1.48, 0.71 | 1.14, 0.39 | 10.1, 8.6 |
| `h10_2` | 1.0 m, ahead | 127.0 | 63.0 | 1.50, 0.70 | 1.28, 0.47 | 10.9, 9.7 |
| `h10_3` | 1.0 m, ahead | 102.8 | 57.5 | 1.25, 0.61 | 1.14, 0.37 | 9.6, 8.3 |
| `h20_1` | 2.0 m, ahead | 295.7 | 122.5 | 2.06, 1.10 | 2.51, 0.86 | 12.0, 11.4 |
| `kt21_1` | 1.0 m, 21 kt | 120.4 | 58.4 | 1.22, 0.77 | 1.27, 0.56 | 10.7, 9.7 |
| `kt29_1` | 1.0 m, 29 kt | 91.7 | 41.2 | 1.44, 0.76 | 0.87, 0.35 | 7.8, 8.3 |
| `turn_sea` | sea and a turn | 405.0 | 387.8 | 1.13, 0.61 | 1.01, 0.47 | 8.7, 7.6 |
| `beam_1` | 0.5 m, from the side | 28.3 | 37.6 | 0.31, 0.27 | 0.25, 0.20 | 2.5, 3.9 |
| `follow_1` | 0.5 m, from behind | 48.9 | 47.7 | 0.44, 0.29 | 0.67, 0.37 | 4.6, 4.2 |
| `short_1` | 0.1 m, waves of 3 m | 0.1 | 20.3 | 0.04, 0.06 | 0.00, 0.07 | 0.3, 2.2 |
| `start` | calm | - | 17.7 | -, 0.03 | -, 0.07 | -, 1.1 |

- In waves of 3 m the estimator finds that its forecast is poor (skill 0.02) and gives calm water. The 20 mm are the error of the height from the sensors, as in calm water.
- The turn is not better in height: that error is from the turn, not from the waves.
- A foil was out of the water in `h20_1` for 0.6 % of the time with `mpc` and never with `mpc_waves`; in `turn_sea` 0.0 % and 0.1 %.

## Sensors

The A121 model of HS gives 14.8 mm of noise in a frame and reads about 6 mm too far (its cone is wide). The mean of 19 frames, with the age of the reading in the filter, has an error of about 10 mm rms, the 6 mm included. In the 2.0 m sea 2 % of the readings are missing.

Two faults of the sensor topics were found and removed. The plant kept one sample of a fast topic, so half of the frames were lost (depth now 10). The controller node ran its tick before it read the samples that waited, so the VN-300 sample was up to 90 ms old (now 2.5 ms).

## A Doppler radar

With an ideal rate from each radar (0.05 m/s of noise; the sensors were made in the node, not by HS) the height error was 24, 23 and 27 % less than without it (`h05_1`, `h10_1`, `h10_2`). HS has no Doppler radar: what the rate of the real radar measures is not known, because its type is not known.

## Limits

- One flight for each case and one sequence of the noise. An earlier test moved one case by up to 42 mm with the noise only (`poc_mpc_small_sea.md`, section 8).
- **The places and the type of the radars are assumed.** The VN-300 is at the origin of the FS2 model.
- The sea is linear, with long crests from one direction.
- The time on the i.MX95 is not measured.

Later on 2026-12-26: the radar of the POC is the A212. HS has a model of it, with a Doppler speed. The flights with it are in `poc_a212.md`; `plant_sensors.py` now has A212 radars.

Files: `~/claude-scratch/2026-12-26/waves/fly/` (folders `T` and `M`: `mpc`; `P`: `mpc_waves`; `D`, `W`: with and without the Doppler rate; `tab.py`, `radar_err.py`).
