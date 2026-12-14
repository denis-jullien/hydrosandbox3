# A health line as data: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to
> implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status.** APPROVED by Denis 2026-12-14 ("yes": the plan with the frontier rule and the
rulings H1 to H6). The way to build it: subagents, the whole tiers one time, the merge on his
word (question 21 of the design). Branch
`health-line`, worktree `~/claude-scratch/2026-12-14/health-line-sdd/worktree`, ledger
`~/claude-scratch/2026-12-14/health-line-sdd/progress.md`.

**Goal:** A health line is a record from the place where its condition is found, the text of a
result is made from the records at one place, and no code reads its own text back; with no
change of a physics number.

**Architecture:** A new layer-0 module `hydrosandbox/health.py` holds the record (`HealthLine`,
`Kind`, `Group`), the grouping by condition and the one text function with the step words. The
code that finds a condition makes a record there (the two solvers, the wrappers, the host). A
march and a flight step stamp the lines of a step with its number. Each public result stores
`health_lines` and gives `health` (text) as a value made on read. The four grouping rules, the
five places that remove repeats by text and the six parse places are deleted.

**Tech stack:** Python 3.14, NumPy, Warp (GPU engine), pytest, basedpyright, ruff, pixi.

**Spec:** section 19.46 of `docs/superpowers/specs/2026-11-19-simulator-design.md` (the 26
decisions, the items D1 to D11, the table of the 61 kinds, the 14 text changes, the gate). The
depth decision: `docs/adr/0002-a-health-line-is-data-from-the-solver-up.md`. Terms:
`GLOSSARY.md`. Facts: `~/claude-scratch/2026-12-14/health-line/facts.md` and `design-facts.md`
(rows A1 to A72; section C lists each field; section F the firing test of each row).

## For the review of Denis: what the plan adds to the design

1. **The frontier rule (how a change of type crosses the layers).** The type changes from the
   solver step to the stored result. One commit for all of it cannot be reviewed. So a task
   that changes a layer puts one call `texts(...)` at each reader in a layer that is not
   changed yet, with the comment `# frontier: task N` (N = the task that deletes it). Task 7
   proves that no such comment is left. This is not a shim of the final tree: the branch has
   them between tasks only.
2. **Ruling H1: `number` is not part of `==`.** A twin test compares the lines of a Warp result
   with those of a reference result. The texts are equal after rounding; a distance past a
   limit in fp32 and fp64 is not. Two records are equal when the kind, the text, the subject,
   the origin, the step and the start-state flag are equal. Cost if wrong: a test that needs
   the number compares it by name.
3. **Ruling H2: `Group` gets a fifth field, `uniform`.** The step words of D3 need to know if
   each line of a group has the text of the worst line. Cost if wrong: one field more in a
   document.
4. **Ruling H3: the step of a line is the count of steps that the flow state had made before
   the step.** For a result of a march from rest this is the row of the result arrays (decision
   10). A solver march on a given state goes on counting, as today
   (`tests/solver/device/test_step.py:293-310`). No public march starts from a used state
   (`engines.py:404-405`, `:613-614`), so no text moves from this.
5. **Ruling H4: the kind constant of a template is named `<KIND_NAME>_KIND`** in upper case
   (`WAKE_ON_PLANE_KIND = Kind("wake_on_plane")`), in the module of its words. The template
   constants keep their names. A test reads the source of `src` for each `Kind("...")` call and
   proves that each name is used one time (no import, so no GPU).
6. **Ruling H5: the items of a subject are text.** A name as it is in the text; an integer (a
   strip) by `str`; a number of a table cell in the format of the text. The order is the order
   in the text.
7. **The gate, made exact.** The comparison script runs on the two trees. It reads the public
   `health` on each, and on the head also `health_lines` (it is not there on the base). The
   comparison makes the base forms again from the head records (the runs of a march, one line
   for each distinct text of a trim) and compares them with the base texts; the order is
   compared as a set (change 10). The 11 rows that fire only with a patch today (A8 on the
   reference march, A10, A11, A20, A23, A48, A51, A59 to A62: each flight fault is one) stay in
   the comparison: the script is not in the repository, so it holds the patched name for each
   tree. The list "not proven by comparison" stays the list of the design (15 rows, A10 and A12
   on Warp, 3 kinds with no case); a row that joins it is a ruling that the final report names.
8. **Ruling H6: one test of the design changes form.** The design lists the test "a march
   gives the same groups as a flight of the same steps". A flight and a prescribed march are
   not the same motion, so the plan tests that the lines of the steps of a flight, given to
   the text function, give the form of a march (Task 5). Cost if wrong: one more test.
9. **Two text changes land late.** Changes 2 and 3 of the design (the words of `WAKE_ON_PLANE`,
   the deletion of the march template `POINT_ABOVE_SEA`) are made in Task 7 with the sea record,
   because one page test compares `docs/validation/sea.md` with these live templates.

## Global constraints

- Body FSD axes. No new physics: this plan changes no equation, no limit and no band.
- No physics number changes: each wrench, flight value, trim and model is bit-equal. A test
  that fails on a number is reported, not changed.
- A text changes only if it is in the list of 14 changes of design 19.46 (D5). Another text
  that must change is a ruling in the ledger with its old and new form.
- Import form: `from hydrosandbox.health import ...` only. `from hydrosandbox import health` in
  a module of `src` hides local names (`trim.py`, `march.py`, `step.py`).
- No shim in the final tree: the old surface is deleted with its callers. Between tasks only
  the frontier calls of rule 1 are allowed, each with its comment.
- `health.py` imports the standard library only.
- Tests: focused tests for each task (named in the task) plus the guard set
  `pixi run pytest -q tests/test_import_boundary.py tests/test_readme.py tests/baseline -m "not
  reference_slow and not tables"`. No whole tier in a task. No new test above 10 s in the
  default tier.
- Commands: `pixi run python`, `pixi run pytest`. zsh: quote globs, use `command grep`. No
  scipy. No `sudo`, `pkill`, `killall`. No `-p no:cacheprovider`. Never run `trail` or `zed`.
