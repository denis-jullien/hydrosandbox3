# Ventilation: the checks

2026-12-27. Design: `docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md`, section 8.
The setting is `hs.Solve(ventilation="off" | "on")`, `"off"` by default. Code:
`hydrosandbox.solver.ventilation` (the load), `hydrosandbox.sim.ventilation_limits` (the limits) and
`hydrosandbox.sim.ventilation` (the flight). Sources are named by their key in the corpus.

    OPENBLAS_NUM_THREADS=1 pixi run python scripts/validate_ventilation.py          # 4 minutes, no GPU
    pixi run pytest -s tests/sim/test_ventilation_limits.py                         # the totals of 3

The script reads the full wave table, which is not in the repository. If it is not in
`~/.cache/hydrosandbox/wave/`, build it first (a heavy job):

    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
        pixi run python scripts/make_wave_table.py --grid full

The script has the parts `scores`, `loop`, `struts`, `thick`, `fast`, `foils`, `wet` and `steps`. Each
table names its part.

Words: `h` depth of the lower end, `c` chord, `Fn_h = U / sqrt(g h)`, `sigma_v` the vapour cavitation
number at the surface, `C` side force / (q x wet area). "Start": air goes to the part. "Return": the
part is wet again. "By eye": read from a figure with no calibration of the axes.

## Result

| Check of the design | Limit | Result | |
|---|---|---|---|
| 5. Load with air, 62 points, 12 % or less | rms 0.05 | 0.036 | pass |
| 5. The same with two more points of `breslin1959` | none | 0.061 | above 0.05 |
| 5. Load with air, 17.5 % strut | report | 0.088 low to 0.001 high | chord not known |
| 4. Start of a foil tip, the rule of a flight | 38 of 44 | 41 of 44 | pass, but fitted to these points, and after two changes (below) |
| 7. Half the time step, two times the strips: the load after the change | 5 % | 0.21 % | pass |
| 7. The same during the change | 5 % | 2.7 % | pass; it failed first with 5.4 % (below) |
| 9. Wet load against the tests, 357 points | report | -79 to +65 % | bad |
| 9. The same with 5 points that have cavitation | report | -79 to +265 % | bad |

- **Two checks passed only after the model was changed, with the test results known.**
  - Half the time step, during the change: with a straight change the load differed by 5.38 % (0012) and
    4.30 % (4412), so the check failed. The shape was then changed to `s^2 (3 - 2 s)`: 2.65 % and 2.14 %.
  - Foil tips: 37 of 44 with the height in the chord of the tip strip (failed), 38 with the mean chord of the
    half, 41 with the largest chord. The definition was changed after the data was seen.
- **The load with air is good for sections of 12 % or less.** But the law was chosen on a part of
  these points, so this is not an independent test.
- **The start of a strut is a best estimate for a smooth surface. It is not a safe limit.** 284 of 495
  measured starts are right, **181 are late** and 30 are early. A late start is on the unsafe side.
- **On a rough surface the start is late in 80 of 110 cases.** Roughness is not in the model.
- **The return is right for 124 of 255 points.** This is one half.
- **While the air arrives the load goes too low for a short time.** For the 0012 it goes down to 0.113 and then
  up to 0.225: half of its final value. For the 4412: 0.263 and then 0.365. This is 10 to 13 % of the wet
  load. No test confirms it.
- **The calculated wet load does not change with the speed; the measured one does** (section 4). The return
  reads this load.
- **The struts of our boats are 16 to 18 % thick.** The load with air has one test above 12 %.

## 1. The load with air

### 12 % or less (`struts`)

The points are in `tests/data/ventilation/strut_side_force.json`, with the axis calibration of each
figure. Steady solve of the reference engine, wave table, thin-section lift, all strips ventilated,
20 strips.

| Test | U/sqrt(g c) | Points | rms error | Mean error | Largest | 40 strips: largest change |
|---|---|---|---|---|---|---|
| breslin1959 fig. 12c | 4 | 9 | 0.014 | -0.005 | 0.030 | 0.0006 |
| breslin1959 fig. 12c | 6 | 8 | 0.017 | -0.004 | 0.039 | 0.0004 |
| breslin1959 fig. 12c | 8 | 5 | 0.018 | +0.007 | 0.025 | 0.0003 |
| breslin1959 fig. 12c | 2 | 9 | 0.047 | -0.040 | 0.077 | 0.0013 |
| breslin1959 fig. 12f | 4 | 4 | 0.045 | +0.027 | 0.054 | 0.0006 |
| breslin1959 fig. 12f | 6 | 3 | 0.046 | +0.015 | 0.048 | 0.0003 |
| breslin1959 fig. 12f | 8 | 5 | 0.043 | -0.004 | 0.072 | 0.0002 |
| breslin1959 fig. 12f | 2 | 4 | 0.050 | -0.005 | 0.085 | 0.0012 |
| waid1968 fig. 31, model 2 | 5.3 | 3 | 0.052 | +0.051 | 0.067 | 0.0001 |
| waid1968 fig. 31, model 0 | 5.3 | 1 | 0.005 | +0.005 | 0.005 | 0.0000 |
| waid1968 fig. 31, SIT line | 6 | 3 | 0.011 | +0.008 | 0.017 | 0.0001 |
| harwood2016 fig. 12 | 2.5 | 8 | 0.036 | -0.022 | 0.083 | 0.0015 |
| **All** | | 62 | 0.036 | -0.005 | 0.085 | |

