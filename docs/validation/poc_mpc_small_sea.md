# Why the POC `mpc` has two times the error of `lqi` in the 0.5 m sea

2026-12-25. FS2 `4535edab`, not changed: the variants were made in a node outside the repository. HS `5cc811b4`. True states, head seas, 25 kt.

**Result: the cause is the design of `mpc`, not its model. A lower price on the speed of the servos and a weight on the vertical speed make the error smaller. The first value, a price of 1/100, is too low: at 21 kt the solver refused 15 plans in one sea (section 4). With a price of 1/9 the error is 19 % less in the two 0.5 m seas, 8.8 % less in the 1.0 m seas at 25 kt (mean of six seeds, +5.1 to -23.0 %), 19 % less at 21 kt and 14 % less at 29 kt (two seeds each). The push gets only a little better (713 mm in place of 746).**

All flights in HS are on the hydraulics (`vessels/poc/plant_hydraulic.py`). Only section 1 has first-order lags.

## 1. Both controllers on the model of the `mpc`

The force of the sea was taken from a logged `mpc` flight in HS (what the model lacks in each period) and put on the model as the boat. Then the prediction of `mpc` is right but for the waves to come. Height error, mm rms:

| Controller | `h05_1` | `h05_2` |
|---|---|---|
| `lqi` | 14.3 | 11.6 |
| `mpc` today | 31.7 | 23.8 |
| `servo_rate` 10 times larger (price 1/100) | 23.6 | 20.6 |
| the same, and a weight on the vertical speed as `lqi` (0.1 m/s) | 20.8 | 16.2 |
| the same, and the command not one period late | 15.3 | 12.0 |

So three differences of the design make almost all of the distance to `lqi`: the price on the speed of the servos (`lqi` has none), no weight on the vertical speed (`lqi` has one), and the command that is one period late. The target computer needs the late command. One change alone gives little: only the vertical speed 29.2, only not late 28.3 (`h05_1`).

## 2. In HS

Height error, mm rms. "Rate": `servo_rate` 10 times larger. "Rate and vertical speed": the same with `Term(flight.heave, 1 / 0.1**2)`.

| Case | `lqi` | `mpc` today | Rate | Rate and vertical speed | Change of the last |
|---|---|---|---|---|---|
| `h05_1` | 18.7 | 36.3 | 30.5 | 26.5 | -26.8 % |
| `h05_2` | 14.4 | 27.5 | - | 20.2 | -26.5 % |
| `h10_1` | 116.7 | 128.1 | - | 120.7 | -5.8 % |
| `h10_2` | 110.2 | 141.1 | 178.1 | 123.5 | -12.5 % |
| `h10_3` | 67.0 | 117.8 | - | 93.5 | -20.7 % |
| `h10_4` | 135.5 | 155.8 | - | 146.9 | -5.7 % |
| `h10_5` | 151.7 | 150.4 | - | 151.0 | +0.4 % |
| `h10_6` | 73.6 | 176.5 | 198.8 | 130.2 | -26.2 % |
| `push` | 151.6 | 212.0 | 211.8 | 209.8 | -1.0 % |

- **The two changes belong together.** The lower price alone is worse in 1.0 m (+26 and +13 %).
- Calm water: `speed` and `turn` are as good as today; the dip after the last event of `turn` is 50 mm in place of 66.
- The flaps and rakes work more: in `h05_1` the flap speed is 7.0 deg/s rms in place of 4.5 (`lqi` 7.2), the rake 3.4 in place of 1.7 (`lqi` 3.8). At the speed limit in `h10_2`: flap 3.6 % of the time (`lqi` 20.4 %), rake 0 % (`lqi` 51.3 %).
- No plan was refused, no command was missing, no flight was lost.
- `mpc` as it is was flown again on this HS (new hull wave drag) in `push`, `h10_2` and `h10_6`: the same within 0.1 mm rms.

## 3. A smaller step: price 1/9

"1/9": `servo_rate` 3 times larger. "1/100": 10 times larger, as in section 2. The two have the weight on the vertical speed. Height error, mm rms:

| Case | `lqi` | `mpc` today | 1/9 | 1/100 | 1/9 and wake delay | 1/100 and wake delay |
|---|---|---|---|---|---|---|
| `h05_1` | 18.7 | 36.3 | 29.4 | 26.5 | 29.7 | 26.9 |
| `h05_2` | 14.4 | 27.5 | 22.1 | 20.2 | - | - |
| `h10_1` | 116.7 | 128.1 | 117.5 | 120.7 | - | - |
| `h10_2` | 110.2 | 141.1 | 127.0 | 123.5 | 114.7 | 111.7 |
| `h10_3` | 67.0 | 117.8 | 102.8 | 93.5 | - | - |
| `h10_4` | 135.5 | 155.8 | 149.9 | 146.9 | - | - |
| `h10_5` | 151.7 | 150.4 | 158.1 | 151.0 | - | - |
| `h10_6` | 73.6 | 176.5 | 135.9 | 130.2 | 109.3 | 105.5 |
| `kt21_1` | 128.9 | 143.5 | 126.1 | 128.3 | 150.5 | - |
| `kt21_2` | 134.6 | 153.3 | 113.4 (1 refused) | 188.5 (15 refused) | 157.5 | 115.1 (9 refused) |
| `kt29_1` | 87.9 | 100.3 | 91.7 | 84.7 | - | - |
| `kt29_2` | 46.3 | 81.8 | 65.4 | 59.1 | - | - |
| `push`, highest | 0 | 746 | 713 | 709 | 472 | 474 |

