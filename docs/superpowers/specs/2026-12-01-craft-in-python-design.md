# A craft in Python, a shape apart from its sampling, a viewer

2026-12-01. One design for one change, built in stages on one branch and merged one time.
It is planned on `main` at 6f546ba. It replaces the editor design
(`2026-12-01-studio-editor-text-design.md` on the branch `studio-editor-text`, not merged):
the parts of that design that stay are written again here (section 9). The rules of the
simulator design (`2026-11-19-simulator-design.md`: body axes, no invented physics, the gates)
and the rules for tests, pictures and times of the studio designs apply here.

The facts of the code are in three reports, with file and line, in
`~/claude-scratch/2026-12-01/python-craft/`: `recon-core.md`, `recon-items.md`,
`recon-corpus.md`. This design cites them as (core A to J), (items 1 to 12), (corpus).

Words. A **craft** is the whole description of a boat. A **shape** is the geometry of one
lifting part, as a thing that answers at any place of its span. The **sampling** is each
choice of the solver about where it reads a shape: the strips of the lattice, the stations
of the drawn surface, the places of the airfoils for the drag tables. The **mechanism** is
what can move: a joint, a flap, a propeller. The **actuation** is what moves it and how
fast. A **layer** is one of: shape, mechanism, mass, propulsion, sensors, actuation, and
the solve settings. A **kept result** is a result that a later run takes again; it is
**out of date** when one of its inputs changed.

## 1. Intent and the reason

Denis stepped back from the editor on 2026-12-01: "we got the workflow wrong". The talk of
that day went from the page to the file format, then to the core. Its findings:

- The files ask the person for things that are choices of the solver. A part made from a
  Gomboc `.foil` file needs a table of stations, though the file is a continuous spline. "it's
  more part of same category as the latice, closer to solver configuration than geometry
  definition. and even for typed geometry, it would be better to decorelate the two".
- The format hides the chain. Denis had to ask why `front_foil.stations.csv` exists, why
  `use:` exists, why `kind` exists.
- The craft is moved to the centre of gravity by formulas. "i would rather have the 0
  matching cad and a non 0 cg placment".
- A servo is both a signal and an actuator model. "what if later we introduce more complex
  actuation scheme like hydrolycs".
- A data file cannot hold a boat that is a function; his older boats were Python functions
  (FoilSandbox) and the Gomboc projects are code. "should be keep python with view only ?"
  then "yes that looks better".
- The update cycle must be clear, as in StarCCM+: each thing that is computed from another
  says when it is out of date, and it is made again in the background.

The decision: a craft is defined in Python. The studio shows it and does not change it. The
core keeps the shape apart from its sampling and the mechanism apart from the actuation.
"let's work on the proper complete change in one step, no half measure"; "put all in the
design, no half measure".

## 2. Decisions of Denis (2026-12-01)

1. Python is the definition; the studio is a viewer with parameters. No YAML authoring, no
   format 2, no editor in the page.
2. The geometry of a part is apart from the sampling of the solver, for a part from a file
   and for a typed part.
3. The origin is the origin of the CAD model; the centre of gravity is a point that is not
   zero.
4. The actuation is apart from the mechanism.
5. A change of a source is loaded again in the background with a visible mark; the sources
   and the references are one tree with an eye mark; a source opens in its own tab.
6. All the core items of section 5 are in this design.
7. Not now: hull forces, windage, a motor model, the thrust deduction ("no additional
   hull/windage etc for now"). The corpus report stays for later. A rate limit with latency
   for an actuator is out too.
8. The MiniPOC has 55.54 kg and its centre of gravity at (0.794, 0, 0.185) in the axes of
   the CAD model, as `Parameters.bic` of the Gomboc project (not 71.1 kg at (0.85, 0, 0.135)).
9. The hinge of a flap on a part from a `.foil` file is the hinge of the file (0.5948 for the
   MiniPOC front flap, not 0.618).
10. A twist law of a `.foil` element that is not zero stays refused until a rule exists.
11. The work is done in a worktree outside the checkout, so that the studio of Denis on
    `main` works until the merge.

## 3. Goals, non-goals, anti-goals

Goals:

- One definition of a craft: a Python file with a function `craft(p)`. The MiniPOC is about
  90 lines (it is 800 lines of `define.py` and 8 YAML and CSV files today).
- Each number of the definition is a number of the CAD model or of the Gomboc project, in
  the axes of the CAD model.
- A part from a `.foil` file needs no station from the person. The lattice lies on the
  spline.
- A typed craft gives the same numbers as today, to the last digit.
- A change of one layer makes again only what reads that layer. A change of a mass makes no
  new mesh.
- Each kept result, down to a trim, says when it is out of date.
- The studio follows the files in under 0.5 s for the shape, and marks what waits.

Non-goals:

- An edit of the definition from the studio. The studio writes one file only: the values
  of the parameters (section 7.4).
- Hull forces, windage, a motor, the thrust deduction, a new actuator model (decision 7).
  The actuation layer has room for more models; this design builds the first-order model
  that exists.
- The flap hinge moment and the thrust in a joint load (they are left out today, items 4).
- The twist law of a `.foil` element that is not zero: the reader refuses it today, and no
  source says how Gomboc applies it. It stays refused, with its message (section 12).
- A trim or a flight in the studio. The studio lists the kept results and their state.
- The lattice of one part alone.

Anti-goals:

- **A typed craft that moves.** A typed craft must give results that differ by exactly 0
  from today, through each stage. The typed crafts are: the reference boat, the validation
  wings, each craft that a test builds from sections, and the MiniPOC and the kitefoil as
  their `define.py` makes them today (until stage 3 replaces these two by craft files).
- **An old result shown as new.** A kept result that is taken for inputs that changed.
- **A second definition.** No file beside the Python file describes the craft. The saved
  project is written from it and never by hand.
- **A sampling choice in the craft.** No station, no strip count and no table place in
  `hs.Craft`. The solve settings are another object (6.8).
- **A junction that is lost with no word.** Today an end more than 5 % of its chord from
  another part is a free tip with no message.
- **A half state on `main`.** The branch is merged when all stages are done.

## 4. What exists (the facts that shape the design)

- A lifting part holds `sections`. Each reader takes the straight blend of surface points
  between two sections; two airfoils are never blended into one (core B1). The readers are
  in `mesh/` (plan, stations, lattice, loft, junctions, gates, position),
  `solver/drag_tables.py`, `sim/appendages.py`, `cad/binding.py`, `describe.py`,
  `project/document.py` (core A, surprise 10).
- The span place `eta` is the fraction of the length of the line through the leading edges
  of the sections (core B4). A Gomboc `t` is a spline parameter, not a length.
- A junction place exists only where the other part has a section (core surprise 3). One
  rule of 5 % of the chord finds the junction stations, the junction ends and the clearance
  gate; the `.foil` file has no key for a join (items 3).
- A Gomboc element gives its quarter-chord curve, chord, sweep, twist and section index at
  any `t` (0.43 ms for a call). The cut to sections refuses a twist law that is not zero,
  takes one airfoil for a surface, and reads no flap shape and no hinge place of the file
  (core C).
- The MiniPOC front wing of the file is straight with a constant chord; only the elevator
  has a curved planform. The hinge of the file is 0.5948 of the chord; the definition of
  today has 0.618 (core surprises 6, 7).
- Only a `Servo` and a `Shaft` make a signal. Commands, trim unknowns, the columns of the
  linear model and `joint_load_of` are keyed by servo or shaft. A flap has no name (core E).
- `Vessel.id` is one hash of the whole vessel, computed at each read. The mesh reads the
  shape only, but `build`, `scene` and `distances` compare the whole id (items 1).
- No trim, linear model or case result is kept. `__version__` is fixed, so no result sees a
  change of the code (items 2).
- The time step is in the mesh plan and in the config; the build refuses a difference
  (items 8).
- Each wrench is about the body origin in body axes; nothing needs the centre of gravity at
  the origin; `r x F` is written inline in about 6 places (items 5).
- A joint place is in the axes of its parent; a part point is in body axes (items 4).
- A section drag table is keyed by the hash of the airfoil points and is made by a script
  in the `tables` environment (core D).
- The studio server needs the YAML text in `craft.py`, `messages.py`, `picture.py`,
  `pieces.py`, `tree.py`, `values.py`, `session.py`; the page in `text/`, the piece tabs and
  the key rows (core G). 392 tests are of the YAML loader (core I).
- Measured on the MiniPOC (6f546ba): a load after an edit 0.652 s, of it 45 % the Gomboc
  sections made again, 20 % the `.foil` read, 13 % the vessel id; the mesh 0.373 s, of it
  the lattices and junctions 240 ms, the gates 74 ms, the vessel id 50 ms, the drawn surface
  10 ms.
- The pivot of the MiniPOC rudder is the origin of the aft file: `Parameters.bic` of the
  Gomboc project says of `XRud, YRud, ZRud` "Point of rotation centre measured in Rhino".
  The definition of today has the top leading edge of the rudder, 21.4 mm ahead.

## 5. What this design builds (the list of Denis)

| # | Item | Section |
|---|---|---|
| 1 | A part is a shape; the sampling is in the solve settings | 6.1, 6.2 |
| 2 | A `.foil` file read as it is; a STEP solid cut where the solver asks | 6.1 |
| 3 | Declared junctions | 6.3 |
| 4 | Loads for each element | 6.4 |
| 5 | Drag tables as an automatic kept step | 6.5 |
| 6 | One identity for each layer; the code in each identity | 6.6 |
| 7 | Kept results and out-of-date marks down to a trim | 6.7 |
| 8 | One solve-settings object | 6.8 |
| 9 | Results in chosen axes and about a chosen point; one wrench type | 6.9 |
| 10 | The Python definition: CAD axes, one placement type, signals on the mechanism, actuators apart, joint loads about the pivot of the definition | 7.1 to 7.3 |
| 11 | Parameters with a range; load cases; sensitivities | 7.4 |
| 12 | The viewer | 8 |
| 13 | The deletions | 10 |

## 6. The core

### 6.1 The shape

A lifting part holds one shape. A shape answers, for any `eta` in 0 to 1:

- the points of the mean surface at `(eta, x/c)` and the upper vector at `eta` (the lattice);
- the points of the surface at `(eta, s, side)` (the drawn surface, the gates);
- the station at `eta`: leading edge, chord, twist, lateral direction, airfoil (the drag
  tables, the junction drag, the named points, the mean chord);
- its corners: each `eta` where the tangent of the leading-edge line jumps, with the angle;
- its breaks: each `eta` where one element ends and the next starts, with the two names;
- its length and its mean chord.

It answers with points, not only with chord and twist, because the typed rule blends
surface points (core B1): only so can a typed part stay equal to today.

**One span measure.** `eta` is the fraction of the arc length of the leading-edge line. For
a typed part this is the `eta` of today. A shape from a spline makes the table from `t` to
arc length one time.

**Three kinds:**

| Kind | Made from | Between two asked places |
|---|---|---|
| typed | sections that the person gives (leading edge, chord, twist, airfoil) | the straight blend of today, by the code of today |
| spline | the laws of the elements of a `.foil` file, with its place and an incidence | the laws; the lateral direction is the true tangent |
| solid | a solid of a STEP file with its binding | a cut of the solid at the asked place, kept by its key |

- A spline shape of several elements joins them end to end. Two ends that do not meet
  within 1e-9 m are refused, with the distance.
- The airfoil of a spline shape is the section of the file at the rounded section index,
  as the file gives it: it changes in steps.
- The hinge of a flap on a spline shape is the hinge of the section of the file, unless the
  definition gives one.
- A cut of a solid is costly. The solve settings hold the rule for a shape that is costly to
  ask: the cuts are made at the places of the lattice lines; if the plan measures a cut
  above 50 ms, the rule is a set of cuts by a tolerance, with the straight blend between
  them, and the tolerance is a solve setting.
- The kitefoil becomes a solid craft in stage 3, with the origin of its CAD file (its
  `define.py` moves the origin by 88 mm and has 40 stations by hand). Its numbers move then;
  the report of stage 3 gives by how much.
- The check "distance of the part to its source" and the import report go: a spline part
  lies on its source. For a solid with the tolerance rule, the distance of the blend to the
  solid is a gate of the mesh.

### 6.2 The sampling

Each reader of a part asks the shape and no reader reads `sections`:

- **The lattice** asks the mean surface at its strip lines. Its hard points are the ends,
  the flap ends, the corners above the limit of today (30 degrees), the junction places and
  the breaks.
- **The loft of the mesh** (the gates and the buoyancy read it) has its stations at the
  lattice lines, the corners, the breaks and the two tips. A typed part adds the stations of
  its sections and nothing more: the rule of today, so its buoyancy does not move. A spline
  or solid part adds places until two neighbours differ by less than a tolerance of the
  solve settings.
- **The first surface of the viewer** (section 8) is for the eye only: the shape at the
  corners, the breaks and places by the same tolerance, with no lattice. No number is read
  from it.
- **The drag tables** take an airfoil at each place where the airfoil of the shape changes:
  the sections of a typed part (as today, with the linear mix between two), the steps of the
  section index of a spline part (no mix inside one step), the cuts of a solid.
- **The junction drag and the pod drag** ask the station at the end.

### 6.3 Junctions are declared

A part says on which part an end stands: `ends_on` (section 7.2). The core finds the place
on the other part, which becomes a hard point of that part. Distances are measured as
today: from the points of the line of the end to the mean surface of the other part, and to
the line of a station of it.

- When a corner, a break or a section station of the other part has its line within 5 % of
  the end chord from the line of the end, the place is the nearest of these. So the
  junctions of a typed craft are where they are today, and a rudder that stands on the
  joint of two elevator elements stands on that joint.
- Else the place is the `eta` whose station line is nearest to the line of the end.
- An end that is declared and is more than 5 % of its chord from the mean surface of the
  other part is refused, with the distance.
- An end that is not declared and is within 5 % of its chord from another part gives a
  warning that names both parts: it is a free tip.
- The move of the end rows onto the other part (the foot snap) stays as it is.
- The search of junction stations and of junction ends is deleted.

### 6.4 Elements

A shape keeps the names of its elements and their `eta` ranges (a typed part has one
element with the name of the part). A result gives the loads of each element: the strips
of its range. No strip crosses a break.

### 6.5 Drag tables are made by a step

A solve with section drag needs the table of each airfoil that 6.2 lists. A table is a kept
result: its key is the hash of the airfoil points, the hinge, the flap range, the Reynolds
range, the two transition settings and the version of the table maker (a number raised by
hand). The flap range is the travel of the flap. The Reynolds range comes from the speed
range of the solve settings and the chords of the strips that use the airfoil, with the
margins of the script of today (0.8 and 1.25), then rounded outward on a fixed grid so that
a small change of a speed or of a chord makes no new table; the plan picks the grid. A
table that is not kept is made by a job in the `tables` environment (NeuralFoil, as the
script of today) and kept on the disk. Until it is there the solve waits, with a mark; it
is not an error.

Tables can also be given by hand in the solve settings; they are then taken as they are.
The typed crafts of the tests do this with the table files of today, so their results do
not move and the default test environment needs no NeuralFoil. The script
`make_section_tables.py` and the folders of tables beside the MiniPOC and the kitefoil are
deleted in stage 3.

### 6.6 One identity for each layer

| Layer | What it holds | Who reads it |
|---|---|---|
| shape | each shape, each pod, each flap place and hinge, each junction, the name of the joint of each part (the foot snap reads it) | mesh, scene, tables, all below |
| mechanism | each joint (pivot, axis, limits), the limits of each flap and of each propeller speed | engine build, trim, advance, scene |
| mass | the body, the point masses | trim, advance, scene |
| propulsion | each propeller and its curve | trim, advance, scene |
| sensors | each radar | scene |
| actuation | each actuator | advance, linear model |
| references (stage 3, Task 7; AMENDMENT written by an implementer, not approved: for Denis) | each reference: the SHA-256 of its file, its placement against the body axes, `measure`, `match`, the deflection; not the path (the whole id holds it) | nothing yet (the keys of a kept read and of a distance are made apart: the read key holds the SHA-256, the placement, the deflection, the budget and the kernel settings, and `match` only as its group names, not `measure`; the distance key holds the points of the part, the read keys with their groups and the cap) |
| solve | mesh settings, flow settings, viscous settings (three ids) | mesh, engine |
| code | the bytes of the source files of the package | the mesh, each trim, linear model and case result |

- A craft gives the id of each layer. Each is computed one time for a craft object.
- Each object that is made from a craft records the ids of the layers that it read. A
  consumer compares those ids only. The mesh records the shape id and the mesh-settings id:
  a mesh is good for each craft with that shape.
- The id of the whole craft stays, for the saved project.
- The code id replaces the fixed `__version__` in each `made_by`, and it is in the key of
  each result of the solver (6.7). A result that is costly and whose maker changes seldom (a
  cut of a solid, a reference read, a distance, a drag table) keeps the version by hand of
  its maker in its key, as today, and not the code id: else each commit would make them
  again.
- The name of the device is recorded in a result; it is not in an id.

### 6.7 Kept results

Rule K0 (keep by construction): a function whose result is kept takes plain, resolved
inputs only, and its key is the hash of all of them: the ids of the layers that it reads,
the ids of its settings, its own arguments, and the code id or the version of its maker
(6.6). No key is made from a text or from a name alone.

| Kept | Key | Where |
|---|---|---|
| the read of a `.foil` file | the hash of its bytes | memory |
| the arc-length table and the samples of a shape | the shape id, the asked places | memory |
| a cut of a solid | as today | disk |
| a reference read, a distance | as today | disk, memory |
| a mesh | shape id, mesh-settings id, code id | memory, disk |
| a drag table | 6.5 | disk |
| a trim | the ids of all layers but actuation and sensors, the solve ids, the trim problem, the engine, the code id | disk |
| a linear model | the key of its trim, the actuation id | disk |
| the result of a case | the ids, the case, the engine, the code id | disk |

A trim reads no actuator: the limits that it reads (the travel of a joint and of a flap,
the speed range of a propeller) are in the mechanism layer.

- A kept trim holds its solution, its loads and the settled state of the flow, so that a
  linear model can start from it. The plan measures its size.
- `hs.status(craft)` lists each kept result of a craft with its state: current, or out of
  date with the layer that changed.
- The holder in memory has at most 16 keys for each kind.

The test of K0: for each edit of a list, a run with warm kept results gives the same
result as a run with none, with a difference of exactly 0. The list has one edit or more in
each layer, and an undo of each.

### 6.8 One solve-settings object

`hs.Solve` holds what `MeshPlan`, `PartPlan`, `Config`, `Lattice` and `Viscous` hold today:
the time step one time, the reference speed and the speed range, the fields of a part plan
by part name, the flow settings, the density, the transition and the viscosity, the engine,
and the new sampling settings (the tolerance of the loft, the rule for a costly shape),
and tables given by hand. It gives three ids: mesh, flow, viscous. The old objects are
deleted. It is not a part of `hs.Craft`: each call that meshes or solves takes the craft and
the settings.

### 6.9 Results

- One wrench type: a force and a moment about a named point in named axes, with `about(point)`
  and `in_axes(axes)`. The inline `r x F` goes.
- A result is about the body origin in body axes, as today. It also gives each wrench about
  the centre of gravity, and in the axes of the craft file.
- A joint load is asked by its joint, about the pivot of the definition. What it leaves out
  stays as today.

## 7. The definition in Python

The sketch of the MiniPOC is `~/claude-scratch/2026-12-01/studio-editor/minipoc_sketch.py`
(second version). It shows the form; the names of this section are the binding ones.

### 7.1 The file and its axes

A craft file is a Python file with a function `craft(p: hs.Params) -> hs.Craft`. It can
have a second function `solve(p: hs.Params) -> hs.Solve`: the solve settings that the boat
is used with by default (the commands and the studio take them). Nothing happens at import.
`hs.load(path, params=None)` runs the file and gives the craft, the solve settings (None
with no `solve`) and the parameters.

- `hs.Craft(name, axes, body, parts, actuators, references)` is frozen. It replaces
  `hs.Vessel` and the tuple class of parts; `craft.part(name)` gives a part.
- `axes=hs.Axes(forward, starboard, down)` says in which axes the file is written: signed
  axis words, a rotation, as `AxesMap` today. Each place, direction, axis and inertia of the
  definition is turned to body axes when the craft is made. The origin does not move: the
  body origin is the origin of the file.
- `hs.Placement(at_m, axes, unit)` is the one way to place an outside file: `at_m` is where
  the origin of the file is, in the axes of the craft file. The reading "the body origin in
  the file" of the STEP sources of today is deleted. (AMENDMENT written by an implementer in
  stage 3, not approved: for Denis.) Ruling X11 of stage 3: `axes` are the axes of the file
  against the axes of the craft file (the default: the same axes); the craft composes them with
  its own axes by index and sign when it is made.
- `hs.Body(mass_kg, cg_m, gyradius_m)` or `inertia_cg_kgm2`.

### 7.2 Parts, mechanism, actuation

- `hs.FoilFile(path, at_m)` reads a `.foil` file. `.foil(name, elements, incidence_deg,
  flaps, on, ends_on)` and `.strut(name, elements, on, ends_on)` give a part with a spline
  shape. `elements` is in the order of the span; the file as a whole, both sides, is one
  list of its elements.
- `hs.Foil(name, sections, ...)` and `hs.Strut(...)` stay for a typed part. `hs.Solid(...)`
  gives a part from a STEP solid.
- `hs.Joint(name, at_m, axis, limits_deg, parent=None)`: `at_m` is in the axes of the craft
  file at zero angles, also for a joint with a parent. A part is on a joint by `on=joint`.
  The frame tree is made from the joints.
- `ends_on` is the only way to declare a junction: a mapping from an end (`"first"`,
  `"last"`) to the part that the end stands on.
- `hs.Flap(name, hinge_x_over_c, limits_deg, span_m or eta)`: a flap has a name. `span_m`
  gives, for each element, the range in metres along the element, from its end that is
  nearer to the centre plane of the craft (for an element with both ends at one distance:
  from its first end in the order of the part). So the numbers of Gomboc (`Stops`) are
  used as they are, the same on the port and the starboard element.
- `hs.Propeller(..., limits_revps)`: the speed range of a propeller is with the propeller.
- The signal belongs to what moves: `joint.angle`, `flap.angle`, `propeller.speed`. The
  command of each is `<name>_cmd`.
