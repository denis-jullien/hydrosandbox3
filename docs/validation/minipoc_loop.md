# The checks of the MiniPOC loop

Design: `docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-20-minipoc-loop.md`. Each section holds the results of one step
of the plan. Each number comes from the JSON file that the section names.

What was flown: the FS2 controller node flew the HS MiniPOC plant in straight flight at 6 m/s in
calm water, with `lqi` and `tracking` in lockstep, and with `lqi` in real time; and, with
`lqi` in real time, one height step (0.20 to 0.25 m) and one speed step (6 to 7 m/s). Section 9
(2026-12-24) adds a push and a head sea with `lqi`, with the hull contact and with the new default
pitch of `lqi`. Sections 1 to 8 stay as they were on 2026-12-20. Turns, 8 m/s, the lateral
dynamics and other wave directions were not flown on HS, so this document does not validate them.

## 1. The before set

Task 0 records the lockstep gates of the SiFly in the direct loop before any code change. Later
tasks fly the same two gates again. The true states and the commands of epoch 1 must stay bit
equal. That proves that the true states and the commands of the SiFly direct lockstep loop did
not change; it says nothing on the contract loop or on real time (section 5 gives the heads of
each SiFly flight).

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
- The fix wave of the final review (after the flights of Task 10): HS `7544ba58` and FS2
  `1c054b7c` for the flights `sf_lqi_F` and `mp_lqi_F`; HS `7544ba58` for `mp_loop_rt` (it has
  no FS2 node).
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
flight and after it, no router, plant or controller node ran. GPU memory before each flight
(`runs/<label>.head`, `nvidia-smi`): 1068 MiB used, 14780 MiB free for the flights on HS
`234a9e63`; 1089 MiB used, 14759 MiB free for `mp_lqi_C`, `sf_lqi_C`, `sf_lqi_F`, `mp_lqi_F` and
`mp_loop_rt`.

The flights flew HS `234a9e63` and FS2 `950e8d24`, except:
- `mp_lqi_C` and `sf_lqi_C`: HS `fd2f6a22` (after the repair of the gate, below), FS2 `950e8d24`;
- `sf_lqi_F` and `mp_lqi_F`: HS `7544ba58`, FS2 `1c054b7c`; `mp_loop_rt`: HS `7544ba58` only (no
  FS2 node). HS `7544ba58` is the code that the proof flights flew. The tier head HS `ab3a8b85`
  differs from it in 3 comment lines of `ros/scripts/loop_gate.py`, `ros/README.md` text and this
  document only (`d21794b6`, `ab3a8b85`). The commits after `ab3a8b85` (`f75897b4`, `b2655298` and
  the commit of this correction) change this document only.
After the flights on `234a9e63`, item 7 found a fault of the import and repaired it in
`src/hydrosandbox/plant/run.py` (section 7): the repair moves one import into a function and
changes no value. `sf_lqi_F` and `mp_lqi_F` fly the code with that repair.

Heights: "FS2 origin" is the height of the controller point (`Run.controller_point_m`) above calm
water. "HS body origin" is the height of the HS body origin (transom, base line). It is not the
lowest point of the hull when the pitch is not 0 (section 3 gives the lowest point of the hull
reference mesh). The band is `BAND_M` 0.05 m (no source) about the trim height 0.20 m of the
FS2 origin.

## 3. Lockstep flights (spec 5.6 items 1 and 2)

Calm water, 60 s after a settle of 5 s. Span: the controller instants from 5 s to 65 s.

