# Vessel File Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A craft is described in YAML and CSV files that a person edits; a loader in the core (`hydrosandbox.craft`) makes from them the same `hs.Vessel` and `hs.ImportReport` that a Python script makes today.

**Architecture:** A new package `src/hydrosandbox/craft/` with six units: `files` (read YAML and CSV with the origin of each value, includes, merge), `formula` (parse and evaluate), `keys` (the key table, the checks, the JSON Schema), `geometry` (stations, sources, points, import report), `place` (pieces and the mirror), `build` (description to the objects of the core). It calls only the public constructors of the core. The command `hs` gets `check`, `describe`, `stations` and `schema` for a top file.

**Tech Stack:** Python 3.14, numpy, `ruamel.yaml` (new, one module), the standard `csv` and `ast` modules, pytest, basedpyright, ruff. pixi only.

**Spec:** `docs/superpowers/specs/2026-11-28-vessel-file-design.md` (approved by Denis on 2026-11-28). It is the authority: where this plan and the spec differ, the spec wins and the difference is reported.

## Global Constraints

- Body axes: +x forward, +y starboard, +z down. SI units. The core gets radians.
- No invented physics. This plan adds no equation of the flow.
- The loader calls only public names of `hydrosandbox` (`hs.Foil`, `hs.Strut`, `hs.Pod`, `hs.Propeller`, `hs.RigidBody`, `hs.FrameTree`, `hs.Servo`, `hs.Shaft`, `hs.Flap`, `hs.Airfoil`, `hs.Section`, `hs.Vessel`, `hs.ImportReport`, `hs.MeshPlan`, `hs.cad.*`, `hs.importers.gomboc.*`). No second model of a vessel.
- `import hydrosandbox` must not import `ruamel`. Only `hydrosandbox/craft/files.py` imports it, inside its functions.
- The format: YAML 1.2; a file starts with `header: {format: 1, includes: [...]}`; a path is relative to the folder of the file that names it; later wins, maps merge key by key, a list or a scalar replaces, `null` removes, another kind is an error; a key typed two times in one file is an error; a key that the key table does not have is an error with the nearest key.
- Units are in the field names. An angle field exists as `_deg` and `_rad`; exactly one of them must be there. No default unit, no switch for a file.
- A formula has numbers, names of values, `+ - * / **`, a unary minus, parentheses, `sin cos tan asin acos atan atan2 sqrt abs min max rad deg`, `pi`, and coordinates of points. No condition, no loop, no `eval`.
- Each error is an `hs.errors.HsError` whose `data` has `file`, `line`, `column`, `path`, and where it applies `nearest`, `row`, `column_name`. Each object of the core that the loader makes gets `declared_at="<file>:<line>"`.
- The loader never writes outside `build/<name of the top file>/`. It never reorders rows of a table.
- A refactor deletes the old surface and moves its callers in the same commit; no shims.
- Text of comments, messages and documents: simple technical English, short sentences. Messages teach: they say what is wrong, where, and what to write.
- Commits: one line, a short subject plus the load-bearing facts, no co-author line. Stage by path. Never stage `.trail/` or `.superpowers/`.
- Machine: no bare `python` (use `pixi run python`); `pixi run pytest -q` is the default tier; `pixi run lint`; `pixi run typecheck`. No GPU is needed by this plan. Large or lasting scratch files go to `~/claude-scratch/2026-11-28/vessel-file/`.
- No test pins a number of its own output without a reason: a test compares with the Python way of the same craft, with a value typed in the test, or with Python arithmetic.

## Review Focus

1. A table saved by a spreadsheet: a byte-order mark, CRLF line ends, empty rows at the end, quoted cells are accepted; a decimal comma (`"1,5"`) is an error that names the file, the row and the column (Task 1).
2. One file reached by two paths (`a.yaml` and `sub/../a.yaml`) is read one time; an include that does not exist is an error with the line of the include (Task 2).
3. A value whose name is a function or `pi`, and a value with the name of a part, are refused where they are defined (Task 3).
4. An angle given as `_deg` and as `_rad` in one map, and an angle with no unit, are errors that name both keys (Task 4).
5. A mirrored piece placed with `y <= 0`, and a mirrored piece with a part that crosses the centre plane of the craft, are refused with the part and the place (Task 6).

---

### Task 1: The package, the YAML library, files with origins

