# The checks of the POC actuator loop

Design: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-23-poc-actuator-loop.md`, Task 3. Date: 2026-12-23. This part is the bench:
the FMU alone, with no boat and no controller. "Today" is the FMU of `main` before this work. "New" is the
FMU of the sheets with the loop and the values below (SHA-256 starts with `8ba84a0f`).

## 1. The result

- A step of 0.5 deg takes 85 to 101 ms to 63 % for each surface, up and down, with no load and with the trim
  load. Today it takes 15 to 36 ms. The aim is 100 ms, the lag that `lqi` assumes.
- At rest, at least 2 deg (flap), 1 deg (rake) or 5 deg (yaw) inside the ends of the travel, no cycle was found: in 10 s at 116 points
  (angle and load), and in 80 s at the margin loads, with two kinds of start. Today has a cycle at most of the points of the rakes and the yaws.
- **Near the ends of the travel there are cycles**, also with no load and with the trim load, and with two full chambers. Yaw from -34 deg on: up to 36 kN.
  Rake from -3.6 deg on: up to 38 kN. For the yaw, today is worse; for the rake today has a cycle only from -3.95 deg on. Section 3.
- Each surface has a speed limit that the six can hold together: 17.8 deg/s (flap), 5.7 (rake), 22.1 (yaw).
- What is not good:
  - The flap at trim is near two limits: 86.0 ms (limit 85), and 4.9 ms between the directions (limit 5). The yaw has 85.2 ms.
  - A rake step of 2 deg takes 220 ms (today 106 to 118): `v_max` limits it.
  - At the margin loads the steps are less regular: up to 48 % overshoot of a rake step of 0.1 deg (section 3).
  - The `kpf` of the yaw has a small margin: with an empty chamber, a cycle starts at 1.33 times the value (hold of 80 s).
  - In the start `loaded`, a chamber of a cylinder can be empty for tens of seconds. When it fills, the flap gets one jolt (section 3).

**Correction.** The first version of this record said "no surface has a cycle". That was wrong for the values of that version
(flap `kv` 26, `kpf` 3e-12). Its `hold` had one angle for each surface. The review found a 246 Hz cycle of the flap at other angles with
8 to 9 kN m, up to 37 kN. The `hold` of now finds it at 6 of 56 points. It is there only with an empty chamber: with the start `unloaded` the same FMU has
no cycle. The flap has new gains, and they have no cycle at the points of `hold`, with the two starts.

**Second correction.** The second version said "no cycle at 116 points", with a yaw `kpf` of 5e-12 and a margin of 1.4. That was true for 10 s only. The review found that the yaw
at -30 deg with -6 kN m and an empty chamber has a cycle that starts late: below 5 N at first, 1.6 kN at 22 s, 5.6 kN at 38 s, 10.6 kN at 78 s, about 140 Hz. At -34 deg it had
23 kN at 20 s. The bench now has a hold of 80 s, and the yaw has `kpf` 3e-12.

These results are for this model, with its placeholder lines, masses and accumulator. They are not properties
of the boat. The bench does not show that `lqi` flies calmly; the flights do that.

## 2. The final values

| Parameter | Flap | Rake | Yaw | Reason |
|---|---|---|---|---|
| `t_ref`, s | 0.1 | 0.1 | 0.1 | Choice: the lag that `lqi` assumes |
| `kff` | 1 | 1 | 1 | Choice: the full speed of the shaped reference |
| `kv`, 1/s | 27 | 7 | 11 | Flap, rake: half of the lowest value with a cycle. Yaw: 1.5 times below it. Sections 5.1 and 5.5 |
| `kpf`, m/Pa | 1e-12 | 3e-12 | 3e-12 | The pair with the largest margins that meets the limits. Sections 5.2 and 5.5 |
| `v_max`, m/s at the rod | 0.0436 | 0.0983 | 0.0966 | Half of the speed alone. Section 4 |
| `w_load`, Hz | 20 | 20 | 20 | From the first tuning. Section 5.3 |
| `n_min` | 0.1 | 0.1 | 0.1 | Choice. 0.05 and 0.2 give no cycle either. Section 5.4 |

The margin of a gain is the first tested value with a cycle, over the value here. It holds for the angles of `hold` (not nearer to the ends) and for the start and the time in the table:

| Start, time of the hold | Flap `kv` | Flap `kpf` | Rake `kv` | Rake `kpf` | Yaw `kv` | Yaw `kpf` |
|---|---|---|---|---|---|---|
| `loaded`, 10 s | 2.0 (55) | 2.8 (2.75e-12) | 2.0 (14) | 2.0 (6e-12) | not measured with these gains | not measured with these gains |
| `unloaded`, 10 s | 2.6 (70) | 5 (5e-12) | 2.6 (18) | 2.7 (8e-12) | not measured with these gains | not measured with these gains |
| `loaded`, 80 s, margin loads | not measured | not measured | not measured | not measured | 1.5 (17) | **1.33** (4e-12) |
| `unloaded`, 80 s, margin loads | not measured | not measured | not measured | not measured | 1.6 (18) | above 1.33 |

For the flap and the rake, a margin with an empty chamber can be smaller in a longer hold, as it was for the yaw.

## 3. Today against new

Loads: trim is -6239, -4310 and -90 N m (flap, rake, yaw port). Margin is 9, 25 and 6 kN m, with each sign.

### Steps: time to 63 %, ms, up / down

| Surface, load | 0.1 deg, today | 0.1 deg, new | 0.5 deg, today | 0.5 deg, new | 2 deg, today | 2 deg, new |
|---|---|---|---|---|---|---|
| flap, zero | 14.9 / 14.4 | 75.5 / 74.2 | 18.0 / 17.2 | 88.3 / 87.8 | 32.3 / 30.8 | 97.6 / 97.4 |
| flap, trim | 18.7 / 10.6 | 77.2 / 66.0 | 24.6 / 15.1 | 91.0 / 86.0 | 42.8 / 26.5 | 98.8 / 96.8 |
| rake, zero | 17.5 / 22.1 | 81.2 / 85.5 | 32.2 / 35.6 | 100.5 / 101.2 | 106.3 / 118.0 | 220.8 / 221.1 |
| rake, trim | 19.5 / 21.8 | 83.3 / 82.9 | 34.2 / 33.6 | 101.1 / 100.6 | 113.5 / 110.0 | 221.2 / 220.6 |
| yaw, zero | 12.3 / 14.4 | 53.2 / 59.5 | 20.9 / 22.7 | 85.2 / 87.8 | 32.5 / 35.9 | 97.6 / 98.6 |
| yaw, trim | 12.5 / 13.9 | 53.3 / 59.2 | 21.2 / 22.4 | 85.3 / 87.7 | 32.7 / 35.6 | 97.7 / 98.5 |

The limit is 85 to 115 ms at 0.5 deg. `v_max` limits the rake at 2 deg: the step asks for 20 deg/s. It does
not limit the rake at 0.5 deg, which asks for 5.0 deg/s.

Difference between the two directions, new loop, ms:

| Surface, load | 0.1 deg (reported) | 0.5 deg (limit 5 ms) |
|---|---|---|
| flap, zero | 1.3 | 0.5 |
| flap, trim | 11.2 | 4.9 |
| rake, zero | 4.3 | 0.7 |
| rake, trim | 0.4 | 0.4 |
| yaw, zero | 6.4 | 2.6 |
| yaw, trim | 6.0 | 2.4 |

**Steps of 0.1 deg are reported and not judged.** Denis decided this on 2026-12-23, for the time and for the
difference. The flap at trim has 11.2 ms at 0.1 deg. Each `kv` from 25 to 70 gave 7.7 to 11.3 ms, and today's loop
gives 8.1 ms. Two causes are known:

- The null leakage of the valve is an underlap in the model. It makes the real gain higher near the middle of the
  valve, so small steps are faster than 100 ms.
- The loop has no integral term, so the flap rests 0.005 deg from its reference at the trim load. The bench measures from
  that angle to the reference: 0.105 deg one way and 0.095 deg the other way. The flap moves 0.100 deg in both.

An option for later, not done: a smaller load correction near the middle of the valve. It changes the approved design.

### Steps at the margin loads (no limit), new loop, up / down

| Surface, load, start | 0.1 deg | overshoot | 0.5 deg | overshoot | 2 deg | overshoot |
|---|---|---|---|---|---|---|
| flap, +9 kN m, loaded | 64 / 77 | 6 % / 0 % | 86 / 92 | 1 % / 0 % | 97 / 99 | 0 % / 0 % |
| flap, +9 kN m, unloaded | 64 / 77 | 6 % / 0 % | 86 / 91 | 1 % / 0 % | 97 / 99 | 0 % / 0 % |
| flap, -9 kN m, loaded | 76 / 60 | 0 % / 6 % | 93 / 85 | 0 % / 1 % | 100 / 97 | 0 % / 0 % |
| flap, -9 kN m, unloaded | 76 / 60 | 0 % / 6 % | 93 / 85 | 0 % / 1 % | 100 / 96 | 0 % / 0 % |
| rake, +25 kN m, loaded | 209 / 62 | 48 % / 5 % | 83 / 78 | 13 % / 0 % | 176 / 285 | 6 % / 0 % |
| rake, +25 kN m, unloaded | 75 / 98 | 9 % / 0 % | 100 / 115 | 11 % / 0 % | 178 / 313 | 5 % / 0 % |
| rake, -25 kN m, loaded | 93 / 77 | 0 % / 8 % | 107 / 99 | 0 % / 2 % | 227 / 219 | 0 % / 1 % |
| rake, -25 kN m, unloaded | 92 / 76 | 0 % / 8 % | 106 / 98 | 0 % / 2 % | 227 / 219 | 0 % / 1 % |
| yaw, +6 kN m, loaded | 47 / 78 | 14 % / 0 % | 80 / 96 | 2 % / 0 % | 96 / 108 | 6 % / 0 % |
| yaw, +6 kN m, unloaded | 46 / 77 | 14 % / 0 % | 79 / 95 | 2 % / 0 % | 95 / 107 | 6 % / 0 % |
| yaw, -6 kN m, loaded | 67 / 49 | 0 % / 13 % | 92 / 81 | 0 % / 2 % | 103 / 96 | 0 % / 1 % |
| yaw, -6 kN m, unloaded | 66 / 48 | 0 % / 13 % | 91 / 80 | 0 % / 2 % | 102 / 95 | 0 % / 1 % |

The time is in ms. The starts are explained below. With an empty chamber, the rake at +25 kN m has 48 % overshoot at 0.1 deg; with two full chambers, 9 %.
At 25 kN m the rake is near its stall load, so 2 deg takes up to 313 ms.

### Hold: is there a cycle at rest?

What it covers: one kind of surface at a time, both sides together, at 7 angles (flap) or 5 (rake, yaw) over the travel, and
the loads 0, trim, the largest of the flights (7, 7 and 0.65 kN m), 8 kN m for the flap, and the margin loads, each with the two signs. The
other surfaces are at the trim. The reference moves by 0.1 deg for 50 ms, and the last 5 s of 10 s are judged. A cycle is a ripple of
the rod force above 20 Hz that is more than 20 N, or that grows by more than 1.5 times in 2.5 s. The limits are 446 N for the flap (1 % of the trim force)
and today's value + 5 % for the rake and the yaw. The part below 20 Hz is the drift; it is reported.

**The two starts.** With the start `loaded` the load is there at the time 0, when the two chambers have the same pressure. A large load then moves the
rod so fast that one chamber becomes empty. The cavitation check of the Hopsan blocks then keeps that chamber at 0 bar with no flow, while the line beside it is at 50 to
100 bar. This lasts tens of seconds. It is an effect of the model and of the start, and not a normal state of the actuator. With the start `unloaded` the load comes on in 0.5 s,
and the two chambers stay full. The two are reported, because a fast motion in flight could also make a chamber empty; the flights did not test this.

| Surface, start | Points | With an empty chamber, today / new | With a cycle, today / new | Largest ripple, today | Largest ripple, new | Largest drift, new |
|---|---|---|---|---|---|---|
| flap, loaded | 56 | 17 / 6 | 20 / 0 | 40021 N at 246 Hz (-2 deg, -7 kN m) | 0.0 N | 5518 N |
| flap, unloaded | 56 | 0 / 0 | 6 / 0 | 23 N at 163 Hz (10 deg, -9 kN m) | 0.0 N | 0 N |
| rake, loaded | 30 | 4 / 4 | 19 / 0 | 43192 N at 45 Hz (0.43 deg, +25 kN m) | 0.3 N | 719 N |
| rake, unloaded | 30 | 0 / 0 | 18 / 0 | 19012 N at 76 Hz (3 deg, trim) | 0.0 N | 0 N |
| yaw, loaded | 30 | 3 / 3 | 29 / 0 | 47603 N at 129 Hz (-30 deg, -6 kN m) | 0.1 N | 413 N |
| yaw, unloaded | 30 | 0 / 0 | 28 / 0 | 3194 N at 311 Hz (0 deg, -0.65 kN m) | 0.0 N | 0 N |

- All the ripple limits are met at these points, with the two starts. For the values of the second version (yaw `kpf` 5e-12), the same points at an exchange of 0.1 ms gave the same: at most 0.3 N.
- A finer map of the flap (18 angles, 12 loads from 6 to 9 kN m, throwaway) gives no cycle with either start.
- The drift is there only with an empty chamber.
- With an empty chamber the angle drifts more than today at three points. The first limit of `hold` was the angle of today + 0.002 deg; it is not met there. It is
  a slow drift and not a cycle, and it is not there with the start `unloaded`:

| Surface, angle, load | Today, deg | New, deg |
|---|---|---|
| rake, 6 deg, +25 kN m, loaded | 0.0018 | 0.0061 |
| rake, 9 deg, +25 kN m, loaded | 0.0020 | 0.0068 |
| yaw, 30 deg, +6 kN m, loaded | 0.0057 | 0.0095 |

### Long hold: 80 s at the margin loads

The angles are those of `hold` and one more near each end: -8.5 and 14 deg (flap), -3.7 and 9.7 (rake), -34 and 34 (yaw). The ripple above 20 Hz is judged from 5 s to 80 s in
windows of 0.5 s. A ripple above 20 N for more than 2 s, or at the end of the run, is a cycle. A shorter one is a jolt: an empty chamber that fills.

| Surface, start | Points inside / near an end | With a cycle, today: inside / near an end | With a cycle, new: inside / near an end | With a jolt, new | Empty chamber at 10 s / at 80 s, new |
|---|---|---|---|---|---|
| flap, loaded | 14 / 4 | 11 / 3 | 0 / 0 | 8 | 8 / 0 |
| flap, unloaded | 14 / 4 | 4 / 2 | 0 / 0 | 0 | 0 / 0 |
| rake, loaded | 10 / 4 | 7 / 1 | 0 / 1 | 2 | 5 / 3 |
| rake, unloaded | 10 / 4 | 6 / 0 | 0 / 1 | 0 | 0 / 0 |
| yaw, loaded | 10 / 4 | 9 / 4 | 0 / 1 | 0 | 5 / 5 |
| yaw, unloaded | 10 / 4 | 8 / 4 | 0 / 0 | 0 | 0 / 0 |

The cycles of the new loop in this hold:

| Surface, angle, load, start | Largest ripple | From | At the end |
|---|---|---|---|
| rake, -3.7 deg, -25 kN m, loaded | 5.5 kN at 167 Hz | 5 s | 5.5 kN |
| rake, -3.7 deg, -25 kN m, unloaded | 5.6 kN at 167 Hz | 5 s | 5.5 kN |
| yaw, -34.0 deg, -6 kN m, loaded | 19.6 kN at 167 Hz | 18.5 s | 19.6 kN |

- With the start `loaded`, each of the empty chambers of the flap fills in the 80 s, with one jolt of 42 to 59 kN and up to 0.06 deg. No ripple stays after it. The yaw chambers are still empty at 80 s.
- The reviewer also tried fast motions with the second version of the gains, at 5 flap points, for 20 s: steps of 3 and 5 deg, a load in one step, a load of 1 Hz, and a load that changes its sign each 0.25 s. They
  emptied a chamber for a moment only, and no cycle stayed. The yaw at -30 deg had no cycle after such motions either.

### Near the retracted end of the rod

The start `unloaded`, 10 s, all the loads of `hold`. The number is the count of loads with a cycle, and the largest ripple:

| Surface, angle | Today | New |
|---|---|---|
| rake, -3.95 deg | 4 of 6, 20.6 kN at 183 Hz | 6 of 6, 37.6 kN at 183 Hz |
| rake, -3.8 deg | none | 5 of 6, 27.6 kN at 171 Hz |
| rake, -3.6 deg | none | 4 of 6, 10.3 kN at 160 Hz |
| rake, -3.4 deg | none | none |
| rake, -3.2 deg | none | none |
| rake, -3 deg | none | none |
| yaw, -34.8 deg | 6 of 6, 44.8 kN at 177 Hz | 5 of 6, 36.1 kN at 183 Hz |
| yaw, -34 deg | 6 of 6, 42.5 kN at 167 Hz | 4 of 6, 23.2 kN at 170 Hz |
| yaw, -33 deg | 6 of 6, 44.5 kN at 155 Hz | none |
| yaw, -32 deg | 5 of 6, 32.8 kN at 148 Hz | none |
| yaw, -31 deg | 5 of 6, 3.0 kN at 500 Hz | none |
| yaw, -30 deg | 5 of 6, 2.2 kN at 500 Hz | none |

- These cycles are there with two full chambers and at the trim load, so they are not an effect of the start. Their frequency is 158 to 183 Hz. The chamber on the full bore is small near this end.
- For the rake, a lower `kpf` removes them. This was only a trial, with nothing else tested: 2e-12 has a cycle from -3.8 deg on, 1e-12 and 0 have none. `w_load` 2 Hz changes nothing. `kv` 60 moves the start to
  -3.95 deg, as today. The gains of the rake were not changed.
- The `hold` limit of the rake (today + 5 %) is not met at -3.6 deg and below. `hold` has no point there; its lowest rake angle is -3 deg.
- The extended end: the yaw at 34 deg has no cycle in 10 s (the second version had one, up to 11.5 kN). The flap has none at -8.5, 14, 14.5 and 14.8 deg, and the rake none at 9.7 deg.

### What the holds do not cover

Two kinds away from the trim at the same time, different loads port and starboard, loads that change, a disturbance larger than
0.1 deg, a cycle that starts after 80 s, and one that starts after 10 s at loads below the margin.

### The other cases

| Case | Surface | Today | New | Limit |
|---|---|---|---|---|
| `load`, largest error, deg | flap | 0.1583 | 0.1588 | none |
| `load`, largest error, deg | rake | 0.0151 | 0.0191 | none |
| `load`, largest error, deg | yaw port | 0.0072 | 0.0050 | none |
| `load`, largest error, deg | yaw starboard | 0.0082 | 0.0104 | none |
| `load`, error after 1 s, deg | flap | 0.0027 | 0.0049 | 0.0077 |
| `load`, error after 1 s, deg | rake | 0.0004 | 0.0003 | 0.0054 |
| `load`, error after 1 s, deg | yaw port | 0.0003 | 0.0025 | 0.0053 |
| `load`, error after 1 s, deg | yaw starboard | 0.0002 | 0.0030 | 0.0052 |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | flap | no shaped reference | 10 % / 22 % | 25 % |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | rake | no shaped reference | 5 % / 5 % | 25 % |
| `ramp`, error to the shaped reference with `kff` 1 over that with 0, up / down | yaw | no shaped reference | 13 % / 11 % | 25 % |
| `flip`, rms ratio | flap | 0.995 | 0.171 | below 1 |
| `flip`, rms ratio | rake | 0.267 | 0.145 | below 1 |
| `flip`, rms ratio | yaw | 0.509 | 0.169 | below 1 |
| `flip`, lowest junction, bar | all | 66 | 219 | none |
| `all_six`, lowest junction, bar | all | 51 | 135 | none |

## 4. The speed limit of each surface

For the rate limit of the MPC, take the bold column.

| Surface | Alone, no limit, out / back, deg/s | **`v_max`, deg/s** | `v_max` at the rod, m/s | All six with the limit, lowest rate, deg/s | Part of `v_max` |
|---|---|---|---|---|---|
| flap | 35.7 / 62.8 | **17.8** | 0.0436 | 17.3 | 0.97 |
| rake | 11.5 / 12.9 | **5.7** | 0.0983 | 5.5 | 0.96 |
| yaw | 52.4 / 44.3 | **22.1** | 0.0966 | 21.9 | 0.99 |

- The rates are those between 20 and 60 % of the move. The loads are the largest of the flights: -6986, -6941 and
  633 N m. The moves are 10, 5 and 20 deg.
- `v_max` is a speed of the rod. The table gives it at 0 deg. At the angle `a` the surface is faster by `1 / cos a`: 6 % at
  20 deg of yaw.
- `v_max` is one common part `f` of the speed alone, in the slower direction. `f` is the largest of 0.9, 0.8 ... for which each
  surface holds 0.95 of its limit when the six move at the same time, out and back. It was found again with the new gains, and it did not change:

| f | flap | rake | yaw | lowest junction, bar |
|---|---|---|---|---|
| 0.9 | 0.22 | 0.84 | 0.89 | 52 |
| 0.8 | 0.64 | 0.91 | 0.92 | 25 |
| 0.7 | 0.83 | 0.92 | 0.97 | 67 |
| 0.6 | 0.94 | 0.94 | 0.98 | 82 |
| 0.5 | 0.97 | 0.96 | 0.99 | 135 |
| 0.4 | 0.99 | 0.98 | 1.00 | 198 |

  The numbers under flap, rake and yaw are the lowest rate as a part of `v_max`. The result is `f` = 0.5.
- At the margin loads the rakes do not hold `v_max` when the six move: 3.5 deg/s at 25 kN m (README of the hydraulics,
  "Margin cases").

## 5. The tuning

All the variants have `t_ref` 0.1 s and `kff` 1. The ripple is that of `hold`. The gains come from the start `loaded`, which has the lower margins.

### 5.1 `kv`

One kind is changed at a time; the others are at the trim with a flap of `kv` 26 to 30 and `kpf` 1e-12 to 2e-12, a rake of 7 to 11 and 3e-12, and a yaw of 11 and 5e-12. The hold is 10 s.

| Surface | `kpf`, 1e-12 m/Pa | `kv`, 1/s | Points above 20 N | Largest ripple | Where |
|---|---|---|---|---|---|
| flap | 1 | 52 | 0 of 56 | 0 N | no cycle |
| flap | 1 | 55 | 1 of 56 | 2717 N at 94 Hz | -7 deg, -9 kN m |
| flap | 1.5 | 57 | 0 of 56 | 0 N | no cycle |
| flap | 1.5 | 60 | 1 of 56 | 129 N at 95 Hz | -7 deg, -9 kN m |
| flap | 2 | 60 | 0 of 56 | 1 N | no cycle |
| flap | 2 | 65 | 2 of 56 | 2606 N at 345 Hz | 3 deg, -9 kN m |
| flap | 2.5 | 52 | 0 of 56 | 2 N | no cycle |
| flap | 2.5 | 55 | 2 of 56 | 28 N at 345 Hz | 3 deg, -9 kN m |
| rake | 3 | 13 | 0 of 30 | 1 N | no cycle |
| rake | 3 | 14 | 1 of 30 | 410 N at 52 Hz | 3 deg, +25 kN m |
| rake | 4 | 16 | 0 of 30 | 4 N | no cycle |
| rake | 4 | 17 | 1 of 30 | 1135 N at 52 Hz | 3 deg, +25 kN m |
| rake | 5 | 18 | 0 of 30 | 1 N | no cycle |
| rake | 5 | 20 | 1 of 30 | 1586 N at 52 Hz | 3 deg, +25 kN m |
| yaw | 5 | 23 | 0 of 30 | 1 N | no cycle |
| yaw | 5 | 24 | 1 of 30 | 278 N at 70 Hz | 0 deg, +6 kN m |

- `kv` is half of the lowest value with a cycle: 27 (flap, `kpf` 1e-12) and 7 (rake, `kpf` 3e-12). For the yaw see section 5.5.
- The first tuning looked at one angle and had no disturbance. It gave an onset of 52 for the flap at `kpf` 3e-12 and missed a cycle that grows slowly at 50; the review
  found it. It gave 22 for the rake; at 3 deg it is 14.

### 5.2 `kpf`

| Surface | `kpf`, 1e-12 m/Pa | `kv`, 1/s | Points above 20 N | Largest ripple | Where |
|---|---|---|---|---|---|
| flap | 2.5 | 27 | 0 of 56 | 0 N | no cycle |
| flap | 2.75 | 27 | 2 of 56 | 27897 N at 246 Hz | 3 deg, +9 kN m |
| flap | 3 | 30 | 7 of 56 | 37558 N at 246 Hz | -5 deg, -8 kN m |
| rake | 5 | 7 | 0 of 30 | 0 N | no cycle |
| rake | 6 | 7 | 1 of 30 | 2142 N at 143 Hz | 0.43 deg, +25 kN m |
| yaw | 6 | 11 | 0 of 30 | 2 N | no cycle |
| yaw | 7 | 11 | 1 of 30 | 172 N at 188 Hz | -30 deg, -6 kN m |
| yaw | 8 | 11 | 16 of 30 | 1182 N at 500 Hz | 0 deg, -0.65 kN m |

- Flap: the pairs with half of the onset as `kv`, at the trim load:

| `kpf`, 1e-12 m/Pa | `kv`, 1/s | `t63` at 0.5 deg, trim, ms | Difference, ms | Largest error of `load`, deg |
|---|---|---|---|---|
| 1 | 27 | 91.0 / 86.0 | 4.9 | 0.1588 |
| 1.5 | 30 | 91.5 / 86.9 | 4.6 | 0.1587 |
| 2 | 30 | 91.5 / 87.0 | 4.5 | 0.1587 |
| 2 | 32 | 91.9 / 87.6 | 4.2 | 0.1586 |

  All of them meet the limits. The margins of `kv` are about 2 for each, so the margin of `kpf` decides: 2.75 at 1e-12, 1.8 at 1.5e-12, 1.4 at 2e-12. The price is
  0.3 to 0.7 ms more between the directions.
- The `kpf` of the first tuning, 3e-12, is above the onset of the flap with an empty chamber.
- Rake: 3e-12 with `kv` 7 has a margin of 2.0 for the two gains. 5e-12 allows `kv` 10, but a cycle starts at 6e-12, a margin of 1.2.
- Yaw: section 5.5. The rows of the yaw here are of 10 s; in 80 s there is a cycle at 5e-12 and at 4e-12 already.

The same with the two starts:

| Surface | `kpf`, 1e-12 m/Pa | `kv`, 1/s | Largest ripple, loaded | Largest ripple, unloaded |
|---|---|---|---|---|
| flap | 1 | 60 | 5601 N at 94 Hz, 3 of 56 points | no cycle |
| flap | 1 | 70 | 9463 N at 94 Hz, 14 of 56 points | 9492 N at 94 Hz, 12 of 56 points |
| flap | 4 | 27 | 52035 N at 245 Hz, 7 of 56 points | no cycle |
| flap | 5 | 27 | 63531 N at 244 Hz, 56 of 56 points | 26928 N at 140 Hz, 56 of 56 points |
| rake | 3 | 14 | 410 N at 52 Hz, 1 of 30 points | no cycle |
| rake | 3 | 18 | 4262 N at 52 Hz, 1 of 30 points | 20 N at 76 Hz, 1 of 30 points |
| rake | 3 | 22 | 5681 N at 52 Hz, 2 of 30 points | 2224 N at 76 Hz, 3 of 30 points |
| rake | 7 | 7 | 3243 N at 143 Hz, 1 of 30 points | no cycle |
| rake | 8 | 7 | 4983 N at 140 Hz, 16 of 30 points | 1130 N at 500 Hz, 14 of 30 points |
| yaw | 5 | 24 | 278 N at 70 Hz, 1 of 30 points | 507 N at 70 Hz, 1 of 30 points |
| yaw | 7 | 11 | 171 N at 188 Hz, 1 of 30 points | no cycle |
| yaw | 8 | 11 | 1182 N at 500 Hz, 16 of 30 points | 1182 N at 500 Hz, 15 of 30 points |

### 5.3 `w_load`

Largest error of `load`, with the yaw `kpf` of the second version, 5e-12:

| `w_load`, Hz | flap, deg | rake, deg | yaw, deg |
|---|---|---|---|
| 2 | 0.1588 | 0.0193 | 0.0060 |
| 5 | 0.1588 | 0.0192 | 0.0060 |
| 10 | 0.1588 | 0.0191 | 0.0060 |
| 20 | 0.1588 | 0.0191 | 0.0060 |

No corner gives a cycle in `hold` (start `loaded`), and the corner now makes no difference for the flap. 20 Hz stays from the first tuning.

### 5.4 `n_min` and a low supply

- `n_min` 0.05, 0.1 and 0.2: no cycle, and the same step times at the trim load. At 25 kN m, 0.2 makes the rake slower in one direction (86 ms, not 78).
- These two checks have the yaw `kpf` of the second version, 5e-12, and holds of 10 s.
- Supply at 150 bar with the loop at 250 bar, start `loaded`: nothing grows. The steps are slower: flap at trim 143 and 95 ms at 0.5 deg. At the margin loads the pressure is too
  low to hold: at -9 kN m the flap is 1.06 deg from its reference after the 2 s of the start. Two points have a ripple while the surface creeps: the flap at 10 deg with +9 kN m
  (1.5 kN at 23 Hz) and the rake at 6 deg with +25 kN m (0.5 kN at 24 Hz).

### 5.5 The yaw, in the long hold

A pair is taken only if it has no cycle at the angles of `hold` in 80 s and with the two starts, if it meets the limits at 0.5 deg, and if `kv` is 1.5 times below the first `kv` with a cycle.

| `kpf`, 1e-12 m/Pa | `kv`, 1/s | t63 at 0.5 deg, zero load, up / down, ms | trim load | Cycle inside, 80 s | `kv` margin | `kpf` margin | Taken | -34 deg, `loaded` | -34 deg, `unloaded` |
|---|---|---|---|---|---|---|---|---|---|
| 3 | 10 | 84.5 / 87.5 | 84.6 / 87.4 | none | 1.70 | 1.33 | no: too fast | 20.7 kN | none |
| 3 | 11 | 85.2 / 87.8 | 85.3 / 87.7 | none | 1.55 | 1.33 | **yes** | 19.6 kN | none |
| 3 | 12 | 85.9 / 88.1 | 86.0 / 88.0 | none | 1.42 | 1.33 | no: `kv` margin | 19.7 kN | none |
| 3.5 | 10 | 85.0 / 87.6 | 85.2 / 87.5 | none | 1.90 | 1.14 | no: smaller margin | 23.6 kN | 6.0 kN |
| 3.5 | 11 | 85.6 / 87.9 | 85.7 / 87.8 | none | 1.73 | 1.14 | no: smaller margin | 23.4 kN | 5.8 kN |
| 3.5 | 12 | 86.2 / 88.2 | 86.3 / 88.1 | none | 1.58 | 1.14 | no: smaller margin | 23.2 kN | 5.6 kN |

- 3e-12 with `kv` 11 is the pair with the largest smaller margin. `kv` 10 is too fast at 0.5 deg, and `kv` 12 is only 1.4 times below 17.
- No pair is free of cycles at -34 deg, which is not an angle of `hold`. The last two columns show it. 3e-12 has the smallest ones.
- The first `kv` with a cycle at 3e-12: none at 16, one at 17 (3.6 kN at 63 Hz, 15 deg, +6 kN m, empty chamber, gone after 22 s), 18 with the two starts. At 3.5e-12: none at 17, one at 19.
- 4e-12 with `kv` 11: 5.2 kN at 139 Hz at -30 deg with -6 kN m, from 46 s on, with an empty chamber.

## 6. Extreme inputs

- **A load above the stall load:** flap at +30 and -30 kN m for 1 s. Each value stays finite, the flap moves about 1.3 deg, and 2 s after the
  load is back at trim it is within 0.005 deg of its reference.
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
  `t_ref`, with nothing added. The tests use it, and they fail on the FMU without the clip. Inside the travel the clip changed no value
  of the bench.

## 7. Limits of these checks

- One model with placeholder values. The gains need a step test on the real cylinders.
- The state with an empty chamber is that of the Hopsan blocks. How fast a real chamber fills is not known here.
- `hold` and the long hold test the points of section 3 only.
- The model has no noise and no resolution of the sensors.
- The search is on the listed variants. It does not show that these are the best values.
- The replay of `check_loop.py` holds the yaws, so their valve gain is checked against the equations in one direction only.
