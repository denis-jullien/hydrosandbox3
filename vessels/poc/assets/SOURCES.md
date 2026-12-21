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
