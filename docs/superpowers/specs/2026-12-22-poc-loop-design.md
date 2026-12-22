# The POC in the direct loop (project 3)

Date: 2026-12-22. State: approved by Denis on 2026-12-22. Plan:
`docs/superpowers/plans/2026-12-22-poc-loop.md`.

This is the design that section 9 of `2026-12-20-minipoc-poc-loop-design.md` (the "loop
design") announced. Project 1 put the MiniPOC in the direct loop. Project 2 built the full POC
craft in HS (`2026-12-21-poc-craft-design.md`, record `docs/validation/poc_craft.md`). Project 3
flies that craft with the FS2 POC controller.

Names: HS is this repository. FS2 is fcs-sandbox2, branch `hs3-contract`, in
`~/claude-scratch/2026-12-17/controller/fcs-sandbox2` (head `8b0356e8`). `fv/` is
`packages/fcs-vessels/src/fcs_vessels/`; `fa/` is `packages/fcs-apps/src/fcs_apps/`.

## 1. Intent

The FS2 POC controller flies the HS POC craft through the plant topics, with no fcs-sim in the
loop: first in lockstep, then in real time. The first flight is at 25 kt with the hull base line
1.0 m above calm water, with the strategy `lqi` (decision 6 of 2026-12-20).

Why: HS replaces fcs-sim as the plant for controller work on the real boats. The POC is the
boat that matters; the MiniPOC was the first proof of the method.

Goals:

1. The FS2 POC model is made again on the HS POC craft by the method of project 1: a second set
   of values, an HS identification record, a comparison, then a fit.
2. `lqi` holds the craft at 25 kt and 1.0 m for 60 s in lockstep and in real time.
3. The MiniPOC, the SiFly and the fcs-sim POC stay as they are (their records and results do
   not move).

Not in this project: `mpc` and `mpc_lqi` on the HS plant, turns, a flight in a sea, the sensors
path, the Gomboc rate limits, a hull force, the firmware contract.

A failure, even if the flights pass: a value of the fcs-sim POC that moved; a tolerance made
wider to pass; an FS2 number used as a reference for HS.

## 2. Decisions of Denis

Of 2026-12-20 (loop design section 2 and 9): HS is the truth for the craft; POC beam C at
Gomboc 4be11b2, 30 t, CG z 1.141 m; the lags first; first flight at 25 kt and 1.0 m; `lqi`
first.

Of 2026-12-22 (his "ok" to five questions):

- **Q1, reference point.** The origin of the FS2 POC model stays at Gomboc (6.495, 0, 1.72875)
  as a plain reference point. The HS controller point moves to it. The HS centre of gravity is
  a value of the HS set.
- **Q2, fit points.** The fit uses the full FS2 grid: 20, 25, 30 kt at 0.6, 0.8, 1.0, 1.2,
  1.4 m. The HS record script gets a heights option.
- **Q3, FS2 structure.** The vessel-neutral part of `fv/minipoc/identify_hs.py` is lifted into
  the shared identification package. Guard: the MiniPOC `hs_*` results stay equal.
- **Q4, gate limits.** The height band 0.05 m and the pitch band 1 deg of the loop gate stay as
  the pass limits of the steady POC flight. Both have no source.
- **Q5, CG x.** The HS centre of gravity keeps x 6.518 m (`Parameters.bic`).

## 3. Facts that the design stands on

Sources: the recon reports `~/claude-scratch/2026-12-22/poc-loop/recon/hs-loop-facts.md` and
`fs2-poc-facts.md` (each fact with its file and line), and the measures of
`~/claude-scratch/2026-12-22/poc-loop/measure/RESULTS.md`. An FS2 number is "what FS2 has"; none
is a reference.

### 3.1 The two sides today

- **One frame.** FS2 and HS use the Gomboc frame: x forward from the transom, y to port, z up
  from the base line. The centre of gravity differs because Gomboc changed it: `CGPosZ` is
  1.72875 m at 552c86f (the FS2 commit) and 1.1411744 m at 4be11b2 (the HS commit). For x,
  FS2 took 6.495 m from `DesignCondition.bic`; HS took 6.518 m from `Parameters.bic`.
- **Flight height.** In FS2 the flight height is the base line above calm water
  (`fv/poc/physical.py:102`), and the model origin is `flight height + 1.72875 m`
  (`physical.py:112-114`): 2.72875 m at 1.0 m. The HS run file pins the body origin (the base
  line at pitch 0) at 1.0 m. The two are the same condition.
- **The FS2 POC model.** Origin at the FS2 centre of gravity (`to_body`, `physical.py:29-33`;
  `rom.py:351` has `cg=(0, 0, 0)`). 21 states, 8 controls. Setpoints `height` (default
  2.72875 m, range 2.32875 to 3.12875 m), `pitch` (0, +-2 deg), `speed` (20 to 30 kt),
  `turn_rate` (+-16 deg/s); they are one set for all plans. Period 0.05 s.
- **Strategies.** `mpc` (the default), `lqi`, `mpc_lqi`. `lqi` is designed on 40 trims: 18 to
  32 kt in steps of 2 kt by turn rates -8 to 8 deg/s in steps of 4 deg/s, at pitch 0 and
  flight height 1.0 m (`fv/poc/control.py:238-246`). `mpc` on an HS plant needs two changes
  that project 1 left out (`MpcStrategy` does not pass `interval`; the node does not call
  `strategy.close()`).
- **The FS2 fit.** `fv/poc/identify.py` fits 12 coefficients to the fcs-sim plant at 3 speeds
  by 5 heights (15 trims), with known gaps by (knots, height).
- **The FS2 POC code has none of the project 1 changes.** No record of values (`rom.craft` has
  no values, `Trims` builds its own craft, `mpc_bounds` reads module constants, `lqi_spec` calls
  `Trims()`), no `poc/hs.py`, no HS identification, no `hs_*` results, no `hs=` part, no `poc`
  console script.
- **Vessel-neutral in FS2 after project 1:** `HsPlant`, `PlantLink`, `Plan.hs`, the node,
  `inspection --hs`, `identification.fit`.
- **Names.** The HS POC control and state names are the HS MiniPOC names, so the maps of
  `fv/minipoc/hs.py:68-77` fit word for word.
- **The HS run file** `vessels/poc/plant.py`: period 0.05 s (5 steps of 0.01 s), trim at 25 kt,
  pitch 0, body origin 1.0 m, sides tied, yaw 0; 8 controls, 21 states; controller point at the
  HS centre of gravity.
- **The HS record script** `scripts/identification_record.py` has no vessel in its code. It
  takes the pins of the run-file trim and changes only the speed.
- **The HS loop gate** `ros/scripts/vessel_loop_gate.py` has the vessel only in its table
  `VESSELS` (`sifly`, `minipoc`). Its default strategy is `tracking`.

### 3.2 FS2 against HS, where they differ

| Item | FS2 (fcs-sim set) | HS craft |
|---|---|---|
| Gomboc commit | 552c86f | 4be11b2 |
| Centre of gravity (Gomboc axes) | (6.495, 0, 1.72875) | (6.518, 0, 1.1411744) |
| Front foil file | `260706_elliptic_front_C.foil` | `260723_elliptic_front_C.foil` |
| Front foil y | 2.7918125 m | 2.78382 m |
| Aft y | 2.8618125 m | 2.8615005 m |
| Flap travel | -10 to 15 deg | -9 to 15 deg |
| Yaw travel | +-15 deg | +-35 deg |
| Yaw axis | down | up |
| Joint order | rake carries yaw | yaw carries rake |
| Propeller diameter | 0.558 m | 0.55 m |
| Propeller curve | K_T quadratic fit of `propCFD.pz.csv`, no K_Q | K_T and K_Q curve converted from `propCFD.pz.csv` |
| Shaft limit | 29.1667 rev/s | 29.17 rev/s |
| Shaft ramp | 5 rev/s2 (assumed) | none |
| Gravity | 9.81 | 9.80665 |
| Pods | added mass with a Coriolis term | drag-only pod |
| Hull | hull tables in the plant | no hull force |
| Trim at 25 kt, 1.0 m | flap 0.532 deg, rake 0.907 deg, shaft 23.070 rev/s (fcs-sim plant) | flap 1.216 deg, rake 0.434 deg, shaft 23.247 rev/s |

The same in both: mass 30 000 kg, the gyradii, the aft foil file (the same bytes), the rake
travel -4 to 10 deg, the lags 0.1 s (servos) and 1.0 s (shafts), the wake fraction 0.02, the
propeller position, the density 1025.

### 3.3 Measured on 2026-12-22 (HS `main` 3b3efd77, scratch copies, no repository change)

- The HS record script runs on the POC with no change, with the controller point at body
  (6.495, 0, -1.72875). All 15 trims of the FS2 grid solve with no stop. A call of 3 trims
  takes 186 to 194 s.
- The health lines of the 15 trims and linearizations are of the kinds that
  `hs.plant.findings_of` accepts today: the three build-note kinds, `wake_on_plane`, and
  `jacobian_spread` (0 to 11 lines for each linearization; 11 at 20 kt and 0.8 m).
- Largest flap of the grid: 8.273 deg at 20 kt and 1.4 m (limit 15 deg).
- The POC run file in the plant node, real time, 60 s, calm water, with the trim controller:
  0 late steps of 6067; step mean 6.550 ms, worst 7.077 ms, of the 10 ms period. This is the
  first run of the POC in the node. No FS2 node was in that run.

## 4. Approaches

For the reference point (Q1):

- **A (chosen).** The FS2 origin stays; the HS controller point moves to it; the HS centre of
  gravity is a value. This is the way of the MiniPOC. The height setpoint and its range keep
  one meaning for the fcs-sim plans and the HS plan. Cost: the text of the setpoint says
  "centre of gravity" and that is true for the fcs-sim set only.
- **B.** The FS2 origin moves to the HS centre of gravity. Then the hard-coded body positions,
  the buoyancy centres and the setpoints move, also for the fcs-sim plans, and the fcs-sim hull
  tables are pinned to the old origin. Not chosen.

For the FS2 values:

- **A second set of values (chosen)**, as in project 1. `fv/poc/physical.py` cannot change in
  place: the hull tables of the fcs-sim POC are pinned to the mass and to an origin that follows
  the centre of gravity, and each POC result has the stamp of that plant.
- A new vessel "poc_hs". Not chosen: it is the POC, with the model of its HS plant.

For the fit points (Q2) and the FS2 structure (Q3): see section 2.

## 5. Design

### 5.1 FS2: the POC code takes a set of values

The twin of the project 1 change, on the POC:

- `fv/poc/physical.py` gets a `Values` record and the record `FCS_SIM` made from the module
  constants. It holds each value that the model reads as a number and that differs between the
  two crafts: mass, centre of gravity (body axes from the model origin), inertia, travel of
  each servo kind, shaft limits, shaft ramp (or none), propeller diameter, wake fraction. The
  builder adds a field when the model reads one more such number (3.2 is the list to check).
- The model origin gets a name of its own. It is the point Gomboc (6.495, 0, 1.72875).
  `to_body` and `origin_height` use this point. The centre of gravity of `FCS_SIM` is
  (0, 0, 0) from it. No number of the fcs-sim set changes.
- `rom.craft(values)`, `servos`, `shafts`, the propellers and `Trims` take the values or a
  build. `control.mpc_bounds` reads the travel and the shaft limits of the build.
  `control.lqi_spec` takes the trims of the build. `identify` passes the values through.
- The text of the `height` setpoint becomes true for the two sets: the height of the model
  origin above calm water (the centre of gravity of the fcs-sim set).

Guard. The digests of `records/results/` do not prove this change: they are digests of the
stored files, and a change of code writes no file. So the guard has three parts:

- For each task: the result key `rom` of the POC is fresh (`refresh --check`, the cheap key),
  and the POC tests that were green stay green with no change of a value.
- In the diff: no module constant of `physical.py` changes, and the files of the fcs-sim side
  (`cad/`, `plant.py`, `survey.py`, `surfaces.py`, `hull_validation.py`) have no change of a
  value. The reviewer of the task checks this.
- One time, at the end: the full `refresh poc --check` (it builds the fcs-sim plant; a heavy
  job, under the memory limit). If it cannot run on this machine, the builder reports this with
  the cause, and it is an open point for Denis.

`records/results/poc.json` gets the five new `hs_*` entries of 5.5, and its `names` text
changes with them, on purpose (as for the MiniPOC in project 1).

### 5.2 FS2: the neutral part of the HS identification moves to the shared package

`fv/minipoc/identify_hs.py` (550 lines) reads the HS record, checks it, makes the samples,
compares, fits and stamps. The part that has no MiniPOC content moves to
`fv/identification/` (the module name is the builder's call): the schema and the record checks,
the map of the record columns to the labels with the control scale, the rigid-mass check, the
hydrostatics from the record, the spread bounds and the held-out entries, the comparison table,
the trim comparison, the sign check, the provenance stamp, the run and the write. A vessel gives
it: its labels, targets and weights, its trims, its model function, its set of values, its
control map and scale, its origin, its known gaps, and its list of sign checks (which control,
which rows). The MiniPOC keeps its list (flap and rake, rows Z and M), so the `signs` block of
its `hs_comparison` does not change. The shared part writes no new key for the MiniPOC.

The shared part takes one record or more. One record holds one height (5.4). A trim is known by
its speed and its height.

The MiniPOC moves to the shared part in the same commit. No copy of the old code stays.

Guard: the five MiniPOC `hs_*` results are made again and are equal (their digests in
`records/results/minipoc.json` do not change), and `test_minipoc_identify_hs.py` passes with no
change of a value.

### 5.3 FS2: the HS set of the POC

A new `fv/poc/hs.py`, as `fv/minipoc/hs.py`:

- `HS_VALUES`, each value with its HS and Gomboc source in a comment:
  - mass 30 000 kg; inertia from the same gyradii;
  - centre of gravity (0.023, 0, 0.5875756) m in FS2 body axes from the model origin (Gomboc
    (6.518, 0, 1.1411744); the centre of gravity is below the origin);
  - travel: flap -9 to 15 deg, rake -4 to 10 deg, yaw +-35 deg;
  - shaft limits 0 to 29.17 rev/s; shaft lag 1.0 s; no ramp;
  - propeller diameter 0.55 m; wake fraction 0.02. The K_T points come from the same file
    `propCFD.pz.csv` in both; the builder checks that the K_T points of the HS curve file are
    those of the FS2 asset. If they are, the K_T fit stays. If they are not, the same
    least-squares form is fitted to the HS points.
- `HS_ORIGIN_M` = (6.495, 0, -1.72875), HS body axes (forward, starboard, down).
- `HS_CONTROLS`, `HS_FEEDBACK`: the maps of the MiniPOC (the names are equal).
- `HS_SCALE`: -1 for `yaw_P` and `yaw_S`. Rake +1 (the two axes map to the same body axis).
  Flap +1 is not proven by a file; the sign check of the fit proves or refuses it (5.5).
- The sign checks of the POC: flap and rake in the rows Z and M (as the MiniPOC), and yaw in
  the rows Y and N.
- `craft()` and `trims()` of the HS set, with the coefficients of the `hs_*` results.

The yaw sign of the FS2 model stays (the link has the scale). The joint order stays; it is a
stated difference.

Stated gaps of the HS set (each is written in the record of 5.8):

- The terms that the fit does not touch stay measurements of the fcs-sim plant on the July foil
  file: the spans, chords and surface geometry of `rom_definition.py`, the section drags, the
  hinge position, the added mass, the side and control slopes, the wash, the strip wash, the
  antisymmetric ratios, the Theodorsen constants, the pod drag.
- The lateral place of the foils (8.0 mm for the front foil, 0.3 mm for the aft foil), when
  the model does not read it as one number.
- Gravity 9.81 against 9.80665 (100.5 N on 30 t), as in project 1, unless the environment is
  one value of the build.
- The Coriolis term of the added mass of the pods (FS2 has it, HS has none).
- The Gomboc rate limit of +-10 deg/s: no side has it.

### 5.4 HS: the run file, the record script, the gate

**Run file** `vessels/poc/plant.py`: `controller_point_m` becomes (6.495, 0, -1.72875), with
its origin in a comment (the origin of the FS2 POC model, Gomboc (6.495, 0, 1.72875)). The trim
does not change. The tests of `tests/vessels/test_poc_plant.py` that pin the point at the centre
of gravity change on purpose.

**Record script** `scripts/identification_record.py` gets a heights option: heights of the body
origin, in m; the default is the height of the run-file trim. Fixed:

- The schema `hs-identification-record/1` does not change. One record holds one height.
- A record made with no heights option is bit-equal to a record made today (the MiniPOC record
  does not move).
- With more than one height the script writes one record for each height and builds the
  simulator one time.

The form of the option and of the file names is the builder's call. The text of
`hs.plant.findings_of` that says "made from MiniPOC trims" names the POC grid too; its list of
accepted kinds does not change (3.3). The script gets one test on the POC with one trim; if it
adds more than 60 s to `test-all`, it goes to the reference tier.

**The POC record** is made on a clean tree at the 15 points, with the FS2 speeds as exact
numbers (20, 25, 30 times 0.514444 m/s; the FS2 check compares speeds with `==`). It is copied
to the FS2 assets with its digest.

**Loop gate** `ros/scripts/vessel_loop_gate.py`: `VESSELS` gets `poc` (run file
`vessels/poc/plant.py`, FS2 console script `poc`, node name `fcs_poc_controller`, no contract
part, no raise entry). With `--vessel poc` and no `--strategy`, the gate must not start
`tracking` (the POC has none): each vessel names its strategies, and the first is the default.
`tracking` stays first for the SiFly and the MiniPOC (their defaults do not change); the POC
has `lqi` only.
`BAND_M` 0.05 m and `PITCH_BAND_DEG` 1 deg stay (Q4), with the words "no source". The gate
gives the controller the height of the controller point at the run-file trim (2.72875 m) and
puts its band on that point, as for the MiniPOC.

The launch files and the plant node need no change.

### 5.5 FS2: the POC fit to the HS record

A thin `fv/poc/identify_hs.py` on the shared part of 5.2, with the POC labels, targets, weights
and the (speed, height) trims of `fv/poc/identify.py`:

1. It checks the records (schema, point, density, speeds, heights, pitch 0, roll 0, tied
   commands, yaw 0, no health line that is a stop, rigid mass equal to the mass matrix of
   `HS_VALUES`).
2. It compares the model with `HS_VALUES` and the coefficients of 2026-11-22 with the records,
   and keeps the table as a result.
3. It fits the same 12 coefficients and writes them as the coefficients of the HS set, with a
   stamp that names the HS records (digests, HS commit, craft file, run file).
4. An entry whose spread bound is above one fit tolerance is held out of the fit and listed
   (the method of project 1). An entry that the model cannot reach goes to the known gaps of
   the HS set, by (knots, height). No tolerance is made wider to pass.
5. The hydrostatics of the HS set come from the buoyancy of the records.

Results: `hs_comparison`, `hs_coefficients`, `hs_lateral`, `hs_hydrostatics`,
`hs_identify_record` in `fv/poc/results/`, with registry rows and digests.

The builder stops and reports to Denis, with no ruling, if:

- the terms of HS and of the model cannot be put in the same form;
- the sign check refuses a control sign (flap +1, rake +1, yaw -1);
- the fit gives a trim of the HS model at 25 kt and 1.0 m that is not inside the bounds.

### 5.6 FS2: the `hs=` part of the POC, the console script

`fa/compositions/poc.py` gets `hs=HsPlant(...)`: the model of the HS set, `controls`,
`feedback`, `origin_m`, `scale` of 5.3, `strategies=("lqi",)`, `trim` = the level trim command
of the HS model. `lqi` gets a `Plan.hs`: the same strategy built on the HS model. The setpoints
and their ranges do not change. The default strategy stays `mpc`; the node on the HS plant
starts with `strategy:=lqi`.

The LQI grid of the HS plan: the 40 points of the FS2 grid on the HS model. A point is good
when its trim solves, the trim is inside the travel and the shaft limits of the HS set (the
trim solver does not check them), and the schedule accepts the point (pycontrol refuses a
scheduled closed loop that is not stable). If a point is not good, the grid of the HS plan is
the largest rectangle of the FS2 grid in which all points are good; it must hold 20 to 30 kt
and the turn rate 0. If it does not, the builder stops and reports. The rectangle and the
points left out are in the record, each with its cause.

A console script `poc` beside `minipoc` and `sifly`; node name `fcs_poc_controller`. The three
tests that use `poc` as the vessel with no HS plant (`test_controller_plant.py:499` and
`:531-535`, `test_inspection.py:109`) take a composition with no `hs=` part that the builder
names. The README of the node gets a section "The POC on the HS plant topics".

### 5.7 Acceptance

Before any change, the lockstep direct gates of the SiFly and of the MiniPOC are flown one time
and their records kept (the "before" set).

Each line is flown and written to the record with its numbers. Heights are of the reference
point and are also given for the body origin (the base line).

1. Lockstep, calm water, 60 s, `lqi`, 25 kt, 1.0 m: the gate holds. The reference point stays
   within 0.05 m of 2.72875 m and the pitch within 1 deg; each step has its true state; 0
   refused commands in the measured epoch.
2. Two lockstep flights with the same inputs give the same record (the compare of the gate).
3. Real time, calm water, 60 s, `lqi`: the same band. The count of late steps and the step
   times are reported; no pass limit.
4. A height step of +0.2 m and a speed step of +2 kt at 20 s (setpoints as parameters), each in
   a flight of its own: reported, with no pass limit (no source for a limit).
5. The lockstep gates of the SiFly and of the MiniPOC give the records of the "before" set.
6. The comparison table and the fit record of 5.5 are in the FS2 results. The MiniPOC `hs_*`
   digests and the fcs-sim POC digests did not change.
7. The FS2 tiers that ran green before run green after. The HS tiers `test-all` and `test-ros`
   run one time, on the final tree.

### 5.8 The record

`docs/validation/poc_loop.md` in HS, in the form of `minipoc_loop.md`: the flights with their
numbers, the comparison and the fit (cost before and after, entries beyond tolerance, entries
held out, known gaps), the trim of the HS model against the HS trim, the LQI grid, the stated
gaps, the rulings of the builder with their cost if wrong, the open points. It gives the
commands to watch a POC flight in the desk.

### 5.9 What is left to the builder

Names of the new files, modules and functions; the fields of `Values` beyond the list of 5.1;
the form of the heights option; how the shared identification part takes the content of a
vessel; the order of the tasks. Each ruling goes to the ledger with its cost if wrong.

## 6. Constraints

- FS2 changes only on the branch `hs3-contract` in
  `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`. `~/chGit/fcs-sandbox2`, pycontrol,
  fcs-webgui and `~/chGit/poc_sim` are not touched. `fcs_interfaces` does not change.
- HS work on a branch in a worktree under `~/claude-scratch/`. Body FSD in the HS core. No new
  physics: the record is the trim and the linearization that exist; the reference point is
  kinematics.
- A number with no origin has the words "no source". No value of the fcs-sandbox2 validation
  and no fcs-sim number is a reference for HS.
- One heavy job at a time, under a memory limit; the GPU budget of the machine. Focused tests
  and a guard set for each task; the whole tiers one time, at the end.
- Nothing is merged or pushed without the word of Denis.

## 7. Risks

- **The fit can leave large gaps.** The trims of the two plants differ (flap 0.53 against
  1.22 deg at 25 kt), and the terms that the fit does not touch come from the July foil on
  fcs-sim. The comparison of 5.5 shows the cost before a flight.
- **Entries held out.** The linearizations have up to 11 spread lines. A copy of the FS2 rule
  on the 15 measured records (the check of 2026-12-22, not the FS2 code) finds no target entry
  with a spread bound above one fit tolerance (largest 0.34). The FS2 code confirms or corrects
  this. The lateral rows fitted worse than the others on the MiniPOC.
- **The LQI grid at its low end.** The HS trim flap is 10.8 deg at 18 kt (4.2 deg from the
  stop), and a turn needs more. Section 5.6 says what the builder does.
- **Yaw travel +-35 deg** in the bounds of the HS set, against +-15 deg in the design of the
  FS2 weights. `lqi` at turn rate 0 uses little yaw; not measured.
- **Real time.** The margin was 2.9 ms of 10 ms with the trim controller and a free GPU. The
  FS2 node runs on the CPU beside the plant. Late steps are reported, not a pass line.
- **Build time of the HS POC model** with a 40-trim grid: not measured (MiniPOC 0.54 s).
- **The lift of 5.2 touches code that flew.** Its guard is the equal MiniPOC results and the
  MiniPOC gate of acceptance line 5.

## 8. Open after project 3

`mpc` and `mpc_lqi` on the HS plant; turns and the low end of the speed range; the two points at
35 kt (`poc_craft.md` 11.5); a flight in a sea; the sensors path; the Gomboc rate limits; a hull
force; when fcs-sim loses its POC plant (the old set of values goes with it); the terms of the
model that are still measurements of fcs-sim.
