# Ventilation: the checks

2026-12-27. Design: `docs/superpowers/specs/2026-12-26-ventilation-one-setting-design.md`, section 8.
The start at a tip near the surface and the air that the user starts (sections 2, 5 and 7):
`docs/superpowers/specs/2026-12-27-near-surface-tip-ventilation-design.md` ("the design of the near tip").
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
| 4. Start of a foil tip, the rule of a flight | 38 of 44 | 42 of 44 | pass, but fitted to these points, and after two changes (below) |
| Start at a tip near the surface, 59 points | none | 53 of 59 | the 45 points of T-foils that stayed wet: no start. The limits were fitted to these points |
| The MiniPOC event (section 7) | report | in part | the law gives no start in the held turn. Air on the whole port elevator, started by the user, affects the turn strongly in 0.7 to 0.9 s; then the front foil gets air too, and the turn is lost after 1.0 s. If the rudder had air on the boat: not shown |
| 7. Half the time step, two times the strips: the load after the change | 5 % | 0.21 % | pass |
| 7. The same during the change | 5 % | 2.7 % | pass; it failed first with 5.4 % (below) |
| 9. Wet load against the tests, 357 points | report | -79 to +65 % | bad |
| 9. The same with 5 points that have cavitation | report | -79 to +265 % | bad |

- **Two checks passed only after the model was changed, with the test results known.**
  - Half the time step, during the change: with a straight change the load differed by 5.38 % (0012) and
    4.30 % (4412), so the check failed. The shape was then changed to `s^2 (3 - 2 s)`: 2.65 % and 2.14 %.
  - Foil tips: 37 of 44 with the height in the chord of the tip strip (failed), 38 with the mean chord of the
    half, 41 with the largest chord (42 with the later rule of a near tip). The
    definition was changed after the data was seen.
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
| hauville2024 | 28 | 6 | 2 | -0.22 | 0.651 | 0.90 | wet | wet | 0.296 | 0.645 |
| hauville2024 | 28 | 6 | 1.75 | +0.03 | 0.624 | 0.90 | wet | wet | 0.292 | 0.620 |
| hauville2024 | 28 | 6 | 1.5 | +0.28 | 0.569 | 0.90 | wet | wet | 0.288 | 0.620 |
| hauville2024 | 28 | 6 | 1.44 | +0.34 | 0.559 | 1.71 | air | air | 0.287 | 0.345 |
| hauville2024 | 28 | 6 | 1.375 | +0.41 | 0.543 | 1.71 | air | air | 0.286 | 0.495 |
| hauville2024 | 28 | 6 | 1.31 | +0.47 | 0.526 | 1.71 | air | air | 0.285 | 0.330 |
| hauville2024 | 28 | 6 | 1.25 | +0.53 | 0.512 | 1.71 | air | air | 0.284 | 0.330 |
| hauville2024 | 28 | 6 | 1 | +0.78 | 0.452 | 1.71 | air | air | 0.279 | 0.325 |
| hauville2024 | 28 | 6 | 0.75 | +1.03 | 0.392 | 1.71 | air | air | 0.274 | 0.315 |
| hauville2024 | 28 | 6 | 0.5 | +1.28 | 0.332 | 1.71 | air | air | 0.267 | 0.300 |
| hauville2024 | 28 | 2 | 2 | -0.22 | 0.336 | 0.87 | wet | wet | 0.142 | 0.385 |
| hauville2024 | 28 | 2 | 1.5 | +0.28 | 0.295 | 0.46 | wet | wet | 0.140 | 0.355 |
| hauville2024 | 28 | 2 | 1 | +0.78 | 0.237 | 0.87 | wet | wet | 0.138 | 0.300 |
| hauville2024 | 28 | 2 | 0.5 | +1.28 | 0.175 | 0.87 | wet | wet | 0.134 | 0.225 |
| bot2025 | 0 | 4 | 0.5 | -0.50 | 0.436 | 1.36 | wet | wet | 0.181 | 0.405 |
| bot2025 | 0 | 4 | 0.25 | -0.25 | 0.380 | 1.36 | wet | wet | 0.156 | 0.335 |
| bot2025 | 20 | 4 | 1.25 | -0.02 | 0.471 | 0.68 | wet | wet | 0.211 | 0.470 |
| bot2025 | 20 | 4 | 1 | +0.23 | 0.414 | 0.68 | wet | wet | 0.208 | 0.420 |
| bot2025 | 20 | 4 | 0.875 | +0.36 | 0.384 | 1.36 | air **(wrong)** | wet | 0.206 | 0.400 |
| bot2025 | 20 | 4 | 0.75 | +0.48 | 0.352 | 1.36 | air | air | 0.204 | 0.220 |
| bot2025 | 30 | 6 | 2 | -0.20 | 0.658 | 0.90 | wet | wet | 0.299 | 0.625 |
| bot2025 | 30 | 6 | 1.5 | +0.30 | 0.573 | 0.90 | wet | wet | 0.292 | 0.600 |
| bot2025 | 30 | 6 | 1.25 | +0.55 | 0.519 | 1.80 | air | air | 0.288 | 0.335 |
| bot2025 | 30 | 6 | 1 | +0.80 | 0.461 | 1.80 | air | air | 0.283 | 0.325 |
| bot2025 | 30 | 4 | 2 | -0.20 | 0.499 | 0.68 | wet | wet | 0.218 | 0.500 |
| bot2025 | 30 | 4 | 1.5 | +0.30 | 0.436 | 0.68 | wet | wet | 0.215 | 0.477 |
| bot2025 | 30 | 4 | 1.25 | +0.55 | 0.396 | 1.36 | air | air | 0.213 | 0.300 |
| bot2025 | 30 | 2 | 1.5 | +0.30 | 0.297 | 0.46 | wet | wet | 0.142 | 0.295 |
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
| binns2008 | 30 | 14 | 1.046 | +0.04 | 0.762 | 1.56 | air | air | 0.442 | - |

| Rule | Right | Air too early | Start missed |
|---|---|---|---|
| **Rule of a flight** | **42** | 2 | 0 |
| The same with no rule of a near tip | 41 | 2 | 1 |
| Never air | 32 | 0 | 12 |

