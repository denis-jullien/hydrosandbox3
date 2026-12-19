# Controller Desk (live desk slice 4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The fcs-sandbox2 full controller node flies the HS plant at its named topics, and the desk page shows and drives it.

**Architecture:** In fcs-sandbox2 one rule class with no ROS (`PlantLink`) turns the truth and the actuator state of the HS plant into controller ticks and makes the HS command; the node `fcs_<vessel>_controller` uses it in place of `PlantSample`. In HS the loop launch can start the plant alone, the ROS build takes `fcs_interfaces`, and the desk viewer reads document version 9.

**Tech Stack:** Python 3 (rclpy, numpy, pycontrol), ROS 2 lyrical with rmw_zenoh, colcon, pixi; Svelte and TypeScript with vitest in `desk/web`.

**Spec:** `docs/superpowers/specs/2026-12-19-controller-desk-design.md` (APPROVED 2026-12-19). Facts with file and line: `~/claude-scratch/2026-12-19/desk-controller/io-mapping.md`.

## Global Constraints

- Two repositories. **FS2**: only the worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, branch `hs3-contract` (head 5ffccafe at the start). Never the checkout `~/chGit/fcs-sandbox2`. Nothing is pushed. **HS**: a new worktree `~/claude-scratch/2026-12-19/controller-desk/worktree`, branch `controller-desk` from `main`. Nothing is merged without the word of Denis. fcs-webgui and pycontrol are read only.
- Commits: one line, facts and numbers, no body, no co-author line, no session line.
- Refactors delete the old surface and move the callers in the same commit. No shims, no aliases.
- Comments, docstrings and documents in ASD-STE100 Simplified Technical English.
- No invented number: each number has an origin (a file, a record, a datasheet) or the words "no source".
- Body axes forward, starboard, down; world NED. The messages of the plant already have these axes.
- The contract path is not changed: `ContractAdapter`, `ros/contract.py` (but the one strategy name of task 2), the stand-in, `MpcState`, `MpcSetpoint`, `TrackingSetpoint`.
- The page writes parameters only; it publishes no topic.
- Tests: focused tests for each task. The whole tiers run one time, in task 7. Heavy jobs under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time. GPU: leave 1 GB free.
- Large files (stores, run folders, logs) under `~/claude-scratch/2026-12-19/controller-desk/`. `/tmp` is RAM.
- Each process that a task starts (router, plant, node, bridge, page server) ends before the task ends.
- FS2 test command: `pixi run -e ros test apps <pytest arguments>` from the FS2 worktree. HS: `pixi run -e ros test-ros`, `pixi run test-desk`, `pixi run lint`, `pixi run typecheck`.

## Review Focus

1. A second plant process (epoch 0 again after epoch 1): the node must fly it, not ignore it. Test in task 1.
2. The truth and the actuator state of one step come in the two orders, and the plant repeats step 0: one tick for each (epoch, step). Test in task 1.
3. A strategy that raises at the first tick of an epoch: the plant still gets a command (the trim command) and starts. Tests in tasks 1 and 3.
4. A run file whose controller period is not the period of the composition, or a control of the plant with no entry in the name table: the node refuses the start with the reason and the name. Test in task 1.
5. A version 4 document after the update: the page refuses it by name with "this viewer reads version 9 documents, got version 4". Test in task 5.

---

### Task 1 (FS2): the rules of the plant link, with no ROS

**Files:**
- Create: `packages/fcs-apps/src/fcs_apps/compositions/plant_link.py`
- Test: `packages/fcs-apps/tests/test_plant_link.py`

**Interfaces:**
- Consumes: `contract.LAYOUT`, `strategies.rom_to_plant` (the state layout of `model_t` and the plant name of each model control, as `ContractAdapter.__init__` uses them).
- Produces (all in `plant_link.py`, frozen dataclasses but `PlantLink`):

