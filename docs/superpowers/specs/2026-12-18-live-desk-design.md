# The live desk: fcs-webgui in this repository, fed by the plant through ROS

Date: 2026-12-18. State: APPROVED by Denis 2026-12-18 ("ok"), with decisions D1 to D13. Plan of slice 1: `docs/superpowers/plans/2026-12-18-live-desk-slice1.md`. It replaces the page part of
`2026-12-16-studio-live-design.md` (slice 1 of that design is on `main`, 40db8a1d).

Words: WG = fcs-webgui at `controller-view` bd78d3b (d4365cf plus the elevator loads work, committed 2026-12-18; the recon read d4365cf). FS2 = fcs-sandbox2. HS = this repository.
Recon reports (facts with file and line): `~/claude-scratch/2026-12-18/webgui-recon/inventory.md`
and `gap.md`. Each "inventory N" or "gap N" below points to a section of these files.

## 1. Intent and the reason

Denis, 2026-12-18, after he saw slice 1 of the studio live design:

- "the view is clearly inferior, and the fact we need a second page is obvious. maybe combining
  them is even nonsense as they have different goals."
- "maybe we can improve fcs-webgui, or move it in this repo [...] by copying it in this repo we
  can break fcs-sandbox2 compatibility."
- "i want to keep the ROS based interface to have modular component."
- "ok B, but make sure it's feature complete against current implementation, articulation, etc".

The studio answers "is this craft defined correctly?". The live desk answers "what do the boat
and its controller do now?". They are two tools. The earlier design put the second tool inside
the first one, and planned to build WG again in seven slices. That was the error of the design.

This design makes WG the live desk of HS. WG is copied into this repository. The copy reads the
HS plant through ROS. The copy does not keep compatibility with FS2.

## 2. Decisions of Denis (2026-12-18), binding

- D1. The live desk is a second page, not a part of the studio page.
- D2. The source is fcs-webgui. It can be copied into HS and changed there.
- D3. The interface between the plant and the desk is ROS.
- D4. Approach B (section 5): the copy drops the URDF path. The core gives the shape and the
  frames.
- D5. The copy is feature complete against WG as it is now. Section 8 is the list.
- D6. The hull is a display-only mesh for now (7.5).
- D7. Setpoints are necessary: to tune, and to see the effect of a tuning. Manual driving of
  the craft (keyboard, gamepad) is a feature to keep. No fallback limits for the manual input.
- D8. Outside services at run time (terrain, imagery, map tiles) stay as in WG.
- D9. Slice 1 of studio live is removed as section 10.1 gives it.
- D10. The sea stays a sum of components in the page, with all components of the plant. He
  remembers a performance problem with the sea of WG ("maybe can be solved"): the cost is
  measured (section 9) before the design of the shader is fixed.
- D11. The controller node gives the document, the step message, the limits of the setpoints
  and its tuning parameters. "The goal is also to expose and visualise the inner workings."
