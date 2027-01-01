# The lift corrections: the record of checks C4 to C11

This page is made by `scripts/validate_lift.py` from `docs/validation/lift.json`. Do not edit it by hand: `pixi run python scripts/validate_lift.py --page`. The design is `docs/superpowers/specs/2026-12-08-lift-corrections-design.md` (section 6.4 for the checks, section 7 decision D5 for the bands). C1 to C3 are tests of the plan.

Each value on this page is measured by a run, except the values that a section names as read from a figure or as estimated. Each section gives the command and the run that made it (each part can run alone: `--parts`).

Bands (decision D5): C6 `RUN_BAND` 1e-4; C8 4 ms; the residual of part B 0.005 in `cl` (a health line). C4, C5, C9, C10 and C11 are records with no band. The test `tests/validation/test_lift_record.py` reads the record file and checks the bands.

## C4. Part A against part B (captive, attached range)

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c4`. Reference engine, section tables in the `tripped` setting, `lift_passes` 2. Speeds: boat 6 m/s, kitefoil 5 m/s, minipoc 6 m/s. The motion is a surge `U cos(alpha)` and a heave `U sin(alpha)`; each flap of the craft is at the flap angle of the case. The values are the body `Fz` (N, +z down, so a lift is negative) of the whole craft (lattice, section drag and pods), and of the lattice of each lifting part (with A minus B in N: a part with a small `Fz` has a large per cent). The error of A is `100 (A - B) / |B|` with A the `factors` value and B the `coupled` value. No band (decision D5). A case is in the attached range when no lift mode of A or B gives a stall line and B gives no coupling line; the other cases are listed apart.

**boat**

| Case | lattice Fz | factors Fz | coupled Fz | error of A | error of A, each part | residual of B |
|---|---|---|---|---|---|---|
| incidence -2 deg, flap 0 deg | -188.52 | -147.79 | -147.11 | -0.46 % | elevator -0.02 % (-0.02 N), front_foil -0.24 % (-0.66 N), front_strut -81.29 % (-0.00 N), rudder +62.71 % (+0.00 N) | 3.5e-09 |
| incidence 0 deg, flap 0 deg | -520.42 | -464.30 | -466.32 | +0.43 % | elevator -0.58 % (-0.39 N), front_foil +0.45 % (+2.41 N), front_strut -2.60 % (-0.00 N), rudder -90.56 % (-0.00 N) | 5.6e-10 |
| incidence 2 deg, flap 0 deg | -857.20 | -785.16 | -788.45 | +0.42 % | elevator -5.85 % (-0.47 N), front_foil +0.47 % (+3.75 N), front_strut +0.98 % (+0.00 N), rudder -30.33 % (-0.00 N) | 1e-09 |
| incidence 2 deg, flap 3 deg | -1057.00 | -968.98 | -967.87 | -0.12 % | elevator +0.74 % (+0.24 N), front_foil -0.14 % (-1.36 N), front_strut +21.35 % (+0.00 N), rudder -47.60 % (-0.00 N) | 1.3e-09 |
| incidence 4 deg, flap 0 deg | -1198.34 | -1110.11 | -1111.88 | +0.16 % | elevator -0.17 % (-0.10 N), front_foil +0.18 % (+1.86 N), front_strut -0.34 % (-0.00 N), rudder -84.73 % (-0.00 N) | 2.4e-09 |

**kitefoil**

| Case | lattice Fz | factors Fz | coupled Fz | error of A | error of A, each part | residual of B |
|---|---|---|---|---|---|---|
| incidence -2 deg, flap 0 deg | -37.53 | -27.88 | -28.11 | +0.80 % | front_wing +0.50 % (+0.60 N), mast -0.11 % (-0.00 N), stabiliser -0.41 % (-0.38 N) | 1.9e-11 |
| incidence 0 deg, flap 0 deg | -179.59 | -168.03 | -168.26 | +0.13 % | front_wing +0.21 % (+0.50 N), mast -0.07 % (-0.00 N), stabiliser -0.40 % (-0.28 N) | 2.1e-11 |
| incidence 2 deg, flap 0 deg | -323.21 | -309.70 | -309.63 | -0.02 % | front_wing +0.01 % (+0.03 N), mast +0.01 % (+0.00 N), stabiliser -0.22 % (-0.10 N) | 2.1e-11 |
| incidence 2 deg, flap 3 deg | -347.67 | -335.69 | -335.83 | +0.04 % | front_wing +0.01 % (+0.04 N), mast +0.01 % (+0.00 N), stabiliser +0.55 % (+0.11 N) | 1.6e-10 |
| incidence 4 deg, flap 0 deg | -467.67 | -452.23 | -451.39 | -0.19 % | front_wing -0.21 % (-1.00 N), mast +0.10 % (+0.00 N), stabiliser +0.86 % (+0.16 N) | 9.4e-10 |

**minipoc**

| Case | lattice Fz | factors Fz | coupled Fz | error of A | error of A, each part | residual of B |
|---|---|---|---|---|---|---|
| incidence -2 deg, flap 0 deg | -734.21 | -615.05 | -621.27 | +1.00 % | elevator_port -1.61 % (-0.46 N), elevator_stbd -1.61 % (-0.46 N), front_foil +1.06 % (+7.42 N), front_strut_port -1.65 % (-0.14 N), front_strut_stbd -1.65 % (-0.14 N), rudder_port -4.72 % (-0.00 N), rudder_stbd -4.72 % (-0.00 N) | 2e-09 |
| incidence 0 deg, flap 0 deg | -1136.13 | -1040.04 | -1045.70 | +0.54 % | elevator_port -3.12 % (-0.35 N), elevator_stbd -3.12 % (-0.35 N), front_foil +0.60 % (+6.44 N), front_strut_port -4.21 % (-0.03 N), front_strut_stbd -4.21 % (-0.03 N), rudder_port -4.70 % (-0.00 N), rudder_stbd -4.70 % (-0.00 N) | 1.3e-08 |
| incidence 2 deg, flap 0 deg | -1556.32 | -1480.50 | -1477.78 | -0.18 % | elevator_port +0.73 % (+0.11 N), elevator_stbd +0.73 % (+0.11 N), front_foil -0.21 % (-2.97 N), front_strut_port +0.35 % (+0.02 N), front_strut_stbd +0.35 % (+0.02 N), rudder_port +2.61 % (+0.00 N), rudder_stbd +2.61 % (+0.00 N) | 2.3e-08 |
| incidence 2 deg, flap 3 deg | -1882.37 | -1833.83 | -1779.49 | -3.05 % | elevator_port +519.96 % (+1.39 N), elevator_stbd +519.86 % (+1.39 N), front_foil -3.22 % (-56.80 N), front_strut_port -2.63 % (-0.16 N), front_strut_stbd -2.63 % (-0.16 N), rudder_port +12.73 % (+0.00 N), rudder_stbd +12.73 % (+0.00 N) | 1.7e-06 |
| incidence 4 deg, flap 0 deg | -2010.39 | -1953.63 | -1930.95 | -1.17 % | elevator_port +1.42 % (+0.83 N), elevator_stbd +1.42 % (+0.83 N), front_foil -1.36 % (-24.28 N), front_strut_port -0.19 % (-0.03 N), front_strut_stbd -0.19 % (-0.03 N), rudder_port +5.04 % (+0.00 N), rudder_stbd +5.04 % (+0.00 N) | 4e-07 |

Over all the cases in the attached range, the error of A is -3.05 % to +1.00 % of the total `Fz`.

The limit of C4: it uses the section tables in the `tripped` setting only, at low incidence. With the `free` setting, C9 shows a difference of A against B in `cl` of +9.7 % at incidence -1.25 deg, 3.5 m/s (the largest in percent, rows with `|cl|` of B at or above 0.05), and of +0.0986 at 10 deg, 3.5 m/s (the largest in `cl`); the coupled `free` rows have 0 health line(s) of B.

## C5. Lift slopes of the tables against the 2-D RANS

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c5`. No CFD case runs: the RANS slopes are those of `docs/validation/rans_section.md` section 3 (file `tests/validation/data/rans_section/record.json`, key `slopes`, the cases of `owner_checks`). The table slopes come from `fit_viscous_line` (the fit of part A) on the `tripped` setting (the RANS is fully turbulent), at the Reynolds number of the case, read linearly in `log10 Re` between the Reynolds nodes and at the end node outside the axis (as `read_factors`). Slopes per degree. The flap slope of a table is `a_v tau_v`. `store` is the table that the RANS record names (the store of the hinge tables, the same file as the kept table of the MiniPOC craft file); `typed` is the frozen typed table of the MiniPOC of C4 and C7 (the same section, another make). Tool of the tables: `neuralfoil 0.3.3 xlarge`; `scripts/make_tables.py, neuralfoil 0.3.3 xlarge, aerosandbox 4.2.10`.

