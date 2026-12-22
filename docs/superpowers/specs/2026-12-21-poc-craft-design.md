# The full POC craft in HS (project 2 of the direct loop): design

Date: 2026-12-21. Status: APPROVED by Denis 2026-12-21 ("yes"), with P1 decided: the pivot of
the aft joints is the origin of the aft file plus `rRotC` (6.5).

This is project 2 of `2026-12-20-minipoc-poc-loop-design.md` (section 9). Denis, 2026-12-20:
"poc probably need full geometry"; his six decisions of that day (section 2 below); his answer
"all yes" to the seven questions of 2026-12-21 (section 3).

## 1. Intent

`vessels/poc/poc.py` is today the front foil only, on a file that the Gomboc project has
deleted, with a body of 1 kg. It cannot fly. Project 2 replaces it with the full POC of the
Gomboc project `poc_sim` at `origin/main` 4be11b2 (2026-11-13), beam C: the front foil with its
struts, two aft units, two propellers with their torpedoes, the mass. It adds a plant run file
with a trim at 25 kt. Project 3 then closes the loop with the FS2 controller.

Goals:

1. `hs.load("vessels/poc/poc.py")` gives the full craft. The two `.foil` files are byte copies
   of the Gomboc files. Each number has its file and line in a comment.
2. The craft meshes, passes all the mesh gates and trims at 25 kt with its base line 1.0 m
   above calm water.
3. A step of the flight costs less than its time step on the machine of Denis (real time), in
   calm water, on a foilborne band.
4. `vessels/poc/plant.py` gives the run that the plant node flies (project 3 connects it).

Not goals: the loop with the controller and the FS2 model of the POC (project 3); a start from
the water (HS has no hull force); speeds below 15 kt; flight in a sea; sensors; the rate limit
of the actuators; the firmware contract.

A failure even if it works: a `.foil` file changed by hand so that HS reads it; a tolerance
that hides a real fault of a file; a number with no origin; a part of the old craft kept beside
the new one under the same name.

## 2. Decisions of Denis (2026-12-20) that bind this design

1. The POC is beam C, front foil `260723_elliptic_front_C.foil`, 30 000 kg.
2. The centre of gravity is at z 1.141 m (the value of the Gomboc head, not 1.729 of July).
3. The actuators are first-order lags first. The rate limit of ±10 °/s is a stated gap.
4. The full craft replaces `vessels/poc/poc.py`.
5. The first flight of the POC is at 25 kt and 1.0 m.

## 3. Answers of Denis (2026-12-21, "all yes") and the calls that he saw with them

| | Question | Answer |
|---|---|---|
| Q1 | `IsSectionFlipped` | HS accepts the flag only on an element that runs against the span order of its part. Each other case is refused. |
| Q2 | Joints that do not meet exactly | A tolerance declared in the craft file for a part. The default stays strict. The measured gap is a build note. |
| Q3 | Strut ends at the torpedo | A declared junction with a stated gap; HS continues the strut to the wing. The torpedo is a drag-only pod. |
| Q4 | Front foil 8 mm to port | The foil is put on the centre plane. |
| Q5 | Time step and band | 10 ms; 15 to 35 kt; foilborne only. |
| Q6 | Lags | 0.1 s for flaps, rakes and yaws; 1.0 s for the shafts. The rate limit stays a stated gap. |
| Q7 | Propeller | The CFD open-water curve as cubics in J; the shaft speed is the control; limit 29.17 rev/s. |

Calls stated with the questions: flap limits -9 to 15° on both sides; aft file
`aft_260706.foil`; rudder y 2.8615 m; the readers of the old `poc.py` move in the same commit;
the four validation documents on section B stay as records of the old craft; the hull is
display only; the ride height stays 1.0 m (the Gomboc default target is 1.2 m since
2026-08-28).

## 4. Facts that the design stands on

Sources: the clone `~/claude-scratch/2026-12-20/poc-recon/poc_sim_remote` (head 4be11b2, not
changed); the reports and the measurements in `~/claude-scratch/2026-12-21/poc-craft/`
(`findings.md`, `recon/gomboc-facts.md`, `recon/blast-radius.md`, `measure/*.json`). The
measurements used a throwaway draft craft on repaired copies of the files. No file of the
draft goes into the repository.

### 4.1 HS does not read the POC files as they are

Measured with the HS loader on `main` 41805f08:

1. `260723_elliptic_front_C.foil`: `Elements[4]` (`WingOBPort`) has `IsSectionFlipped` true.
   The reader refuses it (`src/hydrosandbox/importers/gomboc.py:426`).
2. Joints of the front file: the chord is 0.8880000 m on the outboard element and 0.8885199 m
   on the inboard element (jump 0.52 mm); the sweep differs by 1.04e-6 m; one rondure end by
   3.1e-7 m. HS permits 1e-9 m (`JOINT_M`).
3. `aft_260706.foil`: the root of the elevator is at y -6.28e-6 m, so the two halves are
   1.26e-5 m apart; they meet at an angle of 0.0304° (z falls 0.2 mm over the semispan). HS
   permits a component difference of 1e-12 of the lateral direction (`SAME_LATERAL`).
4. Strut ends: the front strut ends 0.1337 m from the mean surface of the wing (limit 0.05 x
   chord = 0.0335 m). The rudder ends 0.0486 m from the elevator (limit 0.0183 m).
5. The file is symmetric about its inboard joint, and the frame of the Gomboc project
   (y 2.7918125) puts that joint 8.0 mm to port. The draft trim with that frame had a roll row
   of +1893 N m.

### 4.2 What the flag means: evidence, no document

No document of the project states the meaning of `IsSectionFlipped`. The evidence:

- In the 9 front files of the project the flag is true on exactly the 3 wing elements whose
  rondure runs toward +y (the three files of 260723). It is false on all others.
- Gomboc commit 4c8841b (2026-07-31) reversed the span of `WingOBPort` (junction to tip in
  place of tip to junction), set the flag, and changed the incidence sign of that element to
  `-PR` (`FrontFoil2Flap.bic:99`). Its text: "correct planform rotation vector after spanwise
  root-tip change for some subsurfaces".
