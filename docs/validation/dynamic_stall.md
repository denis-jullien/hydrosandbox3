# The lift of a wing past stall, steady and in pitch (2027-01-01)

Part B of the lift corrections (`lift="coupled"`) against the wing of `piziali1994` (NASA TM-4632):
NACA 0015, trip on the boundary layer, aspect ratio about 10, Reynolds number 2 million, Mach 0.29.
The same report gives the section alone (2-D), so the section table comes from the same tunnel.
No code of the solver changed. The lag models below are trials outside the repository.

Result in one line: steady, part B is good up to stall. In pitch past stall, part B is wrong and
does not converge, and a lag model with constants from the literature removes most of that error.

## Method

- Reference solver, 4 rings on the chord. Steady: 32 strips, angle 2 to 20 deg, up and then down.
  Pitch: 24 strips, 13 +- 4 deg and 15 +- 4 deg about the quarter chord, 0.9 half chords per step,
  2.25 periods; the last period is used. 2-D: a wing of span 60 chords, 10 strips, at the middle.
- Section table: the measured steady 2-D curve, mean of three stations.
- The tunnel walls are not in the report. Their upwash is an estimate from images of the trailing
  vortices: 0.49, 0.44, 0.32 and 0.28 deg for each unit of wing lift coefficient at 25, 47.5, 80 and
  90 % of the span.
- The plots were read by a program at 300 dpi. The report gives about 0.01 on the lift
  coefficient and up to 0.3 deg on the angle. Two plots at 13 +- 4 deg, nu 0.10 (25 and 47.5 %) and
  four of the 2-D plots were not read.
- `nu = w c / (2 V)`. The miss is the rms difference of the lift coefficient, the angle going up
  and going down apart, without 0.5 deg at each end of the motion.

## Steady

| Station | Ours / measured, 2 to 13 deg | Highest lift, measured | Highest lift, ours |
|---|---|---|---|
| 25 % | 0.973 | 1.13 at 14.0 deg | 1.12 at 14.0 deg |
| 47.5 % | 0.957 | 1.15 at 14.2 deg | 1.12 at 15.1 deg |
| 80 % | 0.943 | 1.02 at 18.8 deg | 1.07 at 19.7 deg |
| 90 % | 0.912 | 0.93 | 0.92 at 20 deg |

The solve settles at each angle. Past stall the answer depends on the path: the way up keeps
lift of 1.02 to 1.08 at 25 % (measured 0.71 to 0.90); the way down stays stalled to about 12 deg,
where the measured lift is back. The state has more than one solution there. This is open.

## In pitch

Models. `now`: part B as it is. `set M 0.29` and `set M 0.11`: part B plus a lag model for
each strip, with the constants of `dossantos2021a` (NACA 0012) for these Mach numbers.

| Part of the model | Source | M 0.29 | M 0.11 |
|---|---|---|---|
| Lag on the angle, half chords | `boutet2020` table 3.6 | 1.7 | 1.7 |
| Lag on the separation, its changes with the vortex | `boutet2020` table 2.2; `dossantos2021a` | 3.5 | 3 |
| Stall angle raised by the lagged pitch rate, deg; lag; rate | `dossantos2021a` eq. 9 | 1.5; 1.1; 0.0135 | 3.7; 4; 0.01 |
| Return angle lowered on the way down, deg | `dossantos2021a` eq. 17, no term P | 0.55 + 1.9 r/r0 | 2 + 1.5 r/r0 |
| Time of the vortex over the chord, half chords | `dossantos2021a` | 4.5 | 4.5 |
| Decay of the vortex lift, half chords | `boutet2020` eq. 2.41, 2.42, table 2.3 | 6 | 6 |

The value 6 is a choice: `boutet2020` gives 4 and 8.8. `dossantos2019` joins a stall lag to a vortex
lattice on this same wing: the lag reads the lift of each strip of the lattice, and the stall part is
added after the solve. The trial here puts the stall part in the solve, as part B does. That step,
and the composition of the equations of two papers, have no source. The equations are not the full model of either
paper. The vortex lift goes into the circulation of the strip, which is also a choice.

The form of the model was chosen with the 13 +- 4 deg data in view. The 15 +- 4 deg data were read
after the model was fixed, so they are the test. After that run only the reading was corrected
(the lift axis of one page, and points of the wrong branch), not the model.

Mean miss of the lift coefficient (up / down), and mean error of the highest lift:

