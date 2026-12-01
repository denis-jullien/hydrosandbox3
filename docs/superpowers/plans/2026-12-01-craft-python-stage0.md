# Craft in Python, stage 0: delete the YAML loader

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the YAML craft loader, its tests and its commands, and keep alive, on built objects only, the general things that later stages need: the distances to a reference, the named points, the reflection rules.

**Architecture:** Four small tasks first make each general thing work on built objects (`hs.Vessel`, `hs.Mesh`, `hs.reference.ReferenceSpec`) and move the tests that cover general behaviour to fixtures built in Python, while the loader still exists. Then one task makes the cut in one commit, because `import hydrosandbox` and the `hs` command fail until every importer of `craft` is cut.

**Tech Stack:** Python 3.14, pixi, pytest, basedpyright, ruff. No change of the studio (`studio/`).

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 3, 7.5, 10, 11). Facts with file and line: `/home/denis/claude-scratch/2026-12-01/python-craft/stage0-inventory.md` ("the inventory"; read the section that your task names).

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree` (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root. No bare `python` or `python3`. In zsh quote globs. `grep` is ugrep: use `command grep -a`.
- Each test command runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at a time.
- A task runs only the test files that it names. No whole tier (`pixi run pytest -q` with no path, `pixi run test-cad`) in a task. The controller runs the whole core tier one time at the end.
- Do not touch `studio/`. It does not work on this branch until stage 5.
- Do not run `trail`. Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`. No `git stash`.
- Commits: one line, a short subject plus the facts and numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim, no alias.
- Bands are hard: do not loosen a tolerance and do not change an expected number to make a test pass. A number that must change (another fixture) needs its reason in the report, with the old and the new value.
- No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`.
- Body axes: +x forward, +y starboard, +z down. No new physics.
- Comments, docstrings and reports: at least 80 % ASD-STE100 Simplified Technical English; short sentences.
- The layer rule of `tests/test_import_boundary.py` holds: a module imports only a lower layer; each new top component gets a line in `LAYERS`.

## Rulings of the plan (they differ from the words of the design; the controller made them)

- **Z1.** Design section 10 says that the steps (`craft/steps.py`), the cut of a STEP solid (`sources.cut_step`), the read of an open-water curve and the upper-side rule "move". The inventory (section 2) shows that they have no caller and no test without the loader. They are deleted in stage 0. Stage 3 makes the kept cut of a solid and `OpenWater.read` again from the code of commit 6f546ba. Cost if wrong: about 300 lines are written again from the history.
- **Z2.** The commands `hs references`, `hs distance`, `hs pose` and `hs export rhino` take only a YAML top file, and a project folder holds no references and no axes maps (inventory 3). They are deleted in stage 0 with their tests; stage 4 brings them back on a craft file. `hs build`, `hs stations`, `hs schema` are deleted for good (design 7.5). `hs studio` stays as it is (it passes a path).
- **Z3.** The named points `first` and `last` are the two ends of the span (section 0 and the last section), as the design says for the new definition, not "the row as written".
- **Z4.** The fixtures that replace YAML crafts in the tests are built in Python with typed sections. They are new small crafts, not copies of the YAML crafts.

## Review Focus

1. A general behaviour that loses its only test because the test loaded a YAML craft: each deleted test of a file outside `tests/craft/` must be in the list of its task, with the reason.
2. A text that still names `hydrosandbox.craft` and is executed later: the module that `project/typegen.py` generates, the README python blocks, `docs/interface.md`.
3. The `hs` entry point: `hs --help` and each command that stays must run after the cut.
4. A fixture change that moves a number: the report must give the old and the new value and why the geometry is the same or differs.
5. The task `test-cad` of `pixi.toml` and the default selection must name only files that exist.

---

### Task 1: Fixtures built in Python, and the scene tests on them

**Files:**
- Create: `tests/built_crafts.py`
- Modify: `tests/export/test_scene.py`

**Interfaces:**
- Produces: `tests/built_crafts.py` with
  - `two_masses() -> tuple[hs.Vessel[Any], hs.MeshPlan]`: `tests/helpers.py` `user_boat` style sections; a rigid body; two `hs.PointMass` parts, one on each of two revolute frames `rake_stbd` and `rake_port` that are mirror images (pivots at `(x, +y, z)` and `(x, -y, z)`); one `hs.HeightRadar`; one propeller with its shaft.
  - `twin_elevators() -> tuple[hs.Vessel[Any], hs.MeshPlan]`: two elevators (`elevator_stbd`, `elevator_port`), mirror images, each with one flap driven by its servo, each on a frame `rake_<side>` whose parent is a frame `yaw_<side>`; two rudders; a rigid body.
  - `saved_minipoc() -> tuple[hs.Vessel[Any], hs.MeshPlan]`: `hs.Project.load("vessels/minipoc/project")`.

- [ ] **Step 1:** Read inventory section 4, row `tests/export/test_scene.py`, and the 10 tests that it lists (`:243`, `:283`, `:324`, `:339`, `:351`, `:360`, `:376`, `:486`, `:520`, `:567`). For each, write down what general behaviour of `hs.export.scene`, `hs.export.pose` or `hs.export.mass_totals` it checks.
- [ ] **Step 2:** Write `tests/built_crafts.py` with the three functions above. Use only the public API (`hs.Foil`, `hs.Strut`, `hs.Section`, `hs.Airfoil.naca4`, `hs.FrameTree`, `hs.Servo`, `hs.Flap`, `hs.PointMass`, `hs.HeightRadar`, `hs.RigidBody`, `hs.Propeller`, `hs.Shaft`, `hs.OpenWater`, `hs.Vessel`, `hs.MeshPlan.for_vessel`). The mirror of a part: sections with `y -> -y` in the opposite order (so that the upper side stays up).
- [ ] **Step 3:** Move each of the 10 tests to a built fixture: `:243`, `:339` and the symmetric half of `:486` to `hs.reference_boat()`; `:351` to `saved_minipoc()`; `:283`, `:324`, `:360`, `:376` to `two_masses()`; the reflected half of `:486`, `:520`, `:567` to `twin_elevators()`. Keep what each test checks. An expected number that came from the YAML craft is computed in the test from the definition of the fixture (a sum of masses, a pivot, a hinge line), not pasted from a run.
- [ ] **Step 4:** Remove from `tests/export/test_scene.py` each import of `hydrosandbox.craft` and each path under `tests/craft/data` or to a `.yaml` file. `command grep -a -n -E "craft|\.yaml" tests/export/test_scene.py` shows no loader use.
- [ ] **Step 5:** Run `pixi run pytest -q tests/export/test_scene.py` (26 tests). Expected: all pass.
- [ ] **Step 6:** `pixi run basedpyright tests/built_crafts.py tests/export/test_scene.py` and `pixi run ruff check tests/built_crafts.py tests/export/test_scene.py`: no error.
- [ ] **Step 7:** Commit `tests/built_crafts.py` and `tests/export/test_scene.py`.

### Task 2: The distances over built objects

**Files:**
- Create: `src/hydrosandbox/reference/distances.py`
- Modify: `src/hydrosandbox/reference/__init__.py`, `src/hydrosandbox/craft/references.py`, `tests/reference/test_distance.py`

**Interfaces:**
- Produces, in `hydrosandbox.reference` (exported from `reference/__init__.py`):

```python
def distances(
    specs: Sequence[ReferenceSpec],
    mesh: Mesh,
    *,
    tolerance_m: float,
    cap_m: float | None = None,
    store: Store | None = None,
    budget: int = BUDGET,
    references: Mapping[str, Reference] | None = None,
) -> dict[str, tuple[Distance | None, PartSummary]]: ...
```

  It is the body of `craft/references.py` `distances` (`:117-219`) with `_against`, `lacking_notes` and `_key`, less the three YAML parts: the vessel guard (`craft.vessel.id`, `craft.top`), `_check_match` (a `match` that names a part that the mesh does not have raises `hs.UnknownKeys` with the names), and `_part_notes` (no notes of a part). A spec that `references` does not hold is read with `hs.reference.read(spec, budget=budget, store=store)`.
- `craft/references.py` `distances` keeps its signature and its YAML parts and calls the new function for the rest. It dies in Task 5.

- [ ] **Step 1:** Read inventory 2.1 and the row `tests/reference/test_distance.py` of section 4.
- [ ] **Step 2: failing tests.** In `tests/reference/test_distance.py` add tests of `hs.reference.distances` on a built fixture: `hs.reference_boat()` with its plan (`hs.MeshPlan.for_vessel(vessel, dt_s=0.005, reference_speed_ms=6.0, speed_range_ms=(4.0, 10.0))`), its mesh, and an STL file written in `tmp_path` from the loft of one part (the triangles of `mesh.lofts[name]`), given as a `ReferenceSpec` in body axes and metres. The tests: (a) a part against the STL of its own loft has a largest distance below `1e-9` m; (b) the same STL moved by `d = 0.004` m along z gives a 95th percentile within `tolerance_m` of `d` on a part that is flat in z, and the summary says that the part is outside the tolerance; (c) `match` that names a part that the mesh does not have raises `hs.UnknownKeys`; (d) `cap_m` below `d`: the values are the cap; (e) a second call with the same `store` reads no file again (count the calls of `hs.reference.read` with a monkeypatch); (f) a part with no group in `match` gives `None` and its summary. Run: they fail with `AttributeError: distances`.
- [ ] **Step 3:** Write `reference/distances.py` and export `distances`. Make `craft/references.py` call it.
- [ ] **Step 4:** Run `pixi run pytest -q tests/reference/test_distance.py tests/craft/test_references.py`. Expected: all pass (the 21 old tests, the new ones, and 18 in `test_references.py`).
- [ ] **Step 5:** `pixi run basedpyright src/hydrosandbox/reference src/hydrosandbox/craft/references.py tests/reference/test_distance.py`, `pixi run ruff check` on the same paths, `pixi run pytest -q tests/test_import_boundary.py`: no error.
- [ ] **Step 6:** Commit the four files.

### Task 3: The named points and the Rhino export tests on built objects

**Files:**
- Create: `src/hydrosandbox/export/points.py`, `tests/export/test_points.py`, `tests/minipoc_reference.py`
- Modify: `src/hydrosandbox/export/__init__.py`, `tests/export/test_rhino_export.py`, `tests/reference/test_read.py`, `tests/vessels/test_minipoc_reference.py`

**Interfaces:**
- Produces `hs.export.points(vessel: Vessel[Any]) -> Mapping[str, NDArray[np.float64]]`: for each lifting part, the six points `<part>.first.le`, `.first.te`, `.first.qc`, `.last.le`, `.last.te`, `.last.qc`, in body axes, metres, at zero joint angles; `first` is section 0 and `last` is the last section (ruling Z3). Read-only arrays. Built on `hydrosandbox.mesh.stations.station_points`.
- Produces `tests/minipoc_reference.py`: `MINIPOC_CAD` (the `AxesMap` of `axes.minipoc_cad` of `vessels/minipoc/minipoc.yaml:52-56`), `lifting_surfaces() -> ReferenceSpec` (file `vessels/minipoc/assets/minipoc_surfaces_and_points.stp`, unit mm, that map, the `match` of `minipoc.yaml:138-147`), `hull() -> ReferenceSpec` (`minipoc.yaml:148-151`).

- [ ] **Step 1:** Read inventory 2.5, 2.7 and the rows `test_rhino_export.py`, `test_read.py`, `test_minipoc_reference.py` of section 4.
- [ ] **Step 2: failing tests** in `tests/export/test_points.py`: on `hs.reference_boat()`, `rudder.first.le` is `le_m` of section 0 of the rudder; `rudder.last.te` is the trailing edge of its last section (`station_points` at x/c 1); `front_foil.first.le` is `le_m` of section 0 of the front foil (the port tip); the mapping has 6 names for each lifting part and none for another part; an array of the mapping cannot be written. Run: they fail (no `points`).
- [ ] **Step 3:** Write `export/points.py`, export `points` from `hydrosandbox.export`. Run the tests of Step 2: pass.
- [ ] **Step 4:** In `tests/export/test_rhino_export.py` replace the fixture `boat` by `hs.reference_boat()` with its plan (see Task 2 Step 2) and its mesh, `hs.craft.points(...)` by `hs.export.points(vessel)`, and the craft of `:228` by `built_crafts.saved_minipoc()` with `minipoc_reference.lifting_surfaces()`. A number that changes because `first` is now section 0 gets the new value computed in the test from the sections, with a comment that names ruling Z3; report the old and the new value.
- [ ] **Step 5:** In `tests/reference/test_read.py` replace `_minipoc_spec` by `minipoc_reference.lifting_surfaces()`; keep the direct `read` half of `:820`. In `tests/vessels/test_minipoc_reference.py` use `built_crafts.saved_minipoc()`, `hs.mesh`, `hs.reference.distances([lifting_surfaces()], mesh, tolerance_m=...)`; keep the asserted percentiles and their bounds as they are; delete the assertion of the "2 degrees" note (it came from the YAML text). If a percentile is outside its bound with the saved MiniPOC, stop and report the numbers: do not change the bound.
- [ ] **Step 6:** Run `pixi run pytest -q tests/export/test_points.py tests/export/test_rhino_export.py` and `pixi run pytest -q -m "cad_slow or not cad_slow" tests/reference/test_read.py tests/vessels/test_minipoc_reference.py`. Expected: all pass. The tests of `test_read.py` that place an error in a YAML file (`:761`, `:776`, `:791`, the first half of `:820`, `:852`) still pass here: Task 5 deletes them.
- [ ] **Step 7:** basedpyright and ruff on the files of the task: no error. Commit them.

### Task 4: The reflection rules in `definition/`

**Files:**
- Create: `src/hydrosandbox/definition/reflection.py`, `tests/definition/test_reflection.py`
- Modify: `src/hydrosandbox/craft/place.py`, `tests/craft/test_place.py`

**Interfaces:**
- Produces `hydrosandbox.definition.reflection`: `reflect(sections: Sequence[Section]) -> tuple[Section, ...]` and `reflected_axis(axis: Vec3, antisymmetric: bool) -> Vec3`, moved as they are from `craft/place.py:95-123` with their docstrings.

- [ ] **Step 1:** Move the tests of `reflect` and `reflected_axis` that call the two functions directly from `tests/craft/test_place.py` to `tests/definition/test_reflection.py`, with the new import. Run: they fail on the import.
- [ ] **Step 2:** Create `definition/reflection.py` with the two functions; `craft/place.py` imports them from there and no longer defines them.
- [ ] **Step 3:** Run `pixi run pytest -q tests/definition/test_reflection.py tests/craft/test_place.py tests/test_import_boundary.py`: pass. basedpyright and ruff on the four files: no error. Commit.

### Task 5: The cut

One commit. Read inventory sections 1, 3, 4, 5, 6 and "What makes stage 0 hard" first.

**Files (delete):**
- `src/hydrosandbox/craft/` (all 14 files); `tests/craft/` (all, with `data/`); `tests/piece_craft.py`; `tests/test_guide.py`; `tests/vessels/test_minipoc_files.py`
- `scripts/craft_keys.py`, `scripts/measure_workbench_core.py`
- `docs/write-a-craft.md`
- `vessels/minipoc/minipoc.yaml`, `aft.yaml`, `front_strut.yaml`, the five `*.stations.csv`, `make_tables.py`; `vessels/reference/reference.yaml` and its four `*.stations.csv`
- `src/hydrosandbox/cli/reference.py`, `cli/motion.py`, `cli/export.py` (the commands of ruling Z2)

**Files (modify):**
- `src/hydrosandbox/__init__.py`: no `craft`; no `InvalidCraft`, no `NeedsKept`.
- `src/hydrosandbox/errors.py`: delete `HsError.text`, `InvalidCraft`, `NeedsKept`.
- `src/hydrosandbox/cli/__init__.py`, `cli/craft.py`, `cli/project.py`, `cli/output.py`: the commands that stay are `new-reference`, `describe`, `check`, `mesh`, `project types`, `cad solids`, `studio`. `describe`, `check`, `mesh` and `project types` take a project folder only: delete the top-file branches, `--merged`, `--overrides`, `TOP_SUFFIXES`, `is_top`, the `InvalidCraft` print branch, and the help text and module docstring lines that name a top file or a deleted command.
- `src/hydrosandbox/project/typegen.py`: delete `typed_craft_module` (its only caller is the top-file branch).
- `src/hydrosandbox/export/scene.py`, `export/__init__.py`: delete `PieceScene` and the docstring lines that name `hs.craft`.
- `src/hydrosandbox/store.py`: `ON_DISK = ("reference",)`.
- Docstrings that name `hs.craft` or the YAML files in `export/rhino.py`, `importers/gomboc.py`, `reference/__init__.py`, `reference/measure.py`, `reference/reader.py`, `reference/spec.py`, `cad/session.py` (inventory 6): say what is true after the cut.
- `tests/test_cli.py`: keep the 24 project-folder tests and the two `studio` tests; delete the tests of the deleted commands and branches; `:652` follows the new help text.
- `tests/reference/test_distance.py`: delete the tests that go through `hs.craft` (the 13 of inventory 4); the tests of Task 2 and the 8 tests of points stay.
- `tests/reference/test_read.py`: delete `:761`, `:776`, `:791`, `:852` and the YAML half of `:820`. `tests/reference/test_rhino_reference.py`: delete `:334`, `:397`.
- `tests/test_import_boundary.py`: no `craft` in `LAYERS`; delete the test that a module imports `ruamel` and the names of `hydrosandbox.craft.files`.
- `tests/test_store.py:210-223`: the test of one list in two places keeps what still exists.
- `tests/test_readme.py`, `scripts/interface_summary.py`, `docs/interface.md` (made again with the script), `README.md` (the section "A craft in text files" says in three lines that a craft is defined in Python and that this branch is in work; no YAML example).
- `pixi.toml`: `test-cad` names only files that exist; delete `ruamel.yaml`. `pyproject.toml`: delete `ruamel.yaml`. Then `pixi install` to write `pixi.lock`; if it cannot (no network), leave the two dependency lines as they are and say so in the report.
- `vessels/minipoc/assets/SOURCES.md`: no line on the YAML files.

**Interfaces:**
- Consumes: `hs.reference.distances` (Task 2), `hs.export.points` (Task 3), `hydrosandbox.definition.reflection` (Task 4), `tests/built_crafts.py`, `tests/minipoc_reference.py`.
- Produces: a package with no `hydrosandbox.craft`; `hs --help` lists 7 commands.

- [ ] **Step 1:** Make the deletions and the edits above.
- [ ] **Step 2:** `command grep -a -rn -E "hydrosandbox\.craft|hs\.craft|from hydrosandbox import .*craft|ruamel|InvalidCraft|NeedsKept|PieceScene" src tests scripts vessels examples README.md docs/interface.md pixi.toml pyproject.toml` gives no line (a line in `docs/superpowers/` does not count; `studio/` is not searched).
- [ ] **Step 3:** `pixi run python -c "import hydrosandbox as hs; print(hs.__version__)"` prints the version. `pixi run hs --help` lists `new-reference`, `describe`, `check`, `mesh`, `project`, `cad`, `studio` and no other command. `pixi run hs describe vessels/minipoc/project` prints the description.
- [ ] **Step 4:** Run `pixi run pytest -q tests/test_cli.py tests/test_import_boundary.py tests/test_store.py tests/test_readme.py tests/export tests/reference tests/definition/test_reflection.py tests/project tests/test_describe.py tests/vessels/test_minipoc.py tests/vessels/test_saved_craft.py`. Expected: all pass (a test with the marker `gpu` needs the device; it is in the default selection).
- [ ] **Step 5:** `pixi run typecheck` and `pixi run lint`: no error.
- [ ] **Step 6:** In the report: the count of deleted test functions for each file outside `tests/craft/`, with one line of reason for each group; the list of the commands that stage 4 must bring back with the tests of commit 6f546ba that describe them (`tests/test_cli.py` line ranges).
- [ ] **Step 7:** Commit by path (the deleted paths with `git rm -r`).
