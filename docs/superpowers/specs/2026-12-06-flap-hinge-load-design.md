# The flap hinge load: the moment of the water about the hinge of a flap

Date: 2026-12-06. State: approved by Denis ("ok", 2026-12-06); the plan and its bands too. It adds to the simulator design
`2026-11-19-simulator-design.md` (19.34 "The joint load", 19.36 "The section tables" and "The
section drag of a strip"). A throw-away spike gave the facts on the tools; its files are in
`~/claude-scratch/2026-12-06/cmplxfoil-spike/`.

## Why

Denis, 2026-12-06: "my goal is to include hydrolics actuator model for poc, as flap control has
long line"; then: "ok we will do later, for now what we need to add is flap hinge load"; then:
"we had validation work in fcs-sanbox2"; then: "design with xfoil, aerosanbox wrapper was not
perfect i think".

An actuator model needs the load on the flap. Today a joint has a load output and a flap has
none (19.34: "A flap has no joint load in this design").

## Goals

- For each flap, each step of a flight gives the moment of the water about the hinge axis, in
  N m.
- The value has a viscous source that was compared with measurements.
- A second value, from the lattice only, is given beside it as a check.

Not goals (each is a later design or no design):

- The actuator model, the hydraulics, a flap that moves under its load.
- The unsteady part of the hinge moment (the lag state of `hariharan1996`). The value of this
  design is quasi-steady.
- XFOIL as the source of the lift and the drag. They stay on NeuralFoil.
- The mass, the weight and the inertia of a flap: a flap has no mass in the craft.
- The POC craft file. The MiniPOC has two flaps on its front foil; it is the craft of the tests.

What must not happen:

- A hinge value that was extrapolated, or a hole of the tool that was filled with no record.
- A factor that scales the hinge moment and has no name in the solve.
- A window on the screen of a person, from a test or from the table script.
- A change of a number that exists today (lift, drag, trim, joint load).

## What exists

- The two engines compute the force of each ring. The layout knows the hinge point and the hinge
  axis of each flap (`solver/layout.py`, `_hinge`); the axis has the sign for which a positive
  flap angle moves the trailing edge toward the lower side.
- The section tables (19.36): one table for each section shape; for each transition setting
  (free, tripped), flap angle, Reynolds number and incidence it holds `cl`, `cd`, `cm` and the
  confidence of NeuralFoil (`definition/section_table.py`, `SectionTable`). The script
  `scripts/make_tables.py` makes them in the pixi environment `tables`; the store keeps them
  (`solver/table_jobs.py`).
- The section drag of a strip (19.36) reads its table with the lift coefficient that the strip
  has in the lattice, `c_l = 2 Gamma / (|V| c)`, with the Reynolds number and the flap angle.
- The outputs of a step give the load of a joint (`Outputs.joint_load_of`, `JointLoad`).
- `fcs-sandbox2` had a hinge moment (`docs/validation/hinge_moment.qmd`): the pressure on the
  flap from the boundary-layer edge velocity of NeuralFoil, as a table. Its checks: the slope
  with the flap angle within 7 % of Toll (4 cases); the slope with the incidence within 20 % for
  3 of 4 cases; 3 of 4 tails of `silverstein1940` within 21 %. Its stated weak point: the slope
  with the incidence changed from -0.12 to -0.68 per radian between the model sizes of
  NeuralFoil.
- `fcs-sandbox2` did not use the XFOIL wrapper of aerosandbox ("buggy (no output file)"). It
  drove the program itself (`fcs_sim/polars/polar.py`, `run_xfoil`), with no hinge moment.

## What the spike measured (2026-12-06)

The case: NACA 0009, a flap of 20 % of the chord, Reynolds number 1.43e6, the flap turned in
the coordinates as the table script does. The measured values of Toll are those that
`fcs-sandbox2` digitised from `grumman1965`; the plan reads them again in the corpus.

| Slope of the hinge moment (by the flap chord squared, for each degree) | Toll | XFOIL free | XFOIL tripped | CMPLXFOIL free, our integral |
|---|---|---|---|---|
| With the flap angle | -0.0112 | -0.0142 (1.27) | -0.0124 (1.10) | -0.0137 |
| With the incidence | -0.0045 | -0.0006 (0.14) | -0.0052 (1.16) | -0.0007 |

- XFOIL 6.99 (the Ubuntu package, `/usr/bin/xfoil`) gives the hinge moment: `FNEW x y` sets the
  hinge, `FMOM` prints `Hinge moment/span = <value> x 1/2 rho V2 c2` with 6 decimals. The value
  is positive for a moment that moves the trailing edge UP (measured: +0.001134 for a flap
  2 degrees down). `HINC` adds a column to the polar file, but with 5 decimals only.
- The tripped setting (transition at 5 % of the chord) is within 16 % of Toll on the two
  slopes. The free setting (`n_crit` 9) gives a slope with the incidence that is 7 times
  smaller. So for this number the state of the boundary layer matters more than the tool.
- This XFOIL stops when it has no screen. With graphics off (`PLOP`, `G F`) it stops with a
  floating-point error at the first operating point, also on a plain NACA 0009. With graphics
  on and no display it stops ("Cannot open display"). The cause of the first stop: the Ubuntu
  build traps floating-point exceptions (its `main` calls `_gfortran_set_fpe`), and a path
  with graphics off raises one.
- With the trap off it runs with no screen. A library of one empty C function,
  `void _gfortran_set_fpe(int)`, loaded with `LD_PRELOAD`, takes the place of that call. With
  it, with graphics off and with no `DISPLAY`, the 12 values of this case (free and tripped)
  are equal, digit by digit, to the values of a run on the screen of Denis. 8 processes with
  12 points took 0.35 s; one sweep of 21 incidences took 2.0 s.
- `xvfb` is not on the machine and Denis cannot install it (2026-12-06: "i can't do xvfb, do
  without").
- CMPLXFOIL (XFOIL as a Python module, conda-forge, GPL-2.0-or-later): version 2.1.2 does not
  load on Python 3.12, 3.13 and 3.14 (the solver is not in the library). Version 2.1.1 on Python
  3.11 runs with no screen. It has no hinge moment; our integral of its viscous pressure over
  the flap is within 3 % of XFOIL on the flap slope. The lift from that pressure was 12 % below
  the lift of CMPLXFOIL itself in one case; the cause is not found. (This is not a difference
  between XFOIL and NeuralFoil; that one is not measured yet.)

## Approaches

- A. The lattice sum only: the moment of the ring forces behind the hinge. Small work. It has
  no viscosity, and at the ring counts of a flight a flap is one or two ring rows, so the arm
  of the load comes from the mesh. `ames1941`: "Experiments have, however, failed to check the
  theory, especially in the case of hinge-moment coefficients of small-chord flaps." Not taken
  as the value; kept as the check.
- B. The route of `fcs-sandbox2`: the pressure from the edge velocity of NeuralFoil. No new
  tool. Not taken: its weak point is the fit (above).
- C (taken, the choice of Denis). A hinge-moment value in the section tables, made by XFOIL,
  read by each strip of a flap as the drag is read.
- D. As C with CMPLXFOIL in place of the XFOIL program. It needs no screen and pixi can lock
  it. Not taken now: the build that works is an old one, the value is our integral, and one
  difference is not explained. It is the way back if the system program becomes a problem.

## The design

### The hinge value of a section table

- Which tables: each table with a hinge, as today. The table job of a section that a flap
  covers has the hinge of that flap (`table_jobs`; `SectionTable.hinge_x_over_c`), and two
  hinge places on one section are refused (ruling F11 of 19.36). So each such table of each
  craft is made again with XFOIL: for the saved craft these are the tables of the front foil of
  the MiniPOC, of the elevator section of the kitefoil and of the flap section of the guide
  boat.
- A table with a hinge gets two arrays more, each `(2, F, R, A)` as `cl`:
  - `ch`: the hinge-moment coefficient about the hinge of the table, made non-dimensional with
    `1/2 rho V^2 c^2` (`c`: the chord of the section, as XFOIL does). Its sign is the sign of
    `hs`: positive for a moment in the direction of a positive flap angle (trailing edge toward
    the lower side). So `ch` is minus the value that XFOIL prints. A test pins the sign.
  - `ch_cl`: the lift coefficient of XFOIL at the same point.
  A table with no hinge has none of the two. The table also keeps the text of the hinge tool
  (name, version, settings) and the count of the holes that were filled.
- The script makes the two arrays with XFOIL, on the axes of the table (flap angle, Reynolds
  number, incidence) and for the two settings of the table (free: `n_crit` of the table;
  tripped: `XTR` at `trip_x_over_c` on the two sides).
- The geometry: the same coordinates that the script gives to NeuralFoil for that flap angle
  (the aft part turned about the hinge). The hinge point of `FNEW` is the point of that turn.
  So the lift, the drag and the hinge moment of a table are of one shape.
- The script drives the program itself: a command text on its input, the values read from the
  lines that `FMOM` and the operating point print. It does not use the wrapper of aerosandbox.
  The flap is not made with `GDES` of XFOIL.
- One process makes one sweep of the incidence at one flap angle, Reynolds number and setting.
  The sweep goes from the incidence nearest to zero outward, in the two directions, so that
  each point starts from a converged neighbour. Each process has a time limit.
- **Holes.** A point that does not converge is a hole. A hole between two converged points of
  its sweep gets the value on the line between them, in the incidence; the table counts them. A
  hole at an end of a sweep stays a hole: the table has no value there. Nothing is
  extrapolated. A sweep with too few converged points fails the job, and the message names the
  section, the flap angle, the Reynolds number and the setting. The least count is the plan's
  call.
- **No screen.** The script runs XFOIL with graphics off (`PLOP`, `G F`) and with no `DISPLAY`
  in its environment, so no window can open. It loads the one-function library (above) with
  `LD_PRELOAD`. The source of the library is in the repository beside the script; the script
  builds it with the C compiler of the system (`cc`) when it is not built. Without it the
  Ubuntu build stops; a build of XFOIL that does not trap does not need it and is not harmed
  by it.
- With the trap off, a fault of the arithmetic does not stop XFOIL. So the script takes a point
  only when XFOIL says that it converged and each value that it reads is a finite number.
- XFOIL (`xfoil`) and `cc` are programs of the system, not of pixi. When one is missing the
  script stops and names it. The table keeps the version that XFOIL prints. The script needs
  them only for a table with a hinge.
- A table file of the old form with a hinge is refused, and the message says how to make it
  again (no second reader). The kept tables of the store are made again, because the job has a
  new identity.
- **The check of the lift.** For each table the script records the largest difference between
  `ch_cl` and the `cl` of NeuralFoil. The build gives a note when it is above a limit; the
  limit is the plan's call.

### The hinge moment of a flap (each flow step, in the two engines)

For each strip of the flap, with the quantities of the section drag (19.36, steps 1 to 3: the
onset `V` with no induced velocity, the circulation `Gamma`, `c_l = 2 Gamma / (|V| c)`,
`Re = |V| c / nu`):

1. `c_h` from the table at `c_l`, `Re` and the flap angle. The branch is `ch` against `ch_cl`
   (the pair of one tool), between the least and the largest `ch_cl` of the converged points of
   that sweep. The reading is linear in the lift coefficient, in the logarithm of the Reynolds
   number and in the flap angle, as the drag.
2. `dM = 1/2 rho |V|^2 c^2 w c_h`, with `w` the width of the strip.
3. A strip between two sections with different shapes takes the two values and mixes them by
   its place along the span, as the drag.
4. The moment of the flap is the sum over its strips. It is about the hinge axis of the layout,
   positive in the direction of a positive flap angle.

The moment of a strip is a vector along the hinge line of that strip (between its two hinge
nodes). The sum takes its part along the hinge axis of the layout (the scalar product of the
two unit directions). For a straight hinge line this factor is 1.

The hinge branch and the drag branch each have their own ends, because their lift comes from
two tools. A lift coefficient outside the hinge branch takes the end value and gives a health
line of its own with the part, the flap and the strips, in one line for a march. The setting (free or tripped) is the
setting of the solve, as for the drag: the two values come from two solves.

No source for: the reading with the lift coefficient of the lattice (`alvarez2024a` gives it
for the drag); the onset in place of the local velocity; a strip with sweep. Each is a call of
this design, the same as for the section drag.

### The check value of the lattice

The sum, over the rings behind the hinge of the flap, of the moment about the hinge axis of
the force of each ring, at the point where the engine applies that force for the part wrench.
The two engines give it. Nothing reads it but the output; it has no viscous part.

### The output

`Outputs.flap_load_of(flap) -> FlapLoad`, beside `joint_load_of`, with the same rules (a flap
of the craft, an equal flap, or the flap as the craft file writes it; another object is
`UnknownKeys`; no step made is the error of `joint_load_of`).

- `FlapLoad.section_nm`: the moment from the tables, N m. None when the solve has no section
  tables.
- `FlapLoad.lattice_nm`: the check value, N m.

The two are positive in the direction of a positive flap angle: the moment of the water on the
flap. `joint_load_of` still refuses a flap, and its message names `flap_load_of`.

### What it costs

- One more table reading for the strips that have a flap, and one more sum in the loads. The
  plan measures the step time of the MiniPOC before and after; the result is in the report. It
  is not a gate, because the step is above its 4 ms today.
- The time to make a whole table with a hinge is not measured (one sweep of 21 incidences:
  2.0 s in the spike). The plan measures it first, and uses
  the cores of the machine for the sweeps. If the hinge tables of one craft take more than 10
  minutes on this machine, the plan reports it to Denis with the choices (fewer incidences or
  flap angles for the hinge value) before it goes on.

## Checks and exit

The plan measures each check first. Denis approves the bands with the plan; then they are hard.
A miss is reported to him. No band, tool or setting is changed to pass, and the plan does not
go to approach D or B without his word.

0. **The tool runs (the first task).** The runner of the script, with no screen, gives the 12
   values of the spike for the same case, digit by digit. If it does not, the build stops
   there.

1. **Nothing that exists changes.** Each number of the baseline that is not an identity of a
   table is equal bit by bit. A key of the baseline that holds a table identity changes only
   by its tool, with a ruling.
2. **The section value against measurements**: the cases of Toll in `grumman1965` (slope with
   the flap angle: NACA 0009 with flaps of 15, 20, 30 and 40 % of the chord; slope with the
   incidence: the cases that the source gives). The band is on the tripped setting. The free
   setting is recorded beside it with no band: its difference is a stated limit, not a fault.
   The plan reads each measured value in the corpus, not in `fcs-sandbox2`.
3. **The flap of a wing against measurements**: the four tails of `silverstein1940` that
   `fcs-sandbox2` used (aspect ratio 3.1 to 4.1), with the tripped setting. This checks the
   strip rule with the lattice. The craft of each tail is in the test code; the plan reads the
   plan form and the section in the corpus. A tail that the craft cannot describe (a balance,
   a cut-out) is left out, with the reason in the results.
4. **The check value against theory**: the lattice sum against the thin-airfoil value of
   `grumman1965` (3.3.4) at 4, 8, 16 and 32 rings. The error is written into the results; it
   has no band.
5. **The two engines** give the same `section_nm` and `lattice_nm` within the tolerance that
   the section drag has between them.
6. **The default tests need no XFOIL.** They read tables that the script made; the
   tables are test data. The test of the script itself has the mark `tables`.
7. The guide and the README say what the output is, its sign, its limits and how to make the
   tables.

## Limits (to state in the README)

- The value is quasi-steady. A fast flap motion has a lag and an added inertia of the water
  that the section value does not have.
- The free and the tripped setting differ by a factor of 7 on the slope with the incidence in
  the one case that was measured. The setting is a choice of the person.
- The error of XFOIL grows with the trailing-edge angle of the section. Measured, tripped: the
  four NACA 0009 flaps (11.9 degrees) are 6 to 16 % above Toll; the NACA 0015 (19.8 degrees) is
  2.1 times Toll on the slope with the incidence. The front foil of the MiniPOC has 6.4
  degrees; the front foil of the POC has 10.5 degrees at the edge and 17.9 degrees over the
  last 20 % of the chord (the plan has the numbers).
- The part of the hinge moment from the camber (incidence 0, flap 0) is the largest part on
  the sections of the MiniPOC and the POC, and no source has a measurement of it.
- A flap with a gap, and a flap with separated flow, are outside the tool.
- The lattice has no flap factor today, so its lift coefficient at a flap angle is a little
  high; the table is then read at a lift that is a little high. Estimate for the case of the
  spike: below 2 % of the hinge moment at 10 degrees.
- XFOIL prints the value with 6 decimals: a step of 1e-6 of `1/2 rho V^2 c^2`.
- XFOIL and the C compiler are not locked by pixi. The hinge values depend on the XFOIL of
  the machine (here 6.99 of Ubuntu).

## Changed during the build (2026-12-06; the plan and the ledger have the rulings)

- The hinge value is made with the tripped setting only (Denis: "could we always run triped? i
  thought for most hydrofoil in real condition ncrit was 0 to very low"). `ch` and `ch_cl` are
  `(F, R, A)`. A solve with the free setting reads the same value, with a build note. Where
  this file says "the two settings of the table" for the hinge value, read "the tripped
  setting".
- The hinge point of `FNEW` is on the camber line of the base section at the hinge place, for
  each flap angle, not "the point of that turn": aerosandbox turns the aft part about a point
  of the lower surface for a positive angle and of the upper surface for a negative angle.
- A sweep with too few converged points does not fail the job. It is an empty cell. A reading
  there uses the nearest cell of the flap axis that has values and gives the health line; the
  table counts its empty cells. (The elevator of the kitefoil at its 20 degree stop has cells
  with no converged point.)
- XFOIL has three faults that the script handles: it can print a `NaN` line without end (an
  output cap), it can hang with no output (killed after 3 s of silence), and its output on a
  pipe is block-buffered (`GFORTRAN_UNBUFFERED_ALL=1`). A direction of a sweep also stops
  after 3 points in a row that do not converge. Two builds of a table are equal bit by bit.
- The check of the lift is taken at the flap node nearest 0, incidence -5 to +5 degrees. At
  large flap angles the two tools differ by up to 0.75 in lift coefficient.

## Calls of this design (for Denis to check)

1. The strip reads the hinge value with the lift coefficient of the lattice, as the drag, and
   not with an incidence.
2. The hinge branch uses the lift of XFOIL, not the lift of NeuralFoil.
3. One geometry for the two tools: the coordinates of the table script, not the flap of XFOIL.
4. The value is the print of `FMOM`, not our integral of a pressure file.
5. XFOIL runs with its floating-point trap off, by a preloaded library of one function. The
   other way is our own build of XFOIL from its source; it is more work and not taken.
6. The output is on the outputs of a step only (as the joint load). No command and no studio
   view shows it in this design.
7. The check value of the lattice is in the two engines.
8. The bands of the checks are set in the plan from the measured values, on the tripped
   setting only. The free setting has no band.
9. The moment of a strip is taken along the hinge axis of the layout by a scalar product.
10. A miss of a band, or a runner that does not give the values of the spike, stops the
    build for your word.
11. More than 10 minutes for the hinge tables of one craft is reported before the build goes
    on.

## Left to the builder

The names inside the script and the engines; the form of the two arrays in the table file; the
least count of converged points of a sweep; the limit of the lift check; the time limit of a
process; how the sweeps use the cores; the test data tables and their size.