| | `mp_lqi_A` | `mp_lqi_B` | `mp_lqi_C` | `mp_lqi_F` | `mp_tracking` |
| --- | --- | --- | --- | --- | --- |
| HS head / FS2 head | 234a9e63 / 950e8d24 | 234a9e63 / 950e8d24 | fd2f6a22 (gate repaired) / 950e8d24 | 7544ba58 / 1c054b7c (fix wave) | 234a9e63 / 950e8d24 |
| Strategy | lqi | lqi | lqi | lqi | tracking |
| Gate verdict | holds False (gate defect) | holds False (gate defect) | holds True | holds True | holds True |
| Flight verdict (band and pitch) | pass | pass | pass | pass | pass |
| FS2 origin height, m (min, max) | 0.19999989, 0.20000093 | 0.19999989, 0.20000093 | 0.19999989, 0.20000093 | 0.19999989, 0.20000093 | 0.19999999, 0.20033873 |
| Largest offset from 0.20 m | 9.3e-7 m | 9.3e-7 m | 9.3e-7 m | 9.3e-7 m | 3.39e-4 m |
| HS body origin (transom, base line) height, m (min, max) | 0.06499984, 0.06500054 | 0.06499984, 0.06500054 | 0.06499984, 0.06500054 | 0.06499984, 0.06500054 | 0.10798920, 0.10802173 |
| Lowest point of the hull reference mesh, m (all true states of epoch 1) | 0.0674 | 0.0674 | 0.0674 | 0.0674 | 0.0537 (at x = 1.62 m from the transom) |
| Pitch, deg (min, max) | -3.5e-6, +2.6e-5 | -3.5e-6, +2.6e-5 | -3.5e-6, +2.6e-5 | -3.5e-6, +2.6e-5 | -2.8896, -2.8648 |
| Ticks / commands of epoch 1 | 1301 / 1301 | 1301 / 1301 | 1301 / 1301 | 1301 / 1301 | 1301 / 1301 |
| True states of epoch 1 | 13000 (step 0 missing) | 13000 (step 0 missing) | 13001 (1 copy of step 0) | 13001 (1 copy of step 0) | 13001 |
| Tick sources / statuses | "" 1301 / 0 | "" 1301 / 0 | "" 1301 / 0 | "" 1301 / 0 | plan 1301 / 0 |
| Solve time, ms (min, max, median) | 0 | 0 | 0 | 0 | 7.59, 16.28, 13.55 |
| "command refused" lines | 1 | 1 | 1 | 1 | 1 |
| Node log errors / warnings | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Node start to document, s | 9.34 | 9.32 | 9.58 | 9.33 | 47.22 |
| Document id | fe4d999fb799c6a4 | fe4d999fb799c6a4 | fe4d999fb799c6a4 | fe4d999fb799c6a4 | 25d0a861a43d785f |

Results: `runs/mp_lqi_A/first_loop_mp_lqi_A.json`, `runs/mp_lqi_B/first_loop_mp_lqi_B.json`,
`runs/mp_lqi_C/first_loop_mp_lqi_C.json`, `runs/mp_lqi_F/first_loop_mp_lqi_F.json`,
`runs/mp_tracking/first_loop_mp_tracking.json`. The document ids are the ids of the HS plans of
FS2 Task 8 (`inspection minipoc <strategy> --hs`), so the node flew the plans on the model of the
HS craft.

The lowest point of the hull: I put each point of the hull reference mesh
(`vessels/minipoc/assets/MINIPOC_2m_cut.stl`, 4627 points; the craft file places it with no
placement, in its own axes: x forward from the transom, y to port, z up from the base line) at
each true state of epoch 1, with the formula of `point_height_m` (`vessel_loop_gate.py`), and
took the lowest height. Script `~/claude-scratch/2026-12-20/minipoc-loop/tmp/fixwave/hull_low.py`,
output `runs/doc/hull_low.log`. My values: 0.06738 m for each `lqi` flight (the keel at
x = 0.846 m, 0.0024 m above the base line) and 0.05367 m for `tracking` (at step 6312, x = 1.618 m,
bow down). They agree with the values of the final HS review (0.0674 m and 0.0537 m at
x = 1.62 m). The limits of this number:
- the mesh is a reference (`measure=False`), not a part that HS measures or flies;
- HS has no hull force, so a touch of the hull gives no force and no health line;
- the y position of the mesh (y within +-0.1347 m) is not checked against the real hulls;
- the real-time flights of section 4 have no such value (not computed).