- GPU: one shared 16 GB card. Read `nvidia-smi --query-gpu=memory.free --format=csv` first and
  leave 1 GB. A heavy job runs under `systemd-run --user --scope -q -p MemoryMax=16G -p
  MemorySwapMax=0`, one at a time.
- Files: `/tmp` is a RAM disk. Reports, logs and the gate records go in
  `~/claude-scratch/2026-12-14/health-line-sdd/`.
- Commits: one line, facts and numbers, no co-author line. Stage by path (never `-a`, `-A`). No
  stash, amend, push or rebase. Never commit `.trail/` or `.superpowers/`.
- Text and comments: at least 80 % ASD-STE100 Simplified Technical English.
- Read-only: `references/`, `~/chGit/poc_sim`, `~/chGit/fcs-sandbox2`, `~/myGit/hydrosandbox2`.
  No Puertos del Estado data in the repository.

## Review focus

Inputs that the design implies and that no task test covers unless named here. Each has its
test in the task in brackets.

1. A march or a logger with no line and with no step: `grouped(())` and `texts(())` give `()`
   (Task 1).
2. Two lines of one condition with a number that is not a number or is infinite: the worst is
   the first of the largest; a `nan` never wins over a finite number (Task 1).
3. A condition that stops and comes back, and steps that do not start at 0 (a march on a used
   state): `37 steps from 12 to 4000`, and the numbers of the state (Tasks 1 and 2).
4. A fault at step 0 of a march and of a flight: a result with no row still gives the fault
   line with `step 0`, and no text says "step -1" (Tasks 4 and 5).
5. A kept result read back with a subject that holds a comma or a quote, and with the number
   infinity: the record read is equal to the record written (Tasks 1 and 4).

---

### Task 0: The gate script, the base records, three firing tests

**Files:**
- Create (not in the repository): `~/claude-scratch/2026-12-14/health-line-sdd/gate/health_texts.py`,
  `gate/base_texts.json`, `gate/base_digest.json`
- Copy and reuse: `~/claude-scratch/2026-12-13/engine-seam-sdd/gate/flight_digest.py`,
  `ab_calm_seam.py`, `compare_digests.py`
- Test: `tests/sim/test_sea_march.py`, `tests/sim/test_trim.py`, `tests/sim/test_linearize.py`

**Interfaces:**
- Produces: `health_texts.py --out FILE` writes `{case name: {"kinds": [...], "health": [text,
  ...] or [[text, ...] for each flight step], "health_lines": the documents of the lines, only
  when the result has the attribute}}`. It reads the results through public names (`hs.build`,
  `sim.captive`, `sim.prescribed`, `sim.trim`, `sim.linearize`, `sim.advance`), so one file
  runs on the base and on the head. `"kinds"` is typed in the script (the kind names of design
  19.46 that the case must fire); the script fails when the expected words are not in the
  health of the case. A case with a patch holds the patched name for each tree
  (`{"base": "...", "head": "..."}`); the head name is filled in by the task that moves it.

- [ ] **Step 1: three firing tests on the text of today** (rows A67, A69, A72 have none).
  `test_a_sea_that_is_not_deep_gives_its_line_in_a_march`: a prescribed march with a sea and a
  depth that puts components outside deep water; assert one line of `result.health` starts
  with `"sea: "` and holds `"is in components that are not in deep water"`.
  `test_a_trim_with_a_propeller_speed_outside_its_limits_gives_its_line`: assert one line holds
  `"rev/s, outside its limits"`. `test_a_spread_above_the_flag_gives_its_line`: a finite
  difference step that is too large for one entry; assert one line of `jac.health` starts with
  `"the spread of "`. If a case cannot be made with public inputs in a test under 10 s, record
  the reason as a ruling; the kind stays "not proven by comparison".
- [ ] **Step 2: run the three tests.** Expected: PASS on the tree of today.
- [ ] **Step 3: commit** the tests (one line: 3 firing tests, the rows).
- [ ] **Step 4: write `health_texts.py`.** One case for each kind of the column "fires: run" of
  the design table, found from the test of section F of `design-facts.md`: the reference boat
  and the MiniPOC, captive, march, march in waves (the start state), march in a steep sea,
  trim, linear model, flight with commands outside their limits, a speed outside the range, a
  value that is not finite; and one case for each of the 11 rows that fire with a patch, with
  the patch of its test of today. List in the script docstring each kind that it does not
  fire, with the reason.
- [ ] **Step 5: run it and the flight digest on the base** (the head of the branch after step
  3): `health_texts.py --out gate/base_texts.json`, `flight_digest.py` to
  `gate/base_digest.json`. Expected: each case fires its kinds; the digest holds 480 steps.
- [ ] **Step 6: report** the list of kinds fired, the list not fired, the run times.

### Task 1: `hydrosandbox/health.py`

**Files:**
- Create: `src/hydrosandbox/health.py`, `tests/test_health.py`
- Modify: `tests/test_import_boundary.py` (`LAYERS`: `"health": 0`),
  `src/hydrosandbox/__init__.py` (`HealthLine` in `__all__`; the module reachable as
  `hs.health`), `scripts/interface_summary.py` (`SUBPACKAGES`: `hydrosandbox.health`),
  `tests/test_readme.py:63-65` (the list of sections), `docs/interface.md` (made again)

**Interfaces:**
- Produces (design 19.46, "The record", with rulings H1 and H2):

