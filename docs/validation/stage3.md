# Stage 3: the craft files against the typed crafts of stage 2

Made by `pixi run python -m scripts.report_stage3 STORE_FOLDER` at commit `a961c45` (code id `ead18d5777b30a1f`). GPU of the Warp trims: NVIDIA GeForce RTX 5060 Ti, 595.99.02, Warp 1.19.0. All numbers: `stage3.json`. One run each. Time: a first run in an empty store lists the 112 drag tables and stops (69 s; it cuts the kitefoil), the maker makes them (`pixi run -e tables make-tables <jobs file>`, about 9 s, measured one time), then this run made the record (292 s).

**Axes and point.** Body axes: +x forward, +y starboard, +z down. Each wrench is about one fixed physical point: the body origin of the typed craft of stage 2 (MiniPOC: the CAD point (0.85, 0, 0.135) m; kitefoil: the CAD point (0, 0.088, 0) m). The craft files have their body origin at the CAD origin. A case of a craft file is the same physical motion as the case of the typed craft (ruling W3): the velocity of its origin is `v + omega x dr`, and its yaw angles and yaw commands have the other sign (the yaw axis of the MiniPOC craft file points up).

**Cases.** The captive cases of the baseline (`tests/baseline/record.py`), on the reference engine: `NU` = (6.0, 0.3, 0.2, 0.02, 0.03, 0.04) (u, v, w in m/s; p, q, r in rad/s), `plain` (no angle), `moved` (the angles of `crafts.MOVED`), `tables` (the drag tables, tripped). The trims: the Warp trim of the baseline (MiniPOC 6 m/s: the port flap and yaw pinned at 0, the starboard commands tied to the port commands, the pitch, `rake_port` and `shaft_port` solved; kitefoil 4 m/s: the pitch and `elevator` solved), with no tables and with the tables (tripped).

**Scales.** F: the size of the total force of the case of the craft that is compared against. L: the largest span of the lattice of the typed craft (MiniPOC 1.0316 m, kitefoil 0.8575 m). The largest part difference is in N; divide by F for a fraction of the total.

## Summary: each step against the step before

dF, dM: the total force and moment difference, the largest of the three captive cases (that case named). Largest part: the part with the largest force difference. Trim: the largest difference of the pitch or of a joint or flap command, of the two trims; shaft: the largest difference of a propeller command (rev/s). Today: dF / F against the typed craft, the largest of the three cases. Each number against today has the difference of step 0 in it (the next section).

| Boat | Step | What changes | dF (dF / F) | dM (dM / (F L)) | Largest part | Trim | Shaft | Today |
|---|---|---|---|---|---|---|---|---|
| MiniPOC | 0 | the typed MiniPOC moved to the CAD origin, written in CAD axes, yaw axis up | 5.43 N (0.00336, plain) | 3.67 N m (0.0022) | 4.01 N (elevator_stbd, plain) | -6.99e-06 deg (flight/pitch) | -1.72e-06 | 0.00336 (plain) |
| MiniPOC | 1a | the spline parts of the two `.foil` files (whole front file); pivot, hinge 0.618, body and tables of today | 18.5 N (0.0106, moved) | 11.9 N m (0.00665) | 40.5 N (front_strut_port, moved) | 0.121 deg (command/rake_port) | 0.0713 | 0.0101 (moved) |
| MiniPOC | 1b | as 1a, the front file as its starboard half and its mirror (against 1a) | 2.86 N (0.00165, moved) | 1.1 N m (0.000615) | 1.36 N (front_foil, moved) | 0.00584 deg (flight/pitch) | 0.007 | 0.011 (moved) |
| MiniPOC | 2 | the pivot at the origin of the aft file (against 1a) | 0.368 N (0.000213, moved) | 0.241 N m (0.000135) | 0.267 N (rudder_stbd, moved) | -0.00499 deg (command/rake_port) | 0.00125 | 0.00989 (moved) |
| MiniPOC | 3 | the hinge of the file, 0.5948, and its table on today's Reynolds range | 4.92 N (0.00284, moved) | 3.33 N m (0.00186) | 5.56 N (front_foil, moved) | 0.0135 deg (command/rake_port) | 0.00187 | 0.00908 (moved) |
| MiniPOC | 4 | the mass and the centre of gravity of `Parameters.bic`: the craft file | 0 N (0, plain) | 0 N m (0) | 0 N (front_foil, plain) | 1.13 deg (command/rake_port) | -0.684 | 0.00908 (moved) |
| MiniPOC | 4k | the kept tables of the craft file (`tables="kept"`, the rounded Reynolds range; against 4) | 0.0145 N (8.98e-06, tables) | 0.00479 N m (2.89e-06) | 0.00792 N (front_foil, tables) | 4.21e-05 deg (command/rake_port) | 0.00181 | 0.00714 (tables) |
| kitefoil | 0 | the typed kitefoil moved 88 mm to the CAD origin, written in CAD axes | 0.0379 N (5.14e-05, moved) | 0.0181 N m (2.86e-05) | 0.0354 N (stabiliser, moved) | -6.63e-07 deg (command/elevator) | - | 5.41e-05 (plain) |
| kitefoil | 1 | the craft file: solid parts cut from the STEP file; tables made on today's Reynolds range | 0.616 N (0.000893, plain) | 0.184 N m (0.00031) | 0.374 N (front_wing, plain) | -0.12 deg (command/elevator) | - | 0.000923 (plain) |
| kitefoil | 1k | the kept tables of the craft file (`tables="kept"`; against 1) | 0.0184 N (2.66e-05, tables) | 0.00499 N m (8.42e-06) | 0.0105 N (mast, tables) | 0.000477 deg (command/elevator) | - | 0.000924 (tables) |

