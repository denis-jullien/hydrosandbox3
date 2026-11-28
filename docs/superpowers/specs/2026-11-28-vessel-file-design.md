# The vessel file: a craft described in text files a person can edit

Date: 2026-11-28. Status: approved by Denis on 2026-11-28; built (see the results block).

This is project 1 of three. Project 2 is the studio workbench as a viewer of these files.
Project 3 is the edit of a craft in the 3-D view, which writes these files. Each has its own
design. This document is only about project 1. It has no user interface.

Words. "The core" is the package `hydrosandbox` (`hs`). "A craft" is the vessel with its
frames, parts and body. "The top file" is the YAML file that a command gets. "A piece" is a YAML
file that the top file places in the craft. "A value" is a named number. "A source" is a file
from another tool (a CAD file, a Gomboc `.foil` file, a section `.dat` file).

## 1. Intent and the reason

Denis wants to define the geometry of the POC himself, with no agent, and to see that the
simulator made what he meant. Today a craft is a Python file (`vessels/*/define.py`, 500 to
1000 lines for an imported craft) that an agent wrote, and the result is a `vessel.json` of 0.6
to 1.0 MB that no person edits.

The model to do better than is Gomboc. Its craft is a set of JavaScript-like files that merge
into a tree in a fixed order; a value is a string with a path formula that nothing checks before
the run; the same formula is typed in four files and the copies disagree (`YRud = beam/2 -
0.167312` in three files, `- 0.167` in `Parameters.bic`); port and starboard are typed two times.

The vessel file is a description, not a program: text files that a person and, later, the studio
edit; values with formulas; several files; variants of one craft; tables in CSV; geometry that
comes from source files by a kept recipe. A loader in the core makes from it the same `hs.Vessel`
that a Python script makes today.

## 2. Decisions of Denis (2026-11-28)

1. "i would like to be able to define poc geometry myself, without you doing it. from cad import
   or redrawing. kept recepy is one a the top feature from starccm+".
2. "i would like to be able to have an human editable text format".
3. "i think formula are nice and would allow modularity, like the poc multiple beam".
4. "maybe we could separate in multiple files ?".
5. Tables: "csv are easily editable with lots of tools".
6. On the rule that the core imports only numpy: "why do we forbid library in core ? stupid!".
   A small library for the file format is allowed.
7. Includes "like kas does"; and on a special block for changes: "no override are fines no need
   for a block". The including file overrides what it includes.
8. "ok" to the placed piece: the top file places a piece with a frame, a position and a mirror
   flag; values are shared by the whole craft.

## 3. Goals, non-goals, anti-goals

Goals:

1. A craft is a small set of text files: YAML for the description, CSV for the tables.
2. A file can include other files; the including file overrides (the rule of kas).
3. A variant of a craft is a file that includes a base and changes values or files.
4. A value has a name and can be a formula of other values.
5. A piece is placed in the craft one time or as a mirrored pair.
6. A part gets its geometry from a table of stations, or from a source by a kept recipe.
7. Each error names the file, the line and the field. A wrong key is an error.
8. A command prints the merged craft, with the file and line each value came from.
9. The loader gives the same objects as the Python interface: `hs.Vessel`, `hs.ImportReport`.
10. Python stays a full way in: a script can load a craft from its files, and a script can
    still build a vessel with no file.

Non-goals (not in this project): the studio; a writer that keeps comments (project 3); the
simulator settings, the cases and the drag tables (they stay Python objects); a hull model; the
move of the MiniPOC and of the kitefoil to the new files; a check of physical dimensions in
formulas; pieces with parameters of their own; sweeps over a value.

Anti-goals: a program in place of a description (functions, conditions, loops, a merge order
that the reader must know); a key that is ignored with no message; a unit switch for a whole
file; a value that the file stores but that is derived from other values; two files that both
define a craft with no way to see which value won.

## 4. Constraints

- Project rules: body axes forward-starboard-down, SI units, no invented physics, simple
  technical English, a refactor deletes the old surface in the same commit.
- The loader calls the public constructors of the core (`hs.Foil`, `hs.Strut`, `hs.Pod`,
  `hs.Propeller`, `hs.RigidBody`, `hs.FrameTree`, `hs.Servo`, `hs.Shaft`, `hs.Flap`,
  `hs.Airfoil`, `hs.cad.*`, `hs.importers.gomboc.*`). It adds no second model of a vessel.
- `import hydrosandbox` must not import the YAML library (as for OCP today). One module of the
  new package imports it. `tests/test_import_boundary.py` gets the library in its allowed set for
  that one module, and the new package gets its row in the layer table.
- The format must be writable by a tool that keeps comments (project 3): nothing in it may
  depend on a feature that such a writer cannot keep.

## 5. Approaches

**Syntax of the description files.**

- A. TOML. Read by the standard library; a formula needs quotes; deep nesting gives long
  headers; no reuse of a block.
