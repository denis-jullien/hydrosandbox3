# Studio Piece Tabs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio page gets tabs: one for the craft and one for each piece that the person
opens, where a piece shows as its file writes it (its names, its numbers in its own axes, one
copy, its files).

**Architecture:** The core keeps where it placed each piece and gives the scene of a piece
from the scene of the built craft: the copy as written, each place minus the offset, the
written names (one build, no second truth). The server sends each piece with the craft
(protocol 4): its tree, its things and the small numbers of its scene; the page draws the
arrays of the copy as written in a group that it moves by minus the offset. The page state
that is one for the page today becomes one object for each tab.

**Tech Stack:** Python (core `src/hydrosandbox/`, server `studio/server/hydrosandbox_studio/`),
Svelte 5 + TypeScript + three.js 0.187.0 (page `studio/web/`), `runed` 0.35.1
(`PersistedState`), pytest, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-studio-piece-tabs-design.md` (the binding
authority). It stands on the page design
`docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md` and on the guide
`docs/write-a-craft.md` (section 6, "A piece and the mirror").

**Order of work:** Task 1 to Task 8, in this order.

## Global Constraints

- Branch `studio-piece-tabs`. One writer at a time in the checkout. Commit after each task:
  one line, a short subject plus the facts and numbers that matter, no co-author line. Stage
  files by path, never `git add -A` or `-a`. Never stage `.trail/` or `.superpowers/`. Never
  run `trail`.
- **Few test runs (Denis, 2026-11-30).** A task runs only the test files that cover its
  change: the unit test files it changed, the end-to-end tests it changed or added by their
  titles (`npx playwright test e2e/<file> -g "<title>"` after one build), `check` and `lint`
  of the page, the focused pytest files of a core or a server task. No task runs
  `pixi run -e studio e2e-page`, the whole `e2e` tier, the whole `test-studio` or
  `pixi run pytest -q` with no path. A fix round runs only the files that cover the fix. A
  reviewer runs nothing. The whole tiers run one time, on the final tree (Task 8).
- A studio server of the user may run from this checkout and serve `studio/web/build`: build
  a trial page (a mutation, a comparison) in a copy outside the checkout; leave only a
  working page in `studio/web/build`. Never end a server that you did not start.
- A change deletes the old surface and moves its callers in the same commit. No shim.
- **No new physics, no second build.** A number of a piece tab is the number of the built
  craft, moved: a place minus the offset of the piece; a direction with no change. The core
  does this, not the server and not the page. The page may place a drawing with numbers that
  the server sent (a translation of a group).
- The page has no copy of a table or a rule of the server or of the core (which thing
  belongs to a piece, which values a piece reads, how a name gets its side). The server has
  no copy of a rule of the core.
- Body axes: +x forward, +y starboard, +z down. The axes of a piece are parallel to the body
  axes, from the origin of the piece. Joint angles are zero in this slice.
- The stage is the one owner of the camera; `shownOf` (`view/show.ts`) is the one rule of
  what is drawn and what can be picked; the page draws on demand.
- State: plain values in Svelte 5 rune classes, one object for each tab; `runed` 0.35.1 as a
  direct dependency at that exact version for `PersistedState`. No other state library.
- No control that does nothing. Text is 13 px or more with a contrast of 4.5:1. A colour is
  never the only signal. Each colour is a token of `theme.css`. Each kit component is used
  only through `studio/web/src/lib/blocks/`. Each npm version is exact. The page loads
  nothing from the network at run time. A class of ours must not have the name of a Tailwind
  utility.
- Imports in the page are `#lib/...` with the `.ts` ending. No scipy import anywhere. No
  bare `python`: `pixi run ...` for the core, `pixi run -e studio ...` for the server and the
  page tasks, `npm --prefix studio/web run <script>` for the page. In zsh, quote a glob.
- Comments, messages and documents: short sentences in Simplified Technical English.
- Memory: run each job under a cap:
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job
  at a time; one browser at a time (one shared GPU). End a process by its exact pid; never
  `pkill -f`. No `git stash`.
- Scratch files, logs and pictures: `~/claude-scratch/2026-11-30/studio-piece-tabs/`. Not
  `/tmp`.
