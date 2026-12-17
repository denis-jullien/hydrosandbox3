# The real controller as the swappable ROS node: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The tracking MPC of fcs-sandbox2 flies the hydrosandbox3 SiFly through the M7 contract (`MpcState`, `MpcSetpoint`), with a test for each item on which the two models must agree, a first closed loop in lockstep, and the realtime gates with a craft in flight.

**Architecture:** Way (b) of the design: the controller node (the "adapter") lives in fcs-sandbox2 on a branch `hs3-contract` and runs in the fcs-sandbox2 `ros` environment; it talks to the hydrosandbox3 plant and stand-in through one zenoh router. hydrosandbox3 gets three changes of the plant core (stale limit in periods, sequence from the step, the applied command as a state source), two message changes and two scripts. The two environments never import each other: facts cross as JSON files.

**Tech Stack:** Python 3.14, pixi (HS envs `default`, `ros`; FS2 env `ros`), ROS 2 Lyrical with `rmw_zenoh_cpp`, colcon, pytest, acados and the pycontrol `TrackingMpc` (read only).

**Spec:** `docs/superpowers/specs/2026-12-16-controller-node-design.md` (approved by Denis 2026-12-16). "Design 5.3 item 7" below is a section of this spec. The spec is the authority for each rule, name, signature and tolerance; this plan does not repeat them. The line numbers of the spec date from `main` fd782a02: find a place by its symbol, not by the line.

Words: **HS** = hydrosandbox3. **FS2** = fcs-sandbox2. **PYC** = fcs-poc-pycontrol. **Firmware** = fcs-poc-software. Each task has the label **[HS]**, **[FS2]** or **[cross]**. No task writes code in two repositories.

## Global Constraints

- HS rules: body axes +x forward, +y starboard, +z down; world NED. No invented physics or numbers: a number has an origin or the words "no source". Each tolerance of this plan is the one of the design, with its tag; add none.
- Commits in HS and in FS2: ONE line, facts and numbers, no co-author line, no session line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim (`STALE_S`, `StandIn.warning`, the counting rule of the trim controller).
- Text (comments, docstrings, documents): ASD-STE100 style.
- `src/hydrosandbox` stays free of ROS (`tests/test_import_boundary.py`).
- HS work: the worktree `~/claude-scratch/2026-12-17/controller/worktree`, branch `controller-node` from `main`. Never touch or commit `.trail/learnings/`, nor the local edits of `CLAUDE.md` and `.gitignore` of the main checkout.
- FS2 work: only in the worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, branch `hs3-contract` from `ros-sim` at e19fdcbf (ruling CR1). Never change the branch, the files or the environment of `/home/denis/chGit/fcs-sandbox2`. FS2 rules apply there (its `CLAUDE.md`): tests through `pixi run --locked -e ros test apps [pytest args]`, not bare pytest; one environment (`ros`).
- PYC and the firmware: read only. `git -C <repo> status --porcelain` of each must be equal before and after each task that uses them.
- **Nothing is pushed.** No merge to `main` of HS and no merge of `hs3-contract` without the word of Denis.
- Confidential: the values of the reduced model (derivatives, observer estimates, limits, the trim of the model, `controller_model.json`) stay out of the HS repository and out of each brief, report and commit message of HS. They go to the local record `~/claude-scratch/sifly-controller-model/` (design 7, open point 12). The HS record holds HS values and verdicts only.
- Scratch: `~/claude-scratch/2026-12-17/controller/`. Never `/tmp` for large files. The disk has 49 GB free: report the size of each new environment and build folder.
- GPU: read `memory.free` from `nvidia-smi`, leave 1 GB free, one heavy job at a time. A job outside a pixi test task runs under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. The controller process runs with `JAX_PLATFORMS=cpu`.
- Stores: the SiFly run file reads `HS_STORE`; the SiFly tests read `HS_STORE_SIFLY` (what is built; the design text "skips with no `HS_STORE`" is older). The SiFly store is `~/claude-scratch/2026-12-16/sifly/store`; the MiniPOC store is `~/claude-scratch/2026-12-15/ros-node/store`.
- Tests per HS task: the focused tests of the task plus the guard set `pixi run test tests/baseline/test_frozen_keys.py tests/baseline/test_typed_crafts.py tests/test_import_boundary.py`, one time on the final tree of the task. After a change of `ros/`: `pixi run -e ros build-ros`, the named files of `ros/tests`, `pixi run typecheck-ros`. The whole HS tier runs one time, after the final review (Task 11).
- **Hard stops (stop and ask Denis; do not rule):** the zenoh check fails and fallback 1 of design 5.2 does not hold; a new FS2 lock moves any package other than the one added; a write to PYC or the firmware would be needed; the trim check of Task 8 gives an axis at or above its limit; a row of the agreement test of Task 8 fails (a sign also); any push.

