# Correct the highest lift of the section tables (design, 2027-01-02)

Status: approved by Denis on 2027-01-02. Built on the branch `stall-delay`; the results of the checks are in section 9.

## 1. Intent

The section tables (NeuralFoil, trained on XFOIL) stall too high and too late
(`docs/validation/dynamic_stall.md`). Since 2027-01-02 each boat follows its tables past stall, so
this error is now the largest known error in a stall. The stall delay comes after this step.

Goals:
- The highest lift and its angle agree better with tests, for each section, with no setting.
- The lift below stall stays as it is, as near as possible.
- A table that a user gives from a test is not changed.

Not goals: the stall delay, air, a change of drag or moment, control work.

## 2. The method

**Highest lift.** `roskam2004`, Part VI, section 8.1.1.5, eq. 8.3 (charts of the USAF DATCOM):
a base value from the nose shape `dy` and the place of the largest thickness (Fig. 8.4), plus
steps for camber (8.5), thickness place (8.6) and Reynolds number (8.7). `dy` is the thickness
ordinate at 6 % chord less the ordinate at 0.15 % chord, in % of the chord. Our `dy` agrees with
his Table 8.2 to 0.02 to 0.13 on five sections (NACA 0009, 1410, 2415, 4412, 23012). It does not
on the NACA 23021 (6.25 against 5.24; the charts end near 5.3, so the value is held there).

**Shape of the curve.** `boutet2020` eq. 2.32 (Kirchhoff): `cl = a x ((1 + sqrt f) / 2)^2`, with
`x` the angle from zero lift and `f` the separation place. We take `f(x)` from the table. Then
`f(x)` becomes `f(m x)`, with one number `m >= 1` that makes the highest lift equal to eq. 8.3.
`hosangadi2015` eq. 11 scales the angle of a separation curve in the same way, from the start of
separation. He does it for swept wings, not for a tool error.

The stall angle is not an input. It comes out of the shift.

## 3. What was measured

**39 smooth NACA sections, Re 9 million** (Roskam Table 8.1):

| | Highest lift / measured | Angle less measured |
|---|---|---|
| Table now | 1.25 +- 0.15 | +4.2 +- 1.7 deg |
| Corrected | 1.02 +- 0.06 (0.80 to 1.11) | +0.6 +- 1.4 deg |

The lift at 4 deg changes by -0.4 %, at 8 deg by -1.8 %. These sections can be the data behind the
charts, so this is **not an independent test**. The angle was not fitted.

**Tests of other laboratories** (not Langley; all below the 3 million where chart 8.7 ends):

| Section | Re, million | Measured | Table now | Corrected | 1/1.24 |
|---|---|---|---|---|---|
| NACA 0015, tripped (`piziali1994`) | 1.95 | 1.16 | 1.60 | 1.30 | 1.29 |
| NACA 0015, free | 1.95 | 1.10 | 1.59 | 1.30 | 1.28 |
| NACA 0020 (de Paula, in `simonet2024a`) | 0.29 | 1.05 | 1.26 | 1.15 | 1.02 |
| NACA 4412, water (`kermeen1956`) | 0.55 | 1.40 | 1.52 | 1.52 | 1.22 |
| NACA 4412, water | 0.80 | 1.38 | 1.59 | 1.59 | 1.28 |
| NACA 66-012, water (`kermeen1956a`) | 0.89 | 0.75 | 1.07 | 1.07 | 0.86 |
| NACA 66-012, water | 1.19 | 0.75 | 1.16 | 1.16 | 0.94 |
| Mean of the ratio to measured | | | 1.32 | 1.23 | 1.07 |

So **below 3 million the correction is in the right direction but too small**: 8 to 19 % stay, and
about 50 % on the NACA 66-012. Past 10 deg the rms error on the NACA 0015 goes from 0.51-0.54 to
0.23-0.24. With the measured highest lift as the goal it is 0.04 to 0.07: the curve shape is good,
the goal is the limit.

**Our sections** (tripped, flap 0):