- **Two points are not in the 62.** They are filled points of `breslin1959` fig. 12c at `F` = 2 and
  22.6 degrees, `C` 0.93 and 0.845 (by eye). The model gives 0.611. They are on the dashed line of the jump
  from wet to ventilated, so they can be a flow that changes (an opinion: the paper marks them as
  "full ventilation"). With them: 64 points, rms 0.061, mean -0.013, largest error 0.319.
- The mean hides opposite errors: -0.040 for the 4412 at `F` = 2, +0.051 for `waid1968` model 2. Two rows
  are at 0.050 or above.
- `harwood2016` is calculated with a flat wet face. Its section is a semi-ogive.

`rothblum1969` fig. 22 was not used to choose the law (`fast`): 12 %, 45 kt, 0.875 chords deep, by eye.

| Angle, deg | Test | Model | Error |
|---|---|---|---|
| 1 | -0.092 | -0.127 | -0.035 |
| 3 | -0.118 | -0.103 | +0.015 |
| 7 | -0.100 | -0.055 | +0.045 |
| 10.8 | -0.060 | -0.011 | +0.049 |

The sign is correct: at a high speed the force with air is reversed.

### Thicker than 12 % (`thick`)

There the model does not let the force go below 0 toward the side of the air (**choice**). The only test is
the 17.5 % strut in `wetzel1957` fig. 22b, 1.96 chords deep, 16 ft/s (by eye, 0.01). **The paper does not
give its chord**, and the result depends on it. Error = model minus test:

| Angle, deg | Test | Chord 0.051 m | Error | Chord 0.10 m | Error | Chord 0.20 m | Error | Law with no limit, 0.10 m |
|---|---|---|---|---|---|---|---|---|
| 9.2 | +0.040 | +0.002 | -0.038 | +0.002 | -0.038 | +0.007 | -0.033 | -0.093 |
| 10.3 | +0.040 | +0.003 | -0.037 | +0.003 | -0.037 | +0.013 | -0.027 | -0.074 |
| 12.4 | +0.045 | +0.003 | -0.042 | +0.003 | -0.042 | +0.030 | -0.015 | -0.038 |
| 14.5 | +0.055 | +0.004 | -0.051 | +0.012 | -0.043 | +0.056 | +0.001 | -0.003 |
| 16.5 | +0.100 | +0.012 | -0.088 | +0.035 | -0.065 | +0.086 | -0.014 | +0.030 |
| 18.5 | +0.120 | +0.040 | -0.080 | +0.065 | -0.055 | +0.116 | -0.004 | +0.062 |

**The model is low at 17 of the 18 values, by up to 0.088** (16.5 degrees, chord 0.051 m).
Below 9 degrees there is no test.

## 2. The start at a foil tip (`foils`)

44 points: `hauville2024`, `bot2025` (7 m/s) and one start of `binns2008` (4 m/s). "Rule of a flight" is one
step of `FlightAir` with the loads of the steady solve. "Angle / limit" above 1 is a start, if the tip is high
enough and the heel is below 45 degrees. The test values are by eye. "C_L with air": air on the upper half,
also where the test is wet.