- Check a geometry or a size rule with numbers before you write code for it. If a number of
  this plan cannot hold, stop and report it with your working.
- Gate of a task: **logic** (a test first, then a spec review and a quality review) or
  **look** (the controller judges pictures, and a task review reads the code).
- Not in this slice: the edit of the text (slice 3); the poses of the joints (slice 5); a
  piece opened with no craft; a tab for a part of the top file; a split view; the list of
  the other crafts that use a piece file.

## Review Focus

1. A craft with no piece (the reference boat, a craft with all parts in its top file):
   `pieces` is empty, no tool `Open in tab`, one tab, the page as before. Tests in Tasks 3
   and 5.
2. A craft that does not build, and a text with an error after a good picture: a piece tab
   keeps its tree from the text; the view says that it needs a craft that builds, or keeps
   the last good picture with the mark `old`. Tests in Tasks 3 and 6.
3. A piece on a frame of another mirrored piece (`frame: rake_stbd`), a piece with no mirror,
   a piece whose file includes another file (`aft_mass.yaml`): the offset, the copy as
   written and the names are right. Tests in Task 2.
4. A tab whose piece went (the `use` entry was deleted, another craft was opened): the tab
   closes, the page says so one time, the other tabs keep their state. Tests in Tasks 4
   and 5.
5. Two tabs: a selection, a camera, a layer switch and a tree filter in one tab do not
   change the other; a new picture from the server keeps each tab's selection that still
   exists. Tests in Task 4.

---

### Task 1: The view test file in parts, and the guard of the round fade

Gate: logic. (Carried from the view tools: its results, ruling V20.)

**Files:**
- Create: `studio/web/e2e/cube.spec.ts`, `studio/web/e2e/grid.spec.ts`,
  `studio/web/e2e/view_helpers.ts` (the helpers that two files use)
- Modify: `studio/web/e2e/view.spec.ts` (the tests of the cube, the triad and the grid move
  out; the rest stays)
- Test: the three spec files

**Interfaces:**
- Produces: `e2e/cube.spec.ts` (the view cube, the triad, the fit area, F9, the label that
  keeps off the cube), `e2e/grid.spec.ts` (the grid, the axis lines, the fades, the foot
  line), `e2e/view.spec.ts` (the camera, the layers, the marks, the pick of the view); no
  file over about 900 lines.

- [ ] **Step 1: Move the tests, with no change of a test body.** The count of tests of the
  three files is the count of `view.spec.ts` today (27). List the titles before and after;
  they are the same set.

- [ ] **Step 2: Add the guard.** In "the fade is round" (`grid.spec.ts`), read a second far
  crossing and compare it with the diagonal one. Both are crossings of two lines of the same
  weight (two heavy lines, or two thin ones), at the same distance from the origin within
  one step, between 4 and 5 sizes of the craft, in the Top view with the target at the
  origin (the two places then have the same angle of sight, so the fade by the angle is the
  same for both). One is on the diagonal (k, k); the other is far from the diagonal (for
  example 20 to 30 degrees from an axis). With the round fade the two sums over a 5 x 5
  square are about equal. With the square fade the diagonal one is much stronger. Work the
  two expected ratios (diagonal over the other) from `gridFade` and from the square metric
  for the two places that you choose, state them, and put the upper bound half way between
  them; choose places for which the two ratios differ by a factor of 1.4 or more. Keep a
  lower bound too (the ratio is not under 0.7).

- [ ] **Step 3: Prove the guard.** Build a copy of the page outside the checkout with the
  square distance in the material (`max(abs(x), abs(y))` in `view/lines.ts`, where the
  material works out the distance); run "the fade is round" on it by its title: it must
  fail. Keep the red output; delete the copy.

- [ ] **Step 4: Run** the three spec files one time (this task moves each test of them),
  `check` and `lint`. Expected: 27 tests pass.

- [ ] **Step 5: Commit.**

### Task 2: The core keeps the placement and gives the scene of a piece

Gate: logic.

**Files:**
- Modify: `src/hydrosandbox/craft/build.py` (`Craft` gets `placements`),
  `src/hydrosandbox/craft/place.py` or `result.py` (the record), `src/hydrosandbox/craft/__init__.py`,
  `src/hydrosandbox/export/scene.py` (`piece_scene`), `src/hydrosandbox/export/__init__.py`,
  `docs/interface.md`
