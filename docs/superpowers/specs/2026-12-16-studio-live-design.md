# The live desk of the studio: watch and drive a running plant (APPROVED 2026-12-16)

Date: 2026-12-16. State: APPROVED by Denis 2026-12-16 ("yes"). Slice 1 BUILT 2026-12-18 and MERGED to `main` 2026-12-18 (Denis: "1"; fast-forward eb18b849 to 40db8a1d, 56 commits; worktree and branch deleted; run records in `~/claude-scratch/2026-12-17/studio-live/sdd-records/`) (block "Built", section 18). Plan of slice 1: `docs/superpowers/plans/2026-12-17-studio-live-slice1.md` (accepted by Denis 2026-12-17, "ok subagent"). Revised the same day with the decisions D7 and D8 of Denis
(section 2) and after a check of the text as a builder reads it. At the approval nothing was
built, and no file of a repository was changed to write it; section 18 tells what is built now. The facts were read on `main` fd782a02 of hydrosandbox3 and on the branch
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
  (Built 2026-12-18: the check accepts each folder that ends with `.pixi/envs/ros`; see 18.2
  item 25.)
- loads the craft file with the core, with the same call as the worker, `hs.load(file)`
  (`maker.py:465`; with no `params` the core takes the set in use of the params file,
  `src/hydrosandbox/project/load.py:180-186`), for the frame tree only. It builds no simulator, loads no run
  file, and imports no module of `hydrosandbox.solver.device` (a test checks it, section 12).
  It loads the craft again when the `craft.code` or the `params` digest of the server changes.
  (Built 2026-12-18: the state of the `picture` message also decides; see 18.2 item 4.)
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

The server side is two new modules of the studio package, standard library only (Built
2026-12-18: `live.py` also imports anyio; see 18.2 item 22):
`studio/server/hydrosandbox_studio/live.py` (the checks of the tap messages, the hold of 12.5,
the relay of commands and replies, the LIVE rows of 8.1) and
`studio/server/hydrosandbox_studio/tap_start.py` (the start and the stop of the tap, 6.4).

The core gets one public function (my call; the tap needs it in slice 1) (Built 2026-12-18: two
public functions, `frame_motion` and `outside`; see 18.2 item 2):
`hs.export.frame_motion(craft: Craft, angles: Mapping[str, float]) -> Mapping[str, tuple[NDArray,
NDArray]]`: for each frame by `Frame.name`, the rotation (3, 3) and the position (3,) of
`FrameTree.motion`, with the angle rules of `pose` (a name is `"<thing>.angle"`; a missing name
is 0; an unknown name raises `UnknownKeys`). `hs.export.pose` and `hs.export.mass_totals` call it
in the same commit, so one function gives the frames (no second copy of the loop of
`scene.py:712-716`). (Built 2026-12-18: only `pose` uses it; `mass_totals` poses no frame (plan
ruling L2); see 18.2 item 1.) The frame names are those of the `scene` message: `ScenePart.frame`,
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
| pose (`/fcs/plant/truth` + `/fcs/actuators/state`) | 200 Hz (5 ms step) | `live_pose`: the newest record when 20 ms of sim time AND 20 ms of wall time have passed since the last one, so at most 50 Hz. No source; 20 ms is one controller period of the default run (`Run.controller_period_s`, ruling P18). (Built 2026-12-18: a plant that stopped sends its last record under the wall rule only; see 18.2 item 14.) |
| plot channels (any field) | 200 Hz; A121 about 380 Hz; VN-300 400 Hz | each sample, in batches each 100 ms of wall time (10 Hz; no source). At most 4000 samples per channel per batch (1 s of a 400 Hz sensor in 0.1 s, so up to 10 times real time; no source); above, each k-th sample with `thinned_by: k` and the card says "thinned x k". |
| `/diagnostics` | at most 10/s for each node, 1 Hz repeat | each change of a status, as it comes |
| `/fcs/plant/run` (new, 7.1) | latched, on change | on change (Built 2026-12-18: `live_run` also goes each 100 ms when its rows changed; see 18.2 item 15) |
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
less than 1 s, and none installs or solves (Built 2026-12-18: `<root>` is the folder of the
manifest that check 2 found, and `PIXI_EXE` counts only when it names a program file; see 18.2
item 23):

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
  log>". It does not start it again (no start loop, as the worker rule). (Built 2026-12-18: the
  log name in the reuse path and the note of a tap that a signal ended differ; see 18.2 item 24.)

The stop:

1. At the end of a server that started the tap: SIGTERM to the process group of the tap, then
   SIGKILL after 5 s (`STOP_S` of the worker, `worker.py:84`). It runs at the same time as the
   stop of the worker, so the end of the server stays inside `END_WAIT_S` (20 s) of `hs studio`.
2. `follow:=true`: when the link to the server drops and no connect to the same port works for
   5 s (no source), the tap ends with exit code 0. This covers a server that is killed, and a tap
   that the reuse path started (the server does not own it). (Built 2026-12-18: when the tap never
   linked, the 5 s count from the start of the link; see 18.2 item 8.)

What the person sees (Built 2026-12-18: the texts are in the Plant panel; during the start the
`no tap` words show with the note below them; see 18.2 item 16. Fix wave 2026-12-18: the note
comes first, and the panel shows the cases below bullet by bullet; see R42):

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
`hs_m7_standin: mode` only. (Built 2026-12-18: the LIVE rows show each status name that comes;
see 18.2 item 3.)

Built 2026-12-18: the tree above shows the note and the count of a LIVE row in the row. They show
as a short quiet text after the label, and the count shows as a bare number ("Diagnostics 1", not
"! 1"); see 18.2 item 12. (Fix wave 2026-12-18: the count shows as "! 1"; see R41.)

- The rows of LIVE do not belong to a picture: the worker makes the `tree` message for each
  picture, and a live row must not wait for a load. The server (not the tap, not the page) makes
  the LIVE rows in a new held message `live_tree` (`TreeNode[]`, the shape of the `tree`
  message), from the messages of the tap. The tree card puts them after the nodes of `tree`.
  The page has no copy of the rows (redesign 7.1, "The server builds this list"). The server
  sends a `live_tree` from its start (the section and one row "No link to a plant"), so a page
  always has LIVE. (Built 2026-12-18: with no loaded craft, the tree card shows the fault line and
  LIVE alone; see 18.2 item 13.)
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
| no tap | no client of the role `tap`; the note tells why (6.4: the tap starts, a check failed, the tap ended, or no `--live`) | "No link to a plant" | as today, zero joint angles (Built 2026-12-18: a held pose shows with less colour; see 18.2 item 11) | not shown (Built 2026-12-18: shown for 3 s while a command result shows, also in stale; see 18.2 item 17) | none |
| no plant | tap linked; no publisher of `/fcs/plant/truth` on the graph (`Node.count_publishers`, read each 1 s; no source) | "Waits for a plant" | as today | not shown | none |
| waiting | plant known; at step 0 with the note "waits for the first command", or a lockstep note "waits for the answer of step N" that lasts more than 1 s of wall time (no source; it stops the flicker of two changes per controller period) | ring mark, "waits for the first command" (Built 2026-12-18: two more notes and a fallback word; see 18.2 item 20) | posed at step 0 (the trim) | Reset (and Pause) | none |
| running | the step count rose in the last 0.5 s of wall time (no source) | "running" | live pose | Pause, Reset, the time and the measured real-time factor | none |
| paused | `PlantRun.paused` | "paused at t = 12.060 s" | the pose of the pause | Resume, Step N, Reset | none |
| faulted | the note "faulted" | fault mark | the last pose, fault colour on LIVE | Reset | "The plant faulted at t = 12.060 s: <first health line>. Reset the plant." |
| stale | no message of the plant (any topic, also the 1 Hz `/diagnostics`) for 3 s of wall time (no source: three periods of the 1 Hz repeat; fcs-webgui uses 2 s, `CLOCK_SILENCE_MS` of `src/lib/stores/telemetryRows.ts`) | fault mark, "no message for 4 s" | the last pose, with less colour (the mark of an old picture, P9) | not shown (Built 2026-12-18: shown for 3 s while a command result shows; see 18.2 item 17) | "No message from the plant for 4 s." |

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

Built 2026-12-18: the count of a LIVE row shows bare ("Diagnostics 1", not "! 1"), after the
label; see 18.2 item 12. (Fix wave 2026-12-18: the count shows as "! 1", as in the tree above;
see R41.)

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
  (key and value), the sim stamp and the wall age. (Built 2026-12-18: no row "wall age";
  protocol 6 has no field for it; see 18.2 item 10.)
- **The Flight card** (slice 1, one card) has four series with fixed names: `/fcs/plant/truth:position_ned_m[2]`
  (m), `/fcs/plant/truth:velocity_body_ms[0]` (m/s), and two channels that the tap derives with
  the core, `/fcs/plant/truth:roll_rad` and `/fcs/plant/truth:pitch_rad` (rad; open point 3 for
  degrees). Windows 10, 30, 60 s (fcs-webgui `plotView.ts`, `WINDOWS`), default 30 s. The window
  choice is kept by the browser (`runed` `PersistedState`, P10).
- **The time strip** (Built 2026-12-18: the mockup above draws it under the Flight card from
  its left edge, and R43 builds it so, at the left edge of the dock; see 18.3 R43 and 18.6 F4)
  is at the foot centre, above the foot line, where the redesign kept "the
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
  (`ros/README.md`). (Built 2026-12-18: the page has two failure texts of its own, and the server
  has a limit of 4 open commands for each page; see 18.2 items 18 and 7.)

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

Built 2026-12-18 (the code block below is not changed): `tap_message` and `TapFrames` are in
`protocol.py` (18.2 item 22); the server also adds `since_s` and `dropped`; `outside` comes from
the new core function `hs.export.outside` (18.2 item 2); `match_reason` has the text "the craft
file has an error" also for a failed picture of another cause (18.2 item 4). (Fix wave
2026-12-18: the texts of `match_reason` with `match: "unknown"` are now "the last picture of the
craft failed", "the tap loads the changed craft file" and "the tap could not load the craft
file"; see 18.2 item 4 and R39, R40.)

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
| `live_link`, `live_run`, `live_tree`, `live_diagnostics`, `live_topics` | the newest (Built 2026-12-18: `live_diagnostics` holds the newest status of each name, at most 64 names; see 18.2 item 7) | the newest replaces a queued one |
| `live_pose`, `live_sea` | the newest | the newest replaces a queued one (latest wins) |
| `live_samples` | the batches of the last 60 s of sim time of the current epoch, at most 600 (no source; the default window is 30 s, the largest 60 s) | at most 50 batches (5 s) wait; above, the oldest is dropped and the next batch has `dropped` |
| `live_reply` | not held | only to the page that sent the command |

