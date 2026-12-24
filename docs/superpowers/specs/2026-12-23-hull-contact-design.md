# The hull, step 1: contact and floating

Date: 2026-12-23. State: APPROVED by Denis 2026-12-23 ("yes", D1 to D4 as proposed). The build is done (section 11); the results are in `docs/validation/hull.md`.

Denis, 2026-12-23: "could you look into adding hull support ? in fcs-sandbox we had an
implemetation, whith care on handling dynamics effect". Then "ok" to: contact during flight
first, on the MiniPOC, with this design before any code.

Words: FS2 = fcs-sandbox2 (`~/chgit/fcs-sandbox-hs3`). A **station** is one cross-section of a
hull. **Entry**: the immersion of a station grows. **Exit**: it decreases.

Records (not in the repository): `~/claude-scratch/2026-12-23/hull-contact/spike/`, a throwaway
calculation of the time scheme (`drop.py`, `exit.py`).

## 1. Intent

Today a hull that touches the water gives no force in HS. In the recorded flights the lowest hull
point of the MiniPOC is only 0.0537 to 0.0674 m above calm water (`docs/validation/minipoc_loop.md`).
So a small error of height is a contact that the simulator does not see.

After step 1 the MiniPOC can touch the water, skim, fall on the water, and come up again, with
forces that are finite and of the correct size.

## 2. Goals, non-goals, anti-goals

Goals:

- G1. A part `hs.Hull`, with no code for one craft. The MiniPOC is the first user.
- G2. The forces of section 4, in `advance`, in calm water and in a sea.
- G3. The added mass is implicit and is counted one time (section 5).
- G4. A health line when a hull is wet, and when a law is used outside the range of its source.

Non-goals (step 2 or later):

- Wave drag of the hull, and the waves that a floating hull makes (radiation memory).
- Take-off from rest. The lattice at a speed near zero is not checked.
- A trim or a linear model with a wet hull. They give a health line if the hull is wet.
- The flow between the hull and the foils. Slamming pressure on the structure.

Anti-goals:

- A flight with a dry hull changes. All stored keys must stay bit-equal.
- A spike that depends on the time step decides a flight.
- An equation with no source that is not marked as a gap.

## 3. The part and its tables

`hs.Hull(name, file, placement)`: one closed mesh for each hull body. The MiniPOC has two.

**Finding.** The MiniPOC is a catamaran, but the HS craft file has one hull mesh on the centre
plane, as a reference only. The file is ONE demihull. FS2 states that Gomboc puts it at
y = +-0.400 m (`BaseBoat.bic:197`, `Parameters.bic:103`: half of `CLBeam`). I did not read the
Gomboc files: they are not at the path that FS2 gives on this machine. Decision D1.

An offline command makes the tables of each station against the immersion and the heel: wet area
and its centroid, waterline beam, wet girth, side depth, and the 3 x 3 added mass (sway, heave,
roll) of the section.

- The added mass is that of infinite frequency (potential zero on the water surface):
  `faltinsen2005` section 8.3.1. It comes from a 2-D panel method, calculated before the run for
  a set of draughts: `garme2005` section 2.
- The generator is written new in HS. The FS2 code is a pointer, not a source. Its tables serve as
  a cross-check only.
- The tables depend on the mesh and the water density, not on the mass or the centre of gravity.
  FS2 pins them to all four, so an FS2 table is refused after each change of mass. HS has no such
  limit in step 1, because the radiation memory (which needs the floating position) is not in it.

## 4. The forces

The force of each station is the rate of change of the momentum of the water that it moves, plus
the weight of the water that it displaces (`garme2005` eq. 1 to 4).

