# POC `mpc` in waves and with pushes: plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Know if the POC `mpc` holds the boat in head seas and after a push, beside `lqi`, and where each of them stops.

**Architecture:** `ros/scripts/disturbed_flight.py` flies these cases today with `lqi` only. It gets a strategy, more cases and three more columns. Then the flights are made and written down. No controller and no physics changes.

**Tech Stack:** Python, ROS 2 (pixi `ros`), HS plant with the Hopsan FMU, FS2 controller node.

**Spec:** No own design. This plan rests on `docs/validation/hull.md` 7.4 (the `lqi` flights), `docs/validation/poc_mpc.md` (the MPC, open points 1 and 2) and `docs/superpowers/specs/2026-12-24-poc-hull-contact-design.md`.

## Global Constraints

- HS branch `poc-mpc-sea` from `main` `6cba9318`; FS2 `hs3-contract` `dc42b84c`, not changed.
- Plant: `vessels/poc/plant_hydraulic.py` with the FMU of the repository. Lockstep. True states, no sensors.
- All case values are choices with no source; write "choice" beside them.
- One-line commits with facts and numbers. Simplified Technical English. No shims.
- Results in `~/claude-scratch/2026-12-24/poc-mpc-sea/`. Never `/tmp`, never in the repository.
- Each flight: `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 -p RuntimeMaxSec=600 choom -n 0 -- …`, at most 2 at a time, 1 GB of the GPU left free. Do not raise the limit or start a killed job again without Denis.
- Nothing is merged or pushed without Denis.

## What the results can and cannot say

- **HS has no ventilation.** When a wave trough comes below a foil, HS keeps the foil in the water. HS counts these fit points (`points_above_sea`). After the first one the loads are outside the model (`walree1999` 4.3), and the real boat can be worse. So each table shows the time of the first one, and a flight is a result only up to that time.
- The hull laws have their own errors (`hull.md` 7.2): lift 18 % (median size), drag 53 % low.
- The MPC does not know the waves. It sees them only through the state and its observer.
- Solve times come from this computer. They say nothing about the i.MX95.

## The cases

JONSWAP from ahead, peak period `5 sqrt(Hs)` (the long end of the range of `dnv2010` 3.5.5.3, as the 1.0 m and 5 s of today). Two seeds. Each case flies with `mpc` and with `lqi`, with hulls.

| Group | Case | Flight height | Flights |
|---|---|---|---|
| A, as `hull.md` 7.4 | `push`, `turn`, `turn_sea`, `sea1`, `sea2` | 0.6 m | 10 |
| B, growing sea, 25 kt | Hs 0.5, 1.0, 1.5, 2.0 m with 3.53, 5.0, 6.12, 7.07 s | 1.0 m | 16 |
| C, speed | 21 and 29 kt in 1.0 m, 5 s | 1.0 m | 8 |
| D, `servo_rate` 5, `mpc` only | `push`, `turn_sea`, and 1.0 and 1.5 m with seed 1 | as above | 4 |

38 flights of about 40 to 70 s each: 25 to 45 minutes, one after the other.

**A boat is lost** (choice) at the first time of: roll more than 30 deg, pitch more than 10 deg, height more than 1.0 m from the setpoint, or a flight that ends early.

**An actuator is at its limit** when its angle is within 0.05 deg (choice) of an end that the run file states (`LINKS`: flap 15, rake 4, yaw 35 deg; the flap also has the limits of its command, if they are smaller).

## Review Focus

1. A lost boat makes the gate stop early or gives values that are not finite: `report` must still print the row, with the time of the loss.
2. `mpc` commands come 0.05 s late: a flight with a missing command must be seen and not count as good.
3. The store has no hull tables: the script must stop with its present error, not fly dry.
4. The reset before each flight: only epoch 1 may be in the tables.
5. A 21 or 29 kt case is still changing speed when the measured span starts: the span must start later.

---

### Task 1: `disturbed_flight.py` flies `mpc` and reports losses and limits

**Files:**
- Modify: `ros/scripts/disturbed_flight.py`
- Modify: `ros/scripts/vessel_loop_gate.py` (`parser`, `node_command`)
- Test: `ros/tests/test_vessel_loop_gate.py`; create `ros/tests/test_disturbed_flight.py`

**Interfaces, produced:**
- Gate: `--node-parameter NAME=VALUE`, repeatable; each becomes `-p NAME:=VALUE` at the end of `node_command`.
- Script: `--strategy {lqi,mpc}`, default `lqi`; `--node-parameter`, given to the gate. One strategy for each folder, so the file names of today stay and old folders can still be read.
- `Case.seconds: float | None = None` (None: the time of the vessel); `Case.from_s: float | None = None` (the start of the measured span).
- `lost_at(rows: np.ndarray, target_m: float, end_s: float) -> tuple[float, str] | None`: time and cause (`"roll"`, `"pitch"`, `"height"`, `"ended early"`, `"not finite"`). `rows` as `series` gives them.
- `hull_<label>.jsonl`: each row gets two more values, the count of `points_above_sea` of the step and the six surface angles in degrees.
- New cases of `poc`: `h05_1` to `h20_2` (Hs times 10, seed), `kt21_1`, `kt21_2`, `kt29_1`, `kt29_2`. The speed is set at 6 s; these four have `seconds` 60 and `from_s` 30.