## Rulings of this plan (my calls; Denis checks them)

- **CR1. FS2 work in a scratch worktree, not in his checkout.** A branch made in `/home/denis/chGit/fcs-sandbox2` would move his checkout off `ros-sim` and change its environment. The worktree has its own `ros` environment (the worktree of 2026-11-26 measured 8.5 GB) and a copy of the terminal-set cache `.cache/fcs/mpc/sifly` (75 MB). The sibling folder `fcs-poc-python-workspace` that the FS2 `pixi.toml` names by a relative path is a symbolic link to the real one (read only). The gate script reads `FCS_SANDBOX2`; its default stays the path of the design.
- **CR2. The stale limit and the sequence are two tasks** (2 and 3): a reviewer can refuse one and accept the other.
- **CR3. The `loop` gate of `ros/scripts/loop_gate.py`** (built after the design) follows each change of the contract in the task that makes the change. The R-5 numbers of `docs/validation/sifly.md` stay "of commit 2ab7d3f4"; Task 4 runs R-5 one time on the 19-state run file and writes the new counts to `docs/validation/sifly_loop.md`, with one pointer line in `sifly.md`.
- **CR4. A report point, not a wait, after the trim check** (Task 8): the result goes to Denis in a short message and the work goes on, unless a hard stop applies (design 8.1, open point 6).
- **CR5. `TrackingSetpoint.msg` comes in Task 4** with the other message change, so the FS2 build of Task 5 sees the final `hs_interfaces`.
- **CR6. The whole HS tier runs after the final review** and its fix wave, one time, by the controller of the run (the SiFly ruling T8-a). FS2: the `apps` test group runs one time at the end of Task 7; the full FS2 suites and the battery report that its `CLAUDE.md` asks for before a merge are for the merge of `hs3-contract`, which is his.
- **CR7. The MiniPOC stale limit moves from 50 ms to 40 ms on purpose** (D5). It changes a run only where the stand-in goes to the fallback; the tests of `tests/plant/test_standin.py` and `ros/tests/test_loop.py` state the new limit. The digest gate of `scripts/plant_gate.py` (0 of 480) does not pass through the stand-in: it guards the plant core in Task 4, not this change.

## Review Focus

1. A reset right at step 0 gives the same `t_ns` 0 again: the adapter sends its kept answer and must not hang a lockstep plant (design 14). Test in Task 5 (`arrive` gives "again") and Task 6 (the kept setpoint is published).
2. Many copies of state 0 in the queue after the 4 min build (ruling P14): one MPC step, then the kept answer for each copy. Test in Task 6 (count of the strategy calls).
3. A lost state: the stand-in sequence has a gap, not an offset (Task 3), and the adapter gives an interval of 0.10 s with a WARN, not a refusal (Task 5).
4. A realtime controller that starts after step 0 leaves the fallback with no reset (Task 3, `ros/tests/test_loop.py`).
5. A `PlantTruth` with unequal counts of `command_names` and `command_values`, and a `StepRecord` made by a test with no command: `ValueError` in `record_of`; each maker of a record gives the field (Task 4).

---

### Task 1 [cross]: the FS2 worktree and the zenoh check

**Files:**
- Create (scratch): the FS2 worktree and its environment; `~/claude-scratch/2026-12-17/controller/zenoh/` (scripts and logs of the check)
- Modify (FS2 branch): `pixi.toml`, `pixi.lock`
- Create (HS): `docs/validation/sifly_loop.md` (first section: the zenoh check)

