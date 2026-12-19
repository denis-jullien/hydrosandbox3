# Live desk follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix five small faults of the live desk (open points 4, 7, 8, 10, 17 of the live desk design 14.5).

**Architecture:** Each task changes one place: the plant node (`ros/src/hs_plant`), the loop launch or the trim controller, the INS card of `desk/web`, `pixi.toml`, and `hs desk` (`studio/server/hydrosandbox_studio/desk.py`, `src/hydrosandbox/cli/desk.py`).

**Tech Stack:** ROS 2 Lyrical (rclpy, launch_ros), pixi, Svelte 5 + vitest, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-desk-followups-design.md`

## Global Constraints

- Body FSD (+x forward, +y starboard, +z down) in the core; ROS axes (map ENU, base_link FLU) only at the ROS edge (`convert.py`).
- Each number has an origin or says "no source".
- Refactors delete the old surface; no shims.
- Commits: one line with facts and numbers; no body; no co-author or session lines.
- Text in ASD-STE100.
- Every process that a test or a run starts ends (process groups).
- No whole test tier per task; focused tests per task; the whole tier one time at the end (controller).
- The studio server loads no rclpy (`studio/server/tests/test_worker.py` guard).
- Heavy jobs under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time; GPU: leave 1 GB free.
- Never commit `.trail/learnings/`.

## Review Focus

1. A pause, then a reset while paused: the repeated pose is the pose after the reset, not the old one (Task 1).
2. The repeat stops when the pause ends and does not double the /tf rate in lockstep (Task 1).
3. SIGINT (Ctrl-C) to the loop launch ends every process too, not only SIGTERM (Task 2).
4. An INS sample with an unknown status value shows the number and a neutral colour, not a crash (Task 3).
5. `--bridge-address 0.0.0.0` with the port used on 127.0.0.1 only: the port check sees it (Task 5).

---

### Task 1: The plant repeats its pose while paused

**Files:**
- Modify: `ros/src/hs_plant/hs_plant/plant_node.py` (module docstring, the pause path)
- Test: `ros/tests/test_plant_node.py`

**Interfaces:**
- Produces: while `_paused`, the node publishes on `/tf` the newest `map` to `base_link` transform (the one of the newest record, same stamp) about each `POSE_REPEAT_S = 1.0` s of wall time (no source; the value of R-T8 of `hs_scene`). After a reset while paused, it is the pose of the new record.

- [ ] **Step 1: Failing tests** `test_paused_plant_repeats_its_pose` (a subscriber that starts after the pause gets one `map`→`base_link` in 2.5 s, stamp equal to the last step), `test_paused_reset_repeats_the_new_pose` (Review Focus 1), `test_repeat_stops_when_the_pause_ends` (Review Focus 2: in lockstep after unpause, the /tf rate equals the step rate).
- [ ] **Step 2: Run** `pixi run -e ros pytest -q ros/tests/test_plant_node.py -k "paused or repeat"`: FAIL.
- [ ] **Step 3: Implement** with one wall timer (rclpy `create_timer`, wall clock) that sends only while paused.
- [ ] **Step 4: Run** the same plus `ros/tests/test_loop.py`: PASS.
- [ ] **Step 5: Commit** `git commit -m "hs_plant: a paused plant repeats its newest map->base_link each 1 s wall (no source; R-T8 rate), new pose after a reset; <n> tests"`

### Task 2: One SIGTERM ends the loop group

**Files:**
- Modify: the cause (one of `ros/src/hs_plant/hs_plant/trim_controller.py`, `ros/src/hs_plant/launch/loop.launch.py`)
- Test: `ros/tests/test_loop.py`

- [ ] **Step 1: Diagnose** (superpowers:systematic-debugging): start `ros2 launch hs_plant loop.launch.py` in a new process group as `ros/scripts/loop_gate.py` does, send one SIGTERM to the group, list the processes after 5 s; find why `trim_controller` stays (its signal handling, `rclpy` shutdown, the launch escalation). Write the cause with evidence in the report.
- [ ] **Step 2: Failing test** `test_one_sigterm_ends_the_loop_group` and `test_one_sigint_ends_the_loop_group` (Review Focus 3): no process of the group after 5 s.
- [ ] **Step 3: Run**: FAIL.
- [ ] **Step 4: Fix at the cause.**
- [ ] **Step 5: Run** the two tests and `ros/tests/test_loop.py`: PASS.
- [ ] **Step 6: Commit** `git commit -m "loop launch: one SIGTERM or SIGINT ends trim_controller (<cause>); 2 tests"`

### Task 3: The INS card shows the HS sample status

**Files:**
- Modify: `desk/web/src/lib/stores/graph-config.ts` (stats `status` field: `fcs_sensors_*_status`), the stats card component that draws it (find it from `types.ts` and `MiniStat`), `desk/web/src/lib/types.ts`
- Test: the card's `*.test.ts`

**Interfaces:**
- Consumes: `Vn300Sample.status` (HS `Status`: 0 MEASURED, 1 COASTING, 2 ACQUIRING, 3 OK, 4 INVALID; `src/hydrosandbox/sensors/element.py:31-39`).
- Produces: the card text is the status name; its colour: MEASURED and OK green, COASTING and ACQUIRING amber, INVALID red (no source; the names). An unknown value shows the number in a neutral colour (Review Focus 4). The label stays "INS STATUS".

- [ ] **Step 1: Failing tests** one per value 0-4 (text and colour class) and one for value 7.
- [ ] **Step 2: Run** `pixi run -e desk test-desk -- <file>`: FAIL.
- [ ] **Step 3: Implement.** No `toFixed` for this card.
- [ ] **Step 4: Run** the tests and `check-desk`: PASS (1 baseline error `Ranger.svelte:61`).
- [ ] **Step 5: Commit** `git commit -m "desk INS card: HS sample status name with colour (green MEASURED/OK, amber COASTING/ACQUIRING, red INVALID; no source), was the VN-300 register 2.00 in fixed pink; <n> tests"`

### Task 4: The desk environment without the default feature

**Files:**
- Modify: `pixi.toml` (`[environments]` `desk = { features = ["desk"], no-default-feature = true }`), `pixi.lock`
- Record: `docs/validation/live_desk.md` (one line: size of `.pixi/envs/desk` before and after, `du -sh`)

- [ ] **Step 1:** `du -sh .pixi/envs/desk` (before).
- [ ] **Step 2:** change `pixi.toml`, `pixi install -e desk`; check `pixi.lock` moves no package of the other environments (`git diff pixi.lock` names only the desk environment).
- [ ] **Step 3: Run** `pixi run -e desk install-desk`, `build-desk`, `test-desk`, `check-desk`: PASS (1 baseline error). `du -sh` (after).
- [ ] **Step 4:** `hs desk` builds the page through `pixi run -e desk build-desk`: run `studio/server/tests/test_desk.py` (PASS).
- [ ] **Step 5: Commit** `git commit -m "pixi: env desk without the default feature (<before> -> <after>); other envs unchanged in the lock"`

### Task 5: `hs desk --bridge-address`

**Files:**
- Modify: `studio/server/hydrosandbox_studio/desk.py` (argument, `command`, `port_free`, `start`), `src/hydrosandbox/cli/desk.py`, `README.md` ("The live desk"), live desk design 14.5 item 17 (dated note: done)
- Test: `studio/server/tests/test_desk.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `hs desk <craft> [--bridge-address ADDRESS]` (default `127.0.0.1`); `command(..., bridge_address)` adds `bridge_address:=ADDRESS`; `port_free(port, address)` binds that address; when ADDRESS is not a loopback address (`ipaddress.ip_address(a).is_loopback` false, or a name other than `localhost`), one stderr line: the bridge on ADDRESS checks no Origin and lets any client publish (design 14.5 item 18). The page URL stays `http://127.0.0.1:<port>/?port=<bridge port>`.

- [ ] **Step 1: Failing tests** `test_bridge_address_reaches_the_launch`, `test_not_loopback_address_gives_one_warning`, `test_loopback_address_gives_no_warning`, `test_port_check_uses_the_bridge_address` (Review Focus 5: a listener on 127.0.0.1:P and `--bridge-address 0.0.0.0` → refused, one line, no child), and the `hs desk --help` line in `tests/test_cli.py`.
- [ ] **Step 2: Run**: FAIL.
- [ ] **Step 3: Implement**; README: the option replaces "start the launch file by hand".
- [ ] **Step 4: Run** `studio/server/tests/test_desk.py`, `tests/test_cli.py`, `tests/test_readme.py`, `typecheck-studio`: PASS.
- [ ] **Step 5: Commit** `git commit -m "hs desk --bridge-address (default 127.0.0.1): to the launch and the port check; one warning line when not loopback (no Origin check, client publish); <n> tests"`