```python
class HsPlant:            # what a composition says of the HS plant of its vessel
    model: Any                       # the model whose x and u the strategies take (SiFly: model_t)
    controls: Mapping[str, str]      # FS2 plant control name -> HS control name
    feedback: Mapping[str, str]      # FS2 plant control name -> HS actuator state name
    strategies: tuple[str, ...]      # the strategy names that take the applied command
    trim: Mapping[str, float]        # the trim command by FS2 plant control name

class Facts:   dt_s: float; controller_period_s: float; control_names: tuple[str, ...]
class Truth:   epoch: int; step: int; stamp_ns: int; position_ned_m: tuple; quaternion_wxyz: tuple
               velocity_body_ms: tuple; rate_body_rads: tuple; command: Mapping[str, float]
class Actuators: epoch: int; stamp_ns: int; values: Mapping[str, float]
class Tick:    epoch: int; step: int; stamp_ns: int; x: np.ndarray; u: np.ndarray
               interval_s: float | None; first: bool
class Command: epoch: int; sequence: int; answers_step: int; stamp_ns: int
               names: tuple[str, ...]; values: tuple[float, ...]

class PlantLink:
    def __init__(self, plant: HsPlant, facts: Facts, period_s: float) -> None: ...
    def truth(self, record: Truth) -> Tick | None: ...
    def actuators(self, record: Actuators) -> Tick | None: ...
    def command(self, tick: Tick, values: Mapping[str, float]) -> Command: ...
```

Rules (spec 4.1 item 1):
- `__init__` raises `ValueError` with the reason when: `facts.controller_period_s` is not `period_s` (tolerance 1e-9 s, no source); the period is not a whole count of `dt_s`; a name of `facts.control_names` is not a value of `plant.controls` (the message names it); the model does not have the layout `contract.LAYOUT`.
- `truth` and `actuators` keep the newest record of each kind. A tick comes from the call that completes a pair with the same epoch and `stamp_ns`, when `step % (period / dt) == 0` and (epoch, step) gave no tick before. Else `None`.
- `Tick.x`: float64 in the layout `contract.LAYOUT`: north and east 0, the quaternion made unit, the actuator states from `Actuators.values` by `plant.feedback`. `Tick.u`: `Truth.command` by `plant.controls`, in the control order of the model.
- `first` is True for the first tick of an epoch; then `interval_s` is None. Else `interval_s` is the stamp difference to the last tick.
- A new epoch starts a new count. When (epoch, stamp_ns) of a truth is smaller than the last one (a new plant process), the link forgets all epochs and starts again.
- A record with a value that is not finite gives no tick.
- `command`: `epoch`, `stamp_ns` and `answers_step = tick.step` from the tick; `sequence` from 0, +1 for each call in the epoch; `names` = `facts.control_names`; `values` in that order from `values` (keys are FS2 plant control names).

- [ ] **Step 1: Write the failing tests** in `test_plant_link.py`, with a small fake model or the SiFly `model_t` as `test_contract_adapter.py` gets it, `dt_s=0.005`, `period_s=0.05` (origin: `vessels/sifly/sifly.py:244`, `plant.py:133` of HS). One test for each line:

```
test_a_tick_at_each_controller_instant            # steps 0..30 -> ticks at 0, 10, 20, 30 only
test_the_two_orders_of_a_pair_give_one_tick       # truth then actuators; actuators then truth
test_a_repeat_of_step_0_gives_no_second_tick
test_the_state_has_the_contract_layout            # x == ContractAdapter state for the same values; north, east 0; |q| == 1
test_u_is_the_applied_command_in_model_order
test_first_and_interval                           # first True, None; then 0.05
test_a_reset_starts_the_epoch_again               # epoch 1: first True, sequence from 0
test_a_new_plant_process_is_flown                 # epoch 1 then epoch 0 with a smaller stamp -> a first tick
test_a_value_that_is_not_finite_gives_no_tick
test_the_command_fields                           # epoch, sequence 0,1,2, answers_step == step, names == control_names, values mapped
test_a_wrong_period_refuses_the_start             # ValueError, text has both periods
test_a_control_with_no_entry_refuses_the_start    # ValueError, text has the name
```