- The server drops the held samples at a new epoch or a new `run_file`. (Built 2026-12-18: also
  the held statuses, which the tap sends again (18.2 item 5); also the held samples when the sim
  time of a channel goes back (18.2 item 6).)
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
| the tap node with the plant in lockstep (the typed MiniPOC of `ros/tests/ros_minipoc.py`) and the real studio app of a craft file in the test process: `live_run`, the states `no plant`, `waiting`, `running`, `paused`, a `live_pose` after the first command, a reset round trip to epoch 1; the mean publish time and the late steps of the plant with and without the tap (stated, open point 8) (Built 2026-12-18: this measure is the script `ros/scripts/tap_gate.py`, not the test; see 18.2 item 21). The typed MiniPOC has no craft file, so here the match is `other` (no part moves); the match `same` is the test `test_tap_posing.py` with no ROS | `ros/tests/test_studio_tap.py` (new) | `test-ros`, `ros` | the router of the tests; the studio package in `ros` (6.2) |
| command state machine (runed): idle, pending, done, failed, 3 s, 10 s | `src/lib/live/command.svelte.test.ts` | `test-page`, `studio` | — |
| sample rings, epoch restart, window | `src/lib/live/state.svelte.test.ts`, `src/lib/live/plot/plot_view.svelte.test.ts` | `test-page` | — |
| copied tests (`chart_format`, `uplot_zoom`, `plot_group`) | `src/lib/live/plot/*.test.ts` | `test-page` | — |
| the live desk on a recorded stream: each state of 8.2 with its row, band and strip; a moved part; the water plane; a command and its reply; a stale mark | `studio/web/e2e/live.spec.ts` | `e2e-page`, `studio` | a record of a tap stream (`src/lib/testing/live_minipoc/`) |

- The record of a tap stream: the tap gets an option `record:=<folder>` that writes the messages
  that it sends to the server (JSON and binary frames, the form of `src/lib/testing/record.ts`).
  It is made one time by hand with the closed loop in the environment `ros`, and checked in.
  The e2e replay sends it on the routed websocket, as `e2e/replay.ts` does for the craft.
  (Built 2026-12-18: the record holds only the messages that the link sent, and its index
  `session.json` is written at the end of the tap; see 18.2 item 9.)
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
   - Core: `hs.export.frame_motion` (6.2), used by `pose` and `mass_totals`. (Built 2026-12-18:
     used by `pose` only; also `hs.export.outside`; see 18.2 items 1 and 2.)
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
    today), or diagnostics only? (Built 2026-12-18: the stand-in has no periods status now; see
    18.2 item 3 and 18.7.)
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
the radars and the point masses carry their `frame`) (Built 2026-12-18: three sets of frame groups
with the same names; see 18.2 item 19), the style of the water plane, the wait and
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

## 18. Built (2026-12-18; merged to `main` 2026-12-18)

The plan `docs/superpowers/plans/2026-12-17-studio-live-slice1.md` (15 tasks, rulings L1 to L8)
is built on the branch `studio-live` of hydrosandbox3. Denis accepted the plan and its rulings on
2026-12-17 ("ok subagent"). Merged 2026-12-18: MERGED to `main` 2026-12-18 (Denis: "1"; fast-forward eb18b849 to 40db8a1d, 56 commits; worktree and branch deleted; run records in `~/claude-scratch/2026-12-17/studio-live/sdd-records/`). Nothing is pushed. The open points of 18.7 stand (item 2 is closed).

- The record of the checks and the measures is `docs/validation/studio_live.md` (below
  "record"). Each number of this block gives its record section, a commit, a file, a report or
  the words "no source".
- The ledger (`progress.md`), the task briefs, the reports and the reviews are in
  `.superpowers/sdd/2026-12-17-studio-live-slice1/` of the worktree. This folder is not
  committed: it goes with the worktree unless it is moved first.
- This block tells the tree at 5d2e573d. The final review and its fix wave come after this
  block. An item that the ledger marks "FIX in the final wave" has the tag "(final wave)" here:
  it is as built at 5d2e573d.
- The fix wave of the final review (2026-12-18; the list `fix-wave.md` and the report
  `fix-wave-report.md` of the folder above) added the lines that start with "Fix wave" in this
  block, the rulings R37 to R48 and the limits 19 to 22. Each "(final wave)" tag now starts
  with "fix wave:" and says what the wave did: "done", "no change" (with the reason), "not in
  the wave", or the part that is done.

### 18.1 What is built

| Branch | Base | Head before this block | Commits | Folder |
| --- | --- | --- | --- | --- |
| `studio-live` | `main` eb18b849 | 5d2e573d | 49 (eb18b849..5d2e573d; the first 29587647, the last 5d2e573d) | `~/claude-scratch/2026-12-17/studio-live/worktree` |

`git diff --stat eb18b849..5d2e573d`: 550 files, 47,650 lines added, 299 lines removed. 400 of the
files are the frame files of the page record `live_minipoc`.

Fix wave: after this block, two commits of this text (00cbf2c8, 0d3f4f82) and three commits of
the fix wave (e56e5f85 server and tap, be6660ee page, then the commit of the documents with
this text). `git rev-list --count eb18b849..HEAD` gives 54 with the commit of the documents.
Close of the block: b926be5e (one test, after the whole tier; 18.8), then the commit that closes
this block (18.8, the residuals of the re-review, R49 and R50). `git rev-list --count
eb18b849..HEAD` gives 56 with that commit; it is the head of the branch.

What a person uses:

| Entry point | What it does |
| --- | --- |
| `pixi run -e studio hs studio --live <craft file>` | It opens the studio of the craft file and starts the tap as a child process in the environment `ros` (6.4). With no `--live`, the studio is as before, plus the section LIVE with its one row "No link to a plant". |
| `pixi run -e ros ros2 run hs_studio tap --ros-args -p craft:=<craft file> [-p port:=N] [-p follow:=true] [-p record:=<folder>]` | The manual tap (6.4, "The manual way"). |
| The page | LIVE in the tree, the Plant panel, the Diagnostics rows and their panel, the posed view and the water plane, the time strip (Pause, Resume, Step N, Reset), the Flight card, the band lines and the foot word (8.1 to 8.5). |
| `README.md` "The live desk"; `ros/README.md` "The tap of the studio" | The three things to start, the manual tap, the remedies of 6.4, the security words of 11. |

By part:

| Part | Files | What |
| --- | --- | --- |
| pixi | `pixi.toml`, `pixi.lock` | The feature `studio-server`; `studio = ["studio", "studio-server"]`, `ros = ["ros", "studio-server"]`. 0 versions moved in 6 environments; `ros` gets 8 PyPI packages (record 1.2). |
| core | `src/hydrosandbox/export/scene.py`, `export/__init__.py` | `hs.export.frame_motion(craft, angles)` (6.2) and `hs.export.outside(craft, angles)` (R5). `pose` calls the private rules `_frame_poses` and `_outside`. |
| plant | `ros/src/hs_interfaces/msg/PlantRun.msg`, `hs_plant/convert.py` (`plant_run_msg`), `plant_node.py` | `/fcs/plant/run` (7.1): at the end of the start, after each reset, at each change of the pause. |
| tap, ROS part | `ros/src/hs_studio/` (`hs_studio/tap_node.py`; entry point `tap`; node `hs_studio_tap`) | The subscriptions, the service clients, the graph each 1 s, the `sys.prefix` check (exit code 2), SIGINT and SIGTERM as a normal end. |
| tap, logic with no ROS | `studio/server/hydrosandbox_studio/tap/` (`state.py`, `thin.py`, `posing.py`, `core.py`, `link.py`, `record.py`) | The states of 8.2, the thinning of 6.3, the frames and the water plane by the core, the match, the link to the server, the record option. No `flatten.py` (slice 2). |
| server | `protocol.py` (protocol 6, the role `tap`, `tap_message`, `TapFrames`), `live.py` (the hold, a queue for each page, the relay, the timeout of a command, `live_tree`), `session.py`, `app.py`, `tap_start.py`, `__main__.py` (`--live`) | 6.4, 12, 12.5. |
| CLI | `src/hydrosandbox/cli/__init__.py`, `cli/studio.py` | `hs studio --live`. |
| page | `studio/web/src/lib/link/` (protocol 6, `f8`); `lib/live/` (`state.svelte.ts`, `command.svelte.ts`, `time_strip.ts`, `TimeStrip.svelte`, `PlantPanel.svelte`, `DiagnosticPanel.svelte`, `words.ts`, `plot/`); `lib/view/` (`live_pose.ts`, `water.ts`, the frame groups in `craft.ts`, `marks.ts`, `mass_marks.ts`, `outline.ts`); `lib/panels/` (the tree, the band, the foot word, the dock); `lib/blocks/icons/` (`plant`, `diagnostic`, `plot`) | 8.1 to 8.5. `uplot` 1.6.32. The first imports of `runed` (`FiniteStateMachine`, `PersistedState`). |
| copied from fcs-webgui `controller-view` d4365cf | `lib/live/plot/` (`uplot_zoom.ts`, `chart_format.ts`, `Chart.svelte`, `plot_view.svelte.ts`, `PlotCard.svelte`, `plot_group.ts`), `lib/live/command.svelte.ts`, `lib/testing/ChartStub.svelte` | The slice 1 rows of 10.1, each with its origin line and its test (Task 13 review). |
| records and fixtures | `studio/server/tests/data/live/small_stream.json` (by hand, with a faulted state at its end); `studio/server/tests/data/live/minipoc.json` and `studio/web/src/lib/testing/live_minipoc/` (a real tap stream, cut to 270 messages, record 4); the records `small` and `minipoc`, made again for protocol 6 | L5. |
| scripts | `scripts/record_live_stream.py` (the cut and the page form), `ros/scripts/tap_gate.py` (record 2), `ros/scripts/record_live_run.py` (record 4; not run after its move), `ros/scripts/page_gate.py` and `studio/web/scripts/live_gate.mjs` (record 5) | |
| tests | Server: `test_live_session.py`, `test_tap_state.py`, `test_tap_thin.py`, `test_tap_posing.py`, `test_tap_core.py`, `test_tap_link.py`, `test_tap_start.py`; changes in `test_app.py`, `test_hs_studio.py`, `test_records.py`, `test_session.py`, `test_worker.py`. ROS: `ros/tests/test_studio_tap.py`; changes in `test_plant_node.py`, `test_convert.py`, `test_messages.py`. Core: `tests/export/test_scene.py`. CLI and documents: `tests/test_cli.py`, `tests/test_guide.py` (R36). Page: the unit tests beside each file, `e2e/live.spec.ts`, the moved pins of `e2e/panels.spec.ts` and `e2e/skeleton.spec.ts`. | |
| documents | `README.md`, `ros/README.md`, `docs/write-a-craft.md`, `docs/interface.md`, `docs/validation/studio_live.md` (new); the notes "Built 2026-12-18" in this text | |