```python
type Origin = Literal["build", "run", "step"]
START_STATE_WORDS = "start state (the steady solve of step 1, plan ruling P7): "

@dataclass(frozen=True)
class Kind:
    name: str
    fault: bool = False
    def line(self, text: str, *, subject: tuple[str, ...] = (),
             number: float | None = None) -> HealthLine: ...        # origin "run", no step

@dataclass(frozen=True)
class HealthLine:
    kind: Kind
    text: str
    subject: tuple[str, ...] = ()
    number: float | None = field(default=None, compare=False)       # H1
    origin: Origin = "run"
    step: int | None = None
    start_state: bool = False
    def document(self) -> dict[str, object]: ...   # kind (the name), fault, text, subject (list),
                                                   # number, origin, step, start_state
    @classmethod
    def from_document(cls, record: Mapping[str, object]) -> HealthLine: ...

@dataclass(frozen=True)
class Group:
    line: HealthLine        # the worst line, or the first
    first: int | None
    last: int | None
    count: int
    uniform: bool           # H2: each line of the group has the text of `line`
    def document(self) -> dict[str, object]: ...   # the document of `line` + first, last, count

def at_step(lines: Iterable[HealthLine], step: int) -> tuple[HealthLine, ...]
def build_notes(lines: Iterable[HealthLine]) -> tuple[HealthLine, ...]
def of_start_state(lines: Iterable[HealthLine]) -> tuple[HealthLine, ...]
def grouped(lines: Iterable[HealthLine]) -> tuple[Group, ...]
def texts(lines: Iterable[HealthLine], *, steps: bool = True) -> tuple[str, ...]
```

- The rules that the signatures do not give:
  - A condition is `(kind, subject, origin, start_state)`. A build note is a group of its own.
  - The worst line: the largest `number` (a `nan` counts as no number; the first line wins a
    tie); the first line when no line has a number.
  - The order of `grouped`: the groups of a fault kind; the run lines, those of the start state
    first; the step lines by `first`; the build notes. Inside a class, the order given.
  - `at_step` sets `origin="step"` and `step`; `build_notes` sets `origin="build"`;
    `of_start_state` sets the flag. A line that has a step keeps it under `at_step` only if it
    is the same step; another step raises `ValueError`.
  - `texts` with `steps=False`: the text of the line of each group, with `START_STATE_WORDS`
    before a line of the start state, and no step words.

- [ ] **Step 1: write the failing tests** in `tests/test_health.py`. One test for each row of
  the table "The text of a group" of the design, with these exact texts:

```python
K = Kind("wake_on_plane")
def run(steps, texts=None, numbers=None): ...   # step lines of K, one for each step

def test_one_step():
    assert texts(run([12])) == ("step 12: T",)
def test_consecutive_steps_with_one_text():
    assert texts(run(range(12, 41))) == ("steps 12 to 40: T",)
def test_a_number_that_differs_names_the_worst_step():
    lines = run([12, 13, 14], texts=["2 T", "9 T", "4 T"], numbers=[2, 9, 4])
    assert texts(lines) == ("steps 12 to 14, worst at step 13: 9 T",)
def test_texts_that_differ_with_no_number_name_the_first_step():
    assert texts(run([12, 13], texts=["a", "b"])) == ("steps 12 to 13, values of step 12: a",)
def test_steps_with_gaps_give_their_count():
    assert texts(run([12, 13, 4000])) == ("3 steps from 12 to 4000: T",)
def test_an_equal_number_with_texts_that_differ_names_the_first_of_the_largest():
    lines = run([3, 4], texts=["a", "b"], numbers=[5, 5])
    assert texts(lines) == ("steps 3 to 4, worst at step 3: a",)
def test_one_flight_step_has_no_step_words():
    assert texts(run([7]), steps=False) == ("T",)
def test_a_start_state_line_has_its_words():
    assert texts(of_start_state([K.line("T")])) == (START_STATE_WORDS + "T",)
def test_run_lines_that_repeat_give_one_line_with_no_step_words():
    assert texts([K.line("1 T", number=1), K.line("3 T", number=3)]) == ("3 T",)
def test_the_order_is_faults_run_lines_step_lines_build_notes(): ...
def test_two_subjects_are_two_conditions(): ...
def test_build_notes_are_not_put_together(): ...
def test_the_number_is_not_part_of_equality(): ...
def test_a_document_gives_the_record_back():     # review focus 5
    line = Kind("section_stall").line('a "b", c', subject=("front, foil", "3"), number=math.inf)
    assert HealthLine.from_document(json.loads(json.dumps(line.document()))) == line
def test_no_line_gives_no_group_and_no_text():   # review focus 1
def test_nan_never_wins_over_a_finite_number():  # review focus 2
def test_at_step_refuses_a_line_of_another_step(): ...
```

- [ ] **Step 2: run** `pixi run pytest -q tests/test_health.py`. Expected: FAIL, no module.
- [ ] **Step 3: write `health.py`** to the interface above.
- [ ] **Step 4: add the module to the layer table, the export and the interface summary**; make
  `docs/interface.md` again with `pixi run python -m scripts.interface_summary` (the command of
  `tests/test_readme.py:51-53`).
- [ ] **Step 5: add `test_each_kind_of_src_has_one_name`** to `tests/test_health.py`: it reads
  each `.py` file below `src/hydrosandbox` with `ast`, takes each call `Kind("...")` with a
  literal first argument, and asserts that no name is used two times and that each call has a
  literal name. (It passes with no kind now; it guards Tasks 2 to 6.)
- [ ] **Step 6: run** the focused test and the guard set. Expected: PASS.
- [ ] **Step 7: commit.**

### Task 2: The two solvers give records

**Files:**
- Modify: `src/hydrosandbox/solver/reference/step.py`, `march.py`, `cut.py`, `waves.py`,
  `free_wake.py`; `src/hydrosandbox/solver/device/step.py`, `device/surface.py`;
  `src/hydrosandbox/solver/surface.py`, `solver/lift_tables.py` (`coupling_line` only);
  `src/hydrosandbox/sim/engines.py` (frontier calls only)
- Test: `tests/solver/**` (the files that read `health`), and the tests of `tests/sim` and
  `tests/validation` whose march text changes