**Files:**
- Create: `src/hydrosandbox/craft/__init__.py`, `src/hydrosandbox/craft/files.py`, `tests/craft/test_files.py`, `tests/craft/data/` (small fixture files)
- Modify: `pyproject.toml` (dependency `ruamel.yaml>=0.19`), `pixi.toml` and `pixi.lock`, `tests/test_import_boundary.py` (`craft` in `LAYERS` at layer 6; `ruamel` allowed for the module `hydrosandbox.craft.files` only, in functions only, as OCP for `hydrosandbox.cad.kernel`), `src/hydrosandbox/errors.py` (`InvalidCraft`), `src/hydrosandbox/__init__.py` (`craft` in the public subpackages)

**Interfaces:**
- Produces:
  - `Origin(file: str, line: int, column: int)` frozen, 1-based; `Origin.text() -> str` gives `"<file>:<line>"`.
  - `KeyPath = tuple[str | int, ...]`.
  - `read_yaml(path: str | Path) -> tuple[dict[str, Any], dict[KeyPath, Origin]]`: plain data (dict, list, float, int, str, bool, None) and the origin of each key and each list item.
  - `Table(path: Path, columns: tuple[str, ...], rows: tuple[dict[str, str], ...])` with `Table.origin(row: int, column: str) -> Origin`; `read_table(path: str | Path) -> Table`. A cell is text, `""` when empty.
  - `class InvalidCraft(HsError)`: `data["errors"]` is a list of `{"kind", "message", "file", "line", "column", "path", ...}`; its message lists each error on one line as `<file>:<line>: <message>`.

- [ ] **Step 1: Write the failing tests** in `tests/craft/test_files.py`:

```python
def test_yaml_1_2_types_and_origins(tmp_path):
    f = tmp_path / "a.yaml"
    f.write_text("values:\n  beam_m: 6.057625\n  flag: no\n  big: 1e3\n  y: beam_m / 2 - 0.167312\n")
    data, origins = read_yaml(f)
    assert data["values"] == {"beam_m": 6.057625, "flag": "no", "big": 1000.0, "y": "beam_m / 2 - 0.167312"}
    assert origins[("values", "y")] == Origin(str(f), 5, 3)

def test_a_key_typed_two_times_is_refused_with_its_line(tmp_path): ...   # InvalidCraft, line 3
def test_anchors_and_merge_keys_work_inside_one_file(tmp_path): ...
def test_a_file_that_is_not_a_map_is_refused(tmp_path): ...
def test_table_cells_are_text_with_row_and_column(tmp_path): ...        # origin of row 2, column "chord_m"
def test_table_of_a_spreadsheet(tmp_path): ...                           # BOM, CRLF, empty last rows, quoted cell
def test_table_with_two_columns_of_one_name_is_refused(tmp_path): ...
def test_import_hydrosandbox_does_not_import_ruamel(): ...               # in a subprocess, as the OCP test does
```

- [ ] **Step 2: Run them; they fail** (`pixi run pytest tests/craft/test_files.py -q`: import error).
- [ ] **Step 3: Add the dependency** (`pyproject.toml`, `pixi.toml`; `pixi install`), the layer and the allowed import in `tests/test_import_boundary.py`.
- [ ] **Step 4: Implement `files.py`** with `ruamel.yaml` in round-trip mode (`YAML()`), which keeps `.lc` line and column of each key. Convert its containers to plain data. Read a table with `csv.reader` (`utf-8-sig`, `newline=""`).
- [ ] **Step 5: Run the tests, the boundary test, lint, typecheck. Commit.**

### Task 2: Includes and the merge

**Files:**
- Modify: `src/hydrosandbox/craft/files.py`
- Test: `tests/craft/test_merge.py`

**Interfaces:**
- Consumes: `read_yaml`, `Origin`, `KeyPath`, `InvalidCraft`.
- Produces:
  - `Override(path: KeyPath, winner: Origin, loser: Origin)`.
  - `Description(top: Path, data: dict[str, Any], origins: dict[KeyPath, Origin], overrides: tuple[Override, ...], files: tuple[Path, ...])`; `Description.origin(path: KeyPath) -> Origin`; `Description.folder_of(path: KeyPath) -> Path` (the folder of the file that holds the value, for relative paths).
  - `load_description(top: str | Path) -> Description`. The key `header` is checked (`format` must be `1`) and is not part of `data`.

- [ ] **Step 1: Write the failing tests** (each with files in `tmp_path`):

