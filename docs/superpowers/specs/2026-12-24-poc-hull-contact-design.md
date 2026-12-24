# The hull, step 2: contact of the POC in flight

Date: 2026-12-24. State: APPROVED by Denis 2026-12-24 ("yes", D1 to D3 as proposed).

Denis, 2026-12-24: "yes" to a short design for the hull contact of the POC, before any code.
Step 1 (the MiniPOC) is `2026-12-23-hull-contact-design.md`; its results are in
`docs/validation/hull.md`. This document has only what is different for the POC.

Records (not in the repository): `~/claude-scratch/2026-12-24/poc-hull/` (`make.py`, `steps.py`).
FS2 = fcs-sandbox2, checkout `~/chgit/fcs-sandbox-hs3`.

## 1. Intent

Today a hull of the POC that touches the water gives no force in HS and no health line. After this
step the POC can touch the water in flight and come up again, with forces of the correct size.

This is a real case in turns. The low hull goes down with the bank. The table is a calculation for
a coordinated turn at 25 kt, with the height of the controller point held. The value is the height
of the hull base line above calm water.

| Turn rate, deg/s | Bank, deg | Flight height 1.0 m | Flight height 0.6 m |
|---|---|---|---|
| 6 | 7.8 | 0.60 m | 0.20 m |
| 8 | 10.4 | 0.48 m | 0.08 m |
| 10 | 12.9 | 0.37 m | -0.03 m |
| 16 | 20.1 | 0.06 m | -0.34 m |

**Corrected in the build:** `lqi` holds the turn of 8 deg/s for each larger value (`poc_loop.md`,
6.5; flown: 7.85 deg/s, bit-equal for 8, 10 and 12). So with `lqi` the rows of 10 and 16 deg/s do not
occur, and the low hull stays dry in calm water. It touches in a push and in a sea.

FS2 accepts turn rates to 16 deg/s and flight heights from 0.6 to 1.4 m. FS2 states 0.04 m of
clearance for its model at 25 kt and 15.4 deg/s (`poc/control.py`). In a sea the margin is less.

## 2. Goals, non-goals, anti-goals

Goals:

- G1. `vessels/poc/poc.py` has its two hulls (`hs.Hull`). They act in `plant.py` and in
  `plant_hydraulic.py`.
- G2. The size of the known errors for this hull is written in `docs/validation/hull.md`.
- G3. At least one flight with the FS2 `lqi` in which a hull touches the water.

Non-goals: wave drag, the waves of a floating hull, take-off from rest, a trim or a linear model
with a wet hull (as in step 1). The SiFly. A change of the controller.

Anti-goals:

- A POC flight with dry hulls changes. It must stay bit-equal.
- New physics or a new constant. The laws are those of step 1, section 4.
- A constant is fitted on the CFD.

## 3. The hulls

- One demihull, 15.04 m long and 2.0 m wide, two times: at y = +-3.0288 m. This is half of
  `CLBeam`; it is an inference, not a value of the Gomboc project (`vessels/poc/assets/SOURCES.md`).
- **The file.** The source is `hull_260513_hydrostatics.stl` of the Gomboc project. It is not on
  this laptop. `vessels/poc/hull.glb` was made from it and has all its triangles two times. I
  compared one half of it with the FS2 copy: the same 5352 triangles, within 1e-7 m. See D1.
- **The tables.** Made in 17 s with 8 workers. Volume of one hull: 32.948 m3 from the tables,
  32.947 m3 from the mesh. The two hulls share one table.
- **The range of the laws.** The transom law is good from `C_v` 2 up. The POC has `C_v` 1.7 at
  15 kt, 2.3 at 20 kt, 2.8 at 25 kt and 3.9 at 35 kt. Below about 18 kt the health line
  `hull_outside_source` comes, as designed.

## 4. The time step: no smaller steps