## The today column against the baseline

The values of the typed crafts of this report are those of the baseline (`tests/baseline/typed_crafts.json`):

| Craft | Check | Result |
|---|---|---|
| saved_minipoc | digest of each part wrench, `captive/plain` (`adapter.captive`) | 7 of 7 equal |
| saved_minipoc | digest of each part wrench, `captive/moved` (`adapter.captive`) | 7 of 7 equal |
| saved_minipoc | digest of each part wrench, `captive/tables` (`adapter.captive`) | 7 of 7 equal |
| saved_minipoc | each lattice part wrench of `Simulator.captive` (this report) = that of `adapter.captive`, plain, bit for bit | 7 of 7 equal |
| saved_minipoc | digests of `sim/result/captive` (moved, tables) | 19 of 19 equal |
| saved_minipoc | each value of the Warp trim, `sim/warp/trim` | 12 of 12 equal, largest difference 0 |
| saved_kitefoil | digest of each part wrench, `captive/plain` (`adapter.captive`) | 3 of 3 equal |
| saved_kitefoil | digest of each part wrench, `captive/moved` (`adapter.captive`) | 3 of 3 equal |
| saved_kitefoil | digest of each part wrench, `captive/tables` (`adapter.captive`) | 3 of 3 equal |
| saved_kitefoil | each lattice part wrench of `Simulator.captive` (this report) = that of `adapter.captive`, plain, bit for bit | 3 of 3 equal |
| saved_kitefoil | each value of the Warp trim, `sim/warp/trim` | 5 of 5 equal, largest difference 0 |
| saved_minipoc | each value of the Warp trim with tables, `sim/warp/viscous/trim` | 12 of 12 equal, largest difference 0 |
| file_minipoc | each value of the Warp trim of step 4 against `sim/warp/trim` of the craft file | 12 of 12 equal, largest difference 0 |

## The MiniPOC

Each step is a craft that this script makes from the craft file `vessels/minipoc/minipoc.py` (ruling W12): the things of today are given by hand, then they go one by one. The pivot of today: the joints at the rudder root (the typed place moved to the new origin, CAD x 0.106091 m). The hinge of today: 0.618. The body of today: 71.1 kg, the centre of gravity at the CAD point (0.85, 0, 0.135) m, the inertia of the typed craft. The tables of today: the four tables of `tests/data/crafts/minipoc_typed`. The propellers, the pods, the radars, the travels of the joints and flaps and the actuators of the craft file are those of the typed craft (read: the places are equal after the move of the origin). Three numbers of the craft file follow the typed craft and not Gomboc (the yaw travel, the propeller limit, the wake fraction): they did not change, so they are not steps.

Step 4 is the craft of `hs.load`: the layer ids (shape, mechanism, mass, propulsion, sensors, actuation, references) are all equal; the whole id differs (fe58256bd437781a against dc375a48fa664e87) because the variant is written in body axes and the craft file in CAD axes; the plain captive case of the two is equal bit for bit.

The table of step 3: the maker (`scripts/make_tables.py`) on the Reynolds range of today's table of `YAN_Minipoc_v6` (320821 to 891169, not on the grid), its flap range, the hinge 0.5948 (digest 1a1ff048b3db3e2b). A control table at the hinge of today on that range: its arrays against today's table: cl equal, cd equal, cm equal, confidence equal, re equal, flap_rad equal, alpha_deg equal (digests cc9f4307c9c579e4 today, e376e2adceb60833 control: the digest also holds the tool text).

### Step 0: the typed MiniPOC at the CAD origin

The typed MiniPOC with each place moved by `-dr`, written in CAD axes, its yaw axis negated (the yaw angles negated), against the typed MiniPOC. With the rotation rates of `NU` the difference is not round-off: the straight wake of a captive solve runs along the velocity of the body origin (`straight_step_wake`, `hydrosandbox.sim.simulator`), and the two origins have two velocities. Each result has the health line `captive: rotation rate with a straight wake`. With the rates at 0, or with the wake of the moved craft along the velocity of the old origin (a diagnostic of this script, `wake_along`), the difference is round-off:

| Case | NU as the baseline (rates 0.02, 0.03, 0.04 rad/s): dF / F, dM / (F L) | rates 0: dF / F, dM / (F L) | NU, the wake of the old origin: dF / F, dM / (F L) |
|---|---|---|---|
| plain | 0.00336, 0.00219 | 1.96e-13, 9.79e-15 | 1.93e-13, 9.57e-15 |
| moved | 0.00254, 0.00176 | 1.97e-13, 9.64e-15 | 1.94e-13, 9.35e-15 |
| tables | 0.00335, 0.0022 | 1.95e-13, 9.73e-15 | 1.92e-13, 9.54e-15 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 5.43 | 0.00336 | 3.66 | 0.00219 | -0.869, 2.51, 4.74 | 0.943, 3.24, -1.41 |
| moved | 4.42 | 0.00254 | 3.16 | 0.00176 | -0.544, 2.97, 3.22 | 0.372, 2.53, -1.86 |
| tables | 5.43 | 0.00335 | 3.67 | 0.0022 | -0.845, 2.51, 4.74 | 0.943, 3.25, -1.42 |