The POC rows are the section of the front-foil craft `tests/data/crafts/poc_front_b/poc_front_b.py` (file B; it was `vessels/poc/poc.py` until 2026-12-21, when that file became the full POC on file C).

The two methods differ: the RANS slope is a central difference over +-2 deg about 0; the table slope is a least-squares line over incidence -4 to +4 deg and flap -5 to +5 deg. No band (decision D5): this is a record of the input that A and B use.

| RANS case (section, hinge, Re) | Table | Lift slope: table / RANS = ratio | Flap slope: table / RANS = ratio | Reynolds axis of the table | Fit notes |
|---|---|---|---|---|---|
| POC_fwd_cfdv7_260507 0.6486 1e+06 | store: `b138a94c547b9ebe.npz` | 0.1079 / 0.1078 = 1.001 | 0.0732 / 0.0729 = 1.005 | 1.05e+06 to 1.68e+07 (read at the end node) | 0 |
| POC_fwd_cfdv7_260507 0.6486 3e+06 | store: `b138a94c547b9ebe.npz` | 0.1110 / 0.1109 = 1.001 | 0.0783 / 0.0767 = 1.021 | 1.05e+06 to 1.68e+07 | 0 |
| YAN_Minipoc_v6 0.5948 6e+05 | store: `673e1f77d5078e4a.npz` | 0.1170 / 0.1134 = 1.032 | 0.0870 / 0.0833 = 1.045 | 3.12e+05 to 1.05e+06 | 0 |
| YAN_Minipoc_v6 0.5948 6e+05 | typed: `8a77d3465f72688d.npz` | 0.1170 / 0.1134 = 1.031 | 0.0844 / 0.0833 = 1.014 | 3.21e+05 to 8.91e+05 | 0 |

## C6. The two engines (twins)

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command: `pixi run pytest -q -s tests/solver/device/test_lift_a.py tests/solver/device/test_lift_b.py -k twin` (run by `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c6`). Exit code 0; 10 passed, 14 deselected in 8.53s. The values are those that the tests print: the largest force and moment difference over the largest part force and moment of the reference (`RUN_BAND`), and the largest difference of `D` (rad, part B). Captive: each flap at 3 deg, incidence 2 deg (the boat also rake 1 deg); march: the boat, 20 steps with the flaps in motion.

| Case | Force | Moment | D (rad) |
|---|---|---|---|
| boat captive A | 4.3e-08 | 4.9e-07 |  |
| boat captive B | 3e-07 | 7.8e-07 | 3.5e-08 |
| boat march A | 5.6e-07 | 1.1e-06 |  |
| boat march B | 6.2e-07 | 9.8e-07 | 5.1e-08 |
| kitefoil captive A | 4e-08 | 7.8e-07 |  |
| kitefoil captive B | 1e-07 | 1.6e-06 | 3.1e-08 |
| minipoc captive A | 4e-07 | 5.8e-07 |  |
| minipoc captive B | 3.4e-07 | 7.7e-07 | 3.5e-08 |