- **Wake delay** (4 stages): it makes the push better (472 mm) and two of the 1.0 m seas at 25 kt, does nothing in 0.5 m, and is worse than 1/9 alone in the two seas at 21 kt. The cause of the last is not looked for.
- Calm water with 1/9: `speed` and `turn` as good as today.

## 4. The refused plans

In `kt21_2` with 1/100 the solver stopped 15 times at its limit of 200 QP iterations; the last accepted plan was flown then. The boat was up to 513 mm too low and the hulls touched the water (0.16 m). `mpc` today has no refused plan in its 16 flights, 1/9 has one in 15.

## 5. A weight on the servo step of `lqi`

`lqi` has no weight on the speed of the servos and does not know their limits. `LqiSpec.step` of pycontrol weighs the distance from the command to the angle now; the POC does not use it. Flown with 2 deg as a large step on the six servos ("2 deg"). Share of the time with the port rake at its speed limit (above 95 % of 5.7 deg/s):

| Seas | Height error, `lqi` today to 2 deg | Rake at the limit, today | 2 deg |
|---|---|---|---|
| 0.5 m (two) | +36 % | 30 % | 9 % |
| 1.0 m, 25 kt (six) | +8 % (-13 to +46) | 52 % | 44 % |
| 1.0 m, 21 kt (two) | +25 % (+15, +36) | 50 % | 41 % |
| 1.0 m, 29 kt (two) | +20 % (-25, +64) | 48 % | 29 % |

- The push: highest +296 mm in place of 0. The turn: up to 116 mm too low in place of 0.1 mm at its first event.
- With 1 deg the push goes to +651 mm and the turn to -140 mm.
- So the weight takes away actuator work in small seas. In 1.0 m the rakes stay near the limit for much of the time, and the height is worse.

## 6. Sensor noise

Added to the state in the node: the attitude, speed and gyro errors of `hs.Vn300Model` (datasheet; time constants of 10 s, no source), and white noise on the height at each tick: 3.4 mm (the 14.8 mm of one A121 frame, 380 Hz, over one period) or 14.8 mm (no filter). The filter and the sensors of the POC are not known. The angles of the servos have no noise.

Calm water, speed of the port flap and rake, deg/s rms, and height error, mm rms:

| Controller | 3.4 mm: flap / rake | 14.8 mm: flap / rake | Height error |
|---|---|---|---|
| `lqi` | 3.2 / 1.4 | 9.5 / 2.9 (flap at its limit 9 % of the time) | 7 to 8 |
| `lqi`, 2 deg | 1.4 / 0.6 | 4.2 / 1.2 | 7 to 8 |
| `mpc` today | 0.6 / 0.3 | 1.7 / 0.4 | 29 |
| `mpc`, 1/9 | 1.4 / 0.8 | 3.7 / 1.5 | 30 to 31 |
| `mpc`, 1/100 | 2.3 / 1.3 | 6.3 / 2.4 | 29 |

- **`mpc` has a height error of 29 mm in calm water with this noise, today also; `lqi` has 7.** The white noise of the height is not the cause (29.0 and 29.2 mm with the two levels). The cause is a slow error of the vertical speed and of the pitch angle (next table).
- In the seas with 3.4 mm: `h05_1` `lqi` 20.2, `mpc` today 45.1, 1/9 39.7, 1/100 36.4; `h10_2` 100.2, 154.7, 133.4, 141.7 mm rms.

One constant error at a time, calm water, the model of the `mpc` as the boat (not HS), height error after 40 s:

| Constant error | `mpc` today | `mpc`, 1/9 | `lqi` |
|---|---|---|---|
| Vertical speed 0.05 m/s | 28.2 mm | 29.3 mm | 0.0 |
| Pitch 0.1 deg (22 mm/s of climb at 25 kt) | -12.7 mm | -13.2 mm | 0.0 |
| Roll 0.1 deg, forward speed or side speed 0.05 m/s | 0.0 | 0.0 | 0.0 |

- With all the errors of the table before (3.4 mm) on this model: `mpc` today 31.2, 1/9 32.7, `lqi` 6.0 mm rms (two sequences of 60 s).
- `mpc` reads the error as a climb or a descent that is not there, and stays at the height where its plan balances it. Its estimate is only of forces, and it has no integral of the height error. `lqi` has one, which removes a constant error.
- Not tested: the vertical speed error alone as noise for `mpc` (the time limit of the job came first).

## 7. An estimate of the vertical speed error, and 21 kt with noise

