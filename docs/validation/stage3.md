# Stage 3: the craft files against the typed crafts of stage 2

Note (2026-12-07): after this record, the MiniPOC craft file took three Gomboc values (yaw travel 15 deg, propeller limit 116.7 rev/s, wake fraction 0.09; design 2026-12-07-craft-decisions, B1). This record shows the values before that change; it is not made again.

Axes: body axes, +x forward, +y starboard, +z down. Point: each wrench and each moment is about the body origin of the typed craft of stage 2 (MiniPOC: CAD point (0.85, 0, 0.135) m; kitefoil: CAD point (0, 0.088, 0) m), where no other point is named.

## The results in short

1. **The origin.** Step 0 moves the body origin to the CAD origin. With the rotation rates of `NU` this alone moves the captive loads by up to 0.00336 of F (MiniPOC, 0.86 m) and 5.41e-05 of F (kitefoil, 88 mm). The cause: the straight wake of a captive solve runs along the velocity of the body origin (`solver/reference/step.py`, about line 612). With the rates at 0 the difference is 1.97e-13 and 1.61e-15; with the wake of the old origin 1.94e-13 and 1.23e-15: round-off. So each number "against the step before" is free of it. Each MiniPOC number "against today" of a case with rates holds it. Against today, step 0 alone and step 1a: plain 0.00336 and 0.00788; moved 0.00254 and 0.0101; tables 0.00335 and 0.00787 (of F). Steps 2 to 4k: 0.00714 to 0.00989; 1b and 1c (moved, the largest case): 0.011 and 0.0111. The Warp engine has the same wake rule (`solver/device/captive.py`, by a reading of the code); its effect there is not measured. The trims have no rate.
2. **Step 1a is mostly the lattice.** At the strip rule 1a differs from step 0 by 8.61 N (plain), 18.5 N (moved) and 6.34 N (straight ahead). With 24, 32, 48 and 64 strips on the front foil: 3.83, 2.86, 2.59, 2.1 N (plain) and 4.56, 3.23, 2.68, 1.96 N (moved). The rest of step 1a (the shapes, the incidence, the flap ends, the wake length) at a converged lattice is not measured: the total difference still falls at 64 strips. The strut differences do not fall after 32 strips (moved, port strut: 0.35, 0.425, 0.522 N). The strip rule is not converged: the vertical force of the typed craft moves by 14.5 N (1.28 %) from the rule to 64 strips straight ahead (13.5 N at `NU`). It still moves by 3.9 N from 48 to 64 strips: the converged value is not known. The 14.5 N is more than each other step of this report, except 1a. It is a fact of the lattice of today, not a change of this stage.
3. **Step 4 is the largest trim move.** The mass and the centre of gravity of `Parameters.bic` move the trim at 6 m/s (no tables) by pitch -0.959 deg, rake 1.11 deg, shaft -0.684 rev/s. The craft file trims at pitch -3.66 deg, rake 2.99 deg, shaft 39.9 rev/s. Against today the craft file trims by pitch -0.935 deg, rake 1.24 deg, shaft -0.609 rev/s and heave -0.0978 m/s (no tables); pitch -0.931 deg, rake 1.26 deg, shaft -0.345 rev/s and heave -0.0974 m/s (tripped).
4. **The kitefoil as a solid craft** moves the loads by 0.000893 of F with no tables and 0.000886 of F with the tables, and the trimmed elevator by -0.112 deg (no tables) and -0.12 deg (tripped). Its blend is within 0.0071 of the mean chord at the edges at 400 places (gate 0.0053; the tolerance is 0.01).
5. **The craft file is not symmetric** (ruling W2: the two halves of the front file meet 0.125 mm to port of the centre plane). Each trim of a step with the whole front file (1a, 2, 3, 4, 4k) leaves a side force of 0.52 to 0.67 N, with the health line "not symmetric". 1b (the starboard half and its mirror about the meet plane): 0.017 N, with the line. 1c (the same craft with its plane on the centre plane): 0.00038 N, and no such line.
6. **The yaw hinge moment changes sign** with the pivot of the file (step 2): -0.405 N m (1a) to +0.109 N m (2), +0.180 N m at step 4. The yaw actuator holds a moment of the other sign.
7. **All 24 of 24 trims converged.**
8. **The today column is the baseline** where the baseline can check it: 88 of 88 digests and trim values are equal. The trim of step 4 equals the baseline of the craft file (`file_minipoc`): 12 of 12. Repeat: this run (with `--fresh`; the store held the 112 drag tables before the run: no table was made; the cuts of the kitefoil were made in this run: 1411 kernel cuts in the whole process, the measures of the geometry section included) and the run at `24a79f7` give 7561 of 7561 equal numbers in 122 common records, compared bit by bit; number paths only in this run: 0, only in the run before: 0; records only in this run: 0, only in the run before: 0.