- B. YAML 1.2 (taken). A formula needs no quotes, also in a list; nesting is natural; a block can
  be named and used again inside one file. Measured with `ruamel.yaml` 0.19.1 on Python 3.14
  (pure Python, 528 kB, no required dependency): `no` stays text and `1e3` is a number; each key
  has its line and column; a key typed two times in one file is refused with its line; one
  changed value and a write changes one line and keeps the comments, with one defect (a comment
  after a key that carries an anchor moved to the next line). Indentation carries meaning: the
  check of keys (section 12) catches most slips.
- C. A small language of our own. It reads best (units beside numbers), but we must write and
  keep the parser, the messages, the editor support and the writer. It is how Gomboc's files
  became a program.
- Dropped: Python as the file (the studio cannot write it back); Pkl, CUE, Jsonnet, HCL (they
  have formulas, but no Python tool reads them and writes them back with the comments).

The syntax is the front door only. The loader turns the files into one description in memory
(section 13); another syntax later changes the reader and the writer and nothing else.

**How files join.** kas, Helm and Hydra agree: a later scalar wins, maps merge key by key, the
including file wins. Docker Compose refuses a name defined two times in an `include` and keeps
the override for another mechanism; this was proposed and Denis took the plain rule of kas. The
tools differ on lists; this design replaces a list whole (section 7).

**Tables.** An aligned text table was proposed; Denis took CSV.

**Pieces.** A plain part of the description, a placed piece (taken), or an assembly with its
own parameters (as a xacro macro). The placed piece gives port and starboard from one file and
costs no second level of names.

**How a lifting part is given.** One row for each station with its position, chord and twist
(AVL, DUST, CPACS, and the `hs.Section` of the core), or one law over the span for each quantity
(MachUpX, FLOWUnsteady, Gomboc). Taken: stations. A source that holds laws is sampled at the
stations (section 10).

## 6. Files and folders of a craft

```
poc/
  poc.yaml              the top file: values, body, frames, which pieces and where
  poc_a.yaml            a variant: includes poc.yaml, changes values
  front_foil.yaml       a piece
  aft_foil.yaml         a piece (placed as a mirrored pair)
  aft_foil.stations.csv a table
  sources/              files of other tools; the loader never writes here
  build/poc/            files the loader writes for the top file poc.yaml
  build/poc_a/          the same for the variant poc_a.yaml
```

- A path in a file is relative to the folder of the file that names it.
- `build/<name of the top file>/` is derived. A person does not edit it. It holds
  `vessel.json`, `import_report.json` and `merged.yaml` always, and `mesh_plan.json` when the
  description has a `mesh` key. With the plan it is a project folder of today (`hs.Project`):
  each tool that reads a project folder reads it (the ParaView export too). With no `mesh` key
  it is not a project folder, and `hs check` says that the mesh gates did not run.
- A YAML file starts with a header:

```yaml
header:
  format: 1                 # the version of this format
  includes: [poc.yaml]      # optional
```

A file with another `format` than the loader knows is refused with a message that names the
converter command (the converter is written when format 2 exists, not before).

## 7. Includes and the merge rule

- The files of `header.includes` are read first, in the order of the list; then the file
  itself. A later file wins. So the including file wins over all it includes.
- Two maps merge key by key, at each depth.
- A scalar replaces a scalar. A list replaces a list whole. A value of another kind than the one
  it replaces (a map over a scalar) is an error.
- A key set to `null` removes the key it overrides.
- All things with a name (values, sources, frames, servos, parts, flaps, placed pieces) are maps
  keyed by the name, never lists, so that an override can address one of them.
- A file is read one time even if two files include it. A loop of includes is an error that
  names the chain.
- A table is a file. An override changes the path of the table; it cannot change one row.
- YAML anchors and merge keys work inside one file, as YAML defines them. They do not cross
  files.

The loader keeps, for each value of the merged description, its file, line and column, and the
list of the places it overrode. `hs describe poc.yaml --merged` prints the merged description
with these origins; `--overrides` prints only the values that were overridden, with both sides.

## 8. Values and formulas

```yaml
values:
  beam_m: 6.057625                 # between the centrelines of the demihulls
  mass_kg: 30000
  y_rudder_m: beam_m / 2 - 0.167312
  y_foil_m: beam_m / 2 - 0.237
```

- `values` is one map for the whole craft: the top file and each piece can define values and
  use all of them. The merge rule of section 7 applies (a piece is merged as an include for its
  `values`).
- A name is a lowercase identifier. A name that ends with a unit (`_m`, `_kg`, `_deg`, `_rad`,
  `_s`) is the house style; the loader does not check it.
- Each number of the description, and each number cell of a CSV table, is a number or a
  formula. A formula is text.
- A formula has: numbers; names of values; `+ - * /`, `**`, a unary minus, parentheses; the
  functions `sin cos tan asin acos atan atan2 sqrt abs min max`; `rad(x)` (degrees to radians)
  and `deg(x)`; the constant `pi`; and the coordinates of a point of the geometry (section 11).
  It has no condition, no loop, no text and no function of the user.
- Values can be written in any order. A loop of formulas is an error that names the chain. A
  result that is not finite is an error.
- The loader never runs `eval`. It reads a formula with a parser of its own or with the `ast`
  module and a fixed list of node kinds (left to the builder).
- No check of dimensions: `beam_m + mass_kg` is not refused. This is a stated limit.

## 9. The description: what a file can hold

