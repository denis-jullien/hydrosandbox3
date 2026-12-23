# The checks of the POC actuator loop

Design: `docs/superpowers/specs/2026-12-23-poc-actuator-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-23-poc-actuator-loop.md`, Tasks 3 and 4. Date: 2026-12-23. Sections 1 to 7 are the bench:
the FMU alone, with no boat and no controller. Section 8 is the flights. Section 9 has the corrections of earlier versions. "Today" is the FMU of `main` before this work. "New" is the
FMU of the sheets with the loop and the values below (SHA-256 starts with `8ba84a0f`).

## Summary

All is for this model, with its placeholder values, and not for the boat.

**In flight (section 8).** With the new loop the 10 Hz oscillation of the commands of `lqi` stops, in each flight flown. `lqi` is not changed.

- Flights: straight, a height step, a speed step, turns of 2 and 6 deg/s. Calm water, 25 kt.
- Straight flight, rms change of a command in one period: 0.000033 deg or less (today up to 1.37, limit 0.05). Junction pressure 249.6 bar (today 108), pump flow 2.98 l/min (today 25.6).
- Turn of 6 deg/s: the boat holds, with a roll overshoot of 1.09 deg (lags 0.71). With today's loop it falls to the water.

**On the bench (sections 1 to 6).** A step of 0.5 deg takes 85 to 101 ms to 63 % (today 15 to 36; aim 100). At the points of `hold`, which are not near the ends of the travel, no cycle was found.

**Limits.**

- **The one point where the new loop has a worse cycle than `main`:** at rest near the retracted end, the rake has a cycle from -3.6 deg on, up to 38 kN. On `main` it starts at -3.95 deg, with 21 kN (section 3). The flights did not go there (lowest -2.69 deg), but `lqi` commands -4 deg for a short time in the
  turn of 6 deg/s (section 8.11). Denis decided on 2026-12-23 to tune the rake again with the MPC work.
- The yaw has cycles from -33.5 deg on and at 34.9 deg; on `main` they are worse (section 3).
- `v_max` is 17.8 (flap), 5.7 (rake) and 22.1 deg/s (yaw), and `lqi` does not know it (sections 4 and 8.4).
- The flap and the yaw are at the edge of the limits for the step time (section 1). The `kpf` margin of the yaw is 1.33 (section 2).

**Open points.**

- After the start the 10 Hz part decays with 2.8 s only. The cause is not known, and the margin of the lateral mode was not measured (section 8.3).
- Real time was flown for a boat at trim only (section 8.8). The turns were flown in one direction and in lockstep (section 8.11).
- Not tested: sensor noise, a sea, a fault, a large fall of the supply in flight (section 8.9).
- Not tested: a bad pressure sensor, and the whole loop at 1 kHz (`vessels/poc/hydraulics/README.md`, "For the M7").
- The gains need a step test on the real cylinders (section 7).

## 1. The result of the bench

- A step of 0.5 deg takes 85 to 101 ms to 63 % for each surface, up and down, with no load and with the trim
  load. Today it takes 15 to 36 ms. The aim is 100 ms, the lag that `lqi` assumes.
- At rest, at least 2 deg (flap), 1 deg (rake) or 5 deg (yaw) inside the ends of the travel, no cycle was found: in 10 s at 116 points
  (angle and load), and in 80 s at the margin loads, with two kinds of start. Today has a cycle at most of the points of the rakes and the yaws.
- **Near the ends of the travel there are cycles**, also with no load and with the trim load, and with two full chambers. Near the retracted end: yaw from -33.5 deg on, up to 36 kN;
  rake from -3.6 deg on, up to 38 kN. Near the extended end: yaw at 34.9 deg, 11.2 kN; rake at 9.95 deg, up to 0.6 kN, which dies out. For the yaw, today is worse; for the rake today has a cycle only from -3.95 deg on. Section 3.
- Each surface has a speed limit that the six can hold together: 17.8 deg/s (flap), 5.7 (rake), 22.1 (yaw).
- What is not good:
  - The flap at trim is near two limits: 86.0 ms (limit 85), and 4.9 ms between the directions (limit 5). The yaw has 85.2 ms.
  - A rake step of 2 deg takes 220 ms (today 106 to 118): `v_max` limits it.
  - At the margin loads the steps are less regular: up to 48 % overshoot of a rake step of 0.1 deg (section 3).
  - The `kpf` of the yaw has a small margin: with an empty chamber, a cycle starts at 1.33 times the value (hold of 80 s).
  - In the start `loaded`, a chamber of a cylinder can be empty for tens of seconds. When it fills, the flap gets one jolt (section 3).

These results are for this model, with its placeholder lines, masses and accumulator. They are not properties
of the boat. The bench does not show that `lqi` flies calmly; the flights do that (section 8: it does).

## 2. The final values

| Parameter | Flap | Rake | Yaw | Reason |
|---|---|---|---|---|
| `t_ref`, s | 0.1 | 0.1 | 0.1 | Choice: the lag that `lqi` assumes |
| `kff` | 1 | 1 | 1 | Choice: the full speed of the shaped reference |
| `kv`, 1/s | 27 | 7 | 11 | Flap, rake: half of the lowest value with a cycle. Yaw: 1.5 times below it. The factors 2 and 1.5 are choices. Sections 5.1 and 5.5 |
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
and today's value + 5 % for the rake and the yaw. The 20 N, the 1.5 times, the 1 % and the 5 % are choices. The part below 20 Hz is the drift; it is reported.

**The two starts.** With the start `loaded` the load is there at the time 0, when the two chambers have the same pressure. A large load then moves the
rod so fast that one chamber becomes empty. The cavitation check of the Hopsan blocks then keeps that chamber at 0 bar with no flow, while the line beside it is at 50 to
100 bar. This lasts tens of seconds. It is an effect of the model and of the start, and not a normal state of the actuator. With the start `unloaded` the load comes on in 0.5 s,
and the two chambers stay full. The two are reported, because a fast motion in flight could also make a chamber empty. In the flights of section 8 no chamber stays empty,
but in the turn of 6 deg/s the valve port A of each flap is at 0 bar for 2 to 3 ms (section 8.11).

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