```python
def test_the_including_file_wins_and_maps_merge(tmp_path):
    # base.yaml: values: {beam_m: 6.0, mass_kg: 30000}; top.yaml includes base.yaml and has values: {beam_m: 4.0}
    d = load_description(top)
    assert d.data["values"] == {"beam_m": 4.0, "mass_kg": 30000}
    assert d.origin(("values", "beam_m")).file.endswith("top.yaml")
    assert [o.path for o in d.overrides] == [("values", "beam_m")]
    assert d.overrides[0].loser.file.endswith("base.yaml")

def test_a_later_include_wins_over_an_earlier_one(tmp_path): ...
def test_a_list_replaces_a_list_whole(tmp_path): ...
def test_null_removes_a_key(tmp_path): ...
def test_a_map_over_a_scalar_is_an_error_with_both_places(tmp_path): ...
def test_a_file_included_two_times_is_read_one_time(tmp_path): ...       # also by "sub/../base.yaml"
def test_a_loop_of_includes_names_the_chain(tmp_path): ...
def test_an_include_that_does_not_exist_names_the_line_of_the_include(tmp_path): ...
def test_a_format_that_is_not_1_is_refused(tmp_path): ...               # the message names `format: 1`
def test_a_file_with_no_header_is_refused(tmp_path): ...
```

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement** the read order (the includes in the order of the list, depth first, then the file), the merge, the origins and the overrides.
- [ ] **Step 4: Run the tests, lint, typecheck. Commit.**

### Task 3: Formulas

**Files:**
- Create: `src/hydrosandbox/craft/formula.py`
- Test: `tests/craft/test_formula.py`

**Interfaces:**
- Produces:
  - `names_of(text: str) -> frozenset[str]`: the names a formula reads (a dotted point name such as `rudder.first.le.x` is one name).
  - `evaluate(text: str, lookup: Callable[[str], float]) -> float`.
  - `solve(values: Mapping[str, float | int | str]) -> dict[str, float]`: all values, in any order; raises `FormulaError(name, message, chain)` (a plain exception of this module; the caller adds the origin) for a loop, a name that does not exist, a result that is not finite, a text that does not parse, a forbidden syntax.
  - `RESERVED: frozenset[str]`: the function names and `pi`.

- [ ] **Step 1: Write the failing tests:**

```python
@pytest.mark.parametrize("text, expected", [
    ("6.057625 / 2 - 0.167312", 6.057625 / 2 - 0.167312),
    ("-(beam_m / 2 - 0.237)", -(6.057625 / 2 - 0.237)),
    ("2 ** 3 + sqrt(16) * abs(-1)", 12.0),
    ("sin(rad(30)) + deg(pi)", math.sin(math.radians(30)) + 180.0),
    ("min(1, 2) + max(3, 4) + atan2(1, 1)", 5.0 + math.atan2(1, 1)),
])
def test_a_formula_gives_the_value_of_python(text, expected):
    assert evaluate(text, {"beam_m": 6.057625}.__getitem__) == pytest.approx(expected, rel=0, abs=1e-15)

def test_values_in_any_order(): ...            # solve({"a": "b + 1", "b": "c * 2", "c": 3}) == {"a": 7.0, "b": 6.0, "c": 3.0}
def test_a_loop_names_its_chain(): ...         # a -> b -> a
def test_a_name_that_does_not_exist(): ...
def test_a_division_by_zero_is_an_error(): ...
@pytest.mark.parametrize("text", ["__import__('os')", "a if b else c", "[1, 2]", "x.y()", "lambda: 1", "'text'", "a == b"])
def test_other_syntax_is_refused(text): ...
def test_a_dotted_name_is_one_name(): ...      # names_of("rudder.first.le.x + beam_m") == {"rudder.first.le.x", "beam_m"}; "rudder.at(0.5).le.z" too
def test_a_value_named_as_a_function_is_refused(): ...   # solve({"sin": 1}) and solve({"pi": 3})
```

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement** with `ast.parse(text, mode="eval")` and a walk over a fixed list of node kinds (`Expression, BinOp, UnaryOp, Constant` (numbers only), `Name, Attribute, Call` on a reserved function or on `at`, `Add, Sub, Mult, Div, Pow, USub, UAdd`). Never `eval` or `compile`.
- [ ] **Step 4: Run the tests, lint, typecheck. Commit.**

### Task 4: The key table, the checks, the schema

**Files:**
- Create: `src/hydrosandbox/craft/keys.py`
- Test: `tests/craft/test_keys.py`