- [ ] **Step 1: Write the failing tests.** `lost_at` on made rows: none for a calm flight; roll 31 deg at 7.0 s gives `(7.0, "roll")`; pitch -10.5 deg gives `"pitch"`; height 1.01 m off gives `"height"`; a NaN gives `"not finite"`; last row 2 s before `end_s` gives `"ended early"`; of two causes the first in time. The gate: `--node-parameter stage_weights=a=1` gives `-p stage_weights:=a=1`, and with no option the command is as before. The cases: `h15_2` has the sea `(1.5, 6.12, 2)`, and each sea of `poc` has `3.6 <= Tp/sqrt(Hs) <= 5.0`. `report` on a made folder with a flight that ended early prints its row.
- [ ] **Step 2: Run them.** `pixi run -e ros pytest -q ros/tests/test_disturbed_flight.py ros/tests/test_vessel_loop_gate.py`. Expected: the new ones fail, because the names do not exist.
- [ ] **Step 3: Write the code.** `report` gets the columns: lost at (s, cause), first fit point above the sea (s, and the share of steps), share of steps with a surface at its limit (the worst surface by name), instants with no command, plans not accepted. A missing hull table stays an error.
- [ ] **Step 4: Run the tests again.** Expected: all pass. Then `pixi run lint` and `pixi run -e ros typecheck-ros` (one old error only).
- [ ] **Step 5: Make the store.** Copy `~/claude-scratch/2026-12-23/merge-origin/store` to the result folder and run `pixi run hs hull vessels/poc/poc.py` with `HS_STORE` on the copy. Expected: 32.948 m3 for each hull (`hull.md` 7).
- [ ] **Step 6: Check against the record.** Fly `push` and `sea1` with `lqi`. Expected: back within 50 mm after 1.81 s, hulls 235 mm deep; `sea1` 80.6 mm rms. The record is from the laptop and an older FS2 (`d9ceb307`), and the FMU changed since (rake `kv` 4), so a difference is possible. More than 5 % (choice): find the cause before Task 2, first with the FMU of before `921a5e71`.
- [ ] **Step 7: Commit** the script, the gate and the tests.

### Task 2: The flights

**Files:** none in the repository. Results: `~/claude-scratch/2026-12-24/poc-mpc-sea/{lqi,mpc,mpc_sr5}/`.

**Interfaces, consumed:** the script of Task 1. `servo_rate` 5: `--node-parameter stage_weights=<rows>` with the weight `1/(5 deg in rad)^2` = 131.31 on each servo rate row (now 32.83). Take the row names from the spec of the MPC, and read the weights back from the node log or the solver before the flights count.

- [ ] **Step 1:** Fly groups A and B, then C and D. A lost boat is a result, not a fault: go on with the next case.
- [ ] **Step 2:** Fly `h10_1` with `mpc` a second time. Expected: bit-equal. If not, state the spread beside each comparison.
- [ ] **Step 3:** Check each flight: exit code, `node_log_errors` 0, no missing instant in epoch 1, both commits in the log.
- [ ] **Step 4:** For each lost boat and for the lowest sea in which `mpc` is worse than `lqi`: find what came first (surface at its limit, plan not accepted, foil above the sea, hull contact) from the series. Report the order with times. Do not change the controller.

### Task 3: The record

**Files:**
- Create: `docs/validation/poc_mpc_sea.md`
- Modify: `docs/validation/poc_mpc.md` (open point 1, with the result of group D; a link)

- [ ] **Step 1:** Write the record. First the answer in five lines: up to which sea each controller holds the boat, at which speeds, how fast it is back after the push, and up to which sea HS can be believed. Then one table for each group, the causes of Task 2 step 4, the limits from this plan, and open points for Denis with a recommendation each.
- [ ] **Step 2:** Check each number of the text against the files with a script.
- [ ] **Step 3:** Run `test-ros` one time on the final commit, `lint` and `typecheck-ros`. `test-all` only if a file under `src/` changed (none is planned).
- [ ] **Step 4: Commit.** Then the review of the whole branch.

## Not in this plan

- A change of a controller, a weight or a gain. The flights show if one is needed.
- Seas from the side or from behind, and gusts.
- Sensors in place of true states.
- The side force in turns (open point 2 of `poc_mpc.md`): the next plan, with what these flights show.
