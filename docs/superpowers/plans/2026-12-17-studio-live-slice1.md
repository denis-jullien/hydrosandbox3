# Studio live desk, slice 1: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio shows a running plant: the craft at its live pose, the link state, the diagnostics, one Flight plot card, and the commands pause, resume, step and reset.

**Architecture:** A new ROS node, the tap (`ros/src/hs_studio`, environment `ros`), reads the plant topics, poses the frames with the core and sends thinned messages to the studio server on the websocket that exists (`/ws`, a third role `tap`, protocol 6). The server checks, holds and relays them to each page and relays the commands of a page to the tap. The server process imports no ROS and no core. `hs studio --live` starts the tap as a child process.

**Tech Stack:** Python 3.14, rclpy (robostack-lyrical, `rmw_zenoh_cpp`), starlette, uvicorn, websockets 17.4, Svelte 5 with runes, `runed` 0.35.1, three 0.187, `uplot` 1.6.32 (new), Playwright.

**Spec:** `docs/superpowers/specs/2026-12-16-studio-live-design.md` ("the design"; approved 2026-12-16). Each task names the sections that it builds. Read the named sections, not the whole design. The facts of `main` 067caaf4 that the design cites by an older line number are in `~/claude-scratch/2026-12-17/studio-live/recon-main.md` ("the recon").

## Global Constraints

