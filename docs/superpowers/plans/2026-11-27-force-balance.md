# Force Balance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The craft gets a real drag (section drag from tables, junction drag, pod drag) and a real thrust (open-water curve of a propeller), and the trim solves the force along x.

**Architecture:** Section tables are data files made offline; a `Viscous` record of the config holds them. The two engines compute the section drag of each strip from its shed circulation (reference in NumPy fp64, GPU kernel in the step graph) and return it in a field of its own. The junction, pod and propeller wrenches are host functions of the body velocity, the joint angles and the shaft speeds; the simulator adds them in the captive and prescribed results, the trim, `linearize` and `advance`.

**Tech Stack:** Python 3.14, NumPy, Warp 1.19 (only under `src/hydrosandbox/solver/device/`), pytest, pixi. NeuralFoil 0.3.3 only in `scripts/` (pixi feature `tables`).

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.36 (it starts at the line `### 19.36`). Sections 19.32 (trim), 19.34 (`advance`), 19.30 (test store) and 6 (interface rules) bind too. A map of the code seams, with file and line, is in `~/claude-scratch/2026-11-27/stage3-probe/seams.md`; the probe of the design is `profile_drag_probe.py` in the same folder.

## Global Constraints

- `src/` imports NumPy and the standard library only; Warp only under `solver/device/`; NeuralFoil and aerosandbox never in `src/` or `tests/` (`tests/test_import_boundary.py`).
- Body axes: +x forward, +y starboard, +z down. A drag on a craft that moves forward has `force_x < 0`; a thrust has `force_x > 0`.
- With `Config.viscous` None and no `OpenWater` record on any propeller: each result of today is the same bit for bit on the reference engine, each identity (`made_by`, `sim.id`, the default config identity `6a33447ef23a8ee0`) is the same, each stored document has the same keys, and the step graph of the GPU engine has no launch more.
- A table is never read outside its axes: the end value is taken and the result gets a health line. A thrust curve outside its range of `J` keeps its end coefficients and gives a health line.
- Every formula has its source in the docstring, as 19.36 gives it. A number with no source is named "a call of design 19.36" or "a call of the plan `2026-11-27-force-balance`".
- Numbers of the design, verbatim: viscosity `1.189e-6 m2/s`; density `1025.0 kg/m3`; free setting `n_crit` 9 and no forced transition; tripped setting: transition forced at `0.05` of the chord on the two sides; NeuralFoil model `"xlarge"`; default setting `"tripped"`; junction `C_Di = 17 (t/c)^2 - 0.05` on `t^2`, zero below `t/c = 0.054`; pod `C_D = C_F (1 + 1.5 (d/l)^1.5 + 7 (d/l)^3)` on the wetted area; `C_F = 0.075 / (log10 Re - 2)^2` (tripped) and `C_F = 0.074 / Re^0.2 - 1700 / Re` (free); `J = U_a / (n D)`, `T = rho n^2 D^4 K_T`, `Q = rho n^2 D^5 K_Q`, `P = 2 pi n Q`; `K_T`, `K_Q` cubics in `J`; confidence note below `0.5`; tolerance of a force row `1e-5` of the weight.
- Calls of this plan (no source; each is in the ledger as a ruling if it changes): the incidence sweep of a table is -16 to +20 deg in steps of 0.5; a branch is resampled to `CL_NODES = 33` values; the Reynolds axis is uniform in `log10` with a ratio of 1.5 at most between nodes and covers 0.8 to 1.25 times the range it needs; the flap axis is uniform with a step of 5 deg at most over the limits of the servo; the step of the trim differences for a shaft command is 0.5 rev/s; the names of the new records and fields below.
- Bands are hard. A band that fails is reported, never tuned: a strict `xfail` with `raises=AssertionError` and the measured value in the reason, and a passing guard twin at 3 times that value.
- Refactors delete the old surface and move the callers in the same commit. No shim.
- Comments, docstrings, README and reports in ASD-STE100 Simplified Technical English (short sentences, one meaning for a word).
- Commits: one line, a short subject plus the facts and numbers that matter. No co-author line. Stage files by path; never `git add -A`, never a file under `.trail/`. Do not run the `trail` command.
- Tools: there is no bare `python` (`pixi run python`); pytest has no `-n`; the shell is zsh (quote globs); `grep` is ugrep (`command grep -a`). The validation tier is slow: run the tests of the task and the default tier, and the validation tests that the task names.
- One shared GPU of 16 GB: read `memory.free` with `nvidia-smi` before a GPU run and leave 1 GB. Scratch files, logs and probe scripts go to `~/claude-scratch/2026-11-27/force-balance/`, not to `/tmp` and not into the repository.
- Other repositories and `references/` are read-only. One copy is approved by Denis (2026-11-27): `minipoc_propeller_cfd_curves.csv` from `fcs-sandbox2` (Task 11).
- A new public name goes into `hydrosandbox.__all__`; then `docs/interface.md` is made again with `scripts/interface_summary.py` (`tests/test_readme.py` checks it).
- A step time is written only with the craft, the speed, the flow state and the machine load (`os.getloadavg()`), measured in one quiet session.

## Review Focus

1. A strip whose lift coefficient is above the largest of its table (a large flap command, a kick): the drag takes the end value, the result has the stall line, the run goes on, and the Jacobian of the trim stays finite. Test in Tasks 3 and 7.
2. A table that does not belong to the section (another shape, another hinge place) or a part with no table: the build of the simulator refuses with a message that names the part, the section and the script that makes the table. Test in Task 2.
3. A shaft at 0 rev/s, a shaft command that makes `J` leave the range, and a craft that moves backward along the shaft axis: finite thrust, a health line, no exception. Test in Task 6.
4. A trim with three rows and a wrong count of free unknowns (the MiniPOC with its two shafts free and no tie; the shaft pinned and the speed pinned): `IllPosedTrim` that names the free unknowns and the rows. Test in Task 8.
5. A state made from a trim with three rows: the shaft speeds start at the trim value, so the first step has the trim thrust (a start at 0 would give a jump of the whole thrust). Test in Task 10.

---

### Task 1: Section tables: the record, the file, the reading, the script

**Files:**
- Create: `src/hydrosandbox/definition/section_table.py`, `src/hydrosandbox/solver/drag_tables.py`, `scripts/make_section_tables.py`, `tests/definition/test_section_table.py`, `tests/solver/test_drag_tables.py`, `tests/data/tables/` (table files of the sections that the test craft of `tests/helpers.py`, `tests/trim_craft.py` and `tests/flight_craft.py` use)
- Modify: `pixi.toml` (feature `tables`, as `crosscheck`), `src/hydrosandbox/__init__.py`, `docs/interface.md`, `tests/oracle.py` (`KEY_PATHS` gets `tests/data/tables`)

