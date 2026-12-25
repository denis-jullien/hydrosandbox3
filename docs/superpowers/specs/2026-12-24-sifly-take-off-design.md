# The SiFly from rest to flight

Date: 2026-12-24. State: BUILT 2026-12-25 on the branch `sifly-take-off` (approved the same day, D1 to D5
as proposed). Results of T1 to T9: `docs/validation/sifly.md`, "From rest to flight and back".

Denis, 2026-12-24: "yes" to a design for the SiFly take-off (low-speed foil rule, hull, wave drag),
with a corpus search first.

Records (not in the repository): `~/claude-scratch/2026-12-24/sifly-low-speed/` (foils) and
`~/claude-scratch/2026-12-24/sifly-take-off/` (board). FS2 = fcs-sandbox2, checkout
`~/chgit/fcs-sandbox-hs3`. All measurements below are from these scratch scripts on the laptop.

## 1. Intent

Today the SiFly flies in HS from 4 m/s up and has no hull force (limit L2 of
`docs/validation/sifly.md`). After this step it can float at rest, speed up, leave the water, and
come down again. The FS2 controller can then fly its own take-off schedule on the HS plant.

Three things are missing: a foil load that is reliable near zero speed, the force of the board, and
the drag of the board below take-off.

## 2. Goals, non-goals, anti-goals

Goals:

- G1. One run from the floating position to flight, with no jump at a change of model.
- G2. The board is a `hs.Hull` of `vessels/sifly/sifly.py`.
- G3. The size of each known error is written in the SiFly page.

Non-goals: ventilation, a rider, the live desk at real time below 4 m/s, a new controller, the
radiation of waves by a floating board.

Anti-goals:

- A SiFly flight above 4 m/s with a dry board changes. It must stay bit-equal.
- The MiniPOC or the POC changes.
- A constant is fitted on the FS2 take-off. FS2 is a comparison only.

## 3. The foils near rest

**What fails.** The free flight is clean when it starts at 1 m/s. From 0.05 m/s it is not reliable
in any solve that I tried: pitch and heave start the fault. The probable cause is that the wake
stays at the foil. The load with a straight wake (`captive`) is smooth from 0.05 to 11 m/s: its
coefficient changes by 2.5 % or less.

**The rule.**

| Speed | Foil load | Source |
|---|---|---|
| Below 1 m/s | Straight wake, new at each step from the velocity of that step. No memory of the wake | quasi-steady lift: `faltinsen2005` section 7.2.8, eq. 7.76 to 7.78 |
| 1 m/s and up | The wake that HS has today | - |
| 0 exactly | No lift, only added mass and buoyancy | the lift goes to 0 with the speed, eq. 7.77 |

HS has the two parts already: `captive` uses this straight wake, and each flight starts from it.
So the change at 1 m/s is a normal flight start at that moment. On the way down the change is at
0.8 m/s, so that a small speed change does not switch back and forth.

**Its error.** The quasi-steady load has no delay. In 2-D the true damping is between 50 % and
100 % of it (`faltinsen2005` eq. 7.80, figure 7.25). After a sudden start the lift is 50 % at once
and 90 % after 6 chords (`newman2018` section 5.18). Six root chords of the main foil are 0.74 m.
At 1 m/s the water pressure is 6 % of its value at 4 m/s, so the error is on a small load.

**Gap.** I found no source in the corpus for the change between the two models, or for its speed.
The 1 m/s is a numerical choice from the measurement above. Check T2 moves it.

**A solve for the take-off.** The wake buffer must be long enough for the lowest speed. With the
solve of today the elevator lift is 76 % wrong at 1 m/s. A new parameter value gives a solve from
1 m/s. The two solves of today do not change.

| Lowest speed of the solve | Step at 6 m/s | Step at the lowest speed |
|---|---|---|
| 4 m/s (today) | 3.1 ms | 4.1 ms |
| 2 m/s | 3.4 ms | 8.5 ms |
| 1 m/s | 3.9 ms | 23.6 ms |

Real time is 5 ms. So a take-off runs slower than real time between 1 and about 4 m/s.

**Limit.** The free-surface effect uses the values of 1.825 m/s for each lower speed, as today.

## 4. The board

