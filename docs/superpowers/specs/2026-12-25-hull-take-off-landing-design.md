# Hull design 4: drag, take-off, landing and crash landing of the MiniPOC and the POC

2026-12-25. Status: approved by Denis with D1 to D6 as proposed. The numbers of
sections 2 and 5 are from scratch scripts (`~/claude-scratch/2026-12-25/hull-drag`).

## 1. Goal

Denis, 2026-12-25: take-off and landing matter, and crash landing also. Today the hulls are good for
a short touch in flight. Four things are missing:

| # | Missing | Effect today |
|---|---|---|
| A | The wave drag of the hulls | Hull drag 40 to 44 % too low (median), so a take-off is too easy and a boat on its hulls slows down too late |
| B | A start from rest for the MiniPOC and the POC | Only the SiFly has it |
| C | A check of a landing with forward speed against measurements | Only vertical wedge entry was checked |
| D | The deck between the hulls | In a hard landing the water goes through it |

Non-goals: water on top of the deck, damage and bending of the structure, ventilation and cavitation
of the foils, the waves that a hull at rest makes by its heave and pitch.

## 2. Part A: the wave drag

**The law.** Drag in steady motion = friction + wave drag. The friction is the ITTC line of today,
with form factor 1: `godo2024` found 0.95 to 1.04 for slender hulls (on a different friction line).
The wave drag is the thin-ship integral of Michell in the form of `tuck1987` section 4. It needs only
the half widths of the wet hull. A hollow in the water behind the transom closes the hull
(`godo2024` eq. 7 to 10).

**Why this source.** `godo2024` made it for slender catamaran hulls, checked it at reduced draught,
and names the take-off of foiling ferries as a use. He neglects the effect of one hull on the other
from Fn 0.6 to 1.0. `tuck1987` states that the theory also holds for a submerged body.

**Test on our hulls**, with no fitted constant. Median error of the drag with its sign, and in
brackets its size:

| CFD cases | Count | Today | Friction + wave | Friction + wave + transom term |
|---|---|---|---|---|
| MiniPOC, all | 52 | -44 % (44) | 0 % (11) | +20 % (26) |
| MiniPOC, Fn below 0.6 | 19 | -52 % (52) | +17 % (20) | +63 % (63) |
| MiniPOC, Fn 0.6 to 1 | 24 | -46 % (46) | +1 % (6) | +21 % (21) |
| MiniPOC, Fn 1 and more | 9 | -35 % (35) | -24 % (24) | -17 % (17) |
| POC, all wet | 41 | -40 % (40) | +4 % (5) | +19 % (20) |

Fn uses the wet length. The two sets have no record of their CFD setup, and the POC geometry is not
exactly ours. So this is strong support, not a proof.

**The transom term is an open point.** `godo2024` eq. 11 and `doctors2007` add the missing static
pressure on a dry transom. Our CFD does not support it. My explanation, with no source: the hollow is
at air pressure and gives no force, so the integral over hull and hollow already has this loss.
Check A2 decides it on data that are not ours.

**No drag two times.** The strip method of today already has a small steady pressure drag, because
the lift acts on a sloped keel. `faltinsen2005` section 4.3.3 shows that a 2.5-D theory gives the
divergent part of the Michell waves, so the two overlap. For the same pose and speed, HS adds

    wave drag - steady pressure drag of the strips

In steady motion the sum is then exactly friction + wave drag. The part of the strips from a change of
immersion stays, so the entry forces do not change. This composition is a choice of HS.

**In the program.** `hs hull` makes one more table for each hull: wave drag against speed, draught
and trim, upright. The flight reads it, so a step gets no slower than one table read. A hull has the
law only if its craft file asks for it: the SiFly board is wide and planes, so it keeps the law of
today. In a sea, draught and trim are those of the line through the local water levels.

**Limits.** Heel is not in the table. The wave drag is that of steady motion: in a short touch the
waves have no time to build, so the drag is probably too high there, and I found no law for it.
Above Fn 1 the drag stays 17 to 24 % low.

## 3. Part B: take-off from rest

The SiFly take-off is the pattern: `Run.rest`, `straight_wake_below_ms`, and the full solve at low
speed. New: a run file `plant_take_off.py` for each boat and its floating position. The propeller
curves must reach zero speed (J = 0). They start at J 0.20 (MiniPOC) and 0.5 (POC), so the thrust below is
an extrapolation, and is stated as such.

