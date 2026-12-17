# The live desk of the studio: watch and drive a running plant (APPROVED 2026-12-16)

Date: 2026-12-16. State: APPROVED by Denis 2026-12-16 ("yes"); plan of slice 1: `docs/superpowers/plans/2026-12-17-studio-live-slice1.md` (2026-12-17, waits for his review). Revised the same day with the decisions D7 and D8 of Denis
(section 2) and after a check of the text as a builder reads it. Nothing is built. No file of a
repository was changed to write it. The facts were read on `main` fd782a02 of hydrosandbox3 and on the branch
`controller-view` (d4365cf) of fcs-webgui with `git show` (the checkout of fcs-webgui has
uncommitted work of Denis: it was not touched). The recon report is
`~/claude-scratch/2026-12-16/next-recon/webgui-studio.md` ("the recon").

Words: "plant" is the ROS plant node of hydrosandbox3 (`ros/src/hs_plant`), later the real boat.
"Tap" is the new ROS node of the studio (section 6.2). "Live desk" is the part of the page that
this design adds. "My call" marks a call of the writer that Denis did not state himself, with its
reason. "No source" marks a number with no origin.

## 1. Intent and the reason

Denis wants one place to define a craft, check it, and then watch and drive it while it flies.
Today the second half is in fcs-webgui `controller-view` (the simulator desk of fcs-sandbox2),
beside the studio, with its own stack, its own dock and its own copy of the kinematics. The
plant of hydrosandbox3 runs (ROS node design, `main` 2026-12-16), but nothing shows it except
`ros2 topic echo`.

The studio is inspired by an IDE, not by a CAD program (Denis, 2026-12-05). In IDE words, the
live desk is the debug session of the craft:

| IDE | Live desk |
|---|---|
| the debug target | the plant (a process outside the studio) |
| continue, pause, step, restart | resume, pause, step N plant steps, reset |
| the problems list | the diagnostics of the plant and of the M7 stand-in |
| watch expressions | plot cards of channels |
| the editor at the current line | the 3-D view of the craft at the current step |

The studio does not run the simulation. It watches a plant that runs in its own processes and
sends it the commands that the plant offers (reset, pause, step).

## 2. Decisions of Denis (2026-12-16), binding

- Q7. The model is the simulator desk of fcs-webgui (branch `controller-view`), not the boat
  admin of `main`. First: the live 3-D pose, plots of any topic, diagnostics, reset and pause.
  "don't worry about license, just copy the code": a copy of fcs-webgui source files into
  hydrosandbox3 is allowed and wanted where it saves work (section 10 decides file by file).
- Q8. The rule "a viewer only; no trim or flight in the studio" is lifted for WATCHING and
  DRIVING a running plant. The studio server joins ROS as a node and thins the data for the page.
  The studio still never runs the simulation itself.

Decisions of Denis on this draft (2026-12-16, "yes"):

- D7. The tap is a separate process; the studio server imports no ROS. `hs studio --live` starts
  the tap for the person, so the studio side stays ONE command (6.4). This closes open point 1
  and call 1 of section 17.
- D8. The sky, water, spray and terrain rendering of fcs-webgui stays out of the first slice. The
  decision comes later (open point 17 gives what it would cost).

Facts of the two sister designs of 2026-12-16 (for the later slices; this design does not design
them):

- The controller design adds a latched setpoint topic `/fcs/controller/setpoint`
  (`hs_interfaces/TrackingSetpoint`: height, turn rate, surge speed). The slice "parameters and
  setpoints" (slice 3) publishes on it.
- The contract state (`MpcState.x`) has 19 entries for the SiFly.
- The SiFly craft has an elevator whose two panels turn as a boundary condition only: the drawn
  loft may not turn. It is the same limit as the flaps of slice 1 (8.3).

Earlier words that still hold: the studio is inspired by an IDE, not a CAD program; the 3-D view
fills the window and the cards float over it; shadcn-svelte and Tailwind for the controls;
`runed` first for a process with states (piece-tabs design, decision 4).

## 3. What this design replaces, and what still holds

### 3.1 Replaced or changed (quoted from the files)

| File:line | Text today | After this design |
|---|---|---|
| `docs/superpowers/specs/2026-11-28-studio-principles.md:148` | "Non-goals (not now): to run and show simulations (results, loads, wake)" | Lifted in part: the studio SHOWS a simulation that a plant runs and DRIVES it with the services of the plant. "to run" stays a non-goal: the studio starts no plant and builds no simulator. "loads, wake" stay out (no topic gives them). |
| `docs/superpowers/specs/2026-12-01-craft-in-python-design.md:51-52` | "Python is the definition; the studio is a viewer with parameters. No YAML authoring, no format 2, no editor in the page." | Extended: "the studio is a viewer with parameters and a live desk". The rest stays. |
| `docs/superpowers/specs/2026-12-01-craft-in-python-design.md:98` | "A trim or a flight in the studio. The studio lists the kept results and their state." | Replaced by: "A trim or a flight that the studio itself runs. The studio watches and drives a plant that runs outside it (live design 2026-12-16)." |
| `docs/superpowers/specs/2026-12-15-ros-node-design.md:77` | non-goal "fcs-webgui in the studio, and the rich view topics (panels, vortices, loads)" | This design is the first half of that project. The rich view topics stay a non-goal. |
| `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md:72` | "The content of Trim and of Fly. Their place is kept (section 6); each gets its own design." | This design gives the live part of Fly. A Fly that the studio runs stays out. |
| same file, `:173-175` | foot centre: "the dock of plots when a run is selected (a later design)" | Used: the time strip and the plot cards (section 8.3). |
| same file, `:210` | "SIMULATIONS not shown until the design of Trim gives it content" | The craft-in-python design replaced it by SOLVE and RESULTS; this design adds the section LIVE (8.1). |
| same file, `:432` | "live plots, `uplot`, 1.6.32, with Fly" | Added now, at 1.6.32 (the version of fcs-webgui `controller-view` and of that table). |
| `docs/superpowers/specs/2026-11-30-studio-piece-tabs-design.md:34-40` | `runed` "first" for a process with states | Applied: the first import of `runed` in `studio/web/src` (8.5). |

### 3.2 Still holds (and how this design keeps it)