- An actuator names what it drives, by object: `hs.FirstOrder(name, drives,
  time_constant_s, limits=None)`. `drives` is one thing or several; several get one
  command, `<name>_cmd`. The model is the first-order law of today.
- A thing with no actuator follows its command at once, inside its limits.
- The limits of the mechanism are the travel: the state is kept inside them, and the trim
  and the checks read them. A limit of an actuator is optional, must be inside the travel
  (else it is refused), and only clips the command in a time march.
- `hs.Servo` and `hs.Shaft` are deleted. A state and a joint load are keyed by the joint,
  the flap or the propeller. A trim unknown and a column of the linear model are keyed by
  the command: the things that one actuator drives are one unknown.
- A unit that exists two times is a function that is called two times. There is no mirror
  key. `hs.reflected(part)` gives the reflection of a typed part about the centre plane.

### 7.3 References

`hs.Reference(path, placement, measure=True, match=None)`. A shell of the file whose name
is the name of an element of a part is matched to that part; `match` gives the rest.

### 7.4 Parameters, load cases, sensitivities

- `p.number(name, value, low, high)` gives the value of a parameter and makes it known. With
  no other source the value is the one written.
- The values that the studio or a study chooses are in one file beside the craft file,
  `<name>.params.json`: named sets of values and the name of the set in use. A set is a load
  case. `hs.load(path)` takes the set in use when the file exists; `params="ballast"` takes
  a set by name; a mapping gives values directly, and an empty mapping gives the values
  written in the craft file.
- `hs.sensitivity(path, of, to)` gives the derivative of the outputs of a trim to each
  parameter by central differences, with the kept results. It reports the result with two
  step sizes; the step is a fraction of the range of the parameter.

### 7.5 The commands

Each command that took a YAML top file takes a craft file: `describe`, `check`, `mesh`,
`references`, `distance`, `pose`, `export rhino`, `studio`, `project types`. `hs build`,
`hs stations` and `hs schema` are deleted. `hs status` is new (6.7). The saved project
folder stays as the written form of a craft (it holds the laws of a spline shape, so that it
is complete without the `.foil` file); it is written by a command, never by hand.

Amended 2026-12-07 (A1): a saved project holds the path and the SHA-256 of each `.foil` file.
A saved project with a spline part does not load without the `.foil` file of that part. No `hs`
command writes a saved project today (decision 12 is not built). `python -m vessels.projects`
writes those of `vessels/`.

## 8. The viewer

`hs studio craft.py`. The page shows; it changes only the parameters.

```
 minipoc | front_251017_v4.foil ×
 ┌ Tree ─────────────────┐                                   ┌ Parameters ─────────┐
 │ SOURCES               │                                   │ set: default ▾      │
 │  ◉ front…v4.foil  ▣   │        (the view)                 │ mass_kg      71.1   │
 │  ◉ aft…5cm.foil   ▣   │                                   │ ├───────●──────┤    │
 │  ◉ surfaces.stp       │                                   │ incidence_deg  2    │
 │  ○ hull.stl           │                                   └─────────────────────┘
 │ CRAFT                 │   ┌ Code ──────────────────────────────────────────────┐
 │  Body                 │   │ 41  yaw = hs.Joint(f"yaw_{side}", at_m=file.at_m,  │
 │  Foils  Struts  Pods  │   │ 42 ✗    axis=(0.013361, 0.0),                      │
 │  Joints  Actuators    │   │         axis: give three numbers                   │
 │ SOLVE                 │   └────────────────────────────────────────────────────┘
 │  Mesh ◌ waiting       │   band: old: the craft file has 1 error
 │  Checks ◌ waiting     │
 │ RESULTS               │
 │  trim 6 m/s  out of date: mass
 └───────────────────────┘
```

- **The tree** has four groups. SOURCES lists each outside file, the sources and the
  references in one list; a file that a part is built from has a mark (▣); each has an eye
  that shows or hides it in the view. CRAFT lists the body, the parts by kind, the joints
  and the actuators. SOLVE lists the settings, the mesh and the checks. RESULTS lists each
  kept result of the craft with its state.
- **A source opens in its own tab**: the file alone in its axes; for a `.foil` file its
  elements, its curves of chord, sweep, twist and section along the span, and its sections;
  for a reference its groups. The panel shows its placement. There are no piece tabs.
- **The code card** shows the craft file and the files of its folder that it imports, read
  only. A click on a part shows the line that makes it; the cursor on that line selects the
  part. An error is on its line, from the traceback or from the place that the core records.
- **The parameters card** has a slider and a number for each parameter and the list of the
  sets. A change goes to the params file and gives a new picture.
- **The loop.** The server watches the craft file, the Python files of its folder, the
  params file and each outside file that the craft read. A change runs `craft(p)` in a
  worker process that has the package loaded. The picture comes in two parts: the shape at
  once (the drawn surface, the tree, the panels), then the mesh and its checks, which have
  the state `waiting` until they come. A part or a reference is sent again only when it
  changed; a job continues unless its input changed.
- **An error** of the craft file keeps the last good picture, with less colour and the band.
  The selection, the isolation and the tabs stay.
- **Out of date** is told by the ids of 6.6: a node of SOLVE or RESULTS says which layer
  changed.

Times, hard bands (MiniPOC, one run, the median of 5 changes): from the save of the craft
file, or the move of a slider, to the frame that shows the shape: under 0.5 s, for a change
of a mass, of the incidence and of a place of a file. The time to the mesh is reported. A
miss is a failed gate of the stage: it is reported with its numbers and Denis rules; the
band and the measure are not changed to pass.

## 9. What stays from the editor design

Rule K0 and its test; the two parts of a picture; the last good picture with its band; the
watch of the files; "nothing is sent again or stopped unless its input changed"; the line
ends and the pause do not apply (no text is typed in the page). The buffers, the undo
history, the save and the question on a changed file are not built.

## 10. What is deleted

- The YAML loader: `src/hydrosandbox/craft/`, with its 392 tests; `hs build`, `hs stations`,
  `hs schema`; the guide `docs/write-a-craft.md`, written again for a craft in Python. What
  stays of it, on built objects: the distances to a reference, the named points, the
  reflection rules (stage 0 moved them). The steps, the cut of a solid, the read of an
  open-water curve and the upper-side rule had no caller without the loader: stage 0 deleted
  them (ruling Z1) and stage 3 writes what it needs again from the code of commit 6f546ba.
- `vessels/minipoc/define.py`, `make_tables.py`, the YAML and CSV files; `vessels/minipoc/minipoc.py`
  is the craft. The kitefoil the same.
- `hs.Vessel`, the tuple classes of parts, `hs.Servo`, `hs.Shaft`, `MeshPlan`, `PartPlan`,
  `Config`, `Lattice`, `Viscous` as separate objects, the import report and the gate
  `source_position`, the search of junctions, `scripts/make_section_tables.py`.
- In the studio: the server modules of the YAML text, the piece tabs, the key rows, the
  places of keys, the text card of YAML files. Protocol 5.

## 11. The stages

One branch, `craft-python`, merged one time at the end. Each stage has its own plan and
ends with the whole core tier, one time. The studio does not work on the branch between
stage 0 and stage 5.

| Stage | What | Gate |
|---|---|---|
| 0 | Delete the YAML loader, its tests and its commands; move what stays (section 10) | the tests that stay pass |
| 1 | The shape interface and the typed kind; each reader asks the shape | each typed craft: difference exactly 0 |
| 2 | `hs.Craft`, `hs.Solve`, axes and placement, signals on the mechanism, actuators, declared junctions, breaks, the ids of the layers, the code id, the wrench type; the saved project in its new form | each typed craft: difference exactly 0 |
| 3 | The spline kind and the solid kind; the tables step; the MiniPOC and the kitefoil as craft files | the two tests of a spline (below); the report of stage 3 |
| 4 | Kept results down to a trim, `hs.status`, parameters, load cases, sensitivities, the commands | the test of K0 |
| 5 | The viewer | the times of section 8; the whole studio tiers |
| 6 | The guide; the last deletions | whole tiers on the final tree |

In stages 1 and 2 the MiniPOC and the kitefoil stay typed: their `define.py` is moved to
the new objects with its sections as they are, and their saved projects are written again
from it (the save and the load of a project move to the new form in stage 2). Stage 3
deletes the two `define.py` files.

The two tests of a spline (stage 3): (1) a made `.foil` file of a straight, tapered wing
with no twist and one airfoil gives the lattice nodes of the typed part with a section at
each end, within 1e-12 m; (2) on a made `.foil` file with a curved chord law and a curved
quarter-chord line, the chord and the quarter-chord point of each lattice line are those of
the laws of the reader at that place, within 1e-12 m.

The report of stage 3: the MiniPOC as a craft file against the saved typed MiniPOC of
today, on the same captive cases and one trim at 6 m/s: the difference of each load and of
each trim unknown, part by part. It gives the effect of each change alone, in this order:
the spline shapes (with the mass, the pivot and the hinge of today); then the pivot at the
origin of the aft file, with its effect on the joint loads; then the hinge of the file;
then the mass and the centre of gravity of decision 8. No band: the last step gives the new
reference values. The same report gives the kitefoil as a solid craft against its typed
form of today.

## 12. What is not known, and the risks

Not known:

1. **The place of the front file.** `yFoil` is 0.372125; the definition of today uses
   0.3719999999999999 to close the centre. With the whole file as one part, the plan reads
   from the file where its two halves meet and says what the right place is (Denis: ok).
2. **The twist law of a `.foil` element**: how Gomboc applies it (decision 10).
3. **The radii of gyration** are those of today (0.338 x 1.08, 0.195 x 2, 0.191 x 2 m), which
   `Parameters.bic` has too.

Risks:

- **The size.** The change deletes or rewrites the definition layer, the mesh inputs, the
  keys of the simulator and most of the studio server. The gates of exactly 0 on the typed
  crafts are what makes it safe; a stage that cannot hold them stops.
- **Each id changes**, so each saved project, kept result and the store of reference
  results of the tests are made again. The plan of stage 1 measures the time of that.
- **A cut of a solid for each lattice line** can be slow; 6.1 has the fallback.
- **The code id** puts each kept mesh, trim and case result out of date at each change of
  the package. This is honest and it costs the time of those results after each update.
- **The kept state of a trim** can be large.
- **Arbitrary code in the worker.** A craft file can loop or take memory. The worker has the
  memory limit of the jobs and a time limit; a stop ends the process.
- **Declared junctions on a typed craft** must land on the places of today (6.3); the gate
  of stage 2 shows it.

## 13. Left to the builder

- The form of the shape interface (a protocol or a base class) and the names of its calls.
- How the frame tree is made from the joints, and the form of the document of each new
  object.
- The form of the holder of kept results and of `hs.status`.
- How the worker of the viewer starts and stays warm.
- The look of the cards, with the tokens of the page.
- The display tolerance of the drawn surface.

## 14. My calls, for Denis to check

1. One branch, merged one time; the studio is off on the branch until stage 5.
2. `hs.Craft` replaces `hs.Vessel`; the parts are a list, asked by name.
3. `eta` is the arc length of the leading-edge line for each kind of shape.
4. A junction is declared; an end near a part with no declaration is a free tip with a
   warning.
5. The hinge of a flap comes from the `.foil` file unless given.
6. A thing with no actuator follows its command at once.
7. One actuator can drive several things with one command.
8. A joint place is in the axes of the craft file, also under a parent.
9. A load case is a named set of parameter values in the params file; this file is the only
   one that the studio writes.
10. The drag tables are made by a job when a solve needs one.
11. The code id is a hash of the source files of the package.
12. The saved project stays, written by a command.
13. A solid is cut where the lattice asks, with a tolerance rule as the fallback.
14. No unit tab in the studio; a source tab only.
15. The solve settings are not in the craft: a craft file can give them in a second
    function `solve(p)`.
16. The kitefoil becomes a solid craft at the origin of its CAD file; its numbers move and
    stage 3 reports them.
17. The range of a flap on an element is measured from the end nearer to the centre plane.
18. The speed range of a propeller is with the propeller, not with its actuator.
19. The costly geometry results (cuts, reference reads, drag tables) keep a version by hand
    in their key; the solver results take the hash of the code.
20. The place of a junction on the other part is its nearest corner, break or section
    station when one is within 5 % of the chord, else the nearest station line.
21. Tables given by hand stay possible; the tests use them.

## Results of stage 0 (2026-12-01)

Stage 0 is done on the branch `craft-python`, commits a748f60 to e12ed36 (17 commits). Plan:
`docs/superpowers/plans/2026-12-01-craft-python-stage0.md`. Records of the run (ledger, briefs,
reports, reviews): `~/claude-scratch/2026-12-01/python-craft/stage0-sdd/`.

### What exists

- No `hydrosandbox.craft`. 121 files changed against `main`, 20 443 lines deleted, 1 303 added.
- `hs.reference.distances(specs, mesh, ...)` (`reference/distances.py`): the measure of the
  loader on built objects. It refuses a part name of `match` that the mesh does not have, a
  group name that the reference does not have (with the nearest name), and two specs of one
  name. It gives no note from a text.
- `hs.export.points(vessel)` (`export/points.py`): `first` and `last` are the two ends of the
  span (ruling Z3).
- `hydrosandbox.definition.reflection`: `reflect`, `reflected_axis`.
- The `hs` command has `new-reference`, `describe`, `check`, `mesh`, `project types`,
  `cad solids`, `studio`. Each of the first five takes a project folder only.
- Test crafts built in Python: `tests/built_crafts.py` (`two_masses`, `twin_elevators`,
  `saved_minipoc`), `tests/minipoc_reference.py` (the references of the MiniPOC).
- `ruamel.yaml` is no longer a dependency.

### Tests

- The whole core tier, one run, on ec2c46b: 2058 passed, 1 skipped, 171 deselected, 532 s,
  under a 6 GB cap (2652 passed on `main`: the YAML tests are gone, less the new tests). After
  the fix wave only the covering tests ran on e12ed36: 134 passed, and 14 of the Rhino export.
- No tolerance and no expected number changed. The distances of the MiniPOC to its STEP file
  on the saved MiniPOC stay inside each bound (95th percentile: front foil 2.629 mm, struts
  1.033 and 0.433 mm, rudders 0.312 and 0.317 mm, elevators 0.115 mm).
- Twelve general behaviours had their only test in a YAML test. The reviews found them and
  each has a test again on a built craft: four of the distance measure (two references, the
  default cap, the text of the nearest groups, a matched group with no triangle), the size
  limit of a STEP file, an empty `match` list in one of two references, the cap in the key of
  a kept distance, the loft of a pod, the pose of a parent frame on a point mass, the two
  tests of `station_points`, the box of the hull, the pickle of an error.

### Rulings of the run (Denis ruled on none)

- Z1: the steps, the cut of a solid, the open-water read and the upper-side rule are deleted,
  not moved (above).
- Z2: `hs references`, `hs distance`, `hs pose`, `hs export rhino` are deleted until stage 4
  (they took a YAML file only; a project folder holds no references).
- Z3: `first` and `last` of a part are the ends of its span.
- Z4: the test crafts are new typed crafts, not copies of the YAML crafts.
- R1: `tests/minipoc_reference.py` copies the values of the YAML file as literals.
- R2: one test of the distances has no band on a percentile (no flat part in the fixture).
- R3: `two_masses` has a parent frame for each rake frame, so that the pose of a parent frame
  on a point mass keeps its test.
- R4: the general distance function checks the group names of `match`.
- R5: `pixi run lint` has six import-order errors in `studio/server/`; `studio/` is off on
  the branch until stage 5; the lint gate until then is `ruff check src tests scripts vessels
  examples`.
- R6, R7, R8: the lost tests above are written again in stage 0, also where the plan had
  told to delete the YAML test; one fix wave after the final review.
- R9: no second whole tier after the fix wave.

### Carry-over

- Stage 1: the lint gate of R5; a baseline of arrays of each typed craft at e12ed36 (lattice
  nodes, loft points, `station_points`, `hs.export.points`, captive loads), with `two_masses`
  and `twin_elevators`, before a reader changes; the two fixture files in `KEY_PATHS` of
  `tests/oracle.py` if stored results use them.
- Stage 2: `_plan` is written in two test files; `_source` of `project/typegen.py` has six
  parameters for one caller.
- Stage 3: the deleted code to write again is at 6f546ba (`craft/steps.py`, `craft/sources.py`
  `cut_step` and `open_water`); the CAD axes map of the MiniPOC is typed in three test files.
- Stage 4: the four commands of Z2, with the tests of `tests/test_cli.py` at 6f546ba as the
  list of what they did; `hs check foo.yaml` says "project folder"; the docstrings of
  `reference/distances.py` say `measure: true`.
- Stage 5: the studio server and its six lint errors; the README studio section and two
  studio scripts name YAML files.

## Results of stage 1 (2026-12-01)

Stage 1 is done on the branch `craft-python`, commits 1d784b3 to 6388b2d. Plan:
`docs/superpowers/plans/2026-12-01-craft-python-stage1.md`. Records of the run (ledger, briefs,
reports, reviews): `~/claude-scratch/2026-12-01/python-craft/stage1-sdd/`.

### What exists

- `hs.Shape` (`definition/shape.py`): the interface of section 6.1 without breaks and elements.
  Members: `length_m`, `mean_chord_m`, `stations`, `corners`, `airfoils`, `mean_surface`,
  `surface`, `chord_line`, `station`, `airfoil`. Records `hs.Corner` (`eta`, `where`, `turn_rad`,
  `lateral`, `mitre`, `lateral_cos`) and `hs.Station`. `BEND_LIMIT_RAD` is there.
- `hs.TypedShape` (`definition/typed_shape.py`): the typed kind. It holds the station rule that
  `mesh/stations.py` had, with no change of an expression, and `hs.StationFrames`.
- `Foil.shape` and `Strut.shape`: made at the first ask, not a field. The field `sections` stays
  (ruling S1), so no document, no id and no saved project changed in this stage.
- Each reader of `src/hydrosandbox` asks the shape. `mesh/stations.py` and `segment_lengths_m`,
  `station_eta`, `mean_chord_m`, `part_owner` of `mesh/plan.py` are deleted. A guard test
  (`tests/definition/test_no_section_reader.py`) refuses a read of `.sections` outside
  `definition/parts.py` and `definition/typed_shape.py`, a call of `typed_shape(` outside
  `definition/` and `cad/binding.py`, and an import of the typed kind by `mesh/`.

### The gate: each typed craft, difference exactly 0

- `tests/baseline`: 8258 digests over 14 crafts (reference boat, small reference boat, user boat,
  tee, tip plates, two masses, twin elevators, the saved MiniPOC and kitefoil, the MiniPOC and
  the kitefoil of their `define.py`, a rectangular and an elliptic validation wing, and
  `hard_part`: 5 sections, bends of 40 and 10 degrees, sweep, twist, taper, two airfoils, a
  strut on an inner section). Recorded: the station rule of each part, the lattices, the lofts,
  the junctions, each field of each gate result, the named points, the solver layout, the
  appendages, the strip tables and their mix, a captive solve with and without tables, the
  plan, the ids, the `describe` document, the deviations of the import reports.
- The digests were made by the code of stage 0 (the recorder gave the same file on an extract
  of the `src/` of e12ed36). The file never lost or changed a line after that. The final tree
  gives each digest: the difference is exactly 0, bit for bit.
- Not in the baseline: crafts that a test builds inline (their tests cover them, and the task
  reviews compared each moved expression line by line); the 36 stored reference results of the
  tests were made again on the new code, not compared with stage 0.

### Tests

- The whole core tier, one run, on f9f4b39: 2132 passed, 1 skipped, 171 deselected, 543 s,
  under a 6 GB cap (stage 0: 2058 passed, 532 s).
- The CAD tier, one run, on f9f4b39: 96 passed, 153 s.
- After the fix wave only the covering tests ran, on 6388b2d: `tests/baseline` with the CAD
  craft 15 passed (77 s); `tests/definition`, the readme and the import boundary 178 passed.
- No tolerance and no expected number changed. No test of `tests/mesh` changed in Task 3.

### Rulings of the run (Denis ruled on none)

- S1: `sections` stays a field of `Foil` and `Strut`; `shape` is made at the first ask.
- S2: `Shape` is a base class in `definition`; the kinds of stage 3 are in higher layers.
- S3: a typed shape gives `station(eta)` between two sections as a linear blend; no reader asks
  there.
- S4: `airfoil(eta)` of a typed shape is refused between two sections with different airfoils.
- S5: `breaks` and `elements` wait for stage 2.
- S6: the measure of the time to make each id and stored result again (section 12) moves to
  stage 2: no id changed in stage 1.
- S7: a geometry error is raised by the first call that needs the value, as before.
- S8: `Corner.lateral_cos` (the normals gate needs it; no sum made again for one row).
- S9: on a part with a fault of the station rule and a second fault, `hard_points`,
  `lattice()`, `mesh.lattices`, `gates.ring_min_width` and `gomboc.surface_deviation` raise
  the refusal of the station rule first. `hs.mesh` does not change.
- S10: `BEND_LIMIT_RAD` is in `definition/shape.py`; `mesh/` does not import the typed kind.
- S11: known limit: with two stations that round to one `eta` (a segment below about 1e-16 of
  the span) `station` gives the row of the first of them. Such a part already failed before.
- B1 to B3 (the baseline): tables of each craft where it has them; each craft is meshed
  unchecked and each field of each gate result is recorded; numbers and texts are recorded too.
- F1: the kitefoil of its `define.py` is in the baseline under `cad_slow`; `tests/baseline` is
  in the `test-cad` task (about 70 s more).
- The whole tiers ran before the final review; after the fix wave (docstrings, tests, exports,
  one baseline craft) only the covering tests ran.

### Carry-over

- Stage 2:
  - the plan says which baseline keys may change (`ids/*`, the id values in `describe`,
    `part_id`, gate messages that say "section station");
  - the recorder calls `junction_stations`, `MeshPlan`, `Config`, `Viscous`, `Vessel`, which
    stage 2 deletes: its rewrite is a reviewed task before a reader moves; the arrays of stage
    0 are in `~/claude-scratch/2026-12-01/python-craft/baseline-e12ed36/` for a check by array;
  - the owner text of an error lives in the shape; a shape made before its part does not know
    the part name;
  - `Shape` has no id (sections 6.6, 6.7 key the samples by the shape id);
  - `to_document(part)` still walks `sections` (the identity of the position gate, `part_id`);
  - refuse stations that do not increase strictly (S11);
  - the junction search takes the ruled triangles between station lines as the surface of the
    other part: exact for a typed part only;
  - `breaks` and `elements`; the lattice and the loft read them;
  - the measure of S6.
