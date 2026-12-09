# Stage 5 decisions: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the four code items of Denis's decisions on design 19.39: the preconditioner made
again on a change of the dry set, the height state of the linear model, the wider wave table, and
the W3 record by the total ratio; then one ruled baseline change.

**Architecture:** Four small changes on top of stage 5 (`main` d4e8997). Tasks 1 and 2 do not touch
the wave table; task 3 rebuilds it (coarse committed, full in the cache); task 4 runs the record
again on the new table, makes the one baseline change and writes the design texts.

**Tech Stack:** Python 3.14, NumPy, NVIDIA Warp 1.19, pytest with the project tiers (pixi).

**Spec:** `docs/superpowers/specs/2026-12-09-stage5-decisions-design.md` (approved), on top of
`docs/superpowers/specs/2026-12-08-free-surface-design.md`.

## Global Constraints

- Body FSD axes (+x forward, +y starboard, +z down); `F_body[0] < 0` for forward motion.
- Every equation traces to a corpus source (key, page or equation), or it says "no source" with the
  cost if wrong. A band that fails is recorded, never tuned or widened.
- `src/hydrosandbox/solver/wave_kernel.py` does not change (its hash is part of the table key).
- "none" and "image" results stay bit-identical, except where a task states otherwise.
- The S1 gate is already missed (4.247 ms against 4 ms): no task adds time to a normal step without
  a stop and a report to Denis.
- Tests: focused per task, each under about 10 s; the whole tiers one time on the final tree.
- Heavy jobs one at a time under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`;
  GPU: leave 1 GB free.
- Commits: one line with facts and numbers, no co-author or trailer lines; stage by path.
- Docs and comments: at least 80 % ASD-STE100.

## Review Focus

1. A march where a foil crosses the plane and comes back: the preconditioner is made again both
   times, and the residual line goes.
2. A march with no change of the dry set: the same bits as before, and the same step time.
3. The height state on a craft with no free surface ("none"): no height column, so no height state,
   and the linear model is unchanged.
4. The wider table on a craft at 2.0 m/s: no clamped read at the P4 speed; above 2.0 m/s the
   results move only by the new interpolation (W2 band).
5. Old kept results with the old table key: they show "flow changed", not a crash.

---

### Task 1: The preconditioner made again on a change of the dry set (Warp)

**Files:** `src/hydrosandbox/solver/device/step.py` (`_precondition`, the step, `finish`),
`solver/device/solve.py` (`group_inverse`), the module docstring (lines 67-90: the stated limit
goes); test `tests/solver/device/test_cut_twin.py` (the crossing march).

- [ ] **Step 1: Measure first.** The cost of reading the dry set on the host in each step (a sync).
  Measure with `scripts/measure_step.py` (MiniPOC, 6 m/s, factors, wave, full table). If a step with
  no change gets slower by more than the run-to-run spread, STOP and report to Denis with the numbers
  and an alternative (for example a dry-set flag that the graph writes and the host reads only at
  `finish`).
- [ ] **Step 2: Test.** `test_a_crossing_march_makes_the_preconditioner_again`: a march where the
  foil crosses the plane (the case of the stated residual 1.0e-1) ends inside `RESIDUAL_BAND` with
  no `RESIDUAL_LINE`; `test_no_change_of_the_dry_set_keeps_the_preconditioner`: same bits as before.
- [ ] **Step 3: Implement** the compare of the dry sets and the rebuild with `group_inverse(pose=...)`.
- [ ] **Step 4: Run** the tests, `tests/solver/device/test_cut_twin.py`, `test_image_twin.py`,
  `test_wave_twin.py`, and the baseline guard (0 keys).
- [ ] **Step 5: Commit** `stage 5 decisions 1: preconditioner made again on a dry-set change; crossing residual <x> (was 1.0e-1); normal step <p50> ms`

### Task 2: The height state of the linear model

**Files:** `src/hydrosandbox/sim/linear.py` (`NO_HEIGHT_STATE` goes; the height state),
`sim/linearize.py` (docstring); tests `tests/sim/test_linearize.py`, `tests/sim/test_linear.py`.

- [ ] **Step 1: Source.** Read `steinert2026` (the state h and its equation), `j_oceaneng_02_0042004`
  (kim2004, section 2.2) and `chatzakis2004` (state-space model). Write the kinematic height rate
  in body FSD axes with its source equation in the docstring. If no source gives a usable relation,
  STOP and report.
- [ ] **Step 2: Test.** `test_the_height_state_rate_is_the_kinematic_relation` (a pure heave and a
  pure pitch at speed U against the closed form); `test_none_has_no_height_state` (unchanged model);
  `test_height_state_gives_the_heave_mode` (the free-surface MiniPOC: the eigenvalues of the model
  with the height state are finite and the height mode is stable at trim, or the report says not).
- [ ] **Step 3: Implement.** `flight.height` becomes a state where the Jacobian has a height column.
- [ ] **Step 4: Run** the tests and the baseline guard. The keys of the linear model with a free
  surface change: list them; do not update the baseline here (task 4).
- [ ] **Step 5: Commit** `stage 5 decisions 2: height state of the linear model (<source> eq <n>); NO_HEIGHT_STATE removed`

### Task 3: The wider wave table

**Files:** `src/hydrosandbox/solver/wave_table.py` (`U_LOW_MS` 2.0, docstring numbers),
`tests/data/wave_table_coarse.npz` (rebuilt), `tests/solver/test_wave_table.py`.

- [ ] **Step 1: Pre-flight.** Compute the new grid (node counts, MB) with `pair_cost`. Above 800 MB,
  STOP and report.
- [ ] **Step 2: Implement** `U_LOW_MS` = 2.0; rebuild the coarse table in the same commit (key rule).
- [ ] **Step 3: Build** the full table as one background heavy job (`scripts/make_wave_table.py
  --grid full`), log in `~/claude-scratch/2026-12-09/stage5-decisions/`.
- [ ] **Step 4: Run** the table tests (the craft-fit test gives the new P4 speeds) and W2
  (`--check-random 2000`, band 1e-3, and the targeted corner record).
- [ ] **Step 5: Commit** `stage 5 decisions 3: wave table U_LOW 2.0 m/s: <nodes> M nodes, <MB> MB, key <k>; W2 worst <e>; P4 MiniPOC <u>, kitefoil <u>, POC <u> m/s`

### Task 4: The record, the baseline change and the texts

**Files:** `scripts/validate_free_surface.py`, `docs/validation/free_surface.md` and `.json`,
`tests/validation/test_free_surface_record.py`, `tests/baseline/` (one ruled change),
`docs/superpowers/specs/2026-12-08-free-surface-design.md` (W3 text),
`docs/superpowers/specs/2026-11-19-simulator-design.md` (a new 19.40 entry; 19.39 item list closed).

- [ ] **Step 1:** W3 states the total ratio first (record, no band); KJ/D4 as a second line.
- [ ] **Step 2:** Run the record script again on the new full table (one heavy job). W5 at 1.6:
  if it is in band, the strict xfail goes; if not, record the miss and its cause.
- [ ] **Step 3:** One ruled baseline change (`tests/baseline/update.py --change`): the wave keys of
  the new table, the keys of the linear model; the digest of each craft in `rulings.md`. No key of a
  "none" craft may change.
- [ ] **Step 4:** Design 19.40: the decisions, the numbers of tasks 1 to 3, and what still waits.
- [ ] **Step 5: Commit** `stage 5 decisions 4: record on table <k> (W5 1.6 <result>), W3 total ratio; baseline change <n> keys with digests; 19.40`
