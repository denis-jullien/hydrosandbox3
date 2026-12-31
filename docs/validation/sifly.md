# The SiFly craft file: the measurements (SiFly design 12, plan Task 8)

Design: `docs/superpowers/specs/2026-12-16-sifly-craft-design.md` (block "Built"). Plan:
`docs/superpowers/plans/2026-12-16-sifly-craft.md`. Branch `sifly-craft`, base `main` c96704ca.

- The reports R-1 to R-4, R-6 and B14 ran on 33fb8efe (`scripts/sifly_report.py` of b06ed330;
  the script has no change between b06ed330 and 33fb8efe). Two tables come from e9b8794d
  (`--only trim`, `--only ways`): the confidence table of R-1 and R-2 (a print that e9b8794d
  adds) and the strip table of R-3 again, with the C - A cell (e9b8794d adds it to each cell).
  e9b8794d changes no other number. Command, from the worktree:
  `HS_STORE=<SiFly store> systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0
  pixi run python scripts/sifly_report.py --json <file>`. One process, about 32 s.
- R-5 ran on a1119a22 (`loop_gate.py` with the cut at the last step) in the environment `ros`.
  After the run, 2ab7d3f4 changes the docstring and the rates of a thing with no actuator (the
  first rule only, no `KeyError`); the two rates of a thing with an actuator have the same
  expressions. Each thing of the SiFly has an actuator. R-5 did not run again. Command:
  `HS_STORE=<SiFly store> systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0
  pixi run -e ros python ros/scripts/loop_gate.py loop --run vessels/sifly/plant.py --seconds 10
  --folder <folder> --label sifly`.
- E-1 is the test `tests/vessels/test_sifly_engines.py` (commit b06ed330; marks `gpu` and
  `plant_run`): `HS_STORE_SIFLY=<SiFly store> pixi run pytest -q -s -p no:randomly -m plant_run
  tests/vessels/test_sifly_engines.py` (`-s`: the numbers come from `print`; log
  `~/claude-scratch/2026-12-16/sifly/task8/e1.log`).