**Interfaces:**
- Produces: the FS2 worktree path `FS2 = ~/claude-scratch/2026-12-17/controller/fcs-sandbox2` with a working `pixi run --locked -e ros`; `product_interfaces` built there; the verdict "the two zenoh versions talk" with numbers.

- [ ] **Step 1:** Record `git status --porcelain` and `git rev-parse HEAD` of the FS2 checkout, PYC and the firmware. `git -C /home/denis/chGit/fcs-sandbox2 worktree add -b hs3-contract ~/claude-scratch/2026-12-17/controller/fcs-sandbox2 e19fdcbf`. Make the link `~/claude-scratch/2026-12-17/controller/fcs-poc-python-workspace` to `/home/denis/chGit/fcs-poc-python-workspace`. `pixi install --locked -e ros` in the worktree; report its size. Copy `.cache/fcs/mpc/sifly` from the checkout to the worktree. If the install writes a tracked or untracked file in PYC (compare the status): stop and report.
- [ ] **Step 2:** In the worktree: `build-ros` with the extra base path of the firmware `product_interfaces` (design 5.3 item 9; the HS base path comes in Task 5), by the new table `[feature.ros.activation.env]` with `FCS_INTERFACES_SRC`. Expected: `ros2 interface show product_interfaces/msg/MpcState` works in FS2.
- [ ] **Step 3:** Run the check of design 5.2 steps 1 to 4 (router from HS on a free port of 127.0.0.1 with the `ZENOH_CONFIG_OVERRIDE` text of `ros/tests/conftest.py`; `std_msgs/String` 100 messages at 10 Hz in each direction; 100 `MpcState` HS to FS2 and 100 `MpcSetpoint` FS2 to HS at 20 Hz; the type hash of each side by `ros2 topic info -v`). Write it as one script in the scratch folder that counts the received messages. Pass: 100 of 100 in each of the four cases, equal type hashes, no error line of the router.
- [ ] **Step 4:** Add `ros-lyrical-rmw-zenoh-cpp = "==0.10.5"` to the FS2 `pixi.toml`; `pixi lock`; compare `pixi.lock` before and after. Keep the change only when no other package moves (hard stop else).
- [ ] **Step 5:** If Step 3 fails: fallback 1 of design 5.2 (`==0.10.6` on the branch, only when casadi, numpy, acados-template and PYC stay equal in the lock), then Step 3 again. If that fails: hard stop.
- [ ] **Step 6:** Write the result (versions of each side, counts, hashes, the command lines) to `docs/validation/sifly_loop.md` of HS. Commit FS2 (one line) and HS (one line).

### Task 2 [HS]: the stale limit in periods

**Files:**
- Modify: `src/hydrosandbox/plant/run.py`, `src/hydrosandbox/plant/standin.py`, `src/hydrosandbox/plant/__init__.py`
- Modify: `ros/src/hs_plant/hs_plant/standin_node.py`, `ros/README.md`, `docs/interface.md` (generated; `tests/test_readme.py` checks it)
- Modify: `docs/validation/sifly.md` (the R-5 text "The stale limit is still 50 ms" and the row L10: closed here), the block "Built" of the SiFly design (L10 and PR1: `stale_periods` is built)
- Test: `tests/plant/test_run.py`, `tests/plant/test_standin.py`, `ros/tests/test_loop.py` (the two asserts on the status `hs_m7_standin: periods` are deleted with the status; the 25 ms case states its limit again: 50 ms there, two periods), `ros/tests/ros_minipoc.py`

**Interfaces:**
- Produces: `Run.stale_periods: int = 2` (after `controller_period_s`; refusal `InvalidDefinition` with the field `stale_periods` for a value that is not an `int`, a `bool`, or below 2); `StandIn.stale_s -> float` (`stale_periods * controller_period_s`). Deleted: `STALE_S`, `StandIn.warning`, the log line and the status `hs_m7_standin: periods` of the stand-in node, their README text.

