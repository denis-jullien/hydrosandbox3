# Sources of the kitefoil assets

This file is a byte copy from the repository `hydrosandbox2`, at commit
`5e6663eeb37f001aee982be38c63147dd810cf99` (the file was added there by commit `9d8ed44`). The
owner of the two repositories approved the copy. Do not edit it: the craft file
`vessels/kitefoil/kitefoil.py` (the shape ids of its parts, the kept cuts) and the saved project
keep its SHA-256.

| file | source path in hydrosandbox2 | sha256 | bytes |
|---|---|---|---|
| `V05_final_view_003_clean2.STEP` | `assets/cad/V05_final_view_003_clean2.STEP` | `6ca8ea06830a413e2dd121f2c6f35ddb01c4318e1bd09a83e11946cf131a03ec` | 10210148 |

What the file is:

- A STEP AP214 file from SolidWorks 2026 (header time stamp 2026-08-03), unit millimetre. Four
  solids: the front wing, the stabiliser, the fuselage and the mast with its board plate. CAD x
  points aft, z up; the craft is symmetric about the plane y = 88 mm.
- "clean2" is an edit of the original `V05_final_view_003.STP` made in the earlier project
  hydrosandbox (`cad/paths.py:75-81` there): the original had the mast foot tangent to the
  fuselage; in clean2 the saddle of the fuselage is filled and the mast foot is trimmed, so that
  the fuselage and the mast share a volume.
- The original file is kept in fcs-sandbox2 next to its validation of the towing-tank study
  martinezbarbera2025 (`packages/fcs-sim/src/fcs_sim/validation/martinezbarbera2025/`). Its
  spans and its fuselage length agree with Table 1 of Ocana-Blanco, Castaneda-Sabadell and
  Souto-Iglesias 2017 (Ocean Engineering, doi 10.1016/j.oceaneng.2017.09.040) within 0.1 %; its
  mean chords do not (hydrosandbox2 `tests/cad/test_kitefoil_binding.py`).