**Interfaces:**
- Consumes: `Kind`, `HealthLine`, `at_step`, `texts` of Task 1.
- Produces:
  - The kinds of rows A1 to A20 (design table), each `<NAME>_KIND` beside its words. The twin
    words get one template in the module that the device step imports from today
    (`solver/reference/step.py`: `NO_FORWARD_MOTION` is there): `FAULT_LINE`
    (`"fault, not a number in {what}"`) and `NO_WAKE_LINE` move there; `WAKE_FAULT`
    (`reference/free_wake.py:80`) is deleted for `FAULT_LINE.format(...)`. `CAPTIVE_FAULT`
    (`sim/simulator.py:197`) goes in Task 4 with the captive path of the wrapper. Their words
    do not change.
  - `StepOutput.health_lines`, `StepFault.health_lines`, `WakePhase.health_lines`,
    `DeviceStepOutput.health_lines`, `DeviceStepFault.health_lines`,
    `DeviceCaptive.health_lines`: `tuple[HealthLine, ...]`, origin `"run"`, no step. The field
    `health` is deleted on each.
  - `MarchOutput.health_lines`, `DeviceMarchOutput.health_lines`: the lines of each step that
    was made, each `at_step(lines, number)` with `number = state.steps_done` before the step
    (H3). Not grouped.
  - `step_health(...)`, `cut_health(...)`, `wave_health(...)`, `count_lines(...)`, the cut line
    functions of `reference/cut.py`, `coupling_line(...)`: return records.
  - Subjects and numbers: the parts of a cut line (H5); `("nu",)` and so on for `not_a_number`;
    the count for `wake_on_plane`, `wave_depth_floor`, `wave_table_end`; `residual - band` for
    `lift_coupling_residual` and `solve_residual` (`math.inf` when the residual is not a
    number).
  - Deleted: `health_lines`, `_run_kind`, `_Run`, `_NAMED_LINES`, `_PLANE_HEAD`, `_PLANE_TAIL`
    (`reference/march.py`), `line_kind`, `run_line` (`reference/waves.py`). `step_runs` and
    `steps_text` stay until Task 4 (the host reads them).
- Frontier (each with `# frontier: task 4`), all in `sim/engines.py`: the wrappers keep
  `EngineStep.health` and `EngineRun.health` as text: `texts(out.health_lines, steps=False)` for
  a step and a captive case, `texts(out.health_lines)` for a march. The reference captive path
  (`engines.py:344-353`) takes the text of the records of the cut and of the wave part.

- [ ] **Step 1: change the solver tests first.** For each test of `tests/solver` that reads
  `health`: an equality with a typed text becomes an equality with
  `texts(out.health_lines, steps=False)` (a step) or `texts(out.health_lines)` (a march), with
  the new step words where the test is of a march; a read by place (`health[-1] == "fault, ..."`,
  `design-facts.md` D.1) becomes a read of the kind
  (`[line for line in out.health_lines if line.kind.fault] == [NOT_A_NUMBER_KIND.line(...)]`);
  the tests that give made-up lines to `health_lines` (`tests/solver/reference/test_waves.py:341-356`,
  `test_cut.py:334-343`) move to `tests/test_health.py` as tests of `grouped` on records of
  these kinds.
- [ ] **Step 2: add** `test_a_march_gives_the_lines_of_each_step`
  (`tests/solver/test_march.py`): 3 steps of no forward motion from step 10 of 40 give 3 records
  with the steps 10, 11, 12, and `texts(...) == ("steps 10 to 12: " + NO_FORWARD_MOTION,)`.
  Change `march_in_two_parts` (`tests/solver/device/test_step.py:293-310`): the second part
  gives step 10 and the third the steps 11 and 12, as today (H3, review focus 3).
- [ ] **Step 3: run** `pixi run pytest -q tests/solver -m "not reference_slow and not tables"`.
  Expected: FAIL (no field `health_lines`).
- [ ] **Step 4: make the change** in the files above; put the frontier calls in the wrappers.
- [ ] **Step 5: change the tests of `tests/sim` and `tests/validation` whose text moved** (the
  march lines of the engine get the step words of the design: change 1). No other text may
  move; a text that does is a ruling. Search also the tests that the focused runs leave out
  (the marks `reference_slow`, `tables`, `gpu`) for a read of the text of a march:
  `command grep -rln "health" tests` against the marks; `tests/validation/test_sea_engines.py`
  (`STEP_NUMBER`, `:41`) and `test_sea_flight_engines.py` parse a live march text. Run each
  such test that takes under 5 minutes; list the others in the report as "edited, runs in the
  final tier".
- [ ] **Step 6: run** `tests/solver`, then `pixi run pytest -q tests/sim tests/validation -m
  "not reference_slow and not tables" -k "health or march or prescribed or engine or twin"`,
  the guard set and `pixi run typecheck`. Expected: PASS, 0 errors.
- [ ] **Step 7: commit**; report each frontier call with `file:line`.

### Task 3: The build notes

**Files:**
- Modify: `src/hydrosandbox/sim/simulator.py` (`__init__`, `viscous_line`,
  `junction_without_core`, the three places that add the build lines), `sim/engines.py` (the
  fp32 note), `sim/appendages.py` (`Appendages.notes`), `sim/propulsion.py` (`carried_notes`),
  `solver/drag_tables.py`, `solver/lift_tables.py` (the notes), `solver/hinge.py`
  (`hinge_notes`), `solver/reference/waves.py` (`WAVE_UNSTEADY`)
- Modify (the 16 readers of `sim._build_health`): `tests/sim/test_advance_flap_load.py:297`,
  `test_viscous_build.py:297-310`, `test_propulsion.py:226`; `scripts/validate_sea.py:224-228`,
  `validate_lift.py:266`, `:450`, `:516`, `:677`, `:909`, `validate_free_surface.py:139`,
  `validate_stage2a.py:2592`, `:2626`
- Modify (the guard): `tests/baseline/record.py:468`, `:476`
- Test: `tests/sim/test_viscous_build.py`, `test_propulsion.py`, `test_appendages.py`,
  `test_advance_flap_load.py`, `tests/solver/test_lift_tables.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces:
  - The kinds of rows A23 to A36 (design table), with their subjects (H5): the part, the
    section and, for the open sweep, the side; the section and the cell for the lift fit; the
    two parts of a junction.
  - Each function that gives notes gives records: the second value of `strip_tables`,
    `ViscousLine.notes` and the notes of `strip_lift`, `hinge_notes`, `Appendages.notes`,
    `carried_notes`. `engine.health_lines` on the two wrappers and in the `Engine` protocol
    (`()` or the fp32 note).
  - `Simulator._build_notes: tuple[HealthLine, ...]` = `build_notes(...)` of these records, the
    fp32 note last; `Simulator._march_notes` (the note of `WAVE_UNSTEADY`, D10). The attributes
    `_build_health`, `_march_lines`, `_step_lines` and `engine.health` are deleted.
  - A reader of `_build_health` asks the origin. In this task a result still holds text, so a
    script or a test takes off the texts of the notes: `notes = set(texts(sim._build_notes,
    steps=False))`, with `# frontier: task 7` in a script and, in a test, the number of the task
    that gives that result its records (4, 5 or 6).
