# Craft in Python, stage 4: kept results, status, parameters, sensitivities, the commands

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** A mesh, a trim, a linear model and the result of a prescribed case are kept under keys
that hold all their inputs, so that a change of one layer makes again only what reads it, and the
test of K0 shows that a warm run and a cold run give the same bits.

**Architecture:** Thirteen tasks. 1: the store. 2: the kept mesh and the harness of K0 (the
gate; each later kept kind joins it). 3 to 5: the trim, the linear model, the case result.
6: the params file. 7 to 11: the commands, `hs.status`, `hs.sensitivity`. 12: carry-over.
13: close.

**Tech Stack:** Python 3.14, numpy, Warp, pixi, pytest, basedpyright, ruff. No change of
`studio/`.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 3, 6.6, 6.7,
7.1, 7.4, 7.5, 8, 11, 12, 13, 14; the block "Results of stage 3"). Facts with file and line, and
measures: `/home/denis/claude-scratch/2026-12-01/python-craft/stage4-inventory.md` ("the
inventory", made at commit c6dc007; sections 0 and A to K; read the sections that your task
names).

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree`
  (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root. No bare `python` or `python3`, also not for a
  small text edit or a JSON check. In zsh quote globs. `grep` is ugrep: use `command grep -a`.
- Each test command and each script that solves, meshes or cuts runs under
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at
  a time. One GPU, shared: read `memory.free` of `nvidia-smi` first and leave 1 GB free. Do not
  edit a file of `src/` while a test run goes (a test compares the hash of the source).
- Large files (probes, stores, outputs) go in `~/claude-scratch/2026-12-04/stage4-taskN/`
  (N = your task), never in `/tmp`.
- A task runs only the test files that cover its change, one time on its final tree; while it
  works it runs the fast baseline check and single test files. No whole tier in a task. The
  controller runs the whole tiers one time at the end.
- Do not touch `studio/`. Do not run `trail`. Do not stage `.trail/` or `.superpowers/`. Stage
  files by path, never `git add -A` or `-a`. No `git stash`. No amend.
- Commits: one line, a short subject plus the facts and numbers that matter, no co-author line.
- No shim: a changed surface goes with all its callers in the same commit. No alias.
- Bands are hard: do not loosen a tolerance and do not change an expected number to make a test
  pass. A test whose expected value changes by a ruling of this plan is changed with the reason,
  the old and the new value in the report.
- **No new physics.** Every equation traces to a paper of the corpus. Stage 4 adds none: a kept
  result is the result of the code of today, read back.
- **The baseline** (`tests/baseline/typed_crafts.json`, 13095 keys over 16 crafts; tool
  `pixi run python -m tests.baseline.record`: `--dry-run`, `--add`, `--update PREFIX...` under the
  free families `ids` and `describe` only; `--remove CRAFT PREFIX... --ruling TEXT`). No frozen key
  changes. New keys only by `--add`. A removal only by `--remove` with a ruling of this plan (none
  is planned). Fast check: `pixi run pytest -q tests/baseline` (about 90 s, uses the GPU; the
  `sim/warp/*` keys hold on this GPU, driver and Warp version). Slow check:
  `pixi run pytest -q -m "reference_slow or cad_slow" tests/baseline` (about 15 minutes), one time
  on the final tree of a task that changes a reader of a craft, the mesh or a solve.
- **The gate of stage 4: the test of K0** (design 6.7). `tests/sim/test_k0.py` with the helpers of
  `tests/k0.py` (Task 2). For each edit of its list, a run with warm kept results gives the same
  result as a run with no store, with a difference of exactly 0 (the digests of Task 2), and the
  counts of what was made again are those of the table of Task 2. A task that keeps a kind adds
  it to the harness. A failure of the gate stops the task: report it, do not tune it.
- Lint gate: `pixi run ruff check src tests scripts vessels examples`. Type gate:
  `pixi run typecheck`, 0 errors. No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`.
  No NeuralFoil import outside the `tables` environment (`tests/test_import_boundary.py`).
- Body axes inside the package: +x forward, +y starboard, +z down. Comments, docstrings and
  reports: at least 80 % ASD-STE100 Simplified Technical English; short sentences. The unit is in
  each keyword. The layer rule of `tests/test_import_boundary.py` holds (`LAYERS`); a new module
  goes in an existing component.

## Review Focus

1. **An old result shown as new** (the anti-goal): the test of K0 (Tasks 2, 4, 5, 6), `hs.status`
   after each edit (Task 8), the code id `"no-source"` (Task 1), a params file that appears
   beside a craft file (Task 6).
2. **A kept result read by another engine or another GPU**: Task 3 (engine), Task 4 (platform,
   Y17), Task 8 (`platform` in status).
3. **A key that misses an input** (the guess, a field of `hs.Solve`, a case below the 9th digit,
   the device): Tasks 3, 4, 5.
4. **A params file that is wrong** (a set name, a range, an unknown name, broken JSON): Task 6.
5. **Two processes that use one store at one time**: Tasks 1 and 4.

## Rulings of the plan (the controller made Y1 to Y20; Denis ruled on none)

Where the inventory (section K) says "Owner", the ruling takes the option that is cheapest to
reverse and says so. Y17 to Y20 came from the planner; the controller read them against
the design and took them as written.

- **Y1 (K.1). `hs.status` reads an index of records.** Each kept result of the new kinds (a mesh,
  a trim, a linear model, a case result) keeps, beside its arrays, an entry: its `made_by`, the
  name of the craft, a short label of its problem and the time it was made. A time is in no key.
  `store.records(kind)` lists the entries of a kind. `hs.status(craft, solve, *, store)` gives,
  for each entry whose craft name is the name of this craft: current, or out of date with the
  names that differ; for each label only the newest entry, with the count of older ones. The
  index is the set of record files (a scan of `<folder>/<kind>/*.json`), not a shared file: rule
  K0 holds by its letter. Why: design 6.7 asks "out of date with the layer that changed", and a
  key that holds all inputs cannot say which input changed. Cost if wrong: one listing function
  and the entry fields.
- **Y2 (K.2). The `made_by` of a trim holds no `simulator` id.** It holds the layer ids of
  `TRIM_LAYERS`, the three solve ids (the viscous id after the kept tables are read), the engine,
  the platform (Y17) and the code id. `_check_own` compares these ids. A state and a command also
  hold the actuation id, so `advance` still refuses a state or a command after an edit of a time
  constant. Why: design 6.7 leaves actuation out of the trim key; an edit of a time constant
  keeps a trim. The baseline records no `made_by`: no frozen key moves. Cost if wrong: one id in
  `made_by` and the check.
- **Y3 (K.3). A kept trim holds its solution, its loads and the settled flow state as host
  arrays**, on both engines. A trim read from the store gets a new state in the simulator that
  asks. Test: a linear model made from a trim that was read back equals, bit for bit, the linear
  model made from the trim before it was kept (one process and a second process, each engine).
  The task measures this first with a probe. If a restored state does not give the same bits,
  the task stops and reports the numbers (no tuning, no tolerance). Why: design 6.7, "so that a
  linear model can start from it". Cost if wrong: a new march at each read (2.3 s on Warp).
- **Y4 (K.4). The keys use the layer ids as they are (9 significant digits).** This is a stated
  limit of rule K0 in the docstrings and the README. `hs.sensitivity` refuses a step that moves no
  layer id or solve id. The identity of documents does not change (frozen `ids/*` keys). Why: a
  second hash at full precision changes each id or each key; the owner has not asked for it. Cost
  if wrong: a second hash later; the kept results of before are then made again.
- **Y5 (K.5). The point that the captive wake follows is not a stage 4 item.** A load case of the
  design is a named set of parameter values, with no motion and no point. Nothing of the captive
  wake changes. It stays open for the owner. Cost if wrong: none now.
- **Y6 (K.6). A trim problem is a plain, frozen record: `hs.TrimCase`.** It holds what
  `sim.trim_problem(motion=, ties=)` and `TrimProblem.solve(pins, guess=)` take: the motion, the
  ties, the pins and the guess, as handles. The calls of today do not change; `solve` records the
  case of its call in `Trim.case`. A key holds `TrimCase.document()`. `hs.sensitivity(path, of,
  to, *, trim, store, device)` takes a `TrimCase` and calls the two calls of today with it. No
  third function in a craft file. Why: the record is what a key and a sensitivity need, and more
  than 15 test files call `trim_problem` and `solve`. Cost if wrong: one record class.
- **Y7 (K.7). Each command that takes a craft takes a path**: a path that ends with `.py` is a
  craft file (`hs.load`), a folder is a saved project. `describe`, `check`, `mesh` get the craft
  file. `references`, `distance`, `pose`, `export rhino` come back (ruling Z2 of stage 0), with the
  tests of `tests/test_cli.py` at 6f546ba as the list of what they did. `pose --set NAME=VALUE`
  names a command (`<thing>_cmd`) or a joint or a flap. `export rhino --reference NAME` names a
  reference of the craft for the axes and the unit. `hs status <path> --kept FOLDER` is new. `hs
  project types` is not built. The command that writes a saved project is not built (decision 1 of
  stage 3 waits); `vessels/projects.py` stays. Why: the rule of the YAML top file of before; one
  path argument for the two forms. Cost if wrong: the parser of one command.
- **Y8 (K.8; X28 stays). The default of `--kept` is memory only.** No command writes into the tree
  by default: `export rhino` takes `--out` always. `hs status` with no `--kept` says that there is
  no store. Why: X28; a read command must not write into the tree. Cost if wrong: a default text
  in the parser.
- **Y9 (K.10). The memory of a `Store` holds at most 16 keys of each new kind** (a mesh, a trim, a
  linear model, a case result), the least recently used first out. The kinds of before keep their
  rule (no bound). Why: one kitefoil part needs 54 cut keys, so a bound of 16 cuts makes a build
  cut again. A stated deviation of design 6.7. Cost if wrong: one constant and one rule.
- **Y10 (K.12). The key of a kept linear model is the key of its trim**, not the actuation id: the
  model reads no actuator law. An amendment of the row of design 6.7; open for the owner. Cost if
  wrong: one id more in a key.
- **Y11 (K.11, T20). The linear model keeps its input names of today.** No frozen
  `sim/warp/linear/inputs/*` key moves. Why: `sim` is a frozen family. T20 stays open for the
  owner. Cost if wrong: the names of one record.
- **Y12 (K.13). The params file `<stem>.params.json`** beside the craft file:
  `{"use": "<set name>" or null, "sets": {"<set name>": {"<parameter>": <number>, ...}, ...}}`.
  `hs.load(path)` takes the set in use when the file exists (`null`: the written values);
  `params="<set name>"` takes a set by name; a mapping gives values; an empty mapping gives the
  written values and reads no file. A value from outside that is outside `low..high` is refused
  with the parameter, the value and the range. A set or a mapping that names a parameter that the
  file does not ask is refused with the names that exist. A parameter that a set does not name
  takes its written value. `hs.Loaded` gives the path of the craft file and the name of the set
  (None with none). The package has a reader and a writer of the file (stage 5: the studio writes
  this one file). Cost if wrong: the form of one small JSON file.
- **Y13 (K.14). A kept mesh is in memory only** (0.23 s to make; the cuts of a solid are on disk
  already). Its key: the shape id, the mesh id of the solve, the code id. "A change of a mass makes
  no new mesh" is tested by a count of mesh builds. No disk form of a mesh: a stated deviation of
  the row "memory, disk". Why: a `Mesh` does not pickle and costs little. Cost if wrong: a disk
  form later.
- **Y14. The result of a prescribed case is kept on disk; a captive result is not** (0.003 s).
  Its key: the layer ids of `RESULT_LAYERS`, the three solve ids, the case document at full
  precision, the engine, the platform and the code id. The kept form is arrays and a JSON record,
  not a pickle: the store reads with `allow_pickle=False` by design (store.py:202). Cost if wrong:
  one more kind.
- **Y15 (decision 5 of stage 3, the form). `hs.reflected(part, *, name, plane_y_m=0.0)`**: the
  mirror plane is y = `plane_y_m` of the craft file. The README says that the plane must be the
  plane of symmetry of the craft and gives the kitefoil (0.088 m). The guard on the starboard axis
  stays. Why: y = 0 of the kitefoil file is 0.088 m off its centre plane. Cost if wrong: one
  keyword.
- **Y16. A result made with the code id `"no-source"` is never kept and never read as current.**
  Why: that id does not name the code (`_version.py:18-22`). Cost if wrong: none.
- **Y17. The platform is in each key and `made_by` of a trim, a
  linear model and a case result**: for Warp the Warp version, the GPU name and the driver
  release (`nvidia-smi`); for the reference engine the numpy version. Why: the Warp bits
  depend on them (the `WARP_RECORD` of the baseline) and the code id does not hold them, so a
  store kept across a Warp update would show an old result as new. Design 6.6: "the name of
  the device is recorded in a result; it is not in an id" (a key is not an id). Cost if wrong:
  one text in a key.
- **Y18. The simulator keeps the store of its build** (`hs.build(..., store=)`). A
  trim, a linear model and a prescribed result are kept there; a simulator with no store keeps
  nothing. No method gets its own `store=`. Why: the build already takes the store of the kept
  tables. Cost if wrong: a keyword on three methods.
- **Y19. A trim of another simulator with the same ids is adopted**: the simulator makes
  it again on its own problem, with the flow state moved through host arrays (the code of Y3). So
  `sim_b.state(trim_a)` after an edit of a time constant gives a state of `sim_b`. Why: else
  the state reads the actuators of `sim_a` (`make_state` takes the craft of the trim's problem).
  Cost if wrong: one method.
- **Y20. The K0 harness leaves out the kitefoil**: a cut near a seam can depend on the
  cuts made before it in one session (`tests/baseline/crafts.py:139-142`), so a warm run and a
  cold run can differ for a reason that is not a key. It uses a small typed craft and the MiniPOC
  craft file. Cost if wrong: the solid kind has no K0 test in this stage.

## The names (binding; each task builds its part)

```python
# Task 1  (store.py, hydrosandbox/__init__.py, definition/shape.py, cad/solid_file.py)
hs.Store                                            # the class hs.store.Store (I.7)
hs.Sampling                                         # definition/shape.py Sampling (I.7)
hs.store.ON_DISK = ("reference", "reference_distance", "drag_table", "solid_read", "solid_cut",
                    "solid_blend", "trim", "linear_model", "case_result")
hs.store.NEW_KINDS = ("mesh", "trim", "linear_model", "case_result")
hs.store.MEMORY_KEYS = 16                           # per kind of NEW_KINDS, least recently used out
hs.store.Entry(kind, key, craft, label, made_by, made_at)   # frozen; made_at UTC "YYYY-MM-DDTHH:MM:SSZ"
Store.put(kind, key, arrays, record, *, craft=None, label=None, made_by=None) -> Kept
Store.get(kind, key) -> Kept | None                 # Kept.entry: Entry | None (new attribute)
Store.hold(kind, key, value, *, craft, label, made_by) -> None   # memory only: an object (a mesh)
Store.held(kind, key) -> object | None
Store.records(kind) -> tuple[Entry, ...]            # newest first; memory and disk
Shape.sampled(sampling, *, store: Store | None = None) -> Shape  # the type only

# Task 2  (mesh/mesh.py; tests/k0.py)
hs.mesh(craft, solve, *, store=None) -> Mesh        # with a store: kept, kind "mesh"
hs.mesh_unchecked(craft, solve, *, store=None) -> Mesh
mesh.KIND = "mesh"

# Task 3  (sim/trim.py, sim/simulator.py, sim/engines.py, solver/device/, sim/advance.py,
#          sim/actuators.py, case/result.py via simulator)
hs.TrimCase(pins, *, motion=hs.STRAIGHT, ties=None, guess=None)  # frozen; handles
TrimCase.pins: Mapping[Handle, float]; .motion: Motion; .ties: Mapping[Control, Control]
TrimCase.guess: Mapping[Handle, float]
TrimCase.document() -> dict[str, Any]               # plain JSON; full-precision floats
TrimCase.label -> str
Trim.case -> hs.TrimCase                            # the case of the call of solve
sim.simulator.TRIM_IDS = (*TRIM_LAYERS, "mesh", "flow", "viscous", "engine", "platform", "code")
sim.engines.platform_of(engine: str, device: str | None = None) -> str
Trim.made_by, LinearModel.made_by: the keys of TRIM_IDS
State.made_by, Command.made_by: TRIM_IDS + ("actuation",)
Result.made_by: RESULT_LAYERS + ("mesh", "flow", "viscous", "case", "engine", "platform", "code")
tests.baseline.adapter.trim_case(craft, case: adapter.TrimCase) -> hs.TrimCase   # test helper

# Task 4  (sim/kept.py, sim/simulator.py, sim/engines.py, solver/device/step.py,
#          solver/reference/step.py)
sim.kept.TRIM_KIND = "trim"
sim.kept.trim_key(made_by: Mapping[str, str], case: TrimCase) -> str
ReferenceEngine.host_state(state) / WarpEngine.host_state(state)
    -> tuple[dict[str, NDArray[Any]], dict[str, Any]]           # arrays, plain record
ReferenceEngine.state_from_host(arrays, record) / WarpEngine.state_from_host(arrays, record)
    -> FlowState | DeviceState                                   # a new state, same bits

# Task 5  (sim/kept.py, case/result.py, sim/simulator.py)
sim.kept.LINEAR_KIND = "linear_model"               # key: the trim key (Y10)
sim.kept.CASE_KIND = "case_result"                  # sim.prescribed only (Y14)
case.result.result_arrays(result) -> tuple[dict[str, NDArray[Any]], dict[str, Any]]
case.result.result_from(arrays, record, craft) -> Result

# Task 6  (project/params.py, project/load.py, hydrosandbox/__init__.py)
hs.load(path, params: str | Mapping[str, float] | None = None) -> hs.Loaded
hs.Loaded(craft, solve, params, path, set_name)     # path: Path (resolved); set_name: str | None
hs.ParamSets(sets: Mapping[str, Mapping[str, float]], use: str | None = None)   # frozen
hs.read_params(craft_path) -> hs.ParamSets | None   # None: no file
hs.write_params(craft_path, sets: hs.ParamSets) -> Path        # atomic; gives the file
project.params.SUFFIX = ".params.json"

# Task 7  (cli/target.py, cli/project.py, cli/craft.py, cli/__init__.py)
cli.target.TARGET: str                              # help text of the path argument
cli.target.Target(craft, solve, path, kind)         # kind "craft file" | "project"
cli.target.load_target(path: Path) -> Target
cli.target.solve_of(target: Target, command: str) -> Solve      # refuses None
hs describe <path> [--kept F] [--json];  hs check <path> [--kept F];  hs mesh <path> --out D ...

# Task 8  (project/status.py, cli/status.py)
hs.status(craft, solve, *, store, device=None) -> hs.Status
hs.Status(craft, store, lines, tables_missing)      # frozen; .text() -> str; .document() -> dict
hs.StatusLine(kind, label, key, state, changed, older, made_at)  # state "current" | "out of date"
hs status <path> [--kept FOLDER] [--json]

# Task 9  (project/sensitivity.py)
hs.sensitivity(path, of, to, *, trim, store=None, device=None, params=None,
               fractions=(0.01, 0.02)) -> hs.Sensitivity
hs.Sensitivity(outputs, parameters, fractions, steps, base, derivatives)   # frozen
Sensitivity.derivative(output, parameter) -> tuple[float, float]   # the two step sizes
Sensitivity.difference(output, parameter) -> float                 # small step minus large step
Sensitivity.table() -> str;  Sensitivity.document() -> dict[str, Any]

# Task 10  (cli/reference.py)
hs references <path> [--kept F] [--json]
hs distance <path> [--tolerance-mm X] [--cap-mm Y] [--kept F] [--json]

# Task 11  (cli/motion.py, cli/export.py)
hs pose <path> [--set NAME=VALUE ...] [--kept F] [--json]          # VALUE: <number>deg or rad
hs export rhino <path> --out FILE.3dm [--reference NAME | --body] [--unit mm|m|inch] [--kept F]

# Task 12  (definition/reflection.py; export/points.py if I.10 is done)
hs.reflected(part, *, name, plane_y_m=0.0) -> part
```

## File structure

New modules, in existing components (layer of `tests/test_import_boundary.py`): `sim/kept.py`
[4] (the kinds, the keys, the host form of a trim and a linear model, the read back);
`project/params.py`, `project/status.py`, `project/sensitivity.py` [5] (they need `hs.load`,
the simulator and the solver); `cli/target.py`, `cli/status.py`, `cli/reference.py`,
`cli/motion.py`, `cli/export.py` [7]. New test helper `tests/k0.py` (the harness of K0). Each
changed module is in the "Files" line of its task; `hydrosandbox/__init__.py` changes in each
task that adds a public name; `"store"` goes to layer 0 in `LAYERS` (Task 1).

---

### Task 1: The store for the new kinds

**Files:** `src/hydrosandbox/store.py`, `hydrosandbox/__init__.py`, `definition/shape.py`,
`cad/solid_file.py` (the two `sampled` signatures), `reference/measure.py` and
`reference/distances.py` (docstrings), `tests/test_import_boundary.py` (`LAYERS`),
`tests/test_store.py`.

**Interfaces:** Consumes `_version.NO_SOURCE`, `code_id` (`_version.py:18-55`). Produces the
Task 1 block of the names.

Inventory: A.1, A.2, B.2 (the code id), I.7, I.14, I.31, I.32; rulings Y1, Y9, Y16.

- [ ] **Step 1: tests first** (`tests/test_store.py`; keep its 21 tests):
  - `put` of a new kind with `craft`, `label`, `made_by` gives `get(...).entry` with those values
    and a `made_at` of the form `YYYY-MM-DDTHH:MM:SSZ`; the key does not depend on the time (two
    puts of one key one second apart give one key and the second entry).
  - `put` of a new kind with no entry is refused (`HsError`, the kind named); `craft`, `label`,
    `made_by` given in part are refused; an old kind with no entry is as today.
  - `records("trim")` on a store with a folder: the entries of memory and of disk, each key one
    time, newest first; a second `Store` on the same folder lists the same entries; a `.json`
    with no `.npz`, a `*.tmp` file and a `.json` with no entry are skipped.
  - Y9: 17 puts of `"trim"` keep 16 in memory (the first is out: `get` reads it again from
    disk); a `get` makes a key the most recent; 17 puts of `"solid_cut"` keep 17. With no folder
    the 17th put of a new kind drops the first.
  - `hold`/`held` of `"mesh"`: the same object comes back; 17 holds keep 16; `records("mesh")`
    lists the held entries; `hold` of a kind outside `NEW_KINDS` is refused.
  - Y16: with `monkeypatch.setattr(hydrosandbox._version, "_CODE_ID", "no-source")` and
    `made_by["code"] == "no-source"`, `put` and `hold` keep nothing (`get`, `held` give None,
    `records` is empty); an entry on disk whose code is `"no-source"` (written by hand in the
    test) is not given by `get` or `records`.
  - Two processes: two `subprocess.run([sys.executable, "-c", ...])` started at one time put the
    same kind and key with arrays of 8 MB; after both end, `get` gives one whole result equal to
    the arrays, and `records` lists the key one time. Two different keys: both are there.
  - `"reference_distance"` is in `ON_DISK`: a distance kept by one store is read by a second
    store on the same folder (use `reference.measure.KIND` and a made array).
  - `hs.Store is hs.store.Store`; `hs.Sampling` is `definition.shape.Sampling`.
- [ ] **Step 2: build.** The entry is kept in the JSON record under one reserved name
  (`"entry"`); `Kept.entry` reads it. The disk form of a kind of before does not change (no file
  of a kept cut or table moves). The memory of the new kinds is one ordered map for each kind.
  `"store": 0` in `LAYERS` (the module imports only layer-0 modules), so that `Shape.sampled`
  and `SolidShape.sampled` take `store: Store | None`. Docstrings of `measure.KIND` and
  `distances`: a distance is on disk with a folder (I.32).
- [ ] **Step 3:** run `tests/test_store.py`, `tests/test_import_boundary.py`, `tests/reference`,
  `tests/cad/test_solid_file.py`, the fast baseline check; gates; commit.

### Task 2: The kept mesh and the harness of the test of K0

**Files:** `src/hydrosandbox/mesh/mesh.py`; new `tests/k0.py`, `tests/sim/test_k0.py`,
`tests/mesh/test_kept_mesh.py`.

**Interfaces:** Consumes the Task 1 block; `record.digest`, `record.stored`, `record._mesh`,
`record._result` (`tests/baseline/record.py:226-327, :667`); `hs.reference_boat()`;
`tests/data/tables/boat`; `vessels/minipoc/minipoc.py`. Produces the Task 2 block and the
harness that Tasks 4, 5, 6 extend.

Inventory: A.3 (the mesh row), B.1, B.3, J.3, J.4; design 6.7; rulings Y13, Y20.

- [ ] **Step 1: measure first** (scripts in `~/claude-scratch/2026-12-04/stage4-task2/`): the
  small craft S (below) on the reference engine: one trim; on Warp: one trim and one
  `linear_model`. Give the times in the report. Rule: the reference engine runs trims in the
  harness only if one trim of S takes under 20 s; else the reference engine runs the mesh and the
  cases only.
- [ ] **Step 2: the kept mesh, tests first** (`tests/mesh/test_kept_mesh.py`):
  - two `hs.mesh(craft, solve, store=s)` give the same object; with `store=None`, two objects;
  - a craft with another mass and the same shape gets the kept mesh (one build, counted);
  - another mesh id, another shape id, or another code id (monkeypatched) is a new build;
  - a kept mesh with junction warnings gives the same `JunctionWarning` texts again at each call
    (keep the texts beside the mesh);
  - `records("mesh")` has `craft` = the craft name, `label` = `"mesh"`, `made_by` =
    `Mesh.made_by`.
  Build: in `mesh_unchecked`, key `key_of(KIND, craft.ids.shape, solve.mesh_id, code_id())`,
  `store.hold(...)`. A gate failure is kept too (the report is part of the mesh). A kept mesh
  holds the `solve` and the part objects of its first maker: write it in the docstring. Today
  only the mesh fields of `mesh.solve` are read (`sim/simulator.py:484`, `sim/advance.py:215`)
  and `_parts` only for the name check (`mesh/mesh.py:139`); a test asks the kept mesh with a
  solve of the same mesh id and another density, and with the flap-travel edit, and checks the
  layout and a captive result against a cold run.
- [ ] **Step 3: the harness** (`tests/k0.py`). Write the decisions below in its docstring.
  - The small craft S: `hs.reference_boat()` with a `hs.HeightRadar`, one `hs.Reference` to a
    text STL written in a temporary folder (the form of `tests/reference/test_read.py:51`), and
    the section tables of `tests/data/tables/boat` given by hand in its solve (so a viscous edit
    has an effect). Coarse counts given in the solve if Step 1 needs them for time.
  - A run: `hs.mesh`, `hs.build` (with the store), a captive case at `record.NU`, a prescribed
    case of 5 steps at `NU`, and, where the engine and the list say so, a trim
    (`sim.trim_problem(motion=hs.STRAIGHT, ties=...).solve(pins)` with the 6 m/s problem of
    `tests/trim_craft.boat_craft`; Task 3 adds `Trim.case` to the digests) and its linear
    model. A cold run has `store=None`. A warm run uses one `CountingStore` (a test subclass of
    `Store` with a temporary folder that counts `put` and `hold` by kind) for the whole list.
  - The digests: each array by `record.digest`, each float by `repr`, each text as it is, of
    every field of each object: the mesh (`record._mesh`), each `Result` (`record._result`, plus
    the health texts and the `fields` arrays; NOT `step_time_s`, a wall time), each `Trim` (each
    public field, `row_left` and `tolerance_of` of each row), each
    `LinearModel` (`a`, `b`, `eigenvalues`, `states`, `inputs`, `health`, `made_by`). "Exactly 0"
    is: the two dicts are equal (`==` on texts of digests and of `repr`).
  - The edits (each one an edit of the base, then its undo back to the base); expected counts of
    what the warm run makes again, by kind (mesh, trim, linear model, case result):

    | Edit of S | Layer | Made again |
    |---|---|---|
    | front foil twist of one section +0.5 deg | shape | 1, 1, 1, 1 |
    | flap hinge of `flap_port` 0.75 to 0.70 | shape | 1, 1, 1, 1 |
    | travel of `rake` to (-0.30, 0.30) rad | mechanism | 0, 1, 1, 1 |
    | travel of `flap_port` to (-0.30, 0.30) rad | mechanism | 0, 1, 1, 1 |
    | body mass +1 kg | mass | 0, 1, 1, 1 |
    | propeller diameter 0.10 to 0.12 m | propulsion | 0, 1, 1, 1 |
    | radar place z +0.01 m | sensors | 0, 0, 0, 0 |
    | time constant of `rake` 0.05 to 0.08 s | actuation | 0, 0, 0, 0 |
    | `measure` of the reference to False | references | 0, 0, 0, 0 |
    | `dt_s` 0.005 to 0.004 s | solve mesh | 1, 1, 1, 1 |
    | `density_kgm3` to 1000 | solve flow | 0, 1, 1, 1 |
    | `viscosity_m2s` times 1.1 | solve viscous | 0, 1, 1, 1 |
    | each undo | (back to the base) | 0, 0, 0, 0 |

    A kind that a run does not make has no count. Each edit is far above the 9th digit (Y4).
    Check that each edit moves the id of its layer and no other id (`craft.ids` but `whole`, the
    three solve ids): a test of the list itself.
  - The MiniPOC craft file on Warp: `hs.load("vessels/minipoc/minipoc.py")` with its solve and
    `tables=None` (ruling X25 of stage 3); the edits: actuation (one time constant), sensors (one
    radar place), references (`measure` of one reference), solve flow (`wake_core`), and in
    Task 6 the two parameters. Kinds: mesh, case result, trim (no linear model: 40.6 s).
- [ ] **Step 4: the test** (`tests/sim/test_k0.py`). In this task only the mesh is kept; the
  harness already compares the cases and the trims of the warm run (on a kept mesh) with the
  cold run. The default tier (`gpu`): S on the reference engine with every edit (mesh and cases;
  trims only by the rule of Step 1), and S on Warp with the edits mass, actuation, travel of
  `flap_port`, solve flow and their undos. The mark `validation_slow` (in the validation tier):
  every edit of S on Warp, with the linear model, and the MiniPOC list. Budget of the default part:
  120 s measured on this machine; give the time of each part and the GPU memory (`nvidia-smi`)
  before and after the slow part (about 40 builds in one process must not grow it).
- [ ] **Step 5:** run `tests/mesh/test_kept_mesh.py`, `tests/sim/test_k0.py` (both parts),
  `tests/mesh`, `tests/project`, the fast and the slow baseline check (the recorder gives a store
  to `file_kitefoil` only: no key may move); gates; commit.

### Task 3: The trim record, the trim ids and the platform

**Files:** `sim/trim.py`, `sim/simulator.py`, `sim/engines.py`, `solver/device/` (one function
for the platform text), `sim/advance.py`, `sim/actuators.py`, `case/result.py` (docstring),
`hydrosandbox/__init__.py`; tests that read `made_by["simulator"]` (below); new
`tests/sim/test_trim_case.py`.

**Interfaces:** Consumes `Motion`, `STRAIGHT`, `TrimProblem.solve` (`sim/trim.py:188-200, :645`),
`_trim_made_by`, `_check_own` (`sim/simulator.py:810-843`), `key_of` (`store.py:94`). Produces the
Task 3 block.

Inventory: B.3 item 2, B.4, E.2, F.1, F.2, I.6, I.17; rulings Y2, Y6, Y17.

- [ ] **Step 1: tests first.**
  - `hs.TrimCase`: refuses a pin key that is not a `Quantity` or a `Control`, a value that is not
    a real number (bool too), a tie that is not `Control` to `Control`; `document()` is JSON data
    whose handles carry their kind (`"quantity:speed"`, `"control:flap_port_cmd"`); two cases that
    differ in one pin by 1e-12 give two `key_of` keys; two guesses give two keys; the label of
    `adapter.trim_case(craft, MINIPOC_TRIM)` names the motion, each pin and each tie.
  - `problem.solve(pins, guess=g).case == hs.TrimCase(pins, motion=..., ties=..., guess=g)`.
  - `Trim.made_by` has the keys of `TRIM_IDS` and no `"simulator"`; `State.made_by` and
    `Command.made_by` add `"actuation"`; `Result.made_by` has `"platform"`.
  - Y2 on Warp (the reference boat, `boat_solved` of `tests/sim/conftest.py` or the same):
    simulator B of the craft with one time constant changed accepts the trim of simulator A in
    `linear_model`, `command`, `thrust_of`; B refuses a state and a command of A in `advance`
    (the message names `actuation`); simulator C of the craft with another mass refuses the trim
    of A (the message names `mass` and the word `simulator`); a trim of the reference engine is
    refused by a Warp simulator (the message names `engine`).
  - Each field of `hs.Solve` but `declared_at` moves at least one of `mesh_id`, `flow_id`,
    `viscous_id` (walk `dataclasses.fields`; `_changes` through `with_part`). Today none is
    missing (checked at c6dc007): the test pins it.
  - `platform_of("reference")` holds the numpy version; `platform_of("warp", "cuda:0")` holds
    `wp.__version__`, the GPU name and the driver release as `nvidia-smi
    --query-gpu=driver_version` gives it (the form of `_warp_run`,
    `tests/baseline/test_typed_crafts.py:59-70`), read one time in a process; with no
    `nvidia-smi` the text says `driver unknown` (a stated limit of Y17).
- [ ] **Step 2: build.** `TrimProblem.solve` makes the case and gives it to `Trim`. The platform
  text is made one time for an engine object. `_check_own` compares the keys that the object
  must hold and names each key that differs (keep the word "simulator" in the text: tests match
  it). Change these tests in the same commit (each with the reason "Y2"):
  `tests/sim/test_trim.py:329`, `tests/sim/test_linearize.py:142`,
  `tests/sim/test_state.py:201-203, :266-269`, `tests/sim/test_actuators.py:39, :169`
  (`hs.Command(..., made_by=...)` gets the ids of a simulator), `tests/sim/test_advance.py:566-599`.
  Add `adapter.trim_case(craft, case) -> hs.TrimCase` to `tests/baseline/adapter.py` (the
  NamedTuple `TrimCase` of neutral names, `adapter.py:498-517`, to the public record);
  `adapter.trim()` calls it, so tests and the recorder build a trim one way. The two classes have
  one name in two namespaces: write `hs.TrimCase` and `adapter.TrimCase` in full in each test.
  The harness of K0 adds `case.document()` to the trim digests.
- [ ] **Step 3:** run `tests/sim/test_trim_case.py`, `tests/sim`, `tests/case`, the fast and the
  slow baseline check (no key may move: the baseline records no `made_by`); gates; commit.

### Task 4: The kept trim, with its settled flow state

**Files:** new `sim/kept.py`; `sim/simulator.py`, `sim/trim.py`, `sim/engines.py`,
`solver/device/step.py`, `solver/reference/step.py`; new `tests/sim/test_kept_trim.py`;
`tests/k0.py`, `tests/sim/test_k0.py`.

**Interfaces:** Consumes the Task 1 and Task 3 blocks; `DeviceEngine.state_values`,
`copy_state`, `new_state` (`solver/device/step.py:485-520`); `FlowState`
(`solver/reference/step.py:226-262`); `flow_state_of`, `problem_of`, `Trim`
(`sim/trim.py:281-290, :1238-1298`). Produces the Task 4 block and the adoption of Y19.

Inventory: A.3 (the trim row), B.5, F.1, J.3 item 3, K.3; rulings Y3, Y18, Y19.

- [ ] **Step 1: the probe first** (`~/claude-scratch/2026-12-04/stage4-task4/probe.py`, one run
  under the memory cap): on Warp the MiniPOC craft file (`adapter.trim_case(craft,
  MINIPOC_TRIM)`), on the reference engine
  S (if a trim of S takes under 20 s by Task 2, else the coarsest S that trims in under 60 s):
  trim; copy the flow state to host arrays; restore it into a new state of a second simulator of
  the same inputs; make the linear model from the restored trim and from the first trim. Give
  the digests of `a`, `b`, `eigenvalues`, the size in bytes of the arrays of the kept trim, and
  the times. If the bits differ: STOP, report the numbers, change nothing more.
- [ ] **Step 2: tests first** (`tests/sim/test_kept_trim.py`):
  - a trim solved twice with one store: the second solve makes no trim (count `put` of `"trim"`;
    the engine seam that counts steps of `tests/trim_craft.py:182` makes 0 steps) and gives a
    `Trim` equal field by field, by bits, with `case` and `made_by` equal;
  - a simulator with no store solves twice (two marches: steps > 0 each time; Y18);
  - a second `Store` on the same folder (empty memory) reads the trim from disk; a second process
    (`subprocess.run` of a short script with `sys.executable`), on S (not the MiniPOC: its linear
    model takes 40 s in each process), solves the same problem
    on the same folder, makes no trim, and writes the digests of its linear model: equal to the
    linear model of the first process (Warp: `gpu`; reference engine: `reference_slow`);
  - the read-back trim holds a state of the simulator that asked: `problem_of(trim)` is of that
    simulator; `sim.state(trim)` and 5 steps of `advance` give the bits of the same from the
    first trim;
  - two guesses give two kept trims; another engine, or a platform text changed by
    `monkeypatch`, is a miss (a new trim);
  - Y19: `sim_b.state(trim_a)` after an edit of a time constant is a state of `sim_b` (`advance`
    of `sim_b` accepts it; its `made_by["actuation"]` is that of B);
  - the entry: kind `"trim"`, craft name, label `case.label`, `made_by` = `trim.made_by`.
- [ ] **Step 3: build.** Key: `key_of(TRIM_KIND, made_by, case.document())`. The arrays hold every
  float of the trim (no float in the JSON record); the record holds the names of the handles and
  the plain fields. A handle comes back as the object of the craft that asks (`craft.controls()`,
  `hs.flight`, the signals of `craft.things()`), so its unit is kept; never a handle made from
  text. The engine methods `host_state` and `state_from_host` hold every part of a state: Warp
  the device arrays and the host part (`steps_done`, `no_wake_said`, `last_angles`,
  `last_poses`); reference `moved` (`Geometry`), `inverse`, `inverse_key` and the rest. The
  reference engine of a state that has no inverse keeps None (a flag in the record). Y19: a
  method that takes a trim whose problem is of another simulator with equal ids makes it again on
  its own problem, with the state moved through `host_state` and `state_from_host`.
- [ ] **Step 4:** the harness keeps the trim (the counts of the table of Task 2 for the column
  "trim"). Run `tests/sim/test_kept_trim.py`, `tests/sim/test_k0.py` (default part; then the
  `validation_slow` part one time), `tests/sim`, `tests/solver/device`, `tests/solver/reference`,
  the fast and the slow baseline check; gates; commit. Report the size of a kept MiniPOC trim on
  disk (inventory: 757 188 bytes of state).

### Task 5: The kept linear model and the kept result of a prescribed case

**Files:** `sim/kept.py`, `sim/simulator.py`, `case/result.py`; new
`tests/sim/test_kept_linear.py`, `tests/sim/test_kept_case.py`; `tests/k0.py`.

**Interfaces:** Consumes the Task 4 block; `LinearModel` (`sim/linear.py:66-115`), `Result`,
`PartLoads`, `PodLoads`, `Fields`, `PartStrips` (`case/result.py:44-485`),
`Simulator.prescribed` (`sim/simulator.py:869`). Produces the Task 5 block.

Inventory: A.3 (the rows of a linear model and of a case), B.4, B.5, F.2; rulings Y10, Y11, Y14.

- [ ] **Step 1: tests first.**
  - Linear model (S on Warp, `gpu`): a second `sim.linear_model(trim)` makes no model (count) and
    gives `a`, `b`, `eigenvalues` by bits, `inputs` and `states` equal (the handles of the craft
    that asks), `health` and `made_by` equal; a simulator with another time constant gets the kept
    model (Y10); another mass does not.
  - One test of the MiniPOC craft file on Warp under `@pytest.mark.validation_slow` and `gpu` in
    `tests/sim/test_kept_linear.py`: the linear model from a trim read back from disk by a second
    `Store` equals by bits the model from the trim before it was kept (Y3).
  - Case result (S on the reference engine): a second `sim.prescribed(case)` makes no result
    (count `put` of `"case_result"`); each array, the health texts and `made_by` are equal by bits;
    `loads.of(part)` and `loads.element(part, name)` work on the read-back result (with the parts
    of the craft that asks); `cg_m` is equal; `step_time_s` is the value of the run that made it
    (a wall time, stated in the docstring). A case that differs in one value by 1e-12 is a miss
    (the key holds `key_of(to_document(case))`, not the 9-digit `made_by["case"]`). A captive case
    is never kept (Y14). Label: `"prescribed <duration_s:g> s, case <first 8 hex of the case
    identity>"`: a case has no name (`case/cases.py:181-264`).
- [ ] **Step 2: build.** The case result is arrays (by path: `parts/<name>/wrench_body`, ...) and a
  JSON record (names, texts, `made_by`), not a pickle. The read gives the parts of the asking
  craft by name (`craft.part(name)`) and its craft as `_craft`.
- [ ] **Step 3:** the harness keeps both kinds (the columns "linear model" and "case result" of
  Task 2). Run the two new files, `tests/sim/test_k0.py` (default part; the `validation_slow`
  part one time), `tests/sim`, `tests/case`, the fast baseline check; gates; commit.

### Task 6: Parameters and load cases

**Files:** new `project/params.py`; `project/load.py`, `hydrosandbox/__init__.py`; new
`tests/project/test_params.py`; `tests/project/test_load.py`; `tests/k0.py`.

**Interfaces:** Consumes `Params`, `Parameter`, `Loaded`, `load` (`project/load.py:70-203`).
Produces the Task 6 block.

Inventory: D (all), E.3, K.13; ruling Y12.

- [ ] **Step 1: tests first** (a craft file in `tmp_path` with `mass_kg` and `incidence_deg`,
  and the MiniPOC craft file), one test for each sentence of Y12:
  - `{"use": "ballast", "sets": {"ballast": {"mass_kg": 70}}}` gives 70, the written
    `incidence_deg` and `set_name == "ballast"`; `"use": null` and no file give the written values
    and `set_name` None; `params="light"`; `params={"mass_kg": 60.0}` and `params={}` read no file
    (a broken file beside them is not an error); `Loaded.path` is the resolved craft file;
  - refused, each naming the file: an unknown set (the message lists the sets); `params="x"` with
    no file; a value outside `low..high`; an unknown parameter (the names that exist); a `use`
    that is not a set; a file that is not JSON or not of the form; a value that is not finite;
  - `write_params` then `read_params` gives equal `ParamSets`; the writer uses a temporary file
    and a rename and refuses a `use` that is not a set;
  - MiniPOC: `params={"mass_kg": 56.54}` moves `ids.mass` and `whole` only;
    `params={"incidence_deg": 2.5}` moves `ids.shape` and `whole` only (inventory B.1).
  - The two tests of `tests/project/test_load.py:210-212` change by design (Y12): say so.
- [ ] **Step 2: build.** `Params` takes the values from outside; `number` gives the given value
  when there is one and checks it against its range; after `craft(p)` and `solve(p)` the names
  that no `number` asked are refused. Only the set in use is checked against the asks; the form
  of the whole file is checked. `low` and `high` stay keyword-only (stage 3; design 7.4 writes
  them positional): a stated deviation. In the same commit give `params={}` to each caller that
  must not read a params file that appears later (stage 5 writes one beside
  `vessels/minipoc/minipoc.py`): `tests/baseline/crafts.py` (`_loaded`),
  `scripts/report_stage3.py`, `vessels/projects.py`, `tests/k0.py`; a test puts a params file
  beside a copy of the MiniPOC craft file and checks that `crafts._loaded` does not read it.
- [ ] **Step 3:** the harness gets two MiniPOC edits by parameters (`mass_kg` +1, `incidence_deg`
  +0.5; counts: mass 0, 1, -, 1; shape 1, 1, -, 1). Run `tests/project`, `tests/sim/test_k0.py`
  (default part), the fast baseline check; gates; commit.

### Task 7: The commands on a craft file: `describe`, `check`, `mesh`

**Files:** new `cli/target.py`; `cli/project.py`, `cli/craft.py`, `cli/__init__.py`;
`tests/test_cli.py`.

**Interfaces:** Consumes `hs.load` (Task 6), `Project.load` (`project/project.py:56-90`),
`store_of` (`cli/project.py:46-49`). Produces the Task 7 block, used by Tasks 8, 10, 11.

Inventory: G.1, G.3, I.15, I.33; rulings Y7, Y8.

- [ ] **Step 1: tests first:** `hs describe`, `check`, `mesh` on the MiniPOC craft file give the
  same output as on `vessels/minipoc/project` but for the id of the whole craft and the paths;
  a path that is neither a `.py` file nor a folder (`foo.yaml`) is refused (exit 2) with
  "a craft file (.py) or a project folder" (I.33); `check` and `mesh` of a craft file with no
  `solve(p)` are refused (exit 2) with "the craft file has no solve(p)"; `describe` of it works
  with no solve; a craft file that uses a params file takes the set in use; the help of the three
  commands says `TARGET`; `describe --json` of a craft file holds no path of this machine.
  Change `tests/test_cli.py:347-352` (the help text) with the reason Y7.
- [ ] **Step 2:** build; run `tests/test_cli.py` (default marks), the fast baseline check; gates;
  commit.

### Task 8: `hs.status` and `hs status`

**Files:** new `project/status.py`, `cli/status.py`; `cli/__init__.py`, `hydrosandbox/__init__.py`;
new `tests/project/test_status.py`; `tests/test_cli.py`.

**Interfaces:** Consumes `Store.records` (Task 1), the kinds and `TRIM_IDS` (Tasks 2 to 5),
`platform_of` (Task 3), `hs.tables_needed` (`solver/table_jobs.py:456-471`), `kept_solve`
(`:474-540`), `load_target` (Task 7). Produces the Task 8 block.

Inventory: C, B.1, B.2, A.3; rulings Y1, Y8, Y17.

- [ ] **Step 1: tests first** (S of `tests/k0.py` on Warp, one store with a folder):
  - after a mesh, a trim, a linear model and a prescribed case: four lines, each `"current"`;
  - after the mass edit: the trim, the linear model and the case result are `"out of date"` with
    `changed == ("mass",)`; the mesh is current;
  - after the shape edit: all four out of date with `"shape"` first; after `dt_s`: `"solve mesh"`;
    after a time constant: all current; after the code id changes (`monkeypatch`): each line names
    `"code"`; after a platform text changes: `"platform"`;
  - a trim made after the edit: the line shows the newest entry, current, with `older == 1`;
  - an entry of another craft name is not listed;
  - with `tables="kept"` and a missing table: `tables_missing` lists the jobs
    (`hs.tables_needed`), and each line with a viscous id is out of date with `"solve viscous"`;
  - status runs no gate and no solve (an engine seam that counts makes 0 steps).
  - `hs status <craft.py> --kept F` prints the lines; `--json` gives `Status.document()`; with no
    `--kept` it says that there is no store and exits 0.
- [ ] **Step 2: build.** The names of `changed`, in this order: `shape`, `mechanism`, `mass`,
  `propulsion`, `solve mesh`, `solve flow`, `solve viscous`, `engine`, `platform`, `code`. The
  viscous id now: `solve.viscous_id`, or with `tables="kept"` the viscous id of the solve with the
  kept tables, made as `hs.build` makes it (a kept mesh, the layout, `kept_solve`). A mesh entry is
  in memory only (Y13): a status of another process lists no mesh; say it in the docstring and the
  help. Measure and write in the docstring what a status costs: the scan of the records, the ids,
  with `tables="kept"` a mesh (0 when kept) and the read of the tables, with `engine="warp"` the
  import of Warp for the platform text.
- [ ] **Step 3:** run `tests/project/test_status.py`, `tests/test_cli.py`, the fast baseline
  check; gates; commit.

### Task 9: `hs.sensitivity`

**Files:** new `project/sensitivity.py`; `hydrosandbox/__init__.py`; new
`tests/project/test_sensitivity.py`.

**Interfaces:** Consumes `hs.load` with a mapping (Task 6), `hs.TrimCase` (Task 3), the kept trim
(Task 4), `hs.mesh` with a store (Task 2), `hs.build`. Produces the Task 9 block.

Inventory: F.3, B.3 item 1, K.4, K.6; rulings Y4, Y6.

- [ ] **Step 1: tests first** (a craft file in `tmp_path`: S on Warp, a parameter `mass_kg` on
  the body mass and a parameter `twist_deg` on one section; `gpu`):
  - the algorithm, which the test makes by hand with the same calls: for a parameter of range
    `low..high` and base value `v` (the value of the set in use, or of `params`), for each
    fraction `f`: `step = f * (high - low)`; the crafts of `hs.load(path, params={**base, name:
    v + step})` and `{**base, name: v - step}`; `derivative = (out_plus - out_minus) / (2.0 *
    step)`. The result equals the hand values by bits, for each output and each fraction;
  - `of` takes a value of the trim by the text of its handle (`"pitch"`, `"rake_cmd"`) or a row
    that the trim does not solve (`"force_x"`, `"force_y"`, `"moment_x"`, `"moment_z"`); a pinned
    value, a solved row and an unknown name are refused (the known names in the message);
  - refused: a step that moves no layer id and no solve id (`fractions=(1e-12, 2e-12)` on
    `mass_kg`; the message names the parameter and the step, Y4); `v + step` above `high` or
    `v - step` below `low`; a craft file with no `solve(p)`; a name of `to` that the file does
    not ask;
  - a second call with the same store makes no trim (count `put` of `"trim"`); the first call
    makes `1 + 4 * len(to)` trims at most;
  - `difference(o, p) == derivative(o, p)[0] - derivative(o, p)[1]`; `table()` gives one row for
    each output and parameter.
- [ ] **Step 2: build.** The base trim is made too (for `base`). Up to `1 + 4 * len(to)`
  simulators: build one at a time and drop it before the next (the GPU is shared). With no
  store, one store in memory for the call. The default fractions `(0.01, 0.02)`: the large
  step is two times the small one, so for a smooth output the two central differences differ
  by three quarters of the truncation error of the large step; a difference near the noise of
  the trim (its tolerance is 1e-5 of the weight) shows that the step is too small. Measure on
  the MiniPOC craft file (`mass_kg`, `incidence_deg`, `adapter.trim_case(craft,
  MINIPOC_TRIM)`) one time; give the two derivatives and the time in the report.
- [ ] **Step 3:** run `tests/project/test_sensitivity.py`, the fast baseline check; gates; commit.

### Task 10: `hs references` and `hs distance` come back

**Files:** new `cli/reference.py`; `cli/__init__.py`; `tests/test_cli.py`.

**Interfaces:** Consumes `load_target` (Task 7), `hs.reference.read`
(`reference/reader.py:179`), `hs.reference.distances` (`reference/distances.py:87`),
`hs.mesh_unchecked`, `hs.export.display_solve` (`export/scene.py:328`). The old code:
`git show 6f546ba:src/hydrosandbox/cli/reference.py` and its help, `git show
6f546ba:src/hydrosandbox/cli/__init__.py` (lines 37-78, 300-380).

Inventory: G.2, G.3, I.15; rulings Y7, Y8. Why a task apart from Task 11: these two read
reference files and keep reads and distances in the store; pose and export build scenes and
placements. A reviewer can judge each alone.

- [ ] **Step 1: tests first:** the tests of `git show 6f546ba:tests/test_cli.py` lines 691-885
  (two of `references`, five of `distance`), on a craft file in `tmp_path` with references to
  made STL files (the form of `tests/reference/test_read.py:51`), and one run on the MiniPOC
  craft file (`cad_slow` if it reads the STEP file). Changed against the old tests, each with
  the reason: no folder `build/<stem>/kept/` is made (Y8; `--kept F` keeps the reads there, a
  second run reads them); a craft file with no `solve(p)` is measured on the display solve with
  one line that says so. A project folder works the same.
- [ ] **Step 2:** build; run `tests/test_cli.py` (with `-m "cad_slow or not cad_slow"` one
  time), `tests/reference`, the fast baseline check; gates; commit.

### Task 11: `hs pose` and `hs export rhino` come back

**Files:** new `cli/motion.py`, `cli/export.py`; `cli/__init__.py`; `tests/test_cli.py`.

**Interfaces:** Consumes `load_target` (Task 7), `hs.export.scene`, `hs.export.pose`
(`export/scene.py:339, :513`), `hs.export.points` (`export/points.py:15`),
`hs.export.rhino.write` (`export/rhino.py:84`), `hs.Placement`. The old code: `git show
6f546ba:src/hydrosandbox/cli/motion.py` and `cli/export.py`.

Inventory: G.2, G.3; rulings Y7, Y8.

- [ ] **Step 1: tests first:** the tests of `git show 6f546ba:tests/test_cli.py` lines 887-1278
  (ten of `pose`, six of `export rhino`, the options after the file), on a typed craft file in
  `tmp_path`. Changed, each with the reason:
  - `--set NAME=VALUE`: `NAME` is a command (`rake_cmd`: each thing that it drives) or a joint or
    a flap (`rake`: its angle); a command of a propeller is refused; the old "servo of a mirrored
    piece without its side" is gone (no mirror key, design 7.2); `VALUE` is `<number>deg` or
    `<number>rad`; a later `--set` of the same thing wins;
  - `export rhino --reference NAME` takes the placement and the unit of that reference (the
    default: the first reference; no reference: body axes and metres, with the note);
    `--body` writes in body axes and metres; `--unit` wins over the unit of the placement;
    `--out` is required (Y8) and must end with `.3dm`; the file of a source of the craft is not
    replaced;
  - a craft file with no `solve(p)` uses the display solve, with the line of the old display plan;
  - a failed gate is shown and the exit code is 0 (as before).
- [ ] **Step 2:** build; run `tests/test_cli.py`, `tests/export`, `tests/test_rhino.py`, the fast
  baseline check; gates; commit.

### Task 12: The carry-over of small items

**Files:** as each item says. Inventory: I (each row below). Each item: done, or "not done: the
reason" in the report.

- [ ] **I.1 (Y15):** `hs.reflected(part, *, name, plane_y_m=0.0)`. Tests first: a typed foil
  reflected about `plane_y_m=0.088` lands at `y' = 2 * 0.088 - y` for each section and joint
  place; its lattice is the mirror about that plane to 1e-15 m; `plane_y_m=0.0` gives the bits of
  today; the guard on the starboard axis stays. README (`README.md:213-215`), the docstrings of
  `definition/reflection.py:3-7, 81-86` and `definition/craft.py:68-73`: the plane must be the
  plane of symmetry; the kitefoil example 0.088 m.
- [ ] **I.2:** the strip rows of the simulator are read-only (`setflags(write=False)`,
  `sim/simulator.py:513-514`); test: a write to `PartLoads._strips.rows` of a fresh result raises.
- [ ] **I.3, I.14:** by Y16 and the code id in each key: state "done by Task 1" with the test.
- [ ] **I.8:** `tests/baseline/test_update_tool.py:416`: the count pin becomes a parse check: the
  parsed sections equal the `## ` headings of `rulings.md`, and each section gives a craft, a
  prefix and a `- ruling:` line; the loop "no key under a removed prefix" stays.
- [ ] **I.9:** new `tests/baseline/test_frozen_keys.py`: each frozen key of `typed_crafts.json`
  at commit c6dc007 (`git show c6dc007:tests/baseline/typed_crafts.json`; skip with the reason
  when `git` or the commit is not there) is in the file now or under a ruled prefix of
  `rulings.md`. Test the check itself on made dicts: a frozen key removed with no ruling fails.
- [ ] **I.10:** `hs.export.points(craft, *, store=None)` only if the store can be passed down
  with no change of the `Shape` protocol and with the bits of today; else "not done" and the
  docstring stays.
- [ ] **I.13:** not done: no task needs a `Mesh` pickle (Y13: memory only). Say so.
- [ ] **I.26:** `cad/solid_file.py:1017-1021`: the advice "a smaller solid_tolerance" only for a
  cut of the tolerance rule, not of the first set.
- [ ] **I.27:** the refusal texts `mesh/solve.py:190`, `case/cases.py:128`, `:256` name no design
  section and no stage; their tests match the new text. Not the 79 docstring lines.
- [ ] **I.28:** one first-build time of the kitefoil, 68.7 s (`docs/validation/stage3.md`), in
  `cli/project.py` (`KEPT`), `vessels/kitefoil/kitefoil.py`, `mesh/solve.py:404`,
  `tests/baseline/crafts.py:138`.
- [ ] **I.30:** `scripts/measure_kitefoil.py:116, :119` print the numbers of the loaded craft; the
  README strip-rule line names the front-strut junctions; the `tables` marker text of
  `pyproject.toml` says that the MiniPOC end-to-end test needs a CUDA device.
- [ ] Run the test files of each item, `tests/baseline` (fast; the slow check one time if I.1 or
  I.26 changed a reader), `tests/test_readme.py`; gates; one commit for each item or group.

### Task 13: Close: the documents, the baseline, the measures

**Files:** `README.md`, `docs/interface.md`, `tests/baseline/crafts.py`,
`tests/baseline/typed_crafts.json` (`--add`), `tests/baseline/test_typed_crafts.py`;
`docs/validation/stage3.*` only if Step 4 makes the record again.

- [ ] **Step 1: README:** sections "Kept results and the store" (the kinds, the keys, the memory
  bound, the disk, `--kept`, the stated limits: 9 digits (Y4), a mesh in memory only (Y13), a
  captive result not kept (Y14), the platform (Y17), each change of the package source makes
  each kept mesh, trim, linear model and case result out of date (the code id, design 12)),
  "`hs.status`", "Parameters and the params file" (the form of Y12, a set is a load
  case), "`hs.sensitivity`" (the algorithm and the two fractions), "The `hs` command" (each
  command on a craft file). `docs/interface.md`: each new public name. Run `tests/test_readme.py`.
- [ ] **Step 2: the baseline (I.25):** add `file_kitefoil` to `WARP_TRIMS` with the problem of
  `saved_kitefoil` (4 m/s, no pins, no ties) only if two processes give the same bytes (run the
  recorder `--dry-run` two times, compare). Its Warp test gets `cad_slow` (it cuts the kitefoil).
  `--add` only; no frozen key moves. The kept-tables route gets no key: it needs the `tables`
  environment (ruling X25 of stage 3 holds); say so. Give the key counts before and after.
- [ ] **Step 3: the measures** (one run each, GPU idle; scripts in
  `~/claude-scratch/2026-12-04/stage4-task13/`): a cold and a warm run (a store on disk, a new
  process) of `hs.build` + a trim + a linear model of the MiniPOC craft file on Warp; one
  `hs status` of it; one `hs.sensitivity` (two parameters); the size on disk of a kept trim, of a
  kept linear model and of a kept case result.
- [ ] **Step 4: the record of stage 3:** if a file of `src/` that the record reads changed in this
  stage, run `pixi run python -m scripts.report_stage3 <a copy of the store of the run at 79593cd>
  --fresh --against <the cache of that run>` (paths in the stage 3 ledger,
  `~/claude-scratch/2026-12-01/python-craft/stage3-sdd/progress.md`). Every number must be equal
  by bits; else STOP and report. The parked texts R3, R4, R11 (inventory I.29) go in this run.
- [ ] **Step 5:** the fast and the slow baseline check; gates; commit.

## After the tasks (the controller)

- The whole core tier (`pixi run test`), the CAD tier (`pixi run test-cad`) and the validation
  tier (`pixi run test-validation`, which holds the `validation_slow` part of the test of K0), one
  time each on the final tree, each under the memory cap.
- The final review of the whole stage by two reviewers: (1) the design and the public surface
  (the names block against design 6.6, 6.7, 7.4, 7.5, 8; the rulings Y1 to Y20); (2) the gate and
  the tests (the harness of K0, each count of Task 2, the probe of Task 4, the baseline). One fix
  wave, then a scoped re-review.
- The block "Results of stage 4" in the design: what exists, the gate (each edit, the counts,
  "exactly 0"), the tiers, the measures of Task 13, the rulings, what is open for Denis.

## What the plan does not do, and what waits for Denis

Answered here in his place (each cheap to reverse): K.1 Y1, K.2 Y2, K.3 Y3, K.4 Y4, K.6 Y6,
K.7 Y7, K.8 Y8, K.10 Y9, K.12 Y10, K.13 Y12, K.14 Y13; the case result Y14; decision 5 of stage 3
(the form) Y15; the platform Y17.

Left to him (not done in this stage):

- K.5: the point that the captive wake follows (the origin effect); Y5.
- K.9 and decision 1 of stage 3: the saved project and the laws of a spline; so no command
  writes a saved project, and `vessels/projects.py` stays.
- T20 (K.11): the linear model keyed by the command (it moves frozen `sim/warp/linear/inputs/*`
  keys); Y11.
- `hs project types` for a craft file: no meaning is stated; not built.
- Decisions 2 to 4 of stage 3 (`inset_m`, the slots of `hs.Axes`, the cut planes) and the other
  items of "Open for Denis" of stage 3.
- A disk default for `--kept` shared by the CLI and the studio (stage 5 with him). `hs studio`
  on a craft file is stage 5 (design 11).
- The row "the arc-length table and the samples of a shape: the shape id, the asked places,
  memory" of design 6.7: they stay on the shape object (stage 3, W13), not keyed by a shape id.
  A stated deviation; no task needs the key.
- Not in the stage: I.11 (stated by Y4), I.12, I.16 (Y11), I.18 to I.24, I.31 for the old kinds,
  I.34, I.35.
