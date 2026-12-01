# Write a craft in text files

You write a craft in YAML and CSV files with a text editor. `hs check` loads the files and makes
the vessel of the simulator (`hs.Vessel`), or it gives each error with its file and its line.
`hs build` writes the vessel, and `hs mesh` writes the mesh for ParaView. To check the built
craft against a CAD model of it, `hs references` lists the reference files, `hs distance`
measures the parts against them, `hs pose` moves the joints, and `hs export rhino` writes the
built craft as a Rhino file (sections 11 to 13). `hs studio` shows the built craft in a page of
your browser (section 14).

This guide shows how, with real files of the repository. A test (`tests/test_guide.py`) keeps
each example true:

- A block under `File` is the whole file; a block under `Part of` is a part of the file.
- A block under `Run in a copy of` runs in a copy of that folder. A line that starts with `$` is
  a command. The lines after it are lines of its output (`...` is a part that is not shown). The
  test runs each command and compares its exit code and these lines.
- In an error message, the path of the file is in full. Here it is short.

In the repository, type `pixi run hs` for `hs`. The axes are the body axes: +x forward,
+y starboard, +z down. The units are SI. Each field has its unit in its name (`mass_kg`,
`chord_m`, `limits_deg`).

Contents:

1. [The smallest craft](#1-the-smallest-craft)
2. [The folder of a craft](#2-the-folder-of-a-craft)
3. [Values and formulas](#3-values-and-formulas)
4. [A foil from typed stations](#4-a-foil-from-typed-stations)
5. [Frames, joints and servos](#5-frames-joints-and-servos)
6. [A piece and the mirror](#6-a-piece-and-the-mirror)
7. [A part from a Gomboc file](#7-a-part-from-a-gomboc-file)
8. [A part from a STEP file](#8-a-part-from-a-step-file)
9. [A variant](#9-a-variant)
10. [The build folder, the mesh and ParaView](#10-the-build-folder-the-mesh-and-paraview)
11. [A reference to measure against](#11-a-reference-to-measure-against)
12. [Move the joints](#12-move-the-joints)
13. [See the built craft in Rhino](#13-see-the-built-craft-in-rhino)
14. [See the craft in the studio](#14-see-the-craft-in-the-studio)
15. [The editor](#15-the-editor)
16. [Read an error](#16-read-an-error)
17. [Reference: all keys and columns](#17-reference-all-keys-and-columns)
18. [Limits](#18-limits)

## 1. The smallest craft

A craft needs a header, a body and at least one part. This craft has one foil.

File `tests/craft/data/guide/smallest.yaml`:

```yaml
# The smallest craft: a body and one foil. Body axes: +x forward, +y starboard, +z down.
header:
  format: 1

body:
  mass_kg: 20
  cg_m: [0.0, 0.0, 0.0]
  gyration_m: [0.3, 0.5, 0.5]

parts:
  wing:
    kind: foil
    stations: wing.stations.csv
```

The foil is a table of stations, one row for each station, from port to starboard.

File `tests/craft/data/guide/wing.stations.csv`:

```csv
le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section
0.0,-0.4,0.5,0.10,0,naca:4412
0.02,0.0,0.5,0.14,0,naca:4412
0.0,0.4,0.5,0.10,0,naca:4412
```

Check the craft:

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs check smallest.yaml
vessel smallest (ee2a9d296856cd8f)
...
no mesh key: the mesh gates did not run
```

The first line gives the name of the vessel and its identity (a hash of the whole vessel). A
second line says if a source file changed since the last `hs build` (section 10), or that there
is no earlier build. The craft has
no `mesh` key, so the gates of the mesh did not run.

The exit code of each command is 0 when all is good, 1 when a gate of the mesh fails, and 2 for
an error in the files. `hs distance`, `hs pose` and `hs export rhino` give 0 when a gate fails:
they name the gate, and `hs check` is the gate. Add `--json` to get one JSON document in place
of the text.

## 2. The folder of a craft

A craft is a folder. For the POC, it can be:

```text
poc/
  poc.yaml                 the top file: values, body, frames, parts, which pieces and where
  poc_a.yaml               a variant: includes poc.yaml and changes values
  poc_b.yaml               another variant
  front_strut.yaml         a piece (placed as a mirrored pair)
  aft.yaml                 a piece (placed as a mirrored pair)
  front_foil.stations.csv  a table of stations
  rudder.stations.csv
  elevator.stations.csv
  sources/                 the files of other tools (.foil, .step); the loader never writes here
  build/poc/               what hs build writes for poc.yaml; do not edit
  build/poc_a/             the same for poc_a.yaml
```

- The top file is the file that you give to a command. Its axes are the body axes.
- A piece is a YAML file that the top file places in the craft (section 6).
- A table is a CSV file. The first line holds the names of the columns.
- A path in a file is relative to the folder of the file that holds the path.

Each YAML file starts with a header: `format` is the version of the format (1), and `includes`
(optional) lists the files that this file includes.

Part of `tests/craft/data/guide/cat_narrow.yaml`:

```yaml
header:
  format: 1
  includes: [cat.yaml]
```

The files of `includes` are read first, in the order of the list, and then the file itself. A
later file wins: maps merge key by key, and a number, a text or a list replaces the earlier one.
Section 9 shows a variant.

The top keys of a file are `name` (the name of the vessel; the default is the name of the top
file without `.yaml`), `values`, `axes`, `sources`, `body`, `servos`, `shafts`, `frames`, `parts`,
`use`, `mesh` and `references`. Section 16 gives each key. A key that the format does not have is
an error, with the nearest key. Each thing with a name (a value, a frame, a servo, a part...) is a
key of its map, so a later file can change one of them.

The example of this guide is a small catamaran: a front foil on two struts, and an aft unit under
each hull (a rudder with an elevator). Its files are in `tests/craft/data/guide/`. It is not a
real craft. Its aft units come from the aft `.foil` file of the MiniPOC.

## 3. Values and formulas

`values` holds named numbers. A value can be a formula of other values.

Part of `tests/craft/data/guide/cat.yaml`:

```yaml
values:
  beam_m: 0.94                        # between the centrelines of the two hulls
  y_foil_m: beam_m / 2 - 0.098        # the front struts are inboard of the hull centrelines
  y_rudder_m: beam_m / 2 - 0.088459   # the same for the rudders
  x_foil_m: 0.02                      # the leading edge of the front foil
  z_foil_m: 0.40
  x_rudder_m: -0.765                  # the origin of the aft piece and of its .foil file
  z_rudder_m: 0.069
```

You write the formula one time. Each place that uses `y_rudder_m` gets the same number. When
`beam_m` changes, all that uses it moves.

- A name is lowercase: a letter `a` to `z`, then letters, digits and `_`. End the name with its
  unit (`_m`, `_kg`, `_deg`): the loader does not check it, but it helps you.
- A formula has numbers, names of values, `+ - * /`, `**` (the power), a minus sign,
  parentheses, the functions `sin cos tan asin acos atan atan2 sqrt abs min max`, `rad(x)`
  (degrees to radians), `deg(x)` (radians to degrees) and the constant `pi`. It has no condition
  and no loop.
- The values can be in any order. A loop (`a: b`, `b: a`) is an error that names the chain.
- Each number of a file can be a formula: in a list (`at_m: [x_foil_m, y_foil_m, 0.0]`), and in
  a cell of a table.
- A formula can read one coordinate of a point of a part: `rudder_stbd.last.le.z` (section 5
  gives the points). A value of a piece cannot read a point. A value that reads a point (also
  through other values) is in body axes: the top file can use it, a piece cannot (section 6).
- The loader does not check the units: `beam_m + mass_kg` is not an error (section 18).

A table cell with a formula: the front foil is at `x_foil_m` and `z_foil_m`, and it has a
station where each front strut meets it, at `y_foil_m`.

File `tests/craft/data/guide/front_foil.stations.csv`:

```csv
le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section
x_foil_m,0.0,z_foil_m,0.12,0,naca:4412
x_foil_m - 0.005,y_foil_m,z_foil_m,0.095,0,naca:4412
x_foil_m - 0.01,0.53,z_foil_m,0.08,0,naca:4412
```

## 4. A foil from typed stations

A foil or a strut is a table of stations. Each row is one station: a section of the part. The
columns:

| Column | What it is |
|---|---|
| `le_x_m`, `le_y_m`, `le_z_m` | The leading edge, in the axes of the file (body axes in the top file), at zero joint angles. |
| `chord_m` | The chord. |
| `twist_deg` or `twist_rad` | The twist (optional; the default is 0). |
| `section` | The section: `naca:4412` (a NACA four-digit section), or the path of a `.dat` file, relative to the folder of the table. |

**The order of the rows sets the upper side.** The rows go along the span. The upper side of
the part is `c x m`: `c` is the chord direction (from the leading edge to the trailing edge) and
`m` is the direction to the next station. So:

- A foil listed from port to starboard has its upper side up.
- A strut listed from the top to the foot has its upper side to starboard.

The key `upper` (`up`, `down`, `port` or `starboard`) says the side that you want. The default of
a foil is `up`. A strut has no default: with no `upper`, it takes the side that its rows give.
When the rows give another side, the loader refuses the
part and tells you to reverse the rows (section 16). The loader never changes the order of the
rows.

**The twist.** A positive twist turns the trailing edge toward the lower side. On a foil with its
upper side up, a positive twist is nose up.

**A symmetric foil.** With `symmetric: true`, the table gives only the stations with `y >= 0`,
from the centre plane outward. The loader adds the mirror image of the stations, so that the part
is one foil from port to starboard. A first row at `y = 0` is one station. The front foil of the
catamaran is symmetric:

Part of `tests/craft/data/guide/cat.yaml`:

```yaml
parts:
  front_foil:
    kind: foil
    symmetric: true                   # the table gives y >= 0; the part runs port to starboard
    stations: front_foil.stations.csv
    flaps:
      front_flap_port: {servo: front_flap_port, hinge_x_over_c: 0.75, eta: [0.0, 0.5]}
      front_flap_stbd: {servo: front_flap_stbd, hinge_x_over_c: 0.75, eta: [0.5, 1.0]}
```

**Flaps.** A flap has a servo, a hinge (a fraction of the chord) and `eta`. `eta` is the part
of the part that the flap covers: a fraction of the length along the leading edges, from 0 (the
first station) to 1 (the last station). The default is `[0, 1]`. On a symmetric foil, `eta` goes
over the whole foil, from port to starboard: `[0.0, 0.5]` is the port half. This is not the
measure of the points of the foil (section 5). A positive flap angle turns the trailing edge
toward the lower side.

The reference boat (`vessels/reference/reference.yaml`) is another full example of typed
stations: the reference T-foil craft of the tests, with the numbers of `hs.reference_boat()`.

## 5. Frames, joints and servos

A servo turns a joint or a flap. A shaft turns a propeller.

Part of `tests/craft/data/guide/aft.yaml`:

```yaml
servos:
  yaw: {time_constant_s: 0.05, limits_deg: [-20, 20]}
  rake: {time_constant_s: 0.05, limits_deg: [-4, 6]}
```

A frame moves the parts on it. A frame with a `joint` turns about the axis of the joint; the servo
of the joint gives the angle. A frame with no `joint` is fixed. Each frame has a `parent` (the
default is `body`). A part names its frame with `frame` (the default is `body`).

**Parts are in body axes at zero joint angles.** You write each part where it is when all joint
angles are 0. You write it in the axes of its file. In the top file, these are the body axes. In
a piece, these are the axes of the piece, which are parallel to the body axes. The frame moves the
part; it does not place it. When you move the origin of a frame, its parts do not move: only the
pivot moves.

**The `at_m` of a frame** is its origin, the pivot of its joint. It has three forms:

- Three numbers: from the origin of the parent frame, as `hs.FrameTree`, URDF and MuJoCo do.
  Under `body`, from the origin of the file (in a piece: the origin of the piece).
- A point of a part, as `rudder.first.qc`: that place.
- `{in: <axes map>, at_m: [x, y, z]}`: a place in the axes of a source (section 8).

The points of a lifting part (a foil or a strut) are `<part>.first`, `<part>.last` or
`<part>.at(eta)`, then `.le` (the leading edge), `.te` (the trailing edge) or `.qc` (the
quarter-chord point). `first` is the first row of the table, `last` the last row, and `at(0.5)`
the place at half the length along the leading edges of the rows. A formula reads one coordinate
with `.x`, `.y` or `.z`. `first`, `last`, `at()` and the `eta` of a flap name the rows as written.

On a symmetric foil, the points and the flaps have two measures:

- `first`, `last` and `at()` name the rows of the table: the starboard half. `first` is the
  centre station, and `at(0.25)` is a quarter of the half span, on the starboard side.
- The `eta` of a flap goes over the whole foil, from port to starboard (section 4).

For a foil from y = -0.5 to 0.5: `at(0.25).le` is at y = +0.125, and the flap
`eta: [0.0, 0.25]` covers y = -0.5 to -0.25.

On the port copy of a mirrored piece (section 6), the points and the `eta` of a flap name the
mirror-image place.

The aft unit of the catamaran has a yaw joint and a rake joint:

Part of `tests/craft/data/guide/aft.yaml`:

```yaml
frames:
  yaw:                                # the yaw servo turns the unit about +z
    at_m: rudder.first.qc             # a point: the quarter chord of the top of the rudder
    joint: {axis: [0, 0, 1], servo: yaw, mirror_command: antisymmetric}  # both rudders turn one way
  rake:                               # the rake servo turns the unit about +y
    parent: yaw
    at_m: [0.0, 0.0, 0.05]            # three numbers: from the yaw pivot, 5 cm down
    joint: {axis: [0, 1, 0], servo: rake}                       # both noses go up
```

A side view of the aft unit, at zero angles:

```text
          +x forward <----.
                          |
                          v +z down

        Y = yaw pivot: rudder.first.qc (a point: a place in the axes of the file)
   ----*----  the top station of the rudder (row 1 of rudder.stations.csv)
       |  0.05 m
       *      R = rake pivot: at_m [0.0, 0.0, 0.05] (three numbers: from Y, its parent)
       |
       |      the rudder and the elevator are on the frame rake
       |
  =====+=====  the elevator
```

The yaw frame turns the rake frame and all that is on it. The joint angle is positive by the
right-hand rule about the axis. A positive rake (about +y) lifts the nose of the elevator.

`hs describe` shows the frames that the loader made, with the final names (section 6):

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs describe cat.yaml
...
frames:
  body
    yaw_stbd: revolute at (-0.766815, 0.381541, 0.069) m, axis (0, 0, 1), angle yaw_stbd.angle
      rake_stbd: revolute at (0, 0, 0.05) m, axis (0, 1, 0), angle rake_stbd.angle
    yaw_port: revolute at (-0.766815, -0.381541, 0.069) m, axis (0, -0, 1), angle yaw_port.angle
      rake_port: revolute at (0, -0, 0.05) m, axis (-0, 1, -0), angle rake_port.angle
...
```

The place of a revolute frame is from its parent: `rake_stbd` is 0.05 m below `yaw_stbd`.
`hs pose` moves the joints and prints where the frames and the parts go (section 12).

## 6. A piece and the mirror

A piece is a YAML file that the top file places in the craft, under `use`. The POC has a front
strut and an aft unit on each side: you write each one one time, and the loader makes the port
copy.

Part of `tests/craft/data/guide/cat.yaml`:

```yaml
use:
  front_strut:                        # front_strut_stbd and front_strut_port
    file: front_strut.yaml
    at_m: [x_foil_m, y_foil_m, 0.0]
    mirror: true
  aft:                                # rudder_stbd, elevator_stbd, ... and the _port copies
    file: aft.yaml
    at_m: [x_rudder_m, y_rudder_m, z_rudder_m]
    mirror: true
```

File `tests/craft/data/guide/front_strut.yaml`:

```yaml
# A front strut: a piece. cat.yaml places it as a mirrored pair. The origin of the piece is
# the top of the leading edge of the strut. The axes are parallel to body axes.
header:
  format: 1

parts:
  front_strut:                        # from the top to the foot, on the front foil
    kind: strut
    stations: front_strut.stations.csv
```

File `tests/craft/data/guide/front_strut.stations.csv`:

```csv
le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section
0.0,0.0,0.05,0.09,0,naca:0012
0.0,0.0,z_foil_m,0.09,0,naca:0012
```

**The axes of a piece.** A piece is written in its own axes: parallel to the body axes, with an
origin of its own. `use.<name>.at_m` is the place of that origin in body axes. Each position of
the piece (the stations, the frames, the points, the `at_m` of a source) is in the axes of the
piece. A piece can use the values of the top file (`z_foil_m` above), and it can have values of
its own: the values are one map for the whole craft, and a value of the top file wins.

**A value that reads a point is for the top file.** A value that reads a point, directly or
through other values (`z_foot_m: rudder_stbd.last.le.z`), is in body axes. The top file can use
it. A formula of a piece (a key or a cell) cannot: the loader refuses it at the place of the
formula (`PointValueInPiece`). In a piece, write the point itself, as `rudder.last.le.z`: it is
then in the axes of the piece.

**The keys of `use`:** `file`, `at_m`, `frame` (what `body` means inside the piece: the frame
that carries it; the default is `body`) and `mirror`. A piece has the keys of a top file, except
`use`, `body`, `name` and `mesh`. The loader computes the `at_m` of each piece, also of a piece
with no part and no frame: an `at_m` that it cannot compute (a division by zero, the square root
of a negative number) stops the load.

**The tab of a piece.** In the studio, a piece can open in a tab of its own, with the names and
the places that its file writes (section 14).

**The names.** Inside a piece, a name means a thing of the same piece. With no `mirror`, the
names of the piece stay as they are. With `mirror: true`, the loader makes the piece two times:

- The copy as written adds `_stbd` to the name of each of its frames, servos, shafts and parts:
  `rudder_stbd`, `rake_stbd`. Place the piece on the starboard side (`at_m` with `y > 0`). No
  point of this copy can be at `y <= 0`.
- The reflected copy adds `_port`. It is the mirror image of the starboard copy in the centre
  plane of the craft (`y` becomes `-y`). The section shapes and the twist do not change. The
  stations of each part go in the reverse order, so that the upper side is the mirror image too.
- The top file names a thing of a piece by its final name: `rudder_stbd.last.le.z`.

**The joints of the port copy.** The key `mirror_command` of a joint sets the axis of the port
joint. The starboard axis is `(ax, ay, az)`. In both cases the hinge line of the port joint is
the mirror image of the starboard one; only its direction differs.

- `symmetric` (the default; you can write it): the port axis is `(-ax, ay, -az)`. Equal commands
  give mirror-image motions. Two rake joints (axis y) both lift the nose. Two rudders (axis z)
  turn in opposite directions: both toe in, or both toe out.
- `antisymmetric`: the port axis is `(ax, -ay, az)`. Equal commands give the opposite of the
  mirror image. Two rudders (axis z) both turn the craft the same way. Do not use it for a rake
  or an elevator joint (axis y): the two elevators would pitch in opposite directions.

In the aft unit, the rake joint has no `mirror_command` (symmetric), and the yaw joint has
`mirror_command: antisymmetric`.

A flap keeps its sign on the two copies: a positive angle turns the trailing edge toward the
lower side.

**Servos and shafts.** Each copy has its own servos and shafts (`yaw_stbd`, `yaw_port`). A
mirrored piece must have the servos and the shafts that it uses: it cannot use a servo of the top
file (the two copies would have one servo).

**The port twin of a frame.** A mirrored piece can be placed on a frame of another mirrored
piece: `frame: rake_stbd` in its `use` entry. Then its starboard copy is on `rake_stbd` and its
port copy on the twin `rake_port`. A `_port` frame there is an error. A frame that is not of a
mirrored piece carries the two copies.

**The mass of a rudder.** A part of the kind `point_mass` is a mass at a point, on a frame. It
has no inertia of its own. The total mass of the craft is the body plus the point masses. This
piece is the aft unit with a point mass on the frame of the rudder, so the mass moves with the
rudder. The mirror gives `rudder_mass_stbd` and `rudder_mass_port`.

File `tests/craft/data/guide/aft_mass.yaml`:

```yaml
# The aft unit with a point mass on the rudder: a piece. cat_mass.yaml places it as a mirrored
# pair, so the point mass is rudder_mass_stbd and rudder_mass_port.
header:
  format: 1
  includes: [aft.yaml]

parts:
  rudder_mass:                        # a sample value: a servo and its arm on the rudder
    kind: point_mass
    frame: rake                       # the frame of the rudder: it moves with the rudder
    mass_kg: 0.4
    position_m: rudder.at(0.5).te     # half way down the rudder, at its trailing edge
```

A variant of the catamaran (section 9) uses this piece and adds a height radar. Here the mass of
the body was the mass of the whole craft. When this is so, take each point mass out of the body:

File `tests/craft/data/guide/cat_mass.yaml`:

```yaml
# The catamaran with a point mass on each rudder and a height radar on the body. The numbers are
# sample values of the guide.
header:
  format: 1
  includes: [cat.yaml]

body:
  # 71.1 kg is the mass of the whole craft; each rudder mass comes out of the body
  mass_kg: 71.1 - 2 * 0.4

use:
  aft: {file: aft_mass.yaml}          # rudder_mass_stbd and rudder_mass_port

parts:
  radar:
    kind: radar
    position_m: [0.9, 0.0, -0.07]     # at the bow, on the body; the beam goes down (the default)
```

## 7. A part from a Gomboc file

A part can get its stations from a Gomboc `.foil` file. You choose the places of the stations;
the loader reads the chord, the twist, the section and the position at each place from the
laws of the file.

**Declare the source.** In the file that holds the part:

Part of `tests/craft/data/guide/aft.yaml`:

```yaml
sources:
  aft:                                # in your craft: file: sources/aft.foil
    file: ../../../../vessels/minipoc/assets/aft_251017_v5_5cm.foil
```

Here the source is the aft file of the MiniPOC in the repository. In your craft, put the file in
`sources/` and write `file: sources/aft.foil`.

- The loader turns the content of the `.foil` file to body axes: in the file, `y` is to port and
  `z` is up. You do not give the axes.
- `at_m` of the source is the place of the origin of the `.foil` file, in the axes of the file
  that declares the source. It moves the whole `.foil` file. The default is the origin. Here the
  origin of the `.foil` file is the origin of the piece, and `use.aft.at_m` places the piece.

**Place a `.foil` file from Gomboc positions.** The positions file of a Gomboc project gives the
origin of each foil file in the root frame of Gomboc (x forward, z up). Make two values: your
reference x (`x_ref_lcb_m`) and your datum z (`z_datum_m`), the Gomboc x and z of the body origin.
The MiniPOC elevator in the files places its file so:

Part of `tests/craft/data/minipoc_elevator/elevator.yaml`:

```yaml
values:
  x_ref_lcb_m: 0.85                 # positions.json xRefLCB: body x = Gomboc x - xRefLCB
  z_datum_m: 0.135                  # body z = 0.135 - Gomboc z (define.py GOMBOC_Z_DATUM_M)

sources:
  aft:                              # the origin of the file: XRud, YRud, ZRud of positions.json
    file: ../../../../vessels/minipoc/assets/aft_251017_v5_5cm.foil
    at_m: [0.084641 - x_ref_lcb_m, 0.381541, z_datum_m - 0.066301]
```

- x: the Gomboc x less your reference x (`XRud - xRefLCB`). Gomboc x is forward, as body x.
- y: `at_m` is in body axes, so its y is to starboard. The loader turns only the content of the
  file, not `at_m`. The MiniPOC positions give `YRud`, the distance of the aft unit from the
  centre plane, and the starboard unit is at `+YRud`. The front foil of the MiniPOC
  (`tests/craft/data/minipoc_front_foil/front_foil.yaml`) has a y that puts the inboard edge of
  `WingIBStbd` on the centre plane. Check the result with a point (`elevator_stbd.first.le`) or
  with `hs describe`.
- z: your datum less the Gomboc z (`z_datum_m - ZRud`). Gomboc z is up and body z is down.

**The part.** It names the source with `from` and a table with `stations`. The table can use
the elements of the file that you choose: the rudder uses `AftStrut`, the elevator uses
`AftElevatorPort` and `AftElevatorStbd`.

Part of `tests/craft/data/guide/aft.yaml`:

```yaml
parts:
  rudder:                             # from the top to the foot: element AftStrut
    kind: strut
    frame: rake
    upper: starboard                  # the side that the order of the rows gives
    from: {source: aft}
    stations: rudder.stations.csv
  elevator:                           # from port to starboard: its upper side is up
    kind: foil
    frame: rake
    from: {source: aft}
    stations: elevator.stations.csv
```

**The first table.** `hs stations` writes the first table of a part. Give the final name of the
part, the number of stations on each element (`--count`) and the spacing. The spacing is
`uniform`, `cosine` (closer at the two ends) or `shape` (closer where the chord or the path bends
more). A file with more than one element needs `--elements`, in the order of the span. For a
foil, that is from port to starboard: the other order gives the upper side down, and the loader
refuses it and tells you to reverse the rows. With no `--elements`, the error gives the names of
the elements. `hs stations` never replaces a file.

Run in a copy of `tests/craft/data/guide/`, without `rudder.stations.csv`:

```console
$ hs stations cat.yaml rudder_stbd --count 5 --spacing cosine  # exit 2
aft.yaml:9: sources.aft.file: the source file has 3 element names: AftStrut, AftElevatorStbd, AftElevatorPort (the mirror of AftElevatorStbd). Give the elements of the part with --elements <name>,<name>, in the order of the span.
$ hs stations cat.yaml rudder_stbd --count 5 --spacing cosine --elements AftStrut
rudder.stations.csv
```

The command writes `rudder.stations.csv`:

```csv
element,t
AftStrut,0
AftStrut,0.146447
AftStrut,0.5
AftStrut,0.853553
AftStrut,1
```

The two copies of a mirrored part have one table: `rudder_stbd` and `rudder_port` both read
`rudder.stations.csv`.

Two or more parts from a source can have no table yet: `hs stations` writes the table of each
part, one command for each. Each other error of the files stops the command, with its line.
For the rudder and the elevator:

Run in a copy of `tests/craft/data/guide/`, without `rudder.stations.csv`, `elevator.stations.csv`:

```console
$ hs stations cat.yaml rudder_stbd --count 5 --spacing cosine --elements AftStrut
rudder.stations.csv
$ hs stations cat.yaml elevator_stbd --count 9 --spacing cosine --elements AftElevatorPort,AftElevatorStbd
elevator.stations.csv
```

`AftElevatorPort` is the reflection of `AftElevatorStbd` that the `.foil` file declares.
`--count` is the number of stations on each element, and the station where two elements meet is
listed one time: here 2 x 9 - 1 = 17 rows.

**The columns of the table.** `element` names an element of the file. One more column gives the
place on the element:

- `t`: the place along the laws of the element, from 0 to 1.
- `at_y_m` or `at_z_m`: the place where the path of the element has this coordinate, in the axes
  of the file that holds the part. A coordinate that the path has at two places is an error.

The rows go in the order of the span, and they set the upper side as in section 4. A part can use
more than one element. Where two elements meet, write the station one time.

The first table is a start: edit it as you need. For the elevator of the catamaran, the table of
`hs stations` was replaced by hand with 21 rows placed by `at_y_m`. They go from the port tip to
the starboard tip on two elements, closer at the tips and at the joint:

File `tests/craft/data/guide/elevator.stations.csv`:

```csv
element,at_y_m
AftElevatorPort,-0.1442
AftElevatorPort,-0.13969
AftElevatorPort,-0.13519
AftElevatorPort,-0.13068
AftElevatorPort,-0.12618
AftElevatorPort,-0.10815
AftElevatorPort,-0.0721
AftElevatorPort,-0.03605
AftElevatorPort,-0.01803
AftElevatorPort,-0.00901
AftElevatorPort,0.0
AftElevatorStbd,0.00901
AftElevatorStbd,0.01803
AftElevatorStbd,0.03605
AftElevatorStbd,0.0721
AftElevatorStbd,0.10815
AftElevatorStbd,0.12618
AftElevatorStbd,0.13068
AftElevatorStbd,0.13519
AftElevatorStbd,0.13969
AftElevatorStbd,0.1442
```

**Replace a value of the source.** The optional columns `chord_m`, `twist_deg` (or `twist_rad`)
and `section` replace the value of the source in their row. An empty cell keeps the value of the
source. A changed chord or twist keeps the quarter-chord point of the source: the leading edge
moves. Here the top station of the rudder gets a chord of 0.10 m in place of 0.093 m:

File `tests/craft/data/guide/rudder.stations.csv`:

```csv
element,t,chord_m
AftStrut,0,0.10
AftStrut,0.146447,
AftStrut,0.5,
AftStrut,0.853553,
AftStrut,1,
```

**The incidence.** `from: {source: front, incidence_deg: 2}` turns each station of the part
nose up about its quarter-chord point, and the source surface with it. It is not a replaced cell:
the distance to the source stays. The front foil of the MiniPOC in the files:

Part of `tests/craft/data/minipoc_front_foil/front_foil.yaml`:

```yaml
parts:
  front_foil:                       # the rows: y >= 0, from the centre plane to the tip
    kind: foil
    symmetric: true
    from: {source: front, incidence_deg: 2}
    stations: front_foil.stations.csv
```

**The distance to the source.** The part is the straight loft through its stations, not the
spline of Gomboc. The loader measures the distance from the loft to the surface of the source,
between the stations. A row with a replaced cell is your choice, not an error of the import: the
segments next to it are not in the distance, and the import report lists the row.

The gate `source_position` runs only with a `mesh` key (section 10). Its value is the distance
divided by the mean chord, and it fails above 0.01 (1 % of the mean chord). The message of the
gate speaks of the position, the axes and the unit of the import. In a craft of files, the usual
cause is too few stations: add stations where the chord or the path bends.

Read the distance in three places: the `source_position` rows of `hs check`, the import report of
`hs describe`, and `build/<name>/import_report.json` after `hs build`.

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs check cat.yaml
vessel cat (65632fcb2595aadb)
...
source_position       rudder_stbd       pass    0.003283   <= 0.01 x mean chord (0.709 mm); part id of the report is current
...
source_position       elevator_stbd     pass    0.004616   <= 0.01 x mean chord (0.495 mm); part id of the report is current
...
all gates passed
$ hs describe cat.yaml
...
notes (2):
  rudder_stbd, row 1 (line 2 of its table): chord_m replaced, a choice of the user; the leading edge is 1.735 mm from the source, chord +6.940 mm, twist +0 degrees. The segments next to this row are not in the distance to the source.
...
distance to the source (uncovered: source points outside the end sections, not judged):
  part           on_surface_mm  coverage_mm  limit_mm  uncovered_mm
  rudder_stbd    0.233          0.189        0.709     0
  elevator_stbd  0.17           0.229        0.495     0
...
```

Two limits: an element with a twist law in the `.foil` file is refused, and the rows of a part
take one section of the source (section 18).

## 8. A part from a STEP file

A part can be cut from a solid of a STEP file. The loader cuts the solid at each station and
measures the distance of the loft to the faces of the solid.

**The axes of the file.** A STEP file has its own axes and unit. An axes map says which axis of
the file points forward, to starboard and down, and which point of the file is the origin
(`origin_m`, in metres). Each axes map of a file is checked, also a map that nothing uses: a map
that is a mirror image is an error. The source gives the unit and the axes:

Part of `tests/craft/data/kitefoil_wing/wing.yaml`:

```yaml
axes:
  kitefoil_cad:                     # the file: x aft, z up; the craft is symmetric about the
    forward: -x                     # plane y = 88 mm of the file (define.py AXES)
    starboard: +y
    down: -z
    origin_m: [0.0, 0.088, 0.0]     # the CAD point that is the body origin, in metres

sources:
  kitefoil:
    file: ../../../../vessels/kitefoil/assets/V05_final_view_003_clean2.STEP
    unit: mm
    axes: kitefoil_cad
```

**Find the solid.** `hs cad solids` prints one row for each solid of the file, in body axes and
in metres. Give the same axes: `--axes` names the axes of the file that are body x, y and z, and
`--origin` is the origin point in the unit of the file.

Run in a copy of `tests/craft/data/kitefoil_wing/`:

```console
$ hs cad solids ../../../../vessels/kitefoil/assets/V05_final_view_003_clean2.STEP --unit mm --axes -x,+y,-z --origin 0,88,0
solid  box min (m)                   box max (m)                   extent (m)                    volume (m3)  faces
    0  (-0.0552, -0.3170, 0.0015)    (0.0652, 0.3170, 0.0423)      (0.1204, 0.6339, 0.0407)       3.9339e-04    367
    1  (-0.5350, -0.1711, 0.0199)    (-0.4550, 0.1711, 0.0384)     (0.0800, 0.3423, 0.0185)       8.1423e-05    332
    2  (-0.5350, -0.0151, -0.0122)   (0.0568, 0.0151, 0.0230)      (0.5918, 0.0302, 0.0352)       2.4762e-04    400
    3  (-0.2945, -0.0662, -0.9086)   (-0.0369, 0.0662, -0.0025)    (0.2576, 0.1325, 0.9061)       1.3984e-03    177
```

Solid 0 is the front wing: its extent in y is 0.634 m. Copy its row into the part: the corners
of the box, the volume and the number of faces. The loader finds the one solid of the file that
has this row. The corners must agree within 1e-3 of the largest extent. The volume must agree
within 1e-3 of the volume. The number of faces must be equal. So the four digits of the table are
enough. `hs cad solids ... --json` gives all digits.

Part of `tests/craft/data/kitefoil_wing/wing.yaml`:

```yaml
parts:
  front_wing:                       # port to starboard; the end stations are 0.005 of the span
    kind: foil                      # inside each tip
    from:
      source: kitefoil
      solid:                        # hs cad solids <file> --unit mm --axes -x,+y,-z --origin 0,88,0
        bbox_min_m: [-0.0552465, -0.3169689, 0.0015323]
        bbox_max_m: [0.0651626, 0.3169716, 0.0422792]
        volume_m3: 3.9339444530674e-04
        faces: 367
    lateral: +y
    upper: up
    stations: wing.stations.csv
```

- `lateral` is the body axis along which the stations go (`+y`, `-y`, `+z` or `-z`).
- `upper` is the upper side of the part (`up`, `down`, `port` or `starboard`). It must agree
  with the order of the stations.
- The table has one column, `station_m`: the place of each station along `lateral`, in metres,
  in the order of the span. Keep the end stations a little inside the tips: a cut at the tip
  has no section.

Part of `tests/craft/data/kitefoil_wing/wing.stations.csv`:

```csv
station_m
-0.3138
-0.305
-0.287
```

A position can also be a point of the CAD file: `{in: kitefoil_cad, at_m: [x, y, z]}` gives
the point `[x, y, z]` of the axes of the file, in metres, and the loader turns it to body axes. In
a piece, `in: body` means the axes of the piece.

The cut takes time: about 25 s for this wing.

Run in a copy of `tests/craft/data/kitefoil_wing/` (slow: the cut takes about 25 s):

```console
$ hs check wing.yaml
vessel wing (a13830ba6116050a)
...
no mesh key: the mesh gates did not run
```

## 9. A variant

A variant is a small top file that includes the base and changes some values. The POC has three
beams: write the craft one time, and one small file for each other beam.

File `tests/craft/data/guide/cat_narrow.yaml`:

```yaml
# A variant of the catamaran: the hulls are 0.14 m closer. Only what uses beam_m moves.
header:
  format: 1
  includes: [cat.yaml]

values:
  beam_m: 0.80
```

The variant moves the front struts, the station of the front foil at `y_foil_m`, and the aft
units. Nothing else changes. The build folder of the variant is `build/cat_narrow/`.

A variant can also change a key of a map, a list or the file of a piece. For example,
`use: {aft: {file: aft_long.yaml}}` in a variant places another aft piece, and the other keys of
`use.aft` stay. A list replaces the list whole. `null` removes a key that an included file set:
`flaps: null` under a part removes its flaps. A `null` (or a key with no value) that has nothing
to remove is an error.

**An override is silent.** A later value wins with no message. To see what a variant changes:

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs describe cat_narrow.yaml --overrides
values.beam_m = 0.8 at cat_narrow.yaml:7
  replaces cat.yaml:8
```

`hs describe cat_narrow.yaml --merged` prints the whole merged craft, with the file and the line
of each value. `hs check` gives the number of overridden values.

## 10. The build folder, the mesh and ParaView

The `mesh` key gives the mesh plan of the craft: the time step, the reference speed and the speed
range. The plan sets the number of rings of each lifting part. `mesh.parts.<final name>` can
change the plan of one part (`chordwise`, `max_ring_aspect`, `tip_inset`, `least_strips`).

Part of `tests/craft/data/guide/cat.yaml`:

```yaml
mesh:
  dt_s: 0.005
  reference_speed_ms: 6.0
  speed_range_ms: [4.5, 8.0]
```

With a `mesh` key, `hs check` makes the mesh and runs the gates (the section "Gates" of the
README gives each gate). With no `mesh` key, there is no plan and no gate.

- `hs check <top>`: load, mesh, gates. It writes nothing.
- `hs build <top>`: as `hs check`, then write `build/<name>/`. It writes the folder also when a
  gate fails (exit 1), so that you can look at it. It writes nothing when the craft does not load.
- `hs mesh <top> --out <folder>`: write the ParaView files into `<folder>` when all gates pass.

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs build cat.yaml
vessel cat (65632fcb2595aadb)
...
build folder build/cat
...
all gates passed
$ hs mesh cat.yaml --out paraview
paraview/lattice_front_foil.vtp
paraview/rings_front_foil.vtp
paraview/collocation_front_foil.vtp
paraview/loft_front_foil.vtp
...
paraview/loft_elevator_port.vtp
paraview/index.json
$ hs describe build/cat
vessel: cat
id: 65632fcb2595aadb
...
```

The build folder `build/cat/` holds:

- `vessel.json`: the vessel.
- `merged.yaml`: the merged craft, with the file and the line of each value. It is for you to
  read; the loader does not read it.
- `import_report.json`: the source files with their SHA-256 and the distance of each part to its
  source (when a part reads a source).
- `cad_binding.json`: which solid makes which part (when the craft has one STEP source).
- `mesh_plan.json`: the mesh plan (with a `mesh` key). Then the folder is a project folder: each
  command that takes a project folder takes it (`hs describe build/cat`, `hs check build/cat`).

Other commands write there too: `hs references` and `hs distance` keep the triangles of the
references in `kept/` (section 11; delete it and the next run reads the files again), and
`hs export rhino` writes `cat.3dm` (section 13).

`build/.gitignore` keeps the folder out of `git status`. Do not edit the build folder: `hs build`
writes it again. After a build, `hs check` tells you which source files changed since that build.

**Look at the craft in ParaView.** Open the `.vtp` files of the `--out` folder in ParaView (File,
Open). For each lifting part: `loft_<part>.vtp` is the surface, `lattice_<part>.vtp` the panels,
`rings_<part>.vtp` the vortex rings, `collocation_<part>.vtp` the collocation points. The files
are in display axes: x forward, y to port, z up. `hs mesh <top> --out <folder> --pictures` also
writes four PNG pictures (it needs `pvpython` of ParaView).

## 11. A reference to measure against

A reference is a CAD or mesh file of the whole craft: a STEP file (`.stp`, `.step`), an STL
file (`.stl`) or a Rhino file (`.3dm`). `hs references` lists it, and `hs distance` measures the
built parts against it. `hs export rhino` writes the built craft in the axes and the unit of the
first reference, so that it lies on the CAD model in Rhino (section 13). No part is made from a
reference. The vessel does not depend on it: the identity of the vessel stays the same.

`references` is a key of the top file. A piece cannot hold it. The MiniPOC has two references:
its lifting surfaces (a STEP file in millimetres) and its hull (an STL file in metres, in the
Gomboc root frame). Each file has its axes map:

Part of `vessels/minipoc/minipoc.yaml`:

```yaml
axes:
  minipoc_cad:                        # the STEP reference: x forward from the transom, y to
    forward: +x                       # port, z up, from the boxes of the STEP shells:
    starboard: -y                     # x_file = (x_body + 0.85) * 1000,
    down: -z                          # y_file = -y_body * 1000, z_file = -z_body * 1000
    origin_m: [0.85, 0.0, 0.0]        # the body origin in the file: x_ref_lcb_m, z = 0
  gomboc_root:                        # the STL hull: the Gomboc root frame, in metres: x forward
    forward: +x                       # from the transom, y to port, z up from the base line
    starboard: -y                     # (the box of the file: x 0 to 2.0, y -0.1347 to 0.1347,
    down: -z                          # z 0.0024 to 0.409)
    origin_m: [x_ref_lcb_m, 0.0, z_datum_m]
```

Part of `vessels/minipoc/minipoc.yaml`:

```yaml
references:                           # assets/SOURCES.md; no part is made from them
  lifting_surfaces:                   # shells with the names of the Gomboc elements
    file: assets/minipoc_surfaces_and_points.stp
    unit: mm
    axes: minipoc_cad
    match:                            # the second shell of one name is <name>#2
      front_foil: [WingIBPort, WingIBStbd, WingOBPort, WingOBStbd]
      front_strut_stbd: [StrutStbd]
      front_strut_port: [StrutPort]
      rudder_port: [AftStrut]
      rudder_stbd: [AftStrut#2]
      elevator_port: [AftElevatorStbd, AftElevatorPort]   # each unit has both halves
      elevator_stbd: [AftElevatorPort#2, AftElevatorStbd#2]
      pod_port: []                    # the file has no pod: not measured
      pod_stbd: []
  hull:                               # half beam 0.135 m; the shell shell_1 of the STEP file
    file: assets/MINIPOC_2m_cut.stl   # has a half beam of 0.538 m: it is not known what
    unit: m                           # shell_1 holds
    axes: gomboc_root
    measure: false                    # listed by hs references; hs distance does not use it
```

- `file`: the path of the file. Its extension is one of the four, in any case. The file is not
  copied.
- `unit` and `axes`: the length unit of the file and the name of its axes map, as for a STEP
  source (section 8). `origin_m` is the point of the file, in metres, that is the body origin;
  each number can be a formula of the values.
- `measure`: `false`: `hs distance` does not measure against this reference (`hs references`
  reads it all the same). The default is `true`.
- `match`: for a foil, a strut or a pod, by its final name (`rudder_port` is the port copy of
  the rudder of a mirrored piece), the names of the groups of the file that it is measured
  against. A name that the file gives two times gets `#2`, `#3` in the order of the groups (the
  order of `hs references`): `AftStrut#2` is the second `AftStrut`. An empty list: the part is
  not measured against this reference. A part that is not in `match` is measured against all
  groups.
- `deflection_mm`: the largest distance of the triangles of a CAD file from its surface. The
  default comes from the size of the model.

`hs check` checks the keys, the extension and that the file exists. A name in `match` that is
not a foil, a strut or a pod of the craft is an error, with the nearest name. `hs check` does not
open the file, so it does not check the names of the groups: `hs distance` does (below).

The catamaran has a small reference: the planform of its front foil, four triangles in a text STL
file, in the plane of the chords of the foil. The planform has no strut, rudder or elevator, so
`match` gives them an empty list:

Part of `tests/craft/data/guide/cat.yaml`:

```yaml
references:
  planform:                           # the planform of the front foil: 4 triangles at the
    file: planform.stl                # height of its leading edge, the plane of its chords
    unit: mm
    axes: planform_cad
    match:                            # the planform has no strut, rudder or elevator
      front_foil: [front_foil_planform]
      front_strut_stbd: []
      front_strut_port: []
      rudder_stbd: []
      rudder_port: []
      elevator_stbd: []
      elevator_port: []
```

**List the references.** `hs references <top>` opens each reference file and makes it into
triangles. It prints the file, the unit, the deflection used, the count of triangles, the box in
body axes (metres), the groups with their counts, and notes:

- A STEP file gives one group for each solid, then for each shell that is in no solid, in the
  order of the CAD kernel. The name of a group is the name that the file gives to the solid, or
  to the surface model that holds the shell. A shape with no name is `shape_1`, `shape_2`, ...
  (its place in the list), and a note says so. A group with faces that gave no triangles is
  marked, and a note says so: the reference lacks a part of its surface there.
- An STL file (text or binary) gives one group: the name after `solid` in a text file, else the
  name of the file. Points that are equal in the file are one point.
- A Rhino file (`.3dm`) gives one group for each object: a mesh, a polysurface, an extrusion or
  a surface, and each object in a block. The name of a group is the name of its object. An
  object with no name gets the name of its block, else `<layer>_1`, `<layer>_2`, ... (the last
  name of its layer). A group keeps the layer path of its object, its colour and its first
  visibility. Objects on hidden layers are read too. Curves, points, dimensions and SubD objects
  are not read; a note counts them.
- The `unit` of a Rhino reference must be the unit of the model in Rhino. If they are not the
  same, the error gives the two units and the factor that each distance would have. A model in
  another unit (cm, feet, ...) must be saved in mm, m or inch.
- A Rhino file gives the meshes that Rhino stored in it. A file saved without them (`SaveSmall`
  in Rhino) gives triangles only for the faces that are a whole surface (not trimmed):
  hydrosandbox makes their triangles from the exact surface, at the deflection. A trimmed face
  with no stored mesh gives no triangle, and a note names its group. The whole-surface faces of
  a group that `match` names are made from the exact surface too, so that a coarse Rhino mesh
  does not limit the measure. For a Rhino file the line `deflection:` gives the count of faces
  made from the exact surface and their deflection, and the count of faces and mesh objects that
  use the meshes of the file. The deflection of a stored mesh is not known.
- The default deflection of a STEP file is 5e-4 of the longest side of the box of its shapes
  (1.02 mm for the MiniPOC). A reference has a budget of 6 million triangles (`OverBudget`).
  A `deflection_mm` finer than the default is first estimated from the count at the default
  (1.5 times the count, times the ratio of the two deflections): when the estimate passes the
  budget, or 500 000 triangles in one face, the error gives the finest `deflection_mm` that the
  estimate allows (for the MiniPOC about 0.22 mm). A `deflection_mm` under 1e-6 of the size of
  the shapes is a unit fault. Each error names the line of the key in the top file.
- A Rhino file is counted before its meshes are read. When it has too many triangles, the error
  gives the count of each top layer of the whole file, hidden layers too (a hidden layer is
  marked: it is read all the same). Delete layers or objects in a copy of the file and give the
  copy. When a STEP file is refused, give a larger `deflection_mm` (or none: the default), or
  export fewer bodies from the CAD tool.

The command keeps the triangles in `build/<name>/kept/`, so a second run is fast (the STEP file
of the MiniPOC takes about 5 s the first time). It can make that folder and `build/.gitignore`.

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs references cat.yaml
reference planform
  file: planform.stl
  unit: mm
  deflection: none (a mesh file)
  triangles: 4
  box min (m): (-0.1000, -0.5300, 0.4000)
  box max (m): (0.0200, 0.5300, 0.4000)
  groups: 1
    front_foil_planform  4
```

**Measure the built craft against a reference.** `hs distance <top>` makes the mesh and measures
each foil, strut and pod against the references with `measure: true`:

- The points of a part are the vertices of its loft (the closed surface of the part, as in
  ParaView), in body axes at zero joint angles. The distance of a point is the distance to the
  nearest triangle of the reference, with no sign (exact, with libigl).
- The measure goes one way, from the built part to the reference. A surface of the reference
  that no built vertex is near is not seen: a part that is shorter than its CAD reads as right.
  Look at the box of the reference (`hs references`) and at the built craft in Rhino (section
  13) to see a part that is too short.
- `match` gives the groups of each part. A part with an empty list in each reference is not
  measured, and its row says why. A name in `match` that the file does not have is an error at
  the line of the part, with the nearest group name. Named groups whose faces all gave no
  triangles: the part is not measured against that reference, and a note says so. With two
  references or more, the distance of a point is the smallest of them.
- A part that is not in `match` is measured against all groups of the reference. Its row names
  the groups that hold the nearest triangles of its points, with their share, the largest first
  (at most four, then the others): `lifting_surfaces: StrutPort 62 %, WingIBPort 38 %`. Read
  it: a part with no surface of its own in the reference is measured against the surface of
  other parts.
- The cap applies only to a part that is not in `match`: a point of it farther than the cap has
  no counterpart (the reference has no surface there). It is counted, and it is not in the
  numbers. The default cap is 5 % of the longest side of the box of all lofts (`--cap-mm` gives
  another). A part whose groups `match` names has each of its points in the numbers: a large
  distance there is a real difference.
- The row of a part gives the points in the numbers, the mean, the 95th percentile and the
  largest distance in millimetres, the share of the points within the tolerance (default 1 mm,
  `--tolerance-mm`), the count with no counterpart, and what it was measured against. The 95th
  percentile is that of the distances of the points, by linear interpolation between the two
  ordered values next to it.
- Under the table, the notes give the facts of the files that move a part away from its
  reference: the incidence of a part from a Gomboc file (`from.incidence_deg`), the count of
  rows with replaced cells, and a group of the reference with faces that gave no triangles. The
  last lines give the tolerance of the triangles of each reference: the triangles are up to this
  distance from the CAD surface, so a smaller difference can come from them.
- A craft that fails a gate is measured all the same (the output names the gate). The exit code
  is 0: a distance is a measure, not a gate.

The planform of the catamaran is the plane of the chords of its front foil. So the distance of a
point is the height of the skin of the foil above or below its chord. The largest, 11.855 mm,
is a vertex near the highest point of the NACA 4412 section on the root chord (0.0988 of
0.12 m, 11.857 mm):

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs distance cat.yaml
vessel cat (65632fcb2595aadb)
measured: each vertex of the loft of each part (body axes, zero joint angles) to the nearest triangle of the references with measure: true, with no sign
not seen: a surface of the reference that no built vertex is near (a part that is shorter than its CAD reads as right)
tolerance 1 mm (the default; --tolerance-mm)
no cap: match names the groups of each part measured, so each point is in the numbers
part              points   mean mm   95 % mm    max mm  within %  no counterpart  against
front_foil           840     3.273     9.723    11.855      30.2               0  planform: front_foil_planform
front_strut_stbd  not measured: an empty match list in references.planform
front_strut_port  not measured: an empty match list in references.planform
rudder_stbd       not measured: an empty match list in references.planform
elevator_stbd     not measured: an empty match list in references.planform
rudder_port       not measured: an empty match list in references.planform
elevator_port     not measured: an empty match list in references.planform
references (a difference under this value can come from the triangles):
  planform: a mesh file (STL): its triangles are the surface
```

The MiniPOC measured against its STEP file shows the front foil 2.6 mm off at the 95th
percentile, with the note `turned 2 degrees nose up about the quarter chord
(from.incidence_deg)`: the STEP file has the foil at 0 degrees.

## 12. Move the joints

`hs pose <top> --set <name>=<angle>` moves the servos and prints where the frames and the parts
go. Use it to check the joints by hand: an axis, a pivot or a sign that is wrong shows in the
numbers.

- `--set` gives one servo angle with its unit: `rake_stbd=2deg` or `yaw_stbd=-0.05rad`. The name
  is the final name of a servo, or its angle (`rake_stbd.angle`). The name of a servo of a
  mirrored piece without its side (`rake`) sets the two copies. Give `--set` again for each
  servo; a later `--set` of one servo replaces an earlier one. A servo that is not set is at 0.
- An angle outside the limits of its servo is used all the same, and a line names it.
- The output gives the angles, then each frame after the motion: its pivot and its three axes,
  in body axes. Then the points `first` and `last` (`le` and `te`) of each foil and strut, moved
  by the frame of their part. A point has the place that a formula with its name gives
  (section 5).
- A craft that fails a gate is shown all the same; the output names the gate and the exit code
  is 0. A craft with no `mesh` key uses a display plan, and the output says so.

The rake servos of the catamaran at 2 degrees:

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs pose cat.yaml --set rake=2deg
vessel cat (65632fcb2595aadb)
plan: the mesh key of the file
gates: all passed
angles:
  front_flap_port.angle   0.000000 rad    0.000 deg
  front_flap_stbd.angle   0.000000 rad    0.000 deg
  yaw_stbd.angle          0.000000 rad    0.000 deg
  rake_stbd.angle         0.034907 rad    2.000 deg
  yaw_port.angle          0.000000 rad    0.000 deg
  rake_port.angle         0.034907 rad    2.000 deg
frames after the motion (body axes; position in m, the axes are unit vectors):
...
  rake_stbd  (-0.7668, 0.3815, 0.1190)   (0.9994, 0.0000, -0.0349)   (0.0000, 1.0000, 0.0000)    (0.0349, 0.0000, 0.9994)
...
  rake_port  (-0.7668, -0.3815, 0.1190)  (0.9994, 0.0000, -0.0349)   (0.0000, 1.0000, 0.0000)    (0.0349, 0.0000, 0.9994)
points after the motion (body axes, m):
...
  elevator_stbd.first.le     (-0.7532, 0.2373, 0.4141)
  elevator_stbd.first.te     (-0.7739, 0.2373, 0.4148)
...
  elevator_port.first.le     (-0.7532, -0.2373, 0.4141)
  elevator_port.first.te     (-0.7739, -0.2373, 0.4148)
...
```

The x axis of both rake frames points 2 degrees up (its z is negative, and z is down): the two
elevators turn nose up. Their leading edges move 10 mm forward, because the rake pivot is 0.3 m
above them (at zero angles `elevator_stbd.first.le` is at x = -0.7635 m).

**A flap.** A flap moves through its servo: give the servo of the flap. In the simulator a flap
moves no panel: it turns the normals of the rings behind its hinge. So `hs pose` gives, for
each flap that is not at 0, how far its trailing edge would move: the mean of the lattice nodes
on the trailing edge of the flap, turned about the hinge line. This is geometry for you, not a
number of the simulator:

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs pose cat.yaml --set front_flap_stbd=5deg
...
flap front_foil.flaps[1] (front_flap_stbd.angle 5.000 deg): the mean of its trailing-edge nodes moved (0.0003, 0.0000, 0.0022) m (body axes)
```

A positive flap angle turns the trailing edge toward the lower side: 2.2 mm down here (+z).
Each node of the trailing edge moves `2 d sin(angle / 2)`, with `d` its distance to the hinge
line: on this foil `d` is 20 to 30 mm.
`front_foil.flaps[1]` is the second flap of the front foil, in the order of `flaps` (the
vessel has no names for flaps).

`hs pose ... --json` gives each number with more digits. The Rhino file of the next section has
the pivot and the axis of each joint (`built::frames`).

## 13. See the built craft in Rhino

`hs export rhino <top>` writes the built craft, at zero joint angles, as a Rhino file (`.3dm`).
The file is in the axes and the unit of the first reference of the craft. So when you open the
CAD model of that reference in Rhino and import this file, the built craft lies on the model.
`--axes NAME` gives another axes map of the top file (`body`: body axes). The unit is then the
unit of the first reference that uses that map (the hull of the MiniPOC: `--axes gomboc_root`
gives metres, the unit of its STL file), or metres when no reference uses it. `--unit` gives
another unit (`mm`, `m` or `inch`) in each case. With no reference, the file is in body axes and
metres, and the output says so and how to lay the file on a CAD model. The default file is
`build/<name>/<name>.3dm`; `--out` gives another file, which must end with `.3dm`.

The line `axes:` gives the direction of each axis of the file (`file x forward, y port, z up`),
the body origin as a point of the file in its unit, and where the axes come from.

The file has a top layer `built`, with:

- one layer for each foil, strut and pod, by its final name (`built::rudder_port`): the loft as
  one mesh (`rudder_port loft`), the outline of each station as a closed curve
  (`rudder_port station 1`, in the order of the built stations: on the port copy of a mirrored
  piece, `station 1` is the last row as written), the named points of the part as point
  objects (`rudder_port.first.le`: the point that a formula with this name gives), and the hinge
  line of each flap (`front_foil flap 1 hinge`);
- one layer for each propeller: its centre, its axis (as long as its radius) and its disc;
- the layer `built::frames`: the pivot of each frame as a point (`yaw_stbd pivot`), and for a
  revolute joint its axis as a line of 0.1 m from the pivot (`yaw_stbd axis`).

The texts of the document (Rhino: Document User Text) give the identity of the vessel, the top
file, the axes and the unit. The numbers that you read in Rhino are in the axes of the CAD; the
craft files keep body axes. The file is an output: no command reads it back, and a change in
Rhino does not change the craft. Change the craft files, then write the file again.

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs export rhino cat.yaml
vessel cat (65632fcb2595aadb)
file build/cat/cat.3dm
axes: file x forward, y port, z up; body origin at file (0, 0, 0) mm (reference planform)
unit: mm (reference planform)
layers 9, objects 201
```

## 14. See the craft in the studio

The studio shows the built craft in a page of your browser: the lofts, the lattice, the frames,
the references, and the marks of the mass, the propellers and the radars, with a tree of the
craft and the text of its files. It is a server on your machine and a page. It reads the files.
It does not change them.

Install the studio and build its page (the page needs Node.js, which the environment `studio`
has). Build the page again after each update of the repository: the task installs the npm
packages of the page, then builds it.

```bash
pixi install -e studio
pixi run -e studio build-page
```

Then give the top file:

```bash
pixi run -e studio hs studio tests/craft/data/guide/cat.yaml
```

The command prints the address of the page (`hs studio: http://127.0.0.1:<port>`) and opens it
in the browser. Ctrl-C stops the server. `--port N` gives the port (default: a free port).
`--no-open` does not open the browser. `--kept FOLDER` gives the folder of the kept results
(default `build/<name>/kept/` beside the top file, as for `hs references` and `hs distance`).
`--memory-gb N` gives the memory limit of the process that does the slow steps (default 8). The
limit counts the address space of that process, not only the memory that it uses: a large
reference can pass it with about 1 GB in use. When a job passes the limit, its message names
this option. A `--kept` that is a file or a folder that you cannot write, a `--memory-gb` that
is not a positive number, or a port that is taken stops the command at once with exit code 2
and one line. `hs studio` takes no `--json`. Its exit code is that of the server, 0 after
Ctrl-C, or 128 + the signal number after SIGTERM or SIGHUP.

What the page shows:

- **The view** fills the window. The craft is upright in it: its axis `z` points down. The
  cards float over it. Each part has its colour. A reference is a grey ghost, so that the
  parts show through it.
- **The view cube** (at the top right of the view) shows where the view looks from. Its faces
  are `Top`, `Bottom`, `Bow`, `Stern`, `Port` and `Stbd`. A click on a face turns the view to
  that side: `Top` gives the view of the button Top, `Stbd` the view Side, `Bow` the view
  Front, `Stern` the view Back. `Port` and `Bottom` give views that the bar has no button for.
  A click on an edge or a corner of the cube gives the view from that edge or that corner. The
  view 3/4 looks from the corner of `Top`, `Bow` and `Stbd`. A drag on the cube turns the
  view. A click or a drag on the cube selects nothing.
- **The body axes** are three short arrows under the cube: `x` (forward), `y` (starboard) and
  `z` (down), in the colours of the axis lines of the view. They turn with the view. When an
  axis points to you or away from you, its arrow is short and a circle shows its direction: a
  dot in the circle points to you, a cross points away. The hover text of the cube and of the
  arrows is `Body axes: x forward, y starboard, z down`.
- **The grid and the axis lines** (the layer `Grid and axes`, on when the page opens): square
  cells on the plane z = 0 of the body axes, the plane of the origin. Each grid line is a whole
  count of steps from the origin, so the axes x and y are on grid lines. The step is 1, 2 or 5
  times a power of ten, the nearest to a twentieth of the size of the craft. It does not change
  with the zoom. With no craft that builds, the step is 0.1 m. Each tenth line from the origin
  is a heavier line. The lines are thin and transparent: a line over a part only tints it. The
  grid becomes fainter from 3 to 6 times the size of the craft from the origin, and where you
  look along its plane: in the views Side, Front and Back you see no grid line, or only faint
  lines near you. Three solid lines go from the origin along +x (forward), +y (starboard) and
  +z (down), a quarter of the size of the craft long. You cannot pick the grid or the axis
  lines, and Fit does not count them. On the MiniPOC the grid goes through the hull: its
  origin is the centre of gravity.
- **The header** (at the top): the page tabs (the craft tab with the name of the craft, a
  piece tab for each piece that you opened, and the button `+`: see "A page tab for a piece"
  below); the path of the selection in the tree (`Craft › Parts › aft › rudder_port`), where
  a step that selects something is a link (the section, a piece and the last step, the
  selection itself, are words); a line with a sign when there is something that you must know;
  the state chip; and Quick find. The line says:
  no link to the server (`⚠`), a link that waits for the session or for the craft (`◷`: the
  server loads it), an old picture (`⚠`), or a craft that waits for the job that cuts its
  STEP solids (`◷`). A craft that does not build has no line: the state chip says it.
- **The state chip** says `all good` with a tick, or `<count> not good` with the mark of the
  worst row. It counts the errors of the text, the gates that failed, the checks that failed,
  and the checks that wait or are missing. Click it to open the list: one row for each, with
  its value, its limit and its message. A click on a row opens the text at the line of an
  error, or selects the part or the gate of a check. While the link is lost, or while a new
  link waits for its craft, the chip does not show: the line of the header gives the state.
- **The ribbon** (under the header) shows the kind of the selected thing and its tools, and no
  other tool. A part has Show text, Isolate and Fit, then the switches of its own layers: Loft;
  Lattice, only for a part that has a lattice; Outlines; and Hinges, only for a part with
  flaps. When a switch gave the part a layer of its own, `As all` shows: it gives the part the
  layers of all parts again. The switches of the selected part apply to it: Loft off hides its
  loft, also while it is selected. A reference that was read has Show text, Isolate and Fit; a
  reference that was not read has Show text. Another thing has Show text, and Fit when the
  view draws it. A group or a gate has Fit when the view draws its things. In the craft tab, a
  thing of a piece also has `Open in tab`. With nothing selected the ribbon has no tool; after a
  click on a piece row of the craft tab it has `Open in tab`. The switch Text, at the right,
  opens and closes the text card.
- **The tree card** (at the left) has two sections in the order of the work. In the craft tab,
  SOURCES:
  References (each file, with its groups below it) and Source files. CRAFT: Values, Parts,
  Joints, Servos, Propulsion, Mass, Sensors and Mesh. A group with no row is not shown. Under
  Parts, a placed piece has its copies, and a foil has a row for each of its flaps. Under
  Mesh, each gate has a row. A row has a mark only when there is something to say: a green
  tick (checked), a red disc with `!` (fault), a turning ring (a job on it waits or runs), a
  hollow ring (not checked: a check did not run or its result is missing). The hover text of
  a row gives the word of its mark, then its note: for a thing with a failed check and for a
  group with an error of the text, the message of the core; for a gate, its count of good
  parts. The mark of a group is the worst mark of its rows (a group whose fault comes from
  its rows has no message of its own). A click on a row selects it, and opens it when it is
  closed; it does not close it. The chevron at the left of a row opens and closes it. The
  filter box keeps the rows whose name holds the text that you type, with the rows above them
  and below them.
- **The panel card** (beside the tree) shows the selected thing or group. A thing: its keys in
  groups, `Computed`, and its checks. Each key is written as the file writes it, with its
  value; a chip gives where the value comes from (`formula`, `file`, `default`, `computed`; a
  typed value has no chip), and a formula gives its result after `=`. A copy of a mirrored
  piece says so, with the line of the piece as a link: `port copy of the piece 'aft'
  (aft.yaml)  aft.yaml:25`. A flap has its own name and the kind `flap`, then the line
  `flap of <foil>` with the foil as a link, and the keys of its foil with the group of that
  flap open. A servo has the group `Drives`: each frame and each foil (by its flap) that it
  drives, as a link. A group gives a table of its rows; a row is a link to its thing.
  Mesh gives each gate with its count of good parts; a gate gives each part with its value,
  its limit and its state. The close button clears the selection.
- **The layers** open from the button Layers of the bar of the view: Loft, Lattice, Section
  outlines, Frames and axes, Hinge lines of flaps, for all parts; under `Marks`, the switches
  `Mass and sensors` (see below) and `Grid and axes`; each reference and each of its groups.
  When parts are isolated, the card says so and gives Show all. A selected part or reference
  shows also when the switches of all parts, its reference switch or the isolation hide it;
  its own switches (the ribbon of a part, the groups of a reference) apply. A click on the view
  while the card is open only closes the card.
- **The text card** (at the right) is closed when the page opens. Each file of the craft is in
  a file tab of the card (in a piece tab of the page: each file of the piece). You can read it
  and copy from it. You cannot change it here. A close loses its cursor, its scroll and the
  open file tab: it opens again at the line of the selection.
- **The job status card** (at the foot left) is small when the page opens: one line, `no job`
  or `<count> jobs, <count> running` (`1 job` for one job), with `, <count> failed` when a job
  failed. Click its title to open it. A slow step (the read of a
  reference, a measure against a source) is a job with its state and a Stop button. The parts
  come first; the references come when their jobs end. A second start reads the kept results
  and has no job. A job that is done or stopped leaves the list 5 s after its end. A failed job
  stays with its message until you click its Clear button.
- **The foot line**: at the left the selected thing, its kind and its place in the text; at
  the right the step of the grid when its layer is on (`grid 0.1 m`), the state of the link,
  the back end of the view and the count of text errors.

The mass, the propellers and the radars (the guide catamaran with point masses is
`tests/craft/data/guide/cat_mass.yaml`, section 6):

- **The group `Mass`** in the tree has the row `body` first, then one row for each point mass.
  A click on `Mass` opens its card with two groups. `Items` has one row for the body and one
  for each point mass: its mass, its place (`place x, y, z (m)`, body axes: the centre of
  gravity of the body, or the position of the point mass) and the frame that moves it. A click
  on a row selects that item. `Totals of the craft` has the result block, then the line "The
  total is the body plus the point masses. If the mass of the body is the mass of the whole
  craft, take each item out of it." Section 6 shows how.
- **The result block** is on the card of `Mass`, of the body and of a point mass. The numbers
  are for the craft at zero joint angles, in body axes. The page computes none of them: the
  server reads them from the mass matrix that the simulator uses.
  - `total mass`: the mass of the body plus the point masses.
  - `centre of gravity (m)`: the total centre of gravity, x, y and z.
  - `inertia about it (kg m2)`: the inertia of the whole craft about the total centre of
    gravity, as three rows (`row x`, `row y`, `row z`). An item off the diagonal is minus a
    product of inertia.
  - `principal axes`: one row for `axis 1`, `axis 2` and `axis 3`, about the total centre of
    gravity. Each row gives the radius of gyration about that axis (`radius of gyration (m)`:
    k = sqrt(I / m), with I the moment about that axis and m the total mass) and its
    `direction` (a unit vector, x, y and z). When two principal moments are equal, each pair of
    axes at right angles in their plane is correct: the page shows one pair.

  A point mass has no inertia of its own: its card and the card of `Mass` say so. When the
  craft does not build, or waits for its cut, the rows of `Items` show `–` and the block says
  "The totals need a craft that builds." The card of the body still gives its keys.
- **The marks of the mass.** A click on `Mass` draws them, and the lofts become faint so that
  the marks read:
  - a disc in four quarters at the total centre of gravity, with the total mass beside it;
  - a smaller hollow disc at the centre of gravity of the body, only when it is more than 1 mm
    from the total. It is under the disc of the total: zoom in to see the two apart;
  - three rings through the total centre of gravity, one about each principal axis. The radius
    of a ring is the radius of gyration about its axis: a hoop of that radius with all the mass
    has the same inertia about that axis. Each ring has the colour and the line (full, dashes,
    or a dash and a dot) of the sign beside its row `axis 1`, `axis 2` or `axis 3` in the
    result block;
  - a ball at each point mass. Its volume is in proportion to its mass, between a least size
    and a most size: a very light mass can still be seen, and a ball is not larger than the
    craft.
- **A propeller** has the rim of a disc of its diameter on its axis, a light disc inside it,
  and a line on its axis. **A radar** has a small puck at its position and a thin line along
  its beam direction (`boresight`). It has no beam cone: the file gives no beam angle. The card
  of a propeller and the card of a radar give their keys, as for another thing.
- **When the marks show.** A selected body, point mass, radar or propeller has its marks,
  with the lofts faint; a selected point mass has its mass beside its ball. A selected shaft
  shows the marks of its propeller. A selected mark has the selection colour; the rings keep
  their colours. The group `Mass` shows the marks of the mass only. The switch `Mass and
  sensors` of the layers card shows each mark: the mass, the propellers and the radars. It is
  off when the page opens.
- **A click on a mark** selects its row: the discs and the rings select `body`. A mark is drawn
  over the lofts, so a mark under the pointer takes the click before a loft. The beam line of a
  radar and the axis line of a propeller are not picked. Fit holds the marks that show.
- **The card of a part** has the group `Mass on its frame` when a point mass is on the frame of
  that part: each point mass is a link to its row.

A craft that does not build (an error in a file) shows no part. The state chip says
`<count> not good`, and its list has one row for each error, with its kind, its file and its
line. The text card opens at the first error, with its line marked and its message above the
text. It opens one time for each new set of errors: if you close it, it stays closed until
the errors change. The group with the error has the red mark and is open in the tree; a click
on it shows its first error again. When the errors are fixed, the text card shows no old
error.

How to use it:

- Click a row of the tree, a part or a mark in the view, or a line of the text. The three show
  the same selection: the outline in the view (a mark has the selection colour), the row in the
  tree (the tree opens to it), the key in the text. A click on a flap row selects its foil
  with the group of that flap open in the panel card. A click on the line of a value in the
  text selects the row of that value in Values.
- Edit the files in your editor, save them, then load the page again. The server reads the
  YAML and CSV files at each load of the page. When one changed, it builds the craft again and
  stops the jobs of the old craft; each open page gets the new text and the new craft.
- A click on a reference gives the name of its group and the point in body axes.
- Drag to turn the view, drag with the right button to move it, and turn the wheel to zoom.
  The bar at the top of the view gives Fit, Top, Side, Front, Back, 3/4, Perspective or
  Orthographic, and Layers.
- F8 (or Show text, or the switch Text) opens the text card at the line of the selected thing;
  F8 again closes it. F9 hides all but the header and the view: also the view cube and the
  arrows of the body axes. F9 again shows them.
- Ctrl+K (or the button Quick find of the header) opens Quick find: type a part of a name to
  find a row of the tree, a tool of the ribbon, or a tool that is always there (Text, Fit all,
  Top, Side, Front, Back, 3/4, Perspective, Orthographic, Layers, Hide the cards), or
  `Open <use> in a tab` for a piece, then Enter selects the row or runs the tool. It finds the
  rows of the active page tab first, then the rows of the other open page tabs: the hint of
  such a row starts with `tab <name>`.
- Each card can be made small: click its title. Drag the edge of the tree card, the panel card
  or the text card to change its width.

A page tab for a piece. A piece (section 6) can open in a page tab of its own: the piece tab
shows the piece as its file writes it, with nothing else of the craft.

- **The page tabs** are at the left of the header. The first tab is the craft tab: it has the
  name of the craft and no close button. Each other tab is a piece tab: the piece icon, the
  `use` name of the piece (`aft`) and a close button. A click on a tab goes to it. On a tab
  that has the focus, the arrow keys, Home and End go to another tab, and Delete closes a
  piece tab. When the tabs do not fit, the strip scrolls and the active tab stays in sight; a
  shadow at an edge of the strip shows that tabs are hidden there.
- **Open a piece in a tab** in one of four ways:
  - in the craft tab, select a thing of the piece (`rudder_port`), or click a piece row of the
    tree with nothing selected, then click `Open in tab` in the ribbon;
  - double-click a piece row of the craft tree (`aft` under `Parts`);
  - click the button `+` after the tabs (`Open a piece in a tab`): its list has each piece of
    the craft, also a piece with no part, which has no row in the tree;
  - in Quick find, type the name of the piece and choose `Open aft in a tab`.

  If the tab is open, the page goes to it. When you open a new tab while a thing of the piece
  is selected (the starboard or the port copy), the new tab selects that thing under its
  written name (`rudder`).
- **What a piece tab shows.** Each name is the name that the piece file writes (`rudder`, `yaw`,
  `rake`). Each place is in the axes of the piece: parallel to the body axes, from the origin of
  the piece (section 6).
  - The tree has two sections: SOURCES, with the source files of the geometry of the piece, and
    `PIECE <use>`, with the groups Placement, Values, Parts, Joints, Servos, Propulsion, Mass,
    Sensors and Mesh. A group with nothing in it is not shown, except Placement.
  - The card of a thing gives its keys as the file writes them, and the group `In the craft`
    with the final names of its copies (`rudder_stbd`, `rudder_port`). When the other copy has a
    worse mark, the card says so (`The port copy: fault.`), with a link to that copy.
  - The card of Placement gives the keys of the `use` entry (`file`, `at_m`, `frame`, `mirror`),
    each with its text, its result, its chip and the file and the line that hold it. The group
    `Offset` gives the place of the origin of the piece in the craft (`x, y, z (m, body axes)`).
    The group `In the craft` gives each thing of the piece with the final name of each copy.
  - Values gives each value that the piece writes or reads: the value in effect, and the file
    and the line that hold it. When another file replaces a value of the piece, the row says
    `replaces <text>`, with the text of the piece. With no craft that builds, a piece tab has no
    Values.
  - Mass gives the point masses of the piece, with their places in the axes of the piece. It
    has no totals: the line `The totals of the craft are in the craft tab.` is a link to them.
  - The text card has the files of the piece only, the piece file first.
  - The path in the header starts with `Piece` (`Piece › Parts › rudder`). The foot line says
    `piece <use>, as written` (`piece aft, as written`).
  - The view draws the copy as written of the piece alone (for a mirrored piece, the starboard
    copy), with its marks. The grid and the three axis lines are on the plane z = 0 of the axes
    of the piece, from its origin. The hover text of the view cube and of the arrows is `Axes of
    the piece: x forward, y starboard, z down, from the origin of the piece`. A reference of the
    craft is a layer of the tab too, at its place around the piece; it is off when the tab
    opens.
  - The ribbon of a thing has Show text and `Show in craft`, Fit when the view draws the thing,
    and for a part the switches of its own layers.
- **What a piece tab does not show:** the port copy of a mirrored piece; the things of the top
  file and of the other pieces; the group References; the totals of the mass (the disc of the
  total, the rings, the result block); Isolate and `Open in tab`. The view, the layers and the
  selection of a tab are its own: a change in one tab does not change another tab.
- **Go back to the craft.** Click the craft tab. `Show in craft` in the ribbon goes to the craft
  tab and selects there the copy as written of the selected thing (the tool is there only when
  the thing has a copy in the craft). A final name under `In the craft` goes to the craft tab
  and selects that copy. A link to a line of the top file (a key of the `use` entry, a value of
  the top file) goes to the craft tab and opens its text card at that line. F8 and the switch
  `Text` of the ribbon on the row of a value of the top file do the same.
- **A new load of the page** keeps the open tabs and the active tab, for each top file. It does
  not keep the camera, the selection or the layers of a tab.
- **An error** of the text, of the build or of the mesh keeps the open tabs. A piece tab whose
  piece is not in the text now says `The piece 'aft' is not in the craft now.` in its tree card.
  When the error is in a file that is not of the piece, the tree card of the piece tab says
  `The text has an error: see the craft tab.`: click it to see the error there. When the error
  is in a file of the piece, click the group with the fault mark: the text card of the tab opens
  at the error. With no craft that builds, the view of a piece tab says `The view of a piece
  needs a craft that builds.`. When the craft builds and its mesh fails, it says `The view of a
  piece needs a mesh that is good.`. When the craft has no error at all and the piece is not in
  the craft, its tab closes, and the foot line says `the piece 'aft' is no longer in the craft`
  one time.

What it does not do yet:

- You cannot edit the text in the page. Edit the files in your editor, then load the page
  again (see above).
- No colours of the distance to a reference: use `hs distance`.
- No sliders for the joints: use `hs pose`. The totals of the mass are at zero joint angles.
- No tool takes a mass item out of the body: change the numbers of the body in the file, in
  your editor (section 6).
- No saved scenes: a new load of the page starts with the three-quarter view. It keeps only
  the open tabs and the active tab.
- No edit in a piece tab, and no joint angles: a piece tab shows zero joint angles.

Limits:

- One server shows one craft. Start one more server, on another port, for another craft.
- The server answers only on `127.0.0.1`: only programs on your machine can open the page. On a
  machine that other people use, they can open it too.
- A new load of the page sees a change of a YAML or CSV file only. After a change of a STEP, STL
  or `.foil` file, stop the server and start it again.
- A job that you stop does not start again until the server starts again. When one measure
  fails or is stopped, the other measures are not shown either: the checks of their parts say
  `missing` with the cause.
- A reference over the triangle budget is refused with its counts, not thinned (section 18).
- The page draws with WebGPU when the browser has it, else with WebGL2. The page parameter
  `?gl=webgl2` forces WebGL2. The foot of the page gives the one in use.
- In a window narrower than about 1000 px, the cards can cover each other. In a window lower
  than about 390 px, the arrows of the body axes under the view cube can go over the foot line.
- A click on an edge or a corner of the view cube needs more care than a click on a face: the
  zones of the edges and the corners are narrow.
- The marks of the mass, the propellers and the radars do not follow Isolate.
- A shown mark takes the clicks on the lofts under it: a disc, a ring, a ball, a puck and the
  whole disc of a propeller, also with the layer `Mass and sensors` off for each mark that
  the selection shows. To select such a part, click its row in the tree.
- The card of a point mass whose `position_m` is a formula gives the formula, not the place as
  numbers. The card of `Mass` gives the place.
- Ctrl+K needs a keyboard layout with Latin letters. With another layout, use the button Quick
  find of the header.
- A port can be taken by another program: then use `--port` with another port. With no
  `--port`, the server takes a free port.
- To work on the page itself: its dev server (`npm --prefix studio/web run dev`, port 5173)
  sends the websocket to port 8790. Start the studio server with `--port 8790 --no-open` and the
  variable `HYDROSANDBOX_STUDIO_ORIGINS=http://127.0.0.1:5173,http://localhost:5173`.
- In a piece tab a flap has no row in `Computed`: the core gives the written name of the signal
  of a flap, but the server does not send it.
- A click on a piece row while a thing is selected keeps the selection: `Open in tab` then
  opens the piece of the selected thing (or is not there when that thing is not of a piece),
  not the piece of the row. Double-click the row, or use the button `+`.
- In a piece tab the ball of a point mass has the size that it has in the craft tab: it is
  large against one piece.
- A plain turn of the mouse wheel does not scroll the page tabs. Use the list of the button `+`
  or the arrow keys.
- While the craft has an error (of the text, the build or the mesh), the tab of a piece that you
  deleted stays open.

## 15. The editor

An editor with a YAML extension (for example the YAML extension of Red Hat for VS Code) can
complete and check the keys while you type. Write the schema one time:

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs schema > craft.schema.json
$ hs schema --piece > piece.schema.json
```

Then put this line at the top of each top file and of each variant:

```yaml
# yaml-language-server: $schema=craft.schema.json
```

and `# yaml-language-server: $schema=piece.schema.json` at the top of each piece. The path is
relative to the YAML file. The schema knows the keys, their forms, their limits and the keys of
each kind of part. It has no required key, because one file can be partial (a variant). `hs check`
checks the whole craft.

## 16. Read an error

An error gives the file, the line, the path of the key, what is wrong and what to write. The
loader gives all errors of the text in one pass. An error of the geometry comes alone.

**A key with a typo.**

Part of `tests/craft/data/guide/mistake_key.yaml`:

```yaml
parts:
  front_foil:
    symetric: true
```

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs check mistake_key.yaml  # exit 2
mistake_key.yaml:8: parts.front_foil.symetric: `symetric` is not a key of a foil. The keys of a foil are kind, frame, stations, from, upper, lateral, symmetric, flaps. Did you mean `symmetric`?
```

Do: correct the key on line 8. Check also the indentation: a key that is one level too far left
or right is a key of another map.

**A formula with a name that does not exist.**

Part of `tests/craft/data/guide/mistake_name.yaml`:

```yaml
values:
  y_rudder_m: beam / 2 - 0.088459
```

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs check mistake_name.yaml  # exit 2
mistake_name.yaml:7: values.y_rudder_m: no value has the name `beam`. Did you mean `beam_m`?
```

Do: write the name of a value, or add the value to `values`.

**The rows give another upper side.** The rows of `wing.stations.csv` go from port to starboard,
so the upper side is up. This file says `down`:

Part of `tests/craft/data/guide/mistake_upper.yaml`:

```yaml
parts:
  wing:
    upper: down
```

Run in a copy of `tests/craft/data/guide/`:

```console
$ hs check mistake_upper.yaml  # exit 2
InvalidGeometry: mistake_upper.yaml:7: the foil `wing`: the order of its rows gives the upper side up, and its upper side is down. The upper side is c x m: list a foil from port to starboard to have its upper side up. To keep down, reverse the order of the rows of wing.stations.csv; or write `upper: up`. The loader never reorders rows.
```

Do: if the foil is upside down on purpose, reverse the order of the rows. If not, correct the
key `upper`.

An error in a table cell names the table, its row and its column.

## 17. Reference: all keys and columns

<!-- key reference: made by scripts/craft_keys.py, do not edit by hand -->

Each key of a top file, with its path. `<name>` is a name that you choose. A piece has
the same keys, except `use`, `body`, `name`, `mesh`, `references`. "Must be there"
is checked on the merged craft: one file can leave a key to another file.

| Key | Form | Must be there | Limits | What it is |
|---|---|---|---|---|
| `header.format` | `1` | yes, in each file | | The version of the format. |
| `header.includes` | list of file paths | | | The files that this file includes, read first, in this order. |
| `name` | text |  |  | The name of the vessel. The default is the stem of the top file. |
| `values` | map of named entries |  |  | Named numbers. Each is a number or a formula of other values. |
| `axes` | map of named entries |  |  | Named maps from the axes of a source to body axes. |
| `axes.<name>.forward` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` | yes |  | The axis of the source that points forward. |
| `axes.<name>.starboard` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` | yes |  | The axis of the source that points to starboard. |
| `axes.<name>.down` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` | yes |  | The axis of the source that points down. |
| `axes.<name>.origin_m` | `[x, y, z]` | yes |  | The point of the source, in its own axes and in metres, that is the origin of the axes of this file (as hs.cad.AxesMap.origin). |
| `sources` | map of named entries |  |  | Files of other tools: a Gomboc .foil file or a STEP file. |
| `sources.<name>.file` | file path | yes |  | The path of the source file. |
| `sources.<name>.axes` | name of an axes map, or an axes map |  |  | A STEP file: the name of an axes map or the map. |
| `sources.<name>.axes.forward` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` |  |  | The axis of the source that points forward. |
| `sources.<name>.axes.starboard` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` |  |  | The axis of the source that points to starboard. |
| `sources.<name>.axes.down` | one of `+x`, `-x`, `+y`, `-y`, `+z`, `-z` |  |  | The axis of the source that points down. |
| `sources.<name>.axes.origin_m` | `[x, y, z]` |  |  | The point of the source, in its own axes and in metres, that is the origin of the axes of this file (as hs.cad.AxesMap.origin). |
| `sources.<name>.at_m` | position: `[x, y, z]`, a point, or `{in, at_m}` |  |  | A .foil file: the place of the origin of the file, in the axes of this file. The default is the origin. |
| `sources.<name>.unit` | one of `mm`, `m`, `inch` |  |  | The length unit of a STEP file. |
| `body` | map | yes |  | The rigid body of the craft. |
| `body.mass_kg` | number or formula | yes | > 0 | The mass of the craft. |
| `body.cg_m` | position: `[x, y, z]`, a point, or `{in, at_m}` | yes |  | The centre of gravity. |
| `body.gyration_m` | `[x, y, z]` | one of `gyration_m`, `inertia_cg_kgm2` | > 0 | The radii of gyration about the centre of gravity, about x, y and z. The inertia is mass * k**2 on the diagonal. |
| `body.inertia_cg_kgm2` | three rows of three numbers | one of `gyration_m`, `inertia_cg_kgm2` |  | The inertia about the centre of gravity, by rows. |
| `servos` | map of named entries |  |  | Servos that turn a joint or a flap. |
| `servos.<name>.time_constant_s` | number or formula | yes | > 0 | The time constant. |
| `servos.<name>.limits_deg` or `servos.<name>.limits_rad` | `[low, high]` | yes |  | The lowest and the highest angle. |
| `shafts` | map of named entries |  |  | Shafts that turn a propeller. |
| `shafts.<name>.time_constant_s` | number or formula | yes | > 0 | The time constant. |
| `shafts.<name>.limits_revps` | `[low, high]` | yes |  | The lowest and the highest speed. |
| `frames` | map of named entries |  |  | Frames: a frame with no joint is fixed, one with a joint turns. |
| `frames.<name>.parent` | name of a frame |  |  | The parent frame. The default is body. |
| `frames.<name>.at_m` | position: `[x, y, z]`, a point, or `{in, at_m}` | yes |  | The origin of the frame, the pivot of its joint. Three numbers: from the origin of the parent frame. A point or {in, at_m}: a place in the axes of the file. |
| `frames.<name>.joint` | map |  |  | The joint: it turns the frame about an axis. |
| `frames.<name>.joint.axis` | `[x, y, z]` | yes |  | The axis of the joint. |
| `frames.<name>.joint.servo` | name of a servo | yes |  | The servo that turns it. |
| `frames.<name>.joint.mirror_command` | one of `symmetric`, `antisymmetric` |  |  | A joint of a mirrored piece: the axis of its port copy. `symmetric` (the default): (-ax, ay, -az), equal commands give mirror-image motions (two rake joints both lift the nose; two rudders turn in opposite directions). `antisymmetric`: (ax, -ay, az), equal commands give the opposite of the mirror image (two rudders both turn the craft the same way; not for a rake or an elevator joint: the two would pitch in opposite directions). |
| `parts` | map of named entries |  |  | The parts of the craft. |
| `parts.<name>.kind` | one of `foil`, `strut`, `pod`, `propeller`, `point_mass`, `radar` | yes |  | The kind of the part. |
| `parts.<name>.frame` | name of a frame |  |  | The frame that moves the part. The default is body. |
| `parts.<name>.stations` | file path |  |  | The table of the stations (CSV). Parts: foil, strut, pod. |
| `parts.<name>.from` | map |  |  | The source of the geometry. Parts: foil, strut, pod. |
| `parts.<name>.from.source` | name of a source | yes |  | The name of the source. |
| `parts.<name>.from.solid` | map |  |  | The solid of a STEP file, by its row of `hs cad solids`. |
| `parts.<name>.from.solid.bbox_min_m` | `[x, y, z]` | yes |  | The lowest corner of its box. |
| `parts.<name>.from.solid.bbox_max_m` | `[x, y, z]` | yes |  | The highest corner of its box. |
| `parts.<name>.from.solid.volume_m3` | number or formula | yes | > 0 | Its volume. |
| `parts.<name>.from.solid.faces` | whole number or formula | yes | >= 0 | Its number of faces. |
| `parts.<name>.from.incidence_deg` or `parts.<name>.from.incidence_rad` | number or formula |  |  | A .foil source: one turn of each station about its quarter-chord point, nose up, and of the source surface. The default is 0. |
| `parts.<name>.symmetric` | `true` or `false` |  |  | A foil through the centre plane: the table gives y >= 0. first, last and at() name the rows of the table (the starboard half); the eta of a flap goes over the whole foil. Parts: foil. |
| `parts.<name>.upper` | one of `up`, `down`, `port`, `starboard` |  |  | The upper side of the part. The rows must give this side. Parts: foil, strut. |
| `parts.<name>.lateral` | one of `+y`, `-y`, `+z`, `-z` |  |  | A part cut from a solid: the body axis of its stations. Parts: foil, strut. |
| `parts.<name>.flaps` | map of named entries |  |  | The flaps of a foil. Parts: foil. |
| `parts.<name>.flaps.<name>.servo` | name of a servo | yes |  | The servo that turns the flap. |
| `parts.<name>.flaps.<name>.hinge_x_over_c` | number or formula | yes | > 0 and < 1 | The hinge, as a fraction of the chord. |
| `parts.<name>.flaps.<name>.eta` | `[low, high]` |  | >= 0 and <= 1 | The span of the flap, from 0 to 1, along the rows: on a symmetric foil over the whole foil, from port to starboard. The default is [0, 1]. |
| `parts.<name>.nose_m` | position: `[x, y, z]`, a point, or `{in, at_m}` |  |  | The nose of the pod. Parts: pod. |
| `parts.<name>.shaft` | name of a shaft | for propeller |  | The shaft that turns the propeller. Parts: propeller. |
| `parts.<name>.diameter_m` | number or formula | for propeller | > 0 | The diameter. Parts: propeller. |
| `parts.<name>.position_m` | position: `[x, y, z]`, a point, or `{in, at_m}` | for propeller, point_mass, radar |  | The position of the part. Parts: propeller, point_mass, radar. |
| `parts.<name>.axis` | `[x, y, z]` |  |  | The thrust direction. The default is [1, 0, 0]. Parts: propeller. |
| `parts.<name>.curve` | file path |  |  | The open-water curve (CSV): columns J, KT and KQ or 10KQ. Parts: propeller. |
| `parts.<name>.wake_fraction` | number or formula |  | >= 0 and < 1 | The wake fraction w of the curve. The default is 0. Parts: propeller. |
| `parts.<name>.mass_kg` | number or formula | for point_mass | > 0 | The mass. Parts: point_mass. |
| `parts.<name>.boresight` | `[x, y, z]` |  |  | The beam direction. The default is down, [0, 0, 1]. Parts: radar. |
| `use` | map of named entries |  |  | Pieces placed in the craft. |
| `use.<name>.file` | file path | yes |  | The YAML file of the piece. |
| `use.<name>.at_m` | position: `[x, y, z]`, a point, or `{in, at_m}` | yes |  | The origin of the piece, in body axes. |
| `use.<name>.frame` | name of a frame |  |  | What `body` means inside the piece. The default is body. |
| `use.<name>.mirror` | `true` or `false` |  |  | Make the piece two times: as written (_stbd) and reflected (_port). |
| `mesh` | map |  |  | The mesh plan. |
| `mesh.dt_s` | number or formula | yes | > 0 | The time step. |
| `mesh.reference_speed_ms` | number or formula | yes | > 0 | The reference speed. |
| `mesh.speed_range_ms` | `[low, high]` | yes | > 0 | The lowest and the highest speed. |
| `mesh.parts` | map of named entries |  |  | Fields of the plan of a part that replace the counts. |
| `mesh.parts.<name>.chordwise` | whole number or formula |  | >= 1 | Rings along the chord. |
| `mesh.parts.<name>.max_ring_aspect` | number or formula |  | > 0 | The largest aspect of a ring. |
| `mesh.parts.<name>.tip_inset` | number or formula |  | >= 0 and < 1 | The free tip width over the strip width. |
| `mesh.parts.<name>.least_strips` | whole number or formula |  | >= 1 | The least number of strips. |
| `references` | map of named entries |  |  | Files of the whole craft (CAD or mesh) to measure the built parts against (hs distance) and to list (hs references). No part is made from them. |
| `references.<name>.file` | file path | yes |  | The path of the file: .stp, .step, .stl or .3dm. |
| `references.<name>.unit` | one of `mm`, `m`, `inch` | yes |  | The length unit of the file. |
| `references.<name>.axes` | name of an axes map | yes |  | The name of the axes map of the file. |
| `references.<name>.measure` | `true` or `false` |  |  | Measure the built parts against this reference. The default is true. |
| `references.<name>.match` | map of named entries, each a list of texts |  |  | For a foil, a strut or a pod (its final name): the names of the groups of the file that it is measured against. A name that the file gives two times gets #2, #3 in the order of the groups (the order of hs references). An empty list: the part is not measured against this reference. A part that is not here is measured against all groups. |
| `references.<name>.deflection_mm` | number or formula |  | > 0 | The largest distance of the triangles of a CAD file from its surface. The default comes from the size of the model. |

The kinds of table. The kind follows the part: typed stations (no `from`), a part
from a `.foil` source, a part cut from a solid, a pod, a propeller curve.

| Table | Columns that must be there | Optional columns | What it is |
|---|---|---|---|
| `stations` | `le_x_m`, `le_y_m`, `le_z_m`, `chord_m`, `section` | `twist_deg` or `twist_rad` | Typed stations, one row for each, in the order of the span. |
| `stations_gomboc` | `element`, one of `t`, `at_y_m`, `at_z_m` | `chord_m`, `section`, `twist_deg` or `twist_rad` | Stations on the elements of a .foil file. An empty optional cell takes the value of the source. |
| `stations_cad` | `station_m` |  | Stations of a part cut from a solid. |
| `pod` | `x_m`, `radius_m` |  | The stations of a pod: distance from the nose and radius. |
| `curve` | `J`, `KT`, one of `KQ`, `10KQ` | any other column (not read) | An open-water curve. |

<!-- end of the key reference -->

Names. A name of a thing cannot be a key of its own entry: a part cannot be named `kind`,
`frame`, `shaft`, `axis` or another key of a part; a frame cannot be named `parent`, `at_m` or
`joint`. `body` is the frame and the axes of the body. A value cannot have the name of a part, a
frame, a servo, a shaft or a source, or of a function of formulas (`sin`, `pi`...).

## 18. Limits

- **No check of units.** A formula can add metres and kilograms. A value with a wrong unit gives
  a wrong craft with no message. The unit at the end of each name is the only guard.
- **An override is silent.** A later file wins with no message. Use
  `hs describe <top> --overrides` to see each overridden value and the value that it replaces.
- **Indentation carries meaning.** The check of keys finds a slip that makes a wrong key. It does
  not find a key that lands in another map where it is valid.
- **Names that are refused:** a name with a capital letter; a name of a function or a constant of
  formulas; a thing with the name of a key of its own entry (section 17); a value with the name of
  a part, a frame, a servo, a shaft or a source; `body` as a frame or an axes map.
- **A Gomboc element with a twist law** in the `.foil` file is refused. Today each `.foil` file of
  the POC and of the MiniPOC has twist laws that are 0.
- **One section for a Gomboc part.** The rows of a part take one section of the source. A station
  where the section law of the file is between two sections is refused, unless the row gives a
  `section` cell (that row then has no distance to the source).
- **A fixed frame has no rotation.** A frame with no joint is parallel to its parent.
- **Not read yet:** IGES files. A source (a file that a part is made from) is a `.foil` file or
  a STEP file. An STL or a Rhino file can only be a reference. The craft has no hull part: a hull
  file can only be a reference.
- **Stations, not laws.** A part from a Gomboc file is the straight loft through its stations,
  not the spline of Gomboc. The import report gives the distance.
- **A reference is not a source.** No part is made from a reference, and a reference does not
  change the vessel. `hs check` does not open the file: the names of its groups are checked by
  `hs references` and `hs distance`.
- **A Rhino reference uses the meshes that Rhino stored.** Only a face that is its whole surface
  (not trimmed) is made from the exact surface: when it has no stored mesh, or when `match` names
  its group. A trimmed face with no stored mesh gives no triangle (a note names its group). Save
  the file in Rhino with its meshes.
- **The triangle budget.** A reference has at most 6 million triangles. A file over the budget
  is refused, not thinned: give a larger `deflection_mm` (a STEP file), or delete layers or
  objects in a copy of the file (a Rhino file). The error gives the counts.
- **The size of a file.** A STEP file (a source or a reference) over 150 MB and a Rhino file
  over 500 MB are refused before they are read: the reader holds the whole file in memory
  before it can count. Export only the parts to compare.
- **The distance has no sign.** `hs distance` does not tell inside from outside.
- **The distance goes one way.** `hs distance` measures from each vertex of the built part to
  the reference. A surface of the reference that no built vertex is near is not seen: a part
  that is shorter than its CAD (a foil that is too short at its tips) reads as right.
- **The tolerance of the triangles.** The triangles of a CAD reference are up to the deflection
  from the exact surface (1.024 mm for the MiniPOC STEP file). A difference under this value can
  come from the triangles, not from the craft.
- **The cap.** The cap applies only to a part that `match` does not limit. A part whose groups
  `match` names has each of its points in the numbers.
- **A flap moves no panel.** In the simulator a flap turns the normals of the rings behind its
  hinge; the panels do not move. `hs pose` prints how far the trailing edge of a flap would
  move (the mean of the lattice nodes on it), and the loft in the Rhino file is at zero angles.
- **The mirror.** A flap has no name in the vessel, so its `_stbd` or `_port` name shows nowhere.
  A mirrored propeller turns the same way as the one you wrote: the vessel has no direction of
  rotation.
