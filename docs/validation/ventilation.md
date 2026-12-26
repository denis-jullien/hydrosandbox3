# Ventilation: the checks

2026-12-25. Design: `docs/superpowers/specs/2026-12-25-ventilation-design.md`, section 10. Code:
`hydrosandbox.solver.ventilation` (the load) and `hydrosandbox.sim.ventilation` (the start and the
return). Sources are named by their key in the corpus. `Solve.ventilation` is `"off"` by default;
the flights here give the setting.

    OPENBLAS_NUM_THREADS=2 pixi run python scripts/validate_ventilation.py    # sections 1 and 2
    pixi run python scripts/ventilation_flights.py fly --vessel minipoc --folder <folder>   # 6

## Result

- **The load is good for sections of 12 % or less.** 62 measured points of ventilated struts: rms
  error 0.036 in the coefficient, mean -0.005. The pass limit was 0.05.
- **The start is not exact.** On two foils with heel, `"mild"` is right for 24 of 34 points and
  `"severe"` for 17 of 34, but `"severe"` misses no start. Check 3 of the design is **not passed**.
- **Boats:** no start in the turns and in the beam seas, with one exception. The MiniPOC in a beam
  sea of 0.25 m ventilates with `"severe"` and not with `"mild"`. Thus for that case the answer is
  not known.
- **Our struts are 16 to 18 % thick, outside the tests.** The model then reverses the force of a part
  with air. No measurement in the corpus confirms this.

## 1. The load of a strut (checks 1, 2 and 6)

The points are in `tests/data/ventilation/strut_side_force.json`, with the axis calibration of each
figure. Reference engine, wave table, thin-section lift, all strips ventilated, 20 strips.

| Test | U/sqrt(g c) | Points | rms error | Mean error | Largest | 40 strips: largest change |
|---|---|---|---|---|---|---|
| breslin1959 fig. 12c | 4 | 9 | 0.014 | -0.005 | 0.030 | 0.0006 |
| breslin1959 fig. 12c | 6 | 8 | 0.020 | -0.008 | 0.039 | 0.0004 |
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

- Double strips change the coefficient by 0.0015 or less.
- `rothblum1969` (circular arc 12 %, not used to choose the law; points read by eye, with no
  calibration). 45 kt, 1 chord deep, yaw 3°, 7°, 11°: -0.114, -0.062, -0.011; test about -0.12, -0.10,
  -0.06. 10 kt, 10.5°: +0.195; test +0.19. Each sign is correct.
- Half time step on the MiniPOC (6 m/s, 9° slip, all parts ventilated, 1 s): total side force 157.4
  and 158.1 N, total vertical force 239.8 and 240.2 N. The largest change of one strut is 4 %.

## 2. A foil with one tip out of the water (check 3)

7 m/s, air on the upper half. "Start" is the rule on the steady wet load. The test values are read by
eye.