- At that commit the default front file was `260706_elliptic_front_C.foil`; its `WingOBPort`
  has the flag true there too (read with `git show 4c8841b:`).
- The steady state written at that commit has flaps of 1.24° and 1.35° and a heel of -0.039°
  (`FOIL_25kt.json:479,489,497`). A port outboard wing that lifts down would give a large roll
  moment. So in Gomboc the flagged element lifts as its mirror does.

HS sets the upper side of a section from the order of the elements in the part
(`foil_file.py`, module docstring: `u0 = (-X) x m`), and it finds a reversed element by its
ends. So HS needs no mirror for an element that runs against the span: the flag then says
what HS finds. Measured on the draft (span of `WingOBPort` reversed back, flag false; captive
at 25 kt, pitch 0, incidence 2°): each of the 18 strips of the front foil lifts up (-7281 to
-17322 N in body z down), port and starboard are equal within 0.4 N for each strip.

### 4.3 Step time (draft, RTX 5060 Ti, free surface "wave", trim at 25 kt, 400 timed steps)

| Draft | dt | band kt | bound rings | strips | wake rows | step p50 ms | gates |
|---|---|---|---|---|---|---|---|
| bare | 0.005 | 18-35 | 968 | 104 | 465 | 33.226 | pass |
| bare | 0.010 | 18-35 | 364 | 82 | 231 | 5.951 | pass |
| bare | 0.010 | 15-35 | 364 | 82 | 277 | 6.191 | pass |
| bare | 0.010 | 12.5-35 | 364 | 82 | 333 | not timed | `step_ratio` fails |
| bare | 0.0125 | 15-35 | 282 | 82 | 222 | 4.314 | `step_ratio` fails |
| flaps, propellers, foil on the centre plane | 0.010 | 15-35 | 364 | 82 | 277 | 6.166 | pass |

"Bare" has no flaps, propellers, pods and section tables. No row has pods or section tables.
On the MiniPOC the kept tables add 0.20 ms to a step of 2.97 ms. The FS2 POC controller has a
period of 0.05 s (`fcs_vessels/poc/control.py:45`): 5 plant steps of 10 ms.

### 4.4 The draft with flaps and propellers (2026-12-21, `measure/flaps_props_dt10_15_35.json`)

Front foil on the centre plane (Q4), one flap for each side over its two elements, the CFD
curve, no pods, no tables. Trim at 25 kt, origin 1.0 m, the two sides tied:

| Trim | pitch | flap | rake | shaft | roll row |
|---|---|---|---|---|---|
| flaps 0, pitch free | 0.0201 rad | 0 | -0.0064 rad | 20.00 rev/s | +6.1 N m |
| pitch 0, flaps free | 0 | 0.0289 rad | +0.0114 rad | 19.97 rev/s | +5.4 N m |

The tolerance of the roll row is 22 N m. No mesh gate fails and no junction note comes. The
advance ratio at this trim is J = 0.98 x 12.861 / (19.97 x 0.55) = 1.147. The real craft has
more drag (pods, section drag), so its trim has a lower J and a higher shaft speed.

The same draft over the band, pitch 0, flaps free (`measure/band_ends_draft.json`):

| Speed kt | flap ° | rake ° | shaft rev/s | J |
|---|---|---|---|---|
| 15 | 24.35 | 7.08 | 21.19 | 0.649 |
| 18 | 12.74 | 4.21 | 19.61 | 0.841 |
| 20 | 8.20 | 2.80 | 19.23 | 0.954 |
| 25 | 1.65 | 0.65 | 19.97 | 1.148 |
| 30 | -1.71 | -0.47 | 22.10 | 1.245 |
| 35 | -3.68 | -0.99 | 24.87 | 1.290 |

The trim does not stop at a limit: the flap of 24.35° at 15 kt is beyond its stop of 15°.
So at pitch 0 the draft flies level from about 18 kt (flap 2.3° from its stop; the FS2 survey
of the old model found 2.1° at 18 kt). At 35 kt J is 1.29, near the end of the CFD curve
(1.35 is at 23.8 rev/s).

### 4.5 Gomboc facts that the craft file uses (file and line in `recon/gomboc-facts.md`)

- Axes: x forward, y to port, z up; origin at the transom, on the centre plane, on the base
  line (inference from the part places; `DefaultFrames.bic:7` names the frame only).
- Mass 30 000 kg (`Parameters.bic:21`; range 16 000 to 30 000, `BeamVersion/L.bic:22`); centre
  of gravity (6.518, 0, 1.1411744) (`Parameters.bic:26-28`); gyradii 0.338 x 8.1, 0.195 x 15,
  0.191 x 15 m (`Parameters.bic:60-71`; LOA, BOA and the factors are marked "estimated").
- Front foil frame (6.285, CLBeam/2 - 0.237, 0.075) with CLBeam 6.057625 (`Parameters.bic:
  115-117`); incidence 2° from -5 to 5 (`FrontFoil2Flap.bic:98`). One flap angle for each side
  moves the inboard and the outboard element (`FrontFoil2Flap.bic:95-96`). Flap states: port
  -9 to 15, starboard -10 to 15 (`:93-94`); controller clamp -9 to 15 on both
  (`HeightControl.bic:40-43`).
- Aft file of the default configuration: `aft_260706.foil` (trace in `gomboc-facts.md`
  section 1). Frame (0.563, ±YRud, 0.472) (`Parameters.bic:120-123`); YRud is CLBeam/2 - 0.167
  = 2.8618125 in `Parameters.bic:121` and CLBeam/2 - 0.167312 = 2.8615005 in
  `BeamVersion/L.bic:9`; the steady state holds 2.8615005. Rake state -4 to 10
  (`AftFoil03.bic:73`). Yaw = helm; helm state ±35 (`States.bic:42`), autopilot clamp ±25
  (`Helm.bic:41`). Yaw axis (0, 0, 0.983) (`AftFoil03.bic:10`); rake axis (0, -1, 0).
