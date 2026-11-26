# Free Wake Amendment 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build amendment 1 of design 19.31: no free wake node on a step with no forward motion (rule 9), the corrected tests 3 and 5, and an identity and a document that follow the behaviour of `free_wake_m`.

**Architecture:** Rule 9 is one condition on each engine: the reference does not call phase `wake_free` on a step with `nu[0] <= 0`; the device kernel `free_limit` writes a limit of plus infinity on such a step, so no node is active and each corner keeps its bits. The identity gets one table of "the value that a document with no field means"; `from_document` and `identity` read it.

**Tech Stack:** Python 3.14, NumPy (reference, fp64), Warp 1.19 (device, fp32), pytest, pixi.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.31, block "Amendment 1 (2026-11-26; approved by Denis)" at the end of the file (parts A to E). The rule and test names below (rule 9, A1 to A3, test 3, test 5) are those of that block. Probe (read-only, not in the repository): `~/claude-scratch/2026-11-26/free-wake-amend/probe_stop_rule.py` and its log.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. `nu[0]` is the surge velocity of the body.
- No new physics. Each rule of this plan is a rule of amendment 1. If the code needs a rule that the amendment does not give, stop and report it; do not make one.
- Bands are hard: `KERNEL_BAND` 2e-5, `RESIDUAL_BAND` 1e-5, `RUN_BAND` 1e-4 (`solver/device/compare.py`), 0.1 % for test 5. A band that fails is not tuned: the test becomes a strict expected failure with the measured value in its reason, and the task report lists it for Denis.
- `free_wake_m=None` gives the results of before, bit for bit, on the two engines.
- A march with `nu[0] > 0` at each step gives the results of before this plan, bit for bit, with each value of `free_wake_m`, on the two engines.
- The reference has no loop over rings, segments or points. A function of the reference is the twin of the device kernel of the same job.
- The device: no allocation in a step, no launch size or launch argument that reads a device value (one captured graph). Look up each Warp call in the installed package or in an existing kernel of `solver/device/`; do not write Warp API from memory.
- Comments, docstrings and documents: Simplified Technical English (short sentences, one word for one thing). A rule with no source says "no source".
- Refactors delete the old surface and migrate the callers in the same commit. No shim.
- Commits: one line, a short subject and then the load-bearing facts and numbers. No co-author line. Stage by path (`git add <files>`), never `git add -A` or `-a`. Never stage `.trail/`. Do not run `trail note`.
- Scratch and logs: `~/claude-scratch/2026-11-26/free-wake-amend/` (not `/tmp`, not the repository). Delete what is not a result.
- One GPU (RTX 5060 Ti 16 GB), shared: read `memory.free` from `nvidia-smi` before a GPU run, leave 1 GB, hold no VRAM while idle.
- There is no bare `python`: use `pixi run python`. Test commands: `pixi run test` (default), `pixi run test-validation` (about 25 minutes), `pixi run test-oracle`, `pixi run typecheck`, `pixi run lint`. While a file of the reference changes, each default run computes the stored results again (about 220 s); this is expected.
- The store of before this plan is copied in `~/claude-scratch/2026-11-26/free-wake-amend/store-before/` (a copy of `.pytest_cache/d/hs-oracle` at commit 2f337a2). Read only. `tests/oracle.py` (`difference`) compares two values field by field and bit by bit.

## Review Focus

1. A step with `nu[0]` exactly 0, and one with `-0.0`: no node is free on the two engines (the test of the march is `nu[0] > 0`). Tests: Task 1 test 1, Task 2 test 1.
2. The first step after a stop: the nodes are free again and the row that this step sheds is closed on the row behind it. Tests: Task 1 test 2, Task 2 test 3 (the run band).
3. A march with only forward steps must not change by one bit. Tests: Task 1 step 5, Task 2 step 6 (the store of before).
4. A document with `"free_wake_m": null` and one with no field are one configuration with one identity; a document with `0` is another one. Test: Task 3 tests 1 to 3.
5. A document written by this version (the field is always there) reads back to the same configuration for None, 0, 0.4 and `inf`. Test: Task 3 test 4 (exists: `test_free_wake_m_goes_through_a_document`).

## File Structure