### Near the ends of the rod

The retracted end is -4 deg for the rake, -35 deg for the yaw and +15 deg for the flap. The table is for the retracted end of the rake and the yaw.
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
| yaw, -33.5 deg | 6 of 6, 46.8 kN at 159 Hz | 4 of 6, 13.7 kN at 164 Hz |
| yaw, -33 deg | 6 of 6, 44.5 kN at 155 Hz | none |
| yaw, -32 deg | 5 of 6, 32.8 kN at 148 Hz | none |
| yaw, -31 deg | 5 of 6, 3.0 kN at 500 Hz | none |
| yaw, -30 deg | 5 of 6, 2.2 kN at 500 Hz | none |

- These cycles are there with two full chambers and at the trim load, so they are not an effect of the start. Their frequency is 158 to 183 Hz. The chamber on the full bore is small near this end.
- For the rake, a lower `kpf` removes them. This was only a trial, with nothing else tested: 2e-12 has a cycle from -3.8 deg on, 1e-12 and 0 have none. `w_load` 2 Hz changes nothing. `kv` 60 moves the start to
  -3.95 deg, as today. The gains of the rake were not changed.
- The `hold` limit of the rake (today + 5 %) is not met at -3.6 deg and below. `hold` has no point there; its lowest rake angle is -3 deg.
- The yaw cycle starts between -33 and -33.5 deg.
- The retracted end of the flap (+15 deg): no cycle at 14, 14.5, 14.8 and 14.9 deg.
- The extended ends, 10 s, new loop:
  - Yaw (+35 deg): none at 33, 34 and 34.5 deg. At 34.9 deg a cycle at 4 of 6 loads, up to 11.2 kN at 158 Hz; at zero and trim load it is still there at 80 s. Today has up to 36.7 kN there.
  - Rake (+10 deg): none at 9.7 and 9.8 deg. At 9.95 deg a ripple of 0.3 to 0.6 kN at 155 Hz at 3 of 6 loads; at zero and trim load it dies out in 15 to 22 s.
  - Flap (-9 deg): none at -8, -8.5, -8.8 and -8.95 deg.
- The points at -33.5, 14.9, 33, 34.5, 34.9, 9.8, 9.95, -8, -8.8 and -8.95 deg are those of the second review (`~/claude-scratch/2026-12-23/review-task3-r2/ends.txt`).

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

The yaw error after 1 s of `load` is 8 to 15 times that of today, but only 0.003 deg. The cause is the lower `kv` (11 against 60 1/s), with no integral term that takes the rest away. It is not noise of the samples.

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
- The loads of the flights with the new loop are larger than those above: -7663, -7189 and 1376 N m (section 8.11). With them the six hold 0.955 (flap), 0.961 (rake) and 0.988 (yaw) of `v_max`, so the rule of 0.95 is
  still met, with little margin for the flap. The one common part and the 0.95 are choices, and they cost speed: `f` = 0.6 gives 0.94. (`six.py` of the final review, `<W>/bench/final_review/`; `<W>` is in section 8.10.)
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
  This check has the yaw `kpf` of the second version, 5e-12, and holds of 10 s.
- Supply at 150 bar with the loop at 250 bar, with the gains of section 2 (run of the final review, `<W>/bench/final_review/low.json`): no cycle in the long hold of 80 s, at its 46 points with the two starts, and the ripple at the end is 0.0 N.
  In `hold` no ripple grows. The steps are slower: flap at trim 143 and 95 ms at 0.5 deg, rake 131 to 147, yaw 108 to 111. At the margin loads the pressure is too
  low to hold: at -9 kN m the flap is 1.07 deg from its reference after the 2 s of the start. Two points of `hold`, start `loaded`, have a ripple while the surface creeps: the flap at 10 deg with +9 kN m
  (1.5 kN at 23 Hz) and the rake at 6 deg with +25 kN m (0.5 kN at 24 Hz).

### 5.5 The yaw, in the long hold

A pair is taken only if it has no cycle at the angles of `hold` in 80 s and with the two starts, if it meets the limits at 0.5 deg, and if `kv` is 1.5 times below the first `kv` with a cycle.

| `kpf`, 1e-12 m/Pa | `kv`, 1/s | t63 at 0.5 deg, zero load, up / down, ms | trim load | Cycle inside, 80 s | `kv` margin | `kpf` margin | Taken | -34 deg, margin loads, `loaded` | -34 deg, margin loads, `unloaded` |
|---|---|---|---|---|---|---|---|---|---|
| 3 | 10 | 84.5 / 87.5 | 84.6 / 87.4 | none | 1.70 | 1.33 | no: too fast | 20.7 kN | none |
| 3 | 11 | 85.2 / 87.8 | 85.3 / 87.7 | none | 1.55 | 1.33 | **yes** | 19.6 kN | none |
| 3 | 12 | 85.9 / 88.1 | 86.0 / 88.0 | none | 1.42 | 1.33 | no: `kv` margin | 19.7 kN | none |
| 3.5 | 10 | 85.0 / 87.6 | 85.2 / 87.5 | none | 1.90 | 1.14 | no: smaller margin | 23.6 kN | 6.0 kN |
| 3.5 | 11 | 85.6 / 87.9 | 85.7 / 87.8 | none | 1.73 | 1.14 | no: smaller margin | 23.4 kN | 5.8 kN |
| 3.5 | 12 | 86.2 / 88.2 | 86.3 / 88.1 | none | 1.58 | 1.14 | no: smaller margin | 23.2 kN | 5.6 kN |

- 3e-12 with `kv` 11 is the pair with the largest smaller margin. `kv` 10 is too fast at 0.5 deg, and `kv` 12 is only 1.4 times below 17.
- No pair is free of cycles at -34 deg, which is not an angle of `hold`. The last two columns show it, for the margin loads only. At zero load and at the trim load
  the FMU of 3e-12 with `kv` 11 has a cycle there with the two starts, up to 23.2 kN (section 3); "none" in the last column does not mean that it is free of cycles.
  In these two columns 3e-12 has the smallest ones.