- [ ] **Step 1:** Write the failing tests (design 10): `stale_periods` default 2; refusal of 1, 0, -1, 2.0, True; stale at more than 2 periods and not at exactly 2, at 50 ms and at 20 ms; the 5-answer recovery unchanged; `STALE_S` and `warning` are not attributes of `hydrosandbox.plant` and of `StandIn`. Delete the warning test.
- [ ] **Step 2:** Run them: FAIL.
- [ ] **Step 3:** Build design 6.1 item 1. The stale test stays "more than the limit, in whole ns".
- [ ] **Step 4:** Move `ros/tests/test_loop.py` and `ros/tests/ros_minipoc.py` to the new limit (the stale cases at `TEST_PERIOD_S` 0.05 s now have 100 ms); `pixi run -e ros build-ros`; run `ros/tests/test_loop.py`; `pixi run typecheck-ros`.
- [ ] **Step 5:** Focused tests, the guard set, `pixi run lint`, `pixi run typecheck`. Commit.

### Task 3 [HS]: the sequence from the step, and the launch argument

**Files:**
- Modify: `src/hydrosandbox/plant/standin.py`, `ros/src/hs_plant/hs_plant/trim_controller.py`, `ros/src/hs_plant/launch/loop.launch.py`, `ros/scripts/loop_gate.py` (only where the gate `loop` reads the sequence), `ros/README.md`
- Test: `tests/plant/test_standin.py`, `ros/tests/test_loop.py`

**Interfaces:**
- Consumes: `Run.stale_periods` (Task 2).
- Produces: `StateOut.seq = record.step // period_steps`; the trim controller answers with `state_seq = round(t_ns / period_ns)` (the period of its run file; `_seq` and `_last_t_ns` deleted); `loop.launch.py` argument `controller` with `trim` (default) or `none`, any other value stops the launch with the reason.

- [ ] **Step 1:** Write the failing tests: a dropped record gives a sequence 2 above the last (Review Focus 3); the map of sent states keeps its key; in `test_loop.py`: the trim controller with the sequence from `t_ns`; a realtime controller that starts after step 0 leaves the fallback with no reset (Review Focus 4); `controller:=none` starts two nodes; `controller:=nope` stops the launch.
- [ ] **Step 2:** Run them: FAIL.
- [ ] **Step 3:** Build design 6.1 item 2 and the launch argument (design 5.6). Update the module docstring of the trim controller and the README (the counting rule, the restart rule of a late controller, the three commands of design 5.6).
- [ ] **Step 4:** `build-ros`, `ros/tests/test_loop.py`, `ros/tests/test_plant_node.py`, `typecheck-ros`. One run of the gate `loop` of `loop_gate.py` for 10 s of sim time with the SiFly run file (`HS_STORE` = the SiFly store): it must end with exit 0; keep its JSON in scratch.
- [ ] **Step 5:** Focused tests, the guard set, lint, typecheck. Commit.

### Task 4 [HS]: the applied command as a state source; 19 states; the two messages

**Files:**
- Modify: `src/hydrosandbox/plant/core.py` (`StepRecord`, `_made`, `_remade`), `src/hydrosandbox/plant/run.py` (`_check_states`), `src/hydrosandbox/plant/standin.py` (`state_due`)
- Modify: `ros/src/hs_interfaces/msg/PlantTruth.msg`; Create: `ros/src/hs_interfaces/msg/TrackingSetpoint.msg` (text of design 5.4) and its line in the `CMakeLists.txt` of the package
- Modify: `ros/src/hs_plant/hs_plant/convert.py` (`truth_msg`, `record_of`), `ros/scripts/loop_gate.py` (the state count of the gate `loop`)
- Modify: `vessels/sifly/plant.py` (three entries after the 16 states), `README.md` (the `sifly` bullet), `docs/validation/sifly.md` (the line "16 states": a pointer to this change), the block "Built" of `docs/superpowers/specs/2026-12-16-sifly-craft-design.md` (PR1 closed), `docs/interface.md`
- Test: `tests/plant/test_run.py` (the SiFly load test now 19), `tests/plant/test_core.py`, `tests/plant/test_standin.py`, `ros/tests/test_convert.py`, `ros/tests/test_messages.py`, `ros/tests/test_loop.py`

