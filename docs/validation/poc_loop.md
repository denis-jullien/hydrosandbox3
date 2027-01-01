# The checks of the POC loop

Design: `docs/superpowers/specs/2026-12-22-poc-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-22-poc-loop.md`. Each section holds the results of one step of
the plan. Each number comes from the JSON file that the section names.

## 1. The before set

Task 0 records, before any code change, the four direct lockstep flights that later tasks
fly again, and the results of two guard scripts. The true states and the commands of epoch 1
must stay bit equal. This proves that the true states and the commands of these loops did not
change. It says nothing on the contract loop or on real time.

Code:
- HS: `0dd9119f` (branch `poc-loop`, worktree `~/claude-scratch/2026-12-22/poc-loop/worktree`).
- FS2: `8b0356e8` (branch `hs3-contract`). Both sides built with `pixi run -e ros build-ros`
  (exit 0 for each).

Command of each flight (one flight at a time; the folders are under
`~/claude-scratch/2026-12-22/poc-loop/before/`; `HS_STORE` is the SiFly store
`~/claude-scratch/2026-12-16/sifly/store` or the MiniPOC store
`~/claude-scratch/2026-12-15/ros-node/store`):

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 HS_STORE=<store> \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/vessel_loop_gate.py first-loop --vessel <sifly|minipoc> \
  --loop direct --strategy <tracking|lqi> --settle 5 --seconds 60 \
  --folder <W>/before/<label> --label <label>
```

Span: the controller instants from 5 s to 65 s. Calm water, trim height 0.20 m of the FS2
origin. The heights and the pitches are the extremes over the span. Digest: the first 16 hex
digits of the sha256 of the window digests of the file (`digests.truth`, `digests.command`).

| Label | Strategy | Holds | Height, m (min, max) | Largest height offset, m | Pitch, deg (min, max) | Largest pitch offset from mean / from trim, deg | Ticks / commands | True states | Digest truth / command | Document id |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `sifly_tracking` | tracking | true | 0.199226, 0.200000 | 0.00077 | 1.35253, 1.35648 | 0.0039 / 0.0040 | 1301 / 1301 | 13001 | `9281ccdab41c06e2` / `2ef8e62f6d20ca14` | `582066a299e10f1c` |
| `sifly_lqi` | lqi | true | 0.200000, 0.200001 | 0.0000006 | 1.35385, 1.35386 | 0.0000 / 0.0013 | 1301 / 1301 | 13001 | `692cf1f603a49136` / `ac9d0a541a4c313a` | `bacfb5055927df56` |
| `minipoc_lqi` | lqi | true | 0.19999989, 0.20000093 | 9.3e-7 | -3.5e-6, +2.6e-5 | 0.0000 / 0.0000 | 1301 / 1301 | 13001 | `85fbc3cf2029e066` / `0c3821ca51ad5554` | `fe4d999fb799c6a4` |
| `minipoc_tracking` | tracking | true | 0.19999999, 0.20033873 | 3.39e-4 | -2.8896, -2.8648 | 0.024 / 2.8896 | 1301 / 1301 | 13001 | `afc3afdad6eaab4a` / `7fce1e4062848cd5` | `25d0a861a43d785f` |

Results (they hold the true states, the commands and the digests):
- `~/claude-scratch/2026-12-22/poc-loop/before/sifly_tracking/first_loop_sifly_tracking.json`
- `~/claude-scratch/2026-12-22/poc-loop/before/sifly_lqi/first_loop_sifly_lqi.json`
- `~/claude-scratch/2026-12-22/poc-loop/before/minipoc_lqi/first_loop_minipoc_lqi.json`
- `~/claude-scratch/2026-12-22/poc-loop/before/minipoc_tracking/first_loop_minipoc_tracking.json`

Checks:
- All four: `holds` true, verdict pass, `sets_done` true, no missing true state, 1301 ticks,
  1301 commands, 0 commands not accepted, 1 "command refused (old epoch)" line (the reset),
  0 node log errors and 0 warnings. Tick sources and statuses: `plan` and 0 for `tracking`,
  "" and 0 for `lqi`. Solve time (min, max, median): `sifly_tracking` 3.77, 8.85, 4.77 ms;
  `minipoc_tracking` 7.74, 37.26, 14.2 ms.
- The bands, the pitches, the counts and the document ids equal the records on file
  (`docs/validation/minipoc_loop.md` sections 1, 3 and 5). The `compare` command
  (`vessel_loop_gate.py compare`, output `before/cmp/<label>.out`) gives for each flight:
  true states and commands bit equal, largest difference 0.0, against `lock_tracking` and
  `lock_lqi` (SiFly) and against `mp_lqi_F` and `mp_tracking` (MiniPOC) of
  `~/claude-scratch/2026-12-20/minipoc-loop/`.
- Wall time per sim second: 1.22 (`sifly_tracking`), 0.91 (`sifly_lqi`), 1.10 (`minipoc_lqi`),
  1.82 (`minipoc_tracking`). The earlier records have 0.40 to 0.49. This flight ran while
  another program held 7.6 GB of the GPU and the card was shared, so these times are not a
  guard. Time is not a guard of this set.

Guard scripts (outside the repositories, `~/claude-scratch/2026-12-22/poc-loop/guard/`):
- `rom_key.py`: prints `fresh`, exit 0. The `rom` key of the FS2 POC is equal to the key in the
  provenance of `results/poc/coefficients.json`.
- `minipoc_hs_values.py <out.json>`: runs the MiniPOC HS identification on the kept record in
  a scratch folder, writes the five encoded values with sorted keys to `<out.json>`, and compares
  each with the stored result file. Result: `hs_comparison`, `hs_coefficients`, `hs_lateral`,
  `hs_hydrostatics` and `hs_identify_record` are all equal to the stored values. Two runs give
  files that `cmp` finds equal. The file is `before/minipoc_hs_values.json`. Task 1 keeps this
  file as its guard (equality).

Green before (FS2 `8b0356e8`, focused tests): vessels, 10 files: 138 passed; apps, 6 files:
116 passed, 5 warnings. No test is not green.

## 2. Setup of the flights

What was flown: the FS2 controller node flew the HS POC in calm water with `lqi`, at 25 kt with
the hull base line 1.0 m above the water: two lockstep flights and two real-time flights with no
set, one real-time flight with a height step (+0.2 m) and one with a speed step (+2 kt). Turns,
other start speeds, the lateral dynamics and a sea were not flown, so this document does not
validate them.

Code of all the flights: HS `7e1496ab` (branch `poc-loop`), FS2 `95144f7d` (branch
`hs3-contract`), the two trees clean (`runs/<label>.head`). Both sides were built before the
flights with `pixi run -e ros build-ros` (exit 0; `runs/build_hs.log`, `runs/build_fs2.log`).

The law is of pycontrol, a path dependency of FS2 (`pixi.toml`). The copy that flew is
`~/claude-scratch/2026-12-17/controller/fcs-poc-python-workspace/fcs-poc-pycontrol`. Its `src` is a
link to `~/chGit/fcs-poc-python-workspace/fcs-poc-pycontrol/src`: commit `b3dbdf19` (branch
`ros-sim`), no uncommitted change in `src` (read after the flights). Digests (sha256, first 16 digits, of the files under
`src/fcs_poc_pycontrol/`): `control/lqi.py` `2d3b128d74677ccd`, `design/lqi.py`
`296630ea5e1f16e2`, `core/dynamics.py` `fb4303d6a9a5013b`. All 84 `.py` files of `src/`:
`79bb6aab628bbce2` (the sha256 of the list `find . -name '*.py' | LC_ALL=C sort | xargs sha256sum`).
The digests were made after the flights; the newest of these files has the date 2026-12-06.

Below, `<W>` is `~/claude-scratch/2026-12-22/poc-loop`, and the paths `runs/`, `record/`, `fit/`,
`tmp/` and `before/` are under it.

Stores (`HS_STORE`): POC `<W>/store` (a copy of the kept store `~/claude-scratch/stores/xfoil/poc`);
MiniPOC and SiFly as in section 1.

Run file of the POC: `vessels/poc/plant.py`: trim at 25 kt (12.861 m/s), pitch 0, body origin
1.0 m; step 0.01 s, controller period 0.05 s; controller point (6.495, 0, -1.72875) m in body
axes.

Command of each flight (one flight at a time; script `runs/flight.sh`):

```
FCS_SANDBOX2=~/claude-scratch/2026-12-17/controller/fcs-sandbox2 HS_STORE=<store> \
  systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \
  pixi run -e ros python ros/scripts/vessel_loop_gate.py <first-loop|realtime> \
  --vessel <poc|minipoc|sifly> --loop direct --strategy <lqi|tracking> \
  [--settle 5] --seconds 60 [--set NAME=VALUE@T] --folder <W>/runs/<label> --label <label>
