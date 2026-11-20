# hydrosandbox

`hydrosandbox` (import as `hs`) is the definition and mesh side of a simulator for hydrofoil
craft. You define a vessel as typed parts: rigid bodies, point masses, foils with flaps,
struts, pods, servos, shafts, propellers and height radars. The coordinates of each part are
in body axes at zero joint angles. A frame tree with fixed and revolute joints moves the parts;
it does not place them. A mesh plan sets the vortex-lattice size of each lifting
part. `hs.mesh` makes the lattices and the lofts and runs eight build gates, and a ninth when
the project has an import report: the distance of each imported part to its source surface
(`source_position`). A gate reports a fault; it does not repair the mesh. The mesh goes to
ParaView files.

This stage has no flow solver. It computes no forces and runs no simulation.

## Install and test

pixi is the only package manager. Python is 3.14.

```bash
pixi install
pixi run test       # pytest, under one minute
pixi run typecheck  # basedpyright
pixi run lint       # ruff
```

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

## The `hs` command

A project is a folder with `vessel.json` and `mesh_plan.json`, and `import_report.json` when an
importer made the vessel. Add `--json` to a command to get
one JSON document. The exit code is 0 on success, 1 when a gate fails, and 2 on another error (a
definition error, a usage error, or a file or folder that cannot be read or written).

- `hs new-reference <folder>`: write the reference boat project into `<folder>`.
- `hs describe <folder>`: print the parts, the frames, the controls, the signals, the mesh plan
  and the import report.
- `hs check <folder>`: make the mesh and print one line for each gate and part. With an import
  report, `source_position` gives the distance of each imported part to its source.
- `hs mesh <folder> --out <out>`: write the ParaView files (`.vtp`) and `index.json` into `<out>`.
  When a gate fails, it prints the gate report and writes no file.
- `hs mesh <folder> --out <out> --pictures`: also write four PNG pictures (needs `pvpython`).
- `hs project types <folder>`: print a Python module with a typed class for the parts.

Run them with `pixi run`, for example `pixi run hs check boat`.

## Vessels

The folder `vessels/` holds real craft. It is not part of the `hydrosandbox` wheel.

- `vessels/minipoc/`: the MiniPOC, a 71 kg foiling catamaran, from its two Gomboc `.foil` files
  and the numbers of the simulator that flies it today (fcs-sandbox2). `define.py` makes the
  vessel, its mesh plan and its import report; `assets/` holds the source files (see
  `assets/SOURCES.md`); `project/` is the saved project.

```bash
pixi run python -m vessels.minipoc.define   # write vessels/minipoc/project/
pixi run hs check vessels/minipoc/project   # each gate, with source_position
```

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