- Test: `tests/craft/test_placements.py` (new), `tests/export/test_scene.py`,
  `tests/craft/test_piece_values.py` (new)

**Interfaces:**
- Produces:
  - `hs.craft.Placement` (frozen): `use: str`, `file: Path`, `offset_m: tuple[float, float,
    float]` (the place of the origin of the piece in body axes, zero joint angles),
    `frame: str` (the final name of the frame that carries the copy as written), `mirror:
    bool`, `copies: tuple[str, ...]` (`("stbd", "port")` or `()` with no mirror),
    `written: Mapping[str, tuple[str, ...]]` (for each written name of a thing of the piece,
    its final names in the order of `copies`; one name with no mirror).
  - `Craft.placements: Mapping[str, Placement]`, in the order of `use`; empty for a craft
    with no piece. Read only.
  - `hs.craft.piece_values(craft: Craft, use: str) -> tuple[str, ...]`: the names of the
    values of the piece: each value that the piece writes, and each value of the merged map
    that the piece reads (through the formulas of its keys and of its tables, and through
    other values), in the order of the merged values; a value that only the `use` entry
    reads is not in it.
  - `hs.export.PieceScene` (frozen; ruling P7: not a `Scene`, which needs a body, a vessel
    and a layout that a piece does not have): `use`, `offset_m`, `frame`, `parts:
    tuple[PartScene, ...]`, `frames: tuple[FrameScene, ...]`, `point_masses`, `radars`,
    `propellers` (the records of the craft scene, each place moved by minus `offset_m`, each
    direction with no change, each name the written name, the signals too: `rake.angle`, not
    `rake_stbd.angle`), and `final: Mapping[str, str]` (for each written name of a part or a
    frame, the final name of the copy as written).
  - `hs.craft.piece_scene(scene: Scene, craft: Craft, use: str) -> PieceScene` (ruling P9: in
    the package that has its data; `PieceScene` stays in `hs.export`): the things
    of `scene` whose maker (`Made`) has this `piece` and the copy as written (`stbd`, or the
    one copy). The root frame of the result is `body` at the origin of the piece. The body of
    the craft and the mass totals are not in it; `pose` and `mass_totals` do not take it.

- [ ] **Step 1: Write the failing tests** on `tests/craft/data/guide/cat.yaml` and
  `cat_mass.yaml`:
  - `placements["aft"]`: `offset_m` is (`x_rudder_m`, `y_rudder_m`, `z_rudder_m`) of the
    craft's values (-0.765, the value of `beam_m / 2 - 0.088459`, 0.069), `mirror` true,
    `copies` `("stbd", "port")`, `frame` `body`, `written["rudder"]` is `("rudder_stbd",
    "rudder_port")`; `file` is `aft.yaml` for `cat.yaml` and `aft_mass.yaml` for
    `cat_mass.yaml`;
  - `placements` of the reference boat (`vessels/reference/...`, or a craft with no `use`)
    is empty;
  - a small craft made in the test folder with a piece with no mirror, and one with a piece
    on `frame: rake_stbd` of another mirrored piece: `copies`, `frame`, `written` (Review
    Focus 3);
  - `piece_scene(scene, craft, "aft")`: the names of its parts are `rudder` and `elevator`;
    each loft point of `rudder` is the point of `rudder_stbd` of the craft scene minus the
    offset, within 1e-12; the pivot of `yaw` is the point that `aft.yaml` writes
    (`rudder.first.qc`, computed in the axes of the piece); the pivot of `rake` is the pivot
    of `yaw` plus (0, 0, 0.05); each axis is the axis of the `_stbd` frame; a signal is
    `rake.angle`; no part of another piece and no port copy is in it; for `cat_mass.yaml` the
    point mass `rudder_mass` is in it at the place of `rudder_mass_stbd` minus the offset;
  - `piece_values(craft, "aft")` is `()` (`aft.yaml` and its tables read no value and write
    none: `x_rudder_m`, `y_rudder_m`, `z_rudder_m` are read by `use.aft.at_m` only);
    `piece_values(craft, "front_strut")` is `("z_foil_m",)` (a cell of its table reads it);
    in a small craft of the test folder: a value that the piece writes and nothing reads is
    in the list, a value read through another value is in it, and a value that the top file
    replaces is in it one time.