- **P3, the core computes, the page shows** (`2026-11-28-studio-principles.md:54-59`, "Forbids:
  a second loft, a second mirror rule or a second kinematics in the page"). The tap poses the
  frames of the craft with the core (`FrameTree.motion`) and sends one rotation and one position
  for each frame. The page applies these matrices to the parts of each frame. The page has no
  joint rule, no URDF and no sea formula.
- **P8, the craft moves as the simulator moves it** (`:91-95`): the frame tree of the core.
- **P9, the checks are always in view; an old picture is marked** (`:97-100`): a stale or lost
  live link is a state with its mark (8.2).
- **P12, each action has a text form** (`:111-116`): each command of the desk is a `ros2 service
  call` of the plant (8.4 lists them).
- **P13, the numbers of the files** (`:118-122`): the tap sends body axes (x forward, y starboard,
  z down) and world NED, as the plant topics. The ROS `/tf` (ENU, FLU) is not read for numbers.
- **P14, the page can be wrapped; no part needs a public network** (`:124-127`): no terrain
  tile, no Google 3-D tile, no online map. The whole terrain code of fcs-webgui is left out.
- **Non-goal "a remote server"** (`:149-150`): kept. The studio server binds 127.0.0.1 only
  (section 11).
- **"One GPU for the simulator, the page and the desktop. The studio holds no simulator in
  memory"** (`:166-167`): kept. The tap holds the craft only (no simulator, no GPU).
- **"The studio writes one file only: the values of the parameters"**
  (`2026-12-01-craft-in-python-design.md:90-91`): kept. A live command writes no file.
- **Workbench ruling "not a route of `fcs-webgui`"** (`2026-11-28-studio-workbench-design.md:135-140`):
  kept. Files are copied into the structure of the studio page, not as a route or a second app.
- **Redesign decision 7** (`2026-11-29-studio-page-redesign-design.md:48`): shadcn-svelte and
  Tailwind for controls; `@svgrid/grid` only for a CSV table. The svgrid dock of fcs-webgui is
  left out.
- **Redesign anti-goals** (`:81-87`): no rule of the core twice in the page; no mode switch (the
  live desk is not a mode: it appears when a tap links, 8.1); "A control that does nothing yet"
  is not shown (a command shows only when the plant offers its service, 8.4).

## 4. Goals, non-goals, anti-goals

Goals:

1. G1. With the closed loop of the plant running (`loop.launch.py`, MiniPOC run file), the
   craft in the 3-D view of the studio moves at its live pose, by the frame tree of the core.
2. G2. The person pauses, steps and resets the plant from the page, and sees the reply.
3. G3. The diagnostics of the plant and of the M7 stand-in are a list in the tree, each with
   its level and its values.
4. G4. Plot cards of channels, first a fixed Flight card, then any field of any topic.
5. G5. The page always says the state of the link: no tap, no plant, waiting, running, paused,
   faulted, stale (8.2). A stale view is marked.
6. G6. The same desk can later watch the real boat from a PC that joins the zenoh router of the
   boat (section 9), with no second page.

Non-goals (other slices or other designs):

- Parameters and setpoints of a controller (no controller node of hs3 has them; slice 3 waits
  for the controller design).
- The Controller and Inspector panes of fcs-webgui (they need the fcs-apps controller node).
- The rich view topics (panels, vortices, loads, forces by part), the wake and the spray.
- Sky, clouds, terrain, underwater rendering, FFT water (D8: out of the first slice; a later
  decision, open point 17).
- Record and replay (slice 5).
- Any command to the real boat.
- A plant started by the studio. `hs studio --live` starts the tap only (D7), never a plant, a
  zenoh router or a controller.

Anti-goals (a failure even when it works):

- A pose of a part that the page computes from joint angles (second kinematics, P3).
- A number on the screen in ROS display axes (ENU, FLU) or as roll, pitch, yaw that the page
  computes from a quaternion (P13, P3).
- A live view that is old with no mark (P9).
- A studio process that builds a simulator, loads a run file, or holds GPU memory.
- A slow page that slows the plant.
- A second store of values beside the files (the `/api/params` files of fcs-webgui; P1).
- Two state styles in the page (`svelte/store` stores beside rune classes).

## 5. What exists (facts that shape the design)

The recon gives each fact with its file and line. The facts that decide this design:

- **The studio server process imports no core and no numpy**; the worker process loads the craft
  and makes each message, with an address-space limit (default 8 GB) and no GPU
  (`studio/server/hydrosandbox_studio/worker.py:1-45`, craft-in-python design, results of stage
  5). One server serves one craft file; it binds 127.0.0.1
  (`studio/server/hydrosandbox_studio/__main__.py`, `HOST`). Protocol 5, JSON text frames, then
  one binary frame per array; array dtypes `f4` and `u4` only (`studio/web/src/lib/link/protocol.ts:17`).
- **The import boundary**: `tests/test_import_boundary.py:92` allows no forbidden name in
  `studio/server` (rclpy is forbidden), and `:96` allows `rclpy` in `ros/` only.
- **Environments**: `studio = ["studio"]` (default feature plus nodejs 24 and the PyPI packages
  starlette 1.10, uvicorn 0.55, websockets 17.4, httpx2, the editable `hydrosandbox-studio`) and
  `ros = ["ros"]` (default feature plus robostack-lyrical) (`pixi.toml:142-171` the feature `studio`, `:173-218` the feature `ros`, `:220-225` `[environments]`).
  `pixi.lock` (read, not solved): the `ros` environment has python 3.14.11, `ros2-rosidl-runtime-py`
  0.15.2 (line 724; the generic decode of a topic needs it), `ros-lyrical-rclpy` 10, and no
  starlette, uvicorn or websockets. The `studio` environment has python 3.14.10 and websockets
  17.4 as a cp314 wheel. The `ros` environment is not installed in this checkout
  (`.pixi/envs/` has no `ros` folder).
- **The page needs nodejs only to build and test**; the server serves the built files
  (`studio/server/hydrosandbox_studio/app.py:69-74`, `page_folder`). So a process that only
  talks to the server needs no nodejs.
- **The core poses frames without a mesh**: `frame_tree_of(craft)`
  (`src/hydrosandbox/definition/craft.py:599`) and `FrameTree.motion(frame, angles)`
  (`src/hydrosandbox/definition/frames.py:269`). `hs.export.pose(scene, angles)`
  (`src/hydrosandbox/export/scene.py:683`) takes a `Scene` (with the mesh layout) only; it turns
  the lattice rings of a flap, not the drawn loft. The studio draws a `ShapeScene`.
- **Roll and pitch by the core**: `hydrosandbox.sim.body.roll_pitch(q)` (`src/hydrosandbox/sim/body.py:266`,
  zyx Euler, `fossen2011` Eq. 2.18).
- **A run file builds a simulator**: each node that loads it makes its own simulator and trim
  (776 MiB of GPU for each process, `HS_STORE` needed; `ros/README.md`, "The closed loop"). So
  the studio must not read the sea or any value from the run file.
- **What the plant publishes** (`ros/src/hs_plant/hs_plant/plant_node.py:150-165`, `ros/README.md`):
  `/clock`, `/fcs/sensors/<name>` (A121 380 Hz and VN-300 400 Hz best effort depth 1), 
  `/fcs/plant/truth` and `/fcs/actuators/state` (each 5 ms step, reliable depth 10),
  `/diagnostics` (at most 10 messages/s, 1 Hz repeat), `/tf` (`map` ENU to `base_link` FLU
  only), `/joint_states` (angles by thing name). Services `/fcs/plant/reset` (Trigger),
  `/fcs/plant/pause` (SetBool), `/fcs/plant/step` (`hs_interfaces/Step`, only while paused, at
  most 2000 steps, `MAX_STEPS_PER_CALL`). In lockstep the plant sends the steps of one controller
  period at once.
- **What the plant does NOT publish**: no `/robot_description`, no paused state (`_paused` is
  only in the node, `plant_node.py:167, 296-301`), no identity of its craft, no active sea
  (`/fcs/sea` is an input, transient local).
- **The plant note in lockstep** "waits for the answer of step N" appears and clears two times
  for each controller period (`ros/README.md`, "The plant node").
- **The zenoh router** listens on TCP 7447 of each network interface by default
  (`ros/README.md`, "The zenoh router").
- **The origin rule**: a websocket with no `Origin` header passes (a script, a test client);
  else the origin must be 127.0.0.1 or localhost on the same port
  (`studio/server/hydrosandbox_studio/app.py:200-222`).
- **`runed` 0.35.1** is a direct dependency of the page and no file of `studio/web/src` imports
  it (the recon, grep).

### 5.1 Constraints

- The studio server runs in the environment `studio`; the ROS nodes run in `ros`; no
  environment holds both today (6.2 decides).
- `src/hydrosandbox` imports no ROS (ROS node design, anti-goal). `studio/server` imports no
  `rclpy` (`tests/test_import_boundary.py:92`). The server process imports no core and no numpy.
- The studio builds no simulator, loads no run file and holds no GPU memory (one GPU, 16 GB,
  for the plant loop at 2.3 GB, the page, the desktop and the other sessions).
- The studio must not slow the plant: its step is about 3 ms of a 5 ms period, and real time
  with a sea is already not met (ROS node goal 4).
- The server binds 127.0.0.1 only.
- The protocol has one version at a time; a refactor deletes the old surface in the same
  commit (no shim).
- Each number has its origin or "no source". Text in ASD-STE100 style. Commits: one line.
- The page tiers: no whole tier per task; one whole run on the final tree.

## 6. The live data path

### 6.1 Approaches

**(b1) `foxglove_bridge` beside the plant; the page reads it and decodes CDR.** This is what
fcs-webgui does today.

- For: the least change to copied code (`ros-connection.ts`, `topics.ts`, the stores); "plot any
  topic" is free; the same page reads any bridge (the FCS computer image of the MiniPOC runs one
  on 8765).
- Against: a fourth ROS process and a new package (`ros-lyrical-foxglove-bridge`, not in the `ros`
  feature; its reach of the zenoh router is not tried). The page must pose the parts from
  `/joint_states` (a second kinematics, P3) or the plant must publish a `/tf` of each frame. The
  page gets ENU and FLU from `/tf` (P13) and full-rate data (200 to 400 Hz) that it must thin.
  A second link and a second origin rule beside `/ws`. The i.MX95 board of the SiFly has no
  bridge in its design text (recon section 2).
- Not chosen. Q8 says that the studio server joins ROS.

**(b2) The studio joins ROS as a node, thins the data and sends posed parts and samples on its
own websocket (protocol 6).**

- For: P3 (the core poses), P13 (the node converts to body axes and NED), one link and one
  origin rule, one stack in the page. The thinning is in one place. The page shows only what
  the protocol names.
- Against: the copied widgets need a new data layer (rune classes on the studio session, not
  Foxglove stores). "Plot any topic" needs a generic decode in Python.

**(mix A) b2 for pose, state and commands, and `foxglove_bridge` for "plot any topic".** Two
links, the costs of both, and ENU numbers come back in the plots. Not chosen.

**(mix B) b2 for all, with a generic topic tap in the same node** (`rosidl_runtime_py` decodes
any topic by its type name; the node flattens it with the rules of fcs-webgui `flatten.ts`).
**Chosen** (my call: it meets Q8, P3 and P13, and it keeps one link; the generic tap is the
"plot any topic" of Q7).

### 6.2 Where rclpy runs, and the environment

Three ways were asked:

1. **One environment that holds both features** (`live = ["ros", "studio"]`). The whole studio
   (server and worker) then runs on the versions of `ros` (Warp 1.20.1, rhino3dm 9.2.0 against
   1.19.0 and 8.35.0 of the default environment, `ros/README.md`, the table of the environment).
   The worker reads references with rhino3dm, and the key of a kept trim holds the Warp version:
   the RESULTS of one craft would then differ between `hs studio` in `studio` and in `live`.
   nodejs 24 joins a robostack solve for no need (the server does not need nodejs).
2. **`hs studio --live` in `ros`, with the studio dependencies added to `ros`.** The same version
   facts as 1. And a second server for one craft file (the registry keeps one server per craft
   file), or a running server must change its mode: against the anti-goal "a mode switch".
3. **A bridge process: the tap.** **Chosen** (Denis, D7, 2026-12-16: the studio stays one
   program in one environment; the ROS part is one more process; the seam is the websocket that
   already exists, so the server tests need no ROS).

How the tap meets Q8 ("the studio server joins ROS as a node"): the tap is a process of the
studio package (`hydrosandbox_studio.tap`, with a thin rclpy shell under `ros/`), linked to the
server alone, as the worker is a process of the studio that holds the core. The server process
itself does not import rclpy, as it does not import the core today (D7).

`hs studio --live` starts the tap (6.4), so the person starts three things: the zenoh router,
the loop and the studio, in any order. The loop gets no tap argument (one way to start a tap
from the studio side; a second tap is refused, 11).

The tap:

- is a ROS node `hs_studio_tap` in a new `ament_python` package `ros/src/hs_studio` (entry
  point `tap`), run in the environment `ros`. Its parameters:
  - `craft` (text, necessary): the craft file. It names the studio server that the tap links to.
  - `port` (integer, default 0): the port of the studio server. 0: find the server of `craft` in
    the registry (`registry.find`, as the language server does).
  - `follow` (bool, default false): end the tap when its server ends (6.4).
  - `record` (text, default empty): a folder where the tap writes each message that it sends
    (13).
- connects to `ws://127.0.0.1:<port>/ws` and sends `open` with the role `tap` (12.1). With no
  server, it waits and looks again each 1 s (no source), with one log line. When the link drops,
  it looks again (with `follow`, it ends; 6.4). The ROS side keeps running.
- logs `sys.prefix` at start and ends with exit code 2 and one line when the prefix is not the
  folder of the environment `ros` (a check of 6.4, where the child environment is made).
- loads the craft file with the core, with the same call as the worker, `hs.load(file)`
  (`maker.py:465`; with no `params` the core takes the set in use of the params file,
  `src/hydrosandbox/project/load.py:180-186`), for the frame tree only. It builds no simulator, loads no run
  file, and imports no module of `hydrosandbox.solver.device` (a test checks it, section 12).
  It loads the craft again when the `craft.code` or the `params` digest of the server changes.
  A probe of 2026-12-16 (default environment, `python -B`, read only): `hs.load` of
  `vessels/minipoc/minipoc.py` needs no `HS_STORE`. Not checked: the load in the environment
  `ros` (other versions of Warp and rhino3dm; the frame tree reads neither). A risk that stays:
  the tap runs the code of the craft file with no memory and no time limit, unlike the worker
  (8 GB of address space, 10 s). It runs only a code digest that the worker loaded first (it
  waits for the `craft` message), so a craft file that hangs is seen in the studio first.