- Stage 3:
  - `airfoils` has no law between its entries and the drag tables mix linearly: a spline needs
    steps with no mix (6.2);
  - `stations` is the default sampling of the loft: define the own stations of a spline and of
    a solid, and add the corners and breaks to the loft by name;
  - members with a typed meaning: `Corner.mitre`, `Corner.where`, `Station.chord` "before the
    mitre", the jump of `Station.lateral` at a typed section;
  - `lateral_cos` of a new kind is the clipped dot product of the two rows of `Corner.lateral`;
  - the binding and the Gomboc deviation take the middle of two stations (exact for a ruled
    surface only); they go with the import report;
  - a solid kind needs kept samples (the lattice asks `mean_surface` two times, the junction
    search reads all stations two times); a kind with kept values drops them in its pickle;
  - `scripts/make_section_tables.py` and `scripts/validate_stage2a.py` read `.sections`;
  - the CAD binding makes a typed part to get the frames: decide if it stays when the kitefoil
    becomes a solid craft.

## Results of stage 2 (2026-12-03)

Stage 2 is done on the branch `craft-python`, commits 9c4d034 (the plan) to fe2f85b (87 commits;
212 files changed; in `src/` 70 files, 6259 lines added, 3206 deleted). Plan:
`docs/superpowers/plans/2026-12-01-craft-python-stage2.md` (its rulings T1 to T23 are there, each
with its reason and its cost). Records of the run (ledger, briefs, reports, reviews):
`~/claude-scratch/2026-12-01/python-craft/stage2-sdd/`. Inventory made before the stage:
`~/claude-scratch/2026-12-01/python-craft/stage2-inventory.md`.

### What exists

- `hs.Craft(name, parts, *, body, axes=hs.Axes.BODY, actuators=())`: frozen; the parts are a
  list; `craft.part(name, kind=None)`; `craft.own(item)` gives the craft's object for an object
  that a person made. `hs.Body(mass_kg, cg_m, gyradius_m or inertia_cg_kgm2)`. `hs.Vessel`, the
  tuple classes of parts, `hs.RigidBody`, `project/typegen.py` and `hs project types` are
  deleted.
- `hs.Axes(forward, starboard, down)`: a frozen record of three signed axis words, a rotation.
  A craft written in other axes is turned to body axes by index and sign when it is made;
  `craft.part(name)` gives the turned part. The craft document holds the turned parts and the
  axes of the file. A second turn is refused (a mark in the declaration site of each turned
  object).
- The mechanism: `hs.Joint(name, at_m, axis, limits_deg or limits_rad, parent)` (its place is in
  craft axes at zero angles, also under a parent), `hs.Mount(name, at_m, rotation, parent)`,
  `hs.Flap(name, hinge_x_over_c, limits, eta)`, `hs.Propeller(name, position_m, diameter_m,
  limits_revps, ...)`; each owns its signals (`angle`, `rate`; `speed`) and its command
  `<name>_cmd`; a part is on a joint or a mount by `on=`. The actuation is apart:
  `hs.FirstOrder(name, drives, time_constant_s, limits=None)`; a thing with no actuator follows
  its command at once; one actuator on several things gives one command. `hs.Servo`,
  `hs.Shaft`, the frame builder and `frame=` are deleted; the frame tree is internal.
- Declared junctions: `ends_on={"first": other, "last": other}` on a foil or a strut; the place
  rule of 6.3; `hs.JunctionWarning` for a near end that is not declared (an error in the test
  settings). The junction search is deleted. `shape.elements`, `shape.breaks`,
  `result.loads.element(part, element)` (for an element that is the whole part).
- `hs.Solve(dt_s, reference_speed_ms, speed_range_ms, ...)` with `hs.PartMesh`,
  `solve.with_(...)`, `solve.with_part(...)`, three ids (mesh, flow, viscous). `MeshPlan`,
  `PartPlan`, `Config`, `Lattice`, `Viscous` are deleted. A saved project holds `craft.json` and
  `solve.json`.
- `craft.ids` (shape, mechanism, mass, propulsion, sensors, actuation, whole), each made one
  time. A mesh records the shape id, the mesh id and the code id; `hs.build` accepts a mesh for
  each craft with that shape. `hs.part_shape_id(part)` keys the import report.
  `hs.code_id()` (a hash of the source files, made at import) is in each `made_by`.
- `hs.Wrench(force_n, moment_nm, about_m, axes)` with `about` and `in_axes`; the eight places of
  `sim/` that made or moved a moment by hand use it; `Result.cg_m`, `Result.wrench(part,
  about=)`.

### The gate: each typed craft, difference exactly 0

- Task 1 put the simulator in the baseline with the code of stage 1 (no `src` file changed
  before commit 05c44fa): trims, marches, joint loads, statics, actuator steps, propulsion,
  appendage loads, the order of the commands, limits and time constants, on the reference
  engine and on the Warp engine (two processes give the same bytes on this GPU).
- The final review compared the file on the data. From the end of stage 1 (463f752) to the
  head: all 5838 keys of the frozen families are equal and none is gone. From the end of Task 1
  (c024cd1): 9077 of 9157 frozen keys are equal, 0 changed, 80 gone. The 80 are the keys of
  ruling T19 (the two validation wings with no flap lost their dummy servo; each of their 72
  `captive/moved` keys equals its `captive/plain` twin). No frozen key changed or was added
  after Task 1, but the 8 keys of the clip to an actuator limit (fix wave). The file has 11880
  lines at the head. `tests/baseline/rulings.md` holds the two removals.
- The declared junctions land on the places of the search on all 15 crafts with a junction
  (every lattice, loft, hard point and gate result equal).
- `tests/validation/data/stage2a_reference.json` moved at the 4th digit when it was made again.
  A run on an extract of 74eaf41 (the `src/` of the end of stage 1) gives the 8 values of the
  head exactly, at the 12 significant digits that the file holds (largest difference 0.0): the
  file was stale since 9dac1a0; stage 2 did not move it.
- Not seen by the baseline (carry to stage 3): a flight with section tables; a case through the
  simulator (`Result`, `cg_m`, `wrench`): its guard is the test store, which is made again at
  each change of `src/`; flights of the kitefoil and of the other jointed crafts; the frame
  order of the layout.
- The `sim/warp/*` keys hold on one GPU, driver and Warp version (RTX 5060 Ti, 595.99.02,
  Warp 1.19.0). The tool refuses to record them again.

### Tests

- On the final tree of the nine tasks (2e9ba51; core on bd72011, the same source), one run
  each, under a 6 GB cap: core 2396 passed, 1 skipped, 603 s; CAD tier 185 passed, 743 s;
  validation tier 160 passed, 2 xfailed, 2935 s (it did not run at the end of stage 1).
- After the fix wave, on fe2f85b: the whole default run 2403 passed, 1 skipped, 600 s; the slow
  baseline check 4 passed. The CAD tier and the validation tier did not run again.
- No tolerance and no expected physical number changed. 13 tests of the junctions changed
  their expected value by design 6.3 and rulings T13, T21. Test functions: 1513 to 1682.

### Measures (one run each, GPU idle)

- Saved MiniPOC, Warp, 1000 warm steps: plain march 4166 us before the stage, 4161 us mean
  (4165 median) at the end: no measurable change (two runs of the same old code differ by 5.6
  us). With 4 joint loads read at each step: 4431 us before, 4448 us mean (4453 median) at the
  end: about +5.5 us for a read (the wrench type).
- `hs.build` of the saved MiniPOC: 711 to 620 ms (first), 313 to 217 ms (second).
- Ids of the saved MiniPOC craft: `craft.id` 50.9 ms, `craft.ids` 86.9 ms, one time; then
  about 1 us (the old whole id took 49 ms at each ask).
- A project saved from its `define.py`: MiniPOC 5.3 s, kitefoil 67.7 s. The 36 stored reference
  results of the tests made again: 152 s of the 603 s run.

### Rulings of the run (Denis ruled on none)

T1 to T23 are in the plan. Those that change the design:

- T1: `hs.Placement`, `hs.Reference` on the craft and the deletion of the CAD `AxesMap` move to
  stage 3 (the kitefoil is cut with an origin of 88 mm; a placement cannot give the same bits).
- T2: a fixed frame stays, `hs.Mount`. T3: the rate stays a signal of the state and outputs.
- T4: `hs project types` deleted; `craft.part(name, kind)`.
- T5: a command is `<thing>_cmd`; one actuator on several things gives `<actuator>_cmd`; which
  command drives which thing is in the mechanism id. T6: the clip stays on the command, before
  the lag. T7: `limits_deg` or `limits_rad`. T9: the orders (commands; one order of the frames,
  from the commands). T10: `axes` defaults to body axes.
- T13, T21, T22: declared junctions change 13 test results by design; a cross junction cannot
  be declared (cut the part in two); an end on an end joins both ends with one declaration.
- T18: no part named `body`. T19: a validation wing with no flap has no command (80 keys gone).
- T20: an input of the linear model is keyed by the signal of the thing, not by the command.
- T23: the "beside" note and the round-off weld of the foot snap keep their code and tests.

Rulings made during the run (U): U5 the stale reference file keeps its new values; U6
`solve.with_`; U7, U8 the wrench fast path, the rest of the cost accepted; U9 `part_shape_id`
for the import report (one gate verdict after a mechanism edit); U10 a person's own objects
are accepted in lookups, a zero stays +0.0 at a sign change; U12 a second turn is refused.

### Open for Denis

1. T20: the Jacobian keys a column by the command, the linear model by the signal. The final
   review recommends to key the linear model by the command in stage 4.
2. Design 6.7 keys a kept linear model by the actuation id; the model reads no actuator law.
   The `made_by` of a trim holds an id that moves with a time constant: stage 4 must key a kept
   trim on its layer ids.
3. T21: a `crosses=` declaration for one part that goes on past another.
4. One rule for a junction place and for a break that the short end rule leaves out (a note
   today, a refusal for a break). The final review recommends a refusal for both and to delete
   the round-off weld (no path to it was found; the two notes are reachable).
5. A saved project of a craft written in CAD axes shows body-axes numbers beside the axes of
   the file. `hs.load` of a craft file: should it require that the file names its axes?
6. A saved project no longer pins its strip counts (the rule follows the craft).
7. The Warp keys of the baseline: a way to record them again on another GPU or driver.
8. Names: `craft.mechanism` against `ids.mechanism`; `craft.own` public; `FirstOrder.limits`
   with no unit in its keyword; `Pod(nose_m, stations)` against the sketch's `tail_m`,
   `profile_m`; `PartMesh`; two meanings of "command"; the error classes.
9. A joint with no actuator moves to its command in one step: the point masses on it get a
   one-step acceleration and the joint load a one-step inertia peak.

### Carry-over

- Stage 3:
  - `hs.reflected(part)` (design 7.2) is not built; it needs rules for a flap and a joint.
  - `hs.Flap` has no `span_m` and no optional hinge (design 7.2, 6.1).
  - `hs.Placement`, `hs.Reference` on the craft, the deletion of `AxesMap` (T1); two rotation
    checks exist until then.
  - `sections` is a required field of `Foil` and `Strut`: the turn, the reflection, the layer
    tables and `part_shape_id` read it; a spline part has none. The owner text and the
    `declared_at` of objects that `FoilFile` makes.
  - `loads.element` for an element that covers a part of the span needs strip wrenches from
    both engines. `airfoils` has no law between its entries (a spline needs steps).
  - The sampling settings of `hs.Solve` (design 6.8). The import report and the binding go;
    a CAD-bound part cannot declare `ends_on` through the binding.
  - The baseline: keys for a viscous flight, a case through the simulator, flights of the
    kitefoil; the recorder builds crafts by constructors.
  - The sketch's yaw axis turns to body up; `define.py` points it body down: the yaw angle of
    the craft file is the negative of today's (the trim yaw, the joint load and the helm of the
    Gomboc comparison change sign): for the report of stage 3.
  - A foot whose chord line crosses several station lines takes the first place of the tied
    range. The junction search over `eta` is exact for a typed part.
- Stage 4:
  - Rule K0 against the identity at 9 significant digits (two crafts that differ below the
    ninth digit have one shape id). One low-layer home for the identity (7 layer exceptions).
  - A `Mesh` cannot be pickled (read-only mapping fields); a copied `Result` drops its craft.
  - `hs.code_id()` is `"no-source"` for a package with no readable source: a result made with
    it is never current.
  - `hs project types` in another form; the four commands of ruling Z2 of stage 0.
- Stage 5: `studio/` reads `.vessel`, `project.plan`, `hs.Config`, `revolute`, `.frames`,
  servos and shafts, the YAML loader; two studio scripts read the deleted `minipoc.yaml`; the
  viewer must read a declaration site before the mark ", turned to body axes".
- Stage 3, first task (the recorder is rewritten there for craft files): the 8 keys
  `tilted_propeller/sim/actuator_limits/*` mix actuator names and neutral names, and the
  recorder reads `actuator.name` and `actuator.limits` directly: key them again by neutral
  names through the adapter (`--remove` with a ruling, then `--add`). Also parked from the
  re-review of the fix wave: `scripts/validate_stage2a.py:916` builds a solve with
  `parts=solve.parts` (use `solve.with_`); the `Solve` docstring says that
  `dataclasses.replace(solve, parts=...)` keeps the `with_part` counts of the other names and
  `with_(parts=...)` resets them; `_changes` shows in the public signature of `Solve`; a
  turned object turned back by hand keeps its mark; the hint of the Warp test runs
  `nvidia-smi` also when the test passes; one long README line.
- Later, a note: 83 test files keep locals named `vessel`, `plan` or `config`.

## Results of stage 3 (2026-12-04)

Built on `craft-python`, commits `8f7404a` to `a03d0c2` (103 commits), by the plan
`docs/superpowers/plans/2026-12-03-craft-python-stage3.md` (12 tasks, rulings W1 to W14).
Each task had a review and its fix rounds; the stage had a final review by two reviewers,
one fix wave and one re-review. Denis ruled on none of the rulings below.

### For Denis first: five decisions

1. **A saved project and its files (7.5).** Section 7.5 says that a saved project is
   complete without its `.foil` files. As built (W6, X27) the saved document holds the path
   and the SHA-256 of each file, not the laws. A spline project cannot load without its
   `.foil` file. A solid project meshes with a full store and no STEP file.
2. **`inset_m` on a solid part (X31).** `file.foil(name, solid, inset_m=...)` says where the
   part ends on the solid (the kitefoil mast ends in a board plate). The design reviewer
   reads it as a cut place in the craft file, against the anti-goal "no sampling choice in
   the craft". It came in with no ruling.
3. **The slots of `hs.Axes` mean two things (X11).** On a craft they are body axes. On a
   placement they are the x, y, z of the craft file. A person who gives the axes of the
   craft file to a placement turns the outside file by 180 degrees about x, and nothing
   refuses it. Found by reading, not by a run.
4. **The cut planes of a solid part (X18).** A solid part is cut by planes normal to its
   span axis, not by the two-pass cut of the binding ("with its binding" of 6.1). The probe
   on disk shows that the two-pass cut does not settle at the refined cuts (it moves 0.0002
   of the chord, two times its guard). The cost is a geometry limit for V-foils, canted
   parts and bent tips. The airfoil that a drag table reads is cut normal to the local span.
5. **`hs.reflected` and the centre plane (X38).** It mirrors about y = 0 of the craft file.
   That plane is the centre plane only when the origin of the file is on it. The kitefoil
   file has its plane of symmetry at y = 0.088 m: a part reflected there lands 0.176 m off
   with no message. The README says the opposite. No shipped craft calls `hs.reflected`.
   First item of stage 4: a plane argument and the README line.

### What exists

- A part with a shape source: `Foil(name, sections=(), *, source=None, ...)`, the protocol
  `ShapeSource` (a frozen value with a kind text, the path and the SHA-256 of its file).
- The spline kind: `hs.FoilFile(path, at_m)` with `.foil(name, elements, incidence_deg=,
  flaps=, on=, ends_on=)` and `.strut(...)`. A flap by `span_m`; the hinge of the file.
  A twist law that is not zero and a jump of the section at a break are refused.
- The solid kind: `hs.SolidFile(path, placement)` with `.foil(name, solid, ...)` and
  `.strut(...)`. The cuts are chosen by a tolerance (`hs.Solve(solid_cuts="tolerance",
  solid_tolerance=0.01)`) and kept in a store that the caller gives. The mesh has the gate
  `source_distance`. A retry beside a seam; a round-nose guard.
- The loads of each element on both engines: `result.loads.element(part, name)`.
- The drag tables as a kept step: `hs.Solve(tables="kept")`, `hs.tables_needed(craft,
  solve, *, store)`, `scripts/make_tables.py` in the pixi environment `tables`. A build
  with a missing table refuses, with the jobs and the one command.
- `hs.Placement(at_m, axes, unit)`, `hs.Reference(path, placement, *, measure, match)`,
  `hs.Craft(references=...)`, a layer `references` in the ids. `AxesMap` and
  `ReferenceSpec` are deleted.
- `hs.reflected(part, *, name)`, `hs.load(path, params=None)`, `hs.Params`,
  `hs.OpenWater.read`.
- The craft files `vessels/minipoc/minipoc.py` (74 code lines; the sketch has 58) and
  `vessels/kitefoil/kitefoil.py`. Both `define.py`, the import report, the gate
  `source_position` and the binding are deleted. The typed crafts of before are frozen in
  `tests/data/crafts/`.
- The record `docs/validation/stage3.md` (with `stage3-parts.md` and `stage3.json`), made
  by `scripts/report_stage3.py`.

### The gate: each typed craft, difference exactly 0

Counted by the final reviewer from the two files, with no project code
(`fbc99f6`: 11846 keys; end of the stage: 13095 keys):

| | Keys |
|---|---|
| Changed | 0 |
| Removed | 2138, each in a group of ruling W4 or with a line in `tests/baseline/rulings.md` |
| Added | 3387 (the two craft files, and the keys that the tasks added) |
| Frozen keys of the 14 crafts that stay | 7808 at the start, 7766 equal at the end |
| Frozen keys that went | 42, each with a ruling (40 `source_position`, 2 re-keyed) |
| `ids` and `describe` keys of a craft that stays, changed | 0 |

The frozen fixtures are equal, file for file, to the saved projects of the start. The two
spline tests of section 11 pass at 3.9e-16 m and 1.1e-16 m (tolerance 1e-12 m).

### Tests

| Tier | Tree | Result |
|---|---|---|
| Core (`pixi run test`) | `a03d0c2` | 2626 passed, 1 skipped, 1010 s |
| CAD (`pixi run test-cad`, holds the slow baseline) | `a03d0c2` | 285 passed, 1594 s |
| Validation (`pixi run test-validation`) | `f39bc05` | 160 passed, 2 xfailed, 3249 s |
| Tables environment | `79593cd` | 5 passed |

The validation tier ran before the fix wave. The wave changed no file of `sim/` or `case/`,
and one signature line of `solver/table_jobs.py` (X37); the re-review found no change that
can move what that tier measures. 47 tests of the deleted features have no successor.

### The record in short (`docs/validation/stage3.md`)

Each step against the step before; F is about 1600 N (MiniPOC) and 690 N (kitefoil).
Measured; 7561 of 7561 numbers equal by bits between two runs on two trees.

| Boat | Step | Largest force difference | Largest trim move |
|---|---|---|---|
| MiniPOC | 0, the origin at the CAD origin | 5.43 N (3.4e-3) | none |
| MiniPOC | 1a, spline shapes, whole front file | 18.5 N at the strip rule; 1.96 N at 64 strips | 0.12 deg rake |
| MiniPOC | 2, the pivot | 0.37 N | 0.005 deg rake |
| MiniPOC | 3, the hinge 0.5948 | 4.92 N | 0.014 deg rake |
| MiniPOC | 4, the mass and the centre of gravity | 0 (captive) | 1.11 deg rake, -0.96 deg pitch |
| Kitefoil | 1, solid parts | 0.62 N (8.9e-4) | -0.12 deg elevator |

- **The origin.** A captive case lays its straight wake along the velocity of the body
  origin (`solver/reference/step.py`; the Warp engine by reading, not measured). So a
  captive case with rotation rates depends on where the origin is. With the rates at 0 the
  difference is 2e-13. Ruling W3 ("round-off only") holds only with no rates.
- **The lattice.** Most of step 1a is the strip layout of the front foil, not the shape.
  The default strip rule is not converged: the lift of the typed craft moves 14.5 N
  (1.28 %) from the rule to 64 strips. This is a fact of the lattice of before the stage.
- The craft file at 6 m/s (no tables) trims at pitch -3.66 deg, rake 2.99 deg, shaft
  39.9 rev/s (before: -2.73 deg, 1.75 deg, 40.5 rev/s). 24 of 24 trims converged.
- Each trim of the craft file leaves 0.52 to 0.67 N of side force: the front file is not
  symmetric (W2). The yaw hinge moment changes sign at step 2 (-0.405 to +0.109 N m).

### Measures (one run each)

- MiniPOC step on Warp (1000 warm steps): 4157 us before Task 5, 4164 us after; two runs of
  one code differ by 5.6 us: no change that the measure can show.
- A drag table: 0.1 s (50 NeuralFoil calls). The maker gives the bits of the tables of
  before for the same inputs.
- The kitefoil as a solid craft (tolerance 0.01 of the mean chord): wing 37 cuts, blend
  within 0.0040; stabiliser 25 cuts, 0.0053; mast 11 cuts, 0.0031. Edges at 400 places
  within 0.0071. First build 68.7 s; a kept build 0.2 s with no kernel call.
- MiniPOC craft file against its STEP model, 95th percentile: front foil 2.63 mm (the 2 deg
  incidence), struts 0.47 and 0.44 mm, rudders 0.32 and 0.31 mm, elevators 0.10 mm.

### Rulings of the run (Denis ruled on none)

W1 to W14 are in the plan. X1 to X38 were made in the run; the ledger is in
`~/claude-scratch/2026-12-01/python-craft/stage3-sdd/progress.md`. Those that change the
design or a public name:

- W2: the front foil is the whole `.foil` file, not symmetric. W6: a source holds the path
  and the hash. W8: a missing table refuses (no waiting solve). W9: a craft file must give
  `axes=`. W10: `span_m` is along the leading-edge line from the end nearer y = 0.
  W13: `shape.sampled(sampling)`.
