# Craft in Python, stage 5: the viewer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** `hs studio craft.py` shows a craft that is defined in a Python file, follows the craft
file, its params file and its outside files, and changes only the parameters; a change of a
mass, of the incidence or of a place of a file shows its shape in under 0.5 s on the MiniPOC.

**Architecture:** Two processes. A warm worker process owns the craft: it runs `hs.load`, makes
each document and each array of the picture and sends them through its pipe. The server process
imports no module of the core: it watches the files, keeps the last messages (the last good
picture), talks to the page and starts, stops and replaces the worker. A picture comes in two
parts: the shape with no lattice at once, then the mesh, the checks, the references, the sources
and the states of the kept results as jobs of the same worker.

**Tech Stack:** Python 3.14, numpy, pixi, pytest, basedpyright, ruff; Starlette, uvicorn,
websockets, anyio (environment `studio`); SvelteKit 3, Svelte 5, three.js, CodeMirror 6 with
`@codemirror/lang-python`, Tailwind 4, shadcn-svelte, runed, vitest, Playwright with the Chrome
of the machine. From Task 17: no CodeMirror in the page (S48). Tasks 18 and 19: the Language
Server Protocol by hand on the standard library and `websockets`; Rust (`wasm32-wasip2`,
`zed_extension_api` 0.7.0) for the Zed extension only.

**Spec:** `docs/superpowers/specs/2026-12-01-craft-in-python-design.md` (sections 8, 9, 10, 6.2,
6.5, 6.6, 7.4, 13, 14; the block "Results of stage 4"). Facts with file and line:
`/home/denis/claude-scratch/2026-12-01/python-craft/stage5-inventory.md` ("the inventory", made
at b6a5a97; sections 1 to 7; read the sections that your task names). The look and the layout
that the owner approved are in the older studio designs that inventory 5.1 lists; they stay.
Tasks 17 to 19 build `docs/superpowers/specs/2026-12-05-editor-link-design.md` ("the link
design": decisions 1 to 7 and the four answers of Denis; it replaces the code card of design
8). The facts on Zed 1.31.0 are in `/home/denis/claude-scratch/2026-12-05/lsp-spike/notes.md`
("the spike notes"), with the spike server `craft_lsp.py`, the extension `zed-extension/` and
the copies of the Zed source `zed-src-1.31.0/` in the same folder.

## Global Constraints

- Work only in the worktree `/home/denis/claude-scratch/2026-12-01/craft-python-worktree`
  (branch `craft-python`). Never read from or write to `/home/denis/myGit/hydrosandbox3`.
- Commands: `pixi run ...` from the worktree root; the studio in the environment `studio`
  (`pixi run -e studio ...`, also for `npm` and `node`). No bare `python`. In zsh quote globs.
  `grep` is ugrep: use `command grep -a`.
- Each heavy job (a pytest run, a page build, a server under test, a browser run, a measure)
  runs under `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>` (the
  core tiers `test`, `test-all`, `test-reference` start their own 16 GB scope). One heavy job
  at a time. `/tmp` is a RAM disk: scratch files, stores, copies and outputs go to
  `~/claude-scratch/2026-12-05/stage5-taskN/` (N = your task). One GPU, shared: read
  `memory.free` of `nvidia-smi` first and leave 1 GB free. A long-lived process holds no GPU
  memory while it is idle.
- The owner's own studio server runs from his main checkout. A task never ends a process that
  it did not start (end a server by its exact pid), never uses port 8765 or the port of a
  server that it did not start (a test takes a free port, or the fixed test ports 4173 and
  8791 of the tiers of the worktree), and builds the page only in the worktree.
- The worktree has no pixi environment `studio`, no `node_modules` and no page build: Task 3
  runs `pixi install -e studio`; Task 5 runs `pixi run -e studio npm --prefix studio/web ci`.
- Nothing is written under `vessels/` or `tests/baseline` by a test, a record or a measure
  (they are inputs of a measurement record). `tests/baseline/typed_crafts.json` does not
  change in this stage.
- **Tests are a cost to the owner.** Budgets: `test-studio` under 60 s; `test-page` under
  10 s; `e2e-page` (build, replay, server) under 5 minutes; no single test above 10 s (this
  plan names none). A task runs only the test files of its change, one time on its final tree;
  a page task may run the whole unit tier (it is under 10 s), with `check` and `lint`. No
  other whole tier in a task: the controller runs the studio tiers and `pixi run test-all` one
  time at the end. Reviewers run nothing. A server test file starts one worker process for the
  whole file where it can; a test that ends the worker has its own.
- **The time gate** (design 8, S14): under 0.5 s, hard. The band, the measure and the craft
  are never changed to pass. A miss is reported with its numbers; the owner rules.
- Do not stage `.trail/` or `.superpowers/`. Stage files by path, never `git add -A` or `-a`.
  No `git stash`, no amend, no `trail`. Commits: one line, a short subject plus the facts and
  numbers that matter, no co-author line.
- A refactor deletes the old surface and moves its callers in the same commit. No shim.
- **No new physics.** Every equation traces to a paper of the corpus. This stage adds none: a
  new formula in a task is a finding, reported and not built.
- Body axes inside the core: +x forward, +y starboard, +z down. The unit is in each keyword.
- No `scipy` import in `src/`, `tests/`, `scripts/`, `vessels/`. No global state in `src/`
  (the guard `tests/definition/test_station_rule.py`). The layer rule of
  `tests/test_import_boundary.py` holds; a new core module goes in an existing component. The
  core names the studio server only as a text; the server package may import the core, never
  the reverse.
- Gates, each with 0 errors: lint `pixi run ruff check src tests scripts vessels examples` in
  Tasks 1 to 3, from Task 4 `pixi run lint` (all of the repository); types `pixi run
  typecheck`, from Task 4 also `pixi run -e studio typecheck-studio`; the page `npm run check`
  and `npm run lint`.
- Comments, docstrings, messages and documents: Simplified Technical English, short sentences;
  no ruling id, no stage number and no task number in a text that a person reads.
- The look of the page does not change: the shell, the tokens of `theme.css`, the blocks of
  `src/lib/blocks`, the kit of `src/lib/kit`. A new card uses them.

## Review Focus

Five failures that a person who uses the viewer will meet, most likely first. Each has its test
in the task that owns the code.

1. **A save of the craft file while a load or a job runs.** The page must end on the picture of
   the last save, and no older picture may come after a newer one. Task 4 (the loop), Task 8 (a
   save while a job runs).
2. **A slider that is dragged fast.** At most one change waits for its picture; the last value
   wins; the params file holds the last value. Task 10.
3. **A craft file with a syntax error or an endless loop at the first open.** There is no last
   good picture: the page shows the band and the code; the server stays alive; the next save
   gives the picture. Task 3 (the load limit), Task 4, Task 9. (From Task 17 the page shows
   the band only, and the editor shows the error on its line: the test moves to
   `e2e/state.spec.ts`, Task 17; the editor side is Task 18.)

The five failures of the editor link are in "Review Focus of the editor link", at the head of
Tasks 17 to 19.
4. **An outside file that is replaced or deleted while it is read** (an export from Gomboc or
   from the CAD tool writes in two steps). No error stays on the page after the file is whole
   again. Task 4.
5. **A params file whose set in use names a parameter that the craft file does not ask** (a
   parameter was renamed). The band says which name and which file, and the parameters card
   still lets the person choose another set. Task 10.

## Rulings of the plan (the controller made S1 to S18; Denis ruled on none)

S19 and up came from the planner after the code was read. S8, S10 and S12 are sharpened against
the controller's first wording; the last block of this plan says how. Each: what, why, and the
cost if it is wrong.

- **S1. Processes.** The worker owns the craft: one long-lived child process (`spawn`) with
  `hydrosandbox` imported. It loads the craft file (`hs.load`), makes each message of the
  picture (documents, and arrays as bytes) and sends them through its pipe. The server watches
  the files, holds the last messages, talks to the page and starts, stops and replaces the
  worker. The worker keeps what is slow to make again (the store memory, the `.foil` reads,
  the open CAD session). It has the memory limit of today (`RLIMIT_AS`, 8 GB, `--memory-gb`)
  and a time limit for a load (S27). A stop of a running job or a limit ends the process, and
  a new warm worker starts. The worker runs the core on one thread: that is the lock of the
  CAD session. It calls `hydrosandbox.cad.solid_file.forget()` when the set of the solid files
  of the craft changes, and when its loop ends. Why: a `Craft` and a `Mesh` cannot cross a
  process border. Cost: `worker.py` and `maker.py`.
- **S2. The picture in two parts.** Part 1: the code, the things, the tree, the parameters
  and a drawn surface with no lattice (design 6.2; one new core call, S21). Part 2, as jobs of
  the same worker after part 1 is sent: the mesh with its checks, each reference, the sources,
  the states of the kept results; their nodes wait until they come. Cost: one core call.
- **S3. The watch.** The server polls each watched file every 50 ms (`os.stat`: size and
  `mtime_ns`; then the SHA-256 of a file whose stat moved). No new dependency. Watched: the
  craft file, its params file (also when it does not exist) and each outside file of the craft
  (S22). A change that leaves each digest equal starts nothing. Cost: up to 50 ms of the band;
  a change to inotify is in one module.
- **S4. One Python file.** `hs.load` does not support a craft file that imports another file
  of its folder (`project/load.py:15-17`). This stage does not build that: the code card shows
  the craft file only, and the watch has no "Python files of its folder". A stated limit and a
  point for the owner (design 8 asks for both). Cost: a later stage.
- **S5. Part and line.** A click on a thing shows the line of its `declared_at` in the code
  card (S23). For a part that a helper function makes, this is the line inside the helper. The
  cursor on a line selects each thing that is declared on that line. An error shows on
  `data["line"]` of the load error when it is not None, else in the band only. Cost: the rule
  of one page module.
- **S6. Tables.** The viewer builds no simulator and solves nothing. SOLVE shows the settings,
  the mesh, the checks and the drag tables; a missing table is a mark, not an error
  (`hs.tables_needed`). Why: design 6.5, "the solve waits, with a mark". Cost: none.
- **S7. The store.** No disk default: `--kept FOLDER` gives the store folder (the folder that
  the scripts of the person write to). With no `--kept` the worker has a store in memory,
  RESULTS says that no store folder is given, and a solid file is cut one time for each worker
  life (the kitefoil: about 65 s at the first picture). The page then shows a job `cut <part>`
  with the words "no store folder: the cuts are made again at each start; `--kept FOLDER` keeps
  them". Why: no command writes into the tree by default. Cost: one default.
- **S8. No GPU memory held.** The server and the worker never import Warp and never start the
  device. `hs.status` needs the platform text of the engine `warp` when a kept result holds
  one: a short child process reads it (`python -m hydrosandbox_studio.device` calls
  `platform_of("warp")`, prints one JSON line and ends; it runs no code of a craft file). The
  server starts it one time in its life, only with `--kept`, after the first picture. The
  worker runs `hs.status(..., platform=text)` as the job `results` (a new keyword, Task 2: with
  it the status imports no Warp). With no device the child says so and the status runs as
  today. No line is weaker. Tasks 12 and 15 check it. Cost: one keyword.
- **S9. Protocol 5.** The page sends `open`, `stop`, `set_param`, `use_set`. The names block
  gives each message. A `part`, a `lattice`, a `reference`, a `source` and the `code` are sent
  again only when their own digest changed. Cost: field names.
- **S10. The parameters card** writes the params file, the one file that the viewer writes
  (`hs.write_params`, in the worker). A slider and a number for each parameter of
  `Loaded.params` (`p.number` asks for `low` and `high`, so each has a slider), and the list
  of the sets with the set in use. A change of a value writes it into the set in use and gives
  a new picture with no wait for the poll; a choice of a set writes `use`. With no params file
  the first change makes `<stem>.params.json` with one set `default` in use. The page does not
  make, rename or delete a set (a stated limit: the person edits the JSON file). While a
  slider moves, the page sends at most one change for each picture that came back. Cost: one
  card.
- **S11. A source tab.** A `.foil` file: its elements, the curves of chord, sweep, twist and
  section along the span, and its sections (S30). A reference: its groups, drawn alone. A STEP
  solid file: S29. The panel shows the placement. No piece tabs. Cost: one tab.
- **S12. What stays of the page:** the shell, the tree block, the view and its tools, the
  panels of mass, propulsion and sensors on the new documents, the job card, the state chip,
  the gallery on a new record (inventory 5.1, 5.2). Deleted: the piece tabs, the YAML text
  card and `text/*`, the places of keys (Task 5); the server modules of the YAML text (Task
  3); the key rows, the four recorded YAML sessions and the old recorder (Task 6); the old
  page-time tool (Task 7); `@codemirror/lang-yaml` (Task 9). The deletions of Task 5 come one
  task before the page moves to protocol 5: the page does not run between, and no commit
  holds an old and a new surface.
- **S13. Tests are a cost.** The budgets of Global Constraints; the records of S32.
- **S14. The time gate.** `scripts/measure_viewer.py` replaces the old page-time tool. On a
  copy of `vessels/minipoc/`, with the server and a real browser page: 5 changes each of (a)
  `mass_kg` and (b) `incidence_deg` by the message of the slider, (c) a place of a file by a
  save of the craft file. For each kind: the median time from the change to the frame that
  shows the shape (hard band: under 0.5 s) and to the mesh (reported only). A rough measure
  comes in Task 7, the gate in Task 15.
- **S15. The command.** `hs studio <craft.py> [--port N] [--no-open] [--kept FOLDER]
  [--memory-gb N] [--load-limit-s N]`. A path that does not end with `.py` is refused with the
  words of `hs.load`, exit code 2. Cost: one parser.
- **S16. Warnings.** A warning of the mesh shows on its thing. The text of a kept warning can
  hold an old line number. So the worker finds the thing by the owner text at the start of the
  warning (`part.shape.owner`) and cuts the text at `; declared at`; the page shows the line
  of the thing of now. Cost: one rule.
- **S17. The first task** is small core hygiene: the Minor N2 to N8 of the re-review of stage
  4 and the text items C18, C23, C24. N1 (the test counts of the README) and the record of
  stage 3 are in the closing task: the counts, `src/` and `scripts/` change in this stage.
- **S18. Not in stage 5:** a trim or a flight in the studio and an edit of the definition
  (design 3, non-goals); a "save as" of a project; the guide (stage 6); the merge to `main`;
  one disk default for the CLI and the studio (the owner).
- **S19. A job that runs is not interrupted by a change; part 2 starts after a settle time.**
  The worker has one thread. It reads its pipe before each job. A newer picture drops the jobs
  of the older picture that did not start (they end as `stopped`). A job that runs goes to its
  end, and its result is sent with the number of its own picture. After part 1 the worker
  waits `SETTLE_S = 0.15` s for a newer command before the first job, so that a slider that
  moves makes no mesh for each value. A long job (a reference read, a cut of a solid) holds a
  change back until it ends; the person can stop it in the job card. Why: S1. Cost: the mesh
  comes 0.15 s later; a second worker for the jobs is a later change of `worker.py` only.
- **S20. The steps of a picture.** Each load has a number (`picture`, from 1). The worker
  sends `picture` with the state `loading` before `hs.load`, `shape` when part 1 is all sent,
  `complete` when each job ended, `failed` when the load failed. Part 1 sends `code`, `craft`,
  `tree`, `params`, then `scene` and each `part` that changed. The time of the gate ends at
  the first frame that the page draws after it applied `picture` `shape`. Cost: one message.
- **S21. The first surface.** `hs.export.shape_scene(craft, solve=None, *, store=None,
  kept=None)` gives a `ShapeScene`: the fields of `Scene` with no layout and no lattice. Each
  lifting part is lofted at the stations of `tolerance_eta` on the own stations of its shape,
  with the loft tolerance and the sampling of the solve (design 6.2: "the same tolerance"; a
  solid part is cut one time for the surface and for the mesh); with no `solve(p)`,
  `hs.export.display_solve()`. The hinge line of a flap comes from the mean surface. `kept`
  gives the part pictures of an earlier call by `hs.part_shape_id`. `Scene.plan_is_display`
  becomes `solve_is_display` (the docstring of `Scene` asks for it). Cost: one function.
- **S22. The outside files.** `hs.outside_files(craft)` lists the source file of each lifting
  part and the file of each reference, one entry for each path, with the SHA-256 that the
  craft holds. The tree shows them and the watch follows them. A file that the craft file
  reads by another call (`hs.OpenWater.read`, `hs.Airfoil.from_dat`, `hs.read_section_tables`,
  `open`) is not watched: a stated limit; a save of the craft file reads it again. Cost: an
  audit hook in the worker later.
- **S23. The line of a thing.** `hs.site_line(site, file)` gives the line of `file` in a
  declaration site, with each mark removed (`TURNED_MARK`, `REFLECTED_MARK`), or None. Cost:
  one function.
- **S24. A file that is missing or empty for a moment.** A watched file that becomes missing
  or empty is reported only when it stays so for `GONE_WAIT_S = 0.3` s. Each other change is
  taken at once: a save that writes a part of the text first can show the band for one poll.
  Why: an editor or an export tool writes in two steps. Cost: 0.3 s before the error of a
  deleted file shows.
- **S25. The server imports no module of `hydrosandbox` and no numpy.** The worker makes the
  binary frames and tells the server the path of the params file. Why: S1. Cost: one test.
- **S26. The worker makes the tree and the rows of each panel.** The page has no copy of a
  table of the core and computes no number (principle P3 of the studio). A thing has a kind, a
  label, a line and rows of a label and a text. Cost: the form of two documents.
- **S27. The time limit of a load:** `--load-limit-s`, default 10 s, from `picture` `loading`
  to the next message of that picture. It covers `hs.load` only (the code of the craft file).
  A cut of a solid and a reference read are code of the core: no time limit; they are jobs
  that the person can stop. After the limit the server ends the worker; the band says "the
  craft file ran for more than 10 s" and names the option. Cost: one default.
- **S28. After the worker ends by a limit or by the system, no load starts by itself.** The
  band gives the cause; the next change of a file loads again (a load that passes the memory
  limit must not run in a loop). After a stop of a running job by the person, the new worker
  loads the same picture again and does not run the stopped job (`skip`). Cost: one more save
  for the person.