- puts its ROS-free logic in the studio package, so that the server tests and the tap tests
  need no ROS: `studio/server/hydrosandbox_studio/tap/` (`state.py`: the link states of 8.2;
  `thin.py`: 6.3; `flatten.py`: slice 2; `posing.py`: the frames, the water plane, roll and
  pitch, the match; `link.py`: the websocket client, the registry look, `follow`; `core.py`: the
  class `Tap`, which takes plain records (dicts in the form of `message_to_ordereddict`) and
  gives protocol messages, and `PlantSource`). Only `ros/src/hs_studio/hs_studio/tap_node.py`
  imports `rclpy`: it makes the subscriptions and the service clients, turns each message into
  a plain record, and calls `Tap`. The server process never imports `hydrosandbox_studio.tap`
  (it imports the core); a test checks it as it checks the worker today.

The server side is two new modules of the studio package, standard library only:
`studio/server/hydrosandbox_studio/live.py` (the checks of the tap messages, the hold of 12.5,
the relay of commands and replies, the LIVE rows of 8.1) and
`studio/server/hydrosandbox_studio/tap_start.py` (the start and the stop of the tap, 6.4).

The core gets one public function (my call; the tap needs it in slice 1):
`hs.export.frame_motion(craft: Craft, angles: Mapping[str, float]) -> Mapping[str, tuple[NDArray,
NDArray]]`: for each frame by `Frame.name`, the rotation (3, 3) and the position (3,) of
`FrameTree.motion`, with the angle rules of `pose` (a name is `"<thing>.angle"`; a missing name
is 0; an unknown name raises `UnknownKeys`). `hs.export.pose` and `hs.export.mass_totals` call it
in the same commit, so one function gives the frames (no second copy of the loop of
`scene.py:712-716`). The frame names are those of the `scene` message: `ScenePart.frame`,
`Propeller.frame`, `SceneRadar.frame`, `ScenePointMass.frame` are `str(frame)`, which is
`Frame.name` (`src/hydrosandbox/handles.py:48-49`).

The environment change (my call):

- Split the feature `studio`: a new feature `studio-server` holds the PyPI packages of the
  server (starlette, uvicorn, websockets, the editable `hydrosandbox-studio`); the feature
  `studio` keeps nodejs 24, httpx2 (the test client) and the tasks.
- `[environments]`: `studio = ["studio", "studio-server"]`, `ros = ["ros", "studio-server"]`.
  So `ros` gets the server package (for `protocol.py`, `registry.py` and `tap/`) and its pure
  Python dependencies; it gets no nodejs. No environment changes for a person who runs
  `hs studio`.
- `tests/test_import_boundary.py`: `studio/server` still forbids `rclpy`; `ros/` allows it.

What I could not check without a solve (a solve writes `pixi.lock`, and this draft writes no
repository file): that starlette 1.10, uvicorn 0.55, websockets 17.4 and anyio solve beside the
robostack-lyrical packages on python 3.14.11; that the websockets cp314 wheel installs there;
that `ros2-rosidl-runtime-py` gives `get_message` and `message_to_ordereddict` with this rclpy;
and the size of the `ros` environment after the change. The import of `hs_interfaces` in the
tap needs the colcon overlay (`.cache/ros/install/setup.bash`), as the plant node: `build-ros`
first (`ros/README.md`, "Build and test").

### 6.3 Thinning and rates

The tap reads the plant with best-effort subscriptions (depth 100 for the 200 Hz topics, 1000
for the sensors; no source), `/diagnostics` as reliable with depth 10 (at most 10 messages per
second of each node, so a lost fault message is worse than the load), and the latched topics as
reliable and transient local. My call: a
best-effort reader never makes a reliable publisher wait, so the tap cannot slow the plant. The
cost: a sample can be lost; the tap counts lost steps from the `step` field of `PlantTruth` and
sends the count (`lost`). Whether a reliable reader would slow the plant under `rmw_zenoh` is not
measured (open point 8).

The tap thins by SIM time, not by arrival, because in lockstep one controller period arrives at
once.

| Data | Rate of the plant | What the tap sends to the server |
|---|---|---|
| pose (`/fcs/plant/truth` + `/fcs/actuators/state`) | 200 Hz (5 ms step) | `live_pose`: the newest record when 20 ms of sim time AND 20 ms of wall time have passed since the last one, so at most 50 Hz. No source; 20 ms is one controller period of the default run (`Run.controller_period_s`, ruling P18). |
| plot channels (any field) | 200 Hz; A121 about 380 Hz; VN-300 400 Hz | each sample, in batches each 100 ms of wall time (10 Hz; no source). At most 4000 samples per channel per batch (1 s of a 400 Hz sensor in 0.1 s, so up to 10 times real time; no source); above, each k-th sample with `thinned_by: k` and the card says "thinned x k". |
| `/diagnostics` | at most 10/s for each node, 1 Hz repeat | each change of a status, as it comes |
| `/fcs/plant/run` (new, 7.1) | latched, on change | on change |
| topic list (slice 2) | | each 2 s (no source) |

The page draws the newest pose at each animation frame. No interpolation in slice 1 (my call:
the fcs-webgui pose buffer adds a 30 ms delay, `src/lib/sim/stores/poseTracker.ts:24-31`; measure
the judder first, open point 2).

Bandwidth on the loopback, estimated: a pose of 32 frames is 32 x 12 x 4 = 1.5 kB of arrays
plus about 1 kB of JSON, at 50 Hz: about 125 kB/s. The Flight card: 4 channels x 200 Hz x 12 B
(f8 time, f4 value) = 9.6 kB/s.

### 6.4 `hs studio --live`: one command starts the tap (D7)

`hs studio --live <craft.py>` runs in the environment `studio`, as `hs studio` does. It opens the
studio of the craft file and starts the tap of that studio in the environment `ros`. It starts
no plant and no zenoh router.

The changes:

- `src/hydrosandbox/cli/__init__.py:338-345` (the parser of `hs studio`): the flag `--live`.
  `src/hydrosandbox/cli/studio.py` passes it to the server (`python -m hydrosandbox_studio <craft>
  --live`). `--live` does not make a server of its own: the reuse rule of `__main__.py:115-118`
  does not change.
- `studio/server/hydrosandbox_studio/__main__.py`: the flag `--live`. With a new server, the
  server starts the tap after it listens and after it writes its registry entry, with
  `port:=<its port>`. With a server that runs already (the reuse path, which prints one line and
  ends), `__main__` starts the tap with the port of that server, then ends as today. In the two
  paths the tap gets `follow:=true`.

The start (`tap_start.py`, standard library only). The checks first, in this order; each takes
less than 1 s, and none installs or solves:

| Check | When it fails: the line in the terminal, and the note of `live_link` (state `no tap`) |
|---|---|
| `pixi` is found: the variable `PIXI_EXE` (pixi sets it in `pixi run`; seen with pixi 0.81.0), else `shutil.which("pixi")` | "hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>" |
| the manifest: the variable `PIXI_PROJECT_MANIFEST`, else `pixi.toml` of the repository of the package (`Path(__file__).resolve().parents[3]`, as `app.page_folder` finds `studio/web`) is a file | "hs studio --live: the pixi manifest is not found at <path>" |
| the environment `ros` is installed: the folder `<root>/.pixi/envs/ros` exists | "hs studio --live: the environment ros is not installed. Run: pixi install -e ros, then pixi run -e ros build-ros, then start the studio again." |
| the ROS packages are built: the folder `<root>/.cache/ros/install/hs_studio` exists (`build-ros` writes `.cache/ros/install`) | "hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then start the studio again." |

When a check fails, the studio still opens and works with no live desk (my call: the craft view
must not depend on ROS); the exit code of `hs studio` does not change.

The child process (when the checks pass):

```
<pixi> run --manifest-path <manifest> --frozen --no-install -e ros \
    ros2 run hs_studio tap --ros-args -p craft:=<absolute craft file> -p port:=<port> -p follow:=true
```

- `--frozen --no-install` (flags of pixi 0.81.0, read in `pixi run --help`): the start never
  changes `pixi.lock` and never installs; the checks above give the remedy instead.
  `pixi run -e ros` sources the colcon overlay (`[feature.ros.activation]`), which `ros2 run`
  needs.
- The environment of the child: the environment of the server without the variables that pixi
  set for `studio` (`CONDA_PREFIX`, `PIXI_ENVIRONMENT_NAME`, `PIXI_PROMPT`, `PIXI_IN_SHELL`,
  `PYTHONPATH`, `PYTHONHOME`, `VIRTUAL_ENV`) and without the `PATH` entries under
  `.pixi/envs/studio`. Not tried: a `pixi run` started from a process of another pixi
  environment. The `sys.prefix` check of the tap (6.2) finds a leak at once. `pixi run
  --clean-env` exists too; which variables it keeps (for example `HOME`, `XDG_RUNTIME_DIR`) is not
  checked, so the design does not use it.
- The child is the leader of a new process group (`start_new_session=True`), so a stop reaches
  `pixi`, `ros2 run` and the Python of the tap.
- Its output goes to the file `tap-<pid of the server>.log` in the run folder of the registry
  (mode 0700; `registry.py`, "The run folder"). The terminal gets one line: "hs studio: the tap
  starts (log: <path>)".
- With a new server, the server watches the child: when the child ends before the server, the
  server sends `live_link` `no tap` with the note "the tap ended (exit code N): <last line of its
  log>". It does not start it again (no start loop, as the worker rule).

The stop:

1. At the end of a server that started the tap: SIGTERM to the process group of the tap, then
   SIGKILL after 5 s (`STOP_S` of the worker, `worker.py:84`). It runs at the same time as the
   stop of the worker, so the end of the server stays inside `END_WAIT_S` (20 s) of `hs studio`.
2. `follow:=true`: when the link to the server drops and no connect to the same port works for
   5 s (no source), the tap ends with exit code 0. This covers a server that is killed, and a tap
   that the reuse path started (the server does not own it).

What the person sees:

