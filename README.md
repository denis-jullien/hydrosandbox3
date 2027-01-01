# hydrosandbox

`hydrosandbox` (import as `hs`) is the definition and mesh side of a simulator for hydrofoil
craft. You define a craft (`hs.Craft`) as a list of typed parts, a rigid body (`hs.Body`) and its
actuators. The parts are point masses, foils with named flaps (`hs.Flap`) or named moving
panels (`hs.MovingPanel`, a span range of a foil that turns as one piece about a pivot line),
struts, pods, propellers and height radars. Every part is given at zero joint angles, in body
axes or in the axes of the CAD model of the craft (see "A craft written in the axes of its CAD
model"). A part is on a revolute joint (`hs.Joint`) or a fixed mount (`hs.Mount`) by `on=`; the
craft makes its frame tree from them. The tree moves the parts; it does not place them. A joint,
a flap, a moving panel and a propeller own their signals (`joint.angle`, `flap.angle`,
`panel.angle`, `propeller.speed`) and their command (`<name>_cmd`); a first-order actuator
(`hs.FirstOrder`) names what it drives. A solve sets the vortex-lattice size of each lifting
part. `hs.mesh` makes the lattices and the lofts and runs the
build gates. A gate reports a fault; it does not repair the
mesh. The mesh goes to ParaView files.

To write a craft file, read [`docs/write-a-craft.md`](docs/write-a-craft.md).

To make a sea and run a prescribed march or a free flight in it (`sim.advance(..., sea=sea)`),
read [`docs/make-a-sea.md`](docs/make-a-sea.md).

A foil or a strut is a list of sections along the span. The section plane holds the body x axis
and follows the local span direction. Where a part bends, the two sides meet in a mitre. Between
two sections the surface is the straight-line loft of the two sections. A foil or a strut says on
which part an end stands: `ends_on={"last": front_foil}` (`"first"` is the end of the first
section, `"last"` the end of the last section). The mesh finds the place on the other part, and
that place is a ring edge of the other part (design 6.3 of the craft in Python).

Two importers bring real craft into this definition: a reader of Gomboc `.foil` files and a CAD
session that reads STEP files. The folder `vessels/` holds three craft files made with them (see
"Craft files").

`hs.build` makes a simulator of the craft. In stage 2a it computes the loads of the lifting
parts with an unsteady vortex-ring lattice in unbounded water (see "Run a case"). Since stage 5
the default solve has the calm-water surface (`free_surface="wave"`: the image, the cut at the
waterline and the steady wave part), and a trim or a case gives the height of the craft:
`docs/write-a-craft.md`, section 7. `free_surface="none"` is the unbounded water of before.

A store (`hs.Store`) keeps the results that cost time (the mesh, the trim, the linear model and
the result of a prescribed case) under a key of all their inputs, and a second run reads them
(see "Kept results and the store"). `hs.status` tells which kept results are current, a params
file keeps named sets of the parameters of a craft file, and `hs.sensitivity` gives the
derivatives of a trim to these parameters.

## Install and test

pixi is the only package manager. Python is 3.14.

```bash
pixi install
pixi run test              # the daily run; needs a CUDA device
pixi run test-all          # the full pass: all tests but the reference tier
pixi run test-reference    # the reference tier: by hand, at the end of a stage and before a merge
pixi run test-oracle-runs  # the check of the stored references of the device runs: with test-reference
pixi run typecheck         # basedpyright
pixi run lint              # ruff
```

The test runs (the counts by collection of the tree of 2026-12-05; the times measured on one
machine with 24 logical CPUs and one RTX 5060 Ti):

- `pixi run test`, the default tier: 2936 tests. It leaves out the markers `cad_slow`,
  `validation_slow`, `reference_slow` and `tables` (`addopts` in `pyproject.toml`). Run it each
  day.
- `pixi run test-all`, the full pass: 3108 tests, all but `reference_slow` and `tables`. It has
  each GPU test, each CAD test and the device runs against the stored reference results.
  Measured on 2026-12-05: 3105 passed, 1 skipped, 2 xfailed in 628 s on 12 workers; the store
  of the reference results read 47 results and computed 49. Run it one time at the end of a
  piece of work.
- `pixi run test-reference`, the reference tier: the 16 tests with the marker `reference_slow`
  on 4 workers. The marker puts a long march of the fp64 reference solver out of the full pass;
  the full pass also marches the reference (for example `tests/validation/test_free_wake_wing.py`,
  about 50 s, and `tests/validation/test_unsteady_bands.py`, about 87 s) and computes the stored
  reference results. Measured on 2026-12-04: 16 passed in 619 s. Run it by hand one time at the
  end of a stage and before a merge.
- `pixi run test-oracle-runs`: the 25 tests of `tests/validation/test_device_runs.py` without
  `reference_slow`, on 4 workers, with `--oracle check`. They compute the 13 reference results
  of the device runs again and compare each with its stored file, bit for bit. Run it by hand
  with `test-reference`, after a `test-all` on the same tree (a result with no file is written,
  not compared: read the count "checked" in the line `reference results` at the end of the
  output; it must say 13 checked). A difference means that the key of the store did not see a
  change. It takes 255 s on 4 workers (measured at c51749a).
- `pixi run -e tables test-tables`: the 5 tests of the table maker (marker `tables`), in the
  environment `tables` (NeuralFoil).
- The tiers of the studio, in the environment `studio` (measured on 2026-12-05):
  - `pixi run -e studio test-studio`: the 247 tests of the studio server and of `hs lsp`, on 4
    workers (each test file runs in one worker): 23 s.
  - `pixi run -e studio test-page`: the 585 unit tests of the page: 5 s.
  - `pixi run -e studio e2e-page`: it builds the page, then runs the 49 replay tests (the page
    on recorded messages of the server, on 2 workers) and the 5 tests on a real studio server:
    192 s.

Before the changes of 2026-12-04 (the test diet), the whole suite took 112 min on one process.

Each test task runs in one systemd scope with a memory cap of 16 GB for all its workers
(`systemd-run --user --scope`). `HS_TEST_WORKERS` sets the worker count of `test` and `test-all`
(12 when it is not set): `HS_TEST_WORKERS=8 pixi run test`. A count after the task name replaces
it: `pixi run test -n 0` runs in one process. On a machine with no systemd user session, the tasks
stop before a test runs. There, run the commands below with a memory limit of your own:

```bash
pixi run pytest -q -n 12 --dist loadgroup                                   # test
pixi run pytest -q -n 12 --dist loadgroup --no-loadscope-reorder --oracle stored \
    -m "not tables and not reference_slow" tests                            # test-all
pixi run pytest -q -n 4 --dist loadgroup --no-loadscope-reorder --oracle live \
    -m "reference_slow and not tables" tests                                # test-reference
pixi run pytest -q -n 4 --dist loadgroup --no-loadscope-reorder --oracle check \
    -m "validation_slow and not reference_slow" tests/validation/test_device_runs.py  # test-oracle-runs
```

Each test process runs OpenBLAS (the BLAS of NumPy) at 1 thread, so a run on one process and a
run on parallel workers give the same bits. The tests with the marker `record_blas_threads` run
at 24 threads: they compare bits with values recorded at 24 threads (the baseline
`tests/baseline/typed_crafts.json` and one pinned digest), and the last bits of the reference
change with the thread count (`tests/conftest.py`).

699 of the 2936 tests of `pixi run test` run the GPU engine (marker `gpu`). With no CUDA device
they fail, they do not skip (design 19.27, decision 13). On a machine with no GPU, run the other
2237 tests:

```bash
pixi run pytest -m "not gpu and not cad_slow and not validation_slow and not reference_slow and not tables"
```

The fp64 reference solver is the oracle of the GPU tests, and a march of it costs seconds. The
test runs keep the results of these marches in the cache directory of pytest
(`.pytest_cache/d/hs-oracle`, not in git; `tests/oracle.py`, design 19.30). A result is read
only when no file that it can depend on changed: the package without the GPU engine, the saved
craft and the helpers of the tests, `tests/oracle.py`, `pixi.lock`. After such a change the next
run computes the results again, with no command to give, and the last line of the run says how
many results it read and computed. `pixi run test-oracle` (the default tier with
`--oracle check`) computes each result of the default tier and compares it with its file bit
by bit: run it before a merge of a change of the reference solver. `pytest --oracle live` reads
and writes no file, and `pytest --cache-clear` removes the files. Some tests of the reference
tier also run the GPU engine (the comparisons of the two engines); on a machine with no GPU, run
the 10 others: `pixi run pytest -m "reference_slow and not tables and not gpu"`.

The tests that read back the files and write the PNG pictures need `pvpython` (ParaView) on the
path. If it is not there, these tests are skipped.

## Use from Python

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

craft = hs.reference_boat()
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
mesh = hs.mesh(craft, solve)  # raises hs.GateFailed if a gate fails
print(mesh.report.table())

with tempfile.TemporaryDirectory() as folder:
    files = hs.export.paraview(mesh, Path(folder) / "vtk")
    print(f"{len(files)} files written")
```

`hs.Solve` holds the settings of the mesh, of the flow and of the viscous drag, and the engine
(design 6.8). The counts of the lattice of a lifting part come from the rule of
`solve.part(craft, "front_foil")` (the chordwise count from the time step, 16 strips on a foil,
8 on a strut) or from `hs.PartMesh` in `parts=`; `solve.with_part("front_foil", chordwise=5)`
changes some counts of one part, and `solve.with_(wake_core=0.0)` changes other fields. The two
give a copy whose errors name the line of that call. A solve gives three ids: `mesh_id`,
`flow_id` and `viscous_id`.

A craft gives one id for each layer (`craft.ids`, an `hs.CraftIds`; design 6.6): `shape` (the shapes
of the foils, the struts and the pods, the place and the hinge of each flap, the junction
declarations, the joint or mount of each foil, strut and pod, in body axes), `mechanism` (the
joints, the mounts, the travel of each flap and of each propeller speed, which command drives which
thing), `mass` (the body and the point masses), `propulsion` (the propellers and their open-water
records), `sensors` (the radars and the VN-300 units), `actuation` (the time constant and the
limits of each actuator), `hull` (the hull bodies), `references` (the reference files) and `whole` (the whole craft with the axes of its file: `craft.id`, the
craft id that the id of a saved project holds; `Project.id` is made from `craft.id` and the three ids of the solve). The
craft makes the whole id and the ids of the layers each at its first ask, and keeps them: `craft.id`
alone does not make the ids of the layers. A mesh records the shape id (`mesh.shape_id`), the mesh
id of its solve and the code id (`mesh.made_by`): it is good for each craft with that shape.
`hs.build` and the scene refuse a mesh of another shape and name the shape layer. A trim and the
result of a case record in `made_by` the ids of the layers that they read, the three ids of the
solve, the engine, the platform (`sim.platform`: the numpy version, or the GPU, the driver and the
Warp version; it is in no id) and the code id. A trim holds no id of the simulator: a simulator of
the craft with another time constant takes it. A state and a command also hold the actuation id,
so `advance` refuses them after an edit of a time constant. A refusal names each id that
differs.

```python
import hydrosandbox as hs

craft = hs.reference_boat()
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 engine="reference")
mesh = hs.mesh(craft, solve)
body = craft.body
heavier = hs.Craft(craft.name, craft.parts, actuators=craft.actuators,
                   body=hs.Body(body.mass_kg + 5.0, body.cg_m,
                                inertia_cg_kgm2=body.inertia_cg_kgm2))
assert heavier.ids.shape == craft.ids.shape and heavier.ids.mass != craft.ids.mass
sim = hs.build(heavier, mesh, solve)  # the mesh of the boat is good: one shape
print(mesh.made_by["shape"] == heavier.ids.shape, sim.document()["craft"]["mass"])
```

`craft.part("front_foil")` gives a part by its name; `craft.part("front_foil", hs.Foil)` also
checks that it is a foil, and the type checker then knows its kind. A name that is not a part
gives `hs.UnknownKeys` with the nearest names. `mesh.of(craft.part("front_foil", hs.Foil))` takes
the part object, not its name. `hs.Body(mass_kg, cg_m, gyradius_m=...)` takes the radii of
gyration (the inertia is `mass_kg * r * r` about each body axis) or `inertia_cg_kgm2=`, one of
the two. `pixi run python examples/reference_boat.py` prints the description of the reference
boat.

A saved craft loads with `hs.Project.load`. Run this from the root of the repository:

```python
import hydrosandbox as hs

project = hs.Project.load("vessels/minipoc/project")
mesh = hs.mesh(project.craft, project.solve)
print(mesh.report.table())  # a row of each gate for each lifting part
```

`pixi run python examples/saved_craft.py` prints the description and the gate table of the two
saved craft.

## A craft defined in Python

A craft is a Python object: `hs.Craft(name, parts, body=..., actuators=...)`. This block makes a
small craft with each kind of object, meshes it, builds a simulator, trims it and reads a load
and a joint load after one step:

```python
import hydrosandbox as hs

naca = hs.Airfoil.naca4("0012")
yaw = hs.Joint("yaw", (-0.8, 0.0, 0.0), (0.0, 0.0, 1.0), limits_deg=(-20.0, 20.0))
rake = hs.Joint("rake", (-0.8, 0.0, 0.05), (0.0, 1.0, 0.0), limits_rad=(-0.1, 0.1),
                parent=yaw)  # at_m: in the axes of the craft at zero angles, not of its parent
tray = hs.Mount("tray", (0.2, 0.0, -0.1))  # a fixed frame
flap = hs.Flap("flap", 0.75, limits_deg=(-10.0, 10.0))  # hinge at 75 % of the chord, all span
front_foil = hs.Foil("front_foil", sections=(hs.Section((0.05, -0.5, 0.6), 0.12, naca),
                                             hs.Section((0.05, 0.5, 0.6), 0.12, naca)),
                     flaps=(flap,))
strut = hs.Strut("strut", sections=(hs.Section((0.06, 0.0, 0.0), 0.08, naca),
                                    hs.Section((0.06, 0.0, 0.6), 0.08, naca)),
                 ends_on={"last": front_foil})  # its last end stands on the front foil
elevator = hs.Foil("elevator", sections=(hs.Section((-0.82, -0.25, 0.6), 0.07, naca),
                                         hs.Section((-0.82, 0.25, 0.6), 0.07, naca)), on=rake)
rudder = hs.Strut("rudder", sections=(hs.Section((-0.8, 0.0, 0.05), 0.06, naca),
                                      hs.Section((-0.8, 0.0, 0.6), 0.06, naca)),
                  on=rake, ends_on={"last": elevator})
prop = hs.Propeller("prop", (-0.8, 0.0, 0.5), 0.1, limits_revps=(0.0, 80.0), on=rake)
battery = hs.PointMass("battery", 4.0, (0.2, 0.0, -0.1), on=tray)
craft = hs.Craft("toy", [front_foil, strut, elevator, rudder, prop, battery],
                 body=hs.Body(30.0, (-0.1, 0.0, -0.2), gyradius_m=(0.3, 0.6, 0.6)),
                 actuators=[hs.FirstOrder("helm", yaw, 0.05),
                            hs.FirstOrder("flap_drive", flap, 0.05, limits=(-0.1, 0.1))])
print([str(c) for c in craft.controls()])  # ['yaw_cmd', 'flap_cmd', 'rake_cmd', 'prop_cmd']
print(craft.part("front_foil", hs.Foil).flaps[0].limits_rad)  # degrees in, radians inside
print(craft.ids.shape, craft.id)  # the id of the shape layer and of the whole craft

solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 8.0))
mesh = hs.mesh(craft, solve)  # the lattices and the lofts; the gates must pass
sim = hs.build(craft, mesh, solve)
trim = sim.trim_problem(motion=hs.STRAIGHT).solve(  # pitch and rake are solved
    {hs.flight.speed: 6.0, yaw.command: 0.0, flap.command: 0.0,
     hs.flight.height: 0.45})  # m above calm water: the foils at z 0.6 m are 0.15 m deep
state = sim.state(trim)
out = sim.advance(state, sim.command(trim), outside=sim.thrust_of(trim))  # one step
print(out.loads.of(front_foil).wrench_body[2])  # N, body z: the lift is negative (up)
print(out.joint_load_of(rake).total_nm)  # N m about the rake axis, at the pivot
```

- **Places.** Each place is in the axes of the craft file at zero joint angles (body axes here:
  +x forward, +y starboard, +z down). The `at_m` of a joint is also in these axes when the joint
  has a `parent`: a child joint does not give its place relative to its parent. `on=` puts a
  part on a joint (`hs.Joint`, a revolute joint) or on a mount (`hs.Mount`, a fixed frame,
  with an optional rotation); the joints and the mounts make the frame tree.
- **Sections.** `hs.Airfoil.naca4("0012")` gives a NACA section. `hs.Airfoil.from_dat(path)`
  reads a `.dat` file in Selig or Lednicer order (a relative path is read from the current
  folder). `hs.Airfoil.from_points(name, xy)` takes an (n, 2) loop in Selig order.
  `hs.Section(..., twist_rad=...)` turns the chord about the leading edge, right-hand about the
  span direction: a positive twist moves the trailing edge toward the lower side.
- **Limits.** A joint and a flap take `limits_deg` or `limits_rad`, one of the two; the craft
  keeps radians. A propeller takes `limits_revps`. These limits are the travel.
- **Commands and actuators.** A joint, a flap and a propeller own their signal (`.angle`,
  `.rate`, `.speed`) and their command (`<name>_cmd`, `.command`). `hs.FirstOrder(name, drives,
  time_constant_s, limits=None, rate_limit=None)` is a first-order lag on the command of what it
  drives; its `limits` clip the command and must be inside the travel, and `rate_limit` is its
  largest rate (rad/s or rev/s^2), the ramp of a motor drive. A thing with no actuator (`rake` and
  `prop` above) follows its command at once, inside its travel. One actuator that drives
  several things (`drives=[flap_port, flap_stbd]`) gives one command, `<actuator>_cmd`.
- **Junctions.** `ends_on={"first": part}` or `{"last": part}` on a foil or a strut declares on
  which part its end stands; the mesh joins the two lattices there ("Strip layout" under
  "Validation" gives the rule). `end_gap_m={"last": 0.06}` states a length for a declared end:
  the end is continued along its span to the other part, by that length at most.
- **The other side.** `hs.reflected(part, name="elevator_port", plane_y_m=0.0)` gives the
  reflection of a typed foil or strut about the plane y = `plane_y_m` of the craft file. The
  plane must be the plane of symmetry of the craft (it can be one only when the file has
  starboard along +y or -y): 0 when the origin of the file is on the centre plane; for the
  kitefoil file, whose y = 0 is 0.088 m off its centre plane, `plane_y_m=0.088`. The
  reflection gives the sections in the reverse order with each y mirrored (`2 plane_y_m - y`),
  each flap `eta` `(a, b)` as `(1 - b, 1 - a)`, each joint of the `on` chain with its place
  mirrored and its axis by `reflected_axis(axis, False)` (equal commands give mirror-image
  motions), each mount of the chain with its place mirrored (a mount with a rotation is
  refused), and the ends of `ends_on` and of `end_gap_m` swapped (on the same parts, with the
  same lengths). Give the name: the name of
  each flap, joint and mount must be the part name or start with the part name and `_`, and the
  new part name takes its place (`elevator_stbd_flap` becomes `elevator_port_flap`). The axis
  rule gives mirror-image motions: two rudders toe in on equal commands. For two rudders that
  steer the same way, give the yaw joint of the reflection yourself with `reflected_axis(axis,
  True)` (`vessels/minipoc/minipoc.py` gives its two yaw joints one axis with no y part: that
  is this form). A part with a shape source and a pod are refused: place their other side from
  the file, or write it.
- **Lookups.** `craft.part("front_foil", hs.Foil)` gives a part and checks its kind;
  `craft.thing("rake", hs.Joint)` gives a joint, a flap or a propeller. `craft.controls()` gives
  the commands in order: the actuators first, then each thing with no actuator.
- **Ids and the mesh.** `craft.ids` gives one id for each layer (shape, mechanism, mass,
  propulsion, sensors, actuation, hull, references) and `craft.id` the whole craft (see "Use from Python"). A mesh
  holds the lattices and the lofts of the shape layer only: it is good for each craft with the
  same shape id, so an edit of a mass, a joint travel or an actuator keeps it.

### A craft written in the axes of its CAD model

`hs.Craft(..., axes=hs.Axes(forward, starboard, down))` says in which axes the numbers of the
craft are written. Each word names the axis of the file that is body forward, body starboard and
body down. A CAD model with x forward, y to port and z up is `hs.Axes("+x", "-y", "-z")`. The
default is the body axes, `hs.Axes.BODY`. A mirror is not a rotation: it is refused.

When the craft is made, it turns each place, direction, axis and inertia of the parts, the body,
the joints and the mounts to body axes, by index and sign: the numbers stay exact. The origin
does not move. The craft holds the turned objects: `craft.part(name)`, `craft.parts`,
`craft.body` and `craft.thing(name)` are in body axes, and the mesh, the simulator and the
scene read them. `craft.axes` keeps the axes of the file. A chord, a twist, a flap, a travel, a
pod station and an airfoil are not turned. A body from radii of gyration gets its radii in the
order of the body axes. A zero of the file is +0.0 in body axes.

- A twist and a flap angle keep their meaning after the turn: right-hand about the lateral
  direction `m`. A joint angle is right-hand about its axis as written: the axis is turned with
  the rest, so the motion is the same.
- The order of the sections is judged in body axes: list a foil from port to starboard to have
  its upper side up. A segment along body x is refused at the first use of the shape (the mesh,
  the named points), as in body axes.
- A propeller with no `axis` pushes forward and a radar with no `boresight` looks down, in each
  file. A given direction is in the axes of the file.
- The axis of a pod goes from its nose to body aft (-x of the body) in each file. Its stations
  are a distance from the nose and a radius: they are not turned.
- The objects of the file are not the turned objects. `craft.own(item)` gives the object of the
  craft for a part or a thing as the file writes it. `result.loads.of`, `result.wrench`,
  `out.loads.of`, `out.joint_load_of` and `trim.buoyancy_of` take the objects of the file too.
  `mesh.of` and `mesh.loft_of` do not (a mesh is good for each craft with its shape, and it does
  not know the axes of a file): give them `craft.part(name)`.
- A second turn. `craft.part(name)`, `craft.parts`, `craft.thing(name)` and `craft.body` are in
  body axes. The turn writes a mark after the site of each object that it makes
  (`"minipoc.py:12, turned to body axes"`), and a craft with axes other than `hs.Axes.BODY`
  refuses an object with the mark (`hs.InvalidDefinition`: the object is in body axes already).
  These routes keep the mark and are refused: a craft made from `craft.parts` with
  `axes=craft.axes`; `dataclasses.replace(craft.part(name), ...)` put into a new craft in other
  axes; `hydrosandbox.definition.reflection` applied to the sections of `craft.part(name)`; the
  parts of a loaded project. Give the objects as the file writes them, or make the craft with
  `axes=hs.Axes.BODY` (the same boat). One route stays open: an object that you make again field
  by field (for example a new `hs.Joint(...)` from the fields of a turned joint) has a new site
  and no mark; for a map that is its own inverse (z up: `hs.Axes("+x", "-y", "-z")`) a second
  turn of it gives no error and puts that object upside down. The mark is in no id and in no
  equality.
- The document and the saved project hold the turned parts and the axes of the file; a load gives
  the same craft. One boat written in two axes has one id for each layer (a mesh of one is good
  for the other) and two whole ids.
- A result is in body axes. `result.wrench(part, about="cg").in_axes(craft.axes)` gives the
  wrench in the axes of the file.

```python
import hydrosandbox as hs

naca = hs.Airfoil.naca4("0012")
z_up = hs.Axes(forward="+x", starboard="-y", down="-z")  # x forward, y to port, z up
rake = hs.Joint("rake", (-0.8, 0.0, -0.1), (0.0, 1.0, 0.0), limits_deg=(-5.0, 5.0))
elevator = hs.Foil("elevator", sections=(hs.Section((-0.8, 0.3, -0.6), 0.08, naca),  # port
                                         hs.Section((-0.8, -0.3, -0.6), 0.08, naca)),
                   on=rake)
radar = hs.HeightRadar("radar", (0.5, 0.0, 0.3))  # no boresight: it looks down
body = hs.Body(70.0, (0.0, 0.0, -0.3), gyradius_m=(0.5, 0.8, 0.8))
craft = hs.Craft("cad", [elevator, radar], body=body, axes=z_up)
print(craft.part("elevator", hs.Foil).sections[0].le_m)  # (-0.8, -0.3, 0.6): body axes
print(craft.thing("rake", hs.Joint).axis)  # (0.0, -1.0, 0.0): a zero of the file is +0.0
print(craft.part("radar", hs.HeightRadar).boresight)  # (0.0, 0.0, 1.0): body down
lift = hs.Wrench((0.0, 0.0, -500.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))  # up is -z in the body
print(lift.in_axes(craft.axes).force_n)  # up is +z in the file: [0, -0, 500] (in_axes keeps -0)
```

## Craft files

### A craft file

A craft file is a Python file that makes a craft (design 5, 7.1); its name ends with `.py`
(`hs.load` refuses another path). Read
`vessels/minipoc/minipoc.py` as the example. The file has a function `craft(p: hs.Params) ->
hs.Craft`, and it can have a function `solve(p: hs.Params) -> hs.Solve` (the solve settings of
the boat). Nothing happens at import. `hs.load(path)` runs the file, calls the two functions and
gives `hs.Loaded(craft, solve, params, path, set_name)`.

- **Axes.** The file must give `axes=` to `hs.Craft` (`axes=hs.Axes.BODY` for body axes).
  `hs.load` refuses a craft with the default axes.
- **Parameters.** `p.number(name, value, low=..., high=...)` gives the value of a parameter and
  records it (`loaded.params`: each `hs.Parameter` with its value, range and written value).
  With no other source the value is the written value. Values from outside the file come from
  the params file or from `params=` of `hs.load` (see "Parameters and the params file").
- **Paths.** A relative path of an outside file (`hs.FoilFile`, `hs.SolidFile`, `hs.Reference`,
  `hs.OpenWater.read`) is read from the folder of the craft file, not from the current folder.
- **Errors.** An error of the file comes back with the path and the line of the craft file.

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

loaded = hs.load("vessels/minipoc/minipoc.py", params={})  # the written values; no params file
assert loaded.craft.name == "minipoc" and loaded.solve is not None
assert [(each.name, each.value) for each in loaded.params] == [("mass_kg", 55.54),
                                                                ("incidence_deg", 2.0),
                                                                ("full_band", 0.0)]
with tempfile.TemporaryDirectory() as folder:  # a craft file with no axes= is refused
    path = Path(folder) / "no_axes.py"
    path.write_text("import hydrosandbox as hs\n\n\ndef craft(p):\n"
                    "    ballast = hs.PointMass('ballast', 1.0, (0.0, 0.0, 0.0))\n"
                    "    return hs.Craft('bare', [ballast], body=hs.Body(\n"
                    "        10.0, (0.0, 0.0, 0.0), gyradius_m=(0.1, 0.1, 0.1)))\n")
    try:
        hs.load(path)
    except hs.InvalidDefinition as error:
        refusal = error.message
assert "a craft file must say in which axes it is written" in refusal
```

The saved project. `vessels/<craft>/project/` holds `craft.json` and `solve.json`, the written
form of the craft file (design 7.5). Do not edit them: `pixi run python -m vessels.projects`
writes them again from the craft files (`vessels/projects.py`; about 1 s, it opens no STEP
file). The documents keep the relative paths as the craft file writes them.
`hs.Project.load(folder)` reads these paths from the parent of the project folder, or from
`files_from=`. `hs.Project.save(folder)` refuses, and writes nothing, when a relative path has no
file in the parent of `folder`: save a project beside its craft file.

### Parameters and the params file

The params file keeps named sets of parameter values for one craft file (design 7.4). A set is a
load case: a study or the studio changes the values in this file, and the craft file stays as it
is written.

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

CRAFT = """import hydrosandbox as hs


def craft(p):
    boat = hs.reference_boat()
    body = boat.body
    mass_kg = p.number("mass_kg", 70.0, low=60.0, high=90.0)
    return hs.Craft("boat", boat.parts, actuators=boat.actuators, axes=hs.Axes.BODY,
                    body=hs.Body(mass_kg, body.cg_m, inertia_cg_kgm2=body.inertia_cg_kgm2))


def solve(p):
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
"""
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "boat.py"
    path.write_text(CRAFT)
    assert hs.read_params(path) is None  # no params file: the written values
    hs.write_params(path, hs.ParamSets({"heavy": {"mass_kg": 80.0}, "light": {"mass_kg": 65.0}},
                                       use="heavy"))
    print(path.with_name("boat.params.json").read_text())  # {"use": "heavy", "sets": {...}}
    loaded = hs.load(path)  # the set in use
    assert (loaded.set_name, loaded.craft.body.mass_kg) == ("heavy", 80.0)
    assert hs.load(path, params="light").craft.body.mass_kg == 65.0  # a set by its name
    assert hs.load(path, params={"mass_kg": 75.0}).craft.body.mass_kg == 75.0  # values
    assert hs.load(path, params={}).craft.body.mass_kg == 70.0  # the written values
    try:
        hs.load(path, params={"mass_kg": 95.0})
    except hs.InvalidDefinition as error:
        refusal = error.message  # the parameter, the value 95 and the range 60 to 90
