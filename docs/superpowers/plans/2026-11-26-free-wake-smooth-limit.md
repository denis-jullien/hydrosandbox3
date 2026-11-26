# Free Wake Amendment 2 (Smooth Free Limit) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the switch of the free limit of the free wake (design 19.31, rule 3) by a weight, so that the settled loads are a smooth function of the joint angles and of the speed.

**Architecture:** A wake node moves by `weight * dt * v`. The reference gets `node_weights` in place of `free_nodes`; the device kernel `node_points` writes a weight for each node, and the kernels `displace` and `displace_lead` use it. Nothing else of the step changes.

**Tech Stack:** Python 3.14, NumPy (reference, fp64), Warp 1.19 (device, fp32), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.31, block "Amendment 2 (2026-11-26; approved by Denis): a smooth free limit" (find it with `grep -n "Amendment 2 (2026" <file>`; it ends at the heading `### 19.32`). The rule numbers (rule 1 to rule 9) are those of 19.31 and of its amendment 1. Prototype (read-only, not in the repository): `~/claude-scratch/2026-11-26/trim-probe/ramp_proto.py` (the reference with the weight), `rake_sweep.py` (the GPU sweep that shows the jump), and their logs.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. A wake goes to -x. "Behind the limit" is a smaller x.
- No new physics. Each rule of this plan is a rule of amendment 2. If the code needs a rule that the amendment does not give, stop and report it; do not make one.
- The weight, exactly (the ramp AHEAD of the limit; Denis chose it on 2026-11-26 after Tasks 1 and 2 built the ramp behind the limit; Task 4 makes the change): `x_lim` = the smallest x of the trailing-edge nodes minus `free_wake_m`; `L = 2 * nu[0] * dt_s`. `weight = 0` when `x <= x_lim`; `weight = 1` when `x >= x_lim + L`; else `weight = (x - x_lim) / L`. Write it by these three cases in this order (a comparison first), so that a node at or behind the limit has the weight 0 exactly and a node at or ahead of `x_lim + L` has the weight 1 exactly. `free_wake_m=inf`: each weight is 1. A step with `nu[0] <= 0` has no free node (rule 9): each weight is 0. A node that does not exist has the weight 0. (The text of Tasks 1 and 2 below gives the first form, the ramp behind the limit: weight 1 for `x >= x_lim`, 0 for `x <= x_lim - L`. It is kept as the record of what they built.)
- A node moves by `weight * dt_s * v`. A node with the weight 0 keeps its bits (also a -0.0). The velocity is computed at the nodes with a weight above 0 only.
- `free_wake_m=None` and `free_wake_m=math.inf` give the results of before this plan, bit for bit, on the two engines (with `inf`: `1.0 * value` must be written so that the bits are those of before; check it against the stored values).
- Bands are hard: `KERNEL_BAND` 2e-5, `RESIDUAL_BAND` 1e-5, `RUN_BAND` 1e-4 (`solver/device/compare.py`); 0.002 N and 0.002 N m for the tests C1 and C2 below. A band that fails is not tuned: the test becomes a strict expected failure with the measured value in its reason, and the task report lists it for Denis.
- The reference has no loop over rings, segments or points. A function of the reference is the twin of the device kernel of the same job.
- The device: no allocation in a step, no launch size or launch argument that reads a device value (one captured graph). Look up each Warp call in the installed package or in an existing kernel of `solver/device/`; do not write Warp API from memory.
- Refactors delete the old surface and migrate the callers in the same commit. No shim: `free_nodes` goes away.
- Comments, docstrings and documents: Simplified Technical English (short sentences, one word for one thing). The ramp has no source: say "no source".
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path (`git add <files>`), never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail note`.
- Scratch and logs: `~/claude-scratch/2026-11-26/smooth-limit/` (not `/tmp`, not the repository). Delete what is not a result.
- One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, hold no VRAM while idle. Do not start two GPU runs at one time.
- There is no bare `python`: use `pixi run python`. Test commands: `pixi run test` (default), `pixi run test-validation` (about 25 minutes), `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint` (read the LAST line of typecheck and lint before you say they are clean). While a file of the reference changes, each default run computes the stored results again (about 220 s more); this is expected.
- The store of before this plan is copied in `~/claude-scratch/2026-11-26/smooth-limit/store-before/` (a copy of `.pytest_cache/d/hs-oracle` at commit b2e0a48). Read only. `tests/oracle.py` (`difference`) compares two values field by field and bit by bit.

## Review Focus

1. A node exactly at `x_lim` (the start corners of the aftmost part, `x == x_lim`) has the weight 0, and a node exactly at `x_lim + L` has the weight 1, on the two engines, also when `x_lim + L` rounds in fp32. Tests: reference `test_the_weight_is_zero_at_the_limit_one_ahead_of_the_ramp_and_linear_between`; device `test_a_node_at_the_limit_has_the_weight_0_and_a_node_at_the_end_of_the_ramp_the_weight_1`.
2. A node within fp32 round-off of `x_lim` or of `x_lim + L`: its weight is 0 or 1 on one engine and a value near it on the other. Expected: its move is below the kernel band, and the run band holds (`LIMIT_MARGIN_M` in `test_free.py`: such a node is not compared). Tests: device `test_the_device_weight_is_the_weight_of_the_reference`, `test_a_corner_in_the_ramp_moves_by_its_weight` and the device test of item 1.
3. `nu[0]` small and positive: `L` is small, a node can go from weight 0 to weight 1 in one step. Expected: finite values, no division by zero when `L` rounds to 0 in fp32 (`x > x_lim` and `L > 0` are tested before the quotient). Tests: reference `test_a_ramp_of_length_zero_is_the_switch`; device `test_a_small_forward_speed_gives_finite_weights`.
4. Two node lines of two parts that start at one place (a junction): equal bits before the move give equal bits after it (rule 5), with a weight between 0 and 1. Tests: the tests of rule 5 that exist, run with a state that has nodes in the ramp (Task 1 test 3, Task 2 test 3).
5. A march with `free_wake_m=inf` or None must not change by one bit. Tests: Task 1 step 5, Task 2 step 6.

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/solver/reference/free_wake.py`, `step.py`, `__init__.py` | `node_weights` in place of `free_nodes`; `wake_free` and `moved_wake` with weights; docstrings. |
| `src/hydrosandbox/solver/device/_free_kernels.py`, `free.py` | The weight on the device: `free_limit`, `node_points`, `displace`, `displace_lead`, `FreeWake`. |
| `tests/solver/test_free_wake.py`, `tests/solver/device/test_free.py` | The weight tests on each engine. |
| `tests/validation/test_free_wake_craft.py`, `free_wake_craft.py` | Tests C1 and C2 (the sweeps), the new values of test 5 and 6. |
| `scripts/validate_stage2a.py`, `docs/validation/stage2a.json`, `stage2a.md`, `README.md`, `src/hydrosandbox/sim/config.py`, the design section | Record item 15 made again, the user text, the results. |