- [ ] **Step 2: Run them.** `pixi run pytest -q tests/craft/test_placements.py
  tests/craft/test_piece_values.py tests/export/test_scene.py`. Expected: FAIL (no
  `placements`, no `piece_scene`, no `piece_values`).

- [ ] **Step 3: Keep the placement in the build.** The offset is the one that the build
  already works out for each `use` entry (today private: `_Build.offsets`). `Placement` is
  made from it and from the copies. No change of how a piece is placed.

- [ ] **Step 4: Write `piece_scene` and `piece_values`.** `piece_scene` reads `Craft.names`
  and `Craft.frame_names` for the maker of each final name. `piece_values` walks the formulas
  with the functions of `craft/formula.py` that exist (`names_of`); it adds no second parser.

- [ ] **Step 5: Document** the three names in `docs/interface.md`.

- [ ] **Step 6: Run** the three test files and `tests/test_import_boundary.py`,
  `tests/test_readme.py`. Expected: PASS.

- [ ] **Step 7: Commit.**

### Task 3: The server sends each piece (protocol 4)

Gate: logic.

**Files:**
- Create: `studio/server/hydrosandbox_studio/pieces.py`
- Modify: `studio/server/hydrosandbox_studio/messages.py`, `scene.py`, `tree.py`,
  `craft.py`, `picture.py`, `protocol.py` (`PROTOCOL = 4`),
  `studio/web/src/lib/link/protocol.ts` (the types and the number),
  `scripts/record_studio_session.py` if the record needs it, the records
  `studio/web/src/lib/testing/*/` (made again)
- Test: `studio/server/tests/test_pieces.py` (new), `test_messages.py`, `test_app.py`

**Interfaces:**
- Consumes: `Craft.placements`, `piece_values`, `piece_scene` (Task 2).
- Produces, in the `craft` message: `pieces: Piece[]` in the order of `use`, each:
  - `use`, `file`, `files` (the paths of the session files of the piece: its YAML file, the
    files that it includes, its tables, its source files; the piece file first);
  - `placement`: the keys of the `use` entry (`file`, `at_m`, `frame`, `mirror`), each with
    its text, its result, and the file and line that hold it; `offset_m`; `copies`; `frame`;
  - `tree`: the nodes of the tab (design 6.2): sections `SOURCES` and `PIECE <use>`, groups
    `Placement`, `Values`, `Parts`, `Joints`, `Servos`, `Propulsion`, `Mass`, `Sensors`,
    `Mesh`; a group with nothing in it is not sent, except `Placement`; the node ids are in
    the same form as those of the craft tree, under the prefix `piece/<use>/`;
  - `things`: by written name, each with `kind`, `file`, `key`, `keys` (as written), `names`
    (its final names in the order of the copies), and for a value: `text`, `result`, `file`,
    `replaces` (the text of the piece when the top file replaces it, else null);
  - `marks`: for each node that the craft tree marks, the mark of the copy as written and
    `worse` (the copy and the mark, when another copy has a worse state, else null).
  With a craft that does not build, `tree` and `things` come from the text, with no number.
- Produces, in the `scene` message: `pieces: { [use]: PieceScene }`, each: `offset_m`,
  `frames`, `point_masses`, `radars`, `propellers` (the form of the craft scene, in the axes
  of the piece, written names), and `parts`: for each written part name, the final name of
  the part of the craft that has its arrays.
- With a text error after a good picture, `pieces` of the kept scene stay with the kept
  scene (the `old` mark of the craft message covers them).