- With no `--live` and no tap: LIVE shows "No link to a plant" and the panel says "No tap.
  Start the studio with hs studio --live <craft file>, or start the tap by hand:" with the
  manual command below.
- During the start (up to the `open` of the tap): LIVE shows "No link to a plant" and the panel
  says "The tap starts (log: <path>)".
- The tap is linked and no plant runs (state `no plant`): LIVE shows "Waits for a plant". The
  Plant panel says "The tap is linked. No plant is on the ROS graph. Start the zenoh router and
  the loop:" with the two commands of `ros/README.md`:
  `pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd` and
  `pixi run -e ros ros2 launch hs_plant loop.launch.py run:=<run file>`. The time strip is not
  shown. When the plant comes, the state changes with no action of the person.
- A failed check or a tap that ended: the line of the table above, in the panel, with the
  command to copy.

The manual way (a plant on another machine later, or a tap of its own): the person starts the
tap alone, with no `follow`:

```
pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file>
```

It finds the studio of the craft file in the registry, waits for it when none runs, and links
again after a restart of the studio. For a zenoh router on another machine, the person sets
`ZENOH_CONFIG_OVERRIDE='connect/endpoints=["tcp/<host>:7447"]'` before the command (the form of
`ros/tests/conftest.py:65`). Not tried with another machine. A second tap of the same studio is
refused (11) and ends with exit code 0 and one log line.

## 7. What the plant must add

### 7.1 Slice 1: `/fcs/plant/run`, the identity and the pause state

A new message `hs_interfaces/PlantRun`, on the topic `/fcs/plant/run`, reliable, depth 1,
transient local. The plant publishes it at the end of its start, after each reset and after each change of
the pause (it has no per-step cost):

```
string run_file                 # the absolute path of the run file
string craft_name
string shape_id                 # CraftIds.shape of the craft of the run (16 hex digits)
string mechanism_id             # CraftIds.mechanism
string mode                     # "realtime" or "lockstep"
float64 realtime_factor
float64 dt_s                    # the plant step
float64 controller_period_s
uint32 epoch
bool paused
string[] sensor_names
float64[] sensor_periods_s      # one per sensor name
string[] control_names
```

Why each field:

- `shape_id`, `mechanism_id`: the node reads them from `run.simulator.craft.ids`
  (`Simulator.craft`, `src/hydrosandbox/sim/simulator.py:1069`; `Craft.ids`,
  `src/hydrosandbox/definition/craft.py:365`). The tap compares them with the ids of the craft that the studio
  shows. Equal: the tap poses the parts (`match: "same"`). Not equal: the parts are not moved and
  the page says why (`match: "other"`). My call: only these two layers, because posing reads only
  the shape (the places of the parts and of the flaps) and the mechanism (joints, mounts, flap
  travel); the run file adds a VN-300 part when the craft has none (ROS node design 5.1), so the
  sensors layer and the whole id differ on purpose. Probe of 2026-12-16 (read only): the
  MiniPOC craft of `minipoc.py` and the same craft with the `Vn300` part of `vessels/minipoc/plant.py`
  (`with_parts(hs.Vn300("imu", ...))`, line 94) have equal `shape`, `mechanism`, `mass`,
  `propulsion`, `actuation` and `references` ids; `sensors` and `whole` differ. A `Vn300` with no
  `on` is in no mechanism entry (`document.py:977-983`, `layer_documents` at `:1017-1028`).
- `paused`: the page cannot know the pause today. The diagnostics are not used for it: they go
  out at most 10 per second and a note is text.
- `mode`, `dt_s`, `controller_period_s`, `epoch`, the names: the time strip, the default step
  count (one controller period), and the plot names. `run_file` is the resolved path of the
  parameter `run`; `sensor_periods_s` comes from `sensor_publication(model)` of `convert.py`,
  which the node calls already for its QoS.

No `/robot_description` is added: the shape is in the studio, from the craft file. `/tf` stays
`map` to `base_link` only.

### 7.2 Sea slice: `/fcs/plant/sea`, the sea in use

`/fcs/sea` is an input; a refused sea (more than 1024 components) never takes effect, so a
reader of `/fcs/sea` can show a sea that the plant does not use. The studio cannot read the run
file (5). So the plant publishes the sea that it uses: a new message `hs_interfaces/PlantSea` on
`/fcs/plant/sea`, reliable, depth 1, transient local, at the start (the sea of the run file),
after each accepted `set_sea`, and after a reset:

```
uint32 epoch
builtin_interfaces/Time since   # sim time at the start of the fade
float64 fade_s                  # 0: no fade (start, reset)
SeaTable before                 # the sea at `since` (empty: calm)
SeaTable after                  # the sea at the end of the fade (empty: calm)
```

The tap computes the surface with the core (`hs.Sea.height_m`, the fade rule of
`hydrosandbox.plant.fade`), not the page.

## 8. The page

### 8.1 The tree: a fifth section, LIVE

The tree today has SOURCES, CRAFT, SOLVE, RESULTS (`documents.py:218, 246`). This design adds
LIVE after RESULTS (my call: the path reads define, check, keep, fly; LIVE is always shown,
because P16 asks the screen to show what is missing, and with no link its one row says how to
start one).

```
LIVE                         ● running
  Plant          running
  Diagnostics    ! 1
    hs_plant: notes
    hs_plant: timing
    hs_plant: <health kind>  (one row per kind that came)
    hs_m7_standin: mode
    hs_m7_standin: periods
  Plots
    Flight
```

Note 2026-12-17: the status `hs_m7_standin: periods` is deleted (controller design
`2026-12-16-controller-node-design.md` 17.1, `standin.py`); the stand-in has the status
`hs_m7_standin: mode` only.

- The rows of LIVE do not belong to a picture: the worker makes the `tree` message for each
  picture, and a live row must not wait for a load. The server (not the tap, not the page) makes
  the LIVE rows in a new held message `live_tree` (`TreeNode[]`, the shape of the `tree`
  message), from the messages of the tap. The tree card puts them after the nodes of `tree`.
  The page has no copy of the rows (redesign 7.1, "The server builds this list"). The server
  sends a `live_tree` from its start (the section and one row "No link to a plant"), so a page
  always has LIVE.
- The ids and the things of the rows (P5). Ids: `s/live` (the section), `live/plant`,
  `live/diagnostics`, `live/diagnostics/<status name>`, `live/plots`, `live/plots/flight`. The
  field `thing` of a row is a key of the form of the craft keys: `live.plant`,
  `live.diagnostics.<status name>`, `live.plots.flight`. These keys are not in `craft.things`:
  the panel card shows the live panel of 8.3 for a key that starts with `live.`. Icons: `section`,
  `plant`, `diagnostic`, `plot` (new icons of `blocks/icons`).
- The mark of LIVE is the worst mark of its rows: `fault` for faulted, stale or an ERROR
  status; `busy` for waiting; none for running and paused.

### 8.2 The states of the link

The tap computes the state from the ROS graph and the messages (`tap/state.py`, tested with no
ROS); the server adds "no tap". The page computes no state from times. The state of a command
(8.4) is the only state machine of the page.

| State | When | The tree row LIVE | The view | The time strip | The band |
|---|---|---|---|---|---|
| no tap | no client of the role `tap`; the note tells why (6.4: the tap starts, a check failed, the tap ended, or no `--live`) | "No link to a plant" | as today, zero joint angles | not shown | none |
| no plant | tap linked; no publisher of `/fcs/plant/truth` on the graph (`Node.count_publishers`, read each 1 s; no source) | "Waits for a plant" | as today | not shown | none |
| waiting | plant known; at step 0 with the note "waits for the first command", or a lockstep note "waits for the answer of step N" that lasts more than 1 s of wall time (no source; it stops the flicker of two changes per controller period) | ring mark, "waits for the first command" | posed at step 0 (the trim) | Reset (and Pause) | none |
| running | the step count rose in the last 0.5 s of wall time (no source) | "running" | live pose | Pause, Reset, the time and the measured real-time factor | none |
| paused | `PlantRun.paused` | "paused at t = 12.060 s" | the pose of the pause | Resume, Step N, Reset | none |
| faulted | the note "faulted" | fault mark | the last pose, fault colour on LIVE | Reset | "The plant faulted at t = 12.060 s: <first health line>. Reset the plant." |
| stale | no message of the plant (any topic, also the 1 Hz `/diagnostics`) for 3 s of wall time (no source: three periods of the 1 Hz repeat; fcs-webgui uses 2 s, `CLOCK_SILENCE_MS` of `src/lib/stores/telemetryRows.ts`) | fault mark, "no message for 4 s" | the last pose, with less colour (the mark of an old picture, P9) | not shown | "No message from the plant for 4 s." |

One state at each instant, in this order of precedence (the first that applies): no tap, no
plant, stale, faulted, paused, waiting, running. The plant sends its 1 Hz `/diagnostics` in each
state: its timer runs while paused, faulted and in lockstep, and calls the repeat when it is due
(`plant_node.py:195-202`, `DiagnosticsPace.due` in `diagnostics.py:35-42`). So a paused, a
faulted or a waiting plant is never stale. A call of `/fcs/plant/step` with 2000 steps runs in
one callback (about 6 s at 3 ms a step); it publishes each step, so it is not stale either.

A mark, not a state: `match: "other"` gives the band "The plant flies another craft than this
file (the mechanism differs): the parts do not move." The water plane and the plots still work.

A reset or a new plant process puts the time back to 0 (a new epoch, or a new `run_file` and
`epoch` 0). The tap starts its channels again and the page drops the plot data of the earlier
epoch, with the mark "reset at epoch 1" at the left end of each card (my call: compare of two
epochs is a part of record and replay, slice 5).