**Controller.** FS2 has the strategy `takeoff` only for the SiFly. The checks here use a small script
in HS: full thrust, fixed flaps, then the FS2 `lqi` near flight speed. A real take-off strategy for
the two boats is FS2 work and needs a separate word from Denis.

## 4. Part C: landing

No new law is proposed. The new thing is a check with forward speed, which HS does not have:
`milwitzky1948` gives theory and many tank landings of V hulls (22.5, 30 and 40 deg deadrise, trim 3
to 15 deg, from planing to vertical drop).

## 5. Part D: crash landing

**What the model does today**, hulls alone, no foils, at flight speed (6 and 12.86 m/s). It stays
finite in all 14 cases, to 15 deg bow down and 25 deg of heel, and the boat always comes back up:

| Case | MiniPOC | POC |
|---|---|---|
| Bow down 15 deg | 2.7 g up, 0.16 g back, 0.27 m deep | 1.9 g up, 0.06 g back, 2.09 m deep |
| Bow down 5 deg, heel 25 deg | 6.0 g up, 0.28 g back | 3.4 g up, 0.09 g back |
| Depth at which the hull is fully under | 0.40 m | 2.19 m |

The backward force is small, partly because part A is missing. The POC goes almost fully under, so
its deck hits the water. At a four times smaller step the upward peak is 3 to 30 % higher in the
harder cases, and more in the soft ones, so a peak in g is not a good number at the normal step.

**The deck.** `faltinsen2005` section 8.4.1 gives the slamming of a flat deck: a von Karman method,
the added mass of the wet length `rho pi/2 c^2` for each metre of width, entry and exit. Ge (2002)
compared it with tests: fair agreement. It is the same momentum form as the hull strips, turned to
the length direction. A level impact traps air and is softer: `verhagen1967`, `huerahuarte2011`
(below about 5 deg). HS does not model the air, so the force is then too high.

A deck that is under water also has drag. The horizontal part of the deck force on a sloped deck is in
the law above. I found no source for the drag of the blunt front of a deck or a beam. It is a gap and
stays out until there is a source.

**Input that only Denis has:** the underside of the deck of each boat: its height above the hull base
line, length, width, and any cross beams. No file in the repository has it.

## 6. Checks

| # | Check | Pass |
|---|---|---|
| A1 | Wave drag of the Wigley hull against `faltinsen2005` figure 4.14 | within 3 % |
| A2 | Pressure drag of the NTNU FF1 hull (public geometry) against `godo2024` table D.1, with and without the transom term | the better form is taken; its error is reported |
| A3 | The 54 MiniPOC and 66 POC CFD cases again, from the repository script | median drag error at most 15 % below Fn 1 |
| A4 | Lift and moment of all cases, and dry flights | lift within 1 % of today; dry flights bit-equal |
| B1 | Each boat floats at rest for 10 s | within 5 mm and 0.1 deg |
| B2 | Hull drag against speed at full weight, and the thrust margin | reported |
| B3 | Take-off in calm water and in one sea | described |
| C1 | V hulls against `milwitzky1948`: peak load and largest draught | within 20 % |
| C2 | Normal landing from flight: thrust taken away slowly | described |
| D1 | Deck force against `faltinsen2005` figure 8.50 | same sign and size in entry and exit |
| D2 | Crash: thrust cut, flap at its stop, bow down 15 deg, heel 25 deg, with and without the deck | finite; speed, pitch and depth change less than 10 % at a four times smaller step |
| D3 | Step time | within 5 % of today |

No CFD or measurement of a crash of these boats is known to me. So D2 shows that the model is stable,
not that it is right.

## 7. Decisions for Denis

- D1. Friction + wave drag with no fitted constant. Proposed: yes.
- D2. Leave out the transom term unless check A2 needs it. Proposed: yes.
- D3. Only the MiniPOC and the POC get the wave drag; the SiFly board keeps its law. Proposed: yes.
- D4. Full steady wave drag also in a short touch (section 2, limits). Proposed: yes.
- D5. The take-off checks use a small script in HS; the FS2 strategy comes later. Proposed: yes.
- D6. The deck as a flat plate with the law of section 5. Proposed: yes, when the geometry is known.

## 8. Order of the build

1. Part A, A1 to A4. 2. Part C, C1. 3. Part B, B1 to B3, then C2. 4. Part D, when Denis gives the
deck geometry; without it, D2 runs with hulls only and the missing deck is a stated limit. 5. The
sections in `docs/validation/hull.md`.