**Interfaces:**
- Consumes: `Description`, `InvalidCraft`, `names_of`, `RESERVED`.
- Produces:
  - `KEYS`: one table for the whole format. Each entry: the key path pattern, the kind (`number`, `text`, `vec3`, `mat3`, `angle`, `map`, `name of <table>`, `path`, `point or vec3`), the unit suffix, the limits, required or not. The top keys are `values, axes, sources, body, servos, shafts, frames, parts, use, mesh`; the keys of each are those of the spec section 9 and, beyond it, the fields of the constructors of the core (`hs.PointMass` and `hs.HeightRadar` are parts of kind `point_mass` and `radar`).
  - `check(description: Description, *, piece: bool = False) -> list[dict[str, Any]]`: all errors of the text, each `{"kind", "message", "file", "line", "column", "path", "nearest"?}`; `[]` when the text is valid. Kinds: `unknown_key`, `missing_key`, `wrong_kind`, `unit` (an angle with no unit, or with both), `unknown_name` (a frame, servo, shaft, source or part that does not exist), `reserved_name`, `formula`.
  - `json_schema() -> dict[str, Any]`: a JSON Schema (draft 2020-12) of a top file, made from `KEYS`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_a_wrong_key_names_the_nearest_key_and_the_line(tmp_path):
    # parts: {rudder: {kind: strut, stations: r.csv, frme: aft_rake}}
    (error,) = check(load_description(top))
    assert (error["kind"], error["nearest"], error["line"]) == ("unknown_key", "frame", 9)