- The pivot of the aft unit has two readings in the project. For the file origin:
  `Parameters.bic:119` calls (XRud, YRud, ZRud) the "Point of rotation centre measured in
  Rhino", and the frame `FrameRudRotCRake` turns by the rake at plain XRud
  (`AftFoil03.bic:31-35`). For the file origin plus an offset: `rRotC` = (-0.092, 0, 0.09)
  (`AftFoil03.bic:7`) is given to the `Bearings` block of the aft foil (`:101`, type
  `Rotating01`), the block that moves the foil. What the Gomboc engine does with `rRotC` is
  not in the project. The MiniPOC has `rRotC` 0 and the same comment, so its file gives no
  answer. Each draft measurement of this document has the pivot at the file origin.
- Sections are inside the `.foil` files. By the section index (0-based, inference): wings
  `POC_main_260723` (hinge at 0.6391 of the chord), front struts `StrutSec`, rudder
  `RudderSec`, elevator `minipoc_aft_elev_v3_root_top`.
- Propeller: D 0.55 m (`Propeller01.bic:94`); frame (5.371, ±1.8666055, -1.926735), a
  translation only, so the axis is +x (`Parameters.bic:127-130`, `Propeller01.bic:43-47`);
  `Va = 0.98 U` (`:95-96`); largest shaft speed 1750 rpm = 29.17 rev/s (`:13-28`). The CFD
  curve `propCFD.pz.csv` has 13 points, J from 0.5 to 1.35, with K_T from 0.446 to -0.004 (K_T
  is 0 near J 1.344). The default thrust law of Gomboc does not use K_T (T = 300 N x throttle
  %). Pitch, blade count and shaft angle are not in the project.
- Torpedo: `torpedo_260513_hydrostatics.stl` in the propeller block, hydrostatics and drag
  only, no lift model (`Propeller01.bic:56-86`). In the frame of that block it is at x 0.1404 to
  2.4137 m, radius 0.19 m: body x 5.511 to 7.785 (inference: the block reads the STL in its own
  frame). The end of each front strut and the wing plane are inside its bounding box.
- Hull: two hulls. The model STL is `hull_260513_hydrostatics_coarse_cutbow.stl`; the full
  STL `hull_260513_hydrostatics.stl` is 15.04 x 2.0 x 2.15 m. The lateral place of a hull is
  not stated; the steady state has the hull force centres at y ±3.02881 = CLBeam/2. The
  display mesh of Gomboc (`.geo`) is not in the repository.
- Actuators of the Gomboc plant side: ±10 °/s and one step of 0.02 s for the flaps and the
  rake; nothing for the helm and the shaft; no time constant. The FS2 POC model has
  `SERVO_TAU` 0.1 s and a shaft time constant of 1.0 s, both marked "assumed"
  (`fcs_vessels/poc/physical.py:63,75`).
- `FOIL_25kt.json` does not match the head (CG z 1.72875, front file 260706, J 3.01). It is
  not a trim reference.

### 4.6 Corpus

Question asked 2026-12-21: how a strut and foil junction is modelled when a pod sits at the
junction, and what a foil that passes through a nacelle loses.

- `hydrofoilhandbook1954vol2`, chapter 4 section 4, "Foil Nacelle Junctions": the parasite
  drag of the nacelle added to the drag of the plain foil "reasonably represents the total
  parasite drag", because the interference drag is offset by the foil area that the nacelle
  replaces. Chapter 2 section 4: with no test data of the configuration "the interference
  effect of nacelles may be neglected".
- `walree1999`, section 2 (nacelles and pods, eq. 2.116 to 2.118): for hydrofoil
  configurations the change of lift and of induced drag by a nacelle is less than 0.5 % of
  those of the foil system.

So the corpus supports a wing that is continuous through the torpedo, with the torpedo as a
drag-only body. No source was found for the geometry of a strut that ends inside a body; the
continuation of the strut to the wing (6.3) is a geometry rule, stated as a limit.

## 5. Approaches

A. HS learns four small rules, and the craft file reads byte copies of the Gomboc files
   (chosen: Q1, Q2, Q3; the fourth rule is 6.4). The files stay the source. A new file of
   the project needs no work by hand. Cost: four changes in the reader, the shape, the
   junction code and the flap, each with tests on made files; each can move ids or pinned
   tests if it is not careful (6.1 to 6.4 say how they do not).

B. Repaired copies of the files in `assets/` (what the draft did). No HS change. The files
   are then not the Gomboc files: each new file needs a repair by hand, and the repair of the
   flag is a hypothesis written into data. Not chosen.

C. A typed craft (stations written by hand). It loses the spline shape, the sections of the
   file and the link to the project. Not chosen.

## 6. Design

The work has two parts in this order: part A, four HS rules on made files (6.1 to 6.4), then
part B, the craft, its tables and its run file (6.5 to 6.10). Part A changes no result of a
craft that exists.

### 6.1 Rule 1: an element with `IsSectionFlipped` true (Q1)

- The reader (`importers/gomboc.py`) reads the flag as data of the element. It refuses a value
  that is not a boolean. It no longer refuses true.
- `SplineShape` decides, where it finds the direction of each element (`_orient`): a flagged
  element that runs against the span order of its part is accepted. Its shape is the shape
  that HS gives a reversed element today; the flag changes nothing in the geometry. A flagged
  element that runs with the span order is refused. A flagged element in a part of one element
  is refused (a part of one element always runs with its span). The text of the refusal names
  the element and says: give the elements in an order of the span in which each flagged
  element that is not a reflection runs against it (list a foil from port to starboard to
  have its upper side up). The first text said "list the elements of a foil from port to
  starboard" for a strut also; it changed on 2026-12-22 (a minor of the Task 2 review).
- An element that runs against the span with the flag false is accepted as today (the made
  files of the tests have this case).
- Cost if the reading of the flag is wrong: the port outboard wing has its section upside
  down. The lift-sign test of 6.9 finds that on each strip.

Tests: the refusals on made files; the real front file C loads; the lattice of its wing equals
the lattice from a copy whose `WingOBPort` has its span parameter reversed and the flag false
(a clamped B-spline read backward is the same spline with mirrored breaks and reversed control
values; the helper lives in the tests). `tests/importers/test_gomboc.py:328` moves on purpose:
the flag leaves its list of refused forms.

### 6.2 Rule 2: a declared tolerance at the joints of the elements of a part (Q2)