Each task had a review. Tasks 2, 5, 6, 7, 8, 10 and 11 had one fix round each, then a re-review:
all findings addressed (ledger). Two commits had no task review: b3ffc720 (the panel texts of 6.4,
built after the Task 14 review found the gap) and 5d2e573d (the runs of a search for the cause,
record 5.5). The
ledger gives the two to the final review of the whole branch. Plan Task 14 reached a hard stop of
the plan (18.5). The ledger holds no answer of Denis to it. The final review (one reviewer of the
server, the tap and the documents; one of the page) gave B1 to B7 and P1 to P13; the fix wave
made the changes of `fix-wave.md` (rulings R37 to R48).

### 18.2 Corrections of this design text

Each item is marked at its place with a dated pointer "(Built 2026-12-18: ...; see 18.2 item
N.)". The old sentence stays. A pointer cannot go into a code block: for the trees of 8.1 and
for the types of 12.4, the note is beside the block. Each "what is built" was read in the code
at 5d2e573d.

| # | Place | The design said | What is built | Why | Source |
| --- | --- | --- | --- | --- | --- |
| 1 | 6.2 (the core function); 14 item 1 | `pose` and `mass_totals` call `frame_motion` | Only `pose` calls it. `mass_totals` gives the joint angles to `mass_matrix` and poses no frame (`scene.py`, `mass_totals`). | The fact of the code. | plan ruling L2; Task 2 report |
| 2 | 6.2; 12.4 (`outside`); 14 item 1 | one public core function | Two: `hs.export.frame_motion` and `hs.export.outside(craft, angles) -> tuple[str, ...]`. `pose` calls the private rule `_outside`, so the rule is in one place. | No public call gave `outside` from the craft alone; the field was always `[]`. | R5; Task 6 review, Important 2 |
| 3 | 8.1 (the tree); 15 item 16 | a row `hs_m7_standin: periods` | No such status. The stand-in sends `hs_m7_standin: mode` only (controller design 17.1; marked 2026-12-17). The LIVE rows show each status name that comes; no file of the studio names a status. | The controller design deleted the status. | `src/hydrosandbox/plant/standin.py`; grep of `studio/` |
| 4 | 6.2 (the load); 12.4 (`match_reason`) | a load again when `craft.code` or the `params` digest changes; "the craft file has an error" | The state of the `picture` message also decides. `failed` gives `match: "unknown"`, `match_reason` "the craft file has an error" (`tap/core.py`, `LOAD_ERROR`), no frames, and no load while it lasts. `shape` or `complete` loads again. The rule does not use the params digest. A failed picture has three causes: an error of the craft file, a cut that the person stopped, a worker that ended. The words are true for the first cause only (fix wave: done; a failed picture gives "the last picture of the craft failed" (`PICTURE_FAILED`), a failed load of the tap gives "the tap could not load the craft file" (`LOAD_ERROR`), and a load that is due gives "the tap loads the changed craft file" (`LOADING`); R39, R40). | Review Focus 4: the result must not depend on the params digest. | R6; Task 6 review, Important 3; Task 6 re-review (c) |
| 5 | 12.5 (first bullet) | the server drops the held samples at a new epoch or a new `run_file` | It also drops the held statuses and relays an empty `live_diagnostics` (`live.py`, `_new_epoch`). The tap clears its statuses at the start of each epoch. It sends each status again just after its first `live_run`, `live_pose` or `live_samples` of the new epoch (`tap/core.py`, `EPOCH_TYPES`). A person sees: after a reset, a Diagnostics row goes, and it comes back at the next message of that status. | Before, a status that did not change never came back after a reset. | R4; Task 6 review, Important 1 |
| 6 | 12.5 (first bullet) | no rule for a plant that starts again with the same `run_file` and epoch | When the first time of a channel in a batch is below the newest time of that channel, the server drops all held samples, as at a new epoch (`live.py`, `_hold_samples`). The page empties all rings by the same rule, with no reset mark (`live/state.svelte.ts`). | A restart at epoch 0 mixed the samples of two plant processes (Task 5 review, a probe). | R2; Task 5 re-review; Task 11 re-review |
| 7 | 12.5 (the table); 8.4 | `live_diagnostics` "the newest"; no count limits | The server holds one `live_diagnostics` with the newest status of each name, in the order of first arrival, at most `MOST_STATUSES` = 64 names (no source). A page has at most `MOST_OPEN` = 4 open commands (no source); one more gets the failure `TOO_MANY` at once. A batch with a time that is not finite is not held and not relayed. | 8.1 asks one row per kind that came. The Task 5 review found memory with no count limit, and a time `inf` that stopped the 60 s rule. | R21, R22; Task 5 review, Minors 2 and 3 |
| 8 | 6.4, stop rule 2 | `follow` ends the tap 5 s after the link drops | When the tap never linked, the 5 s count from `start()` of the link (`tap/link.py`, module docstring). A manual tap with `follow` that starts more than 5 s before its server ends. | `hs studio` starts the tap after its server; a tap whose server never comes must not live on. | R8; Task 7 review, Minor 3 |
| 9 | 13 (the record option) | the record holds "the messages that it sends to the server" | It holds only the messages that the link sent (`ServerLink.send` gives True). A message that the link dropped (no server yet) is not in it. The frame files are written at each message. The index `session.json` is written one time, at `close()`. The node makes SIGTERM a normal end, so the index is written. | The record is the stream that a server got. One write of the index in place of a write each second on the ROS thread. | R9, R10; Task 7 and Task 8 reviews |
| 10 | 8.3 (a diagnostics row) | the panel shows "the wall age" | No row "wall age". The panel shows `stamp_s` with the label "sim time of the message" (`live/DiagnosticPanel.svelte`). | Protocol 6 has no field for it. The first build showed a value of the page clock that started at 0 at each load of the page. | R13; Task 11 review, Important 1 |
| 11 | 8.2, `no tap`, the column "The view" | "as today, zero joint angles" | With a held pose (12.5 keeps the last pose when the tap link ends), the view draws that pose with less colour. With no held pose: as today. `no plant` with a held pose: as today (`view/live_pose.ts`, `drawnPose`). | The 8.2 cell and 12.5 do not agree. The lead of the run chose 12.5. | R12; 18.7 item 3 |
| 12 | 8.1 and 8.3 (the example trees) | the note and the count in the row: `LIVE ● running`, `Diagnostics ! 1` | The note or the count shows as a short quiet text after the label, before the mark (`Row.after`, `blocks/tree_keys.ts`). A note of more than `AFTER_MOST` = 32 characters (no source) shows only in the hover text. The count is a bare number ("Diagnostics 5"). The section row shows "running" before its mark. (Fix wave: done for the form: the count is "! N", N the rows with a mark (R41); a note that does not fit is cut with an ellipsis and the hover text has all of it (R48). The order of the mark is not in the wave.) | The first build showed them only in the hover text. | R15; Task 11 re-review |
| 13 | 8.1 ("a page always has LIVE") | no rule for a page with no loaded craft | With no loaded craft (the first load failed, or it is not done), the tree card shows the fault or "waiting for the craft", then LIVE alone. A click on a LIVE row opens its panel (`panels/Workbench.svelte`; `TreeCard.svelte`, the prop `waiting`). | The first build showed no LIVE before the first loaded craft. | R14; Task 11 review, Important 2 |
| 14 | 6.3 (the pose row) | a pose when 20 ms of sim time AND 20 ms of wall time passed | The same, plus: when the plant is stopped (the state is not `running`, or no truth came for `RUNNING_S` = 0.5 s, no source), the newest record goes under the wall rule only (`tap/thin.py`, `PoseGate.due(..., stopped=...)`). | With the plain rule, one "Step 1" of a paused plant, and the last record of a burst, gave no pose. 8.2 asks for "the pose of the pause". | R24; Task 6 report, concern 2 |
| 15 | 6.3 (the `/fcs/plant/run` row) | `live_run` "on change" | At once when the run record, the services, the match or the run file change. Also at each batch period (`thin.BATCH_S` = 0.1 s) when its rows changed. While the plant runs, that is about 10 messages each second (record 3: 51 in 5.4 s; record 4.1: 71 of the 508 messages). | The rows hold values that change at each step. | R25; Task 6 report, concern 4 |
| 16 | 6.4, "What the person sees" | the panel texts of `no tap`, of the start and of `no plant` | The words of 6.4 are in the Plant panel (`live/words.ts`, `setupOf`), each command in a block of its own, with the placeholders `<craft file>` and `<run file>`. In `no tap` and `no plant`, the note of `live_link` shows one time, on its own line below the commands. So during the start the person sees the `no tap` words and, below them, "The tap starts (log: <path>)". (Fix wave: the note comes first, in the text colour; with a note the `no tap` words do not show; R42.) The four lines of the start checks are in a table of `ros/README.md`, not in `docs/write-a-craft.md`. | The plan gave 6.4 to Task 9, and no task built the panel; the Task 14 review found the gap. `tests/test_guide.py` refuses those lines in the guide. | R18, R33; Task 9 report, concern 7; Task 11 report, fix round 2; commit b3ffc720 (no task review) |
| 17 | 8.2, the column "The time strip" (`no tap`, `stale`) | not shown | While a command waits for its reply or its result shows (3 s), the strip shows, with the buttons of the state only (none in `no tap`). So "Reset: the link to the plant ended" shows for 3 s in `no tap` (`live/time_strip.ts`, `stripShown`). | The server sends "the link to the plant ended" at the same time as `no tap`. | R35; Task 13 report, concern 2 |
| 18 | 8.4 (the reply) | the reply, or "no reply in 10 s" | Also two failure texts of the page: `NOT_SENT` "the link to the studio server is not open: the command did not go" and `LINK_ENDED` "the link to the studio server ended: no reply came" (`live/command.svelte.ts`). | The server drops the commands of a page that closed, with no reply. Without these texts the strip waits with no end. | R35; Task 13 report, concern 3 |
| 19 | 16 (how the view applies a frame matrix); plan L7 | one `Group` for each frame; each object a child of the group of its frame | Three sets of frame groups, each named `frame:<name>`: `view/craft.ts` (the lofts, outlines, lattices), `view/marks.ts` (the frame marks), `view/mass_marks.ts` (the propellers, radars, point masses). All read `craft.matrixOf`. The hinge lines and the flap marks take a copy of the matrix of the frame of their part. `view/parts.ts` and `panels/Ribbon.svelte` did not change. | The mark classes had their own groups already; one source gives the matrix. A lookup of a group by name finds the first of three. | R16; Task 12 review |
| 20 | 8.2, `waiting` | the notes "waits for the first command" and "waits for the answer of step N" | Two more notes of the tap: `NO_TRUTH` "waits for the first truth" (no truth in this epoch yet) and `RESUMED` "resumed, no step yet" (after Resume, until the step count rises) (`tap/state.py`). With no note, the row shows the state word "waiting" (`live.py`, `WAITING`). Record 4 shows the two new notes. | 8.2 has no row for these two cases. | R7; Task 6 report, fix round item 5 |
| 21 | 13 (the row of `ros/tests/test_studio_tap.py`) | the test states the mean publish time and the late steps, with and without the tap | The test does not measure them. The measure is the script `ros/scripts/tap_gate.py` (record 2). | Plan Task 8 step 3 made the measure apart. | plan Task 8; grep of `test_studio_tap.py` |
| 22 | 6.2 (the server modules); 12.4 (first paragraph) | `live.py`, standard library only; `tap_message` in `live.py` | `live.py` also imports anyio, as `session.py` does. `tap_message` and `TapFrames` are in `protocol.py`; `live.py` takes the messages that passed. The server also adds `since_s` and `dropped`. | anyio is a dependency of the server already. The check sits beside `page_message`. | R3; Task 4 report |
| 23 | 6.4 (the start checks) | `<root>` is the repository of the package; `PIXI_EXE`, else `shutil.which` | Checks 3 and 4 use the folder of the manifest that check 2 found. `PIXI_EXE` counts only when it names a program file; else the `PATH` is read (`tap_start.py`, `pixi_of`, `checks`). | In the worktree and in the tests the variable names another project. pixi puts `.pixi`, and `build-ros` puts `.cache`, beside the manifest. | R30; Task 9 report, concerns 1 and 2 |
| 24 | 6.4 (the log and the note) | `tap-<pid of the server>.log`; "the tap ended (exit code N): <last line of its log>" | In the reuse path the log is `tap-<pid of the short process that starts the tap>.log`, so the log of the tap of the running server is not cut. A tap that a signal ended gives "the tap ended (signal SIGKILL): ..."; a log with no line gives "...: no line in its log". The end of the tap also writes one line to the terminal. | 6.4 has no words for the two cases. | R30; Task 9 report, concerns 4 and 5 |
| 25 | 6.2 (the `sys.prefix` check) | the prefix must be the folder of the environment `ros` | The prefix must end with `.pixi/envs/ros` (`tap_node.py`, `prefix_fault`). The `ros` environment of another checkout is accepted. | The node does not know the root. | R29; Task 8 report, concern 2 |