Band `RUN_BAND` 0.0001 (decision D5): the largest value is 1.6e-06; the band holds.

## C7. Free flights with part B

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c7`. GPU engine, section tables in the `tripped` setting, `lift="coupled"`, `lift_passes` 2. The craft are those of `tests/trim_craft.py` (the reference boat with `tests/data/tables/boat`; the frozen typed MiniPOC with its tables), at 6 m/s. The flights are those of design 19.34: test 7 (release of the trim, 400 steps), test 8 (a kick of 0.05 m/s in heave, 400 steps) and, for the boat, test 10 (the controller of `tests/flight_craft.py`, a kick of 0.02 rad/s in roll rate, 2000 steps; gains from `linearize` of the trim, 8.6 s). The residual of part B is the largest `|cl_t - cl_l|` of the strips after the last pass of a step (`DeviceStepOutput.lift_residual`). Its band is the health line of part B (0.005 in `cl`, decision D5).

The trims (`lift="coupled"`):

| Craft | Pitch deg | Rake deg | Solve s | Health |
|---|---|---|---|---|
| boat | 1.723 | -1.590 | 0.7 | none |
| minipoc | -2.146 | 1.568 | 1.0 | none |

| Flight | Steps | Faults | Residual max | Residual median | Steps above band | Largest change of nu | Health lines |
|---|---|---|---|---|---|---|---|
| boat controller | 2000 of 2000 | 0 | 3.28e-07 | 1.84e-07 | 0 | 0.0869 | none |
| boat kick | 400 of 400 | 0 | 2.68e-07 | 1.89e-07 | 0 | 0.0412 | none |
| boat release | 400 of 400 | 0 | 2.68e-07 | 1.86e-07 | 0 | 1.74e-05 | none |
| minipoc kick | 400 of 400 | 0 | 2.98e-07 | 2.03e-07 | 0 | 0.0394 | none |
| minipoc release | 400 of 400 | 0 | 2.68e-07 | 1.97e-07 | 0 | 0.000341 | none |

## C8. Step time (gate)

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command (two runs, one for each mode): `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/measure_step.py --store <kept tables> --out <file> --craft minipoc boat kitefoil --speeds 6 --lift <mode>`, with the store `~/claude-scratch/2026-12-07/step-time/kept`. 1000 steps after 100 warm steps, from the trim, with the six body velocities held. The MiniPOC is the craft file `vessels/minipoc/minipoc.py` with its kept tables. The boat (`tests/data/tables/boat`) and the kitefoil (its frozen typed tables) get their section tables from `--lift`. `lift_passes` is 2 (the default).

| Case | factors: p50 / p99 ms (graph mean) | coupled: p50 / p99 ms (graph mean) |
|---|---|---|
| minipoc 6 m/s | 2.527 / 2.585 (graph 2.062) | 3.624 / 3.783 (graph 3.143) |
| boat 6 m/s | 1.495 / 1.568 (graph 1.075) | 2.161 / 2.198 (graph 1.723) |
| kitefoil 4 m/s | 2.288 / 2.368 (graph 1.109) | 2.850 / 2.904 (graph 1.630) |

Gate (decision D5): the MiniPOC median under 4 ms with each mode: 2.527 ms and 3.624 ms. The gate holds. The boat and the kitefoil are records with no band.

The runs: commit b17ca7c, NVIDIA GeForce RTX 5060 Ti, Warp 1.19.0; load average before 1.19 and 2.50.

## C9. The kitefoil against the tank

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c9`. The rows of item 18 of `docs/validation/stage2a.md` (design 19.36): the kitefoil of `martinezbarbera2025` (Tables B1 to B3, h/c 9.5), the reference engine, `validate_stage2a._kitefoil_case`, each lift mode. `cl` on the planform of the main wing. No band.

Why the rows move: the tank lift of this kitefoil is above the potential code and the RANS of the same geometry; the authors name transition (Re 5e5 or less), hydroelasticity and tank blockage (`martinezbarbera2025` section 4.2, spec section 4). So a viscous correction that lowers the lift moves the rows away from the tank. The columns "factors against lattice" and "coupled against lattice" give the measured direction of each row: "closer" when the value of the mode is nearer to the tank value than the `lattice` value, else "away".

**tripped**

| alpha deg | U m/s | tank cl | lattice cl | factors cl | coupled cl | factors against lattice, to the tank | coupled against lattice, to the tank | residual of B | health of B |
|---|---|---|---|---|---|---|---|---|---|
| -5 | 3.5 | -0.1145 | -0.2285 | -0.2374 | -0.2380 | away | away | 8.9e-11 | 0 line(s) |
| -5 | 4 | -0.1126 | -0.2285 | -0.2377 | -0.2383 | away | away | 1e-10 | 0 line(s) |
| -2.5 | 3.5 | 0.1206 | 0.0048 | -0.0078 | -0.0076 | away | away | 1.5e-11 | 0 line(s) |
| -2.5 | 4 | 0.1221 | 0.0048 | -0.0075 | -0.0072 | away | away | 2e-11 | 0 line(s) |
| -1.25 | 3.5 | 0.2415 | 0.1209 | 0.1063 | 0.1067 | away | away | 1.5e-11 | 0 line(s) |
| -1.25 | 4 | 0.2407 | 0.1209 | 0.1070 | 0.1073 | away | away | 2e-11 | 0 line(s) |
| 0 | 4 | 0.3708 | 0.2376 | 0.2219 | 0.2222 | away | away | 1.9e-11 | 0 line(s) |
| 0 | 3.5 | 0.3643 | 0.2376 | 0.2210 | 0.2213 | away | away | 1.5e-11 | 0 line(s) |
| 1.25 | 3.5 | 0.4793 | 0.3551 | 0.3365 | 0.3366 | away | away | 1.4e-11 | 0 line(s) |
| 1.25 | 4 | 0.4791 | 0.3551 | 0.3377 | 0.3378 | away | away | 1.8e-11 | 0 line(s) |
| 2.5 | 3.5 | 0.5927 | 0.4733 | 0.4527 | 0.4525 | away | away | 5.7e-11 | 0 line(s) |
| 2.5 | 4 | 0.5954 | 0.4733 | 0.4542 | 0.4540 | away | away | 5.8e-11 | 0 line(s) |
| 5 | 3.5 | 0.8308 | 0.7112 | 0.6865 | 0.6845 | away | away | 1.4e-08 | 0 line(s) |
| 5 | 4 | 0.8426 | 0.7112 | 0.6887 | 0.6867 | away | away | 1.6e-08 | 0 line(s) |
| 10 | 3.5 | 1.1505 | 1.1906 | 1.1580 | 1.1127 | closer | closer | 0.00046 | 0 line(s) |

