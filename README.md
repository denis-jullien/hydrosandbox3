# hydrosandbox

`hydrosandbox` (import as `hs`) is the definition and mesh side of a simulator for hydrofoil
craft. You define a vessel as typed parts: rigid bodies, point masses, foils with flaps,
struts, pods, servos, shafts, propellers and height radars. Every part is given in body axes at
zero joint angles. A frame tree with fixed and revolute joints moves the parts; it does not
place them. A mesh plan sets the vortex-lattice size of each lifting part. `hs.mesh` makes the
lattices and the lofts and runs the build gates. A gate reports a fault; it does not repair the
mesh. The mesh goes to ParaView files.

A foil or a strut is a list of sections along the span. The section plane holds the body x axis
and follows the local span direction. Where a part bends, the two sides meet in a mitre. Between
two sections the surface is the straight-line loft of the two sections.

Two importers bring real craft into this definition: a reader of Gomboc `.foil` files and a CAD
session that reads STEP files. The folder `vessels/` holds two craft made with them.

This stage has no flow solver. It computes no forces and runs no simulation.

## Install and test

pixi is the only package manager. Python is 3.14.

```bash
pixi install
pixi run test       # pytest, under one minute
pixi run test-cad   # the tests that open the real STEP file; about 200 s
pixi run typecheck  # basedpyright
pixi run lint       # ruff
```

`pixi run test` does not run the slow CAD tests (marker `cad_slow`); `pixi run test-cad` runs
them, with the other tests of `tests/cad/` and `tests/vessels/test_kitefoil.py`.

The tests that read back the files and write the PNG pictures need `pvpython` (ParaView) on the
path. If it is not there, these tests are skipped.

## Use from Python

```python
import tempfile
from pathlib import Path

import hydrosandbox as hs

vessel = hs.reference_boat()
plan = hs.MeshPlan.for_vessel(
    vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0)
)
mesh = hs.mesh(vessel, plan)  # raises hs.GateFailed if a gate fails
print(mesh.report.table())

with tempfile.TemporaryDirectory() as folder:
    files = hs.export.paraview(mesh, Path(folder) / "vtk")
    print(f"{len(files)} files written")
```

A part is a key: `plan.of(vessel.parts.front_foil)` and `mesh.of(vessel.parts.front_foil)`
take the part object, not its name. `pixi run python examples/reference_boat.py` prints the
description of the reference boat.

A saved craft loads with `hs.Project.load`. Run this from the root of the repository:

```python
import hydrosandbox as hs

project = hs.Project.load("vessels/minipoc/project")
mesh = hs.mesh(project.vessel, project.plan, import_report=project.import_report)
print(mesh.report.table())  # with a source_position row for each lifting part
```

`pixi run python examples/saved_craft.py` prints the description and the gate table of the two
saved craft.

## Gates

`hs.mesh` runs eight build gates on each lifting part: `loft_volume_positive`,
`loft_min_thickness`, `chordwise_min`, `ring_aspect`, `ring_min_width`, `junction_clearance`,
`normals` and `step_ratio`. A pod has the gate `loft_volume_positive` only.

When the project has an import report, a ninth gate runs: `source_position`, the distance of
each imported lifting part to its source surface (the `.foil` laws or the CAD faces), measured
in two directions. Its limit is 1 % of the mean chord of the part. This limit is a first
setting of a mesh guard, not a value from a source. The gate also fails when the part changed
after the report measured it.

## The `hs` command

A project is a folder with `vessel.json` and `mesh_plan.json`, and `import_report.json` when an
importer made the vessel. A project made from a STEP file also has `cad_binding.json`: which
solid makes which part. Add `--json` to a command to get one JSON document. The exit code is 0
on success, 1 when a gate fails, and 2 on another error (a definition error, a usage error, or a
file or folder that cannot be read or written).

- `hs new-reference <folder>`: write the reference boat project into `<folder>`.
- `hs describe <folder>`: print the parts, the frames, the controls, the signals, the mesh plan
  and the import report.
- `hs check <folder>`: make the mesh and print one line for each gate and part. With an import
  report, `source_position` gives the distance of each imported part to its source.
- `hs mesh <folder> --out <out>`: write the ParaView files (`.vtp`) and `index.json` into `<out>`.
  When a gate fails, it prints the gate report and writes no file.
