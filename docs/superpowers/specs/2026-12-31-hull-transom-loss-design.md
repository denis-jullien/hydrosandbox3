# The loss of lift at the transom in a landing

Date: 2026-12-31. Status: the rule of section 3 is built (Denis, 2026-12-31). The two hull steps
were built, did not keep their limit and are not in HS (section 7). Trial code and results:
`~/claude-scratch/2026-12-31/transom` (`trial-mean.patch`, `trial-entry-crossflow.patch`, `naca.py`, `st.py`).

## 1. The problem

HS multiplies the load of each station by `tanh(2.5 x1 / a)`, `a = 0.34 B C_v` (`garme2005` eq. 21, 22), `x1`
the distance to the transom, `B` the largest beam of the hull. In fast, flat landings the hull goes up to
51 % too deep against the theory of `milwitzky1948` (`hull.md` section 9).

## 2. The cause

I thought that the flow at the transom needs time to build. The sources give another cause: the width.

- `garme2005` found `a` for steady planing with wet chines, `C_v` 2 to 4. His discussion says that with dry
  chines (the water does not reach the full width of the hull) the length is short, and that the beam may be
  the wrong scale. `garme2004` says the same for a landing after a jump.
- `milwitzky1948` eq. 48, 49 (Pabst): the loss at the end of a landing float goes with its wet width.
- `smiley1950` measured the pressures: with dry chines they fall only near the step.
- In a landing at 25 m/s the rule of HS gives `a` = 2.7 beams, while the wet part is much narrower.

## 3. The rule

`a = min(0.34 B C_v, 1.36 b)`, with `b` the width of the water line at the transom.

- `b` is the mean of its values at the start and at the end of the step. With the end only, a bow-down touch
  of the MiniPOC has a step error of -9 %. With the start only, one touch of the POC has -9 %.
- `1.36 = 0.34 x 4`: the length of `garme2005` at the end of his speed range. So the rule adds no new number.
  To use it with the wet width is a choice.
- A dry transom has no loss (`b` = 0).

**What the number hides.** The length from `milwitzky1948` eq. 49 is `0.45 b`. With it the measured landings
are 15 % too shallow and the peak load is 18 % too high. A probable cause: the entry force of HS is 10 to
25 % too high (`hull.md` section 1). So 1.36 also makes up for a part of that error. It is not proof of the
true length.

## 4. Results

New check: 25 landings that `smiley1952` measured (table II; 22.5 deg of deadrise, trim 3 to 30 deg, path 5
to 26 deg). The five drops with no speed at 0.2 deg of trim are left out. One landing has no draught.

| Check | Today | `a = 0.45 b` + chine length | `a` to 0.9 b + chine length | **Proposed** |
|---|---|---|---|---|
| Measured landings, largest draught, median | 1.12 | 0.85 | 0.93 | **0.99** |
| the same, range | 0.85 to 1.46 | 0.81 to 0.92 | 0.84 to 1.02 | **0.85 to 1.12** |
| the same, within 20 % | 16 of 24 | 24 of 24 | 24 of 24 | **24 of 24** |
| Measured landings, peak load, median | 1.01 | 1.18 | 1.09 | **1.01** |
| the same, within 20 % | 22 of 25 | 16 of 25 | 24 of 25 | **24 of 25** |
| Theory (`milwitzky1948`), draught within 20 % | 16 of 27 | 26 of 27 | not run | **26 of 27** |
| Theory, peak load within 20 % | 27 of 27 | 27 of 27 | not run | **27 of 27** |
| Lift against CFD, MiniPOC, C_v below 2 / above | 4.2 / 15.5 % | 4.2 / 11.0 % | 4.2 / 12.2 % | **4.2 / 14.6 %** |
| Lift against CFD, POC, C_v below 2 / above | 17.1 / 18.3 % | 18.6 / 21.1 % | 17.2 / 21.1 % | **17.1 / 18.3 %** |

The theory also covers 30 and 40 deg of deadrise. The CFD rows are median errors. For the two boats:

- **Crash with no foils:** 4 to 7 % less deep (MiniPOC), 1 to 5 % (POC). The largest load changes by 0.2 g at
  most.
- **Touches with speed, peak load:** -6 to +9 % (MiniPOC), 0 to +7 % (POC).
- **Length of the step:** the worst cases stay at -8 % (MiniPOC) and -9 % (POC, was -8 %). The limit is 5 %.
  The bow-down touch of the MiniPOC goes from -2.7 to -5.0 %, one touch of the POC from -5.5 to -6.7 %.