- The first `kv` with a cycle at 3e-12: none at 16, one at 17 (3.6 kN at 63 Hz, 15 deg, +6 kN m, empty chamber, gone after 22 s), 18 with the two starts. At 3.5e-12: none at 17, one at 19.
- 4e-12 with `kv` 11: 5.2 kN at 139 Hz at -30 deg with -6 kN m, from 46 s on, with an empty chamber.

## 6. Extreme inputs

- **A load above the stall load:** flap at +30 and -30, rake at +60 and -60, yaw at +20 and -20 kN m, for 1 s. Each value stays finite. The flap moves 1.2 to 1.4 deg, the rake 0.3 to 0.7 and the yaw 2.4 to 3.5. 2 s after the
  load is back at trim, each is within 0.005 deg of its reference.
- **A start far from 0 deg.** The shaped reference starts at 0 deg, and the start lasts 2 s. With a rake above about 9.7 deg, and the flap and the yaw far from 0 deg too, this is not enough: the rake is then 0.022 deg from its reference at 9.8 deg (flap -8,
  yaw 30 deg), and 0.11 deg at 9.9 deg (flap -8.9, yaw 34.5 deg). After 3 s the last one is 0.001 deg. The rake alone at 10 deg is within 0.002 deg after 2 s. The boat starts at the trim, so this has no effect on the flights.
- **A reference that changes side each 50 ms:** the case `flip` above. The motion is 0.15 to 0.17 of the reference. The limit of the test, 0.3, is a choice; from 0 deg, `main` gives 0.34 to 0.71.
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

## 8. The flights

### 8.1 The result

**With the new loop the 10 Hz oscillation of the commands stops, in each flight that was flown:** straight flight, a height step, a speed step, and turns of 2 and 6 deg/s. `lqi` is not changed. All is
in calm water at 25 kt. In flight `a` the rms change of each command in one period is 0.000033 deg or less from 5 s to 65 s. Today it is 0.32 to 1.37 deg. The limit of "calm" is 0.05 deg, a choice (design section 6).

**The oscillation is lateral.** Flight `a` of today, amplitude at 10 Hz at 10 s, for port and starboard split into mean and difference: flap difference 0.24 deg (mean 0.005), rake difference 0.15 deg (mean 0.0005), the yaws together
0.69 deg. This is a motion in roll and yaw. So a flight tests this mode only if it excites roll and yaw:

| Flight | Largest roll, deg | Does it excite the mode? |
|---|---|---|
| `a`, `b`, `rt` | below 0.001 | Only by the start: about 0.001 deg of command |
| Height step, speed step | 0.0003 | Hardly: they are symmetric |
| Turns of 2 and 6 deg/s (section 8.11) | 2.95 and 8.55 | Yes: command changes of up to 37 deg. The 10 Hz part in the first second is at most 0.02 deg (below) |

**The 10 Hz part in the first second of a turn.** The commands have one sample each 50 ms, so 10 Hz is a part that changes its sign at each sample. A difference of the order n, over 2^n, with the sign turned at each sample, keeps this part and makes a slow move smaller. With the order 7, on the samples from the set on, mean over 1 s, the new loop has 0.007 to 0.011 deg (flap), 0.002 to 0.008 (rake) and
0.0004 to 0.017 (yaw); the lags have up to 0.009, 0.008 and 0.041. The order 3 of the table in section 8.11 gives 0.03 to 0.21 deg for the flap and the yaw: that is mostly the move itself. With the order 15 most values are smaller again (0.011 deg at most), so these are upper limits, and the true 10 Hz part was not separated from the move. Script: `<W>/tmp/tenhz.py`.

What is not perfect:

- After the start, the 10 Hz part of the lateral mode decays slowly, with a time constant of 2.8 s, from 0.0004 deg. After the turns it is much faster. The cause of the slow decay is not known (section 8.3).
- The height step is slower than with the lags, and has 1.4 times their overshoot. It is better than today in each measure. The turns have more overshoot than with the lags.
- After the height step the rod force of a flap has a ripple of up to 83 kN peak to peak. It dies out (section 8.6).
- In the turn of 6 deg/s a valve port of each flap is at 0 bar for 2 to 3 ms (section 8.11).

"Lags" are the six lags of 0.1 s (`vessels/poc/plant.py`). "Today" is the FMU before this work. These two columns are from `docs/validation/poc_hydraulics.md`, or made
again from its files. "New" is the FMU `8ba84a0f`. All flights: calm water, 25 kt, base line 1.0 m, `lqi`, period 0.05 s.

| Measure, flight `a`, 5 s to 65 s | Lags | Today | New |
|---|---|---|---|
| Gate: holds | true | true | true |
| Largest height offset | 0.0001 mm | 2.1 mm | 0.0009 mm |
| Largest pitch offset from the mean | 0.000005 deg | 0.011 deg | 0.00008 deg |
| rms change of the command in one period: flap port, starboard | 0.0000007, 0.0000006 deg | 0.594, 0.559 deg | 0.000019, 0.000018 deg |
| the same: rake port, starboard | 0.0000009, 0.0000009 deg | 0.325, 0.319 deg | 0.000011, 0.000012 deg |
| the same: yaw port, starboard | 0.0000002, 0.0000002 deg | 1.373, 1.372 deg | 0.000033, 0.000033 deg |
| rms of 35 to 65 s over that of 5 to 35 s, lowest to highest of the six (limit 1.2) | 0.79 to 0.95 | 0.99 to 1.01 | 0.015 to 0.077 |
| Largest change of a command in one period: flap, rake, yaw | 0.000004 deg or less | 1.30, 0.62, 1.96 deg | 0.00013, 0.00007, 0.00021 deg |
| Junction pressure: mean, lowest (set pressure 250 bar) | no hydraulics | 107.8, 42.6 bar | 249.6, 249.6 bar |
| Accumulator pressure: mean, lowest | no hydraulics | 114.4, 48.7 bar | 250.2, 250.1 bar |
| Pump flow: mean, largest | no hydraulics | 25.6, 27.6 l/min | 2.98, 2.98 l/min |

The pump flow of 2.98 l/min is that of the surfaces at rest: it is the same at step 0.