## The run

Measured at commit `f934684` (code id `d7a9017d72c706f8`); text written at `f934684`. Warp trims on NVIDIA GeForce RTX 5060 Ti, 595.99.02, Warp 1.19.0. Command: `pixi run python -m scripts.report_stage3 STORE_FOLDER`. In an empty store a first run lists the 112 drag tables and stops with the one command that makes them. The run that made the records took 327 s. The comparison with an earlier run: the same command with `--fresh --against OLD_CACHE` (the `report_cache.json` of the store folder of that run).

Cases: the captive cases of the baseline on the reference engine at `NU` = (6.0, 0.3, 0.2, 0.02, 0.03, 0.04) (u, v, w m/s; p, q, r rad/s): `plain`, `moved` (the angles of `crafts.MOVED`), `tables` (drag tables, tripped). The Warp trims of the baseline (MiniPOC 6 m/s: pitch, `rake_port`, `shaft_port` solved; kitefoil 4 m/s: pitch and `elevator`), with no tables and with the tables (tripped). The cases of a craft file are the same physical motion (ruling W3): `v + omega x dr` at its origin, the yaw angles and commands negated (the yaw axis of the MiniPOC craft file points up).

Scales: F is the total force of the case compared against (MiniPOC about 1600 N, kitefoil about 690 N). L is the largest lattice span of the typed craft (MiniPOC 1.0316 m, kitefoil 0.8575 m). Each part number: `stage3-parts.md`; each number: `stage3.json`.

## Summary: each step against the step before

dF, dM: the total force and moment difference, the largest of the three cases (the case named). Trim: the largest change of the pitch or of a joint or flap command, and of a shaft, over the two trims. Today: dF / F against the typed craft (the largest case; it holds step 0, result 1).

| Step | What changes | Tables | dF, dF / F | dM | Largest part | Trim | Today |
|---|---|---|---|---|---|---|---|
| MiniPOC 0 | the typed MiniPOC moved to the CAD origin, written in CAD axes, yaw axis up | today | 5.43 N, 0.00336 (plain) | 3.67 N m (tables) | 4.01 N elevator_stbd (plain) | -6.99e-06 deg pitch; shaft -1.72e-06 rev/s | 0.00336 (plain) |
| MiniPOC 1a | the spline parts of the two `.foil` files (whole front file); pivot, hinge 0.618 and body of today **(mostly the lattice: see 1a)** | today | 18.5 N, 0.0106 (moved) | 11.9 N m (moved) | 40.5 N front_strut_port (moved) | 0.121 deg rake_port; shaft 0.0713 rev/s | 0.0101 (moved) |
| MiniPOC 1b | 1a with the front file as its starboard half and its mirror about the meet plane (against 1a) | today | 2.86 N, 0.00165 (moved) | 1.1 N m (moved) | 1.36 N front_foil (moved) | 0.00584 deg pitch; shaft 0.007 rev/s | 0.011 (moved) |
| MiniPOC 1c | 1b with the plane of symmetry on the centre plane (against 1b) | today | 0.146 N, 9.13e-05 (plain) | 0.234 N m (moved) | 0.0787 N elevator_stbd (plain) | -2.21e-06 deg rake_port; shaft 4.98e-06 rev/s | 0.0111 (moved) |
| MiniPOC 2 | the pivot at the origin of the aft file (against 1a) | today | 0.368 N, 0.000213 (moved) | 0.241 N m (moved) | 0.267 N rudder_stbd (moved) | -0.00499 deg rake_port; shaft 0.00125 rev/s | 0.00989 (moved) |
| MiniPOC 3 | the hinge of the file, 0.5948 | today + YAN 0.5948 | 4.92 N, 0.00284 (moved) | 3.33 N m (moved) | 5.56 N front_foil (moved) | 0.0135 deg rake_port; shaft 0.00187 rev/s | 0.00908 (moved) |
| MiniPOC 4 | the mass and the centre of gravity of `Parameters.bic`: the craft file | today + YAN 0.5948 | 0 (the captive cases do not read the mass) | 0 | - | 1.13 deg rake_port; shaft -0.684 rev/s | 0.00908 (moved) |
| MiniPOC 4k | the kept tables of the craft file (against 4) | kept | 0.0145 N, 8.98e-06 (tables) | 0.00479 N m (tables) | 0.00792 N front_foil (tables) | 4.21e-05 deg rake_port; shaft 0.00181 rev/s | 0.00714 (tables) |
| kitefoil 0 | the typed kitefoil moved 88 mm to the CAD origin, written in CAD axes | today | 0.0379 N, 5.14e-05 (moved) | 0.0181 N m (moved) | 0.0354 N stabiliser (moved) | -6.63e-07 deg elevator | 5.41e-05 (plain) |
| kitefoil 1 | the craft file: solid parts cut from the STEP file | 53 on today's range | 0.616 N, 0.000893 (plain) | 0.184 N m (tables) | 0.374 N front_wing (plain) | -0.12 deg elevator | 0.000923 (plain) |
| kitefoil 1k | the kept tables of the craft file (against 1) | kept | 0.0184 N, 2.66e-05 (tables) | 0.00499 N m (tables) | 0.0105 N mast (tables) | 0.000477 deg elevator | 0.000924 (tables) |

