# Steady cavitation for the section tables: margin, cavity panel method, warning

Status: part 1 (margin) is approved and built on 2026-12-29, results in section 9. Section 11 (2026-12-29) changes parts 2 and 3: the full cavity comes first.
Denis approved the build of the full cavity (section 11) on 2026-12-29. Section 12 changes the method for a cavity on the foil; it is a design only. Part 3 is not built.
Base: branch `cavitation-trial`. The CFD trial (`2026-12-27-cavitation-trial-design.md`) stays as the check.

## 1. Goal

The simulator needs the lift, drag and moment of a section after cavitation starts, as a table over incidence, flap and cavitation number K.
A table needs one repeatable value for each point. This design has three parts:

1. **Margin:** the K at which cavitation starts, for each section, incidence and flap.
2. **Cavity panel method:** steady forces with a cavity that closes behind the foil (first, section 11), then on the foil (section 5).
3. **Warning:** no steady force where the real cavity is not steady.

`K = (p - p_v) / (1/2 rho U^2)`, with `p` at the depth of the strip. Examples: MiniPOC at 8 m/s 3.2; POC at 25 kt 1.3; POC at 35 kt 0.66 to 0.69.

**Not in this design:** use in the simulator, air (ventilation), tip vortex cavitation, 3-D cavities, erosion.

## 2. What the test shows

Fig. 20 of `kermeen1956` (NACA 4412) gives the extent of the cavity. Read from the scan, about +/-0.03 in K:

| Incidence | Cavitation starts | Cavity ends at 50 % chord | at 75 % | at the trailing edge |
|---|---|---|---|---|
| 4 deg | 0.75, near mid-chord | not given | not given | 0.53 |
| 8 deg | 1.80, at the nose | 1.32 | 1.07 | 0.79 |

The eight points of the CFD trial are thus in different states:

| Point | State in the test |
|---|---|
| 4 deg, K 0.850 | No cavitation on the foil |
| 4 deg, K 0.661 | Cavity from near mid-chord, closes on the foil |
| 4 deg, K 0.505 and 8 deg, K 0.675 | Cavity ends a little behind the trailing edge |
| 4 deg, K 0.345 and 8 deg, K 0.358 | Full cavity |
| 8 deg, K 1.331 | Cavity ends at about 50 % chord |
| 8 deg, K 0.971 | Cavity ends between 75 % and 100 % chord |

**Where the flow is not steady:** `kermeen1956` reports severe shaking when the cavity is about 0.5 to 1 chord long, and steady forces when it
closes behind the foil. `brennen2014` (7.9, 8.8; tests of Wade and Acosta) gives 3/4 to 4/3 chord.

## 3. Approaches

| | For | Against |
|---|---|---|
| **A. Margin and cavity panel method (chosen by Denis, 2026-12-28)** | One steady answer for each point; much cheaper than CFD | New code; drag is weak; accuracy of the forces is not proved |
| B. CFD for the full table | Forces in all states | Means of an unsteady flow; the trial misses its limits; about 2.6 core-hours for a coarse point |
| C. LES or scale-adaptive CFD | Resolves the eddies | Needs 3-D; lift still 12 to 13 % low in `ji2013`; no table is possible |
| D. The test values as a table | Real forces | One section only; no source to change them to our sections |

## 4. Part 1: the margin

- Cavitation starts where the lowest pressure of the wet flow is the vapour pressure: `K_start = -Cp_min` (`kermeen1956`, `godo2023` 2.7).
- `Cp` comes from the viscous solution of XFOIL, the tool that already makes the flap tables. Axes: incidence, flap, Reynolds number.
- Result for a strip: `K / K_start`. Below 1, the strip cavitates. No smooth step and no fitted factor.
- **Read it at the lift of the strip, not at its incidence** (decision of Denis, 2026-12-29, after gate 1): find the point of the table that has the lift, the flap and
  the Reynolds number of the strip, and take `K_start` there. `mohammedarab2022` compares at the same lift too. Cost: at high lift the warning can come too late (section 9).

**Check:** the start values of `kermeen1956` (Fig. 14 and Table IB, read from the scan, not from the OCR text) at 0, 2, 4 and 8 deg.
Limit at 0 to 4 deg: 0.15 in K (choice: the uncertainty of K in this test). Gate 1 used the same incidence. The limit stays 0.15 for the rule at the same lift.

**Known limit:** the test starts later at low speed (at 8 deg, 1.72 at 28 ft/s and 2.30 at 48 ft/s). Between 5 and 10 deg it starts at a higher K than
the pressure says. There the margin can warn too late. At 8 deg we report the difference and set no limit.

## 5. Part 2: the cavity panel method

2-D, steady, potential flow, from `kinnas1993` section 2.

| Item | Rule | Source |
|---|---|---|
| Unknowns | Constant sources and dipoles on straight panels, Green's formula, Morino's Kutta condition | eq. 13, 15 |
| Cavity surface | Constant speed `U sqrt(1 + K)` | eq. 7 |
| Cavity end | The speed falls in the last part of the cavity: `lambda` 0.1, `nu` 1, `A` 0.5; height 0 at the end | eq. 10 to 12, Fig. 3 and 6 |
| Given K | Solve for the length at which the cavity closes; take the shortest one with `d(delta)/dl < 0` | eq. 18, 19 |
| Shape | Move the panels to the cavity surface until K is within 1 % | 2.3.2 |
| Cavity start | Smooth start: thickness not negative, and no pressure below vapour pressure before the cavity | `vaz2005` 3.3 |
| Incidence | The one at which the wet potential lift is equal to the wet lift of the section table (in the test: the measured wet lift). The result at the same angle is reported too | `vaz2005` 8.3.5: compare at equal lift, not at equal angle |
| Channel walls (test only) | Panels on the two walls | `vaz2005` 8.3 |
| Lift and moment | Sum of the pressure on the foil, the cavity and its end | definition |
| Drag | The same sum, and friction on the wet part of the surface | `kinnas2003` 5.1 for the friction rule |

**Gaps, stated and not hidden:**

- `lambda`, `nu` and `A` are "arbitrary constants" in `kinnas1993`. We use the values of its figures and do not tune them. One check runs with `lambda` 0.05 and 0.2.
- The start of a real cavity depends on the boundary layer (`vaz2005` 2.10.1). At 4 deg the test cavity starts between 0.2 and 0.6 chord, so this point is a hard
  test of the start rule. One check uses the point of lowest pressure as the start.
- Potential flow gives too much wet lift, because it has no boundary layer. The incidence rule above removes this for the wet flow only.
- Potential flow has almost no drag for a closed cavity. `kinnas1993` names the wake of the cavity as future work. **We expect that drag can miss.**
- The corpus has no comparison of the lift or drag of such a method with a 2-D test. `kinnas1993` compares cavity shapes with one test and calls it not sufficient.
  `vaz2005` found much too long cavities on a 3-D wing.

## 6. Part 3: the warning

Section 11.4 replaces the last row of this table.

| Cavity length | Result |
|---|---|
| None | The wet table |
| Up to 0.5 chord | Forces of part 2 |
| 0.5 to 0.75 chord | Forces of part 2, marked "can shake" (`kermeen1956`) |
| Above 0.75 chord, or no closed cavity | No force. Text: "cavity not steady or longer than the foil; no force value" |

The simulator must do something with a strip that has no force value. That is a decision of the later simulator design. No source gives a rule for it.

## 7. Work and gates

Section 11.5 gives the new order. Steps 2 to 4 below stay valid for a cavity that closes on the foil.

1. **Margin.** XFOIL pressure at the test points. *Gate 1:* the limit of section 4.
2. **Wet panel method.** Lift without walls against the inviscid solution of XFOIL: 1 %.
3. **Cavity, compared with the source.** NACA 16006, 4 deg, length 0.4: K of the first pass 1.097 (`kinnas1993` Fig. 4). At 3 deg, length 0.4: converged K 0.731 (Fig. 6). *Gate 2:* 2 %.
4. **Cavity, compared with the test.** Rows of Table IC of `kermeen1956` where the cavity closes on the foil, in the channel:
   4 deg: K 0.736, 0.705, 0.661. 8 deg: K 1.684, 1.506, 1.331. *Gate 3:* the limits of the CFD trial, set before its runs:
   lift part of wet 0.05; change of drag 20 % or 0.005; change of moment 0.015.
5. **Warning.** 8 deg, K 0.971 must give "no force".

A miss is a miss. For each miss we also give the change of K that removes it. Results: good for lift, moment and drag; good for lift and moment only (then the table
has no cavitating drag, and says so); or not good (then only the margin goes to the simulator).

The code of part 2 goes in the package `cfd/`, as a tool that makes tables. Part 1 is `scripts/cavitation_margin.py`, beside the XFOIL runner that it uses.
There is no new dependency and no change of the simulator.

## 8. Decisions for Denis