| Wing | Heel, deg | Angle, deg | h/c | Tip above water, chords | Wet C_L | Load of the upper half | Limit severe, mild | Start severe, mild | Test | C_L ventilated | C_L of the test |
|---|---|---|---|---|---|---|---|---|---|---|---|
| hauville2024 | 28 | 6 | 2 | -0.22 | 0.651 | 0.643 | 0.250, 0.473 | wet, wet | wet | 0.285 | 0.645 |
| hauville2024 | 28 | 6 | 1.75 | +0.03 | 0.624 | 0.597 | 0.219, 0.457 | air, air | wet | 0.279 | 0.620 |
| hauville2024 | 28 | 6 | 1.5 | +0.28 | 0.569 | 0.533 | 0.188, 0.440 | air, air | wet | 0.276 | 0.620 |
| hauville2024 | 28 | 6 | 1.44 | +0.34 | 0.559 | 0.540 | 0.180, 0.436 | air, air | air | 0.274 | 0.345 |
| hauville2024 | 28 | 6 | 1.375 | +0.41 | 0.543 | 0.528 | 0.172, 0.431 | air, air | air | 0.274 | 0.495 |
| hauville2024 | 28 | 6 | 1.31 | +0.47 | 0.526 | 0.491 | 0.164, 0.425 | air, air | air | 0.274 | 0.330 |
| hauville2024 | 28 | 6 | 1.25 | +0.53 | 0.512 | 0.492 | 0.156, 0.421 | air, air | air | 0.274 | 0.330 |
| hauville2024 | 28 | 6 | 1 | +0.78 | 0.452 | 0.450 | 0.125, 0.398 | air, air | air | 0.271 | 0.325 |
| hauville2024 | 28 | 6 | 0.75 | +1.03 | 0.392 | 0.393 | 0.094, 0.370 | air, air | air | 0.269 | 0.315 |
| hauville2024 | 28 | 6 | 0.5 | +1.28 | 0.332 | 0.273 | 0.063, 0.334 | air, wet | air | 0.265 | 0.300 |
| hauville2024 | 28 | 2 | 2 | -0.22 | 0.336 | 0.330 | 0.250, 0.473 | wet, wet | wet | 0.083 | 0.385 |
| hauville2024 | 28 | 2 | 1.5 | +0.28 | 0.295 | 0.276 | 0.188, 0.440 | air, wet | wet | 0.084 | 0.355 |
| hauville2024 | 28 | 2 | 1 | +0.78 | 0.237 | 0.235 | 0.125, 0.398 | air, wet | wet | 0.096 | 0.300 |
| hauville2024 | 28 | 2 | 0.5 | +1.28 | 0.175 | 0.145 | 0.063, 0.334 | air, wet | wet | 0.118 | 0.225 |
| bot2025 | 0 | 4 | 0.5 | -0.50 | 0.436 | 0.452 | 0.063, 0.334 | wet, wet | wet | 0.136 | 0.405 |
| bot2025 | 0 | 4 | 0.25 | -0.25 | 0.380 | 0.399 | 0.031, 0.281 | wet, wet | wet | 0.109 | 0.335 |
| bot2025 | 20 | 4 | 1.25 | -0.02 | 0.471 | 0.456 | 0.156, 0.421 | air, air | wet | 0.171 | 0.470 |
| bot2025 | 20 | 4 | 1 | +0.23 | 0.414 | 0.409 | 0.125, 0.398 | air, air | wet | 0.173 | 0.420 |
| bot2025 | 20 | 4 | 0.875 | +0.36 | 0.384 | 0.382 | 0.109, 0.385 | air, wet | wet | 0.175 | 0.400 |
| bot2025 | 20 | 4 | 0.75 | +0.48 | 0.352 | 0.353 | 0.094, 0.370 | air, wet | air | 0.178 | 0.220 |
| bot2025 | 30 | 6 | 2 | -0.20 | 0.658 | 0.650 | 0.250, 0.473 | wet, wet | wet | 0.288 | 0.625 |
| bot2025 | 30 | 6 | 1.5 | +0.30 | 0.573 | 0.553 | 0.188, 0.440 | air, air | wet | 0.280 | 0.600 |
| bot2025 | 30 | 6 | 1.25 | +0.55 | 0.519 | 0.515 | 0.156, 0.421 | air, air | air | 0.278 | 0.335 |
| bot2025 | 30 | 6 | 1 | +0.80 | 0.461 | 0.470 | 0.125, 0.398 | air, air | air | 0.275 | 0.325 |
| bot2025 | 30 | 4 | 2 | -0.20 | 0.499 | 0.493 | 0.250, 0.473 | wet, wet | wet | 0.187 | 0.500 |
| bot2025 | 30 | 4 | 1.5 | +0.30 | 0.436 | 0.420 | 0.188, 0.440 | air, wet | wet | 0.184 | 0.477 |
| bot2025 | 30 | 4 | 1.25 | +0.55 | 0.396 | 0.392 | 0.156, 0.421 | air, wet | air | 0.186 | 0.300 |
| bot2025 | 30 | 2 | 1.5 | +0.30 | 0.297 | 0.286 | 0.188, 0.440 | air, wet | wet | 0.087 | 0.295 |
| bot2025 | 30 | 2 | 1 | +0.80 | 0.241 | 0.245 | 0.125, 0.398 | air, wet | wet | 0.099 | 0.240 |
| bot2025 | 30 | 2 | 0.5 | +1.30 | 0.178 | 0.148 | 0.063, 0.334 | air, wet | wet | 0.120 | 0.180 |
| bot2025 | 60 | 6 | 2 | +1.12 | 0.526 | 0.523 | 0.250, 0.473 | air, air | wet | 0.294 | 0.570 |
| bot2025 | 60 | 6 | 1 | +2.12 | 0.388 | 0.401 | 0.125, 0.398 | air, air | wet | 0.286 | 0.440 |
| bot2025 | 60 | 6 | 0.5 | +2.62 | 0.317 | 0.276 | 0.063, 0.334 | air, wet | wet | 0.279 | 0.370 |
| bot2025 | 60 | 2 | 1 | +2.12 | 0.201 | 0.211 | 0.125, 0.398 | air, wet | wet | 0.123 | 0.210 |

- **Lift with air:** 11 points have air in the test. 8 are in the limit of 0.06: the model is low by
  0.035 to 0.057, about 15 %. The other three are low by 0.071, 0.114 and 0.221. The last two (30°, 4°
  and h/c 1.375) have air on only a part of the half in the test, and the model has no partial state.
