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
