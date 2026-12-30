# Hull design 5: the waves that a hull makes when it heaves and pitches

2026-12-30. Status: proposed. No code is changed. The numbers of HS in sections 1, 3 and 4 are from
throwaway scripts in `~/claude-scratch/2026-12-30/hull-radiation` (`rad.py`, `ours.py`, `rest.py`).

## 1. What is missing, and how much it matters

A hull that moves up and down sends out waves. They take energy away (damping), and they change the
added mass. HS uses the added mass of an infinitely fast motion, which makes no waves. So a hull at rest
has no damping in heave and pitch, except friction. With speed it has only the hull-lift damping
`U a33(transom)` (`faltinsen2005` eq. 7.73).

**Tests of a catamaran** (Ohkusu and Faltinsen, in `navalhydro1990`, figures 10 to 13: forced heave
and pitch, model of 1 m, beam / draught 2, `omega^2 L / g` 5 to 15). I read the figures by eye.
Heave damping is divided by `rho L B^2 sqrt(g / L)`, heave added mass by `rho L B^2`:

| Fn | Quantity | Measured | HS today (no waves) | Paper, theory with waves | Our trial, same theory |
|---|---|---|---|---|---|
| 0.50 | Heave damping | 1.35 to 2.2 | 0.56 | 1.9 to 1.2 | 2.1 to 1.3 |
| 0.89 | Heave damping | 1.4 to 1.85 | 0.99 | 1.9 to 1.5 | 2.3 to 1.9 |
| 0.50 | Heave added mass | 0.40 to 0.48 | 0.79 | 0.36 to 0.44 | 0.35 to 0.45 |
| 0.89 | Heave added mass | 0.59 to 0.68 | 0.79 | 0.46 to 0.52 | 0.49 to 0.54 |

- "HS today" is the principle of the present law, not a run of `hull_load`: it has no pile-up factor and
  no transom factor.
- At Fn 0.5 the present law has about a third of the damping. At Fn 0.89 it is about a third too low, and
  our trial is about a third too high. The hull of the trial is my reading of a small body plan.
- The pitch damping of today is already near the tests (0.14 against 0.13 to 0.21 at Fn 0.5).

**On our boats** (hulls alone, upright, at the natural frequency; damping as a part of critical):

| Boat | Speed, m/s | Heave: today | Heave: with waves | Pitch: today | Pitch: with waves |
|---|---|---|---|---|---|
| MiniPOC, floating | 0 | 0 % | 8 % | 0 % | 14 % |
| MiniPOC, floating | 2 | 4 % | 17 % | 12 % | 21 % |
| MiniPOC, half the draught | 4 | 8 % | 23 % | 23 % | 36 % |
| POC, floating | 0 | 0 % | 6 % | 0 % | 9 % |
| POC, floating | 4 | 3 % | 11 % | 9 % | 15 % |
| POC, half the draught | 8 | 5 % | 22 % | 16 % | 32 % |

**But the foils damp more than the hulls.** With a simple estimate of the foil damping
(`faltinsen2005` eq. 7.78, lift slope `2 pi AR / (AR + 2)`), the waves add this to the total of today:

| Boat | Speed, m/s | Heave, floating | Heave, half draught | Pitch, floating | Pitch, half draught |
|---|---|---|---|---|---|
| MiniPOC | 2 | +24 % | +32 % | +23 % | +34 % |
| MiniPOC | 4 | +12 % | +14 % | +4 % | +11 % |
| MiniPOC | 6 | +7 % | +8 % | +1 % | +5 % |
| POC | 4 | +25 % | +45 % | +15 % | +53 % |
| POC | 8 | +18 % | +25 % | +7 % | +23 % |
| POC | 12 | +11 % | +16 % | +1 % | +12 % |

So the effect is large at rest, clear on the POC up to take-off, and small for the MiniPOC from 4 m/s up.
In flight with dry hulls it is zero.

## 2. Goals and limits of the work

- G1. A floating boat comes to rest after a push, and moves in a sea with a realistic damping.
- G2. The same law from rest to flight speed, with a wet length that changes: take-off, landing, crash.
- G3. No new setting for one boat. Dry flights stay bit-equal.
- G4. Real time: at most 0.3 ms for each step.

Not in this work: waves from sway, roll and yaw, nonlinear waves and spray, the SiFly board (it is wide
and planes), the picture in the desk.

## 3. Approaches

**A. Memory of the floating boat (Cummins).** `lewandowski2004` eq. 5.51 to 5.55, `perez2008` for the
states. FS2 does this. Coefficients come from a 3-D panel code at one floating position, at zero speed.
FS2 fades it out between `C_v` 0.5 and 1.5 (its own choice). For: 3-D, and good at rest. Against: the
tests above are at `C_v` 1.7 and 3.0, where that memory is off but the wave damping is large. One
floating position does not fit a hull that comes out of the water. It adds a tool (Capytaine).

**B. Slices of water that keep their waves. Recommended.** HS already has slices: a plane of water
stands still and the hull goes through it. Today a slice forgets the waves. In B each slice keeps them,
with gravity. It is the 2.5-D theory of Ohkusu and Faltinsen; `faltinsen2005` section 7.2.12 cites it as
the most suitable practical method for fast ships (Bertram and Iwashita, 1996). At rest the slices do not
move along the hull, and B becomes the usual strip theory (`faltinsen2005` section 7.2.3). No fade is
necessary. The trial shows that few states are enough (section 4).

