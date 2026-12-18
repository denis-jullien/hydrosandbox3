# Live Desk Slice 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The copy of fcs-webgui in `desk/web` shows the running HS plant: the craft drawn from the core, every frame, flap and moving panel moving from `/joint_states`, the hull, the sensors, the actuators and the plots, started with `hs desk <craft file>`; and the studio live layer of 2026-12-17 is removed.

**Architecture:** A new ROS package `hs_scene` holds the core and a craft file. It publishes the shape once (`/fcs/scene`, latched) and the pose of each frame and moving surface on `/tf`. `foxglove_bridge` carries ROS to the page. The page is fcs-webgui `controller-view` bd78d3b, copied, with its URDF path replaced by the scene message and its topic names changed to the HS names.

**Tech Stack:** Python 3.14 core (`src/hydrosandbox`), ROS 2 lyrical with rmw_zenoh (pixi environment `ros`), `foxglove_bridge` 3.5.x, SvelteKit 2.49 / Svelte 5.43 / three 0.186 / Threlte (the versions of the copy, not changed), vitest + happy-dom, npm, pixi.

**Spec:** `docs/superpowers/specs/2026-12-18-live-desk-design.md` (APPROVED 2026-12-18, decisions D1 to D13). Read sections 2, 4, 6, 7, 8, 9, 10 and 10.1. Recon facts with file and line: `~/claude-scratch/2026-12-18/webgui-recon/inventory.md`, `gap.md`, `builder-check.md`.

## Global Constraints

- Work in the worktree `~/claude-scratch/2026-12-18/live-desk/worktree`, branch `live-desk` from `main` 0b4bd632. Never touch the main checkout of HS (it has uncommitted `CLAUDE.md` and `.gitignore`).
- Source of the copy: fcs-webgui commit bd78d3b, taken with `git -C /home/denis/chGit/fcs-webgui archive bd78d3b`. Never read, list or change the working tree of `/home/denis/chGit/fcs-webgui`; read-only git commands on commits only. fcs-sandbox2 is not touched in slice 1.
- Body axes FSD inside HS (+x forward, +y starboard, +z down), world NED. On the wire: `/tf` `map` to `base_link` stays ENU/FLU as today; the frames of the craft are children of `base_link_fsd` (Task 7).
- One kinematics: the core makes the place of each moving part. The page multiplies no joint (design G2, anti-goals).
- No physics in the page. No number with no source: each number in code has its origin in a comment, or the words "no source".
- Refactors delete the old surface and migrate callers in the same commit. No shims.
- Comments, docs and records in ASD-STE100 Simplified Technical English. No verdict words in records ("good", "fast", "acceptable") where no written rule gives one.
- Commits: ONE line, facts and numbers, no co-author line, no session line (the project CLAUDE.md rules over any harness attribution text).
- `/tmp` is a RAM disk: builds, `node_modules`, extracted trees, recordings and gate data go under `~/claude-scratch/2026-12-18/live-desk/`. Delete extracted trees and build folders when a task ends; keep results.
- One GPU (16 GB) shared. Read `nvidia-smi --query-gpu=memory.free --format=csv,noheader` before a GPU job; leave 1 GB. Heavy jobs run under `systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0`, one at a time. JAX is not used here.
- Tests: focused files per task. No whole tier per task (`test-all`, `test-ros`, `test-page`, `e2e-page`, `test-desk` whole): the controller runs each whole tier one time on the final tree.
- Nothing pushed or merged.

Hard stops (stop the task, report to the controller, do not work around):

1. Task 2: the solve of the environment `ros` with `foxglove-bridge` changes the version of a package that is already in the environment.
2. Task 3: at the lowest quality tier, the plant with the page open has more late steps in 60 s than the largest count of the three runs without the page of the same session.
3. A baseline key of the core moves (`tests/` digests), or an import-boundary test is weakened.
4. Any push, merge, or write outside the worktree and `~/claude-scratch/2026-12-18/live-desk/`.

## Review Focus

1. A craft file whose solve gives another mesh than the solve of the plant: the scene node publishes a diagnostic status with level ERROR that names both mesh ids, and the page shows it; no silent wrong strips. Test: Task 8, `test_mesh_id_mismatch_gives_error_status`.
2. A name in `/joint_states` that the craft does not have (another craft, an old plant), and a name that is missing: the node does not end; unknown names are left out with one WARN status that names them; a missing name is 0. Test: Task 8, `test_unknown_joint_names_warn_and_do_not_stop`.
3. A reset or a new plant process: the `/tf` stamp goes back. The page does not freeze the frames on the old time. Test: Task 10, `frames follow a stamp that goes back`.
4. The page opens before the scene node, or the bridge starts late: the viewer says "Waiting for /fcs/scene" and draws the craft when the latched message comes. Test: Task 10, `the vessel builds when the scene comes after the connection`.
5. A second `hs desk`, or the bridge port in use: one clear line, exit code 1, no child process left. Test: Task 12, `test_bridge_port_in_use_gives_one_line_and_no_child`.

---

### Task 1: The cause of the late-step bursts (measure only)

**Files:**
- Create: `docs/validation/live_desk.md` (section 1)
- Create: `ros/scripts/burst_probe.py`

**Interfaces:**
- Consumes: `ros/scripts/loop_gate.py` (`router()`, `launched()`, `gate_realtime(a)` with `--json`).
- Produces: record section 1; a clean reference for Task 3 (the three runs without the page that Task 3 compares against are taken after this task, in the same session as Task 3).

Facts to start from: `docs/validation/studio_live.md` 5.1 and 5.5: runs without a page had 0, 3, 4, 6 and 320 late steps in 60 s; most late steps in every run fall at 10 to 20 s of sim time; run C (no page) had 319 in that window, largest step 8.84 ms; the 37-late-step run of record 2.2 has its largest step at 14.1 s.