Each field has its unit in its name. An angle is `_deg` or `_rad`; where a field takes an angle
the two names are both valid and one of them must be there. There is no default unit and no
switch. The core gets radians.

```yaml
axes:                         # named maps from the axes of a source to body axes
  poc_sim: {forward: +x, starboard: -y, down: -z, origin_m: [6.495, 0.0, 1.72875]}

sources:
  aft:   {file: sources/aft_260706.foil, axes: {origin_m: [0.0, 0.0, 0.0]}}
  kite:  {file: sources/kitefoil.step, axes: cad, unit: mm}

body:
  mass_kg: mass_kg
  cg_m: [0.0, 0.0, 0.0]
  gyration_m: [2.738, 2.925, 2.865]      # or inertia_cg_kgm2: 3 rows of 3

servos:
  rake: {time_constant_s: 0.05, limits_deg: [-4, 6]}
shafts:
  shaft: {time_constant_s: 0.5, limits_revps: [0, 120]}

frames:
  aft_rake:
    parent: body
    at_m: rudder.first.le             # a point of the geometry, or three numbers
    joint: {axis: [0, 1, 0], servo: rake}

parts:
  rudder:
    kind: strut
    frame: aft_rake
    stations: rudder.stations.csv
  elevator:
    kind: foil
    frame: aft_rake
    from: {source: aft}
    stations: elevator.stations.csv     # columns element, at_y_m (or t)
    flaps:
      elevator_flap: {servo: flap, hinge_x_over_c: 0.75, eta: [0.0, 1.0]}
  torpedo:
    kind: pod
    nose_m: [1.2, y_prop_m, 0.4]
    stations: torpedo.stations.csv     # columns x_m, radius_m
  propeller:
    kind: propeller
    shaft: shaft
    diameter_m: 0.9
    position_m: [-0.5, y_prop_m, 0.4]
    curve: sources/propCFD.csv         # columns J, KT, KQ (or 10KQ)
    wake_fraction: 0.0

use:                          # pieces placed in the craft
  aft:
    file: aft_foil.yaml
    at_m: [x_rudder_m, y_rudder_m, z_rudder_m]
    mirror: true
```

- `axes`: the three axis words and the origin are those of `hs.cad.AxesMap`. `body` is a map
  that exists always. A position can be given in the axes of a source:
  `cg_m: {in: poc_sim, at_m: [6.495, 0.0, 1.72875]}`.
- `body` makes `hs.RigidBody`. `gyration_m` is the three radii of gyration about the centre of
  gravity; the inertia is `mass * k**2` on the diagonal. One of the two fields must be there.
- `servos`, `shafts` make `hs.Servo`, `hs.Shaft`. `frames` makes the `hs.FrameTree`: a frame with
  no `joint` is fixed, one with a `joint` is revolute. A parent can be defined later in the file.
- A foil can be `symmetric: true`: the table gives the stations with `y >= 0` from the centre
  plane outward, and the part is one foil through the centre plane. The loader puts the
  reflected stations first, in the reverse order, so that the part runs from port to starboard.
  The plane is `y = 0` of the axes of the file that holds the part (section 12). This is one
  part, not a pair. The `eta` of its flaps runs over the whole span, from port to starboard.
- The order of the rows of a table sets the upper side of the part and the sign of its twist
  (the rule of the core: the upper side is `c x m`; a foil listed from port to starboard has its
  upper side up, and a positive twist is nose up). A lifting part has a key `upper` (`up`,
  `down`, `port` or `starboard`; the default of a foil is `up`, a strut has no default). When
  the key is there and the rows give another side, the loader refuses the part and says to
  reverse the rows. It never reorders rows itself.
- A propeller reads its curve as the importer of the MiniPOC does today: a cubic fit of `K_T`
  and `K_Q` over the points of the file, with the largest residual in the import report.
- An optional key `mesh` holds `dt_s`, `reference_speed_ms` and `speed_range_ms` (the three
  arguments of `hs.MeshPlan.for_vessel`, which gives the counts of each part) and, optionally, a
  map of part name to fields of `hs.PartPlan` that replace those counts. With no `mesh` key the
  loader gives no plan.

The full list of keys, with the type, the unit and the limits of each, is one table in the code
(section 13). The same table makes the checks, the messages and a JSON Schema file
(`hs schema`), so that an editor completes and checks the keys while a person types.

## 10. Geometry of a lifting part

A foil or a strut has a table of stations, in the order of the span, and at least two rows.

**Typed stations.** Columns `le_x_m, le_y_m, le_z_m, chord_m, twist_deg` (or `twist_rad`),
`section`. Positions are in body axes at zero joint angles, before the piece is placed. `section`
is the path of a section file (`.dat`, read by `hs.Airfoil.from_dat`) or `naca:0012`
(`hs.Airfoil.naca4`). The loader makes one `hs.Section` for each row.

**Stations from a Gomboc file.** `from: {source: aft}` names a `.foil` file. Each row of the
table names an element of the file and a place on it: columns `element` and one of `t` (the
place along the laws of the element, 0 to 1), `at_y_m` or `at_z_m` (the place where the path of
the element has this coordinate, in the axes of the file that holds the part; found by
bisection, as `vessels/minipoc/define.py` does; a path that has the value at two places is an
error). The rows go in the order of the span and can use several elements (the front foil of
the POC is an inboard and an outboard element on each side); where two elements meet, the
station is listed one time.