| Section | Re, million | Now | Corrected |
|---|---|---|---|
| POC main | 4 | 1.90 at 19.0 deg | 1.52 at 14.5 deg |
| POC main | 20 | 2.14 at 20.0 deg | 1.72 at 15.5 deg |
| MiniPOC front, YAN v6 | 1.0 | 1.75 at 16.5 deg | 1.38 at 12.5 deg |
| MiniPOC elevator | 0.62 | 1.44 at 16.0 deg | 1.28 at 14.0 deg |
| NACA 0016 | 2.1 | 1.45 at 19.0 deg | 1.26 at 16.5 deg |
| NACA 0018 | 2.1 | 1.40 at 19.5 deg | 1.18 at 16.5 deg |
| POC strut | 4 | 1.24 at 17.5 deg | no change |
| POC strut | 17 | 1.57 at 21.2 deg | 1.39 at 19.0 deg |
| E837 (SiFly) | 2.1 | 1.28 at 16.8 deg | no change |
| `RudderSec` | 0.88 | 0.83 at 11.5 deg | no change |

There is no test of our own sections.

## 4. Approaches

- **A. Correct when the simulator reads the table (recommended).** One place:
  `lift_branch_of` in `solver/lift_tables.py`. The kept tables stay the pure output of the tool, so
  no computer has to make tables again.
- **B. Correct in the table maker.** All tables of all stores must be made again, also the slow
  XFOIL hinge part. The raw output is lost.
- **C. One factor, 1/1.24, for all sections.** Better mean below 3 million (1.07). But the scatter
  is two times larger on the 39 sections (0.12 against 0.06), and it lowers sections that are not
  too high: `RudderSec` from 0.83 to 0.67, and the NACA 4412 to 13 % below its test. No source.
- **D. CFD tables for our sections.** The true answer for our shapes, but RANS near stall has its
  own error, and each new section costs many core hours. Good as a check, not as the base.

## 5. Rulings, with the cost if wrong

1. **The correction only lowers.** When eq. 8.3 is above the table, the table stays. Cost: a table
   that is too low stays too low (`RudderSec` 0.83 against 1.25).
2. **Smooth section, no roughness step (Fig. 8.8).** That step is -0.17 to -0.49 for a rough nose
   and Roskam says real surfaces are much less rough. Cost: a worn or dirty foil stalls earlier.
3. **Below 3 million the Reynolds step is held at its 3 million value.** To carry it on gives 0.71
   on the NACA 0020 against 1.05 measured. Cost: 8 to 19 % too high, more on a 66-series nose.
4. **Camber place past 50 % chord is held at 50 %** (our sections: 73 to 76 %, outside the
   charts). Cost: not known; a CFD check is needed.
5. **The shift starts at zero lift**, not at the start of separation as in `hosangadi2015`. The
   start of separation is not clear in these tables: with that form 3 to 36 of 39 sections miss the
   goal, against 1. Cost: the lift at 8 deg goes down 2 % (MiniPOC front: 7 %).
6. **The flap uses the shift of flap 0 at the same Reynolds number.** No source. On the POC main
   section at flap +15 deg the highest lift goes from 2.09 at 14.5 deg to 1.67 at 8.5 deg. Cost:
   this is the weakest part. A stall 6 deg earlier with much flap can be wrong. `roskam2004` eq. 8.18
   has a rule for the lift gain of a plain flap; the build compares with it.
7. **Past the end of a table the lift is held.** Tables end at 20 deg, and the shift needs values
   past that. Hold gives the same highest lift as a table to 40 deg (1.52 and 1.52). But after
   stall the lift stays too high: 1.51 against 1.14 at 20 deg. Wider tables come with the delay
   step, which needs them too.
8. **Negative lift** uses the same rule on the section turned over, with no camber step. Cost:
   small; on the POC main section the change is 1.63 to 1.53 at Re 20 million, none at 2 million.
9. **Drag and moment stay.** Drag is read by lift, so near the new stall it is the drag of
   attached flow. Cost: drag near stall is too low.