| | Recommended | Cost if wrong |
|---|---|---|
| Cavities longer than the chord | First, before the cavity on the foil (section 11) | The work on the full cavity is lost if gate F3 misses |
| Drag misses, lift passes | Use lift and moment, no cavitating drag | Drag too low in cavitation, with a text that says so |
| Limits of gate 3 | The same as for the CFD | None; a softer limit would hide a miss |

## 9. Results of part 1 (2026-12-29)

Tool: `scripts/cavitation_margin.py` (`check`, `table`). `scripts/xfoil_hinge.py` now reads the lowest pressure too. Its hinge values are equal bit for bit
to those of the version before, in 16 sweeps (887 points) of the POC and MiniPOC flap sections.

**Rule of the check.** Test value: K where cavitation goes away (the measure that the source uses), as the mean of each group of one speed. XFOIL has the Reynolds
number of the group. The section is that of the CFD trial. This rule was written after a first look at three XFOIL points; the limit (0.15) is the one of section 4.

**Gate 1: miss.** At the same incidence, 3 of 23 groups at 0 to 4 deg are in the limit. XFOIL always gives the higher K there, so the margin warns too early.

| Incidence | Speed, m/s | Test K | XFOIL, same incidence | XFOIL, same lift |
|---|---|---|---|---|
| 0 | 10.0 / 14.9 / 19.2 | 0.45 / 0.55 / 0.57 | 0.73 / 0.73 / 0.73 | 0.69 / 0.69 / 0.69 |
| 2 | 10.2 / 14.7 / 19.0 | 0.60 / 0.71 / 0.78 | 0.91 / 0.92 / 0.92 | 0.83 / 0.83 / 0.83 |
| 4 | 10.1 / 14.6 / 17.0 | 0.75 / 0.90 / 1.01 | 1.18 / 1.19 / 1.19 | 1.01 / 1.01 / 1.00 |
| 8 | 10.0 / 12.0 / 14.7 | 1.85 / 2.06 / 2.38 | 2.91 / 2.94 / 2.97 | 1.83 / 1.82 / 1.81 |

- **At the same lift** (test lift with the channel correction, Table IA, Re 0.8e6) 11 of 23 groups are in the limit, and 10 of the 11 groups at 14.6 m/s and above
  (the other one is at 0.155). A strip of the simulator knows its lift, so this is the rule from now on (section 4). It was chosen after the result was known.
  Gate 1 stays a miss, and the new rule does not pass the limit either: 12 of 23 groups are out of it.
- **Below about 13 m/s** the test starts later than the lowest pressure says: the margin warns up to 0.27 in K too early. XFOIL has no effect of speed that explains this.
- **At 8 deg** and the same lift the margin is right at 9 to 10 m/s and warns too late above: 0.57 in K at 14.7 m/s. The peak at the nose is narrow there.
- **Trailing edge:** a closed edge in place of the open one (0.25 % chord) lowers K_start by 0.02 at 0 deg, 0.09 at 4 deg and 0.41 at 8 deg. The edge of the model of the test is not known.

**The sections of the boats** (transition forced, middle Reynolds number). Lift coefficients with no cavitation:

| POC main foil, 0.5 m deep | 25 kt (K 1.23) | 30 kt (K 0.86) | 35 kt (K 0.63) |
|---|---|---|---|
| Flap 0.6 deg | -0.03 to 0.84 | 0.05 to 0.71 | 0.11 to 0.48 |
| Flap 5.4 deg | 0.15 to 0.66 | none | none |
| Flap 10.2 deg | none | none | none |

| MiniPOC front foil, 0.3 m deep | 8 m/s (K 3.13) | 10 m/s (K 2.00) | 12 m/s (K 1.39) |
|---|---|---|---|
| Flap 1.8 deg | -0.60 to 1.24 | -0.34 to 1.04 | -0.16 to 0.88 |
| Flap 10.6 deg | -0.28 to 1.40 | -0.01 to 1.23 | none |

**The flap hinge starts it.** With flap down, the lowest pressure is on the upper side at the hinge (0.65 chord on the POC, 0.61 on the MiniPOC). It is a corner in the model:
the value changes by up to 5 % with the count of panels, and it depends on the real shape there. The gaps of the real flaps are open; the model has no gap.
Cavitation at a hinge is real: a water tunnel test of a NACA 16-309 with a sealed flap found it, at the pressure of a wind tunnel test with
forced transition (`grumman1965` 3.3.8.5). We have not compared our hinge values with a test.

**A second source for the rule.** `mohammedarab2022` uses the same rule, the same tool and the same settings (XFOIL, `Ncrit` 9, transition at 0.05) on the NACA 0012 at Re 1e6, with
no flap and with a 5 deg flap at 0.70 chord. It compares at the same lift, and reports good agreement with its tunnel, mainly at low lift. Our margin gives its XFOIL curves (read by eye
from its Fig. 15). In that case the lowest pressure is near the nose and not at the hinge.

## 10. Second test of the margin: NACA 66(1)-012 (rule written before the first XFOIL run, 2026-12-29)

Source: `kermeen1956a` (Report 47-7, the same tunnel, chord 3.30 in). Denis approved this check. The rule "same lift" was chosen after the result of the NACA 4412,
so it needs a test that we did not see.

- **Test values:** the line of the start of cavitation on the upper side in Fig. 5, at 0 to 7 deg, 40 ft/s, read from the scan. The report has no table of these values.
- **Lift:** the measured wet lift of the same incidence at 41.2 ft/s (Re 1.185e6), corrected for the channel.
- **Margin:** XFOIL at Re 1.185e6 with our settings (transition forced at 0.05, `Ncrit` 9), read at the lift of the test.
- **Limit:** 0.15 in K at 0 to 4 deg (5 points). At 5 to 7 deg we report the difference and set no limit. The check passes when all 5 points are in the limit.

**Result: miss.** 2 of 5 points are in the limit.

| Incidence | Lift | Test K | XFOIL, same lift | Difference | Lowest pressure, x / c |
|---|---|---|---|---|---|
| 0 | -0.002 | 0.346 | 0.334 | -0.012 good | 0.59 |
| 1 | 0.091 | 0.374 | 0.394 | +0.020 good | 0.19 |
| 2 | 0.184 | 0.450 | 0.683 | +0.233 miss | 0.01 |
| 3 | 0.247 | 0.609 | 0.947 | +0.338 miss | 0.01 |
| 4 | 0.331 | 0.953 | 1.370 | +0.417 miss | 0.01 |
| 5 | 0.416 | 1.432 | 1.878 | +0.446 | 0.00 |
| 6 | 0.503 | 2.032 | 2.505 | +0.473 | 0.00 |
| 7 | 0.582 | 2.724 | 3.159 | +0.435 | 0.00 |

- With the lowest pressure away from the nose the margin is right. With a narrow peak at the nose it warns too early, by 0.23 to 0.47 in K.
- The reason is not our section or our settings: nose radius 10 % smaller or larger, 161 to 401 points, `Ncrit` 4 and transition at 0.01 change K_start by 0.08 or less.
- **A source for the reason:** `shen1989`, NACA 66 (MOD) at 3 deg, computed -Cp_min 1.135. Smooth model: start at 0.58 (9.15 m/s) and 0.74 (18.3 m/s).
  With roughness at the nose: 1.130 and 1.236. The water holds tension on the smooth model; rough spots start the cavity at the lowest pressure.
  `hydrofoilhandbook1954vol2` chapter 12.2 shows the same delay at narrow peaks, and says that the lowest pressure cannot predict the start reliably there.
- Whether the noses of our boats act as smooth or as rough is not known. For a rough nose the margin is right by `shen1989`; for a smooth one it is on the safe side here.
  The NACA 4412 at 8 deg stays the opposite case: the margin warns too late above 10 m/s (section 9).
- We add no correction. The Handbook has a statistical one for this delay (its eq. 12.11). It would remove the safe side, and `shen1989` shows no delay with a rough nose.

## 11. The full cavity comes first (2026-12-29)

### 11.1 Reason

`srivastava2024` compares a 2-D panel method and CFD with one water tunnel test (circular arc foil, sharp nose, cut tail).

| Subject | Result |
|---|---|
| Lift of the panel method, 10 deg | Correct trend, 6.8 to 16.4 % difference |
| Drag of the panel method, 10 deg | The best of all methods at low K, and the only one with the correct trend |
| Range of the panel method | Not above K 0.6 in that test: the cavity is not steady there |
| CFD with the Schnerr-Sauer model (the model of our trial) | Lift too low at low K. All CFD drag is too high at low K |
| CFD with k-omega and a full Rayleigh-Plesset model | The best lift, but the cavity shape is wrong |
| Cost of one point | Panel method: 1 processor, 15 s. CFD: more than 200 processors, 2.5 days |

Thus a panel method is best where the cavity closes behind the foil. Section 6 gave no force there.

### 11.2 Is there a better model?