Checks:
- The HS body origin and the lowest point of the hull reference mesh stay above calm water, and
  the FS2 origin stays in the band, with each strategy. HS has no hull force, so this is a
  statement on heights, not on the forces of a touch.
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
origin stays at 0.200 to 0.202 m. The HS body origin goes up from 0.065 m to 0.108 m; the bow
goes down, and the lowest point of the hull mesh is 0.0537 m (above).
`pitch_within_band_of_trim` is False because of this start; the pitch band of the verdict is
about the mean.

Slow drift (no verdict): with `tracking`, the yaw goes to +0.192 deg in 65 s (yaw rate +0.003
deg/s) and the lateral position (east, NED) to +0.754 m. With `lqi` the yaw is -0.004 deg and
the lateral position -0.027 m.

## 4. Real-time flights (spec 5.6 items 3 and 4)

Real time, calm water, `lqi`, 60 s. During these flights I ran no command.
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

| Window, s | FS2 origin height, m (min / max / mean) | HS body origin (transom, base line), m (mean) | Pitch, deg (min / max) |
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

The two lockstep gates of section 1 (the direct loop) were flown again with the same arguments
and compared with the "before" files (`compare ... --vessel sifly`, output
`runs/cmp_<label>.out`; also the check by step, `tmp/task10_compare_by_step.py`). The heads of
each flight:

| | `sf_tracking` | `sf_lqi` | `sf_lqi_C` | `sf_lqi_F` |
| --- | --- | --- | --- | --- |
| HS head / FS2 head | 234a9e63 / 950e8d24 | 234a9e63 / 950e8d24 | fd2f6a22 / 950e8d24 | 7544ba58 / 1c054b7c (fix wave) |
| Strategy | tracking | lqi | lqi | lqi |
| Gate verdict | holds True | holds True | holds True | holds True |
| True states, before / after | 13001 / 13001, bit equal | 13001 / 13001, bit equal | 13001 / 13001, bit equal | 13001 / 13001, bit equal |
| Commands, before / after | 1301 / 1301, bit equal | 1301 / 1301, bit equal | 1301 / 1301, bit equal | 1301 / 1301, bit equal |
| Largest difference of each field | 0.0 | 0.0 | 0.0 | 0.0 |
| Height, m (min, max) | 0.199226, 0.200000 | 0.200000, 0.200001 | 0.200000, 0.200001 | 0.200000, 0.200001 |
| Document id (the same as before) | 582066a299e10f1c | bacfb5055927df56 | bacfb5055927df56 | bacfb5055927df56 |

Results: `runs/<label>/first_loop_<label>.json`; the check by step of `sf_lqi_F`:
`runs/cmp_sf_lqi_F.bystep.txt`.

The true states and the commands of the SiFly direct lockstep loop are bit equal to the before
set. This is the statement of these flights, and no more:
- `sf_tracking` flew only on HS `234a9e63` (before the repair of the gate and the fix wave).
- The repair of the gate (HS `fd2f6a22`, section 3) is in the code of the direct lockstep gate
  that the SiFly also uses, so `sf_lqi` was flown again on `fd2f6a22` (`sf_lqi_C`). The SiFly
  file had step 0 also with the old gate, so the repair adds no row there.
- `sf_lqi_F` is the only SiFly flight on the plant link of the fix wave (FS2 `1c054b7c`: the
  refusal of a model state with no source, at start only).
- The contract loop, `desk_gate.py --sifly` and the SiFly in real time were not flown again
  (section 8).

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
The cost of the hold-out, as numbers (`hs_comparison.json`, `before` and `after`, `held_out`):
the miss of this entry goes from -0.82 to -4.09 tolerances, and -4.09 is 2.3 times the spread
bound 1.78.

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

### 6.4 Where the model agrees with the record and where it does not

Entries within and beyond 1 tolerance after the fit, by speed and by row group
(`hs_comparison.json`, `after.trims[].beyond`; the totals are the 26 targets of
`hs_identify_record.json` at each speed, 11 longitudinal and 15 lateral, less the held-out entry;
script `~/claude-scratch/2026-12-20/minipoc-loop/tmp/fixwave/docdata.py`):