- Frontier (`# frontier: task 4`, in `sim/simulator.py`): the three places that add the build
  lines to a text (`_result` `:1646`, `_trim_captive` `:1383-1385`, `linearize` `:1163`) and the
  step lines of `advance` (`:986`, `:1305`) take `texts(..., steps=False)`.

- [ ] **Step 1: change the tests first**: a test of a note reads the kind and the subject
  (`sim/test_viscous_build.py:294-328`, `test_appendages.py:289`, `test_propulsion.py:214-236`,
  `test_advance_flap_load.py:263-297`, `solver/test_lift_tables.py:100`); the whole typed
  texts stay. New: `test_two_parts_with_one_section_give_two_notes`
  (`test_viscous_build.py`): the subjects differ by the part.
- [ ] **Step 2: run** the focused tests. Expected: FAIL.
- [ ] **Step 3: make the change**, with the frontier calls.
- [ ] **Step 4: the baseline recorder** (an edit of the guard, named in the design):
  `record.py:476` writes the text of each note of the tables (`[line.text for line in
  notes]`); `record.py:468` walks the whole `Appendages` object, so it gets the object with
  its notes as texts (`dataclasses.replace(items, notes=...)` or the adapter gives the texts).
  The 108 key paths and their values stay.
- [ ] **Step 5: run** the focused tests, the guard set, `pixi run typecheck`, `pixi run python
  -m compileall -q scripts`, and the baseline test of the crafts with note keys
  (`pixi run pytest -q tests/baseline/test_typed_crafts.py -k "tip_plates or reference_boat or
  saved_minipoc or hard_part or user_boat" -m "not reference_slow"`; add `-m tables` one time
  if the note keys need that mark). Expected: PASS, 0 changed keys.
- [ ] **Step 6: commit**; report each frontier call with `file:line`.

### Task 4: The wrappers, the lines of a case, the result of a case

**Files:**
- Modify: `src/hydrosandbox/sim/engines.py`, `sim/simulator.py`, `sim/validity.py`
  (`ChordCheck`, `DragCheck`), `sim/appendages.py` (`strut_loads`), `sim/propulsion.py`
  (`propeller_loads`), `sim/trim.py` (`Terms.lines` only), `sim/sea_report.py`,
  `sea/report.py`, `solver/reference/march.py` (delete `step_runs`, `steps_text`),
  `case/result.py`, `sim/kept.py` (the kept march); frontier calls in `sim/advance.py`,
  `sim/trim.py`, `sim/linearize.py`; `docs/interface.md` (made again)
- Test: `tests/sim/test_simulator.py`, `test_engine.py`, `test_engine_seam.py`,
  `test_engine_split.py`, `test_validity.py`, `test_viscous_results.py`,
  `test_prescribed_pose.py`, `test_sea_march.py`, `test_result_wrench.py`, `tests/case/`,
  `tests/sea/test_report.py`, `tests/solver/test_strut_drag.py`, `tests/k0.py`

**Interfaces:**
- Consumes: Tasks 1 to 3.
- Produces:
  - `EngineStep.health_lines`, `EngineRun.health_lines` on the two wrappers and in the `Engine`
    protocol; the field `health` is deleted on each. `SEED_LINE` is deleted: the wrapper gives
    `of_start_state(seed.health_lines)`; `SEED_SKIPPED` stays with `START_STATE_SKIPPED_KIND`.
    `CAPTIVE_FAULT` is deleted: the reference captive path gives
    `NOT_A_NUMBER_KIND.line(FAULT_LINE.format(what="gamma"), subject=("gamma",))`.
  - The kinds of rows A22, A37 to A46, A51 to A54 and A63 to A67, with their subjects (H5) and
    numbers (`abs(value - limit)` of the values in the text; the count for
    `points_above_sea`).
  - `ChordCheck` and `DragCheck` give records: `captive_lines` (one step or a captive case)
    stays; `march_lines` of the two is deleted, and the march of the simulator calls
    `captive_lines` at each step with `at_step`. `points_above_sea` gives the records of each
    step with a count above 0 (`POINTS_ABOVE_SEA_KIND`, the words of `POINT_ABOVE_SEA_STEP`).
    `StrutLoads.health_lines`, `Terms.health_lines`, the second value of `propeller_loads`:
    records. The strut lines of a march are the lines of each step (`simulator.py:1607-1616`:
    the parse of the prefix and the suffix are deleted). `sea/report.py` makes records with no
    prefix (`SeaReport.health_lines`; `SeaReport.lines` stays text, made from them); the
    simulator gives the lines of a march the text `"sea: " + line.text` at one place.
  - `Result.health_lines: tuple[HealthLine, ...]` (a field, in place of `health`);
    `Result.health` is a property: `texts(self.health_lines)` for a march,
    `texts(self.health_lines, steps=False)` for a captive case. `Result.document()`: the key
    `health` (the texts) and the key `health_lines` (`[group.document() for group in
    grouped(...)]`). The kept march stores `[line.document() for line in result.health_lines]`
    and reads with `from_document`.
- Text changes of the design that land here: 1 (the host lines of a march), 3 (the text of the
  fit points above the sea in a march; the constant `POINT_ABOVE_SEA` stays unused in
  `sea_report.py` with `# frontier: task 7`, because `scripts/validate_sea.py:91` imports it),
  10 (the order in a `Result`).