Rows against the expectation: `factors` is above the lattice in 0 of 15 rows and nearer to the tank than the lattice in 1 of 15; `coupled` is above the lattice in 0 of 15 rows and nearer to the tank than the lattice in 1 of 15. The cause is not measured.

The `factors` rows against item 18 of `docs/validation/stage2a.json` (made with `lift="factors"`): largest difference 4.8e-13 in `cl`, 3.6e-13 in `cd`.

**free**

| alpha deg | U m/s | tank cl | lattice cl | factors cl | coupled cl | factors against lattice, to the tank | coupled against lattice, to the tank | residual of B | health of B |
|---|---|---|---|---|---|---|---|---|---|
| -5 | 3.5 | -0.1145 | -0.2285 | -0.2515 | -0.2555 | away | away | 8e-05 | 0 line(s) |
| -5 | 4 | -0.1126 | -0.2285 | -0.2429 | -0.2456 | away | away | 5.8e-05 | 0 line(s) |
| -2.5 | 3.5 | 0.1206 | 0.0048 | -0.0028 | -0.0078 | away | away | 0.00054 | 0 line(s) |
| -2.5 | 4 | 0.1221 | 0.0048 | 0.0002 | -0.0049 | away | away | 0.00014 | 0 line(s) |
| -1.25 | 3.5 | 0.2415 | 0.1209 | 0.1210 | 0.1103 | closer | away | 0.00097 | 0 line(s) |
| -1.25 | 4 | 0.2407 | 0.1209 | 0.1212 | 0.1119 | closer | away | 0.00027 | 0 line(s) |
| 0 | 4 | 0.3708 | 0.2376 | 0.2427 | 0.2325 | closer | away | 0.00078 | 0 line(s) |
| 0 | 3.5 | 0.3643 | 0.2376 | 0.2453 | 0.2344 | closer | away | 0.00098 | 0 line(s) |
| 1.25 | 3.5 | 0.4793 | 0.3551 | 0.3703 | 0.3663 | closer | closer | 0.00018 | 0 line(s) |
| 1.25 | 4 | 0.4791 | 0.3551 | 0.3649 | 0.3604 | closer | closer | 0.00041 | 0 line(s) |
| 2.5 | 3.5 | 0.5927 | 0.4733 | 0.4960 | 0.4964 | closer | closer | 0.00054 | 0 line(s) |
| 2.5 | 4 | 0.5954 | 0.4733 | 0.4878 | 0.4889 | closer | closer | 0.00037 | 0 line(s) |
| 5 | 3.5 | 0.8308 | 0.7112 | 0.7484 | 0.7355 | closer | closer | 0.00088 | 0 line(s) |
| 5 | 4 | 0.8426 | 0.7112 | 0.7348 | 0.7248 | closer | closer | 0.00067 | 0 line(s) |
| 10 | 3.5 | 1.1505 | 1.1906 | 1.2561 | 1.1575 | away | closer | 0.0031 | 0 line(s) |

Rows against the expectation: `factors` is above the lattice in 11 of 15 rows and nearer to the tank than the lattice in 10 of 15; `coupled` is above the lattice in 6 of 15 rows and nearer to the tank than the lattice in 7 of 15. The cause is not measured.

The `factors` rows against item 18 of `docs/validation/stage2a.json` (made with `lift="factors"`): largest difference 2.6e-12 in `cl`, 2.7e-13 in `cd`.

With the `free` setting, C9 shows a difference of A against B in `cl` of +9.7 % at incidence -1.25 deg, 3.5 m/s (the largest in percent, rows with `|cl|` of B at or above 0.05), and of +0.0986 at 10 deg, 3.5 m/s (the largest in `cl`); the coupled `free` rows have 0 health line(s) of B. C4 does not cover this case (`tripped` tables only).

## Part B past stall: the limit (design 6.3)

The run: commit 7181228 with the changes of the commit of this record (docs/validation/lift.json, docs/validation/lift.md, docs/validation/stage2a.md, scripts/validate_lift.py, scripts/validate_stage2a.py, tests/validation/data/grumman1965_64a309_flap.json, tests/validation/data/wadlin1955_ar10.json), 2026-12-08 16:03, GPU NVIDIA GeForce RTX 5060 Ti, 12712 MiB, load average 0.95.

No case runs in this part. Part B is shown in attached flow only. Past the attached branch of a table the stall line of part B says that it is checked on one wing in steady flow up to stall and that the lift past it is not validated. Test of that line: `tests/solver/reference/test_lift_b.py::test_coupled_stall_line_is_on_the_effective_incidence` (`pixi run pytest -q tests/solver/reference/test_lift_b.py`).

With `omega` 1 past stall (a test wing of aspect ratio 8 at 14 deg, a section table with a negative lift slope above its knee, a march on the reference engine): the march residual moves between 0.04 and 0.6 and does not converge. Source: `~/claude-scratch/2026-12-08/lift/sdd/task-6-report.md, concern 7 (scratch run records, not kept for ever; the values are in this record)`; command: none kept: a probe of task 6 of the plan, not a test of the repository.

