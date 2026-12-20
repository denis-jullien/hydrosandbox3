# The checks of the MiniPOC loop

Design: `docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-20-minipoc-loop.md`. Each section holds the results of one step
of the plan. Each number comes from the JSON file that the section names.

What was flown: the FS2 controller node flew the HS MiniPOC plant in straight flight at 6 m/s in
calm water, with `lqi` and `tracking` in lockstep, and with `lqi` in real time; and, with
`lqi` in real time, one height step (0.20 to 0.25 m) and one speed step (6 to 7 m/s). Turns,
8 m/s, the lateral dynamics and waves were not flown, so this document does not validate them.

## 1. The before set

Task 0 records the lockstep gates of the SiFly in the direct loop before any code change. Later
tasks fly the same two gates again. The true states and the commands of epoch 1 must stay bit
equal. That proves the SiFly did not change.

Code:
- HS: `9fd4399c` (the worktree head `2a84adb2` adds only the plan document).
- FS2: `a075c099` (branch `hs3-contract`). FS2 tier record on file for a075c099: "test apps 440
  passed 11 skipped". Task 0 did not run it again.

Setup: the setup of `live_desk.md` 7. Run file `vessels/sifly/plant.py`, store
`~/claude-scratch/2026-12-16/sifly/store`, calm water, trim height 0.20 m. One run at a time.

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 \
HS_STORE=~/claude-scratch/2026-12-16/sifly/store \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/sifly_loop_gate.py first-loop --loop direct \
  --settle 5 --seconds 60 --strategy <tracking|lqi> \
  --folder ~/claude-scratch/2026-12-20/minipoc-loop/before/lock_<strategy> --label lock_<strategy>
```

Result files (they hold the true states, the commands and the digests):
- `~/claude-scratch/2026-12-20/minipoc-loop/before/lock_tracking/first_loop_lock_tracking.json`
- `~/claude-scratch/2026-12-20/minipoc-loop/before/lock_lqi/first_loop_lock_lqi.json`

Span: the controller instants from 5 s to 65 s (12 windows of 5 s). Heights and pitches are the
extremes over the span.

| Label | Strategy | Holds | Height, m (min, max) | Largest height offset, m | Pitch, deg (min, max) | Largest pitch offset from mean / from trim, deg | Ticks / commands of epoch 1 | Wall s per sim s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `lock_tracking` | tracking | true | 0.199226, 0.200000 | 0.00077 | 1.35253, 1.35648 | 0.0029 / 0.0040 | 1301 / 1301 | 0.493 |
| `lock_lqi` | lqi | true | 0.200000, 0.200001 | 0.000001 | 1.35385, 1.35386 | 0.0000 / 0.0013 | 1301 / 1301 | 0.400 |

Checks:
- Both runs match `live_desk.md` 7.1: the same ticks (1301), the same commands (1301), the same
  heights and the same pitch range. The `lock_tracking` and `lock_lqi` rows there give the same
  numbers.
- `holds` is true. No true state is missing (13000 steps). Each instant has one tick and one
  command, 0 tick copies. `tracking`: source `plan` and status 0 for each tick, 0 not accepted,
  solve time 3.13 to 6.69 ms, median 4.39 ms. `lqi`: source "" and status 0 for each tick.
- The files also count copies of messages (tracking: 11 true-state copies and 10 command copies;
  lqi: 1 and 2). The gate script accepts them. `live_desk.md` 7.1 does not list them.
- Node log: 0 errors and 0 warnings in both runs.
- Wall time of the gate: 58.3 s (tracking), 38.1 s (lqi).

## 2. Setup of the flights (Task 10)

Code:
- HS: worktree branch `minipoc-loop`, head `234a9e63`.
- FS2: branch `hs3-contract`, head `950e8d24`.
- Both sides built with `pixi run -e ros build-ros` before the flights.

Stores:
- MiniPOC: `HS_STORE=~/claude-scratch/2026-12-15/ros-node/store`.
- SiFly: `HS_STORE=~/claude-scratch/2026-12-16/sifly/store` (`HS_STORE_SIFLY`).

Run files: `vessels/minipoc/plant.py` (trim 6 m/s, pitch 0, flaps free and tied, yaw 0, HS
origin 0.065 m, so the FS2 origin is 0.20 m above calm water; controller period 0.05 s;
`controller_point_m` (0.85, 0, -0.135) m) and `vessels/sifly/plant.py`.

Command of each flight (one flight at a time; script
`~/claude-scratch/2026-12-20/minipoc-loop/runs/flight.sh`):

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 HS_STORE=<store> \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/vessel_loop_gate.py <first-loop|realtime> \
  --vessel <minipoc|sifly> --loop direct --strategy <lqi|tracking> \
  [--settle 5] --seconds 60 [--set NAME=VALUE@T] \
  --folder ~/claude-scratch/2026-12-20/minipoc-loop/runs/<label> --label <label>
```

