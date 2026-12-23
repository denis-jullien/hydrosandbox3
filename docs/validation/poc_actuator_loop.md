# The checks of the POC actuator loop

Design: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-23-poc-actuator-loop.md`, Task 3. Date: 2026-12-23. This part is the bench:
the FMU alone, with no boat and no controller. "Today" is the FMU of `main` before this work. "New" is the
FMU of the sheets with the loop and the values below (SHA-256 starts with `e954dfca`).

## 1. The result

- A step of 0.5 deg takes 86 to 100 ms to 63 % for each surface, up and down, with no load and with the trim
  load. Today it takes 15 to 36 ms. The aim is 100 ms, the lag that `lqi` assumes.
- At rest with a constant load, no surface has a cycle. Today the rakes have one at 82 Hz and the yaws one at
  500 Hz.
- Each surface has a speed limit that the six can hold together: 17.8 deg/s (flap), 5.7 (rake), 22.1 (yaw).
- The cost: a load step moves the flap a little more (0.179 deg, today 0.158), and a rake step of 2 deg takes
  220 ms to 63 % (today 106 to 118).
- All the limits of section 3 are met. The flap at trim is near two of them: 86.0 ms (limit 85), and 4.9 ms between the
  directions (limit 5).
- The reference is clipped to the travel of the rod, so the rod comes back from an end stop with no wait (section 6).

These results are for this model, with its placeholder lines, masses and accumulator. They are not properties
of the boat. The bench does not show that `lqi` flies calmly; the flights do that.

## 2. The final values

| Parameter | Flap | Rake | Yaw | Reason |
|---|---|---|---|---|
| `t_ref`, s | 0.1 | 0.1 | 0.1 | Choice: the lag that `lqi` assumes |
| `kff` | 1 | 1 | 1 | Choice: the full speed of the shaped reference |
| `kv`, 1/s | 26 | 11 | 11 | Half of the lowest value with a cycle (52, 22), or less (yaw: 25). Section 5.1 |
| `kpf`, m/Pa | 3e-12 | 3e-12 | 5e-12 | No cycle, and the limits of section 3 are met. Section 5.2 |
| `v_max`, m/s at the rod | 0.0436 | 0.0983 | 0.0966 | Half of the speed alone. Section 4 |
| `w_load`, Hz | 20 | 20 | 20 | The smallest error at a load step. Section 5.3 |
| `n_min` | 0.1 | 0.1 | 0.1 | Choice. 0.05 and 0.2 give no cycle either. Section 5.4 |

## 3. Today against new

Loads: trim is -6239, -4310 and -90 N m (flap, rake, yaw port). Margin is 9, 25 and 6 kN m, with each sign.

### Steps: time to 63 %, ms, up / down

| Surface, load | 0.1 deg, today | 0.1 deg, new | 0.5 deg, today | 0.5 deg, new | 2 deg, today | 2 deg, new |
|---|---|---|---|---|---|---|
| flap, zero | 14.9 / 14.4 | 74.5 / 73.7 | 18.0 / 17.2 | 88.3 / 87.8 | 32.3 / 30.8 | 97.7 / 97.5 |
| flap, trim | 18.7 / 10.6 | 76.2 / 65.6 | 24.6 / 15.1 | 90.9 / 86.0 | 42.8 / 26.5 | 98.8 / 96.9 |
| rake, zero | 17.5 / 22.1 | 83.1 / 86.4 | 32.2 / 35.6 | 99.4 / 100.0 | 106.3 / 118.0 | 220.2 / 220.3 |
| rake, trim | 19.5 / 21.8 | 84.9 / 84.8 | 34.2 / 33.6 | 99.8 / 99.6 | 113.5 / 110.0 | 220.5 / 220.0 |
| yaw, zero | 12.3 / 14.4 | 54.6 / 59.7 | 20.9 / 22.7 | 86.4 / 88.1 | 32.5 / 35.9 | 98.5 / 99.2 |
| yaw, trim | 12.5 / 13.9 | 54.8 / 59.5 | 21.2 / 22.4 | 86.4 / 88.0 | 32.7 / 35.6 | 98.5 / 99.1 |

The limit is 85 to 115 ms at 0.5 deg. `v_max` limits the rake at 2 deg: the step asks for 20 deg/s. It does
not limit the rake at 0.5 deg, which asks for 5.0 deg/s.

Difference between the two directions, new loop, ms:

| Surface, load | 0.1 deg (reported) | 0.5 deg (limit 5 ms) |
|---|---|---|
| flap, zero | 0.8 | 0.5 |
| flap, trim | 10.6 | 4.9 |
| rake, zero | 3.4 | 0.6 |
| rake, trim | 0.1 | 0.2 |
| yaw, zero | 5.1 | 1.7 |
| yaw, trim | 4.7 | 1.5 |

**Steps of 0.1 deg are reported and not judged.** Denis decided this on 2026-12-23, for the time and for the
difference. The flap at trim has 10.6 ms at 0.1 deg. Each `kv` from 25 to 70 gave 7.7 to 10.6 ms, and today's loop
gives 8.1 ms. Two causes are known:

- The null leakage of the valve is an underlap in the model. It makes the real gain higher near the middle of the
  valve, so small steps are faster than 100 ms.
- The loop has no integral term, so the flap rests 0.005 deg from its reference at the trim load. The bench measures from
  that angle to the reference: 0.105 deg one way and 0.095 deg the other way. The flap moves 0.100 deg in both.
  As a part of 0.1 deg, the times are 67.3 and 72.3 ms.

An option for later, not done: a smaller load correction near the middle of the valve. It changes the approved design.

### Hold: peak to peak in the last 5 s of 10 s

| Surface, load | Today | New | New, 0.1 ms exchange |
|---|---|---|---|
| flap, 0 | 2 N, 0.0000 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| flap, trim | 12 N at 163 Hz, 0.0000 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| flap, margin + | 34349 N at 247 Hz, 0.0111 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| flap, margin - | 22 N at 82 Hz, 0.0000 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| rake, 0 | 10714 N at 82 Hz, 0.0218 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| rake, trim | 10843 N at 82 Hz, 0.0221 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| rake, margin + | 43599 N at 45 Hz, 0.0832 deg | 720 N, 0.0001 deg | 720 N, 0.0001 deg |
| rake, margin - | 6019 N at 82 Hz, 0.0116 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| yaw, 0 | 3170 N at 500 Hz, 0.0006 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| yaw, trim | 3178 N at 500 Hz, 0.0006 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| yaw, margin + | 1262 N at 500 Hz, 0.0002 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |
| yaw, margin - | 2435 N at 500 Hz, 0.0005 deg | 0 N, 0.0000 deg | 0 N, 0.0000 deg |

Limits: the angle of today + 0.002 deg; the force 446 N for the flap (1 % of the trim force), and the force of today
+ 5 % for the rake and the yaw. The 720 N of the rake is a slow drift and not a cycle.

The bench samples at 1 ms, which can hide a part of a cycle. At 0.1 ms the yaw of today has 4301 N at the trim load and
not 3178 N, at the same 500 Hz. The new loop has no cycle at 0.1 ms.

### The other cases

| Case | Surface | Today | New | Limit |
|---|---|---|---|---|
| `load`, largest error, deg | flap | 0.1583 | 0.1791 | none |
| `load`, largest error, deg | rake | 0.0151 | 0.0178 | none |
| `load`, largest error, deg | yaw | 0.0072 | 0.0060 | none |
| `load`, error after 1 s, deg | flap | 0.0027 | 0.0051 | 0.0077 |
| `load`, error after 1 s, deg | rake | 0.0004 | 0.0002 | 0.0054 |
| `load`, error after 1 s, deg | yaw | 0.0003 | 0.0025 | 0.0053 |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | flap | no shaped reference | 10 % / 21 % | 25 % |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | rake | no shaped reference | 5 % / 5 % | 25 % |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | yaw | no shaped reference | 13 % / 11 % | 25 % |
| `flip`, rms ratio | flap | 0.995 | 0.169 | below 1 |
| `flip`, rms ratio | rake | 0.267 | 0.148 | below 1 |
| `flip`, rms ratio | yaw | 0.509 | 0.167 | below 1 |
| `flip`, lowest junction, bar | all | 66 | 218 | none |
| `all_six`, lowest junction, bar | all | 51 | 129 | none |

## 4. The speed limit of each surface

For the rate limit of the MPC, take the bold column.

| Surface | Alone, no limit, out / back, deg/s | **`v_max`, deg/s** | `v_max` at the rod, m/s | All six with the limit, lowest rate, deg/s | Part of `v_max` |
|---|---|---|---|---|---|
| flap | 35.7 / 62.5 | **17.8** | 0.0436 | 17.2 | 0.97 |
| rake | 11.5 / 12.9 | **5.7** | 0.0983 | 5.6 | 0.98 |
| yaw | 52.4 / 44.3 | **22.1** | 0.0966 | 22.0 | 0.99 |

- The rates are those between 20 and 60 % of the move. The loads are the largest of the flights: -6986, -6941 and
  633 N m. The moves are 10, 5 and 20 deg.
- `v_max` is a speed of the rod. The table gives it at 0 deg. At the angle `a` the surface is faster by `1 / cos a`: 6 % at
  20 deg of yaw.
- `v_max` is one common part `f` of the speed alone, in the slower direction. `f` is the largest of 0.9, 0.8 ... for which each
  surface holds 0.95 of its limit when the six move at the same time, out and back:

| f | flap | rake | yaw | lowest junction, bar |
|---|---|---|---|---|
| 0.9 | 0.20 | 0.84 | 0.89 | 52 |
| 0.8 | 0.63 | 0.94 | 0.90 | 22 |
| 0.7 | 0.81 | 0.95 | 0.97 | 58 |
| 0.6 | 0.93 | 0.96 | 0.98 | 77 |
| 0.5 | 0.97 | 0.98 | 0.99 | 129 |
| 0.4 | 0.99 | 0.99 | 1.00 | 197 |
| 0.3 | 1.00 | 1.00 | 1.01 | 215 |

  The numbers under flap, rake and yaw are the lowest rate as a part of `v_max`. The result is `f` = 0.5.
- At the margin loads the rakes do not hold `v_max` when the six move: 3.5 deg/s at 25 kN m (README of the hydraulics,
  "Margin cases").

## 5. The tuning

All the variants have `t_ref` 0.1 s and `kff` 1. The force is that of the oil on the rod, `pA A1 - pB A2`, peak to peak in `hold`.

### 5.1 `kv`

One kind is changed at a time; the others have `kv` 25 or 26 (flap), 12 (rake) and 10 to 12 (yaw).

| Kind changed | `kpf`, m/Pa | `kv`, 1/s | Largest force ripple over the four loads | Frequency |
|---|---|---|---|---|
| flap | 3e-12 | 50 | 14 N, load margin - | 345 Hz |
| flap | 3e-12 | 52 | 3364 N, load margin - | 345 Hz |
| flap | 3e-12 | 55 | 4453 N, load margin - | 345 Hz |
| rake | 3e-12 | 20 | 876 N, load margin + | no cycle |
| rake | 3e-12 | 22 | 2927 N, load margin + | 47 Hz |
| rake | 3e-12 | 25 | 4451 N, load margin + | 47 Hz |
| yaw | 3e-12 | 16 | 0 N, load margin + | no cycle |
| yaw | 3e-12 | 18 | 1429 N, load margin + | 70 Hz |
| yaw | 3e-12 | 20 | 1894 N, load margin + | 70 Hz |
| yaw | 5e-12 | 22 | 0 N, load margin + | no cycle |
| yaw | 5e-12 | 25 | 1216 N, load margin + | 70 Hz |
| yaw | 5e-12 | 30 | 1870 N, load margin + | 70 Hz |

`kv` is half of the lowest value with a cycle: 26 and 11. For the yaw, 11 is a choice below half of 25. The onset of the
flap and of the rake is the same with `w_load` 20 Hz.

The loads of `hold` find the cycle of the flap at -9 kN m first. A cause that fits: the load correction makes the valve gain
higher in the direction against the load.

### 5.2 `kpf`

Largest force ripple over the four loads, with `kv` in brackets:

| `kpf`, m/Pa | file | flap (`kv`) | rake (`kv`) | yaw (`kv`) |
|---|---|---|---|---|
| 1e-12 | `kpf1_kv10` | 6 N (10) | 7379 N (10) | 2 N (10) |
| 1e-12 | `kpf1_kv20` | 64 N (20) | 20584 N (20) | 3921 N (20) |
| 3e-12 | `kpf3_kv15` | 0 N (15) | 719 N (15) | 0 N (15) |
| 3e-12 | `A` | 0 N (26) | 720 N (11) | 0 N (9) |
| 5e-12 | `k5_15` | other `kpf` | 719 N (15) | 0 N (15) |
| 5e-12 | `k5_20` | other `kpf` | 719 N (20) | 0 N (20) |
| 6e-12 | `y6` | other `kpf` | 909 N (15) | 0 N (14) |
| 7e-12 | `y7` | other `kpf` | 3585 N (15) | 18 N (14) |
| 8e-12 | `y8` | other `kpf` | 4991 N (15) | 1176 N (14) |
| 10e-12 | `kpf10_kv10` | 198690 N (10) | 18914 N (10) | 3373 N (10) |
| 10e-12 | `kpf10_kv20` | 199391 N (20) | 11787 N (20) | 3370 N (20) |

- In each variant several kinds change at the same time, and a cycle of one goes into the others through the supply. So a small
  ripple beside a large one is not a cycle of that surface.
- Yaw: 3e-12 needs `kv` 9 (half of 18), and then the step of 0.5 deg takes 83.9 ms, below the limit. 10e-12 with `kv` 20
  meets the limits, but keeps the 500 Hz cycle of today. 5e-12 has no cycle.
- **The margin of the yaw is small.** There is no cycle at 6e-12, a trace of 18 N at 7e-12 (the flap had a cycle in that variant)
  and 1.2 kN at 500 Hz at 8e-12. So the gain can grow by 1.4 to 1.6 times, less than the factor of 2 of `kv`.

### 5.3 `w_load`

With `kv` 26, 12, 11 and `kpf` 3e-12, 5e-12, 5e-12:

| `w_load`, Hz | largest error of `load`, flap, deg | rake, deg | yaw, deg |
|---|---|---|---|
| 2 | 0.1828 | 0.0213 | 0.0060 |
| 5 | 0.1822 | 0.0212 | 0.0060 |
| 10 | 0.1811 | 0.0211 | 0.0060 |
| 20 | 0.1791 | 0.0210 | 0.0060 |

No corner gives a cycle in `hold`. The differences are small.

### 5.4 `n_min` and a low supply

- `n_min` 0.05, 0.1 and 0.2: no cycle, and the same step times at the trim load. At 25 kN m, 0.2 makes the rake a little slower.
- Supply at 150 bar with the loop at 250 bar: nothing grows, and the force ripple of `hold` is 2.5 N or less. The steps are slower: flap
  at trim 145 and 95 ms at 0.5 deg. At the margin loads the pressure is too low to hold: at -9 kN m the flap is 1.04 deg from its
  reference after the 2 s of the start.

## 6. Extreme inputs

- **A load above the stall load:** flap at +30 and -30 kN m for 1 s. Each value stays finite, the flap moves about 1.3 deg, and 2 s after the
  load is back at trim it is within 0.006 deg of its reference.
- **A reference that changes side each 50 ms:** the case `flip` above. The motion is 0.15 to 0.17 of the reference.
- **A reference outside the travel: the clip.** The reference is clipped to the travel, 0 to `stroke`, before the shaped reference.
  This is an addition of 2026-12-23 to the design. Reason: without it, the shaped reference goes on past the end stop, and the rod
  waits until it is back. The reference was outside the travel for 4 s, then went to 0 deg:

  | Surface, reference | Stop, deg | Wait before it moves, no clip / clip, s | Time to 0.1 deg from 0, no clip / clip, s | Accepted, s |
  |---|---|---|---|---|
  | yaw, 60 deg | 35 | 0.78 / 0.02 | 2.41 / 1.65 | 1.70 |
  | yaw, -60 deg | -35 | 0.77 / 0.02 | 2.40 / 1.65 | 1.69 |
  | flap, 40 deg | 15 | 1.26 / 0.03 | 2.22 / 0.99 | 1.02 |
  | rake, 20 deg | 10 | 1.75 / 0.09 | 3.47 / 1.81 | 1.82 |

  "Wait" is the time to the first 0.5 deg. "Accepted" is the time of the shaped reference alone: the travel at `v_max`, then the lag
  `t_ref`, with nothing added. The tests use it, and they fail on the FMU without the clip. Inside the travel the clip changes nothing: the full bench
  gives the same values in all its 132 rows, and `hold` at 0.1 ms too.

## 7. Limits of these checks

- One model with placeholder values. The gains need a step test on the real cylinders.
- The model has no noise and no resolution of the sensors.
- The search is on the listed variants. It does not show that these are the best values.
- The replay of `check_loop.py` holds the yaws, so their valve gain is checked against the equations in one direction only.