### 8.3 The screen in the running state

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ minipoc   Live › Plant                          ● 1 not good       [Quick find  Ctrl K]  │ header
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ PLANT │ Fit craft  Water plane  Frames │                                          Editor │ ribbon
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ┌ tree ───────────────┐┌ Plant ──────────────── [x]┐  [fit][top][side][front][3/4]      │
│ │ SOURCES             ││ running · realtime x 1.0  │                                    │
│ │ CRAFT               ││ run   vessels/minipoc/    │                                    │
│ │ SOLVE               ││       plant.py            │      the craft at its live pose,   │
│ │ RESULTS             ││ craft same shape and      │      the calm-water plane at its   │
│ │ LIVE      ● running ││       mechanism           │      place in body axes            │
│ │  Plant    running   ││ epoch 0    step 2 412     │                                    │
│ │  Diagnostics    ! 1 ││ step 5 ms  control 20 ms  │                                    │
│ │   hs_plant: notes   ││ position NED m            │                                    │
│ │   hs_plant: timing ●││   12.06  0.00  -0.152     │                                    │
│ │   hs_m7_standin: .. ││ body velocity m/s         │                                    │
│ │  Plots              ││   6.00  0.00  0.01        │                                    │
│ │   Flight            ││ lost records   0          │                                    │
│ └─────────────────────┘└───────────────────────────┘                                    │
│ ┌ Job status ─────────┐ ┌ Flight ────────────────────────────── 10 s  30 s  60 s ─────┐  │
│ └─────────────────────┘ │ down m -0.152 │ forward m/s 6.00 │ roll rad │ pitch rad      │  │
│                         │ (uPlot, sim time on x, 30 s window, live)                   │  │
│                         └─────────────────────────────────────────────────────────────┘  │
│                         [ Pause ] [ Step 4 v ] [ Reset ]   t 12.060 s  epoch 0  RT 0.98  │ time strip
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ Plant  live                             link good · plant running · WebGPU · 0 errors    │ foot line
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

- **The view** stays in body axes (my call, open point 4): the craft stays at its place; the
  frames move by the matrices of the tap; the calm-water plane is drawn where the tap says
  (`water`: the plane `n · x = offset_m` in body axes; the tap computes `n = Rᵀ e_z` and
  `offset_m = -p_z` from the quaternion and the NED position with the core). So the camera, the
  pick, the grid, the triad and the marks keep their meaning. A world view (the craft moves over
  a fixed sea, the camera follows) is a later slice; `live_pose` already has the body rotation
  and the NED position from the core, so it needs no protocol change.
- **Flaps**: in slice 1 a flap does not turn on the drawn loft (the core has the turn of the
  lattice rings only, 5); its angle is in the Plant panel. The two panels of the SiFly elevator
  have the same limit (they turn as a boundary condition only; sister controller design,
  2026-12-16). A core function that turns the drawn loft behind a hinge for display is open
  point 5.
- **The Plant panel** shows rows that the tap makes (text with units, as `Thing.rows`): run
  file, mode, step, controller period, epoch, step count, sim time, position NED, body velocity,
  body rates, roll and pitch (core), each joint and flap angle, each propeller speed, lost
  records, the craft match and its reason.
- **A diagnostics row** opens a panel with the level, the message, the hardware id, the values
  (key and value), the sim stamp and the wall age.
- **The Flight card** (slice 1, one card) has four series with fixed names: `/fcs/plant/truth:position_ned_m[2]`
  (m), `/fcs/plant/truth:velocity_body_ms[0]` (m/s), and two channels that the tap derives with
  the core, `/fcs/plant/truth:roll_rad` and `/fcs/plant/truth:pitch_rad` (rad; open point 3 for
  degrees). Windows 10, 30, 60 s (fcs-webgui `plotView.ts`, `WINDOWS`), default 30 s. The window
  choice is kept by the browser (`runed` `PersistedState`, P10).
- **The time strip** is at the foot centre, above the foot line, where the redesign kept "the
  dock of plots when a run is selected". The plot cards stand above it. The commands are only in
  the time strip, not in the ribbon (my call: one place, always in view while linked).
- **The foot line** gets "plant running" (the state word) beside "link good".

### 8.4 Commands

| Button | Message of the page | Service of the plant | Text form (P12) |
|---|---|---|---|
| Reset | `live_command` `reset` | `/fcs/plant/reset` (Trigger) | `ros2 service call /fcs/plant/reset std_srvs/srv/Trigger` |
| Pause, Resume | `pause`, `resume` | `/fcs/plant/pause` (SetBool true, false) | `ros2 service call /fcs/plant/pause std_srvs/srv/SetBool "{data: true}"` |
| Step N | `step`, `steps: N` (1 to 2000) | `/fcs/plant/step` (`hs_interfaces/srv/Step`) | `ros2 service call /fcs/plant/step hs_interfaces/srv/Step "{steps: 4}"` |

- A button shows only when the tap sees the service on the graph (`live_run.services`; the tap
  reads the service names with `Node.get_service_names_and_types` each 1 s, no source).
- Step N: the choices are 1 step, one controller period (`controller_period_s / dt_s`, 4 at
  20 ms), and 200 steps (1 s at 5 ms); a typed count from 1 to 2000 (`MAX_STEPS_PER_CALL`,
  `plant_node.py:92`, its own "no source").
- The reply (`success`, `message`) shows in the time strip for 3 s; a command with no reply in
  10 s fails with "no reply in 10 s". Origin: `RESULT_SHOWN_MS = 3000` and `RESET_TIMEOUT_MS =
  10_000` of fcs-webgui `src/lib/sim/stores/simReset.ts`. A reset of the plant costs about 78 ms
  (`ros/README.md`).

### 8.5 State in the page, and `runed`

- The live messages go into the session (`link/session.svelte.ts`) as rune state, as the other
  messages: one `LiveState` class (`src/lib/live/state.svelte.ts`) holds `live_link`, `live_run`,
  the newest `live_pose`, the diagnostics, and the sample rings of the watched channels.
- The command of a button is a process with states: `idle → pending → done | failed → idle`
  (3 s), one command at a time. It uses `FiniteStateMachine` of `runed`
  (`src/lib/live/command.svelte.ts`). This is the first import of `runed` in `studio/web/src`,
  as decision 4 of the piece-tabs design asks.
- The window of a plot card uses `PersistedState` of `runed`.
- No `svelte/store` store enters the page: each copied store becomes a rune class (10).

## 9. The real boat

- With b2 (chosen): the tap runs on the PC in the environment `ros` and joins the zenoh router of
  the boat over Wi-Fi (an endpoint in `ZENOH_CONFIG_OVERRIDE`, as the node tests set one; the
  manual way of 6.4). The
  studio server and the page stay on the PC, on 127.0.0.1. Nothing new runs on the boat. The
  firmware design plans the same way for `ros2` tools ("from a PC over Wi-Fi", recon section 2).
- The Wi-Fi carries the full rate of each topic that the tap reads; the thinning is on the PC.
  Zenoh can thin at a router (its `downsampling` setting); whether `rmw_zenoh` topics take it is
  not checked.
- The tap reads the plant topics through a source class (`tap/core.py`: `PlantSource` now; a
  `BoatSource` later). The SiFly board publishes `/m7/status`, `/mpc/status`, `/mpc/telemetry`
  and `/diagnostics` in its design text; no message there gives the attitude, the position and
  the surface angles by name. Proposal for the firmware: a status message with the attitude
  quaternion (body to NED, scalar first), the NED position or height, and the angle of each
  surface by name in rad, so that the tap poses the boat as it poses the plant.
- No command goes to a boat in this design: a `BoatSource` refuses `live_command` (the boat has
  no reset; `/m7/set_mode` needs its own safety design).
- With b1, the same page would need a `foxglove_bridge` on the boat (in the FCS computer image of
  the MiniPOC, not in the i.MX95 design text) or on the PC joined to the router, and the page
  would pose the boat itself (P3).

## 10. What is copied from fcs-webgui (`controller-view` d4365cf)

Counts are lines of `git show controller-view:<path> | wc -l`. Each copied file keeps a first
comment line "copied from fcs-webgui controller-view d4365cf, <path>" (my call: the workbench
design did the same for its line drawing, "with its source commit"; the licence is not a
question, Denis 2026-12-16). Each test file of a copied file comes with it and changes with it.
Names follow the page (snake_case files, `#lib/` imports). Target root: `studio/web/`.

The four kinds of change: a `svelte/store` store becomes a rune class; the old `export let`
syntax becomes `$props()`; an import of Kit 2.48, Vite 7 or three 0.186 is moved to Kit 3.4,
Vite 8 and three 0.187 of the page; a dock pane becomes a floating card of `blocks/`. No Threlte
component is copied: the live pose goes into the plain three view of `src/lib/view/` (8.3).

### 10.1 Copied or changed (code / tests)

