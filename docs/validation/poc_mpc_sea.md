# The POC `mpc` in waves and with a push, beside `lqi`

2026-12-25. Plan: `docs/superpowers/plans/2026-12-24-poc-mpc-sea.md`.

- **The two controllers keep the boat in flight up to 1.0 m of significant wave height**, at 21, 25 and 29 kt. The largest height error is 0.53 m in the measured spans. It is 0.75 m for `lqi` in `kt21_2` while the speed changes (11 s, before the span), and also 0.75 m for `mpc` in one of the four more seeds of `poc_mpc_estimate.md`. No foil comes out of the water.
- **`mpc` holds the height less well than `lqi` in each of the 17 cases:** 1.1 to 2.2 times the error in the push and in the seas, and 15 against 3 mm in the calm turn.
- **After a push of 500 kN for 0.5 s** `mpc` is back within 50 mm after 3.05 s and goes 0.75 m above the setpoint. `lqi` is back after 1.82 s and does not go above it.
- **In 1.5 and 2.0 m** `mpc` is more than 1.0 m off in 4 of 4 flights, `lqi` in 2 of 4. In 6 of these 8 flights a foil comes out of the water, and these flights were made without the ventilation model (now `Solve.ventilation`, `"off"` by default): from that time the flight is outside the model. The errors of these flights are over the whole time, so they do not show that the real boat stays up.
- **The largest single cause found in the 1.0 m seas is the estimate of the outside force** (time constant 1 s): without it the error of `mpc` is 19 to 20 % smaller, with 10 s 17 to 18 %. **These are single flights:** in ten flights 10 s gives 22 % (range 4 to 36 %), and 15 % without one sea that a single wave group decides (`poc_mpc_estimate.md` section 2). In the 0.5 m sea it gives only 6 to 7 %; the cause there is not found (section 3).

## 1. Setup

- HS `5f5a32ef` (the later commits do not change a flight), FS2 `dc42b84c`, `vessels/poc/plant_hydraulic.py` with the FMU of the repository, two hulls. Lockstep, plant step 12.5 ms, controller period 0.05 s, true states (no sensors).
- Script: `ros/scripts/disturbed_flight.py`. The hull tables come from `hs hull vessels/poc/poc.py --kept <store>`.

```sh
FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store> \
  pixi run -e ros python ros/scripts/disturbed_flight.py fly --vessel poc --strategy mpc --folder <folder>
```

- `push`, `turn`, `turn_sea`, `sea1`, `sea2`: the cases of `hull.md` 7.4, at a flight height of 0.6 m. `h05_1` to `h20_2`: head seas at 1.0 m; the name has ten times the significant height, then the seed. `kt21` and `kt29`: a sea of 1.0 m at that speed.
- The seas are JONSWAP from ahead with a peak period of 5 times the square root of the height (3.53, 5.0, 6.12 and 7.07 s). All values are choices with no source.
- The height error is against calm water, not against the wave. It counts from the push or the turn, 6 s after a new height, 30 s for the speed cases, and else 5 s.
- "More than 1.0 m off" is the rule of the plan for a lost boat (also roll over 30 deg and pitch over 10 deg, which no flight reached). All flights ran to their end. 1.0 m up brings the front foil to calm water level at this flight height.
- Each flight was made two times. `lqi` is equal in the height error. `mpc` is not bit-equal, but the error differs by 0.04 mm or less.
- `lqi` against `hull.md` 7.4: `push` back after 1.82 s (1.81), hulls 236 mm deep (235); `sea1` 81.3 mm rms (80.6). **`sea2` differs by 6 %:** 81.1 mm rms (86.5) and hulls 32 mm deep (67) from 12 to 35 s. With the FMU of before the new rake gains it is 82.1 mm, so the FMU is not the cause. The cause is not proved; `hull.md` 7.4 found that one small touch of a hull changes the rest of this flight.

## 2. Results

"Hulls deepest" and "first foil out" are for the whole flight, the start included. A foil is out when HS gives the line `points_above_sea` or `foil_cuts_surface`. "Least distance to a limit" is for the surface nearest to an end of its travel: flap -9 to 15, rake -4 to 10, yaw +-35 deg.

### 2.1 Push, turn and sea at 0.6 m

