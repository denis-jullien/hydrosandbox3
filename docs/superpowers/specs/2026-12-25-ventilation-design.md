# Ventilation design: one automatic model for struts and foils

**Replaced in part by `2026-12-26-ventilation-one-setting-design.md`: sections 4, 5 and 6, the settings and the decisions D3 to D6.**

2026-12-25, revision 3. Status: approved by Denis (D1 to D6) and built. The checks are in
`docs/validation/ventilation.md`. This revision replaces
revision 2 (a warning and an event that the user sets). Denis asked for an automatic model, the same
for struts and foils, with a breach at the foil tip. Sources are named by their key in the corpus.
The scratch scripts are in `~/claude-scratch/2026-12-25/ventilation/`.

## 1. Result in short

- **One rule for each strut and each half of a foil.** The part has one state: air or no air. The
  model sets the state from the flow at each step. The user sets nothing for a flight.
- **The load is well supported.** One published formula gives the measured force of ventilated struts
  with an rms error of 0.042 in the coefficient (38 points, 4 sources). With the right wet-face
  angle it also gives the measured lift of a foil with a ventilated tip.
- **The start and the return are not well supported.** Tests at one speed differ by a factor of about
  3. So the model has two settings, `"severe"` and `"mild"`. The two limits come from papers.
  **Fly both.** If the boat is safe with both, the result is useful. If the two differ, the answer is
  not known.
- Cavitation is not in the model. At 35 kt this is important for the POC.

## 2. What occurs in the flow

Air goes from the surface to the low-pressure side of a part. That side then has the pressure of the
air, and only the wet face makes force.

| Air path | Source |
|---|---|
| Down a strut that goes through the surface | `breslin1959`, `rothblum1969`, `harwood2016` |
| Into a foil tip that comes out of the water, then along the span | `bot2025`, `hauville2024` |
| Through a tip vortex, then upstream over all of the low-pressure side of a T-foil | `binns2017` |
| Down a strut, then to its foil: the foil keeps about 50 % of its lift | `faltinsen2005` fig. 6.60, `duncan2023` |

`binns2017` also tells that fences on the strut do not always prevent this.

## 3. The load of a ventilated strip

    C_l = min( C_l,wet ,  (π/2)(α + α_f) + σ_c ),     σ_c = 2 g z / U²

for a positive wet load; mirrored for a negative one.

- `α` is the effective angle of the strip, `z` its depth below the local surface.
- `(π/2) α + 2 g z/U²` is eq. 3 of `kozlowska2020`. They use it in a time-domain model of ventilated
  propellers.
- `α_f` is the angle that the shape of the wet face adds. It comes from the Tulin–Burkart rule
  (`newman2018` eq. 181–182), one time for each section. It is 0 for a flat face, -12° for a circular
  arc of 12 %, -13° for NACA 0012, -4.5° for NACA 4412, -17° for NACA 0016, -19° for NACA 0018.
- `min` keeps a deep strip with a small load wet. So the depth of the cavity is a result, not an
  input. **Our assumptions:** this `min`, and the sum of `α_f` and `σ_c`. No paper gives them
  together. The table below is their check.

**Check against measurements** (scratch lifting line with the coupling method of the solver; points
read by eye from the figures; coefficient on the wet area):

| Test | Points | rms error |
|---|---|---|
| `breslin1959` NACA 4412 strut, depth 2 chords, Fn_h 2 to 8 | 14 | 0.012 to 0.041 |
| `breslin1959` circular-arc strut 12 %, depth 2 chords, Fn_h 2 to 8 | 12 | 0.056 to 0.073 |
| `waid1968` struts 12 %, depth 1 chord | 7 | 0.005 to 0.043 |
| `harwood2016` strut, Fn_h 2.5, 5° to 25° | 5 | 0.021 |
| **All** | **38** | **0.042**, mean +0.001, largest 0.095 |

- `rothblum1969` was not used for the choice of the law. 45 kt, 7° yaw: -0.06 to -0.08 (depth 1 to
  2 chords), measured about -0.06 to -0.10. 10 kt, 10.5°: +0.20, measured +0.19. At 45 kt and 3°
  the law is too strong for a deep strut: -0.12 to -0.17, measured -0.12.