| File | Job |
|---|---|
| `src/hydrosandbox/solver/reference/step.py`, `free_wake.py` | Rule 9 in `step`; the docstrings. |
| `src/hydrosandbox/solver/device/_free_kernels.py`, `free.py` | Rule 9 in `free_limit`. |
| `tests/solver/test_free_wake.py`, `tests/solver/device/test_free.py`, `runs.py`, `test_step.py` | Tests A1 to A3; the stop run in the band. |
| `src/hydrosandbox/project/document.py`, `tests/sim/test_simulator.py` | Part D: the value of a missing field, the identity. |
| `tests/validation/test_free_wake_craft.py`, `test_free_wake_wing.py`, `free_wake_wing.py` | Tests 5 and 3 of the amendment. |
| `scripts/validate_stage2a.py`, `docs/validation/stage2a.md`, `scripts/crosscheck_ptera.py`, `README.md`, `sim/config.py`, the design section | The record page text, the small items, the user text, the results. |

---

### Task 1: Rule 9 on the reference

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py` (phase 7 of `step`, near line 679; the module docstring item 7; the docstrings of `step` and of `FlowSettings.free_wake_m`)
- Modify: `src/hydrosandbox/solver/reference/free_wake.py` (the module docstring: rule 9)
- Test: `tests/solver/test_free_wake.py`

**Interfaces:**
- Produces: `step` does not call `wake_free` when `inputs.nu[0] <= 0` (the same test as `march_wake`: `forward = bool(nu[0] > 0.0)`). The state then gets `phase.rows` and `phase.junction.lead`, as with `free_wake_m=None`. No signature changes.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_free_wake.py` (use the helpers of that file for a craft with free nodes at 0, for example the boat or a T craft of `tests/solver/device/cases.py`; read the file first)

1. `test_no_node_moves_on_a_step_with_no_forward_motion` (A1), parametrized on `nu[0]` in `(0.0, -0.0, -1.0)`: march 6 forward steps with `free_wake_m=0.0` on a craft that has free nodes; copy the state (`copy.deepcopy`); make one step with that `nu[0]` from each copy, one with `free_wake_m=0.0` and one with `free_wake_m=None`. Assert `state.wake_rows.tobytes()` and `state.lead.tobytes()` are equal for the two, and that the part wrenches of the two steps have equal bytes. Assert first that the 6 forward steps moved a node (the state differs from a None march), so the test cannot pass with no free node.
2. `test_the_nodes_are_free_again_after_a_stop`: 6 forward steps, 3 steps with `nu[0] = 0`, then 2 forward steps, with 0.0 and with rule 9 made by hand (the same march, `free_wake_m=None` on the 3 stop steps and 0.0 on the others). Assert the wake rows, the start corners and the wrenches of each step have equal bytes. Assert that the state after the last step differs from the state before it by more than the body motion at one free node or more (compare with a last step made with None).
3. `test_a_lone_wing_with_the_default_has_the_bits_of_none_in_a_stop_and_in_reverse` (A3): the flat plate of `helpers.plate` (one lifting part, a straight trailing edge), 5 forward steps, 3 steps with `nu[0] = 0`, 3 steps with `nu[0] = -1`, 4 forward steps (surge 6 m/s, heave 0.3 m/s); `free_wake_m` 0.0 against None. Assert equal bytes of the part wrenches of each step and of `wake_rows` and `lead` after the last step.

- [ ] **Step 2: Run them; tests 1 and 3 must fail** (`pixi run pytest tests/solver/test_free_wake.py -k "no_forward or after_a_stop or lone_wing_with_the_default" -v`). Test 2 fails or passes only when test 1 does; report which.

- [ ] **Step 3: Implement rule 9 in `step`.** Phase 7 runs when `settings.free_wake_m is not None` and `nu[0] > 0.0`. Write the docstrings: the module docstring item 7, `step`, `FlowSettings.free_wake_m`, and the module docstring of `free_wake.py` ("rule 9 of amendment 1: no node is free on a step with no forward motion, `nu[0] <= 0`; no source"). If a test of this file asserts that a start corner moves on a step with `nu[0] <= 0` (rule 6 of before), change it to the first step in forward motion (rule 6 keeps that case) and name the change in the report.

- [ ] **Step 4: Run the tests of the file and `pixi run test`.** Expected: pass, but for `boat free stop and go`: its strict expected failure may now pass (XPASS, an error) or its twin may fail. Do not edit them: Task 2 owns them. Report the output.

- [ ] **Step 5: The forward marches did not change.** For the stored reference runs `boat free`, `boat free all`, `minipoc free`, `kitefoil free`, `boat free turn` (`runs.reference_run`), compare the value of the new code with the file of `store-before` (read `tests/oracle.py` for the file names and `difference`; a short script in the scratch directory). Expected: no difference in a numerical field. Report the count of fields compared.