| Case | Strategy | Height error, mm rms | Height from setpoint, m | Pitch, deg | Hulls deepest, mm | First foil out | More than 1.0 m off | Least distance to a limit, deg | Plans not accepted |
|---|---|---|---|---|---|---|---|---|---|
| `push` | `lqi` | 152 | -0.82 to -0.00 | -1.7 to 5.2 | 236 | no | no | 1.0 | 0 |
| `push` | `mpc` | 212 | -0.90 to +0.75 | -2.0 to 5.9 | 316 | no | no | 1.6 | 0 |
| `turn` | `lqi` | 3 | -0.01 to +0.01 | -0.9 to 0.2 | 0 | no | no | 0.8 | 0 |
| `turn` | `mpc` | 15 | -0.07 to +0.00 | -0.3 to 0.2 | 0 | no | no | 0.6 | 0 |
| `turn_sea` | `lqi` | 58 | -0.18 to +0.11 | -3.2 to 1.9 | 592 | no | no | 0.7 | 0 |
| `turn_sea` | `mpc` | 125 | -0.46 to +0.23 | -1.7 to 2.0 | 409 | no | no | 0.3 | 0 |
| `sea1` | `lqi` | 81 | -0.16 to +0.30 | -3.3 to 2.6 | 99 | no | no | 1.7 | 0 |
| `sea1` | `mpc` | 113 | -0.35 to +0.27 | -1.8 to 1.6 | 0 | no | no | 2.0 | 0 |
| `sea2` | `lqi` | 81 | -0.35 to +0.14 | -3.5 to 1.2 | 287 | no | no | 1.8 | 0 |
| `sea2` | `mpc` | 119 | -0.37 to +0.36 | -1.8 to 1.8 | 0 | no | no | 1.7 | 0 |

### 2.2 A growing sea at 1.0 m, 25 kt

| Case | Strategy | Height error, mm rms | Height from setpoint, m | Pitch, deg | Hulls deepest, mm | First foil out | More than 1.0 m off | Least distance to a limit, deg | Plans not accepted |
|---|---|---|---|---|---|---|---|---|---|
| `h05_1` | `lqi` | 19 | -0.05 to +0.06 | -0.8 to 1.0 | 0 | no | no | 2.7 | 0 |
| `h05_1` | `mpc` | 36 | -0.10 to +0.08 | -0.6 to 0.5 | 0 | no | no | 3.5 | 0 |
| `h05_2` | `lqi` | 14 | -0.04 to +0.04 | -1.0 to 0.9 | 0 | no | no | 2.8 | 0 |
| `h05_2` | `mpc` | 28 | -0.08 to +0.07 | -0.5 to 0.4 | 0 | no | no | 3.7 | 0 |
| `h10_1` | `lqi` | 117 | -0.24 to +0.42 | -3.2 to 3.1 | 0 | no | no | 2.0 | 0 |
| `h10_1` | `mpc` | 128 | -0.40 to +0.40 | -2.0 to 1.8 | 0 | no | no | 1.9 | 0 |
| `h10_2` | `lqi` | 110 | -0.43 to +0.21 | -4.6 to 1.7 | 0 | no | no | 2.3 | 0 |
| `h10_2` | `mpc` | 141 | -0.39 to +0.42 | -2.0 to 2.0 | 0 | no | no | 1.7 | 0 |
| `h15_1` | `lqi` | 214 | -0.44 to +0.87 | -7.6 to 4.9 | 186 | 14.9 s | no | 1.8 | 0 |
| `h15_1` | `mpc` | 286 | -0.66 to +1.21 | -6.4 to 4.5 | 0 | no | 16.1 s | 1.1 | 0 |
| `h15_2` | `lqi` | 297 | -0.88 to +1.05 | -8.8 to 4.4 | 886 | 26.8 s | 26.5 s | 1.3 | 0 |
| `h15_2` | `mpc` | 344 | -0.72 to +1.12 | -5.7 to 5.0 | 0 | 27.0 s | 13.7 s | 1.6 | 0 |
| `h20_1` | `lqi` | 240 | -0.89 to +0.74 | -6.7 to 5.0 | 89 | 37.5 s | no | 0.1 | 0 |
| `h20_1` | `mpc` | 501 | -1.84 to +1.34 | -5.9 to 7.6 | 518 | 7.6 s | 21.3 s | 0.0 | 24 |
| `h20_2` | `lqi` | 276 | -0.96 to +1.01 | -8.0 to 5.0 | 215 | 12.7 s | 14.2 s | 0.3 | 0 |
| `h20_2` | `mpc` | 496 | -1.46 to +1.43 | -6.5 to 6.5 | 684 | no | 16.9 s | 0.0 | 16 |