**Interfaces:**
- Produces:
  - `section_id(airfoil: Airfoil) -> str`: 16 hex digits from the coordinates `upper` and `lower` only (9 digits, as `project.document.identity`), not the name.
  - `hs.SectionTable` (frozen, `eq=False`): `section: str`, `name: str`, `hinge_x_over_c: float | None`, `tool: str`, `n_crit: float`, `trip_x_over_c: float`, `alpha_deg (A,)`, `re (R,)`, `flap_rad (F,)` (`F = 1`, value 0.0, when the hinge is None), `cl`, `cd`, `cm`, `confidence` each `(2, F, R, A)` with the setting axis in the order `SETTINGS = ("free", "tripped")`; read-only arrays; property `digest: str` (16 hex of the SHA-256 of the canonical bytes of all fields, arrays as little-endian fp64); `SectionTable.read(path) -> SectionTable`, `.write(path) -> None` (one `.npz` file for each table, the file name is `<section>.npz`).
  - `hs.read_section_tables(folder: Path) -> tuple[SectionTable, ...]`: each `*.npz` of the folder, in the order of the file names.
  - In `solver/drag_tables.py`: `CL_NODES: Final = 33`; `DragBranch` (frozen): `log_re0: float`, `dlog_re: float`, `n_re: int`, `flap0: float`, `dflap: float`, `n_flap: int`, `cl_low (F, R)`, `cl_high (F, R)`, `cd (F, R, CL_NODES)`, `open_low (F, R) bool`, `open_high (F, R) bool`, `confidence_min: float`; `branch_of(table: SectionTable, setting: str) -> DragBranch`; `read_drag(branch: DragBranch, cl, log_re, flap) -> tuple[cd, cl_low, cl_high]` for arrays of one shape.
- Rule of a branch: for each flap and Reynolds node, the part of the incidence sweep between the smallest and the largest `cl` (`argmin` to `argmax`); `open_low` / `open_high` are true when that extreme is at an end of the sweep; `cd` is resampled linearly on `CL_NODES` values of `cl`, uniform from `cl_low` to `cl_high`. The axes `re` and `flap_rad` of a table must be uniform (in `log10` for `re`): `read` refuses a table that is not.
- Rule of `read_drag` (the two engines and the host use this rule; write it in the docstring): `x = clip((flap - flap0) / dflap, 0, n_flap - 1)` (0 when `n_flap` is 1), `y = clip((log_re - log_re0) / dlog_re, 0, n_re - 1)`; at each of the four nodes around `(x, y)`: `z = clip((cl - cl_low) / (cl_high - cl_low), 0, 1) (CL_NODES - 1)` and `cd` linear in `z`; then bilinear in `(x, y)` for `cd`, `cl_low` and `cl_high`.

- [ ] **Step 1: Write the failing tests** (`tests/definition/test_section_table.py`, `tests/solver/test_drag_tables.py`), with a table made in the test from formulas (`cl = 0.1 alpha_deg` clipped to a maximum of 1.2 at 12 deg and falling after; `cd = 0.01 + 0.005 cl^2 + 0.001 flap_index + 0.002 re_index`):
  - `test_section_id_ignores_the_name`: two airfoils with the same coordinates and other names have one id; `naca4("0012")` and `naca4("0015")` have two.
  - `test_a_table_round_trips`: `write` then `read` gives the same arrays and the same `digest`; a change of one value changes the `digest`.
  - `test_read_refuses_an_axis_that_is_not_uniform`.
  - `test_the_branch_ends_at_the_largest_lift`: `cl_high == 1.2`, `open_high` false; with a sweep that ends at 10 deg `open_high` is true.
  - `test_read_drag_at_nodes_and_between`: exact at a node; the mean of two nodes at the middle of an axis (each axis in turn).
  - `test_read_drag_takes_the_end_value_outside`: `cl = 2.0` gives the `cd` of `cl_high`; a Reynolds number below the axis gives that of the first node; the same for the flap.
- [ ] **Step 2: Run them: they fail** (`pixi run pytest tests/definition/test_section_table.py tests/solver/test_drag_tables.py -q`: import errors).
- [ ] **Step 3: Write `section_table.py` and `drag_tables.py`.**
- [ ] **Step 4: Run the tests: they pass.**
- [ ] **Step 5: Write `scripts/make_section_tables.py`.** Arguments: `--craft <import path of a function that returns (vessel, mesh_plan)>`, `--out <folder>`, `--speed-max <m/s, optional>`, `--viscosity` (default 1.189e-6). For each lifting part and each distinct `section_id` of its sections it writes one table: incidence -16 to +20 deg step 0.5; the Reynolds axis from the speed range of the plan (or up to `--speed-max`) and the chords of the part; a flap axis when the part has a flap (servo limits, hinge of the part; the flap is `aerosandbox.Airfoil.add_control_surface(deflection=<deg, down positive>, hinge_point_x=<hinge>)`: check the sign against the flap sign of `hs`, positive flap angle = more lift toward the upper side, and write the check as an assertion on `cl` in the script); the two settings with `neuralfoil.get_aero_from_airfoil(airfoil, alpha, Re, n_crit=9.0, xtr_upper, xtr_lower, model_size="xlarge")` (`xtr` 1.0 for free, 0.05 for tripped). It prints, for each table, the smallest confidence of each branch and each `open_low` / `open_high`. Add the feature `tables` to `pixi.toml` (`neuralfoil = "==0.3.3"`, a task `make-tables`), with the comment that no file of `src/` imports it.
- [ ] **Step 6: Make the tables of the test craft** into `tests/data/tables/<craft name>/` with the script, add `tests/data/tables` to `KEY_PATHS` of `tests/oracle.py`, and add `test_the_test_tables_belong_to_the_test_craft` (each section of each lifting part of the boat of `tests/helpers.py` has a table with its `section_id` in its folder; each `confidence_min` of the tripped branch is above 0.5).
- [ ] **Step 7: Public names** (`SectionTable`, `read_section_tables`) into `__all__`; make `docs/interface.md` again; run the default tier (`pixi run pytest -q`): all pass.
- [ ] **Step 8: Commit** (`git add` the files above by path).

### Task 2: The viscous record of the config and the strip data

