# The command has no sequence: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the counter `sequence` from the command of the plant, and make a controller node that starts again join a plant that runs, in real time and in lockstep, with no reset.

**Architecture:** The gate of the plant keeps the epoch, names, finite and age checks; the order check goes. In lockstep the plant node sends the record that it waits on again at each timer tick, at each step. The FS2 node sends its last command again on a repeat of a step that it has answered.

**Tech Stack:** Python (HS core, `hs_plant` ROS 2 node, `hs_interfaces` messages), FS2 `fcs_apps` (PlantLink, controller node), pytest, the gate script `ros/scripts/sifly_loop_gate.py`.

**Spec:** `docs/superpowers/specs/2026-12-20-command-order-design.md` (APPROVED 2026-12-20).

## Global Constraints

- Commits: ONE line with facts and numbers; no body; no co-author or session lines.
- A refactor deletes the old surface and moves each caller in the same commit. No shim, no field kept "for now".
- Text in ASD-STE100 Simplified Technical English. No invented number: a number in a record comes from a run file under `~/claude-scratch/2026-12-20/command-order/runs/`.
- HS work: worktree `~/claude-scratch/2026-12-20/command-order/worktree`, branch `command-order`, base `main`. FS2 work: worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2`, branch `hs3-contract` (local, never pushed). Read only: `~/chGit/fcs-sandbox2`, the HS main checkout, fcs-webgui, pycontrol.
- During the work the FS2 `ros` environment builds `hs_interfaces` from the HS worktree: `HS_INTERFACES_SRC=<HS worktree>/ros/src/hs_interfaces pixi run -e ros build-ros` (remove `.cache/ros/build/hs_interfaces` and `.cache/ros/install/hs_interfaces` first). Each FS2 ROS command of this plan runs with that variable set.
- Whole test tiers one time only, in task 4. Per task: the named test files.
- Heavy jobs one at a time under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. The node runs with `RMW_IMPLEMENTATION=rmw_zenoh_cpp JAX_PLATFORMS=cpu`. Stop each process that you start.
- Stores: `HS_STORE_SIFLY=~/claude-scratch/2026-12-16/sifly/store`. The run scripts of 2026-12-19/20 are in `~/claude-scratch/2026-12-19/controller-desk/runs/` (`lockstep.sh`, `realtime.sh`, `restart_*`); copy and adapt them, do not change them in place.
- The firmware contract messages (`MpcState`, `MpcSetpoint`) and the `seq` of the states of the stand-in do not change. The FS2 simulator loop (`fcs_apps/ros/contracts.py`, `simulator.py`) does not change.

## Review Focus

1. A command of an old epoch after a reset is still refused (`OLD_EPOCH`), and a command older than `command_timeout_s` is still refused (`TOO_OLD`): the removal must not weaken these two.
2. A repeat of a waiting record while the node computes its answer: the node sends the same command two times; the plant accepts both and its state and truth do not change (bit equal guard).
3. A new node that joins a lockstep plant at a step above 0: one tick, one command, the plant goes on.
4. Real time: the plant sends no repeat while it steps (a repeat only while it waits or is at step 0 with no command).
5. A paused real time plant: the rule of the repeat must not send records of a paused plant at a step above 0 (today it does not).

---

### Task 1: HS — remove `sequence` from the command, the gate, the core, the stand-in and the scripts

**Files:**
- Modify: `ros/src/hs_interfaces/msg/ActuatorCommand.msg` (remove `uint32 sequence`; update the comment)
- Modify: `src/hydrosandbox/plant/gate.py` (`CommandMessage.sequence`, `Refusal.OLD_SEQUENCE`, parameter `last_sequence` of `checked`, docstrings)
- Modify: `src/hydrosandbox/plant/core.py` (`_last_sequence`, module docstring line 12, `offer`)
- Modify: `src/hydrosandbox/plant/standin.py` (`_sequence` of the commands, docstring line 56; the `seq` of the states stays)
- Modify: `ros/src/hs_plant/hs_plant/convert.py` (`command_msg`, `command_of`), `plant_node.py` (the refusal log line), `standin_node.py` (docstring and log text "command sequence from 0")
- Modify: `ros/scripts/sifly_loop_gate.py` (`sequence_grows_by_1`, `first_sequence`, the compare key `"command": ("sequence", "names", "values")`, the dump at about line 1608, the docstring of `_refused_lines`), `ros/scripts/loop_gate.py` if it reads the field
- Modify: `ros/README.md` (the two places that name the sequence), `desk/web/src/lib/stores/schemaFields.test.ts` if its fixture has the field
- Test: `tests/plant/test_gate.py`, `tests/plant/test_core.py`, `tests/plant/test_standin.py`, `ros/tests/test_messages.py`, `ros/tests/test_convert.py`, `ros/tests/test_loop.py`, `ros/tests/test_plant_node.py`, `ros/tests/test_sifly_loop_gate.py`

**Interfaces:**
- Produces: `CommandMessage(stamp_s, epoch, answers_step, names, values)`; `checked(message, *, epoch, now_s, timeout_s, base) -> Command | Refusal`; `Refusal` = `OLD_EPOCH`, `NAMES`, `NOT_FINITE`, `TOO_OLD`; ROS `ActuatorCommand`: `stamp, epoch, answers_step, names, values`.

- [ ] **Step 1: Write the failing tests.** In `tests/plant/test_gate.py` replace the sequence tests with:

```python
def test_the_command_message_has_no_sequence():
    assert [f.name for f in dataclasses.fields(CommandMessage)] == [
        "stamp_s", "epoch", "answers_step", "names", "values"]