### 18.3 Rulings

The rulings of the plan. Denis accepted all of them with the plan ("ok subagent", 2026-12-17).

| # | Ruling (short) | State after the run |
| --- | --- | --- |
| L1 | the "my calls" of design 17 as they are (open points 2 to 8, 13, 14) | Kept. Each call is built as written. The page client got 44.9 to 45.0 poses per wall s, not 50; why is not measured (record 2.1). |
| L2 | `frame_motion` is used by `pose` only | Kept (18.2 item 1). |
| L3 | a queue for each page | Kept for the live messages that come after the open. Changed at the open by R1. |
| L4 | `websockets` in `ros` through the feature `studio-server` | Kept. 0 versions moved in 6 environments; `ros` gets 8 PyPI packages, 2.7 MiB (record 1.2). idna is 3.22 in `ros` and 3.20 in `studio`: each environment is solved apart, and no version moved. |
| L5 | a small hand-written stream for the server tests; the real stream later | Kept. `small_stream.json` (11 items; 13 after Task 10 added the faulted state); the real stream `minipoc.json` and `live_minipoc/` (record 4). |
| L6 | the record and the gate on the MiniPOC with `controller:=trim`; the SiFly for the gate only | Changed in part. The MiniPOC record and the MiniPOC gate ran. The SiFly set did not run (the hard stop; R17). |
| L7 | one `Group` for each frame name | Changed by R16 (18.2 item 19). |
| L8 | the whole tier one time (Task 15); `test-reference` only if Task 2 moves a baseline key | The whole tier waits (18.8). Task 2 and the Task 6 fix round moved 0 baseline keys, so L8 asks no `test-reference`. Outside the diet: Task 5 ran the whole page unit tier one time by error (ledger); Task 14 ran the whole e2e tier two times, at its start and on its final tree (Task 14 report 1.1). |

The rulings of the run, without Denis. R1 to R18 are the "Ruling:" lines of the ledger. R19 to R36
are the choices of the workers where the design gave no rule, which change what a person sees or
what a later slice must know (from the "concerns" of each report).

| # | Ruling | Why | Cost if wrong | Source |
| --- | --- | --- | --- | --- |
| R1 | At the open of a page, the small held set (`live_link`, `live_run`, `live_tree`, `live_diagnostics`) goes on the craft path, in a fixed order. The held pose and the held batches go first into the queue of the page, outside the limit of 50 batches. | The records `small` and `minipoc` stay the same at each run. The bulk keeps L3: before, a slow page that opened with 600 held batches stopped the craft messages to each page for about 54 s (estimate of the Task 5 review; a mutant took 55 s). | A change of the order of the record later. | ledger, Task 5 |
| R2 | A sim time that goes back inside one epoch drops the held samples, as a new epoch. The compare is for each channel. | It covers a plant that starts again with the same run file and epoch. The worker changed the compare from each batch to each channel: the channels of one batch come from topics that can be late against each other. | One rule to remove. | ledger, Task 5 |
| R3 | anyio in `live.py` is accepted. | `session.py` uses it. | None. | ledger, Task 5 |
| R4 | The tap clears its statuses at an epoch change and sends them again after a message of the new epoch. The server keeps its clear at a new epoch. | A status that ended goes from the tree. | One clear to move. | ledger, Task 6 |
| R5 | A new public core function `hs.export.outside(craft, angles)`; the tap calls it, as it calls `frame_motion`. | 12.4 has the field `outside`; no public call gave it from the craft alone. | A second public core name that the design did not have: one function to make private. | ledger, Task 6 |
| R6 | A failed picture of the craft file gives `match: "unknown"`, "the craft file has an error", not on the params digest. (Fix wave: the words changed; R40.) | Review Focus 4. | The words are false for two causes (18.2 item 4; fix wave: done). | ledger, Task 6 |
| R7 | `waiting` with no note shows "waiting" alone in the tree row; the tap sends a note where it knows one. | 8.2 has words for two cases only. | Words to change. | ledger, Task 6 |
| R8 | `follow` counts from `start()` when the tap never linked. | `hs studio` starts the tap after its server. | A manual tap with `follow` started early ends after 5 s. | ledger, Task 7 |
| R9 | The recorder writes `session.json` at `close()`, not each second on the thread of the caller. | No write of the whole index on the ROS thread. | A kill with no normal end leaves the frame files and no index. | ledger, Task 7 |
| R10 | The recorder gets only the messages that the link sent. `Tap._status` accepts the forms of a level: a whole number, one byte, one character. | `message_to_ordereddict` gives a `byte` field as a text of one character (measured, Task 8 report). | None found. | ledger, Task 8 |
| R11 | Task 12 may change the structural asserts of `view/craft.test.ts` (the parent is the frame group; the child counts). The results (positions, pick, marks, fit) keep their values. | L7 changes the parent structure on purpose. | Asserts to put back. The ledger says 6 asserts; commit 5e06fb39 changes 7 (4 parents, 3 counts; the counts 12, 12 and 9 stay). | ledger, Task 11 |
| R12 | The view at `no tap` with a held pose is the held pose with less colour; `no plant` is as today. | 12.5 and P9, against the 8.2 cell "as today, zero joint angles"; the design does not agree with itself. | One line in `drawnPose`. Open point (18.7 item 3). | ledger, Task 11 |
| R13 | The row "wall age" is left out until the protocol has a field. | A wrong value under a design label is worse than no row. | Open point (18.7 item 4). | ledger, Task 11 |
| R14 | LIVE shows with no craft. | 8.1 "always". | None found. | ledger, Task 11 |
| R15 | The note and the count of a LIVE row show in the row, as a quiet text after the label. The tree block stays general. | The example trees of 8.1 and 8.3. | A new look of a row. | ledger, Task 11 |
| R16 | Deviations by the letter, accepted: `view/parts.ts` and `panels/Ribbon.svelte` did not change; L7 through three group sets that read `craft.matrixOf`, with the same name `frame:<name>`. A later task must not look a group up by its name. | The behaviour is correct (Task 12 review). | A lookup by name finds the wrong group. | ledger, Task 12 |
| R17 | The gate stops as the plan says: no SiFly set, no tuning. The tasks that do not need the answer of Denis go on (the Task 14 review, the runs of a search for the cause, Task 15, the final review). The fact and the question go to Denis. | The stop is on the gate, not on the code review. | None: nothing is merged without his word. | ledger, Task 14 |
| R18 | The panel texts of 6.4 for `no tap` and `no plant` are built now (Plant panel). | A gap of the slice against 6.4 (Task 14 review). | None found. | ledger, Task 14 |
| R19 | `PlantRun` goes out only when the pause value changes; a second `pause true` publishes nothing. `control_names` are the controls of the craft (`craft.controls()`, the set of the gate of the core), not the controller table. | 7.1 "after each change of the pause"; the message is latched. | A client that waits for one message for each call waits with no end (README footnote). | Task 3 report |
| R20 | A tap has the send limit of an editor (`EDITOR_SEND_S`, 5 s). A tap does not count for the alone clock. A bad message of a tap is dropped, and the link stays. The refusal words for an old tap, a wrong source and an unknown role are the words of the worker. | The design gives none. | A tap alone does not keep a server of the language server alive. | Task 4 report, concerns 5 to 9 |
| R21 | `live_diagnostics` is held as a merge: the newest status of each name, in the order of first arrival. The LIVE rows have words with no design text ("faulted"; "paused" with no pose; `NO_TAP` for a command with no tap). A status of level warn has no mark and counts in the Diagnostics count. (Fix wave: a warn status no longer counts; R41.) | 8.1 "one row per kind that came"; the tap sends each change. | Words to change. | Task 5 report, concerns 2 and 4 |
| R22 | A batch with a time that is not finite is dropped. `MOST_STATUSES` = 64 and `MOST_OPEN` = 4 with `TOO_MANY` (each no source). The Task 5 report calls these "ruling 3" and "ruling 5" of its fix round; the ledger has no "Ruling:" line for them. | Memory with no count limit; a time `inf` stopped the 60 s rule (Task 5 review). | A plant with more than 64 status names loses rows. | Task 5 report, fix round 1 |
| R23 | A lockstep burst follows 6.3 (sim time AND wall time), against the words of Review Focus 3. 10 records at one wall instant give the poses of steps 0, 4 and 10, and 0 lost records. | 6.3 is the authority; the Task 6 review agreed. | Fewer poses in a burst. | Task 6 report, concern 1 |
| R24 | The trailing edge of the pose gate when the plant stopped (18.2 item 14). | 8.2 "the pose of the pause". | A pose that goes with less sim time between it and the last pose. | Task 6 report, concern 2 |
| R25 | `live_run` goes each 100 ms when its rows changed (18.2 item 15). | The rows change at each step. | About 10 messages of about 2 kB each second (Task 6 report). | Task 6 report, concern 4 |
| R26 | The tap keeps one epoch. A truth of a higher epoch starts an epoch. A lower step in the same epoch is a new process: the channels start again, and the dropped samples count as lost. A late truth of a lower epoch is dropped. | The server drops its held samples for each message of another epoch. | A restart with the same run file and epoch: the server sees it only by R2. | Task 6 report, concern 5 |
| R27 | The note of `faulted` is the whole message of the first status of level error (the lines of that kind, joined by "; "). | A line text can hold "; ". | A long band line. | Task 6 report, concern 7 |
| R28 | An angle that is not an angle signal of the craft file, not finite, or refused by the core is not posed. It shows in the row "not posed". | The core refuses it. | None found. | Task 6 report, concern 9 |
| R29 | The prefix check accepts each folder that ends with `.pixi/envs/ros`. The node has its own SIGINT and SIGTERM handlers (one normal end). A fault in a callback or a tick is logged one time and counted, and the tap goes on. | The node does not know the root. One bad record must not end the tap. | The `ros` environment of another checkout is accepted. | Task 8 report |
| R30 | The start checks, the reuse log and the signal note of 18.2 items 23 and 24; the line on the terminal at the end of the tap; the four check lines in `ros/README.md`; the start in the lifespan of the app through `application.router.lifespan_context` (no change of `app.py`). | 6.4 has no rule for these. | A coupling to an attribute of starlette (Task 9 review). | Task 9 report |
| R31 | The record is made with a server and a tap started by hand (the tap of `hs studio --live` has no parameter `record`). The cut keeps each 4th pose of a running stretch (`POSE_EVERY` = 4, no source). The page form has `t_s` and `since_s` 0 and shows no "latest wins". | Size below 3 MB (plan Task 10). | A page test of an elapsed time, or of a lost message, needs its own fixture (record 4.2). | Task 10 report |
| R32 | The page keeps one epoch: a batch of a lower epoch is dropped; a lower epoch comes only from a pose or a run. The band has words of the worker when a note is missing; the foot word is `plant <state>` (`no tap` and `no plant` alone); the state chip counts the craft only; the LIVE rows open the first time they come. | 8.2 gives the band texts of three cases only. | A new plant at a lower epoch loses its batches before its first pose or run. | Task 11 report, concerns 3, 6, 7, 10, 11 |
| R33 | The panel keeps the placeholders `<craft file>` and `<run file>` of 6.4 (ruling F2-1 of the worker). | The run file of a plant is not known before the plant runs. | None found. | Task 11 report, fix round 2 |
| R34 | The water plane is a disc of 2 times the size of the craft, 96 segments, the colour of the z axis at alpha 0.12, draw order -0.5 (each no source). The switch "Water plane" shows only with the row Plant. Each outlined part has its own lines. | The 8.3 mockup has the switch in the ribbon of PLANT. | With another row selected, the water cannot be turned off. | Task 12 report |
| R35 | The strip outside its states (18.2 item 17); `NOT_SENT` and `LINK_ENDED` (18.2 item 18); the Flight card shows while `live_tree` has the row Flight and the person did not close it (the × hides it until a click on the row Flight shows it again: `panels/Workbench.svelte`, `flightOpen`; the test "the dock of the live desk" of `workbench.svelte.test.ts`; fix wave, P10); the pill "History · N s behind · Back to live"; RT only while running; `LIVE_WINDOW_MAX` = 60 s (300 in fcs-webgui); the key `hydrosandbox-studio.plot-window.<card>`; hover words on the buttons, not the `ros2 service call` text. | The design gives no rule. | Words and rules of the page to change. | Task 13 report |
| R36 | `FEATURE_COMMANDS = {"ros": ("ros2",)}` in `tests/test_guide.py`; the page hooks `pointOf`, `water` and `posed` on `window.__studio` for the e2e and the gate. | The README names `ros2` commands. The gate reads the drawn pose. | A wider rule of a document test (the Task 14 review: it does not weaken the test). | Task 14 report |