## The MiniPOC

Each step is a craft that the script makes from `vessels/minipoc/minipoc.py` (ruling W12): the pivot (the rudder root, CAD x 0.106091 m), the hinge (0.618) and the body (71.1 kg, centre of gravity CAD (0.85, 0, 0.135) m) of today are given by hand, then they go one by one. The propellers, pods, radars, travels and actuators of the file equal today's after the move of the origin (checked by reading the file, not measured). Step 4 is the craft of `hs.load`: the layer ids are all equal, the plain case is equal bit for bit (the whole id differs by the axes only).

The table of step 3: the maker on the Reynolds range of today's YAN table (320821 to 891169, not on the grid), hinge 0.5948. A control table at the hinge of today on that range equals today's table in each array: yes. So step 3 is the hinge alone.

### Step 0: the typed MiniPOC at the CAD origin

dF / F and dM / (F L) against today (result 1):

| Case | `NU` (rates 0.02, 0.03, 0.04 rad/s) | rates 0 | `NU`, the wake of the old origin |
|---|---|---|---|
| plain | 0.00336, 0.00219 | 1.96e-13, 9.79e-15 | 1.93e-13, 9.57e-15 |
| moved | 0.00254, 0.00176 | 1.97e-13, 9.64e-15 | 1.94e-13, 9.35e-15 |
| tables | 0.00335, 0.0022 | 1.95e-13, 9.73e-15 | 1.92e-13, 9.54e-15 |

### Step 1a: the spline shapes

The lifting parts from the two `.foil` files, the whole front file (ruling W2: the halves meet 0.125 mm off the centre plane, the tips differ by 0.77 mm). The flaps have today's hinge; their ends come from `span_m` (ruling W10): flap_port eta 0.02232 to 0.50036 (y -0.509125 to -0.000125 m) against today's eta 0.02162 to 0.50000 (y -0.509000 to 0.000000 m). A flap end is a hard point of the lattice. The spline foil also has two more hard points (its element breaks), so 20 strips against 18.

| Case (against 0) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| plain | 8.61 | 0.00535 | 7.27 | 0.00438 | -0.441, -3.4, 7.9 | 3.36, -6.3, -1.4 | 29 (front_strut_port) |
| moved | 18.5 | 0.0106 | 11.9 | 0.00665 | 0.128, -17, 7.22 | 9, -6.89, -3.65 | 40.5 (front_strut_port) |
| tables | 8.62 | 0.00534 | 7.35 | 0.00441 | -0.61, -3.4, 7.89 | 3.36, -6.37, -1.46 | 29 (front_strut_port) |

The strip diagnostic (result 2): the same cases with more strips on the front foil (`hs.Solve.with_part("front_foil", least_strips=n)`), no tables; 1a minus 0, dF (N) and dM (N m):

