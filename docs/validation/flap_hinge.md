# The flap hinge load: the checks against measurements and theory

This record holds the checks of the flap hinge load (design
`docs/superpowers/specs/2026-12-06-flap-hinge-load-design.md`, "Checks and exit") that are
records: no band, except the band of check 2. The owner sets the band of check 3 after he
reads this record.

Sign: the hinge moment is positive in the direction of a positive flap angle (the trailing edge
toward the lower side). `section_nm` is the value from the section tables (XFOIL, tripped
setting, read with the lift coefficient of the lattice). `lattice_nm` is the moment of the
lattice ring forces behind the hinge (a check value, inviscid).

*Since 2026-12-08* the lift of a craft with tables has the lift factors (the lift corrections
design, part A, `lift="factors"`, the default until 2027-01-02). The solve of check 3 now has them too, as the
simulator. The two values are then read with the corrected lift, and `lattice_nm` is the moment
of the corrected ring forces. The section "Check 3 since the lift factors (2026-12-08)" gives the
new values. The other values of check 3 in this record are those of 2026-12-06, with the lift of
the lattice.

## The results in short

1. **Check 3, the tails of NACA Report 688.** Four tails with no balance: 4, 11, 13 and 14.
   Tails 2 and 8 are left out because they have a balance, which the craft cannot describe (a
   decision of the controller of the build, 2026-12-06). The slope of `C_he` with the elevator
   angle, as a ratio to the measured slope over the same elevator angles: the section value of
   all points, the section value of the unmarked points only, and the lattice value. The
   window of each unmarked ratio is in brackets (deg). The other ratios use the angles of -8 to
   +8 deg that have a measured point: all 9, except tail 4 (0 deg at incidence 0 and -2 deg at
   incidence 10 were not read). Tables made with the XFOIL runner that counts a point as failed
   only when XFOIL says so (`VISCAL: Convergence failed`); see "The section tables":

   | Tail | Incidence 0: all, unmarked, lattice | Incidence 10: all, unmarked, lattice |
   |---|---|---|
   | 4 | none, none, 2.04 | none, none, 1.86 |
   | 11 | 0.45, 0.45 (-8..+8), 1.22 | 0.35, 0.35 (-8..+6), 1.22 |
   | 13 (added) | 1.12, 1.12 (-8..+4), 1.18 | 1.11, 1.10 (-8..+2), 1.26 |
   | 14 (added) | 1.23, 1.20 (-8..0), 1.11 | 0.94, 1.11 (-8..0), 0.98 |

   Use the ratio of the unmarked points: a marked point takes the end value of a short cell of
   the table, not a value of XFOIL at that lift. On tail 14 that ratio uses the negative side
   only.

2. **The lattice slope is 0.98 to 1.26 times the measured slope** on tails 11, 13 and 14, and
   1.86 and 2.04 times on tail 4, with 16 rings along the chord. With 4 rings, as in a flight
   mesh, the lattice slope is about 15 % higher (tail 13: +15 % and +14 %; section value -1.6 %
   and -1.4 %). By analogy, the report says of thin-airfoil theory (not of
   this lattice) that it predicts hinge moments "somewhat larger than the experimental values".
3. **The section value is within 12 % of the measured slope on tail 13** (8.08 % thick,
   trailing-edge angle 10 deg over the last 20 %), at both incidences (unmarked points: 1.12 and
   1.10). Its change with the incidence is 0.85 of the measured change (unmarked points, -8 to +2
   deg). Tail 14 has the same section: unmarked points 1.20 and 1.11. On the two tails the
   unmarked ratios are 1.10 to 1.20.
4. **The section value fails on tail 11** (Goettingen 409, 12.7 % thick, trailing-edge angle 17
   to 18 deg). It is far from the measurement: 0.35 to 0.45 of the measured slope, and its
   change with the incidence has the wrong sign (+0.0026 against -0.0384, unmarked points, -8 to
   +6 deg). The XFOIL hinge moment of this section stops growing between 4.8 and 9.6 deg of
   flap. This is the limit of the design, now seen on a wing: the error of XFOIL grows with the
   trailing-edge angle. Here XFOIL is too low; on the NACA 0015 of check 2 it is too high.
5. **Tail 4 has no section value.** Its section, a fit of the 12 ordinates of Table II, has a
   sharp nose (3.01 % thick at 5 % of the chord). XFOIL fails at most points. Three builds of
   its table, the same section each time: 24 of 33 cells empty and 2216 of 2409 hinge values as
   holes (first build); 20 and 2183 (after a correction of one ordinate, 4.76 % at 10 %, not
   4.79 %); 17 and 2094 (with the runner that counts a point as failed only on `VISCAL:
   Convergence failed`). A table with empty cells still gives a number: the empty cells borrow
   the nearest flap node, and a reading outside the short branch of a cell takes its end value,
   each with a health line. With the third table, the slopes of all points are -0.00959 and
   -0.00933 (ratios 1.64 and 1.44), but 7 of 9 (incidence 0) and 9 of 9 (incidence 10) of the
   points are marked, so no slope of unmarked points exists (it needs 3). These numbers are not
   a result, and the table is not kept.
6. **Readings outside the hinge branch.** The flag `outside` marks 14 of the 54 points of the
   slopes of tails 11, 13 and 14 (0 and 1, 2 and 3, 4 and 4 of 9 at incidence 0 and 10),
   measured on the tree of commit 5b1b32e. An earlier form of the flag tested only the ends of
   the branch after they were mixed over the cells, and missed the end value of one cell; the
   flag now tests each cell that the reading uses at its own ends. The values did not change.
   The tail 14 section value at +2 deg is -0.0375 and at -2 deg +0.0233, on a symmetric
   section: one cell of its table (flap +4.8 deg, Re 3.4e5) has no point below incidence 0.

