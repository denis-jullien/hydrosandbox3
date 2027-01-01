# The preconditioner made again on the device

Date: 2026-12-12. Status: approved by Denis on 2026-12-13 (decisions D1 and D2 of section 7).
Built on the branch `precond-device` (section 8: results) and merged to `main` on 2026-12-13
(Denis: "fix and merge").

This design changes one rule of the Warp engine: how the preconditioner of the solve is made
again in a march. It amends design 19.27 decision 5 and the stage 5 decision "rebuild on a
missed band" (`2026-11-19-simulator-design.md`, block "Decision D-a"). It closes point 1 of
"Open, for Denis" in section 14 of the sea design (`2026-12-11-sea-design.md`).


> **Changed 2027-01-01 (Denis):** one block for each part in place of one for each rigid group; each block is
> made again when one ring of the craft goes dry or wet; at most 8 iterations of a march step in place of 5.
> Measurements: `docs/validation/step_time.md`, "One block of the preconditioner for each part".

## 1. Why

Denis, 2026-12-12: "the goal is real-time, with wave". Today a march in a sea does not hold real
time. With the sea of the gate case (450 components) 31 of 1000 steps run again with a new
preconditioner that the host makes in 72 ms. The worst step is 151 ms and the march is 1.5 s
behind real time at its worst (MiniPOC, body held, measured).

He asked which way fits stage 8 best (foils that leave the water). There a ring that goes dry
or wet is the usual case. So the repair must be cheap on each such step.

## 2. What the study measured

Records: `~/claude-scratch/2026-12-12/rebuild-study/report.md` (part 1) and
`~/claude-scratch/2026-12-12/precond-plan/prototype-report.md` (part 2, a prototype in the real
graph; branch `precond-prototype`, not for `main`).

- The preconditioner is the block Jacobi of 19.27 decision 5: the inverse of the own block of
  each rigid group. The MiniPOC has 224 rings in blocks of 128, 48 and 48.
- A solve misses `RESIDUAL_BAND` when a ring went dry or wet since the preconditioner was made.
  It does not miss because the plane moved: with each foil deeper than 30 mm, a preconditioner
  made 236 mm and 180 mrad away holds. 66 of 78 misses had a change of the dry set.
- These ways fail (measured): more iterations with the old preconditioner (30 iterations leave
  5 of 31 misses), a preconditioner made ahead at a predicted pose, a preconditioner with no
  pose.
- The inverse of the own blocks of the matrix that the device made for the step gives 0 misses
  with the 5 iterations of today.

## 3. The rule

Only with the cut (`free_surface` not `"none"`). A craft with `"none"` gets no new launch and
keeps each bit.

1. **One kernel makes the blocks again on the device.** Input: the matrix of the step after
   its last change (`launch_dry_matrix`). Output: the own block of each group that it makes
   again, in `Solver.preconditioner`. Method: Gauss-Jordan on the block with the identity
   beside it, with a row pivot, fp32, one thread block for each rigid group. A block that it
   cannot invert (a pivot that is 0 or not finite, or a result that is not finite) becomes the
   identity: the rule of `solve.finite_inverse`.
2. **Trigger 1, in the step: the dry set of a group changed.** The engine keeps, with the
   preconditioner, the dry flags at which it was made. Before the solve the kernel compares
   them with the dry flags of the step, group by group. A group with a difference gets its
   block again. A group with no difference is not touched: the kernel returns at once and the
   bits of the step are those of today.
3. **Trigger 2, the repair: the solve missed the band.** The hold on a missed band stays (the
   gate, `hold_on_band`, at most one more run of the step). The second run sets a force flag:
   the kernel makes each block again from the matrix of the step. The host no longer makes
   `group_inverse` for a repair.
4. **The first step of a state does not change.** It makes `group_inverse` on the host, as
   today. So a march that has no dry-set change and no miss keeps each bit.