**Files:**
- Modify: `src/hydrosandbox/sim/config.py`, `src/hydrosandbox/project/document.py` (`_RECORDS`, the document of a `SectionTable`), `src/hydrosandbox/solver/layout.py`, `src/hydrosandbox/solver/drag_tables.py`, `src/hydrosandbox/sim/simulator.py`, `src/hydrosandbox/errors.py` (only if a new error is needed), `src/hydrosandbox/__init__.py`, `docs/interface.md`
- Test: `tests/sim/test_config.py`, `tests/solver/test_layout.py`, `tests/sim/test_viscous_build.py` (new)

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `hs.Viscous` (frozen): `tables: tuple[SectionTable, ...]`, `transition: Literal["tripped", "free"] = "tripped"`, `viscosity_m2s: float = 1.189e-6`; refused at build of the record: a setting that is not one of the two, a viscosity that is not above 0, two tables with one `section` and one `hinge_x_over_c`. `hs.Config(..., viscous: Viscous | None = None)`.
  - The document of a `Viscous`: the setting, the viscosity and, for each table, `{section, name, hinge_x_over_c, tool, n_crit, trip_x_over_c, digest}`; no array. With `viscous` None the document and the identity of a config are those of today.
  - `Layout` gets, for each strip: `strip_point (S, 3)` (the quarter chord at the middle of the width, at zero joint angles: from the two leading-edge nodes and the two trailing-edge nodes of the strip), `strip_flap (S,)` (flap index or -1: `ring_flap[te_ring]`), `strip_eta (S,)` (the place of the middle of the strip along the span of its part, 0 to 1); `Geometry` gets `strip_point (S, 3)` at the joint angles (it moves with the rigid group of the strip).
  - `StripTables` in `solver/drag_tables.py` (frozen, host fp64, the one input of the two engines): `log_re0, dlog_re, flap0, dflap (T,)`, `n_re, n_flap (T,)` int, `cl_low, cl_high (T, Fmax, Rmax)`, `cd (T, Fmax, Rmax, CL_NODES)` (a table with fewer nodes repeats its last node), `strip_table (S, 2)` int, `strip_mix (S,)` (the weight of the second table), `viscosity_m2s: float`; `strip_tables(vessel, mesh, lay, viscous) -> tuple[StripTables, tuple[str, ...]]` (the second value: the build notes); `read_strip_drag(tables, cl (S,), speed_ms (S,), chord_m (S,), flap (S,)) -> tuple[cd (S,), cl_low (S,), cl_high (S,), log_re (S,)]` (the rule of Task 1 for each of the two tables of a strip, then the mix).
  - `Simulator` holds `self._strip_tables: StripTables | None` and adds the build notes to its health lines as `junction_without_core` does.
- Rule of the match: a strip takes the tables of the two sections around its `strip_eta` (by `mesh.plan.station_eta(part)`) with `strip_mix` linear between them; when the two sections have one `section_id`, the two indices are equal. A table matches a section when `section == section_id(airfoil)` and its `hinge_x_over_c` is the hinge of the flap that covers the strip (None for a strip with no flap; a table with a hinge also serves a strip with no flap of the same part at flap angle 0).
- Refused when the simulator is built (`UnknownKeys` or the error type that the code uses for a missing key at build, with `data`): a section with no table; a table with another hinge place. The message names the part, the section name and id, and `scripts/make_section_tables.py`. A build note (not an error): a branch of the chosen setting with `confidence_min < 0.5` (the note gives the part, the section name and the value); an `open_high` or `open_low` branch.

- [ ] **Step 1: Write the failing tests:**
  - `test_config_identity_is_the_same_with_no_viscous_record` (the pinned `6a33447ef23a8ee0`), `test_the_viscous_record_is_in_the_identity` (another table digest, another setting, another viscosity: three other ids), `test_the_document_of_a_viscous_record_has_no_array`.
  - `test_viscous_refuses_a_wrong_setting_and_two_tables_of_one_section`.
  - `test_strip_point_is_the_quarter_chord_at_the_middle` (a rectangular foil of chord 0.2 at x 0: each `strip_point[:, 0]` is -0.05 from the leading edge) and `test_strip_point_moves_with_its_joint`.
  - `test_each_strip_has_its_tables` (the boat with its tables of `tests/data/tables`: `strip_table` of the front foil strips is the index of the front foil table); `test_a_strip_between_two_shapes_mixes` (a foil with two section shapes: `strip_mix` is the place between the two stations).
  - `test_the_build_refuses_a_part_with_no_table` and `test_the_build_refuses_a_table_of_another_hinge` (message has the part name and `make_section_tables`).
  - `test_a_low_confidence_gives_a_build_note`.
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.** No engine uses `StripTables` yet.
- [ ] **Step 4: Run the tests of the task and the default tier: all pass** (the stored values of the test store are made again by the key; no declared number changes).
- [ ] **Step 5: `Viscous` into `__all__`, `docs/interface.md` again. Commit.**

### Task 3: Section drag in the reference engine

**Files:**
- Create: `src/hydrosandbox/solver/reference/drag.py`, `tests/solver/test_section_drag.py`
- Modify: `src/hydrosandbox/solver/reference/loads.py`, `src/hydrosandbox/solver/reference/step.py`, `src/hydrosandbox/solver/reference/march.py`, `src/hydrosandbox/sim/simulator.py` (`captive_solve`, `CaptiveSolve`), `src/hydrosandbox/sim/engines.py`, and each caller that builds or unpacks `CaptiveSolve`, `EngineStep`, `EngineRun` (list in `seams.md` section 3)

**Interfaces:**
- Consumes: `StripTables`, `read_strip_drag`, `Geometry.strip_point`.
- Produces:
  - `StripDrag` (NamedTuple, in `solver/drag_tables.py`): `strip_drag_n (S, 3)`, `part_wrench (parts, 6)` (the moment about the body origin with the force at `strip_point`), `strip_cl (S,)`, `strip_speed_ms (S,)`. In a run in time each has the axis of the steps first.
  - `section_drag(layout, geometry, gamma, strip_onset (S, 3), tables: StripTables, flap (F,), density_kgm3) -> StripDrag` in `reference/drag.py`: for each strip `V = strip_onset`, `Gamma = gamma[te_ring]`, `cl = 2 Gamma / (|V| c)`, `cd` by `read_strip_drag`, `dF = 1/2 rho |V|^2 c w cd V / |V|`. A strip with `|V| = 0` has no drag and `cl = 0`.
  - `strip_onset`: in a march step the body onset at `Geometry.strip_point`, plus the gust there, minus the velocity of the point from the change of its place between the two geometries of the step (as `middle_velocity`; zero in the first step); in a captive solve the body onset only.
  - `EngineStep` gets a fourth field `drag: StripDrag | None`; `EngineRun` gets a last field `drag: StripDrag | None = None`; `FlowSettings` (or the engine constructor) gets the `StripTables | None`. With None: no call of `section_drag`, `drag` None.
- The lattice loads (`Loads.part_wrench`, `strip_force_n`) do not change.

- [ ] **Step 1: Write the failing tests** (`tests/solver/test_section_drag.py`; a rectangular foil of span 1 m and chord 0.1 m with a table of the constant `cd = 0.01`, density 1025):
  - `test_the_drag_of_a_rectangular_wing`: captive at `nu = (6, 0, 0.1, 0, 0, 0)`: the sum of `strip_drag_n` is `0.5 * 1025 * |V|^2 * 0.1 * 0.01` along `-nu[:3] / |V|` to 1e-12 relative; `force_x < 0`.
  - `test_each_strip_has_its_own_speed_in_a_yaw_rate`: `nu = (6, 0, 0, 0, 0, 0.5)`: `strip_speed_ms` of a strip is `|nu[:3] + nu[3:] x strip_point|`.
  - `test_the_lift_coefficient_is_that_of_the_circulation`: `strip_cl == 2 gamma[te_ring] / (speed chord)`, positive at a positive incidence.
  - `test_the_drag_reads_the_table_by_the_lift` (a table `cd = 0.01 + 0.01 cl^2`): the drag of a strip is that of its `strip_cl`.
  - `test_a_lift_above_the_table_takes_the_end_value` (incidence 20 deg: `cd` is that of `cl_high`, finite).
  - `test_the_point_of_the_force_gives_the_moment`: `part_wrench[:, 3:]` is the sum of `strip_point x strip_drag_n`.
  - `test_a_turning_joint_gives_the_strip_its_velocity` (a march of 3 steps of the boat with the rake angle that changes: `strip_speed_ms` of an elevator strip differs from the body value by the joint part).
  - `test_no_tables_no_drag_and_the_same_loads`: with None `drag` is None and `part_wrench` is bit-equal to a run made before the change (compare with the test store or a pinned value of today).
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement** `section_drag`, pass the tables through `captive_solve`, `step`, `march`, the reference engine; move every caller of the changed records.
- [ ] **Step 4: Run the tests of the task, then the default tier: all pass.**
- [ ] **Step 5: Commit.**