Dated note, 2027-01-01: this holds for that wing and table only. The wing of `docs/validation/dynamic_stall.md` (aspect ratio 10, 32 strips) settles at each steady angle from 2 to 20 deg; a pitching wing does not converge past stall.

The coupled runs of this record stay in attached flow: C7 has 0 stall lines in 5 flights (3600 steps) and 2 trims; C9 has 0 stall lines in its coupled rows (15 tripped, 15 free). The count is of the lines of the record that hold a stall text of `DragCheck`. So the rule of design 6.3 (`omega` 0.1 to 0.3, measured past stall) is not measured: a decision for Denis (design 9.5, item 4).

## Part B past the flap axis of a table (ruling R22)

The run: commit b17ca7c with the changes of the commit of this record (scripts/validate_lift.py, tests/validation/test_lift_record.py), 2026-12-08 14:36, GPU NVIDIA GeForce RTX 5060 Ti, 12713 MiB, load average 1.15.

The rule. Inside the flap axis of a table, part B reads `cl_t` from the table. Past the axis (flap angle `delta` outside it), part B reads the table at the axis end `delta_c` and adds the flap term of the viscous line of the fit: `cl_t = cl_table(alpha_e, Re, delta_c) + a_v tau_v (delta - delta_c)`. The viscous line is `walree1999` eq. 2.86; its flap term is the flap increment of eq. 2.84. The two terms are continuous at the axis ends. The composition has no source. Before R22 (a81bedf), part B held the lift at the value of the axis end, so the flap had no lift past the axis. In coupled mode the health line of a flap outside the axis also names the lift of part B.

