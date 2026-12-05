# Craft in Python, stage 6: the guide and the last deletions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** A person who has never seen the package can write a craft file from nothing,
check it, trim it, see it in the studio and in Zed, and read a refusal, by following
`docs/write-a-craft.md`; each block of that guide is true by a test; nothing of the YAML era
is left.

**Architecture:** The guide is the path of a person; the README stays the reference of each
name, option, rule and limit. The guide quotes real files (its own small crafts under
`examples/guide/`, and the two crafts of `vessels/`) and runs its commands in a copy, so a
test (`tests/test_guide.py`) fails when the code, a craft file or an output moves. Four small
fixes of the studio come first, so that the guide states fixed behaviour, not faults.

**Tech Stack:** Python 3.14, pixi, pytest, basedpyright (strict on `examples/`), ruff; the
studio in the environment `studio` (Starlette, anyio; SvelteKit, Svelte 5, vitest,
Playwright). No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md`, section 11 (row 6:
"The guide; the last deletions", gate "whole tiers on the final tree"), section 10, sections 6,
7 and 8 (the facts of the guide), and the blocks "Results of stage 2" to "Results of stage 5"
(the carry-over). The editor link: `docs/superpowers/specs/2026-12-05-editor-link-design.md`
("Results", "The look of Denis in Zed: NOT DONE"). The old guide, for YAML crafts, is on `main`:
`git show main:docs/write-a-craft.md` and its test `git show main:tests/test_guide.py` (its
caption grammar is kept, below).

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree`
  (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root; the studio in the environment `studio`
  (`pixi run -e studio ...`, also for `npm` and `node`). No bare `python`. In zsh quote globs.
  `grep` is ugrep: use `command grep -a`. The environments `default`, `studio` and `tables` and
  `studio/web/node_modules` exist: run `npm ci` only if `package-lock.json` changes (it does
  not in this plan).
- Each heavy job (a pytest run, a page build, a server under test, a browser run, a measure)
  runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>` (the
  core tiers `test`, `test-all`, `test-reference`, `test-oracle-runs` start their own 16 GB
  scope). One heavy job at a time. `/tmp` is a RAM disk: scratch files, stores, copies and
  outputs go to `~/claude-scratch/2026-12-05/stage6-taskN/` (N = your task). One GPU, shared:
  read `memory.free` of `nvidia-smi` first and leave 1 GB free. A long-lived process holds no
  GPU memory while it is idle.
- The owner's own studio server runs from his main checkout. A task never ends a process that
  it did not start (end a server by its exact pid), never uses port 8765 or the port of a
  server that it did not start (a test takes a free port, or the fixed test ports 4173 and
  8791 of the tiers of the worktree), and builds the page only in the worktree.
- Nothing is written under `vessels/` or `tests/baseline` by a test, a script or a measure.
  No file of `vessels/` changes to make a quote of the guide fit: the guide follows the file.
  `tests/baseline/typed_crafts.json` does not change.
- **Tests are a cost to the owner.** Budgets: `test-studio` under 60 s; `test-page` under 10 s;
  `e2e-page` under 300 s; `tests/test_guide.py` by T6. A task runs only the test files of its
  change, one time on its final tree; a page task may run the whole unit tier (under 10 s),
  with `check` and `lint`. No other whole tier in a task: the controller runs the whole tiers
  one time at the end (Task 5). Reviewers run nothing.
- **The time gate** (design 8): under 0.5 s, hard. The band, the measure and the craft are
  never changed to pass. A miss is reported with its numbers; the owner rules.
- Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`.
  No `git stash`, no amend, no `trail`. Commits: one line, a short subject plus the facts and
  numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim.
- **No new physics.** This stage adds no equation. A new formula in a task is a finding,
  reported and not built.
- Body axes inside the core: +x forward, +y starboard, +z down. The unit is in each keyword.
- No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`, `examples/`. No global state
  in `src/`. The layer rule of `tests/test_import_boundary.py` holds. The core names the studio
  server only as a text.
- Gates, each with 0 errors: `pixi run lint` (all of the repository), `pixi run typecheck`
  (strict on `examples/`), `pixi run -e studio typecheck-studio` when `studio/server` changes,
  and for the page `pixi run -e studio npm --prefix studio/web run check` and `run lint`.
- Comments, docstrings, messages and documents: Simplified Technical English, short sentences;
  no ruling id, no stage number and no task number in a text that a person reads. The guide
  is pinned on this by a test (Task 3).
- The look of the page does not change: the tokens of `theme.css`, the blocks of
  `src/lib/blocks`, the kit of `src/lib/kit`. A new line of words uses them.

## Review Focus

The five failures that a person who follows the guide will most likely meet, most likely
first. Each has its test in the task that owns it.

1. **A command of the guide that passes in the test but fails in the person's shell** (the
   current folder, a relative path, a script that reads its files from the current folder, a
   write into the repository). Each run block runs with the current folder at the root of a
   temporary folder that holds only a copy of the named folder, at its repository path, with no
   link to the repository; each script takes its paths from its arguments or from
   `Path(__file__)`; the files under the source folder and under `vessels/` are the same before
   and after. `test_each_run_block_gives_the_exit_code_and_the_lines_of_the_guide`, Task 3.
2. **A studio command typed without `-e studio`** (`hs studio`, `hs lsp`, `build-page`): `hs`
   stops with exit code 2. `test_each_studio_command_names_the_environment_studio`, Task 4.
3. **A name or an option that the code spells another way** (`hs.Foilfile`, `--keep`).
   `test_each_hs_name_of_the_guide_is_public` (each `hs.<Name>.<attr>` of the guide resolves on
   `hydrosandbox`) and `test_each_hs_line_of_the_guide_parses` (each `hs ...` line of a
   `console` or `bash` block parses with `hydrosandbox.cli._parser()`), Task 3.
4. **An output of the guide that moves with each change of the package** (the code id, a hash,
   a time, the last digits of a GPU trim): the guide is then wrong after the next commit.
   `test_no_shown_line_holds_an_id_or_a_time`, and the run blocks compare the shown lines,
   Task 3.
5. **One fact in the guide and in the README that later differ**, or a link of the guide to a
   README section that was renamed. `test_no_paragraph_is_in_the_guide_and_the_readme` and
   `test_each_readme_link_of_the_guide_names_a_heading`, Task 3; the move of the two studio
   sections, `test_the_readme_points_to_the_studio_and_the_editor_link_of_the_guide`, Task 4.

## Rulings of the plan (Denis ruled on none)

Each: what, why, and the cost if it is wrong.

- **T1. The craft files of the guide are under `examples/guide/<name>/`.** `examples/` is
  checked strict by basedpyright (`[tool.basedpyright] strict`, `tests/test_pyright.py`) and
  by ruff, so a wrong keyword in a craft of the guide fails a gate. Not `vessels/` (the
  brief), not `studio/server/tests/data/small/` (its free strut end gives `JunctionWarning`,
  an error under pytest; and a core test does not read a studio fixture). Cost: a move of one
  folder and the captions.
- **T2. The split.** The README is the reference: each name, keyword, option, rule and limit
  of the Python interface and of the commands. The guide is the path of a person, in order, and
  links to the README section for a full list; it does not copy a list. The README sections
  "The studio" and "The editor link" move whole into the guide (they are about the use of
  tools, not the interface); the README keeps a short section "The studio and the editor link"
  (what they are and a link), the lines of `hs studio` and `hs lsp` in "The `hs` command", and
  the studio tiers in "Install and test". Cost: a reader of the README follows one link for
  the studio.
- **T3. Each `python` block of the guide is a quote of a file** (`File` or `Part of`); no
  free code. Scripts run by a `Run in a copy of` block. Why: Review Focus 1. Cost: a short
  example needs a file.
- **T4. The commands of the guide run from the root of the repository with the full path of
  the craft file** (`pixi run hs check examples/guide/boat/boat.py`). One sentence gives the
  form for a folder outside the repository (`pixi run --manifest-path <repository>/pixi.toml
  ...`, checked one time in Task 3). Cost: longer paths for a person who works in the craft
  folder.
- **T5. The two real crafts are shown by `Part of` quotes and a link to the whole file**, and
  `hs check` runs on a copy of `vessels/minipoc/`. No command that cuts the kitefoil runs in a
  test (64.8 s in `docs/validation/stage3.md`): its commands are in a `bash` block, parsed
  only. Cost: if the owner wants each whole file in the guide, change `Part of` to `File` (the
  test supports both).
- **T6. The budget of `tests/test_guide.py`:** the default tier part under 15 s in all, each
  test under 10 s; the run block with a trim has the marker `gpu` and takes under 20 s; the run
  block that reads the STEP reference of the MiniPOC has the marker `cad_slow` (the full pass
  only) and takes under 30 s. A caption ending with ` (GPU)` gives `gpu`, with ` (slow: ...)`
  gives `cad_slow`. Cost: a slower block moves to a marker.
- **T7. A send to a page has a time limit of 30 s** (`PAGE_SEND_S`), on the `forget` path
  that the editors have now (`EDITOR_SEND_S` 5 s stays). The carry-over gives 20 to 30 s; 30 s
  leaves room for a large frame on a busy machine. Cost: a page that stops reading for 30 s
  loses its link and connects again.
- **T8. A typed value outside the range of a parameter** still goes to the nearest end, and
  the card now says so in one line under the row until the next change of that row. Cost: the
  card is one line higher while the words show (the two layout tests use the card with no
  words).
- **T9. `test-reference` and `test-oracle-runs` run one time in the close**, after `test-all`,
  though `git diff --stat b6a5a97 -- src/hydrosandbox/solver src/hydrosandbox/sim
  src/hydrosandbox/mesh src/hydrosandbox/case` is empty: the block "Results of stage 4"
  (decision 1), the README and `pixi.toml` say "by hand at the end of a stage and before a
  merge", the last run is at `c51749a`, and the merge question comes right after this close.
  Cost: about 15 minutes of the machine; the other choice is a step of the owner's merge.
- **T10. The look in Zed is open.** The guide states the link as built, from the README
  section and the link design. Three places depend on the look: the jump (looks E and M), the
  line `document_symbols` (looks H and L), the key of the task. Task 4, step 5 says what
  changes when the answers come. Cost: none until the answers.
- **T11. The refusals of the old document forms stay** (`"Vessel"`, `"Servo"`, `"Shaft"` in
  `src/hydrosandbox/project/document.py`): they have a reader, a saved project made on `main`,
  and their tests. Cost: about 20 lines.
- **T12. The carry-over rule.** An item that the guide would otherwise state as a fault, and
  that is small with a clear fix, is a step with its test (Task 2). The other items stay in the
  carry-over (table at the end). The decisions of "For Denis first" are not taken: the guide
  states the behaviour as built and names the limit.

- **T13. The comments of the two real craft files name no ruling and no stage** (ruled after
  the review of Task 3). `vessels/minipoc/minipoc.py` and `vessels/kitefoil/kitefoil.py` hold
  14 comment and docstring lines with a ruling id or a stage number ("ruling W2", "the typed
  MiniPOC of stage 2"). The owner reads these files, and the guide quotes them. Each such line
  says the reason or the source in plain words; no line is added or removed (the line of each
  thing stays); no code changes. It changes the constraint "no file of `vessels/` changes":
  that constraint is about a quote that does not fit, not about the text rule. What follows
  the text of a craft file is made again by its tool (the studio record `minipoc`; the record
  of stage 3 at the close). Cost: one record made again; the provenance words must stay true.

## The inventory of the last deletions

Section 10 of the design, line by line, against the tree at `c51c237`. Evidence: the command
`git grep -n -a -E '<name>' -- . ':!docs/superpowers' ':!.trail'`.

| Item of section 10 | In the tree | Evidence |
|---|---|---|
| `src/hydrosandbox/craft/`, its tests; `hs build`, `hs stations`, `hs schema` | gone | `ls src/hydrosandbox/craft` fails; `hs build\|hs stations\|hs schema`: no hit |
| the guide `docs/write-a-craft.md` | gone; written again (Tasks 3, 4) | not in `docs/` |
| `vessels/minipoc/define.py`, `make_tables.py`, the YAML and CSV files; the kitefoil the same | gone | `vessels/minipoc/` holds `minipoc.py`, `assets/`, `project/`; the one CSV is the propeller curve, a source |
| `hs.Vessel`, the tuple classes, `hs.Servo`, `hs.Shaft`, `MeshPlan`, `PartPlan`, `Config`, `Lattice`, `Viscous` | gone as code | hits are history comments of tests (`tests/mesh/test_solve.py`, `tests/test_placement.py`), the guards `test_readme.py:80` and `test_mechanism.py:580`, and the refusals of T11 |
| the import report, the gate `source_position`, the search of junctions, `scripts/make_section_tables.py` | gone as code | `source_position`: `tests/test_readme.py:37` (a guard), `tests/baseline/` (rulings), `studio/web/src/lib/panels/notgood.test.ts:249,282` (a sample name: candidate 2) |
| the studio: YAML text modules, piece tabs, key rows, places of keys, the YAML text card; protocol 5 | gone | `yaml\|KeyRows\|piece` in `studio/`: the refusal tests of a YAML path and of protocol 4 (`test_app.py:60,291`), and the word "piece" in names of a long-name test |

Old surface that no reader uses, beyond section 10:

| # | Candidate | Evidence | Action |
|---|---|---|---|
| 1 | the pixi task `lint-studio` (`ruff check studio/server`) | `git grep lint-studio -- . ':!docs/superpowers'`: only `pixi.toml:137`; `pixi run ruff check --show-files . \| command grep -a -c studio/server` gives 39 files: `pixi run lint` checks them | delete |
| 2 | the sample gate name `source_position` in `notgood.test.ts` | `git grep source_position -- src studio/server studio/web/src ':!*.test.ts'`: no hit; the gate is `source_distance` | rename the sample to `source_distance` (no deletion) |
| 3 | README "Documents" names `2026-11-28-studio-workbench-design.md` (the YAML editor) as "Design of the studio" | the only reference to it outside `docs/superpowers` (`git grep -o 'docs/superpowers/specs/[^ ]*'`); section 8 and the link design replace it | the line names section 8 and the link design as the design of the studio, the page redesign as the source of the look, and the guide (no deletion: the specs stay) |

Looked at and kept, each with a reader: each file of `scripts/` (each has a pixi task, a test or
a data file that names it), `studio/web/scripts/*.mjs`, the four helper modules of the page
that a first grep missed (`panel_state`, `pointed`, `tree_open`, `work`: each is imported as
`*.svelte.ts`), each fixture of `tests/data/`, `tests/*/data/` and `studio/server/tests/data/`,
`vessels/minipoc/assets/positions.json` (`tests/importers/test_gomboc.py`), `examples/*.py`
(the README), each pytest marker (`cad_slow` 11 files, `validation_slow` 12, `reference_slow`
10, `tables` 31, `gpu` 40, `record_blas_threads` 5), each other pixi task, the long-name
"piece" row of `e2e/shell.spec.ts:309-356` (a group row that selects nothing: the page still
has such rows; a rename of words only would cost an end-to-end run). Count: 1 deletion, 2 edits
of words.

---

### Task 1: The last deletions

**Files:**
- Modify: `pixi.toml` (delete the task `lint-studio`), `README.md` (section "Documents"),
  `studio/web/src/lib/panels/notgood.test.ts`

**Interfaces:** Consumes nothing. Produces no name.

- [ ] **Step 1: check the evidence again** on the tree of the task: the three commands of the
  table above give the same hits. A new hit is a reader: stop and report it; delete nothing.
- [ ] **Step 2: the changes.** Delete the line `lint-studio = ...` of `pixi.toml`. In
  `notgood.test.ts` lines 249 and 282: `source_position` becomes `source_distance`. README
  "Documents": the design of the studio is section 8 of the craft design and the link design;
  the look and the layout come from `2026-11-29-studio-page-redesign-design.md`; the workbench
  design is history. Add no line for the guide yet (Task 4 adds it).
- [ ] **Step 3: run** `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 pixi
  run -e studio npm --prefix studio/web test -- src/lib/panels/notgood.test.ts`. Expected: all
  pass. `pixi run lint`. Commit: `Last deletions: pixi task lint-studio (pixi run lint checks
  studio/server, 39 files); notgood sample gate source_distance; README Documents names the
  viewer and link designs`.

### Task 2: The small fixes of the carry-over

**Files:**
- Modify: `studio/server/hydrosandbox_studio/session.py`, `studio/server/hydrosandbox_studio/app.py`,
  `studio/server/hydrosandbox_studio/maker.py`, `studio/web/src/lib/panels/params.ts`,
  `studio/web/src/lib/panels/ParametersCard.svelte`, `studio/web/src/lib/blocks/tree_keys.ts`,
  `studio/web/src/lib/blocks/Tree.svelte`, `README.md` (the studio limits that these fixes
  change)
- Test: `studio/server/tests/test_session.py`, `studio/web/src/lib/panels/params.test.ts`,
  `studio/web/src/lib/blocks/tree_keys.test.ts`

**Interfaces:** Consumes the `forget` path of `Session.open` (`session.py:221-240`, `_forget`
at `:274`). Produces `PAGE_SEND_S = 30.0` in `session.py`; `outsideWords(row, value)` in
`params.ts`; a `repeat` argument of `moveOf` in `tree_keys.ts`.

Items (T12): the time limit on a send to a page (first item of the carry-over of stage 5);
parked N1 (`session.py`, `_watch_files`); parked N3 (`maker.py:697`); T10 M10 (a typed value
outside the range, from "What stage 6 must take"); T11 N4 (a held V).

- [ ] **Step 1: tests first.**
  - `test_session.py::test_a_page_that_does_not_read_is_forgotten_and_the_other_page_goes_on`:
    with `session.PAGE_SEND_S` set to 0.2 s by `monkeypatch`, one page whose send never ends
    and one page that reads; the next message reaches the second page within 1 s, and the
    `forget` of the first page is called one time.
  - `test_session.py::test_a_stopped_name_is_released_when_the_known_digest_of_its_file_moves`:
    a stopped cut name in `_released[path]`; `_watch_files` with a digest of `path` in
    `_outside` that is not the known digest; then the name is no longer held for `path`.
  - `params.test.ts`: `outsideWords(row, 95)` for a row of range 45 to 75 is
    `"95 is outside 45 to 75: 75 is used"`; for a value in the range it is `null`.
  - `tree_keys.test.ts`: `moveOf(rows, open, from, "v", true).eye` is `null`; with `false` it
    is the eye of the row (as now); an arrow key with `true` moves the focus as now.
  Run them; expected: the four fail.
- [ ] **Step 2: the changes.**
  - `session.py`: `_send` uses `anyio.fail_after(PAGE_SEND_S)` for a page and
    `EDITOR_SEND_S` for an editor. The docstrings of `_send`, `open` and the module, and the
    log words of `_forget`, say "a client", with the two limits. `app.py`: the
    `TimeoutError` branch at `:131` closes a page late as it closes an editor; its log words
    name the role.
  - `session.py`, `_watch_files`: when `known_digest(path)` is not the digest of the load,
    drop the stopped names of `_released[path]` (the fix that the carry-over gives).
  - `maker.py:697`: `wait = (`.
  - `params.ts`: `outsideWords`. `ParametersCard.svelte`, `commit`: when the typed value is
    outside the range, keep the words for that row and show them in a `params-words` line under
    the row; the next change of that row removes them.
  - `tree_keys.ts`: `moveOf(rows, open, from, key, repeat)`: a repeated key gives no `eye` and
    no `open`. `Tree.svelte`, `key()`: give `event.repeat`.
  - README "The studio", limits: the line on a typed value outside the range says that the
    card says so. (Task 4 moves this section into the guide.)
- [ ] **Step 3: run** under the memory cap: `pixi run -e studio pytest -q
  studio/server/tests/test_session.py studio/server/tests/test_app.py` and the page unit tier
  `pixi run -e studio test-page`. Expected: all pass; the page tier under 10 s. `pixi run
  lint`, `pixi run -e studio typecheck-studio`, page `check` and `lint`. Commit with the
  counts, for example `Studio carry-over fixes: page send limit 30 s on the forget path, stopped
  names released when the digest moves, typed value outside the range says so, held V toggles
  once; test_session N passed, test-page N in N s`.

### Task 3: The guide, part 1: from an empty folder to a kept trim

**Files:**
- Create: `docs/write-a-craft.md` (sections 0 to 12 and 15 of the table below),
  `tests/test_guide.py`, `examples/guide/smallest/smallest.py`, `examples/guide/boat/boat.py`,
  `examples/guide/boat/boat.params.json`, `examples/guide/boat/trim.py`,
  `examples/guide/mistakes/twice.py`, `examples/guide/mistakes/too_heavy.py`,
  `examples/guide/mistakes/too_heavy.params.json`
- Modify: `tests/test_import_boundary.py` (`OUTSIDE_ALLOWED` gets `"examples": set()`)

**Interfaces:**
- Consumes: `hydrosandbox.cli.main` and `hydrosandbox.cli._parser`; the public names of
  `hydrosandbox`; the two craft files of `vessels/` as they are.
- Produces: the caption grammar of the guide (below), used by Task 4.

**The caption grammar** (the line before a fenced block; as `main:tests/test_guide.py`):
``File `<path>`:`` (the block is the whole file); ``Part of `<path>`:`` (a run of whole lines
of the file); ``Run in a copy of `<folder>/`:`` with an optional ` (GPU)` or ` (slow: <why>)`
(a `console` block: a line `$ hs ...` runs `hydrosandbox.cli.main` in the process; a line `$
python <path> [args]` runs the script by `runpy.run_path` with `sys.argv` set; the lines after
it are lines of its output, stdout then stderr, in order, `...` is a gap; a line ending with
`# exit N` gives the exit code). The current folder is the temporary root; the copy is at
`<root>/<folder>`. A `bash` or `json` block is not run.

**The sections of the guide.** One line each: what it must say; the block that the test runs;
the source of the facts. Write no fact that the source does not give; a missing fact is a
finding in the report.

| § | Title | What it must say | Block run in the test | Source |
|---|---|---|---|---|
| 0 | (head) | What the guide is; how the captions work; type `pixi run hs` for `hs` and `pixi run python` for `python`, from the root of the repository (T4), with the `--manifest-path` form; body axes; the unit in each keyword; contents | none | old guide head; README "Conventions" |
| 1 | The smallest craft | A body, one foil of two typed sections, `axes=hs.Axes.BODY`, `solve(p)`; what `hs check` prints and the exit codes 0, 1, 2 | `File examples/guide/smallest/smallest.py`; run `hs check examples/guide/smallest/smallest.py` | design 7.1; README "A craft file", "The `hs` command" |
| 2 | The file and its axes | `craft(p)`, `solve(p)`, nothing at import, `hs.load`; why `axes=` is needed; `hs.Axes` words for a file in CAD axes; the origin does not move | `Part of` the smallest craft | design 7.1; README "A craft written in the axes of its CAD model" (link for the rules) |
| 3 | Parts, joints, flaps and actuators | the boat: a foil with a named flap on a rake joint, a strut with `ends_on`, a rudder on a yaw joint, the other side by `hs.reflected`, a propeller with `limits_revps`, `hs.FirstOrder`; a thing with no actuator follows its command at once; the commands `<name>_cmd` | `File examples/guide/boat/boat.py`; run `hs describe examples/guide/boat/boat.py` (the controls) | design 7.2; README "A craft defined in Python" (link for the rules) |
| 4 | Three kinds of shape | typed sections (the boat); a `.foil` file (`hs.FoilFile`, elements, `span_m` of a flap, the hinge of the file); a solid of a STEP file (`hs.SolidFile`, `hs.Placement`, the cuts and the store, 64.8 s for the first cut of the kitefoil in the record) | `Part of vessels/minipoc/minipoc.py` (`front_parts`, `aft_unit`); `Part of vessels/kitefoil/kitefoil.py` (the `SolidFile` lines) | design 6.1, 7.2; README "A part from a `.foil` file", "A part cut from a solid"; `docs/validation/stage3.md` |
| 5 | Mass | `hs.Body(mass_kg, cg_m, gyradius_m=...)` or `inertia_cg_kgm2=`; a point mass and its `on=` | `Part of` the boat | design 7.1; README "Use from Python" |
| 6 | Parameters and load cases | `p.number(name, value, low=, high=)`; the params file, its sets and `use`; a set is a load case; the head line of a command names the set; `hs.load(path, params=...)` | `File examples/guide/boat/boat.params.json`; run `hs describe` (the set line) | design 7.4; README "Parameters and the params file" (link) |
| 7 | The solve settings and the mesh | `solve(p)` and `hs.Solve` (time step, speeds, `tables=`); the gates; `hs check`, `hs mesh --out build/guide/mesh`; the drag tables step (`tables="kept"`, `hs.tables_needed`, `make-tables`) shown on the MiniPOC | run `hs check` on the boat and on a copy of `vessels/minipoc/` | design 6.5, 6.8; README "Gates", "The drag tables step" |
| 8 | A trim and the kept results | `trim.py`: load, mesh, build and trim with `hs.Store(<folder>)` given as its argument; for the set in use; a second run reads the trim back; `hs status --kept` says `current`; the status of the other set (`trim.py` prints it, by `hs.load(path, params="light")`) says `out of date` with `mass` | `File examples/guide/boat/trim.py`; run (GPU) `python examples/guide/boat/trim.py build/guide/kept`, then `hs status examples/guide/boat/boat.py --kept build/guide/kept` | design 6.7; README "Kept results and the store", "`hs.status`" (link for the limits) |
| 9 | Sensitivities | `hs.sensitivity(path, of, to, trim=...)`: two step sizes, a fraction of the range | none: a link (the README block runs it) | design 7.4; README "`hs.sensitivity`" |
| 10 | References and distances | `hs.Reference(path, placement, measure=, match=)`; a shell named as an element matches that part; `hs references`, `hs distance` | `Part of vessels/minipoc/minipoc.py` (the references); run (slow: reads a STEP file) `hs references` and `hs distance` on a copy of `vessels/minipoc/` | design 7.3; README "Outside files: placement and references" |
| 11 | Move the joints, see the craft in Rhino | `hs pose --set rake=2deg` (the named points of each part); `hs export rhino --out build/guide/boat.3dm --body` | run both on the boat | README "The `hs` command" |
| 12 | Two real crafts | the MiniPOC file from top to bottom (the axes of the Gomboc project, the helpers that make one unit two times, the sources of each number in a comment) and the kitefoil file (a solid craft at the origin of its CAD file); each is the form to judge against an older boat definition | `Part of` quotes of both files; the kitefoil commands in a `bash` block (T5) | the two files; design 7; README "Vessels" |
| 15 | Read a refusal | an error has a kind, a message and data (`HsError`); the one line on stderr with the file and the line of the craft file; exit 2; a value of a set outside its range names the params file; a gate that fails gives exit 1; `--json` gives `{"error": ...}`; in the studio: the band, the list of the state chip, the line in the editor (Task 4 writes that part) | run `hs check examples/guide/mistakes/twice.py  # exit 2` and `hs describe examples/guide/mistakes/too_heavy.py  # exit 2` | `src/hydrosandbox/errors.py`; README "The `hs` command" (exit codes); the block "Results of stage 5", decision 15 |

Sections 13 (the studio) and 14 (the editor link) are Task 4.

- [ ] **Step 1: the test first** (`tests/test_guide.py`; the blocks and the matcher from
  `main:tests/test_guide.py`, without the YAML key reference). The test reads the guide inside
  each test, not at import (the old test read it at import: a missing file is then an error of
  the collection). First write `docs/write-a-craft.md` with its title line and section 0 only.
  - `test_the_guide_has_each_kind_of_block`: each `console` block is a run block; each
    `python` block is a `File` or `Part of` quote (T3); a guide with no `File`, no `Part of`
    or no run block fails.
  - `test_each_quoted_file_is_the_file_on_disk`: `File` equal; `Part of` a run of whole lines.
  - `test_each_run_block_gives_the_exit_code_and_the_lines_of_the_guide` (one case for each run
    block; the marks of T6): the exit code and the shown lines; the root holds no symbolic
    link; the files under the source folder and under `vessels/` are the same (path and
    `st_mtime_ns`) before and after.
  - `test_each_hs_line_of_the_guide_parses`: each line of a `console` or `bash` block that
    holds `hs <command>` parses as `main` parses it: take off `$ `, `pixi run`, `-e <env>`, a
    `# ...` comment and a last `\` (join the next line), split with `shlex`, then
    `_parser().parse_args(_joined(args))`; a `_UsageError` (the error class of `_Parser`, it
    does not exit) is a failure with the line. It never calls `main` for `studio` or `lsp`.
  - `test_each_hs_name_of_the_guide_is_public`: each `hs.<Name>(.<attr>)*` of the guide
    resolves by `getattr` from `hydrosandbox`.
  - `test_no_shown_line_holds_an_id_or_a_time`: no shown output line holds `hs.code_id()`, a
    run of 12 or more hex digits, or a clock time; no shown number of a GPU trim has more
    than 3 significant digits.
  - `test_the_guide_names_no_stage_and_no_ruling`: the prose outside the blocks has no
    `stage <digit>`, no word `ruling` and no ruling id (`[A-Z]{1,2}\d{1,3}` as a whole word,
    with a list of the allowed words, such as a NACA name, given in the test).
  - `test_shown_lines_and_gaps`: the matcher (from the old test).
  - `test_no_paragraph_is_in_the_guide_and_the_readme`: no paragraph or list item (outside the
    blocks, spaces made one, 20 words or more) is in both files. Why here: the guide links to
    README lists and must not copy them (T2).
  - `test_each_readme_link_of_the_guide_names_a_heading`: each `../README.md#<anchor>` of the
    guide is the anchor of a heading of the README (lower case, spaces to `-`, other marks
    removed), and each `docs/write-a-craft.md#<anchor>` of the README is the anchor of a
    heading of the guide.
  Run `pixi run pytest -q tests/test_guide.py` on the guide with section 0 only. Expected: the
  tests of the blocks fail with "no block"; the link and paragraph tests pass.
- [ ] **Step 2: the crafts.** Write the files of `examples/guide/`, each with a module docstring
  that says what it shows and the axes. No free strut end near a part (a `JunctionWarning` is an
  error under pytest). `boat.py` solve: `tables=None`, the default engine. `trim.py` takes the
  store folder as its one argument and prints only stable words and rounded numbers.
  `mistakes/` has a docstring line "This file has a mistake on purpose: section 15 of the
  guide". Check one time by hand, and write the result in the report: `pixi run hs check
  boat.py` from `examples/guide/boat/` (does pixi keep the current folder?), and the
  `--manifest-path` form from a folder outside the repository.
- [ ] **Step 3: the guide**, sections 0 to 12 and 15 of the table, in Simplified Technical
  English. The guide does not copy a README list: it links to the section
  (`../README.md#<anchor>`). It states each limit that a person meets on the path (one line and
  a link), as built: a craft file is one Python file; a kept result holds the code id, so a
  change of the package makes it out of date; the platform of the reference engine holds no
  thread count; the kitefoil is not in the warm-equals-cold check; with no `--kept` nothing is
  kept from one command to the next.
- [ ] **Step 4: run** under the memory cap: `pixi run pytest -q tests/test_guide.py
  tests/test_import_boundary.py tests/test_pyright.py -m "cad_slow or not cad_slow"` (the
  `gpu` block needs the GPU: read `nvidia-smi` first). Expected: all pass; the times of T6 (give
  the time of each test with `--durations=0` in the report). `pixi run lint`, `pixi run
  typecheck`. Commit with the counts and the times.

### Task 4: The guide, part 2: the studio and the editor link; the README cut

**Files:**
- Modify: `docs/write-a-craft.md` (sections 13 and 14; section 15 gets its studio and editor
  part), `tests/test_guide.py`, `README.md`

**Interfaces:**
- Consumes: the caption grammar and `tests/test_guide.py` (Task 3); the README sections "The
  studio" (`README.md:2545-2704`) and "The editor link" (`:2706-2809`) after Task 2;
  `.zed/settings.json`, `.zed/tasks.json`.
- Produces: the README without the two sections; the guide link in "Documents" and at the
  head of the README.

| § | Title | What it must say | Block run in the test | Source |
|---|---|---|---|---|
| 13 | See the craft in the studio | moved from the README: the install and the start (`pixi run -e studio build-page`, `pixi run -e studio hs studio <craft.py>`); the loop "change the file in your editor, save, see"; the tree, the cards, the parameters card, the job card, the tab of a file; the options; the limits. Add, as built: the limit T3 M11 (a change that a craft file makes to an object of `hydrosandbox` in memory stays for the life of the worker process); a save with equal bytes starts nothing (decision 3); a job that runs holds the next change (decision 4); `hs studio --kept` by hand starts a second server (decision 18); a file tab is in body axes with the grid moved (decision 10) | `bash` blocks, parsed only | README "The studio"; design 8; the block "Results of stage 5" (decisions 3, 4, 10, 15, 17, 18) |
| 14 | Follow the craft in Zed | moved from the README: what `hs lsp` is, what shows in the editor, the cursor and the jump, the install in Zed, the project settings, the task, "when nothing shows", the options, the limits. Add, as built: a server that the editor starts has no store folder unless the arguments give `--kept` (decision 2), runs in the memory unit of Zed with a limit of 8 GB of address space (decision 1), and ends 10 s after its last client; Zed must be started from a terminal that has `~/.cargo/bin` on its `PATH`; nothing of the link was checked in a real editor yet (T10) | `File .zed/settings.json`, `File .zed/tasks.json`; `bash` and `json` blocks, parsed only | README "The editor link"; the link design, "Results"; the block "Results of stage 5" (decisions 1, 2, 8, 9) |
| 15 | (the end of section 15) | where a refusal shows in the studio (the band names the file; the list of the state chip gives the kind, the line and the message) and in Zed (a finding with the source `hs` on its line); the log of a studio server that `hs lsp` started | none | README "The studio", "The editor link" |

- [ ] **Step 1: tests first** in `tests/test_guide.py`:
  - `test_the_readme_points_to_the_studio_and_the_editor_link_of_the_guide`: the README has no
    heading "The studio" and no heading "The editor link"; it links to the anchors of sections
    13 and 14 of the guide; the guide has both headings and lists them in its contents.
  - `test_each_studio_command_names_the_environment_studio`: each line of a block of the guide
    or of the README that runs `hs studio`, `hs lsp`, `build-page`, `test-studio`, `test-page`
    or `e2e-page` through `pixi run` has `-e studio` (a guard: it passes before the move too).
  Run them; expected: the first fails.
- [ ] **Step 2: the move.** Cut the two README sections into sections 13 and 14 of the guide;
  edit the words for the order of the guide, add the lines of the table, and keep each fact.
  Add sections 13 and 14 to the contents of section 0. In the README: a section "The studio
  and the editor link" of at most six lines with the links; `(see "The studio")` in "The `hs`
  command" and the closing lines of the old studio section (`README.md:2703-2704`, "The
  section "The editor link", next after this one") become links to the guide; the head of the
  README gets one line "To write a craft file, read `docs/write-a-craft.md`"; "Documents" gets
  the guide.
- [ ] **Step 3: section 15, its studio and editor part.**
- [ ] **Step 4: run** under the memory cap: `pixi run pytest -q tests/test_guide.py
  tests/test_readme.py` (the README test keeps its asserts: the gate table, the 11
  `step_ratio` rows, the files under its temporary folder). Expected: all pass. `pixi run
  lint`. Commit. Task 4 closes here.
- [ ] **Step 5 (a standing order, not a part of Task 4): when the answers of the owner's look
  in Zed come** (the steps are in `~/claude-scratch/2026-12-05/stage5-task19/look/STEPS.md`;
  the close does not wait for them). For each answer, one commit with its test, then that look
  again:
  - E or M "no jump": `takeFocus: true` in `lsp/server.py`, else `"--editor", "zed -e"` in the
    `arguments` of `.zed/settings.json`; the guide follows (its `File` quote fails until it
    does).
  - H or L "a wrong outline": delete `"document_symbols": "on"` from `.zed/settings.json`, and
    its lines in the guide.
  - A key for the task: the keymap example in section 14.
  - Each other "no" (A, B, C, D, F, G): a fault: its fix and its test, and the guide line.
  - The words "save the file" of `lsp/server.py:472` and `:603`: true only if Zed sends
    `didSave` for a save with no change; the look says which.
  Then the link design gets its answers in its block "Results".

### Task 5: Close (the controller)

- [ ] **Step 1: the whole tiers, one time each on the final tree**, each with its time against
  its budget: `pixi run -e studio test-studio` (60 s), `pixi run -e studio test-page` (10 s),
  `pixi run -e studio e2e-page` (300 s), `pixi run test-all` (about 10 min; it holds the
  `cad_slow` block of the guide). Then `pixi run test-reference` and `pixi run
  test-oracle-runs` (T9; the last line must say 13 checked). The recorder `--check` for both
  crafts (`scripts/record_studio_session.py`). The build of the Zed extension
  (`~/.cargo/bin/cargo build --target wasm32-wasip2 --release` in `editors/zed`) only if
  `editors/zed` changed. A time above its budget is in the first line of the close.
- [ ] **Step 2: the gate measure, one time** (Task 2 changed the server and the page):
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 pixi run -e studio python
  scripts/measure_viewer.py --out ~/claude-scratch/2026-12-05/stage6-close/gate`, the page built,
  the GPU idle, no other heavy job. A median above 0.5 s is a failed gate: first line, stop.
- [ ] **Step 3: the record of stage 3**, only if `git diff --stat c51c237 -- src scripts
  vessels tests/baseline` is not empty (the brief names `src/`, `scripts/` and
  `tests/baseline/crafts.py`; the block "Results of stage 4" names `vessels/` and all of
  `tests/baseline` too: the union is used). `pixi run python -m scripts.report_stage3 <a new
  store folder with a copy of the drag_table folder of
  ~/claude-scratch/2026-12-04/stage4-wave-a/store_record> --fresh --against
  ~/claude-scratch/2026-12-04/stage4-wave-a/store_record/report_cache.json`. Every number
  equal by bits; else stop and report.
- [ ] **Step 4: the README counts** of the final tree (`test`, `test-all`, the studio tiers
  with their times; `test-reference` with its date).
- [ ] **Step 5: the final review** by two reviewers, who run nothing: (1) the guide against
  the code and the design: sections 6, 7 and 8 line by line against the guide; section 10 and
  the inventory of this plan against the tree; the split T2 (no fact in two places, no README
  list copied); Simplified Technical English; the decisions of "For Denis first" stated, not
  taken. (2) The fixes and the tests: Task 2 against the carry-over items, the five lines of
  Review Focus against their tests, the budgets of T6, the tier and gate numbers. One fix wave,
  then a scoped re-review.
- [ ] **Step 6: the block "Results of stage 6"** in the design: what exists (the guide, its
  test, the crafts of `examples/guide/`); the deletions with their evidence; the fixes; the
  tiers and their times; the gate; the record (or why it did not run); the rulings T1 to T12
  and those of the run; the carry-over that is left (the table below, with what the run
  added); what is open for Denis.
- [ ] **Step 7: the question of the merge**, to the owner; this plan does not merge. With the
  question: `main` (`6f546ba`) is an ancestor of the branch, so a fast-forward is possible;
  `FROZEN_AT` of `tests/baseline/test_frozen_keys.py` moves from `c6dc007` to `c51749a` at the
  merge (the block "Results of stage 4"; a squash merge loses both commits: the test then
  cannot read them); the decisions that wait (20 of stage 5, 10 of stage 4, 5 of stage 3);
  the look in Zed; the time limit of T7 and the other fixes of Task 2 in the gate numbers.

## Where the carry-over goes

Taken (Task 2 unless named): the time limit on a send to a page (T7); parked N1; parked N3;
T10 M10 (T8); T11 N4; T3 M11 as a limit line (Task 4); "What stage 6 must take": the README
sections "The studio" and "The editor link" (Task 4), the answers of the look (Task 4, step 5).
Stated as built in the guide, not changed: T10 M4 (the first write formats the params file
again) and T10 N5 (a move within half a step of an off-step value is not sent), both already
stated in the README limits.

Left in the carry-over (T12: not a fault that the guide must state, or no small clear fix). A
line that this plan did not read again in the code is "left, not checked again", never "done".

| From | Lines | Taken or done | Left |
|---|---|---|---|
| Stage 5, "Carry-over" | 51 | 6 taken (the send limit, N1, N3, T3 M11, T10 M10, T11 N4) | 45: B-M1 (`O_APPEND`) to B-M7, the T18a and T18b items, the other server, page, test and measure lines, the core items (T2 M1 to M9, T10 `write_params`, the comment `mesh/mesh.py:139-141`), the two document lines |
| Stage 4, "Carry-over" | 8 | done in stage 5: line 1 (N1 to N8) and line 3 (the build time of `tests/baseline/crafts.py:138`; `hs studio` names no top file); line 5 (the record of stage 3 again) is Task 5, step 3; line 4 (`FROZEN_AT`) goes to the merge question | line 2 (the five items of the final review, not checked again), line 6 (the cold test store, a stated fact), the group rule of line 7 (its 255 s comment is done), the store of a studio "save as" of line 8 (the other parts are done) |
| Stage 3, "Carry-over" | 4 | line 1 done in stage 4; most of line 2 done in stage 4; of line 3 the reads of deleted things (stage 5) and the lock of the CAD session (one worker thread, S1); of line 4 the two messages of `case/cases.py` (no message names a stage now: the one hit is the docstring at `:9`) | `hs.export.points` with a store; the store of a studio "save as"; the 79 docstring lines that name a stage as history; the cut time of the kitefoil in several texts |
| Stage 2, "Carry-over" | 16 items | 6 done by later stages, by their Results blocks: `hs.reflected`, `span_m`, `hs.Placement` and `hs.Reference` with `AxesMap` deleted, `loads.element`, the yaw sign (in the record of stage 3), the reads of deleted things in the studio | 10, not checked again: the required `sections` field, the sampling settings of `hs.Solve`, the baseline keys (a viscous flight, a case, the kitefoil flights: Y28), the foot on tied stations, K0 at 9 digits (a stated limit), the `Mesh` pickle (not done, stage 4), `"no-source"` (a stated limit), `hs project types` and the four commands, the 8 `actuator_limits` keys and the parked items of that line, the note on 83 test files |

## What the plan does not do, and what waits for Denis

Not done: no merge; no decision of "For Denis first" (stages 3, 4 and 5) is taken; no studio
feature (no "load again", no second worker, no store default, no capped scope for a server
that the editor starts); no change of a craft file of `vessels/`; no new public name of the
core; the specs and plans of earlier work stay as history (no "superseded" line is added to
them); the stage words of the README outside the sections that Tasks 1 and 4 edit (24 lines
name a stage, many as the name of a record file) stay.

Waits for Denis: the merge (Task 5, step 7); the look in Zed and its answers (Task 4, step 5);
the 35 decisions of stages 3 to 5; T1 (the place of the guide crafts), T2 (the split of the
README), T5 (quotes of parts, not whole files) and T7 (30 s), which he can change at small cost.