### Task 4: Section drag on the GPU engine

**Files:**
- Create: `src/hydrosandbox/solver/device/_drag_kernels.py`, `src/hydrosandbox/solver/device/drag.py`, `tests/solver/device/test_drag.py`
- Modify: `src/hydrosandbox/solver/device/arrays.py`, `geometry.py`, `_geometry_kernels.py`, `step.py`, `_step_kernels.py`, `captive.py`, `_captive_kernels.py`, `src/hydrosandbox/sim/engines.py`, `tests/solver/device/test_step.py`

**Interfaces:**
- Consumes: `StripTables`, `StripDrag`, the rule of `read_strip_drag` and of `strip_onset` of Task 3.
- Produces: `DeviceEngine(..., strip_tables: StripTables | None = None)`; with tables, one launch group `launch_drag` after `launch_loads` in the step graph and in the captive path (the strip point and its velocity from `rotation`, `position`, `rotation_rate`, `position_rate` of its group, `body_onset` and `gust_velocity`), and the packed output grows by `[S*3 strip drag][parts*6 drag wrench][S cl][S speed]` before the flags; `DeviceStepOutput`, `DeviceCaptive` and `DeviceMarchOutput` get `drag: StripDrag | None`; `WarpEngine` passes it into `EngineStep` / `EngineRun`. With None the graph and the packed output are those of today.
- Rules of the graph (the docstrings of `step.py`, `loads.py`): every array at build, no device value in a launch size or argument, no branch on a device value. The table arrays are device arrays made at build (fp32).

- [ ] **Step 1: Write the failing tests** (`tests/solver/device/test_drag.py`, marked as the other GPU tests):
  - `test_the_two_engines_give_the_same_section_drag`: the boat with its tables, captive at 6 m/s and 2 deg, and after 50 march steps at the same state: each of `strip_drag_n`, `part_wrench`, `strip_cl`, `strip_speed_ms` within 2e-4 relative of the largest value of its array (the fp32 of the circulation; a call of the plan).
  - `test_the_same_with_a_turning_joint_and_a_flap` (the boat with a flap angle of 3 deg and the rake that moves 0.1 deg for each step).
  - `test_no_tables_keeps_the_output_of_today`: the packed output has the size of today and the step output equals a run with `strip_tables=None` bit for bit.
  - Change `tests/solver/device/test_step.py` for the new field.
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests of the task, `tests/solver/device`, the default tier, and `tests/validation/test_flight_engines.py` and `tests/validation/test_trim_engines.py`: all pass.**
- [ ] **Step 5: Measure the cost.** In one quiet session (print `os.getloadavg()`): the step p50 of 300 steps, three times, of the boat and of the MiniPOC geometry at 6 m/s from a settled state, with `strip_tables` None and with tables (for the MiniPOC use tables made into the scratch folder with the script; they are not committed in this task). Write the numbers and the script path in the report. This is the measurement that 19.36 asks first: the estimate there is 0.01 ms.
- [ ] **Step 6: Commit.**

### Task 5: Junction drag and pod drag

**Files:**
- Create: `src/hydrosandbox/sim/appendages.py`, `tests/sim/test_appendages.py`
- Modify: `src/hydrosandbox/mesh/loft.py` (a wetted area of a loft, if no method gives it)

**Interfaces:**
- Consumes: `Mesh.junctions` (`Junction(part, end, other, line, ...)`), `Mesh.lofts`, `hs.Pod.stations`, `FrameTree.motion_arrays`, `onset_of_body`.
- Produces:
  - `friction_tripped(re) = 0.075 / (log10(re) - 2)^2`, `friction_free(re) = 0.074 / re^0.2 - 1700 / re`, `junction_coefficient(t_over_c) = max(17 t_over_c^2 - 0.05, 0)`.
  - `Appendages` (frozen): `junctions: tuple[JunctionItem, ...]` (`part: Strut`, `part_index: int`, `point_m (3,)` at zero angles, `frame`, `thickness_m`, `t_over_c`, `coefficient`), `pods: tuple[PodItem, ...]` (`pod: Pod`, `point_m` the centre of volume, `frame`, `wetted_m2`, `length_m`, `diameter_m`), `notes: tuple[str, ...]`; `appendages(vessel, mesh, lay) -> Appendages`.
  - `AppendageLoads` (NamedTuple): `junction_wrench (J, 6)`, `pod_wrench (P, 6)`, `total (6,)`; `appendage_loads(items: Appendages, frames, nu (6,), angles, viscous: Viscous, density_kgm3) -> AppendageLoads`.
- Rules: a junction item exists for each `Junction` whose `part` is a `Strut`; `t` and `t/c` are those of the section of the strut at the welded end (`sections[0]` for end 0, `sections[-1]` for end 1), the point is the middle of the chord of that end; a junction whose `part` is a `Foil` has no term and gives a note; a strut with `t/c < 0.054` has the coefficient 0 and gives a note. `D = 1/2 rho |V|^2 t^2 coefficient` along `V`, with `V` the body onset at the point at the joint angles (no joint rate, no gust). A pod: `Re = |V| l / nu`, `C_F` by the setting, `D = 1/2 rho |V|^2 wetted C_F (1 + 1.5 (d/l)^1.5 + 7 (d/l)^3)` along `V` at the centre of volume; the wetted area is that of the surface of revolution of the stations (frusta). `|V| = 0` gives no force.

- [ ] **Step 1: Write the failing tests:**
  - `test_friction_lines` (at `re = 1.904e6`: 0.00409 and 0.00321 to 3 digits) and `test_the_junction_coefficient` (0.5008 at 0.18; 0.1948 at 0.12; 0 at 0.05).
  - `test_the_pod_drag_of_the_minipoc`: `nu = (6, 0, 0, 0, 0, 0)`, tripped, density 1025, viscosity 1.189e-6: the wetted area is 0.0595 m2 to 3 digits, the drag of one pod is 4.97 N to 1 %, along -x; the free setting gives 0.00321 / 0.00409 of it.
  - `test_the_junctions_of_the_minipoc_and_the_boat`: four items on the MiniPOC (two front struts, two rudders), two on the boat; the drag of each is `0.5 rho V^2 t^2 C` with `t` and `C` computed in the test from the end section of the strut.
  - `test_a_junction_on_a_rake_frame_moves_with_it` (the moment arm follows the joint angle).
  - `test_the_kitefoil_has_no_junction_and_one_pod`.
  - `test_a_thin_strut_gives_a_note_and_no_term`.
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests of the task and the default tier: all pass.**
- [ ] **Step 5: Commit.**

