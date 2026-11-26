# Exact Wake Cut Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut the last live wake row of a march at `wake_length_m` exactly, on the two engines, so that the settled loads are continuous when the speed changes the count of wake rows.

**Architecture:** The rows are chosen as before. One new step after that choice computes one cut fraction `t` for the last live row and moves its aft nodes to `lead + t (aft - lead)`. The reference gets two functions in `reference/step.py`; the device gets two kernels and two launches in `launch_wake`. Nothing else of the step changes.

**Tech Stack:** Python 3.14, NumPy (reference, fp64), Warp 1.19 (device, fp32), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section "19.33 The exact wake cut" (find it with `grep -n "^### 19.33" <file>`; it is the last section of the file). Prototype (read-only, not in the repository): `~/claude-scratch/2026-11-26/wake-cut/cut_proto.py` (function `clip_row` is the rule on the reference), with its logs `sweep_built.log` and `sweep_row.log`.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. A wake goes to -x. Row 0 is the newest row; the last live row is the oldest.
- No new physics. Each rule of this plan is a rule of 19.33. If the code needs a rule that 19.33 does not give, stop and report it; do not make one.
- The rule, exactly. The rows are chosen as before (the first row whose leading nodes are all farther than `wake_length_m` from their trailing-edge nodes goes, with the rows behind it). Then, for the last live row, with `L = wake_length_m`, and for each strip `s` and side `g` (side 0: corners 0 and 3; side 1: corners 1 and 2): `p` = leading node minus `te_nodes[s, g]`, `q` = aft node minus `te_nodes[s, g]`, `d = q - p`. `f(s, g) = 1` when `|q| <= L`; `f = 0` when `|p| > L`; else `f = -2 c / (b + sqrt(max(b * b - 4 a c, 0)))` with `a = d . d`, `b = 2 p . d`, `c = p . p - L * L` (the root in [0, 1] of `|p + t d| = L`, in the form with no cancellation), limited to [0, 1], and 0 when the denominator is not above 0. `t` is the largest `f(s, g)`. When `t < 1`: each aft node of the last live row becomes `lead + t * (aft - lead)`, written in this form on the two engines. When `t = 1`: the row keeps its bits (also a -0.0). Each other row keeps its bits.
- The step uses the cut rows for the matrix, the right side, the loads and the free wake; the core radii come from the cut rows; the state keeps the cut rows.
- A march whose wake does not reach `L` gives the results of before this plan, bit for bit, on the two engines.
- Bands are hard: `KERNEL_BAND` 2e-5, `RESIDUAL_BAND` 1e-5, `RUN_BAND` 1e-4 (`src/hydrosandbox/solver/device/compare.py`); 0.002 N and 0.002 N m for the sweeps C1 and C2. A band that fails is not tuned: the test becomes a strict expected failure (`raises=AssertionError`, the measured value in the reason, "waits for Denis") with a passing guard twin at 3 times the measured value, and the task report lists it. A pinned value of a march with a cut wake (a regression value, not a band) may get its new value: report the old and the new value of each.
- The reference has no loop over rings, segments, strips or points. A function of the reference is the twin of the device kernel of the same job.
- The device: no allocation in a step, no launch size or launch argument that reads a device value (one captured graph). Look up each Warp call in the installed package or in an existing kernel of `solver/device/`; do not write Warp API from memory.
- No shim, no dead code. Comments, docstrings and documents: Simplified Technical English. The place of the cut inside a row, the nearest line and the one fraction have no source: the texts say "no source".
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path, never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail`.
- Scratch and logs: `~/claude-scratch/2026-11-26/wake-cut/` (not `/tmp`, not the repository). `store-before/` there is a copy of the test store (`.pytest_cache/d/hs-oracle`) at commit 06fb60b: read only.
- One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, one GPU run at a time. Do not start a background job and then end your turn.
- There is no bare `python`: use `pixi run python`. Test commands: `pixi run test`, `pixi run test-validation` (about 45 minutes), `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint` (read the LAST line of typecheck and lint). While a file of the reference changes, each default run computes the stored results again (about 220 s more).

## Review Focus

1. A wake shorter than one row (`wake_length_m` 0.02 or 1e-6, tests of `tests/solver/test_march.py`): the count of rows is that of before (1 or 0), the one row is cut to `L`, the health text "no wake" does not change. Tests: Task 1 test 5.
2. A last row of zero length (a leading node at `L` exactly, `t = 0`): finite loads, no fault line, on each engine. Tests: Task 1 test 4, Task 2 test 3.
3. The first steps of the cut: the wake reaches `L` and no row has gone yet (`0 < t < 1` on the oldest row). The loads change by less than a row's worth from one step to the next. Tests: Task 1 test 1 (a state of this kind), Task 2 test 1.
4. A step with `nu[0] <= 0` (a stop, a reverse) on a state with a cut wake: finite, the engines agree. Tests: the stop and reverse runs that exist, Task 2 step 4.
5. `free_wake_m=inf` on a march long enough to reach `L`: the free wake has moved the aft nodes of the last row; `t` stays in [0, 1], finite, the engines agree in `RUN_BAND`. Tests: Task 1 test 6, Task 2 test 5.

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/solver/reference/step.py` | `cut_fraction`, `cut_last_row`, the call in `march_wake`, the docstrings. |
| `src/hydrosandbox/solver/device/_wake_kernels.py`, `wake.py` | Kernels `cut_fraction` and `cut_row`, `WakeScratch.fraction`, two launches in `launch_wake`. |
| `tests/solver/test_step_wake.py`, `tests/solver/device/test_wake.py` | The tests of the rule on each engine. |
| `tests/validation/test_free_wake_craft.py`, `free_wake_craft.py` | C2 becomes a plain test; its mark, reason and guard twin go away. |
| `scripts/validate_stage2a.py`, `docs/validation/stage2a.json`, `stage2a.md`, `README.md`, `src/hydrosandbox/sim/config.py`, the design section | The record items with a cut wake made again, the user text, the results. |