| least_strips | Foil strips (0, 1a) | 1a - 0, straight: dF, dM | plain: dF, dM | moved: dF, dM | moved, strut port, stbd: dF | Fz of 0, straight |
|---|---|---|---|---|---|---|
| rule (16) | 18, 20 | 6.34, 4.8 | 8.61, 7.27 | 18.5, 11.9 | 40.5, 17 | -1136.13 |
| 24 | 26, 28 | 3.18, 0.487 | 3.83, 1.8 | 4.56, 1.88 | 1.07, 0.391 | -1140.35 |
| 32 | 34, 36 | 2.09, 0.558 | 2.86, 1.04 | 3.23, 0.996 | 0.35, 0.32 | -1143.23 |
| 48 | 50, 52 | 1.86, 0.587 | 2.59, 1.4 | 2.68, 1.19 | 0.425, 0.235 | -1146.74 |
| 64 | 68, 67 | 1.22, 0.482 | 2.1, 0.784 | 1.96, 0.886 | 0.522, 0.286 | -1150.66 |

Two more crafts, straight ahead, at the rule (the side force of the port and of the starboard front strut). Step 0 with the spline front foil: -22.57 / 22.49 N. Step 1a with the typed front struts: -22.57 / 22.49 N. Step 1a: -22.34 / 22.53 N; step 0: -3.65 / 3.65 N. So the strut side loads follow the front foil, not the struts.

### Step 1b and step 1c: the front file made symmetric

1b: the starboard half of the front file and its mirror about the plane where the two halves meet (a copy of the file, each starboard element marked `DuplicatedAndReflected`: the rule of the reader, as in the aft file). That plane is 0.125 mm to port of the centre plane. So 1b is symmetric about the meet plane, not about the centre plane: straight ahead it has a roll moment Mx 0.121 N m (1a: 0.437 N m); lift times 0.125 mm is 0.141 N m (estimated). 1b against 1a measures the difference between the two halves of the file. The offset of the meet plane is in 1a and in 1b, so it is not in this difference; 1c against 1b measures it.

| Case (against 1a) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| plain | 2.13 | 0.00133 | 0.911 | 0.000551 | -0.0581, 0.265, 2.11 | -0.892, 0.114, 0.145 | 1.04 (front_foil) |
| moved | 2.86 | 0.00165 | 1.1 | 0.000615 | -0.0895, 0.199, 2.86 | -1.09, 0.108, 0.0692 | 1.36 (front_foil) |
| tables | 2.13 | 0.00132 | 0.917 | 0.000553 | -0.0162, 0.267, 2.11 | -0.894, 0.129, 0.16 | 1.04 (front_foil) |

1c: 1b with its plane of symmetry on the centre plane (the whole front unit 0.125 mm to starboard): a craft symmetric about the centre plane. Straight ahead Mx -9.3e-05 N m; its trims have no "not symmetric" line. 1c against 1b measures the offset of the meet plane.

| Case (against 1b) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| plain | 0.146 | 9.13e-05 | 0.212 | 0.000129 | -0.00844, 0.0721, 0.127 | -0.183, 0.0928, -0.0552 | 0.0787 (elevator_stbd) |
| moved | 0.136 | 7.88e-05 | 0.234 | 0.000132 | -0.00454, 0.0709, 0.116 | -0.212, 0.0853, -0.0531 | 0.0585 (elevator_stbd) |
| tables | 0.146 | 9.11e-05 | 0.211 | 0.000127 | -0.00805, 0.0721, 0.127 | -0.183, 0.0929, -0.0486 | 0.0787 (elevator_stbd) |

### Step 2: the pivot at the origin of the aft file

The joints at the origin of the aft file, CAD x 0.084641 m: 21.45 mm aft of the rudder root. At zero angles the pivot has no effect (plain and tables: 0). The joint loads (one `advance` step from the Warp trim with no tables; the moment about the joint axis, N m; yaw in the sign of the typed craft):

| Step | yaw_port: flow, buoyancy, total | rake_port: flow, buoyancy, total |
|---|---|---|
| today | -0.4016, 0.0000, -0.4016 | -0.4254, -0.1323, -0.5576 |
| 1a | -0.4047, 0.0000, -0.4047 | -0.4211, -0.1305, -0.5516 |
| 2 | 0.1086, 0.0000, 0.1086 | -0.4317, -0.0639, -0.4957 |
| 4 | 0.1802, 0.0000, 0.1802 | -0.3200, -0.0622, -0.3823 |

