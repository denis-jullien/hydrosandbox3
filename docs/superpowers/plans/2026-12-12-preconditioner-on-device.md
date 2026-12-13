# The Preconditioner Made Again on the Device: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Warp march near the free surface holds real time: the own blocks of the
preconditioner are made again on the device, in the step, when the dry set of a group changed,
and by the same kernel when a solve missed the band.

**Architecture:** One new kernel (`invert_blocks`, Gauss-Jordan with a row pivot, one thread
block for each rigid group) runs in the step graph after the matrix is complete and before the
solve. It does nothing unless the dry flags of a group differ from the dry flags at which the
preconditioner was made, or a force flag is set. The hold on a missed band stays; its second
run sets the force flag in place of the host `group_inverse`. The state keeps the
preconditioner, its dry set and its place together.

**Tech Stack:** Python 3, NumPy, Warp (CUDA), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-12-12-preconditioner-on-device-design.md`. Read it
first. The measured prototype is the branch `precond-prototype` (head 2c4d93c, worktree
`~/claude-scratch/2026-12-12/precond-plan/worktree`): read it, take code from it, but it is a
study: no `PROTOTYPE` comment, no environment variable and no trigger other than those of the
spec goes to the build. Its report: `~/claude-scratch/2026-12-12/precond-plan/prototype-report.md`.

## Global Constraints

- Work in a new worktree `~/claude-scratch/2026-12-12/precond-worktree`, branch
  `precond-device` from `main`. No commit on `main`, no merge, no push, no stash, no amend, no
  rebase. Stage by path, never `-a` or `-A`. Never commit `.trail/` or `.superpowers/`.
- Commits: one line, facts and numbers, no co-author line, no session line.
- Commands: `pixi run python`, `pixi run pytest`. zsh: quote globs, `command grep`. No scipy,
  sudo, pkill, killall. Never run `trail`. Headless only.
- One GPU job at a time. Read `nvidia-smi --query-gpu=memory.free --format=csv,noheader`
  first and leave 1 GB. Heavy jobs under
  `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`.
- Tests: the focused tests of the task and the guard set. The whole tier (`pixi run test-all`)
  runs ONE time, in task 4. No new test above 10 s in the default tier.
- Guard set (each task that changes `src`):
  `pixi run pytest tests/solver/device/test_image_twin.py -k none_graph -q` (2 passed) and
  `pixi run pytest tests/baseline/test_typed_crafts.py -k warp_flight -q` (6 passed).
- With `free_surface="none"` the graph gets no new launch and each bit stays. A march with the
  cut, with no dry-set change and no miss, keeps each bit (the first step of a state keeps
  `solve.group_inverse` on the host).
- Do not change `RESIDUAL_BAND`, `RUN_BAND`, `ITERATIONS`, a stored value or a digest. A band
  that fails is reported, not tuned.
- Refactors delete the old surface in the same commit; no shim. Keep the changes inside
  `src/hydrosandbox/solver/device/` (a change of another file of `src/hydrosandbox` makes the
  stored test values cold; say so in the report if it cannot be avoided).
- Text (comments, docstrings, docs): Simplified Technical English, short sentences. Each
  number says measured or estimate. A choice with no source says "no source" or "designer"
  with the cost if wrong.
- Warp: check the documentation of the installed version for the block launch and the barrier
  before a change of the kernel; do not rely on memory.

## Review Focus

1. A rigid group whose rings are not in one run of the ring order, or a group of one ring: the
   block inverse must use the ring index list of the group (test in task 1).
2. Two states on one engine at different poses, step by step in turn: each must give the bits
   it gives alone (test in task 2).
3. A step with a fault after a block was made again in that step: the state must not change,
   and its next step must give the bits it gives with no faulty step before (test in task 2).
4. A state read from a host form that was kept before this change (a preconditioner, a place,
   no dry set): its first step must not make a block again when the dry set at its place is
   that of the step (test in task 2).
5. A block that the kernel cannot invert in a march: the step goes on with the identity for
   that block and keeps `RESIDUAL_LINE` (test in task 1 for the kernel, task 2 for the march).

---

### Task 1: The kernel that makes the blocks again

**Files:**
- Create: `src/hydrosandbox/solver/device/_precond_kernels.py`
- Create: `src/hydrosandbox/solver/device/precond.py`
- Test: `tests/solver/device/test_precond.py`

**Interfaces:**
- Consumes: `_solve_kernels.block_sync`, `_solve_kernels.block_thread`.
- Produces (in `precond.py`):
  - `@dataclass(frozen=True, eq=False) class BlockInverse` with the device arrays `index`
    (R,) int32 (the rings by group), `offsets`, `sizes` (G,) int32, `force` (1,) int32,
    `made_dry` (R,) int32, the work arrays, and the ints `groups`, `largest`.
  - `make_block_inverse(ring_group: NDArray[Any], groups: int, device: Any) -> BlockInverse`
    (`made_dry` starts at -1 for each ring; `force` at 0).
  - `launch_block_inverse(arrays: BlockInverse, matrix: wp.array, dry: wp.array, preconditioner: wp.array, out: wp.array, slot: int, device: Any) -> None`:
    one launch, G blocks of 1024 threads. `out[slot + g]` is 0.0 (block g not made), 1.0
    (made) or 2.0 (made as the identity). `ValueError` on a shape that does not fit and on a
    device that is not CUDA (as `solve.launch_solve`).
  - Kernel `invert_blocks` in `_precond_kernels.py`. The rule for group g: make the block when
    `force[0] != 0` or when `dry[r] != made_dry[r]` for a ring r of g. Then write the inverse
    of `matrix[rings of g, rings of g]` into the same places of `preconditioner`, copy `dry` to
    `made_dry` for the rings of g, write the slot. Else write only the slot 0.0. A pivot that
    is 0 or not finite, or an inverse value that is not finite, gives the identity block and
    the slot 2.0. No entry outside the own blocks is written.

- [ ] **Step 1: Write the failing tests** in `tests/solver/device/test_precond.py`, each with
  `@pytest.mark.gpu` and the fixture `gpu` (see `tests/solver/device/test_solve.py` for the
  pattern). Use R = 12 with `ring_group = [0, 1, 0, 2, 0, 1, 0, 1, 0, 0, 1, 0]` (group 2 has
  one ring; no group is one run of rings) and a matrix `A = 4 I + 0.5 rng.standard_normal`
  (seed 1), fp32 on the device; `expected` = for each group the fp64 `numpy.linalg.inv` of its
  own block, zero outside.

```python
def test_force_makes_each_block(gpu):
    # force = 1, made_dry = dry: slots [1, 1, 1]; M equals `expected` within 1e-5 (relative,
    # Frobenius; designer: the prototype measured 4.9e-7 at worst on blocks of 128 rings);
    # entries outside the own blocks keep the value they had (fill M with 7.0 before).