### Task 6: The open-water record of a propeller and its loads

**Files:**
- Create: `src/hydrosandbox/sim/propulsion.py`, `tests/sim/test_propulsion.py`
- Modify: `src/hydrosandbox/definition/parts.py`, `src/hydrosandbox/project/document.py` (`_RECORDS`), `src/hydrosandbox/__init__.py`, `docs/interface.md`, `tests/definition/test_parts.py`

**Interfaces:**
- Produces:
  - `hs.OpenWater` (frozen): `kt: tuple[float, float, float, float]`, `kq: tuple[float, float, float, float]` (coefficients of `J^0` to `J^3`), `j_range: tuple[float, float]` (low < high, low >= 0), `wake_fraction: float = 0.0` (0 <= w < 1). `hs.Propeller(..., open_water: OpenWater | None = None)`: with None the document and the identity of a propeller are those of today.
  - `PropellerLoad` (NamedTuple): `propeller`, `thrust_n`, `torque_nm`, `power_w`, `advance_ratio`, `wrench_body (6,)`; `propeller_loads(vessel, nu (6,), angles, speeds: Mapping[Signal, float], density_kgm3) -> tuple[tuple[PropellerLoad, ...], tuple[str, ...]]` for the propellers that have an `OpenWater` record, in the order of the vessel; the second value: the health lines.
- Rules: the hub place and the axis at the joint angles by the frame of the propeller; `U_a = (1 - w) (v + omega x r) . axis` (the velocity of the hub against the water along the thrust axis); `n` the shaft speed in rev/s; for `n > 0`: `J = U_a / (n D)` clipped to `j_range` (a line when it is clipped: the propeller, `J`, the range), `T = rho n^2 D^4 K_T(J)`, `Q = rho n^2 D^5 K_Q(J)`, `P = 2 pi n Q`; the force is `T axis` at the hub and its moment about the body origin. For `n = 0`: no force, `J` is `nan` in the load, and the line says that the drag of a stopped propeller is not modelled. For `n < 0`: no force and a line (a reversed shaft is outside the range). The torque is not applied to the craft.

- [ ] **Step 1: Write the failing tests** (a propeller of diameter 0.1 m at `(-0.188, 0.249, 0.425)`, axis `(1, 0, 0)`, with `kt = (0.503559, -0.42431, 0.125257, -0.039024)`, `kq = (0.099406, -0.08904, 0.051152, -0.020949)`, `j_range = (0.2, 1.6)`, density 1025):
  - `test_thrust_torque_and_power_at_one_point`: `nu = (6, 0, 0, 0, 0, 0)`, 60 rev/s: `J = 1.0`; `T = 1025 * 3600 * 1e-4 * K_T(1.0)`, within 0.5 % of 61.0 N; `Q` within 1 % of 1.508 N m; `P = 2 pi 60 Q`; `wrench_body[0] > 0`; the moment is `r x (T, 0, 0)`.
  - `test_the_wake_fraction_lowers_the_advance_speed`.
  - `test_a_yaw_rate_changes_the_advance_speed_of_an_off_centre_propeller`.
  - `test_j_outside_the_range_keeps_the_end_value_and_gives_a_line` (10 rev/s at 6 m/s: `J = 6` is clipped to 1.6).
  - `test_a_stopped_and_a_reversed_shaft_give_no_force_and_a_line`; `test_a_craft_that_moves_backward` (`U_a < 0`: `J` clipped to the low end, finite).
  - `test_open_water_refuses_wrong_values` (three coefficients; a range with low above high; a wake fraction of 1).
  - `test_a_propeller_with_no_record_keeps_its_identity`.
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests of the task and the default tier: all pass.**
- [ ] **Step 5: `OpenWater` into `__all__`, `docs/interface.md` again. Commit.**

### Task 7: Captive and prescribed results, the loads by part, the health lines

**Files:**
- Modify: `src/hydrosandbox/case/result.py`, `src/hydrosandbox/sim/simulator.py`, `src/hydrosandbox/sim/validity.py`, `tests/sim/test_simulator.py`
- Create: `tests/sim/test_viscous_results.py`

**Interfaces:**
- Consumes: `EngineRun.drag`, `appendages`, `appendage_loads`, `read_strip_drag`.
- Produces:
  - `PartLoads` gets `viscous_wrench_body` ((6,) or (K, 6): the section drag of the part plus the junction drag of the part) and `strip_drag_n` ((strips, 3) or (K, strips, 3)); with no viscous record they are arrays of zeros. `wrench_body` and `strip_force_n` stay those of the lattice.
  - `PodLoads` (frozen): `part: Pod`, `wrench_body`. `LoadsView.of(part)` takes a lifting part or a pod (a pod with no viscous record: zeros); another part is refused as today, and the message lists the lifting parts and the pods.
  - `Result.total_wrench_body` is the sum of the lattice wrench, the viscous wrench of each part and the wrench of each pod. `Result.document()`: with a viscous record each part has the keys `viscous_wrench_body` and `strip_drag_n`, and a list `pods`; with none, the document of today.
  - `DragCheck` in `sim/validity.py` (beside `ChordCheck`): `captive_lines(drag: StripDrag, flap) -> tuple[str, ...]` and `march_lines(steps) -> tuple[str, ...]` (runs of steps in one line, as `ChordCheck.march_lines`): the stall line (the part, the strips, the largest value, the limit, and the words "the lift of the lattice has no stall"), a Reynolds number outside the axis, a flap angle outside the axis.
  - The simulator makes `Appendages` at build when the record is on and adds its notes and the table notes to the health of each result.
- A captive and a prescribed result have no propeller term and no line for it.

- [ ] **Step 1: Write the failing tests** (`tests/sim/test_viscous_results.py`; the boat with `hs.Config(dt_s=..., viscous=hs.Viscous(tables))`, the two engines where the test is cheap):
  - `test_the_total_is_the_sum_of_the_parts_and_the_pods`; `test_the_strips_add_to_the_part` (the section drag of the strips plus the junction drag is `viscous_wrench_body[:3]`).
  - `test_the_drag_of_the_boat_at_its_trim_point`: captive at 6 m/s, pitch 1.0756 deg, rake -0.6540 deg: the x part of the viscous wrenches of the lifting parts is -49.4 N within 5 % with the tripped setting and -25.6 N within 5 % with the free setting (the probe of 19.36; the probe took the lift coefficient from the strip force).
  - `test_the_tripped_tables_against_the_formula_at_zero_lift`: for each lifting part of the boat, `cd` of its table at `cl = 0`, flap 0 and the Reynolds number of 6 m/s is within 10 % of `2 C_F (1 + 1.2 t/c + 180 (t/c)^4)` with the ITTC 57 line (eq. 2.77 at zero ideal lift; the band of test 4 of 19.36).
  - `test_the_stall_line`: captive at 14 deg: one line that names the front foil and has "no stall"; the result is finite.
  - `test_a_speed_outside_the_tables_gives_a_line` (captive at 20 m/s).
  - `test_loads_of_a_pod`, `test_loads_of_a_propeller_is_refused`.
  - `test_the_document_with_no_viscous_record_is_that_of_today` and `test_the_document_with_the_record_has_the_new_keys`.
  - `test_a_prescribed_run_has_the_drag_at_each_step` (shapes (K, ...)).
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the tests of the task and the default tier: all pass.**
- [ ] **Step 5: Commit.**

