# Craft in Python, stage 2: `hs.Craft`, `hs.Solve`, the mechanism, declared junctions, the ids

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The objects of the definition and of the solve settings take their final form (`hs.Craft`, `hs.Body`, `hs.Axes`, `hs.Joint`, `hs.Mount`, named `hs.Flap`, `hs.Propeller` with its speed, `hs.FirstOrder`, `ends_on`, `hs.Solve`, `hs.Wrench`, one id for each layer, the code id), the old objects are deleted, and each typed craft gives the same numbers as before, with a difference of exactly 0.

**Architecture:** Nine tasks in an order where the default tests can pass after each one. Task 1 first extends the baseline of digests to the simulator outputs that this stage rekeys (trim, time march, linear model, joint load, statics), with the code of today, and adds a tool that lets a task change only the key prefixes that the plan names. Each later task replaces one family of objects, deletes the old one in the same commit and moves each caller. Crafts are still built by Python code that calls constructors; craft files, parameters, the spline and solid kinds and the placement of an outside file come in stages 3 and 4.

**Tech Stack:** Python 3.14, numpy, Warp (GPU engine, as today), pixi, pytest, basedpyright, ruff. No change of `studio/`.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 6.2 to 6.4, 6.6, 6.8, 6.9, 7.1, 7.2, 10, 11, 13, 14; the blocks "Results of stage 0" and "Results of stage 1"). Facts with file and line: `/home/denis/claude-scratch/2026-12-01/python-craft/stage2-inventory.md` ("the inventory"; read the sections that your task names; it was made at commit 463f752).

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree` (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root. No bare `python` or `python3`, also not for a small text edit. In zsh quote globs. `grep` is ugrep: use `command grep -a`.
- Each test command and each script that solves or meshes runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at a time. One GPU, shared: leave 1 GB free.
- A task runs only the test files that cover its change, one time on its final tree; while it works it runs `tests/baseline` (the fast check) and single test files. No whole tier (`pixi run pytest -q` with no path, `pixi run test-cad`) in a task. The controller runs the whole tiers one time at the end.
- Do not touch `studio/`. It does not work on this branch until stage 5.
- Do not run `trail`. Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`. No `git stash`. No amend.
- Commits: one line, a short subject plus the facts and numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim, no alias. An old object stays only while a caller that a later task of this plan moves still uses it; the task says which.
- Bands are hard: do not loosen a tolerance and do not change an expected number to make a test pass. A test whose expected value must change by a ruling of this plan (the list is in the task) is changed with the reason in the report.
- **Exactly 0.** `tests/baseline/typed_crafts.json` changes only by the tool of Task 1 (`--update` with the prefixes that the task lists). A key outside these prefixes that differs is a fault of the change: find the expression that moved. A renamed key keeps its value.
- **The baseline, as Task 1 left it** (11846 keys; `tests/baseline/update.py`). Fast check: `pixi run pytest -q tests/baseline` (54 s; it holds the Warp keys `sim/warp/*`, made on the GPU of this machine: cuda:0, RTX 5060 Ti, driver 595.99.02, Warp 1.19.0). Slow check: `pixi run pytest -q -m "reference_slow or cad_slow" tests/baseline` (573 s: three flights on the reference engine and the defined kitefoil). Tasks 2, 3, 5 and 9 run the slow check one time on their final tree; the other tasks run the fast check only. Free key families (a task may `--update` a prefix in them when the plan names it): `ids`, `describe`, `import`, and `mesh/gate/source_position` written in full. Frozen families (the tool refuses them): `sim`, `mesh`, `captive`, `shape`, `layout`, `loft_default`, `points`, `plan`, `appendages`, `tables`, `bends`, `strip`. In a prefix `*` is one path segment. A task that needs a frozen key to change stops and reports. Only the adapter (`tests/baseline/adapter.py`) and `crafts.py` change with the objects; the recorder does not.
- If only `sim/warp/*` keys differ, check the device, the driver and the Warp version before the code.
- **The same floating-point operations.** Move an expression as it is: same operations, same order, same numpy call on the same array. No `math.` for `np.` or the reverse. A turn by an axes map is done by index and sign, never by a matrix product (a product turns -0.0 into 0.0). An identity is a no-op that gives the same object back.
- Lint gate: `pixi run ruff check src tests scripts vessels examples`. Type gate: `pixi run typecheck`, 0 errors.
- No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`.
- Body axes inside the package: +x forward, +y starboard, +z down. No new physics: no equation is added or changed in this stage.
- Comments, docstrings and reports: at least 80 % ASD-STE100 Simplified Technical English; short sentences.
- The layer rule of `tests/test_import_boundary.py` holds.
- A task that changes the document of a part or of the craft saves the two projects again (`vessels/minipoc/project`, `vessels/kitefoil/project`) from their `define.py`; the kitefoil save takes about 70 s. Without it the gate `source_position` fails (inventory H.11).

## Rulings of the plan (the controller made them; Denis ruled on none)

Where the design is silent or the code makes its words impossible in this stage:

- **T1. `hs.Placement`, `hs.Reference` on the craft and the deletion of `AxesMap` move to stage 3.** The kitefoil of today is cut with `AxesMap(origin=(0, 88, 0) mm)`; a placement by `at_m` cannot give the same bits, and the design moves the kitefoil to its CAD origin in stage 3 in any case. Stage 2 builds `hs.Axes` on the craft. Cost if wrong: stage 3 has one more item.
- **T2. A fixed frame stays: `hs.Mount(name, at_m, rotation=None, parent=None)`.** The design has revolute joints only, but a turned pod (the fuselage of the user boat) needs a fixed, turned frame. `on=` takes a joint or a mount. Cost if wrong: one small class.
- **T3 (amended after Task 5). The rate stays a signal** of the state and of the outputs: `joint.rate` and `flap.rate` beside `joint.angle` and `flap.angle`. A joint owns its angle, so the old wiring of a joint angle to a rate signal cannot be written; a law on a rate in a captive or prescribed case is refused. Cost if wrong: none.
- **T4. `craft.part(name, kind=None)`:** with a kind (`hs.Foil`, ...) the result has that type, and another kind of part is refused. `project/typegen.py`, the command `hs project types` and their tests are deleted: they exist only for the tuple class of parts. Cost if wrong: the command of design 7.5 comes back in stage 4 in another form.
- **T5. Command names.** The command of a thing is `<thing>_cmd`. An actuator that drives one thing takes that command. An actuator that drives several things gives one command `<actuator>_cmd`. Which command drives which thing is in the mechanism id (a trim reads it); the law of an actuator (time constant, limits) is in the actuation id. Cost if wrong: a rename of commands.
- **T6. The clip is as today:** the command is clipped (to the limit of the actuator when it has one, else to the travel), then the lag acts. With a command inside the travel the state stays inside the travel. No clip of the state. A thing with no actuator takes the clipped command at once.
- **T7. Limits in degrees or in radians:** `limits_deg` or `limits_rad`, one of the two. Radians inside. Degrees become radians with the expression that `vessels/minipoc/define.py` uses today. So no limit of a typed craft moves by a bit.
- **T8. `hs.Body(mass_kg, cg_m, gyradius_m=None, inertia_cg_kgm2=None)`**, one of the two last; the diagonal from radii is `mass_kg * r * r`, in this order.
- **T9. Orders (amended in Task 5).** The commands: the actuators in the order of their list, then each thing with no actuator in the order of a walk of the parts. The frames have ONE order: for each command in order, the chain of each joint that it drives, root first, each frame one time; then each frame that is left (a mount with no joint below it) in the order of a walk of the parts. This gives the order of the joint signals of today on each typed craft (the frozen keys `layout/joint_signals`). The typed crafts give their actuators in the old order of their servos and shafts.
- **T10. `axes` of `hs.Craft` has a default: body axes.** `hs.Craft(name, parts, *, body, axes=hs.Axes.BODY, actuators=())`. Cost if wrong: one keyword more in each craft.
- **T11. `dt_s`, the reference speed and the speed range are in the mesh id and in the flow id:** the mesh gates and the engine both read them.
- **T12. The views of a wrench (about the centre of gravity, in the axes of the file) are on the results of a case, not on the captive record.**
- **T13 (amended after Task 6: the same cause changes 13 tests, each checked by the review). Results of tests change by the design of declared junctions** (6.3; inventory D.4): the base chord of the 5 % rule, and a `tee` with no middle section now gets its junction. The kitefoil mast end is 0.274 chord from the wing: a free tip today; it stays undeclared.
- **T14. `on=` exists on each part that `frame=` exists on today** (foil, strut, pod, propeller, point mass, radar).
- **T15. A typed shape refuses two stations with one `eta`** (ruling S11 of stage 1 becomes a refusal).
- **T16. The name `hs.Joint` goes to the new joint.** The record of the frame tree of today is renamed and is not exported.
- **T17. The whole-craft id stays (design 6.6) and is the id of the saved project.**
- **T18 (Task 4).** `hs.Craft` refuses a part named `body`: the body has that fixed name in documents and errors.
- **T19 (Task 5). A validation wing with no flap has no command.** `validation/wings.py` gave each wing a servo `flap`, also with no flap, because the old `Vessel` asked for a servo. No command exists without a thing that it moves. So for the baseline crafts `rectangular` and `elliptic` 40 keys each go: the command order, the limits and the time constant of that servo, and the 36 `captive/moved` keys (each equal to its `captive/plain` twin: the angle never reached the lattice). The tool gets a mode `--remove CRAFT PREFIX... --ruling TEXT` that deletes keys of one craft, changes no value, checks each other key, and writes the craft, the prefixes, the count and the text to `tests/baseline/rulings.md`. Cost if wrong: 80 keys with no physics are gone.
- **T20 (Task 5).** An input of the linear model is keyed by the signal of the thing (a tuple of signals for a command over several things), as before, not by the command as design 7.2 says: the model has no actuator dynamics, so the angle stands for its command. Cost if wrong: a rename of the inputs.
- **T21 (Task 6).** A cross junction (a part that goes on past another part, with no end there) cannot be declared: the design has only `ends_on`. The part is cut in two parts and each end is declared; the gate `junction_clearance` says so. Open for Denis: a `crosses=` declaration.
- **T22 (Task 6).** One declaration makes a junction. When a declared end stands on an END of the other part (an L junction, two foils whose ends meet), that end of the other part is joined too, with no second declaration and no warning (a declaration from both sides would be a loop, which is refused). Cost if wrong: a person must declare both sides.

## The names (binding; each task builds its part)

```python
# Task 2
hs.Wrench(force_n, moment_nm, about_m, axes)      # frozen; .about(point_m) -> Wrench; .in_axes(axes) -> Wrench
hs.code_id() -> str                               # hash of the bytes of the source files of the package, one time for a process

