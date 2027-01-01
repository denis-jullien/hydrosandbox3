# The checks of the POC craft

Design: `docs/superpowers/specs/2026-12-21-poc-craft-design.md`. Plan:
`docs/superpowers/plans/2026-12-21-poc-craft.md`. Each section holds the results of one task of
the plan. Each number comes from a log or from a table file that the section names. Sections 9
to 13 make the record complete (Task 11): the acceptance items, the stated limits, the rulings
of the run with their cost, the whole tiers and the check of the learnings.

The craft: `vessels/poc/poc.py`. It is the full POC: a front foil with 2 flaps and 2 struts,
2 aft units (elevator and rudder), 2 propellers and 2 pods. The source is the Gomboc project at
commit `4be11b2`, beam C, date 2026-12-21.

The time step: the numbers of this document are at 10 ms, the step of the craft file until
2026-12-22. The step is now 12.5 ms with the same mesh (364 rings, 82 strips). `poc_loop.md`,
section 10, compares the two steps. Since 2027-01-01 each rudder has 8 rings on the chord and 11 strips
(476 rings, 88 strips in all; `poc_loop.md`, section 12). The numbers of this document are with the
mesh before.

## 1. The section tables

The craft uses `hs.Solve(tables="kept")`. Its solve reads the drag tables from a store. The store
of the POC is `~/claude-scratch/stores/xfoil/poc` (`HS_STORE_POC`). It held one table before
this task: the table of the old section B (key `b138a94c547b9ebe`). That table stays. It is not a
table of the full craft.

Steps (README, "The drag tables step"):
1. `hs.tables_needed(craft, solve, store=hs.Store(<store>))` gave 4 jobs.
2. Each job was written alone with `write_jobs`, and the field `store` of the file was set to the
   store of the POC. The 4 files and their logs are in
   `~/claude-scratch/2026-12-21/poc-craft/tables/` (`job<n>-<key>.json`, `job<n>-<key>.log`,
   `progress.log`).
