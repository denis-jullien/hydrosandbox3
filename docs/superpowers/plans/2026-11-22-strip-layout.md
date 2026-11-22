# Strip Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The lattice of a lifting part has strips of one width between hard points (ends, flap ends, kinks, junctions); section stations give the shape only; a foil has 16 strips or more.

**Architecture:** The mesher finds the junction stations of the vessel once (`mesh/junctions.py`) and gives them to `lattice()`. `_spanwise` lays the strips from the hard points; `PartPlan.least_strips` adds a strip limit. The loft keeps each section station. The solver is not changed.

**Tech Stack:** Python 3.14, numpy only in the package, pixi, pytest, ruff, basedpyright.

**Spec:** `docs/superpowers/specs/2026-11-19-simulator-design.md`, section 19.13 (binding; 19.11 and 19.12 are the state before). A scratch prototype of the rule is in `~/claude-scratch/2026-11-22/free-tip/proto.py` (with `craft16.py`, `craft_loads16.py`, `part_loads.py`, `elliptic.py`): it is not project code and it has no tests; read it as an example of the algorithm, then write the code from the spec and the tests of this plan.

## Global Constraints

- pixi is the only package manager. Python 3.14. The package imports numpy and the standard library only. No new dependency.
- Body axes: +x forward, +y starboard, +z down. SI units; a field name carries its unit. Angles in radians.
- Do not invent physics. Each rule and each threshold in this plan names its source or says that it is a mesh guard with no source (design 19.13). Where the plan gives no source for a number you need, stop and report; do not choose one.
- Refactors delete the old surface and move the callers in the same commit. No shim.
- A band is hard. If a band fails, report the numbers. Do not change a band, a resolution, a wake length, `te_fraction`, `tip_inset` or `least_strips` to pass, and do not add an expected-failure mark.
- A gate of a saved craft that fails after a change is reported with its table. Do not change a gate limit or a plan value of a saved craft to pass.
- `src/hydrosandbox/solver/` is not changed by this plan. If a task seems to need a change there, stop and report.
- A refused input raises an `HsError` subclass that names each wrong key, the nearest name and the declaration site, as in stage 1.
- Comments, docstrings, error texts and reports: Simplified Technical English. Ruff E501 is on for `src`, `scripts`, `vessels`, `examples`.
- Commits: stage by path, one line (subject plus load-bearing facts and numbers), no co-author line. Never stage a file of `.trail/` and never run `trail note`.
- Each task ends with `pixi run test`, `pixi run lint` and `pixi run typecheck` clean. Tasks 2 to 4 also run `pixi run test-validation`. Task 2 also runs `pixi run test-cad`. At the end of Task 2 the four tests of the oscillating wing may fail on their stale check only (the mesh plan id of the test wing changes; Task 3 makes the reference file again); each other band must pass.
- A long run (more than 9 minutes) is started detached with a log file and an exit-code file, and the wait is a foreground command that blocks on the exit-code file. Never end a turn to wait for a notice.
- Large or lasting scratch files go to `~/claude-scratch/2026-11-22/strip-layout/`, not to `/tmp`.

## Review Focus

1. A flap that is narrower than the free tip width (it gets no strip): the mesher refuses it and names the flap ends. Task 2.
2. A part plan with `tip_inset` 0 and a hard point close to an end: no short-end rule; the gate `ring_min_width` names the two hard points. Task 2.
3. A turn of the leading-edge line just below and just above 30 degrees; the root of a swept wing with an odd strip count has a ring edge at the root. Task 2.
4. Two parts whose ends meet (no inner section touches): no junction station; a part that goes on past another with a section on it: each of the two gets a station. A vessel with one lifting part. Task 1.
5. `least_strips` that is not an integer, below 1, or that needs more than `STRIP_LIMIT` strips: refused with the field name; the document of a plan keeps it. Task 2.

---

### Task 1: Junction stations

**Files:**
- Create: `src/hydrosandbox/mesh/junctions.py`
- Test: `tests/mesh/test_junctions.py`

**Interfaces:**
- Produces: `junction_stations(parts: Sequence[LiftingPart]) -> dict[str, tuple[float, ...]]` and the constant `JUNCTION_FRACTION = 0.05`. For each part name: the `eta` (increasing) of each inner section station that a section station of another part of `parts` touches. A part with no such station has an empty tuple. Task 2 calls it in `mesh_unchecked` and gives each tuple to `lattice(part, plan, junctions=...)`.