## Check 2: the section value against Toll (`grumman1965`)

Measured before the plan (2026-12-06), probe `~/claude-scratch/2026-12-06/hinge-probe/toll.py`.
Tripped XFOIL, slopes for each degree by the flap chord squared (central differences over 2
degrees), against Toll (`grumman1965`, tables 3.3.4.2-II and 3.3.4.3-II, the rows of the true
contour, read in the corpus on 2026-12-06). The band (hard, approved by the owner): the four NACA 0009 cases,
the flap slope within 20 % of Toll and the incidence slope within 25 %. The NACA 0015 and the
NACA 23012 have no band.

| Section, flap chord, Reynolds | Incidence slope: Toll, XFOIL, ratio | Flap slope: Toll, XFOIL, ratio |
|---|---|---|
| NACA 0009, 0.15, 1.43e6 | -0.00350, -0.00404, 1.16 | -0.0101, -0.01136, 1.12 |
| NACA 0009, 0.20, 1.43e6 | -0.00450, -0.00521, 1.16 | -0.0112, -0.01237, 1.10 |
| NACA 0009, 0.30, 1.43e6 | -0.00700, -0.00774, 1.11 | -0.0127, -0.01375, 1.08 |
| NACA 0009, 0.40, 1.43e6 | -0.00950, -0.01007, 1.06 | -0.0140, -0.01522, 1.09 |
| NACA 0015, 0.30, 1.43e6 | -0.00235, -0.00495, 2.11 | -0.0085, -0.01135, 1.33 |
| NACA 23012, 0.20, 2.19e6 | -0.00400, -0.00423, 1.06 | -0.0088, -0.01141, 1.30 |

The free setting (`n_crit` 9), ratios in the same order: incidence -0.10, 0.13, 0.46, 0.61, 2.10,
0.57; flap 1.30, 1.27, 1.24, 1.20, 1.61, 1.40. The table script makes the hinge value with the
tripped setting only.

### The sections of the owner's crafts

