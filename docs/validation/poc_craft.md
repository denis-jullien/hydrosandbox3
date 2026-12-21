# The checks of the POC craft

Design: `docs/superpowers/specs/2026-12-21-poc-craft-design.md`. Plan:
`docs/superpowers/plans/2026-12-21-poc-craft.md`. Each section holds the results of one task of
the plan. Each number comes from a log or from a table file that the section names.

The craft: `vessels/poc/poc.py`. It is the full POC: a front foil with 2 flaps and 2 struts,
2 aft units (elevator and rudder), 2 propellers and 2 pods. The source is the Gomboc project at
commit `4be11b2`, beam C, date 2026-12-21.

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

These four kinds are all in `docs/validation/minipoc_loop.md` (the plant lines of `mp_rt_lqi`).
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
committed, outside a test process (so with the full wave table).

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
| `wave_part_unsteady` | 100 | not a kind of the trim; section 5.3 names it for one step from the trim, and `docs/validation/minipoc_loop.md` (the plant lines of `mp_rt_lqi`) has it |

No line of a kind outside these four comes in the 100 steps.

The tests are in `tests/vessels/test_poc_plant.py` (4 tests). Three of them need
`HS_STORE_POC` (marks `gpu` and `plant_run`); they load the run file one time with `HS_STORE`
set to it. The refusal test (no `HS_STORE`) needs no store.

## 8. The step time on the real craft (item 8)

The step time of the real craft: flaps, propellers, pods and the kept section tables, at the
trim of section 5 (the trim of the run file). The script `scripts/measure_step.py`, case `poc`:

    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
      pixi run python scripts/measure_step.py --store ~/claude-scratch/stores/xfoil/poc \
      --craft poc --out ~/claude-scratch/2026-12-21/poc-craft/measure/step_real.json

The case uses the solve of the craft file: dt 0.01 s, free surface "wave" with the full wave
table (key `df5ad192...`), the body origin 1.0 m above calm water. The six body velocities are
held. 100 steps to warm up, then 1000 timed steps. Each number of this section comes from
`~/claude-scratch/2026-12-21/poc-craft/measure/step_real.json` (not in the repository), except
the GPU memory of the last paragraph (from `nvidia-smi`). The values of the run are those of
the case `poc` in the file; the fields `free_surface` ("none") and `height_m` (null) at the top
of the file are the flags of the MiniPOC case, not the values of this run. It ran on the
branch `poc-craft` at commit `b412a6f5` with the files of Task 10 not yet committed.

The mesh: 364 bound rings, 82 strips, 277 wake rows (the counts of the draft, design 4.3).

| | p50 | p90 | p99 | mean |
|---|---|---|---|---|
| Step time | 6.340 ms | 6.376 ms | 6.427 ms | 6.346 ms |

The median and the p99 are below the time step of 10 ms (median 63 % of it, p99 64 %). The split
of the mean step (a second pass with a synchronize after the graph): graph 5.764 ms, inputs
0.099 ms, other host work 2.050 ms, overlap 1.566 ms.

The draft with no pods and no tables had 6.166 ms (design 4.3). The real craft is 0.174 ms
(2.8 %) slower. This document does not split the difference into the pods and the tables.

The run: RTX 5060 Ti, Warp 1.19.0, load average 0.52. On the GPU before the run (`nvidia-smi`):
the desktop (Zed, 194 MiB) and the search server of the corpus (202 MiB, GPU use 0 %); no
other compute job.
