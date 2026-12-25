# The POC `mpc` with a slower estimate of the outside force, and with other weights

2026-12-25. Plan: `docs/superpowers/plans/2026-12-25-poc-mpc-estimate.md`. No controller was changed.

- **A slower estimate is better in 1.0 m seas:** 13 to 17 % less height error, without the one sea that a single wave group decides (17 to 22 % with it). 3 s, 10 s, and 1 s for the first 5 s and then 10 s can not be told apart there.
- **All three pass the rule of the plan.** By its letter "1 s, then 10 s" is proposed. **The recommendation is 3 s**, for a reason that the rule did not have: with a flap that is weaker than the model says, the two 10 s variants fly about 54 mm too high 10 s after a change of speed; 3 s gives 15 mm and today's 1 s 2 mm (section 4).
- **No weight solves the two open problems.** In the 0.5 m sea no weight gives more than 4 %. After the push the flaps turn back late with each of them.
- **One flight in one sea says little:** the same waves gave 107 or 122 mm with only the first 0.5 s of the flight different. This makes two statements of `poc_mpc_sea.md` weaker; they are corrected there.

## 1. Setup

- HS `eead932e`, and `e9e40701` for the seeds 3 to 6 and the flights after them (it only adds these cases); FS2 `dc42b84c`. Plant, hulls, FMU and lockstep as in `poc_mpc_sea.md`. The flights of today's `mpc` and of `lqi` that are in that record were not made again: its `lqi` flights are bit equal on the code of now, and the height error of its `mpc` flights agrees within 0.5 mm (4 flights each).
- The values were set in flight through the live knobs of the node: `disturbed_flight.py fly … --set tuning.observer.time_constant=10@0.5`. The node confirmed each set; a refused one stops the script. A weight must be on the grid of its knob (1/100 of the built value).
- The knob is set at 0.5 s, so "3 s" and "10 s" have 1 s before that. "1 s, then 10 s" changes at 5 s.
- 113 flights, one for each case, but `start` with today's values two times (bit equal). No refused plan, no missing command, no foil out of the water, no boat lost.
- New calm cases: `start` (60 s) and `speed` (25 to 27 kt at 20 s). Four more seeds of the 1.0 m sea at 25 kt. They were not in the plan.

## 2. The seas and the push

Height error, mm rms, in seas of 1.0 m:

| Estimate | `h10_1` | `h10_2` | `h10_3` | `h10_4` | `h10_5` | `h10_6` | `kt21_1` | `kt21_2` | `kt29_1` | `kt29_2` |
|---|---|---|---|---|---|---|---|---|---|---|
| `lqi` | 117 | 110 | 67 | 136 | 152 | 74 | 129 | 135 | 88 | 46 |
| 1 s (today) | 128 | 141 | 118 | 156 | 150 | 176 | 143 | 153 | 100 | 82 |
| 3 s | 122 | 125 | 101 | 131 | 134 | 103 | 120 | 115 | 89 | 76 |
| 10 s | 122 | 120 | 93 | 119 | 124 | 65 | 132 | 106 | 99 | 76 |
| 1 s, then 10 s | 103 | 121 | 94 | 125 | 126 | 133 | 125 | 106 | 94 | 77 |
| 1 s, then 10 s, height weight 1/4 | 106 | 117 | 99 | 124 | 117 | 119 | 114 | 106 | 98 | 84 |

Against today's 1 s. The 95 % range is that of the mean over the seas (t distribution of the logarithm of the ratios).

| Estimate | the six seas of the plan: mean, worst | all ten (95 % range) | without `h10_6` |
|---|---|---|---|
| `lqi` | -18.1 %, -8.9 % | -25 % (-39 to -8) | -20 % (-32 to -6) |
| 3 s | -12.7 %, -5.0 % | -17 % (-25 to -8) | -13 % (-18 to -9) |
| 10 s | -11.2 %, -1.4 % | -22 % (-36 to -4) | -15 % (-22 to -7) |
| 1 s, then 10 s | -15.0 %, -5.7 % | -18 % (-23 to -12) | -17 % (-23 to -10) |
| 1 s, then 10 s, height weight 1/4 | -14.2 %, +2.3 % | -18 % (-26 to -10) | -17 % (-24 to -9) |