- **Check 4 is passed, but it is not a test of the limits: they were fitted to these points.** It tests
  that a flight uses them as the fit did. The first two definitions of the chord gave 37 and 38.
  The height of the tip is in the largest chord of the foil, as in the
  two papers (chord at the centre of the wing).
- Two points (30 degrees, h/c 1.5, 6 and 4 degrees) have the tip at 0.30 chord, on the limit. The highest
  corner of the lattice, which the rule reads, is at 0.283 (output of `foils`), so they are wet.
  If they started, 40 would be right.
- `bot2025` at 30 degrees, 6 degrees, h/c 1.25 was wet in one run and ventilated in another one. No rule can be
  right for both.
- The start of `binns2008` has its tip only 5 mm out of the water. The first rule missed it; the rule of a
  near tip has it.
- "Angle / limit" of a near tip that is not above 0.3 chord is the angle over 9 degrees.
- All points but one are at 7 m/s. **The change of the limit with speed is not tested on a wing.** The two
  angles of the tests nearest to the limit are 2 and 4 degrees, so its value is known to about 2 degrees.
- **Lift with air:** 11 points have air and a lift in the test. The model is low for all of them, by 0.016 to 0.209.
  9 are within 0.06. The two worst (h/c 1.375, and 30 degrees with 4 degrees) have air on only a part of the
  half in the test. The model has no partial state.
- The wings have the section NACA 2413 in place of H105, and `bot2025` has a straight wing in place of
  drooped tips. The 2413 is 13 % thick, so it has the limit at 0 of section 1. With no limit 8 of
  the 11 are within 0.06, low by 0.035 to 0.221.

### The air of a tip stops at the strut

Air on one half of a foil does not go past the strut to the other half. The sources (design 2026-12-27, air along
the foil):

| Source | Test | Where the air goes |
|---|---|---|
| `hauville2024` | Wing on a mast with a fuselage, heel 28 degrees, 7 m/s | From the tip along the wing to the mast, on the upper half, only with a heel below about 40 degrees |
| `bot2025` | Wing on a mast with a fuselage, heel 20 and 30 degrees, 7 m/s | On the upper half; the photo shows air to the mast and a wet lower half |
| `duncan2023` | T-foil, upright, air from the **strut**, up to 4.5 m/s | Outward from the strut to the tip; the photos show one half only |

The lift of the 11 points with air (output of `foils`; `test_the_lift_of_a_wing_with_air_is_that_of_air_to_the_strut`):

| Air on | Mean error of C_L | RMS error | Nearer to the test |
|---|---|---|---|
| The upper half (the model) | -0.061 | 0.079 | **11 of 11** |
| The whole wing | -0.326 | 0.331 | 0 of 11 |
| The upper half, no limit at 0 | -0.073 | 0.089 | **11 of 11** |
| The whole wing, no limit at 0 | -0.356 | 0.360 | 0 of 11 |

- No source shows air from a tip that goes past a strut, and no source gives the speed of the air along the span.
- These are two wings of one laboratory at one speed. **The two have a fuselage at the joint, which can
  act as a fence. No test has a joint with no fuselage.**
- **The real MiniPOC has a fairing at the joint of the rudder and the elevator** (Denis, 2026-12-27). So it is nearer to the
  tests than its craft file, which has no fairing: there the lowest strip of the rudder covers only about the last 10 % of
  the chord of the elevator. The size and the shape of the fairing are not known here, so it is not shown that it stops the
  air: in `swales1974` the smallest hole in a fence removes its effect.
- Air from a strut is a different case (next part).

### Air of a strut and its foil

A strut with air down to its lower end gives the air to one half of the foil: the half on the side of the strut with the air. A
strut with a fairing at this end (`Strut.faired_ends`) gives none. The design is that of 2026-12-27, air from a strut.

| Source | Test | Air on the foil |
|---|---|---|
| `duncan2023` | T-foil of a Waszp rudder, 4.5 m/s or less | 14 cases, from the strut to the tip; 12 of them with a wire on the strut and a water spray together, to start the air. The photos show one half; the other one is not in the picture |
| `duncan2023`, bulb at the joint | The same | No case. The count of runs with the bulb is not given, nor how many of them had the wire and the spray. So this is not a comparison of equal runs |
| `wetzel1965` | Wedge strut with a blunt base that ends in front of the trailing edge of the foil | The two halves |

- Each strut of the MiniPOC, the POC and the SiFly ends behind the trailing edge of its foil, by 0.39 to 1.43 chords of the foil.
  So none is like the strut of `wetzel1965`.
- **The rule decides if the turn is lost.** Flights with air started by the user on the port rudder at 11 s, 7.5 m/s, 20
  deg/s, 0.28 m, no ballast, one flight for each rule. `--unit rudder_port` gives the first row. The other two are trials
  with a scratch script:

| Air of the rudder goes to | Largest slip, 11 to 13 s, deg | Turn rate, deg/s | Least lift of the port elevator, N | Units with air | |
|---|---|---|---|---|---|
| No half: **the MiniPOC file, with its fairing** | 5.1 | 19.4 to 20.9 | 37 | 1 | turn held |
| One half: the model with no fairing stated | 7.1 | 19.4 to 21.3 | 15 | 2 | turn held |
| The two halves: not in the model | 21.8 | -6.5 to 30.4 | -8 | 10 | turn lost |

- **Only the two rudders of the MiniPOC state a fairing** (Denis, 2026-12-27). It is not known for its front struts, the POC and
  the SiFly.
- That a fairing stops all the air at each speed is a choice. The test had 4.5 m/s or less, the shape of the real fairing is not
  known here, and a small gap can let air pass (`swales1974`).