def test_the_refusals_are_epoch_names_finite_age():
    assert [r.name for r in Refusal] == ["OLD_EPOCH", "NAMES", "NOT_FINITE", "TOO_OLD"]
```

In `tests/plant/test_core.py` add: a plant accepts a second command that is equal to the first (`offer` gives `None` two times) and the record of the next step is the same as with one command. In `ros/tests/test_messages.py`: `ActuatorCommand.get_fields_and_field_types()` has no key `sequence`. Keep (and adapt the constructors of) the existing tests of `OLD_EPOCH` and `TOO_OLD` (Review Focus 1).

- [ ] **Step 2: Run them; they fail.** `pixi run pytest tests/plant/test_gate.py tests/plant/test_core.py -q` → FAIL (field present). `pixi run -e ros pytest ros/tests/test_messages.py -q` → FAIL.

- [ ] **Step 3: Remove the field** in each file of the list; move each caller and each test constructor. `grep -rnE "last_sequence|OLD_SEQUENCE|\.sequence\b|sequence=" src ros tests desk/web/src` must give only the `seq`/`state_seq` text of the firmware contract and no command sequence.

- [ ] **Step 4: Run the focused tests.** `pixi run pytest tests/plant -q` and `pixi run -e ros pytest ros/tests/test_messages.py ros/tests/test_convert.py ros/tests/test_plant_node.py ros/tests/test_loop.py ros/tests/test_sifly_loop_gate.py -q` (the last needs `build-ros`) → all pass.

- [ ] **Step 5: Commit** (one line, with the count of files and tests).

### Task 2: HS — the plant node repeats a waiting record at each step in lockstep

**Files:**
- Modify: `src/hydrosandbox/plant/core.py` (make the waiting step public: `Plant.waits_for() -> int | None`, the present `_waits_for`; move its callers)
- Modify: `ros/src/hs_plant/hs_plant/plant_node.py` (`_on_tick`, `_waits_at_step_0` → `_repeats`)
- Modify: `ros/README.md` (the sentence on the repeat of step 0)
- Test: `ros/tests/test_plant_node.py`, `tests/plant/test_core.py`

**Interfaces:**
- Consumes: Task 1 (`CommandMessage` with no sequence).
- Produces: `_repeats(plant) -> bool`: True when the record has no fault and the plant is not ready and (the step is 0, or `plant.waits_for()` is not None). The repeat is `self._publish(plant.record, samples=False)` at each timer tick, as today at step 0.

- [ ] **Step 1: Write the failing tests** in `ros/tests/test_plant_node.py` (use the helpers of the present step 0 repeat test):

```python
def test_a_lockstep_plant_repeats_the_record_it_waits_on_at_a_later_step():
    # lockstep node; answer step 0; let it run to the next controller instant (step 10 for
    # dt 5 ms, period 50 ms); do not answer; spin 5 timer ticks
    # -> more than 1 PlantTruth with step == 10, all equal in each field but none with samples

def test_a_real_time_plant_sends_no_repeat_while_it_steps():
    # real time node with an accepted command; spin; each PlantTruth step is seen one time

def test_a_paused_plant_at_a_later_step_sends_no_repeat():
    # real time, pause at a step above 0; spin 5 ticks; no new PlantTruth