| Model | Finding | Decision |
|---|---|---|
| Panel method with the boundary layer of XFOIL | Exists for a cavity on the foil and behind it (`kinnas2003` cites Kinnas, Mishima, Brewer 1994). For a full cavity, the effect of viscosity on the cavity is negligible (`kinnas2003` 2.2.5) | Not necessary for the full cavity. Part of the method for a cavity on the foil from the start, with its measured accuracy (section 12) |
| Other cavity model in OpenFOAM | v2412 has Kunz, Merkle and Schnerr-Sauer only. It has no full Rayleigh-Plesset model | Not now |
| CFD of `vernengo2017` (Kunz model, k-epsilon) | Good trends against a test of a 3-D foil with a sharp nose, K 0.1 to 0.5, thus at low K | It does not cover K 0.6 to 0.9 |
| 2-D tables in a lifting line, `vernengo2017` | About 4 % from 3-D CFD in lift and drag up to 5 deg, below 10 % above that | Supports section tables in our strips |

**Gap:** we found no method with proved steady forces for a cavity of about 0.75 to 1.33 chord. The flow itself is not steady there (`brennen2014` 8.8, `kermeen1956`).

### 11.3 Method for the full cavity

The method of section 5, with these differences:

| Item | Rule | Source |
|---|---|---|
| Cavity surface | Upper surface from the start point, and both sides of the cavity behind the foil. Speed `U sqrt(1 + K)` | `fine1992` 2.3 |
| Cavity end | Curved end plate, equation C.4. Its lengths are 0.073 (lower) and 0.10 (upper) of the cavity length, the values of Table C.2 | `fine1992` C.2.1, Table C.2 |
| Joint of cavity and end plate | The pressure is smooth. This is an equation, see below | `fine1992` C.2.1 |
| Given K | Solve for the length at which the cavity closes | `fine1992` B.2.2, `kinnas2003` eq. 16 |
| Cavity start on the upper side | Smooth start, as in section 5 | `kinnas2003` 2.2.5 |
| Cavity start on the lower side | The trailing edge. If the pressure before it is below vapour pressure, the result has a mark "lower side cavitates" | `fine1992` B.1.2 names this limit |
| Drag | Pressure on the foil surface, and friction on the wet part | `kinnas2003` 5.1: friction for the Reynolds number on the wet part, no formula. We use the ITTC 57 line of the simulator (`walree1999` 2.7) on the wet length: our choice |
| Channel walls (test only) | Images of the panels in the two walls, as a closed form. The test forces have no wall correction in cavitating flow | `brewer1997` (images), `kermeen1956a` |

The free constants of the end have a small effect on the forces: with four sets, lift 0.246 to 0.250 and drag 0.022 in all (`fine1992` Table C.1). The other end model gives 0.230 and 0.021 (Table C.2).
K and the volume of the cavity change much more (K 0.130 and 0.205 in Table C.2). **So the lift at a given K can depend on the end model.** One check runs with both models.

**Change from `fine1992`: one solution, not a family.** Its scheme moves the panels in steps and picks the lengths of the end plate by hand until the pressure is smooth.
Without that condition the speed is infinite at the joint, and one length has many values of K. We make the smooth pressure an equation at each of the two joints and solve all equations together (Newton).
Then the lengths of the end plate have almost no effect: 0.03 to 0.12 of the cavity length change K and lift by less than 1 % (flat plate, 6 deg). This replaces the check with the second end model.
The equations also have solutions where the two sides cross near the end. They are not a flow, and the tool refuses them.

**Known risks:** our foils have a round nose, so the start point is not fixed as on the sharp nose of `srivastava2024`. The test uses K from the vapour pressure. The measured pressure
in a full cavity is 28 % higher (`kermeen1956`), which is about 0.016 in K at 9.1 m/s (with 2.34 kPa vapour pressure, water at 20 deg C, our assumption). It is small, and we do not correct it.

### 11.4 What the table says for each state

| State | Lift and moment | Drag |
|---|---|---|
| No cavity | Wet table | Wet table |
| Cavity closes on the foil, up to 0.75 chord | Section 6, only if gate 3 passes | The same |
| Cavity 0.75 to 1.33 chord | No single value. The two ends of the range: the wet lift, and the lift of the shortest steady full cavity. Text: "cavity not steady" | **No value and no range** |
| Cavity longer than 1.33 chord | Force of 11.3, with its measured error | The same |

The limits 0.75 and 1.33 are 3/4 and 4/3 of `brennen2014` (8.8).

**Why no range for drag:** in the test (`kermeen1956` Table IC) the drag has its maximum between the two states. At 8 deg: wet 0.031, maximum 0.114 at K 0.971, and 0.087 at K 0.510 with a full cavity.
A range from the two ends would give a drag that is too low. The lift stays in the range at 4 deg. At 8 deg it is at most 3 % above the wet lift (1.131 and 1.102).

### 11.5 Work and gates

1. **Flat plate.** Lift and K for lengths of 1.5, 2 and 4 chords against the linear solution of Tulin (`brennen2014` eq. 8.46, 8.47), at 1 deg, where the linear theory is valid. *Gate F1:* 5 % (choice).
2. **Source case.** NACA 16005 with an a = 0.8 mean line, camber 0.03, 4 deg, length 1.5, start 0.01: K 0.205, lift 0.230, drag 0.021 (`fine1992` Table C.2). *Gate F2:* 2 % for K and lift, 0.001 for drag (the last digit).
3. **Test, NACA 4412,** in the channel: 4 deg at K 0.407, 0.345, 0.260; 8 deg at K 0.510, 0.358, 0.218 (`kermeen1956` Table IC; the cavity ends behind the foil below K 0.53 and 0.79).
   The changes of drag and moment are from the wet flow of the same tool. The same incidence as in the test is reported and not counted.
   One point was seen before this rule was written: 8 deg, K 0.358, same angle (lift 0.294, test 0.326).
   *Gate F3:* the limits of the CFD trial: lift part of wet 0.05; change of drag 20 % or 0.005; change of moment 0.015. A point with a computed length below 1.33 chord is reported and not counted.
4. **Test, NACA 66(1)-012** (`kermeen1956a` Fig. 7): the points with a full cavity in its Fig. 5. The values and the rule are read and committed **before** the first run of the tool on this foil. Same limits.
5. **Cavity on the foil:** section 12.
6. **Extra check, plate at K 0.** Long cavities must go to the exact force `2 pi sin(a) / (4 + pi sin(a))` (`hydrofoilhandbook1954vol2` eq. 3.5): 3 % at 20 chords (choice).

A miss stays a miss. The measured miss of steps 3 and 4 is the error that the table shows.
If gate F3 misses, the simulator gets the margin and the text only.

### 11.6 Effect for the boats

The POC main foil at 30 to 35 kt is at K 0.86 to 0.63 (0.5 m deep, section 9). A section that cavitates there can have a cavity on the foil or a cavity that is not steady. **The full cavity alone does not give the forces of the POC at 35 kt.**
It gives the lower end of the lift range there. It gives forces for deeper cavitation: more speed, more flap or more incidence.

## 12. The cavity on the foil, with a boundary layer (2026-12-29, design only)

Sections 5 to 7 use potential flow only for a cavity that closes on the foil. New documents in the corpus show that this is not sufficient. The boundary layer is thus part of the method from the start.

### 12.1 What the tests show

`brewer1995` Tables 5.1 and 5.2: symmetric foil, 12 % thick, chord 0.305 m, 8 m/s, Re 2.68e6, 3.5 deg, MIT channel. The method is a panel method with the boundary layer of XFOIL. The cavity length is an input.

| Cavity length | Lift test | Lift code | Drag test | Drag code | K test (3 measures) | K code, with and without boundary layer |
|---|---|---|---|---|---|---|
| 0 (3.25 deg) | 0.362 | 0.368 | 0.0119 | 0.0102 | | |
| 0.1 | 0.406 | 0.393 | 0.0164 | 0.0172 | 1.02, 1.12, 1.20 | 0.99, 1.06 |
| 0.2 | 0.404 | 0.407 | 0.0190 | 0.0182 | 0.91, 0.99, 1.01 | 0.86, 0.92 |
| 0.3 | 0.423 | 0.409 | 0.0208 | 0.0184 | 0.84, 0.93, 0.85 | 0.81, 0.86 |
| 0.4 | 0.462 | 0.425 | 0.0261 | 0.0183 | 0.81, 0.88, 0.87 | 0.80, 0.84 |

- Up to 0.3 chord the code has the lift within 3.3 % and the drag within 12 %. At 0.4 chord the lift is 8 % low and the drag 30 % low. The code has no loss of momentum at the cavity end (`brewer1995` 6.3).
- `krishnaswamy2000` Table 5.6 and 5.7, NACA 66 (MOD), 4 deg, length 0.36: lift 0.670 in the test, 0.786 with the panel method alone, 0.623 with the boundary layer. K 0.91, 1.11 and 0.955.
- `pellone2000`: without a wake behind the cavity the lift is much too high. Its thickness factor is fitted to a test, so we do not use it as a source for a constant.

### 12.2 Method