Interface, on `FoilFile.foil` and `FoilFile.strut`:

    wing = file.foil("front_foil", elements=(...), joint_gap_m=1e-3)
    elevator = file.foil("elevator_port", elements=(...), joint_gap_m=2e-5, joint_angle_deg=0.05)

- `joint_gap_m` (default `JOINT_M`, 1e-9): at each joint of two elements of the part, the
  largest distance of the two leading edges, the largest difference of the two chords and the
  largest distance of the two trailing edges.
- `joint_angle_deg` (default 0: the strict rule of `SAME_LATERAL`): the largest turn of the
  lateral direction at a joint.
- At a permitted joint the shape does what it does today at a break: each call at the `eta` of
  the break gives the value of the element after the break. There is no blend and no new rule.
  The lattice has one node line at the break, so the mesh is continuous; the step of the shape
  there is not larger than the declared values.
- The shape at a joint is not a mirror. On the POC wing, in the order port to starboard, the
  port joint takes the chord of the inboard element (0.8885199 m) and the starboard joint takes
  the chord of the outboard element (0.8880000 m): with this value on the node line, one node
  line differs by 0.52 mm from its mirror. The estimate of this design was 9 N m of roll
  moment. Measured at the acceptance (Task 9, with the section tables, tolerance 22.04 N m):
  the roll row of the 25 kt trim is +18.55 N m, the captive roll with both flaps at +5 degrees
  is +28.44 N m, and the yaw rows of the 18 and 20 kt trims are -25.21 and -22.92 N m. The
  front foil gives the roll, its viscous part is 0, and the two strip pairs beside that node
  line give 11.3 of 18.7 N m at flaps 0. This was a stop for a ruling.
- The node line of the lattice at a joint (Denis 2026-12-21, the stop of Task 9). For a part
  that declares a joint tolerance (`joint_gap_m` or `joint_angle_deg` not at its default), with
  `n` elements and the joints `1` to `n - 1` in the order of the span:
  - The node line of the lattice at the joint `j` is read from the element before the joint
    when `2 j > n`, and from the element after the joint in each other case. So each joint
    that is not the middle joint takes the element on the side of the middle of the part, and
    a part that is a mirror about its middle gets a mirror lattice. The joint in the middle of
    an even count (`2 j = n`) has no side of the middle: it keeps the element after it.
  - The rule counts elements. The side has no threshold in `eta`: the middle joint of the POC
    wing is at `eta` 0.5000036, and a rule on `eta > 0.5` would be decided by 3.6e-6.
  - A row of the lattice is at a joint when its `eta` is within `SAME_ETA` (1e-9) of the
    joint: the value by which the lattice merges two hard points (the final review,
    2026-12-21). With an exact test, a flap end 3e-10 from a joint took the place of the
    joint in the lattice and its row got the wrong element (0.129 mm at the leading edge,
    0.391 mm at the trailing edge on the POC wing, with no message). A row exactly at a
    joint keeps its bits.
  - There is no blend: the node line has the value of one element of the file.
  - The shape does not change: `station`, `mean_surface`, `surface`, `chord_line` and `airfoil`
    give the value of the element after each break, and the loft holds the two sides of a
    jump as before. So at such a joint the node line of the lattice and the shape differ by
    not more than the declared values (0.52 mm of chord on the POC wing). A form that changed
    the shape itself was measured and left out: the loft reads the point at a break as the
    side after the jump, and it refused a bent joint past the middle (`kinked.foil`).
  - A part with no declared tolerance does not change, bit for bit (its two sides agree
    within `JOINT_M`). One rule for each part was measured: it moves one baseline craft
    (`file_minipoc_gomboc`, the front foil of the MiniPOC with 4 elements, by not more than
    1e-9 m). Denis 2026-12-22: the rule stays for a part with a declared tolerance only.
  - This is a mesh rule with no source. On the POC only the starboard joint of the wing
    changes (joint 3 of 3, `eta` 0.7662431). The elevators have 2 elements: no change.
  - Measured with a scratch form (`~/claude-scratch/2026-12-21/poc-craft/s3b/`, with the
    section tables): the 25 kt trim has roll +5.84 N m, yaw -2.01 N m and sway force -0.23 N;
    the captive roll is +4.93 N m at flaps 0 and +7.89 N m with both flaps at +5 degrees; the
    yaw rows of the 18 and 20 kt trims are -2.31 and -1.98 N m; the roll rows of the band are
    6.32 to 6.94 N m. The controls do not move in 4 digits. The cause of the roll that stays
    was not measured (the file is a mirror to 0.053 mm at each other node line).
- Each joint whose measured values are above the strict defaults gives one build note with
  the two element names and the measured gap, chord difference and angle. The note is in
  `hs.describe` and in the mesh report. It is not a warning and not a health line.
- A value above the declared tolerance is refused as today; the text names the measured value
  and the argument.
- The two values are part of the shape source, so they are in the identity of the part. At
  their defaults they are not written to the document: the ids, the saved projects and the
  baseline keys of the crafts that exist do not move.
- Cost if a tolerance is set too wide: a real fault of a file (a wrong element order, a kink
  of the dihedral) passes with a note in place of a refusal. So the craft file writes the
  smallest round value above the measured one, with the measured one in the comment.

Risk for the builder: `SAME_LATERAL` is pinned equal to the straight test of the loft
(`tests/importers/test_foil_file.py:369`). The builder checks what the loft rule and the
corner rule do at a joint with a permitted angle, and keeps the pin for the default.

### 6.3 Rule 3: a declared junction with a stated gap (Q3)

Interface, on `Foil` and `Strut` (typed and from a file):

    file.strut("front_strut_port", "StrutPort", ends_on={"last": wing}, end_gap_m={"last": 0.21})

- `end_gap_m` maps an end that `ends_on` declares to a length. For that end the length
  replaces the limit of 0.05 x the end chord in two places only: how far the end can be from
  the other part, and how far the snap can move it. An end with no entry keeps the limit of
  today.
  An entry for an end that `ends_on` does not declare is refused.
- The meaning: the end of the part is continued straight, along the span tangent at the end,
  with the section of the end, until it meets the mean surface of the other part. The strips
  of the last segment of the part keep one width (the rule of the foot snap, design 19.23
  rule F, step 4).