---

### Task 1: The weight on the reference

**Files:**
- Modify: `src/hydrosandbox/solver/reference/free_wake.py` (`free_nodes` near line 225 goes away; new `node_weights`; `wake_free` near line 235; `moved_wake` near line 92; the module docstring: rule 3 with the weight)
- Modify: `src/hydrosandbox/solver/reference/step.py` (docstrings only: `FlowSettings.free_wake_m`, the module docstring item 7), `src/hydrosandbox/solver/reference/__init__.py` (the phase table names `node_weights`)
- Test: `tests/solver/test_free_wake.py` (the tests of `free_nodes` near lines 185 to 195 become tests of `node_weights`; `tests/solver/device/test_free.py` imports `free_nodes` near lines 22 and 176: give it `node_weights(...) > 0` in this task so that the suite imports; Task 2 owns the rest of that file)

**Interfaces:**
- Produces: `node_weights(points: ArrayLike, te_nodes: ArrayLike, free_wake_m: float, row_m: float) -> NDArray[np.float64]`: the weight (N,) of each point of `points` (N, 3) by the three cases of the Global Constraints, with `L = 2 * row_m`; `row_m` is `nu[0] * dt_s` of the step (positive: `step` calls the phase only when `nu[0] > 0`). `free_wake_m=math.inf` gives ones. `L == 0.0` gives 1 at or ahead of the limit and 0 behind it.
- Produces: `wake_free(layout, settings, geometry, gamma, wake, rows, row_gamma, lead, row_m: float)` (one new argument, the last; `step` gives `float(nu[0]) * settings.dt_s`). The velocity is computed at the nodes with a weight above 0; the shift of a node is `weight * dt_s * velocity`.
- Produces: `moved_wake(strip_line, rows, lead, shift, free)` keeps its signature: `free` is `weights > 0`, and the caller gives the weighted shift. A node with the weight 0 keeps its bits.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_free_wake.py`

1. `test_the_weight_is_one_at_the_limit_zero_behind_the_ramp_and_linear_between`: trailing-edge nodes with the aftmost x at -0.9; `free_wake_m=0.0`, `row_m=0.03` (L = 0.06). Points with x = -0.5, -0.9, -0.915, -0.93, -0.945, -0.96, -1.0 give the weights 1, 1 (exactly `1.0`), 0.75, 0.5, 0.25, 0, 0 (the middle three within 1e-12). With `free_wake_m=0.4` the same pattern 0.4 m farther aft. With `math.inf` each weight is exactly 1.0.
2. `test_a_ramp_of_length_zero_is_the_switch`: `row_m=0.0`: weights 1 at and ahead of the limit, 0 behind it, all finite.
3. `test_corners_with_equal_bits_have_equal_bits_after_a_weighted_move`: the test of rule 5 of this file that exists, on a state of a craft with a junction that has nodes in the ramp (assert first that one node or more has a weight strictly between 0 and 1).
4. `test_a_node_in_the_ramp_moves_by_its_weight`: on a marched state of the boat, call the phase with `free_wake_m=0.0`; for a node with a weight between 0 and 1, the move of its corners is `weight * dt_s * v` with `v` the velocity that `node_velocity` gives at its place (1e-12 relative), and a node with the weight 0 keeps its bytes.
5. `test_the_settled_load_is_smooth_in_the_rake` (C1 on the reference; mark it for the validation tier as the slow reference tests of this repository are marked, read `pyproject.toml` and a slow test that exists): the reference boat at pitch 1.1672874 deg and 6 m/s (`nu = (6 cos, 0, 6 sin, 0, 0, 0)`), one running march, the rake at -0.74 to -0.64 deg in steps of 0.01 deg, 250 steps at the first point and 120 at each other, the mean of the last 20 steps of the sum of the part wrenches: the vertical force and the pitch moment are within 0.002 N and 0.002 N m of their least-squares parabola in the rake. (The prototype `ramp_proto.py` is this test; with the switch the distances are 0.0175 and 0.0133.)

- [ ] **Step 2: Run them; they must fail** (1, 2 and 4 on the missing function or argument; 5 with about 0.0175: run it one time before the change and report the two distances).

- [ ] **Step 3: Implement** `node_weights`, the weighted `wake_free`, the call in `step`, and delete `free_nodes` (`grep -rn "free_nodes" src tests scripts` must be empty after). Write the docstrings: rule 3 with the weight, "no source" for the ramp and its length.

- [ ] **Step 4: Run** the tests of the file, then `pixi run test`. Expected: pass, but for device tests that compare the device (the switch) with the reference (the weight) on a state with nodes in the ramp. Do not edit files under `src/hydrosandbox/solver/device/` or device tests beyond the import named above: Task 2 owns them. Report the exact list of failing tests with their values.

- [ ] **Step 5: `inf` and None did not change.** Compare the stored reference runs of the new code with `store-before` (`tests/oracle.py`, `difference`): `boat free all` (inf) and each run with None: no difference in a numerical field. The runs with `free_wake_m=0.0` change: report the largest change of a part force of each.

- [ ] **Step 6: Commit** (typecheck and lint clean).

---

### Task 2: The weight on the device

**Files:**
- Modify: `src/hydrosandbox/solver/device/_free_kernels.py` (`free_limit` near line 22, `node_points` near line 39, `displace` near line 128, `displace_lead` near line 166), `src/hydrosandbox/solver/device/free.py` (`FreeWake`: a new array `weight` (N,) fp32; `limit` becomes (2,): the limit and the ramp length `L`; `free_wake`, `launch_free`, the docstrings)
- Test: `tests/solver/device/test_free.py`, `tests/solver/device/test_step.py` (the free runs), `tests/validation/test_free_wake_craft.py` and `free_wake_craft.py` (C1 and C2 on the GPU engine)

**Interfaces:**
- Consumes: Task 1 (`node_weights`, the reference with the weight; the stored reference runs with 0.0 are made again by the store).
- Produces: `free_limit` writes `limit[0]` (the limit; plus infinity when `nu[0] <= 0`, as today) and `limit[1]` = `2 * nu[0] * dt_s` (it reads `dt_s` from `scalars[0]`, as `displace` does; 0 when `nu[0] <= 0`). `node_points` writes `weight[n]` by the three cases and `active[n] = 1` when the weight is above 0. `displace` and `displace_lead` move a corner by `weight[node] * dt_s * (velocity[node] + bound_velocity[node])` when the node is active; a node that is not active keeps its bits. `launch_free` keeps its signature.

- [ ] **Step 0: Before any edit**, save in `~/claude-scratch/2026-11-26/smooth-limit/device-before/`: the device wrenches (`runs.device_run(name).part_wrench`, `.npy`) of each free run of `tests/solver/device/runs.py`; and the two sweeps of tests 5 and 6 below with the code as it is (the switch): the distances from the fit (expected about 0.02 N for the rake; the value of the speed sweep is not known: report it).

- [ ] **Step 1: Write the failing tests**

1. `test_free.py`, `test_the_device_weight_is_the_weight_of_the_reference`: on the launch helpers of that file (a boat state and a MiniPOC state with live rows), `free_wake_m` in `(0.0, 0.4, math.inf)`: `free.weight.numpy()` against `node_weights` of the reference at the fp32 points: equal bits where the reference gives 0 or 1, within `KERNEL_BAND` between them; `active` is `weight > 0`; assert that the state has one node or more with a weight strictly between 0 and 1 (for 0.0 and 0.4).
2. `test_free.py`, `test_a_small_forward_speed_gives_finite_weights`: `nu[0] = 1e-30` (L rounds to 0 in fp32): each weight is 0 or 1 and finite; and the test of rule 9 that exists (`nu[0]` in 0.0, -0.0, -1.0) still passes with each weight 0.
3. `test_free.py`: the test of rule 5 on the device that exists passes on a state with nodes in the ramp (assert that it has one).
4. `test_free.py`, `test_a_corner_in_the_ramp_moves_by_its_weight`: for a node with a weight between 0 and 1 the move of its corners is `weight * dt_s * (velocity + bound_velocity)` within `KERNEL_BAND` of the reference move of Task 1 test 4.
5. `tests/validation/test_free_wake_craft.py`, `test_c1_the_settled_load_is_smooth_in_the_rake`: the GPU engine (`hs.build`), the sweep of Task 1 test 5 (150 steps for each point after 400 at the first): within 0.002 N and 0.002 N m of the parabola.
6. `tests/validation/test_free_wake_craft.py`, `test_c2_the_settled_load_is_smooth_in_the_speed`: the boat at pitch 1.1672874 deg and rake -0.5972456 deg, the speed `U` from 6.00 to 6.25 m/s in steps of 0.01 m/s (`nu = (U cos, 0, U sin, 0, 0, 0)`), one running march, 400 steps at the first point and 150 at each other, the mean of the last 20: the vertical force and the pitch moment are within 0.002 N and 0.002 N m of their least-squares polynomial of degree 3 in `U`.

- [ ] **Step 2: Run them; 1, 4, 5 and 6 must fail** (or 6 passes already: then say so and report its value with the switch from Step 0; the test stays).

- [ ] **Step 3: Implement** the kernels and the `weight` array.

- [ ] **Step 4: Run** `pixi run pytest tests/solver/device -q`, the two sweep tests, then `pixi run test`. Expected: pass, with the failing tests that Task 1 reported now passing. Report the distances of the two sweeps and the force and moment error of each free run (`run_errors`).

- [ ] **Step 5: The step graph is one graph**, and the step time: the test of the captured graph passes; the p50 of 200 calls of `DeviceEngine.step` with the default for the boat and the MiniPOC before (Step 0 tree, measure it there) and after, with the count of active nodes of each. A record, not a pass value.

- [ ] **Step 6: `inf` and None did not change on the device.** The device wrenches of `boat free all` and of each run with None have the bytes of the files of Step 0. `pixi run test-oracle` passes. The runs with 0.0 change: report the largest change of a part force of each.

- [ ] **Step 7: Commit** (typecheck and lint clean).

---

### Task 3: The record, the values of the craft tests, the texts

Task 3 runs after Task 4.

**Files:**
- Modify: `tests/validation/test_free_wake_craft.py`, `free_wake_craft.py` (only where a pinned value or a comment gives a value that changed)
- Modify: `scripts/validate_stage2a.py` (texts of item 15 that give a value by hand), `docs/validation/stage2a.json` and `stage2a.md` (item 15 made again), `tests/validation/test_record_page.py`
- Modify: `README.md` (section "The free wake"), `src/hydrosandbox/sim/config.py` (docstring of `Lattice.free_wake_m`)
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "Results of amendment 2" after the block of amendment 2 and before the heading `### 19.32`)