The likely direction of the error: `walree1999` section 2.6 (Table 2.10, Fig. 2.26) gives flap data that hold below about 15 deg of flap, and the flap efficiency falls as the deflection grows. So the linear term past the axis of a table likely gives too much flap lift.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts axis`. The frozen typed kitefoil, tables `tripped`; its stabiliser tables have the flap nodes 0, 5, 10, 15 and 20 deg, and the travel of the elevator flap is 0 to 20 deg, so the trim starts at an axis end. The trims are from zero (no guess), on the GPU engine.

Before R22: the coupled trim from zero at 4 m/s failed, with the elevator at 3.24518 rad (186 deg). Source: `git show a81bedf:docs/validation/lift.json, c8/coupled/cases/kitefoil 4 m/s/note`. That record did not keep a trim at 5 m/s.

| Trim | Pitch deg | Elevator deg | Health |
|---|---|---|---|
| coupled 4 m/s | -3.956 | 14.907 | force_y, moment_x, moment_z above their tolerance (the craft or its commands are not symmetric; the straight motion does not solve them) |
| coupled 5 m/s | -4.045 | 14.702 | force_y, moment_x, moment_z above their tolerance (the craft or its commands are not symmetric; the straight motion does not solve them) |
| factors 4 m/s | -3.952 | 14.803 | force_y, moment_x, moment_z above their tolerance (the craft or its commands are not symmetric; the straight motion does not solve them) |
| factors 5 m/s | -4.040 | 14.617 | force_y, moment_x, moment_z above their tolerance (the craft or its commands are not symmetric; the straight motion does not solve them) |

The flap slope `d Fz / d delta` of the lattice of the stabiliser (N/rad) at the axis ends, on the reference engine through the captive solve of the trim, at the motion of the factors trim at 5 m/s of this run (surge 4.9876, heave -0.3523 m/s). Central: the difference of the trim (step 0.1 deg), one side outside the axis. Inside: one-sided, into the axis.

Before R22: the coupled central slope at 0 deg was -246.69 N/rad against -488.06 N/rad inside, at surge 4.9876, heave -0.3523 m/s. Source: `~/claude-scratch/2026-12-08/lift/task9/flap_probe.log, lines 49 and 50 (scratch run records, not kept for ever; the values are in this record)`; command: `pixi run python ~/claude-scratch/2026-12-08/lift/task9/flap_probe.py, on the tree a81bedf (before R22; scratch run records, not kept for ever)`. This run cannot measure it again (the code before R22 is not in this tree).

| Mode | Flap deg | Central | Inside | Central / inside |
|---|---|---|---|---|
| coupled | 0 | -486.31 | -488.06 | 0.9964 |
| coupled | 20 | -468.99 | -440.80 | 1.0640 |
| factors | 0 | -484.96 | -485.02 | 0.9999 |
| factors | 20 | -470.85 | -470.97 | 0.9997 |

At 28.6 deg: stabiliser `Fz` -124.17 N with factors, -121.93 N with coupled. The table lines there: factors "stabiliser, strips 5, 6, 7, 8, 9, 10, 11, 12: flap angle 28.6 deg is outside the axis of the section table, limit 20 deg; the drag takes its value at the limit"; coupled "stabiliser, strips 5, 6, 7, 8, 9, 10, 11, 12: flap angle 28.6 deg is outside the axis of the section table, limit 20 deg; the drag takes its value at the limit; the lift of part B uses the linear flap efficiency of the fit past the limit".

## C10. wadlin1955: the foil of aspect ratio 10 (recorded, no band)

The run: commit 5ca56b9 with the changes of the commit of this record (scripts/validate_lift.py, tests/data/crafts/wadlin_ar10.py, tests/validation/test_lift_record.py, scripts/validate_free_surface.py, tests/validation/test_free_surface_record.py), 2026-12-09 10:00, GPU NVIDIA GeForce RTX 5060 Ti, 12703 MiB, load average 0.54.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c10`. The craft is `tests/data/crafts/wadlin_ar10.py`: rectangular, aspect ratio 10, chord 0.2032 m, NACA 64A412 from Table I of `wadlin1955`, no twist, no strut. The data are in `tests/validation/data/wadlin1955_ar10.json`: each point is read again from the figure image of the corpus (the data file gives the calibration of each figure, the pixels and the scatter). The section table is made by `scripts/make_tables.py` for 5 to 40 fps (key `f412f34aebc96bc5`, digest `bd92f13551bb306a`, Reynolds axis 1.31e+05 to 2.1e+06, scripts/make_tables.py, neuralfoil 0.3.3 xlarge, aerosandbox 4.2.10; store `~/claude-scratch/2026-12-07/step-time/kept`). The jobs file is the job of `hs.tables_needed(craft, solve)` with the speed range 5 to 40 fps (`write_jobs`); the command of the table: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run -e tables make-tables <jobs file>`.

The cases: captive, reference engine, the water of tank no. 1 at 44 F (density 1013.2 kg/m3, viscosity 1.607e-06 m2/s), so each speed has the Reynolds number of its square in Fig. 10. The mesh is 6 rings along the chord and 40 strips at each speed (the time step of each speed gives one ring chord of travel). `CL` is the force of the craft normal to the flow over `q S`, S the plan area. The slope (per deg) and the zero-lift angle (deg) are the least-squares line of `CL` at incidence -3 to 4 deg in steps of 1 deg (no source for this window: `wadlin1955` reads its lines of Fig. 7). Runs: `lattice` (no correction), `factors` (part A) and `coupled` (part A then B), each with the `tripped` and the `free` transition of the table. The model of the report was polished stainless steel (no trip).

Which values are measured: the Fig. 10 and Fig. 7(b) values are measured in the tank by `wadlin1955` and read from its figures here; the run values come from the solver in this run, with the free surface (below).

**Slope per deg against the Reynolds number**

| Speed (fps) | Re (1e6) | lattice | factors tripped | factors free | coupled tripped | coupled free | Fig. 10, tank no. 1 |
|---|---|---|---|---|---|---|---|
| 5 | 0.193 | 0.0808 | 0.0768 | 0.0846 | 0.0769 | 0.0843 | 0.0790 |
| 7 | 0.270 | 0.0808 | 0.0776 | 0.0812 | 0.0778 | 0.0808 | 0.0790 |
| 9 | 0.347 | 0.0808 | 0.0782 | 0.0806 | 0.0784 | 0.0805 | 0.0784 |
| 11 | 0.424 | 0.0808 | 0.0787 | 0.0807 | 0.0788 | 0.0809 | 0.0780 |
| 13 | 0.501 | 0.0808 | 0.0790 | 0.0808 | 0.0792 | 0.0811 | 0.0795 |
| 15 | 0.578 | 0.0807 | 0.0792 | 0.0808 | 0.0793 | 0.0812 | 0.0799 |
| 17 | 0.655 | 0.0807 | 0.0794 | 0.0809 | 0.0796 | 0.0813 | 0.0803 |
| 20 | 0.771 | 0.0809 | 0.0798 | 0.0811 | 0.0800 | 0.0816 | 0.0816 |
| 25 | 0.963 | 0.0811 | 0.0805 | 0.0816 | 0.0806 | 0.0821 | 0.0824 |
| 30 | 1.156 | 0.0813 | 0.0809 | 0.0820 | 0.0810 | 0.0825 | 0.0830 |
| 35 | 1.349 | 0.0815 | 0.0813 | 0.0823 | 0.0814 | 0.0828 | 0.0823 |
| 40 | 1.541 | 0.0816 | 0.0816 | 0.0824 | 0.0817 | 0.0829 | - |

**Zero-lift angle (deg) against the Reynolds number**

| Speed (fps) | Re (1e6) | lattice | factors tripped | factors free | coupled tripped | coupled free | Fig. 10, tank no. 1 |
|---|---|---|---|---|---|---|---|
| 5 | 0.193 | -3.24 | -2.94 | -3.01 | -2.94 | -3.00 | -3.19 |
| 7 | 0.270 | -3.24 | -2.96 | -3.27 | -2.97 | -3.25 | -3.25 |
| 9 | 0.347 | -3.24 | -2.97 | -3.33 | -2.98 | -3.30 | -3.26 |
| 11 | 0.424 | -3.24 | -2.98 | -3.33 | -2.99 | -3.30 | -3.31 |
| 13 | 0.501 | -3.24 | -2.99 | -3.33 | -3.00 | -3.30 | - |
| 15 | 0.578 | -3.24 | -3.00 | -3.33 | -3.01 | -3.31 | -3.42 |
| 17 | 0.655 | -3.24 | -3.01 | -3.34 | -3.02 | -3.31 | -3.42 |
| 20 | 0.771 | -3.24 | -3.03 | -3.34 | -3.03 | -3.31 | -3.33 |
| 25 | 0.963 | -3.25 | -3.04 | -3.34 | -3.04 | -3.31 | -3.34 |
| 30 | 1.156 | -3.25 | -3.05 | -3.34 | -3.05 | -3.31 | -3.33 |
| 35 | 1.349 | -3.25 | -3.06 | -3.33 | -3.06 | -3.31 | -3.32 |
| 40 | 1.541 | -3.25 | -3.07 | -3.33 | -3.07 | -3.31 | - |

Fig. 10 column: the square of tank no. 1 at the same speed (the same Reynolds number), "-" where the square cannot be read (the zero-lift panel) or was not tested.

**Each run against all the digitised points at 3.84 chords (both tanks)**

| Run | Slope: run - Fig. 10, mean (smallest to largest) | Zero-lift angle: run - Fig. 10 (deg) | Fig. 7(b) cells inside the band | Fig. 7(b) farthest below / above |
|---|---|---|---|---|
| lattice | -0.0003 (-0.0032 to 0.0029) | 0.05 (-0.11 to 0.18) | 48 of 48 | 0.000 / 0.000 |
| factors tripped | -0.0019 (-0.0039 to 0.0007) | 0.29 (0.07 to 0.42) | 10 of 48 | -0.033 / 0.000 |
| factors free | 0.0003 (-0.0027 to 0.0057) | -0.00 (-0.20 to 0.18) | 14 of 48 | -0.011 / 0.006 |
| coupled tripped | -0.0017 (-0.0038 to 0.0009) | 0.28 (0.07 to 0.42) | 11 of 48 | -0.033 / 0.000 |
| coupled free | 0.0005 (-0.0022 to 0.0054) | 0.02 (-0.17 to 0.19) | 14 of 48 | -0.008 / 0.008 |

The run is read at the Reynolds number of each point, linearly in `log10 Re`, and held at the end speed outside the speeds of the run (Re 1.68e+05, 1.79e+05, 1.86e+05). Fig. 10 has 27 slope points and 19 zero-lift points at 3.84 chords. The measured points: slope 0.0780 to 0.0842 per deg, zero-lift angle -3.14 to -3.42 deg; the reading uncertainty is 0.0003 per deg and 0.05 deg (the data file gives the scatter). Fig. 7(b): the record keeps the band of the faired lines of the lift panel, 0.011 to 0.032 in `CL` wide, and counts the cells (the 6 speeds of the lift panel x the 8 incidences) inside it; the distance outside is in `CL`.

Free surface (stage 5): each run has the wave part (`free_surface="wave"`, wave table key `0a074182ca532ce6`) with the quarter-chord point 3.84 chords under calm water at each incidence (the incidence is the pitch of the pose, decision D3). This replaces the estimate of wadlin1955 eq. (9), a2/a1 0.9704, of the record before stage 5. The tank bottom is not in the model (deep water).

Mesh check of the lattice slope at 20 fps: 6 rings x 40 strips: 0.08086 per deg, -3.244 deg; 6 rings x 80 strips: 0.08089 per deg, -3.245 deg; 10 rings x 40 strips: 0.08087 per deg, -3.203 deg (the first is the mesh of the runs; the slopes differ from it by 0.05 % at most). Largest residual of part B: 8.8e-05. Health lines of the runs: "wave part: the horizontal speed is below wave_min_speed_ms=4.14749 m/s; k0 uses that speed (plan ruling P4)".

Build notes of the runs (the notes of the section table at the build, at each speed of the runs named; not in the health lines above): "viscous: part 'hydrofoil', section 'NACA 64A412 (wadlin1955 Table I)' (a72b43f202ce045a): the confidence of the free setting is 0.14 at flap 0.0 deg, Re 2.89e+05, below 0.5; the section drag there is not reliable" (factors free, coupled free); "viscous: part 'hydrofoil', section 'NACA 64A412 (wadlin1955 Table I)' (a72b43f202ce045a): the confidence of the tripped setting is 0.335 at flap 0.0 deg, Re 2.89e+05, below 0.5; the section drag there is not reliable" (lattice, factors tripped, coupled tripped); "viscous: part 'hydrofoil', section 'NACA 64A412 (wadlin1955 Table I)' (a72b43f202ce045a): the incidence sweep is open low in 1 of 8 cells; it does not reach the stall on that side and the drag outside it is the end value" (factors free, coupled free); "viscous: part 'hydrofoil', section 'NACA 64A412 (wadlin1955 Table I)' (a72b43f202ce045a): the incidence sweep is open low in 3 of 8 cells; it does not reach the stall on that side and the drag outside it is the end value" (lattice, factors tripped, coupled tripped); "viscous: the free setting, viscosity 1.60722e-06 m2/s, 1 tables" (factors free, coupled free); "viscous: the tripped setting, viscosity 1.60722e-06 m2/s, 1 tables" (lattice, factors tripped, coupled tripped). The lowest confidence of the table at each Reynolds node, incidence -4 to 4 deg: tripped 0.93 at Re 1.31e+05, 0.93 at Re 1.95e+05, 0.92 at Re 2.89e+05, 0.92 at Re 4.3e+05, 0.91 at Re 6.39e+05, 0.91 at Re 9.5e+05, 0.90 at Re 1.41e+06, 0.90 at Re 2.1e+06 (lowest at Re 2.1e+06); free 0.95 at Re 1.31e+05, 0.94 at Re 1.95e+05, 0.95 at Re 2.89e+05, 0.95 at Re 4.3e+05, 0.96 at Re 6.39e+05, 0.95 at Re 9.5e+05, 0.95 at Re 1.41e+06, 0.95 at Re 2.1e+06 (lowest at Re 1.95e+05). The two lowest speeds (5 and 7 fps) of each run: lattice: slope 0.0808 and 0.0808, zero-lift angle -3.24 and -3.24 deg; factors tripped: slope 0.0768 and 0.0776, zero-lift angle -2.94 and -2.96 deg; factors free: slope 0.0846 and 0.0812, zero-lift angle -3.01 and -3.27 deg; coupled tripped: slope 0.0769 and 0.0778, zero-lift angle -2.94 and -2.97 deg; coupled free: slope 0.0843 and 0.0808, zero-lift angle -3.00 and -3.25 deg.

## C11. grumman1965: the section NACA 64A309 with a 25 % flap (recorded, no band)

The run: commit 3eeab2b with the changes of the commit of this record (docs/validation/lift.json, scripts/validate_lift.py, tests/validation/data/grumman1965_64a309_flap.json, tests/validation/test_lift_record.py), 2026-12-08 15:25, GPU NVIDIA GeForce RTX 5060 Ti, 12250 MiB, load average 0.11.

Command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run python scripts/validate_lift.py --store <kept tables> --parts c11`. No solver run: the values are the fit of part A (`fit_viscous_line`, incidence -4 to 4 deg, flap -5 to 5 deg) of the section table, read at Re 2.42e+06, the Reynolds number of the figures. The table: hinge 0.75 of the chord, flap -5 to 10 deg, key `4ecad7dfc3c70456`, digest `4d26042adc0b31bd`, Reynolds axis 1.76e+06 to 3.53e+06, scripts/make_tables.py, neuralfoil 0.3.3 xlarge, aerosandbox 4.2.10, with the hinge values of `scripts/xfoil_hinge.py` (ruling R24); store `~/claude-scratch/2026-12-07/step-time/kept`. When the store has no table, `--parts c11` writes the jobs file and gives the command: `systemd-run --user --scope -q -p MemoryMax=8G -p MemorySwapMax=0 pixi run -e tables make-tables <jobs file>`. C11 reads no hinge value: the XFOIL sweeps that end (failed or nan) give holes in `ch` only (empty values of the table: `ch` 276, `cl` 0, `cd` 0, `cm` 0).