### Task 8: The trim with the new terms and the third row

**Files:**
- Modify: `src/hydrosandbox/sim/trim.py`, `src/hydrosandbox/sim/simulator.py` (`trim_problem`, `_trim_captive`, `thrust_of`, `command`), `tests/trim_craft.py`, `tests/sim/test_trim.py`, `tests/sim/test_trim_problem.py`
- Create: `tests/sim/test_trim_force_x.py`

**Interfaces:**
- Consumes: Tasks 3 to 7.
- Produces:
  - `TrimContext` gets `viscous: Viscous | None`, `appendages: Appendages | None`, `frames`; its `captive` returns the lattice wrench and the `StripDrag | None`.
  - `TrimProblem.solved_rows` is `(rows.force_x, rows.force_z, rows.moment_y)` when a propeller of the vessel has an `OpenWater` record, else `(rows.force_z, rows.moment_y)`. With three rows: `candidates` gets each shaft command of such a propeller that is not tied, after the servo commands; a tie takes shaft commands (shaft to shaft only); a pinned shaft command has the role `"pinned"`.
  - `TrimProblem.point(values) -> tuple[nu, angles, speeds]`: `speeds` maps the `speed` signal of each shaft to its command value (the tie target for a tied shaft; 0.0 for a shaft that is not pinned, not tied and not a candidate). Every caller moves.
  - `TrimProblem.residual(wrench_flow, values)` adds, to the weight and the buoyancy: the appendage wrench (with a viscous record) and the propeller wrench (with an `OpenWater` record). `wrench_flow` is the lattice wrench plus the section drag wrench: `captive_solve` and `settle` give that sum (`Settled.wrench`), and `settle` keeps the lines of `propeller_loads`.
  - The step of the differences for a shaft command is `SHAFT_STEP_REVPS = 0.5`.
  - `Trim` keeps `thrust_needed_n = -rows_left[force_x]` for a trim with two rows; for a trim with three rows it is `nan` and `Simulator.thrust_of(trim)` gives an empty mapping. `Trim.speeds: Mapping[Signal, float]` (the shaft speeds of the trim). `Simulator.command(trim)` gives each shaft command its value of `trim.speeds`.
  - `tests/trim_craft.py`: `propelled_boat_craft(viscous: bool = True, transition: str = "tripped")`: the boat with an `OpenWater` record (the cubic of Task 6, `j_range` (0.2, 1.6)) on its propeller and the tables of `tests/data/tables`; its pins are those of the boat plus nothing for the shaft.

- [ ] **Step 1: Write the failing tests:**
  - `test_three_rows_with_an_open_water_record` (`solved_rows`, `candidates` end with the shaft command) and `test_two_rows_with_no_record` (the boat of today: nothing changes; `BUOYANT_BOAT (1.0756, -0.6540, 13.119)` stays).
  - `test_the_trim_of_the_propelled_boat`: speed pinned at 6 m/s: `row_left(rows.force_x)` is inside `tolerance_of(rows.force_x)`; the shaft speed is inside its limits and above 0; `thrust_needed_n` is `nan`; `thrust_of` is empty; the sum of the propeller thrust at the trim point equals the drag of the craft there to the tolerance. Declare the pitch, the rake and the shaft speed that the run gives (4 digits) for the tripped and the free setting.
  - `test_the_shaft_pinned_and_the_surge_free_gives_the_speed_back`: pin the shaft at the value of the trim above, free surge with a guess of 5.5 m/s: the speed is 6 m/s within 1e-3.
  - `test_a_wrong_count_is_refused`: the propelled boat with the speed pinned and the shaft pinned (2 free for 3 rows): `IllPosedTrim` that names the rows.
  - `test_a_tie_of_two_shafts` (a craft with two propellers, in `tests/trim_craft.py`: the propelled boat with a second propeller mirrored in y): tied, the trim solves; not tied, `IllPosedTrim`.
  - `test_a_tie_of_a_shaft_to_a_servo_is_refused`.
  - `test_the_boat_with_the_viscous_record_and_no_propeller_needs_more_thrust`: `thrust_needed_n` is 13.12 N plus the drag terms (within 5 % of 13.1 + 49.4 + the two junctions 0.85 + the pod of the boat computed in the test).
  - `test_the_stall_line_is_in_the_health_of_a_trim` (a pin of a flap at a large angle).
  - Change `tests/sim/test_trim_problem.py:271` and `:310-320` (a shaft tie and a shaft pin on a craft with no record keep the behaviour of today; on the propelled boat they follow the new rule).
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `tests/sim`, the default tier and `tests/validation/test_trim_engines.py`: all pass.** The MiniPOC has no record yet: its trims do not change.
- [ ] **Step 5: Commit.**

### Task 9: `linearize` and the linear model

**Files:**
- Modify: `src/hydrosandbox/sim/linearize.py`, `src/hydrosandbox/sim/linear.py`, `tests/sim/test_linearize.py`, `tests/sim/test_linear_model.py`

**Interfaces:**
- Consumes: Task 8 (`point` with speeds, `residual` with the new terms, `settle`).
- Produces: `Jacobian.columns` ends with the shaft commands of the propellers that have an `OpenWater` record (after the servo commands). Each difference of `linearize` holds the lattice wrench, the section drag, the appendage wrench and the propeller wrench at its point (the velocity columns, the attitude columns where the terms depend on the attitude: they do not, the command columns). `LinearModel.inputs` has the `speed` signal of a shaft for a shaft column; `b_of(state_row, shaft.speed)` works.

- [ ] **Step 1: Write the failing tests:**
  - `test_the_jacobian_has_a_shaft_column` (the propelled boat) and `test_no_shaft_column_with_no_record` (`tests/sim/test_linearize.py:125-128` stays for the boat of today).
  - `test_the_surge_row_has_the_slope_of_the_drag_and_the_thrust`: `jacobian.of(rows.force_x, flight.surge)` on the propelled boat is within 5 % of a central difference of two captive results plus `propeller_loads` at `u +- 0.05 m/s` (computed in the test, straight wake: the wake part of this row is small; if it is not within 5 %, report the two values).
  - `test_the_shaft_column_is_the_slope_of_the_thrust`: `jacobian.of(rows.force_x, shaft.command)` equals the central difference of `propeller_loads` at `n +- 0.5` rev/s to 1e-6 relative; the `moment_y` entry is that of the thrust line.
  - `test_the_linear_model_has_a_shaft_input_and_a_speed_mode`: the model of the propelled boat has an input for the shaft speed, and `a_of(flight.surge, flight.surge) < 0`; declare the eigenvalues that the run gives.
  - `test_the_models_of_today_do_not_change` (the boat: the eigenvalues of `tests/sim/test_linear_model.py` stay).
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `tests/sim` and the default tier: all pass.**
- [ ] **Step 5: Commit.**