**Interfaces:**
- Consumes: Tasks 1 and 2.

- [ ] **Step 1: The validation tier.** `pixi run test-validation` (about 25 minutes; log in the scratch directory). Expected: pass. A test of 19.31 or of amendment 1 that fails its band with the new values is not tuned: strict expected failure with the value, and report it. Report the new values of test 5 (the boat elevator Fz with 0, 0.4 and `inf`; before: 72.959, 72.820, 72.794 N), of the mesh x2 change, of test 6 (scatter; before 1.19 N) and of the 800 steps.

- [ ] **Step 2: Record item 15.** Read how `scripts/validate_stage2a.py` selects items (its options and `--page`). Make item 15 again with the new code and keep items 1 to 14 as they are: if the script can run one item, run item 15 only (the wing cases use `inf` and must give the values of before: check that they did); if it cannot, report it and do NOT start a full run of more than 90 minutes: make the craft part of item 15 again with the functions of the script from a short driver in the scratch directory, write the values into the json through the script's own writer, and say exactly what you did. Then `--page`. Report each value of item 15 that changed, before and after.

- [ ] **Step 3: The texts.** `README.md` and the docstring of `free_wake_m`: rule 3 with the weight (a node less than two wake rows ahead of the limit moves with a weight from 0 at the limit to 1; no source); each number that changed, from the record or from a task report of this plan (name the source of each in your report); the limit "the wake of the aftmost part does not move with 0" stays true. `grep` for each sentence that says a node is free or not by a switch and correct it.