- **`h10_6`** is decided by one wave group in the last 5 s: 364 mm with 1 s, 64 mm with 10 s, 256 mm with "1 s, then 10 s". So the table also has the mean without it.
- The three variants against each other: at most 6 % apart, and each range has zero in it.
- **`lqi`** is better than today's `mpc`. Against `mpc` with a slower estimate the difference is not proved.
- The largest height error is 0.75 m: today's `mpc` in `h10_6` at 32.7 s, and `lqi` in `kt21_2` at 11.2 s, while it changes its speed and before the measured span. With 3 s, 10 s and "1 s, then 10 s" the largest is 0.57 m.

Seas of 0.5 m and the push of 500 kN:

| Estimate | `h05_1` | `h05_2` | `push` | highest, m | back, s | height before the push, mm |
|---|---|---|---|---|---|---|
| `lqi` | 18.7 | 14.4 | 152 | -0.00 | 1.82 | -0.1 |
| 1 s (today) | 36.3 | 27.5 | 212 | +0.75 | 3.05 | -0.4 |
| 3 s | 34.8 | 26.3 | 200 | +0.64 | 3.10 | -3.2 |
| 10 s | 34.7 | 25.8 | 182 | +0.48 | 2.86 | -7.6 |
| 1 s, then 10 s | 33.5 | 26.4 | 183 | +0.50 | 2.86 | -6.1 |
| 1 s, then 10 s, height weight 1/4 | 32.7 | 26.6 | 173 | +0.28 | 2.95 | -10.8 |

## 3. Calm water, with a model that is nearly right

The largest 1 s mean of the height error, in mm, from 10 s after each event to the next event or the end. In `turn` this is only the last second of each part, because the parts are 10 s long.

| Estimate | start | after the new speed | after the descent to 0.6 m | in the turn | after the turn | lowest in the turn / after it |
|---|---|---|---|---|---|---|
| `lqi` | 0.0 | 0.1 | 0.0 | 0.1 | 0.0 | -8 / -9 |
| 1 s (today) | 0.2 | 0.4 | 0.2 | 2.1 | 0.1 | -32 / -66 |
| 3 s | 0.8 | 0.3 | 2.7 | 1.1 | 0.2 | -34 / -65 |
| 10 s | 2.2 | 0.8 | 7.2 | 3.9 | 2.4 | -39 / -66 |
| 1 s, then 10 s | 0.3 | 0.3 | 5.8 | 3.1 | 2.1 | -38 / -66 |
| 1 s, then 10 s, height weight 1/4 | 0.5 | 1.4 | 10.4 | 5.9 | 3.3 | -74 / -132 |

All are inside the limit of 10 mm but the last row. The boat is also inside 10 mm within 3.5 s after each event, but in the last row (up to 9 s).

## 4. Calm water, with a flap of 65 % of its lift

The rule has no case with a wrong model, and a slow estimate costs most there. So these flights were added. The section tables are those of `poc_mpc.md` section 6 (factor 0.65; the flap flies at 1.89 deg in place of 1.22). The same columns as above:

| Estimate | start: lowest, mm | start: outside 10 mm until, s | after the new speed, mm | after the descent, mm | in the turn, mm | after the turn, mm |
|---|---|---|---|---|---|---|
| 1 s (today) | -39 | 3.3 | 1.6 | 3.4 | 4.3 | 1.0 |
| 3 s | -45 | 6.6 | 15.4 | 8.1 | 0.6 | 2.0 |
| 10 s | -56 | 17.4 | 52.9 | 38.6 | 2.7 | 6.2 |
| 1 s, then 10 s | -39 | 3.3 | 54.1 | 24.0 | 1.1 | 6.3 |

- **"1 s, then 10 s" helps only at the start.** After a change of speed or height it is as slow as 10 s.
- 3 s is just outside the 10 mm after the change of speed. The lift that the real flap keeps is not measured; 65 % is the worst that was flown, and `poc_mpc.md` 6.1 estimates 80 to 85 %.

## 5. The weights