| Wing | Heel, deg | Angle, deg | h/c | Tip above water, chords | Wet C_L | Angle / limit | Rule of a flight | Test | C_L with air | C_L of the test |
|---|---|---|---|---|---|---|---|---|---|---|
| hauville2024 | 28 | 6 | 2 | -0.22 | 0.651 | 1.71 | wet | wet | 0.296 | 0.645 |
| hauville2024 | 28 | 6 | 1.75 | +0.03 | 0.624 | 1.71 | wet | wet | 0.292 | 0.620 |
| hauville2024 | 28 | 6 | 1.5 | +0.28 | 0.569 | 1.71 | wet | wet | 0.288 | 0.620 |
| hauville2024 | 28 | 6 | 1.44 | +0.34 | 0.559 | 1.71 | air | air | 0.287 | 0.345 |
| hauville2024 | 28 | 6 | 1.375 | +0.41 | 0.543 | 1.71 | air | air | 0.286 | 0.495 |
| hauville2024 | 28 | 6 | 1.31 | +0.47 | 0.526 | 1.71 | air | air | 0.285 | 0.330 |
| hauville2024 | 28 | 6 | 1.25 | +0.53 | 0.512 | 1.71 | air | air | 0.284 | 0.330 |
| hauville2024 | 28 | 6 | 1 | +0.78 | 0.452 | 1.71 | air | air | 0.279 | 0.325 |
| hauville2024 | 28 | 6 | 0.75 | +1.03 | 0.392 | 1.71 | air | air | 0.274 | 0.315 |
| hauville2024 | 28 | 6 | 0.5 | +1.28 | 0.332 | 1.71 | air | air | 0.267 | 0.300 |
| hauville2024 | 28 | 2 | 2 | -0.22 | 0.336 | 0.87 | wet | wet | 0.142 | 0.385 |
| hauville2024 | 28 | 2 | 1.5 | +0.28 | 0.295 | 0.87 | wet | wet | 0.140 | 0.355 |
| hauville2024 | 28 | 2 | 1 | +0.78 | 0.237 | 0.87 | wet | wet | 0.138 | 0.300 |
| hauville2024 | 28 | 2 | 0.5 | +1.28 | 0.175 | 0.87 | wet | wet | 0.134 | 0.225 |
| bot2025 | 0 | 4 | 0.5 | -0.50 | 0.436 | 1.36 | wet | wet | 0.181 | 0.405 |
| bot2025 | 0 | 4 | 0.25 | -0.25 | 0.380 | 1.36 | wet | wet | 0.156 | 0.335 |
| bot2025 | 20 | 4 | 1.25 | -0.02 | 0.471 | 1.36 | wet | wet | 0.211 | 0.470 |
| bot2025 | 20 | 4 | 1 | +0.23 | 0.414 | 1.36 | wet | wet | 0.208 | 0.420 |
| bot2025 | 20 | 4 | 0.875 | +0.36 | 0.384 | 1.36 | air **(wrong)** | wet | 0.206 | 0.400 |
| bot2025 | 20 | 4 | 0.75 | +0.48 | 0.352 | 1.36 | air | air | 0.204 | 0.220 |
| bot2025 | 30 | 6 | 2 | -0.20 | 0.658 | 1.80 | wet | wet | 0.299 | 0.625 |
| bot2025 | 30 | 6 | 1.5 | +0.30 | 0.573 | 1.80 | wet | wet | 0.292 | 0.600 |
| bot2025 | 30 | 6 | 1.25 | +0.55 | 0.519 | 1.80 | air | air | 0.288 | 0.335 |
| bot2025 | 30 | 6 | 1 | +0.80 | 0.461 | 1.80 | air | air | 0.283 | 0.325 |
| bot2025 | 30 | 4 | 2 | -0.20 | 0.499 | 1.36 | wet | wet | 0.218 | 0.500 |
| bot2025 | 30 | 4 | 1.5 | +0.30 | 0.436 | 1.36 | wet | wet | 0.215 | 0.477 |
| bot2025 | 30 | 4 | 1.25 | +0.55 | 0.396 | 1.36 | air | air | 0.213 | 0.300 |
| bot2025 | 30 | 2 | 1.5 | +0.30 | 0.297 | 0.91 | wet | wet | 0.142 | 0.295 |
| bot2025 | 30 | 2 | 1 | +0.80 | 0.241 | 0.91 | wet | wet | 0.140 | 0.240 |
| bot2025 | 30 | 2 | 0.5 | +1.30 | 0.178 | 0.91 | wet | wet | 0.136 | 0.180 |
| bot2025 | 60 | 6 | 2 | +1.12 | 0.526 | 1.80 | wet | wet | 0.300 | 0.570 |
| bot2025 | 60 | 6 | 1 | +2.12 | 0.388 | 1.80 | wet | wet | 0.289 | 0.440 |
| bot2025 | 60 | 6 | 0.5 | +2.62 | 0.317 | 1.80 | wet | wet | 0.280 | 0.370 |
| bot2025 | 60 | 2 | 1 | +2.12 | 0.201 | 0.91 | wet | wet | 0.142 | 0.210 |
| hauville2024 | 50 | 6 | 2 | +0.91 | 0.536 | 1.71 | wet | wet | 0.297 | 0.585 |
| hauville2024 | 50 | 6 | 1.5 | +1.41 | 0.463 | 1.71 | wet | wet | 0.291 | 0.530 |
| hauville2024 | 50 | 6 | 1 | +1.91 | 0.382 | 1.71 | wet | wet | 0.284 | 0.455 |
| hauville2024 | 50 | 6 | 0.5 | +2.41 | 0.311 | 1.71 | wet | wet | 0.275 | 0.375 |
| hauville2024 | 50 | 2 | 2 | +0.91 | 0.277 | 0.87 | wet | wet | 0.143 | 0.320 |
| hauville2024 | 50 | 2 | 1.5 | +1.41 | 0.240 | 0.87 | wet | wet | 0.142 | 0.290 |
| hauville2024 | 50 | 2 | 1 | +1.91 | 0.198 | 0.87 | wet | wet | 0.140 | 0.245 |
| hauville2024 | 50 | 2 | 0.5 | +2.41 | 0.162 | 0.87 | wet | wet | 0.138 | 0.195 |
| bot2025 | 30 | 6 | 1.25 | +0.55 | 0.519 | 1.80 | air **(wrong)** | wet | 0.288 | 0.570 |
| binns2008 | 30 | 14 | 1.046 | +0.04 | 0.762 | 1.38 | wet **(wrong)** | air | 0.442 | - |

| Rule | Right | Air too early | Start missed |
|---|---|---|---|
| **Rule of a flight** | **41** | 2 | 1 |
| Never air | 32 | 0 | 12 |

- **Check 4 is passed, but it is not a test of the limits: they were fitted to these points.** It tests
  that a flight uses them as the fit did. The first two definitions of the chord gave 37 and 38.
  The height of the tip is in the largest chord of the foil, as in the
  two papers (chord at the centre of the wing).
- Two points (30 degrees, h/c 1.5, 6 and 4 degrees) have the tip at 0.30 chord, on the limit. The highest
  corner of the lattice, which the rule reads, is at 0.283 (output of `foils`), so they are wet.
  If they started, 39 would be right.
- `bot2025` at 30 degrees, 6 degrees, h/c 1.25 was wet in one run and ventilated in another one. No rule can be
  right for both.
