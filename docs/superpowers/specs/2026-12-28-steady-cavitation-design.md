# Steady cavitation for the section tables: margin, cavity panel method, warning

Status: design proposal of 2026-12-28, for a decision by Denis. No code is written.
Base: branch `cavitation-trial`. The CFD trial (`2026-12-27-cavitation-trial-design.md`) stays as the check.

## 1. Goal

The simulator needs the lift, drag and moment of a section after cavitation starts, as a table over incidence, flap and cavitation number K.
A table needs one repeatable value for each point. This design has three parts:

1. **Margin:** the K at which cavitation starts, for each section, incidence and flap.
2. **Cavity panel method:** steady forces with a cavity that closes on the foil.
3. **Warning:** no steady force where the real cavity is not steady.

`K = (p - p_v) / (1/2 rho U^2)`, with `p` at the depth of the strip. Examples: MiniPOC at 8 m/s 3.2; POC at 25 kt 1.3; POC at 35 kt 0.66 to 0.69.

**Not in this design:** use in the simulator, a cavity longer than the chord, air (ventilation), tip vortex cavitation, 3-D cavities, erosion.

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

**Check:** the start values of `kermeen1956` (Fig. 14 and Table IB, read from the scan, not from the OCR text) at 0, 2, 4 and 8 deg.
Limit at 0 to 4 deg: 0.15 in K (choice: the uncertainty of K in this test).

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

| Cavity length | Result |
|---|---|
| None | The wet table |
| Up to 0.5 chord | Forces of part 2 |
| 0.5 to 0.75 chord | Forces of part 2, marked "can shake" (`kermeen1956`) |
| Above 0.75 chord, or no closed cavity | No force. Text: "cavity not steady or longer than the foil; no force value" |

The simulator must do something with a strip that has no force value. That is a decision of the later simulator design. No source gives a rule for it.

## 7. Work and gates

1. **Margin.** XFOIL pressure at the test points. *Gate 1:* the limit of section 4.
2. **Wet panel method.** Lift without walls against the inviscid solution of XFOIL: 1 %.
3. **Cavity, compared with the source.** NACA 16006, 4 deg, length 0.4: K of the first pass 1.097 (`kinnas1993` Fig. 4). At 3 deg, length 0.4: converged K 0.731 (Fig. 6). *Gate 2:* 2 %.
4. **Cavity, compared with the test.** Rows of Table IC of `kermeen1956` where the cavity closes on the foil, in the channel:
   4 deg: K 0.736, 0.705, 0.661. 8 deg: K 1.684, 1.506, 1.331. *Gate 3:* the limits of the CFD trial, set before its runs:
   lift part of wet 0.05; change of drag 20 % or 0.005; change of moment 0.015.
5. **Warning.** 8 deg, K 0.971 must give "no force".

A miss is a miss. For each miss we also give the change of K that removes it. Results: good for lift, moment and drag; good for lift and moment only (then the table
has no cavitating drag, and says so); or not good (then only the margin goes to the simulator).

The code goes in the package `cfd/`, as a tool that makes tables. It has no new dependency and does not change the simulator.

## 8. Decisions for Denis

| | Recommended | Cost if wrong |
|---|---|---|
| Cavities longer than the chord | Later, only if gate 3 passes | No forces for the POC in deep cavitation until then |
| Drag misses, lift passes | Use lift and moment, no cavitating drag | Drag too low in cavitation, with a text that says so |
| Limits of gate 3 | The same as for the CFD | None; a softer limit would hide a miss |