| Case | Group | now | set M 0.29 | set M 0.11 |
|---|---|---|---|---|
| 13 +- 4 deg | 2-D | 0.274 / 0.275, -0.12 | 0.056 / 0.077, +0.01 | 0.055 / 0.116, +0.05 |
| 13 +- 4 deg | wing, 25 and 47.5 % | 0.171 / 0.157, -0.14 | 0.036 / 0.104, 0.00 | 0.030 / 0.168, +0.03 |
| 13 +- 4 deg | wing, 80 and 90 % | 0.041 / 0.051, -0.07 | 0.032 / 0.067, -0.03 | 0.032 / 0.090, -0.01 |
| 15 +- 4 deg | 2-D | 0.421 / 0.323, -0.26 | 0.114 / 0.057, -0.09 | 0.069 / 0.071, -0.01 |
| 15 +- 4 deg | wing, 25 and 47.5 % | 0.338 / 0.195, -0.22 | 0.070 / 0.075, -0.02 | 0.057 / 0.062, +0.04 |
| 15 +- 4 deg | wing, 80 and 90 % | 0.069 / 0.069, -0.12 | 0.034 / 0.081, -0.04 | 0.035 / 0.120, -0.02 |

- `now` has no delay: it stalls near the steady stall angle and its highest lift is about 0.2 low.
  Its residual is 0.15 to 0.30 in lift coefficient past stall, so the lift jumps from step to step.
  With half the time step it changes by 0.10 (25 %); the lag model (M 0.29) changes by 0.02.
- The lag model has a residual of 0.007 to 0.042.
- In attached flow the present mode converges (9 +- 4 deg: residual 0.0002).

Misses of the lag model that stay:

- On the way down at nu 0.14 the lift falls too fast inboard: at 16 deg of 13 +- 4 deg, 0.95 against
  1.14 measured.
- At 80 and 90 % of the span the way down is worse than `now` (0.067 to 0.120 against 0.051 to 0.069).
- At nu 0.04 the lift falls about 1 to 2 deg too early in deep stall.
- No single set is best: M 0.29 is better at 13 deg on the way down, M 0.11 at 15 deg inboard.

### The delay that is built (2027-01-02)

The simulator now has the delay in the lift and the drag of each strip, with no setting
(`solver/stall_delay.py`; the equations, the constants and the own choices are in section 8 of
`docs/superpowers/specs/2027-01-01-stall-delay-design.md`). It follows one paper, `dossantos2021a`. The
trial above used the full time `T_a` for the lag of the raised stall angle. Eq. 8 of the paper gives
about a quarter of it.

The same measured data, with the reference engine as it is built (up / down, and the highest lift):

| Case | Group | no delay | built |
|---|---|---|---|
| 13 +- 4 deg | 2-D | 0.274 / 0.275, -0.12 | 0.059 / 0.091, +0.05 |
| 13 +- 4 deg | wing, 25 and 47.5 % | 0.171 / 0.157, -0.14 | 0.032 / 0.096, +0.03 |
| 13 +- 4 deg | wing, 80 and 90 % | 0.041 / 0.051, -0.07 | 0.031 / 0.060, -0.02 |
| 15 +- 4 deg | 2-D | 0.421 / 0.323, -0.26 | 0.087 / 0.052, -0.02 |
| 15 +- 4 deg | wing, 25 and 47.5 % | 0.338 / 0.195, -0.22 | 0.073 / 0.047, +0.04 |
| 15 +- 4 deg | wing, 80 and 90 % | 0.068 / 0.069, -0.12 | 0.037 / 0.075, -0.02 |
| Rudder in the tank, +- 25 deg | measured section, mean of 4 rates | 0.081 / 0.150, -0.20 | 0.059 / 0.084, +0.09 |
| Rudder in the tank, +- 25 deg | section table of our maker, the same | 0.049 / 0.141, -0.12 | 0.049 / 0.101, +0.05 |

- The largest residual of the coupling on the rudder goes from 0.18 to 0.01: no jump from step to step.
- The highest lift of the rudder is 0.08 to 0.10 too high at the slowest pitch and 0.14 to 0.17 at the
  fastest.
- At 80 and 90 % of the span the way down is a little worse than with no delay.
- These data chose between forms of the model (the vortex lift and the term `P` are left out), so they are
  no longer a blind test. No constant was changed to fit them.