- The missed start is `binns2008`: the tip was only 5 mm out of the water.
- All points but one are at 7 m/s. **The change of the limit with speed is not tested on a wing.** The two
  angles of the tests nearest to the limit are 2 and 4 degrees, so its value is known to about 2 degrees.
- **Lift with air:** 11 points have air and a lift in the test. The model is low for all of them, by 0.016 to 0.209.
  9 are within 0.06. The two worst (h/c 1.375, and 30 degrees with 4 degrees) have air on only a part of the
  half in the test. The model has no partial state.
- The wings have the section NACA 2413 in place of H105, and `bot2025` has a straight wing in place of
  drooped tips. The 2413 is 13 % thick, so it has the limit at 0 of section 1. With no limit 8 of
  the 11 are within 0.06, low by 0.035 to 0.221.

## 3. The start and the return of a strut

### Scores (`scores`)

The rows are in `tests/data/ventilation/starts_returns.json`: measured angles and speeds, and calculated
wet loads (those of the NACA 4412 were corrected on 2026-12-27). A start is right when the rule is wet at the
measured angle / 1.25 and ventilated at the angle x 1.25. A return is the same with `Fn_h`. Late: the rule
changes after the test. The factor 1.25 is a choice.

| Start | Points | Right | Late | Early | Wet points that it ventilates |
|---|---|---|---|---|---|
| **All** | 495 | **284** | 181 | 30 | 7 of 178 |
| Small smooth models | 232 | 160 | 51 | 21 | 0 of 26 |
| Low `sigma_v` | 122 | 78 | 36 | 8 | 7 of 22 |
| Rough models | 110 | 30 | **80** | 0 | none measured |
| Waves | 25 | 16 | 8 | 1 | 0 of 4 |
| Inclined foil (`fridsma1963`) | 6 | 0 | 6 | 0 | none measured |
| Steady points of other tests | 0 | - | - | - | 0 of 126 |

| Return | Points | Right | Late | Early | Ventilated points that it makes wet |
|---|---|---|---|---|---|
| **All** | 255 | **124** | 70 | 61 | 20 of 139 |
| `breslin1959` | 104 | 42 | 53 | 9 | none measured |
| `harwood2016` | 87 | 44 | 0 | 43 | 16 of 121 |
| `swales1974` | 40 | 31 | 2 | 7 | none measured |
| `rothblum1977` | 11 | 7 | 3 | 1 | none measured |
| `rothblum1976`, `Fn_h` above 10 | 7 | 0 | 7 | 0 | 4 of 8 |
| `fridsma1963` | 5 | 0 | 5 | 0 | none measured |
| `young2023b` | 1 | 0 | 0 | 1 | none measured |
| `rothblum1969` | 0 | - | - | - | 0 of 10 |

- **21 degrees and 28 degrees x `sigma_v` are a fit to these starts**, chosen after the data was seen. With each
  source counted one time, the score of the angle limit is 0.71, and 0.66 for a source that was not in the fit
  (design, section 4).
- The return is eq. 4.5 of `harwood2016` as printed, with no fit. That source is also in the rows.
- **It fails at `Fn_h` above 10**: no return of `rothblum1976` is right.
- The start of `harwood2016` is late for all 7 points.

### The loop (`loop`)

The median of the measured angles within 15 % of `Fn_h`, with no rough model and no waves, beside the
rule with the calculated load. The number of points is in brackets: many are only one or two.

| Source, section | h/c | Fn_h | Start, deg (points) | Return, deg (points) | Return / start | Rule: start | Rule: return |
|---|---|---|---|---|---|---|---|
| breslin1959, NACA 4412 | 1 | 3 | 26.2 (2) | 8.2 (2) | 0.31 | 21.0 | below 0 |
| breslin1959, NACA 4412 | 2 | 1.7 | 23.0 (5) | 13.0 (2) | 0.57 | 21.0 | 3.8 |
| breslin1959, NACA 4412 | 2 | 4 | 21.9 (2) | 1.0 (1) | 0.05 | 21.0 | below 0 |
| breslin1959, arc 12 % | 1 | 3 | 19.1 (1) | 4.5 (1) | 0.24 | 21.0 | 3.2 |
| breslin1959, arc 12 % | 2 | 1.7 | 22.1 (8) | 15.8 (3) | 0.71 | 21.0 | 8.8 |
| breslin1959, arc 12 % | 2 | 3 | 19.1 (2) | 7.4 (1) | 0.39 | 21.0 | 2.8 |
| swales1974, NACA 0012 | 2 | 2 | 15.7 (2) | 5.4 (2) | 0.34 | 21.0 | 6.3 |
| swales1974, blunt biogive | 2 | 2 | 17.1 (6) | 5.1 (6) | 0.30 | 21.0 | 6.3 |
| rothblum1977, NACA 0012 | 2 | 3 | 20.5 (2) | 4.6 (2) | 0.22 | 21.0 | 2.8 |
| rothblum1976, NACA 16-012 | 1 | 11.9 | 10.0 (8) | 6.0 (5) | 0.60 | 13.2 | 0.2 |

- The air stays down to a much smaller angle than the start, in the tests and in the rule. In the 55
  pairs of the evidence the return is at 0.34 of the start angle (median; 0.03 to 0.92; design, section 1).
- **The rule returns too late in 8 of these 10 rows**: it keeps the air to a smaller angle than the test. A
  cambered strut (4412) at `Fn_h` 3 and 4 keeps its air at 0 degrees, because its load there is not 0.