```

Heights: "reference point" is the controller point, the origin of the FS2 POC model. "Base line"
is the HS body origin (transom, base line of the hull). At pitch 0 the reference point is
1.72875 m above the base line. The band is 0.05 m about 2.72875 m for the reference point, and
1 deg about the mean for the pitch. The two limits have no source.

## 3. Lockstep flights (spec 5.7 items 1 and 2)

Calm water, 60 s after a settle of 5 s. Span: the controller instants from 5 s to 65 s.

| | `poc_lqi_A` | `poc_lqi_B` |
| --- | --- | --- |
| Gate verdict | holds true | holds true |
| Reference point height, m (min, max) | 2.72874997, 2.72875011 | the same |
| Largest offset from 2.72875 m | 1.15e-7 m (band 0.05 m) | the same |
| Base line height, m (min, max) | 0.99999936, 1.00000004 | the same |
| Pitch, deg (min, max) | -3.9e-7, +5.5e-6 (band 1 deg) | the same |
| Largest offset of the reference point in the whole epoch | 1.49e-6 m, at 0.96 s | the same |
| Ticks / commands of epoch 1 | 1301 / 1301 | 1301 / 1301 |
| True states of epoch 1 | 6501, no step missing | 6501, no step missing |
| Ticks with no command / not accepted | 0 / 0 | 0 / 0 |
| "command refused" lines: epoch 1 / reset | 0 / 1 | 0 / 1 |
| Node log errors / warnings | 0 / 0 | 0 / 0 |
| Wall time per sim second | 1.37 | 1.39 |
| Document id | `0078e014dfbbf1ca` | `0078e014dfbbf1ca` |

Results: `runs/poc_lqi_A/first_loop_poc_lqi_A.json`, `runs/poc_lqi_B/first_loop_poc_lqi_B.json`;
extracts `runs/poc_lqi_A.facts.txt`, `runs/poc_lqi_B.facts.txt` (script `tmp/t9_lock.py`).

The refused line is `command refused (old epoch): epoch 0, answers step 10`. It comes at the
reset: an answer of epoch 0 after the reset, as in section 1.

The commands of the whole epoch 1 against the travel (`runs/poc_lqi_A.facts.txt`):

| Control | Smallest, largest command | Limits | Least margin |
| --- | --- | --- | --- |
| flap, deg | 1.21565, 1.21593 | -9, 15 | 10.2 |
| rake, deg | 0.43408, 0.43426 | -4, 10 | 4.4 |
| yaw, deg | -0.00703, +0.00703 | -35, 35 | 35.0 |
| shaft, rev/s | 23.24717, 23.24728 | 0, 29.17 | 5.9 |

Same inputs, same record (item 2): `compare` of A and B (`runs/cmp_poc_lqi_AB.out`): the 6501
true states and the 1301 commands are bit equal; the largest difference of each field is 0.0.

What these flights show, and what they do not show:
- The plant starts at its HS trim, and the law starts from the command that flies.
  `Lqi.start(x, u)` of pycontrol (`control/lqi.py`) sets the integrators such that the first
  command is the command that flies, but for one sample of the integral. So the commands stay at
  the HS trim (flap 1.216 deg), not at the trim of the model (1.152 deg, section 6.3), and there
  is almost no transient. The offsets of 1e-7 m are of a hold that starts in equilibrium.
- The flights show that the loop is stable at this point, with the signs and the maps of the link.
  They do not show the recovery from a disturbance. The step flights of section 4 are the only
  flights that leave the equilibrium.
- HS has no hull force. The base line stays 1.0 m above the water, so no touch is in question here.

Drift with no verdict: at 65 s the yaw is -1.9e-5 deg and the east position -1.2e-4 m.

## 4. Real-time flights (spec 5.7 items 3 and 4)

Real time (factor 1), calm water, `lqi`, 60 s. During each flight `nvidia-smi pmon` took a sample
of the GPU each 5 s (`runs/<label>.pmon`; script `tmp/t9_gpu.py`, output
`runs/gpu.facts.txt`); I ran no other command. A sample can show a program with its memory and no
load value: that is not a load of 0. The desktop programs and the editor Zed (194 MiB) are in
each sample of the four flights, with no load value; the table leaves them out. "Late steps" are steps of the plant later than their time.

| | `poc_rt` | `poc_rt_2` | `poc_rt_height` | `poc_rt_speed` |
| --- | --- | --- | --- | --- |
| Set | none | none | `height=2.92875@20` | `speed=13.889988@20` |
| Gate verdict | in_flight true | in_flight true | in_flight true, sets_done true | in_flight true, sets_done true |
| Late steps | 5881 of 6023 | 0 of 6060 | 159 of 6053 | 0 of 6059 |
| Step time, ms (mean, worst) | 13.291, 15.800 | 6.562, 6.883 | 6.659, 15.462 | 6.203, 6.850 |
| Publication time, ms (mean, worst) | 0.128, 0.522 | 0.124, 0.232 | 0.178, 5.605 | 0.121, 0.245 |
| Sim time / wall time | 60.31 / 82.68 s (0.73) | 60.70 / 60.68 s | 60.63 / 60.62 s | 60.69 / 60.67 s |
| Reference point, 5 s to 60 s, m (min, max) | 2.72874998, 2.72875011 | 2.72874997, 2.72875011 | table below | 2.72658, 2.72930 |
| Pitch, 5 s to 60 s, deg (min, max) | -3.4e-7, +5.8e-6 | -3.9e-7, +5.5e-6 | -0.140, +0.890 | -0.023, +0.046 |
| Left the band | never | never | at 20.25 s (no meaning: see below) | never |
| Largest interval between two commands | 79.05 ms | 52.27 ms | 61.95 ms | 51.96 ms |
| Intervals above 100 ms (the stale limit) | 0 | 0 | 0 | 0 |
| Largest answer time after step 0 | 4.33 ms | 2.88 ms | 8.50 ms | 2.80 ms |
| Refused lines; node log errors / warnings | 0; 0 / 0 | 0; 0 / 0 | 0; 0 / 0 | 0; 0 / 0 |
| GPU load of the plant in the epoch, mean of the samples | 42 % | 56 % | 57 % | 53 % |
| `marine-alexandria serve` on the GPU in the epoch | 914 MiB, load 54 % (39 to 67 %) | 918 MiB, no load value in a sample | 918 MiB, no load value in a sample | 918 MiB, no load value in a sample |
| Other compute programs in the epoch | none in a sample | none in a sample | two, 680 MiB each, in one sample each, no load value | none in a sample |
| GPU memory before the flight, used / free, MiB | 1803 / 14045 | 1807 / 14041 | 1807 / 14041 | 1807 / 14041 |
| Load average before / after (1 min) | 0.93 / 2.21 | 0.84 / 1.03 | 1.88 / 1.47 | 1.43 / 0.84 |

Results: `runs/<label>/realtime_<label>.json` with the raw file beside it; extract
`runs/rt.facts.txt` (script `tmp/t9_rt.py`); GPU and load `runs/<label>.head`.

- **`poc_rt` did not fly in real time.** The plant ran at 0.73 of real time. In all of this
  flight the program `marine-alexandria serve` (not of this work) used the GPU: 54 % in the
  mean of the samples. In `poc_rt_2`, the same flight 11 minutes later, it held 918 MiB
  and no sample gives a load for it, and there was no late step. The two flights are one pair with
  no control of other conditions: they agree with the shared GPU as the cause, but do not prove it.
- **`poc_rt_height` had 159 late steps**, between 32 s and 51 s, in bursts (the counter
  `late_steps` of `/diagnostics` in the raw file: 0 until 32 s, 6 at 33.4 s, 107 at 41.5 s, 159 at
  50.5 s, and no more after it). The
  samples each 5 s show two more compute programs (`python`, not of this work), each with 680 MiB
  and no load value, each in one sample only: pid 459173 at 15:38:02 (sim time about 39 to 40 s)
  and pid 459413 at 15:38:13 (about 50 to 51 s). Sim time 0 was at about 15:37:23, from the
  monotonic times of the raw file; the error is about 1 s. The two are inside the bursts: the
  counter goes from 26 at 38.5 s to 107 at 41.5 s, and from 107 to 159 between 41.5 s and 50.5 s
  (122 at 49.5 s). They agree with a shared GPU as the cause, but do not prove it. The first 6 late
  steps (seen at 33.4 s) have no such program in a sample.
- The morning measure with the trim controller and no FS2 node (`measure/RESULTS.md`): 0 late
  steps of 6067, step mean 6.550 ms, worst 7.077 ms.
- `poc_rt_2` against the lockstep flight `poc_lqi_A` (`runs/more.facts.txt`, script
  `tmp/t9_more.py`): the 1235 true states at the controller instants and the 1235 commands that
  both files have are bit equal. `poc_rt` differs from step 10 on; the largest difference of a
  command is 1.1e-6 (rad or rev/s).
- The plant used 808 MiB of GPU memory and 0.71 CPUs, the controller 0.061 CPUs (`poc_rt_2`).
- The plant health lines were at level 1 only: `viscous_setting`, `drag_table_low_confidence`,
  `drag_table_open_sweep`, `wave_part_unsteady`.

The steps. The sizes are those of the spec; no source gives a limit for the response, so there is
no pass limit. Each set was sent at 20.0 s, answered and successful. Windows and responses:
`runs/poc_rt_height.windows.txt`, `runs/poc_rt_speed.windows.txt` (script `tmp/t9_steps.py`).

Height step, 2.72875 to 2.92875 m:

| Window, s | Reference point, m (min / max / mean) | Base line, m (min / max) | Pitch, deg (min / max) | Surge, m/s (min / max) | Flap, deg | Rake, deg | Shaft, rev/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 15-20 | 2.72875 / 2.72875 / 2.72875 | 1.00000 / 1.00000 | 0.0000 / 0.0000 | 12.861 / 12.861 | 1.216 | 0.434 | 23.247 |
| 20-25 | 2.72875 / 2.97290 / 2.92479 | 1.00000 / 1.25084 | -0.1399 / +0.8902 | 12.687 / 12.909 | 0.864 to 14.142 | -3.141 to 2.882 | 23.168 to 24.999 |
| 25-30 | 2.92876 / 2.92999 / 2.92905 | 1.20064 / 1.20411 | -0.0253 / -0.0056 | 12.861 / 12.903 | 1.445 to 1.479 | 0.534 to 0.561 | 23.171 to 23.269 |
| 30-35 | 2.92874 / 2.92875 / 2.92874 | 1.20022 / 1.20063 | -0.0055 / -0.0020 | 12.859 / 12.861 | 1.473 to 1.479 | 0.560 to 0.562 | 23.269 to 23.275 |
| 35-60 | 2.92875 / 2.92875 / 2.92875 | 1.20000 / 1.20022 | -0.0020 / -0.0000 | 12.861 / 12.861 | 1.469 to 1.473 | 0.558 to 0.560 | 23.271 to 23.272 |

The reference point has 10 % of the step 0.20 s after the set and 90 % after 0.65 s. The peak is
2.97290 m (22 % of the step above the new height) at 1.20 s, and it stays in +-5 % of the step
after 2.75 s. The first command after the set (20.05 s) is the largest: flap 14.142 deg (0.858 deg
from the limit 15) and rake -3.141 deg (0.859 deg from the limit -4), for one period; the
next flap command is 6.499 deg (`runs/more.facts.txt`). No command is at a limit. The band
verdict of this flight has no meaning: the new height is outside the band of the trim height.

Speed step, 12.861 to 13.890 m/s (25 to 27 kt):

| Window, s | Speed, m/s (min / max / mean) | Reference point, m (min / max) | Base line, m (min / max) | Pitch, deg (min / max) | Flap, deg | Rake, deg | Shaft, rev/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 15-20 | 12.86111 / 12.86111 / 12.86111 | 2.72875 / 2.72875 | 1.00000 / 1.00000 | 0.0000 / 0.0000 | 1.216 | 0.434 | 23.247 |
| 20-25 | 12.86111 / 14.04001 / 13.55340 | 2.72658 / 2.72905 | 0.99312 / 1.00288 | -0.0230 / +0.0463 | -0.295 to 1.216 | -0.118 to 0.910 | 23.247 to 29.170 |
| 25-30 | 13.89584 / 14.03951 / 13.96089 | 2.72880 / 2.72930 | 1.00061 / 1.00295 | -0.0227 / -0.0050 | -0.284 to -0.148 | -0.142 to -0.074 | 24.076 to 24.341 |
| 30-35 | 13.88554 / 13.89529 / 13.88747 | 2.72873 / 2.72879 | 1.00017 / 1.00059 | -0.0049 / -0.0016 | -0.150 to -0.144 | -0.073 to -0.060 | 24.343 to 24.377 |
| 35-60 | 13.88812 / 13.89012 | 2.72874 / 2.72875 | 1.00000 / 1.00017 | -0.0016 / -0.0000 | -0.154 to -0.150 | -0.065 to -0.061 | 24.368 to 24.374 |

The speed has 10 % of the step 0.90 s after the set and 90 % after 2.80 s. The peak is 14.040 m/s
(15 % of the step above the new speed) at 4.85 s, and it stays in +-5 % of the step after 7.85 s.
**The shaft command is at its limit 29.17 rev/s** for 11 commands, from 20.80 s to 21.30 s
(`runs/more.facts.txt`). The height stays in 2.2 mm of its setpoint. FS2 has a slew limit on the
speed reference (`SPEED_SLEW`, 0.8 m/s2, `fcs_vessels/poc/control.py`); its value was not changed.

## 5. The SiFly and the MiniPOC against the before set (spec 5.7 item 5)

The four lockstep flights of section 1, flown again with the same arguments on HS `7e1496ab` and
FS2 `95144f7d`, and compared with the files of `before/` (`compare`, output
`runs/cmp_<label>.out`, log `runs/line5.log`):

| Label | Holds | True states, before / after | Commands, before / after | Largest difference of each field | Document id |
| --- | --- | --- | --- | --- | --- |
| `sifly_tracking` | true | 13001 / 13001, bit equal | 1301 / 1301, bit equal | 0.0 | `582066a299e10f1c` |
| `sifly_lqi` | true | 13001 / 13001, bit equal | 1301 / 1301, bit equal | 0.0 | `bacfb5055927df56` |
| `minipoc_lqi` | true | 13001 / 13001, bit equal | 1301 / 1301, bit equal | 0.0 | `fe4d999fb799c6a4` |
| `minipoc_tracking` | true | 13001 / 13001, bit equal | 1301 / 1301, bit equal | 0.0 | `25d0a861a43d785f` |

The document ids are those of section 1. Results: `runs/<label>/first_loop_<label>.json`. This is
a statement on the direct loop in lockstep only: the contract loop, `desk_gate.py` and these two
vessels in real time were not flown.

## 6. The model of the HS craft in FS2 (spec 5.7 item 6)

FS2 results, all under `packages/fcs-vessels/src/fcs_vessels/poc/results/` of FS2 `95144f7d`:
`hs_comparison.json` (the model against the HS records, before and after the fit),
`hs_identify_record.json` (the fit), `hs_coefficients.json`, `hs_lateral.json`,
`hs_hydrostatics.json`. The tables below come from the first two (script `tmp/t9_docdata.py`,
output `runs/docdata.txt`).

The HS records: 15 trims (20, 25, 30 kt at 0.6, 0.8, 1.0, 1.2, 1.4 m of base line), pitch 0, five
files of 3 trims, made at HS `71bcce5f` (`record/poc_hs_record_h0600.json` to `_h1400.json`; the
same bytes are the FS2 assets `assets/poc/hs_identification_record_h*.json`). sha256, first 8
digits, from 0.6 to 1.4 m: `d00066ed`, `276f3266`, `06092ee6`, `1cd0f8db`, `236b0bdb`. The record
names HS `71bcce5f`; from there to the flown commit `7e1496ab` no file of `src/`, `vessels/` or
`scripts/` changed.

### 6.1 Cost and entries beyond one tolerance

The fit reads 25 entries at 15 trims (375) and the balance rows X, Z and M (45).

| | Cost | Entries beyond 1 tolerance | Balance rows beyond 1 tolerance |
| --- | --- | --- | --- |
| Coefficients of 2026-11-22 (before) | 2925.53 | 114 of 375 | 42 of 45 (X 15, Z 15, M 12) |
| Fitted coefficients (after) | 176.34 | 56 of 375 | 19 of 45 (X 1, Z 8, M 10) |

The fit: status 2 (`ftol`), 6 evaluations. Entries held out for spread: 0; the largest spread
bound is 0.333 tolerances (K over p, 25 kt, 1.2 m).

| Entries beyond 1 tolerance | X, Z, M | Y, K, N | 20 kt | 25 kt | 30 kt |
| --- | --- | --- | --- | --- | --- |
| Before | 54 | 60 | 44 | 33 | 37 |
| After | 7 | 49 | 26 | 16 | 14 |

By entry, before to after: Y over flap_d 15 to 15, Y over p 15 to 9, Y over r 7 to 7, K over
flap_d 8 to 0, K over p 5 to 4, K over r 2 to 2, N over p 4 to 9, N over r 4 to 3, Z over w 12 to
2, Z over flap 9 to 4, Z over rake 5 to 0, M over flap 9 to 1, M over rake 5 to 0, X over flap 12
to 0, X over w 2 to 0. All other entries are within 1 tolerance at each trim, before and after.

Signs: flap and rake in the rows Z and M and yaw in the rows Y and N have the same sign in the
model and in the records at the 15 trims, before and after. So the scales flap +1, rake +1 and
yaw -1 are proven.

### 6.2 The known gaps

`HS_KNOWN_GAPS` (FS2 `fcs_vessels/poc/hs.py`) has the 56 entries, and `HS_BALANCE_GAPS` the 19
balance rows, each "cause not measured". The ten worst entries after the fit (1 is the tolerance):

| kt | Base line, m | Row | Column | Miss |
| --- | --- | --- | --- | --- |
| 30 | 0.6 | Y | flap_d | +4.26 |
| 30 | 0.8 | Y | flap_d | +3.81 |
| 25 | 0.6 | Y | flap_d | +3.35 |
| 30 | 0.6 | N | p | -3.21 |
| 25 | 0.8 | Y | flap_d | +3.05 |
| 30 | 1.0 | Y | flap_d | +2.87 |
| 20 | 0.6 | Y | flap_d | +2.66 |
| 20 | 0.8 | Y | flap_d | +2.53 |
| 25 | 1.0 | Y | flap_d | +2.46 |
| 25 | 0.6 | N | p | -2.42 |

The worst balance rows: Z at 30 kt, 1.4 m +4.83; M at 30 kt, 1.4 m -3.14; M at 25 kt, 0.6 m +2.73.

**The lateral rows are weak.** The side force per differential flap (Y over flap_d) is beyond its
tolerance at all 15 trims, and the fit does not make this count smaller. The yaw moment per roll
rate (N over p) is beyond at 9 trims, against 4 before the fit. Cause not measured. The
gains that flew come from a model with these terms, but no flight tests them: no turn was asked,
and the port and starboard flap commands differ by less than 4e-4 deg in each POC flight.

### 6.3 The trims, model against HS

Level trims at pitch 0 (flap and rake in deg, shaft in rev/s). "Before" has the coefficients of
2026-11-22 with the buoyancy of the records.

| kt | Base line, m | HS flap / rake / shaft | Model before | Model after |
| --- | --- | --- | --- | --- |
| 20 | 0.6 | 6.354 / 2.039 / 21.156 | 5.758 / 2.433 / 22.319 | 6.264 / 2.379 / 21.302 |
| 20 | 0.8 | 6.564 / 2.209 / 21.287 | 6.010 / 2.440 / 22.391 | 6.502 / 2.394 / 21.333 |
| 20 | 1.0 | 6.880 / 2.382 / 21.430 | 6.383 / 2.443 / 22.516 | 6.849 / 2.408 / 21.401 |
| 20 | 1.2 | 7.413 / 2.619 / 21.670 | 6.997 / 2.439 / 22.732 | 7.417 / 2.422 / 21.530 |
| 20 | 1.4 | 8.273 / 2.879 / 22.036 | 8.179 / 2.428 / 23.147 | 8.492 / 2.444 / 21.795 |
| 25 | 0.6 | 0.962 / 0.231 / 23.286 | 0.234 / 0.797 / 23.691 | 0.844 / 0.462 / 23.393 |
| 25 | 0.8 | 1.066 / 0.330 / 23.268 | 0.357 / 0.799 / 23.664 | 0.969 / 0.469 / 23.345 |
| 25 | 1.0 | 1.216 / 0.434 / 23.247 | 0.538 / 0.799 / 23.667 | 1.152 / 0.476 / 23.318 |
| 25 | 1.2 | 1.470 / 0.558 / 23.271 | 0.835 / 0.795 / 23.720 | 1.454 / 0.484 / 23.323 |
| 25 | 1.4 | 1.878 / 0.690 / 23.354 | 1.403 / 0.788 / 23.883 | 2.027 / 0.497 / 23.397 |
| 30 | 0.6 | -1.841 / -0.648 / 26.492 | -2.403 / -0.102 / 26.372 | -1.886 / -0.568 / 26.439 |
| 30 | 0.8 | -1.776 / -0.599 / 26.387 | -2.328 / -0.103 / 26.279 | -1.807 / -0.565 / 26.337 |
| 30 | 1.0 | -1.688 / -0.584 / 26.278 | -2.218 / -0.106 / 26.200 | -1.692 / -0.562 / 26.245 |
| 30 | 1.2 | -1.540 / -0.466 / 26.207 | -2.036 / -0.111 / 26.149 | -1.502 / -0.558 / 26.169 |
| 30 | 1.4 | -1.301 / -0.395 / 26.158 | -1.688 / -0.120 / 26.152 | -1.139 / -0.551 / 26.124 |

The largest difference, model against HS: before 0.728 deg of flap, 0.566 deg of rake, 1.163 rev/s;
after 0.220 deg, 0.434 deg, 0.240 rev/s. No tolerance for a trim is stated. The rake of the
fitted model almost does not change with the height (25 kt: 0.462 to 0.497 deg); the rake of HS
does (0.231 to 0.690 deg). Cause not measured.

### 6.4 The fitted coefficients

| Coefficient | Start (2026-11-22, fcs-sim) | Fitted |
| --- | --- | --- |
| `front_cla` | 0.0890014 | 0.083174 |
| `rear_cla` | 0.0875671 | 0.0814921 |
| `k_flap` | 0.0630238 | 0.0612166 |
| `k_flap2` | -0.000895785 | -0.000506943 |
| `cm_flap` | -0.0089305 | -0.00124855 |
| `front_cl0` | 0.531376 | 0.494734 |
| `rear_cl0` | 0.220026 | 0.240542 |
| `front_k_polar` | 0.0837831 | 0.0535006 |
| `front_cl_md` | 0.0382318 | -0.0548247 |
| `front_step` | 0.796148 | 0.872576 |
| `front_linear` | 0.71666 | 0.781377 |
| `rudder_roll` | 1.0737 | 1.50212 |

The singular values go from 1305.3 to 1.347 (the four smallest: 7.108, 5.395, 1.764, 1.347). The
fit has no bounds.

**`cm_flap` and `front_cl_md` are weakly determined.** Their linear standard deviation is 0.0013
(value -0.00125) and 0.017 (value -0.055), if each residual has an error of 1 tolerance (an
assumption, not a measured error). So the fitted `cm_flap` cannot be told from 0. The two are
coupled: with `front_cl_md` held at its start value, `cm_flap` goes to +0.0011. Do not read them
as physical values of the foil. Source: `sdd-records/task-7-review.md`, risk 3.

### 6.5 The LQI grid on the HS model

The HS plan of `lqi` uses the full FS2 grid: 18 to 32 kt in steps of 2 kt by -8 to 8 deg/s in
steps of 4 deg/s, 40 points, at pitch 0 and base line 1.0 m. Points left out: none. Each point has
a trim inside the travel and the shaft limits, and pycontrol accepts the whole grid; the largest
spectral radius is 0.99229. Source: `tmp/t8_grid.log` and `sdd-records/task-8-report.md` (the table
of the 40 points); a slow test of FS2 (`packages/fcs-vessels/tests/test_poc_hs.py`)
finds the grid again.

| kt | Flap at 0 / +-8 deg/s, deg | Rake at 0 / +-8 deg/s (the smaller, the larger of the two sides), deg | Yaw at +-8 deg/s, deg | Shaft at 0 / +-8 deg/s, rev/s | Shaft margin at +-8 deg/s, rev/s |
| --- | --- | --- | --- | --- | --- |
| 18 | 10.955 / 11.173 | 3.684 / 1.943, 4.300 | 3.663 | 21.141 / 21.338 | 7.83 |
| 20 | 6.849 / 7.109 | 2.408 / 1.178, 2.443 | 3.340 | 21.401 / 21.617 | 7.55 |
| 22 | 4.021 / 4.312 | 1.473 / 0.596, 1.128 | 3.087 | 21.993 / 22.225 | 6.95 |
| 24 | 1.973 / 2.291 | 0.767 / 0.150, 0.156 | 2.879 | 22.829 / 23.072 | 6.10 |
| 26 | 0.435 / 0.778 | 0.219 / -0.592, -0.190 | 2.708 | 23.845 / 24.094 | 5.08 |
| 28 | -0.753 / -0.385 | -0.214 / -1.188, -0.446 | 2.553 | 24.995 / 25.246 | 3.92 |
| 30 | -1.692 / -1.297 | -0.562 / -1.679, -0.634 | 2.413 | 26.245 / 26.492 | 2.68 |
| 32 | -2.448 / -2.025 | -0.847 / -2.093, -0.764 | 2.277 | 27.570 / 27.809 | 1.36 |

Limits of this grid:
- "Good" is a statement on the model with these gains. It is not a statement on the HS plant.
- The records hold straight flight at 20 to 30 kt. All the turn points, and the points at 18 and
  32 kt, are outside the records. The turn points also use the weak lateral rows (6.2).
- The setpoint `turn_rate` goes to +-16 deg/s. Above 8 deg/s the law holds the operating point and
  the gains of 8 deg/s. This was not checked on the HS model.
- The smallest margin is 1.36 rev/s of shaft (32 kt, +-8 deg/s).

### 6.6 What did not move

- `git diff 8b0356e8 -- records/results/minipoc.json` in FS2 is empty. In
  `records/results/poc.json` the diff has the five new `hs_*` entries and the `names` text only.
- `JAX_PLATFORMS=cpu pixi run -e ros python -m fcs_vessels.refresh poc --check` on FS2 `95144f7d`:
  the 18 results are `fresh`, exit 0, 27 s, 3.1 GB of memory at most
  (`runs/refresh_poc_check.log`). For the five `hs_*` results `fresh` says little: their registry
  rows have no key to compare (`depends=()`). Their guard is the stamp with the digests of the
  records (the test `packages/fcs-vessels/tests/test_poc_identify_hs.py`).
- The MiniPOC fit gives the same five values, bit for bit, before and after the lift of the shared
  part (`sdd-records/task-1-report.md`; `guard/minipoc_hs_values.py`).

## 7. The whole tiers (spec 5.7 item 7)

Each tier ran one time, one at a time, under the 16 GB memory scope, on the final tree of the code:
HS `1459f898`, FS2 `95144f7d` (after the fix wave of the final review; the HS commits after
`1459f898` change this document only). `HS_STORE`, `HS_STORE_SIFLY`, `HS_STORE_POC` and
`FCS_SANDBOX2` were set. Script `tmp/tiers.sh`; logs `tiers/<tier>.log`, `tiers/summary.txt`.

| Tree | Tier | Command | Result | Wall |
| --- | --- | --- | --- | --- |
| HS | test-all | `pixi run test-all` | 4766 passed, 1 skipped, 24 xfailed | 739 s |
| HS | test-ros | `pixi run -e ros test-ros` | 177 passed | 86 s |
| FS2 | apps | `pixi run -e ros test apps` | CPU 470 passed, 11 skipped; GPU 9 passed | 238 s |
| FS2 | vessels | `pixi run -e ros test vessels` | CPU 1104 passed, 3 skipped, 7 xfailed; GPU no test | 254 s |
| FS2 | vessels, `slow` | `test vessels -m slow` on the POC and MiniPOC files of this work | 4 passed | 59 s |

`test vessels` leaves out the tests marked `slow`, so the `slow` tests of the changed files ran
apart (`tiers/fs2-vessels-slow.log`). The FS2 tier `sim` did not run: no file of fcs-sim changed.
The HS reference tier (`test-reference`) did not run; its new test, the record script on the POC
with one trim, passed one time in Task 5 (130 s).

## 8. Stated gaps, rulings and open points

### 8.1 Stated gaps

Gaps of the HS set (spec 5.3; `hs_comparison.json`, `stated`):
- The terms that the fit does not touch stay measurements of the fcs-sim plant on the July foil
  file: the spans, chords and surface geometry, `SECTION_CD0`, `REAR_DRAG`, `RUDDER_DRAG`, the hinge
  position, the added mass, `SIDE_SLOPE`, `CONTROL_SLOPE`, `WASH`, `STRIP_WASH`, `ANTISYMMETRIC`,
  `FLAP_THEODORSEN` and the pod drag. The buoyancy is that of the records.
- The lateral place of the foils: 8.0 mm for the front foil, 0.3 mm for the aft foil.
- Gravity: 9.81 m/s2 in the model, 9.80665 in HS (100.5 N on 30 t).
- The model has the Coriolis term of the added mass of the pods; HS has none.
- The joint order: in HS the yaw joint carries the rake joint; in the model the rake hinge carries
  the yaw hinge. Its effect is not measured.
- The Gomboc rate limit of +-10 deg/s: no side has it. The first commands of the height step
  (section 4) go from 1.2 to 14.1 deg of flap in one period of 0.05 s, so this limit would change
  that flight. How much is not measured.
- The records have a residual in the rows that a straight trim does not solve: K from 5.77 to
  7.29 N m. Cause not measured.

Gaps of the plant and of the flights:
- These flights had no hull force. The POC has its hulls since 2026-12-24 (`hull.md`, section 7).
  The touch rule of the gate reads the body origin only (the base line at the transom).
- The limits of the flights are in section 3, of the lateral rows in 6.2, of the grid in 6.5.
- The weights of the LQI and `SPEED_SLEW` are those of the fcs-sim POC. They were not changed.
- The five records, the step flights and the grid are in calm water.

### 8.2 Rulings

Rulings that a reader needs, open for Denis. All rulings: `sdd-records/progress.md`,
`sdd-records/builder-rulings.md`, and the plan (section "Rulings of the plan").

| Ruling | Cost if wrong |
| --- | --- |
| Plan 2: the MiniPOC results are not written again; the guard is one run before and one after the lift with the same values, bit for bit | a change that only a new result file shows is not seen |
| Plan 5: the LQI grid is found one time and stored as constants; a slow test finds it again | a change of the model with no run of the slow test keeps an old grid |
| Plan 6: the gate refuses a strategy that the vessel does not name | none seen |
| Plan 8: the records and the flights of the POC use a copy of the store | none; the kept store gets no new trim |
| Plan 10: gravity stays 9.81 in the HS build of the model | 100.5 N of weight on 30 t |
| Plan 11: the FS2 tier `sim` is not run at the end | a fault in fcs-sim is not seen; no file of it changed |
| Controller: the identification ran two times, first to find the known gaps, then with the gaps written; the fits are bit equal | none; some minutes of CPU |
| Controller: tasks 0, 3, 4, 5, 6 and 8 were reviewed by the controller, with no separate reviewer; the final review then read their code in full | none seen: one fault of a line length, repaired |
| Controller: the whole tiers ran after the final review | none: no tier failed |
| Task 2: `Values` has nine fields; the lateral places and gravity stay out | the 8.0 mm, 0.3 mm and 100.5 N above |
| Task 2: `identify.inside_travel` stays on the fcs-sim travel | a later HS use of `held_out_points` would clip the flap at -10 deg and the yaw at +-15 deg |
| Task 7: each known gap has the reason "cause not measured" | none; the comparison shows no cause |
| Task 8: a point of the grid is judged with its own gains, and the whole grid by `schedule` | a rectangle that only the gains of the neighbours refuse is found by the slow test only |
| Task 8: the HS grid constants are the FS2 grid objects, not copies | a change of the FS2 grid changes the HS grid; the slow test then checks it |
| Task 9: the plain real-time flight was flown a second time, because the plant of the first ran at 0.73 of real time; the two are reported | none; a reader who takes only `poc_rt_2` does not see the effect of a shared GPU |

### 8.3 Open points

- The late steps of `poc_rt_height` (section 4): two other programs were on the GPU in the bursts.
  This agrees with a shared GPU as the cause, but does not prove it; the first 6 late steps have no
  such program in a sample.
- The shaft command at its limit in a speed step of +2 kt (section 4).
- The lateral rows of the model (6.2), before turns are flown on the HS plant.
- After project 3 (spec 8): `mpc` and `mpc_lqi` on the HS plant; turns and the low end of the
  speed range; the two points at 35 kt (`poc_craft.md` 11.5); a flight in a sea; the sensors path;
  the Gomboc rate limits; a hull force; when fcs-sim loses its POC plant; the terms of the model
  that are still measurements of fcs-sim.

## 9. To watch a POC flight in the desk

Four programs, each in its terminal. `README.md`, "The live desk", gives the one-time setup of the
environments `ros`, `studio` and `desk`.

```sh
# 1. HS root: the zenoh router
pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd
# 2. HS root: the POC plant, real time
HS_STORE=<store with the POC tables> \
  pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/poc/plant.py controller:=direct