**Interfaces:**
- Produces: `StepRecord.command: Mapping[str, float]` (read-only, by control name, the order of the craft; design 6.1 item 3 says what the value is at step 0, after a reset, in `_remade`, after `warm`); the source kind `"<control>.applied"` of `StateEntry`; `PlantTruth.command_names`, `PlantTruth.command_values`; the SiFly run file with `n_x` 19: x16 to x18 = `elevator_p_cmd.applied`, `elevator_s_cmd.applied`, `shaft_cmd.applied`, scale 1.

- [ ] **Step 1:** Write the failing tests of design 10: `test_run.py` (the source accepted for each control; `"<thing>.applied"` and `"nope.applied"` refused with the field `states`); `test_core.py` (the five cases of design 10); `test_standin.py` (an applied entry = `scale * record.command[...]`); `test_convert.py` (`truth_msg` then `record_of` keeps names, values and order; unequal counts give `ValueError`: Review Focus 5); `test_loop.py` (lockstep with a test controller that answers state n with `u = (0.01 n, -0.01 n, 30 + n)`, test values: the state of instant 0 has the trim command in its applied entries, the state of instant n+1 has the answer to state n, in float32).
- [ ] **Step 2:** Run them: FAIL.
- [ ] **Step 3:** Build design 6.1 item 3 and 6.2. Each maker of a `StepRecord` gives the field. The makers and readers on `main` 9edb2b76: `plant/core.py`, `hs_plant/convert.py`, `hs_plant/plant_node.py`, `hs_plant/standin_node.py`, `ros/scripts/loop_gate.py`, and the tests `ros/tests/test_convert.py`, `test_messages.py`, `test_loop.py`, `test_plant_node.py`, `tests/plant/test_standin.py`. The studio server and `scripts/sifly_report.py` do not read them.
- [ ] **Step 4:** The SiFly run file and each place that says 16 (list above). `HS_STORE_SIFLY=<store> pixi run pytest -q -m plant_run tests/plant/test_run.py tests/vessels`.
- [ ] **Step 5:** `build-ros`, the named ROS tests, `typecheck-ros`. Guard of the plant core: the gate `digest` of `scripts/plant_gate.py` as its docstring says, with the MiniPOC store. Expected: 0 of 480 steps differ in each sea.
- [ ] **Step 6 (CR3):** R-5 one time: the gate `loop` of `loop_gate.py`, 10 s, the 19-state run file. Write the counts and the height and pitch at 10 s to `docs/validation/sifly_loop.md`; one pointer line in `sifly.md`. No verdict.
- [ ] **Step 7:** Focused tests, the guard set, lint, typecheck. Commit.

### Task 5 [FS2]: the build paths, the strategy and `ContractAdapter`

**Files (FS2 worktree):**
- Modify: `pixi.toml` (`build-ros` with `$FCS_INTERFACES_SRC $HS_INTERFACES_SRC`; `HS_INTERFACES_SRC` in `[feature.ros.activation.env]`, design 5.3 item 9)
- Modify: `packages/fcs-apps/src/fcs_apps/compositions/strategies.py`, `packages/fcs-apps/src/fcs_apps/compositions/sifly.py`
- Create: `packages/fcs-apps/src/fcs_apps/compositions/contract.py`
- Test: `packages/fcs-apps/tests/test_contract_adapter.py`

**Interfaces:**
- Consumes: `hs_interfaces` of the HS worktree (Task 4): set `HS_INTERFACES_SRC` to `~/claude-scratch/2026-12-17/controller/worktree/ros/src/hs_interfaces` for the build of this run; the default in `pixi.toml` is the path of the design.
- Produces: the signatures of design 5.3 ("Signatures"): `CONTRACT_CONTROLS`, `APPLIED`, `N_X`, `Arrival`, `ContractAdapter(model, period_s).arrive(t_ns, n_x, x)`, `TrackingStrategy.step(x, u, setpoint, interval=None)`, the strategy key `"tracking_contract"`.