- The file: `board_hull.stl` of FS2, a rough model and not a measurement (its `README.md`). HS shows
  the same shape today as `hull.glb`.
- HS makes its tables in 2 minutes. Floating position of the board alone at 37 kg, against the
  mesh: -0.03 mm and -0.0004 deg.

**The laws of the hull design hold for a flat bottom.** I held a flat plate and compared its lift
with `savitsky1964` eq. 15 (its range: `C_v` 0.60 to 13, trim 2 to 15 deg, length/beam to 4). `C_v` is
the speed divided by `sqrt(g x beam)`; for the board `C_v` 1 is 2.4 m/s.

| `C_v` | HS lift / Savitsky, 12 cases for each row |
|---|---|
| 0.6 | 1.08 to 1.33 |
| 1.0 | 1.04 to 1.18 |
| 1.5 | 0.96 to 1.11 |
| 2.0 | 0.90 to 1.08 |
| 3.0 | 0.83 to 1.00 |
| 4.0 | 0.79 to 0.89 |

**They do not hold for the stern of the board.** The flat bottom ends at x = -0.71 m. Behind it a
bevel goes up at 33 deg. The law reads the bevel as strong suction. The result is false: 38.5 N of
drag at 1 m/s, and no steady position when the board is towed from 2 to 4.5 m/s.

**The rule: the hull ends where the flat bottom ends.** Water leaves a sharp edge at the stern;
`savitsky1964` and `garme2005` both have a hull that ends there. With this end HS finds a steady tow
at each speed from 0.5 to 6 m/s. The price: the hull has 2 % less buoyancy at rest. By calculation
the board floats 1 to 2 mm deeper. `hs.Hull` gets one new optional value, the x of this edge.
Without it nothing changes.

## 5. The drag of the board

Drag of the board alone, 37 kg, towed at its centre of gravity (no foils). The weight is 363 N.

| Speed, m/s | HS, section 4 | FS2 | `savitsky1964` |
|---|---|---|---|
| 1 | 9 N | 2 N | outside its range |
| 2 | 36 N | 17 N | 26 N |
| 3 | 72 N | 39 N | 36 N |
| 4 | 99 N | 64 N | 44 N |
| 5, planing | 41 N | 61 N | 48 N |
| 6, planing | 49 N | 58 N | 53 N |

HS and FS2 have a different trim, and Savitsky has a flat plate with no nose. None of the three is a
measurement of this board.

**HS has two steady positions from 4.5 m/s up:** nose in the water (105 N) and planing (36 N). Below
4.5 m/s it finds only the first. In a take-off the foils lift the board before this speed, so the
steady tow at 3 to 4 m/s is a hard case, not the normal one.

**One term to add.** HS puts the static water pressure along the vertical only. A planing bottom
also has its backward part: drag = lift x tan(trim) (`savitsky1964` eq. 17). The dynamic part is in HS
already. I add the static part only, when the bow is up. It is 2 to 16 N in the table above and is
not in the HS column. At rest it must be 0, because the water also pushes on the stern. The share
between the two is `U^2 / (2 g z)`, at most 1, with `z` the depth of the stern edge: the condition of
`payne1995` eq. 9 to 11 for a dry stern. He uses it for the loss of lift; its use for the drag is my
inference. His data start at `C_v` 0.61 (1.4 m/s); below that a health line says "outside its
source".

**No separate wave drag.** The reasons:

- The thin-ship method (Michell) is for slender hulls. FS2 does not use it for this board either.
- The regression of Mercier and Savitsky needs a bow half-angle of 32 to 66 deg and a beam/draught of
  3.3 to 8 (`tavakoli2018` table 2). FS2 gives about 68 deg for the board, and its beam/draught is
  about 9.
- HS is already the highest of the three between 2 and 4 m/s. One more term makes that worse.

**Measurements of similar boards.** `lahlou2019` towed four surfboards (2.3 to 2.9 m, with a 17 kg
weight on top) from 0.8 to 3.3 m/s. The drag was 2 to 4 N at 0.8 m/s and 20 to 35 N at 3.3 m/s, and the
trim had its maximum of about 8.5 deg at 1.5 m/s. The mass of the boards is not in the parts that I
read, so I cannot give drag/weight. This is a check of the shape and size of the curve only.