The results are under `~/claude-scratch/2026-12-20/minipoc-loop/runs/<label>/`. Before each
flight and after it, no router, plant or controller node ran. GPU memory before each flight:
1068 MiB used, 14780 MiB free (no other program held GPU memory).

The flights flew HS `234a9e63`, except `mp_lqi_C` and `sf_lqi_C` (HS `fd2f6a22`, after the
repair of the gate, below). After the flights, item 7 found a fault of the import and repaired
it in `src/hydrosandbox/plant/run.py` (section 7): the repair moves one import into a function
and changes no value. The flights were not flown again for that repair.

Heights: "FS2 origin" is the height of the controller point (`Run.controller_point_m`) above calm
water. "Hull bottom" is the height of the HS body origin, which is on the base line of the hull.
The band is `BAND_M` 0.05 m (no source) about the trim height 0.20 m of the FS2 origin.

## 3. Lockstep flights (spec 5.6 items 1 and 2)

Calm water, 60 s after a settle of 5 s. Span: the controller instants from 5 s to 65 s.

| | `mp_lqi_A` | `mp_lqi_B` | `mp_lqi_C` | `mp_tracking` |
| --- | --- | --- | --- | --- |
| HS head | 234a9e63 | 234a9e63 | fd2f6a22 (gate repaired) | 234a9e63 |
| Strategy | lqi | lqi | lqi | tracking |
| Gate verdict | holds False (gate defect) | holds False (gate defect) | holds True | holds True |
| Flight verdict (band and pitch) | pass | pass | pass | pass |
| FS2 origin height, m (min, max) | 0.19999989, 0.20000093 | 0.19999989, 0.20000093 | 0.19999989, 0.20000093 | 0.19999999, 0.20033873 |
| Largest offset from 0.20 m | 9.3e-7 m | 9.3e-7 m | 9.3e-7 m | 3.39e-4 m |
| Hull bottom height, m (min, max) | 0.06499984, 0.06500054 | 0.06499984, 0.06500054 | 0.06499984, 0.06500054 | 0.10798920, 0.10802173 |
| Pitch, deg (min, max) | -3.5e-6, +2.6e-5 | -3.5e-6, +2.6e-5 | -3.5e-6, +2.6e-5 | -2.8896, -2.8648 |
| Ticks / commands of epoch 1 | 1301 / 1301 | 1301 / 1301 | 1301 / 1301 | 1301 / 1301 |
| True states of epoch 1 | 13000 (step 0 missing) | 13000 (step 0 missing) | 13001 (1 copy of step 0) | 13001 |
| Tick sources / statuses | "" 1301 / 0 | "" 1301 / 0 | "" 1301 / 0 | plan 1301 / 0 |
| Solve time, ms (min, max, median) | 0 | 0 | 0 | 7.59, 16.28, 13.55 |
| "command refused" lines | 1 | 1 | 1 | 1 |
| Node log errors / warnings | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Node start to document, s | 9.34 | 9.32 | 9.58 | 47.22 |
| Document id | fe4d999fb799c6a4 | fe4d999fb799c6a4 | fe4d999fb799c6a4 | 25d0a861a43d785f |

Results: `runs/mp_lqi_A/first_loop_mp_lqi_A.json`, `runs/mp_lqi_B/first_loop_mp_lqi_B.json`,
`runs/mp_lqi_C/first_loop_mp_lqi_C.json`, `runs/mp_tracking/first_loop_mp_tracking.json`. The document ids are the ids of the HS plans of
FS2 Task 8 (`inspection minipoc <strategy> --hs`), so the node flew the plans on the model of the
HS craft.

Checks:
- The craft stays foilborne and the FS2 origin stays in the band with each strategy.
- The refused line of each flight is `command refused (old epoch): epoch 0, answers step 20`. It
  comes at the reset: an answer of epoch 0 after the reset. The SiFly "before" set (section 1)
  has the same line. Epoch 1 has 0 refused commands.