- [ ] **Step 6: Commit** (`pixi run typecheck` and `pixi run lint` clean first).

---

### Task 2: Rule 9 on the device

**Files:**
- Modify: `src/hydrosandbox/solver/device/_free_kernels.py` (`free_limit`), `src/hydrosandbox/solver/device/free.py` (`launch_free`: the launch of `free_limit`, the docstrings of `launch_free` and `FreeWake.limit`)
- Modify: `tests/solver/device/runs.py` (remove `STOP_FREE_ERRORS`, `STOP_FREE_REASON`; keep `STOP_FREE_RUN` only if a test still reads it), `tests/solver/device/test_step.py` (near lines 575 to 605)
- Test: `tests/solver/device/test_free.py`, `tests/solver/device/test_step.py`

**Interfaces:**
- Consumes: Task 1 (the reference with rule 9; the stored reference run of `boat free stop and go` is made again by the store).
- Produces: `free_limit` gets the input `nu: wp.array(dtype=wp.float32)` (the array `StepInputs.nu`, as the kernel of `_wake_kernels.py` that tests `nu[0] > 0.0`). When `nu[0] <= 0.0`, `limit[0]` is plus infinity (look up how a kernel of `solver/device/` writes an infinity; `wp.inf` is in Warp 1.19, check it in the installed package), so `node_points` gives `active` 0 for each node. Else the limit of before. `launch_free` keeps its signature.

- [ ] **Step 0: Before any edit**, save the device wrenches (`runs.device_run(name).part_wrench`) of `boat free`, `boat free all`, `minipoc free`, `kitefoil free` and `boat free turn` as `.npy` files in the scratch directory (`device-before/`).

- [ ] **Step 1: Write the failing tests**

1. In `test_free.py`, `test_no_corner_changes_when_the_step_has_no_forward_motion`, parametrized on `nu[0]` in `(0.0, -0.0, -1.0)` and on `free_wake_m` in `(0.0, math.inf)`: with the launch helpers of that file (the wake buffer of a boat state with live rows), set `inputs.nu[0]`, copy `wake.corners.numpy()` and `patch.lead.numpy()`, call `launch_free`. Assert `free.active.numpy()` is all 0, the corners have the bytes of before, and `free.lead.numpy()` has the bytes of `patch.lead`.
2. In `test_free.py`, `test_the_limit_with_forward_motion_is_the_limit_of_before`: with `nu[0] = 6.0` the value of `free.limit` is the smallest x of the trailing-edge nodes minus `free_wake_m` (the test that exists for the limit may already cover this; then give it the `nu` input and add no test).
3. In `test_step.py`: `boat free stop and go` is a plain member of the free runs: the run band holds (A2) and `check_steps_and_health` holds. Remove the strict expected failure and the twin `test_..._near_its_known_error` of that run (ruling R7 is closed by rule 9).
4. In `test_step.py` or `test_free.py`, `test_a_lone_wing_with_the_default_is_bit_equal_to_none_on_the_device` (A3): two `DeviceEngine`s of one lone-wing layout with a straight trailing edge (a craft of `cases.py` with one lifting part, or `helpers.plate`), `free_wake_m` 0.0 and None; the march of Task 1 test 3. Assert equal bytes of `part_wrench` of each step and of `state_values(...)["wake_corners"]` and `["lead"]` after the last step.

- [ ] **Step 2: Run them; tests 1 and 3 must fail.** Report the measured run-band errors of `boat free stop and go` before the change.

- [ ] **Step 3: Implement** the `nu` input of `free_limit`.

- [ ] **Step 4: Run** `pixi run pytest tests/solver/device -q`, then `pixi run test`. Expected: pass. Report the force and moment error of `boat free stop and go` (the probe gave 2.5e-6 and 1.2e-5; a value near these is expected, a value above 1e-4 is a failed band: strict expected failure with the value, and report it).

- [ ] **Step 5: The step graph is one graph.** Run the test of the file that checks the captured graph (search `capture` in `tests/solver/device/test_step.py`) and report that the step time of the boat did not change by more than the noise (200 calls of `DeviceEngine.step`, p50, with the default, before and after; a record, not a pass value).

- [ ] **Step 6: The forward marches did not change on the device.** `pixi run test-oracle` (the reference values) and the run-band tests of the five forward free runs pass; and the device wrenches of the five forward free runs have the bytes of the files of Step 0. Report it.