- The change of sign of the strut force comes from the law. Nobody sets it.
- Foil with the upper half ventilated (`bot2025`), three points, measured `C_L` 0.22, 0.33, 0.30.
  Flat face: 0.28, 0.39, 0.33. `α_f` = -6°: 0.23, 0.33, 0.27. The section is close to H105, 12.6 %,
  cambered; its true `α_f` must be calculated in the build.
- I also tested the law with the cavity length (`young2017` eq. 6 and 7). Its rms error is 0.081, two
  times larger, and two cases did not converge. **It is not used.**

**Limit of this evidence.** The measured sections are up to about 12 % thick. Our struts are 16 to
18 % thick, and the SiFly foil is symmetric, 16 %. There, the law gives a strong reversed force:

| Strut at 8° slip | Wet `C_S` | Ventilated `C_S` |
|---|---|---|
| MiniPOC front, 6 m/s | 0.37 | -0.19 |
| POC front, 25 kt | 0.23 | -0.15 |
| SiFly mast, 6 m/s | 0.49 | -0.09 |

(Free lower end, NACA 0018 and 0016 as stand-ins; the foil below is not included.) On a thick, round
nose the cavity can start aft of the nose, and the force then changes less. No measurement tells how
much. A ventilated SiFly foil would have negative lift with this law; no test has shown this for a foil. So
`"severe"` uses the calculated `α_f`, and `"mild"` uses a flat face (`α_f` = 0).

## 4. Start

All of these conditions are necessary:

1. **The part has an air path.** A strut that goes through the surface; a foil half with a point that
   is out of the water or less than 0.2 chord deep (`brentjes1964`: the full upper face ventilates
   at 0.1 to 0.2 chord); or a foil on a ventilated strut (section 6).
2. **The wet load is above the limit.** `C` is the normal force of the part on its wet area, from the
   wetted flow of the same state. `h` is its deepest wet point, `Fn_h = U/√(g h)`.

| Setting | Limit | Source |
|---|---|---|
| `"mild"` | `C_16 = Fn_h^-0.5 [1 - exp(-σ_v Fn_h)]` | `damleystrnad2019` eq. 16, start in calm water |
| `"severe"` | `min(5/Fn_h², C_16)` | `breslin1959`: above `5/Fn_h²` a cavity stays, and a small disturbance starts it |

The two curves cross near Fn_h 2.9. `breslin1959` limits its value to Fn_h of 3 and more, so `min`
needs no switch that we invent.

**Check of the `"mild"` limit at foil tips.** The fit comes from struts. `bot2025` tested a foil at
heel. The limit is right for 18 of 22 points:

| Heel | Right | Note |
|---|---|---|
| 0° and 20° | 7 of 7 | 20°: wet at 0.875 chord, ventilated at 0.75 chord; the limit changes at the same step |
| 30° | 10 of 11 | One start is one depth step too early |
| 60° | 1 of 4 | The test has no ventilation at 60°; the model starts it |

This agreement is partly good luck, because some points are very near the limit. The 60° error is on
the safe side. `hauville2024` also saw no spread along the span above about 40°. Our boats do not
heel to 40° in normal flight, so there is no special rule.

**Our struts, slip at the start** (from revision 2: steady flow, calm water; (*) estimate):

| Strut | Fn_h | `"severe"` | `"mild"` |
|---|---|---|---|
| MiniPOC front, 6 m/s | 4.05 | 6.7° | 11.3° |
| MiniPOC rudder, 6 m/s | 4.14 | 7.2° | 12.5° |
| POC front, 25 kt | 4.09 | 5.7° | 11.5° |
| POC rudder, 25 kt | 3.66 | 8.0° | 11.4° |
| POC front, 35 kt (*) | 5.73 | 1.3° | 8.9° |
| POC rudder, 35 kt (*) | 5.13 | 3.7° | 9.2° |
| SiFly mast, 6 m/s | 2.57 | 10.3° | 10.3° |
| SiFly mast, 8 m/s (*) | 3.43 | 7.0° | 8.9° |

A rudder deflection adds to the slip. The POC front struts have a side load at zero slip (`C_S`
0.11), so at 35 kt they are near the severe limit in straight flight.

Waves: the depth and the local flow angle come from the sea model. The disturbance that a wave makes
is not in eq. 16. **So `"severe"` is the default in waves, and `"mild"` in calm water.**

## 5. Return and time