- `holds` is False for `mp_lqi_A` and `mp_lqi_B` (HS `234a9e63`). The flight passes. The cause is the gate: it has
  no true state of step 0 of epoch 1. The command and the tick of step 0 are in the file, so
  the node received that true state. The plant publishes the true state of step 0 of the new
  epoch before it answers the reset service (`hs_plant/plant_node.py`, `_on_reset`). The probe
  reads messages while it waits for the answer (`loop_gate.Probe.reset`). The gate takes the
  start of epoch 1 in each list after the reset call (`vessel_loop_gate.py`,
  `gate_direct_first_loop`). So a true state that comes during the call is not read. With
  `tracking` the plant sends step 0 again while the first solve runs (34 copies), so the gate
  reads it. This cause comes from the code and the counts; no raw message of `first-loop` is
  kept. Repair (HS `fd2f6a22`): the gate takes the marks before the reset call
  (`_mark_and_reset`, the order of the realtime paths). The results keep epoch 1 only, so the
  messages of epoch 0 after the marks are left out. A unit test fails before the repair
  (`assert [] == [0]`) and passes after it.
- Proof flight `mp_lqi_C` (`flight.sh minipoc first-loop mp_lqi_C --strategy lqi --settle 5
  --seconds 60`, HS `fd2f6a22`): `holds` True, `missing_truth_steps` [], 13001 true states of
  epoch 1. The check by step against `mp_lqi_A` (`tmp/task10_compare_by_step.py`): the 13000
  common true states and the 1301 commands are bit equal; only `mp_lqi_C` has step 0. The one
  copy is the record of step 0 that the plant sends again while it waits at step 0
  (`plant_node.py`, module docstring); the gate keeps the first.
- Same inputs, same record (item 2): `compare mp_lqi_A mp_lqi_B --vessel minipoc`
  (`runs/cmp_mp_lqi_AB.out`): the true states (13000 and 13000) and the commands (1301 and
  1301) are bit equal; the largest difference of each field is 0.0. A check by step
  (`tmp/task10_compare_by_step.py`) gives the same result. Both files lack the same row.

`tracking` starts off its design point. The run-file trim has pitch 0. The design trim of
`tracking` on the HS model has pitch -0.0485784 rad (-2.783 deg). In the first second the pitch
goes from 0 to -2.642 deg (pitch rate down to -6.772 deg/s) and the flap commands go from -3.941
to -0.35 deg. The pitch then settles at -2.890 deg (0.107 deg below the design pitch). The FS2
origin stays at 0.200 to 0.202 m. The hull bottom goes up from 0.065 m to 0.108 m.
`pitch_within_band_of_trim` is False because of this start; the pitch band of the verdict is
about the mean.

Slow drift (no verdict): with `tracking`, the yaw goes to +0.192 deg in 65 s (yaw rate +0.003
deg/s) and the lateral position (east, NED) to +0.754 m. With `lqi` the yaw is -0.004 deg and
the lateral position -0.027 m.

## 4. Real-time flights (spec 5.6 items 3 and 4)

Real time, calm water, `lqi`, 60 s. During these flights no other command ran on the machine.
"Late steps" are steps of the plant later than their time (`loop_gate._realtime_result`).

| | `mp_rt_lqi` | `mp_rt_height` | `mp_rt_speed` |
| --- | --- | --- | --- |
| Set | none | `height=0.25@20` | `speed=7.0@20` |
| Gate verdict | in_flight True | in_flight True; sets_done True | in_flight True; sets_done True |
| End | sim time 60.49 s | sim time 60.475 s | sim time 60.49 s |
| Late steps | 0 of 12078 | 0 of 12075 | 1 of 12078 (at 19.295 s) |
| Step time, ms (mean, worst) | 3.426, 3.995 | 3.427, 3.940 | 3.234, 4.727 |
| Publication time, ms (mean, worst) | 0.206, 0.468 | 0.200, 0.508 | 0.206, 0.702 |
| FS2 origin height, 5 s to the end, m (min, max) | 0.19999990, 0.20000092 | see the table of the step | 0.19863, 0.20510 |
| Left the band | never | at 20.75 s (no meaning: see below) | never |
| Largest interval between two commands at the probe | 52.78 ms | 51.27 ms | 52.06 ms |
| Intervals above 50 ms / above 100 ms | 589 / 0 | 613 / 0 | 581 / 0 |
| Refused lines; node log errors / warnings | 0; 0 / 0 | 0; 0 / 0 | 0; 0 / 0 |