- [ ] **Step 7: Commit** (typecheck and lint clean).

---

### Task 3: The identity and the document (part D)

**Files:**
- Modify: `src/hydrosandbox/project/document.py` (`from_document` near line 250, `_default_texts`, the module docstring lines 19 to 21, the docstrings of `FORMAT_VERSION` and `identity`)
- Modify: `tests/sim/test_simulator.py` (lines 436 to 462: two tests)
- Test: `tests/sim/test_simulator.py`, and the test file of `document.py` in `tests/project/` (find it: `grep -rln "identity(" tests`)

**Interfaces:**
- Produces: `_ABSENT: Mapping[tuple[str, str], object]` in `document.py`, with one entry `("Lattice", "free_wake_m"): None`: "the value that a document with no such field means: the behaviour of before the field". `from_document` gives this value to a field of the table that the record does not have (in place of the dataclass default). `_default_texts` gives the canonical text of this value for a field of the table (in place of the dataclass default), so `identity` and `compare` leave the field out when it is None and write it for each other value, 0 also. `to_document` does not change (it writes each field). `hs.Lattice()` does not change (0.0).

- [ ] **Step 1: Write the failing tests** (`tests/sim/test_simulator.py`; change the two tests that exist, add the others)

1. `test_a_document_with_no_free_wake_m_reads_as_none` (was `..._reads_as_the_default`): delete the field from the document of `hs.Config(dt_s=0.005)`; `hs.from_document(doc).model.free_wake_m is None`.
2. `test_the_identity_leaves_out_free_wake_m_when_it_is_none`: for `config_none = hs.Config(dt_s=0.005, model=hs.Lattice(free_wake_m=None))`: `hs.identity(hs.to_document(config_none))` is equal to the identity of the same document with the field deleted, and it is the identity of before 19.31. Measure that value before your edit: it is `hs.identity(hs.to_document(hs.Config(dt_s=0.005)))` with the code as it is now (the earlier plan kept the identity of a default configuration; the design gives 6a33447ef23a8ee0). Pin the value that you measure and report it.
3. `test_two_configurations_that_differ_in_free_wake_m_only_have_different_identities` (exists): keep the first two asserts (default against None differ; `compare` names the field). Replace the last part: the default `hs.Config(dt_s=0.005)` and `hs.Lattice(free_wake_m=0.0)` have one identity, and it is not the identity of None; `compare` of a None document and a document with no field gives no line.
4. `test_free_wake_m_goes_through_a_document` (exists, None, 0, 0.4, `inf`): must still pass.
5. In the test file of `document.py`: a record type that is not in `_ABSENT` keeps the rule of before (a field at its dataclass default is not in the identity): the tests that exist cover it; run them.

- [ ] **Step 2: Run them; 1, 2 and 3 must fail.**

- [ ] **Step 3: Implement** `_ABSENT`, its two readers, and the docstrings. `FORMAT_VERSION`: replace the sentence on the exception of `free_wake_m` by the rule "a new field keeps the format when a document with no field means the behaviour of before the field (`_ABSENT`); `Lattice.free_wake_m`: None"; keep the sentence on `wake_core` and say that its question is open (a document with no field reads as 1.0; it waits for Denis). Module docstring lines 19 to 21: a document with no `free_wake_m` reads as None.

- [ ] **Step 4: Find each stored or pinned identity.** `grep -rn "made_by" tests scripts docs/validation | head -40` and the store. Run `pixi run test`, then `pixi run test-oracle`. Expected: pass. For the stored values that carry `made_by.config`, compare with `store-before`: each numerical field has equal bits; report which `made_by.config` values changed (expected: the results of a configuration with None go back to the identity of before 19.31; the results of a default configuration get a new one).

- [ ] **Step 5: Commit** (typecheck and lint clean).

---

### Task 4: Tests 3 and 5, the record page, the small items, the texts

**Files:**
- Modify: `tests/validation/test_free_wake_craft.py` (lines 50 to 84: `LIMIT_REASON`, `LIMIT_SPREAD`, `limit_fz`, the two tests), `tests/validation/free_wake_craft.py` if a helper changes
- Modify: `tests/validation/test_free_wake_wing.py` (near lines 61 to 90: `PER_NODE_REASON` and its test), `tests/validation/free_wake_wing.py` only if a name goes away
- Modify: `scripts/validate_stage2a.py` (`_free_wing_lines` near line 4208, `_free_boat_lines` near line 4232: text only), `docs/validation/stage2a.md` (made by `--page`), `tests/validation/test_record_page.py`
- Modify: `scripts/crosscheck_ptera.py` (near line 237), `README.md` (section "The free wake (design 19.31)"), `src/hydrosandbox/sim/config.py` (docstring of `Lattice.free_wake_m`), `src/hydrosandbox/sim/simulator.py` and `sim/validity.py` (only a sentence on a stop, if there is one)
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "Results of amendment 1" after the amendment)