**C. The full nonlinear 2D+t solution** (`sun2012`). It has the jet and the separation too. It solves a
moving water surface for each slice: not possible in real time here. It is a good reference.

## 4. The law of B

In one slice the flow potential is `phi_b + phi_w` (Ohkusu and Faltinsen eq. 23):

- `phi_b`: sources on the hull section with opposite images above the water. This is the added mass that
  HS has today.
- `phi_w`: free waves, `sum a_k cos(k y) exp(-k z)`. The surface condition `phi_tt = g phi_z` (their
  eq. 20, with `U d/dx` as the time in the slice) gives each wave its own equation:

      a_k'' + g k a_k = g c_k,     c_k = -(dk / pi) sum over the sources of q exp(-k z) cos(k y)

- The flow through the hull is zero: `V n_z = d(phi_b + phi_w) / dn`. It is linear, so for one section:

      momentum of the slice   p = A V - h . a        A: the added mass of today
      sources of the waves    c = h' V + S a         h, h', S: from tables of station and immersion

- The force is the change of the momentum of the slices, as today. The wave part goes in the same place
  as `A V` in the step.

**The number of states.** Trial on the catamaran of section 1, against about 6400 waves: 24 waves for each
slice give all coefficients within 2 %, 48 within 0.5 %. At rest, waves that never leave come back after
some seconds. 48 waves with a small decay for each wave stay within 5 % of the damping (320 waves, no
decay) for the POC and the MiniPOC. The decay is a numerical choice, no physics.

**Cost.** A rough program for 60 slices, 24 waves and two hulls takes 0.04 ms for each step on this
computer, on one core and with no GPU. With 48 waves I expect about 0.16 ms. The laptop is not measured.

**Two hulls.** Both hulls of a boat act on the same waves. Then the waves between the hulls are in the
model. At rest this halves the heave damping (MiniPOC 306 to 140 N s/m). `faltinsen2005` section 7.2.5
says that 2-D theory makes this effect too strong, because real waves also leave at the ends. At Fn 0.5
and more there is almost no effect between the hulls (Ohkusu and Faltinsen).

**The steady waves.** A slice also sees the slope of the keel times the speed. So steady lift and trim
moment change, and the slices make a part of the steady wave drag. The rule of today stays: HS adds
`wave drag - backward force of the strips in steady motion`. The second table must be calculated again
with the waves in it. Then the steady drag does not change.

## 5. Gaps: no source found

- **Speed between rest and Fn 0.4.** The theory of B leaves out the transverse waves and is for Fn above
  0.4 to 0.5 (`faltinsen2005` section 7.2.12). At rest it is strip theory. I found no test of this
  method between them. The boats are there for about the first 2 m/s (MiniPOC) and 5 m/s (POC).
- **A hull that leaves the water.** Slamming at exit is zero in HS. I found no rule for the wave part at
  exit. Proposed: it changes the force in both directions, as the theory gives it for small motions.
- **Pile-up.** HS reads the added mass at a larger immersion (`garme2005` eq. 13). Proposed: the wave
  tables are read at the same immersion. This is a choice.
- **A sea.** The slice uses the speed of the hull against the moving water, as today. The waves that the
  hull reflects are then only approximate.
- **The transom.** The theory does not know that the pressure at a dry transom is that of the air. HS
  keeps its factor of `garme2005`. He made it for a load without waves.

## 6. Checks

| # | Check | Pass |
|---|---|---|
| R1 | Half circle at rest against the tests of `vugts1968` | added mass and damping within 10 % |
| R2 | The catamaran of section 1, digitised with a calibration and a data file | median error within 25 %, and less than today at each speed |
| R3 | Keuning's hull (2 m, Fn 1.14; `sun2012` figures 10, 11): force of each segment | reported, no band |
| R4 | A push of a floating boat, and forced oscillation | the motion dies out; the waves never give energy |
| R5 | The 54 MiniPOC and 66 POC CFD cases (steady) | median lift error at most 1 point worse; drag within 1 % of today |
| R6 | Landings of `milwitzky1948` | peak load stays within 20 %; the draught error (up to 51 % today) is reported |
| R7 | Take-off, landing and crash of both boats, calm and in a sea, before and after | finite; described |
| R8 | Dry flights; step time | bit-equal; at most +0.3 ms with wet hulls |

If R5 fails, the slices get only the change of the velocity from the steady motion. This keeps the steady
loads of today. That form is a choice with no source, so I would ask first.

## 7. Decisions for Denis

- D1. Approach B, for the MiniPOC and the POC. Proposed: yes.
- D2. Heave and pitch only. Proposed: yes. Roll at rest keeps too little damping.
- D3. Both hulls act on the same waves. Proposed: yes. At rest the damping is then probably too low, not
  too high.
- D4. The limits of section 6. Proposed: yes.

## 8. Order of the build

1. Section tables with waves, R1. 2. The slices on a hull alone, R2 to R4. 3. In the step with the drag
table, R5, R6 and R8. 4. Flights, R7, and the record in `docs/validation/hull.md`.

## Note of 2026-12-30, after the build

- R5 failed with the full form (MiniPOC lift 5.6 to 7.8 %). Denis chose the form of section 6: only the
  motion of the hull makes waves.
- The tables are read at the immersion with **no** pile-up, not as proposed in section 5: with it the
  damping of the half circle is up to 65 % too low.
- New, with no source: the waves keep the last section with a water line when the deck goes under water.
- R1 added mass and the pitch part of R2 at Fn 0.89 did not pass. R3 was not done.
- The record: `docs/validation/hull.md`, section 13.
