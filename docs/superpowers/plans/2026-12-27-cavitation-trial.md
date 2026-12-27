# Plan: cavitation trial

Spec: `docs/superpowers/specs/2026-12-27-cavitation-trial-design.md` (approved by Denis on 2026-12-27: build and gate 1, on this
computer, no rental, no merge, no push). Execution: in this session, one review at the end.

**Limits for each task:** the wet mesh, the wet case files and the wet keys do not change in any digit. No change in `src/`.
Each heavy run has a memory limit, a time limit and `choom -n 0`; the stored rental runs go on beside it.

1. **Channel mesh** (`mesh.py`): `Channel(height, alpha_deg, upstream=6, downstream=10)` and `plan_mesh(..., channel=None)`.
   The foil frame stays; the channel is turned by the incidence about the quarter chord, at mid height. The outer curve is two straight
   walls and a half circle as inlet. Patches `inlet`, `outlet`, `channel`. The cell size has a cap where the cavity is: above the foil and
   behind it. Tests: the wet plan has the same digest as before; the wall length and the area of the channel are right; no fold for -8 to 12 deg;
   the cell count goes with `1 / f^2`; the walls are straight.
2. **Cavitating case** (new `cavitation.py`): `CavitatingCase` with a key of its own, `write_wet` (steady `simpleFoam` in the channel, real
   size) and `write_cavitating` (`interPhaseChangeFoam` from the wet fields, K from 5 to the target by the pressure at the outlet).
   The viscosity correction is the function object `exprField`. Test with OpenFOAM: a correction that is made very large changes the forces,
   so the solver uses the field.
3. **Reference** (`cfd/data/kermeen1956.json`, `cavitation_check.py`): typed from the scan; the test checks the table against the values of the spec.
4. **Run and compare** (`run_cavitating`, a script for gate 1): mean forces after the start phase, K from the pressure at the inlet, seconds for one
   step, then the limits of section 5 of the spec.
5. **Gate 1:** wet, then 4 deg and K 0.661 with A and B on two meshes. Report. Gate 2 only if gate 1 passes.
