# Sources of the SiFly craft file

The craft file `vessels/sifly/sifly.py` takes its geometry from the SiFly definition of the
repository `fcs-sandbox2`, commit `e19fdcbfcbfeabb72bbe12199a04e15875283592` (branch ros-sim). In
this file and in the craft file, `P/` is the folder
`packages/fcs-vessels/src/fcs_vessels/sifly/` of that commit. Only the geometry definition of
`fcs-sandbox2` is used: no validation number, digitised point, citation or fitted number.

## The station literals

`MAIN_STATIONS`, `MAST_TOP` and `MAST_FOOT` of the craft file are the output of one run of the
clean-up code of `fcs-sandbox2` (`P/cad/cleanup.py`, `clean_main_stations` and
`clean_mast_stations`) on 2026-12-16. The run used copies of these files of the commit, read
with `git show e19fdcbf:<path>`:

- `packages/fcs-vessels/src/fcs_vessels/__init__.py`
- `packages/fcs-vessels/src/fcs_vessels/assets/__init__.py`
- `packages/fcs-vessels/src/fcs_vessels/assets/sifly/planform.json` (the scan; SHA-256
  `ee8da3ddb11793591f902f02401cabe077338abd663cc1d6e89595a7ed79934a`)
- `P/__init__.py`, `P/cad/__init__.py`, `P/cad/cleanup.py`, `P/cad/scan.py`

The command, in the default environment of this repository, with `<copy>` the folder that holds
the copy of `fcs_vessels`:

```
pixi run python -I -c "
import sys, hashlib; sys.path.insert(0, '<copy>')
from fcs_vessels.sifly.cad.cleanup import clean_main_stations, clean_mast_stations
m = clean_main_stations(); t = clean_mast_stations(root_z=0.7690561566472787)
rows = [(s['span_m'], s['chord_m'], s['x_le_m'], s['z_m'], s['twist_deg']) for s in m]
rows += [(s['z_m'], s['chord_m'], s['x_le_m']) for s in (t[0], t[-1])]
print(hashlib.sha256('\n'.join(','.join(f'{v:.10f}' for v in r) for r in rows).encode()).hexdigest())
"
```

`root_z` is `POD_NOSE[2]` of `P/definition.py:170-171`: the mast foot is carried to the axis of
the pod (`P/definition.py:174-178`). The clean-up gives 4 mast stations with one chord, one
leading-edge x and twist 0, so the craft file keeps the first (top) and the last (foot).

The digest is the SHA-256 of a text: one line for each row, rows joined by a line feed (no line
feed at the end), each value written with the format `{v:.10f}` (rounded to 1e-10), values
joined by a comma, UTF-8. The rows: the 15 rows of `MAIN_STATIONS` as `(y, chord, x_le, z_le,
twist_deg)`, then `MAST_TOP` and `MAST_FOOT` as `(z_le, chord, x_le)`. The rounding removes the
last bits, which can change between two environments.

station digest: `9dac6fe9678734377daaaeea9bae5f25610a4c83d460077e296f410c41f3add5`

The test `tests/vessels/test_sifly_file.py::test_the_station_digest` makes the same text from
the literals of the craft file and compares the digest with the line above.

## `e837.dat`

| item | value |
|---|---|
| file | `e837.dat` (61 points, header `EPPLER E837 HYDROFOIL AIRFOIL`) |
| source path | `aerosandbox/geometry/airfoil/airfoil_database/e837.dat` of the package |
| package | AeroSandbox 4.2.10 (PyPI wheel `aerosandbox-4.2.10-py3-none-any.whl`, the `tables` environment of `pixi.lock`) |
| SHA-256 | `2d49e245c5a844a003d06b2ad42bfe6ceb3e1483793b2d0c74b4ec4c19ad75e9` |
| bytes | 1250 |
| licence | MIT (package metadata: `License: MIT`, `Classifier: License :: OSI Approved :: MIT License`; `LICENSE.txt`: "MIT License, Copyright (c) 2019-2023 Peter Sharpe") |

- The file is a byte copy. Do not edit it.
- The copy came from the `tables` environment of the main checkout of hydrosandbox3, installed
  from the same `pixi.lock` line as above; its SHA-256 is the digest above.
- The package metadata gives the licence of the whole package. The airfoil database folder has
  no licence file of its own.
- The file has the format of the UIUC airfoil database. The UIUC origin is not confirmed.
- The section is an assumed value: the owner identified it, it is not measured
  (`P/cad/wings.py:64-66`).
- A note on the thickness: the file is symmetric (camber 0) and its t/c is 0.161 at x/c 0.37.
  The scan gives t/c 0.159 for the main foil (`meta.toc.main` of `planform.json`). So the main
  foil gets its lift at zero pitch from its twist (about 2.2 degrees) only.

## The board (`../hull.glb`, 2026-12-20; `board_hull.stl`, 2026-12-25)

- `vessels/sifly/hull.glb` is the display mesh of the craft file (`hs.DisplayMesh`): the web desk
  shows it, no physics reads it. Denis asked for the board on the desk on 2026-12-20 ("sifly had
  a hull, not showing anymore"); this closes design open point O7 for the display only.
- Source: `packages/fcs-vessels/src/fcs_vessels/assets/sifly/board_hull.stl` of `fcs-sandbox2`
  (commit d94365a0), sha256
  `3e914b36b4b2a77390b1531abac0cbf8df4704653dc6030a808aafdb7fbabf88`. It is a rough model, not
  measured: the cached render mesh of the layer `Final_Design::Board` of the owner's
  `EFoil_V1.3dm`, made symmetric (the README of that folder).
- Made with `trimesh` in the `ros` environment of `fcs-sandbox2`: load the STL, export a `.glb`.
  The points do not change: body axes (+x forward, +y starboard, +z down), metres, the origin at
  the SiFly datum (the board underside; x = 0 at the main root leading edge). 12408 triangles,
  watertight; x -0.7738 to 0.8314 m, y -0.2843 to 0.2843 m (beam 568.55 mm), z -0.1271 to 0 m.
- `board_hull.stl` is a byte copy of that STL (620484 bytes, the same SHA-256): the hull `board` of
  the craft file. The flat bottom (z = 0) ends at x = -0.713 m on the centreline, and more to the
  bow at the sides (a rounded outline). Behind it a bevel goes up at 33 deg. The craft file ends
  the hull at x = -0.71 m (`stern_edge_x_m`; take-off design, section 4).