- [ ] **Step 1: Write the failing tests** in `tests/mesh/test_junctions.py` (use `hs.reference_boat()`, the saved craft of `vessels/*/project` through `hs.Project.load`, and small hand-made parts as `tests/helpers.py` does):
  - reference boat: `front_foil` -> `(0.5,)`, `elevator` -> `(0.5,)`, the strut and the rudder -> `()`;
  - MiniPOC: `front_foil` has two stations, at the `eta` of its sections 1 and 3 (0.2656 and 0.7344 to 4 digits), each elevator `(0.5,)`, struts and rudders `()`; kitefoil: each part `()`;
  - a strut whose foot is 0.04 x the foil chord away from a foil section (along the span of the foil) -> a station; 0.06 x -> none (`JUNCTION_FRACTION`);
  - two foils whose end sections meet -> `()` for each (an end is not an inner station);
  - a cross junction: a part with an inner section on an inner section of another part -> each gets its station;
  - one lifting part -> `{name: ()}`; an empty sequence -> `{}`.
- [ ] **Step 2: Run them; they fail** (`pixi run pytest -q tests/mesh/test_junctions.py`: import error).
- [ ] **Step 3: Implement** (design 19.13, item 1). The mean line of a section station is `mean_surface(part, eta_k, x)` with `x = linspace(0, 1, 17)`. Station `k` (inner) of part A is a junction when, for a station `m` (any, ends included) of another part B, the smallest distance from the 17 points of B's line to the polyline of A's line is `<= JUNCTION_FRACTION * A.sections[k].chord_m`. The module docstring says: the lattice is in body axes at zero joint angles; 0.05 is the fraction of the gate `junction_clearance`, a mesh guard with no source; a part that meets another where the other has no section gets no station (the gate `junction_clearance` reports it).
- [ ] **Step 4: Run the tests; they pass.** Then `pixi run test`, `pixi run lint`, `pixi run typecheck`.
- [ ] **Step 5: Commit.**

### Task 2: The strip layout in the mesher; the saved craft written again

**Files:**
- Modify: `src/hydrosandbox/mesh/plan.py`, `src/hydrosandbox/mesh/lattice.py`, `src/hydrosandbox/mesh/mesh.py`, `src/hydrosandbox/mesh/gates.py`, `docs/interface.md` (made by `scripts/interface_summary.py`), `vessels/minipoc/project/mesh_plan.json`, `vessels/kitefoil/project/mesh_plan.json`
- Test: `tests/mesh/test_lattice.py`, `tests/mesh/test_plan.py`, `tests/mesh/test_gates.py`, `tests/mesh/test_loft.py`, `tests/project/test_document.py`, `tests/vessels/*`, `tests/sim/test_simulator.py`, `tests/helpers.py`, and each other test that pins a strip count or a value of a craft

**Interfaces:**
- Consumes: `junction_stations` (Task 1).
- Produces:
  - `PartPlan(chordwise, max_ring_aspect=4.0, tip_inset=TIP_INSET, least_strips=LEAST_STRIPS)` with `LEAST_STRIPS = 16` in `mesh/plan.py` (`walree1999` §3.2); `MeshPlan.with_(part, *, ..., least_strips=None)`; `MeshPlan.for_vessel` gives `least_strips` 16 to a `Foil` and 1 to a `Strut`.
  - `lattice(part: LiftingPart, plan: PartPlan, *, junctions: Sequence[float] = ()) -> LatticeMesh`.
  - `KINK_RAD = math.radians(30.0)` and `MIN_WIDTH_FRACTION = 0.1` in `mesh/lattice.py` (the gate module imports the second; its private copy is deleted).
  - `hard_points(part, flaps, junctions) -> tuple[float, ...]` in `mesh/lattice.py` (public: the gate `ring_min_width` uses it).