**Interfaces:**
- Consumes: Tasks 1 to 3.

- [ ] **Step 1: Test 5 (part B).** `test_the_elevator_load_is_the_same_for_a_free_length_of_0_4_and_each_node_free`: `limit_fz()` at 0.4 and `math.inf` within 0.1 % of the value at `inf` (measured 72.820 and 72.794 N: 0.04 %). `test_the_default_free_length_is_near_its_recorded_limit`: the value at 0 is within 0.5 % of the value at `inf` and above it (a guard of the recorded 0.23 %, 72.959 N; the docstring says "a record and a limit of the default: rule 3 at 0 leaves the wake of the aftmost lifting part fixed", and that 0.5 % is a guard, not a band of the design). Remove the strict expected failure and its twin. In the test of the 800 steps, the comment of the 0.01 N limit says: a guard against a regression (measured +0.000003 N), no source.

- [ ] **Step 2: Test 3 (part C).** Remove the test of the form at each node (the strict expected failure of `PER_NODE_REASON`) and its twin if it has one. Keep the computation of the per-node values in `free_wake_wing.py` if record item 15 reads it (`per_node` in `scripts/validate_stage2a.py`); the record keeps the values. The interval test is test 3.

- [ ] **Step 3: Run** `pixi run pytest tests/validation/test_free_wake_craft.py tests/validation/test_free_wake_wing.py -q --oracle live` (read `pixi.toml` for the options of `test-validation`; the wing tests take about 15 minutes on the reference). Expected: pass, no expected failure in these two files. Report the values.

- [ ] **Step 4: The record page.** In `_free_wing_lines` the line of test 3b says "a record, no band (amendment 1: the interval form is test 3)" in place of "strict expected failure, ruling R5". In `_free_boat_lines` the line of the free limit says: 0.4 against `inf` within 0.1 % (the test), and the value at 0 is a record and a limit. No value of `docs/validation/stage2a.json` changes: make the page with `pixi run python scripts/validate_stage2a.py --page` (check the option name in the script) and confirm `git diff --stat docs/validation/stage2a.json` is empty. Update `tests/validation/test_record_page.py` if it pins these lines.

- [ ] **Step 5: `scripts/crosscheck_ptera.py`** gives `free_wake_m=None` to the `hs.Lattice` or `hs.Config` that it builds (as `FREE_WAKE_M` of the record script: record item 7 is a record of before the free wake). Do not run the cross-check (it needs the Ptera environment); `pixi run typecheck` and `pixi run lint` cover the edit.

- [ ] **Step 6: The texts.** `README.md`, section "The free wake": the limit "a stop" becomes rule 9 (on a step with `nu[0] <= 0` no node is free; the loads in a stop have no accuracy claim; reverse is not valid with either wake; a long time at a slow forward speed is not measured); the 0.23 % of the default as a stated limit; a document with no `free_wake_m` reads as None, and the default configuration has a new identity. `sim/config.py`: the docstring of `free_wake_m` gets rule 9 in one sentence and the document rule. Give each number from the design block or from a task report of this plan (`~/claude-scratch/2026-11-26/free-wake-amend/sdd/task-N-report.md` if the controller gives the path), not from memory.

- [ ] **Step 7: The design.** After the block "Amendment 1", add "**Results of amendment 1 (2026-11-26).**": a table of A1 to A3, test 5, test 3 and part D with the measured values of Tasks 1 to 4 and "holds" or "strict expected failure"; the count of strict expected failures of the default suite and of the validation tier before and after; what the tasks found that the amendment did not say. Do not edit the rules or the amendment text.

- [ ] **Step 8: Run** `pixi run test`, `pixi run test-validation`, `pixi run test-oracle`, typecheck, lint. Report each summary line. Commit.

---

## After the last task

The whole-branch review, then `superpowers:finishing-a-development-branch`. The merge is the decision of Denis. The step time of the MiniPOC on an idle GPU (part E) is measured by the controller after the review, as a record.