Each part against today, |dF| (N) / |dM| (N m); |F| of the part in the plain case of today for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 27.5 | 0.794 / 0.676 | 0.786 / 0.672 | 0.794 / 0.676 |
| elevator_stbd | 29.7 | 4.01 / 3.71 | 2.88 / 2.68 | 4.01 / 3.71 |
| front_foil | 1.51e+03 | 0.0842 / 0.303 | 0.248 / 0.288 | 0.0839 / 0.303 |
| front_strut_port | 86.9 | 0.154 / 0.0221 | 0.257 / 0.0384 | 0.154 / 0.0221 |
| front_strut_stbd | 134 | 0.0806 / 0.0215 | 0.0284 / 0.00514 | 0.0806 / 0.0215 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 2.22e-16 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 4.97e-16 |
| rudder_port | 17.4 | 0.974 / 0.761 | 1.36 / 1.05 | 0.974 / 0.76 |
| rudder_stbd | 104 | 2.25 / 1.79 | 1.9 / 1.52 | 2.25 / 1.8 |

### Step 1a: the spline shapes (the whole front file)

The lifting parts from the two `.foil` files (spline kind), with the pivot, the hinge, the body and the tables of today. The front file is the whole file (ruling W2): its halves meet 0.125 mm off the centre plane, the tips differ by 0.77 mm. The flaps are those of the craft file with the hinge of today: their ends come from `span_m` (ruling W10), not from the `eta` of the typed craft. Step 0: flap_port eta 0.02162 to 0.50000 (y -0.509000 to 0.000000 m); flap_stbd eta 0.50000 to 0.97838 (y 0.000000 to 0.509000 m). Step 1a: flap_port eta 0.02232 to 0.50036 (y -0.509125 to -0.000125 m); flap_stbd eta 0.50036 to 0.97840 (y -0.000125 to 0.508875 m). A flap end is a hard point of the lattice.

Against 0:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 8.61 | 0.00535 | 7.27 | 0.00438 | -0.441, -3.4, 7.9 | 3.36, -6.3, -1.4 |
| moved | 18.5 | 0.0106 | 11.9 | 0.00665 | 0.128, -17, 7.22 | 9, -6.89, -3.65 |
| tables | 8.62 | 0.00534 | 7.35 | 0.00441 | -0.61, -3.4, 7.89 | 3.36, -6.37, -1.46 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 12.7 | 0.00788 | 5.98 | 0.00359 | -1.31, -0.883, 12.6 | 4.3, -3.06, -2.81 |
| moved | 17.5 | 0.0101 | 11.7 | 0.00653 | -0.416, -14, 10.4 | 9.38, -4.36, -5.51 |
| tables | 12.7 | 0.00787 | 6.05 | 0.00362 | -1.46, -0.891, 12.6 | 4.3, -3.12, -2.88 |

Each part against 0, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 0 for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 26.7 | 5.15 / 4.23 | 7.32 / 5.93 | 5.15 / 4.23 |
| elevator_stbd | 25.8 | 2.75 / 2.23 | 1.84 / 1.51 | 2.75 / 2.23 |
| front_foil | 1.51e+03 | 2.53 / 1.68 | 3.98 / 3.11 | 2.57 / 1.7 |
| front_strut_port | 86.8 | 29 / 7.09 | 40.5 / 9.76 | 29 / 7.09 |
| front_strut_stbd | 134 | 23.2 / 5.57 | 17 / 4.12 | 23.2 / 5.57 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_port | 16.4 | 4.88 / 4.26 | 6.83 / 5.78 | 4.89 / 4.26 |
| rudder_stbd | 101 | 2.62 / 2.15 | 1.66 / 1.39 | 2.62 / 2.16 |

The front struts. In 1a the side force moves between the two front struts (the parts table above). A diagnostic of this script: the same cases with more strips on the front foil (`hs.Solve.with_part("front_foil", least_strips=n)`; the rule gives 16). Side force Fy of each strut and the total Fz (N), straight ahead at 6 m/s and at `NU`, no tables:

| Step | least_strips | Foil strips | Straight: port Fy, stbd Fy, total Fz | NU: port Fy, stbd Fy, total Fz |
|---|---|---|---|---|
| 0 | rule | 18 | -3.65, 3.65, -1136.13 | -81.22, -125.02, -1577.17 |
| 0 | 24 | 26 | -5.78, 5.78, -1140.35 | -86.60, -126.72, -1580.91 |
| 0 | 32 | 34 | -6.35, 6.35, -1143.23 | -87.85, -126.80, -1583.30 |
| 0 | 48 | 50 | -6.67, 6.67, -1146.74 | -88.65, -127.03, -1586.48 |
| 0 | 64 | 68 | -6.92, 6.92, -1150.66 | -89.10, -126.95, -1590.64 |
| 1a | rule | 20 | -22.34, 22.53, -1129.80 | -108.42, -103.37, -1569.27 |
| 1a | 24 | 28 | -5.90, 6.43, -1143.51 | -87.66, -126.14, -1584.70 |
| 1a | 32 | 36 | -5.96, 6.51, -1145.29 | -88.20, -126.84, -1586.17 |
| 1a | 48 | 52 | -6.26, 6.82, -1148.57 | -88.87, -126.92, -1588.87 |
| 1a | 64 | 67 | -6.48, 7.05, -1151.84 | -89.26, -126.80, -1592.73 |