| | `"severe"` (late) | `"mild"` (early) |
|---|---|---|
| Strut | Wet `C` below `(π/3)³/(Fn_h + 0.5)²` (`damleystrnad2019` eq. 17) | Wet `C` below `min(5/Fn_h², C_16)` (closure, `breslin1959`) |
| Foil half | No air path, and all of it 2 chords deep or more | No air path, or choked (section 6) |
| Time of the change | 2 chords of travel | 7 chords of travel |

- The foil depth is from `brentjes1964`: the cavity stays for many seconds after the foil goes down,
  and clears at 1.5 to 2 chords. `wetzel1965` agrees: at 2 chords a cavity needs 7.5° to 9° to stay.
- The times are from `waid1968` (1.4 to 2.1 chords) and `aguiarferreira2026` (3.5 to 7 chords). The
  load goes in a straight line from one value to the other. **The straight line is our assumption**;
  tests show overshoot and oscillation.
- After the return, the lift builds up through the unsteady wake of the solver. `kozlowska2020` uses
  the same effect (Wagner). No constant is necessary.
- The state is a memory: between the two limits the part keeps the state that it had
  (`martin1967` and `kozlowska2020` do the same).

## 6. From a strut to its foil

- If a strut is ventilated down to its lower end, its foil has an air path.
- `"severe"`: both halves get air at once, with no test of their load. `"mild"`: only the half on the
  low-pressure side of the strut gets air, and only above its own limit. **The side rule is our
  assumption.** `rood1975` and `faltinsen2005` tell that the air goes to the foil, not which half.
- **When the foil loses this air (choking).** `elata1967`, eq. 23, from about 450 measured points:
  the foil cavity closes when

      Fn_h ≤ 5 √C_CH,     C_CH = C_D √(ρ_air/ρ) A/t²

  `C_D` and `A` are the drag coefficient and the area of the foil, `t` the strut thickness, `h` the
  depth of the foil. A large foil on a thin strut loses its air first. `"mild"` uses this limit.
  `"severe"` does not: there the foil keeps its air while the strut is ventilated.
  - After choking, the foil gets air again only at a much smaller depth (same source). So in `"mild"`
    it stays wet until the strut starts to ventilate again.
  - The print has `A/t²` inside the root on one page and outside on another. The plotted values
    (0.8 to 2.9) are possible only with `A/t²` **outside**.
  - The tests used flat-plate foils and a strut with an open base, where the air goes down behind the
    strut. In our case it goes down the side. So this is an estimate for our boats.
- A foil half that ventilates from its tip does not give air to the strut.
- Check: fig. 6.60 of `faltinsen2005` (foil keeps about 50 %).

## 7. In the solver

**Changes in the build.** (1) The wet flow below. (2) The new target has 3 passes, not the 2 of the lift
tables. (3) A strut with no junction feeds a foil that is less than one strut chord from its lower
end (the mast of the SiFly). (4) A foil with no strut is divided at mid-span. No source for 3 and 4.
(5) With the loads of the real solver the start limit is right for fewer foil points than section 4
tells: 24 of 34 for `"mild"`. (6) Check 4 is not possible: the book has no dimensions.

- The state is one number for each strut and foil half, 0 to 1, stored with the simulator state. The
  halves are divided at the strut. A foil with two struts has a part between the struts: it gets air
  only from a strut.
- The load goes through the coupling pass that we have (`lift="coupled"`, `solver/lift_tables.py`):
  the target `C_l` of a ventilated strip is the law of section 3. The circulation and the wake follow,
  so the aft foil gets the correct smaller downwash.
- Only the right side of the equation changes. There is no new matrix and no new inverse.
- **Correction in the build.** The wet load of a ventilated part comes from a second, wet flow. It
  starts at the first ventilated step and makes each step with no air, at the same motion and in the
  same water. The first design used a second solve with the same matrix. That is wrong in a march:
  it gives only the first instant of the change, because the new vortex is still at the trailing
  edge. For the MiniPOC front strut at 7.2° slip it gave `C` 0.05 in place of 0.31, so the strut
  returned at 7° and not near 0.5°. Cost: about two times the flow step while a part is ventilated,
  and nothing when all is wet.
- The reference engine and the Warp engine get the same rule.
- With no part ventilated, the loads stay **bit-equal** to those of today.
- Drag: the present section drag stays. `harwood2016` and `young2017` measured only a small change on
  struts. For foils this is an assumption.