Our boats with the delay, against the same flights without it (2027-01-02, section tables kept, `mpc` for the
POC failure flights):

| Flights | Change |
|---|---|
| Trims, 3 speeds for each of the 3 boats | 1e-4 deg at most |
| 45 POC failure flights | largest load 0.0065 g at most; none lost in both |
| The same, motion | three differ clearly: `turn_yaw_stbd-valve_high-safe` by 2.4 deg of roll (0.344 -> 0.337 g), `sea_pump-off` by 0.52 m of height and 3.8 deg of pitch (0.140 -> 0.141 g), `sea_flap_port-valve_low-safe` by 0.22 m and 1.9 deg of pitch (0.168 -> 0.166 g). The others: 0.10 m, 1.1 deg at most |
| MiniPOC turns of 12, 15, 18, 20 and 22 deg/s | roll, pitch and height the same to 1 deg and 0.01 m |
| Take-off, landing and crash of the 3 boats | largest upward load 0.02 g at most |

## Not shown

- Water, our sections, a flap, a free surface, ventilation or cavitation with this model.
- A foil in waves with no pitch (plunge) past stall: the stall angle is not raised then. `halfman1951` and
  `leishman2006` do not agree on this case.
- Drag and pitching moment in dynamic stall. The constants are for NACA 0012 in air.
- How often a foil of our boats goes past stall, and the cost on the GPU: measured in
  `docs/superpowers/specs/2027-01-01-stall-delay-design.md`, section 2.

Records (scratch, not kept for ever): `~/claude-scratch/2027-01-01/piziali/` (`dyn.py`, `wing.py`,
`walls.py`, `readdyn*.py`, `score*.txt`, `sum.py`).

## Blind test on a rudder in a towing tank, and the section tables (2027-01-02)

Result in three lines:
- The largest stall error of our boats is in the section tables, not the missing delay. The highest lift of
  a table is 24 % too high and 4 deg too late (mean of 39 measured NACA sections).
- With a measured section curve, the delay removes about a third of the error while the angle falls.
- The two steady answers past stall come from the fall of the section curve. They are not a solver fault.

### The test

`simonet2024a`: NACA 0020 rudder, chord 0.5 m, span 1 m below a hull, pitch 25 deg sin(wt) about the
quarter chord, Reynolds number 1 million (and 0.5 million), `k = w c / (2 V)`. The curves are the vector paths of the
PDF (no reading error). Reference solver, 4 rings, 24 strips, 0.9 half chords per step. The hull is a
mirror (wing of aspect ratio 4): at 8 deg, steady, our lift is 0.42 and the measured lift is 0.44. Nothing
was fitted. The two delay sets are those of the sections above, not changed.

Section curves: `ours` = the table that our maker gives for the NACA 0020 (tripped). `measured` = de Paula
(2016), 2-D tunnel, Reynolds number 290 000, as plotted in `simonet2024a`. That Reynolds number is lower than
the one of the test.

Steady: the rudder has its highest lift of 0.84 at 17 deg, then 0.74 to 0.76 at 20 to 25 deg. `ours` rises up to 1.06 at 25 deg.
`measured` gives 0.93 at 20 deg and 0.82 at 25 deg.

Mean of the rms miss of the lift coefficient at `k` 0.025, 0.05, 0.08, 0.14, Reynolds number 1 million:

| Section curve | Delay | Angle size grows | Angle size falls | Largest residual |
|---|---|---|---|---|
| ours | none | 0.030 | 0.162 | 0.04 |
| ours | set M 0.29 | 0.047 | 0.147 | 0.003 |
| ours | set M 0.11 | 0.054 | 0.142 | 0.004 |
| measured | none | 0.063 | 0.143 | 0.43 |
| measured | set M 0.29 | 0.059 | 0.099 | 0.08 |
| measured | set M 0.11 | 0.066 | 0.084 | 0.09 |

Highest lift at `k` 0.025, 0.05, 0.08, 0.14: measured 0.99, 1.17, 1.18, 1.08. With the measured section and
no delay 0.96, 0.97, 0.99, 1.06; set M 0.29 1.07, 1.15, 1.19, 1.23.

- With our table the delay makes no clear gain: the table hides the stall.
- With the measured section the delay corrects the highest lift at `k` 0.05 and 0.08 and makes it too high
  at 0.025 (+0.08) and 0.14 (+0.15).
- No set is best in all cases.

### The two steady answers