### 8.2 The cause: what is proved and what is not

The trim of flight `a` is that of today's flight `a`, bit for bit (true state and commands of step 0). FS2 (`8b984281`) and pycontrol are not changed. In `src/` and `ros/` only
comments and texts changed between the two flights, and the lag flight of the POC, 60 s, is bit equal to that of `~/claude-scratch/2026-12-22/poc-hydraulics/after/`. **So only the
actuator loop in the FMU changed.**

- **Proved, for this model:** the oscillation of today came from the actuator loop of the FMU together with `lqi`. It was not the boat, the supply, the valves or the cylinders alone: they are the same.
- **Supported, not proved:** that the *speed* of the loop is the cause. The new loop answers in about the 0.1 s that `lqi` assumes, and the lag boat with 0.02 s is lost. But the new loop changed more than
  the speed: the speed limit `v_max`, the feedforward, the load correction, lower `kv` and `kpf`, and no cycle at rest. No flight changed one of them only.
- **Not shown:** that the real boat oscillates or not. The gains and the times are those of this model.

### 8.3 The start, and the slow decay of the lateral mode

Largest rms command change of the six surfaces, deg:

| Time, s | 0 to 1 | 1 to 2 | 2 to 3 | 3 to 5 | 5 to 10 | 10 to 20 | 20 to 30 | 60 to 65 |
|---|---|---|---|---|---|---|---|---|
| Lags | 0.00020 | 0.0000017 | 0.0000011 | 0.0000015 | 0.0000013 | 0.0000009 | 0.0000008 | 0.0000008 |
| Today | 1.54 | 1.52 | 1.37 | 1.40 | 1.39 | 1.39 | 1.37 | 1.37 |
| New | 0.0036 | 0.00083 | 0.00058 | 0.00033 | 0.00011 | 0.000013 | 0.0000010 | 0.0000012 |

- The first command changes come from the small difference between the trim angles and the angles of the settled drive (0.005 deg).
- After the start the part at 10 Hz is in the lateral mode: flap difference, rake difference and the two yaws together. In the yaws it is 0.0004 deg at 1 s and 0.000016 deg at 10 s. From 1 s to 12 s it decays with a time constant of 2.8 s, or 1.8 % for each controller period.
- After 20 s the values are level, near those of the lags.
- **The table does not compare the decay of the new loop with that of the lags.** The lag flight starts with a lateral amplitude of about 0.0000002 deg, and the new loop with 0.001 deg. The lag flight has nothing to show. The turns give the comparison.
- After each set of the turns the 10 Hz part falls from 0.0001 deg to 0.00001 deg in about one second, a time constant of 0.3 to 0.5 s, about as with the lags. This is at the same amplitude as after the start, and after 40 s also at the same trim. So the slow decay is not a property of small moves only. A first version of
  this record said that; it was wrong.
- What is different after the start is not known. One possible cause, not tested: after a turn the surfaces still move slowly, so the valves are away from their middle, where the null leakage makes the gain higher (section 3). After the start there is only the small oscillation.
- So the margin of the lateral mode was not measured. The slow decay is a warning: a smaller `T` or a faster small move can make it a growth. A test needs a lateral disturbance from rest at the trim.

### 8.4 The flights and the steps

Height is that of the controller point (trim 2.72875 m). The extremes are from 5 s to the end, of samples each 50 ms (the gate). With the samples each 10 ms of the lockstep flights they differ by 0.05 mm and 0.004 deg at most.

| Flight | Lags: height, m; pitch, deg | Today | New | Verdict of the new flight |
|---|---|---|---|---|
| `a`, lockstep, 65 s | 2.72875; 0.000 | 2.72667 to 2.73003; -0.008 to 0.012 | 2.72875; 0.000 | holds |
| `b`, lockstep, 65 s | not flown | the same as `a` | the same as `a` | holds; true states and commands bit equal to `a` |
| `rt`, real time, 60 s | not flown | 2.72655 to 2.73079; -0.009 to 0.012 | 2.72875; 0.000 | in flight, 0 late steps |
| Height +0.2 m at 20 s | 2.72875 to 2.97290; -0.140 to 0.890 | 2.72667 to 3.02718; -0.283 to 0.854 | 2.72875 to 2.99056; -0.224 to 1.189 | "holds False": the set point moved out of the band, not a fault |
| Speed +2 kt at 20 s | 2.72658 to 2.72930; -0.023 to 0.046 | 2.72223 to 2.73199; -0.024 to 0.047 | 2.72642 to 2.72929; -0.023 to 0.045 | holds |

| After the step at 20 s | Lags | Today | New |
|---|---|---|---|
| Height: 90 % of the step after | 0.65 s | 1.32 s | 0.71 s |
| Height: overshoot | 0.044 m | 0.099 m | 0.062 m |
| Height: last time outside 0.02 m of the set point | 2.09 s | 3.75 s | 2.29 s |
| Height: range in the last 5 s | 2.92875 m | 2.92796 to 2.92949 m | 2.92875 m |
| Height: last command change above 0.05 deg in one period | 1.2 s | never ends | 1.4 s |
| Speed: 90 % of the step after | 2.77 s | 2.77 s | 2.77 s |
| Speed: overshoot | 0.150 m/s | 0.154 m/s | 0.150 m/s |
| Speed: last time outside 0.1 m/s of the set point | 6.58 s | 6.52 s | 6.58 s |

**The height step is faster than today's (0.71 against 1.32 s) and slower than with the lags (0.65 s).** The largest pitch, 1.19 deg, is larger than in the two others. The commands ask a flap for 12.9 deg in one period, in the
lags and in the new loop. The lags follow with up to 123 deg/s; `v_max` allows 17.8 deg/s. `lqi` does not know this limit (design section 4). Inference: this limit causes the difference from the lags.
**The speed step is as with the lags.** No command changes by more than 0.043 deg in one period in it.

### 8.5 The rates, the loads and the supply

Largest rate reached in the whole flight, deg/s, + / -, over one controller period (50 ms); over 10 ms for the new loop only. It is not a limit of the actuators.