- **Start, `"mild"`:** 24 of 34 points. At 28° it starts at h/c 1.75, the test at 1.44: two steps too
  early. At 20° it starts too early (1.25 and 1.0) and then misses the start of the test (0.75). It
  also misses 30°, 4°, h/c 1.25, and 28°, h/c 0.5. **So `"mild"` can miss a start of a foil tip.**
- **Start, `"severe"`:** 17 of 34 points. Each error is a start that the test does not have. It
  misses none of the 11.
- The model reads calm water. In the tests the foil pushes the surface up, and the tip can stay wet
  (`bot2025`, their fig. 9). This makes the start of the model early.
- `bot2025` has drooped tips: the tip comes out at h/c 1.09 (20°) and 1.6 (30°). The straight wing
  here comes out at 1.23 and 1.8. This is a part of the error.
- At 60° the tests have no ventilation, and the model starts it. `hauville2024` saw no air along the
  span above about 40°. Our boats do not heel so far.

## 3. A strut with its foil (check 4): not done

`faltinsen2005` fig. 6.60 shows a loss of about 50 % of the side force, but the book does not give the
dimensions of the strut and the foil. A comparison is not possible.

## 4. The choking limit (check 4b)

`elata1967` eq. 23 is tested by hand in `tests/sim/test_ventilation.py`. The tests of the source have
`C_CH` from 0.8 to 2.9. Our boats at the trim, with the drag of the wet foil:

| Foil on its strut | `C_CH` | The cavity closes below `Fn_h` |
|---|---|---|
| POC front foil | 0.35 | 2.97 |
| POC elevator | 0.07 | 1.31 |
| SiFly main foil | 0.13 | 1.82 |

All are outside the tested range, on the side where the cavity stays. In flight `Fn_h` is higher, so
this limit closes no cavity of the POC or the SiFly at the speed of the trim. (MiniPOC: not measured.)

## 5. The two engines, no ventilation, and the step time (checks 5, 7, 8 and 9)

- Start and return are at the limits, to one step (test).
- A flight with no start is bit-equal to a flight with `"off"` (test).
- Warp against the reference engine: 1.2e-6 (test).
- MiniPOC step on the laptop: the rule takes 37 µs of about 8 ms (0.5 %). While a part has air the step
  takes 17.4 ms, about two times more, because the wet flow marches too. The time step is 5 ms, so
  this laptop is not in real time in either case.

## 6. The boats in a turn and in a sea (check 10)

`scripts/ventilation_flights.py`, 24 s, FS2 controllers on the true state (`lqi` for the MiniPOC and
the POC, `tracking` for the SiFly). Turn: calm water, the turn rate goes up to the value in the table
in 8 s. Sea: JONSWAP from starboard. Speeds: 6 m/s, 25 kt and 6 m/s.

| Boat | Turn | Sea |
|---|---|---|
| MiniPOC | 30 °/s | 0.25 m, 3 s |
| POC | 8 °/s | 0.50 m, 4 s |
| SiFly | 45 °/s | 0.10 m, 3 s |

The largest load of a strut over its limit. At 1 the strut ventilates:

| Boat | Case | `"mild"` | `"severe"` |
|---|---|---|---|
| MiniPOC | turn | 0.16 | 0.31 |
| MiniPOC | sea | 0.43 | **starts at 8.8 s** |
| POC | turn | 0.25 | 0.53 |
| POC | sea | 0.37 | 0.57 |
| SiFly | turn | 0.03 | 0.03 |
| SiFly | sea | 0.03 | 0.03 |

- The foils of the POC have loads up to 3.3 times the severe limit and 1.4 times the mild limit. They
  stay wet because they have no air path: no tip is near the surface, and no strut is ventilated.
  **So the struts keep the POC safe. If one front strut gets air, the front foil gets it too.**
- MiniPOC, sea, `"severe"`: the starboard front strut starts at 8.80 s with a load 2 % above the limit.
  At 8.83 s its foil gets the air, and at 9.1 s all aft parts. The heading turns at up to about
  47 °/s, the pitch goes from -6.4° to 11.6°, the slip stays near -15°, and the lowest height is
  -0.065 m against 0.006 m with no air. The boat does not fall over in the 24 s, but it does not
  come back: 14 starts, 3 returns.
- The start is only 2 % above the limit, so a small change of the sea or of the strut can remove it.

## 7. Not checked

- Sections thicker than 12 %, for the load, the start and the return.
- A start in waves: no test in the corpus has a wave and a yawed strut together with the loads.
- The POC at 35 kt, where the severe limit is near, and where cavitation is important too.
- The time of the change and the time of the return against a record of a test.