- The place of the junction on the other part, a hard point of its strip layout: the search
  of today (`junctions.py:394-425`) starts from the continued end, with the limit of today.
  A station, corner or break of the other part whose line is not farther than 0.05 x the
  end chord from the line of the continued end is a candidate, and the nearest candidate is
  the place. With no candidate the place is the crossing. The stated length is only how far
  an end can be continued; it does not widen the search for a break. So a longer stated
  length cannot move a junction onto a break that is far from the crossing.
- The crossing of a continued end, exactly (Denis 2026-12-21, stop S2): the station line of
  the other part under the foremost point of the continued end line that is over the other
  part (the first such point in the order of the chord points, from the leading edge). A
  continued end can cross several station lines of the other part (the POC front strut:
  4 of its 17 chord points are over the wing, and the stations under them cover 1.4 mm at
  -5 degrees, 7.7 mm at 2 degrees and 10.7 mm at 5 degrees). The search of today took the
  station under one of these points with no rule, so the port and the starboard strut got
  places 7.7 mm off a mirror at 2 degrees, and the trim at 25 kt had a roll row of +535 N m
  against 22 N m. With this rule the two places are a mirror within 0.03 mm, and a scratch
  measure of the same trim gave a roll row of +18.3 N m. Stated limits: a mesh rule with no
  source; the nodes of the end row aft of that point move sideways by the width of the
  station range (10.7 mm at 5 degrees on the POC); when the foremost point of an end is at
  the leading edge of the other part, the place can step by one point with a parameter. An
  end with no stated length keeps the search of today, bit for bit.
- The stated length must reach every reader of the reach: the distance check of
  `declared_junctions`, and the node move, the weld and the ring move of
  `snap_joined_ends`. The test of this rule asserts a junction record, not only the absence
  of an error.
- An end with a stated length that gets no junction is refused (Denis 2026-12-22). This is
  the end whose line meets the other part in `declared_junctions`, but with no node of its
  end row over the other part in `snap_joined_ends`, and with no end of the other part
  joined on it. Before, the mesh gave the note "no lattice of another part under it", no
  record and no wake rule, with no error. No length makes such an end join, so the text of
  the refusal gives the facts and no length. An end with no stated length keeps its note,
  and an end that the record of the other part joins keeps its note also. On the POC each
  front strut has 2 of its 7 end-row nodes over the wing and each rudder 1 of its 5 over
  its elevator, at each incidence from -5 to 5 degrees in steps of 0.25 degrees (measured
  2026-12-22), so no end of the POC is refused.
- An end that needs more than the stated length is refused with the measured distance.
- The stated length must also reach each node of the end row that is over the other part
  (a node whose line along the span meets the mean surface of that part). A stated length
  that reaches the first crossing but not each of these nodes is refused; the text gives the
  length that reaches each of them. A node that is not over the other part (the rudder foot
  aft of the elevator trailing edge) asks for no length. (Denis 2026-12-21, stop S1: with
  0.16 m at 2 degrees one node of the front strut stayed 17.5 mm off the wing with no note.)
- The measured continuation is in the junction record (`Junction.moved_m`) and in
  `hs.describe`.
- The limit for an end that is not declared does not change. The gate `junction_clearance`
  changes in one point (Denis 2026-12-21, stop S1): a ring edge crosses a panel triangle only
  when its two ends are on opposite sides of the plane of that triangle, each farther from
  that plane than the touch limit of today (0.01 x the panel chord). The gate text already
  said that an edge that only touches the other part is not a crossing; the code read the
  sign of a distance of 1e-6 m (the elevator ring edge on the junction line is in the plane
  of the rudder: it meets the rudder foot panel at its leading corner node and then runs
  1.47 mm below the foot). The verdict followed round-off: the same aft geometry passed at
  y +-2.8615 and failed at y 0. No new number. Stated limit: no mesh gate reads the step of
  1.47 mm between the end of the elevator ring and the rudder foot (1.52 x the touch limit;
  0.66 x on the MiniPOC); the trim gate and the acceptance flight are the check of the
  loads at the aft unit. In the real geometry the pod fills the space between the rudder
  and the elevator (Denis 2026-12-21), so the rudder foot is a declared junction, not a
  free end.
- At its default (no entry) the field is not written to the document: no id moves.
- Stated limit: the part between the end of the file and the wing is not in the file. On the
  POC it is inside the torpedo. Cost if this is wrong: the front struts carry side force on
  0.150 m more span (7 % of 2.11 m) than the file gives.

On the POC: the port front strut, continued by 0.150 m, meets the inboard wing 0.185 m inboard
of the joint of the inboard and the outboard element (measured on the draft by a scale of
1.0710 of the strut; the gates pass). That joint is 0.187 m from the continued end, more
than 0.05 x the end chord (0.0335 m), so the place is the crossing. The rudder, continued by
0.050 m, crosses the elevator inside the 1.26e-5 m between its two halves, about 6e-6 m from
the centre joint: the centre joint is a candidate and is the place. A test on the real aft
file asserts that the elevator gets no second hard point there.

### 6.4 Rule 4: a flap over whole elements

The present craft file gives each flap by `span_m` with the length of each element as a
constant. `span_m` refuses a value more than 1e-9 m beyond the element, and takes a value
more than 1e-9 m short of it as a flap that stops before the end. On file C the length of the
leading-edge line of an outboard element changes with the incidence of the part (measured
on the draft: 1.822268 m at 0°, 1.822253 m at 2°, 1.822175 m at 5° and at -5°). So a constant
written for 2° is refused at ±5°, and at 0° the flap stops 15 µm before the tip. (The
present craft on file B loads from -5 to 5° with one range; measured.) The POC keeps its
incidence parameter, so it needs a way to say "the whole element".

Interface, a third way to place a flap, beside `eta` and `span_m`:

    hs.Flap("flap_port", limits_deg=(-9, 15), elements=("WingIBPort", "WingOBPort"))

- The flap covers the whole of each named element of the shape. The elements must be
  neighbours along the span. Give one of `eta`, `span_m` and `elements`, not two.
- A typed foil refuses `elements`, as it refuses `span_m`.
- The `eta` range is the range of the breaks of the part, so it is exact for each incidence.
- At its default (None) the field is not written to the document: no id moves.