assert "mass_kg" in refusal and "95" in refusal
```

- **The file.** `<stem>.params.json` beside the craft file `<stem>.py` (for a link to a craft
  file: beside the real file). Its form: `{"use": "<set name>" or null, "sets": {"<set name>":
  {"<parameter>": <number>, ...}, ...}}`.
- **The load.** `hs.load(path)` takes the set in use when the file exists (`"use": null`: the
  written values). `params="light"` takes a set by its name. A mapping gives the values. An
  empty mapping gives the written values and reads no file. A parameter that a set or a
  mapping does not name takes its written value. `loaded.path` is the resolved path of the
  craft file and `loaded.set_name` the name of the set (None with no set).
- **Git.** `*.params.json` files are git-ignored (except those in `examples/guide/`). A test
  session stops when an untracked params file sits under `vessels/`, `examples/`, `tests/` or
  `studio/server/tests/`.
- **The checks** (`hs.InvalidDefinition`). The whole file is checked when it is read: JSON with
  the two keys `use` and `sets` only, each value a finite number, `use` null or the name of a
  set. A value outside `low..high` is refused with the parameter, the value and the range. A set
  or a mapping that names a parameter that the craft file does not ask is refused with the
  names that exist.
- **The reader and the writer.** `hs.read_params(path)` gives an `hs.ParamSets` (None when there
  is no file). `hs.write_params(path, sets)` writes the file through a temporary file and a
  rename (the sets and the names in text order, an indent of 2) and gives its path.
- **Ids.** No id holds the name of a set: a set is a name for values. Two loads with the same
  values give the same ids, and so the same kept results.
- **The commands** take the set in use of the params file of a craft file; no option chooses
  another set. A saved project folder has no params file.

Limits: a set holds values only, not a motion or a point (the point that the captive wake
follows is an open point of the design). A parameter has no unit: `hs.sensitivity` reads it from the end of the
name (`mass_kg`: kg).

### A part from a `.foil` file

`hs.FoilFile(path, at_m)` reads a Gomboc `.foil` file; the read is kept in memory by the SHA-256
of the bytes. `at_m` is the place of the origin of the file, in the axes of the craft file. The
axes of the file are fixed by the format (x forward, y to port, z up), so a craft turns `at_m`
only. `file.foil(name, elements, *, incidence_deg=0.0, flaps=(), on=None, ends_on=None)` and
`file.strut(name, elements, *, on=None, ends_on=None)` make a `hs.Foil` and a `hs.Strut` from
elements of the file (one name, or a tuple of names in the order of the span). The shape reads
the laws of the file as they are.

- **Elements and breaks.** Each element of the file is an element of the part
  (`shape.elements`, each with its `eta` range). Where two elements meet, the shape has a break
  (`shape.breaks`). `eta` is the fraction of the length of the leading-edge line.
  `result.loads.element(part, name)` gives the loads of one element.
- **Incidence.** `incidence_deg` turns each element about its quarter-chord line (as
  `SpanwiseElementRotation` of Gomboc). A strut has no incidence.
- **Flaps.** `span_m={element: (from_m, to_m)}` gives the place of a flap in metres along the
  leading-edge line of each element, from the end of the element that is nearer to the plane
  y = 0 of the craft axes. A flap with no hinge takes the hinge of the file (`HingePosition` of
  its section). A flap can give `eta=` in place of `span_m`.
- **Refused.** A twist law that is not zero (no file says how Gomboc applies it). Two elements
  that meet at a jump of the section (of the lateral direction, the chord or the trailing edge):
  cut the file into two parts, or change the file.

```python
import hydrosandbox as hs

front = hs.FoilFile("vessels/minipoc/assets/front_251017_v4.foil",
                    at_m=(0.86759, -0.372125, -0.04861))  # in body axes here
flap = hs.Flap("flap_port", limits_deg=(-7, 15),  # no hinge: the hinge of the file, 0.5948
               span_m={"WingIBPort": (0, 0.327), "WingOBPort": (0, 0.182)})
wing = front.foil("front_foil", ("WingOBPort", "WingIBPort", "WingIBStbd", "WingOBStbd"),
                  incidence_deg=2.0, flaps=(flap,))
strut = front.strut("front_strut_port", "StrutPort", ends_on={"last": wing})
assert [item.name for item in wing.shape.elements] == ["WingOBPort", "WingIBPort",
                                                       "WingIBStbd", "WingOBStbd"]
assert [round(item.eta, 4) for item in wing.shape.breaks] == [0.1933, 0.5004, 0.8075]
```

### A part cut from a solid

`hs.SolidFile(path, placement)` names a STEP file and its place, `hs.Placement(at_m, axes,
unit)`, with `axes` and `at_m` against the axes of the craft file (see "Outside files: placement
and references"). `file.foil(name, solid, *, flaps=(), on=None, ends_on=None, inset_m=None)` and
`file.strut(name, solid, *, on=None, ends_on=None, inset_m=None)` make a part from the solid of
that name in the file (`vessels/kitefoil/kitefoil.py`: `hs.SolidFile(STEP,
hs.Placement(unit="mm")).foil("front_wing", "Skin mit Leitprofilen[1]")`). The part does no CAD
work when it is made: the mesh opens the file and cuts the solid. A flap must give its hinge.

- **The span axis.** The cut planes are normal to body y for a foil (from port to starboard) and
  to body z for a strut (from its top down). The two end cuts are `inset_m` inside the ends of
  the box of the solid (default: 0.005 of its extent at each end).
- **The cuts.** `hs.Solve(solid_cuts="tolerance", solid_tolerance=0.01)` are the defaults: the
  solve chooses the cuts so that the straight blend between two cuts is within
  `solid_tolerance` x the mean chord of the solid. The rule measures the blend at three places of
  each interval, and the chord ends at its middle, each within 0.75 of that limit. It does not
  see two kinks in one interval or a feature between its places, and a longer trailing edge with
  its kink near a cut can pass with an edge miss up to 1.5 x the limit.
  `solid_cuts="lattice"` cuts at each lattice line: only for a solid that cuts in less than
  about 50 ms.
- **The gate.** `source_distance` measures the blend against the solid at 200 places of `eta`
  (`GATE_PLACES`, 1/199 of the span apart), against the whole limit. It is one-sided: it does
  not see a part of the solid outside the blend at the trailing edge.
- **The store.** The cuts are kept in the memory of the process, and in a store when you give
  one: `hs.mesh(craft, solve, store=hs.Store(folder))`, or `--kept FOLDER` of each `hs`
  command on a craft (each has a default folder; `--no-kept` keeps the cuts in memory). A first build of the kitefoil cuts its file 217 times, for about one
  minute; the record `docs/validation/stage3.md` gives the time of its last run. A build from
  the store takes 0.24 s there.
- **Guards.** A cut that is thinner at 0.05 of the chord than at 0.95 (its round end is aft) is
  refused: check the forward axis of the placement. A cut near a seam of the solid that is not
  an airfoil is made again 3e-4 of the extent to each side, at a place that the code chose.

```python
import hydrosandbox as hs

loaded = hs.load("vessels/kitefoil/kitefoil.py")  # no CAD work: the mesh cuts the file
wing = loaded.craft.part("front_wing", hs.Foil)
assert wing.source is not None and wing.source.kind == "solid_file"
assert loaded.solve is not None and loaded.solve.solid_cuts == "tolerance"
```

### The drag tables step

`hs.Solve(tables="kept")` takes the drag table of each airfoil of the craft from the store that
`hs.build` gets: `hs.build(craft, mesh, solve, store=hs.Store(folder))`.
`hs.tables_needed(craft, solve, store=store)` lists the tables that the store does not keep
(`hs.TableJob`). A build with a missing table is refused (`hs.MissingKeys`). The build writes the
jobs to a file in the folder of the store, and the message lists each missing table and gives
one command that makes them all. Then build again:

```bash
pixi run -e tables make-tables <jobs file>   # NeuralFoil, in the pixi environment tables
```

The key of a table holds the airfoil points (9 significant digits), the hinge, the flap travel,
the Reynolds range (rounded outward on a grid of factor `2 ** 0.25`), the two transition
settings and the version of the maker: so a table is made again only when one of these changes.
Tables given by hand (`tables=hs.read_section_tables(folder)`) do not use this step. A limit:
the kept route has one table for each airfoil, so an airfoil with two hinge places (two foils
with one section and two hinges) is refused. Give one hinge place, another section, or the
tables by hand.

```python
import tempfile

import hydrosandbox as hs

craft = hs.reference_boat()
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 engine="reference", tables="kept")
with tempfile.TemporaryDirectory() as folder:
    store = hs.Store(folder)
    jobs = hs.tables_needed(craft, solve, store=store)
    assert [job.airfoil.name for job in jobs] == ["NACA 0012", "NACA 4412"]
    try:
        hs.build(craft, hs.mesh(craft, solve), solve, store=store)
    except hs.MissingKeys as error:
        command = error.data["command"]  # the command, with the jobs file in the store folder
assert command.split()[-2] == "make-tables"
```

## Run a case

`hs.build(craft, mesh, solve)` joins a craft, its mesh and its solve settings (`hs.Solve`; the
shape id of the craft and the mesh settings of the solve must be those of the mesh, the other
layers of the craft and the flow and the viscous settings can be other). It runs the cases on
the engine of the solve: the GPU engine (`engine="warp"`, the default: fp32 on a CUDA device;
`hs.build(..., device=)`, `"cuda:0"` when not given), or the fp64 NumPy reference on the host
(`engine="reference"`: the test oracle, no GPU). With the default engine and no CUDA device,
`hs.build` raises `hs.NoDevice`. The two engines give a result of the same form. On the cases
of the bands of design 19.27 (with the wake core) each part load of the GPU engine is within
1e-4 of the largest part load of the reference (for a small `wake_core` at a welded strut foot,
see the limits below). A GPU build solves one test case on the two engines:
`sim.fp32_difference`, the difference of the circulation.

A part that moves trailing edge first is outside the lattice model: the wake of the lattice
leaves the trailing edge, so the model does not hold when the flow is more than 90 degrees from
the chord of a part (with its joint angles counted). The result then has the health line `flow
from the trailing edge of <parts>: outside the lattice model`, in a captive case and in a march,
on the two engines (design 19.29). A march gives one line for each set of parts, with the steps
that had it (for example `steps 5 to 7: flow from the trailing edge of elevator, rudder: outside
the lattice model`; see "The health of a result" below). The run goes on. The loads
have no value in that state. Measured on the reference boat at 6 m/s with the aft yaw joint at
+0.35 rad (design 19.28, "Limits"): a captive case at 95 to 105 degrees gives loads 16 to 2,200
times those with no joint angle on the reference, and with `free_wake_m=None` the loads of a
march grow step by step from about 93 degrees (at 95.1 degrees the largest part force is 3.9e21
N after 80 steps, against about 3.7e3 N). With the default free wake this was not seen (the
limits of the free wake, below). The stall angle, which
comes far before 90 degrees, has no line yet: it needs the section tables of stage 3.

Record item 14 (`docs/validation/stage2a.md`, section 14; design 19.28) compares the two engines
on the 12 marches (200 steps) and the 10 captive cases of the bands. With the wake core the
largest difference of a part load is 5.5e-6 of the largest part force and 1.2e-5 of the largest
part moment, and the largest solve residual is 7.7e-7 (bands 1e-4 and 1e-5). Two limits:

- A small wake core at a welded strut foot. `wake_core` 0 on a craft with a welded junction
  is not a supported state (ruling of Denis, 2026-11-27): each result gets the line of
  `junction_without_core`, and the engines are not held to their bands there. A load point a
  few micrometres from a vortex line of the other part gives an fp32 result that differs from
  the reference, in the kernel tests, by up to 1.9e-3 of the largest velocity, 1.8e-3 of the
  largest strip force and 1.6e-3 of the largest part force; the 200-step march of the boat
  differs by 1.70e-3 in force and 1.66e-3 in moment. The tests keep only guards on the size of
  these known differences (at most 3 times the measured value). A small core above 0 has no
  line: measured (a captive case and a march of 60 steps), in band at
  `wake_core` 0.01 and above on the boat and on the T ahead with the 4412 foil, and above the
  run band at 0.003 on the T (5.6e-4) and at 0.001 on the boat (3.1e-4). `sim.fp32_difference`
  does not show it: it is of the circulation of the test solve (3.5e-7 on the boat while the
  part loads differ by 1.7e-3).
- A flow more than 90 degrees from the chord of a part (above; 9 captive cases in the record):
  the boat at 6 m/s, sway to port, the yaw joint at +0.35 rad. At a leeway of 70 and 71
  degrees (90.1 and 91.1 degrees at the aft parts) the engines agree and the result has the
  line of the simulator. At 75 to 85 degrees (95 to 105 degrees) the largest part force of the
  reference is 16 to 2,200 times that with no joint angle (the GPU engine: 16 to 1,000 times);
  the result has the same line, and the GPU result has the residual line too. (A probe with
  the yaw joint at +0.2 rad gives up to 5.4e4 times at 100.5 degrees.) With the yaw joint at
  -0.35 rad each leeway to 85 degrees is in band with no line. The numbers of a march are in
  design 19.28.

A flow step on the GPU (RTX 5060 Ti; the ring wake, no particle wake, no image; p50 of 200
steps, record item 15e) takes 1.41 ms for the boat (surge 6, sway 0.5, heave 0.2 m/s) and
2.36 ms for the MiniPOC (8 m/s at 2 deg) with `free_wake_m=None`, 1.97 ms and 3.87 ms with the
default free wake, and 3.76 ms and 11.09 ms with `math.inf` (the free wake, below). Record item
14e gives the time of each phase with `free_wake_m=None`. This is the time of the real-time
engine, with no pass value: the 4 ms of design 19.1 is for the step with the particle wake and
the image.

The simulator runs two kinds of case:

- `hs.Captive`: body velocities and joint and flap angles that are held. One steady solve with a
  straight wake along the onset flow (100 lattice spans long). A mapping of flight quantities is
  a captive case with no angles. At a junction the wakes start as rule E says (below). The
  fields of the result list the wake rings and then the patch triangles of rule E.
- `hs.Prescribed`: the body velocities and the angles as laws in time (`hs.Hold`, `hs.Sine`,
  `hs.Step`, `hs.Samples`, or a number) for a duration, with an optional frozen gust
  (`hs.SineGust`). A time march with the ring wake of `katz1991` §13.12, one row for each step
  of `dt_s` (the time step of the solve). The aft corners of the trailing-edge rings are on
  their node lines (rule D, below). By default the free wake nodes move with the flow after the
  loads of each step (the free wake, below). The fields list the wake rings and then the patch
  triangles of the last step.

The wake core (design 19.15). A wake segment has the solid-body vortex core of `walree1999` §5.2
at the points of the other lifting parts: when such a point is nearer to the line of the segment
than the core radius `rc`, the velocity of the segment is the velocity at the point moved out to
`rc` on the same radial line, times `r / rc`. The core radius is `delta_v / 2` times the size of
the wake element across the segment (its width for a trailing segment, its length along the flow
for a spanwise segment; "the length or width of the vortex segment, as appropriate"), so a point
in the centre of a wake element gets no change; `delta_v = 1.0` is "a practical value" of the
source. A bound segment has no wake core (the junction core below is a separate rule), the wake
of a part has no core on its own points, and the leading segment of the newest wake row and the
far segment of the straight wake have no core.
These parts of the rule have no source: one radius from the smaller element on a line that two
elements share, and the segments with no core (a consistency rule: the leading segment of the
newest row and the aft edge of the trailing-edge ring must cancel). The core on the points of
other parts only is a reading of the source, which applies the core to the interaction of two
foils; each band of one wing keeps its value. The source names the control points (our
collocation points) only; the same core at the middles of the bound segments, where the loads
read the velocity, is a choice of this design with no source (design 19.16). The source also
says that with a core the potential does not satisfy the Laplace equation, that in reality the
wake sheet cannot pass through the aft foil, and that "for a larger delta_v value the induced
velocity reduces too much". `wake_core=1.0` of `hs.Solve` sets `delta_v`; 0 gives no core (the law
before; on a mesh with a snapped junction end, `Mesh.snapped_ends`, with a record or with a note
only, each captive and each prescribed result then gets the health line `"wake_core 0 with a
junction (<part> on <other>, ...): the loads at the junction have no core and are not valid
(design 19.23)"`, and the loads are computed as before), a value below 0 is refused, no upper limit
is set, and the value is in the solve document (it changes the flow id of the solve). A solve
document with no `wake_core` reads as 1.0.