### Task 10: `advance` with the new terms

**Files:**
- Modify: `src/hydrosandbox/sim/advance.py`, `src/hydrosandbox/sim/simulator.py`, `tests/sim/test_advance.py`, `tests/sim/test_state.py`, `tests/flight_craft.py`
- Create: `tests/sim/test_advance_force_balance.py`

**Interfaces:**
- Consumes: Tasks 3 to 9.
- Produces:
  - `make_state(trim, held)`: each shaft speed starts at `trim.speeds` (0 for a shaft that the trim does not have).
  - One step: after `actuator_step`, the flow step at `state._nu` and the angles of the step; `wrench = lattice + section drag + appendage_loads(nu = state._nu, angles of the step) + propeller_loads(nu = state._nu, angles and shaft speeds of the step) + weight + buoyancy + outside`. `measure_inertia` uses the lattice wrench only (`EngineStep.part_wrench`).
  - `Outputs.loads.of(part)`: the `PartLoads` of Task 7 for a lifting part, `PodLoads` for a pod, and `PropellerLoad` for a propeller with an `OpenWater` record. `Outputs.joint_load_of(servo)`: the flow part takes the viscous wrench of the lifting parts of the joint and the wrench of the pods of the joint.
  - `Outputs.health` gets the lines of `propeller_loads`, and the lines of `DragCheck` for the step.
- With no record, `advance` gives the outputs of today bit for bit on the reference.

- [ ] **Step 1: Write the failing tests** (`tests/sim/test_advance_force_balance.py`; the propelled boat of Task 8):
  - `test_a_state_starts_at_the_shaft_speed_of_the_trim`, and `test_the_first_step_has_the_thrust_of_the_trim` (`out.loads.of(propeller).thrust_n` within 1e-6 relative of the trim value).
  - `test_a_release_holds_the_trim_with_the_real_thrust`: 2 s (400 steps) with `sim.command(trim)` and no `outside`: each body velocity stays within 0.001 m/s (0.001 rad/s) of the trim (the bands of test 7 of 19.36).
  - `test_more_shaft_speed_makes_the_craft_faster`: the shaft command 5 % above the trim, the pitch and the lateral motion held: after 4 s the surge is above the trim and still below the speed that a trim with that shaft pinned gives; no fault.
  - `test_a_kick_of_the_surge_against_the_linear_model`: a kick of 0.05 m/s, heave, pitch and the lateral motion free: from 0.5 to 2 s the surge of the march is within 0.002 m/s of the model (a call of the plan: the size of test 9 of 19.34 was 0.00029 m/s on the heave; report the measured largest difference).
  - `test_the_loads_of_a_step_add_up`: the sum of the lattice, viscous, pod and propeller wrenches, the weight and the buoyancy is the wrench that the body update had (read through `acceleration_of` and the mass matrices, as the tests of 19.34 do).
  - `test_the_joint_load_has_the_viscous_part` (the rake joint of the boat: `flow_nm` with the record is not that with none; the difference is the moment of the viscous wrench of the elevator and the rudder about the axis).
  - `test_the_inertia_matrices_do_not_change_with_the_record` (`mass_added` and `K` of the boat with and with no viscous record are equal to 1e-9).
  - `test_the_two_engines_fly_the_same_with_the_terms` (100 steps: the body velocities within 1e-5).
  - `test_a_stalled_strip_gives_a_line_and_the_flight_goes_on`.
  - Change `tests/sim/test_state.py:148-149` (a shaft speed of a state of a trim with two rows stays 0).
- [ ] **Step 2: Run them: they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `tests/sim`, the default tier and `tests/validation/test_flight_engines.py`: all pass.**
- [ ] **Step 5: Commit.**

### Task 11: The MiniPOC and the kitefoil get their data

**Files:**
- Create: `vessels/minipoc/assets/minipoc_propeller_cfd_curves.csv` (a byte copy), `vessels/minipoc/project/tables/*.npz`, `vessels/kitefoil/project/tables/*.npz`
- Modify: `vessels/minipoc/define.py`, `vessels/minipoc/assets/SOURCES.md`, `vessels/minipoc/project/*.json` (made again by `main()`), `vessels/kitefoil/define.py` (a function that reads its tables, if needed), `tests/vessels/test_minipoc.py`, `tests/vessels/test_kitefoil.py`, `tests/trim_craft.py`, and each test that pins a MiniPOC value that moves (`seams.md` section 9: `tests/sim/test_trim.py`, `test_state.py:72`, `test_linear_model.py:214-231`, `test_advance.py`, `test_linearize.py:72-86`, the MiniPOC tests of the validation tier), `README.md`

**Interfaces:**
- Consumes: all tasks before.
- Produces: the MiniPOC vessel has `OpenWater` on its two propellers; `vessels.minipoc` and `vessels.kitefoil` each give a function `tables() -> tuple[SectionTable, ...]` that reads `project/tables/`; `minipoc_craft` of `tests/trim_craft.py` ties `shaft_stbd.command` to `shaft_port.command`.