| Step | Rule | Source |
|---|---|---|
| Cavity shape | Panel method of section 5 | `brewer1997` |
| Boundary layer | XFOIL equations on the foil and on the cavity, as one body. No friction on the cavity | `brewer1997` |
| Start point | A small distance behind the laminar separation of the wet flow | `brewer1995` (from Franc and Michel) |
| Drag | Drag of the cavity in potential flow, and the momentum thickness far behind the foil | `brewer1995` |

### 12.3 Gate, and what the table says

*Gate B:* `brewer1995` Table 5.1 and 5.2 at lengths 0.1, 0.2 and 0.3, with the length as input: lift 5 %, drag 15 %, K not more than 0.05 outside the three measures (choices, from the errors of the source code).
After that, the points of section 7, step 4, with the limits there.

| Cavity length | Table |
|---|---|
| Up to 0.3 chord | Forces, with the measured error |
| 0.3 to 0.75 chord | Forces with the mark "less certain", and the text "drag probably too low" |
| 0.75 to 1.33 chord | Section 11.4: not steady |

**Gap:** Brewer gives the length and finds K. The simulator gives K. The error in K moves the length, so the error at a given K is larger than the table above shows. The points of step 4 measure it.

## 13. Results of the full cavity (2026-12-29)

Tool: `cfd/hydrosandbox_cfd/cavity.py`. Checks: `scripts/full_cavity.py`. One point needs 20 to 150 s on one core; a point near the choked channel needs more.

| Gate | Result |
|---|---|
| F1, plate at 1 deg, 1.5, 2 and 4 chords | **Good.** K and lift within 5 % of the linear solution |
| Plate at K 0 | **Good.** 1.7 % (5 deg) and 2.1 % (20 deg) from the exact force at 20 chords. More panels: 2.9 % and 2.1 % |
| F2, source case | **Miss.** K 0.217 (source 0.205), lift 0.251 (0.230). Drag 0.0204 (0.021) is good |
| F3, NACA 4412 | **Miss.** No point that counts is in the limits |
| F4, NACA 66(1)-012 | **Miss.** One point counts: lift part and moment are good, drag misses |
| Finding of F3 on the foil of F4: same angle | **Good.** 3 of 3 points in lift 0.05 and drag 20 % |

F2: the source picks the end plate by hand, and its two end models give K 0.130 and 0.205. Our joint condition gives one value. The plate has an exact answer, so F1 and the check at K 0 say more about our tool than F2.

### 13.1 Gate F3

Values in brackets are the test. "Part" is the lift divided by the wet lift.

| Test angle, K | Incidence in the tool | Length | Lift part | Lift | Drag | Moment |
|---|---|---|---|---|---|---|
| 4 deg, 0.260 | 2.14, equal lift | 1.47 | 0.02 (0.16) | 0.019 (0.126) | 0.039 (0.038) | -0.053 (-0.035) |
| 8 deg, 0.358 | 4.71, equal lift | 1.45 | 0.20 (0.30) | 0.222 (0.326) | 0.060 (0.066) | -0.064 (-0.047) |
| 8 deg, 0.218 | 4.71, equal lift | 2.42 | 0.05 (0.17) | 0.051 (0.187) | 0.042 (0.048) | -0.038 (-0.028) |
| 4 deg, 0.345 | 4, not counted | 1.41 | 0.19 (0.32) | 0.188 (0.256) | 0.055 (0.045) | -0.064 (-0.055) |
| 4 deg, 0.260 | 4, not counted | 1.77 | 0.08 (0.16) | 0.077 (0.126) | 0.045 (0.038) | -0.046 (-0.035) |
| 8 deg, 0.510 | 8, not counted | 1.42 | 0.32 (0.47) | 0.474 (0.519) | 0.104 (0.087) | -0.088 (-0.081) |
| 8 deg, 0.358 | 8, not counted | 1.93 | 0.20 (0.30) | 0.294 (0.326) | 0.079 (0.066) | -0.056 (-0.047) |
| 8 deg, 0.218 | 8, not counted | 8.0 | 0.10 (0.17) | 0.150 (0.187) | 0.057 (0.048) | -0.034 (-0.028) |

At equal lift, three points have a cavity shorter than 4/3 chord (4 deg at K 0.407 and 0.345; 8 deg at K 0.510). At the same angle this is so for 4 deg, K 0.407.

- **The rule "equal lift" is wrong for a full cavity.** It takes the effect of the boundary layer on the wet lift away. A full cavity does not have this effect (`kinnas2003` 2.2.5). The same angle is nearer in lift at all three points.
- **At the same angle** the lift is 0.03 to 0.07 too low, the drag 15 to 22 % too high.
- **The start point has a large effect.** 8 deg, K 0.358: start at 0.02 (smooth), 0.10 and 0.20 chord gives lift 0.294, 0.317 and 0.413, and drag 0.079, 0.077 and 0.069. The test has 0.326 and 0.066.
  A real cavity starts behind the laminar separation of the boundary layer (`brewer1995` 3.6), thus aft of the smooth point. This moves lift, drag and moment to the test.
- **The channel is almost choked** at 8 deg: a cavity of 9 chords has K 0.214 to 0.217, and the test point is at 0.218. The test at low K is thus also a test of the channel.
- 45 panels in place of 30 behind the foil change the lift by 0.0002. With 60 panels on the wet side the tool finds no solution at 8 deg: a limit of the tool.

### 13.2 Gate F4: rule, written before the first run on this foil

NACA 66(1)-012, 6 and 8 deg, K 0.5, 0.4 and 0.3, channel 4.24 chords. The values are `TABLE_66` in `cfd/hydrosandbox_cfd/kermeen.py`, read from the scan of `kermeen1956a` (Fig. 4, 7, 8, 10).
4 deg is not used: the start of the cavity was not stable there.

- *Gate F4* is as approved: equal lift, the limits of F3. After F3 we expect a miss.
- **Test of the finding above.** At the same angle we compare the forces and not their change: lift 0.05 and drag 20 % of the test (choices). It passes with all points longer than 4/3 chord in the limits. It does not replace gate F4.

### 13.3 Gate F4: result

At equal lift (4.23 deg and 5.54 deg) five of the six points have a cavity shorter than 4/3 chord. One point counts:

| Test angle, K | Incidence in the tool | Length | Lift part | Change of drag | Change of moment |
|---|---|---|---|---|---|
| 8 deg, 0.3 | 5.54 | 1.35 | 0.140 (0.149) good | 0.036 (0.022) miss | 0.016 (0.011) good |

**Test of the finding, same angle.** Three points are longer than 4/3 chord. All are in the limits:

| Angle, K | Length | Start | Lift | Drag | Moment |
|---|---|---|---|---|---|
| 6 deg, 0.3 | 1.41 | 0.003 | 0.097 (0.096) | 0.048 (0.045) | 0.004 (0.014) |
| 8 deg, 0.3 | 1.78 | 0.002 | 0.112 (0.101) | 0.057 (0.052) | 0.009 (0.022) |
| 8 deg, 0.4 | 1.43 | 0.002 | 0.228 (0.197) | 0.075 (0.064) | -0.014 (0.004) |

After the first run we changed the tool once: the search for the start began at 0.002 chord, and at 8 deg the smooth start is nearer to the nose. It now begins at 0.0005. The rule is the same. At 8 deg a start between 0.0003 and 0.002 changes the lift by 0.005.

The same limits on the NACA 4412 at the same angle (after the fact, thus no test): 4 of 5 points are good. 4 deg, K 0.345 misses (lift 0.068 too low, drag 22 % too high).

### 13.4 What it means

- With the same angle, the tool gives the lift of a full cavity with an error up to 0.07, on both sides, and a drag that is 5 to 22 % too high. The moment is 0.006 to 0.018 too much nose down.
  In these flows the lift is only 0.1 to 0.5, so 0.05 is up to half of the lift.
- The test foils are in a channel that is almost choked. Our boats have no channel. The tool without walls has only the plate as a check.
- By section 11.5 the simulator gets the margin and the text only. A change of this rule is a decision for Denis.
- The NACA 66 has its start fixed at the nose, and there the tool is good. On the NACA 4412 the start is free, and there it misses most. The boundary layer of section 12 gives the start point (laminar separation).
  **So the same step can improve the full cavity and gives the cavity on the foil, which is the state of the POC at 30 to 35 kt (section 11.6).**

## 14. The cavity on the foil with a boundary layer: what was built, and gate B (2026-12-29)

The code is `partial.py` (cavity in potential flow), `layer.py` (boundary layer) and `scripts/partial_cavity.py` (gates).

### 14.1 Method, as built

1. **Cavity in potential flow** (`kinnas1993`, section 2). Input: start and length. Output: K and the shape. End law: eq. 11, lambda 0.1.
2. **Boundary layer** on the foil, the cavity and the wake: `drela1989` eq. 21 to 29 with the closure relations of `drela1987`. The cavity has no friction (`brewer1995` 3.1.2).
   Growth of the waves before transition: `zhang2022` eq. B.5 to B.9. All equations are solved together with Newton's method.