- [ ] **Step 1: Read the plant for events in the window.** List each thing that happens once between 5 s and 25 s of sim time or wall time in the MiniPOC trim loop (`ros/launch/loop.launch.py`, `hs_plant/plant_node.py`, `plant/core.py`, the trim controller): a table load, a sea fade end, a first diagnostics period, a garbage collection threshold, a Warp kernel build, a log rotation. Write each with file:line in section 1.1.
- [ ] **Step 2: Write `burst_probe.py`.** It runs `loop_gate.py realtime` (MiniPOC, `controller:=trim`, 60 s) and, beside it, records at 10 Hz: `nvidia-smi --query-gpu=clocks.sm,clocks.mem,power.draw,temperature.gpu,pstate,utilization.gpu --format=csv,noheader,nounits -lms 100`; `/proc/pressure/cpu` and `/proc/pressure/io`; the CPU frequency of each core (`/sys/devices/system/cpu/cpu*/cpufreq/scaling_cur_freq`); and the voluntary and involuntary context switches of the plant node process (`/proc/<pid>/status`). Do not add a hook to the plant. It writes one JSON file per run with the per-step wall times from the gate and the probe series on one clock (`time.monotonic_ns`).
- [ ] **Step 3: Run it 5 times** (no page, no tap, nothing else of this plan running), raw data under `~/claude-scratch/2026-12-18/live-desk/burst/`.
- [ ] **Step 4: Write section 1.2:** late steps per run and per 10 s window; for each run with a burst, the probe values in the burst against the 10 s before it; what lines up and what does not. If a cause is found, name it with its evidence. If not, write "not found" and the list of what the data excludes. No change to the plant in this task.
- [ ] **Step 5: Commit**

```bash
git add ros/scripts/burst_probe.py docs/validation/live_desk.md
git commit -m "record live_desk 1: late-step bursts of the MiniPOC loop with no page, 5 runs with GPU clocks, CPU and IO pressure, CPU frequency, context switches; <cause or not found>"
```

### Task 2: `foxglove_bridge` in the environment `ros`

**Files:**
- Modify: `pixi.toml` (feature `ros` dependencies), `pixi.lock`
- Create: `ros/tests/test_bridge.py`
- Modify: `docs/validation/live_desk.md` (section 2)

**Interfaces:**
- Produces: `pixi run -e ros ros2 run foxglove_bridge foxglove_bridge --ros-args -p port:=<p>` works; Task 3, Task 12 use it.