```

- [ ] **Step 2: Run; the first fails** (one record of step 10 only): `pixi run -e ros pytest ros/tests/test_plant_node.py -q`.

- [ ] **Step 3: Implement** `Plant.waits_for` and `_repeats`; `_on_tick` uses `_repeats`.

- [ ] **Step 4: Run** `pixi run -e ros pytest ros/tests/test_plant_node.py -q` and `pixi run pytest tests/plant/test_core.py -q` → pass.

- [ ] **Step 5: Commit.**

### Task 3: FS2 — the link has no sequence; the node sends its command again on a repeat

**Files (FS2 worktree, `packages/fcs-apps/`):**
- Modify: `src/fcs_apps/compositions/plant_link.py` (`Command.sequence`, `self._sequence`, `command`)
- Modify: `src/fcs_apps/ros/controller.py` (the message field at about line 309; `_on_truth` resend rule; `_publish`; remove `self.unheard` and the use of `get_subscription_count`; docstring at about line 216)
- Modify: `ros/README.md` (line 96 and the restart rules at about lines 124-130)
- Test: `tests/test_plant_link.py` (lines 127, 157), `tests/ros/test_controller_plant.py` (lines 224, 242, 289-290, 309-317)

**Interfaces:**
- Consumes: ROS `ActuatorCommand` of Task 1; the repeat of Task 2.
- Produces: `Command(epoch, answers_step, stamp_ns, names, values)`; node rule: when `link.truth(record)` gives no tick and `(record.epoch, record.step)` is the `(epoch, answers_step)` of the last message, publish the last message again (each time, with any count of subscriptions).

- [ ] **Step 1: Build the overlay** from the HS worktree (Global Constraints) and write the failing tests:

```python
# tests/test_plant_link.py
def test_the_command_fields():
    command = link.command(tick, {"elevator_P": 0, "elevator_S": 0, "shaft": 0})
    assert [f.name for f in dataclasses.fields(command)] == [
        "epoch", "answers_step", "stamp_ns", "names", "values"]

# tests/ros/test_controller_plant.py
def test_a_repeat_of_an_answered_step_gets_the_same_command_again_with_a_subscriber():
    # the fake plant subscribes to the command topic (so the old rule would be off);
    # send the pair of step 10, get 1 command; send the truth of step 10 again
    # -> a second command, equal in epoch, answers_step and values; no second strategy step

def test_a_new_node_takes_a_lockstep_plant_at_a_later_step():
    # a fresh node; the first pair it gets is epoch 0, step 7960
    # -> 1 command with answers_step == 7960
```

Change the asserts on `.sequence` at the lines named above to the fields that stay.

- [ ] **Step 2: Run; they fail:** `pixi run -e ros pytest packages/fcs-apps/tests/test_plant_link.py packages/fcs-apps/tests/ros/test_controller_plant.py -q`.

- [ ] **Step 3: Implement.** No count of subscriptions stays in the node.

- [ ] **Step 4: Run the two files** → pass. Then `pixi run -e ros test apps` is NOT run here (task 4).

- [ ] **Step 5: Commit** on `hs3-contract`.

### Task 4: flights, record, texts, whole tiers

**Files:**
- Modify: `docs/validation/live_desk.md` (new section 7.5 "The command with no sequence")
- Modify: `docs/superpowers/specs/2026-12-20-command-order-design.md` (block "Built": results, rulings, open points)
- Modify: dated notes in `docs/superpowers/specs/2026-12-19-controller-desk-design.md` (9.3, 9.4 items 4 and 7), `docs/superpowers/specs/2026-12-15-ros-node-design.md` (the command gate, 5.2/5.3), `ros/README.md` and the FS2 `ros/README.md` (restart rules: what a restart needs now)
- Results: `~/claude-scratch/2026-12-20/command-order/runs/`, tier logs `…/command-order/tier/` with `head.txt` of the two trees

- [ ] **Step 1: Guard flights (lockstep).** `sifly_loop_gate.py --loop direct`, `tracking`, 60 s, two runs: in band; the two runs bit equal (13001 truths, the first command of each step); the truth bit equal to `~/claude-scratch/2026-12-19/controller-desk/runs/lock_tracking_A` (13001 states). Record the count of commands that the node sent two times (Review Focus 2). Contract loop: `first-loop` (default `--loop contract`) passes its 5 items.

- [ ] **Step 2: Restart flights, no reset.** As `runs/restart_*` of 2026-12-20: (a) real time, the node flies 20 s, stop, start a new node: record the time from "ready" of node 2 to its first accepted command, the count of "command refused" lines (expected 0), and the height range of the 30 s after it; (b) lockstep, the same: record the step at which the plant waited, that the run goes on, and the height range. Two runs of each. If the craft leaves the flight after the restart, record it as it is (design section 8: no bound) and report it.

- [ ] **Step 3: Real time guard.** One 60 s `tracking` run: 0 late steps, the largest command interval, 0 repeats of a record while the plant steps.

- [ ] **Step 4: Write** record 7.5 with the numbers of steps 1 to 3, the restart rules of the two READMEs from what step 2 shows, the dated notes, and the block "Built" of the design.

- [ ] **Step 5: Whole tiers, one time, on the final trees** (write the two heads to `tier/head.txt` first): HS `pixi run lint`, `typecheck`, `-e ros typecheck-ros`, `-e ros test-ros`, `test-desk`, `test-all`; FS2 `pixi run -e ros test apps`. `lint-desk` is compared with `main` (it fails there with 500 findings). A change after the tier gets focused checks, and the record says so.

- [ ] **Step 6: Commit** (HS: record, design, texts; FS2: README). Check with `pgrep` that no process stays.