FS2 `41fc5139` has the price 1/9 and the weight on the vertical speed. The estimate is only in a scratch file: a filter with the height and the vertical speed as inputs (two poles at 1/T) finds the error of the vertical speed and takes it off the state for `mpc`. Both inputs follow the real movement, also in waves.

On the model, all the errors of section 6, two sequences of 60 s, height noise of 3.4 or 14.8 mm: 33 mm with no estimate, 16.7 to 24 with T = 2 s, 7 to 10 with 0.5 s, 4 to 7 with 0.25 s. In HS with T = 0.5 s (a choice), height error, mm rms:

| Case | No noise | No noise, estimate | Noise | Noise, estimate | `lqi`, noise |
|---|---|---|---|---|---|
| Calm | - | - | 30.4 | 9.9 | 6.9 |
| 0.5 m, 25 kt (`h05_1`) | 29.4 | 29.4 | 39.7 | 29.1 | 20.2 |
| 1.0 m, 25 kt (`h10_2`) | 127.0 | 127.5 | 133.4 | 129.5 | 100.2 |
| 1.0 m, 21 kt (`kt21_1`) | 126.1 | - | 157.4 | 169.9 | - |
| 1.0 m, 21 kt (`kt21_2`) | 113.4 | - | 165.9 | 162.1 | - |

With no noise the push (713 mm), `turn` and `speed` do not change with the estimate.

**With noise at 21 kt in 1.0 m the new weights have refused plans, and no gain:**

| Case, noise | Weights before | Price 1/9 | Price 1/9, estimate |
|---|---|---|---|
| `kt21_1` | 159.6 mm, 0 refused | 157.4, 5 | 169.9, 5 |
| `kt21_2` | 132.4 mm, 0 refused | 165.9, 3 | 162.1, 0 |

The estimate is not the cause of the refused plans. The height in HS is over the calm surface: a sensor that measures the distance to the waves gives another input to the estimate, and that is not tested.

## 8. The cause of the refused plans (2026-12-26)

**The solver goes round in a circle; it is not short of iterations.** The inputs of each solve of `kt21_1` and `kt21_2` (price 1/9, noise) were recorded and solved again with one change at a time. The flights gave the same refusals at the same times (5 and 3).

| Change | Refused, `kt21_1` | Refused, `kt21_2` | Most iterations |
|---|---|---|---|
| None (DAQP, 200 iterations) | 5 | 3 | 200 |
| 2000 iterations | 5 | 3 | 2000 |
| Cold start | 5 | 3 | 200 |
| **No soft limit on the servo angles** | 0 | 0 | 110 |
| HPIPM (interior point) in place of DAQP | 0 | 0 | 69 |
| Price 1/100 | 8 or more | 8 or more | 200 |
| Price 1/100, no soft limit on the servo angles | 0 | 0 | 162 |

- Each servo angle has a soft limit (pycontrol `Servo.angle_limits`), and its command has a hard limit with the same values (`mpc_bounds`). The angle follows the command with a first-order lag, so it stays in the range if it starts there. The two sets of limits are almost copies, and DAQP (active set) finds no end when many speed limits are active.
- The soft angle limits do nothing: without them the plans use a slack of 0, and DAQP and HPIPM, with and without these limits, give the same commands (to 0.001). The time of the QP goes down (median 0.82 to 0.65 ms and 1.04 to 0.75 ms on the PC).
- FS2 and pycontrol were not changed for this test. FS2 has no such limits since `2c6e1f1c`.

**Flights without these limits: no refused plan in six, but the new weights are not better at 21 kt with noise.** Height error, mm rms, three sequences of the noise:

| Case | Weights before | Price 1/9, no soft angle limits |
|---|---|---|
| `kt21_1` | 159.6, 150.3, 151.8 | 169.5, 167.8, 151.0 |
| `kt21_2` | 132.4, 159.8, 174.3 | 169.2, 148.7, 161.3 |
| Mean | 154.7 | 161.3 (+4 %; each pair -7.5 to +27.8 %) |

The noise sequence alone moves one case by up to 42 mm, so +4 % is not a clear difference. The new weights move the flaps faster (11.3 to 12.4 deg/s rms in place of 9.3 to 9.9). In one flight with the new weights (`kt21_2`, first sequence) a foil came out of the water. So the refused plans were not the cause of the missing gain. The gain of 19 % at 21 kt (section 4) is for no noise.

## 9. Limits

- One flight for each case (section 8: three sequences of the noise). The values are a choice between two prices, not a search.
- Head seas only.
- The POC will have six radars (distance and Doppler speed) and a VN-300. The type of the radar is not known; positions: `poc_radar_layout.md`.

Files: `~/claude-scratch/2026-12-25/small-sea/` (`model.py`, `force.py`, `node_v.py`, `table.py`; sections 3 to 6: `node_n.py`, `table2.py`); `~/claude-scratch/2026-12-25/noise-cause/split.py` (one error at a time), `bias.py` and `est.py` (the estimate); section 7: `small-sea/table3.py`, `table4.py`; section 8: `~/claude-scratch/2026-12-26/refused/` (`rec.py`, `replay.py`, `cmp.py`, `flt.py`).