Two more crafts of this diagnostic, straight ahead, the counts of the rule: step 0 with the spline front foil of 1a, and 1a with the typed front struts of step 0 (port Fy, stbd Fy, total Fz, N):

- 0, spline front foil: -22.57, 22.49, -1129.67
- 1a, typed front struts: -22.57, 22.49, -1129.69

### Step 1b: the front file as one half and its mirror

The front file as its starboard half and the mirror of it about the plane where the halves meet (file y -0.372; craft y 0.125 mm to port of the centre plane): a copy of the file with the starboard elements only, each marked `DuplicatedAndReflected` with the name of its port twin (the rule of the reader and of the aft file), written by this script to the store folder. Against 1a, this is the effect of the asymmetry of the file.

Against 1a:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 2.13 | 0.00133 | 0.911 | 0.000551 | -0.0581, 0.265, 2.11 | -0.892, 0.114, 0.145 |
| moved | 2.86 | 0.00165 | 1.1 | 0.000615 | -0.0895, 0.199, 2.86 | -1.09, 0.108, 0.0692 |
| tables | 2.13 | 0.00132 | 0.917 | 0.000553 | -0.0162, 0.267, 2.11 | -0.894, 0.129, 0.16 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 14.8 | 0.00918 | 5.23 | 0.00314 | -1.37, -0.618, 14.7 | 3.41, -2.94, -2.67 |
| moved | 19.2 | 0.011 | 10.8 | 0.00601 | -0.505, -13.8, 13.3 | 8.28, -4.25, -5.44 |
| tables | 14.8 | 0.00915 | 5.29 | 0.00317 | -1.47, -0.623, 14.7 | 3.41, -2.99, -2.72 |

Each part against 1a, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 1a for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 31.9 | 0.283 / 0.234 | 0.327 / 0.267 | 0.283 / 0.234 |
| elevator_stbd | 28.5 | 0.0105 / 0.00879 | 0.0164 / 0.0139 | 0.0105 / 0.00879 |
| front_foil | 1.51e+03 | 1.04 / 0.492 | 1.36 / 0.614 | 1.04 / 0.492 |
| front_strut_port | 116 | 0.904 / 0.343 | 1.18 / 0.38 | 0.905 / 0.343 |
| front_strut_stbd | 110 | 0.00825 / 0.00103 | 0.02 / 0.00285 | 0.00825 / 0.00103 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_port | 11.5 | 0.209 / 0.169 | 0.143 / 0.111 | 0.209 / 0.169 |
| rudder_stbd | 104 | 0.00342 / 0.00263 | 0.00993 / 0.00775 | 0.00342 / 0.00264 |

### Step 2: the pivot at the origin of the aft file

The joints at the origin of the aft file (CAD x 0.084641 m, 21.45 mm aft of the rudder root). At zero angles the pivot has no effect; in the moved case and in the trims it has. The joint loads (one step of `advance` from the Warp trim with no tables, the moment about each joint axis, N m; the yaw loads in the sign of the typed craft):

| Step | yaw_port flow / buoyancy / total | rake_port flow / buoyancy / total | yaw_stbd flow / buoyancy / total | rake_stbd flow / buoyancy / total |
|---|---|---|---|---|
| today | -0.4016 / 0.0000 / -0.4016 | -0.4254 / -0.1323 / -0.5576 | 0.4016 / 0.0000 / 0.4016 | -0.4254 / -0.1323 / -0.5576 |
| 0 | -0.4016 / 0.0000 / -0.4016 | -0.4254 / -0.1323 / -0.5576 | 0.4016 / 0.0000 / 0.4016 | -0.4254 / -0.1323 / -0.5576 |
| 1a | -0.4047 / 0.0000 / -0.4047 | -0.4211 / -0.1305 / -0.5516 | 0.4065 / 0.0000 / 0.4065 | -0.4224 / -0.1305 / -0.5529 |
| 2 | 0.1086 / 0.0000 / 0.1086 | -0.4317 / -0.0639 / -0.4957 | -0.1087 / 0.0000 / -0.1087 | -0.4301 / -0.0639 / -0.4940 |
| 3 | 0.1097 / 0.0000 / 0.1097 | -0.4306 / -0.0639 / -0.4945 | -0.1097 / 0.0000 / -0.1097 | -0.4290 / -0.0639 / -0.4929 |
| 4 | 0.1802 / 0.0000 / 0.1802 | -0.3200 / -0.0622 / -0.3823 | -0.1808 / 0.0000 / -0.1808 | -0.3183 / -0.0622 / -0.3805 |