- `rothblum1976`: all returns are from a strut with a hinge that lets air in.
- The rule always has a loop: start angle / return angle is 1.21 or more for a load that goes with the sine
  of the angle (`test_there_is_a_loop_at_each_speed`).

## 4. The wet load against the tests (`wet`)

The return reads the calculated wet load, and so does the limit `Fn_h > 1.1 F_r` of the start. The points
are in `tests/data/ventilation/wet_loads.json`. Steady solve, thin-section lift. A flight uses section
tables, and this is not tested here. Model / test - 1:

| Data | Points | Mean | Lowest | Highest |
|---|---|---|---|---|
| `harwood2016` figs 31 to 33, semi-ogive 10 % | 93 | -33 % | -62 % | -11 % |
| `harwood2016` fig. 27, the same strut at the return | 82 | -46 % | -79 % | -13 % |
| `harwood2016` fig. 16, one start | 1 | -24 % | | |
| `breslin1959` fig. 12, NACA 4412 | 86 | -24 % | -48 % | -3 % |
| `breslin1959` fig. 12, arc 12 % | 64 | +18 % | +1 % | +65 % |
| `aguiarferreira2026`, semi-ogive 10 %, at the start | 12 | -40 % | -60 % | -21 % |
| `aguiarferreira2026`, NACA 0010-34, at the start | 13 | -30 % | -54 % | -10 % |
| `rothblum1969` fig. 22, biogive 12 % | 6 | -4 % | -5 % | 0 % |
| **All of these** | 357 | -25 % | **-79 %** | **+65 %** |
| `rothblum1969` fig. 10, biogive 12 %, with cavitation | 5 | +131 % | +47 % | **+265 %** |

- **With cavitation the model is much too high**: +47, +94, +111, +136 and +265 %. A vapour cavity decreases
  the load before the start, and the model does not have it. Two of the five loads are below 0.08.
- The points of `breslin1959` are read on the same few curves, so they are not independent. The angles of
  `harwood2016` fig. 27 were taken from the load, with an error of 1.5 degrees.
- 37 points have a load of 0.08 or below or an angle of 2 degrees or below. A ratio says little there: model
  minus test is -0.065 to +0.049 (`wet`).
- **Of the 493 rows of the evidence, 94 are not used:** 67 are past the last measured angle of `breslin1959`
  fig. 12, 14 are a strut with an end plate whose load was not measured, 11 are the lift of a section of an
  inclined foil (`fridsma1963`), and 2 have a negative angle.
- **The load is 25 to 46 % low for most data, and worst for a small depth**: at 0.5 chord -46 % and -69 % for
  `harwood2016`, at 1.5 chords -25 % and -28 %.
- `F_r` goes with `C^-0.5`. A load that is 30 % low gives an `F_r` that is 20 % high, and 46 % low gives
  36 % high: an early return.
- The 17.5 % strut (`thick`): model 0.339 and 0.526 at 9.2 and 14.5 degrees, test 0.36 and 0.52 (by eye).

**The calculated wet load does not change with `Fn_h`.** `harwood2016`, 0.5 chord deep, 15 degrees, with the
return speed of eq. 4.5 for each load:

| Fn_h | Test | Model | Return `Fn_h`, load of the test | Return `Fn_h`, load of the model |
|---|---|---|---|---|
| 1.5 | 0.359 | 0.157 | 0.89 | 1.35 |
| 2 | 0.293 | 0.157 | 0.99 | 1.35 |
| 3 | 0.271 | 0.157 | 1.03 | 1.35 |
| 4 | 0.265 | 0.157 | 1.04 | 1.35 |

Here the model returns at an `Fn_h` that is 30 to 50 % too high: too early. 30 % comes from a load that is 41 %
low also at `Fn_h` 4. The rest, up to 50 %, comes from the speed: the measured load is higher at a low
speed, where the return occurs, and the model does not have this.

## 5. The solver

### Time step and strips (`steps`)

A strut at 25 degrees, 2 chords deep, `Fn_h` 4, in a march of the reference engine with section tables. Air on
all strips from 5 chords of travel; the change takes 3.5 chords, with the shape `s^2 (3 - 2 s)` (choice).

| Section | Case | Wet | With air, at 25 chords | Change | Largest change in the march, of the wet load |
|---|---|---|---|---|---|
| 0012 | dt = c / (6 U), 20 strips | 0.8554 | 0.2253 | | |
| 0012 | half the time step | 0.8580 | 0.2255 | +0.12 % | 2.65 %, at 8.50 chords |
| 0012 | 40 strips | 0.8559 | 0.2256 | +0.14 % | 0.06 % |
| 4412 | dt = c / (6 U), 20 strips | 0.9804 | 0.3651 | | |
| 4412 | half the time step | 0.9847 | 0.3659 | +0.21 % | 2.14 %, at 8.50 chords |
| 4412 | 40 strips | 0.9809 | 0.3655 | +0.10 % | 0.06 % |

- At 25 chords, half the time step or two times the strips change the load by 0.21 % or less. From 9 chords
  the difference is 0.20 % of the wet load or less (0.8 % of the load with air, 0012). During the change it is
  2.65 % of the wet load or less (limit 5 %). With a straight change it was 5.38 %, a fail.