3. One job at a time: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 pixi run -e tables make-tables <jobs file>`.

The tables hold NeuralFoil 0.3.3 (size xlarge) values for lift, drag and moment. The table of the
flapped section also holds the hinge moment from XFOIL (`scripts/xfoil_hinge.py`). All 4 tables
use `n_crit` 9 and a trip at x/c 0.05, and an incidence axis of -16 to 20 deg in 73 steps (0.5
deg).

| Section | Key | Parts | Hinge x/c | Flap range | Reynolds range | Reynolds nodes | Make time |
|---|---|---|---|---|---|---|---|
| `POC_main_260723` | `ab3d29d070b9db0b` | `front_foil` | 0.6391 | -9 to 15 deg, 6 nodes | 2.097e6 to 1.995e7 | 7 | 4 s |
| `StrutSec` | `bb95c3d79c565093` | `front_strut_port`, `front_strut_stbd` | no flap | none | 2.966e6 to 1.678e7 | 6 | 1 s |
| `RudderSec` | `47bcc1a857b58ab4` | `rudder_stbd`, `rudder_port` | no flap | none | 1.763e6 to 1.411e7 | 7 | 1 s |
| `minipoc_aft_elev_v3_root_top` | `3641f46e910ac018` | `elevator_stbd`, `elevator_port` | no flap | none | 1.049e6 to 9.976e6 | 7 | 4 s |

Source of each row: the job line of `hs.tables_needed` and the log of its job. The times are
those of `progress.log` (wall time of the command, with the start of pixi). The flap nodes of
the main section are -9.00, -4.20, 0.60, 5.40, 10.20 and 15.00 deg (file `ab3d29d070b9db0b.npz`).

Reynolds range against the band. The chords are 0.15 to 0.90 m and the band is 7.7 to 18.0 m/s:
Reynolds numbers of about 1e6 to 1.4e7 (spec 6.7). The ranges that the tool gave are in the
table. Each range is a stated limit of its table: a point outside it has no table value. All
four ranges are of NeuralFoil and the grid of the maker (factor 2 to the power 0.25).
- The lowest Reynolds number of the table set is 1.049e6 (the elevator). It is the lowest of
  the set.
- The highest is 1.995e7 (the main section). It is above the 1.4e7 of the band estimate.
- The ranges come from the chords of the parts and the band of the solve (`table_jobs`). The
  document does not check them against a flight: the flight is in a later section.

The incidence range of all four tables is -16 to 20 deg. This range is given by the maker, not by
a run of XFOIL.

Confidence of NeuralFoil (the field `confidence` of the table). There are two minima for each
table:
- The minimum of the whole table file, free and tripped, over all the incidences. Source: the
  `.npz` file.
- The minimum of the branch of the solve. The solve of the craft uses the tripped setting (the
  health line `viscous_setting`). The branch of a cell holds only the part of the incidence sweep
  from the smallest to the largest lift (`branch_of`). Source: the job log (line `tripped`). The
  cell comes from `branch_of` on the `.npz` file
  (`~/claude-scratch/2026-12-21/poc-craft/task9/minima.py`).

| Table | Whole file: minimum, cell | Tripped branch: minimum, cell |
|---|---|---|
| `ab3d29d070b9db0b` (`POC_main_260723`) | 0.0004: tripped, flap 15 deg, Re 1.995e7, incidence 20 deg | 0.040: flap 15 deg, Re 1.995e7, incidence 16.5 deg |
| `bb95c3d79c565093` (`StrutSec`) | 0.034: tripped, Re 2.966e6, incidence 20 deg | 0.242: Re 2.966e6, incidence 16.5 deg |
| `47bcc1a857b58ab4` (`RudderSec`) | 0.007: tripped, Re 1.763e6, incidence 20 deg | 0.183: Re 1.763e6, incidence -13.5 deg |
| `3641f46e910ac018` (`minipoc_aft_elev_v3_root_top`) | 0.511: tripped, Re 9.976e6, incidence 20 deg | 0.511: Re 9.976e6, incidence 20 deg |

The solve reads the branch minimum. Each tripped branch minimum below 0.5 gives one health line
`drag_table_low_confidence` (the limit `CONFIDENCE_NOTE` 0.5 of
`src/hydrosandbox/solver/drag_tables.py`): the main section, the strut and the rudder.

Open sweep ends (job log, lines `free` and `tripped`; the cells are the pairs of a flap node and a
Reynolds node). A cell is open on one side when the smallest or the largest lift of its sweep is
at an end of the incidence axis. Then the sweep does not reach the stall on that side, and outside
the sweep the drag is the end value. This is a stated limit of each table.

| Table | Cells | Free: open low, open high | Tripped: open low, open high |
|---|---|---|---|
| `ab3d29d070b9db0b` (`POC_main_260723`) | 42 | 40, 14 | 39, 14 |
| `bb95c3d79c565093` (`StrutSec`) | 6 | 6, 3 | 6, 3 |
| `47bcc1a857b58ab4` (`RudderSec`) | 7 | 6, 2 | 5, 2 |
| `3641f46e910ac018` (`minipoc_aft_elev_v3_root_top`) | 7 | 7, 2 | 7, 2 |

### 1.1 Points with no convergence

NeuralFoil gives a value at each node of the 3 tables with no flap and of the lift, drag and
moment of the flapped table (no NaN in `cl`, `cd`, `cm`, `confidence` of the 4 files). The
points of XFOIL are the hinge moment of the main section only.

Log of the main section: `42 of 42 sweeps ended by a kill {'failed': 1, 'nan': 60}`. The table
has `ch` and `ch_cl` on 6 flap nodes, 7 Reynolds nodes and 73 incidences: 3066 cells. After the
hinge step:
- 12 holes were filled by the maker (`ch_filled` 12), 0 cells are empty (`ch_empty` 0).
- 835 of 3066 cells (27 %) have no value (NaN in `ch` and `ch_cl`): XFOIL gave no converged
  point there, and the maker did not fill them.
- Largest `|ch_cl - cl|` (job log): 0.0130 within 5 deg at the flap node nearest 0 (the field
  `ch_cl_gap` of the table); 0.1111 over the whole table at flap 15 deg, Re 1.371e7, incidence
  2 deg.

The cells with no value, by flap node (of 511 each): -9.00 deg 151, -4.20 deg 112, 0.60 deg 145,
5.40 deg 131, 10.20 deg 134, 15.00 deg 162. By Reynolds node (of 438 each, 2.097e6 first): 111,
116, 120, 111, 124, 125, 128.

The incidence band where each flap node has a hinge value at all Reynolds numbers (file
`ab3d29d070b9db0b.npz`):

| Flap node | Incidence with a value at all 7 Reynolds nodes | Incidence with a value at one node or more |
|---|---|---|
| -9.00 deg | -9.5 to 15.0 deg | -11.0 to 15.5 deg |
| -4.20 deg | -6.5 to 14.0 deg | -13.5 to 20.0 deg |
| 0.60 deg | -13.0 to 12.0 deg | -13.5 to 13.0 deg |
| 5.40 deg | -16.0 to 10.0 deg | -16.0 to 11.0 deg |
| 10.20 deg | -16.0 to 10.0 deg | -16.0 to 11.0 deg |
| 15.00 deg | -16.0 to 8.0 deg | -16.0 to 9.0 deg |

(The first and last values of the incidence of the cells with a value; a cell with no value can be
inside the range.) The hinge moment is a limit of the table outside these bands: the table gives
no hinge value there.

The bands are a stated limit. This document makes no claim on how a flight uses a cell with no
value.

The 3 tables with no flap have no hinge.

Table with no hinge and no XFOIL point: `StrutSec`, `RudderSec` and
`minipoc_aft_elev_v3_root_top` have 0 XFOIL points. Their count of points with no convergence
is 0 by this definition.

### 1.2 The check

Run `~/claude-scratch/2026-12-21/poc-craft/tables/check.py`, log `check.log`, with the 3 stores in
the environment (`HS_STORE`, `HS_STORE_SIFLY`, `HS_STORE_POC`):

- `hs.tables_needed(craft, solve, store=hs.Store(<store of the POC>))` gives `()`: no job.
- `hs.build(craft, hs.mesh(craft, solve), solve, store=hs.Store(<store of the POC>))` with
  `tables="kept"` works. Mesh time 0.15 s, build time 2.24 s (one run, warm file cache; the time
  is not a gate).
- The mesh gives 4 notes, all of one kind: the joint of two elements is inside its declared
  tolerance (rule 2 of the spec): `front_foil` 2 joints (leading edges 0.000129 m apart, chords
  0.00052 m apart, `joint_gap_m` 0.001 m, `joint_angle_deg` 0) and the two elevators 1 joint
  each (leading edges 1.26e-05 m apart, 0.0304 deg, `joint_gap_m` 2e-05 m, `joint_angle_deg`
  0.05). The build gives no other note and no health line (a health line comes in a march, not
  in the build).

## 2. The acceptance at 25 kt: how the numbers were made

Sections 2 to 6 hold the results of items 2 to 7 of spec 6.9 (Task 9 of the plan).

Each number in sections 2 to 6 comes from the record file
`~/claude-scratch/2026-12-21/poc-craft/task9/poc_craft_record.json`. The record file is not in
the repository. The script `scripts/poc_craft_record.py` makes it:

    HS_STORE_POC=~/claude-scratch/stores/xfoil/poc \
      pixi run python scripts/poc_craft_record.py --store $HS_STORE_POC --out <record file>

The script loads `vessels/poc/poc.py` with the solve of the file (dt 10 ms, band 15 to 35 kt,
free surface "wave", `tables="kept"`) and builds the simulator with the store of the POC. It ran
on the branch `poc-craft` at commit `3a3e4b5b` (the node line rule at a joint, section 4.1), in
26 s. Body axes: +x forward, +y starboard, +z down. Forces in N, moments in N m about the body
origin (the point of the trim rows, `hs.rows`).

The tests are in `tests/vessels/test_poc_flight.py` (7 tests, marks `gpu` and `plant_run`; they
need `HS_STORE_POC`). A test process uses the coarse wave table (`tests/conftest.py`), so the
values in the comments of the tests differ a little from the values of this document (for
example the roll row of the trim: +5.857 N m in the test, +5.844 N m here).

## 3. The mesh (item 2)

`hs.mesh(craft, solve)`: 58 gates, 0 failed. No warning and no junction note.

Each of the four strut ends has a junction record:

| Part | End | Other part | Node line | Moved |
|---|---|---|---|---|
| `front_strut_port` | 1 | `front_foil` | 5 | 0.16280 m |
| `front_strut_stbd` | 1 | `front_foil` | 13 | 0.16281 m |
| `rudder_stbd` | 1 | `elevator_stbd` | 8 | 0.04980 m |
| `rudder_port` | 1 | `elevator_port` | 8 | 0.04980 m |

The lattice has 364 bound rings and 82 strips (the front foil 18 strips of 6 rings).

Build notes: 4, all of rule 2 (a joint inside its declared tolerance). The two joints of the
front foil: leading edges 0.000129 m apart, chords differ by 0.00052 m, trailing edges 0.000391 m
apart (`joint_gap_m` 0.001 m). The joint of each elevator: leading and trailing edges 1.26e-05 m
apart, a turn of 0.0304 deg (`joint_gap_m` 2e-05 m, `joint_angle_deg` 0.05).

## 4. The captive cases (items 3 and 4)

Captive at 25 kt (12.861 m/s), pitch 0, the body origin 1.0 m above calm water, rake 0, yaw 0.
The strip force is the lattice force plus the section drag of the strip.

Item 3, flaps at 0:
- Each strip of the front foil lifts up: the force z of a strip is from -17537.5 N (beside the
  centre plane) to -7131.3 N (the narrow strip beside a strut junction).
- The port and the starboard strips are mirror images within 0.528 N (x and z equal, y
  opposite). The lift of the port half is 121923.3 N, of the starboard half 121921.5 N.
- Each elevator lifts up at rake 0: force z -3380.7 N (port) and -3381.0 N (starboard). The
  draft had -3025 and -2903 N.
- Total roll moment +4.93 N m.

Item 4, both flaps at +5 deg:
- The lift of each side grows: port 121923.3 to 196088.1 N, starboard 121921.5 to 196085.2 N.
- The strips stay mirror images within 0.855 N.
- The roll moment is +7.89 N m. The tolerance of the roll row of the trim is 22.04 N m: inside.
- The elevators then give a force down: +1918.4 N (port) and +1917.9 N (starboard). Item 4
  does not ask for this value, and its cause was not measured.

Item 4, one flap at +5 deg: the port flap gives +98447.9 N m and the starboard flap -98434.9 N m.
More lift on the port side (y < 0, a force toward -z) gives a roll moment y Fz > 0 about +x (the
starboard side goes down). So the sign is that of more lift on the side of the flap.

The lift of the other side also moves with one flap at +5 deg (the same record file; the front
strips, the half of the side less the case with flaps 0). Port flap: the port half +67148.4 N,
the starboard half +7200.2 N. Starboard flap: the starboard half +67147.4 N, the port half
+7200.2 N. The share of the other side is 0.107 of the side of the flap. Its cause was not
measured. The test `test_one_flap_at_5_degrees_rolls_away_from_its_side` has the limit
`OTHER_SIDE_LIFT_SHARE` 0.2 on this share (no source, a test limit; Task 14). The trim test has
the guard `ROLL_GUARD_NM` 12.0 N m on the roll row (no source, a test limit; Task 14).

The health lines of each captive case are of three kinds: `viscous_setting`,
`drag_table_low_confidence` and `drag_table_open_sweep` (section 5.3).

### 4.1 Before and after the node line rule at a joint

The first acceptance run (Task 9, 2026-12-21) failed item 4: with both flaps at +5 deg the roll
moment was +28.44 N m, above 22.04 N m. The front foil gave the roll (+30.69 N m), and its viscous
part was 0. The lattice was a mirror to 0.053 mm at each node line except one: at the starboard
joint of the inboard and the outboard element the node line had the chord of the outboard element
(0.888000 m), and at the port joint the chord of the inboard element (0.888520 m). The two strip
pairs beside that node line gave 11.3 of 18.7 N m of roll at flaps 0.

Denis ruled on 2026-12-21 (spec 6.2, "The node line of the lattice at a joint"; commit
`3a3e4b5b`): for a part that declares a joint tolerance, the node line at joint j of n takes the
element before the joint when 2j > n. On the POC only the node line at the starboard joint of the
wing moves. The shape, the loft and the section tables do not change.

| Value | Before the rule | After the rule |
|---|---|---|
| Roll row of the 25 kt trim | +18.55 N m | +5.84 N m |
| Yaw row of the 25 kt trim | -20.43 N m | -2.01 N m |
| Sway row of the 25 kt trim | -2.531 N | -0.231 N |
| Captive roll, flaps 0 | +17.34 N m | +4.93 N m |
| Captive roll, both flaps +5 deg | +28.44 N m | +7.89 N m |
| Strip mirror error, flaps 0 / +5 deg | 3.42 / 5.50 N | 0.528 / 0.855 N |
| Yaw row of the 18 kt / 20 kt trim | -25.21 / -22.92 N m | -2.31 / -1.98 N m |
| Sway row of the 18 kt / 20 kt trim | -3.47 / -3.05 N | -0.33 / -0.27 N |

The "before" values come from the record of the first run (record file of the same script,
`task9/poc_craft_record_before_joint_rule.json`). The strip places of the front foil are a mirror
within 4.6e-5 m before and after the rule.

A roll row of about +5.8 N m stays at the 25 kt trim (and +6.3 to +6.9 N m in the band, section
6). Its cause was not measured. At the trim the front foil gives +6.83 N m of it.

## 5. The trim at 25 kt (item 5)

The trim: 25 kt (12.861 m/s), pitch 0, the body origin 1.0 m above calm water, the two sides
tied, yaw 0; flaps, rakes and shafts free. With pitch 0 the base line is 1.0 m above the water at
each x. The trim solved in 607 steps with 2 corrections and no fall back (conditioning 0.168,
weakest unknown `rake_port_cmd`). Weight 294199.5 N, buoyancy 11562.2 N.

| Row | Left | Tolerance | Inside |
|---|---|---|---|
| force_x | +0.0454 N | 2.942 N | yes |
| force_y | -0.2308 N | 2.942 N | yes |
| force_z | +0.0690 N | 2.942 N | yes |
| moment_x (roll) | +5.844 N m | 22.04 N m | yes |
| moment_y (pitch) | +1.210 N m | 22.04 N m | yes |
| moment_z (yaw) | -2.007 N m | 22.04 N m | yes |

The controls (the same on both sides):

| Control | Value | Limits | Distance to the nearer limit |
|---|---|---|---|
| Flap | 1.216 deg | -9 to 15 deg | 10.216 deg |
| Rake | 0.434 deg | -4 to 10 deg | 4.434 deg |
| Yaw | 0 (pinned) | -35 to 35 deg | 35 deg |
| Shaft | 23.247 rev/s | 0 to 29.17 rev/s | 5.923 rev/s |

With no section tables (Task 7) the shaft was 19.89 rev/s and the flap 1.50 deg. The section drag
and the pod drag give the difference.

### 5.1 The loads of each part at the trim

One step from the trim state, the six body velocities held. Lattice force plus section drag.
All values are finite.

| Part | Fx | Fy | Fz | Mx |
|---|---|---|---|---|
| `front_foil` | -12879.8 | -0.0 | -280508.2 | +6.8 |
| `front_strut_port` | -1446.6 | -6590.3 | +2593.6 | +5576.2 |
| `front_strut_stbd` | -1446.6 | +6590.0 | +2593.6 | -5575.9 |
| `elevator_stbd` | -816.4 | +33.9 | -3659.8 | -11181.9 |
| `rudder_stbd` | -790.5 | -1832.9 | +1.5 | +3149.3 |
| `elevator_port` | -816.4 | -33.9 | -3659.3 | +11180.3 |
| `rudder_port` | -790.5 | +1833.0 | +1.4 | -3149.3 |
| `prop_stbd`, `prop_port` | +10094.3 each | 0 | 0 | 0 |
| `pod_stbd`, `pod_port` | -600.9 each | 0 | 0 | 0 |

### 5.2 The aft unit: the elevator and the rudder at the trim

No mesh gate reads the step of 1.47 mm between the end of the elevator ring and the rudder foot
(spec 6.3, Denis 2026-12-21). So this record states the loads of the aft unit at the trim:

- Elevator lift: 3659.8 N (starboard) and 3659.3 N (port).
- Rudder side force: -1832.9 N (starboard) and +1833.0 N (port). Each is toward the centre plane.

A statement, not a ruling. Each of the four values is finite. The two sides agree to 0.4 N
(elevator) and 0.03 N (rudder). The values of the same parts in other cases, for comparison:

| Case | Elevator lift (stbd, port) | Rudder side force (stbd, port) | File |
|---|---|---|---|
| This trim (tables, flap 1.216 deg, rake 0.434 deg) | 3659.8, 3659.3 N | -1832.9, +1833.0 N | the record file |
| Captive, flaps 0, rake 0 (section 4) | 3381.0, 3380.7 N | -1220.4, +1220.4 N | the record file |
| Trim of Task 7 (no tables, before the joint rule) | 3898.4, 3898.0 N | -1920.3, +1920.3 N | `~/claude-scratch/2026-12-21/poc-craft/gate_b.json` (`loads_at_trim`) |

In the three cases the rudder side force of each side is toward the centre plane. This document
does not measure if the size of each value is right for the part (the area and the incidence of
each part were not measured), so it makes no claim of proportion.

### 5.3 The health lines and the build notes of the trim

The trim has 20 health lines, all build notes, of three kinds:
- `viscous_setting`: the tripped setting, viscosity 1.189e-06 m2/s, 4 tables.
- `drag_table_low_confidence` (5 lines): `front_foil` 0.0398 at flap 15 deg, Re 2e7; each front
  strut 0.242 at Re 2.97e6; each rudder 0.183 at Re 1.76e6 (the tripped branch minima of
  section 1).
- `drag_table_open_sweep` (14 lines, low and high for each of the 7 lifting parts): main section
  39 and 14 of 42 cells, strut 6 and 3 of 6, elevator 7 and 2 of 7, rudder 5 and 2 of 7.

One step from the trim gives the same lines and one more kind: `wave_part_unsteady` (the steady
wave part in unsteady motion is a stated limit, free-surface design 12).

These four kinds are all in `docs/validation/minipoc_loop.md:225-227` (the plant lines of
`mp_rt_lqi`).
No line of a new kind comes at the trim. The build notes of the mesh are those of section 3.

## 6. The propeller and the band (items 6 and 7)

### 6.1 The propeller at the trim

J at the trim is 0.9858 (`(1 - w) U / (n D)`, w 0.02, D 0.55 m; `PropellerLoad.advance_ratio`
gives the same value). It is inside the curve, J 0.5 to 1.35. The shaft speed 23.247 rev/s is
below 29.17 rev/s. Thrust 10094.3 N, torque 1253.8 N m and power 183.1 kW on each propeller.

The shaft speeds at the ends of the curve (`n = 0.98 U / (J 0.55)`):

| Speed | Shaft at J 1.35 | Shaft at J 0.5 | J at 29.17 rev/s |
|---|---|---|---|
| 15 kt | 10.185 rev/s | 27.499 rev/s | 0.4714 |
| 25 kt | 16.975 rev/s | 45.832 rev/s | 0.7856 |
| 35 kt | 23.765 rev/s | 64.165 rev/s | 1.0999 |

At 25 kt the J 1.35 end (16.975 rev/s) is 27 % below the trim shaft speed. Project 3 must know
this margin. At 15 kt the shaft limit gives J 0.47, below the end of the curve (the curve is
held at its end values outside J 0.5 to 1.35, spec section 7).

### 6.2 The band

The trim of section 5 at 18, 20, 30 and 35 kt (pitch 0, height 1.0 m, flaps free). The trim
solver does not stop at a limit. Each trim solved with no fall back.

| Speed | Flap (to the stop) | Rake (to the stop) | Shaft (to 29.17) | J | Steps |
|---|---|---|---|---|---|
| 18 kt | 10.813 deg (4.187) | 3.663 deg (6.337) | 21.465 rev/s (7.705) | 0.7687 | 903 |
| 20 kt | 6.880 deg (8.120) | 2.382 deg (6.382) | 21.430 rev/s (7.740) | 0.8555 | 749 |
| 25 kt | 1.216 deg (10.216) | 0.434 deg (4.434) | 23.247 rev/s (5.923) | 0.9858 | 607 |
| 30 kt | -1.688 deg (7.312) | -0.584 deg (3.416) | 26.278 rev/s (2.892) | 1.0465 | 454 |
| 35 kt | -3.387 deg (5.613) | -1.040 deg (2.960) | 29.825 rev/s (-0.655) | 1.0757 | 394 |

The rows of the band are all inside their tolerances (2.942 N and 22.04 N m):

| Speed | force_x | force_y | force_z | moment_x | moment_y | moment_z |
|---|---|---|---|---|---|---|
| 18 kt | -0.12 | -0.33 | +0.57 | +6.94 | -2.85 | -2.31 |
| 20 kt | +1.45 | -0.27 | +0.89 | +6.59 | +2.29 | -1.98 |
| 30 kt | -1.69 | -0.26 | +0.71 | +6.32 | +9.28 | -1.87 |
| 35 kt | -0.01 | -0.28 | +0.03 | +6.45 | +0.37 | -1.79 |

- The flap is inside its stops at each of the four speeds. So the lowest of these speeds at
  which the flap is inside its stops is 18 kt (10.813 deg, 4.187 deg from the stop of 15 deg).
  Speeds below 18 kt were not trimmed.
- At 35 kt the shaft needs 29.825 rev/s, 0.655 rev/s beyond its limit of 29.17 rev/s. The trim
  gives the line `trim_outside_limits` for each propeller ("outside its limits (0, 29.17) rev/s;
  the trim does not clip it"). This is a fact of the craft at 35 kt and pitch 0, not a failure
  of the acceptance (spec 6.9 item 7).
- At 35 kt the trim also gives one line `wake_on_plane`: "2 free wake nodes were above the plane
  and were put on the plane (rule of free-surface design 5.7, no source)". The line comes at 35
  kt only: the record has it at no other band speed and not at the 25 kt trim. The line has no
  subject, so the record does not tell to which part the 2 nodes belong. Its cause on the POC was
  not examined. It is an open point for Denis.
- At 18, 20 and 30 kt the lines are of the three kinds of section 5.3 only.

A ruling of this run (the controller of the plan, 2026-12-21; not a fact of the design): the
rule "a line of a new kind is a stop" is item 5 of spec 6.9, the acceptance trim at 25 kt. The
band trims are item 7, which says that a trim that needs a control beyond its limit is reported
and is not a failure of project 2. So the line `trim_outside_limits` at 35 kt is item 7 as
written. The line `wake_on_plane` at 35 kt is reported as an open point, not as a stop. Neither
kind is in `docs/validation/minipoc_loop.md`.

## 7. The run file (item 9)

The run file `vessels/poc/plant.py` (spec 6.10, Task 10 of the plan) loads `vessels/poc/poc.py`,
builds the simulator with the store of `HS_STORE` and no sensors, and solves the trim of
section 5 with the same calls as `tests/vessels/test_poc_flight.py`. The run:

- The states: the 13 values of the true state, then the angle of each flap and joint and the
  speed of each propeller, in the order of the craft (21 states). Each scale is 1.
- The controls: the 8 controls of the craft, in the order of the craft: `flap_port_cmd`,
  `flap_stbd_cmd`, `yaw_stbd_cmd`, `rake_stbd_cmd`, `yaw_port_cmd`, `rake_port_cmd`,
  `prop_stbd_cmd`, `prop_port_cmd`. Each scale is 1 (rad and rev/s).
- The controller period: 0.05 s, the sample period of the FS2 POC controller
  (`fcs_vessels/poc/control.py:45`). With dt 0.01 s this is 5 plant steps.
- The controller point: the centre of gravity of the craft, body (6.518, 0, -1.1411744) m from
  the body origin. The run file reads it from the body of the craft (`craft.body.cg_m`).
  Changed on 2026-12-22 (commit `4dc64f7c`): the controller point is now the origin of the FS2 POC
  model, body (6.495, 0, -1.72875) m, a constant of the run file; see `poc_loop.md`.

Open point for project 3: the centre of gravity of the HS craft and that of the FS2 POC model
are not the same.
- The HS craft (`vessels/poc/poc.py`, `hs.Body`; decision 2 of the owner of 2026-12-20,
  `2026-12-21-poc-craft-design.md` section 2: "z 1.141 m ... not 1.729 of July"): x 6.518 m,
  z 1.1411744 m (0.9911744048 + 0.15, Gomboc `Parameters.bic:3-5, 26-28`), in the axes of
  `poc.py` (z up) from its file origin.
- The FS2 POC model (FS2 `packages/fcs-vessels/src/fcs_vessels/poc/physical.py:23-24`): `CG_X`
  6.495 m, `CG_Z` 1.72875 m ("m above the baseline").
- The differences: the FS2 x is 0.023 m less (aft) than the HS x; the FS2 z is 0.58758 m more
  than the HS z.
- The datum of the FS2 z value was not checked against the file origin of `poc.py`.

The values of this section come from the record file
`~/claude-scratch/2026-12-21/poc-craft/measure/plant_run_1s.json`. The script
`~/claude-scratch/2026-12-21/poc-craft/task10/flight_record.py` made it (not in the repository).
It loads the run file with `HS_STORE` set to the store of the POC
(`~/claude-scratch/stores/xfoil/poc`) and flies the run in the plant core (`hs.plant.Plant`).
It ran on the branch `poc-craft` at commit `b412a6f5` with the files of Task 10 not yet
committed, outside a test process (so with the full wave table). The deferred minor P163 (these
numbers come from a scratch script at a commit before the Task 10 files) is done for section 8
only: section 8 has a new measure with the committed script (2026-12-22). The numbers of this
section were not made again.

The trim of the run: flap 1.216 deg, rake 0.434 deg, shaft 23.247 rev/s (the values of
section 5). The rule of the plant (`hs.plant.findings_of`) gives no stop for the trim. Its 20
notes are the build notes of section 5.3 (`viscous_setting`, `drag_table_low_confidence`,
`drag_table_open_sweep`).

The open-loop flight: the plant gets the command of the trim one time in each controller
period (at steps 0, 5, 10 and so on) and makes 100 steps (1 s of plant time). The record file
holds the last record and the totals: after step 100 the command is active and the record has
no note, so the run did not stop. The checks of each step (each step active, no note
"faulted", each state finite) are in the test
`test_the_run_flies_open_loop_for_one_second_with_no_stop`; it runs with the coarse wave table
(`tests/conftest.py`). After 1 s:

| Value | At the start | After 1 s |
|---|---|---|
| Height of the body origin (NED z) | -1.0 m | -0.99999973 m |
| Surge | 12.861111 m/s | 12.861109 m/s |
| Sway | 0 | +2.16e-5 m/s |
| Roll rate | 0 | +5.50e-6 rad/s |
| Flap angle (each) | 0.021220 rad (1.216 deg) | 0.021220 rad |
| Shaft speed (each) | 23.247 rev/s | 23.247 rev/s |

The health lines of the 100 steps are of four kinds:

| Kind | Lines in 100 steps | Where the kind is known |
|---|---|---|
| `viscous_setting` | 100 | a kind of the trim (section 5.3) |
| `drag_table_low_confidence` | 500 | a kind of the trim (section 5.3) |
| `drag_table_open_sweep` | 1400 | a kind of the trim (section 5.3) |
| `wave_part_unsteady` | 100 | not a kind of the trim; section 5.3 names it for one step from the trim, and `docs/validation/minipoc_loop.md:225-227` (the plant lines of `mp_rt_lqi`) has it |

No line of a kind outside these four comes in the 100 steps.

The tests are in `tests/vessels/test_poc_plant.py` (4 tests). Three of them need
`HS_STORE_POC` (marks `gpu` and `plant_run`); they load the run file one time with `HS_STORE`
set to it. The refusal test (no `HS_STORE`) needs no store.

## 8. The step time on the real craft (item 8)

The step time of the real craft: flaps, propellers, pods and the kept section tables, at the
trim of section 5 (the trim of the run file). The script `scripts/measure_step.py`, case `poc`.
The controller ran it on 2026-12-22 with the committed script, at head `48a9a0d3` (the field
`run.commit` of the file):

    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
      pixi run python scripts/measure_step.py --store ~/claude-scratch/stores/xfoil/poc \
      --craft poc --out ~/claude-scratch/2026-12-22/poc-minors/measure/step_real.json

The case uses the solve of the craft file: dt 0.01 s, free surface "wave" with the full wave
table (key `df5ad192...`), the body origin 1.0 m above calm water, lift setting "factors". The
six body velocities are held. The command has the default counts of the script: 100 steps to
warm up (`--warm`), then 1000 timed steps (`--steps`); the file does not hold the counts. Each
number of this section comes from
`~/claude-scratch/2026-12-22/poc-minors/measure/step_real.json` (not in the repository; its one
line of log `step_real.log` beside it gives the same values), except the GPU memory of the last
paragraph. The top fields of the file (`lift` "factors", `free_surface` "wave", `height_m` 1.0)
are now those of this run (Task 14, P162).

The mesh: 364 bound rings, 82 strips, 277 wake rows (the fields of the case; the counts of the
draft, design 4.3).

| | p50 | p90 | p99 | mean |
|---|---|---|---|---|
| Step time | 6.352 ms | 6.402 ms | 6.438 ms | 6.357 ms |

The median and the p99 are below the time step of 10 ms (median 63.5 % of it, p99 64.4 %). The
split of the mean step (a second pass with a synchronize after the graph): graph 5.768 ms,
inputs 0.097 ms, other host work 2.015 ms, overlap 1.524 ms.

The earlier measure (Task 10, commit `b412a6f5` with the files of Task 10 not yet committed,
file `~/claude-scratch/2026-12-21/poc-craft/measure/step_real.json`, load average 0.52) gave
p50 6.340, p90 6.376, p99 6.427 and mean 6.346 ms.

The draft with no pods and no tables had 6.166 ms (design 4.3). The real craft is 0.186 ms
(3.0 %) slower. This document does not split the difference into the pods and the tables.

The run: NVIDIA GeForce RTX 5060 Ti, Warp 1.19.0, load average 0.62 (the first of the three
values of `run.load_average`). On the GPU before the run (`nvidia-smi`, read by the
controller): 1105 MiB used, 14743 MiB free. This is a reading of the controller in its session
(`nvidia-smi`), not stored in a file. The list of the processes was not read.

## 9. The acceptance items of design 6.9

Design 6.9 has 10 items. The table gives each item with its result, its numbers, the section of
this document that holds them and the command that made them. The record files of the commands
are not in the repository (`~/claude-scratch/2026-12-21/poc-craft/`).

| Item | What | Result | Numbers | Section | Command |
|---|---|---|---|---|---|
| 1 | The two `.foil` assets are byte equal to the files of the clone | pass | `260723_elliptic_front_C.foil` sha256 `b350d716...` (5064403 bytes), `aft_260706.foil` sha256 `994ee930...` (80006 bytes), the hashes of `vessels/poc/assets/SOURCES.md`; `cmp` against the clone (head 4be11b2) gives no difference | this section | `pixi run pytest tests/vessels/test_poc_assets.py`; `cmp vessels/poc/assets/<file> <clone>/GombocRoot/FrontFoil/<file>` (front) and `.../GombocRoot/AftFoil/AftFoil03/<file>` (aft) |
| 2 | Each mesh gate passes, no junction note, a junction record at each of the four strut ends | pass | 58 gates, 0 failed, 0 warnings, 0 junction notes, 4 junction records, 364 bound rings, 82 strips, 4 build notes (the block `mesh` of `task9/poc_craft_record.json`) | 3 | `scripts/poc_craft_record.py` (section 2); `pixi run pytest tests/vessels/test_poc.py` (the test asserts that each gate passes, 4 records, no note, 364 and 82; it does not assert the count 58) |
| 3 | Lift sign, captive at 25 kt, flaps 0 | pass | each front strip lifts up (-17537.5 to -7131.3 N); mirror within 0.528 N (test limit `MIRROR_N` 1.0 N); elevators -3380.7 and -3381.0 N | 4 | `scripts/poc_craft_record.py`; `tests/vessels/test_poc_flight.py` (3 tests of item 3) |
| 4 | Flap sign and place | pass after the node line rule of 6.2; the first run failed (+28.44 N m) | both flaps +5 deg: each side grows, mirror within 0.855 N, roll +7.89 N m of 22.04 N m; one flap +5 deg: +98447.9 N m (port), -98434.9 N m (starboard) | 4, 4.1 | `scripts/poc_craft_record.py`; `tests/vessels/test_poc_flight.py` (2 tests of item 4) |
| 5 | Trim at 25 kt, pitch 0, 1.0 m; the six rows inside; each health line listed; no line of a new kind | pass | rows +0.0454, -0.2308, +0.0690 N (of 2.942 N); +5.844, +1.210, -2.007 N m (of 22.04 N m); 607 steps; 20 health lines of 3 kinds, none new | 5, 5.3 | `scripts/poc_craft_record.py`; `tests/vessels/test_poc_flight.py::test_the_trim_at_25_kt_holds_its_six_rows` |
| 6 | The propeller at the trim | pass | J 0.9858 (inside 0.5 to 1.35); shaft 23.247 rev/s (below 29.17 rev/s); shaft at J 1.35 and at J 0.5: 15 kt 10.185 and 27.499 rev/s, 25 kt 16.975 and 45.832 rev/s, 35 kt 23.765 and 64.165 rev/s; J at 29.17 rev/s at 35 kt 1.0999; J 1.35 end 27 % below the trim shaft speed | 6.1 | `scripts/poc_craft_record.py`; `tests/vessels/test_poc_flight.py::test_the_propeller_at_the_trim_is_inside_its_curve` |
| 7 | The band at 18, 20, 30 and 35 kt | reported (design 6.9: a control beyond its limit is not a failure) | each trim solves, all rows inside; flap, rake, shaft, J (distance to the nearer limit of flap, rake, shaft): 18 kt 10.813 deg (4.187), 3.663 deg (6.337), 21.465 rev/s (7.705), 0.7687; 20 kt 6.880 deg (8.120), 2.382 deg (6.382), 21.430 rev/s (7.740), 0.8555; 30 kt -1.688 deg (7.312), -0.584 deg (3.416), 26.278 rev/s (2.892), 1.0465; 35 kt -3.387 deg (5.613), -1.040 deg (2.960), 29.825 rev/s (-0.655), 1.0757; the lowest of these speeds with the flap inside its stops: 18 kt (10.813 deg); 35 kt: shaft 29.825 rev/s, 0.655 rev/s beyond 29.17 (`trim_outside_limits`), and one line `wake_on_plane` (an open point, section 11.5) | 6.2 | `scripts/poc_craft_record.py` (block `band`) |
| 8 | Step time on the real craft | pass | p50 6.352 ms, p99 6.438 ms, of 10 ms (at `48a9a0d3`; the earlier measure at `b412a6f5`: 6.340 and 6.427 ms) | 8 | `scripts/measure_step.py --craft poc` (section 8) |
| 9 | The run file builds its run and flies 1 s open loop with no stop | pass | 100 steps, no stop, no line of a kind outside the four of section 7 | 7 | `~/claude-scratch/2026-12-21/poc-craft/task10/flight_record.py`; `tests/vessels/test_poc_plant.py::test_the_run_flies_open_loop_for_one_second_with_no_stop` |
| 10 | The whole test tier one time at the end: `test-all`, `test-ros` | pass | on `48a9a0d3` (the end of wave 2): `test-all` 4759 passed, 1 skipped, 24 xfailed (746.37 s); `test-ros` 170 passed (84.37 s); the earlier run on `0370b9f1`: 4756 / 1 / 24 and 170; the same skip and xfail counts as the last whole run on `main` | 12 | `pixi run test-all`; `pixi run -e ros test-ros` |

Where the numbers were made.
- Sections 2 to 6: the script `scripts/poc_craft_record.py` at commit `3a3e4b5b` (file
  `~/claude-scratch/2026-12-21/poc-craft/task9/poc_craft_record.json`).
- Section 7: commit `b412a6f5` with the files of Task 10 not yet committed.
- Section 8: commit `48a9a0d3` (the measure of 2026-12-22).

The code changed after `3a3e4b5b` (`git diff --stat 3a3e4b5b 1e55bec9 -- src vessels scripts`,
8 files). Under `src/`:
- the fix wave of the final review: `src/hydrosandbox/definition/shape.py` and
  `src/hydrosandbox/importers/foil_file.py` (`dd195925`), `src/hydrosandbox/mesh/junctions.py`
  (`f819ed00`);
- Task 12: `src/hydrosandbox/mesh/junctions.py` (`de6d64de`);
- Task 13: `src/hydrosandbox/mesh/junctions.py` and `src/hydrosandbox/importers/foil_file.py`
  (`218a726b`, `52c2f170`, `823ad9b7`).

Under `vessels/`: `vessels/poc/plant.py` is added (Task 10), and one comment of
`vessels/poc/poc.py` changes (`208b1103`). Under `scripts/`: `measure_step.py` changes,
`poc_craft_record.py` is added and then changes (`208b1103`: `radar_acquiring` out of
`KNOWN_KINDS`), and `poc_pod_stations.py` changes (`208b1103`: array code, the same output).

What shows that sections 2 to 6 hold at the final code:
- The controller ran `scripts/poc_craft_record.py` again at head `1e55bec9`
  (`~/claude-scratch/2026-12-22/poc-minors/record/`: `head.txt`, `record.log`,
  `poc_craft_record.json`; exit code 0 as the controller gives it, and the log ends with the
  line "written ..."). The script `compare.py` there compares the two record files field by
  field (each leaf of the JSON, exact equality). Its output `compare.txt`: 3452 fields in each
  file, 6 differ. The 6 are times of the wall clock (`time.perf_counter`): `mesh.build_s`,
  `trim_25kt.trim_s` and `band.<speed>.trim_s` at 18, 20, 30 and 35 kt. Each force, angle,
  count and health line of the record is equal.
- The guard set of each task of wave 2 gave 0 baseline keys changed and 6 digests OK (P219,
  P227, P235).
- Task 13 compared 219 arrays bit by bit before and after its change: 0 differ (P235).
- The probe of the refusal (before Task 12) at 41 incidence steps from -5 to 5 deg: 4 records
  and no note at each step (11.1 decision 5).
- The whole tiers passed on `48a9a0d3` (section 12.1).

Section 7 was not run again on the final code. The tests of the run file
(`tests/vessels/test_poc_plant.py`, 4 tests, among them
`test_the_run_flies_open_loop_for_one_second_with_no_stop`) ran in `test-all` on `48a9a0d3`
with `HS_STORE_POC` set and passed. They check the build of the run, each step active, no note
"faulted" and finite states; they do not check the values of the table of section 7.

The commit `1e55bec9` and the commit of this fix change this record only.

## 10. The stated limits of the craft (design section 7)

Each limit of design section 7, with what the built craft does. "Not checked again" marks a
fact of the Gomboc project that this record takes from the design (section 4.5) and from
`recon/gomboc-facts.md` and did not read again in the clone.

| Limit of design 7 | What the built craft does | Still true |
|---|---|---|
| No hull force and no hull in the flow: a touch of the water gives no force. | Since 2026-12-24 `vessels/poc/poc.py` has two `hs.Hull`: a touch gives a force (`hull.md`, section 7). The hulls are not in the flow of the foils. `hull.glb` is display only. | the second part |
| The actuators are first-order lags. Gomboc has +-10 deg/s and one step of 0.02 s on the flaps and the rake. The lag values have no source in the Gomboc project. | `hs.FirstOrder` with 0.1 s on each flap, yaw and rake joint (6) and 1.0 s on each propeller (2), the values of the FS2 POC model, "assumed" there. The Gomboc rate limits: not checked again. | yes |
| The band of 15 to 35 kt is a setting of the mesh and of the wake, not a flight envelope. On the draft the level trim at pitch 0 needs a flap beyond its stop below about 18 kt (4.4). The Gomboc project gives 4 to 35 kt. | The solve has 15 to 35 kt (`solve()` of `poc.py`). The sentence on 18 kt is a value of the draft. On the built craft the flap is inside its stops at 18 kt (10.813 deg, 4.187 deg from the stop); speeds below 18 kt were not trimmed (section 6.2). The built craft adds a second end: at 35 kt the trim needs a shaft speed of 29.825 rev/s, beyond the limit of 29.17 rev/s. At pitch 0 each control is inside its limits at 18, 20, 25 and 30 kt. The Gomboc band of 4 to 35 kt: not checked again. | yes, with the two changes of the built craft |
| The front foil is 8.0 mm to starboard of its Gomboc place (Q4), so the craft is symmetric where the Gomboc frame is not. | The front file is at y 5.5676387 / 2 = 2.78381935 m (`poc.py`), the Gomboc frame at 2.7918125 m: 7.99 mm. The strip places of the front foil are a mirror within 4.6e-5 m (section 4.1). | yes |
| The torpedo is a drag-only pod; the wing is continuous through it and the strut is continued to the wing (4.6, 6.3). | Each pod is an `hs.Pod` with 24 stations; at the trim it gives only a force x (-600.9 N each, section 5.1). The wing has its 4 file elements with no cut. Each front strut has `end_gap_m` 0.21 m and is continued 0.1628 m at 2 deg (section 3). Design 6.3 states the cost of the continuation with the draft value 0.150 m (7 % of 2.11 m of span); the built craft continues the strut 0.1628 m, 7.7 % of 2.1123 m, the length of the leading-edge line of the strut of the file (measured on the shape of the craft file with its default parameters, 2026-12-22, script `~/claude-scratch/2026-12-22/poc-record/strut_span.py` at `1e55bec9`, output `strut_span.txt` beside it). | yes |
| The propeller curve is held at its end values outside J 0.5 to 1.35. Pitch, blade count and shaft angle are not known; the axis is body x. | `hs.OpenWater` from the CSV (J 0.5 to 1.35). At 15 kt the shaft limit gives J 0.4714, below the end of the curve (section 6.1). Each propeller has no `axis` argument, so its thrust is along body +x (the default of `hs.Propeller`). | yes |
| The sections below a flap angle of -8 deg are outside the shapes that the Gomboc file holds (-8 to 16 deg); the HS tables come from NeuralFoil (the hinge moment from XFOIL) on the base section with the HS flap rule. | The flap range of the main table is -9 to 15 deg (6 nodes, section 1), so one node (-9.00 deg) is outside the Gomboc shapes. The lift, the drag and the moment of the 4 tables come from NeuralFoil 0.3.3; only the hinge moment of the main section comes from XFOIL, and 835 of its 3066 cells have no value (section 1.1). The Gomboc range -8 to 16 deg: not checked again. | yes |
| The part of each strut inside the hull is meshed as the file gives it (Gomboc leaves 0.05 m out, `sLBHull`, marked "TODO CHECK" for the front). | Each strut is `file.strut(...)` with no cut. `sLBHull` and its mark (`FrontFoil2Flap.bic:145`, from `recon/gomboc-facts.md`): not checked again. | yes |
| No sensors. | `poc.py` declares no sensor; the run file builds the simulator with no sensors (section 7). | yes |

Before commit `fc831e10` design 7 said "the HS tables come from XFOIL". This record found that
sentence not true (the source of the tables is in section 1), and the controller corrected
design 6.6 and 7 in `fc831e10`. The row above quotes the corrected design.

Other stated limits of the craft are in the sections above: the ranges, the confidence and the
open sweep ends of the tables (section 1), the hinge bands (1.1), the roll that stays (4.1), the
aft unit loads with no proportion check (5.2). The stated limits of the three mesh rules are in
section 11.1.

## 11. The rulings of the run, with their cost

Sources, read in full: the ledger of the builders `~/claude-scratch/2026-12-21/poc-craft/ledger.md`
(L<n> is its line n), the ledger of the controller
`.superpowers/sdd/2026-12-21-poc-craft/progress.md` (P<n> is its line n), and design 6.2, 6.3
and 6.5. Each line gives what was decided, why, and the cost if it is wrong, as the ledger
gives them. Where a ledger line gives no cost, the line says "no cost stated".

Counts: 6 decisions of the owner (11.1: 3 at the stops of 2026-12-21, 3 of 2026-12-22); 37
rulings of the controller (11.2: 25 of the run, 2 of the final review, 10 of wave 2); 113
rulings of the builders (11.3: 87 of the run, 12 of Task 11, 14 of wave 2); 52 deferred minors
(11.4); 26 points for the owner (11.5: 24 open, 2 closed).

The count rule. A ruling of the controller is a line of P with the word "Ruling:" (23 lines; P5 is
a header and is not counted), and the two lines that say "by my ruling" (P152, P159). A ruling of
the builders is a line of L with the word "Ruling" (89 lines). L69 and L70 repeat L59 and L58
("closed by the lead") and are merged into them: 87. Six rulings are in both ledgers (P22 and L9,
P53 and L36, P91 and L59, P92 and L58, P102 and L71, P113 and L60); 11.3 gives them with "also
P<n>". Two builder rulings are replaced (L12 by L13, L21 by L26) and are marked so. After this
record closed on 2026-12-21: the two lines of P with "Ruling:" of the final review (P193,
P194), the 10 lines of P with "Ruling:" of wave 2 (P213 to P238), L113 and the 4
lines of the record pass of Task 11, and the 14 lines L121 to L134 of wave 2. The fix wave
lines L114 to L120 are in section 14.

### 11.1 The decisions of the owner (three of 2026-12-21, three of 2026-12-22)

Each of the three rules of 2026-12-21 (the clearance gate crossing rule, the place rule and the
node line rule at a joint) is a mesh rule with no source. The corpus was asked on the alignment of
two lattices at a junction and on a vortex segment in the plane of a panel of another surface
(P68): it has no source for a crossing test or its tolerance.

1. The clearance gate, the front strut length and the full reach (the stop S1 of Task 5:
   the gate of part A fails on the real files after the four rules are built; Denis "yes";
   P76, P77, design 6.3 and 6.5).
   - Measured before: `junction_clearance` failed on `elevator_port` and `elevator_stbd` at -5,
     0 and 2 deg in both forms of the gate of part A. The elevator ring edge [8, 2..3] is in the
     plane of the rudder, meets the welded leading node of the rudder foot and runs 1.474 mm
     below the foot. The touch limit is 0.967 mm (0.01 x the panel chord): ratio 1.524. The ends
     of the edge are +1.16e-6 m and -3.95e-7 m from the plane of the rudder panel, and the gate
     read them as opposite sides (L41, L43, L46). The MiniPOC has the same layout with offsets
     0.0 and a ratio of 0.656 (P66). The draft passed by round-off (offsets 1.5e-11 m; the same
     pair fails at file y 0, L44). With `end_gap_m` 0.16 m the front strut was refused from
     about 3.5 deg (5 deg needs 0.1754 m), and at 2 deg one end-row node stayed 17.5 mm off the
     wing with no note (L42, L45, P67).
   - Decided: (a) a ring edge crosses a panel triangle only when its two ends are on opposite
     sides of the plane of that triangle, each farther from that plane than the touch limit of
     today; (b) the front strut `end_gap_m` is 0.21 m, not 0.16 m; (c) rule 3 refuses a stated
     length that does not reach each node of the end row that is over the other part. Remark
     of Denis: in the real geometry the pod fills the space between the rudder and the
     elevator, so the rudder foot is a declared junction (option C, no declared rudder, ruled
     out).
   - Measured after (Task 5b, P82, P89): the gate of part A passes at -5, 0, 2 and 5 deg in the
     two forms: 4 records, 0 notes, 4 build notes, 364 rings, 82 strips. The refusal names
     0.2011 m at 5 deg; 0.21 m puts each end-row node that is over the wing on it at -5, 0, 2
     and 5 deg (L47).
   - Cost if wrong (design 6.3): no mesh gate reads the step of 1.47 mm between the end of the
     elevator ring and the rudder foot (1.52 x the touch limit; 0.66 x on the MiniPOC). The
     trim gate and the acceptance flight are the check of the loads at the aft unit, and
     section 5.2 has no proportion check. An edge with one end or both ends within the touch
     limit of the plane passes the gate. Each front strut carries side force on more span than
     the file gives (0.1628 m at 2 deg on the built craft, 7.7 % of the 2.1123 m of the
     leading-edge line of the strut of the file; design 6.3: 0.150 m, 7 % of 2.11 m).

2. The place of a continued end: the foremost-point rule (the stop S2 of Task 7:
   the roll row of the 25 kt trim on the real files is above its tolerance; Denis "yes"; P97,
   P98, design 6.3).
   - Measured before: the junction places of the two front struts on the wing were 7.74 mm off
     a mirror at 2 deg (7.55 mm at 0 deg, 0.006 mm at -5 and 5 deg). The 25 kt trim (no tables)
     had force_y -327.0 N, moment_x +535.1 N m and moment_z -2258.5 N m (tolerances 2.94 N and
     22.04 N m) and 3 lines `trim_not_symmetric` (L66, L68). Cause (P95): only 4 of the 17
     points of each continued end are over the wing; the wing stations under them cover 1.40 mm
     at -5 deg, 7.72 mm at 2 deg and 10.68 mm at 5 deg; the search of today took one of them
     with no rule.
   - Decided: the place is the station line of the other part under the foremost point of the
     continued end line that is over the other part.
   - Measured after (L76, Task 7 resume on `037a123c`, no tables): each row of the 25 kt trim is
     inside: force_y -2.523 N, moment_x +18.31 N m, moment_z -19.67 N m; no health line; the two
     places are a mirror within 0.03 mm (design 6.3); `moved_m` 0.1628 m on both sides, wing
     node lines 5 and 13.
   - Cost if wrong (design 6.3): the nodes of the end row aft of that point move sideways by
     the width of the station range (10.7 mm at 5 deg on the POC); when the foremost point of
     an end is at the leading edge of the other part, the place can step by one point with a
     parameter. An end with no stated length keeps the search of today, bit for bit.

3. The node line of the lattice at a joint (the stop of Task 9; Denis "ok"; P125 to P133,
   design 6.2).
   - Measured before: the captive roll with both flaps at +5 deg was +28.44 N m, above 22.04
     N m (item 4 failed). At the starboard joint of the inboard and the outboard element the
     node line had the chord of the outboard element (0.888000 m), at the port joint the chord
     of the inboard element (0.888520 m) (L81, section 4.1).
   - Decided: for a part that declares a joint tolerance, the node line at joint j of n is read
     from the element before the joint when 2j > n, else from the element after. No blend; the
     shape and the loft do not change.
   - Measured after: the table of section 4.1 (for example the 25 kt trim roll +18.55 to
     +5.84 N m; the captive roll with both flaps +5 deg +28.44 to +7.89 N m).
   - Cost if wrong (design 6.2, P129 to P131): the node line of the lattice and the shape differ
     at such a joint by not more than the declared values (0.52 mm of chord on the POC wing). On
     a part whose elements are not a mirror in count, the rule does not choose the geometric
     middle. A roll row of about +5.8 N m stays with no measured cause. One rule for each part
     (not taken) moves the baseline craft `file_minipoc_gomboc` by not more than 1e-9 m: open
     (11.5).

The owner decisions of the design before the run (Q1 to Q7, P1 of 6.5, the store variable of
6.10) are in design sections 3, 6.5 and 6.10. Two of them with their cost if wrong:
- Rule 2 of design 6.2 (Q2, a joint tolerance declared in the craft file): a tolerance set
  too wide lets a real fault of a file (a wrong element order, a kink of the dihedral) pass
  with a note in place of a refusal. So the craft file writes the smallest round value above
  the measured one (front foil 1e-3 m; elevators 2e-5 m and 0.05 deg).
- P1 of design 6.5 (the pivot of the aft joints is the aft file origin plus `rRotC`): the
  other reading (the file origin) differs by 0.129 m of pivot place, that is 22 mm of
  elevator place at 10 deg of rake and 53 mm at 35 deg of yaw.

The decisions of the owner of 2026-12-22, after the final review. His words: "1 keep for
tolerance, 2 refusal, can also do the 27 Minor" (P210, P211). He did not answer the other open
points or the question of the merge.

4. The joint node line rule stays for a part with a declared tolerance only (open point 5 of
   11.5; design 6.2 at `f56d3136`). No code changes. Cost if wrong (design 6.2): a part with no
   declared tolerance keeps the element after the break at each joint; one rule for each part
   would move the baseline craft `file_minipoc_gomboc` by not more than 1e-9 m.
5. A stated end that gets no junction is refused (open point 14 of 11.5; design 6.3 at
   `f56d3136`; Task 12, commit `de6d64de`). This is an end whose line meets the other part in
   `declared_junctions` but with no node of its end row over the other part in
   `snap_joined_ends`, and with no end of the other part joined on it. Before, the mesh gave the
   note "no lattice of another part under it", no record and no wake rule, with no error. The
   refusal has the field `end_gap_m`, the count of the end-row nodes and "over 0", and no
   length, because no length makes such an end join. An end with no stated length, and an end
   that a record of another part joins, keep their notes. Measured before the build
   (`~/claude-scratch/2026-12-22/poc-refusal/probe_hits.json`, incidence -5 to 5 deg in steps of
   0.25 deg, 41 steps): each front strut has 2 of its 7 end-row nodes over the wing and each
   rudder 1 of its 5 over its elevator; 4 records and no note at each step. So no end of the POC
   is refused. Cost if wrong: a craft file that worked with a note now stops at the mesh.
   Two stated ends with no junction in one craft: the refusal names the first only (open point
   25).
6. The deferred minors ("the 27") are done in Tasks 13 and 14 and in this record; 11.4 gives
   the state of each.

### 11.2 The rulings of the controller (25, 2 of the final review and 10 of wave 2)

- P21 (pre-flight): the worktree is made by the controller; Task 0 skips the step - no cost.
- P22 (pre-flight; also L9): the Task 1 test compares with the end of "Outer" that is at
  the joint - a one-element part runs t0 to t1 and can be reversed - cost: none, the test intent
  stays.
- P23 (pre-flight): plan point 2 is stale text; the spec says `HS_STORE` (Denis 2026-12-21) -
  no cost.
- P26: Task 0 is reviewed by the controller inline, no reviewer (2 byte copies, `cmp`, sha256) -
  a reviewer would read a 5 MB diff - cost: a wording fault in `SOURCES.md`.
- P31: Task 1 minors 1, 3 and 4 are fixed at once - cheap, in the file of Task 2 - cost: one
  more commit.
- P41: Task 2 minors 1, 2 and 4 (tests only) are fixed at once - they make Review Focus 3 hold -
  cost: one more commit.
- P47: Task 3 minors are fixed at once (names sorted in the record before the POC project pins
  an id) - cost: one more commit.
- P53 (also L36): the weld test of the snap keeps 0.05 x the end chord, against plan point 4 -
  spec 6.3: a longer stated length cannot move a junction onto a far break - cost: an end whose
  place line the short end rule left out gets the note "beside the node lines" and no wake
  rule.
- P54: Task 4 minors 1, 2 and 4 go with the fix round - user-facing texts of a new argument -
  cost: one larger fix commit.
- P72: Task 6 minors 1, 2 and 3 are fixed at once - the brief asks for the command in full -
  cost: one more commit.
- P84: the `hs.load` clause of the Task 5b brief was an error of the controller (`hs.load`
  makes no mesh); no change - none.
- P91 (also L59): the craft has 11 named parts; the "10" of the plan is a count error - none.
- P92 (also L58): part order and control order of the MiniPOC file (starboard aft unit first) -
  the loop binds by name - cost: an order change in one file and its test.
- P102 (also L71): the made mirror test has one more section on the port half only - with
  mirror stations the old search gave a mirror to 1.1e-16 - none.
- P109: Task 8 starts while the review of Task 7 runs - the tables depend only on the
  sections, the hinge, the flap range and the band - cost: a table made again if the review
  changes one of these values.
- P112: Task 7 minors 1, 2 and 3 go into fix round 1 - a source on each number;
  `FOIL_25kt.json` is not a reference - cost: three more comment lines in one commit.
- P113 (also L60): the centre break of the wing is asserted at 0.5 within 1e-5, not 1e-6 -
  measured 0.5000036 - cost: none (a test tolerance).
- P116: Task 8 minors 1 to 6 go into the dispatch of Task 9 (same document) - limits that spec
  6.7 asks the document to state - cost: a few more lines in section 1.
- P129: the joint rule lives at the node line of the lattice only; the shape and the loft keep
  the element after - each other reader of a break stays as tested - cost: the node line and
  the shape differ by up to the declared values (0.52 mm of chord on the POC wing).
- P130: the side of the middle is by element count (2j > n); the middle joint of an even count
  keeps the element after - no threshold in eta - cost: on a part whose elements are not a
  mirror in count the choice is not the geometric middle.
- P131: parts with no declared tolerance do not change - one rule for each part moves
  `file_minipoc_gomboc` by not more than 1e-9 m - open for Denis.
- P151: "a line of a new kind is a stop" is item 5 (the 25 kt trim); the band trims are item 7;
  so `trim_outside_limits` at 35 kt is item 7 as written and `wake_on_plane` at 35 kt is an
  open point - cost: a wake fault at 35 kt goes to project 3 as a note; project 3 flies 25 kt
  first.
- P152: the one-flap test gets a floor of its size (minor 4 of the Task 9 review) - no cost
  stated (the floor is L105).
- P159: the Task 10 fix round also takes the minor on the datum of the FS2 centre of gravity
  (one open point for project 3 in section 7) - no cost stated.
- P170: the whole tiers run one time after the final whole-branch review and its fix wave, not
  in Task 11 - Denis: one whole run on the final tree - cost: a failure that the tiers find
  comes after the final review, and its fix gets a scoped review only.

At the final review (after this record closed on 2026-12-21; P208 says they were not in it):
- P193: the fix wave takes Important 1 and the 6 minors that the reviewer lists as "fix before
  merge" - the reviewer triaged them and each is small - cost: a wave a little larger than one
  finding.
- P194: the lines that the reviewer declined to judge (the three owner rules, the boat values
  and citations, the flight physics, the table content, the binary assets, sections 1 to 8 of
  this record and the run file in ROS) stand as the owner decisions and stated limits of the
  record; a stated end that gives a note and no refusal stays an open point for Denis, with the
  recommendation to refuse - a behaviour change after the last review seat is his call - cost:
  a stated end that joins nothing passes with a note until he rules. (He ruled on 2026-12-22:
  refuse; 11.1 decision 5.)

Wave 2 (2026-12-22):
- P213: the whole tiers run one more time at the end of wave 2 - code under `src/` changes, and
  the run on `0370b9f1` does not cover the new tree; Denis: one whole run on the final tree -
  cost: 15 min of machine time.
- P216: the minors go in three tasks, one builder at a time: Task 13 (the mesh and the
  importer), Task 14 (the craft, the tests, the scripts), then this record - batches of the same
  shape by area - cost: a larger review diff for each batch.
- P217: not done, with the reason for Denis: the history parts of P87, P104 and P114 (commit
  texts, the order of a guard run, a sentence in another commit: no rebase; the record and the
  design cite the hashes); P33 (a round-off margin needs a number with no source); P35 (a new
  baseline key for each craft changes the stored baseline); P114 `KEY_PATHS` (changes the
  identity of the stored reference results); P103 behaviour (the search length is a behaviour
  change with no decision); P161 (a drift bound is open point 9, project 3); P184 (a rewrite of
  the prose around about 120 reviewed numbers) - cost: these 7 points stay as they are until
  Denis says more.
- P218: P153 gets one more assert, the limit 12.0 N m on the trim roll (a test limit with no
  source, between the measured +5.84 N m and the value before the node line rule); `MIRROR_N`
  stays 1.0 N - the loss of the rule then fails the trim test too - cost: a wanted change that
  moves the roll above 12 N m needs a new limit.
- P221: Task 14 runs before Task 13 and beside the review of Task 12 - Task 14 does not touch
  `junctions.py` or `tests/mesh` (a skill deviation: a builder beside a review) - cost: a test of
  Task 14 fails one time while a fix of Task 12 lands.
- P223: `tests/vessels/test_sifly_file.py` in place of `test_sifly.py` is right (the brief named
  a file that does not exist; an error of the controller) - none.
- P224: minors 1 to 6 of the Task 12 review go into Task 13 (the same file; Denis asked for the
  minors); minor 7 is history - cost: a larger Task 13.
- P230: minors 1, 3 and 4 of the Task 14 review go to fix round 1 (three text points); the
  +18.3 N m of the Task 14 brief was an error of the controller (the value with no tables; with
  tables the record before the rule has +18.55 N m); minors 2 and 5 need no action - cost: one
  more commit.
- P232: fix round 2 of Task 14: the docstring gave a cause of the other-side lift that no run
  measured; it now gives the fact only - the rule of the run: no invented physics - cost: one
  more commit.
- P238: minors 1, 2 and 3 of the Task 13 review go to fix round 1 (a space, one test line that
  adds nothing, the flag remedy text); minor 4 is history; P141 is marked wrong (the second read
  gives the node line value at a joint of the rule) - cost: one more commit.

### 11.3 The rulings of the builders (87, 12 of Task 11 and 14 of wave 2)

Task 1 (rule 2, the joint tolerance):
- L1: a build note comes when a joint is above the strict tests of today, not when the angle
  is above 0 - the atan2 of round-off is 2.7e-15 on the MiniPOC - cost: one comparison in
  `SplineShape._continuous`.
- L2: with `joint_angle_deg` > 0 the upper-side guard compares the turn of the two u0 with the
  declared angle; at 0 the component guard of today - the two angles are equal - cost: one
  refusal text and limit.
- L3: `SplineShape.build_notes` at the two defaults gives () and reads no geometry - describe
  and the mesh of today read nothing new - cost: none for valid crafts.
- L4: `hs.describe` tells the notes only with a solve - with no solve it reads no shape - cost:
  `describe(craft)` with no solve does not show the note.
- L5: `GateReport.build_notes` (default ()); the table and the document add lines and a key
  only with a note; `Mesh.build_notes` is not a baseline key - cost: one key in the
  `hs check` JSON.
- L6: `joint_gap_m` <= 0, `joint_angle_deg` < 0 and values that are not finite are refused; no
  upper limit (no source) - cost: two texts.
- L7: the refusal of a bad `.foil` source document lists five keys - as the STEP source with
  `inset_m`; no test pinned the old text - cost: one text.
- L8: above a declared tolerance the refusal names the measured value and the argument; it does
  not invite a larger tolerance - cost: one text.
- L9 (also P22): the test "the break takes the element after" compares the lone part "Outer" at its
  end at the joint, bit-equal (ruling of the controller) - cost: one test.
- L10: a declared angle with an incidence moves the leading edges apart, so that joint also
  needs `joint_gap_m` (POC elevator at 2 deg: 1.50e-5 m against 1.26e-5 m, inside 2e-5) -
  cost: one docstring line and one guide sentence.
- L12 (replaced by L13): with only `joint_angle_deg` declared, a leading-edge gap above
  `JOINT_M` is refused with the text of today - cost: the text points at the element order.
- L13 (replaces L12): when the source is not at the two defaults, the "do not meet" refusal
  names `joint_gap_m` and the length that the joint needs; at the defaults the text of today,
  byte equal - cost: one text in `_joint`.
- L14: the same rule for the chord and trailing-edge refusals (`_gap_text`) - cost: two texts.

Task 2 (rule 1, the flag):
- L15: the order of the flag refusals is reflection, one element, with the span - a reflection
  has no evidence; a part of one element can never be accepted - cost: one case name in
  `data["flipped"]` on a file that hits two cases.
- L16: the flag check is `SplineShape._check_flags`, called after `_orient` - `_orient` returns
  at once for one piece - none.
- L17: "the middle element" of the brief is `Elements[1]` ("Outer") of `curved.foil`; the
  accepted case uses ("Outer", "Inner") - `curved.foil` has no connected part of 3 elements -
  cost: one made case.
- L18: `reversed_element` mirrors `tKU` and `tStations` with t0 + t1 - t and reverses
  `stationFlags`; other keys stay - the active stations are the breaks of a law - cost: a
  test-only helper.
- L19: the real front file test asserts 2 notes (brief: 2 or more) - the measured count - cost:
  one test line.
- L20: `docs/interface.md` made again, with the stale lines of Task 1 - the file is generated
  and checked - none.

Task 3 (rule 4, a flap over whole elements):
- L21 (replaced by L26): the record keeps `elements` in the order given.
- L22: the refusal of two places names the given ones - the old test pattern still matches -
  cost: one text.
- L23: the null-eta document text says "no span_m or elements" - cost: one text.
- L24: the typed-foil refusal uses one text with "elements" or "span_m" - cost: one text.
- L25: the tests use `curved.foil` and the real wing (two elements), not the three-element
  names of the brief - none.
- L26 (replaces L21): the record keeps the names sorted, as `span_m` does - the range does not
  depend on the order, so the identity must not - cost: a document shows sorted names, not the
  written order.

Task 4 (rule 3, a declared junction with a stated gap):
- L27: `hs.describe` adds the key `continued` only for a part with `end_gap_m` - a key on each
  record would move baseline keys - cost: one key name and one text line.
- L28: new function `hydrosandbox.mesh.mesh.snapped_lattices`; `lattices` keeps its signature -
  describe needs the records - cost: one module-level function (not in `hs`).
- L29: the field type takes a mapping or a tuple, the record holds the tuple - the dataclass
  `__init__` takes the mapping of the caller - cost: readers cast or use `dict(...)`.
- L30: the text of the refusal of a stated end with no crossing (field `end_gap_m`, data
  `distance_m`, `end_gap_m`) - the brief names the content - cost: one text.
- L31: an end with `end_gap_m` and no crossing within the stated length is refused also inside
  0.05 x its chord - the brief, step 2 - cost: a near end beside the edge of the other part
  needs no `end_gap_m`.
- L32: the real-file test runs in body axes; the turn of the axes is tested on a typed craft -
  the junction geometry does not depend on the axes - cost: low.
- L33: `README.md` updated too (Junctions, reflection rule, Strip layout) - it stated the old
  rule - cost: text only.
- L36 (also P53, the lead's ruling): the weld test keeps 0.05 x the end chord; `end_gap_m`
  reaches the node move and the ring move only - spec 6.3 - cost: an end whose place line is
  left out gets a note in place of a weld on a hard point up to `end_gap_m` away.
- L37: the length in the refusal is the smallest crossing distance over the 17 chord points
  (data key `along_span_m`) - an end is accepted when one point crosses within the stated
  length - cost: the snap uses lattice nodes, so the node move can need a little more (real
  rudder: 0.0498 m both).
- L38: a repeated end in the tuple form is refused - only the tuple form can hold one - cost:
  one text.

Task 5 and Task 5b (the gate of part A on the real files):
- L39: the second block of `gate_a.json` ("spec65") has the aft units on the yaw and rake
  joints at the pivot of P1, the flaps by `elements=`, no propeller, pod or actuator - the
  mesh content of 6.5 - cost: the block misses a part that changes a lattice.
- L40: the diagnosis scripts read private helpers of `hydrosandbox.mesh.gates`; `gate_a.py`
  uses the public interface only - the gate gives the first crossing only - none on the gate.
- L52: the length check of rule 3 is in the snap, on the lattice nodes; `declared_junctions`
  refuses only an end whose line does not meet the other part - the lattice is not known
  there, and the lengths differ (5 deg: 0.2023 m against 0.2011 m) - cost: a direct caller of
  `declared_junctions` must mesh to get the length refusal.
- L53: the refusal names the node move length on the lattice line (0.2011 m at 5 deg), not
  `moved_m` after the weld (0.2013 m) - the stated length limits the node move - cost: a user
  who writes 0.2012 m loads with `moved_m` 0.2013 m.
- L54: the test of a stated gap that is too short now meshes and has the new text; numbers and
  data keys do not change - the refusal moved to the snap - cost: one test and one refusal
  text at a stated length.
- L55: "over the other part" uses the crossing at any length in both senses (no new bound) -
  spec 6.3 gives no number - cost: a node line that meets a far part of a curved other part
  asks for a long length (no such case on the POC, MiniPOC, kitefoil, SiFly).
- L56: the real aft tests use `aft_260706.foil` (the brief named a file that does not exist;
  the lead confirmed) - none.
- L57: the made case of the gate rule turns the strut lattice 1e-4 rad (+1.75e-6 / -1.25e-6 m,
  as the real +1.16e-6 / -3.95e-7 m) - a plain move puts both ends on one side - none on the
  gate.

Task 6 (assets):
- L48: 24 pod stations in equal steps of 0.0988 m - no source gives a count - cost: a coarser
  or finer pod profile; a small drag change.
- L49: `hull.glb` stays in the Gomboc axes of the STL, placement the identity - the craft file
  is in the Gomboc axes - cost: a later craft file with a turn shows a wrong glb.
- L50: the two hulls in one mesh of 10704 triangles, moved by y +-3.0288125 m - one mesh is
  enough for display - none.
- L51: fit residual limits K_T 0.006 and K_Q 0.0065 (measured 0.004792 and 0.005070) - the next
  round value - cost: a limit too tight fails on a numpy change.

Task 7 (the craft file):
- L58 (also L70 and P92): part and control order of the MiniPOC file - cost: the ids,
  `craft.json` and the control order of Task 10 move if port first is wanted.
- L59 (also L69 and P91): 11 parts asserted (7 lifting parts, 2 propellers, 2 pods) - none.
- L60 (also P113): the centre break at 0.5 within 1e-5 - measured 0.5000036 - cost: a test
  10 times looser than the brief.
- L61: pod nose x 7.785 with the measured 7.78472 in the comment - the design writes 1 mm steps -
  cost: 0.28 mm of pod place.
- L62: parameters in the MiniPOC order (`mass_kg`, then `incidence_deg`) - cost: the order of
  `loaded.params` only.
- L63: the docstring path of the moved craft `poc_front_b.py` is changed too - none (shape id
  and table key `b138a94c547b9ebe` asserted).
- L64: the line that names the new place of the front-foil craft goes into the generators of
  the two generated pages; `flap_hinge.md` by hand - a hand line in a generated page is lost -
  cost: two script lines.
- L65: the old asset row of `SOURCES.md` moves to `tests/data/crafts/poc_front_b/assets/` with
  a line that says where it was - none.
- L71 (also P102): the made mirror pair has one more section at y -0.16 m on the port half -
  else the test could not be RED - cost: the made case is not the one of the brief.
- L72: the made wing has a sweep of 0.1 - with no sweep the test cannot see "over the other
  part" - cost: one geometry value in a test.
- L73: the rule is a keyword argument `search` of `_place` - none.
- L74: the sentence of `_nearest_eta` on a distance of 0 is kept and scoped to an end with no
  stated length - cost: one sentence.
- L77: the `poc` block of `free_surface.json` is made by a scratch script that calls
  `_craft_froudes()` only - `--parts w5` would run each case again - cost stated: the diff
  holds the `poc` block and one sentence of the page only.
- L78: `POC_EXTENTS` rounded to 4 decimals (6.5518, 7.7763, 2.6742); P4 5.48437 m/s, the same as
  from the exact extents - none.

Task 8 (the section tables):
- L79: one jobs file for each job with `write_jobs`, then the field `store` set - keeps jobs and
  logs under `tables/` - none.
- L80: "points with no convergence" = 835 of 3066 hinge cells with no value - the only XFOIL
  data are the hinge cells - cost: the number is a definition, not a count of sweeps.

Task 9 (the acceptance at 25 kt):
- L82: the strip force is the lattice force plus the section drag - the craft feels both -
  cost: none on the sign; the mirror error includes drag x differences of 0.07 N or less.
- L83: the roll of item 4 is about the body origin, as the trim rows - cost: a check about the
  centre of gravity gives another number.
- L84: the one-flap test asserts the sign (the floor came later, L105) - spec item 4 asks the
  sign - cost: a weak flap passes if its sign is right.
- L85: the strip places of the mirror helper are checked to 1e-4 m (measured 4.6e-5 m) - none.
- L86: the record JSON stays in the scratch folder, not in the repository - the task permits
  three files - cost: the numbers of the document have no file in the repository.
- L87: the sentence "XFOIL 6.99 and cc were on the machine" is deleted - no log gives them -
  cost: one fact less in section 1.
- L95: `MIRROR_N` 6.0 to 1.0 N (measured 0.53 and 0.87 N) - the next round value - cost: a
  later growth of 0.13 N fails the test.
- L96: sections 2 to 6 of this document hold items 2 to 7 - the brief - cost: one section
  order to change.
- L97: the elevator force down with both flaps at +5 deg (+1918 N) is stated with "cause not
  measured" - no item asks for it - none.
- L105: the one-flap floor is 1e4 N m (about 10 % of the measured 98.6e3 N m, far above the
  7.99 N m of the symmetric case) - no source for the floor (no cost stated).

Task 9a (the node line rule):
- L88: `junctions._place` reads the candidate line of each break from `Shape.node_surface` -
  the candidate stands for the lattice node line - cost: a candidate within 5 % of the chord is
  ranked by a line up to the declared values (1 mm) off; no POC end is near a joint of the
  rule.
- L89: the junction surface stays on `mean_surface` - it holds the two sides of a jump - cost:
  the triangles at joint 3 of the POC wing are 0.39 mm (trailing edge) off the lattice.
- L90: the panel pivot is not changed - the brief gives one new method - cost: a panel that
  ends at a joint past the middle has its pivot on the element after; no craft has this today.
- L91: the rule acts only at an eta equal to the break - the brief: "exactly" - cost: a flap end
  or junction place within `SAME_ETA` of a break that the merge keeps gets the element after;
  on the POC each joint row is exactly at its break. Replaced in the fix wave of the final
  review (section 14): a row within `SAME_ETA` of a joint is a row at the joint.
- L92: test 6 makes a 3-element part from `kinked.foil` in `tmp_path` - no generator of
  `kinked.foil` exists - cost: one test to move to a data file.
- L93: the strip chord and the strip point beside a joint of the rule change - the purpose of
  the rule - cost: none known; the Reynolds range of a table job reads `strip_chord_m` (0.26 mm
  on a 0.888 m chord).
- L94: test 8 uses a test subclass with a step of the airfoil at joint 2 - no file has such a
  step - cost: the camber branch is tested on a made run only.

Task 10 (the run file and the step time):
- L98: the refusal test of the run file has no store skip and no `plant_run` mark - as the
  MiniPOC and SiFly refusal tests - cost: one decorator.
- L99: the open-loop test flies the run in the plant core, the command one time in each period -
  "plant steps" of the brief - cost: the test also tests the command gate.
- L100: `controller_point_m` reads `craft.body.cg_m`; the test compares it with the literal -
  one origin - cost: none known; a parameter that moves the centre of gravity moves the point.
- L101: test 1 also asserts that the trim has no stop - the rule of the MiniPOC run test - cost:
  a new kind of line at the trim fails the test.
- L102: the case `poc` of `measure_step.py` is not in the default of `--craft` - the POC store
  has no MiniPOC tables - cost: a user must name `--craft poc`.
- L103: the case `poc` keeps the solve of the file; `--lift` and `--free-surface` do not act on
  it - cost: no lift-setting variant of the POC step time.
- L104: the text of the mark `plant_run` names the POC run file and `test_poc_flight.py` - cost:
  one clause of one line.

Task 11 (this record; also in the ledger of the builders):
- The count of the acceptance items is 10, as design 6.9 has them - none.
- The count rule of this section (merged repeats, six rulings in both ledgers marked "also",
  replaced lines marked, "by my ruling" lines of P counted) - cost: a reader who counts each ledger
  line gets other counts.
- Item 7 has the result "reported", not "pass" - design 6.9: a control beyond its limit is
  reported and is not a failure - none.
- `README.md` gets a bullet of the POC in "Vessels" and "three craft files" in place of "two";
  `ros/README.md` gets the facts of the POC run file and no launch line - no run of the plant
  node or of the loop with the POC is recorded - cost: a user has no launch line for the POC.
- The POC run file is added to the parametrize of
  `tests/solver/test_drag_tables.py::test_the_one_pass_read_is_the_per_table_rule_on_the_kept_tables`
  (3 passed with the three store variables) - it fits the test with no other change - cost: one
  more case that needs `HS_STORE_POC` (it skips with no variable).
- The limit of design 7 on XFOIL was stated as not true as written, and the design was not
  changed by this task - this task does not edit the design - cost: design 7 keeps a wrong
  sentence until it is changed. Closed: the controller corrected design 6.6 and 7 in
  `fc831e10`, and section 10 now quotes the corrected design.
- The 4 places of `README.md` that called section B "the POC front foil" or "the POC section"
  now say the old POC front foil, section B (`poc_front_b`); their numbers do not change - the
  POC of `vessels/` is now the full craft - cost: four phrases.
- L113 (fix round 1): the README words "15 m" and "catamaran" cite their Gomboc files (two
  hulls, `VPP/Boats/BaseBoat.bic:36`; LOA 15 m "estimated", `Parameters/Parameters.bic:60`);
  the FS2 citation `control.py:45` is checked - each word needs a file - cost: two citations.
- The record pass of wave 2 (the last 4 lines of the ledger):
  - 11.4 holds 52 minors, each with a state; the text of each minor stays as its ledger line,
    and the state follows it - the record keeps the history and gives the result - cost: a long
    list.
  - The fraction of P182 uses 2.1123 m, the length of the leading-edge line of the strut shape of
    the file at 2 deg (the lattice line with the continuation is 2.1905 m; both in
    `~/claude-scratch/2026-12-22/poc-record/strut_span.txt`, made at `1e55bec9`) - design 6.3 has
    2.11 m for the same line - cost: another measure of span gives another percent.
  - The status line of `final-fix-report.md` (P200) is "not done" - no task of wave 2 takes it,
    and the file is a run record outside the repository - cost: one stale line in a scratch file.
  - 11.5 keeps its numbers, closes 5 and 14 in place and adds 22 to 26 - the controller asked to
    keep the numbers - none.

The fix wave of the final review (L114 to L120) is in section 14, not in this list.

Task 12 (the refusal of a stated end with no junction, wave 2):
- L121: the name of the other part goes into the `no_lattice` entry in place of a second read
  of `junctions.other` with an assert - the file has no assert, and the name is known at the
  append line - cost: one private tuple field.
- L122: the refusal fields are `field`, `end`, `part`, `other`, `over` (0), `nodes` and
  `end_gap_m`; no `distance_m` - the loop measures no distance - cost: a field to add.
- L123: test 3 uses a third part declared on the strut foot, not a reversed L - the reversed L
  is refused first by `declared_junctions`, and a third part along +y gave a `JunctionWarning`
  - cost: one test geometry.
- L124: `tests/vessels/test_sifly_file.py` ran in place of `tests/vessels/test_sifly.py`, which
  does not exist - the SiFly has no `end_gap_m` - cost: a SiFly test file not in the focused set.

Task 14 (the craft, the tests, the scripts, wave 2):
- L125: `OTHER_SIDE_LIFT_SHARE` 0.2 (measured 0.107) - "almost no roll" of P167 is read as a
  share limit of the side lift, about twice the measure - cost: a limit too tight fails on a
  table change. The cause that this line gives for the share was not measured; P232 took it out
  of the docstring.
- L126: the poc-only run of `measure_step.py` writes `lift`, `free_surface`, `height_m` and
  `wave_table` to the top fields from the facts of the case - the top fields were the MiniPOC
  defaults - cost: one more JSON field.
- L127: P162 (b) is left - `vessels/poc/plant.py` runs at import, with no function to call -
  cost: a second copy of the trim call stays (open point 23).

Task 13 (the mesh and the importer, wave 2):
- L128: point 5: the double read of `_stated` is in `snap_joined_ends`; `reach_m` now takes the
  stated length (`reach_m(gap_m, end_chord_m)`) - one read, the caller and the docstrings stay
  - cost: one signature and one unit test.
- L129: point 3: the ring-move test asserts on the node grid of the other part (1e-12 m); the
  case needs a twist of 30 deg - the ring move is above 0.05 x the end chord only above about 22
  deg with chordwise 2 - cost: none (a made case).
- L130: point 2: the guide line that quotes the flag remedy changed with the text; the design
  and this record kept the old words (closed to that task) - cost: one guide sentence.
- L131: point 4: the far-weld test is made through `hs.mesh_unchecked`; the foot is over the
  lattice by 0.23 mm only - cost: one test to make again if the strip layout rule changes.
- L132: point 14 is left: `tee` meshes inside, so with a stated length it raises and gives no
  craft - cost: 15 lines of test code stay.
- L133: point 8 (P141) is left: `_place` cannot know when `node_surface` equals the batched
  `mean_surface` row; at 2 deg 4 of 5 breaks are bit equal and wing joint 3 is not - cost:
  about 8 reads of 0.3 ms each per POC mesh stay. (P238 marks P141 wrong.)
- L134: point 2 (after the self-check): the remedy starts with "in a part of 2 or more elements
  that are not reflections" - cost: one clause. Replaced by fix round 1 (`823ad9b7`, minor 3
  of the Task 13 review): the remedy is now "give the elements in an order of the span in which
  each flagged element that is not a reflection runs against it (list a foil from port to
  starboard to have its upper side up)".

### 11.4 The deferred minors (52)

The list holds the 32 lines of P with "minor (deferred" at commit dd195925, the 3 points of
P200 (after this record closed on 2026-12-21) and the 17 minors of the reviews of Tasks 12, 13
and 14 (wave 2). Each minor has its state after wave 2: done (with the commit), left (with the
reason and the measure), wrong (with the evidence), or not done (with the ruling of the
controller). "Fixed in the fix wave" and "wrong (final review)" are the results of the final
review (section 14). The text of each minor is that of its ledger line, so it tells the state
before the fix.

The 32 minors of the run:

- P33 (Task 1): the upper-side angle is computed apart from the lateral angle; a declared angle
  equal to the measured angle can be refused by round-off. Not done (P217: a margin needs a
  number with no source).
- P34 (Task 1): a test reads the private `_pieces[1].reversed` to choose the end of "Outer".
  Done (`218a726b`): the test takes the end of "Outer" whose leading edge equals that of the
  wing at the break.
- P35 (Task 1): `Mesh.build_notes` is not a baseline key. Not done (P217: a new key for each
  craft changes the stored baseline; the POC test pins the 4 notes).
- P42 (Task 2): the flag refusal says "list the elements of a foil from port to starboard" for a
  strut too. Done (`218a726b`, text again in `823ad9b7`): the remedy is now "give the elements
  in an order of the span in which each flagged element that is not a reflection runs against
  it (list a foil from port to starboard to have its upper side up)"; design 6.1 has it since
  `48a9a0d3`.
- P55 (Task 4): the ring move at the stated length has no test of its own. Done (`218a726b`,
  limit corrected in `52c2f170`): a made case with a twist of 30 deg, ring move 28.9 mm against
  the limit 20 mm.
- P56 (Task 4): `declared_junctions` measures on surface stations and the snap on lattice rows;
  near the stated length they can disagree (then a note, no error). Closed by the refusal
  (`de6d64de`): for a stated end the disagreement now gives a refusal, at
  `junctions.py:740-756` (a node needs more than the stated length) or `:823-841` (no node of
  the end row over the other part), except when a record of another part is joined on the end
  (line numbers at `de6d64de`, `task-12-review.md`).
- P60 (Task 4): the far-weld test builds its case with a hand-made `Junctions`. Done
  (`218a726b`): the case is made through `hs.mesh_unchecked`; its margin is 0.23 mm (open point
  26).
- P73 (Task 6): `cut_area` of `scripts/poc_pod_stations.py` loops over the triangles in Python.
  Done (`208b1103`): array code; the output of the script is byte equal, `cut_area` bit equal on
  200 planes (the reviewer: 140 planes of a made mesh, 0 differences).
- P85 (Task 5b): a stated end whose definition line meets the other part but with no end-row
  node over it gives the note "no lattice of another part under it" and no refusal. Closed by
  the refusal (11.1 decision 5, `de6d64de`).
- P86 (Task 5b): the guide names both `moved` and the refusal length as the value to state
  (0.2013 against 0.2011 m at 5 deg). Fixed in the fix wave: the guide names the refusal length
  only (at 5 deg `moved` is 0.1973 m, the refusal 0.2011 m).
- P87 (Task 5b): `_stated` read two times; `_stated_reach_text` has 9 positional arguments; the
  subject of 8d894784 says +-1.5e-6 m (the test has +1.75e-6 and -1.25e-6 m); a third
  tests-only commit; the guard order; `JunctionWarning` comes before the refusal of the snap.
  Code parts done (`218a726b`): one read of `_stated`, keyword-only arguments. History parts not
  done (P217: no rebase).
- P103 (Task 7a): the module docstring says "each point whose line meets the mean surface"; the
  first path holds only the points within the stated length. Fixed in the fix wave: the
  docstring says "within the stated length" (the code does not change). The behaviour is not
  done (P217: a change of the search length needs a decision).
- P104 (Task 7a): `docs/write-a-craft.md:273` is 129 characters; the commit message names a
  guard count from before an amend; tests 2 and 3 do not assert the welded wing line; one
  comment does not say that the stated length is not in its measure. Done (`218a726b`): the
  line is wrapped, tests 2 and 3 assert the node line of the record at the place within
  `SAME_ETA`, the docstring of `over_points` says it. The commit message: not done (P217).
- P114 (Task 7): the README sentence of Task 7a is in the Task 7 commit;
  `tests/solver/test_wave_table.py:305-308` loads the craft a second time; `tests/oracle.py`
  `KEY_PATHS` now hashes the 4.7 MB file B (the stamp is cold one time); the mass cases of
  `test_poc.py` only show that the file loads. Done (`208b1103`): one load in the wave table
  test; the mass cases assert the mass of the body. Not done (P217): the commit history and
  `KEY_PATHS` (it changes the identity of the stored reference results).
- P138 (Task 9a): the rule acts only when the lattice row is exactly at the joint; a hard point
  within `SAME_ETA` that the merge keeps gives the element after with no message. Fixed in the
  fix wave (Important 1 of the final review; section 14).
- P139 (Task 9a): the branch for a reversed element before the joint has no test. Fixed in the
  fix wave: a test with Inner of the 3-element `kinked.foil` part reversed.
- P140 (Task 9a): tests 6 and 8 copy 9 lines that make the 3-element file. Done (`218a726b`):
  one helper `_kinked_three` for tests 6, 7 and 8.
- P141 (Task 9a): `_place` reads each joint of each part again with `node_surface`. Wrong
  (`task-13-review.md`, minor 5; P238): the second read gives the node line value at wing joint
  3, where it is not bit equal to the batched `mean_surface` row (4 of 5 breaks are bit equal at
  2 deg); it is the node line rule, not a waste.
- P142 (Task 9a): the docstring of `junctions.py:11` does not name the joint rule of line 37.
  Fixed in the fix wave: one clause names `node_surface` for the line of a break.
- P143 (Task 9a): a panel that ends at a joint of the rule has its pivot on the element after.
  Wrong (final review): `_panel_rule` refuses a moving panel on a foil with a source, and only a
  spline part with a source has a declared tolerance, so the case cannot occur.
- P153 (Task 9): the roll assert accepts 22.04 N m while the value is 5.9 N m; `MIRROR_N` 1.0 N
  against 0.87 N measured (13 % margin). Done (`208b1103`, P218): the guard `ROLL_GUARD_NM`
  12.0 N m; `MIRROR_N` stays 1.0 N.
- P154 (Task 9): `KNOWN_KINDS` of `poc_craft_record.py` lists `radar_acquiring`, which the POC
  does not need. Done (`208b1103`).
- P160 (Task 10): the expected state list of `test_poc_plant.py:448-449` is made with the same
  expression as the run file. Done (`208b1103`): a literal list of the names.
- P161 (Task 10): the open-loop test asserts finite states and an active command only; a slow
  divergence passes. Not done (P217: a drift bound is open point 9, project 3).
- P162 (Task 10): `measure_step.py` `_poc` holds a second copy of the trim call; `--speeds` and
  `--lift` are ignored for `poc` with no error; the top fields of `step_real.json` are wrong for
  this run. Parts 2 and 3 done (`208b1103`): `--speeds` and `--lift` are refused for `--craft
  poc` alone, and the top fields come from the case (section 8). Part 1 left (L127: the run file
  has no function to call; open point 23).
- P163 (Task 10): the numbers of sections 7 and 8 come from scratch scripts at a commit before
  the Task 10 files. Done for section 8 (a new measure with the committed script at
  `48a9a0d3`); section 7 was not made again.
- P167 (Task 9): the one-flap test does not check that the other flap adds almost no roll. Done
  (`208b1103`, `37236c3b`, `acdbc01b`): a share limit of 0.2 on the lift of the other side
  (measured 0.107, section 4; open point 24).
- P174 (Task 10): the citation of `minipoc_loop.md` in section 7 gives `mp_rt_lqi` with no line
  number. Done (this record: `minipoc_loop.md:225-227`).
- P182 (Task 11): the strut-continuation cost is 0.1628 m with no fraction (7.7 % of 2.11 m
  against the 7 % of design 7). Done (this record: 7.7 % of 2.1123 m in sections 10 and 11.1).
- P183 (Task 11): the rows of items 6 and 7 do not show each number that design 6.9 asks for
  (they are in sections 6.1 and 6.2). Done (this record, section 9).
- P184 (Task 11): the record is dense in places (L and P ids, long sentences). Not done (P217).
- P188 (Task 11): the reviewer found `control.py:45` only in an older FS2 copy; one long line.
  The first part is wrong (final review): on the FS2 branch `ros-sim`,
  `packages/fcs-vessels/src/fcs_vessels/poc/control.py:45` is `SAMPLE, STAGES = 0.05, 20`, so
  the citation is right. The second part is done (this record: the S1 line of 11.1 is wrapped).

The 3 points of P200 (after this record closed):

- Section 14 point 1 quoted the design sentence of one commit before `0370b9f1`. Done
  (`2f8ae320`).
- The status line of `final-fix-report.md`. Not done: no task of wave 2 takes it (P216 and P217
  do not name it); the file is a run record, not in the repository.
- The rudder comment of `vessels/poc/poc.py` said that 0.06 m is the next round value above the
  moved 0.0498 m. Done (`208b1103`): the comment names 0.0498 m as the length that the refusal
  names (measured 2026-12-22) and 0.06 m as the round value above.

The minors of the reviews of wave 2:

- Task 12 review, minor 1: the new README sentence came before "say it", and its line was 149
  characters. Done (`218a726b`).
- Task 12 review, minor 2: the module bullet of `junctions.py` was wider than the rule. Done
  (`218a726b`).
- Task 12 review, minor 3: the names `part` and `nodes` were used again after the loop. Done
  (`218a726b`: `stated_part`, `row_nodes`).
- Task 12 review, minor 4: the refusal text could be read as if the result depends on the
  length. Done (`218a726b`: "is stated, and at this length and at each other length the mesh
  gives no junction record and no wake rule").
- Task 12 review, minor 5: `_stated_tee_parts` and `_stated_solve` copy the flat T of `tee`.
  Left (L132: `tee` meshes inside, so with a stated length it gives no craft; 15 lines stay).
- Task 12 review, minor 6: the count of nodes came from a second mesh. Done (`218a726b`: the
  literal 5).
- Task 12 review, minor 7: the subject of `de6d64de` has the focused count of the run before a
  lint fix. Not done (P224: history).
- Task 13 review, minor 1: a space after `=` was removed in `tests/mesh/test_junctions.py:26`.
  Done (`823ad9b7`).
- Task 13 review, minor 2: one `reach_m` assert did the same test as the line before it. Done
  (`823ad9b7`).
- Task 13 review, minor 3: the flag remedy said "part of 2 or more elements" two times. Done
  (`823ad9b7`).
- Task 13 review, minor 4: the subject of `218a726b` says "limit 20.8 mm"; the limit is 20 mm.
  Not done (P238: history; `52c2f170` corrects the test).
- Task 13 review, minor 5: P141 was "left" but is partly "wrong". Done (P238: P141 is marked
  wrong).
- Task 14 review, minor 1: the docstring of `OTHER_SIDE_LIFT_SHARE` gave +7198 N, which is not
  in the record. Done (`37236c3b`: +7200.2 N on both sides, +67148.4 and +67147.4 N).
- Task 14 review, minor 2: the check is on the side lift, not on the roll, and 11 % is not
  "almost no". No action (P230; the reviewer says none is needed; open point 24).
- Task 14 review, minor 3: two numbers for the roll before the node line rule (+18.54 and
  +18.3 N m). Done (`37236c3b`: +18.55 N m in both comments).
- Task 14 review, minor 4: the docstring of `measure_step.py` is cut after the added sentence.
  Done (`37236c3b`).
- Task 14 review, minor 5: the literal name list of `test_poc_plant.py` is a pin that changes
  with a craft rename. No action (P230; the brief wants the pin).

### 11.5 The open points for the owner (26 points: 24 open, 2 closed on 2026-12-22)

1. `wake_on_plane` at 35 kt: 2 free wake nodes put on the plane; the line has no subject, so
   the part is not known; the cause on the POC was not examined (section 6.2, P151).
2. The shaft at 35 kt: 29.825 rev/s, 0.655 rev/s beyond 29.17 rev/s at pitch 0. At pitch 0 the
   band of project 3 is narrower than the band of the solve (design 11, risk 4).
3. The roll that stays: about +5.8 N m at the 25 kt trim (26 % of 22.04 N m; the front foil
   gives +6.83 N m), +6.3 to +6.9 N m in the band. The cause was not measured; the wing lattice
   is a mirror to 0.053 mm at each other node line (section 4.1).
4. The centre of gravity: HS (6.518, z 1.1411744) against FS2 `physical.py:23-24` (6.495, z
   1.72875 "above the baseline"); the datum of the FS2 z was not checked (section 7; project
   3).
5. One joint rule for each part (not taken) moves the baseline craft `file_minipoc_gomboc` by
   not more than 1e-9 m (design 6.2, P131). Closed (Denis 2026-12-22, 11.1 decision 4): the rule
   stays for a part with a declared tolerance only (design 6.2 at `f56d3136`; no code change).
6. The wave table and P4: the P4 speed of the full POC is 5.484 m/s (10.66 kt), below the low
   end of the band, 7.717 m/s, so the stop S5 did not come (`tests/solver/test_wave_table.py`
   asserts it). The estimate of plan point 7 was 5.3 m/s (not measured). The `poc` block of
   `free_surface.json` was made apart from the W5 run: no W5 case ran again with the full POC
   (`docs/validation/free_surface.md:53`).
7. Speeds below 18 kt were not trimmed on the built craft. The draft needed a flap beyond its
   stop at 15 kt (24.35 deg, design 4.4); the band of the solve starts at 15 kt.
8. The elevators give about +1918 N down with both flaps at +5 deg (captive); the cause was not
   measured (section 4).
9. The open-loop second of the run file shows no stop, not stability (P155, P161).
10. The propeller margin: the J 1.35 end is 27 % below the trim shaft speed at 25 kt; at 15 kt
    the shaft limit gives J 0.4714, below the end of the curve (section 6.1; project 3).
11. `hs.describe` tells the build notes only with a solve; design 6.2 says "the note is in
    `hs.describe`" (P32).
12. `hs.describe` shows `continued` only for an end with a stated gap (P57).
13. A stated end that passes through the other part is cut back to the surface (P58).
14. A stated end with no end-row node over the other part gives a note, not a refusal (P85).
    Closed (Denis 2026-12-22, 11.1 decision 5): such an end is now refused (design 6.3 at
    `f56d3136`, commit `de6d64de`).
15. The three mesh rules of 11.1 and the continuation of rule 3 have no source; the corpus
    has none (P68, design 4.6).
16. With `tables=None` the pods give no load (a concern of Task 7, P107).
17. The record files of sections 1 to 8 are outside the repository (L86).
18. The process: Task 0 had no reviewer (P26); the reviews of Tasks 7, 9a, 9 and 10 ran beside
    the next task, and the fix rounds of Tasks 9 and 10 had a scoped review by the same reviewer
    (P109, P136, P149, P166, P173: "skill deviation").
19. The run file of the POC has not run in the plant node or in a ROS loop; `ros/README.md`
    says so.
20. At a joint with a permitted angle the normals gate judges the pair of strips across the
    joint against cos(135 deg) = -0.7071 in place of 0 ("1 across a bend"); a flipped normal
    there still fails. On the POC this is the centre joint of each elevator (L11, item 3).
21. The rudder junction stands on few points: 1 of the 17 chord points of the end line
    (`declared_junctions`) and 1 of the 5 end-row nodes (the snap) are over the elevator, the
    leading node only; nodes 1 to 4 are 0.091 to 0.366 m aft of its trailing edge (L35, L46).
    Measured before the refusal (`~/claude-scratch/2026-12-22/poc-refusal/probe_hits.json`,
    -5 to 5 deg in steps of 0.25 deg): each rudder has 1 of its 5 end-row nodes over the
    elevator at each step (each front strut 2 of 7). With the refusal (`de6d64de`), a rudder end
    row with no node over the elevator is now an error, not a note.
22. A stated end on another frame, or with no node line of the other part to weld on, still
    gets a note and no record (`junctions.py:764` and `:771-779` at `de6d64de`; P226,
    `task-12-review.md`). This is outside the rule of design 6.3.
23. `scripts/measure_step.py` keeps its own copy of the trim call of the run file, because
    `vessels/poc/plant.py` runs at import and has no function to call (P162 part 1, L127).
24. With one flap at +5 deg the lift of the other side moves by a share of 0.107 of the side of
    the flap (+7200.2 N against +67148.4 and +67147.4 N; the record of Task 9, section 4). The
    cause was not measured. The test limit is 0.2 (no source).
25. When two stated ends in one craft get no junction, the refusal names the first only (the
    order of the parts); a second run gives the next (`task-12-report.md`).
26. Test cases with thin margins (`task-13-report.md`, concerns 1 and 2): the far-weld case has
    the foot 0.23 mm inside the outermost node line of the foil, so a change of the strip layout
    rule can break it (then the test fails loudly); the ring-move case needs a twist of 30 deg (a
    made case, no physics).

Closed (not an open point). A correction to Denis (P128, P177): in Task 9 the controller
told him "2 tests pin the element after and change on purpose". For one of the two this was
wrong: the first scratch form had one real failure (the loft refused the bent joint of
`kinked.foil`), and the middle joint of the POC wing flipped by 3.6e-6 in eta. The controller
gave Denis this correction on 2026-12-21, in the message after his approval of the joint
rule.

## 12. The whole test tiers (item 10)

### 12.1 The run on the final tree of wave 2

The whole tiers ran one more time at the end of wave 2 (P213), on head `48a9a0d3`. The
controller ran them with `HS_STORE`, `HS_STORE_SIFLY`, `HS_STORE_POC` and `FCS_SANDBOX2` set,
each tier under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. The logs
are in `~/claude-scratch/2026-12-22/poc-minors/tier/` (not in the repository): `head.txt` gives
the head and the two exit codes, `start.txt` the start and the end (epoch seconds 1797921251
and 1797922086, 835 s for both tiers).

| Tier | Command | Result | Time | Exit code | Log |
|---|---|---|---|---|---|
| test-all | `pixi run test-all` | 4759 passed, 1 skipped, 24 xfailed | 746.37 s | 0 | `test-all.log` |
| test-ros | `pixi run -e ros test-ros` | 170 passed | 84.37 s | 0 | `test-ros.log` |

The tree of the run: head `48a9a0d3` with the edits of wave 2 to this record not committed. No
test reads this file (grep of `tests/`), so the commit that holds these counts changes the record
only. The ROS packages of this worktree were built already, so `test-ros` started one time.

Against the run on `0370b9f1` (12.2): 3 more passed tests in `test-all`. `git diff --stat
0370b9f1 48a9a0d3 -- tests` gives 8 files; the diff adds 3 test functions and removes none:
`test_the_ring_move_of_a_stated_gap_reaches_the_stated_length` (Task 13, P55),
`test_a_stated_end_with_no_node_over_the_other_part_is_refused` and
`test_a_stated_end_that_a_record_of_another_part_joins_keeps_its_note` (Task 12). The two lines
`-def test_` of the diff are two tests that the diff shows again (one moved in its file, one
with a new argument), not removed tests. The `reach_m`
line that Task 13 removed is one assert in a test, not a test. No parametrize list changed.
`test-ros` has the same count (170) as the run on `0370b9f1` and as `main`.

The skip count is equal (1). No `-rs` run was made on this head; the cause is taken from the
`-rs` run of 2026-12-21 (P207): `tests/test_flight.py:19`, `fcs_poc_pycontrol` not installed.

`test-all.log` also gives "reference results: 69 read, 82 computed" (the run on `0370b9f1`: 79
read, 82 computed). The key of a stored result holds the stamp of the files of `KEY_PATHS`
(`tests/oracle.py:71`), and `src/hydrosandbox` is one of them. `src/hydrosandbox` changed before
each run (2 files from `0370b9f1` to `48a9a0d3`), so the store was cold and each value was
computed one time (a worker takes the lock of the key and reads the file again before it computes,
`tests/oracle.py:319-328`). A "read" is a read by a worker that did not compute the value; the
main process adds the counts of the workers (`tests/conftest.py:313-324`). So the count of reads
depends on which tests each worker of pytest-xdist runs, and it can change from run to run.

### 12.2 The earlier run, on `0370b9f1`

The whole tiers ran one time on the final tree of 2026-12-21: head `0370b9f1` (after the fix
wave of the final review, section 14). This run does not cover the code of wave 2.
The controller ran them with the environment variables `HS_STORE`,
`HS_STORE_SIFLY`, `HS_STORE_POC` and `FCS_SANDBOX2` set. The logs are in
`~/claude-scratch/2026-12-21/poc-craft/tier/` (not in the repository); `head.txt` gives the head
and the exit codes.

| Tier | Command | Result | Time | Exit code | Log |
|---|---|---|---|---|---|
| test-all | `pixi run test-all` | 4756 passed, 1 skipped, 24 xfailed | 772.58 s | 0 | `test-all.log` |
| test-ros | `pixi run -e ros test-ros` | 170 passed | 85.46 s | 0 (second start) | `test-ros.log` |

`test-all.log` also gives "reference results: 79 read, 82 computed".

Comparison with the last whole run on `main` (`docs/validation/minipoc_loop.md:518-519`, head
`ab3a8b85`): `test-all` 4617 passed, 1 skipped, 24 xfailed; `test-ros` 170 passed. This branch
has 139 more passed tests in `test-all`, the same skip count (1) and the same xfail count (24).
`test-ros` has the same count (170).

The one skip. The quiet run does not name it. The skip is `tests/test_flight.py:19`
(`pytest.importorskip("fcs_poc_pycontrol")`): the module `fcs_poc_pycontrol` is not in the
default environment (`importlib.util.find_spec` gives None). The controller confirmed it later
with `-rs` (P207); with the mark expression of `test-all` the 25 POC tests (7 flight, 4 plant,
14 craft) are selected, so they ran. The skip count is that of
`main`, so this branch adds no skip. `HS_STORE_POC` was set; the POC tests skip only when it is
not set, and a skip of them would make the skip count larger than 1.

The first start of `test-ros` (`test-ros-first-build.log`) stopped with 7 errors at collection
in 0.50 s (`ModuleNotFoundError` for `hs_interfaces`, `hs_plant` and `hs_scene`); no test ran.
It was the first ROS build in this worktree: pixi activated the environment before the packages
were built (the warning "Could not find activation scripts: .../.cache/ros/install/setup.bash"),
so this is a setup effect of a new worktree, not a test failure; the second start, after the
build, is the run of the table (exit code 2, then 0, in `head.txt`).

## 13. The check of the learnings

`trail check --base main`, run from the worktree before the commit of this record (`main` is at
`e6d337fd`; `origin/main` is at `38c077b5`, older, so the base is `main`): no conflicts. It
gives 20 lines "worth a look"; each has the mark "can't fail the check: not about this file".

## 14. The final review

The final review of the whole branch (`e6d337fd..91ed5338`, one reviewer, report
`.superpowers/sdd/2026-12-21-poc-craft/final-review.md`) gives: ready to merge with fixes; 0
Critical, 1 Important, 11 Minor. One fix wave followed (commit dd195925 for the code, and one
commit for the texts and the tests of the minors).

Important 1: the node line rule (design 6.2) acted only at an `eta` exactly equal to the joint.
The lattice merges two hard points nearer than `SAME_ETA` (1e-9) into one and keeps the first,
so a flap end by `eta=` or `span_m` within 1e-9 of a joint can replace the joint. Such a row
read `mean_surface` (the element after, `place()` with `side="right"`). On the real POC wing at 2
degrees a flap end at joint 3 + 3e-10 got the element after (the rule says before), and a flap
end at joint 1 - 3e-10 got the element before (the rule says after): the node line was 0.129 mm
(leading edge) and 0.391 mm (trailing edge) off the node line of the joint, with no message. The
POC craft does not have this case: each of its rows is exactly at its break. The fix
(`SplineShape.node_surface`): a row within `SAME_ETA` of a joint is a row at the joint. When
`2 j > n` it gets the element before at its end, as before; else it gets `mean_surface` at the
`eta` of the joint, exactly. A row exactly at a joint and each row of a part with no declared
tolerance keep their bits. The constant stays in `hydrosandbox.mesh.lattice`; the importer reads
it from there (the layer table lets `importers` import `mesh`). Two tests of the real wing went
from fail to pass; one more test covers a reversed element before a joint (P139). The 25 kt trim
rows (roll +5.844 N m, yaw -2.007 N m, sway -0.2308 N) and the captive roll with both flaps at +5
degrees (+7.89 N m) do not change: the record script gives the same value in each of its 3446
value fields (only the 6 time fields differ).

The minors fixed in the wave:

- Minor 1: the test of the parameter ends (`tests/vessels/test_poc.py`) uses `hs.mesh` and
  asserts that the gates pass at incidence -5 and 5 degrees and at the two mass ends.
- Minor 2 (P86): the guide names the refusal length only (section 11.4).
- Minor 3 (P142) and Minor 7 (P103, the docstring only): `junctions.py` docstrings.
- Minor 4: the command of the mark `plant_run` (`pyproject.toml`) sets `HS_STORE_POC`.
- Minor 5: the count of 11.4 (32 lines, P182, P183, P184 and P188 added).
- Minor 6: a test that `end_gap_m` of `SolidFile.foil` and `SolidFile.strut` reaches the part.
- Minor 9 (P139): the test of Important 1 above.

Not fixed (they wait): Minors 8, 10 and 11, and the other deferred minors of 11.4.

The fix wave adds 7 rulings of the builder (L114 to L120, "Final fix:"). They are in the report
of the fix wave (`.superpowers/sdd/2026-12-21-poc-craft/final-fix-report.md`), not in 11.3 and
not in its count.

Three points go to the owner:

1. The `SAME_ETA` finding and its fix (above). The count rule still decides the side with no
   threshold in `eta`; a row is at a joint within `SAME_ETA`, the value by which the lattice
   merges hard points. Design 6.2 says "The side has no threshold in `eta`", and its next
   bullet gives the `SAME_ETA` rule of a row at a joint.
2. A stated end with no end-row node over the other part gets a note and no junction record
   (open point 14, P85). The reviewer's view: refuse an end with `end_gap_m` in that case.
   Closed on 2026-12-22: refused (below).
3. One joint rule for each part (open point 5, P131). The reviewer's view: one rule (one code
   path less, a move of not more than 1e-9 m on one baseline craft). Closed on 2026-12-22: the
   rule stays for a part with a declared tolerance only (below).

### 14.1 After the final review (wave 2)

Denis answered on 2026-12-22: "1 keep for tolerance, 2 refusal, can also do the 27 Minor"
(P210). Decision 1 keeps the node line rule for a part with a declared tolerance only (point 3
above; design 6.2 at `f56d3136`). Decision 2 refuses a stated end that gets no junction (point 2
above; design 6.3 at `f56d3136`). He did not answer the other open points or the question of
the merge (P211). Three tasks followed, one builder at a time (P216):

| Task | What | Commits | Review |
|---|---|---|---|
| 12 | the refusal of a stated end with no junction | `de6d64de` | Approved; 0 Critical, 0 Important, 7 Minor (`task-12-review.md`) |
| 14 | the minors of the craft, the tests and the scripts | `208b1103`; fix rounds `37236c3b`, `acdbc01b` | Approved; 0 Critical, 0 Important, 5 Minor (`task-14-review.md`); the fix rounds had a scoped check by the controller, no reviewer (P231, P233) |
| 13 | the minors of the mesh and the importer | `218a726b`, `52c2f170`; fix round `823ad9b7` | Approved; 0 Critical, 0 Important, 5 Minor (`task-13-review.md`); the fix round had a scoped check by the controller, no reviewer (P239) |

The controller added the design changes in `f56d3136` (6.2, 6.3) and `48a9a0d3` (6.1, the flag
remedy as built). The state of each minor is in 11.4, the rulings in 11.2 and 11.3, the new
open points in 11.5 (22 to 26).

The whole-branch review was not made again. Each task of wave 2 had its own task review, and
the whole tiers ran again on the final code (section 12.1).

## 15. The engines (2026-12-30)

Each propeller has the torque curve of its engine since 2026-12-30 (`hull.md`, section 10.4). The trims of
this file do not change: a trim gives the speed that the boat needs, and a health line when the engine
cannot hold it. This line comes at 15 kt (303 kW needed), 33 kt (284 kW) and 35 kt (322 kW), at pitch 0
and 1.0 m; the engine gives about 270 kW at the propeller.