One wing, one section curve that falls at a constant rate past 17.5 deg (lift coefficient at 18 deg, angle up / down):

| Fall, per deg | 0 | 0.02 | 0.04 | 0.08 | 0.16 |
|---|---|---|---|---|---|
| Up / down | 0.90 / 0.90 | 0.90 / 0.90 | 0.90 / 0.90 | 0.90 / 0.75 | 0.90 / 0.56 |
| At 22 deg | 0.95 / 0.95 | 0.93 / 0.90 | 0.91 / 0.79 | 0.85 / 0.85 | 0.69 / 0.69 |

Each answer is converged (residual below 0.001; one case 0.016). With 12, 24 and 40 strips the gap is the same (0.90 to
0.91 up, 0.70 to 0.80 down). The same rudder at Reynolds number 250 000 shows the effect in the tank:
0.85 up and 0.49 down at 15 deg. So no correction is proposed.

### The section tables against measured sections

Table maker (NeuralFoil, our settings), highest lift and its angle:

| Measured | Sections | Highest lift, ours / measured | Angle, ours minus measured |
|---|---|---|---|
| `roskam2004` table 8.1, smooth, Re 9 million | 39 | 1.24 (0.73 to 1.68) | +4.2 deg |
| `piziali1994`, NACA 0015, tripped, Re 2 million | 1 | 1.59 / 1.16 | 18.5 against 12.8 deg |

Thin sections are the worst (NACA 0006: 1.68). The table has 51 sections; 12 have no shape in the
tool and were not compared. Past stall our tables stay almost flat; the measured curves fall.
Our own sections have no measured stall. The effect on a flight is not measured.

Records (scratch): `~/claude-scratch/2027-01-02/simonet/` (`code/`, `curves.npz`, `out/`).

## The corrected highest lift (2027-01-02)

Part B now reads each table of our maker with its highest lift brought to `roskam2004` eq. 8.3
(`hydrosandbox.definition.section_stall`; design
`docs/superpowers/specs/2027-01-02-section-stall-correction-design.md`). The parts above this line
were made before the correction.

| Measured | Sections | Highest lift / measured, before | After | Angle minus measured, before | After |
|---|---|---|---|---|---|
| `roskam2004` table 8.1, smooth, Re 9 million | 39 | 1.25 +- 0.15 | 1.00 +- 0.06 (0.80 to 1.12) | +4.2 deg | +0.4 deg |
| `piziali1994`, NACA 0015, tripped, Re 2 million | 1 | 1.60 / 1.16 | 1.30 / 1.16 | +5.7 deg | +2.2 deg |
| NACA 0020, Re 0.29 million | 1 | 1.26 / 1.05 | 1.15 / 1.05 | +3.0 deg | +1.5 deg |
| NACA 4412, Re 0.55 and 0.8 million | 2 | 1.52 / 1.40, 1.59 / 1.38 | no change | -0.5, +0.5 deg | no change |
| `kermeen1956a`, NACA 66-012 in water, Re 0.9 and 1.2 million | 2 | 1.08 / 0.75, 1.17 / 0.75 | no change | +1.0, +2.5 deg | no change |

The 39 sections can be part of the data behind the charts, so they are not an independent test. The
other rows are independent. Below Re 3 million the highest lift stays 9 to 18 % too high (18 % on
the NACA 0015 with free transition), and 44 to 57 % on the 66-012. The lift at 4 deg goes down
0.5 %, at 8 deg 1.9 %.

**The gain from a flap.** Slope of the highest lift between flap -10 and +10 deg, Clark Y with plain
flaps, against `silverstein1940` Fig. 27 (Re of that test not given there; 3 million used here):

| Flap chord | 10 % | 20 % | 30 % |
|---|---|---|---|
| Measured, per deg | 0.009 | 0.013 | 0.018 to 0.022 |
| Table | 0.0156 | 0.0190 | 0.0219 |
| Corrected table | 0.0141 | 0.0171 | 0.0198 |

The rule `roskam2004` eq. 8.18 gives a larger gain: +0.40 at flap +10 deg on the POC main section,
against +0.11 in the corrected table and +0.14 in the table before. The two sources do not agree. The
flap chords of our boats (36 and 40 %) are past the end of the chart of eq. 8.18 (30 %).

**The rudder of `simonet2024a`** at Re 1 million, load rising, k 0.025: rms 0.043 before, 0.037 after;
highest lift 1.06 before, 1.02 after, 0.99 measured. At k 0.05 and 0.08 the rms goes up by 0.005 and 0.003:
there the real stall is late, and the model has no delay.