- [ ] **Step 4: The design.** Add "**Results of amendment 2 (2026-11-26).**" after the block of amendment 2: a table of C1 to C5 with the measured values and "holds" or "strict expected failure"; the values of the switch from Task 2 Step 0; the step time before and after with the count of active nodes; each value of 19.31 that changed; what the tasks found that the amendment did not say (the speed sweep C2 is not smooth with each setting: the wake cut at `wake_length_m` is a second switch, with the measured jumps; it waits for Denis). The values are those of the ramp ahead (Task 4); give the values of the ramp behind (Tasks 1 and 2) in one more column where a task report has them. Do not edit the rules, the amendment text or section 19.32.

- [ ] **Step 5: Run** `pixi run test`, `pixi run test-oracle`, the record page test, typecheck, lint. Report each summary line. Commit.

---

### Task 4: The ramp ahead of the limit (runs before Task 3)

Denis chose the ramp ahead of the limit on 2026-11-26 (design 19.31, amendment 2, "Change of the ramp"). Tasks 1 and 2 built the ramp behind the limit. This task changes the two formulas and puts back each test that the first form made weaker.

**Files:**
- Modify: `src/hydrosandbox/solver/reference/free_wake.py` (`node_weights`, the module docstring), `step.py` and `__init__.py` (docstrings that describe the ramp)
- Modify: `src/hydrosandbox/solver/device/_free_kernels.py` (`node_points`: the three cases; the docstrings of `free_limit` and `node_points`), `free.py` (docstrings)
- Test: `tests/solver/test_free_wake.py`, `tests/solver/device/test_free.py`, `tests/solver/device/test_step.py`, `tests/sim/test_simulator.py`, `tests/validation/test_free_wake_craft.py`, `free_wake_craft.py`