- D12. Setpoints, manual driving, tuning and the two panes are one slice.
- D13. Tuning stays on ROS parameters with the parameter cards of WG ("we still have parameter
  right ? for tuning ?"; "ok"). The open points 6, 7, 8, 12 and 13 of section 12 go as section
  13 and the reply of 2026-12-18 give them: the two legacy cards are dropped; the names
  `desk/web`, `hs desk`, `hs_scene`; one copy commit with an origin line; the scene node loads
  the craft file and checks the layout id; the cause of the late-step bursts is looked for
  before gate 1. A store of tuning values in a file is a later feature, designed with the rule
  that values live in the craft or run files.

## 3. Goals, non-goals, anti-goals

Goals:

1. G1. Each WG feature of section 8 works with the HS plant, or section 8 says why not and who
   decides.
2. G2. One kinematics: the core makes the place of each moving part. The page multiplies no
   joint.
3. G3. Each part of the chain is a ROS node that can be replaced: plant, controller, scene node,
   bridge, page.
4. G4. The plant does not slow down for a view that nobody watches.
5. G5. The same desk can watch a real boat that publishes `/joint_states` and `/tf`.

Non-goals of this design:

- New features (streamlines, record and replay, touch input for manual control). Section 11.
- A change of WG that parity does not need (framework versions, its render stack, its dock).
- A shared code library between the studio page and the desk page.

Anti-goals:

- A second description of the craft (URDF, `.panels` files) beside the craft file.
- Physics in the page (a force from a circulation, a sea height from another rule than the
  core).
- A plant that builds view messages when no reader is there.
- A number with no source.

## 4. Facts that shape the design

From the recon (not run; "wired" means the code is in place and fed, not seen to work):

- WG is about 31 900 lines of code and about 1 116 test cases. 16 600 lines are the render stack
  (inventory 2.3).
- WG talks only to `foxglove_bridge` on a websocket. It decodes each message with the schema that
  the bridge sends. It publishes no topic. It writes with parameters and two kinds of service
  call (inventory 3.1, 3.3).
- The HS plant publishes `/tf` (`map` to `base_link`) and `/joint_states` in the form that WG
  reads (gap 3; checked in `ros/src/hs_plant/hs_plant/convert.py:175-198`).
- `foxglove_bridge` is not in the environment `ros`. Version 3.5.0 is on the same channel (gap
  2.2). A solve with it is not tried.
- WG draws the boat from `/robot_description` (URDF), meshes from the bridge, and one `.panels`
  file per mesh (inventory 3.5). HS has no writer for these (gap 3).
- The core has the shape: `hs.export.scene` gives, for each part, the loft points and faces, the
  lattice corners and the frame; for each frame, the parent, the pivot, the axis and the limits;
  the flaps (hinge line, ring indices), the propellers and the radars (gap 3).
- A flap in HS is not a solid of its own. `pose` turns only the lattice rings of a flap. The loft
  is not turned (gap 3; studio live design 18.7 item 20).
- HS has no hull part. WG draws a hull and uses it in the wake and trail effects (gap 3).
- The loads of each part, the flap loads and the strip values are in `Outputs` of each flight
  step. `Plant.step` drops them (`plant/core.py:217-219`). The circulation of each ring and the
  wake rings are in the engine state. No public flight call reads them (gap 3).
- Measured costs on the plant (gap 4): publication of one step 0.19 to 0.20 ms; a drawing studio
  page +0.16 to +0.19 ms per step. Not measured: a read of the engine fields in a flight, a
  rich-view message, a bridge process, the WG render stack beside the plant on one GPU.
- Late steps came in bursts at 10 to 20 s of a run, also with no page (studio live record 5.5).
  The cause is not found. This item belongs to the plant and stays open.

## 5. Approaches

A. Adapter. HS writes URDF, meshes and `.panels` files. WG stays as it is. Cost: three writers
that HS does not have, a second kinematics in the page (`urdf-loader`), and the FS2 names stay
the contract of HS.

B. Copy and break compatibility (chosen, D4). WG is copied into HS. Its URDF path is replaced by
a scene message that the core makes, and by frame poses on `/tf`. Topic names become the HS
names. Cost: the copy and FS2's WG go apart; a change in one does not reach the other.

C. Keep WG in its repository and add an HS mode there. Not chosen: each HS change needs two
repositories, and FS2 compatibility limits each change.

## 6. The architecture

```
plant node ──┬── /tf (map→base_link), /joint_states, /clock, sensors, actuators   [as today]
             ├── /fcs/plant/run (latched: run file, craft ids, epoch, paused)      [slice 1]
             └── /fcs/view/loads, /fcs/view/flow   (only while a reader is there)  [new]

scene node ──┬── /fcs/scene (latched: the shape of the craft, made by the core)    [new]
(the core,   └── /tf (base_link→each frame of the craft, from /joint_states)       [new]
 no simulator)

sea source ──── /fcs/sea (latched SeaTable; the plant and the desk read the same)  [as today]

foxglove_bridge ── websocket ── desk page (the copy of WG)
```

### 6.1 The scene node (package `hs_scene`, replaces `hs_studio`)

It holds the core and a craft file. It builds the mesh of the craft with the solve of the craft
file (`hs.export.scene(craft, mesh)` needs a mesh, and a mesh needs a solve). It builds no
simulator and uses no GPU.

- It publishes `/fcs/scene` one time (reliable, transient local): message
  `hs_interfaces/CraftScene`. Content, all in body FSD axes at zero angles, in m:
  - frames: name, parent, kind, pivot, axis, limits;
  - meshes: for each part, the frame, the points and the triangles; for each triangle the strip
    index, and the ring index where the core can give one (section 6.2; this replaces the
    `.panels` files);
  - moving surfaces: each flap and each moving panel, with its axis and its triangles (6.2);
  - lattice: ring corners, strip of each ring, part of each ring, and the point of each strip
    on its bound line (for the vortex layer and the wake forcing);
  - controls: for each control name of `/fcs/actuators/command`, the thing that it moves (the
    name in `/joint_states`) and its kind (angle in rad, or shaft speed in rev/s);
  - propellers and radars with their frames (the scene of the core has no VN-300 record; the
    VN-300 values are in body axes and need none);
  - the shape id, the mechanism id and the layout id (see below).
  Note 2026-12-18 (block 14): the "layout id" is built as the `mesh_id` of the solve (`solve.mesh_id`;
  `CraftScene.mesh_id`, `PlantRun.mesh_id`); 14.2 item 1.
- It reads `/joint_states` and publishes on `/tf` the transform from `base_link` to each frame
  of the craft (`hs.export.frame_motion`) and to each moving surface (6.2). The stamp is the
  stamp of the joint state. It publishes at most one set each 20 ms of sim time (the limit of
  `tap/thin.py`, which says "no source"). The page interpolates each frame between two sets, as
  WG does now for the pose of the boat (`poseTracker.ts`).
  Note 2026-12-18 (block 14): the frames go below `base_link_fsd`, not `base_link`: the scene node publishes
  `/tf_static` `base_link` (FLU) to `base_link_fsd` (FSD) and `/tf` `base_link_fsd` to
  `hs/<name>`, the whole pose of each frame and moving surface (plan, global constraints). When
  no set went out for 1 s of wall time, the newest set goes out again with its stamp (ruling
  R-T8, no source). 14.2 items 2 and 3.
- It reads `/fcs/plant/run` and compares the ids. `PlantRun` gets one new field, the layout id (a
  digest of the layout of the solve in use). Without it, a scene built with another solve
  passes the check and the paint shows wrong strips with no error. When an id differs, the node
  publishes a diagnostic status with level ERROR and the reason. The desk shows `/diagnostics`.
- The code of `studio/server/hydrosandbox_studio/tap/posing.py` and `thin.py` moves into this
  package. It keeps its tests.
  Note 2026-12-18 (block 14): `thin.py` moved as it is; the class `Posed` of `posing.py` is now in
  `hs_scene/build.py`.

The page reads `/tf` for all frames. So `rviz` and Foxglove also see the frames of the craft.

A real boat that publishes `/joint_states` and `/tf` (`map` to `base_link`) needs only the scene
node and a bridge (G5).

### 6.2 Moving surfaces as solids, and the cell of a triangle (new in the core)

`frame_motion` gives the frames of the frame tree only. A flap and a moving panel turn only
inside `pose`, on the lattice (`scene.py:587-602`, `757-771`); the drawn loft does not turn. WG
draws a flap as a mesh below a joint. For parity (D5), three things are new in the core. They
are geometry only; no load changes.

Note 2026-12-18 (block 14): the three functions take the scene of the core (`hs.export.moving_faces(scene)`,
`hs.export.face_cells(scene)`, `hs.export.surface_motion(...)`, `export/surfaces.py`), and the
rule of the cell and of the flap faces is ruling R-T4b, not the span station and the hinge ends
of the text below (14.2 item 4).

- `hs.export.moving_faces(craft, mesh)`: for each flap, the faces of the loft of its part that
  are aft of the hinge line of the layout, between the two ends of the flap; for each moving
  panel (the SiFly elevator is two of them, `sifly.py:169-170`), the faces of its strips, with
  its pivot axis.
- `hs.export.surface_motion(craft, mesh, angles)`: the turn of each flap and each moving panel,
  the same turn that `pose` applies to the lattice. The scene node puts it on `/tf`.
- The strip of each loft triangle, and its ring where a rule exists. The scene of the core has
  no such index today (`scene.py:185-197`). The strip comes from the span station of the
  triangle. The ring needs a rule from the chord place of the triangle to a ring; the builder
  states it in the docstring with a test. Where no rule fits (a tip cap), the triangle has no
  ring and the paint by ring leaves it plain.
  Note 2026-12-18 (block 14): superseded by ruling R-T4b. The first rule of the builder, "the nearest ring centre",
  put 82 of the 1760 MiniPOC `front_foil` quads in the wrong strip beside the narrow strip 0.
  The cell of a face is the ring whose quad holds the face centroid in its plane, else the ring
  with the smallest in-plane distance to its quad; the strip of the face is the strip of that
  ring. A flap face is a face whose cell strip is in the flap row, aft of the hinge line and not
  an end face; a moving panel face is a face whose cell strip is in the panel, end faces
  included. So the MiniPOC flap is drawn to the end of its last flap strip, not to the hinge
  ends of the layout.

Known limits: the loft has a break at the hinge line when a flap turns, as in WG. A flap over
two elements of a part (MiniPOC, inboard and outboard) has one hinge line; the turned faces can
open a gap where the elements meet. A loft face that the hinge line crosses goes to one side by
a rule that the builder states with a test.

### 6.3 The view topics of the plant

Two new topics. The plant builds and publishes one only while its count of readers is above 0,
and at most each 50 ms of sim time (20 per s, the rate of `/fcs/vortices` of FS2: FS2 README
line 324; no other source).

- `/fcs/view/loads` (`hs_interfaces/ViewLoads`): for each part, the wrench about the origin of
  its frame in the axes of its frame, and the strip forces; for each flap, the hinge moment
  (`section_nm`, `lattice_nm`); for each joint, its load (`Outputs.joint_load_of`; the servo
  torques of WG); for each propeller and pod, its load. The values are those of `Outputs` of the
  step. The strip lift coefficient is not in `Outputs`: it is in the drag of the engine, only
  for a part with section tables (`device/drag.py:98-104`); the message has it for those parts.
  The shift of the moment to the frame origin uses `frame_motion`.
  Note 2026-12-30: built for the parts and the strips (`Outputs.frame_loads`): the pose of the
  frame of each part, the wrench of each part about the origin of its frame and the wrench of each
  strip about its quarter chord, all in the axes of the frame of the part. The flaps, the joints, the propellers and the pods are not in the message.
  The flaps and the joints have a topic of their own, `/fcs/view/hinges` (`hs_interfaces/HingeLoads`:
  names, load and lattice value in N m). The page makes no plot field from a message with an array
  above 64 values, so a load in `/fcs/view/loads` cannot be in a plot.
- `/fcs/view/flow` (`hs_interfaces/ViewFlow`): the circulation of each ring, the corners and the
  circulation of the wake rings and of the patches. This needs a public read of the engine
  fields from a flight state (today `DeviceEngine.fields` is called only by `march`). The wake
  corners are in body axes (`reference/step.py:720-729`). The ring order is the order of the
  lattice of `/fcs/scene`. The message has a size limit that the builder sets from the largest
  craft (FS2 had 1 MB for its vortex message; no other source).
  Note 2026-12-30: built. The public read is `Plant.start_flow` (`State.start_flow`, `Engine.start_fields`): it
  starts a copy on the device, and the node reads it after the next step. The message has the nodes of the wake
  one time (two rings side by side have two corners in common), and the corners of the lattice rings at the
  angles of the step. The patches are not in it: a patch has the circulation of its strip at the trailing edge, so
  the page gets the same net lines from the trailing edge and the first nodes of the wake. There is no size
  limit: the length of the wake sets the size, and the largest craft (POC) has approximately 210 kB.

The plot path of WG subscribes to every topic that the bridge shows (`telemetry.ts:124-131`).
With that, the two view topics always have a reader and the rule above does nothing. So the
copy changes the plot path: the list of fields comes from the schema of a topic, and the page
subscribes to a topic only while a plot, a card or a layer uses it.

Both need a measure before they are accepted (section 9, gate 2): the cost of the read and of
the message for each step where they are due, on the MiniPOC and the SiFly.

No velocity field is published. Streamlines are not in this design (section 11).

### 6.4 The bridge

`foxglove_bridge` in the environment `ros`, port 8865 (the WG default), with the capabilities
that the page uses: parameters, services, client publish (for the setpoint, section 7.3). The
`assets` capability is needed only for a display mesh of a hull (section 7.5). First check: the
solve of `ros` with the bridge moves no version of a package that the plant uses.

A browser client of zenoh in place of the bridge is not in this design. It is not tried and
its fit with ROS types is not known.

### 6.5 The page: `desk/web`

The copy of WG lives in `desk/web`, beside `studio/web`. It keeps its own versions (Svelte 5.43,
SvelteKit 2.49, three 0.186; gap 6.3) and its three patches. It uses npm as the studio page
does. No code is shared with `studio/web` at the start.

The copy is one commit of the tree of the source commit, with an origin line in
`desk/web/README.md` (repository, branch, commit). The history stays in the old repository.

Removed in the copy (legacy of the telemetry tool and of FS2, inventory 1.2 and 3.7): the
CANopen rows and parameter files with `src/routes/api/params/`, `canopen_flash.py`, the two mock
servers, the stale `doc/*.rst`, the JSON simulator card, the dead components, the four unused
dependencies, the script that copies the pycontrol fixtures. With the server routes gone, the
page builds with `adapter-static`.

Note 2026-12-18 (block 14): two of the four dependencies went (`@mcap/core`, `yaml`); `postprocessing` and
`@internationalized/date` stay as peers that other packages need. `@sveltejs/adapter-auto` also
went. The agent and tool files of WG went too (ruling R-T9: `CLAUDE.md`, `GEMINI.md`, `.mcp.json`,
`.gemini/`, `.rtk/`, `docs/superpowers/`). 14.2 item 6.

### 6.6 One command

`hs desk <craft file>` starts the bridge and the scene node as children in the environment `ros`
(the start, the four checks and the stop of `tap_start.py` move here), serves the built page,
and opens the browser. It starts no plant, no router and no controller. `hs studio --live` is
deleted.

## 7. What changes in the page

### 7.1 The boat (replaces `description.ts`, `Robot.svelte` and the URDF loader)

The page builds one three group for each frame of `/fcs/scene`, puts the meshes and flap meshes
below their frames, and sets each group from `/tf`. `urdf-loader` goes. The overlays hang below
the frame groups as they hang below the URDF links now. The frame `base_link_fsd` is not needed:
the scene is in body FSD.
Note 2026-12-18 (block 14): the page reads the frames below `base_link_fsd` (6.1 note). Each frame of the scene has
its origin at the body origin with FSD axes (the FS2 links had theirs at the joint): an overlay at
a joint needs its point from the scene (the range cones use `SceneRadar`). The propellers are
fixed discs from `ScenePropeller`.

### 7.2 Names

The page reads the HS names: `/fcs/sensors/<name>` (`Vn300Sample`, `RadarSample`),
`/fcs/actuators/command` and `/state`, the epoch of `/fcs/plant/truth`, `/fcs/plant/reset`. A
radar has its frame from `/fcs/scene`. Its beam angle is in the run, not in the craft
(`a121.py:217`), and the scene has a boresight only: `PlantRun` gets the beam angle of each
radar, for the range cones. The row clock of
the plots also accepts a top-level `stamp` (the HS messages have no `header`; gap 3).
Note 2026-12-18 (block 14): the page takes the epoch from the latched `/fcs/plant/run` (the plant sends it again at
each reset), not from `/fcs/plant/truth` (ruling R-T11c). `PlantRun` has `radar_names` and
`radar_half_angle_rad`, one half angle for each radar: the cone of the core is round (ruling
R-T6).

### 7.3 Setpoints and manual input

Note 2026-12-19: the text below that says the page publishes the topic `/fcs/controller/setpoint`
in slice 4 is NOT true now. The approved controller desk design
(`2026-12-19-controller-desk-design.md`, 4.3 and 4.4) keeps the parameters of the node that
matches `fcs_*_controller`, as in fcs-webgui. The topic `/fcs/controller/setpoint` is for the
contract node only. With no controller node, the manual input is off and the page says why (D7,
pinned by a test in `desk/web/src/lib/vessel/manualInput.test.ts`).

WG writes parameters of a node `fcs_*_controller`. HS has the topic `/fcs/controller/setpoint`
(`TrackingSetpoint`; controller node design). The page publishes this topic through the bridge.
The Flight card targets, the keyboard and the gamepad write the same message. This is the first
topic that the page publishes. The contract node reads the topic reliable and transient local
(FS2 `contract.py:53-54`); the QoS of a publisher of a bridge client needs a trial in slice 4.
The MiniPOC loop has no reader of this topic: the targets and the manual input show only while
the topic has a reader. Manual driving: the person steers with the setpoint (surge speed, turn
rate, height) while the controller flies the craft; the page sends no actuator command. The
limits of the manual input in WG come from the parameter descriptors of the controller. The
fallback numbers of WG (`manualInput.ts:28-45`, no source) are deleted (D7): with no limits from
the controller, the manual input is off and the page says why. So the controller must publish
the limits of each setpoint (7.7).

### 7.4 The sea

The plant publishes the sea in use on a new latched topic `/fcs/plant/sea` (`SeaTable`; studio
live design 7.2). The page reads it. So the page shows the sea of the run file when nobody
publishes `/fcs/sea`. The page draws the sum of the components with the rule of the core
(`sea/sea.py:414-428`: phase sign and deep-water wavenumber). The WG rule `sea.ts:63` has the
other phase sign; it is replaced.

Two differences of WG go (D10):

- The WG shader has 64 component slots (`surface.ts:12-15`). The gate seas of HS have 225 and
  450 components. The copy puts the components in a data texture, so the count has no fixed
  limit. Near the craft the shader uses all components. Far from the craft it can use the
  largest ones only; the distance and the count are numbers that the measure of section 9 sets.
- The plant takes a new table at any time and fades to it over 5 s (`plant/core.py:193-202`).
  `/fcs/plant/sea` gives the table before, the table after, the start time of the fade and its
  length. The page blends with the same rule.

A test holds the page to the core: heights at fixed points and times from `Sea.height_m`, in a
fixture file that a script of the repository writes, against the height function of the page.

The cost on the GPU of 450 components is not known. Gate 3 (section 9) measures it beside the
plant. If the plant does not keep its step, the count far from the craft goes down; the sea
near the craft keeps all components.

The Sea card of WG changes the parameters of the node `fcs_waves`. HS has no sea node (tests and
gates publish the sea). For parity, a small node `hs_sea` holds the sea parameters (the fields
of the sea design: spectrum, height, period, direction, spread, seed) and publishes `/fcs/sea`
when one changes. The Sea card reads these parameters; a `SeaTable` has no such fields.
Note 2026-12-30: built (`ros/src/hs_scene/hs_scene/sea_node.py`). The parameters are in the side bar. The
Sea card shows the sea in use, from its waves, and not the parameters.

### 7.5 The hull

HS has no hull part. WG draws a hull mesh and uses it in the wake and the trail. For parity, a
craft file can name a display mesh: a file (glb) and a frame. It has no part in a solve. The
scene message gives its path; the page gets the file through the `assets` capability of the
bridge. Section 12, item 3.

### 7.6 Loads, paint, vortices, wake

- Force arrows (key F) read `/fcs/view/loads`. Note 2026-12-30: built, one arrow for each part. The
  load is that of the lattice and the section drag, with no buoyancy, weight or inertia. The scale
  goes with the size of the craft (`arrowScale`).
- Hinge torques (Actuators pane) read the flap moments of `/fcs/view/loads`. Note 2026-12-30: built.
  The pane reads `/fcs/view/hinges`: the load of each joint, flap and moving panel, its peak, and the
  lattice value of a flap. It is the load that a drive gets (`hydrosandbox.plant.load_of`).
- Panel paint (key G) colours each triangle by its strip (strip force, strip lift coefficient)
  or by its ring (circulation). A load by ring is not published: the lift corrections of HS act
  on a strip, so a ring load is not a value that the simulator uses.
  Note 2026-12-30: built. Key G goes through off, the force of each strip per metre of span, and the lift
  coefficient of each strip (`ViewLoads.strip_cl`, the value that the section tables read). A flap has the
  colour of its strip, so there is no tint for each flap. The circulation by ring is the third
  state (built with the vortex layer, from `/fcs/view/flow`): it is a value of the lattice, not a load.
- The vortex layer (key B) draws the edges of the rings of the lattice and of the wake, with the
  colour from the circulation. The kinds of FS2 (bound, joint, trailing leg, buffer) do not
  exist in a ring lattice; the legend becomes: lattice, wake, patch.
  Note 2026-12-30: built. Each line has its net strength, the difference of the rings on its two sides. The
  legend has the colours and the range, with no list of kinds. The option "raw per horseshoe" of FS2 is removed: there are
  no horseshoes. The record is `docs/validation/live_desk.md` section 8.11.
- The wake effect of WG computes a force for each lifting-line panel from its circulation
  (`forcing.ts`). In the copy it reads the strip forces of `/fcs/view/loads` and the strip
  points of the scene. No force is computed in the page.

### 7.6.1 The elevator loads tool (bd78d3b)

The chip "elevator loads" opens a panel that keeps, for each strip, the least and the largest
force and moment with their times, and writes analysis files in a CAD frame that the person
sets for each wing. It reads `/fcs/structural_loads` (schema `fcs.structural_loads.v1`): for
each strip a force and a residual moment at a reference point, the two ends of its bound line,
and a frame for each wing. In the copy it reads `/fcs/view/loads`, which then also has, for each
strip, the reference point and the two ends. Not checked: whether the core has a moment for
each strip (it has the strip force). If it has none, the tool gets the force only and says so.
The names `elevator_P`, `elevator_C`, `elevator_S` are fixed in the tool; the copy takes the
parts from the scene. The frame preview hangs below the frame group of the part.

Note 2026-12-30: built. The core has a moment for each strip, so the tool has the force and the
moment. The scene gives the reference point and the two ends of each strip. The tool shows the
elevator parts that the lattice has: `elevator`, or port, centre and starboard.

### 7.7 Controller and Inspector panes

Note 2026-12-19: the limits of each setpoint reach the page as the parameter descriptors of the
node `fcs_<vessel>_controller` (controller desk design 4.3), not through the contract node. The
documents of these panes: see the controller desk design.

They read `/fcs/controller/document` and `/fcs/controller/step`. The page code is kept as it
is. They show the inner workings of the controller (D11): the diagram of its blocks with the
values of each tick, the history, the forces table, the pole map, the matrices.

No HS node publishes these topics today: the FS2 node `fcs_<vessel>_contract` (branch
`hs3-contract`) reads the plant and the setpoint and writes the actuator command only. The
controller node design left the document out (`2026-12-16-controller-node-design.md:161`); D11
takes that back. The contract node gets what the full FS2 node `fcs_<vessel>_controller` has
(`controller.py:82-86`):

- the latched document and the step message of each tick;
- the limits of each setpoint (for the manual input, 7.3), in the document or as parameter
  descriptors, as the full node gives them;
- its `tuning.*` parameters, so a tuning can change while the loop runs. Not checked: which
  tuning the contract node can change with no new start.

This work is in FS2, on the branch `hs3-contract` (local, not merged, waits for the review of
Denis). The message `ControllerStep` must be in a package that the HS environment `ros` builds.

### 7.8 Other

- The attitude widget and the camera aim use the scene (meshes and their bounds), not the fixed
  `minipoc.glb`.
- The reset chip calls `/fcs/plant/reset`. Pause and step are new (section 11).
- The parameter sidebar of WG shows four fixed groups: `fcs_waves`, the simulator card, CANopen,
  and nodes that match `fcs_*_controller` (`AppSidebar.svelte:15-19`). No HS node matches. The
  copy shows `hs_sea` and each node of a list in the page config that has parameters that can be
  written.
  Note 2026-12-20 (controller desk, final review): since 4b2857fb the side bar also shows a card
  for each `fcs_<vessel>_controller` node that the bridge lists (the note of 2026-12-19 in 14.5
  item 6).
- The default plots and stat cards name FS2 topics (`graph-config.ts:12-50`). The copy names the
  HS topics. The plot "Fz by part" reads `/fcs/view/loads`.
  Note 2026-12-30: it reads `/fcs/view/parts` (`hs_interfaces/PartLoads`: the force of each part in body axes,
  each 50 ms, only with a reader), because the plots take no array above 64 values.
- The plots keep 6000 rows (`telemetry.ts:27`): 30 s at the 200 per s of the HS plant. The copy
  keeps the rows of the largest window (60 s) at the row rate.
  Note 2026-12-18 (block 14): the rows come at most each 20 ms (`ROW_PERIOD_S`), not for each step: rows kept =
  ceil(60 x min(1 / `dt_s`, 1 / `ROW_PERIOD_S`)) = 3000 for the MiniPOC (ruling R-T11a).
- The Plant pane of WG shows the aux signals of the FS2 plant (vent speed, Wagner and Sears
  states, hinge lag, servo torques; with unit, range and colour ramp of `AuxOutput`). HS has
  other values. The pane shows the fields of the two view topics; each field has its unit in
  the message definition. The FS2 signals with no HS value are not shown.
- The diagnostics rows are new page code (the rows of `studio/web` are deleted with slice 1 of
  studio live).
  Note 2026-12-18 (block 14): a chip in the toolbar shows an ERROR or WARN status with the pane closed and opens the
  pane (ruling R-T11b); a node with no message for 3 s is STALE (no source). Note 2026-12-18
  (block 14): the chip does not show STALE yet; a grey STALE state is ruled for the final wave
  (14.5, item 15).
- Saved browser settings of WG (layout, viewer, quality, location, terrain token, plot
  settings) do not carry over: the desk has another origin.
- Terrain, imagery and map tiles from outside services stay as in WG. Section 12, item 5.

## 8. Feature parity (D5)

State: SAME = the code is kept and its data has the same form; FED = kept, new data source;
CHANGED = the code changes; DROPPED = not in the copy. The WG features are those of inventory 4.

| WG feature | State | With HS | Slice |
|---|---|---|---|
| Dock, presets, saved layout, dev flags (`?port`, `?layout`, `?wakeprof`), help (H, ?) | SAME | — | 1 |
| Plots of any topic, editor, windows, zoom | CHANGED | row clock accepts `stamp` (7.2); subscribe on use (6.3); row count (7.8) | 1 |
| Default plots and stat cards | CHANGED | HS topic names (7.8) | 1 |
| Connection chip, ONLINE / PARTIAL / OFFLINE | SAME | — | 1 |
| Map anchor and the re-anchor at 15 km or on land | SAME | — | 1 |
| Attitude widget | CHANGED | draws the scene (7.8) | 1 |
| 3-D viewer, sky, clouds, terrain, seabed, underwater, render polish, graphics settings, frame cap | SAME | — | 1 |
| Camera rig: orbit, follow, on board | CHANGED | aim from the scene (7.8) | 1 |
| Boat and its articulation: moving frames (rudder, foil rake, each joint and mount of the craft) | CHANGED | frames of `/fcs/scene` + `/tf` (6.1, 7.1) | 1 |
| Flaps and moving panels turn (the SiFly elevator is two moving panels) | CHANGED | moving surfaces of the core (6.2) | 1 |
| Propellers | SAME | drawn fixed, as in WG with FS2. Note 2026-12-18 (block 14): CHANGED: fixed discs from `ScenePropeller` | 1 |
| Hull | FED | display mesh of the craft file (7.5) | 1 |
| Flight card: attitude, speed, yaw rate | FED | `Vn300Sample` | 1 |
| Sensors pane, range cones | CHANGED | `RadarSample`, radar frames of the scene, beam of `PlantRun` (7.2) | 1 |
| Actuators pane, actuator strip, command ticks, propeller bars | CHANGED | one names/values list; control to thing from the scene (6.1) | 1 |
| Sim reset chip | FED | `/fcs/plant/reset` | 1 |
| Connection states over the viewer | CHANGED | "Waiting for /fcs/scene" | 1 |
| Diagnostics of the plant | new | `/diagnostics` rows (from slice 1 of studio live) | 1 |
| Force arrows by part | FED | `/fcs/view/loads` | 2 |
| Hinge torques | FED | `/fcs/view/loads` | 2 |
| Plant pane (aux outputs) | CHANGED | fields of the two view topics; FS2 signals with no HS value not shown (7.8) | 2 |
| Panel paint (key G), with the tint for each flap | CHANGED | by strip or by ring (7.6); flap tint from the moving surfaces | 2 |
| Servo torques | FED | joint loads of `/fcs/view/loads` | 2 |
| Elevator loads tool: envelope, calibration, frame preview, analysis files | CHANGED | `/fcs/view/loads` with strip points (7.6.1) | 2 |
| Vortex layer and legend | CHANGED | rings (7.6) | 2 |
| Spectral wake with lift | CHANGED | strip forces (7.6) | 2 |
| Trail, spray | SAME / FED | hull from 7.5; emitters from the scene | 2 |
| Sea surface, exact surface (key X) | CHANGED | `/fcs/plant/sea`, core rule (7.4) | 3 |
| Sea card with parameters | FED | node `hs_sea` (7.4) | 3 |
| Setpoints: Flight card targets | SAME (was CHANGED, note 2026-12-19) | parameters of the controller node (controller desk design 4.3) | 4 |
| Manual input: keyboard, gamepad | SAME (was CHANGED, note 2026-12-19) | parameters of the controller node (controller desk design 4.3) | 4 |
| Parameter sidebar: controllers (`tuning.*`) | FED | generic node parameters, when the controller has them | 4 |
| Controller pane, Inspector pane | SAME | from an opened or dropped file: works; live: the contract node (7.7) | 1 / 4 |
| Parameter sidebar: waves | FED | `hs_sea` | 3 |
| Parameter sidebar: simulator (JSON channel) | DROPPED | only the old FS2 Python bridge sends it | — |
| CANopen card, parameter files | DROPPED | firmware of the real boat; stays in WG | — |
| Record and replay | absent in WG | section 11 | — |
| Streamlines | absent in WG | section 11 | — |

After slice 1 the desk does what slice 1 of studio live does, and more. After slice 4 it does
what WG does with FS2, without the two DROPPED rows and without a fed Controller pane.

## 9. Gates and measures

1. Gate 1, before the copy (a spike, thrown away): the bridge in a scratch environment; WG as it
   is (from d4365cf, in scratch) opened on the HS loop. It draws no boat (no URDF), but its sky,
   sea and render stack run. Measure, with the scripts of the studio live gate: plant step time
   and late steps without the page and with it, at each quality tier and frame cap; GPU memory.
   Result: numbers, and the tier at which the plant keeps its step. If no tier keeps it, stop
   and ask Denis. This gate is a lower limit only: with no boat and no `/fcs/waves`, the sea is
   calm and the wake lift, the spray and the hull effects do not run. The same measure runs
   again at the end of slice 2, with the boat effects on.
   Note 2026-12-18 (block 14): no tier kept the step (record `docs/validation/live_desk.md` 3.5). Ruling of Denis:
   the late steps with the page are a stated limit; the render stack stays; no light tier. The
   measure ran again at the end of slice 1 with the boat, as a record only (record section 4).
3. Gate 3, in slice 3: the sea with 225 and 450 components beside the plant: step time, late
   steps, frame rate of the page, at each count of components far from the craft.
2. Gate 2, in slice 2: the cost of `/fcs/view/loads` and `/fcs/view/flow` for each step where
   they are due, with a reader and with no reader, MiniPOC and SiFly.
   Note 2026-12-30: measured (`docs/validation/live_desk.md` 8.8 and 8.11), and on the POC. The SiFly has
   no comparison without a reader for `/fcs/view/flow`.
4. Each slice: the page tests of the copy (`pixi run test-desk`), the ROS tests of the new
   nodes, the core tests of the new functions. The whole tier one time at the end of a plan.

## 10. Slices

1. The desk with the boat: gate 1; the bridge; the copy and its removals (6.5); `CraftScene`,
   the scene node, `flap_faces` (note 2026-12-18: built as `moving_faces` and `face_cells`, 6.2);
   the boat from the scene and `/tf`; names (7.2); the hull; the
   command `hs desk`; the removal of studio live slice 1 (section 10.1).
2. Loads and flow: the two view topics with gate 2; arrows, hinge torques, paint, vortex layer,
   wake.
3. The sea: `/fcs/sea` in the page; `hs_sea`; the Sea card.
4. The controller desk (D12): setpoints and manual driving on the topic; the contract node with
   the document, the step message, the setpoint limits and the tuning parameters (7.7); the
   tuning cards; the Controller and Inspector panes live.

### 10.1 What becomes of studio live slice 1 (on `main`)

A removal of chosen parts in slice 1 of this design, not a revert of the range (the range also
holds the parts that stay; gap 5).

- Stays: `hs.export.frame_motion`, `hs.export.outside`; `PlantRun` and `/fcs/plant/run` (the
  scene node reads it); the pixi feature split; `docs/validation/studio_live.md` as a record.
- Moves: `tap/posing.py`, `tap/thin.py` (to `hs_scene`); the start and stop logic of
  `tap_start.py` (to `hs desk`); the measure scripts (to the gates of section 9).
- Deleted: the package `hs_studio`; `tap/core.py`, `link.py`, `state.py`, `record.py`;
  `live.py`; the live types of the protocol; `--live`; in `studio/web`: `lib/live/`, the uPlot
  copies, `view/live_pose.ts`, `view/water.ts`, the frame groups of `craft.ts`, the LIVE section,
  the dock; the recorded stream; the live e2e; the README section. The studio page returns to a
  viewer of the craft.
- The residual findings F1 to F8 of studio live are in deleted code. They are not fixed.

## 11. Later (not designed here)

- Streamlines. WG has no streamline code in a committed ref (inventory 4.1). A velocity field
  must come from the core and its rule must trace to the corpus.
- Pause and step from the desk (the plant has the services).
- Record and replay; touch input for manual control.
- Shared code between `studio/web` and `desk/web`; one set of framework versions.
- A link from the studio to the desk of the same craft file.

## 12. Open points for Denis

1. CLOSED 2026-12-18. The source commit is bd78d3b: the uncommitted work of the main tree (the
   elevator loads tool, 11 files, about 1 000 lines) is committed there on the word of Denis.
   The worktree `foiler-tracking-grid` was clean.
2. CLOSED 2026-12-18. No streamlines code exists, also not in the uncommitted work. Section 11.
3. CLOSED 2026-12-18 (D6): display only for now.
4. CLOSED 2026-12-18 (D11): the contract node gets them.
5. CLOSED 2026-12-18 (D8): keep.
6. The dropped rows of section 8 (CANopen card and parameter files; the simulator card).
7. The name and the place: `desk/web`, the command `hs desk`, the package `hs_scene`.
8. The copy as one commit with an origin line (6.5), or with the history of WG (`git subtree`).
9. CLOSED 2026-12-18 (D9): yes.
10. CLOSED 2026-12-18 (D10).
11. CLOSED 2026-12-18 (D7): no fallback limits; the controller gives the limits.
12. The scene node loads the craft file with its own solve and checks the layout id against the
    plant (6.1). The other way: it loads the run file (then the desk is started with a run
    file, and a real boat needs one too).
13. The late-step bursts at 10 to 20 s (section 4): look for the cause before gate 1, or after.
    Note 2026-12-18 (block 14): looked for before gate 1 (record `live_desk.md` section 1): the window at 10 to 20 s
    is the host read of `DragCheck._events` while the strip Reynolds numbers leave the drag
    table axis in the dive; the bursts of 37 and 320 late steps did not come in 5 runs. Open:
    a change of that host read (14.5).

## 13. My calls, for Denis to check

- The frames of the craft go on `/tf`, not in a message of HS only (6.1).
- The view topics are built only while a reader is there, at most 20 per s (6.3).
- The page publishes the setpoint topic; no parameter path for setpoints (7.3). REVERSED 2026-12-19: parameters stay (controller desk design 4.3).
- A sea node `hs_sea` for the Sea card (7.4).
- No load by ring; paint by strip or by ring circulation (7.6).
- The copy keeps the versions of WG; no upgrade in the copy (6.5).
- npm for the copy; `adapter-static` after the server routes go (6.5).
- Gate 1 is a spike before any copy (section 9).
- `PlantRun` gets the layout id and the beam angle of each radar (6.1, 7.2). Note 2026-12-18:
  built as `mesh_id`, `radar_names` and `radar_half_angle_rad`.
- The plant publishes the sea in use on `/fcs/plant/sea` (7.4).
- The plots subscribe to a topic only on use (6.3).
- A builder check of this text ran on 2026-12-18
  (`~/claude-scratch/2026-12-18/webgui-recon/builder-check.md`); its points are in the text.

## 14. Built (slice 1, 2026-12-18)

Plan `docs/superpowers/plans/2026-12-18-live-desk-slice1.md`, 14 tasks, branch `live-desk` from
`main` 1b8c9843, run subagent-driven (approved by Denis, "ok subagent"). Ledger and reports:
`.superpowers/sdd/2026-12-18-live-desk-slice1/` (not in git). Records:
`docs/validation/live_desk.md` sections 1 to 5.

### 14.1 What is built

- The cause of the late steps at 10 to 20 s of the MiniPOC trim loop with no page (record 1,
  `ros/scripts/burst_probe.py`): the host read of `DragCheck._events` (`sim/validity.py:281`),
  1.05 ms for each step against 0.022 ms, while the strip Reynolds numbers leave the axis of the
  drag tables in the dive (12.5 to 18.3 s). The bursts of 37 and 320 late steps of the studio
  live record did not come in 5 runs.
- `foxglove_bridge` 3.6.0 in the environment `ros` (12 packages added, 0 moved; record 2).
- Gate 1 on fcs-webgui bd78d3b (record 3) and again on the copy with the boat, a record only
  (record 4): MiniPOC late steps in 60 s without the page 3, 8, 5; low, medium, high at cap 60
  1828, 4727, 6703 (mean step +0.581, +0.823, +0.984 ms against 3.101 ms); SiFly with the FS2
  contract controller 0 without, 2 at low, 73 and 38 at medium, in flight in each run. The three
  stores `vn300`, `radarReadings`, `actuators` get about 1500 `set` calls per s (record 4.4).
- The parity check of the 19 rows of slice 1 (record 5): 10 seen working, 7 seen in part, 2 not
  seen (map anchor; Controller and Inspector panes from a file).
- `loop_gate.gate_realtime` takes the count of the states before the reset call (a race that
  made 2 of 3 page runs void in the first attempt of record 4).
- The core: `hs.export.moving_faces`, `hs.export.face_cells`, `hs.export.surface_motion`
  (`export/surfaces.py`; geometry only, no load changes). Where more than one ring holds the
  centroid of a face (a kink), the cell is the holding ring nearest to the centroid out of its
  plane (final fix wave, ef6b5d33).
- The craft file: `hs.DisplayMesh(file, placement, frame)`, display only, not in the ids; the
  MiniPOC `hull.glb` (8.6 MB) at the identity placement (a measured fit of the keel line to the
  STL, largest difference 1.23 mm; no stated placement in a source).
- `PlantRun`: `mesh_id`, `radar_names`, `radar_half_angle_rad`.
- The package `hs_scene`: the messages `CraftScene` and 7 part messages; `build` from a craft
  file; the scene node (`/fcs/scene` latched; `/tf_static` `base_link` to `base_link_fsd`; `/tf`
  `base_link_fsd` to `hs/<name>` for each frame and moving surface from `/joint_states`; the id
  check against `PlantRun` as an ERROR status that names both ids; unknown names as WARN);
  `desk.launch.py` (scene node and bridge, address 127.0.0.1, port 8865, the display meshes on the
  asset allowlist; the launch ends when one of the two nodes ends).
- `desk/web`: the copy of fcs-webgui `controller-view` bd78d3b (one commit, origin line), less the
  legacy parts (6.5) and the agent files of WG; `adapter-static`. The boat from `/fcs/scene` and
  `/tf` (the URDF path and `urdf-loader` deleted); propellers as fixed discs; the HS topic names;
  the range cones from `SceneRadar` and `PlantRun`; plots that subscribe on use, with 60 s of
  rows; the diagnostics pane and its chip (ERROR, STALE, WARN); the fix of the zoom echo loop of
  `Chart.svelte` (a fault of bd78d3b that froze the page when the plots got rows); no x range of
  zero width reaches uPlot (final fix wave, 0328ff25).
- `hs desk <craft file>` (`hydrosandbox.cli.desk`, `hydrosandbox_studio.desk`).
- Studio live slice 1 removed (10.1): `hs_studio`, the tap, `live.py`, `--live`, the LIVE layer
  of `studio/web`, the recorded stream; the protocol of the studio is version 7.
- `ros/scripts/desk_gate.py` with `--desk` (the page of `hs desk`) and `--sifly`.

### 14.2 Corrections of the design text (each is marked at its place with a dated note)

1. 6.1, 13: the "layout id" is the `mesh_id` of the solve.
2. 6.1, 7.1: the frames hang below `base_link_fsd`; the scene node publishes the static link from
   `base_link`. Each frame of the scene has its origin at the body origin.
3. 6.1: the newest `/tf` set goes out again after 1 s of wall time with no set (R-T8).
4. 6.2: the functions take the scene of the core; the cell of a face and the flap faces follow
   R-T4b ("nearest ring centre" is superseded).
5. 6.1: `posing.py` is in `hs_scene/build.py` (`Posed`).
6. 6.5: two dependencies went, not four; `adapter-auto` and the agent files of WG also went
   (R-T9).
7. 7.2: the epoch comes from `/fcs/plant/run` (R-T11c); the radar fields of `PlantRun` (R-T6).
8. 7.8: 3000 rows for the MiniPOC (R-T11a); the diagnostics chip (R-T11b).
9. 8: the propellers are fixed discs from the scene (CHANGED, not SAME).
10. 9, gate 1: no tier kept the step; Denis ruled it a stated limit.
11. 10: `flap_faces` was built as `moving_faces` and `face_cells`.
12. 12, item 13: looked for before gate 1 (record 1).

### 14.3 Rulings of the run

| Ruling | What | Why | If wrong |
| --- | --- | --- | --- |
| Pre-flight | `desk_gate.py` imports none of the studio live gate scripts; order 1-6, 13, 7-12, 14; `scene.py` in the files of Task 4 | Task 13 deletes them; Task 7 needs the tap layer gone | one import, an orphan file for some tasks |
| Task 2 | bridge `3.6.*` (the plan named `3.5.*`) | 3.5 moved 152 packages (HARD STOP 1); 3.6 moved 0 | a version the design did not name |
| Denis, HARD STOP 2 | late steps with the page are a stated limit; render stack as is; no light tier | "2, as is . the build is very intentional" | - |
| R-T4b | cell = the ring whose quad holds the face centroid in its plane, else the nearest quad in its plane; flap = cell strip in the flap row, aft, not an end face; panel = cell strip in the panel, end faces included | no tolerance number; the right strip at narrow and wide borders; the paint uses the same cell | one function |
| R-T5a | `desk/web` does not copy `minipoc.glb`; the display mesh comes from the craft file folder through `/fcs/scene` (the bridge `assets` capability serves it, 7.5) | one copy of 8.6 MB; the craft file owns its mesh | one more static file |
| R-T6 | `radar_names` and one `radar_half_angle_rad` for each radar | the cone of the core is round (`Footprint.half_angle_deg`) | one more field |
| R-T8 | the newest `/tf` set again after 1 s of wall time with no set (no source), stamp unchanged | a page that connects while the plant waits or is paused saw no flaps | one timer |
| R-T9 | the agent and tool files of WG out; `adapter-auto` out | they steer later agents against the HS rules | restore from git |
| R-T10 | a display mesh that does not load leaves the vessel without it and shows one warning | D6, display only | one branch |
| R-T11a | rows kept = ceil(60 x min(1/`dt_s`, 1/`ROW_PERIOD_S`)) = 3000 (MiniPOC) | 60 s of the rows that the plots keep | one formula |
| R-T11b | the diagnostics store from load; an ERROR/WARN chip opens the pane | an id mismatch must be seen | one component |
| R-T11c | the wake epoch from `PlantRun` | no decode of `PlantTruth` at 200 per s | one store |
| R-T12a | the launch ends when the scene node or the bridge ends | `hs desk` must not serve a page that waits for a gone node | one handler |
| R-T12b | the page build in its own process group, stopped on a stop of the desk | `npm` and `vite` stayed after SIGTERM | one group |
| R-T12c | no `--enable-features=Vulkan` in the gate Chrome | with it no 2-D and no WebGL canvas showed | one flag |

The deferred minors of the reviews are in the ledger
(`.superpowers/sdd/2026-12-18-live-desk-slice1/progress.md`, not in git); the final review sorts
them.

### 14.4 Stated limits

- The plant has late steps with the page open at each quality tier (Denis, record 3.5; again
  with the boat in record 4). Runs that need each step on time are made with no page open.
- The MiniPOC trim loop has no feedback: it leaves its band 7.08 s after a reset and dives
  (`docs/validation/plant_node.md`). The page shows that state.
- The display mesh is display only (D6); the SiFly has none (note 2026-12-20: it has the board now, `vessels/sifly/hull.glb`). The MiniPOC hull placement is a
  measured fit, not a stated placement.
- The scene node thins `/tf` by sim time only: in lockstep faster than real time there is no
  wall-time limit.
- A stamp that goes back clears the pose ring of the page (a reset; on a real boat a clock step
  would do the same).
- The page draws the propellers as fixed flat discs.
- The bridge has no access check and does not check the `Origin`; it listens on 127.0.0.1 by
  default (README, "The live desk"), so a page in a browser of this machine can connect. Its
  capabilities are the default of the bridge, with `clientPublish` (item 18 of 14.5).
- A node that never sent on `/diagnostics` (a plant that did not start) has no row, so the chip
  never shows it as STALE.
- The scene node builds the craft with the parameters of `hs.load`, the plant with `{}`; the two
  are equal today (Task 7).
- In a pause the plant sends no `map` to `base_link` (item 8 of 14.5), and the repeat of R-T8
  sends the newest set that went out: the flaps can lag the boat by up to 15 ms of sim time
  (Task 8).
- Each link of the scene has its origin at the body origin (14.2, item 2); the FS2 links had it at
  the joint. Slice 2 must take this into account for `WingLoadFrames.datum_link_m` and the force
  arrows (Task 10 review).

### 14.5 Open points for Denis

1. The host read of `DragCheck._events` in the dive window (record 1): change it in the core, or
   not.
   Measured 2026-12-19 (record section 6): the read gives most of the ordinary late steps in the
   dive (26 against 1 in 8 runs per arm). Change proposed: `2026-12-19-drag-check-read-design.md`.
   Done 2026-12-19: one-pass read (record 6.4), 1 late step in the dive in 8 runs (26 before).
2. The drawn flap is the set of faces whose cell strip is in the flap row (R-T4b), so it ends
   where the lattice flap ends (strip 0 at the tip has no flap; the step there is the end of the
   real flap). The premise of R-T4a (a drawn flap longer than the lattice flap by the tip inset)
   was wrong and is dropped. Open: only a look by Denis at the flap ends in the picture.
3. The MiniPOC hull placement: a look by Denis (the glb top and width differ from the STL).
4. The INS card shows the VN-300 INS register (0x02, "aligned") as 2.00 in the fixed pink of WG
   (parity): show the HS status field with a colour rule, or keep.
   Done 2026-12-19 (commit "desk INS card: HS sample status name with colour"): the card shows
   the HS sample status name (MEASURED and OK green, COASTING and ACQUIRING amber, INVALID red,
   no source; another value as its number in grey), VN-300 topics only.
5. A radar sample that is NaN shows no cone (WG drew a red cone to the largest range; `PlantRun`
   has no largest range).
6. `fcs_sifly_contract` (an FS2 node) is not in the node list of the sidebar.
   Note 2026-12-19 (controller desk, 4b2857fb): the sidebar shows a card for each
   `fcs_<vessel>_controller` that the bridge lists (the row "Parameter sidebar: controllers"); the
   contract node keeps no card (its name does not match).
7. The trim controller of `hs_plant loop.launch.py` stays after one SIGTERM to the launch group;
   a second SIGTERM stops it.
   Done 2026-12-19 (commits "loop launch: one SIGTERM or SIGINT ends trim_controller" and
   "hs_plant.entry: run_node + sigterm_as_interrupt"): cause: rclpy wakes the executor wait
   before the context shutdown, and SIGTERM had no Python handler. `hs_plant.entry.
   sigterm_as_interrupt` is called in each node main.
8. The plant sends no `map` to `base_link` while it is paused.
   Done 2026-12-19 (commit "hs_plant: a paused plant repeats its newest map->base_link"): while
   it is paused, the plant sends the newest map->base_link again each 1 s of wall time
   (`POSE_REPEAT_S`, no source).
9. The POC craft does not mesh (a `step_ratio` gate fault in its craft file); outside this plan.
10. The desk environment is 1.9 GB with nodejs 24.24 and ruff 0.17.8, newer than the other
    environments.
    Done 2026-12-19 (commit "pixi: env desk without the default feature"): the environment
    desk has no default feature, 1.9G -> 178M (`docs/validation/live_desk.md`).
11. The open points 6, 7, 8 and 12 of section 12 stay as D13 gave them.
12. The articulation, the flaps and the propellers: seen in the picture with a close camera
    (record 5, step 5: MiniPOC flaps and rudders, SiFly elevator panels). At the default camera
    distance the turns are too small to read; with no body pose on `/tf` the page holds the
    oldest set of each frame. The hinge line as the axis of the turn is not measured.
13. FIXED (final fix wave, 0328ff25). Plot data that starts with one row (for example two
    `/joint_states` of another publisher 2 s apart before the plant) gave the x range [t, t];
    for most whole-number t, uPlot 1.6.32 then looped with no end in its axis splits
    (`numAxisSplits`: t + step == t) and threw `RangeError: Invalid array length`, and the page
    showed no new values (record 5). Now `plotView.follow` gives [t - window, t] for one row or
    equal stamps, `pick` and `zoom` ignore a range of zero width, and `Chart` sets the x scale
    only when max > min. A test with the real uPlot (`Chart.uplot.svelte.test.ts`) fails on the
    old code after about 5 s. A plant reset gives no zero width (the first stamp after it is
    that of step 1, not 0: final review).
14. SiFly at medium, cap 60: one interval of 109.2 ms between fresh setpoints, above the stale
    limit of 100 ms (record 4.5; the stand-in did not go to the fallback).
15. DONE (final fix wave, 4ae1493c). The diagnostics chip counts STALE rows (a node with no
    message for 3 s). Its colour is that of the highest of ERROR (red) > STALE (grey) > WARN
    (amber), so a common WARN does not hide a dead plant; its text gives each count that is not
    0 (for example "2 stale · 1 warning"). A node that never sent is never stale (14.4).
16. DONE (final fix wave, ef6b5d33). `FaceCells`: where two rings hold the centroid of a face
    (a kink: SiFly `main_foil` 18 quads, kitefoil 2), the cell is the holding ring with the
    smallest distance out of its plane (a geometry rule, not an order rule); an exact tie still
    goes to the first ring. On the SiFly main foil 9 port quads went from strip 1 to strip 2,
    the strip that holds them by node y. No flap row is on these parts: `moving_faces` does not
    change. Open (seen in this wave, not changed by the rule, cause not looked at): 6 SiFly
    `main_foil` quads near the trailing edge, 2.4 mm outboard of the kink node rows (quads 217
    to 219 and 977 to 979), have a cell strip that is not the strip that holds them by node y
    (2 against 1, 13 against 14); the old rule gave the same.
17. `hs desk` has no `--bridge-address` (README, "The live desk"); a bridge for other machines
    starts from `desk.launch.py` by hand.
    Done 2026-12-19: `hs desk --bridge-address ADDRESS` (default 127.0.0.1) gives
    `bridge_address:=ADDRESS` to the launch and binds ADDRESS in the port check (a listener on
    127.0.0.1 also blocks 0.0.0.0). Only 127.0.0.1 and 0.0.0.0 are accepted: the page of
    `hs desk` connects to the bridge at 127.0.0.1; 0.0.0.0 gives one line of warning (item 18);
    any other address is refused (one line, exit 1). Commit: "hs desk --bridge-address" (git log).
18. The bridge does not check the `Origin` of a websocket (probe 2026-12-18:
    `Origin: http://evil.example` got `serverInfo`) and `foxglove_bridge` 3.6.0 has no parameter
    that limits origins (its 32 launch arguments). A page in a browser of this machine can thus
    connect. The README says to stop the desk when not in use and to open no untrusted page while
    it runs. Open: a check in front of the bridge (for example a proxy in `hs desk` that refuses
    a foreign `Origin`), or keep.
    The bridge has the parameters `capabilities`, `client_topic_whitelist`, `service_whitelist`
    and `param_whitelist`, which limit what a client can do. `desk.launch.py` keeps the default
    capabilities, which include `clientPublish` (probe 2026-12-18: `serverInfo` gave
    `clientPublish, connectionGraph, parameters, parametersSubscribe, services, assets`, and a
    client `advertise` of `/fcs/actuators/command` got no refusal). So any page on this machine
    can publish `/fcs/actuators/command`, `/tf` or `/fcs/scene`, and with
    `bridge_address:=0.0.0.0` any page on a machine that reaches the port. The page of slice 1
    publishes nothing (design 6.4 names client publish for the setpoints of 7.3, slice 4). Open
    for Denis (final review Important 3): drop `clientPublish` until slice 4, then give it with
    `client_topic_whitelist` of the setpoint topic only; or keep the default. The change is
    ready: a probe of a copy of `desk.launch.py` with `"capabilities": ["parameters",
    "parametersSubscribe", "services", "connectionGraph", "assets"]` (a Python list through
    `launch_ros`) gave `serverInfo` with these five only, and the bridge refused the `advertise`
    with the status "Server does not support clientPublish capability" (level 2).

Facts and baselines for the final review (from the ledger):

- `foxglove_bridge` 3.6 accepts only the subprotocol `foxglove.sdk.v1` (`foxglove.websocket.v1`
  gives HTTP 400); the WG client offers both (Task 2).
- `npm run check` of `desk/web`: 1 error, `Ranger.svelte:61`, the same before and after the copy
  (baseline of bd78d3b). `lint-desk`: prettier reports 518 files (532 before Task 9; baseline of
  the copy). `typecheck-ros`: the 4 errors made on this branch are fixed (19693e43); `main`
  1b8c9843 has 46 other errors of the environment in a fresh worktree (Tasks 5 and 13).
- The recorded studio session of the MiniPOC: its `code` digest and the `line` of `solve` moved
  with Task 5 (the `DisplayMesh` lines of `minipoc.py`), not with protocol 7 (Task 13).
- The deferred minors of the reviews: `.superpowers/sdd/2026-12-18-live-desk-slice1/progress.md`
  (not in git), the lines "minor (deferred, final wave)" of each task.

The whole-tier counts of the final tree:

Run once on 2026-12-19 (tree 2d33dcfd; c2906105 changes one type annotation in a test only):

| Tier | Result |
|---|---|
| `lint` | all checks passed |
| `typecheck` | 0 errors (after c2906105; 1 error at `tests/definition/test_display_mesh.py:28` before) |
| `typecheck-studio`, `typecheck-ros` | 0 errors each |
| `test-all` | 4556 passed, 23 skipped, 24 xfailed (798 s) |
| `test-reference` | 19 passed (1006 s) |
| `test-studio` | 295 passed |
| `test-ros` | 127 passed, 2 skipped |
| `test-desk` | 1195 passed (190 files) |
| `check-desk` | 1 error, the baseline `Ranger.svelte:61` of bd78d3b |
| `lint-desk` | prettier reports 496 files (baseline of bd78d3b) |

Denis, 2026-12-19, on the bridge capabilities (item 18): keep the default capabilities as designed
(6.4), with the README warning.