| Speed, m/s | Longitudinal (X, Z, M): within / beyond | Lateral (Y, K, N): within / beyond | All: within / beyond |
| --- | --- | --- | --- |
| 4.5 | 8 / 2 (of 10; M over w held out) | 6 / 9 (of 15) | 14 / 11 (of 25) |
| 6.0 | 6 / 5 (of 11) | 8 / 7 (of 15) | 14 / 12 (of 26) |
| 8.0 | 4 / 7 (of 11) | 5 / 10 (of 15) | 9 / 17 (of 26) |
| All | 18 / 14 (of 32) | 19 / 26 (of 45) | 37 / 40 (of 77) |

Before the fit (the coefficients of 2026-11-22), the same table: 4.5 m/s 5 / 5 and 3 / 12;
6 m/s 5 / 6 and 4 / 11; 8 m/s 5 / 6 and 2 / 13; all 24 / 53 of 77.

Other values of this comparison:
- The level trims at the three speeds (table 6.3): the model flap is within 0.0014 rad, the
  rake within 0.0010 rad and the shaft within 0.13 rev/s of HS. No tolerance for the trim is
  stated.
- The balance rows after the fit: 5 of 9 beyond 1 tolerance (6.2): Z at 4.5 m/s -4.48, Z at 6 m/s
  -2.72, M at 6 m/s +3.53, Z at 8 m/s +3.07, M at 8 m/s -1.86.
- N over yaw is beyond tolerance only at 8 m/s (+1.40) after the fit. No turn and no yaw
  manoeuvre was flown: the largest yaw command of the lockstep flights is 0.00507 deg (`lqi`) and
  0.01096 deg (`tracking`) (`tmp/fixwave/yaw_commands.py`, log `runs/doc/yaw_commands.log`).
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

The only proof of use of this model is the flights of sections 3 and 4: straight flight at
6 m/s in calm water, one height step (0.20 to 0.25 m) and one speed step (6 to 7 m/s). No
flight at 4.5 m/s or 8 m/s, no turn and no lateral manoeuvre was flown. Opinion, with no
measurement: the Task 7 review read the model as usable for pitch and heave up to 6 m/s.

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

### 6.8 The fitted coefficients

The 12 fitted coefficients against their start values (`hs_identify_record.json`, `fit.start`
and `fit.coefficients`; the start values are the fcs-sim identification of 2026-11-22):

| Coefficient | Start | Fitted |
| --- | --- | --- |
| `front_cla` | 0.092084 | 0.083768 |
| `front_k_flap` | 0.062837 | 0.057289 |
| `front_k_flap2` | -0.000434484 | -0.000331284 |
| `front_cm_flap` | -0.010018 | -0.004431 |
| `rear_cla` | 0.086714 | 0.087053 |
| `front_cl0` | 0.48458 | 0.464069 |
| `rear_cl0` | 0.205417 | 0.210883 |
| `front_k_polar` | 0.072316 | 0.020385 |
| `front_cl_md` | 0.043283 | -0.525318 |
| `front_step` | 0.831928 | 0.891601 |
| `strut_wake` | 1.200493 | 1.568523 |
| `rudder_slope` | 0.981562 | 0.835108 |

The singular values of the fit (`fit.singular_values`) go from 1495.86 to 0.482; the two
smallest are 2.018 and 0.482. `front_cl_md` changes sign (+0.043 to -0.525) and `front_k_polar`
goes from 0.072 to 0.020. The cause is not measured.

## 7. The test tiers (spec 5.6 item 7)