The free wake (design 19.31). In a march, after the loads of each step, each free wake node (a
corner of a wake ring, or a start corner of the wake) moves by `dt * v`. `v` is the velocity at
the node that the bound rings, the wake rings and the patch triangles of rule E (below) induce
with the circulation of the step (`katz1991` §13.12, Eq. 13.153 and 13.154: "each vortex must
move with the local stream velocity"). The circulation of a wake ring does not change. The next
step then moves each node with the body motion, as before. So the sheet of a front foil sinks
with its own downwash, and its place at an aft foil changes (the prototype of design 19.31: on
the reference boat at 6 m/s the front sheet is 28.7 mm below the elevator, against 0.6 mm with
no free node; on the kitefoil it now goes through the stabiliser) (`godo2023` §2.5.2:
"A minor vertical convection of the wake might hence have significant effects on the induced
velocities on downstream hydrofoils"). The time scheme is explicit, one velocity for each step
(`katz1991`). The corners of one node get one displacement, so the rings stay closed and the
rows next to a junction keep the common line of rule E (a test on each engine). A wake node that
is not finite stops the march with the fault `"fault, not a number in the wake"`, and the state
is not written.

`free_wake_m=0.0` of `hs.Solve` sets which nodes are free. The limit `x_lim` is the x of the
aftmost trailing-edge node of the lifting parts minus `free_wake_m`. A node moves by `weight *
dt * v`. The weight is 0 for a node at or behind the limit (`x <= x_lim`), 1 for a node two
wake rows or more ahead of it (`x >= x_lim + L`, `L = 2 * nu[0] * dt`), and `(x - x_lim) / L`
between them. So the load does not jump when a joint angle moves the limit by a small length.
The ramp and its length have no source.
The values: 0 (the default: the nodes ahead of the aftmost trailing edge), a length in m (the
nodes up to that length behind it), `math.inf` (each node), or None (no node moves: the wake of
design 19.25, the results of before bit for bit). A node that is no longer free keeps its place and
moves with the body motion only. A limit on the free length has a source (`godo2023` §2.5.2
deforms "only the upstream section of the wake"; `willis2006` §5.2.3 computes no induced
velocity for the far wake); the place of the limit at the aftmost trailing edge has no source.
It is measured on the reference boat at 6 m/s. The prototype of design 19.31 (its form of the
limit, a length behind each trailing edge): the elevator Fz is 74.31 N with the nodes free for
0.4 m behind each trailing edge, 72.811 N to the elevator trailing edge and 72.794 N with each
node free, against 75.77 N with no free node. The simulator (rule 3, record item 15): 72.994 N
with 0, 72.824 N with 0.4 and 72.808 N with `math.inf`, against 75.78 N with None. The default
0 is the decision of Denis: an aft foil gets the full effect of the sheet ahead of it. With 0 a
node moves only when it is ahead of the aftmost trailing-edge node of the craft (one x for the
whole craft), and it moves with the full step two rows ahead of it. So in forward motion a
craft with each trailing-edge node at one body x has no free node and no node in the ramp (the
lone rectangular wings of the bands keep their values, and have the bits of `None`), but the
inner span of a swept wing alone has free nodes. When its trailing edge is at one body x, the
wake of the aftmost part does not move with 0. Limit: this holds with no earlier reverse. After
a reverse that leaves wake nodes ahead of the aftmost trailing edge, the first forward steps
have free nodes, also on a lone wing (see the limits below). On a step with no forward motion
(`nu[0] <= 0`) no node is free, with each value (rule 9, the limits below). A value below 0 or not a
number is refused. In a solve document `free_wake_m` is a number, `null` (None) or
the text `"inf"` (JSON has no infinity).

The core at a wake node. `katz1991` §14.1: "an artificial vortex core (or cut-off distance)
must be defined". The form is the solid-body core of the wake core above (`walree1999` §5.2),
at each wake node, also at the nodes of the same part. A wake segment and a patch edge have the
radius of the wake core; a bound segment has `wake_core / 2` times the size of its ring across
the segment. These two radii at a wake node have no source (the size rule of `walree1999` §5.2
put on a bound ring; on the MiniPOC elevators the bound core changes the load from -21.8 N to
-18.3 N in the prototype of design 19.31). `wake_core=0` gives no core here too.

What the tests of design 19.31 measure (the default tests and `pixi run test-all`):

- A lone flat rectangular wing, aspect ratio 6, 4 x 24 rings, 10 degrees, each node free, against
  NACA Report 651 (`silverstein1939`, measured): the largest downwash angle in the plane of symmetry
  at each x of the report from 0.6 to 1.6 semispans behind the quarter-chord point is within 0.419,
  0.344, 0.441, 0.200 and 0.479 deg of the measured curves for the five lift coefficients (band 0.5
  deg; the report gives its angles as "accurate to within about ±0.25°", and two of its figures
  differ by up to 0.5 deg for one case). From 0.62 to 1.62 semispans the sheet sinks by 9.275
  percent of the semispan for C_L = 1, against 9.798 measured (-5.3 %; band 10 %). The slope of the
  sheet over the tangent of its downwash is 1.032 from 0.5 to 2 chords and 1.011 from 2 to 4 chords
  behind the trailing edge (band 0.95 to 1.05), and 1.124 in the first half chord (a record; design
  19.31 states 1.10). At each node from 0.5 chord it is 1.0776 at 0.54 chord and 1.0523 at 0.79
  chord, and above 1.05 from 14.75 chords to the cut (a record with no band: the interval form is
  test 3, amendment 1). Half the time step changes the height at 3 chords by
  -2.30 % (a record).
- The reference boat at 6 m/s on the GPU engine (`tests/validation/test_free_wake_craft.py`): the
  elevator Fz is 72.994 N with `free_wake_m` 0, 72.824 N with 0.4 and 72.808 N with `math.inf`. Test
  5 compares 0.4 with `math.inf`: 0.02 %, band 0.1 %. The value at 0 is 0.26 % above that at
  `math.inf` (a record and a limit of the default: on the reference boat with 0 no node of the
  elevator wake is free, because rule 3 takes one x for the craft; the guard of the test is 0.5 %,
  no source). Twice the strips change the elevator Fz by -0.12 % (band 0.5 %). In 800 steps the
  elevator Fz has a trend of -0.000002 N in the last 100 steps (limit 0.01 N, a guard against a
  regression, no source) and no health line. With a sway of 0.5 m/s and the aft T-foil moved -60 to
  +60 mm along y, the sway effect on the elevator is a line of 0.118 N/mm; the largest distance from
  the line is 1.19 N (band 2 N).
- The two engines agree in the run band (1e-4) on short free marches of the reference boat, the
  MiniPOC and the kitefoil (one boat march with joints in motion, a yaw rate and a pitch rate):
  the largest run error is 2.5e-6 (force) and 1.2e-5 (moment); it is that of the march with a
  stop, with rule 9 (the limits below).
- A flow step on the GPU (above): with the default the MiniPOC step is 3.87 ms, under the 4 ms
  budget of design 19.1 by a thin margin; with `math.inf` it is 11.09 ms. The GPU was shared
  for that record: `nvidia-smi` gave a utilization of 72 % before the times and 92 % after
  them (record item 15e). Two records on an idle GPU (0 %, the same method, 3 runs of 200
  steps). Tree 0f937ee, before the rule 9 kernel: the MiniPOC p50 with the default is 3.815,
  3.821 and 3.807 ms (p90 3.85 to 3.86), and the boat 1.929, 1.945 and 1.937 ms. Tree 5c4b2f1,
  the head with rule 9, the CPU load average 3.7 from other sessions: the MiniPOC p50 is 2.38
  to 2.40 ms with None and 3.88 to 3.89 ms with the default (p90 4.00 to 4.13 ms), and the
  boat p50 with the default is 1.97 to 2.00 ms. None is slower by the same share as the
  default (about 3 to 5 %), so the difference is the machine load, not the rule 9 kernel. With
  a loaded CPU the p90 of the MiniPOC with the default passes the 4 ms of the budget. So the
  thin margin is real: it is not an effect of a busy GPU. This is not a pass value. With
  the weight (amendment 2 of design 19.31) the ramp is ahead of the limit and no node is added
  to the set of the switch (724 active nodes on the boat, 890 on the MiniPOC). Measured in
  turn with the switch, 4 pairs, with the machine under load from another job: boat p50 2.077
  to 2.231 ms against 2.107 to 2.149 ms, MiniPOC 4.201 to 4.786 ms against 4.290 to 4.336 ms
  (the last pair had a load peak). No added cost is seen. The ramp behind the limit, which
  was built first and dropped, had 854 and 1088 active nodes and 4.05 ms on the MiniPOC.
  The exact wake cut (design 19.33) adds two small kernel launches. Measured in turn with the
  head before it, 4 pairs, CPU load average 3 to 9: boat p50 1.968 to 2.011 ms before against
  1.998 to 2.043 ms with the cut, MiniPOC 3.878 to 3.930 ms before against 3.893 to 3.937 ms
  (a fourth value of 7.640 ms was left out: another job used the GPU). The cost is about 0.03 ms
  on the boat and 0.02 to 0.04 ms on the MiniPOC. The design had expected no change.

Record item 15 (`docs/validation/stage2a.md`, the GPU engine, `free_wake_m=None` against the
default) gives the numbers of the craft:

- The reference boat at 6 m/s: the front sheet is 28.1 mm below the elevator (0.6 mm with
  None); the elevator Fz is 72.99 N against 75.78 N (-3.67 %), the front foil Fz -594.76 N
  against -594.89 N. Twice the strips change the elevator Fz by -0.12 % (+1.01 % with None).
- The kitefoil at 5 m/s and 2 deg (the top of the speed range of its solve): the front sheet goes
  through the stabiliser (+1.2 mm, -26.7 mm with None) and the stabiliser Fz is 53.54 N against
  50.11 N (+6.84 %). At 6 m/s, the speed of the prototype: 77.12 N against 72.20 N (+6.81 %).
- The MiniPOC at 8 m/s and 2 deg: each elevator Fz is -18.29 N against -18.29 N; the sheet is
  -11 to +45 mm below the trailing edge of an elevator. This load is not settled (the limits
  below).
- The boat in heave: 20 mm at 2 Hz, the elevator Fz amplitude is 128.71 N against 132.31 N
  (-2.72 %, phase +0.5 deg, the same roughness); 10 mm at 6 Hz, the roughness from step to step
  is 5.53 N against 3.13 N (amplitude 122.03 N). Records, not pass values.
- The largest node speed: 0.51 m/s on the boat, 0.58 m/s on the kitefoil, 3.50 m/s on the
  MiniPOC.

The limits of the free wake:

- The load of an aft foil in the tip roll-up of a front foil is not settled. The MiniPOC
  elevators reach as far out as the tips of the front foil; their load changes with each choice
  of the design (-18.29 N with no free node and -18.29 N with the default, record item 15; in
  the prototype -18.32 N with its form of the limit and -21.80 N with no bound core at the wake
  nodes), and the corpus has no measurement of this case (design 19.31, "The
  MiniPOC"). It has no accuracy claim until our own CFD validation.
- The time scheme is of first order: at `dt = c / (4 U)` the sheet is about 5 % too low at 3
  chords.
- With the default 0 the wake of the aftmost part does not move when the trailing edge of that
  part is at one body x: rule 3 takes one x, that of the aftmost trailing edge, for the whole
  craft. On the boat each trailing-edge node of the elevator and the rudder is at x = -0.930 m,
  so their wake does not move, and the elevator Fz is 0.26 % above that with each node free
  (72.994 N against 72.808 N). This is a stated limit of the default, a record and no band.
  Test 5 compares 0.4 with `math.inf` (72.824 and 72.808 N, 0.02 %, band 0.1 %), and the
  value at 0 has a guard of 0.5 % with no source.
- With the default, the settled loads of the boat have a ripple of about 0.003 N in the speed
  (period about 0.24 m/s, dips at 6.03 and 6.27 m/s). It is a ripple of the free limit weight
  (design 19.31, amendment 2). With `free_wake_m=None` the loads are smooth to 0.0003 N. It waits
  for a decision of Denis.
- With a far end of the wake that is free (`free_wake_m=math.inf`; a `free_wake_m` length that
  reaches the end of the wake; or the default with a `wake_length_m` shorter than the distance
  to the aftmost trailing edge), a march at one constant speed is not steady at some speeds:
  the total vertical force of the boat changes by up to 0.13 N from one step to the next
  (6.03 m/s with `math.inf`; 0.089 N at 6.19 m/s; 0.0002 N at 6.06 and 6.21 m/s). The default
  with the default wake length is steady (0.0002 N). The fault is older than the exact wake cut
  (at commit 06fb60b: 0.102 N at 6.19 m/s); the cut moves it to other speeds. It waits for a
  decision of Denis (design 19.33, results; the test
  `test_the_free_far_end_is_smooth_in_the_speed` is a strict expected failure).
- A point 1e-8 m from the end of a patch edge with no core gets a very large velocity (75,520 m/s
  on the device where the reference gives 0; ruling R6). Only corners with equal bits are safe
  there; the engine copies the patch corners into row 0 of the wake bit for bit.
- With `wake_core=0` the node velocity of the MiniPOC on the device differs from the reference
  by 2.72e-5, above the kernel band of 2e-5 (the cause is not examined). The MiniPOC has a
  welded junction, so with no core it is not a supported state: the test keeps only a guard on
  the size of this difference.
- A captive case keeps a straight wake for each value of `free_wake_m`. So for a craft with an
  aft foil in the sheet of a front foil a captive result is not the steady state of a march
  (reference boat elevator Fz: -3.67 % from the march with None to that with the default,
  record item 15). A steady free wake is a later design.
- The gust does not move the wake.
- The model sheet behind the lone wing is 0.04 to 0.06 chord lower than the measured wake
  centre of NACA Report 651; the cause is known in part only.
- No forward motion (rule 9, design 19.31, amendment 1). On a step with `nu[0] <= 0` (body
  surge 0 or less) no node is free: the wake rows and the start corners after the step are
  those of the same step with `free_wake_m=None`, bit for bit, on the two engines, and the
  places that the nodes got in the steps before stay. A wake that is shed at speed keeps its
  circulation, so with no forward motion nothing carries its nodes away and they go into the
  bound lattice; the lattice has no rule for that. The switch has no source: it is a fall
  back to the wake of design 19.25 on the steps where the free wake is not usable. The
  reference boat in a stop with a heave of 0.2 m/s (the stop is steps 7 to 20, 40 steps): in
  steps 8 to 20 the front foil Fz is -13.2 to +25.2 N (it was -213.0 to +724.3 N before rule 9;
  3.6 to 24.5 N with `free_wake_m=None`). Step 7, the first step of the stop, has the transient
  of the stop: +600.0 N (+585.4 N with None). The two engines agree to 2.5e-6 (force) and
  1.2e-5 (moment), inside the run band of 1e-4. A lone wing with a straight trailing edge has
  the bits of `free_wake_m=None` on each step with `nu[0] <= 0`, in forward motion, and after a
  stop or a short reverse (3 steps at -1 m/s, 15 mm). It does not have them on the forward
  steps after a reverse that leaves wake nodes ahead of the aftmost trailing edge: the march
  moves the wake forward through the foil, and a node ahead of the aftmost trailing edge is
  free by rule 3. Measured on a lone plate, the default against None, on the two engines:
  1.611 N of 229 N after 10 steps at -1 m/s, and 87.644 N after 3 steps at -6 m/s (head, with the
  weight of amendment 2; the same values to 3 decimals on the two engines). This is a stated limit
  (ruling A2 of the plan of the amendment): reverse is not valid with either wake, and a rule here
  would have no source. It waits for Denis. The loads in a stop have no accuracy claim with either
  wake (the health line of design 19.29 comes, at the level of `hs.build`, with `None` and with the
  default: "steps 7 to 20: flow from the trailing edge of front_foil: outside the lattice model").
  Reverse is not valid with either wake: with surge -1 m/s in steps 7 to 20 the front foil Fz is
  -1365 to +2437 N with rule 9 (-1385 to +3500 N with None); the march moves the wake forward
  through the foil (the limit of design 19.25). A long time at a slow forward speed is not measured:
  with `nu[0] > 0` the nodes are free at each speed, a hold of 14 steps (70 ms) at 0.3 m/s gives a
  front foil Fz within 14.0 N of None and at 1.0 m/s within 2.7 N, and a long hold at a speed that
  is small against the induced velocity of a wake shed at a high speed has no measurement.
- A part that moves trailing edge first (more than 90 degrees from its chord, design 19.29),
  with the default free wake. Measured on the GPU engine, the reference boat at 6 m/s with the
  aft yaw joint at +0.35 rad: at 95.1 degrees at the aft parts (a leeway of 75 degrees) the
  largest part force after 20 steps is 3198.8 N, against 3203.1 N with no joint angle, so the
  loads do not grow as they do with `free_wake_m=None`; at 100.1 degrees (a leeway of 80
  degrees) the march makes 60 of 60 steps with no fault, where with None it stops on a fault.
  The cause is not examined. The health line of design 19.29 still comes, and the result past
  90 degrees is not valid with either value. This is an open item for Denis, with the open
  decision of the Warp run on the flow past 90 degrees; no rule is added.

The flow id of a solve (`hs.Solve.flow_id`) leaves out a field at its default value: the
default `free_wake_m` 0 (the free wake) is not in it, None is. The march results of the free
wake change on a craft that has a wake node ahead of its aftmost trailing-edge node (in
forward motion: a craft with two or more lifting parts at different x, or a swept trailing
edge). A solve document with no `free_wake_m` reads as the default 0. Give
`free_wake_m=None` of `hs.Solve` for the results of before. Each number of record items 1 to 14
in this README (in the sections above and below) is made with `free_wake_m=None`. These tests
also take `free_wake_m=None` (design 19.31, "Results of the run"): the stored cases of design
19.30 (`tests/solver/device/cases.py`, `runs.PROBE_RUNS`, the stored results of
`tests/sim/test_engine.py` through `_boat()`, with its tests of a march past 90 degrees and of
a march that stops on a fault), `tests/solver/test_march_junction.py::
test_prescribed_fields_list_the_patch_after_the_wake`, and the tests that read record items 1
to 14 (`tests/validation/test_engines.py`).

The junction core (design 19.17, rule C, in the narrow form of design 19.19). The lattice has the
foot of a strut and the junction line of its foil as two lines. When there is a gap between them,
the bound rings of each part induce a velocity at the load points of the other part, and the force
of each part on the other goes as 1 / gap. On the flat T of design 19.17 (sway 0.5 m/s, with no
junction core) the strut Fz was +104.43 N at a gap of 1 mm and +49.96 N at 2 mm, and the foil got
the opposite force (record item 12a before the foot snap). The foot snap (design 19.23, rule F,
below) now closes the gap of a junction end: the T with a gap has the mesh and the loads of the T
with no gap (record item 12a). The rule: at the middle (the load point) of a chordwise bound
segment, a bound segment of a ring of another lifting part has the solid-body core of the wake
core. At the load point of a leading (spanwise) segment no bound segment has a core. The radius
of a segment is `delta_v / 2` times the size of its ring across the segment (the mean length of
its two neighbour segments). A line that two rings of one part share takes the smaller value, and
the aft segment of a trailing-edge ring gets 0. The radius of a pair is the smaller of the radii of
its two segments, so the two forces of a pair get the same reduction. The junction core acts at the
load points only: the collocation points do not get it, so the circulation does not change. With a
gap of 2 mm the strut Fz was +0.290 N with the core before the foot snap, and it is -0.026 N with no
gap and now with the gap (record item 12a).
The core at the leading segments too (the rule of design 19.17) removed the thrust that the tip
vortex of a wing gives to a tip plate: on a wing between two tip plates (record item 12d) the
drag over the lift squared, against that of the wing alone, is 0.6113, 0.6148 and 0.6164 at 16 /
8, 32 / 16 and 64 / 32 strips with the core, against 0.6122 of `hoerner1965` chapter VII,
equation 18 (`k` about 1.9); the drag with and without the junction core differs by at most
0.0003 N (it was +39 % with the rule of design 19.17, design 19.19; not in the record).
`wake_core=...` of `hs.Solve` sets `delta_v` for the wake core and for the junction core; 0 gives
neither. A case of one lifting part has no pair and keeps its values bit for bit. This rule has
no source: no source in the corpus gives a rule for the force at a junction of two lattices
(design 19.17, measure 8). One text of the corpus is on the cause (the velocity at the middle of
a bound segment) and gives two remedies with a source that were not weighed against this rule
(`navalhydro1990` §4.2; design 19.18, correction 10; design 19.19 measured them). The references
are the flat T with no gap, where the foot segments are on the junction segments of the foil and
the lattice gives no velocity from one on the other, and the end-plate value of record item 12d.

The wakes at a junction (design 19.23, rules D, E and F). With a sway, a sideways distance
between the start of a trailing line at a junction and the ring edges of the other part acts as
a strong vortex, and its effect doubles when the strip width is halved (design 19.23, causes 2
and 3; `willis2006` §4.1: "one must ensure that the dipole wakes align with the body
discretization exactly. If the wake does not align with the body discretization, the edge of the
wake sheet next to the body will act as a strong vortex"). Three rules remove such distances:

- Rule D, the aft corners of the march (all parts). Each aft corner of a trailing-edge ring is
  on its own node line: the trailing-edge node plus `te_fraction` times the part of the path of
  one step along the side of the last panel (from the front corner of the ring to the node), not
  less than 0. The size is of `katz1991` §13.12 (0.2 to 0.3 of the path); the direction has no
  source.
- Rule F, the foot snap (in the mesh; see the strip layout in the Validation section). The end
  of a junction end goes onto the lattice of the other part and onto one of its node lines at a
  hard point of its strip layout. `Mesh.junctions` holds a record of each such end,
  `Mesh.snapped_ends` each end that the snap moved (with a record or with a note only); the gate
  report table lists the records and the notes.
- Rule E, one wake start at a junction (captive and march). A junction here is a record of
  `Mesh.junctions`: a junction end of part A on a node line of part B, the two parts on one frame.
  On the junction line the wakes of A and B start at one point, the aft corner (of the trailing-edge
  rings on the line) that is farthest aft. A strip of the part that ends ahead of that point, with a
  side on the line, gets its wake from the common point and a patch: wake triangles from its other
  start corner (the start corner of its other side as it is then: the aft corner, or the common
  point of a junction on that side too) to the pieces of a path, from its own aft corner along the
  ring corners of the other part to the common point, with the circulation of its trailing-edge ring
  (in the matrix, as that ring). The path counts in the net circulation of the chordwise bound
  segments of the other part that it covers (with the part of each segment that it covers), and a
  path piece has the core of a trailing segment of its strip at the points of other parts. With
  equal aft corners there is no patch and nothing changes. In the march each wake row starts at the
  common point, and the patch has the circulation of the trailing-edge ring at each step. The
  requirement is of `willis2006` §4.1; the form of the patch, of the path weights and of the path
  core is of design 19.23 and has no other source.

Record item 13 (five T shapes: equal chords, the strut trailing edge 30 mm ahead of and 30 mm
behind that of the foil, flat and NACA 4412 foils; meshes 16/8, 32/16, 64/32 x 4 and 64/32 x 8;
surge 6 m/s, heave 0.2 m/s, sway 0.5 m/s) has three hard bands of 1.5 N with no source, and each
holds: over the four meshes the captive far-field change of the total Fz with the sway moves by
0.52 to 1.16 N (the code before: 3.0 N with the strut ahead, design 19.23), the change at the
end of a march of 0.7 s is within 0.81 N of the captive change from the loads (before: up to
3.3 N with equal chords), and the march change moves by 0.18 to 0.71 N over the meshes (before:
3.0 N with equal chords). The front strut of the reference boat ends 30 mm ahead of the front
foil: at a sway of 0.5 m/s its patch is one triangle, the front foil Fz changes from -601.489 N
to -600.997 N, the strut Fy from -311.302 N to -312.086 N, and the elevator Fz from 80.336 N to
77.728 N (record item 12b; the elevator is in the wake of the junction: the start of the wake of
the strut foot moved 30.6 mm). The front struts of the MiniPOC end about 40 mm behind the front
foil, so the wake of the two foil strips at each strut now starts 40.4 mm farther aft, on the
strut foot line: with no sway the front strut Fy is 23.27 N (21.51 N before rule E; record item
6; 1.56 N of the change comes from the moved wake start, 0.20 N from the path weights, not in
the record: design 19.24). Design 19.24 gives the tables of item 13 and what the reference boat
gives with finer strips.

The force check (design 19.19, decision 2; scale: design 19.20, correction 1; rule: design 19.21)
is a diagnostic value for the record only. A captive case gets no health line from it, and no
limit goes with it: `Simulator.captive` does not compute it. The record script (item 12) calls
`force_check_differences` after the loads of a captive solve with two or more lifting parts and no
rotation rate. For each lifting part it compares the force of the part across the flow with its
free-stream force: the Kutta-Joukowski force of the free stream on the circulation of its trailing
edge (`katz1991` §3.11, Eq. 3.113, `F = rho Q_inf x Gamma` for a unit width, summed over the
strips as in §8.1.3, Eq. 8.19). The difference of a part is divided by the sum over the parts of
the sizes of their free-stream forces (this scale has no source; the size of the sum is not used,
because the forces of the parts can cancel). The record keeps the largest part difference of each
case of item 12. The value is not a load and not a test of a junction, and it does not change a
value. It is not exact for a part: the velocity that the other parts induce along the flow changes
the force of a part. This difference is a real mutual force between two parts, it goes as the
product of their circulations, and the scale goes as their sum: so the percent increases with the
load, and it also increases when the distance between two parts is smaller. At the load level of
record item 12 (heave up to 0.42 m/s, sway up to 0.5 m/s) a false force pair at a junction gives a
large value: with no junction core the reference boat with a sway of 0.5 m/s gives 1041.37 %
(front foil: the foot of the front strut, snapped onto the cambered foil, is a fraction of a
millimetre from the junction segments of the foil; before the foot snap 6.69 %, before rule E
1036.25 %), and the flat T with a gap of 2 mm gave 9.51 % (foil) before the snap and gives 0.21 %
(strut) now (the snap closes the gap); with the core they give 0.29 % (0.50 % before rule E) and
0.22 % (record items 12a and 12b). At larger loads sound cases reach 1.0 % to 1.95 %, and a false
pair can give less than these sound cases (not in the record; the probes of the final review,
`~/claude-scratch/2026-11-23/narrow-core/final-review/probe_craft.log` and `probe_check.log`): the
MiniPOC (saved solve, rule C) at an incidence of 5 and 8 degrees with a sway of 1 m/s gives 1.01 %
and 1.43 %, at 2 degrees with flaps of 0.25 rad and a sway of 1 m/s 1.49 %; the reference boat
with flaps of 0.3 rad and a sway of 1 m/s 1.12 %; two foils one chord apart with no junction,
heave 0.42 and 0.8 m/s, 1.02 % and 1.95 %. The MiniPOC with no junction core (the false pair is
there) at 5 degrees with a sway of 0.5 m/s gives 0.79 %; on the MiniPOC the values with rule C
(0.09 % to 1.49 %) and with no junction core (0.79 % to 3.94 %) overlap. So a large value at a
large incidence with a large sway is not by itself a defect. On the reference boat the value is a
clear signal for `wake_core` 0 with a snapped foot (and on the flat T it was one for `wake_core` 0
with a gap, before the foot snap). On the MiniPOC it is not: with `wake_core` 0 and a sway of 0.5
m/s it gives 1.12 % at 2 degrees and 1.01 % at 5 degrees, which is the value of a sound case at 5
degrees with a sway of 1 m/s (not in the record;
`~/claude-scratch/2026-11-23/narrow-core/final-rereview/probe_wake0.log`). It is a weak signal for
the limit of rule C on a fine mesh (see the limits). It does not see the error of chordwise nodes
that are not in line at a junction with no gap (design 19.18): the T cases of record item 12a with
no gap and no junction core give 0.20 % to 0.86 %. There is no value for one lifting part, for a
rotation rate, or when each part has a free-stream force of zero (symmetric sections at incidence
0).

```python
import hydrosandbox as hs

craft = hs.reference_boat()
flap_port = craft.thing("flap_port", hs.Flap)
front_foil = craft.part("front_foil", hs.Foil)
rake = craft.thing("rake", hs.Joint)
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 free_surface="none")  # unbounded water, as the text of stage 2a below
sim = hs.build(craft, hs.mesh(craft, solve), solve)

level = sim.captive(hs.Captive({hs.flight.surge: 6.0}, {flap_port.angle: 0.05}))
fx, _, fz = level.total_wrench_body[:3]
print(f"captive: Fx {fx:.1f} N, Fz {fz:.1f} N")  # body axes, z down: Fz < 0 is lift
print(level.loads.of(front_foil).wrench_body)  # force and moment about the body origin

case = hs.Prescribed(
    {hs.flight.surge: 6.0, hs.flight.heave: hs.Sine(0.0, 0.2, frequency_hz=5.0)},
    {rake.angle: hs.Step(0.0, 0.02, at_s=0.05)},
    duration_s=0.1,
)
run = sim.prescribed(case)  # 21 steps of 5 ms
print(len(run.total_wrench_body), run.health, run.made_by["engine"])
print(hs.health.texts(run.health_lines) == run.health)  # True: the text is made from the records
```

`level.loads.element(front_foil, "front_foil")` gives the loads of an element of a part (design
6.4): the strips of its `eta` range. The part is the part object, as for `loads.of`; the element
is a name of the shape. A typed part has one element with the name of the part, so
this is the record of `level.loads.of(front_foil)`. An element that covers a part of the span (a
shape with breaks, `shape.breaks`, as the front foil of a `.foil` file with four elements) gives
the force and the moment of its strips, and with section tables the section drag of its strips:
both engines give the moment of each strip. On a part with two elements or more an element
does not hold the junction drag of a strut end: the element loads of the part add up to the part
load less that term. The one element of a part with one element is the record of the part
(`loads.of`), so it holds the junction drag of a strut end.

The example stops at 0.1 s: the wake of the front foil reaches the elevator at 0.117 s (0.70 m at
6 m/s). In a longer run the wake passes the elevator. With the wake core, from 0.5 s no
one-step difference of the elevator load is above 2 % of its amplitude (record item 9), but the
entry of the first wake rows still gives a step (see the list below).

**The health of a result** (design 19.46, `GLOSSARY.md`, "The health of a result"). `health` is
text. It is a tuple with one line for each condition that puts the result outside the model or
outside the data (`run.health` above). `health_lines` is the data. It is a tuple of
`hs.HealthLine` records, not grouped. A record has these fields:

- `kind`: what the line says (`kind.name`, for example `"flow_from_trailing_edge"`). To find a
  condition, compare the kind, not the words.
- `subject`: the parts, the strips or the command that the line is about, as text.
- `number`: the size of the condition, or None. It is a count, or the distance past the limit.
  A larger number is worse.
- `origin`: `"build"`, `"run"` or `"step"`. A build note (`"build"`) is made when the simulator
  is built. Most build notes come with each result. Some build notes state a limit of one type
  of run, and only the results of that type get them. A run line (`"run"`) is made one time for
  a case, a march, a trim or a model. A step line (`"step"`) is made at one step.
- `step`: the step of a step line, from 0. None for the other lines.

A fault is a line whose kind has `fault` true: the step or the solve gave no valid result.

`hs.health.grouped(lines)` gives one group for each condition. A group has `first` and `last`
(the first and the last step; None with no step), `count` (the number of lines) and `line` (the
worst line: the line with the largest number, or the first line). `hs.health.texts(lines)` gives
the text of each group, the faults first. In a march, the text of a group starts with its step
words: the words that give the steps of the group, before the text `T` of its line. The forms:

- `step 12: T`: one step.
- `steps 12 to 40: T`: more steps, and each line has the same text.
- `steps 12 to 40, worst at step 31: T`: the texts differ, and `T` is the text of the worst line.
- `steps 12 to 40, values of step 12: T`: the texts differ, and no line has a number.
- `37 steps from 12 to 4000` in place of `steps 12 to 40`: the steps have gaps.

A flight step gives the lines of its own step with no step words, and `out.step` is that step
("Free flight" below). A logger that keeps the lines of many steps gives them to
`hs.health.texts` and gets the texts of a march.

What stage 2a is and is not:

- The motion of a case is the body velocities (`surge`, `sway`, `heave`) and the rates
  (`roll_rate`, `pitch_rate`, `yaw_rate`). A motion that gives `height`, `pitch`, `roll`, `down`,
  `position` or `q` is refused: the height, the pitch and the roll go in `pose=`. With
  `free_surface="none"` the water is unbounded, and a pose has no effect (a health line). With
  `"image"` or `"wave"` (the default since stage 5) a case gives the height and the attitude
  with `pose=`, and a captive case is level: its incidence is the pitch
  (`docs/write-a-craft.md`, section 7).
- With no section tables in the solve (`tables=None`, the default), no viscous effect: no
  friction drag and no stall, the drag is the induced drag only. With `hs.Solve(...,
  tables=tables)` a
  captive and a prescribed result also have the section drag of each strip, the junction drag
  and the pod drag ("Drag and thrust" below). The lift is that of the lattice in the two cases.
- `made_by["engine"]` is `"warp-fp32"` for the GPU engine and `"reference-numpy"` for the fp64
  NumPy reference: the test oracle, not a real-time engine. A flow step of the reference boat
  (160 rings) on the reference with `free_wake_m=None` takes about 0.15 s (a march of 100 steps
  with a sway of 0.5 m/s: 145.9 ms a step, the best of two runs, not in the record, the probe
  `~/claude-scratch/2026-11-23/junction-wake-sdd/task6/boat_step.py`; 141 ms in design 19.18);
  a step of the MiniPOC (216 rings) takes 158.8 ms and of the kitefoil 92.8 ms (record item 6,
  `free_wake_m=None`, one worker, load average 6.3 at the start; a step time is a state of the
  machine: design 19.20). With the default free wake a step of the reference boat takes more
  than twice as long: one measure, not in the record, a march of 120 steps with a sway of 0.5
  m/s, 380 ms a step against 163 ms with None (load average 1.0 at the start; the probe
  `~/claude-scratch/2026-11-26/free-wake-review/probe_reftime.py`).
- One flow step of the reference is one function, `step` of `hydrosandbox.solver.reference`
  (design 19.25). It takes the settings (`FlowSettings`), the state between two steps
  (`FlowState`: the wake rows, the last circulation, the stored inverse) and the inputs of the
  step. A step with a fault leaves the state as it was. The march is a loop over `step` and can
  go on from the state that it returns: a march of N steps and two marches of N1 and N - N1
  steps give the same values, bit for bit. Nothing public changes; a public state comes with
  stage 2c (design 19.25, decision 8 and "Not in this plan"; results in design 19.26).
- The wake of a march moves with the onset of the body motion. With the default free wake its
  free nodes also move with the flow (the free wake, above); with `free_wake_m=None` they do not
  (no roll-up and no sinking). Unless
  `wake_length_m=...` of `hs.Solve` sets it, its length is the distance along x from the foremost
  to the aftmost trailing edge plus 2 times the largest span of the lattice of a lifting part
  (a free tip width makes the lattice shorter than the part): each wake reaches 2 lattice spans
  behind the last surface (design 9.3; 1.94 spans of the part on the reference boat, 1.33 for a
  part of one strip with two free tips). The last live wake row is cut: the wake ends exactly at
  `wake_length_m` on its nearest line (design 19.33), so the step of the settled load at a
  change of the count of live rows is gone (with `free_wake_m=None` the loads are within
  0.0003 N of a cubic in the speed). The place of the cut inside a row, the nearest line
  and one fraction for the row have no source. On the reference boat (surge 6 m/s, heave 0.1
  m/s; default wake 2.37 m) the settled march differs from `captive` by +1.32 % on the elevator
  Fz, -3.23 % on the total pitch moment and -0.24 % on the total Fz; with a wake of 8 m by
  +0.02 %, -0.05 % and -0.01 % (record item 8, `free_wake_m=None`; with the free wake the
  elevator Fz of the march is 3.67 % lower, record item 15, and a captive case keeps a
  straight wake: see the limits of the free wake). A captive case with a rotation rate keeps a
  straight wake and says so in `health`. A gust needs a motion with no rotation.
- A part in the wake of another part. On the reference boat in heave `Sine(0.1, 0.3, 2 Hz)` at
  6 m/s, measured from 0.5 s, the elevator Fz has one-step differences up to 0.37 N on an
  amplitude of 158.8 N, at no step above 2 % of the amplitude; with `wake_core` 0, up to 57.8 N
  on 153.5 N at 12 of 201 steps; with a wake that does not reach the elevator, up to 0.27 N
  (record item 9; the 2 % is the measure of the record and has no source). When the first rows
  of the wake reach the elevator (0.10 to 0.14 s) the load has one-step differences (the
  measure of item 9) of up to 19.1 N (19.148 N at 0.120 s; 18.605 N in design 19.16, before design
  19.23), equal to 10 decimals with `wake_core` 0 (not in the record; the probe
  `~/claude-scratch/2026-11-23/junction-wake-sdd/task6/readme_numbers.py`): the core does not
  change this step. `walree1999` §5.2 finds this "discontinuity" on entry of the aft foil into
  the wake sheet. `health` does not report a spike.
- The load of a part in the wake of another part, against the strip count. The wake of the front
  foil of the reference boat lies in the plane of the elevator. Captive at 6 m/s, with 8, 12, 16,
  20, 24, 32, 48 and 64 strips on the two foils (`least_strips`), the elevator Fz is 73.24, 74.64,
  75.27, 75.59, 75.78, 76.05, 76.30 and 76.45 N and the total pitch moment +9.77 to +11.47 N m
  with the core; with `wake_core` 0 it is 103.4, 55.5, 55.9, 62.2, 68.3, 82.0, 78.3 and 76.2 N and
  -6.3 to +36.8 N m. With the elevator at 16 strips and 12, 14, 16, 18 and 20 on the front foil it
  is 74.82 to 75.49 N with the core, 55.9 to 69.3 N with `wake_core` 0 (record item 11b).
  The rule of `hs.Solve.part` gives 16 strips to each foil. The load with the core still moves by 4 %
  from 8 to 64 strips and by 1.6 % from 16 to 64, in order: the discretisation of the wake sheet
  of the front foil. `walree1999` §2.5 asks that the element widths of a forward and an aft foil
  make their trailing vortex lines coincide when they lie in the same plane; the strip layout
  does not do this (design 19.14).
- The MiniPOC elevators (span 0.27 m) see the wake of the front foil with 4 of its strips (64.9 mm).
  Their load at the saved solve is -10.95 N each (record item 6; -11.32 N before rule E of
  design 19.23), and it was -11.65, -12.32 and -12.59 N with strips 2, 4 and 8 times finer (not
  in the record, design 19.18, before the foot snap and rule E): the saved solve was 10 % below.
  This is a result of the mesh of the front foil (design 19.17, measure 6): a larger
  `least_strips` on the front foil lowers the difference. The default does not change.
- The wake of a part has no core on its own points. With strips of two widths on one part (the
  MiniPOC front foil: 6.8 mm end strips next to 64.9 mm) a collocation point of a narrow strip is
  nearer to a trailing line than the half width of the wide strip (design 19.15).
- The result depends on how a foil is cut into parts, because the core acts between two parts only.
  A rectangular foil (span 0.8 m, chord 0.12 m, 16 strips, `tip_inset` 0, with a small aft foil 0.3
  m below it; not in the record) as one part gives Fz -609.88 N. Cut at the centre into two parts of
  8 + 8 strips it gives -609.88 N with `wake_core` 0 and -610.00 N with the core; 8 + 12 strips,
  -606.70 N and -604.31 N; 8 + 16 strips, -605.00 N and -602.87 N. With `tip_inset` 0.25 the core
  changes these values by less than 0.01 N (design 19.16).
- The junction of a strut and a foil has the junction core, the foot snap and the wakes at a
  junction (above) and no other model. The limits of design 19.23:
  - All the numbers of design 19.23 and the bands of record item 13 are of one T at one state.
    The reference boat shows that the far field of a craft with a part in the wake of another
    part does not converge as the T does: captive, sway 0.5 m/s, the change of the total Fz
    with the sway is -0.95, +5.43 and +3.04 N (far field) and -2.93, +3.85 and +3.21 N (loads)
    at the default mesh and with 2 and 4 times the strips on the foils and on the struts (the
    loads at the default and the 4 times mesh are in record item 12b; the rest is not in the
    record, design 19.24). The elevator has the spread: its change is +2.46, +8.77 and +7.13 N
    (loads), 6.31 N of the 6.78 N; the front foil moves by 1.71 N, the struts by 0.14 N or less
    (not in the record, design 19.24). The cause is not measured on the boat: the finer meshes
    also make the strips of the elevator finer, and no case separates the elevator from the
    junction. A possible cause is cause 2 of design 19.23: a wake that passes near the rings of
    another part (the elevator behind the front foil) has no exact place, and the wake core is
    the only guard there. The mechanism of cause 2 is measured on the T of design 19.23, not
    derived; on the boat it is open.
  - A junction end that is farther than `JUNCTION_FRACTION` of its end chord (after the snap) from
    each node line of the other part that can take the weld (a node line at a hard point of the
    strip layout of the other part: a junction place, a flap end, a kink or an end, each fixed in
    the definition, ruling R18 of the plan; or a node line already at the foot within round-off), a
    junction end with no lattice of another part under it, and a junction of two parts on different
    frames get no record and so no rule E. The gate report table and `Mesh.junction_notes` say it.
    A junction end with a stated length (`end_gap_m`) and no lattice of another part under it is
    refused, except when another part is joined on it.
    The end of an L junction that is the weld line of the other part (the foil end under a strut on
    a cambered foil) has no record of its own; its note says that the other part is joined on this
    end, and the record of the other part gives the wake rule. A declared foot where the other
    part has no section gets its own line as its place (design 6.3), a hard point of the other part:
    a strut at y 20 mm over a foil with its sections at y -0.4, 0 and 0.4 m is welded at y 20 mm at
    16, 32, 64 and 128 foil strips, and the gates pass (before the declared junctions, the search
    of junction stations gave it no hard point: the note and the failed gate `junction_clearance`,
    ruling R15 of the plan; before R15, from 32 strips the weld moved the foot to y 24.6, 24.8 and
    18.7 mm, design 19.24). The strut on another frame is tested with a load case (the health line
    below); the other cases are not.
  - The weld of rule F leans the last segment of a strut by up to 5 % of its end chord (the
    MiniPOC front struts were 0.259 mm beside the node line of the foil). The ring node aft of
    the trailing edge of the end row is not snapped: the path of rule E starts a fraction of a
    millimetre off the other lattice, and the core of the path covers it. No gate compares the
    moved rings with the normals, which stay (a weld of 4 mm turns a ring by about 0.5 degrees
    against its normal; not in the record).
  - An L junction (the end of each part on an end line of the other) is one junction.
    `Junction`, the type of the records of `Mesh.junctions`, is not exported from `hydrosandbox`.
  - With no core at a snapped foot on a cambered foil the loads are very large and not valid
    (`wake_core` 0, or the loads at `junction_core` 0 of the record script, which has no public
    setting; record item 12b, below). A simulator with `wake_core` 0 on a mesh with a snapped
    junction end (a record or a note only) gives the health line of the wake core paragraph
    above, and computes the loads as before.
  - The free wake (design 19.31, rule 5) gives the corners of one node one displacement, and
    two wake lines that start at one point of a junction get the same velocity bit for bit, so
    the rows next to a junction keep the common line while they move (a test on each engine).

  The limits of design 19.17:
  - The junction core needs a gap that is small against the pair radius: the part of the pair
    force that stays goes as (gap / radius) squared (on the flat T before the foot snap, pair
    radius 24.24 mm: 0.00158 at 1 mm and 0.00633 at 2 mm, against 0.00170 and 0.00681). The
    foot snap (design 19.23, rule F; above) now moves the foot of a junction end onto the
    lattice of the other part, so the mesh has no gap there. The front strut of the reference
    boat is defined 1.00 mm to 4.60 mm above the middles of the foil segments on the junction
    line; its foot moves down by 4.34 mm at most. At a sway of 0.5 m/s its Fz is +0.081 N with
    the core at the default mesh and -0.054 N with 64 strips on the foils and 32 on the struts
    (before rule E +0.013 N and -0.106 N; before the snap +0.223 N and +3.796 N; record item
    12b). With no junction core the snapped foot is a fraction of a millimetre from the junction
    segments of the cambered foil: the front strut Fz is -226.753 N and the front foil Fz
    -12932.800 N at the default mesh (before rule E -224.573 N and -12844.566 N; before the snap
    +70.859 N and -679.415 N). The snap needs the core (design 19.23).
  - The sum of the strut Fz and the foil Fz. On the flat T its change with the sway differs
    between the core and no junction core by at most 0.059 N (record item 12a): there the
    chordwise nodes of the strut foot and of the foil junction line are in line. Record item 12a
    moves the strut of the flat T along x (+10 to -25 mm). With no gap, no junction core gives a
    saw tooth with the period of one ring against the place of the strut (-9.188 N to -4.377 N;
    -9.924 N to -3.657 N before design 19.23) and the core gives a smooth change (-6.690 N to
    -6.380 N; -7.214 N to -4.791 N before); the two agree within 0.091 N where the nodes are in
    line and differ by 0.347 N to 2.712 N where they are not. With no gap there
    is no force pair of the junction lines (the two lines are one line, and a load point on the
    line of a segment gets no velocity from it): the error of the code before the core comes
    from the bound segments of the other part that end on the junction line near a load point
    (design 19.18; `walree1999` §5.2 names the effect, "some waviness" of the velocity near a
    lattice, not the remedy). With a gap of 2 mm the foot snap gives the mesh of no gap, so the
    change of the sum is that of no gap at the same place (before the snap the core kept it
    within 0.283 N of that value and no junction core moved it by up to 9.464 N). On the
    reference boat the change of the sum of the front foil and front strut Fz with a sway of
    0.5 m/s is -5.226 N with the core at the default mesh and -3.653 N with 64 strips on the
    foils and 32 on the struts (record item 12b; before rule E -5.787 N and -4.045 N; before
    the snap -5.783 N and -12.309 N, and
    -12.867 N with no junction core at the default mesh). The value of the force check is a
    weak signal of this limit: with the finer strips and a sway of 0.5 m/s the largest part
    difference is 0.57 % (record item 12b; 0.80 % before rule E, 0.76 % before the snap); before the
    snap, with a sway of 1.0 m/s it was 1.60 % (front foil), and the flat T with a gap of 2 mm
    at 64 / 32 strips gave 0.97 % with a false strut Fz of +4.4 N (not in the record; the final
    review, `probe_craft.log` and `probe_fine_tee.log` in
    `~/claude-scratch/2026-11-23/narrow-core/final-review/`).
  - The rule of design 19.17 also acted on pairs that are not at the junction line when the
    rings are small (on the flat T with no gap it moved the sum by 0.63 N at 64 strips). At
    64 / 32 strips the narrow rule does not: the change of the sum with the sway is -6.755 N with
    the core and with no junction core; at 32 / 16 and 16 / 8 strips the two differ by 0.066 N and
    0.058 N (not in the record; the final review,
    `~/claude-scratch/2026-11-23/narrow-core/final-review/probe_fine_tee.log`; design 19.20).
  - The change of the lift of a T-foil with the sway is a second-order effect (-6.549 N on
    224.9 N on the flat T, record item 12a) that converges slowly in the strip count when the
    strut chord is not the foil chord (design 19.17; not in the record). No reference value is
    known. On the reference boat the front foil Fz changes by -5.308 N at the default mesh and by
    -3.599 N with the finer mesh (record item 12b; before rule E -5.800 N and -3.939 N; before
    the foot snap -6.006 N and -16.105 N).
  - The side force of a strut against its strip count (record item 12c, reference boat, sway 0.5
    m/s): the front strut Fy is -306.77, -312.09, -313.71 and -313.80 N with 4, 8, 16 and 32 strips
    on the two struts, the rudder Fy -186.60, -192.62, -191.73 and -191.97 N. At the default of 8
    strips (rule B) the front strut is -0.54 % and the rudder +0.34 % from the value at 32 strips
    (before rule E -0.53 % and -2.33 %; before the foot snap +1.32 % and -2.38 %). With 32 strips
    the side force of a strut is its value with no junction core: the side force comes from the
    leading segments, which have no junction core (design 19.20, before the foot snap). On the
    MiniPOC the rudder side force is 39.43 N (record item 6; 39.73 N before rule E) and 38.67 N
    with all strips 8 times finer (not in the record, design 19.18, before the foot snap). It was
    48.49 N in the record of design 19.16, with 3 strips on the rudder (design 19.17, measure 5).
  - The wake core acts at a junction too, in two directions: the wake line of a strut foot is in
    the core of the foil points near it, and the wake line of the foil is in the core of the
    strut points near it (design 19.16).
  - The rule of `hs.Solve.part` gives each part `tip_inset` 0.25, and the mesher puts the free tip
    width at free ends only (rule A): an end of a part that the craft declares on another lifting
    part (`ends_on`, design 6.3) is a junction end, with no free tip width and no short end rule.
    A strut gets
    `least_strips` 8 (rule B; `walree1999` §3.2 and §3.4: 8 spanwise elements with 4 chordwise
    for a rectangular, uncambered part; the struts of the MiniPOC and of the reference boat have 2
    or 3 chordwise rings (not in the record; design 19.18, correction 9), so the source does not
    cover them fully; the reading "a strut on a foil
    is one half of a foil with its image in that foil" is of design 19.17). Rules A and B and
    the narrow rule C wait for a decision of Denis on the merge (he said "yes" to build the narrow
    rule C and the force check; design 19.19 (the force check is now a diagnostic with no health
    line, design 19.21)); rule C has no source.
  - Rule A with declared junctions (design 6.3; design 19.18 for the two behaviours of the search
    before it, the probes of the final review in
    `~/claude-scratch/2026-11-23/junction-loads/final-review/`, `threshold_probe.py` and
    `ends_probe.py`). A declared end farther than 5 % of its end chord from the mean surface of
    the other part is refused, with the distance (the mesh raises `InvalidDefinition`). An end
    that is not declared is a free tip; when it is not farther than 5 % of its chord from another
    part, the mesh gives a `hs.JunctionWarning` that names the two parts. The limit stays: on the
    flat T the strut Fy with the core is -301.970 N at a gap of 2 mm, -297.128 N at 4 mm and
    -270.786 N at 5 mm (9 % for 1 mm). So a strut that ends on the skin of a thick foil (half
    thickness 8.4 mm of a root chord of 0.14 m at 12 %, against a limit of 5 mm) cannot be
    declared on it, and an end on a pod or a fuselage is a free tip: the kitefoil mast, whose foot
    is on the fuselage 44 mm above the wing (0.274 of its chord; not declared, no warning; mast Fy
    -0.2367 N before and -0.2211 N after, record item 6). Two foils in line with 3 mm between the
    trailing edge of one and the leading edge of the other have no junction end unless the craft
    declares one (each near end gives the warning; the search before gave them four junction
    ends). A cross junction (a part that goes on past another, with no end there) has no ring
    edge: make each side its own part, with its end declared on the other part.
- The flap by rotation of the normals gives too little effectiveness `d(alpha) / d(beta)`:
  -10.20 %, -5.41 %, -2.77 %, -1.40 % at 4, 8, 16 and 32 chordwise rings against
  `flap_effectiveness(0.25)` (`bisplinghoff1955` eq. 5-298; 2-D, flap of 0.25 chord, the hinge
  on a ring edge; record item 5). This is the error of the discrete vortex method at the jump of
  slope; the rule of the normals does not change it (design 19.10). The section tables of
  stage 3 (design 9.6) must carry the flap effectiveness.

## Trim and linearize

`trim` finds the steady straight flight of a craft. `linearize` gives the derivatives of its
loads at that flight. Both work on the settled march of the simulator with the free wake
(design 19.32). They run on the two engines (`"warp"`, `"reference"`). This is stage 2c, first
design. The flight of the craft from a trim is in the next section.

```python
import hydrosandbox as hs

craft = hs.reference_boat()
flap_port = craft.thing("flap_port", hs.Flap)
flap_stbd = craft.thing("flap_stbd", hs.Flap)
yaw = craft.thing("yaw", hs.Joint)
rake = craft.thing("rake", hs.Joint)
front_foil = craft.part("front_foil", hs.Foil)
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 free_surface="none")  # unbounded water, as the numbers of 19.32 below
sim = hs.build(craft, hs.mesh(craft, solve), solve)

problem = sim.trim_problem(motion=hs.STRAIGHT)  # the only way to make a TrimProblem
trim = problem.solve(
    {
        hs.flight.speed: 6.0,
        flap_port.command: 0.0,
        flap_stbd.command: 0.0,
        yaw.command: 0.0,
    }
)
print(trim)  # one line for each value and row, then the conditioning and the counts
pitch_deg = trim[hs.flight.pitch] * 57.29578
print(f"pitch {pitch_deg:.4f} deg, thrust needed {trim.thrust_needed_n:.2f} N")
print(trim.role(rake.command), trim.health)  # "solved", ()
print(trim.row_left(hs.rows.force_z), trim.tolerance_of(hs.rows.force_z))  # N, N
print(trim.buoyancy_of(front_foil))  # N

# A tie and a guess: the starboard flap takes the value of the port flap; the pitch starts at 0.02.
tied = sim.trim_problem(motion=hs.STRAIGHT, ties={flap_stbd.command: flap_port.command})
same = tied.solve(
    {hs.flight.speed: 6.0, flap_port.command: 0.0, yaw.command: 0.0},
    guess={hs.flight.pitch: 0.02},
)
print(same.role(flap_stbd.command))  # "derived"

jac = sim.linearize(trim)  # about 4500 marching steps on the reference boat
print(jac.of(hs.rows.moment_y, rake.command), jac.spread_of(hs.rows.moment_y, rake.command))
print(len(jac.health), "health lines (spread entries and engine lines)")
```

- **The problem.** `sim.trim_problem(motion=hs.STRAIGHT, ties=...)` makes the problem.
  `hs.STRAIGHT` is the one motion: level flight with roll 0, sway 0 and no turn rate. `ties`
  maps a command to another command that it must equal (for example the starboard flap to the
  port flap). `problem.solve(pins, guess=None)` solves it. A key is always a handle
  (`hs.flight.pitch`, `rake.command`), never a string. `trim.case` is the problem of the call as
  a plain record, `hs.TrimCase(pins, *, motion=hs.STRAIGHT, ties=None, guess=None)`:
  `case.document()` is JSON data with each value at full precision, and `case.label` is a short
  text for a person.
- **The kept trim** (design 6.7). A simulator built with a store (`hs.build(craft, mesh, solve,
  store=hs.Store(folder))`) keeps each trim that it makes, on disk, under a key of the ids of
  what the trim reads (`trim.made_by`: the layers shape, mechanism, mass and propulsion, the
  three ids of the solve, the engine, the platform, the code id) and of `trim.case.document()`.
  A second solve of the same case, also in another process, reads the trim and makes no step;
  the trim that it gives is a trim of this simulator, with the same bits, and in the order of
  its own call. A simulator with no store keeps nothing. `sim.state`, `sim.linearize` and
  `sim.linear_model` take a trim of another simulator with the same ids (for example another
  time constant of an actuator) and make it again on their own simulator. The rules and the
  limits are in "Kept results and the store".
- **The rows.** The six rows are the wrench of the flow, the weight and the buoyancy about the
  body origin, in body axes: `hs.rows.force_x` to `hs.rows.moment_z`. `fossen2011` gives the
  equation (Eq. 3.1 with Eq. 4.3 to 4.6 and section 2.2.1). The vertical force and the pitch
  moment are solved. The side force, the roll moment and the yaw moment are not solved: they
  are in the result. For a craft with no open-water record the force along x is not a row: it
  is the thrust needed (`trim.thrust_needed_n`, with the viscous drag in it when the solve has
  the viscous record). A craft with a propeller that has an open-water record has a third
  solved row, `hs.rows.force_x` ("Drag and thrust" below).
- **The tolerance.** A force row is within `1e-5` of the weight. A moment row is within `1e-5`
  of the weight times the largest span. The tolerance has no source (design 19.32).
- **The unknowns.** The pitch, the surge and each command of an angle (a joint or a flap) that
  is not tied, in the order of `craft.controls()`; with three rows then each command of the
  speed of a propeller with an open-water record, in the same order. So the commands of angles
  come first, also when an actuator of a speed is before them in the list of the actuators.
  The things that one actuator drives are one unknown (their one command). Pin the speed
  (`hs.flight.speed`) or the surge, not both. The count of free unknowns must be the count of
  rows that are solved (2 or 3): else `hs.IllPosedTrim` names the unknowns and the rows.
  A free surge needs a guess. A guess on a pinned handle is refused. An angle that looks like
  degrees (above 1.6 rad) is refused at once (`hs.LooksLikeDegrees`); a Newton step that makes
  one gives `hs.TrimFailed`. `hs.RankDeficient` names the unknowns that no row sees.
- **The result.** A `hs.Trim` is read by handle. `trim[handle]` is a value. `trim.row_left(row)`
  and `trim.tolerance_of(row)` take a row of `hs.rows` and give N or N m. `trim.buoyancy_of(part)`
  takes a part object of the craft (`craft.part("front_foil")`) and gives N; a part with no loft,
  a text or a part of another craft gives `hs.UnknownKeys`, as `loads.of(part)` does for a part with no
  loads. A handle that is not known gives `hs.UnknownKeys` that names it. Each array of a
  `hs.Trim` (`trim.nu`, `trim.weight_at_m`) is a read-only copy. `str(trim)` gives each value
  and row with its unit.
- **The roles.** `trim.role(handle)` is `"pinned"`, `"solved"`, `"derived"` (the surge and the
  heave when the speed is pinned, a tied command) or `"no effect"` (the command of a
  propeller with no open-water record, a pinned height with `free_surface="none"`).
- **The solve.** Stage 1 is Newton on the captive solve of the straight wake (8 tested points
  at most). Stage 2 marches from rest until the loads are settled, reads the rows and corrects
  with the Jacobian of stage 1. A march is settled when the mean of each of the six rows over the
  last 20 steps is within 0.1 of its own tolerance of the mean over the 20 steps before, and not
  before the craft has moved by its length plus the largest chord (at least 40 steps). A march
  that is not settled after 4 wake lengths fails with `hs.TrimFailed` (design 19.32 says 2; the
  build uses 4, because with 2 no march from rest can settle). At most 8 corrections. When a
  correction does not make the largest row smaller by a factor of 2, the Jacobian is made again
  by central differences on copies of the running march (`trim.fall_back`).
- **The health.** `trim.health` has one line for: a command outside the travel of its thing (it is
  not clipped); the side force, the roll moment or the yaw moment above its tolerance (the craft or
  its commands are not symmetric: this motion cannot trim it); a pinned height with
  `free_surface="none"` ("no effect in unbounded water"); each health line of the captive solve (a
  flow more than 90 degrees from a part, junction and rotation lines). With two rows there is no
  line for `force_x`. With the viscous record it also has the lines of the section tables at the
  trim point ("Drag and thrust" below). A condition that comes again in the marches of the trim
  gives one line, the worst (design 19.46, change 9), with no step words; `trim.health_lines`
  keeps that one record for each condition.
- **`linearize`.** `sim.linearize(trim)` gives a `hs.Jacobian`: the matrix of the six rows over the
  columns surge, sway, heave, roll rate, pitch rate, yaw rate, roll, pitch, each command of an
  angle, then each command of the speed of a propeller with an open-water record (the propeller
  term only; another propeller has no column). `jac.of(row, column)` reads an entry. A flow column is the central
  difference of two settled marches that go on from copies of the settled state of the trim. Each
  march is settled in each of the six rows, also a march of a column that moves no solved row (a
  sway, a roll rate, a yaw rate). The roll and pitch columns are the weight and the buoyancy in
  closed form. A command column is the flow part plus the derivative of the weight and the buoyancy
  over the command. The steps are 0.1 degree for an angle, `U tan(0.1 deg)` for a velocity and the
  same over the largest span for a rate (no source). It runs at the step `h` and at `2 h`: the
  matrix is at `h` and `jac.spread` is the difference. An entry with a spread above 0.1 % of the
  largest entry of its row is in `jac.health`, with the lines of the engine: `len(jac.health)` is
  the count of health lines (one for each condition, the worst), not only of spread entries. The
  pitch moment for each radian of pitch on the level path is `moment_y` over heave times
  `U cos(pitch)`, less `moment_y` over surge times `U sin(pitch)`, plus `moment_y` over pitch.
- **Numbers with no source.** The window of 20 steps, the factor 0.1, the tolerance of `1e-5`,
  the limit of 4 wake lengths, the 8 corrections, the factor of 2, the steps of the
  differences and the 0.1 % of the spread are ours and measured. `g` is 9.80665 m/s2. The
  names `IllPosedTrim` and `hs.rows` and the 8 tested points of stage 1 are calls of the build
  that 19.32 left open.

The limits of 19.32:

- With `free_surface="none"`: unbounded water, the height has no effect, and the trim is not
  that of the craft near the surface. The default `"wave"` (stage 5) needs the height pin
  `hs.flight.height` and has the image, the cut and the wave part.
- With no record (the default solve, a propeller with no open-water record): no viscous drag
  and no thrust; the row along x is not solved and the pitch moment of the thrust is not in the
  trim. With the records of design 19.36 the trim has them; their limits are in "Drag and
  thrust" below.
- `linearize` gives quasi-steady derivatives of a settled wake. The lag of the wake is in a
  march, not in these numbers.
- The load of an aft foil in the tip roll-up of a front foil has no accuracy claim (19.31).
- One motion only: the vertical plane. A turn, and a straight flight with roll and sway, come
  later.
- The step budget and the cost of the Python loop of a trim are recorded, not judged.
- The buoyancy wets each part that has a loft in full, also a strut that goes through the
  surface on the real craft. On the reference boat it is 17.83 N (2.6 % of the weight); it moves
  the trim by -0.09 degree in pitch (design 19.32, "Results of 19.32").

One more limit of the build:

- The rank tolerance is 1e-4, the choice of Denis (2026-11-27; no source). Measured: the ratio
  of the singular values of a sound trim is 0.045 or more (boat, MiniPOC, kitefoil); two
  unknowns that act the same (for example two flap commands with no tie) have a ratio of 1.6e-6
  or less on the fp32 engine and 2.6e-9 or less on the reference engine, and give
  `hs.RankDeficient` on the two engines. The value before was 1e-9 (pycontrol, an fp64 code):
  with it the fp32 engine gave no `hs.RankDeficient`. Not covered by the measurement: deficient
  cases that are not a mirror pair, and cases between the two groups.

## Drag and thrust

Two records of design 19.36 give the craft a real drag and a real thrust. Both are off by
default: with neither of them each result is that of stage 2, bit for bit on the reference
engine.

- **The viscous record.** `hs.Solve(..., tables=tables, transition="tripped",
  viscosity_m2s=1.189e-6)`. `tables` holds one `hs.SectionTable` for each section shape of the
  lifting parts; `hs.read_section_tables(folder)` reads the `*.npz` files of a folder. The tables
  of the two typed craft of stage 2 are in `tests/data/crafts/minipoc_typed/tables/` (4 tables,
  0.21 MB) and `tests/data/crafts/kitefoil_typed/tables/` (40 tables, 3.3 MB, made up to 10 m/s),
  frozen copies (the `project/tables/` folders of `vessels/` were deleted in stage 3). The script
  of that time made the lift, the drag and the moment with NeuralFoil; `scripts/make_tables.py`
  replaces it (below). XFOIL made the hinge value of the 18 of these tables that have a hinge
  ("The flap hinge load"). No file of `src/` or `tests/` imports NeuralFoil.
- **The kept tables** (design 6.5). `hs.Solve(..., tables="kept")`: see "The drag tables step" under
  "Craft files". The Reynolds range of a table comes from the speed range and the strip chords with
  the margins 0.8 and 1.25. A kept table is checked whole when it is read and kept: its axes,
  settings, hinge, airfoil and tool text must be those that the maker (`scripts/make_tables.py`)
  gives for its key. The built simulator holds the solve with the tables in place of `"kept"`, each
  with the name of the airfoil of the craft: its viscous id is that of the same tables given by
  hand. With the record a step, a captive result and a trim have the section drag of each strip
  (read in the table at the lift coefficient of the lattice, the Reynolds number and the flap angle
  of the strip), the drag of each junction where the end of a strut is welded on a foil or on
  another strut (`walree1999` eq. 2.114; the force goes to that strut), and the drag of each pod
  (eq. 2.116). A junction where the end of a foil is welded on a strut has no drag term (a build
  note says so). A captive and a prescribed result have no thrust, also for a craft with an
  open-water record: a captive case is a towed craft and has no propeller speed.
- **The two settings.** `"tripped"` (the default: the transition is forced at 0.05 of the
  chord on the two sides) and `"free"` (`n_crit` 9, no forced transition). No data in the corpus
  say which one is right for these craft. The two settings are a bracket: at the trim at 6 m/s
  the section drag of the tripped setting is 1.435 (MiniPOC, 69.94 N against 48.72 N) to 1.907
  (the propelled boat of the tests, 49.57 N against 26.00 N) times that of the free setting
  (measured, record item 17). A result names its setting: each captive and prescribed result,
  trim, Jacobian and step has the build line `"viscous: the tripped setting, viscosity 1.189e-06
  m2/s, 4 tables"` (the MiniPOC) in its health.
- **The open-water record.** `hs.Propeller(..., open_water=hs.OpenWater(kt, kq, j_range,
  wake_fraction=0.0))`. `kt` and `kq` are the coefficients of the cubics `K_T(J)` and `K_Q(J)`,
  from `J^0` to `J^3`. `J = U_a / (n D)`, `T = rho n^2 D^4 K_T`, `Q = rho n^2 D^5 K_Q` and
  `P = 2 pi n Q` (`walree1999` eq. 2.96 and 2.97), with `n` the propeller speed in rev/s. The
  thrust is along the axis of the propeller at the hub; its moment about the body origin is in the
  wrench. Out of `j_range` the coefficients keep their end value and the result gets a health
  line. `hs.Propeller(..., power_limit_w=5000, torque_limit_nm=11.6)` gives the largest power and the
  largest torque of the motor at the shaft: when the actuator asks for a speed that needs more, the
  propeller turns at the highest speed within the two limits, with a health line (`lewandowski2004`
  section 7.3). `torque_curve=hs.TorqueCurve.read(path, gear_ratio=2.0, efficiency=0.83)` gives the
  largest torque against the speed of the motor in place of these two numbers (the engines of the
  POC). The load gives this speed (`speed_revps`); the speed of the state stays that of the actuator. The two propellers of
  the MiniPOC have the cubics fitted to its CFD curve
  (`vessels/minipoc/assets/minipoc_propeller_cfd_curves.csv`: 13 points, `J` 0.2 to 1.6; the
  fit is within 0.19 % of the largest `K_T` and 0.93 % of the largest `K_Q`; who made the CFD is
  not stated).
- **The third row.** A craft with a propeller that has an open-water record has three solved
  rows: `force_x`, `force_z` and `moment_y` (the tolerance of `force_x` is `1e-5` of the
  weight). The command of such a propeller is a candidate unknown, after the commands of
  angles; a tie takes a command of a speed. So the MiniPOC with the speed pinned needs its two
  propellers tied (or one of them pinned). With the propellers pinned and the surge free, the trim
  finds the speed. `trim.speeds` gives the propeller speeds, `sim.thrust_of(trim)` gives no force,
  and a state starts at the propeller speeds of the trim.

A trim with three rows: the typed MiniPOC of stage 2 with its tables, at 6 m/s (the frozen copy
`tests/data/crafts/minipoc_typed`). Run this from the root of the repository:

```python
import hydrosandbox as hs

project = hs.Project.load("tests/data/crafts/minipoc_typed")
craft, solve = project.craft, project.solve
flap_stbd = craft.thing("flap_stbd", hs.Flap)
flap_port = craft.thing("flap_port", hs.Flap)
yaw_stbd = craft.thing("yaw_stbd", hs.Joint)
yaw_port = craft.thing("yaw_port", hs.Joint)
rake_stbd = craft.thing("rake_stbd", hs.Joint)
rake_port = craft.thing("rake_port", hs.Joint)
prop_stbd = craft.part("prop_stbd", hs.Propeller)
prop_port = craft.part("prop_port", hs.Propeller)
tables = hs.read_section_tables("tests/data/crafts/minipoc_typed/tables")
mesh = hs.mesh(craft, solve)
sim = hs.build(craft, mesh, solve.with_(tables=tables))  # "tripped"
problem = sim.trim_problem(
    motion=hs.STRAIGHT,
    ties={
        flap_stbd.command: flap_port.command,
        yaw_stbd.command: yaw_port.command,
        rake_stbd.command: rake_port.command,
        prop_stbd.command: prop_port.command,  # the two propellers turn at one speed
    },
)
print(problem.solved_rows)  # force_x, force_z and moment_y
trim = problem.solve({hs.flight.speed: 6.0, flap_port.command: 0.0, yaw_port.command: 0.0})
print(f"propeller {trim[prop_port.command]:.2f} rev/s")  # about 56.06
print(trim.row_left(hs.rows.force_x), trim.tolerance_of(hs.rows.force_x))  # N, N

out = sim.advance(sim.state(trim), sim.command(trim))  # one step from the trim
load = out.loads.of(prop_port)
print(f"thrust {load.thrust_n:.2f} N, J {load.advance_ratio:.3f}, power {load.power_w:.0f} W")
```

The MiniPOC at 6 m/s, the two propeller commands tied (GPU engine; `tests/sim/test_trim_force_x.py`,
`tests/sim/test_trim.py`):

| Setting | Pitch | Rake | Shaft speed | Thrust, 2 propellers | `J` | Shaft power, each |
|---|---|---|---|---|---|---|
| Tripped tables | -2.7504 deg | 1.9626 deg | 56.06 rev/s | 93.71 N | 1.069 | 421 W |
| Free tables | -2.7435 deg | 1.8998 deg | 52.50 rev/s | 70.29 N | 1.142 | 310 W |
| No viscous record | -2.7278 deg | 1.7458 deg | 40.48 rev/s | 7.81 N | 1.481 | 50 W |

The drag of the tripped trim in body axes: the lattice 39.61 N, the section drag 69.94 N, the
four junctions 5.78 N, the two pods 9.92 N, less 31.53 N of the weight and the buoyancy (at the
pitch of the trim they have a part along +x). The probe of design 19.36 (no junction term) gave
55.3 and 51.9 rev/s. With no viscous record the thrust holds the induced drag only. A release of
2 s from the tripped trim changes a body velocity by 2.1e-4 m/s at most (band 1e-3). The speed
limit of each propeller of the typed MiniPOC is 120 rev/s (the craft file takes 116.7 rev/s
since 2026-12-07).

The limits of 19.36:

- The drag is known within the two settings only. A measured thrust or shaft power of the real
  MiniPOC at a known speed would say which setting is right.
- The lift is that of the lattice. The drag is read at the lift coefficient of the lattice, which
  is too high where a flap or the camber gives the lift. No lift correction and no lift past the
  stall (a second design): the stall is a health line only.
- The jet of a propeller on the parts behind it is not modelled. The jet of each MiniPOC
  propeller meets the inner fifth of an elevator.
- The torque of a propeller is an output: it is not applied to the craft (the definition has no
  direction of rotation). The motor limits have no inertia of the shaft and no delay of a
  turbocharger. A stopped propeller gives no thrust and a line; a propeller that turns
  backward is out of the range.
- The side force of a propeller in water that comes at an angle is left out (Denis, 2026-12-30).
  It is 0.7 % of the foil loads or less on the MiniPOC, the POC and the SiFly. It needs the flow of
  the foils at the hub: with the motion of the boat only, its sign is wrong on the POC in pitch. The
  equation, the values and what a build needs are in section 9 of `docs/superpowers/specs/2026-12-30-pods-design.md`.
- A pod has its drag along the axis, the added mass and the turning moment of its shape, a viscous
  side force, and an effect on the flow at the foils and the struts (same design). The pressure of
  the foils on the pod is not in its load. The formula of the pod drag is for an axial flow; the
  junction formula is for aircraft junctions with no fairing.
- The wake fraction and the thrust deduction of the typed MiniPOC are 0 (the craft file takes a
  wake fraction of 0.09 since 2026-12-07). The struts are wet over their full span.
- The cubic of the MiniPOC propeller is within the fit band of the design (0.19 % of the largest
  `K_T`), but at single points of the file it misses by more: the thrust is 2.10 % low at `J` 1.5
  and 1.67 % low at 1.6, the torque 1.43 % high at 1.4 (measured). The trim with no viscous
  record is at `J` 1.481, next to the point at 1.5.
- A propeller with an open-water record on a frame that a joint carries (a drive pod on a rudder
  or on a rake frame): its thrust is not in the joint load (`out.joint_load_of`), and the joint
  rate is not in its advance speed. The build gives a note that names the propeller and the
  joint. No saved craft has such a propeller.
- The friction lines of a pod at a low Reynolds number. `walree1999` gives the laminar, the
  transition and the turbulent line "depending on the flow regime", with no Reynolds number for
  the change. The free setting takes the larger of the laminar line `1.327 / sqrt(Re)` and the
  transition line; they cross at `Re` 4.87e5 (1.53 m/s on a MiniPOC pod). The tripped setting
  holds the ITTC 57 line at its value at `Re` 1e4 below 1e4, a numerical floor against the
  singular point at `Re` 100 (6.3e-4 N on a MiniPOC pod at 0.0315 m/s). The two are calls of the
  plan (ruling F10), not physics of a source.
- One section shape on two foils with two hinge places is refused: the table script writes one
  table for each section. A part with no flap may have the section of a flapped foil: it reads
  the hinged table at flap angle 0 (a flap line comes when 0 is outside the flap axis of the
  table).
- NeuralFoil gives a low confidence for the 18 % sections of the MiniPOC (struts and rudders:
  0.03 free, 0.15 to 0.19 tripped) and for many sections of the kitefoil; the cause is not
  examined. A table branch with a confidence below 0.5 gives a health line at the build. The
  confidence is the number of the tool, not an error bound.

## Free flight

`sim.advance` flies the craft. The body moves under the loads of the flow, its weight, its
buoyancy and a force from outside. The flow sees that motion in the next step. The start is the
settled state of a trim. It works on the two engines (`"warp"`, `"reference"`). This is stage 2c,
second design (design 19.34).

The scheme in plain words ("scheme C" of the design). The flow solver has an inertia of its own in
one step: when the body accelerates, the flow answers with a load in the same step. The step puts
this inertia (`K`, measured with the engine itself) on the two sides of the equation of motion. The
left side is implicit and the right side uses the acceleration of the step before. The equation is
`(M + K) a = f + K a_before`, with `f` the loads of the flow step, the weight, the buoyancy and the
force from outside. There is one flow step for each step of the flight. The sources are `fossen2011`
Eq. 3.1 (the equation) and Eq. 3.44 (the mass matrix), and `akcabay2014` Eq. 18 and `knudsen2024`
section 2.3 (the two-sided form). The estimate `K` is the choice of the writer: it is measured and
it has no source. An actuator (`hs.FirstOrder`) is of the first order: the angle or the speed of
its thing goes toward the command (clipped to the limits of the actuator, else to the travel of
the thing) by the exact answer of a lag to a held command over one step. A thing with no
actuator takes the clipped command at once. A point mass on a turning joint gives a reaction to
the body, because the body and the mass are one system (`uicker2017` section 12.14); a craft that
has no point mass has no such term. You can hold some of the six body velocities (`held=`); the
force that the holder gives is in `out.held_wrench`. For a craft with no open-water record the
thrust is a stand-in: `sim.thrust_of(trim)` gives the thrust that the trim needed, along +x, with no
moment. With an open-water record the propellers give the thrust at the propeller speeds of the
step, and `sim.thrust_of(trim)` gives no force; with the viscous record of the solve each step also
has the section drag, the junction drag and the pod drag (design 19.36). A state starts at the
propeller speeds of the trim.

```python
import hydrosandbox as hs

craft = hs.reference_boat()
flap_port = craft.thing("flap_port", hs.Flap)
flap_stbd = craft.thing("flap_stbd", hs.Flap)
yaw = craft.thing("yaw", hs.Joint)
rake = craft.thing("rake", hs.Joint)
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                 free_surface="none")  # unbounded water, as the numbers of 19.34 below
sim = hs.build(craft, hs.mesh(craft, solve), solve)
trim = sim.trim_problem(motion=hs.STRAIGHT).solve(
    {
        hs.flight.speed: 6.0,
        flap_port.command: 0.0,
        flap_stbd.command: 0.0,
        yaw.command: 0.0,
    }
)

state = sim.state(trim)  # the settled flow of the trim; K and Ma are measured (24 flow steps)
command = sim.command(trim)  # a complete command: a value for each control, as at the trim
push = sim.thrust_of(trim)  # the stand-in for the thrust: {hs.rows.force_x: thrust needed}
print(state.step_inertia.of(hs.rows.force_z, hs.flight.heave))  # K, heave: about 16.2 kg

for _ in range(50):  # a release: the commands are held and the craft stays at the trim
    out = sim.advance(state, command, outside=push)
print(f"{state.steps} steps, {out.time_s:.3f} s, stepped {out.stepped}, health {out.health}")
assert abs(out[hs.flight.heave] - trim.nu[2]) < 1e-5  # m/s from the trim

stopped = sim.advance(state, command.with_(rake.command, float("nan")), outside=push)
print(stopped.stepped, stopped.health)  # False, one line: no step, the state does not change
(line,) = stopped.health_lines  # the record of that line ("The health of a result" above)
print(line.kind.name, line.kind.fault, line.subject, stopped.step)
# command_not_finite True ('rake_cmd',) 50: a fault kind, at the step that was not made
again = sim.advance(state, command.with_(rake.command, float("nan")), outside=push)  # no step
print(hs.health.texts([*stopped.health_lines, *again.health_lines]))  # the lines of two calls
# ('step 50: the command value rake_cmd = nan is not finite; no step is made and the state does
# not change',): one group (step 50, count 2)

lower = command.with_(rake.command, command[rake.command] - 0.02)  # a changed command, rad
out = sim.advance(state, lower, outside=push)  # one step
print(out[rake.angle], out[hs.flight.pitch_rate], out.acceleration_of(hs.flight.pitch_rate))
print(out.joint_load_of(rake).total_nm)  # N m about the rake axis
```

- **The state.** `sim.state(trim, held=())` makes a `hs.State` from a trim of its own simulator.
  `state[handle]` reads a body velocity, the roll, the pitch, the speed, the angle or the rate of
  a joint or a flap, or the speed of a propeller. `state[hs.flight.heave] = v` is a kick (the stored momentum follows it).
  `state.position_m` and `state.attitude` (a unit quaternion, scalar first, body to NED) are
  read-only copies. `state.copy()` gives a state that flies alone. `state.step_inertia` is `K`
  and `state.mass_added` is `Ma` (the part of `K` that needs an acceleration): each is a
  `hs.WrenchMatrix` with `rows`, `columns` and `of(row, column)`. `sim.measure_inertia(state)`
  measures them again from the present state.
- **The command.** `sim.command(trim)` gives a `hs.Command`: a value for each control (an angle
  in rad, a propeller speed in rev/s). `command.with_(control, value)` gives a new command. It
  raises only for a handle that is not a control (`hs.UnknownKeys`) and for a value that is not
  a real number, such as a text, a bool or None (`hs.InvalidDefinition`). `advance` refuses a
  command that is not complete (`hs.MissingKeys`) or that another simulator made
  (`hs.InvalidDefinition`). A command value is never refused for its size: a value outside the
  limits of its actuator or the travel of its thing (5 rad, 100 rad, a value in degrees) is
  limited, and the step
  gives a health line with the handle, the value and the limits. A value that is not finite
  (nan, inf) gives a health line and no step (see "A fault").
- **The step.** `sim.advance(state, command, outside=None, sea=None)` makes one flow step and one
  body update and writes `state`; with `sea=` an `hs.Sea` it is a step of a free flight in that
  sea (`out.sea` is the record of the sea step; see
  [`docs/make-a-sea.md`](docs/make-a-sea.md), "A flight in a sea"). `outside` is a mapping by
  `hs.rows` (N and N m, body axes, about the body
  origin). It gives `hs.Outputs`: `out[handle]`, `out.time_s`, `out.acceleration_of(velocity)`,
  `out.hulls` (the contact of each hull with the water),
  `out.loads.of(part)` (a lifting part, a pod, or a propeller with an open-water record: its thrust,
  torque, power and advance ratio), `out.joint_load_of(joint)` (a `hs.JointLoad` with `flow_nm`,
  `buoyancy_nm`, `weight_nm`, `inertia_nm` and `total_nm`), `out.flap_load_of(flap)` (a
  `hs.FlapLoad`), `out.held_wrench`, `out.mass_rigid`,
  `out.mass_added`, `out.health` (the text of the lines of the step, with no step words),
  `out.health_lines` (the records: "The health of a result" above), `out.step` (the number of the
  step, from 0: the count of steps that the state made before it; a call that makes no step gives
  the number of the step that it did not make), `out.flow_step_s`, `out.stepped` (True when the
  call made a step) and `out.made_by` (the identities of the simulator). `total_nm` is the
  moment of the loads about the axis of the joint, about its pivot (`joint.at_m`); the actuator
  applies minus that moment.
  A flap has no joint load. Its load is `out.flap_load_of(flap)`, a `hs.FlapLoad` with
  `section_nm` and `lattice_nm` ("The flap hinge load" below).
- **A speed outside the solve.** When the speed of a step (`hs.flight.speed` before the step) is
  below or above `Solve.speed_range_ms`, `out.health` gets one line with the speed and the range,
  at each such step. The ends of the range give no line. The mesh gates checked the step ratio of
  the lattice (U dt / trailing ring chord) for this range only. The low end of the range also gives
  the size of the wake buffer of the GPU engine: below it the buffer can fill, and the engine gives
  its own line. The step is made as at any other speed. Only `advance` gives this line: in
  `captive`, `prescribed` and the trim the user sets the speed.
- **A fault.** A value of the command or of `outside` that is not finite gives one health line
  that names it. No step is made, nothing is written and the state is not faulted: the next
  `advance` with finite values makes a step. A fault of the flow step, or a body update that is
  not finite (a matrix `M + K` that cannot be solved), marks the state as faulted for good. The
  state keeps its last valid values (after a fault of the body update the flow is one step
  ahead of the body). A fault of the flow step gives the line `the flow step has a fault; the
  state keeps the values that it had before the step; make a new state`, and the lines of the
  engine for that step as lines of their own. Each later `advance` gives the same fault line
  again, with the `out.step` of the fault, and makes no step, and a copy of the state is faulted
  too: make a new state. When no step is made, `out.stepped` is False;
  `out[handle]` and `out.time_s` give the state as it is, `out.held_wrench` is zero, and
  `out.loads`, `out.joint_load_of` and `out.flap_load_of` raise `hs.UnknownKeys` (no loads
  exist). A loop that reads
  the loads at each step reads `out.stepped` first.
- **The linear model.** `sim.linear_model(trim)` gives a `hs.LinearModel`: the matrices `a`
  (8 by 8) and `b` (8 by the inputs), read with `a_of(state_row, state_column)` and
  `b_of(state_row, input_column)`, its `eigenvalues` and its `health` (the health lines of the
  Jacobian that it was made from). The states are the six body velocities, the roll and the
  pitch. The inputs are the angles of the commands of angles, then the speed of each propeller
  with an open-water record (a command of several things gives the tuple of their signals). It
  uses `M + Ma` and the Jacobian of `linearize`. It has no memory of the wake and no actuator
  lag. The
  linearization is the algebra of the writer (no source). The trim must be straight (roll and
  rates 0).

The proofs (measured on the GPU engine, 5 ms step; the reference boat with the stand-in thrust
and the MiniPOC with its open-water record and no viscous record):

- **A release.** 2 s (400 steps) from the trim with the commands held: the largest change of a
  body velocity is 4.6e-6 m/s on the boat and 2.46e-4 m/s (surge) on the MiniPOC (band
  1e-3). The pitch changes by 0.000026 deg and 0.0023 deg (band 0.01). The roll changes by
  0.00011 deg and 0.00009 deg (band 0.01). After 2 s the position of the boat is 3.4e-6 m from
  the line of the trim (1e-4 m: a number of the fix wave, not a band of the design); the MiniPOC
  is 2.0e-4 m from it, because its surge and pitch change a little (inside the bands above).
  With the stand-in thrust the MiniPOC values were 3.05e-4 m/s, 0.0020 deg and 2.1e-4 m.
- **Scheme C against an iterated scheme.** The iterated scheme ("scheme D" of the design) makes the
  same step again until the acceleration does not change: it is the check. A kick of 0.05 m/s in
  heave, 1 s: the heave velocity differs by 0.0019 m/s (boat) and 0.0023 m/s (MiniPOC); the pitch
  rate by 0.0011 and 0.0018 rad/s (bands 0.005 and 0.004). With a record the iterated scheme takes
  the terms of design 19.36 at its guess of the end velocity. A boat with its mass divided by 10
  differs by 0.011 m/s after 200 steps (band 0.03); an explicit loop with no `K` is above 1e3 after
  10 steps on it.
- **The kick against the linear model.** The same kick, from 0.5 to 2 s: the heave velocity
  differs by 0.00029 m/s, the pitch rate by 0.00075 rad/s and the pitch by 0.0002 rad on the
  boat (bands 0.001, 0.002, 0.0006); the values are 0.00023, 0.00004 and 0.00011 on the
  MiniPOC (0.00024, 0.00007 and 0.00004 with the stand-in thrust). Before 0.5 s the flight and
  the model differ more: the pitch rate by 0.0059 rad/s at 0.125 s (boat) and 0.0101 rad/s at
  0.035 s (MiniPOC). The writer reads this as the memory
  of the wake; that reading is not checked. From 0.5 to 2 s this test does not see the added
  mass of the model (without `Ma` the boat values are 0.00027, 0.00073 and 0.00022); a table of
  eigenvalues does.
- **The roll growth.** With no controller and a kick of 0.0001 rad/s in roll rate, the roll of
  the boat grows with 1.408 1/s (a fit) against the eigenvalue 1.460 1/s of the linear model
  (band 10 %).
- **A flight of 10 s with a controller.** The boat, all six degrees free, a pitch loop on the
  rake and a roll loop on the two flaps (a helper of the tests). A step of +0.5 deg of the pitch
  reference at 0.5 s and a kick of 0.02 rad/s in roll rate at the start. 2,000 steps, no fault,
  no health line. The roll is at most 0.084 deg (band 0.3) and 0.0000066 deg after 4 s (band
  0.001). The pitch rate is 0.000021 rad/s after 8 s (band 0.001). The pitch is 1.2302 deg at
  10 s for a reference of 1.576 deg: the loop has no integral term. The surge falls from 6.00
  to 5.886 m/s, because the thrust is held. The largest rake is 0.79 deg and the largest flap
  0.16 deg.
- **A lost flight.** The same flight with the sign of the roll loop reversed, 600 steps. In
  this item a step number counts the calls of `advance` from 1, so `out.step` of step 145 is
  144. The first health line (a command outside its limits) comes at step 145, with a roll of 8.97
  deg. The roll is 57.06 deg at step 223 and 171.65 deg at step 600 (largest 179.79 deg); the
  controller asks the flaps for up to 4.710 rad. The run goes on: each step gives its
  `Outputs` and its health lines, and no numerical fault comes in the 600 steps. From step 455
  the speed is above the range of the solve (largest 13.5 m/s against 10 m/s), and each
  such step has the line of the speed.
- **The two engines.** Each engine makes its own trim and its own state. After the heave kick,
  100 steps: the six body velocities of the reference engine differ from those of the GPU
  engine by at most 2.7e-7 (band 6e-4), measured. The test of this flight was deleted on
  2026-12-04 (the owner's decision, the test diet). The two engines still fly the propelled
  viscous boat within 1e-5 m/s in `tests/sim/test_advance_force_balance.py` (the reference
  tier).

Step time (recorded, not judged): the p50 of 300 steps on an RTX 5060 Ti, a whole `advance` in
a release at the trim, three values in one quiet session (machine load 1.5 to 2.1). Measured
before design 19.36, with the stand-in thrust and no record:

| Craft, speed | Whole `advance` | Flow step | Host part |
|---|---|---|---|
| Boat, 6 m/s | 2.09 to 2.18 ms | 1.73 to 1.78 ms | 0.35 to 0.41 ms |
| MiniPOC, 6 m/s (its trim speed) | 4.16 to 4.26 ms | 3.77 to 3.86 ms | 0.39 to 0.41 ms |
| MiniPOC, 8 m/s (its own trim at 8 m/s) | 3.81 to 3.84 ms | 3.42 to 3.44 ms | 0.39 to 0.40 ms |

A step of 250 Hz has 4 ms. Between two quiet sessions the same case moved by about 0.06 ms; a
session on a loaded machine was up to 0.27 ms higher.
The design gives the sources and more values in "Results of 19.34".

Measured with the terms of design 19.36 (record item 19; the same method, one quiet session on
2026-11-28 after the fix wave of the final review, machine load 0.41 to 0.78 with the run in it,
each craft at 6 m/s from its settled trim state, the free wake on, the craft of
`tests/trim_craft.py`; three p50 values):

| Craft, 6 m/s | Whole `advance` | Flow step | Host part |
|---|---|---|---|
| Boat, stand-in thrust (stage 2) | 2.070 to 2.080 ms | 1.724 to 1.729 ms | 0.346 to 0.351 ms |
| Propelled boat, no viscous record | 2.109 to 2.111 ms | 1.718 to 1.720 ms | 0.391 to 0.391 ms |
| Propelled boat, tripped tables | 2.249 to 2.257 ms | 1.737 to 1.742 ms | 0.511 to 0.515 ms |
| MiniPOC, stage 2 (no record) | 4.095 to 4.102 ms | 3.717 to 3.720 ms | 0.378 to 0.382 ms |
| MiniPOC, open water, no tables | 4.195 to 4.200 ms | 3.727 to 3.731 ms | 0.467 to 0.469 ms |
| MiniPOC, open water, tripped | 4.483 to 4.489 ms | 3.753 to 3.757 ms | 0.730 to 0.732 ms |

In this session the terms of 19.36 add 0.39 ms to the step of the MiniPOC (0.35 ms of it in the
host part) and 0.18 ms to the step of the boat (0.17 ms in the host part). Before the fix wave
(the same method, load 0.65 to 0.85) they added 0.51 ms (0.48 ms host) and 0.26 ms (0.24 ms
host): the MiniPOC with all terms was 4.610 to 4.615 ms. The fix wave makes the host work of
the terms once at build where it can, with the same results bit for bit (design 19.36, "Results
of 19.36", ruling F14).

Note (2026-12-08, design 2026-12-07-step-time, merged 2026-12-08): the values above are from
before that design. With the wake sum by segment, the live rows, the active free nodes, the
pinned buffers, the host work during the graph and cheaper host arithmetic, the median of a whole
`advance` of the MiniPOC craft file at 6 m/s (body velocities held, kept tables) is 2.534 to
2.541 ms in three runs (4.529 ms before); the boat 1.296 to 1.298 ms (1.997); the kitefoil 1.286
to 1.287 ms (1.955). The model did not change; the numerical result of a settle rule moves (the
record says by how much). `out.flow_step_s` is now the time
of the start plus the time of the end of the flow step: the host work that `advance` does while
the GPU runs is not in it. The record: `docs/validation/step_time.md`.

The limits of 19.34:

- With `free_surface="none"` (unbounded water) a free craft is not stable in roll (1.46 1/s on
  the boat; 0.67 1/s on the MiniPOC): a flight needs a roll loop or held lateral velocities, and
  the height has no effect. The free surface of stage 5 changes the roll pole: record B1 of
  `docs/validation/free_surface.md`.
- With no record, the thrust is a stand-in with no moment, and there is no viscous drag. The
  records of design 19.36 add them ("Drag and thrust" above). The MiniPOC has its open-water
  record: its thrust falls with the speed and acts 0.425 m below the body origin, so its linear
  model has no slow oscillating pair any more (-0.030 +- 0.543i with the stand-in thrust) but
  two real poles, -0.743 and +0.303 1/s, beside the roll pole 0.67 1/s.
- The matrices `K` and `Ma` are those of the start state. A large change of the speed, a foil
  that leaves the water or a change of depth make them old; measure them again with
  `sim.measure_inertia`.
- The scheme is of the first order. On a craft much lighter than `K` (the boat with a tenth of
  its mass) the largest difference from the iterated scheme after the kick is 22 % of the
  kick.
- A joint is driven by its actuator. A point mass has no inertia about its own centre: a leg needs
  two or three point masses. No craft gives the mass of its moving parts: the rule is tested on
  a craft made for the test. A joint that moves under its loads comes later.
- A flap has no joint load. It has the hinge load of `out.flap_load_of` ("The flap hinge load").
- The held velocities are set when the state is made (`held=`): a held velocity cannot be
  released, and a free one cannot be held later.
- The kitefoil trim is straight, but it leaves small lateral loads (Fy -0.22 N, Mx -0.104 N m,
  Mz -0.010 N m). A release with only the surge held turns at once: the yaw rate is -0.015
  rad/s after 10 steps and the roll is -0.066 deg at 2 s (probe 1 of the final review: the
  review of the whole branch; its probes are in the design, "Results of 19.34").
- The step budget: the body update is host work. A whole `advance` of the MiniPOC at 6 m/s is
  0.16 to 0.26 ms above 4 ms with the stand-in thrust, and 0.49 ms above it with the terms of
  design 19.36 (4.49 ms, record item 19, after the fix wave; 4.61 ms before it). Now it is
  under 4 ms (2.53 ms, see the note of 2026-12-08 above).

What the run found:

- `advance` does not make the check of the trailing edge of 19.29 (the health line "flow from
  the trailing edge"). A part that turns more than 90 degrees to the flow gives wrong loads and
  no line. The question is open from stage 2b. Two measured facts: (1) the boat with no
  controller, 30 s, turns to a roll of 180 deg and a pitch from -74 to +58 deg, its surge goes
  up to 27.7 m/s and it goes 39 m down, with no fault. When it was measured, `out.health` was
  empty in each of the 6,000 steps. Now a speed outside the range of the solve (4 to 10 m/s
  for the boat) gives a line ("A speed outside the solve"). The attitude and the incidence
  still give no line: the stall line waits for the section tables of stage 3. (2) the check of
  19.29 would give a line in none of these steps, and in none of the 222 steps of the lost
  flight that the final review flew (the old code stopped it at step 223, a count from 1 as in
  the item "A lost flight"). As built, the check
  costs 437 to 445 us for each step on the boat.
- A `Step` law of a joint angle is a joint rate of 10 rad/s for one step (0.05 rad in 5 ms).
  The wake start now answers it. Two stored runs changed: "boat free turn" by 18.7 N in a part
  force and "boat sway heave flap" by 1.2 N. In a flight the actuator makes the rate finite.
- A matrix `M + K` that is nearly singular is expected to give finite values, not a fault (not
  tested). The reading of the final review: `M` is positive definite and the measured `K` is
  positive, so the sum does not come near a singular matrix in use.

## The flap hinge load

`out.flap_load_of(flap)` gives the moment of the water on a flap about its hinge axis, in N m, for
one step. It is a `hs.FlapLoad` with two values. `flap` is a flap of the craft
(`craft.thing("flap_port", hs.Flap)`) or a moving panel of the craft. A joint, a propeller or a
flap of another craft raises `hs.UnknownKeys`. For a moving panel the axis is its pivot line,
`section_nm` is None (a panel has no hinge table), and `lattice_nm` is the moment of all the
rings of the panel about its pivot line: a potential value only, with no viscosity.

- **`section_nm`**: the value from the section tables. XFOIL made the hinge value with the
  tripped setting only (the transition is forced at `trip_x_over_c`). Each strip of the flap reads
  it with the lift coefficient of the lattice, the Reynolds number and the flap angle, as the
  section drag reads its table. It is None when the solve has no section tables. A solve with
  `transition="free"` reads the same value, and the build says so in `out.health`. The two
  settings differ much: on the four NACA 0009 flaps of the check against Toll (`grumman1965`),
  free XFOIL gave -0.10 to 0.61 of Toll's slope with the incidence, and tripped XFOIL 1.06 to
  1.16.
- **`lattice_nm`**: the moment of the lattice ring forces behind the hinge. It has no viscosity,
  and it depends on the number of rings along the chord (at the ring counts of a flight a flap is
  one or two rows of rings). The engine gives it at each step, with or without tables.

The sign: a value is positive in the direction of a positive flap angle (the trailing edge toward
the lower side). It is the moment of the water on the flap. In normal flight it is negative: the
water pushes the trailing edge up. XFOIL prints the opposite sign, and the tool changes it.

Which value to use: `section_nm`, for a section near the checked cases below; `lattice_nm` is a
check value. The record `docs/validation/flap_hinge.md` holds each case. The trailing-edge
angle has two measures, and the README gives both where a record has them: the angle at the
edge, and the mean angle over the last 20 % of the chord.

- On the tails of NACA Report 688 (a wind tunnel, Reynolds 2.6e5 to 4.5e5), the slope of the
  section value with the elevator angle, against the measured slope (points with no health
  flag):
  - two tails with one section of 8.08 % (10.2 degrees over the last 20 %, 11.3 at the edge):
    1.10 to 1.20;
  - the Goettingen 409 tail (17.1 degrees over the last 20 %, 18.5 at the edge): 0.35 to 0.45,
    and the wrong sign of the change with the incidence.
- Against Toll's slopes (`grumman1965`): four NACA 0009 flaps (11.9 degrees at the edge) 1.06
  to 1.16 on the slope with the incidence and 1.08 to 1.12 on the slope with the flap; the NACA
  0015 (19.8 degrees at the edge) 2.11 and 1.33; the NACA 23012 (cambered; its angle is not in a
  record) 1.06 and 1.30. The mean over the last 20 % of these sections is not in a record.
- So the error goes both ways: too high on the NACA 0015, too low on the Goettingen 409 tail.
- No measurement covers a section whose two angles differ much, as the old POC front foil
  (section B, the craft `tests/data/crafts/poc_front_b/`; 10.5 degrees at the edge, 17.9 over
  the last 20 %), or the MiniPOC front foil. The 2-D RANS record
  `docs/validation/rans_section.md` (section 3) runs these two sections on the exact table
  geometry. Its slopes are 7 to 15 % lower than those of the table, and its value at incidence 0
  and flap 0 is 6 to 9 % lower (Reynolds 6e5 to 3e6). RANS is not a measurement: on the four
  NACA 0009 flaps its flap slope is within 7.3 % of Toll's slope. For these two sections use
  `section_nm` (the XFOIL table) and take 15 % as the uncertainty of the hinge value (decision of
  2026-12-07). The value at incidence 0 and flap 0 (from the camber) has no measurement in the
  corpus (`grumman1965` 3.3.4.1).
- A sharp nose (tail 4 of the report: 3.01 % thick at 5 % of the chord): XFOIL fails at most
  points. The table then has many empty cells (17 of 33) and short branches, the build gives a
  note for the empty cells, and `section_nm` comes from borrowed cells and the end values of
  short branches, with a health line at each step. Do not use it.
- `lattice_nm`: on the tails 11, 13 and 14 of the report, its slope with the elevator angle was
  0.98 to 1.26 times the measured slope, with 16 rings along the chord. With 4 rings, as in a
  flight mesh, it is about 15 % higher (the section value moves by less than 2 %). On tail 4 (an
  elliptic plan form, which the rectangle of the check does not describe) it was 1.86 and 2.04
  times.

```python
import hydrosandbox as hs

hinge_craft = hs.reference_boat()
hinge_port = hinge_craft.thing("flap_port", hs.Flap)
hinge_tables = hs.read_section_tables("tests/data/tables/boat")  # XFOIL, tripped; from the root
hinge_solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0),
                       tables=hinge_tables, transition="tripped",
                       free_surface="none")  # unbounded water, as the hinge record
hinge_sim = hs.build(hinge_craft, hs.mesh(hinge_craft, hinge_solve), hinge_solve)
hinge_trim = hinge_sim.trim_problem(motion=hs.STRAIGHT).solve(
    {
        hs.flight.speed: 6.0,
        hinge_port.command: 0.0,
        hinge_craft.thing("flap_stbd", hs.Flap).command: 0.0,
        hinge_craft.thing("yaw", hs.Joint).command: 0.0,
    }
)
hinge_state = hinge_sim.state(hinge_trim)
hinge_command = hinge_sim.command(hinge_trim)
for _ in range(20):  # a release: the commands are held
    hinge_out = hinge_sim.advance(hinge_state, hinge_command,
                                  outside=hinge_sim.thrust_of(hinge_trim))
load = hinge_out.flap_load_of(hinge_port)
print(f"section {load.section_nm:.4f} N m, lattice {load.lattice_nm:.4f} N m")
```

The output of one run on the machine of the build (the GPU engine, flap at 0 rad, 6 m/s; the test
of this README runs the block but does not check the printed values):

```text
section -0.3062 N m, lattice -0.6469 N m
```

Both values are negative, as in normal flight. They differ by a factor of 2.1. No measurement of
this flap exists, so the run does not say which one is nearer. With `tables=None` (the default)
`section_nm` is None and `lattice_nm` is the only value.

To make a table with a hinge value, give the same command as for any kept table (see "The drag
tables step"):

```bash
pixi run -e tables make-tables <jobs file>
```

For a section with a flap, the script needs two programs of the system: `xfoil` (on Ubuntu: `apt
install xfoil`, the package `xfoil`, version 6.99) and a C compiler (`cc`). pixi does not lock
them. The hinge values depend on the XFOIL of the machine. XFOIL runs with no screen: no window
opens, and the script needs no display. Measured on a machine with 12 cores, with 12 workers: the
20 test tables with a hinge value took 137 s in all, and a table of the kitefoil took 3.2 to
9.7 s. A table that
the script made has `ch`, `ch_cl`, `hinge_tool`, `ch_filled`, `ch_empty` and `ch_cl_gap`
(`hs.SectionTable`).

The 20 test tables with a hinge value are in `tests/data/tables/boat`, `tests/data/tables/user`,
`tests/data/crafts/minipoc_typed/tables` and `tests/data/crafts/kitefoil_typed/tables`. Their file
names are the job keys of an earlier form of the key, so `hs.tables_needed` does not give them.
To make them again: for each file with a hinge, make the job `hs.TableJob(airfoil, hinge,
(flap_rad[0], flap_rad[-1]), (re[0], re[-1]), n_crit=n_crit, trip_x_over_c=trip_x_over_c)` from
the arrays of the file and the airfoil of its craft; write the jobs with
`hydrosandbox.solver.table_jobs.write_jobs`; run `pixi run -e tables make-tables <jobs file>`;
then write each made table over its file, with the tool text of the file. The lift, the drag and
the moment then stay bit for bit, and `tests/solver/test_test_tables.py` checks them. The script
that did this last is outside the repository (`~/claude-scratch/2026-12-06/task2/jobs.py` and
`finish.py`).

The limits:

- The value is quasi-steady. It has no lag and no added inertia of the water, so a fast motion of
  the flap needs more than this value.
- The error of XFOIL grows with the trailing-edge angle of the section, and it goes both ways
  (the cases are under "Which value to use"). From a probe of 2026-12-06, the front foil of the
  MiniPOC has 6.4 degrees at the edge (over the last 5 % of the chord) and 10.6 degrees as the
  mean over the last 20 % (not run again): below the two 8.08 % tails at the edge (6.4 against
  11.3) and 0.4 degrees above them over the last 20 % (10.6 against 10.2). The old front foil
  of the POC (section B, `poc_front_b`) has 10.5 degrees at the edge and 17.9 degrees over the
  last 20 % of the chord; no check covers it.
- The part from the camber (incidence 0, flap 0) has no measurement behind it. On section B of
  the POC it is larger than the flap term at 5 degrees (-0.19 against -0.06, tripped, by
  `1/2 rho V^2 c^2`; computed by XFOIL in a probe of 2026-12-06, not measured). The corpus has no source for
  it.
- The tables have holes where XFOIL did not converge (it prints `VISCAL: Convergence failed`).
  A reading outside a table cell takes the end value and gives a health line that names the
  cause (the lift coefficient, a borrowed cell, the flap axis or the Reynolds axis). An empty
  cell uses the nearest flap angle and gives a health line, and the build gives a note for a
  table with empty cells. The build gives a note for a table whose lift coefficient from XFOIL differs from that
  of the tripped table by more than 0.10 at the flap angle nearest 0: the hinge value of that
  table is not reliable.
- A flap with a gap, and a flap with separated flow, are outside the tool. A flap with an
  aerodynamic balance is not described by the craft.
- The lattice has no flap factor, so its lift coefficient at a flap angle is a little high, and
  the table is read at that lift. Estimate for one case of the spike: below 2 % of the hinge
  moment at 10 degrees. It is not measured in the tool.
- XFOIL prints 6 decimals: a step of 1e-6 of `1/2 rho V^2 c^2`.
- The output is on the outputs of a step only. No command and no view of the studio shows it.

### The CFD check points of the hinge moment (`hydrosandbox-cfd`)

The package `hydrosandbox-cfd` (folder `cfd/`, import name `hydrosandbox_cfd`) runs 2-D
OpenFOAM RANS cases of a flapped section on the exact geometry of the XFOIL table
(design `docs/superpowers/specs/2026-12-06-section-cfd-check-points-design.md`). It gives check
points of `ch`, not a new table: the simulator still reads the XFOIL table. It needs the
environment `cfd` (OpenFOAM v2412, foamlib, PyVista) and a systemd user session (each OpenFOAM
process runs in a scope with a memory cap). No file of `src/` or `tests/` imports it.

The 5 check points of a part (incidence -2, 0, +2 deg at flap 0; flap -2, +2 deg at incidence
0) for each Reynolds number, and the slopes of `ch_f = ch / (1 - hinge)^2` per degree:

```
pixi run -e cfd cfd-hinge tests/data/crafts/poc_front_b/poc_front_b.py front_foil --re 1e6 --work ~/cfd-work
```

The case folders go in `--work` (about 20 MB a case; never in the repository). A run that stops
starts again from the same folder and skips the finished cases. One core runs one case; up to 12
cases run at the same time. A case that does not converge goes on with URANS (measured: the
coarse NACA 0009 case, steady and URANS, took 12 min on one core).

**On a rented machine.** Only the resource changes (design
`docs/superpowers/specs/2026-12-27-cfd-cloud-design.md`):

```
import hydrosandbox_cfd as cfd

task = cfd.submit(cases, on=cfd.Local(cores=12), work=folder)
task = cfd.submit(cases, on=cfd.Cloud(max_cost=5.0), work=folder)   # US dollars, no default
task.wait(); task.results()
```

The task takes a spot machine of Google Compute Engine (`spot=False`: the full price, and the
supplier does not take it back), copies each finished case back (result, views, logs) and deletes
the machine at the end, after an error and on Ctrl-C. `max_cost` is the limit for the task: the machine gets a maximum run
time from it, and Google then deletes it also when this computer is off. A later `attach(folder)`
and `wait()` goes on with the same machine, or with a new one for the cases that have no result.
`cfd-hinge` has the option `--max-cost 5`.

A task has one machine. For two machines at the same time, start two tasks with two folders (two
programs): the second one takes a machine inside the quota that is left. Each has its own
`max_cost`.

One time, in the Google Cloud console: make a project and switch on the APIs "Compute Engine" and
"Cloud Billing" (the second one gives the price list). Then:

```
pixi run -e cfd cloud-project <project>
pixi run -e cfd cloud-login
pixi run -e cfd python -m hydrosandbox_cfd cloud offers   # prices inside your quota; rents nothing
pixi run -e cfd python -m hydrosandbox_cfd cloud list     # our machines and disks that exist
pixi run -e cfd python -m hydrosandbox_cfd cloud delete <name>
```

The validation record `docs/validation/rans_section.md` (44 cases: NACA 0009 against Toll, grid
and domain checks, the old POC front foil (section B, `poc_front_b`) and the MiniPOC front foil
beside two XFOIL columns):

```
pixi run -e cfd python scripts/rans_section_cases.py --work ~/cfd-work   # the missing cases
pixi run -e cfd python scripts/rans_section_record.py                   # the record, no CFD
pixi run pytest -q tests/validation/test_rans_section.py                # the bands B1 to B6
```

The first command keeps each result as `tests/validation/data/rans_section/<key>.json`. The key
holds the case values, the maker version of the package and the OpenFOAM version: a result with
another key is old and runs again. The record script reads the XFOIL tables from the store
folders of `--store` (the tables are not in the repository); a section with no kept table shows
"no table". RANS includes the wall shear in `ch`; XFOIL `FMOM` does not. `cd` is not verified.
The test skips a check of a band only while a case that the check reads has no kept result. A
measured miss is reported, never tuned: each missed check is a strict expected failure in the
test (`REPORTED_MISSES`, ruling R16). A miss that is not in that list fails the test, and so does
a check of the list that starts to pass.

## Kept results and the store

A store keeps the results that cost seconds to make, under a key that holds all their inputs
(rule K0 of design 6.7). A second run with the same inputs reads the result and makes nothing;
an edit of an input gives a new key, so a result of old inputs is never read as new.

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

CRAFT = """import hydrosandbox as hs


def craft(p):
    boat = hs.reference_boat()
    body = boat.body
    mass_kg = p.number("mass_kg", 70.0, low=60.0, high=90.0)
    return hs.Craft("boat", boat.parts, actuators=boat.actuators, axes=hs.Axes.BODY,
                    body=hs.Body(mass_kg, body.cg_m, inertia_cg_kgm2=body.inertia_cg_kgm2))


def solve(p):
    return hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
"""


def trim_of(loaded, store):
    """The trim of the boat at 6 m/s, with the kept results of `store`."""
    craft, solve = loaded.craft, loaded.solve
    sim = hs.build(craft, hs.mesh(craft, solve, store=store), solve, store=store)
    case = hs.TrimCase({hs.flight.speed: 6.0, hs.flight.height: 0.30,  # m above calm water
                        **{craft.thing(name).command: 0.0
                           for name in ("flap_port", "flap_stbd", "yaw")}})
    return sim.trim_problem(motion=case.motion, ties=case.ties).solve(case.pins)


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "boat.py"
    path.write_text(CRAFT)
    kept = Path(folder) / "kept"
    store = hs.Store(kept)
    written = hs.load(path)
    trim = trim_of(written, store)  # made, and kept on disk
    again = trim_of(written, store)  # read back: no step
    assert again[hs.flight.pitch] == trim[hs.flight.pitch]  # the same bits
    assert sorted(item.name for item in kept.iterdir()) == ["trim"]  # a mesh is not on disk
    status = hs.status(written.craft, written.solve, store=hs.Store(kept))  # as a new process
    print(status.text())
    assert [(line.kind, line.state) for line in status.lines] == [("trim", "current")]
    heavy = hs.load(path, params={"mass_kg": 80.0})
    line, = hs.status(heavy.craft, heavy.solve, store=hs.Store(kept)).lines
    assert (line.state, line.changed) == ("out of date", ("mass",))
```

- **The store.** `hs.Store(folder)` keeps on disk in `folder` (a relative folder is made
  absolute) and in memory; `hs.Store()` keeps in memory only (the Python API has no default folder). One store holds all the kinds. A
  store folder is not a folder of the repository: `build/` is in `.gitignore`.
- **Who keeps.** `hs.mesh(craft, solve, store=store)` keeps the mesh in the memory of the
  store only (a new process has no kept mesh). `hs.build(craft, mesh, solve, store=store)`
  gives the store to the simulator: it keeps each trim, each linear model and each result of a
  prescribed case that it makes. No method of the simulator has its own `store=`. With no store
  nothing is kept. So a store that you give to `hs.build` for the kept drag tables also keeps
  the trims, the linear models and the case results; `hs.Store(folder,
  on_disk=("drag_table",))` keeps the tables on disk and the other kinds in memory only. This
  store also keeps the cuts of a solid (`solid_read`, `solid_cut`, `solid_blend`) and the
  reference reads (`reference`, `reference_distance`) in memory only: a new process cuts and
  reads again.
- **The kinds** (`hs.store.ON_DISK`, `hs.store.NEW_KINDS`):

  | Kind | Made by | Key | Where |
  |---|---|---|---|
  | `mesh` | `hs.mesh` | the shape id, the mesh id of the solve, the code id | memory only |
  | `trim` | `TrimProblem.solve` | the layers shape, mechanism, mass and propulsion, the three solve ids, `trim.case.document()`, the engine, the platform, the code id | disk |
  | `linear_model` | `sim.linear_model` | the key of its trim | disk |
  | `case_result` | `sim.prescribed` | the same layers, the three solve ids, the document of the case at full precision, the engine, the platform, the code id | disk |
  | `drag_table` | `make-tables` (`hs.build` with `tables="kept"` reads it) | "The drag tables step" | disk |
  | `cavitation_table` | `make-tables` (`hs.build` with `cavitation=True` reads it) | the section, the hinge, the axes, the transition, the version of the maker | disk |
  | `solid_read`, `solid_cut`, `solid_blend` | the mesh of a part cut from a solid | the file, the place, the version of the maker | disk |
  | `reference`, `reference_distance` | `hs.reference.read`, `hs.reference.distances` | the file, the settings, the version of the maker | disk |

  Not kept: a captive result (it takes about 3 ms), the Jacobian of `sim.linearize`, a state and
  a step of `sim.advance`.
- **The memory.** The memory of a store holds at most 16 keys of each kind of `NEW_KINDS`
  (`hs.store.MEMORY_KEYS`); the key used least recently goes out first. A result on disk stays
  on disk. The other kinds keep all their keys in memory. The bound is a count of keys, not of
  bytes: a kept case result of the MiniPOC is about 15.6 kB a step in memory.
- **The disk.** `<folder>/<kind>/<key>.npz` (the arrays) and `<key>.json` (a plain record and
  the entry). The arrays of `NEW_KINDS` are compressed. Measured on the MiniPOC craft file on
  Warp (2026-12-04): a kept trim is 162 kB + 2.3 kB (the solution, the loads and the settled
  state of the flow), a linear model 1.5 kB + 1.0 kB, the result of a prescribed case of 21
  steps 108 kB + 1.9 kB. The store reads no pickle. A write goes through a temporary file and a
  rename: two processes can use one folder at one time. A folder that the store cannot write (a
  full disk, no right to write) stops the call with an `hs.HsError` that names the folder: the
  result was made, and it is not kept. The store never removes a file: the entries of an old
  code id and the `*.tmp` files of a killed process stay in the folder; remove them by hand.
- **The entry.** Each kept result of `NEW_KINDS` has an entry (`hs.store.Entry`): the name of
  the craft, a short label of its problem, its `made_by` and the time it was made, UTC.
  `store.records(kind)` lists them, newest first. `hs.status` reads them.
- **The gain.** The MiniPOC craft file on Warp with `tables=None`, a first run on a new store
  and a second run in a new process on the same folder (2026-12-04; one run each, the GPU shared
  with other programs, so the times are noisy):

  | Part | First run | Second run |
  |---|---|---|
  | `hs.mesh` | 0.23 s | 0.23 s (a mesh is in memory only: made again) |
  | `hs.build` | 1.07 s | 1.11 s |
  | the trim of the baseline (6 m/s) | 2.46 s | 6.1 ms (read from disk) |
  | its linear model | 42.2 s | 0.6 ms |
  | a prescribed case of 21 steps | 0.137 s | 6.2 ms |

- **`--kept FOLDER`** of each `hs` command on a craft is the store folder. With neither
  `--kept` nor `--no-kept`, the command uses the default folder (see "The `hs` command");
  with `--no-kept` the store is in memory only. No command writes into the tree by default.

The limits of the keys (each but the last is also under "Known limits"):

- **9 digits.** A layer id and a solve id hold each number to 9 significant digits.
  Two crafts or two solves that differ below the 9th digit have one key: the second reads the
  kept mesh, trim or case result of the first. `hs.sensitivity` refuses a step that moves no id.
- **The code id.** Each key of a kept mesh, trim, linear model and case result holds the code
  id: the hash of the source files of the package (`hs.code_id()`). So each change of the
  package source makes each of these kept results out of date, and the next run makes them
  again. The cuts of a solid, the reference reads, the distances and the drag tables hold a
  version of their maker by hand: they stay. A package with no readable source (code id
  `"no-source"`) keeps nothing and reads nothing. The code id is made one time, when the
  package is imported; a module that the process imports later (some are imported inside a
  function) is read at that time. So an edit of the source while a process runs can give a
  result whose code id names other code: start a new process after an edit.
- **The platform** is in each key of a trim, a linear model and a case result: on Warp the GPU
  name, the driver release (`nvidia-smi`; "unknown" with no `nvidia-smi`) and the Warp version;
  on the reference engine the numpy version only. It does not hold the count of OpenBLAS
  threads, the BLAS build or the CPU, and the last bits of a reference solve change with the
  thread count (measured: 153 to 158 flight values of one craft differ between 1 and 24
  threads). So a kept reference trim, linear model or case result that is read at another
  thread count has other last bits than a cold run, and `hs.status` says "current". Two GPUs
  of one model with one driver give one platform: a result made on one is read on the other.
- **A part cut from a solid** (`hs.SolidFile`): that a kept result equals the cold result by
  bits is not proved. A cut near a seam of a solid can depend on the cuts made before it in one
  session (`hydrosandbox.cad.solid_file`; measured on the kitefoil stabiliser within 5e-6 m of
  its seam), so the shape id does not fix the bits of the mesh, and the test of that rule (K0)
  holds no solid craft.
- **A mesh is kept in memory only** (it takes about 0.23 s to make). A new process makes it
  again. A kept mesh given to another call holds the solve and the parts of that call and
  shares the arrays of the kept mesh. `Mesh.made_with` (a public property) is the solve that
  made it. Two solves whose mesh settings differ below the 9th digit
  share one kept mesh, and `hs.build` refuses it for the second solve when its mesh id, `dt_s`,
  reference speed or speed range differ exactly from those of `made_with`. The way out: make
  the mesh of the second solve with no store, `hs.mesh(craft, solve)`.
- **A captive result is not kept** (it takes about 3 ms).
- **A linear model has the key of its trim**: it reads no law of an actuator, so a
  change of a time constant keeps it.
- A kept file of the right form that does not give a whole result counts as not kept: the
  result is made again.

## `hs.status`

`hs.status(craft, solve, *, store, device=None)` lists each kept result of a craft in a store:
current, or out of date with the names of the ids that changed (design 6.7). Use it after an
edit to see which kept results a run reads and which it makes again.

```python
import hydrosandbox as hs

craft = hs.reference_boat()
solve = hs.Solve(dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))
store = hs.Store()  # in memory: a mesh is kept in the memory of the store only
hs.mesh(craft, solve, store=store)
print(hs.status(craft, solve, store=store).text())  # one line: current  mesh  ...
line, = hs.status(craft, solve, store=store).lines
assert (line.kind, line.state, line.changed) == ("mesh", "current", ())
finer = solve.with_part("front_foil", chordwise=6)  # another mesh id
line, = hs.status(craft, finer, store=store).lines
assert (line.state, line.changed) == ("out of date", ("solve mesh",))
```

- **The entries.** Status reads the entries of the kinds `NEW_KINDS` (`store.records`) whose
  craft name is `craft.name`. An entry is current when its `made_by` is equal, name for name, to
  the ids that a maker of today gives to `craft` and `solve`. `StatusLine.changed` names the
  ids that differ, in this order: `shape`, `mechanism`, `mass`, `propulsion`, `solve mesh`,
  `solve flow`, `solve viscous`, `engine`, `platform`, `code`.
- **One line for each kind and label.** When an entry of the group is current, the line shows
  the newest current entry (an older entry can be current again after an undo); else the newest
  entry, out of date. `older` counts the other entries of the group. The lines come in the order
  of `NEW_KINDS`, then newest first.
- **The kept drag tables.** With `tables="kept"`, status makes the mesh and reads the tables
  only when a kept result of the craft holds a viscous id. A missing table is in
  `Status.tables_missing`, and each result that reads the viscous settings is out of date
  (`solve viscous`); the text names the call `hs.build(...)` that writes the jobs file and the
  command that makes the tables.
- **No CUDA device.** The platform of Warp is not known: each result that holds a platform is
  out of date (`platform`), and `Status.no_device` says why.
- **No change.** Status writes no file, builds no simulator and makes no step. With
  `tables="kept"` the mesh that it makes is held in the memory of the store, and a solid part
  keeps its cuts in the store (on disk with a folder).
- **The forms.** `Status.text()` for a person; `Status.document()` is plain JSON (for a program
  that reads it).
- **The command.** `hs status <path> [--kept FOLDER | --no-kept] [--json]` gives the status of the
  craft of `path` with the solve of `path`, in the store of `FOLDER`. A craft file takes the set in
  use of its params file. With `--no-kept` it says that there is no store; with a folder that does
  not exist, or a path that is not a folder, it says so. It lists nothing, makes no folder and gives
  exit 0. `--json` adds `path`, `target` and `set`.

The MiniPOC craft file after the measure of `hs.sensitivity` below, as the command prints it
(1.29 s of wall time, with the start of pixi and Python; the folder shortened):

```text
vessels/minipoc/minipoc.py (craft file, the values written in the craft file)
kept results of the craft 'minipoc' in the store <FOLDER>: 1 (current 1, out of date 0)
  state    kind  made (UTC)           label
  current  trim  2026-12-04 11:49:56  straight: speed=6, flap_port_cmd=0, yaw_port_cmd=0; ties ... (8 older)
```

The same command on a store of the results of the MiniPOC made with `tables=None` gives each
line "out of date: solve viscous": the solve of the craft file takes the kept drag tables.

Limits:

- A mesh is kept in memory only: a status in another process (the command) lists no mesh.
- A kept mesh has the entry of its first maker only: a craft of another name that gets the
  same mesh has no mesh line.
- Two cases that differ below the 9th significant digit have one label: they are one group.
- Status groups the entries by the craft name and the label. The label of a trim names its
  case, not the values of the parameters: the trims of all load cases (the sets of the params
  file) of one case share one label and show as one line, and a craft with a new name shows no
  line for the results of its old name.
- The code id `"no-source"`: the store keeps nothing and status lists nothing; the text says so.
- `hs status` has no `--device`: the platform of Warp is that of `cuda:0`. A result made on
  another GPU model shows "out of date: platform".

## `hs.sensitivity`

`hs.sensitivity(path, of, to, *, trim, store=None, device=None, params=None, fractions=(0.01,
0.02))` gives the derivative of each output of a trim to each parameter of a craft file, by
central differences, with two step sizes (design 7.4). The two step sizes show if the number is
smooth: for a smooth output their difference is small against the derivative.

This block is not run by `tests/test_readme.py` (it takes about 33 s on the GPU and needs the
kept drag tables of the MiniPOC):

```py
import hydrosandbox as hs

path = "vessels/minipoc/minipoc.py"
craft = hs.load(path, params={}).craft  # the handles of one load are good for each load
case = hs.TrimCase({hs.flight.speed: 6.0, craft.thing("flap_port").command: 0.0,
                    craft.thing("yaw_port").command: 0.0, hs.flight.height: 0.15},
                   ties={craft.thing(f"{name}_stbd").command: craft.thing(f"{name}_port").command
                         for name in ("flap", "yaw", "rake", "prop")})  # the baseline trim
result = hs.sensitivity(path, ("pitch", "rake_port_cmd", "prop_port_cmd"),
                        ("mass_kg", "incidence_deg"), trim=case,
                        store=hs.Store("build/minipoc/kept"), params={})  # with the drag tables
print(result.table())
```

The table of that call, measured 2026-12-04 before stage 5 (in unbounded water, with no height
pin; the health lines cut). It is not what the code now gives: the call above, with the default
free surface and the height 0.15 m, gives other numbers, not measured here:

```text
derivatives of the trim by central differences, steps 0.01 and 0.02 of the range of each parameter
  mass_kg = 55.54 kg: steps 0.3 and 0.6 kg
  incidence_deg = 2 deg: steps 0.1 and 0.2 deg
  output         parameter      base            d (step 0.01)  d (step 0.02)  difference  difference / d  unit
  pitch          mass_kg        -0.0642579 rad  0.000794946    0.000794916    3e-08       3.8e-05         rad/kg
  pitch          incidence_deg  -0.0642579 rad  -0.0159479     -0.0159467     -1.2e-06    7.6e-05         rad/deg
  rake_port_cmd  mass_kg        0.0561958 rad   0.000121639    0.000121502    1.4e-07     0.0011          rad/kg
  rake_port_cmd  incidence_deg  0.0561958 rad   0.0129927      0.0130168      -2.4e-05    -0.0018         rad/deg
  prop_port_cmd  mass_kg        55.7204 rev/s   0.0239481      0.0239518      -3.7e-06    -0.00016        rev/s/kg
  prop_port_cmd  incidence_deg  55.7204 rev/s   0.0567813      0.0569106      -0.00013    -0.0023         rev/s/deg
```

- **The algorithm.** The base value `v` of a parameter is its value in the load with `params`
  (None: the set in use of the params file). For each fraction `f` the step is `f * (high -
  low)`. The craft file is loaded at `v + step` and at `v - step` (the other parameters at their
  base values); each side is meshed, built and trimmed with the case `trim`; the derivative is
  `(out_plus - out_minus) / (2 step)`. The trim at the base values is made too
  (`Sensitivity.base`).
- **The two fractions.** With the default `(0.01, 0.02)` the large step is two times the small
  one. For a smooth output the two derivatives differ by three quarters of the truncation error
  of the large step. `difference(output, parameter)` is the small step less the large step, and
  the table gives it relative to the derivative. A large relative difference shows noise of the
  trims or a kink (a limit, another branch). The function does not choose a step, smooth or fit.
- **The outputs.** A value of the trim by the text of its handle (`"pitch"`, `"rake_port_cmd"`)
  or a row that the trim does not solve (`"force_y"`, `"moment_x"`, `"moment_z"`, and
  `"force_x"` with two rows). A trim holds no signal: the angle of a joint or a flap and the
  speed of a propeller are their commands (`"rake_port_cmd"` in rad, `"prop_port_cmd"` in
  rev/s), and for `"rake_port.angle"` the refusal gives that command.
- **The record.** `hs.Sensitivity` holds `derivatives` (the two step sizes of each pair),
  `steps`, `base`, the `units` of the outputs, the base `values` of the parameters, the
  `health_lines` of the base trim and of each side trim (the records, by the label of the trim;
  `health` gives their texts), and the call: `path` (the craft file
  as given), `trim` (the `hs.TrimCase`) and `set_name` (the set of the params file that gave
  the base values; None: the written values or a mapping). `derivative(output, parameter)`
  gives the two derivatives of one pair (small step, large step). `table()` shows the health
  lines of the base trim and, for each side trim, the lines of a condition (the kind and the
  subject: the same kind on other strips is another condition) that the base trim does not have,
  and each condition of the base trim that the side trim does not have (`without: <line>`); a
  line of a condition of the base with other numbers is not shown again (design 19.46, change
  13). `document()` holds all, with `path`, `trim` (`TrimCase.document()`) and `set`.
- **The kept results.** Each trim goes through the store (with no store: one store in memory for
  the call). A second call with the same store makes no trim; a parameter that does not move
  the shape makes no new mesh. The measure above: the first call 32.6 s (5 meshes, 9 trims),
  the second call with the same store object 7.8 s (0 meshes, 0 trims) and equal.
- **The refusals.** Before the first build: a parameter that the craft file does not ask; a
  name of `of` that no trim of the craft can give (not a flight quantity, a command of the
  craft or a row: `hs.UnknownKeys` with the nearest name, or the command of a joint, a flap or
  a propeller for its signal); a step outside the range (near a limit, give a smaller
  fraction); a step that moves no id that a trim reads. For the last the craft file is loaded
  at `low` and `high` and the message gives the cause: a parameter that only the actuators,
  the sensors or the references read (or nothing) has a derivative of 0: remove it from `to`;
  else the step is below the 9th significant digit: give a larger fraction. After the base
  trim: an output that the case pins or ties to a pin, a row that the trim solves, a name that
  this trim does not give.

Limits: the check of an output that the case pins, of a solved row and of a name that this trim
does not give needs one build and the base trim; the unit of a parameter comes from the end of
its name; a kept trim of a craft that differs below the 9th digit is read as the trim of
this craft; a trim that goes to another branch on one side is reported (a large difference), not
checked. At most `1 + 4 len(to)` simulators, one at a time.

## Validation

`pixi run test-all` (the full pass) runs the bands of stage 2a (marker `validation_slow`; design
section 19.7, approved by Denis on 2026-11-21, as amended by sections 19.11 and 19.13 on
2026-11-22) and the three bands of record item 13 (design 19.23; they read the record, which
takes an hour to make, so a change of the code that changes item 13 needs the item made again).
It reads the stored reference results of the device runs (`--oracle stored`). The tests that
march the reference for a long time have the marker `reference_slow` and run in
`pixi run test-reference` (the reference tier), which computes each reference result in the
session (`--oracle live`; it does not read the store). They are the marches of the reference
in `tests/solver` and `tests/sim`, the harsh runs of the device solve, the live march of record
item 14, the two-engine flight of the propelled viscous boat, the two-engine trims, and the
reference trim of the reference boat in the baseline. Before 2026-12-04 the bands and these marches ran in one task,
`test-validation` (about 40 to 45 min: 150 passed and 2 xfailed
in 39 min 17 s at the head of the exact wake cut, design 19.33 (the tests added after that run
and run alone are the three of fix round 2 (one strict expected failure and two passing tests)
and the far end test with its guard twin (one strict expected failure and one passing test);
the count is not made again); 45 min 19 s with 3 xfailed
at the head of amendment 2 of design 19.31). A
band is never tuned. When a band fails and the failure is known and accepted by Denis, its test
gets a strict expected-failure mark with the reason and the measured value, so the validation
suite is green and a new failure is visible; a marked band that starts to pass fails the suite
until the mark is removed. The no-core state at a welded strut foot (rulings P6 and P13, design
19.28) had 17 strict expected-failure marks (15 in `pixi run test`, 2 in `tests/validation`).
Denis ruled on 2026-11-27 that this state is not supported: the marks are deleted, and the
guard tests on the size of the known differences stay.

`pixi run test-all` also runs tests 1 to 3 of the free wake on the reference (design 19.31: the
lone wing against NACA Report 651, `tests/validation/test_free_wake_wing.py`, about 50 s on one
process, measured 2026-12-04) and tests
5 and 6 on the GPU engine (the reference boat, `tests/validation/test_free_wake_craft.py`, about
30 s); the values are in the free wake paragraphs of "Run a case" and in record item 15. The
plan of the free wake added four strict expected-failure marks. Amendment 1 (design 19.31)
removed three of them. The fourth stays: the node velocity of the MiniPOC with no core. The
three that left are the slope ratio of the sheet at each node (test 3 is the interval form),
the run band of the boat in a stop (rule 9), and the free limit of test 5 (0.4 against `inf`).
Amendment 2 of design 19.31 (the weight in place of the switch) added two sweeps of the boat
at its trim (`tests/validation/test_free_wake_craft.py`; design 19.32 gives the trim). C1: the
settled vertical force and pitch moment in a sweep of the rake from -0.74 to -0.64 deg are within
0.002 N and 0.002 N m of a parabola. The reference gave 0.00003 N and 0.00002 N m (the switch
gave 0.0175 N and 0.0133 N m; since 2026-12-04 no test runs the sweep on the reference) and the GPU engine 0.00016 N and 0.00007 N m (0.00020 N and 0.00006 N m before the exact
wake cut). C2: the same loads in a sweep of the speed from 6.00 to 6.25 m/s are to be within
0.002 N and 0.002 N m of a cubic.
They were 0.02833 N and 0.01269 N m on the GPU engine, a step of about 0.055 N at each change of
the count of live wake rows. The exact wake cut (design 19.33) removes it: C2 is 0.00152 N and
0.00140 N m now (both at 6.03 m/s) and is a plain test (no strict mark, no guard twin). The
same sweep with `free_wake_m=None` (the wake cut alone) gives 0.00033 N and 0.00011 N m and is
a plain test too. A second range, 5.90 to 6.15 m/s with the default, gives 0.00338 N and
0.00302 N m: it is a strict expected failure (a stated limit, accepted by Denis on 2026-11-27;
a guard twin at 3 times the values); the cause is the ripple of the free limit weight (the limits of the free wake, above).
The same sweep with `free_wake_m=math.inf` gives 0.00662 N and 0.00282 N m: it is a strict
expected failure too (`test_the_free_far_end_is_smooth_in_the_speed`; a stated limit, accepted
by Denis on 2026-11-27; a guard twin at 3 times the values); the cause is the free move of the cut row (the limits of the free
wake, above).
The bands of 19.7 and 19.11 run with the default free wake
(design 19.31, test 7): their wings march with each trailing-edge node at one body x, so no
node is free and their values do not change (measured: no free node in any band march; the
steady bands are captive cases).

Strip layout (design 19.13). The sections of a lifting part give its shape; they are not ring
edges. The mesher keeps a ring edge at each hard point only: the two ends of the part, each flap
end, each kink (an inner section where the leading-edge line turns by more than 30 degrees,
`KINK_RAD`), each junction place and each break of the shape (`Shape.breaks`, where one element
ends and the next starts; a typed part has none). A junction place is the place on the part of an
end of another lifting part that the craft declares on it (`ends_on`, design 6.3): the nearest
own station, corner or break of the part whose mean line is not farther than 0.05 of the end
chord (`JUNCTION_FRACTION`, the fraction of the gate `junction_clearance`) from the mean line of
the end, else the `eta` whose station line is nearest to the line of the end (a search over
`eta`: 200 samples and the own stations, then the golden section until the bracket in `eta` is
not wider than 1e-12; this is the width of the bracket, not the error of the place: the place is
exact to the round-off of the distance, and a result within `SAME_ETA` of a sample is that
sample). So a declared junction needs no section there. Between
two hard points the strips have one width, and at a free tip the outermost ring
edge is a quarter of a strip inside the tip: `walree1999` §2.5 (after Hough 1976), "the optimum
free tip width is a quarter of the vortex element width when the vortex elements have a constant
width". The source rule is one width on the whole span; one width in each segment between hard
points has no source. A segment of length `L` with `t` free tips gets the smallest count `n` with
`w = L / (n + t tip_inset)` not wider than the strip limit of the part: the smaller of
`max_ring_aspect` times the mean ring chord and the span length over `PartMesh.least_strips` (with
a `tip_inset` of 0.5 or more a part can get one strip less than `least_strips`). `least_strips` is
16 by default: `walree1999` §3.2, "For all uncambered planform cases considered in this Section,
N=4 and M=16 are required for errors less than 1% in lift and 2% in induced drag" (one rectangular
foil and one swept, tapered foil, each alone; for cambered or flapped sections the same conclusions
ask for 32 chordwise and 16 spanwise elements). The count also lowers the error at a junction
(design 19.13, item 3). The rule of `hs.Solve.part` gives each lifting part `tip_inset` 0.25, a foil
`least_strips` 16 and a strut 8 (design 19.17, rules A and B). The free tip width is at free ends
only (rule A): an end of a part is a junction end when the craft declares it on another lifting
part (`ends_on`). A declared end farther than `JUNCTION_FRACTION` times the chord of its end
section from the mean surface of the other part is refused; an end that is not declared and is
nearer than that gives a `hs.JunctionWarning` and is a free tip. A declared end with a stated
length (`end_gap_m`, rule 3 of the POC craft design, 6.3) is continued straight along its span
until it meets the mean surface of the other part, by that length at most (an end that passes
through the other part is cut back to it); the foot snap moves it there (`moved_m` of its
junction record). The stated length must reach each lattice node of the end row whose line
along the span meets the other part (a node aft of the trailing edge of the other part asks for
no length; Denis 2026-12-21, stop S1 of the POC craft plan); else the mesh refuses the end with
the largest length along the span over these nodes. Its place and the
weld of the snap keep the limit of 0.05 of the end chord, measured from the continued end, so a
long stated length does not put the end on a far break. When no station, corner or break of the
other part is in that limit, the place of a continued end is the station of the other part under
the foremost chord point of the end that is over the other part (Denis 2026-12-21, stop S2 of the
POC craft plan), so two mirror ends get mirror places. One declaration makes a junction
(ruling T22 of the plan of stage 2): when the place of a declared end is an end of the other part
(an L junction, or two foils whose ends meet), that end of the other part is a junction end too
when it touches the declaring part (the rule of the junction ends before design 6.3), with no
second declaration and no warning. A declaration from both sides is a loop: Python cannot make it,
and a document with it is refused. A declared end that also touches a third part stands on the
declared part only: the third part gets no ring edge there, and the gate `junction_clearance` of
the two parts names the end and tells to move it or to cut a part. A
junction end gets no free tip width and no short end rule, so the foot of a strut stays at its
section and the gate `junction_clearance` sees it. The foot snap (design 19.23, rule F; the weld,
the rows that move with the end and the ring nodes of the end row are rulings of the plan of the
junction wake): each node of a junction end moves along the span of its node line onto the lattice
of the other part (the triangles of its node grid as built), when the move is not more than
`JUNCTION_FRACTION` of the end chord, and then onto the nearest node line of the other part that
can take the weld (a node line at a hard point of the strip layout of the other part, or one
already at the foot within round-off; ruling R15 of the plan) when that line is not farther than
the same limit (the weld). The hard points are the junction places, the part ends, the flap
ends and the kinks of the other part; each is fixed in the definition (ruling R18 of the plan). A
node with no lattice under it (a strut that ends behind the trailing edge of the foil) gets the move
of the nearest node that has one. The rows from the nearest hard point of the strip layout to the
end move with the end in proportion to `eta`, so the strips keep one width. The ring nodes and the
collocation points are made again from the moved nodes; then the ring nodes of the end row, except
the one aft of the trailing edge, also go onto the lattice of the other part, so a ring edge of the
foot ends on it. The normals stay. The gates see the moved lattice. `Mesh.junctions` holds a record
of each welded junction end (the part, the end, the other part, the node line, the largest move and
the lean of the welded end, with no limit), and `Mesh.junction_notes` tells each junction end that
has no record and why (no lattice under it, the other part on another frame, beside the node lines,
or no node line that can take the weld). `Mesh.snapped_ends` lists each junction end that the snap
moved, with a record or with a note only. The front strut foot of the reference boat moves 4.34 mm
at most, the front strut feet of the MiniPOC 0.71 mm (default meshes). The limit and the weld have
no source; the reason is design 19.23, causes 2 and 3 (`willis2006` §4.1: the wake must align with the
body discretization exactly). The gate report table ends with a line for each record and each note.
A strut on a foil is one half of a foil with its image in that foil, so it gets half the strips of a
foil (rule B; the reading "one half" is of design 19.17, and the two rules wait for a decision of
Denis). The value 8 has a source for a rectangular part with 4 chordwise rings: `walree1999` §3.2,
conclusions, "If 4 chordwise (N) vortex elements are selected, 8 spanwise vortex elements are
required for the same accuracy", and §3.4, "Per foil part, 4 chordwise (N=4) and 8 spanwise (M=8)
vortex elements were used". The struts of the MiniPOC and of the reference boat have 2 or 3
chordwise rings (not in the record), so the source does not cover them fully. A strut with two free
ends (the kitefoil mast) also gets `least_strips` 8; this is a lower limit, and the mast has 11
strips (design 19.18, correction 9). A short end segment (a hard point near a free tip, as the flap
ends of the MiniPOC front foil) is shorter than `1 + tip_inset` strips of the next segment: its free
tip width is `tip_inset` strips of the next segment and it is one strip of the rest; when the rest
is narrower than 0.1 of the mean ring chord (`MIN_WIDTH_FRACTION`, the limit of the gate
`ring_min_width`), the hard point is left out. The short end rule has no source. A flap that gets no
strip is refused, and so is a break that the rule leaves out (design 6.4: "No strip crosses a
break"; the loads of an element are the strips of its range). A junction place that the rule leaves
out is not refused: the foot snap gives the end a note and no record (the rule of the junction
stations before design 6.3, which design 6.3 keeps: "The move of the end rows onto the other part
(the foot snap) stays as it is"). `KINK_RAD`, `JUNCTION_FRACTION` and `MIN_WIDTH_FRACTION` are mesh guards with no
source; `WIDTH_TOLERANCE` (1e-9, relative) is a numerical guard against round-off in the count and
in the short end rule. On the wing of aspect ratio 6 with 8 chordwise rings, the lift at 16 strips
is -0.28 % from the value extrapolated to 1/M -> 0 with the free tip width and +3.86 % with strips
of one width up to the tips (record item 10). The MiniPOC has 216 rings, the kitefoil 195 and the
reference boat 160 (71 before the layout). Captive at 2 degrees, the induced drag (the force along
the onset flow) of the saved solve is 4.2 % (MiniPOC) and 1.8 % (kitefoil) below the value with
strips 8 times finer (record item 11): the "2% in induced drag" of `walree1999` §3.2 is for one
uncambered foil alone, not a property of a craft. On the kitefoil the differences between the four
meshes have one sign and fall; on the MiniPOC the body x force, Fz and the pitch moment do not, with
the core and with `wake_core` 0 (record item 11). The MiniPOC pitch moment of the saved solve is
+3.7 % from the value with strips 8 times finer (69.25 against 66.79 N m). A part mesh with no
`least_strips` gets 16, also on a strut (the rule of `hs.Solve.part` gives a strut 8). A solve
document keeps the strut values of the part meshes that it has. A part mesh written before rule A
can give another mesh with the same mesh id (an end with a `tip_inset` above 0 that touches
another part now has no free tip width), and a solve with the same ids gives other loads for a
craft of two or more lifting parts (rule C). Leave out such a part mesh: the rule of
`hs.Solve.part` then gives the counts.

Normal of a ring. `katz1991` §11.1.1, Eq. (11.3), and `walree1999` eq. 2.53: the flow condition
uses the slope of the mean surface at the collocation point. The normal of a ring is the normal
of the flat quadrilateral on the aft half of its panel: a centred difference of the mean surface
about the collocation point, exact for a parabolic camber line (design 19.11, item 1b). It is
also the direction of the term `rho dGamma/dt A n` of the loads. On the cambered wing of the
record (f/c = 0.025, 16 strips, zero incidence) the steady lift at 2, 3 and 4 chordwise rings is
-1.18 %, -0.48 % and -0.30 % from 32 rings; the normal of the flat panel gave -47 %, -30 % and
-22 % (record item 2, before and after: design 19.12).

The 3-D wings of the bands have the spanwise layout of the source: strips of one width and the
free tip width 0.25. Along the chord the source used a cosine distribution for its N 1 against
N 32 result (`walree1999` §3.2); our rings are uniform along the chord (its §5.2). The
rectangular bands compare with our own finer results, as the source states them
(§3.2, §5.2). Measured values (`te_fraction` 0.2). Design 19.23 does not change a captive
wing alone, so the steady rows stay. The rows of a march are measured again with rule D of
design 19.23 (not in the record; the probe
`~/claude-scratch/2026-11-23/junction-wake-sdd/task6/readme_numbers.py`; design 19.24 gives the
values before rule D):

| Band | Measured | Band | Result |
|---|---|---|---|
| Rectangular AR 6, 4 deg, chordwise count: 2 x 16 against 16 x 16: lift, induced drag | -0.19 %, -0.44 % | 1 %, 2 % | passes |
| Same, spanwise count: 8 x 16 against the value extrapolated to 1/M -> 0 from 8 x 32 and 8 x 64: lift, induced drag | -0.28 %, -0.54 % | 1 %, 2 % | passes |
| Same wing, mean incidence 4 deg, k = 0.20, 8 x 16 against 16 x 16: heave, amplitude of the lift and of the force along x | +0.521 %, -0.104 % | 1 %, 1 % | passes |
| Same, pitch | +0.498 %, -0.088 % | 1 %, 1 % | passes |
| Same, 4 x 16 against 16 x 16: heave, amplitude of the lift and of the force along x | +1.746 %, -0.228 % | 2.5 %, 1 % | passes |
| Same, pitch | +1.621 %, -0.221 % | 2.5 %, 1 % | passes |
| Elliptic AR 20, 8 x 32: lift slope against `katz1991` eq. 8.36 | -1.71 % | 3 % | passes |
| Same: induced drag against eq. 8.37 | +0.90 % | 3 % | passes |
| AR 4, sweep 0, 8 x 32: lift slope against `katz1991` Fig. 12.17 (3.63) | -0.64 % (3.607) | 2 % | passes |
| AR 4, sweep 45 deg: lift slope (3.00) | -0.23 % (2.993) | 2 % | passes |
| 2-D heave (Theodorsen), 8 rings, k = 0.05 / 0.10 / 0.25: amplitude, phase | +0.04 % / +0.06 % / +1.04 %; +0.06 / +0.14 / +0.48 deg | 2 %, 2 deg | passes |
| 2-D pitch (Theodorsen), k = 0.05 / 0.10 / 0.25 | +0.03 % / +0.04 % / +0.96 %; +0.06 / +0.14 / +0.43 deg | 2 %, 2 deg | passes |
| 2-D gust (Sears), k = 0.05 / 0.10 / 0.25 | +0.04 % / +0.02 % / +1.04 %; +0.06 / +0.14 / +0.53 deg | 2 %, 2 deg | passes |
| 2-D Wagner, 8 rings, from U t / c = 1 to 20 | +2.18 % at 1 (the largest), +0.72 % at 2 | 3 % | passes |

All bands pass. The Wagner band starts at one chord of travel (design 19.11, item 3); before
it the lift is above the band: +4.76 % at U t / c = 0.5 and +3.11 % at 0.75 (in the record).

The oscillating bands read the N 16 x M 16 result in `tests/validation/data/stage2a_reference.json`
(`pixi run python scripts/validate_stage2a.py --unsteady`, about 11 minutes). The two meshes of
an oscillating band have the same wake rule (the default of `hs.Solve`, 1.16 m on this wing),
so the band measures the chordwise count only: a wake twice as long (2.33 m) changes the
amplitude of the force along x of the 8 x 16 heave case by +0.34 % and of the lift by +0.10 %
(with rule D; not in the record, the probe above; design 19.12 gave +0.34 % and +0.11 %).

The record of stage 2a (values declared, no band, except item 13) is `docs/validation/stage2a.md`:
the error of 2 to 16 chordwise rings (flat and cambered), the first wake ring fraction, the time
step, the flap, the saved craft, a cross-check with Ptera Software, on the reference boat the
default wake length and a part in the wake of another part, the spanwise strip count with and
without the free tip width, the strips of the saved craft and of the reference boat (item 11), the
junction of a strut and a foil (item 12: the flat T, the "unequal" T and the flat T with the strut
at five more places along x, the reference boat with sway, and a wing between two tip plates against
the end-plate value of `hoerner1965`, item 12d), and the wakes at a junction (item 13: five T shapes
on four meshes, captive and march, with the three hard bands of design 19.23 that
`tests/validation/test_junction.py` checks on the record), the two engines (item 14) and the free
ring wake (item 15: the table of the prototype of design 19.31 made again on the GPU engine, the
boat in heave, the values of tests 1 to 3, 5 and 6, the node speeds and the step times), the
swept wing of Weber and Brebner (item 16), and the force balance of design 19.36 (item 17: the
trims with the drag and the thrust, and the linear model of the MiniPOC; item 18: the kitefoil
against the tank data of `martinezbarbera2025` and the RANS of `ocanablanco2017`, a comparison
with no band; item 19: the step times, made with `--items force_balance_step_time` alone on a
quiet machine). Items 9 and
11 also give the values with `wake_core` 0; item 12 gives the values with the junction core, with no
junction core and with `wake_core` 0 (controls: with the foot snap these two give very large loads
on a cambered foil, see the limits), and the force check of each case of 12a, 12b and 12d.
`pixi run validate-2a --record` makes it again from runs (not in the record, design 19.24: item
13 alone takes 61 minutes with 12 processes, its 40 marches are the longest cases, a march of the
64/32 x 8 T takes about 47 minutes under that load; the other items take 48 minutes with 8
processes; the step times of item 6 come from `--items craft --workers 1`); `pixi run -e
crosscheck crosscheck-ptera` makes the cross-check (4 minutes; a development-only pixi
environment with Ptera Software).

`hs.export.result(result, folder)` writes the lattice and the wake of the last step of a result
to ParaView (`lattice.vtp`, `wake.vtp`, cell data `gamma`).

## Gates

`hs.mesh` runs eight build gates on each lifting part: `loft_volume_positive`,
`loft_min_thickness`, `chordwise_min`, `ring_aspect`, `ring_min_width`, `junction_clearance`,
`normals` and `step_ratio`. A pod has the gate `loft_volume_positive` only.

A part cut from a solid of a STEP file (`hs.SolidFile`) has one more gate, `source_distance`:
the distance of the blend of its cuts to the solid, against `solid_tolerance` of `hs.Solve` (1 %
of the mean chord by default; see "A part cut from a solid"). A part of a `.foil` file lies on
its laws: it has no such gate.

## The `hs` command

Each command on a craft takes a path (design 7.5): a craft file (a path
that ends with `.py`, read by `hs.load`) or a saved project folder (it holds `craft.json` and
`solve.json`, read by `hs.Project.load`). A craft file takes the set in use of its params file
`<stem>.params.json`, when there is one. The relative paths of the outside files of a craft file
are read from its folder; those of a project folder from the parent of the folder. A path that
does not exist, or a file that is not `.py`, is refused. The full text of each command is in the
module docstring of `hydrosandbox.cli` and in `pixi run hs <command> --help`.

**Kept results.** The commands that use kept results (`describe`, `check`, `mesh`, `status`,
`references`, `hull`, `distance`, `pose`, `export rhino`, `studio`, `lsp`) have one default folder:
`$HYDROSANDBOX_KEPT` when it is set and not empty, else `$XDG_CACHE_HOME/hydrosandbox/kept`,
else `~/.cache/hydrosandbox/kept`. `--kept FOLDER` gives another folder. `--no-kept` keeps the
results in the memory of the process. The two options cannot be used together. Each of these
commands but `hs lsp` prints one line on stderr when it keeps results (`hs: kept results in
<folder>` or `hs: kept results in memory (--no-kept)`); `hs studio` prints it when its server
starts, and prints none when it opens the page of a server that runs already; stdout and
`--json` do not change. The Python API has no default
folder. You can delete the folder at any time: the next run makes the results again.

- `hs describe <path> [--kept FOLDER | --no-kept] [--json]`: print the parts, the frames, the
  controls, the signals and the solve. For a craft file also each parameter (the value, the range
  and the written value) and the set in use. A craft file with no `solve(p)` is described with no
  solve.
- `hs check <path> [--kept FOLDER | --no-kept] [--json]`: make the mesh and print one line for each
  gate and part.
- `hs mesh <path> --out <out> [--pictures] [--kept FOLDER | --no-kept] [--json]`: when each gate
  passes, write the ParaView files (`.vtp`) and `index.json` into `<out>` (with `--pictures` also
  four PNG pictures; needs `pvpython`). When a gate fails, it prints the gate report and writes no
  file.
- `hs status <path> [--kept FOLDER | --no-kept] [--json]`: the state of each kept result of the
  craft in the store of `--kept` (see "`hs.status`").
- `hs references <path> [--kept FOLDER | --no-kept] [--json]`: read each reference file of the craft
  and print its path as the craft gives it, its unit, its axes, whether it is measured, its triangle
  count, its box in body axes and its groups.
- `hs distance <path> [--tolerance-mm X] [--cap-mm Y] [--kept FOLDER | --no-kept] [--json]`: measure
  each foil, strut and pod against the references with `measure=True`: one row for each part (the
  mean, the 95th percentile and the largest distance in mm, the share within the tolerance, default
  1 mm).
- `hs pose <path> [--set NAME=VALUE ...] [--kept FOLDER | --no-kept] [--json]`: move the joints and
  the flaps and print, in body axes, each frame and the end points of each foil and strut. `NAME` is
  a command (`rake_cmd`), a joint or a flap (`rake`) or its angle signal (`rake.angle`); `VALUE` is
  `<number>deg` or `<number>rad`. A thing that no `--set` names is at 0.
- `hs export rhino <path> --out FILE.3dm [--reference NAME | --body] [--unit mm|m|inch]
  [--kept FOLDER | --no-kept] [--json]`: write the built craft at zero joint angles as a Rhino
  file, in the axes and the unit of a reference of the craft (default: the first reference), or in body axes
  and metres. `--out` is required: a command writes no file in the tree by default.
- `hs new-reference <folder>`: write the reference boat project into `<folder>`.
- `hs cad solids <file> --unit <u> [--axes "-x,+y,-z"] [--at-m "0,0,0"]`: print the
  solid table of a STEP file in body axes and metres: index, box, extent, volume and face count.
  The options make the placement of the file (`hs.Placement`): `--unit` is the unit of the file
  (`mm`, `m` or `inch`), `--axes` names the CAD axes that are body x, y and z, and `--at-m` is
  the place of the origin of the file in body axes, in metres. It needs the CAD kernel.
- `hs studio <craft.py> [--port N] [--no-open] [--kept FOLDER | --no-kept] [--memory-gb N]
  [--load-limit-s N]`: show the craft file in the studio page (guide [section
  13](docs/write-a-craft.md#13-see-the-craft-in-the-studio)). It needs the pixi environment
  `studio`. When a studio server of the file runs already, it opens the page
  of that server (only with no option but `--no-open`).
- `hs lsp [--kept FOLDER | --no-kept] [--editor COMMAND] [--alone-s N]`: the language server of
  craft files for an editor. The editor starts it. For each open craft file it uses the studio
  server that runs, or starts one with no window (it ends `--alone-s` seconds after its last page
  and editor, default 10). The server that it starts runs in its own `systemd-run --user --scope`
  with a memory cap of 9 GB and no swap (with no `systemd-run` or no `XDG_RUNTIME_DIR`: no cap). It
  needs the pixi environment `studio` (guide [section
  14](docs/write-a-craft.md#14-follow-the-craft-in-zed)).
- `hs desk <craft.py> [--port N] [--bridge-port N] [--no-open]`: show the running plant of the
  craft file in the live desk (see "The live desk"). It needs the pixi environment `studio`; it
  starts the scene node and `foxglove_bridge` in the environment `ros`. It gives 2 when the craft
  file does not load, 1 when it cannot start or when its ROS side ends, 0 after Ctrl-C, or 128 +
  the signal number after SIGTERM or SIGHUP.

The rules of each command on a craft:

- **`--kept FOLDER`** is the folder of the kept results (an `hs.Store`, see "Kept results and
  the store"): a part cut from a STEP file keeps its cuts there, a reference its triangles and
  the distances of the parts. A second run reads them. With no `--kept` the
  command uses the default folder (above); with `--no-kept` the store is in the memory of the
  command only and nothing is written: a solid craft cuts again on each call (the kitefoil:
  about one minute).
- **The first line.** The text of `check`, `mesh`, `status`, `references`, `distance`, `pose`
  and `export rhino` starts with the path and the values of the parameters, as
  `vessels/minipoc/minipoc.py (craft file, the values written in the craft file)`, `<path>
  (craft file, the set 'heavy' of the params file)` or `<path> (project)`.
- **The solve.** `check`, `mesh` and `status` refuse a craft file with no `solve(p)`.
  `distance`, `pose` and `export rhino` mesh it with the display solve
  (`hs.export.display_solve`) and print one line that says so.
- **`--json`** (before or after the command, not for `hs studio` and `hs lsp`): stdout holds one
  JSON document and nothing else; an error is `{"error": ...}`. Without `--json` an error goes to stderr as one
  line. Each document of `check`, `mesh`, `status`, `references`, `distance`, `pose` and
  `export rhino` holds `set`: the name of the set of the params file that gave the values (null:
  the values written in the craft file, or a project); `describe` gives it as `params.set`. An
  error document (`{"error": ...}`) holds no `set`. The
  keys that changed: `distance`, `pose` and `export rhino` give the craft under `craft` (before:
  `vessel`) and the solve under `solve`; `distance` had no solve before; `pose` and `export
  rhino` had `plan`. `distance` on a craft with no measured reference gives `craft`, `set`,
  `parts` (empty) and `note`, with no `solve`; `references` now gives the craft under `craft`.
  `hs new-reference` gives `files`, `craft` (the craft id) and `mesh` (the mesh id of its solve;
  before: `vessel` and `plan`). `hs mesh` gives `files` and `made_by` (the shape, mesh and code
  ids), as before, and `set`. `hs check` gives the gate report and `set`.
- **The exit code.** 0 on success; 1 when a gate fails; 2 on a definition error, a usage error,
  or a file or folder that cannot be read or written. `hs pose`, `hs distance` and `hs export
  rhino` give 0 when a gate fails: they name the failed gate (a pose, a measure and a file are
  not gates). `hs status` with no store gives 0. `hs studio` gives the exit code of its server
  (2 for a wrong option, a path that is not a craft file or a port that cannot be bound), 0
  after Ctrl-C, or 128 + the signal number after SIGTERM or SIGHUP.

Run them with `pixi run`, for example `pixi run hs check vessels/minipoc/minipoc.py`.

## The studio and the editor link

`hs studio` shows a craft file in a page of your browser, and shows the new craft at each change
of the file. `hs lsp` links the editor Zed to the studio: findings on the lines of the craft
file, a hover, an outline, and a jump from a thing in the studio to its line. The guide tells how
to install, start and use them: [section 13](docs/write-a-craft.md#13-see-the-craft-in-the-studio)
(the studio) and [section 14](docs/write-a-craft.md#14-follow-the-craft-in-zed) (Zed).

### The live desk

The live desk shows a running plant, or a real boat, in your browser: the craft drawn by the core
with its frames, flaps and moving panels, the sky and the sea, the sensors, the actuators, plots
and the diagnostics (design `docs/superpowers/specs/2026-12-18-live-desk-design.md`). The page
`desk/web` is a copy of the page `controller-view` of fcs-webgui (commit bd78d3b). It reads ROS
through `foxglove_bridge`. It needs the environments `ros`, `studio` and `desk` one time:
`pixi install -e ros`, then `pixi run -e ros build-ros`, then `pixi run -e desk install-desk`.
A checkout that built the removed package `hs_studio` keeps it in `.cache/ros`: remove
`.cache/ros/build/hs_studio` and `.cache/ros/install/hs_studio`, or build all again.

Start three things from the root of the repository, each in its own terminal, in any order:

```sh
# 1. the zenoh router
pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd
# 2. the plant (the MiniPOC run file needs HS_STORE, a store with its kept tables)
HS_STORE=<store> pixi run -e ros ros2 launch hs_plant loop.launch.py run:=vessels/minipoc/plant.py
# 3. the desk of the craft file
pixi run -e studio hs desk vessels/minipoc/minipoc.py
```

The plant waits at step 0 until a controller node writes `/fcs/actuators/command`: the page then
shows the craft at its trim. For a flight, start the controller node of fcs-sandbox2 in a fourth
terminal ([The closed loop](ros/README.md#the-closed-loop) of `ros/README.md`).

`hs desk <craft file> [--port N] [--bridge-port N] [--no-open]` loads the craft file, then starts
the scene node `hs_scene` and `foxglove_bridge` (port 8865 by default) in the environment `ros`,
builds the page when a source file of `desk/web` is newer than its build, serves it on 127.0.0.1
and opens it in the browser. It starts no router, no plant and no controller. The terminal shows
`hs desk: http://127.0.0.1:<port>/?port=8865`. A bridge port in use, a check that fails (pixi,
the manifest, the environment `ros`, the built package `hs_scene`) or a failed build gives one
line and the exit code 1, and no child is left. When the scene node or the bridge ends, `hs desk`
ends with one line that names it, and the exit code 1. Ctrl-C ends it and its children with the
exit code 0; SIGTERM or SIGHUP with 128 + the signal number. The section
[The scene node](ros/README.md#the-scene-node) of `ros/README.md` gives the topics.

What you see:

- Before the scene node sends the craft, the 3-D viewer says "Waiting for /fcs/scene…". Then it
  draws the craft of the craft file, with its display mesh (the MiniPOC hull) when the craft file
  names one.
- While the plant runs: the craft at the pose of `/tf`, each frame (rudder, rake) and each flap
  and moving panel turned by the core; the range cones of the radars; the Flight card (height,
  pitch, roll, speed, yaw rate from the VN-300); the Stats card with the attitude widget; the
  plots (by default: height, radar ranges and speed; pitch, roll and yaw rate; the joint angles;
  the shaft speeds); the actuator strip with
  the command ticks and the state of each thing. The reset chip calls `/fcs/plant/reset`.
- The chip of the diagnostics opens the pane of `/diagnostics` (each status of each node). It
  shows an ERROR, a STALE or a WARN with the pane closed, for example when the scene node finds
  that the plant uses another mesh than the craft file (the ids are in the message), or when a
  node sent no message for 3 s (a plant that stopped). Its colour is that of the highest level
  (ERROR red, STALE grey, WARN amber); its text gives each count. A node that never sent has no
  row, so it does not show as STALE.
- The plant pane, the force arrows, the panel paint, the vortex layer, the sea of the plant, the
  setpoints and the manual input are not in this slice (design 10).

A stated limit: with the page open on this machine, the plant has late steps (a step that ends
after its timer period) at each quality tier of the page; the page draws on the GPU of the plant
(`docs/validation/live_desk.md` sections 3.5 and 4). Make the runs that need each step on time
with no page open.

The page calls outside services at run time, as fcs-webgui does: the terrain heights
(`s3.amazonaws.com/elevation-tiles-prod`), the imagery (`wmts.geo.admin.ch`, `data.geopf.fr`,
`tiles.maps.eox.at`) and, with a token that you give in the Graphics panel, the 3-D map tiles
of Google (through Cesium ion or with a Google key) with the Draco decoders of `www.gstatic.com`.
These calls send the place of the map anchor of the page. With no network the page shows no
terrain and no imagery.

Security. `foxglove_bridge` has no access check: a client of its websocket can read and write
each topic, call each service (for example `/fcs/plant/reset`) and read and set each parameter
of each node. By default it listens on 127.0.0.1 only (the launch argument `bridge_address` of
`desk.launch.py`), so only the processes of this machine can connect. A web page in a browser of
this machine is such a process: the bridge does not check the `Origin` of a websocket (a probe with
`Origin: http://evil.example` got `serverInfo`, `foxglove_bridge` 3.6.0, 2026-12-18), and it has no
parameter that limits the origins. Thus any page open in a browser on this machine can connect to
`ws://127.0.0.1:8865` and get the same access. The bridge has the parameters `capabilities`,
`client_topic_whitelist`, `service_whitelist` and `param_whitelist`, which limit what a client
can do; `desk.launch.py` keeps their defaults. The default capabilities include `clientPublish`:
any page on this machine can publish `/fcs/actuators/command`, `/tf` or `/fcs/scene` (the page of
the desk publishes nothing yet). Stop `hs desk` when you do not use it, and while it
runs, do not open pages that you do not trust in a browser of this machine. To open the bridge to
other machines, give the address: `hs desk <craft file> --bridge-address 0.0.0.0` (default
127.0.0.1; these are the two values, any other address is refused with one line). The address
0.0.0.0 gives one line of warning. The page of
`hs desk` stays at 127.0.0.1 and connects to the bridge there. For a page on another machine,
serve `desk/web/build` from this machine with a file server and open it with
`?port=<bridge port>` (the page connects to the bridge at the host of its own URL; not tried).
Then each host that reaches this port gets that
access with no password. Do it only on a network that you trust.

## Importers

A craft file reads its outside files with `hs.FoilFile` (a Gomboc `.foil` file) and
`hs.SolidFile` (the solids of a STEP file); the readers below are under them.

- Gomboc `.foil` files: `hydrosandbox.importers.gomboc.read_foil` reads the laws and the
  sections of each element, in the axes of the file. It needs numpy only.
- STEP files: `hydrosandbox.cad.open_step(path, placement)` opens a file placed by an `hs.Placement`
  (below) and gives a session: the solid table, the exact cut of a solid by a plane, and the
  distance of a point to the faces, in body axes and metres. `hs.SolidFile` cuts the parts of a
  craft from it (see "A part cut from a solid"). `hydrosandbox.cad` needs the CAD kernel:
  OpenCascade through the Python package `OCP`, from the pip wheel `cadquery-ocp-novtk` (its
  metadata says Apache-2.0; OpenCascade is LGPL-2.1 with its exception). The wheel carries other
  libraries under their own licences (FreeImage, LibRaw, OpenEXR, libgomp and others, in
  `cadquery_ocp_novtk.libs`); they were not checked one by one. The kernel is optional: `pixi
  install` installs it, and with pip it is the extra `cad`. Only the module
  `hydrosandbox.cad.kernel` imports it, inside its functions, so `import hydrosandbox` works without
  it.

## Outside files: placement and references

`hs.Placement(at_m=(0.0, 0.0, 0.0), axes=hs.Axes.BODY, unit="m")` is the one way to place an
outside file (a reference, a STEP file of the CAD session, a Rhino export). Its axes and its place
are against the axes of the craft file. `unit` is the unit of the file (`mm`, `m` or `inch`).
`axes` names the axis of the file that is the x, y and z axis of the craft file; the default is
the identity, a file in the axes of the craft file. Axes that are not a rotation are refused.
`at_m` is where the origin of the file is, in metres, in the axes of the craft file. A point `p`
of the file is at the point `turn(axes, unit_m * p) + at_m` of the craft file, turned by index
and sign. A craft in other axes turns each placement to body axes when it is made: it composes
the two turns (file to craft file, craft file to body) by index and sign and turns `at_m`; the
turned placement has the mark of the turn, and a second turn of it is refused. Out of a craft (the
CAD session, `hs cad solids`, a list of references) the axes of the craft file are the body axes.
A `.foil` file (`hs.FoilFile`) has its own rule: its axes are fixed by the format against the
boat, so a craft turns its `at_m` only.

`hs.Reference(path, placement=hs.Placement(), *, measure=True, match=None, deflection_m=None)` is
a reference of a craft: a STEP, STL or Rhino file to measure the built parts against. With no
placement the file is in metres, in the axes and at the origin of the craft file. Its name is the
stem of its path. A relative path is from the folder of the Python file that makes it. It reads
the SHA-256 of the file when it is made; the reader refuses a file that changed after that.
`match` gives, for a part, the groups of the file that it is measured against (`#2` for a second
group of one name; an empty list: not measured). `hs.Craft(..., references=[...])` holds them,
each with its own name and with its placement turned against the body axes; their document and
the references layer of `craft.ids` hold them (the path is in the whole id only). A craft with no
reference has no `"references"` key in its document. `hs.reference.read(reference)` gives a
`hs.reference.ReferenceMesh`: the triangles of the file in body axes and metres.

`hs.Hull(name, path, placement=hs.Placement())` is a hull body: one closed STL mesh that the water
can touch, fixed to the body. `hs.Craft(..., hulls=[...])` holds them, by the rules of the
references; they are in the `hull` layer of `craft.ids`. Two hulls can have one file. `hs hull
<path>` makes the station tables of each hull (one hull of the MiniPOC or the POC: about 15 s with 8 workers) and keeps
them. A free flight then has the contact of the hulls with the water: see "The hulls in the
water" below. `stern_edge_x_m` ends the hull at a sharp edge of a flat bottom (m forward of the
origin of the file): what is behind it has no water load, and the static pressure on the bottom
then has its backward part, `lift tan(trim)`, with the bow up. `wave_drag=True`
gives a slender hull, such as a hull of a catamaran, the drag of the waves that it makes (not with
a `stern_edge_x_m`); `hs hull` then makes one more table, in about 5 s. A captive case, a
prescribed march, a trim and `linearize` do not read a hull.

**The hulls in the water.** `hs.build(..., store=...)` with a store that has the tables of each
hull, and a solve with a free surface, gives flights whose hulls touch the water. Each step of
`advance` then gives `out.hulls`: for each hull an `hs.HullContact` with `wrench_body` (N and N m
about the body origin, body axes), `immersion_m` (each station) and `clearance_m` (how far the
lowest station is above the water; negative in it). A step with a hull in the water has the
health line `hull_in_water`. With a missing table no flight starts: `sim.state`, `sim.rest_state` and
`hs.plant.Run` raise `hs.MissingHullTables` with the command that makes the tables. For a flight
without hulls give `hs.build(..., hulls=False)`; then, and with `free_surface="none"`, each step has
the note `hull_not_in_flight` and the hulls give no force. A flight with dry hulls is bit-equal to a flight
with no hulls. The load is a strip method (`hydrosandbox.hull.forces`): the weight of the
displaced water, the momentum of the water (slamming, lift from forward speed), friction and side
drag. A hull with `wave_drag=True` (the MiniPOC and the POC) also has the drag of its waves in steady
motion (`hydrosandbox.hull.wave`). Its drag is then within about 6 % of the CFD (median) at a
Froude number on the wet length of 0.6 to 1, 20 % off below 0.6, and 22 to 27 % too low above 1
(`docs/validation/hull.md`). The first
touch depends on the length of the step: use the mean over 4 steps, not one step.

**A flight from rest.** The wake of a march has no reliable load near zero speed. With
`hs.Solve(straight_wake_below_ms=1.0)` a flight has, below that forward speed, a straight wake that
is new at each step, and the wake of a march above it; it goes back at 0.8 times the speed.
`sim.rest_state(height_m=..., pitch_rad=...)` gives the state of the craft at rest. At 0 m/s and
backward the foils have no load from the flow, only their added mass. Each such step has the
health line `straight_wake`. The limits and the measured values are in `hydrosandbox.sim.low_speed`.

In a flight with section tables and a free surface, a strut or a foil half can ventilate: air goes to
its low-pressure side and its load falls. The model is off by default; `hs.Solve(ventilation="on")`
turns it on. A strut starts when its angle to the water is above 21 degrees (above about 16 m/s the
limit is lower), and the air stays down to a much smaller angle. A foil half starts at its tip when the
tip is more than 0.3 chord out of the water, the heel is below 45 degrees and its angle to the
zero-lift line is above `1.3 (2 + 78 / Fr_c^2)` degrees (`Fr_c = U / sqrt(g c)`; about 5 degrees at 7 m/s
with a chord of 0.125 m). It also gets the air of a strut that is ventilated down to the foil, on the
side of that air. A tip that is near the surface or a little out of the water starts by two
conditions: air reaches its tip vortex (`reach` above 1: the tip is less than `0.1 Fr_c C_L` chords
under the surface), and the angle to the zero-lift line is above 9 degrees. **The start is a best
estimate for a clean, smooth surface, not a safe limit.** So `outputs.ventilation` gives three
numbers for each strut and foil half, beside the air, the wet load and the air path:

- `start_ratio`: the angle over its start limit, for a clean, smooth surface. Above 1 the air starts,
  if there is a path and the air can stay. Below 1 a rough or damaged surface can start too.
- `stay_ratio`: above 1, air can stay if something starts it (a rough or damaged surface, a wave,
  spray). Most turns are in this range.
- `reach`: above 1, air can reach the tip vortex of a foil half. It has no effect on the load below
  9 degrees; the health line `ventilation_near` says it one time for each approach.

Each value is an `hs.UnitAir`. A start gives the health line `ventilation_started` and a return
`ventilation_ended`, with the cause. `ventilation_wet_fault` says that the second flow, which gives the wet load of
a part with air, has a fault: that part can then return too early. While a part has air, a step takes
about two times longer, because of this second flow.

**You can start the air yourself**, to see its effect where the model predicts no start:

```py
start = hs.StartAir("elevator_port port half")   # a name of sim.air_units; side="upper" or "lower"
if sim.air_refusal(state, start) is None:        # else the reason, for example: it has air
    outputs = sim.advance(state, command, start_air=start)
```

With no `side` the air goes to the low-pressure side (`sim.air_sides` gives the words of the two
sides). The air then stays or goes away by the rules above, and `UnitAir.by_user` is True until it is
gone or the rule starts the unit again. **It is not a prediction of a start.** The air of a foil does not go to its strut: start that
one too, in the next step. The ROS plant has the launch argument `ventilation:=on` and the service
`/fcs/plant/start_air` (`ros/README.md`), and the desk has a button for it (`desk/web/README.md`).

The limits of the model:

- Rough surface: coarse sand halves the start angle or more. It is not in the model.
- Scatter: a factor of 1.24 on the start angle of smooth struts, and of 1.5 on the speed of the return.
- Waves: a start in waves was measured 2 to 7 degrees earlier. The rule reads the angle and the depth
  in the wave, not its disturbance.
- The start at a tip near the surface is a law of calm water from few points (59, 53 correct). It
  predicts no start below 9 degrees, and sailors report such starts at sea.
- An aft foil starts early (its angle has no downwash).
- The wet load has an error of -79 to +65 % against the tests, and to +265 % with cavitation. It does not change
  with `Fn_h`; the measured one does.
- With air only the lift changes, not the centre of pressure.
- For a section thicker than 12 % the load with air has one test (a 17.5 % strut). The struts of the boats
  here have 16 to 18 %.
- Cavitation is only in the start limit of a strut.

The checks are in `docs/validation/ventilation.md`.

**The cavitation warning.** `hs.build(..., store=..., cavitation=True)` adds two health lines to the
steps of a flight, for each strut and foil part: `cavitation_starts` (the pressure on a strip goes
below the vapour pressure) and `cavitation_lift_may_fall` (the vapour can cover so much of the
low-pressure side that the lift falls). **It changes no force: the simulator has no loads with
cavitation.** The second line is an estimate, from a rule of the Navy that did not pass its test
here. The line `cavitation_not_known` says that the lift of a strip is outside the table. The build
needs section tables, a free surface and the cavitation tables in the store; when a table is
missing, the error gives the `make-tables` command. The warning is off by default, and it changes no
id, so a trim made without it is good with it. It costs about 0.25 ms for each step. It does not see
the tip vortex, the junctions, the pods, the propellers and the gap of a flap. The ROS plant has the
launch argument `cavitation:=on`. The design and the checks are in
`docs/superpowers/specs/2026-12-28-steady-cavitation-design.md`, section 17.

**A "what if" loss of lift by cavitation.** `hs.build(..., cavitation=True, cavitation_loss="64A309")`
(or `"16-309"`) makes each strip lose the part of its lift that the foil of that test lost at the
same `K / K_fall`. **It is not a prediction**: no source supports the curve on another section, and
twelve rules that tried it are a miss. Use the two curves to see if the boat and its controller are
sensitive to a loss of lift. It acts only in the steps of a flight: a trim, a captive case and a
linear model stay wet. The hinge moment of a flap does not have the change. The line
`cavitation_loss_what_if` gives the lift that a part loses. The ROS plant has the launch argument
`cavitation_loss:=64A309`. The design and the checks are in
`docs/superpowers/specs/2026-12-29-cavitation-what-if-design.md`.

`hs.reference.distances(craft, mesh, tolerance_m=...)` measures each foil, strut and pod of the
mesh against the references of the craft. With a craft, a foil or a strut that `match` does not
name is measured against each group whose name is the name of an element of the part, when the
file has one; else against all groups. A list of references in the place of the craft has no
parts: `match` only. `hs.export.rhino.write(craft, mesh, path, placement=...)` writes the
built craft in the axes and the unit of a placed file. A placement of `craft.references` is used
as it is; a placement with no mark of the turn is against the axes of the craft file, and the
export turns it one time.

## Failures

A run file can plan failures: a thing of the boat stops to do its work at a given time.

```py
run = dataclasses.replace(run, failures=(
    (10.0, hs.plant.Failure("prop_port", "off")),))   # at 10 s, to the reset
```

- An angle can stay (`hold`) or go to an end of its travel (`low`, `high`).
- A propeller can keep its speed (`hold`), stop (`off`) or go to its largest speed (`high`).
- A sensor can give no samples (`silent`) or repeat its last value (`frozen`).
- The model of the actuators can have its own failures (`Drive.failures`). The hydraulics of the POC have:
  `<thing>_enable` `off` of a flap, a rake or a yaw (its servo valve goes to its spring position: a flap and a
  rake go to their less-lift ends, a yaw stays near its angle), `pump` `off`, and `valve_low` or `valve_high`
  of a flap, a rake or a yaw (its servo valve is driven open; `<thing>_enable` `off` stops it).

`Plant.failure_modes` gives the names and the modes of a run. In these texts a thing is a joint, a flap,
a moving panel, a propeller, a sensor or a part of the hydraulics.
Things with one command have one actuator and fail together. The list is that of the HSC Code of the
IMO; the modes of a sensor are a choice. The ROS plant has the service `/fcs/plant/fail`
(`ros/README.md`) and the desk has a button (`desk/web/README.md`). The flights of the POC with each
failure, and what the model leaves out, are in `docs/validation/failures.md`.

## Vessels

The folder `vessels/` holds real craft. It is not part of the `hydrosandbox` wheel. A craft
folder holds `assets/`, the source files (see `assets/SOURCES.md`); the craft file
`<craft>.py`, which `hs.load` reads; and `project/`, the saved project that
`vessels/projects.py` writes from the craft file. The projects of the typed crafts of stage 2
(that their deleted `define.py` wrote), with their section tables, are frozen in
`tests/data/crafts/`.

- `vessels/minipoc/`: the MiniPOC, a 2 m foiling catamaran with 7 lifting parts, from its two
  Gomboc `.foil` files, its propeller CFD curve and the numbers of the Gomboc project
  (`vessels/minipoc/minipoc.py`).
- `vessels/kitefoil/`: a kitefoil with 3 lifting parts (front wing, stabiliser, mast) cut from
  the solids of one STEP file at the origin of the file, and a fuselage by numbers; its mass data
  comes from an earlier project (`vessels/kitefoil/kitefoil.py`).
- The MiniPOC and the POC have the parameter `full_band` too: 0 (the default) is the solve of the
  flight, 1 is the solve of a take-off from rest (MiniPOC 1.0 to 8.0 m/s, POC 2.0 m/s to 35 kt; below
  that the straight wake). The run files `vessels/minipoc/plant_take_off.py` and
  `vessels/poc/plant_take_off.py` start with the hulls on calm water. They need the drag tables of
  that solve (`scripts/make_tables.py`) and the hull tables (`hs hull`). The flights are in
  `docs/validation/hull.md`, section 10 (`scripts/boat_take_off.py`).
- `vessels/sifly/`: the SiFly, an eFoil board with one mast, a T main foil, a pod with a
  propeller and an elevator with two moving panels (`vessels/sifly/sifly.py`). The board is a hull
  body: a flight needs its tables in the store (`hs hull`). The parameter `elevator_way_a` chooses the elevator (0, the
  default: one welded foil with the moving panels `elevator_p` and `elevator_s`; 1: three foils
  not joined, the panels on joints), and `full_band` chooses the solve (0: 5 ms, 4.0 to
  11.2 m/s; 1: 2.5 ms, 4.2 to 15 m/s; 2: the take-off from rest, 5 ms, 1.0 to 11.2 m/s, slower
  than real time below about 4 m/s). The run file `vessels/sifly/plant.py` needs `HS_STORE`,
  a store with the kept drag tables of the SiFly. It has 19 states: the true state (x0 to x12),
  the two panel angles and the shaft speed (x13 to x15) and the applied commands (x16 to x18,
  `"<control>.applied"`), and 3 controls; controller period 50 ms.
- `vessels/poc/`: the POC, a foiling catamaran of 30 t (two hulls, Gomboc `BaseBoat.bic:36`;
  length 15 m, "estimated" in Gomboc `Parameters.bic:60`) with 7 lifting parts (a front foil
  with two flaps and two struts; two aft units, each an elevator and a rudder on a yaw joint
  that carries a rake joint), two propellers and two pods, from its two Gomboc `.foil` files
  (byte copies, clone head 4be11b2, beam C), its propeller CFD curve and the numbers of the
  Gomboc project (`vessels/poc/poc.py`). Its two hulls touch the water in flight when the store has
  their tables (`hs hull vessels/poc/poc.py --kept <folder>`; `docs/validation/hull.md`, section 7).
  The solve has a step of 12.5 ms, a band of 15 to 35 kt and the kept section tables. The run file
  `vessels/poc/plant.py` needs `HS_STORE`, a store with the kept section tables of the POC. It
  has 21 states (the true state, the angle of each flap and joint and the speed of each
  propeller) and 8 controls; controller period 50 ms. The record is
  `docs/validation/poc_craft.md`; the record of its flights with the FS2 controller is
  `docs/validation/poc_loop.md`. The run file `vessels/poc/plant_hydraulic.py` is the same run,
  but the Hopsan model of the hydraulics (`vessels/poc/hydraulics/`, Linux x86-64 only) moves the
  flaps, the rakes and the yaw joints in place of their lags. The sheets of the model have
  placeholders, so the run does not show the performance of the boat. The record of its flights
  with the actuator loop of 2026-12-23 is `docs/validation/poc_actuator_loop.md`: the commands of
  `lqi` do not oscillate in the flights flown (calm water, 25 kt, turns up to 6 deg/s). Its summary
  has the limits. `docs/validation/poc_hydraulics.md` is the record of the loop before it, with which
  the commands oscillated. The two run files share `vessels/poc/trimmed.py`.

```bash
pixi run python -m vessels.projects            # write vessels/*/project/ from the craft files
pixi run hs check vessels/minipoc/minipoc.py  # each gate (or the folder vessels/minipoc/project)
pixi run hs check vessels/kitefoil/kitefoil.py --kept build/kitefoil   # cuts: about one minute
pixi run hs cad solids vessels/kitefoil/assets/V05_final_view_003_clean2.STEP \
    --unit mm --axes "-x,+y,-z"
```

## Known limits

No longer checked by a test since 2026-12-04 (the owner's decision, the test diet; the records
of the values stay):

- The two-engine flight of the inviscid boat, and the outside push (`outside=`) on the two
  engines. The two engines still fly the propelled viscous boat the same
  (`tests/sim/test_advance_force_balance.py`).
- C1 of design 19.31 (the settled load is smooth in the rake) on the reference wake code. The
  GPU engine still has the test (`tests/validation/test_free_wake_craft.py`).
- Rules D and E of design 19.23 by a live march of the reference against the captive solve, and
  record item 9 (the elevator load behind the front foil) by a live march. The bands of record
  item 13 still read the record (`tests/validation/test_junction.py`), but the record is made
  with no free wake (`free_wake_m=None`): rules D and E in a march with the default free wake of
  design 19.31 are not checked.
- The reference-engine flight keys of the baseline for `user_boat` and `mass_on_joint`, and the
  reference-engine viscous flight of `reference_boat`. The reference flight of `reference_boat`
  stays. The two crafts keep a flight on the GPU: the trim, the Jacobian, the linear model and
  the march of the removed keys (5 steps with 0.02 rad added to a command of the trim, the joint
  loads after steps 1 and 5). The two marches and the Warp keys of `mass_on_joint` were added
  on 2026-12-04 (`tests/baseline/rulings.md`).
- The kept trim on the reference engine in a second process: no test makes, keeps and reads
  back a whole trim on the reference engine. The GPU engine still has the test
  (`tests/sim/test_kept_trim.py`, the second process reads the trim of the craft S).
- The record of the free-wake wing with 8 rings (a half time step); it asserted only finite
  numbers. Its numbers stay in `docs/validation/stage2a.md` (section 15c).

Other limits:

- A moving panel (`hs.MovingPanel`) turns the normals of its rings only (a small-angle rule).
  Its corners, its trailing edge and the start of its wake stay at 0 degrees, and the panel
  stays welded to the fixed part of the foil at each angle. At 20 degrees the trailing edge of
  a panel root is about a quarter of its chord from its real place. No source gives the error
  (SiFly design 8.5, limit L1).
- The hinge moment of a moving panel is the potential moment of the lattice about the pivot
  line only; no viscous table gives it (SiFly design F10, limit L14).
- A captive case with a rotation rate depends on where the body origin is: its straight wake
  runs along the velocity of the body origin (both engines, by a reading of the code; measured
  on the reference engine only). A move of the origin of the MiniPOC by 0.86 m moves the loads
  at the rates of the baseline by up to 0.00336 of the force (`docs/validation/stage3.md`,
  result 1). A trim has no rate. Kept so (decision of
  2026-12-07).
- A part cut from a solid: a section that is truly thicker aft than at its nose (a wedge, a
  blunt base, a plate with a long bevel at the nose and a square tail) is refused by the
  round-nose check of the cuts, with no way out.
- A shape asked before the craft is made (for example `eta_at` in a craft file): a `.foil` part
  reads its `at_m` as body axes, a part cut from a solid reads the axes of the craft file. In a
  craft file in other axes, ask the shape on the part of the craft (`craft.part(name)`).
- A part cut from a solid: the gate `source_distance` is one-sided. It measures the blend
  against the solid, and does not see a part of the solid outside the blend at the trailing
  edge: an edge miss up to 1.5 x the limit can pass.
- A saved project of a craft with a `.foil` part holds the path and the SHA-256 of the file,
  not its laws: it needs its `.foil` files (read from the parent of the project folder, or from
  `files_from=` of `hs.Project.load`).
- The default strip rule (`least_strips` 16) is not converged on the front foil of the MiniPOC:
  the vertical force of the typed craft moves by 14.5 N (1.28 %) from the rule to 64 strips
  straight ahead, and still by 3.9 N from 48 to 64 strips. The difference of step 1a of the
  record (the spline parts of the two `.foil` files) to step 0 (the typed craft) falls from
  18.5 N at the rule to 1.96 N with 64 strips on the front foil (the moved case).
  The side loads of the two front struts follow the front foil, not the struts
  (`docs/validation/stage3.md`, result 2).
  The default strip rule is not converged: the vertical force of the typed MiniPOC moves 14.5 N
  (1.28 %) from the default rule to 64 strips straight ahead. The strut differences do not fall
  after 32 strips (moved, port strut). Kept so (decision of 2026-12-07).
- The kept drag tables: an airfoil with two hinge places is refused (see "The drag tables
  step").
- The fuselage of the kitefoil is a body of revolution with the area of the CAD section at each
  station. The CAD solid is not round aft, so a point of the CAD surface is up to 11 mm from
  the loft. No gate judges a pod.
- The gates `ring_aspect` and `step_ratio` judge the mean of the part. Their messages give the
  smallest and the largest local value, and `hs describe` shows the local step ratio. Over the
  speed range of each saved craft, the local step ratio goes from 0.51 to 2.50 on the kitefoil
  wing (mean 0.65 to 1.08) and from 0.54 to 2.93 on its stabiliser; on the MiniPOC elevators
  from 0.66 to 2.80 (mean 0.89 to 1.58).
- The kitefoil wing between its end stations has 0.7 % less projected area than the CAD and
  99.0 % of the CAD span (the end stations are 0.005 of the span inside each tip). Its lattice
  has 1.4 % less area than the CAD and 97.3 % of the span: the outermost ring edges are a free
  tip width inside the end stations (`walree1999` §2.5).
- The speed range of each saved craft is the range of its use, inside the limits of the
  `step_ratio` gate at its time step (5 ms): 4.5 to 8.0 m/s for the MiniPOC (the speed sweep of
  the old simulator), 3.0 to 5.0 m/s for the kitefoil (about the tank speeds 3.5 and 4.0 m/s).
- A bend whose two sides are swept the same way along the span is not exact for a part made
  from nominal airfoils (written by hand, or made by a script from nominal sections as the
  MiniPOC, which has no bend): each side is not the prism of its own section. For a 10 degree
  kink of a wing swept 30 degrees, the error is 4.3e-3 of the chord. A part cut from a solid has
  no such error at its stations: each station is a cut of the solid. The docstring of
  `hydrosandbox.definition.typed_shape` gives the rule and more numbers.
- The reference engine is slow: a trim of the reference boat with a radar and the section
  tables of `tests/data/tables/boat` given by hand (the small craft of the test of K0) takes
  162 s on it, and 1.0 s on Warp.
- No `hs` command writes the saved project of a craft file (this command waits for a decision
  of the owner): `pixi run python -m vessels.projects` writes those of `vessels/`.
  `hs new-reference` writes the project of the reference boat only.
- `hs project types` does not exist: no meaning of it for a craft file is stated.

The limits of the kept results (see "Kept results and the store"):

- An id holds 9 significant digits: two crafts or solves that differ below the 9th digit have
  one key and share each kept result.
- A kept mesh, trim, linear model and case result holds the code id in its key: each change of
  the package source makes each of them out of date, and the next run makes them again. The
  code id is made when the package is imported: an edit of the source while a process runs can
  give a result whose code id names other code.
- A package with no readable source (code id `"no-source"`) keeps no result and reads none.
- The platform is in each key of a trim, a linear model and a case result: two GPUs of one
  model with one driver and one Warp version give one key. The platform of the reference
  engine is the numpy version only: not the count of OpenBLAS threads, the BLAS build or the
  CPU. A kept reference result read at another thread count has other last bits than a cold
  run (153 to 158 flight values of one craft differ between 1 and 24 threads), and `hs.status`
  says "current".
- A craft with a part cut from a solid: that a kept result equals the cold result by bits is
  not proved. A cut near a seam can depend on the cuts made before it in one session, so the
  shape id does not fix the bits of the mesh; the test of K0 holds no solid craft.
- A mesh is kept in memory only: each new process makes it again. A kept mesh given to another
  call holds the solve and the parts of that call and shares the arrays of the kept mesh.
- The result of a captive case is not kept.
- The memory of a store holds 16 keys of each kind of `hs.store.NEW_KINDS`: a larger study
  reads the others from disk (a mesh: makes it again). The bound is a count, not bytes: a kept
  case result of the MiniPOC is about 15.6 kB a step in memory.
- The store never removes a file: the entries of an old code id and the `*.tmp` files of a
  killed process stay in the folder.
- A linear model has the key of its trim, with no actuation id: an open point of design 6.7 for
  the owner.
- A trim of another simulator with the same ids is taken and made again on the simulator that
  asks: `sim.state`, `sim.linearize` and `sim.linear_model` of a craft with another time
  constant accept it.
- Two solves whose mesh settings differ below the 9th digit share a kept mesh, and `hs.build`
  refuses that mesh for the second solve: make its mesh with no store.
- `hs.sensitivity` refuses a parameter that no trim reads (only the actuators, the sensors or
  the references read it): its derivative is 0 by definition.

## Conventions

- Body axes: x forward, y starboard, z down. World axes: north, east, down.
- SI units. A field name carries its unit: `mass_kg`, `chord_m`, `limits_rad`.
- Angles in radians.
- A joint angle is positive by the right-hand rule about its declared axis.
- Part coordinates are in the axes of the craft file at zero joint angles: the body axes, or the
  axes of `hs.Craft(axes=...)`, which the craft turns to body axes. The joint or the mount of a
  part (`on=`) moves it: the joint angles give the pose that moves a point of the part.
- Sections go along the span, from the first section to the last. The section plane holds the
  body x axis and is normal to the lateral direction `m` of the section: the direction to the
  next leading edge with its x part removed, the bisector of the two sides at a bend. The upper
  side is the chord direction x `m`: list a foil from port to starboard to have its upper side
  up. Where a part bends, the two sides meet in a mitre. Between two sections the surface is
  ruled, so two different airfoils blend along the segment.
- Twist and flap angle: right-hand about `m`, in the section plane. A positive value moves the
  trailing edge toward the lower side.
- `hs.CONVENTIONS` holds these rules as text, with the ring winding of `hs.LatticeMesh`.

The ParaView files use display axes, z up. `index.json` names this frame.

## Documents

- The guide to write a craft file, with the studio and the editor link:
  `docs/write-a-craft.md`.
- Design: `docs/superpowers/specs/2026-11-19-simulator-design.md`.
- Design of the craft file: sections 6 and 7 of
  `docs/superpowers/specs/2026-12-01-craft-in-python-design.md`.
- Design of the studio: section 8 of
  `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (the studio as a viewer of a
  craft file), and the editor link (`hs lsp`):
  `docs/superpowers/specs/2026-12-05-editor-link-design.md`. The look and the layout come from
  `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md`. The workbench design
  `docs/superpowers/specs/2026-11-28-studio-workbench-design.md` is history.
- The ROS plant node (stage 7; `hydrosandbox.plant` and `ros/`): `ros/README.md`; design
  `docs/superpowers/specs/2026-12-15-ros-node-design.md` (section 11, "Built"); the record of its
  gates `docs/validation/plant_node.md`.
- Interface summary, one line for each public name: `docs/interface.md`. Make it again with
  `pixi run python scripts/interface_summary.py`.
