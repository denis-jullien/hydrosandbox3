# Stall in the lift of our boats: steady first, delay later (design, 2027-01-01)

Status: approved by Denis on 2027-01-01 with one change: all craft, not the POC only ("so we don't miss
cases"). On 2027-01-02 Denis also let the default change: `Solve.lift` is now `"coupled"`. His rule: the
default physics is the most general case that works, so that nobody has to choose the physics. Stage 1 is
built; section 7 has the results. Stage 2 (the delay) is not built.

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

## 4. Stage 1: the coupled mode for all craft

- `hs.Solve`: the default of `lift` is `"coupled"`, with `lift_passes=2`. The craft files of the POC, the
  MiniPOC, the SiFly and the kitefoil name no lift mode and get it.
- A saved solve with no lift field still reads as `"factors"` (`_ABSENT` of `project/document.py`). The
  format stays 1. A solve with `"coupled"` writes the field.
- The frozen baseline and the older records name `lift="factors"`: their values are of that mode.
- The stall message keeps its warning. Its text names the steady check: one wing, good up to stall.
- Limits that stay: past stall the steady answer depends on the path (two solutions on the test
  wing); past the end of a section table the lift keeps its end value.
- Trims and the start commands move a little. The controllers are not changed.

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
- All craft and the default (Denis). Cost if wrong: 7 to 20 % more step time (section 7).
- The baseline stays on `"factors"`. Cost if wrong: the frozen values do not guard the mode that flies.
  `tests/solver/reference/test_lift_b.py` and `tests/solver/device/test_lift_b.py` guard it.

Records: `~/claude-scratch/2027-01-01/stall-design/` (`s.py`, `s2.py`, `fly.py`, `fl_*.txt`, `m_*.txt`,
`sv_*.txt`, `flights/`), scratch, not kept for ever.

## 7. Results of stage 1 (2027-01-02)

Each case was flown in `"factors"` and in `"coupled"` with the same code, tables and controller.

**Step time** (median, ms, factors / coupled). POC and MiniPOC: section 2. SiFly: calm 1.05 / 1.13, waves
1.39 / 1.64, crash landing 1.15 / 1.24. Not measured: the kitefoil, and each boat on the laptop.

**Trims.** POC at 25 and 35 kt: the flap moves 0.01 to 0.03 deg. At 15 kt: 20.8 to 23.5 deg, in both modes past
the 15 deg limit of the flap, so this is not a real flight. MiniPOC 4.5 to 8 m/s: at most 0.08 deg. SiFly 4 to
8 m/s: at most 0.17 deg.

**Kitefoil**, 4 m/s, fixed pitch, body Z force in N (factors / coupled): 8 deg -450.6 / -447.6; 12 deg
-628.7 / -596.2; 16 deg -811.1 / -615.6. The front wing is past stall at 14 and 16 deg.

**Landing surveys**, 8 hard landings in calm water and in two waves, coupled: POC and MiniPOC 0 steps past
stall. SiFly 2 steps (main foil, 2 strips, pitch +5 deg, sink 2.5 m/s).

**45 failure flights of the POC with `mpc`** (`safe_state.md`: straight, turn and sea):
- Largest acceleration: the same to 0.01 g in each case. Two cases change level, both from 2 to 1 (at the edge).
- One case changes its touch: sea, `yaw_port-valve_high-safe`. Hull touch at 23.3 s / no touch.
- After the power loss in the sea, `"factors"` gives an elevator a lift coefficient of up to 3.5 (size),
  where its table ends at 1.23. `"coupled"` keeps the end value of the table.

**Port rake driven to its high end, five seas**, largest acceleration to the earth, g:

| Seed | factors | coupled |
|---|---|---|
| 1 | 0.18 | 0.11 |
| 2 | 0.17 | 0.17 (ends on the hulls, 10.9 m/s; factors flies) |
| 3 | 0.08 | 0.07 |
| 4 | 0.11 | 0.13 |
| 5 | 0.08 | 0.10 |

No foil is past stall. So the 0.18 against 0.11 g of section 2 is no steady effect of the mode: two are
lower, two are higher, one is equal.

**Take-off and landing** (factors / coupled):

| Value | factors | coupled |
|---|---|---|
| POC, calm: last wet step, s | 16.25 | 16.26 |
| POC, landing: speed at the first touch, m/s | 6.75 | 7.56 |
| POC, loss of thrust: speed at the first touch, m/s | 6.77 | 7.59 |
| POC, crash landing: largest upward acceleration, g | 0.60 | 0.61 |
| MiniPOC, calm: last wet step, s | 5.79 | 5.51 |
| MiniPOC, sea: last wet step, s | 7.67 | 16.91 |
| MiniPOC, landing: largest upward acceleration, g | 0.01 | 0.16 |
| MiniPOC, crash landing: the same, g | 0.64 | 0.69 |
| SiFly, calm: handover, s | 2.46 | 2.46 |
| SiFly, loss of thrust in a sea: largest lift of the board, N | 436 | 454 |

Each boat takes off and lands in both modes. The POC touches 0.8 m/s faster in the coupled mode. The
likely reason is the stall at low speed; it is not measured. All three boats have foils past stall at the
start from rest or in the landing: there the lift is not validated and has no delay (stage 2).

Not checked: the laptop, and the controllers with a new tuning (no control work).