- **While the air arrives the load has a dip.** At about 8 chords the 0012 has 0.113 against a final 0.225,
  and the 4412 has 0.263 against 0.365: 13 % and 10 % of the wet load.
  The dip does not depend on the time step: it is the same
  with half the step. Its probable cause is the unsteady force of the circulation that falls.
  **No test confirms the dip.** The time and the shape of the change are choices.

### Choking

`elata1967` eq. 23 is tested by hand in `tests/sim/test_ventilation.py`. The tests of the source have `C_CH`
from 0.8 to 2.9. Our boats are outside, on the side where the cavity stays: POC front foil 0.35
(closes below `Fn_h` 2.97), POC elevator 0.07 (1.31), SiFly main foil 0.13 (1.82). These values are of
2025-12-25, at the trim, and were not measured again. MiniPOC: not measured.

### Engines, `"off"` and step time

| Check | Result | Source |
|---|---|---|
| Warp against the reference engine, with ventilation | In the band `RUN_BAND` of the tests | `test_the_two_engines_fly_the_same_ventilation` |
| `"on"` with no start | Bit-equal to `"off"` | `test_a_flight_with_no_start_is_the_flight_with_no_rule` |
| Slip up and down at `Fn_h` 2.5 and 4 | One start at 21.14 degrees, one return at 2.01 and 0.60 degrees | `test_slip_up_and_down_gives_one_start_and_one_return` |
| Time of the rule, MiniPOC, calm / sea, joints still | 0.27 / 0.43 ms of 3.5 / 6.4 ms (7.8 / 6.8 %) | measured with commit 56998985 |
| The same with joints that move | 0.34 / 0.50 ms of 3.6 / 6.4 ms (9.5 / 7.9 %) | the same |
| First step with air, reference boat | 4.7 ms; the next steps 4.2 ms | measured with commit 4b067ed2 |

While a part has air the wet flow marches too, so a step takes about two times longer (reference
boat: 3.77 ms against 1.90 ms, commit f26fbbb4).

## 6. The boats in a turn and in a sea

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store> pixi run python scripts/ventilation_flights.py \
        fly --vessel minipoc --folder <folder> --pycontrol <pycontrol checkout> [--slip]
    pixi run python scripts/ventilation_flights.py report --folder <folder>

FS2: branch `hs3-contract`, commit b4f51e12. It imports `PlannedWater`, for all three boats. If the pycontrol of
the FS2 environment does not have it, the controller does not start: give a checkout of the pycontrol branch
`wave-input` (commit b33ab5d) with `--pycontrol`, and the FS2 process imports that one.

Flights of 24 s with the FS2 controllers on the true state (`lqi` for the MiniPOC and the POC, `tracking` for
the SiFly), each with `"off"` and with `"on"`. All values are choices, with no source. The sea is JONSWAP from
starboard, seed 1.

| Boat | Speed | Turn, calm water | Sea |
|---|---|---|---|
| MiniPOC | 6 m/s | 30 deg/s | 0.25 m, 3 s |
| POC | 25 kt | 8 deg/s | 0.50 m, 4 s |
| SiFly | 6 m/s | 45 deg/s | 0.10 m, 3 s |

The case `slip` (MiniPOC, calm water): a side force of 1400 N from 2.0 to 2.5 s, 0.1 m above the body origin.
**This is 2.6 times the weight of the boat, so it is not a load of a normal flight.** It was chosen by tries:
1200 N at the same place gives no start (largest `start_ratio` of a strut 0.94, a flight of 12 s).

### Result

| Boat | Case | Starts / returns | Largest slip, deg | Largest roll, deg | Struts: `start_ratio` | Struts: `stay_ratio` | Struts: time with `stay_ratio` above 1, s | Foils: `start_ratio` | Foils: `stay_ratio` |
|---|---|---|---|---|---|---|---|---|---|
| MiniPOC | turn | 0 / 0 | 2.8 | 11.3 | 0.07 | 1.27 | 0 to 20.4 | 0.70 | 2.26 |
| MiniPOC | sea | 0 / 0 | 2.8 | 6.6 | 0.25 | 3.37 | 1.9 to 15.4 | 1.63 | 5.46 |
| POC | turn | 0 / 0 | 3.9 | 10.2 | 0.05 | 2.28 | 0 to 9.0 | 1.16 | 3.86 |
| POC | sea | 0 / 0 | 0.7 | 0.8 | 0.12 | 1.94 | 0.2 to 7.7 | 1.20 | 4.02 |
| SiFly | turn | 0 / 0 | 2.6 | 26.2 | 0.01 | 0.20 | 0 | 0.65 | 2.11 |
| SiFly | sea | 0 / 0 | 1.0 | 3.0 | 0.02 | 0.37 | 0 | 0.66 | 2.14 |
| MiniPOC | slip | **4 / 4** | 17.4 | 13.1 | 1.40 | 7.17 | 0.7 to 22.0 | 4.18 | 14.92 |

The ratios are the largest of all struts or foil parts. The time is that of the strut with the shortest and
of the strut with the longest time. **`stay_ratio` of a strut is for the angle of that step**: it goes with the
square root of the load, so a larger angle gives a larger value. A value below 1 at a small angle does not say that
the strut is safe at a larger one.

- **No turn and no sea starts ventilation.** Each step of these six flights is bit-equal with `"on"` and `"off"`
  (motion, side force and lift).