10. **Only tables with the tool text of our maker are corrected.** A table from a test stays.

## 6. Parts

- `definition/section_stall.py` (new): the charts as numbers, `dy`, camber and thickness place of
  an `Airfoil`, and the highest lift of eq. 8.3. Pure functions, no solver.
- `solver/lift_tables.py`: the shift, in `lift_branch_of`. The line fit of the attached lift stays
  on the raw table, so the attached lift and `lift="factors"` do not change.
- The key of a kept result gets a version of this correction.
- `docs/interface.md`, `docs/validation/lift.md` and `dynamic_stall.md` get the numbers.

## 7. Checks

1. The 39 sections: mean 0.98 to 1.06, scatter at most 0.08.
2. The tests of section 3 give the table of section 3 again. A miss stays a miss.
3. `dy` against Table 8.2.
4. The rudder of `simonet2024a` again: the steady rms must go down.
5. The flap rule against `roskam2004` eq. 8.18.
6. Trim of each boat at its normal speeds, before and after: the change is reported.
7. The POC `mpc` failure flights and the landings, before and after.
8. POC step time: no change is expected (the work is at build).
9. CFD check: POC main section and MiniPOC front section, flap 0 and flap +10 deg, near stall, and
   the NACA 0015 first, where a test exists. If our CFD misses that test, it cannot judge our
   sections, and the report says so. Cost in hours is measured on the first case, then reported.

Frozen values change only in `lift="coupled"` cases that reach the shifted part, by a ruling.

## 8. Order after this

1. This correction. 2. Wider tables and the stall delay. 3. Air on by default.

## 9. Results of the checks (2027-01-02)

| Check | Result |
|---|---|
| 1. The 39 sections | Pass: mean 1.00, scatter 0.055 (1.25 and 0.15 before) |
| 2. The tests of section 3 | The same table again. Below Re 3 million the highest lift stays too high |
| 3. `dy` against Table 8.2 | Pass: within 0.15 |
| 4. The rudder of `simonet2024a` | k 0.025: rms 0.043 to 0.037. k 0.05 and 0.08: up by 0.005 and 0.003, because the model has no delay |
| 5. The flap rule, eq. 8.18 | **Miss**: +0.40 at flap +10 deg on the POC main section, +0.11 in the corrected table. The measured slopes of `silverstein1940` agree with the corrected table. Ruling 6 stays |
| 6. Trim | POC flap 23.51 to 23.83 deg (15 kt), 1.23 to 1.28 (25 kt), -3.48 to -3.47 (35 kt). MiniPOC less than 0.03 deg. SiFly no change |
| 7. Flights | POC `mpc` failure flights: largest g changes by 0.006 at most, no flight ended early. Two flights move 0.33 and 0.39 m in height from the path before. POC landing: first touch at 7.7 m/s (7.6 before). MiniPOC almost no change. SiFly no change |
| 8. POC step time | Pass, no change. Calm water 2.37 ms before and after. 1 m waves: median 3.24 to 3.25 before and 3.26 after, 99 % 4.5 ms both (two runs each, limit 12.5 ms) |
| 9. CFD, NACA 0015 | **Miss**: see below |

**The CFD cannot judge our sections.** `kOmegaSST`, 2-D, turbulent from the nose, Re 1.95 million:

| Angle, deg | 4 | 8 | 10 | 12 | 13 | 14 | 15 | 16 | 18 |
|---|---|---|---|---|---|---|---|---|---|
| Lift coefficient | 0.430 | 0.840 | 1.030 | 1.201 | 1.277 | 1.344 | 1.406 | 1.444 | 1.428 |

`piziali1994` measured a highest lift of 1.16 at 12.8 deg. A finer grid gives 1.198 at 12 deg and
1.341 at 14 deg, so the grid is not the cause. The test was at Mach 0.29 and the CFD has no Mach
number: this is a possible cause, not checked. So the CFD of our own sections was not run.
