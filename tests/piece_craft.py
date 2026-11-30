"""A small craft with four pieces, for the tests of the placement, of the values and of the
scene of a piece.

Shared by `tests/craft/test_placements.py`, `tests/craft/test_piece_values.py` and
`tests/craft/test_piece_scene.py`. `write(folder)` writes the files and returns the top file.

- `aft`: a mirrored piece on `body` at (x_aft_m, y_aft_m, 0.1) = (-0.5, 0.3, 0.1). It writes
  the values `tip_z_m` (0.15; the top file replaces it with 0.12) and `spare_m` (nothing reads
  it). A cell of its table reads `depth_m`, which reads `base_m`. Its keys read `drop_m` (an
  item of a list: the `at_m` of `rake`, [0.0, 0.0, drop_m] = [0.0, 0.0, 0.05]) and `ballast_kg`
  (the mass of `ballast`). It has the frame and the servo `rake`, the strut `rudder` and the
  point mass `ballast` at [0.01, 0.02, 0.1] on `rake`.
- `fin`: a mirrored piece on the frame `rake_stbd` of `aft`, at (-0.45, 0.35, 0.3). It has the
  fixed frame `tab`, the foil `fin` on `tab` with a flap on the servo `trim`, the radar `sensor`
  at [0.0, 0.05, 0.0] on `body` (the frame that carries the piece), and the propeller `prop` at
  [-0.05, 0.06, 0.05] on `body`, turned by the shaft `drive`.
- `keel`: a piece with no mirror on `body` at (0.2, 0.0, 0.0), with the strut `keel`.
- `vals`: a mirrored piece with no frame and no part (the value `extra_m` and the servo
  `spare`), placed at y = 0: (0.0, 0.0, 0.0). It loads: no point of it is at y <= 0. Its
  `extra_m` is a formula that reads `x_aft_m`; the top file replaces it with a formula that
  reads `lift_m` (the formula in effect).

The values `beam_m`, `y_aft_m` and `x_aft_m` are read only by `use.aft.at_m` (and `x_aft_m` by
the text of `extra_m` in `vals`, which the top file replaces).

`studio/server/tests/test_pieces.py` loads this file too: a change of a value of `aft` changes
its tests.
"""

from pathlib import Path

COLUMNS = "le_x_m,le_y_m,le_z_m,chord_m,twist_deg,section\n"

TOP = """\
header:
  format: 1

values:
  beam_m: 0.6
  y_aft_m: beam_m / 2
  x_aft_m: -0.5
  depth_m: base_m + 0.2
  base_m: 0.1
  tip_z_m: 0.12
  ballast_kg: 0.2
  drop_m: 0.05
  lift_m: 0.1
  extra_m: lift_m + 0.2

body:
  mass_kg: 70
  cg_m: [0.0, 0.0, 0.0]
  gyration_m: [0.5, 0.7, 0.7]

use:
  aft:
    file: aft.yaml
    at_m: [x_aft_m, y_aft_m, 0.1]
    mirror: true
  fin:
    file: fin.yaml
    at_m: [-0.45, 0.35, 0.3]
    frame: rake_stbd
    mirror: true
  keel:
    file: keel.yaml
    at_m: [0.2, 0.0, 0.0]
  vals:
    file: vals.yaml
    at_m: [0.0, 0.0, 0.0]
    mirror: true
"""

AFT = """\
header:
  format: 1

values:
  tip_z_m: 0.15
  spare_m: 1.0

servos:
  rake: {time_constant_s: 0.05, limits_deg: [-4, 6]}

frames:
  rake:
    at_m: [0.0, 0.0, drop_m]
    joint: {axis: [0, 1, 0], servo: rake}

parts:
  rudder: {kind: strut, frame: rake, stations: rudder.stations.csv}
  ballast: {kind: point_mass, frame: rake, mass_kg: ballast_kg, position_m: [0.01, 0.02, 0.1]}
"""

FIN = """\
header:
  format: 1

servos:
  trim: {time_constant_s: 0.05, limits_deg: [-10, 10]}

shafts:
  drive: {time_constant_s: 0.1, limits_revps: [0, 50]}

frames:
  tab:
    at_m: [0.0, 0.0, 0.0]

parts:
  fin:
    kind: foil
    frame: tab
    stations: fin.stations.csv
    flaps:
      tab_flap: {servo: trim, hinge_x_over_c: 0.75, eta: [0.0, 1.0]}
  sensor: {kind: radar, position_m: [0.0, 0.05, 0.0]}
  prop: {kind: propeller, shaft: drive, diameter_m: 0.05, position_m: [-0.05, 0.06, 0.05]}
"""

KEEL = """\
header:
  format: 1

parts:
  keel: {kind: strut, stations: keel.stations.csv}
"""

VALS = """\
header:
  format: 1

values:
  extra_m: x_aft_m

servos:
  spare: {time_constant_s: 0.05, limits_deg: [-4, 6]}
"""

TABLES = {
    "rudder": COLUMNS + "0.0,0.0,0.0,0.08,0,naca:0012\n0.0,0.0,depth_m,0.08,0,naca:0012\n",
    "fin": COLUMNS + "0.0,0.01,0.0,0.06,0,naca:0012\n0.0,0.11,0.0,0.05,0,naca:0012\n",
    "keel": COLUMNS + "0.0,0.0,0.0,0.08,0,naca:0012\n0.0,0.0,0.3,0.08,0,naca:0012\n",
}


def write(folder: Path) -> Path:
    """Write the craft in `folder` and return its top file."""
    for name, text in {"top": TOP, "aft": AFT, "fin": FIN, "keel": KEEL, "vals": VALS}.items():
        (folder / f"{name}.yaml").write_text(text)
    for name, text in TABLES.items():
        (folder / f"{name}.stations.csv").write_text(text)
    return folder / "top.yaml"