**Our 2-D CFD** (`kOmegaSST`, turbulent from the nose) gives a highest lift of 1.44 at 16 deg on the
NACA 0015 at Re 1.95 million, against 1.16 at 12.8 deg measured. So it is not a reference for stall.

**Dated note, 2027-01-02, second rule.** Below 9 million the table now keeps the scale that it has at 9
million (`docs/validation/highest_lift.md`, made by a script). So the numbers of this part below 9
million are those of the first rule. On 27 tests of other laboratories the mean error of the highest
lift goes from 13 % too high to 1 % too low. The stall angle is no better: 2.4 deg early in the mean.

Flights with this second rule against the first rule, same controllers:

- POC, 45 failure flights with `mpc`: the largest acceleration changes by 0.005 g or less. The height
  at the same time differs by up to 0.14 m in waves, and by up to 0.37 m in one turn (starboard yaw valve
  open): there a foil comes out of the water with both rules, and the two motions are not in step.
- POC, MiniPOC and SiFly, take-off, landing and loss of thrust: nearly the same. Trims: 0.04 deg or less.
- MiniPOC, `scripts/ventilation_flights.py fly --vessel minipoc --tip --no-air --turn RATE` (the turn
  command ends at 13 s). Largest values after 13 s:

| Turn command, deg/s | First rule: roll, deg / turn rate, deg/s | Second rule |
|---|---|---|
| 12 | 3 / 15 | 4 / 12 |
| 15 | 5 / 15 | 5 / 12 |
| 18 | 7 / 12 | 12 / 58 |
| 19 | 7 / 13 | 22 / 131 |
| 20 | 9 / 11 | 28 / 140 |
| 21 | 9 / 10 | 28 / 142 |
| 22 | 10 / 49 | 28 / 140 |

  So with the second rule the MiniPOC loses control from 18 deg/s. With the first rule only the flight at
  22 deg/s has a small disturbance. In each of these flights the port elevator and the port half of the
  front foil have air before 9 s, and the slip is more than 10 deg. The foils with the second rule then
  carry less lift, and the port side goes down. No measurement on the MiniPOC shows which limit is right.

**Dated note, 2027-01-02, third rule.** Half of the scale is now in the angle and half bends the curve over
(design `docs/superpowers/specs/2027-01-02-highest-lift-low-re-design.md`, section 10), and each side of a
section has its true highest lift of the tool. The highest lift of the upper side is that of the second
rule. The stall angle on tests of other laboratories is 1.0 deg early in the mean (2.4 deg before).

Flights with the third rule, same controllers:

- POC, 45 failure flights with `mpc`, against the second rule: in 44 flights the largest acceleration
  changes by 0.007 g or less. In the turn with the starboard yaw valve open it goes from 0.306 to 0.344 g and the
  largest roll from 15.3 to 17.2 deg. In that flight a foil comes out of the water from 11.5 s with each rule, and
  the boat then moves up and down without an end; with the third rule the hull also touches by 0.03 m.
- Take-off, landing and loss of thrust, against the second rule: the POC takes off at 14.46 s (14.66 before),
  the largest landing acceleration changes by 0.02 g or less, and the SiFly and the MiniPOC are nearly the same.
- Trims, against the second rule: POC flap +0.33 deg at 15 kt and +0.07 deg at 35 kt; MiniPOC flap +0.25 deg at
  4.5 m/s and +0.06 deg at 8 m/s; SiFly elevator -0.29 deg at 4 m/s and -0.02 deg at 8 m/s.
- MiniPOC turns, as in the table above, largest roll / turn rate after 13 s: 12 deg/s: 5 / 14; 15: 5 / 15; 18: 7 / 12;
  19: 8 / 13; 20: 9 / 10; 21: 10 / 53; 22: 11 / 40. So there is no loss of control up to 22 deg/s. A disturbance
  starts at 21 deg/s; with the first rule it starts at 22 deg/s.

## Lift and drag past stall (2027-01-02)

Part B now reads the drag at the incidence of the strip, and the two curves go to 160 deg
(`section_stall.past_stall`; design `docs/superpowers/specs/2027-01-02-past-stall-tables-design.md`).
The corrected table gives the highest lift and the stall angle. "Before" is the corrected table with
the drag read at the lift.

