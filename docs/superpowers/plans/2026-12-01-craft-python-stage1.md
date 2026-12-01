# Craft in Python, stage 1: the shape interface and the typed kind

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A lifting part holds a shape; each reader of a lifting part asks the shape and no reader reads `sections`; each typed craft gives the same arrays and the same loads as before, with a difference of exactly 0.

**Architecture:** A new interface `Shape` and its typed kind `TypedShape` live in `hydrosandbox.definition`. The station rule of today (`mesh/stations.py`) and the span measure of today (`mesh/plan.py`) move into `TypedShape` with no change of an expression. `Foil` and `Strut` keep their `sections` field (so no document and no id changes) and give `part.shape`, made at the first ask. A baseline of digests of arrays, recorded before a reader changes, proves "exactly 0".

**Tech Stack:** Python 3.14, numpy, pixi, pytest, basedpyright, ruff. No change of `studio/`.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 4, 6.1, 6.2, 11, 13, and "Results of stage 0", carry-over for stage 1). Facts with file and line: `/home/denis/claude-scratch/2026-12-01/python-craft/recon-core.md`, sections A and B (the line numbers are of commit f983d25; the code of `mesh/`, `solver/`, `sim/` did not move since).

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree` (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root. No bare `python` or `python3`. In zsh quote globs. `grep` is ugrep: use `command grep -a`.
- Each test command and each script that solves or meshes runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at a time.
- A task runs only the test files that it names. No whole tier (`pixi run pytest -q` with no path, `pixi run test-cad`) in a task. The controller runs the whole tiers one time at the end.
- Do not touch `studio/`. It does not work on this branch until stage 5.
- Do not run `trail`. Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`. No `git stash`.
- Commits: one line, a short subject plus the facts and numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim, no alias. An old function stays only while a caller that a later task moves still calls it.
- Bands are hard: do not loosen a tolerance and do not change an expected number to make a test pass.
- **Exactly 0.** After Task 1, the file `tests/baseline/typed_crafts.json` never changes. A digest that differs is a fault of the change, not of the baseline: find the expression that moved.
- **The same floating-point operations.** Move an expression as it is. Do not change the order of its operations. Do not replace a numpy call by a `math` call or the reverse. A `np.cos`, `np.sin`, `np.arccos`, `np.sum`, `np.linalg.norm` or `np.cross` call must see the same array (all stations at once) as today: an answer for one station reads a row of the stored arrays, it does not compute the value again for one row.
- Lint gate: `pixi run ruff check src tests scripts vessels examples` (ruling R5 of stage 0). Type gate: `pixi run typecheck`, 0 errors.
- No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`.
- Body axes: +x forward, +y starboard, +z down. No new physics: no equation is added or changed in this stage.
- Comments, docstrings and reports: at least 80 % ASD-STE100 Simplified Technical English; short sentences.
- The layer rule of `tests/test_import_boundary.py` holds. `definition` is layer 1: a module of `definition` imports only layer 0 and `definition`.

## Rulings of the plan (the controller made them; the design leaves the form to the builder, section 13)

- **S1.** `Foil` and `Strut` keep the dataclass field `sections`. `part.shape` is not a field: it is made at the first ask and kept on the object. So the document of a part, each id and each saved project stay as they are in stage 1. Stage 2 writes the saved project in its new form and decides the constructor of a part with another kind of shape. Cost if wrong: stage 2 changes the fields of `Foil` and `Strut`, which it does in any case.
- **S2.** The interface is a base class `Shape` in `definition/shape.py`. The kinds of stage 3 (spline, solid) will be in higher layers and will give the same calls.
- **S3.** A typed shape gives `station(eta)` at any `eta`. At the `eta` of a section the answer is the frame of today, bit for bit. Between two sections it is the linear blend of the leading edge, the chord and the twist, with the lateral direction of the segment. No reader of stage 1 asks between two sections.
- **S4.** `airfoil(eta)` of a typed shape is refused between two sections with two different airfoils: the surface there is a blend of points, not one airfoil. The drag tables read `airfoils` (the places and the linear mix of today).
- **S5.** `breaks` and `elements` (design 6.1, 6.4) are not in the interface of stage 1: their first readers come in stage 2 (design section 11).
- **S6.** The design says that the plan of stage 1 measures the time to make each id and each stored result again. With S1 no id changes in stage 1; the measure moves to stage 2.
- **S7.** A geometry error (two sections with one leading edge, a segment along x, a bend above the limit) is raised by the first call that needs the value, as today, with the type, the text and the site of today. Making the part and reading `part.shape` raise none of them.
- **S8 (after the review of Task 2).** `Corner` has the field `lateral_cos`: `gates.normals` needs the cosine of the two lateral directions, and a sum made again for one row is not allowed (Global Constraints).
- **S9 (after the review of Task 2).** `corners` needs the frames; `lattice._kinks` of today does not. So `hard_points` of a part that the station rule refuses raises that refusal (today it gives the points, and the refusal comes at the next call). `hs.mesh` does not change. Cost if wrong: the order of two errors on a part with two faults.

## The interface (binding names; Tasks 2 to 4 use them)

```python
# src/hydrosandbox/definition/shape.py
@dataclass(frozen=True, eq=False)
class Corner:
    eta: float
    where: str                     # the text that names the place in an error: "section 3"
    turn_rad: float                # the turn of the 3-D line through the leading edges
    lateral: NDArray[np.float64]   # (2, 3): the unit lateral direction before and after
    mitre: float                   # sigma of the station rule at the corner
    lateral_cos: float             # the cosine of the two lateral directions, clipped to [-1, 1]