- The loader samples the laws at each row (`GombocElement.station`) and makes the sections as
  `define.py` does today. That code moves into the core (`hydrosandbox.importers.gomboc`) and
  `define.py` calls it, so that there is one copy.
- The axes of a `.foil` file are those of the format (the reader turns them: forward `+x`,
  starboard `-y`, down `-z`). The `axes` of such a source gives only where the origin of the
  file is: `axes: {origin_m: [...]}`.
- The section of a station is the shape of the file for that station. Optional columns
  `chord_m`, `twist_deg`, `section` replace the value of the source in the rows where the cell
  is not empty. A changed chord or twist keeps the quarter-chord point of the source (the curve
  that Gomboc stores).
- When the source file changes, the same places are sampled again: the choices of the user stay.
- The reader of today refuses a file whose `Name` is empty (`aft_260706.foil` of the POC has
  one). It must take the name of the file in that case.

**Stations from a CAD solid.** `from: {source, solid: {...}}` names a solid of a STEP file by its
measured row, as `hs.cad.LiftingBinding` does today (`kind`, `lateral`, `upper` are keys of the
part). The table has a column `station_m`. The loader makes the `hs.cad.Binding` and calls
`hs.cad.apply` and `hs.cad.deviation`.

**The first table.** `hs stations poc.yaml elevator --count 7 --spacing cosine` writes the table
of a part that has a `from` and no table: `uniform`, `cosine` (closer near the two ends) or
`shape` (closer where the chord law or the path bends more; left to the builder). The person
then edits the file. This is the "the studio proposes, you correct" of project 3, as a command.

**The import report.** For each part with a `from`, the loader measures the distance of the
loft to the source (as `hs.cad.deviation` for a CAD solid; for a Gomboc element, the distance
to points of the laws between the stations) and writes it in `import_report.json` with the
SHA-256 of each source file. `hs check` says which source files changed since the last build.
A station with a replaced cell is a choice of the user, not an import error: the distance is
measured only between two stations that have no replaced cell, and the report lists each
replaced station with its distance to the source, so that the gate `source_position` of the
mesh does not fail on a change that the user made on purpose.

## 11. Points of the geometry

A position field takes three numbers or the name of a point. A formula can use one coordinate
of a point.

- `<part>.first.le`, `<part>.first.te`, `<part>.first.qc`: the leading edge, the trailing edge
  and the quarter chord of the first station; `last` for the last one; `<part>.at(0.5).le` at
  a place along the span (the `eta` of the core).
- `.x`, `.y`, `.z` give one coordinate: `at_m: [rudder.first.le.x, y_rudder_m, 0.0]`.
- A point is at zero joint angles, in the axes of the file that uses it: inside a piece it is
  in the axes of the piece (before the piece is placed), in the top file it is in body axes
  (after all pieces are placed).
- `first`, `last` and `at(eta)` follow the rows of the table as written. In the reflected copy
  of a mirrored piece they name the reflected station, not the first row of the reversed part
  (section 12).
- A point of a part can place a frame, another part or a propeller. A loop (a part placed by a
  point of itself) is an error.

## 12. Placed pieces and the mirror

A piece is a YAML file with the same keys as the top file except `use` and `body`. It is
written in its own axes: parallel to body axes, with an origin of its own. Each position of the
piece is in these axes: the stations, the frames, the pods and propellers, the origin of an
axes map of a source, a position `{in: ..., at_m: ...}`, and the centre plane of a `symmetric`
foil. In the top file the axes of the file are body axes. The top file places a piece under
`use`:

- `at_m` is the place of the origin of the piece in body axes. `frame` (default `body`) is what
  the word `body` means inside the piece: a part or a frame of the piece that names `body` is
  on that frame.
- Inside a piece a name means a thing of the same piece (and of the same copy). The top file
  names a thing of a piece by its final name.
- With no `mirror`, the names of the piece are used as written. A name that exists already in
  the craft is an error that names both places.
- With `mirror: true`, the piece is made two times. The copy as written gets the suffix `_stbd`
  on each of its frames, servos, shafts, parts and flaps; the reflected copy gets `_port`. The
  piece must be placed on the starboard side (`at_m` with `y > 0`).
- The reflected copy is the mirror image of the placed copy in the centre plane of the craft:
  `y -> -y` of each position in body axes. The section shapes and the twist values do not
  change. The stations of each lifting part are put in the reverse order, so that the upper side
  of the reflected part is the mirror image of the upper side of the written part (with the
  order kept, `c x m` would point to the other side, and a positive twist and a positive flap
  would turn the other way). The `eta` of a flap and the points `first`, `last`, `at(eta)` are
  given for the rows as written; the loader turns them for the reversed part.
