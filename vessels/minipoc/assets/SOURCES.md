# Sources of the MiniPOC assets

The first five files are byte copies from the repository `fcs-sandbox2`, folder
`packages/fcs-vessels/src/fcs_vessels/assets/minipoc/`. The first four are read at commit
`f465d4779781970e2805e97c08224e23c0c913ec`; the owner of the two repositories approved the copy.
The fifth, `minipoc_propeller_cfd_curves.csv`, is read at commit
`ab23ddfabd90922482eaf6ac7d1c53f4e337aecf`; Denis approved this copy on 2026-11-27. Who made the
CFD of that file is not stated. Do not edit the files: `tests/importers/test_gomboc.py` checks
the SHA-256 of the two `.foil` files, and `tests/vessels/test_minipoc.py` checks the SHA-256 of
each file that the import report lists.

| file | source path in fcs-sandbox2 | sha256 | bytes |
|---|---|---|---|
| `front_251017_v4.foil` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/front_251017_v4.foil` | `f058248834b340e9e909e5827ddfb090ccd07401992a615a15f5ec9bf41f93b0` | 3301617 |
| `aft_251017_v5_5cm.foil` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/aft_251017_v5_5cm.foil` | `158bf3ee378fed5fa2dfb7a3d532810dc667dc1222fc109ad8ca53ab50406e1a` | 104307 |
| `articulation.json` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/articulation.json` | `f0cbada462746da32cf659676ce07fee8303984b7a33d02cc270d28bbdbe98f5` | 1735 |
| `positions.json` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/positions.json` | `5932cdb4865cd68307cf3d41f4e26460da38cbc2003103b6b4a51afb60270234` | 381 |
| `minipoc_propeller_cfd_curves.csv` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/minipoc_propeller_cfd_curves.csv` | `5659010cdde2a47ce709efed751797215701b969d32ddeb8a496ea4ff713c083` | 432 |
| `minipoc_surfaces_and_points.stp` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/minipoc_surfaces_and_points.stp` | `43cd60330aab381a78a433bbd04e053f3b4689071280790c4ed8488a693ddbb6` | 2243877 |
| `MINIPOC_2m_cut.stl` | `packages/fcs-vessels/src/fcs_vessels/assets/minipoc/MINIPOC_2m_cut.stl` | `9a20ca89c46ba0da69fed394a62d1ddd36df95fdf5e07193ba32616118719545` | 3101669 |

What each file is:

- The two `.foil` files are Gomboc foil assemblies (JSON, `Version` 3): the front foil and the
  aft foil with the rudder 5 cm longer. `hydrosandbox.importers.gomboc.read_foil` reads them.
- `articulation.json`: joint limits, flap span stops and the Gomboc bearing axes, extracted from
  the Gomboc `.bic` files by the fcs-sandbox tools (its `_source` key says how).
- `positions.json`: the placement of each foil in the Gomboc root frame (x forward from the
  transom, z up, metres), extracted from the Gomboc `Parameters.bic` (its `_source` key says how).
- `minipoc_propeller_cfd_curves.csv`: the open-water curve of the MiniPOC propeller from CFD
  (who made the CFD is not stated). Columns `J, KT, 10KQ, EtaO`, 13 rows, `J` 0.2 to 1.6.
  `vessels/minipoc/define.py` fits `K_T` and `K_Q = 10KQ / 10` with cubics in `J` (design 19.36).
- `minipoc_surfaces_and_points.stp` and `MINIPOC_2m_cut.stl`: read at commit
  `ab23ddfabd90922482eaf6ac7d1c53f4e337aecf`; Denis approved this copy on 2026-11-28. No part
  of the vessel is made from them: they are references for display and comparison in the
  studio. The STEP file (Rhino 8.25, time stamp 2026-03-05) holds the lifting surfaces as
  shells with the names of the Gomboc elements (`AftStrut`, `AftElevatorStbd`,
  `AftElevatorPort`, `WingOBStbd`, `WingOBPort`, `WingIBStbd`, `WingIBPort`, `StrutStbd`,
  `StrutPort`) and 144 points. Its axes and its unit are not stated in the file name.
  `hs distance vessels/minipoc/minipoc.yaml` measures the parts built from the two `.foil`
  files against its shells. The STL file is the hull (ASCII STL).