- [ ] **Step 1: `PartPlan.least_strips`.** Tests first in `tests/mesh/test_plan.py` and `tests/project/test_document.py`: default 16; `True`, `0`, `-1`, `2.5`, `"8"` refused with the field `least_strips`; `numpy.int64(8)` accepted; `with_(part, least_strips=8)`; `for_vessel` gives a foil 16 and a strut 1; a plan document keeps the field (round trip, and a document without the field reads as 16). Follow the rule of `FORMAT_VERSION` in `src/hydrosandbox/project/document.py` (read its docstring) and say in the report what it asks for here.
- [ ] **Step 2: Tests of the layout** in `tests/mesh/test_lattice.py`. Each expected `eta` is made from the formulas of design 19.13 in the test, not copied from a run. A straight foil of span 1.0 m, chord 0.1 m, `chordwise=4` unless a case says other:
  - sections are not ring edges: sections at y = -0.5, -0.2, 0.1, 0.5, `least_strips=8`, `max_ring_aspect=100` -> `eta == (0.25 + arange(9)) / 8.5`;
  - the least strip count: the default plan -> 16 strips, `w = 1 / 16.5`; `least_strips=1`, `max_ring_aspect=4` -> 10 strips (`w = 1 / 10.5 <= 0.1`);
  - a flap end is a ring edge: flap from `eta` 0.3 to 0.7 -> 0.3 and 0.7 are in `eta`, each of the three segments has strips of one width, and `lat.flap` marks the strips between them;
  - a junction is a ring edge: `junctions=(0.3,)` -> 0.3 in `eta`; `junctions=(0.0,)`, `(1.0,)` and a value nearer than `SAME_ETA` to a flap end add no point;
  - a kink: a wing with its root section at y = 0 and a sweep that turns the leading-edge line by 31 degrees at the root, 5 strips asked by the limits -> 0.5 is in `eta`; with a turn of 29 degrees -> one segment (0.5 is not a station when the count is odd);
  - short end segment, kept: flap from `eta` 0.04 to 0.5, `least_strips=1`, `max_ring_aspect=4`: the first station is `tip_inset * w_next` from the tip (`w_next` the strip width of the segment 0.04 to 0.5), the second is 0.04;
  - short end segment, left out: flap from `eta` 0.02 to 0.5: 0.02 is not a station, the first segment is 0 to 0.5 with one free tip, and the first strip is a flap strip;
  - the same two cases at the other end (flap to 0.96 and to 0.98), and a part listed from starboard to port gives the mirrored stations;
  - `tip_inset=0` with a hard point at 0.02: the stations start at 0, 0.02 (no short-end rule);
  - a flap from `eta` 0 to 0.01 gets no strip: refused (`InvalidDefinition`), the text names the flap ends and the free tip width;
  - more strips than `STRIP_LIMIT` by `least_strips` -> the refusal of today.
