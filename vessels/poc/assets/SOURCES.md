# Sources of the POC assets

## Foil files of the POC craft (Gomboc clone head 4be11b2)

| file | source path in the clone | sha256 | bytes |
|---|---|---|---|
| `260723_elliptic_front_C.foil` | `GombocRoot/FrontFoil/260723_elliptic_front_C.foil` | `b350d716dd1f5dfa34d8f558bb243c3f242cf7a400d7f2aa7dbef5742c2c30d1` | 5064403 |
| `aft_260706.foil` | `GombocRoot/AftFoil/AftFoil03/aft_260706.foil` | `994ee930c8299ed8905d6b5c97426790e717c7473e34328daeb44c3329bdc964` | 80006 |

Both files are byte copies. Do not edit them. A test (`tests/vessels/test_poc_assets.py`) checks the hashes.

## Propeller curve, torpedo and hull display (Gomboc clone head 4be11b2, 2026-12-21)

| file | source path in the clone | sha256 of the source | bytes |
|---|---|---|---|
| `poc_propeller_cfd_curves.csv` | `GombocRoot/Propeller/Propeller01/propCFD.pz.csv` | `38160dbe6802d1ccf3e4e63ca9f8a0d6cc62a4a2bb8e01d0cab2072cfa461131` | 933 (copy: 669) |
| `poc_engine_max_torque.csv` | `GombocRoot/Propeller/Propeller01/6LY440_MaxTorque.pz.csv` | `f379000fe7210a668c15dc57f40920f7f563df45b414aea462e8a528e6e8ebef` | 195 (copy: 191) |
| `torpedo_260513_hydrostatics.stl` | `GombocRoot/Propeller/Propeller01/torpedo_260513_hydrostatics.stl` | `0607011b6fe5772aa87f321d3c070612e982c03f7c05e1d608599ac3b23d180d` | 48884 |
| `../hull.glb` | `GombocRoot/Hull/Hull01_MINIPOC/hull_260513_hydrostatics.stl` | `b8021c9ae4a0ee2882de9e69ff3e09df30a34b54d1e6f20221720396a902915c` | 267684 |

- `poc_propeller_cfd_curves.csv` is a converted copy, not a byte copy. The header is `J,KT,10KQ`
  (the header of the source is `P.J,Z.KT,Z.10KQ,Z.Eta_o`, which `hs.OpenWater.read` cannot read).
  The column `Z.Eta_o` is not copied. The 13 rows are in increasing J (J 0.5 to 1.35); the source
  has them in decreasing J. The digits of J, KT and 10KQ are the digits of the source. The craft
  file reads it with `wake_fraction=0.02` (Gomboc takes `Va = 0.98 U`, `Propeller01.bic:95-96`).
- `poc_engine_max_torque.csv` is a converted copy: the header is `RPM,TORQUE_NM` (the header of the
  source is `P.ERPM,Z.MaxTorque`); the 16 rows are those of the source. It is the largest torque of one
  engine against its speed. The craft file reads it with the gear ratio 2.0 (`Propeller01.bic:16`) and the
  efficiency 0.83 (`Propeller01.bic:119`). The source does not say if the curve is for a short time or
  continuous.
- `torpedo_260513_hydrostatics.stl` is a byte copy (binary STL). Its x is 0.140402 to 2.413720 m,
  the largest radius is 0.19034 m. Do not edit it. The pod stations come from it:
  `pixi run python scripts/poc_pod_stations.py vessels/poc/assets/torpedo_260513_hydrostatics.stl`
  prints 24 stations `(x from the nose, radius of the circle with the area of the cut)`. The count
  24 is a choice, not a source value. The nose is the largest x.
- `vessels/poc/hull.glb` is the display mesh of the craft file (`hs.DisplayMesh`): the web desk
  shows it, no physics reads it. It has two copies of the hull STL (5352 triangles each, 10704
  in all), one at y +3.0288125 m and one at y -3.0288125 m. The STL is x 0 to 15.04377 m,
  y -0.99913 to 0.99913 m, z 0.00006 to 2.14731 m (the hull is 2.0 m wide, centred on y 0). Its axes
  are the Gomboc axes (x forward, y to port, z up, origin at the transom), the axes of the craft
  file, so the placement in the craft file is the identity. The points do not change but the
  translation along y.