The rulings of the fix wave (2026-12-18), without Denis. The source of each is the list
`fix-wave.md` and its item of the final review (B: the back review; P: the page review).

| # | Ruling | Why | Cost if wrong | Source |
| --- | --- | --- | --- | --- |
| R37 | The 10 s timer of a command runs in the task group of the queue of the page (`live.py`, `Live.command`), not in that of the tap. The tap queue still starts after the `open` of the tap. | The timer of the tap queue started only after the `open` of the tap, which can wait 20 s (`READY_WAIT_S`) for the worker. The smallest change that holds the 10 s in that window. | None found. | B3; `test_a_command_fails_at_the_reply_limit_also_while_the_tap_opens` |
| R38 | At the link of a new tap the server drops the held `live_run`, the held statuses (it relays an empty `live_diagnostics` only when it held some), the held samples, the epoch and the run file of the earlier link. It keeps the last pose (12.5). The first link of a tap gives no message of an earlier link (with a start note, the server still relays a `live_link`: `live.py`, `open_tap`; re-review F7). | A late page got the run file and the row Plots of the earlier tap. | A page sees no run until the new tap sends its own (it sends one at its `session`). | B4; `test_a_new_tap_link_drops_the_run_the_statuses_and_the_samples_and_keeps_the_pose` |
| R39 | While a load of a changed craft file is due, the tap sends `match: "unknown"` with "the tap loads the changed craft file" and no frames. The tap sends its `live_run` at once after each craft message of the server. | The tap sent frames of the old craft as `same` while the page had the new scene. | For the time of the load the pose still shows, with the parts at zero joint angles (`view/live_pose.ts`: no frames), and no band line (`panels/shell.ts` makes a band line for `other` only). Each change of the params (for example a slider) makes a load due (`tap/core.py`, `on_server`). (Corrected after re-review F3.) | B5; `test_while_a_load_of_a_changed_craft_file_is_due_the_match_is_unknown_with_no_frame` |
| R40 | The texts of `match_reason` with `match: "unknown"`: "the last picture of the craft failed" (the picture failed: an error of the file, a cut that the person stopped, or a worker that ended), "the tap could not load the craft file" (the load of the tap raised), "the tap loads the changed craft file" (R39). Each is marked "no design text" in `tap/core.py`. | The old words were true for one cause of three. | Words to change. | final review, deferred item of `tap/core.py` |
| R41 | The Diagnostics count shows as "! N" (8.1, 8.3). N is the count of the rows with a mark: by 8.1 only a status of level error has the fault mark, so a warn status does not count, and the row shows no count when N is 0. The server (`live.py`) and the page (`panels/tree.ts`) use the same rule. The page record `live_minipoc/session.json` is made again with `scripts/record_live_stream.py page` (23 lines change: the count). | The trees of 8.1 and 8.3; the count must agree with the marks that show. | A status of level warn has no count in the tree. | P9 |
| R42 | The Plant panel at `no tap` and `no plant` shows the cases of 6.4 bullet by bullet (`live/words.ts`, `setupOf`): no note: the `no tap` words and the manual command; a note of the start or of a failed check: the note only; a note of a tap that ended: the note, "Start the tap by hand:" and the manual command; `no plant`: the note when there is one, then the words and the two commands. The page tells an ended tap by the start of its note, `ENDED_START` "the tap ended ("; a server test pins it against `tap_start.ENDED`. | The remedy of a failed start was the last quiet line. | A new note of the server that starts with "the tap ended (" shows the manual command. | P3 |
| R43 | The time strip is a grid of six slots in a fixed order: Pause, Resume, Step N with its choices, Reset (apart, after a line), the time, the status region. Each command slot holds a hidden copy of its longest label ("Pause", "Resume", "Step 2000" and the button of the choices, "Reset"), so its width does not change with the state. The status region (`role="status"`) is always there and takes the rest of the width. The strip has the width of the dock. | A button moved under the pointer beside the one-click Reset. In the screenshots of the fix wave, Reset is at x = 548 px in `running`, in `paused` and with a result line. | 8.3 puts the strip at the foot centre; it now starts at the left edge of the dock. | P1, 13-3; `time_strip.svelte.test.ts` (the slot test) |
| R44 | While the link to the studio server is lost, the view draws a held pose with less colour (`drawnOld(live, lost)`), and the Plant panel shows "· no link" beside the state. | The page showed "running" as a present fact with no link. | The LIVE rows of the tree still show the last state word (limit 21). | P5; `live_pose.test.ts`, `plant_panel.svelte.test.ts` |
| R45 | The Flight card goes back to live on a count of the clears of the rings (`LiveState.cleared`: a reset, a new plant, a time that goes back), not on the epoch. The Plant panel shows "outside travel: <names>" in the fault colour when `outside` is not empty. The Flight card shows one quiet line "N batches not shown · M records lost" when batches were dropped or records lost; `dropped` counts from the last clear. `reply` and `Ring.thinnedBy` had no reader and are removed. The commands of the panel have `data-setup-command`; `data-command` is on the strip buttons only. | Two new plants at epoch 0 in a row did not bring the card back to live; `outside`, `dropped` and `lost` came and did not show. | Words of the worker (8.3 gives none): one more line in 18.7 item 11. | P7, P8, P11, 13-4 |
| R46 | The craft path of `-p craft:=` goes in single quotes, with each `'` written two times (`tap_start.py`, `yaml_text`), because ROS reads the value as YAML. A probe with rclpy read a quoted path back as it was, and an unquoted path was cut at " #" (`~/claude-scratch/2026-12-17/studio-live/fixwave/ros-param-probe.txt`). One real start of `hs studio --live` on a copy of the MiniPOC craft file in a folder "yaml probe #b: c" (no plant, 45 s): the tap log gives the whole path and "the tap is linked to the studio server of minipoc.py" (`~/claude-scratch/2026-12-17/studio-live/fixwave/yaml-run/`). The tests check the argument string. | " #" gave "there is no file", ": " a parse error. | None found. | final review, deferred item of `tap_start.py` |
| R47 | The start of the tap: `started_tap` puts the tap in the backstop list before its line is printed; a failed print of the watcher is ignored (`say`); a signal with no name gives "signal N" in the note; `stop_taps` ignores SIGINT and SIGTERM while it waits, and sets the two handlers back after. | A raise there ended the lifespan, or left a tap out of the backstop. | A second Ctrl-C during the wait of the backstop does nothing. | final review, deferred items of `__main__.py` and `tap_start.py` |
| R48 | The quiet text after the name of a tree row has no cap of its own: the name and the text both give room, and a text that does not fit ends with an ellipsis; the hover text of the row has all of it (`blocks/Tree.svelte`, `.after`). | The comment and the CSS did not agree. | A long note can take most of the row; the name gives room too. | P4 |
| R49 | No second fix wave. The residual findings F1 to F8 of the re-review of the fix wave are parked and listed (18.6, "After the fix wave"); the sentences of this block that F3, F5 and F7 name are corrected, and F4 gets its pointer in 8.3. | One fix wave is the rule of the run. | F1 stays in the branch: a command that failed with "no reply in 10 s" while the tap opened still goes to the tap later (Reset too). Only a client made by hand can send a command then. 18.7 item 31. | the controller, 2026-12-18; `fix-wave-rereview.md` |
| R50 | No second run of `test-all` after b926be5e. b926be5e changes one test file only (`tests/test_cli_kept.py`, +1 -1), and that file gives 13 passed. | The 4 failures of `test-all` on 486dfdcb are in that file only (18.8). | A fault that the 4 failed tests hid in the rest of their file, or a fault of another file that a change of the test file starts, is not seen before the merge. | the controller, 2026-12-18; `tier/test-all.log` |