- The largest angle at a strut is 0.25 of the limit: 5.2 degrees of 21 (MiniPOC, sea, 8.8 s).
- **On the MiniPOC and the POC air can stay on a strut for a large part of the flight.** If something starts it,
  for example a rough surface, it can stay. On the
  SiFly `stay_ratio` of the mast is 0.37 at most, but its angle is below 1 degree in these flights.
- **On the SiFly mast air can stay from about 2.2 degrees.** This is where the rule gives `stay_ratio` 1:

  | Condition, 6 m/s, mast 16 % thick | Depth of the lower end, m | Air can stay above, deg |
  |---|---|---|
  | Trim, height 0.200 m | 0.559 | 2.2 |
  | Turn, height 0.181 m, roll 26 degrees | 0.498 | 1.9 to 2.1 (the two sides) |
  | Lowest height in the sea, 0.161 m | 0.598 | 2.4 |
  | Largest height in the sea, 0.224 m | 0.535 | 2.2 |

  The load is that of a steady solve of the whole boat in calm water, with section tables. The thickness is not in
  the limit. The start needs 21 degrees, so between about 2 and 21 degrees a rough surface or a wave can
  start air that stays.
- Foils of the MiniPOC and the POC have an angle above their start limit (`start_ratio` 1.16 to 1.63), but they
  stay wet: they have no air path. If a strut gets air, its foil can get it too, as in the case `slip`.

### The case `slip`

| Time, s | Event |
|---|---|
| 2.340, 2.355 | Air on the starboard, then the port front strut, at 21 degrees |
| 2.380, 2.395 | Air on the middle, then the port half of the front foil, from the struts |
| 2.500 | The push stops |
| 2.645 | The port strut is out of the water: it and its foil half return |
| 2.700 | The starboard strut returns (`Fn_h` 4.68, limit 5.39), and the middle of the foil |

Side force and lift are the sums over all strips. "On" / "off":

| Time, s | Speed, m/s | Side force, N | Lift, N | Roll, deg | Pitch, deg | Height, m | Turn rate, deg/s |
|---|---|---|---|---|---|---|---|
| 2.25 | 7.0 / 7.0 | -785 / -785 | 539 / 539 | 0.1 / 0.1 | -0.8 / -0.8 | 0.100 / 0.100 | 55 / 55 |
| 2.35 | 7.6 / 7.6 | -721 / -821 | 484 / 511 | 1.6 / 1.6 | -0.8 / -0.8 | 0.115 / 0.115 | 60 / 59 |
| 2.40 | 7.9 / 7.9 | -294 / -825 | 365 / 510 | 1.3 / 2.3 | -1.0 / -0.8 | 0.124 / 0.123 | 85 / 61 |
| 2.50 | 8.3 / 8.3 | -331 / -839 | 389 / 514 | -3.8 / 3.9 | -3.9 / -1.2 | 0.137 / 0.137 | 157 / 61 |
| 2.70 | 8.3 / 8.1 | -408 / -219 | 844 / 420 | -4.6 / 6.9 | -11.4 / -3.3 | 0.116 / 0.163 | -10 / 1 |
| 3.15 | 6.0 / 7.1 | -80 / -149 | -8 / 508 | 11.2 / 10.7 | -10.8 / -5.7 | 0.030 / 0.113 | -7 / -10 |
| 5.00 | 5.4 / 5.2 | -87 / -59 | 423 / 481 | 12.5 / 5.7 | -4.9 / -6.7 | 0.077 / 0.097 | -2 / -2 |
| 12.00 | 6.0 / 6.0 | -2 / -1 | 513 / 513 | 0.1 / 0.1 | -3.7 / -3.5 | 0.118 / 0.116 | 0 / 0 |

The largest losses against `"off"` at the same time, while a strut has air and the push is on (2.340 to 2.500 s):

| | Time | After the start | "On" / "off", N | Loss |
|---|---|---|---|---|
| Side force | 2.380 s | 0.040 s | -194 / -823 | 76 % |
| Lift | 2.430 s | 0.090 s | 7 / 505 | 99 % |

- **For a short time all lift is gone.** At 2.475 s the lift is 44 % smaller and the side force 56 %.
- After the push the side force changes its sign for a short time (56 N against -456 at 2.545 s). There the slip is 4.4
  against 10.4 degrees, so this is not a loss from the air alone.
- **Also during the push the two flights do not have the same motion.** At 2.430 s the turn rate is 105 against
  62 deg/s and the roll 0.4 against 2.8 degrees, with nearly the same slip (17.0 and 16.0 degrees).
- The boat turns at up to 163 deg/s (62 with `"off"`), pitches to -13.4 degrees (-6.7) and goes down to a
  height of 0.029 m (0.065).
- **The boat comes back.** Roll and slip stay within 1 degree and the height within 10 mm of the end values
  from 11.8 s (11.1 s with `"off"`).
- This depends on the push. 1600 N at the same place gives 10 starts and a slip of 46 degrees (17 with `"off"`),
  and the boat also comes back. 1400 N at the body origin, 0.1 m lower, gives 13 starts and a slip of 51 degrees
  with `"on"`, and of 50 degrees with `"off"`: that loss of control is not from the air. At 12 s the boat is back with
  `"on"` and not steady with `"off"`.

### Against the old settings

The flights with `"severe"` and `"mild"` were of 2025-12-25, with the same boats, turns and seas.