| Flight, surface (the larger of port and starboard) | Lags | Today | New | New, over 10 ms |
|---|---|---|---|---|
| `a`, flap | 0.00 / 0.00 | 23.5 / 23.3 | 0.11 / 0.10 | 0.22 / 0.49 |
| `a`, rake | 0.00 / 0.00 | 9.7 / 9.8 | 0.02 / 0.02 | 0.02 / 0.03 |
| `a`, yaw | 0.06 / 0.06 | 38.7 / 35.7 | 0.15 / 0.10 | 0.40 / 0.12 |
| Height step, flap | 101.7 / 24.0 | 23.5 / 23.3 | 18.4 / 18.1 | 19.4 / 20.6 |
| Height step, rake | 12.0 / 28.1 | 9.7 / 9.8 | 5.9 / 6.0 | 5.9 / 6.5 |
| Height step, yaw | 0.80 / 0.80 | 38.7 / 35.7 | 1.16 / 1.16 | 1.52 / 1.51 |
| Speed step, flap | 0.04 / 0.86 | 23.5 / 23.3 | 0.11 / 0.86 | 0.22 / 1.12 |
| Speed step, rake | 0.56 / 0.50 | 9.7 / 9.8 | 0.56 / 0.50 | 0.67 / 0.59 |
| Speed step, yaw | 0.30 / 0.30 | 38.7 / 35.7 | 0.32 / 0.32 | 0.40 / 0.41 |

At the height step the flap and the rake are at `v_max`. The rates over one period are up to 4 % (flap, 17.8) and 5 % (rake, 5.7) above it. `v_max` limits the shaped reference and not the rod, so the rod can pass it for a short time. A rate limit in the MPC must allow for this.

| | Today: `a` | height | speed | New: `a` | height | speed |
|---|---|---|---|---|---|---|
| Load range, flaps, N m | -6413 to -6012 | -6490 to -5984 | -6986 to -6012 | -6240 to -6237 | **-7643** to -5798 | -6827 to -6211 |
| Load range, rakes, N m | -5445 to -2809 | -5973 to -2677 | -6941 to -2053 | -4313 to -4302 | -6585 to -554 | -5499 to -3229 |
| Load range, yaws, N m | -565 to 633 | -565 to 633 | -572 to 633 | -91 to 91 | -270 to 270 | -93 to 93 |
| Lowest junction pressure, bar | 42.6 | 44.3 | 44.7 | 249.6 | 204.9 at 20.06 s | 248.3 |
| Largest pump flow, l/min | 27.6 | 27.6 | 27.6 | 2.99 | 26.7 at 20.58 s | 4.20 |
| Relief flow | 0 | 0 | 0 | 0 | 0 | 0 |

The flap load of the new height flight, -7643 N m, is above the -6986 N m that the bench used for `v_max`. With a larger load, -7663 N m, the six still hold 0.955 of it (section 4). It is below the margin load of 9 kN m.

Largest difference of a surface from its reference, deg (flap / rake / yaw): flight `a`: lags 0.000 / 0.000 / 0.006, today 1.95 / 0.91 / 2.60, new 0.013 / 0.002 / 0.009. Height step: lags 11.7 / 3.2 / 0.09,
today 14.1 / 4.0 / 2.60, new 12.9 / 3.5 / 0.09.

### 8.6 The cylinders at 1 ms

The flight has one sample each 10 ms, so it can show no ripple above 50 Hz, and the cycles of the new loop on the bench are at 50 Hz and above. So the recorded references and loads were given to the FMU alone again, at an exchange of 1 ms
(`scripts/poc_hydraulics_record.py --cylinders`). At the ends of the plant steps its angles are within 0.00004 deg, and its pressures pA and pB within 0.032 bar, of the flight for the new loop (in the turns 0.00009 deg and 0.026 bar). For today's loop the difference is up to 0.064 deg. The loads are those of the flight, held for 10 ms.

Lowest pressure at the valve ports, bar, pA / pB:

| Cylinder | New: `a` | Height step | Speed step | Today: `a` |
|---|---|---|---|---|
| Flap port | 63.4 / 189.7 | **12.8** / 125.3 | 55.0 / 180.1 | 0.0 / 57.3 |
| Flap starboard | 63.7 / 189.9 | **12.8** / 125.3 | 55.0 / 180.1 | 0.0 / 63.3 |
| Rake port | 128.7 / 122.8 | 63.6 / 78.9 | 105.1 / 100.8 | 18.2 / 2.3 |
| Rake starboard | 128.8 / 122.8 | 63.5 / 78.9 | 105.1 / 100.8 | 16.5 / 8.1 |
| Yaw port | 115.1 / 138.8 | 108.2 / 127.2 | 111.4 / 134.3 | 3.4 / 18.2 |
| Yaw starboard | 112.2 / 141.1 | 103.0 / 132.9 | 111.4 / 139.4 | 0.0 / 20.2 |

- **Longest time below 1 bar (a choice): 0 s for each cylinder with the new loop in these three flights** (in the turn of 6 deg/s: 3 ms, section 8.11). Today: 10 ms for a flap, 1 ms for a yaw.
- Limit: these are the pressures at the valve ports. The FMU has no output of the chamber pressure, and on the bench a chamber was empty while its port had 50 to 100 bar. The other sign of an empty chamber is a rod force
  `pA A1 - pB A2` that is not the load at rest. Its mean over 1 s is within 3 N of the load in flight `a`, and within 2.1 N at the end of each new flight. During the height step the difference is 851 N for a flap and 333 N for a rake, while they move. So no chamber stays empty. This is a mean over
  1 s: it does not exclude an empty chamber for some milliseconds.

Angles, lowest to highest of the two sides, deg, at 1 ms, and the time where the bench has cycles at rest:

| Surface | New: `a` | Height step | Speed step | Rake below -3.4 deg, yaw below -33 deg |
|---|---|---|---|---|
| Flap | 1.211 to 1.217 | 0.608 to 5.607 | -0.296 to 1.217 | no such angle found |
| Rake | 0.432 to 0.435 | **-0.725** to 2.739 | -0.141 to 0.898 | 0 s in each flight |
| Yaw | -0.007 to 0.008 | -0.072 to 0.072 | **-0.218** to 0.219 | 0 s in each flight |