- [ ] **Step 1: Write the failing tests** (`test_pieces.py`, `test_messages.py`,
  `test_app.py`):
  - `cat_mass`: two pieces, `front_strut` and `aft`, in this order; `aft.file` is
    `aft_mass.yaml` and `aft.files` starts with it and holds `aft.yaml` and the two station
    tables; the tree of `aft` has `Placement`, `Parts` (rudder, elevator),
    `Joints` (yaw, rake), `Servos`, `Mass` (`rudder_mass`), `Mesh`, and no `References`, no
    `Sensors`, no `Propulsion`; `things["rudder"].names` is `["rudder_stbd",
    "rudder_port"]`; `placement.at_m` gives the text `[x_rudder_m, y_rudder_m, z_rudder_m]`
    with the file `cat.yaml` and its line, and `placement.file` gives `aft_mass.yaml` with
    the file `cat_mass.yaml`;
  - the scene message: `pieces.aft.parts.rudder` is `rudder_stbd`; `pieces.aft.frames` has
    `yaw` and `rake` with the pivots of Task 2; `pieces.aft.point_masses[0].name` is
    `rudder_mass`;
  - a craft with no piece: `pieces` is `[]` and `{}` (Review Focus 1);
  - the record `mistake_key` (a craft that does not build): each piece has its tree from the
    text and no number (Review Focus 2);
  - the tree of `front_strut` has `Values` with the row `z_foil_m` (the file `cat.yaml`,
    `replaces` null); the tree of `aft` has no `Values` (it reads no value);
  - a `Values` row of a value that the top file replaces has `replaces` (the small craft of
    `tests/piece_craft.py`);
  - the server refuses a page of protocol 3 with both numbers.

- [ ] **Step 2: Run them.** `pixi run -e studio pytest -q studio/server/tests/test_pieces.py
  studio/server/tests/test_messages.py studio/server/tests/test_app.py` (use the task of
  `pixi.toml` that runs the server tests with a path, or the form that the neighbours use).
  Expected: FAIL.

- [ ] **Step 3: Write `pieces.py`** and wire it. It reads the core (`placements`,
  `piece_scene`, `piece_values`, `Craft.names`); it holds no rule of its own for what belongs
  to a piece. The tree of a piece is made by the functions of `tree.py` that make the craft
  groups, given the things of the piece.

- [ ] **Step 4: Protocol 4** in `protocol.py` and `protocol.ts`; make the records again with
  `scripts/record_studio_session.py`; the test that compares the records with the server
  passes.

- [ ] **Step 5: Run** the three server test files, the server test of the records,
  `pixi run -e studio typecheck-studio`, `lint-studio`, and for the page
  `npm --prefix studio/web test -- session protocol` and `run check` (the page must still
  read the messages: the new fields are not used yet). Expected: PASS.

- [ ] **Step 6: Commit.**

### Task 4: The state of the page is one object for each tab

Gate: logic. No change of what a person sees.

**Files:**
- Create: `studio/web/src/lib/state/tabs.svelte.ts`, `studio/web/src/lib/state/tabs.svelte.test.ts`
- Modify: `studio/web/package.json` (`runed` 0.35.1), `routes/+page.svelte`,
  `panels/Workbench.svelte`, each panel and each view module that reads the selection, the
  layers, the isolation, the open rows of the tree, the tree filter, the open file and the
  cursor of the text card, or the camera of the page
- Test: `state/tabs.svelte.test.ts`, the unit tests of the modules that change

**Interfaces:**
- Produces:
  - `class TabState`: `id` (`"craft"` or `"piece:<use>"`), `use: string | null`,
    `selection: Selection`, `layers: Layers`, `treeOpen: TreeOpen`, `filter: string`,
    `text: TextFocus` with the open file and the place of each file, `view: ViewState |
    null` (the camera when the tab was left; null before its first view).
  - `class Tabs`: `list: TabState[]` (the craft tab first), `active: TabState`,
    `open(use)`, `close(id)`, `go(id)`, `keepPieces(uses: Iterable<string>)` (closes each
    tab whose piece is not in `uses`, and gives the names of the closed ones).
  - The list of open tabs and the active one are kept with `PersistedState` under one key
    for each top file path (`studio.tabs.<folder>/<top>`); a stored tab whose piece is not
    in the craft is dropped.
  - Each consumer reads `tabs.active.<part>`; no module keeps a second selection or a second
    set of layers.