**A correction.** The step 1 design says that the POC needs smaller steps in contact, because the
error at 12.5 ms goes to -27 %. That number is from the MiniPOC hull, with a mean over 20 ms. The
POC hull is 7.5 times longer, so the same contact is about 2.7 times slower (Froude scale), and
12.5 ms is only 1.6 samples in 20 ms.

Measured now on the POC hull (hulls alone with the mass of the boat, the weight carried by the
foils, 0.5 s, 8 places of the first touch in a step, against 0.5 ms steps). The value is the
largest mean over 50 ms (4 steps) of the upward acceleration at the centre of gravity.

| Down m/s | Trim deg | Forward m/s | Heel deg | Side m/s | Mean of 50 ms, g | Error at 12.5 ms, mean (range) | At 6.25 ms | Height error at 12.5 ms, mm | Pitch error, deg |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 0 | 0 | 0 | 0 | 0.138 | -1.5 % (-2 to -1) | -0.7 % | 7 | 0.01 |
| 2 | 0 | 0 | 0 | 0 | 0.386 | -1.9 % (-2 to -2) | -1.0 % | 9 | 0.01 |
| 0.5 | 0 | 12.86 | 0 | 0 | 0.042 | +1.5 % (0 to +3) | +0.6 % | 8 | 0.03 |
| 1 | 0 | 12.86 | 0 | 0 | 0.227 | -5.9 % (-7 to -6) | -3.1 % | 12 | 0.04 |
| 2 | 0 | 12.86 | 0 | 0 | 0.420 | -4.7 % (-5 to -5) | -2.6 % | 12 | 0.03 |
| 1 | 2 | 12.86 | 0 | 0 | 0.193 | -5.0 % (-5 to -5) | -2.6 % | 4 | 0.02 |
| **1** | **-2** | **12.86** | **0** | **0** | **0.218** | **-18.4 % (-24 to -9)** | **-12.2 %** | **19** | **0.08** |
| 0.5 | 0 | 12.86 | 8 | 0 | 0.016 | +8.2 % (+7 to +9) | +3.9 % | 7 | 0.01 |
| 0.5 | 0 | 12.86 | 20 | 0 | 0.030 | +0.4 % (-1 to +2) | +0.2 % | 7 | 0.01 |
| 0.5 | 0 | 12.86 | 20 | 1 | 0.031 | +0.8 % (-1 to +2) | +0.3 % | 7 | 0.01 |
| 1 | 0 | 18 | 0 | 0 | 0.272 | -8.3 % (-10 to -7) | -4.1 % | 16 | 0.07 |
| 1 | 3 | 7.7 | 0 | 0 | 0.180 | -5.9 % (-8 to -4) | -2.8 % | 1 | 0.03 |

- In 11 of the 12 cases the mean error is 8.3 % or less. The contact with 20 deg of heel, as in a
  turn, has less than 1 %.
- **The worst case is a contact with the bow down 2 deg: -18 %.** This is 0.04 g. The motion after
  0.5 s is still within 19 mm and 0.08 deg.
- Half of the step does not repair the worst case (-12 %) and doubles the hull work.
- The laws have a larger error than this: the lift is 15.5 % low at flight speed (`hull.md`,
  section 4).

Proposed: 12.5 ms with no smaller steps. The health text and `hull.md` say that a bow-down contact
can be 20 to 25 % too soft. The option that I do not propose: the rigid body and the hulls in 4
sub-steps while the foil loads stay constant. It changes `advance`, needs its own checks, and the
table says that it gives a small gain in motion.

## 5. What does not change

`hydrosandbox.hull`, `sim.hulls` and `advance` take any `hs.Hull`: no code for the POC. The mesh is
in the craft file, so the layer id `hull` of the craft changes and the other ids do not. Kept trims
stay good. The user makes the tables one time with `hs hull vessels/poc/poc.py`; without them the
flight has the note `hull_not_in_flight`, as for the MiniPOC.