**Limit.** The strip method is stated for `C_v` above 1 and trim above 2 deg (`tavakoli2018` section
2.2.2). A take-off starts below that. I keep the law there, with a health line, because the corpus
gives no change-over law. The error at 1 m/s is about 7 N, 2 % of the weight.

## 6. The time step in contact

The board alone falls on the water, 8 places of the first touch in a step, against 0.25 ms. The
value is the largest mean over 20 ms.

| Down m/s | Trim deg | Forward m/s | Heel deg | Mean, g | Error at 5 ms, mean (range) |
|---|---|---|---|---|---|
| 0.25 | 0 | 0 | 0 | 0.60 | +8 % (-6 to +40) |
| 0.5 | 0 | 0 | 0 | 1.49 | +8 % (-1 to +36) |
| 1 | 0 | 0 | 0 | 3.34 | +10 % (-1 to +29) |
| 0.5 | 0 | 4.5 | 0 | 1.41 | +13 % (+3 to +43) |
| 0.5 | -2 | 4.5 | 0 | 0.59 | +8 % (+3 to +14) |
| 0.5 | 3 | 4.5 | 0 | 0.78 | -1 % (-6 to +3) |
| 1 | 3 | 4.5 | 0 | 1.37 | +2 % (0 to +5) |
| 0.5 | 2 | 4.5 | 8 | 0.59 | +3 % (0 to +6) |
| 0.5 | 5 | 3 | 0 | 0.78 | -4 % (-7 to -2) |

- With the bow up or some heel the error is 7 % or less.
- **A level contact can be 43 % too hard.** Half of the step does not help (+41 %). In reality the air
  under a level flat bottom makes this contact much softer (`chuang1966`), and HS has no air. So the
  level peak is not a value to use, at any step.

These runs have the stern bevel in them. Check T5 makes the table again with the end of section 4.

## 7. Checks

| # | Check | Pass |
|---|---|---|
| T1 | SiFly flights of today, dry board, 60 steps | bit-equal |
| T2 | Take-off with the change of foil model at 0.7, 1.0 and 1.5 m/s | reported: time, height and pitch at 4.2 m/s |
| T3 | The step at the change of foil model, up and down | load jump under 1 % of the weight |
| T4 | Float at rest: board tables against the mesh; full craft 10 s with no thrust | 2 mm, 0.3 deg; finite |
| T5 | Contacts of section 6 again, from the repository script | reported |
| T6 | Flat plate against `savitsky1964` eq. 15; board drag against section 5 and `lahlou2019` | reported, no pass value |
| T7 | Take-off at 5 ms and 2.5 ms, calm water | time to 4.2 m/s within 5 % |
| T8 | FS2 schedule and controller on the HS plant, calm and Hs 0.10 m, two seeds | described. FS2: 2.30 s, 4.68 m/s |
| T9 | Touch-down from flight, thrust cut | finite; described |

If T2 gives almost the same result for the three speeds, the model change is not important. If not,
the design comes back to you before the merge.

## 8. Limits

- A floating board has too little heave and pitch damping: it makes no waves. FS2 has this term. A
  take-off is short, so the effect is small there; a long float is not a valid case.
- The board and the foils do not see each other's water.
- The propeller pitch ratio is assumed (1.4), so the thrust, and with it the take-off time, is not a
  prediction.
- No measurement of this board or of a SiFly take-off is known to me.

## 9. Decisions for Denis

- D1. Straight wake below 1 m/s, the wake of today above (section 3). Proposed: yes.
- D2. A separate solve for the take-off, slower than real time below about 4 m/s. Proposed: yes.
- D3. The hull ends at the edge of the flat bottom, x = -0.71 m (section 4). Proposed: yes.
- D4. No wave drag law; add only the static part of the pressure drag (section 5). Proposed: yes.
- D5. 5 ms in contact; a level contact is a stated limit (section 6). Proposed: yes.

## 10. Order of the build

1. The end of the hull and the static pressure drag in `hydrosandbox.hull`, T6; the MiniPOC and the POC
bit-equal. 2. The board in `sifly.py`, T1, T4, T5. 3. The straight wake at low speed and the take-off
solve, T2, T3, T7. 4. The flights T8 and T9. 5. The SiFly page, and L2 removed.