| Term | Law | Source |
|---|---|---|
| Hydrostatic | `rho g A` along the world vertical, at the centroid of the wet section | `garme2005` eq. 2 and 4 |
| Added mass | section added mass x relative acceleration | `garme2005` eq. 5, 7; `faltinsen2005` eq. 8.44 |
| Slamming, entry only | relative velocity x rate of change of the added mass | `garme2005` eq. 6; `faltinsen2005` eq. 8.44 |
| Slamming at exit | none: only the added-mass force stays | `faltinsen2005` section 8.3.1; `tassin2013` section 2.2.3; `korobkin2013` eq. 2.17 |
| Lift from forward speed | change along the hull of `U` x section momentum | `faltinsen2005` eq. 9.2, 9.3 |
| Pressure loss at the transom | the whole 2-D load x `tanh(2.5 x1 / a)`, `a = 0.34 B C_v` | `garme2005` eq. 21, 22 |
| Friction | ITTC line on the wet girth | `faltinsen2005` eq. 2.4 |
| Side drag | `0.5 rho C_D D v abs(v)`, `C_D` of a circular cylinder that starts from rest (2D+t) | `faltinsen2005` eq. 10.61, 10.65. The hull is not a circular cylinder: a stated limit |
| Pile-up | the added mass is read at the immersion x `C_pu`, `beta = atan(immersion / half beam)` | `garme2005` eq. 13. `beta` of a round section is a choice of HS. Approved by Denis 2026-12-23 |

`x1` is the distance forward of the transom, `B` the beam of one hull, `C_v = U / sqrt(g B)`.

Notes:

- **The transom.** At 6 m/s the MiniPOC hull has `C_v` 3.8. This is in the range of the source
  (above 2). The factor goes to 1 by itself when the speed goes to 0, so it needs no blend. Below
  `C_v` 2 a health line says that the law is outside its source. FS2 uses a different law for the
  hydrostatic part (`payne1995`) and the Garme law for the momentum part. HS uses Garme for the
  whole load, as the paper does.
- **No separate term for the flow at wet chines.** The panel method includes it (`garme2005`
  section 2.1). A second term would count the same lift two times.
- **In a sea** each station uses the height and the velocity of the sea at its own place.
- **Known errors.** `tavakoli2020`: the strip method can give a negative section force when the
  hull leaves the water in short waves. `tveitnes2001` eq. 7-25, 7-26 measures at exit a force
  against the motion that is not in this model. It is a stated limit, and check C3 gives its size.

## 5. The time scheme

HS makes one first-order step: 5 ms for the MiniPOC. FS2 makes RK4 stages of 5 ms with the
slamming term as an explicit force.

The usual form of the slamming force (velocity x slope of the added mass x immersion rate) reads a
slope that is very steep at the first contact. So the force depends on the step. HS writes the
balance of momentum over the whole step in place of it (`faltinsen2005` eq. 8.44, integrated over
the step; the integration is algebra, no new physics). For each station, with `A0` the added mass
at the start of the step and `A1` at the end:

- entry: `A1 V1 - A0 V0 = - force x dt`
- exit: `A1 V1 - A1 V0 = - force x dt`

`A1` is read at the immersion that the velocity at the start of the step gives. With `H1` the sum
of the stations at the end, and `H_keep` the same sum with `A0` at entry and `A1` at exit:

`(M + K + H1) a = [right side of today] + hull force - (H1 - H_keep) nu / dt`

**Why the hull does not go into the mass matrix `M`.** `body_update` adds the rate of change of
`M` at each step. At entry this is correct. At exit it is wrong: the hull gets a kick upward.

Measured with the FS2 tables of the MiniPOC (heave and pitch only, no foils):

| Case | 0.25 ms step | 5 ms step |
|---|---|---|
| Drop at 1 m/s, momentum form: largest mean over 20 ms | 0.67 g | 0.70 g |
| Drop at 1 m/s, slope form: same | 0.64 g | 0.80 g |
| Drop at 2 m/s, momentum form | 2.36 g | 2.35 g |
| Drop at 2 m/s, slope form | 2.32 g | 2.71 g |
| 6 m/s, bow down 3 deg, 1 m/s down, momentum form | 0.88 g | 0.85 g |
| Same, slope form | 0.86 g | 0.98 g |
| Exit at 1 m/s from 0.10 m, momentum form: largest upward kick | none | none |
| Exit, hull inside `M` | 3.8 g | 2.0 g |

