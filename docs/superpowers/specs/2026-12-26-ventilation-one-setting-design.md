# Ventilation with one setting: design

2026-12-26. Status: **approved by Denis on 2026-12-26** (E1 to E4). It replaces sections 4, 5 and 6 of
`2026-12-25-ventilation-design.md` (start, return, strut to foil), its settings and its decisions
D3 to D6. The load law (section 3) and the solver part (section 7) stay, with one change for thick
sections. The evidence (data, scripts, scores) is in
`~/claude-scratch/2026-12-26/ventilation/evidence/evidence.md`.

Marks: **[source]** from a paper, **[fit]** a constant fitted to the data, **[choice]** no source.

## 1. Result in short

- **One setting: `hs.Solve(ventilation="off" | "on")`.** Default `"off"`. `"severe"`, `"mild"` and
  `"auto"` go away.
- **One start limit and one return limit, with a clear loop between them at all speeds.** All 55
  measured pairs of start and return show such a loop (median: the air leaves at 0.34 of the start
  angle).
- **The start is a best estimate, not a safe limit.** So each strut and foil half also gives a number
  that tells if air can stay on it. That number takes the place of the second setting.
- The start limit is for a **clean, smooth** strut. Coarse sand on the surface halves the start angle
  or more, and this is not in the model (section 7).

## 2. Goals

- One flight gives one answer; the user does not fly each case two times.
- The start and the return come from measured starts and returns, with the scores in the repository.
- Not a goal: a safe limit for the design of a boat; the roughness of a surface; cavitation.

## 3. Approaches

| | Setting | For | Against |
|---|---|---|---|
| **A (proposed)** | `"off"`, `"on"` | One setting. Best score of the rules that know nothing of the surface | A rough strut starts earlier than the model |
| B | `"off"`, `"smooth"`, `"rough"` | Shows the largest known cause of the scatter | Two answers again. For the POC 21° and 6°, and no test tells which is nearer |
| C | The height of the roughness as a number of the craft | Physical | The data cannot give the law: roughness over chord and roughness Reynolds number fit equally, and for the POC they give opposite answers |

B can be added later with no change of the rest: only the start limit of a strut is different.

## 4. The rule of a strut

`U` speed, `h` depth of the lower end, `c` chord, `Fn_h = U/√(g h)`, `σ_v` the vapour cavitation number
at the surface. `C` is the wet load coefficient of the strut (from the wet flow, as now), toward the
side of the air.

**Return** `F_r(C, h/c)`: eq. 4.5 of `harwood2016` **[source]**, as printed, with `A = h/c`:

    F_r = (π/4) √{ (π/2 A⁴ - 4A³ + 18A² + 8A) / [2.31 C (πA³ - 2πA² + 3πA + 4)] }

- **The air stays while `Fn_h ≥ F_r`** and goes away below it, or when `C ≤ 0`, or when the strut no
  longer goes through the surface.
- **The air starts** when the strut goes through the surface, `Fn_h > 1.1 F_r` **[choice]**, and

      |β| > min(21°, 28° σ_v)    [fit]

- `β` is the angle of the water at the strut to its chord line: the mean over the wet area, from the
  motion of the boat, the waves, the gusts and the angle of the rudder, without the flow that the
  boat itself induces. In the tests this is the yaw angle of the strut.
- The 1.1 only stops starts at places where the air cannot stay. With it, the start angle is at
  least 1.23 times the return angle for `Fn_h` 0.6 to 14, or there is no start.

**Why an angle and not a load.** For smooth struts the scatter of the start is a factor 1.28 with the
angle and 1.59 with the load. The calculated wet load has an error of -79 to +65 % against the tests (to
+265 % with cavitation), and an angle does not have this error.

**Scores** (495 measured starts, 178 points that stayed wet, 255 returns, 139 points that kept
their air). Right: within 25 % of the measured angle (start) or speed (return).

| Start | Right | Late | Early | Wet points that it ventilates |
|---|---|---|---|---|
| `"severe"` today | 110 | 119 | 266 | 40 |
| `"mild"` today | 161 | 213 | 121 | 16 |
| **This rule** | **284** | 181 | 30 | 7 |
| - only small smooth models (232) | 160 | 51 | 21 | 0 of 152 |
| - only rough models (110) | 30 | 80 | 0 | none measured |

| Return | Right | Late | Early | Ventilated points that it makes wet |
|---|---|---|---|---|
| `"severe"` today | 109 | 83 | 58 | 34 |
| `"mild"` today | 13 | 9 | 228 | 118 |
| **This rule** | **124** | 70 | 61 | 20 |