No surface was near an extended end either. So these flights do not test the cycles near the ends.

**Force ripple above 20 Hz. None stays with the new loop.** Peak to peak in windows of 0.5 s, port, N; the first 0.2 s is not in it:

| Surface | Flight `a`: first window / 5 s / last 5 s | Height step: largest / 5 s after / last 5 s | Speed step: largest / 5 s after / last 5 s | Today, `a`: last 5 s |
|---|---|---|---|---|
| Flap | 547 / 17 / 0.3 | 82900 / 64 / 0.4 | 3120 / 254 / 0.5 | 95000 |
| Rake | 128 / 4 / 0.2 | 13500 / 8 / 0.1 | 915 / 88 / 0.3 | 10000 |
| Yaw | 95 / 4 / 0.02 | 1180 / 0.4 / 0.02 | 221 / 4 / 0.05 | 10000 |

- The record script calls the ripple of the flaps a "cycle", because it is above 20 N for more than 2 s. It is not a cycle of the actuator alone: it becomes smaller and goes below 1 N.
- In flight `a` its peaks are at 70, 90 and 110 Hz, and after the steps at 60, 80, 100 and 120 Hz. These are multiples of the 10 Hz of the oscillation and of the 20 Hz of the controller. Inference: each new command excites the oil and the mass, and the ripple goes with
  the command changes: both rise again a little 5 to 7 s after a step, and then both die out.
- The 83 kN come within 1 s of the height step, when a flap gets 12.9 deg in one command. Today's loop has about the same all the time (77 to 99 kN). The first-order reference lets the speed jump at each command (design section 3).
- A cycle above 500 Hz cannot be seen at 1 ms.

### 8.7 The load hold

As in section 5 of `poc_hydraulics.md`, flight `a`: the replay with the loads of the plant has the bits of the flight. With linear loads at 1 ms the largest difference is 0.00002 deg (flap, rake) and 0.0003 deg (yaw). Today it is up to 0.19 deg.
In flight `a` the loads hardly change, so this says nothing about fast moves.

### 8.8 Real time

60 s at factor 1, 6044 steps of 10 ms:

| | Today | New |
|---|---|---|
| Late steps, boat at trim | 0 | **0** |
| Mean step | 8.08 ms | 8.29 ms |
| Slowest step | 9.01 ms | 8.97 ms (at 37.36 s) |
| Mean, slowest publish time | 0.14, 1.34 ms | 0.15, 0.69 ms |
| Largest time between two commands (stale limit 200 ms) | 52.6 ms | 52.1 ms |

The commands are calm in real time too: the rms change in one period is 0.000006 deg or less after 5 s. The lags were not flown in real time in these records. The GPU had 1104 MiB in use before and after, with the desktop, Zed and the idle marine-alexandria server; load average 1.8 before and 1.2 after. The margin is still about 1 ms of 10. **This is shown for a boat at trim only:** no height step, no speed step and no turn was flown in real time.

### 8.9 Limits

The limits of design section 7 hold for these results:

- The line lengths, the masses, the accumulator and the pump regulator are placeholders. The gains, pressures, flows and times are those of this model, not of the boat. The gains need a step test on the real cylinders.
- The return pressure of 4 bar is the value of the sheets, and no sensor measures it. pA and pB are at the valve, so the pressure drop of the lines goes into the load estimate in fast moves.
- The model has no noise and no resolution of the sensors. A real sensor gives small command changes all the time, in roll and yaw too. How the lateral mode reacts to them was not tested (section 8.3).
- When the supply pressure falls much, the rod does not follow its reference. The lowest junction pressure in the flights was 196.1 bar (section 8.11), so this was not tested in flight.

- The oscillation is lateral, and only the two turns excite roll and yaw. They were flown at 25 kt and 1.0 m, one direction, up to 6 deg/s, in lockstep.

And: calm water, no sea, no side wind, no fault, one start speed and height. The flap load is quasi-steady, and the rake and yaw loads have no weight and no inertia (`poc_hydraulics.md`, section 8).

### 8.10 Code, commands, files

`<W>` is `~/claude-scratch/2026-12-23/poc-actuator-loop`. The flights are of HS `a7fe90f0` (branch `poc-actuator-loop`), FS2 `8b984281`, FMU SHA-256 `8ba84a0fb31facb6218cc792f6753587506a8502bc03e65842598085f98ff5d8`.
The commands and the environment are those of section 2 of `poc_hydraulics.md`, with `HS_STORE=<W>/store`. The overlay of the ROS messages was built first (`pixi run -e ros build-ros`). The tables:

```
<P> scripts/poc_hydraulics_record.py <gate.json> --run vessels/poc/plant_hydraulic.py --out <folder> --cylinders [--load-hold]
```

Each true state of the flights `a`, height and speed is bit equal in the record script. Flights in `<W>/runs/`, tables in `<W>/runs/tables/`, samples at 1 ms in `<W>/runs/replay_*.npz`. The numbers of the commands, the steps and the ripple in time come from the throwaway
scripts `judge4.py`, `ana4.py`, `ana5.py` and `flights_sum.py` in `<W>/tmp/`.

The turn flights are of the same HS code; only the record script and texts changed after `a7fe90f0`. Today's turns fly the run file of the main checkout (`15aa4da2`, FMU `d37b1cf8`) through the same gate (`<W>/tmp/gate_today.py`).

### 8.11 The turns

Lockstep, `lqi`, 65 s: `--set turn_rate=<rate in rad/s>@20 --set turn_rate=0@40`. The rates, 2 deg/s (0.034906585) and 6 deg/s (0.104719755), are choices. Above 8 deg/s the law holds the operating point (`poc_loop.md`, 6.5).
"Turn rate" is the rate of the heading. The final values are the means of the last 5 s before the next set. Start is the set at 20 s, end the set at 40 s.

**The new loop has no 10 Hz oscillation that stays or grows, in or after a turn.** With today's loop the oscillation is there in the turns too, and at 6 deg/s the boat falls: the body origin goes 0.09 m below the calm water level and is below it for 0.74 s from 42.67 s.
It comes up again in the simulation, which has no meaning for the boat.