Against 1a:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 0 | 0 | 0 | 0 | 0, 0, 0 | 0, 0, 0 |
| moved | 0.368 | 0.000213 | 0.241 | 0.000135 | -0.0423, 0.366, 0.00524 | -0.00167, 0.00223, -0.241 |
| tables | 0 | 0 | 0 | 0 | 0, 0, 0 | 0, 0, 0 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 12.7 | 0.00788 | 5.98 | 0.00359 | -1.31, -0.883, 12.6 | 4.3, -3.06, -2.81 |
| moved | 17.2 | 0.00989 | 11.8 | 0.00659 | -0.458, -13.7, 10.4 | 9.37, -4.36, -5.75 |
| tables | 12.7 | 0.00787 | 6.05 | 0.00362 | -1.46, -0.891, 12.6 | 4.3, -3.12, -2.88 |

Each part against 1a, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 1a for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 31.9 | 0 / 0 | 0.03 / 0.041 | 0 / 0 |
| elevator_stbd | 28.5 | 0 / 0 | 0.0635 / 0.0755 | 0 / 0 |
| front_foil | 1.51e+03 | 0 / 0 | 0.000326 / 0.000485 | 0 / 0 |
| front_strut_port | 116 | 0 / 0 | 0.0011 / 0.000165 | 0 / 0 |
| front_strut_stbd | 110 | 0 / 0 | 0.0012 / 0.00018 | 0 / 0 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_port | 11.5 | 0 / 0 | 0.136 / 0.119 | 0 / 0 |
| rudder_stbd | 104 | 0 / 0 | 0.267 / 0.198 | 0 / 0 |

### Step 3: the hinge of the file

The flaps with the hinge of the file (0.5948 in place of 0.618) and the table of that hinge on today's Reynolds range.

Against 2:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 1.25 | 0.00078 | 0.393 | 0.000238 | -0.0165, -0.269, -1.22 | 0.111, 0.373, -0.0521 |
| moved | 4.92 | 0.00284 | 3.33 | 0.00186 | -0.472, -1.06, -4.78 | 3.11, 0.848, -0.822 |
| tables | 1.25 | 0.000778 | 0.391 | 0.000236 | -0.0218, -0.269, -1.22 | 0.111, 0.371, -0.0522 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 11.6 | 0.00715 | 5.9 | 0.00354 | -1.33, -1.15, 11.4 | 4.41, -2.69, -2.86 |
| moved | 15.8 | 0.00908 | 14.5 | 0.00811 | -0.93, -14.7, 5.67 | 12.5, -3.51, -6.57 |
| tables | 11.6 | 0.00714 | 5.97 | 0.00357 | -1.48, -1.16, 11.4 | 4.42, -2.75, -2.93 |

Each part against 2, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 2 for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 31.9 | 0.0658 / 0.0541 | 1.03 / 0.853 | 0.0658 / 0.0541 |
| elevator_stbd | 28.5 | 0.0348 / 0.0286 | 0.449 / 0.378 | 0.0348 / 0.0286 |
| front_foil | 1.51e+03 | 1.36 / 0.293 | 5.56 / 3.44 | 1.36 / 0.293 |
| front_strut_port | 116 | 0.249 / 0.0848 | 1.28 / 0.327 | 0.248 / 0.0848 |
| front_strut_stbd | 110 | 0.0722 / 0.0232 | 0.634 / 0.142 | 0.0724 / 0.0232 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_port | 11.5 | 0.0895 / 0.0755 | 0.514 / 0.419 | 0.0895 / 0.0755 |
| rudder_stbd | 104 | 0.0479 / 0.0381 | 0.255 / 0.203 | 0.0479 / 0.0382 |

### Step 4: the mass and the centre of gravity of the file

The body of the file: 55.54 kg, the centre of gravity at the CAD point (0.794, 0, 0.185) m, the inertia from the radii of the file with that mass.

Against 3:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 0 | 0 | 0 | 0 | 0, 0, 0 | 0, 0, 0 |
| moved | 0 | 0 | 0 | 0 | 0, 0, 0 | 0, 0, 0 |
| tables | 0 | 0 | 0 | 0 | 0, 0, 0 | 0, 0, 0 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 11.6 | 0.00715 | 5.9 | 0.00354 | -1.33, -1.15, 11.4 | 4.41, -2.69, -2.86 |
| moved | 15.8 | 0.00908 | 14.5 | 0.00811 | -0.93, -14.7, 5.67 | 12.5, -3.51, -6.57 |
| tables | 11.6 | 0.00714 | 5.97 | 0.00357 | -1.48, -1.16, 11.4 | 4.42, -2.75, -2.93 |

Each part against 3, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 3 for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| elevator_port | 31.8 | 0 / 0 | 0 / 0 | 0 / 0 |
| elevator_stbd | 28.5 | 0 / 0 | 0 / 0 | 0 / 0 |
| front_foil | 1.51e+03 | 0 / 0 | 0 / 0 | 0 / 0 |
| front_strut_port | 116 | 0 / 0 | 0 / 0 | 0 / 0 |
| front_strut_stbd | 111 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_port | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_port | 11.4 | 0 / 0 | 0 / 0 | 0 / 0 |
| rudder_stbd | 104 | 0 / 0 | 0 / 0 | 0 / 0 |