- The front part of the chord stays wet in the photos. The model has air on the full chord, so it can take too much lift away.
- The flights of sections 6 and 7 before 2026-12-27 have no fairing in the craft file. Those with air on a rudder ("Air on
  the rudder too") are thus for a MiniPOC with no fairing: with the present file its air does not go to the elevator.

### A tip near the surface

A tip under the surface, or less than 0.3 chord out of the water, starts when the two conditions are met (the
design of the near tip, section 3). `Fr_c = U / sqrt(g c)`, `h` is the depth of the tip.

1. Air reaches the tip vortex: `h / c < 0.1 Fr_c C_L`. `reach` is the ratio of the two sides. The constant
   0.1 is a fit to the air seen in the vortex of the T-foil of `ashworthbriggs2018`. The short foil of
   `brentjes1964` has 0.3.
2. The air covers the foil: the angle to the zero-lift line is above 9 degrees, and the heel is below 45
   degrees. The limit is between 8.3 (wet) and 9.8 degrees (air).

Condition 1 alone gives a line of the flight (`ventilation_near`) and no change of the load. The points are in
`tests/data/ventilation/near_tips.json`, and `tests/sim/test_ventilation_limits.py` has the total.

| Source | Foil | Test | Right |
|---|---|---|---|
| `bot2025`, `hauville2024` | T-foils with heel, 6.3 and 8.3 degrees, `Fr_c` 6.3 | wet | 11 of 11 |
| `ashworthbriggs2018` | T-foil, 8 degrees, `Fr_c` 1.9 to 11.2, tip 0.1 to 1.7 chords deep | wet | 34 of 34 |
| `binns2008` | T-foil of a Moth rudder, 14.5 degrees | air | 1 of 1 |
| `brentjes1964` | Aspect ratio 1.33, 9.8 degrees | air | 2 of 6 |
| `ramsen1957` | Plates of aspect ratio 0.25, 7 to 20 degrees | air | 5 of 7 |
| **All** | | | **53 of 59** |

- **No point of a T-foil that stayed wet gets a start (45 of 45).** In 10 of the 34 points of the thesis
  condition 1 is met, so there it is the angle that keeps them wet.
- The six wrong points are missed starts: 4 of the short foil, and 2 at 22 and 24 m/s with 8 and 7 degrees.
  The limit of 9 degrees is for speeds up to about 12 m/s.
- **There are few points, and the limits were fitted to them.** Only one start is of a T-foil. Most values are
  read by eye, and some zero-lift angles and loads are estimates (`about` in the file).
- `wadlin1955a` is not in the 59: its plates stayed wet up to 11 to 13 degrees, so the law starts them too early.
- **All tests are in calm water.** `ashworthbriggs2018` says that sailors report this start at sea at random
  times, and that its tank did not give it. The law predicts no start at a small angle.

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

With the rule of a near tip, MiniPOC, `"on"` (branch `tip-ventilation`, 2026-12-27), nothing else on the GPU. The
median of 200 steps after 30, from the trim at 6 m/s with its command held, two runs that agree within 0.04 ms.
`Plant`: a step of the plant core, whose record reads `Outputs.ventilation`. The sea is that of section 6.

| Case | `advance`, ms | `Plant`, ms | `Plant` with the sensors, ms | p99 of `Plant`, ms | Rule, ms | Against the step of 5 ms |
|---|---|---|---|---|---|---|
| Calm, no air | 3.52 | 3.55 | 3.71 | 3.6 | 0.28 | below |
| Calm, air on one elevator half | 7.18 | 7.19 | 7.35 | 10.3 | 0.34 | **above** |
| Sea, no air | 6.26 | 6.31 | 6.54 | 7.0 | 0.44 | **above** |
| Sea, air on one elevator half | 9.84 | 9.89 | 10.10 | 10.8 | 0.50 | **above** |

- **With air, and in this sea also with no air, the MiniPOC does not fly in real time.** With air it takes 1.4
  times the step in calm water and 2.0 times in the sea.
- The largest single step was 12.0 ms (calm, air).
- At the trim no unit can keep air. For this measurement only, the return limits of a foil half were off, so
  that the air stayed. That the work of a step is then the same is assumed, not measured.
- The plant core with its record adds 0.01 to 0.05 ms.
- The desk was not open here. With the desk open, and its page drawn on the same GPU (ROS plant, `realtime`,
  2026-12-27), from `/diagnostics`:

| Boat | State | Late steps | Mean step, ms | Limit, ms | Real-time factor |
|---|---|---|---|---|---|
| MiniPOC, page not drawn | no air | 456 of 45790 | 3.89 | 5 | 1.00 |
| MiniPOC, page drawn | no air | 41475 of 44282 | 4.85 | 5 | 0.92 |
| MiniPOC, page drawn | air | 4632 of 4632 | 9.35 | 5 | **0.50** |
| MiniPOC, `ventilation:=off`, page drawn for a part | no air | 9464 of 10739 | 4.63 | 5 | 0.95 |
| POC, about 45 s of it with no page | no air | 22 of 10040 | 7.01 | 12.5 | 1.00 |
| POC | air | 4458 of 4458 | 16.64 | 12.5 | **0.72** |

- So with no air the late steps of the MiniPOC come from the page that shares the GPU: they are there with
  `ventilation:=off` too. With air each step is late, and the MiniPOC flies at half speed.

The trim with `"on"` after a trim with `"off"` (`plant.with_ventilation`) is bit-equal in all 31 arrays for the
POC too: 3.9 s with a new solve, 1.2 s with the trim in the store.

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
- The 7 flights with `"on"` were flown again with the rule of a near tip (section 2): each step is bit-equal, and
  no tip is near (`reach` below 1).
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

## 7. An event of the real MiniPOC

**What Denis saw** (the design of the near tip, section 1). In a turn the tip of one elevator was at the surface
or a little under it, and got air at about 7 to 8 m/s. It was clearly the elevator only. The loss of lift disturbed
the turn strongly, and perhaps the rudder lost authority too. The air stopped at about 6 m/s, and the turn also
had to stop. The roll was less than half of the ideal bank. **There is no log. The load condition (ballast), the
roll factor, the turn rate and the height of that day are not known.**

**The law predicts no start for a wet elevator in the held turn**: the angle of the elevator is 2.0 to 2.6 degrees, not 9.
So the user starts the air. **A start by the user is not a prediction of a start.** These flights only show what
the air does after it.

    FCS_SANDBOX2=<FS2 checkout> HS_STORE=<store> pixi run python scripts/ventilation_flights.py \
        fly --vessel minipoc --folder <folder> --pycontrol <pycontrol checkout> \
        --tip [--ballast] [--rudder | --no-air | --unit <name> ...] [--turn 20] [--height <m>] \
        [--start 11] [--hold 2] [--slow <s> [--slow-to 5]]

- Calm water, `"on"`, `lqi` on the true state (FS2 as in section 6), 7.5 m/s. The turn goes to 20 deg/s to
  starboard from 3 to 8 s, so the port elevator is the outer one.
- The roll command is 0.45 of the ideal bank `atan(U r / g)`, thus 6.7 of 14.9 degrees. The `lqi` has no roll
  command of its own in FS2: it holds the bank of its trims, nearly the ideal one. The script gives it the command.
- With no other option the user starts air at 11 s on the outer half of the port elevator, and with `--rudder` 5 ms
  later on the port rudder. At 13 s the turn and the roll command go to 0 and the speed command goes to 6 m/s.
- The height command is one number for the whole flight. It comes from the geometry: at 6.7 degrees of roll, -2.9
  degrees of pitch and the joint angles of the trim, the outer tip is at the surface. This is 0.310 m for the
  controller point (0.311 m with ballast).
- Ballast: 57.54 kg with the centre of gravity at x = 0.769 m, the condition of the MiniPOC simulation with 8 kg. The
  present craft: 55.54 kg, 0.794 m. The controller does not know the ballast.
- The turn rate, the bank, the times and the ramp are choices.

### The tip at the surface: the controller does not hold the turn

| Flight | First air | Start by the user at 11 s | Largest slip, deg | Largest turn rate, deg/s | End |
|---|---|---|---|---|---|
| Present craft, no start by the user | 8.26 s, by the law | - | 20.7 | 72 | roll above 60 degrees at 14.8 s |
| Present craft, elevator | 8.26 s, by the law | refused: it has air | 20.7 | 72 | the same flight, each bit |
| Present craft, elevator and rudder | 8.26 s, by the law | elevator refused, rudder yes | 33.6 | 54 | flown |
| Ballast, no start by the user | 8.00 s, by the law | - | 21.6 | 68 | roll above 60 degrees at 15.1 s |
| Ballast, elevator | 8.00 s, by the law | refused: it has air | 21.6 | 68 | the same flight, each bit |
| Ballast, elevator and rudder | 8.00 s, by the law | elevator refused, rudder yes | 25.1 | 40 | flown |

- **The tip comes to the surface, but the turn is not steady there.** The tip is out of the water, by 1.7 cm at most,
  for 1.3 to 1.5 s before the first air. In this time the slip and the turn rate go away from the command: -12 degrees
  and 29 deg/s at 8.26 s. Then the elevator has more than 9 degrees, and the law starts air on its two halves at 7.6
  m/s. So this start comes after the loss of the turn.
- The air is not the cause: with all start limits off the turn is lost too (below).

Which command loses the turn? Flights of 14 s of the present craft, 7.5 m/s, in which no unit can start (a scratch
script puts all start limits off; its output is kept with the flights):

| Turn, deg/s | Roll command, deg | Height command, m | From 10 s: slip, deg | Outer tip under water, cm | |
|---|---|---|---|---|---|
| 20 | 6.7 | 0.20 | -3.4 | 10.7 to 11.2 | steady |
| 20 | 6.7 | 0.25 | -4.0 to -4.1 | 5.7 to 6.2 | steady |
| 20 | 6.7 | 0.27 | -4.4 to -4.5 | 3.7 to 4.3 | steady |
| 20 | 6.7 | 0.28 | -4.6 to -4.8 | 2.6 to 3.5 | steady |
| 20 | 6.7 | 0.29 | -4.4 to -5.9 | -0.2 to 4.6 | height 0.27 to 0.31 m; it comes back |
| 20 | 6.7 | 0.30 | -53 to 34 | | lost |
| 20 | 6.7 | 0.310, tip at the surface | -48 to -3 | | lost; roll above 60 degrees at 11.5 s |
| 15 | 5.1 | 0.326, tip at the surface | -24 to -9 | | lost; roll above 60 degrees at 11.0 s |
| 10 | 3.4 | 0.342, tip at the surface | -51 to 76 | | lost |
| 20 | 14.9, the ideal bank | 0.20 | -1.2 to -1.4 | 1.4 to 2.8 | steady |
| 20 | 14.9, the ideal bank | 0.226, tip at the surface | -1.0 to -1.4 | -0.6 to 0.2 | **steady** |
| 20 | 14.9, the ideal bank | 0.31 | -60 to 62 | | lost |

- **With the ideal bank the controller holds the tip at the surface.** So a tip at the surface is not enough to lose
  the turn. With 0.45 of this bank the height must be larger to bring the tip to the surface, and there the turn is lost.
  But with the ideal bank and the tip at the surface the port elevator carries only -0.3 to 1.2 N. So that flight does
  not have the load of the event.
- For this set of commands (7.5 m/s, 20 deg/s, 0.45 of the ideal bank) the limit is between 0.28 and 0.30 m.
  This does not name the cause in the boat or in the controller. Two things of the controller can have a part:
  - The script gives only the roll. The `lqi` keeps the control angles and the sway of its trim, which has nearly the
    ideal bank. So with 0.45 of it the reference is not a trim.
  - 20 deg/s is the last turn rate of the `lqi` table. Above it the gains do not change any more. But at 15 and 10
    deg/s the turn is lost too.
- This says that this controller on this model does not fly there. It does not say that the real boat cannot.

### Air in a turn that the controller holds, 0.28 m (added, not in the plan)

The height command is the largest one, in steps of 1 cm, with a steady turn and no air. The flights with air did not
select it. With no air the turn stays steady up to 19 s with the two load conditions: 19.3 to 19.6 deg/s, slip -4.6 to
-4.8 degrees, roll 6.7 to 6.8 degrees. The lift of the port elevator is 39 N, and 47 N with ballast.

**The tip passes near the surface at the end of the ramp**, for about 1 s: it is less than 1 cm under it from 8.2 to
9.1 s (ballast: 8.1 to 9.2 s), with 20 deg/s. The nearest point is 0.65 cm (0.12 chord) at 8.595 s, with `reach` 0.81;
with ballast 0.48 cm (0.09 chord) at 8.605 s, with `reach` 1.29. So with ballast the flight has the line "air can reach
its tip vortex", from 8.33 to 8.90 s. In the steady turn at 11 s the tip is 3.5 to 3.7 cm under water and `reach` is 0.16
to 0.18.

The user starts the air in three ways. The hold is the time from the start to the end of the turn command (2 or 8 s,
choice). At its end the speed command also goes from 7.5 to 6 m/s.

- **A**: outer half of the port elevator, at the time when the tip is nearest to the surface in the flight with no
  air. **B**: the same half at 11 s. **C**: the two halves of the port elevator, the outer one at 11.000 s and the
  inner one at the next step, 11.005 s (a step takes one start). The rudder stays wet in the three.
- "Lost": the turn rate is below 10 or above 30 deg/s in the hold (choice, made before these flights were read).

| Flight | Lift of the port elevator, N: before; after 0.5 s; end of hold | Port rudder, N: the same | In the hold: roll, deg | Turn rate, deg/s | Slip, deg | Height, m | Tip under water, cm | Turn |
|---|---|---|---|---|---|---|---|---|
| A, 2 s | 41; 33; 41 | 1; 4; 1 | 6.7 to 7.9 | 19.3 to 21.3 | -5.0 to -7.5 | 0.30 to 0.33 | -0.3 to 2.2 | not lost in 2 s |
| A, 8 s | 41; 33; 21 | 1; 4; 5 | 5.3 to 7.9 | 17.9 to 21.3 | -4.4 to -7.5 | 0.26 to 0.33 | -0.3 to 7.2 | **held** |
| B, 2 s | 39; 32; 42 | 4; 9; 1 | 5.6 to 7.4 | 18.3 to 22.3 | -4.6 to -7.9 | 0.28 to 0.33 | -0.6 to 4.8 | not lost in 2 s |
| B, 8 s | 39; 32; 21 | 4; 9; 5 | 5.1 to 7.7 | 17.2 to 22.7 | -4.1 to -8.2 | 0.25 to 0.33 | -0.9 to 8.1 | **held** |
| C, 8 s | 39; 0; 54 | 4; 12; 38 | -7.7 to 6.8 | 2 to 20 | -4.6 to -18.1 | 0.28 to 0.43 | 3.5 to 14.9 | **lost** after 1.0 s |
| A, ballast, 2 s | 49; 40; 54 | 1; 5; 0 | 6.5 to 8.0 | 19.1 to 25.4 | -5.2 to -9.9 | 0.30 to 0.34 | -1.9 to 2.3 | it grows at the end |
| A, ballast, 8 s | 49; 40; 72 | 1; 5; 30 | -8.4 to 8.0 | -14 to 31 | -5.2 to -17.9 | 0.30 to 0.42 | -2.0 to 16.8 | **lost** after 2.8 s |
| B, ballast, 2 s | 47; 39; 43 | 5; 10; 0 | 5.3 to 7.8 | 17.9 to 26.2 | -4.6 to -10.1 | 0.28 to 0.35 | -1.9 to 5.3 | it grows at the end |
| B, ballast, 8 s | 47; 39; 68 | 5; 10; 29 | -8.3 to 7.8 | -12 to 33 | -4.6 to -18.9 | 0.28 to 0.42 | -1.9 to 16.8 | **lost** after 2.4 s |
| C, ballast, 8 s | 47; 2; 63 | 5; 15; 37 | -8.5 to 6.7 | 2 to 20 | -4.6 to -17.9 | 0.28 to 0.44 | 3.7 to 15.7 | **lost** after 1.0 s |

| Flight | Air of the port elevator, s | Why it ends, and the speed then | Other units with air |
|---|---|---|---|
| A, 2 s | outer 8.60 to 10.88 | angle below 1.0 degree, 7.3 m/s | none |
| A, 8 s | outer 8.60 to 16.75 | angle below 1.0 degree, 7.4 m/s | none |
| B, 2 s | outer 11.00 to 13.31 | angle below 1.0 degree, 7.2 m/s | none |
| B, 8 s | outer 11.00 to 19.15 | angle below 1.0 degree, 7.4 m/s | none |
| C, 8 s | outer 11.00 to 20.1, inner to 20.6 | in the loss of control, 6.7 and 6.4 m/s | front foil: port half from 11.87 s, starboard half from 15.70 s |
| A, ballast, 2 s | outer 8.61 to 10.51 | out of the water, 7.6 m/s | none |
| A, ballast, 8 s | outer 8.61 to 10.51, by the law again from 11.28; inner by the law from 11.41 | out of the water, 7.6 m/s; the last at 6.5 to 6.7 m/s | front foil: port half from 11.63 s, starboard half from 12.07 s |
| B, ballast, 2 s | outer 11.00 to 12.91 | out of the water, 7.6 m/s | none |
| B, ballast, 8 s | outer 11.00 to 12.91, by the law again from 13.33; inner by the law from 13.49 | out of the water, 7.6 m/s; the last at 6.5 to 6.7 m/s | front foil: port half from 13.70 s, starboard half from 14.13 s |
| C, ballast, 8 s | outer 11.00 to 19.9, inner to 20.2 | in the loss of control, 7.1 and 6.7 m/s | front foil: port half from 11.74 s, starboard half from 15.85 s; starboard elevator 19.83 to 19.89 s |

The four flights with a lost turn end with a roll above 60 degrees, 1.6 to 2.0 s after the end of the turn command. The
rudders and the struts stay wet in all ten.

- **Air on the outer half only, present craft: the turn is disturbed, and the controller gets it back.** The slip, the
  turn rate and the height still grow at 2 s: 22.3 deg/s, -7.9 degrees, 0.330 m and the tip 0.6 cm out at 13.0 s in B.
  Then they fall, and 5 to 6 s after the start the turn is steady again, with 21 to 24 N on the elevator.
- **The same air with ballast: the turn is lost.** At 13.0 s in B it has 26.2 deg/s, -10.1 degrees, 0.347 m and the tip
  1.9 cm out. The outer half comes out of the water and the user's air ends. The slip grows on, and at 13.3 s
  (A: 11.3 s) the angle passes 9 degrees and the law starts air on the two halves, at 7.7 m/s. The flights of 2 s
  ended the turn just before this.
- **Air on the whole port elevator affects the turn strongly, before any other unit has air.** The elevator has no lift
  after 0.1 s. From 11.00 to 11.87 s (present craft) the roll goes from 6.8 to -1.3 degrees, the height from 0.277 to
  0.430 m and the slip from -4.6 to -9.0 degrees; the turn rate is still 19.5 deg/s. With ballast, to 11.74 s: roll 6.7
  to -0.7 degrees, height 0.275 to 0.427 m, slip -4.6 to -8.2 degrees, 17.5 deg/s.
- **Then the front foil gets air, and only after that the turn is lost by the limit above.** The port half of the front
  foil has air from 11.875 s and the turn is lost at 12.045 s, 0.17 s later (ballast: one step at 11.745 s, then from
  11.785 s, and 11.960 s). So these flights do not show if the elevator air alone loses the turn.
- A and B differ little. So the place of the tip at the start changes the result less than the ballast or the inner half.

### Air on the rudder too, 0.28 m

Start at 11 s on the outer half, on the rudder 5 ms later, hold 2 s.

**These flights are from before the fairing of the rudders was in the craft file (2026-12-27).** With the present file the air of
the rudder does not go to the elevator, so `--rudder` does not give this table again (section 2, "Air of a strut and its
foil"). The same is true for the rows "elevator and rudder" of the first table of this section.

| Flight | Lift of the port elevator, N | Lost | Largest slip, deg | Largest turn rate, deg/s | Units with air | |
|---|---|---|---|---|---|---|
| Present craft | 39, then 0 after 0.1 s; up to 238 at 12.62 s | after 1.0 s | 36 | 139 | 11 | near the commands again at 22.6 s |
| Ballast | 47, then 0 after 0.1 s; up to 247 at 12.43 s | after 0.9 s | 50 | 205 | 11 | not steady at 24 s |

- The air of the rudder goes to the inner half of the elevator after 0.04 s. So these flights have air on the whole port
  elevator, as C, and on the rudder. The large lift comes later, in the loss of control.
- C and these flights are the same up to 11 s, and have the same commands up to 13 s and air on the same two halves of the
  elevator (the inner one from 11.010 and 11.045 s). So the difference between them is the air on the rudder:

| Time, s | Turn rate, deg/s: rudder wet (C); with air | Slip, deg: the same | Side force of the port rudder, N: the same |
|---|---|---|---|
| Present craft, 11.00 | 19.4; 19.4 | -4.6; -4.6 | 4.2; 4.2 |
| 11.25 | 19.7; 22.1 | -5.0; -5.5 | 9.3; 0.1 |
| 11.50 | 18.4; 21.9 | -5.8; -6.9 | 12.4; 0.1 |
| 11.79, no air on the front foil yet | 18.0; 23.1 | -7.9; -9.7 | 11.9; 0.0 |
| 12.00 | 13.3; 30.4 | -11.4; -16.6 | 38.9; 0.8 |
| Ballast, 11.70, no air on the front foil yet | 17.3; 22.7 | -7.6; -9.6 | 14.6; 0.0 |

- **With air on it the rudder loses its side force, and the turn rate and the slip grow more.** The wet rudder carries 4
  to 5 N before the start, but 12 to 15 N when the elevator has air, until the front foil has air (then more: 38.9 N at
  12.00 s). The air takes this force.
- **Air on the rudder is not necessary for the loss of the turn.** The turn is lost at nearly the same time, in opposite
  directions: below 10 deg/s with the wet rudder (12.045 s; ballast 11.960 s), above 30 deg/s with air on it (11.970 s;
  ballast 11.875 s). In these flights too the front foil has air before that, from 11.880 s (ballast 11.800 s).
- The first air of the outer half ends at 7.9 and 7.8 m/s, with no air path. The last air of the port elevator ends at
  5.7 and 6.0 m/s, long after the end of the turn command.

### The boat slows down in the turn, 0.28 m

Outer half, start at 11 s. `--slow`: the speed command falls in the turn by 0.5 m/s2 (choice, no source) to 5 or 6 m/s,
and stays there after the turn. The roll command is 0.45 of the ideal bank at the speed command. "Margin": the angle toward
the air divided by the angle below which the air ends (`stay_ratio`; below 1 the air ends). All flights end at 24 s.

| Flight | Speed command | End of the turn command, s | Air ends | Smallest margin: in the turn; after it | Turn rate in the turn, deg/s |
|---|---|---|---|---|---|
| Present craft | 7.5 to 5 from 11 s | 23 | **no** | 2.12; 2.18 | 18.4 to 21.0 |
| Ballast | 7.5 to 5 from 11 s | 23 | **no** | 2.40; 2.99 | 18.0 to 22.3 |
| Present craft | 7.5 to 5 from 17 s | 24 | **no** | 2.01; - | 17.2 to 22.7 |
| Present craft | 7.5 to 6 from 17 s | 22 | **no** | 2.01; 1.91 | 17.2 to 22.7 |
| Present craft, added | 7.5 to 6 from 11 s | 17 | **no**, 7 s straight at 6 m/s | 2.12; 1.80 | 18.4 to 21.0 |
| Ballast, added | 7.5 to 6 from 11 s | 17 | **no**, 7 s straight at 6 m/s | 2.40; 2.52 | 18.0 to 22.3 |
| Present craft, added | 7.5 all the time (`--hold 8 --slow 99`) | 19 | 19.36 s, 7.5 m/s, the angle | 2.12; 0.95 | 17.2 to 22.7 |

The three added flights were made after the first four were read: those have 2 s or less after the turn, and in the flights of
the sections above the turn command and the speed command change at the same time. Three flights with no air (the
first three rows) have a turn rate of 19.3 to 20.1 deg/s in the turn, and no start.

- **A lower speed in the turn does not end the air**, down to 4.8 m/s. The angle toward the air is always at least two
  times the limit.
- **The end of the turn ends the air at 7.5 m/s, but not at 6 m/s.** At 7.5 m/s, with the speed command constant, the
  angle falls below 1.0 degree 0.36 s after the turn command stops. At 6 m/s the smallest angle is 2.2 degrees and the
  limit is 1.2 degrees.
- The cause is in the rule: the limit is 10 / `Fr_c` degrees, so it grows as 1 / speed. The angle that carries a given
  load grows as 1 / speed squared. So in level flight the model holds the air more easily at a low speed. **This is the
  opposite of the event.** The limit is a fit to one source (`fridsma1963`) and is not tested.
- **The other way to end, by depth, is missed by a little.** Air with no path ends when the tip is 2 chords under water, 13.6
  cm for this elevator. When the turn stops the boat rolls upright, and in the added flights at 6 m/s the tip goes from 4 to
  12.8 cm (1.9 chords). `brentjes1964` gives 1.5 to 2 chords for the air in a tip vortex, and
  says that a full cavity on a lowered foil stays "many seconds". The model has 2; the
  trial below has 1.5.
- With ballast, the turn is held when the boat slows down from the start of the air. At a constant 7.5 m/s it is lost after
  2.4 s (B, 8 s).
- No other unit gets air in these flights.

### Trial: the end by depth at 1.5 chords

The same flights with `CLEAR_DEPTH` 1.5 (10.2 cm for this elevator) in place of 2. **This is a trial: the model keeps 2.** The
value is set in the program that starts the flight, not in the repository.

| Flight | Air ends with 2 chords | Air ends with 1.5 chords |
|---|---|---|
| Present craft, 7.5 to 6 m/s from 11 s, turn to 17 s | no | 17.655 s, 0.66 s after the end of the turn, 6.0 m/s |
| Ballast, the same | no | 17.63 s, 0.63 s after, 6.0 m/s |
| Present craft, 7.5 to 6 m/s from 17 s, turn to 22 s | no | 22.685 s, 0.69 s after, 5.9 m/s |
| Present craft, 7.5 to 5 m/s from 11 s, turn to 23 s | no | 23.93 s, 0.93 s after, 5.05 m/s |
| Ballast, the same | no | 23.88 s, 0.88 s after, 5.05 m/s |
| Present craft, 7.5 m/s, turn to 19 s: the speed constant; B, 8 s | by the angle, 19.36 s; 19.15 s | each bit the same |
| B, ballast, 8 s (7.5 m/s) | the turn is lost at 13.425 s; 7 starts; roll above 60 degrees at 20.985 s | lost at 13.425 s too; 22 starts; flown to 24 s, largest roll 9 degrees |
| C, 8 s (7.5 m/s) | lost at 12.045 s; roll above 60 degrees at 20.955 s | lost at 12.07 s; the same end at 20.785 s |

- **With 1.5 chords the air stays in the turn at each speed and ends when the turn stops, also at 6 m/s.** This is
  the order of the event. It is the depth that ends it, when the boat rolls upright, and not the speed.
- It does not change the loss of the turn. After the loss in B with ballast the air comes and goes more often.
- The side push (case `slip`) has no end by depth with 1.5, so this value does not touch it.
- **The published points cannot select the value.** The 59 points of a near tip and the 44 points of a foil tip are starts or
  wet points; none is an end by depth. The 1067 rows of starts and returns are struts, which do not read this limit. A new
  search of the corpus gave no other measurement: `brentjes1964` is the only source, for a foil with aspect ratio 1.33.

### Against the event

All flights together. **The user starts the air, and this is not a prediction.** "Not shown": the flights cannot say it.

| What Denis said | The flights | |
|---|---|---|
| The tip at the surface or a little under it | In A the tip is 0.65 and 0.48 cm under water at the start. This is set and is not a result: the height is a command, and the time was selected at the nearest point. The controller does not hold it there: about 1 s at 0.28 m, and at 0.310 m the turn is lost | set at the start; steady: not shown |
| The start at 7 to 8 m/s | The speed of 7.5 m/s is a command. The law gives no start there: 2.0 to 2.6 degrees of 9. It starts at 7.6 to 7.7 m/s only after the slip is above 10 degrees | does not agree |
| The stop at about 6 m/s | In the turns that are not lost the air ends at 7.2 to 7.6 m/s. In a loss of control the last air of the port elevator ends at 5.7 to 6.8 m/s. The rule has no return speed: no source gives one. When the boat slows down in the turn the air does not end, down to 4.8 m/s | **does not agree** |
| The turn had to stop too | Outer half, present craft: the air stays for the full 8 s of the turn, and ends 0.15 s after the turn command stops, at 7.4 m/s, because the angle falls. At a constant 7.5 m/s it ends 0.36 s after the turn stops. At 6 m/s it does not end after the turn. With ballast this air ends after 1.9 s, out of the water, while the turn command goes on | agrees for the present craft at 7.2 to 7.5 m/s; does not agree at 6 m/s, and not with ballast |
| The turn strongly affected | Whole port elevator, before other air: roll 6.8 to -1.3 degrees, 15 cm higher, slip -4.6 to -9.0 degrees in 0.87 s. The loss after 1.0 s has air on the front foil in it. Outer half: lost after 2.4 and 2.8 s with ballast; held with the present craft, with slip to -8.2 degrees and 17 to 23 deg/s | agrees for the whole elevator, and for the outer half with ballast; does not agree for the outer half with the present craft |
| The elevator only | Outer half, present craft: no other unit. In C the front foil has air 0.2 s before the turn is lost. In A and B with ballast it gets air 0.2 to 0.3 s after the turn is lost | agrees for the turns that are held, and up to the loss in A and B with ballast; does not agree for C |
| The rudder perhaps | With air on it the rudder loses its side force (12 to 15 N until the front foil has air), and the turn rate and the slip grow more. It is not necessary: with a wet rudder (C) the turn is lost too | possible, not necessary; if it occurred on the boat: not shown |
| Roll less than half of the ideal bank | It is a command: 0.45. The elevator carries 29 N with it and 16 to 18 N with the ideal bank (0.20 m, no air) | not shown |

- The nearest to "clearly the elevator only" with a strong effect is C. It needs air on the inner half too, and the
  model has no way for air to go there from the outer half: the user starts it.
- In the flights of 2 and 8 s the turn command and the speed command change at the same time. The flight with only the end
  of the turn shows that the turn is sufficient at 7.5 m/s.
- **The end of the air is the part of the model that agrees least with the event.** The end by depth at 1.5 chords
  gives a stop at 6 m/s that also needs the end of the turn, as in the event (trial above). The value is inside the
  range of its source, but one event with no log is not a reason to select it: the model keeps 2.

## 8. Limits

| Limit | Effect |
|---|---|
| Rough, damaged or fouled surface | Starts earlier than the model: 0.25 mm grains on a chord of 0.10 m at 5 to 8 degrees above 6 m/s, 0.05 mm grains at 18 degrees at 6 m/s. No test on a rough chord above 0.13 m |
| Scatter of smooth struts | A factor of 1.24 on the start angle (one standard deviation) |
| Return | A factor of 1.5 on `Fn_h`. Above `Fn_h` 10 the formula fails |
| Waves | A start in waves was measured 2 to 7 degrees earlier. The rule reads the angle and the depth in the wave, not its disturbance |
| Start at a tip near the surface | Few points (59), fitted, in calm water (section 2). No start is predicted at an angle of 9 degrees or less. The speed limit is about 12 m/s |
| Air in the tip vortex only | A line of the flight and `reach`, no change of the load. The constant 0.1 is that of a T-foil: the three points of `brentjes1964` need 0.3 |
| Near tip at a low speed | Below `Fr_c` 4 (2.9 m/s on the elevator of the MiniPOC) the limit of a tip more than 0.3 chord out of the water is above 9 degrees. So there a tip at the surface starts at a smaller angle than a tip far out of the water. No test is at this place |
| Free tip | It is the outermost line of the lattice, a little inside the real tip. A foil end that is joined to another foil counts as a free tip. No boat of `vessels/` has such a joint |
| Air started by the user | It is not a prediction. The air of a foil does not go to its strut: there is no number for it |
| Aft foil | Its angle has no downwash of the front foil, so its start is early |
| Chord of `Fr_c` at a foil tip | A flight has the mean chord of the half, the tests have the chord at the centre. At 7 m/s the start limit of the elliptic wing is 4.75 degrees, not 5.14 (about 7 % low), and that of the tapered wing 4.51 (12 % low). So the start is early. No point of the 44 changes |
| One state for a whole strut or foil half | It starts and returns as a whole. A partly ventilated half does not exist in the model: the two worst lift points of section 2 come from this |
| Air on all strips at the same time | The air covers the whole strut or foil half at one time. No front moves down from the surface, or along the span from the tip |
| Wet load | -79 to +65 % against the tests, to +265 % with cavitation (section 4) |
| Wet load and speed | The calculated load does not change with `Fn_h`. `harwood2016` measured 0.359 at `Fn_h` 1.5 and 0.265 at 4 (0.5 chord, 15 degrees). The model has 0.157, so the return is too early there: `Fn_h` 1.35 in place of 0.89 to 1.04. `breslin1959` (conclusion 13): above `U / sqrt(g c)` = 2, with the chord, the wet coefficient does not change with the speed any more; this limit changes a little with the depth |
| Free lower end of the tests | The struts of the tests have a free lower end. For such a strut `hydrofoilhandbook1954vol2` eq. 7.7 adds `sin^2(psi) cos(psi)` to the side force coefficient: 0.065 at 15 degrees (the book assumes its size, and finds close agreement with towing tank tests of struts with a free end, fig. 7.4). For a strut that carries a foil it adds nothing. The model has no such term, and it needs none for the boats: each of their struts carries a foil. Tried on the 357 points of section 4, outside the solver, with the angle from zero load: model / test - 1 goes from -25 % to -9 % in the mean and the rms error of the coefficient from 0.234 to 0.166; at `Fn_h` 3 or more from -15 % to +4 % and from 0.143 to 0.072. It does not explain all: the two 12 % sections of `breslin1959` and `rothblum1969` get worse (+18 % to +36 %, -4 % to +9 %), `harwood2016` at 0.5 chord is about 1.6 times the model already at 7.5 to 10 degrees, where the term is small, and below `Fn_h` 1.5 -20 % stays. No strut with a foil is in the data |
| Moments | With air the centre of pressure moves aft. The model changes only the lift |
| Cavitation | Only through `sigma_v` in the start limit |

The values of the first four rows are from the design of 2026-12-26, section 7, and its evidence.
**Read `stay_ratio` of `outputs.ventilation` too.** Above 1 air can stay if something starts it, for example a
rough surface or a wave. `start_ratio` below 1 does not say that the boat is safe.

## 9. Not checked

- The load with air of a section thicker than 12 % below 9 degrees, and of the sections of our boats.
- A start on a real boat, and on a rough chord above 0.13 m. The event of section 7 has no log.
- A strut with its foil. `faltinsen2005` fig. 6.60 shows a loss of about 50 % of the side force, but the book
  gives no dimensions. That air goes only to the half on the side of the air is an assumption. The photos of
  `duncan2023` show it on one half, from the strut to the tip; the other half is not in the picture. `wetzel1965` shows air on
  the two halves, for a strut with a blunt base that ends in front of the trailing edge of the foil; no strut of our boats
  ends there. `faltinsen2005` section 6.3.3 says, with no data, that one strut gives air to a whole long foil on two struts.
- The return of a foil tip: 10 / `Fr_c` degrees is a fit to `fridsma1963` with no other source.
- The start of a foil from its strut: the factor 1.1 has no source.
- No tip starts above 45 degrees of heel (choice). There is no test between 30 and 50 degrees.
- The time of the change, 3.5 chords (choice), against a record of a test, and its shape.
- The wet load of a flight (section tables) against the wet loads of section 4.

**Dated note, 2027-01-02.** The flights of this page were made before the highest lift of the tables below 9
million was made lower (`docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`). With the new tables
the MiniPOC loses control in the turn of the case `tip` from 18 deg/s, and with the tables before not below 22
deg/s (`docs/validation/dynamic_stall.md`). The flights of this page were not made again.
