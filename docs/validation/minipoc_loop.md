# The checks of the MiniPOC loop

Design: `docs/superpowers/specs/2026-12-20-minipoc-poc-loop-design.md`. Plan:
`docs/superpowers/plans/2026-12-20-minipoc-loop.md`. Each section holds the results of one step
of the plan. Each number comes from the JSON file that the section names.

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
