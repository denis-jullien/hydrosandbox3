# Write a craft

You write a craft as one Python file. The file makes the craft and gives the settings to solve
it. The `hs` command checks the file, meshes the craft and shows it. A short script trims the
craft and keeps the trim on disk, so that a second run reads it back.

This guide starts in the repository, installed as the README says ([Install and
test](../README.md#install-and-test)), and takes you to a craft of your own that trims. Then it
shows the two real crafts of the repository, the studio that shows a craft beside your editor,
the link of the editor Zed to the studio, and how to read a refusal. Each example is a real file
of the repository. A test (`tests/test_guide.py`) keeps each example true:

- A block under `File` is the whole file. A block under `Part of` is a part of the file.
- A block under `Run in a copy of` is a command and its output. You type the command at the
  root of the repository. The test runs it in a copy of that folder, so that it writes nothing
  into the repository. A line that starts with `$` is a command. The lines after it are lines
  of its output (`...` is a part that is not shown). `# exit 2` at the end of a command gives
  its exit code; with no such note the exit code is 0. The test runs each command and compares
  the exit code and the lines.
- A block under `Line for` is a line to add to a file of your own.
- `(GPU)` after the caption: the block needs a CUDA device. `(slow: ...)` says why the block
  takes more time.
- In an error message, the path of a file is in full. Here it is short.

Type the commands from the root of the repository: type `pixi run hs` for `hs`, and
`pixi run python` for `python`. Give the path of the craft file from the root, for example:

```bash
pixi run hs check examples/guide/boat/boat.py
```

From a folder outside the repository, give pixi the manifest of the repository (`<repository>`
is the folder of the repository):

```bash
pixi run --manifest-path <repository>/pixi.toml hs check boat.py
```

The axes are the body axes: +x forward, +y starboard, +z down. Each keyword has its unit at
the end of its name (`mass_kg`, `chord_m`). The units are SI, except where a name ends with
another unit: `limits_deg` is in degrees, `limits_revps` in revolutions per second.

Contents:

- [1. The smallest craft](#1-the-smallest-craft)
- [2. The file and its axes](#2-the-file-and-its-axes)
- [3. Parts, joints, flaps and actuators](#3-parts-joints-flaps-and-actuators)
- [4. Three kinds of shape](#4-three-kinds-of-shape)
- [5. Mass](#5-mass)
- [6. Parameters and load cases](#6-parameters-and-load-cases)
- [7. The solve settings and the mesh](#7-the-solve-settings-and-the-mesh)
- [8. A trim and the kept results](#8-a-trim-and-the-kept-results)
  - [Your own craft](#your-own-craft)
- [9. Sensitivities](#9-sensitivities)
- [10. References and distances](#10-references-and-distances)
- [11. Move the joints, see the craft in Rhino](#11-move-the-joints-see-the-craft-in-rhino)
- [12. Two real crafts](#12-two-real-crafts)
- [13. See the craft in the studio](#13-see-the-craft-in-the-studio)
  - [The studio in detail](#the-studio-in-detail)
- [14. Follow the craft in Zed](#14-follow-the-craft-in-zed)
  - [The link in detail](#the-link-in-detail)
- [15. Read a refusal](#15-read-a-refusal)

## 1. The smallest craft

A craft file is a Python file with a function `craft(p)` that makes the craft. It can also have
a function `solve(p)` that gives the settings that the craft is solved with. `hs check`,
`hs mesh` and `hs status` need `solve(p)`. This craft has a body and one foil.

File `examples/guide/smallest/smallest.py`:

```python
"""The smallest craft: a body and one foil. The first craft of the guide `docs/write-a-craft.md`.
It is not a real boat: its numbers are plain values made for the guide.

Axes of this file: the body axes. x forward, y to starboard, z down, metres.
"""

import hydrosandbox as hs


def craft(p: hs.Params) -> hs.Craft:
    """The craft: a foil of two sections, from port to starboard, 0.5 m below the origin."""
    del p
    naca = hs.Airfoil.naca4("4412")
    wing = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.5), 0.12, naca),
                                     hs.Section((0.0, 0.4, 0.5), 0.12, naca)))
    return hs.Craft("smallest", axes=hs.Axes.BODY, parts=[wing],
                    body=hs.Body(20.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.5, 0.5)))


def solve(p: hs.Params) -> hs.Solve:
    """The settings of the solve: a time step of 5 ms, 6 m/s, from 4 to 8 m/s."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0))
```

- The foil is a list of sections, `hs.Section(le_m, chord_m, airfoil)`. `le_m` is the leading
  edge in metres, and `chord_m` is the chord in metres. Here the foil has two sections: one at
  0.4 m to port, one at 0.4 m to starboard. Between two sections the surface is a straight
  blend of the two.
- The body is 20 kg, with its centre of gravity at the origin. `gyradius_m` gives the radius of
  gyration about each body axis, in metres.
- `axes=hs.Axes.BODY` says that the numbers of the file are in body axes (section 2).
- The solve has a time step of 5 ms, a speed range of 4 to 8 m/s and a reference speed of
  6 m/s (section 7).

Check the craft:

Run in a copy of `examples/guide/smallest/`:

```console
$ hs check examples/guide/smallest/smallest.py
examples/guide/smallest/smallest.py (craft file, the values written in the craft file)
gate                  part  result  value      limit
...
all gates passed
```

`hs check` loads the file, makes the mesh of the craft and runs the gates of the mesh. A gate
is a check of the mesh: it reports a fault, and it does not repair the mesh. The first line
names the file and the source of the values of the parameters. Then each gate has one row for
each lifting part. The last line says that all gates passed.

The exit code of `hs check` is 0 when all is good, 1 when a gate fails, and 2 for an error
(section 15). Add `--json` to get one JSON document in place of the text. The README gives each
command, its options and its exit codes: [The `hs` command](../README.md#the-hs-command).

## 2. The file and its axes

`hs.load(path)` runs the craft file. Then it calls `craft(p)`, and `solve(p)` when the file has
it. It gives an `hs.Loaded`: `loaded.craft`, `loaded.solve` and `loaded.params`. Each command
of `hs` loads the file in this way.

Nothing happens at import. Put only names at the top of the file: the functions, an airfoil, a
path. `hs.load` refuses a file that makes an `hs.Craft` at its top: a craft is made only by
`craft(p)`. `p` gives the parameters of the craft (section 6). The smallest craft asks for none,
so it deletes `p`.

Part of `examples/guide/smallest/smallest.py`:

```python
    return hs.Craft("smallest", axes=hs.Axes.BODY, parts=[wing],
                    body=hs.Body(20.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.5, 0.5)))
```

`axes=` is necessary. `hs.load` refuses a craft with no `axes=`, because the file must say in
which axes its numbers are written. `hs.Axes.BODY` is the body axes: +x forward, +y starboard,
+z down.

A file in the axes of a CAD model gives these axes in words. `hs.Axes(forward, starboard,
down)` names the axis of the file that is body forward, body starboard and body down. For a CAD
model with x forward, y to port and z up, write `hs.Axes("+x", "-y", "-z")`. A mirror is not a
rotation, so it is refused.

- The craft turns each place, direction and axis of the file to body axes, by index and sign.
  The numbers stay exact.
- The origin does not move: the body origin is the origin of the file.
- The commands and the results are in body axes.

The rules of the turn (what is turned and what is not, the objects of the file and of the craft)
are in the README: [A craft written in the axes of its CAD
model](../README.md#a-craft-written-in-the-axes-of-its-cad-model).

A limit: a craft file is one Python file. An import of another file of its folder is not
supported. Put the helpers of a craft in the craft file.

## 3. Parts, joints, flaps and actuators

This boat has a front foil with a flap, two struts, and an aft unit that turns and rakes. It is
not a real boat: its numbers are plain values made for the guide.

File `examples/guide/boat/boat.py`:

```python
"""The boat of the guide `docs/write-a-craft.md`: a small foiling boat with a front foil on two
struts, and an aft unit (a rudder, an elevator and a propeller) that turns and rakes. It is not
a real boat: its masses, spans and sections are plain values made for the guide.

Axes of this file: the body axes. x forward, y to starboard, z down, metres. The origin is the
body origin.
"""

import hydrosandbox as hs

NACA = hs.Airfoil.naca4("0012")


def craft(p: hs.Params) -> hs.Craft:
    """The boat. `p` gives one parameter: the mass of the body."""
    mass_kg = p.number("mass_kg", 30.0, low=25.0, high=40.0)

    # The front foil, from port to starboard, with a flap on its whole span.
    flap = hs.Flap("flap", 0.75, limits_deg=(-10, 10))  # the hinge at 75 % of the chord
    front_foil = hs.Foil("front_foil", flaps=(flap,),
                         sections=(hs.Section((0.05, -0.5, 0.6), 0.12, NACA),
                                   hs.Section((0.05, 0.5, 0.6), 0.12, NACA)))
    # The starboard strut stands on the front foil. The port strut is its reflection.
    strut_stbd = hs.Strut("strut_stbd", ends_on={"last": front_foil},
                          sections=(hs.Section((0.06, 0.3, 0.0), 0.08, NACA),
                                    hs.Section((0.06, 0.3, 0.6), 0.08, NACA)))
    strut_port = hs.reflected(strut_stbd, name="strut_port")

    # The aft unit: a yaw joint that carries a rake joint. The rudder, the elevator and the
    # propeller are on the rake joint.
    yaw = hs.Joint("yaw", at_m=(-0.8, 0.0, 0.0), axis=(0.0, 0.0, 1.0), limits_deg=(-20, 20))
    rake = hs.Joint("rake", at_m=(-0.8, 0.0, 0.05), axis=(0.0, 1.0, 0.0), limits_deg=(-5, 5),
                    parent=yaw)
    elevator = hs.Foil("elevator", on=rake,
                       sections=(hs.Section((-0.82, -0.25, 0.6), 0.07, NACA),
                                 hs.Section((-0.82, 0.25, 0.6), 0.07, NACA)))
    rudder = hs.Strut("rudder", on=rake, ends_on={"last": elevator},
                      sections=(hs.Section((-0.8, 0.0, 0.05), 0.06, NACA),
                                hs.Section((-0.8, 0.0, 0.6), 0.06, NACA)))
    prop = hs.Propeller("prop", position_m=(-0.8, 0.0, 0.5), diameter_m=0.1,
                        limits_revps=(0, 80), on=rake)

    # A battery on a fixed tray.
    tray = hs.Mount("tray", at_m=(0.2, 0.0, -0.1))
    battery = hs.PointMass("battery", 4.0, position_m=(0.2, 0.0, -0.1), on=tray)

    return hs.Craft(
        "boat",
        axes=hs.Axes.BODY,
        body=hs.Body(mass_kg, cg_m=(-0.1, 0.0, -0.2), gyradius_m=(0.3, 0.6, 0.6)),
        parts=[front_foil, strut_stbd, strut_port, elevator, rudder, prop, battery],
        # The yaw joint and the flap move with a first-order lag. The rake joint and the
        # propeller have no actuator: each follows its command at once.
        actuators=[hs.FirstOrder("helm", drives=yaw, time_constant_s=0.05),
                   hs.FirstOrder("flap_drive", drives=flap, time_constant_s=0.05)],
    )


def solve(p: hs.Params) -> hs.Solve:
    """The settings that the boat is solved with: a time step of 5 ms, 6 m/s, from 4 to 8 m/s.
    No drag tables (`tables=None`): the trim has no section drag. The engine is the default, the
    GPU."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0), tables=None)
```

Each place is in the axes of the file, with each joint at zero angle.

- **Foils and struts.** `hs.Foil` and `hs.Strut` are lists of sections along the span. Give a
  foil from port to starboard: then its upper side is up. `strut_stbd` goes from its top
  down. Its reflection `strut_port` goes from its bottom up: a reflection reverses the order of
  the sections.
- **A flap.** `hs.Flap("flap", 0.75, limits_deg=(-10, 10))` is a flap with the name `flap`, its
  hinge at 0.75 of the chord, and a travel of -10 to 10 degrees. With no `eta=` and no
  `span_m=` and no `elements=` it is on the whole span of the foil. `eta=(from, to)` puts it on a
  part of the span: fractions of the length of the leading-edge line. `span_m` and `elements` are
  for a foil of a `.foil` file (section 4): a typed foil refuses them. Give one of the three.
- **A junction.** `ends_on={"last": front_foil}` says that the last end of the strut stands on
  the front foil. The mesh joins the two lattices there. A declared end that is more than 0.05
  of its chord from the other part is refused: the message gives the distance. An end that is
  this near another part and has no `ends_on` is a free tip: the mesh gives a warning
  (`hs.JunctionWarning`) that names the two parts. The rule is in the README, "Strip layout"
  under [Validation](../README.md#validation).
- **A fairing at a joint.** `faired_ends=("last",)` on a strut says that the real boat has a
  fairing or a bulb at this end. With `ventilation="on"` the air of the strut then does not go
  to the foil. It adds no shape, no drag and no lift. The evidence and the limits are in
  [ventilation](validation/ventilation.md), "Air of a strut and its foil".
- **A stated gap.** A real file can have a strut that stops before the foil (for example, the
  part between them is inside a torpedo). `end_gap_m={"last": 0.06}`, with
  `ends_on={"last": elevator}`, says that the last end continues straight along its span, with
  the section of the end, until it meets the elevator: by 0.06 m at most. An end that passes
  through the other part is cut back to it in the same way. The end is then not refused at more
  than 0.05 of its chord. The mesh moves the end onto the other part by the
  measured length (`moved` in the `junction` line, and `continued` in `hs.describe` with a
  solve). A break or a station of the other part is the place of the end only when it is not
  more than 0.05 of the end chord from the continued end, so a long stated gap does not move
  the end onto a far break. With no break or station that near, the place is the station of
  the other part under the foremost point of the continued end that is over the other part
  (the first point from the leading edge whose line along the span meets the other part). So
  a port and a starboard strut that are a mirror get places that are a mirror. The nodes of
  the end row aft of that point move sideways onto that station (on the POC front struts by
  up to 10.7 mm). This rule has no source (Denis 2026-12-21). The stated length must reach each
  node of the end row (the lattice) that is over the other part: a node whose line along the
  span meets the other part. A node aft of the trailing edge of the other part asks for no
  length. An end that needs more than the stated length is refused by the mesh with the length
  along the span that the farthest of these nodes needs, so one correction is enough. Write the
  smallest round value above the length in the refusal, not above the distance to the other
  part: the two differ when the end is not square to the other part. Do not use the `moved` of
  the `junction` line for this: it can be smaller than the length that the nodes need, and a
  value just above it is refused (on the POC front struts at 5 degrees of incidence: `moved`
  0.1973 m, the refusal 0.2011 m). Put the measured value in a comment. Give a length only for
  an end of `ends_on`. An end with a stated length that meets the other part, but with no node
  of its end row over the lattice of the other part (for example, over the free tip width of a
  foil) and with no other part joined on it, is refused by the mesh: it would get no junction.
  An end with no stated length gets the note "no lattice of another part under it" in this
  case, and no error.
- **The other side.** `hs.reflected(strut_stbd, name="strut_port")` gives the reflection of the
  starboard strut about the plane y = 0. It works on a foil or a strut of typed sections.
  Give a name to the reflection. The rules (the names of the flaps and joints, the ends, the
  axes) are in the README: [A craft defined in Python](../README.md#a-craft-defined-in-python).
- **Joints.** `hs.Joint(name, at_m, axis, limits_deg=...)` is a revolute joint. `at_m` is its
  pivot and `axis` its axis. The angle is positive by the right-hand rule about the axis. The
  rake joint has `parent=yaw`: it turns with the yaw joint. Its `at_m` is in the axes of the file
  too, not relative to its parent.
- **On a joint.** `on=rake` puts the elevator, the rudder and the propeller on the rake joint.
  They move with the rake joint, and so with the yaw joint. A part with no `on=` is fixed to the
  body. `hs.Mount` is a fixed frame (section 5).
- **A propeller.** `limits_revps=(0, 80)` is the speed range of the propeller, in revolutions
  per second.
- **Actuators.** `hs.FirstOrder(name, drives=..., time_constant_s=...)` is a first-order lag on
  the command of what it drives. `rate_limit=...` is its largest rate (rad/s, or rev/s^2 for a
  propeller), the ramp of a motor drive. A thing with no actuator follows its command at once, inside
  its travel: here the rake joint and the propeller.
- **Commands.** Each joint, flap and propeller has a command, `<name>_cmd`. An actuator that
  drives several things gives one command, `<actuator name>_cmd`.

`hs describe` lists the parts, the frames, the controls and the signals of the craft:

Run in a copy of `examples/guide/boat/`:

```console
$ hs describe examples/guide/boat/boat.py
craft: boat
...
controls (4):
  control   unit   limits                   drives  actuator
  yaw_cmd   rad    -0.349066 to 0.349066    yaw     helm
  flap_cmd  rad    -0.174533 to 0.174533    flap    flap_drive
  rake_cmd  rad    -0.0872665 to 0.0872665  rake    - (at once)
  prop_cmd  rev/s  0 to 80                  prop    - (at once)
...
```

The craft keeps each angle in radians: 10 degrees is 0.174533 rad. `- (at once)` marks a
command with no actuator.

### A moving panel

A moving panel is a span range of a foil that turns as one piece about a pivot line: an
all-moving surface, not a flap. Give it on a foil of sections, by the indices of its first and
last section, for example an elevator with two panels at its tips:

- `hs.Foil("elevator", sections=..., panels=(p, s))`, with
  `p = hs.MovingPanel("elevator_p", 0.25, sections=(0, 1), limits_deg=(-20, 20))` and
  `s = hs.MovingPanel("elevator_s", 0.25, sections=(5, 6), limits_deg=(-20, 20))`.
- `0.25` is the pivot, a fraction of the chord. The pivot line goes through that point of the
  first and the last section of the panel.
- A panel has a command, `<name>_cmd`, and an angle and a rate, as a flap. A positive angle
  moves the trailing edge toward the lower side.
- A foil has flaps or panels, not both. Two panels can share a section; they cannot overlap. A
  foil from a `.foil` file or a solid takes no panel.

The limit: the panel turns only the normals of its rings (a small-angle rule). Its corners, its
trailing edge and the start of its wake stay at 0 degrees, and the panel stays joined to the
rest of the foil at each angle. At 20 degrees the trailing edge of a panel root is about a
quarter of its chord from its real place. No source gives the error of this rule.

## 4. Three kinds of shape

A foil or a strut gets its shape in one of three ways:

- **Typed sections**, as the boat above: each section has its leading edge, its chord and its
  airfoil.
- **The elements of a Gomboc `.foil` file**: the shape follows the laws of the file.
- **A solid of a STEP file**: the mesh cuts the solid.

**Your own typed sections.** `hs.Airfoil.naca4("4412")` makes a NACA section.
`hs.Airfoil.from_dat(path)` reads a `.dat` file in Selig or in Lednicer order; a first line
that is not two numbers is the name. `hs.Airfoil.from_points(name, xy)` takes a loop of points
of shape (n, 2) in Selig order, in any position and size. `from_dat` reads a relative path from
the current folder, not from the folder of the craft file: in a craft file, give
`Path(__file__).parent / "my.dat"`.

The incidence of a typed section is `twist_rad` of `hs.Section`. It turns the chord about the
leading edge, right-hand about the span direction: a positive twist moves the trailing edge
toward the lower side. For example, a foil from port to starboard (its upper side up) with
`twist_rad=math.radians(2)` and a chord of 0.12 m has its trailing edge 4.2 mm below its
leading edge: the nose is up.

**A `.foil` file.** The MiniPOC reads its front foil, its struts and its aft units from two
`.foil` files:

Part of `vessels/minipoc/minipoc.py`:

```python
def front_parts(file: hs.FoilFile, incidence_deg: float) -> tuple[hs.Foil, list[hs.Part]]:
    """The front foil and its two struts: the whole front file, both sides, as it is (the file
    is not symmetric)."""
    flaps = tuple(
        hs.Flap(f"flap_{side.lower()}", limits_deg=(-7, 15),     # FrontFoil2Flap.bic:92-93
                # The hinge: that of the file. The stops: FrontFoil2Flap.bic:8-9, 149-165,
                # from the inboard end of each element, along its leading edge.
                span_m={f"WingIB{side}": (0, 0.327), f"WingOB{side}": (0, 0.182)})
        for side in ("Port", "Stbd"))
    wing = file.foil("front_foil", incidence_deg=incidence_deg, flaps=flaps,
                     elements=("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"))
    return wing, [wing, file.strut("front_strut_port", "StrutPort", ends_on={"last": wing}),
                  file.strut("front_strut_stbd", "StrutStbd", ends_on={"last": wing})]
```

- `hs.FoilFile(path, at_m)` reads the file. `at_m` is the place of the origin of the file, in
  the axes of the craft file. A relative path is read from the folder of the craft file.
- `file.foil(name, elements=...)` makes a foil from elements of the file, in the order of the
  span. Here the four elements of the wing, from port to starboard. `file.strut(name, element)`
  makes a strut.
- An element whose span runs against the order of the part (its end at `t = 1` meets the
  element before it) is correct: HS finds its direction from its ends. Gomboc sets the flag
  `IsSectionFlipped` on such an element, for example `WingOBPort` of the POC front file. HS
  accepts the flag only on an element that runs against the span order of a part of 2 or more
  elements, and not on a reflection; the flag changes nothing in the shape. A flag on an element
  that runs with the span, on a part of one element or on a reflection is refused: give the
  elements in an order of the span in which each flagged element that is not a reflection runs
  against it (list a foil from port to starboard to have its upper side up).
- `incidence_deg` turns each element about its quarter-chord line. A positive incidence moves
  the trailing edge toward the lower side: for a foil from port to starboard, the nose goes up.
- A flap gives its place by `span_m`: for each element, a range in metres along the leading
  edge, from the end of the element that is nearer to the plane y = 0. So the stops of Gomboc go
  in as they are, the same on the port and on the starboard element.
- A flap gives its place by `elements`: the names of whole elements, for example
  `elements=("WingOBPort", "WingIBPort")`, or one name as a text. The elements must be neighbours
  along the span; the order of the names does not matter (the record sorts them). The range is the range of the breaks, so it is exact at each incidence of the
  part (a length in metres of an element can change with the incidence). Give one of `eta`,
  `span_m` and `elements`.
- A flap with no hinge takes the hinge of the file.
- At each joint of two elements the shape must be continuous: the leading edges, the trailing
  edges and the chords agree to 1e-9 m, and the lateral directions to round-off. A real file can
  have joints that are not exact. Then `file.foil(...)` and `file.strut(...)` can declare a
  tolerance: `joint_gap_m` (the largest gap of the edges and the largest difference of the
  chords, in metres) and `joint_angle_deg` (the largest turn of the lateral direction, in
  degrees). The refusal of a joint gives the measured value; after the load
  `part.shape.joint_measures` gives the values of each joint. Write the smallest round value
  above the measured value, with the measured value in a comment. For example, the two halves
  of the elevator of the POC aft file are 1.26e-5 m apart at 0.0304 degrees: write
  `joint_gap_m=2e-5` and `joint_angle_deg=0.05`, with the two measured values in the comment.
  At the joint the shape takes the section of the element after it: there is no blend. The
  node line of the lattice at such a joint takes the element on the side of the middle of the
  part: of `n` elements, the joint `j` (counted from 1 in the order of the span) takes the
  element before it when `2 j > n`, else the element after it. So a wing that is a mirror about
  its middle gets a mirror lattice. This is a mesh rule with no source. At such a joint the
  node line and the shape can differ by the declared values. Each
  joint inside the tolerance and above the strict values gives a build note in the mesh report
  and in `hs.describe` (with a solve). A value
  that is too large lets a real fault of the file through (a wrong order of the elements, a
  kink of the dihedral) with a note only. With an incidence, a joint at an angle also moves the
  two leading edges apart, so it needs `joint_gap_m` too.

The aft unit is a function that the craft calls two times, one time for each side:

Part of `vessels/minipoc/minipoc.py`:

```python
def aft_unit(side: str, y_m: float) -> tuple[list[hs.Part], hs.Joint, hs.Joint]:
    """A rudder with its elevator, on a yaw joint that carries a rake joint. The pivot is the
    origin of the aft file (XRud, YRud, ZRud: "rotation centre measured in Rhino",
    Parameters.bic:113-117). The two sides have the same yaw axis, so equal yaw commands turn
    both rudders the same way. The yaw axis points up in these axes: a positive yaw angle turns
    the leading edges to port. The earlier typed MiniPOC had the axis down, so a yaw angle
    here is the negative of its yaw angle."""
    file = hs.FoilFile(AFT, at_m=(0.084641, y_m, 0.066301))     # Parameters.bic:114, 117
    yaw = hs.Joint(f"yaw_{side}", at_m=file.at_m,
                   axis=(0.013361, 0.0, 0.154423),               # AftFoil03.bic:10
                   # States.bic:39 (Helm -15 to 15). The old plant and the earlier typed
                   # MiniPOC have +-30 (physical.py:56, the servo scales the helm to +-30).
                   limits_deg=(-15, 15))
    rake = hs.Joint(f"rake_{side}", parent=yaw, at_m=file.at_m,
                    axis=(0, -1, 0),                             # AftFoil03.bic:96
                    limits_deg=(-4, 10))                         # AftFoil03.bic:66
    elevator = file.foil(f"elevator_{side}", on=rake,
                         elements=("AftElevatorPort", "AftElevatorStbd"))
    return ([elevator,
             file.strut(f"rudder_{side}", "AftStrut", on=rake, ends_on={"last": elevator},
                        # The real boat has a fairing at this joint (Denis, 2026-12-27). Its
                        # shape is not here; this only stops the air of the rudder.
                        faired_ends=("last",))],
            yaw, rake)
```

One aft file is placed two times, at two places. The joints of each side have the name of the
side. The pivot of the joints is the origin of the aft file (`file.at_m`).

**A solid of a STEP file.** The kitefoil cuts its front wing, its stabiliser and its mast from
the solids of one STEP file:

Part of `vessels/kitefoil/kitefoil.py`:

```python
    file = hs.SolidFile(STEP, hs.Placement(unit="mm"))  # the CAD model: these axes, millimetres
    wing = file.foil("front_wing", "Skin mit Leitprofilen[1]")
```

- `hs.SolidFile(path, placement)` names the STEP file and its place. `hs.Placement(at_m, axes,
  unit)` gives the place of the origin of the file and its axes, against the axes of the craft
  file, and the unit of the file. Here the file is in the axes of the craft file, at its origin,
  in millimetres.
- A file in the axes of the craft file takes no `axes=`. Do not give its placement the `hs.Axes`
  of the craft file: the load accepts it, and the file is then turned against the craft. For
  the axes of the MiniPOC, `hs.Axes("+x", "-y", "-z")`, the turn is 180 degrees about x, and no
  check refuses it.
- `file.foil(name, solid)` makes a foil from the solid of that name. A flap on a solid part must
  give its hinge.
- `hs cad solids` (section 12) lists the solids of the file with no names. To find a name, give
  a name that the file does not have: `hs check` refuses it, and its message lists the names of
  the solids, in the order of the table. A solid with no name gets the name `shape_<n>`, with
  `n` from 1 (the column `solid` of the table counts from 0).
- To make the part does no CAD work. The mesh opens the file and cuts the solid. The solve
  chooses the cuts so that the blend between two cuts is near the solid; the gate
  `source_distance` measures the blend against the solid.
- The cuts take time. The first build of the kitefoil cuts its file 217 times, for about one
  minute. A command keeps the cuts in its default folder (section 8), so the next build
  reads them. In Python, give `store=hs.Store(folder)`.

The README gives the rules of each kind: [A part from a `.foil`
file](../README.md#a-part-from-a-foil-file) and [A part cut from a
solid](../README.md#a-part-cut-from-a-solid).

## 5. Mass

The mass of the craft is the body and its point masses.

Part of `examples/guide/boat/boat.py`:

```python
        body=hs.Body(mass_kg, cg_m=(-0.1, 0.0, -0.2), gyradius_m=(0.3, 0.6, 0.6)),
```

`hs.Body(mass_kg, cg_m, gyradius_m=...)` takes the mass in kg, the centre of gravity in metres,
and the radius of gyration about each body axis in metres. The inertia about each axis is the
mass times the square of its radius. In place of the radii, give the inertia tensor about the
centre of gravity, `inertia_cg_kgm2=`, in kg m². Give one of the two. The kitefoil gives the
tensor:

Part of `vessels/kitefoil/kitefoil.py`:

```python
    return hs.Body(mass_kg=mass, cg_m=(float(cg[0]), float(cg[1]), float(cg[2])),
                   inertia_cg_kgm2=(rows[0], rows[1], rows[2]))
```

A point mass is a part:

Part of `examples/guide/boat/boat.py`:

```python
    # A battery on a fixed tray.
    tray = hs.Mount("tray", at_m=(0.2, 0.0, -0.1))
    battery = hs.PointMass("battery", 4.0, position_m=(0.2, 0.0, -0.1), on=tray)
```

`hs.PointMass(name, mass_kg, position_m, on=...)` is a mass of 4 kg at a point. `on=` puts it on
a mount or a joint, as each part. On a joint it moves with the joint. `hs.Mount(name, at_m)` is
a fixed frame.

## 6. Parameters and load cases

A parameter is a number of the craft file that you can change from outside the file.

Part of `examples/guide/boat/boat.py`:

```python
    mass_kg = p.number("mass_kg", 30.0, low=25.0, high=40.0)
```

`p.number(name, value, low=..., high=...)` gives the value of the parameter `mass_kg`. With no
other source, the value is the written value, 30. A value outside 25 to 40 is refused. A
parameter has no unit of its own: give its unit at the end of its name.

The params file keeps named sets of values for one craft file. A set is a load case. The
params file has the name of the craft file, with `.params.json` in place of `.py`:

File `examples/guide/boat/boat.params.json`:

```json
{
  "use": "heavy",
  "sets": {
    "heavy": {
      "mass_kg": 34.0
    },
    "light": {
      "mass_kg": 28.0
    }
  }
}
```

`use` names the set in use: `hs.load(path)` and each command take it. In Python,
`hs.load(path, params="light")` takes another set by its name. The commands have no option to
choose a set. The first line of the output of `hs check`, `hs mesh`, `hs status`,
`hs references`, `hs distance`, `hs pose` and `hs export rhino` names the set. `hs describe`
lists each parameter:

Run in a copy of `examples/guide/boat/`:

```console
$ hs describe examples/guide/boat/boat.py
...
parameters (1), from the set 'heavy' of the params file:
  parameter  value  range     written
  mass_kg    34     25 to 40  30
```

Write the file by hand, or with `hs.write_params(path, hs.ParamSets(sets, use=...))`: `path` is
the path of the craft file, and the function writes the params file beside it. The rules of the
file and of the load are in the README: [Parameters and the params
file](../README.md#parameters-and-the-params-file).

## 7. The solve settings and the mesh

The settings of the solve are not a part of the craft. `solve(p)` gives them:

Part of `examples/guide/boat/boat.py`:

```python
def solve(p: hs.Params) -> hs.Solve:
    """The settings that the boat is solved with: a time step of 5 ms, 6 m/s, from 4 to 8 m/s.
    No drag tables (`tables=None`): the trim has no section drag. The engine is the default, the
    GPU."""
    del p
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0), tables=None)
```

- `dt_s` is the time step, in seconds. It sets the chordwise count of the lattice of each
  lifting part: about the mean chord divided by the distance of one time step at the reference
  speed, from 2 to 12.
- `reference_speed_ms` is the speed of the chordwise rule above, in m/s. `speed_range_ms` is
  the range of speeds of the use of the craft.
- A foil has 16 strips or more along its span, a strut 8 or more. To give other counts to one
  part, write `hs.Solve(...).with_part("front_foil", least_strips=32)`, or give `hs.PartMesh`
  in `parts=` ([Use from Python](../README.md#use-from-python)). The 16 strips are not
  converged on the front foil of the MiniPOC: see [Known limits](../README.md#known-limits).
- `tables=None`: no drag table, so a trim has no section drag. `engine` is `"warp"` (the GPU,
  the default) or `"reference"` (the CPU, slow).
- The other settings (the wake, the density, the viscosity, the transition, the cuts of a
  solid) are in the docstring of `hs.Solve` and in [`docs/interface.md`](interface.md).

**The free surface.** `free_surface` of `hs.Solve` sets the calm water. The default is
`"wave"`: the image of the flow about the calm water, the cut of each part at the waterline and
the steady wave part of the foils. A craft that flies is always near the surface, so this is the
default. The other values are `"image"` (the image and the cut, no wave part) and `"none"`
(unbounded water: no surface; the validation wings use it). With `"wave"` or `"image"` you
must give the height of the craft above the water:

- A trim needs the pin `hs.flight.height`: the height of the body origin above calm water, in
  m, positive up (section 8). With no height the trim stops with `hs.InvalidDefinition`, and
  the message names `hs.flight.height`.
- A captive or a prescribed case needs `pose=`, a map of `hs.flight.height` (m),
  `hs.flight.pitch` and `hs.flight.roll` (rad). For a prescribed case it is the start pose. A
  captive case gives its incidence with the pitch, not with a vertical velocity: the case is
  level. At a pitch `p` and a speed `U`, give the surge `U cos(p)` and the heave `U sin(p)`. A
  captive case with a vertical velocity in the earth frame is refused, and the message gives the
  pitch and the heave to use.
- With `"wave"`, the build reads the wave table (about 250 MB, one file for all crafts) from
  `~/.cache/hydrosandbox/wave/`. A new machine makes it one time (about 20 minutes on 22 CPU
  cores). With no table, the build stops and its message gives the command:

```bash
pixi run python scripts/make_wave_table.py --grid full   # the wave table, one time
```

- A part above the water is dry and has no load. A foil that cuts the surface, a part nearer to
  the surface than a quarter of its chord and a wave value outside the table give health lines.
- A saved solve document with no `free_surface` field (a file of before the free surface) reads
  as `"none"`, so its kept results stay current.

`hs check` meshes the craft and runs the gates. `hs mesh` also writes the mesh for ParaView
(`.vtp` files and `index.json`) into the folder of `--out`. The ParaView files are in display
axes: x forward, y to port, z up. They are not body axes; `index.json` names this frame:

Run in a copy of `examples/guide/boat/`:

```console
$ hs check examples/guide/boat/boat.py
examples/guide/boat/boat.py (craft file, the set 'heavy' of the params file)
gate                  part        result  value      limit
...
step_ratio            rudder      pass    0.6667     0.5 to 2 at U = 4 and 8 m/s
junction: strut_stbd end 1 on front_foil line 13, moved 0.000 mm, lean 0.00 deg
junction: strut_port end 0 on front_foil line 3, moved 0.000 mm, lean 0.00 deg
junction: rudder end 1 on elevator line 8, moved 0.000 mm, lean 0.00 deg
all gates passed
$ hs mesh examples/guide/boat/boat.py --out build/guide/mesh
examples/guide/boat/boat.py (craft file, the set 'heavy' of the params file)
build/guide/mesh/lattice_front_foil.vtp
...
build/guide/mesh/index.json
```

- `step_ratio` is the distance of one time step divided by the mean chord of the trailing rings
  of the lattice, at the two ends of the speed range. It must be from 0.5 to 2.
- A `junction` line gives each end that `ends_on` declares. `end 0` is the first end of the
  part (its first section), `end 1` the last end. `line 13` is the line of the lattice of the
  other part that the end is on. `moved` is the largest move of a node of the end onto the
  other part. `lean` is the largest change of angle of the end row by that move. `strut_port`
  has `end 0`, because the reflection reversed its sections.
- The gates are listed in the README: [Gates](../README.md#gates).
- `--out` is necessary: no command writes into the repository by default. `build/` is not in
  git.

**A gate that fails.** `hs check` shows `FAIL` in the row of the gate, the message of the gate
below the table, and `<n> gate result(s) failed` as its last line. Its exit code is 1. In
Python, `hs.mesh` raises `hs.GateFailed`, and its message gives each failed gate with its
message. So a script such as `trim.py` (section 8) stops there. No gate repairs the mesh: change
the craft or the solve. When `step_ratio` fails, change `dt_s`, make `speed_range_ms` narrower,
or give that part another chordwise count: `hs.Solve(...).with_part("rudder", chordwise=n)`.

**The drag tables.** The MiniPOC solves with section drag. It takes a drag table for each
airfoil of the craft from the store (section 8):

Part of `vessels/minipoc/minipoc.py`:

```python
        speed_range_ms=(4.5, 8.0),
        tables="kept")                 # the drag tables of the store
```

`hs check` does not need the tables: it makes the mesh only.

Run in a copy of `vessels/minipoc/`:

```console
$ hs check vessels/minipoc/minipoc.py
vessels/minipoc/minipoc.py (craft file, the values written in the craft file)
...
all gates passed
```

A build (`hs.build`, section 8) needs the tables. A build with a missing table stops with
`hs.MissingKeys`, and its message gives the command that makes the tables. Run that command,
then build again:

```bash
pixi run -e tables make-tables <jobs file>   # NeuralFoil, in the pixi environment tables
```

Before a build, `hs.tables_needed(craft, solve, store=store)` lists the tables that the store
does not keep. The build writes the jobs file in the store folder.

A table is made one time, and the store keeps it. The README gives the key of a table and the
limits: [The drag tables step](../README.md#the-drag-tables-step).

## 8. A trim and the kept results

A trim is the steady state of a straight flight. A store keeps the results that take time, so
that a second run reads them. This script trims the boat and keeps the trim:

File `examples/guide/boat/trim.py`:

```python
"""Trim the boat of the guide `docs/write-a-craft.md` at 6 m/s, and keep the trim in a store.

Run it from the root of the repository, with the store folder as its one argument:

    pixi run python examples/guide/boat/trim.py build/guide/kept

It loads `boat.py` with the set in use of `boat.params.json`, meshes and builds the boat, and
trims it straight ahead at 6 m/s with the yaw and the flap at 0, the body origin 0.45 m above
calm water (the foils 0.15 m deep). The trim solves the pitch and the rake. The propeller has no
open-water record, so the trim gives the thrust that it needs. A second run reads the trim from
the store. Last, it prints the state of the kept trim for the set `light`. It needs a CUDA
device (the default engine).

The axes are the body axes. The script prints only words and rounded numbers.
"""

import math
import sys
from pathlib import Path

import hydrosandbox as hs

BOAT = Path(__file__).with_name("boat.py")


def trim_line(craft: hs.Craft, solve: hs.Solve, store: hs.Store) -> hs.StatusLine | None:
    """The status line of the kept trim of `craft` in `store`, or None."""
    lines = hs.status(craft, solve, store=store).lines
    return next((line for line in lines if line.kind == "trim"), None)


def main(folder: str) -> None:
    store = hs.Store(Path(folder))
    loaded = hs.load(BOAT)  # the set in use of boat.params.json
    craft, solve = loaded.craft, loaded.solve
    if solve is None:
        raise SystemExit(f"{BOAT} has no solve(p)")
    before = trim_line(craft, solve, store)
    kept = before is not None and before.state == "current"
    print(f"the set {loaded.set_name!r}: "
          + ("the store holds its trim: read it" if kept else "no trim in the store: make it"))

    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    case = hs.TrimCase({hs.flight.speed: 6.0, craft.thing("yaw").command: 0.0,
                        craft.thing("flap").command: 0.0, hs.flight.height: 0.45})
    trim = sim.trim_problem(motion=case.motion, ties=case.ties).solve(case.pins)
    print(f"pitch {math.degrees(trim[hs.flight.pitch]):.1f} deg")
    print(f"rake_cmd {math.degrees(trim[craft.thing('rake').command]):.1f} deg")
    print(f"thrust needed {trim.thrust_needed_n:.1f} N")

    light = hs.load(BOAT, params="light")
    if light.solve is None:
        raise SystemExit(f"{BOAT} has no solve(p)")
    other = trim_line(light.craft, light.solve, store)
    if other is not None:
        changed = ", ".join(other.changed)
        print(f"the set 'light': {other.state}" + (f" ({changed})" if changed else ""))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("give the store folder: trim.py <folder>")
    main(sys.argv[1])
```

- The script finds `boat.py` from its own place (`Path(__file__)`), and it takes the store folder
  as its argument. So it runs from any folder.
- `hs.mesh` makes the mesh. `hs.build` makes the simulator. Each gets the store.
- `hs.TrimCase` pins the speed (6 m/s), the yaw command, the flap command (0 rad) and the
  height of the body origin above calm water (0.45 m: the foils at z 0.6 m are 0.15 m deep).
  The trim solves the pitch and the rake command.
- The propeller has no open-water record. So the trim does not solve its speed: it gives the
  thrust that the boat needs.
- The trim solves two rows: the vertical force and the pitch moment. The free unknowns must be
  as many as the solved rows: here the pitch and the rake command. Pin or tie each other
  command of an angle (a joint or a flap). A propeller with no open-water record is not an
  unknown. `ties=` of `sim.trim_problem` makes one command equal to another (for example the
  starboard flap to the port flap). With too many or too few free unknowns, `hs.IllPosedTrim`
  names the unknowns and the rows. Two unknowns that act the same (two flap commands with no
  tie) give `hs.RankDeficient`. The rules are in the README: [Trim and
  linearize](../README.md#trim-and-linearize).
- The trim has the free surface of the default `"wave"` (section 7): the image, the cut at the
  waterline and the wave part. The struts are cut at the waterline, and the buoyancy is that of
  the wet part.
- `hs.status` tells if the store holds a trim of this craft, and if it is current.

Run it two times, then ask the status of the kept results:

Run in a copy of `examples/guide/boat/` (GPU):

```console
$ python examples/guide/boat/trim.py build/guide/kept
the set 'heavy': no trim in the store: make it
pitch 2.0 deg
rake_cmd -0.3 deg
thrust needed 3.2 N
the set 'light': out of date (mass)
$ python examples/guide/boat/trim.py build/guide/kept
the set 'heavy': the store holds its trim: read it
pitch 2.0 deg
rake_cmd -0.3 deg
thrust needed 3.2 N
the set 'light': out of date (mass)
$ hs status examples/guide/boat/boat.py --kept build/guide/kept
examples/guide/boat/boat.py (craft file, the set 'heavy' of the params file)
kept results of the craft 'boat' in the store build/guide/kept: 1 (current 1, out of date 0)
  state    kind  made (UTC)           label
...
```

- The first run makes the trim and writes it into `build/guide/kept/trim/`. The second run reads
  it: it solves nothing again.
- The key of a kept trim holds all its inputs: the ids of the craft that it reads (the shape,
  the mechanism, the mass, the propulsion), the solve, the case, the engine, the platform and
  the code. An edit of an input gives a new key. So a trim of old inputs is never read as new.
- The set `light` has another mass. For it, the kept trim is out of date, and `hs.status` names
  the id that changed: `mass`.
- `hs status --kept FOLDER` gives the same list for a craft file. Each result line also has the
  time it was made (UTC) and its label.

Limits that you meet here (the README gives each one:
[Kept results and the store](../README.md#kept-results-and-the-store) and
[`hs.status`](../README.md#hsstatus)):

- A command keeps its results in a default folder: `$HYDROSANDBOX_KEPT`, else
  `$XDG_CACHE_HOME/hydrosandbox/kept`, else `~/.cache/hydrosandbox/kept`. `--kept FOLDER` gives
  another folder. With `--no-kept` a command keeps nothing from one run to the next. You can
  delete the folder at any time.
- A mesh is kept in memory only. Each new process makes it again.
- A kept result holds the code id of the package. So each change of the package source makes
  each kept mesh, trim, linear model and case result out of date, and the next run makes it
  again.
- On the reference engine, the platform of a kept result is the numpy version only. It holds no
  thread count, but the last bits of a reference solve change with the thread count.
- The store never removes a file. Remove old entries by hand.

The thrust needed, 3.2 N, is the drag of the lattice only, with the image and the wave part of
the free surface (section 7). The boat has no drag tables (`tables=None`), so the trim has no
section drag, no junction drag, no strut drag at the waterline and no pod drag (a pod is
explained in [section 12](#12-two-real-crafts)), and the pitch moment of the thrust is not in
the trim. For a real drag and a real thrust:

- Give `tables="kept"` in `solve(p)` (section 7). The first run of `trim.py` then stops with
  `hs.MissingKeys`, and its message gives the command that makes the tables. Run it, then run
  `trim.py` again.
- Give the propeller an open-water record: `open_water=hs.OpenWater.read(path)` of a CSV file of
  the curves, as the `drive` helper of the MiniPOC (section 12). Then the trim also solves the
  force along x, with the propeller command as a third unknown. `trim.thrust_needed_n` is then
  `nan`: read the propeller speed in rev/s, `trim[craft.thing("prop").command]`.

The README gives these records and their limits: [Drag and thrust](../README.md#drag-and-thrust).

**After the trim.** The README tells how to read the load of a part and of a joint after a step
([A craft defined in Python](../README.md#a-craft-defined-in-python) and [Run a
case](../README.md#run-a-case)), and how to fly the craft from the trim ([Free
flight](../README.md#free-flight)).

**The load of a flap.** A step of a flight also gives the moment of the water on a flap about its
hinge. `out.flap_load_of(flap)` gives a `hs.FlapLoad` with two values in N m: `section_nm` and
`lattice_nm`. A test of the repository calls it on a boat that has no section tables:

Part of `tests/sim/test_advance_flap_load.py`:

```python
    out = _step(boat, boat_solved, FLAP_STEP_RAD)
    load = out.flap_load_of(boat.craft.thing("flap_port", hs.Flap))
    assert load.section_nm is None
```

The boat of this guide solves with `tables=None` too, so its `section_nm` is None: the value comes
from the hinge values of the section tables, and the boat has none. Its `lattice_nm` is the only
value. For a `section_nm`, solve with `tables="kept"` (section 7). The command `pixi run -e
tables make-tables <jobs file>` that the build gives makes the hinge value of a section with a
flap too, and it needs the program `xfoil` and a C compiler (`cc`) on the system ([how to make
it](../README.md#the-flap-hinge-load)). The README gives the sign, the two values, the tool and the limits: [The flap hinge
load](../README.md#the-flap-hinge-load).

### Your own craft

Copy the three files of the boat into a folder of your own, and change `boat.py`. For example,
from the root of the repository:

```bash
mkdir -p ~/boats/myboat
cp examples/guide/boat/boat.py examples/guide/boat/boat.params.json \
    examples/guide/boat/trim.py ~/boats/myboat/
pixi run hs check ~/boats/myboat/boat.py
pixi run python ~/boats/myboat/trim.py ~/boats/myboat/build/kept
pixi run hs status ~/boats/myboat/boat.py --kept ~/boats/myboat/build/kept
```

Do the work in this order:

1. Change `boat.py`, then run `hs check` until all gates pass (section 7). If you rename
   `boat.py`, rename the params file in the same way, and change `BOAT` in `trim.py`.
2. Check the sign of each joint and flap with `hs pose` (section 11) before a trim. A wrong sign
   of an axis gives a trim, not an error.
3. Change `trim.py`. If your craft has other names for the yaw joint and the flap, change the
   pins. To tie a command to another, give `ties={...}` to `hs.TrimCase`: the script gives
   `case.ties` to `sim.trim_problem`. If the params file has no set `light`, take out the last
   lines.
4. Run `trim.py`, then `hs status`.

## 9. Sensitivities

`hs.sensitivity(path, of, to, trim=...)` gives the derivative of outputs of a trim to the
parameters of a craft file: `of` names the outputs, and `to` names the parameters. It loads the
craft file at each parameter plus and minus a step, trims each side, and divides the difference
by two steps. It does this with two step sizes: by default 0.01 and 0.02 of the range of the
parameter. When the two derivatives are near, the output is smooth. Each trim goes through the
store: with the same store, a second call makes no new trim. With no store, the call keeps its trims in memory for that call only.

The README has an example on the MiniPOC and its table, the outputs that you can ask for and the
refusals: [`hs.sensitivity`](../README.md#hssensitivity).

## 10. References and distances

A reference is a CAD file (STEP, STL or Rhino) of the craft. The craft is measured against it.
The MiniPOC has two references:

Part of `vessels/minipoc/minipoc.py`:

```python
        references=[
            # The lifting surfaces of the CAD model, in millimetres, its origin 0.135 m above
            # the origin of this file (the CAD z datum, physical.py:25). The aft file is placed
            # two times, so each aft part has the element names of both sides: the starboard
            # shells are the second of each name.
            hs.Reference("assets/minipoc_surfaces_and_points.stp",
                         hs.Placement((0, 0, 0.135), unit="mm"),
                         match={"rudder_stbd": ("AftStrut#2",),
                                "elevator_stbd": ("AftElevatorPort#2", "AftElevatorStbd#2"),
                                "pod_port": (), "pod_stbd": ()}),
            # The hull file where the project puts its origin (one demihull, on the centre
            # plane; the studio shows it), in metres, in the axes of this file (the hull test
            # of tests/vessels/test_minipoc_reference.py checks these axes).
            hs.Reference("assets/MINIPOC_2m_cut.stl", measure=False),
        ],
```

- `hs.Reference(path, placement, measure=..., match=...)`. The placement is an `hs.Placement`,
  as for a solid file (section 4). With no placement, the file is in metres, in the axes and at
  the origin of the craft file. A file in the axes of the craft file takes no `axes=`: do not
  give it the `hs.Axes` of the craft file (section 4).
- A shell of the file whose name is the name of an element of a part is matched to that part.
  Here the shell `StrutPort` is matched to the strut `front_strut_port`.
- `match` gives the rest. `AftStrut#2` is the second shell with the name `AftStrut`. An empty
  list: the part is not measured.
- A foil or a strut with no such shell and no entry in `match` is measured against all the
  shells of the file.
- `measure=False`: the hull is shown, not measured.

A hull is a closed mesh that the water can touch. The MiniPOC has two, from one file.

Part of `vessels/minipoc/minipoc.py`:

```python
        hulls=[hs.Hull(f"hull_{side}", "assets/MINIPOC_2m_cut.stl", hs.Placement((0, y_m, 0)),
                       wave_drag=True)
               for side, y_m in (("stbd", -0.4), ("port", 0.4))],
```

- `hs.Hull(name, path, placement)`. The file is an STL with one closed surface and its triangles
  outward. The placement is as for a reference.
- `stern_edge_x_m`: give it when the bottom has a bevel behind a sharp edge, as the board of the
  SiFly. The hull ends at that place (m forward of the origin of the file). Without it the bevel
  reads as a strong false suction.
- `wave_drag=True`: the drag of the waves of a slender hull with a transom, for a boat that sits on
  its hulls or takes off (`docs/validation/hull.md`, section 8). Not with `stern_edge_x_m`.
- `hs hull <craft file>` makes the station tables of each hull and keeps them. A free flight with
  that store has the contact of the hulls with the water (`out.hulls`). Without the tables no flight
  starts (`hs.MissingHullTables`); `hs.build(..., hulls=False)` gives a flight without hulls.

A display mesh is a `.glb` file that the web desk shows (a hull). The core never reads it, and it
is in no id of the craft.

Part of `vessels/minipoc/minipoc.py`:

```python
        display=[hs.DisplayMesh("hull.glb", hs.Placement())],
```

- `hs.DisplayMesh(file, placement, frame="body")`. The path is from the folder of the craft file.
  The file must end with `.glb` and must exist. The placement is for the scene of the file, as a
  viewer loads it (after the transforms of its nodes), as for a solid file (section 4).
- `frame`: `"body"`, or the name of a joint or a mount (`UnknownKeys` with the nearest name if
  there is none).
- A copy of a craft file needs its `.glb` file beside it: the load checks that the file exists.
- `craft.display` holds the meshes. They are not in the document of the craft: a craft that
  `hs.Project.load` makes from a document has none.

`hs references` reads each reference and lists its groups. `hs distance` measures each foil,
strut and pod against the references with `measure=True`:

Run in a copy of `vessels/minipoc/` (slow: reads a STEP file):

```console
$ hs references vessels/minipoc/minipoc.py
vessels/minipoc/minipoc.py (craft file, the values written in the craft file)
reference minipoc_surfaces_and_points
  file: assets/minipoc_surfaces_and_points.stp
  unit: mm
  axes: file x forward, y port, z up; file origin at body (0, 0, -0.135) m
  measure: yes
...
reference MINIPOC_2m_cut
  file: assets/MINIPOC_2m_cut.stl
  unit: m
...
$ hs distance vessels/minipoc/minipoc.py
vessels/minipoc/minipoc.py (craft file, the values written in the craft file)
...
tolerance 1 mm (the default; --tolerance-mm)
...
front_strut_port     410     0.118     0.468     0.609     100.0               0  minipoc_surfaces_and_points: StrutPort
...
pod_port          not measured: an empty match list in references.minipoc_surfaces_and_points
...
```

Each row gives the mean, the 95th percentile and the largest distance in mm, and the share of
the points within the tolerance. A distance is a measure, not a gate: `hs distance` gives 0 when
a gate fails. With `--kept FOLDER`, the reads and the distances are kept, and a second run reads
them. The README gives the placement and the match rules: [Outside files: placement and
references](../README.md#outside-files-placement-and-references).

## 11. Move the joints, see the craft in Rhino

`hs pose` moves the joints and the flaps, and prints the frames and the end points of each foil
and strut, in body axes. `--set` takes a joint, a flap or a command, and a value in `deg` or
`rad`. A thing that no `--set` names is at 0. `hs export rhino` writes the craft at zero joint
angles as a Rhino file:

Run in a copy of `examples/guide/boat/`:

```console
$ hs pose examples/guide/boat/boat.py --set rake=2deg
examples/guide/boat/boat.py (craft file, the set 'heavy' of the params file)
...
angles:
  yaw.angle    0.000000 rad    0.000 deg
  flap.angle   0.000000 rad    0.000 deg
  rake.angle   0.034907 rad    2.000 deg
...
  elevator.first.le    (-0.8008, -0.2500, 0.6004)
  elevator.first.te    (-0.8708, -0.2500, 0.6028)
...
$ hs pose examples/guide/boat/boat.py --set yaw=5deg --set flap=5deg
...
  rudder.first.le      (-0.8000, 0.0000, 0.0500)
  rudder.first.te      (-0.8598, -0.0052, 0.0500)
...
flap front_foil.flaps[0] (flap.angle 5.000 deg): the mean of its trailing-edge nodes moved (0.0001, 0.0000, 0.0026) m (body axes)
$ hs export rhino examples/guide/boat/boat.py --out build/guide/boat.3dm
examples/guide/boat/boat.py (craft file, the set 'heavy' of the params file)
...
file build/guide/boat.3dm
axes: body axes: x forward, y starboard, z down (the craft has no reference)
unit: m (the craft has no reference)
...
```

The signs of the boat, read from these lines (body axes, z down):

- **Rake.** The rake axis is +y. A positive rake angle turns the elevator nose up: at 2 degrees
  its trailing edge (z 0.6028 m) is 2.4 mm below its leading edge (z 0.6004 m). At zero angle
  the two are at z 0.6 m.
- **Yaw.** The yaw axis is +z (down). A positive yaw angle moves the trailing edge of the rudder
  to port (y -0.0052 m at 5 degrees): its leading edge points to starboard.
- **Flap.** A positive flap angle moves the trailing edge of the flap toward the lower side of
  the foil: down by 2.6 mm at 5 degrees.

The boat has no reference, so `hs export rhino` writes the file in body axes and metres. For a
craft with a reference, the file is in the axes and the unit of its first reference, so that it
lies on the CAD model in Rhino. `--reference NAME` takes another reference, `--body` the body
axes, and `--unit` another unit. `--out` is necessary. The file is an output: nothing reads it
back as a craft.

## 12. Two real crafts

The repository holds two real crafts, in `vessels/`. Read them as the form of a craft file, and
judge them against your earlier boat definitions.

The MiniPOC, a 2 m foiling catamaran: [`vessels/minipoc/minipoc.py`](../vessels/minipoc/minipoc.py).
The file is in the axes of its Gomboc project:

Part of `vessels/minipoc/minipoc.py`:

```python
"""The MiniPOC: a 2 m foiling catamaran, as one Python file. `hs.load` reads it:

    loaded = hs.load("vessels/minipoc/minipoc.py")   # loaded.craft, loaded.solve, loaded.params

Axes of this file: the axes of the Gomboc project of the boat. x forward from the transom, y to
port, z up from the base line, metres. The origin is the origin of the Gomboc project: the
transom, on the centre plane, on the base line (the origin of the hull model). The STEP model of
the foils has its origin 0.135 m higher. The geometry comes from the two `.foil` files as they
are.

The source of each number is in a comment:
- `Parameters.bic:N`, `FrontFoil2Flap.bic:N`, `AftFoil03.bic:N`, `Propeller01.bic:N`,
  `States.bic:N`: line N of that file of the Gomboc project (`minipoc_sim`, folder `GombocRoot`).
- `physical.py:N`, `surfaces.py:N`: line N of `fcs_vessels/minipoc/` of the old plant
  (fcs-sandbox2, commit f465d47). The earlier typed MiniPOC (`tests/data/crafts/minipoc_typed`)
  has these values too.
"""

import hydrosandbox as hs

AXES = hs.Axes(forward="+x", starboard="-y", down="-z")
FRONT = "assets/front_251017_v4.foil"
AFT = "assets/aft_251017_v5_5cm.foil"
```

The numbers are those of the Gomboc project, in its axes. The craft turns them to body axes.
`craft(p)` calls the helpers of section 4: one time for the front, and one time for each side of
the aft:

Part of `vessels/minipoc/minipoc.py`:

```python
def craft(p: hs.Params) -> hs.Craft:
    """`p` gives the parameters: a name, a value and a range. The value is the value written
    here, or a value of `minipoc.params.json` or of `hs.load(..., params=)`."""
    mass_kg = p.number("mass_kg", 55.54, low=45, high=75)       # Parameters.bic:17 BoatMass
    incidence_deg = p.number("incidence_deg", 2, low=-5, high=5)  # FrontFoil2Flap.bic:97

    front = hs.FoilFile(FRONT, at_m=(0.86759, 0.372125, 0.04861))  # Parameters.bic:109-111
    wing, parts = front_parts(front, incidence_deg)
    moved: list[hs.Flap | hs.Joint] = [*wing.flaps]
    for side, sign in (("stbd", -1.0), ("port", 1.0)):
        unit, yaw, rake = aft_unit(side, sign * 0.381541)        # Parameters.bic:115
        # The A121 radar, beam down: physical.py:119-120 gives body (0.9401, -0.145, -0.0669)
        # at the old body origin (0.85, 0, 0.135) of this file (physical.py:23-25), so here
        # (0.85 + x, -y, 0.135 - z).
        radar = hs.HeightRadar(f"radar_{side}", position_m=(1.7901, sign * 0.145, 0.2019))
        parts += [*unit, *drive(side, sign * 0.249), radar]     # Parameters.bic:122
        moved += [yaw, rake]

    # What moves each joint, flap and propeller, and how fast: by object, apart from the
    # mechanism. A thing with no actuator follows its command at once.
    actuators = [hs.FirstOrder(each.name, drives=each, time_constant_s=0.05)  # physical.py:47
                 for each in moved]
    actuators += [hs.FirstOrder(part.name, drives=part, time_constant_s=0.1)  # physical.py:91
                  for part in parts if isinstance(part, hs.Propeller)]
```

- A unit that the boat has two times is a function that the craft calls two times.
  `hs.reflected` takes a part of typed sections only, so the MiniPOC places its `.foil` aft
  unit two times by a function. Also, the two yaw joints must have one axis, so that equal yaw
  commands turn both rudders the same way.
- `hs.HeightRadar` is a height radar at a place. With no `boresight` its beam is down.
- Each number has its source in a comment: a line of a Gomboc file, or of the earlier plant.
- The actuators name what they drive, by object, apart from the joints.

The `drive` helper makes a propeller with its open-water record, and the pod in front of it:

Part of `vessels/minipoc/minipoc.py`:

```python
def drive(side: str, y_m: float) -> tuple[hs.Propeller, hs.Pod]:
    """A propeller with the pod that runs forward from it."""
    # K_T and K_Q = 10KQ / 10 (Propeller01.bic:92) from CFD. Wake fraction 0.09: Gomboc takes
    # Va = 0.91 U (Propeller01.bic:84). The old plant and the earlier typed MiniPOC have 0
    # (physical.py:87, "a pod in clean flow").
    curve = hs.OpenWater.read("assets/minipoc_propeller_cfd_curves.csv", wake_fraction=0.09)
    prop = hs.Propeller(f"prop_{side}", position_m=(0.662, y_m, -0.29),  # Parameters.bic:121-123
                        diameter_m=0.1,                          # Propeller01.bic:83
                        # Propeller01.bic:15: 7000 rpm, 116.7 rev/s. The old plant and the
                        # earlier typed MiniPOC have 120 rev/s (physical.py:88, "assumed").
                        open_water=curve, limits_revps=(0, 116.7))
    # The pod bulb (physical.py:110-111, there from the aft end): x from the nose, radius. The
    # nose is the propeller place plus the length of the pod, computed here.
    profile_m = ((0.0, 0.0063), (0.0314, 0.0229), (0.0629, 0.0273), (0.0943, 0.0275),
                 (0.1887, 0.0275), (0.283, 0.0275), (0.3145, 0.0268), (0.3459, 0.0208),
                 (0.3774, 0.0078))
    x, y, z = prop.position_m
    pod = hs.Pod(f"pod_{side}", nose_m=(x + profile_m[-1][0], y, z), stations=profile_m)
    return prop, pod
```

- `hs.OpenWater.read(path)` reads the columns `J`, `KT` and `KQ` (or `10KQ`) of a CSV file and
  fits a cubic in `J` to each. A relative path is read from the folder of the craft file. The
  propeller gives a thrust along its axis only: its side force in water that comes at an angle is
  left out.
- `power_limit_w=` and `torque_limit_nm=` of `hs.Propeller` are the largest power and torque of the
  motor at the propeller. In place of them, `torque_curve=hs.TorqueCurve.read(path, gear_ratio=...,
  efficiency=...)` reads the largest torque of the motor against its speed: a CSV file with the
  columns `RPM` and `TORQUE_NM`. A flight then turns the propeller only as fast as the motor can.
- `hs.Pod(name, nose_m, stations)` is a body of revolution: each station is a distance from the
  nose, aft, and a radius, in metres. With the section tables a pod has its axial drag, the added
  mass and the turning moment of its shape, and a viscous side force. It also changes the flow at
  the foils and the struts (`docs/superpowers/specs/2026-12-30-pods-design.md`). The build of the
  craft then takes some seconds more.

The kitefoil: [`vessels/kitefoil/kitefoil.py`](../vessels/kitefoil/kitefoil.py). Its front wing,
stabiliser and mast are solids of one STEP file, and the craft is at the origin of the CAD file:

Part of `vessels/kitefoil/kitefoil.py`:

```python
Axes of this file: the axes of the CAD model (`assets/V05_final_view_003_clean2.STEP`, see
`assets/SOURCES.md`), in metres: x aft, y to starboard, z up. The origin is the origin of the CAD
model. The craft is symmetric about the plane y = 0.088 m of these axes, not about y = 0. Which
side is starboard cannot be seen on a symmetric craft: +y of the file is starboard, as in the
earlier projects. (The earlier typed kitefoil, `tests/data/crafts/kitefoil_typed`, had its
origin at the point (0, 0.088, 0) of these axes, body axes, and 40 stations cut by hand.)
```

Part of `vessels/kitefoil/kitefoil.py`:

```python
AXES = hs.Axes(forward="-x", starboard="+y", down="-z")  # x aft, y to starboard, z up
STEP = "assets/V05_final_view_003_clean2.STEP"
```

The first build of the kitefoil cuts the STEP file for about one minute. Give a store folder:
the second run reads the cuts. `hs cad solids` lists the solids of the STEP file, in body axes
and metres:

```bash
pixi run hs check vessels/kitefoil/kitefoil.py --kept build/kitefoil/kept   # cuts: about 1 min
pixi run hs check vessels/kitefoil/kitefoil.py --kept build/kitefoil/kept   # reads the cuts
pixi run hs cad solids vessels/kitefoil/assets/V05_final_view_003_clean2.STEP \
    --unit mm --axes "-x,+y,-z"
```

A limit: for a craft with a part cut from a solid, it is not proved that a kept result is equal
to a result made with no store, bit for bit. A cut near a seam of a solid can depend on the cuts
made before it in one process. The kitefoil is not in the test of the kept results.

## 13. See the craft in the studio

The studio shows a craft file in a page of your browser. It is a viewer: you change the craft
in your editor, and the page shows the new craft when you save the change. The studio is a
server on your machine (`studio/server/`, the package `hydrosandbox_studio`) and a page
(`studio/web/`). Both are in the pixi environment `studio`, not in the `hydrosandbox` package.

Make the copy of the boat of [Your own craft](#your-own-craft) (section 8) first. Then install
the environment, build the page, and start the studio on that copy:

```bash
pixi install -e studio
pixi run -e studio build-page    # build the page again after each update of the repository
pixi run -e studio hs studio ~/boats/myboat/boat.py
```

Type `-e studio` in each command of the studio. With no `-e studio`, `hs studio` stops with the
exit code 2: it says that the server package is not in the environment.

`hs studio <craft.py>` starts the server and opens the page in the browser. The server answers
on `127.0.0.1` only. It prints its address: `hs studio: http://127.0.0.1:<port>`. Ctrl-C stops
it. A path that does not end with `.py` is refused (exit 2). The view of the page uses WebGPU,
or WebGL2 when the browser has no WebGPU.

**The loop.** Put the page beside your editor. Change the craft file in the editor and save it:
the page shows the new craft. A thing is one object of the craft: a part (a foil, a strut, a
pod), a flap, a mass (the body, a point mass), a joint, an actuator, a sensor or the propulsion.

**A first look.** The page shows the boat in the view, with the tree at the left. Try these
things:

- Click the front foil in the view. The card beside the tree shows its values.
- In `~/boats/myboat/boat.py`, change the two chords `0.12` of the front foil to `0.15`, and
  save. The page shows the new chord.
- Move the slider of `mass_kg` in the parameters card, at the top right of the view. The card
  writes the value into `~/boats/myboat/boat.params.json`, in the set in use.
- Stop the server with Ctrl-C. Start it again with the store folder of section 8 (the command
  below). Then RESULTS, the last group of the tree, lists the kept trim of section 8, with its
  state.

```bash
pixi run -e studio hs studio ~/boats/myboat/boat.py --kept ~/boats/myboat/build/kept
```

**The header** at the top has the name of the craft, the band and the state chip. The band is a
line in the fault colour for a state that you must see, for example an error of the craft file.
The state chip at the right says `all good`, or the count of the items that are not good. A
click on the chip opens the list of these items.

**The view.** Drag in the view to turn the camera, drag with the right button to move it, and
turn the wheel to zoom. The bar at the top of the view has `Fit` (all of the craft), five views
(Top, Side, Front, Back and 3/4), the switch of the camera (Perspective or Orthographic) and
`Layers`. The Layers card has a switch for each layer of the parts and for each reference. To
see some parts alone, select them and click `Isolate` in the ribbon (the row under the header).
The Layers card then says that things are isolated, and its button `Show all` shows all again.
The view cube at the top right of the view shows the turn of the camera: a click or a drag on it
turns the view. Ctrl K opens quick find: it finds a row of the tree or a tool by its name.

**A craft with outside files.** The boat has no outside file. To see source files, the tab of a
file and references, copy the MiniPOC into a folder of your own, and start the studio on the
copy. At the first open, the view fits all that is drawn, the references too: the MiniPOC is
small inside its hull.

```bash
cp -r vessels/minipoc ~/boats/
pixi run -e studio hs studio ~/boats/minipoc/minipoc.py
```

Do not start the studio on a craft file of the repository: a move of a slider writes the params
file beside it (see "The parameters card" below).

At a first read, go on to [section 14](#14-follow-the-craft-in-zed). The rest of this section is
the reference of the studio.

### The studio in detail

**The worker process.** The server keeps one worker process. The worker runs a load of the
craft file (`hs.load`) and makes each picture of the craft. The server watches the craft file,
its params file and the outside files of the craft: the file that each part is built from and
the file of each reference. When one of these files changes, the worker makes a new picture.

**The two parts of a picture.**

1. The shape comes at once. The worker runs a load of the craft file and sends the craft, the
   tree, the parameters and the drawn surface of each part. A solid part that is not cut yet is
   cut first (the job `cut <part>`).
2. The jobs come after. The worker waits 0.15 s for a newer change (so a slider that moves
   makes no mesh for each value). Then it runs the jobs, one after the other: the mesh and its
   checks, the read of each reference, the curves of the source files, and the list of the
   kept results. A row of the tree that waits for a job has the busy mark.

When the load of the craft file fails, the page keeps the last good picture and shows the error:
see [section 15](#15-read-a-refusal).

**The tree** at the left has four groups:

- SOURCES: the outside files of the craft. Each row has an eye: a click on it hides the things
  of that file in the view, or shows them again. A file that a part is built from has the mark
  ▣. A double click on a row opens the tab of its file (below). On a row, the key V is the
  eye and the key O opens the tab.
- CRAFT: the things of the craft by kind: Mass (the body and the point masses), Foils, Struts,
  Pods, Propulsion, Sensors, Joints and Actuators. The flaps of a foil are below it.
- SOLVE: the settings of `solve(p)` (a craft file with no `solve(p)` shows the display
  settings), the mesh, the checks (one row for each gate) and the drag tables. A drag table
  that the store does not keep has a mark: it is a warning, not an error.
- RESULTS: the kept results of the craft in the store folder (`hs.status`, section 8). Each one
  is `current`, or `out of date` with the names of what changed. RESULTS needs a store folder
  and a `solve(p)` in the craft file. With `--no-kept` (a store in memory), RESULTS shows no kept result: it has
  one row with the note `no store folder: start with --kept FOLDER`.

A click on a row, or on a thing in the view, selects it. The card beside the tree shows the
values of the selected thing.

**The parameters card** is at the top right of the view. It shows when the craft file asks for
a parameter, when the params file has a set, or when a change was refused. It has the list of
the sets of the params file, with the set in use. Below it, it has one row for each parameter
that the craft file asks for (`p.number`, section 6): its name, a number field and a slider of
its range. The card writes one file: `<stem>.params.json` beside the craft file. So start the
studio on your own copy of a craft, not on a file of the repository. With `--no-kept`, the
params file is the only file that the studio writes. Otherwise the store also writes the kept
results into the kept folder (by default the default folder of the commands, section 8).

- A change of a value goes into the set in use, and the worker makes a new picture at once.
  With no params file, the first change makes the file with one set `default` in use.
- A choice in the list of the sets writes the set in use.
- A value that you chose for a set that is no longer in use (an editor or another page changed
  the set in use) is refused, and the card says why.
- A typed value outside the range goes to the nearest end of the range, and a line under the
  row says so (for example "95 is outside 45 to 75: 75 is used") until the next change of that
  row. Each value is rounded to the digits of one slider step.
- A write formats the whole file again: the sets and the parameter names sorted by name, an
  indent of 2. So the first write removes your own format of the file.

**The job card** is at the bottom left. Open it to see each job with its state. Its button stops
a job that waits or runs. A stopped read of a reference, or a stopped cut, stays stopped until
its file changes (for a cut: the craft file or the solid file). A stopped cut keeps the last
good picture. A stopped mesh, or a stopped list of the kept results, comes again at the next
change. The stopped curves of a file come again only when the file, or its use in the craft,
changes. A stopped mesh of a craft with kept drag tables leaves a failed job `results` with the
fault mark in the card, until you click its button `Clear`.

**The tab of a file.** A double click on a row of SOURCES opens the tab of that file. The tab
shows only the things of that file, in body axes. The grid and its axis lines go to the origin
and the axes of the file. The card beside the tree shows the placement of the file. For a
`.foil` file it also shows the elements of the file, the curves of the chord, the sweep, the
twist and the section along the span, and the sections. For a reference it shows its groups.
For a STEP solid file it shows the parts that are cut from it. Each tab has its own eyes,
selection and camera.

**The options of `hs studio`:**

- `--port N`: the port (default 0: a free port).
- `--no-open`: do not open the browser.
- `--kept FOLDER`: the store folder of the kept results (section 8). The default is the
  default folder of the commands (`$HYDROSANDBOX_KEPT`, else `$XDG_CACHE_HOME/hydrosandbox/kept`,
  else `~/.cache/hydrosandbox/kept`). The cut of a solid part and the read of a reference stay
  in the folder: the next start reads them and does not do them again. With a folder, one short
  child process also reads the platform of the GPU one time, after the first shape.
- `--no-kept`: the store is in the memory of the worker process, and the studio keeps no result
  on the disk.
- `--memory-gb N`: the memory limit of the worker process, in GB (default 8). The limit is on
  the virtual memory of the process, not only on the memory that it uses.
- `--load-limit-s N`: the time limit of a load of the craft file, in seconds (default 10).

**One server for each craft file.** When a studio server of the file runs already, `hs studio`
with no option, or with `--no-open` only, starts no second server (the default folder is not an
option here: it does not start a second server). It prints the address of the
server that runs, opens its page (not with `--no-open`) and ends with the exit code 0. With
another option (for example `--kept`, `--no-kept` or `--port`), it starts a second server of
the file. An
editor that is linked to the first server stays on it.

**Start the server again.** A new server starts a new worker process. `hs studio` with no option
starts no new server while one runs (see "One server for each craft file" above). So stop the
server first:

- A server that you started with `hs studio` (by hand, or by the task of Zed in a terminal of
  Zed, section 14): type Ctrl-C in its terminal.
- A server that the editor started: close each page of the studio, and close the craft file in
  the editor. The server ends 10 s after the last page and the last editor closed.

Then start it again with `hs studio`, or open the craft file in the editor again.

The limits:

- An import of another file of the folder of the craft file is not supported (section 2). The
  server does not watch such a file, and the worker process keeps its module until the process
  ends, also after a save of the craft file: start the server again (see "Start the server
  again" above).
- The worker process keeps the package `hydrosandbox` in its memory until the process ends. A
  change that a craft file makes to an object of `hydrosandbox` (for example a value that it
  sets on a class of `hs`) stays for the life of the worker process, also after the next save.
  Start the server again to remove it.
- With `--no-kept`, each new worker process cuts each solid part again (the kitefoil: about one
  minute).
- The page makes no set of your own and does not rename or delete a set: edit the params file
  for that. It makes the set `default`, and puts it in use, at the first change of a value when
  there is no params file, and also when the file has sets but no set in use and no set
  `default`.
- A change does not stop a job that runs: a long job (the read of a reference, the cut of a
  solid part) holds the next picture back until it ends. You can stop it in the job card.
- A file that the craft file reads by another call (`hs.OpenWater.read`, `hs.Airfoil.from_dat`,
  `hs.read_section_tables`, `open`) is not watched. Change the craft file to read it again.
- A save that changes no byte of the file starts nothing (the server compares the SHA-256 of
  the bytes). To make a picture again (after a stopped cut, an end of the worker process, or a
  write of a script into the store), change the craft file, or the file that the words of the
  band name.
- When a load of the craft file fails, the server watches the outside files of the last load
  that passed. A new outside file of a load that failed is watched only after a load passes.
- A load of the craft file runs for 10 s at most (`--load-limit-s`): then the server ends the
  worker process. The cut of a solid part and the read of a reference have no time limit.
- After the worker process ends by a limit (of memory or of time) or by the system, no load
  starts by itself. The band gives the cause: change a file of the craft to start a load.
- A stop of a job that runs ends the worker process. The new process runs a load of the craft
  file at once, and it makes the other work of that picture again (for example the mesh).
- `--memory-gb` is at least 4: with less, the worker process cannot import the core.
- The tab of a STEP solid file does not draw the whole file. To see it, give it also as a
  reference (`hs.Reference(path, placement, measure=False)`, section 10).
- A `.foil` file that is placed more than one time (two calls of `hs.FoilFile` with one path):
  its tab gives the origin of its first place, and a note says so.
- The params file can have two writers: the worker and your editor. A save of the editor in the
  few milliseconds between the read and the write of the worker is lost.
- If the worker process ends after a write of the params file and before the picture of that
  write, the file holds the new value. The page shows the old value until the next change.
- Each slider has 1000 steps of its range. When a value is not on a step, a slider move to the
  nearest step is not sent: type the value in the number field.
- The studio measures no distance from a part to a reference: use `hs distance` (section 10).
- With a store folder, a read of the platform of the GPU that fails (see the option `--kept` above)
  is not tried again: start the server again (see "Start the server again" above).
- RESULTS is read again when the craft changes, not when a script writes to the store. Change
  the craft file to see a new kept result.
- With a store folder, the list of the kept results (the job `results`) runs at the end of each
  picture: 2 to 11 ms on the MiniPOC. The check of the kept drag tables takes about 0.15 s.
  After a change that keeps the mesh, it runs after the shape; after a change of the shape, it
  runs at the end of the mesh job (with a store folder the mesh job takes about 0.3 s, against about
  0.2 s with `--no-kept`). A newer change does not stop the check: a save that comes while it
  runs waits for its end.
- A `--kept` folder that does not exist is accepted, and the studio makes it at its first
  write. The server prints one line that says so, and RESULTS says so while the folder has no
  kept result of the craft.
- A page that does not read its link (for example a tab at a break point of the developer
  tools) holds each other page and the editor. The hold is at most 30 s for each such page.
  Then the server closes the link of that page, and the page connects again when its script
  runs again. An editor that opens the craft file during the hold can give up first: it says
  that the studio server sent nothing. Save the file to try again. An editor that does not
  read is closed after 5 s.

The code of the craft stays in your editor. [Section 14](#14-follow-the-craft-in-zed) says how
the editor and the studio work together.

## 14. Follow the craft in Zed

`hs lsp` is a language server: the editor starts it, and it shows in the editor what the studio
server made of the craft file. It does not load the craft a second time. For each open craft
file it uses the studio server that runs for that file, or it starts one with no window. For
`hs lsp`, a craft file is a Python file with a line that starts with `def craft(`. It does
nothing for each other Python file.

The link was checked by tests and by a test client of the language server. It was not yet
checked by a look in the real editor.

**What shows in the editor.** A finding is a message of `hs lsp` on a line of the craft file
(an error, a warning or a hint). Each finding has the source `hs`:

- The error of a load is an error on its line. An error of another file (a params file, a
  module) is on the line of `def craft(`.
- A mesh that fails is one error, `the mesh failed: <message>`, on the line of the solve (the
  line of the `hs.Solve(` call of `solve(p)`; with no `solve(p)`, the line of `def craft(`).
- Each failed check of the mesh is an error on the line of its part.
- Each warning of a thing is a warning on the line of that thing. A warning of the solve (a
  drag table that is not kept, no store folder, a stopped mesh) is a hint on the line of the
  solve.
- The hover on the line of a thing gives the rows of that thing, as the card of the studio.
- The outline has the things of the craft, each with the lines of its call.
- `Open the studio` is above `def craft(`. A click on it opens the page of the studio server in
  the browser.

**From the editor to the studio, and back.**

- The cursor selects in the studio. Stop the cursor on a line: about 0.25 s later, the studio
  selects the things of that line. On a line inside a call, it selects the things of that call.
- A click on a thing in the studio shows its line in the editor. A click on a thing in the tree
  or in the view moves the editor to the line of that thing. The switch `Editor` at the right
  end of the bar of tools at the top of the page stops this. The switch is on when the page
  opens. The page does not show if an editor is attached.

**The install in Zed.** Do these steps one time:

1. Install Rust with `rustup` (https://rustup.rs), then add the target of the extension:
   `rustup target add wasm32-wasip2`. Zed builds the extension with `cargo`: quit Zed, then
   start it from a terminal that has `~/.cargo/bin` on its `PATH`. A Zed that was started from
   the desktop before the install of Rust does not find `cargo`.
2. Install the pixi environment `studio`: `pixi install -e studio`.
3. Build the page of the studio: `pixi run -e studio build-page` (section 13). `Open the studio`
   and the task `hs: open the studio` show this page.
4. In Zed, open the command palette and run `zed: install dev extension`. Choose the folder
   `editors/zed` of this repository. Zed builds the extension `hydrosandbox` and installs it.
5. Open the folder of the repository in Zed and trust it. Zed starts no language server in a
   folder that you do not trust. Then do not move a slider of the studio for a craft file of
   the repository. A move writes `<stem>.params.json` beside the craft file, also under
   `vessels/`, and each later `hs` command on that craft file reads its set in use. Remove that
   file to get the values written in the craft file back (`git restore` a params file that the
   repository holds, such as `examples/guide/boat/boat.params.json`).
6. Add this line to the settings of the user (`~/.config/zed/settings.json`). Zed shows no line
   above a function (such as `Open the studio`) by default, and only the settings of the user
   can change this.

Line for `~/.config/zed/settings.json`:

```json
"code_lens": "on"
```

**The settings of the project** are in the repository:

File `.zed/settings.json`:

```json
{
  "lsp": {
    "hs-lsp": {
      "binary": {
        "path": ".pixi/envs/studio/bin/hs",
        "arguments": ["lsp"]
      }
    }
  },
  "languages": {
    "Python": {
      "language_servers": ["...", "hs-lsp"],
      "document_symbols": "on"
    }
  }
}
```

- `lsp.hs-lsp.binary` starts `.pixi/envs/studio/bin/hs lsp`. The path starts at the root of the
  project (not yet checked in the real editor), so each worktree uses its own pixi environment.
  Give `path` and `arguments` together: with a path, Zed uses only the arguments of the
  settings (not yet checked in the real editor). A `path` with no
  `arguments` starts `hs` with no command: `hs` stops at once with a usage error (exit code 2),
  and no finding shows.
- `languages.Python.language_servers` is `["...", "hs-lsp"]`: `hs lsp` runs after the other
  servers of Python. The extension starts the server only in a project whose settings name
  `hs-lsp`, so your other Python projects do not change.
- `languages.Python.document_symbols` is `"on"`: the outline comes from the language servers.
- Zed starts `hs lsp` for the Python files of the project. The command `hs` imports the core of
  `hydrosandbox` before it starts the language server: each start takes about 1 s more.

**The task.**

File `.zed/tasks.json`:

```json
[
  {
    "label": "hs: open the studio",
    "command": ".pixi/envs/studio/bin/hs",
    "args": ["studio", "$ZED_FILE"],
    "cwd": "$ZED_WORKTREE_ROOT",
    "hide": "on_success",
    "allow_concurrent_runs": true
  }
]
```

The task `hs: open the studio` runs `hs studio` on the file of the active tab. It opens the page
of the studio server that runs for that file. With no such server, it starts one in a terminal
of Zed. The task can have a key in the keymap of the user: see the Zed documentation of tasks.

**A craft folder of your own.** Zed reads the settings and the tasks of the project that it
opens: the `.zed/` folder at the root of that folder. The two files above are in the repository.
So they start the link only for a craft file in the folder of the repository, when you open that
folder in Zed. Your copy of the boat (`~/boats/myboat/`) is outside it.

For a craft in a folder of your own, open that folder in Zed, trust it, and give it its own
`.zed/settings.json` and `.zed/tasks.json`. Give the full path of `hs` of the repository: your
folder has no pixi environment, and the full path works in each case. Replace `<repository>` with
the folder of the repository. Like the rest of the link, this form was not yet checked in the
real editor.

The settings, in `~/boats/myboat/.zed/settings.json`:

```json
{
  "lsp": {
    "hs-lsp": {
      "binary": {
        "path": "<repository>/.pixi/envs/studio/bin/hs",
        "arguments": ["lsp"]
      }
    }
  },
  "languages": {
    "Python": {
      "language_servers": ["...", "hs-lsp"],
      "document_symbols": "on"
    }
  }
}
```

The task, in `~/boats/myboat/.zed/tasks.json`:

```json
[
  {
    "label": "hs: open the studio",
    "command": "<repository>/.pixi/envs/studio/bin/hs",
    "args": ["studio", "$ZED_FILE"],
    "cwd": "$ZED_WORKTREE_ROOT",
    "hide": "on_success",
    "allow_concurrent_runs": true
  }
]
```

At a first read, go on to [section 15](#15-read-a-refusal). The rest of this section is the
reference of the link.

### The link in detail

**The studio server that the editor starts.**

- It has the default store folder: the settings give only `["lsp"]`, and `hs lsp` gives the
  default folder of the commands (`$HYDROSANDBOX_KEPT`, else `$XDG_CACHE_HOME/hydrosandbox/kept`,
  else `~/.cache/hydrosandbox/kept`) to the server that it starts. So RESULTS shows the kept
  results (see the tree in section 13), and a solid part is cut one time. Measured before this
  default (no store folder): the kitefoil cut for about 65 to 91 s before its first shape and
  before the first finding in the editor; with a store folder its second open took 0.73 s. To
  use another folder, give `--kept` with an absolute folder in the arguments (the options
  below); to keep nothing, give `--no-kept`.
- It runs in a session of its own and in its own `systemd-run --user --scope`, with
  `MemoryMax` = the worker limit (8 GB) + 1 GB = 9 GB and `MemorySwapMax=0`. The memory of the
  whole scope was measured on 2026-12-07 (open and one edit): the MiniPOC 0.51 GB, the kitefoil
  0.66 GB. With no `systemd-run` on the PATH, or with no `XDG_RUNTIME_DIR`, there is no cap, and
  the log of the server has one line that says so. `hs studio` that you start by hand has no cap.
- It ends 10 s after its last page and its last editor closed (`--alone-s`).

**When nothing shows.** First look at the project that Zed opened. The link starts only when
the craft file is in that folder, and the folder has a `.zed/settings.json` that names `hs-lsp`
with the path of `hs` (see "A craft folder of your own"). Then, in Zed, run `dev: open language
server logs` and choose `hs-lsp`. A studio server that `hs lsp` started writes its log into the
run folder (`$XDG_RUNTIME_DIR/hydrosandbox`; the variable `HYDROSANDBOX_STUDIO_RUN` changes it):
one file `studio-<12 hex digits>.log` for each craft file, made new at each start. `hs lsp`
writes the path of that log on its standard error. A second window of the editor on the same
craft file uses the same studio server.

**The options of `hs lsp`.** Put them in `lsp.hs-lsp.binary.arguments`, after `"lsp"`.

- `--kept FOLDER`: the store folder of the kept results of a studio server that `hs lsp`
  starts (default: the default folder of the commands). Give an absolute path. `--no-kept`: a
  store in memory. See "The studio server that the editor starts" above.
- `--editor COMMAND`: the command that shows a line in the editor, for example `"zed -e"`. It
  gets `FILE:LINE:COLUMN`. With no `--editor`, `hs lsp` asks the editor to show the line.
- `--alone-s N`: a studio server that `hs lsp` starts ends N seconds after its last page and
  its last editor closed (default 10).

The limits:

- Only Zed has an extension and settings in this repository.
- The editor uses one studio server for each craft file: the server that runs, else one that
  `hs lsp` starts.
- While the text in the editor is not the saved text, the findings that show stay, and the
  editor moves them with the text. The hover and the outline of `hs lsp` show nothing, the
  cursor selects nothing, and a click in the studio does not move the editor. When the text is
  the saved text again (a save, or an undo back to it), `hs lsp` sends the findings again, each
  on its line.
- A click in the studio shows the line only when the craft file is open in the editor, in a
  project whose settings name `hs-lsp`.
- When the tab of a source file is active in the studio, the cursor selects in the craft tab.
- The setting `document_symbols` changes the outline of each Python file of the project.
- A save that comes while a job of the studio runs (a cut, the read of a reference) gets its
  findings only after the end of that job: about 65 to 91 s for a cut of the kitefoil, about
  5.7 s for the read of the STEP reference of the MiniPOC. You can stop the job in the job card.
  See the limits of [section 13](#13-see-the-craft-in-the-studio).

## 15. Read a refusal

A refusal is an error of `hydrosandbox` (`hs.HsError`). It has a kind (the name of its class,
for example `DuplicateName`), a message for a person, and data for a program. The message names
the file of the error, and its line when the error has one.

This craft gives one name to two parts:

Part of `examples/guide/mistakes/twice.py`:

```python
    front = hs.Foil("wing", sections=(hs.Section((0.0, -0.4, 0.5), 0.12, NACA),
                                      hs.Section((0.0, 0.4, 0.5), 0.12, NACA)))
    elevator = hs.Foil("wing", sections=(hs.Section((-0.8, -0.2, 0.5), 0.07, NACA),
                                         hs.Section((-0.8, 0.2, 0.5), 0.07, NACA)))
```

Run in a copy of `examples/guide/mistakes/`:

```console
$ hs check examples/guide/mistakes/twice.py  # exit 2
DuplicateName: craft file examples/guide/mistakes/twice.py, line 19: craft 'twice': 2 parts claim the part name 'wing' (parts 0, 1), declared at examples/guide/mistakes/twice.py:15, examples/guide/mistakes/twice.py:17
$ hs check examples/guide/mistakes/twice.py --json  # exit 2
{
 "error": {
  "kind": "DuplicateName",
...
   "file": "examples/guide/mistakes/twice.py",
   "line": 19
  }
 }
}
```

- With no `--json`, the error is one line on stderr: the kind, then the message.
- The message gives the line of the craft file that made the craft (line 19), and the line of
  each part with that name (lines 15 and 17).
- The exit code is 2: an error of the definition.
- With `--json`, stdout holds one JSON document: `{"error": ...}` with `kind`, `message` and
  `data`. `data` has `file` and `line`.

A value of a set that is outside the range of its parameter is refused. The message names the
params file:

File `examples/guide/mistakes/too_heavy.params.json`:

```json
{
  "use": "crew",
  "sets": {
    "crew": {
      "mass_kg": 35.0
    }
  }
}
```

Run in a copy of `examples/guide/mistakes/`:

```console
$ hs describe examples/guide/mistakes/too_heavy.py  # exit 2
InvalidDefinition: craft file examples/guide/mistakes/too_heavy.py, line 15: parameter 'mass_kg': value 35 from the set 'crew' of the params file examples/guide/mistakes/too_heavy.params.json is outside its range 15 to 30 (the craft file writes 20), declared at examples/guide/mistakes/too_heavy.py:15
```

The craft file is right: it asks for a mass from 15 to 30 kg. The set `crew` gives 35 kg. Change
the set, or the range in the craft file.

Which file and which line a refusal names:

- **An error that the code of the craft file raises** (a syntax error, a wrong argument, a name
  given two times, a parameter value outside its range) names the craft file and the line of
  the craft file where it happened. A value of a set outside its range also names the params
  file and the set.
- **A params file that is not valid** (not JSON, other keys than `use` and `sets`, a value that
  is not a finite number, a `use` that is not a set) names the params file only. The craft
  file does not run.
- **A set that names a parameter that the craft file does not ask** names the craft file and
  the params file, with no line.
- **A craft file of a wrong form** (no function `craft`, a craft made at the top of the file,
  `craft(p)` that does not give an `hs.Craft`, a craft with no `axes=`) names the craft file.
  In `--json`, `data` then has no `line`. The refusal of a missing `axes=` also gives the line of
  the `hs.Craft` call in its message ("declared at file:line").

A gate that fails is not an error of the definition: `hs check` prints the gate report with the
failed row and gives the exit code 1 (section 7).

The studio and Zed show the same refusal:

- **In the studio** (section 13). When the load of the craft file fails, the band at the top of
  the page names the file of the error (for example `twice.py has 1 error`). The list of the
  state chip gives the kind of the error, its line and its message. The page keeps the last good
  picture.
- **In Zed** (section 14). The error is a finding with the source `hs` on its line of the craft
  file. An error of the params file, as the refused value of a set above, is on the line of
  `def craft(`, and the band of the studio names the params file.
- **A fault of the studio server itself** is not an error of the craft file. The band says `a
  fault of the studio: see the log of the server`. A studio server that `hs lsp` started writes
  its log into the run folder: see "When nothing shows" in [section
  14](#14-follow-the-craft-in-zed). A server that you started with `hs studio` writes into
  your terminal.