| 2 deg/s, start / end | Lags | Today | New |
|---|---|---|---|
| Turn rate: 90 % after, s | 0.15 / 0.15 | 0.31 / 0.23 | 0.25 / 0.25 |
| Turn rate: overshoot, deg/s | 0.11 / 0.10 | 0.41 / 0.43 | 0.15 / 0.19 |
| Roll (to 2.50 deg and back): 90 % after, s | 0.75 / 0.74 | 0.73 / 0.68 | 0.79 / 0.78 |
| Roll: overshoot, deg | 0.38 / 0.38 | 0.44 / 0.98 | 0.45 / 0.45 |
| Roll: last time outside 5 %, s | 2.63 / 2.60 | 2.94 / 2.43 | 2.86 / 2.84 |
| Height off trim, lowest to highest, mm | -1.6 to 1.8 | **-156 to 75** | -1.4 to 1.7 |
| Gate | holds | does not hold | holds |

| 6 deg/s, start / end | Lags | Today | New |
|---|---|---|---|
| Turn rate: 90 % after, s | 0.12 / 0.16 | 0.54 / 0.56 | 0.50 / 0.50 |
| Turn rate: overshoot, deg/s | 0.28 / 0.06 | 3.37 / 3.45 | 0.60 / 0.23 |
| Roll (to 7.46 deg and back): 90 % after, s | 0.78 / 0.89 | 0.95 / 0.88 | 0.98 / 1.04 |
| Roll: overshoot, deg | 0.71 / 0.45 | 4.57 / 5.52 | 1.09 / 0.73 |
| Roll: last time outside 5 %, s | 2.15 / 1.87 | 5.04 / 5.47 | 2.69 / 2.46 |
| Height off trim, lowest to highest, mm | -21.9 to 4.9 | **-1069 to 1.6** | -14.7 to 4.7 |
| Gate | holds | does not hold | holds |

So the new loop is slower in turn rate than the lags and has more overshoot in roll, 1.2 times at 2 deg/s and 1.5 to 1.6 times at 6 deg/s. For the lags and the new loop, turn rate and roll are steady to 0.0004 deg/s and deg (standard deviation) in the last 5 s before the end set and in the last 5 s of the flight. The new loop is off trim height by less than the lags at 6 deg/s.

**The 10 Hz part of the lateral mode.** Amplitude, deg, mean over 1 s from the time after the set. Yaw is the two yaws together, flap is half of the difference of port and starboard. Values below about 0.000002 are the level of the noise, and the first second has the move itself in it.

| Flight, set | Surface | 0 s | 1 s | 2 s | 5 s | 10 s | 15 s |
|---|---|---|---|---|---|---|---|
| Lags, 2 deg/s, start | yaw | 0.24 | 0.0000010 | 0.0000003 | 0.0000001 | 0.0000001 | 0.0000001 |
| | flap | 0.0064 | 0.00010 | 0.0000030 | 0.0000001 | below 0.0000001 | 0.0000001 |
| Lags, 2 deg/s, end | yaw | 0.22 | 0.000012 | 0.0000003 | below 0.0000001 | 0.0000001 | 0.0000001 |
| | flap | 0.0020 | 0.000098 | 0.0000020 | below 0.0000001 | 0.0000001 | 0.0000001 |
| Lags, 6 deg/s, start | yaw | 0.13 | 0.0000071 | 0.0000031 | 0.0000001 | 0.0000001 | 0.0000001 |
| | flap | 0.047 | 0.0000034 | 0.0000065 | 0.0000001 | 0.0000001 | 0.0000001 |
| Lags, 6 deg/s, end | yaw | 0.47 | 0.000033 | 0.0000010 | below 0.0000001 | 0.0000001 | 0.0000002 |
| | flap | 0.064 | 0.00012 | 0.000011 | 0.0000001 | 0.0000001 | 0.0000002 |
| Today, 2 deg/s, start | yaw | 0.44 | 0.59 | 0.67 | 0.68 | 0.69 | 0.68 |
| | flap | 0.052 | 0.24 | 0.26 | 0.24 | 0.23 | 0.23 |
| Today, 2 deg/s, end | yaw | 0.36 | 0.78 | 0.66 | 0.69 | 0.68 | 0.67 |
| | flap | 0.10 | 0.19 | 0.25 | 0.24 | 0.24 | 0.24 |
| Today, 6 deg/s, start | yaw | 0.14 | 0.19 | 0.088 | 0.51 | 0.52 | 0.58 |
| | flap | 0.053 | 0.0044 | 0.0077 | 0.24 | 0.25 | 0.25 |
| Today, 6 deg/s, end | yaw | 0.27 | 0.52 | 0.43 | 0.66 | 0.68 | 0.68 |
| | flap | 0.065 | 0.059 | 0.0094 | 0.25 | 0.24 | 0.24 |
| **New**, 2 deg/s, start | yaw | 0.056 | 0.000093 | 0.0000095 | 0.0000003 | 0.0000001 | 0.0000001 |
| | flap | 0.027 | 0.00014 | 0.0000077 | 0.0000004 | 0.0000001 | below 0.0000001 |
| **New**, 2 deg/s, end | yaw | 0.054 | 0.000036 | 0.0000047 | 0.0000001 | 0.0000001 | 0.0000002 |
| | flap | 0.027 | 0.000074 | 0.0000004 | 0.0000001 | 0.0000001 | 0.0000001 |
| **New**, 6 deg/s, start | yaw | 0.21 | 0.00015 | 0.0000084 | 0.0000004 | 0.0000017 | below 0.0000001 |
| | flap | 0.075 | 0.00056 | 0.000015 | 0.0000003 | 0.0000013 | below 0.0000001 |
| **New**, 6 deg/s, end | yaw | 0.18 | 0.000037 | 0.000035 | 0.0000002 | 0.0000002 | 0.0000004 |
| | flap | 0.089 | 0.00038 | 0.000021 | 0.0000001 | 0.0000001 | 0.0000005 |

