# Sources of the POC assets

| file | source path | sha256 | bytes |
|---|---|---|---|
| `260617_lowermain_front_B.foil` | `~/chGit/poc_sim/GombocRoot/FrontFoil/260617_lowermain_front_B.foil` | `587bf5d6de4a79fcdde749b1f8a80f803fd2c4de79d6ddba1f56c7404eb86c6b` | 4698581 |

The file is a byte copy (Denis chose it, 2026-12-06). Do not edit it: the craft file
`vessels/poc/poc.py` keeps its SHA-256 (the shape id).

What the file is: a Gomboc foil assembly (JSON, `Version` 3) of the POC front foil: the two struts
and the four wing elements `WingOBPort`, `WingIBPort`, `WingIBStbd`, `WingOBStbd`. The craft file
uses the four wing elements only. The Gomboc project reads this file for the beam version B
(`VPP/Configurations/BeamVersion/M.bic:32`, pattern `26061*front_B.foil`).

## Files for the full POC craft (Gomboc clone head 4be11b2)

| file | source path in the clone | sha256 | bytes |
|---|---|---|---|
| `260723_elliptic_front_C.foil` | `GombocRoot/FrontFoil/260723_elliptic_front_C.foil` | `b350d716dd1f5dfa34d8f558bb243c3f242cf7a400d7f2aa7dbef5742c2c30d1` | 5064403 |
| `aft_260706.foil` | `GombocRoot/AftFoil/AftFoil03/aft_260706.foil` | `994ee930c8299ed8905d6b5c97426790e717c7473e34328daeb44c3329bdc964` | 80006 |

Both files are byte copies. Do not edit them. A test (`tests/vessels/test_poc_assets.py`) checks the hashes.

## Propeller curve, torpedo and hull display (Gomboc clone head 4be11b2, 2026-12-21)

| file | source path in the clone | sha256 of the source | bytes |
|---|---|---|---|
| `poc_propeller_cfd_curves.csv` | `GombocRoot/Propeller/Propeller01/propCFD.pz.csv` | `38160dbe6802d1ccf3e4e63ca9f8a0d6cc62a4a2bb8e01d0cab2072cfa461131` | 933 (copy: 669) |
| `torpedo_260513_hydrostatics.stl` | `GombocRoot/Propeller/Propeller01/torpedo_260513_hydrostatics.stl` | `0607011b6fe5772aa87f321d3c070612e982c03f7c05e1d608599ac3b23d180d` | 48884 |
| `../hull.glb` | `GombocRoot/Hull/Hull01_MINIPOC/hull_260513_hydrostatics.stl` | `b8021c9ae4a0ee2882de9e69ff3e09df30a34b54d1e6f20221720396a902915c` | 267684 |

- `poc_propeller_cfd_curves.csv` is a converted copy, not a byte copy. The header is `J,KT,10KQ`
  (the header of the source is `P.J,Z.KT,Z.10KQ,Z.Eta_o`, which `hs.OpenWater.read` cannot read).
  The column `Z.Eta_o` is not copied. The 13 rows are in increasing J (J 0.5 to 1.35); the source
  has them in decreasing J. The digits of J, KT and 10KQ are the digits of the source. The craft
  file reads it with `wake_fraction=0.02` (Gomboc takes `Va = 0.98 U`, `Propeller01.bic:95-96`).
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