- **S29. The tab of a STEP solid file** shows the parts that are cut from it and one line:
  "the whole file is not drawn: give it also as a reference (`hs.Reference(path, placement,
  measure=False)`) to see it". Why: a draw of the whole file needs a second, costly read of
  the file by the CAD kernel. Cost: one more job later.
- **S30. The curves of a `.foil` file** come from the shape of each part that is built from
  it, at `SOURCE_STATIONS = 33` values of `eta` in each element: the span place, the chord and
  the twist of `Shape.station(eta)`, the sweep (the forward place of the leading edge from the
  origin of the file, body axes) and the index of the airfoil of `Shape.airfoil(eta)`. The
  sections are these airfoils, each one time. An element that no part uses has no curve.
  Cost: one count and one definition.
- **S31. The viewer measures no distance from a part to a reference.** `hs distance` does it;
  design 8 does not ask for it. A point for the owner. Cost: none.
- **S32. The records of the tests.** One recorder, two crafts. `small`: a new craft file of a
  few typed parts in `studio/server/tests/data/small/`; its record is one story (the open, a
  change of a mass, an error on a line, the good file again). `minipoc`: a copy of
  `vessels/minipoc/` in a scratch folder; its record is the open, with the two reference reads
  stopped by `stop` (their arrays are 15 MB) and no store folder. In a record `t_s` is 0 and
  the folder of the craft file is `/record/<name>`. Cost: the size of the repository.
- **S33. The diet of the end-to-end tier.** The replay tier goes from 145 tests (8.9 min) to
  60 tests or fewer and under 240 s. Tests that open the page with the same record and do not
  change a shared state are joined into one test with steps; an assertion is deleted only when
  a unit test holds it, and the report names each one. Cost: a fault that one joined step saw
  is harder to find.
- **S35. The hinge line of the drawn surface goes to the end of the flap on the shape** (ruled
  in Task 2). The lattice of a mesh starts inside a free tip (its tip inset), so at a flap end
  that is a free tip the hinge of `shape_scene` and the hinge of `hs.export.scene` differ by
  that inset (12.1 mm on the front foil of the reference boat); at another flap end they agree
  within 1e-9 m. `hs.export.scene` does not change. Cost: for the eye only.
- **S36. `export/scene.py` imports `project.document.part_shape_id` inside the function**, with
  an entry in `EXCEPTIONS` of `tests/test_import_boundary.py` (the precedent of `mesh.mesh`).
  Cost: one more stated exception of the layer rule.
- **S37. `ShapeScene.part_ids` holds the id of the drawn part:** the identity of
  `hs.part_shape_id`, the sampling of the solve that the surface reads (`loft_tolerance`,
  `solid_cuts`, `solid_tolerance`; not `dt_s`) and the signal names of its flaps. `kept` is
  keyed by it, so a kept picture cannot be stale and a caller has no rule to keep. Cost: none.
- **S38. A picture is old only when the error is of a later picture than the craft shown**
  (`error.picture > craft.picture`; ruled in the fix round of Task 6). An end of the worker
  while the page is idle gives the band with full colour and no "old:". The band words follow
  `error.kind`. Cost: none.
- **S40. A row that only waits is not "not good"** (ruled in the fix rounds of Task 6). The
  count of the chip is of what is known bad: the error, the failed checks, the SOLVE rows in
  the state `error` or `missing`. While a SOLVE row waits, the chip has the busy sign and says
  "N not good" for a count above 0, else "checking"; "all good" only with the `solve` of the
  picture shown. The picture is also old when the craft shown is of an earlier link (a server
  that started again counts its pictures from 1). Cost: one word of the chip.
- **S45. The watch follows the outside files of each load that passed** (ruled after the fix
  round of Task 8): the worker sends the pipe item `("files", number, paths)` when `hs.load`
  returned a craft, before the shape is made; the session watches them also when the shape
  fails or a cut is stopped (a stopped cut at the first open must start again at a save of its
  solid file). A load that fails gives no list (a stated limit). Cost: one pipe item.
- **S66. An error names the params file only when the values are refused** (ruled after Task
  14, which found the fault). The `error` message names the params file, with no line, in
  three cases: the params file is not valid (`data.where` holds its path); the set names a
  parameter that the craft file does not ask (kind `UnknownKeys`, `data.field == "params"`);
  a value of the set is outside its range (`data.written` is there and `data.source` holds
  the path). Each other error names the craft file and its line, also when the core added
  "(with the values of the set ...)" to its message. Why: the core adds `source` to each error
  of `craft(p)` while a set is in use, and the worker gave them all to the params file: a
  fault of the craft file showed "small.params.json has 1 error" with no line.
  Cost: an error that a legal value of the set causes names the craft file; its message says
  the set.
- **S67. The replay tier runs with 2 workers, if one whole run passes inside the budget**
  (ruled after Task 14). Task 14 took the tier from 561 s to 317.5 s by joins (108 tests to
  49); the budget is 240 s for the replay files and 300 s for the sum. No pixel check goes
  (S33). `workers: 2` in `playwright.config.ts`; a test that fails only with 2 workers is
  reported, not made weaker. With a miss or an unstable run, the tier stays at 1 worker and
  the miss is reported to the owner. The budgets do not change. Cost: frame checks on a busy
  processor (software drawing) can be less stable.
- **S68. At 1100 x 700 no control of the view bar lies on a card** (ruled after Task 14; the
  page design says that no card covers another at 1100 x 700). The parameters card left a
  strip of 168 px for the view bar, and the camera control is 183 px wide. When the bar is
  narrower than its controls, the camera control shows the short words `Persp` and `Ortho`
  (the full word stays the name for a screen reader and the title). Cost: two short words at
  a narrow window.
- **S65. The findings are published again when the buffer comes back in step** (ruled after
  Task 18b; it changes S56). The language server keeps, with the list that it published, the
  version of the buffer that it published it for. It publishes when the list OR that version
  changed, and only while the buffer is in step. Why: the editor moves each finding with the
  edits, and some edits lose the place (a cut and a paste back, a restore of a git hunk); the
  text then is the saved text again, the list is equal, and the finding stayed on a wrong
  line. Cost: one more publish when the buffer comes back to the saved text.
- **S64. The server tier runs with 4 workers** (ruled before Task 18). `test-studio` is
  `pytest -q studio/server/tests -n 4 --dist loadfile` (each test file is one group, so the
  fixtures of a file stay in one process). Measured on c3321d5: 173 passed in 30.8 s with 4
  workers (31.1 s with 6; 50.5 s with one). The budget of 60 s does not change. Why: the tier
  was at 50.5 s and the language server adds about 8 s. Cost: a test that needs a fixed port
  or a shared file would fail (none does: the run passed).
- **S62. With no device, the status reads no device** (ruled after Task 12).
  `hs.status(..., no_device=message)` is a new keyword of the core: with it the status does
  not ask for the platform (no import of Warp); a kept result that holds a platform is out
  of date with `platform`. The worker gives it when the child answered `no_device`. Why: S8
  says that the worker never imports Warp, and the status with no `platform` did. Cost: one
  keyword of the core and its test.
- **S63. RESULTS shows what `hs status` shows** (ruled after Task 12). No line of the kind
  `mesh`: the mesh that the studio keeps in memory is not a kept result of the store. A row
  of RESULTS has a key made from the kind and the label of its line, not from its place in
  the list. Why: the brief's `results/0` is the trim; the command line lists no mesh; a new
  result moved the selection. Cost: the key of a row is no longer `results/<k>`.
- **S61. A source is shown only for the craft shown** (ruled after Task 11). Each entry of
  `craft.files` carries `source`: the digest that the `source` message of that file must have
  for this craft (made in part 1, with no shape). The page uses a held `source` (the curves,
  the elements, the sections, the grid at the file origin) only when its digest equals that
  value; if not, the tab says that the curves are made again, and the grid stays on the body
  origin. A stopped or failed `sources` job sends a `source` with `error` for each file that it
  did not make. Why: old curves and an old file origin were shown as current, with no end
  after a stop or a failure. Cost: one field, one message form, the two records made again.
- **S46. A change of a value names its set** (ruled after Task 10). `set_param` carries the
  set in use that the page showed; the worker writes nothing when that is not the set in use
  of the file now, and says so. A choice of a set drops the values that wait in the page.
  The set `default` and no set (null) are the same set for this rule: a first write into a
  craft with no params file makes the set `default`, and the page still shows null then.
  Why: a value that waited went into the set that the person chose after it. Cost: one field.
- **S43. The code card is wide, under the view** (ruled after Task 9), as the sketch of design
  8 has it; the right of the view is for the parameters card. Its lines do not wrap. Its
  height is a share of the cards area (about one third, 200 px or more, one half at most). Cost:
  the view loses a strip at its bottom while the card is open.
- **S44. The marks of the things in the code card are true or absent** (ruled after Task 9).
  `craft.code` is the digest of the text that the craft was made from. The card marks the
  lines of the things and selects from the cursor only while `craft.code` is the digest of the
  text shown; else it shows the error mark only. A click on any line of a call that makes
  things selects them. A search in the card selects nothing. Cost: one field.
- **S41. A missing drag table, or no store folder for kept tables, is a warning** (ruled
  after Task 8): its row keeps the hollow ring and its note, it is in `solve.warnings`, and it
  is not counted as bad (design 6.5: "it is not an error"). The same for a mesh that the
  person stopped. Cost: none.
- **S42. A stop lasts** (ruled after Task 8). A read or a cut that the person stopped stays
  stopped until its file changes (for a cut: the craft file or its solid file). A stopped
  cut gives an `error` of the kind `CutStopped` and keeps the last good picture. A picture
  gets `complete` when each job ended and no newer picture came. A stop of the running job
  makes the other work of that picture again in the new process (a stated limit). Cost: a
  "read again" action of the page is not built.
- **S39. What a thing moves, and the name of a flap** (ruled before Task 8). `Thing.moves`
  holds the keys of the things that an actuator moves (`frames.<name>` or `flaps.<name>`), made
  by the worker from the mechanism; each scene `Flap` has `name` (its key is
  `flaps.<name>`). The page marks them in the view when the thing is selected (the old page
  showed what a servo drives). Cost: two fields.
- **S34. The first build of the kitefoil is "about 70 s" in each text of the code** (the CLI
  help, `vessels/kitefoil/kitefoil.py`, `tests/baseline/crafts.py`); the measured number of a
  run is in the README and in `docs/validation/stage3.md` only. Why: three runs gave 64.8 to
  68.6 s, and two of these files are inputs of the record.

**The editor link** (S47 to S60; from the planner of Tasks 17 to 19 after the code and the
spike notes were read; Denis ruled on none; the link design is approved):

- **S47. The order.** After Task 13 come Tasks 17, 18 and 19, then Tasks 14, 15 and 16. Why:
  the end-to-end tier, the gallery, the measure and the close must be of the page that stays
  (the link design, "What it changes in the plan"). Cost: the numbers are not in the order of
  the work.
- **S48. The code card goes whole** (the link design, decision 6; this replaces S43, S44 and
  the words on the code card of S4, S5, S9, S12 and S20). Task 17 deletes: `code/` (7 files),
  `panels/CodeCard.svelte`, `CodeFocus` and `Work.code`, the key F8 and its action, the switch
  `Code`, the tools `Code` and `Show code`, the selection source `"text"`, the layout variable
  `--code-room`, the tokens `--code-*`, `e2e/code.spec.ts`, the five `@codemirror/*` packages
  and `@lezer/highlight`, and the `code` message: the editor has the text and the page has no
  reader, so the worker does not send it. `craft.code` stays (the language server reads it).
  `error` gets `code`: the digest of the text of the craft file of its picture; null for an
  error that the session makes. No shim. **The protocol number stays 5:** stage 5 is not
  merged and the page is built from the tree of the server, so no page of another form of
  protocol 5 exists. Cost: the two records are made again.
- **S49. Two kinds of client on `/ws`.** `open` can have `role`: `"page"` (also with no
  `role`) or `"editor"`. An editor gets `session`, then the held `picture`, `error`, `craft`
  and `solve`, then each new one of these and each `reveal`: no other message, no binary
  frame. A `select` of an editor goes to each page. A `reveal` of a page goes to each editor;
  with no editor nothing happens. Neither is held. A `select` of a page and each other
  message of an editor are dropped. Cost: field names.
- **S50. A pick shows its line; one switch stops it.** Each act of the person that selects
  things in the tree or in the view (the same thing again too) sends one `reveal`: the line of
  the place inside (a flap row), else of the first selected thing that has a line, with
  `craft.code`. A thing with no line, a group and a gate send none. The switch `Editor` at the
  right end of the ribbon (the place of `Code`; on at the start; it lives while the page is
  open) stops it. A `select` selects in the craft tab with the source `"editor"`: no `reveal`
  follows, the active tab does not change, a key that the craft of the page does not have is
  dropped, and a `select` with no key left changes nothing. Why: the link design says "a
  click"; a tool or a double click is one more act for each look, and a double click on a
  SOURCES row has a meaning already. Cost if wrong: the jump annoys and the person turns the
  switch off; a change to a tool is `revealOf` and one control. The page does not show
  whether an editor is attached (a third message; not built).
- **S51. The line rule is in the language server, and it speaks only in step.** The things of
  a line: the things that the line declares; else those of the first line, from the inside
  out, of a call around it that declares things (`ast`: `lineno` to `end_lineno` of each
  `Call`). The rule reads the text of the buffer of the editor. A buffer is **in step** with
  a message when its lines are the lines of the saved file and the SHA-256 of the saved file
  (read from the disk at each use) is the `code` of the message. Out of step: no hover, no
  symbol, no `select`, no jump. Why: S44 (true or absent); the lines of a picture are those
  of the saved file. Cost: after a change the link is silent until the save and its picture.
- **S52. Where the language server lives.** The package `hydrosandbox_studio.lsp` of the
  studio package (`python -m hydrosandbox_studio.lsp`); `hs lsp` of the core replaces its
  process with it (`os.execv`), and outside the environment `studio` it says so (exit code
  2). JSON-RPC and the `Content-Length` frames are written by hand, as the spike (about 150
  lines). It imports the standard library, `websockets` (a dependency of the studio package
  already), `hydrosandbox_studio.registry`, `.protocol` and its own modules: no core, no
  numpy, no Starlette, no uvicorn. It loads no craft (decision 1). Why: the default
  environment has no websocket library, and the core names the studio only as a text. Cost:
  none; no new dependency.
- **S53. The registry.** Each studio server writes `studio-<pid>.json` (`{"craft", "port",
  "pid"}`: the resolved path of the craft file) into the run folder after it listens, and
  removes it at its end. The run folder: the variable `HYDROSANDBOX_STUDIO_RUN`, else
  `$XDG_RUNTIME_DIR/hydrosandbox`, else `<temporary folder>/hydrosandbox-<uid>` (made with
  the mode 0700). An entry is live when its pid is alive and its port takes a connect; each
  other entry is stale: ignored and removed. Of two live servers of one craft file the newest
  file wins. A language server holds a file lock (`start.lock`) from the look to the entry of
  the server that it started: two language servers start one server. `hs studio <craft.py>`
  with the port 0 (the default) and no `--kept`, `--memory-gb`, `--load-limit-s` or
  `--alone-s` opens the page of the live server of that file and ends (decision 2: "by hand
  opens the page on the same server"); with one of these options it starts its own. The
  tests set the variable: no test writes into the run folder of the user. Cost: one small
  file for each server.
- **S54. The life of a server that the language server starts.** It starts
  `python -m hydrosandbox_studio <craft.py> --no-open --alone-s N` (and `--kept` of its own
  option) in a session of its own, with its stderr in `studio-<12 hex of the SHA-256 of the
  path>.log` of the run folder. The server ends itself when no page and no editor is attached
  for `N` seconds (`hs lsp --alone-s N`, default 10). Why not a child that ends with the
  language server: Zed starts a language server again (a change of the settings, its restart
  command), the open window of the studio would lose its server, and two editors share one
  server. When its link is lost (the server ended), the language server clears its findings
  and attaches again only at the next save of the file: no start in a loop (as S28). Cost: a
  server with an open page lives until the page closes; the first open of a craft with a
  solid file cuts it again for each new server (S7: `hs lsp --kept FOLDER` keeps the cuts).
- **S55. A craft file, for the language server:** a Python file whose text has a line that
  starts with `def craft(` (no indent). The test runs at the open and at each save; it reads
  no syntax tree (a craft file with a syntax error is still a craft file). For each other
  file: no look in the registry, no server, no message to the editor, the answers `null` and
  `[]`, and the text is not kept. Cost: a file of another kind with such a line gets a studio
  server and one error.
- **S56. The findings in the editor** (decision 3; `source` is `hs`). After each message of
  the studio server and each notification of the editor, the language server makes the
  findings of the saved file. It publishes them when they are known and are not the last
  ones that it published. They are not known while the buffer is not the saved text, while
  the held `error` or `craft` is of another text (its `code`), and while the mesh of the
  picture is not made (no `solve` of the picture of the `craft`, or its mesh waits): nothing
  is published then, and the editor keeps what it shows and moves it with the edits, as the
  findings of each tool that runs at a save. With a held `error` (of the saved text, or with
  `code` null) the findings are that error only: severity Error on its line; an error with
  no line in the craft file is on the line of `def craft(`. The error goes when the session
  drops it (a later `picture` with `shape` or `complete`): the list is then empty until the
  mesh is made. With no error: each failed check (Error, `<name>: <message>`) and each
  warning (Warning) on the line of its thing; a warning of the thing `solve` (a missing drag
  table, no store folder, a stopped mesh) is a Hint on the line of the solve. A close of the
  file and a lost link publish an empty list. Cost: the findings are old by the time of one
  load; a change of the shape keeps the old warnings until its mesh is made.
- **S57. The cursor** (decision 4). Each `textDocument/codeAction` is answered `[]`. Its
  start line is the cursor: a repeat of the same document version and line is dropped; in
  step, the things of the line (S51) go to the session as `select` when the line has things
  (a line with none sends nothing). Out of step the line waits: when the `craft` of the saved
  text comes, the things of the last line that waits are sent. Cost: none.
- **S58. The jump** (decision 5). A `reveal` whose `code` is in step with the open buffer of
  the craft file asks the editor by `window/showDocument` (`takeFocus: false`, the selection
  at the first character of the line), when the editor said `window.showDocument.support`.
  The language server then takes that line as the last cursor line, so that the cursor signal
  that the jump makes is a repeat and selects nothing. With `hs lsp --editor COMMAND` it runs
  `COMMAND FILE:LINE:COLUMN` in place of the request (`zed -e`, `code -r -g`). Out of step:
  no jump, one log line. Fact: the source of Zed 1.31.0 has the handler of the request
  (`zed-src-1.31.0/crates_project_src_lsp_store.rs:1309`, `crates_editor_src_editor.rs:383`);
  what it does with `takeFocus: false` was not read (`items.rs` is not in the copies): the
  look of the owner in Task 19 decides between the request, `takeFocus: true` and the
  option. Not built: a search for the editor in the parent process (the request goes to the
  editor that started `hs lsp`). Cost: the craft file must be open in the editor.
- **S59. The Zed extension and the settings of the project.** `editors/zed/`: the extension
  `hydrosandbox` with the language server `hs-lsp` for Python, opt-in. Its command: the
  setting `lsp.hs-lsp.binary.path` of the project (a path that is not absolute is from the
  root of the project) with `binary.arguments`; with no setting, `hs` on the PATH of the
  project with `lsp`. The repository has `.zed/settings.json` (`.pixi/envs/studio/bin/hs`,
  so each worktree uses its own environment; `"hs-lsp"` after `"..."` in the servers of
  Python; `document_symbols`) and `.zed/tasks.json` (`hs: open the studio`: `hs studio
  $ZED_FILE`, which opens the page of the running server: S53). `code_lens` is a setting of
  the user only: the README says it. `zed_extension_api = "0.7.0"` is a build dependency of
  the extension only (the newest that Zed 1.31.0 takes; the spike notes). Cost:
  `document_symbols` changes the outline of each Python file of the project (the look of the
  owner decides if the line stays).
- **S60. The build of the extension is a step, not a test.** A first `cargo build` reads the
  network and takes more than 10 s. Task 19 and the close run it one time when `cargo` and
  the target `wasm32-wasip2` are on the machine; else the report says that it did not run.
  Task 19 is not closed before the look of the owner in Zed. Cost: a fault of the Rust file
  shows only on a machine with Rust.

## The names (binding; each task builds its part; one spelling on both sides)

After the final fix wave this block is the code: each name below is the name of the code at the
end of the stage.

```python
# Task 2: the core (export/scene.py, describe.py, axes.py, project/status.py, __init__.py)
hs.export.shape_scene(craft, solve=None, *, store=None, kept=None) -> hs.export.ShapeScene
hs.export.ShapeScene(parts, frames, propellers, body, point_masses, radars, solve_is_display,
                     craft, part_ids)       # frozen; part_ids: Mapping[part name, the id of the drawn part]
hs.export.Scene.solve_is_display            # was plan_is_display; scene(craft, mesh, *, solve_is_display=False)
hs.export.mass_totals(scene: Scene | ShapeScene, angles=None) -> MassTotals
hs.outside_files(craft) -> tuple[hs.OutsideFile, ...]
hs.OutsideFile(path: Path, sha256: str, kind: Literal["foil_file", "solid_file", "reference"],
               parts: tuple[str, ...], references: tuple[str, ...])       # frozen
hs.site_line(site: str, file: str | os.PathLike[str]) -> int | None
hs.status(craft, solve, *, store, device=None, platform=None, no_device=None) -> hs.Status

# The command (Tasks 4 and 13)
hs studio <craft.py> [--port N] [--no-open] [--kept FOLDER] [--memory-gb N] [--load-limit-s N]
python -m hydrosandbox_studio <craft.py> ...        # the same options
python -m hydrosandbox_studio.device                # Task 12: one JSON line, then it ends

# The server package studio/server/hydrosandbox_studio after the stage
#   __main__.py   the command line of the server
#   app.py        the Starlette app: the built page, the websocket, the life of the session
#   protocol.py   PROTOCOL = 5; refusal(text); page_message(text) -> dict | None
#   session.py    the held messages, the pages, the loop from a change to a picture
#   watch.py      the poll of the watched files
#   worker.py     the server side of the worker process: start, limits, commands, events
#   device.py     the short child that reads the platform text (Task 12)
#   maker.py      IN THE WORKER: the loop of the process; a picture: the load, part 1, the jobs
#   documents.py  IN THE WORKER: the things, the tree, the params, the solve, the results
#   scene.py      IN THE WORKER: scene, part, lattice, reference: records and binary frames
#   sources.py    IN THE WORKER: the source documents (Task 11)
#   testing.py    helpers of the tests and of the recorder
# Deleted in Task 3: craft.py, values.py, pieces.py, tree.py, messages.py, picture.py, jobs.py.
# Only maker.py, documents.py, scene.py, sources.py and device.py import hydrosandbox.

# worker.py (Task 3)
DEFAULT_LIMIT = 8 * 2**30;  LOAD_LIMIT_S = 10.0;  STOP_S = 5.0
Worker(craft_file: Path, *, kept: Path | None = None, kept_absent: bool = False,
       memory_limit_bytes: int = DEFAULT_LIMIT, load_limit_s: float = LOAD_LIMIT_S,
       entry: str = "hydrosandbox_studio.maker:serve")
Worker.picture(number: int, *, cause: str, files: Sequence[str] = (),
               write: dict[str, Any] | None = None, skip: Sequence[str] = (),
               platform: dict[str, str] | None = None) -> None
Worker.skip(job: int, name: str) -> None      # a job that waits does not run
Worker.platform(info: dict[str, str]) -> None # Task 12
Worker.end(cause: str) -> None                # end the process now; a new warm process starts
Worker.close() -> None
Worker.pid -> int | None
Worker.events() -> AsyncGenerator[tuple[str, Any]]     # one caller
#   ("ready", {"params_file": str})
#   ("message", (header: dict[str, Any], frames: list[bytes]))
#   ("files", (number: int, files: list[dict])): the outside files of a load that passed (S45)
#   ("ended", {"cause": "memory" | "load limit" | "killed" | "stopped", "message": str})
# The pipe: server -> worker ("kept_absent",) first when the store folder did not exist,
#   ("picture", number, {"cause", "files", "write": list of the changes, "skip", "platform"}),
#   ("skip", job, name), ("platform", info); worker -> server ("ready", info),
#   ("message", header, frames), ("files", number, files),
#   ("loaded", number): `hs.load` of that picture returned or raised: the time limit of the load ends; no event.

# maker.py (Task 3; jobs in Tasks 8, 11, 12)
SETTLE_S = 0.15
serve(connection, craft_file: str, kept: str | None, limit: int, parent: int) -> None
Maker(craft_file: Path, store: hs.Store, send: Callable[[dict[str, Any], list[bytes]], None], *,
      loaded: Callable[[int], None] = ..., files: Callable[[int, list[dict]], None] = ...)
Maker.picture(number: int, *, cause: str, files=(), write: Sequence[dict] = (), skip=(),
              platform=None, newer: Callable[[float], bool] = lambda wait_s: False) -> None
Maker.skip(job: int) -> None                  # a job that the person stopped while it waited
Maker.platform(info: dict[str, str]) -> None  # Task 12
Maker.kept_absent() -> None                   # the pipe item ("kept_absent",)
Maker.close() -> None

# watch.py (Task 4)
POLL_S = 0.05;  GONE_WAIT_S = 0.3
Watch(paths: Iterable[Path], *, clock: Callable[[], float] = time.monotonic)
Watch.watch(paths: Iterable[Path]) -> None    # a new list; the digests of the paths that stay are kept
Watch.poll() -> dict[Path, str | None]        # the paths whose digest changed; None: no file
Watch.known(path: Path, digest: str | None) -> None
Watch.known_digest(path: Path) -> str | None  # the digest that the watch knows

# session.py (Task 4)
READY_WAIT_S = 20.0;  EDITOR_SEND_S = 5.0
Session(craft_file: Path, *, kept: Path | None = None, memory_limit_bytes: int = DEFAULT_LIMIT,
        load_limit_s: float = LOAD_LIMIT_S, entry: str = "hydrosandbox_studio.maker:serve")
Session.open(send, role="page", forget=None) / close(send) / receive(message: dict, role="page") / run()
Session.touch();  Session.worker_pid -> int | None;  Session.kept_absent: bool
app(craft_file, page=None, **the keywords of Session) -> Starlette  # app.state.session
# app.py: CLOSE_S = 2.0; close_late(websocket); Touch
# __main__.py: GRACEFUL_S = 5; MEMORY_FLOOR_GB = 4.0
# protocol.py: LONGEST = 256; MOST_THINGS = 64; MOST_LINES = 1_000_000

# testing.py
SMALL: Path                                   # studio/server/tests/data/small/small.py
copied(craft_file: Path, to: Path) -> Path    # a copy of the folder of a craft file; its craft file
until(ws, done: Callable[[dict[str, Any]], bool], limit_s: float = 20.0) -> list[Message]
serve_slow(...)                               # `serve` with reference reads that sleep SLOW_S = 0.5 s

# Scripts (no new pixi task)
pixi run -e studio python scripts/record_studio_session.py [--check] [--scratch FOLDER] [small] [minipoc]
pixi run -e studio python scripts/measure_viewer.py --out FOLDER [--mode gate|results|open]
    [--gl hardware|software] [--tables STORE] [--craft CRAFT.py] [--kept FOLDER]
```

**The editor link** (Tasks 17 to 19; the same rule: binding, one spelling):

```python
# The commands
hs lsp [--kept FOLDER] [--editor COMMAND] [--alone-s N]      # the core: os.execv of the next line
python -m hydrosandbox_studio.lsp [--kept FOLDER] [--editor COMMAND] [--alone-s N]
python -m hydrosandbox_studio <craft.py> ... [--alone-s N]   # new option; default: it never ends alone
HYDROSANDBOX_STUDIO_RUN                                      # the variable of the run folder
#   <run folder>/studio-<pid>.json   {"craft": "<resolved path>", "port": N, "pid": N}
#   <run folder>/studio-<12 hex>.log the stderr of a server that a language server started
#   <run folder>/start.lock          the file lock of a start

# protocol.py (Task 17)
ROLES = ("page", "editor");  EDITOR_TYPES = ("picture", "error", "craft", "solve")
RELAYED = ("select", "reveal")
role(text: str) -> str                 # of a first message that `refusal` passed
refusal(text)                          # also: a `role` that is not of ROLES
page_message(text) -> dict | None      # also `reveal` and `select` (the fields below)

# session.py (Task 17; alone_s and on_alone: Task 18)
Session(craft_file, *, ..., alone_s: float | None = None,
        on_alone: Callable[[], None] | None = None)
Session.open(send, role: str = "page", forget: Callable[[], None] | None = None);  Session.receive(message: dict, role: str = "page")
async Session.relay(message: dict, role: str) -> None     # a `select` or a `reveal`

# registry.py (Task 18; standard library only)
RUN_VARIABLE = "HYDROSANDBOX_STUDIO_RUN"
Entry(craft: Path, port: int, pid: int, path: Path)       # frozen
folder() -> Path;  write(craft_file: Path, port: int) -> Path;  remove(path: Path) -> None
find(craft_file: Path) -> Entry | None;  log_path(craft_file: Path) -> Path
lock(limit_s: float = LOCK_WAIT_S) -> ContextManager[None]
LOCK_WAIT_S = 30.0;  HOST = "127.0.0.1";  CONNECT_S = 1.0

# The package hydrosandbox_studio/lsp (Task 18)
#   __main__.py  main(argv=None) -> int: the options, the guard of stdout, the loop
#   wire.py      read_message(stream) -> dict | None;  write_message(stream, message) -> None
#                BadBody(ValueError): a body that is not a JSON object (the stream goes on)
#   lines.py     CRAFT_START = "def craft(";  split_lines(text) -> list[str]
#                is_craft_file(text) -> bool;  craft_line(text) -> int | None
#                lines_around(text, line) -> list[int];  call_end(text, line) -> int
#                things_at(things, text, line) -> list[str]
#   findings.py  SOURCE = "hs";  OPEN_STUDIO = "hs.openStudio";  OPEN_TITLE = "Open the studio"
#                Saved(digest, lines);  saved(path) -> Saved | None
#                in_step(text, code, now: Saved | None) -> bool
#                findings(error, craft, solve, text, now, error_shown: bool) -> list[dict] | None
#                    # None: not known (S56); error_shown: the last published list had an error
#                error_finding(error, text) -> dict;  check_findings(craft, solve, text) -> list[dict]
#                    # check_findings: a mesh that failed (not stopped), each failed check, each warning
#                hover(craft, text, line) -> dict | None;  symbols(craft, text) -> list[dict]
#                lens(uri, text) -> list[dict];  first_character(line) -> int
#   link.py      ALONE_S = 10.0;  START_WAIT_S = 20.0;  OPEN_S = 10.0;  FIRST_S = 25.0;  CLOSE_S = 2.0
#                LinkError(Exception);  Early(LinkError)
#                Link(craft_file, on_message, on_lost, *, kept=None, alone_s=ALONE_S)
#                Link.port;  Link.send(message: dict) -> None;  Link.close() -> None
#   server.py    Server(write, attach, *, editor: list[str] | None = None,
#                       open_page=webbrowser.open, run=subprocess.Popen, background=None)
#                    # write(message: dict): to the editor; attach(file: Path): its link (port,
#                    # send, close); editor: the words of --editor; run: starts its command;
#                    # background(job): runs a job off the thread of the editor
#                Server.handle(message: dict) -> bool        # a message of the editor; False: end
#                Server.studio(file: Path, message: dict) -> None
#                Server.lost(file_path: Path, link: Attached | None = None) -> None
#                Attached (the link that `attach` gives);  Outbox (the sends to one link)
# What the editor sees: the server name `hs lsp`; the source `hs` of a finding; the command
# `hs.openStudio` (one argument: the URI of the craft file); the lens `Open the studio`.

# Zed (Task 19)
#   editors/zed/extension.toml   id "hydrosandbox"; [language_servers.hs-lsp], languages and
#                                opt_in_languages ["Python"]
#   .zed/settings.json           lsp.hs-lsp.binary.path / .arguments;
#                                languages.Python.language_servers ["...", "hs-lsp"]; document_symbols "on"
#   .zed/tasks.json              the task "hs: open the studio"
```

```ts
// The page (Task 17)
type SelectionSource = "view" | "tree" | "editor";            // state/selection.svelte.ts
// link/editor.ts
type Reveal = { file: string; line: number; code: string };
lineOf(things, keys: readonly string[]): number | null;       // from code/lines.ts
revealOf(craft: CraftMessage | null, info: SessionMessage | null,
         selection: Pick<Selection, "things" | "inside" | "from">): Reveal | null;
selectedOf(craft: CraftMessage | null, things: readonly string[]): string[];
// link/session.svelte.ts
Session.select: SelectMessage | null;                         // the last `select` message
Session.reveal(file: string, line: number, code: string): void;
// panels/ribbon.ts: followTitle(follow: boolean): string;  the switch `Editor`
// panels/page_tools.ts: the tool { id: "follow", label: "Follow in the editor", key: null }
```

**Protocol 5.** JSON text frames; the binary frames of a message come after it, one for each
item of its `arrays` (`{name, dtype: "f4" | "u4", shape}`), little-endian. Each message of the
server has `type` and `t_s`. "Held": the server keeps the last one and sends it to a new page.

```ts
export const PROTOCOL = 5;
// From the page
type OpenMessage     = { type: "open"; protocol: number; role?: "page" | "editor" };
  // Task 17 (S49): no role is a page; the language server sends "editor"
type StopMessage     = { type: "stop"; job: number };
type SetParamMessage = { type: "set_param"; name: string; value: number; set: string | null };
  // set: the set in use that the page showed at the change (null: the written values, or no file)
type UseSetMessage   = { type: "use_set"; set: string | null };      // null: the written values
type RevealMessage   = { type: "reveal"; file: string; line: number; code: string };
  // Task 17 (S50): a pick: the shown path of the craft file, the line (from 1) of the thing,
  // and `craft.code`. The server sends the same fields (with `t_s`) to each editor; not held.

// From an editor (Task 17, S49)
type SelectMessage   = { type: "select"; things: string[] };          // 1 to 64 keys of `things`
  // The server sends the same fields (with `t_s`) to each page; not held.

// From the server
type SessionMessage = { type: "session"; protocol: number; file: string; folder: string;
  params_file: string | null; kept: string | null; memory_gb: number; load_limit_s: number };
  // params_file null: the worker ended before its first `ready`
type PictureMessage = { type: "picture"; picture: number;            // held: the last one
  state: "loading" | "shape" | "complete" | "failed";
  cause: "open" | "file" | "param" | "set" | "stop";
  files: string[] };                 // the shown paths of the outside files whose change started it
type ErrorMessage = { type: "error"; picture: number; kind: string; message: string;
  file: string | null; line: number | null };   // the band; held until a later picture has "shape"
  // Task 17 (S48) adds `code: string | null`: the digest of the text of the craft file of its
  // picture; null for an error that the session makes, and when there is no file
type CodeMessage = { type: "code"; file: string; digest: string; text: string };
  // deleted in Task 17 (S48): from the worker, the session, the page and the records
type CraftMessage = { type: "craft"; picture: number; name: string; set: string | null;
  code: string;        // the digest of the text of the craft file that this craft was made from
  things: Record<string, Thing>; files: OutsideFile[] };
type TreeMessage = { type: "tree"; picture: number; nodes: TreeNode[] };
type ParamsMessage = { type: "params"; picture: number; file: string; exists: boolean;
  digest: string | null; use: string | null; sets: string[]; parameters: Parameter[];
  refused: string | null };
type SceneMessage = { type: "scene"; picture: number; solve_is_display: boolean;
  frames: SceneFrame[]; propellers: Propeller[]; mass: SceneMass; point_masses: ScenePointMass[];
  radars: SceneRadar[]; parts: ScenePart[] };    // the records of protocol 4, with no `pieces`
type PartMessage = { type: "part"; name: string; digest: string; arrays: ArrayEntry[] };
  // loft_points f4 (n, 3), loft_triangles u4 (k, 3), loft_station u4 (n),
  // outline_points f4 (p, 3), outline_starts u4 (stations + 1)
type SolveMessage = { type: "solve"; picture: number; display: boolean;
  mesh: { state: "waiting" | "current" | "failed"; changed: string[]; message: string | null };
  checks: Check[]; warnings: { thing: string; text: string }[];
  tables: { state: "none" | "given" | "kept" | "missing" | "no store" | "waiting" | "not checked";
    missing: TableJob[] } };   // waiting: the mesh is not there yet; not checked: the mesh failed or was stopped
type LatticeMessage = { type: "lattice"; name: string; digest: string; arrays: ArrayEntry[] };
  // lattice_corners f4 (rings, 4, 3)
type ReferenceMessage =
  | { type: "reference"; name: string; file: string; digest: string; deflection_m: number | null;
      notes: string[]; groups: ReferenceGroup[]; arrays: ArrayEntry[] }   // points f4, triangles u4
  | { type: "reference"; name: string; file: string; error: { kind: string; message: string } };
type SourceMessage =
  | { type: "source"; file: string; digest: string;
      kind: "foil_file" | "solid_file" | "reference"; origin_m: Vector3; axes: Matrix3; unit: string;
      parts: string[]; references: string[]; elements: SourceElement[]; sections: SourceSection[];
      note: string | null; arrays: ArrayEntry[] }
  | { type: "source"; file: string; digest: string; error: { kind: string; message: string } };
  // the second form: the job was stopped (kind "Stopped") or failed for this file
  // span_m, chord_m, sweep_m, twist_deg f4 (n); section u4 (n); section_points f4 (m, 2)
type ResultsMessage = { type: "results"; picture: number;
  state: "waiting" | "listed" | "no store" | "no solve" | "failed"; message: string | null;
  store: string | null; code: string | null; no_device: string | null; lines: StatusLine[] };
type JobMessage = { type: "job"; id: number; picture: number; name: string; state: JobState;
  fraction: number | null; message: string | null; thing: string | null; things: string[] };
  // fraction: always null (the server does not tell how much of a job is done)
type RefusedMessage = { type: "refused"; message: string };

type Thing = { kind: string; label: string; line: number | null; rows: Row[];
  moves: string[] };   // the keys of the things that it moves (an actuator: its joint, its flaps
                       // or its propeller); else []
type Row = { label: string; text: string };
type OutsideFile = { path: string; shown: string; sha256: string;
  kind: "foil_file" | "solid_file" | "reference"; parts: string[]; references: string[];
  source: string };   // the digest that the `source` message of this file has for this craft
type Parameter = { name: string; value: number; low: number; high: number; written: number;
  line: number | null };
type State = "good" | "missing" | "error" | "waiting" | "old";
type TreeNode = { id: string; label: string; state: State; note: string | null;
  count: number | null; thing: string | null; icon: string; mark: Mark | null;
  inside: string | null; group: string | null; gate: string | null; built: boolean;
  shows: string[] | null; children: TreeNode[] };
type ScenePart = { name: string; kind: string; frame: string; digest: string;
  end_faces: [number, number][][]; flaps: Flap[] };      // each part is drawn: a stopped cut fails the picture
type TableJob = { key: string; airfoil: string; section: string; parts: string[]; text: string };
type StatusLine = { kind: string; label: string; key: string; state: "current" | "out of date";
  changed: string[]; older: number; made_at: string };   // hs.StatusLine.document()
type ResultLine = StatusLine & { row: string };   // a line of the `results` message (S63)
  // row: the key of its tree row: "results/" + the first 12 hex digits of the SHA-256 of the
  // JSON of [kind, label]
type SourceElement = { name: string; part: string | null; first: number; count: number };
type SourceSection = { name: string; first: number; count: number; upper: number };
  // the first `upper` points of the section are its upper side
// Check, Mark, SceneFrame, Propeller, SceneMass, ScenePointMass, SceneRadar, Flap, ReferenceGroup,
// JobState, ArrayEntry, Vector3, Matrix3: as in protocol 4 (studio/web/src/lib/link/protocol.ts).
```

- **The keys of `things`:** `body`; the name of each part (a foil, a strut, a pod, a propeller,
  a point mass, a radar); `flaps.<name>`; `frames.<name>` (a joint or a mount);
  `actuators.<name>`; `references.<name>`; `files.<shown>` (an outside file); `solve`.
- **The tree:** four sections with the ids `s/sources`, `s/craft`, `s/solve`, `s/results` and
  the labels `SOURCES`, `CRAFT`, `SOLVE`, `RESULTS`. SOURCES: one row `files/<shown>` for each
  outside file, in the order of `hs.outside_files`; `built` is true for a file that a part is
  built from; `shows` holds the names that its eye shows or hides (part names and
  `references.<name>`). CRAFT: the groups `mass` (the body, each point mass), `foils` (each
  foil, its flaps below it with `inside: "flaps.<name>"`), `struts`, `pods`, `propulsion` (each
  propeller), `sensors` (each radar), `joints` (each joint and mount below its parent),
  `actuators`; a group with no row is left out. SOLVE: the rows `settings` (thing `solve`),
  `mesh`, `checks` (a row with `gate` for each gate name), `tables`. RESULTS: one row
  `results/<12 hex>` for each status line (the `row` of its `ResultLine`), or one row
  `results` that says why there is none.
- **The numbers of the jobs:** `1000 * picture + k`, `k` from 1 in the order of the jobs of the
  picture. The names: `cut <part>`, `mesh`, `reference <name>`, `sources`, `results`.
- **The order of the held messages for a new page:** `session`, `code`, `picture`, `error`,
  `craft`, `tree`, `params`, `scene`, each `part`, `solve`, each `lattice`, each `reference`,
  each `source`, `results`, each `job` of the last picture. From Task 17: no `code`; an editor
  gets `session`, then `picture`, `error`, `craft`, `solve` only (S49).

**The page, new and deleted** (`studio/web/src/lib/`):

| Task | New | Deleted |
|---|---|---|
| 5 | `state/work.svelte.ts` | `panels/TabStrip.svelte`, `PanelPlacement.svelte`, `tabs.ts`, `tab_links.ts`, `TextCard.svelte`, `fault_open.ts`; `view/tab_scene.ts`; `state/tabs.svelte.ts`, `state/text.svelte.ts`; `text/` (9 files); the tests of each; `e2e/tabs.spec.ts`, `e2e/text.spec.ts` |
| 6 | `panels/ValueRows.svelte`; `testing/small/`, `testing/minipoc/` (records) | `panels/KeyRows.svelte`; `testing/cat/`, `cat_mass/`, `mistake_key/`, `minipoc/craft.json`, `testing/crafts.ts` |
| 7 | `scripts/measure_viewer.py`, `studio/web/scripts/measure_viewer.mjs` | `scripts/measure_workbench_page.py`, `studio/web/scripts/measure_page.mjs` |
| 9 | `code/editor.ts`, `code/look.ts`, `code/lines.ts`, `panels/CodeCard.svelte`, `e2e/code.spec.ts` | `@codemirror/lang-yaml` |
| 10 | `panels/ParametersCard.svelte`, `panels/params.ts`, `state/params.svelte.ts`, `kit/slider/`, `e2e/params.spec.ts` | |
| 11 | `state/tabs.svelte.ts`, `panels/TabStrip.svelte`, `SourcePanel.svelte`, `SourceCurves.svelte`, `source.ts`, `view/source_view.ts`, `e2e/sources.spec.ts` | |
| 12 | `panels/results.ts` | |
| 17 | `link/editor.ts` | `code/` (`calls.ts`, `editor.ts`, `lines.ts`, `look.ts` and the three tests), `panels/CodeCard.svelte`, `e2e/code.spec.ts`; `@codemirror/lang-python`, `@codemirror/language`, `@codemirror/search`, `@codemirror/state`, `@codemirror/view`, `@lezer/highlight` |

---

### Task 1: Core hygiene

**Files:**
- Modify: `src/hydrosandbox/store.py`, `src/hydrosandbox/project/status.py`,
  `src/hydrosandbox/cli/__init__.py`, `README.md`, `tests/k0.py`, `tests/oracle.py`,
  `tests/baseline/crafts.py`, `pixi.toml`
- Test: `tests/test_store.py`, `tests/project/test_status.py`

**Interfaces:** Consumes nothing. Produces no name.

Inventory 1.6 (C10 to C16, C18, C23, C24); rulings S17, S34.

- [ ] **Step 1: tests first.**
  - `tests/test_store.py::test_a_npz_with_no_json_is_a_miss_and_the_next_put_writes_both`: a
    `put` of the kind `"trim"` with its entry in a store with a folder; remove the `.json`; then
    `get` gives None and `records("trim")` is empty; a second `put` of the same key gives the
    arrays back by `get`.
  - `tests/project/test_status.py::test_the_text_of_missing_tables_needs_no_store_folder`:
    `hs.Status("c", None, (), (job,), hs.code_id(), None).text()` (a `TableJob` made as the
    other tests of the file make one) holds `str(job)` and the words `give a store with a
    folder`, and raises nothing.
- [ ] **Step 2: the changes**, one line each in the report:
  - N2: the docstring of `_write` (`store.py`): a mesh is never written (it is held in memory);
    the equal arrays are of a trim, a linear model and a kind of before.
  - N3: the module docstring of `store.py` says that a `.npz` with no `.json` is a miss and that
    the next `put` writes both.
  - N4: `read_faults` of `tests/k0.py`: a count of 0 needs `events == ["hit"]`, a count of 1
    needs `events == ["miss", "kept"]`. If the default part of the K0 test then fails: stop and
    report the events; change nothing more.
  - N5: `tests/oracle.py:21-24` and `:100`: in the mode `"check"` a value with no file is
    written, not compared; the last line of `test-oracle-runs` must say 13 checked.
  - N6: the README line of `hs.Store(folder, on_disk=("drag_table",))`: this store also keeps
    the cuts of a solid and the reference reads in memory only.
  - N7: the README and the docstring of `cli/__init__.py`: an error document
    (`{"error": ...}`) holds no `set`.
  - N8: `Status._tables_text` has no `assert`: with no store folder it lists the jobs and says
    `give a store with a folder (--kept FOLDER) to make them`.
  - C18, C24 (S34): `tests/baseline/crafts.py:138` says `about 70 s`.
  - C23: the comment of `test-oracle-runs` in `pixi.toml`: 255 s on 4 workers (measured at
    c51749a).
- [ ] **Step 3: run** `pixi run pytest -q tests/test_store.py tests/project/test_status.py
  tests/sim/test_k0.py tests/test_readme.py` (the default part of K0: about 30 s, it uses the
  GPU). Expected: all pass. Lint and type gates. Commit.

### Task 2: What the core lacks for the viewer

**Files:**
- Modify: `src/hydrosandbox/export/scene.py`, `src/hydrosandbox/export/__init__.py`,
  `src/hydrosandbox/describe.py`, `src/hydrosandbox/axes.py`,
  `src/hydrosandbox/project/status.py`, `src/hydrosandbox/__init__.py`,
  `src/hydrosandbox/cli/motion.py`, `docs/interface.md` (made by
  `scripts/interface_summary.py`)
- Create: `tests/export/test_shape_scene.py`, `tests/test_outside_files.py`,
  `tests/test_site_line.py`
- Modify (tests): `tests/export/test_scene.py`, `tests/project/test_status.py`

**Interfaces:**
- Consumes: `tolerance_eta`, `loop_points`, `loft` (`mesh/loft.py:218-436`), `sampled_shapes`
  (`mesh/mesh.py:420`), `flap_range`, `flap_hinge` (`definition/parts.py`), `part_shape_id`
  (`project/document.py:1042`), `_frames`, `_pod`, `_propeller`, `_radar`
  (`export/scene.py:437-507`), `TURNED_MARK`, `REFLECTED_MARK` (`axes.py:43, :58`),
  `ShapeSource.path`, `.sha256`, `.located`, `.kind`; `Reference.file`, `.sha256`, `.name`.
- Produces: the Task 2 block of the names.

Inventory 4.1, 4.4, 4.6, 6.4; design 6.2; rulings S8, S21, S22, S23.

- [ ] **Step 1: tests first, the surface** (`tests/export/test_shape_scene.py`; the crafts:
  `hs.reference_boat()` and `hs.load("vessels/minipoc/minipoc.py", params={})`, no CAD file):
  - `test_shape_scene_makes_no_lattice_and_no_mesh`: with `mesh_unchecked` and the lattice
    maker that `mesh/mesh.py` calls replaced by functions that raise, `shape_scene(craft)`
    gives a `ShapeScene`; `lattice_corners is None` for each part; `solve_is_display` is True,
    and False with the solve of the MiniPOC file.
  - `test_a_typed_part_has_the_loft_of_its_own_stations`: for each lifting part of the
    reference boat, `loft_points` equals `hydrosandbox.mesh.loft.loft(part).points` by bits.
  - `test_a_spline_part_is_within_the_loft_tolerance`: for each lifting part of the MiniPOC,
    the count of `outlines` is the count of `tolerance_eta(shape, shape.stations,
    loop_points(shape, 40), solve.loft_tolerance, surface="the drawn surface")`; for each pair
    of neighbour stations `2 * JUMP_ETA` or more apart, the largest distance from the loop at
    their middle to the mean of their two loops is not above `solve.loft_tolerance *
    shape.mean_chord_m`.
  - `test_the_other_records_are_those_of_scene`: `frames`, `propellers`, `body`,
    `point_masses`, `radars` and `hs.export.mass_totals` equal those of `hs.export.scene(craft,
    hs.mesh_unchecked(craft, solve))`, for both crafts (arrays by `np.array_equal`).
  - `test_a_flap_has_its_hinge_line_and_no_rings`: `eta == flap_range(part, flap)`; `rings` is
    empty; `trailing_edge.shape == (2, 3)`; on the reference boat `hinge_a` and `hinge_b` are
    within 1e-9 m of those of `hs.export.scene`. If this band fails: stop and report.
  - `test_kept_parts_are_not_made_again`: a second call with `kept={first.part_ids[p.name]: p
    for p in first.parts}` gives the same `PartScene` objects; the MiniPOC with
    `params={"mass_kg": 56.0}` gets each kept object; with `params={"incidence_deg": 2.5}`
    only `front_foil` is a new object.
- [ ] **Step 2: tests first, the three small calls.**
  - `tests/test_outside_files.py`: the MiniPOC gives four entries in this order: the front
    `.foil` (`kind == "foil_file"`, `parts == ("front_foil", "front_strut_port",
    "front_strut_stbd")`, `references == ()`), the aft `.foil` (its four parts in the order of
    the craft), the STEP and the STL reference (`kind == "reference"`, `parts == ()`, one name
    in `references`); each `path` is absolute; each `sha256` is the SHA-256 of the bytes. The
    reference boat gives `()`. The kitefoil file gives one entry of the kind `"solid_file"`
    with its lifting parts (when its `hs.load` takes more than 2 s, mark the test `cad_slow`).
  - `tests/test_site_line.py`: `hs.site_line("/a/b.py:41", "/a/b.py") == 41`, also with
    `TURNED_MARK`, with `REFLECTED_MARK` and with both after it; `"/a:b/c.py:7"` gives 7;
    another file, `"<unknown>"` and `"hs new-reference"` give None; a link to the file gives
    the line. Each part, joint, flap, actuator and reference of the MiniPOC has a line of the
    file, and the line of `front_foil` holds the text `file.foil("front_foil"`.
  - `tests/project/test_status.py`: with `platform="P"` and a kept trim whose `made_by` holds
    the ids of now and `"platform": "P"`, the line is current and `platform_of` (replaced by a
    function that raises) is not called; another text gives `("platform",)`; `platform=` with
    the engine `"reference"` is refused (`InvalidDefinition`, the message names `platform`).
  - `tests/export/test_scene.py`: the four places of `plan_is_display` read `solve_is_display`.
- [ ] **Step 3: build.** `shape_scene` in `export/scene.py`: the shapes by
  `sampled_shapes(craft.lifting_parts(), solve, store=store)`, then `loft(part, around=40,
  eta=..., shape=...)`; a pod as `_pod`. `hs.export.pose` takes a `Scene` only. `OutsideFile`
  and `outside_files` in `describe.py`: the sources first in the order of the parts, then the
  references; a path that is a source and a reference has the kind of the source. `site_line`
  in `axes.py`. `hs.status`: with `platform` it calls no `platform_of`. Make
  `docs/interface.md` again.
- [ ] **Step 4: the first numbers** (a script in the scratch folder; the MiniPOC craft file
  in one process; the median of 5 after one run that is not counted): `hs.load`;
  `hs.outside_files`; `hs.describe(craft)`; `hs.part_shape_id` of each part; `craft.ids`;
  `shape_scene` with no `kept`, and with `kept` after a change of `mass_kg`, of
  `incidence_deg` and of the first number of `at_m` of the front file (a copy of the folder).
  Give the table. When `hs.load` plus `shape_scene` of the incidence change or of the place
  change is above 0.30 s, say so in the first line of the report: the controller decides
  before Task 3. Do not tune.
- [ ] **Step 5: run** `pixi run pytest -q tests/export tests/test_outside_files.py
  tests/test_site_line.py tests/project/test_status.py tests/test_cli.py tests/test_readme.py
  tests/test_import_boundary.py tests/definition/test_station_rule.py`, then the fast baseline
  check `pixi run pytest -q tests/baseline` one time (about 90 s, it uses the GPU; this task
  changes a module that reads a craft). Expected: all pass, `typed_crafts.json` not changed.
  Gates. Commit.

### Task 3: The worker that owns the craft, part 1

**Files:**
- Create: `studio/server/hydrosandbox_studio/maker.py`, `documents.py`;
  `studio/server/tests/data/small/small.py`, `studio/server/tests/data/small/hull.stl`;
  `studio/server/tests/test_maker.py`
- Rewrite: `studio/server/hydrosandbox_studio/worker.py`, `scene.py`, `testing.py`;
  `studio/server/tests/test_worker.py`
- Delete: `studio/server/hydrosandbox_studio/craft.py`, `values.py`, `pieces.py`, `tree.py`,
  `messages.py`, `picture.py`, `jobs.py`; `studio/server/tests/test_messages.py`,
  `test_pieces.py`

**Interfaces:**
- Consumes: the Task 2 block; `hs.load`, `hs.Loaded`, `hs.read_params`
  (`project/load.py`, `project/params.py`; the error data `file` and `line`,
  `load.py:345-367`); `hs.describe(craft).document()` (`describe.py:133-158`); the worker
  process of today (`worker.py:237-281`: the limit before the import, `PR_SET_PDEATHSIG`,
  SIGTERM); the frame helpers of today (`scene.py`: `listed`, `frames_of`, `_f4`, `_u4`,
  `_end_faces`, `part_message`).
- Produces: the blocks `worker.py`, `maker.py` and `testing.py` of the names; the messages
  `picture`, `code`, `craft`, `tree`, `params`, `scene`, `part`, `error` as the names give them.
  `session.py`, `app.py`, `__main__.py` and `protocol.py` are Task 4: they do not import after
  this task, as before it.

Inventory 2.3, 2.4, 6.1, C3, C5, C6; rulings S1, S2, S20, S25, S26, S27, S32.

- [ ] **Step 1:** `pixi install -e studio` (one time for the worktree).
- [ ] **Step 2: the small craft file** `small.py` (S32), in body axes (`axes=hs.Axes.BODY`),
  less than 80 lines, no helper function; two parameters `mass_kg` (12.0, 8 to 20) and
  `twist_deg` (0.0, -3 to 3): a typed foil `wing` (three sections, NACA 0012, the twist on its
  middle section) with one flap `flap`, on a joint `rake`; a strut `strut` whose last end
  stands on the wing (`ends_on`); a strut `stay` whose last end is nearer to the wing than
  5 % of its chord and is not declared (the one junction warning of the file); a pod; a
  propeller; a point mass `ballast`; a radar; one actuator on `rake`; a reference `hull` to
  `hull.stl` (a text STL of a box, 12 triangles); `solve(p)` with `dt_s=0.005`,
  `reference_speed_ms=6.0`, `speed_range_ms=(4.0, 10.0)` and no tables.
- [ ] **Step 3: tests first, the process** (`tests/test_worker.py`; entries of `testing.py`
  that do not import the core). Keep each test of today's file that is about the life of the
  process, on the new interface (the limit is set before the core is imported; the process
  ends with the server process; SIGTERM, then SIGKILL after `STOP_S`). New:
  - `ready` comes with `params_file`; a `picture` command reaches the entry, and its messages
    come back in order with their frames;
  - an entry that allocates above the limit gives `"ended"` with the cause `"memory"` and a
    message that names `--memory-gb`; a new process is `ready` after it;
  - with `load_limit_s=1.0`, an entry that sends `picture` `loading` and then sleeps gives
    the cause `"load limit"` in less than 3 s; the message says `the craft file ran for more
    than 1 s` and names `--load-limit-s`;
  - an entry that kills itself gives `"killed"`; `end("stopped")` gives `"stopped"`.
- [ ] **Step 4: tests first, the picture** (`tests/test_maker.py`; a `Maker` in the test
  process on a copy of `small/` in `tmp_path`; `send` appends to a list):
  - the first picture gives, in this order: `picture` (`loading`), `code`, `craft`, `tree`,
    `params`, `scene`, one `part` for each part of `scene.parts`, `picture` (`shape`);
    `picture.files` holds the `files` of the command;
  - `code.text` is the text of the file, `code.digest` the SHA-256 of its bytes;
  - the keys of `craft.things` are those of the names block; the `line` of `wing`,
    `flaps.flap`, `frames.rake`, `actuators.rake`, `references.hull`, `body` and `solve` is
    the line of the file that holds its constructor; the rows of `body` hold `12` with `kg`;
    `craft.files` has one entry (`shown == "hull.stl"`, `kind == "reference"`);
  - the tree has the four sections and the groups of the names block in their order; `mesh`
    and `checks` wait; the row `results` is `missing` with a note that starts with `no store
    folder`;
  - each `part` has the five arrays of the names block; `loft_points` equals that of
    `hs.export.shape_scene` of the same file as float32;
  - `params`: `exists` false, `use` None, `sets == []`, two parameters with their range,
    their written value and their line;
  - a second picture of the same file sends no `code` and no `part`; with a params file that
    gives `mass_kg` 13 (`hs.write_params` in the test) the rows of `body` hold `13`,
    `craft.set` is the set, and no `part` is sent; a save with `twist_deg` written as 1.0
    sends the `part` of `wing` only;
  - a syntax error on line L gives `picture` (`loading`), `code`, `error` (`line == L`, `kind
    == "InvalidDefinition"`), `params`, `picture` (`failed`) and no `craft`; the good text
    after it gives `shape`;
  - `craft(p)` with `bytearray(16 * 2**30)` (in a `Worker` process of its own):
    `error.kind == "MemoryError"`, the message names `--memory-gb`, then `"ended"` with the
    cause `"memory"`;
  - with `hs.outside_files` replaced by a function that gives one entry of the kind
    `"solid_file"` with the SHA-256 A, then B, `solid_file.forget` (counted) is called one
    time at the change and one time at `Maker.close()`.
- [ ] **Step 5: build.** `serve` sets the limit, imports the package, then answers `ready`.
  `Maker.picture`: `hs.load`, then the messages of S20. It keeps the part pictures by
  `hs.part_shape_id` (`kept=` of `shape_scene`) and the digest of each message that it sent.
  The store is `hs.Store(kept)` or `hs.Store()`. A `MemoryError` (also as the cause of an
  error of `hs.load`: `data["error"] == "MemoryError"`) sends the `error` and ends the
  process. `documents.py` makes the rows of a thing from the objects of the craft and from
  `hs.describe(craft).document()`: each value as a text with its unit. A solid part whose
  picture is not kept gets a job `cut <part>` around its surface (S7).
- [ ] **Step 6: run** `systemd-run ... pixi run -e studio pytest -q
  studio/server/tests/test_worker.py studio/server/tests/test_maker.py` and `pixi run ruff
  check studio/server/hydrosandbox_studio/maker.py studio/server/hydrosandbox_studio/documents.py
  studio/server/hydrosandbox_studio/worker.py studio/server/hydrosandbox_studio/scene.py
  studio/server/hydrosandbox_studio/testing.py studio/server/tests/test_worker.py
  studio/server/tests/test_maker.py studio/server/tests/data`. Expected: all pass, 0 errors;
  give the time of the two files. Commit.

### Task 4: The server: the session, the watch, the loop, the band

**Files:**
- Create: `studio/server/hydrosandbox_studio/watch.py`; `studio/server/tests/test_watch.py`
- Rewrite: `studio/server/hydrosandbox_studio/session.py`, `protocol.py`, `app.py`,
  `__main__.py`; `studio/server/tests/test_session.py`, `test_app.py`, `test_hs_studio.py`
- Modify: `studio/server/hydrosandbox_studio/testing.py`, `__init__.py` (docstring)

**Interfaces:**
- Consumes: `Worker` and its events, `Maker` messages (Task 3); `origin_allowed`,
  `page_folder`, `NO_PAGE`, `kept_fault`, `memory_limit` of today (`app.py`, `__main__.py`).
- Produces: the blocks `watch.py` and `session.py` of the names; `protocol.page_message`;
  `python -m hydrosandbox_studio <craft.py>` with the options of S15; `app` as the names give
  it; `Session.worker_pid`.

Inventory 2.2, 2.6, 7.4, C1, C19; rulings S3, S9, S24, S25, S27, S28.

- [ ] **Step 1: tests first, the watch** (`tests/test_watch.py`; files in `tmp_path`; a clock
  that the test moves):
  - no change gives `{}`; the same bytes with a new `mtime` give `{}`; new bytes give `{path:
    digest}` (64 hex); a path with no file that gets a file is reported;
  - S24: a file made empty gives `{}` while less than 0.3 s pass, and new bytes then give one
    entry; a file that stays empty for 0.3 s is reported; a file removed and written again in
    less than 0.3 s gives one entry (none when the bytes are equal); a file that stays removed
    for 0.3 s gives `{path: None}`;
  - `watch(paths)` keeps the digest of a path that stays; `known(path, digest)` makes the
    next `poll` silent for that digest.
- [ ] **Step 2: tests first, the session** (`tests/test_session.py`; the test client of
  Starlette as a context manager; one app on a copy of `small/` for each test that does not
  end the worker):
  - an open gets `session` first (`protocol == 5`), then the held messages in the order of
    the names block;
  - a save with another mass gives, in less than 2 s, a `picture` with a higher number, the
    cause `"file"` and the state `shape`, and the rows of `body` hold the value; the same
    bytes saved again give no `picture` in 0.5 s; a change of `hull.stl` gives `picture.files
    == ["hull.stl"]`;
  - **Review Focus 1:** three saves 20 ms apart (the masses 13, 14, 15): the last `craft`
    holds 15; the numbers of the `picture` messages never go down; no `craft` with 13 or 14
    comes after the `craft` with 15;
  - a save with a syntax error gives `error` and `picture` (`failed`); a second page that
    opens then gets the `craft`, the `scene` and each `part` of the last good picture, the new
    `code` and the `error`; the good text gives `shape`, and a third page gets no `error`;
  - **Review Focus 3:** a server on a file that has a syntax error from the start: the page
    gets `session`, `picture`, `code`, `error`, `params` and no `craft`; a good save gives
    `shape`. A server with `load_limit_s=1.0` on a file whose `craft(p)` runs `while True:
    pass`: `error.kind == "LoadLimit"` in less than 4 s; a good save gives `shape`;
  - **Review Focus 4:** `hull.stl` written in two steps (made empty, 0.1 s, other bytes)
    gives one new picture with the state `shape` and no `error`; `hull.stl` removed gives,
    after `GONE_WAIT_S`, an `error` whose message names `hull.stl`, and a new page still gets
    the last good `scene`; the file put back gives `shape`;
  - two pages get the picture of one save; a `part` whose digest did not change is not sent
    again to an open page; a save that removes the pod gives a `scene` with no pod, and a new
    page gets no `part` of it;
  - the worker killed with SIGKILL (`Session.worker_pid`): `error.kind == "WorkerEnded"`,
    `picture` (`failed`), no new `picture` in 1 s; a save gives `shape`;
  - S25: a new Python process imports `hydrosandbox_studio.app` and
    `hydrosandbox_studio.session`; then `hydrosandbox` and `numpy` are not in `sys.modules`.
- [ ] **Step 3: tests first, the app and the command** (`tests/test_app.py`,
  `tests/test_hs_studio.py`): the tests of today's files about the origins, the first message
  and the page folder, on protocol 5 (`{"type": "open", "protocol": 4}` gets `refused` with
  the words `protocol 5`); `page_message` gives None for a text that is not JSON, for a type
  that the page cannot send and for a field of a wrong type. `main([...])` gives 2 with one
  line for: a path that is not a file; a path that does not end with `.py` (`is not a craft
  file`); a `--kept` that is not a folder; `--memory-gb x`; `--load-limit-s 0`. It prints `hs
  studio: http://127.0.0.1:<port>`.
- [ ] **Step 4: build.** `Session.run` starts the worker, asks for picture 1 (the cause
  `"open"`) at once, and runs the poll (`POLL_S`) and the events. It watches the craft file,
  the path of `ready` and the `path` of each entry of `craft.files`; the shown paths of the
  outside files that changed go into `files` of the command. It holds each message by its
  type and name, drops the `part` that a new `scene` does not name and the `reference` and
  the `source` that a new `craft` does not name, and holds the `error` until a later
  `picture` has the state `shape`. A message with a digest equal to the held one is not sent
  again. After `"ended"`: the `error` (`"MemoryError"`, `"LoadLimit"` or `"WorkerEnded"`),
  `picture` (`failed`), each open job as `failed`; no picture until the next change (S28).
- [ ] **Step 5: run** `systemd-run ... pixi run -e studio pytest -q studio/server/tests`
  (the whole server tier is six files now; give its time against the budget of 60 s),
  `pixi run lint`, `pixi run -e studio typecheck-studio`. Expected: all pass, 0 errors. Commit.

### Task 5: The page loses its YAML-bound parts

**Files:**
- Delete: the files of the row "5" of the table of the names.
- Create: `studio/web/src/lib/state/work.svelte.ts`, `state/work.svelte.test.ts`
- Modify: `studio/web/src/lib/link/protocol.ts`, `panels/Workbench.svelte`, `PanelCard.svelte`,
  `Header.svelte`, `find.ts`, `ribbon.ts`, `page_tools.ts`, `shell.ts`,
  `workbench.svelte.test.ts`, `routes/+page.svelte`, and each file that imports a deleted
  module (`command grep -a -rln "tabs\|tab_scene\|tab_links\|fault_open\|#lib/text" src e2e`)

**Interfaces:**
- Consumes: the page of today on protocol 4 and its old records (they still work in this task).
- Produces: `class Work` in `state/work.svelte.ts`: the state of the work of one workspace
  (the selection, the layers, the open rows and the filter of the tree, the pointed thing):
  each field of a tab of today's `state/tabs.svelte.ts` that is not about a piece, with the
  same `runed` persisted key for the craft. The page holds one `Work`. The types `Piece*`,
  `Placement*`, `Place`, `PieceScene` and the fields `pieces`, `places` leave `protocol.ts`;
  `GROUP.placement` goes.

Inventory 2.7, 2.8, 6.2; ruling S12.

- [ ] **Step 1:** `pixi run -e studio npm --prefix studio/web ci` (one time for the worktree).
- [ ] **Step 2: tests first** (`state/work.svelte.test.ts`): the cases of
  `state/tabs.svelte.test.ts` that are about the craft tab, on `Work`: the selection is kept;
  the layers are read back from the persisted state; a selection of a thing that the craft
  loses is cleared.
- [ ] **Step 3: delete and move the callers.** No tab strip, no text card, no placement card,
  no tool that opens the text. The header shows the craft name only. Give the count of deleted
  lines in the report.
- [ ] **Step 4: run** `pixi run -e studio npm --prefix studio/web test` (the whole unit tier:
  under 10 s; the old records still feed it), `npm run check`, `npm run lint`, then `npm run
  build` and `npm run e2e -- e2e/shell.spec.ts` one time (about 60 s, under the cap). Expected:
  all pass. Commit.

### Task 6: The page on protocol 5

**Files:**
- Rewrite: `scripts/record_studio_session.py`; `studio/web/src/lib/link/protocol.ts`,
  `link/session.svelte.ts`, `testing/record.ts`; `studio/web/e2e/replay.ts`
- Create: `studio/web/src/lib/testing/small/`, `testing/minipoc/` (each `session.json` and
  `frame-<k>.bin`); `panels/ValueRows.svelte`; `studio/server/tests/test_records.py`
- Delete: the files of the row "6" of the table of the names
- Modify: `link/client.ts`, `theme.css`, and each module of `panels/`, `view/`, `routes/` and
  `e2e/` that reads a message of protocol 4 or an old record (`command grep -a -rln
  "protocol.ts\|testing/" src e2e`), with its unit test; the `e2e/*.spec.ts` files change for
  the types and the record names only (Task 14 runs them)

**Interfaces:**
- Consumes: the server of Task 4; the types of the names block.
- Produces:
  - the recorder: for each craft it starts the app on a copy of the folder of the craft in a
    scratch folder, plays its story through the test client and writes the record. The story
    of `small`: (1) the open, to `shape`; (2) a save with the body mass 13, to `shape`; (3) a
    save with the axis of the joint `rake` as two numbers, to `failed`; (4) the first text
    again, to `shape`. The story of `minipoc`: the open, to `shape`. Later tasks add steps at
    the end. `--check` writes nothing and gives exit code 1 when a file would change.
  - `recorded(name: "small" | "minipoc", upTo?: number): Recorded[]` (`upTo`: the count of
    steps of the story) and `recordedOf(name, type)` (the last message of a type) in
    `testing/record.ts`;
  - `class Session`: `info: SessionMessage | null`, `picture`, `error`, `code`, `craft`,
    `tree: TreeNode[]`, `params`, `scene`, `parts`, `lattices`, `solve`, `references`,
    `sources`, `results`, `jobs`, `get old(): boolean` (an `error` with a `craft`: the last
    good picture stays), `stop(job)`. Later tasks fill the fields that this task only
    declares;
  - `GROUP = { mass, foils, mesh, checks }`, `SECTION = { sources, craft, solve, results }`
    (the ids of the names block) and `BODY = "body"` in `protocol.ts`.

Inventory 2.7, 3.3, 5.1, 5.2, 6.2, C3, C5; rulings S9, S12, S20, S26, S32.

- [ ] **Step 1: the records.** Write the recorder and run it. `tests/test_records.py` (server
  tier, about 3 s): the record `small` on the disk is the record that the recorder makes now
  (the story played in `tmp_path`, each file compared by bytes). Two runs give the same bytes:
  `t_s` is 0, the folder of the copy is written as `/record/<name>`, and no message of a
  story holds a time or a code id.
- [ ] **Step 2: tests first** (unit; on the record `small` unless it says `minipoc`):
  - `link/session.svelte.test.ts`: after step 1, `picture.state == "shape"`, `craft.name ==
    "small"`, `parts` has each name of `scene.parts`; after step 3, `error.line` is the line
    of the joint, `old` is true, and `scene`, `craft` and each entry of `parts` are the
    objects of before; after step 4, `error` is null; a `scene` removes the parts that it
    does not name;
  - `panels/workbench.svelte.test.ts`: the selection and the isolation of `Work` do not
    change at step 3;
  - `panels/tree.test.ts`: the labels of the sections are `SOURCES`, `CRAFT`, `SOLVE`,
    `RESULTS`; the row of `wing` is found by its thing; the filter `fla` keeps `wing` and its
    flap; (`minipoc`) the group `foils` has three rows and `struts` four;
  - `panels/thing.test.ts`, `panels/mass.test.ts`: the rows of `body` are the rows of the
    message, in their order; the totals are those of `scene.mass`;
  - `panels/shell.test.ts`: `bandOf` gives `old: the craft file has 1 error` with an `error`
    and a `craft`, `the craft file has 1 error` with an `error` and no `craft`, and no line
    with no `error`;
  - `view/parts.test.ts`, `view/craft.test.ts`: a part with no lattice has no lattice object;
    `sync` makes an object only for a new digest; a part whose `ScenePart.digest` is null has
    no object.
- [ ] **Step 3: build.** The page handles each message of the names block that Tasks 3 and 4
  send; the others are stored in their field of `Session`. The tree card shows the nodes of
  `tree` as it showed those of `craft.tree`. `PanelThing` shows `Thing.rows` with
  `ValueRows.svelte` (a label and a text; the block and the tokens of `KeyRows.svelte`, with no
  origin chip). With `session.old` the view is drawn with less colour: one token
  `--old-saturation: 0.4` in `theme.css`, a `filter: saturate(...)` on the canvas; the cards do
  not change. The groups `propulsion`, `sensors`, `mass` use the panels of today on `scene`.
- [ ] **Step 4: run** the whole unit tier (`npm test`), `npm run check`, `npm run lint`, `npm
  run build`, then `npm run e2e -- e2e/shell.spec.ts` and `npm run e2e -- e2e/view.spec.ts`
  one time each; `pixi run -e studio pytest -q studio/server/tests/test_records.py`; `pixi run
  lint`. Expected: all pass. Then start `python -m hydrosandbox_studio <a copy of small.py>
  --no-open` on a free port, open the page one time in a headless Chrome (a Playwright script
  in the scratch folder), save the file with another mass and take a picture of the page: say
  in the report what the mass panel showed. End the server by its pid. Commit.

### Task 7: The first rough measure of the times

**Files:**
- Create: `scripts/measure_viewer.py`, `studio/web/scripts/measure_viewer.mjs`
- Rewrite: `studio/web/src/lib/state/times.ts`, `state/times.test.ts`
- Modify: `studio/web/src/routes/+page.svelte` (the hook `window.__studio.times`)
- Delete: `scripts/measure_workbench_page.py`, `studio/web/scripts/measure_page.mjs`

**Interfaces:**
- Consumes: the server and the page of Tasks 4 and 6; `studio/web/scripts/renderer.mjs` (it
  refuses a software renderer); the way of today's script to start a server under the memory
  cap on a free port and to end it by its pid (`scripts/measure_workbench_page.py:68-90`).
- Produces: `class PictureTimes` (`state/times.ts`): `pictures: PictureTime[]`, `PictureTime =
  { picture, cause, loading_ms, shape_ms, frame_ms, mesh_ms, mesh_frame_ms }` (each a
  `performance.now()` value or null): the page got `picture` `loading`; it got `picture`
  `shape`; the first frame that it drew after it applied that message; it got a `solve` with
  the mesh `current`; the first frame after the lattices of that picture. The script: `--out
  FOLDER` (a scratch folder; it copies `vessels/minipoc/` there and never writes under
  `vessels/`), `--rough`, `--gl`; it writes `FOLDER/viewer_times.json` and prints a table.

Design 8 (the times); rulings S14, S20.

- [ ] **Step 1: tests first** (`state/times.test.ts`): a `picture` `loading`, then `shape`,
  then a frame give the three times in order; a frame before `shape` does not count; a `solve`
  with the mesh `waiting` sets no `mesh_ms`; a second picture gets its own entry.
- [ ] **Step 2: the script, rough form.** One server on the copy, one page in a headless Chrome
  with the GPU flags. After the first picture is whole: 5 changes each of (a) `mass_kg` and (b)
  `incidence_deg` by a write of `minipoc.params.json` in the copy (the slider message comes in
  Task 10), (c) the first number of `at_m` of the front file by a save of the craft file of the
  copy (a text replace that must match one time). Before each change the script waits until
  the page has no picture in work. The time of a change is from the write (wall clock of the
  script) to `performance.timeOrigin + frame_ms` of the first picture with a higher number.
  It gives each time, the median, and the split of the median change: the write to
  `loading_ms`, `loading_ms` to `shape_ms`, `shape_ms` to `frame_ms`.
- [ ] **Step 3: one run** (the page built, the GPU idle: read `nvidia-smi` first; under the
  memory cap): `pixi run -e studio python scripts/measure_viewer.py --rough --out
  ~/claude-scratch/2026-12-05/stage5-task7/run`. Give the table and the split in the report. A
  median above 0.5 s is in the first line of the report, with the split: the controller
  decides. Do not tune the band, the measure or the craft, and change no other code in this
  task.
- [ ] **Step 4: run** `npm test -- src/lib/state/times.test.ts`, `npm run check`, `npm run
  lint`, `pixi run lint`, `pixi run typecheck`. No file of the code names a deleted script
  (`command grep -a -rn "measure_workbench_page\|measure_page.mjs" scripts studio src tests`
  finds nothing). Commit.

### Task 8: Part 2: the mesh, the checks and the references as jobs; the group SOLVE

**Files:**
- Modify (server): `studio/server/hydrosandbox_studio/maker.py`, `documents.py`, `scene.py`,
  `session.py`, `testing.py` (`serve_slow`); `studio/server/tests/test_maker.py`,
  `test_session.py`
- Create (server): `studio/server/tests/test_minipoc.py`
- Modify (page): `studio/web/src/lib/link/session.svelte.ts`, `view/craft.ts`, `view/parts.ts`,
  `view/references.ts`, `panels/notgood.ts`, `panels/jobs.ts`, `panels/PanelGroup.svelte`,
  `CheckRows.svelte`, `JobCard.svelte`, `StateChip.svelte`, and their unit tests;
  `e2e/state.spec.ts`; the two records (made again)

**Interfaces:**
- Consumes: `Maker`, `Worker.skip`, `Worker.end` (Task 3); `Session` (Task 4);
  `hs.mesh_unchecked(craft, solve, *, store)` and its `JunctionWarning` (`mesh/mesh.py:258`),
  `Mesh.report`, `Mesh.made_by`, `Mesh.lattices`; `solver.layout.layout` for the ring corners
  (as `export/scene.py:381-412`); `hs.reference.read(reference, *, budget, store)`,
  `ReferenceMesh`; `hs.tables_needed(craft, solve, *, store)`; `changed_of`
  (`project/status.py:270`).
- Produces: the messages `solve`, `lattice`, `reference`, `job`, and `picture` `complete`; the
  jobs `mesh` and `reference <name>`; the steps of the two stories wait for `complete` (the
  story of `minipoc` sends `stop` for its two reference jobs when they are `waiting`).

Inventory 4.4, 4.5, 6.4; design 6.5, 8; rulings S2, S6, S16, S19, S28.

- [ ] **Step 1: tests first, the maker** (`tests/test_maker.py`, in the test process on a copy
  of `small/`; the mesh of the test: `hs.mesh_unchecked` of the same file):
  - after `picture` `shape` comes a `solve` with `mesh.state == "waiting"`, `changed == []`,
    `display` false; then the job `mesh` (`waiting`, `running`, `done`), one `lattice` for
    each lifting part (`lattice_corners` equals the ring corners of the layout of the test
    mesh as float32), a `solve` with `mesh.state == "current"` and one row of `checks` for
    each result of `mesh.report` (its name, `thing` the part, `good` or `error`), a `tree`
    whose rows `mesh` and `checks` are `good` when the report passed, else `error`; then the
    job `reference hull` and a `reference` whose `points` equal those of `hs.reference.read`
    as float32; `picture` `complete` is the last message;
  - S16: `solve.warnings` has one entry with `thing == "stay"`; its text starts with the
    owner text of the strut and does not hold `declared at`;
  - a change of `mass_kg` (a params file): the first `solve` has `mesh.state == "current"`;
    no job `mesh` and no `lattice` come. A change of `twist_deg`: `"waiting"` with `changed ==
    ["shape"]`. A change of `dt_s` in `solve(p)`: `["solve mesh"]`. No `solve(p)`:
    `solve.display` is true;
  - a declared end that is too far from its part (a save that moves `strut` by 1 m): `solve`
    has `mesh.state == "failed"` with the message of the core; the parts of part 1 were sent
    and the picture ends with `complete`;
  - tables: `small` gives `tables.state == "none"`; `tables="kept"` with no store folder
    gives `"no store"`; with a store folder that holds no table, `"missing"` with one entry or
    more, the row `tables` is `missing` with the mark `unchecked`, and there is no `error`;
  - S19: `newer` is called with `SETTLE_S` before the first job; when it gives True there, no
    `job` and no `complete` are sent; when it gives True after the first job, each job that
    did not start ends as `stopped` with the message `stopped: a newer picture came`;
  - `skip=["reference hull"]` gives that job as `stopped` and a `reference` with the error
    kind `"Stopped"`.
- [ ] **Step 2: tests first, the session** (`tests/test_session.py`; a server with
  `entry="hydrosandbox_studio.testing:serve_slow"`):
  - **Review Focus 1:** a save while the slow reference job runs: the `reference` of the
    first picture comes, then the picture of the save reaches `shape`; no message of the first
    picture comes after the `picture` `loading` of the second;
  - `stop` of a job that waits: it ends as `stopped`, the others run; `stop` of the job that
    runs: `job` `stopped` in less than 2 s, then a new picture with the cause `"stop"` reaches
    `complete` with the job `reference hull` as `stopped`; a page that opens in between gets
    the last good `scene`.
- [ ] **Step 3: the MiniPOC, one test** (`tests/test_minipoc.py`, about 5 s): a server on a
  copy of `vessels/minipoc/` in `tmp_path`; the test sends `stop` for the two reference jobs
  when they are `waiting` and waits for `complete`. Then: nine `part` messages;
  `solve.mesh.state == "current"`; `tables.state == "no store"`; the line of `front_foil` is
  inside `front_parts` and the line of `elevator_stbd` inside `aft_unit`; `craft.files` has
  four entries.
- [ ] **Step 4: build, the server.** The jobs run after `SETTLE_S`: `mesh`, then one
  `reference <name>` for each reference. The maker reads `newer(0.0)` before each job and
  catches the warnings of the mesh (`warnings.catch_warnings(record=True)`). It keeps the
  `made_by` of the last mesh that it sent: equal ids of now give `current` with no job;
  `changed` comes from `changed_of`. The session sends `("skip", job)` for a stop of a job
  that waits; for the job that runs it ends the worker and asks for the picture again with
  the cause `"stop"` and `skip` (S28).
- [ ] **Step 5: tests first and build, the page** (unit, on the records made again):
  `session.svelte.test.ts`: `solve`, each `lattice`, each `reference` and each `job` land in
  their field; a `scene` removes the lattice of a part that it does not name.
  `view/parts.test.ts`: a `lattice` makes the lattice object of its part; a new digest
  replaces it. `panels/notgood.test.ts`: the list holds each failed check and each warning of
  `solve` (with the sign `⚠` and its thing); a missing table is a mark, not an error.
  `panels/jobs.test.ts`: the jobs of the last picture show. The panel of the group `mesh`
  shows the rows of `checks`; the panel of a thing shows its warnings below its rows.
- [ ] **Step 6: run** the three server test files; the recorder, then `tests/test_records.py`;
  the unit tier; `check`; `lint`; `npm run build` and `npm run e2e -- e2e/state.spec.ts`;
  `pixi run lint`; `typecheck-studio`. Expected: all pass. Commit.

### Task 9: The code card

**Files:**
- Create: `studio/web/src/lib/code/editor.ts`, `code/editor.test.ts`, `code/look.ts`,
  `code/lines.ts`, `code/lines.test.ts`, `panels/CodeCard.svelte`, `studio/web/e2e/code.spec.ts`
- Modify: `studio/web/package.json`, `package-lock.json` (`@codemirror/lang-python` in, the
  newest 6.x with an exact pin as the other CodeMirror packages; `@codemirror/lang-yaml` out);
  `panels/Workbench.svelte`, `ribbon.ts`, `page_tools.ts`, `shell.ts`, `state/work.svelte.ts`

**Interfaces:**
- Consumes: `Session.code`, `Session.error`, `Session.craft.things` (Task 6); the editor and
  the card of before as the model of the look: `git show b6a5a97:studio/web/src/lib/text/editor.ts`,
  `text/look.ts`, `panels/TextCard.svelte`.
- Produces: `thingsOnLine(things: Record<string, Thing>, line: number): string[]`;
  `lineOf(things, keys: readonly string[]): number | null` (the line of the first key that has
  one); `errorLine(error: ErrorMessage | null, code: CodeMessage | null): number | null` (None
  when the file of the error is not the file of the code) in `code/lines.ts`;
  `Work.code: { open: boolean }`.

Design 8 (the code card), 9; inventory 7.1; rulings S4, S5.

- [ ] **Step 1: tests first.**
  - `code/lines.test.ts` (`minipoc`): the line of `front_foil` holds `file.foil("front_foil"`
    in `code.text`; the line that holds `hs.FirstOrder(each.name` gives each actuator that this
    line makes (`thingsOnLine` has more than one key, each starts with `actuators.`); a line
    with no thing gives `[]`. (`small`, step 3): `errorLine` is the line of the joint; with an
    error of another file it is null.
  - `code/editor.test.ts`: the text cannot be changed (a typed key changes nothing, the cursor
    moves); the Python mode is in the state; the error line has the class `cm-error-line` and
    the sign `✗` in the gutter; each line of the selected things has the class
    `cm-selected-thing`; a new `code` message keeps the scroll when the digest is equal.
  - `e2e/code.spec.ts` (`small`, one test with steps): a click on `wing` in the tree marks its
    line in the card; the cursor on the line of the joint selects `frames.rake` in the tree;
    after step 3 of the story the card shows `✗` on the line and the message below it, the
    band says `old: the craft file has 1 error`, and the selection is still `frames.rake`.
  - **Review Focus 3** (`e2e/code.spec.ts`, a second test; the messages are made in the test):
    `session`, `picture` (`failed`), `code`, `error`, `params` and no `craft`: the code card is
    open with the error line, the band says `the craft file has 1 error`, the tree card says
    that there is no picture yet.
- [ ] **Step 2: build.** The card is where the text card was (right, below the bar of the
  view), closed by default; an error opens it. It shows the craft file only, read only, with
  line numbers. A click on a thing scrolls to its line; a move of the cursor selects the things
  of its line (a line with no thing changes nothing).
- [ ] **Step 3: run** the unit tier, `check`, `lint`, `npm run build`, `npm run e2e --
  e2e/code.spec.ts`. Expected: all pass. Commit.

### Task 10: The parameters card

**Files:**
- Modify (server): `studio/server/hydrosandbox_studio/protocol.py`, `session.py`, `maker.py`,
  `documents.py`; `studio/server/tests/test_maker.py`, `test_session.py`, `test_app.py`
- Create (page): `studio/web/src/lib/panels/ParametersCard.svelte`, `panels/params.ts`,
  `panels/params.test.ts`, `state/params.svelte.ts`, `state/params.svelte.test.ts`,
  `studio/web/e2e/params.spec.ts`
- Modify (page): `link/session.svelte.ts`, `panels/Workbench.svelte`;
  `scripts/record_studio_session.py` and the record `small` (step 5 of its story: `set_param`
  of `mass_kg` to 14, to `complete`)

**Interfaces:**
- Consumes: `hs.read_params`, `hs.write_params`, `hs.ParamSets` (`project/params.py`);
  `Worker.picture(write=...)` (Task 3); `Watch.known` (Task 4); `Session.params`,
  `Session.picture` (Task 6).
- Produces: `write` of a `picture` command: `{"name": str, "value": float, "set": str | None}`
  (ruling S46) or `{"use": str | None}`; `Session.setParam(name: string, value: number)`, `Session.useSet(set: string |
  null)`; `class ParamChanges` (`state/params.svelte.ts`): `change(name, value)`,
  `picture(message: PictureMessage)`, `waiting: boolean`.

Design 7.4, 8; inventory 4.7; ruling S10.

- [ ] **Step 1: tests first, the write** (`tests/test_maker.py`; a copy of `small/`):
  - no params file and `write={"name": "mass_kg", "value": 13.0}`: `hs.read_params` then
    gives `ParamSets({"default": {"mass_kg": 13.0}}, use="default")`; `params.exists`;
    `params.use == "default"`; the rows of `body` hold `13`; no `part`; the cause is `"param"`;
  - with a set in use, the value goes into that set and the other sets do not change; with a
    file, no set in use and no set `default`, the set `default` is made and put in use; with
    a set `default` that is not in use, nothing is written and `params.refused` is `choose a
    set first: no set is in use`;
  - a value outside `low` to `high`, and a name that the craft does not ask: nothing is
    written; `refused` names the range, or the names that exist;
  - `write={"use": "ballast"}` writes `use`; `{"use": None}` gives the written values; a set
    that the file does not have is refused;
  - **Review Focus 5:** the file `{"use": "old", "sets": {"old": {"mass": 70}, "ok":
    {"mass_kg": 14}}}`: the picture fails; `error.message` names `'mass'` and the params
    file; `params.sets == ["ok", "old"]`, `params.use == "old"`, `params.parameters` are those
    of the last good picture; then `write={"use": "ok"}` gives `shape` with the mass 14;
  - a params file that is not JSON: the `error` names the file; `params.refused` says `the
    params file is not valid: correct it in an editor`; a `write` then changes no byte of it;
  - after all writes, the folder of the copy holds one new file only: `small.params.json`.
- [ ] **Step 2: tests first, the session** (`tests/test_session.py`, `test_app.py`):
  `page_message` takes `set_param` (a text and a finite number) and `use_set` (a text or
  null); a `set_param` of one page gives the `params` and the `craft` of the new picture to a
  second page; one `set_param` gives one `picture` `loading` in 1 s (the poll does not load a
  second time for the file that the worker wrote); **Review Focus 2:** 20 `set_param` with no
  wait (the masses 9.0 to 18.5): the last `craft` holds 18.5, the file holds 18.5, the numbers
  of the pictures never go down, and no `craft` with another mass comes after it.
- [ ] **Step 3: tests first, the page.**
  - `state/params.svelte.test.ts`: the first `change` sends at once; while it waits, a later
    value replaces the value that waits (no queue); a `picture` with a higher number and the
    state `shape` or `failed` sends the value that waits; 100 changes with 3 such pictures
    give 4 sends or fewer, and the last send holds the last value;
  - `panels/params.test.ts`: one row for each parameter with its range; the list of the sets
    starts with `(written values)`; the rows are off when the file has a set `default` and no
    set in use; a `refused` text shows under the card title; with an `error` the list of the
    sets still works (**Review Focus 5**);
  - `e2e/params.spec.ts` (`small`, one test with steps): the card shows `mass_kg` and
    `twist_deg`, each with a slider and a number; a new number sends one `set_param` (the
    routed websocket keeps what the page sent); step 5 of the story then shows `14` in the
    mass panel and in the card.
- [ ] **Step 4: build.** The maker applies each `write` of the commands that wait, in their
  order, then loads one time. The session holds back a poll result that is only the params
  file while a write waits for its `params` message, then gives its digest to `Watch.known`.
  The card is at the top right (design 8, the sketch): the set list, then a row for each
  parameter: the name, the number field, the slider (1000 steps of its range). The page makes
  no set and deletes none.
- [ ] **Step 5: run** the three server test files, the recorder and `tests/test_records.py`,
  the unit tier, `check`, `lint`, `npm run build`, `npm run e2e -- e2e/params.spec.ts`,
  `pixi run lint`, `typecheck-studio`. Expected: all pass. Commit.

### Task 11: SOURCES with eyes and marks; the source tab

**Files:**
- Create (server): `studio/server/hydrosandbox_studio/sources.py`;
  `studio/server/tests/test_sources.py`
- Modify (server): `maker.py`, `documents.py`
- Create (page): the files of the row "11" of the table of the names, and their unit tests
  (`state/tabs.svelte.test.ts`, `panels/source.test.ts`, `view/source_view.test.ts`)
- Modify (page): `link/session.svelte.ts`, `state/layers.svelte.ts` (and its test),
  `blocks/Tree.svelte`, `panels/TreeCard.svelte`, `Workbench.svelte`, `Header.svelte`,
  `view/show.ts`, `routes/+page.svelte`; the two records (made again)

**Interfaces:**
- Consumes: `hs.outside_files` (Task 2); `Shape.elements`, `Shape.station`, `Shape.airfoil`,
  `Shape.length_m` (`docs/interface.md:222-237`); `hs.FoilFile(path, at_m=(0, 0, 0)).elements`;
  `ShapeSource.values()` and `Reference.placement` for the placement; `Work` (Task 5); the tab
  strip of before as the model of the look (`git show b6a5a97:studio/web/src/lib/panels/TabStrip.svelte`).
- Produces: `SOURCE_STATIONS = 33`; the job `sources` (after the references) and the `source`
  messages; `TreeNode.built` and `TreeNode.shows` on the rows of SOURCES; the things
  `files.<shown>` (rows: the kind, the placement, the SHA-256, the parts); `class Tabs`
  (`state/tabs.svelte.ts`): `craft: Work`, `sources: { file: string; work: Work }[]`,
  `active`, `open(file)`, `close(file)`; `Layers.eye(id: string, on: boolean)`.

Design 8 (the tree, the source tab), decision 5; rulings S11, S22, S29, S30.

- [ ] **Step 1: tests first, the server** (`tests/test_sources.py`; a `Maker` on a copy of
  `vessels/minipoc/` in `tmp_path`, with `skip` of the two reference jobs):
  - SOURCES has four rows in the order of `hs.outside_files`; the two `.foil` rows have
    `built` true and `shows` equal to their part names; the two reference rows have `built`
    false and `shows == ["references.<name>"]`;
  - the `source` of the front file: `kind == "foil_file"`; `elements` are the names of
    `hs.FoilFile(path, at_m=(0, 0, 0)).elements` in that order; each element of a part has
    `count == 33` and its `part`; `span_m`, `chord_m`, `sweep_m`, `twist_deg` and `section`
    have `33 * (count of used elements)` rows; for three rows `chord_m` equals
    `shape.station(eta).chord_m` as float32 (`eta` by the rule of Step 2); `span_m` increases
    inside each element; each `section` is an index of `sections`, whose names all differ;
  - the `source` of a reference has `kind == "reference"`, no curve row and its name in
    `references`; `origin_m` is the place of the origin of the file in body axes;
  - a solid file (`hs.outside_files` replaced by a function that gives one entry of the kind
    `"solid_file"` with the parts of `small`): `note` holds `the whole file is not drawn`;
  - a change of `mass_kg` sends no `source`; a change of `incidence_deg` sends the `source`
    of the front file only.
- [ ] **Step 2: build, the server.** The stations of an element with the range `eta_from` to
  `eta_to` and the width `w`: 33 equal steps from `eta_from + 1e-6 * w` to `eta_to - 1e-6 *
  w` (a station at a break is of one side only). `span_m = eta * shape.length_m`; `chord_m`
  and `twist_deg` from `shape.station(eta)`; `sweep_m = station.le_m[0] - origin_m[0]`;
  `section`: the index of `shape.airfoil(eta).name` in the sections; `section_points`: the
  upper points, then the lower points of each section, as the airfoil holds them. `axes`: row
  `k` is the unit axis `k` of the file in body axes.
- [ ] **Step 3: tests first, the page.**
  - `state/layers.svelte.test.ts`: an eye that is off hides each name of `shows` and nothing
    else; it stays off after a new picture; a row with `shows` null has no eye;
  - `panels/tree.test.ts`: a row of SOURCES whose file is in `picture.files` has the mark
    `busy` from `loading` until the picture is `complete` or `failed`;
  - `state/tabs.svelte.test.ts`: `open` makes one tab for a file and activates it; `close`
    gives the craft tab back with its selection; with an `error` the tabs stay; a good picture
    that does not have the file closes its tab;
  - `view/source_view.test.ts`: in the tab of the front file only its three parts are shown;
    in the tab of the hull only that reference; the triad of the tab is at `origin_m` with the
    rows of `axes`;
  - `panels/source.test.ts`: the rows of a curve of one element (`first`, `count`); the
    points of a section; an element with no part has the words `not used by a part`;
  - `e2e/sources.spec.ts` (`minipoc`, one test with steps): the row of the front file has the
    mark of a built file and an eye; with the eye of the aft file off, `__studio.drawn` has no
    elevator and no rudder; a double click on the front file opens the tab
    `front_251017_v4.foil` with the four curves and the placement in the panel; the close
    gives the craft tab with the aft eye still off.
- [ ] **Step 4: build, the page.** The eye and the mark `▣` are in the row of the tree block
  (the icons of `blocks/icons`). The curves are drawn as SVG lines with the tokens of the page
  (no chart library). A source tab keeps its own `Work`. The tab of a solid file shows its
  parts and the `note`.
- [ ] **Step 5: run** `tests/test_sources.py`, `tests/test_maker.py`, the recorder and
  `tests/test_records.py`, the unit tier, `check`, `lint`, `npm run build`, `npm run e2e --
  e2e/sources.spec.ts`, `pixi run lint`, `typecheck-studio`. Expected: all pass. Commit.

### Task 12: RESULTS and the child that reads the platform

**Files:**
- Create: `studio/server/hydrosandbox_studio/device.py`; `studio/server/tests/test_device.py`;
  `studio/web/src/lib/panels/results.ts`, `panels/results.test.ts`
- Modify: `studio/server/hydrosandbox_studio/maker.py`, `documents.py`, `session.py`,
  `worker.py`; `studio/server/tests/test_maker.py`, `test_session.py`;
  `studio/web/src/lib/link/session.svelte.ts`, `panels/PanelGroup.svelte`

**Interfaces:**
- Consumes: `hs.status(craft, solve, *, store, platform=)` (Task 2), `Status.document()`
  (`project/status.py:237`); `hydrosandbox.sim.engines.platform_of` (`sim/engines.py:65`);
  `Store.put(kind, key, arrays, record, *, craft, label, made_by)` for the entries of the tests.
- Produces: `device.main() -> int` (it prints `{"platform": text}` or `{"no_device":
  message}`); `async device.read(limit_s: float = 30.0) -> dict[str, str]` (it runs the child
  with `sys.executable -m hydrosandbox_studio.device`); the job `results` (the last job of a
  picture); the `results` message; the rows `results/<k>` of the tree; `resultRows(line:
  StatusLine): Row[]` in `panels/results.ts`.

Design 6.7, 8 (RESULTS, out of date); inventory 4.6, 7.3; rulings S7, S8.

- [ ] **Step 1: tests first, the server.**
  - `tests/test_device.py`: `device.main()` with `platform_of` replaced: a text gives
    `{"platform": "P"}`; `hs.NoDevice("m")` gives `{"no_device": "m"}`; each with exit code
    0. One run of the real child (about 2 s): one JSON line with one of the two keys.
  - `tests/test_maker.py` (a store folder in `tmp_path`; a kept trim made by `Store.put` with
    `craft="small"`, the label `"trim 6 m/s"` and a `made_by` of the ids of now with
    `"platform": "P"`): with `platform={"platform": "P"}`, `results.state == "listed"` with
    one line `current`, and the tree has one row `results/0` with that label; after a change
    of `mass_kg` the line is `out of date` with `changed == ["mass"]`, and the row is `old`
    with the note `out of date: mass`; `platform_of` (replaced by a function that raises) is
    not called. With `platform=None`: `results.state == "waiting"`, and
    `Maker.platform({"platform": "P"})` then runs the job. With `{"no_device": "m"}`
    (`platform_of` raises `hs.NoDevice("m")`): the line is out of date with `platform`, and
    `results.no_device == "m"`. No store folder: `"no store"`, one row `results` with the
    note `no store folder: start with --kept FOLDER`, no job `results`. No `solve(p)`: `"no
    solve"`.
  - **no Warp in the worker** (about 3 s): a script run by `subprocess.run([sys.executable,
    "-c", ...])` drives a `Maker` on a copy of `small/` with that store folder and
    `platform={"platform": "P"}` to `complete`, then asserts `"warp" not in sys.modules`.
  - `tests/test_session.py`: with `kept`, `device.read` (replaced by a function that counts)
    is called one time after the first `picture` `shape`, also after two pictures; with no
    `kept` it is not called.
- [ ] **Step 2: build.** The session starts `device.read` one time and gives its answer to
  the worker (`Worker.platform`, and `platform=` of each later `picture`). The maker runs
  `hs.status(craft, solve, store=store, platform=text)` only when it has an answer; with
  `no_device` it calls `hs.status` with no `platform`. A fault of the child (a time limit, an
  exit code that is not 0) gives `results.state == "failed"` with the message.
- [ ] **Step 3: the page.** `panels/results.test.ts` (messages made in the test): the rows of
  a line: the kind, the label, the state with the names that changed, the time, the count of
  older results; a `results` with `no_device` gives one more row with its text. The panel of a
  row of RESULTS shows these rows; the tree shows the note of the row.
- [ ] **Step 4: run** the three server test files, the recorder with `--check` (no record
  changes: no story has a store folder), the unit tier, `check`, `lint`, `pixi run lint`,
  `typecheck-studio`. Expected: all pass. Commit.

### Task 13: `hs studio`, the README, the interface text, the gates

**Files:**
- Modify: `src/hydrosandbox/cli/studio.py`, `src/hydrosandbox/cli/__init__.py`,
  `tests/test_cli.py`, `scripts/interface_summary.py` (its head text), `docs/interface.md`,
  `README.md`, `pixi.toml` (the comments of the studio tasks),
  `studio/server/pyproject.toml` (the description)

**Interfaces:** Consumes `python -m hydrosandbox_studio` (Task 4). Produces the command of S15.

Inventory 2.6, 6.3, C1, C2, C8, C19; ruling S15.

- [ ] **Step 1: tests first** (`tests/test_cli.py`, in place of the two tests of today; the
  server is not started):
  - `main(["studio", "craft.py", "--port", "8791", "--no-open", "--kept", "kept",
    "--memory-gb", "16", "--load-limit-s", "20"])` gives the child the command `["-m",
    "hydrosandbox_studio", "craft.py", "--port", "8791", "--no-open", "--kept", "kept",
    "--memory-gb", "16", "--load-limit-s", "20"]`; with the path only: `["-m",
    "hydrosandbox_studio", "craft.py", "--port", "0"]`;
  - `main(["studio", "cat.yaml", "--no-open"]) == 2`, no child starts, and stderr holds `is not
    a craft file` and `.py`;
  - outside the environment `studio` the message names `pixi run -e studio hs studio <craft
    file>`.
- [ ] **Step 2: the texts.** The docstring of `cli/__init__.py` and the parser (the argument
  `craft`, `--kept` with no default folder, `--load-limit-s`). The head of
  `docs/interface.md` says that the studio shows a craft file; make the file again. The README
  section "The studio": how to start it; the four groups of the tree; the two parts of a
  picture; the parameters card and the one file that it writes; `--kept`; and the stated
  limits of S4, S7, S10, S19, S22, S27, S28, S29 and S31, one line each, with no ruling id.
  The section has no word on the code card, on F8 or on `Show code` (Task 17 deletes them:
  S48). Its last line says that the code stays in the editor of the person and that the
  section "The editor link", next after this one, says how the editor and the studio work
  together (Task 19 writes that section).
- [ ] **Step 3: run** `pixi run pytest -q tests/test_cli.py tests/test_readme.py
  tests/test_import_boundary.py`, `pixi run lint` (0 errors in all of the repository: the six
  import-order errors of `studio/server` went with the old modules), `pixi run typecheck`,
  `pixi run -e studio typecheck-studio`. Expected: all pass. Commit.

## The editor link: Tasks 17, 18 and 19

Tasks 17 to 19 run after Task 13 and before Task 14 (S47). They build the link design. Each
obeys Global Constraints; its scratch folder is `~/claude-scratch/2026-12-05/stage5-taskN/`.

**Review Focus of the editor link.** Five failures that a person who uses the link will meet,
most likely first. Each has its test in the task that owns the code.

1. **A Python file that is not a craft file** (each other Python file of the project). The
   language server starts no studio server, sends no message and answers `null` or `[]`.
   Task 18 (`test_a_file_that_is_not_a_craft_file_costs_nothing`).
2. **The text in the editor has changes that are not saved**, and the person points at a
   line, moves the cursor or clicks in the studio. No wrong line: no hover, no `select`, no
   jump; the findings stay, and the save brings the new ones. Task 18
   (`test_a_buffer_with_changes_is_silent`).
3. **No studio server runs when the editor opens the craft file**, or the run folder holds
   the file of a server that was killed. The language server starts a server with no window;
   the stale file goes. Task 18 (`test_registry.py`; the first test of `test_lsp.py`).
4. **The cursor moves while the picture of a save loads.** The studio selects the things of
   the last cursor line when the picture comes, never the things that the old text had on
   that line. Task 18 (`test_a_cursor_line_waits_for_the_picture_of_the_saved_text`); Task 17
   (a `select` with a key that the page does not have).
5. **Two editors on one craft file** (two windows; a language server that the editor starts
   again), also for a craft file outside the folder that the editor opened. One studio
   server; the open window of the studio keeps its link. Task 18
   (`test_a_second_language_server_uses_the_same_studio_server`,
   `test_the_studio_server_ends_when_the_last_client_leaves`).

The loop of a pick also has its tests (a pick shows the line, the editor moves its cursor, the
cursor selects each thing of the line): Task 17 (the source `"editor"`), Task 18
(`test_a_reveal_shows_the_line_and_its_echo_selects_nothing`).

**Where the link design goes.** Decision 1 (one truth): Task 18 (the language server holds
messages only; the import test). Decision 2 (who starts what, the button): Task 18 (the
start, the lens, `hs.openStudio`, `hs studio` on a server that runs), Task 19 (the task, the
setting `code_lens`). Decision 3 (what the editor shows): Task 18. Decision 4 (the cursor):
Tasks 17 and 18. Decision 5 (the jump): Tasks 17 and 18; S58 changes its way (the request of
the protocol first, the command of the editor as an option). Decision 6: Task 17. Decision 7:
Task 19. The answers of Denis: 1 (the code card goes): Task 17; 2 (the button): Tasks 18 and
19; 3 (Rust): Task 19, step 4; 4 (no VS Code): nothing is built or tested for VS Code.

### Task 17: The page without the code card; select and reveal through the server

**Files:**
- Delete: `studio/web/src/lib/code/calls.ts`, `calls.test.ts`, `editor.ts`, `editor.test.ts`,
  `lines.ts`, `lines.test.ts`, `look.ts`; `studio/web/src/lib/panels/CodeCard.svelte`;
  `studio/web/e2e/code.spec.ts`
- Create: `studio/web/src/lib/link/editor.ts`, `link/editor.test.ts`
- Modify (page): `link/protocol.ts`, `link/session.svelte.ts`, `state/selection.svelte.ts`,
  `state/work.svelte.ts`, `state/tabs.svelte.ts` (its head comment), `keys.ts`,
  `panels/Workbench.svelte`, `Ribbon.svelte`, `ribbon.ts`, `page_tools.ts`, `theme.css`,
  `routes/+page.svelte`, `routes/gallery/+page.svelte` (the one reader of `--code-comment`);
  the unit tests `link/client.test.ts`, `link/session.svelte.test.ts`,
  `state/selection.svelte.test.ts`, `state/work.svelte.test.ts`, `keys.test.ts`,
  `panels/ribbon.test.ts`, `page_tools.test.ts`, `find.test.ts`, `workbench.svelte.test.ts`;
  `studio/web/package.json`, `package-lock.json`; `e2e/ribbon.spec.ts`, `e2e/params.spec.ts`,
  `e2e/state.spec.ts`, `e2e/replay.ts` (a way to send one message that is not of the record)
- Modify (server): `studio/server/hydrosandbox_studio/protocol.py`, `session.py`, `app.py`,
  `maker.py`; `studio/server/tests/test_app.py`, `test_session.py`, `test_maker.py`; the two
  records (made again)

**Interfaces:**
- Consumes: `Selection`, `watchActs`, `Tabs.craft`, `Tabs.work`, `Tabs.open` (`state/`); the
  page `Session` and the fake link of `link/session.svelte.test.ts`; `replay(...).sent`
  (`e2e/replay.ts`); `Session._take`, `_pages`, `HELD`, `DIGESTED` (`session.py`);
  `Maker._code_message`, `_error`, `_exit_error`, `_memory` (`maker.py`).
- Produces: the Task 17 lines of the names: the protocol, `protocol.py`, `session.py`, the
  page.

The link design, decisions 4, 5, 6; rulings S48, S49, S50. The lists above are of 999f53d:
before the first change, `git grep -n -i "code" -- studio/web/src studio/web/e2e
studio/web/package.json` gives the readers of now.

- [ ] **Step 1: tests first, the server.**
  - `tests/test_app.py::test_a_message_of_the_page_is_read_only_when_it_is_whole` (more
    cases): `{"type": "reveal", "file": "small.py", "line": 18, "code": "ab"}` and `{"type":
    "select", "things": ["wing", "flaps.flap"]}` come back whole. None: a `reveal` with the
    line 0, the line `"18"`, the line `true`, no `code`, an empty `file`; a `select` with no
    thing, with a thing that is a number, with an empty thing, with 65 things.
  - `tests/test_app.py::test_the_role_of_a_client`: `role` gives `"page"` for an `open` with
    no `role` and with `"page"`, and `"editor"` for `"editor"`; `refusal` of an `open` with
    the role `"robot"` holds `the role 'robot' is not known: a client is a page or an editor`.
  - `tests/test_session.py::test_an_editor_gets_its_messages_and_the_session_passes_select_and_reveal`
    (one server on a copy of `small/`; two pages and one editor on the test client; about
    2 s): the editor gets `session` first; up to `picture` `complete` each of its messages
    has a type of `EDITOR_TYPES` and none has `arrays`; a `select` of the editor with
    `["wing"]` comes to each page with `t_s`, and not to the editor; a `reveal` of one page
    comes to the editor with its three fields, and to no page; a `select` of a page, a
    `reveal` of the editor and a `set_param` of the editor give no message to any client in
    0.3 s (`during`), and the copy has no params file; after the editor closed, a `reveal` of
    a page raises nothing, and a save still gives its picture to the pages.
  - `tests/test_maker.py`: the first picture sends no `code` (`picture`, then `craft`);
    `craft.code` is the SHA-256 of the bytes of the craft file; the `error` of a syntax error
    has `code` equal to the SHA-256 of the failed text. `tests/test_session.py`: the `error`
    of a worker that ended has `code` None. Each test of today that names the `code` message
    loses that name; no assertion on `craft.code` goes.
- [ ] **Step 2: build, the server.** `app.py` reads the role of the first message, gives it
  to `Session.open`, and gives each message of `RELAYED` to `Session.relay`, each other to
  `Session.receive`. `session.py`: the editors are in a list of their own; `_take` sends to an
  editor only a type of `EDITOR_TYPES`; `relay` sends with `t_s` under the lock of the
  session and holds nothing. `maker.py` sends no `code` (the digest of the bytes stays, for
  `craft.code` and for the `code` of each `error` that it makes). Each `error` of the session
  has `"code": None`. Make the two records again.
- [ ] **Step 3: tests first, the page** (unit).
  - `link/editor.test.ts` (the record `small`): `revealOf` for `wing` from `"tree"` and from
    `"view"` gives `{file: "small.py", line: 18, code: craft.code}`; with `inside:
    "flaps.flap"` the line 17; from `"editor"`: null; null also for `files.hull.stl` (no
    line), for a group (no thing), with no craft and with no `session` message; of two
    things, the line of the first that has one. `selectedOf` keeps the keys that the craft
    has, in their order; no craft gives `[]`. The cases of `lineOf` come from
    `code/lines.test.ts`.
  - `link/session.svelte.test.ts`: a `select` message is `session.select` (a second one with
    the same keys is a new object); `session.reveal("small.py", 18, "ab")` sends `{type:
    "reveal", file: "small.py", line: 18, code: "ab"}`; the session has no field `code`.
  - `state/selection.svelte.test.ts`: the test of the source `"text"` is of `"editor"`.
  - `panels/workbench.svelte.test.ts` (the shell on the record `small`, with a fake link):
    (a) a `select` of `["stay"]` selects `stay` in the craft tab with `from === "editor"`,
    its row shows in the tree, and the link got no `reveal`; (b) a `select` of `["no_such"]`
    changes nothing; (c) **Review Focus 4:** a `select` of `["stay", "no_such"]` selects
    `stay` only; (d) `select(["wing"], "tree")` on the work sends one `reveal` with the line
    18, the same select again sends a second one, and `"view"` sends too; (e) after a click
    on the switch `Editor` (then `aria-pressed="false"`) a select from the tree sends none;
    (f) with the tab of a source file active (`tabs.open`), a `select` changes the selection
    of the craft tab only, and the active tab stays.
  - `panels/ribbon.test.ts`: no selection has the tool `show_code`; `followTitle(true)` is
    `Follow in the editor: on. A click on a thing shows its line in the editor`,
    `followTitle(false)` is `Follow in the editor: off`. `page_tools.test.ts`,
    `find.test.ts`: the tool `follow` with the label `Follow in the editor` and no key; no
    tool `code`. `keys.test.ts`: F8 has no action; `ACTIONS` has `toggle_panels` and
    `quick_find` only. `state/work.svelte.test.ts`: the tests of `CodeFocus` go.
- [ ] **Step 4: build, the page.** Delete the files and each name of S48. `Workbench.svelte`:
  one effect gives each new `session.select` to `tabs.craft.selection.select(selectedOf(...),
  "editor")`; `watchActs` on the selection of the active tab sends `revealOf(...)` through
  `session.reveal` while the switch is on. The switch `Editor` is the block `Tool` at the
  place of `Code`, with the icon `text`. The cards that ended above the code card end at
  `--cards-bottom`. A reader of a `--code-*` token outside the deleted files takes a token
  that stays (`routes/gallery/+page.svelte`: `--panel-muted`); the report names each one.
  `npm --prefix studio/web uninstall` of the six packages.
- [ ] **Step 5: the end-to-end files.**
  - The second test of `e2e/code.spec.ts` moves to `e2e/state.spec.ts` as `a craft file that
    fails at the open: the band says the error, the tree card has no picture` (**Review Focus
    3** of the plan), with its assertions that are not of the card: the band holds `small.py
    has 1 error` and no `old:`; the tree card holds `small.py has 1 error` and has no row.
    From its first test, after step 3 of the story: the band says `old:` and the selection is
    still `frames.rake`; they go to the test of the load error of `state.spec.ts` when it does
    not hold them. The report names each other assertion of the file as "of the card:
    deleted".
  - `e2e/ribbon.spec.ts`: each list of tools loses `Show code`; `Code` is `Editor`; in Quick
    find the rows `Show code` and `Code tool, F8` go and `Follow in the editor tool` comes.
    The test `with nothing selected ... it keeps the switch Editor` gets two steps: the
    routed socket sends `{type: "select", things: ["wing"], t_s: 0}`, the row `foils/wing` is
    selected and `sent` has no `reveal`; a click on the row of `stay` puts one `reveal` with
    the line 28 in `sent`.
  - `e2e/params.spec.ts`: the step with F8 and the open code card goes; the check of the
    cube stays for `params` and `selection`.
- [ ] **Step 6: run** `pixi run -e studio pytest -q studio/server/tests/test_app.py
  studio/server/tests/test_maker.py studio/server/tests/test_session.py`; the recorder, then
  `tests/test_records.py`; the unit tier, `check`, `lint`; `npm run build`; `npm run e2e --
  e2e/ribbon.spec.ts e2e/params.spec.ts e2e/state.spec.ts`; `pixi run lint`;
  `typecheck-studio`. Expected: all pass, and `git grep -n -i
  "codemirror\|lezer\|CodeCard\|toggle_code\|show_code\|--code-" -- studio/web/src
  studio/web/e2e studio/web/package.json` gives nothing. The new server test takes about 2 s;
  the unit tier stays under 10 s. Commit.

### Task 18: `hs lsp`, the language server of a craft file

**Files:**
- Create: `studio/server/hydrosandbox_studio/registry.py`;
  `studio/server/hydrosandbox_studio/lsp/__init__.py`, `__main__.py`, `wire.py`, `lines.py`,
  `findings.py`, `link.py`, `server.py`; `studio/server/tests/conftest.py`,
  `test_registry.py`, `test_lsp_units.py`, `test_lsp.py`
- Modify: `studio/server/hydrosandbox_studio/__main__.py`, `app.py`, `session.py`;
  `studio/server/tests/test_app.py`, `test_session.py`; `src/hydrosandbox/cli/studio.py`,
  `src/hydrosandbox/cli/__init__.py`, `tests/test_cli.py`; `README.md` (one line for `hs lsp`
  in "The `hs` command")

**Interfaces:**
- Consumes: the roles, `select` and `reveal` (Task 17); the messages `session`, `picture`,
  `error` (`picture`, `file`, `line`, `code`), `craft` (`picture`, `code`; `things`: `kind`,
  `label`, `line`, `rows`), `solve` (`picture`, `mesh.state`; `checks`: `name`, `state`,
  `thing`, `message`; `warnings`: `thing`, `text`); `python -m hydrosandbox_studio`
  (`__main__.py`); `run_studio`, `find_spec` (`cli/studio.py`); `websockets.sync.client.connect`
  (as `tests/test_app.py`); `SMALL`, `copied`, `saved` (`testing.py`); the transport of the
  spike (`craft_lsp.py`: `read_message`, `send`, the guard of stdout).
- Produces: the Task 18 lines of the names. For Task 19: the command `hs lsp` with its
  options, the capabilities, the command `hs.openStudio`, `hs studio` on a server that runs.

The link design, decisions 1 to 5; rulings S51 to S58. Budget: the three new test files take
8 s or less in all; `test_lsp.py` has one studio server for all of its tests.

- [ ] **Step 1: tests first, the registry, the server, the command** (`tests/conftest.py`:
  for each test of the tier the variable `HYDROSANDBOX_STUDIO_RUN` is a folder of
  `tmp_path`).
  - `tests/test_registry.py` (no process but a short child): `folder()` is the variable,
    else `$XDG_RUNTIME_DIR/hydrosandbox`, else `<tempfile.gettempdir()>/hydrosandbox-<uid>`,
    and it is made with the mode 0700; `write(craft, port)` makes `studio-<pid>.json` with
    the resolved path, the port and `os.getpid()`; `find` gives it while a socket of the test
    listens on the port. **Review Focus 3:** an entry with the pid of a child that ended, and
    an entry with a live pid and a port that nothing listens on, give None, and their files
    are gone. A file that is not JSON is ignored and stays. Of two live entries of one craft
    file, the one with the newer file time wins. An entry of another craft file is not given.
    `remove` of a path that is gone raises nothing. Inside `lock()`, a second open of
    `start.lock` with `LOCK_EX | LOCK_NB` raises.
  - `tests/test_app.py`: (a) `main([str(SMALL), "--no-open"])` with the fake server of
    `configs`: while its `run` runs, the run folder holds one entry with the path of
    `SMALL`, the port of the printed address and the pid; after `main` it holds none; (b)
    with `registry.find` replaced by an entry of the port 4321 and `webbrowser.open` by a
    list: `main([str(SMALL)])` gives 0, prints `hs studio: http://127.0.0.1:4321 (the server
    that runs already)`, opens that address and makes no server; with `--no-open` it opens
    nothing; with `--kept` it makes its own server; (c) `--alone-s 0` and `--alone-s x` are
    refused with one line; `--alone-s 2` gives `session.alone_s == 2.0`.
  - `tests/test_session.py::test_a_server_that_is_alone_calls_back_one_time` (`app(craft,
    alone_s=0.3, on_alone=...)`; about 2 s): no call while a page, then an editor, is open
    for 0.6 s; after the last close one call in 0.3 to 1.5 s and no second one; with the
    default no call in 0.6 s.
  - `tests/test_cli.py`: `main(["lsp", "--kept", "k", "--editor", "zed -e", "--alone-s",
    "30"])` gives `os.execv` (replaced) `sys.executable` and `[sys.executable, "-m",
    "hydrosandbox_studio.lsp", "--kept", "k", "--editor", "zed -e", "--alone-s", "30"]`;
    `main(["lsp"])` gives no option; with `find_spec` that gives None it gives 2, starts
    nothing, and stderr names `pixi run -e studio hs lsp`.
- [ ] **Step 2: tests first, the parts with no process** (`tests/test_lsp_units.py`, under
  1 s in all; the text of `SMALL` and a copy of it in `tmp_path`; the messages are made in
  the test with the lines of that file: `frames.rake` 16, `flaps.flap` 17, `wing` 18, `stay`
  28, `body` 39, `actuators.rake` 40, `solve` 45; `Server` gets a `write` that keeps each
  message and an `attach` that gives a fake link with a port and a list of what was sent).
  - `test_the_wire_reads_and_writes_whole_messages`: two messages written to a `BytesIO`
    come back equal; the `Content-Length` of a message with `é` counts its UTF-8 bytes; the
    end of the stream gives None; a head with no `Content-Length` raises `ValueError`.
  - `test_the_lines_of_a_call_find_its_things`: `lines_around(text, 20) == [20, 18]`, `(text,
    29) == [29, 28]`, `(text, 40) == [40, 35]`, `(text, 5) == [5]`; a text that is not Python
    gives `[line]`. `things_at` gives `["wing"]` for the lines 18, 20 and 23, `["stay"]` for
    29, `["actuators.rake"]` for 40, `["flaps.flap"]` for 17, and `[]` for 13 and 36.
    `call_end(text, 18) == 23`, `(text, 28) == 29`, `(text, 16) == 16`. `is_craft_file`:
    true for the text, and for the text with the last `)` of line 13 deleted; false for
    `import os\n` and for a `def craft(` with an indent. `craft_line(text) == 12`.
  - `test_the_findings_have_their_line_their_kind_and_their_words`: `error_finding` of an
    error on line 13: severity 1, the line index 12, from the first character that is not a
    blank to the end of the line (UTF-16 units), `source == "hs"`, the message of the error;
    an error of `small.params.json` (no line) is on index 11 (`def craft(`).
    `check_findings`: a warning of `stay` has severity 2 on index 27 with its text; a failed
    check of `wing` has severity 1 on index 17 with `<name>: <message>`; a warning of
    `solve` has severity 4 on index 44; a check with the state `good` gives nothing; a thing
    with no line is on index 11. `hover(craft, text, 20)`: `contents.kind == "markdown"`, the
    value starts with `**foil wing**` and has one line `- <label>: <text>` for each row; two
    things of one line are apart by `---`; line 5 gives None. `symbols`: one for each thing
    with a line, in the order of the lines, the name `<kind> <label>` (`_` as a space), the
    kind 19; for `wing` the range is the lines 18 to 23 and the selection range is line 18.
    `lens`: one lens on index 11 with the title `Open the studio`, the command
    `hs.openStudio` and the URI as its one argument; a text with no `def craft(` gives `[]`.
  - `test_a_file_that_is_not_a_craft_file_costs_nothing` (**Review Focus 1**): `didOpen` and
    `didSave` of a file with `import os\n`: `attach` is not called and nothing is written;
    `hover` answers `null`; `codeAction`, `documentSymbol` and `codeLens` answer `[]`.
  - `test_the_findings_are_of_the_saved_text`: `didOpen` of the copy calls `attach` one
    time. A `craft` in step and a `solve` whose mesh waits publish nothing. The `solve` of
    that picture with the state `current` and the warning of `stay` publishes one Warning on
    index 27; the same `solve` again publishes nothing. An `error` on line 13 with the `code`
    of the saved file publishes one Error on index 12 and no warning. A `picture` `shape`
    with a later number publishes `[]`; the `craft` and the `solve` `current` of that picture
    bring the warning back. An `error` with another `code` publishes nothing. `didClose`
    publishes `[]` and closes the link.
  - `test_a_buffer_with_changes_is_silent` (**Review Focus 2**): after a `didChange` with one
    more line at the top: `hover` on the line of `wing` answers `null`; `documentSymbol`
    answers `[]`; a `codeAction` sends no `select`; a `reveal` writes no `window/showDocument`
    (one `window/logMessage`); a `solve` `current` with a second warning publishes nothing;
    the `didChange` and a `didSave` publish nothing. After a `didChange` back to the saved
    text the hover answers, and the two warnings are published.
  - `test_a_cursor_line_sends_one_select`: a `codeAction` with the start line index 19
    answers `[]` and sends `{"type": "select", "things": ["wing"]}`; the same request again
    sends nothing; index 28 sends `["stay"]`; index 4 sends nothing.
  - `test_a_cursor_line_waits_for_the_picture_of_the_saved_text` (**Review Focus 4**): the
    copy is saved with one new first line, and the buffer follows (`didChange`, `didSave`).
    A `codeAction` on index 16 (the joint now; `flaps.flap` in the held craft) sends
    nothing. The `craft` of the new text (`frames.rake` on line 17) sends `["frames.rake"]`
    one time. No `select` holds `flaps.flap`.
  - `test_a_reveal_shows_the_line_and_its_echo_selects_nothing`: with
    `window.showDocument.support` in `initialize`, a `reveal` `{file: "small.py", line: 18,
    code: <the digest of the copy>}` writes one request `window/showDocument` with the URI
    of the copy, `takeFocus` false and the selection at index 17, character 4; the
    `codeAction` on index 17 that follows sends no `select`; one on index 27 then sends
    `["stay"]`. A `reveal` with another `code` writes no request. With `editor=["zed",
    "-e"]` the command `["zed", "-e", "<path>:18:5"]` runs (the runner is replaced) and no
    request is written. With no support and no option: one `window/logMessage`.
  - `test_open_the_studio_opens_the_address_of_the_link`: `workspace/executeCommand` of
    `hs.openStudio` with the URI calls `open_page("http://127.0.0.1:<port of the link>")`
    one time and answers `null`.
  - `test_a_lost_link_clears_the_findings_and_the_next_save_attaches_again`: `lost(file)`
    publishes `[]`; `attach` is not called again before a `didSave`, then one time.
  - `test_the_protocol_of_the_editor`: `initialize` answers `serverInfo.name == "hs lsp"`
    and the capabilities `textDocumentSync` `{openClose: true, change: 1, save:
    {includeText: false}}`, `hoverProvider`, `codeActionProvider`, `documentSymbolProvider`,
    `codeLensProvider` `{resolveProvider: false}`, `executeCommandProvider` `{commands:
    ["hs.openStudio"]}`; a request of a method that is not known gets the error -32601; a
    notification that is not known is ignored; `shutdown` answers `null`; `handle` gives
    False at `exit`.
  - `test_the_language_server_imports_no_core` (a child process, about 0.3 s): after
    `import hydrosandbox_studio.lsp.__main__`, `sys.modules` has no `hydrosandbox`, `numpy`,
    `starlette` or `uvicorn`.
- [ ] **Step 3: tests first, the processes** (`tests/test_lsp.py`; a helper `Editor` in the
  file starts `python -m hydrosandbox_studio.lsp --alone-s 1` on pipes and reads with a time
  limit). One fixture for the file: a run folder of its own (`tmp_path_factory`; each process
  gets it in its environment) that holds the entry of a pid that ended for the craft file (a
  stale file), a copy of `small/`, and the first language server, which opens the copy after
  an `initialize` that says `window.showDocument.support` and whose `rootUri` is another
  folder. The fixture ends, by its exact pid, each process that it started and that still
  runs.
  - `test_with_no_studio_server_the_language_server_starts_one_with_no_window` (**Review
    Focus 3**): the stale file is gone; the run folder has one entry, of the copy, with a
    live pid whose command line holds `--no-open` and `--alone-s`; the first language server
    gets one `publishDiagnostics` with one Warning on index 27 in less than 8 s.
  - `test_the_editor_gets_the_hover_and_the_outline`: `hover` on index 19 holds `**foil
    wing**`; `documentSymbol` has `foil wing` with the lines 18 to 23; `codeLens` has the
    one lens.
  - `test_the_cursor_selects_in_a_page_and_a_pick_shows_the_line`: a websocket client of the
    port of the entry opens as a page and reads to `picture` `complete`; a `codeAction` on
    index 27 gives it `select` with `["stay"]`; its `reveal` `{file: "small.py", line: 18,
    code: craft.code}` gives the editor side the request `window/showDocument` with the
    line index 17; the test answers `{success: true}`.
  - `test_a_second_language_server_uses_the_same_studio_server` (**Review Focus 5**): a
    second `Editor` on the same run folder opens the copy and gets the same finding; the run
    folder still has one entry with the same pid; it ends with `shutdown` and `exit`, exit
    code 0, and the first one still gets its hover.
  - `test_a_save_with_an_error_shows_it_on_its_line`: the copy is saved with the last `)` of
    line 13 deleted (`saved`, then `didChange` and `didSave`): the findings are one Error on
    index 12; the good text saved again: one Warning on index 27.
  - `test_the_studio_server_ends_when_the_last_client_leaves` (the last test; **Review Focus
    5**): the first language server ends with `shutdown` and `exit`; in less than 5 s the pid
    of the entry is gone and the run folder has no entry.
- [ ] **Step 4: build.** The names, with these rules where a test does not fix them:
  - `__main__.py` of the server: the look for a running server (S53) comes before the bind;
    the entry is written after `listener.listen()` and removed in a `finally`; `on_alone`
    sets `should_exit` of the uvicorn server. `Session` counts a client from the start of its
    `open`.
  - `lsp/__main__.py`: the protocol goes to a copy of the file descriptor 1, and the
    descriptor 1 goes to stderr (a library or a browser start cannot write into the
    protocol). The main thread reads the editor and calls `Server.handle`; one thread of each
    `Link` reads the studio server and calls `Server.studio` or `Server.lost`; one lock of
    `Server` guards its state and its writes. At the end of the stream or at `exit` each link
    closes; the exit code is 0 after `shutdown`, else 1.
  - `Link`: inside `registry.lock()`, `find`; with none, the start of S54 and a `find` each
    50 ms up to `START_WAIT_S`. Then `connect("ws://127.0.0.1:<port>/ws", max_size=None)` and
    `open` with the role `"editor"`. A start that fails and a `refused` raise with one line;
    `Server` shows it by `window/showMessage` (the type Error) one time for each file.
  - `Server` keeps for each open craft file: the text and the version of the buffer, its
    link, the held `picture`, `error`, `craft` and `solve`, the last list that it published,
    the last cursor line with its version, and the line that waits (S57). It reads
    `saved(path)` at each use (the file is small) and keeps no copy. The request
    `window/showDocument` has an id of its own (`hs-<n>`); an answer with `success` false or
    an error gives one `window/logMessage`.
  - `cli`: the parser `lsp` with the three options, `run_lsp` in `cli/studio.py`, the
    docstring of `cli/__init__.py`, the README line.
- [ ] **Step 5: run** `pixi run -e studio pytest -q --durations=12
  studio/server/tests/test_registry.py studio/server/tests/test_lsp_units.py
  studio/server/tests/test_lsp.py studio/server/tests/test_app.py
  studio/server/tests/test_session.py`; `pixi run pytest -q tests/test_cli.py
  tests/test_import_boundary.py tests/test_readme.py`; `pixi run lint`; `pixi run typecheck`;
  `typecheck-studio`. Expected: all pass; the three new files 8 s or less in all, no test
  above 4 s; no process of the tests is alive after the run. The report gives the times.
  Commit.

### Task 19: The Zed extension, the settings of the project, the look in Zed

**Files:**
- Create: `editors/zed/extension.toml`, `editors/zed/Cargo.toml`, `editors/zed/src/lib.rs`;
  `.zed/settings.json`, `.zed/tasks.json`; `studio/server/tests/test_editor_link.py`
- Modify: `README.md` (the section "The editor link", next after "The studio"); `.gitignore`
  (`editors/zed/target/`, `editors/zed/extension.wasm`, `editors/zed/grammars/`)

**Interfaces:**
- Consumes: `hs lsp` and its options, the capabilities, `hs.openStudio`, `hs studio` on a
  server that runs (Task 18); the spike: `zed-extension/` (`extension.toml`, `Cargo.toml`,
  `src/lib.rs`), `.zed/settings.json`, the steps for the owner. Of `zed_extension_api`
  0.7.0, read in the spike: `Extension::language_server_command(&mut self,
  &LanguageServerId, &Worktree) -> Result<Command>`, `Command { command, args, env }`,
  `register_extension!`. From memory, not read in the spike:
  `settings::LspSettings::for_worktree`, its `binary` (`path`, `arguments`),
  `Worktree::which`, `Worktree::root_path`, `Worktree::shell_env`; the fields of a Zed task
  (https://zed.dev/docs/tasks). Read each in the source of the crate (docs.rs) and in the
  doc before step 2; a name that differs is used as it is there, and the report says so.
- Produces: the Zed lines of the names; the steps of the look.

The link design, decisions 2 and 7, the answers 2 and 3; rulings S59, S60.

- [ ] **Step 1: tests first** (`studio/server/tests/test_editor_link.py`: file reads only,
  under 0.1 s):
  - `extension.toml` (`tomllib`): the id `hydrosandbox`; one language server, `hs-lsp`, with
    `languages == ["Python"]` and `opt_in_languages == ["Python"]`; `Cargo.toml` asks
    `zed_extension_api` `"0.7.0"` and the crate type `cdylib`;
  - `.zed/settings.json` (`json.loads`: no comment in the file): `lsp["hs-lsp"]["binary"]`
    is `{"path": ".pixi/envs/studio/bin/hs", "arguments": ["lsp"]}`;
    `languages.Python.language_servers == ["...", "hs-lsp"]`; `document_symbols == "on"`;
  - `.zed/tasks.json`: one task, the label `hs: open the studio`, the command
    `.pixi/envs/studio/bin/hs`, the arguments `["studio", "$ZED_FILE"]`;
  - `src/lib.rs` holds the text `"hs-lsp"` and the text `"lsp"`;
  - the README section "The editor link" names `hs lsp`, `zed: install dev extension`,
    `editors/zed`, `wasm32-wasip2`, `"code_lens": "on"` and `hs: open the studio`.
- [ ] **Step 2: the files.** `extension.toml` and `Cargo.toml` from the spike, with the names
  of S59 (`repository`: the address of `git remote get-url origin`; with no remote, the line
  is left out and the report says so). `src/lib.rs`: one `language_server_command`. The
  command is `binary.path` of the settings of the worktree for `hs-lsp`; a path that is not
  absolute is joined to `worktree.root_path()`; with no path, `worktree.which("hs")`; with
  none, the error `hs is not on the PATH of this project: give lsp.hs-lsp.binary.path in
  .zed/settings.json`. The arguments are `binary.arguments`, else `["lsp"]`; the environment
  is `worktree.shell_env()`. The task of `.zed/tasks.json` runs from `$ZED_WORKTREE_ROOT`,
  shows no terminal when it ends well, and can run while another one runs.
- [ ] **Step 3: the README section "The editor link"**, in this order: what it is (the code
  stays in the editor; the studio is a window beside it; `hs lsp` shows what the studio
  server made); what shows in the editor (the error, the failed checks, the warnings and the
  hints on their lines; the rows of a thing at a hover; the outline; `Open the studio` above
  `def craft(`); the two ways (the cursor selects in the studio; a click in the studio shows
  the line; the switch `Editor`); the install in Zed (Rust one time by `rustup` and the
  target `wasm32-wasip2`; `zed: install dev extension` with the folder `editors/zed`; trust
  the project; `"code_lens": "on"` in the settings of the user; the settings and the task of
  `.zed/`; a key for the task in the keymap of the user); the options of `hs lsp`; the
  limits, one line each, with no ruling id: Zed only; one studio server for each craft file;
  the lines are those of the saved file, and after a change the link is silent until the
  save; the craft file must be open in the editor for the jump, and in a project whose
  settings name the server; with the tab of a source file active the cursor selects in the
  craft tab; the outline setting changes the outline of each Python file of the project; a
  studio server that the editor started ends 10 s after its last window and editor closed.
  No Python block (the README test runs each one).
- [ ] **Step 4: the build check** (S60). When `cargo` and the target `wasm32-wasip2` are on
  the machine: `cargo build --manifest-path editors/zed/Cargo.toml --target wasm32-wasip2
  --release --target-dir ~/claude-scratch/2026-12-05/stage5-task19/target` under the memory
  cap; expected: it ends with no error and no warning; `editors/zed/Cargo.lock` is committed.
  Else the first line of the report says `the extension is not built: no Rust on this
  machine`, and the controller runs this step after the owner installed Rust.
- [ ] **Step 5: run** `pixi run -e studio pytest -q studio/server/tests/test_editor_link.py`,
  `pixi run pytest -q tests/test_readme.py`, `pixi run lint`. Expected: all pass. Commit.
- [ ] **Step 6: the look of the owner in Zed** (the controller gives him these steps; the
  task is open until his answers). The controller makes the folder
  `~/claude-scratch/2026-12-05/stage5-task19/look/` with a copy of `small/` and with the two
  files of `.zed/`, in which the path of `hs` is the absolute path of the worktree.
  1. One time: Rust (`curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s --
     -y`, then `~/.cargo/bin/rustup target add wasm32-wasip2`); start Zed again from a new
     terminal, when no Claude session runs inside Zed. In `~/.config/zed/settings.json`:
     `"code_lens": "on"`.
  2. Palette: `zed: install dev extension`, the folder `editors/zed` of the worktree. Then
     `zed -n` on the look folder; trust the folder; open `small/small.py`.
  3. Line 28 (`stay = hs.Strut(`) has a warning; the list of problems (ctrl-shift-m) has it
     with the source `hs`, beside the items of basedpyright and ruff.
  4. The mouse on line 18: the block `foil wing` with its rows shows.
  5. Above line 12 (`def craft(`): `Open the studio`. A click opens the studio in the
     browser. The palette: `task: spawn`, `hs: open the studio` opens it too.
  6. The windows side by side. The cursor on line 20, then on line 28, one second each: the
     studio selects `wing`, then `stay`.
  7. A click on `pod` in the tree of the studio, then on the wing in the view: Zed shows
     line 30, then line 18. Does Zed take the keyboard from the studio? With the switch
     `Editor` off, a click moves nothing in Zed.
  8. Delete the last `)` of line 13 and save: an error on line 13, the warning goes, the
     studio has the band. Put it back and save: the error goes, the warning comes back.
  9. Type one character and do not save: the hover has no block of the studio, and a click
     in the studio does not move the editor. Undo.
  10. The outline panel of `small.py` has the things (`foil wing`, ...). In the worktree
      (`zed -n` on it, trust it), a file that is not a craft file
      (`src/hydrosandbox/errors.py`) has its outline as before, and `dev: open language
      server logs`, `hs lsp` shows no start of a studio server.
  11. He answers yes or no for each of 3 to 10, with what he saw in place of a "no".
  What an answer changes: no jump in 7: `takeFocus: true`, else the argument `--editor "zed
  -e"` in the settings (S58); a wrong outline in 10: the line `document_symbols` goes
  (S59). Each such change is one commit with its test, then the step of the look again.

### Task 14: The end-to-end tier and the gallery, inside the budgets

**Files:**
- Modify: `studio/web/playwright.server.config.ts`, `e2e/server.ts`, `e2e/skeleton.spec.ts`,
  `e2e/webgpu.server.spec.ts`, `e2e/replay.ts`, `e2e/view_helpers.ts`, each `e2e/*.spec.ts`
  of the replay tier, `e2e/pictures.spec.ts-snapshots/` (made again),
  `src/routes/gallery/+page.svelte`, `studio/web/scripts/pictures.mjs`
- Create: `studio/web/e2e/serve_copy.mjs`

**Interfaces:**
- Consumes: the records and `recorded` (Task 6); the server (Tasks 4 to 12, 17); the page
  with no code card and with the switch `Editor` (Task 17).
- Produces: `e2e/serve_copy.mjs <craft folder> <port>`: it copies the folder to
  `test-results/server-copy/` and starts `python -m hydrosandbox_studio` on the copy (the
  server tier never writes beside a file of the repository); the tiers inside their budgets.

Inventory 3.3, 3.4, 5.1; rulings S13, S32, S33.

- [ ] **Step 1: the server tier** (`skeleton.spec.ts`, the project `server` on the copy of
  `small/`, port 8791; four tests): the page shows the picture of a real server (the tree
  with four sections, a part drawn); a save of the copy with another mass shows the new mass;
  a move of the slider of `mass_kg` writes `small.params.json` in the copy and no other file;
  a save with an error shows the band with the number of its line, and the good text removes
  it (the page has no code card: S48). `webgpu.server.spec.ts` starts its server on a copy
  too.
- [ ] **Step 2: the replay tier.** Build one time. Run each spec file one time with
  `--reporter=list` and write its count and its time in the report. Then bring the tier to 60
  tests or fewer by the rule of S33, with these shares: `blocks` 4, `classes` 1, `cube` 5,
  `grid` 3, `pick` 4, `view` 5, `ribbon` 5, `shell` 7, `panel` 6, `panels` 3, `state` 6,
  `pictures` 5, `params` 1, `sources` 1 (no `code`: Task 17 deleted `code.spec.ts`; `state`
  has the test that came from it; `ribbon` has the steps of `select` and `reveal`). The
  report names each assertion that it deleted and the unit test that holds it. Make the
  seven pictures again (the header, the ribbon, the not-good list, the panel cards of mass,
  mesh and part, the tree card) and say what changed in each (the ribbon has the switch
  `Editor` in place of `Code`).
- [ ] **Step 3: the gallery** shows the blocks with the tree of the record `minipoc` and the
  new cards (Parameters, a source tab) in their states; it needs no server. It has no code
  card: its tool `Show text (F8)` and its list row `Show text` with the hint `F8` become the
  switch `Editor` and the row `Follow in the editor` with no key.
  `studio/web/scripts/pictures.mjs` loses each step that presses F8 or waits for the text
  card (its pictures of the text card go).
- [ ] **Step 4: run** each spec file that changed one time after the last change, and the two
  projects of the server tier one time. Give the sum: the build, the replay files, the server
  tier. Expected: all pass; the sum is under 300 s; the replay files under 240 s. A sum above
  the budget is in the first line of the report. `check`, `lint`. Commit.

### Task 15: The measure of the gate

**Files:**
- Modify: `scripts/measure_viewer.py`, `studio/web/scripts/measure_viewer.mjs`,
  `studio/web/src/routes/+page.svelte` (the hook `window.__studio.setParam`)

**Interfaces:** Consumes Task 7 (the rough script), `Session.setParam` (Task 10), `mesh_ms`
(Task 8). Produces the script of S14 and the numbers of the gate.

Design 8 (the times); rulings S8, S14.

- [ ] **Step 1: the script, final form.** (a) and (b) go through `window.__studio.setParam`
  (the message of the slider); (c) is the save of Task 7. It adds for each change the time to
  the mesh (`mesh_frame_ms`), the first picture of a cold server (from the start of the
  process to the first frame after `shape`), and, 5 s after the last `picture` `complete`, the
  lines of `nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader` for the pid
  of the server and of its worker (`pgrep -P`): none must be there. It writes
  `viewer_times.json` and prints one table: for each kind the 5 times, the median, the band
  and `pass` or `miss`.
- [ ] **Step 2: one run** on the final tree of the tasks (the page built; the GPU idle; no
  other heavy job; under the memory cap), `--out ~/claude-scratch/2026-12-05/stage5-task15/run`.
  Then one open of a copy of `vessels/kitefoil/` with `--kept` on an empty scratch folder, and
  a second open on the same folder: the time to the first picture of each (reported only).
- [ ] **Step 3: the report.** The table, the split of each kind, the GPU lines. A median
  above 0.5 s, or a GPU line of the server or of the worker, is a failed gate: say it in the
  first line and stop. Change no code, no band and no craft. `pixi run lint`, `pixi run
  typecheck`, `check`, `lint`. Commit the script.

### Task 16: Close (the controller)

- [ ] **Step 1: the whole tiers, one time each on the final tree**, each under the memory cap,
  with its time against its budget: `pixi run -e studio test-studio` (60 s), `pixi run -e
  studio test-page` (10 s), `pixi run -e studio e2e-page` (5 minutes), `pixi run test-all`.
  `test-reference` and `test-oracle-runs` run only when `git diff --stat b6a5a97 --
  src/hydrosandbox/solver src/hydrosandbox/sim src/hydrosandbox/mesh src/hydrosandbox/case`
  is not empty. The recorder with `--check` for both crafts. The build check of the Zed
  extension (Task 19, step 4) one time when Rust is on the machine; else the close says that
  it did not run. `test-studio` holds the tests of Tasks 17 and 18 (about 10 s more): a time
  above 60 s is in the first line of the close, with the times of the ten longest tests.
- [ ] **Step 2: the record of stage 3** (`src/`, `scripts/` and `tests/baseline/crafts.py`
  changed): `pixi run python -m scripts.report_stage3 <a new store folder with a copy of the
  drag_table folder of the store of the run at 24a79f7> --fresh --against <the report_cache.json
  of that run>` (the ledger of stage 4, `.superpowers/sdd/2026-12-04-craft-python-stage4/
  progress.md`, gives the folders). Every number must be equal by bits; else stop and report.
- [ ] **Step 3: N1.** The test counts of the README are those of the final tree (`test`,
  `test-all`, all; the studio tiers with their times).
- [ ] **Step 4: the final review** by two reviewers: (1) the design and the surface (section 8
  line by line against the page and the server, with the code card of section 8 replaced by
  the link design: its decisions 1 to 7 against the page, the server, `hs lsp` and
  `editors/zed`; the names block; the rulings S1 to S60); (2) the gate and the tests (the
  measure of Task 15, the five lines of Review Focus and the five of the editor link, the
  budgets, the records). One fix wave, then a scoped re-review.
- [ ] **Step 5: the block "Results of stage 5"** in the design: what exists; the gate (each
  kind, its 5 times, the median, the split); the tiers and their times; the measures; the
  rulings; what is open for Denis. The link design gets its own block "Results": what
  exists, the answers of the owner at his look in Zed (Task 19, step 6), what changed after
  them, and the limits.

## Where the design and the carry-over go

Design 8 (inventory 1.1): each line has a task but one: the files of the folder that the
craft file imports, in the code card and in the watch (S4). The code card of design 8 is
built in Task 9 and deleted in Task 17: the link design replaces it (the code stays in the
editor; Tasks 17 to 19; its decisions and the answers of Denis have their tasks in "Where the
link design goes"). Carry-over (inventory 1.6): C1 to
C6, C8 to C16, C18, C19 and C21 to C24 have a task. Not in this stage: C7 (no command writes a
saved project), C17 (four items of the core; the viewer trusts no line inside a warning,
S16), C20 (at the merge), C25 and the store default of C26 (the owner), the memory bound of
the `"lattice"` mode of C26 (design 8 does not read it).

## What the plan does not do, and what waits for Denis

Sharpened against the controller's first wording:

- S8: the child reads the platform text only, and the status runs in the worker with a new
  keyword of `hs.status`. The first wording ran the whole status in a child: that child would
  run the craft file a second time outside the memory limit of the worker (a CUDA start under
  `RLIMIT_AS` of 8 GB is not known to work; not checked by a run) and would make a second mesh.
- S10: each parameter has a slider: `p.number` asks for `low` and `high`.
- S12: the page deletions come one task before the page moves to protocol 5.

Left to him: a craft file that imports a file of its folder (S4); a file that the craft file
reads by another call is not watched (S22); one disk default for `--kept` of the CLI and of
the studio; a job that runs holds a change back (S19: a second worker for the jobs is the
other choice); no distance from a part to a reference (S31); no set is made, renamed or
deleted in the page (S10); the items of S18.

Of the editor link, left to him: each pick shows its line, with one switch to stop it (S50:
a tool is the other choice); the page does not show whether an editor is attached (S50); the
link is silent while the text has changes that are not saved (S51); a studio server that the
editor started lives 10 s after its last client, and it has no store folder but by `hs lsp
--kept` (S54); the jump does not take the keyboard (S58: his look decides); the outline
setting changes each Python file of the project (S59); the craft file must be open in the
editor, in a project whose settings name the server (S58, S59); no error line and no
parameter line of the page shows its line in the editor (only a thing does); VS Code (the
link design, answer 4).