3. **Kutta condition as a separate equation:** equal speed on the two sides of the trailing edge (`drela1989` eq. 8). Without it the method found a second solution
   (NACA 4412, 3.25 deg: lift 1.18, XFOIL 0.81): Green's formula is true for each circulation.
4. **K** is the mean of `-Cp` over the cavity in front of its closing part. With a boundary layer the pressure is only about constant (`krishnaswamy2000` 5.4).
5. **Drag** = cavity drag in potential flow + 2 times the momentum thickness 5 chords behind the foil (`brewer1995` eq. 3.41 to 3.43).
   Cavity drag: the foil below the closing part has the pressure of the cavity, not the higher one on the outer side.

Point 4 and the last line of point 5 are definitions of this design. They were written down after the first look at the numbers of gate B.

### 14.2 Checks of the parts

| Check | Result |
|---|---|
| Laminar layer on a flat plate and at a stagnation point | Within 1 % and 2 % of the exact solutions |
| Seven wet cases (NACA 0012, 4412, section of Brewer) against XFOIL with its finest panels | Lift within 1.5 %, drag within 5 % |
| Wet foil of Brewer, 3.25 deg | Lift 0.361 (test 0.362, his code 0.368). Drag 0.0103 (test 0.0119, his code 0.0102) |
| Cavity, gate 2, NACA 16006, 3 deg, length 0.4 | K 0.730 (source 0.731): good |
| Cavity, gate 2, first pass at 4 deg | K 1.018 (source 1.097): **MISS**, 7 %. Cause not known. The first pass is 1.04 times the last one here and in Fig. 3 of the source |
| Cavity, lift against `krishnaswamy2000` | Within 2.5 % |
| Cavity drag against `krishnaswamy2000` | About 10 times his value. His formula, on a closed body in potential flow, gives 0. Not used as a check |

XFOIL with its default panels gives up to 7 % less lift for these sections. The reason is the size of its panels at the trailing edge.

**Limit:** a thin nose at a high incidence (section of Brewer, 6 deg) has no solution in this method.

### 14.3 Gate B

Lift limit 5 %, drag limit 15 %, K not more than 0.05 outside the three measures.

| Length | Lift (test; his code) | Drag (test; his code) | K (range of the test) |
|---|---|---|---|
| 0 | 0.361 (0.362; 0.368) good | 0.0103 (0.0119; 0.0102) good | |
| 0.1 | 0.404 (0.406; 0.393) good | 0.0100 (0.0164; 0.0172) **MISS** | 1.12 (1.02 to 1.20) good |
| 0.2 | 0.426 (0.404; 0.407) **MISS**, +5.7 % | 0.0110 (0.0190; 0.0182) **MISS** | 0.98 (0.91 to 1.01) good |
| 0.3 | 0.452 (0.423; 0.409) **MISS**, +6.9 % | 0.0114 (0.0208; 0.0184) **MISS** | 0.92 (0.84 to 0.93) good |
| 0.4, not counted | 0.482 (0.462; 0.425), +4.2 % | 0.0117 (0.0261; 0.0183) | 0.88 (0.81 to 0.88) |

- The boundary layer is necessary: without it the lift is 0.50 to 0.52, which is 13 to 25 % too high.
- The number of panels changes K and lift by less than 1 %.
- **The drag is 39 to 45 % too low.** The method has no momentum loss at the end of the cavity. `brewer1995` (5.2.3, 6.3) names the same gap in his code.
  We found no source with a law for this loss.

### 14.4 Rules for gate 3, written before its first run

- NACA 4412 in the channel of `kermeen1956`, at the six points of section 7, step 4, with its limits. Input is K. The length is the longest one up to 0.75 chord that gives this K.
- Counted: the incidence at which the wet lift of this method is the measured one (the rule of section 10). For information: the angle of the test.
- Start of the cavity: where a laminar layer separates on the wet foil (`brewer1995` 3.6), or before it, where the wet pressure falls to the vapour pressure.
  Without the second part, water in front of the cavity would have a pressure below vapour. His code finds the start again with the cavity in place; this method does not.
- Amplification at transition 9, no trip: `kermeen1956` gives no turbulence of the tunnel. This is a choice.

### 14.5 Gate 3: result

**No result at the six points.** The method gives no forces when K is the input. All points are a **MISS**.

| Points | Incidence | Start by the rule | Why there is no result (8 lengths each) |
|---|---|---|---|
| 4 deg, K 0.736, 0.705, 0.661 | 2.80 | x 0.009 to 0.013 | The surface of the cavity would be in the foil, at each length |
| 8 deg, K 1.684, 1.506 | 5.95 | x 0.001 to 0.002 | The boundary layer has no solution (13 of 16), in the foil (1), the passes grow (2) |
| 8 deg, K 1.331 | 5.95 | x 0.000 | In the foil (7), the passes grow (1) |

With the angle of the test (4 and 8 deg) there is also no result.

Two changes after the first run, with no effect on the rules: a start in front of x = 0 is put at the nose, and a cavity with its surface in the foil is refused.
Before the second change the potential flow gave a K for such a shape.

**One other start, for information (after the result, not counted):** start only at the laminar separation (x 0.43 at 2.80 deg, 0.36 at 5.95 deg), layer turbulent 0.02 behind it.
Two of the six points then have a result: 4 deg, K 0.736 (lift part 0.999, test 0.959: good) and K 0.705 (1.009, test 0.932: miss).
The change of drag is almost 0 there; the test has +0.006 and +0.012: miss. At 5.95 deg the largest K is 1.02, far below the 1.33 to 1.68 of the test: that cavity starts at the nose.

### 14.6 What it means

- The boundary layer removes the lift error of the potential flow. With the start and the length of the cavity from a test, lift is within 7 % and K within the measured range.
- The drag is too low in each case, by about 40 % or more. The loss at the end of the cavity is not in the method, and we have no source for it.
- The simulator knows K, not the start and the length. The start decides the result, and we have no rule for it that works on the NACA 4412.
- So this method does not make a table for the simulator. By section 7 only the margin and the warning go there.
- Without a law for the loss at the end of the cavity and a rule for its start, more numerical work on this method does not change this.

### 14.7 The drag miss, looked at again with `villeneuve1993` (2026-12-29)

R. Villeneuve, MIT thesis, 1993: a foil 4 % thick with 2 % camber, chord 18 inch in the 20 inch channel, 5.8 m/s. It has the lift, the drag and the layer behind the cavity. The computed values are from his panel method with
the equations of XFOIL, with no added loss at the end of the cavity.

| Incidence, length | Lift (test; code) | Drag (test; code) | K, printed | K from the tunnel pressure (ours) |
|---|---|---|---|---|
| 5 deg, 0.36 | 0.882; 0.926 | 0.019; 0.018 | 1.22 | 1.02 |
| 5 deg, 0.20 | 0.861; 0.883 | 0.011; 0.010 | 1.28 | 1.20 |
| 8 deg, 0.20 | 1.361; 1.468 | 0.028; 0.031 | 1.31 | 1.92 |
| 8 deg, 0.10 | 1.356; 1.438 | 0.0161; 0.015 | 4.06 | 2.45 |

- **Do not use the printed K at 8 deg.** It does not agree with the pressure and the speed of the tunnel. With our K, the two cavities of 0.20 chord have the same lift / K (0.71 and 0.72); with the printed K 1.04 and 0.67.
  Our K has no correction for the height of the pressure tap (not given) and uses water at 20 deg C (assumption).
- **The layer behind the cavity** (Fig. 4-14, 4-20, 4-23, read by eye): just behind the cavity the measured momentum thickness is 15 to 30 % above the code. From 0.6 chord on it is equal or lower.
  So on this thin foil the test does not show a large loss that the code does not have.
- His code used the measured length, and a closing zone that he changed for each run until K was right. It is not a prediction from K.

**Where our drag is low** (0.2 chord, section of Brewer):

| Part | Our method | `brewer1995` (Fig. 6-2 and Table 5.1) |
|---|---|---|
| Boundary layer | 0.0089 | 0.0100 |
| Cavity | 0.0021 | about 0.008 |

Almost all of the miss is in the cavity part. One other reading of his eq. 3.42 (the pressure of the closing zone acts on the foil) gives 0.0014 to 0.0045 for 0.1 to 0.4 chord, in place of 0.0004 to 0.0043.
More panels do not change it. We cannot get his value again and do not know why. So 14.6 says too much: the missing loss can be one reason, but his code agrees with the test up to 0.3 chord without it.

**A rule that failed.** In the test of Brewer the extra drag is 0.034 to 0.042 times K times the length. We wrote the rule `0.038 K l` down and then read the NACA 66(1)-012 (`kermeen1956a` Fig. 5 and 8, by eye)
at 4 to 8 deg and lengths of 0.25, 0.50 and 0.75 chord. Limit: 0.005 or 20 %. **Miss: 3 of 15 points are good.** The factor goes from 0.00 at 4 deg to 0.11 at 8 deg. The extra drag depends on the incidence also.