# Task 3
hs.Solve(dt_s, reference_speed_ms, speed_range_ms, *, parts=None, step_ratio_limits=(0.5, 2.0),
         te_fraction=0.2, wake_length_m=None, wake_core=1.0, free_wake_m=0.0, density_kgm3=1025.0,
         tables=None, transition="tripped", viscosity_m2s=1.189e-6, engine="warp")
hs.PartMesh(chordwise, max_ring_aspect=4.0, tip_inset=0.25, least_strips=16)   # the fields of PartPlan
solve.part(craft_or_vessel, name) -> hs.PartMesh  # the given one, else the rule of MeshPlan.for_vessel of today
solve.with_part(name, **fields) -> hs.Solve
solve.mesh_id, solve.flow_id, solve.viscous_id -> str
hs.mesh(craft, solve), hs.mesh_unchecked(craft, solve), hs.build(craft, mesh, solve, *, device=None)

# Task 4
hs.Axes(forward, starboard, down)                 # signed axis words "+x" ... "-z"; hs.Axes.BODY = ("+x", "+y", "+z")
hs.Body(mass_kg, cg_m, gyradius_m=None, inertia_cg_kgm2=None)
hs.Craft(name, parts, *, body, axes=hs.Axes.BODY, actuators=())     # frozen; parts is a list or tuple
craft.part(name, kind=None); craft.parts -> tuple; craft.lifting_parts(); craft.id; craft.body