- [ ] **Step 2: Run** `pixi run -e ros test apps packages/fcs-apps/tests/test_plant_link.py`. Expected: FAIL, no module `plant_link`.
- [ ] **Step 3: Write `plant_link.py`** to the rules above.
- [ ] **Step 4: Run the same command.** Expected: 12 passed.
- [ ] **Step 5: Commit** (one line: the file, the count of tests).

### Task 2 (FS2): the SiFly strategies take the applied command

**Files:**
- Modify: `packages/fcs-apps/src/fcs_apps/compositions/base.py` (`ControllerComposition`), `compositions/sifly.py` (the `strategies` table at about lines 290-335), `ros/contract.py` (the strategy name), each test and text that names `tracking_contract`
- Test: `packages/fcs-apps/tests/compositions/` (a new file `test_sifly_hs.py`)

**Interfaces:**
- Consumes: `plant_link.HsPlant`.
- Produces: `ControllerComposition.hs: HsPlant | None = None`. For the SiFly: `hs.model` is `model_t`; `hs.controls == {"elevator_P": "elevator_p_cmd", "elevator_S": "elevator_s_cmd", "shaft": "shaft_cmd"}`; `hs.feedback == {"elevator_P": "elevator_p.angle", "elevator_S": "elevator_s.angle", "shaft": "shaft.speed"}`; `hs.strategies == ("tracking", "lqi")`; `hs.trim` = the trim command of the throttle model by plant name. Strategy `tracking` = `Plan(tracking, tracking_mpc)`; `lqi` = `Plan(fixed(lambda: Subject(level_t)), lambda subject, directory: lqi())`. The name `tracking_contract` does not exist.

- [ ] **Step 1: Write the failing tests:** `test_the_sifly_names_of_the_hs_plant` (the three tables above, exact); `test_tracking_and_lqi_take_the_applied_command` (the built `lqi` strategy is an `LqiStrategy`, not an `OnRom`; `start(x, u)` and `step(x, u, setpoint)` with a 16-value x and a 3-value u at the trim return finite values for `elevator_P`, `elevator_S`, `shaft`); `test_no_strategy_tracking_contract`; `test_minipoc_and_poc_have_no_hs_plant` (`hs is None`).
- [ ] **Step 2: Run them.** Expected: FAIL (`hs` unknown).
- [ ] **Step 3: Make the change.** The other SiFly strategies (`mpc`, `mpc_throttle`, `tracking_lqi`, `takeoff`) stay as they are. `ros/contract.py` reads `tracking`. If the LQI needs more to take the applied `u`, that work is in this task (spec 4.1 item 4).
- [ ] **Step 4: Run** the new file, `tests/test_contract_adapter.py`, `tests/ros/test_contract_node.py`, `tests/test_sifly_lqi_block.py`, `tests/compositions/test_inspection.py`. Expected: all pass. `grep -rn tracking_contract packages` gives nothing.
- [ ] **Step 5: Commit.**

### Task 3 (FS2): the node speaks the HS plant topics

**Files:**
- Modify: `packages/fcs-apps/src/fcs_apps/ros/controller.py`, `packages/fcs-apps/ros/src/fcs_controller_node/package.xml` and README text of the node
- Delete when the last user is gone: `ros/measurement.py` and `tests/ros/test_measurement.py` (check with grep; the simulator node keeps what it uses)
- Test: `packages/fcs-apps/tests/ros/test_controller_plant.py`; keep `test_controller_parameters.py` and `test_controller_write_back.py` green

