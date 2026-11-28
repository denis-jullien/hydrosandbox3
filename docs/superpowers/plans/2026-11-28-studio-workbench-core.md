# Studio Workbench, Plan A: The Core Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the core what the workbench needs with no page: the MiniPOC in the vessel files, the key `references`, a reference read as triangles, the distance of the built parts to it, the picture and the motion as arrays, a text pass that the page can use, kept results, and a Rhino file of the built craft; each with an `hs` command.

**Architecture:** New modules of `hydrosandbox`: `store` (kept results), `rhino` (the one importer of rhino3dm), `reference` (read and distance), `export/scene.py`, `export/rhino.py`; changes in `craft` (a `Text` result, overlays, costly steps), `cad/kernel.py` (triangles of all shapes), `cli.py` (four commands). No server and no page (plan B).

**Tech Stack:** Python 3.14, numpy; OCP (in the default environment today); new optional libraries libigl and rhino3dm (PyPI, default environment); pytest.

**Spec:** `docs/superpowers/specs/2026-11-28-studio-workbench-design.md` (sections 4, 6, 7, 10, 11, 12) and `docs/superpowers/specs/2026-11-28-studio-principles.md` (P1 to P16).

## Global Constraints

- Body axes: +x forward, +y starboard, +z down, metres. Each array of a new public function is in body axes at zero joint angles unless its name says other.
- No physics is added. A function for display or for a measure says so in its doc text.
- The core imports numpy only. A third-party import is inside a function of one named module, with one named exception in `tests/test_import_boundary.py`: `OCP` in `hydrosandbox.cad.kernel`, `ruamel` in `hydrosandbox.craft.files` (both exist), `rhino3dm` in `hydrosandbox.rhino`, `igl` in `hydrosandbox.reference.distance` (both new).
- Layers in `tests/test_import_boundary.py`: `store` 1, `rhino` 1, `reference` 5; `export` may import `rhino`; `craft` may import `store` and `reference`; `export/scene.py` takes a vessel and a mesh, never a `Craft`.
- `import hydrosandbox` imports none of OCP, ruamel, rhino3dm, igl, warp (the tests that check this stay green and get the two new names).
- Identities do not move: the reference boat of the files has the identity `d805c2868bf965e9`; the files in `vessels/minipoc/project/` and `vessels/kitefoil/project/` stay byte for byte; `vessels/minipoc/define.py` is not changed.
- The key table `src/hydrosandbox/craft/keys.py` is the one source of keys, checks, messages, schema and the key reference of the guide (`pixi run python scripts/craft_keys.py`). `docs/write-a-craft.md` is tested by `tests/test_guide.py`: a text that the guide quotes changes in the same commit.
- An error for a person is an `HsError` with the file, the line and the field. No traceback for a wrong file.
- **Memory.** A tolerance is never a bare number: a length has its unit in its name (`deflection_m`). No function makes more triangles than its `budget`. A test or a script that reads a CAD or mesh file runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`; one such run at a time. A process over 2 GB in a test of this plan is a defect to report.
- No GPU: no `hs.build` with the default engine. A solve uses `engine="reference"`.
- Tests: an implementer runs the tests of its task and the guard set `tests/test_import_boundary.py tests/mesh/test_stations.py tests/test_readme.py tests/test_cli.py tests/craft tests/test_guide.py`, with lint and type check. The whole default tier runs one time, at the end of the plan, by the coordinator.
- A slow test that reads the MiniPOC STEP has the marker `cad_slow` and is added to the task `test-cad` of `pixi.toml`.
- Machine: `pixi run python`, `pixi run hs`; in zsh quote globs; `grep` is ugrep (`command grep -a`); scratch in `~/claude-scratch/2026-11-28/workbench-core/` (not `/tmp`); other repositories are read-only; never run `trail`; never stage `.trail/` or `.superpowers/`.
- Commits: one line, a short subject plus the facts and numbers that matter; no co-author line; stage by path. A refactor deletes the old surface and moves its callers in the same commit.
- Text for people (doc texts, messages, the guide): short sentences, simple technical English.

## Review Focus

1. **A unit or an axis fault in a reference** (a factor of 1000, a sign of y or z): the distance is then wrong with no message. Expected: each reader test checks a known point in body axes, and the MiniPOC STEP test pins the triangle count in 0.5 to 1.5 million.
2. **An unsaved text against the disk** (`texts`): a file that is included, a table, a path that is written relative. Expected: the result of a load with `texts` equals the load of the same text on disk, with the same lines in each origin.
3. **A kept result that is old**: a source file or a reference file that changed on disk. Expected: its hash is in the key; the old result is not used.
4. **A reference file that is wrong or too large** (an STL cut short, no triangle, a NaN, a file over the budget). Expected: an `HsError` with the path and what to do; no array over the budget is made.
5. **A mirrored piece** in the new results: the name map of a port copy, `hs pose --set rake=2deg` for a pair, the rule `antisymmetric`. Expected: the port copy has its own name and the key of the piece; a pair name sets both copies.

---

### Task 1: The MiniPOC in the vessel files

**Files:**
- Create: `vessels/minipoc/minipoc.yaml`, `vessels/minipoc/aft.yaml`, `vessels/minipoc/front_strut.yaml`, the station tables `vessels/minipoc/*.stations.csv`
- Test: `tests/vessels/test_minipoc_files.py`

**Interfaces:**
- Consumes: `hs.craft.load`, `vessels.minipoc.define.minipoc()` and `mesh_plan(vessel)`, `hs.to_document`, `hs.build(vessel, mesh, config, engine="reference")`.
- Produces: the craft `vessels/minipoc/minipoc.yaml` with the final part names of `define.py` (`front_foil`, `front_strut_stbd`, `front_strut_port`, `pod_stbd`, `pod_port`, `rudder_stbd`, `rudder_port`, `elevator_stbd`, `elevator_port`, and its propellers, servos, shafts, radar as `define.py` names them) and a `mesh` key that gives the plan of `mesh_plan`.

- [ ] **Step 1: Write the failing test**

```python
def test_each_part_has_the_sections_of_define_py():
    ours, theirs = hs.craft.load(TOP).vessel, minipoc()
    reversed_rows = {"front_strut_port", "rudder_port"}   # design 7.1: the mirror of the files
    for part in theirs.parts:
        mine = _part(ours, part.name)
        if hasattr(part, "sections"):
            rows = part.sections[::-1] if part.name in reversed_rows else part.sections
            _same_sections(mine.sections, rows, tolerance=1e-12)   # le_m, chord_m, twist_rad, airfoil points
        assert _record(mine) == _record(part)   # to_document with no `sections`, no `declared_at`

def test_the_frames_servos_shafts_and_body_are_those_of_define_py(): ...   # documents equal

def test_the_mesh_key_gives_the_plan_of_define_py():
    assert hs.craft.load(TOP).plan.id == mesh_plan(minipoc()).id

def test_one_captive_case_gives_the_same_loads():
    # reference engine, no GPU; the case and the config are those of an existing captive test of
    # tests/vessels/test_minipoc.py (name it in a comment)
    a, b = _captive(hs.craft.load(TOP)), _captive_define()
    assert np.max(np.abs(a.total_wrench_body - b.total_wrench_body)) <= BOUND   # BOUND: step 4
```

- [ ] **Step 2: Run it; it fails** (`pixi run pytest tests/vessels/test_minipoc_files.py -q`: the top file does not exist).

- [ ] **Step 3: Write the files.** Follow `docs/write-a-craft.md`. The aft unit and the front strut are mirrored pieces (`use` with `mirror: true`); the front foil is `symmetric`; the Gomboc sources are `assets/aft_251017_v5_5cm.foil` and `assets/front_251017_v4.foil`, placed with `at_m` from `assets/positions.json` as `define.py` places them; `incidence_deg: 2` on the front foil; the propeller with `curve: assets/minipoc_propeller_cfd_curves.csv`. The station tables hold the stations of `define.py`: write them from its sections with a script in the scratch folder (17 digits), not by hand.

If `define.py` has something that the files cannot say, stop and report BLOCKED with the thing; do not add a key.

- [ ] **Step 4: Measure the bound.** Run the captive test with a print of the difference. If the largest difference is under 1e-9 of the largest load, set `BOUND` to 10 times the measured value and write the measured value in a comment. If it is larger, stop and report it as a finding (DONE_WITH_CONCERNS): the number is not tuned.

- [ ] **Step 5: Run the tests and the guard set; commit.**

---

### Task 2: Kept results, `hydrosandbox.store`

**Files:**
- Create: `src/hydrosandbox/store.py`
- Modify: `tests/test_import_boundary.py` (layer `store`: 1)
- Test: `tests/test_store.py`

**Interfaces:**
- Produces:
  - `key_of(*parts: object) -> str`: 16 hex digits; a part is a document (dict, list, str, number), `bytes`, or a numpy array; stable across runs.
  - `file_hash(path: Path) -> str`: SHA-256 of the bytes of a file.
  - `class Kept`: `arrays: Mapping[str, NDArray]` (read-only arrays), `record: Mapping[str, Any]`.
  - `class Store(folder: Path | None = None, on_disk: Collection[str] = ())`: `get(kind: str, key: str) -> Kept | None`; `put(kind: str, key: str, arrays: Mapping[str, NDArray], record: Mapping[str, Any]) -> Kept`. A kind in `on_disk` is also written to `<folder>/<kind>/<key>.npz` and `<key>.json`, through a temporary file and a rename.

- [ ] **Step 1: Write the failing tests**: `put` then `get` gives equal arrays and record; a returned array is read-only; a second `Store` on the same folder gets an `on_disk` kind and does not get another kind; a file cut short on disk gives `None` (not an error) and is written again by the next `put`; `key_of` of equal documents with keys in another order is equal; `key_of` changes when one array value changes.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement `store.py`.**
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 3: The text pass as a result, with overlays

**Files:**
- Modify: `src/hydrosandbox/craft/files.py`, `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/text.py`, `src/hydrosandbox/craft/place.py`, `src/hydrosandbox/craft/__init__.py`, `src/hydrosandbox/__init__.py`, `scripts/interface_summary.py`, `docs/interface.md`
- Test: `tests/craft/test_text.py`

**Interfaces:**
- Produces (in `hydrosandbox.craft`, exported as `hs.craft.*`):
  - `@dataclass class Span`: `file: Path`, `line: int` (from 1), `column: int` (from 1), `end_column: int` (one after the last character of the value).
  - `@dataclass class ValueOrigin`: `kind: Literal["typed", "formula", "source", "default"]`, `names: tuple[str, ...]` (the names a formula reads), `result: float | None`.
  - `@dataclass class Made`: `kind: str` (`"part"`, `"frame"`, `"servo"`, `"shaft"`), `key: KeyPath` (the key in its file), `file: Path`, `piece: str | None` (the `use` entry), `copy: Literal["stbd", "port"] | None`.
  - `class Text`: `top: Path`; `description: Description`; `pieces: Mapping[str, Description]`; `tables: Mapping[Path, Table]`; `errors: tuple[dict[str, Any], ...]` (the entries of the text pass; empty when the text is good); `span(path: KeyPath, piece: str | None = None) -> Span`; `cell(table: Path, row: int, column: str) -> Span`; `origin_of(path: KeyPath, piece: str | None = None) -> ValueOrigin`; `files: tuple[Path, ...]` (each file read, in the order read).
  - `read(path, texts: Mapping[Path, str] | None = None) -> Text`: never raises for a fault of the text (the faults are in `errors`); raises only when the top file cannot be read.
  - `load(path, texts=None) -> Craft`: builds from `read`. `Craft` gets `text: Text` and `names: Mapping[str, Made]` (each final name of a part, a frame, a servo, a shaft).
  - An error that `load` raises has the attribute `text: Text`.
- `texts`: a path in the map is used in place of the file on disk, for a YAML file and for a table. Paths are compared after `Path.resolve()`.

- [ ] **Step 1: Write the failing tests** (crafts in `tmp_path`, and `tests/craft/data/twin/`):

```python
def test_a_load_with_texts_equals_the_load_of_the_same_text_on_disk(tmp_path):
    # copy the twin craft; change beam_m in memory only
    craft = hs.craft.load(top, texts={top: changed, table: changed_table})
    write(top, changed); write(table, changed_table)
    assert craft.vessel.id == hs.craft.load(top).vessel.id
    assert craft.text.span(("values", "beam_m")) == hs.craft.load(top).text.span(("values", "beam_m"))

def test_a_span_covers_the_value(tmp_path):
    # `  beam_m: 0.80   # comment` at line 7
    assert text.span(("values", "beam_m")) == Span(top, 7, 11, 15)

def test_the_origin_of_a_number(tmp_path):
    assert text.origin_of(("values", "beam_m")).kind == "typed"
    o = text.origin_of(("values", "y_rudder_m"))            # beam_m / 2 - 0.09
    assert (o.kind, o.names, o.result) == ("formula", ("beam_m",), pytest.approx(0.31))

def test_a_text_with_faults_is_read(tmp_path):
    text = hs.craft.read(top_with_a_wrong_key)
    assert [e["kind"] for e in text.errors] == ["UnknownKey"]
    with pytest.raises(InvalidCraft) as error: hs.craft.load(top_with_a_wrong_key)
    assert error.value.text.errors == text.errors

def test_a_geometry_error_carries_the_text(tmp_path): ...     # upper side down: error.text.span works

def test_the_names_of_a_mirrored_piece():
    made = hs.craft.load(TWIN).names["rudder_port"]
    assert (made.kind, made.key, made.piece, made.copy) == ("part", ("parts", "rudder"), "aft", "port")
    assert made.file.name == "aft.yaml"

def test_a_cell_span_and_a_table_in_the_text(): ...            # Text.tables has each table; cell() gives its range
def test_texts_for_an_included_file_and_for_a_piece(tmp_path): ...   # the overlay of a file of `header.includes` and of a piece file is used
```

A default value (`ValueOrigin.kind == "default"`) and a value read from a source are tested where the key table gives a default and where a Gomboc part has a cell left empty.

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** `files.py`: the readers take the text from `texts` and keep the end column of each value and cell. `build.py`: `load` goes through `read`; errors get `text`. Keep one way to read a file: delete a function that only the old path used.
- [ ] **Step 4: Update `docs/interface.md`** with `pixi run python scripts/interface_summary.py` (as `tests/test_readme.py` checks).
- [ ] **Step 5: Run the tests and the guard set; commit.**

---

### Task 4: Costly steps and `costly="kept"`

**Files:**
- Create: `src/hydrosandbox/craft/steps.py`
- Modify: `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/sources.py`, `src/hydrosandbox/craft/__init__.py`, `src/hydrosandbox/errors.py`, `tests/test_import_boundary.py` (`craft` may import `store`), `docs/interface.md`
- Test: `tests/craft/test_costly.py`

**Interfaces:**
- Consumes: `Store`, `key_of`, `file_hash` (Task 2); `load(path, texts)` (Task 3).
- Produces:
  - `load(path, texts=None, store: Store | None = None, costly: Literal["compute", "kept"] = "compute") -> Craft`.
  - Kept kinds and keys: `"gomboc_distance"` with `key_of(identity of the part, file_hash(source), place of the source, incidence)`; `"step_cut"` with `key_of(identity of the binding, file_hash(source))`. Both are in `on_disk`.
  - `steps.py`: each costly step as a plain function from a document and paths to arrays and a record (it can run in another process): `gomboc_distance(job: Mapping[str, Any]) -> tuple[dict[str, NDArray], dict[str, Any]]`, `step_cut(job) -> ...`; and `run(kind: str, job: Mapping[str, Any])`.
  - `Craft.waiting: tuple[Waiting, ...]`; `@dataclass class Waiting`: `kind: str`, `key: str`, `part: str`, `job: Mapping[str, Any]` (JSON-safe).
  - `class NeedsKept(HsError)` in `errors.py`: raised by `costly="kept"` when a result that the craft needs to exist is not in the store (a STEP cut); `data` has `kind`, `key`, `job`.
  - `measure(craft: Craft, store: Store) -> Craft`: runs or reads each waiting step and gives the craft with its import report.
- With `costly="kept"` and a Gomboc distance not in the store: the load goes on, `craft.import_report is None`, the part is in `craft.waiting`.

- [ ] **Step 1: Write the failing tests** (the MiniPOC elevator craft `tests/craft/data/minipoc_elevator/`):

```python
def test_a_second_load_with_a_store_measures_nothing(tmp_path, monkeypatch):
    store = Store(tmp_path, on_disk=("gomboc_distance", "step_cut"))
    first = hs.craft.load(ELEVATOR, store=store)
    calls = _count(monkeypatch, "hydrosandbox.craft.steps.gomboc_distance")
    second = hs.craft.load(ELEVATOR, store=store)
    assert calls() == 0 and hs.to_document(second.import_report) == hs.to_document(first.import_report)

def test_kept_with_an_empty_store_gives_the_picture_and_waits(tmp_path):
    craft = hs.craft.load(ELEVATOR, store=Store(tmp_path), costly="kept")
    assert craft.import_report is None and [w.part for w in craft.waiting] == ["elevator"]
    assert craft.vessel.id == hs.craft.load(ELEVATOR).vessel.id

def test_measure_gives_the_report_of_compute(tmp_path): ...
def test_a_changed_source_file_is_measured_again(tmp_path): ...   # copy the craft, change one byte of the .foil copy: key differs
def test_a_step_runs_from_its_job_alone(tmp_path):                # steps.run(w.kind, json.loads(json.dumps(w.job))) equals the kept arrays
def test_kept_needs_the_cut_of_a_step_solid(tmp_path): ...        # marker cad_slow; NeedsKept with kind "step_cut"
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** Move the two costly computations behind `steps.py`; `build.py` and `sources.py` call them through one helper that looks in the store first. `hs check` and `hs build` keep `costly="compute"` and get the same results as before (the tests of `tests/craft` and `tests/test_cli.py` prove it).
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 5: The key `references`

**Files:**
- Modify: `src/hydrosandbox/craft/keys.py`, `src/hydrosandbox/craft/text.py`, `src/hydrosandbox/craft/build.py`, `docs/write-a-craft.md` (a section "A reference to measure against" and the key reference), `vessels/minipoc/minipoc.yaml`
- Test: `tests/craft/test_references.py`, `tests/craft/test_keys.py`, `tests/test_guide.py`

**Interfaces:**
- Consumes: the `axes` maps and the `unit` values of a STEP source (the key table has them).
- Produces:
  - Top key `references` (refused in a piece): `references.<name>` with `file` (required; `.stp`, `.step`, `.stl`, `.3dm`), `unit` (required), `axes` (required; the name of an axes map), `measure` (bool, default true), `match` (a map from a final part name to a list of group names), `deflection_mm` (a number over 0).
  - `@dataclass class ReferenceSpec`: `name: str`, `file: Path`, `unit: str`, `axes: AxesMap`, `measure: bool`, `match: Mapping[str, tuple[str, ...]]`, `deflection_m: float | None`.
  - `Craft.references: tuple[ReferenceSpec, ...]`.
- Errors of the text pass: a file that does not exist (`SourceNotFound` at `references.<name>.file`); an extension that is not one of the four; a part name in `match` that the craft does not have, with the nearest name; `references` in a piece (`TopFileKey`).

- [ ] **Step 1: Write the failing tests**: a craft with the key loads and `craft.references[0]` has the values; the identity of the vessel with and with no `references` key is equal; each error above has its kind, file, line and path; the schema accepts the key in a top file and refuses it in a piece schema; the guide quotes the MiniPOC `references` block and the guide test keeps it true.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement; add to `vessels/minipoc/minipoc.yaml`** the axes map `minipoc_cad` (`forward: +x`, `starboard: -y`, `down: -z`, `origin_m: [0.85, 0.0, 0.0]`) and the two references of design 7.2, with `match` for each lifting part (front foil: `WingIBPort, WingIBStbd, WingOBPort, WingOBStbd`; `front_strut_stbd`: `StrutStbd`; `front_strut_port`: `StrutPort`; `rudder_port`: `AftStrut`; `rudder_stbd`: `AftStrut#2`; `elevator_port`: `AftElevatorStbd, AftElevatorPort`; `elevator_stbd`: `AftElevatorPort#2, AftElevatorStbd#2`) and an empty list for each pod. Make the key reference again (`pixi run python scripts/craft_keys.py`).
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 6: A reference as triangles (STL and STEP), `hs references`

**Files:**
- Create: `src/hydrosandbox/reference/__init__.py`, `src/hydrosandbox/reference/read.py`, `src/hydrosandbox/reference/stl.py`
- Modify: `src/hydrosandbox/cad/kernel.py`, `src/hydrosandbox/cli.py`, `tests/test_import_boundary.py` (layer `reference`: 5; `craft` may import it), `pixi.toml` (the new slow test in `test-cad`), `docs/write-a-craft.md`
- Test: `tests/reference/test_read.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `ReferenceSpec` (Task 5), `Store` (Task 2), `hydrosandbox.cad` axes maps and units.
- Produces:
  - `kernel.triangles(path: str, deflection_m: float | None, angular_rad: float, budget: int, site: str) -> list[tuple[NDArray, NDArray]]`: for each shape of a STEP file (each solid, then each shell that is in no solid, then each face that is in no shell), `points (n, 3)` in metres in the axes of the file and `triangles (m, 3)`. `deflection_m=None`: 5e-4 of the longest side of the bounding box of the file. Raises the budget error (below) before it makes arrays over the budget.
  - `kernel.shape_names(path: str) -> list[str]`: the names of the `MANIFOLD_SOLID_BREP` and `SHELL_BASED_SURFACE_MODEL` items of the STEP text, in the order of `kernel.triangles`; an empty list when the count does not agree with the shapes.
  - `@dataclass class Group`: `name: str`, `layer: tuple[str, ...]`, `colour: tuple[int, int, int] | None`, `visible: bool`, `first: int`, `count: int` (its range of triangles).
  - `@dataclass class Reference`: `name: str`, `points: NDArray` (float64, body axes, metres), `triangles: NDArray` (int64), `group: NDArray` (int32, for each triangle), `groups: tuple[Group, ...]`, `deflection_m: float | None`, `notes: tuple[str, ...]`.
  - `reference.read(spec: ReferenceSpec, *, budget: int = 6_000_000, store: Store | None = None) -> Reference`. Kept kind `"reference"` (on disk), key `key_of(file_hash(file), unit, axes document, deflection_m, budget)`.
  - `class OverBudget(HsError)`: `data` has `count`, `budget`, `file`; the message says how to make the reference smaller.
  - Group names: a name that the file gives two times gets `#2`, `#3` in the order of the file. With no names: `shape_1`, `shape_2`, and a note.
  - `hs references <top.yaml> [--json]`: for each reference its file, triangle count, bounding box in body axes, and its groups with their counts.

- [ ] **Step 1: Write the failing tests**:

```python
def test_an_stl_in_millimetres_with_axes_lands_in_body_axes(tmp_path):
    # one triangle at file (850, -100, -200) mm, (860, -100, -200), (850, -110, -200); axes minipoc_cad
    ref = read(_spec(tmp_path / "t.stl", unit="mm", axes=MINIPOC_CAD))
    np.testing.assert_allclose(ref.points[0], [0.0, 0.1, 0.2], atol=1e-12)

def test_text_and_binary_stl_give_the_same_reference(tmp_path): ...
def test_welded_vertices(tmp_path): ...                      # 2 triangles that share an edge: 4 points
def test_a_wrong_stl_is_an_error_with_its_path(tmp_path): ...   # cut short; no triangle; a NaN: HsError, data["file"]
def test_over_the_budget_is_refused_before_arrays(tmp_path): ... # budget=1 on a 2-triangle file: OverBudget, count == 2
def test_a_kept_reference_is_not_read_again(tmp_path, monkeypatch): ...
def test_a_changed_file_is_read_again(tmp_path): ...

@pytest.mark.cad_slow
def test_the_minipoc_step():
    ref = read(_minipoc_spec("lifting_surfaces"))
    assert 500_000 <= len(ref.triangles) <= 1_500_000        # 872 000 measured; a unit fault fails this
    assert [g.name for g in ref.groups] == ["shell_1", "StrutPort", "StrutStbd", "WingIBPort", "WingIBStbd",
        "WingOBPort", "WingOBStbd", "AftElevatorStbd", "AftStrut", "AftElevatorPort", "AftStrut#2",
        "AftElevatorPort#2", "AftElevatorStbd#2"]
    wing = ref.points[np.unique(ref.triangles[_of(ref, "WingOBStbd")])]
    assert 0.32 < wing[:, 1].min() and wing[:, 1].max() < 0.54 and 0.41 < wing[:, 2].min() < 0.44   # starboard, below
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** `cad/kernel.py` sets the kernel to metres: a deflection goes to it in metres. The count of triangles of a STEP shape is known only after its tessellation: tessellate shape by shape, add the counts, and stop at the first shape that passes the budget. Run the slow test under the memory cap of the Global Constraints.
- [ ] **Step 4: Add `hs references`**, with a test in `tests/test_cli.py` on a small STL craft.
- [ ] **Step 5: Run the tests and the guard set; commit.**

---

### Task 7: Rhino files, `hydrosandbox.rhino` and a `.3dm` reference

**Files:**
- Create: `src/hydrosandbox/rhino.py`, `src/hydrosandbox/reference/rhino.py`
- Modify: `pixi.toml` and `pixi.lock` (`rhino3dm = ">=8.35"` in `pypi-dependencies`, with the comment that names its one importer), `tests/test_import_boundary.py` (layer `rhino`: 1; the exception for `rhino3dm`; `import hydrosandbox` does not import it), `src/hydrosandbox/reference/read.py`
- Test: `tests/test_rhino.py`, `tests/reference/test_rhino_reference.py`

**Interfaces:**
- Produces:
  - `hydrosandbox.rhino`: the only module that imports rhino3dm, inside its functions. `open_file(path, site) -> RhinoFile`; `RhinoFile.unit: str`; `RhinoFile.layers: tuple[tuple[str, ...], ...]`; `RhinoFile.objects() -> Iterator[RhinoObject]` with `name`, `layer`, `colour`, `visible`, `kind`, and block instances given as their objects with the transform applied; `RhinoObject.faces() -> Iterator[RhinoFace]`; `RhinoFace.stored_mesh() -> tuple[NDArray, NDArray] | None`; `RhinoFace.is_whole_surface: bool` (its only loop is the boundary of its surface); `RhinoFace.evaluate(deflection: float) -> tuple[NDArray, NDArray]` (points of the exact surface on a grid in its two parameters, fine enough that the largest distance from a triangle to the surface is under `deflection`, in the unit of the file).
  - `new_file(unit: str) -> RhinoWriter` with `layer(path, colour)`, `add_mesh`, `add_curve`, `add_point`, `add_line`, `set_text`, `write(path)` (used by Task 10).
  - `reference.read` reads `.3dm`: for each object and face, the stored mesh; our own triangles (`evaluate`) for a face that is a whole surface and has no stored mesh, and for each face of a group that is in a `match` list of the spec; a trimmed face with no stored mesh is in `Reference.notes` and has no triangle. Groups are objects; `Group.layer` and `Group.visible` come from the layer.

- [ ] **Step 1: Write the failing tests.** Each test makes its file with rhino3dm in `tmp_path` (through `hydrosandbox.rhino.new_file` where it can, and with rhino3dm in the test for a NURBS surface):

```python
def test_a_whole_surface_with_no_stored_mesh_is_evaluated(tmp_path):
    # a quarter cylinder of radius 100 mm, length 200 mm, as one NURBS surface, no mesh, layer "wing"
    ref = read(_spec(path, unit="mm", axes=BODY_AS_FILE, deflection_mm=0.05))
    r = np.hypot(ref.points[:, 1], ref.points[:, 2])
    assert np.abs(r - 0.100).max() < 1e-9                              # the points are on the surface
    assert _largest_sag(ref, radius=0.100) < 0.05e-3                   # the triangles are within the deflection
    assert ref.groups[0].layer == ("wing",)

def test_a_mesh_object_is_read_with_its_name_and_layer(tmp_path): ...
def test_a_hidden_layer_gives_groups_that_are_not_visible(tmp_path): ...
def test_a_trimmed_face_with_no_mesh_is_a_note(tmp_path): ...         # a trimmed plane (Brep.CreateTrimmedPlane): no triangle, one note with the object name
def test_the_budget_holds_for_a_rhino_file(tmp_path): ...
def test_import_hydrosandbox_does_not_import_rhino3dm(): ...
```

A block instance is tested if rhino3dm can write one; if it cannot, say so in the report (not tested, with the reason).

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement.** The grid of `evaluate` starts coarse and doubles until the largest distance between the middle of each grid edge on the surface and the middle of the straight edge is under the deflection; a ceiling on the grid size comes from the budget.
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 8: The distance to a reference, `hs distance`

**Files:**
- Create: `src/hydrosandbox/reference/distance.py`
- Modify: `pixi.toml` and `pixi.lock` (`libigl = ">=2.6"`, with the comment that names its one importer and its licence MPL-2.0), `tests/test_import_boundary.py` (the exception for `igl`), `src/hydrosandbox/reference/__init__.py`, `src/hydrosandbox/cli.py`, `docs/write-a-craft.md`
- Test: `tests/reference/test_distance.py`, `tests/vessels/test_minipoc_reference.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `Reference`, `Group` (Task 6); `Craft.references`, `ReferenceSpec.match` (Task 5); `Mesh.lofts`; `Store`.
- Produces:
  - `@dataclass class Distance`: `distance_m: NDArray` (n,), `group: NDArray` (n, int32; the group of the nearest triangle), `no_counterpart: NDArray` (n, bool), `deflection_m: float | None`.
  - `distance(points_body_m: NDArray, reference: Reference, *, groups: Collection[str] | None = None, cap_m: float) -> Distance` (no sign; `igl.point_mesh_squared_distance`, float64).
  - `@dataclass class PartSummary`: `part: str`, `points: int`, `mean_m: float`, `p95_m: float`, `max_m: float`, `within: float` (the share within the tolerance), `no_counterpart: int`, `measured: bool`, `against: tuple[str, ...]`, `notes: tuple[str, ...]`.
  - `measure(craft: Craft, mesh: Mesh, references: Sequence[Reference], *, tolerance_m: float, cap_m: float | None = None, store: Store | None = None) -> dict[str, tuple[Distance | None, PartSummary]]`: for each lifting part and pod. The points are the vertices of the loft of the part without its two flat end faces. `cap_m=None`: 5 % of the longest side of the bounding box of all lofts. Notes: `incidence_deg` or `incidence_rad` of a Gomboc part ("turned 2 degrees about the quarter chord"), the count of rows with replaced cells. A part with an empty `match` list in every measured reference has `measured=False` and no `Distance`.
  - Kept kind `"reference_distance"` (in memory): key `key_of(the points, the key of each reference, the group names, cap_m)`.
  - `hs distance <top.yaml> [--tolerance-mm X] [--json]`: one row for each part (95 %, largest, share within the tolerance, no counterpart, notes), and under the table the tolerance of the triangles of each reference. Exit code 0.

- [ ] **Step 1: Write the failing tests**:

```python
def test_points_over_a_plane(): ...            # a square of 2 triangles at z = 0; points at z = -0.003: distance 0.003 each
def test_a_point_beyond_the_cap_has_no_counterpart(): ...
def test_groups_limit_the_search(): ...        # two squares in two groups; the far one is the answer when groups names it
def test_a_foil_turned_two_degrees_about_its_quarter_chord():
    # a reference made from the loft of a rectangular foil (chord 0.1 m); the same loft turned 2 deg about
    # the quarter-chord line: the trailing-edge points are at 0.075 * sin(2 deg) = 2.617 mm
    assert d.distance_m[trailing_edge].max() == pytest.approx(0.075 * math.sin(math.radians(2.0)), rel=2e-2)
def test_a_part_with_an_empty_match_is_not_measured(tmp_path): ...
def test_a_kept_distance_is_not_computed_again(tmp_path, monkeypatch): ...
def test_the_notes_of_a_gomboc_part(): ...     # tests/craft/data/minipoc_front_foil: "turned 2 degrees about the quarter chord"

@pytest.mark.cad_slow
def test_the_minipoc_against_its_step():       # the hand measure of 2026-11-28, vertices of the lofts
    s = _summaries(MINIPOC)
    assert s["elevator_stbd"].p95_m == pytest.approx(0.12e-3, abs=0.03e-3)
    assert s["rudder_stbd"].p95_m == pytest.approx(0.31e-3, abs=0.05e-3)
    assert s["front_foil"].p95_m == pytest.approx(2.63e-3, abs=0.15e-3)
    assert not s["pod_stbd"].measured
```

If a MiniPOC value is outside its band, report the value; do not change the band.

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement; add `hs distance`** with a test on a small STL craft in `tests/test_cli.py`.
- [ ] **Step 4: Run the tests (the slow one under the memory cap) and the guard set; commit.**

---

### Task 9: The picture and the motion as arrays, `hs pose`

**Files:**
- Create: `src/hydrosandbox/export/scene.py`
- Modify: `src/hydrosandbox/export/__init__.py`, `src/hydrosandbox/cli.py`, `docs/interface.md`
- Test: `tests/export/test_scene.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `Mesh.lofts`, `Mesh.lattices`, `mesh_unchecked`, `FrameTree.motion`, `hydrosandbox.solver.layout.layout(vessel, mesh)`, `Layout.geometry(angles)` (read `src/hydrosandbox/solver/layout.py` for the names of the hinge and of the kinematic normals), `Craft.names` (Task 3, in the command only).
- Produces:
  - `@dataclass class PartScene`: `name`, `kind`, `frame: str`, `loft_points (n, 3)`, `loft_quads (m, 4)`, `loft_tris (k, 3)`, `loft_station (n,)` (the station row of each vertex, int), `loft_around (n,)` (the position around the section, 0 to 1), `end_faces: tuple[range, range]` (the triangles of the two flat end faces), `lattice_corners (rings, 4, 3)` or None, `outlines: tuple[NDArray, ...]` (one closed outline for each station), `flaps: tuple[FlapScene, ...]`.
  - `@dataclass class FlapScene`: `signal: str`, `hinge_a (3,)`, `hinge_b (3,)`, `eta: tuple[float, float]`, `rings: NDArray` (the indices of the lattice rings behind the hinge).
  - `@dataclass class FrameScene`: `name`, `parent: str | None`, `kind`, `pivot (3,)`, `axis (3,)` or None, `limits_rad: tuple[float, float] | None`, `signal: str | None`.
  - `@dataclass class Scene`: `parts: tuple[PartScene, ...]`, `frames: tuple[FrameScene, ...]`, `points: Mapping[str, NDArray]` (`"<part>.first.le"` and the like), `propellers: tuple[...]` (centre, axis, diameter, frame), `plan_is_display: bool`.
  - `scene(vessel, mesh) -> Scene`; `display_plan(vessel) -> MeshPlan` (step 5 ms, reference speed 6 m/s, range 4 to 10 m/s) for a craft with no `mesh` key.
  - `@dataclass class Poses`: `frames: Mapping[str, tuple[NDArray, NDArray]]` (rotation (3, 3), position (3,)), `flaps: Mapping[str, FlapPose]`; `FlapPose`: `corners (rings, 4, 3)`, `normals (rings, 3)`, both for the rings of `FlapScene.rings`, in the frame of the part at zero joint angles.
  - `pose(vessel, mesh, angles: Mapping[str, float]) -> Poses`: `angles` maps the name of an angle signal to radians; a signal that is not given is 0; a name that is not a signal is an error with the nearest name.
  - `hs pose <top.yaml> --set <name>=<number><deg|rad> ... [--json]`: `<name>` is a servo or a flap of the craft; the name of a servo of a mirrored piece without its side sets both copies (`Craft.names`).
- The doc text of `pose` says: the simulator turns the normals of the rings behind a hinge in the boundary condition and does not move their corners; the turned corners are for display.

- [ ] **Step 1: Write the failing tests**:

```python
def test_the_scene_of_the_reference_boat():
    s = scene(boat, mesh)
    assert [p.name for p in s.parts] == [...]                     # the lifting parts and pods of the boat
    np.testing.assert_array_equal(s.parts[0].loft_points, mesh.lofts[s.parts[0].name].points)
    assert s.points["rudder.first.le"] == pytest.approx(...)       # the leading edge of the first section

def test_poses_are_the_motion_of_the_frame_tree():
    p = pose(vessel, mesh, {"rudder_servo.angle": 0.1})
    m = vessel.frames.motion(frame, {signal: 0.1})
    np.testing.assert_allclose(p.frames[frame.name][0], m.rotation); np.testing.assert_allclose(p.frames[frame.name][1], m.position_m)

def test_the_turned_rings_of_a_flap_have_the_kinematic_normals():
    # flap at +5 deg: the normal of each turned ring against the kinematic normal of Layout.geometry
    assert np.abs(turned_normals - kinematic_normals).max() <= BOUND   # measure it; write the value and BOUND in a comment
    # the sign: for a positive flap the trailing edge of the turned rings moves to +z (down), as definition/parts.py says

def test_a_failed_gate_still_gives_a_scene(): ...                  # mesh_unchecked
def test_a_craft_with_no_mesh_key_uses_the_display_plan(): ...      # plan_is_display
def test_an_unknown_signal_is_an_error_with_the_nearest_name(): ...
```

If the turned normals and the kinematic normals differ by more than round-off (the core may use a small-angle form), report the measured difference and what the core does; the bound is then that difference with a margin, stated.

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement; add `hs pose`** with tests in `tests/test_cli.py` (a single servo; the pair name of `tests/craft/data/twin`: both copies; `antisymmetric`: the yaw frames turn the same way in body axes).
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 10: The built craft as a Rhino file, `hs export rhino`

**Files:**
- Create: `src/hydrosandbox/export/rhino.py`
- Modify: `src/hydrosandbox/export/__init__.py`, `src/hydrosandbox/cli.py`, `tests/test_import_boundary.py` (`export` may import `rhino`), `docs/write-a-craft.md`, `README.md`
- Test: `tests/export/test_rhino_export.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `scene` (Task 9), `hydrosandbox.rhino.new_file` (Task 7), axes maps and units of `hydrosandbox.cad`.
- Produces:
  - `export.rhino.write(vessel, mesh, path, *, axes: AxesMap | None = None, unit: str = "m", text: Mapping[str, str] = {}) -> Path`: zero joint angles; the positions go from body axes to the axes and the unit given.
  - Layers and names: `built::<part>` with the mesh `<part> loft`, the curves `<part> station <row>`, the points `<part>.first.le` and the like, the lines `<part> flap <n> hinge`; `built::frames` with a point `<frame> pivot` and a line `<frame> axis`; the document text has `vessel_id` and `top_file`.
  - `hs export rhino <top.yaml> [--out FILE] [--axes NAME] [--unit mm|m]`: default axes and unit: those of the first reference; with no reference: body axes, metres. Default file: `build/<name of the top file>/<name>.3dm`.

- [ ] **Step 1: Write the failing tests** (read the written file back with `hydrosandbox.rhino.open_file`): the layers of the reference boat; the name of each object; the point `rudder.first.le` at its place in body axes; with `axes=minipoc_cad` and `unit="mm"` a body point (0, 0.1, 0.2) is at (850, -100, -200) in the file; the count of loft mesh faces equals the quads plus triangles of the loft; the document text.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement; add the command** with a test in `tests/test_cli.py`; add a short section to the guide ("See the built craft in Rhino") and one line to the README.
- [ ] **Step 4: Run the tests and the guard set; commit.**

---

### Task 11: Times, the guide, the results

**Files:**
- Create: `scripts/measure_workbench_core.py`
- Modify: `docs/write-a-craft.md`, `docs/interface.md`, `README.md`, `docs/superpowers/specs/2026-11-28-studio-workbench-design.md` (a block "Results of plan A" at its end; the text above it is not changed)
- Test: `tests/test_guide.py`, `tests/test_readme.py`

**Interfaces:**
- Consumes: all tasks.

- [ ] **Step 1: Write `scripts/measure_workbench_core.py`.** It prints one table for `vessels/minipoc/minipoc.yaml`, each row the median of 5 runs after one warm run, with the peak memory of the process: `read`; `load` with `costly="compute"`; `load` with `costly="kept"` and a full store; `load` with `costly="kept"` after a change of `incidence_deg` in a `texts` overlay (the picture) and `measure` after it (the measures); `hs.mesh`; `scene`; `pose` for one angle; the read of the two references with nothing kept and with the store; `measure` of the distance with nothing kept and with the store. Run it under the memory cap. No GPU.
- [ ] **Step 2: Compare with section 4 of the design.** Report each target that can be judged from the core (the picture under 0.5 s and under 1 s, the measures under 2 s, the open with and with no kept results as the sum of its core parts) as met or missed, with the number. A missed target is a finding in the report; change no code to meet it without a ruling.
- [ ] **Step 3: The guide.** One section for each new thing a person uses: `references` (with the MiniPOC block and `hs references`), `hs distance` (with its output on a small craft of `tests/craft/data/guide/` that gets one STL reference), `hs pose`, `hs export rhino`. Each command and each output that the guide shows is run by `tests/test_guide.py`.
- [ ] **Step 4: The results block** in the design: the tests of section 10 with what each proves and its measured value; the table of step 1; what differs from the design (each ruling of the run in one line); the limits; what waits for Denis.
- [ ] **Step 5: Run the guard set; commit.**
