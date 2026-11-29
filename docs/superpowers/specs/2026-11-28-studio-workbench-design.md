# The studio, slice 1: the workbench

Status: approved by Denis on 2026-11-28.

This design follows the rules of `2026-11-28-studio-principles.md` (P1 to P16). It cites them
by number. The format of a craft is in `docs/write-a-craft.md`.

## 1. Intent and the reason

The workbench is the first slice of the studio. A person opens a craft, edits its text, and
makes the two checks that Denis named: "geometry against cad reference, manually moving
actuator angles".

The reason: the loader refuses what it can refuse. It cannot see a part at the wrong place, a
joint that turns the wrong way, or an incidence that the CAD does not have. On 2026-11-28 the
first check was made by hand for the MiniPOC with scripts (records in
`~/claude-scratch/2026-11-28/studio-recon/minipoc-reference/`). It took an afternoon and it
found a real difference: the simulator turns the front foil 2 degrees nose up and the CAD file
has it at 0. The workbench makes this check in seconds, each time the text changes.

## 2. Decisions of Denis for this slice (2026-11-28)

1. The text is edited in an editor pane inside the studio.
2. The first two checks: the geometry against a CAD reference, and the actuators moved by hand.
3. The reference is a CAD of the whole craft. A Rhino model is a wanted source.
4. A local server and a browser page now; a desktop shell is the goal.
5. The first real session is the MiniPOC. Its whole-craft STEP file and its hull STL are in
   `vessels/minipoc/assets/` (copy approved).
6. The path from the sources to a checked craft is visible; no action is only behind a
   right-click (P16). A scene is saved and applied again (P7).
7. No work for files of an older format (decision 9 of the principles).
8. openNURBS (the library rhino3dm) is the way in and out for Rhino geometry: a Rhino file as
   a reference with its exact surfaces where that is possible, and the built craft written as
   a Rhino file. It is not the geometry engine of the core.