**Interfaces:**
- Consumes: `PlantLink`, `Facts`, `Truth`, `Actuators`, `Tick`, `Command`, `ControllerComposition.hs`.
- Produces: node `fcs_<vessel>_controller` with subscriptions `/fcs/plant/run` (`hs_interfaces/PlantRun`, reliable, depth 1, transient local), `/fcs/plant/truth` and `/fcs/actuators/state` (reliable, depth 10); publishers `/fcs/actuators/command` (`hs_interfaces/ActuatorCommand`, reliable, depth 1), `/fcs/controller/step`, `/fcs/controller/document` (absolute names; unchanged types and QoS). No `fcs/sample`, no `fcs/actuator_commands`, no `use_sim_time` override. Parameters unchanged (`strategy`, `cache_dir`, `stage_weights`, the setpoints with ranges, `tuning.*`).

Rules:
- The start refuses, with the reason, a vessel with `hs is None` and a strategy that is not in `hs.strategies` (the message lists them). The `PlantLink` is made at the first `/fcs/plant/run`; its `ValueError` is logged as an error and the node sends no command.
- For each `Tick`: `strategy.start(x, u)` when `tick.first` or when the last start raised; then `strategy.step(x, u, setpoint)`, with `interval=tick.interval_s` only when `"interval" in inspect.signature(strategy.step).parameters`.
- **A tick always gets one command** (spec 4.1 item 2): when the strategy raises or gives a value that is not finite, the node sends the last command of the epoch again, or `hs.trim` when the epoch has none, through `link.command(tick, values)`. The `ControllerStep` of that tick has `no_command` with the reason.
- Stamps of the command and of the `ControllerStep`: the stamp of the truth. `ControllerStep.epoch` and `.step` from the tick.
- Keep the import of the node free of `fcs_sim`.

- [ ] **Step 1: Write the failing tests** with a fake strategy and rclpy in process, in the style of `test_controller_write_back.py`: `test_one_command_for_each_controller_instant` (truth and actuator records of steps 0 to 20 -> 3 commands, `answers_step` 0, 10, 20, sequence 0, 1, 2, names of the plant); `test_a_strategy_that_raises_still_answers` (raise at step 10 -> the command of step 0 again with `answers_step` 10; the step message has the reason); `test_a_raise_at_the_first_tick_sends_the_trim_command`; `test_interval_goes_only_to_a_strategy_that_takes_it`; `test_a_strategy_with_no_applied_form_refuses_the_start` (`takeoff`); `test_a_vessel_with_no_hs_plant_refuses_the_start` (`minipoc`).
- [ ] **Step 2: Run** `pixi run -e ros test apps packages/fcs-apps/tests/ros/test_controller_plant.py`. Expected: FAIL.
- [ ] **Step 3: Change the node.**
- [ ] **Step 4: Run** the new file and `tests/ros/test_controller_parameters.py tests/ros/test_controller_write_back.py tests/ros/test_step.py`. Expected: all pass. `grep -rn "fcs/sample\|actuator_commands" packages/fcs-apps/src/fcs_apps/ros/controller.py` gives nothing.
- [ ] **Step 5: Commit.**

### Task 4 (HS): the plant alone, and `fcs_interfaces` in the build

**Files:**
- Modify: `ros/src/hs_plant/launch/loop.launch.py`, `pixi.toml` (`[feature.ros.activation.env]`, task `build-ros`), `ros/README.md`
- Test: `ros/tests/test_loop.py` (the launch values), `ros/tests/test_messages.py`

**Interfaces:**
- Produces: `CONTROLLERS = ("trim", "none", "direct")`. `direct` starts the node `hs_plant` only (no stand-in, no trim controller). The error text of a wrong value names the three values. Environment variable `FCS_APPS_INTERFACES_SRC`, default `${FCS_SANDBOX2:-/home/denis/claude-scratch/2026-12-17/controller/fcs-sandbox2}/packages/fcs-apps/ros/src/fcs_interfaces`; the shell value wins, as for `FCS_INTERFACES_SRC`. `build-ros` adds it to `--base-paths`.