(The two rows of today are from a set with 5 returns fewer.) The row of this rule for the return has the
calculated wet loads of the NACA 4412 as corrected on 2026-12-27: before, those at small angles were for the
slip to the other side, and the row was 126, 67, 62 and 20; the starts did not change, and the rows of
today were not calculated again. With each of the 12 sources counted one
time, the angle limit is right for 10, `"mild"` for 3 and `"severe"` for 2. The constants 21° and 28°
were chosen after the data was seen; fitted without the source under test, the mean score goes from
0.71 to 0.66. (This paragraph is for the angle limit alone, without the condition `Fn_h > 1.1 F_r`.)

**Our struts**, slip in degrees (calculated load):

| Strut | Air can stay above | Air starts at | Start today, severe / mild |
|---|---|---|---|
| MiniPOC front / rudder, 6 m/s | 1.3 / 1.1 | 21 | 6.9 / 11.3, 6.0 / 10.2 |
| SiFly mast, 6 / 8 m/s | 2.8 / 1.6 | 21 | 13.0 / 13.0, 8.8 / 11.2 |
| POC front / rudder, 25 kt | 1.8 / 1.7 | 21 | 11.5 / 19.4, 9.0 / 12.6 |
| POC front / rudder, 35 kt | 0.9 / 0.9 | 17 | 5.8 / 15.8, 4.6 / 10.2 |

**So most turns and seas will be in the range where air can stay, and few will start it.** I expect
that the MiniPOC in its beam sea, which ventilates with `"severe"`, stays wet with this rule.

## 5. The rule of a foil half

`Fr_c = U/√(g c)` with the mean chord of the half. `α₀` is the angle of the water to the zero-lift
line of the half, with its flap; the same kind of angle as `β`.

**Start at the tip**, all three:

1. the tip is more than 0.3 chord out of the water **[fit]** (chord: the largest
   chord of the whole foil; `hauville2024` and `bot2025` divide by the chord at the centre of
   the wing);
2. the heel is less than 45° (no start was measured at 50° and 60°; between 30° and 50° there is no
   test) **[choice]**;
3. `|α₀| > 1.3 (2 + 78/Fr_c²)` degrees **[fit]** (`fridsma1963` gives the form, the tests at 7 m/s the
   factor 1.3).

It is right for 41 of 44 measured points. `"mild"` is right for 28, and "never" for 32. Starts for our
boats: MiniPOC 5.5°, SiFly 5.9° and 4.5°, POC 7.9° and 5.3°. **All points but one are at 7 m/s: the
change with speed is not tested on a wing.**

**Start from a strut.** The strut has air down to its lower end. The half on the side of the strut
with the air then gets air when `|α₀|` is above 1.1 times the return angle below **[choice]**, and the
cavity is not choked. The 1.1 is the margin of a strut (section 4): with one angle for the start and
the return there is no loop, and an angle near it switches the air on and off.
The side is an assumption, as before. `duncan2023` and `faltinsen2005` measured a loss of about half
of the lift, which agrees with one half.

**Choking** stays as in the code: the foil loses the air of its strut for `Fn_h ≤ 5√C_CH`. `elata1967`
prints this two times; `young2017` eq. 23 prints the opposite sign, and is wrong.

**Return**, the first of:

- `|α₀| < 10/Fr_c` degrees **[fit, one source: `fridsma1963`, not tested]**;
- the half has no air path and is 2 chords deep or more at each point (`brentjes1964`: 1.5 to 2)
  **[source]**; chord: the largest chord of the whole foil, as for the tip **[choice]**;
- its air came from a strut, the strut is wet again or the cavity is choked, and the tip has no path;
- the half is out of the water.

## 6. The load, the time and the outputs

- **One wet face: the calculated one.** The flat face of `"mild"` fails the check against the
  measured struts (rms 0.134, limit 0.05); the calculated face passes (0.036).
- **Sections thicker than 12 %: the load with air does not go below 0** (toward the side of the air).
  The reversed force is measured at 12 %. The only test of a thicker section (17.5 %, `wetzel1957`) has
  +0.04 to +0.12 at 9° to 18° (six points; the chord is not known). For a chord of 0.10 m the law gives
  -0.09 to +0.06 there; with the limit at 0 it gives 0 to +0.065, still 0.04 to 0.065 low (0.088 low at
  16.5° for a chord of 0.051 m). Below 9° there is no test **[choice]**. All struts of our boats and
  the foil of the SiFly are in this group, so their force with air is **less severe than today**.