The yaw hinge moment changes sign at step 2: -0.405 N m (1a) to 0.109 N m (2), 0.180 N m (4). The load on the yaw joint turns the other way when the pivot moves to the origin of the aft file: the yaw actuator holds a moment of the other sign.

Captive cases against 1a: plain and tables 0 exactly; moved dF 0.368 N (0.000213 of F), dM 0.241 N m, largest part rudder_stbd 0.267 N.

### Step 3: the hinge of the file

| Case (against 2) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| plain | 1.25 | 0.00078 | 0.393 | 0.000238 | -0.0165, -0.269, -1.22 | 0.111, 0.373, -0.0521 | 1.36 (front_foil) |
| moved | 4.92 | 0.00284 | 3.33 | 0.00186 | -0.472, -1.06, -4.78 | 3.11, 0.848, -0.822 | 5.56 (front_foil) |
| tables | 1.25 | 0.000778 | 0.391 | 0.000236 | -0.0218, -0.269, -1.22 | 0.111, 0.371, -0.0522 | 1.36 (front_foil) |

### Step 4: the mass and the centre of gravity of the file

55.54 kg, centre of gravity CAD (0.794, 0, 0.185) m, the inertia from the radii of the file. The captive cases do not read the mass: each captive difference is 0 exactly. The trims move (result 3; the table below).

### Step 4k: the kept tables of the craft file

`tables="kept"`: the four kept tables on the Reynolds range rounded outward on the grid of factor 2 ** 0.25. Against 4 this is the effect of the Reynolds axis alone.

| Case (against 4) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| tables | 0.0145 | 8.98e-06 | 0.00479 | 2.89e-06 | -0.0144, -0.000714, -0.000472 | 0.000236, -0.00478, -7.87e-05 | 0.00792 (front_foil) |

### The trims of the MiniPOC

Angles in degrees, shaft in rev/s, heave in m/s. Tables: none or tripped. The last three columns: the rows that a straight trim does not solve (side force N, roll and yaw moment N m), about the point of this record; in brackets, the same rows about the body origin of the craft. Each trim of 1a, 1b, 2, 3, 4, 4k has the health line "the craft or its commands are not symmetric; this motion cannot trim it" (the tolerance of the side-force row, about the body origin of the craft: 0.007 N for 1a, 1b, 2, 3; 0.0054 N for 4, 4k; each row has its own tolerance, in its health line); the trims of today, 0, 1c have none.

| Step | Trim | pitch | rake_port | shaft_port | heave | force_y left | moment_x left | moment_z left |
|---|---|---|---|---|---|---|---|---|
| today | none | -2.7278 | 1.7458 | 40.479 | -0.28554 | 0.000325 | -0.000114 | 0.000101 |
| today | tripped | -2.7504 | 1.9626 | 56.063 | -0.28791 | 0.00036 | -9.91e-05 | 0.000107 |
| 0 | none | -2.7278 | 1.7458 | 40.479 | -0.28554 | 0.000337 | -0.000103 (-5.73e-05) | 9.61e-05 (0.000383) |
| 0 | tripped | -2.7504 | 1.9626 | 56.063 | -0.28791 | 0.000355 | -8.11e-05 (-3.32e-05) | 0.000113 (0.000415) |
| 1a | none | -2.6957 | 1.8672 | 40.551 | -0.28219 | 0.521 | 0.23 (0.3) | 0.0643 (0.507) |
| 1a | tripped | -2.7187 | 2.0832 | 56.129 | -0.2846 | 0.525 | 0.226 (0.297) | 0.0432 (0.49) |
| 1b | none | -2.6899 | 1.8637 | 40.558 | -0.28158 | -0.0166 | 0.0786 (0.0764) | 0.00856 (-0.00553) |
| 1b | tripped | -2.7129 | 2.0795 | 56.128 | -0.28399 | -0.0163 | 0.0778 (0.0756) | 0.00196 (-0.0119) |
| 1c | none | -2.6899 | 1.8637 | 40.558 | -0.28158 | 0.00037 | -0.000111 (-6.13e-05) | 0.000102 (0.000417) |
| 1c | tripped | -2.7129 | 2.0795 | 56.128 | -0.28399 | 0.000382 | -8.8e-05 (-3.65e-05) | 0.000109 (0.000433) |
| 2 | none | -2.6957 | 1.8622 | 40.552 | -0.28219 | 0.521 | 0.231 (0.301) | 0.0647 (0.507) |
| 2 | tripped | -2.7188 | 2.0784 | 56.13 | -0.28461 | 0.524 | 0.227 (0.298) | 0.0437 (0.489) |
| 3 | none | -2.7041 | 1.8756 | 40.554 | -0.28306 | 0.538 | 0.225 (0.298) | 0.0652 (0.523) |
| 3 | tripped | -2.7271 | 2.0918 | 56.132 | -0.28548 | 0.542 | 0.222 (0.295) | 0.0442 (0.505) |
| 4 | none | -3.6630 | 2.9894 | 39.87 | -0.38333 | 0.67 | 0.14 (0.231) | 0.0826 (0.652) |
| 4 | tripped | -3.6817 | 3.2197 | 55.719 | -0.38528 | 0.673 | 0.137 (0.228) | 0.062 (0.634) |
| 4k | tripped | -3.6817 | 3.2198 | 55.72 | -0.38528 | 0.673 | 0.137 (0.228) | 0.062 (0.634) |