- [ ] **Step 1: Write the failing tests:** `test_direct_starts_the_plant_only` (the node names of `_nodes` for `controller:=direct` are `["hs_plant"]`; for `trim` and `none` as today); `test_controller_step_is_in_the_environment` (`from fcs_interfaces.msg import ControllerStep`; the fields `reason`, `timing_names`, `timings` exist).
- [ ] **Step 2: Run** `pixi run -e ros pytest -q ros/tests/test_loop.py ros/tests/test_messages.py -k "direct or controller_step"`. Expected: FAIL.
- [ ] **Step 3: Make the change;** run `pixi run -e ros build-ros`. README: the two commands of the direct loop (the launch with `controller:=direct`; `ros2 run fcs_controller_node sifly --ros-args -p strategy:=tracking` from the FS2 environment), and the stated limit "no fallback: when the controller stops, the plant flies its last command".
- [ ] **Step 4: Run the same tests.** Expected: pass.
- [ ] **Step 5: Commit.**

### Task 5 (HS): the viewer reads document version 9

**Files:**
- Modify: `desk/web/src/lib/inspect/types.ts` (`VERSION = 9`, the new fields), `parse.ts`, `parse.test.ts`, each test that pins "version 4"
- Replace: `desk/web/src/lib/inspect/fixtures/*.json` (all at version 9)

**Interfaces:**
- Produces: `parse` accepts a version 9 document. New optional or required fields, as pycontrol `inspection.py` (version 9, `~/chGit/fcs-poc-python-workspace/fcs-poc-pycontrol`) writes them: `digests` (`equations`, `parts` by name, `terminal`), `controller.checks[]`, `controller.requires[]`, `controller.solver`, `controller.recovery`, `controller.cost_scaling`, `points[].trim.values[].role`, `points[].breakdown.closure[]`; a field `value` may be `null`; a nested field may have a `unit`. The parser stays strict: a key that it does not know is refused by name. The panes show what they showed at version 4 (spec 4.3 item 1).

Fixtures: `sifly-tracking.json` and `sifly-mpc.json` from FS2, `pixi run -e ros python -m fcs_apps.compositions.inspection sifly <strategy> --out <file>` (after task 2: `tracking`, `mpc`). The three `document-*.json`: from the test documents of pycontrol at version 9 (find how fcs-webgui made them in its history, `git log -- src/lib/inspect/fixtures`); if pycontrol has no command for them, make them by its `inspection` functions in a scratch script and say so in the commit.

- [ ] **Step 1: Change the tests first:** `expect(found.version).toBe(9)`; the refusal test becomes `parse({ ...craft(), version: 4 })` throws `'this viewer reads version 9 documents, got version 4'`; add `it("refuses a key it does not know", ...)` on `digests.zzz`; add one test for each new field group that reads it from the SiFly tracking fixture (for example `found.digests.equations` matches `/^[0-9a-f]+$/`, `found.controller.checks.length > 0`, each `trim.values[].role` is one of the roles that pycontrol writes).
- [ ] **Step 2: Run** `npm --prefix desk/web test -- --run src/lib/inspect`. Expected: FAIL.
- [ ] **Step 3: Replace the fixtures, then change `types.ts` and `parse.ts`.** A pane test that fails because a name inside the values changed (for example `speed` to `surge`) is fixed in the pane code or its test, never by a change of a fixture.
- [ ] **Step 4: Run** `npm --prefix desk/web test -- --run src/lib/inspect` and `pixi run lint-desk`. Expected: pass, clean.
- [ ] **Step 5: Commit.**

### Task 6 (HS): the page text and the design notes

**Files:**
- Modify: `desk/web/src/lib/vessel/controllerParams.ts` (the comment at line 112 goes), `docs/superpowers/specs/2026-12-18-live-desk-design.md` (7.3, 7.7 and the parity table)
- Test: `desk/web/src/lib/vessel/` (the test file of the manual input)

