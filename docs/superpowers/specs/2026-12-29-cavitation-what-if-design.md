# A "what if" loss of lift by cavitation (short design)

Date: 2026-12-29. State: **approved by Denis on 2026-12-29 and built (section 8)**, with the exception of section 7. Build on the local branch `cavitation-what-if`, no merge and no push.

## 1. Purpose

Denis wants to see how the boat and its controller react when a foil loses lift by cavitation. No rule can predict this loss for our foils: we tested 12 forms and all are a miss (`2026-12-28-steady-cavitation-design.md`, section 18.5).

So this option does not predict. It answers one question: **"what if our foil lost lift as the foil of a published test did?"** It is off by default.

- **Goal:** find controller problems (loss of flap effect, wind-up, a crash) at the speeds and loads where the warning "the lift may fall" comes.
- **Not a goal:** a load for the structure, a speed limit, a value for the boat's drag.
- **A failure:** a person reads the result as a prediction. So each step with a loss says that it is not one.

## 2. Approaches

| | What it does | For | Against |
|---|---|---|---|
| **A (proposed)** | Each strip loses the part of its lift that the test foil lost at the same `x = K / K_fall` | Starts by itself at the right type of moment. The flap loses its effect as in the test | Moves the result of a 9 % foil with a sealed flap to our foils of 14 to 18 % with open gaps. No source supports this step |
| B | The user takes away a chosen part of the lift of one foil at a chosen time (as "start air") | No physics at all, very clear | The loss does not react to the flap or to the speed, so the controller is not tested on the real difficulty |
| C | A ceiling for the lift from the pressure | Has a physical reason | Tested in section 15.5 of the other design: a miss, and to the unsafe side |

B can be added later. It would use the same part of the solver.

## 3. The loss

For each strip in the water with no air on it:

1. `K` and `K_fall` as the warning calculates them now. `K_fall` is read at the **wet** lift of the strip (the lift that it would have with no cavitation), not at the lift after the loss. If not, the loss would lower its own limit and the lift could jump between two values.
2. `x = K / K_fall`. The lift is `f(x)` times the wet lift.
3. Drag: `K g(x)` is added. Moment about 0.25 chord: `CL_wet m(x)` is added.

`f`, `g` and `m` are mean curves of tests in our corpus, not formulas:

| `x` | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 | 1.1 | 1.2 |
|---|---|---|---|---|---|---|---|---|---|
| `f`, NACA 64A309 (`baloga1979`), mean | 0.35 | 0.45 | 0.67 | 0.84 | 0.93 | 0.99 | 1.02 | 1.02 | 1.03 |
| - lowest and highest case | 0.26, 0.41 | 0.07, 0.56 | 0.53, 0.74 | 0.71, 1.03 | 0.83, 1.13 | 0.89, 1.11 | 0.92, 1.10 | 0.94, 1.09 | 0.97, 1.11 |
| `f`, NACA 16-309 (`jones1979`), mean | 0.29 | 0.33 | 0.44 | 0.60 | 0.74 | 0.86 | 0.94 | 1.00 | 1.01 |
| `g`, 64A309, mean | 0.044 | 0.046 | 0.034 | 0.024 | 0.016 | 0.010 | 0.005 | 0.004 | 0.004 |
| `m`, 64A309, mean | 0.090 | 0.088 | 0.036 | 0.007 | 0.000 | -0.002 | -0.002 | -0.002 | -0.002 |

**Two settings, one for each test:** `"64A309"` and `"16-309"`. The second one starts earlier and goes deeper. If the controller is good with both, the exact curve is less important. The drag and the moment are those of the 64A309 in both, because the authors of the 16-309 do not trust their drag.

**What the flap does then** (by hand, from the first curve and the `K_fall` of the 64A309, at K 0.53):

| Wet lift coefficient | 0.51 | 0.68 | 0.83 | 0.98 |
|---|---|---|---|---|
| Lift with the loss | 0.51 | 0.63 | 0.71 | 0.71 |

