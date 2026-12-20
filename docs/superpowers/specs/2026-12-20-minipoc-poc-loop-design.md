# The MiniPOC and the POC in the direct loop: design

Date: 2026-12-20. Status: APPROVED by Denis 2026-12-20 ("ok").

Denis, 2026-12-20: "do minipoc, and poc. poc probably need full geometry. for poc geometry it
may be good to check if the gomboc fcs-sim repo has updates". His answers to the six questions
of the same day: "all recommended" (section 2).

## 1. Intent

Today only the SiFly flies in the direct loop: the HS plant node flies the craft, and the FS2
controller node (fcs-apps over pycontrol) closes the loop on the named ROS topics. The goal of
HS is "an easy way to interface various controllers". One vessel does not prove this. The
MiniPOC and the POC are the boats that the controllers are made for.

This is three projects. Each one gives a result that can be flown and merged alone.

| Project | Result | This document |
|---|---|---|
| 1 | A plant link in FS2 that is not SiFly-shaped; the MiniPOC flies in the direct loop | sections 3 to 8: the design |
| 2 | The full POC craft in HS (Gomboc `main` of 2026-11-13), with a plant run file | section 9: decisions and first task; its own design follows |
| 3 | The POC flies in the direct loop | section 9: decisions; its own design follows |

Goals of project 1:

1. The FS2 controller node flies the HS MiniPOC plant with the strategy `lqi`, then `tracking`,
   in lockstep and in real time, in calm water.
2. A third vessel needs a name table and a reference point, and no change to the link.
3. The controller model of the MiniPOC in FS2 describes the HS craft (decision 1).

Not goals: a start from the water (HS has no hull force), flight in a sea, the firmware
contract (parked), the sensors path (`RadarAdapter` on HS sensor topics), `mpc` and `pid` on
the HS plant, split inboard and outboard flaps.

A failure even if it works: a link with a branch for each vessel; a controller that flies only
because the model was tuned by hand to the HS plant with no record of the method; a number
with no origin.

## 2. Decisions of Denis (2026-12-20)

1. The HS MiniPOC craft is the truth (the Gomboc values: 55.54 kg, yaw ±15°, wake fraction
   0.09). The FS2 controller model is rebuilt on it. Still open: he did not say that 55.54 kg
   is the weighed mass of the boat.
2. The POC is beam version C: `260723_elliptic_front_C.foil`, 30 000 kg (the Gomboc default at
   `poc_sim` 4be11b2).
3. The POC CG height is 1.141 m (`Parameters.bic:23-28`, the note of 2026-09-02).
4. The POC actuators of the first loop are first-order lags. The rate limit of the Gomboc
   project (±10 °/s, delay of one 20 ms step) is a stated gap. A rate-limit actuator comes
   later, with its source check.
5. The full POC craft replaces the front-foil-only `vessels/poc/poc.py`.
6. The first POC flight condition is 25 kt at a flight height of 1.0 m.

## 3. Facts that the design stands on

All were read on 2026-12-20; none was measured again.

- HS `PlantTruth` gives the position (NED), the quaternion (body to NED), the velocity and the
  rates of the body origin of the craft, in body FSD axes. The body origin of the HS MiniPOC is
  the Gomboc origin: the transom, the centre line, the base line (`vessels/minipoc/minipoc.py`).
- The FS2 MiniPOC model has its origin at the Gomboc point (0.85, 0, 0.135)
  (`fcs_vessels/minipoc/physical.py`, `GOMBOC_ORIGIN`), and its CG at that origin. In HS body
  axes the FS2 origin is at (0.85, 0, -0.135) m.
- The FS2 plant link (`compositions/plant_link.py`) accepts only the 16 states of
  `contract.LAYOUT` (the SiFly), holds names only (no sign, no reference point), and refuses a
  period that is not the period of the plant.
- Each strategy of the FS2 MiniPOC takes the state and the command of the reduced model
  directly; the shafts are controls of the model. No `OnRom` wrapper, so no second build
  (`Plan.applied`) is necessary: the same build serves.
- The coefficients of the FS2 MiniPOC model were identified on 2026-11-22 on the fcs-sim plant
  (`minipoc/identify.py`: one fit of 12 numbers to the local derivatives of the plant and to its
  balance at the level trims at 4.5, 6 and 8 m/s, with stated tolerances and `KNOWN_GAPS`).
  fcs-sim is the simulator that HS replaces.