- [ ] **Step 1: Write the failing unit tests** (`tabs.svelte.test.ts`): a new `Tabs` has one
  tab `craft`; `open("aft")` adds `piece:aft` and makes it active; a second `open("aft")`
  goes to the same tab; a selection, a layer switch, a filter and an open row in one tab do
  not change the other (Review Focus 5); `go` keeps the view of the tab that it leaves and
  gives back the view of the tab that it enters; `close` of the active tab goes to the craft
  tab; `close("craft")` does nothing; `keepPieces(["front_strut"])` closes `piece:aft`, gives
  `["aft"]`, and keeps the state of the other tabs (Review Focus 4); the stored list comes
  back after a new `Tabs` with the same key, and a stored piece that the craft does not have
  is dropped.

- [ ] **Step 2: Run them.** Expected: FAIL (no module).

- [ ] **Step 3: Write `tabs.svelte.ts`; move each consumer to `tabs.active`.** The page has
  one tab in this task: each test that exists passes with no change of its body. On a change
  of the active tab the stage gets the view of the new tab (or its first fit).

- [ ] **Step 4: Run** `npm --prefix studio/web test` (the whole unit run: this task touches
  many modules, and it takes seconds), `check`, `lint`, and by title the end-to-end tests of
  the selection, the layers, the tree filter and the text card (list the titles in the
  report). Expected: PASS, with no change of a test body.

- [ ] **Step 5: Commit.**

### Task 5: The tabs in the header, and the tree, the panel and the text of a piece tab

Gate: logic.

**Files:**
- Create: `studio/web/src/lib/panels/TabStrip.svelte`, `panels/tabs.ts` (pure rules),
  `panels/tabs.test.ts`, `panels/PanelPlacement.svelte`, `studio/web/e2e/tabs.spec.ts`
- Modify: `panels/Header.svelte`, `panels/Workbench.svelte`, `panels/TreeCard.svelte`,
  `panels/tree.ts`, `panels/PanelCard.svelte`, `panels/PanelThing.svelte`,
  `panels/PanelTable.svelte`, `panels/PanelMass.svelte`, `panels/ribbon.ts`,
  `panels/Ribbon.svelte`, `panels/find.ts`, `panels/FootLine.svelte`, `panels/shell.ts`,
  `panels/TextCard.svelte`, `text/shown.ts`, `routes/+page.svelte`
- Test: `panels/tabs.test.ts`, the unit tests of the modules that change, `e2e/tabs.spec.ts`