Each tier ran one time, one at a time, under the 16 GB memory scope, with `HS_STORE`,
`HS_STORE_SIFLY` and `FCS_SANDBOX2` set. The whole HS tiers ran one time, on `234a9e63`, with 5
and 2 failures. The two repairs below (`8f55001b`, `6a9a05a1`) and the repair of the gate
(`fd2f6a22`) came after that run. The fix wave of the final review ran the whole HS `test-all`
and `test-ros` and FS2 `apps` one time again, on HS `ab3a8b85` and FS2 `1c054b7c`: all green
(the rows of HS `ab3a8b85` and FS2 `1c054b7c`; logs `runs/tiers-fix/`, script `runs/tiers-fix/run.sh`). FS2 `vessels` and
`sim` did not run again: their rows are the runs on `950e8d24`, and `git diff --stat
950e8d24..1c054b7c` has no line in `packages/fcs-vessels` or `packages/fcs-sim` (4 files, all in
`packages/fcs-apps`: `ros/README.md`, `compositions/plant_link.py`, `ros/controller.py`,
`tests/test_plant_link.py`). FS2 `sim` ran in parts (below). Script and logs:
`~/claude-scratch/2026-12-20/minipoc-loop/runs/tiers/` (`run.sh`, `sim_final.sh`, `<tier>.log`,
`summary.txt`).

| Tree | Tier | Command | Result | Wall |
| --- | --- | --- | --- | --- |
| HS 234a9e63 | test-all | `pixi run test-all` | 5 failed, 4612 passed, 1 skipped, 24 xfailed | 727.6 s |
| HS 234a9e63 | test-ros | `pixi run -e ros test-ros` | 2 failed, 167 passed | 88.2 s |
| HS ab3a8b85 (the head that the tiers ran on) | test-all | `pixi run test-all` (under the 16 GB scope) | 4617 passed, 1 skipped, 24 xfailed; run on ab3a8b85, the commits after it change this document only | 760.8 s |
| HS ab3a8b85 (the head that the tiers ran on) | test-ros | `pixi run -e ros test-ros` | 170 passed; run on ab3a8b85, the commits after it change this document only | 86.0 s |
| FS2 1c054b7c (the head that the tier ran on) | apps | `pixi run -e ros test apps` | CPU 463 passed, 11 skipped; GPU 9 passed; run on 1c054b7c, the FS2 commit after it (`8b0356e8`) changes a test docstring and README text only | 233.6 s |
| FS2 950e8d24 | apps | `pixi run -e ros test apps` | CPU 461 passed, 11 skipped; GPU 9 passed | 392.8 s |
| FS2 950e8d24 | vessels | `pixi run -e ros test vessels` | CPU 1042 passed, 3 skipped, 7 xfailed; GPU no test | 351.9 s |
| FS2 950e8d24 | vessels, `slow` | `test vessels -m slow` on the two MiniPOC identify files | 3 passed | 202.6 s |
| FS2 950e8d24 | sim, GPU pool | `test sim --pool gpu` | 4 passed | 50 s |
| FS2 950e8d24 | sim, CPU pool, in parts | 4 file groups (`-n 2`) without `test_breaching_acceptance.py`, then the 6 tests of that file one per process | 408 + 419 + 408 + 370 passed, 1 xfailed; 6 passed: 1611 passed, 1 xfailed of 1612 | 675 s and about 225 s |

`test vessels` leaves out the tests marked `slow`, so the 3 `slow` tests of the last FS2 commit
ran apart.

The tier rows of the fix wave: run on HS `ab3a8b85` and FS2 `1c054b7c`. The HS commits after
`ab3a8b85` (`f75897b4`, `b2655298` and the commit of this correction) change this document only;
the FS2 commit after `1c054b7c` (`8b0356e8`) changes the docstring of one test and README text
only (the parsed code is the same but for the docstring; `tests/test_plant_link.py` 44 passed). The FS2 `apps` GPU pool gave 9 warnings "Error reading persistent
compilation cache entry ... ZstdError" of JAX, in the simulator composition tests
(`test_minipoc_simulator.py`, `test_poc_simulator.py`). The whole `apps` GPU logs of 2026-12-20
in FS2 `.cache/test/` have 8 such warnings at 00:13, 08:30, 09:34 and 10:45, 0 at 20:31 (the run
on `950e8d24`) and 9 now. The diff after `950e8d24` has 4 files of fcs-apps (above). Cause not
measured. The other warnings are those of the
run on `950e8d24` (acados and websockets).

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
- HS had no hull force on 2026-12-20 (it has one since 2026-12-23: section 9 and `hull.md`). The
  HS body origin of the MiniPOC (transom, base line) is 0.065 m above
  calm water at the run-file trim; a touch gives no force and no health line. In the flights the
  HS body origin was 0.0650 m (`lqi`), 0.108 m (`tracking`) and at least 0.0626 m (the speed
  step). The lowest point of the hull reference mesh was 0.0674 m (`lqi`) and 0.0537 m
  (`tracking`, at x = 1.62 m from the transom, bow down), section 3; it was not computed for the
  real-time flights.