- A joint of the reflected copy has the axis `(-ax, ay, -az)`: equal commands give mirror-image
  motions (two rake servos both lift the nose). A joint with `mirror_command: same` has the
  axis `(ax, -ay, az)`: equal commands give the same rotation in body axes (two rudders that
  both turn the craft to port). The hinge line is the mirror image in both cases; only its
  direction differs. This is the sign flag of AVL (`SgnDup`). A flap keeps its sign: a positive
  angle moves the trailing edge toward the lower side on both copies.
- Each copy has its own servos and shafts, and the loader does not tie them. A mirrored piece
  must define the servos and shafts that it uses: a servo of the top file used inside a mirrored
  piece is refused (the two copies would share one servo).

## 13. The loader

A new package `hydrosandbox.craft`, with these units (each one file, tested alone):

- **files**: reads YAML and CSV with the line of each value; follows the includes; merges;
  keeps the origins. The one module that imports the YAML library.
- **formula**: the parser and the evaluation of formulas, the order, the loops.
- **keys**: the table of keys (name, kind, unit, limits, required or not). It checks the merged
  description and writes the JSON Schema.
- **geometry**: stations to sections, the sources, the points, the import report.
- **place**: pieces, the mirror, the names.
- **build**: the merged and checked description to `hs.Vessel`, `hs.ImportReport` and, when the
  key is there, `hs.MeshPlan`.

Public calls:

- `hs.craft.load(path) -> Craft`: `craft.vessel`, `craft.import_report`, `craft.plan` (or
  None), `craft.origin(path_of_a_value)`, `craft.description` (the merged description as plain
  data). `Craft.write()` writes `build/<name of the top file>/`.
- Each object of the core that the loader makes gets `declared_at` = `file:line` of its key, so
  that a later error of the core (a gate, a check of a part) names the line of the YAML file.
- Commands: `hs check <top file>` (load, then the gates of the mesh if there is a plan),
  `hs describe <top file>` with `--merged` and `--overrides`, `hs stations` (section 10),
  `hs schema`. The commands of today that take a project folder also take a top file.

Errors. An error is an `HsError` with `data`: `file`, `line`, `column`, `path` (the key path)
and, where it applies, `nearest` (the nearest valid key or name), `row` and `column_name` for a
table. One pass reports all errors of the text (a wrong key, a wrong kind, a name that does not
exist, a formula that does not parse, a loop); it stops before the geometry is made. An error of
the geometry is reported alone, the first one.

## 14. Tests and when it is done

1. The reference boat written in the new files gives a vessel with the identity of the boat of
   `hs.reference` (its document equal to 9 digits).
2. The merge: an include chain, an override of a value, of a map key and of a list, a `null`, a
   file included two times, a loop of includes, the origin of each value, the list of
   overrides.
3. The checks: a wrong key (with the nearest key and the line), a key typed two times, a wrong
   kind, a missing key, an angle with no unit, all reported in one pass.
4. Formulas: each operator and function against Python; any order; a loop; a division by zero;
   a formula in a CSV cell; a name that does not exist.
5. The mirror: positions, names, the two joint rules (a rake pair and a rudder pair), a flap, a
   name clash.
6. A variant: a second top file with another beam moves the parts that use the value and no
   other.
7. A Gomboc element through the files gives the sections that `vessels/minipoc/define.py` gives
   today for the same part (the elevator of the MiniPOC), and the MiniPOC of `define.py` does not
   change (its identity).
8. A STEP solid through the files gives the part that the binding of the kitefoil gives today
   (one part, test of the slow tier if the cut takes long).
9. `hs check` and `hs describe` on a top file, with the JSON output; `hs schema` gives a schema
   that accepts the reference boat files and refuses a wrong key.
10. A guide "Write a craft" in `docs/` with the reference boat as its example; its commands run
    as a test.

Done for Denis: with the guide, a text editor and the POC source files, he writes the POC (beam
C, and A and B as two small files) and gets a vessel that passes `hs check`, or an error that
names the line. Until project 2 he looks at it with the ParaView export of today.

## 15. Second step of this project (its own plan, after the first)

- IGES and mesh (STL) sources. Measured: the CAD kernel of the environment reads the POC file
  `torpedo_251219.igs` (6 roots, 6 faces, no solid), so an IGES source is a set of faces, not a
  solid: a cut needs the faces sewn or cut one by one. A mesh cut is the cut of triangles by a
  plane. Both give a loop at a station, as the STEP cut does.
- Display-only sources (a hull): listed in the description and given to a viewer, with no model.
- The move of the MiniPOC and of the kitefoil to the new files, and the removal of their
  `define.py`, when the files can say what those scripts do (the trim of a strut foot on a foil
  surface is one operation that the files of step 1 cannot say).

## 16. Left to the builder

The names of the modules inside `hydrosandbox.craft`; the parser of formulas; the rule of the
`shape` spacing; the exact key table beyond the keys of section 9 (it follows the fields of the
constructors of the core); how the commands of today take a top file; the text of the messages
(they follow rule 10 of the simulator design, "errors teach"); where the comment defect of the
YAML library is recorded for project 3.

## 17. Risks and limits

- Formulas have no check of dimensions. A value with a wrong unit gives a wrong craft with no
  message; the house style of names (`_m`, `_kg`) is the only guard.
