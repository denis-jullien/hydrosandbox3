# Sources of the assets of the craft `poc_front_b`

| file | source path | sha256 | bytes |
|---|---|---|---|
| `260617_lowermain_front_B.foil` | `~/chGit/poc_sim/GombocRoot/FrontFoil/260617_lowermain_front_B.foil` | `587bf5d6de4a79fcdde749b1f8a80f803fd2c4de79d6ddba1f56c7404eb86c6b` | 4698581 |

The file is a byte copy (Denis chose it, 2026-12-06). Do not edit it: the craft file
`tests/data/crafts/poc_front_b/poc_front_b.py` keeps its SHA-256 (the shape id). The file and
the craft file were in `vessels/poc/` until 2026-12-21; they moved here when `vessels/poc/poc.py`
became the full POC (design `2026-12-21-poc-craft-design.md` section 6.8). The section CFD
records read this craft.

What the file is: a Gomboc foil assembly (JSON, `Version` 3) of the POC front foil: the two struts
and the four wing elements `WingOBPort`, `WingIBPort`, `WingIBStbd`, `WingOBStbd`. The craft file
uses the four wing elements only. The Gomboc project reads this file for the beam version B
(`VPP/Configurations/BeamVersion/M.bic:32`, pattern `26061*front_B.foil`).