# 3. FS2 root (branch hs3-contract): the controller node
RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu \
  pixi run --locked -e ros ros2 run fcs_controller_node poc --ros-args -p strategy:=lqi
# 4. HS root: the desk of the craft file
pixi run -e studio hs desk vessels/poc/poc.py
```

A setpoint while it flies (FS2 root; the HS environment has no `ros2 param`):

```sh
RMW_IMPLEMENTATION=rmw_zenoh_cpp pixi run --locked -e ros ros2 param set /fcs_poc_controller height 2.92875
```

`strategy:=lqi` is necessary: the default of the FS2 POC is `mpc`, and the node refuses it on the
HS plant. Tried on 2026-12-22 (`runs/desk_try/`, script `tmp/t9_desk.sh`): programs 1 to 3, and in
place of 4 the launch file that `hs desk` starts (`ros2 launch hs_scene desk.launch.py
craft:=vessels/poc/poc.py`). The scene node said "the ids of the scene and of the plant run
agree", `/tf` had the body, the two yaw frames, the two rake frames and the two flaps, and the base
line stayed at 1.0 m. The `param set` line was tried in one more run of programs 1 to 3
(`tmp/t9_desk3.sh`): the base line went to 1.200 m. The page itself (`hs desk` and a browser) was
not tried. With the page open on this machine the plant can have late steps
(`live_desk.md` sections 3.5 and 4).

## 10. The time step of 12.5 ms

Sections 1 to 8 are at a time step of 10 ms. On 2026-12-22 the step of `vessels/poc/poc.py` became
12.5 ms (4 steps in one controller period). The chordwise counts are now in the craft file, with
the values that the rule gave at 10 ms: at 12.5 ms the rule gives longer rings, and the
`step_ratio` gate of the elevators fails at 15 kt (0.4986, limit 0.5). The mesh does not change:
364 rings, 82 strips. Each gate passes from 15 to 35 kt. At 15 ms with the same counts the
`step_ratio` gate fails at 35 kt (front strut 2.118, limit 2).

The reason: the laptop GPU (NVIDIA RTX A2000 8 GB, power limit 40 W) does not hold real time. The
velocity that the wake induces (kernel `wake_chunks`) took 14.4 ms of the 19.2 ms of GPU time of a
step of 10 ms.

`scripts/measure_step.py --craft poc` on that GPU, Warp 1.20.1:

| | 10 ms | 12.5 ms |
| --- | --- | --- |
| Step time, p50 / p99 | 19.535 / 19.834 ms | 15.414 / 15.655 ms |
| Time step over p50 | 0.51 | 0.81 |
| Rows of the wake buffer | 277 | 222 |
| Trim at 25 kt: rake / flap / shaft | 0.434 deg / 1.216 deg / 23.247 rev/s | 0.433 deg / 1.220 deg / 23.249 rev/s |

One lockstep flight at each step on the same machine (`first-loop`, `lqi`, settle 5 s, the sets
`height=2.92875@8` and `speed=13.889988@22`; compared to 30 s at the controller instants). In both
flights the first command after each set is at 8.05 s and 22.05 s, no step is missing and the node
log has no error.

| | 10 ms | 12.5 ms |
| --- | --- | --- |
| Height step: 10 % / 90 % of the step after | 0.156 / 0.643 s | 0.154 / 0.644 s |
| Height step: peak of the reference point | 2.9729 m at 1.20 s | 2.9725 m at 1.25 s |
| Height step: in +-5 % of the step after | 2.70 s | 2.70 s |
| Height step: pitch, min / max | -0.140 / +0.890 deg | -0.137 / +0.886 deg |
| Height step: flap command, min / max | 0.864 / 14.142 deg | 0.879 / 14.146 deg |
| Height step: rake command, min / max | -3.141 / 2.882 deg | -3.142 / 2.893 deg |
| Speed step: largest surge | 14.0443 m/s | 14.0443 m/s |
| Speed step: reference point, min / max | 2.92680 / 2.92934 m | 2.92680 / 2.92934 m |

The largest difference between the two flights at one instant: height 0.8 mm, pitch 0.0052 deg,
surge 0.0012 m/s, flap 0.062 deg, rake 0.046 deg, shaft 0.010 rev/s. No source gives a limit for
these differences. The result files are not kept.

Not measured at 12.5 ms: a real-time flight, turns, a sea, the ends of the speed band in flight,
and the records that the FS2 model is fitted on (section 6; they are at 10 ms).

## 11. Two times the rings on the rudders and elevators (2027-01-01): not kept

(Section 12 keeps 8 rings on the rudders only. "The craft file" in this section is the file before that change.)

The mesh of the craft file makes the yaw damping about 30 % too high
(`docs/superpowers/specs/2027-01-01-hydraulic-linear-load-design.md`, section 5). This section tries 6 rings along the
chord of each elevator and 8 of each rudder (3 and 4 in the craft file), at the same step of 12.5 ms.

The port yaw turned by 1 deg at 1 and 3 Hz, 35 kt, against 12 and 16 rings at 3.1 ms:

| Rings, elevator and rudder | Step, ms | Yaw damping | Yaw load | Rake damping | Rake load |
| --- | --- | --- | --- | --- | --- |
| 3 and 4 (the craft file) | 12.5 | 1.30 to 1.32 | 1.01 to 1.09 | 1.03 | 0.98 to 0.99 |
| 6 and 7 | 12.5 | 1.15 to 1.16 | 1.01 to 1.02 | 1.08 | 0.98 to 1.00 |
| 6 and 8 | 12.5 | 1.12 to 1.13 | 1.00 | 1.08 | 0.98 to 1.00 |
| 6 and 8 | 3.1 | 1.14 | 1.02 to 1.07 | 0.99 | 1.01 |

The mean lift at 12.5 ms is 0.96 to 0.97 of the fine mesh with 3 and 4 rings, and 1.01 to 1.02 with 6 and 8.

Two mesh gates refuse 6 and 8 rings. `step_ratio` is 3.48 at 35 kt (limit 2); the last two rows show that a step 4 times
shorter moves the damping by 9 % and the load by 7 % at most. `ring_aspect` is 4.07 on the rudders (limit 4.04); 11
strips on each rudder in place of 10 pass it. The flights below have 6 and 8 rings, 11 strips on each rudder (572
rings, 88 strips) and the limit 3.5 for `step_ratio`.

| | Craft file (364 rings) | Finer (572 rings) |
| --- | --- | --- |
| Usual step, calm, ms (RTX 5060 Ti) | 1.79 | 2.76 |
| Usual step, waves of 1 m, ms | 2.31 | 3.49 |
| Trim at 25 kt: rake / flap / shaft | 0.366 deg / 1.221 deg / 23.295 rev/s | 0.325 deg / 1.227 deg / 23.296 rev/s |

Flights of 40 s with `mpc` and the hydraulic model (`plant_hydraulic.py`). "Pump off": the pump stops at 10 s and the
safe state follows. The accelerations are those of `scripts/failure_flights.py`: in the horizontal plane of the
earth / in the plane of the deck. The difference with the pump off is that of the first 12 s.

| Flight | Craft file, g | Finer, g | Largest difference: height, pitch, roll |
| --- | --- | --- | --- |
| Turn of 8 deg/s | 0.185 / 0.027 | 0.185 / 0.027 | 1 mm, 0.02 deg, 0.00 deg |
| Turn, pump off | 0.185 / 0.206 | 0.185 / 0.205 | 1 mm, 0.02 deg, 0.00 deg |
| Sea of 1 m, 5 s | 0.086 / 0.088 | 0.085 / 0.089 | 5 mm, 0.05 deg, 0.04 deg |
| Sea, pump off | 0.174 / 0.212 | 0.173 / 0.212 | 10 mm, 0.04 deg, 0.05 deg |

So the finer mesh costs 1.0 to 1.2 ms in each step and the boat flies the same. The craft file keeps 3 and 4 rings. Use the
finer mesh for a study of the yaw actuators alone.

**The nonlinear section lift in the same turn.** With `Solve(lift="coupled")` on the finer mesh, the turn is the same as
with `"factors"` to 1 mm and 0.0001 g. With the pump off: 7 mm, 0.04 deg of roll and 0.004 g over the whole flight, with the
same largest values (0.185 / 0.205 g). No stall line and no residual line of the coupling came. These flights do
not show what a stalled foil does.

Scripts and the patch of the craft file: `~/claude-scratch/2027-01-01/aft-rings/` (`ratio.py`, `time.py`, `fly.py`,
`aft_rings.patch`).

## 12. Eight rings on the rudders only (2027-01-01): in the craft file

Section 11 changed the rudders and the elevators together. This section changes them one at a time. The port yaw turned by
1 deg at 1 and 3 Hz, step 12.5 ms, against 12 rings (elevator) and 16 rings (rudder) at 3.1 ms:

| Rings, elevator and rudder | Total | Speed, kt | Yaw damping | Yaw load | Mean lift |
| --- | --- | --- | --- | --- | --- |
| 3 and 4 (before) | 364 | 35 | 1.30 to 1.32 | 1.01 to 1.09 | 0.96 |
| 3 and 5 | 380 | 35 | 1.23 to 1.25 | 1.01 to 1.06 | 0.96 |
| 3 and 6 | 396 | 35 | 1.18 to 1.20 | 1.01 to 1.04 | 0.96 |
| 3 and 7 | 426 | 35 | 1.14 to 1.16 | 1.01 to 1.02 | 0.96 |
| **3 and 8 (the craft file)** | 476 | 35 | 1.11 to 1.12 | 1.00 | 0.96 |
| 3 and 8, step 3.1 ms | 476 | 35 | 1.13 to 1.14 | 1.02 to 1.07 | 1.02 |
| 6 and 4 | 460 | 35 | 1.30 to 1.33 | 1.01 to 1.09 | 1.01 |
| 6 and 8 | 572 | 35 | 1.11 to 1.12 | 1.00 | 1.01 |
| 3 and 8 (the craft file) | 476 | 25 | 1.08 to 1.09 | 1.00 | 0.99 to 1.00 |

The rudder rings set the yaw damping and the elevator rings do not. The elevator rings set the mean lift, which stays 4 %
low at 35 kt. The rake damping (1.03) and the rake load (0.98 to 0.99) do not change with the rudder rings.

**Gates.** With 5 rings or more, `step_ratio` of the rudders is above its default limit of 2 (8 rings: 3.41 at 35 kt). The
craft file has the limit 3.5. It has no source: a step 4 times shorter moves the yaw damping by 2 % and the load by
7 % at most. The limit is for all the parts of the POC. Each rudder has 11 strips (10 before): with 10 strips, `ring_aspect`
is 4.07 (limit 4.04). The mesh has 476 rings and 88 strips (364 and 82 before).

| Usual step, ms (RTX 5060 Ti) | 4 rudder rings | 8 rudder rings |
| --- | --- | --- |
| Calm, 25 kt | 1.82 | 2.17 |
| Waves of 1 m | 2.54 | 2.89 |
| Crash | 1.92 | 2.23 |

The laptop is not measured. The four flights of section 11 (turn and sea, with the pump on and off) are the same as with 4
rudder rings to 3 mm, 0.03 deg and 0.001 g over the 40 s.

Scripts: `~/claude-scratch/2027-01-01/aft-rings/` (`rud.py`, `rud25.py`, `rgates.py`, `rtime.py`, `flyr.py`).