- [ ] **Step 3: Implement the layout** in `_spanwise` (design 19.13, items 1 to 4). Hard points: 0, 1, each flap end, each kink (inner section `k` where the angle between the leading-edge segments `k-1 -> k` and `k -> k+1`, 3-D unit vectors of `section.le_m`, is above `KINK_RAD`), each junction; two points nearer than `SAME_ETA` are one. Strip limit of the part: `min(max_ring_aspect * mean ring chord, span length / least_strips)`. Then the short-end rule of item 4, at each free end, in a loop: a hard point that is left out is removed and the counts are made again. After the layout, each flap must own one strip or more. Keep the refusal for `STRIP_LIMIT`. `lattice()` takes `junctions`. Delete what the new rule does not use. Module docstring of `lattice.py`: the section "Spanwise edges" is written again from design 19.13 with its sources and the two mesh guards.
- [ ] **Step 4: Loft stations and the mesh.** `mesh_unchecked` calls `junction_stations(vessel.lifting_parts())` once and gives each part its tuple. `_loft_eta(part, lat)` returns the union of the section stations of the part, the lattice stations and the two tips (two values nearer than `SAME_ETA` are one; a station nearer than `SAME_ETA` to a tip is the tip). Tests in `tests/mesh/test_loft.py`: a bent part meshes with strips across its bends; the loft has each section station.
- [ ] **Step 5: Gates.** `ring_min_width` takes its break points from `hard_points` (the mesh gives it the junctions); its messages say "hard point (an end, a flap end, a kink or a junction)". The message of `junction_clearance` for a collocation point next to a ring edge says: the other part has no section where this part meets it (a ring edge is made at a section that another part touches). Tests in `tests/mesh/test_gates.py`: a strut that stands on a foil at a section -> pass; the same strut moved to where the foil has no section -> the gate fails with the new text.
- [ ] **Step 6: The saved craft.** Write the two `mesh_plan.json` again in the way commit `9ab845a` did (the plan values come from `MeshPlan.for_vessel`; the vessel documents and the import reports must stay byte-equal). Run `pixi run python examples/saved_craft.py` and put the two gate tables and the ring layout of each part in the report. Expected from the prototype: MiniPOC 172 rings (front foil 18 x 4 with end strips of 6.8 mm, elevators 16 x 2, struts 4 x 3, rudders 3 x 2); kitefoil 195 (front wing 16 x 4, stabiliser 18 x 3, mast 11 x 7); reference boat 139 (front foil 16 x 4, elevator 16 x 3); all gates pass. A difference from these counts is not a fault by itself: explain it. A gate that fails: stop and report with the table.
- [ ] **Step 7: The tests that pin a count or a value** (`tests/vessels`, `tests/sim/test_simulator.py`, `tests/test_describe.py`, `tests/test_user_boat.py`, `tests/definition`, `tests/validation/test_wings.py` and others that fail). A test of the mesher keeps its intent; a hand-made plan that needs an exact count gets `least_strips=1`. A pinned value of the reference boat moves with its lattice (71 -> 139 rings): check each new value for sense before you pin it (sign rule: `F_body[0] < 0` for a forward-moving boat at zero incidence), and list old and new in the report. The two builders of `src/hydrosandbox/validation/wings.py` have tests in the default suite (`tests/validation/test_wings.py`): do Steps 1 and 2 of Task 3 (the builders and their tests) in this task, by the text of Task 3. The two scripts are Task 3: in this task give their part plans `least_strips=1` only where a default-suite test needs it, and say so. Give the wall time of `pixi run test` before and after (55 s before); if it is above 120 s, name the slowest tests in the report and do not thin the tests.
- [ ] **Step 8: `docs/interface.md`, README** (the paragraphs on the mesher: ring edges, least strip count, the short end segment, with the sources and the two mesh guards; the old text on break points at the sections is deleted). Lint, type check, `pixi run test`, `pixi run test-validation` (report each band value; the bands of the rectangular wings must not move if their plans kept their strips; the four tests of the oscillating wing may fail on the stale check only, see Global Constraints), `pixi run test-cad`.
- [ ] **Step 9: Commit** (the code and tests in one commit; the saved craft in it).

### Task 3: Test wings, bands and the reference file

**Files:**
- Modify: `src/hydrosandbox/validation/wings.py`, `scripts/validate_stage2a.py` (the 2-D stand-in and the settings of the oscillating wing), `scripts/crosscheck_ptera.py`, `tests/validation/data/stage2a_reference.json` (made by `--unsteady`)
- Test: `tests/validation/test_wings.py`, `tests/validation/test_steady_bands.py`, `tests/validation/test_unsteady_bands.py`, `tests/validation/test_reference_script.py`

**Interfaces:**
- Consumes: Task 2.
- Produces: `rectangular(...)` and `elliptic(...)` with the same arguments as today.