- The touch rule of the gate reads the HS body origin only (the body origin at or below calm
  water). With the bow down, the bow touches the water first, and the gate does not see it.
- The 40 entries beyond tolerance, the held-out entry and the 5 balance rows have no measured
  cause (6.2).
- The values tuned on fcs-sim are used on HS as they are (6.6).
- Before HS `fd2f6a22`, the gate of the direct lockstep loop lost the true state of step 0 of
  epoch 1 (section 3), so `holds` was False for `mp_lqi_A` and `mp_lqi_B` with a passed flight.
  Repaired in `fd2f6a22`; `mp_lqi_C` holds.
- One "command refused (old epoch)" line comes at each lockstep reset (section 3).
- The contract gate `gate_first_loop` (`vessel_loop_gate.py`) keeps the order "reset, then
  marks". This is the same race as the defect that `fd2f6a22` repaired in the direct lockstep
  gate. It is not repaired; the contract loop is parked.
- Not flown: turns, 8 m/s, the lateral dynamics, a sea (now section 9), the sensors path; the SiFly contract
  loop, `desk_gate.py --sifly` and the SiFly in real time (on the code of this work).
- The loop with the trim controller (`ros/scripts/loop_gate.py realtime`, the stand-in and the
  trim controller of HS, no FS2 node) on the run file of this work: one flight, `mp_loop_rt`
  (HS `7544ba58`; defaults: 60 s, the controller period 0.05 s of the run file, calm water;
  result `runs/mp_loop_rt/realtime_mp_loop_rt.json`). It starts (the three nodes are up after
  4.45 s; the stand-in uses the setpoints of the controller from step 40). The HS body origin
  leaves the band (0.05 m about its trim height 0.065 m) at 6.0 s (`in_band_until_s`). Late
  steps 0 of 12000; step time mean 3.294 ms, worst 4.111 ms; publication time mean 0.187 ms,
  worst 0.350 ms. No verdict and no repair: the trim controller has no feedback. The values of
  `ros/README.md` ("after about 7 s") and of the comment of `loop_gate.py` ("7.08 s") are of the
  trim of 2026-12-15 (body origin at 0.15 m); the text now says so.

Open after this work (spec 8):
- `mpc` and `pid` on the HS plant.
- The sensors path; flight in a sea (a head sea: section 9).
- The weighed mass of the boat.
- When fcs-sim loses its MiniPOC plant, the old set of values goes with it.
- The terms of the model that are still measurements of fcs-sim.

## 9. A push and a head sea with `lqi` (2026-12-24)

The FS2 `lqi` keeps the MiniPOC in flight in a push that puts the hulls into the water and in a
head sea of 0.25 m. This is at 6 m/s, straight, in lockstep, with true states (no sensors).

### 9.1 Setup

- HS `11bd31b4` with `ros/scripts/disturbed_flight.py` added; FS2 `83e0c99d` for the MiniPOC
  (checkout `d9ceb307`, which changes only the SiFly).
- The default pitch of the FS2 `lqi` is -2.9 deg, and its table is made at trims at that pitch.
  In sections 3 and 4 it was 0 deg. The run file still starts at its trim at pitch 0.
- The hull contact of HS is on (`hull.md` gives its errors: at flight speed the lift is 15 % low).
- Start from the trim, 25 s. No height or speed step.
- **Push:** 2000 N down at the centre of gravity for 0.15 s, at 15 s, in calm water.
- **Sea:** JONSWAP from ahead, significant height 0.25 m, peak period 2.5 s, two seeds (1 and 2).
- These values are chosen; they have no source. They are not limits of the boat.