- The two definitions differ:

  | Item | FS2 | HS (Gomboc) |
  |---|---|---|
  | Mass | 71.1 kg, no source | 55.54 kg |
  | CG, Gomboc axes | (0.85, 0, 0.135) | (0.794, 0, 0.185) |
  | Yaw travel | ±30° | ±15° |
  | Yaw sign | axis down | axis up (opposite sign) |
  | Joint order | rake hinge, then yaw | yaw carries rake |
  | Leg pivot x, FS2 axes | -0.7439 m (`physical.py:76`) | -0.7654 m (`minipoc.py:48`) |
  | Shaft limit | 120 rev/s, assumed | 116.7 rev/s |
  | Shaft ramp | 100 rev/s², assumed | none (lag 0.1 s only) |
  | Propeller wake fraction | 0 | 0.09 |
  | Controller period | 0.05 s | 0.02 s in the run file (step 0.005 s) |
  | Trim | pitch 0, origin 0.20 m above the water, flaps free | HS origin 0.15 m (no source), flaps 0, pitch free (-0.050 rad) |

- With no feedback the HS MiniPOC leaves its trim height after about 7 s and dives
  (`docs/validation/plant_node.md`). Its step takes about 3.5 ms in the node, in calm water.
- No recent pass of the FS2 in-process flight tests of the MiniPOC is on record (slow tier).

## 4. Approaches

The question: how does the FS2 controller model become a model of the HS craft?

**A. Values only.** Put the HS values in `physical.py` (mass, CG, travel, limits, wake
fraction). Keep the coefficients that were identified on fcs-sim. Fly. Cheap. But the
coefficients are a fit to another plant, and nothing says how far they are from the HS craft
until a flight fails.

**B. Values, then a measured comparison, then a new fit on HS (chosen).** Put the HS values in
`physical.py`. HS writes a record of its own balance and local derivatives at the level trims,
at the reference point and in the units of the FS2 model. The FS2 identification compares the
model with this record in its own tolerances, and then fits the same numbers to it, with the
same method as on 2026-11-22. The comparison before the fit is kept as a result. More work,
but each number of the model then has a method and a record, and the same two steps serve the
POC and each later craft.

**C. A controller made from the HS linear model, with no reduced model.** HS can linearize
(`hs.linearize`). An LQI can be made on these matrices. But the controllers of pycontrol (MPC,
tracking) are made on the reduced model; this way gives a controller that is not the
controller Denis develops. Rejected.

B is chosen. It follows decision 1 ("the FS2 controller model is rebuilt on it"), and it gives
HS the role that fcs-sim had in the identification.

For the reference point and the sign, two ways were possible: write a second HS MiniPOC craft
file in the FS2 frame (as the SiFly craft file is), or give the link a reference point and a
scale for each control. The second is chosen: the HS craft file keeps its sources (the Gomboc
project), and a transform of a point of a rigid body is kinematics only.

## 5. Design of project 1

### 5.1 FS2: a plant link that reads the model (branch `hs3-contract`)

`HsPlant` gets two new fields, both with a default that keeps the SiFly as it is:

- `origin_m`: the origin of the FS2 model in HS body axes (forward, starboard, down), m.
  Default (0, 0, 0). MiniPOC: (0.85, 0, -0.135).
- `scale`: FS2 plant control name -> a factor. Default 1 for each control. The command that
  goes to the plant is `value * scale`; the applied command and the actuator state that come
  from the plant are divided by it. MiniPOC: -1 for `yaw_P` and `yaw_S`.

The link does not import `contract.LAYOUT`. It finds `flight.position`, `flight.q` and
`flight.nu` in the model by `model.index`, and the state of each actuator by the handle that
the model gives for its control (the builder finds the handle; `model.settles` is used for
this in `minipoc/rom.py`). The count of states is the count of the model. The refusals stay,
with the same words where the cause is the same: a period that does not match, a control of
the plant with no entry, a control of the model with no entry, a feedback entry that is
missing. New refusal: a model with no position, quaternion or velocity states.

The reference point. With `r = origin_m` in body axes, `R` the rotation body to NED of the
quaternion of the truth, `v` and `w` the velocity and the rates of the truth:

- down of the model = down of the truth + (R r) down component;
- velocity of the model = v + w x r (body axes);
- the rates and the quaternion do not change.

This is the kinematics of a rigid body. North and east stay 0, as today.