**Interfaces:**
- Consumes: Tasks 1 and 2 (the weight arrays, `limit` (2,), the sweep helpers). No signature changes.
- Produces: `node_weights` and `node_points` give the weight of the Global Constraints: 0 for `x <= x_lim`, 1 for `x >= x_lim + L`, `(x - x_lim) / L` between. `limit[0]` and `limit[1]` keep their meaning (`x_lim`, `L`). With `L == 0.0`: 0 at and behind the limit, 1 ahead of it.

- [ ] **Step 1: Change the weight tests to the new rule, and see them fail.**

1. `tests/solver/test_free_wake.py`, `test_the_weight_is_zero_at_the_limit_one_ahead_of_the_ramp_and_linear_between` (in place of `test_the_weight_is_one_at_the_limit_...`): aftmost x at -0.9, `free_wake_m=0.0`, `row_m=0.03` (L = 0.06). Points with x = -0.5, -0.84, -0.855, -0.87, -0.885, -0.9, -1.0 give the weights 1, 1 (exactly `1.0`), 0.75, 0.5, 0.25, 0 (exactly `0.0`), 0 (the middle three within 1e-12). With `free_wake_m=0.4` the same pattern 0.4 m farther aft. With `math.inf` each weight is exactly 1.0.
2. `test_a_ramp_of_length_zero_is_the_switch`: `row_m=0.0`: 0 at and behind the limit, 1 ahead of it, all finite.
3. `tests/solver/device/test_free.py`, the test of the device weight against `node_weights`: the same assertions with the new rule; assert (no `if`) that the state has one node or more with a weight strictly between 0 and 1 for 0.0 and for 0.4.
4. The tests of a node in the ramp (reference test 4 of Task 1, device test 4 of Task 2) and the tests of rule 5 with a node in the ramp keep their assertions: check that their states still have a node in the ramp (the ramp is now ahead of the limit: a node of the sheet of a front part within two rows of the aftmost trailing edge). If a state has none, choose a state that has one; do not drop the assertion.