Tests: on a made file, the range equals the breaks at three incidences; the refusals.

### 6.5 The craft file `vessels/poc/poc.py`

Axes of the file: those of the Gomboc project, `hs.Axes(forward="+x", starboard="-y",
down="-z")`, as the MiniPOC file. The file has the form of `vessels/minipoc/minipoc.py`
(functions for the front parts, an aft unit and a drive; `craft(p)`; `solve(p)`), with the
source of each number in a comment.

| Part | Definition | Source |
|---|---|---|
| `front_foil` | file C at (6.285, 2.78381935, 0.075); elements `WingOBPort`, `WingIBPort`, `WingIBStbd`, `WingOBStbd`; incidence parameter 2° (-5 to 5); `joint_gap_m=1e-3` | Q4: y is half of the strut spacing 5.5676387 of the file, so the inboard joint is on the centre plane |
| `flap_port`, `flap_stbd` | each over the whole of the two elements of its side (`elements=`, 6.4); limits -9 to 15°; hinge of the file | the two angles of a side are equal in Gomboc, so the whole element moves (the ruling of the present craft file); limits: the controller clamp |
| `front_strut_port`, `front_strut_stbd` | `StrutPort`, `StrutStbd`; `ends_on={"last": wing}`, `end_gap_m={"last": 0.21}` | measured continuation 0.150 m (0.1337 m to the mean surface) at 2 degrees; 0.21 m reaches each end-row node that is over the wing from -5 to 5 degrees (the first crossing needs 0.1754 m at 5 degrees, each node 0.2011 m, the length that the refusal names; with the place rule of stop S2 `moved_m` is 0.0837, 0.1401, 0.1628 and 0.1973 m at -5, 0, 2 and 5 degrees on both sides; Denis 2026-12-21) |
| `yaw_<side>` | joint at the pivot, axis (0, 0, 0.983), limits ±35° | `AftFoil03.bic:10`, `States.bic:42` |
| `rake_<side>` | joint on the yaw joint, same pivot, axis (0, -1, 0), limits -4 to 10° | `AftFoil03.bic:73,103` |
| `elevator_<side>`, `rudder_<side>` | `aft_260706.foil` at (0.563, ±2.8615005, 0.472), on the rake joint; elevator `joint_gap_m=2e-5`, `joint_angle_deg=0.05`; rudder `end_gap_m={"last": 0.06}` | `Parameters.bic:120-123`, `BeamVersion/L.bic:9` |
| `prop_<side>` | at (5.371, ±1.8666055, -1.926735); D 0.55 m; open-water record of 6.6; limits 0 to 29.17 rev/s | `Parameters.bic:127-130`, `Propeller01.bic:13-28,94` |
| `pod_<side>` | the torpedo: nose at (7.785, ±1.8666055, -1.926735), stations from the STL (6.6) | `Propeller01.bic:56-86` |
| body | mass parameter 30 000 kg (16 000 to 30 000); CG (6.518, 0, 1.1411744); gyradius (0.338 x 8.1, 0.195 x 15, 0.191 x 15) | `Parameters.bic:21-28,60-71` |
| actuators | `hs.FirstOrder`: 0.1 s on each flap, rake and yaw; 1.0 s on each propeller | Q6; the values of the FS2 POC model, "assumed" there; no source in the Gomboc project |
| display | `hull.glb`: two copies of `hull_260513_hydrostatics.stl` at y ±3.0288125 | display only; the lateral place is an inference (force centres of the steady state) |

P1, the pivot of the rake and yaw joints (4.5), decided by Denis 2026-12-21 ("yes"): the
origin of the aft file plus `rRotC`, (0.471, ±2.8615005, 0.562). The `Bearings` block is
what moves the foil in Gomboc and the POC sets `rRotC` on purpose (the FS2 POC model reads
it the same way, `fcs_vessels/poc/physical.py:40-42`). The reading that was not taken is the
file origin (0.563, ±2.8615005, 0.472), as the comment of `Parameters.bic` says and as the
MiniPOC file has. The two differ by 0.129 m of pivot place: about 22 mm of elevator place at
10° of rake and 53 mm at 35° of yaw. The craft file holds the offset as one named constant.
The parts of the aft file stay at the file origin (0.563, ±2.8615005, 0.472); only the two
joints are at the pivot. Each draft measurement of section 4 has the pivot at the file
origin.

No sensors (none is in the Gomboc project; the first loop reads the true state). No
`hs.Reference`.

The craft loads for each value of `incidence_deg` from -5 to 5° and of `mass_kg` in its
range; a test loads it at the two ends of each.

### 6.6 Assets (`vessels/poc/assets/`, each with its row in `SOURCES.md`)

- `260723_elliptic_front_C.foil` (sha256 b350d716…), `aft_260706.foil` (994ee930…): byte
  copies from the clone at 4be11b2. `260617_lowermain_front_B.foil` leaves this folder (6.8).
- `poc_propeller_cfd_curves.csv`: the 13 rows of `propCFD.pz.csv` with the header `J,KT,10KQ`
  that `hs.OpenWater.read` needs (the Gomboc header is `P.J,Z.KT,Z.10KQ,Z.Eta_o`), in
  increasing J. A converted copy; `SOURCES.md` says so. `wake_fraction=0.02` (Gomboc takes
  `Va = 0.98 U`). `hs.OpenWater` fits cubics in J and holds the end values outside 0.5 to
  1.35; the craft test states the residuals of the fit (`hs.OpenWater.fit`).
- `torpedo_260513_hydrostatics.stl`: byte copy. The pod stations (x from the nose, radius)
  are measured from it by a small script that `SOURCES.md` names: at each station the radius
  of the circle with the area of the cut. The stations of the FS2 POC model are a cross-check
  only.
- `hull.glb`: made from the hull STL by a script that `SOURCES.md` names, as the SiFly hull.

### 6.7 The solve and the section tables

    hs.Solve(dt_s=0.01, reference_speed_ms=25 kt, speed_range_ms=(15 kt, 35 kt), tables="kept")