---

### Task 1: The exact cut on the reference

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py` (`march_wake` near line 480: the cut near lines 522 to 529; the module docstring where it describes the cut)
- Test: `tests/solver/test_step_wake.py` (new tests); `tests/solver/test_march.py`, `test_step.py`, `test_march_junction.py`, `test_march_aft_corners.py`, `test_free_wake.py` (only where a pinned value of a march with a cut wake changes)

**Interfaces:**
- Produces: `cut_fraction(last_row: NDArray[np.float64], te_nodes: NDArray[np.float64], wake_length_m: float) -> float`: `last_row` (S, 4, 3), `te_nodes` (S, 2, 3); the fraction `t` of the Global Constraints.
- Produces: `cut_last_row(wake_rows: NDArray[np.float64], te_nodes: NDArray[np.float64], wake_length_m: float) -> NDArray[np.float64]`: `wake_rows` (K, S, 4, 3); with K = 0 or `t = 1` it returns `wake_rows` itself; else a new array with the aft corners (2 and 3) of row K - 1 moved.
- `march_wake` calls `cut_last_row` after the choice of the rows and before the core radii. `WakePhase.rows` and the `StepWake` hold the cut rows.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_step_wake.py`

1. `test_the_nearest_line_of_the_last_row_ends_at_the_wake_length`: the reference boat (`hs.reference_boat()`, the settings of the simulator: read how `tests/solver/test_free_wake.py` near line 600 builds them with `default_wake_length_m`), marched at 6 m/s until the wake is cut (for three states: the first step with `t < 1` and no row gone yet, the step where the first row goes, and 30 steps later). In each: `t` is in [0, 1]; the aft node of one line or more is at `L` from its trailing-edge node within 1e-12 m; each other aft node of the last row is at `L - 1e-12` or farther; each row but the last has the bytes of the rows that the choice of before gives (compute them in the test from the state of the step before, with `wake_advance` and the choice rule).
2. `test_cut_fraction_values`: one strip, trailing-edge nodes at the origin and at (0, 1, 0), a last row from x = -1.9 to x = -2.2 on each side: `L = 2.0` gives `t = 1/3` (1e-12); `L = 2.5` gives exactly 1.0 and `cut_last_row` returns its argument; `L = 1.9` gives exactly 0.0; a second strip whose row lies 0.1 m farther aft does not change `t` (the nearest line gives it).
3. `test_aft_nodes_with_equal_bits_have_equal_bits_after_the_cut`: a craft with a junction and a patch (the tee of `tests/solver/test_free_wake.py`), marched until the wake is cut: each pair of aft nodes of the last row with equal bytes before the cut has equal bytes after it; assert that the craft has such a pair on two parts.
4. `test_a_last_row_of_zero_length_gives_finite_loads`: a state made by hand whose last row has its leading nodes at `L` exactly (`t = 0`): `step` gives a `StepOutput` with finite loads and no fault text.
5. `test_a_wake_shorter_than_one_row_keeps_its_row_count`: `wake_length_m` 0.02 and 1e-6 on the case of `tests/solver/test_march.py::test_a_march_of_two_parts_with_a_core_and_a_wake_of_zero_or_one_row`: 1 row and 0 rows, the health texts of before; with 0.02 the aft nodes of the row are at 0.02 m from their trailing-edge nodes on the nearest line.
6. `test_the_cut_with_each_node_free_stays_in_range`: the boat with `free_wake_m=math.inf`, marched 20 steps past the first cut: at each step `t` is in [0, 1] and the loads are finite.