**NACA 4412 in water, Re 0.8 million** (`kermeen1956` Fig. 12 and 13, read by eye, +-0.01 in lift and
+-0.002 in drag; the angle of a drag point comes from its lift). A blind test: the rule was fixed and its
curves at Re 1.3 million were written before the plots were opened. The values at 0.8 million were made after,
with the same code.

| Angle | Lift: measured / before / now | Drag: measured / before / now |
|---|---|---|
| 12 deg | 1.31 / 1.52 / 1.52 | 0.051 / 0.025 / 0.025 |
| 14 deg | 1.37 / 1.58 / 1.58 | 0.075 / 0.037 / 0.037 |
| 16 deg | 1.37 / 1.59 / 1.52 | 0.108 / 0.043 / 0.093 |
| 17 deg | 1.35 / 1.57 / 1.38 | 0.129 / 0.035 / 0.173 |
| 18 deg | 1.30 / 1.55 / 1.24 | no value / 0.029 / 0.254 |
| 20 deg | 1.21 / 1.50 / 0.97 | no value / 0.023 / 0.416 |
| rms error, lift 14 to 20 deg, drag 10 to 17 deg | 0.25 before, 0.17 now | 0.051 before, 0.033 now |

**NACA 0015 in air, tripped, Re 2 million** (`piziali1994` Fig. 17; not blind): rms error from 14 to
20 deg in lift 0.44 before and 0.24 now, in drag 0.137 before and 0.052 now.

So the rule is nearer to the two tests than the read before, and it is not good past stall. On the NACA 4412
the real stall is softer: the lift falls too fast (20 % low at 20 deg) and the drag grows too fast
(34 % high at 17 deg). Before stall the drag of our tables is about half of the measured one from 12 to 15 deg.
The line from stall to 20 deg was not changed after this test. "Now" in the two tests above is that first form of the rule.

### The second form of the rule

The line ends at 1.4 times the stall incidence, the separated flow is read by the incidence of the chord, and the
flap has its own terms (design, section 7). The plots and tables are `ostowari1985` (NACA 44XX), `critzos1955`
(NACA 0012) and the S809 flap report of NREL (1996).

**Blind sections** (NACA 4409, 4415 at two Reynolds numbers, 0012; the values were written before the plots were opened).
Rms error, first form -> second form:

| | Lift | Drag |
|---|---|---|
| to 31 deg | 0.256 -> 0.274 | 0.210 -> 0.116 |
| past 31 deg | 0.122 -> 0.047 | 0.125 -> 0.061 |

**S809 with a flap of 36 % chord, -20 to +5 deg, Re 1 million** (not blind: the flap term is from the sealed flap). Rms error,
first form -> second form:

| | Sealed: lift | Sealed: drag | With gap: lift | With gap: drag |
|---|---|---|---|---|
| 12 to 18 deg | 0.223 -> 0.240 | 0.024 -> 0.028 | 0.285 -> 0.304 | 0.037 -> 0.047 |
| 20 to 30 deg | 0.291 -> 0.268 | 0.068 -> 0.048 | 0.330 -> 0.301 | 0.086 -> 0.055 |
| 35 to 120 deg, flap 0 | 0.127 -> 0.106 | 0.099 -> 0.127 | 0.165 -> 0.139 | 0.179 -> 0.195 |

Misses: near stall the lift is not better, and is a little worse. The cause is the highest lift of the table, not the line: on
the S809 eq. 8.3 gives 1.29 at 16.5 deg and the test 1.04 at 15 deg, so the stall correction does nothing there. The drag past 35 deg is
a little worse on this section.

**The boats** (`main` -> second form, `mpc`, `lift="coupled"`):

- 45 failure flights of the POC (straight, turn, sea): none ends early. The highest level acceleration is 0.309 -> 0.310 g, the largest change in
  one flight 0.004 g. The height differs by up to 0.38 m in two flights and by less than 0.1 m in the other 43.
- POC, both engines off: first hull touch 6.21 s at 7.77 m/s -> 5.28 s at 7.75 m/s. Crash landing: first touch 12.14 -> 11.73 m/s.
- MiniPOC and SiFly: first touch the same to 0.01 s and 0.01 m/s.
- Straight trims: propeller speed of the POC +0.4 % at 15 kt, +0.2 % at 25 kt, less than 0.1 % at 35 kt; MiniPOC +0.1 %; SiFly the same.
