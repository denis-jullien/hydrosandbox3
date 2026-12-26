# The POC flown from A212 radars

2026-12-26. The A212 is the radar of the POC (Denis, 2026-12-26). HS `hs.A212Model` and `vessels/poc/plant_sensors.py` (branch `poc-a212`), FS2 strategy `mpc_waves` (branch `poc-a212`), pycontrol branch `wave-input` (`b33ab5d`). The flights with A121 radars: `poc_waves.md`.

**Result: with six A212 the height error is 11 % less in 0.5 m seas (mean of two), 15 % less in 1.0 m seas (mean of three) and 23 % less in one 2.0 m sea than with six A121. The vertical acceleration is 11, 15 and 19 % less. At 29 kt the height is not better. Five radars are as good as six in seas from ahead (0 to 7 % more error) but not from behind (49 mm in place of 36 mm). The errors of the radar come from its simulator: no A212 was measured above water.**

## 1. The model

One message for each frame, 100 each second: the distance to the nearest water, the direction to it, and the speed along the boresight. The model makes them from the exact sea and adds the errors of a212sim (`fcs-radar-firmware`, branch `A212`, commit c4df049; numbers: `tests/data/sensors/SOURCE.md`). It does not make radar signals.

- Doppler speed: that of the water at the surface, on the boresight. Marie et al. 2020 (section 2.2) give the same for a radar that looks almost straight down: the part of the velocity of the surface facets in the line of sight, from quasi-specular facets. Their mean "wave Doppler" at 12 deg of incidence is not in the model.
- Check: in the reference sea of a212sim the model gives the per-frame clearance error of a212sim, 3.4 mm, within 20 %. That number is not a setting of the model.

What the filter gets (mean of 5 frames, against the exact sea, `h05_1` and `h10_1`):

| Error, rms | A212 |
|---|---|
| Height of the mount over the water | 3.8 and 4.6 mm |
| Rise of the water, one radar alone | 0.032 and 0.029 m/s |
| Rise of the water, common to all six (VN-300) | 0.019 m/s, and a mean of 0.02 m/s |

## 2. Flights

25 kt if not given, 30 s or more, in lockstep, with the hydraulics. Height error in mm rms; in brackets the vertical acceleration in m/s² rms.

| Case | Sea | Six A121 | Six A212 | Five A212 |
|---|---|---|---|---|
| `h05_1` | 0.5 m, ahead | 29.9 (0.40) | 26.2 (0.34) | 26.2 (0.33) |
| `h05_2` | 0.5 m, ahead | 29.2 (0.36) | 26.5 (0.34) | 27.4 (0.34) |
| `h10_1` | 1.0 m, ahead | 60.6 (0.71) | 49.7 (0.61) | 50.5 (0.60) |
| `h10_2` | 1.0 m, ahead | 63.0 (0.70) | 53.2 (0.57) | 55.7 (0.61) |
| `h10_3` | 1.0 m, ahead | 57.5 (0.61) | 51.8 (0.53) | 52.2 (0.55) |
| `h20_1` | 2.0 m, ahead | 122.5 (1.10) | 93.8 (0.89) | 100.1 (0.91) |
| `kt21_1` | 1.0 m, 21 kt | 58.4 (0.77) | 50.8 (0.66) | 51.7 (0.69) |
| `kt29_1` | 1.0 m, 29 kt | 41.2 (0.76) | 41.6 (0.61) | 41.8 (0.63) |
| `turn_sea` | 1.0 m and a turn | 387.8 (0.61) | 379.7 (0.54) | 374.1 (0.54) |
| `beam_1` | 0.5 m, from the side | 37.6 (0.27) | 36.7 (0.31) | 38.1 (0.30) |
| `follow_1` | 0.5 m, from behind | 47.7 (0.29) | 35.6 (0.30) | 49.3 (0.31) |
| `short_1` | 0.1 m, waves of 3 m | 20.3 (0.06) | 18.5 (0.06) | 17.8 (0.06) |
| `start` | calm | 17.7 (0.03) | 13.8 (0.03) | 13.3 (0.03) |

The solver refused no plan. Five radars: the bow pair, the middle pair, and one on the centre line 1 m from the transom.

- **The Doppler speed gives most of the gain.** Without it the six A212 give 31.8 mm in `h05_1` and 62.6 mm in `h10_1`: not better than the A121.
- **The flaps work more.** Flap speed, A121 to A212: 5.6 to 7.2 deg/s in `h05_1`, 8.6 to 9.2 in `h10_1`, 8.3 to 9.7 in `kt29_1`, 3.9 to 5.4 in `beam_1`.
- Water outside the range window (0.30 to 2.38 m): 4 % of the readings are missing in the 2.0 m sea. In `turn_sea` the starboard radars lose 14 to 20 %.

## 3. False echoes at two times the range

A212 frames with this echo: 13 % at random, the rate of the port A121 on the MiniPOC. a212sim finds none for the A212, because its range window never contains that echo. So this is a stress test, not a forecast.

| Case | No false echo | 13 % |
|---|---|---|
| `h05_1` | 26.2 | 34.6 |
| `h10_1` | 49.7 | 51.4 |
| `h20_1` | 93.8 | 97.4 |
| `follow_1` | 35.6 | 47.2 |

The controller leaves out a frame that is more than 0.25 m from the median of its period. When three or more of the five frames are false (about 2 % of the periods) the median is false too, and the filter gets that reading with a low weight. A rule that knows that the false echo is always the longer one would remove most of these. It is not made.

## 4. Limits

- One flight for each case and one noise sequence. An earlier test moved one case by up to 42 mm with the noise only (`poc_mpc_small_sea.md`, section 8), so a difference of some mm in one case shows nothing.
- The errors are white from frame to frame. Not in the model: slow errors, spray, foam, calm water like glass, water that comes off the foils.
- The filter uses the errors that were measured in the same simulation.
- The A212 also gives the slope of the water. The filter does not use it.
- The places of the radars and of the VN-300 are assumed. The time on the i.MX95 is not measured.

Files: `~/claude-scratch/2026-12-26/a212/` (`S`: six; `F`: five; `E`: false echoes; `A`, `R1` to `R3`: settings and no Doppler; `tab.py`, `radar_err.py`; `invalid_no_variant`: flights whose radar variant did not reach the plant, not used).