- An override is silent by decision. The guard is `hs describe --overrides`.
- Indentation carries meaning in YAML. The check of keys catches a slip that makes a wrong key;
  it does not catch a key that lands, valid, in another map.
- Stations, not laws: a part of a Gomboc file is the loft through the sampled stations, not
  the spline of Gomboc. The import report gives the distance.
- The mirror rules (the reversed order, the joint axes) are new here (the core has no mirror
  today; `define.py` of the MiniPOC does it by hand). A wrong default would
  give a servo that turns the wrong way; test 5 and the 3-D check of project 2 are the guards.
- No other project found uses YAML for geometry, units in field names, or formulas as plain
  text in YAML (survey of 2026-11-28, `~/claude-scratch/2026-11-28/studio-recon/`). The choices
  are ours to carry.

## Results (2026-11-28)

The build of this design is on the branch `vessel-file-design`: the package
`hydrosandbox.craft`, the commands `hs check`, `hs build`, `hs describe --merged | --overrides`,
`hs stations`, `hs schema`, and the guide `docs/write-a-craft.md`. This block gives what the build
measured and where it differs from the text above. The text above is the design as approved; it
is not changed.

### The tests of section 14

Each number below is measured. "Pinned" says where a test keeps it.

| # | What | Covered by | Measured value |
|---|---|---|---|
| 1 | The reference boat in the files | `tests/craft/test_build.py::test_the_reference_boat_of_the_files_is_the_reference_boat`; `tests/craft/test_write.py::test_the_mesh_key_of_the_reference_boat_gives_the_reference_plan` | The identity of the vessel of `vessels/reference/reference.yaml` is `d805c2868bf965e9`, the identity of `hs.reference_boat()`, and `hs.compare` gives `[]`: equal in each digit, not to 9 digits. The plan of its `mesh` key has the identity of the plan of `hs new-reference`. Pinned as equality with the Python boat and plan. |
| 2 | The merge | `tests/craft/test_merge.py` (an include chain, the order of three levels, a later file wins, a list replaced whole, `null`, a `null` with nothing to remove, a file included two times, a diamond, a loop of includes, the origins, the overrides); `tests/craft/test_write.py::test_merged_json_and_the_list_of_overrides`; `tests/test_cli.py::test_describe_overrides_lists_both_sides` | Passes; no number. |
| 3 | The checks | `tests/craft/test_keys.py` (a wrong key with the nearest key and the line, a wrong kind, a missing key, an angle with no unit or with two, all errors in one pass, one error for one typo, an indentation slip); `tests/craft/test_files.py::test_a_key_typed_two_times_is_refused_with_its_line` | Passes; no number. |
| 4 | Formulas | `tests/craft/test_formula.py` (each operator and function against Python, any order, a loop, a division by zero, a name that does not exist); `tests/craft/test_build.py::test_a_formula_in_a_table_cell` | Passes; no number. |
| 5 | The mirror | `tests/craft/test_place.py` (`test_the_port_copy_is_the_mirror_image`, `test_equal_rake_commands_lift_both_noses`, `test_antisymmetric_rudders_turn_the_craft_the_same_way`, `test_antisymmetric_on_a_rake_axis_pitches_the_two_copies_in_opposite_directions`, `test_a_positive_twist_and_a_positive_flap_keep_their_sense_on_the_port_copy`, `test_a_name_clash_names_both_places`, and the other tests of the file) | Passes; no number. |
| 6 | A variant | `tests/craft/test_place.py::test_a_variant_moves_only_what_uses_the_value` (`tests/craft/data/twin/twin_narrow.yaml`) | Each station of the four aft parts moves in y by the change of `beam_m / 2`, to 1e-15 m; x and z do not change; the front foil is equal. Pinned with the arithmetic of the test. |
| 7 | A Gomboc element against `define.py` | `tests/craft/test_gomboc_source.py::test_the_elevator_of_the_files_is_the_elevator_of_define_py`, `::test_the_deviation_of_the_elevator_is_that_of_define_py`, `::test_the_front_foil_of_the_files_is_the_front_foil_of_define_py`; `tests/vessels/test_minipoc.py::test_the_saved_project_is_current` | The MiniPOC elevator: 21 sections; leading edge, chord and twist equal to `define.py` (largest difference 0.0, measured by the review; pinned to 1e-12); its distance to the source equal to the stored row (on surface 0.1703 mm, coverage 0.2288 mm, 26985 points; pinned to 1e-15). The MiniPOC front foil with `incidence_deg: 2`: 5 sections, largest leading-edge difference 1.7e-16 m (pinned to 1e-12); its distance equal to the stored row (coverage 0.154 mm, 7593 points; pinned to 1e-12). The MiniPOC project files: byte for byte the same after the code moved into the core (measured with `python -m vessels.minipoc.define` and `git diff --quiet`; in the tests, `hs.compare` of the saved project and of `define.py` gives `[]`). |
| 8 | A STEP solid against the kitefoil binding | `tests/craft/test_step_source.py::test_the_wing_of_the_files_is_the_wing_of_the_binding` (marker `cad_slow`, run by `pixi run test-cad`) | The front wing: 19 sections equal to the stored `vessel.json` (difference 0.0; pinned to 1e-9); its distance equal to the stored row (on surface 0.669 mm, coverage 0.688 mm, 82010 points; pinned to 1e-12). Time of the test: 23.7 s. `hs.craft.load` of the wing: 24.1 s (open 2.2 s, cut 12.5 s, distance 9.4 s). |
| 9 | The commands and the schema | `tests/test_cli.py` (`test_check_of_the_reference_top_file`, `test_build_of_the_reference_top_file`, `test_check_reports_all_text_errors_as_json`, `test_describe_of_a_top_file`, `test_describe_merged`, `test_describe_overrides_lists_both_sides`, the `hs stations` tests, `test_schema_is_valid_json`, `test_mesh_of_a_top_file_writes_the_paraview_files`); `tests/craft/test_keys.py::test_the_schema_accepts_a_valid_file_and_refuses_a_wrong_key` | `hs check` of the reference boat: 0.37 s wall time with the start of pixi (not pinned). |
| 10 | The guide | `tests/test_guide.py` | `docs/write-a-craft.md`: 24 quoted files or parts of files equal to the files on disk; 19 commands in 13 blocks, each run in a copy with its exit code and the lines of output that the guide shows (one block, the STEP cut, has the marker `cad_slow`); 4 error texts; the key reference equal to the text that `scripts/craft_keys.py` makes from the key table. Its example is a small catamaran in `tests/craft/data/guide/` (a symmetric foil from typed stations, two mirrored pieces, an aft unit from the aft `.foil` file of the MiniPOC with a yaw joint and a rake joint, a beam variant), and the reference boat. All gates pass on it. |