def test_no_trigger_writes_nothing(gpu):
    # force = 0, made_dry = dry: slots [0, 0, 0]; M and made_dry keep their bytes.

def test_a_dry_change_makes_only_the_block_of_its_group(gpu):
    # made_dry = dry but for one ring of group 1: slots [0, 1, 0]; block 1 equals `expected`,
    # blocks 0 and 2 keep their bytes; made_dry equals dry after the launch.

def test_made_dry_of_minus_one_makes_the_block(gpu):
    # the start value of `make_block_inverse`: slots [1, 1, 1] with force = 0.

@pytest.mark.parametrize("fault", ["zero_row", "nan", "inf"])
def test_a_block_that_cannot_be_inverted_is_the_identity(gpu, fault):
    # the fault in one row of block 0: slot 0 is 2.0, block 0 of M is the identity (bytes),
    # blocks 1 and 2 equal `expected`, M is finite.

def test_a_row_pivot_is_used(gpu):
    # block 0 with a 0 on its first diagonal entry but not singular (swap two rows of a good
    # block): slot 1.0 and the block equals `expected` within 1e-5.

def test_the_launch_refuses_a_wrong_shape_and_a_cpu_device():
    # ValueError for a matrix of shape (R, R + 1), for `dry` of shape (R + 1,), and for the
    # device "cpu".