One weight at a time, at a quarter and at four times its value, with today's estimate of 1 s. "Command" is the weight of the six servo commands together. One flight each.

| Weight, times today's | `push` | highest, m | back, s | flap command at 15.75 s, deg | `h05_1` | rake command in `h05_1`, deg rms | `h10_2` | largest pitch, `push` / `h10_2`, deg |
|---|---|---|---|---|---|---|---|---|
| (`lqi`) | 152 | -0.00 | 1.82 | -7.6 | 18.7 | 1.16 | 110 | 5.2 / 4.6 |
| today | 212 | +0.75 | 3.05 | +11.8 | 36.3 | 0.39 | 141 | 5.9 / 2.0 |
| height 1/4 | 186 | +0.50 | 3.19 | +11.0 | 35.5 | 0.35 | 125 | 4.9 / 1.8 |
| height 4 | 193 | +0.63 | 2.80 | +11.7 | 35.1 | 0.44 | 176 | 6.4 / 3.9 |
| pitch 1/4 | 211 | +0.74 | 3.05 | +11.8 | 36.2 | 0.39 | 141 | 6.1 / 2.3 |
| pitch 4 | 207 | +0.71 | 3.04 | +11.7 | 36.4 | 0.40 | 140 | 5.5 / 2.2 |
| pitch rate 1/4 | 211 | +0.75 | 3.03 | +11.7 | 37.0 | 0.36 | 152 | 6.3 / 2.8 |
| pitch rate 4 | 201 | +0.65 | 3.10 | +11.8 | 35.4 | 0.45 | 131 | 4.9 / 1.9 |
| command 1/4 | 210 | +0.73 | 3.03 | +11.8 | 36.5 | 0.41 | 143 | 5.6 / 2.0 |
| command 4 | 208 | +0.72 | 3.10 | +11.7 | 35.5 | 0.37 | 135 | 6.3 / 2.5 |

- **In the 0.5 m sea** no weight gives more than 4 %.
- **After the push** the flap command at 15.75 s stays between +11.0 and +11.8 deg; `lqi` is at -7.6 deg then. The weights that were flown are not the cause.
- **The height weight at a quarter** is the only one that takes more than 10 % off both the push and `h10_2`. It was flown together with "1 s, then 10 s" (last row of the tables in sections 2 and 3) and is **not good**: nothing more in the seas, the dip after the turn is 132 mm in place of 66, and it is outside the 10 mm after the descent.
- What is left as a cause of the late flaps and of the 0.5 m sea: the steady-state target and the prediction. They were not tested.

## 6. The rule

| Point of the rule | 3 s | 10 s | 1 s, then 10 s | with height weight 1/4 |
|---|---|---|---|---|
| 1. 1.0 m: at least 10 % less as the mean of the six seas of the plan, none more than 2 % larger | yes | yes | yes | no (`kt29_2` +2.3 %) |
| 2. 0.5 m and push: not more than 2 % larger, push not higher | yes | yes | yes | yes |
| 3. Calm: inside 10 mm from 10 s after an event | yes | yes | yes | no (10.4 mm) |

## 7. Limits

- True states. A slow or a fast estimate can be better or worse with the noise and the errors of real sensors.
- Head seas only, up to 1.0 m, no ventilation. The weights were flown one time in three cases, so a gain below about 15 % in `h10_2` is not proved.
- The weaker flap was flown in calm water only.

## 8. Open points for Denis

1. **The estimate:** 3 s in place of 1 s (`OBSERVER_TIME_CONSTANT`, FS2 `poc/control.py`). It keeps most of the gain in the seas and is three times slower to correct a wrong model. Cost if wrong: one number to set back.
2. **The late flaps after a push and the 0.5 m sea:** the next suspects are the steady-state target and the prediction. A short look at the plan of `mpc` at 15.5 to 16 s of `push` comes before more flights.
3. **More seeds:** a comparison of controllers in waves needs six seeds or more, not two.

Files: `~/claude-scratch/2026-12-25/poc-mpc-estimate/` (`t*`, `lqi`, `w_*`, `t1_10_h`, `weak_*`, the queues `queue*.txt`, `rule.py`, `doc.py`, `weak.py`).
