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