5. **The state.** The preconditioner, the dry set at which it was made and the place
   (`preconditioned_at`) travel together: in a copy, in the host form, and when the engine
   changes from one state to another. A step with a fault changes nothing of the state. An old
   host form with a preconditioner and no dry set gets the dry set of the host cut at its
   `preconditioned_at`.
6. **Health.** `PRECONDITIONER_LINE` is given for a step that ran again, as today. A block
   made again in the step (trigger 1) gives no line: it is the usual work of a step near the
   surface. The step output holds the count of blocks made again.

Sources (read in the corpus, 2026-12-12). The block Jacobi form is 19.27 decision 5 (not
changed). `norton1999` section 5.5 names the method ("The Gauss-Jordan algorithm which finds
the inverse") and shows the matrix with a right side beside it (eq. 5.18); it does not give the
steps. `ascher1998` section 3.4 gives the row pivot for the LU decomposition ("partial pivoting
must be applied", "permuting rows of A to enhance stability"); the same pivot is used here. So
the steps of the kernel are a designer choice with no source in the corpus; they are checked
against the fp64 inverse of `numpy.linalg.inv` (section 4). The trigger "the dry set changed"
and the count of one repair run have no source: designer choices, with the measured numbers of
section 4. Cost if wrong: a step keeps `RESIDUAL_LINE`, as today.

## 4. Measured with the prototype

MiniPOC, 6 m/s, body held at 0.15 m, wave planes, 1000 steps of 5 ms, 3 runs. This case is
harsh: the plane moves from -0.01 to 0.30 m, so the foils leave the water.

The basis of each time here is `engine.step` (the device step alone). The gate of 4 ms (check
S1) is on the basis of `sim.advance` with the host work of the sea in series: add about 0.38 ms
and about 0.40 ms (estimate, from the numbers of sea design section 14). On that basis the
median step with the sea of 450 components is about 3.8 ms, a step that runs again is about
8.3 ms, and a step where the block of 128 rings is made again is about 5.0 to 5.3 ms (all
estimates). The march then wins back about 1.2 ms in each usual step, not 2 ms.

| case | steps that ran again | worst step (ms) | largest lag behind real time |
|---|---|---|---|
| sea of 450 components, today | 31 | 151 | 1529 ms |
| the same, this design | 10 | 7.5 | 2.5 ms |
| the same sea, 2 times the height, today | 114 | 186 | 8209 ms |
| the same, this design | 21 | 8.2 | 3.2 ms |
| sea of 675 components, today | 54 | 170 | 2999 ms |
| the same, this design | 15 | 7.6 | 2.6 ms |
| calm water, heave of 120 mm at 1 Hz, today | 10 | 131 | 126 ms |
| the same, this design | 10 | 6.9 | 1.9 ms |
| coupled lift (part B), sea of 450, today | 6 | 106 | 161 ms |
| the same, this design | 2 | 7.8 | 2.8 ms |
| kitefoil (one block of 195 rings), today | 90 | 157 | 3200 ms |
| the same, this design | 1 | 7.2 | 4.9 ms |

- No step is left outside `RESIDUAL_BAND` in any case. The identity rule did not fire.
- The median step does not change (2.98 ms in the sea of 450 components). A step where the
  kernel has nothing to do costs 0.021 ms more (range 0.016 to 0.023, 3 runs).
- A step where the block of 128 rings is made again takes 4.2 to 4.5 ms: above the gate of
  4 ms, below the step of 5 ms. In the sea of 2 times the height there are 67 such steps in
  1000. The kernel with all three blocks takes 1.18 ms; the kitefoil block takes 4.27 ms.
- The fp32 inverse against the fp64 inverse of the same blocks: median 8.9e-9, worst 4.9e-7
  (relative, 191 blocks of one run).
- The read of the new preconditioner back to the host: 0.078 ms (median), only on these steps.
- 6 iterations in place of 5 take away 2 to 3 of the steps that run again. Not worth a change
  of each Warp result. Not in this design.
- The trigger "each step" removes each step that runs again, but each step then takes 4.1 to
  4.4 ms. Not in this design.

## 5. What changes for a stored result

One whole `pixi run test-all` on the prototype: 3967 passed, 8 failed.

- **No stored value that this pass reads moved.** The six Warp flights of the typed-craft
  baseline pass digest for digest; the reference store is not touched.
- Not run on the prototype: the tier `test-reference` (by hand, it compares the device runs
  with a live reference) and the sea record (`docs/validation/sea.json`: its part P2 is a Warp
  run; each of its 40 entries has 0 steps that ran again, so only a dry-set change can move
  it). The plan runs P2 again (17 s) and compares.
- 7 failures are tests of the old rule (the lists of steps that run again, the tests "a step
  that ran again leaves no trace", the test of a repair that cannot fix a miss). The plan
  writes the new rule for each one; it does not only delete them.
- 1 failure was a fault of the prototype (a writable module value), fixed there.

What does change: a Warp march where a ring goes dry or wet, or where a step runs again. Its
residual stays in `RESIDUAL_BAND` (measured). The size of the change of its loads is not
measured for the device kernel; part 1 of the study measured at most 9e-6 (relative, on the
circulation) for the host form of the same inverse, so this is an estimate. The plan measures
it. A march with each foil deep keeps its bits.

## 6. Stated limits

- No measured way gives each step under 4 ms. This design gives a median step that does not
  change, steps of 4.2 to 4.5 ms where the large block is made again, and steps of 7 to 8 ms
  where a step runs again (2 to 21 in 1000 steps in the harsh cases).
- A craft with a larger rigid group pays more: the kernel time grows with the cube of the
  block size (195 rings: 4.27 ms).
- A faster kernel (shared memory, blocks in registers) is an estimate only (0.2 to 0.5 ms). It
  is not in this design.
- Not measured: the POC craft, the kitefoil with section tables and the wave part, a free
  flight in a sea (plan C of the sea design measures it in its check S2; named S1 in plan C,
  ruling C10: see the sea design, section 15), runs longer than
  1000 steps.

## 7. Decisions for Denis

**D1. The acceptance band for real time (a designer band; the check S2 of plan C reads it (named S1 in plan C, ruling C10: see the sea design, section 15)).**
My proposal, for the gate case (MiniPOC, the sea of 450 components, step of 5 ms):

- the median step is under the gate of 4 ms (as today);
- no step is above 2 steps of time (10 ms);
- the march is never more than 2 steps (10 ms) behind real time.

Against it: 2.98 ms, 7.5 ms and 2.5 ms measured with the prototype on the basis of
`engine.step`, body held. On the basis of the gate (`sim.advance`, host sea work in series):
about 3.8 ms, 8.3 ms and 3.3 ms for one step that runs again, more when two come close
(estimates). The verdict comes from the check S2 of plan C (a free flight in a sea) (named S1 in plan C, ruling C10: see the sea design, section 15), not from
this design. The other choice, "each step under 4 ms", is not reached by any measured way.

**D2. The rule on the path with no sea.** This design puts the rule on each march with the
cut, with or without a sea (a take-off and a touch-down pass the surface in calm water too:
the calm heave case goes from 131 ms to 6.9 ms). The cost is section 5: no stored value of
today moves. The other choice is the sea graph only.

**Answers of Denis (2026-12-13): "1 ok, 2 ok, 3 ok subagent".**

- D1: the band is approved as proposed (median step under 4 ms; no step above 10 ms; never
  more than 10 ms behind real time). The verdict stays with the check S2 of plan C (named S1 in plan C, ruling C10: see the sea design, section 15).
- D2: the rule is on each march with the cut, with or without a sea.
- The build is subagent-driven, from the plan
  `docs/superpowers/plans/2026-12-12-preconditioner-on-device.md`.

## 8. Results of the build

Branch `precond-device`, base b1e9b34, 4 tasks of the plan, subagent-driven. Head before this
text: 26e8b93. Commits: 0777b9f (task 1, the kernel `invert_blocks`, 9 tests), 07bd247 and
d25eef6 (task 2, the rule in the step, the state, the tests of the rule; fix round 1), 26e8b93
(task 3, the record of the step time), bb822f0, 250a506 and 31cde2e (task 4, this text), then
the one fix wave of the final whole-branch review: 7904605 (code and one test), 9d5295c (script,
page, guide), fc8ba06 (design text); then, on the word of Denis ("fix and merge", 2026-12-13),
a second fix wave for eight parked minor findings: cc3be8d (tests, one script assertion) and
5eb799c (design text). Simulator design: section 19.43.
Run records: `~/claude-scratch/2026-12-12/precond-sdd/` (ledger `progress.md`, the briefs, the
reports and the reviews).

Whole pass on fc8ba06 (the tree after the first fix wave): `pixi run test-all`: 3991 passed,
1 skipped, 24 xfailed, 0 failed in 328 s (measured). After the second fix wave (tests, one
script assertion and text; no file of `src`), `pixi run test-all` one more time on 5eb799c, the
final tree of the code and the tests: 3992 passed, 1 skipped, 24 xfailed, 0 failed in 300 s,
"reference results: 147 read" (measured). After it only this text changed. `pixi run test-reference` (the tier that compares the device runs with a live
reference): 16 passed in 650 s (measured, on fc8ba06; not run again, since the second fix
wave changed no file of `src`). `pixi run lint` and `pixi run typecheck`: clean. The
final whole-branch review: 0 Critical, 2 Important (I1: ruling Q14 and open point 1; I2: a
citation text, fixed), then one fix wave of 17 fixes, each confirmed by a scoped re-review. The second fix wave: 8 of
8 fixes confirmed by its re-review.

**What was built.** The kernel and its launch (`src/hydrosandbox/solver/device/_precond_kernels.py`,
`precond.py`); the rule of section 3 in `src/hydrosandbox/solver/device/step.py` (two docstrings
of `solve.py` follow); the tests of the rule in `tests/solver/device/test_precond.py`,
`test_cut_twin.py`, `test_sea_twin.py`, `test_wave_twin.py`; the record
`docs/validation/sea_step_time.md`, its script `scripts/measure_sea_step.py` and two sentences in
`docs/make-a-sea.md`. No change of a
file of `src` outside `solver/device/`, of `runs.py` or of `cases.py`. The reference store was
copied from the prototype worktree before the build; the whole pass printed "reference results:
135 read, 16 computed" (the counts are measured; the cause is read, not measured: the key of a result holds the
bytes of its test file, seen for 6 results of `test_cut_twin.py` in the fix wave). The tier
`test-oracle-runs` (the stored references of the device runs against a live reference run,
about 600 s) was not run: the build changed no file of the reference engine. `RESIDUAL_BAND`, `RUN_BAND`, `ITERATIONS`, the files of stored values and the digests: not
edited.

### 8.1 The step time in a sea (task 3)

Measured: `docs/validation/sea_step_time.md`, on code d25eef6 (plan C made the page again on
242a4cf, so the page now holds other values: see main design 19.44 and the sea design, section
15). The later
commits changed only two one-line moves in `step.py` (fixes M6 and the order in `_precondition` of
the final review), text, one test and the arguments of the script (`--store`, `--page`; the
measure code is the same); the page was made again from the kept JSON of that run, with
no new run (ruling Q15). MiniPOC,
6 m/s, `lift="factors"`, `"wave"`, body held at 0.15 m, step 5 ms, 1000 counted steps, 3 runs of
each case. Basis of each time: `engine.step`, the device step alone. "Today" and "prototype" are
section 4. The counts are equal in the 3 runs; the times are the worst of the 3 runs.

| case | ran again: today / prototype / build | block made, no second run | outside band | median (ms) | worst step (ms): today / prototype / build | largest lag (ms): today / prototype / build |
|---|---|---|---|---|---|---|
| calm water at the held pose (new case) | - / - / 0 | 0 | 0 | 2.67 | - / - / 2.83 | - / - / 0 |
| sea of 450, 0.5 times the height (new case) | - / - / 0 | 0 | 0 | 2.95 | - / - / 3.11 | - / - / 0 |
| sea of 450 (gate case) | 31 / 10 / 10 | 32 | 0 | 2.98 | 151 / 7.5 / 7.39 | 1529 / 2.5 / 2.39 |
| sea of 450, 2 times the height | 114 / 21 / 21 | 104 | 0 | 3.03 | 186 / 8.2 / 8.22 | 8209 / 3.2 / 3.22 |
| sea of 675 | 54 / 15 / 15 | 45 | 0 | 3.06 | 170 / 7.6 / 7.64 | 2999 / 2.6 / 2.64 |
| calm water, heave of 120 mm at 1 Hz | 10 / 10 / 10 | 0 | 0 | 2.68 | 131 / 6.9 / 6.71 | 126 / 1.9 / 1.71 |

- Band D1 in the gate case, on the basis `engine.step`: median 2.978 ms (under 4 ms), largest
  step 7.39 ms (not above 10 ms), largest lag 2.39 ms (not above 10 ms): PASS on this basis. This
  is not the verdict of record: that is check S2 of plan C (named S1 in plan C, ruling C10: see the sea design, section 15) (a free flight in a sea, basis
  `sim.advance` with the host work of the sea in series; add about 0.4 ms, estimate).
- The steps with a block made and no second run: median 3.25 ms (sea of 450), 4.21 ms (2 times
  the height), 3.41 ms (675) (the worst of the 3 runs); largest 4.47 ms. The largest is in the range of section 4 (4.2 to
  4.5 ms, prototype) for a step that makes the block of 128 rings again.
- The count of these steps is not the count of section 4. Section 4 says "67 such steps in 1000"
  for the sea of 2 times the height: the steps where the block of 128 rings is made again (above
  4 ms; prototype). The page of task 3 counts 104 steps with ANY block made and no second run in
  that case (32 and 45 in the two other seas). The prototype report counted 33, 108 and 46 steps
  "with a block made in the graph". These are other definitions. The build did not count the
  steps of the block of 128 rings apart. The small differences 33/32, 108/104 and 46/45 are not
  explained. A likely cause (not checked): the prototype count held the steps that made a block
  in the first run and then ran again.
- The steps that still run again are misses that trigger 1 does not remove; there the gain is
  the time of the repair.

### 8.2 The crossing marches (task 2)

Measured in the tests of `tests/solver/device/test_cut_twin.py` and `test_wave_twin.py`:

| march | steps that ran again: before / build | steps with a block made, no second run |
|---|---|---|
| crossing (`CROSS_REBUILDS`, `CROSS_MADE`) | [10, 12, 13] / [10] | [12, 13, 14] (1, 2 and 2 blocks) |
| crossing up and down (`CROSS_BACK_REBUILDS`, `CROSS_BACK_MADE`) | [10, 12, 13, 27, 28, 32] / [10, 32] | [12, 13, 14, 26, 27, 28] |
| wave part, lift "coupled" | [11, 13] / [11] | not listed |

- The steps with a block made are exactly the steps where the dry set of the host cut changes
  (0, 120, 176 and 216 dry rings at steps 11 to 14). Step 10 makes the 3 blocks in its second
  run. Step 32 runs again with no change of the dry set; its cause is not measured.
- The first step of a state makes no block (`blocks_made == 0`) in the calm crossing march and in
  one step with a sea.
- The size of the change (section 5 said "the plan measures it"). Against `main` b1e9b34, relative
  to the largest part force and moment of the march: crossing, 8.2e-8 (force, step 10) and
  2.6e-7 (moment, step 11); up and down, 9.0e-7 (force) and 4.2e-7 (moment), both at step 31.
  Against the fp64 reference march (`RUN_BAND` 1e-4): crossing force 1.51e-5 on both trees,
  moment 8.33e-5 (`main`) and 8.32e-5 (build); up and down force 6.97e-6 on both, moment 3.42e-5
  and 3.41e-5. Worst residual: crossing 3.4e-6 on both; up and down 6.0e-6 (`main`) and 5.7e-6
  (build). Step 10 runs again on both trees and its loads differ too: `main` casts the fp64 host
  `group_inverse` to fp32, the build makes the fp32 device blocks.
- Against `main`, in the crossing march only the steps 10 to 13 have a changed bit; in the march
  up and down only the steps 10 to 13 and 26 to 39 (measured, task 2 report, step 4a). So each
  step before the first trigger (0 to 9) keeps each bit against `main`, with the cut (measured).

### 8.3 The sea record (task 4)

`pixi run python scripts/validate_sea.py --parts p2 --record <scratch file>` (18.0 s, the stored
`docs/validation/sea.json` not written), on 26e8b93. Compared with the P2 part of the stored record
(made on 2ae5e87), value by value at the printed precision of the JSON, without `wall_s`,
`build_s` and `version`: 0 of 694 values differ. Each of the 40 runs has
`preconditioner_steps` 0 and `preconditioner_lines` 0 on both. The record has no `blocks_made`
field, so it shows that no step ran again and no value moved; it does not show if a block was
made. The record stays as it is. P3 is a run of the reference engine: not run.

### 8.4 Numbers of section 4 that the build did not measure again

The coupled-lift and kitefoil rows of the table of section 4, the kernel times (1.18 ms for the
three MiniPOC blocks, 4.27 ms for the kitefoil block of 195 rings), the cost of a step where the
kernel has nothing to do (0.021 ms), the read back (0.078 ms) and the fp32 inverse against fp64
(median 8.9e-9, worst 4.9e-7). These are prototype numbers. The kernel of the build is that of
the prototype with the trigger "each step" and the environment variable removed. The kitefoil and
the coupled-lift rows of section 4 are prototype numbers; the record of the build (8.1) has six
other cases.

### 8.5 Rulings of the build

Each ruling with its cost if wrong. Q1 to Q15 are the rulings of the controller (ledger); T1 to
T3 are the choices of the tasks (reports).

- Q1. Task 2 follows the seven rules of its brief (the word "six" was a slip). Cost: none.
- Q2. Task 2 does not change `tests/solver/device/runs.py` or `cases.py` (they are in the key of
  the reference store). Kept: not changed. Cost: time only (about 750 s more in the whole pass).
- Q3. Task 3 compares the counts only for the cases that the prototype measured; the case of calm
  water at the held pose and the sea of 0.5 times the height are new. Cost: none.
- Q4. The page of task 3 gives the D1 verdict on the basis `engine.step`, says that basis in the
  same sentence and names check S2 of plan C (named S1 in plan C, ruling C10: see the sea design, section 15) as the verdict of record. Cost: a reader takes the
  page as the final verdict; the sentence prevents it.
- Q5. Task 4 runs P2 into a scratch file and compares value by value; the stored record changes
  only on a measured difference. Cost: none.
- Q6. The whole pass (`pixi run test-all`, lint, typecheck) and `pixi run test-reference` run one
  time, by the controller, on the final tree after the final review. Cost: a failure found after
  the reviews costs one more fix round.
- Q7. The dry set of the first step of a state is that of the host cut at the pose of the step
  (with a sea: the plane of the sea step). The host flags are fp64, the device flags fp32: a ring
  very near the plane can differ, and then the first step makes a block. Two assertions check
  `blocks_made == 0` at a first step. Cost: a first step near the plane changes within the solve
  accuracy.
- Q8. The row-pivot test sets the first diagonal entry of block 0 to exactly 0.0, so a kernel with
  no pivot fails it. Cost: none.
- Q9. A host form with a preconditioner and no `preconditioned_at` (kept before the stage 5
  follow-up) gets -1 for each ring: its next step makes each block again on the device. Cost: the
  first step of such an old kept state changes within the solve accuracy (that kind of change
  measured below 1e-6, relative).
- Q10. The old pointer "stage 5 decisions, item 4" in the docstring of `PRECONDITIONER_LINE`
  (`src/hydrosandbox/solver/surface.py:41`) is not changed: the sentence stays true and the file
  is in the key of the reference store. Cost: one stale pointer in a docstring.
- Q11. The Minor findings 1 to 3 of the review of task 2 went to fix round 1 of task 2. Cost: none.
- Q12. An exception raised inside `finish` (a raise, not a device fault with a health line)
  leaves the device arrays of the state half stepped: the graph wrote them, the host part
  (`steps_done`, angles, poses) is not written. So it is on `main` too; it is not of this change.
  Not fixed: it needs a backup of the state at each step (a design choice). Cost: a caller that
  catches such an exception and steps the same state again gets a wrong march; today no caller
  does that. Open point 2 below.
- T1 (task 1). The launch also refuses an output array that is too short (an addition to the
  brief; no test). The RED run was made after the code, by moving `precond.py` away. Cost: none
  for the code; the TDD order was not kept.
- T2a (task 2). No field is added to `DeviceMarchOutput`: a test helper wraps
  `DeviceEngine.finish` on the class (with `monkeypatch`) to read `blocks_made` in a march. Cost:
  the test depends on the name `finish`.
- T2b (task 2). Two docstrings of `solve.py` changed (they stated the old repair); the file is
  inside `solver/device/`, out of the key of the store. Cost: none.
- T2c (task 2). The tests of a raise step the copy of the state taken before the step, not the
  same state (Q12). The engine forgets the device preconditioner on any exception after the
  graph ran. Cost: none; forgetting costs one copy at the next `start`.
- T3 (task 3). "Calm water at the held pose" is the case of `calm_time.py`, not the plane poses
  of a sea with no rows. The heave case has no warm steps (as the prototype); the sea cases have
  100. One process builds a new engine for each run. Cost: other case definitions would give
  other numbers for the two new cases only.
- Ruling Q13: the new section is 19.43, not 19.41 as the plan says (19.41 and 19.42 were taken);
  cost if wrong: none.
- Q14 (finding I1 of the final review). After a step that makes only some blocks (trigger 1), the
  state keeps the place of that step as `preconditioned_at`, and the gate skips a repair at that
  exact place. This build changes the text only, not the rule: the behaviour was measured and
  reviewed as it is, and a change alters assertions that the plan gave. The docstring of
  `DeviceState.preconditioned_at` states the designer choice and its cost; open point 1 gives the
  other choice. One test is added
  (`test_a_held_pose_after_a_block_made_in_the_step_stays_in_the_band`). Cost if wrong: a
  prescribed march that passes a dry-set change and then holds its pose bit for bit can keep
  `RESIDUAL_LINE` on a step that misses there, with no repair (a health line, not a silent wrong
  load).
- Q15. The record page `docs/validation/sea_step_time.md` is made again from the kept JSON of the
  run at d25eef6, not from a new run: its head line (d25eef6) and each number stay. Why: a new run
  moves the numbers quoted in the guide, in 8.1 and in 19.43. Cost if wrong: the record is
  measured at d25eef6, not at the head; the later commits changed two one-line moves in
  `step.py`, the arguments of the script, tests and text (8.1 states it).

### 8.6 Not done, with the reason

A second fix wave (the word of Denis, 2026-12-13: "fix and merge") fixed eight of the parked
minor findings; the list below is what stays.

- The pointer of Q10 in `surface.py`: the reference store would go cold. Do it with the next
  change that makes the store cold.
- The Minor findings that the final review put under "can wait" (one line each; the fix wave did
  the findings "before the merge"):
  - task 1: `precond.py` fails `ruff format --check`; not a project rule (`step.py` fails it too),
    no action;
  - task 1: `make_block_inverse` with 0 groups or 0 rings fails; no present craft reaches it;
  - task 1: the pivot search runs on one thread; its time is in the steps of 8.1, a faster kernel
    is open point 3;
  - task 1: no dtype check of `matrix` and `dry`;
  - task 2: the test durations were measured with the store off (an upper bound); the whole pass
    shows them (`--durations`);
  - task 3 (a): the page does not state the definition of its count against the 67 of section 4;
    8.1 and open point 5 state it;
  - task 3 (c): constants typed in the page text (`RESIDUAL_BAND` 1e-5, 5 ms, 120 mm, 0.15 m);
  - task 3 (d): the helper `lines()` of the script adds nothing;
  - task 3 (e): `del engine, ns, flow` in the script is not needed;
  - task 4 (1): the words "Closed by design 19.43" in the sea design: 19.43 names S2 as the
    verdict of record;
  - task 4 (5): the last sentence of 8.4 can be clearer (the final review checked it by a `diff`);
  - task 4 (6): long sentences in this section;
- `2026-12-10-kernel-joining-design.md` (lines 81 to 83 and 148) names the rebuild rule of D-a
  and its steps as a check of that build: a record of the past, not changed.
- Not in this design (section 4): 6 iterations, the trigger "each step", a faster kernel.

### 8.7 Not tested

- The fp64 and fp32 dry flags at the edge with a sea (Q7): the sea step of the first-step test has
  each ring about 0.3 m under the plane. Only the calm crossing march tests a first step at the
  edge.
- `pixi run test-reference` (the device runs against a live reference): it runs one time with the
  whole pass (Q6).
- The cases of section 6: the POC, the kitefoil with section tables and the wave part, a free
  flight in a sea, runs longer than 1000 steps.
- No march reaches an identity block made by the device kernel (slot 2.0): its count in
  `blocks_made` and its read-back into the state are not run in a step (the kernel tests cover
  the kernel; final review M3).
- No test of the order "march step with blocks made, captive case, march step" with the cut
  (safe by reading; final review M4).

### 8.8 Open points for Denis

1. The gate after a block made in the step (final review I1, ruling Q14). After a step that makes
   only some blocks (trigger 1, no second run), `preconditioned_at` is the place of that step;
   the other blocks can be older. The gate then skips a repair at that exact place: a step there
   that misses keeps `RESIDUAL_LINE` and gets no repair while the place does not change. Cost: a
   health line, not a wrong load (designer, no source). The new test
   `test_a_held_pose_after_a_block_made_in_the_step_stays_in_the_band` holds the pose, the `nu`
   and the angles of steps 12 and 14 of the crossing march for 5 steps: each step is in the band,
   with no residual line, no second run and no block made (measured residual 2.3e-7 to 2.4e-7
   after step 12; 0 after step 14, where each ring is dry, so that leg cannot miss and only the
leg of step 12 is evidence). No test makes a step at that place
   miss, so the skip of a repair is not run. The other choice: keep the place only when each
   block was made in the step (the first step, or a repair); else the place is not known and a
   miss gets one repair. It costs at most one more repair at a place. It changes two assertions
   that the plan gave (`test_cut_twin.py` lines 687 and 956) and one that task 2 added (line 923).
2. Q12: an exception raised inside `finish` leaves the device arrays of the state half stepped
   (on `main` too). A fix needs a backup of the state arrays at each step: a design choice.
3. A step that makes the block of 128 rings again is above the gate of 4 ms (4.2 to 4.5 ms in the
   prototype; the largest step with a block made in the build: 4.47 ms, run on d25eef6; main
   design 19.44), below the step of 5 ms.
   A faster kernel (estimate 0.2 to 0.5 ms) is not in this design.
4. The verdict of band D1 is check S1 of plan C (ruling C10 of plan C; "S2" here was a wrong
   name: S2 is the count of the steps that run again). MEASURED (sea design section 15,
   `docs/validation/sea_step_time.md`; branch `sea-flight`, merged to `main` 2026-12-13): the MiniPOC held at its
   trim, basis `sim.advance`, gate case 450 components, worst of 3 runs of 1000 steps: median
   3.723 ms, largest step 8.06 ms, largest lag 3.06 ms, 0 faults: **PASS**. The sea of 675
   components (reported, not gated): largest lag 11.82 ms, above the 10 ms of the band.
5. The count of 8.1 (104 against 67 in the sea of 2 times the height): a count of the steps that
   make the block of 128 rings is not in the record.