So the momentum form needs **no sub-steps** at 5 ms: the 20 ms mean is within 4 % in these cases.
The single largest value still depends on the step (4.4 g against 2.9 g at 2 m/s). It is not a
result to use, and the output says so. At 12.5 ms (the POC) the 20 ms mean is 8 to 16 % low in the
three hard cases: the POC needs its own check later.

Cost: one pass over 60 stations with NumPy takes 0.08 ms in a rough test. A step needs two. It
runs on the host while the GPU works. A dry hull costs one height test.

## 6. Output

- The wrench of each hull, the force of each station, the lowest point above the water.
- A health line while a hull is wet: which hull and how deep.
- The station forces also go to the live desk, for the hull wake (after this step).

## 7. Checks

| # | Check | Pass |
|---|---|---|
| C1 | Dry hull: the MiniPOC flights and the stored keys | bit-equal |
| C2 | Section added mass against closed forms (flat plate, half circle, rectangle) | within 1 % |
| C3 | Wedges at constant speed, entry and exit, `tveitnes2001`, read again from the figures | reported; the band is set with Denis after the first run |
| C4 | Floating position against the volume of the mesh, hull alone | within 1 mm and 0.05 deg |
| C5 | Drops and oblique contacts at 5 ms against 0.25 ms, 20 ms mean | within 5 % |
| C6 | MiniPOC CFD of the hull pair (22 cases + 32 scaled from the POC) | reported, no band: lift and pitch moment. Drag is low by the missing wave drag |
| C7 | Closed loop: the MiniPOC pushed down on the water at 6 m/s, calm and in a sea | finite; the result is described, no pass value |
| C8 | Step time with the hull wet | median under 4 ms |

FS2 has 9 % median error in lift on the 22 cases. This is a comparison, not a target.

## 8. Limits of step 1

- A floating hull has too little damping in heave and pitch: the waves that it makes are not there.
- Hull drag is too low while the hull carries much weight. In a short contact the friction and the
  backward part of the lift are there.
- The volume of a strut inside a hull counts two times (FS2 measured 0.12 % of the MiniPOC weight).

## 9. Decisions for Denis

- D1. The MiniPOC has two hulls at y = +-0.400 m. Proposed: yes.
- D2. No wave drag and no radiation memory in step 1. Proposed: yes.
- D3. The momentum form of section 5, with no sub-steps. Proposed: yes.
- D4. The CFD cases are reported and give no pass value. Proposed: yes.

## 10. Order of the build

1. Section added mass and tables, C2. 2. `hs.Hull` and the MiniPOC file. 3. Forces and the time
scheme on a hull alone, C3 to C6. 4. `advance`, health lines, output, C1, C7, C8. 5. The record page.

## 11. Build notes

**Step 1, 2026-12-23.** `hydrosandbox.hull.section` and `hydrosandbox.hull.tables`.

- C2 passes: half circle, wedges of 5 to 70 deg and the square are within 0.2 % of the closed
  forms (`korotkin2009` section 5.7.3, `faltinsen2005` eq. 9.63).
- MiniPOC hull (one demihull, closed mesh, 124.307 l): the volume of 60 stations is 124.313 l. The
  wet areas are those of the FS2 table to all printed digits, the added mass is within
  approximately 1 % at 21 points at 0.02 to 0.1 m of immersion, upright only. Tables of 30
  stations, 7 heel angles and 32 immersions take 50 s.

**Open: the pile-up of the water (found in step 1, not in sections 4 and 9).** `garme2005` reads
the added mass at the draught times a factor `C_pu = pi/2 - beta (1 - 2/pi)` (`garme2004` eq. 3,
`beta` the deadrise angle). This design reads it at the undisturbed surface, as FS2 does. For a
dry-chine wedge the added mass goes with the square of the draught, so the entry force of the
source is `C_pu^2` times larger: 2.1 times at 20 deg. `tveitnes2001` section 9.1 measured a factor
of pi/2 and 0.89 times the Wagner-Sydow added mass. The formula has no `beta` for a round section
(gap). Proposed: run C3 with the factor and without it, then Denis decides.