### 18.4 Stated limits

What slice 1 does not do, or does wrong, as built at 5d2e573d. Each item says what a person sees.

1. The mass totals and the CG mark stay at zero joint angles under a live pose (`live_pose` has
   no totals). A person sees the total CG disc stay where it is while a part with a point mass
   moves (Task 12 review, Minor 1).
2. The point of a pick on a posed part and the pivot of a Fit on a frame are at zero joint
   angles (`view/pick.ts`, `view/boxes.ts`). A Fit on a nested frame frames its pivot at zero
   angles. A pick still selects the correct part (Task 12 review, Minor 2).
3. A flap does not turn on the drawn loft (8.3). The two panels of the SiFly elevator are the
   same. The angles are in the Plant panel.
4. The real record has no state `faulted`. The trim flight leaves its band at 7.08 s of sim
   time, and the run stopped each epoch before that (record 4). The faulted state is only in the
   hand-written stream and in a hand-written message of `e2e/live.spec.ts`.
5. The checked-in capture driver `ros/scripts/record_live_run.py` never ran end to end: only
   `--help`, the lint and the type check ran after its move (record 4). Its wait for `running`
   no longer watches the tap (Task 10 re-review).
6. The SiFly set of the gate did not run (R17; record 5.7).
7. `hs` killed with SIGKILL leaves the server and its tap: `cli/studio.py` starts the server
   with a plain `Popen`, and `follow` follows the server, not `hs`. The documents do not say it
   (Task 9 review, Minor 5).
8. The stop of the tap can take more than 5 s when the link thread is inside a connect
   (`OPEN_S` 5 s) at the signal. Then the group stop of `hs studio` kills the tap, and the record
   has no index (Task 8 re-review).
9. The plots have no least y span. A drift of 2e-5 m/s fills the plot height, and a drift of
   0.05 mrad looks like a dive (Task 13 review).
10. Best effort against reliable readers is not measured (record 2.3; design 15 item 8).
11. The reuse path of `hs studio --live` (a server of the craft runs already): a failed check,
    or a second tap that the server refuses, shows only the terminal line, and that line says
    "the tap starts" (Task 9 review, Minor 6; fix wave: not in the wave). The documents now give
    the log name of the reuse path (fix wave: done).
12. A page that never reads still stops the craft path for up to `PAGE_SEND_S` (30 s), as
    before this slice (Task 5 report, concern 1).
13. A plant restart whose new sim times stay above the old largest time of each channel is not
    seen as a restart: old and new samples mix in the plots (Task 5 re-review).
14. A new plant process at a lower epoch loses its page batches before its first pose or run
    (Task 11 re-review). On a slow page, a queued batch of the old epoch that comes after the
    first pose of the new plant sets the page epoch back, and the batches of the new plant are
    dropped until its next pose (`live/state.svelte.ts`; final review, back note; fix wave: not
    fixed). A pose comes about each 20 ms while the plant runs.
15. The tap runs the code of the craft file with no memory and no time limit (6.2, as
    designed).
16. The craft can be under the Flight card and the time strip: the dock does not change the
    camera. The remedy is Fit. After the first view, only the person moves the camera (no change
    of the page moves it), so the dock does not either (Task 13 review, Minor 5; final review
    P2; fix wave: no change; 18.7 item 29).
17. With another row than Plant selected, the water plane cannot be turned off (R34).
18. Nobody looked at the window of the page during the gate runs (record 5.7). The e2e tests
    read the page on records. The workers of Tasks 11 to 13 looked at screenshots in
    `~/claude-scratch/2026-12-17/studio-live/shots/`.
19. The server has no upper limit on the length of a text, a list, the rows of a batch, the
    channels of a batch or a count from a tap. A broken tap can make the server hold 600 batches
    of 16 MiB, or grow `_channel_s`. A status name must have one character or more (fix wave,
    B6). Design 11 gives a local process as the threat (final review B6).
20. In `stale`, `no plant` and `no tap`, the Diagnostics rows and their panel show the held
    statuses as they were, with no mark of their age (final review P6).
21. While the link to the studio server is lost, the LIVE rows of the tree show the last state
    word (for example "running"). The view and the Plant panel show the loss (R44).
22. The words of the fix wave with no design text: R40, the outside line and the holes line of
    R45, "· no link" of R44, "Start the tap by hand:" of R42 (the words of the line `NO_PIXI`
    of 6.4), "signal N" in the note of an ended tap (R47) (18.7 item 11).

### 18.5 The measures

The headline numbers, each with its conditions. The record gives the method, the load before
each run and the raw files. The machine: AMD Ryzen 9 5900X (24 threads), one RTX 5060 Ti
(16 GB), Linux 7.0.0-44, with the desktop and other sessions on it (record 2, 5).

The cost of the tap with no browser (record 2.1; set 2, commit 24f63268; the MiniPOC loop in
real time, trim controller, 60 s of sim time; a studio server, a page client that reads each
message and draws nothing, and the tap; three pairs):

- Mean step: 3.080 to 3.088 ms without the tap, 3.099 to 3.105 ms with it (+0.011 to +0.025 ms
  in each pair, +0.36 to +0.81 %). The ledger line "+0.6 %" is not one value of the record; the
  record gives the three values.
- Mean publication: 0.193 to 0.203 ms without, 0.204 to 0.210 ms with.
- Late steps of about 12,100, without and with: 2 and 2, 1 and 2, 5 and 3 (8 and 7 in total).
- The page client got 44.9 to 45.0 poses per wall s.

One real start of `hs studio --live` (record 3; a553ae78): the tap linked 1.93 s after the
start of `hs studio`. Ctrl-C ended `hs studio` in 0.46 s, with no process left at once and 6 s
later.

The record of a real tap stream (record 4; d1f1bf0d): the link sent 508 messages; the cut keeps
270; the two checked-in forms hold 1,199,758 bytes.

The draw time of the Flight card (Task 13 report; not in the record; the file is
`~/claude-scratch/2026-12-17/studio-live/task13/draw-time.json`): 4 uPlot charts of 240 x 112
px with 15,000 points each, in Chrome through Playwright: median 0.90 ms, p95 1.5 ms for one
pass of the 4 charts.

The gate of slice 1 (record 5; 699fd4b7, the page built from 30fbd41e; headed Chrome 159, back
end `webgpu` on the RTX 5060 Ti, a window of 1280 x 800; the loop as in record 2):

- From the truth at a reader of the gate process to the end of the draw of the frame that
  shows it (the latency run, epoch 1, 2714 drawn poses): median 12.82 ms, p95 21.53 ms (record
  5.2). The start is the arrival at the reader, not the end of the plant step. The end is the end
  of the draw call, not the screen. The number is not corrected for the clock offset; the offset
  at the end of the run was +0.34 ms, with a round trip of 1.39 ms (record 5.2; fix wave: the
  record says that the offset at the end applies, and that the gate wrapper parses each
  `live_pose` a second time on the page thread).
- Frames (a window of 30 s): 55.1 to 55.3 animation frames per s; 44.4 to 44.9 new poses drawn
  per s; the view draws one frame for each new pose (record 5.3).
- GPU memory: the card held 7372 to 7396 MiB with the loop alone and 7603 to 7631 MiB with the
  loop and the page (about 230 MiB more); the GPU process of Chrome held 147 to 177 MiB; the tap
  and the server held none (record 5.4).
- The plant (record 5.1; late steps of about 12,100 in 60 s): without the page 4, 3 and 0; with
  the page 22, 31 and 43; the latency run (one more reader) 36. Mean step +0.158, +0.188 and
  +0.180 ms with the page in each pair (+5.1, +6.1, +5.8 %). Mean publication +0.027, +0.029
  and +0.026 ms.
- Pair 3 in windows of 10 s of sim time (only pair 3 has windows): 36 of the 43 late steps of
  "with 3" are in the first 20 s; after that 0 to 4 in each window, and 0 in each window of
  "without 3". The mean step is 0.15 to 0.20 ms higher with the page in each window.

The hard stop. The plan (line 42) says: "the plant becomes slower with the tap by more than the
spread of the measure (Task 8 states the numbers; no pass mark exists, so report and go on
unless the late steps rise from 0 to a steady count)". The rule is written for the tap (Task 8).
Task 14 applied it to the tap with the drawing page and reported it as reached (ledger,
"HARD STOP MET"). The reading of the Task 14 review ("correct and conservative", its words): the
first clause holds in each pair (the step is +0.16 to +0.19 ms longer, against a spread of
0.017 ms of the mean step of the runs without the page, 3.082 to 3.099 ms); the word "steady"
rests on one pair with windows. With C1 and C2 of the runs of a search for the cause (below), the runs without the
page span 3.082 to 3.193 ms of mean step (0.111 ms); +0.158 to +0.188 ms is 1.4 to 1.7 times
that span. The windows of C2 from 20 to 60 s have a mean step of 3.042 to 3.119 ms (0 to 10 s:
3.315 ms). The run
stopped the gate (R17). Record 5.1 now quotes plan line 42 (fix wave: done). The ledger holds no
answer of Denis.

The runs of a search for the cause (record 5.5; on 6821c9e7, with windows; one at a time; the
order A, a first B that stopped before its loop, C1, B, C2):

| Run | What changed against "with" | Late steps in 60 s | In the window 10 to 20 s | Mean step, ms | CPU of Chrome |
| --- | --- | --- | --- | --- | --- |
| A | Chrome with no GPU (SwiftShader, back end `webgl2`; about 1.6 animation frames per s) | 1006 | 889 | 3.474 | 879.9 s, 11.7 cores |
| C1 | no page, no tap (after A) | 6 | 6 | 3.106 | — |
| B | Chrome on the GPU, the window minimised (about 1 view frame per s) | 9 | 9 | 3.121 | 7.3 s, 0.10 core |
| C2 | no page, no tap (the last run) | 320 | 319 | 3.193 | — |

The "with" runs of record 5.1 used 0.31 to 0.32 core of Chrome. What these runs show, and what
they do not show (record 5.5, 5.7):

- B: with a page that got each message but drew about one frame per s, the plant had 9 late
  steps, all at 10 to 20 s. B does not separate the draw on the GPU from the CPU work that comes
  with each draw.
- A: a load on the CPU alone can make late steps. A does not show whether the late steps of
  "with" come from the CPU or from the GPU: its CPU load is about 38 times that of "with".