```

- [ ] **Step 2: Run** `pixi run pytest tests/solver/device/test_precond.py -q`. Expected: FAIL
  (no module `precond`).
- [ ] **Step 3: Write `_precond_kernels.py` and `precond.py`.** Start from the prototype files
  of the same names. Changes against the prototype: no `trigger` argument and no environment
  variable (the rule above only); the names of the Interfaces block; the shape and device
  checks; no module value that can be written (`tests/definition/test_station_rule.py`).
  Docstrings state the method and its sources as spec section 3 gives them (the controller
  read both passages; do not cite more than they say): `norton1999` section 5.5 names the
  method and gives no steps; `ascher1998` section 3.4 gives the row pivot for the LU
  decomposition; the steps of the kernel are a designer choice, checked against
  `numpy.linalg.inv`; the identity rule is that of `solve.finite_inverse` (no source); 1024
  threads for a block (measured in the study: 512 threads take 1.6 times the time, 256
  threads 2.9 times).
- [ ] **Step 4: Run** `pixi run pytest tests/solver/device/test_precond.py tests/definition/test_station_rule.py -q`.
  Expected: all pass. Then `pixi run lint` and `pixi run typecheck` clean for the new files.
- [ ] **Step 5: Commit** the three files:
  `git commit -m "device: kernel invert_blocks (own blocks of the preconditioner from the device matrix, Gauss-Jordan with a row pivot, identity for a block that cannot be inverted); N tests"`

### Task 2: The rule in the step, the state and the tests of the rule

**Files:**
- Modify: `src/hydrosandbox/solver/device/step.py` (the module docstring block "The
  preconditioner made again on a missed band"; `DeviceState`, `DevicePending`,
  `DeviceStepOutput`; the host form; `_launch`; `start`; `finish`; `_precondition`;
  `_run_again`)
- Modify: `tests/solver/device/test_cut_twin.py`, `tests/solver/device/test_sea_twin.py`,
  `tests/solver/device/test_wave_twin.py`, `tests/solver/device/runs.py` (only if a helper
  there reads the changed fields)

**Interfaces:**
- Consumes: task 1 (`BlockInverse`, `make_block_inverse`, `launch_block_inverse`).
- Produces:
  - `DeviceState.preconditioner_dry: NDArray[np.int32] | None` (R,), read-only: the dry set at
    which `preconditioner` was made. `copy()` and the host form carry it (array
    `preconditioner_dry`, record flag `preconditioner_dry`).
  - `DeviceStepOutput.blocks_made: int`: the count of blocks made again in the step (all runs
    of the step; 0 with no cut).
  - `PRECONDITIONER_LINE` keeps its text and is given only for a step that ran again.

The rules (spec section 3; the prototype diff of `step.py` shows one way that works):

1. Only when the engine has the cut. The launch `launch_block_inverse` comes after
   `launch_dry_matrix` and before `launch_lift_factors` / `launch_right_side`, in the step
   graph and in the sea graph (one launch function). Its G slots are in the packed output.
2. `_run_again` sets `force` to 1, opens the gate, runs the graph again, waits, sets `force`
   to 0. It does not call `group_inverse`. `group_inverse` stays for `_precondition` (the first
   step of a state) and for the build.
3. `finish`: when a block was made (first or second run) and the step has no fault, read
   `Solver.preconditioner` and `made_dry` back and put them in the state with
   `preconditioned_at` = the pose and the angles of the step. With a fault: the state does not
   change, and the engine forgets which preconditioner the device holds (the next `start`
   puts the preconditioner and the dry set of its state on the device).
4. Each place that puts the preconditioner of a state on the device puts its dry set there
   (-1 for each ring when the state has none). The first step of a state takes the dry set of
   the host cut at its pose and angles (`reference.cut.cut`).
5. A host form with a preconditioner and `preconditioned_at` and no dry set: the dry set of
   the host cut at that place.
6. The gate rule (`_same_place`) does not change.
7. A captive case is not changed: it has its own solver and its own launches
   (`_captive_launches`), with the fp64 inverse of its whole steady matrix. It gets no
   `launch_block_inverse`.

- [ ] **Step 1: Change the tests of the old rule and add the new ones** (all `gpu`):

In `test_cut_twin.py`:
- `CROSS_REBUILDS = [10]`, `CROSS_BACK_REBUILDS = [10, 32]` (measured with the prototype; if
  the build gives other lists, stop and report: do not edit the lists to pass). Add
  `CROSS_MADE` and `CROSS_BACK_MADE`: the steps with `blocks_made > 0` and no second run,
  measured in this task, asserted in the two crossing tests. The assertions on the health
  lines of `test_a_crossing_march_makes_the_preconditioner_again` follow the new list (one
  line `step 10: ...`). Its last assertion (`state.preconditioned_at[0] == poses[CROSS_REBUILDS[-1]].z0_m`,
  line 647 today) becomes: the place is that of the LAST step of `CROSS_REBUILDS` and
  `CROSS_MADE` together (the prototype run stopped before this line, so nothing tested it).
  `test_a_crossing_march_up_and_down_stays_in_the_band` keeps its band assertion on each
  step.
- Extend `test_a_captive_case_does_not_depend_on_the_cases_before_it`: a captive case after
  the crossing march (blocks made, one step that ran again) gives the bytes of the same case
  on a new engine.
- Replace `test_a_step_that_ran_again_leaves_no_trace` by
  `test_a_step_that_ran_again_gives_the_bits_of_one_run_with_its_preconditioner`:

```python
    # `again`: the state marched to CROSS_REBUILDS[0], then the step that holds and runs again.
    # `once`: a copy of the state taken BEFORE that step, with the preconditioner, the dry set
    # and the place that the repair left in the state; its step runs one time.
    before = state.copy()
    again = engine.step(state, nus[at], {}, pose=poses[at])
    before.preconditioner = state.preconditioner
    before.preconditioner_dry = state.preconditioner_dry
    before.preconditioned_at = state.preconditioned_at
    once = engine.step(before, nus[at], {}, pose=poses[at])
    assert PRECONDITIONER_LINE in again.health and PRECONDITIONER_LINE not in once.health
    assert tuple(line for line in again.health if line != PRECONDITIONER_LINE) == once.health
    assert again.blocks_made >= len(_lay().group_frames) and once.blocks_made == 0
    for name in ("part_wrench", "strip_force_n", "strip_moment_nm", "flap_moment_nm"):
        assert getattr(again, name).tobytes() == getattr(once, name).tobytes(), name
    assert again.residual == once.residual
