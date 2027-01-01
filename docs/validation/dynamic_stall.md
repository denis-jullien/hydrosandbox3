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

## Not shown

- Water, our sections, a flap, a free surface, ventilation or cavitation with this model.
- Drag and pitching moment in dynamic stall. The constants are for NACA 0012 in air.
- How often a foil of our boats goes past stall, and the cost on the GPU: measured in
  `docs/superpowers/specs/2027-01-01-stall-delay-design.md`, section 2.

Records (scratch, not kept for ever): `~/claude-scratch/2027-01-01/piziali/` (`dyn.py`, `wing.py`,
`walls.py`, `readdyn*.py`, `score*.txt`, `sum.py`).