- [ ] **Step 1:** `pixi.toml`; `pixi run --locked -e ros build-ros`. Expected: `ros2 interface show hs_interfaces/msg/TrackingSetpoint` works in FS2. No file is written in the HS or firmware source folders (compare `git status`).
- [ ] **Step 2:** Write the failing test file with the cases of design 7 "The check of the adapter" (no ROS): `n_x` 16 and 20 refused; `t_ns` off the 50 ms grid refused; the first state "start"; the same `t_ns` "again" (Review Focus 1); a smaller `t_ns` "start"; a gap of 100 ms "new" with interval 0.10 s and the WARN reason (Review Focus 3); north and east 0; a float32 quaternion made unit; a value not finite refused; the applied values in the control order of `model_t`; a model with another layout stops the constructor with the reason.
- [ ] **Step 3:** Run it: FAIL. `pixi run --locked -e ros test apps packages/fcs-apps/tests/test_contract_adapter.py`.
- [ ] **Step 4:** Build design 5.3 items 3 to 7 (the rule part; no ROS import in `contract.py`).
- [ ] **Step 5:** The test passes. The present FS2 tests of the tracking strategy pass unchanged (find them by `TrackingStrategy`; run them through `test apps`).
- [ ] **Step 6:** Commit (one line). Check the status of PYC and the firmware.

### Task 6 [FS2]: the node `fcs_sifly_contract`

**Files (FS2 worktree):**
- Create: `packages/fcs-apps/src/fcs_apps/ros/contract.py`
- Modify: `packages/fcs-apps/ros/src/fcs_controller_node/setup.py`, `packages/fcs-apps/ros/src/fcs_controller_node/fcs_controller_node/node.py` (entry point `sifly_contract`)
- Modify: `packages/fcs-apps/ros/README.md` (the three commands of design 5.6)
- Test: a node test in the FS2 test layout for ROS tests (`packages/fcs-apps/tests/ros/`; the builder reads `scripts/test.py` for the group)

**Interfaces:**
- Consumes: `ContractAdapter`, `tracking_contract` (Task 5).
- Produces: `ContractControllerNode(vessel)`, `main(vessel, args=None)`; node name `fcs_sifly_contract`; the topics and QoS of the table of design 5.3 item 2; the setpoint rules of item 7 and 8 (`status` 0 for each flown command; `4294967295` with 8 zeros for "no command"); the `/diagnostics` status `fcs_sifly_contract: mpc` of item 10 (message "ready" after the build); the parameter `cache_dir`; the setpoint topic rules of design 5.4.

- [ ] **Step 1:** Write the failing node test (with `rclpy` and a fake stand-in in the test; a small fake strategy that counts its calls, so the test needs no solver build. The fake gets in by a pytest monkeypatch of the name `load` in the module `fcs_apps.ros.contract`, which gives a composition whose `strategies["tracking_contract"]` builds the fake; the node gets no extra argument for it): a "start" arrival gives one `start`, one `step` and one setpoint with `state_seq = round(t_ns / 50_000_000)`; an "again" arrival gives the kept setpoint and no strategy call, also for 20 copies in a row (Review Focus 2); a refused state gives the "no command" setpoint; a strategy that raises gives the "no command" setpoint and level ERROR; a `TrackingSetpoint` outside `SETPOINT_RANGES` keeps the last setpoint; the control order of the answer against `interfaces/vessel/sifly.yaml` of the firmware (read only).
- [ ] **Step 2:** Run it: FAIL.
- [ ] **Step 3:** Build design 5.3 items 1, 2, 7 to 11 and 5.4. The node does not import `fcs_apps.ros.controller` or `fcs_apps.ros.visual`. The diagnostics pace is the rule of ruling P20 (one message each second and on a change of level, at most 10 per second), as its own copy.
- [ ] **Step 4:** The test passes. `build-ros`. One real start with the copied cache: `RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu pixi run --locked -e ros ros2 run fcs_controller_node sifly_contract` on a router of a free port; wait for "ready" on `/diagnostics`; record the time to "ready"; stop it; check that no process is left.
- [ ] **Step 5:** Commit. Check the status of PYC and the firmware.

### Task 7 [FS2]: the two scripts for the agreement and the trim check

**Files (FS2 worktree):**
- Create: `packages/fcs-apps/ros/export_contract_model.py`, `packages/fcs-apps/ros/check_hs_trim.py`
- Test: `packages/fcs-apps/tests/test_contract_export.py`