- `"severe"`: the MiniPOC started in the sea at 8.80 s, with a strut load 2 % above the old limit. It had 14
  starts and 3 returns, and did not come back in 24 s. With `"on"` the same strut has 5.2 degrees of 21 there and
  stays wet. The start of a strut now needs a much larger angle.
- `"mild"` had no start in these cases, as `"on"`.
- The old ratios were a load over a limit. `start_ratio` is an angle over a limit. Do not compare the values.

### What this says about a real boat

- It says that a **clean, smooth** strut is far from its start limit in these turns and seas: a factor of 4 or
  more. The scatter of the measured starts of smooth struts is a factor of 1.24.
- It does **not** say that a real boat stays wet. The model has no rough surface, no damage and no disturbance by a
  wave. Coarse sand started at 5 to 8 degrees in the tests, and the MiniPOC gets 5.2 degrees in this sea.
- It is one sea with one seed, 24 s, one speed for each boat, and a controller that reads the true state.
- The case `slip` shows that a start, the loss of force and a return work in a flight with a controller. **It is
  not a test of the size of the loss or of the return of a real boat**: the struts are 16 to 18 % thick, and
  there the load with air has one test (section 1).

## 7. Limits

| Limit | Effect |
|---|---|
| Rough, damaged or fouled surface | Starts earlier than the model: 0.25 mm grains on a chord of 0.10 m at 5 to 8 degrees above 6 m/s, 0.05 mm grains at 18 degrees at 6 m/s. No test on a rough chord above 0.13 m |
| Scatter of smooth struts | A factor of 1.24 on the start angle (one standard deviation) |
| Return | A factor of 1.5 on `Fn_h`. Above `Fn_h` 10 the formula fails |
| Waves | A start in waves was measured 2 to 7 degrees earlier. The rule reads the angle and the depth in the wave, not its disturbance |
| Tip vortex of a submerged tip | Can bring air (`brentjes1964`, `binns2017`). Not in the model: its three starts are missed and are not in the 44 |
| Aft foil | Its angle has no downwash of the front foil, so its start is early |
| Chord of `Fr_c` at a foil tip | A flight has the mean chord of the half, the tests have the chord at the centre. At 7 m/s the start limit of the elliptic wing is 4.75 degrees, not 5.14 (about 7 % low), and that of the tapered wing 4.51 (12 % low). So the start is early. No point of the 44 changes |
| One state for a whole strut or foil half | It starts and returns as a whole. A partly ventilated half does not exist in the model: the two worst lift points of section 2 come from this |
| Air on all strips at the same time | In a flight the air does not go from the surface down |
| Wet load | -79 to +65 % against the tests, to +265 % with cavitation (section 4) |
| Wet load and speed | The calculated load does not change with `Fn_h`. `harwood2016` measured 0.359 at `Fn_h` 1.5 and 0.265 at 4 (0.5 chord, 15 degrees). The model has 0.157, so the return is too early there: `Fn_h` 1.35 in place of 0.89 to 1.04. `breslin1959` (conclusion 13): above `U / sqrt(g c)` = 2, with the chord, the wet coefficient does not change with the speed any more; this limit changes a little with the depth |
| Free lower end of the tests | The struts of the tests have a free lower end. For such a strut `hydrofoilhandbook1954vol2` eq. 7.7 adds `sin^2(psi) cos(psi)` to the side force coefficient: 0.065 at 15 degrees (the book assumes its size, and finds close agreement with towing tank tests of struts with a free end, fig. 7.4). For a strut that carries a foil it adds nothing. The model has no such term, and it needs none for the boats: each of their struts carries a foil. Tried on the 357 points of section 4, outside the solver, with the angle from zero load: model / test - 1 goes from -25 % to -9 % in the mean and the rms error of the coefficient from 0.234 to 0.166; at `Fn_h` 3 or more from -15 % to +4 % and from 0.143 to 0.072. It does not explain all: the two 12 % sections of `breslin1959` and `rothblum1969` get worse (+18 % to +36 %, -4 % to +9 %), `harwood2016` at 0.5 chord is about 1.6 times the model already at 7.5 to 10 degrees, where the term is small, and below `Fn_h` 1.5 -20 % stays. No strut with a foil is in the data |
| Moments | With air the centre of pressure moves aft. The model changes only the lift |
| Cavitation | Only through `sigma_v` in the start limit |

The values of the first five rows are from the design, section 7, and its evidence.
**Read `stay_ratio` of `outputs.ventilation` too.** Above 1 air can stay if something starts it, for example a
rough surface or a wave. `start_ratio` below 1 does not say that the boat is safe.

## 8. Not checked

- The load with air of a section thicker than 12 % below 9 degrees, and of the sections of our boats.
- A start on a real boat, and on a rough chord above 0.13 m.
- A strut with its foil. `faltinsen2005` fig. 6.60 shows a loss of about 50 % of the side force, but the book
  gives no dimensions. That air goes to the half on the side of the air is an assumption.
- The return of a foil tip: 10 / `Fr_c` degrees is a fit to `fridsma1963` with no other source.
- The start of a foil from its strut: the factor 1.1 has no source.
- No tip starts above 45 degrees of heel (choice). There is no test between 30 and 50 degrees.
- The time of the change, 3.5 chords (choice), against a record of a test, and its shape.
- The wet load of a flight (section tables) against the wet loads of section 4.