- The lateral place of the hulls is an inference: no file of the Gomboc project states it. The
  steady state has the hull force centres at y +-3.02881, that is CLBeam / 2 (CLBeam 6.057625
  m, `Parameters.bic`), so the copies are placed there. Cost if wrong: a display offset only.
- Made with `trimesh` 5.1.0 in the `ros` environment of the `fcs-sandbox2` checkout (no file of
  that checkout changes; HS has no `trimesh`). The script is short; run it from the folder of
  that checkout, with the STL path and the output path as arguments. Write the script and the
  output in a scratch folder, not in the checkout. The full commands:

  ```bash
  SCRATCH=~/claude-scratch/2026-12-21/poc-craft/task6
  mkdir -p "$SCRATCH"
  cat > "$SCRATCH/make_hull_glb.py" <<'PY'
  import sys
  import trimesh

  hull = trimesh.load(sys.argv[1], file_type="stl")
  copies = []
  for y in (3.0288125, -3.0288125):
      copy = hull.copy()
      copy.apply_translation([0.0, y, 0.0])
      copies.append(copy)
  trimesh.util.concatenate(copies).export(sys.argv[2], file_type="glb")
  PY
  cd ~/claude-scratch/2026-12-17/controller/fcs-sandbox2
  pixi run -e ros python "$SCRATCH/make_hull_glb.py" \
    ~/claude-scratch/2026-12-20/poc-recon/poc_sim_remote/GombocRoot/Hull/Hull01_MINIPOC/hull_260513_hydrostatics.stl \
    "$SCRATCH/hull.glb"
  cp "$SCRATCH/hull.glb" <worktree>/vessels/poc/hull.glb
  ```

  (In the file, remove the two spaces at the start of each script line before the run.)
- Size of `hull.glb`: 193504 bytes. Bounds (m): x 0 to 15.04377, y -4.02795 to 4.02795, z 0.00006
  to 2.14731. The test `tests/vessels/test_poc_assets.py` reads the glb with json and struct.

## The demihull of the hull contact (2026-12-24)

| file | made from | sha256 | bytes |
|---|---|---|---|
| `poc_demihull.stl` | `../hull.glb` (above) | `13ef3de949fde59345631e39a450cca9c1cc683155c1071a25a055c8e09eba76` | 267684 |

- One hull about its own centre plane: the 5352 triangles of the port half of `hull.glb`, moved by
  -3.0288125 m along y. Binary STL, metres, the Gomboc axes. `hs.Hull` in `poc.py` uses it two
  times. Decision D1 of Denis, 2026-12-24
  (`docs/superpowers/specs/2026-12-24-poc-hull-contact-design.md`): the source file
  `hull_260513_hydrostatics.stl` was not on the machine.
- The points can differ from those of the source file by the rounding of the two moves along y
  (about 1e-7 m). The SHA-256 is not that of the source file.
- Made with this script (NumPy only): `python make_demihull.py hull.glb poc_demihull.stl`

```python
import json, struct, sys
from pathlib import Path
import numpy as np

data = Path(sys.argv[1]).read_bytes()
length = struct.unpack("<I", data[12:16])[0]
doc = json.loads(data[20:20 + length])
def read(index):
    access = doc["accessors"][index]
    view = doc["bufferViews"][access["bufferView"]]
    kind = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[access["componentType"]]
    width = {"SCALAR": 1, "VEC3": 3}[access["type"]]
    start = 28 + length + view.get("byteOffset", 0) + access.get("byteOffset", 0)
    return np.frombuffer(data, kind, access["count"] * width, start).reshape(-1, width)
mesh = doc["meshes"][0]["primitives"][0]
points = read(mesh["attributes"]["POSITION"]).astype(float)
faces = points[read(mesh["indices"]).ravel()].reshape(-1, 3, 3)
port = faces[faces[:, :, 1].mean(axis=1) > 0] - [0.0, 3.0288125, 0.0]
normal = np.cross(port[:, 1] - port[:, 0], port[:, 2] - port[:, 0])
size = np.linalg.norm(normal, axis=1, keepdims=True)
normal = np.divide(normal, size, out=np.zeros_like(normal), where=size > 0)
rows = np.zeros(len(port), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
rows["n"], rows["v"] = normal, port
Path(sys.argv[2]).write_bytes(b"POC demihull, m, x forward, y port, z up".ljust(80)
                              + struct.pack("<I", len(rows)) + rows.tobytes())
```