## 15. A ceiling for the lift (rule written on 2026-12-29, before the first calculation)

Approved by Denis on 2026-12-29. It needs no cavity shape and no CFD. It gives lift only.

### 15.1 What we knew when we wrote this

We saw the pattern first, by eye: in the lift curves of `Jones and MacKay 1979` (Fig. 11), the curves of all flap angles come together where the lift falls. We also knew the ratio lift / K for all
four sections (brief, section 11), and we made rough estimates by hand for rules R1 and R2. We expect R1 to be too high at low K, because the lower side loses pressure too. Thus this is not a blind test.
There is no factor to fit in any rule.

### 15.2 Rules

`Cp_low` is the pressure on the lower side in wet flow, from the viscous solution of XFOIL (transition forced at 0.05, `Ncrit` 9), at the flap angle of the test. `P` is its mean over the chord.

| Rule | Lift coefficient | Reason |
|---|---|---|
| R1 (the one that Denis approved) | `min(wet lift, K + P)`, with `P` at the wet lift of the test | The pressure on the upper side is not below the vapour pressure, so its part of the lift is at most K |
| R2 | `min(wet lift, L)`, where `L = K + P(L)`: `P` at the reduced lift | The same, and the lower side has the pressure that goes with the lift that stays |
| B, for comparison only | `min(wet lift, K)` | The simplest rule. No source |

The bound itself is only the definition of the lift and of K. That the lift is **at** the bound is the hypothesis. No source in the corpus gives it.

**Where the lift starts to fall:** R3, the rule of the Navy, Volume II, 3.3.8 and 3.8 (foils.org 71213): `K_fall` is the highest of `-Cp` of the upper side at these places.
No flap: 15 % chord and the worst place at mid-chord. Flap: 5 % chord in front of the hinge, and the worst place at mid-chord. We take mid-chord as 0.30 to 0.70 chord (choice; the source does not say it).

XFOIL is read at the lift of the test (section 4), not at its incidence.

### 15.3 Test data

| Section | Source | Points |
|---|---|---|
| NACA 4412 | `kermeen1956` Table IC, 4 and 8 deg | All rows below the wet row |
| NACA 66(1)-012 | `kermeen1956a`, 6 and 8 deg | K 0.5, 0.4, 0.3 |
| NACA 16-309, sealed flap 25 % | Jones and MacKay 1979, Fig. A13 to A19 | All flap angles and incidences with a wet lift of 0.2 or more, and K 1.26 and below |
| NACA 64A309, sealed flap 25 % | Baloga 1979 in `grumman1965` Fig. 3.3.5-1 and -2 | The same |

Below a wet lift of 0.2 the lower side can cavitate first. The rules do not apply there. The wet lift is the lift at the highest K of the test.

### 15.4 Limits

The error is the calculated lift minus the test, divided by the wet lift.

- **Good:** each point of each section is in 0.05 (section 5; 0.02 in the lift coefficient where that is larger, for the reading error).
- **Useful, with a known error:** for each of the four sections, 9 of 10 points are in 0.10. The largest error goes in the text.
- **Miss:** all other results. One section that fails is a miss: we could not know which of the two our sections are.
- **R3:** the test value of `K_fall` is the K at which the lift is 5 % below the wet lift. Good: each value is in 0.15 in K.

A miss stays a miss. We do not change a rule after the result and call it a test. A change needs a section that is not in this table.

### 15.5 Result (2026-12-29): a miss for all rules

`pixi run -e tables python scripts/lift_ceiling.py --rows` (about 40 s). Test data in `cfd/hydrosandbox_cfd/flap_tests.py` and `kermeen.py`. 180 points: 4412 21, 66(1)-012 6, 16-309 127, 64A309 26.

**All points.** The table has the part of the points in 0.10, and the largest error. The limit for "useful" is 90 % in each column.

| Rule | 4412 | 66(1)-012 | 16-309 | 64A309 | Result |
|---|---|---|---|---|---|
| R1 (approved) | 43 %, +0.38 | 0 %, +0.51 | 62 %, +1.52 | 58 %, +0.43 | **Miss** |
| R2 | 67 %, +0.21 | 0 %, +0.43 | 72 %, +1.52 | 77 %, +0.22 | **Miss** |
| B | 90 %, +0.17 | 0 %, +0.40 | 69 %, +1.52 | 73 %, +0.43 | **Miss** |

The numbers of all points look better than the rules are, because each rule is right by definition while the lift is still wet. **Only the points where the test has lost more than 5 % of the lift** (mean error; points in 0.10):

| Rule | 4412 | 66(1)-012 | 16-309 | 64A309 |
|---|---|---|---|---|
| R1 | +0.21; 2 of 14 | +0.46; 0 of 6 | +0.29; 13 of 47 | +0.27; 1 of 11 |
| R2 | +0.07; 7 of 14 | +0.34; 0 of 6 | +0.16; 25 of 47 | +0.07; 6 of 11 |
| B | +0.02; 12 of 14 | +0.34; 0 of 6 | +0.19; 21 of 47 | +0.09; 6 of 11 |

- **The hypothesis is wrong as a general rule.** The lift does not stay at the bound. It falls below it, by up to half of the wet lift, on the section with no camber and on the sections with little or no flap.
- The error is almost always to the unsafe side: too much lift.
- R2 is close where the flap is 5 deg or more and the incidence -1 deg or more: 17 of 22 points of the two flapped sections in 0.10. We saw this after the result. It is not a test.
- **No rule gives the rise before the fall.** With a flap the lift goes above the wet value first: +33 % at 1 deg, flap 10 deg, K 0.90 (0.979 for 0.738), and +32 % at 2 deg, flap 5 deg, K 0.85.
- At -4 deg with flap 7.5 deg the lift becomes negative at K 0.33 (-0.13; wet 0.245): the lower side cavitates. This is the error of +1.52. The limit of 0.2 for the wet lift (15.3) did not keep such a case out.

**R3, the start of the fall: 18 of 25 values in 0.15 in K. By 15.4 a miss.** By section:

| Section | In 0.15 | The others |
|---|---|---|
| 16-309, 9 % thick | 13 of 15 | -0.39 and -0.61 |
| 64A309, 9 % thick | 5 of 6 | +0.154 |
| 4412, 12 % thick | 0 of 2 | +0.34 both: the rule warns too early |
| 66(1)-012, 12 % thick | 0 of 2 | The test cannot tell: it has no row between K 0.5 and K 2.0 (2.7 at 8 deg). The rule gives 0.73 and 0.91 |

- The two large errors of the 16-309 are at -2 and -4 deg, where the lift of the test moves by 5 to 10 % at high K before the real fall. At -2 deg and flap 7.5 deg the real fall is between K 0.53 and 0.32; the rule gives 0.59.
- In 6 of the 18 good values the two rows of the test are more than 0.3 in K from each other. There the test value is not better than about 0.15.
- 0.70 chord as the end of mid-chord is our choice, and for a flap at 0.75 chord it is also the place of the Navy rule in front of the hinge.

**What this gives.** No rule for the lift after the fall. For the start of the fall, R3 is a usable warning for thin flapped sections with a sealed flap. For the 12 % section it warns early. Our foils are 14 to 18 % thick
and have flaps with open gaps, and no test here is like that. The 64A309 is an approximation (its shape is not checked): 0.9 of the thickness of the 64A010 on 0.75 of the camber of the 64A410, because the source has no ordinates.
The simulator does not change.

**Later on 2026-12-29:** the full report of the 64A309 is found. The lifts read by eye are replaced by its table: 16 cases with a fall, not 6. R3 is then 26 of 35 in 0.15, and the results of R1, R2 and B do not change (miss). The numbers above are those of the first run.

## 16. Where the lift may start to fall on the two boats (method written on 2026-12-29, before the calculation)

Approved by Denis on 2026-12-29. It is an estimate for a warning, not a test: R3 did not pass its limit (15.5), and no test has a section as thick as ours or an open flap gap.

1. **Trim** of the craft in the simulator: straight flight in calm water, pitch 0, the two sides tied, flaps and rakes free. POC: 1.0 m, 25 to 45 kt in steps of 5 kt. MiniPOC: the height of its run file (0.065 m), 8 to 16 m/s in steps of 2 m/s.
   The band of the solve ends at 35 kt and at 8 m/s; the speeds above that are outside it and get a mark.
   (Added when the first run stopped.) At 12 m/s and above the MiniPOC needs a flap beyond its stop of -7 deg at pitch 0. There the flap is held at -5 deg (choice) and the pitch is free.