- [ ] **Step 1: Save the versions.** `pixi list -e ros --json > ~/claude-scratch/2026-12-18/live-desk/ros-before.json`.
- [ ] **Step 2: Add `ros-lyrical-foxglove-bridge = "3.5.*"`** to the dependencies of the feature `ros` (the package name on the robostack-lyrical channel: check with `pixi search`; fcs-sandbox2's lock pins 3.5.0). Run `pixi install -e ros`.
- [ ] **Step 3: Compare.** `pixi list -e ros --json` against the saved file: list each added package; each package present before must have the same version and build. A changed one is HARD STOP 1. Write the list in section 2.
- [ ] **Step 4: Write the failing test** `test_bridge_lists_the_plant_topics` in `ros/tests/test_bridge.py`: start a zenoh router, the bridge on a free port, and a small publisher of `/tf` (`tf2_msgs/TFMessage`); connect with a websocket client (subprotocol `foxglove.websocket.v1`; Python package `websockets` is in env `ros` through the feature `studio-server`); assert the `advertise` message lists `/tf` with schema name `tf2_msgs/msg/TFMessage` within 10 s (no source: a start limit for a test). Run it before Step 2 is in the lock: it fails (no package).
- [ ] **Step 5: Run it after Step 2:** `pixi run -e ros pytest -q ros/tests/test_bridge.py` PASS.
- [ ] **Step 6: Commit**

```bash
git add pixi.toml pixi.lock ros/tests/test_bridge.py docs/validation/live_desk.md
git commit -m "env ros: foxglove_bridge 3.5.<x> (<n> packages added, 0 versions moved); test: the bridge advertises /tf"
```

### Task 3: Gate 1 (spike, thrown away)

**Files:**
- Create: `ros/scripts/desk_gate.py`
- Modify: `docs/validation/live_desk.md` (section 3)

**Interfaces:**
- Consumes: Task 2 bridge; `ros/scripts/loop_gate.py`; the Chrome driving of `ros/scripts/page_gate.py` (headed Chrome with WebGPU on the RTX 5060 Ti, as studio live record 5 describes).
- Produces: `desk_gate.py` with `--page-url`, `--quality {low,medium,high}`, `--fps-cap {30,60}`, `--without`; Task 14 runs it again on the copy.

- [ ] **Step 1: Build WG as it is** in scratch: `git -C /home/denis/chGit/fcs-webgui archive bd78d3b | tar -x -C ~/claude-scratch/2026-12-18/live-desk/wg-gate`; `npm ci` (its `package-lock.json`; patch-package runs) and `npm run build` there; serve the build with `npm run preview -- --port <p>`.
- [ ] **Step 2: Write `desk_gate.py`.** One run: the router, the MiniPOC loop (`controller:=trim`, realtime, 60 s), the bridge on 8865, and (unless `--without`) headed Chrome on `<page-url>?port=8865` with the viewer quality and the frame cap set through the page's saved settings (`fcs-viewer-quality`, `fcs-viewer-fps` in localStorage, set before the load). It writes JSON: late steps in total and per 10 s window, mean step, mean publication, GPU memory used, Chrome frames per s, from the gate and from Chrome. It ends every process it started (process groups), and only those.
- [ ] **Step 3: Run, in one session:** three runs `--without`, then one run per quality tier at frame cap 60, then the lowest tier at cap 30. Raw data in `~/claude-scratch/2026-12-18/live-desk/gate1/`.
- [ ] **Step 4: Write section 3:** a table of the runs; the stop rule of HARD STOP 2 applied to the lowest tier, with its numbers. State what this gate does not cover (design section 9 gate 1: no boat, calm sea, no wake lift, spray or hull effects; it is a lower limit).
- [ ] **Step 5: Delete** `~/claude-scratch/2026-12-18/live-desk/wg-gate` (keep the gate data).
- [ ] **Step 6: Commit**

```bash
git add ros/scripts/desk_gate.py docs/validation/live_desk.md
git commit -m "gate 1 (record live_desk 3): fcs-webgui bd78d3b beside the MiniPOC loop, late steps without <a,b,c>, low/medium/high at 60 fps <x,y,z>, mean step +<d> ms, GPU +<m> MiB"
```

### Task 4: Moving surfaces and the cell of each loft face (core)

**Files:**
- Create: `src/hydrosandbox/export/surfaces.py`
- Modify: `src/hydrosandbox/export/__init__.py`, `docs/interface.md`
- Test: `tests/export/test_surfaces.py`

**Interfaces:**
- Consumes: `hs.export.scene(craft, mesh) -> Scene`, `pose(scene, angles) -> Poses`, `PartScene`, `FlapScene`, `Layout` (`ring_part`, `ring_strip`, `ring_flap`, `corners`, `normals`, `hinge_point`, `hinge_axis`).
- Produces (public, `hs.export.*`):
  - `@dataclass(frozen=True, eq=False) class MovingFaces: key: str; part: str; signal: str; tris: NDArray[int64]; quads: NDArray[int64]; hinge_a: NDArray[float64]; hinge_b: NDArray[float64]`. `tris` and `quads` index `PartScene.loft_tris` and `loft_quads` of the part `part`.
  - `moving_faces(scene: Scene) -> Mapping[str, MovingFaces]`, key `"<part>.flaps[<k>]"` (the key of `Poses.flaps`).
  - `surface_motion(scene: Scene, angles: Mapping[str, float]) -> Mapping[str, tuple[NDArray[float64], NDArray[float64]]]`: for each key, `R` (3, 3) and `p` (3,) in the frame of the part at zero joint angles: a point `x0` of the surface moves to `R @ x0 + p`. The same turn that `pose` applies to the rings (about `Layout.hinge_point`, `Layout.hinge_axis`, by the angle of the signal). `angles` follows the rules of `pose`.
  - `@dataclass(frozen=True, eq=False) class FaceCells: tri_strip: NDArray[int64]; tri_ring: NDArray[int64]; quad_strip: NDArray[int64]; quad_ring: NDArray[int64]` (indices in `Layout` order: strip in `0..S-1`, ring in `0..R-1`, -1 for none).
  - `face_cells(scene: Scene) -> Mapping[str, FaceCells]` by part name.

Rules (put each in the docstring):

- A face belongs to a flap when its centroid projects on the hinge line (`hinge_a` to `hinge_b`) between the two ends, and lies aft of the hinge line: the dot product of (centroid − nearest point of the hinge line) with the chord direction of the strip of the face is positive. The chord direction of a strip: from the leading-edge nodes to the trailing-edge nodes of its lattice rings. End faces (`PartScene.end_faces`, `end_quads`) never belong to a flap. For a moving panel: each face whose centroid projects between the two ends of its pivot line, end faces included.
- The cell of a face: the ring whose centre (mean of its four corners) is nearest to the centroid of the face, with the distance measured in the plane of the ring (the part of (centroid − centre) along the ring normal removed). The strip is `Layout.ring_strip` of that ring. An end face gets the strip of its nearest ring and ring −1. A pod: all −1.

- [ ] **Step 1: Write the failing tests** in `tests/export/test_surfaces.py`, on the MiniPOC and the SiFly craft files (`vessels/minipoc/minipoc.py`, `vessels/sifly/sifly.py`, loaded with `hs.load`, mesh with their solve):

```python
def test_surface_motion_turns_the_trailing_edge_as_pose_does():
    # for each key and angles {signal: 0.2} (rad): R @ te + p of FlapScene.trailing_edge
    # equals Poses.flaps[key].trailing_edge within 1e-12
def test_surface_motion_is_identity_at_zero():
def test_moving_faces_of_the_minipoc_flaps_are_aft_of_the_hinge():
    # every vertex of each face: projection inside [hinge_a, hinge_b] within one strip width,
    # and no face of moving_faces is in end_faces
def test_moving_faces_of_the_sifly_elevator_panels_cover_their_strips():
    # two panels; their faces are disjoint; together with the fixed faces they cover all faces
def test_face_cells_strip_of_each_ring_centre_face():
    # a face made at a ring centre (a synthetic check: the cell of the loft face nearest to each
    # ring centre is that ring), all rings of the MiniPOC
def test_face_cells_end_faces_have_no_ring():
def test_face_cells_of_a_pod_are_minus_one():
```

- [ ] **Step 2: Run** `pixi run pytest -q tests/export/test_surfaces.py`: FAIL (no module).
- [ ] **Step 3: Implement** in `surfaces.py`. `surface_motion` reuses the turn of `pose` (`FrameJoint(...).pose(value)`): move that code to one private function that both call, so the two cannot differ.
- [ ] **Step 4: Run** the new file and `tests/export/test_scene.py`: PASS. Run `pixi run pytest -q tests/test_import_boundary.py tests/test_guide.py tests/test_readme.py` and the interface summary check (`scripts/interface_summary.py` if a test calls it).
- [ ] **Step 5: Commit**

```bash
git add src/hydrosandbox/export/surfaces.py src/hydrosandbox/export/__init__.py src/hydrosandbox/export/scene.py docs/interface.md tests/export/test_surfaces.py
git commit -m "core: hs.export.moving_faces, surface_motion (the turn of pose, one function), face_cells (nearest ring in its plane); MiniPOC flaps and SiFly panels; <n> tests"
```

### Task 5: A display mesh in the craft file (D6)

**Files:**
- Modify: `src/hydrosandbox/definition/craft.py` (keyword `display`), a new record in the module that holds `Placement` users (choose by the pattern of `hs.Placement`, `src/hydrosandbox/placement.py`)
- Modify: `src/hydrosandbox/__init__.py`, `docs/write-a-craft.md`, `docs/interface.md`
- Modify: `vessels/minipoc/minipoc.py` (only if Step 4 finds the placement)
- Test: `tests/definition/test_display_mesh.py`

**Interfaces:**
- Produces: `hs.DisplayMesh(file: str | Path, placement: hs.Placement, frame: str = "body")`; `Craft.display: tuple[DisplayMesh, ...]` (default `()`). The path is relative to the calling file (the rule of the other file paths of a craft file). The file is not read by the core. It is not in `CraftIds.shape` or `CraftIds.mechanism`.

- [ ] **Step 1: Write the failing tests:** `test_display_mesh_path_is_from_the_calling_file`, `test_display_mesh_is_not_in_the_ids` (a craft with and without one has the same `ids`), `test_display_mesh_frame_must_exist` (an unknown frame raises `UnknownKeys` with the nearest name), `test_display_mesh_file_must_end_with_glb` (`InvalidDefinition`).
- [ ] **Step 2: Run:** FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: The MiniPOC hull.** The copy of the page has `static/models/minipoc.glb` (8.6 MB, origin at the stern: `CameraRig.svelte:12-17` of WG). Find its placement in HS body axes from the Gomboc project of the MiniPOC (paths in the memory note "Boat definition references": read-only) or from the loft of the craft. If a placement with a source is found: give it in `minipoc.py` with the source in a comment; the `.glb` goes to `vessels/minipoc/hull.glb`. If not: no display mesh for the MiniPOC; write the reason in the task report.
- [ ] **Step 5: Run** the new tests, `tests/vessels`, the baseline digests (`pixi run pytest -q tests -k "digest or baseline"`: no key moves; HARD STOP 3).
- [ ] **Step 6: Commit**

```bash
git commit -m "craft file: hs.DisplayMesh(file, placement, frame), display only, not in the ids; <MiniPOC hull placed from <source> | MiniPOC has none: <reason>>"
```

### Task 6: `PlantRun` gets the mesh id and the radar beams

**Files:**
- Modify: `ros/src/hs_interfaces/msg/PlantRun.msg`, `ros/src/hs_plant/hs_plant/convert.py` (`plant_run_msg`)
- Test: `ros/tests/test_convert.py`, `ros/tests/test_messages.py`

**Interfaces:**
- Produces: `PlantRun.mesh_id: string` (= `simulator.solve.mesh_id`); `PlantRun.radar_names: string[]`, `radar_beam_e_rad: float64[]`, `radar_beam_h_rad: float64[]` (the half-power beam widths of the footprint of each A121 model of the suite, in the order of `radar_names`; read `A121Model.footprint`: if it does not hold two widths, stop and report to the controller).

- [ ] **Step 1: Failing tests:** `test_plant_run_has_the_mesh_id_of_the_solve`, `test_plant_run_has_the_radar_beams` (SiFly run file: the A121 names and the two widths of each; MiniPOC: empty arrays).
- [ ] **Step 2: Run** `pixi run -e ros build-ros && pixi run -e ros pytest -q ros/tests/test_convert.py ros/tests/test_messages.py`: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run:** PASS.
- [ ] **Step 5: Commit** `git commit -m "PlantRun: mesh_id of the solve, radar names and half-power beam widths (E and H plane, rad)"`

### Task 7: The scene message and its builder (`hs_scene`, no rclpy in the builder)

**Files:**
- Create: `ros/src/hs_interfaces/msg/{CraftScene,SceneFrame,SceneMesh,SceneLattice,SceneControl,SceneRadar,ScenePropeller,SceneDisplay}.msg`; modify `ros/src/hs_interfaces/CMakeLists.txt`
- Create: `ros/src/hs_scene/` (ament_python: `package.xml`, `setup.py`, `setup.cfg`, `resource/hs_scene`, `hs_scene/__init__.py`, `hs_scene/build.py`, `hs_scene/thin.py`, `hs_scene/convert.py`)
- Move: `studio/server/hydrosandbox_studio/tap/thin.py` → `ros/src/hs_scene/hs_scene/thin.py` (with its test → `ros/tests/test_scene_thin.py`); the frame part of `tap/posing.py` goes into `build.py` (the water plane and `match` are not needed: delete with Task 13)
- Test: `ros/tests/test_scene_build.py`

**Interfaces:**
- Messages (all lengths in m, angles in rad, body FSD at zero angles):
  - `SceneFrame`: `string name`, `string parent`, `string kind` (`"body"`, `"joint"`, `"mount"`, `"surface"`), `float64[3] pivot`, `float64[3] axis`, `float64 lower_rad`, `float64 upper_rad`, `string signal` (the name in `/joint_states`; `""` for a frame that does not move).
  - `SceneMesh`: `string part`, `string kind` (`"foil"`, `"strut"`, `"pod"`), `string frame` (a `SceneFrame.name`), `float32[] points` (3n), `uint32[] triangles` (3m; each loft quad gives two triangles), `int32[] strip` (m), `int32[] ring` (m).
  - `SceneLattice`: `float32[] ring_corners` (12 R), `int32[] ring_strip` (R), `int32[] ring_part` (R), `string[] part_names`, `float32[] strip_points` (3 S).
  - `SceneControl`: `string control`, `string thing`, `string kind` (`"angle_rad"` or `"shaft_speed_revps"`).
  - `SceneRadar`: `string name`, `string frame`, `float64[3] point`, `float64[3] boresight`.
  - `ScenePropeller`: `string name`, `string frame`, `float64[3] centre`, `float64[3] axis`, `float64 radius_m`.
  - `SceneDisplay`: `string uri` (`file://` absolute path), `string frame`, `float64[16] matrix` (row-major, the placement in body FSD).
  - `CraftScene`: `builtin_interfaces/Time stamp`, `string craft_file`, `string craft_name`, `string shape_id`, `string mechanism_id`, `string mesh_id`, `SceneFrame[] frames`, `SceneMesh[] meshes`, `SceneLattice lattice`, `SceneControl[] controls`, `SceneRadar[] radars`, `ScenePropeller[] propellers`, `SceneDisplay[] displays`.
- `hs_scene.build`: `@dataclass class SceneData` (the same fields as `CraftScene`, numpy arrays); `build(craft_file: Path) -> SceneData` (`hs.load`, `hs.mesh(craft, solve)`, `hs.export.scene`, Task 4 functions; a moving surface is a frame of kind `"surface"` named by its key, parent the frame of its part, pivot `hinge_a`, axis the unit hinge axis, and its faces are a `SceneMesh` of its own with that frame; the fixed faces of the part keep the frame of the part); `frame_poses(data: SceneData, scene: hs.export.Scene, angles: Mapping[str, float]) -> dict[str, tuple[NDArray, NDArray]]` (each frame and each surface: `R`, `p` in body FSD relative to the body at zero angles; a surface composes the motion of its part frame with `surface_motion`).
- `hs_scene.convert`: `scene_msg(data: SceneData) -> CraftScene`; `transforms(poses, stamp) -> list[TransformStamped]` with `header.frame_id = "base_link_fsd"`, `child_frame_id = "hs/<name>"`.

- [ ] **Step 1: Failing tests** in `ros/tests/test_scene_build.py`:

```python
def test_build_minipoc_has_every_frame_and_each_flap_surface():
def test_build_sifly_has_the_two_elevator_panels_as_surfaces():
def test_build_triangle_cells_match_face_cells():      # strip and ring per triangle, quads split
def test_build_controls_map_control_to_thing_and_kind(): # SiFly: servo_p -> its thing, esc -> shaft_speed_revps
def test_frame_poses_equal_frame_motion_for_frames():   # within 1e-12
def test_frame_poses_of_a_surface_move_its_trailing_edge_as_pose():
def test_build_imports_no_warp_and_no_rclpy():           # in a fresh process: 'warp' and 'rclpy' not in sys.modules after build()
def test_scene_msg_round_trip_lengths():                 # points 3n, triangles 3m, strip m, ring m
```

- [ ] **Step 2: Run** `pixi run -e ros build-ros && pixi run -e ros pytest -q ros/tests/test_scene_build.py ros/tests/test_scene_thin.py`: FAIL.
- [ ] **Step 3: Implement.** If `hs.mesh` imports Warp (the test above fails on it), stop and report: the design says the node uses no GPU.
- [ ] **Step 4: Run:** PASS. `pixi run -e ros typecheck-ros`.
- [ ] **Step 5: Commit** `git commit -m "hs_scene: CraftScene and 7 part messages; build() from a craft file (frames, surfaces of flaps and panels, meshes with strip and ring per triangle, lattice, controls, radars, propellers, displays); thin.py moved from the tap; no warp, no rclpy in build"`

### Task 8: The scene node

**Files:**
- Create: `ros/src/hs_scene/hs_scene/scene_node.py`, `ros/src/hs_scene/launch/desk.launch.py`
- Test: `ros/tests/test_scene_node.py`
- Modify: `ros/README.md` (section "The scene node")

**Interfaces:**
- Consumes: Task 6 `PlantRun`; Task 7 `build`, `frame_poses`, `scene_msg`, `transforms`, `thin`.
- Produces: `ros2 run hs_scene scene --ros-args -p craft:=<file>` (node `hs_scene`), and `desk.launch.py` with arguments `craft`, `bridge_port` (default 8865, the WG default `url.ts:6`), `assets` (the allow list of file URIs for the bridge: the display meshes) that starts this node and `foxglove_bridge`.
  - Publishes `/fcs/scene` (reliable, transient local, depth 1) one time; `/tf_static` `base_link` → `base_link_fsd` (180 deg about x: FLU to FSD); `/tf` children `hs/<frame>` of `base_link_fsd` from each `/joint_states`, stamp of the joint state, at most one set each 20 ms of sim time (`thin.py`, "no source"); `/diagnostics` status name `hs_scene`.
  - Subscribes `/joint_states` (QoS of the plant publisher: read `plant_node.py`), `/fcs/plant/run` (reliable, transient local, depth 1).

- [ ] **Step 1: Failing tests** in `ros/tests/test_scene_node.py` (a fake plant in the test publishes `/joint_states` and `PlantRun`):

```python
def test_scene_is_latched_for_a_late_reader():
def test_tf_has_every_frame_and_surface_for_a_joint_state():
def test_tf_rate_is_thinned_to_20_ms_of_sim_time():        # 200 joint states per sim s -> at most 50 sets
def test_mesh_id_mismatch_gives_error_status():            # Review Focus 1: status level ERROR names both ids
def test_shape_or_mechanism_mismatch_gives_error_status():
def test_unknown_joint_names_warn_and_do_not_stop():       # Review Focus 2
def test_stamp_that_goes_back_restarts_the_thinning():     # a reset: the next joint state is published
```

- [ ] **Step 2: Run:** FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run:** PASS; `typecheck-ros`.
- [ ] **Step 5: Commit** `git commit -m "hs_scene node: /fcs/scene latched, /tf frames and surfaces under base_link_fsd from /joint_states (20 ms sim thinning), id check against PlantRun as diagnostics; desk.launch.py with foxglove_bridge on 8865"`

### Task 9: The copy of fcs-webgui in `desk/web`

**Files:**
- Create: `desk/web/**` (the tree of bd78d3b), `desk/web/README.md` (origin line: repository `fcs-webgui`, branch `controller-view`, commit bd78d3b, date of the copy)
- Modify: `pixi.toml` (feature `desk` and an environment `desk` in `[environments]`: `nodejs = "24.*"` as the feature `studio`; tasks `install-desk = "npm --prefix desk/web ci"`, `build-desk`, `test-desk = "npm --prefix desk/web test -- --run"`, `check-desk`, `lint-desk`), `.gitignore` (`desk/web/node_modules`, `desk/web/build`, `desk/web/.svelte-kit`)

Removals in the copy (design 6.5; inventory 1.2, 3.7, 4), each with what references it:
- `src/routes/api/params/`, `src/lib/stores/params-files.ts`, `src/lib/components/ParamFilesPanel.svelte`, `SaveParamsDialog.svelte`, `LoadParamsDialog.svelte`, the CANopen rows and card (`/fcs_canopen` in `telemetry.ts`, `AppSidebar.svelte`), `canopen_flash.py`, `bms-server.js`, `testserver.js`, `doc/*.rst`.
- The simulator card: `src/lib/stores/sim-params.ts` and its card.
- Dead: `StatCard.svelte`. Unused dependencies: `postprocessing`, `@mcap/core`, `yaml`, `@internationalized/date`.
- `scripts/sync-contract.mjs` (the fixtures stay as files, their test reads them as they are).
- `svelte-adapter-bun` → `@sveltejs/adapter-static` (the version that matches SvelteKit 2.49), `fallback: 'index.html'`; `bun.lock` deleted; `package-lock.json` kept and updated by `npm install` of the changed set only.

- [ ] **Step 1: Copy** `git -C /home/denis/chGit/fcs-webgui archive bd78d3b | tar -x -C desk/web`. Commit this alone: `git commit -m "desk/web: fcs-webgui controller-view bd78d3b as it is (origin line in README)"`.
- [ ] **Step 2: Baseline.** `pixi run -e desk install-desk`, `test-desk`, `check-desk`: write the counts (passed, failed, skipped, check errors) in the task report. These are the counts of the copy before any change.
- [ ] **Step 3: Remove** the list above, fix the imports that break, and `npm install` for the dependency changes.
- [ ] **Step 4: Run** `test-desk`, `check-desk`, `build-desk`: the test count goes down only by the tests of removed files (list them); 0 new failures; check errors not above the baseline; the build is static (`desk/web/build/index.html` exists).
- [ ] **Step 5: Commit** `git commit -m "desk/web: legacy out (CANopen and params files API, sim card, mock servers, dead parts, 4 deps), adapter-static; tests <n> passed (baseline <b>)"`

### Task 10: The vessel from `/fcs/scene` and `/tf`

**Files:**
- Delete: `desk/web/src/lib/vessel/description.ts`, `panels.ts`, `frames.ts` (URDF frames), their tests; the dependency `urdf-loader`
- Create: `desk/web/src/lib/vessel/scene.ts` (+ test), `desk/web/src/lib/vessel/tfTracker.ts` (+ test)
- Modify: `Robot.svelte`, `LinkOverlays.svelte`, `WingLoadFrames.svelte`, `VortexLayer.svelte`, `paint.ts`, `parts.ts`, `src/lib/sim/effects/wake/wake.ts`, `src/lib/sim/effects/emitters.ts`, `src/lib/sim/components/ViewerPanel.svelte`, `src/lib/sim/stores/poseTracker.ts`, `src/lib/sim/stores/servoTracker.ts`, `src/lib/components/BoatModel.svelte`, `src/lib/workspace/StatsPanel.svelte`, `src/lib/sim/components/CameraRig.svelte`

**Interfaces:**
- `scene.ts`: `export const SCENE_TOPIC = '/fcs/scene'`; `interface VesselModel { root: Group; links: Record<string, Object3D>; painted: PaintedMesh[]; bounds: Box3; scene: CraftSceneMsg }` — `links` keyed by frame name (the name in `SceneFrame.name`, so the old `robot.links[name]` callers change only the type); `PaintedMesh` keeps its fields with `joint` = the signal of the frame and `flap` = the frame kind is `"surface"`, and the geometry has a per-vertex `strip` and `ring` attribute (the place of the `panel` attribute of the sidecar). `buildVessel(msg: CraftSceneMsg, fetchAsset: (uri: string) => Promise<Uint8Array>): Promise<VesselModel>`; a store `vesselScene` with the state `{ vessel, error, building }` as `DescriptionState` had.
- `tfTracker.ts`: reads `/tf` children `hs/<frame>` of `base_link_fsd`, keeps a ring per frame and gives `matrixAt(frame: string, t: number): Matrix4 | null` with the same render delay and interpolation as `poseTracker.ts` (30 ms, `poseTracker.ts:22-30`); a stamp that goes back clears the rings (the rule of `poseTracker` for the body pose).
- The meshes are in body FSD; the vessel group is already body FSD (`coord.ts:1-20`), so no `FLU_TO_VESSEL` for them. The display meshes (`SceneDisplay`) load through `fetchAsset` with `GLTFLoader` (y up to the frame as `description.ts` does for a `.glb`) and the matrix of the message.

- [ ] **Step 1: Failing tests** (vitest):

```ts
// scene.test.ts
test('buildVessel makes one link per frame and per surface', ...)
test('a surface mesh hangs below its surface link', ...)
test('each triangle vertex carries the strip and ring of its triangle', ...)
test('a display mesh loads through fetchAsset with its matrix', ...)
test('the vessel builds when the scene comes after the connection', ...)   // Review Focus 4
test('a new scene with another shape id replaces the vessel', ...)
// tfTracker.test.ts
test('frames interpolate between two sets at the render delay', ...)
test('frames follow a stamp that goes back', ...)                          // Review Focus 3
test('a frame with no transform keeps its rest pose', ...)
```

- [ ] **Step 2: Run** `pixi run -e desk test-desk -- scene tfTracker`: FAIL.
- [ ] **Step 3: Implement**, then change each consumer from `URDFRobot` to `VesselModel` (`robot.links[...]` keeps working on `links`). `Robot.svelte` sets each link from `tfTracker` each frame (no `setJointValue`). The vortex layer and the wake read the frame `body` (the scene is FSD), not `base_link_fsd`. The attitude widget and the camera aim use `VesselModel.bounds` (not the fixed `minipoc.glb`, not the 0.5 m stern offset). The viewer texts: "Waiting for /fcs/scene…", "Building vessel…", "Vessel scene failed".
- [ ] **Step 4: Run** `test-desk`, `check-desk`: 0 new failures against Task 9; `urdf-loader` is not in `package.json`.
- [ ] **Step 5: Commit** `git commit -m "desk: vessel from /fcs/scene (frames, surfaces, strip and ring per vertex, display meshes) and /tf frames with the 30 ms render delay; URDF path, panels sidecars and urdf-loader deleted"`

### Task 11: HS names, plots and sidebar

**Files:**
- Modify: `desk/web/src/lib/vessel/vn300.ts`, `actuatorCommands.ts`, `src/lib/sim/stores/simReset.ts`, `src/lib/sim/effects/wake/wake.ts` (epoch), `src/lib/vessel/linkOverlays.ts` (range cones), `src/lib/sim/components/hud/tabs/SensorsTab.svelte`, `src/lib/stores/telemetry.ts`, `src/lib/stores/telemetryRows.ts`, `src/lib/stores/graph-config.ts`, `src/lib/components/AppSidebar.svelte`, `src/lib/vessel/nodeParams.ts`
- Create: `desk/web/src/lib/sim/components/hud/DiagnosticsPane.svelte` (+ test), its place in the dock layout (`src/lib/workspace/layout.ts`)

**Interfaces:**
- Topics read: `/fcs/sensors/<name>` (`hs_interfaces/Vn300Sample`, `RadarSample`: the type tells which), `/fcs/actuators/command` and `/fcs/actuators/state` (one `names`/`values` list; `SceneControl` gives thing and kind), `/fcs/plant/truth` (`epoch`), `/fcs/plant/run` (radar beams, Task 6), service `/fcs/plant/reset` (`std_srvs/srv/Trigger`), `/diagnostics` (`diagnostic_msgs/DiagnosticArray`).
- Plots: the row clock accepts a top-level `stamp` as it accepts `header.stamp` (`telemetry.ts:115`); a topic is subscribed only while a plot, a card or a layer uses one of its fields (the field list comes from the schema of the advertise message, no subscription); rows kept: the largest window (60 s, `plotView.ts` windows 10/30/60) times the row rate of the plant run (`1 / PlantRun.dt_s`), not the fixed 6000.
- Sidebar: the groups are the nodes of a list in `src/lib/config/nodes.ts` (`hs_scene` and the controller node names of HS; empty list allowed) whose parameters can be written; the `fcs_*_controller` rule, `fcs_waves`, the CANopen and the sim groups go.
- Default plots and stat cards: HS topics and fields.

- [ ] **Step 1: Failing tests:** `vn300 reads Vn300Sample from /fcs/sensors/<name>`, `actuator ticks pair command and state by thing through SceneControl`, `range cones take the beam of PlantRun`, `the row clock uses a top-level stamp`, `a topic is not subscribed until a plot uses it` (count subscribe calls on a fake client), `rows kept cover 60 s at the plant rate`, `the reset chip calls /fcs/plant/reset`, `the wake reset reads the epoch of /fcs/plant/truth`, `diagnostics pane lists each status with its level and values`, `the sidebar shows only the listed nodes`.
- [ ] **Step 2: Run:** FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `test-desk`, `check-desk`: PASS; 0 new failures.
- [ ] **Step 5: Commit** `git commit -m "desk: HS topic names (sensors, actuators by thing, truth epoch, plant reset), range cones from PlantRun beams, plots subscribe on use with 60 s of rows at the plant rate, diagnostics pane, sidebar by node list"`

### Task 12: `hs desk`

**Files:**
- Create: `studio/server/hydrosandbox_studio/desk.py` (serve `desk/web/build`, start and stop the children), `src/hydrosandbox/cli/desk.py`
- Move: the start, checks, child environment, process-group stop and log logic of `studio/server/hydrosandbox_studio/tap_start.py` into `desk.py` (the YAML quote of the craft path stays)
- Modify: `src/hydrosandbox/cli/__init__.py` (subcommand `desk`)
- Test: `studio/server/tests/test_desk.py`, `tests/test_cli.py`

**Interfaces:**
- `hs desk <craft file> [--port N] [--bridge-port 8865] [--no-open]`, run as `pixi run -e studio hs desk <file>`. It checks the craft file loads (`craft_fault`), checks that the bridge port is free, builds the page if `desk/web/build` is missing or older than `desk/web/src` (`pixi run -e desk build-desk`), starts `ros2 launch hs_scene desk.launch.py craft:=<abs> bridge_port:=<p> assets:=<display mesh uris>` in env `ros` as one new process group (the four checks of `tap_start` for pixi, manifest, env `ros`, built packages), serves the build on `--port` (0: a free port) at `127.0.0.1`, opens `http://127.0.0.1:<port>/?port=<bridge port>` unless `--no-open`, and at its end stops the group (SIGTERM, SIGKILL after 5 s, the rule of `tap_start`). It starts no router, no plant, no controller.

- [ ] **Step 1: Failing tests:** `test_bridge_port_in_use_gives_one_line_and_no_child` (Review Focus 5: exit 1, one line naming the port and `--bridge-port`, no process in a new group), `test_desk_command_line_quotes_the_craft_path` (a path with " #" and ": "), `test_desk_stops_the_group_at_its_end`, `test_desk_serves_index_with_the_bridge_port_in_the_url`, `test_desk_refuses_a_broken_craft_file_before_any_child`.
- [ ] **Step 2: Run:** FAIL.
- [ ] **Step 3: Implement.** Delete `tap_start.py` in Task 13, not here (its callers go there).
- [ ] **Step 4: Run** the new tests and `tests/test_cli.py`: PASS. One real start: router and MiniPOC loop by hand, `hs desk vessels/minipoc/minipoc.py --no-open`, then a headless Chrome screenshot of the served page after 15 s into `~/claude-scratch/2026-12-18/live-desk/shots/task12-minipoc.png`; look at it (Read) and say in the report what it shows (the craft, its pose, the plots).
- [ ] **Step 5: Commit** `git commit -m "hs desk <craft file>: one command serves desk/web and starts hs_scene and foxglove_bridge in env ros (start and stop rules of tap_start moved); port check; a real MiniPOC start shows the craft"`

### Task 13: Remove the studio live layer (D9, design 10.1)

**Files:** from `~/claude-scratch/2026-12-18/webgui-recon/gap.md` sections 5.2 and 5.3. Keep: `hs.export.frame_motion`, `outside`; `PlantRun`; the feature `studio-server` (env `ros` needs `websockets` for `test_bridge.py`); `docs/validation/studio_live.md` (a record); the measure scripts that Task 3 and Task 14 reuse (`page_gate.py` parts: if `desk_gate.py` copied what it needs, delete `tap_gate.py`, `page_gate.py`, `record_live_run.py`, `scripts/record_live_stream.py`).

Delete: `ros/src/hs_studio/`, `ros/tests/test_studio_tap.py`; `studio/server/hydrosandbox_studio/tap/` (what Task 7 did not move), `live.py`, `tap_start.py` and their tests and `tests/data/live/`; the live types and the `tap` role of `protocol.py`, `session.py`, `app.py`, `__main__.py`; `--live` of `hs studio`; in `studio/web`: `src/lib/live/`, `view/live_pose.ts`, `view/water.ts`, the frame groups of `view/craft.ts` (back to one group per part, as before 40db8a1d), the LIVE section of the tree and its rows, the dock and the strip of `Workbench.svelte`, the live types of `link/`, `src/lib/testing/live_minipoc/`, `e2e/live.spec.ts`, `scripts/live_gate.mjs`, `uplot`; the README section "The live desk" (replaced by a section "The live desk" that points to `hs desk`, written in Task 14), the `ros/README.md` tap section, the `docs/write-a-craft.md` reuse note.

**Interfaces:**
- Plan ruling: `PROTOCOL` becomes 7 in `protocol.py` and `protocol.ts`: the message set of 5, a new number so that no page of protocol 6 links. The recorded sessions (`src/lib/testing/small`, `minipoc`) are made again with their scripts.

- [ ] **Step 1: Delete and edit.** Use `git diff eb18b849 40db8a1d -- <shared file>` as the guide for each shared file of gap 5.3: take back the lines that the slice added for live, keep the rest.
- [ ] **Step 2: Run** `pixi run -e studio pytest -q studio/server/tests`, `npm --prefix studio/web test`, `npm --prefix studio/web run check`, `pixi run pytest -q tests/test_cli.py tests/test_cli_kept.py tests/test_guide.py tests/test_readme.py tests/export`, the e2e files that pinned the five sections (`e2e/panels.spec.ts`, `e2e/skeleton.spec.ts`: they pin four sections again). No `grep -rn "live_\|LiveState\|hs_studio\|tap_start" studio src ros` hit outside records and designs.
- [ ] **Step 3: Commit** `git commit -m "remove studio live layer (D9): tap, hs_studio, live.py, tap_start, --live, LIVE page layer, uplot, recorded stream; protocol 7 (message set of 5); kept frame_motion, outside, PlantRun, studio-server feature; <n> files, -<l> lines"`

### Task 14: Desk gate, record, README, design block "Built"

**Files:**
- Modify: `ros/scripts/desk_gate.py` (page = `hs desk` build), `docs/validation/live_desk.md` (sections 4 and 5), `README.md` (section "The live desk"), `ros/README.md`, `docs/superpowers/specs/2026-12-18-live-desk-design.md` (block 14 "Built")

- [ ] **Step 1: Gate 1 again on the copy** with the boat: three runs without, then low / medium / high at 60 fps, MiniPOC trim loop; then one SiFly run with the FS2 contract controller if the worktree `~/claude-scratch/2026-12-17/controller/fcs-sandbox2` (branch `hs3-contract`) is there (read only; as `sifly_loop_gate.py` starts it). Section 4: the same table form as section 3, and the difference to gate 1.
- [ ] **Step 2: Parity check, by hand, with screenshots** under `~/claude-scratch/2026-12-18/live-desk/shots/`: for each row of design section 8 with slice 1, one line in section 5: seen working / seen not working / not seen (with why). The MiniPOC flaps and rudder turn; the SiFly elevator panels turn; range cones on the SiFly; actuator ticks; plots of a VN-300 field; the diagnostics pane; the hull if Task 5 placed it; "Waiting for /fcs/scene" before the scene node starts.
- [ ] **Step 3: README** "The live desk": the three things to start (router, loop, `hs desk <craft file>`), what the person sees, the outside services that the viewer calls at run time (terrain, imagery, map tiles), the security words of the bridge (it listens on all interfaces of the machine unless set: give the parameter).
- [ ] **Step 4: Block "Built"** in the design: what is built, corrections of the design text (each also marked at its place with a dated note), the rulings of the run, stated limits, open points, and a marked place for the whole-tier counts that the controller fills.
- [ ] **Step 5: Commit** `git commit -m "gate 1 on the desk copy (record live_desk 4) <numbers>; parity check of slice 1 rows (5): <seen>/<total>; README live desk; design block Built"`