**Interfaces:**
- Consumes: `Tabs`, `TabState` (Task 4); `craft.pieces` (Task 3).
- Produces:
  - `pieceOf(craft, selection): string | null` (the `use` of the piece of the selected piece
    row or thing of a piece; the server's `piece` of the thing, not a rule of the page);
    `writtenOf(piece, finalName): string | null`; `finalOf(piece, written): string`
    (the copy as written).
  - The tab strip in the header, at the place of the name of the craft: the first tab has
    the name of the craft and no close button; each other tab has its `use` name and a close
    button with a label; the active tab is marked by more than a colour; the strip scrolls
    when it is wider than its room, and the active tab stays in sight.
  - The tools: `Open in tab` (craft tab; a piece row or a thing of a piece is selected) and
    `Show in craft` (piece tab; a thing is selected). A double click on a piece row opens the
    tab. The button `+` at the end of the tab strip (its name for a screen reader: `Open a
    piece in a tab`) opens a list of each piece of the craft; a choice opens its tab or goes
    to it. With no piece in the craft there is no `+`. Quick find has `Open <use> in a tab`
    for each piece. `Isolate` is not in a piece tab.
  - In a piece tab the tree, the panel, the crumb, the ribbon, the foot line and the text
    card read `craft.pieces[use]` in the form that the craft gives them: the names are the
    written names; the card of a thing has the group `In the craft` with its final names as
    links to the craft tab; `Placement` has its own card; `Values` gives the value in
    effect, its file, and `replaces`; `Mass` has no totals and says that the totals are in
    the craft tab; a mark with `worse` says which copy, with a link; the text card has the
    files of the piece only; a link to a place in the top file goes to the craft tab and
    opens the text card there; the foot line says `piece <use>, as written`.
  - A tab whose piece went closes, and the foot line says `the piece '<use>' is no longer in
    the craft` one time.

- [ ] **Step 1: Write the failing tests:**
  - unit (`tabs.test.ts`): `pieceOf` for a piece row, a port copy thing, a part of the top
    file (null), a group (null); `writtenOf` and `finalOf` on the record
    `cat_mass`;
  - end-to-end (`e2e/tabs.spec.ts`, the record `cat_mass`): one tab at the start; select
    `rudder_port`, `Open in tab`: a tab `aft`, the tree has `PIECE aft` with `rudder`
    selected, the card title is `rudder`, the group `In the craft` has `rudder_stbd` and
    `rudder_port`; a click on `rudder_port` there goes to the craft tab with `rudder_port`
    selected; `Show in craft` selects `rudder_stbd`; the button `+` lists `front_strut` and
    `aft`, and a choice of `aft` goes to the tab `aft`; the text card of the tab has
    the tabs `aft_mass.yaml`, `aft.yaml` and the two tables and no `cat.yaml`; a selection
    in the tab `aft` does not change the selection of the craft tab; a reload keeps the two
    tabs and the active one; the close button closes the tab; on the record `cat` with no
    stored tab there is one tab; on a craft with no piece (make the record in the test from
    `cat` with `pieces: []`, or use a record that has none) the tool `Open in tab` is not in
    the ribbon (Review Focus 1); at 1280 x 800 with three tabs the header keeps Quick find
    and the state chip in the window.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Build it.** The same components show the craft and a piece: a piece gives
  them its tree, its things and its marks in the form of the craft. A component gets no
  second code path for "is this a piece" beyond what the design names (the group `In the
  craft`, `Placement`, the totals line of `Mass`, the tools).

- [ ] **Step 4: Run** the unit files that changed, `check`, `lint`, `e2e/tabs.spec.ts`, and
  by title the end-to-end tests of the tree, the panel, the ribbon and the text card that
  this task's files touch (list the titles). Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 6: The view of a piece tab

Gate: logic.

**Files:**
- Modify: `studio/web/src/lib/view/drawing.ts`, `view/show.ts`, `view/sets.ts`,
  `view/parts.ts`, `view/marks.ts`, `view/mass_marks.ts`, `view/grid.ts`, `view/axes.ts`
  (the hover text), `view/pick.ts`, `view/boxes.ts`, `routes/+page.svelte`,
  `studio/web/src/lib/testing/drawn.ts`
- Test: `view/show.test.ts`, `view/pick.test.ts`, `view/boxes.test.ts`,
  `studio/web/e2e/tabs.spec.ts`

**Interfaces:**
- Consumes: `scene.pieces[use]` (Task 3), `TabState` (Task 4), the tab of Task 5.
- Produces:
  - In a piece tab the drawing shows only the parts of `scene.pieces[use].parts` (the arrays
    of the copy as written) and the marks of the piece (its frames, pivots, hinge lines,
    point masses, radars, propellers), under one group that is moved by minus `offset_m`;
    the grid and the axis lines are at the origin of the piece; a reference is a layer of
    the tab, drawn in the same moved group, off at the start in a piece tab.
  - `shownOf` gets the scene of the tab; it stays the one rule. A pick gives the written
    name. Fit fits what the tab shows. The mass marks of the craft (the disc of the total,
    the rings) are not in a piece tab; the balls of its point masses are.
  - The hover text of the cube area in a piece tab: `Axes of the piece: x forward, y
    starboard, z down, from the origin of the piece`.
  - With no scene (the craft does not build): the view of a piece tab shows the line `The
    view of a piece needs a craft that builds.`; with an old picture, the mark `old` of the
    header covers the tab.

- [ ] **Step 1: Write the failing tests:**
  - unit: `shownOf` for the tab `aft` of `cat_mass` gives the parts `rudder` and `elevator`
    and no other; the pick of a point of the rudder gives `rudder`; the box that Fit uses is
    the box of the two parts minus the offset;
  - end-to-end (`tabs.spec.ts`, `cat_mass`): in the tab `aft` the drawn parts hook gives
    `rudder_stbd` and `elevator_stbd` (the arrays in use) and the page shows the names
    `rudder` and `elevator`; the screen place of the origin of the piece (the hook
    `toScreen` of the point (0, 0, 0) of the tab) is where the three axis lines start; a
    click on the rudder selects `rudder`; the foot line gives the grid step of the piece;
    the hover text is the text above; a change to the craft tab and back keeps the camera
    of each; on `mistake_key` the tab shows its tree and the line of the view (Review
    Focus 2); the page draws no frame 2 s after a change of tab.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Build it.** The move of the group is the one place where the offset is
  used in the page. No array is copied or changed.

- [ ] **Step 4: Run** the unit files that changed, `check`, `lint`, `e2e/tabs.spec.ts`, and
  by title the end-to-end tests of the view and of the pick that this task's files touch
  (list the titles). Expected: PASS.

- [ ] **Step 5: Commit.**

### Task 7: The look of the tabs and of a piece tab

Gate: look.

**Files:**
- Modify: `panels/TabStrip.svelte`, `panels/Header.svelte`, `panels/PanelPlacement.svelte`,
  `theme.css`, `theme.test.ts`, `studio/web/scripts/pictures.mjs` (pictures 15 and 16),
  `studio/web/e2e/pictures.spec.ts` and its accepted pictures where a picture changes

**Interfaces:**
- Produces: the standard pictures in `~/claude-scratch/2026-11-30/studio-piece-tabs/final/`:
  the set that exists, and `15-piece-tab.png` (the tab `aft` of the sample catamaran with
  `rudder` selected), `16-placement.png` (the card `Placement`).

- [ ] **Step 1: The "before" pictures** of the tree of Task 6.

- [ ] **Step 2: The tab strip.** It reads as tabs of the page (the active one joined to the
  ribbon under it), in the tokens of the page, with a close button that has a name for a
  screen reader. At 1280 x 800 with three tabs and a crumb of four steps: measure the widths;
  the crumb gets shorter before a tab is cut; Quick find and the state chip stay.

- [ ] **Step 3: The piece tab.** A person must see at once that the tab is a piece and not
  the craft: the section head `PIECE aft`, the foot line, the hover text. The card
  `Placement` reads as the other cards.

- [ ] **Step 4: The pictures;** look at each. Run `check`, `lint`, the picture tests by
  title, and `e2e/tabs.spec.ts`. Update an accepted picture only after a look at its
  difference.

- [ ] **Step 5: Commit.**

### Task 8: The times, the whole tiers one time, the documents

Gate: logic.

**Files:**
- Modify: `docs/write-a-craft.md` (section 14: the tabs; section 6: one sentence that a
  piece has a tab in the page), `README.md` if a sentence changes,
  `docs/superpowers/specs/2026-11-30-studio-piece-tabs-design.md` (a block "Results"), the
  page design (sections 6, 8, 9, 16: one sentence each that points to this design),
  the measure scripts if a new measure needs them
- Test: `tests/test_guide.py`, `tests/test_readme.py`

- [ ] **Step 1: Measure the times,** one run, interleaved with the page of `main` (as the
  view tools did: its results, item 3), the MiniPOC, WebGL2 on the GPU: open with results
  kept, an orbit step, a pick; new: a change of tab to its first frame (the craft tab to a
  piece tab and back), and the size of the `craft` and `scene` messages against `main`. A
  time more than 10 % slower is reported with the cause that is shown, or "not shown". The
  target of a change of tab is under 100 ms on the MiniPOC; a miss is reported, not tuned.

- [ ] **Step 2: Run the whole tiers one time each** (the only whole runs of this slice),
  under the cap, one at a time, with logs in the scratch folder: `pixi run pytest -q` (the
  core changed), `pixi run -e studio test-studio`, `typecheck-studio`, `lint-studio`,
  `npm --prefix studio/web test`, `run check`, `run lint`, `pixi run -e studio e2e-page`.

- [ ] **Step 3: Write the guide.** Each sentence true on the head; a word of the page in the
  guide is the exact word of the page.

- [ ] **Step 4: Write the block "Results"** at the end of the piece-tabs design: what
  exists; the tests and their counts (each with the tree it ran on); the times; what differs
  from the design; the limits a person can meet; what waits for Denis. It lists each ruling
  of the run (the controller gives the list).

- [ ] **Step 5: Run** `pixi run pytest -q tests/test_guide.py tests/test_readme.py`.
  Expected: PASS.

- [ ] **Step 6: Commit.**