```

- The same replacement in `test_sea_twin.py`
  (`test_a_step_with_a_sea_that_ran_again_ran_the_sea_graph`: keep its third state, the same
  step with no sea gives other loads) and in `test_wave_twin.py`
  (`test_a_crossing_march_with_the_wave_part_and_coupled_lift_runs_again_with_no_trace`: keep
  its other assertions; its list of rebuilt steps follows what the build gives, reported).
- Replace `test_a_miss_that_the_rebuild_cannot_fix_runs_again_one_time`: the repair now reads
  the device matrix, so a broken host matrix is repaired. New body: build a new engine
  (`_new_engine()`) while the band that the hold kernel and `step_health` read is patched to
  1e-12 (no solve reaches it; patch the name in the module where each reads it, before the
  build, since the graph captures the value). Steps at `_ride()`, `other`, `other`: each keeps
  `RESIDUAL_LINE` as its last line; `PRECONDITIONER_LINE` is in the health of the second step
  only; `DeviceEngine._run_graph` ran 1, 2 and 1 times (count the calls).
- `test_a_state_read_back_after_a_rebuild_steps_to_the_same_bits`: use a step of the new
  list that runs again, and add the same check for a step of `CROSS_MADE` (a block made in
  the step, no second run): a state read back from its host form after that step steps to the
  same bits as the state itself.
- New `test_a_block_made_in_the_step_keeps_the_solve_in_the_band`: at each step of
  `CROSS_MADE` the residual is at most `RESIDUAL_BAND`, there is no `PRECONDITIONER_LINE`,
  and `state.preconditioned_at` is the place of that step after it.
- New `test_two_states_on_one_engine_give_their_own_bits`: state A on the crossing march,
  state B on the crossing march 5 steps behind, stepped in turn on one engine; each output of
  A has the bytes of the same march of A alone on a new engine (`part_wrench`, `residual`,
  `blocks_made`).
- New `test_a_fault_after_a_block_was_made_changes_nothing`: at a step of `CROSS_MADE`, give
  the step the gust `HUGE` of `tests/solver/device/test_step.py` (it reaches the graph and
  gives "fault, not a number in gamma"; `nu` and angles that are not finite stop before the
  graph and do not test this). The step gives `DeviceStepFault`; `state.preconditioner`,
  `state.preconditioner_dry` and `state.preconditioned_at` are the objects of before; the same
  step again with no fault gives the bytes of that step on a state that never had the fault.
- New `test_an_old_host_form_gets_the_dry_set_of_its_place`: the host form of a state after
  the crossing march to step 5, with the array and the flag `preconditioner_dry` taken out;
  the state made from it has `preconditioner_dry` equal to the dry set of the host cut at its
  place, and its next step gives the bytes and `blocks_made` of the state itself.
- `test_a_march_step_with_a_block_that_cannot_be_inverted_goes_on` must still pass; add to it:
  a step at another pose runs again, and the repair from the device matrix brings the residual
  into the band (assert `PRECONDITIONER_LINE` in its health and no `RESIDUAL_LINE`).

- [ ] **Step 2: Run** the three files. Expected: the new and the changed tests FAIL (no field
  `blocks_made`, old lists), the others pass.
- [ ] **Step 3: Change `step.py`** by the six rules above. Rewrite the module docstring block
  "The preconditioner made again on a missed band" for the new rule, with the measured
  numbers of spec section 4 and the pointer to the spec; delete the sentences that say the
  host makes `group_inverse` for a repair and the "about 70 ms" cost.
- [ ] **Step 4: Run** `pixi run pytest tests/solver/device/test_cut_twin.py tests/solver/device/test_sea_twin.py tests/solver/device/test_wave_twin.py tests/solver/device/test_precond.py -q`,
  then the guard set, then `pixi run lint` and `pixi run typecheck`. Expected: all pass, guard
  2 passed and 6 passed.
- [ ] **Step 4a: Measure the size of the change** (a scratch script, numbers in the report and
  in spec section 8): on the crossing march, run the same steps on `main` (a detached worktree
  of `main`, deleted after) and on this branch; for each step of `CROSS_MADE` and of the lists
  of steps that ran again (old and new), the largest relative difference of `part_wrench`
  (force and moment apart, against the largest force and moment of the march). Also the
  largest error of each march against the reference march of the test, against `RUN_BAND`.
- [ ] **Step 5: Commit** by path:
  `git commit -m "device step: blocks of the preconditioner made again in the graph on a dry-set change, repair of a missed band by the same kernel (no host group_inverse); state keeps the dry set; crossing march runs again at [..] (before [10, 12, 13])"`

### Task 3: The record of the step time in a sea

**Files:**
- Create: `scripts/measure_sea_step.py`
- Create: `docs/validation/sea_step_time.md` (written by the script)
- Modify: `docs/make-a-sea.md` (only the sentences on the time of a step in a sea)

**Interfaces:**
- Consumes: task 2 (`DeviceStepOutput.blocks_made`, the health lines).
- Produces: `pixi run python scripts/measure_sea_step.py [--runs 3] [--steps 1000]` writes
  `docs/validation/sea_step_time.md` and a JSON beside it in the folder given by `--out`
  (default: no JSON).

- [ ] **Step 1: Write the script.** Start from the study scripts
  `~/claude-scratch/2026-12-12/precond-plan/case.py`, `trace.py`, `lag_check.py` (and
  `~/claude-scratch/2026-12-12/sea-engines-scratch/sea_step_time.py` for the seas). Cases:
  MiniPOC, 6 m/s, lift factors, `free_surface="wave"`, body held at 0.15 m, step 5 ms, 100
  warm steps and `--steps` counted steps: no sea; the sea of 450 components (wind sea 0.2 m,
  2.5 s, from 0 deg; swell 0.1 m, 4 s, from 40 deg; seed 1) at the scales 0.5, 1 and 2; the
  sea of 675 components (the same and a swell 0.1 m, 5 s, from 200 deg); calm water with a
  heave of 120 mm at 1 Hz. For each case and run: the steps that ran again, the steps with a
  block made and no second run, the steps left outside `RESIDUAL_BAND`, the median, the 99th
  percentile and the largest step time (`engine.step`, wall clock), the largest lag behind
  real time (the running sum of step time minus 5 ms, never below 0). The page states the
  machine (GPU name), the head commit, that each number is measured, and the numbers of
  `main` before this change from spec section 4 for comparison.
- [ ] **Step 2: Run it** (GPU, memory cap; about 3 minutes). Check against the prototype
  table of the spec (section 4): the counts of steps that ran again must be equal (10, 21, 15,
  10 for the calm heave); the times within 10 %. A difference is reported, not hidden.
- [ ] **Step 3: The band.** If Denis approved decision D1 of the spec, the page gives the
  verdict for the gate case (the sea of 450 components, scale 1): median under 4 ms, no step
  above 10 ms, lag at most 10 ms (the band of spec section 7). If D1 is not answered, the page gives the numbers with no
  verdict and says that the band waits for the owner.
- [ ] **Step 4: Guide.** In `docs/make-a-sea.md`, where the guide speaks of the time of a
  step with a sea, add two sentences with the measured numbers (a step near the surface; the
  record page). Run `pixi run pytest tests/sea/test_guide_sea.py -q`. Expected: pass.
- [ ] **Step 5: Commit** the script, the page and the guide:
  `git commit -m "sea step time record: scripts/measure_sea_step.py, 6 cases, 3 runs (450 components: N steps ran again, median X ms, worst Y ms, lag Z ms)"`

### Task 4: Design text, whole pass, results

**Files:**
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a new section 19.41 at the
  end of chapter 19; one pointer line at 19.27 decision 5 and one at the block "Decision D-a")
- Modify: `docs/superpowers/specs/2026-12-11-sea-design.md` (section 14: point 1 of "Open, for
  Denis" and the bullet "The preconditioner is made again in a sea")
- Modify: `docs/superpowers/specs/2026-12-12-preconditioner-on-device-design.md` (a new
  section 8 "Results of the build")
- Modify: `docs/interface.md` only if `pixi run python scripts/interface_summary.py` shows a
  difference

- [ ] **Step 1: Section 19.41** "The preconditioner made again on the device": 15 to 25
  lines: the rule (spec section 3 in short), what it replaces (the host `group_inverse` of a
  repair), the measured numbers of the build (from the page of task 3), the limits (spec
  section 6), the pointer to the spec. The two pointer lines say "amended by 19.41".
- [ ] **Step 2: Sea design section 14:** the bullet and point 1 say that the cause is a ring
  that goes dry or wet, not the moving plane, and give the numbers of the build with the
  pointer to the spec. Do not delete the old measured numbers: mark them "before 19.41".
- [ ] **Step 3: Check the readers of the old rule.**
  `command grep -rn "70 ms\|group_inverse\|made again\|rebuil" docs src scripts tests --include="*.md" --include="*.py"`
  and correct each text that states the old repair (`docs/validation/step_time.md` lines 475
  and 607 speak of "rebuild steps": add a note "before 19.41", do not change measured
  numbers of the past). The sea record: its part P2 is a Warp run and
  `tests/validation/test_sea_record.py` reads the stored file, so that test cannot see a
  change. Run P2 again for real (`pixi run python scripts/validate_sea.py --parts p2` with the
  mode of the script that compares with the stored record; read its `--help`; about 17 s) and
  report the count of value differences. 0 differences: leave the record. More: report each
  size, then make the record again for P2 (`--record --page`) and commit it. P3 is a run of
  the reference engine: do not run it.
- [ ] **Step 4: The whole pass, ONE time:** `pixi run test-all` (about 12 minutes, memory
  cap, log to `~/claude-scratch/2026-12-12/precond-sdd/test-all-<head>.log`), then
  `pixi run lint` and `pixi run typecheck`. Expected: 0 failed. A failure is fixed in the file
  that owns it and only the failing files run again.
- [ ] **Step 5: Spec section 8 "Results of the build":** the head commit, the whole pass
  numbers, the table of task 3, the lists of the crossing marches (ran again, made in the
  step), each ruling of the build with its cost if wrong, what was not done with the reason,
  what is not tested, the open points for Denis.
- [ ] **Step 6: Commit** the design files by path:
  `git commit -m "design 19.41 and results: preconditioner blocks made again on the device; whole pass N passed, 0 failed"`