- [ ] **Step 2: Run them; they must fail** (the functions do not exist; test 5 fails on the distance).

- [ ] **Step 3: Implement** `cut_fraction`, `cut_last_row` and the call. Write the docstrings: the rule, "no source" for the place of the cut inside a row, the nearest line and the one fraction; the sources of the cut at a distance are design 9.3 (`alvarez2024a` §IV.A) and `shaler2023` §2.1.

- [ ] **Step 4: Run** the tests of the reference (`pixi run pytest tests/solver -q --ignore=tests/solver/device`), then `pixi run test`. A pinned value of a march with a cut wake changes: give it its new value and report old and new. Expected failures that stay: device tests that compare the device (the cut of before) with the reference on a state with a cut wake. Do not edit files under `src/hydrosandbox/solver/device/` or `tests/solver/device/`: Task 2 owns them. Report the exact list of failing tests with their values.

- [ ] **Step 5: The store.** Compare the stored reference runs of the new code with `store-before` (`tests/oracle.py`, `difference`; the scripts `~/claude-scratch/2026-11-26/smooth-limit/cmp_store.py` and `cmp2.py` did this for the last plan: read them, copy what you need into the scratch directory of this plan). For each run: no difference, or the largest change of a part force. Check that each run with no difference has a wake that does not reach `L`, and each run with a difference has one that does (give the live row count and the step count of each).

- [ ] **Step 6: Commit** (typecheck and lint clean).

---

### Task 2: The exact cut on the device

**Files:**
- Modify: `src/hydrosandbox/solver/device/_wake_kernels.py` (two new kernels after `live_rows` near line 124), `src/hydrosandbox/solver/device/wake.py` (`WakeScratch`: a new array `fraction` (1,) fp32, made where the scratch is made; `launch_wake` near line 133: two launches between `live_rows` and `wake_radii`; the docstrings: "Six launches")
- Test: `tests/solver/device/test_wake.py`, `tests/solver/device/test_step.py` (only where a pinned value changes), `tests/validation/test_free_wake_craft.py` and `free_wake_craft.py`

**Interfaces:**
- Consumes: Task 1 (`cut_fraction`, `cut_last_row` of the reference).
- Produces: kernel `cut_fraction(corners, te_nodes, live, wake_length_m: float, fraction)`: one thread; reads the row `live[0] - 1`; `fraction[0]` gets `t` (1.0 when `live[0]` is 0). Kernel `cut_row(live, fraction, corners)`: one thread for each strip; when `live[0] >= 1` and `fraction[0] < 1.0`, corners 3 and 2 of ring `(live[0] - 1) * S + s` get `c0 + t * (c3 - c0)` and `c1 + t * (c2 - c1)`; else no write. `launch_wake` keeps its signature.

- [ ] **Step 0: Before any edit**, save in `~/claude-scratch/2026-11-26/wake-cut/device-before/` the device wrenches (`runs.device_run(name).part_wrench`, `.npy`) of each run of `tests/solver/device/runs.py`, and run the GPU tests C1 and C2 of `tests/validation/test_free_wake_craft.py` one time (C2 is a strict expected failure now: 0.02833 N, 0.01269 N m).

- [ ] **Step 1: Write the failing tests** in `tests/solver/device/test_wake.py`

1. `test_the_device_cut_is_the_cut_of_the_reference`: on the launch helpers of that file (`tests/solver/device/cases.py`), a boat state and a MiniPOC state at three steps (the first step with `t < 1`, the step where the first row goes, 30 steps later): `scratch.fraction` against `cut_fraction` of the reference at the fp32 corners, and the corners of the last live row against `cut_last_row`, within `KERNEL_BAND` (use the compare functions of `solver/device/compare.py` as the other tests of the file do); each other live row has the bytes of the row before the two new launches (run the launches of before and compare).
2. `test_device_aft_nodes_with_equal_bits_have_equal_bits_after_the_cut`: the craft with a junction of Task 1 test 3.
3. `test_a_device_last_row_of_zero_length_gives_finite_loads`: the state of Task 1 test 4 through `DeviceEngine.step`: an output with finite loads, no fault.
4. `test_no_cut_keeps_the_bytes`: a state whose wake does not reach `L`: the corners after `launch_wake` have the bytes that the four launches of before give, and `fraction[0]` is exactly 1.0.
5. `test_the_device_cut_with_each_node_free_stays_in_range`: the boat with `free_wake_m=math.inf`, 20 steps past the first cut: `fraction[0]` in [0, 1] at each step, finite loads, the part forces within `RUN_BAND` of the reference at the last step.