Toll's correlation (per degree, `c_h_alpha = -0.006 - 0.02 E + 0.0005 phi`, `c_h_delta = -0.0105
- 0.02 E + 0.0004 phi`, `E` the flap chord ratio, `phi` the trailing-edge angle in degrees)
against tripped XFOIL, probes `minipoc.py` and `poc.py` of the probe folder. These probes were
not run again for this record.

| Section | Thickness, flap chord, trailing-edge angle | XFOIL incidence slope, flap slope | Ratio to the correlation |
|---|---|---|---|
| MiniPOC front foil (`YAN_Minipoc_v6`), Re 6e5 | 16.3 %, 0.405, 6.4 deg at the edge (over the last 5 % of the chord), 10.6 deg mean over the last 20 %, from a probe of 2026-12-06 (not run again); the ratios use 6.4 deg | -0.01128, -0.01560 | 1.03, 0.97 |
| POC front foil (`POC_fwd_cfdv7_260507`, file `260617_lowermain_front_B.foil`), Re 1e6 to 3e6 | 16.0 %, 0.351, 10.5 deg at the edge (17.9 deg mean over the last 20 %) | -0.00732 to -0.00800, -0.01197 to -0.01352 | 0.94 to 1.03, 0.90 to 1.01 (with 17.9 deg: 1.8 to 2.0, 1.15 to 1.30) |

- The POC row is the section of the front-foil craft
  `tests/data/crafts/poc_front_b/poc_front_b.py` (file B; it was `vessels/poc/poc.py` until
  2026-12-21, when that file became the full POC on file C).
- A correlation is not a measurement of these sections. The ratios say only that XFOIL and
  Toll's fit of other sections agree here.
- The error of XFOIL grows with the trailing-edge angle, in both directions (a limit of the
  design). At the edge: NACA 0009 11.9 deg, 6 to 16 % above Toll; NACA 0015 19.8 deg, 2.1 times
  Toll on the incidence slope (the mean over the last 20 % of these two is not in a record).
  Tail 11: 18.5 deg at the edge, 17.1 deg over the last 20 %, 0.35 to 0.45 of the measured flap
  slope (below). The POC section has 10.5 deg at the edge but 17.9 deg over the last 20 % of the
  chord: the ratio depends on which angle is used, and no check covers such a section.
- The camber term has no measurement. For the POC section the hinge coefficient at incidence 0
  and flap 0, computed by XFOIL in the probe (not measured), is -0.19 (tripped) to -0.24 (free),
  by the flap chord squared. It is larger than
  the flap term at 5 deg (-0.06) and the incidence term at 2 deg (-0.015). No source of the
  corpus has a measurement of this term (`grumman1965` 3.3.4.1: "neglected in the literature").

## Check 4: the lattice value against a 2-D solution

Measured by `tests/solver/test_hinge.py::test_the_lattice_value_against_thin_airfoil_theory`.
The wing: aspect ratio 20, chord 0.1 m, a flap of 25 % of the chord on the whole span, 41
strips, steady solve, straight wake, slopes from 0.01 rad; the value of the middle strip per
metre. The reference: the 2-D lumped-vortex element of `katz1991` §9.8 (Eq. 9.31) on a flat plate
of 400 panels: incidence slope -6.518941, flap slope -10.904270 N m / m / rad (6 m/s, 1025
kg/m3). The design names the thin-airfoil value of `grumman1965` 3.3.4; its equations are not
readable in the corpus markdown, so the check uses the lumped-vortex solution (a decision of the
controller of the build). There is no closed-form cross-check.

| Rings along the chord | Incidence slope ratio | Flap slope ratio |
|---|---|---|
| 4 | 0.8182 | 1.1194 |
| 8 | 0.9069 | 1.0632 |
| 16 | 0.9327 | 1.0249 |
| 32 | 0.9397 | 1.0024 |

The test pins the 32-ring ratios within 1 % (a pin, not a band). The incidence ratio stays below
1: the 3-D wing has the induced flow of a finite span (aspect ratio 20), which the 2-D solution
does not have. The flap ratio goes to 1 as the rings get smaller.

## Check 3: the tails of NACA Report 688 (`silverstein1940`)

### The source

Read in the page images of the corpus PDF on 2026-12-06 (the tables of the corpus markdown are
not reliable: rows and numbers are mixed):

- `C_he = H_e / (q c_e^2 b_e)` (list of symbols): `H_e` the elevator hinge moment, `c_e^2` the
  mean of the squares of the elevator chord, `b_e` the elevator span. The elevator angle is
  positive down. The curves fall with the elevator angle and with the incidence, so the sign is
  that of `FlapLoad`. No sign change.
- Table I: span, tail area, elevator area, the mean chords, the balance, the test speed and the
  Reynolds number. The Reynolds number is on the mean chord of the tail (`V c_t / R` = 1.46e-5
  m2/s on each tail).
- Table II: the section of each tail, as thickness at 12 stations.
- The gap between the stabilizer and the elevator is open on these tails (the text at figure
  26); its size is not given. Each tail has a cut-out at the root of the elevator (for the
  rudder). The report gives the effect of a cut-out only on the normal force (about -6 % on the
  slope, figures 22 and 23).

### The tails

The plan named the tails of `fcs-sandbox2` (2, 4, 8 and 11). Two of them have a balance, which
the craft cannot describe:

- Tail 2: an offset-hinge balance (Table I: `c_b` 0.88 in, `S_b/S_e` 0.25) and end plates. Left
  out.
- Tail 8: a horn balance (`c_b` 1.85 in, `S_b/S_e` 0.14; the drawing shows it). Left out.

Tails 13 and 14 were added (a decision of the controller of the build, 2026-12-06). They are rectangles with no
balance, and figure 48 of the report lists them with the unbalanced tails. The cut-out at the
root of the elevator and the open gap are stated limits of each tail, not a reason to leave a
tail out.

| Tail | Real plan form (Table I drawing) | Section (Table II) | Figure | A | Table I: b, S_t, S_e | Test V, R |
|---|---|---|---|---|---|---|
| 4 | elliptic leading and trailing edges, a straight hinge line, root chord 11.1 in (7.3 in stabilizer, 3.8 in elevator), a cut-out | 7.74 %, no name | 33 | 3.1 | 23.6 in, 181 in2, 68 in2 | 110 ft/s, 448,000 |
| 11 | a rectangle with round tips (radius 2.7 in), chord 5.4 in (3.2 in stabilizer), a cut-out | Goettingen 409, 12.7 % | 40 | 3.6 | 17.7 in, 87 in2, 35 in2 | 98.4 ft/s, 255,000 |
| 13 | a rectangle, chord 5.9 in (3.8 in stabilizer, 2.1 in elevator), a cut-out 2.0 in wide | 8.08 %, no name | 42 | 3.1 | 17.7 in, 103 in2, 34 in2 | 110 ft/s, 340,500 |
| 14 | a rectangle, chord 5.9 in (2.9 in stabilizer, 3.0 in elevator), a cut-out 2.9 in wide | 8.08 %, no name | 43 | 3.1 | 17.7 in, 100 in2, 50 in2 | 110 ft/s, 331,500 |

### The crafts (stated approximations)

- **Plan form.** Each tail is a rectangular foil: span `b`, chord `S_t / b`, a flap on the
  whole span with the chord ratio `S_e / S_t` (0.376, 0.402, 0.330, 0.500). So the areas of the
  tail and of the elevator are those of Table I; the cut-out is folded into the elevator area.
  For tails 13 and 14 the drawn chord (5.9 in, elevator 2.1 and 3.0 in) in place of the area
  rule moves the lattice slope by -2.1 % (13: -0.01221 to -0.01195; 14: -0.01135 to -0.01111,
  incidence 0). The section value of the drawn chord was not made (it needs new tables). For
  tail 4 the stand-in is a large change: the real chord goes from 11.1 in at the root to 0 at
  the tips.
- **Section.** The section of each craft is a fit, not the section of the report. Thickness
  (Table II): tail 4 7.74 %, tail 11 12.7 % (Goettingen 409), tails 13 and 14 8.08 %. The fit is a
  smooth fit of the 12 ordinates of Table II: `t(x) = a0 sqrt(x) + a1 x + a2 x^2
  + a3 x^3 + a4 x^4` (the form of the NACA four-digit thickness, `phillips2004` problem 1.12,
  with free factors), least squares, with `t(1)` equal to the ordinate at 100 %. A free fit gave
  a thickness below 0 near the trailing edge of the Goettingen 409, and XFOIL failed on it. The
  fit is within 0.07 % (tail 4), 0.12 % (tail 11) and 0.02 % (tails 13, 14) of the chord at the
  stations. Table II gives no point between 0 and 5 % of the chord, so the nose is a call of
  the fit. For the Goettingen 409 the coordinates of `fcs-sandbox2` (`goe_409.dat`, source not
  given) equal Table II at the 12 stations; at their 5 other stations the fit is within 0.29 %
  of the chord (largest at 95 %).
- **Trailing-edge angle** (over the last 20 % of Table II, and at the edge of the fit): tail 4
  8.6 and 8.8 deg; tail 11 17.1 and 18.5 deg; tails 13 and 14 10.2 and 11.3 deg.
- **Air.** The test speed of Table I. The kinematic viscosity gives the Reynolds number of Table
  I on the chord of the craft: 1.458e-5, 1.468e-5, 1.455e-5 and 1.451e-5 m2/s. Density 1.225
  kg/m3: the report does not give it, and `C_he` does not depend on it.
- **Mesh.** 16 rings along the chord (check 4: the flap ratio is 1.025 at 16 rings), 24 strips,
  free tip width 0.25 of a strip. With the ring count of a flight mesh, 4 rings along the chord
  (tail 13: the hinge on the edge of ring 3, one ring row on the flap), the slopes at incidence
  0 and 10 are: section of all points -0.01143 and -0.01061 (-1.6 % and -1.4 % against 16 rings;
  ratios 1.11 and 1.09; unmarked points 1.10 and 1.11, -8 to +4 deg), lattice -0.01410 and
  -0.01393 (ratios 1.36 and 1.44; +15 % and +14 %). The lattice numbers do not depend on the
  tables. The 32-ring and 48-strip lines were measured on the tables of the first runner (the
  lattice part does not depend on them). With 32 rings each lattice ratio falls by 1.0 to 2.8 %
  (tail 4 at 0: 2.04 to 1.99; 11: 1.22 to 1.19; 13: 1.18 to 1.15 and 1.27 to 1.24; 14: 1.11 to 1.09) and
  each section ratio moves by 0.3 % or less. With 48 strips each ratio moves by 0.8 % or less.
  The tables do not depend on the mesh.

### Check 3 since the lift factors (2026-12-08)

The solve has the lift factors of `lift="factors"`, the default until 2027-01-02 (ruling R11 of the lift
corrections). Commit of the run: the branch `lift-corrections` after 838fac9. The ratios to the
measured slope, as in "The results in short":

| Tail | Incidence 0: all, unmarked, lattice | Incidence 10: all, unmarked, lattice |
|---|---|---|
| 4 | none, none, 2.04 | none, none, 1.86 |
| 11 | 0.47, 0.47 (-8..+8), 1.02 | 0.35, 0.35 (-8..+8), 1.02 |
| 13 | 1.13, 1.13 (-8..+4), 1.20 | 1.11, 1.10 (-8..+2), 1.28 |
| 14 | 1.22, 1.20 (-8..0), 1.11 | 0.94, 1.11 (-8..0), 0.98 |

The change with the incidence (as in "The change with the incidence"):

| Tail | Kind | Window, deg | Measured | Computed | Ratio |
|---|---|---|---|---|---|
| 4 | lattice | -8..+8 less -2, 0 | -0.0158 | -0.0532 | 3.37 |
| 11 | section, all | -8..+8 | -0.0384 | +0.0007 | -0.02 |
| 11 | section, unmarked | -8..+8 | -0.0384 | +0.0007 | -0.02 |
| 11 | lattice | -8..+8 | -0.0384 | -0.0552 | 1.44 |
| 13 | section, all | -8..+8 | -0.0438 | -0.0380 | 0.87 |
| 13 | section, unmarked | -8..+2 | -0.0460 | -0.0393 | 0.85 |
| 13 | lattice | -8..+8 | -0.0438 | -0.0487 | 1.11 |
| 14 | section, all | -8..+8 | -0.0558 | -0.0536 | 0.96 |
| 14 | section, unmarked | -8..0 | -0.0512 | -0.0596 | 1.16 |
| 14 | lattice | -8..+8 | -0.0558 | -0.0640 | 1.15 |

What changes:

- Tail 11 (Goettingen 409, 12.7 %): the lattice slope falls by 16 % (ratio 1.22 to 1.02). The
  section slope grows by 4.1 % at incidence 0 and 1.5 % at 10 (ratio 0.45 to 0.47; 0.35 stays).
  At incidence 10 no point is marked now (1 before), so the unmarked window is -8 to +8 deg.
  The section value still fails on this tail (result 4).
- Tails 13 and 14: each slope changes by 1.3 % or less.
- Tail 4 has no table, so no lift factors: no change.

The whole curves: `PYTHONPATH=tests pixi run python -m validation.flap_hinge_tails` gives them
with the lift factors; the curves below are those of 2026-12-06.

### The form of the solve

The captive form: the steady solve of the reference engine (`simulator.captive_solve`) with the
section tables, at each incidence and elevator angle. `section_nm` is `flap_section_moments` of
that solve; `lattice_nm` is `Loads.flap_moment_nm`. The two are the code of `Outputs.flap_load_of`
in a step of `advance`, on a steady solve. The tunnel holds the tail at a fixed incidence; a
flight step cannot hold a craft so. Each moment is made a coefficient with the elevator of the
craft: `C_he = M / (q c_e^2 b)`, `c_e` the flap chord of the craft.

With the normalisation of Table I (`c_e^2` and `b_e = S_e / c_e` of Table I) each computed
`C_he` and each ratio is smaller by the factor 0.922 (tail 4), 0.869 (11), 0.900 (13) and 0.907
(14). The mean of the squares of a chord that changes along the span is larger than the square
of the mean, and the rectangle has one chord.

### The section tables

Made by `scripts/make_tables.py` with the jobs of `hs.tables_needed` of each craft and solve
(`tables="kept"`), in a store in `~/claude-scratch/2026-12-06/tails-wave-b/store`; copied to
`tests/validation/data/flap_hinge/tail<N>/`. Flap axis -24 to +24 deg in 11 nodes of 4.8 deg (the
travel of the elevator), 3 Reynolds nodes, 73 incidences. The runner of XFOIL counts a point as
failed only when XFOIL prints `VISCAL: Convergence failed`. An earlier runner also took the
warnings of the boundary-layer march (`MRCHDU`, `MRCHUE`) as failures; it made the tables of the
first form of this record. The table below gives the two builds: before (the earlier runner) and
now.

| Tail | Reynolds axis | Time now | Size | Hinge values, filled, holes left, empty cells (of 2409, 33): before | now | Lift gap near flap 0 (now) |
|---|---|---|---|---|---|---|
| 4 (not kept) | 3.117e5 to 6.235e5 | 11.3 s | 198,734 B | 226, 17, 2183, 20 | 315, 12, 2094, 17 | 0.0075 |
| 11 | 1.854e5 to 3.707e5 | 5.9 s | 198,738 B | 2135, 101, 274, 0 | 2153, 19, 256, 0 | 0.0245 |
| 13 | 2.621e5 to 4.409e5 | 10.8 s | 198,738 B | 1412, 172, 997, 1 | 1507, 20, 902, 1 (flap 24 deg, Re 3.4e5) | 0.0017 |
| 14 | 2.621e5 to 4.409e5 | 10.2 s | 198,738 B | 1225, 116, 1184, 1 | 1367, 20, 1042, 1 (flap 24 deg, Re 2.62e5) | 0.0017 |

"Hinge values" counts the finite values of `ch`, the filled holes included. Kept: tails 11, 13
and 14, 0.60 MB. Tail 4: at incidence 1 deg XFOIL prints many march warnings at stations 4 to 8
of the upper side, near the nose and ahead of the trip at 5 % of the chord, and then `VISCAL:
Convergence failed`.

The new tables changed the section values at the marked points of the positive side, mostly at
incidence 10: the slope of all points of tail 13 at 10 deg went from -0.01067 to -0.01076
(+0.8 %) and of tail 14 from -0.01057 to -0.01090 (+3.1 %); tail 11 moved by 0.03 %. The
unmarked slopes, the marks and each value at incidence 0 inside -8 to +8 deg did not change (to
the printed digit). The cause: points that the earlier runner dropped are now values, so the
short cells at the positive flap nodes have longer branches.

### The measured points

Read from the page images of the corpus PDF at 220 dpi, incidence 0 and 10 deg:

| Tail | Figure | PDF page | Axis scale | Turn of the scan (row of 0, left to right) | Reading error in `C_he` |
|---|---|---|---|---|---|
| 4 | 33 (c) | 18 | 2 deg per 43.13 px, 0.04 per 42.8 px | 0 px | +-0.003 |
| 11 | 40 (a) | 21 | 2 deg per 43.82 px, 0.04 per 43.5 px | 3.5 px | +-0.003 |
| 13 | 42 (c) | 21 | 2 deg per 43.66 px, 0.04 per 43.2 px | 7.5 px | +-0.003 |
| 14 | 43 (a) | 22 | 2 deg per 43.62 px, 0.04 per 42.9 px | 11 px | +-0.003 (+-0.005 past +8 deg, where the curves of 0 and 10 deg come near) |

The error is an estimate of the build: the width of a line (3 px, 0.003); the points of two readings of the
same figure by two methods differ by 0.0008 or less (figure 33).

- The gridlines of each panel give the scale (2 deg and 0.04 for each grid step, about 43 px).
  The scan is turned a little: the row of `C_he` = 0 moves by 0 px (page of figure 33), 3.5 and
  7.5 px (figures 40 and 42) and 11 px (figure 43) from the left edge to the right edge of the
  panel. The scale uses a line through the two places.
- At each angle, the crossings of the curves with the pixel columns within 0.3 deg that do not
  touch a gridline, moved along a common slope and taken as one cluster for each curve, top to
  bottom.
- Each point was drawn again on the image and checked by eye. One reading was wrong and was
  corrected (tail 14 at -16 deg: a label was read as the curve).
- Uncertainty about +-0.003 (the width of a line).
- A point on a gridline is not used: tail 4 at incidence 0 and 0 deg, and at incidence 10 and
  -2 deg (both on the line `C_he` = 0). Points where the curve ends or a label covers it are not
  used (the dashes of the tables below).

The comparison of `fcs-sandbox2` (`docs/validation/hinge_moment.qmd`) used a case list that does
not agree with the report:

- Its "tail 2" has the elevator chord ratio 0.24, the value of tail 3 (tail 2: 0.34).
- Its "tail 8" is a Goettingen 409 with A 3.1, 0.30 and R 448,000. Tail 8 has A 3.0, 0.42, R
  470,000, the 8.75 % section of tails 7 to 9, and a horn balance.
- Its tail 4 is a NACA 0009. Table II gives a 7.74 % section with 3.01 % at 5 % of the chord.
- Its tail 11 is a NACA 0009. Table II gives the Goettingen 409.

Its points at incidence 0 are exactly antisymmetric (+-0.08 for each 8 deg on tail 2): idealised
points. This record uses no point of `fcs-sandbox2`; each point is read again from the figures.

### The slopes

`C_he` of the craft per degree, least squares over -8 to +8 deg in steps of 2 deg. The section
value has two slopes: (a) all 9 points; (b) the unmarked points only, the points with no flag
`outside` (a slope needs 3 points or more). "Marked" counts the points with the flag (result 6).
Each ratio divides a computed slope by the measured slope over the same elevator angles (the
window): for (b) the angles of the unmarked points; for (a) and the lattice the angles of -8 to
+8 deg that have a measured point (tail 4: all but 0 deg at incidence 0 and all but -2 deg at
incidence 10; the other tails: all 9). Use (b): a marked point takes the end value of a short
cell of the table (the lift of the strip is outside the branch of that cell, which ends where
the XFOIL sweep stopped), not a value of XFOIL at that lift.

| Tail | Incidence | Measured, -8..+8 | Section (a): slope, ratio | Section (b): window, slope, measured over the window, ratio | Lattice: slope, ratio | Marked (of 9) |
|---|---|---|---|---|---|---|
| 4 | 0 | -0.00585 | none | none | -0.01192, 2.04 | - |
| 4 | 10 | -0.00646 | none | none | -0.01199, 1.86 | - |
| 11 | 0 | -0.01015 | -0.00454, 0.45 | -8..+8, -0.00454, -0.01015, 0.45 | -0.01236, 1.22 | 0 |
| 11 | 10 | -0.01018 | -0.00352, 0.35 | -8..+6, -0.00361, -0.01029, 0.35 | -0.01240, 1.22 | 1 (+8) |
| 13 | 0 | -0.01033 | -0.01161, 1.12 | -8..+4, -0.01160, -0.01034, 1.12 | -0.01221, 1.18 | 2 (+6, +8) |
| 13 | 10 | -0.00970 | -0.01076, 1.11 | -8..+2, -0.01113, -0.01015, 1.10 | -0.01227, 1.26 | 3 (+4 to +8) |
| 14 | 0 | -0.01019 | -0.01249, 1.23 | -8..0, -0.01171, -0.00973, 1.20 | -0.01135, 1.11 | 4 (+2 to +8) |
| 14 | 10 | -0.01163 | -0.01090, 0.94 | -8..0, -0.01119, -0.01013, 1.11 | -0.01143, 0.98 | 4 (+2 to +8) |

For tail 4 the measured slope of the "Measured" column and of the lattice ratio leaves out the
point that was not read (0 deg at incidence 0, -2 deg at incidence 10): -0.00585 and -0.00646.

The window of (b) is the negative side and the unmarked part of the positive side: -8 to +8 deg
on tail 11 at incidence 0, -8 to +6 on tail 11 at 10, -8 to +4 on tail 13 at 0, -8 to +2 on tail
13 at 10, -8 to 0 on tail 14 at both. A marked point uses a cell with a short branch (for example
tail 14, flap +4.8 deg, Re 3.4e5: the XFOIL sweep has no point below incidence 0). The measured
slope of tail 14 at incidence 10 over -8 to 0 deg is -0.01013, against -0.01163 over -8 to +8:
its measured curve grows steeper past +4 deg.

Over -4 to +4 deg the ratios are (section, lattice): tail 4 at 0: none, 2.19; at 10: none, 1.90.
Tail 11 at 0: 0.58, 1.20; at 10: 0.23, 1.19. Tail 13 at 0: 1.11, 1.17; at 10: 1.18, 1.28. Tail
14 at 0: 1.48, 1.17; at 10: 1.04, 1.01 (all points; each measured slope over the same angles). The window moves the tail 11 section ratios most (the
XFOIL curve flattens past 4.8 deg) and the tail 14 section ratio at 0 (the one-sided readings
of result 6). The measured curve of tail 14 at 10 deg grows steeper past +4 deg.

Tail 4: its measured slope is about half that of the other tails, and the lattice slope is 2.04
and 1.86 times it.
The plan form is the first suspect (an elliptic tail with a straight hinge: the elevator chord
ratio changes along the span), and a rectangle cannot test it.

Tail 11: the section value is far from the measurement. Its slope is 0.45 (incidence 0) and
0.35 (incidence 10) of the measured slope, and its change with the incidence has the wrong sign
(+0.0026 against -0.0384 measured, unmarked points). The section is the Goettingen 409, with a trailing-edge
angle of 17.1 deg over the last 20 % of the chord (18.5 deg at the edge of the fit). This is the
limit of the design, now seen on a wing: the error of XFOIL grows with the trailing-edge angle.
The XFOIL hinge moment of this section stops growing between 4.8 and 9.6 deg of flap, and its
slope with the incidence is small (-0.0004 per degree by the section chord squared at flap 0).

### The change with the incidence

The value at 0 deg of the line at incidence 10 less that at incidence 0, measured and computed
over the same elevator angles: the angles that the kind and the measurement have at both
incidences. For the unmarked points of tail 13 the windows of the two incidences differ (-8 to
+4 and -8 to +2): the change uses their common part, -8 to +2 deg. Use the unmarked row where it
exists.

| Tail | Kind | Window, deg | Measured | Computed | Ratio |
|---|---|---|---|---|---|
| 4 | lattice | -8..+8 less -2, 0 | -0.0158 | -0.0532 | 3.37 |
| 11 | section, all | -8..+8 | -0.0384 | +0.0018 | -0.05 |
| 11 | section, unmarked | -8..+6 | -0.0384 | +0.0026 | -0.07 |
| 11 | lattice | -8..+8 | -0.0384 | -0.0616 | 1.60 |
| 13 | section, all | -8..+8 | -0.0438 | -0.0381 | 0.87 |
| 13 | section, unmarked | -8..+2 | -0.0460 | -0.0394 | 0.85 |
| 13 | lattice | -8..+8 | -0.0438 | -0.0488 | 1.11 |
| 14 | section, all | -8..+8 | -0.0558 | -0.0542 | 0.97 |
| 14 | section, unmarked | -8..0 | -0.0512 | -0.0602 | 1.17 |
| 14 | lattice | -8..+8 | -0.0558 | -0.0648 | 1.16 |

### The whole curves

`C_he` against the elevator angle. Tail 4 has no section column (no table). `*`: the reading
has the flag `outside` (result 6). `-`: no value.

#### Tail 4 (figure 33)

| Elevator, deg | Measured, 0 | Section, 0 | Lattice, 0 | Measured, 10 | Section, 10 | Lattice, 10 |
|---|---|---|---|---|---|---|
| -24 | 0.2229 | - | 0.2785 | 0.1849 | - | 0.2278 |
| -20 | 0.1712 | - | 0.2342 | 0.1340 | - | 0.1829 |
| -16 | 0.1095 | - | 0.1887 | 0.0867 | - | 0.1370 |
| -12 | 0.0727 | - | 0.1424 | 0.0582 | - | 0.0902 |
| -8 | 0.0468 | - | 0.0953 | 0.0338 | - | 0.0427 |
| -6 | 0.0337 | - | 0.0716 | 0.0218 | - | 0.0188 |
| -4 | 0.0216 | - | 0.0478 | 0.0100 | - | -0.0052 |
| -2 | 0.0102 | - | 0.0239 | - | - | -0.0292 |
| 0 | - | - | 0.0000 | -0.0126 | - | -0.0533 |
| 2 | -0.0112 | - | -0.0239 | -0.0264 | - | -0.0773 |
| 4 | -0.0222 | - | -0.0478 | -0.0409 | - | -0.1013 |
| 6 | -0.0359 | - | -0.0716 | -0.0557 | - | -0.1252 |
| 8 | -0.0492 | - | -0.0953 | -0.0707 | - | -0.1490 |
| 12 | -0.0799 | - | -0.1424 | -0.1017 | - | -0.1961 |
| 16 | -0.1134 | - | -0.1887 | -0.1391 | - | -0.2424 |
| 20 | -0.1547 | - | -0.2342 | -0.1797 | - | -0.2875 |
| 24 | -0.2051 | - | -0.2785 | -0.2193 | - | -0.3313 |

#### Tail 11 (figure 40)

| Elevator, deg | Measured, 0 | Section, 0 | Lattice, 0 | Measured, 10 | Section, 10 | Lattice, 10 |
|---|---|---|---|---|---|---|
| -24 | - | 0.1485 | 0.2887 | - | 0.1104 | 0.2295 |
| -20 | 0.1776 | 0.0997 | 0.2428 | 0.1290 | 0.0681 | 0.1830 |
| -16 | 0.1488 | 0.0596 | 0.1957 | 0.1058 | 0.0528 | 0.1353 |
| -12 | 0.1160 | 0.0335 | 0.1476 | 0.0771 | 0.0628 | 0.0868 |
| -8 | 0.0796 | 0.0300 | 0.0988 | 0.0411 | 0.0390 | 0.0376 |
| -6 | 0.0596 | 0.0306 | 0.0742 | 0.0214 | 0.0254 | 0.0128 |
| -4 | 0.0389 | 0.0239 | 0.0495 | 0.0010 | 0.0121 | -0.0120 |
| -2 | 0.0178 | 0.0124 | 0.0248 | -0.0210 | 0.0015 | -0.0369 |
| 0 | -0.0039 | -0.0000 | 0.0000 | -0.0419 | -0.0086 | -0.0617 |
| 2 | -0.0244 | -0.0124 | -0.0248 | -0.0624 | -0.0066 | -0.0866 |
| 4 | -0.0436 | -0.0239 | -0.0495 | -0.0824 | -0.0079 | -0.1114 |
| 6 | -0.0627 | -0.0306 | -0.0742 | -0.1015 | -0.0144 | -0.1360 |
| 8 | -0.0814 | -0.0301 | -0.0988 | -0.1201 | -0.0247 * | -0.1606 |
| 12 | -0.1171 | -0.0335 | -0.1476 | -0.1549 | -0.0561 * | -0.2092 |
| 16 | -0.1478 | -0.0597 | -0.1957 | -0.1868 | -0.0936 * | -0.2569 |
| 20 | - | -0.0996 | -0.2428 | - | -0.1337 * | -0.3035 |
| 24 | - | -0.1484 | -0.2887 | - | -0.1737 * | -0.3485 |

#### Tail 13 (figure 42)

| Elevator, deg | Measured, 0 | Section, 0 | Lattice, 0 | Measured, 10 | Section, 10 | Lattice, 10 |
|---|---|---|---|---|---|---|
| -24 | - | 0.2480 | 0.2852 | - | 0.2274 | 0.2393 |
| -20 | 0.2125 | 0.2074 | 0.2398 | 0.1690 | 0.1873 | 0.1932 |
| -16 | 0.1860 | 0.1682 | 0.1933 | 0.1309 | 0.1445 | 0.1461 |
| -12 | 0.1380 | 0.1351 | 0.1458 | 0.0873 | 0.0980 | 0.0980 |
| -8 | 0.0856 | 0.0928 | 0.0976 | 0.0403 | 0.0508 | 0.0494 |
| -6 | 0.0635 | 0.0697 | 0.0733 | 0.0167 | 0.0272 | 0.0249 |
| -4 | 0.0437 | 0.0464 | 0.0489 | -0.0040 | 0.0043 | 0.0003 |
| -2 | 0.0237 | 0.0232 | 0.0245 | -0.0236 | -0.0179 | -0.0242 |
| 0 | 0.0039 | -0.0000 | 0.0000 | -0.0432 | -0.0395 | -0.0489 |
| 2 | -0.0181 | -0.0232 | -0.0245 | -0.0619 | -0.0606 | -0.0734 |
| 4 | -0.0398 | -0.0464 | -0.0489 | -0.0805 | -0.0869 * | -0.0980 |
| 6 | -0.0604 | -0.0698 * | -0.0733 | -0.0984 | -0.1010 * | -0.1224 |
| 8 | -0.0793 | -0.0929 * | -0.0976 | -0.1165 | -0.1196 * | -0.1467 |
| 12 | -0.1143 | -0.1353 * | -0.1458 | -0.1508 | -0.1502 * | -0.1948 |
| 16 | -0.1502 | -0.1686 | -0.1933 | -0.1835 | -0.1816 * | -0.2421 |
| 20 | -0.1845 | -0.2005 * | -0.2398 | -0.2137 | -0.2080 * | -0.2881 |
| 24 | - | -0.2000 * | -0.2852 | - | -0.2106 * | -0.3327 |

#### Tail 14 (figure 43)

| Elevator, deg | Measured, 0 | Section, 0 | Lattice, 0 | Measured, 10 | Section, 10 | Lattice, 10 |
|---|---|---|---|---|---|---|
| -24 | 0.2895 | 0.2561 | 0.2651 | 0.2130 | 0.2208 | 0.2023 |
| -20 | 0.2394 | 0.2224 | 0.2230 | 0.1567 | 0.1747 | 0.1598 |
| -16 | 0.1687 | 0.1845 | 0.1797 | 0.1049 | 0.1264 | 0.1162 |
| -12 | 0.1186 | 0.1401 | 0.1355 | 0.0616 | 0.0778 | 0.0718 |
| -8 | 0.0724 | 0.0936 | 0.0907 | 0.0229 | 0.0300 | 0.0266 |
| -6 | 0.0516 | 0.0702 | 0.0681 | 0.0034 | 0.0067 | 0.0039 |
| -4 | 0.0321 | 0.0467 | 0.0455 | -0.0161 | -0.0161 | -0.0190 |
| -2 | 0.0130 | 0.0233 | 0.0228 | -0.0363 | -0.0381 | -0.0419 |
| 0 | -0.0056 | -0.0000 | 0.0000 | -0.0585 | -0.0596 | -0.0648 |
| 2 | -0.0248 | -0.0375 * | -0.0228 | -0.0812 | -0.0822 * | -0.0877 |
| 4 | -0.0464 | -0.0669 * | -0.0455 | -0.1069 | -0.1113 * | -0.1106 |
| 6 | -0.0691 | -0.0812 * | -0.0681 | -0.1355 | -0.1235 * | -0.1334 |
| 8 | -0.0941 | -0.0956 * | -0.0907 | -0.1652 | -0.1407 * | -0.1562 |
| 12 | -0.1545 | -0.1401 | -0.1355 | -0.2183 | -0.1698 * | -0.2012 |
| 16 | -0.2334 | -0.1846 | -0.1797 | -0.2601 | -0.1966 * | -0.2454 |
| 20 | - | -0.2223 * | -0.2230 | - | -0.2151 * | -0.2886 |
| 24 | - | -0.2523 * | -0.2651 | - | -0.2409 * | -0.3306 |

## The limits

- The craft is a rectangle with the areas of the tail. The cut-out at the root of the elevator,
  the open gap and the real plan form are not in it. On tail 4 the plan form is far from a
  rectangle.
- The section is a fit of 12 ordinates. Between 0 and 5 % of the chord it is a call of the
  fit.
- A section with a sharp nose gives a number that is not a result. On tail 4 XFOIL fails at
  most points; the table has many empty cells (17 of 33) and short branches. The reading then
  uses borrowed cells and the end values of short branches, with a health line at each such
  step, and the build gives a note for the empty cells. Do not use such a value.
- XFOIL gives the section value of a closed, smooth section with attached flow. A gap, a stall
  of the flap and a separated flow are outside the tool. Its error grows with the trailing-edge
  angle.
- The section value is read with the lift coefficient of the lattice. The lattice has no viscous
  loss of flap lift, so on a flap it reads the table at a lift that is a little high.
  *Since 2026-12-08* it is read with the corrected lift of the lift factors (see "Check 3 since
  the lift factors").
- A reading outside the hinge branch takes the end value of the branch. The `*` marks of the
  curves show where; there the section value is not a result.
- The measured points have an uncertainty of about +-0.003 of reading. The report: "the
  experimental precision is, in most cases, unknown". The Reynolds numbers are low (2.6e5 to
  4.5e5).
- The steady captive solve has no unsteady part; the tunnel values are steady too.

## Make it again

- The record tables (slopes, offsets, whole curves):
  `PYTHONPATH=tests pixi run python -m validation.flap_hinge_tails` (about 30 s).
- The pin test: `pixi run pytest -m validation_slow tests/validation/test_flap_hinge_tails.py`
  (about 10 s).
- The tables: `hs.tables_needed(craft, solve, store=store)` of `flap_hinge_tails.craft(tail,
  "kept")`, `table_jobs.write_jobs`, then `pixi run -e tables make-tables <jobs file>` under a
  memory limit.

These lines of the record come from scripts outside the repository. They are not reproducible
from the repository alone; the scripts and their outputs are in
`~/claude-scratch/2026-12-06/tails-task6/` (a scratch folder of the build, not kept for ever):

- the mesh lines (4 rings on tail 13, 32 rings, 48 strips): `mesh4.py`, `mesh.py`;
- the window of -4 to +4 deg and the drawn chord of tails 13 and 14: `sens.py`;
- the first two table builds (tail 4 two times, tails 11, 13, 14 one time) and their counts:
  `jobs.py`, `make_tables_1.log` to `make_tables_3.log`, the store `store/`; the build of now,
  with the third table of tail 4 and its slopes: `~/claude-scratch/2026-12-06/tails-wave-b/`
  (`jobs.py`, `make_tables.log`, `store/`, `measure.py`);
- the boundary-layer failure of tail 4 (one sweep through the XFOIL runner of the script):
  `sweep1.py`, `xf4.txt`;
- the readings of the figures: `digit/` (`read3.py`, the calibrations `f33.json` to `f43.json`,
  the overlays `*_final.png`) and the page images `pages/`.