- **`mpc` in 1.5 m** goes past 1.0 m with no surface at an end of its travel, no refused plan and no foil out before. The surfaces move near the speed limits of the plan for much of the flight. The cause is not proved.
- **`mpc` in 2.0 m** has rakes (`h20_1`) or flaps (`h20_2`) at their limits, and 24 and 16 of 701 plans are not accepted; the last accepted plan flies then. In `h20_2` the boat is 1.0 m off first (16.9 s), and the first flap limit comes after that (17.4 s). In `h20_1` a foil is out at 7.6 s, so that flight is outside the model for most of its time. `h20_2` ends 1.44 m too low, so it is not shown that the boat comes back.
- **`lqi` in 1.5 and 2.0 m** has a foil out in each flight, from 12.7 to 37.5 s.
- The sea is at full height from the first step. In the 2.0 m seas a hull can touch in the first 2 s for that reason.

### 2.3 Speed, sea of 1.0 m

| Case | Strategy | Height error, mm rms | Height from setpoint, m | Pitch, deg | Hulls deepest, mm | First foil out | More than 1.0 m off | Least distance to a limit, deg | Plans not accepted |
|---|---|---|---|---|---|---|---|---|---|
| `kt21_1` | `lqi` | 129 | -0.40 to +0.37 | -4.6 to 2.8 | 0 | no | no | 0.1 | 0 |
| `kt21_1` | `mpc` | 143 | -0.49 to +0.36 | -2.3 to 2.4 | 0 | no | no | 1.6 | 0 |
| `kt21_2` | `lqi` | 135 | -0.22 to +0.52 | -3.2 to 4.3 | 209 | no | no | 0.4 | 0 |
| `kt21_2` | `mpc` | 153 | -0.53 to +0.32 | -2.3 to 3.1 | 0 | no | no | 2.1 | 0 |
| `kt29_1` | `lqi` | 88 | -0.15 to +0.47 | -4.3 to 1.8 | 0 | no | no | 1.9 | 0 |
| `kt29_1` | `mpc` | 100 | -0.26 to +0.33 | -1.5 to 1.7 | 0 | no | no | 1.6 | 0 |
| `kt29_2` | `lqi` | 46 | -0.14 to +0.14 | -3.0 to 2.1 | 0 | no | no | 1.4 | 0 |
| `kt29_2` | `mpc` | 82 | -0.24 to +0.28 | -1.1 to 1.3 | 0 | no | no | 1.6 | 0 |

`lqi` comes within 0.1 deg of a limit at 21 kt. `mpc` keeps 1.6 deg.

### 2.4 `servo_rate` 5 in place of 10

| Case | `servo_rate` 10, mm rms | 5, mm rms | Highest above setpoint, 10 and 5, m |
|---|---|---|---|
| `push` | 212 | 191 | +0.75, +0.56 |
| `turn_sea` | 125 | 141 | +0.23, +0.29 |
| `h10_1` | 128 | 131 | +0.40, +0.32 |
| `h15_1` | 286 | 239 | +1.21, +0.95 |

It is better in the push and in 1.5 m, worse in the turn in a sea, and the same in 1.0 m. It does not close the gap to `lqi`.

## 3. Why `mpc` is worse

One part of `mpc` was changed at a time, in a node outside the repository. The node printed the changed value at its start. Each flight was made one time. The sea columns are the height error in mm rms; `sea1` and `h10_1` are the same wave record at two flight heights. "-": not flown. No variant flew in 1.5 or 2.0 m, or at another speed.