The contract path (`contract.py`, `sifly_contract`) keeps its own layout and does not change.
The test that pins the SiFly state vector of the link stays and must pass with no change of
its values.

### 5.2 FS2: a second set of values, for the HS craft

The first draft changed `fcs_vessels/minipoc/physical.py` in place. The check against the
code showed that this breaks the fcs-sim plant: its hull tables are pinned to the mass, the CG
and the water (`HullTablesMismatch` at build), and each MiniPOC result is stamped with the
fingerprint of that plant. So the values of the fcs-sim MiniPOC do not change, and all the
in-process flights, the hull rigs and the result stamps stay as they are.

The controller model of the HS craft is a second build of the same reduced model
(`rom.craft`) with its own values and its own coefficients. `HsPlant.model` is this model
(the SiFly has the same pattern with `model_t`), and the builds of the strategies of
`hs.strategies` use it. The values, each with its HS and Gomboc source in a comment:

- mass 55.54 kg; inertia by the same gyradius factors on this mass;
- CG at (-0.056, 0, -0.050) m in the FS2 body axes (the Gomboc CG (0.794, 0, 0.185) at the
  FS2 origin). Today `rom.py:334` writes `cg=(0, 0, 0)` directly: the build takes the CG as a
  value;
- yaw travel ±15°; shaft limit 116.7 rev/s; propeller wake fraction 0.09;
- the shaft has the lag 0.1 s and no ramp (`ramp=None`, pycontrol `shaft.py:38`);
- leg pivot x -0.7654 m (the HS value).

The yaw sign of the FS2 model stays (the link has the scale). The joint order (FS2: rake,
then yaw; HS: yaw carries rake) stays; it is a stated difference.

How the two sets live in the code (one module of values with two records, or a parameter of
`rom.craft`) is the builder's call. No vessel named "minipoc_hs": it is the MiniPOC, with the
model of its HS plant. When fcs-sim loses its MiniPOC plant, the old set is deleted.

Stated gap: the terms of the model that the fit does not touch stay measurements of fcs-sim
(`SIDE_SLOPE`, `CONTROL_SLOPE`, `WASH`, `STRIP_WASH`, `ANTISYMMETRIC`, `ADDED_MASS`,
`FLAP_THEODORSEN`, `HYDROSTATICS`). The comparison of 5.3 shows what this costs. The
buoyancy of the HS craft goes in the record of 5.3 if HS has one for this craft; if not, the
model of the HS craft has no buoyancy term, and this is written.

### 5.3 HS writes the identification record; FS2 fits to it

The FS2 identification does not fit forces. It fits the Jacobian of (M_RB + M_A) x the
acceleration over its `LABELS` (`identify.py:68`), at the level trims at 4.5, 6 and 8 m/s
only, and scales each miss by the diagonal of that mass matrix (`fit.py`, `samples.py`). Its
trim pins are: pitch 0, FS2 origin 0.20 m above the water, the two sides tied, yaw 0
(`identify.plant_trim`).