9. The look of the screen: the 3-D view fills the window, and the panels float over it, as in
   the SimScale workbench ("the empty space is filled by the 3d background, the useable space
   is the same").
10. The blocks of the interface come from svgrid (`@svgrid/grid`), which "has multiple useful
    blocks".

## 3. Goals, non-goals, anti-goals

Goals:

- G1. Open a craft with one command and see what the simulator built, in 3-D, with the tree
  and the text.
- G2. Edit the text in the studio; the picture follows; each error is on its line.
- G3. Check 1: a reference under the craft, the distance as colours with a legend, a cut plane
  with both outlines.
- G4. Check 2: sliders move the joints and the flaps; the parts move as the simulator moves
  them.
- G5. A pick in the view, a node of the tree and a place in the text are one selection (P5).
- G6. Each of the two checks has a text form with `hs` (P12).
- G7. The built craft can be written as a Rhino file, to open over the CAD model in Rhino.

Non-goals of this slice: handles in the 3-D view and a part traced over a mesh (slice 2); a new
craft made from nothing in the studio (a person starts from a file; slice 2); runs and results;
the desktop shell; IGES as a reference; a part with a deflected flap drawn on the loft; a face
of a Rhino file as the source of the stations of a part (slice 2; measured as possible on
2026-11-28: an exact cut of a wing from its NURBS faces, 320 points in 1.6 s).

Anti-goals: those of the principles, and two of this slice: a job that can take the memory of
the machine (section 12); a picture that is old with no mark (P9).

## 4. The test of the slice

The slice is done when Denis does this alone, with no agent, on the MiniPOC:

1. `hs studio vessels/minipoc/minipoc.yaml` opens the page. The craft of the files has the
   parts of `vessels/minipoc/define.py` (the test of 7.1).
2. The STEP reference and the hull are under the craft. The distance colours and the legend
   show what the hand check measured (95 % of the surface within: elevators 0.12 mm, rudders
   0.31 mm, front struts 0.5 and 1.0 mm, front foil 2.6 mm), and the front foil has the note
   "turned 2 degrees about the quarter chord".
3. A cut plane across the front foil shows both outlines; the distance between them is on the
   screen.
4. A slider of the rake joint moves both aft units; a slider of a flap turns the flap panels;
   the axis, the pivot and the limits are drawn.
5. He changes `incidence_deg` to 0 in the text. The picture and the distance follow (the front
   foil goes under 1 mm). He undoes it.
6. He makes a fault in the text (a wrong key). The error is on its line with the nearest key;
   the last good picture stays and is marked old.
7. He picks the port rudder in the view. The editor shows the line that makes it, and says
   that it is the port copy of a mirrored piece.
8. `hs export rhino vessels/minipoc/minipoc.yaml` writes a `.3dm` file. He opens it in Rhino
   over his model: the built parts are on their own layers, at the right place.

Measured targets (on this machine). The time starts at the end of the pause after the last
key stroke (250 ms), which is not counted.

| What | Target |
|---|---|
| To the new picture, for an edit that changes no part made from a source file | under 0.5 s |
| To the new picture, for an edit that changes a part made from a Gomboc file | under 1 s |
| From the new picture to the new measures of a changed part (to its source, to the references) | under 2 s |
| A slider move to the moved picture | under 50 ms |
| Open the MiniPOC with its reference, results kept from an earlier run | under 3 s |
| Open the MiniPOC with its reference, nothing kept | under 30 s, with progress shown |

Plan A measures the times of the loader and of the measures. Plan B measures the times of the
page, with time stamps in the messages. A target that is missed is in the results with its
value and goes to Denis; it is not hidden and it does not stop the other steps.

## 5. Approaches

The approach of the studio is in the principles (a local server and a page with our own
scene). Inside this slice, four choices were open. Each has the measurement that decides it
(reports in `~/claude-scratch/2026-11-28/studio-recon/`).

**The editor: CodeMirror 6 (chosen), not Monaco.** Measured bundle: 143 KB compressed with
lint, completion and hover, against 744 KB and a worker for Monaco. CodeMirror gives a syntax
tree in the page (the key at the cursor), transactions that join one undo step, marks that
follow the text, and a diff view. A generic YAML language server is not used: it reads a
formula as "not a number" and it checks one file, not the merged craft. Our loader is the only
source of errors.

**The table: our own grid on the same text document (chosen), not a grid library.** A library
keeps a second copy of the data and its own undo, against P2. The tables have 5 to 60 rows.

**Where the distance is computed: in Python with libigl (chosen), not in the page.** Measured
on a Rhino model of 4.8 million triangles: libigl builds in 4.7 s and answers 1 million points
in 1.2 s, exact in float64; three-mesh-bvh in the page gives equal distances at 6 to 10 µs a
point; open3d is faster but works in float32 (up to 0.6 mm off); trimesh needs 34 s for 10 000
points. So the Python side is fast enough and P3 holds. The page uses three-mesh-bvh for the
pick, the snap and the live cut only.

**openNURBS: the way in and out for Rhino geometry (chosen), not the base of the core.**
Measured from the API of rhino3dm 8.35: it reads and writes `.3dm` with layers and names, and
it evaluates NURBS curves and surfaces. It has no intersection of curves, surfaces or meshes,
no closest point, no mesher, no loft and no boolean: those are in Rhino itself. So it cannot
replace the stations, the loft and the lattice of the core, nor the distance library. What it
gives is exact Rhino surfaces with their names (the STEP path lost the names of the shells),
and a file that Rhino opens.

**Where the studio lives: a new package in this repository (chosen), not a route of
`fcs-webgui`.** About 2 000 lines of the earlier GUI are reusable, 4 % of it; the rest is
bound to ROS, sky and water. With panels that float over one view (decision 9) the dock is
not needed. The line drawing is copied (about 100 lines, with its source commit). The blocks
of the interface come from `@svgrid/grid`, the library that the earlier GUI already uses for
its dock (decision 10; section 9.10).

## 6. The parts and their borders

```
 text files ──► hydrosandbox (core, numpy)          studio server (Python)        page (browser)
 YAML, CSV      craft loader, with text overlays     holds one session             editor pane, grid
 references     references: read, distance           runs jobs, keeps results      tree and path
                scene: arrays of the picture         watches the files             3-D scene, legend
                kept results by identity             one websocket                 sliders, checks
```

- **The core** gets what is a rule of geometry (P3): the reference as triangles in body axes,
  the distance, the arrays of the picture, the motion. Each has a test with no server and no
  page. Each has an `hs` command (P12).
- **The studio server** is a new Python package, `studio/server/hydrosandbox_studio/`. It
  imports the core. The core does not import it. It holds no geometry rule.
- **The page** is `studio/web/` (SvelteKit with a static build, Svelte 5, three.js). It draws,
  edits text, and sends requests. It holds no geometry rule; its three previews (pick, snap,
  cut of triangles) are display.

Libraries: libigl and rhino3dm go in the default environment, beside the OCP kernel that is
there today. Each is optional for the core: one module imports it, inside its functions, and
`tests/test_import_boundary.py` gets one named exception for each (as for OCP and for the YAML
reader). The pixi workspace gets an environment `studio` with the server libraries (Starlette,
uvicorn, watchfiles) and Node for the build of the page. The default test tier gets the tests
of section 10 that need no server.

## 7. Additions to the core

In the layer table of `tests/test_import_boundary.py`: `store` imports no other module of the
package; `rhino` (the one module that imports rhino3dm, inside its functions) imports no other
module of the package; `reference` is above `cad` and `rhino`; `export` may import `rhino`;
`craft` may import all of them; `export.scene` takes a vessel and a mesh, not a `Craft`
(export stays under `craft`).

### 7.1 The MiniPOC in the files

`vessels/minipoc/minipoc.yaml` with its pieces and tables, written as the guide says, with the
aft unit and the front strut as mirrored pieces. `define.py` stays for now (the move of the
MiniPOC project to the files is the second step of the vessel file, not this slice).

The two crafts cannot have one identity. `define.py` mirrors the port front strut and the port
rudder with the rows in the same order as the starboard ones; the mirror rule of the files
puts the rows of a port copy in the opposite order (guide, section 6). The test is then:

- each part of the craft of the files has the sections of the part of `define.py` (leading
  edge, chord, twist, section shape: equal to 1e-12); for `front_strut_port` and `rudder_port`
  the sections are equal in the opposite order; all other records (body, servos, shafts,
  frames, pods, propellers, radar, flaps) are equal;
- one captive case on the reference engine (no GPU) gives the same total force and moment on
  both crafts. The difference is measured in plan A and its bound is written in the test. A
  difference that is not round-off is a finding for Denis, not a number to tune.

If `define.py` has something that the files cannot say, plan A stops at that point and reports
it; it does not add a key by itself.

### 7.2 The key `references`

A reference is a file that is shown and measured against. No part is made from it. It is a top
key, valid only in a top file:

```yaml
axes:
  minipoc_cad:                # x forward from the transom, y to port, z up
    forward: +x
    starboard: -y
    down: -z
    origin_m: [0.85, 0.0, 0.0]

references:
  lifting_surfaces:
    file: assets/minipoc_surfaces_and_points.stp
    unit: mm
    axes: minipoc_cad
    match:
      front_foil: [WingIBPort, WingIBStbd, WingOBPort, WingOBStbd]
      rudder_stbd: [AftStrut#2]
      pod_stbd: []            # the file has no pod: not measured
  hull:
    file: assets/MINIPOC_2m_cut.stl
    unit: mm
    axes: minipoc_cad
    measure: false            # shown; not a target of the distance
```

- `file`: `.stp`, `.step`, `.stl`, `.3dm`. The path is kept; the file is not copied (P1).
- `unit` and `axes`: as for a STEP source.
- `measure` (default true): the built parts are measured against this reference.
- `match` (optional): for a part, the list of the group names of this reference that it is
  measured against. An empty list: the part is not measured against this reference. A part
  that is not in `match` is measured against all groups. A group name that the file gives
  two times gets `#2`, `#3` in the order of the file. A name that is not a part or not a
  group is an error with the nearest name.
- `deflection_mm` (optional): the tolerance of the triangles of a CAD reference. The default
  comes from the size of the model (7.3).

A reference does not change the vessel: the identity of the vessel does not depend on it.
`hs check` checks the key and that the file exists; it does not read the triangles.

### 7.3 Reading a reference: `hydrosandbox.reference`

`read(path, unit, axes, *, budget, deflection_m=None) -> Reference`: triangles in body axes,
metres, with groups.

- A `Reference` has `points (n, 3)`, `triangles (m, 3)`, `group (m,)`, and for each group a
  name, a layer path and a colour when the file gives them; and the tolerance that made it.
- STL: read with numpy (text and binary), vertices welded.
- STEP: through `hydrosandbox.cad.kernel`, the only module that imports OCP. Today that module
  reads solids only, and the MiniPOC file has shells: the kernel gets one new function that
  gives the triangles of each shape of a file (solids, shells and free faces).
- **Units of a tolerance.** `cad/kernel.py` sets the kernel to metres. The default linear
  deflection is 5e-4 of the longest side of the bounding box, in metres (1.0 mm for the
  MiniPOC), with 0.1 rad. A deflection is never a bare number in the code: its name ends with
  its unit. A test pins the triangle count of the MiniPOC STEP in a range (0.5 to 1.5 million;
  872 000 measured with these values): a factor of 1000 in a unit fails it. (On 2026-11-28 a
  value of 2e-5 given in the wrong unit made a mesh of 50 GB.)
- Group names of a STEP file: the reader of the kernel loses the names of shells. The names
  are read from the text of the file, in the order of its `SHELL_BASED_SURFACE_MODEL` and
  `MANIFOLD_SOLID_BREP` items, and the count is checked against the shapes. When it does not
  agree, the groups get the names `shape_1`, `shape_2`, and the result says so.
- `.3dm`: through `hydrosandbox.rhino`. Mesh objects, the faces of Breps and of extrusions,
  and block instances with their transforms. Layers and object names give the group paths and
  names, and the first visibility.
  - A face that is its whole surface (its only loop is the boundary of the surface) can be
    made into triangles by us: points of the exact surface on a grid in its two parameters,
    fine enough for the deflection of the reference. This is used for a face that has no
    stored mesh, and for each face of a group that a part is measured against (`match`), so
    that a coarse stored mesh does not limit the measure. (Measured on one wing: the stored
    mesh has steps of 3 % of the chord.)
  - Every other face uses the mesh that Rhino stored.
  - A trimmed face with no stored mesh is listed by name in the result and is not drawn.
- **The budget.** `budget` is the largest number of triangles (default 6 million). The reader
  counts before it makes arrays where the format lets it, and stops with an `HsError` that
  gives the count and says how to make the reference smaller (hide layers, a larger
  `deflection_mm`). No reader may make more than the budget.

### 7.4 The distance: `hydrosandbox.reference.distance`

`distance(points_body_m, reference, *, groups=None, cap_m) -> Distance`: for each point the
distance to the nearest triangle (no sign), the group of that triangle, and a flag "no
counterpart" when the distance is over `cap_m`.

- Method: exact point to triangle distance in float64 with libigl
  (`igl.point_mesh_squared_distance`), imported only in this module, inside its functions.
  libigl has the licence MPL-2.0 (its core; the `copyleft` sub-module is not used).
- No sign: on a reference with open bodies the pseudonormal sign was right for 86 % of the
  points (measured). The page shows the distance, not a side.
- `cap_m` (default: 5 % of the longest side of the craft): beyond it a point has no
  counterpart. It is grey in the picture and is left out of the statistics; its count is
  shown.
- A `summary(distance, tolerance_m)` gives, for each part: the number of points, the mean, the
  95th percentile, the largest value, the share within the tolerance, the count with no
  counterpart.
- The points of a part are the vertices of its loft (`Mesh.lofts`) at zero joint angles, as in
  the hand check. The two flat end faces of a loft are not measured.
- The error of the measure is not under the tolerance of the triangles of the reference. The
  result holds that tolerance and each display of a distance states it.

### 7.5 The picture as arrays: `hydrosandbox.export.scene`

`scene(vessel, mesh) -> Scene`: what a viewer needs, in body axes, metres, with no joint
motion, as numpy arrays and plain records, one record for each thing with its final name.

- parts: the loft (`points`, `quads`, `tris`, and for each vertex its station row and its
  position around the section); the lattice corners; the outline of the section at each
  station; the hinge line and the span range of each flap; the frame of the part;
- frames: parent, kind, the pivot, the axis, the limits of the joint, the name of its angle
  signal;
- points: `first`, `last` of each lifting part with `le`, `te`, `qc`;
- pods and propellers: the loft of a pod; a disc and an axis for a propeller.

`pose(vessel, mesh, angles) -> Poses`: `angles` maps an angle signal (the angle of a servo, the
angle of a flap) to a value. The result has the rotation and the position of each frame
(`FrameTree.motion`). The page applies them to the things of that frame. That is the motion of
the core, not a second kinematics (P8). The sliders set angles, not commands: a command of the
simulator has a servo with a lag behind it, and the check is about the geometry.

**A flap.** In the simulator a flap angle does not move a panel. It turns the normals of the
rings behind the hinge in the boundary condition (`solver/layout.py`, design 9.1). The picture
must still show a flap that moves, with the right sign. So `pose` also gives, for each flap,
the corners of the rings behind its hinge turned about the hinge line of the core by the flap
angle, and the turned normals. The doc text of the function says that the simulator turns the
normals and does not move the corners. A test compares the normals of the turned rings with
the kinematic normals of the core for the same angle and states the difference.

When a gate fails, the picture is made with `mesh_unchecked` and the failed gate is in the
checks: a person must see a craft that fails.

A craft with no `mesh` key has no plan. The picture then uses a display plan with stated
values (those of the reference boat: step 5 ms, reference speed 6 m/s, range 4 to 10 m/s), and
the lattice layer says "display plan: the file has no `mesh` key".

### 7.6 The text pass as a result, with overlays

Today `hs.craft.load` gives a `Craft` or raises. The page needs the text pass also when the
build fails, and more of it. New work in `hydrosandbox.craft`:

- `hs.craft.read(path, texts=None) -> Text`: the first pass alone. `texts` maps a file path to
  its text; the reader takes a path from this map before the disk (the unsaved buffers of the
  studio). The origin of each value is the same as for a file on disk.
- A `Text` has: the merged description; the tables; the errors of the text (all of them); and
  for each key and each table cell its place: file, line, first and last column of the value
  (today only the first column is kept).
- The origin kind of each number (P6): typed; a formula, with the names it reads and its
  result; read from a source; a default of the key table.
- `hs.craft.load(path, texts=None, store=None, costly="compute")` builds from a `Text`. The
  `Craft` holds its `Text`, and a map from each final name (`rudder_port`) to the key that
  makes it, its piece and its copy.
- An error of the build (a geometry error) carries the `Text`, so that the page keeps the
  places and the selection while the craft does not build.

### 7.7 Kept results and costly steps (P4)

`hydrosandbox.store`: a store of results under the identity of their inputs.
`Store.get(kind, key)`, `Store.put(kind, key, arrays_and_records)`; in memory, and on disk for
the kinds that cost more than a second, in `build/<name of the top file>/kept/`. To delete it
loses nothing.

A costly step is a plain function from documents, paths and arrays to arrays and documents. It
can run in another process. The costly steps:

| Step | Key | Cost today (measured) |
|---|---|---|
| a reference as triangles | hash of the file, unit, axes, deflection, budget | STEP 5 s; a Rhino file of 211 MB 40 s |
| the cut of a STEP solid for a part | the identity of the binding | 24 s (kitefoil wing) |
| the distance of a Gomboc part to its source | identity of the part, hash of the source, its place | 0.9 s for each part |
| the distance of a part to the references | hash of the measured points, keys of the references, cap | under 0.1 s; the search tree 5 s for 5 M triangles |

`costly` of `hs.craft.load`:

- `"compute"` (the default, as today): each costly step runs in the call. `hs check` and
  `hs build` use it.
- `"kept"`: a costly step is taken from the store. When a result that the craft needs to exist
  is not there (the cut of a STEP solid), the load stops with an error that names the step and
  its inputs. When a result that only a measure needs is not there (the distance of a part to
  its source), the load goes on: the `Craft` has no import report yet, lists the measures that
  wait, and the gate `source_position` is "waiting". `hs.craft.measure(craft, store)` puts
  them in.

This is what makes G2 possible on the MiniPOC: the picture comes first, the measures of the
part that changed come after, and a part that did not change is not measured again.

The arrays of the picture are not kept by the identity of a part: the lattice and the loft of
a part depend on its neighbours (junction stations, the snap of a strut foot). The server
sends an array again when its content changed (a hash of the bytes).

### 7.8 Text forms (P12)

- `hs references <top.yaml>`: each reference with its groups, triangle count and bounding box
  in body axes.
- `hs distance <top.yaml> [--tolerance-mm X] [--json]`: the table of 7.4 for each part, and
  for a Gomboc or a CAD part the facts of the description that move it against its source
  (`incidence_deg`, replaced cells). Exit code 0; it is a measure, not a gate.
- `hs pose <top.yaml> --set <name>=<angle with unit> [--json]`: the poses of 7.5 as numbers.
  `<name>` is a servo or a flap; the name of a servo of a mirrored piece without its side sets
  both copies.
- `hs studio <top.yaml> [--port N] [--no-open]`: starts the server as a child process
  (`python -m hydrosandbox_studio`), prints the address on one line, opens the browser. The
  core does not import the server package. When the package is not found, the command says
  which environment has it (`pixi run -e studio hs studio ...`).

### 7.9 The built craft as a Rhino file: `hydrosandbox.export.rhino`

`write(vessel, mesh, path, *, axes, unit)` writes a `.3dm` file of the built craft at zero
joint angles, in the axes and the unit of a CAD model, so that it lies on that model in Rhino.

- One layer for each part under a top layer `built`, with: the loft as a mesh; the outline of
  the section at each station as a closed curve; the points `first` and `last` with `le`,
  `te`, `qc`; the hinge line of each flap.
- A layer `built::frames`: for each joint its pivot as a point and its axis as a line, with
  the name of the frame.
- Each object has the final name of its thing. The file holds the identity of the vessel and
  the name of the top file as text of the document.
- `hs export rhino <top.yaml> [--out FILE] [--axes NAME] [--unit mm|m]`: the default axes and
  unit are those of the first reference of the craft; with no reference, body axes in metres.
  The default file is `build/<name of the top file>/<name>.3dm`.

The file is an output: nothing reads it back (P1).

## 8. The server

One craft (one top file) for each session. Starlette and uvicorn; the page, the websocket and
the files come from one address (`http://127.0.0.1:<port>`). No other network use (P14).

**Two processes.**

- The **server process** holds the session: the folder of the top file; the text of each open
  buffer with its version; the last good `Text`, `Craft`, `Mesh` and `Scene`; the angles; the
  state of the view. It runs the light work itself: `read`, `load(costly="kept")`, `scene`
  (in a thread) and `pose` (at once; it is a few matrix products). A `Craft` and a `Mesh` do
  not cross a process border (they cannot be pickled, and they need not).
- One **worker process** runs the costly steps of 7.7, one at a time. It gets and gives plain
  arrays and documents. It stays alive between jobs and keeps what is slow to make again (a
  reference, its search tree). It has a memory limit (default 8 GB, `resource.setrlimit`).
  "Stop" ends the worker and starts a new one; nothing of the stopped job is kept; what the
  worker held in memory is made again when needed (the kept files on disk stay). A job that
  passes the memory limit fails with a message, and the server stays up.

**The loop of an edit.** The page sends a changed buffer after a pause of 250 ms with no key
stroke. The server reads and loads with the texts of all buffers, under a generation number;
a result that is older than the newest request is dropped. The answer is one `craft` message,
then the arrays whose content changed. Then the server gives the measures that wait to the
worker (the distance of a changed part to its source, to the references) and sends each result
when it comes. Until then the part is marked "measuring" in the legend and in the checks.

**Jobs (P15).** A job has a name, a state, and a fraction only where the code measures one (a
reference read by objects, a distance by parts).

**Files.** The server watches the folder (watchfiles). A file that changes on disk and has no
unsaved buffer is read again. A file that changes on disk and has an unsaved buffer gives a
question in the page (keep mine, take the file). `save` writes the buffer through a temporary
file and a rename. The picture follows the buffers, saved or not; the page marks each unsaved
file. There is no automatic save.

**Messages.** JSON text frames; arrays as binary frames, each after a JSON header that names
it. The page starts each exchange with the version of the protocol.

| From the page | Meaning |
|---|---|
| `open` | the session starts |
| `buffer {path, text, version}` | the text of a buffer changed |
| `save {path}` | write the buffer |
| `angles {signal: value}` | the joints or flaps moved; the answer is `pose` |
| `measure {tolerance, cap}` | start or change the distance to the references |
| `stop {job}` | stop a job |
| `view {state}` | keep the state of the view and the scenes (section 9.8) |

| From the server | Meaning |
|---|---|
| `session {files, keys, view}` | at the start: the files with their text, the key table (keys, kinds, doc texts) for completion and hover, the kept state of the view and the scenes |
| `craft {generation, tree, places, origins, names, errors, checks}` | the result of a read and a load |
| `scene {generation, frames, points, propellers, flaps}` | the records of 7.5 that are not arrays |
| `part {name, hash}` + arrays | the arrays of one part |
| `reference {name, groups, tolerance}` + arrays | a reference |
| `distance {part, summary, notes}` + array | the distance of one part, with the facts of the description that move it |
| `pose {generation, frames, flaps}` | the motion for the angles |
| `job {id, name, state, fraction}` | the state of a job |
| `file {path, text}` | a file changed on disk |

## 9. The page

### 9.1 The screen

The 3-D view fills the window. The panels float over it. The space between the panels is the
view, not a grey background.

```
┌───────────────────────────────────────────────────────────────────────────────────────────────┐
│ ┌ MiniPOC ───────────┐┌ rudder_port ──────────┐  [fit] [top] [side] [front] [ortho]  ┌ Text ──┐│
│ │ filter…            ││ port copy of `rudder` │                                      │aft.yaml││
│ │ ✓ Sources        2 ││ aft.yaml:12           │                                      │12 rudde││
│ │ ✓ References     2 ││ kind  strut           │        reference (ghost)             │13   kin││
│ │ ✓ Values        14 ││ frame aft_rake_port   │        loft, coloured by distance    │14   fro││
│ │ ▾ Parts          9 ││ stations 5 rows       │        cut plane with its handle     ├ rudder.││
│ │   ▾ aft (use)      ││ [show text] [isolate] │                                      │element ││
│ │     rudder_stbd    ││ [fit] [open table]    │                                      │AftStrut││
│ │   ● rudder_port    │└───────────────────────┘                                      │        ││
│ │   front_foil       │                                                               │        ││
│ │ ✓ Frames         5 │                               ┌ Distance ─────────────┐       │        ││
│ │ ✓ Mesh             │                               │ 0 ▁▂▅▇▅▂▁ 2 mm  ░ none│       │        ││
│ │ ✗ Checks  9 ✓ 1 ✗  │                               └───────────────────────┘       └────────┘│
│ └────────────────────┘┌ Joints ──────────────────────────┐┌ Section ───────────┐       x fwd    │
│ ┌ Layers / Scenes ───┐│ rake [====|====] +2.0°  ⛓ both   ││ two outlines 2.8 mm│     y stbd ⟂   │
│ └────────────────────┘└──────────────────────────────────┘└────────────────────┘       z down   │
└───────────────────────────────────────────────────────────────────────────────────────────────┘
```

- Each panel has a title, can be made small (its title only), and can be made wider or
  narrower. Its place is fixed in this slice: the tree at the left, the panel of the selected
  thing beside it, the text at the right, the tools at the foot. One key hides all panels and
  shows the view alone.
- The camera knows the free area (the window less the panels): "fit" and the centre of the
  orbit use the free area, so a thing that is fitted is not under a panel.
- A pick does not go through a panel.
- The panels are not transparent: text must be easy to read.
- Legibility: text of 13 px at least; the contrast of text against its background meets WCAG
  AA; a colour is never the only signal (a state has a sign and a word; the distance has its
  numbers in the table); each button has a text label, or an icon with a label beside it.

### 9.2 The tree is the path (P16, P5, P11)

- One tree, in the order of the work, from top to bottom: Sources, References, Values, Parts,
  Frames, Mesh, Checks. Each step shows its state (good, missing, error) and a count. A step
  with a fault opens, and a click on it shows its first fault in the text.
- Under Parts, a placed piece is a group with its copies. Under Frames, the tree of frames
  with the parts that each one carries. Under References, each file with its groups, by the
  names and layers of the CAD file.
- A filter box at the top of the tree: a name or a part of it.
- The panel of the selected thing shows where it comes from, its keys with their values (the
  defaults too, marked), and its actions as buttons (show text, isolate, fit, measure against,
  open its table). No action is only in a context menu.
- A thing of a mirrored piece says which copy it is and shows the line of the piece that
  makes both copies.

### 9.3 The selection (P5)

One selection for the whole page: a key path of the craft (`parts.rudder_port`), and for a
station its row. A pick in the view, a click in the tree, the cursor in the text and a row of
the grid all set it, and all show it. The server gives the place of each key and cell (7.6);
the page keeps the places valid while the person types with marks that follow the text, until
the next load.

### 9.4 The editor pane (P2, P6)

- CodeMirror 6, one document for each file, tabs. YAML with highlight. A CSV file opens as a
  grid; a switch shows its raw text. The grid and the raw text are two views of one document:
  the text document is the only holder of the data and of the undo history (P2). The grid is
  `SvGrid` when it can work this way (it shows rows that we give it, and it gives each edit
  to us as an event, with no data and no undo of its own); if it cannot, the grid is a small
  table of our own. Step 2 of plan B tries `SvGrid` first and reports which one it is.
- Errors: the list of the loader, each on its range, with the nearest key as a one-click fix.
- Completion and hover text: from the key table of the loader (sent one time), by the key
  path at the cursor.
- A value name in a formula: go to its definition, also in another file.
- The origin of a number (P6): beside a formula, the page shows its result (`= 0.2815`); a
  value read from a source has a mark; a default is not in the text and is listed in the
  panel of the selected thing.
- One undo history for all files. An edit made by an action of the page (a grid cell, a
  one-click fix) is one step of it.
- A diff of a file against the disk, on request, before a save.
- Keys: save, undo, redo, find, go to definition, go to the selected thing. The key map is one
  file.

### 9.5 The 3-D view (P3, P7, P13)

- three.js with the WebGPU renderer, with z up; the scene uses only features that also run on
  the WebGL2 back end of that renderer. A page parameter forces WebGL2. Both are tested. This
  keeps a WebKit shell possible (on Linux only a Chromium view has WebGPU today).
- Frames are drawn only on demand (a change, a move of the camera), not in a loop.
- Camera: perspective or orthographic; the views top, side, front, back and one from three
  quarters; fit to all or to the selection; orbit, pan, zoom.
- An axes marker with the body axes and their names. Each number on the screen is in body
  axes with the unit of its field (P13).
- Layers, for all or for one part: reference (each group and layer of the file can be hidden),
  loft, lattice, section outlines, frames and axes, points, hinge lines of flaps.
- Colour modes of the loft: by part; by distance to the references.
- Pick: the nearest thing under the cursor, with three-mesh-bvh on the lofts and on the
  reference. A pick on the reference shows the name of its group and the point in body axes.
- A hover shows the name; a selection has an outline.

### 9.6 Check 1: the distance and the cut (G3, P7)

- The legend is an instrument: the range (set from the 95th percentile of all parts, or
  typed), a histogram on the same axis, a colour for "over the range", grey for "no
  counterpart", the tolerance as a line.
- A table has one row for each part: the 95th percentile, the largest value, the share within
  the tolerance, the count with no counterpart, and the notes: the facts of the description
  that move the part against its source or its reference (`incidence_deg: 2`; "3 rows with
  replaced cells"). A row is a link to the part.
- A word under the legend says what was measured against what ("each part against the
  reference `lifting_surfaces`", or "against its own source"), as P7 asks.
- The cut plane is an object of the scene: a normal (the body axes x, y, z, or the span
  direction of the selected part), an offset as a typed number in body axes, a handle to slide
  it. The half that is cut away is not picked.
- The panel "Section" shows the cut in two dimensions with equal scales: the outline of the
  reference in grey and of the built parts in colour, and the largest distance between them.
  The cut of triangles is made in the page with three-mesh-bvh; the segments are joined into
  outlines by the identity of the edge that each point lies on. This is a preview of display;
  it writes nothing.

### 9.7 Check 2: the joints (G4, P8)

- One row for each servo and for each flap of the craft: a slider with the limits, a typed
  number, the unit, and "zero", "min", "max". A slider sets the angle of the joint.
- The two servos of a mirrored piece are one row with two values. By default the row moves
  both with the same value; a switch gives each side its own slider. The row says the rule of
  the pair (`symmetric`, `antisymmetric`).
- The answer of the server (`pose`) moves the things of each frame. The pivot, the axis and
  the arc between the limits of the selected joint are drawn.
- A flap: the panels behind its hinge are drawn turned (7.5), on the lattice layer, with the
  hinge line. A switch draws the normals. A line in the panel says: "the simulator turns the
  normals of these panels; it does not move them". The loft does not bend in this slice.
- "Ghost at zero" keeps a faint copy of the parts at zero angles.
- The distance of check 1 is for zero angles. When an angle is not zero, the colours are off
  and the legend says why.

### 9.8 Scenes and the state of the view (P7, P10)

A scene is a name with the camera, the layers, the colour mode, the cut plane and the state
of the panels (which are small, and their widths). Two scenes exist at the start: "Reference check" and "Joint check". A person
saves more. The state of the view and the scenes are in `.studio/<name of the top file>.json`
beside the top file; to delete it loses nothing of the craft (P1). A reload of the craft keeps
the camera, the layers, the selection and the angles, by name (P10).

### 9.9 Checks, jobs, old pictures (P9, P15)

- The panel "Checks" lists the errors of the text and the gates with their values. Each is a
  link.
- When the text has an error, the last good picture stays, with a band "old: the text has 1
  error" and less colour.
- A strip at the foot shows each job with its state and a stop button.

### 9.10 The blocks of the interface (decision 10)

`@svgrid/grid` (licence MIT, for Svelte 5, one small dependency) has about 100 components.
The page takes its blocks from it and writes only what it does not have:

| Need | Block |
|---|---|
| the tree with its filter | `SvTree`, `SvTextInput` |
| a panel that can be made small or wider | `SvCollapsible`, `SvSplitter` |
| the files of the editor pane | `SvTabs` |
| the joint rows | `SvSlider`, `SvNumberInput`, `SvSegmented`, `SvSwitchButton` |
| the table of a CSV file | `SvGrid` (see 9.4) |
| actions and their names (P12) | `SvButton`, `SvTooltip`, `SvCommand` (one list of all actions, by name) |
| messages, jobs | `SvToaster`, `SvProgress`, `SvAlert` |
| a second way to an action (never the only one, P16) | `SvContextMenu` |
| ours to write | the 3-D view, the editor pane (CodeMirror), the legend, the panel "Section" |

Facts that set how it is used (measured on the npm registry, 2026-11-28): the first release
was on 2026-06-16; 173 versions since, about one each day; the latest is 3.0.40. The earlier
GUI pins 3.0.6 and patches its dock. So the page pins one exact version, changes it on
purpose only, and uses the blocks through its own thin components (one file for each block),
so that a change of the library touches one place. The library has a commercial part; only
the MIT package is used.

## 10. Tests

- Core (default tier, no server): the MiniPOC of the files against `define.py` (7.1); a reference
  from a small STL and from the MiniPOC STEP (group names, count, bounding box in body axes);
  the budget refusal; the distance on a made case with a known answer (a plane, a point at a
  known height; a turned copy of a foil); the scene arrays of the reference boat; the poses
  against `FrameTree.motion`; the overlay load equal to the load of the same text on disk; the
  store (a second load reads no source again); a load with `costly="kept"` and an empty store
  (the picture comes, the measures wait); the turned rings of a flap against the kinematic
  normals; a Rhino file written from the reference boat and read back (layers, names, a point
  at its place in the CAD axes); a reference from a small Rhino file that the test makes (a
  NURBS face with no stored mesh gives triangles within the deflection; a mesh object; a
  layer). The distance of the MiniPOC to its STEP is
  pinned as a regression of today's measure (95 % within: elevators 0.12 mm, rudders 0.31 mm,
  front foil 2.63 mm), in the slow CAD tier because it reads the STEP.
- Server (`studio` environment): with the test client of Starlette: open, a buffer with a
  fault gives the error with its line, a good buffer gives only the parts that changed, angles
  give poses, a stopped job leaves nothing, a job over its memory limit fails and the server
  answers after it.
- Page: unit tests of the CSV document (an edit of one cell changes only the range of that
  cell), of the undo history across files, of the places that follow the text, of the joining
  of cut segments. One end-to-end run in a headless Chromium on the WebGL2 back end: open the
  catamaran of the guide, pick a part, see its line selected.
- The whole default tier of the core stays as it is. The studio tests are their own tasks
  (`pixi run -e studio test`, `npm test`).

## 11. The build in steps

Two plans, each gives working software:

**Plan A, the core** (no page, default environment): 7.1 to 7.9 without `hs studio`. At its
end, check 1 exists as `hs distance vessels/minipoc/minipoc.yaml` and as a Rhino file
(`hs export rhino`), check 2 as `hs pose`, and the times of the loader and of the measures of
section 4 are measured.

**Plan B, the server and the page**, in this order, each step shown to Denis:

1. The skeleton: `hs studio`, the view with its floating panels, the tree, the lofts and
   references, the layers, the camera, the selection across view, tree and a read-only text.
2. The editor: buffers, the loop of an edit, errors, the grid, save, undo.
3. Check 1: the distance, the legend, the table, the cut and the panel "Section".
4. Check 2: the joint sliders, the poses, the turned flap panels, the ghost.
5. Rhino references, scenes, jobs, the WebGL2 pass, the end-to-end test.

## 12. Limits on memory and size (an anti-goal of this slice)

- A reference has a triangle budget (7.3). A tolerance is never a bare number: it comes from
  the size of the model, with its unit beside it.
- One heavy job at a time, in a worker with a memory limit (section 8).
- The page gets a reference as float32 positions and uint32 indices. Measured: 99 MB for 4.8
  million triangles, 10 MB for the visible layers of that Rhino model. A reference over the
  budget is refused, not thinned in silence.

## 13. Left to the builder

The names inside the modules; the binary layout of an array frame; the wording of each
message; the look of the panels (colours, icons); how the grid shows an error in a cell; the
key map; the tool of the end-to-end test; the theme of the blocks; where the
build of the page is put so that `hs studio` finds it.

## 14. Risks and what is not known

- **WebGPU in the browser on this machine**: the earlier GUI runs there. The WebGL2 back end
  of the scene is not tried yet; step 1 of plan B tries it first.
- **`@svgrid/grid`** is five months old and changes each day; the earlier GUI had to patch
  its dock. The page uses other blocks of it (tree, grid, slider, tabs) that the earlier GUI
  never used. Step 1 of plan B tries the tree and the panels first; step 2 the grid.
- **Panels over the view**: the camera must keep a fitted thing in the free area; the earlier
  GUI has no code for this. Moving a panel to another place is not in this slice.
- **One undo history for several files** is ours to write (about 150 lines); CodeMirror has
  one history for each document.
- **Group names of a STEP file** come from the order of items in its text. This was measured
  on one file.
- **A Rhino file**: the library has no mesher. A face that is its whole surface is made into
  triangles by us (tested on one wing); a trimmed face needs its stored mesh, and with none it
  is not drawn. The speed of our own evaluation on a model with thousands of faces is not
  measured; it is a job with progress, and its result is kept.
- **The time of a MiniPOC load** and of its mesh is not measured for the craft of the files.
  Plan A measures it first; the targets of section 4 for an edit depend on it.
- **The MiniPOC of the files** cannot have the identity of `define.py` (7.1). If its loads
  differ by more than round-off, that is a finding about the row order of a strut.
- **Draw of a reference of several million triangles** in the page is not measured.
- **libigl** is a new optional library with the licence MPL-2.0.

## Results of plan A (2026-11-29)

This block is the record of the build of plan A (the core, no page), on the branch
`studio-design`. The text above is the approved design and is not changed. Where the build
differs from it, item 5 says so. Each number says how it was measured. "The time script" is
`scripts/measure_workbench_core.py` (run under a 6 GB memory cap; the median of 5 calls after
one call, on this machine, no GPU).

### 1. What exists

Commands (each takes a top file; an option can come before or after the file):

- `hs references <top>`: read each reference file; print its file, unit, deflection, triangle
  count, box in body axes, groups and notes. The triangles are kept in `build/<name>/kept/`.
- `hs distance <top> [--tolerance-mm X] [--cap-mm Y] [--json]`: one row for each foil, strut and
  pod against the references with `measure: true`: points, mean, 95th percentile, largest
  distance, share within the tolerance, points with no counterpart, what it was measured
  against; the notes; the tolerance of the triangles of each reference. Exit code 0.
- `hs pose <top> --set NAME=VALUE ... [--json]`: the angles, each frame after the motion, the
  named points of each foil and strut, and for each flap the move of the mean of the lattice
  nodes on its trailing edge (geometry for the person: the simulator moves no panel). Exit
  code 0.
- `hs export rhino <top> [--out FILE] [--axes NAME|body] [--unit mm|m|inch]`: the built craft
  as a `.3dm` file in the axes and the unit of the first reference. An `--out` that is a file
  of the craft (a reference, a source, a table, a YAML file) is refused before any write (exit
  code 2, the message names the key that reads the file). Exit code 0.

Functions:

- `hs.craft.read(path, texts=None) -> Text`: the text pass with all its errors; `Span(file,
  line, column, end_line, end_column)` and `ValueOrigin` for each value and cell.
- `hs.craft.load(path, texts=None, store=None, costly="compute"|"kept") -> Craft`; the craft
  has `text`, `names` (parts, servos, shafts), `frame_names`, `waiting`, `references`, `axes`.
- `hs.craft.measure(craft, store) -> Craft`: the measures that wait (the distance of a Gomboc
  part to its source).
- `hs.craft.points(craft)`: the named points (`<part>.first.le` ...) as a formula names them.
- `hs.craft.reference(craft, name, *, budget, store) -> Reference`: a reference of the craft;
  each error is placed at its key in the top file.
- `hs.craft.distances(craft, mesh, *, tolerance_m, cap_m=None, store=None, budget, references=None)`:
  the `Distance` and the `PartSummary` of each part.
- `hs.reference.read(spec, *, budget, store)`, `hs.reference.distance(points, reference, *,
  groups, cap_m)`, `hs.reference.summary(...)`, with `Reference`, `Group`, `ReferenceSpec`,
  `Distance`, `PartSummary`.
- `hs.store.Store(folder=None, on_disk=None)` with `get` and `put`; `hs.store.ON_DISK` names the
  kinds that are kept on the disk (`reference`, `gomboc_distance`, `step_cut`).
- `hs.export.scene(vessel, mesh) -> Scene`, `hs.export.pose(scene, angles) -> Poses`,
  `hs.export.display_plan(vessel)`.
- `hs.export.rhino.write(vessel, mesh, path, *, axes, unit, points, text)`; the module
  `hydrosandbox.rhino` is the one importer of rhino3dm (read and write).
- `vessels/minipoc/minipoc.yaml`: the MiniPOC in the files, with the keys `axes` and
  `references` (the STEP file of the lifting surfaces and the STL file of the hull).
- `scripts/measure_workbench_core.py`: the times of item 3.

### 2. The tests of section 10

Each named test exists (checked on 2026-11-29). "slow" = marker `cad_slow`, task `test-cad`.

| What | Test (file and name) | What it proves | Measured |
|---|---|---|---|
| The MiniPOC of the files against `define.py` | `tests/vessels/test_minipoc_files.py`: `test_each_part_has_the_sections_of_define_py`, `test_the_rows_of_two_port_parts_are_in_the_opposite_order`, `test_one_captive_case_gives_the_same_loads`, `test_the_craft_of_the_files_is_mirror_symmetric` | equal sections (1e-12), the two port parts in the opposite order, equal loads on the reference engine with those two parts of `define.py` reversed | sections equal to 1.7e-16; loads differ by 9.1e-12 N (bound 9.09e-11 N) |
| A reference from a small STL | `tests/reference/test_read.py`: `test_an_stl_in_millimetres_with_axes_lands_in_body_axes` | unit and axes give body axes and metres | |
| A reference from the MiniPOC STEP | `tests/reference/test_read.py`: `test_the_minipoc_step` (slow) | the 13 group names, the count, the box of `WingOBStbd` in body axes | 839 416 triangles at 1.0245 mm |
| The budget refusal | `tests/reference/test_read.py`: `test_over_the_budget_is_refused_before_arrays`, `test_a_step_over_the_budget_stops_at_the_first_shape_that_passes`, `test_one_face_too_fine_is_refused_by_the_estimate_before_its_mesh`; `tests/reference/test_rhino_reference.py`: `test_the_budget_holds_for_a_rhino_file` | no reader makes more triangles than the budget | |
| The distance on made cases | `tests/reference/test_distance.py`: `test_points_over_a_plane`, `test_a_foil_turned_two_degrees_about_its_quarter_chord` | known heights; a turned copy of a foil | 0.075 sin(2 deg) = 2.617 mm |
| The scene arrays of the reference boat | `tests/export/test_scene.py`: `test_the_scene_of_the_reference_boat` | lofts, lattice, frames, propellers in body axes | |
| The poses against the motion of the frames | `tests/export/test_scene.py`: `test_poses_are_the_motion_of_the_frame_tree` | `pose` is `FrameTree.motion` | 4.4e-16 m against `Layout.geometry(angles)` on four crafts (a separate script) |
| The overlay load | `tests/craft/test_text.py`: `test_a_load_with_texts_equals_the_load_of_the_same_text_on_disk` | a text in `texts` gives the craft of the same text on the disk | |
| The store: a second load reads no source again | `tests/craft/test_costly.py`: `test_a_second_load_with_a_store_measures_nothing` | 0 step calls on the second load | |
| `costly="kept"` with an empty store | `tests/craft/test_costly.py`: `test_kept_with_an_empty_store_gives_the_picture_and_waits` | the picture comes, the measures wait | |
| The turned rings of a flap | `tests/export/test_scene.py`: `test_the_turned_rings_of_a_flap_have_the_kinematic_normals` | the turned normals are the normals of the core | 1.1e-16 (bound 1.1e-15) |
| The trailing edge of a flap | `tests/export/test_scene.py`: `test_the_trailing_edge_of_a_flap_turns_about_the_hinge_line` | the nodes are on the trailing edge of the loft; each moves `2 d sin(angle / 2)`; a node outside the flap does not move | 0.0 m from the trailing edge of the loft (bound 1e-12 m) |
| A Rhino file of the reference boat, read back | `tests/export/test_rhino_export.py`: `test_the_layers_and_the_names_of_the_reference_boat`, `test_a_named_point_is_at_its_place_on_the_layer_of_its_part`, `test_the_axes_and_the_unit_of_a_cad_model` | layers, names, a point at its place in CAD axes | MiniPOC file within 1.1e-13 mm of an independent map (a separate script) |
| A reference from a small Rhino file | `tests/reference/test_rhino_reference.py`: `test_a_whole_surface_with_no_stored_mesh_is_evaluated`, `test_a_mesh_object_is_read_with_its_name_and_layer`, `test_a_hidden_layer_gives_groups_that_are_not_visible` | a NURBS face with no stored mesh within the deflection; a mesh object; a layer | |
| The MiniPOC against its STEP (regression) | `tests/vessels/test_minipoc_reference.py`: `test_the_minipoc_against_its_step` (slow) | the 95th percentiles of the hand check, the 2 degree note | item 4 |
| An option after the top file | `tests/test_cli.py`: `test_each_option_after_the_top_file_does_what_it_does_before_it` | the same output before and after the file (5 commands) | |

The tests of the server and of the page are plan B.

### 3. The times

From the time script (2026-11-29; peak memory of the process 1133 MB). "Core part" is the sum
of the calls that the server makes; the page part (the transfer and the draw) is plan B and is
not measured.

| Call | Median s |
|---|---|
| a new Python process that imports hydrosandbox | 0.202 |
| `hs.craft.read` (the text pass alone) | 0.171 |
| `load`, `costly="compute"`, no store | 2.165 |
| `load`, `costly="kept"`, a new store on the kept folder | 0.652 |
| `load`, `costly="kept"`, after an edit of the body mass (light edit) | 0.649 |
| `load`, `costly="kept"`, after an edit of `incidence_deg` of the front foil | 0.651 |
| `measure` after that edit (the distance to the `.foil` source) | 0.633 |
| `hs.mesh` | 0.320 |
| `hs.export.scene` | 0.052 |
| `hs.export.pose`, one angle | 0.001 |
| STEP reference, nothing kept / from a new store | 5.137 / 0.022 |
| STL hull reference, nothing kept / from a new store | 0.059 / 0.002 |
| `hs.craft.distances`, nothing kept / kept in the session | 0.252 / 0.051 |
| `hs.craft.distances` after the incidence edit (the other parts kept) | 0.094 |

Import of OCP and of libigl in a new process (3 runs, not in the script): 0.36 s and 0.06 s.

| Target of section 4 | Core part (sum) | Result |
|---|---|---|
| Picture of an edit that changes no source part: under 0.5 s | load 0.649 + mesh 0.320 + scene 0.052 = 1.021 s | **missed** (the load alone is 0.649 s) |
| Picture of an edit of a Gomboc part: under 1 s | load 0.651 + mesh 0.320 + scene 0.052 = 1.023 s | **missed** by 0.023 s |
| From the picture to the new measures: under 2 s | measure 0.633 + distances 0.094 = 0.727 s | met |
| A slider move: under 50 ms | pose 0.001 s | core part met; the page part is not measured |
| Open with results kept: under 3 s | process 0.202 + load 0.652 + mesh 0.320 + scene 0.052 + references 0.024 + distances 0.252 (not kept on the disk) + libigl import 0.06 = 1.56 s | core part met |
| Open with nothing kept: under 30 s, with progress | process 0.202 + load 2.165 + mesh 0.320 + scene 0.052 + references 5.196 + distances 0.252 + imports 0.42 = 8.61 s | time of the core met; progress is the page (plan B) |

Where the time of a light edit goes (`cProfile` of one load with the mass edit, 1.16 s under
the profiler, 0.65 s without): the sections of the two Gomboc parts are made again from the
`.foil` laws, although they did not change: `sources.sections_of_gomboc` 0.54 s (the B-spline
evaluation `clamped_bspline` 0.45 s, of it `_de_boor` 0.32 s; the station bisection `_solve_t`
0.33 s); the text pass `read_placed` 0.38 s, of it the parse of the two `.foil` files
(`read_foil`) 0.22 s; the identity of the vessel (`_canonical`) 0.16 s. `hs.mesh` (0.45 s under
the profiler): the junction ends 0.17 s, `vessel.id` 0.15 s, the snap of the strut feet 0.13 s.
Ruling W12 keeps no parse across loads. Kept sections and a kept parse alone do not reach the
0.5 s target: with a build of 0 s, the text pass (0.171 s), the mesh (0.320 s) and the scene
(0.052 s) are 0.543 s (the rows of the table above). Question 5 of item 7 gives a proposal.

### 4. The MiniPOC against its CAD

`hs distance vessels/minipoc/minipoc.yaml`, run under the memory cap on 2026-11-29 (first run
9.4 s and 623 MB; second run, with the triangles kept, 3.5 s and 151 MB):

```text
part              points   mean mm   95 % mm    max mm  within %  no counterpart  against
front_foil           861     1.066     2.629     2.777      55.7               0  lifting_surfaces: WingIBPort, WingIBStbd, WingOBPort, WingOBStbd
pod_port          not measured: an empty match list in references.lifting_surfaces
pod_stbd          not measured: an empty match list in references.lifting_surfaces
front_strut_stbd     410     0.164     0.433     0.746     100.0               0  lifting_surfaces: StrutStbd
front_strut_port     410     0.515     1.033     1.241      92.7               0  lifting_surfaces: StrutPort
rudder_stbd          533     0.085     0.317     0.662     100.0               0  lifting_surfaces: AftStrut#2
elevator_stbd       1517     0.035     0.115     0.300     100.0               0  lifting_surfaces: AftElevatorPort#2, AftElevatorStbd#2
rudder_port          533     0.082     0.312     0.662     100.0               0  lifting_surfaces: AftStrut
elevator_port       1517     0.035     0.115     0.300     100.0               0  lifting_surfaces: AftElevatorStbd, AftElevatorPort
notes:
  front_foil: turned 2 degrees nose up about the quarter chord (from.incidence_deg)
references (a difference under this value can come from the triangles):
  lifting_surfaces: triangles within 1.024 mm of the CAD surface (deflection)
```

The front foil is built with `incidence_deg: 2` (from `articulation.json`); the STEP file has it
at 0 degrees. With `incidence_deg: 0` (a `texts` overlay, same command path) the front foil
gives a 95th percentile of 0.323 mm, a mean of 0.093 mm and 100 % within 1 mm. The hand check
gave 0.12, 0.31, 0.49, 1.03 and 2.63 mm; the starboard front strut moved from 0.49 to 0.433 mm
because the reader cuts one face into other triangles (the same points give 0.4913 mm on the
triangles of the hand check). A difference under 1.024 mm can come from the triangles of the
reference (this replaces the sentence of 7.4 on the error of the measure). The measure goes one
way (item 6): a part that is shorter than its CAD reads as right.

### 5. What differs from the design

The rulings of the run, in order (the ledger of the run has the reasons):

- W1: `hs.store.ON_DISK` names the kinds kept on the disk; a store with a folder uses it.
- W2: `ReferenceSpec` is in `hydrosandbox.reference`; `craft` imports it (layer rule).
- W3: the distance measures every vertex of a loft; no vertex is inside an end face.
- W4: the captive test compares the files with `define.py` with the rows of its port front
  strut and port rudder reversed; the side force of `define.py` as it is goes to Denis.
- W5: the plans of the two crafts are compared part by part by name, not by one identity.
- W6: the captive case is that of `tests/sim/test_viscous_results.py` (6 m/s, no joint angles).
- W7: `minipoc.yaml` gives each long number as a formula or with its origin, and
  `vessels/minipoc/make_tables.py` makes its tables.
- W8: frames have their own map `Craft.frame_names`; `Craft.names` holds parts, servos, shafts.
- W9: the build reads each default from the key table; no default is typed in the build.
- W10: `Span` has an end line and covers a value over several lines.
- W11: the result of the text pass is in `craft/result.py`.
- W12: no cache of parsed `.foil` files across loads; one parse of each file in a load.
- W13: `references` in a piece is `UnknownKey`, as `mesh` and `name`.
- W14: `Craft.waiting` is the one public field of the measures that wait.
- W15: the key of each kept kind holds a version of its step (`steps.VERSIONS`).
- W16: the guide and the key texts say only what exists: a reference is listed, measured and
  written beside the craft in Rhino; nothing shows it on a screen yet.
- W17: a deflection finer than the default is estimated from the mesh at the default and
  refused before the fine mesh (the memory guard).
- W18: `hs.craft.reference` places each error of a reference in the top file.
- W19: the names of STEP groups come from the transfer map of the kernel, not from the order
  of the text.
- W20: the MiniPOC hull STL is in metres, in its own axes map `gomboc_root`.
- W21: a face that the mesher does not make into triangles is counted and noted.
- W22: `Scene` has no named points; `hs.craft.points(craft)` gives them as a formula names them.
- W23: `pose(scene, angles)` takes the scene; the scene checks the vessel and the mesh one time.
- W24: the distance of a craft is `hs.craft.distances`; `hydrosandbox.reference` has the
  functions of points and triangles.
- W25: a part that `match` does not limit names the groups of its nearest triangles.
- W26: the cap applies only to a part that `match` does not limit.
- W27: an option after the top file works on each command; a test guards it.
- W28: a STEP file over 150 MB and a Rhino file over 500 MB are refused before they are read
  (`OverBudget`: at `references.<name>.file` for a reference, at `sources.<name>.file` for a
  STEP source). Denis confirms the two limits (item 7).
- W29: the comment of `y_front_m` in `minipoc.yaml` gives the true cause of the long digits. The
  loader rule for a station near the asked value comes after the merge (item 7).
- W30: `hs distance`, its doc texts and the guide say that the measure goes one way. The
  reverse measure is not built (item 7).
- W31: before the merge, 11 fixes: the flap move of `hs pose`, the `--out` guard, the size
  guard, the words of the one-way measure, the comments of the MiniPOC files, the message of a
  `match` name of a mirrored part, the message of a missing libigl, old texts, a test that ties
  the lists typed in two places, the guide, this block. The other findings wait for the first
  tasks of plan B.

Parts of the text above that are now older than the build:

- 7.2: the example has the hull in mm and `minipoc_cad`; the file has it in m, in
  `gomboc_root` (W20). `#2` follows the order of the groups that
  `hs references` lists, not the order of the text.
- 7.3: `read(path, unit, axes, ...)` is `read(spec, *, budget, store)`, with
  `hs.craft.reference` for a craft (W18); the names of STEP groups come from the kernel, not
  from the order of the text (W19; also section 14); 839 416 triangles, not 872 000; the memory
  guard with its estimate (W17).
- 7.4: the module is `reference/measure.py`; the distance of a craft is `hs.craft.distances`
  (W24); the cap applies only to a part that `match` does not limit (W26); the sentence on the
  error of the measure is replaced by item 4.
- 7.5: `Scene` has no named points (W22); `pose(scene, angles)`, not `pose(vessel, mesh,
  angles)` (W23).
- 7.6: `Span` has an end line (W10); the map of final names is two maps (W8).
- 7.8: `hs distance` also has `--cap-mm`; in `hs pose` a flap is set through its servo (a
  flap name is refused).
- 7.9: `write` also takes `points` and `text`; `--unit` takes `inch` too.

### 6. Limits

- The worst single face that a STEP reference accepts peaks at 1.70 GB (a full sphere at the
  one-face cap). A read at the default deflection of a file of many shapes keeps its triangles
  until the budget refuses it (2000 spheres: 34 s, 767 MB).
- A search tree of libigl is made at each call of `hs.craft.distances` (about 3.3 s for 4.8 M
  triangles, an estimate from 1 M). The kept distance is in memory only: a new process measures
  again (0.25 s for the MiniPOC).
- The gate report of a craft whose measures wait says "passed" with fewer rows (58 against 65
  on the MiniPOC): only `Craft.waiting` tells it.
- A `.3dm` reference needs the meshes that Rhino stored for its trimmed faces; only a face that
  is its whole surface is made from the exact surface.
- The text pass checks every axes map of the top file: a map that nothing uses and that is
  not a rotation is an error of the text (`NotARotation`), with tests.
- The distance goes one way: from each vertex of the built part to the nearest triangle of the
  reference. A surface of the reference that no built vertex is near is not seen: a part that
  is shorter than its CAD reads as right. Measured with `hs distance` on a copy of the MiniPOC
  with its front foil 84 mm short at each tip (`y_tip_m: 0.820 + y_front_m`, `incidence_deg:
  0`, `flap_eta: 0.95`): mean 0.103 mm, 95 % 0.377 mm, 100 % within 1 mm.
- A STEP file over 150 MB and a Rhino file over 500 MB are refused before they are read. The
  STEP reader holds about 11 bytes of memory for each byte of the file (one file measured: 24 MB
  for the 2.24 MB MiniPOC file), so a STEP file at the limit takes about 1.7 GB (an estimate).
- At the default deflection the count of a STEP shape is known only after its mesh, at about
  360 B for each triangle: one solid that gives 20 million triangles would take about 7 GB
  before the budget refuses it (an estimate). The memory limit of the worker of plan B closes
  this.
- `hs pose` prints the move of the mean of the lattice nodes on the trailing edge of a flap.
  The simulator moves no panel: it turns the normals of the rings behind the hinge. On the
  MiniPOC at 5 degrees: (0.0005, 0.0000, 0.0035) m, 3.537 mm, equal to `2 d sin(angle / 2)`
  with `d` = 40.55 mm to the hinge line.
- `y_front_m: -0.372` (the round value) gives a front foil with 6 sections, two of them at
  y = -5.6e-17 and +5.6e-17 m; all gates pass and numpy warns of a division by zero
  (`mesh/junctions.py`); the vessel id is ec0b9397a58455d8, not 5dd83142eda9162e (a copy,
  `hs check`). The file keeps `-0.3719999999999999` and its comment says why.
- A rename of a source key or of a source file measures the Gomboc part again (the names are in
  the key). `NeedsKept` names only the first STEP source that is missing.
- scipy is now in the default environment, as a dependency of libigl; `src/` does not import it
  (a test checks).
- A real Rhino file of 211 MB: 4 853 265 triangles, 22.5 s and 825 MB for the first read, 0.53 s
  from the store (one run).

### 7. What waits for Denis

1. Which MiniPOC is the reference from now on? `define.py` gives a side force of 3.2e-4 N
   (3.165e-4 N) and a yaw moment of 1.3e-4 N m on a straight run at 6 m/s, because its port
   front strut and port rudder have their rows in the starboard order. The craft of the files is
   symmetric to about 1e-12 N.
2. What does the shell `shell_1` of the STEP file hold, and what is the hull STL? `shell_1` has
   a half beam of 0.538 m; the STL has 0.135 m. The STL is read in the Gomboc root frame, in
   metres (box x 0 to 2.0 m, z 0.0024 to 0.409 m).
3. With the STL where it is now: the front strut tops are 49 mm inside the hull bottom, the
   rudder tops 13 mm; the struts stand 0.11 to 0.25 m outboard of the hull side.
4. The front foil: the files build it with `incidence_deg: 2` (`articulation.json`), the STEP
   has it at 0. 95th percentile 2.629 mm at 2 degrees, 0.323 mm at 0 degrees. Which is right?
5. The time targets of an edit: the picture of a light edit takes 1.02 s in the core (target
   0.5 s), and of a Gomboc edit 1.02 s (target 1 s). Most of it makes again the Gomboc sections
   that did not change (item 3). Kept sections and a kept parse alone do not reach 0.5 s:
   0.171 + 0.320 + 0.052 = 0.543 s with a build of 0 s. The proposal, for the first tasks of
   plan B: a holder of parsed sources that the session owns, kept sections of a Gomboc part,
   and the vessel id computed one time; then the mesh (0.320 s) is the next cost.
6. scipy is in the default environment (a dependency of libigl). Keep it?
7. Two new optional libraries: libigl (MPL-2.0, its core only) and rhino3dm (MIT).
8. The Rhino file of the MiniPOC for a look in Rhino:
   `~/claude-scratch/2026-11-28/workbench-core/task10/minipoc_built.3dm` (millimetres, 13 layers,
   209 objects). It lies on the STEP model, not on the hull STL (for the STL:
   `--axes gomboc_root`, which takes metres, the unit of the hull reference). The pods have no
   shell in the STEP and are not measured.
9. The two size limits: 150 MB for a STEP file (about 1.7 GB of memory before the first count,
   an estimate from one file) and 500 MB for a Rhino file (the 211 MB file took 825 MB,
   measured). A real CAD file over a limit is refused until the constant changes.
10. The reverse measure: for a part with named groups, the share of the surface of its groups
    with no built surface near. It is a new number and needs a design line.
11. The loader rule for a station near the asked value: a station that a table asks at a value
    takes that value when the law gives it within a small tolerance, and two sections of one
    part nearer than that tolerance are an error that names both rows. Until then
    `y_front_m: -0.372` builds a foil with a zero-width segment (item 6).
12. The name of `hs.craft.measure`: it measures the parts against their `.foil` sources. The key
    `measure: true` of a reference is another thing, and a person who reads it expects
    `hs.craft.measure` to act on it. A name such as `hs.craft.measure_sources`?
13. Should `hs export rhino` refuse to replace any `.3dm` that hydrosandbox did not write? Today
    it refuses only a file that the craft reads. The wider rule costs one read of the old file.

### 8. Carry-over for plan B (the server and the page)

- A gate that waits (`Craft.waiting`) must show as waiting, not as passed.
- The display plan fails the gate `step_ratio` on the elevators of the twin: a craft with no
  `mesh` key shows a failed gate.
- Keep the search tree of a reference (`igl.AABB`) in the session for the distance; today it is
  made at each call.
- A column of a `Span` counts code points, not UTF-16 units: the page converts.
- The motion of a frame: a point `x0` moves to `x = R @ x0 + p` (`Poses.frames`).
- The station numbers of the scene and of the Rhino file follow the built sections; the page
  needs the map from a built station to its row as written.
- The named points come from `hs.craft.points(craft)`, not from the scene.
- `hs.export.scene` takes 50 ms, most of it one `vessel.id` check.
- The picture of an edit is about 1.0 s in the core (item 3): the page target needs the ruling
  of question 5 of item 7.

## Results of plan B, step 1 (2026-11-29)

This block is the record of the build of step 1 of plan B ("the skeleton"), on the branch
`studio-page-skeleton`, after the fix wave of the final review. The text above is the approved
design and is not changed. Where the build differs from it, item 5 says so. Each number says
how it was measured. "The page script" is `scripts/measure_workbench_page.py` (the MiniPOC;
each server under a 6 GB memory cap; a headless Chrome through Playwright; the median of 5
opens after one open, each open a new server and a new browser).

### 1. What exists

The command: `hs studio <top> [--port N] [--no-open] [--kept FOLDER] [--memory-gb N]`
(environment `studio` of pixi) starts `python -m hydrosandbox_studio` as a child process. The
server binds `127.0.0.1` only (port 0: a free port), prints `hs studio: http://127.0.0.1:<port>`
and opens the page. Ctrl-C ends it with code 0; SIGTERM or SIGHUP to `hs studio` ends the
server too (`hs studio` waits 12 s for it, more than two times the 5 s that the server gives
its worker). `--kept` gives the folder of the kept results (default `build/<stem>/kept/`);
`--memory-gb` the memory limit of the worker (default 8). A `--kept` that is a file or cannot
be written, a `--memory-gb` that is not a positive number, or a port that cannot be bound ends
the command with code 2 and one line. `hs studio` takes no `--json`. The listener has
`SO_REUSEADDR`: a server can start again on the port of a server that just ended. The
websocket has no compression (the link is local). The page is built with
`pixi run -e studio build-page`; with no built page, `/` says how to build it.

The server (`studio/server/hydrosandbox_studio/`, Starlette and uvicorn):

- `app.py`: the page at `/`, the websocket at `/ws` (an `Origin` only of its own host and port,
  or of `HYDROSANDBOX_STUDIO_ORIGINS`), the lifespan that runs the jobs; a send that fails
  closes its link (code 1011). `__main__.py`: the module `python -m`.
- `session.py`: one session of a top file: the load (`costly="kept"`, in a thread), the
  generation, the jobs, the messages to each open page. Each open reads the YAML and CSV files
  of the craft for its `session` message. When they differ from those of the last load (an edit
  in an editor), the session loads again from the texts of that message under a new
  generation, stops the jobs of the old picture, and sends the new `session` message and the
  new picture to each open page. So the text and the picture of one generation always agree.
  `picture.py`: one load, from the texts to the messages. `jobs.py`: what a job gives the
  worker and what the session makes of its answer. `worker.py`: the worker process, one job at
  a time, a memory limit (`resource.setrlimit`, address space; 8 GB by default); a stop ends
  the process and starts a new one; a worker whose parent is not the server ends at once.
- `messages.py`, `craft.py`, `tree.py`, `scene.py`, `values.py`: the messages, as plain
  functions of the results of the core. The Checks node of the tree has a child for each row
  of `checks` (each gate on each part, then each check that waits), the rows that are not good
  first, each with its value (`repr` of the number of the core: no rounding), its limit and its
  message (texts of the core). `protocol.py`: the version and the messages of the page.
  `testing.py`: the helpers of the tests and of the records of the page tests.

The page (`studio/web/`, SvelteKit 3 static build, Svelte 5, three.js 0.187, CodeMirror 6):

- `link/`: the websocket (`client.ts`: a message joined with its binary frames; tries again
  after 1, 2, 4, then each 10 s; a connect has a time limit of 5 s; a connect of more than 1 s
  says so in the band), the protocol types, the state of the session. The picture is current
  only when the `craft` message after the last `session` message came (`awaitingCraft`) and no
  new picture waits for its scene; a craft whose Mesh step has an error waits for no scene. The
  references stay drawn over a new session until a `craft` message drops them; a new
  `reference` message replaces its entry.
- `view/`: the stage (one root rotation, frames on demand), the renderer (WebGPU, or WebGL2 with
  `?gl=webgl2` or when WebGPU does not start), the drawn craft (lofts, lattice, section outlines,
  references as a ghost), the marks of frames and hinges, the selection outline, the pick
  (three-mesh-bvh), the camera (perspective and orthographic, the presets, fit to the free
  area), the first view, the axes marker. The lattice has a depth bias (a polygon offset of
  -4000 units on its line quads, the same on both back ends) so that it shows through the
  skin of its loft, and a dark ink (0.45 of the colour of the part) while the loft shows.
- `panels/`: the tree, the panel of the selected thing, the layers, the text panel, the bar of
  the view, the job strip, the band, the labels of a pick. `text/`: CodeMirror read only, the
  places of the keys, the marks of a selection, the first error of a step. `state/`: the one
  selection, the layers and the isolation, the pick labels, the text focus, the times of the
  open. `blocks/`: one thin component for each block of `@svgrid/grid`. `keys.ts`: F8, F9.
- A craft that does not build: the band says `✗ the craft does not build: N errors. The first:
  <kind>, <file>:<line>`, and the text opens at the first error with its line marked and its
  message, with no click. A craft that waits for its cut says `◷ the craft waits for the job
  'build the CAD parts'`. A selection from the view or the text opens the tree to its node and
  scrolls the node into view. The labels of the tree wrap; a child that is not good has its
  sign and its state first. The signs of the states are `✓`, `✗`, `◷` (waiting), `∅`
  (missing); in the job strip `◷` waiting, `▶` running, `✓`, `✗`, `◼` stopped. A job that is
  done or stopped leaves the strip 5 s after the page saw it end; a failed job stays until its
  button Clear.

The protocol, version 1, as built. From the page: `open {protocol}`, `stop {job}`. From the
server: `session {protocol, top, folder, files}`, `craft {generation, vessel, old, errors,
tree, things, places, checks}` (each error with `step`), `scene {generation, plan_is_display,
frames, propellers, parts}`, `part {name, hash}` with 5 or 6 arrays, `reference {name, file,
hash, deflection_m, notes, groups}` with `points` and `triangles` (or with `error`), `job {id,
name, state, fraction, message, thing, things}`, `refused {message}`. Each message has `t_s`.
A `session` message can come again on an open link (new files). The messages `buffer`, `save`,
`angles`, `measure`, `view`, `distance`, `pose` and `file` of section 8 are not built (steps 2
to 5).

### 2. The two trials of section 14

- **The WebGL2 back end** draws the scene with z up (Task 1, and each picture of this step).
  The scene uses wide lines; they work on WebGL2. In the Chrome of the developer tools the page
  drew with WebGPU on the software adapter SwiftShader, the same picture as on WebGL2. A
  headless Chrome gave no WebGPU adapter to the page; the reviewer of the page saw a headless
  Chrome with Vulkan give null at its first `requestAdapter()` and the NVIDIA adapter at its
  second, and the page asks one time only (item 6). The NVIDIA adapter of this machine is not
  tried with WebGPU (item 7). All tests and all times of this step are on WebGL2; the times are
  on the GL of the NVIDIA card (item 4).
- **The blocks of `@svgrid/grid` 3.0.40**: used through `studio/web/src/lib/blocks/`:
  `SvTree`, `SvCollapsible` (the panel), `SvTabs`, `SvButton`, `SvSegmented` (the camera),
  `SvSwitchButton`, `SvTextInput`. No block failed. Additions of our own: `SvTree` opens a node
  only with its arrow or a key, so `Tree.svelte` sends the arrow key of the tree after a click
  on a label (a click on the label of an open node closes it, but not on a step in error); the
  rows of `SvTree` have a fixed height and cut their label, so `Tree.svelte` lets a row grow
  and its label wrap; the width of a panel is a drag edge of our own, because `SvSplitter`
  divides a box into two panes and a floating panel has no second pane. The band and the job
  strip are components of our own on `SvButton`; `SvAlert`, `SvToaster` and `SvProgress` were
  not tried (no job measures a fraction yet). `SvSlider`, `SvNumberInput`, `SvGrid`,
  `SvCommand`, `SvTooltip` and `SvContextMenu` are not used in this step.

### 3. The tests of section 10 that this step owns

Server (`pixi run -e studio test-studio`, `studio/server/tests/`):

| What | Test (file and name) |
|---|---|
| open | `test_session.py`: `test_open_gives_the_session_the_craft_the_scene_and_each_part_one_time`; `test_app.py`: `test_open_gives_the_session_with_the_text_of_each_file` |
| parts sent one time | `test_session.py`: `test_open_gives_the_session_the_craft_the_scene_and_each_part_one_time`, `test_two_opens_at_one_time_share_one_load_and_each_gets_each_part`, `test_a_reload_during_the_jobs_gets_the_current_state_and_no_job_runs_twice` |
| an edit, then a new load of the page | `test_session.py`: `test_an_edit_then_a_new_open_loads_the_new_text_under_a_new_generation`, `test_a_new_open_with_no_change_of_files_keeps_the_generation_and_does_not_load`, `test_an_edit_that_makes_an_error_goes_to_each_connection_with_no_vessel`, `test_an_edit_during_the_jobs_stops_the_jobs_of_the_old_picture`, `test_a_top_file_that_goes_away_after_session_gives_the_craft_of_the_text_of_session`, `test_a_reload_whose_page_fails_gives_the_true_end_of_the_new_generation`, `test_a_first_open_whose_page_fails_after_the_load_still_submits_its_jobs` |
| the checks with their values | `test_session.py`: `test_the_checks_node_has_a_child_for_each_row_with_its_value_and_limit` (MiniPOC, twin); `test_messages.py`: `test_a_failed_gate_is_a_check_with_its_value` |
| a stopped job leaves nothing | `test_worker.py`: `test_a_stopped_job_leaves_nothing_and_the_next_job_runs`; `test_session.py`: `test_stop_of_a_reference_job_gives_stopped_and_the_server_answers` |
| a job over its memory limit fails and the server answers | `test_worker.py`: `test_a_job_over_the_memory_limit_fails_and_the_worker_answers_after_it` (the message names `--memory-gb`), `test_a_process_killed_by_the_system_fails_its_job_and_a_new_process_answers`, `test_a_worker_whose_parent_is_not_the_server_ends_at_once` |
| the options and the link | `test_app.py`: `test_the_memory_option_of_the_module_gives_the_limit_of_the_worker`, `test_a_kept_option_that_is_a_file_or_cannot_be_written_ends_with_code_2`, `test_the_websocket_of_the_module_offers_no_compression`, `test_a_send_that_fails_closes_the_websocket`; `test_hs_studio.py`: `test_hs_studio_waits_for_the_server_longer_than_the_server_waits_for_its_worker`; `tests/test_cli.py`: `test_hs_studio_gives_the_port_and_the_options_to_the_server` |

Page (`npm test` in `studio/web`, vitest): the places of the keys in the text, read only:
`text/places.test.ts` (a column counts code points; the place of `rudder_port` is the key
`parts.rudder` of `aft.yaml`; the cursor in the key of a mirrored piece gives both copies),
with `text/shown.test.ts` and `text/faults.test.ts`. The state of the link and the band
(`link/session.svelte.test.ts`: a link that waits for its craft, a craft that does not build,
a craft that waits for its cut, a Mesh error waits for no scene, the references over a new
session), the tree (`panels/tree.test.ts`: a reference read now, the ancestors of a node, the
labels), the job strip (`panels/jobs.test.ts`), the first view (`view/first_view.test.ts`: an
act before the first scene, a change of the covered rectangles), the selection
(`state/selection.svelte.test.ts`: the acts), the box of a pick (`state/pointed.svelte.test.ts`)
and the lattice (`view/show.test.ts`). Places that follow the text while a person types wait
for step 2 (the text cannot change in this step).

The end-to-end run (`npm run e2e:server`, `studio/web/e2e/skeleton.spec.ts`, a real server of
the guide catamaran on port 8791, WebGL2): `open the catamaran, pick a part in the tree, see
its line; pick in the view` and `the server stops: the band says no link; it starts again: the
picture is current` (the band stays until the `craft` message after the second `session`
message). The 30 tests of `npm run e2e` (`view.spec.ts`, `panels.spec.ts`, `pick.spec.ts`,
`text.spec.ts`) replay recorded sessions on a routed websocket, with no server; new in the fix
wave: a pick in the view on a part of a closed piece shows its row; the box of a pick goes
with its group; a craft that does not build is in the band and the text with no click, and a
click on its step keeps the step open; the search panel of the text is 13 px or more.

Wait for a later step: a buffer with a fault gives the error with its line, a good buffer gives
only the parts that changed (step 2); angles give poses (step 4); the CSV document, the undo
history across files (step 2); the joining of cut segments (step 3).

The tiers on the final tree of the fix wave (one run each): `pixi run pytest -q` 2615 passed,
1 skipped (14 min 16 s); `pixi run lint` and `pixi run typecheck` clean; `test-studio` 82
passed (84 after the fix of the re-review, item 5); `lint-studio` and `typecheck-studio`
clean; in `studio/web`: `npm test` 184 passed (28 files), `npm run check` 0 errors,
`npm run lint` clean, `npm run build` done (the chunk warning of item 6), `npm run e2e` 30
passed, `npm run e2e:server` 2 passed.

### 4. The times

The page script, 2026-11-29, after the fix wave (no compression of the websocket), WebGL2
back end, Chrome headless with `--enable-gpu --ignore-gpu-blocklist --use-angle=gl`. The GL
renderer of each run: `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL
ES 3.2)` (the script refuses a run on SwiftShader unless it is named software). The time starts
at the start of the navigation; the server runs before (its start to its address line:
0.24 s). "First frame" is the first frame that the page draws after all parts of the scene and
all references of the craft are in the view (`window.__studio.times`). The results are in
`~/claude-scratch/2026-11-29/workbench-skeleton/fix-wave/measure/page_times.json`.

| What | Target of section 4 | Median | The 5 values | Result |
|---|---|---|---|---|
| Open with results kept, to the first frame with all parts and both references | under 3 s | 2.12 s | 2.38, 2.12, 2.06, 2.10, 2.26 | met |
| Open with nothing kept, to the same frame | under 30 s, with progress | 10.04 s | 10.04, 9.66, 9.73, 10.96, 10.71 | met; the job strip shows each job while it waits and runs |
| Open with nothing kept, to the `craft` message with no waiting check | | 12.55 s | 12.47, 12.23, 12.55, 13.43, 13.62 | |
| An orbit step, from the pointer move to the next animation frame after its draw (median of 50) | none | 33.4 ms | 33.2 to 33.5 ms; no long task | |
| A pick click to the mark of its key in the text (median of 20) | none | 8.0 ms | 4.9 to 13.3 ms; no long task | |
| To the new picture of an edit; a slider move | 0.5 s, 1 s, 2 s; 50 ms | | | not in this step |

The orbit time is two frames at 60 Hz: the move comes in one frame, the page draws in the next
animation frame, and the measure ends at the animation frame after the draw. The pick time is
from the pointer up to the mark in the text, with the thing panel and the tree. "Long task":
a task of the main thread of 50 ms or more.

Where the time of the open with results kept goes (the fifth open; the other opens are within
0.3 s): the first message at 0.54 s (the page loads, the link opens, the server reads the
texts); the `craft` message 1.43 s later (the load, the mesh and the scene in the server). That
is the `craft` message less the `session` message on the clock of the server: 1.24 to 1.43 s
in the five opens (1.28, 1.32, 1.24, 1.26, 1.43). The `scene` message less the first message on
the clock of the page is 1.29 to 1.44 s. Then the nine parts in the view at 2.04 s; the STEP
reference at 2.13 s; the hull at 2.25 s; the first frame at 2.26 s. The server sends the hull
0.03 s after the STEP reference: the 0.72 s of the run before the fix wave was the compression
of the 15.7 MB of arrays on the loop of the server (the reviewer measured 0.79 to 0.81 s with
compression and 0.005 to 0.009 s without). The main thread of the page has three long tasks in
each of the first four opens and four in the fifth (111, 83, 78 and 291 ms): one of 0.11 to
0.32 s at the start, one or two of 0.08 to 0.10 s, and one of 0.28 to 0.30 s at the end.

The same script on SwiftShader (`--gl software`, one run after one, for the record;
`ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero) (0x0000C0DE)), SwiftShader
driver)`): open with results kept 3.76 s, nothing kept 11.03 s and 13.53 s, an orbit step
601 ms (51 long tasks in the 50 steps), a pick 8.3 ms. The table of the run before the fix wave
(3.50 s, with compression) was measured on SwiftShader too, and the block did not say so.

Peak memory (VmHWM), open with nothing kept, 5 opens: server 158 to 161 MB, worker 594 to
614 MB, one more child process of the server 14 MB (the resource tracker of
`multiprocessing`). The memory limit of the worker counts address space, not resident memory:
the reviewer of the core measured the steps of the worker on the MiniPOC
(`exp5_vmpeak.py`): an address space peak (VmPeak) of 5.92 GB of the 8 GB limit for a resident
peak of 0.6 GB, at the read of the STEP reference (839 416 triangles); 3.2 GB of it is the
thread pool of numpy (with `OPENBLAS_NUM_THREADS=1` the import takes 0.24 GB in place of
3.44 GB).

What crosses the websocket at the open with results kept (all frames until the view is complete
and 1 s more): JSON 253 288 B in 15 frames (the Checks node now has a child for each of the
65 rows), arrays 15 661 564 B in 54 frames. The built page: 1 505 968 B (gzip 440 102 B); the
largest chunks: the page with three.js 1 037 416 B (gzip 285 662 B), CodeMirror 328 688 B
(gzip 105 944 B, loaded by the text panel).

Server numbers of the tasks (a test client, no browser): with results kept, the last part
1.30 s and the last reference 1.40 s after the open; with nothing kept, the last part 1.26 s,
the last reference 8.48 s and the craft with no waiting check 10.74 s. The search tree of the
STEP reference: 0.26 s after the first frame; a pick with it: 0.1 ms or less (median of 100).

### 5. What differs from the design

The rulings of the run, in order (the ledger of the run has the reasons):

- K1: plan B is five plans, one for each step shown to Denis; this is step 1.
- K2: plain three.js, no Threlte; no Tailwind.
- K3: Playwright uses the Chrome of the machine (`channel: "chrome"`), no browser download.
- K4: the worker loads the craft itself (`costly="kept"`) for a reference; the disk store is
  the channel between the processes.
- K5: TypeScript 6.0.3, not 7 (Kit 3.4.1 and svelte-check 4.7.8 need 6).
- K6: Kit 3 has no `svelte.config.js` and no `$lib`: imports are `#lib/...` with `.ts`.
- P1: the trial spec of Task 1 kept only what still existed until Task 11.
- P2: `Session(top, kept=None)` and `app(top, page=None, kept=None)`: the kept folder can be
  set.
- P3: a key of `things[...].keys` is its dotted path under the key of the thing.
- P4: async server tests use the pytest plugin of anyio.
- P5: `page=None` of `app` is `page_folder()`; a test of "no page" uses an empty folder.
- P6: keep `httpx` with a filter of its warning (replaced: Denis asked for `httpx2`, see item 7).
- P7: an `Origin` check on `/ws` and the other fixes of Task 3 in one round.
- P8: in `things`, a frame is `frames.<name>` and a reference `references.<name>`.
- P9: `craft_message` and `tree` take the error of the build or of the mesh; a YAML syntax
  error marks the five text steps.
- P10: the messages are split into `values`, `craft`, `tree`, `scene`, `messages`; a load fault
  is a `craft` error, not a refusal.
- P11: a reference file that cannot be read gives a `reference` error; a missing file is the
  text error of the core at its key.
- P12: a failed or stopped job gives final states; the `job` message has `thing`; the server
  takes a kept reference from the store itself; a worker ends after a `MemoryError`.
- P13: when a measure fails or is stopped, the session does not call `measure`; the rows say
  why.
- P14: six first reads of the server tests have no time limit (deferred).
- P15: the dev server of the page sends the websocket to port 8790; the end-to-end server uses
  8791.
- P16: the scene stays until the new one comes; "not current" from a lost link to the next
  `session` (amended in the fix wave: to the `craft` message after it); the other page fixes of
  Task 6.
- P17: "fitted to all" is the shown parts and references; the first view fits again for each
  reference of the first open, and ends at the first camera action of the person or when no job
  of the first picture waits or runs (amended in the fix wave: also at a selection or an act in
  the text; an act before the first scene does not end it; a change of the job strip fits again
  while it is open).
- P18: a finding of Task 7 (no fit after the first part of a craft with no reference) was
  fixed in Task 8.
- P19: Fit uses only shown objects; isolation and the marks follow the frames; F9 ignores a key
  repeat; the other fixes of Task 8.
- P20: the presets move the target to the centre of the free area; the job strip is at the
  foot centre; the bar and the band centre between the panels.
- P21: a shown part under the cursor wins over a reference at any depth; a reference is picked
  only where no shown part is hit. Section 9.5 says "the nearest thing under the cursor".
- P22: the expected value of one test of the plan was wrong by one column; the test is right.
- P23: each error of the `craft` message has `step`; the page has no copy of the step table.
- P24: the replay end-to-end tests stay; `trial.spec.ts` is renamed `view.spec.ts`; the
  real-server test is a second Playwright config (`playwright.server.config.ts`).
- P25: the three wrong numbers of the first block waited for the fix wave, which made the
  times table again.
- P26: the final review was two reviewers (the core, the server and the documents; the page).
- P27: an open whose files changed loads again under a new generation and sends the new
  picture to each open page (so "edit, then load the page again" is true).
- P28: no compression of the websocket; the times are measured again on the GL of the GPU,
  with the renderer named; SwiftShader numbers only under that name.
- P29: the option `--memory-gb N` (default 8) on the module and on `hs studio`; fewer BLAS
  threads in the worker is a question for Denis (item 7).
- P30: the fix wave took each Critical and Important of both reviews and the Minor items that
  a person meets first; the other Minor items are limits (item 6).

Also in Task 11: the link has a connect time limit (5 s) and a band line `connecting to the
server` after 1 s; `--kept FOLDER` on `hs studio` and on the module; `SO_REUSEADDR` on the
listener (without it, the restart test failed with "Address already in use").

After the re-review of the fix wave: when the page that opened fails during a new load (it
closed or loaded again), the open still submits the jobs of the new picture. Thus the session
keeps no plan of an older generation after a reload when the page that opened fails. Before,
the stopped jobs of the old picture ended the new generation with their results, and its
measures stayed `missing`.

### 6. Limits

These are the limits that a person can meet.

- The page cannot change the text. An edit in an editor and a new load of the page give the
  new picture, but only for a change of a YAML or CSV file: after a change of a STEP, STL or
  `.foil` file, start the server again.
- The load reads the texts of the `session` message. For a file with Windows line ends (CRLF)
  or CR line ends, the hash of that text differs from the hash of the bytes on the disk: the
  import report shows the file as changed, and a kept result of `hs` for it is not used (it is
  made again). A byte order mark alone does not change the hash (the text keeps it).
- A new load of the page with changed files stops the jobs of the old picture; their job
  messages say `stopped: the files changed and the craft was loaded again`.
- A job that is stopped does not start again until the server starts again. One measure that
  fails or is stopped hides the result of each other measure (P13): their rows are `missing`
  until the server starts again.
- The memory limit of the worker counts address space: the MiniPOC uses 5.92 GB of the 8 GB
  for 0.6 GB in use. A reference about two times the MiniPOC STEP, or a machine with more
  threads, can pass it; `--memory-gb` raises it.
- The page is open to each program of this machine (a request with no `Origin` header is
  accepted), not only to the browser of the person: on a machine that other people use, they
  can read the texts of the craft.
- One page that does not read its messages (a suspended tab with a full buffer) holds the
  sends to each other page; the sends have no time limit.
- If the job loop of the session ends on a fault (a worker answer that cannot be read, a
  process that cannot start), the server goes on with no worker: each later job stays
  `waiting` and Stop does nothing.
- If the kept folder is removed while the server runs, the final measures can be computed in
  the server process, with no memory limit.
- A done or stopped job leaves the strip 5 s after the page saw its end; a new load of the page
  shows the done jobs of the session again for 5 s.
- The lattice shows through the skin of its loft by a depth bias (`parts.ts`, `LATTICE_BIAS`).
  In perspective, the bias brings a line at the depth z nearer by about 0.024 z²/d, with d the
  distance from the camera to the target: about 2.4 % of d at the target and about 9.5 % of d
  at 2 d. In orthographic, it is about 0.048 R everywhere, with R the larger of d and the height
  of the view (`camera.ts`, `clipPlanes`). A line at a grazing angle gets more. Thus very near the
  camera a lattice inside a thick part can hide again, and a lattice within the bias behind
  another loft, or behind the far portion of its own part at a grazing view, shows through it.
- A selected reference is drawn in one colour (purple), all of it.
- The small box of a pick on a reference stays when the person clicks a panel; it can be under
  the axes marker.
- The panel of the selected thing opens over the view; the view does not fit again (use Fit).
  At 1280 x 800 its buttons Show text, Isolate and Fit are under the foot of the panel until
  the person scrolls it.
- The marks of frames and hinges are drawn with no depth test: they show through the hull. The
  mark of a selected frame shows also when isolation hides the frame.
- The hover over a large reference names nothing until its search tree exists (0.26 s for the
  MiniPOC STEP). The first box of a reference group walks its triangles on the main thread (a
  long task of about 0.3 s at the open of the MiniPOC).
- A pick before the search tree of a large reference exists (a reference of more than 100 000
  triangles gets it after its first frame: 0.26 s after it for the MiniPOC STEP) uses the plain
  ray test of three on each of its triangles: the pick is right but slow (not timed).
- `--memory-gb` accepts a value so small that no job can run (for example `1e-10`): each job
  then fails with a message that does not say why.
- For 10 animation frames (about 0.17 s) after a selection or a change of the open nodes, the
  tree scrolls the selected row into view again: a person who scrolls the tree in that time is
  moved back.
- The orbit time (33.4 ms, item 4) is two display frames: it shows that no frame was missed,
  not the cost of a draw.
- With no `reference` message (a server fault), the first view stays open until the person
  acts.
- A fault of the studio in the messages gives `vessel: null` also when the craft built (the log
  of the server has the traceback).
- Ctrl-C of the server while a job is in native code can take up to 10 s (the worker gets 5 s
  after SIGTERM, then a kill).
- The page asks for a WebGPU adapter one time: a Chrome whose first answer is null draws with
  WebGL2 and says `this browser has no WebGPU`.
- A fault in the stream of the server shows as `no link to the server (trying again)`; after a
  good first message the page connects again each second and loads the picture each time.
- A part keeps the colour of its index in the first scene where it was drawn: after a scene
  with one more part before it, two parts can have one colour.
- The line batches add an update range for each frame even when a batch is not drawn, and the
  old buffer of a batch that grows is not freed.
- A reference with N groups has N meshes with N materials each; a group name that comes two
  times draws only one of the two.
- `window.__studio` (the hooks of the tests and of the measures) is in the product page, and
  its list of server messages grows for the whole session.
- Fields of the protocol that the page does not use yet: `job.thing`, `job.things`,
  `scene.plan_is_display`, `propellers`, `end_faces`, `loft_station`, `deflection_m` and the
  `colour` of a group. Fields were added in this step with protocol 1: a page built before a
  server change can miss a field (a click on a step in error then shows nothing). Build the
  page again after a change of the server.
- The tab strip of the text scrolls and does not wrap; a held drag near the lower edge of the
  editor scrolls the text.
- The axes marker is large (270 x 128 px).
- A change of the pixel ratio of the screen (a window moved to another screen) is not followed.
- At 1100 x 700 the view between the panels is small (137 px), and a resize does not fit again.
- With the panels hidden (F9), the free area does not keep the band free.
- `t_s` counts from the start of the server, not from the start of the session.
- After a refusal of the server, the band also says `link open, waiting for the session`.
- After a second `NeedsKept`, a new load of the page submits one more "build the CAD parts" job.
- The build of the page warns of a chunk over 1000 kB (1 037 kB, gzip 286 kB).
- The tests: 26 end-to-end steps wait a fixed time; no unit test of `Drawing.update` and of the
  zoom of the orthographic camera.

### 7. What waits for Denis

1. **WebGPU on his card is not tried.** The page ran on WebGPU only on the software adapter
   SwiftShader. Open the page in his Chrome with no page parameter; the line at the foot right
   says the back end. If it says `this browser has no WebGPU` on a Chrome that has WebGPU, the
   first request for an adapter gave null (item 6). The selection outline on WebGPU is not seen
   yet.
2. **The pick rule P21** differs from section 9.5: a part always wins over a reference, so a CAD
   group in front of a part is picked only when the loft of that part is off. Keep it?
3. **`httpx2`** replaces `httpx` in the feature `studio`, on his word of 2026-11-29 (it replaces
   P6): `httpx2` 2.16.2, with `httpcore2` and `truststore`. Confirm.
4. **The layout at 1100 x 700** is weak (item 6). Is a window that small a case to serve?
5. **What `shell_1` holds**: picture `06-step-reference-alone.png` shows the STEP reference alone:
   `shell_1` (469 632 triangles) is a wide body with a flat deck and two hull bottoms, as wide as
   the catamaran; `07-hull-stl-alone.png` shows the hull STL alone: one narrow hull on the centre
   plane. In the top view (`08-top-ortho.png`) the two outlines do not agree. Which one is the
   hull of the MiniPOC (question 2 of plan A)?
6. **The open with results kept** is now 2.12 s on the GL of his card (target 3 s: met); on the
   software rasteriser SwiftShader it is 3.76 s (one run). Is the target for a machine with a
   GPU, as measured here?
7. **The threads of numpy in the worker**: 3.2 GB of the address space limit of 8 GB is the
   thread pool of numpy (24 threads on this machine). Fewer BLAS threads in the worker (set
   before the import of a step) give back about 3 GB; it is not measured whether a step needs
   those threads for its speed. Set fewer threads, or keep the option `--memory-gb` only?
8. **The two numbers of the link**: a connect time limit of 5 s and the band line after 1 s
   were chosen by the controller. The 5 s of a done job in the strip was chosen in the fix
   wave.
9. **The pictures of this step** are in `~/claude-scratch/2026-11-29/workbench-skeleton/show/`
   and, after the fix wave, `~/claude-scratch/2026-11-29/workbench-skeleton/fix-wave/show/`
   (1600 x 900, WebGL2). They are not in the repository.

### 8. Carry-over for step 2 (the editor)

- The load reads the texts of the `session` message (`Session._texts`), and the jobs get the
  same texts. The buffers of step 2 go there; a change of a buffer is then a new generation.
- `Session.current` and the band line `old: the text has N errors` exist; "less colour" for an
  old picture (section 9.9) is not built. The band reads `lost` and `awaitingCraft`; nothing
  in the page reads `current` yet.
- A change of a field of a message must raise `PROTOCOL` after the merge: `git pull` changes
  the server and not the built page (`build-page` is by hand).
- The page makes the shown name of a thing from its key (`frames.` and `references.` are taken
  away in `panels/thing.ts` `displayName`): a copy of the key rule P8. The server can send the
  shown name.
- The station numbers of the scene follow the built sections. The grid of step 2 needs the map
  from a built station to its row as written (carry-over of plan A).
- The time of an edit needs the ruling of question 5 of plan A (kept sections, a kept parse);
  the load of the MiniPOC in the server (the `craft` message less the `session` message) is
  1.24 to 1.43 s today (item 4).
- The places of the keys are in code points (`text/places.ts`, `offsetOf`); marks that follow
  the text while a person types are not built.
- The text panel keeps one `EditorState` for each file and is read only by
  `EditorState.readOnly` only; the editor of step 2 replaces that facet.
