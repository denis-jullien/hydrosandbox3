# POC `mpc`: a slower estimate of the outside force, and the weights: plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Know if the estimate of the POC `mpc` can be slower than 1 s without a height error that stays too long, and which weight causes the two open problems (0.5 m sea, late flaps after a push).

**Architecture:** The FS2 node has live knobs (`tuning.observer.time_constant`, `tuning.weight.<term>`), and the gate can set them in flight (`--set`). So `disturbed_flight.py` gets a `--set` that goes to the gate, and two calm cases. Then the flights are made and written down. **This plan measures. It changes no controller:** a new value in FS2 is Denis's decision after it.

**Tech Stack:** Python, ROS 2 (pixi `ros`), HS plant with the Hopsan FMU, FS2 controller node.

**Spec:** No own design. This plan rests on `docs/validation/poc_mpc_sea.md` sections 3 and 5, open points 1 and 2.

## Global Constraints

- HS branch `poc-mpc-estimate` from `main`; FS2 `hs3-contract` `dc42b84c`, not changed.
- Plant `vessels/poc/plant_hydraulic.py` with the FMU of the repository. Lockstep. True states, no sensors. Hulls on.
- All values of cases, variants and bars are choices with no source; write "choice" beside them.
- One-line commits with facts and numbers. Simplified Technical English. No shims.
- Results in `~/claude-scratch/2026-12-25/poc-mpc-estimate/`. Never in the repository.
- Each flight: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 -p RuntimeMaxSec=600 choom -n 0 -- …`, at most 2 at a time, 1 GB of the GPU left free. Do not raise the limit or start a killed job again without Denis.
- Nothing is merged or pushed without Denis.

## The question about the slow estimate

`mpc` starts with an estimate of zero (pycontrol `live.py:62`). Until the estimate has the missing force, the boat flies at a wrong height: 12.8 mm low with no estimate, 8.1 mm low at 12 to 15 s with 10 s. The same can come after a change of speed or in a turn. So a slow estimate is better in waves and slower to correct. The third variant below tests a way out: fast at the start, slow after it.

| Variant | Sets |
|---|---|
| `t1` (today) | none |
| `t3` | `tuning.observer.time_constant=3@0.5` |
| `t10` | `tuning.observer.time_constant=10@0.5` |
| `t1_10` | `tuning.observer.time_constant=10@5` (today's 1 s for the first 5 s) |

10 s is the largest value that the knob takes. A set needs a running flight, so `t3` and `t10` still have 1 s for the first 0.5 s. The earlier flights had their value from the first tick.

## The rule, written before the flights

A variant is a candidate when all three are true (choices):

1. **Seas of 1.0 m** (`h10_1`, `h10_2`, `kt21_*`, `kt29_*`): the height error is at least 10 % less than `t1` as the mean of the six, and in no case more than 2 % larger.
2. **Seas of 0.5 m and `push`:** not more than 2 % larger, and `push` not higher above the setpoint than `t1`.
3. **Calm** (`start`, `speed`, `turn`): the 1 s mean of the height error is inside 10 mm from 10 s after the event to the end of the measured span, or as good as `t1` where `t1` does not do it. The events: the start, the set of the speed, the start of the turn, the end of the turn.

If more than one is a candidate, the one with the smallest mean of point 1 is proposed. If none is, the record says so and `t1` stays.

## Review Focus

1. A knob name with an error, or a value outside its range: the node refuses it, and the flight would be one of today's `mpc` with a wrong name. `fly` must stop with the reason.
2. `--set` with `--strategy lqi`: that strategy does not have these knobs. The same refusal, not a silent flight.
3. The reset before each flight: a knob must have its built value in epoch 1 before its set. A value left from epoch 0 or from another flight gives a wrong label.
4. A set of the case and a `--set` for the same name: refuse, do not take one of them silently.
5. `read_flight` on the old folders (no sets in `case_<label>.json`) must still work: `t1` comes partly from them.

---

### Task 1: `disturbed_flight.py --set`, and the cases `start` and `speed`

**Files:**
- Modify: `ros/scripts/disturbed_flight.py`
- Test: `ros/tests/test_disturbed_flight.py`

**Interfaces:**
- Consumes: the gate's `--set NAME=VALUE@T` and its answer in the raw file ("refused: <reason>", `_sets_up`, `_sets_keys` of `vessel_loop_gate.py`).
- Produces: `disturbed_flight.py fly … --set NAME=VALUE@T` (repeatable); `fly(vessel, case, label, folder, strategy, sets=())`; the key `"sets"` in `case_<label>.json`, the case's own and the given ones, as `[name, value, at_s]`; `Case` entries `start` and `speed` for `poc`.

Cases (choices): `start` = no set, 60 s measured. `speed` = `speed` 27 kt (13.89 m/s) at 20 s, 60 s measured. Both at the flight height of the plant's start.

- [ ] **Step 1: Write the failing tests**
  - `test_a_set_goes_to_the_gate_after_those_of_the_case`: `fly("poc", "push", "push", tmp_path, "mpc", sets=(("tuning.observer.time_constant", 10.0, 0.5),))` with a faked `subprocess.run`: the command holds `--set height=2.32875@6` and `--set tuning.observer.time_constant=10.0@0.5`, and `case_push.json` has the two in `"sets"`.
  - `test_a_set_of_a_name_that_the_case_sets_is_refused`: `height` with `push` raises `SystemExit` with "height".
  - `test_a_refused_set_stops_the_flight`: a raw file with a refused set makes `fly` raise `SystemExit` with the reason of the node in it.
  - `test_a_case_file_without_sets_is_read`: `read_flight` on a case file with no `"sets"` returns the flight.
- [ ] **Step 2: Run them.** `pixi run -e ros pytest -q ros/tests/test_disturbed_flight.py`. Expected: 4 failed, 17 passed.
- [ ] **Step 3: Implement** the interface above. Use the parser type of the gate (`_set_argument`) for `--set`.
- [ ] **Step 4: Run them again.** Expected: 21 passed; `pixi run lint` with no error; `typecheck-ros` with the 1 known error.
- [ ] **Step 5: Prove the knob in flight.** Fly `start` with `t10` and with `t1`. The node's log or the raw file must show the set as taken, and the height at 12 to 15 s must be 5 to 11 mm lower with `t10` (8.1 mm lower than the setpoint in the earlier flights, which had it from the first tick). Fly `t1` again after `t10`: it must agree with the first `t1` within 1 mm.
- [ ] **Step 6: Commit.**

### Task 2: the slow estimate

**Files:**
- Create: `docs/validation/poc_mpc_estimate.md` (sections 1 to 3)

Flights: 12 cases (`start`, `speed`, `turn`, `push`, `h05_1`, `h05_2`, `h10_1`, `h10_2`, `kt21_1`, `kt21_2`, `kt29_1`, `kt29_2`) with `t3`, `t10` and `t1_10`: 36. `t1` and `lqi` need only `start` and `speed`: 4. The others are those of `poc_mpc_sea.md`. **40 flights, about 25 minutes, two at a time.**

- [ ] **Step 1:** Fly them. Check each: exit 0, no node error, no missing command, the set taken.
- [ ] **Step 2:** One table for each point of the rule. For point 3 add a figure of the 1 s mean of the height error over time, one line for each variant.
- [ ] **Step 3:** Apply the rule as it is written. Say which variant is proposed, or none.
- [ ] **Step 4:** Commit.

### Task 3: which weight

**Files:**
- Modify: `docs/validation/poc_mpc_estimate.md` (section 4)

One weight at a time, at 0.25 and 4 times its value (choices; so two times and half of the "large" value of `LARGE` in `poc/control.py`): `height`, `pitch`, `pitch_rate`, and the `command` of the six servos together. Cases: `push`, `h05_1`, `h10_2`. The time constant is today's 1 s, so that only one thing changes. **24 flights, about 15 minutes.** The names of the knobs are those that the node declares (`ros2 param list`, `tuning.weight.*`); write them in the record.

- [ ] **Step 1:** Fly them, with the same checks.
- [ ] **Step 2:** For each: the height error, the overshoot and the return time of `push`, the flap command at 15.75 s, the rms of the rake and flap motion in `h05_1`, and the largest pitch.
- [ ] **Step 3:** Say what moves each problem by more than 10 %, and what does not. One seed and one flight each: write "found", not "proved". If no weight does it, the next suspects are the target and the prediction; name them, do not fly them here.
- [ ] **Step 4:** If a candidate of Task 2 and a weight are both good, fly the two together in the 12 cases of Task 2 (12 flights). If not, write why it was not done.
- [ ] **Step 5:** Run `test-ros`, `lint` and `typecheck-ros` one time on the final commit. `test-all` is not needed: no file of `src/` changes.
- [ ] **Step 6:** Commit. Then one review of the whole branch by a fresh reviewer, and one pass of corrections.

## What this plan cannot say

- True states: an estimate that is good here can be worse with the noise and the errors of the real sensors.
- Head seas, two seeds, waves up to 1.0 m, no ventilation (`poc_mpc_sea.md` section 4).
- The solve time on the i.MX95 is not measured. These knobs do not change the size of the problem.