- **Time of the change: 3.5 chords of travel** for start and return **[choice]**. Measured: 1.4 to 2.1
  (`waid1968`), 3.5 and 7 (`aguiarferreira2026`).
- **Shape of the change:** `s²(3 - 2s)` of the linear part `s` of the travel, for start and return
  **[choice, no source]**. Half the time step then changes the load by 2.7 % of the wet load or less at each
  step (a straight line: 5.4 %). Near the end of the change the load goes 10 to 13 % of the wet load
  below its final value (a straight line: 21 to 26 %), and no test confirms this dip.
- **Outputs** for each strut and foil half (`outputs.ventilation`):

| Field | Meaning |
|---|---|
| `air` | As now: -1 to 1, 0 is wet |
| `path` | As now: the surface, a strut or none |
| `load` | As now: the wet load coefficient |
| `start_ratio` | The angle over its start limit. Above 1 the air starts, if there is a path and air can stay |
| `stay_ratio` | Above 1: **air can stay if something starts it.** Strut: `Fn_h / F_r`. Foil half: `|α₀|` over its return angle; with air, the angle toward the air, and 0 when it is on the other side |

- The lines `ventilation_started` and `ventilation_ended` stay, with the angle and the limit. There is
  no line for `stay_ratio` above 1, because it would come in most turns.
- `"on"` needs section tables, `lift` not `"lattice"` and a free surface; else the build is refused.

## 7. Limits that the page and the README must state

| Limit | Effect |
|---|---|
| Rough, damaged or fouled surface | Coarse grains (0.25 mm) on a chord of 0.10 m start at 5 to 8° above 6 m/s, fine ones (0.05 mm) at 18° at 6 m/s. No test on a chord above 0.13 m |
| Scatter of smooth struts | A factor of 1.24 on the start angle (one standard deviation) |
| Return | A factor of 1.5 on `Fn_h`; at `Fn_h` above 10 the formula fails on the one source |
| Waves | A start in waves was measured 2 to 7° earlier, and one wave also prevented a start. The rule sees the angle and the depth in the wave, not its disturbance |
| Tip vortex of a submerged tip | Can bring air (`brentjes1964`, `binns2017`). Not in the model |
| Aft foil | `α₀` does not include the downwash of the front foil, so its start is early |
| Wet load | -79 to +65 % against the tests (to +265 % with cavitation), the means of the sets -46 to +18 %. A load that is 30 % low moves the return speed by 15 to 20 %, one that is 46 % low by 36 % |
| Wet load and speed | The calculated wet load does not change with `Fn_h`; `harwood2016` measured 0.359 to 0.265 from `Fn_h` 1.5 to 4. The return is then too early |
| Moments | With air the centre of pressure moves aft. The model changes only the lift |
| Cavitation | Only through `σ_v` in the start limit |

## 8. Checks

| # | Check | Pass |
|---|---|---|
| 1 | The rule in the repository against the measured rows (a data file in `tests/data/ventilation/`) | The same counts as the tables of section 4 |
| 2 | Start angle over return angle, `Fn_h` 0.6 to 14, `h/c` 0.5 to 3 | 1.2 or more, or no start |
| 3 | Slip up and down in the real solver at `Fn_h` 2.5 and 4 | One start and one return, at the limits to one step; no switching with a load near a limit |
| 4 | The 44 foil points in the real solver | 38 or more (choice); report each error |
| 5 | The 62 points of the load law, and the 17.5 % strut | rms 0.05 or less; the thick strut: report |
| 6 | `"off"`, and `"on"` with no start | Bit-equal to main |
| 7 | Reference engine against Warp engine; half the time step | The present tolerances; load change below 5 % |
| 8 | The turn and sea cases of the three boats | Report starts, returns, the largest `start_ratio` and `stay_ratio` |
| 9 | The wet load against the tests | A table on the validation page |

The full test tier one time at the end.

## 9. Decisions for Denis

| # | Decision | Proposal | If it is wrong |
|---|---|---|---|
| E1 | One setting, `"off"` and `"on"` | Yes (approach A) | You add B later |
| E2 | The start limit is for a smooth strut | Yes. A clean foil is nearer to a smooth model than to sand | A boat with a rough nose ventilates at half the angle, and the flight does not show it; `stay_ratio` does |
| E3 | Thick sections: no reversed force | Yes | The loss of side force of our struts is too small |
| E4 | Default `"off"` | Yes, as agreed | |