Measured time of `hs.craft.load` (after `import hydrosandbox`; not pinned): the reference boat
10 to 11 ms (median 10.2 ms over 20 calls); the twin test craft 11 ms; the MiniPOC elevator
1.0 s (0.86 s of it is the distance to the source); the MiniPOC front foil 0.9 s; the catamaran
of the guide 1.3 s (four parts from a `.foil` file); the kitefoil wing 24.1 s.

### What differs from the design

The examples of sections 9 and 10 above are older than the build: some of their keys changed
(the `axes` map of a `.foil` source is now `at_m`; a part cannot have the name of a key of a
part, such as `shaft`, ruling V12; a shaft named `shaft` stays valid). The guide
`docs/write-a-craft.md` is the reference of the format, and its key reference is made from the
key table of the code.

The rulings of the run, one line each (the ledger has the reasons):

- V0: no review of the plan by Denis before the run; the calls of the plan come back here.
- V1: the `mesh` keys are in the key table from the start; the plan is built in the last build
  task.
- V2: the values typed in a test of the Gomboc code move guard the move, not physics; the main
  check is that the MiniPOC project files stay byte for byte.
- V3: the flap test of the mirror uses a flap range that is not the same from both ends, so that
  the test can fail.
- V4: a table cell with a line break is refused with its file and row.
- V5: the merge has no kind error: a value of another kind replaces the earlier value whole, and
  the key table checks the kind after the merge (section 7 says "an error"; a variant must be
  able to change a position from three numbers to a point).
- V6: two tasks ran in parallel when they shared no file (no effect on the format).
- V7: values are solved on demand, so that a value can read a point; a value name is lowercase
  and the loader checks it.
- V8: one key table holds all keys (also those of `use`, `mirror_command` and a top key `name`),
  the columns of each kind of table, and the names known outside one file.
- V9: a fixed frame has no `rotation` key in this step.
- V10: the editor schema has no required key (one file can be partial); `hs check` checks the
  required keys on the merged craft.
- V11: a `null`, or a key with no value, that has no key of an included file to remove is an
  error.
- V12: a thing cannot have the name of a key of its own entry (no part named `shaft`, `axis`,
  `kind`, `frame`; no frame named `parent`, `at_m`, `joint`).
- V13: reversed by Denis. The ruling put the `at_m` of a frame in body axes. His rule replaces
  it: the `at_m` of a frame as three numbers is relative to its parent frame (as `hs.FrameTree`,
  URDF, MuJoCo); as a point or `{in, at_m}` it is a place in the axes of the file; parts, pods
  and propellers stay in body axes at zero joint angles.
- V14: no ruling has this number.
- V15: the loader calls two public functions of the mesh package
  (`hydrosandbox.mesh.stations.station_frames`, `hydrosandbox.mesh.plan.station_eta`), beyond
  the `hs.*` names of the constraints: one station rule, not a second copy.
- V16: the Gomboc cut refuses a path that has the asked coordinate at two places, and
  `GombocPiece` and `incidence_rad` are validated (checks added to
  `hydrosandbox.importers.gomboc`).
- V17: a mirrored piece on the `_stbd` frame of another mirrored piece puts its port copy on the
  `_port` twin of that frame; a `_port` frame there is refused.
- V18: a Gomboc part has `from: {source, incidence_deg | incidence_rad}`: one turn of each
  station about its quarter-chord point, with the source surface.
- V19: a `.foil` source has `at_m` (the place of the origin of the file), not `axes`; `axes` and
  `origin_m` keep the one meaning of `hs.cad.AxesMap`.