| fcs-webgui file or folder | Lines | Action | Target path in `studio/web/` | Slice | Reason |
|---|---|---|---|---|---|
| `src/lib/plugins/uplot-zoom.ts` (+ test) | 134 / 118 | copy | `src/lib/live/plot/uplot_zoom.ts` | 1 | pure uPlot plugin: wheel zoom, middle-drag pan, clamp to data |
| `src/lib/components/chartFormat.ts` (+ test) | 24 / 40 | copy | `src/lib/live/plot/chart_format.ts` | 1 | pure: tick labels with units, latest index |
| `src/lib/components/Chart.svelte` | 200 | change | `src/lib/live/plot/Chart.svelte` | 1 | old `export let` syntax to `$props()`; data from `LiveState`; f8 time column |
| `src/lib/workspace/plotView.ts` (+ test) | 47 / 90 | change | `src/lib/live/plot/plot_view.svelte.ts` | 1 | `writable` to a rune class; `WINDOWS` 10, 30, 60 s kept |
| `src/lib/workspace/PlotPanel.svelte`, `PlotLiveControls.svelte` (+ tests) | 40 + 51 / 63 + 61 | change | `src/lib/live/plot/PlotCard.svelte` | 1 | a floating card of the studio (`blocks/Card.svelte`), not a dock pane |
| `src/lib/workspace/plotGroup.ts` (+ test) | 48 / 42 | change | `src/lib/live/plot/plot_group.ts` | 1 | the series of one card; names of protocol 6 |
| `src/lib/sim/stores/simReset.ts` (+ test) | 66 / 114 | change | `src/lib/live/command.svelte.ts` | 1 | the reply and timeout rules kept; `runed` state machine; reset, pause, resume, step through the studio link, not Foxglove |
| `src/lib/stores/flatten.ts` (+ test) | 121 / 87 | port to Python | `studio/server/hydrosandbox_studio/tap/flatten.py` (+ `studio/server/tests/test_tap_flatten.py`) | 2 | the rules (`MAX_ARRAY` 64, `MAX_FIELDS` 512, names from the array of names before an array, element names) move to the tap; the Euler part is left out (P3, P13); its test cases become Python cases |
| `src/lib/stores/graph-config.ts` (+ test) | 253 / 20 | change | `src/lib/live/plot/plot_config.svelte.ts` | 2 | the config of the cards with `*` patterns; store to rune class; the default names (`tf_...translation_z`, `fcs_vn300_...`) replaced by names of the hs3 plant |
| `src/lib/stores/graphFields.ts` (+ test) | 76 / 68 | change | `src/lib/live/plot/fields.ts` | 2 | `*` patterns on the channel names of `live_topics` |
| `src/lib/stores/fieldLabels.ts` (+ test) | 52 / 37 | change | `src/lib/live/plot/labels.ts` | 2 | labels from the names; the unit comes from the tap, not from a guess |
| `src/lib/components/GraphConfigEditor.svelte` | 305 | change | `src/lib/live/plot/PlotEditor.svelte` | 2 | "plot any topic"; to the studio blocks (Command, Popover) |
| `src/lib/components/Ranger.svelte`, `src/lib/workspace/RangerPanel.svelte` | 76 + 15 | change | `src/lib/live/TimeWindow.svelte` | 2 | the overview of the time window, in the time strip |
| `src/lib/sim/components/hud/tabs/ActuatorsTab.svelte`, `hud/ActuatorStrip.svelte` | 76 + 74 | change | `src/lib/live/cards/ActuatorsCard.svelte` | 2 | position against command per actuator, from `/fcs/actuators/state` and `/fcs/actuators/command` |
| `src/lib/sim/components/hud/tabs/SensorsTab.svelte` | 61 | change | `src/lib/live/cards/SensorsCard.svelte` | 2 | the VN-300 and radar values from `/fcs/sensors/<name>` (`Vn300Sample` keeps the field names of `vn300.ts`) |
| `src/lib/sim/components/hud/SeaCard.svelte` | 21 | change | `src/lib/live/cards/SeaCard.svelte` | 4 | the sea in use, from `/fcs/plant/sea` |
| `src/lib/params/` (9 files, + tests) | 430 / 436 | copy, then change | `src/lib/live/params/` | 3 | the pure rules of a parameter row (press, units, range, tracking) for the three setpoint values (height, turn rate, surge speed) |
| `src/lib/components/ParamControl.svelte`, `paramControl.ts` (+ tests) | 154 + 61 / 190 + 68 | change | `src/lib/live/params/ParamControl.svelte` | 3 | the − / + touch control; studio blocks |
| `src/lib/vessel/manualInput.ts`, `manualInputDevices.ts`, `inputMapping.ts` (+ tests) | 198 + 86 + 165 | copy, then change | `src/lib/live/input/` | 3 | keyboard and gamepad input for surge speed and turn rate, sent as a setpoint on `/fcs/controller/setpoint` (`TrackingSetpoint`, sister controller design) through the tap |
| `src/lib/inspect/` (code, + 5 JSON fixtures 10 894 lines) | 3 715 / 2 689 | change, later | `src/lib/live/inspect/` | 6 | Controller and Inspector panes; need the fcs-apps controller node and `@xyflow/svelte`, `elkjs` |

### 10.2 Left out

| fcs-webgui file or folder | Lines (code / tests) | Reason |
|---|---|---|
| `src/lib/sim/` except the files of 10.1 (sky, clouds, atmosphere, water, wake, spray, trail, ambient occlusion, underwater, terrain, camera rig, render pipeline, pose tracker, aux outputs, location, map anchor, frame cap, graphics panel) | about 16 290 / 6 500 | One GPU: the plant takes 776 MiB per process (2.3 GB for the loop), real time with a sea is not met (ROS node goal 4), and the FFT water, the particle spray and the volumetric clouds use the same GPU. P3: `src/lib/waves/surface.ts` and the water are a second sea model in the page. P14: `src/lib/sim/terrain/` streams tiles from AWS, swisstopo, IGN, EOX and Google. In place of it: a sea surface from the core (slice 4). |
| `src/lib/sim/stores/poseTracker.ts` (part of the row above) | 438 | `/tf` in ENU and FLU, the three.js conversion and the interpolation in the page; the tap sends body-axes poses (P3, P13). Its idea (a render delay of 30 ms over a ring of packets) waits for the measure of open point 2. |
| `src/lib/vessel/Robot.svelte`, `description.ts`, `frames.ts`, `geometry.ts`, `parts.ts`, `linkOverlays.ts`, `LinkOverlays.svelte`, `overlay.ts`, `paint.ts`, `panels.ts`, `vortices.ts`, `vortexLines.ts`, `VortexLayer.svelte`, `VortexLegend.svelte`, `VortexSettings.svelte`, `vn300.ts`, `actuatorCommands.ts`, `flight.ts` | 1 355 / 997 | URDF and `urdf-loader` (a second kinematics, P3); the shape comes from the craft file; panels, vortices and paint have no topic in hs3; `flight.ts` needs setpoints |
| `src/lib/ros/` (`topics.ts`, `url.ts`, `assets.ts`), `src/lib/stores/ros-connection.ts`, `telemetry.ts`, `telemetryRows.ts`, `sim-params.ts`, `drawers.ts` | 143 + 473 + 367 + 100 + 195 + 18 / 66 + 436 | The Foxglove client and the CDR decode in the page (b1). `telemetryRows.ts` has a silence limit of 2 s (`CLOCK_SILENCE_MS`; 8.2 uses 3 s); its clock handover is not needed (the tap uses the sim time of the plant). No simulator parameter descriptor in hs3. |
| `src/lib/vessel/nodeParams.ts`, `controllerParams.ts`, `paramSync.ts` (+ tests) | 218 + 123 + 74 / 266 | The setpoint is a latched topic of the sister controller design, not ROS parameters of a controller node; slice 3 writes the topic through the tap |
| `src/lib/stores/params-files.ts`, `src/lib/components/ParamFilesPanel.svelte`, `SaveParamsDialog.svelte`, `LoadParamsDialog.svelte`, `src/routes/api/params/` | 218 + 206 + 176 + 142 + 586 | A second store of values beside the files (P1); `+server.ts` routes do not run under `adapter-static` |
| `src/lib/workspace/` except the files of 10.1 (svgrid dock, layout, portals, gestures, toolbar, drawers, `dockTheme.css`) | 1 223 / 1 278 | Decision 7 (svgrid for a CSV table only); the studio has floating cards |
| `src/lib/components/ui/` (80 files) | 2 173 | The studio has its own shadcn-svelte copy in `src/lib/kit/` (bits-ui 2.22 against 2.14) |
| `src/lib/components/` others (`AppSidebar`, `SideDrawer`, `MiniStat`, `StatCard`, `ParamCard`, `ParamsSheet`, `BoatModel`, `BoatScene`) | 534 | Threlte scenes, sidebar and sheet layout of fcs-webgui; the studio has `blocks/` and its view |
| `src/lib/types.ts`, `utils.ts`, `utils/colors.ts`, `hooks/`, `index.ts`, `testing/` | 104 + 13 + 13 + 9 + 1 / 18 | `quaternionToEuler` in the page (P3, P13); the studio has its own helpers |
| `src/lib/waves/` | 186 / 101 | the sea elevation in the page (P3) |
| `src/routes/` (pages, layout, `layout.css`), `src/app.html`, `src/app.d.ts`, `src/hooks.server.ts`, `src/types/fastnoise-lite.d.ts` | about 270 | The studio has its routes; `fastnoise-lite` is for the left-out rendering |
| Root: `package.json`, `bun.lock`, `package-lock.json`, `svelte.config.js` (Bun adapter, `csrf.trustedOrigins: ['*']`), `vite.config.ts`, `tsconfig.json`, `components.json`, `patches/` (svgrid, takram atmosphere, takram geospatial: 152 + 60 + 32), `static/` (a `minipoc.glb` model, cloud textures, map attributions), `scripts/` (`canopen_flash.py`, `sync-contract.mjs`), `testserver.js`, `bms-server.js`, `doc/`, `docs/` | — | Kit 2.48 against 3.4, Vite 7 against 8, Bun adapter against `adapter-static`; the patches are for left-out packages; the CSRF setting is against section 11; the boat admin and firmware tools are not in scope |

The sums: the files of 10.1 for slice 1 are 610 lines of code and 528 lines of tests. The 121
lines of `flatten.ts` and its 87 lines of tests become Python in slice 2. All the copied and changed files
of 10.1 are 6 549 lines of code (3 715 of them are `inspect/`, slice 6); the 415 lines of
`nodeParams.ts`, `controllerParams.ts` and `paramSync.ts` moved to 10.2 with the setpoint topic. The
count of all `src/` files of `controller-view` (`.svelte`, `.ts`, `.js`, `.css`, and the
shaders of `src/lib/sim/`): 45 843 lines; 45 560 without the two CSS files (283 lines), against
45 570 of the recon (10 lines not found). `src/lib/sim/`: 16 586 lines of code by my count
against 16 715 of the recon (the difference of 129 lines is not found; the recon may count
other file kinds).

### 10.3 New dependencies of the page

- `uplot` 1.6.32 (slice 1), as the redesign table says.
- `@xyflow/svelte` and `elkjs` only with slice 6.
- No Threlte, no `urdf-loader`, no `@foxglove/*`, no `@mcap/core`, no `patch-package`.

## 11. Security

- The server keeps `HOST = "127.0.0.1"` and the origin rule. Driving a plant does not change
  this (my call, as the brief asks): loopback only. "A remote server" stays a non-goal.
- Only a client of the role `page` can send `live_command`. The server drops a `live_command`
  of an editor or of the tap. The tap takes commands only from the server it linked to, and calls
  only the three services of 8.4.
- A websocket with no `Origin` header passes today (a script, a test client; and now the tap).
  So any local process of any user of this machine can open `/ws` and, after this design, reset
  or pause a plant. On a one-person machine this is accepted; it is stated in the README. ROS
  itself has no access check: a process that reaches the zenoh router can call
  `/fcs/plant/reset` with no studio.
- The zenoh router listens on TCP 7447 of each interface by default (`ros/README.md`), so a host
  on the same network can reach the plant services. Proposal: the sim loop starts its router on
  127.0.0.1 only (open point 9). The tests already do this.
- A second tap is refused ("a tap is linked already"): one plant link for one session.
- `hs studio --live` starts one child process in the environment `ros` with fixed arguments (6.4):
  no text of the page goes into its command line. Its log is in the run folder of the registry
  (mode 0700).