- **MiniPOC held up by its hulls alone:** no change to 4 m/s. At 6 m/s it is 21 mm higher, with -0.7 deg of
  trim in place of 1.0 (rule with the width at the end of the step).

The rule adds no time to a step (0.19 ms for all hulls, before and after).

Not done: flights with the foils and the controller, a sea.

## 5. More trials: can it be better?

**The entry force.** `milwitzky1948` eq. 45 gives the added mass of a wedge as
`(pi / (2 beta) - 1)^2 rho pi/2 z^2`. As a pile-up factor in HS it is nearer to the drop tests of
`tveitnes2001` (table 6-1; at 60 deg his CFD):

| Deadrise | 5 | 10 | 15 | 30 | 45 | 60 deg |
|---|---|---|---|---|---|---|
| HS today | +14 % | +19 % | +20 % | +15 % | +10 % | +25 % |
| `milwitzky1948` | +10 % | +12 % | +9 % | -3 % | -12 % | -4 % |

I expected that the short length of the theory, 0.45 b, would then be right. **It is not:**

| Check | Proposed (section 3) | New entry, 0.45 b | New entry, 1.1 b |
|---|---|---|---|
| Measured landings, largest draught, median | 0.99 | 0.88 | 1.00 |
| the same, within 10 % | 19 of 24 | 11 of 24 | 21 of 24 |
| Measured landings, peak load, median | 1.01 | 1.16 | 1.01 |
| the same, within 10 % | 20 of 25 | 6 of 25 | 21 of 25 |
| Theory, draught within 20 % | 26 of 27 | 25 of 27 | 25 of 27 |
| Lift against CFD, MiniPOC, C_v below 2 / above | 4.2 / 14.6 % | 4.3 / 10.0 % | 4.2 / 13.2 % |
| Lift against CFD, POC, C_v below 2 / above | 17.1 / 18.3 % | 19.6 / 21.1 % | 18.1 / 20.3 % |

So the entry force explains only a part of the length 1.36 b. With 1.1 b (a fit to the landings, no source)
the gain is small and the POC gets worse. **Not proposed.**

**The lift of stations with wet chines** (`tveitnes2001` eq. 7-3 and 7-24, `1.08 cos^2(beta) rho/2 w^2 b`). HS
has no such term. It changes the CFD errors by 0.3 % at most and the landings by 2 % in the median. **Not
proposed.**

**Two hull steps in one step.** This does help. The table gives the error of the peak load, mean of 8 places
of the touch in a step, against a fine step. The limit is 5 %:

| Boat | One hull step | Two hull steps |
|---|---|---|
| MiniPOC, worst of 8 touches | -7.7 % | +4.5 % |
| POC, worst of 12 touches | -8.9 % | -4.6 % |
| Touches at 5 % or more, both boats | 7 of 20 | 0 of 20 |

- One single place of a MiniPOC touch stays at +10 % (+8.6 % with one hull step).
- Cost: about +0.19 ms for each step with a wet hull, 0 in dry flight.
- Two other ways do not help: the end pose from the acceleration of the step before, and a repeated step.
- The trial had hulls only, so the whole body made half steps. In a flight the loads of the foils stay
  constant over the two hull steps. **That form is not tested.**

## 6. What to do

- **A. Build the rule only.** It is a small change in `hull_load`. The new check with the 25 measured
  landings goes into `validate_hull.py`.
- **B. Build the rule and two hull steps (recommended now).** Two commits, the rule first. The second one stays
  only if the touches keep the limit of 5 % with the foils on, at +0.25 ms or less for a wet step.
- **C. Leave it.** Landings stay too deep.

Checks of the build: the table above again, take-off, landing and crash flights of the MiniPOC and the POC
before and after, the time of a step (limit +0.02 ms for the rule), and all tests. Stored values of flights that touch
the water will move.

## 7. Result of the build (2026-12-31)

- **The rule** is in `kernels.hull_load`. The numbers are those of the trial: `hull.md` section 14.
- **`WAVE_VERSION` is 2.** The wave tables have the drag of the strips in them, so they go with the rule. Each
  store needs new wave tables: `hs hull <craft file>`. The other hull tables stay.
- **Two hull steps: not kept.** With the hulls in half steps and the body in whole steps the worst touches stay at
  -7.4 and -8.9 %. The trial of section 5 also had the body in half steps, and that part gave the gain. The
  text of section 5 is thus wrong about the cause. `hull.md` section 14.4 has the cause and the values.
  The code of this part: `two-parts-not-kept.patch` in the folder of the trial.
- **Open:** a body update with its position and its turning-axes term at the middle of the step. It needs its own
  design, because it touches each flight.