| Variant of `mpc` | `push`: highest, m | `push`: back, s | `sea1` | `h10_1` | `h10_2` | `h05_1` | Calm height error, mm |
|---|---|---|---|---|---|---|---|
| (`lqi`) | -0.00 | 1.82 | 81 | 117 | 110 | 19 | -0.1 |
| as it is: estimate with 1 s | +0.75 | 3.05 | 113 | 128 | 141 | 36 | -0.4 |
| no estimate | +0.41 | 2.73 | 92 | 102 | 113 | 34 | -12.8 |
| estimate with 10 s | +0.49 | 2.86 | 94 | 107 | 116 | 34 | -8.1 |
| estimate with 3 s | +0.64 | 3.10 | 102 | 114 | 123 | 34 | -3.3 |
| estimate with 0.3 s | +0.58 | 3.43 | 136 | 153 | - | - | -0.0 |
| command not one period late | +0.65 | 2.90 | 101 | 118 | 130 | 33 | -0.3 |
| soft speed limits 10 times larger | +1.12 | 6.73 | 110 | 123 | 138 | 36 | -0.5 |
| the same, and no estimate | +0.65 | 2.89 | - | 102 | - | - | -12.8 |
| `servo_rate` 5 | +0.56 | 3.07 | - | 131 | - | - | -0.8 |
| `servo_rate` 20 | +0.75 | 3.04 | 114 | 132 | - | - | -0.1 |
| `servo_rate` 40 | +0.75 | 3.03 | 121 | 133 | - | - | -0.0 |

The calm height error is the mean from 12 to 15 s of `push`, before the push. A slow estimate is not settled then.

- **The estimate of the outside force.** The observer of `mpc` learns the missing force with a time constant of 1 s. In the three 1.0 m columns the error goes down in order with a slower estimate (1 s, 3 s, 10 s, none), and 0.3 s is worse than 1 s. This fits an estimate that comes too late for the waves. The order of 3 s and 10 s is not proved: in ten flights the two can not be told apart (`poc_mpc_estimate.md` section 2).
- **It cannot just be removed.** It takes out the steady error of the model: without it `mpc` flies 13 mm too low.
- **The push.** The estimate is a part of the overshoot: 0.75 m with it, 0.41 m without. There is no order here, 0.3 s is also better than 1 s. `mpc` turns the flaps back late with and without the estimate: at 15.75 s, 0.25 s after the push, it commands +11.8 and +12.3 deg, `lqi` -7.6 deg. The cause of that is not found.
- **The soft speed limits of the plan** (17.8, 5.7 and 22.1 deg/s) are not the cause: ten times larger they give 0 to 4 % in the seas, and the push gets much worse (1.12 m too high). They must stay.
- **The late command** (one period, 0.05 s): without it the error in the seas is 8 to 11 % smaller. The target computer needs it.
- **`servo_rate`** 20 and 40 do not make the error smaller.
- **In the 0.5 m sea** no variant gives more than 10 %, and `mpc` stays near two times the error of `lqi`. There `mpc` moves the rake less (0.33 against 1.11 deg rms). The cause is open. The weights other than `servo_rate` and the target were not tested here (four weights: `poc_mpc_estimate.md` section 5).

## 4. Limits

- No ventilation: after the first foil out the loads are outside the model, and the real boat can be worse (`walree1999` 4.3).
- Hull loads: lift error 18 % (median size), drag 53 % low (`hull.md` 7.2).
- Head seas only, two seeds, 30 s or 35 s of measured flight. True states.
- `mpc` does not know the waves. Nor does `lqi`.
- The solve times of these flights are not used: two flights ran at the same time.

## 5. Open points for Denis

1. **The estimate of `mpc`:** closed. Slower estimates were flown in `poc_mpc_estimate.md`; Denis keeps 1 s (2026-12-25).
2. **The overshoot after a push:** explained in `poc_mpc_push.md` (the memory of the estimate, and a model with no wake delay between the foils). **The error in small seas:** explained in `poc_mpc_small_sea.md` (the price on the servo speed, no weight on the vertical speed, the late command). Before this: None of the weights of height, pitch, pitch rate and command solves them (`poc_mpc_estimate.md` section 5).
3. **`servo_rate`:** keep 10. The gain of 5 is not in all cases (2.4).
4. **The seas that the POC must handle:** the seas here are choices. The real requirement decides if 1.0 m is enough.
5. **Above 1.0 m** a statement about the real boat needs flights with ventilation (`Solve.ventilation`; `ventilation.md` gives its limits).

Files: `~/claude-scratch/2026-12-24/poc-mpc-sea/` (`lqi`, `mpc`, `mpc_sr5`, `var_*`, the first run in `run1`, `doc_tables.py`, `order.py`, `phase.py`).