## 12. Protocol 6

Protocol 6 replaces protocol 5 in one commit: `protocol.py` `PROTOCOL = 6`, `protocol.ts`
`PROTOCOL = 6`, the language server (it imports `PROTOCOL` from `protocol.py`,
`lsp/link.py:43`), the records `small` and `minipoc` of `src/lib/testing/` (recorded again one
time), and the refusal texts. No form of protocol 5 stays (no shim). The editor role gets no
live message (`EDITOR_TYPES` does not change).

What version 6 adds:

### 12.1 General

- `ArrayEntry.dtype` may be `"f8"` (little-endian float64), for sim times.
- A third role `"tap"` in `open`: `{type: "open", protocol: 6, role: "tap", source: "plant"}`.
  One tap per session.

### 12.2 Page to server (role page only)

```ts
type LiveCommandMessage = {
  type: "live_command";
  id: number;                      // a whole number that the page chooses; the reply has it
  action: "reset" | "pause" | "resume" | "step";
  steps: number | null;            // step: 1 to 2000; else null
};
// slice 2
type LiveWatchMessage = { type: "live_watch"; channels: string[] };   // 0 to 64 names
```

### 12.3 Server to tap

- `session`, then the held `picture`, `craft`, `params` (`TAP_TYPES`), and each new one: the tap
  knows the craft file, its code digest and the params set in use.
- `live_command` with an id of the server; `live_watch` with the union of the channels of all
  pages (slice 2; in slice 1 the channels of the Flight card are fixed in the tap).

### 12.4 Tap to server, then server to each page

The server checks each message of the tap (`live.py`, `tap_message`, as `page_message`), adds
`t_s`, holds it as the table says, and sends it to each page.

```ts
type LiveLinkMessage = Timed & {
  type: "live_link";
  state: "no tap" | "no plant" | "waiting" | "running" | "paused" | "faulted" | "stale";
  note: string | null;             // the notes of the plant, or the reason of the state
  since_s: number;                 // the t_s of the server when this state started
  source: "plant" | null;          // "boat" later
};

type LiveRunMessage = Timed & {
  type: "live_run";
  run_file: string; craft_name: string;
  match: "same" | "other" | "unknown";   // unknown: the tap has no craft loaded yet
  match_reason: string | null;           // "the mechanism differs", "the craft file has an error"
  mode: "realtime" | "lockstep"; realtime_factor: number;
  dt_s: number; controller_period_s: number; epoch: number; paused: boolean;
  sensors: { name: string; period_s: number }[];
  controls: string[];
  services: { reset: boolean; pause: boolean; step: boolean };
  rows: Row[];                     // the rows of the Plant panel, text with units
};

type LivePoseMessage = Timed & {
  type: "live_pose";
  epoch: number; step: number; time_s: number;   // sim time of the record
  frames: string[];                // the frame names, in the order of the arrays
  water: { normal: Vector3; offset_m: number };  // calm water, n · x = offset_m, body axes
  truth: {
    position_ned_m: Vector3; quaternion_wxyz: [number, number, number, number];
    velocity_body_ms: Vector3; rate_body_rads: Vector3;
    roll_rad: number; pitch_rad: number;         // hydrosandbox.sim.body.roll_pitch
  };
  angles: Record<string, number>;  // "<thing>.angle", rad
  speeds: Record<string, number>;  // "<thing>.speed", rev/s
  outside: string[];               // angle signals outside their travel
  lost: number;                    // records lost since the last pose (step gaps)
  realtime_measured: number | null; // sim time made in the last 1 s of wall time / 1 s (the tap
                                   // measures it; null before 1 s of data); "RT" of the strip
  arrays: ArrayEntry[];            // frame_rotations f4 (n, 3, 3), frame_positions f4 (n, 3),
                                   // body_rotation f4 (3, 3): body to NED, from the core
                                   // (hydrosandbox.sim.body.rotation), so that a world view
                                   // needs no new protocol and no quaternion rule in the page
};

type LiveSamplesMessage = Timed & {
  type: "live_samples";
  epoch: number;
  channels: {
    name: string;                  // "<topic>:<field path>", e.g. "/fcs/plant/truth:position_ned_m[2]"
    unit: string | null;           // from the field name suffix (_m, _ms, _rad, ...) or the message comment
    first: number; count: number;  // rows of the arrays
    thinned_by: number;            // 1: each sample
    lost: number | null;           // null: the tap cannot count losses on this topic
  }[];
  dropped: number;                 // batches that the server dropped for this page (12.5)
  arrays: ArrayEntry[];            // time_s f8 (n), value f4 (n)
};

type LiveDiagnosticsMessage = Timed & {
  type: "live_diagnostics";
  statuses: {
    name: string; hardware_id: string;
    level: "ok" | "warn" | "error" | "stale";   // DiagnosticStatus 0, 1, 2, 3
    message: string;
    values: { key: string; value: string }[];
    stamp_s: number;               // sim time of the message
  }[];
};

type LiveReplyMessage = Timed & {
  type: "live_reply";
  id: number;                      // the id of the page
  action: "reset" | "pause" | "resume" | "step";
  success: boolean; message: string;
};

// made by the server from the messages above
type LiveTreeMessage = Timed & { type: "live_tree"; nodes: TreeNode[] };

// slice 2
type LiveTopicsMessage = Timed & {
  type: "live_topics";
  topics: { name: string; type: string; rate_hz: number | null;
            fields: { name: string; unit: string | null }[] }[];
};
// slice 4
type LiveSeaMessage = Timed & {
  type: "live_sea";
  epoch: number; time_s: number; spacing_m: number; size: [number, number];
  arrays: ArrayEntry[];            // heights_m f4 (rows, columns), in body-axes x and y about the body origin
};
```

### 12.5 Held, relayed, dropped

| Message | Held for a late page | To a slow page |
|---|---|---|
| `live_link`, `live_run`, `live_tree`, `live_diagnostics`, `live_topics` | the newest | the newest replaces a queued one |
| `live_pose`, `live_sea` | the newest | the newest replaces a queued one (latest wins) |
| `live_samples` | the batches of the last 60 s of sim time of the current epoch, at most 600 (no source; the default window is 30 s, the largest 60 s) | at most 50 batches (5 s) wait; above, the oldest is dropped and the next batch has `dropped` |
| `live_reply` | not held | only to the page that sent the command |

- The server drops the held samples at a new epoch or a new `run_file`.
- When the tap link ends, the server sends `live_link` `no tap`, keeps the last `live_pose` as an
  old pose (the page marks it, P9), and answers each open command with `success: false`, "the
  link to the plant ended".
- The page send limit (`PAGE_SEND_S`, 30 s) does not change; with the rules above a page that
  reads slowly gets fewer live messages, not a longer queue.
- The server, not the tap, makes the timeout of a command (10 s, 8.4).

## 13. Tests and their tiers

The owner rule (memory "full test tier once"): a task runs the test files that cover its change
and a guard set; the whole tiers run one time, on the final tree. No whole `e2e-page` per task or
per fix round.

| Test | File | Tier, environment | Needs |
|---|---|---|---|
| tap message checks, hold, late page, slow page, command relay and timeout, second tap refused, editor gets no live message, tap lost | `studio/server/tests/test_live_session.py` | `test-studio`, `studio` | a fake tap client on `/ws` that plays a recorded tap stream (`studio/server/tests/data/live/minipoc.json`); no ROS |
| link states from a fake record stream: waiting, running, paused, faulted, stale at 3 s, the order of precedence, lockstep note held 1 s, reset to a new epoch | `studio/server/tests/test_tap_state.py` | `test-studio` | plain dicts in the shape that `message_to_ordereddict` gives |
| thinning by sim time with lockstep bursts, the 4000 cap, `thinned_by`, `lost` | `studio/server/tests/test_tap_thin.py` | `test-studio` | — |
| flatten (the cases of `flatten.test.ts`; slice 2) | `studio/server/tests/test_tap_flatten.py` | `test-studio` | — |
| posing: frames of the small craft at angles equal `FrameTree.motion`; water plane; match same and other | `studio/server/tests/test_tap_posing.py` | `test-studio` | the core (the `studio` environment has it) |
| the server process does not import `hydrosandbox_studio.tap`; the tap imports no `hydrosandbox.solver.device` and no `warp` | `studio/server/tests/test_live_session.py` (a subprocess check, as the worker check) | `test-studio` | — |
| protocol 6 refusals, role `tap`, `f8` | `studio/server/tests/test_app.py` (changed) | `test-studio` | — |
| the start of the tap (6.4): each failed check gives its line and its note; the command line (pixi path, manifest, `--frozen --no-install -e ros`, the three parameters); the child environment without the variables of `studio`; the stop of the process group in 5 s at the end of the server; a child that ends early gives the note with its exit code and its last log line; no second start | `studio/server/tests/test_tap_start.py` (new) | `test-studio` | a temporary root with or without `.pixi/envs/ros` and `.cache/ros/install/hs_studio`; a fake `pixi` script that writes its arguments and its environment, then sleeps or ends |
| `hs studio --live` passes `--live` to the server; the reuse path starts the tap with the port of the running server and `follow:=true` | `studio/server/tests/test_hs_studio.py` (changed) | `test-studio` | the fake `pixi` above |
| `follow`: the tap ends 5 s after its server ends; with no `follow` it links again to a new server of the same craft | `studio/server/tests/test_tap_link.py` (new) | `test-studio` | a test server app; no ROS |
| the plant publishes `/fcs/plant/run` at start, at pause and at reset | `ros/tests/test_plant_node.py` (changed) | `test-ros`, `ros` | router of the tests |
| the tap node with the plant in lockstep (the typed MiniPOC of `ros/tests/ros_minipoc.py`) and the real studio app of a craft file in the test process: `live_run`, the states `no plant`, `waiting`, `running`, `paused`, a `live_pose` after the first command, a reset round trip to epoch 1; the mean publish time and the late steps of the plant with and without the tap (stated, open point 8). The typed MiniPOC has no craft file, so here the match is `other` (no part moves); the match `same` is the test `test_tap_posing.py` with no ROS | `ros/tests/test_studio_tap.py` (new) | `test-ros`, `ros` | the router of the tests; the studio package in `ros` (6.2) |
| command state machine (runed): idle, pending, done, failed, 3 s, 10 s | `src/lib/live/command.svelte.test.ts` | `test-page`, `studio` | — |
| sample rings, epoch restart, window | `src/lib/live/state.svelte.test.ts`, `src/lib/live/plot/plot_view.svelte.test.ts` | `test-page` | — |
| copied tests (`chart_format`, `uplot_zoom`, `plot_group`) | `src/lib/live/plot/*.test.ts` | `test-page` | — |
| the live desk on a recorded stream: each state of 8.2 with its row, band and strip; a moved part; the water plane; a command and its reply; a stale mark | `studio/web/e2e/live.spec.ts` | `e2e-page`, `studio` | a record of a tap stream (`src/lib/testing/live_minipoc/`) |