**Interfaces:**
- Produces: `export_contract_model.py <out>` writes `controller_model.json` with the FS2 and PYC commits and each value of the table of design 7, each with its FS2 source name; the reference attitude row (roll 0.1, pitch 0.2, yaw 0.3 rad, test values); the six control derivatives of the reduced model at its level trim over `elevator_P.angle`, `elevator_S.angle`, `shaft.speed`, about the body origin in body axes, with the method and its step stated in the file. `check_hs_trim.py <hs_trim.json> <out.json>` gives, for each observer axis (X, Z, L, M, N), the residual wrench at the HS trim and its ratio to its limit, the HS trim against the trim of the reduced model, and whether the HS trim elevator is inside the trim box (design 8.1). The JSON keys are the builder's; this block of the report lists them for Task 8.
- Consumes (later, Task 8): the HS file of `sifly_trim_export.py`: the 19 values of the state of step 0, the trim command in contract order, the trim pitch, speed and height.

- [ ] **Step 1:** Write the failing test: the export has each key of the table; the layout gives 0-2, 3-6, 7-12, 13, 14, 15; the quaternion of the reference attitude has norm 1 and the three images are unit vectors at right angles; `check_hs_trim.py` on a file in the HS form that holds the level trim of the FS2 plant at 6 m/s (state and command) gives for X, Z and M the residual that the FS2 test `test_the_observer_limits_cover_the_rom_gap_at_every_level_speed` checks at that speed (the same function, so equal values), each at or below its limit.
- [ ] **Step 2:** Run it: FAIL. Build the two scripts. The residual uses the function of `fcs_vessels/sifly/identify.py` that makes `rom_residual` (read it; do not copy it).
- [ ] **Step 3:** The test passes. Run `export_contract_model.py ~/claude-scratch/sifly-controller-model/controller_model.json` with `JAX_PLATFORMS=cpu`.
- [ ] **Step 4:** The `apps` group one time (CR6): `pixi run --locked -e ros test apps`. Report the counts. Commit.

### Task 8 [HS]: the agreement test, the trim export, the trim check

**Files:**
- Create: `ros/scripts/sifly_trim_export.py`, `tests/plant/test_sifly_agreement.py`
- Modify: `pyproject.toml` (the mark text of `plant_run` names the model file), `docs/validation/sifly_loop.md`

**Interfaces:**
- Consumes: `controller_model.json` (Task 7) at `FCS_SIFLY_CONTROLLER_MODEL` (default `~/claude-scratch/sifly-controller-model/controller_model.json`); the 19-state run file (Task 4); `$FCS_INTERFACES_SRC/../vessel/sifly.yaml` (read only).
- Produces: the agreement verdict of each row of design 7; `hs_trim.json`; the result of `check_hs_trim.py`.

- [ ] **Step 1:** Write `test_sifly_agreement.py`, mark `plant_run`: one test for each row of the table of design 7, with the tolerance of the row, and the sign test with the five expected signs of the design. The test skips with no `HS_STORE_SIFLY` or no model file, and the skip text says that a skip is not a pass. Facts measured on `main` 9edb2b76 for the builder: `run.simulator.linearize(run.trim)` takes 5 s; its columns end with `elevator_p_cmd`, `elevator_s_cmd`, `shaft_cmd`; the five HS signs are the expected ones; the unit vector `hinge_a` to `hinge_b` of both panels is (0, 1, 0).
- [ ] **Step 2:** Run it with the store and the file. A row that fails is a finding, not a tolerance to widen, and a hard stop: Task 9 does not start. Change no craft value to make a row pass (a change of `vessels/sifly/sifly.py` moves the frozen keys of `file_sifly`; it needs the word of Denis). Report each failed row with the two values' source names and the HS value.
- [ ] **Step 3:** `sifly_trim_export.py` (design 6.3); run it; run `check_hs_trim.py` in FS2 on its file.
- [ ] **Step 4:** Write to `docs/validation/sifly_loop.md`: each row with the HS value and the verdict; the HS derivatives; for the trim check the verdict of each axis ("below its limit" or "at or above") with no value of the reduced model. Write the full numbers to the local record `~/claude-scratch/sifly-controller-model/record.md`.
- [ ] **Step 5:** Focused tests, the guard set, lint, typecheck. Commit.
- [ ] **Step 6 (CR4):** Report point: the controller of the run sends Denis the agreement and trim-check result. An axis at or above its limit is a hard stop (open point 6).