- `hs mesh <folder> --out <out> --pictures`: also write four PNG pictures (needs `pvpython`).
- `hs project types <folder>`: print a Python module with a typed class for the parts.
- `hs cad solids <file> --unit <u> [--axes "-x,+y,-z"] [--origin "0,88,0"]`: print the solid
  table of a STEP file in body axes and metres: index, box, extent, volume and face count.
  `--unit` is the unit of the file (`mm`, `m` or `inch`). `--axes` names the CAD axes that are
  body x, y and z; `--origin` is the CAD point of the body origin, in the unit of the file. It
  needs the CAD kernel.

Run them with `pixi run`, for example `pixi run hs check boat`.

## Importers

The definition script of a craft uses an importer to make the parts in body axes, and writes an
import report: the source files with their SHA-256, the distance of each part to its source,
and notes on what was not imported.

- Gomboc `.foil` files: `hydrosandbox.importers.gomboc.read_foil` reads the laws and the
  sections of each element, in the axes of the file. It needs numpy only.
- STEP files: `hydrosandbox.cad.open_step` opens a file with its unit and a map of its axes to
  body axes (`hydrosandbox.cad.AxesMap`) and gives a session: the solid table, the exact cut of
  a solid by a plane, and the distance of a point to the faces, in body axes and metres. A
  `hydrosandbox.cad.Binding` says which solid makes which part; `hydrosandbox.cad.apply` makes
  the parts and `hydrosandbox.cad.deviation` measures their distance to the CAD surface.
  `hydrosandbox.cad` needs the CAD kernel `python-gmsh` (gmsh with OpenCASCADE), which is
  GPL-2.0-or-later. The kernel is optional: `pixi install` installs it, and with pip it is the
  extra `cad`. Only the module `hydrosandbox.cad.kernel` imports it, inside its functions, so
  `import hydrosandbox` works without it.

## Vessels

The folder `vessels/` holds real craft. It is not part of the `hydrosandbox` wheel. A craft
folder holds `assets/`, the source files (see `assets/SOURCES.md`); `define.py`, the
definition script; and `project/`, the saved project that the script writes.

- `vessels/minipoc/`: the MiniPOC, a 71 kg foiling catamaran with 7 lifting parts, from its two
  Gomboc `.foil` files and the numbers of the simulator that flies it today. Largest distance to
  the source: 0.405 mm on the front struts (limit 0.846 mm).
- `vessels/kitefoil/`: a kitefoil with 3 lifting parts (front wing, stabiliser, mast) and a
  fuselage, cut from one STEP file; its mass data comes from an earlier project. Largest
  distance to the source: 0.688 mm on the front wing (limit 0.885 mm); the stabiliser is the
  nearest to its limit, 0.541 mm against 0.571 mm.

```bash
pixi run python -m vessels.minipoc.define    # write vessels/minipoc/project/
pixi run python -m vessels.kitefoil.define   # needs the CAD kernel; about 150 s
pixi run hs check vessels/minipoc/project    # each gate, with source_position
pixi run hs cad solids vessels/kitefoil/assets/V05_final_view_003_clean2.STEP \
    --unit mm --axes "-x,+y,-z" --origin "0,88,0"
```

## Known limits

- The fuselage of the kitefoil is a body of revolution with the area of the CAD section at each
  station. The CAD solid is not round aft, so a point of the CAD surface is up to 11 mm from
  the loft. No gate judges a pod; the import report gives the distance.
- The gates `ring_aspect` and `step_ratio` judge the mean of the part. Their messages give the
  smallest and the largest local value, and `hs describe` shows the local step ratio. For
  example, the local step ratio of the MiniPOC elevators goes up to 3.58 while the mean is 1.63.
- The speed range of each saved craft is the range for which the gates pass at its time step
  (5 ms): 3.53 to 8.17 m/s for the MiniPOC, 2.29 to 8.23 m/s for the kitefoil.
- A bend whose two sides are swept the same way along the span is not exact for a part written
  by hand with nominal airfoils: each side is not the prism of its own section. For a 10 degree
  kink of a wing swept 30 degrees, the error is 4.3e-3 of the chord. An imported part has no
  such error at its stations. The docstring of `hydrosandbox.mesh.stations` gives the rule and
  more numbers.

## Conventions

- Body axes: x forward, y starboard, z down. World axes: north, east, down.
- SI units. A field name carries its unit: `mass_kg`, `chord_m`, `limits_rad`.
- Angles in radians.
- A joint angle is positive by the right-hand rule about its declared axis.
- Part coordinates are in body axes at zero joint angles. The frame of a part moves it:
  `vessel.frames.motion(frame, angles)` gives the pose that moves a point of the part.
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

- Design: `docs/superpowers/specs/2026-11-19-simulator-design.md`.
- Interface summary, one line for each public name: `docs/interface.md`. Make it again with
  `pixi run python scripts/interface_summary.py`.