The geometry is estimated, not measured: the corpus has no ordinates of the 64A309. Route b of controller ruling R24: from the NACA 64A412 of wadlin1955 Table I (the ordinates of tests/data/crafts/wadlin_ar10.py, inches, chord 8 in). Each upper and lower pair of Table I is split into the base station x, the mean line y_c, the half thickness y_t and the mean-line slope angle theta (x = (x_u + x_l)/2, y_c = (y_u + y_l)/2, x_l - x_u = 2 y_t sin theta, y_u - y_l = 2 y_t cos theta). The stations come out at the standard stations 0.5 to 100 % of the chord, and the largest thickness is 11.99 %. Then y_c x 0.75, y_t x 0.75 and tan theta x 0.75, and the surfaces are made again with the same construction. The leading-edge point (0, 0) is added as for the 64A412. The code is c11_ordinates and c11_split of scripts/validate_lift.py. Camber: x 0.75 (design lift coefficient 0.4 -> 0.3): for one mean-line form the ordinates are proportional to the design lift coefficient (thin-airfoil theory: the load of a mean line is linear in its ordinates, phillips2004 section 1.6; the NACA mean lines are given for a design lift coefficient of 1 and scaled, controller ruling R24). Thickness: x 0.75 (12 -> 9 %): no source. The NACA 6-series thickness forms are not a scaled copy of each other at each thickness; the 64A009 form is not in the corpus. Cost: the 2-D slope, the zero-lift angle and the flap efficiency of the table of C11 carry the error of the geometry (the thickness form most; the camber scale has a source). C11 is a record with no band.