The asymmetry (ruling W2): straight ahead at 6 m/s, no tables (N, N m):

| Step | Fy | Mx | Mz | Fz |
|---|---|---|---|---|
| today | 0.0003 | -0.0001 | 0.0001 | -1136.13 |
| 1a | 0.0772 | 0.4369 | 0.0892 | -1129.80 |
| 1b | -0.0345 | 0.1210 | 0.0244 | -1128.76 |
| 1c | 0.0003 | -0.0001 | 0.0001 | -1128.76 |
| 3 | 0.0824 | 0.4347 | 0.0901 | -1131.03 |

## The kitefoil

Step 1 is `vessels/kitefoil/kitefoil.py` as `hs.load` gives it: the front wing, the stabiliser and the mast cut from the STEP file (the tolerance rule, 0.01 of the mean chord). It also differs from the typed kitefoil by the flap given by `span_m`, the fuselage nose rounded to 0.1 micrometre, and the body made again from the same numbers. Its tables: 53 made for the airfoils of the solid craft on the range of the maker of today (0.8 x 3 m/s x c / nu to 1.25 x 10 m/s x c / nu, c the chords of the strips; not on the grid). Step 1k: the 53 kept tables (3 to 5 m/s, on the grid).

### Step 0

| Case | `NU` (rates 0.02, 0.03, 0.04 rad/s) | rates 0 | `NU`, the wake of the old origin |
|---|---|---|---|
| plain | 5.41e-05, 3.01e-05 | 1.61e-15, 2.28e-15 | 1.23e-15, 1.17e-15 |
| moved | 5.14e-05, 2.86e-05 | 9.74e-16, 1.15e-15 | 9.88e-16, 1.13e-15 |
| tables | 5.38e-05, 3e-05 | 1.61e-15, 2.27e-15 | 1.16e-15, 1.11e-15 |

### Step 1: the solid craft file

| Case (against 0) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| plain | 0.616 | 0.000893 | 0.181 | 0.000306 | -0.234, 0.471, 0.32 | 0.0429, 0.135, -0.112 | 0.374 (front_wing) |
| moved | 0.56 | 0.00076 | 0.142 | 0.000224 | -0.237, 0.471, 0.188 | 0.0421, 0.075, -0.113 | 0.373 (front_wing) |
| tables | 0.613 | 0.000886 | 0.184 | 0.00031 | -0.225, 0.472, 0.321 | 0.0427, 0.14, -0.112 | 0.371 (front_wing) |

### Step 1k: the kept tables

| Case (against 1) | dF (N) | dF / F | dM (N m) | dM / (F L) | dF x, y, z (N) | dM x, y, z (N m) | Largest part dF (N) |
|---|---|---|---|---|---|---|---|
| tables | 0.0184 | 2.66e-05 | 0.00499 | 8.42e-06 | -0.0183, -0.000922, -0.000622 | -0.00026, 0.00498, 5.81e-05 | 0.0105 (mast) |

### The trims of the kitefoil

