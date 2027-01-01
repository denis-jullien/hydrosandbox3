# Stall in the lift of our boats: steady first, delay later (design, 2027-01-01)

Status: waits for the approval of Denis. No solver code is changed.

## 1. Intent

`docs/validation/dynamic_stall.md` shows that a stall delay removes most of the error of a wing that
pitches fast past stall. This design asks what our boats need. The measurements of section 2 show
that the first need is a different one: **the boats fly with `lift="factors"`, and that mode has no
stall at all.** The lift of a strip goes on rising past the top of its section table.

Goals:
- A foil of the POC cannot give more lift than its section can give.
- The POC step stays far below 12.5 ms.
- A later stall delay has a fixed form and a fixed test.

Not goals: control work, drag or moment in dynamic stall, a change of the section tables.

## 2. What was measured

All on the RTX 5060 Ti, main fe187eb0, tables `tripped`. The laptop (A2000) is not measured.

**Cost of the coupled mode** (median step, ms):

| Boat | Case | factors | coupled, 2 passes |
|---|---|---|---|
| POC | calm | 2.15 | 2.37 |
| POC | waves 1 m | 2.71 | 3.24 |
| POC | crash landing | 2.54 | 2.90 |
| MiniPOC | calm | 1.32 | 1.42 |
| MiniPOC | waves 0.3 m | 1.79 | 2.15 |
| MiniPOC | crash landing | 1.45 | 1.59 |

**How often a foil is past stall, coupled mode**

| Case | Steps past stall | Nearest |
|---|---|---|
| Calm and waves, 5 s, POC to 2 m, MiniPOC to 0.6 m | 0 | not kept |
| 8 landings each, sink to 2.5 m/s, pitch -15 to 5 deg, heel to 25 deg | 0 | POC 1.0 deg, MiniPOC 1.9 deg below stall (3 hardest) |
| POC `mpc`, sea, oil pressure lost | 19 of 3201 | starboard elevator, 11 deg past |
| POC `mpc`, turn, one rake driven to an end (2 cases) | 0 | 6.7 deg below |
| POC `mpc`, sea, port rake driven to its high end | 0 | 5.8 deg below |
| POC `mpc`, turn, starboard yaw driven to its end, no safe state | 1761 (port rudder), 1135 (starboard rudder) | 25 deg past |

In `"factors"` the same yaw case gives the rudders a lift coefficient of 2.45. Their section
table ends near 1.24 there.

**What the mode changes in a flight** (factors / coupled):

| POC `mpc` flight | Largest level acceleration, g | Other |
|---|---|---|
| Sea, oil pressure lost | 0.174 / 0.174 | the same flight |
| Turn, rake driven to an end | 0.184 / 0.184 | the same flight |
| Turn, yaw driven to its end | 0.728 / 0.733 | after 30 s: 6.6 / 8.5 m/s, turn 3.4 / 15.4 deg/s |
| Sea, port rake driven to its high end | 0.179 / 0.109 | hull 0.48 m deep / dry |

The last row was flown two times: 0.181 and 0.179, 0.106 and 0.109. So it is not noise of the run.
But it is one sea (seed 1), the flights part slowly from 11 s, and no foil is past stall. The cause is
not measured. It may be chance in the waves. Do not read it as "coupled is safer".

**Reading.** Long stall is steady stall of a rudder that is held at a large angle. Short stall is a
few steps. A delay acts on the time to enter and to leave stall, so it can change little in these flights.

## 3. Approaches

1. **Coupled mode for the POC now, no delay (recommended).** The code exists in both engines. It gives
   the stall limit, which is the large error. It costs 0.2 to 0.5 ms. Left open: a wing that pitches
   fast past stall has too little lift for a moment, and the solve does not converge there
   (residual 0.15 to 0.30 in the wing test; above its band of 0.005 in 218 messages of the yaw flight).
2. **Coupled mode and the delay now.** Also gives the overshoot and a solve that converges better.
   Cost: three to five new states for each strip in two engines, and constants of a NACA 0012 in air.
   Our flights do not show a need for it yet.
3. **The delay after the solve (`dossantos2019`), with `"factors"`.** The published form. No more
   solves. But the lattice and the wake do not see the stall, so the downwash stays that of the
   unstalled foil, and steady stall would have a second, different model beside part B.

## 4. Stage 1: the coupled mode for the POC

- `vessels/poc/poc.py`: `lift="coupled"`, `lift_passes=2` in its solves. MiniPOC and SiFly stay
  on `"factors"` (choice: the POC is the boat with the failure flights; the MiniPOC stays 1.9 deg
  below stall in the hardest landing).
- The stall message keeps its warning. Its text names the steady check: one wing, good up to stall.
- Limits that stay: past stall the steady answer depends on the path (two solutions on the test
  wing); past the end of a section table the lift keeps its end value.
- Trims and the start commands of the POC move a little. The controllers are not changed.

Checks, each with its result in the record, a miss stays a miss:
1. Step time on this computer and, by Denis, on the laptop: POC in 1 m waves below 12.5 ms at 99 %.
2. All failure flights of `safe_state.md` with `mpc`, both modes side by side.
3. The port rake case in five seas (seeds 1 to 5), both modes, to see if 0.18 against 0.11 g is chance.
4. Trim at 15, 25 and 35 kt, both modes.
5. The focused tests, then the whole tier one time. Changed frozen values by a ruling.

## 5. Stage 2: the delay (not now)

Build it when a flight that matters has a foil that goes in and out of stall, or when stage 1
shows a step-to-step jump of the lift in a flight.

The form is fixed by the trial: the equations and the two constant sets of `dynamic_stall.md`. One
pass in place of two changes the lift by 0.002 to 0.015 (rms), so two passes stay the choice.

Constants for our sections: **there is no source.** The corpus has NACA 0012, AMES-01, a flat plate and
NACA 0018. The start is the low-speed NACA 0012 set; the static part comes from our own tables.

The test before use, blind, with no fit: `simonet2024a`, a NACA 0020 rudder of aspect ratio 2 in a
towing tank at Reynolds number 1 million, pitch 25 deg, reduced frequency 0.02 to 0.14. It is in
water and near our rudders in shape. The plots must be read first.

## 6. Rulings

- Recommend stage 1 alone. Cost if wrong: a fast pitch past stall has up to 0.26 too little highest
  lift coefficient (wing test), for a moment.
- The POC only. Cost if wrong: a MiniPOC elevator can give 1.57 where its section gives 1.36, for some
  steps of a hard landing.

Records: `~/claude-scratch/2027-01-01/stall-design/` (`s.py`, `s2.py`, `fly.py`, `fl_*.txt`, `m_*.txt`,
`sv_*.txt`, `flights/`), scratch, not kept for ever.