- Deletes each `# frontier: task 4`. New frontier (`# frontier: task 5` in `advance.py`,
  `# frontier: task 6` in `trim.py` and `linearize.py`): each read of
  `EngineStep.health_lines`, of the build and march notes, of `drag_lines(...)`, of
  `StrutLoads`, of `Terms` and of the captive function of the trim context takes
  `texts(..., steps=False)`.

- [ ] **Step 1: change the tests first**: the tests of the files above read the kind, the
  origin or `health_lines` where they read a place or a loose word; the whole typed texts of a
  march get the step words. New tests:
  - `test_a_march_and_its_host_lines_count_from_the_same_step` (`tests/sim/test_engine.py`): a
    march with no forward motion at step 3 and a flow from the trailing edge at step 3: the two
    groups have `first == 3`.
  - `test_a_fault_at_step_0_of_a_march` (`tests/sim/test_simulator.py`, review focus 4): a
    `nu` that is not a number at the first step: `len(result.time_s) == 0`,
    `result.health[0] == "step 0: fault, not a number in nu"`.
  - `test_the_start_state_lines_keep_their_kind` (`tests/sim/test_prescribed_pose.py`): the
    lines with `start_state` have the kinds of the captive solve, and their text starts with
    `START_STATE_WORDS`.
  - `test_a_kept_march_gives_its_records_back` (`tests/sim/test_result_wrench.py`, review focus
    5): `back.health_lines == out.health_lines`.
  - `test_the_document_of_a_result_has_the_groups` (`tests/case/`).
  - `test_the_build_notes_come_last` (`tests/sim/test_viscous_build.py`): by origin, not by
    place in a typed tuple.
- [ ] **Step 2: run** the focused tests. Expected: FAIL.
- [ ] **Step 3: make the change**; put the frontier calls; make `docs/interface.md` again.
- [ ] **Step 4: search the slow tiers** as in Task 2 step 5 (a march text moved again).
- [ ] **Step 5: run** the focused tests, `pixi run pytest -q tests/sim tests/case tests/sea
  tests/validation -m "not reference_slow and not tables"`, the guard set, `pixi run
  typecheck`, `command grep -rn "frontier: task 4" src tests` (no line). Expected: PASS; the
  baseline holds 0 changed keys (its 48 counts are counts of `health`, which stays text).
- [ ] **Step 6: commit**; report each frontier call and each text that moved.

### Task 5: The flight step

**Files:**
- Modify: `src/hydrosandbox/sim/advance.py`, `sim/actuators.py`, `sim/validity.py`
  (`HingeCheck`), `sim/simulator.py` (`Simulator.advance`, `_trim_flap_section`),
  `tests/baseline/adapter.py:830` (the guard: the count of an actuator step is
  `len(texts(step.health_lines, steps=False))`), `docs/interface.md`
- Test: `tests/sim/test_advance.py`, `test_flight_control.py`, `test_engine_split.py`,
  `test_sea_flight.py`, `test_advance_flap_load.py`, `test_advance_force_balance.py`,
  `test_mechanism_march.py`, `test_validity.py` (the hinge causes),
  `tests/validation/test_sea_flight_engines.py`

**Interfaces:**
- Consumes: Tasks 1 to 4.
- Produces:
  - `Outputs.health_lines: tuple[HealthLine, ...]`; `Outputs.health` is a property,
    `texts(self.health_lines, steps=False)`; `Outputs.step: int` (new field): the number of the
    step that the call made, or that it did not make (D9): `state._steps` before the step
    (from 0). `State.steps` stays the count of steps made. **No physics number moves:**
    `state._time_s = number * dt` and `state._steps = number` (`advance.py:1395-1396`) keep
    their values of today (the local `number` of today is `state._steps + 1`); only
    `Outputs.step` and the records count from 0.
  - `ActuatorStep.health_lines` (`COMMAND_LIMITED_KIND`, subject the command; the repeats are
    removed by condition: `tuple(group.line for group in grouped(lines))`).
  - The kinds of rows A47 to A50 (`HingeCheck` gives records) and A55 to A62. Each line of a
    step is `at_step(lines, out.step)`; the build and march notes are added as they are.
  - `State._faulted: HealthLine | None`. A later call on a state with a fault gives that
    record and `Outputs.step` of the fault. `InvalidDefinition.data["fault"]` of
    `measure_inertia` gets the text of the record.
- Text changes that land here: 4, 5, 6, 7, 8, 9 (the actuator step), 10, 11, and the
  `measure_inertia` part of 12 (`flow step {count}` from 0). The new words of change 6:
  `"the flow step has a fault; the state keeps the values that it had before the step; make a
  new state"`.
- Deletes each `# frontier: task 5`. Fills in the head names of the patched cases of
  `gate/health_texts.py` that this task moves.

- [ ] **Step 1: change the tests first**: no typed `"advance: step N: "`; the step is
  `out.step`; a fault is read by `line.kind.fault`. New tests in `tests/sim/test_advance.py`:
  - `test_the_first_step_is_step_0`: `out.step == 0` and `state.steps == 1` after one step.
  - `test_a_flow_fault_gives_the_engine_lines_beside_the_fault_line` (a spy engine as
    `test_sea_flight.py:317-333`): the kinds of the step hold `FLOW_FAULT_KIND` and
    `NOT_A_NUMBER_KIND`; no text holds another text.
  - `test_a_fault_at_step_0` (review focus 4): `out.step == 0`, no text holds `"-1"`.
  - `test_a_later_call_on_a_state_with_a_fault_gives_the_fault_record`: `again.health_lines[0]
    == out_fault_line` and `again.step == out.step`.
  - `test_a_logger_gets_the_groups_of_a_march` (`tests/sim/test_sea_flight.py`): the lines of
    `POINTS_ABOVE_SEA_KIND` of the 6 steps with the counts `[0, 1, 1, 1, 0, 2]`, given to
    `texts`, give one text that starts with `"4 steps from 1 to 5, worst at step 5: 2 fit
    points"` (decision 6, ruling H6).
- [ ] **Step 2: run** the focused tests. Expected: FAIL.
- [ ] **Step 3: make the change**; make `docs/interface.md` again.
- [ ] **Step 4: run** the focused tests, the guard set, `pixi run typecheck`, and
  `command grep -rn "frontier: task 5" src tests` (expected: no line). Expected: PASS. The
  flight digest of Task 0 run on this tree is equal to `gate/base_digest.json` (the proof that
  no flight number moved; 480 steps).