- 10 ms and 15 to 35 kt: Q5. Below 15 kt the `step_ratio` gate fails at this step (4.3).
- The craft has four sections with no kept table: `POC_main_260723` with its hinge (flap -9 to
  15°), `StrutSec`, `RudderSec`, `minipoc_aft_elev_v3_root_top`. The builder makes them with
  `make-tables` (NeuralFoil 0.3.3 for the lift, the drag and the moment; XFOIL 6.99 for the
  hinge moment of the flapped section; corrected 2026-12-21, this text said XFOIL for all)
  into the store `~/claude-scratch/stores/xfoil/poc`. The tests that
  need the tables read the folder from `HS_STORE_POC` and skip without it, as the MiniPOC
  tests do with `HS_STORE`.
- The chords are 0.15 to 0.90 m and the band is 7.7 to 18.0 m/s: Reynolds numbers of about
  1e6 to 1.4e7. The builder reports the Reynolds range of each table against this. A range
  that the table tools do not give is a stated limit, not a guess.

### 6.8 What moves on purpose (the readers of the old craft, `recon/blast-radius.md`)

In the commit that replaces the craft:

- `tests/vessels/test_poc.py`: written again for the full craft (part names, file paths and
  hashes, places, limits, the table jobs, hand values from the Gomboc files).
- `vessels/poc/project/craft.json`, `solve.json`: made again (`python -m vessels.projects
  poc`). The POC stays in `FILE_CRAFTS` of `tests/vessels/test_projects.py`: each lifting part
  is from a file under `assets/`.
- The old front-foil craft is the fixture of the section CFD records (`scripts/
  rans_section_cases.py`, `cfd/tests/test_mesh.py`, the `cfd-hinge` example of `README.md`,
  and through them `docs/validation/rans_section.md`, `flap_hinge.md`, `lift.md`). These need
  a craft with one hinged table of section B (`POC_fwd_cfdv7_260507`, key `b138a94c547b9ebe`).
  It moves, with its file B, to `tests/data/crafts/poc_front_b/` under the craft name
  `poc_front_b`, and these three readers point at it. It is no more a vessel: `vessels/`
  holds one POC. The three documents get one line that names the new place; their numbers do
  not change.
- `scripts/validate_free_surface.py` (`POC_EXTENTS`, the block `poc` of
  `docs/validation/free_surface.json`), `src/hydrosandbox/solver/wave_table.py:63-65`
  (docstring) and `tests/solver/test_wave_table.py[poc]`: they read the extents and the P4
  speed of "the POC". The full craft is larger (struts and aft units). The builder measures
  the new values and makes the block again. If the full table does not hold the craft at its
  P4 speed, that is reported with the numbers and decided as a ruling; the grid is not
  widened without a word.
- Texts that say "front foil only": `2026-12-11-sea-design.md:107,590`, the section CFD design
  `:352`. They are records of their date; they stay.
- `tests/baseline/typed_crafts.json`: 0 keys of the POC today. No POC key is added in this
  project.

Acceptance of part A: 0 baseline keys change; `project/craft.json` and `solve.json` of the
MiniPOC, the kitefoil and the SiFly are byte equal.

### 6.9 Acceptance of the craft

1. The two `.foil` assets are byte equal to the files of the clone (hashes in `SOURCES.md`
   and in a test).
2. `hs.mesh(craft, solve)` passes each gate; no junction note; each of the four strut ends has
   a junction record.
3. Lift sign, captive at 25 kt, pitch 0, origin 1.0 m above calm water: each strip of the
   front foil lifts up; the port and the starboard strips are mirror images within a stated
   tolerance; each elevator lifts up at rake 0 (draft: -3025 and -2903 N).
4. Flap sign and place: with both flaps at +5° the lift of each side grows, the strips stay
   mirror images, and the roll moment stays inside the trim tolerance. With one flap at +5°
   the roll moment has the sign of more lift on that side.
5. Trim at 25 kt (12.861 m/s), pitch 0, origin 1.0 m above calm water, the two sides tied,
   yaw 0; flaps, rakes and shafts free. With pitch 0 the base line is 1.0 m above the water at
   each x, so this is the flight height of the Gomboc project (the base line at x 6.285) and
   of the FS2 model. The three solved rows and the three lateral rows are inside their
   tolerances (draft: roll row +5.4 N m of 22). Each health line and build note is listed in
   the record; a line of a new kind is a stop.
6. The propeller at the trim: J is inside 0.5 to 1.35 and the shaft speed is below
   29.17 rev/s. The record states J at the trim and, at 15, 25 and 35 kt, the shaft speeds
   where J is 1.35 and 0.5. From the curve alone: J is 1.35 at 10.2, 17.0 and 23.8 rev/s, and
   at 35 kt the limit of 29.17 rev/s is J 1.10. On the draft the 1.35 end is 15 % below the
   trim shaft speed at 25 kt; project 3 must know this margin.
7. The band: the pitch-0 trim at 18, 20, 30 and 35 kt, each with its flap, rake, shaft speed
   and J, and the distance of each to its limit. The record states the lowest speed of these
   at which the flap is inside its stops. A trim that needs a control beyond its limit is
   reported as that; it is not a failure of project 2.
8. Step time on the real craft (flaps, propellers, pods, kept tables), at the trim of 5,
   measured as `scripts/measure_step.py` does: p50 and p99 against 10 ms. The 6.17 ms of 4.3
   is the time of a draft with no pods and no tables.
9. `vessels/poc/plant.py` builds its run (6.10) and a focused test flies it open loop for 1 s
   of plant time with no stop of the run.
10. The whole test tier one time at the end: `test-all`, `test-ros`.

The record of these results is `docs/validation/poc_craft.md`.

### 6.10 The run file `vessels/poc/plant.py`

The form of `vessels/minipoc/plant.py`: the kept store from `HS_STORE` (as the MiniPOC and
SiFly run files; the tests read `HS_STORE_POC` and set `HS_STORE` for the load; Denis
2026-12-21), the build, the
trim of 6.9 item 5, the run with the true state and the angle or speed of each of the 8
things, the 8 controls with scale 1 (rad and rev/s), `controller_period_s=0.05` (5 steps;
`fcs_vessels/poc/control.py:45`), and `controller_point_m` at the centre of gravity (the
origin of the FS2 POC model is its centre of gravity, `fcs_vessels/poc/physical.py:29-33`).
No sensors. Project 3 can move the controller point and the trim when the FS2 model is
rebuilt on this craft.