### Task 9 [HS]: the gate script and the first closed loop

**Files:**
- Create: `ros/scripts/sifly_loop_gate.py`
- Modify: `docs/validation/sifly_loop.md`, `ros/README.md`

**Interfaces:**
- Consumes: the node of Task 6 through `FCS_SANDBOX2` (set to the FS2 worktree for this run); `loop.launch.py controller:=none` (Task 3); the helpers of `ros/scripts/loop_gate.py` (`router`, `launched`, `Probe`): import them, do not copy them.
- Produces: `sifly_loop_gate.py first-loop | realtime | start` with a JSON result for each gate (design 6.3: the adapter as a subprocess with an environment without the HS pixi activation variables, the list of removed variables in the log; "ready" before the launch; then `PlantTruth` with `step > 0`, the reset, the measured epoch).

- [ ] **Step 1:** Build the script with the gate `first-loop` (design 8.3: lockstep, calm, 5 ms run file, setpoints = the trim, 5 s settle, 60 s). It computes each of the five success items and the recorded values. No band of its own: the numbers are those of design 8.3 with their tags.
- [ ] **Step 2:** A short run first (10 s of sim time) to prove the wiring: the stand-in leaves the fallback at the 5th answer; each setpoint has `status` 0. Then the 60 s run. Then the same run again: truth and setpoints bit equal, or the record says by how much (no pass rule).
- [ ] **Step 3:** Write the record: each success item with its number and verdict; the counts of the MPC sources; the largest `solve_time_us`; the wall time per sim second; GPU memory of the two HS processes. Observer estimates to the local record only. If the loop does not hold: the record follows the order of design 8.4, items 1 to 3, with numbers and no guess; no remedy is built.
- [ ] **Step 4:** `typecheck-ros`, lint. After the runs: no process left, GPU memory free. Commit.

### Task 10 [HS]: the realtime gates with a craft in flight

**Files:**
- Modify: `ros/scripts/sifly_loop_gate.py` (gates `realtime`, `start`), `docs/validation/sifly_loop.md`, `docs/superpowers/specs/2026-12-15-ros-node-design.md` (the pointer notes of design 6.3, last item)

- [ ] **Step 1:** Gate a (real time, calm, 3 x 60 s, period 50 ms), gate b steady (`gate450`, no fade, 3 x 60 s), gate b fade (to seed 2 at 20 s, 3 x 60 s), gate e (start with the kept terminal set, and one time with an empty `cache_dir` in scratch). One job at a time. Only if Task 9 gave a craft that holds its flight; else write "not run: the craft does not hold" and stop this task.
- [ ] **Step 2:** The record: the table of design 9 with the numbers; the CPU of each process; where the craft touches the water or faults, the record says so and marks the time numbers after that point as not in flight. No pass rule except the ones of the ROS design.
- [ ] **Step 3:** The pointer notes in the ROS design (its section 9 decision 4 and the stale limit; 11.5 and 11.7 item 20 for the late controller). Commit.

### Task 11 [HS]: the close-out

- [ ] **Step 1:** A block "Built" at the end of the design: what is built, the corrections of the design text, the rulings of the run, the stated limits, the open points for Denis (design 15 items 3, 6 to 9, 11 to 16 with what the run found for each).
- [ ] **Step 2 (CR6, the controller of the run, after the final review):** `pixi run lint`, `typecheck`, `typecheck-ros`, `test-all`, the `plant_run` tests with both stores and the model file, `test-ros`, `test-studio`, `test-reference`. Write the counts into the record and the block "Built". Commit.
- [ ] **Step 3 (after a merge of the HS branch, before the HS worktree is deleted):** the FS2 overlay was built with `--symlink-install` from `hs_interfaces` of the HS worktree. Build it again in the FS2 worktree with the default `HS_INTERFACES_SRC` (the HS main checkout), start the node one time and wait for "ready".
- [ ] **Step 4:** Report the sizes of the FS2 worktree, its environment and build folder. They stay until Denis rules on `hs3-contract` (the node runs from there).