# Task 5
hs.Joint(name, at_m, axis, *, limits_deg=None, limits_rad=None, parent=None)   # .angle, .rate, .command
hs.Mount(name, at_m, rotation=None, *, parent=None)
hs.Flap(name, hinge_x_over_c, *, limits_deg=None, limits_rad=None, eta=(0.0, 1.0))  # .angle, .rate, .command
hs.Propeller(name, position_m, diameter_m, *, limits_revps, axis=(1, 0, 0), on=None, open_water=None)  # .speed, .command
hs.FirstOrder(name, drives, time_constant_s, *, limits=None)        # drives: one thing or several; .command
on=   # keyword of Foil, Strut, Pod, Propeller, PointMass, HeightRadar: a Joint, a Mount or None
sim.joint_load_of(joint)                                           # as today, by the joint

# Task 6
ends_on=   # keyword of Foil and Strut: {"first": other_part, "last": other_part}
shape.elements -> tuple[Element, ...]             # Element(name, eta_from, eta_to); typed: one, the name of the part
shape.breaks -> tuple[Break, ...]                 # typed: none
result.loads.element(part_name, element_name)     # the wrench of the strips of the element

# Task 7
craft.ids -> hs.CraftIds(shape, mechanism, mass, propulsion, sensors, actuation, whole)
```

## Review Focus

1. A number that moves with no key in the baseline: a trim, a time march, a linear model, a joint load or a static load of a craft that is not in the sim keys of Task 1. The task reviews compare the moved expressions; the tests of the sim keep their bands.
2. A value that changes its last bit at a new constructor: degrees to radians, radii to inertia, a place of a child joint (`child - parent`), -0.0 under an axes map.
3. An order that changes: commands, columns of the linear model, frames, groups of the layout, the parts in a document.
4. A thing with no actuator, an actuator on several things, a limit of an actuator outside the travel (refused), two actuators on one thing (refused), a thing in no part of the craft (refused): each has a test, because no typed craft of today has one.
5. A junction that is declared and too far (refused with the distance), an end that is near and not declared (a warning that names both parts), a declared end on a part with a corner near the place: each has a test.
6. A stale saved project: a test loads each saved project and compares it with its `define.py`.

---

### Task 1: The baseline sees the simulator, and a task can change named keys only

**Files:**
- Create: `tests/baseline/adapter.py`, `tests/baseline/update.py` (or the `--update` mode of `record.py`), `tests/baseline/test_update_tool.py`
- Modify: `tests/baseline/record.py`, `tests/baseline/crafts.py`, `tests/baseline/test_typed_crafts.py`, `tests/baseline/typed_crafts.json` (new keys only)

**Interfaces:**
- Produces: `tests/baseline/adapter.py`: the ONE module that names the objects that later tasks replace (how a craft and its settings are made, meshed, built, described, saved; how a servo, a shaft, a joint are found by a neutral name). Later tasks edit the adapter and `crafts.py`, not the recorder. `pixi run python -m tests.baseline.record --update PREFIX [PREFIX ...]`: writes again only the keys whose path (after the craft name) starts with a given prefix, and fails with the list when another key differs, is new or is gone; `--add` writes only new keys and fails when an old key differs.

Inventory: H.1, H.2, G.3 row 1, B.1.

- [ ] **Step 1:** move each call of an object of the definition, the plan and the config in `record.py` behind `adapter.py`. The recorder then gives the same 8258 keys (run `tests/baseline`, default marks and `cad_slow`).
- [ ] **Step 2:** new keys, made by the code of this commit (no reader has moved): for `reference_boat` and `user_boat` a trim on the reference engine at the speed and the trim problem that an existing test uses (`tests/trim_craft.py`), 5 steps of `advance` from that trim with a command step, the linear model at the trim, `joint_load_of` of each jointed servo at 2 times; for `saved_minipoc` the trim with its ties if one reference-engine trim takes less than 3 minutes (measure; else the captive keys of today stay its cover and the report says so); for `saved_minipoc`, `two_masses` and `user_boat` the static loads of the masses at set joint angles; one `actuator_step` with a command outside the limits; the propulsion wrench at a set speed. Name each sim key by the neutral name of the adapter (the old servo or shaft name), so that Task 5 renames nothing.
- [ ] **Step 3:** `--add` and `--update`; tests of the tool on a small made-up file: a prefix is written again; a key outside the prefixes that differs fails with its path; a key that is new or gone outside the prefixes fails.
- [ ] **Step 4:** run the new keys two times in two processes (same file); run `tests/baseline` with all marks; lint and type gates; commit. Report the time of each craft and of the whole recorder.

### Task 2: `hs.Wrench` and the code id

**Files:** `src/hydrosandbox/sim/` (`statics.py`, `linearize.py`, `propulsion.py`, `appendages.py`, `advance.py`), a new module for the wrench (layer of `sim` or lower, the task picks and adds the line in `LAYERS` if it is a new top component), `mesh/mesh.py`, `sim/simulator.py`, `export/rhino.py`, `_version.py` users, `case/result.py`; tests.

**Interfaces:** Produces `hs.Wrench`, `hs.code_id()`; each `made_by` holds the code id in the place of `__version__`.

Inventory: A.3, H.13, E.1.

- [ ] **Step 1:** tests of `hs.Wrench` first: `about` (the moment moves by `r x F`, to 1e-15 on made numbers and exactly on integers), `in_axes` with a signed permutation (exact), a round trip, the refusal of two wrenches in different axes added together.
- [ ] **Step 2:** the four class (a) sites and the four class (b) terms of `sim/` (inventory A.3) use the wrench with the same operand order as today. The solver kernels stay.
- [ ] **Step 3:** a result of a case gives each wrench about the centre of gravity and in body axes (T12; the axes of the file come in Task 4 with `hs.Axes`).
- [ ] **Step 4:** `hs.code_id()`; each `made_by` (mesh, trim, result, the Rhino text) holds it. Tests: two calls give one value; a changed byte in a copy of the package gives another value (test on a temporary copy of two files, not on the package).
- [ ] **Step 5:** `tests/baseline` gives exactly 0 with no update but for keys that hold `made_by` text if one does (then `--update` on that prefix only, named in the report). Run the test files of `tests/sim` and `tests/case` that cover the changed modules; gates; commit.

### Task 3: `hs.Solve`

**Files:** `src/hydrosandbox/mesh/plan.py`, `sim/config.py`, `sim/simulator.py`, `sim/engines.py`, `mesh/mesh.py`, `mesh/gates.py`, `project/` (the saved `solve.json` in the place of `mesh_plan.json`), `describe.py`, `cli/`, about 16 source files; about 65 test files; the two `define.py`; scripts; `examples/`; `tests/baseline/adapter.py`.

**Interfaces:** Produces the Task 3 block of "The names". Deletes `MeshPlan`, `PartPlan`, `Config`, `Lattice`, `Viscous`.

Inventory: A.2, G.2 item 1, H.16.

- [ ] **Step 1:** tests of `hs.Solve` first: each default of inventory A.2; `solve.part(craft, name)` gives the values of `MeshPlan.for_vessel` of today for the reference boat (chordwise from the mean chord, the speed and the step; 16 strips for a foil, 8 for a strut) and the given `hs.PartMesh` when one is given; the three ids: a change of `wake_core` changes the flow id only; of `transition` the viscous id only; of a `chordwise` the mesh id only; of `dt_s` the mesh id and the flow id (T11); `engine` is in the flow id, the device in none.
- [ ] **Step 2:** replace and delete; move each caller. A saved project holds `solve.json`; save the two projects again.
- [ ] **Step 3:** baseline: `--update` for the prefixes `ids/plan`, `describe/mesh_plan` only; the keys `plan/*` (the values of each part) stay exactly 0 through the adapter (`solve.part`).
- [ ] **Step 4:** run `tests/mesh`, `tests/sim`, `tests/case`, `tests/project`, `tests/solver` (default marks), `tests/baseline`, `tests/test_describe.py`, `tests/test_readme.py`, the vessel tests; gates; commit.

### Task 4: `hs.Craft`, `hs.Body`, `hs.Axes` (body axes only)

**Files:** `src/hydrosandbox/definition/` (`vessel.py` becomes `craft.py`; `parts.py`), `project/document.py`, `project/project.py`, delete `project/typegen.py` and the command `hs project types`, about 25 source files; about 100 test files (the tuple classes of parts in `tests/helpers.py`, `built_crafts.py`, `flight_craft.py`, `trim_craft.py`, `baseline/crafts.py`, `definition/reference.py`, `validation/wings.py`); the two `define.py`; scripts.

**Interfaces:** Produces the Task 4 block. `hs.Craft` still takes `Servo`, `Shaft` parts and `frames=` (a `FrameTree`) in this task: Task 5 removes them. Deletes `hs.Vessel`, the tuple class of parts, `hs.RigidBody`, `typegen`.

Inventory: A.1, G.2 item 2, H.5, H.12, H.19.

- [ ] **Step 1:** tests first: `craft.part(name)`, with a kind, a name that is not there (the refusal lists the nearest names), two parts with one name, a body that is missing, `hs.Body` from radii equals the inertia `mass * r * r` bit for bit and both forms given is refused; `hs.Axes.BODY` gives the craft back with no copy of a part.
- [ ] **Step 2:** replace and delete; `vessel.parts.<name>` becomes `craft.part("<name>")` (with a kind where the type checker needs it). The test helper class `Craft` of `tests/trim_craft.py` gets another name.
- [ ] **Step 3:** the document of a craft (no tuple fields; the parts in list order; the body apart); save the two projects again.
- [ ] **Step 4:** baseline: `--update` for `ids/vessel`, `describe/vessel`, `describe/parts` only; if a part document changes (it should not), also `import/deviation/*/part_id`, with the reason.
- [ ] **Step 5:** run the test files that the change touches (most of the default tier; run each folder one time); gates; commit.

### Task 5: Joints, mounts, named flaps, propellers, actuators

**Files:** `definition/parts.py`, `definition/frames.py`, `definition/craft.py`, `handles.py`, `sim/actuators.py`, `sim/advance.py`, `sim/trim.py`, `sim/linearize.py`, `sim/linear.py`, `sim/simulator.py`, `sim/propulsion.py`, `solver/layout.py`, `export/scene.py`, `describe.py`, `project/document.py`, about 15 source files; about 45 test files; the two `define.py`; scripts.

**Interfaces:** Produces the Task 5 block. Deletes `hs.Servo`, `hs.Shaft`, the `FrameTree` builder (`fixed`, `revolute`), `frame=`, `hs.Frame`/`hs.BODY` in the user surface, the exported record `Joint` of today (T16).

Inventory: B (all), C.1, C.2, H.4, H.6 to H.10, H.17, H.20 to H.22.

- [ ] **Step 1:** tests first, each case of Review Focus 4, and: a joint under a parent has its place in the axes of the craft (a child at the place of its parent gives the relative place (0, 0, 0) exactly); a mount with a rotation carries a pod as the fixed frame of the user boat does today; `limits_deg` and `limits_rad` (T7); the order of the commands and of the frames (T9); the command names (T5); the clip (T6): a command outside the travel gives the state of today.
- [ ] **Step 2:** build and replace. Each typed craft: a joint takes the name of its old servo, an actuator `hs.FirstOrder(<old name>, drives=<thing>, time_constant_s=<old>)` for each old servo and shaft, in the old order; a propeller keeps its own name, so `shaft_port.speed` becomes `prop_port.speed` and `shaft_port_cmd` becomes `prop_port_cmd` where the craft has these names (a rename; the values stay).
- [ ] **Step 3:** state, command, trim unknowns, columns of the Jacobian and of the linear model, joint loads: keyed as design 7.2 and T5 say. The ties of a trim problem stay.
- [ ] **Step 4:** save the two projects again. Baseline: `--update` for `describe/frames`, `describe/controls`, `describe/signals`, `describe/parts`, `ids`, `import/deviation` part ids only. The sim keys of Task 1 stay exactly 0 (the adapter finds each thing by its neutral name).
- [ ] **Step 5:** run `tests/sim`, `tests/definition`, `tests/solver` (default marks), `tests/export`, `tests/project`, `tests/case`, `tests/baseline`, the vessel tests, `tests/test_describe.py`, `tests/test_flight.py`, `tests/test_user_boat.py`; gates; commit.

### Task 6: Declared junctions, elements, breaks

**Files:** `mesh/junctions.py`, `mesh/mesh.py`, `mesh/lattice.py`, `mesh/gates.py`, `definition/shape.py`, `definition/typed_shape.py`, `definition/parts.py`, `case/result.py`, `describe.py`; about 15 test files; each craft with a junction (`tests/helpers.py` `tee`, `tip_plates`, `user_boat`; `definition/reference.py`; `tests/built_crafts.py`; `tests/baseline/crafts.py` `hard_part`; the two `define.py`).

**Interfaces:** Produces the Task 6 block. Deletes `junction_stations`, `junction_ends` and the rule that picks the other part by the count of crossings.

Inventory: D (all; D.3 is the list of the junctions that the declarations must give), H.14, H.15. Design 6.3, 6.4, 6.2 (hard points).

- [ ] **Step 1:** tests first: each case of Review Focus 5; the place rule of 6.3 (nearest corner, break or own station within 5 % of the end chord, else the nearest station line); a typed part has one element with its name and no break; the loads of the one element of a part equal the loads of the part; T15.
- [ ] **Step 2:** build; give each craft its `ends_on` by inventory D.3; the kitefoil mast stays undeclared (T13). The hard points of the lattice and the stations of the loft of the mesh hold the breaks of the shape, and no strip crosses a break (design 6.2, 6.4): a typed part has none, so test this with a small shape class made in the test (a `TypedShape` subclass that gives one break and two elements).
- [ ] **Step 3:** the tests that change by T13: rewrite them with the new expected value and its reason. No other expected value changes.
- [ ] **Step 4:** save the two projects again. Baseline: `--update` for `ids`, `import/deviation` part ids, `describe/parts` only. Each key of `shape/*/hard_points`, `mesh/*` and `layout/*` stays exactly 0: this is the proof that the declared junctions land on the places of today (design section 12, last risk).
- [ ] **Step 5:** run `tests/mesh`, `tests/definition`, `tests/sim/test_appendages.py`, `tests/case`, `tests/baseline`, the vessel tests, `tests/test_describe.py`; gates; commit.

### Task 7: One id for each layer

**Files:** `definition/craft.py`, `project/document.py`, `mesh/mesh.py`, `sim/simulator.py`, `export/scene.py`, `reference/distances.py`, `project/project.py`; about 15 test files.

**Interfaces:** Produces `craft.ids`. A mesh records the shape id, the mesh id of the solve and the code id; `build`, the scene and the distances compare the layer that they read. Deletes `Mesh.vessel_id` and each guard on the whole-craft id.

Inventory: E (all), H.24, H.25. Design 6.6.

- [ ] **Step 1:** tests first: for each layer, one edit that changes its id and no other layer id (a section, a joint limit, a mass, an open-water curve, a radar, a time constant); the id is computed one time for a craft object; a mesh of a craft is accepted by `build` for a craft that differs in a mass only, and refused for a craft that differs in a section; the command map is in the mechanism id (T5).
- [ ] **Step 2:** build; move each reader of inventory E.1 to its layer.
- [ ] **Step 3:** baseline: `--update` for `ids`, `describe/*/id` only.
- [ ] **Step 4:** run `tests/project`, `tests/mesh/test_mesh.py`, `tests/sim/test_simulator.py`, `tests/export`, `tests/reference`, `tests/baseline`; gates; commit.

### Task 8: `hs.Axes` for a file that is not in body axes

**Files:** `definition/craft.py`, a new `definition/axes.py`, `definition/parts.py`; tests.

**Interfaces:** `hs.Craft(axes=hs.Axes(...))` turns each place, direction, axis and inertia of each part, of the body, of each joint and mount to body axes when the craft is made (inventory C.3 lists each argument). `craft.part(name)` gives the part in body axes. A result gives each wrench also in the axes of the file (`wrench.in_axes(craft.axes)`).

- [ ] **Step 1:** tests first: an axes map that is not a rotation (a mirror) is refused; each argument of inventory C.3 is turned (one test for each kind: place, direction, inertia, radii); the craft `hard_part` written in CAD axes (x forward, y to port, z up; each number turned by hand in the test file) gives the lattice nodes, the loft points and the named points of the `hard_part` of today, bit for bit; the default axis of a propeller and the boresight of a radar are body directions when they are not given.
- [ ] **Step 2:** build, by index and sign. `hs.Axes.BODY` stays a no-op.
- [ ] **Step 3:** `tests/baseline` gives exactly 0 with no update. Run `tests/definition`, `tests/baseline`; gates; commit.

### Task 9: The saved project in its final form, the measure, the documents

**Files:** `project/project.py`, the two `define.py`, the two project folders, `tests/oracle.py` (`KEY_PATHS`), `README.md`, `docs/` (not `docs/superpowers/`), docstrings.

- [ ] **Step 1:** a saved project holds the craft, the solve settings, the import report and the binding in their new form; `Project.id` is the whole-craft id (T17). The test of Review Focus 6 for both crafts (the kitefoil one under `cad_slow`).
- [ ] **Step 2:** `command grep -arn` over `src tests scripts vessels examples docs README.md` (not `docs/superpowers/`) for each deleted name (`Vessel`, `RigidBody`, `MeshPlan`, `PartPlan`, `Config(`, `Lattice`, `Viscous`, `Servo`, `Shaft`, `FrameTree`, `frame=`, `junction_stations`, `junction_ends`, `typegen`, `vessel_id`, `__version__` in a `made_by`): no call is left; each text is right.
- [ ] **Step 3:** the measure of design section 12 (ruling S6 of stage 1): the time to make the ids of the MiniPOC craft (first ask and second ask), to save each project, and to make the 36 stored reference results again; one run each; in the report.
- [ ] **Step 4:** run `tests/project`, the vessel tests, `tests/baseline` with all marks, `tests/test_readme.py`; gates; commit.

## After the tasks (the controller)

- The whole core tier one time on the final tree, and `pixi run test-cad` one time, each under the memory cap.
- The final review of the whole stage, one fix wave, a scoped re-review.
- The block "Results of stage 2" in the design.
