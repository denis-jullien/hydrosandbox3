# The Flap Hinge Load Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each step of a flight gives, for each flap, the moment of the water about the hinge axis: a viscous value from section tables made by XFOIL, and a check value from the lattice.

**Architecture:** The table script gets an XFOIL runner that needs no screen; a section table with a hinge gets a hinge value `ch` against XFOIL's own lift `ch_cl`. On the host, one function reads that value for each strip of a flap with the lift coefficient and the speed that the engine step already gives (`StripDrag`), and sums the flap moment. The two engines get one new output, the moment of the ring forces behind each hinge. `Outputs.flap_load_of(flap)` gives the two values.

**Tech Stack:** Python 3.14, NumPy, Warp (the device engine), XFOIL 6.99 (`/usr/bin/xfoil`, a system program) and `cc`, aerosandbox and NeuralFoil in the pixi environment `tables` only.

**Spec:** `docs/superpowers/specs/2026-12-06-flap-hinge-load-design.md` (approved by Denis, "ok", 2026-12-06). It adds to `docs/superpowers/specs/2026-11-19-simulator-design.md`, 19.34 ("The joint load") and 19.36 ("The section tables", "The section drag of a strip").

## Global Constraints

- The worktree is `~/claude-scratch/2026-12-06/flap-hinge-worktree`, branch `flap-hinge-load`. All work is there. The main checkout stays on `main`, untouched. Other repositories and `references/` are read-only.
- Commits: one line, a short subject plus the load-bearing facts and numbers, no co-author line. Stage by path (`git commit -m ... -- <paths>`); never `-a`/`-A`, no `git stash`, no amend. Never stage `.trail/` or `.superpowers/`. Never run `trail`.
- A refactor deletes the old surface and moves the callers in the same commit. No shim, no second reader of an old file form.
- No bare `python`: `pixi run python` (the table script and its tests: `pixi run -e tables ...`). In zsh quote globs and `--include=` patterns. `grep` is ugrep: `command grep -a`. No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`, `examples/`.
- Tests: a task and a fix round run only the test files of their change. The whole tiers run one time at the end (Task 7, by the controller). No new test above about 10 s without the word of the controller. A reviewer runs nothing.
- Each heavy job runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`, one at a time. One shared GPU: leave 1 GB; check `uptime` before a time measure.
- **No window on the screen of a person.** XFOIL runs only through the runner of Task 1 (graphics off, no `DISPLAY`, the preloaded library). Never run `xfoil` with graphics on.
- Physics: body axes are forward, starboard, down. Each equation traces to a source of the corpus or is named "a call of the design"; a gap is reported, not filled. Comments, messages and documents: short sentences, at least 80 % Simplified Technical English.
- Bands are hard. A miss is reported to the controller; no band, tool, setting, craft or grid is changed to pass.
- No test and no measure writes under `vessels/` or `tests/baseline`. `tests/baseline/typed_crafts.json` changes only by its tool (`tests/baseline/update.py`), with a ruling of the controller.
- `~/claude-scratch/2026-12-06/` is the place for large or lasting scratch files; `/tmp` is a RAM disk.

## Measured before the plan (2026-12-06)

Probe files: `~/claude-scratch/2026-12-06/hinge-probe/toll.py`, `~/claude-scratch/2026-12-06/cmplxfoil-spike/xfoil-headless/`.

The 12 values of check 0: NACA 0009 of aerosandbox (`asb.Airfoil("naca0009").repanel(n_points_per_side=120)`), flap by `add_control_surface(deflection=<deg>, hinge_point_x=0.8)`, `PANE`, `VISC 1.43e6`, `ITER 200`, `FNEW 0.8 0`. The value is the print of `FMOM` (XFOIL sign: positive trailing edge up).

| Flap, deg | Incidence, deg | Free (`n_crit` 9) | Tripped (`XTR 0.05 0.05`) |
|---|---|---|---|
| 0 | -2 | -0.000048 | -0.000417 |
| 0 | 0 | 0.000000 | -0.000000 |
| 0 | 2 | 0.000049 | 0.000417 |
| 2 | 0 | 0.001134 | 0.000990 |
| -2 | 0 | -0.001134 | -0.000989 |
| 10 | 0 | 0.005186 | 0.004817 |

Check 2, tripped, slopes for each degree by the flap chord squared (central differences over 2 degrees), against Toll (`grumman1965`, tables 3.3.4.2-II and 3.3.4.3-II, the rows of the true contour, read in the corpus on 2026-12-06):

| Section, flap chord, Reynolds | Incidence slope: Toll, XFOIL, ratio | Flap slope: Toll, XFOIL, ratio |
|---|---|---|
| NACA 0009, 0.15, 1.43e6 | -0.00350, -0.00404, 1.16 | -0.0101, -0.01136, 1.12 |
| NACA 0009, 0.20, 1.43e6 | -0.00450, -0.00521, 1.16 | -0.0112, -0.01237, 1.10 |
| NACA 0009, 0.30, 1.43e6 | -0.00700, -0.00774, 1.11 | -0.0127, -0.01375, 1.08 |
| NACA 0009, 0.40, 1.43e6 | -0.00950, -0.01007, 1.06 | -0.0140, -0.01522, 1.09 |
| NACA 0015, 0.30, 1.43e6 | -0.00235, -0.00495, 2.11 | -0.0085, -0.01135, 1.33 |
| NACA 23012, 0.20, 2.19e6 | -0.00400, -0.00423, 1.06 | -0.0088, -0.01141, 1.30 |

