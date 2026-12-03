# Craft in Python, stage 3: the spline and solid kinds, the tables step, the craft files

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A part can take its shape from a Gomboc `.foil` file as it is (the spline kind) or from a STEP solid (the solid kind); the drag tables are made by a kept step; the MiniPOC and the kitefoil are craft files (`hs.load`), their `define.py` files and the import report are deleted; a report gives how far the numbers of the two boats move, change by change.

**Architecture:** Twelve tasks. Task 1 freezes the typed MiniPOC and kitefoil of today as test fixtures, so that every baseline key of today stays exactly 0 while the craft files change the boats, and records the holes of the baseline with the code of today. Task 2 lets a `Foil` or a `Strut` hold a shape that is not typed, with no id moved. Tasks 3 to 8 add the kinds, the sampling, the element loads, the tables step and the placement. Task 9 writes the two craft files and makes the deletions. Task 11 is the report: it has no band; it gives the new reference values.

**Tech Stack:** Python 3.14, numpy, Warp, the CAD kernel of the `cad` code (OCP), NeuralFoil in the pixi environment `tables` only, pixi, pytest, basedpyright, ruff. No change of `studio/`.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 2, 6.1 to 6.8, 7.1 to 7.3, 10, 11, 12, 13, 14; the three Results blocks, each with its carry-over for stage 3). Facts with file and line, and measures: `/home/denis/claude-scratch/2026-12-01/python-craft/stage3-inventory.md` ("the inventory", made at commit fbc99f6; sections A to I; read the sections that your task names). The sketch of a craft file: `/home/denis/claude-scratch/2026-12-01/studio-editor/minipoc_sketch.py`.

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree` (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`. Other repositories (`~/chGit/...`, `~/bubblesGit/...`) are read only.
- Commands: `pixi run ...` from the worktree root. No bare `python` or `python3`, also not for a small text edit or a JSON check. In zsh quote globs. `grep` is ugrep: use `command grep -a`.
- Each test command and each script that solves, meshes or cuts runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at a time. One GPU, shared: leave 1 GB free. Do not edit a file of `src/` while a test run goes (a test compares the hash of the source).
- A task runs only the test files that cover its change, one time on its final tree; while it works it runs the fast baseline check and single test files. No whole tier in a task but where the task says so. The controller runs the whole tiers (core, CAD, validation) one time at the end.
- Do not touch `studio/`. Do not run `trail`. Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`. No `git stash`. No amend.
- Commits: one line, a short subject plus the facts and numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim, no alias. An old object stays only while a caller that a later task of this plan moves still uses it; the task says which.
- Bands are hard: do not loosen a tolerance and do not change an expected number to make a test pass. A test whose expected value must change by a ruling of this plan is changed with the reason, the old and the new value in the report.
- **The baseline** (`tests/baseline/typed_crafts.json`; tool `pixi run python -m tests.baseline.record`: `--dry-run`, `--add`, `--update PREFIX...` under the free families `ids`, `describe`, `import`; `--remove CRAFT PREFIX... --ruling TEXT`). Each typed craft of today stays exactly 0 in every frozen family (`sim`, `mesh`, `captive`, `shape`, `layout`, `loft_default`, `points`, `plan`, `appendages`, `tables`, `bends`), the frozen typed MiniPOC and kitefoil of Task 1 included. Fast check: `pixi run pytest -q tests/baseline` (about 60 s, uses the GPU; the `sim/warp/*` keys hold on this GPU, driver and Warp version). Slow check: `pixi run pytest -q -m "reference_slow or cad_slow" tests/baseline` (about 10 minutes). A task that changes code that a solve or a mesh runs makes the slow check one time on its final tree. A key removal needs a ruling of this plan (W4) and goes through `--remove`.
- **The same floating-point operations** for the typed kind: no expression of `definition/typed_shape.py` and of the readers changes for a typed part. New kinds get their own code.
- **No new physics.** No equation, composition or threshold is added without a source. The spline kind reads the laws of the file; where the file or Gomboc gives no rule (the twist law of an element), the code refuses and says so. The report states measured differences; a cause that the data does not show is written "cause not shown".
- Lint gate: `pixi run ruff check src tests scripts vessels examples`. Type gate: `pixi run typecheck`, 0 errors. No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`. No NeuralFoil import outside the `tables` environment (`tests/test_import_boundary.py`).
- Body axes inside the package: +x forward, +y starboard, +z down. Comments, docstrings and reports: at least 80 % ASD-STE100 Simplified Technical English; short sentences. The unit is in each keyword. The layer rule of `tests/test_import_boundary.py` holds.

## Rulings of the plan (the controller made them; Denis ruled on none)

The inventory lists ten decisions "for the owner before planning". The design answers most of them; where it does not, the ruling takes the reading that is cheapest to reverse.

- **W1. The typed MiniPOC and kitefoil of today are frozen as test fixtures** (`tests/data/crafts/minipoc_typed/`, `tests/data/crafts/kitefoil_typed/`: `craft.json`, `solve.json`, the tables). The baseline crafts `saved_minipoc` and `saved_kitefoil` and the typed tests read them, so their keys stay exactly 0 and the stored test results do not move. The frozen MiniPOC is "the saved typed MiniPOC of today" of the report. Cost if wrong: two folders of test data.
- **W2. The front foil is the whole file as it is** (design 7.2), placed at `yFoil` 0.372125 (Gomboc and the STEP model agree). The file is not symmetric: the two halves meet 0.125 mm off the centre plane, the outboard tips differ by 0.77 mm, the struts by 1 mm. So the craft has a side force and roll and yaw moments at zero yaw; the report gives them, and the test that the craft is symmetric is replaced by a test that pins the measured asymmetry. Cost if wrong: the craft file lists one half and reflects it.
- **W3. "The same captive case" is the same physical motion.** The body origin moves to the CAD origin (design decision "the 0 matching CAD"), so the report moves the velocities by `omega x dr`, compares each wrench about one fixed physical point in one set of axes, and negates the yaw angles (the yaw axis of the craft file points body up, today's points down). The report has a step 0: the typed MiniPOC of today moved to the CAD origin must differ from today by round-off only.
- **W4. Removals from the baseline when their source is deleted** (Task 9, by `--remove` with this ruling): the crafts `defined_minipoc` (1344 keys) and `defined_kitefoil` (579 keys), the `import/*` keys and the `source_position` gate rows of the two frozen crafts, the describe rows of the import report. The craft files get new keys by `--add`.
- **W5. The solid kind uses the tolerance rule only on the kitefoil**: each cut of its STEP file takes 57 to 133 ms (measured), above the 50 ms of design 6.1. The cuts are chosen so that the straight blend between two cuts is within a tolerance of the solid; the tolerance is a setting of `hs.Solve` with the default 0.01 of the mean chord (what the 40 stations by hand of today meet). The rule "cuts at the lattice lines" is built and tested on a made solid that cuts fast. The fuselage stays a `hs.Pod` given by numbers.
- **W6. A part that is not typed is a `Foil` or a `Strut` with a shape source** (an optional field; `sections` is then empty), not a new class. Its document holds the path, the SHA-256 of the file bytes and what the craft file gave (elements, place, incidence), not the laws; the shape id is made from the hash and those values. Each new field is left out of a document at its default, so no id and no saved file of a typed craft moves.
- **W7. The loads of an element that covers a part of a span are in stage 3** (design 6.4): both engines give a force and a moment for each strip. The Warp keys of the baseline must stay; the step time of the MiniPOC is measured before and after.
- **W8. The tables step in stage 3:** a kept table has the key of design 6.5; a table that is not kept makes the solve refuse with the list of the missing tables and the one command that makes them (a script that runs in the `tables` environment). "The solve waits, with a mark" is the viewer of stage 5. The Reynolds range is rounded outward on a grid of factor 2 to the power 0.25. The `tables` environment is installed in the worktree (`pixi install -e tables`).
- **W9. From the open points of stage 2:** a craft file must give `axes=` (`hs.load` refuses a craft made with the default); the short-end rule stays as it is (a note for a junction place, a refusal for a break); `hs.Pod(nose_m, stations)` keeps its names (the craft file computes the nose from the propeller); no `crosses=`.
- **W10. `span_m` of a flap is measured along the leading-edge line of the element** (the one span measure of design 6.1), from the end of the element that is nearer to the plane y = 0 of the craft axes; for an element with both ends at one distance, from its first end in the order of the part. The stops of the MiniPOC flaps are the numbers of `FrontFoil2Flap.bic` (the `.foil` files hold none).
- **W11. A twist law that is not zero is refused** with a message that names the element: no file here says how Gomboc applies it (design section 12, item 2). The incidence of a foil is applied for each element about its quarter-chord line, as Gomboc's `SpanwiseElementRotation`; a strut has none.
- **W12. The four steps of the report are variants built by the report script** from the craft file (the pivot, the hinge, the mass and the centre of gravity of today given by hand), not by parameters (stage 4).
- **W13 (after the review of Task 2). A shape that depends on the solve settings is asked through `shape.sampled(sampling)`.** A part keeps one exact shape (`part.shape`); it gets no solve settings. The mesh asks `part.shape.sampled(solve.sampling)` one time for each part and keeps the result; each reader that has a mesh in hand reads the shape that the mesh keeps (`mesh.shape_of(part)`). A typed shape and a spline shape give themselves back (the added loft places of a spline part are made by the loft of the mesh, Task 4). A solid shape gives the blend of the cuts that the sampling chooses (Task 8). The choice of the cut rule is an INPUT, not a clock read at run time (a clock cannot be in the key of a kept result, rule K0): `hs.Solve(solid_cuts="tolerance" | "lattice", solid_tolerance=0.01, loft_tolerance=1e-3)`; the field `solid_cut_limit_s` goes. The 50 ms of design 6.1 is advice in the docstring and a measured number in the report. Cost if wrong: one setting.
- **W14 (after the review of Task 2). `AirfoilRun` has a mark `step`** (default False: the linear mix of a typed part, as today). A run with `step=True` takes one table with a mix of exactly 0: a mix of a table with itself is not exactly the table. The runs of a shape start at 0.0, end at 1.0 and follow each other with no gap (checked).

## The names (binding; each task builds its part)

```python
# Task 2
Foil(name, sections=(), *, source=None, flaps=(), on=None, ends_on=None)   # typed: sections; else source
Strut(name, sections=(), *, source=None, on=None, ends_on=None)
hs.Flap(name, hinge_x_over_c=None, *, limits_deg=None, limits_rad=None, eta=None, span_m=None)
        # hinge None: the hinge of the source; eta or span_m (a mapping element name -> (from_m, to_m)); neither: the whole span
shape.airfoils -> tuple[AirfoilRun, ...]          # AirfoilRun(eta_from, eta_to, airfoil_from, airfoil_to, step=False)
shape.sampled(sampling) -> Shape                  # W13; typed and spline: self
hs.Solve(..., loft_tolerance=1e-3, solid_cuts="tolerance", solid_tolerance=0.01)   # solve.sampling; in the mesh id only when not at the default
mesh.shape_of(part) -> Shape                      # the shape that the mesh was made from (sampled)

# Task 3
hs.FoilFile(path, at_m)                           # the read is kept in memory by the SHA-256 of the bytes
file.foil(name, elements, *, incidence_deg=0.0, flaps=(), on=None, ends_on=None) -> hs.Foil
file.strut(name, elements, *, on=None, ends_on=None) -> hs.Strut
file.at_m

# Task 5
result.loads.element(part, element_name) -> wrench of the strips of that element   # any element

# Task 6
hs.tables_needed(craft, solve) -> tuple[TableJob, ...]      # the tables that are not kept
scripts/make_tables.py                            # runs in the tables environment; makes and keeps the jobs

# Task 7
hs.Placement(at_m, axes=hs.Axes.BODY, unit="m")
hs.Reference(path, placement, *, measure=True, match=None)
hs.Craft(name, parts, *, body, axes, actuators=(), references=())

# Task 8
hs.SolidFile(path, placement)                     # a STEP file; the read and each cut are kept
file.foil(name, solid, *, flaps=(), on=None, ends_on=None) -> hs.Foil
file.strut(name, solid, *, on=None, ends_on=None) -> hs.Strut

# Task 9
hs.load(path, params=None) -> hs.Loaded(craft, solve, params)
hs.Params; p.number(name, value, *, low, high) -> float       # stage 3: the written value, checked and recorded
hs.OpenWater.read(path, *, wake_fraction=0.0)

# Task 10
hs.reflected(part, *, name=None) -> part          # a typed part about the plane y = 0 of the craft axes
```

## Review Focus

1. A typed craft that moves: an id, a saved file or a baseline key of a craft that has no spline and no solid part. Each task checks the fast baseline; the tasks that touch readers check the slow one.
2. A spline shape that is right at the knots and wrong between them: the arc length, the lateral direction (exact derivatives, never a finite difference: the gates judge lateral directions at 1e-12), a reversed element, the joint of two elements, the airfoil step.
3. A cut or a table that is taken as kept when its input changed (a key that misses an input), or made again when nothing changed.
4. The craft file of the MiniPOC against the numbers of Gomboc and of the CAD model: each number has its source line; the asymmetry of W2 is measured, not assumed.
5. The report: each difference is measured on the same physical motion (W3); a step whose difference is larger than its cause can explain is said so, not explained away.
6. A deleted thing that a slow tier still reads: the import report, the binding, `define.py`, the tables folders, `AxesMap`.

---

### Task 1: The baseline for stage 3, the frozen typed crafts, the parked items

**Files:** `tests/baseline/*`, `tests/data/crafts/minipoc_typed/`, `tests/data/crafts/kitefoil_typed/`, each test and script that reads `vessels/*/project` for the typed boat (inventory G.1: about 35 files), `tests/oracle.py` (`KEY_PATHS`), `scripts/validate_stage2a.py:916`, `README.md`, `mesh/solve.py` (a docstring).

**Interfaces:** Produces the two fixture folders and one helper that every test uses to load them; the recorder reaches a shape through the `Shape` interface only (frames only for a typed part; the bends from `shape.corners`); new keys made by the code of this commit.

Inventory: A (the parked items), G.1, G.2, I.18. This task changes no reader of `src/`.

- [ ] **Step 1:** copy `vessels/minipoc/project` and `vessels/kitefoil/project` (craft, solve, tables; the import report and the binding stay for now) to the fixture folders; point the baseline crafts `saved_*`, the typed tests and the stored test results at them. `tests/baseline` (fast and slow) gives exactly 0 with no update.
- [ ] **Step 2:** the recorder through the interface (I.18). The 8 keys `tilted_propeller/sim/actuator_limits/*` keyed again by neutral names through the adapter (`--remove` with the ruling "F3 of stage 2", then `--add`); the other parked items of the re-review of the stage 2 fix wave (inventory A).
- [ ] **Step 3:** new keys for the holes, with `--add`, each run two times in two processes: a trim and a short march with section tables on the reference engine; a case through the simulator (`Result.cg_m`, `Result.wrench(part, about=)`); a flight of the frozen kitefoil, of `two_masses` and of `twin_elevators`; the frame order of the layout.
- [ ] **Step 4:** the fast and the slow baseline check; the test files that changed; gates; commits. Report the key counts before and after.

### Task 2: A part with a shape that is not typed

**Files:** `definition/parts.py`, `definition/shape.py`, `definition/typed_shape.py`, `definition/axes.py`, `definition/reflection.py`, `project/document.py`, `mesh/lattice.py`, `mesh/solve.py`, `mesh/mesh.py`, `solver/drag_tables.py`, `export/scene.py`, `sim/appendages.py`; tests.

**Interfaces:** Produces the Task 2 block of "The names" and a protocol `ShapeSource` (what a source gives: its shape for a part name, its document, its hash). Consumes nothing new.

Inventory: D (all), I.14, I.19, E.1.

- [ ] **Step 1:** tests first: a typed part is as before (a part with sections and a source is refused; with neither is refused); a small source made in the test (a `ShapeSource` that gives a `TypedShape`) makes a `Foil` whose mesh equals the typed part's mesh; the document of a typed craft is byte-equal to before and each new field is absent from it; a flap with `hinge_x_over_c=None` on a typed part is refused; `eta` and `span_m` both given is refused; `shape.airfoils` of a typed part gives runs whose linear mix equals the mix of today on each strip (bit for bit on the baseline).
- [ ] **Step 2:** build. The flap `eta` and hinge are resolved where they are read (the 8 reader sites of the inventory), from the flap object as the person made it: the craft compares a driven thing by name and equality, so no copy of a flap is made. The readers of `sections` in `axes.py` (the turn), `reflection.py`, the layer tables and `part_shape_id` go through the source for a part that has one.
- [ ] **Step 3:** the fast and slow baseline check with no update; both fixture folders and both `vessels/*/project` folders byte-equal after a load and a save; `tests/definition`, `tests/mesh`, `tests/project`, `tests/solver`, `tests/export`; gates; commit.

### Task 3: The spline kind

**Files:** a new `src/hydrosandbox/importers/foil_file.py` (or the place that the layer rule allows: `importers` may import `definition`), `importers/gomboc.py`, `hydrosandbox/__init__.py`; tests with two made `.foil` files under `tests/data/foil/`.

**Interfaces:** Produces `hs.FoilFile`, `.foil`, `.strut`, the class `SplineShape(Shape)`.

Inventory: B (all; B.3 the arc length; B.4 the two MiniPOC files; B.5), I.2 to I.4, I.16, I.17.

- [ ] **Step 1:** the two tests of design section 11 first, on made files: (1) a straight, tapered wing with no twist and one airfoil gives the lattice nodes of the typed part with a section at each end, within 1e-12 m; (2) with a curved chord law and a curved quarter-chord line, the chord and the quarter-chord point of each lattice line are those of the laws of the reader at that place, within 1e-12 m. More tests: `eta` is the fraction of the arc length of the leading-edge line (Gauss-Legendre with 16 points for each knot piece and Newton steps; a check against a 4097-sample sum); an element that runs against the span is reversed; two elements that do not meet within 1e-9 m are refused with the distance; the lateral direction is the unit tangent from the exact derivatives (a straight element gives one direction to 1e-15; no false corner on the elevator root of the MiniPOC aft file); a corner where two elements meet with a tangent jump; the breaks and the elements; the airfoil changes in steps at the rounded section index (the file `aft_250915.foil` of the Gomboc project has an index that changes along an element: copy it to the test data); the hinge of a section; a twist law that is not zero is refused (W11); the incidence turns each element about its quarter-chord line; a second read of the same bytes is not a second parse.
- [ ] **Step 2:** build. One evaluation of the splines for many places (no call of 0.45 ms for one station in a loop).
- [ ] **Step 3:** measure the time of the shape queries that a mesh of the MiniPOC front file makes; `tests/importers`, the new tests, `tests/test_import_boundary.py`; the fast baseline check; gates; commit.

### Task 4: The sampling of a shape that is not typed

**Files:** `mesh/mesh.py`, `mesh/loft.py`, `mesh/junctions.py`, `mesh/gates.py`, `solver/drag_tables.py`; tests.

**Interfaces:** Consumes `SplineShape`, `shape.airfoils` runs, the sampling settings of `hs.Solve`.

Inventory: D, design 6.2, 6.3.

- [ ] **Step 1:** tests first: the loft of a spline part has its stations at the lattice lines, the corners, the breaks, the tips, and added places until two neighbours differ by less than `loft_tolerance`; a typed part adds the stations of its sections and nothing more (the baseline holds it); the place of a declared junction on a spline part (a break within 5 % of the end chord; else the nearest station line); the drag tables of a strip of a spline part take one airfoil inside a run (no mix).
- [ ] **Step 2:** build. Then mesh the front and the aft MiniPOC files as spline parts in a test (the places and the incidence of today): all gates pass; give the time of `hs.mesh` (0.22 s for the typed MiniPOC today).
- [ ] **Step 3:** the fast and slow baseline check with no update; `tests/mesh`, `tests/solver`; gates; commit.

### Task 5: The loads of an element

**Files:** `solver/reference/` (loads, drag), `solver/device/` (the loads kernels and their host side), `solver/layout.py`, `case/result.py`, `sim/`; tests.

**Interfaces:** Produces `result.loads.element(part, element_name)` for any element; a strip force and moment in the result of both engines.

Inventory: A (the carry-over of stage 2 on `loads.element`), H row 5. Design 6.4.

- [ ] **Step 1:** tests first: the sum of the element wrenches of a part equals the part wrench (reference engine: to 1e-12 relative; Warp: to the fp32 band that the engine tests use: read it, do not invent one); a part with one element gives the record of `loads.of` bit for bit; a made shape with two elements; the section drag is in the element loads when the solve has tables.
- [ ] **Step 2:** build. The sums by part of both engines keep their operations: every `sim/*` and `captive/*` baseline key, the Warp keys included, stays exactly 0.
- [ ] **Step 3:** measure one warm march of the frozen MiniPOC with `/home/denis/claude-scratch/2026-12-01/python-craft/stage2-task2-runs/step_time.py` (4161 us mean at the end of stage 2), one run; the fast and slow baseline check; `tests/solver`, `tests/sim`, `tests/case`; gates; commit.

### Task 6: The drag tables are made by a step

**Files:** `definition/section_table.py`, `solver/drag_tables.py`, `store.py`, a new `scripts/make_tables.py`, `pixi.toml` (a task of the `tables` environment), delete `scripts/make_section_tables.py`; tests.

**Interfaces:** Produces the Task 6 block. A table given by hand in `hs.Solve(tables=...)` is taken as it is (the tests and the frozen crafts use that).

Inventory: E (all), I.10, I.11. Design 6.5.

- [ ] **Step 1:** tests first (default environment, no NeuralFoil): the key of a table (airfoil hash, hinge, flap travel, the Reynolds range rounded outward on the grid of W8 from the speed range and the chords of the strips with the margins 0.8 and 1.25, the two transition settings, the maker version); a small change of a speed or a chord inside one grid cell gives the same key; `hs.tables_needed` lists the jobs of a craft and a solve; a solve with drag and a missing table is refused with the jobs and the command; a kept table file is found and read; a kept file whose key does not match its content is refused.
- [ ] **Step 2:** `scripts/make_tables.py` in the `tables` environment (`pixi install -e tables` in the worktree; give the time and the size): it makes the jobs and keeps them. One test under a mark that only the `tables` environment runs: a made table of one MiniPOC airfoil equals the table of today for the same settings within the tolerance that the maker of today gives between two runs (measure it; if it is not exactly reproducible, say by how much).
- [ ] **Step 3:** the fast baseline check; `tests/solver`, `tests/definition`, `tests/test_import_boundary.py`; gates; commit.

### Task 7: `hs.Placement` and `hs.Reference`

**Files:** `cad/session.py`, `cad/binding.py`, `reference/`, `export/rhino.py`, `cli/project.py`, `project/document.py`, `definition/craft.py`, `axes.py`; the tests of inventory F.2; `tests/minipoc_reference.py`.

**Interfaces:** Produces the Task 7 block. Deletes `AxesMap`, the second rotation check, `ReferenceSpec.axes`.

Inventory: F.2 (each user of `AxesMap`), C.3, stage 2 ruling T1.

- [ ] **Step 1:** tests first: a placement gives `craft = axes(unit * p) + at_m` by index and sign; the references of the MiniPOC as `hs.Reference` on a craft give the distances of today inside each bound (the 95th percentiles of "Results of stage 0"); a reference whose placement is not a rotation is refused.
- [ ] **Step 2:** build and delete. The kitefoil binding (still alive until Task 8) takes a placement: the cut bits of the kitefoil of `define.py` may move in the last digits (T1); the frozen typed kitefoil does not (it is a saved craft).
- [ ] **Step 3:** baseline: `defined_kitefoil/*` may change (say by how much, on the arrays); every other key stays. Run `tests/cad`, `tests/reference`, `tests/export`, `tests/test_rhino.py`, `tests/vessels` with their slow marks one time; gates; commit.

### Task 8: The solid kind

**Files:** a new module for `hs.SolidFile` and `SolidShape(Shape)` (the layer of `cad`), `cad/binding.py` (rewritten as this kind or deleted), `store.py`; tests on a made STEP solid and on the kitefoil file.

**Interfaces:** Produces the Task 8 block. Deletes `Binding` and the `cad_binding.json` form.

Inventory: C (all), I.8, I.9. Design 6.1 (the solid kind, the rule for a costly shape). The cut code of stage 0: `git show 6f546ba:src/hydrosandbox/craft/sources.py` (`cut_step`).

- [ ] **Step 1:** tests first, on a made solid (a lofted wing written to STEP in the test or kept as a small test file): a cut at an `eta` gives the airfoil of the made wing within the tolerance of the kernel; `eta` is the arc length of the leading-edge line of a first set of cuts; a kept cut is not made again (count the kernel calls); a changed file byte makes a new cut; the rule of W5: with a cut limit that the made solid meets, the cuts are at the lattice lines; with a limit of 0 s the cuts are chosen by the tolerance and the blend is within it (measured against a dense set of cuts).
- [ ] **Step 2:** build. The kitefoil wing, stabiliser and mast as solid parts in a test under `cad_slow`: the count of cuts, the time of a first build and of a build with kept cuts, the distance of the blend to the solid; compare with the 40 stations by hand of today.
- [ ] **Step 3:** the fast baseline check; `tests/cad` with its slow mark; gates; commit.

### Task 9: The craft files, and the deletions

**Files:** new `vessels/minipoc/minipoc.py`, `vessels/kitefoil/kitefoil.py`; `hs.load`, `hs.Params`, `hs.OpenWater.read`; delete `vessels/minipoc/define.py`, `vessels/kitefoil/define.py`, the import report (`mesh/import_report.py`, `hs.ImportReport`, `PartDeviation`, the gate `source_position`, `part_shape_id` only if no reader is left), both `project/tables` folders, the inputs that only `define.py` read; `vessels/*/project` written again from the craft files; about 40 files.

**Interfaces:** Produces the Task 9 block. Consumes every earlier task.

Inventory: F (all; F.1 the sketch line by line), B.4 to B.6, G, I.1, I.12, I.13, I.15, I.20; rulings W2, W4, W9, W10.

- [ ] **Step 1:** tests first: `hs.load` runs a file with no side effect at import, resolves a relative path against the folder of the file, gives the craft, the solve (None with no `solve`) and the parameters; two loads of one file give equal ids; a craft file whose craft has no `axes=` is refused (W9); `p.number` outside its range is refused; `hs.OpenWater.read` gives the fit of today for the MiniPOC curve file.
- [ ] **Step 2:** the MiniPOC craft file after the sketch: CAD axes (x forward, y to port, z up), the origin of the CAD model, the front file whole (W2), the aft file two times, the pivot at the origin of the aft file, the hinge of the file, the flap stops of `FrontFoil2Flap.bic` (W10), the mass 55.54 kg and the centre of gravity (0.794, 0, 0.185) of `Parameters.bic`, the radii of today, the propellers and pods, the radars, the actuators of today, the references. Each number has its source (a `.bic` line or the CAD model) in a comment. It meshes with all gates.
- [ ] **Step 3:** the kitefoil craft file: solid parts at the origin of its CAD file, the pod by numbers.
- [ ] **Step 4:** delete; write `vessels/*/project` again from the craft files; baseline: `--remove` by W4, `--add` for the two craft files (their captive keys and one Warp trim of the MiniPOC if two processes give the same bytes). The test that the MiniPOC is symmetric becomes a test of the measured asymmetry (W2).
- [ ] **Step 5:** the whole default run of `tests/` one time; the slow baseline check; gates; commits.

### Task 10: `hs.reflected`

**Files:** `definition/reflection.py`, `hydrosandbox/__init__.py`; tests.

- [ ] **Step 1:** tests first: the reflection of a typed foil with a flap and a joint: the sections in the reverse order, the flap `eta` mirrored with a new name, the joint reflected with a new name and the axis by `reflected_axis`; the lattice of the reflected part is the mirror of the lattice of the part to 1e-15; a part that is not typed is refused with the reason.
- [ ] **Step 2:** build; `tests/definition`; the fast baseline check; gates; commit.

### Task 11: The report of stage 3

**Files:** a new `scripts/report_stage3.py`, `docs/validation/stage3.md` and `.json`.

Inventory: G.3, I.6, I.7, I.11, I.13; rulings W3, W12. Design section 11 (the report).

- [ ] **Step 1:** the tooling: one physical motion on two crafts with two origins and two axes (the velocity moved by `omega x dr`; each wrench about one fixed point in one set of axes; yaw negated); a test of the tooling on a typed craft moved by a known offset (exact to round-off).
- [ ] **Step 2:** the MiniPOC, each step against the frozen typed MiniPOC, on the captive cases of the baseline (plain, moved, with tables) and one trim at 6 m/s (the Warp trim of today's test and the trim with tables): step 0 the typed craft at the CAD origin (round-off only); step 1 the spline shapes (W2: with the whole front file; give also the half-and-mirror variant so that the effect of the asymmetry is apart from the effect of the splines); step 2 the pivot at the origin of the aft file, with the joint loads; step 3 the hinge of the file (one new table); step 4 the mass and the centre of gravity. For each step: the difference of each load, part by part, and of each trim unknown. If a trim does not converge, say so with the residual.
- [ ] **Step 3:** the kitefoil as a solid craft against the frozen typed kitefoil, the same way.
- [ ] **Step 4:** write the record; no band; state what is measured and what is not known.

### Task 12: Close

- [ ] The leftovers that the reviews of this stage set aside; documents; the README sections for a craft file, a `.foil` part, a solid part, the tables step.

## After the tasks (the controller)

- The whole core tier, the CAD tier and the validation tier, one time each on the final tree, each under the memory cap.
- The final review of the whole stage (two reviewers: the design and the public surface; the gate, the report and the tests), one fix wave, a scoped re-review.
- The block "Results of stage 3" in the design, with the numbers of the report.