@dataclass(frozen=True, eq=False)
class Station:
    eta: float
    le_m: NDArray[np.float64]      # (3,)
    chord_m: float
    twist_rad: float
    lateral: NDArray[np.float64]   # (3,): m, the normal of the section plane
    chord: NDArray[np.float64]     # (3,): the unit chord direction before the mitre (`c` of today)

class Shape(ABC):
    owner: str                     # "foil 'wing'" or "strut 'mast'": the name in an error
    declared_at: str
    @property length_m -> float                       # the length of the leading-edge line
    @property mean_chord_m -> float
    @property stations -> NDArray[np.float64]         # eta of the own stations, 0.0 first, 1.0 last; read-only
    @property corners -> tuple[Corner, ...]
    @property airfoils -> tuple[tuple[float, Airfoil], ...]   # (eta, airfoil), eta increasing
    def mean_surface(self, eta, x_over_c) -> tuple[NDArray, NDArray]   # nodes (e, x, 3), upper (e, 3)
    def surface(self, eta, s) -> tuple[NDArray, NDArray]               # upper, lower (e, s, 3)
    def chord_line(self, eta, fraction: float) -> NDArray              # (e, 3): the surface at y = 0
    def station(self, eta: float) -> Station
    def airfoil(self, eta: float) -> Airfoil

# src/hydrosandbox/definition/typed_shape.py
class TypedShape(Shape):
    def __init__(self, sections: Sequence[Section], owner: str, declared_at: str) -> None
    sections: tuple[Section, ...]
    @property frames -> StationFrames     # the record of today, moved here with BEND_LIMIT_RAD
def typed_shape(part: LiftingPart) -> TypedShape   # TypeError for a part with another kind of shape