HS: a script (name is the builder's call) takes a plant run file, the speeds and a reference
point, and writes one JSON file. For each speed: the trim with the pins above, and, at the
reference point, in body FSD and SI units, the terms that the fit needs: the Jacobian less
the rotating-axes term of the rigid body, the rigid-body mass matrix and the added-mass
matrix (read inside HS), and the buoyancy if the craft has one. It uses `sim.trim_problem`
and `sim.linearize(trim)` (design 19.32); it adds no physics. A move of the reference point
changes the rate, pitch and roll columns too, not only the moment rows. HS leaves the
Coriolis term of the added mass out of its rotating-axes term: the file says this. The
definition of each entry (variable, sign, point, what is left out) is written in the file, so
that FS2 reads no HS code.

FS2: the identification gets a run of its own for a record file. The fit and the tolerances
are the ones that exist (`fit.py`); the steps that call the fcs-sim plant (`check_level`,
`_trims`, `sample`, `hydrostatics`) are not used on this path. First it compares the model
with the values of 5.2 and the coefficients of 2026-11-22 with the record, and keeps the
table as a result. Then it fits the same numbers and writes them as the coefficients of the
HS set, with a stamp that names the HS record (its digest, the HS commit, the craft file) in
place of a fcs-sim fingerprint. The entries that the model cannot reach go to the known gaps
of the HS set. No tolerance is made wider to pass.

The builder stops and reports to Denis, with no ruling, if: a trim at 4.5, 6 or 8 m/s with
these pins does not solve in HS or shows a health line; or the terms of HS and of the model
cannot be put in the same form.

### 5.4 FS2: the `hs=` part of the MiniPOC and the console script

`compositions/minipoc.py` gets `hs=HsPlant(...)`:

- `controls`: `flap_P` -> `flap_port_cmd`, `flap_S` -> `flap_stbd_cmd`, `rake_P` ->
  `rake_port_cmd`, `rake_S` -> `rake_stbd_cmd`, `yaw_P` -> `yaw_port_cmd`, `yaw_S` ->
  `yaw_stbd_cmd`, `shaft_P` -> `prop_port_cmd`, `shaft_S` -> `prop_stbd_cmd`;
- `feedback`: the same things with `.angle`, and `.speed` for the propellers;
- `origin_m` (0.85, 0, -0.135); `scale` -1 for the two yaw controls;
- `strategies`: `("lqi", "tracking")`; `trim`: the level trim command of the model.

Note of the plan (2026-12-20): one plan has one subject, so a strategy on the second model
of 5.2 is a plan of its own: `Plan.hs`, the same strategy on `HsPlant.model`. The node takes
`plan.hs or plan`.

A strategy of `hs.strategies` with no `Plan.applied` uses its normal build (`plan.applied or
plan.build` at `ros/controller.py:110` and `:139`); the node does not refuse it for that. The
scale acts on each command that goes out, the trim fallback too. The SiFly keeps its two `applied` builds.

A console script `minipoc` beside `sifly`. The node has no vessel name in its code path
other than the choice of the composition.

`mpc` on the HS plant needs two changes that are not in this project: `MpcStrategy` does not
pass `interval`, and the node does not call `strategy.close()`.

### 5.5 HS: the MiniPOC run file and the gate

`vessels/minipoc/plant.py`:

- `controller_period_s=0.05` (10 steps of 0.005 s), the period of the FS2 controller.
- The trim is the design condition of `lqi` and of the identification: 6 m/s, pitch 0, the
  flaps free and tied, yaw 0, the height that puts the FS2 origin 0.20 m above the water (HS
  origin 0.065 m). `tracking` has another design trim in FS2 (flaps at 0, pitch free); a
  flight with `tracking` starts from the run-file trim, off its design point, and the start
  is reported. If the run-file trim does not solve or shows a health line, the builder stops
  and reports.

The launch files need no change: `loop.launch.py` takes `run:=`, `desk.launch.py` takes
`craft:=`, and neither starts an FS2 node. The SiFly is written into
`ros/scripts/sifly_loop_gate.py` and the FS2 console scripts only. The gate becomes a gate
for a named vessel (file name is the builder's call). It gives the controller the height
setpoint at the point of the controller (the FS2 origin, 0.20 m) and puts its height band on
the same point; it reads the reference point from one place, with no second copy of the
number.

### 5.6 Acceptance

Before any change, the lockstep SiFly gates of the direct loop are flown one time and their
records kept (the "before" set).

Each line is flown and written to `docs/validation/` with its numbers. Heights are of the FS2
origin, and are also given against the hull bottom:

1. Lockstep, calm water, 60 s, `lqi`: the craft stays foilborne and the height stays in the
   band that the SiFly gate uses, about the setpoint 0.20 m; 0 refused commands. Then the
   same with `tracking`.
2. Two lockstep flights with the same inputs give the same record (the compare of the gate).
3. Real time, calm water, 60 s, `lqi`: the same band; the count of late steps is reported.
4. A height step and a speed step from the desk (setpoints as parameters): reported, with no
   pass limit (no source for a limit).
5. The lockstep SiFly gates give the records of the "before" set.
6. The comparison table and the fit record of 5.3 are in the FS2 results.
7. The FS2 tiers that ran green before the change run green after it (no in-process MiniPOC
   value changed).

### 5.7 What is left to the builder

Names of the new files and functions; how the link finds the actuator state of a control; the
form of the identification record; the order of the tasks. Each ruling goes to the ledger.

## 6. Constraints

- FS2 changes only on the branch `hs3-contract` in
  `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`. pycontrol and fcs-webgui are read
  only. `fcs_interfaces` does not change.
- Body FSD in the HS core; ROS axes at the edge only. No new physics: the reference point is
  kinematics, the record is the trim and the linearization that exist.
- A number with no origin has the words "no source". No value of the fcs-sandbox2 validation
  is used as a reference.
- One heavy job at a time, under a memory limit; GPU budget of the machine. The whole test
  tier one time, at the end.
- Nothing is merged or pushed without the word of Denis.

## 7. Risks

- The model with the HS mass (22 % less) and the old coefficients can be far from the HS
  craft; the fit of 5.3 is the answer, and it can show gaps that the model cannot reach.
- The joint order differs. Its effect is second order in the angles; not measured.
- The trim at HS origin 0.065 m puts the hull bottom close to the water; HS has no hull
  force. A touch gives no force and no health line. The flight heights are reported against
  the hull bottom.
- Real time: the MiniPOC step is about 3.5 ms of 5 ms; late steps exist today (2 to 21 of
  12 100).
- `tracking` builds a terminal set (about a minute) and a solver at the first start with a
  new model.

## 8. Open after project 1

`mpc` and `pid` on the HS plant; the sensors path; flight in a sea; the weighed mass of the
boat; when fcs-sim loses its MiniPOC plant (the old set of values goes with it); the terms of
the model that are still measurements of fcs-sim.

## 9. Projects 2 and 3: the POC (record of the decisions; own designs follow)

Source: `poc_sim` `origin/main` 4be11b2 (2026-11-13), read from the clone
`~/claude-scratch/2026-12-20/poc-recon/poc_sim_remote`. The checkout `~/chGit/poc_sim` of
Denis is at 552c86f (2026-07-07) and was not touched. The front foil file that HS has
(`260617_lowermain_front_B.foil`) was deleted upstream on 2026-10-29. The commit "adapt
project for confidentiality" changed names only.

The craft (decisions 2, 3, 5), all values from the Gomboc project, beam C:

| Item | Source | Value |
|---|---|---|
| Front foil and struts | `FrontFoil/260723_elliptic_front_C.foil` | sha256 b350d716…; frame (6.285, 2.7918, 0.075); incidence 2° |
| Flaps | `FrontFoil2Flap.bic:93-96`, `HeightControl.bic:40-43` | one per side (inboard and outboard together), -9 to 15° |
| Aft units | `aft_260706.foil`, `AftFoil03.bic`, `Parameters.bic:120-123` | frame (0.563, ±2.8615, 0.472); rRotC (-0.092, 0, 0.09); rake -4 to 10°; yaw = helm |
| Propellers and pods | `Propeller01.bic`, `Parameters.bic:127-130`, `propCFD.pzf.json` | D 0.55 m; KT and 10KQ against J from 0.5 to 1.35; pitch and blade count: not in the project |
| Mass, CG, inertia | `beam_versions.json:11`, `Parameters.bic:23-28, 60-71` | 30 000 kg; (6.518, 0, 1.141); gyradius 0.338 x 8.1, 0.195 x 15, 0.191 x 15 m |
| Actuators | decision 4 | first-order lags; the rate limit ±10 °/s is a stated gap |
| Axes | `DefaultFrames.bic:7` | x forward, y to port, z up; origin at the transom and the base line |

It has 8 controls (2 flaps, 2 rakes, 2 yaws, 2 propellers), the same count as the FS2 POC.

Points that the POC craft design must settle: the open-water record from `propCFD` (HS takes
cubics in J; a fit of the CFD curve, with its error stated); the hull lateral positions and
the helm rate (not in the project); the time constants of the lags (no source in the
project); the sign of the incidence of `WingOBPort` (its span direction changed; a lift-sign
test for each element); the starboard strut 16 mm off the mirror of the port strut; the new
section `POC_main_260723` (new section and hinge tables); the torpedo frame offset; sensors
(none in the project; the first loop uses the true state).

The first task of project 2 is a measurement, before any promise of real time: the mesh of
the full craft and the time of one step on a foilborne band near 25 kt. The cost of a step
follows the count of wake rows (wake length / (lowest speed x step)) and the count of strips,
not the size of the boat. The 4 to 35 kt range of the Gomboc project cannot be one flight
solve (the `step_ratio` gate permits a speed range of about a factor 2.8).

Project 3 (decision 6): first flight at 25 kt and 1.0 m, where a Gomboc steady state
(`FOIL_25kt.json`) and the FS2 trim exist; strategy `lqi` first (the FS2 POC has `mpc`, `lqi`
and `mpc_lqi`, and no `tracking`); the FS2 POC model is on `260706_elliptic_front_C.foil` at
the July commit, so it is rebuilt on the HS craft by the method of 5.2 and 5.3.