```
FCS_SANDBOX2=~/chgit/fcs-sandbox-hs3 HS_STORE=<store with the drag and hull tables> \
  systemd-run --user --scope -q -p MemoryMax=12G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/disturbed_flight.py fly --vessel minipoc --folder <folder>
```

The store of these flights is `~/claude-scratch/2026-12-23/desk-water/store`; the results are in
`~/claude-scratch/2026-12-24/minipoc-loop/a`.

### 9.2 Results

Heights are of the FS2 origin above calm water (section 2); the target is 0.20 m. "Hull steps in
water" counts the plant steps of 5 ms with a part of a hull in the water. "Hull lift" is the force
up on the two hulls, a mean over 20 ms, in weights of the boat; a negative value pulls down.

| Case | Span, s | Height, m | Height error, mm rms | Pitch, deg | Roll, deg | Speed, m/s | Hull steps in water | Deepest, mm | Hull lift, 20 ms, weights |
|---|---|---|---|---|---|---|---|---|---|
| push, calm | 0 to 15 | 0.200 to 0.206 | 2.3 | -2.88 to 0.00 | 0.02 | 5.99 to 6.00 | 0 of 3000 | 0 | 0.00 to 0.00 |
| push, push | 15 to 25 | 0.088 to 0.230 | 17.9 | -3.32 to 0.54 | 0.02 | 5.84 to 6.14 | 50 of 2000 | 52 | -0.77 to 0.39 |
| sea1, start | 0 to 5 | 0.145 to 0.253 | 25.7 | -3.58 to 1.75 | 1.13 | 5.88 to 6.09 | 101 of 1000 | 66 | -0.10 to 0.02 |
| sea1, flight | 5 to 25 | 0.130 to 0.276 | 26.4 | -4.99 to 0.52 | 2.09 | 5.86 to 6.10 | 1296 of 4000 | 75 | -0.11 to 0.06 |
| sea2, start | 0 to 5 | 0.149 to 0.241 | 23.7 | -3.50 to 0.62 | 1.14 | 5.90 to 6.10 | 169 of 1000 | 40 | -0.08 to 0.05 |
| sea2, flight | 5 to 25 | 0.137 to 0.297 | 26.6 | -5.11 to 0.26 | 1.37 | 5.76 to 6.11 | 879 of 4000 | 78 | -0.27 to 0.14 |

- **Start:** the change from pitch 0 to -2.9 deg moves the height by at most 6 mm.
- **Push:** the boat goes down 0.112 m, the hulls touch, and the height is back within 10 mm after
  1.97 s.
- **Sea:** the height error stays near 26 mm rms with both seeds. The hulls are in the water in
  22 to 32 % of the steps, but with small loads.
- Each of the 501 controller instants of each flight has its command and its tick; the FS2 node
  log has no error. The gate says `holds` False, because its band of 0.05 m about the trim height
  is for calm water.
- The three flights are bit equal (true states and commands) to three flights of the same code
  some hours before.

### 9.3 Why the default pitch changed

The numbers of this part come from scratch flights with the same push and seas; the FS2 commit
messages keep them (`ca8abb4a`, `83e0c99d`). Their sea errors are for 11 to 20 s, so they are not
the same as in the table above.

- **Pitch 0:** at 6 m/s the trim flap is at -4.3 deg and the stop is at -7 deg. In the 0.25 m sea
  the flaps reach the stop: height error 222 mm rms.
- **Pitch -2.9 deg, table still made at pitch 0** (`ca8abb4a`): trim flap +0.2 deg, 25 mm rms in
  the same sea. The start dips by 55 mm.
- **Pitch -2.9 deg, table made at that pitch** (`83e0c99d`): 24 and 27 mm rms for the two seeds,
  and no dip at the start.

### 9.4 Not shown

- Other speeds, turns, other wave directions, periods and heights; more than two seeds; a longer
  flight than 25 s.
- `tracking` and the other strategies in these cases with the hull contact.
- Real time, and the sensors path: the controller reads the true states.
- The real flap effect. The section tables of HS are for a sealed flap. The flaps of the boat have
  an open hinge gap, so their effect is probably smaller, and the margin to the stop too.