- `hs.Solve(ventilation="auto" | "severe" | "mild" | "off")`. `"auto"` is the rule of section 4.
  Changed on 2026-12-26 (Denis): the default is `"off"`, and `"auto"` keeps its setting while a part
  has air.
- Lines: `VENTILATION_STARTED`, `VENTILATION_ENDED`, with the part, the time, `C`, the limit and the
  air path. A line also tells when a section is thicker than 12 % (outside the tests). The present
  line "ventilation not modelled" goes away when the model is on.
- Outputs for each part: the state and `C`/limit, so a flight shows its margin before a start.

## 8. Not in the model

| Gap | Effect |
|---|---|
| Cavitation. It is the main cause at high speed (`rothblum1969`, `waid1968`) | At 35 kt (`σ_v` about 0.6) the start can be earlier than `"mild"` |
| Tip vortex that brings air to a deep tip (`binns2017`) | No published limit for the depth or the load |
| Partial, unstable cavities on full-size struts (`rothblum1977`) | The model gives a complete cavity: a severe case |
| Thick sections (16 to 18 %) and symmetric foils | Section 3 |
| Flaps on a ventilated foil | The flap changes the wet face, thus `α_f`; the build uses the deflected lower face. No force test compared yet; `wetzel1963` and `wetzel1965` have data |
| Fences | Not included |
| Choked air flow in the cavity of a strut with no foil (`young2017` eq. 23 and 24, print not clear) | Not included |

## 9. The old attempt, and two corrections

Do not port the fcs-sandbox model. Its state equation, its mix of four start conditions and its
return time have no source, and its tests permitted errors of 50 and 100 %.

1. The old map gives `C_L Fn_h² ≤ 2.5` for eq. 6.175 of `faltinsen2005`. The book gives `5/Fn_h²`.
2. `2026-12-08-free-surface-design.md:264` and `sim/appendages.py:155` name `walree1999` eq. 2.108 as
   ventilation drag. The source gives it for inclined shafts. The build corrects the text.

## 10. Checks

| # | Check | Pass |
|---|---|---|
| 1 | The points of section 3, read again with an axis calibration, against the **real solver** | rms error 0.05 or less; report each test |
| 2 | `rothblum1969` fig. 22, 27, 28 (not used to choose the law) | Report; sign correct at 45 kt and at 10 kt |
| 3 | `bot2025`, heel 0°, 20°, 30°, 60°; `hauville2024`, heel 28° | Start at most one depth step from the test for 30° and less; lift after the start within 0.06 |
| 4 | `faltinsen2005` fig. 6.60, strut with foil | Report the two loads |
| 4b | `elata1967` fig. 11, read again: the choking limit by hand on one foil and strut | Exact; report `C_CH` of the three boats against the tested range (about 0.8 to 2.9) |
| 5 | Loop up and down in slip: the state stays between the two limits | Start and return at the limits, to one step |
| 6 | Half time step, and double number of strips | Load change below 5 % |
| 7 | `"off"`, and `"auto"` with no start | Bit-equal to today |
| 8 | Reference engine against Warp engine | The present tolerance |
| 9 | Step time with no part ventilated, and with one | Less than 1 %; report |
| 10 | Stored turn and sea cases of the three boats, `"severe"` and `"mild"` | Report the starts, the margins and the motion |

Focused tests for each step; the full tier one time at the end; no new slow test.

## 11. Decisions for Denis

| # | Decision | Proposal |
|---|---|---|
| D1 | One automatic rule for struts and foil halves | Yes |
| D2 | Load law of section 3 | Yes. It is simpler and two times more accurate than the cavity-length law |
| D3 | Two settings, `"severe"` and `"mild"` | Yes, and fly both for each study |
| D4 | Default | `"severe"` in waves, `"mild"` in calm water |
| D5 | Thick sections | `"severe"`: calculated wet face. `"mild"`: flat face |
| D6 | Air from a strut to its foil | `"severe"`: both halves. `"mild"`: one half, with the choking limit of `elata1967` |

**Order of the build:** the load law with a state set by hand in the tests (checks 1, 2, 7, 8), then
start and return (3, 5, 6), then strut to foil (4), then the boats (9, 10). A report after the first
step: if check 1 fails in the real solver, stop.