**Interfaces:**
- Consumes: the parameters of `fcs_<vessel>_controller` (the setpoints with `floating_point_range`).

- [ ] **Step 1: Write the failing test** `manual input is off with no controller node, and the page says why` (no parameter matches `fcs_*_controller` -> the armed state cannot be set and the reason text is not empty). If the copied code already does this, the test passes at once: then keep it as a pin and say so in the commit.
- [ ] **Step 2: Run** `npm --prefix desk/web test -- --run src/lib/vessel`.
- [ ] **Step 3: Make the change.** Design text: a dated note (2026-12-19) at 7.3 and 7.7 that points to the controller desk design; the parity rows "Setpoints" and "Manual input" become SAME; `/fcs/controller/setpoint` is for the contract node only.
- [ ] **Step 4: Run the same tests.** Expected: pass.
- [ ] **Step 5: Commit.**

### Task 7 (HS + FS2): the direct loop flies; gates, record, whole tiers

**Files:**
- Modify: `ros/scripts/sifly_loop_gate.py` (argument `--loop contract|direct`, default `contract`), `ros/tests/test_sifly_loop_gate.py`
- Modify: `docs/validation/live_desk.md` (new section 7), `docs/superpowers/specs/2026-12-19-controller-desk-design.md` (a block "Built": results, rulings, open points)

**Interfaces:**
- Consumes: tasks 1 to 6. With `--loop direct` the gate starts `loop.launch.py controller:=direct` and the FS2 node `ros2 run fcs_controller_node sifly` (parameter `strategy`), and reads the same topics for the same measures. The measures that belong to the stand-in (`hs_m7_standin: mode`, `MpcState` coverage) are not taken in the direct loop.

- [ ] **Step 1: Write the failing test** in `test_sifly_loop_gate.py`: the argument parser takes `--loop direct` and `--strategy lqi`; the launch command of the direct loop has `controller:=direct`.
- [ ] **Step 2: Run it.** Expected: FAIL. **Step 3: Change the script.** **Step 4: Run it.** Expected: pass.
- [ ] **Step 5: Run the gates** (calm water, the SiFly run file, store `HS_STORE_SIFLY=~/claude-scratch/2026-12-16/sifly/store`; results under `~/claude-scratch/2026-12-19/controller-desk/runs/`):
  - lockstep, 60 s, `tracking`, two runs: in flight (height within ±0.05 m and pitch within ±1 deg of the trim, the bands of `docs/validation/sifly_loop.md`); the truth of the two runs bit-equal.
  - lockstep, `lqi`, 60 s: record the result. No flight is a finding for Denis, not a failure of the task.
  - real time, 60 s, `tracking`, three runs: in flight; late steps and the largest interval between two commands, counted from the first accepted command.
  - lockstep with a strategy that raises at one tick (a parameter of the test node or a test strategy in the FS2 test tree): the plant goes on to the end.
- [ ] **Step 6: The live look** with the browser tools (`hs desk` on the SiFly craft with the direct loop and the FS2 node): the Controller pane draws the live document with tick values; a height setpoint change is seen in the flight; one `tuning.*` knob is set; the manual input is armed and shows its limits. Screenshots under the scratch folder. Never `--enable-features=Vulkan`.
- [ ] **Step 7: Write the record** `docs/validation/live_desk.md` section 7 (commands, numbers, limits) and the block "Built" of the design.
- [ ] **Step 8: The whole tiers, one time:** HS `pixi run lint`, `pixi run typecheck`, `pixi run -e ros typecheck-ros`, `pixi run -e ros test-ros`, `pixi run test-desk`, `pixi run lint-desk`, `pixi run test-all`; FS2 `pixi run -e ros test apps`. Expected: no failure; each failure goes in the report by name.
- [ ] **Step 9: Commit** (HS and FS2, one line each with the main numbers).