**Step 2, 2026-12-23.** `hs.Hull`, `hs.Craft(hulls=...)`, `hydrosandbox.hull.kept`, `hs hull`.

- A hull is an entry of `hulls`, not of `parts`: it has no lattice. It has its own layer id
  (`craft.ids.hull`). No other layer id moves, so no key of a trim or a mesh moves.
- The tables: 60 stations, heel -30 to 30 deg in steps of 5, 32 immersions. The MiniPOC takes 26 s
  with 8 workers. The two hulls share one table (one file; the place is not in the key).
- D1 has a second source now: in `hull.glb`, the middle of each hull is at 0.401 to 0.404 m from
  the centre plane at 5 stations. The craft file has 0.400 m.
- The reference of the hull file on the centre plane stays: the studio shows it, and it does not
  show the entries of `hulls` yet.

**Check C3, entry with dry chines, 2026-12-23.** The slamming coefficient `F / (rho w^2 z)` of
`tveitnes2001` table 6-1 (constant speed, hydrostatic part removed) against the added mass of
`hydrosandbox.hull.section`. Each error is against the measured value (at 60 deg: against his CFD).

| Deadrise | Measured | No pile-up | `garme2005` factor (eq. 13) | Factor pi/2 (Wagner) |
|---|---|---|---|---|
| 5 deg | 825 | -52 % | +14 % | +19 % |
| 10 deg | 180 | -47 % | +19 % | +30 % |
| 15 deg | 72.1 | -45 % | +20 % | +36 % |
| 30 deg | 12.9 | -40 % | +15 % | +49 % |
| 45 deg | 3.56 | -33 % | +10 % | +65 % |
| 60 deg | (CFD 0.818) | -12 % | +25 % | +118 % |

- So this design and FS2 give 33 to 52 % too little entry force on a wedge from 5 to 45 deg. The
  factor of the source gives 10 to 20 % too much. `garme2005` section 2.1 says the same of his
  panel method: the `tveitnes2001` force is just below it.
- A round section has no deadrise angle. The MiniPOC bottom is round: 13 to 35 deg at the keel,
  84 deg and more at the sides. `faltinsen2005` eq. 8.48 gives the pile-up of any symmetric shape,
  but it is for a small slope, and on a wedge it is the factor pi/2 (last column). Proposed: the
  `garme2005` factor with `beta = atan(draught / half water line beam)`. This is the deadrise angle
  for a wedge. For a round section it is a choice of HS with no source, and it stays marked so.
- C3 for wet chines and for exit is not done.

**The side drag, read first-hand.** `faltinsen2005` eq. 10.61: `0.5 rho C_D D v |v|` for each metre.
Section 10.6.1 states that it needs a sideways speed larger than the forward speed. Section 10.6.2
gives less than about 60 % of it for `V L / (U R) < 5`. A MiniPOC contact in flight is there: at 6 m/s
and 0.3 m/s sideways, `L / R` is about 15 and the ratio is below 1.

**Step 3, 2026-12-23.** `hydrosandbox.hull.forces.HullStrips(tables, at_m, fluid).load(...)` gives
`wrench - added @ a` of one hull for one step. The simulator does not use it yet. A wet hull costs
0.67 ms and a dry one 0.035 ms on the laptop, for each hull (the rough test of section 5 had 0.08 ms).

Changes to sections 4 and 5:

- The heave of a station has the forward speed x the slope of its lowest line (`faltinsen2005`
  eq. 9.2, the local trim angle). This is the bow camber of `garme2005` eq. 2, 4.
- The lift from forward speed is in the momentum balance and not a separate term: the plane of
  water at x was at `x + U dt` one step before.
- Each step starts from the added mass where the last step left it (`last`). A new reading at the
  real pose counts a part of the momentum two times. Over 8 contact phases of 8 drops, the largest
  pitch error after 0.2 s goes from 0.72 to 0.066 deg.