- The record of a tap stream: the tap gets an option `record:=<folder>` that writes the messages
  that it sends to the server (JSON and binary frames, the form of `src/lib/testing/record.ts`).
  It is made one time by hand with the closed loop in the environment `ros`, and checked in.
  The e2e replay sends it on the routed websocket, as `e2e/replay.ts` does for the craft.
- The recorded sessions `small` and `minipoc` are recorded again one time for protocol 6
  (`scripts/record_studio_session.py`).
- `typecheck-studio`, `typecheck-ros`, `lint` and the page `check` run one time at the end.
- A gate of slice 1, measured one time and stated (no pass mark is invented): with the loop in
  realtime and the page open, the time from the plant step to the page frame that shows it
  (median and 95th percentile), the frames per second of the page, and the plant `mean_step_ms`
  and `late_steps` with and without the tap. The GPU is shared: the measure records
  `nvidia-smi` memory with the loop alone and with the page.

## 14. The slices

1. **Slice 1, worth building alone: the live pose and the time strip.**
   - Plant: `PlantRun` and `/fcs/plant/run` (7.1).
   - Core: `hs.export.frame_motion` (6.2), used by `pose` and `mass_totals`.
   - Tap: `ros/src/hs_studio`, `hydrosandbox_studio/tap/` with `PlantSource`, the Flight
     channels, the diagnostics, the commands, the parameters `craft`, `port`, `follow`,
     `record`.
   - Server: protocol 6, role `tap`, `live.py` (checks, hold, relay, `live_tree`),
     `tap_start.py` and the flag `--live` of `hs studio` and of the server (6.4).
   - Page: LIVE in the tree; the Plant panel; the diagnostics rows and panel; the posed view
     and the water plane; the time strip with Pause, Resume, Step N, Reset; the Flight card
     (uPlot); the states of 8.2; the `runed` command machine.
   - pixi: the feature split (6.2). `studio/web/package.json`: `uplot` 1.6.32.
   - README: "The live desk": the three things to start (router, loop, `hs studio --live`),
     the manual tap, the remedies of 6.4, and the security words of 11.
2. **Slice 2: plots of any topic.** `live_topics`, `live_watch`, the generic decode
   (`rosidl_runtime_py`) and flatten in the tap, the plot editor, several cards, the time
   window, the Actuators and Sensors cards. The contract state has 19 entries for the SiFly
   (sister design); their names are in the run file (`Run.states`), not on a topic, so a plot
   shows `x[0]` to `x[18]` until a topic gives the names (open point 18).
3. **Slice 3: setpoints.** The tap publishes the latched `/fcs/controller/setpoint`
   (`hs_interfaces/TrackingSetpoint`: height, turn rate, surge speed; sister controller design);
   the page sends a new message for it; the params rows, the touch control, manual input
   (keyboard, gamepad). Open: who else may publish that topic while the studio does, and a "Keep
   in file" for a setpoint (open point 12).
4. **Slice 4: the sea.** `/fcs/plant/sea` (7.2), the tap computes heights on a grid with the
   core, the page draws a height field (plain three, no FFT, no spray), the Sea card.
5. **Slice 5: record and replay.** One path for live and replay (open point 11).
6. **Slice 6: the Controller and Inspector panes**, with the fcs-apps controller node.
7. **Slice 7: the real boat**, a `BoatSource`, when the firmware gives a status message with the
   attitude and the surface angles (9).

## 15. Open points for Denis

1. CLOSED by D7 (Denis, 2026-12-16): the tap is a separate process; `hs studio --live` starts
   it (6.4). Still open in it: the solve of `ros` with the feature `studio-server` (not checked),
   and the nested `pixi run` from the `studio` environment (not tried; 6.4).
2. The display rate: a pose at most each 20 ms (50 Hz), samples in batches each 100 ms, no
   interpolation in the page (no source for the three). Measure the judder before a render delay.
3. Attitude on the screen in rad (P13: the plant fields are rad) or in deg as a named derived
   channel (`roll_deg`).
4. The view of slice 1 in body axes (the water plane moves, the craft stays) against a world
   view (the craft moves, the camera follows).
5. The flaps on the drawn loft (and the two panels of the SiFly elevator): slice 1 does not turn
   them. A core function that turns the loft behind a hinge for display (`hs.export.pose` turns
   the lattice rings only and needs a `Scene`)? The frames need no decision: slice 1 adds
   `hs.export.frame_motion` (6.2, my call).
6. LIVE as the fifth section, after RESULTS, always shown.
7. Plots at a reset: dropped with a mark (slice 1), or kept for a compare (slice 5).
8. Best-effort reads in the tap (samples can be lost, counted) against reliable reads (a risk to
   the timing of the plant under `rmw_zenoh`, not measured). The ROS test measures it.
9. The zenoh router of the sim loop on 127.0.0.1 only (it listens on all interfaces today).
10. The real boat: the status message for the pose (proposal for the firmware, 9); no command to
    a boat.
11. Record and replay: a rosbag2 MCAP and a `BagSource` in the tap (the package
    `ros-lyrical-rosbag2-py` is not in the `ros` feature; full data, the same path as live), or
    a record of the tap messages (display data only).
12. Setpoints (slice 3): the topic is given (`/fcs/controller/setpoint`, sister design). Open:
    does a setpoint that the person sets in the page stay only on the topic, or does a "Keep in
    file" write it to a file (P1), and to which file? And may another node publish the topic
    while the studio does?
13. The match rule: compare only the shape and mechanism ids (7.1).
14. The origin line in each copied file (10).
15. fcs-webgui `controller-view` after this: does it stay in use beside the studio, or is the
    live desk its successor (no more work there)?
16. `PlantRun` also on the M7 stand-in side (its mode and its periods are on `/diagnostics`
    today), or diagnostics only?
17. D8 (Denis, 2026-12-16): the rendering of fcs-webgui stays out of the first slice; the
    decision comes later. What it would cost, from the counts of 10.2:
    - code: about 16 290 lines of `src/lib/sim/` and 6 500 lines of tests, Threlte components
      (for example `Water.svelte` 563, `WaterEffects.svelte` 406, `RenderPipeline.svelte` 300,
      `AtmosphereSky.svelte` 209 lines) written again for the plain three view, and each
      `svelte/store` store of it as a rune class;
    - packages: `@takram/three-atmosphere` 0.19.1 and `@takram/three-geospatial` 0.9.1 (each with
      a `patch-package` patch), `3d-tiles-renderer` 0.5.3, `postprocessing`, `astronomy-engine`,
      `fastnoise-lite`;
    - the GPU: the page then shares the one GPU with the loop (2.3 GB) and its real-time goal,
      which is not met with a sea; the GPU memory of the rendering is not measured;
    - P3: the water and the wake of the page are a second sea model; a sea from the core needs
      the heights of the tap (slice 4) in place of `src/lib/waves/surface.ts`;
    - P14: the terrain streams tiles from public servers; it must go, or use local files.
18. The names of the contract state (19 entries for the SiFly): a topic that gives them, or the
    tap reads them from the run file (it then loads the run file, against 5: it builds a
    simulator)? Slice 2.

## 16. Left to the builder

The threads of the tap (the rclpy executor and the websocket client), the depth of each queue,
the exact flatten of `message_to_ordereddict` output, the unit rule of a field name, the layout
of `tap/`, the names of the Svelte components, the place of the time strip in the CSS of the
shell, how the view applies a frame matrix to the objects of a part (the parts, the propellers,
the radars and the point masses carry their `frame`), the style of the water plane, the wait and
the retry of the tap when no server runs, the texts of the bands, the record format of a tap
stream within the form of `record.ts`, the size of the log file of the tap, and the order of the
checks in the code of `tap_start.py` beyond the table of 6.4.

## 17. My calls, for Denis to check

The first three change the most:

1. 6.2: the tap as a bridge process meets Q8. ACCEPTED by Denis (D7, 2026-12-16), with
   `hs studio --live` (6.4).
2. 7.1: the match of the plant craft and the studio craft on the `shape` and `mechanism` ids
   only (checked by a probe for the MiniPOC run file: these two are equal).
3. 8.2: the states of the link, made by the tap, with one order of precedence and 3 s for stale.

The others:

- 6.1: mix B (b2 with a generic topic tap in the same node).
- 6.2: the feature split; the tap logic in the studio package, rclpy only under `ros/`; the
  registry to find the server; `hs.export.frame_motion` as a public core function.
- 6.4: the checks before the start and their texts; `--frozen --no-install`; the child
  environment without the variables of `studio` (not `--clean-env`); the log in the run folder;
  no restart of an ended tap; `follow` with 5 s; the studio opens when a check fails.
- 6.3: best-effort reads; thinning by sim time; 50 Hz pose, 10 Hz batches, 4000 cap; no
  interpolation.
- 7.1: `PlantRun` with ids, pause and names; the match on shape and mechanism only.
- 7.2: `PlantSea` with the two tables of the fade; the studio never reads the run file.
- 8.1: LIVE after RESULTS, always shown; LIVE rows made by the server, not per picture.
- 8.2: the states made by the tap, with one order of precedence; 1 s hold of the lockstep
  note; 0.5 s for running; 3 s for stale.
- 8.3: the body-axes view with a water plane; flaps not turned in slice 1; commands only in the
  time strip; the Flight card channels.
- 8.5: `runed` `FiniteStateMachine` for commands, `PersistedState` for the plot window.
- 10: the copy table; the origin line in each copied file.
- 11: loopback only; commands from the page role only; one tap per session.
- 12: protocol 6 shapes; `f8`; held 60 s of samples; latest-wins for pose; 50-batch limit.
- 13: the tap record option for the e2e stream.