- X4: a break with a jump of the section is refused; no mitre for two `.foil` elements.
  X6, X7: a station just before a jump; a step of the airfoil is a hard point.
- X8: an element of a part with one element is the record of the part (with the junction
  drag); an element of a part with several holds the strip loads only.
- X9, X10: a kept table is checked whole; one store, given by the caller (`store=`).
  X14: the kept route refuses an airfoil with two hinge places.
- X11 to X13: the axes of a placement are against the craft file; `ReferenceMesh`;
  a reference has a default placement.
- X16, X22, X24: the tolerance rule (three places an interval at 0.75 of the limit, the
  two edges at the middle), the gate, and the stated limit: an edge can miss by up to
  1.5 x the limit where the solid is longer than the blend near a cut.
- X17: the retry beside a seam. X18: the cut planes. X19: the names rule of `hs.reflected`.
- X23: the asymmetry is pinned on the geometry; the forces only as "not symmetric".
- X25: the baseline solves of the craft files have their drag tables off.
- X26, X29: the Gomboc surface code is the oracle of the tests, not package code.
- X27: a saved project finds its files from the parent of its folder; the save refuses
  when a file would not be found. X28: the CLI keeps cuts in memory only.
- X31 to X36: `inset_m`; `store=` on the shape calls; `hs.SolidFile`; `hs.reflected`
  needs a name; 16 files in memory; `_changes` stays in the signature of `hs.Solve`.
- Edits of the approved text by the run: one sentence in 7.1 (X11) and one row in 6.6
  (the layer `references`).

### Open for Denis

- The five decisions at the top.
- Three numbers of the MiniPOC craft file follow the typed craft and disagree with Gomboc:
  yaw travel 30 deg (Helm 15), propeller limit 120 rev/s (7000 rpm is 116.7), wake
  fraction 0 (0.09). The time step 0.005 s has no source.
- Which point the captive wake follows (the origin effect), with the load cases of stage 4.
- The strip rule at the front-strut junctions (not converged).
- A rule for two `.foil` elements that meet with a kink (X4: refused today).
- The junction drag of a strut end for its end element (X8).
- Two hinge places on one airfoil with kept tables (X14).
- The round-nose guard refuses a section that is truly thicker aft (a wedge).
- The CLI cuts the kitefoil again on each call, about 70 s (X28).
- `span_m` is measured from body y = 0, not from the centre plane (W10): the kitefoil flap
  numbers start at the port tip.
- The names rule of `hs.reflected` refuses the names `flap_stbd`, `rake_stbd`, `yaw_stbd`.
- A kept read of a reference is served after the file changes on disk.
- The open points of stage 2 that this stage did not close.

### Carry-over

- Stage 4: key each kept result on the layer ids, never on `craft.id` (the whole id holds
  the source paths); key a trim on `sim.solve.viscous_id` after the kept tables are read.
- Stage 4: `hs.reflected` gets a plane; the strip rows that the simulator shares are made
  read-only; a record pickled by older code has no strip data; `hs.store.Store` at top
  level; the test count of `rulings.md` becomes a parse check; `hs.export.points` and a
  store.
- Stage 5: the studio reads deleted things (the list is in the report of Task 9b); a lock
  on the open CAD session and a caller of its close; a store for a studio "save as".
- Notes: two messages of `case/cases.py` name a stage; 79 docstring lines name a stage as
  history; the README gives 68.7 s and the CLI help "about 70 s".

## Results of stage 4 (2026-12-04)

Built on `craft-python`, commits `2b4132d` to `c51749a` (89 commits after `c6dc007`), by the
plan `docs/superpowers/plans/2026-12-04-craft-python-stage4.md` (13 tasks, rulings Y1 to Y20).
It gives kept results down to a trim, `hs.TrimCase`, the params file, `hs.status`,
`hs.sensitivity` and the commands on a craft file; a test diet, asked by Denis, changed the test
tiers. Reviews: one per task, a final review by two reviewers, one fix wave, one re-review
(approved, 8 Minor left). The gate K0 held: each warm result equals its cold result (difference
exactly 0) with the counts of the table. Final runs on `c51749a`: `test-all` 3049 passed in
606 s (before the diet: 112 min), `test-reference` 16 in 619 s, `test-oracle-runs` 25 in 255 s,
`test-tables` 5 in 8.4 s. Denis ruled on: the deletion of the second-process reference trim
test; pytest-xdist and a diet with a 15 minute target; the deletion of the 8-ring wing record;
16 GB (up to 32 GB) for a parallel run; option "c" and the four cuts. The controller ruled on the
rest (Y1 to Y32, D1, D2).

### For Denis first: ten decisions