2. **Flap sweep** at each trim: the steady solve (`captive`) with the pose, the speed and the rakes of the trim, and both flaps at larger angles up to the stop of 15 deg. This is the load of a fast manoeuvre: the boat has not moved yet.
3. **Each strip of the front foil**: its lift coefficient from the force normal to the flow, and its K at its own depth.
4. **Section**: `K_start` (highest `-Cp` on the two sides) and `K_fall` (R3, 15.2) from XFOIL at the lift and the flap angle of the strip, transition forced at 0.05, `Ncrit` 9, Reynolds number of the mean chord.
5. **Result** for each speed: the smallest flap angle, and the lift of the front foil as a multiple of the trim lift, where the first strip has K below `K_start`, and below `K_fall`; the last one also for half of the foil area.
   Second value: the same with `K_fall` 0.34 lower, because R3 is that much too early on the NACA 4412, the thicker one of the sections that can tell.

R3 is for the upper side. With the flap up the hinge has its low pressure on the lower side: there we give `K_start` only.

### 16.1 Result (2026-12-29)

`scripts/lift_fall.py` (`strips`, then `fall`). The table gives the flap angle, and the lift of the front foil as a multiple of the trim lift. K is at the depth of the foil (POC 1.0 m; MiniPOC 0.22 m, a little more at 12 m/s and above, where the bow is down).

| POC | K | Trim flap | Cavitation starts | Lift may fall, first strip | Half of the foil area | First strip, rule 0.34 lower |
|---|---|---|---|---|---|---|
| 25 kt | 1.29 | 1.2 deg | 5.3 deg, 1.43 x | not to 15 deg | not to 15 deg | not to 15 deg |
| 30 kt | 0.90 | -1.7 deg | 2.4 deg, 1.63 x | 5.9 deg, 2.17 x | 6.5 deg, 2.26 x | 14.8 deg, 3.44 x |
| 35 kt | 0.66 | -3.4 deg | -0.5 deg, 1.63 x | -0.2 deg, 1.68 x | 0.8 deg, 1.91 x | 8.1 deg, 3.41 x |
| 40 kt, outside the band | 0.51 | -4.5 deg | at the trim | -4.3 deg, 1.04 x | -4.0 deg, 1.12 x | 4.8 deg, 3.58 x |
| 45 kt, outside the band | 0.40 | -5.2 deg | at the trim | at the trim | at the trim | 2.2 deg, 3.67 x |

| MiniPOC | K | Trim flap, pitch | Cavitation starts | Lift may fall, first strip | Half of the foil area | First strip, rule 0.34 lower |
|---|---|---|---|---|---|---|
| 8 m/s | 3.11 | -5.9 deg, 0 deg | 11.6 deg | not to 15 deg | not to 15 deg | not to 15 deg |
| 10 m/s, outside the band | 1.99 | -6.6 deg, 0 deg | 8.5 deg | not to 15 deg | not to 15 deg | not to 15 deg |
| 12 m/s, outside the band | 1.38 | -5 deg, -1.4 deg | 6.7 deg | not to 15 deg | not to 15 deg | not to 15 deg |
| 14 m/s, outside the band | 1.02 | -5 deg, -1.6 deg | 4.3 deg | 8.2 deg | 9.4 deg | 14.7 deg |
| 16 m/s, outside the band | 0.78 | -5 deg, -1.7 deg | 2.1 deg | 3.4 deg | 4.5 deg | 10.3 deg |

- **POC, steady straight flight:** no cavitation on the front foil to 35 kt. At 35 kt K is 0.11 above `K_start` and 0.12 above `K_fall`; at 40 kt both are at zero (-0.01 and 0.00).
- **POC, flap down at 35 kt:** the lift may start to fall at 1.7 times the trim lift, about 3 deg of flap from the trim. At 30 kt it is 2.2 times and 7.6 deg.
- **MiniPOC:** the lift does not fall to 12 m/s at any flap angle. Cavitation can start at 8 m/s only with the flap near the end of its travel.
- At small flap angles the lowest pressure is at mid-chord, so `K_start` and `K_fall` are almost equal: the rule then warns of the fall when cavitation starts. The last column shows how much the answer depends on the error of the rule.

**Limits.** The flap gaps are open on the boats and sealed here. With an open gap the flap gives less lift, so it needs a larger angle for the same load; the effect on the pressure at the hinge is not known.
The flap sweep is the steady load; the load of a fast flap is lower at first. Calm water, pitch 0, no turn. The elevators, struts and rudders are not in the table. Two dimensions for the pressure, with the lift of the strip.
The kept section tables of the MiniPOC end at 8 m/s in Reynolds number and at the flap angles of its band; above that the simulator uses the end values.

## 17. The warning in the simulator (design and limits written on 2026-12-29, before the code)

Approved by Denis on 2026-12-29: a warning with two messages for each foil, no change of a force, on the local branch. It takes the place of section 6.

| Item | Rule |
|---|---|
| Where | Each step of a flight (`advance`), as the ventilation and the hulls. Not in a trim, a captive case, a prescribed march or a linear model: the first step of a flight from a trim gives the message |
| Switch | `hs.build(..., cavitation=True)`; off by default. It is not a field of `Solve`: no result changes, so no id and no kept trim changes. Plant: `cavitation:=on` |
| Table | One for each section table of the craft: `K_start` (highest `-Cp` of the two sides) and `K_fall` (R3 of section 15.2) of the upper side and of the lower side, over flap, Reynolds number and lift. XFOIL, transition forced at 0.05, `Ncrit` 9. Kept in the store, made by `make-tables` |
| Read | At the lift coefficient, the flap angle and the Reynolds number of the strip, by the reader of the section drag (section 4: at the lift, not at the incidence) |
| `K` of a strip | `(p_atm - p_v + rho g d) / (1/2 rho V^2)`, `d` the depth of the strip below the plane of the step (0 or more), `V` the speed of the water at the strip |
| Message 1 | "cavitation starts": `K < K_start` on a strip |
| Message 2 | "the lift may fall": `K < K_fall` on a strip, on the side that has the low pressure: the upper side for lift up, the lower side for lift down |
| One line | For each part and message: `K` and the limit of the worst strip, and the part of the wet area. Number of the line: limit minus `K` |
| No answer | A strip with a lift outside the table and no message 1 gives a line "not known". An empty cell of the table takes the nearest flap angle, with a build note |
| Not read | Dry strips, and strips with air: the pressure in the air is that of the atmosphere |

**Choices with no source.** Message 2 on the lower side is the rule of the Navy turned over: the source has it for the upper side only. With a hinge the place 5 % chord in front of it counts at each flap angle, also at 0, so that the limit has no jump.
There is no time delay and no factor.

**Limits before the first run:**

1. Table against a direct run of XFOIL halfway between its flap and Reynolds nodes, at lift coefficients in the range of a flight (-0.2 to 1.0): largest error of `K_start` and `K_fall` 0.05 where the limit is below 1.5, 5 % above that. A miss needs a finer axis.
2. The flap angles of section 16.1 (POC 30 and 35 kt, first strip) from the check of the simulator on the same loads: in 0.5 deg.
3. Host time for each step: below 0.25 ms on the POC.
4. A flight with the warning gives the same numbers, bit for bit, as one without it.

**Known limits.** Those of section 16: sealed gaps, sections thicker than the tests, two dimensions for the pressure, a rule that did not pass its limit. The depth of a strut strip is that of its place at rest: near the surface the error of `K` is a few per cent.
The tip vortex, the junctions, the pods and the propellers can cavitate first. The warning does not see them.

### 17.1 Result (2026-12-29)

Built on the local branch. The table of the maker: 6 rows, not 3. `K_start` is kept as the highest `-Cp` of four zones (front and rear of each side, the border at 0.30 chord) and the reader takes the highest of the four.
Reason: the place of the lowest pressure goes from the nose to the hinge when the flap turns, and one row had an error of up to 0.19 there.

| Limit | Result |
|---|---|
| 1, `K_fall` | **Good.** 4640 points for each side on the 9 sections of the two boats: largest error 0.029, median 0.0007 or less for each section |
| 1, `K_start` | **Miss.** 376 of 4640 points past the limit (8 %), 372 of them on the three sections with a flap; largest error there 0.18 |
| 2 | **Good.** POC, start: 2.26 deg (section 16.1: 2.36) at 30 kt, -0.48 (-0.45) at 35 kt. Fall: 5.96 (5.92) at 30 kt, 0.16 (-0.25) at 35 kt. Largest difference 0.41 deg |
| 3 | **Good with no line** (0.24 ms), **miss with lines** (0.28 ms). A step of the POC takes 4.2 ms |
| 4 | **Good.** 80 steps of the POC and of the MiniPOC with a sway of 0.5 m/s: the same strip forces, bit for bit |

**The miss of `K_start`.** A finer flap axis does not remove it. The pressure peak at the corner of the hinge in XFOIL is not smooth over the flap angle: at lift 0.8 it jumps by 0.1 to 0.35 at some angles (steps of 0.5 deg; probable cause: the panel points move over the corner). The flap of XFOIL has a sharp corner and no gap; the real one has a gap.
So the message "cavitation starts" has an error of up to about 0.2 in `K` when the peak is at the hinge. The message "the lift may fall" does not read the corner and does not have this error.