### Step 4k: the kept tables of the craft file

The route of the craft file: `tables="kept"`, the four kept tables on the Reynolds range rounded outward on the grid of factor 2 ** 0.25. Against 4 this is the effect of the Reynolds axis alone.

Against 4:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| tables | 0.0145 | 8.98e-06 | 0.00479 | 2.89e-06 | -0.0144, -0.000714, -0.000472 | 0.000236, -0.00478, -7.87e-05 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| tables | 11.6 | 0.00714 | 5.97 | 0.00357 | -1.49, -1.16, 11.4 | 4.42, -2.76, -2.93 |

Each part against 4, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 4 for its size:

| Part | F of the part (N) | tables |
|---|---|---|
| elevator_port | 31.8 | 0.00134 / 0.000754 |
| elevator_stbd | 28.5 | 0.00125 / 0.00075 |
| front_foil | 1.51e+03 | 0.00792 / 0.00335 |
| front_strut_port | 116 | 0.00371 / 0.0015 |
| front_strut_stbd | 111 | 0.00409 / 0.00164 |
| pod_port | 0 | 0 / 0 |
| pod_stbd | 0 | 0 / 0 |
| rudder_port | 11.4 | 0.000693 / 0.000387 |
| rudder_stbd | 104 | 0.00064 / 0.000383 |

### The trims of the MiniPOC

Angles in degrees, the shaft in rev/s, the heave in m/s (the body velocity of the trim). The last three columns: the side force (N) and the roll and yaw moments (N m) that the straight trim leaves, about the point of this record (rows that it does not solve; each step from 1a has the health line "the craft or its commands are not symmetric; this motion cannot trim it" for the rows above their tolerance).

| Step | Trim | flight/pitch | command/rake_port | command/shaft_port | flight/heave | force_y left | moment_x left | moment_z left |
|---|---|---|---|---|---|---|---|---|
| today | no tables | -2.7278 | 1.7458 | 40.479 | -0.28554 | 0.000325 | -0.000114 | 0.000101 |
| today | tables, tripped | -2.7504 | 1.9626 | 56.063 | -0.28791 | 0.00036 | -9.91e-05 | 0.000107 |
| 0 | no tables | -2.7278 | 1.7458 | 40.479 | -0.28554 | 0.000337 | -0.000103 | 9.61e-05 |
| 0 | tables, tripped | -2.7504 | 1.9626 | 56.063 | -0.28791 | 0.000355 | -8.11e-05 | 0.000113 |
| 1a | no tables | -2.6957 | 1.8672 | 40.551 | -0.28219 | 0.521 | 0.23 | 0.0643 |
| 1a | tables, tripped | -2.7187 | 2.0832 | 56.129 | -0.2846 | 0.525 | 0.226 | 0.0432 |
| 1b | no tables | -2.6899 | 1.8637 | 40.558 | -0.28158 | -0.0166 | 0.0786 | 0.00856 |
| 1b | tables, tripped | -2.7129 | 2.0795 | 56.128 | -0.28399 | -0.0163 | 0.0778 | 0.00196 |
| 2 | no tables | -2.6957 | 1.8622 | 40.552 | -0.28219 | 0.521 | 0.231 | 0.0647 |
| 2 | tables, tripped | -2.7188 | 2.0784 | 56.13 | -0.28461 | 0.524 | 0.227 | 0.0437 |
| 3 | no tables | -2.7041 | 1.8756 | 40.554 | -0.28306 | 0.538 | 0.225 | 0.0652 |
| 3 | tables, tripped | -2.7271 | 2.0918 | 56.132 | -0.28548 | 0.542 | 0.222 | 0.0442 |
| 4 | no tables | -3.6630 | 2.9894 | 39.87 | -0.38333 | 0.67 | 0.14 | 0.0826 |
| 4 | tables, tripped | -3.6817 | 3.2197 | 55.719 | -0.38528 | 0.673 | 0.137 | 0.062 |
| 4k | tables, tripped | -3.6817 | 3.2198 | 55.72 | -0.38528 | 0.673 | 0.137 | 0.062 |

The asymmetry (ruling W2): the side force and the roll and yaw moments straight ahead at 6 m/s (no sway, no rate, no angle, no tables; N and N m, about the point of this record):

| Step | Fy | Mx | Mz | Fz |
|---|---|---|---|---|
| today | 0.0003 | -0.0001 | 0.0001 | -1136.13 |
| 0 | 0.0003 | -0.0001 | 0.0001 | -1136.13 |
| 1a | 0.0772 | 0.4369 | 0.0892 | -1129.80 |
| 1b | -0.0345 | 0.1210 | 0.0244 | -1128.76 |
| 2 | 0.0772 | 0.4369 | 0.0892 | -1129.80 |
| 3 | 0.0824 | 0.4347 | 0.0901 | -1131.03 |
| 4 | 0.0824 | 0.4347 | 0.0901 | -1131.03 |

## The kitefoil