- [ ] **Step 2: Run them; 1, 2, 4 and 5 must fail.**

- [ ] **Step 3: Implement** the kernels, the array and the launches.

- [ ] **Step 4: Run** `pixi run pytest tests/solver/device -q`, then `pixi run test`. Expected: pass, with the failing tests that Task 1 reported now passing. Report the force and moment error of each run (`run_errors`), with the stop and reverse runs named. A pinned device value of a march with a cut wake gets its new value: report old and new.

- [ ] **Step 5: C1 and C2.** Run the two GPU sweep tests. C2 must now hold its band: remove its strict mark, its reason constant, the guard twin `test_c2_the_distances_stay_near_their_measured_values` and the constants that only they use; delete the sweep parameters `wake_length_m` and `live` of `tests/validation/free_wake_craft.py` if no test uses them. If C2 fails its band, do not tune it: keep the strict form with the new values and report. Report the four distances (C1 and C2, force and moment).

- [ ] **Step 6: The bytes and the graph.** Each device run whose wake does not reach `L` has the bytes of its file of Step 0; for each other run report the largest change of a part force. The test of the one captured graph passes. `pixi run test-oracle` passes.

- [ ] **Step 7: Commit** (typecheck and lint clean).

---

### Task 3: The record and the texts

**Files:**
- Modify: `tests/validation/` (only where a pinned value or a comment gives a value that changed)
- Modify: `scripts/validate_stage2a.py` (texts that give a value by hand), `docs/validation/stage2a.json` and `stage2a.md`, `tests/validation/test_record_page.py`
- Modify: `README.md`, `src/hydrosandbox/sim/config.py` (docstring of `Lattice.wake_length_m`)
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "Results of 19.33" at the end of section 19.33)

**Interfaces:**
- Consumes: Tasks 1 and 2 and their reports.

- [ ] **Step 1: The validation tier.** `pixi run test-validation` (log in the scratch directory; wait for it in the foreground). Expected: pass. A test that fails a band with the new values is not tuned (strict expected failure, report). Report each printed record value that changed.

- [ ] **Step 2: The record.** `scripts/validate_stage2a.py` has `--record --items <names>` and `--page` (`RECORD_ITEMS` near line 561). For each record item say if one of its marches has a wake that reaches `wake_length_m` (step count times row length against the wake length, or the live row count). Add the `seconds` of these items in the present `docs/validation/stage2a.json`. If the sum is 120 minutes or less: make these items again with `--record --items`, then `--page`, and report each value that changed, before and after. If it is more: do NOT start; make again the item `free_wake` only, then `--page`, and report the list of the other items with their times. Each item that is not made again must keep its values.

- [ ] **Step 3: The texts.** `README.md`: the wake cut (the wake ends at `wake_length_m` on its nearest line; a row is cut, not only dropped; no source for the place of the cut inside a row); remove the limit line "the settled load makes a step of about 0.055 N when the speed changes the count of live wake rows" and each sentence that says C2 is a strict expected failure; the section "Validation" (C2 is a plain test now); each number that changed, from the record or from a task report (name the source of each in your report). The docstring of `Lattice.wake_length_m`: one sentence on the exact cut. `grep -rn "row count\|count of live\|strict" README.md` to find the places.

- [ ] **Step 4: The design.** Add "**Results of 19.33 (2026-11-26).**" at the end of section 19.33: a table of E1 to E7 with the measured values and "holds" or "strict expected failure"; C2 on the GPU before and after; the runs that kept their bits and the largest change of each run that did not; the step time (the coordinator gives the values); what the tasks found that 19.33 did not say. Do not edit the rules of 19.33 or any other section.

- [ ] **Step 5: Run** `pixi run test`, `pixi run test-oracle`, the record page test, typecheck, lint. Report each summary line. Commit.

---

## After the last task

The whole-branch review, then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis. The far wake of 19.33 stays an open question for him.