- Time constant of the new loop from these steps: 0.3 to 0.5 s between 1 and 2 s after the set, where the values fall evenly. At the end of the turn of 6 deg/s the yaw stays at 0.000035 deg from 1 to 2 s, and is at 0.0000049 deg at 3 s, 0.5 s again. The lags have about 0.3 s. These are estimates: the slow
  part of the move is also in the values of the first two seconds. After 5 s there is almost only the level of the noise, so no time constant can be given. In the turn of 6 deg/s there are small bursts of 0.000001 to 0.000002 deg from 28.5 to 31 s and near 37 s (means over 0.5 s; the lags have 0.0000004 or less there). They do not stay, and their cause is not known.
- Today's loop has no decay: the amplitude is the same 5, 10 and 15 s after each set.

**The actuators.** Angles, `v_max` and pressures of the new loop, at 1 ms, port and starboard together. "On `v_max`" is the time in the 5 s after a set where the shaped reference is at its speed limit. It was calculated from the references with the equations of design section 4; the larger surface, start / end.

| | Flap | Rake | Yaw |
|---|---|---|---|
| 2 deg/s: angle, deg | -0.46 to 3.09 | -1.35 to 2.33 | -3.66 to 4.40 |
| 6 deg/s: angle, deg | -2.55 to 5.61 | **-2.69** to 4.76 | **-7.03** to 10.11 |
| 2 deg/s: on `v_max`, part of 5 s | 1 / 1 % | 6 / 6 % | 4 / 4 % |
| 6 deg/s: on `v_max`, part of 5 s | 5 / 5 % | **27 / 22 %** | 10 / 9 % |
| 2 deg/s: lowest pA / pB, bar | 9.2 / 133.2 | 70.6 / 82.5 | 53.7 / 95.2 |
| 6 deg/s: lowest pA / pB, bar | **0.0** / 113.5 | 54.3 / 71.0 | 36.9 / 79.7 |
| 6 deg/s: longest time below 1 bar | **3 ms** (port), 2 ms (starboard) | 0 | 0 |
| 6 deg/s: load range, N m | -7663 to -5131 | -7189 to 653 | -1376 to 865 |

- **The zones near the ends:** no rake below -3.4 deg and no yaw below -33 deg, 0 s in the two turns, and none near an extended end. The references do go to the ends in the turn of 6 deg/s: rake -4 and 10 deg, yaw 35 and -35 deg, for one or some periods. The rods do not follow so far. A longer command near an end would bring them to the cycles of section 3.
  With today's loop the rakes are below -3.4 deg for 0.87 s and 1.32 s in the turn of 6 deg/s.
- **The empty port.** pA of the two flaps is at 0 bar for 2 to 3 ms, 0.25 to 0.30 s after a set of 6 deg/s. The flap moves toward a negative angle at `v_max`, so the rod extends with the load, and at that moment a new command stops this motion (port: the reference changes from -3.75 to -1.76 deg). No chamber stays empty: at the end of the flight the force balance is within 1.8 N. Today's loop has this for up to 9 ms, again and again (3.9 to 4.3 s in total for each flap).
- The lowest junction pressure is 196.1 bar in each turn.
- The rake and yaw loads of the turn of 6 deg/s are above those that the bench used for `v_max` (6941 and 633 N m), and the flap load too (6986). With them the six still hold 0.955 to 0.988 of `v_max` (section 4). All are below the margin loads.
- **Ripple above 20 Hz:** it dies out. The largest, after a set, is 57 kN for a flap, 12 kN for a rake and 12 kN for a yaw. It falls with the slow end of the move: for a flap at 6 deg/s, peak to peak over 1 s, 372 N at 4 s, 114 N at 10 s and 39 N at 16 s after the start of the turn. In the last 5 s of the flight it
  is 19 N or less (flap), 6 N (rake) and 0.1 N (yaw), and it still falls. After the turn of 2 deg/s it is below 2 N. Today it is 47 to 101 kN for the flaps all the time.

The turns were flown with the start at 25 kt and 1.0 m, one direction, and lockstep. The scripts are `turn.py` and `turn1ms.py` in `<W>/tmp/`, the flights `<W>/runs/turn2_*` and `turn6_*`.

### 8.12 The whole tests

One run of each on `18ee4ec5`, with the three store variables set (`HS_STORE`, `HS_STORE_SIFLY`, `HS_STORE_POC`). Logs: `<W>/tiers/`.

| Command | Result |
|---|---|
| `pixi run test-all` | 4875 passed, 1 failed, 1 skipped, 24 expected failures, 783 s |
| `pixi run -e ros test-ros` | 180 passed |
| `pixi run lint` | no error |
| `pixi run typecheck` | 6 errors, the same as on `main` |
| `pixi run -e ros typecheck-ros` | no error |

The failure is `test_the_shared_table_is_read_one_time_while_it_is_used` (`tests/solver/test_wave_table.py`), which this work does not touch. The test counted a table of an earlier test that only a reference cycle still held.
A script that leaves such a table gives the same failure (0 in place of 1). The test now collects such tables before it counts. The whole run was not made again; the tests of this file pass.

## 9. Corrections of earlier versions

**First correction (sections 3 and 5).** The first version of this record said "no surface has a cycle". That was wrong for the values of that version
(flap `kv` 26, `kpf` 3e-12). Its `hold` had one angle for each surface. The review found a 246 Hz cycle of the flap at other angles with
8 to 9 kN m, up to 37 kN. The `hold` of now finds it at 6 of 56 points. It is there only with an empty chamber: with the start `unloaded` the same FMU has
no cycle. The flap has new gains, and they have no cycle at the points of `hold`, with the two starts.

**Second correction (sections 3 and 5.5).** The second version said "no cycle at 116 points", with a yaw `kpf` of 5e-12 and a margin of 1.4. That was true for 10 s only. The review found that the yaw
at -30 deg with -6 kN m and an empty chamber has a cycle that starts late: below 5 N at first, 1.6 kN at 22 s, 5.6 kN at 38 s, 10.6 kN at 78 s, about 140 Hz. At -34 deg it had
23 kN at 20 s. The bench now has a hold of 80 s, and the yaw has `kpf` 3e-12.