- C2: a run with no page and no tap had 320 late steps, 319 of them at 10 to 20 s (largest step
  8.84 ms; 60.80 s of wall time for 60.48 s of sim time). The system journal shows no job of
  this session at that time. The runs without the page in this session have 0, 3, 4, 6 and 320
  late steps. So the reference has bursts too, and the comparison of 22, 31, 43 with 4, 3, 0 has
  no clean reference.
- In each run that has late steps (A, B, C1, C2, "with 3"), the window 10 to 20 s has the most.
  Why is not measured.
- The cause of the late steps and of the longer step with the page is not found. The part of the
  CPU of Chrome and the part of the shared GPU are not separated.

### 18.6 Deferred minor findings

The "minor (deferred ...)" lines of the ledger and the open minors of the reviews, for the
triage of the final review, by file area. "(final wave)": the ledger marks the item "FIX in the
final wave"; "(before merge)": the ledger marks it "FIX before merge".

Core (`src/hydrosandbox/export/scene.py`, `tests/export/test_scene.py`):

- (before merge; fix wave: done) The docstring of the hand case says "z (starboard)"; +z is down
  (Task 2).
- `atol=1e-15` of the hand case has no stated reason; the MiniPOC has no hand case (Task 2).
- The docstrings of `outside` and `Posed.pose` are not exact: a thing that is not given is
  checked at 0 (Task 6).

Plant (`ros/src/hs_plant/`, `ros/README.md`, `ros/tests/`):

- (fix wave: not in the wave; the final review: the tap takes the epoch from the truth, and
  `test_a_reset_starts_the_channels_again_with_the_truth_before_the_run` covers it) At a reset,
  the truth of the new epoch goes out before the `PlantRun` of the new epoch (`plant_node.py`,
  `_on_reset`): publish the run first (Task 3).
- A second plant process gives a reader two latched messages (a README sentence); a pause call
  that does not change the value publishes nothing (a README footnote) (Task 3).
- `ros/tests/test_convert.py` now needs the GPU and `HS_STORE`; the header comment of
  `PlantRun.msg` (Task 3).

Server (`live.py`, `protocol.py`, `session.py`, their tests):

- `_channel_s` has no count limit (Task 5).
- A pose of a new epoch can reach a page one message before its `live_run`; the page accepts it
  (Task 5).
- The slow-page test has wall-clock bounds (Task 5). Fix wave: the bounds of 0.5 s are 1.5 s,
  and the count of poses is `< 5` (B7). The other wall-clock bounds of B7 stay:
  `test_live_session.py` (`< 2.0 s` two times, 0.2 to 2.0 s, `< 1.5 s`, and `< 100` batches in
  2 s), `test_tap_start.py` (`< 1.0 s`, 5.0 to 6.5 s two times, `< 1.5 s`), `test_tap_link.py`
  (`< 2.0 s` after a sleep of 0.5 s), `ros/tests/test_studio_tap.py` (`< 3.0 s`) (final review
  B7).
- A late `PlantRun` of a lower epoch (a pause just before a reset) sets the epoch of the tap
  back for one message, and the server drops its samples two times. A lower epoch from
  `PlantRun` is also how a new plant process shows, so the two cannot be told apart
  (`tap/core.py`; final review B, a note).
- `during(tap, 0)` of `test_app.py` waited zero seconds (Task 4); the test now waits 0.1 s.
- A restart whose new times stay above the old largest time is not seen; a page that never reads
  stops the craft path for up to 30 s (Task 5; 18.4 items 12, 13).

Tap logic (`tap/core.py`, `tap/posing.py`, `tap/link.py`, `tap/record.py`):

- (fix wave: done, R40) The words of a failed picture must be true for its three causes, for
  example "the last picture of the craft failed" (`LOAD_ERROR` and its tests) (Task 6).
- A status that comes before the first truth can go two times (no effect: the server replaces
  each status by its name) (Task 6).
- `Recorder.write` after `close` writes frames and no index, with no message; `write` and
  `close` have no lock; `atexit` keeps the recorder alive; a record of 10 min is about 36,000
  frame files and up to 70 MB at the close (Task 7).

Tap node (`ros/src/hs_studio/hs_studio/tap_node.py`):

- The stop can take more than 5 s when the link thread is inside a connect at the signal (18.4
  item 8); a message that the link sends at the instant of the close can be missing from the
  record (Task 8).
- The cause of the 37 late steps of measure set 1 is not measured (record 2.2) (Task 8).

Start of the tap (`tap_start.py`, `__main__.py`, the documents):

- (fix wave: done, R47) `signal.Signals(-code)` raises for a signal with no name, and a failed
  print in `watch_tap` ends the lifespan (Task 9, item 1).
- (fix wave: done, R47) A failed print between `Popen` and `taps.append` leaves the tap out of
  the backstop (Task 9, item 2).
- (fix wave: done, R46) ROS reads the craft path of `-p craft:=` as YAML (" #", ": "): quote it
  (Task 9, item 3).
- (fix wave: done, R47) `stop_taps` does not ignore SIGTERM during the wait of the backstop
  (Task 9, item 4).
- `hs` killed with SIGKILL leaves the server and its tap: say it in the documents (Task 9,
  item 5; 18.4 item 7).
- (fix wave: the documents done; the terminal line not in the wave) The reuse path: a failed
  check shows only the terminal line; the documents say "process id of the server" (Task 9,
  item 6; 18.4 item 11).
- No test for "the tap stops at the same time as the worker" (a mutant lives); the stop tests
  have wall-clock bounds (Task 9, items 7, 8).

Records and scripts (`ros/scripts/`, `scripts/record_live_stream.py`, `docs/validation/studio_live.md`):

- The checked-in driver never ran end to end; its wait for `running` no longer watches the tap;
  `live_minipoc/README.md` has no sentence on `t_s` and `since_s` (a generated file) (Task 10).
- (fix wave: done) Record 5.1 gives words for the hard stop that the plan does not have: quote
  plan line 42 (Task 14). Record 5.5 is now "A search for the cause of the late steps: four
  more runs", and 5.1 points to the run C2 (320 late steps with no page).
- (fix wave: done) Record 5.2 must say which clock offset applies (the offset at the end,
  +0.34 ms; the +140 ms at the start is a busy page, not an offset), and that the gate wrapper
  parses each `live_pose` a second time (Task 14).
- The timings of record 1.4 are one run each (stated in the record) (final review).
- Record 5.1: a window of 10 s is bounded by the 1 Hz timing messages (so 1855 and 2008 to 2010
  steps in a window); `page_gate.py` leaves node and Chrome when `Browser.__init__` raises;
  numbers with no name in `page_gate.py`; a `SimpleNamespace` with a type ignore (Task 14
  review, Minors 3 to 6).

Page, the tree and the panels (`panels/`, `blocks/Tree.svelte`, `live/state.svelte.ts`):

- (fix wave: done, R41) The Diagnostics count shows "5" bare, where 8.1 and 8.3 show "! 1"
  (Task 11).
- The section row shows "running ●", where the mockup has "● running" (Task 11).
- `AFTER_MOST` = 32 has no source (18.7 item 13) (Task 11).
- A new plant at a lower epoch loses its batches before its first pose or run (Task 11; 18.4
  item 14).

Page, the view (`view/`):

- (fix wave: done) The comment of `view/mass_marks.ts` (line 27) says that the core gives the
  totals of the scene only; the real limit is that `live_pose` has no totals (Task 12; 18.4
  item 1).
- A comment at the pick point and at the pivot of a frame Fit (zero angles); the water switch
  only on the row Plant; a faint loft above the water has no tint; no unit test of the class of
  less colour; small allocations at each pose; the e2e files `view.spec.ts` and `pick.spec.ts`
  did not run on a6133a1c (Task 12).

Page, the strip and the plots (`live/`, `live/plot/`):

- The zoom echo compares the minimum only (copied behaviour) (Task 13, item 1).
- `cardData`, `bands`, `scales`, `axes`, `pick` and `pause` of `plot_group.ts` have no caller
  outside the tests (Task 13, item 2). Slice 2 uses them (final review).
- (fix wave: done, R43) The `role="status"` region is made with its first text (Task 13, item
  3).
- (fix wave: done, R45) The Flight card keys on `live.reset`: two new plants in a row at epoch 0
  do not bring it back to live (Task 13, item 4).
- (fix wave: no change, a decision of Denis; 18.4 item 16, 18.7 item 29) The dock does not
  start `drawing.covers()`: the craft is drawn under the Flight card (Task 13, item 5). The
  final review found that the listed fix does nothing (P2).
- (fix wave: done) Two numbers of `Chart.svelte` have no "no source" mark (Task 13, item 6).
  Three numbers now have the mark (`* 6`, 24, `+ 8`), and `PlantPanel.svelte` uses
  `--control-radius`.
- The units are typed again in the page (Task 13, item 7).

e2e (`studio/web/e2e/`):

- `live.spec.ts` does not check the view column of 8.2 for `waiting` and `paused` (Task 14
  review, Minor 7).
- No page test of the held order with batches at the open of a page (the server tests hold both
  orders); no test drives the real uPlot through a wheel zoom, a box zoom or a pan (`Chart` is
  tested on a stand-in, the card on `ChartStub`) (final review P13).
- At the start of Task 14 the tree of the e2e tier failed in `panels.spec.ts` and
  `skeleton.spec.ts`: Task 11 added LIVE and did not run those files. Task 14 moved the pins
  (Task 14 report 1.3). Task 11 had named five pins that would move; three of them did not move
  (`blocks.spec.ts`, `pictures.spec.ts`, `shell.spec.ts`).

After the fix wave (the re-review of 0d3f4f82..486dfdcb, `fix-wave-rereview.md`: no critical
and no important finding; "accepted with residual findings"). These are NOT fixed (R49). The line
numbers are at b926be5e; the code did not change after 486dfdcb.

- F1 (a fault that the fix wave made, with B3; the re-review asks it before the merge).
  `live.py:476-480`, `_expired`, takes the command out of `_open`, but leaves it in `_waiting`.
  `start_tap` (`live.py:360`) still sends it to the tap. So a command that showed "no reply in
  10 s" while the tap opened goes to the tap later, Reset too. Only a command sent during the
  open of the tap can do this. The page has no strip button then (`app.py` reads the messages of
  a tap only after its `open`), so only a client made by hand can do it. Fix: one line in
  `_expired` (`self._waiting = [c for c in self._waiting if c["id"] != number]`), and one
  assert in `test_a_command_fails_at_the_reply_limit_also_while_the_tap_opens`: after the
  failure, `start_tap` puts no `live_command`. 18.7 item 31.
- F2 `tap/core.py:369`: after a failed picture, the `_send_run()` of the good picture runs before
  `_due` is set again (`:371-372`). So one `live_run` with `match: "same"` and the old ids goes,
  then `unknown` with "the tap loads the changed craft file" (`:375`). No frame goes with it
  (poses go in `tick`). Fix: delete the `_send_run()` at `:366` and `:369`, and assert that no
  `same` comes before the load.