More flap gives less and less extra lift, then none. This is the important effect for a controller.

## 4. Where it acts

- **Only in a flight** (`advance`), as the warning. A trim, a captive case and a linear model stay wet. A flight that starts below the limit gives a line that its trim was wet.
- **In the solver, not after it.** The strip gets its target lift in the same passes as a strip with air (`solver/ventilation.py`). So the wake and the other strips react to the loss. The passes run only when a strip has a loss.
- **Air wins.** A strip with air has the load of the ventilation rule and no loss from this option.
- **Lift down:** the same curves, turned over, with `K_fall` of the lower side.
- **Switch:** `hs.build(..., cavitation=True, cavitation_loss="64A309")`; plant `cavitation_loss:=64A309`. It is not a field of `Solve`: the ids and the kept trims do not change.
- **Message:** for each part with a loss, "what if, not a prediction: the lift is N % lower by cavitation (curve of the NACA 64A309)".

**When it will do something** (section 16 of the other design): on the front foil of the POC at 35 kt from 1.7 times the trim lift, and at 30 kt from 2.2 times. In steady straight flight it does nothing to 35 kt. On the MiniPOC front foil it does nothing to 12 m/s.

## 5. Choices with no source

| Choice | If it is wrong |
|---|---|
| The curve of the test foil is used on our sections | The size of the loss is wrong. The two settings do not give a limit for this error: a 12 % section with no camber lost 40 % at `x` 1, where these curves show almost nothing |
| `f` is not above 1: the small rise before the fall (mean 3 %) is left out | The lift just before the fall is a few per cent low |
| Below `x` 0.4 the curves keep their last value, with a message | No test there |
| No time delay: the loss is that of a steady flow | The real loss can come later. The tests saw peaks of force of 2 to 4 times the steady value when the cavity passes mid-chord; they are not in the option |
| The hinge moment of the flap does not change | The load on the actuator is not valid while there is a loss. A message says so |
| The lower side is a mirror of the upper side | Affects only parts with lift down |

## 6. Checks and limits, before the first run

1. Off: each number of a flight is the same, bit for bit, as now.
2. On, but with no strip below the limit: the same, bit for bit.
3. The curves in the code against the test data: 0.001 at each `x` of the table.
4. The solver gives each strip its target lift within 2 % of the wet lift in a steady state.
5. The reference engine and the GPU engine agree as they do for a strip with air (the same tolerance as those tests).
6. A steady state below the limit does not jump: the lift of a strip changes by less than 1 % of the wet lift from step to step.
7. Step of the POC: below 5 ms with a loss (4.2 ms now), and not more than 0.05 ms slower with none.

Then the flights that Denis wants: the POC with its controller at 30 and 35 kt, the same hard manoeuvre with no loss, `"64A309"` and `"16-309"`. Report: height, flap angles, time with a loss, crash or not. These have no pass or miss.

A miss stays a miss.

## 7. Decision for Denis

`CLAUDE.md` says: no invented physics, each equation must come from a paper. The curves do. **Their use on our foils does not.** Approval of this design is approval of this one exception, for an option that is off by default and says at each step that it is not a prediction.

## 8. Result (2026-12-29)

The option is `sim/cavitation_loss.py`. The solver part is `AirInput.keep`: the part of the wet lift that a strip with no air keeps, in the two engines.