- The store of the SiFly (not in the repository): `~/claude-scratch/2026-12-16/sifly/store`, the
  kept drag tables of T1 and T2 of Task 7 and the kept trims (624 kB after Task 7; 1.9 MB on
  2026-12-16 after Task 8, measured). It is the only copy: a clean-up of the scratch folder
  deletes it. To keep it outside the scratch folder is the decision of the owner. To make it
  again (Task 7), from the worktree, for `full_band` 0 and then 1:
  `loaded = hs.load("vessels/sifly/sifly.py", params={"full_band": band})` (Task 7 gave
  `params={}` for T1; on this store `params={}`, `{"full_band": 0}` and `{"full_band": 1}` each
  give 0 jobs, so the keys are the same), then
  `hydrosandbox.solver.table_jobs.write_jobs(hs.tables_needed(loaded.craft, loaded.solve,
  store=hs.Store(<store>)), <store>)` writes `<store>/jobs/drag_table-<key>.json`; then for each
  file, one at a time: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0
  pixi run -e tables make-tables <store>/jobs/<file>` (NeuralFoil, no XFOIL: a panel has no
  hinge job). The first load of the run file with `HS_STORE=<store>` keeps the trim again.
- Machine: NVIDIA GeForce RTX 5060 Ti (16.3 GB), one GPU that other sessions share (about 11.4 GB
  free before these runs). Default environment: Warp 1.19.0; environment `ros`:
  Warp 1.20.1.
- The wave table: a plain process (the report script, the plant node) reads the full wave table
  of `~/.cache/hydrosandbox/wave/`; a test process reads the coarse table (`tests/conftest.py`).
  So the numbers of E-1 and of the `plant_run` tests use the coarse table, and all other
  numbers of this page use the full table.
- The JSON results and the logs are in `~/claude-scratch/2026-12-16/sifly/task8/`
  (`report_all.json`; the confidence table and the strip table with C - A: `fix1_trim.md`,
  `fix1_ways.md`, `--only trim` and `--only ways` on e9b8794d; R-5: `r5f/loop_sifly.json`).

Body axes: +x forward, +y starboard, +z down. A positive pitch moment is nose up. A positive
panel angle, and a positive panel or joint moment, turn the trailing edge down.

## What was built

- `hs.MovingPanel`: a span range of a foil (`sections=(i, j)`) that turns as one piece about a
  pivot line at a chord fraction. The definition, the lattice (`LatticeMesh.pivot`), the layout
  (`flap_whole`, `ring_arm_sign`), the reference engine and the Warp engine (the signed arm of the
  rate term), the scene, `hs.export.pose`, `hs pose` and the studio craft message.
- `Outputs.flap_load_of(panel)`: `section_nm` None, `lattice_nm` the moment of all the panel
  rings about the pivot line (ruling T3-a).
- The craft file `vessels/sifly/sifly.py` (way C: one welded elevator with the moving panels
  `elevator_p` and `elevator_s`; `elevator_way_a = 1`: the S2 elevator of three foils, the panels
  on joints), its assets (`e837.dat`, the B-series table) and its saved project.
- The run file `vessels/sifly/plant.py`: T1, way C, 16 states and 3 controls at commit 2ab7d3f4
  (ruling PR1), controller period 50 ms, trim at 6 m/s and 0.20 m. Now 19 states: x16 to x18 are
  the applied commands (ROS controller design 6.1 item 3, plan `2026-12-17-controller-node.md`
  Task 4). The numbers of this record are of 16 states.
- The baseline craft `file_sifly` (ruling PR10).
- `scripts/sifly_report.py` and the gate `loop` of `ros/scripts/loop_gate.py` (with `--run`).

## Verdicts

Only two rows have a band with a source. All other rows are report only: no source gives a band
(design 8.7, 12; open point O1).

| Row | Rule (origin) | Result |
| --- | --- | --- |
| R-1 | the trim converges; hydrodynamic `F_body[0] < 0` (CLAUDE.md) | pass: 324 steps, 2 corrections, no fall back; `F_body[0]` = -65.58 N |
| E-1 | part wrenches `RUN_BAND` 1e-4, panel moments `ENGINE_BAND` 2e-4 (the bands of Task 4) | pass: largest 6.7e-7 (force), 4.8e-7 (moment), 8.8e-6 (panel moments) |
| R-2, R-3, R-4, R-5, R-6, B14 | no band | numbers below |

## R-1 and R-2: the trim

The trim of the run file: speed 6.0 m/s and height 0.20 m pinned, `elevator_s_cmd` tied to
`elevator_p_cmd`, unknowns pitch, `elevator_p_cmd`, `shaft_cmd` (design 5.12).

| Value | This trim | S2 (comparison only; S2 is another solver) |
| --- | --- | --- |
| pitch, deg (positive: nose up) | 1.35253 | 1.1297 |
| panel command `elevator_p`, deg (negative: trailing edge up) | -3.81759 | -3.0347 |
| panel command `elevator_s`, deg (tied) | -3.81759 | -3.0347 |
| shaft speed, rev/s | 36.6015 | 36.432 |

| Value | This trim |
| --- | --- |
| march steps, corrections, fall back | 324, 2, no |
| conditioning (weakest unknown) | 0.05788 (`elevator_p_cmd`) |
| first step from the trim: thrust | 73.017 N |
| first step: torque, shaft power, advance ratio | 2.5008 N m, 575.12 W, J 1.17059 |
| first step: hydrodynamic `F_body` without thrust | (-65.579, -5.0e-6, -315.03) N |
| after 100 steps: height, pitch | 0.2000002 m, 1.35254 deg |
| water density of the solve | 1025 kg/m3 (the hs3 default) |

- The S2 values are the three numbers of `P/results/plant_trim.json` (design 5.12). S2 is another
  solver and its validation is not trusted, so a difference is a fact, not a fault.
- Design B4, the water density of S2: `RHO = 1025.0` at
  `packages/fcs-vessels/src/fcs_vessels/sifly/definition.py:16` of fcs-sandbox2 e19fdcbf (read
  with `git show`). The solve of the craft file has 1025 kg/m3. So the two trims use the same
  density.
- T2 (the same pins and tie, `full_band = 1`): pitch 1.35166 deg.

Health lines of the trim (each one time):

- `viscous: the tripped setting, viscosity 1.189e-06 m2/s, 3 tables`
- `viscous: part 'main_foil', section 'EPPLER E837 HYDROFOIL AIRFOIL' (94bc5230bb6cc590): the incidence sweep is open low in 2 of 7 cells; it does not reach the stall on that side and the drag outside it is the end value`
- `viscous: part 'mast', section 'NACA 0016' (4fa776dab4b040e9): the incidence sweep is open low in 5 of 5 cells; it does not reach the stall on that side and the drag outside it is the end value`
- `viscous: part 'elevator', section 'NACA 0018' (6ca254d58bebff76): the incidence sweep is open low in 7 of 7 cells; it does not reach the stall on that side and the drag outside it is the end value`

Health lines of the 100 steps from the trim (count of steps with the line):

- 100 x each of the four lines above;
- 100 x `the steady wave part in unsteady motion is a stated limit (free-surface design 12): the march reads the wave velocity of the circulation of the step before`;
- 18 x `the sensor 'a121_left' gave 2 samples for the reason radar_acquiring in this step`, and 3 x the same with `1 samples`;
- 18 x `the sensor 'a121_right' gave 2 samples for the reason radar_acquiring in this step`, and 3 x the same with `1 samples`.

The smallest NeuralFoil confidence of each kept drag table (`sifly_report.py --only trim` on
e9b8794d; `branch_of(table, setting).confidence_min`). The build
gives a health line only below 0.5 (`drag_tables.CONFIDENCE_NOTE`), so no health line gives
these values.

| Band | Section | Re nodes | free | tripped | open low (tripped) |
| --- | --- | --- | --- | --- | --- |
| T1 | NACA 0016 | 5 | 0.955 | 0.768 | 5/5 |
| T1 | NACA 0018 | 7 | 0.950 | 0.674 | 7/7 |
| T1 | EPPLER E837 | 7 | 0.822 | 0.570 | 2/7 |
| T2 | NACA 0016 | 6 | 0.955 | 0.720 | 6/6 |
| T2 | NACA 0018 | 7 | 0.946 | 0.600 | 7/7 |
| T2 | EPPLER E837 | 8 | 0.818 | 0.564 | 3/8 |

## E-1: the reference engine against the Warp engine

Captive at the pose of the trim of the run file (in the test process: the coarse wave table),
both panels at the same angle. The panel moments are those of the second of two seam steps of a
new state at the same velocities, angles and pose (ruling T4-b): a start value for the engine
pair, not a settled panel load (see R-3 and "Results that need a look").

| Panels, deg | part force error | part moment error | panel moments, Warp / reference, N m | panel moment error |
| --- | --- | --- | --- | --- |
| 0 | 4.55e-8 | 1.35e-7 | -0.155212 / -0.155213 | 6.11e-6 |
| +10 | 6.71e-7 | 4.80e-7 | -0.806919 / -0.806924 | 7.00e-6 |
| -20 | 6.29e-7 | 3.73e-7 | +1.137251 / +1.137261 | 8.80e-6 |

The health lines of the two engines are the same in each case. Test time: 3.9 s for the three
cases.

## R-3: way C against way A (design 8.7, O12)

Each row is one captive case of each way: the pitch of the way C trim (1.35253 deg), U 6 m/s,
height 0.20 m, roll 0, both panels at the angle of the row (the differential row: `elevator_p`
+10 deg, `elevator_s` -10 deg). Way C is the run file simulator (T1, the kept tables). Way A is
the craft file with `elevator_way_a = 1` with the same solve and store (`hs.tables_needed` gave
0 jobs). A captive case has no propeller term, so the shaft speed of the trim changes no value.

The values:

- Elevator lift: the force of the elevator parts (way C: `elevator`; way A: `elevator_centre`,
  `elevator_panel_p`, `elevator_panel_s`), the lattice and the section drag (`Result.wrench`),
  along the up direction normal to the onset, `(sin p, 0, -cos p)`.
- Pitch moment about the CG: the y moment of the same wrench about the centre of gravity.
- Lattice drag: the lattice force of the elevator parts along the opposite of the onset. It holds
  the induced drag and the wave part of the free surface; the section drag is not in it.
- The panel moments come from the Warp engine after a march from a new state at the same
  velocities, angles and pose is settled (`sim.trim.settle`, the settle rule of the trim), then
  one more step. Way C: `flap_moment_nm` of the panel, the moment of all its rings about its
  pivot line, the lattice only (the value of `flap_load_of(panel).lattice_nm`). Way A: the
  moment of the lattice wrench of the panel foil about its joint axis, `(M_o - a x F) . e`: the
  flow term of `Outputs.joint_load_of` with the viscous part left out, so the two ways compare
  the same quantity. The viscous part of way A is below 7e-7 N m in each row (the section drag
  acts on the pivot line). Both are positive toward a positive angle.

Each cell: C; A; C - A; (C - A) / |A|.

| Panels, deg | elevator lift, N | pitch moment about the CG, N m | lattice drag, N | moment of `elevator_p`, N m | moment of `elevator_s`, N m |
| --- | --- | --- | --- | --- | --- |
| 0 | 18.273; 14.162; +4.111; +0.29 | -30.099; -26.86; -3.24; -0.121 | 0.3434; 0.26707; +0.07633; +0.286 | 0.0053398; 0.0073831; -0.002043; -0.277 | 0.0053398; 0.0073827; -0.002043; -0.277 |
| +5 | 196.01; 140.54; +55.47; +0.395 | -167.47; -124.79; -42.68; -0.342 | 7.1837; 5.8866; +1.297; +0.22 | 0.23161; 0.20947; +0.02214; +0.106 | 0.23161; 0.20945; +0.02216; +0.106 |
| -5 | -160; -112.98; -47.02; -0.416 | 101.94; 66.445; +35.49; +0.534 | 0.17298; 0.7893; -0.6163; -0.781 | -0.22163; -0.20266; -0.01897; -0.0936 | -0.22163; -0.20266; -0.01898; -0.0936 |
| +10 | 371.86; 253.32; +118.5; +0.468 | -309.03; -217.31; -91.72; -0.422 | 20.525; 17.319; +3.206; +0.185 | 0.45628; 0.38516; +0.07112; +0.185 | 0.45628; 0.38518; +0.0711; +0.185 |
| -10 | -337.44; -226.97; -110.5; -0.487 | 227.67; 144.4; +83.26; +0.577 | 6.6388; 7.6193; -0.9805; -0.129 | -0.44842; -0.38823; -0.06019; -0.155 | -0.44842; -0.38823; -0.06019; -0.155 |
| +20 | 712.62; 445.96; +266.7; +0.598 | -599.99; -391.6; -208.4; -0.532 | 65.054; 56.047; +9.007; +0.161 | 0.897; 0.60851; +0.2885; +0.474 | 0.897; 0.6085; +0.2885; +0.474 |
| -20 | -684.46; -422.28; -262.2; -0.621 | 456.69; 261.52; +195.2; +0.746 | 38.345; 38.383; -0.03778; -0.000984 | -0.89757; -0.6378; -0.2598; -0.407 | -0.89757; -0.6378; -0.2598; -0.407 |
| +10 / -10 | 17.294; 13.267; +4.028; +0.304 | -41.302; -36.61; -4.693; -0.128 | 14.374; 12.6; +1.773; +0.141 | 0.47329; 0.40382; +0.06946; +0.172 | -0.46592; -0.40475; -0.06117; -0.151 |

The differential row (O12), the elevator moments about the CG, N m:

| Way | roll | pitch | yaw |
| --- | --- | --- | --- |
| C | 53.506 | -41.302 | 0.57974 |
| A | 43.156 | -36.610 | 0.45303 |

The section drag of the elevator, and the lattice lift of the captive case against that of the
settled march (the march of the panel moments):

| Panels, deg | section drag C; A, N | lattice lift C: captive; settled, N | lattice lift A: captive; settled, N | settle steps C; A |
| --- | --- | --- | --- | --- |
| 0 | 19.733; 19.602 | 18.273; 14.430 | 14.162; 11.316 | 165; 164 |
| +5 | 19.899; 19.709 | 196.01; 192.16 | 140.54; 137.75 | 166; 166 |
| -5 | 19.853; 19.683 | -160.00; -163.82 | -112.98; -115.79 | 162; 166 |
| +10 | 20.336; 19.972 | 371.86; 368.19 | 253.32; 250.88 | 166; 165 |
| -10 | 20.247; 19.919 | -337.44; -341.42 | -226.98; -229.97 | 160; 165 |
| +20 | 22.714; 21.119 | 712.62; 710.39 | 445.96; 444.12 | 170; 165 |
| -20 | 22.418; 20.975 | -684.46; -689.76 | -422.28; -425.78 | 153; 162 |
| +10 / -10 | 20.177; 19.916 | 17.295; 13.431 | 13.267; 10.528 | 164; 164 |

The strip loads beside each 1.9 mm sliver. Way C: the wide strip of the centre and the wide
strip of the panel on each side of the sliver (the sliver strip itself is not a sure place,
design 5.4.3). Way A has no sliver: the end strip of the centre and the root strip of the panel
foil at |y| 0.1435 m. The strips have different widths, so the value is the strip lift over the
strip width, N/m. Each cell: C; A; C - A; (C - A) / |A|.

| Strip | C: y; width, m | A: y; width, m |
| --- | --- | --- |
| port centre | -0.12469; 0.03562 | -0.13045; 0.01739 |
| port panel | -0.16271; 0.03661 | -0.15061; 0.009485 |
| stbd centre | 0.12469; 0.03562 | 0.13045; 0.01739 |
| stbd panel | 0.16271; 0.03661 | 0.15061; 0.009485 |

| Panels, deg | port centre | port panel | stbd centre | stbd panel |
| --- | --- | --- | --- | --- |
| 0 | 32.179; 17.189; +14.99; +0.872 | 30.435; 15.6; +14.83; +0.951 | 32.179; 17.189; +14.99; +0.872 | 30.435; 15.6; +14.83; +0.951 |
| +5 | 292.43; 72.301; +220.1; +3.04 | 464.18; 280.37; +183.8; +0.656 | 292.43; 72.301; +220.1; +3.04 | 464.18; 280.37; +183.8; +0.656 |
| -5 | -228.64; -55.067; -173.6; -3.15 | -404.79; -233.39; -171.4; -0.734 | -228.64; -55.067; -173.6; -3.15 | -404.79; -233.39; -171.4; -0.734 |
| +10 | 550.12; 34.419; +515.7; +15 | 893.14; 566.56; +326.6; +0.576 | 550.12; 34.419; +515.7; +15 | 893.14; 566.56; +326.6; +0.576 |
| -10 | -488.04; -31.062; -457; -14.7 | -838.19; -508.85; -329.3; -0.647 | -488.04; -31.062; -457; -14.7 | -838.19; -508.85; -329.3; -0.647 |
| +20 | 1050.1; -77.243; +1127; +14.6 | 1723.8; 1056.4; +667.5; +0.632 | 1050.1; -77.243; +1127; +14.6 | 1723.8; 1056.4; +667.5; +0.632 |
| -20 | -994.73; 68.413; -1063; -15.5 | -1686.3; -995.88; -690.4; -0.693 | -994.73; 68.413; -1063; -15.5 | -1686.3; -995.88; -690.4; -0.693 |
| +10 / -10 | 418.18; 27.686; +390.5; +14.1 | 799.57; 503.88; +295.7; +0.587 | -356.34; -21.411; -334.9; -15.6 | -744.24; -450.17; -294.1; -0.653 |

Health lines of the 16 captive cases: the four viscous lines of the trim in each case (for way A,
the elevator line once for each of its three parts). No other line.

What the tables say (facts, no verdict):

- Way C gives a larger elevator lift magnitude than way A at each angle: +29 % at 0 deg, +40 % to +49 % at 5
  and 10 deg, +60 % to +62 % at 20 deg. Way C at 0 deg is the welded elevator, so the 0 deg row
  is also the draft-1 measure of way A against one whole elevator (design 8.7).
- Next to the joint, the centre strip of way C carries 4 times (5 deg) and 16 times (10 deg) the
  lift per width of the centre end strip of way A; at 20 deg the way A strip has the other
  sign. My guess (not examined): the welded lattice (stated limit L1) carries the circulation of
  the panel into the centre, and in way A the centre end is a free tip.
- The panel moments of way C are 9 % to 47 % larger than those of way A at 5 to 20 deg.

## B14: the 1.9 mm sliver strip

`wake_core` of the solve (`delta_v`, `walree1999` §5.2): 1.0. The radius of a trailing segment of
the straight wake is `delta_v / 2` times the width `|c1 - c0|` of its wake ring, the smaller
width on a line that two strips of one part share (`straight_wake_core`, design 19.15, item 5
has no source). The width of the wake ring is the distance between the two trailing-edge corners
of the strip (`|c1 - c0|` of the straight wake). For the sliver the script gives 24.692 mm; its
span width is 1.9 mm. Captive at the trim pose, panels at 0 deg; the core from the reference
captive solve (the Warp result holds no core).

| Strip of `elevator` | role | y, m | span width, m | wake ring width, m | core radius, trailing segment 1, m | core radius, trailing segment 3, m | strip lift, N | N/m |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | neighbour | -0.162706 | 0.0366118 | 0.0370206 | 0.012346 | 0.0185103 | 1.11428 | 30.435 |
| 4 | sliver | -0.14345 | 0.0019 | 0.024692 | 0.012346 | 0.012346 | 0.0589332 | 31.018 |
| 5 | neighbour | -0.124688 | 0.035625 | 0.0360233 | 0.0180117 | 0.012346 | 1.14639 | 32.179 |
| 12 | neighbour | 0.124688 | 0.035625 | 0.0360233 | 0.012346 | 0.0180117 | 1.14639 | 32.179 |
| 13 | sliver | 0.14345 | 0.0019 | 0.024692 | 0.012346 | 0.012346 | 0.0589332 | 31.018 |
| 14 | neighbour | 0.162706 | 0.0366118 | 0.0370206 | 0.0185103 | 0.012346 | 1.11428 | 30.435 |

The core radius of the two trailing lines of each sliver is 12.3 mm, 6.5 times its span width
of 1.9 mm. The strip lift per width of the sliver (31.0 N/m) is between those of its two
neighbours (30.4 and 32.2 N/m).

## R-4: the step time

The method of `gate_time` of `scripts/plant_gate.py` (`docs/validation/plant_node.md`, section
2): the free flight from the trim in calm water, 50 warm steps, then 480 timed steps; the median
of each round; 3 rounds, T1 and T2 in turn, in one process. T1 is the run file. T2 is the craft
file with `full_band = 1`, the same sensor suite (two A121, one VN-300) and its own trim with the
pins and the tie of the run file. `Plant.step` is the step of the core of the plant node.

| Band | Call | dt, ms | steps per 50 ms | median, us (3 rounds) | range of the 3 medians, us | steps x median / 50 ms |
| --- | --- | --- | --- | --- | --- | --- |
| T1 | `sim.advance` | 5 | 10 | 1693.5 | 1688.9 to 1700.7 | 0.339 |
| T1 | `Plant.step` | 5 | 10 | 1709.3 | 1701.8 to 1720.8 | 0.342 |
| T2 | `sim.advance` | 2.5 | 20 | 2979.6 | 2965.5 to 2980.9 | 1.192 |
| T2 | `Plant.step` | 2.5 | 20 | 2993.3 | 2981.5 to 2996.0 | 1.197 |

An earlier run of the same script on the same source (b06ed330, 6 minutes before): T1
`sim.advance` 1665.4 us (ratio 0.333), T2 2918.3 us (ratio 1.167). The two runs differ by 1.7 %
and 2.1 %; the GPU is shared. In both runs the 20 steps of T2 take more than the 50 ms period.
The design has no target (O6).

The ratio is that of the step of the core only. The plant node adds the publication of each
step (0.19 ms per step for the MiniPOC, `docs/validation/plant_node.md:229-231`) and the
callbacks of the commands. With all costs, R-5 (T1, lockstep, the three processes, zenoh, the
trim controller) takes 4.19 s of wall time for 2000 steps: 2.10 ms per step, 21 ms of each 50 ms
period.

## R-5: the lockstep run, 10 s

The run of the 19-state run file is in `docs/validation/sifly_loop.md`, section 2.

`ros2 launch hs_plant loop.launch.py run:=vessels/sifly/plant.py mode:=lockstep` with the
stand-in and the trim controller (the gate `loop`), one epoch, 2000 steps of 5 ms. The trim
controller answers each state with the command of the trim (float32); it has no feedback. The
gate counts only the commands and the statuses with a stamp to step 2000 (the loop goes on in
the 2 s after it).

| Value | Result | Reference value (no pass rule) |
| --- | --- | --- |
| largest panel rate, `elevator_p` and `elevator_s` | 3.45e-8 rad/s (2.0e-6 deg/s), step 41 | 462 deg/s (L9) |
| largest shaft power `2 pi n Q` | 575.120 W, step 602 (575.119 W at step 0) | 5 kW (L6) |
| largest shaft acceleration | 1.78e-5 rev/s2, step 41 | 100 rev/s2 (L6) |
| commands with a stamp to step 2000 | 2239 | - |
| commands with the stamp of step 0 | 29 (28 with `answers_step` -1) | - |
| fallback commands (the mode of the firmware) | 72, the last with the stamp of step 40 | - |
| height at 10 s (trim 0.20 m) | 0.200233 m | - |
| pitch at 10 s (trim 1.35253 deg) | 1.35327 deg | - |
| wall time of the 10 s | 4.19 s (first step 4.9 s after the launch) | - |

- The rates: the published angles and speeds of the steps give two rules. The mean rate of a
  step is `(v_k - v_(k-1)) / dt`. The rate at the start of a step (the largest rate of the step
  for the law of `hs.FirstOrder`, `v_k = c + (v_(k-1) - c) exp(-dt / tau)`) is
  `(v_k - v_(k-1)) / (tau (1 - exp(-dt / tau)))`. The table gives the larger (the start rate);
  the mean rates are 3.06e-8 rad/s and 1.74e-5 rev/s2. No topic gives a rate: these are made
  after the run from the published values.
- The largest rates are at step 41, the first step on the float32 command: the change of the
  command is the float32 rounding of the trim values.
- The power: no topic gives the torque. After the run a new process loads the run file and
  calls `sim.propulsion.propeller_loads` (the function of the simulator) with the true body
  velocity and the published shaft speed of each step.
- The commands, from the rules of `hydrosandbox.plant.standin` (module docstring): the stand-in
  sends one command after each record of the plant and one after each setpoint. The stamp of a
  command is the time of the record in the fallback, else the time of the state that its
  setpoint answers. While the plant waits at step 0 for its first command, it sends the record
  of step 0 again, and the stand-in answers each one. The count of commands at each stamp step
  (`commands_per_step` of the gate):
  - step 0: 29 (28 records of step 0 before the first setpoint, then the setpoint of step 0);
  - steps 1 to 39: 42 (one for each record; one more at steps 10, 20 and 30 for the setpoint);
  - step 40: 12 (the record of step 40 in the fallback, the fifth fresh setpoint, then the
    records 41 to 50 with the stamp of the setpoint of step 40);
  - steps 50 to 2000, each 10 steps: 11 (the setpoint, then the next 10 records), 196 times.

  The sum is 29 + 42 + 12 + 2156 = 2239, the measured count. The cut at the stamp of step 2000
  keeps the 10 commands of the records 2001 to 2010; the commands of the steps 0 to 2000 are
  2229.
- The fallback: the stand-in leaves the fallback after 5 fresh setpoints in a row
  (`RECOVER_COUNT`, the firmware rule): the setpoint of step 40. In the fallback the stand-in
  sends the command of the trim (float64); out of it, the float32 values of the trim
  controller. No message gives the mode of each command, so the gate counts as fallback
  commands those with the values of the first command (sent with no setpoint): 72 = 29 + 42 +
  1. A stated limit of the gate: a controller that sends values equal to those of the trim
  (exact in float32) makes this count too large. The status `mode` on `/diagnostics` was
  "fallback" from step 0 and "setpoints used" from its message at step 40. The stale limit
  of this run (commit 2ab7d3f4) was 50 ms, one controller period. `Run.stale_periods` (default
  2) is built by the controller plan, task 2: the limit of the run file is now 100 ms. The
  numbers of this section stay of commit 2ab7d3f4, 16 states.
- The message of commit 9d2303fe says "1 fallback": that was the count of the commands with
  `answers_step` -1 and with no cut. The values of this section replace it.
- Other runs on the same code of the simulator gave the same truth values (height
  0.20023307232353757 m, pitch 1.35326613070038 deg at 10 s) and the same largest values. With
  the same cut: 2213 and 2212 commands, 46 and 45 fallback commands. The run of 2212 measured 2
  commands at step 0 (1 record of step 0 before the first setpoint, then the setpoint); the run
  of 2213 did not measure the commands at step 0. The count of records of step 0 before the
  first setpoint changes from run to run (1 and 28, measured), and from 2212 to 2239 the two
  counts change by the same 27. The difference of 1 command and 1 fallback command between the
  runs of 2213 and 2212 is the value that one more record of step 0 gives by the sum above, but
  no run measured it: that difference is not explained.
- After each run: no process of `ros2`, `hs_plant`, the stand-in, the trim controller or the
  zenoh router was left, and the GPU free memory was back at its value before the run (11704
  MiB before, 11700 MiB after the last run, other sessions included).

## R-6: the side force of the mast

Captive at the trim pose (pitch 1.35253 deg, height 0.20 m, the panel angles of the trim), U 6
m/s. Sideslip `beta`: the onset turned by `beta` about +z, sway `U sin(beta)` (positive: the body
moves to starboard), no earth vertical velocity.

| Case | sway, m/s | mast lattice F_y, N | mast viscous F_y, N | mast F_y, N | mast yaw moment about the CG, N m | F_y of all lifting parts and pods, N |
| --- | --- | --- | --- | --- | --- | --- |
| trim | 0 | 5.9e-6 | 0 | 5.9e-6 | -2.1e-6 | 7.3e-6 |
| sideslip 5 deg | 0.522934 | -382.876 | -1.672 | -384.548 | 134.682 | -390.863 |

The mast foot is a free tip at the pod axis (L4, open point O8): no source for the tip loss
there.

## The baseline craft `file_sifly`

- `tests/baseline/crafts.py`: `file_sifly` (`_loaded("vessels/sifly/sifly.py")`: the solve of
  the file with no drag tables, no store), height 0.20 m, `MOVED`: `elevator_p` 0.1 rad,
  `elevator_s` -0.07 rad; no trim case. `adapter.SHAFT_OF` maps the propeller `shaft` to `shaft`.
- `pixi run python -m tests.baseline.record --add --craft file_sifly` (a dry run first): changed
  0, new 573, gone 0 (appendages 6, bends 14, captive 82, describe 141, ids 8, layout 39,
  loft_default 18, mesh 154, plan 18, points 18, shape 63, sim 12). The section of
  `tests/baseline/rulings.md` records it.
- `pixi run test tests/baseline/test_typed_crafts.py` (the default marks): 53.6 s wall (23
  passed) before, 51.8 s (24 passed) after; the test of `file_sifly` takes 5.2 s in a worker. The
  tests run in parallel, so the wall time did not grow.
- `tests/definition/test_typed_shape.py` also runs on `file_sifly` (it is not in `FILE_CRAFTS`:
  its parts are typed sections): 4 tests.

## The stated limits (design section 6)

| # | Stated limit | Number in this record |
| --- | --- | --- |
| L1 | Way C: small-angle boundary condition; the panel corners and wake start do not move; the joint stays welded | R-3 (C against A) |
| L2 | Closed: the board is a hull and the craft takes off and touches down. The limits that stay: no wave drag and no bow wave of the board, the strip method below `C_v` 1, no air under a level touch, no delay of the foil lift below 1 m/s | "From rest to flight and back" |
| L3 | No wing-body interference at the pod | none |
| L4 | Tip loss at the mast foot (to the pod axis, no source) | R-6 |
| L5 | No pod lift or moment | none |
| L6 | The shaft ramp, the power limit and the torque limit are in the model ("The motor limits" below). Not modelled: the inertia of the shaft, the torque reaction in roll | R-5 |
| L7 | Wake fraction 0 (no source) | none |
| L8 | Trim in straight flight only | none |
| L9 | Servo: first order, tau 0.02 s, no rate limit; a step above about 9.2 deg gives a first rate above 462 deg/s | R-5 |
| L10 | Closed: `Run.stale_periods` = 2 is built (controller plan, task 2); the limit is 100 ms at 50 ms | R-5 states the 50 ms limit of commit 2ab7d3f4 |
| L11 | No cavitation. No ventilation in this record: `Solve.ventilation` is `"off"` by default, and its load law has no test for a 16 % section | none |
| L12 | The drawn elevator details (centre quarter chord 7 mm aft, tip caps, servo bulge, the gap) are not modelled (design 7.1) | B14 (the sliver) |
| L13 | B-series at its own Reynolds number; no correction for the blade Re of about 6e5 | none |
| L14 | Panel hinge moment from the potential lattice only | R-3 (the panel moments) |

## The values with the status "assumed" or "no origin" (design section 10)

Status words of the design (Q3): "assumed" (the source says that the value is not measured),
"no origin" (the source gives no origin). The source is a line of S2 `P/` (fcs-sandbox2
e19fdcbf). The values measured on the scan, from the owner's CAD and measured by the owner are
in design section 10.

| Value | Used value | Source | Status |
| --- | --- | --- | --- |
| Main foil section E837 | `e837.dat` | `cad/wings.py:64-66`, assets README:12 | assumed |
| Mast to the pod axis | foot z 0.769 m | `definition.py:174-187` | assumed |
| Pod stations, nose | design 5.4.2 | `definition.py:123-171` | no origin |
| Elevator travel | +-20 deg | `definition.py:65` | assumed |
| Servo tau | 0.02 s | `definition.py:67` | assumed |
| P/D | 1.4 | `definition.py:103` | assumed |
| AE/A0 | 0.50 | `definition.py:103` | assumed |
| B-series as the propeller | design 9.2 | `definition.py:98-103` | assumed |
| Wake fraction | 0 | - | no origin |
| Shaft limits | 0 to 90 rev/s | `definition.py:113` | assumed |
| ESC tau | 0.1 s | `definition.py:120` | assumed |
| Shaft ramp | 100 rev/s2 | `definition.py:121` | assumed |
| Motor power, taken at the shaft | 5 kW | `definition.py:117` | assumed |
| Motor torque | 11.6 N m | `definition.py:104-110` | calculated from the motor current, not measured |
| Platform mass | 30 kg | `definition.py:22` | assumed |
| Platform inertia | diag(2.461, 7.331, 6.164) kg m2 | `definition.py:26` | no origin |
| Ballast | 7 kg at (0.7, 0, -0.1471) m | `definition.py:30-31` | assumed |
| VN300 mount | (-0.1515, 0, -0.06355) m | `definition.py:51-59` | assumed |
| A121 mounts | (0, -+0.15, 0) m, beam down | `definition.py:51-59` | assumed |
| A121 settings | MiniPOC values, `start_m` 0.10 m (ruling PR4) | `vessels/minipoc/plant.py` | no origin |
| Water density | 1025 kg/m3 | the hs3 default (S2 has the same value, B4) | no origin |

## From rest to flight and back

Date: 2026-12-25. Design: `docs/superpowers/specs/2026-12-24-sifly-take-off-design.md` (its checks T1
to T9). Branch `sifly-take-off`. Machine: a laptop (i9-12900H, RTX A2000 8 GB).

- The board is an `hs.Hull` that ends at x -0.71 m, where the flat bottom ends. `hs hull
  vessels/sifly/sifly.py --kept <store>` makes its tables (86.2 l, 77 s).
- The solve is `full_band=2`: 5 ms, 1.0 to 11.2 m/s, a straight wake below 1.0 m/s
  (`hydrosandbox.sim.low_speed`). `make-tables` makes its drag tables as for T1. The run file
  `plant.py` keeps T1.
- `sim.rest_state` starts at the float: height -52.3 mm, pitch -2.19 deg.

| Check | Pass value | Result |
| --- | --- | --- |
| T1: flight of `plant.py`, 60 steps, dry board | bit-equal | pass |
| T2: change of the foil model at 0.7, 1.0 and 1.5 m/s; time to 4.2 m/s, height, pitch | reported | 2.202 s, 34.2 mm, 5.00 deg; 2.202 s, 33.4 mm, 4.98 deg; 2.201 s, 31.8 mm, 4.91 deg |
| T3: load jump at the change | below 1 % of the weight | pass: up 0.08 % in the first 2 steps and 0.11 % after 20; down 0.01 % and 0.04 % |
| T4: board tables against the mesh, float | 2 mm, 0.3 deg | pass: +0.34 mm, +0.09 deg |
| T4: full craft, 10 s, no thrust | finite | pass: height and pitch stay within 0.001 mm and 0.0001 deg |
| T5: contact at 5 ms against 0.25 ms | reported | below |
| T6: flat plate; tow of the board | reported | below |
| T7: 5 ms against 2.5 ms, time to 4.2 m/s | 5 % | pass: 2.202 against 2.202 s (0.03 %). At that time the height is 33.4 against 27.0 mm |
| T8, T9: flights with the FS2 controller | described; finite | below |

T2, T3 and T7 have no controller: the shaft command goes up at 20 rev/s2 to 50 rev/s and the
elevators stay at 0. T2 gives almost one result, so the speed of the change is not important here.

**T8 and T9, the flights** (`scripts/sifly_take_off.py`). The controller is the strategy `takeoff` of
FS2 d9ceb307 with no change. It reads the true state. In the sea cases: JONSWAP, Hs 0.10 m, Tp 3 s,
from ahead.

| Case | Handover to the MPC, s after the start | Speed, m/s | Height, m | Largest pitch before, deg | Largest height, m | Height later, m |
| --- | --- | --- | --- | --- | --- | --- |
| calm, FS2 plant (d9ceb307) | 2.30 | 4.68 | 0.112 | 7.5 | 0.272 | not given |
| calm, HS | 2.35 | 4.96 | 0.105 | 6.6 | 0.257 | 0.195 to 0.200 |
| sea, seed 1, HS | 2.41 | 5.26 | 0.114 | 6.4 | 0.256 | 0.168 to 0.231 |
| sea, seed 2, HS | 2.35 | 4.91 | 0.109 | 7.0 | 0.259 | 0.161 to 0.238 |

The board does not touch the water after the handover. "Later" is from 5 s after the start.

At 10 s of the case, at 6 m/s and 0.20 m, the shaft and elevator commands go to 0:

| Case | First touch, s | Speed there, m/s | Pitch there, deg | Largest lift of the board, mean of 4 steps, N | Deepest, mm | Below 1 m/s, s |
| --- | --- | --- | --- | --- | --- | --- |
| calm | 0.38 | 5.63 | -5.9 | 322 | 74 | 2.96 |
| sea, seed 1 | 0.39 | 5.62 | -6.3 | 347 | 95 | 2.92 |

With no elevator command the bow goes down 6 deg before the touch. The board then comes level again
and slows down. In calm water it ends at the float (-53 mm, -2.2 deg). FS2 has no landing law, so
this is not a landing procedure.

**The ROS loop.** `ros/scripts/vessel_loop_gate.py first-loop --vessel sifly_take_off --settle 10
--seconds 5 --set tuning.takeoff.arm=1@1` flies the calm case with the FS2 controller node, in
lockstep (run file `vessels/sifly/plant_take_off.py`; FS2 branch `sifly-takeoff-hs`, where the HS plant
flies the strategy `takeoff`). It holds: 301 of 301 commands, no tick with no command, height 0.1997 to
0.2000 m from 10 to 15 s. The handover is at 4.93 m/s and 0.103 m, largest pitch 6.6 deg, largest
height 0.256 m. It is one controller period (0.05 s) later than in the table, because the arm command
goes to the node on another path. The loop takes 1.12 s for 1 s of flight.

**T5, contact.** The largest mean over 20 ms, 8 places of the first touch in a step. *2026-12-31: these values are from
before the new body update of a wet step; `hull.md` section 15.1 has the new ones.*

| Down, m/s | Trim, deg | Forward, m/s | Error at 5 ms, mean (range) |
| --- | --- | --- | --- |
| 0.25 / 0.5 / 1 | 0 | 0 | +8 % (-6 to +39) / +8 % (-1 to +35) / +10 % (-1 to +29) |
| 0.5 | 0 | 4.5 | +12 % (+2 to +42) |
| 0.5 | -2 | 4.5 | +6 % (+2 to +11) |
| 0.5 / 1 | 3 | 4.5 | +0.4 % (-2 to +3) / +5 % (+3 to +8) |
| 0.5 | 2, heel 8 | 4.5 | +4 % (+1 to +7) |
| 0.5 | 5 | 3 | -3 % (-7 to 0) |

A level touch can be 42 % too hard. Do not use the peak of a level touch.

**T6, flat plate.** HS lift divided by the lift of `savitsky1964` eq. 15: 1.09 to 1.33 at `C_v` 0.6,
1.05 to 1.19 at 1, 0.97 to 1.12 at 1.5, 0.91 to 1.10 at 2, 0.83 to 1.02 at 3, 0.79 to 0.92 at 4.

**T6, tow.** The board alone, 37 kg (`scripts/validate_hull.py`, vessel `sifly`, check `tow`):

| Speed, m/s | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | --- | --- | --- | --- | --- | --- |
| Trim, deg | -0.7 | 0.1 | 1.5 | 2.9 | 3.4 | 3.6, or 3.8 planing |
| Drag, N | 10 | 39 | 86 | 119 | 134 | 143, or 62 planing |

- The drag is the highest of the methods that the design compares (FS2 39 N, `savitsky1964` 36 N at
  3 m/s). None of these is a measurement of this board.
- `lahlou2019` towed four surfboards: 20 to 35 N at 3.3 m/s (read from a chart). The mass of the
  boards is not in the parts that were read, so the two sizes cannot be compared.
- The shape is different: the trim of the surfboards has its maximum, about 8.5 deg, at 1.5 m/s and
  then goes down. HS has no such maximum: the strip method has no bow wave.
- In a take-off the foils lift the board before 4 m/s, so this drag acts for a short time only. HS is
  0.05 s later than FS2.

**Time of a step**: 23.6 ms at 1 m/s and 3.9 ms at 6 m/s (design, section 3): the wake must be
long enough for 1 m/s, so it has more rows. This solve is not for real time below about 4 m/s.

## The motor limits

Date: 2026-12-30. The propeller has `power_limit_w=5000` and `torque_limit_nm=11.592`, and the
actuator `esc` has `rate_limit=100` (rev/s2). The runs use the plant of `plant_take_off.py`.

- **The take-off does not change.** The cases `calm` and `sea1` of the section above give the same
  tables with and without the ramp and the power limit. The shaft asks for 2.2 kW and 7.5 N m at most, so
  the torque limit does not act. The command goes up slower than the ramp.
- **Full throttle changes much.** From the level trim at 6 m/s, the shaft command goes to 90 rev/s and the
  elevators stay:

| Time, s | No limits: speed, m/s | Power, kW | Ramp and power: speed, m/s | Torque, N m | All limits: speed, m/s | Power, kW | Torque, N m |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.10 | 6.82 | 8.5 | 6.16 | 6.3 | 6.16 | 1.9 | 6.3 |
| 0.30 | 9.94 | 12.9 | 7.32 | 12.5 | 7.26 | 4.5 | 11.6 |
| 0.50 | 11.76 | 8.9 | 8.45 | 12.0 | 8.30 | 4.7 | 11.6 |

- **The torque limit acts first, then the power limit.** They meet at 68.6 rev/s, here near 9 m/s.
- **The trims do not change** (10 and 11 m/s compared, same shaft speed). The trim and `linearize` do not
  apply the limits. A trim that needs more than the motor gives gets a health line, and a flight does not
  hold it.

## What has no source

- The 1.0 m/s of the change of the foil model and its factor 0.8 for the way down (T2 moves the first).
- A pass band for any row of R-2 to R-6, B14 and the way C against way A table (O1).
- The welded lattice at large relative angle, and the size of the small-angle error (design
  8.5); R-3 measures the difference to way A, which has its own limits (free tips at the joint).
- The panel hinge moment from the potential lattice only (L14), and the rate term ahead of the
  pivot (design 8.5).
- The settle rule of the march of the panel moments (design 19.32: its numbers have no source).
- The smaller width on a shared trailing line of the wake core (design 19.15, item 5).
- `SLIVER_WIDTH_M` 0.005 m of the report script (a strip narrower than this is a sliver): a plain
  value of the script.
- The A121 `start_m` 0.10 m (ruling PR4); the settings of the run file with "no source" in their
  comments; the gate constants of `ros/scripts/loop_gate.py` (waits, queue depths).
- The 5 deg sideslip of R-6 is the case of the design (R-6), not a load case with a source.

## Results that need a look

1. **The centre end strip of way A changes its sign at +-20 deg.** The lift per width of the
   centre end strip (|y| 0.13045 m, 17.4 mm wide) next to the turned panel foil is +34.4 N/m at
   +10 deg and -77.2 N/m at +20 deg; -31.1 N/m at -10 deg and +68.4 N/m at -20 deg. The panel
   root strip has the sign of the panel angle in all rows (+1056 N/m at +20 deg). My guess (not
   examined): in way A the panel foil turns its lattice, so its root side edge moves up ahead of
   the joint and down behind it, close to the collocation points of the centre end (the two
   strips are 9.5 mm and 17.4 mm wide). Nothing was tuned.
2. **The two-step panel moments of E-1 have the other sign than the settled panel moments.** At
   +10 deg the second seam step of a new state gives -0.807 N m; the settled march of R-3 gives
   +0.456 N m. At -20 deg: +1.137 N m against -0.898 N m. The two-step values of the two engines
   differ by 8.8e-6 at most (E-1 band 2e-4); but the two-step value is a start value, not a
   panel load. The code: both engines set the panel rate to 0 in the two steps (step 1 has no
   state before it, `solver/reference/step.py:1095`, `solver/device/geometry.py:306`; at step 2
   the angle is that of step 1, `step.py:1101` with `:1262`, `geometry.py:312`), and the panel
   moment of `flap_moments` holds the ring force of `rho dGamma/dt` (`solver/reference/loads.py:328`,
   `:409`). So the second step holds the start change of the circulation and no rate term; the
   settled march holds neither (dGamma/dt goes to 0). The split of the two-step moment into
   these terms was not measured.
3. **The settled lattice lift of the elevator is lower than the captive lattice lift in each
   row**: by 3.67 to 3.98 N in way C at 0 to 10 deg (3.84 N at 0 deg, 21 %), 2.23 and 5.31 N at
   +20 and -20 deg; by 2.44 to 2.99 N in way A at 0 to 10 deg, 1.84 and 3.50 N at +-20 deg. The captive case has the straight wake; the settled march has the free wake. The
   panel moments of R-3 come from the march, the other values from the captive case. The cause
   was not examined.
4. **The wake core of the sliver is 6.5 times its span width** (B14): the core takes the width
   `|c1 - c0|` of the wake ring, 24.692 mm for the sliver against its span width of 1.9 mm. This
   is the rule of design 19.15 applied as written; the design text of B14 compares the core with
   the 1.9 mm span width. Why the trailing-edge corners of the sliver are 24.7 mm apart was not
   examined.
5. **The count of records of step 0 before the first setpoint changes from run to run** (R-5:
   1 and 28 in two runs on the same code). The counts of commands and of fallback commands
   change with it. The truth values do not change. The cause was not examined.
6. **T2 takes more than the 50 ms period** for its 20 steps (ratio 1.17 to 1.20 in two runs).
   No target exists (O6).

## Whole tier

Whole tier on d4b52e2e (2026-12-16, one run): `lint` clean; `typecheck` and `typecheck-ros` 0 errors; `test-all` 4510 passed, 1 skipped, 24 xfailed, 0 failed (883 s); the `plant_run` tests with `HS_STORE` and `HS_STORE_SIFLY` 7 passed; `test-studio` 257 passed; `test-ros` 49 passed; `test-reference` 19 passed (1017 s; it holds the reference flight keys of the baseline and the two panel marches). The page tiers did not run (no page code changed).