- [ ] **Step 2: Put back the tests of the lone wing.** With the ramp ahead no node behind the aftmost trailing edge moves, so a lone wing with a straight trailing edge and the default has the bits of `None` again (19.31 interface sentence; test A3 of amendment 1). Tasks 1 and 2 made these tests weaker; put each back in its form of commit bee2b59 (`git show bee2b59:<file>`), and list each in the report:
   - `tests/solver/test_free_wake.py`: `test_a_lone_wing_with_a_straight_trailing_edge_at_0_moves_only_the_ramp_nodes_in_forward_motion`, `test_at_0_the_nodes_ahead_of_the_ramp_move_and_the_others_do_not`, `test_a_lone_wing_with_the_default_has_the_bits_of_none_in_a_stop_and_in_reverse` (their names and bodies of bee2b59, adapted only where a signature changed; in the second, a node at or behind the limit keeps its bytes, a node at or ahead of `x_lim + L` moves by `dt_s * v`).
   - `tests/solver/device/test_step.py`: the device test A3 of the lone wing (bits of `None` on each step, with the stop steps, the `-0.0` step and the reverse steps of bee2b59; no `print`).
   - `tests/sim/test_simulator.py::test_one_part_gives_the_same_result_for_each_wake_core`: without `free_wake_m=None`, as at bee2b59.
   Run them now: those that need the bits of `None` must fail with the ramp behind.

- [ ] **Step 3: Implement** the three cases on the reference (`node_weights`) and on the device (`node_points`), and correct each docstring and comment that says where the ramp is (`grep -rn "x_lim - L\|behind it\|behind the limit\|at and ahead of the limit" src tests`). The ramp and its length have no source: the texts keep "no source".

- [ ] **Step 4: Run** the tests of the two files, `pixi run pytest tests/solver/device -q`, then `pixi run test`. Expected: pass. Report the force and moment error of each free run (`run_errors`).

- [ ] **Step 5: The sweeps.** Run the reference rake sweep (`test_the_settled_load_is_smooth_in_the_rake`, about 17 minutes; log in the scratch directory) and the GPU tests C1 and C2. Expected: the rake sweeps within 0.002 N and 0.002 N m (the prototype of the ramp ahead on the reference: 0.00003 N and 0.00002 N m). C2 stays a strict expected failure (its cause is the wake cut, not the free limit): put the new measured values in its reason and in the guard twin (3 times the measured value); do not change the band. Report each distance.

- [ ] **Step 6: `inf` and None did not change; the cost.** The stored reference runs against `store-before` (`tests/oracle.py`, `difference`) and the device wrenches against `~/claude-scratch/2026-11-26/smooth-limit/device-before/`: `boat free all` and each run with None have no difference (bytes). The runs with 0.0: report the largest change of a part force of each from the switch. `pixi run test-oracle` passes. The step time: p50 of 200 calls of `DeviceEngine.step` with the default for the boat and the MiniPOC, with the count of active nodes of each (the measurement of Task 2 Step 5: use its script in the scratch directory if it is there; before, with the switch: boat 1.96 ms and 724 nodes, MiniPOC 3.83 ms and 890 nodes; with the ramp behind: 2.01 ms and 854, 4.05 ms and 1088). Expected: no more active nodes than with the switch. A record, not a pass value.

- [ ] **Step 7: Commit** (typecheck and lint clean; read the LAST line of each).

---

## After the last task

The whole-branch review, then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis.