The data are in `tests/validation/data/grumman1965_64a309_flap.json`: each point is read again from the figure image of the corpus (the file gives the calibration of each figure and the scatter). The figure values are measured in the water tunnel (Baloga 1979, as `grumman1965` section 3.3.5 cites it): the printed lines of the figures, the refit of the digitised points with no cavitation, and the zero-lift angle and `tau` of the printed lines (`tau` = flap slope / slope). The table values are computed.

| Value | Table, tripped | Table, free | Figures (printed line) |
|---|---|---|---|
| Slope per deg | 0.1101 | 0.1068 | 0.1015 (refit 0.1029) |
| Zero-lift angle (deg) | -2.269 | -2.456 | -2.266 |
| `cl` at 0 deg, flap 0 | 0.2497 | 0.2622 | 0.2300 |
| Flap slope per deg | 0.0653 | 0.0672 | 0.0596 +- 0.0121 (refit 0.0602) |
| Flap efficiency `tau` | 0.594 | 0.630 | 0.587 |

**The line of the table against each digitised point with no cavitation (`cl`; incidence up to 8 deg, the window of the refit)**

| Figure | Tripped: table - figure, mean (smallest to largest) | Free: table - figure |
|---|---|---|
| Fig. 3.3.5-1 (incidence to 8 deg, flap 0) | 0.021 (-0.021 to 0.105), 10 points | 0.030 (0.005 to 0.091), 10 points |
| Fig. 3.3.5-2 (incidence 0, flap -5 to 10 deg) | 0.034 (-0.032 to 0.070), 7 points | 0.056 (-0.029 to 0.102), 7 points |

Points that may have cavitation (not in the rows above; table - figure, tripped / free): Fig. 3.3.5-1: incidence 4 deg, flap 0 deg, `cl` 0.742 (sigma 0.85-0.93; possibly cavitating: grumman1965 section 3.3.5 (corpus markdown grumman1965.md line 3309): "cavitation was expected to produce a more gradual increase in lift coefficient, perhaps indicated by a single point at 4' angle of attack on Figure 3.3.5-1"), table - figure -0.052 / -0.053; Fig. 3.3.5-2: incidence 0 deg, flap -5 deg, `cl` -0.024 (sigma 2.04 or 0.22; above the cluster; the shape is not clear), table - figure -0.053 / -0.050.

The line of the table is `cl = a (alpha - alpha0 + tau delta)`, with `a` the slope. In `grumman1965`, section 3.3.1.5 (Fig. 3.3.1.5-4, the same GALCIT data) gives another fit: c_l = 0.2368 + 0.1057 (alpha + 0.5515 delta), so slope 0.1057 per deg and tau 0.5515. Fit notes of the table (confidence below 0.5 inside the window of the fit): none.

## What moved against the record of a81bedf

The values of C4, C7 and C9 of this run against the record file of a81bedf, at the 12 significant digits of the file (the wall times and the list of the residual of each step are not compared; its largest value and its median are). No value moved. Lines of a flap outside the axis of its table in C4, C7 and C9 of this run: 0. R22 changes part B only past the flap axis, so a value with no flap past the axis cannot move.

C8 medians (ms; a time of the machine, not a value of the solver):

| Case | Before | After |
|---|---|---|
| coupled boat 6 m/s | 2.159 | 2.161 |
| coupled kitefoil 4 m/s | 2.819 | 2.85 |
| coupled minipoc 6 m/s | 3.622 | 3.624 |
| factors boat 6 m/s | 1.499 | 1.495 |
| factors kitefoil 4 m/s | 2.297 | 2.288 |
| factors minipoc 6 m/s | 2.528 | 2.527 |

In a81bedf the trim of coupled kitefoil 4 m/s started from the factors trim (its trim from zero failed). In this run it starts from zero.