- Slice 1 only (design 14 item 1). In: the messages `live_link`, `live_run`, `live_pose`, `live_samples`, `live_diagnostics`, `live_reply`, `live_tree`, `live_command`. Out, not built and not named in code: `live_watch`, `live_topics`, `live_sea`, `PlantSea`, flatten, setpoints, the Actuators and Sensors cards.
- The server process imports no `rclpy`, no `hydrosandbox` core, no numpy, and no `hydrosandbox_studio.tap`. Only `ros/src/hs_studio/hs_studio/tap_node.py` imports `rclpy`. The tap imports no `warp` and no `hydrosandbox.solver.device`. The tap builds no simulator and loads no run file.
- The page computes no pose, no Euler angle and no link state (design P3, P13, 8.2). It shows what the messages give. Numbers are in body axes (+x forward, +y starboard, +z down) and world NED.
- Protocol 6 replaces protocol 5 in one commit. No form of protocol 5 stays. A refactor deletes the old surface and moves each caller in the same commit.
- The server binds 127.0.0.1 only. Only the role `page` sends `live_command`. One tap per session.
- The studio starts no plant, no zenoh router and no controller.
- Each number has its origin in the design, or "no source" as the design marks it. Add no new number without that mark.
- Copied files of fcs-webgui: read ONLY with `git -C /home/denis/chGit/fcs-webgui show controller-view:<path>` (commit d4365cf; its working tree has uncommitted work: do not touch it). Each copied file starts with the comment `copied from fcs-webgui controller-view d4365cf, <path>`. Its test comes with it.
- Page state: rune classes only. No `svelte/store`. `runed` for the command machine and the kept plot window.
- Commits: ONE line, facts and numbers, no co-author line, no session line. Text and comments in ASD-STE100 style.
- Tests: a task runs its own test files and a small guard set. No whole tier per task. The whole tiers (`test-all`, `test-studio`, `test-ros`, `test-page`, `e2e-page`, lint, typechecks) run one time, on the final tree (Task 15).
- GPU: one card, shared. A run with a plant reads `nvidia-smi --query-gpu=memory.free --format=csv,noheader` first and leaves 1 GB. One heavy job at a time, under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`. Large files go to `~/claude-scratch/2026-12-17/studio-live/`.
- Never commit `.trail/learnings/`. The main checkout has uncommitted `CLAUDE.md` and `.gitignore`: leave them.

## Rulings of the plan (for Denis to check)

| Id | Ruling | Why | Cost if wrong |
| --- | --- | --- | --- |
| L1 | The plan takes the "my calls" of design 17 as they are: 50 Hz pose, 10 Hz batches, no interpolation, rad on the screen, body-axes view, flaps not turned, LIVE as the fifth section, plots dropped at a reset, best-effort reads, the match on the shape and mechanism ids, the origin line in copied files (open points 2 to 8, 13, 14). | The design is approved with them. | Each is a small change of one module later. |
| L2 | `hs.export.frame_motion` is used by `pose` only. The design says `mass_totals` also calls it, but `mass_totals` poses no frame (`scene.py:832`: it gives the joint angles to `mass_matrix`). | The fact of the code. | None. |
| L3 | Live messages to a page go through a queue per page (a new send task per page), not through the one send lock of `Session`. | Design 12.5 asks "latest wins" and a 50-batch limit for a slow page; today each send waits under one lock, so a slow page would delay the others and the craft messages. | More code in `live.py`; the craft messages keep their path. |
| L4 | `websockets` is added to the environment `ros` through the feature split of design 6.2 (the feature `studio-server`). Task 1 proves the solve; if the solve moves a version of a package that `ros` or `studio` has today, that is a hard stop. | The tap needs a websocket client and the studio package in `ros`. | A larger `ros` environment. |
| L5 | The server tests of Task 5 use a small hand-written tap stream (`studio/server/tests/data/live/small_stream.json`). The stream of a real plant (design 13) is recorded in Task 10 and is used by the page tests and by one more server test. | The server is built before the tap exists. | Two fixtures in place of one. |
| L6 | The record of Task 10 and the gate of Task 14 use two loops: the MiniPOC with `controller:=trim` (the design's craft; it has a craft file match and needs no other repository) and, for the gate only, the SiFly with the fcs-sandbox2 controller when its worktree is there. | The SiFly loop is the one that stays in flight; the MiniPOC loop with the trim controller leaves its flight after some seconds, which is enough for a record with a pause, a step and a reset. | The gate numbers of the SiFly are missing if the worktree is gone; the record says so. |
| L7 | The page keeps one three `Group` per frame name and puts each part, propeller, radar and point mass in the group of its `frame`. Today the objects keep no frame name (`view/craft.ts`). | `live_pose` gives one matrix per frame. | A change of the scene graph of the view: Task 12 guards it with the pictures of the view tests. |
| L8 | The whole tier runs one time (Task 15). `test-reference` runs only if Task 2 moves a baseline key (it must move none). | The owner's rule. | A fault found late. |

Hard stops (stop and report to Denis): the solve of Task 1 moves an existing version or fails; a baseline key moves in Task 2; a test of the import boundary must be weakened; the plant becomes slower with the tap by more than the spread of the measure (Task 8 states the numbers; no pass mark exists, so report and go on unless the late steps rise from 0 to a steady count); any push or merge.

## Review Focus

1. A tap that links while a page is open, and a page that opens after the tap: each page gets the newest `live_link`, `live_run`, `live_pose`, `live_diagnostics` and the held samples (Task 5 tests both orders).
2. The plant resets or starts again while the page shows plots: the old samples go, the card shows "reset at epoch N", and no sample of the old epoch is drawn after it (Tasks 5, 6, 13).
3. A lockstep burst: 10 records with the same arrival time give poses thinned by sim time, not one pose and nine losses counted (Task 6).
4. A craft file with an error while the plant runs: `match: "unknown"`, the parts do not move, the plots and the strip work (Tasks 6, 11).
5. The tap dies or the studio is closed in the middle of a command: the page gets `success: false` with a reason within 10 s, and no tap process is left (Tasks 5, 9).

## File Structure

| Path | Responsibility |
| --- | --- |
| `pixi.toml`, `pixi.lock` | feature `studio-server`; `ros = ["ros", "studio-server"]`, `studio = ["studio", "studio-server"]` |
| `src/hydrosandbox/export/scene.py`, `export/__init__.py` | `frame_motion` |
| `ros/src/hs_interfaces/msg/PlantRun.msg`, `CMakeLists.txt` | the identity and pause message |
| `ros/src/hs_plant/hs_plant/plant_node.py`, `convert.py` | publish `/fcs/plant/run` |
| `ros/src/hs_studio/` (new `ament_python` package) | `tap_node.py`: the only rclpy file of the tap |
| `studio/server/hydrosandbox_studio/protocol.py` | protocol 6, role `tap`, `TAP_TYPES`, `tap_message`, `live_command` in `page_message` |
| `studio/server/hydrosandbox_studio/live.py` | hold, queue per page, relay, command timeout, `live_tree` |
| `studio/server/hydrosandbox_studio/tap_start.py` | checks, start and stop of the tap child |
| `studio/server/hydrosandbox_studio/tap/{state,thin,posing,core,link,record}.py` | ROS-free logic of the tap |
| `studio/web/src/lib/link/{protocol.ts,client.ts,session.svelte.ts}` | protocol 6, `f8`, live messages |
| `studio/web/src/lib/live/` | `state.svelte.ts`, `command.svelte.ts`, `TimeStrip.svelte`, `PlantPanel.svelte`, `DiagnosticPanel.svelte`, `plot/` |
| `studio/web/src/lib/view/` | frame groups, `live_pose.ts`, `water.ts` |
| `docs/validation/studio_live.md` | the record: the checks of Task 1, the measures of Tasks 8 and 14, the tier |

---

### Task 1: the checks that the design could not make (hard stop)

**Files:** Modify `pixi.toml`, `pixi.lock`. Create `docs/validation/studio_live.md`. Modify `tests/test_import_boundary.py` only if a rule names the feature.

Design 6.2 ("What I could not check"), 6.4 (the child), 15 item 1.

- [ ] **Step 1:** Split the feature as design 6.2 says: `[feature.studio-server.pypi-dependencies]` gets starlette, uvicorn, websockets and the editable `hydrosandbox-studio`; `studio` keeps nodejs, httpx2 and the tasks. `[environments]`: `studio = ["studio", "studio-server"]`, `ros = ["ros", "studio-server"]`. Solve.
- [ ] **Step 2:** Compare the lock before and after: for the environments `ros`, `studio` and the default one, list each package whose version moved. Expected: none moved; `ros` gains the server packages. A moved version is a hard stop.
- [ ] **Step 3:** In `ros` (`pixi run -e ros python -c ...`, after `build-ros`): import `websockets`, `hydrosandbox_studio.protocol`, `hydrosandbox_studio.registry`; `from rosidl_runtime_py.utilities import get_message` and `from rosidl_runtime_py import message_to_ordereddict` on `hs_interfaces/msg/PlantTruth`; `hs.load` of `vessels/minipoc/minipoc.py` and of `vessels/sifly/sifly.py` with no `HS_STORE`, then `sys.modules` has no `warp`. State each result.
- [ ] **Step 4:** The nested start: from a process of the environment `studio`, run the command of design 6.4 with the cleaned environment (the removed variables of 6.4) and a child that prints `sys.prefix`; expected: the prefix is `.pixi/envs/ros`. State what `--frozen --no-install` does when `ros` is installed.
- [ ] **Step 5:** The id probe for the two crafts: `hs.load(craft file).craft.ids` against the craft that each `plant.py` builds, without a simulator (import the run file's craft step only; if the run file cannot give its craft without `HS_STORE`, build the craft as its lines 82-94 / 84-89 do). Expected: `shape` and `mechanism` equal for the MiniPOC and for the SiFly.
- [ ] **Step 6:** Write section 1 of the record with each result and the size of `.pixi/envs/ros` before and after. Run `pixi run test-studio -k "registry or protocol"` and `pixi run lint`. Commit.

### Task 2: `hs.export.frame_motion`

**Files:** Modify `src/hydrosandbox/export/scene.py`, `src/hydrosandbox/export/__init__.py`. Test `tests/export/test_scene.py`.

**Interfaces:** Produces `hs.export.frame_motion(craft: Craft, angles: Mapping[str, float]) -> Mapping[str, tuple[NDArray, NDArray]]` (design 6.2): for each frame by `Frame.name`, the rotation (3, 3) and the position (3,); the angle rules of `pose` (`_thing_angles`: a missing name is 0, an unknown name raises `UnknownKeys`, a value above 1.6 rad raises `LooksLikeDegrees`).

- [ ] **Step 1:** Failing tests: `test_frame_motion_equals_the_frames_of_pose` (the MiniPOC and the small test craft at two angle sets: each array equal to `pose(scene, angles).frames[name]`, exactly); `test_frame_motion_at_no_angle_is_the_identity_for_the_body_frame`; `test_frame_motion_refuses_an_unknown_angle_name` (`UnknownKeys`, the text names `frame_motion`).
- [ ] **Step 2:** Implement; `pose` calls it for its `frames` (the loop of `scene.py:758-761` exists one time). Export it in `__all__`.
- [ ] **Step 3:** Run `pytest -q tests/export tests/definition/test_frames.py tests/baseline -m "not gpu and not reference_slow"`. Expected: pass, 0 baseline keys moved. `pixi run lint`, `pixi run typecheck`. Commit.

### Task 3: `PlantRun` on `/fcs/plant/run`

**Files:** Create `ros/src/hs_interfaces/msg/PlantRun.msg`. Modify `ros/src/hs_interfaces/CMakeLists.txt`, `ros/src/hs_plant/hs_plant/convert.py`, `plant_node.py`, `ros/README.md`. Test `ros/tests/test_convert.py`, `ros/tests/test_plant_node.py`.

**Interfaces:** Produces the message of design 7.1 (fields verbatim) on `/fcs/plant/run`, QoS reliable, depth 1, transient local. `convert.plant_run_msg(run, run_file: Path, mode: str, realtime_factor: float, epoch: int, paused: bool) -> PlantRun`.

- [ ] **Step 1:** Failing tests: `test_plant_run_msg_has_the_ids_and_the_names` (ids of `run.simulator.craft.ids`, sensor names with `sensor_publication` periods, control names, `dt_s`, `controller_period_s`); in `test_plant_node.py`: a latched reader gets one message after the start (`epoch` 0, `paused` false), one more after a pause (`paused` true), after a resume, and after a reset (`epoch` 1); no message per step (count stays while 50 steps run).
- [ ] **Step 2:** Implement: publish at the end of `_start`, in `_on_pause`, in `_on_reset`.
- [ ] **Step 3:** `pixi run -e ros build-ros`, then `pytest -q ros/tests/test_convert.py ros/tests/test_plant_node.py`. `pixi run typecheck-ros`. README: the topic in the table of the plant node. Commit.

### Task 4: protocol 6 (one commit)

**Files:** Modify `studio/server/hydrosandbox_studio/protocol.py`, `session.py` (the role only), `lsp/link.py` if it names a number, `studio/server/tests/test_app.py`, `studio/web/src/lib/link/protocol.ts`, `client.ts`, the records `studio/web/src/lib/testing/{small,minipoc}/` (recorded again with `scripts/record_studio_session.py`), `studio/server/tests/test_records.py` if it names the number.

Design 12, 12.1, 12.2, 12.4 (the types of slice 1 only).

**Interfaces:** Produces, in `protocol.py`: `PROTOCOL = 6`; `ROLES = ("page", "editor", "tap")`; `TAP_TYPES = ("session", "picture", "craft", "params")` (what a tap gets, 12.3); `LIVE_TYPES = ("live_link", "live_run", "live_pose", "live_samples", "live_diagnostics", "live_reply")`; `tap_message(text: str) -> dict | None` (the check of each `LIVE_TYPES` message, field by field as 12.4 writes them; `live_tree` is made by the server and is refused from a tap); `page_message` accepts `live_command` (`id` a whole number, `action` one of four, `steps` 1 to 2000 for `step`, else null). In `protocol.ts`: `PROTOCOL = 6`, `ArrayEntry.dtype: "f4" | "u4" | "f8"`, the seven server message types and `LiveCommandMessage`; `client.ts` gives a `Float64Array` for `f8`.

- [ ] **Step 1:** Failing tests in `test_app.py`: protocol 5 is refused with the words of protocol 6; the role `tap` opens; `tap_message` cases (one good and one bad for each type: a missing field, a wrong state word, `steps` 0 and 2001, a non-finite number, a `frames` length that differs from the array shape); `page_message` takes `live_command` and drops it from text of an editor. In the page: `client.test.ts` reads an `f8` frame.
- [ ] **Step 2:** Implement. In this task a tap that opens gets `session` and the held `TAP_TYPES`; its messages are checked and dropped (Task 5 holds them). A second tap is refused: "a tap is linked already".
- [ ] **Step 3:** Record `small` and `minipoc` again; `pytest -q studio/server/tests/test_app.py studio/server/tests/test_records.py studio/server/tests/test_lsp.py`; `npm --prefix studio/web test -- link`. `grep -rn "protocol.*5\|PROTOCOL = 5" studio src docs/write-a-craft.md` finds no live use. Commit (one).

### Task 5: the server side, `live.py`

**Files:** Create `studio/server/hydrosandbox_studio/live.py`, `studio/server/tests/test_live_session.py`, `studio/server/tests/data/live/small_stream.json`. Modify `session.py`, `app.py`, `studio/server/tests/test_worker.py` (the import check).

Design 8.1 (the LIVE rows: ids, things, icons, marks), 12.3, 12.5, 11, 8.4 (the 10 s timeout).

**Interfaces:** Consumes `tap_message`, `LIVE_TYPES`. Produces class `Live` in `live.py` (standard library only): `open_tap(send) -> bool` (false: a tap is linked), `close_tap()`, `take(message: dict, frames: list[bytes])` (from the tap), `open_page(send) -> PageQueue`, `close_page(queue)`, `command(queue, message: dict)`, `tree() -> list[dict]` (`TreeNode` dicts by `documents.node` shape, written here without an import of `documents`), `note(text: str | None)` (the reason of `no tap`, for Task 9). `PageQueue` has its own send task (ruling L3).

- [ ] **Step 1:** Write `small_stream.json` by hand: `live_link` no plant → waiting → running, one `live_run`, three `live_pose` (2 frames), two `live_samples` batches, one `live_diagnostics` (one OK, one WARN), a second epoch.
- [ ] **Step 2:** Failing tests (a fake tap client and page clients on `/ws` with the starlette `TestClient`; no ROS): with no tap, a page gets `live_link` `no tap` and a `live_tree` with the section and the row "No link to a plant"; tap first then page, and page first then tap (Review Focus 1); a held pose is the newest; samples held for 60 s of sim time and at most 600 batches; a new epoch drops the held samples; a slow page (its send blocks) gets the newest pose, at most 50 waiting batches and `dropped` on the next one, and a second page and the craft messages are not delayed; `live_command` goes to the tap with an id of the server and the reply goes only to the page that sent it; no reply in 10 s gives `success: false`, "no reply in 10 s" (the test sets the limit to 0.2 s through a parameter of `Live`); the tap link ends: `live_link` `no tap`, the last pose stays held, each open command fails with "the link to the plant ended"; an editor gets no live message; a `live_command` of an editor or of a tap is dropped; `live_tree` rows and marks for each state and for an ERROR status.
- [ ] **Step 3:** Implement. `test_the_server_side_imports_no_core_and_no_numpy` adds `hydrosandbox_studio.live` to its import list and asserts that `hydrosandbox_studio.tap` is not in `sys.modules`.
- [ ] **Step 4:** `pytest -q studio/server/tests/test_live_session.py studio/server/tests/test_app.py studio/server/tests/test_session.py studio/server/tests/test_worker.py`; `pixi run -e studio typecheck-studio`. Commit.

### Task 6: the tap logic with no ROS

**Files:** Create `studio/server/hydrosandbox_studio/tap/__init__.py`, `state.py`, `thin.py`, `posing.py`, `core.py`; tests `studio/server/tests/test_tap_state.py`, `test_tap_thin.py`, `test_tap_posing.py`, `test_tap_core.py`.

Design 6.2 (the layout of `tap/`), 6.3 (the table), 8.2 (the states and the order of precedence), 8.3 (the Plant panel rows, the Flight channels, the water plane), 12.4.

**Interfaces:** Consumes `hs.export.frame_motion`, `hydrosandbox.sim.body.rotation`, `roll_pitch`. Produces:
- `state.LinkState`: `update(now_s: float, *, publishers: int, run: dict | None, truth: dict | None, notes: list[str], any_message: bool) -> tuple[str, str | None]` (the state word and the note; constants `STALE_S = 3.0`, `RUNNING_S = 0.5`, `LOCKSTEP_HOLD_S = 1.0`, each "no source" as the design marks it).
- `thin.PoseGate(sim_s=0.020, wall_s=0.020).due(time_s, now_s) -> bool`; `thin.Batches(period_s=0.1, cap=4000)`: `add(channel, time_s, value)`, `flush(now_s) -> list[batch] | None` with `thinned_by`; `thin.Lost().count(step) -> int`.
- `posing.Posed(craft)`: `frames -> list[str]`, `pose(angles: Mapping[str, float]) -> tuple[NDArray, NDArray, list[str]]` (rotations (n, 3, 3) f4, positions (n, 3) f4, the angle names outside their travel); `posing.water(quaternion_wxyz, position_ned_m) -> tuple[Vector3, float]` (`n = Rᵀ e_z`, `offset_m = -p_z`); `posing.match(run: dict, ids) -> tuple[str, str | None]`.
- `core.Tap(send: Callable[[dict, list[bytes]], None], load: Callable[[Path], Craft])`: `on_run(record)`, `on_truth(record)`, `on_actuators(record)`, `on_diagnostics(record)`, `on_graph(publishers: int, services: Mapping[str, bool])`, `on_server(message: dict)` (`craft`, `params`, `picture`, `live_command`), `tick(now_s)`; `core.PlantSource` names the topics, their types and QoS, and the three services. Records are dicts in the shape of `message_to_ordereddict`. A `live_command` calls `Tap.call(action, steps, reply)`, which the node gives.

- [ ] **Step 1:** Failing tests, as design 13 lists them for `test_tap_state.py`, `test_tap_thin.py`, `test_tap_posing.py`, plus: a lockstep burst of 10 records at one wall instant (Review Focus 3); `match` `same`, `other` (the reason names the layer) and `unknown` when `load` raises (Review Focus 4: no pose arrays move, the samples go on); a new epoch starts the channels again; `realtime_measured` null before 1 s; the four Flight channel names verbatim from 8.3; the rows of the Plant panel have units.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** A subprocess test: `import hydrosandbox_studio.tap.core` leaves `warp`, `rclpy` and `hydrosandbox.solver.device` out of `sys.modules`. `pytest -q studio/server/tests/test_tap_*.py`; `typecheck-studio`; `pytest -q tests/test_import_boundary.py`. Commit.

### Task 7: the link of the tap to the server, and the record option

**Files:** Create `studio/server/hydrosandbox_studio/tap/link.py`, `tap/record.py`; test `studio/server/tests/test_tap_link.py`.

Design 6.2 (the parameters `port`, `follow`, `record`; the 1 s retry), 6.4 (the stop rule 2: `follow`, 5 s), 13 (the record form of `src/lib/testing/record.ts`).

**Interfaces:** Produces `link.ServerLink(craft: Path, port: int, follow: bool, on_message: Callable[[dict], None])`: `start()`, `send(message, frames)` (safe from the ROS thread), `close()`, `ended -> threading.Event` (set when `follow` ends it); it opens with `{type: "open", protocol: PROTOCOL, role: "tap", source: "plant"}`, finds the port with `registry.find` when `port` is 0, ends with exit code 0 when the server refuses a second tap. `record.Recorder(folder: Path).write(message, frames)` in the form that `recorded()` of `record.ts` reads.

- [ ] **Step 1:** Failing tests (a real test server app on a free port; no ROS): the tap waits with one log line when no server runs and links when one starts; with `follow` it ends 5 s after its server ends (the test sets 0.5 s); with no `follow` it links again to a new server of the same craft; a second tap ends with code 0 and the line; a record folder read back gives the same messages and bytes.
- [ ] **Step 2:** Implement (the sync `websockets` client in a thread, as `lsp/link.py:130`).
- [ ] **Step 3:** `pytest -q studio/server/tests/test_tap_link.py`; `typecheck-studio`. Commit.

### Task 8: the ROS node `hs_studio_tap`

**Files:** Create `ros/src/hs_studio/{package.xml,setup.py,setup.cfg,resource/hs_studio,hs_studio/__init__.py,hs_studio/tap_node.py}`, `ros/tests/test_studio_tap.py`. Modify `ros/README.md`, `tests/test_import_boundary.py` only if a folder rule needs the new package.

Design 6.2 (the node, its parameters, the `sys.prefix` check), 6.3 (QoS of each reader), 8.4 (the services seen on the graph each 1 s), 13 (the row of `test_studio_tap.py`).

**Interfaces:** Consumes `Tap`, `PlantSource`, `ServerLink`, `Recorder`, `PlantRun`. Produces the entry point `tap` (`ros2 run hs_studio tap --ros-args -p craft:=<file> [-p port:=N] [-p follow:=true] [-p record:=<folder>]`).

- [ ] **Step 1:** Failing test `ros/tests/test_studio_tap.py` (the router of the tests, the plant of `ros_minipoc.py` in lockstep, the real studio app of `studio/server/tests/data/small/small.py` in the test process, a page client on its `/ws`): the page gets `no plant` before the plant, then `waiting`, `live_run` with `match: "other"`, then `running` and a `live_pose` after the first command, `paused` after a `live_command` pause with a `live_reply` success, a step of 4, a reset to epoch 1 with the samples of epoch 0 gone.
- [ ] **Step 2:** Implement the node: subscriptions and service clients only, each message to a plain record, then `Tap`. Exit code 2 with one line when `sys.prefix` is not the environment `ros`.
- [ ] **Step 3:** The measure of open point 8, stated with no pass mark: the plant `mean_step_ms`, `mean_publish_ms` and `late_steps` of 60 s in realtime, with and without the tap, three runs each, with `uptime` before each. Write section 2 of the record.
- [ ] **Step 4:** `pixi run -e ros build-ros`; `pytest -q ros/tests/test_studio_tap.py ros/tests/test_plant_node.py`; `typecheck-ros`. Commit.

### Task 9: `hs studio --live`

**Files:** Create `studio/server/hydrosandbox_studio/tap_start.py`, `studio/server/tests/test_tap_start.py`. Modify `studio/server/hydrosandbox_studio/__main__.py`, `src/hydrosandbox/cli/__init__.py`, `src/hydrosandbox/cli/studio.py`, `studio/server/tests/test_hs_studio.py`, `tests/test_cli.py`.

Design 6.4 in full: the four checks with their exact lines, the command line, the child environment, the process group, the log file, the stop, what the person sees.

**Interfaces:** Consumes `Live.note`. Produces `tap_start.checks(root: Path, env: Mapping[str, str]) -> str | None` (the line of the first failed check), `tap_start.command(pixi, manifest, craft, port) -> list[str]`, `tap_start.child_env(env) -> dict[str, str]`, `tap_start.Started` (`stop()`, `ended() -> tuple[int, str] | None`), `tap_start.start(craft, port, log_folder) -> Started | str`.

- [ ] **Step 1:** Failing tests, as the two rows of design 13 for `test_tap_start.py` and `test_hs_studio.py` list them (a fake `pixi` script; a temporary root with and without the two folders). Add: the studio opens and serves the craft when a check fails; a tap that ends early gives the `no tap` note with its exit code and its last log line, and no second start (Review Focus 5); no tap process is left after SIGTERM of `hs studio`.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** One real start by hand: `pixi run -e studio hs studio --live vessels/minipoc/minipoc.py --no-open`, then the router and the MiniPOC loop; state in the record (section 3) the time to the tap `open`, the log path, and that the stop leaves no process. `pytest -q studio/server/tests/test_tap_start.py studio/server/tests/test_hs_studio.py tests/test_cli.py -k studio`. Commit.

### Task 10: the recorded tap stream

**Files:** Create `studio/web/src/lib/testing/live_minipoc/` (the record), `studio/server/tests/data/live/minipoc.json` (the same stream for the server). Modify `studio/web/src/lib/testing/record.ts` (the name `live_minipoc`), `studio/server/tests/test_live_session.py` (one test that plays it), `scripts/record_studio_session.py` or a new `scripts/record_live_stream.md` note with the commands.

Design 13 (the record of a tap stream). Ruling L6.

- [ ] **Step 1:** With the router, the MiniPOC loop (`controller:=trim`, realtime) and `hs studio --live` with `record:=<scratch folder>`: about 12 s that hold each state of 8.2 that a real plant gives (no plant, waiting, running, paused, a step of 4, a resume, a reset to epoch 1) and, by a stop of the plant process, stale. The fault state comes from the flight leaving its band if it does; if it does not, say so and add the faulted state to the hand-written stream of Task 5.
- [ ] **Step 2:** Cut the record to a size below 3 MB (state the size and how it was cut), check it in, and write the commands and the commit in the record (section 4).
- [ ] **Step 3:** `test_live_session.py::test_the_recorded_stream_of_a_real_tap_passes_each_check` (each message passes `tap_message`; the held set at the end). Commit.

### Task 11: the page: live state, LIVE in the tree, the panels, the states

**Files:** Create `studio/web/src/lib/live/state.svelte.ts` (+ test), `PlantPanel.svelte`, `DiagnosticPanel.svelte`, icons `plant`, `diagnostic`, `plot` in `blocks/icons/`. Modify `link/session.svelte.ts`, `panels/TreeCard.svelte`, `panels/Workbench.svelte`, `panels/shell.ts` (`bandLine`), `panels/FootLine.svelte`, `panels/Header.svelte`, `blocks/icons.test.ts`.

Design 8.1, 8.2 (each column of the table), 8.3 (the Plant panel, a diagnostics row, the foot line), 8.5.

**Interfaces:** Consumes the live message types of Task 4. Produces class `LiveState`: `link`, `run`, `pose` (newest, with its arrays), `diagnostics`, `tree`, `rings: Map<string, Ring>` (time `Float64Array`, value `Float32Array`, by channel), `old: boolean` (the pose is marked: stale or no tap), `take(message, arrays)`; `Session.live: LiveState`.

- [ ] **Step 1:** Failing tests: `state.svelte.test.ts` (each message type stored; a new epoch empties the rings and keeps the mark "reset at epoch N"; a ring keeps 60 s; `dropped` counted); `shell.test.ts` (the band text of `faulted`, `stale` and `match: "other"`, verbatim from 8.2); `tree.test.ts` (the nodes of `live_tree` come after the nodes of `tree`; a row with a thing `live.plant` opens the Plant panel, `live.diagnostics.<name>` the diagnostics panel).
- [ ] **Step 2:** Implement. The page computes no state: it shows `live_link.state` and its note.
- [ ] **Step 3:** `npm --prefix studio/web test -- live panels`; `npm --prefix studio/web run check`. Commit.

### Task 12: the page: the posed view and the water plane

**Files:** Create `studio/web/src/lib/view/live_pose.ts` (+ test), `view/water.ts` (+ test). Modify `view/craft.ts`, `view/parts.ts` and the files that add propellers, radars and point masses (ruling L7), `view/show.ts`, `panels/Ribbon.svelte` (the switch "Water plane").

Design 8.3 (the view, the flaps), 3.2 (P3, P9), 6.3 (the newest pose at each animation frame).

**Interfaces:** Consumes `LiveState.pose`, `LiveState.old`, the `frame` of each scene object. Produces `applyPose(craft: CraftView, frames: string[], rotations: Float32Array, positions: Float32Array)` (sets the matrix of each frame group; a frame name that the view does not have is ignored; with no pose each group is the identity) and `waterPlane(normal, offset_m)`.

- [ ] **Step 1:** Failing tests: each object is a child of the group of its frame, and with identity matrices each world position equals the position before this task (the small craft and the MiniPOC record); `applyPose` with one turned frame moves only the objects of that frame and its matrix equals the arrays; `match: "other"` and no pose leave the identity; the water plane is at `n · x = offset_m`; an old pose draws with less colour.
- [ ] **Step 2:** Implement. The pick, the marks and the fit keep their results (their tests pass with no change of an expected value).
- [ ] **Step 3:** `npm --prefix studio/web test -- view`; the view e2e files only: `npx playwright test e2e/view.spec.ts e2e/pick.spec.ts`. Commit.

### Task 13: the page: the time strip, the commands, the Flight card

**Files:** Create `studio/web/src/lib/live/command.svelte.ts` (+ test), `TimeStrip.svelte`, `live/plot/{uplot_zoom.ts,chart_format.ts,plot_view.svelte.ts,plot_group.ts,Chart.svelte,PlotCard.svelte}` (+ the tests of design 10.1, slice 1 rows). Modify `studio/web/package.json` (`uplot` 1.6.32), `panels/Workbench.svelte`.

Design 8.3 (the Flight card, the time strip), 8.4, 8.5, 10 and 10.1 (the rows of slice 1: source path, action, target path).

**Interfaces:** Consumes `LiveState`, `Session.send`. Produces class `Command` (`runed` `FiniteStateMachine`: idle → pending → done | failed → idle after 3 s; one command at a time; `send(action, steps?)`, `state`, `message`); `PlotView` (`runed` `PersistedState`, windows 10, 30, 60 s, default 30).

- [ ] **Step 1:** Copy the files of 10.1 with their tests and the origin line; change them as the table says. Failing tests first: `command.svelte.test.ts` (idle, pending, done, failed, 3 s, a `live_reply` with another id is ignored, a second command while pending is refused); `plot_view.svelte.test.ts`; the copied tests of `chart_format`, `uplot_zoom`, `plot_group`; a component test of `TimeStrip`: a button shows only when `run.services` has its service; Resume and Step only while paused; the step choices 1, one controller period, 200, and a typed count 1 to 2000.
- [ ] **Step 2:** Implement. The Flight card has the four channels of 8.3 by their fixed names.
- [ ] **Step 3:** `npm --prefix studio/web test -- live`; `npm --prefix studio/web run check`. Commit.

### Task 14: the e2e of the live desk, the README, the gate

**Files:** Create `studio/web/e2e/live.spec.ts`. Modify `studio/web/e2e/replay.ts` (the replay of a live record), `README.md` and `ros/README.md` ("The live desk"), `docs/validation/studio_live.md`.

Design 13 (the row of `live.spec.ts`; the gate of slice 1), 14 (the README words), 11 (the security words).

- [ ] **Step 1:** `live.spec.ts` on the record `live_minipoc`: each state of 8.2 with its tree row, band and strip; a part that moved; the water plane; a command and its reply; the stale mark. Run only this file.
- [ ] **Step 2:** The README: the three things to start, the manual tap, the remedies of 6.4, and the security words of 11.
- [ ] **Step 3:** The gate, measured one time, no pass mark (ruling L6): with the loop in realtime and the page open in a real browser (chrome-devtools), the time from a plant step to the page frame that shows it (median and 95th percentile; say how it is measured), the frames per second of the page, the plant `mean_step_ms` and `late_steps` with and without the tap and the page, `nvidia-smi` memory with the loop alone and with the page. Write section 5 of the record. Commit.

### Task 15: the close-out

- [ ] **Step 1:** A block "Built" at the end of the design: what is built, the corrections of the design text (each marked at its place), the rulings L1 to L8 and those of the run, the stated limits, the open points for Denis (design 15 items 2 to 9, 13 to 16 with what the run found).
- [ ] **Step 2 (the controller of the run, after the final review):** `pixi run lint`, `typecheck`, `typecheck-studio`, `typecheck-ros`, `test-all`, `test-studio`, `test-ros`, `test-page`, `e2e-page`, the page `check`. Counts into the record and the block. Commit.