| Check | Limit | Found | |
|---|---|---|---|
| 1. Off, against `main` (POC, 35 kt, 60 and 120 steps) | bit for bit | equal | pass |
| 2. On, no strip below the limit (POC, 35 kt, steady) | bit for bit | equal | pass |
| 3. Curves against the test data | 0.001 at each `x` of the table | lift: 0.001 at each `x`. Drag and moment: 0.001 to `x` 1.0; at 1.1 and 1.2 the code has 0 and the test 0.004 and -0.002 | **miss at 4 values** |
| 4. Target lift of each strip (POC, flaps 6 deg down, fixed velocities) | 2 % of the wet lift | below 0.001 % | pass |
| 5. Reference engine against GPU engine | the bands of a strip with air | inside, `lift` "factors" and "coupled" | pass |
| 6. Steady state below the limit, step to step | 1 % of the wet lift | below 0.001 % | pass |
| 7. Step of the POC, no loss | 0.05 ms slower | 0.04 ms (4.39 to 4.43 ms) | pass |
| 7. Step of the POC, with a loss | below 5 ms | 5.5 ms | **miss** |

**Check 3.** Sections 3 and 4 of this design do not agree. The table has a small drag up to `x` 1.2, and section 4 says that the option does nothing in steady flight to 35 kt. The least `x` of the POC there is 1.15, so the table would add drag in steady flight. The code follows section 4: the drag and the moment go to 0 from `x` 1.0 to 1.1. The cost: the section drag coefficient is up to 0.004 K too low, for `x` from 1.0 to 1.4.

**Check 7.** The three passes of a ventilated strip cost 1.1 ms. A step of the POC is 12.5 ms of flight, so a real-time run is still possible.

### 8.1 The flights

The POC with its hydraulics and the FS2 controller `lqi`, calm water, flight height 1.0 m. The manoeuvre: a force down at the centre of gravity for 0.5 s, from 1.0 s. 500 kN is 1.7 times the weight. The force is a choice: with it and no loss, the hull stays dry.

The controller takes a speed command of 20 to 30 kt only. The flights "35 kt" start at 35 kt with a command of 30 kt. The speed is still about 35 kt during the push.

| Speed, force | Loss | Least height of the base line | Hull load, most | Lift lost on the front foil, most | Time with a loss |
|---|---|---|---|---|---|
| 30 kt, 500 kN | none | 0.19 m | dry | | |
| | 64A309 | 0.18 m | dry | 2 % | 0.41 s |
| | 16-309 | 0.03 m | dry | 36 % | 0.66 s |
| 35 kt, 500 kN | none | 0.24 m | dry | | |
| | 64A309 | 0.19 m | dry | 6 % | 0.58 s |
| | 16-309 | -0.27 m | 142 kN | 51 % | 0.84 s |
| 30 kt, 700 kN | none | -0.21 m | 157 kN | | |
| | 64A309 | -0.28 m | 170 kN | 13 % | 0.54 s |
| | 16-309 | -0.60 m | 436 kN | 60 % | 0.74 s |
| 35 kt, 700 kN | none | -0.19 m | 117 kN | | |
| | 64A309 | -0.38 m | 205 kN | 20 % | 0.64 s |
| | 16-309 | -0.92 m | 472 kN | 67 % | 0.76 s |

- **No flight ends in a crash.** Each boat is back at 1.00 m and stays there: within 0.05 m from 4.0 to 4.9 s, and from 8.3 s in the hardest case (35 kt, 700 kN, 16-309).
- **The two curves do not give the same answer.** With the 64A309 the boat goes 0.01 to 0.19 m lower. With the 16-309 it goes 0.16 to 0.73 m lower, and at 35 kt the hull hits the water where it stayed dry.
- **The loss makes itself larger.** The foil loses lift, the boat goes down faster, the angle of the water increases, `K_fall` increases and the loss increases. In the push at 35 kt the front foil stays at about 600 kN with the 16-309, against 800 kN with no loss.
- The flaps go down 0.3 deg more at most in the 500 kN flights. The controller does not know of the loss.

**What these flights do not show.** They are one manoeuvre in calm water with one controller. The `mpc` was not flown. The angles during the push are large, and the simulator has no stall of a strip. With the 16-309 `x` goes to about 0.5; the test data end at 0.4. The size of the real loss on this foil is not known.