# src/hydrosandbox/definition/parts.py
Foil.shape -> Shape      # functools.cached_property; TypedShape(self.sections, owner, self.declared_at)
Strut.shape -> Shape
```

The typed kind, what each call is today:

| Call | Today |
|---|---|
| `length_m` | `float(np.sum(segment_lengths_m(part)))` |
| `mean_chord_m` | `mean_chord_m(part)` |
| `stations` | `station_eta(part)` |
| `corners` | one record for each inner section k where `turn_rad != 0.0`, or `mitre != 1.0`, or the two lateral directions differ in one bit. `turn_rad` is the value `np.arccos(cosines)[k - 1]` of `lattice._kinks`; `lateral` is `frames.lateral[k - 1 : k + 1]`; `mitre` is `frames.sigma[k]`; `lateral_cos` is the value `cosines[k - 1]` of `gates.normals` (`np.clip(np.sum(lateral[1:] * lateral[:-1], axis=1), -1.0, 1.0)`, computed one time on all rows); `where` is `f"section {k}"` |
| `airfoils` | `(station_eta[k], sections[k].airfoil)` for each section |
| `mean_surface`, `surface` | `mean_surface(part, ...)`, `surface_loops(part, ...)` |
| `chord_line(eta, f)` | at the `eta` of a section: the row of `station_points(part, f)`; between two sections: the blend `(1 - t) P_k + t P_{k+1}` of these rows |
| `station(eta)` | at a section k: `frames.edge[k]`, `frames.chord_m[k]`, `frames.twist_rad[k]`, `frames.m[k]`, `frames.c()[k]` (ruling S3 between two) |
| `airfoil(eta)` | at a section: its airfoil (ruling S4 between two) |

"At the `eta` of a section" means `eta == stations[k]` exactly: a reader passes `shape.stations[k]`, `0.0` or `1.0`.

## Review Focus

1. A part that the station rule refuses (one leading edge two times, a segment along x, a bend above 135 degrees): the error type, the text, the site and the moment (the first call that needs the value, not the making of the part) stay. Test in Task 2.
2. A part with a bend, a sweep, a twist, a taper and two airfoils (the mitre and the shear are not 1 and 0): each array stays. It is the craft `hard_part` of the baseline (Task 1).
3. An `eta` exactly at a section and at the two ends (`t` is 0 or 1): `chord_line` and `station` give the row of today, bit for bit. Test in Task 2.
4. A part after `shape` was asked: `part == dataclasses.replace(part)`, the identity of its document and a pickle round trip stay as before the ask. Test in Task 2.
5. A reader that reads the sections by another way (`getattr`, a walk of the fields, `typed_shape(part).sections`) in `mesh/`, `solver/`, `sim/`, `export/`, `describe.py`: the guard test of Task 4 and the review.

---

### Task 1: The baseline of the typed crafts

**Files:**
- Create: `tests/baseline/__init__.py`, `tests/baseline/crafts.py`, `tests/baseline/record.py`, `tests/baseline/typed_crafts.json`, `tests/baseline/test_typed_crafts.py`
- Modify: `tests/oracle.py` (only if the check of step 6 says so)

**Interfaces:**
- Produces: `tests.baseline.crafts.crafts() -> dict[str, Callable[[], tuple[hs.Vessel[Any], hs.MeshPlan]]]`; `tests.baseline.record.arrays(name: str) -> dict[str, NDArray]` (key = a path such as `mesh/lattice/front_foil/nodes`); `tests.baseline.record.digest(array) -> str`; `tests.baseline.record.shape_arrays(part) -> dict[str, NDArray]` (the one block that calls the functions of `mesh/stations.py` and `mesh/plan.py` directly; Task 4 moves it to the shape). Command: `pixi run python -m tests.baseline.record --write` writes the JSON, `--npz DIR` also writes one `.npz` of the arrays for each craft.

This task changes no file of `src/`. It records what the tree of commit e12ed36 computes.

- [ ] **Step 1: `tests/baseline/crafts.py`.** The crafts, each with its mesh plan: `reference_boat` (`hs.reference_boat()` with `hs.MeshPlan.for_vessel`), `small_reference_boat`, `user_boat`, `tee` (one gap) and `tip_plates` of `tests/helpers.py`, `two_masses` and `twin_elevators` of `tests/built_crafts.py`, `saved_minipoc` (the saved project), `saved_kitefoil` (`vessels/kitefoil/project`), `defined_minipoc` (`vessels.minipoc.define.minipoc()` with its `mesh_plan`), `rectangular` and `elliptic` of `hydrosandbox.validation.wings` (one small size each, the size of an existing default test), and `hard_part`: a new craft with one foil of 5 sections that has a bend of 40 degrees at section 2, a sweep, a twist that differs at each section (not 0 at the bend), a taper and two different airfoils, and one strut that ends on an inner section of the foil. Use the helper of the existing tests where one makes the craft and the plan; read how the tests call it.
- [ ] **Step 2: `tests/baseline/record.py`, `arrays(name)`.** For each craft:
  - for each lifting part, `shape_arrays(part)`: `station_eta`, `mean_chord_m`, the sum of `segment_lengths_m`, each array of `station_frames` (8 arrays) with `c()` and `u()`, `mean_surface` (nodes and upper) and `surface_loops` (upper and lower) at `eta = np.union1d(np.linspace(0, 1, 17), station_eta(part))` with `x = np.linspace(0, 1, 9)` and `s = 0.5 * (1 - np.cos(np.linspace(0, np.pi, 21)))`, `station_points` for 0.0, 0.25 and 1.0, and `hard_points` of the lattice module with the junction `eta` of the mesh;
  - the mesh `hs.mesh(vessel, plan)`: each numpy array and each number of each lattice, each loft and each junction record, and the value of each gate result (walk the dataclass fields; a field that is not an array, a number, a text, a tuple of these or a dataclass of these is an error of the recorder, not a silent skip);
  - `hs.export.points(vessel)`;
  - the solver layout of the mesh: each array of it;
  - with section tables (`saved_minipoc` and `saved_kitefoil`, the tables of `tests/data/tables` as the viscous tests load them): `strip_table` and `strip_mix` of `strip_tables`, and each number and array of `appendages`;
  - the captive loads: one `captive_solve` (`hydrosandbox.sim.simulator`, the reference engine, `hs.Config(dt_s=0.005)`) at `nu = (6.0, 0.3, 0.2, 0.02, 0.03, 0.04)` with no joint angle: the wrench of each part and each array of the result. For the two crafts with tables also one solve with the tables.
- [ ] **Step 3: the digest.** `digest(array)` = SHA-256 of `dtype.str`, the shape and `tobytes()` of the C-contiguous array. A text or a number is stored as it is (`repr` for a float).
- [ ] **Step 4: reproducible?** Run `--write` two times, in two processes, each under the memory cap. Compare the two JSON files. If a key differs between two runs of the same tree, do not commit: report the keys and stop (the controller rules).
- [ ] **Step 5: `tests/baseline/test_typed_crafts.py`.** One test for each craft (`pytest.mark.parametrize` on the names): `arrays(name)` gives the digests of the JSON, key for key; a key more or a key less fails; the failure text lists up to 10 keys that differ. Mark `saved_kitefoil`, `saved_minipoc`, `defined_minipoc` and `reference_boat` with the slow mark that the default tier leaves out only if one of them takes more than 60 s; give the time of each craft in the report.
- [ ] **Step 6: the key of the stored results.** Check with `command grep -arn "built_crafts\|minipoc_reference" tests` whether a function under `@oracle.stored` (or a helper that it calls) reads `tests/built_crafts.py` or `tests/minipoc_reference.py`. If yes, add the file to `KEY_PATHS` of `tests/oracle.py`. Say in the report what you found.
- [ ] **Step 7: write the arrays to the SSD.** `systemd-run ... pixi run python -m tests.baseline.record --write --npz /home/denis/claude-scratch/2026-12-01/python-craft/baseline-e12ed36`.
- [ ] **Step 8: run** `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 pixi run pytest -q tests/baseline` (all pass), `pixi run ruff check tests/baseline`, `pixi run typecheck`.
- [ ] **Step 9: commit** the five files (and `tests/oracle.py` if changed).

### Task 2: `Shape`, `TypedShape`, `part.shape`

**Files:**
- Create: `src/hydrosandbox/definition/shape.py`, `src/hydrosandbox/definition/typed_shape.py`, `tests/definition/test_typed_shape.py`
- Modify: `src/hydrosandbox/definition/parts.py` (`Foil.shape`, `Strut.shape`), `src/hydrosandbox/__init__.py` (`hs.Shape`, `hs.TypedShape` in the public list, with the doc tests that check the public list)

**Interfaces:**
- Consumes: `tests.baseline.crafts.crafts()` (the parts to compare on).
- Produces: the block "The interface" above, complete.

In this task the functions of `mesh/stations.py` and `mesh/plan.py` stay and no reader changes: they are the reference that the new tests compare to. `TypedShape` holds its own copy of the rule for this task only; Task 4 deletes the old one. Copy each expression as it is (Global Constraints, "The same floating-point operations").

- [ ] **Step 1: write the failing tests** in `tests/definition/test_typed_shape.py`. For each lifting part of each craft of `crafts()` but the two saved crafts (they are slow to load; `defined_minipoc` covers the MiniPOC), with `np.array_equal` (no tolerance):
  - `shape.stations` is `station_eta(part)`; `shape.length_m == float(np.sum(segment_lengths_m(part)))`; `shape.mean_chord_m == mean_chord_m(part)`;
  - `typed_shape(part).frames`: each of the 8 arrays, `c()` and `u()` equal those of `station_frames(part)`;
  - `shape.mean_surface(eta, x)` and `shape.surface(eta, s)` equal `mean_surface` and `surface_loops` at the `eta`, `x`, `s` of the recorder of Task 1;
  - `shape.chord_line(shape.stations, f)` equals `station_points(part, f)` for 0.0, 0.25, 1.0;
  - `shape.station(shape.stations[k])` for each k: `le_m`, `chord_m`, `twist_rad`, `lateral`, `chord` equal the rows of `station_frames(part)`; also for `0.0` and `1.0` given as literals;
  - `[c.eta for c in shape.corners if c.turn_rad > KINK_RAD]` equals `lattice._kinks(part)`; the rule of `loft._holds_bends` and of `gates.normals` computed from the corners (as the table says) marks the same stations as the code of today;
  - `shape.airfoils` is `tuple(zip(station_eta, airfoils of the sections))`; `shape.airfoil(1.0) is part.sections[-1].airfoil`.
  And, on parts made in the test:
  - Review Focus 1: three parts (one leading edge two times; a segment along x; a bend of 150 degrees): making the part and reading `part.shape` raise nothing; `shape.stations` (first), `typed_shape(part).frames` (second and third) raise the error of today: same type, same text, same `data` as `station_eta(part)` and `station_frames(part)` raise;
  - `mean_surface` with an `eta` of 1.2 raises the error of today with the same text and the site of the test line;
  - S3: on a straight part with two sections, no twist, chords 0.2 and 0.1: `station(0.5)` has the middle leading edge, chord 0.15 within 1e-15, the lateral direction of the segment;
  - S4: `airfoil(0.5)` between two different airfoils is refused, the text names the part and the two sections; between two equal airfoils it gives that airfoil;
  - Review Focus 4: after `part.shape` was asked, `part == dataclasses.replace(part)`, `hs.identity(hs.to_document(part))` is the value from before the ask (use the names that `project/document.py` exports), and `pickle.loads(pickle.dumps(part)) == part`;
  - `typed_shape` of an object that is not a `Foil` or `Strut` raises `TypeError`.
- [ ] **Step 2: run** `pixi run pytest -q tests/definition/test_typed_shape.py`: it fails on the import.
- [ ] **Step 3: `definition/shape.py`**: `Corner`, `Station`, `Shape` as in the block. `Shape` holds the check of today for `eta`, `x_over_c` and `s` (`_fractions`, same text). Its docstring gives the meaning of each call for any kind (design 6.1) and says which calls stage 2 adds (S5).
- [ ] **Step 4: `definition/typed_shape.py`**: `StationFrames`, `BEND_LIMIT_RAD`, `TypedShape`, `typed_shape`. Each costly value (the lengths, the frames) is computed at its first ask and kept. The module docstring is the docstring of `mesh/stations.py` (the station rule), moved here in Task 4; in this task write one line that points to it.
- [ ] **Step 5: `Foil.shape`, `Strut.shape`** as `functools.cached_property`; the `owner` is `owner_text("foil" | "strut", name)`. Check that the cached value is not in `repr`, `==`, the document or the hash.
- [ ] **Step 6: run** `systemd-run ... pixi run pytest -q tests/definition/test_typed_shape.py tests/definition/test_parts.py tests/test_import_boundary.py tests/project/test_document.py` (all pass), the lint gate, `pixi run typecheck`.
- [ ] **Step 7: commit.**

### Task 3: The mesh asks the shape

**Files:**
- Modify: `src/hydrosandbox/mesh/plan.py` (`MeshPlan.for_vessel` and each caller of the span functions in it), `mesh/lattice.py`, `mesh/loft.py`, `mesh/mesh.py`, `mesh/junctions.py`, `mesh/gates.py`, `mesh/position.py`
- Test: `tests/mesh/test_lattice.py`, `test_loft.py`, `test_gates.py`, `test_junctions.py`, `test_position.py`, `test_plan.py` (only the lines that call a function whose signature this task changes)

**Interfaces:**
- Consumes: the block "The interface".
- Produces: no module of `mesh/` but `stations.py` and the three span functions of `plan.py` reads `part.sections` or calls `station_frames`, `mean_surface`, `surface_loops`, `station_points`, `segment_lengths_m`, `station_eta`, `mean_chord_m`. The public calls of `mesh/` (`mesh`, `lattice`, `loft`, `hard_points`, the gates, `junction_stations`, `junction_ends`) keep their names and signatures.

- [ ] **Step 1: move each reader** by the table of "The interface". Facts: recon-core section A, the tables of `mesh/plan.py` to `mesh/position.py`. The limits stay in the readers: `KINK_RAD` in `lattice.py` (`corner.turn_rad > KINK_RAD`), `_STRAIGHT` in `loft.py` (`abs(corner.mitre - 1.0) > _STRAIGHT or np.max(np.abs(corner.lateral[1] - corner.lateral[0])) > _STRAIGHT`), `_SAME_DIRECTION` in `gates.py` (`corner.lateral_cos < 1.0 - _SAME_DIRECTION`; the angle of the message is `math.acos(corner.lateral_cos)`, as today). An error text that says `section {k}` uses `corner.where`. `junctions.py` reads the chord of a station as `shape.station(shape.stations[k]).chord_m`. `position.py` keeps `identity(to_document(part))`: it reads the document, not the sections.
- [ ] **Step 2: no test changes its expected value.** Change a test line only where it calls a private function whose arguments changed. List each changed test line in the report.
- [ ] **Step 3: run** `systemd-run ... pixi run pytest -q tests/mesh tests/baseline tests/definition/test_typed_shape.py` (all pass; the baseline JSON is not changed), the lint gate, `pixi run typecheck`.
- [ ] **Step 4: commit.**

### Task 4: The other readers ask the shape; the old functions go

**Files:**
- Modify: `src/hydrosandbox/solver/drag_tables.py`, `sim/appendages.py`, `export/points.py`, `describe.py`, `cad/binding.py`, `importers/gomboc.py`, `validation/wings.py`, `mesh/plan.py` (delete `segment_lengths_m`, `station_eta`, `mean_chord_m`; `part_owner` goes if no caller is left), `src/hydrosandbox/__init__.py` and `mesh/__init__.py` (the exports), `scripts/make_section_tables.py`, `scripts/validate_stage2a.py`, `vessels/minipoc/define.py`, `vessels/kitefoil/define.py`, `tests/baseline/record.py` (`shape_arrays` only), each test file that calls a deleted function, each document under `docs/` (but `docs/superpowers/`) and `README.md` that names a deleted function
- Delete: `src/hydrosandbox/mesh/stations.py`
- Move: `tests/mesh/test_stations.py` and `tests/mesh/test_station_points.py` to `tests/definition/test_station_rule.py` and `tests/definition/test_chord_line.py`, on the shape
- Create: `tests/definition/test_no_section_reader.py`

**Interfaces:**
- Consumes: the block "The interface".
- Produces: `mesh/stations.py`, `segment_lengths_m`, `station_eta`, `mean_chord_m`, `station_frames`, `mean_surface`, `surface_loops`, `station_points` exist nowhere (`command grep -arn` over `src tests scripts vessels examples docs README.md` finds no call; `docs/superpowers/` is history and stays). `CHORD_POINTS` moves to `definition/shape.py`.

- [ ] **Step 1: the guard test first** (`tests/definition/test_no_section_reader.py`): walk the syntax tree of each file of `src/hydrosandbox`; an attribute read `.sections` is allowed only in `definition/parts.py` and `definition/typed_shape.py`; a call of `typed_shape(` is allowed only in `definition/`, `cad/binding.py` and `importers/gomboc.py` (they make typed parts). The failure lists `file:line`. Run it: it fails with the list of the readers of this task.
- [ ] **Step 2: move each reader** by the table. `drag_tables.py`: `_table_for` takes the airfoil from `shape.airfoils[k][1]` and `strip_tables` the places from `shape.airfoils` (the mix of today, same expression). `appendages.py`: `shape.station(0.0 or 1.0)` and `shape.airfoil(...)`; the mid-chord point keeps its expression (`le_m + 0.5 * chord_m * chord`). `export/points.py`: `chord_line` at the two ends. `cad/binding.py`: `_frames` makes a `TypedShape` from its sections and reads `frames`; `deviation` asks the shape. `importers/gomboc.py` `surface_deviation` asks `shape.stations` and `shape.station(...)`. The two `define.py` files and the two scripts may read `part.sections` (a typed part is theirs); they must not call a deleted function.
- [ ] **Step 3: the tests of the station rule** move to `tests/definition/` and call the shape (`typed_shape(part).frames`, `part.shape.mean_surface`, ...). No expected value changes. The comparison tests of Task 2 that call the old functions are deleted from `tests/definition/test_typed_shape.py`; the tests of Review Focus 1, 3 and 4, S3, S4 and `typed_shape` stay, with the expected error written out (type, text pattern, `data`), not read from the old function. The module docstring of `mesh/stations.py` (the station rule) becomes the module docstring of `definition/typed_shape.py`.
- [ ] **Step 4: `tests/baseline/record.py`**: `shape_arrays` asks the shape and gives the same keys. No other line of `tests/baseline/` changes.
- [ ] **Step 5: run** `systemd-run ... pixi run pytest -q tests/definition tests/baseline tests/mesh tests/export tests/test_describe.py tests/sim/test_appendages.py tests/sim/test_viscous_build.py tests/sim/test_viscous_results.py tests/solver/test_test_tables.py tests/validation/test_wings.py tests/importers tests/cad/test_binding.py tests/vessels/test_minipoc.py tests/test_import_boundary.py tests/test_readme.py` (all pass; the baseline JSON is not changed; `git diff --stat <commit of Task 1> -- tests/baseline/typed_crafts.json` is empty), then `command grep -arn` for the seven deleted names (no call), the lint gate, `pixi run typecheck`.
- [ ] **Step 6: commit.**

## After the tasks (the controller)

- The whole core tier one time on the final tree (`pixi run pytest -q`), and `pixi run test-cad` one time (the CAD binding is a reader), each under the memory cap.
- The final review of the whole stage, one fix wave, a scoped re-review.
- The block "Results of stage 1" in the design.