- [ ] **Step 5: commit.**

### Task 6: The trim, the linear model, the sensitivity, the error data

**Files:**
- Modify: `src/hydrosandbox/sim/trim.py`, `sim/linearize.py`, `sim/linear.py`, `sim/kept.py`,
  `sim/simulator.py` (`_trim_captive`, `linearize`), `project/sensitivity.py`,
  `docs/interface.md`
- Test: `tests/sim/test_trim.py`, `test_trim_problem.py`, `test_trim_force_x.py`,
  `test_linearize.py`, `test_linear_model.py`, `test_kept_linear.py`, `tests/project/test_sensitivity.py`,
  `tests/test_cli_kept.py`

**Interfaces:**
- Consumes: Tasks 1 to 5.
- Produces:
  - `StageOne.health_lines`, `Settled.health_lines`, `Settled.table_lines`;
    `Trim.health_lines`, `Jacobian.health_lines`, `LinearModel.health_lines` (fields);
    `health` on the three public results is a property, `texts(self.health_lines)`. The lines
    of a trim, of `settle` and of a linear model have no step (question 23): the 5 places with
    `dict.fromkeys` are deleted and the text function puts a condition in one line.
  - The kinds of rows A68 to A72.
  - `Sensitivity.health_lines: Mapping[str, tuple[HealthLine, ...]]`; `Sensitivity.health`
    stays a mapping of texts made from it. `_NUMBER` and `_shape` are deleted: a line of a side
    trim is "new" when no line of the base trim has its condition; `"without: <line>"` for a
    condition of the base that the side trim does not have (change 13).
  - `TrimFailed.data` and `UnknownKeys.data`: `"health"` (the texts) and `"health_lines"`
    (`[line.document() ...]`) (change 14). `TrimFailed` of `settle`: `at step {count}` and
    `data["step"]` from 0 (change 12).
  - The kept trim and the kept linear model store the documents of the lines and read them
    with `from_document`.
- Deletes each `# frontier: task 6`.

- [ ] **Step 1: change the tests first.** New tests:
  - `test_a_residual_line_at_each_step_of_a_trim_march_gives_one_line`
    (`tests/sim/test_trim_problem.py`, a fake engine whose steps give `SOLVE_RESIDUAL_KIND`
    lines with the numbers 1, 3, 2): `trim.health` holds one residual line, the one of 3.
  - `test_the_sensitivity_table_compares_conditions` (`tests/project/test_sensitivity.py`): a
    side trim with the same kind on other strips is listed as new.
  - `test_a_kept_trim_and_a_kept_model_give_their_records_back`.
  - `test_trim_failed_counts_its_step_from_0`.
- [ ] **Step 2: run** the focused tests. Expected: FAIL.
- [ ] **Step 3: make the change**; make `docs/interface.md` again.
- [ ] **Step 4: run** the focused tests, the guard set, `pixi run typecheck`,
  `command grep -rn "frontier: task 6" src tests` (no line), `command grep -rn "dict.fromkeys" src`
  (no health place left). Expected: PASS.
- [ ] **Step 5: commit.**

### Task 7: The scripts and the sea record

**Files:**
- Modify: `scripts/validate_sea.py`, `scripts/measure_sea_step.py`, `scripts/validate_lift.py`,
  `scripts/validate_free_surface.py`, `scripts/validate_stage2a.py`, `scripts/report_stage3.py`;
  `src/hydrosandbox/solver/surface.py` (the words of `WAKE_ON_PLANE`),
  `src/hydrosandbox/sim/sea_report.py` (delete `POINT_ABOVE_SEA`);
  `docs/validation/sea.json`, `docs/validation/sea.md`
- Test: `tests/validation/test_sea_record.py`, the tests with the typed words of
  `WAKE_ON_PLANE`

**Interfaces:**
- Consumes: Tasks 1 to 6.
- Produces:
  - Change 2: `WAKE_ON_PLANE = "{count} free wake nodes were above the plane and were put on
    the plane (rule of free-surface design 5.7, no source)"`.
  - `scripts/validate_sea.py`: `_STEP_RANGE`, `_WAKE_LINE`, `_ABOVE_LINE`, `_COUNTED`,
    `RESIDUAL_TEXT` and the import of `POINT_ABOVE_SEA` are deleted. `_preconditioner`,
    `_wake_on_plane` and `_above_sea` read the groups of a kind (`first`, `last`, `count`,
    `line.number`). An F1 run stores `"health_lines": [group.document() ...]`; `page()` reads
    them. The columns of the page keep their meaning; the column of the count of lines is the
    count of groups.
  - The four other scripts: each substring or regular expression on a LIVE result becomes a
    read of the kind; a read of a STORED text stays (their records keep text, D7).
- Deletes each `# frontier: task 7` (the unused `POINT_ABOVE_SEA`, the note texts that the
  scripts take off: a script reads the origin of a line now).

- [ ] **Step 1: change `validate_sea.py`** and the tests of `page()`.
- [ ] **Step 2: measure P2 and P3**: run `pixi run python -m scripts.validate_sea` with its
  option for one part (read the `main` of the script) under `systemd-run`, with a wall clock.
  Under 10 minutes each: they run again and their blocks are written. Else: their blocks stay,
  and the ledger gets the line "P2 (or P3): edited path compiled and read, not run".
- [ ] **Step 3: run F1 again** on the GPU (4 marches of 4001 steps; 66 s by the sea design),
  write `sea.json` and `sea.md`. Check with a small script in `gate/` that each number of the
  F1 block outside the health lines is equal to the number of the old file at the precision of
  the record.
- [ ] **Step 4: the other scripts**: make the edits; run one case of each edited path where
  the script has an option for one case, else `compileall`; report each path as "run" or
  "compiled and read, not run".