No propeller: the trim does not solve the force along x (force_x left: the drag that a kite pull holds). The typed kitefoil already leaves a side force and a roll moment, with the health line "not symmetric": cause not shown.

| Step | Trim | pitch | elevator | heave | force_x left | force_y left | moment_x left |
|---|---|---|---|---|---|---|---|
| today | none | -3.9600 | 14.4101 | -0.27624 | -1.24 | -0.22 | -0.104 |
| today | tripped | -4.2186 | 16.9822 | -0.29425 | -24 | -0.221 | -0.104 |
| 0 | none | -3.9600 | 14.4100 | -0.27624 | -1.24 | -0.22 | -0.104 (-0.104) |
| 0 | tripped | -4.2186 | 16.9822 | -0.29425 | -24 | -0.221 | -0.104 (-0.104) |
| 1 | none | -3.9671 | 14.2985 | -0.27673 | -1.21 | -0.0592 | -0.0398 (-0.0398) |
| 1 | tripped | -4.2261 | 16.8620 | -0.29477 | -24 | -0.0592 | -0.0399 (-0.0399) |
| 1k | tripped | -4.2262 | 16.8624 | -0.29478 | -24 | -0.0592 | -0.0399 (-0.0399) |

### The geometry of the solid kind

The cuts that the rule chose; the gate (the distance of the blend to the solid over the mean chord); the leading-edge and trailing-edge points of the blend against exact cuts at 400 equal steps of `eta` (ruling X24), over the mean chord, at the `eta` given:

| Part | Cuts | Gate | Leading edge (eta) | Trailing edge (eta) |
|---|---|---|---|---|
| front_wing | 37 | 0.0040 | 0.0060 (0.0025) | 0.0037 (0.7068) |
| stabiliser | 25 | 0.0053 | 0.0071 (0.9474) | 0.0042 (0.0551) |
| mast | 11 | 0.0031 | 0.0000 (0.9875) | 0.0032 (0.9875) |

Build of the solid parts, a new process each: first build in an empty store 65.6 s (217 cuts); kept build 0.24 s (no kernel call).

## What is measured and what is not known

- Each number is measured on the machine above. Only one number is estimated: the lift times the offset of 1b (said there). No band and no verdict: step 4 gives the new values, with the lattice of result 2.
- The Warp trims are fp32: step 0 moves a trim angle by up to 1.22e-07 rad, a body velocity by up to 7.31e-07 m/s and a shaft by up to 1.72e-06 rev/s. That is the floor of a trim difference.
- The joint loads are those of one `advance` step from each Warp trim (fp32). A captive result has no joint load. `stage3.json` has the 4 joints (rake_port, rake_stbd, yaw_port, yaw_stbd) of each MiniPOC trim; the text gives yaw_port and rake_port of today, 1a, 2 and 4. No flap hinge moment is measured, and no load of the kitefoil flap.
- Steps 1b, 1c, 2, 3, 4 and 4k change one thing each. Step 1a changes several: the splines, the incidence about the quarter chord, the flap ends from `span_m`, the lattice that the new shape gives, the wake length from the span. Result 2 shows the lattice share; the rest of 1a is not split further. Kitefoil step 1 also changes several (the solid shape, its airfoils, the flap by `span_m`, the nose): not split.
- The difference of the shapes alone (1a at a converged lattice) is not measured: it still falls at 64 strips.
- NeuralFoil confidence is below 0.5 in some cells of today's tables and of the new tables (the health lines, in `stage3.json`): the section drag there is not reliable. Not examined here.
- The kitefoil edges were measured at 400 places; a miss between two places is not known. The gate measures from the blend to the solid only (a stated limit).
- Three numbers of the MiniPOC craft file follow the typed craft and disagree with Gomboc (the yaw travel, the propeller speed limit, the wake fraction). They did not change, so they are not steps: open points of the craft file.
- Not measured: a time march or a free flight of a craft file; the linear model of the trims (design section 11 does not ask for it); a trim that solves the side rows; the MiniPOC at another speed; the effect of the body origin on the Warp engine (the same wake rule, by a reading of the code).
- The baseline holds the trim of the MiniPOC craft file with no tables only: the trims of the kitefoil craft file and the trims with tables of the MiniPOC craft file have no baseline key, so the gate does not hold them.
- One machine: the Warp trims (and the `sim/warp` keys of the baseline) hold on this GPU, driver and Warp version.