## 7. Stated limits of the craft

- No hull force and no hull in the flow: a touch of the water gives no force.
- The actuators are first-order lags. Gomboc has ±10 °/s and one step of 0.02 s on the flaps
  and the rake. The lag values have no source in the Gomboc project.
- The band of 15 to 35 kt is a setting of the mesh and of the wake, not a flight envelope.
  On the draft the level trim at pitch 0 needs a flap beyond its stop below about 18 kt
  (4.4). The Gomboc project gives 4 to 35 kt.
- The front foil is 8.0 mm to starboard of its Gomboc place (Q4), so the craft is symmetric
  where the Gomboc frame is not.
- The torpedo is a drag-only pod; the wing is continuous through it and the strut is
  continued to the wing (4.6, 6.3).
- The propeller curve is held at its end values outside J 0.5 to 1.35. Pitch, blade count and
  shaft angle are not known; the axis is body x.
- The sections below a flap angle of -8° are outside the shapes that the Gomboc file holds
  (-8 to 16°); the HS tables come from NeuralFoil (the hinge moment from XFOIL) on the base
  section with the HS flap rule.
- The part of each strut inside the hull is meshed as the file gives it (Gomboc leaves 0.05 m
  out, `sLBHull`, marked "TODO CHECK" for the front).
- No sensors.

## 8. Calls that I made in this document (each can be overruled)

| Call | Why | Cost if wrong |
|---|---|---|
| Names `joint_gap_m`, `joint_angle_deg`, `end_gap_m`, `elements=` of a flap | plain keyword arguments; no new type | a rename before the merge |
| Rule 4 (a flap over whole elements) is new; it was not in the seven questions | measured on file C: the outboard length moves by 93 µm over the incidence range, `span_m` permits 1e-9 m | without it the POC has no incidence parameter |
| The break rule of a permitted joint is not made a mirror rule | no source for a blend; estimate 9 N m of 22 | it was wrong: the acceptance measured +28.44 N m of roll with both flaps at +5 degrees, a stop; Denis decided the node line rule of 6.2 on 2026-12-21 (the shape rule stays; the node line of the lattice takes the element on the side of the middle; +7.89 N m) |
| The place of a continued end: a break within 0.05 x the end chord of the continued end, else the crossing | the search of today, started from the continued end | with the crossing only, the rudder gives the elevator a strip of 6 µm |
| The strut is continued straight to the wing, not dropped to the nearest point | what the draft measured; lean 0 | the junction is 0.06 m from the foot of the perpendicular |
| P1: pivot of the aft joints = file origin + `rRotC` (decided by Denis 2026-12-21, 6.5) | the `Bearings` block moves the foil | 22 mm of elevator place at 10° of rake, 53 mm at 35° of yaw |
| Yaw limits ±35° (state), not ±25° (autopilot clamp) | the plant has the travel; the controller has its own clamp; the MiniPOC file uses the state too | a yaw command between 25 and 35° is flown and not clipped |
| Flaps over the whole of the two elements | the ruling of the present craft file | the Gomboc stops (1.365 m of 1.822 m outboard) would give 25 % less outboard flap span |
| The old front-foil craft moves to `tests/data/crafts/poc_front_b/` | the section CFD records need it | the alternative deletes it and its three readers lose their POC cases |
| Torpedo x 5.511 to 7.785 (STL in the frame of the propeller block) | 4.5 | 0.14 m of pod place along x; no change of its drag moment arm in z |
| Pod radius = radius of the circle with the area of the STL cut | a body of revolution is what `hs.Pod` holds | the STL is nearly round (±0.1903 m in y and z) |
| Store `~/claude-scratch/stores/xfoil/poc`, variable `HS_STORE_POC` | the store of the old POC section is there | a path |
| Plant run file with `controller_point_m` at the centre of gravity | the FS2 POC model has its origin there | project 3 moves it |
| Acceptance trim at pitch 0 | the base line is then 1.0 m above the water at each x | project 3 can choose another trim |

## 9. What is left to the builder

The private functions and their order; where the build note of 6.2 is kept; whether the snap
takes the stated length as a limit or the mesh continues the shape before the snap (the rule
of 6.3 holds for both); the count of pod stations; the script that makes `hull.glb`; the
tolerance values of the tests of 6.9 items 3 and 4 (each stated with its measured value); the
ranges of the section tables; the form of `docs/validation/poc_craft.md`. Each ruling goes to
the ledger with its cost.

## 10. Constraints

- Body FSD in the HS core; the craft file is in the Gomboc axes and HS turns it.
- No new physics. Rule 3 is geometry; the pod drag and the open-water record are the models
  that exist.
- A number with no origin has the words "no source". No value of the fcs-sandbox2 validation
  is a reference.
- `~/chGit/poc_sim` and the clone are read only. FS2 does not change in this project.
- One heavy job at a time, under a memory limit; 1 GB of the GPU stays free. The whole test
  tier one time, at the end.
- Nothing is merged or pushed without the word of Denis.

## 11. Risks

- The step time with pods and tables is not measured; the margin of the draft is 3.8 ms of
  10 ms.
- XFOIL (the hinge moment only) at Reynolds numbers of 1e7 and on a 16 % section with a flap
  at 15° can fail to converge at some angles; the hinge table then has gaps that the report
  must name (built: 835 of 3066 hinge points, `docs/validation/poc_craft.md` section 1).
- The full wave table (grid from the MiniPOC and the kitefoil) may not hold the full craft at
  its P4 speed (6.8).
- The drag of the real craft moves the trim J away from 1.15; if the trim needs more than
  29.17 rev/s at 35 kt, the band of project 3 is narrower than the band of the solve (the FS2
  survey of the old model found 1 % of thrust in hand at 35 kt).
- A permitted angle at a joint (6.2) meets code that reads the strict value (the loft rule).

## 12. Open after project 2

The FS2 POC model on this craft and the loop (project 3); a rate-limit actuator; the hull
force and speeds below 15 kt; sensors of the POC; the helm limit (±25 or ±35); the flap
stops of the Gomboc project.