Step 1 is the craft file `vessels/kitefoil/kitefoil.py` as `hs.load` gives it: the front wing, the stabiliser and the mast cut from the STEP file (solid kind, the cuts chosen by the tolerance rule, 0.01 of the mean chord). It also differs from the typed kitefoil by: the flap `elevator` given by `span_m` in place of `eta`; the nose of the fuselage rounded to 0.1 micrometre; the body made from the same numbers. Its tables: 53 tables made by the maker for the airfoils of the solid craft, on the range of the maker of today (0.8 x 3 m/s x c / nu to 1.25 x 10 m/s x c / nu, the speeds of today's kitefoil tables, c the chords of the strips that read the airfoil; not on the grid), so that the difference is the shape and its airfoils. Step 1k: the 53 kept tables of the craft file (speed range 3 to 5 m/s, rounded on the grid).

### Step 0: the typed kitefoil at the CAD origin

| Case | NU as the baseline (rates 0.02, 0.03, 0.04 rad/s): dF / F, dM / (F L) | rates 0: dF / F, dM / (F L) | NU, the wake of the old origin: dF / F, dM / (F L) |
|---|---|---|---|
| plain | 5.41e-05, 3.01e-05 | 1.61e-15, 2.28e-15 | 1.23e-15, 1.17e-15 |
| moved | 5.14e-05, 2.86e-05 | 9.74e-16, 1.15e-15 | 9.88e-16, 1.13e-15 |
| tables | 5.38e-05, 3e-05 | 1.61e-15, 2.27e-15 | 1.16e-15, 1.11e-15 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 0.0373 | 5.41e-05 | 0.0178 | 3.01e-05 | 0.00166, 0.00184, 0.0372 | 0.00523, 0.017, -0.000405 |
| moved | 0.0379 | 5.14e-05 | 0.0181 | 2.86e-05 | 0.000953, 0.00154, 0.0378 | 0.00528, 0.0173, -0.000174 |
| tables | 0.0373 | 5.38e-05 | 0.0178 | 3e-05 | 0.00161, 0.00183, 0.0372 | 0.00523, 0.017, -0.0004 |

Each part against today, |dF| (N) / |dM| (N m); |F| of the part in the plain case of today for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| front_wing | 530 | 0.0019 / 0.000286 | 0.00196 / 0.000289 | 0.0019 / 0.000286 |
| fuselage | 0 | 0 / 0 | 0 / 0 | 0 / 1.74e-17 |
| mast | 508 | 0.00182 / 0.00416 | 0.00193 / 0.00421 | 0.00182 / 0.00416 |
| stabiliser | 70.9 | 0.0349 / 0.0169 | 0.0354 / 0.0172 | 0.0349 / 0.0169 |

### Step 1: the solid craft file

Against 0:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 0.616 | 0.000893 | 0.181 | 0.000306 | -0.234, 0.471, 0.32 | 0.0429, 0.135, -0.112 |
| moved | 0.56 | 0.00076 | 0.142 | 0.000224 | -0.237, 0.471, 0.188 | 0.0421, 0.075, -0.113 |
| tables | 0.613 | 0.000886 | 0.184 | 0.00031 | -0.225, 0.472, 0.321 | 0.0427, 0.14, -0.112 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| plain | 0.637 | 0.000923 | 0.195 | 0.00033 | -0.232, 0.473, 0.358 | 0.0481, 0.152, -0.113 |
| moved | 0.574 | 0.000779 | 0.153 | 0.000243 | -0.236, 0.472, 0.226 | 0.0474, 0.0923, -0.113 |
| tables | 0.634 | 0.000916 | 0.199 | 0.000334 | -0.224, 0.473, 0.358 | 0.0479, 0.157, -0.112 |

Each part against 0, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 0 for its size:

| Part | F of the part (N) | plain | moved | tables |
|---|---|---|---|---|
| front_wing | 530 | 0.374 / 0.153 | 0.373 / 0.153 | 0.371 / 0.156 |
| fuselage | 0 | 0 / 0 | 0 / 0 | 3.42e-06 / 1.04e-07 |
| mast | 508 | 0.355 / 0.155 | 0.354 / 0.155 | 0.355 / 0.155 |
| stabiliser | 70.9 | 0.0703 / 0.0383 | 0.133 / 0.0724 | 0.0715 / 0.0385 |

### Step 1k: the kept tables

Against 1:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| tables | 0.0184 | 2.66e-05 | 0.00499 | 8.42e-06 | -0.0183, -0.000922, -0.000622 | -0.00026, 0.00498, 5.81e-05 |

Against today:

| Case | dF (N) | dF / F | dM (N m) | dM / (F L) | dF (N), the three axes | dM (N m), the three axes |
|---|---|---|---|---|---|---|
| tables | 0.64 | 0.000924 | 0.202 | 0.000341 | -0.242, 0.473, 0.357 | 0.0476, 0.162, -0.112 |

Each part against 1, |dF| (N) / |dM| (N m); |F| of the part in the plain case of 1 for its size:

| Part | F of the part (N) | tables |
|---|---|---|
| front_wing | 530 | 0.00572 / 0.000117 |
| fuselage | 0 | 0 / 0 |
| mast | 507 | 0.0105 / 0.00519 |
| stabiliser | 71 | 0.00214 / 9.86e-05 |

### The trims of the kitefoil

The kitefoil has no propeller: the trim does not solve the force along x (the row left in the column force_x is the drag that a kite pull holds). The side force and the roll moment left come with the health line "not symmetric".

| Step | Trim | flight/pitch | command/elevator | flight/heave | force_x left | force_y left | moment_x left | moment_z left |
|---|---|---|---|---|---|---|---|---|
| today | no tables | -3.9600 | 14.4101 | -0.27624 | -1.24 | -0.22 | -0.104 | -0.00997 |
| today | tables, tripped | -4.2186 | 16.9822 | -0.29425 | -24 | -0.221 | -0.104 | -0.0099 |
| 0 | no tables | -3.9600 | 14.4100 | -0.27624 | -1.24 | -0.22 | -0.104 | -0.00997 |
| 0 | tables, tripped | -4.2186 | 16.9822 | -0.29425 | -24 | -0.221 | -0.104 | -0.0099 |
| 1 | no tables | -3.9671 | 14.2985 | -0.27673 | -1.21 | -0.0592 | -0.0398 | -0.0386 |
| 1 | tables, tripped | -4.2261 | 16.8620 | -0.29477 | -24 | -0.0592 | -0.0399 | -0.0386 |
| 1k | tables, tripped | -4.2262 | 16.8624 | -0.29478 | -24 | -0.0592 | -0.0399 | -0.0386 |

### The geometry of the solid kind

For each solid part: the cuts that the rule chose; the gate (the distance of the blend to the solid over the mean chord, `source_distance`); the leading-edge and the trailing-edge point of the blend against an exact cut of the solid at 400 equal steps of `eta` (ruling X24), over the mean chord, with the `eta` of the largest.

| Part | Cuts | Mean chord (m) | Gate | Leading edge (eta) | Trailing edge (eta) |
|---|---|---|---|---|---|
| front_wing | 37 | 0.086773 | 0.0040 (pass) | 0.0060 (0.0025) | 0.0037 (0.7068) |
| stabiliser | 25 | 0.056559 | 0.0053 (pass) | 0.0071 (0.9474) | 0.0042 (0.0551) |
| mast | 11 | 0.144155 | 0.0031 (pass) | 0.0000 (0.9875) | 0.0032 (0.9875) |

The build of the solid parts (one mesh, a new process each): first build, empty store, 68.8 s (kernel: {'open': 1, 'read': 1, 'cut': 217, 'blend': 3}); kept build from that store 0.25 s (kernel: {'open': 0, 'read': 0, 'cut': 0, 'blend': 0}).

## What is measured and what is not known

- Each number of this record is measured, one run, on the machine above. No number is estimated. No band and no verdict: the last step gives the new values.
- Step 0 with the rates of `NU`: the difference is the straight wake of a captive solve, which runs along the velocity of the body origin. Measured: with the rates at 0, or with the wake of the old origin, it falls to round-off. So each number against today with these cases holds it. The trims have no rate. Ruling W3 expected round-off for step 0; with rates the model does not give it.
- The Warp trims are fp32: step 0 of the MiniPOC moves an angle of a trim by up to 1.22e-07 rad (the pitch and the commands of the joints and flaps), a body velocity of the trim (surge, heave) by up to 7.31e-07 m/s and a shaft speed by up to 1.72e-06 rev/s against today. That is the floor of a trim difference.
- The joint loads are those of one step of `advance` from each Warp trim (fp32). A captive result has no joint load.
- Step 1a, the front struts: at the strip count of the rule the side force of each front strut straight ahead is -3.65 / 3.65 N (step 0) and -22.34 / 22.53 N (1a); with 64 strips at least on the front foil it is -6.92 / 6.92 N and -6.48 / 7.05 N. The spline front foil has two more hard points (the element breaks), so its lattice near the strut feet is not that of the typed foil. Measured: the strut loads of 1a follow the front foil, not the struts (the two crafts of the diagnostic of step 1a). So a part of the difference of 1a at the counts of the rule is the lattice near the junctions; how much of each total: cause not shown.
- The straight trims of the craft file leave the rows that they do not solve: step 1a Fy 0.521 N, Mx 0.23 N m, Mz 0.0643 N m (the whole front file, ruling W2); 1b -0.0166 N, 0.0786 N m, 0.00856 N m; step 4 0.67 N, 0.14 N m, 0.0826 N m. Each such trim has the health line "not symmetric". A trim that solves the side rows is not in this record.
- The cause of each difference of steps 1 to 4 is the change of that step: the steps change one thing each. Which part of the shape (the splines, the incidence about the quarter chord, the lattice that the new shape gives, the flap ends from `span_m`, the wake length from the span) gives which part of a difference of step 1: cause not shown.
- The kitefoil step 1 holds the solid shape, its airfoils (the strip airfoils of the cuts), the flap by `span_m` and the rounded nose of the fuselage together: which of these gives which part: cause not shown.
- The confidence of NeuralFoil is below 0.5 in some cells of the tables of today and of the new tables (the health lines of each result, in `stage3.json`): the section drag there is not reliable. Not examined here.
- The kitefoil solid kind: the largest gate value is 0.0053 and the largest edge difference at 400 places is 0.0071 of the mean chord (the tolerance is 0.01). A miss between two of the 400 places is not known. The gate measures from the blend to the solid only (a stated limit of the solid kind).
- Not measured: the linear model of the trims (design section 11 does not ask for it); the MiniPOC at another speed; the kitefoil with joints (it has none).