Free setting, ratios in the same order: incidence -0.10, 0.13, 0.46, 0.61, 2.10, 0.57; flap 1.30, 1.27, 1.24, 1.20, 1.61, 1.40. The whole probe took 2.1 s.

The sections of the crafts of Denis against Toll's correlation (per degree, `c_h_alpha = -0.006 - 0.02 E + 0.0005 phi`, `c_h_delta = -0.0105 - 0.02 E + 0.0004 phi`, `E` the flap chord ratio, `phi` the trailing-edge angle in degrees), tripped XFOIL, probes `minipoc.py` and `poc.py` of the probe folder. A correlation is not a measurement of these sections.

| Section | Thickness, flap chord, trailing-edge angle | XFOIL incidence slope, flap slope | Ratio to the correlation |
|---|---|---|---|
| MiniPOC front foil (`YAN_Minipoc_v6`), Re 6e5 | 16.3 %, 0.405, 6.4 deg | -0.01128, -0.01560 | 1.03, 0.97 |
| POC front foil (`POC_fwd_cfdv7_260507`, file `260617_lowermain_front_B.foil`), Re 1e6 to 3e6 | 16.0 %, 0.351, 10.5 deg at the edge (17.9 deg mean over the last 20 %) | -0.00732 to -0.00800, -0.01197 to -0.01352 | 0.94 to 1.03, 0.90 to 1.01 (with 17.9 deg: 1.8 to 2.0, 1.15 to 1.30) |

For the POC section the hinge coefficient at incidence 0 and flap 0 (the camber) is -0.19 (tripped) to -0.24 (free), by the flap chord squared. It is larger than the flap term at 5 degrees (-0.06) and the incidence term at 2 degrees (-0.015). No source of the corpus has a measurement of this term (`grumman1965` 3.3.4.1: "neglected in the literature").

## Bands (approved by Denis with this plan, "ok", 2026-12-06; hard)

- **B0** (check 0): the runner gives the 12 values above, digit by digit.
- **B2** (check 2), tripped, the four NACA 0009 cases: the flap slope is within 20 % of Toll and the incidence slope within 25 % (measured: 8 to 12 % and 6 to 16 % high).
- No band, recorded only: NACA 0015 and NACA 23012 (above), each free value, check 3 (the tails) and check 4 (the lattice against theory).
- **B5** (check 5): `section_nm` of the two engines agree within the tolerance that the tests of `tests/solver/device/test_drag.py` use for the section drag; `lattice_nm` within the tolerance that `tests/solver/device/test_loads.py` uses for the part wrench.

## Rulings of the plan (each is the controller's, with its cost; Denis can undo it)