**A flight.** The POC at 35 kt, 1.0 m, both flaps down by 4 deg from 0.25 s to 1.0 s with no controller: no line at the trim. In the motion after that, the front foil starts to cavitate at 1.58 s, on 6 % of its area. The elevators start at 1.84 s and have the second message on 7 % of their area.
At the trim of 40 kt (outside the speed band) the front foil, the struts, the elevators and the rudders have the first message, and the struts, the elevators and the rudders have the second one.

**Memory.** The first version of the pressure reader took 6 GB on one section and the limit of the job stopped it: XFOIL printed `NaN` without end. The reader now uses the guarded runner of the hinge moment: 0.3 s for a sweep in place of 22 s, and the test of section 15 gives the same output, line for line.

**Tests.** The whole core tier: 5206 passed, 3 failed; the three are corrected and their files passed again (556 passed). CFD tier 224 passed, the tests with XFOIL 9 passed, the ROS tests of the changed parts 16 passed (not the whole ROS tier).

## 18. One rule for the forces after the start of cavitation? (method and limits written on 2026-12-29, before the values were read)

Approved by Denis on 2026-12-29. The full text of Baloga 1979 is open: AD-A075969, 84 pages, on archive.org. It has tables of lift, drag and moment of the flapped NACA 64A-309, and the place of the cavity.

### 18.1 What we knew when we wrote this

- The lift plots of the handbook for 7 of the 37 cases (section 15.3), and one page of Table III (flap -5 deg, 0 deg).
- All rows of the NACA 4412, the NACA 66(1)-012 and the NACA 16-309. We used them to choose the forms below. So for these three sections the check is not blind. For the drag and the moment of the 64A309 it is.

### 18.2 The rules

**These are fits, not physics.** No source gives them. They are for a test only. The simulator does not read them.

The wet lift, drag and moment are the row of the highest K of the test. `x = K / K_ref`. Three choices of `K_ref`:

| Name | `K_ref` | Reason |
|---|---|---|
| L | The wet lift coefficient | The scaling of the brief, 4.1. No XFOIL |
| F | `K_fall`, rule R3 (15.2) | Where the lift starts to fall |
| S | `K_start`, the highest `-Cp` | Where cavitation starts |

XFOIL is read at the wet lift of the test, as in section 15.

| Force | Form |
|---|---|
| Lift | `CL = CL_wet f(x)` |
| Drag D1 | `CD = CD_wet + K g(x)` |
| Drag D2 | `CD = CD_wet + K h g(x)`. `h` is the height, across the flow, from the trailing edge to the highest point of the foil, in chords. Reason: the pressure in the cavity acts on the part of the foil that looks to the rear |
| Moment | `CM = CM_wet + CL_wet m(x)`, about 0.25 chord |

`f`, `g` and `m` have no formula and no factor to tune: they are the mean curve of the **other** sections. Each case is a straight line between its rows. A section is the mean of its cases that have a value at `x`; the curve is the mean of the sections.
Above the highest `x` of a case its value is that of its wet row. Below its lowest `x` it has no value.

### 18.3 The check: one section is left out

Each section in turn is left out of the curve and then predicted. The 16-309 has lift only: its authors do not trust the drag, and we did not read the moment.

- Cases: wet lift 0.2 or more. Rows: K 1.3 and below for the two flapped sections (as in 15.3).
- A row counts only where the lower side does not cavitate much: K above `K_fall` of the lower side, from XFOIL. The others are shown and not counted.
- **Only rows with an effect count:** the test or the rule has a lift change of more than 5 % of the wet lift, or the test has a drag change of more than 0.0025. So the rows that are still wet do not make the result better.

| Quantity | Good: each row in | Useful, with a known error: 9 of 10 rows of **each** section in |
|---|---|---|
| Lift, as a part of the wet lift | 0.05 | 0.10 |
| Change of drag | 20 %, or 0.005 | 40 %, or 0.010 |
| Change of moment | 0.015 | 0.030 |

The limits for "good" are those of the brief, section 3. **Miss:** all other results. A row with no result (no curve at this `x`) counts as not in the limit.

### 18.4 A check of the two messages of the simulator (section 17)

Baloga gives the K where cavitation starts, and enough rows for the start of the fall. This is a new test of `K_start` and `K_fall` (R3) at 6 flap angles.

- `K_fall`: as in 15.4, the K at which the lift is 5 % below the wet lift. Good: in 0.15.
- `K_start`: the row "inception" of the source. Good: in 0.15. A value that is too high is a warning that comes early; one that is too low is a warning that comes late. The text gives both numbers.

A miss stays a miss.

### 18.5 Result (2026-12-29): a miss for all forms

`pixi run -e tables python scripts/cavitation_rule.py --rows`. Test data in `cfd/hydrosandbox_cfd/baloga.py`: 286 rows, 37 cases, typed from the scan of Table III. The lift and the drag of each row agree with the column L/D of the source.

**Decisions on the data, taken before the first run:**

- 8 numbers of Table III are misprints. They are corrected with the column L/D or with the listing of Table II, and the printed values are kept in `CORRECTED`.
- Flap 7.5 deg at -5, -4 and -2 deg: the drag at K 2 is between -0.0009 and 0.0009. That is not possible. The wet drag there is the one at K 0.90, and the drag above K 0.90 is not used. If this is wrong, the drag change of these cases is wrong by up to 0.007.
- Rows with rising pressure ("suppressed") are not in the test of the forces. The five runs at 2 deg with no flap are one case (their mean).
- The K of one row with rising pressure (card 61) is from Table II, read after the first run. The five runs at K 2.03 to 2.06 were two points in the first run, by a mistake, and are one now. The first run also used the drag at K 1.26 as the wet one for flap 7.5 deg, against the decision above. These three corrections change no result.

**The forces.** Part of the counted rows in the limit for "useful" (90 % is necessary in each column):

| Quantity | `K_ref` | 4412 | 66(1)-012 | 16-309 | 64A309 | Result |
|---|---|---|---|---|---|---|
| Lift | L | 14 % | 0 % | 30 % | 24 % | **Miss** |
| Lift | F | 10 % | 0 % | 49 % | 37 % | **Miss** |
| Lift | S | 53 % | 33 % | 42 % | 42 % | **Miss** |
| Drag D1 | L | 38 % | 50 % | - | 10 % | **Miss** |
| Drag D1 | F | 33 % | 67 % | - | 11 % | **Miss** |
| Drag D1 | S | 47 % | 67 % | - | 46 % | **Miss** |
| Drag D2 | L | 52 % | 67 % | - | 43 % | **Miss** |
| Drag D2 | F | 38 % | 83 % | - | 48 % | **Miss** |
| Drag D2 | S | 84 % | 50 % | - | 72 % | **Miss** |
| Moment | L | 71 % | 83 % | - | 77 % | **Miss** |
| Moment | F | 62 % | 33 % | - | 77 % | **Miss** |
| Moment | S | 63 % | 17 % | - | 67 % | **Miss** |

- The typical error of the lift (root mean square) is 12 to 28 % of the wet lift. For the drag on the 64A309 it is 0.014 to 0.030.
- **No form can go into the simulator.** The forces of one section do not give the forces of another one with these three values of `K_ref`.

**Seen after the result. This is not a test.** The same curves, but from the other cases of the **same** section, 64A309, with `K_fall`: lift 81 %, drag D1 94 %, moment 90 % of the rows in the limit for "useful". For the lift of the 16-309 it is 55 %. So the shape of the section makes much of the error, and `K_fall` puts the cases of one section together better than the wet lift does.

**The two messages of the simulator (18.4).**

`K_fall`: **13 of 16 in 0.15.** The three others are +0.15 to +0.16: a little early. The largest error to the late side is -0.09. In 9 more cases the lift does not fall by 5 % in the range of the test. For most cases the two rows of the test are 0.15 to 0.4 in K from each other, so the test value itself is not exact.

`K_start`: **11 of 32 in 0.15.** The value is almost always too high, so the message comes early. It is never late by more than 0.02.

| Where the cavity starts | Cases | Difference in K, mean | Range |
|---|---|---|---|
| Hinge line | 11 | +0.13 | -0.02 to +0.29 |
| Mid-chord, upper side | 4 | +0.12 | +0.06 to +0.21 |
| Leading edge, lower side | 10 | +0.38 | +0.22 to +0.77 |
| Leading edge, upper side | 7 | +0.71 | +0.24 to +1.11 |

- At the leading edge the cavity of the test starts at a lower K than the highest `-Cp` of XFOIL says. The source also finds that the cavity stays when the pressure rises: at the hinge it goes at a K 0.04 below the value of XFOIL in the mean.
- XFOIL has a transition at 5 % chord and our shape of the 64A309 is an approximation (15.5). Both act on the leading edge.

**What this gives.** The warning of section 17 is confirmed on a second flapped section: "lift may fall" is good, "cavitation starts" is on the safe side. For forces, a table of the section itself is necessary: from a test, or from a CFD method that first repeats this table. The simulator does not change.