- V20: `hs check` writes nothing; `hs build` writes `build/<stem>/`, with a `.gitignore` in
  `build/`.
- V21: the value of `mirror_command` is `symmetric` (the default) or `antisymmetric` (the approved
  design said `same`). `same` misled: the port axis `(ax, -ay, az)` keeps the rotation in body
  axes only for an axis with no y component; on a rake axis `[0, 1, 0]` it pitches the two
  elevators in opposite directions with no error. The words now say what the axis rule does;
  `same` is refused with the two valid words.
- V22: a value that reads a point (directly or through other values) is in body axes. A formula
  of a piece (a key or a cell) that uses it is refused at its place (`PointValueInPiece`): inside
  a piece, write the point itself (it is then in the axes of the piece). The top file can use
  such a value. Before, the cell of the piece got a place 0.10 m off with no message (final
  review, finding I6).
- V23: the loader also uses `hydrosandbox.cad.binding.RULE_UPPER`, `hydrosandbox.cad.session.UNITS`
  and the helpers `hydrosandbox._checks.refused` and `hydrosandbox._site.caller_site`, beyond the
  `hs.*` names of the constraints (as V15): one source of these words and of the error form.
- V24: no second fix wave after the final review. Two small faults stayed at the merge; see
  "Known faults" (fixed after it).

Keys and commands that the build has and the text above does not have: the top key `name`;
`mirror_command` in the key table of a joint, with the values `symmetric` and `antisymmetric`
(section 12 says `same`); `incidence_deg | incidence_rad` under `from`; the
`at_m` of a `.foil` source; `mesh.parts.<final name>` (the fields of `hs.PartPlan` that replace
the counts); the command `hs build`. Other differences: a piece cannot hold `name` and `mesh`
either; a value of a piece cannot read a point; `import_report.json` is written only when a part
reads a source file (section 6 says always); a STEP foil cannot be `symmetric`; `hs build` takes
only a top file.

### Limits and what waits for Denis

The limits, said plainly (the guide has them in its section 14):

- No check of physical dimensions in formulas: `beam_m + mass_kg` is not refused.
- An override is silent; `hs describe <top> --overrides` shows each one.
- Indentation carries meaning; a key that lands, valid, in another map is not found.
- The names that are refused: capital letters, the names of formula functions and of `pi`, a
  thing with the name of a key of its own entry, a value with the name of a thing, `body`.
- An element of a `.foil` file with a twist law is refused (each `.foil` file of the POC and of
  the MiniPOC has twist laws that are 0); a Gomboc part takes one section of its source.
- A fixed frame has no rotation.
- IGES files, mesh (STL) files and a hull are not read yet.

Decisions that Denis has not seen. Each line says what changes if he disagrees.

- V5: a value of another kind replaces the earlier one on merge. If not: a kind error in the
  merge, and a variant cannot change a position from three numbers to a point.
- V9: a fixed frame has no rotation. If not: a `rotation` key and its mirror rule.
- V10: the editor schema has no required rule. If not: required rules in the schema, and the
  schema refuses each variant file.
- V11: a `null` with nothing to remove is an error. If not: such a `null` is ignored with no
  message.
- V12: the names that are refused (a key of its own entry, capitals, formula words, a value with
  the name of a thing). If not: a name list per map, and a slipped block gives more errors.
- V17: a mirrored piece on a `_stbd` frame puts its port copy on the `_port` twin. If not: both
  copies on the starboard frame, or an error.
- V18: the keys `incidence_deg | incidence_rad` under `from`. If not: a twist cell on each row,
  and the part loses its distance to the source.
- V19: `at_m` of a `.foil` source. If not: one key name for two meanings (`axes.origin_m`).
- V20: `hs check` writes nothing and `hs build` writes. If not: `hs check` writes the build
  folder again.
- V21: the words `symmetric` and `antisymmetric` of `mirror_command`. If not: other words, or
  `same` with its trap on a y axis.
- V22: a value that reads a point is refused in a formula of a piece. If not: such a value is
  allowed in a piece and the loader must convert it to the axes of the piece.

Known faults at the end of the run (the re-review of the last fixes found them). Neither made
a wrong craft. The first two are fixed (2026-11-28, after the merge), each with a test.

- Fixed: a servo and a part with one name in one piece gave the true error and one false line
  more ("placed by the `use` entries `aft` and `aft` ... copy the file").
- Fixed: a table of a `.foil` part with a right header and no rows gave a Python traceback
  (`IndexError`). It now gives the error of the core at the part ("0 section(s), give 2 or
  more"), as a table of typed stations does.
- Open, smaller: a wrong date in a YAML file gets a hint about tags; a value of a piece that reads a
  point of its own piece gets one error line more at each cell that uses it; on a symmetric foil
  a station error counts the sections over the whole foil; a cell of one piece that reads a part
  of another piece is refused with the words "no foil or strut has the name".

The whole default tier on the final tree (one run): 2325 passed, 1 skipped; lint and type check
clean. The validation tier did not run: no solver file changed and the MiniPOC project files are
byte for byte the same.

The second step of this project (section 15) waits: IGES and mesh sources, a hull for display,
and the move of the MiniPOC and of the kitefoil to the files.