def test_all_errors_of_the_text_in_one_pass(tmp_path): ...     # a wrong key, a missing `kind`, a frame that does not exist: 3 errors
def test_an_angle_needs_exactly_one_unit(tmp_path): ...        # limits_deg and limits_rad together; `limits` alone
def test_a_wrong_kind_is_an_error(tmp_path): ...               # mass_kg: [1, 2]
def test_a_formula_that_does_not_parse_has_its_line(tmp_path): ...
def test_a_value_with_the_name_of_a_part_is_refused(tmp_path): ...
def test_a_piece_may_not_have_use_or_body(tmp_path): ...       # check(..., piece=True)
def test_the_schema_accepts_a_valid_file_and_refuses_a_wrong_key(): ...   # a small validator in the test: the schema's `properties` and `additionalProperties: false` at each map
```

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement.** The nearest key is `difflib.get_close_matches` over the valid keys of that map. No JSON Schema library: the test checks the structure by hand.
- [ ] **Step 4: Run the tests, lint, typecheck. Commit.**

### Task 5: Build a vessel from one file; the reference boat

**Files:**
- Create: `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/geometry.py`, `vessels/reference/reference.yaml`, `vessels/reference/*.stations.csv` (four tables), `tests/craft/test_build.py`, `tests/craft/test_points.py`
- Modify: `src/hydrosandbox/craft/__init__.py`

**Interfaces:**
- Consumes: `load_description`, `check`, `solve`, `evaluate`, `read_table`.
- Produces:
  - `hs.craft.load(path: str | Path) -> Craft`; `Craft(vessel: hs.Vessel[Any], import_report: hs.ImportReport | None, plan: hs.MeshPlan | None, description: dict[str, Any], top: Path)`; `Craft.origin(path: KeyPath) -> Origin`; `Craft.overrides: tuple[Override, ...]`.
  - In `geometry.py`: `sections_of_table(table: Table, values: Mapping[str, float], folder: Path) -> tuple[hs.Section, ...]` (typed stations); `point(parts: Mapping[str, hs.Foil | hs.Strut], name: str) -> NDArray[np.float64]` for `<part>.first|last|at(eta).le|te|qc` and its `.x .y .z`; `upper_side(sections) -> str` (`up`, `down`, `port`, `starboard`: the largest component of `c x m` of the part).
  - The order of the fields of the vessel: the body; the foils, struts and pods in the order of `parts`; the servos; the shafts; the propellers and the other parts in the order of `parts`. (This order gives the identity of the reference boat.)

- [ ] **Step 1: Write `vessels/reference/reference.yaml`** and its tables from `src/hydrosandbox/definition/reference.py`, with the same numbers: the body (70 kg, inertia 20, 35, 35), the servos `flap_port`, `flap_stbd`, `yaw` (`limits_rad: [-0.35, 0.35]`), `rake` (`limits_rad: [-0.26, 0.26]`), time constant 0.05 s; the shaft `motor` (0.1 s, 0 to 100 rev/s); the frames `aft_rake` (at `[-0.83, 0, 0]`, axis y, servo `rake`) and `aft_yaw` (parent `aft_rake`, at `[0, 0, 0]`, axis z, servo `yaw`); `front_foil` as `symmetric: true` with the rows `(0.0, 0.0, 0.45), 0.14` and `(-0.05, 0.40, 0.45), 0.10`, section `naca:4412`, flaps `flap_port` (`eta: [0.0, 0.5]`) and `flap_stbd` (`eta: [0.5, 1.0]`), hinge 0.75; `front_strut` (two rows, z 0 to 0.444, chord 0.10, `naca:0012`); `elevator` as `symmetric: true` on `aft_yaw` (rows y 0 and 0.22, chord 0.08, `naca:0012`); `rudder` on `aft_yaw`; `prop` (shaft `motor`, diameter 0.1, at the origin).
- [ ] **Step 2: Write the failing tests:**

```python
def test_the_reference_boat_of_the_files_is_the_reference_boat():
    craft = hs.craft.load(ROOT / "vessels/reference/reference.yaml")
    assert craft.vessel.id == hs.reference_boat().id
    assert hs.compare(craft.vessel, hs.reference_boat()) == {}        # the form that `hs.compare` gives for no difference

def test_each_object_has_the_line_of_its_key(): ...     # craft.vessel.parts.rudder.declared_at ends with "reference.yaml:<line of rudder>"
def test_a_symmetric_foil_runs_from_port_to_starboard(): ...   # y of the sections: -0.40, 0.0, 0.40
def test_rows_in_the_wrong_order_are_refused_with_the_advice_to_reverse_them(tmp_path): ...   # a foil listed starboard to port, `upper: up` by default
def test_a_strut_has_no_default_upper_side(tmp_path): ...
def test_gyration_gives_the_inertia(tmp_path): ...      # mass 30000, gyration [2.738, 2.925, 2.865] -> diag(m k^2)
def test_twist_deg_and_twist_rad_columns(tmp_path): ...
def test_a_formula_in_a_table_cell(tmp_path): ...       # le_y_m cell "beam_m / 2 - 0.237"
def test_a_decimal_comma_names_the_row_and_the_column(tmp_path): ...
def test_a_point_places_a_frame(tmp_path): ...          # at_m: rudder.first.le
def test_a_coordinate_of_a_point_in_a_formula(tmp_path): ...   # [rudder.first.le.x, y_m, 0.0]
def test_a_part_placed_by_a_point_of_itself_is_a_loop(tmp_path): ...
def test_an_error_of_the_core_names_the_line_of_the_file(tmp_path): ...   # chord_m: -1 in a row -> the core error, data.file and data.row
def test_a_position_in_the_axes_of_a_source(tmp_path): ...   # axes poc_sim {forward: +x, starboard: -y, down: -z, origin_m: [6.495, 0, 1.72875]}; cg_m {in: poc_sim, at_m: [6.495, 0.0, 1.72875]} -> (0, 0, 0); at_m [7.495, 1.0, 0.72875] -> (1, -1, 1)
def test_a_pod_from_a_table(tmp_path): ...               # columns x_m, radius_m -> hs.Pod stations
def test_a_point_mass_and_a_radar(tmp_path): ...         # kinds point_mass and radar with the fields of the constructors
```

- [ ] **Step 3: Run; they fail.**
- [ ] **Step 4: Implement** `load`: `load_description` → `check` (raise `InvalidCraft` if any) → `solve` the values → build in the order: servos and shafts, typed parts with no point, points, frames, the parts and positions that use points, the body, the vessel. A geometry error of the core is raised as it is, with `file`, `line` (and `row`, `column_name` for a table) added to its `data`.
- [ ] **Step 5: Run the tests, lint, typecheck. Commit.**

### Task 6: Placed pieces, the mirror, a variant

**Files:**
- Create: `src/hydrosandbox/craft/place.py`, `tests/craft/test_place.py`, `tests/craft/data/twin/` (a top file `twin.yaml`, a variant `twin_narrow.yaml`, a piece `aft.yaml` with a rudder, an elevator with a flap, a rake joint and a yaw joint, and their tables)
- Modify: `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/keys.py` (the keys of `use`, `mirror_command`)

**Interfaces:**
- Consumes: Task 5.
- Produces: `placed(description: Description, values: Mapping[str, float]) -> PlacedCraft` in `place.py` (the pieces read, checked with `piece=True`, their values merged into the craft, their things renamed and moved); `reflect(sections) -> tuple[hs.Section, ...]` (positions `y -> -y`, the order reversed); `reflected_axis(axis: Vec3, same: bool) -> Vec3` (`(-ax, ay, -az)`, or `(ax, -ay, az)` with `same`).

- [ ] **Step 1: Write the failing tests:**

```python
def test_a_mirrored_piece_gives_two_copies_with_the_side_in_each_name():
    parts = hs.craft.load(TWIN).vessel.parts
    assert {"rudder_stbd", "rudder_port", "elevator_stbd", "elevator_port", "rake_stbd", "rake_port"} <= set(parts._fields)

def test_the_port_copy_is_the_mirror_image():
    # each leading edge of rudder_port is that of rudder_stbd with y -> -y; the upper side of
    # elevator_port is up (`upper_side`), as that of elevator_stbd
def test_a_positive_twist_and_a_positive_flap_keep_their_sense_on_the_port_copy(): ...
    # the twist of each port section equals that of its starboard image; the flap eta range [0.2, 0.8] of the file is [0.2, 0.8] counted from the same physical end
def test_equal_rake_commands_lift_both_noses(): ...     # axis of rake_port joint == (0, 1, 0)
def test_mirror_command_same_keeps_the_rotation_in_body_axes(): ...   # yaw joints: axis (0, 0, 1) on both copies
def test_a_canted_axis_with_same(): ...                 # reflected_axis((0.1, 0.2, 0.9), same=True) == (0.1, -0.2, 0.9)
def test_first_names_the_reflected_station_on_the_port_copy(): ...   # frame at `rudder.first.le` inside the piece: the port pivot is the mirror of the starboard pivot
def test_a_point_inside_a_piece_is_moved_one_time(): ...
def test_body_inside_a_piece_means_the_frame_of_the_placement(): ...
def test_a_name_clash_names_both_places(tmp_path): ...
def test_a_servo_of_the_top_file_in_a_mirrored_piece_is_refused(tmp_path): ...
def test_a_mirrored_piece_must_be_on_the_starboard_side(tmp_path): ...   # at_m y <= 0; and a part that crosses y = 0 of the craft
def test_a_variant_moves_only_what_uses_the_value():
    base, narrow = hs.craft.load(TWIN), hs.craft.load(TWIN_NARROW)       # twin_narrow.yaml: includes twin.yaml, values: {beam_m: 1.0}
    # the y of each aft part moved by (1.0 - beam of twin.yaml) / 2; the front foil did not move; narrow.overrides has one entry
def test_a_variant_can_swap_the_file_of_a_piece(tmp_path): ...
```

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement** by the rules of the spec section 12. `eta` of a flap and the points of a reflected copy are turned for the reversed part (`eta -> 1 - eta`).
- [ ] **Step 4: Run the tests of `tests/craft`, lint, typecheck. Commit.**

### Task 7: The Gomboc cut and the propeller fit move into the core

**Files:**
- Modify: `src/hydrosandbox/importers/gomboc.py`, `vessels/minipoc/define.py`, `tests/importers/test_gomboc.py` (or the test file of the importer that exists), `docs/interface.md` (made again by `scripts/interface_summary.py`)

**Interfaces:**
- Produces (public names of `hydrosandbox.importers.gomboc`, moved from the private code of `vessels/minipoc/define.py` lines 200 to 360: `_Piece`, `_Surface`, `_span`, `_solve_t`, `_cut`, `_Cut`, `_sections`, `_mid_distance`):
  - `GombocPiece(element: GombocElement, origin_m: Vec3, mirror_y: bool = False)`.
  - `GombocSurface(name: str, pieces: tuple[GombocPiece, ...], axis: int, section: GombocSection, incidence_rad: float = 0.0)` with `mirrored(name)`, `range_m()`, `cut(values) -> GombocCut`, `cut_at_t(piece: int, t) -> GombocCut`, `mid_distance(values)`.
  - `GombocCut(le_m, chord_m, twist_rad, lateral)` with `points(xy)`.
  - `read_foil` accepts a file whose `Name` is empty: the name is the stem of the file.
  - `hs.OpenWater.fit(j, kt, kq, *, wake_fraction=0.0) -> tuple[OpenWater, tuple[float, float]]` (a class method in `src/hydrosandbox/definition/parts.py`): the cubic fit that `vessels/minipoc/define.py::_open_water` does today, with the largest residual of `K_T` and of `K_Q` as fractions of the largest value. `define.py` calls it.

- [ ] **Step 1: Write the failing tests:** `test_a_surface_cut_gives_the_leading_edge_chord_and_twist` (on the elevator element of `vessels/minipoc/assets/`, against values typed from the vessel of `define.py` of today), `test_cut_at_t_equals_cut_at_the_span_coordinate_of_that_t`, `test_a_file_with_an_empty_name_takes_the_name_of_the_file` (a copy of a small `.foil` with `"Name": ""` in `tmp_path`), `test_the_fit_of_the_minipoc_curve` (the coefficients of the open-water record of the MiniPOC of today, and residuals below 0.0025 and 0.010).
- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Move the code** and make `define.py` call it. Delete the private copies. `python -m vessels.minipoc.define` must write the same `vessels/minipoc/project/vessel.json` (no change in `git status` of that folder).
- [ ] **Step 4: Run** the importer tests, `tests/vessels`, the boundary test, lint, typecheck; make `docs/interface.md` again. **Commit.**

### Task 8: Gomboc sources in the files; the first table; the import report

**Files:**
- Modify: `src/hydrosandbox/craft/geometry.py`, `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/keys.py`
- Create: `tests/craft/test_gomboc_source.py`, `tests/craft/data/minipoc_elevator/` (`elevator.yaml`, `elevator.stations.csv`; the source is `vessels/minipoc/assets/<the aft foil file>` by a relative path)

**Interfaces:**
- Consumes: `GombocSurface`, `GombocPiece`, `read_foil`, Task 5 and 6.
- Produces: `sections_of_gomboc(source, table, values, folder) -> tuple[tuple[hs.Section, ...], hs.PartDeviation, tuple[int, ...]]` (the sections, the deviation, the rows with a replaced cell); `propose(surface, count: int, spacing: Literal["uniform", "cosine", "shape"]) -> list[float]` (the `t` of the stations); `Craft.import_report` holds one `hs.SourceFile` for each source (path, SHA-256) and one `hs.PartDeviation` for each part with a `from`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_the_elevator_of_the_files_is_the_elevator_of_define_py():
    ours = hs.craft.load(DATA / "minipoc_elevator/elevator.yaml").vessel.parts.elevator_stbd
    theirs = minipoc_vessel().parts.elevator_stbd           # vessels.minipoc.define
    for a, b in zip(ours.sections, theirs.sections, strict=True):
        assert np.allclose(a.le_m, b.le_m, rtol=0, atol=1e-12)
        assert a.chord_m == pytest.approx(b.chord_m, abs=1e-12) and a.twist_rad == pytest.approx(b.twist_rad, abs=1e-12)

def test_a_row_placed_by_t_and_by_at_y_m_gives_the_same_station(tmp_path): ...
def test_a_value_at_two_places_of_the_path_is_an_error(tmp_path): ...
def test_two_elements_in_one_part(tmp_path): ...                # the two front elements of the MiniPOC file; the shared station listed one time
def test_a_replaced_chord_keeps_the_quarter_chord_point(tmp_path): ...
def test_a_replaced_station_is_listed_and_left_out_of_the_distance(tmp_path): ...
def test_the_source_origin_moves_the_part(tmp_path): ...        # axes: {origin_m: [1, 2, 3]}
def test_propose_uniform_cosine_shape(): ...                    # count rows, ends 0 and 1, increasing; cosine closer near the ends than uniform; shape closer where the chord law bends
def test_the_report_has_the_sha_of_each_source(tmp_path): ...
def test_a_propeller_curve_from_a_csv(tmp_path): ...            # curve: the MiniPOC file (columns J, KT, 10KQ): the record of hs.OpenWater.fit; a file with no KQ or 10KQ column is refused
```

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement** by the spec section 10. The `shape` spacing: equal steps of the integral of `1 + |second difference of the chord law and of the path|` along `t` (a call of this plan; say so in the docstring).
- [ ] **Step 4: Run the tests of `tests/craft`, lint, typecheck. Commit.**

### Task 9: STEP sources in the files

**Files:**
- Modify: `src/hydrosandbox/craft/geometry.py`, `src/hydrosandbox/craft/build.py`, `src/hydrosandbox/craft/keys.py`
- Create: `tests/craft/test_step_source.py`, `tests/craft/data/kitefoil_wing/` (`wing.yaml`, `wing.stations.csv`; the source is the STEP file of `vessels/kitefoil/assets/`)

**Interfaces:**
- Consumes: `hs.cad.open_step`, `hs.cad.Binding`, `hs.cad.LiftingBinding`, `hs.cad.PodBinding`, `hs.cad.SolidInfo`, `hs.cad.AxesMap`, `hs.cad.apply`, `hs.cad.deviation`.
- Produces: a part with `from: {source, solid: {bbox_min_m, bbox_max_m, volume_m3, faces}}` and the keys `kind`, `lateral`, `upper`, with a table of one column `station_m`; a pod with `from: {source, solid}` and a table `station_m`. The loader makes one `hs.cad.Binding` for each STEP source (all its parts), calls `apply` one time for a source, and `deviation` for each part.

- [ ] **Step 1: Write the failing tests** (marked `reference_slow` if the cut of one part takes more than 5 s; measure and say it in the report): `test_the_wing_of_the_files_is_the_wing_of_the_binding` (the sections of the front wing equal those of `vessels/kitefoil/project/vessel.json` read by `hs.Project.load`, `atol=1e-9`), `test_a_solid_that_is_not_in_the_file_is_refused_with_the_table_of_solids`, `test_a_step_source_needs_a_unit_and_axes`.
- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement.** Take the solid row, the stations, `lateral` and `upper` of the wing from `vessels/kitefoil/project/cad_binding.json`.
- [ ] **Step 4: Run the tests, the boundary test (OCP stays in `cad/kernel.py`), lint, typecheck. Commit.**

### Task 10: The build folder, the mesh key, the commands

**Files:**
- Modify: `src/hydrosandbox/craft/build.py` (`Craft.write`), `src/hydrosandbox/craft/keys.py` (`mesh`), `src/hydrosandbox/cli.py`, `tests/test_cli.py`
- Create: `tests/craft/test_write.py`

**Interfaces:**
- Produces:
  - `Craft.write() -> Path`: writes `<folder of the top file>/build/<stem of the top file>/` with `vessel.json`, `import_report.json` (when there is one), `merged.yaml` (the merged description, each value with a comment `# <file>:<line>`), and `mesh_plan.json` when the description has `mesh`. With the plan the folder loads with `hs.Project.load`.
  - `Craft.changed_sources() -> tuple[str, ...]`: the sources whose SHA-256 differs from `build/<stem>/import_report.json`.
  - Commands: `hs check <top.yaml>` (JSON: `{"vessel": {...}, "gates": ... | null, "note": "no mesh key: the mesh gates did not run", "changed_sources": [...]}`; exit 0, 1 for a failed gate, 2 for an error); `hs describe <top.yaml> [--merged | --overrides]`; `hs stations <top.yaml> <part> --count N --spacing uniform|cosine|shape` (writes the table named by the part; refuses when the file exists); `hs schema` (prints the JSON Schema). `hs describe`, `hs check` and `hs mesh` take a top file where they take a project folder today: a path that ends with `.yaml` is a top file.

- [ ] **Step 1: Write the failing tests:** `test_write_makes_a_project_folder_with_a_mesh_key` (`hs.Project.load(folder).vessel.id == craft.vessel.id`), `test_write_with_no_mesh_key_has_no_plan_file`, `test_two_top_files_write_two_folders`, `test_merged_yaml_names_the_origin_of_each_value`, `test_changed_sources_after_a_source_file_changes`; in `tests/test_cli.py`: `test_check_of_the_reference_top_file`, `test_check_reports_all_text_errors_as_json` (two errors, each with `file` and `line`), `test_describe_overrides_lists_both_sides`, `test_stations_writes_a_table_and_refuses_to_replace_one`, `test_schema_is_valid_json`, `test_mesh_of_a_top_file_writes_the_paraview_files`.
- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement.** Add `mesh: {dt_s: 0.002, reference_speed_ms: 6.0, speed_range_ms: [4.0, 8.0]}` to `vessels/reference/reference.yaml` if those are the values of the reference plan of today (`hs new-reference`); read them in the code and use the same.
- [ ] **Step 4: Run the default tier (`pixi run pytest -q`), lint, typecheck. Commit.**

### Task 11: The guide, the documents, the results

**Files:**
- Create: `docs/write-a-craft.md`
- Modify: `README.md` (a section "A craft in text files" that points to the guide), `tests/test_readme.py` (the commands and the files of the guide run as a test), `docs/interface.md` (made again), `docs/superpowers/specs/2026-11-28-vessel-file-design.md` (a block "Results (date)" at the end)

- [ ] **Step 1: Write the guide** for a person who writes a craft with a text editor: the folder; the header and includes; values and formulas (the beam example of the spec); a foil by typed stations; the order of the rows and the `upper` key; a symmetric foil; a piece and the mirror, with the two joint rules; a part from a Gomboc file (`hs stations`, then the table); a part from a STEP file (`hs cad solids` gives the row of a solid); a variant; `hs check`, `hs describe --merged`, `hs describe --overrides`; the `mesh` key and the ParaView export; the schema in an editor (`hs schema > craft.schema.json` and the one line `# yaml-language-server: $schema=...`); the limits (no check of dimensions; an override is silent; indentation). Each example is a file of `vessels/reference/` or of `tests/craft/data/`, quoted by a test so that it stays true.
- [ ] **Step 2: The test of the guide** in `tests/test_readme.py`: each fenced command of the guide that starts with `hs ` runs with exit 0; each quoted file equals the file on disk.
- [ ] **Step 3: The results block** in the design file: a table of the tests 1 to 10 of the spec with the test that covers each; what differs from the spec (each ruling of the run in one line); what waits for Denis; the measured time of `hs.craft.load` for the reference boat and for the two source tests.
- [ ] **Step 4: Run the default tier, lint, typecheck. Commit.**