The drive of `plant_hydraulic.py` gets only the loads of its own flaps and joints
(`plant/drive.py`, `loads_of`), so the hull load does not go into the hydraulics. This is read from
the code and not tested: check P2.

## 6. Checks

| # | Check | Pass |
|---|---|---|
| P1 | POC flights with dry hulls, `plant.py` and `plant_hydraulic.py`, 60 steps against no hulls | bit-equal |
| P2 | `plant_hydraulic.py` with a wet hull: the drive steps and there is no fault | finite, no fault |
| P3 | Floating position: tables against the mesh, hulls alone | within 5 mm and 0.05 deg |
| P4 | The table of section 4 again, from the repository script | reported; the bow-down case is a stated limit |
| P5 | Hull forces against the 66 POC RANS cases (the wet ones) | reported, no pass value: StarCCM runs on a geometry that is not exactly ours |
| P6 | Push at 25 kt with the FS2 `lqi`, calm water, deep enough to touch | finite; described |
| P7 | Turn that touches: flight height 0.6 m, turn rate above 8 deg/s, FS2 `lqi` | described. The boat may be lost |
| P8 | Head sea that touches at flight height 0.6 m, two seeds | described |
| P9 | Step time of the POC with a wet hull on the laptop | under 12.5 ms, median |

- P3 has 5 mm in place of 1 mm: the hull is 7.5 times longer.
- P7 is new ground: the FS2 `lqi` was flown on the HS POC to 6 deg/s only. If the boat is lost, the
  flight without hulls says if the hull or the controller is the cause.
- P6 to P8 each fly two times, with hulls and with no hulls.

## 7. Limits

- All limits of step 1: hull drag 42 to 52 % low, lift 15.5 % low from `C_v` 2 up, no damping by
  waves that the hull makes, no downward force at exit.
- The two hulls do not see each other. The foils do not see the water that a hull moves.
- The boat has open hinge gaps and HS has sealed flaps, so the real `lqi` margin in P6 to P8 is
  probably smaller.

## 8. Decisions for Denis

- D1. The hull file. Proposed: write one demihull from `vessels/poc/hull.glb` as
  `vessels/poc/assets/poc_demihull.stl`, with its origin in `SOURCES.md`. The other way: you copy
  `hull_260513_hydrostatics.stl` from the other machine, and I check its hash.
- D2. No smaller steps in contact (section 4). Proposed: yes.
- D3. The RANS cases are reported and give no pass value. Proposed: yes.

## 9. Order of the build

1. The hull file, `hs.Hull` in `poc.py`, P1 and P3. 2. `scripts/validate_hull.py` for the two
crafts, P4 and P5. 3. The flights P6 to P8, with P2 and P9. 4. The POC section in `hull.md`, the
correction in the step 1 design.

## 10. The build, 2026-12-24

| Check | Result |
|---|---|
| P1 | bit-equal, both run files |
| P2 | hulls 0.27 m deep in 33 steps, no fault |
| P3 | -3.07 mm, -0.017 deg: pass |
| P4 | as section 4 |
| P5 | 43 wet cases: lift +8.6 % (median with sign), 18.2 % (median size), drag 53 % low |
| P6 | hulls 0.24 m deep, back in 1.81 s (3.25 s with no hulls) |
| P7 | calm water: no touch, `lqi` stops at 8 deg/s. In a sea: 0.59 m deep, the turn holds |
| P8 | touches of 0.07 and 0.10 m, 0.01 of the weight |
| P9 | **not kept**: 14.7 ms on the laptop, also with no hulls; the hulls add nothing |

- P6 to P8 fly at the flight height 0.6 m: a push of 400 kN for 0.5 s from 1.0 m did not touch.
- P7 has a turn in a sea in place of a faster turn, which `lqi` does not fly.
- `ros/scripts/minipoc_disturbed.py` is now `disturbed_flight.py`, for the two vessels.