- **H1.** `section_nm` is computed on the host from `StripDrag.strip_cl` and `strip_speed_ms`, which the two engines give each step. The design says "in the two engines". One code, the same rule; no kernel changes. Cost if wrong: a host cost each step (estimate 0.05 ms; Task 7 measures it), and a move into the kernels later.
- **H2.** A new `HINGE_MAKER_VERSION` enters the key of a table job only when the job has a hinge. The key and the file of a table with no hinge do not change. Cost if wrong: none seen.
- **H3.** Check 3 (the tails of `silverstein1940`) cannot be measured before the strip rule exists. Task 6 measures it and records it; it gates nothing. Denis sets its band after the report. Cost: the strip rule of this build has no hard check against a wing.
- **H4.** The test against Toll needs XFOIL, so it has the mark `tables` (run by `pixi run -e tables test-tables`), not the default tier.
- **H5.** The script builds the preload library into a temporary folder at each run (0.05 s). No kept build.
- **H6.** `FlapLoad` is not kept in the store and no command or studio view shows it (design, call 6).
- **Rulings during the build (R1 to R10, the ledger has each with its cost).** The ones that change this plan or the design: **R3** the hinge point of `FNEW` is on the camber line of the base section at the hinge place, for each flap angle (aerosandbox turns the aft part about a point of the lower or the upper surface). **R5, R8, R10** a direction of a sweep stops at the first `NaN` line, after 3 points in a row that do not converge, or after 3 s with no output; XFOIL runs with `GFORTRAN_UNBUFFERED_ALL=1`; two builds of a table are equal bit by bit. **R6** a sweep with fewer than 5 converged points is an empty cell, not a failed job (`ch_empty` counts them); a reading there uses the nearest cell of the flap axis that has a branch and gives the health line. **R7b** `ch_cl_gap` is taken at the flap node nearest 0, incidence -5 to +5 degrees. **R9** (Denis, 2026-12-06: "could we always run triped?") the hinge value is made with the tripped setting only: `ch`, `ch_cl` are `(F, R, A)`; a solve with `transition="free"` reads the same value and the build says so in one note.
- **H7.** The incidence slope of the NACA 0015 is 2.1 times Toll, with the two settings. The measured slope falls with the trailing-edge angle (Toll's correlation, `grumman1965` Eq. 3.3.4.2-6 and 3.3.4.3-8) and XFOIL does not follow it. It is a stated limit, in the README: the error grows with the trailing-edge angle. Denis, 2026-12-06 ("but t poc/minipoc section are thick no ?", then "ok"): build as planned, state the limit, record the two craft sections.

## Review Focus

1. XFOIL does not converge at a point, or stops, or runs past its time limit: the point is a hole, never a value of the point before. (Task 1 test.)
2. The lift coefficient, the Reynolds number or the flap angle of a strip is outside the hinge branch: the end value and a health line; nothing extrapolated. (Tasks 3, 4 tests.)
3. A strip with no speed (no forward motion): its moment is 0, no NaN. (Task 3 test.)
4. A solve with no section tables: `section_nm` is None and `lattice_nm` is a number. A craft with no flap, a joint, a flap of another craft: `UnknownKeys`. (Task 4 test.)
5. A machine with no `xfoil` or no `cc`: the script stops before it makes a table and names the program. A table job with no hinge needs neither. (Task 1, Task 2 tests.)

---

### Task 1: The XFOIL runner with no screen

**Files:**
- Create: `scripts/xfoil_hinge.py`, `scripts/nofpe.c`
- Create: `tests/solver/test_xfoil_hinge.py` (each test has the mark `tables`)
- Modify: `pixi.toml:116` (`test-tables` also runs `tests/solver/test_xfoil_hinge.py`)

**Interfaces:**
- Produces:
  - `class HingeSweep(NamedTuple)`: `ch: NDArray[np.float64]` (A,), `cl: NDArray[np.float64]` (A,), each NaN at a hole; `version: str` (the version line that XFOIL prints).
  - `def hinge_sweep(coordinates: NDArray[np.float64], hinge: tuple[float, float], alpha_deg: NDArray[np.float64], re: float, n_crit: float, xtr: float, *, time_limit_s: float = 60.0) -> HingeSweep`. `coordinates` (N, 2) in the Selig order; `hinge` the point of `FNEW`; `xtr` 1.0 for the free setting. `ch` is by `1/2 rho V^2 c^2` in the sign of `hs`: **minus** the print of `FMOM`.
  - `def programs() -> None`: `SystemExit` that names `xfoil` or `cc` when one is not on `PATH`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_xfoil_hinge.py`:
  - `test_the_runner_gives_the_values_of_the_spike`: for the two settings and the six rows of "Measured before the plan", `-hinge_sweep(...).ch` formatted with 6 decimals equals the table (B0). Build the coordinates as that section says.
  - `test_the_tripped_slopes_are_near_toll`: the four NACA 0009 cases; `abs(ratio - 1) <= 0.20` for the flap slope and `<= 0.25` for the incidence slope (B2). Slopes as in `~/claude-scratch/2026-12-06/hinge-probe/toll.py`.
  - `test_a_point_that_does_not_converge_is_a_hole`: NACA 0009, flap 0, incidences `[0, 2, 60, 4]` at `re=1.43e6` with `ITER` as the runner sets it: index 2 is NaN in `ch` and `cl`; indices 0, 1 are finite. If 60 degrees converges, use the first incidence above 30 that does not; say which in the report.
  - `test_the_time_limit_makes_holes_not_an_error`: `time_limit_s=0.01` gives all NaN and no exception.
  - `test_no_display_reaches_xfoil`: with `DISPLAY` set in the environment of the test to `:99999`, the sweep of the first test still gives its values (the runner removes `DISPLAY` and `WAYLAND_DISPLAY`).
  - `test_a_missing_program_is_named`: with `PATH` empty (monkeypatch), `programs()` raises `SystemExit` whose text has `xfoil`.
- [ ] **Step 2: Run** `pixi run -e tables pytest -q -m tables tests/solver/test_xfoil_hinge.py`. Expected: FAIL, no module `xfoil_hinge` (the tests import it as `scripts.xfoil_hinge` or by path, as `tests/solver/test_make_tables.py` imports the script).
- [ ] **Step 3: Write `scripts/nofpe.c`**: one function, `void _gfortran_set_fpe(int exceptions) { (void)exceptions; }`, with a comment that says why (the Ubuntu build of XFOIL traps floating-point exceptions and stops with graphics off; design, "What the spike measured").
- [ ] **Step 4: Write `scripts/xfoil_hinge.py`.** The command text: `PLOP`, `G F`, empty line, `LOAD <file>`, `PANE`, `OPER`, `VISC <re>`, `ITER 200`, `VPAR`, `N <n_crit>`, `XTR <xtr> <xtr>`, empty line, `FNEW <x> <y>`, then for each incidence `ALFA <a>` and `FMOM`, then empty line and `QUIT`. The environment: no `DISPLAY`, no `WAYLAND_DISPLAY`, `LD_PRELOAD` = the library built with `cc -shared -fPIC` from `scripts/nofpe.c` into a temporary folder. The order of the incidences inside a process: from the one nearest to zero upward, then `INIT` and from that one downward; the result is in the order of `alpha_deg`. A point is taken only when XFOIL prints no `Convergence failed` for it and its lift and its hinge moment are finite numbers; any other point, and each point of a process that ends early, is a hole. A `printf`-style text with `\n` inside an argument is one line: build the text with real line ends.
- [ ] **Step 5: Run the tests of Step 2.** Expected: PASS. A miss of B0 or B2 is not fixed by a change of a value or a band: stop and report.
- [ ] **Step 6: Commit** `scripts/xfoil_hinge.py scripts/nofpe.c tests/solver/test_xfoil_hinge.py pixi.toml`.

### Task 2: The hinge value in the section table, the job and the script

**Files:**
- Modify: `src/hydrosandbox/definition/section_table.py` (`SectionTable`, a new `HINGE_MAKER_VERSION`, `HINGE_TOOL`)
- Modify: `src/hydrosandbox/solver/table_jobs.py` (`TableJob.key`, `_mismatch`)
- Modify: `scripts/make_tables.py`
- Modify: each tracked table with a hinge under `tests/data/` (made again by the script)
- Test: `tests/definition/test_airfoil.py` or the file that tests `SectionTable` today (find it with `command grep -a -rl 'SectionTable' tests/definition`), `tests/solver/test_table_jobs.py`, `tests/solver/test_make_tables.py`, `tests/solver/test_test_tables.py`

**Interfaces:**
- Consumes: `hinge_sweep`, `programs` (Task 1).
- Produces, on `SectionTable` (after `confidence`, each with the default `None`):
  - `ch: NDArray[np.float64] | None`, `ch_cl: NDArray[np.float64] | None`: `(2, F, R, A)`, NaN at a hole; both None for a table with no hinge, both arrays for a table with a hinge.
  - `hinge_tool: str | None`: the tool text, `HINGE_TOOL` with the version of XFOIL in it.
  - `ch_filled: int | None`: the count of the holes that the script filled.
  - `ch_cl_gap: float | None`: the largest `abs(ch_cl - cl)` over the points that have both (the
    check of the lift of the design).
  - `HINGE_MAKER_VERSION: Final = 1`; `TableJob` gets `hinge_version: int | None` (None with no hinge), in the key only when not None.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_table_with_no_hinge_keeps_its_digest_and_its_file`: for each tracked table of `tests/data/` with `hinge_x_over_c is None`: `SectionTable.read(path).digest` equals the digest read before the change (pin the values in the test from the tree of today), and `write` to a temporary file gives the same arrays.
  - `test_a_table_with_a_hinge_needs_the_hinge_value`: `SectionTable(..., hinge_x_over_c=0.7)` with `ch=None` raises `InvalidDefinition` whose text has `make_tables`; with a hinge of None and `ch` given it raises too; shapes other than `(2, F, R, A)` raise.
  - `test_the_hinge_value_is_in_the_digest_and_the_file`: two tables that differ in one `ch` value have two digests; `write` then `read` gives equal arrays (NaN at the same places).
  - `test_an_old_file_with_a_hinge_is_refused`: a file written with the arrays of today (no `ch`) and a hinge: `SectionTable.read` raises `InvalidDefinition`; the message says to make the table again with `pixi run -e tables make-tables`.
  - `test_the_key_of_a_job_with_no_hinge_does_not_change` (pin one key of today) and `test_the_key_of_a_job_with_a_hinge_has_the_hinge_version`.
  - In `tests/solver/test_make_tables.py` (mark `tables`): `test_the_script_fills_a_hole_between_two_points_and_counts_it` (give `fill_holes` a sweep `[1.0, nan, 3.0, nan, nan]` on incidences `[0, 1, 2, 3, 4]`: result `[1.0, 2.0, 3.0, nan, nan]`, count 1); `test_a_sweep_with_too_few_points_fails_the_job` (the message names section, flap angle, Reynolds number, setting); `test_a_job_with_no_hinge_needs_no_xfoil` (`PATH` empty, a job with no hinge: the table is made).
  - In `tests/solver/test_test_tables.py`: `test_each_test_table_with_a_hinge_has_a_hinge_value` (finite `ch` at the incidence nearest 0 for each flap node, Reynolds node and setting) and `test_the_lift_and_the_drag_of_the_test_tables_did_not_change` (pin the SHA-256 of `cl`, `cd`, `cm`, `confidence` of each table with a hinge from the tree of today, before the tables are made again).
- [ ] **Step 2: Run them.** Expected: FAIL (no field `ch`).
- [ ] **Step 3: Change the record and the job** (`section_table.py`, `table_jobs.py`): the fields, `__post_init__`, `digest` (the new fields enter only when not None), `file_arrays`, `from_arrays`, the key, `_mismatch`.
- [ ] **Step 4: Change `scripts/make_tables.py`.** `def fill_holes(alpha_deg, values) -> tuple[NDArray[np.float64], int]`; `make_table` calls `hinge_sweep` for each setting, flap node and Reynolds node of a job with a hinge, with the coordinates that `aero` gives to NeuralFoil for that flap angle (factor the geometry out of `aero` into one function that the two callers use) and the hinge point of that turn; the sweeps run in a `ThreadPoolExecutor` (one XFOIL process each; workers = the cores of the machine less 2); `programs()` is called once, only when a job has a hinge. The least count of converged points of a sweep is 5. The script prints, for each table: the time, the count of holes filled, the count of holes left, and the largest `abs(ch_cl - cl)` over the points that have both, with its cell. The docstring of the script says all of this.
- [ ] **Step 5: Make the tracked tables with a hinge again.** List them (`hinge_x_over_c` not None) under `tests/data/crafts/kitefoil_typed/tables`, `tests/data/crafts/minipoc_typed/tables`, `tests/data/tables/boat`, `tests/data/tables/user`. Make each with the script from its job (the way `tests/solver/test_make_tables.py` and the README make a test table), under the memory scope. Write the time of each table in the report. **If the tables of one craft take more than 10 minutes, stop and report** (design, "What it costs").
- [ ] **Step 6: Run** `pixi run pytest -q tests/definition tests/solver/test_table_jobs.py tests/solver/test_test_tables.py tests/solver/test_drag_tables.py` and `pixi run -e tables pytest -q -m tables tests/solver/test_make_tables.py tests/solver/test_xfoil_hinge.py`. Expected: PASS. `pixi run lint`: clean.
- [ ] **Step 6b: The baseline.** Run the recorder of the baseline with `--check` for the crafts that read a changed table. A key that holds a table identity will differ. Do not run the tool that writes the baseline: give the list of the changed keys to the controller, who rules on it. If a changed key is not a table identity, or is a frozen key (`tests/baseline/test_frozen_keys.py`), stop and report.
- [ ] **Step 7: Commit** the four source files, the test files and the tables that changed (by path).

### Task 3: The hinge branch and the moment of a flap on the host

**Files:**
- Create: `src/hydrosandbox/solver/hinge.py`
- Modify: `src/hydrosandbox/solver/layout.py` (`Layout.strip_hinge_cos`)
- Modify: `src/hydrosandbox/solver/drag_tables.py` only if `_read` needs a public name for a second reader (no copy of the reader)
- Test: `tests/solver/test_hinge.py` (new), `tests/solver/test_layout.py`

**Interfaces:**
- Consumes: `SectionTable.ch`, `ch_cl` (Task 2); `DragBranch`, `_read`, `strip_runs`, `_table_for`, `CL_NODES` of `drag_tables.py`; `StripDrag`; `Layout.strip_flap`, `strip_chord_m`, `strip_width_m`, `hinge_axis`, `flap_signals`.
- Produces:
  - `Layout.strip_hinge_cos: NDArray[np.float64]` (S,): for a strip of a flap, the scalar product of the unit direction between its two hinge nodes (`lattice.nodes[i, hinge_index]`, `[i + 1, hinge_index]`, in the direction of `hinge_axis`) and `hinge_axis` of its flap; 0.0 for a strip with no flap.
  - `class HingeBranch`: `log_re0, dlog_re, n_re, flap0, dflap, n_flap` as `DragBranch`; `cl_low, cl_high (F, R)`; `ch (F, R, CL_NODES)`: `ch` at `CL_NODES` lift values, uniform from `cl_low` to `cl_high`; `borrowed (F, R)` bool. The rule of a cell is that of `drag_tables.branch_of`, on the points of the cell that have a value (finite `ch` and `ch_cl`), in the order of the incidence: the part from the smallest to the largest `ch_cl`, the lift made non-decreasing (running maximum), `ch` resampled linearly. A cell with fewer than 2 such points, or whose smallest lift comes after its largest, has no branch of its own: it takes the arrays of the nearest cell of the flap axis that has one, at the same Reynolds node (a tie: the smaller flap angle in absolute value), then of the nearest Reynolds node; `borrowed` is true there (ruling R6). A table with no cell that has a branch: `InvalidDefinition`.
  - `def hinge_branch_of(table: SectionTable) -> HingeBranch` (a table with no hinge: `InvalidDefinition`). The hinge value has one setting, the tripped one (ruling R9).
  - `class FlapTables`: the arrays of the branches in the padded form of `StripTables` (`cl_low, cl_high (T, Fmax, Rmax)`, `ch (T, Fmax, Rmax, CL_NODES)`, the axes), `strip_table (S, 2)`, `strip_mix (S,)`, `viscosity_m2s`.
  - `def flap_tables(craft: Craft, lay: Layout, solve: Solve) -> FlapTables | None`: None for a craft with no flap; the same matching of a strip to its two tables as `strip_tables`.
  - `class FlapMoments(NamedTuple)`: `flap_nm (F,)` or `(K, F)`; `strip_ch (S,)` or `(K, S)` (0 for a strip with no flap); `outside (S,)` bool or `(K, S)`: the lift coefficient, the Reynolds number or the flap angle was outside the branch, or the reading used a cell with `borrowed` true.
  - `def flap_section_moments(lay: Layout, tables: FlapTables, drag: StripDrag, flap_rad: ArrayLike, density_kgm3: float) -> FlapMoments`: for each strip `s` with a flap, `c_h` at `drag.strip_cl[s]`, `Re = drag.strip_speed_ms[s] * c / nu` and the flap angle; `dM = 0.5 * rho * speed**2 * c**2 * w * c_h * strip_hinge_cos[s]`; `flap_nm[f]` is the sum over the strips of flap `f`. A strip with speed 0 has `dM = 0`.

- [ ] **Step 1: Write the failing tests** in `tests/solver/test_hinge.py` (a made table with `ch = 0.03 * ch_cl - 0.5 * flap_rad`, `ch_cl = 0.1 * alpha_deg + 2.0 * flap_rad`, shape `(F, R, A)`, built with `tests/table_fixture.py`):
  - `test_the_branch_reads_the_table_at_its_points`: at a node of each axis, `ch` of the branch read at the `ch_cl` of that point is the `ch` of that point (1e-12).
  - `test_the_branch_ends_at_the_points_that_have_a_value`: with NaN at the two ends of a sweep, `cl_low`, `cl_high` are the `ch_cl` of the first and the last point with a value.
  - `test_the_moment_of_a_flap_is_the_sum_of_its_strips`: a rectangular foil with one flap on the whole span (use a craft of `tests/helpers.py` with a flap), a `StripDrag` made by hand with `strip_cl = 0.4`, `strip_speed_ms = 6.0`, flap 0.1 rad, density 1025: `flap_nm[0] == sum(0.5 * 1025 * 36 * c**2 * w * (0.03 * 0.4 - 0.5 * 0.1))` over the flap strips (rel 1e-12), and negative.
  - `test_a_strip_between_two_sections_mixes_the_two_values` (two tables with `ch` and `2 * ch`, `strip_mix` 0.25: factor 1.25).
  - `test_outside_the_branch_takes_the_end_value_and_says_so`: `strip_cl` above `cl_high`: the moment is the moment at `cl_high`, `outside` is true for these strips only; the same for a flap angle above the flap axis.
  - `test_an_empty_cell_borrows_the_nearest_flap_cell_and_says_so`: a table whose cell (flap node 2, Reynolds node 1) is all NaN: the branch of that cell is the branch of flap node 1 at the same Reynolds node, `borrowed` is true only there, and a strip that reads at that cell has `outside` true.
  - `test_a_strip_with_no_speed_has_no_moment`: speed 0 gives 0.0, no NaN, no warning.
  - `test_the_march_form_has_the_step_axis_first`: K = 3 steps give `(3, F)` equal to three calls.
  - In `tests/solver/test_layout.py`: `test_the_hinge_cosine_is_one_for_a_straight_hinge` and `test_the_hinge_cosine_of_a_flap_across_a_break` (a foil with a dihedral break inside the flap: each value is the cosine computed in the test from the mesh nodes, below 1).
- [ ] **Step 2: Run** `pixi run pytest -q tests/solver/test_hinge.py tests/solver/test_layout.py`. Expected: FAIL.
- [ ] **Step 3: Implement** `Layout.strip_hinge_cos` and `solver/hinge.py`. The docstring of `flap_section_moments` gives the rule in numbered steps, as `reference.drag.section_drag` does, and names what has no source (design: the reading with the lift coefficient of the lattice, the onset, a strip with sweep).
- [ ] **Step 4: Run the tests of Step 2** and `tests/solver/test_drag_tables.py tests/solver/test_section_drag.py`. Expected: PASS. `pixi run lint`, `pixi run typecheck`: clean.
- [ ] **Step 5: Commit.**

### Task 4: The output `flap_load_of` with the section value

**Files:**
- Modify: `src/hydrosandbox/sim/advance.py` (`FlapLoad`, `_StepLoads`, `Outputs.flap_load_of`, `advance`, the message of `joint_load_of`)
- Modify: `src/hydrosandbox/sim/validity.py` (`HingeCheck`), the trim context that makes `drag_lines` (find `def drag_lines`), `src/hydrosandbox/__init__.py` (`FlapLoad` beside `JointLoad`)
- Test: `tests/sim/test_advance_flap_load.py` (new), `tests/sim/test_validity.py`, `tests/test_readme.py` only if the public surface list needs the new name

**Interfaces:**
- Consumes: `flap_tables`, `flap_section_moments`, `FlapMoments` (Task 3).
- Produces:
  - `class FlapLoad`: `section_nm: float | None`. (Task 5 adds `lattice_nm`.) The docstring: the moment of the water on the flap about its hinge axis, positive in the direction of a positive flap angle; from the section tables; None with no section tables; quasi-steady.
  - `def flap_load_of(self, flap: Flap) -> FlapLoad` on `Outputs`, with the rules of `joint_load_of` for which object it takes (a flap of the craft, an equal flap, the flap as the craft file writes it); a joint, a propeller, a flap of another craft, a craft with no flap: `UnknownKeys` that lists the flaps; no step made: the error of `joint_load_of`.
  - `_StepLoads.flap_section_nm: NDArray[np.float64] | None` (F,).
  - `class HingeCheck` in `validity.py`, with `captive_lines`/`steps`/`march_lines` as `DragCheck`: one line for a march, with the part, the flap and the strips whose reading was outside the hinge branch.

- [ ] **Step 1: Write the failing tests** in `tests/sim/test_advance_flap_load.py` (the boat craft with a flap and its tables that `tests/sim/test_advance_force_balance.py` uses):
  - `test_the_flap_load_is_the_section_moment_of_the_step`: after one step with the flap command at +0.05 rad, `out.flap_load_of(flap).section_nm` equals `flap_section_moments(...)` computed in the test from the layout, the tables, the `StripDrag` of the step and the flap angle of the step (rel 1e-12), and it is negative.
  - `test_a_larger_flap_angle_gives_a_more_negative_moment` (0.02 against 0.08 rad, each after the same count of steps).
  - `test_no_section_tables_gives_none` (a solve with `tables=None`).
  - `test_other_objects_are_refused`: a joint, a propeller, a flap of another craft: `UnknownKeys`, the text lists the flaps of the craft; `out.joint_load_of(flap)` raises with a text that has `flap_load_of`.
  - `test_no_step_made_is_the_error_of_the_joint_load`.
  - `test_the_two_engines_agree` (B5; the mark and the fixtures that the engine comparison of `tests/sim/test_engine_seam.py` uses).
  - In `tests/sim/test_validity.py`: `test_a_reading_outside_the_hinge_branch_gives_one_line_for_a_march`.
- [ ] **Step 2: Run them.** Expected: FAIL (`Outputs` has no `flap_load_of`).
- [ ] **Step 3: Implement.** In `advance`, after the section drag of the step is read (`flow.drag`), call `flap_section_moments` with the flap angles of the step and the density of the solve; the `FlapTables` are made one time at the build of the simulator, beside the strip tables. Nothing that exists is computed in another order. A solve with `transition="free"` and a flap gives one build note: the hinge value is that of the tripped setting (`test_a_free_solve_says_that_the_hinge_value_is_tripped`). The build gives one note for each table that a flap strip uses and whose `ch_cl_gap` is above 0.10 (the part, the section, the value), beside the notes of `strip_tables`; `test_a_large_lift_gap_gives_a_build_note` in the new test file checks it with a made table.
- [ ] **Step 4: Run** the tests of Step 1 and `tests/sim/test_advance.py tests/sim/test_advance_force_balance.py tests/sim/test_validity.py tests/test_readme.py`. Expected: PASS. Lint and typecheck clean.
- [ ] **Step 5: Commit.**

### Task 5: The check value of the lattice in the two engines

**Files:**
- Modify: `src/hydrosandbox/solver/reference/loads.py` and the step and march records that carry its loads (`reference/step.py`, `reference/march.py`)
- Modify: `src/hydrosandbox/solver/device/_loads_kernels.py`, `device/loads.py`, and the pack kernels and layouts of `device/_step_kernels.py`, `device/_captive_kernels.py`, `device/step.py`, `device/captive.py`
- Modify: `src/hydrosandbox/sim/engines.py` (the seam), `src/hydrosandbox/sim/advance.py` (`FlapLoad.lattice_nm`, `_StepLoads.flap_lattice_nm`)
- Test: `tests/solver/test_loads.py`, `tests/solver/device/test_loads.py`, `tests/sim/test_advance_flap_load.py`, `tests/validation/test_analytic.py` only if the theory check fits its budget (else `tests/solver/test_hinge.py`)

**Interfaces:**
- Produces: in the loads of each engine, `flap_moment_nm` (F,) (in a march `(K, F)`): for each flap, the sum over the rings behind its hinge of `((r - a) x F) . e`, with `F` and `r` the force of the ring and the point where the engine applies it for the part wrench, `a` and `e` the hinge point and the hinge axis of the flap at the pose of the step (the body axes of the part wrench). `FlapLoad.lattice_nm: float`.
- The part wrench, the strip forces and each number that exists keep their values bit by bit: the new sum is a new output only.

- [ ] **Step 1: Write the failing tests.**
  - `tests/solver/test_loads.py::test_the_flap_moment_is_the_moment_of_the_rings_behind_the_hinge`: on a small wing with a flap, recompute the sum in the test from the ring forces that the reference loads function can give (add a return of the ring forces to the internal function if it has none; not to the public record) and compare (1e-12). A wing at a positive incidence with the flap at 0 gives a negative value.
  - `tests/solver/device/test_loads.py::test_the_flap_moment_of_the_device_is_that_of_the_reference` (B5).
  - `test_the_part_wrench_did_not_change`: pin, from the tree before the task, the part wrench of one captive case of each engine (the bytes of the array); equal after.
  - `tests/sim/test_advance_flap_load.py::test_the_lattice_value_is_in_the_flap_load` and `test_no_section_tables_still_gives_the_lattice_value`.
  - `test_the_lattice_value_against_thin_airfoil_theory` (check 4; no band): a rectangular flat wing of aspect ratio 20 with a flap of 25 % of the chord, at 4, 8, 16 and 32 chordwise rings (hinge on a ring edge), mid-span strip. The reference: the hinge moment of a flat plate with a flap from a 2-D lumped-vortex computation with 400 panels in the test helper (`katz1991`, the lumped-vortex element), for the incidence slope and the flap slope. The test records the four ratios in its output and pins the 32-ring ratios to the measured values within 1 % (a pin, not a band). Write the four ratios into the report.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** the reference engine, then the device engine, then the seam and the output. Read `docs/superpowers/specs/2026-11-19-simulator-design.md` 19.29 and the docstring of `reference/loads.py` first: they say where each force of a ring acts.
- [ ] **Step 4: Run** `pixi run pytest -q tests/solver/test_loads.py tests/solver/device/test_loads.py tests/solver/device/test_step.py tests/solver/device/test_captive.py tests/sim/test_advance_flap_load.py tests/sim/test_engine_seam.py`. Expected: PASS. Lint and typecheck clean.
- [ ] **Step 5: Commit.**

### Task 6: The tails of `silverstein1940` (check 3, a record)

**Files:**
- Create: `tests/validation/flap_hinge_tails.py` (the crafts and the measured points), `tests/validation/test_flap_hinge_tails.py`, the tables of the tail sections under `tests/validation/data/flap_hinge/` (made by the script), `docs/validation/flap_hinge.md`

**Interfaces:**
- Consumes: `Outputs.flap_load_of` (Tasks 4, 5), the script (Task 2).

- [ ] **Step 1: Read the source.** In the corpus (`silverstein1940`; use the marine-alexandria tools, queries as full questions): the plan form, the section, the elevator chord ratio, the Reynolds number and the hinge-moment curves of tails 2, 4, 8 and 11 (figures 31, 33, 37, 40), and how the report makes the coefficient non-dimensional (elevator chord and span) and its sign. `fcs-sandbox2` (`/home/denis/chGit/fcs-sandbox2/docs/validation/hinge_moment.qmd`, read-only) has digitised points: check each one that you use against the figure of the corpus; a point that you cannot check is not used. A tail that the craft cannot describe (a balance, a cut-out) is left out, with the reason.
- [ ] **Step 2: Write the crafts** (one `hs.Craft` for each tail, a foil with its plan form and an elevator flap, in air: the density and the viscosity of the tests of the report) and make their tables with the script.
- [ ] **Step 2b: The two craft sections.** Put the table "The sections of the crafts of Denis" of this plan into `docs/validation/flap_hinge.md`, with the words that a correlation is not a measurement, that the error of XFOIL grows with the trailing-edge angle, and that the camber term has no measurement. Do not run the probes again.
- [ ] **Step 3: Measure.** For each tail (the hinge value is tripped; the solve is tripped too): the hinge-moment coefficient against the elevator angle at incidence 0 and 10 degrees, from `section_nm` and from `lattice_nm` of a settled flight step (or the captive form if `advance` cannot hold a wing at an incidence: say which). Write the slopes, the ratios to the measured slopes and the offset with the incidence into `docs/validation/flap_hinge.md`, with the Toll table of this plan and the lattice ratios of Task 5.
- [ ] **Step 4: Write the test**: it pins the computed slopes of each tail within 2 % (a pin; the band against the measurement is not set: ruling H3). Mark it as the slow tests of `tests/validation` are marked if it takes more than 10 s; say its time.
- [ ] **Step 5: Run** the new test file. Expected: PASS. **Step 6: Commit.**

### Task 7: The documents, the cost and the whole tiers

**Files:**
- Modify: `README.md` (the outputs of a step; the section tables; the limits), `docs/write-a-craft.md` (the section on a trim and a flight: one `Part of` or `Run` block that shows `flap_load_of`, in the grammar that `tests/test_guide.py` checks), the design (a block "Results (2026-12-xx)")
- Test: `tests/test_readme.py`, `tests/test_guide.py`

- [ ] **Step 1: The documents.** README: `out.flap_load_of(flap)`, `hs.FlapLoad`, the sign, the two values and which one to use, how to make a table with a hinge (`xfoil` and `cc` of the system), and the limits of the design (quasi-steady; free against tripped; the error grows with the trailing-edge angle, ruling H7; the camber term has no measurement; a gap and separated flow; 6 decimals; not locked by pixi). The guide: the path of a person, no ruling id and no stage number.
- [ ] **Step 2: The cost.** Measure the step time of the MiniPOC flight of `docs/validation/stage3.md` (the same command, a quiet machine: read `uptime`) on the commit before Task 3 and on the head: median of 5 runs each. Write the two numbers into the results.
- [ ] **Step 3: The gate "nothing that exists changes"** (check 1): the recorder of the baseline with `--check` for each craft: 0 changed keys, or only keys that hold a table identity. A changed key of another kind stops the task: report it.
- [ ] **Step 4 (the controller):** `pixi run lint`, `pixi run typecheck`, then one time each `pixi run test-all`, `pixi run -e tables test-tables`, `pixi run -e studio test-studio`. Then the results block of the design: what was built, each measured number, each band and its value, each ruling, what waits for Denis (the band of check 3 first).
- [ ] **Step 5: Commit.**