- [ ] **Step 1: `rectangular`** (done in Task 2 with Step 2; in this task, read the two builders and their tests against this text and complete what is missing). Its part plan has `least_strips=1`, so `spanwise` gives the count (`max_ring_aspect` from the strip width, as today). Tests: for `spanwise` 8, 16, 32, with and without sweep, `tip_inset` 0 and 0.25: the stations are those of today (`(d + arange(M + 1)) / (M + 2 d)`); a swept wing has a station at 0.5 (the root is a kink at 45 degrees of sweep; say in the docstring what a small sweep does).
- [ ] **Step 2: `elliptic`** (design 19.13, item 6). `2 * spanwise + 1` sections uniform in the angle `asin(2 y / b)` from `-asin(0.995)` to `+asin(0.995)`, each with the chord of the ellipse; part plan `tip_inset` as given, `least_strips=spanwise`, `max_ring_aspect` from the strip width `span length / spanwise` so that the count is `spanwise`. The docstring says: the sections give the shape, the mesher lays the strips; a strip width is a length along the leading-edge line, so the strips are narrower in y near the tips; the end at 0.995 is kept (design 19.12). Tests: the strip count is `spanwise`; the first station is `tip_inset * w` from the end; the gates pass through `hs.mesh`.
- [ ] **Step 3: The 2-D stand-in, the Ptera wing** keep one strip and the lattice of today: `least_strips=1`. Check: record items 3, 4, 5 and 7 are not run in this task; the default-suite tests of the scripts pass.
- [ ] **Step 4: Bands.** `pixi run test-validation`. The rectangular bands and the 2-D bands must give the values of design 19.12 (chordwise -0.19 % / -0.44 %, spanwise -0.28 % / -0.54 %, AR 4 -0.64 % / -0.23 %, 2-D at most +1.05 % and +0.53 degrees, Wagner +2.18 %) to the digits shown; the elliptic band moves (prototype: -1.71 %, +0.90 %; band 3 %). Update the docstrings of the band tests (the layout text), not a limit.
- [ ] **Step 5: The reference file.** The mesh plan id of the oscillating wing changes when its part plan has `least_strips=1`, so the stale check fails: run `pixi run python scripts/validate_stage2a.py --unsteady` (about 11 minutes: detached with a log and an exit-code file, wait in the foreground). The four harmonics must be equal to the committed file to 10 digits; a difference is a fault: stop and report. Then `pixi run test-validation`: 19 passed, the eight differences of design 19.12 unchanged.
- [ ] **Step 6: Lint, type check, `pixi run test`, commit.**

### Task 4: The record made again; README; results in the design

**Files:**
- Modify: `scripts/validate_stage2a.py`, `docs/validation/stage2a.json`, `docs/validation/stage2a.md` (made by the script), `tests/validation/test_record_page.py` (if a new item needs it), `README.md`, `docs/superpowers/specs/2026-11-19-simulator-design.md` (new section 19.14)

**Interfaces:**
- Consumes: Tasks 1 to 3.

- [ ] **Step 1: New record item `layout`** (item 11, one section of the page with one table): each saved craft, captive at 6 m/s and 2 degrees (the case of item 6), with its saved plan and with the strips 2, 4 and 8 times finer on each lifting part (`max_ring_aspect` divided and `least_strips` multiplied by the factor): rings, total Fx, Fz, My, and each against the second-order value of the two finest (`v8 + (v8 - v4) / 3`). The page says that the fine value of a moment is not well converged when the two finest differ by more than 2 %. `RECORD_ITEMS` gets `layout`.
- [ ] **Step 2: Run the record** (`pixi run validate-2a --record`, about 20 minutes or more with the reference boat at 139 rings: detached, wait in the foreground; no other heavy run at the same time). Then `pixi run -e crosscheck crosscheck-ptera`. Items 3, 4, 5 and 7 must be equal to the committed record to 10 digits (stop and report if not). `pixi run test-validation` and `pixi run test` after.
- [ ] **Step 3: Before / after table in the report** (the record of `git show main:docs/validation/stage2a.json` against the record now): items 1, 2 and 10 (must not move: the rectangular wing kept its lattice), item 6 (rings, total wrench and step time of each craft), items 8 and 9 (reference boat: rings, default wake against captive, wake crossing), item 11. Rewrite "What the record says about the working resolution" from the new values.
- [ ] **Step 4: README**: the validation section and the limits: the strip layout in one paragraph with its sources and the two mesh guards; the new ring counts; item 11; the kept limits (junction with no model, strut rule, wake length, wake crossing, flap effectiveness).
- [ ] **Step 5: Design section 19.14 "Results of the strip layout"**: the measured table of each band, the ring layouts and gate results of the three craft, item 11, the before / after values in short, each plan correction found in the run, and what stays open. Do not edit 19.10 to 19.13.
- [ ] **Step 6: Pictures**: the lattice of the MiniPOC and of the kitefoil (iso and top, ring edges shown, coloured by `gamma` of the captive case of item 6), as PNG in `~/claude-scratch/2026-11-22/strip-layout/pictures/`; look at each.
- [ ] **Step 7: Lint, type check, commit** (the script, tests, record and README in one commit; the design text in a second commit).