- [ ] **Step 1: Copy the curve file.** `cp /home/denis/chGit/fcs-sandbox2/packages/fcs-vessels/src/fcs_vessels/assets/minipoc/minipoc_propeller_cfd_curves.csv vessels/minipoc/assets/`. Write into `SOURCES.md`: the file, its path, its SHA-256, its bytes, the commit of `fcs-sandbox2` at which it is read (`git -C /home/denis/chGit/fcs-sandbox2 rev-parse HEAD`; do not change that repository), "five files", and the sentence that Denis approved this copy on 2026-11-27 and that who made the CFD is not stated. Its columns: `J, KT, 10KQ, EtaO`, 13 rows, `J` 0.2 to 1.6.
- [ ] **Step 2: Write the failing tests** in `tests/vessels/test_minipoc.py`: five asset names and their SHA; `test_the_open_water_record_of_the_minipoc`: `kt` is `(0.503559, -0.42431, 0.125257, -0.039024)` and `kq` is `(0.099406, -0.08904, 0.051152, -0.020949)` to 1e-5, `j_range == (0.2, 1.6)`, `wake_fraction == 0.0`; the cubic is within 0.19 % of the largest `K_T` and 0.93 % of the largest `K_Q` at the 13 points (bands 0.25 % and 1.0 %); the notes do not have "thrust curve" and still have "ramp".
- [ ] **Step 3: The importer** reads the file, fits the two cubics with `numpy.polyfit(J, K, 3)` (`K_Q = 10KQ / 10`), gives each propeller its `OpenWater`, lists the file in `_source_files()`, and takes "the thrust curve of the propellers ... and the wake fraction 0" out of the import note. Run `main()` to write the project again.
- [ ] **Step 4: Make the tables** with `scripts/make_section_tables.py` for the MiniPOC (its speed range) and for the kitefoil (`--speed-max 10`) into `project/tables/`. Report the print of the script (the confidence of each branch; 19.36 found 0.04 to 0.23 for the 18 % sections of the MiniPOC) and the size of the files. Add `test_the_tables_of_the_craft_belong_to_it` for the two craft (each section of each lifting part has a table with its id and hinge).
- [ ] **Step 5: Move the MiniPOC tests.** `minipoc_craft` gets the shaft tie. Run the default tier and the MiniPOC tests of the validation tier; each declared MiniPOC value that moves is declared again with the old and the new value in the commit message and in the report (the trim angles of `tests/sim/test_trim.py:24-31`, the heave `K` and `Ma`, the eigenvalues, the release). A band is not changed: a band that fails is a strict `xfail` with its guard, by the global rule. Add `test_the_trim_of_the_minipoc_with_the_drag` (tripped and free, speed pinned at 6 m/s, the two shafts tied: the row `force_x` inside its tolerance; the shaft speed between 45 and 65 rev/s (the probe gave 51.9 and 55.3 with no junction term); declare the values) and `test_a_release_of_the_minipoc_holds_its_trim` (2 s, 0.001 m/s).
- [ ] **Step 6: README.** The sections "Free flight", the trim text and the limits: the stand-in thrust and "no viscous effect" lines (`README.md:590, 865, 923, 964, 1118`) say what exists now: the viscous record, the two settings and what the bracket means, the open-water record, the third row, the limits of 19.36 (the jet of a propeller, the torque of a shaft, the pod side force, the lift of the lattice). One python block shows a trim with three rows on a craft of the README (`tests/test_readme.py` runs the blocks).
- [ ] **Step 7: Run the default tier and the whole validation tier: report passed, failed, expected failures and the time. Commit.**

### Task 12: Records, the validation page and the results block

**Files:**
- Create: `tests/validation/data/martinezbarbera2025_deep.json`, `tests/validation/data/ocanablanco2017_drag.json`, `tests/validation/test_force_balance.py`
- Modify: `scripts/validate_stage2a.py` (new record items), `docs/validation/stage2a.json`, `docs/validation/stage2a.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (a block "Results of 19.36" after the section)

**Interfaces:**
- Consumes: all tasks before.
- Produces: record items `force_balance_trim` (the trim of the boat with a propeller, of the MiniPOC and their shaft speed, thrust, shaft power and drag by term, for the two settings), `kitefoil_drag` (below), `force_balance_step_time`.

- [ ] **Step 1: Type the data.** `martinezbarbera2025_deep.json`: the rows of tables B1 to B3 at `h_c = 9.5` (corpus file `corpus/hydrodynamics/hydrofoil/martinezbarbera2025/martinezbarbera2025.md` of `/home/denis/myGit/marine-alexandria`, lines 513 to 600; read-only), each with `alpha_deg, speed_ms, n, cl, u_cl, cd, u_cd`: (-5, 3.5, 2, -0.1145, 0.0057, 0.0465, 0.0020), (-5, 4, 2, -0.1126, 0.0046, 0.0446, 0.0016), (-2.5, 3.5, 1, 0.1206, 0.0058, 0.0481, 0.0020), (-2.5, 4, 1, 0.1221, 0.0047, 0.0462, 0.0016), (-1.25, 3.5, 1, 0.2415, 0.0074, 0.0518, 0.0020), (-1.25, 4, 1, 0.2407, 0.0066, 0.0500, 0.0017), (0, 4, 5, 0.3708, 0.0091, 0.0660, 0.0020), (0, 3.5, 3, 0.3643, 0.0096, 0.0649, 0.0023), (1.25, 3.5, 1, 0.4793, 0.0117, 0.0702, 0.0023), (1.25, 4, 1, 0.4791, 0.0113, 0.0677, 0.0020), (2.5, 3.5, 1, 0.5927, 0.0140, 0.0818, 0.0025), (2.5, 4, 1, 0.5954, 0.0137, 0.0792, 0.0022), (5, 3.5, 2, 0.8308, 0.0193, 0.1116, 0.0030), (5, 4, 2, 0.8426, 0.0194, 0.1081, 0.0028), (10, 3.5, 1, 1.1505, 0.0259, 0.2272, 0.0053); check each against the corpus file; the reference area `0.0590 m2`, the mean chord `0.0735 m`, fresh water (take the density and the viscosity that the paper states; if it states none, 1000 kg/m3 and the fresh water value of `ittc2024` at the temperature of the paper, and say so in the file), the note that the force is that of the whole assembly at a Reynolds number of 2.5e5 to 2.9e5. `ocanablanco2017_drag.json`: the drag coefficient at cruise 0.02594, friction 0.01583 (+- 0.00069), pressure 0.00942, read from figures (+- 0.002), reference area and speed as the source gives them (`seams.md` does not have them: read `ocanablanco2017` in the corpus; if the reference area or the Reynolds number is not stated, write that and keep the record to what can be compared).
- [ ] **Step 2: The record item `kitefoil_drag`** (reference engine, captive): the kitefoil with its tables, fresh water, at each row of the tank data: `cl` and `cd` on the reference area of the paper for the free and the tripped setting, with the drag by term (induced, section drag by part, fuselage). And at 10 m/s, incidence 0, against the RANS number. No band. The page says: the lift is that of the lattice; the mast is wet over its full span here; the kitefoil has no junction term (its mast does not meet the wing in the mesh); the Reynolds number of the tank is in the transition regime.
- [ ] **Step 3: The record item `force_balance_trim`** and `tests/validation/test_force_balance.py`: `test_the_record_of_the_trims_is_current` style checks as the other record tests have; `test_the_kitefoil_record_is_finite_and_has_the_two_settings`; `test_the_tripped_drag_is_above_the_free_drag_above_3e5` (for each lifting part of the three craft at its reference speed, when the Reynolds number of the part is above 3e5: tripped `cd` at `cl = 0` is above free; below it, record the ratio only).
- [ ] **Step 4: The step time** (`force_balance_step_time`): in one quiet session, `advance` p50 of 300 steps, three times, from a release of the trim: the boat with a propeller and the MiniPOC at 6 m/s, with and with no viscous record; whole step, flow part, host part; the machine load. Compare with 19.34 (boat 2.09 to 2.18 ms, MiniPOC 4.16 to 4.26 ms at 6 m/s).
- [ ] **Step 5: Write the page** (`pixi run python scripts/validate_stage2a.py --record --items ...` then `--page`; `tests/validation/test_record_page.py` passes).
- [ ] **Step 6: The block "Results of 19.36 (date)"** in the design file, after section 19.36: a table of the tests 1 to 11 of the design with the measured value and the band; the trims and shaft speeds for the two settings; the kitefoil record (a small table: measured `cd`, free, tripped, at each incidence); the step times with their conditions; "What differs from the design" (each ruling of the ledger in one line); "Waits for Denis". Each number is said to be measured or estimated.
- [ ] **Step 7: Run the default tier and the validation tier. Commit.**