- [ ] **Step 5: run** `pixi run pytest -q tests/validation -m "not reference_slow and not
  tables"`, the tests with `WAKE_ON_PLANE`, the guard set, `command grep -rn "frontier:" src
  scripts tests` (no line), `command grep -rn "_build_health" src scripts tests` (no line).
- [ ] **Step 6: commit.**

### Task 8: The tests ask the kind

**Files:**
- Modify: the test files that the classifier lists (below)
- Reuse: `~/claude-scratch/2026-12-14/health-line/health_asserts.py`

**Interfaces:**
- Consumes: Tasks 1 to 7.

- [ ] **Step 1: list what is left.** Run the classifier on `tests/` and write the listing to
  the ledger folder. The forms to move (question 20): (c) loose typed words on a health text,
  (d) a parse of a health text, and a read of a line by its place (`design-facts.md` D.1).
- [ ] **Step 2: move each** to the kind, the origin, `kind.fault`, the subject, the number or
  the group. The helpers go too: `without_device_lines` (`tests/solver/device/runs.py:234`)
  takes off the lines of the device kinds; `_rebuilt_steps`
  (`tests/solver/device/test_cut_twin.py:607`) reads the steps of
  `PRECONDITIONER_MADE_AGAIN_KIND`; `STEP_NUMBER` (`tests/validation/test_sea_engines.py:41`)
  is deleted. A test of whole typed words (form (a)) stays: it is the guard of the words.
- [ ] **Step 3: run the classifier again.** Expected: 0 in (d); each one left in (c) or by
  place is in the report with its reason (for example a test of a stored record file).
- [ ] **Step 4: run** each changed file with pytest, and the guard set. Expected: PASS, and no
  assertion on a number changed (`git diff` read for it).
- [ ] **Step 5: commit.**

### Task 9: The words for the reader, and the gate

**Files:**
- Modify: `README.md` (the prints at `:1103`, `:1392`, `:1406`, `:1727`, `:1731` and the prose
  at `:646`, `:728`, `:1466-1469`, `:1484`, `:1558`, `:1767`, `:1773`, `:1935`, `:1960`),
  `docs/make-a-sea.md:235`, `:318`, `docs/write-a-craft.md:564`, `docs/interface.md`
- Modify: `docs/superpowers/specs/2026-11-19-simulator-design.md` (the block "Built" of 19.46),
  `docs/superpowers/specs/2026-12-11-sea-design.md` (section 15: the open points 4, 12 and 13
  are closed by this change)
- Create (not in the repository): `gate/head_texts.json`, `gate/head_digest.json`,
  `gate/compare_texts.py`, the A/B logs

- [ ] **Step 1: the README and the guides**: each quoted health text and each sentence on the
  form of a health line is read and corrected; one new paragraph in the README section on
  results: `health` is text, `health_lines` is the data, `hs.health.texts` groups the lines of
  a flight. Run `pixi run pytest -q tests/test_readme.py tests/sea/test_guide_sea.py`.
- [ ] **Step 2: the texts** (gate item 2). Run `health_texts.py --out gate/head_texts.json` on
  the head (it holds the texts and the documents of `health_lines`). Write
  `gate/compare_texts.py`. For each case it makes the base form again from the head RECORDS
  and compares it with the base texts as a set (the order is change 10):
  - a line of one step or of a captive case: the text of the record, with the words of today
    put back by the rules of the changes 2 and 4 to 8;
  - a march: for each condition, the runs of consecutive steps of its records, each as the
    line of today (`step n: T`, `steps a to b: T`, the largest count with `up to`, the worst
    event of a run, the one line of the fit points above the sea, the strut suffix);
  - a trim, a model, an actuator step: one line for each distinct text of the records.
  Expected: 0 differences. Report the list "not proven by comparison" with the test that pins
  the words of each; a row that is not in the list of the design is a ruling.
- [ ] **Step 3: the physics** (gate item 1). `flight_digest.py` on the head, `compare_digests.py`
  against `gate/base_digest.json`: 0 differences in 480 steps. `tests/baseline`: 0 changed
  keys.
- [ ] **Step 4: the time** (gate item 3). `ab_calm_seam.py`, base against head in one session
  (the order A B B A A B B A, as for candidate 1): the calm step is inside the spread. A second
  case, the sea flight with fit points above the sea at each step: measured and reported. If
  the calm step is outside the spread: stop, report, no tuning.
- [ ] **Step 5: commit** the documents.
- [ ] **Step 6 (the controller): the whole tiers, one time**, on the final tree:
  `pixi run test-all`, `pixi run test-reference`, `pixi run lint`, `pixi run typecheck`. Then
  the whole-branch review, one fix wave, and the block "Built" of design 19.46 with each
  ruling and its cost.

---

## Self-review (2026-12-14)

- **Spec coverage.** The 8 changes of "The change" of 19.46: 1 and 2 (Tasks 1 to 6), 3 (Task 1;
  the deletions in Tasks 2, 4 and 6), 4 (Tasks 4, 5, 6), 5 (Tasks 2 and 5), 6 (Tasks 4 and 5),
  7 (Tasks 1 and 8), 8 (the 14 text changes: 1 in Tasks 2 and 4; 2 in Task 7; 3 in Tasks 4 and
  7; 4 to 8 and 11 in Task 5; 9 in Tasks 5 and 6; 10 in Tasks 4 to 6; 12 in Tasks 5 and 6; 13
  and 14 in Task 6). The stored forms: Tasks 4 and 6. The scripts: Tasks 3 and 7. The tests:
  each task and Task 8. The gate: Tasks 0, 5 and 9. D9: Task 5. D10: Task 3 (`_march_notes`).
  D11: the glossary (done).
- **Frontier.** Task 2 leaves calls for Task 4. Task 3 leaves calls for Tasks 4 and 7. Task 4
  leaves calls for Tasks 5, 6 and 7. Task 7 proves that none is left.
- **Names.** `health_lines` on each record holder; `<NAME>_KIND`; `at_step`, `build_notes`,
  `of_start_state`, `grouped`, `texts`; `Outputs.step`.
- **Not in a task.** The four text records of the other validation scripts (D7). The ROS
  mapping (stage 7). A level of severity (decision 5).
