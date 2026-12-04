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