| Check | Result |
|---|---|
| C3 wet chines, 15 and 30 deg | with pile-up the force is largest at the measured depth (`z/d` 0.64); without it at 1.0. From `z/d` 1.5 up HS is low: at 2.0, 0.74 and 0.42 against 1.2 and 0.9 |
| C3 exit | HS has no force. `tveitnes2001` eq. 7-25 measures up to `1.08 cos^2(beta) 0.5 rho w^2 b` against the motion |
| C4 | pass: 0.02 mm and 0.002 deg |
| C5, 20 ms mean, 5 ms against 0.25 ms | **not a full pass.** The mean over 8 contact phases is within 5 % in 7 of 8 cases; the heeled contact has -6.9 %. One single phase has up to 12 % (1 m/s, level, no speed) |
| C6, 22 new cases, median error | lift 4.5 %, pitch moment 14 %, drag 52 % low |
| C6, 32 scaled cases | lift 7.4 %, pitch moment 30 %, drag 42 % low |
| C6, `C_v` 2 and more (22 of the 54) | lift 15.5 % low, pitch moment 25 % |

The pile-up does not make C6 better or worse (lift 4.5 against 4.2 %, 7.4 against 8.4 %): these
cases are steady. The FS2 value for the 22 cases is 9 %, with constants that were fitted on CFD.
At 12.5 ms the 20 ms mean of the MiniPOC is up to 27 % low. Corrected 2026-12-24: this does not
apply to the POC, whose hull is 7.5 times longer. It needs no smaller steps
(`2026-12-24-poc-hull-contact-design.md`, section 4).

**Step 4, 2026-12-23.** `hydrosandbox.sim.hulls`: `flight_hulls(craft, solve, store)` gives the
hulls of a flight when the store has the tables of each hull and the solve has a free surface,
else a note (`hull_not_in_flight`) that each step carries. `advance` makes the load in the host
work between `start` and `finish` and puts it in the body update only when a hull is wet.
`Outputs.hulls` gives the contact of each hull. The state and the command of a flight with hulls
have the id `hull` too; the ids of a trim do not change, so a kept trim stays good.

The closed loop of C7 is an LQR on the 5 ms step, made from `Simulator.linear_model` at the trim
of `vessels/minipoc/plant.py` (6 m/s, hulls 0.067 m above the water), all states known. It is not
the FS2 controller.

| Check | Result |
|---|---|
| C1 | pass: 60 steps of the MiniPOC with dry hulls and with no hulls are bit-equal |
| C7, 1000 N down at the CG for 150 ms | the body origin goes from 0.065 to 0.032 m; no contact |
| C7, 2000 N, same | 25 wet steps, 0.026 m deep, up to 0.32 of the weight up and 0.59 down (20 ms mean); back at the trim height after 1.2 s |
| C7, head sea 0.10 m, 2.0 s, 1.5 s of flight | no contact |
| C7, head sea 0.25 m, 2.5 s, same | 37 wet steps of 300, 0.066 m deep, at most 0.09 of the weight and 45 N of drag; the flight changes by some mm |
| C8 | laptop (RTX A2000): a wet step has 9.6 ms and a dry one 9.6 ms in calm water, 11.6 and 11.2 ms in the sea of 225 components. **Not measured on the record machine (4 ms limit)** |

- The downward load of the 2000 N case is the added mass of the water (about 15 kg) at the
  moment when the push ends and the foils lift the boat with 2.5 g.
- The station forces are not in `Outputs` yet: the live desk needs them for the hull wake.
- The two sources differ on the slope of the keel. `faltinsen2005` eq. 9.2 has it in the whole
  momentum (HS); `garme2005` eq. 6 has it only in the draught rate (tested without his bow camber terms, for which HS has no table). On the 22 CFD cases with `C_v`
  of 2 and more the mean error of the lift is -43 N against -16 N, and the RMS 66 against 56 N. HS
  keeps the form that conserves the momentum. The CFD is not used to choose.