- F3 (corrected in this block): the cost line of R39.
- F4: R43 is accepted by the re-review: the mockup of 8.3 draws the strip under the Flight card
  from its left edge, commands first, and the screenshots of the fix wave show that (Reset at
  x = 548 px; in `running` about 200 px empty between Pause and Reset). The words of 8.3 say
  "foot centre": the dated pointer is now at the 8.3 bullet. Not fixed: the comment of
  `live/TimeStrip.svelte:2` still says "at the foot centre". The sentence "no px number added"
  of the fix-wave report is not exact (`.reset` 6 + 12 px, `.time` 6 px, `.live-outside` 8 px:
  old values in new rules).
- F5 (corrected in this block): the word lists of 18.4 item 22 and 18.7 item 11 are now equal.
- F6: the comments of `dropped` and `Ring.lost` in `live/state.svelte.ts` say "holes in the plot
  data of now". They count since the last clear, and the ring keeps 60 s (`RING_S`). The words
  should be "since the last clear".
- F7 (corrected in this block): the sentence of R38 on the first link of a tap.
- F8 `ros/README.md`: the new sentence says "single quotes", but the command block above it
  shows `craft:=<absolute craft file>`. The manual commands (README, `NO_PIXI`, `words.ts`
  `MANUAL`) have no quotes, and in a shell the quotes need `"craft:='<path>'"`. Fix: the block,
  and one sentence for the manual way.
- Outside the range of the re-review: `live.py:126`, `LEVEL_MARK`: a status of level stale gets
  no mark (8.1 says "fault for faulted, stale or an ERROR status", which the build reads as the
  state of the link). With R41 such a status has no count either.

### 18.7 Open points for Denis

Most important first. Each is a decision, with its facts.

1. The late steps of the plant with a drawing page (18.5; record 5.1, 5.5). Choose one: (a)
   take them as a stated limit of slice 1, as the facts are now: the step is 0.16 to 0.19 ms
   longer with the page; the late steps were 22 to 43 with the page, against 0 to 6 in four
   runs without it and 320 in a fifth; the part of the CPU and the part of the GPU are not
   separated. Or (b) look for the cause of the bursts at 10 to 20 s of sim time first: a burst
   also came with no page (C2: 319 late steps in that window), and each run with late steps has
   most of them in that window. The run with 37 late steps of record 2.2 (the tap and the
   reading client, no browser) has its largest step at 14.1 s of sim time, also in that window.
   The SiFly set of the gate waits for this decision (R17).
2. The merge of `studio-live` to `main`: 49 commits before this block, then this block and the
   fix wave of the final review (54 commits in all, 18.1). CLOSED 2026-12-18: merged (Denis: "1"), 56 commits; not pushed.
3. The view at `no tap` with a held pose (R12; 18.2 item 11): the held pose with less colour
   (12.5, P9, as built), or zero joint angles (the 8.2 cell). One line in `drawnPose`.
4. The wall age of a status (R13; 18.2 item 10): a new field of protocol 6 (for example the wall
   time of the last change of each status, as the server sees it; Task 11 report), or no wall
   age in 8.3.
5. `hs.export.outside` as public API of the core (R5): keep it, or make it private and give
   `outside` through another call.
6. The match with a params file (Task 1 report, concern 1; record 1.5). The run files call
   `hs.load(..., params={})`; the worker and the tap call `hs.load(file)`, which takes the set in
   use of the params file. Today no craft file has a params file, so the ids are equal. With a
   params file whose set changes the shape, the tap shows `match: "other"` for a plant of the
   same craft file. A rule is needed: the run file takes the set in use, or the match does not
   see it, or as built.
7. The real record with a fault (18.4 item 4): keep the hand-written faulted state, or record a
   real fault.
8. A least y span of the plots (18.4 item 9): a span (a number with its origin, or "no source"),
   or as built.
9. Reset is one click, with no confirm, and it drops the plot history of the epoch. The page
   shows no `ros2 service call` text of a command (P12; the column "Text form" of 8.4); the hover
   text of a button has the words of the worker (Task 13 review).
10. The strip outside its states (18.2 item 17): as built, or hidden in `no tap` and `stale` also
    while a result shows.
11. The words of the workers with no design text: `NOT_SENT` and `LINK_ENDED` (page), `NO_TAP`
    and `TOO_MANY` (server), the refusal words of a tap (R20), the notes `NO_TRUTH` and
    `RESUMED` (18.2 item 20), and the two notes of 18.2 item 24. The fix wave adds: the three
    texts of `match_reason` (R40), "outside travel: <names>" and "N batches not shown · M
    records lost" (R45), "· no link" (R44), "Start the tap by hand:" (R42, the words of the line
    `NO_PIXI` of 6.4), and "signal N" in the note of an ended tap (R47).
12. When the Flight card shows (R35): while the row Flight is in `live_tree` and the person did
    not close it. The panel card of the row Flight is empty (redesign anti-goal "a control that
    does nothing yet"). A wheel zoom keeps a custom window (for example 24 s) after a reload,
    where 8.3 names 10, 30 and 60 s.
13. `AFTER_MOST` = 32 characters (no source) for the note in a LIVE row (18.2 item 12; the
    form "! N" of the count is built, R41).
14. The rulings of 18.3 that change a rule or a test: R2, R4, R6, R8, R9, R10, R12, R13, R14,
    R16, R22, R24, R25. Keep or take back.
15. The deferred minors of 18.6: for the triage of the final review.
16. Design 15 item 1 (closed by D7). Its two open parts are checked: the solve of `ros` with
    `studio-server` moved 0 versions (record 1.1, 1.2), and the nested `pixi run` from `studio`
    gives a child in `.pixi/envs/ros` (record 1.4).
17. Design 15 item 2 (the display rate). Built: a pose at most each 20 ms of sim and wall time,
    batches each 100 ms, no interpolation. The page client got 44.9 to 45.0 poses per wall s
    (record 2.1). In Chrome: 55.1 to 55.3 animation frames per s and 44.4 to 44.9 new poses
    drawn per s, one view frame for each new pose (record 5.3). The judder is not measured: no
    person looked at the window (record 5.7).
18. Design 15 item 3 (rad or deg). Built: rad, in the Flight card and in the Plant panel. No
    channel in deg.
19. Design 15 item 4 (body axes or a world view). Built: body axes with the water plane.
    `live_pose` has `body_rotation` and the NED position for a later world view.
20. Design 15 item 5 (the flaps on the drawn loft). Not turned. The hinge lines and the flap
    marks move with the frame of their part (Task 12 report). No core function for it.
21. Design 15 item 6 (LIVE as the fifth section, always shown). Built, also with no loaded craft
    (R14). The e2e pins of the tree moved on purpose (Task 14 report 1.3).
22. Design 15 item 7 (the plots at a reset). Built: dropped, with the mark "reset at epoch N".
    A channel whose time goes back also drops the plots, with no mark (R2).
23. Design 15 item 8 (best effort against reliable). Only "with the tap" against "without" was
    measured (record 2.1): +0.011 to +0.025 ms of mean step and +0.004 to +0.017 ms of mean
    publication in each pair; 8 and 7 late steps in total. A reliable reader of the 200 Hz
    topics is not measured (record 2.3).
24. Design 15 item 9 (the router on 127.0.0.1). The run built nothing for it and gives no fact.
    The README says that the router listens on TCP 7447 of each network interface by default
    (the security words of 11).
25. Design 15 item 13 (the match on the shape and mechanism ids). Built. The ids are equal
    between the craft of the run file and the craft file, for the MiniPOC and the SiFly (record
    1.5). The reasons: "the shape differs", "the mechanism differs", "the shape and the mechanism
    differ" (`tap/posing.py`). The case of a params file: item 6.
26. Design 15 item 14 (the origin line). Built: each copied file and each copied test has it
    (Task 13 review).
27. Design 15 item 15 (fcs-webgui `controller-view` after this). The run gives no fact. Your
    choice.
28. Design 15 item 16 (`PlantRun` also on the stand-in side). Not built. The run gives no fact.
    The stand-in has no periods status now (18.2 item 3).
29. The craft under the Flight card and the time strip (18.4 item 16): as built (the person
    uses Fit), or a fit of the view when the dock comes. After the first view only the person
    moves the camera; a fit when the dock comes changes that rule.
30. The rulings of the fix wave (R37 to R48). Keep or take back. R43 moves the strip from the
    foot centre of 8.3 to the left edge of the dock.
31. The residual findings F1 to F8 of the re-review of the fix wave (18.6, "After the fix wave";
    R49): fix them before the merge, or after it. F1 is a fault that the fix wave made: a
    command that showed "no reply in 10 s" while the tap opened still goes to the tap later,
    Reset too. Only a client made by hand can do it, because the page shows no strip button
    before the tap is open. The fix is one line in `live.py` `_expired` and one assert. The
    re-review asks F1 before the merge. F2 to F8 are a code order, two comments and the manual
    commands of the documents.

### 18.8 Whole tier

Whole tier on 486dfdcb (2026-12-18, one run, one job at a time, after the fix wave). Logs and
the runner `run.sh`: `~/claude-scratch/2026-12-18/studio-live/tier/` (`summary.txt` gives the
exit code of each job).

| Job | Result | Wall time |
| --- | --- | --- |
| `lint` | exit 0 (ruff: all checks passed) | 0.13 s |
| `typecheck` | 0 errors, 0 warnings | 71.7 s |
| `typecheck-studio` | 0 errors, 0 warnings | 5.0 s |
| `typecheck-ros` | 0 errors, 0 warnings | 3.8 s |
| the page `check` | 2164 files, 0 errors, 0 warnings | 6.7 s |
| `test-all` | 4552 passed, 4 failed, 1 skipped, 24 xfailed (exit 1) | 974 s |
| the `plant_run` tests (`-m plant_run tests/plant tests/vessels`, with `HS_STORE` and `HS_STORE_SIFLY`) | 22 passed | 14.8 s |
| `test-studio` | 432 passed | 36.1 s |
| `test-ros` | 75 passed | 62.4 s |
| `test-page` | 745 passed in 69 files | 8.3 s |
| `e2e-page` | 59 passed, and 5 passed of the server part | 228.5 s |
| `test-reference` | 19 passed | 1111 s |

The 4 failures of `test-all` are 4 tests of `tests/test_cli_kept.py` (`tier/test-all.log`, the
`FAILED` lines). The file builds the namespace of `hs studio` by hand with no `live`, so
`src/hydrosandbox/cli/studio.py:81` raises `AttributeError: 'Namespace' object has no attribute
'live'`. The cause is Task 9, which added `--live`. `test-all` runs one time, at the end (L8), so
no task saw it. Commit b926be5e adds `live=False` to the namespace of the test; the file then
gives 13 passed. `test-all` did not run again after b926be5e (R50).