Results: `runs/mp_rt_lqi/realtime_mp_rt_lqi.json`, `runs/mp_rt_height/realtime_mp_rt_height.json`,
`runs/mp_rt_speed/realtime_mp_rt_speed.json` (raw files beside them). The windows of the steps
come from the raw files (`tmp/task10_raw_windows.py`; output `runs/mp_rt_height.windows.txt` and
`runs/mp_rt_speed.windows.txt`). In `mp_rt_lqi` the plant used 0.80 CPUs and 776 MiB of GPU
memory, the controller 0.094 CPUs. The plant health lines were at level 1 only
(viscous_setting, drag_table_low_confidence, drag_table_open_sweep, wave_part_unsteady, and one
radar_acquiring message).

The sets: the FS2 node declares `height` (-0.5 to 1.0 m) and `speed` (0.0 to 15.0 m/s) as DOUBLE
parameters and reads them at each tick (FS2 `fcs_apps/ros/controller.py`, lines 118-125 and
316; `compositions/minipoc.py`, lines 212-221). `lqi` uses both ("Setpoints unused by lqi:
roll"). Each set was sent at sim time 20.0 s, answered and successful. The step sizes have no
source. There is no pass limit.

Height step, 0.20 to 0.25 m at 20 s (true state):

| Window, s | FS2 origin height, m (min / max / mean) | Hull bottom, m (mean) | Pitch, deg (min / max) |
| --- | --- | --- | --- |
| 15-20 | 0.20000 / 0.20000 / 0.20000 | 0.06500 | 0.00000 / 0.00000 |
| 20-25 | 0.20000 / 0.26073 / 0.24991 | 0.11408 | -0.01175 / +0.33932 |
| 25-30 | 0.25000 / 0.25027 / 0.25004 | 0.11499 | +0.00149 / +0.00575 |
| 30-35 | 0.25000 / 0.25000 / 0.25000 | 0.11499 | +0.00024 / +0.00147 |
| 35-65 | 0.25000 / 0.25000 / 0.25000 | 0.11500 | +0.00023 at most |

The FS2 origin is first at 0.245 m (90 % of the step) at 20.65 s, has its peak 0.26073 m at
21.40 s, and is in 0.25 +- 0.0025 m after 23.15 s. The surge stays 5.989 to 6.035 m/s. The new
height 0.25 m is the trim height plus `BAND_M`, so the band verdict of this flight has no
meaning; it is not a pass or a fail.

Speed step, 6.0 to 7.0 m/s at 20 s (surge, true state):

| Window, s | Surge, m/s (min / max / mean) | FS2 origin height, m (min / max) | Pitch, deg (min / max) |
| --- | --- | --- | --- |
| 15-20 | 6.00000 / 6.00000 / 6.00000 | 0.20000 / 0.20000 | 0.00000 / 0.00000 |
| 20-25 | 6.00000 / 7.15748 / 6.97113 | 0.19863 / 0.20510 | -0.06365 / +0.33355 |
| 25-30 | 7.00020 / 7.01871 / 7.00424 | 0.19975 / 0.19999 | -0.01241 / -0.00260 |
| 30-35 | 7.00000 / 7.00019 / 7.00004 | 0.19999 / 0.20000 | -0.00256 / -0.00060 |
| 35-65 | 7.00000 / 7.00000 / 7.00000 | 0.20000 / 0.20000 | -0.00059 at most |

The surge is first at 6.9 m/s at 20.80 s, has its peak 7.1575 m/s at 21.80 s, and is in 7.0 +-
0.05 m/s after 23.80 s. The propeller commands go up to 72.19 rev/s (limit 116.7 rev/s) and
settle at 59.82 rev/s; the flap commands go to -5.59 deg (limit -7 deg) and settle at -5.24
deg. No control reached a stop in the two step flights.

## 5. The SiFly against the before set (spec 5.6 item 5)

The two lockstep gates of section 1 were flown again on the final trees, with the same
arguments, and compared with the "before" files (`compare ... --vessel sifly`, output
`runs/cmp_sf_tracking.out` and `runs/cmp_sf_lqi.out`; also the check by step).

| | `sf_tracking` | `sf_lqi` |
| --- | --- | --- |
| Gate verdict | holds True | holds True |
| True states, before / after | 13001 / 13001, bit equal | 13001 / 13001, bit equal |
| Commands, before / after | 1301 / 1301, bit equal | 1301 / 1301, bit equal |
| Largest difference of each field | 0.0 | 0.0 |
| Height, m (min, max) | 0.199226, 0.200000 | 0.200000, 0.200001 |
| Document id (the same as before) | 582066a299e10f1c | bacfb5055927df56 |

The SiFly did not change.

The repair of the gate (HS `fd2f6a22`, section 3) is in the code of the direct lockstep gate
that the SiFly also uses. So `sf_lqi` was flown again one time on `fd2f6a22` (`sf_lqi_C`, the
same arguments): `holds` True, 13001 true states (1 copy of step 0, as before) and 1301
commands, document id bacfb5055927df56. Against the "before" file (`compare ... --vessel sifly`,
`runs/cmp_sf_lqi_C.out`, and the check by step): bit equal, largest difference 0.0. The SiFly
file had step 0 also with the old gate, so the repair adds no row there.

## 6. The model of the HS craft in FS2 (spec 5.6 item 6)

The FS2 results (all under `packages/fcs-vessels/src/fcs_vessels/minipoc/results/` of FS2
`950e8d24`):
- `hs_comparison.json`: the model against the HS record, before and after the fit;
- `hs_identify_record.json`: the fit record;
- `identify_record.json`: the fcs-sim identification of 2026-11-22, for scale.

The HS record is the asset `assets/minipoc/hs_identification_record.json` (sha256
`91217022fb84a635...`, HS `0f432626`), the same file as
`~/claude-scratch/2026-12-20/minipoc-loop/record/minipoc_hs_record.json`. The fit reads 26
entries at 3 speeds (78), less one entry held out: 77 entries, and the balance rows X, Z and M
at each speed.

### 6.1 Cost and entries beyond one tolerance

| | Cost | Entries beyond 1 tolerance | Balance rows beyond 1 tolerance |
| --- | --- | --- | --- |
| HS record, coefficients of 2026-11-22 | 6210.10 | 53 of 77 | 9 of 9 |
| HS record, fitted coefficients | 219.43 | 40 of 77 | 5 of 9 |
| fcs-sim identification (for scale) | 52.99 | 18 (known gaps) | no count in the file |

Sources: HS `hs_comparison.json` (`before`, `after`) and `hs_identify_record.json` (`fit`:
status 2, ftol, 8 evaluations); fcs-sim `identify_record.json` (`fit`: cost 52.9947, status 2,
11 evaluations; `known_gaps`: 18). The fcs-sim fit has the same 3 balance rows (X, Z, M) at
each trim; its file gives no count of balance rows beyond tolerance.

Entries beyond 1 tolerance, by row group and by speed (`hs_comparison.json`, `beyond`):

| | Longitudinal (X, Z, M) | Lateral (Y, K, N) | 4.5 m/s | 6 m/s | 8 m/s |
| --- | --- | --- | --- | --- | --- |
| Before the fit | 17 | 36 | 17 | 17 | 19 |
| After the fit | 14 | 26 | 11 | 12 | 17 |

By row after the fit: X 4, Z 6, M 4, Y 9, K 9, N 8.

The held-out entry: M over w at 4.5 m/s. Its spread bound is 1.78 fit tolerances, above 1, so
the fit does not read it. Record value +58.13; model value 55.55 before the fit and 45.29 after
it; normalised miss -0.82 before and -4.09 after. The cause of the spread is not measured.

### 6.2 The known gaps

`HS_KNOWN_GAPS` (FS2 `fcs_vessels/minipoc/hs.py`) has 41 entries: the 40 entries beyond 1
tolerance after the fit, each with "cause not measured", and the held-out entry M over w at 4.5
m/s, with the spread words. The ten worst after the fit (normalised miss, 1 is the tolerance):

| Speed, m/s | Row | Column | Miss |
| --- | --- | --- | --- |
| 4.5 | K | v | +6.47 |
| 8.0 | Z | flap | +6.36 |
| 4.5 | K | p | -6.32 |
| 4.5 | N | v | +5.00 |
| 8.0 | Y | flap_d | +4.76 |
| 8.0 | Z | w | +4.75 |
| 8.0 | N | p | +3.83 |
| 8.0 | N | v | -3.79 |
| 6.0 | Z | flap | +3.65 |
| 6.0 | K | v | +3.40 |

`HS_BALANCE_GAPS` (the same file) has the 5 balance rows beyond 1 tolerance after the fit, each
"cause not measured" (balance row over its tolerance): Z at 4.5 m/s -4.48, Z at 6 m/s -2.72, M at
6 m/s +3.53, Z at 8 m/s +3.07, M at 8 m/s -1.86.

### 6.3 The trims, model against HS

Level trims with the identification pins (`hs_comparison.json`, `trims_after`; flap and rake
in rad, shaft in rev/s):

| Speed, m/s | HS flap / rake / shaft | Model (fitted) flap / rake / shaft |
| --- | --- | --- |
| 4.5 | -0.023028 / +0.054527 / 41.165 | -0.024413 / +0.053528 / 41.043 |
| 6.0 | -0.074140 / +0.012940 / 52.061 | -0.074724 / +0.012930 / 52.001 |
| 8.0 | -0.102627 / -0.009541 / 67.711 | -0.102297 / -0.009446 / 67.744 |

### 6.4 What the model is good for

- Good: the level trim at the three speeds (table 6.3) and the yaw control (N over yaw is
  beyond tolerance only at 8 m/s, +1.40, after the fit).
- Usable: pitch and heave up to 6 m/s (the reading of the Task 7 review). The Z and M rows over
  w, flap and rake have 2 entries beyond tolerance at 4.5 m/s (and the held-out M over w), 3 at
  6 m/s and 5 at 8 m/s (`HS_KNOWN_GAPS`).
- Weak: 8 m/s (17 of the 40 entries beyond tolerance); the lateral rows (26 of the 40).
- M over pitch: the model has +27.69, +25.31, +20.81 N m/rad at 4.5, 6, 8 m/s; the record has
  +4.09, +2.38, -2.34 (`hs_comparison.json`, `after`, the Jacobians). At 8 m/s the sign is
  opposite.
- Sway added mass: the model has 4.408, 4.405, 4.403 kg at 4.5, 6, 8 m/s
  (`tmp/task10_added_mass.py`, log `runs/doc/added_mass.log`); the record has 2.080, 2.033,
  1.982 kg (`hs_comparison.json`, `stated.added_mass_diagonal`): 2.1 to 2.2 times the record.
- The terms that the fit does not touch stay measurements of fcs-sim
  (`hs_comparison.json`, `stated.not_fitted`): `SIDE_SLOPE`, `CONTROL_SLOPE`, `WASH`,
  `STRIP_WASH`, `ANTISYMMETRIC`, the added mass of the model, `FLAP_THEODORSEN`, `REAR_DRAG`,
  `SECTION_CD0`. The buoyancy is that of the record.

### 6.5 The tracking grid on the HS craft

The terminal grid of the tracking MPC (FS2 `fcs_vessels.minipoc.tracking.GRID`) has 420 points:
heights 0.15, 0.20, 0.25 m; speeds 4.2, 6, 8, 10 m/s; turns 0, +-10, +-20, +-30 deg/s; 5
disturbance corners. Source: Task 8 report (FS2 `0961ceb5`; the node log line "terminal grid:
153 trims kept, 267 left out").

| Craft | Points | Kept | Left out | Do not solve | On a tip face | On a box limit |
| --- | --- | --- | --- | --- | --- | --- |
| HS (`hs.craft`) | 420 | 153 | 267 | 4 | 181 | 82 |
| fcs-sim (`rom.craft`) | 420 | 171 | 249 | 2 | 175 | 72 |

The 4 HS points that do not solve are at 0.25 m and 10 m/s. Turns kept with no disturbance:

| Height, m | Craft | 4.2 m/s | 6 m/s | 8 m/s | 10 m/s |
| --- | --- | --- | --- | --- | --- |
| 0.15 | HS | +-30 | +-20 | +-10 | +-10 |
| 0.15 | fcs-sim | +-30 | +-20 | +-10 | +-10 |
| 0.20 | HS | +-20 | +-10 | 0 only | 0 only |
| 0.20 | fcs-sim | +-20 | +-10 | +-10 | 0 only |
| 0.25 | HS | +-10 | 0 only | 0 only | none |
| 0.25 | fcs-sim | +-10 | 0 only | 0 only | 0 only |

At the design height 0.20 m the HS grid loses the turns at 8 m/s (+-10 deg/s) and keeps only the
straight trim at 8 and 10 m/s.

### 6.6 Tuned on fcs-sim, used on HS as they are

These values are not computed from the HS craft (Task 8 report; FS2
`packages/fcs-vessels/src/fcs_vessels/minipoc/`). This work did not change them.

| Value | Where | Sized on |
| --- | --- | --- |
| `OBSERVER_LIMIT` (100, 0, 200, 50, 50, 50) N, N m | control.py | a quarter of the weight of the fcs-sim craft (71.1 kg, 697 N); the HS craft has 55.54 kg (545 N) |
| `OBSERVER_TIME_CONSTANT` 1.0 s | control.py | fcs-sim flights |
| `lqi_large`, `lqi_integrals`, `lqi_commands` | control.py | Bryson's rule, the fcs-sim shaft range |
| `LQI_SPEEDS` 4 to 10 m/s, `LQI_TURN_RATES` +-20 deg/s | control.py | the fcs-sim grid (on HS also inside `mpc_bounds`, smallest margin 0.0073 rad) |
| `SPEED_SLEW` 5.0 m/s2 | control.py | A/B on the fcs-sim plant, 2026-09-26 |
| `PITCH_BAND` 3 deg | control.py | chosen, 2026-09-26 (`mpc` only) |
| `SHAFT_PREFERENCE` 56.06 rev/s | control.py | the fcs-sim 6 m/s trim (`mpc` only) |
| `HEIGHT_BAND` (0.0, 0.3) m | identify.py | chosen |
| `MIN_RIDE_HEIGHT` 0.12 m | tracking.py | the fcs-sim sweep of 2026-11-25 |
| `speed_band` (4.0, 11.0) m/s | tracking.py | the fcs-sim trims |
| `pitch_box`, `turn_box`, `bank_box`, `travel_margin` | tracking.py | chosen |
| `offsets`, `stage_weights`, `residual_limit` | tracking.py | chosen, the efoil values |
| `terminal_tolerance` 3.78e-8 | tracking.py | measured on fcs-sim, 2026-11-24 |
| `GRID` | tracking.py | chosen |

### 6.7 The record at the ends of the speed range

The HS record (`record/minipoc_hs_record.json`, `trims[].steps.note` and `solve`):
- The wake buffer has 130 rows, sized on the low end 4.5 m/s of `speed_range_ms` (4.5 to 8 m/s)
  with no margin. At 4.5 m/s the trim and its linearization have the line `wake_buffer_full`
  ("wake buffer full (130 rows), the oldest row is dropped").
- The surge column of the linearization marches at 4.4843 and 4.4921 m/s at the 4.5 m/s trim
  (below `speed_range_ms`) and at 8.0140 and 8.0279 m/s at the 8 m/s trim (above it). At 6 m/s
  all marches are inside the range.
- The flights of this document are at 6 m/s (and 7 m/s after the speed step).

## 7. The test tiers (spec 5.6 item 7)

Each tier ran one time, one at a time, under the 16 GB memory scope, with `HS_STORE`,
`HS_STORE_SIFLY` and `FCS_SANDBOX2` set. The whole HS tiers ran one time, on `234a9e63`, with 5
and 2 failures. The two repairs below (`8f55001b`, `6a9a05a1`) and the repair of the gate
(`fd2f6a22`) came after that run. No whole HS run is green on the head yet; after the repairs
only focused tests ran. FS2 `sim` ran in parts (below). Script and logs:
`~/claude-scratch/2026-12-20/minipoc-loop/runs/tiers/` (`run.sh`, `sim_final.sh`, `<tier>.log`,
`summary.txt`).

| Tree | Tier | Command | Result | Wall |
| --- | --- | --- | --- | --- |
| HS 234a9e63 | test-all | `pixi run test-all` | 5 failed, 4612 passed, 1 skipped, 24 xfailed | 727.6 s |
| HS 234a9e63 | test-ros | `pixi run -e ros test-ros` | 2 failed, 167 passed | 88.2 s |
| HS final head | test-all and test-ros | whole HS tiers on the final head: to be added | | |
| FS2 950e8d24 | apps | `pixi run -e ros test apps` | CPU 461 passed, 11 skipped; GPU 9 passed | 392.8 s |
| FS2 950e8d24 | vessels | `pixi run -e ros test vessels` | CPU 1042 passed, 3 skipped, 7 xfailed; GPU no test | 351.9 s |
| FS2 950e8d24 | vessels, `slow` | `test vessels -m slow` on the two MiniPOC identify files | 3 passed | 202.6 s |
| FS2 950e8d24 | sim, GPU pool | `test sim --pool gpu` | 4 passed | 50 s |
| FS2 950e8d24 | sim, CPU pool, in parts | 4 file groups (`-n 2`) without `test_breaching_acceptance.py`, then the 6 tests of that file one per process | 408 + 419 + 408 + 370 passed, 1 xfailed; 6 passed: 1611 passed, 1 xfailed of 1612 | 675 s and about 225 s |

`test vessels` leaves out the tests marked `slow`, so the 3 `slow` tests of the last FS2 commit
ran apart.

FS2 `sim` did not run whole under the 16 GB scope. Three whole runs stopped at 16 GB (the kernel
OOM in the scope): 4 CPU and 2 GPU workers at 31 %, 2 CPU workers at 89 %, 1 CPU worker at 80 %.
One process of `tests/test_breaching_acceptance.py` alone reaches 16 GB at its fourth test; one
test of that file alone takes 11 GB. So `sim` ran in parts (`runs/tiers/sim_final.sh`). The sum
is the result of `a075c099` on the same day (1611 passed, 1 xfailed; that run had no capped
scope). This work changed no file of fcs-sim, `pixi.lock` or `pixi.toml`, and fcs-sim imports
no package that this work changed.

On the base `9fd4399c` (its `src` first on the path of the worktree environment) two probes
pass: `import hydrosandbox` imports no Warp, and `docs/interface.md` equals the summary. The 7
tests themselves did not run on the base. The causes are in this work:
- 6 tests (`tests/test_import_boundary.py` 3, `tests/sim/test_sea_march.py` 1, the scene tests of
  `ros/tests` 2): `import hydrosandbox` imported Warp. The cause: `src/hydrosandbox/plant/run.py`
  imported `solver.device.step` (which imports Warp) at the top (commit `f8b761db`). Repair: the
  import is in `findings_of`. After the repair the 6 tests pass.
- 1 test (`tests/test_readme.py::test_interface_summary_is_current`): `docs/interface.md` did not
  have the 3 public names that Tasks 5 and 6 added on purpose (`Findings`, `findings_of`,
  `Run.controller_point_m`). It is made again by `scripts/interface_summary.py` (commit
  `8f55001b`).

No baseline digest moved: `tests/baseline/test_frozen_keys.py` (its adapter
`tests/baseline/adapter.py` computes `linear_model`) has 9 tests under the mark expression of
`test-all` (`--collect-only`), and none of them is in the failed tests.

## 8. Stated gaps and open points

Stated gaps (spec 5.2 and 7):
- The terms of the model that the fit does not touch stay measurements of fcs-sim (6.4).
- The joint order differs: in HS the yaw joint carries the rake joint; in the model the rake
  hinge carries the yaw hinge. Its effect is not measured.
- The model has the Coriolis term of the added mass of the pods; the HS record has none
  (`hs_comparison.json`, `stated.added_mass_coriolis`).
- Gravity: the record has 9.80665 m/s2, the model 9.81 m/s2 (0.186 N of weight).
- HS has no hull force. The hull bottom of the MiniPOC is 0.065 m above calm water at the run-file
  trim; a touch gives no force and no health line. In the flights the hull bottom was 0.0650 m
  (`lqi`), 0.108 m (`tracking`) and at least 0.0626 m (the speed step).
- The 40 entries beyond tolerance, the held-out entry and the 5 balance rows have no measured
  cause (6.2).
- The values tuned on fcs-sim are used on HS as they are (6.6).
- Before HS `fd2f6a22`, the gate of the direct lockstep loop lost the true state of step 0 of
  epoch 1 (section 3), so `holds` was False for `mp_lqi_A` and `mp_lqi_B` with a passed flight.
  Repaired in `fd2f6a22`; `mp_lqi_C` holds.
- One "command refused (old epoch)" line comes at each lockstep reset (section 3).
- Not flown: turns, 8 m/s, the lateral dynamics, a sea, the sensors path.

Open after this work (spec 8):
- `mpc` and `pid` on the HS plant.
- The sensors path; flight in a sea.
- The weighed mass of the boat.
- When fcs-sim loses its MiniPOC plant, the old set of values goes with it.
- The terms of the model that are still measurements of fcs-sim.