1. **The test tiers after the diet (D2 is the controller's; the four cuts are yours).**
   `test`: the daily tier. `test-all`: the full pass, all but the marks `reference_slow` and
   `tables` (3052 tests, 606 s). By hand at the end of a stage and before a merge:
   `test-reference` (16 tests, 619 s on 4 workers) and `test-oracle-runs` (it computes the 13
   stored device-run references again and compares them by bits, 255 s). The controller made
   the split (option B) at about 20:00, when your answer to A, B or C did not come; your "c"
   came at about 21:30. Cost if wrong: the full pass no longer runs the terms flight (222 s
   alone), the GPU trim columns (406 s), the reference flight of `reference_boat` (168 s), the
   two harsh runs (134 s) and the live march of record item 14 (41 s), and it reads the 13
   device-run references with no live compare. A fault there shows only in a run by hand. Other
   choices: these tests back in the full pass (longer; not measured), or decision 5.
2. **A kept result of the reference engine holds no OpenBLAS thread count (Y30: stated, not
   built).** Its platform text is `numpy <version>`. On the baseline flight of `reference_boat`,
   153, 155 and 158 values differ at 1, 2 and 4 threads against 24. So a kept reference trim or
   case result read at another count differs from a cold run in the last bits, and `hs.status`
   says "current". The other choice: read the count of libopenblas by ctypes in `src/` (Linux
   and conda specific) into the platform text; each kept reference result is made again once.
3. **The baseline digests hold only at 24 OpenBLAS threads (this machine: 12 cores, 24 threads).**
   At 1, 2 and 4 threads, 8 of 90 tests of the fast baseline fail (431, 426, 422 values). The
   tests that compare bits with the baseline run at 24 threads (mark `record_blas_threads`), all
   other tests at 1. The ledger: the baseline would fail on a machine with another core count
   unless the count is set. The other choice: record the baseline again at 1 thread (a ruling
   that changes frozen keys of 8 crafts). A reference trim takes 170 to 181 s at 1 and at 24.
4. **The Warp keys of `user_boat` and `mass_on_joint` (Y31).** Your cut 3 removed their
   reference flight keys on the controller's statement "their GPU keys stay". That was false:
   `mass_on_joint` had no `sim/warp` key, and neither craft had a Warp march. The controller
   added 93 keys (the Warp trim, Jacobian and linear model of `mass_on_joint`, 3cb8b52), then by
   Y31 605 keys (a Warp march of 5 steps, +0.02 rad on a trim command: `user_boat` 290,
   `mass_on_joint` 315). All by `--add`; 0 old keys changed. Cost: a new GPU test of
   `mass_on_joint` (9.2 s alone before its march, 51 s in the final pool) and the march in the
   test of `user_boat`. The other choice: remove them with a ruling.
5. **Reference results kept between test runs with a narrower key (option A; not built).** The
   key of the test store holds all of `src/` but `solver/device` (109 files): most source
   commits make the next `test-all` cold (the final run computed 49 results). A trace ran 33 of
   the 109 files; a key of these files would stay warm over about 43 % of the source commits
   since 2026-11-20. The risk: a trace sees only the code that ran; a module constant, another
   branch or a data file can change a result with no change of the key, and the store is stale
   with no sign until `test-oracle`. Safer: key on all modules imported and files opened.
6. **A craft with a solid part is not in the gate K0 (Y20; final review I2).** A cut near a
   seam can depend on the cuts made before it in one process, so a warm and a cold run of the
   kitefoil can differ for a reason that is not a key. "Warm equals cold" is not known for such
   a craft; the README limits say so. The other choice: a K0 list for the kitefoil (a first
   build is 64.8 s).
7. **A store that cannot write stops with an error (Y32).** `HsError` names the folder and says
   that the result was made and not kept; the caller loses the made result. The other choice:
   give the result and keep nothing, with a warning (a silent path).
8. **The params set in the JSON of the commands.** `describe` gives it under `params.set`; the
   seven other commands (`check`, `mesh`, `status`, `references`, `distance`, `pose`,
   `export rhino`) at the top level, `set`. The README says so. The other choice: one place.
9. **The MiniPOC kept-linear-model test of the full pass makes the 40 s model two times** (the
   letter of Y3): 80 s alone (`48d9325`), 262 s in the pool (`717e848`), 99 s in the final run.
   One make is possible: the test then checks the trim read back, not the model made from it.
10. **Two time limits of tests now measure CPU time**, with the same bounds
    (`tests/reference/test_read.py` < 5.0 s, `tests/mesh/test_lattice.py` < 0.5 s): a wall
    time fails at random with 12 workers. A fault that waits (a lock, I/O) now passes.

The five decisions of stage 3 still wait. For decision 5 the controller built a form (Y15,
`plane_y_m`); you did not confirm it.

### What exists

**The store** (`hs.Store`, `hydrosandbox.store`):

- Four new kinds, `NEW_KINDS = ("mesh", "trim", "linear_model", "case_result")`, each with an
  `Entry(kind, key, craft, label, made_by, made_at)`; `Store.records(kind)` lists them, newest
  first (Y1). `Store.hold` and `Store.held` keep an object in memory. In memory at most
  `MEMORY_KEYS = 16` keys of each new kind (Y9: a count, not bytes).
- On disk: a `.npz` file (compressed for the new kinds, Y23) and a `.json` record, read with no
  pickle; a damaged file is a miss. The code id `"no-source"` keeps and reads nothing (Y16).

| Kept | Where | Key |
|---|---|---|
| mesh | memory (Y13) | the shape id, the mesh id of the solve, the code id |
| trim | disk | the ids of `TRIM_LAYERS` (shape, mechanism, mass, propulsion); the mesh, flow and viscous ids (the viscous id after the kept tables are read); the engine; the platform; the code id; `TrimCase.document()` at full precision |
| linear model | disk | the key of its trim; no actuation id (Y10) |
| case result | disk, prescribed cases only (Y14) | the ids of `RESULT_LAYERS` (the same four layers); the mesh, flow and viscous ids; the case id; the engine; the platform; the code id; the case document at full precision |

- The platform (Y17): for Warp the Warp version, the GPU name and the driver; for the
  reference engine `numpy <version>` (decision 2).
- A kept trim holds its solution, its loads and the settled flow state as host arrays, on both
  engines (Y3); a trim of another simulator with the same ids is adopted (Y19). A mesh of a hit
  holds the caller's solve and parts and the kept arrays (Y21); `Mesh.made_with` is the solve
  that made it, and `hs.build` refuses a mesh of other mesh settings (Y22).
- The simulator keeps its results in the store of its build (`hs.build(..., store=)`, Y18), also
  a store given only for the drag tables.

**The other names:**

- `hs.TrimCase(pins, *, motion=hs.STRAIGHT, ties=None, guess=None)` (Y6): a frozen record of a
  trim problem (`document()`, `label`, `Trim.case`). The `made_by` of a trim holds `TRIM_IDS`, no
  simulator id (Y2); a state and a command add the actuation id.
- The params file (Y12) `<stem>.params.json` beside the craft file: `{"use": <set or null>,
  "sets": {<name>: {<parameter>: <number>}}}`. `hs.load(path, params=None)`: None takes the set
  in use, a text a set by name, a mapping the values (no file read), `{}` the written values. A
  value outside `low..high` or an unknown name is refused. `hs.Loaded(craft, solve, params, path,
  set_name)`, `hs.Parameter(name, value, low, high, written)` (Y24), `hs.Params`,
  `hs.ParamSets`, `hs.read_params`, `hs.write_params`. A path not ending with `.py` is refused
  (Y29).
- `hs.status(craft, solve, *, store, device=None)` gives `hs.Status(craft, store, lines,
  tables_missing, code, no_device)` with one `hs.StatusLine(kind, label, key, state, changed,
  older, made_at)` for each kind and label: "current", or "out of date" with the ids that differ.
- `hs.sensitivity(path, of, to, *, trim, store=None, device=None, params=None, fractions=(0.01,
  0.02))` gives `hs.Sensitivity`: central differences with two step sizes (fractions of the
  range); `derivative(output, parameter)` gives the two; `difference`, `table()`, `document()`.
  Fields beyond the plan: `units`, `values`, `health` (Y26), `path`, `trim`, `set_name`. A
  parameter that moves no id of the trim key is refused, with its cause, before a mesh (Y4).
- The commands (Y7, Y8) take `<path>`, a craft file (`.py`) or a saved project folder:
  `hs describe`, `check`, `mesh`, `status` (new), `references`, `distance`, `pose`, `export
  rhino` (always `--out`). `--kept FOLDER` gives the store; with none, no command writes into
  the tree. The text starts with one line that names the path and the params set.
- `hs.reflected(part, *, name, plane_y_m=0.0)` (Y15): about y = 0.088 m the kitefoil lattice is
  the mirror to 2.22e-16 m; `plane_y_m=0.0` keeps the bits of before.

**Not built of the design:** 6.7 row 2, the arc-length table and the samples of a shape keyed by
the shape id (the samples stay on the shape object, W13 of stage 3; no ruling of this stage); a
mesh on disk (Y13); a kept captive result (Y14); the actuation id in the key of a linear model
(Y10); `hs status` of the craft only (Y1: also the solve and the store); `hs project types` and a
command that writes a saved project (Y7); `hs studio` on a craft file (stage 5); the point that
the captive wake follows (Y5: a load case is a named set of values only).

**The carry-over of stage 3.** Done: keys of the layer ids, never `craft.id`; a trim keyed on the
viscous id after the kept tables are read; `hs.reflected` with a plane; the shared strip rows
read-only; `hs.Store` at the top level; the count of `rulings.md` a parse check; a new guard
`tests/baseline/test_frozen_keys.py`. Not done: `hs.export.points` with a store; a `Mesh`
pickle (Y13). With no `--kept` the CLI cuts the kitefoil again on each call (Y8, X28).

### The gate K0

The test of 6.7 (`tests/sim/test_k0.py`, harness `tests/k0.py`) on two subjects: the small
typed craft S (the reference boat with a radar, an STL reference and the boat drag tables), 13
edits; the MiniPOC craft file, 6 edits (two by a parameter). Each layer and each id of the
solve has an edit; each edit has an undo. The compare: digests of the mesh, the captive and
prescribed results with the loads of each element, each field of the trim, a 3-step march from
the trim (it reads the kept flow state), each field of the linear model, and `made_by`.

| Edit | Mesh | Trim | Linear model | Case result |
|---|---|---|---|---|
| shape (a twist, a flap place; MiniPOC `incidence_deg`), `dt_s`, `step_ratio_limits` | 1 | 1 | 1 | 1 |
| mechanism (two travels), mass (body; MiniPOC `mass_kg`), propulsion, density, `wake_core`, viscosity | 0 | 1 | 1 | 1 |
| sensors, actuation (a time constant), references; each undo | 0 | 0 | 0 | 0 |

- Every warm result equals its cold result and every count matches, in each run of the stage
  and in the final `test-all`. Four planted faults show that the gate can fail (a mesh key with
  no shape id, a mesh key with no mesh id, a trim key and a case key with no mass id).
- The fix wave added the read asserts: a count of 0 needs a hit of that kind (a read from the
  store), a count of 1 a miss before the keep. A planted fault fails 22 steps.
- The daily tier: S on the reference engine (13 edits, the mesh and the cases; a trim of S takes
  162 s there), S on Warp with 5 edits and the trim, the faults (12 tests, 27 s). The full pass:
  S on Warp, each edit with the trim and the linear model (376 s alone, 602 s in the final pool:
  it bounds the wall), and the MiniPOC list (37 s alone).
- Not covered: a solid part (decision 6); a flap hinge (the flaps of a foil share one hinge and S
  has tables at hinge 0.75 only: the flap place replaces it); a joint pivot or axis, a mount
  place, a part added or removed, a chord or a `.foil` file, the bytes of a table file, the solve
  `tables`, the engine, the trim case, the inertia of a point mass, a params file on disk. A hit
  proves that the store answered, not that the caller used the answer (re-review).

### The baseline

`tests/baseline/typed_crafts.json`, 16 crafts. Counted with `jq` on the two commits, and
recounted by the final reviewer of the gate, the re-reviewer and the controller.

| | Keys |
|---|---|
| End of stage 3 (`c6dc007`) | 13095 |
| Removed by the three rulings of Denis's cut 3 | 1104: `mass_on_joint` `sim/trim` 63 + `sim/advance` 315; `user_boat` 58 + 290; `reference_boat` `sim/viscous` 378 |
| Added: the Warp trim, Jacobian and linear model of `mass_on_joint` (3cb8b52) | 93 |
| Added: the Warp marches of `user_boat` and `mass_on_joint` (Y31, bc937d9) | 605 |
| End of stage 4 (`c51749a`) | 12689 |
| Changed values on the keys present at both ends | 0 |

- The new frozen-key guard did not see a changed value below a ruled prefix when the key was
  still in the file (8 keys `tilted_propeller/sim/actuator_limits/*`). Fixed in 98d136a: a
  ruling excuses only a key that is gone.
- The reference engine keeps one flight in the baseline: `reference_boat` (`sim/trim`,
  `sim/advance`), in `test-reference`. Y28: no Warp trim key of the kitefoil craft file.

### Tests after the diet

| Task | Tree | Tests | Result | Workers |
|---|---|---|---|---|
| core + CAD + validation, before the diet | `48d9325` | 2869 + 335 + 165 (some CAD tests in two tiers) | 1207 + 1634 + 3877 s = 6718 s (112 min); 1 failed (a guard test, fixed in 7f0d481) | 1 |
| `test-all` | `c51749a` | 3052 | 3049 passed, 1 skipped, 2 xfailed, 606 s; store cold ("53 read, 49 computed") | 12 |
| `test-all` | `717e848` | 3043 | 3040 passed, 1 skipped, 2 xfailed, 592 s; store warm; scope peak 7.5 GB | 12 |
| `test-reference` | `c51749a` | 16 | 16 passed, 619 s | 4 |
| `test-oracle-runs` | `c51749a` | 25 | 25 passed, 255 s; "13 computed, 13 checked": equal by bits | 4 |
| `test-tables` | `c51749a` | 5 | 5 passed, 8.4 s (at 1 OpenBLAS thread) | 1 |
| `test` (daily) | `c51749a` | 2881 | not timed alone on the final tree | 12 |

At the end of stage 3 the three tiers took 1010 + 1594 + 3249 s (98 min). Each task runs in one
`systemd-run --user --scope` with 16 GB for all workers.

What the diet did (records in `~/claude-scratch/2026-12-04/test-diet/`), in steps:
(1) pytest-xdist 3.8.0 (and execnet 2.1.2), `HS_TEST_WORKERS` default 12; (2) the thread
policy: each test process runs OpenBLAS at 1 thread, the tests that compare bits with the
baseline and the pinned march hash at 24; the test store has a lock for each key and the thread
count in its key; (3) worker groups by fixtures, so that each costly fixture chain is made one
time (step 1 at 12 workers: 63 setup lines of 2 s or more, 2338 s; one pool: 17 lines, 652 s);
pytest-xdist 3.8.0 writes a group in `item._nodeid` and pytest 9.2 reads `item._id`, so no group
worked: the fix uses pytest internals, with a guard that stops the run; long tests first;
(4) one pool (`test-all`); `test-cad` and `test-validation` deleted; (5) the reference tier (D2)
and your four cuts; (6) `test-oracle-runs`.

Measured limits (no other load): the reference engine is memory-bound: 8 copies of one test took
202 to 214 s each against 70 s alone (x2.6 in throughput). The GPU: 8 copies of one Warp test
50 to 53 s each against 12.2 s alone (x1.85). With other load on the machine, 4 copies gave
x2.2; in the full pool the gain was about x1.9 (an estimate from a replay).

The budget at `48d9325` (serial s): reference engine 3080, and 747 that the test store keeps;
GPU 1224; CAD kernel 817; other 117. Floors, computed (serial / gain): reference 1283 s warm,
1595 s cold; GPU 662 s. So workers alone could not reach 15 minutes; the cuts of reference work
did. Now the K0 test with each edit and the linear model bounds `test-all` (376 s alone, 602 s
in the pool); the next cut, if needed: split it by edit.

### No longer checked by a test

Decided by Denis:

- The second-process kept trim on the reference engine (546 s): no test makes, keeps and reads
  back a whole trim on that engine. The Warp twin, the host form of the reference flow state and
  its drift guard stay.
- The 8-ring free-wake wing record (402 s): it asserted only finite numbers; its numbers stay in
  `docs/validation/stage2a.md`.
- The plain two-engine flight (252 s): the inviscid boat and the outside push on two engines.
  The terms flight (propelled viscous boat, 1e-5 m/s) stays in `test-reference`.
- The reference rake sweep (742 s): C1 of 19.31 am. 2 on the reference wake code. The Warp twin
  stays.
- 1104 baseline keys: the reference flights of `user_boat` and `mass_on_joint` and the reference
  viscous flight of `reference_boat`. Warp keys of the two crafts now exist (decision 4).
- The three junction march-ends (247 s): rules D and E of 19.23 by a live march. The bands of
  record item 13 read the record, made with no free wake: D and E with the default free wake
  are not checked.
- The live wake core (78 s): record item 9 by a live march.

Decided by the review of Task 5: the test of a linear model of another time constant (a
duplicate; its check moved into the adoption test of `tests/sim/test_kept_trim.py`: no loss); the
cold compare of the made-one-time linear-model test (lost by the daily tier; the full pass keeps
it in the K0 linear list and the MiniPOC test). Out of the full pass by D2: decision 1.

### Measures (one run each)

The MiniPOC craft file on Warp, `tables=None`, at `33af497`; the GPU was 51 to 93 % used by
other programs (noisy). Warm is a new process on the store of the cold run.

| | Cold | Warm | On disk (`.npz` + `.json`) |
|---|---|---|---|
| trim (325 steps) | 2.46 s | 6.1 ms | 162 309 + 2 279 B |
| linear model | 42.2 s | 0.6 ms | 1 466 + 1 010 B |
| prescribed case, 21 steps | 0.137 s | 6.2 ms | 108 135 + 1 944 B |
| `hs.mesh` | 0.23 s | 0.23 s (memory only) | none |
| `hs.build` | 1.07 s | 1.11 s | |

- Y23 on a real kept MiniPOC trim (200 reads, the same bits): `np.savez` 764 418 B, 1.71 ms a
  read; `np.savez_compressed` 166 195 B, 3.03 ms. A kept case result: about 15.6 kB a step in
  memory, 7.0 kB on disk.
- The probe of Y3: a trim read back gives the same linear model and 5-step march by bits, on
  Warp (497 digest keys, also in a second process) and on the reference engine (a coarse S, 337
  keys). Y10: the linear model of a craft with the time constant x 2 has the same bits.
- `hs status` on the MiniPOC: 1.23 s as a command; in one process 0.43 s, then 0.24 s.
- `hs.sensitivity` of the MiniPOC (three outputs to `mass_kg` and `incidence_deg`, kept drag
  tables): first call 32.6 s (5 meshes, 9 trims), second 7.8 s (0, 0), equal. The two step
  sizes agree within 3.8e-5 to 2.3e-3 of the derivative.
- The id check in the step loop: 0.153 us to 0.294 us; the MiniPOC step 6766 us to 6816 us, not
  clean (the GPU was shared); the march end values are the same bits.
- The record of stage 3 made again three times (`--fresh --against` the run before), each time
  7561 of 7561 numbers equal by bits: at `f0f88e7` (code id `405a3311ecd938f2`, 367 s), at
  `bd2d346` (`eb4e291f571f9923`, 363 s), at `24a79f7` (`7a763052372dc077`, 325 s). The first
  build of the kitefoil: 68.2 s, 68.6 s, 64.8 s; a kept build 0.26 s, then 0.24 s.

### Rulings of the run (Denis ruled on none)

Y1 to Y20 are in the plan; Y21 to Y32, D1 and D2 were made in the run. The ledger is
`.superpowers/sdd/2026-12-04-craft-python-stage4/progress.md` in the worktree (not in git).
Each: what, then the cost if wrong (the plan gives the reason of Y1 to Y20).

- Y1: `hs.status` reads the entries of the records (no index file); one listing function.
  Y2: no simulator id in the `made_by` of a trim; one id. Y3: a kept trim holds the flow
  state; a march at each read (2.3 s). Y5: the point of the captive wake waits; none now.
- Y4: keys of the 9-digit layer ids; a second hash later. A solve that differs below the 9th
  digit gets the kept mesh, and `hs.build` refuses it (the way out: no store).
- Y6: `hs.TrimCase`; one class. Y7: each command takes a path; no `hs project types`, no
  command that writes a project; one parser. Y8: `--kept` in memory by default; one text.
- Y9: 16 keys of each kind (a count); one constant. Y10: the key of a linear model is the key
  of its trim (an amendment of 6.7); one id. Y11: the linear-model input names stay (T20).
- Y12: the params file form. Y13: a mesh in memory only. Y14: no kept captive result. Y15:
  `plane_y_m`. Y16: `"no-source"` keeps nothing. Each: one form, one kind or one keyword.
- Y17: the platform in each key; one text. **The final review found the cost understated**:
  the reference platform holds no thread count. Done: Y30, a stated limit (decision 2).
- Y18: the simulator keeps in the store of its build; a keyword on three methods. Y19: a trim
  of another simulator with the same ids is adopted; one method.
- Y20: K0 leaves out the kitefoil. **The final review found the cost understated**: K0 is not
  known to hold for a solid part, and the limits were silent. Done: a limit line in each README
  list (decision 6).
- Y21: a mesh of a hit holds the solve and parts of the caller (the anti-goal "an old result
  shown as new"); "the same object" becomes "the same arrays". Y22: `Mesh.made_with`, read by
  `made_by` and `hs.build`; one field.
- Y23: the new kinds compressed on disk (a trim 764 kB to 166 kB, a read 1.7 to 3.0 ms).
  Y24: `hs.Parameter.written` required. Y25: `hs.status` makes the viscous id only when an
  entry needs it; no CUDA device gives platform None. Y26: `units`, `values`, `health` in
  `hs.Sensitivity`. Each: the fields of one record.
- Y27: the fixes of the review of Tasks 10 and 11 to the writer of Task 12; the five
  mirrored-pair checks of `hs pose` came back. Y28: no Warp trim key of the kitefoil craft file
  (a slow build). Y29: `hs.load` refuses a path that does not end with `.py`; one check.
- Y30, Y31, Y32: decisions 2, 4 and 7.
- D1: the full pass is bounded by the work of each resource, not by the worker count; one
  pool; the long K0 test is not split (a split adds GPU work).
- D2: option B, the reference tier by hand (decision 1); it deletes nothing. Cost: one mark and
  one task line to move back.

Edits of approved text by the run: dated lines in the simulator design (19.16, 19.23, 19.31
am. 2, 19.34, 19.35) for the deleted tests; none in this design.

### Denis's decisions of the day (2026-12-04)

- About 09:20 he asked "status ? remaining work ? progress seam slow, test suite ?", then "yes
  remove the 9 min reference": the second-process reference trim test (546 s) was deleted, and
  the slow baseline and the slow K0 part ran only at the end of the stage.
- "i hate that we have such a long test suite already", then "yes of course pytest-xdist, yes
  test diet necessary, objective would be 15 min".
- The diet questions: delete the 8-ring wing record; for a parallel run 16 GB is ok, up to
  32 GB. On the reference rake sweep he asked what it tests, if it is relevant and if it can be
  shorter.
- About 21:30: "c" (option C), then all four cuts in one question: delete
  `tests/validation/test_flight_engines.py`; delete the reference rake sweep; the baseline keeps
  one reference trim (`reference_boat`); delete the three junction march-ends and the live wake
  core.

### Open for Denis

- The ten decisions at the top, and the five of stage 3.
- The rulings of the plan that the preflight named for him: Y1, Y4, Y5, Y7, Y10 (the row of
  6.7), Y13, Y14, Y17.
- T20 (Y11): an input of the linear model is keyed by the signal; a key by the command moves the
  frozen keys `sim/warp/linear/inputs/*`.
- No K0 edit moves a flap hinge (a drag table at hinge 0.70, or a reference-engine list with
  `tables=None`, which changes the gate); the other edits with no case are in "The gate K0".
- Design 6.7 row 2 is not built (the samples stay on the shape object).
- `runtime._driver`, a cache of the GPU driver text that enters a key, is a fifth stated holder
  of module state.
- `hs status` of a craft whose solve takes the kept tables makes and holds a mesh, and can cut a
  solid part and keep the cuts on disk.
- The open points of stage 3 that this stage did not close.

### Carry-over

- The first task of stage 5, the eight Minor of the re-review: N1 the README test counts are of
  `f8e128e` (at `c51749a`: `test` 2881, `test-all` 3052, all 3073); N2 `store.py:319-323` says
  that two writers write equal arrays for a mesh (a mesh is never written); N3 a failed `.json`
  write after a good `.npz` leaves a `.npz` alone (a miss; not stated); N4 `read_faults` of
  `tests/k0.py` checks by kind, not by ask; N5 the check-mode text of `tests/oracle.py:21-24`,
  `:100`; N6 the README way out `hs.Store(folder, on_disk=("drag_table",))` also keeps the
  solid cuts and reference reads in memory only; N7 an error document holds no `set`; N8
  `project/status.py:229` asserts on a public type.
- Left by the final review: `drag_tables.py:373` names the site of the first craft; `_sited`
  matches by site; `_blend_of` cuts the middles again without the advice; `_read_back` turns a
  fault of a reader (KeyError, TypeError, ValueError, IndexError) into a silent miss; R11b of
  stage 3 (the cache key of the record leaves out four test helper files).
- `tests/baseline/crafts.py:138` says that a first build is 68.7 s (the record: 64.8 s); it is
  an input of the record. `hs studio <top>` still names the top file.
- `FROZEN_AT = "c6dc007"` of `tests/baseline/test_frozen_keys.py` moves to the head of stage 4
  at the merge (until then the 698 new keys are not frozen by it). The test skips with no git
  history (also in a shallow clone).
- Make the record of stage 3 again (`--fresh --against`) after each change of `src/`,
  `scripts/`, `vessels/` or `tests/baseline`.
- The test store of reference values goes cold at each change of `src/` outside `solver/device`
  (and of the test crafts and helpers, `tests/oracle.py`, `pixi.lock`): the next `test-all`
  computes 49 results again.
- The group rule of the test tooling uses pytest internals (`item._id`); after an upgrade of
  pytest or pytest-xdist the guard stops the run. `pixi.toml` says that the cost of
  `test-oracle-runs` is not measured: 255 s on `c51749a`.
- From stage 3, still for stage 5: the studio reads deleted things; a lock on the open CAD
  session; a store for a studio "save as".

## Results of stage 5 (2026-12-05)

Built on `craft-python`, commits `0b76fd7` to `4a17607` (162 commits after `b6a5a97`), by the
plan `docs/superpowers/plans/2026-12-05-craft-python-stage5.md` (Tasks 1 to 19; Task 18 was
cut in 18a and 18b) and the link design `2026-12-05-editor-link-design.md`. The code head is
`4a17607`. Nothing is merged to `main`. It gives the viewer of design 8 (`hs studio craft.py`)
and the editor link (`hs lsp` and a Zed extension). The code card of design 8 was built and
then deleted: the link design replaces it.

Reviews: one review per task, with fix rounds; a final review by two reviewers (the design and
the surface: 0 Critical, 2 Important, 7 Minor; the gate and the tests: 0 Critical, 1 Important,
15 Minor) beside the review of the measure (0 Critical, 2 Important, 8 Minor); one fix wave (32
of 32 items fixed); one re-review of the wave (32 addressed; new: 0 Critical, 1 Important, 5
Minor); four closing changes of test and measure files (the Important item and three Minor
items). The time gate passed. The look of Denis in Zed is NOT done.

The run records (the ledger `progress.md`, each brief, report and review, the three final
review files, `close-numbers.md`) are in the workspace
`.superpowers/sdd/2026-12-05-craft-python-stage5/` of the worktree (not in git). They will be
archived to `~/claude-scratch/2026-12-01/python-craft/stage5-sdd/`. The logs of the close are
in `~/claude-scratch/2026-12-05/stage5-close/`.

### For Denis first: the decisions

The controller ruled in your place on each item. Most important first. Each item: what is
built, the other choice, and the cost to change.

1. **A studio server that the editor starts runs inside the systemd unit of the editor.** Built:
   `hs lsp` starts the server as a detached process (a session of its own), so the server and
   its worker are in the memory unit of Zed. The worker has a limit of 8 GB of address space
   (`RLIMIT_AS`). Your rule of 2026-11-28 and 2026-11-29 asks for a hard memory cap on a heavy
   job; systemd-oomd ended the Zed unit on 2026-11-29. The other choice: start the server with
   `systemd-run --user --scope` and a memory cap. Cost: the start in `lsp/link.py`, on one
   platform. Not measured: the memory of the server and the worker inside that unit, for the
   MiniPOC or the kitefoil. Until you rule, a heavy craft that you open from the editor shares
   the memory unit of Zed.
2. **That server has no store folder.** `.zed/settings.json` gives only `["lsp"]`, so a server
   that the editor starts has a store in memory (S7, S54). Then RESULTS is empty, the drag
   tables give the Hint "no store folder" at each open, and the server cuts each solid part again
   at each start. The server ends 10 s after its last page and editor. Measured: the kitefoil
   cuts for 65 to 91 s before its first shape and before any finding in the editor; with a kept
   folder the second open takes 0.73 s. The MiniPOC reads its two references again: `complete`
   at 7.0 s. The other choice: `--kept FOLDER` in the arguments of the project settings, or one
   default folder (S18 left the disk default to you). Cost: one line of the settings, or a
   default for the CLI and the studio.
3. **No way to load again without a change of a byte.** A save with equal bytes starts nothing
   (S3). After a stopped cut, after an end of the worker, and after a script wrote into the
   store, you must change the file. The texts now say "change the craft file" (they said
   "save"), and the README has the limit. The other choice: a tool "Load again" in the page, or
   the rule "a save of the craft file with equal bytes loads again". Cost: small; it changes S3.
4. **A job that runs holds a change back (S19).** The worker has one thread. A change that comes
   while a job runs waits for its end, so the findings of a save come after it: up to 65 s for a
   cut, about 5.7 s for the STEP reference read of the MiniPOC. You can stop the job in the job
   card; then item 3 applies. The 0.5 s band holds only when no job runs. Estimate from the data
   (not measured): a change at the start of a mesh job with `--kept` takes about 0.38 s to the
   frame on a quiet machine, and more than 0.5 s on a loaded one. The other choice: a second
   worker for the jobs (a change of `worker.py`), or a stop of the running job at a change.
5. **The look in Zed is open.** Nothing of the link has run in a real editor. S58 (the jump with
   `takeFocus: false`) and S59 (`document_symbols`) wait for it. The steps are in
   `~/claude-scratch/2026-12-05/stage5-task19/look/STEPS.md`. Zed must be quit and started from
   a terminal, and that ends the Claude session that runs inside Zed. See the block "Results" of
   the link design for what each answer changes.
6. **A new keyword of the core: `hs.status(..., no_device=message)` (S62).** With it the status
   asks for no platform and imports no Warp; a kept result that holds a platform is out of date
   with `platform`. The worker gives it when the device child answers "no device". The other
   choice: no keyword, and the worker imports Warp (against S8). Cost: one keyword and its tests.
7. **RESULTS.** It has no line of the kind `mesh` (S63): the mesh that the studio keeps in
   memory is not a kept result of the store. A row key comes from the kind and the label
   (`results/<12 hex>`). An out-of-date or failed result is not in the state chip. A stopped
   mesh with kept tables leaves a `failed` job `results` with the fault mark until Clear. The
   other choices: a mesh line; the results in the chip. Cost: each is small.
8. **Each pick shows its line in the editor while the switch `Editor` is on (S50).** Each click
   in the tree or the view that selects a thing with a line sends one `reveal`. The switch is at
   the right end of the ribbon, on at each open. The page does not show if an editor is
   attached. The other choice: a tool or a double click for the jump. Cost: `revealOf` and one
   control.
9. **`.zed/` is tracked in the repository.** `document_symbols: "on"` changes the outline of each
   Python file of the project. Zed starts `hs lsp` for the Python files of the project, and
   `hs lsp` imports the core before its exec (about 1 s more at each start). The controller
   checked that your main checkout has no `.zed/` folder now, so a merge does not stop on it
   (final review 1 said the contrary). The look decides if the `document_symbols` line stays.
10. **A file tab is a body view with the grid moved.** Design 8 says "the file alone in its
    axes". Built: the things of the file alone, in body axes; the grid and its axis lines at the
    origin and in the axes of the file. The other choice: the view in the axes of the file.
    Cost: a page change.
11. **The Fit of a selection has no guarded end-to-end check on the MiniPOC.** No view of the
    MiniPOC puts a part alone under the view cube, so a check of that Fit cannot fail on this
    craft. The other choice: a page hook that fits in a given rectangle (a page change).
12. **Seven joined pixel tests of the cube and the grid take more than 10 s** (your rule: no test
    above 10 s). Times of Task 14: cube 38.0, 23.7, 22.5, 16.6, 14.1 s; grid 36.0, 22.2 s. The
    joins took the replay tier from 561 s to 317.5 s (one worker). The other choice: split them;
    each split opens the page again.
13. **The replay tier runs on 2 workers (S67).** The whole run passed: 49 tests in 2.9 min
    against 240 s. The other choice: 1 worker (317.5 s, over the budget). Cost: frame checks on
    a busy processor can be less stable.
14. **The camera control says `Persp` and `Ortho` when the view bar is narrow (S68)**, so no
    control lies on a card at 1100 x 700.
15. **The error file rule (S66).** An error names the params file only when its values are
    refused. Each other error names the craft file and its line, also when a set is in use.
16. **The gate is a script by hand (S14).** No tier fails when a later change misses the band.
    It takes about one minute and needs the GPU and a browser. Its start is the message of the
    slider (or the rename of the file), its end the draw call of the frame (S20). The mesh has
    no band: 0.45 to 0.46 s after a change of the shape. The other choice: a step of each close.
17. **The band at a first open with an error** says "`<file>` has 1 error" in the header. Your
    ruling of 2026-11-30 dropped the header line for a craft that does not build; design 8 has
    the band. With the editor link the error is on its line in the editor.
18. **`hs studio --kept` by hand starts a second server** while the editor stays on the first.
    `hs studio` with no option opens the page of the server that runs.
19. **Small choices of the page:** below 1280 px the state chip could show only its ring for
    "checking" (an 80-character craft name is cut at 1100 px now); the less-colour filter of an old
    picture also covers the selection outline; the first Fit takes in the reference ghosts, so
    the craft is small inside the hull; `runed` (your choice for state) has no import now.
20. **The end-to-end tier has no story with `--kept`.** A kept result from a real store is not
    shown by the real page in any test (about 5 s more for one story).

The five decisions of stage 3 and the ten decisions of stage 4 still wait.

### What exists

**The server** (`studio/server/hydrosandbox_studio/`; environment `studio`; it imports no module
of `hydrosandbox` and no numpy):

- `__main__.py`: `python -m hydrosandbox_studio craft.py` with `--port`, `--no-open`, `--kept
  FOLDER`, `--memory-gb` (floor 4 GB), `--load-limit-s` (default 10 s), `--alone-s`. It writes
  its registry entry after it listens and removes it at its end (also after SIGTERM and SIGHUP).
- `session.py`: the held messages (the last good picture), the pages and the editors, the loop
  from a change to a picture, the alone clock. `watch.py`: the poll of the watched files (50 ms;
  size, `mtime_ns`, inode, then SHA-256). `app.py`: the Starlette app, the built page and `/ws`.
  `protocol.py`: protocol 5. `registry.py`: the run folder and the entries `studio-<pid>.json`,
  with a file lock for a start.
- `worker.py`: the server side of the worker process (`spawn`, `RLIMIT_AS`, the load limit, the
  pipe). In the worker: `maker.py` (the loop, the load, part 1, the jobs `cut`, `mesh`,
  `reference`, `sources`, `results`), `documents.py` (the things, the tree, the params, the
  solve, the results), `scene.py` (the scene, the parts, the lattice, the references as binary
  frames), `sources.py` (33 stations of each `.foil` element). `device.py`: the short child
  that reads the platform text one time, only with `--kept`.
- `testing.py`: helpers of the tests and of the recorder.

**The picture.** Part 1: `picture loading`, the cut jobs of the solid parts, `craft`, `tree`,
`params`, `scene`, each changed `part`, `picture shape`. Part 2, after a settle of 0.15 s: the
jobs `mesh`, `reference`, `sources` and `results` with their messages (`solve`, `lattice`,
`reference`, `source`, `results`), then `picture complete`. An error keeps the last good
picture.

**The page** (`studio/web/`): the tree with SOURCES, CRAFT, SOLVE and RESULTS; the eyes (key V)
and the file tabs (double click or key O) of SOURCES; the source panel with the curves of a
`.foil` file; the parameters card (`panels/ParametersCard.svelte`: a slider and a number for each
parameter, the list of the sets); the panels of a thing, of mass, propulsion and sensors; the
job card with a stop; the state chip; the band; the view with its tools. No code card, no
CodeMirror, no YAML part, no piece tab. The switch `Editor` at the right end of the ribbon.

**The protocol** is 5. A client sends `open` with `role` `page` or `editor`. A page also sends
`stop`, `set_param`, `use_set` and `reveal`; an editor sends `select`. `craft.code` and
`error.code` hold the SHA-256 of the craft text.

**The commands.** `hs studio <craft.py>` (core `cli/studio.py`) starts the server, or opens the
page of the server that runs for that file. `hs lsp` replaces its process with `python -m
hydrosandbox_studio.lsp` (exit code 2 outside the environment `studio`).

**The language server** (`hydrosandbox_studio/lsp/`: `wire.py`, `lines.py`, `findings.py`,
`link.py`, `server.py`): no core, no numpy. Findings with the source `hs`, hover, outline, the
lens `Open the studio`, the cursor by `textDocument/codeAction`, the jump by
`window/showDocument` or `--editor COMMAND`. Options `--kept`, `--editor`, `--alone-s`.

**Zed** (`editors/zed/`: `extension.toml`, `Cargo.toml`, `Cargo.lock`, `src/lib.rs`): the
extension `hydrosandbox` with the language server `hs-lsp` for Python, opt-in. The repository
has `.zed/settings.json` (the path `.pixi/envs/studio/bin/hs` with the argument `lsp`;
`"hs-lsp"` after `"..."`; `document_symbols: "on"`) and `.zed/tasks.json` (the task `hs: open
the studio`).

**The core:** `hs.export.shape_scene` (`ShapeScene`: the drawn surface with no lattice),
`hs.outside_files`, `hs.site_line`, `hs.status(..., platform=, no_device=)`, `params_of` (not
exported), `Scene.solve_is_display`.

**The measure:** `scripts/measure_viewer.py` with `studio/web/scripts/measure_viewer.mjs`
(`--mode gate|results|open`); the recorder `scripts/record_studio_session.py` (records `small` and
`minipoc`). **The README:** the sections "The studio" and "The editor link"; the studio test
tiers in "Install and test".

### Design 8, line by line

From final review 1 (read at `a515e06`), with the state of the final tree.

| Line of design 8 | State |
|---|---|
| `hs studio craft.py`; the page changes only the parameters | Met. The one file that the page writes is the params file. |
| The tree: four groups; SOURCES with marks and eyes; CRAFT; SOLVE | Met. CRAFT also has mass, propulsion, sensors; SOLVE also the drag tables (S6). |
| RESULTS: each kept result with its state | Met in part: only with `--kept` and a `solve(p)`; no mesh line (S63); the list is made again only at a new picture. |
| A source in its own tab, its curves, sections, groups, placement | Met. |
| "the file alone in its axes" | Met in part: body axes, the grid moved (decision 10). |
| No piece tabs; a STEP solid file | Met (S29: its parts and one note). |
| The code card | Replaced by the link design (S48). "The files of its folder that it imports": not built (S4). |
| The parameters card: a slider and a number, the sets | Met. No set is made, renamed or deleted in the page (S10). |
| The watch: the craft file, the params file | Met. |
| The watch: the Python files of its folder | Not met (S4). |
| The watch: each outside file that the craft read | Met in part (S22, S45). |
| A worker with the package loaded; two parts; `waiting` | Met (S1, S2, S20). |
| A part or a reference is sent again only when it changed | Met. |
| A job continues unless its input changed | Changed by S19: a job that runs goes to its end and holds the change back. |
| An error keeps the last good picture, less colour, the band | Met. The band names the file; the kind, the line and the message are in the chip list and in the editor. |
| The selection, the isolation and the tabs stay | Met. |
| Out of date by the ids of 6.6 | Met. A SOLVE row says the changed layer only while the mesh waits. |
| Under 0.5 s for a mass, the incidence, a place | Met: 55.5, 78.9, 116.8 ms (the gate run of record). |
| The time to the mesh is reported | Met: 55.5, 452.8, 463.3 ms. |

### The gate

The run of record: one run of the committed script on `4a17607` (after `34957fa` only test files,
the measure script, the plan and the record of stage 3 changed). A copy of `vessels/minipoc/`,
the real server, a headless Chrome on WebGPU (RTX 5060 Ti), no `--kept`. Load average 2.3 at
the start (the tail of earlier runs; no other heavy job). Hard band: a median under 500 ms.
PASS.

| Kind | The 5 times (ms) | Median | Band | Split of the median change (change to `loading` + `loading` to `shape` + `shape` to the frame) | To the mesh, median (no band) |
|---|---|---|---|---|---|
| `mass_kg` (the message of the slider) | 55.5, 59.8, 62.4, 53.9, 53.4 | 55.5 ms | 500 ms | 2.3 + 48.5 + 4.7 ms | 55.5 ms |
| `incidence_deg` (the message of the slider) | 88.9, 78.9, 131.6, 74.5, 74.0 | 78.9 ms | 500 ms | 1.1 + 73.5 + 4.3 ms | 452.8 ms |
| a place (a save of the craft file) | 89.5, 89.2, 117.6, 126.3, 116.8 | 116.8 ms | 500 ms | 42.4 + 71.5 + 2.9 ms | 463.3 ms |

- The end of the measure is the instant the page hands the frame to the GPU: the first frame
  after `picture shape`, marked after `render()` returns. It cannot be an earlier frame or a
  frame of an older picture. The next animation frame comes 10 to 15 ms later. The start: the
  call of the page hook of the slider (a, b), or the instant before the rename of the file (c);
  a save also waits for the poll of the watch.
- The real controls, one time each (not in the medians): the pointer on the slider 64.3 ms; the
  number field 55.7 ms.
- 15 of 15 changes passed their checks (the cause, the picture, the parts that came and were
  drawn). 0 console errors. 5 s after the last picture: no `nvidia-smi` line of the server or of
  its two children.
- The craft check: the share of the view that is not the background is 0.11166 with the parts
  and 0.11114 with them hidden. The margin is small: the reference shape covers most of the
  craft in the first view.
- Three gate runs in all: at `a515e06` 53.1 / 64.7 / 96.5 ms (load 0.96); in the fix wave
  52.6 / 72.9 / 93.6 ms (load 0.64); the run of record 55.5 / 78.9 / 116.8 ms (load 2.3).
- What the gate does not measure: a change that lands while a job runs (decision 4); mass and
  incidence with `--kept`; a change of the kitefoil; the GPU use of the device child while it
  lives (it has ended at the read); the present on the screen. No tier runs the gate.

### Tests

The whole tiers ran one time each on `34957fa` (the fix wave), on 24 logical CPUs and one RTX
5060 Ti.

| Tier | Result | Wall time | Budget |
|---|---|---|---|
| `pixi run -e studio test-studio` (4 workers; each test file in one worker) | 245 passed | 23.4 s (pytest 22.88 s) | 60 s |
| `pixi run -e studio test-page` | 581 passed, 53 files | 8.6 s | 10 s |
| `pixi run -e studio e2e-page` (build, replay on 2 workers, real server) | replay 49 passed in 2.9 min; real server 5 passed in 17.5 s | 198.9 s | 300 s (replay 240 s) |
| `pixi run test-all` (12 workers) | 3079 passed, 1 skipped, 2 xfailed (reference results: 52 read, 49 computed) | 631.7 s | about 10 min |

- Counts by collection on the final tree: `test` 2911 (698 with the marker `gpu`, 2213 without);
  `test-all` 3082; `test-reference` 16. Before the stage: 2877, 2179 and 3048.
- The workers: the server tier runs with 4 workers by file (S64); the replay tier with 2 (S67).
- The longest server test: 2.53 s. Tests above 10 s: the seven joined pixel tests of the cube
  and the grid (decision 12; their times are of Task 14, not of the run of record). The test
  `view.spec.ts:69` took 16.5 s in the tier run: the empty preview proxy of the wave made the
  `/ws` upgrade hang. A closing change fixed it (8.0 s); only `view.spec.ts` ran again (4 passed
  in 27.1 s). The replay tier did not run whole again.
- The recorder with `--check`: `small` 33 files, 0 changed; `minipoc` 65 files, 0 changed. The
  server tier now compares both records byte for byte.
- The Zed extension: `cargo build --target wasm32-wasip2 --release`: no error, 0 warnings,
  8.7 s.
- No run left a file in `$XDG_RUNTIME_DIR/hydrosandbox`; the tree was clean after each run.
- Did not run: `test-reference` and `test-oracle-runs` (`git diff --stat b6a5a97 --
  src/hydrosandbox/solver src/hydrosandbox/sim src/hydrosandbox/mesh src/hydrosandbox/case` is
  empty); `scripts/pictures.mjs` (it needs three live servers); `--mode results` and `--mode
  open` of the measure after the wave changed them; the replay tier after the closing changes.
- The wave changed no accepted picture file. The 3 picture tests passed the default compare of
  Playwright. That is not equality by bytes: the subject of commit `6f9c60a` ("equal by bytes")
  says too much.

### Measures

- **The first open of a cold server** (the gate run of record): the frame at 695 ms from the
  start of the server process; `complete` at 7.0 s (the reads of the two references, no store
  folder). The STEP reference read alone: 5.66 s (Task 8).
- **The kitefoil** with `--kept` (Task 15, on a loaded machine: load 9 to 10.6, jobs of another
  session): open 1 on an empty folder, the frame at 91.2 s (three cuts before the shape: an upper
  value); open 2 on the same folder, the frame at 0.73 s (the cuts read back in 0.27 s). The kept
  folder: 443 entries, 1.8 MB.
- **The mesh**, to the frame after the `solve` (no band): 55.5 ms for a mass (the mesh stays
  current), 452.8 ms for the incidence, 463.3 ms for a place. For a change of the shape it is
  `shape`, the settle of 0.15 s and the mesh job (about 190 ms).
- **The cost of `--kept`** (Task 15, MiniPOC): the job `results` takes 2 to 11 ms; the check of
  the kept drag tables (about 0.15 s) runs after `shape` or at the end of the mesh job; the mesh
  job takes about 305 ms against about 190 ms without `--kept`. A place change just after
  `results`, quiet machine: median 86.4 ms.
- **Earlier numbers of the run:** the core on a warm process (MiniPOC, Task 2): `hs.load` 7.0
  ms, `shape_scene` 80.1 ms with nothing kept, 27.6 ms after an incidence change with the kept
  parts. The parameters card (Task 10): a drag of 40 values in 2 s gave 40 pictures, at most
  65.2 ms from a value to its frame. `hs lsp` (Task 18b, MiniPOC copy): the first findings
  0.83 s after the open of the file.
- **The record of stage 3** made again on `34957fa` (346 s; commit `e30cc7a`; code id
  `36ac85e3374f8fa3`): 7561 of 7561 numbers equal bit by bit to the run at `24a79f7`, 122
  records, 0 paths on one side only; 88 of 88 digests and trim values equal the baseline. The
  first build of the solid parts 67.3 s (217 cuts); a kept build 0.24 s.

### Rulings of the run (Denis ruled on none)

90 rulings: S1 to S68 (68; S1 to S18 by the controller, S19 to S34 by the planner, S35 to S68
in the run, with S48 to S60 written by the planner of the editor link) and 22 rulings of the
ledger with no S number. Each: what, then the cost if it is
wrong. "No cost given": the source gives none.

- S1: one warm worker process (`spawn`) owns the craft, one thread, `RLIMIT_AS` 8 GB, a load
  limit; cost: `worker.py` and `maker.py`.
- S2: the picture in two parts (the shape at once, then the jobs); cost: one core call.
- S3: a poll of 50 ms; a change with equal digests starts nothing; cost: up to 50 ms of the
  band; inotify is one module. (With S28 and S42 it gives decision 3.)
- S4: one Python file; no file of its folder is loaded or watched; cost: a later stage.
- S5: a click on a thing shows its line in the code card (replaced by S48; `error.line` stays);
  cost: the rule of one page module.
- S6: SOLVE shows the settings, the mesh, the checks and the drag tables; a missing table is a
  mark; cost: none.
- S7: no disk default; `--kept FOLDER`, else a store in memory and a cut at each worker life;
  cost: one default.
- S8: no GPU memory held; one short child reads the platform text, only with `--kept`; cost:
  one keyword.
- S9: protocol 5; a part, a lattice, a reference, a source is sent again only when its digest
  changed; cost: field names.
- S10: the parameters card writes the params file only; a slider for each parameter; no set is
  made, renamed or deleted; cost: one card.
- S11: a source tab (`.foil`, reference, STEP); cost: one tab.
- S12: what stays of the page and what goes, task by task; no cost given.
- S13: tests are a cost (the budgets, the records); no cost given.
- S14: the time gate by `scripts/measure_viewer.py` (5 changes of 3 kinds, the median, under
  0.5 s); no cost given.
- S15: `hs studio <craft.py>` and its options; a path that does not end with `.py` is refused
  with exit code 2; cost: one parser.
- S16: a warning shows on its thing; the text is cut at "; declared at"; cost: one rule.
- S17: the first task is core hygiene; the README counts and the record of stage 3 are in the
  close; no cost given.
- S18: not in this stage: a trim or a flight in the studio, an edit of the definition, a "save
  as", the guide, the merge, one disk default; no cost given.
- S19: a job that runs is not stopped by a change; a settle of 0.15 s; cost: the mesh 0.15 s
  later; a second worker later (decision 4).
- S20: the steps `loading`, `shape`, `complete`, `failed`; the gate ends at the first frame
  after `shape`; cost: one message.
- S21: `hs.export.shape_scene`; `plan_is_display` becomes `solve_is_display`; cost: one
  function.
- S22: the watch follows the source of each lifting part and the file of each reference; files
  read by other calls are not watched; cost: an audit hook later.
- S23: `hs.site_line`; cost: one function.
- S24: a missing or empty file is reported after 0.3 s; cost: 0.3 s before the error of a
  deleted file.
- S25: the server imports no core and no numpy; cost: one test.
- S26: the worker makes the tree and the rows; the page computes no number; cost: the form of
  two documents.
- S27: a load limit of 10 s, for `hs.load` only; cost: one default.
- S28: after an end by a limit or by the system no load starts by itself; cost: one more save
  for the person.
- S29: a STEP tab shows its parts and one note; cost: one more job later.
- S30: the `.foil` curves at 33 stations of each element; cost: one count and one definition.
- S31: no distance from a part to a reference in the viewer; cost: none.
- S32: two records, `small` and `minipoc`; cost: the size of the repository.
- S33: the end-to-end diet (60 tests or fewer, under 240 s, joins); cost: a fault in a joined
  step is harder to find.
- S34: "about 70 s" for the first kitefoil build in the texts of the code; no cost given.
- S35: the hinge line of the drawn surface goes to the end of the flap (12.1 mm from the lattice
  at a free tip); cost: for the eye only.
- S36: `export/scene.py` imports `part_shape_id` inside the function, a stated exception of the
  layer rule; cost: one more exception.
- S37: `ShapeScene.part_ids` is the id of the drawn part; cost: none.
- S38: a picture is old only when `error.picture > craft.picture`; cost: none.
- S39: `Thing.moves` and the name of a scene flap; cost: two fields.
- S40: a row that only waits is not "not good"; the chip says "checking"; cost: one word of the
  chip.
- S41: a missing drag table, no store folder, a stopped mesh are warnings; cost: none.
- S42: a stop lasts until its file changes; a stopped cut is `CutStopped`; cost: no "read
  again" act.
- S43: the code card wide under the view (replaced by S48); cost: a strip of the view.
- S44: the marks of the code card true or absent (replaced by S48; `craft.code` stays); cost:
  one field.
- S45: the watch follows the outside files of each load that passed (pipe item `files`); cost:
  one pipe item.
- S46: `set_param` carries the set; the worker refuses a value of a set that is not in use; a
  choice of a set drops the waiting values. Amended in the run: null and `default` are one set.
  Cost: one field; for the amendment, a value of a file with sets and none in use goes into a
  new set `default`.
- S47: the order: Tasks 17 to 19 after Task 13, then 14, 15, 16; cost: the task numbers are not
  in the order of the work.
- S48: the code card goes whole; `error.code`; the protocol stays 5; cost: the two records made
  again.
- S49: two kinds of client on `/ws`, page and editor; cost: field names.
- S50: each pick sends `reveal`; the switch `Editor` stops it; cost: the jump annoys; a tool is
  `revealOf` and one control (decision 8).
- S51: the line rule is in the language server and speaks only in step; cost: after a change
  the link is silent until the save.
- S52: the package `hydrosandbox_studio.lsp`; `hs lsp` replaces its process; no core; cost: none.
- S53: the registry of servers in the run folder, with a lock; `hs studio` opens the page of the
  server that runs; cost: one small file for each server.
- S54: a server that `hs lsp` starts is detached and ends 10 s after its last client; cost: a
  server with an open page lives until the page closes; each new server cuts again.
- S55: a craft file is a Python file with a line that starts with `def craft(`; cost: another
  file with such a line gets a server and one error.
- S56: the findings: the error, each failed check, each warning, the solve Hint; cost: the
  findings are old by the time of one load.
- S57: the cursor by `textDocument/codeAction`; cost: none.
- S58: the jump by `window/showDocument` with `takeFocus: false`, or `--editor COMMAND`; cost:
  the craft file must be open in the editor. Waits for the look.
- S59: the Zed extension and `.zed/`; cost: `document_symbols` changes the outline of each
  Python file. Waits for the look.
- S60: the build of the extension is a step, not a test; Task 19 is not closed before the look;
  cost: a fault of the Rust file shows only on a machine with Rust.
- S61: a source is shown only for the craft shown (`craft.files[].source`); cost: one field, one
  message form, the records made again.
- S62: `hs.status(..., no_device=)`; cost: one keyword and its test (decision 6).
- S63: no mesh line in RESULTS; the row key from the kind and the label; cost: the key is no
  longer `results/<k>`.
- S64: `test-studio` on 4 workers by file; cost: a test with a fixed port or a shared file
  would fail (none does).
- S65: the findings are published again when the buffer comes back in step; cost: one more
  publish.
- S66: an error names the params file only when its values are refused; cost: an error that a
  legal value of a set causes names the craft file.
- S67: the replay tier on 2 workers if one whole run passes inside the budget; cost: frame
  checks can be less stable.
- S68: `Persp` and `Ortho` at a narrow view bar; cost: two short words.

The rulings of the ledger with no S number:

- A `missing` check counts as bad in the state chip (it does not wait); no cost given.
- The code card (deleted later by S48): "Show code" with no marks scrolls to the error line; F8
  after the first view does not fit the view again. Two rulings; no cost given.
- After your message on the IDE (about 08:40): Tasks 10 to 13 and 15 go on; Task 14 goes last;
  no redesign of the shell without a design that you approve; no cost given.
- Your four answers of about 10:00 are taken as your approval of the link design; no cost
  given.
- Task 18 is cut in 18a and 18b for a review gate; no cost given.
- A `--kept` folder that does not exist: the server checks it at its start, writes one stderr
  line, and RESULTS says that the studio made it; no cost given.
- The keymap example of the README is left out until the look confirms it; no cost given.
- I6: a joined pixel test of the cube or the grid may take more than 10 s; cost: a failure in
  an early step hides the later steps.
- I5: the guarded check of the Fit is about one action (a fit of all as the guard, the button
  Fit as the check); cost: the Fit of a selection has no guarded check on the MiniPOC.
- N1 to N4 of Task 14: a test that is not about the job card opens a record with no `job`
  message; cost: the frame at the leave of the jobs is covered only by the tests that keep them.
- The final review starts beside the review of Task 15, and both go into one fix wave; cost: an
  Important finding that changes the measure means one more gate run.
- The whole tiers and the record of stage 3 run one time after the wave; cost: the reviewers
  had earlier numbers and estimates.
- The wave takes the findings of the three reviews and the 10 deferred items classed "fix in the
  wave"; the CAN WAIT items go to the carry-over; cost: small known faults reach the merge.
- True remedy words ("change the craft file") and one README limit; no "load again" act; cost:
  after a stopped cut the person must change a byte (decision 3).
- The protocol types say that a scene digest is never null; `fraction` stays, always null;
  cost: one field with no writer.
- The start of the editor's server under a capped scope is not built in the wave; cost: a heavy
  craft opened from the editor shares the memory unit of Zed (decision 1).
- Two real-time margins of server tests stay as they are (the cheap part of that finding only);
  no cost given.
- `test_device.py` accepts a failed read whose words name the device memory (now a skip with
  the reason); no cost given.
- The results mode of the measure no longer fails a save that did not land inside the job; it
  ends 0 and says so; no cost given.
- No second wave: the Important item of the re-review and three Minor items by one closing
  change set of test and measure files, read by the controller; cost: four small changes with no
  other reviewer.
- N1 and N3 of the re-review are parked (stated limits, carry-over); cost: N1 stays (a narrow
  case: two files change inside one poll after a stopped read).

### Denis's words of the day (2026-12-05)

As the ledger quotes them:

- About 08:40: "now i see the true inspiration should have been an ide, not a cad program, as
  the code is still the main definition, and everything else is visual and run helpers".
- About 08:50: "could we integrate with vscode or zed instead of having our own editor ? or
  integrate a fully featured editor ? maybe forking one ? fine with separate windows". Then: "yes
  A language server".
- 09:12: "stoped ?" (all background agents had stopped). About 09:15: "resume both".
- About 10:00, the four answers on the editor link: "1 code card can go, 2 can we have a button
  like "preview markeown" that open the studio ? 3 i'll install rust 4 no vs code for now".
- About 10:10: "rust is installed".
- 10:18: the install of the dev extension failed in Zed: "Failed to install dev extension:
  compiling Rust extension". The cause: Zed was started from the desktop before Rust was
  installed, so its PATH has no `~/.cargo/bin`. The remedy: quit Zed and start it from a
  terminal.
- After that, in the chat: "i opened a new windows, don't know if it was enough". It was not
  enough: a new window is the same Zed process, with the same PATH. Zed must be quit and
  started from a terminal. (The spike's `zed file:line:col` also opened a new window, because
  your setting `cli_default_open_behavior` is `new_window`.)

### Open for Denis

- The plan left these to you: a craft file that imports a file of its folder (S4); a file that
  the craft reads by another call is not watched (S22); no distance from a part to a reference
  (S31); the page makes, renames or deletes no set (S10); the items of S18; the link is silent
  while the text is not saved (S51); a click shows the line only when the craft file is open in
  the editor (S58); no error line and no parameter line of the page shows its line in the
  editor; VS Code (your answer 4).
- An outside file that a failed load names is not watched (a missing `.foil` that you copy in
  shows only after a change of the craft file).
- The rows of a thing give places in body axes. A craft file in CAD axes (the MiniPOC) has other
  signs in its code.
- A selected flap or actuator marks the hinge line of the flap, not its area (that needs a new
  field of the core scene and of the protocol).
- The lattice puts each flap of a part on the hinge of the first flap; two flaps with other
  hinge fractions on one foil are refused (`definition/parts.py:621-633`). Only that docstring
  says it.
- Several things on one line of code: the tree and the panel show the first only. The view cube
  moves between two free places as the panel card changes height (older than this stage).
- The parameters card has a 14 px line under 13 px text; the height of that card is a
  precondition of two layout tests.
- `hs studio` by hand takes no lock: a second server is possible, and the newer entry wins.
- A headless screenshot of a WebGPU canvas is blank on this machine; the page draws the craft
  on WebGPU (read in the page). Your headed Chrome on Wayland was not looked at.
- With no test at any level: a kept result from a real store on the real page; the grid at the
  origin of a file in a file tab; a page that links again to a server that started again, on a
  real websocket; the time gate (by hand).
- The plan wording "the band with the number of its line" was wrong: the band has no line; the
  line is in the row of the chip list.
- Commit subjects that say too much (no amend by the rule of the run): `e6ba01e` says "108 to
  45" (true: 49); `9d78184` says "test_readme 4 passed" (the run gave 5); `6f9c60a` says "equal
  by bytes" (see Tests).

### Carry-over

The reviewers classed 86 deferred items CAN WAIT (51 and 35, with overlaps). Here they are in
lines by area; one line can hold several items, and the parked items of the re-review are
added. First:

- **A time limit on a send to a page.** A tab that does not read (a break point, a hung WebGPU
  page) holds the session lock for each other page and each editor. The fix: the `forget` path
  of the editors (`forget`, `close_late`) with a limit of 20 to 30 s. This is the first thing to
  do after the stage (not in the wave: a wrong limit would break the page tiers just before
  their one run).
- **Parked N1** (`session.py:482-484`, `_watch_files`): (a) a load older than the last poll moves
  the known digest back: one more picture; (b) a load of another cause that read a change before
  the poll hides it from `_changed`: a stopped reference or cut of that file is not released,
  and the words "change its solid file" are not true for that case. The fix: drop the stopped
  names of `_released[path]` when the known digest moves.
- **Parked N3** (`maker.py:697`): `wait =(`, one line out of column.

The server and the worker:

- T3 M10: a `use` that names no set offers no set (`documents.py:459-465`).
- T3 M11: changes that a craft file makes to objects of `hydrosandbox` in memory stay for the
  life of the worker: no README limit.
- T4 m7: the watch misses a rewrite of the same size in one tick; T4 m8: `known()` reads a new
  file two times on the loop.
- `Maker(loaded=)` has a default that does nothing.
- N-M1: no bound on the loads of one picture, one time limit for all of them (`maker._load`);
  the reload loop of the params file has no limit of its own.
- N-M2: the skip name `mesh` goes to a later waiting picture (`maker.py:278-282`).
- N-M4: the replace of the folder in the error words is not anchored on the left.
- T8 m10: "changed: solve mesh" (leave); T8 m12: a 15 MB read is held one time in each process.
- T11: in a file tab the grid jumps to the body origin for one mesh time at each change (give
  the placement on the `craft.files` entry: a new field and new records).
- T11 N1: a new error form of the same digest is dropped when the kind differs
  (`session.py:525-528`).
- T12: a repeated tree fault in the second try of `_list_waiting` leaves the rows waiting;
  `device.py:43-48` imports the core before it redirects fd 1; the rows of a wait that was given
  up wait until the next picture; a `--kept` folder deleted while the server runs is not told
  (the band says `InternalError` at the next write).
- T17 M6: an editor header keeps `arrays`.
- T2 M5: a user `ShapeSource` kind gives `KeyError` in `documents.FILE_KINDS` (the band
  `InternalError`; no vessel has one).
- Two comment lines over 100 characters.

The language server:

- N-M8: the end of a call marks an outer call that starts on the same line
  (`lsp/lines.py:54-57`).
- T18a M14: the remedy words for an editor; T18a M16: `hs lsp` imports the whole core before its
  exec (about 1 s at each start).
- T18b M6: the protocol stream is a raw file with one write for each frame; T18b M16: the start
  lock is held for a whole start (accepted).
- B-M1: the log open lost `O_APPEND` (`lsp/link.py:202`).
- B-M2: `Outbox` holds its lock during the send, inside the server lock: two locks.
- B-M4: a change item with no text keeps the old text as known (`lsp/server.py:251-261`).
- B-M6: a click whose new link is lost before the attach returns gets no `showMessage`.
- `lsp/server.py:472`, `:603` say "save the file": true only if Zed sends `didSave` for a save
  with no change (the look shows it).

The page:

- T6: at a reconnect to the same server, one frame of "old" can show (a `craftPending` flag);
  between `craft` and `tree` at a first open the chip can say "all good" for one task.
- T11 N2: after a newer picture ends `sources` and then fails at its load, the panel says "are
  made again" until the next good picture (`sourceStateOf`).
- T11 N4: a held V toggles the eye again and again (`Tree.svelte` `key()`: return on
  `event.repeat`).
- T11 N5: the words "a change of the file or of its parts makes the curves again" are broader
  than the digest rule; T11 N6: a 147-character docstring line (`tree_keys.ts:70`); T11 N3: the
  eye lost `aria-pressed` (valid; no change).
- T12 N5: a screen reader says the note of a RESULTS row two times.
- T10 M10: a typed value outside the range goes to the end with no words (for the guide).
- At 1100 px a rule stays at the end of the camera row after Layers wraps.

The tests:

- The strict read rule of K0 on the slow lists (the whole run shows it; `test-all` passed).
- T2 M7, M8: the tolerance test measures the eta of the test, not the drawn outlines; two tests
  build the mesh of the reference boat again (`tests/export/test_shape_scene.py`).
- Real-time margins: the slow-shape test with `load_limit_s=0.5`; the empty-file test with a
  margin of 0.2 s to `GONE_WAIT_S`; time limits in two session tests (N8, N-M7); the 1 s window
  of the fast-drag test (T10 M17); M11's timer starts again at each send.
- T10 N8: the link test does not see where the temporary file is; no live-worker test of the set
  refusal; T10 M16: `04280d1` alone fails 6 unit tests (a bisect note).
- T13 M10: no test of the resolved name of a link to a craft file.
- T12 N2, N6: no test of the Workbench wiring of a kept result; the real child is not read
  through `device.read`; the real-child test uses the 30 s limit (use 60 s).
- T18a M11, N6, N7: tests that 18a did not write; `zombie()` polls.
- B-M3: `test_app.py:627` cannot fail for `GRACEFUL_S` (keep it as a guard of its name);
  B-M5: three gaps of the language server (`lost(file, None)`, the reset of `lost_early` on the
  failure path, `select` through the `Outbox`); B-M7: a sleep of 0.05 s that waits for nothing
  (`test_lsp_units.py:603`).
- Task 14: M1 (the deleted cube label test is held only in part), M4 (a single read became a
  poll in `panel.spec`), M5 (the blocks mark floor from more than 20 to 10 or more), M6
  (`serve_copy` passes SIGINT on), M11 (the Escape step does not run while a 13 px fault is
  there), M12 (`pick.spec` joins with no `test.step`), M15 (the gallery sets `--params-width`),
  M17 (no test opens a real WebSocket again to a server that started again), R1 (the comment of
  the Fit of Foils), M8 and M16 not tried with a planted fault.
- `grid.spec.ts:113` takes 9.8 s with 2 workers (near the 10 s rule).
- `test_maker.py` `files_of` still leaves out `__pycache__`; no test saves two times while a job
  runs; the recorder says "record again" also for a slow machine.
- No guard at the end of a tier that no process is left; no test reads `git status` of
  `vessels/` or `tests/baseline`; the byte compare of the records can fail on another processor
  (state it in the test).

The measure:

- `scripts/pictures.mjs` did not run in the stage.
- `--mode results` and `--mode open` changed in the wave and did not run; the results table
  prints "0.0 to 0.0 ms" when no save has an end mark of the job.

The core:

- T2 M1: the id of the drawn part copies the sampling fields by hand (`export/scene.py:466-468`;
  use `SAMPLING_FIELDS`); M2: `_AROUND = 40` is a second copy of `mesh/mesh.py:68`; M3: a helper
  `_drawn_id`; M4: `pose(ShapeScene)` gives `AttributeError`; M9: `status(platform=)` with
  `device` ignores `device`, `no_device=` with `device` is refused; two docstring sentences.
- T10: the `os.open` handle is not closed when `os.fdopen` fails (`write_params`);
  `params.py:110` formats a bad value with `repr`.
- The comment `mesh/mesh.py:139-141` says that 9 part ids take about 47 ms (measured 0.6 ms).

The documents:

- The plan text of `set_param` (line 1398) shows the old form.
- The link design keeps its spike line "Rust is not installed" as history.

What stage 6 (the guide) must take: the first write of the parameters card formats the params
file again (T10 M4); a typed value outside the range goes to the end with no words (T10 M10); a
move within half a step of a value that is off the slider steps is not sent (T10 N5); the
sections "The studio" and "The editor link" of the README; the answers of the look in Zed.

## Results of stage 6 (2026-12-06)

Built on `craft-python`, commits `8be9e0b` to `f934684` (20 commits after `c51c237`), by the
plan `docs/superpowers/plans/2026-12-05-craft-python-stage6.md` (Tasks 1 to 5, rulings T1 to
T13). The code head is `f934684`. After it: `8aaf923` (the record of stage 3, made again) and
the two commits of these documents (this block and the README counts). Nothing is merged to
`main`. This is the last stage of this design (section 11, row 6: "The guide; the last
deletions"; gate: the whole tiers on the final tree). It gives the guide `docs/write-a-craft.md`
with its test `tests/test_guide.py`, the crafts of the guide under `examples/guide/`, five small
fixes of the studio, and the last deletions.

The close in short: each whole tier passed, but the first end-to-end run failed one step. A fix
of four idle checks followed, and the second run passed. `test-all` took 627.8 s: 28 s over its
budget of about 10 minutes. `test-reference` and `test-oracle-runs` passed on a machine that
another session loaded. The time gate passed. The record of stage 3 is equal bit by bit. The
look of Denis in Zed is NOT done.

Reviews: one review per task, with fix rounds (Task 3: two rounds; Task 4: one; Tasks 1 and 2:
none). A final review by two reviewers on `94054d1`: the guide against the code and the design
(0 Critical, 6 Important, 17 Minor) and the fixes and the tests (0 Critical, 3 Important, 6
Minor); both said "ready after fixes". One fix wave: 39 items, 37 fixed, 1 not fixed in part
(A-M12), 1 not a fault. One re-review of the wave: approved; new: 0 Critical, 0 Important, 9
Minor, all parked. Then the fix of the idle checks of the end-to-end tier (`76fb2bd`,
`f934684`). Only the controller read these two commits.

The run records (the ledger `progress.md`, each brief, report and review, the two final review
files, the report and the re-review of the wave, `close-numbers.md`) are in the workspace
`.superpowers/sdd/2026-12-05-craft-python-stage6/` of the worktree (not in git). They will be
archived to `~/claude-scratch/2026-12-01/python-craft/stage6-sdd/`. The logs of the close are in
`~/claude-scratch/2026-12-05/stage6-close/`.

### For Denis first: the merge

**Merged on 2026-12-06.** Denis chose the merge ("ok 1"). `main` moved by fast-forward from
`6f546ba` to `930d191` (511 commits). The commit after it, `dad8a1f`, moves `FROZEN_AT` to
`c51749a`: no commit after `c51749a` changed `tests/baseline/typed_crafts.json`. Measured on
`main` after the merge: `tests/baseline/test_frozen_keys.py`, `tests/test_readme.py` and
`tests/test_guide.py` 32 passed, 1 deselected; lint clean; the page built again;
`test-page` 585 passed; `test-studio` 247 passed in 22.9 s. The core tier, the end-to-end tier
and the reference tiers were not run again: the tree of `main` at the merge is equal to the
tree of the branch (same tree id), and only the main checkout and its environment were new.
The worktree and the branch `craft-python` are deleted. The files of stage 4 that were only in
the worktree are now in `~/claude-scratch/2026-12-01/python-craft/stage4-sdd/`. The steps of
the look in Zed now name the main checkout. The items below are the record before the merge.

1. **The merge is your decision.** Nothing merges without your word. The plan does not merge.
2. **A fast-forward is possible.** `main` is at `6f546ba`. It is an ancestor of the branch
   (508 commits after it, read with git).
3. **`FROZEN_AT` moves at the merge.** `tests/baseline/test_frozen_keys.py` reads the baseline
   at the commit `FROZEN_AT`, now `c6dc007` (the end of stage 3). The block "Results of stage
   4" says: at the merge it moves to the head of stage 4, `c51749a`; until then the 698 new
   keys of stage 4 are not frozen by it. A squash merge puts none of the branch commits on
   `main`. When git cannot find the commit, the test
   skips with the reason "the commit ... is not in this repository". It does not fail, so the
   guard of the frozen keys is then silent. A fast-forward or a merge commit keeps both commits.
4. **The worktree goes after the merge.** `~/claude-scratch/2026-12-01/craft-python-worktree` is
   deleted after the merge.
5. **The look in Zed is NOT done.** It does not block the merge. The steps are in
   `~/claude-scratch/2026-12-05/stage5-task19/look/STEPS.md`. Zed must be quit and started from
   a terminal, and that ends the Claude session that runs inside Zed. The guide states the link
   as built and says "not yet checked in the real editor" where only the look can show a fact.
   The standing order of the plan (Task 4, step 5) says what each answer changes. For each
   answer: one commit with its test, then that look again.
   - E or M "no jump": `takeFocus: true` in `lsp/server.py`, else `"--editor", "zed -e"` in the
     `arguments` of `.zed/settings.json`. The guide follows (its `File` quote fails until it
     does).
   - H or L "a wrong outline": delete `"document_symbols": "on"` from `.zed/settings.json`, and
     its lines in the guide.
   - A key for the task: the keymap example in section 14 of the guide.
   - Each other "no" (A, B, C, D, F, G): a fault, with its fix, its test and the guide line.
   - The words "save the file" of `lsp/server.py:472` and `:603`: true only if Zed sends
     `didSave` for a save with no change. The look says which.
   - Then the link design gets the answers in its block "Results".
6. **The fixes of this stage are in the gate numbers.** The gate ran on `f934684`, after the
   30 s limit and the four other fixes: 55.7, 66.0 and 88.4 ms (see "The gate"). The second
   end-to-end run passed on the same tree.
7. **The decisions that wait:** 20 of stage 5, 10 of stage 4, 5 of stage 3 (35 in all), and the
   11 of this stage below. The guide now states two older ones as built: decision 3 of stage 3
   (a placement that gets the `hs.Axes` of the craft file turns the file; for the axes of the
   MiniPOC that is 180 degrees about x, and no check refuses it; the guide warns) and decision
   15 of stage 5 (a refused value of a set shows in Zed on the line of `def craft(`).

### For Denis: the decisions of this stage

The controller or the plan ruled in your place on each item. Most important first. Each item:
what is built, the other choice, and the cost to change.

1. **A slider move writes a params file under `vessels/`.** The parameters card writes
   `<stem>.params.json` beside the craft file, also for a craft of `vessels/` (that is the
   design). The file is not in `.gitignore`. After that, each later `hs` command and each test
   that loads that craft file with no set reads the set in use, and the run blocks of the guide
   no longer give the shown lines. Built: words only. Section 13 tells you to copy the MiniPOC
   (`cp -r vessels/minipoc ~/boats/`) and start the studio on the copy; section 14 warns, and
   says to remove the file or to `git restore` a params file that the repository holds. The
   other choice: a guard (the studio refuses to write a params file under `vessels/`, or an
   option that makes the page read-only). Cost: a change of the studio. Until you rule, the
   hazard stays for a person who skips the warning.
2. **The reference of the studio and of the link is in the guide (T2).** The README sections
   "The studio" and "The editor link" moved whole into sections 13 and 14 of the guide. The
   README keeps a section of 6 lines with links. The guide marks the reference part with the
   sub-headings "The studio in detail" and "The link in detail". Final review 1 asks: does that
   reference part (the options, about 30 limits, the parts of the server: about 110 lines) belong
   in the README, with only the path in the guide? Cost: a move of text and of the link tests.
3. **A send to a page has a limit of 30 s (T7, the plan's ruling).** `PAGE_SEND_S = 30.0`; the
   editor keeps 5 s. The hold is 30 s for EACH page that does not read. A page that is cut
   connects again and gets each held message again, so a page that hangs on a large frame for
   30 s can loop. An editor that attaches during such a hold gives up after 25 s (`FIRST_S`) with
   "sent nothing in 25 s" and asks for a save. Built: words in the guide and in the docstring of
   `FIRST_S`; `FIRST_S` stays 25 s. The other choices: another limit; a longer `FIRST_S` (for
   example 55 s), which changes the behaviour of the editor for a dead server and needs a run of
   `test_lsp.py`. Also: a server that `hs lsp` started, with no editor link, ends 10 s after it
   forgets its only page that does not read (rare).
4. **The comments of the two real craft files changed (T13).** 15 comment lines in 14 places
   (`minipoc.py` 10, `kitefoil.py` 5) now give the reason or the source in plain words, with no
   ruling id and no stage number. No line was added or removed; the code tokens did not change.
   The wave changed 3 more docstring lines of `kitefoil.py`. One comment is still missing: the
   gyradius factors of `minipoc.py:113-114` (`0.338 * 1.08`, `0.195 * 2.0`, `0.191 * 2.0`) have a
   source line but no words. The source (`GombocRoot/Parameters/Parameters.bic:54-65`): Rx =
   0.338 x BOA (BOA 1.08 m, "estimated beam"); Ry = 0.195 x LOA and Rz = 0.191 x LOA (LOA 2 m,
   "estimated length"). The other choice: one new comment line above `body=`. Cost: a new line in
   the craft file, and the studio record `minipoc` made again.
5. **`hs cad solids` prints no names.** It gives the index, the box, the extent, the volume and
   the face count. To find the name of a solid, give a wrong name: `hs check` refuses it and
   lists the names in the order of the table. The guide says so. The other choice: a name column
   in `hs cad solids`. Cost: a small change of the core.
6. **The replay tier had its first unstable run on 2 workers.** S67 put the tier on 2 workers.
   The first whole run of this stage failed one idle check (see "Tests"). The ruling of the run
   made four fixed sleeps a wait on a state and kept each hard check. The second run passed. The
   other choice of S67: 1 worker (318 s, over the replay budget of 240 s). Cost: the frame checks
   on a busy processor can fail again.
7. **Two end-to-end commits had one reader.** `76fb2bd` and `f934684` came after the range of the
   re-review. Only the controller read them (27 insertions, 35 deletions, 5 files). The other
   choice: a review of these two commits before the merge.
8. **`hs.Airfoil.from_dat` reads a relative path from the current folder.** Each other reader of a
   file uses the folder of the craft file. The guide and the README state it as built. The other
   choice: the folder of the craft file, as the other readers. Cost: a change of the core.
9. **The first cut of the kitefoil has no fixed number in the texts.** The guide, the README,
   `kitefoil.py` and the help of `hs` say "about one minute". The README says that the record
   `docs/validation/stage3.md` gives the time of its last run (the record measures it again at
   each run: 64.8 s, then 67.3 s, now 65.6 s). This replaces S34 ("about 70 s" in the texts of
   the code). Cost: no exact number outside the record.
10. **The place of the guide crafts and the quotes (T1, T5).** The crafts of the guide are under
    `examples/guide/` (strict types and lint). The two real crafts are quoted by parts: sections
    4, 7, 10 and 12 quote about 125 of the 144 lines of `minipoc.py`, not in the order of the
    file. The other choices: another folder; the whole file one time in section 12 (change `Part
    of` to `File`; the test supports both). Cost: small.
11. **Small choices of the page and the server.** A held Enter or space on a section header of the
    tree toggles it at the key repeat rate (`keys.ts:45` says that a held key acts one time; a
    fix of one line). A released stopped read runs only at the next picture of any cause; the
    picture in progress still shows "stopped" (the other choice: a new ask at the release).

### What exists

**The guide** `docs/write-a-craft.md`, 1648 lines. Each section in one line:

- Head: what the guide is; the captions (`File`, `Part of`, `Run in a copy of`, `Line for`, the
  marks `(GPU)` and `(slow: ...)`); the commands from the root with `pixi run`; the form with
  `--manifest-path` for a folder outside the repository; the body axes and the units.
- 1, The smallest craft: a body and one foil; `hs check` and its exit codes.
- 2, The file and its axes: `craft(p)`, `solve(p)`, nothing at import, `hs.load`, `axes=`.
- 3, Parts, joints, flaps and actuators: the boat of the guide; `hs.reflected`, `ends_on`,
  `hs.FirstOrder`, the commands; `hs describe`.
- 4, Three kinds of shape: typed sections (`naca4`, `from_dat`, `from_points`, `twist_rad`), a
  `.foil` file, a solid of a STEP file; the names of the solids; the trap of `hs.Axes` on a
  placement.
- 5, Mass: `hs.Body`, the gyradius or the inertia, a point mass and its `on=`.
- 6, Parameters and load cases: `p.number`, the params file, its sets, `use`.
- 7, The solve settings and the mesh: `hs.Solve`, the gates, `hs check`, `hs mesh`; "A gate that
  fails" (`hs.GateFailed`, exit code 1, what moves `step_ratio`); the drag tables step on the
  MiniPOC.
- 8, A trim and the kept results: `trim.py` with a store, the read back, `hs status`; "After the
  trim" (links); "Your own craft" (the copy and the order of work).
- 9, Sensitivities: `of` and `to`, and a link to the README.
- 10, References and distances: `hs.Reference`, `hs references`, `hs distance` on a copy of the
  MiniPOC.
- 11, Move the joints, see the craft in Rhino: `hs pose`, `hs export rhino`.
- 12, Two real crafts: the MiniPOC and the kitefoil, by `Part of` quotes.
- 13, See the craft in the studio: the start, the loop "change, save, see", "A first look", the
  header, the view, a craft with outside files (the copy of the MiniPOC); then "The studio in
  detail" (the worker, the picture, the cards, the options, the limits).
- 14, Follow the craft in Zed: `hs lsp`, the install, the project settings, the task, the `.zed/`
  files of your own folder, "When nothing shows"; then "The link in detail".
- 15, Read a refusal: the kind, the message and the data of an error; the stderr line with the
  file and the line; exit codes 2 and 1; `--json`; the band, the list of the state chip, the line
  in Zed.

**The test** `tests/test_guide.py`, 656 lines, 18 test functions. In the default tier: 22 tests in
2.7 to 3.5 s (budget 15 s); the GPU block 1.6 to 2.5 s (budget 20 s); the `cad_slow` block about
12 s (budget 30 s; `test-all` only). Times from the task reports. It checks:

- The blocks: the tags `console`, `bash`, `json` and `python` only; a fence count of two for each
  block; no `$` line in a `bash` block; each `python` block is a `File` or `Part of` quote; each
  `File` quote equals the file, each `Part of` quote is a run of whole lines.
- The run blocks: each runs in a temporary copy of its folder, with the current folder at the
  root of the copy. The exit code and the shown lines must agree. The files of the copy and of
  `vessels/`, `tests/baseline/` and `src/` must be the same before and after. An argument that is
  absolute, starts with `~` or has `..` is refused.
- The names: each `hs` line of a `console` or `bash` block parses with the parser of `hs`; an
  unknown `pixi run` option fails; each `hs` span of the prose names a command and its options;
  each `hs.<Name>` is public; each `pixi run <word>` of the guide and the README is a task of its
  environment, or `hs`, `python` or `pytest`.
- The outputs: no shown line holds the code id, 12 or more hex digits or a clock time; a GPU
  block shows 3 significant digits or fewer.
- The words: no stage word and no ruling id in the guide, also in the quoted blocks (one allowed
  word: `A121`, the radar of the MiniPOC).
- The split: no paragraph of 20 words or more is in the guide and in the README; each README link
  of the guide names a heading, and the reverse; each file link exists; the README has no
  heading "The studio" or "The editor link" and links to sections 13 and 14; each studio command
  of the guide and the README has `-e studio`.
- The `.zed/` blocks of your own folder equal the files of the repository but for the path of
  `hs`; each `json` block parses.
- `studio/server/tests/test_editor_link.py` now reads section 14 of the guide (the same six
  names as before).

**The crafts of the guide** (`examples/guide/`; strict in basedpyright; `examples` is in the
import rule of `tests/test_import_boundary.py`):

- `smallest/smallest.py`: a body and one foil.
- `boat/boat.py`: 7 parts, a strut made by `hs.reflected`, a yaw joint and a rake joint, 2
  actuators; `boat.params.json` with the sets `heavy` (34 kg) and `light` (28 kg); `trim.py` takes
  the store folder as its argument and prints the trim with 1 decimal (pitch 1.7 deg, rake -0.4
  deg, thrust 2.1 N; measured in Task 3). The propeller has no open-water record, so the thrust is
  the thrust needed, from the induced drag only.
- `mistakes/twice.py` (two things with one name) and `mistakes/too_heavy.py` with its params file
  (a value of a set outside its range): the refusals of section 15.

**The README after the move:** 2800 lines (3049 before Task 4). A section "The studio and the
editor link" of 6 lines with the links to sections 13 and 14. A head line "To write a craft file,
read `docs/write-a-craft.md`". "Documents" names the guide, section 8 of this design and the link
design as the design of the studio, the page redesign as the source of the look, the workbench
design as history, and sections 6 and 7 of this design as the design of the craft file. A new
item "Sections." in "A craft defined in Python" (`naca4`, `from_dat`, `from_points`,
`twist_rad`).

**The five small fixes of the studio** (Task 2, commits `59738b5`, `15583a9`):

- A send to a page has a limit of 30 s (`PAGE_SEND_S`), on the `forget` path of the editors; a
  page that is late is closed as an editor is (`close_late`).
- The stopped names of a file are released when the load digest of that file moves
  (`_watch_files`; parked N1 of stage 5).
- `maker.py:697`: `wait = (` (parked N3 of stage 5).
- A typed value outside the range of a parameter still goes to the nearest end, and a line under
  the row says so ("95 is outside 45 to 75: 75 is used") until the next change of that row.
- A held V or O acts one time (`moveOf(..., repeat)`; `Tree.svelte` gives `event.repeat`).

**The deletions** (Task 1, `bd81e63`): the pixi task `lint-studio` (`pixi run lint` checks the
39 files of `studio/server`); the sample gate name `source_position` of `notgood.test.ts` became
`source_distance` (a word edit); README "Documents" (above). Count: 1 deletion, 2 edits of words.
Section 10 of this design, against the tree: the plan's inventory at `c51c237` found each item
gone, or gone as code, with the hits as history comments, guards, rulings and the refusals of
T11. Final review 1 read it again at `94054d1`: no `hs build`, `hs stations` or `hs schema`; no
`lint-studio`; no YAML word in `src/`, `vessels/`, `scripts/`, `examples/`, the studio server or
the page, but the refusal of a YAML path (`cli/target.py:9`); the hits of `source_position` and
`define.py` are guards, rulings and history comments. Kept, each with its reader: the refusals
`"Vessel"`, `"Servo"`, `"Shaft"` (T11), `vessels/minipoc/assets/positions.json`, the four page
helpers `panel_state`, `pointed`, `tree_open`, `work`, each file of `scripts/`, the examples
`reference_boat.py` and `saved_craft.py`.

### Tests

The whole tiers, one run each, on 24 logical CPUs and one RTX 5060 Ti. The server and page tiers
and the first end-to-end run ran on `43fb355`. From `43fb355` to `f934684` only five files of
`studio/web/e2e/` changed (27 insertions, 35 deletions), so their counts hold for the final tree.

| Tier | Tree | Result | Wall time | Budget |
|---|---|---|---|---|
| `pixi run -e studio test-studio` (4 workers by file) | `43fb355` | 247 passed | 23.1 s (pytest 22.59 s) | 60 s |
| `pixi run -e studio test-page` | `43fb355` | 585 passed, 53 files | 5.4 s | 10 s |
| `pixi run -e studio e2e-page`, run 1 | `43fb355` | replay 48 passed, 1 FAILED; the real-server part did not run | 172.3 s | 300 s |
| `pixi run -e studio e2e-page`, run 2 | `f934684` | replay 49 passed in 2.8 min; real server 5 passed in 17.7 s | 191.6 s | 300 s (replay 240 s) |
| `pixi run test-all` (12 workers) | `f934684` | 3105 passed, 1 skipped, 2 xfailed (reference results: 47 read, 49 computed) | 627.8 s (10 min 28 s) | about 10 min |
| `pixi run test-reference` (4 workers) | `f934684` | 16 passed | 790.5 s, LOADED machine | by hand |
| `pixi run test-oracle-runs` (4 workers) | `f934684` | 25 passed; 13 computed, 13 checked | 508.8 s, LOADED machine | by hand |

- **The failed end-to-end run.** `e2e/shell.spec.ts`, the step "F9 hides each card ...; the view
  is idle after it" (line 269): one frame came in the 500 ms after a fixed sleep of 200 ms. The
  same test alone, 6 times on 2 workers: 6 passed. No end-to-end file had changed in the stage.
  The cause is from the evidence, not from a trace: the frame of the layout change after F9 came
  later than 200 ms while the other worker drew in software (the cost that S67 named).
- **The fix** (`76fb2bd`, `f934684`): at four places (`shell.spec.ts` 266, `view.spec.ts` 60 and
  132, `skeleton.spec.ts` 129) the fixed sleep before an idle check became a wait on a state:
  `quiet` (moved from `cube.spec.ts` to `e2e/replay.ts`) waits at most 10 s for 500 ms with no
  frame, then makes the same hard check of 500 ms. A first form of the fix also changed the three
  idle checks of `pick.spec.ts`, which prove that an action draws nothing. That part was sent
  back: the file is equal to its form at `43fb355`. Then the whole tier ran one time again (run
  2): it passed.
- **The reference tiers** ran while another session loaded the machine (about 11 processors, load
  average 24). Their times are upper values. On a quiet machine at `c51749a`: 619 s and 255 s.
- **Counts by collection** on `f934684`: `test` 2936 (699 with the marker `gpu`, 2237 without);
  `test-all` 3108; `test-reference` 16. Before the stage: 2911, 2213 without `gpu`, 3082.
- **The recorder** with `--check`: `small` 33 files, 0 changed; `minipoc` 65 files, 0 changed.
- The Zed extension was not built again: `editors/zed` did not change in the stage.
- No run left a file in `$XDG_RUNTIME_DIR/hydrosandbox`. The tree was clean after each run.

### The gate

One run of the committed script on `f934684`: a copy of `vessels/minipoc/`, the real server, a
headless Chrome on WebGPU (RTX 5060 Ti), no `--kept`, a quiet machine (load average 1.4 at the
start). Hard band: a median under 500 ms. PASS. Beside it, the stage 5 run of record on
`4a17607` (load average 2.3).

| Kind | The 5 times (ms) | Median | Stage 5 median | Split of the median change | To the mesh, median (no band) | Stage 5 to the mesh |
|---|---|---|---|---|---|---|
| `mass_kg` (the message of the slider) | 59.6, 55.7, 58.3, 47.9, 52.2 | 55.7 ms | 55.5 ms | 1.4 + 45.2 + 9.1 ms | 58.3 ms | 55.5 ms |
| `incidence_deg` (the message of the slider) | 68.2, 66.0, 67.5, 63.7, 61.4 | 66.0 ms | 78.9 ms | 1.2 + 61.7 + 3.1 ms | 412.1 ms | 452.8 ms |
| a place (a save of the craft file) | 67.3, 96.3, 88.4, 94.5, 85.5 | 88.4 ms | 116.8 ms | 14.8 + 70.8 + 2.8 ms | 421.4 ms | 463.3 ms |

- The split is: the change to `loading`, `loading` to `shape`, `shape` to the frame.
- The real controls, one time each: the pointer on the slider 49.0 ms (stage 5: 64.3 ms); the
  number field 57.2 ms (stage 5: 55.7 ms). The next animation frame comes 14.5 to 14.9 ms after
  the frame.
- The first open of a cold server: the frame at 743 ms (stage 5: 695 ms); `complete` at 7.0 s
  (the same).
- 5 s after the last picture: no `nvidia-smi` line of the server or of its two children. 0
  console errors. Each change passed its checks. The craft check: a share of 0.11166 with the
  parts, 0.11114 without (the same as stage 5; the margin is small).
- The time limit of a send to a page did not move the gate.
- What the gate does not measure (as in stage 5): a change that lands while a job runs; mass and
  incidence with `--kept`; a change of the kitefoil; the GPU use of the device child while it
  lives; the present on the screen. No tier runs the gate.
- The setup of the measure has one page, and that page reads. So a page that does not read (the
  30 s limit) is not in the setup. This is a fact of the setup, not a result.

### The record of stage 3

The record had to run: the inputs of the record changed in the stage (one help line of
`src/hydrosandbox/cli/__init__.py`, which moved `hs.code_id()` from `36ac85e3374f8fa3` to
`d7a9017d72c706f8`, and comment lines of the two craft files of `vessels/`). Both runs on
`f934684`, with `--fresh` and `--against` the stage 4 cache.

- **First run, on a LOADED machine** (another session, load average 24): 608 s. The numbers were
  equal by bits. Its times (first build 113.0 s, kept build 0.38 s) are of a loaded machine. It
  was NOT committed: the record is a document of measures that the README and the guide point
  to. Its output is kept in `~/claude-scratch/2026-12-05/stage6-close/record-loaded/`.
- **Second run, on a quiet machine** (load average 0.6 at the start), committed as `8aaf923`: 327
  s; 7561 of 7561 numbers equal BIT BY BIT to the run at `24a79f7` (122 common records; 0 number
  paths and 0 records on one side only); 88 of 88 digests and trim values equal the baseline;
  the first build of the solid parts in an empty store 65.6 s (217 cuts); a kept build 0.24 s (no
  kernel call).
- The cache of this run is kept for a later `--against`:
  `~/claude-scratch/2026-12-05/stage6-close/report_cache-f934684.json`. The stage 4 cache holds
  the same numbers.

### Rulings of the run (Denis ruled on none)

24 rulings: T1 to T13 (13; T1 to T12 by the planner, T13 by the controller after the review of
Task 3) and 11 rulings of the ledger with no T number. Each: what, then the cost if it is wrong.
"No cost given": the source gives none.

- T1: the craft files of the guide are under `examples/guide/<name>/` (strict basedpyright and
  ruff); cost: a move of one folder and the captions.
- T2: the README is the reference of each name, option, rule and limit; the guide is the path of
  a person and links to the README; "The studio" and "The editor link" move whole into the
  guide; cost: a reader of the README follows one link for the studio (decision 2).
- T3: each `python` block of the guide is a quote of a file (`File` or `Part of`); cost: a short
  example needs a file.
- T4: the commands of the guide run from the root with the full path of the craft file; one
  sentence gives the `--manifest-path` form; cost: longer paths.
- T5: the two real crafts by `Part of` quotes and a link; `hs check` on a copy of
  `vessels/minipoc/`; no command that cuts the kitefoil runs in a test; cost: change `Part of` to
  `File`.
- T6: the budget of `tests/test_guide.py` (default part under 15 s, each test under 10 s; the
  GPU block under 20 s; the `cad_slow` block under 30 s); cost: a slower block moves to a marker.
- T7: a send to a page has a limit of 30 s (`PAGE_SEND_S`); the editor keeps 5 s; cost: a page
  that stops reading for 30 s loses its link and connects again (decision 3).
- T8: a typed value outside the range goes to the nearest end, and the card says so under the
  row; cost: the card is one line higher while the words show.
- T9: `test-reference` and `test-oracle-runs` run one time in the close, though the solver,
  simulation, mesh and case code did not change; cost: about 15 minutes of the machine (on the
  loaded machine: 790.5 s and 508.8 s).
- T10: the look in Zed is open; the guide states the link as built; cost: none until the answers.
- T11: the refusals of the old document forms (`"Vessel"`, `"Servo"`, `"Shaft"`) stay; cost:
  about 20 lines.
- T12: the carry-over rule: a small item with a clear fix that the guide would state as a fault
  is a step with its test; the rest stays in the carry-over; no decision of "For Denis first" is
  taken; no cost given.
- T13: the comments of the two real craft files name no ruling and no stage; no line added or
  removed; no code change (the plan says 14 lines; the fix changed 15 lines in 14 places); cost:
  the studio record `minipoc` and the record of stage 3 made again; the provenance words must stay
  true (decision 4).

The rulings of the ledger with no T number:

- Pre-flight: Task 4 also changes `studio/server/tests/test_editor_link.py`, a reader of the README
  section "The editor link" that the plan missed; its test reads section 14 of the guide; cost:
  one test file more in Task 4.
- All 17 Minor items of the Task 3 review go into its fix round with the 4 Important; cost: a
  longer round.
- The guide states that your own craft folder needs its own `.zed/settings.json` and
  `.zed/tasks.json` with the full path of `hs`, the built form of the look folder of stage 5; no
  new behaviour; cost: two `json` blocks that the look in Zed may change.
- The final review comes BEFORE the whole tiers; the whole tiers, the reference tiers, the gate
  and the record of stage 3 run one time after the fix wave. This reverses the order of the
  plan's Task 5 (tiers first). Cost: the reviewers had no tier numbers of this stage, only those
  of the stage 5 close.
- The first cut of the kitefoil gets no fixed number in the guide and the README ("about one
  minute"; the record gives the time of its last run). It replaces S34. Cost: no exact number
  outside the record (decision 9).
- B-I3 (a page that does not read, and an editor that attaches) by words: the guide line and the
  docstring of `FIRST_S`; `FIRST_S` stays 25 s; cost: in that case the editor says "save the file
  to try again".
- A-I4 (a params file under `vessels/`) by a copy command for the MiniPOC in section 13 and a
  warning in section 14; no guard in the code; cost: the hazard stays for a person who skips the
  warning (decision 1).
- The scope of the wave: every finding of the two final reviews (9 Important with one double, 23
  Minor) and the deferred items classed "fix in the wave"; the items classed "can wait" go to the
  carry-over; no cost given.
- The idle checks of the replay tier: each fixed sleep before an idle check becomes a wait on a
  state (`quiet`), the hard check stays, and the whole end-to-end tier runs one time again; cost:
  a page that draws for up to 10 s after F9 passes the wait (the hard check after it still asks
  500 ms with no frame).
- No second wave: the 9 Minor items of the re-review and A-M12 are parked in the carry-over (the
  re-reviewer: none must be fixed before the merge); cost: these small faults reach the merge.
- The record of stage 3 and the gate are made on a quiet machine (a wait until the load average
  is under 2, at most one hour); a record with the times of a loaded machine is not committed;
  cost: up to one hour of wait.

### Open for Denis

- **Not seen in a run** (the words come from the code): the four things of "A first look" in
  section 13; the mouse buttons of the view (the defaults of three.js); what RESULTS shows with
  `--kept` (the guide claims no state); the first fit of the MiniPOC copy; `cp -r vessels/minipoc
  ~/boats/` and the studio on it; the block "Your own craft" (a `bash` block, parsed only); an
  editor that gives up while a page holds the server; the `.zed/` files of your own folder and
  the path rule of the settings (both "not yet checked in the real editor"); the 30 s limit with a
  real browser at a break point, and that uvicorn closes the socket after `close_late`.
- In a craft folder with no environment, the Python servers of Zed may mark `import hydrosandbox`
  as not found. No text says so (final review 1).
- No run showed the `make-tables` command that a build prints for a store outside the
  repository.
- Final review 1 lists `vessels/minipoc/minipoc.py:137-138`, "largest 1.846 at 8 m/s", as a
  statement that only a run can show. No run of this stage checked it.
- The memory of a studio server and its worker inside the unit of Zed was never measured (the
  guide says so).
- `test-all` took 627.8 s: 28 s over "about 10 min".
- `test-reference` and `test-oracle-runs` ran on a loaded machine: 790.5 s and 508.8 s are upper
  values, not measures of the tiers. The README keeps its earlier times.
- "about 70 s" stays in two test texts: `tests/baseline/crafts.py:139` (`tests/baseline` must not
  change) and `tests/cad/test_solid_kitefoil.py:23`.
- The help line of `hs` changed, so `hs.code_id()` moved from `36ac85e3374f8fa3` to
  `d7a9017d72c706f8`: each kept result made before on this branch is now out of date.
- The new README-pointer test of Task 4 was not seen to fail (one run on the final tree).
- The shown trim of the guide has a margin of 0.0155 deg on the rake before its 1 decimal changes.
  A trim on another GPU can move it; then the run block fails.
- Commit subjects that say too much (no amend by the rule of the run): `7511de0` says "default
  part 3.9 s" (an estimate; measured 2.66 s and 3.47 s) and "1001 lines" (the ledger: 1002);
  `c32be90` says "1647 lines" (the file has 1648); `76fb2bd` names a change of the idle helper of
  `pick.spec.ts` that `f934684` put back; `8f7bc24` has the ruling id "T13" in its subject.

### Carry-over

What is left after this stage, in 23 lines: first the table of the plan with the "Left" column
of stages 2 to 5 (a line that no one read again in the code is "left, not checked again"), then
the Minor items that this stage deferred or parked.

| From | Left |
|---|---|
| Stage 5, "Carry-over" (51 lines; 6 taken) | 45, left, not checked again: B-M1 (`O_APPEND`) to B-M7, the T18a and T18b items, the other server, page, test and measure lines, the core items (T2 M1 to M9, T10 `write_params`, the comment `mesh/mesh.py:139-141`), the two document lines |
| Stage 4, "Carry-over" (8 lines) | line 2 (the five items of the final review, not checked again), line 6 (the cold test store, a stated fact), the group rule of line 7, the store of a studio "save as" of line 8; line 4 (`FROZEN_AT`) is in the merge question |
| Stage 3, "Carry-over" (4 lines) | `hs.export.points` with a store; the store of a studio "save as"; the 79 docstring lines that name a stage as history; the cut time of the kitefoil: closed by this stage but for two test texts (Open for Denis) |
| Stage 2, "Carry-over" (16 items) | 10, not checked again: the required `sections` field, the sampling settings of `hs.Solve`, the baseline keys (a viscous flight, a case, the kitefoil flights: Y28), the foot on tied stations, K0 at 9 digits (a stated limit), the `Mesh` pickle, `"no-source"` (a stated limit), `hs project types` and the four commands, the 8 `actuator_limits` keys and the parked items of that line, the note on 83 test files |

The server:

- Task 2 m1: no test for a page that does not read at its open (the branch of `app.py`).
- Task 2 m2: `_forget` finds the role from the lists: an editor that closed during its send is
  logged as a page with 30 s.
- `studio/server/hydrosandbox_studio/lsp/link.py:717` has 104 characters (older than the wave).

The page:

- Task 2 m4: no test that `Tree.svelte` gives `event.repeat`.
- Task 2 m7: the words line of the parameters card has `role="status"` and comes with its text;
  some screen readers may not read it (the other lines of the card do the same).

The guide (`docs/write-a-craft.md`, parked findings of the re-review; line numbers of `43fb355`):

- N1: line 805 has 130 characters; line 1413 is short.
- N3: lines 1215-1216: a failed job `results` after a stopped mesh comes only with `--kept`.
- N4: lines 398-399: "the file is then turned" is not true for a craft in body axes.
- N5: line 404: "with no names" can read as "the solids that have no name".
- N6: the twist sentence is in the README (271-272) and in the guide (314-316); both true; no fix
  needed.
- N8: lines 1109-1115: "A first look" shows the trim of section 8 `out of date` (you changed the
  boat); a first reader may think that the trim is broken.
- N9: lines 1267-1268 say "about one minute" for the studio cut of the kitefoil; section 14 gives
  the measure, about 65 to 91 s.

The tests:

- N2: `tests/vessels/test_minipoc_reference.py:65`, a comment line of 164 characters.
- N7: the `pixi run` check of `tests/test_guide.py` knows only `hs`, `python` and `pytest`: a true
  line `pixi run -e studio npm ...` would fail as "not a task".
- The run test reads `src/` and `tests/baseline/` two times for each run block; a file that
  another worker writes there would fail the block (no test writes there now).

The craft files:

- A-M12: the gyradius factors of `vessels/minipoc/minipoc.py:113-114` have no words (decision 4).

The documents and the words:

- The page redesign design still describes the text editor in parts; an optional README note
  that those parts are history.
- Stage and ruling words outside the guide: `vessels/minipoc/assets/SOURCES.md:11-12`,
  `vessels/projects.py`, `scripts/measure_kitefoil.py`, `README.md:1553`, some docstrings of
  `src/`, the docstring of `tests/vessels/test_minipoc_reference.py` ("Stage 3, Task 7"),
  `README.md:29` ("In stage 2a").
- README "A part cut from a solid": "A build from the store takes 0.24 s there" is a number of the
  record. The record of this stage gave 0.24 s again; the next record can move it.

## Decided by Denis (2026-12-07)

Denis ruled on the open decisions of this design on 2026-12-07. The spec is
`docs/superpowers/specs/2026-12-07-craft-decisions-design.md`. What was built:

| Id | Decision | Built |
|---|---|---|
| B1 | The MiniPOC craft file takes the Gomboc values: yaw limit +-15 deg, propeller limit 116.7 rev/s, wake fraction 0.09. `dt_s` 0.005 stays, marked "no source". | Done. The baseline craft `file_minipoc` was removed whole, with a ruling in `tests/baseline/rulings.md`. It came back as `file_minipoc_gomboc`. 41 keys changed, 19 of them frozen. The trimmed shaft speed went from 39.870 to 36.530 rev/s. |
| A2 | One default folder for the kept results of `hs`, `hs studio` and `hs lsp`. | Done. The folder is `$HYDROSANDBOX_KEPT`, else `$XDG_CACHE_HOME/hydrosandbox/kept`, else `~/.cache/hydrosandbox/kept`. `--no-kept` turns it off. `hs studio` passes the default as `--kept-default`; this does not stop the reuse of a running server. |
| C2 | The server that `hs lsp` starts runs under a hard memory cap. | Done. It runs under `systemd-run --user --scope` with `MemoryMax` = worker limit + `SERVER_GB`. `SERVER_GB` is 1 GB: the measured peak of the server and its worker is 0.51 GB (MiniPOC) and 0.66 GB (kitefoil), rounded up; so the cap is 9 GB. |
| C1 | A params file is git-ignored. The tests refuse to run when a params file sits beside a craft file. | Done. `*.params.json` is git-ignored, except in `examples/guide/`. The guard stops only for params files that git does not track (ruling R6): the guide tracks two params files on purpose. |
| A1 | A saved project keeps the path and the SHA-256 of each `.foil` file. | Text only (section 7.5, amended). |
| B3 | The default strip rule stays. | Text only (README: the lift moves 14.5 N, 1.28 %, to 64 strips). |
| B2 | The straight wake of a captive case follows the body origin. | Text only (README limit). |

The other 46 open decisions stay as built. The list is in
`~/claude-scratch/2026-12-07/craft-decisions/digest.md`.
