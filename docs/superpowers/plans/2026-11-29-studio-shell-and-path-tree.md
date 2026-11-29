# Studio page redesign, slice 1: the shell and the path tree. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The studio page gets the screen of the redesign (header, ribbon, path tree, panel that
follows the selection, text card closed by default, state chip, light look) on what the page
does today.

**Architecture:** The server builds the path tree (sections, groups, rows with an icon and a
mark) and the page shows it; the page has no copy of that table. One selection (a thing, a
place inside a thing, a group or a gate) sets the panel, the tools of the ribbon and the view.
The controls come from `shadcn-svelte` components copied into `src/lib/kit/` and used only
through `src/lib/blocks/`.

**Tech Stack:** Python 3 (Starlette server, `studio/server/`), SvelteKit 3.4.1, Svelte 5.59,
TypeScript 6.0.3, Vite 8.4, three 0.187, Tailwind CSS 4.3.5, `shadcn-svelte` 1.8.2 on `bits-ui`
2.22.0, `@lucide/svelte` 1.84.0, vitest, Playwright (Chrome of the machine).

**Spec:** `docs/superpowers/specs/2026-11-29-studio-page-redesign-design.md` ("the design").
It changes parts of `docs/superpowers/specs/2026-11-28-studio-workbench-design.md` ("the
workbench design"); section 17 of the design says which. Read sections 6 to 12, 14, 15 and 18
of the design before a task.

## Global Constraints

- Branch `studio-shell`. One writer at a time in the checkout. Commit after each task: one
  line, a short subject plus the facts and numbers that matter, no co-author line. Stage files
  by path, never `git add -A` or `-a`. Never stage `.trail/` or `.superpowers/`. Never run
  `trail`.
- A change deletes the old surface and moves its callers in the same commit. No shim.
- The page has no copy of a table of the server or of the core (the groups of the tree, the
  group of a key, the marks). The server gives the key of each row; the page does not make
  keys.
- No control that does nothing: a tool, a `+` or a row that slice 1 does not build is not shown.
- Text is 13 px or more. Each text colour has a contrast of 4.5:1 or more on its ground; each
  part colour 3:1 or more on the view ground. A colour is never the only signal: a mark has a
  shape and a word (hover text and `aria-label`). Each button has a label, or an icon with a
  label.
- Each kit component is used only through a file of `studio/web/src/lib/blocks/`. Each npm
  version is exact (no `^`). The page loads nothing from the network at run time (fonts and
  icons are in the repository).
- Imports in the page are `#lib/...` with the `.ts` ending (Kit 3 has no `$lib` and no
  `svelte.config.js`). No scipy import anywhere.
- Comments, messages and documents: short sentences in Simplified Technical English.
- Commands: `pixi run -e studio ...` (there is no bare `python`). Page commands:
  `npm --prefix studio/web run <script>`. In zsh, quote a glob.
- Memory: run each test tier, build and browser under a cap:
  `systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 <command>`. One heavy job at
  a time. End a server by its exact pid; never `pkill -f`.
- Scratch files and pictures: `~/claude-scratch/2026-11-29/studio-redesign/slice1/`. Not `/tmp`.
- The guard set of a task (run it before the commit): `pixi run -e studio test-studio`,
  `pixi run -e studio typecheck-studio`, `pixi run -e studio lint-studio`,
  `npm --prefix studio/web test`, `npm --prefix studio/web run check`,
  `npm --prefix studio/web run lint`. Tasks 1 to 8 also run
  `pixi run -e studio e2e-page`. The whole default tier (`pixi run pytest -q`) runs one time,
  in Task 9.
- The time targets of the workbench design section 4 stay (step 1 measured: open with results
  kept 2.12 s, an orbit step 33.4 ms, a pick to its mark 8.0 ms).
- Gate of a task: **logic** (a test first, then a spec review and a quality review) or **look**
  (the controller judges pictures against the reference pictures in
  `~/claude-scratch/2026-11-29/studio-redesign/references/`; the code is reviewed in the final
  review). Each task names its gate.
- Not in this slice (the design gives them to a later slice): a `+` on a group; the rule that
  draws the lofts faint when the selected thing has no loft (slice 2, with the mass marks); the
  arc of a joint (slice 5); a mark "checked" from a distance to the reference (slice 4); the
  group `Mass` with the body as a thing (slice 2).

## Review Focus

1. A craft that does not build (an error in the text; `names` is None): the tree still shows
   its groups, the group of the error has the mark `fault`, the text card opens at the first
   error, the chip counts it. Test in Task 2 (server) and Task 8 (page).
2. A craft with no thing of a kind (no reference, no radar, no piece, no value): the group is
   not shown, nothing fails, the crumb is right. Test in Task 2.
3. A long name, a deep tree and a small window (1280 x 800, 1100 x 700): a label is not cut
   with no way to read it (hover text), and no card covers another card. Test in Task 5.
4. A new generation in which the selected group, gate or flap is gone: the selection clears,
   the panel closes, no error. Test in Task 3.
5. Keys only: the arrow keys move in the tree, Tab reaches each tool of the ribbon, Escape
   closes a popover and the Quick find list, the focus is visible. Tests in Tasks 4 and 7.

---

### Task 1: The kit in the page, the tokens and the colours

**Gate:** look. This task is also the trial of section 19 of the design: one working day at
most. If the kit cannot be made to build and pass the guard set, stop and report to the
controller with the exact errors; do not start the fallback yourself.

**Files:**
- Modify: `studio/web/package.json`, `studio/web/package-lock.json`, `studio/web/vite.config.ts`,
  `studio/web/src/lib/theme.css`, `studio/web/src/routes/+layout.ts` or a new
  `studio/web/src/routes/+layout.svelte` (the import of the style sheet), `pixi.toml` only if a
  task needs a new command.
- Create: `studio/web/components.json`, `studio/web/src/lib/kit/` (the copied components),
  `studio/web/src/lib/kit/utils.ts`, `studio/web/src/lib/fonts/` (the font files and their
  licence), `studio/web/src/routes/gallery/+page.svelte`.
- Test: `studio/web/src/lib/theme.test.ts`.

**Interfaces:**
- Produces: the kit components `button`, `popover`, `dropdown-menu`, `tooltip`, `tabs`,
  `switch`, `input`, `command`, `separator`, `scroll-area`, `collapsible`, `toggle-group` in
  `src/lib/kit/<name>/`; the tokens below in `theme.css`; the route `/gallery`.
- Tokens that later tasks read (CSS custom properties on `:root`): `--header-height: 40px`,
  `--ribbon-height: 56px`, `--foot-height: 24px`, `--tree-width: 260px`, `--panel-width: 340px`,
  `--row-height: 28px`, `--gap: 8px`, `--font-size: 13px`, `--font-size-small: 13px`,
  `--card-radius`, `--card-shadow`, `--mark-checked`, `--mark-fault`, `--mark-busy`,
  `--mark-unchecked`, and the names that exist today (`--view-background`, `--panel-background`,
  `--panel-text`, `--panel-muted`, `--panel-border`, `--accent`, `--fault-text`, `--font`,
  `--part-1` to `--part-8`, `--reference-colour`, `--frame-colour`, `--hinge-colour`,
  `--selection-colour`, `--selection-casing`).

- [ ] **Step 1: Install the kit.** Add `tailwindcss` 4.3.5 and `@tailwindcss/vite` 4.3.5 (the
  plugin in `vite.config.ts`, before `sveltekit`), `bits-ui` 2.22.0, `@lucide/svelte` 1.84.0.
  Run the CLI `shadcn-svelte` 1.8.2 with aliases that point to `#lib/kit` (components and ui),
  `#lib/kit/utils` (utils). The CLI expects `$lib`: when a generated file does not resolve, fix
  its imports by hand to `#lib/kit/...` with the `.ts` ending for TypeScript files. Pin each
  package that the CLI adds (for example `tailwind-variants`, `clsx`, `tailwind-merge`,
  `tw-animate-css`) to the exact version that it installed, and list them in the report. Format
  the kit with prettier.
- [ ] **Step 2: Write the failing test** `theme.test.ts`: it reads `theme.css` as text and
  checks (a) each token of the Interfaces block is defined one time; (b) with a contrast
  function of WCAG 2 (write it in the test file), `--panel-text`, `--panel-muted`, `--accent`
  and `--fault-text` have 4.5:1 or more on `--panel-background`; each of `--part-1` to `--part-8`,
  `--frame-colour`, `--hinge-colour`, `--reference-colour` and each `--mark-*` has 3:1 or more
  on `--view-background` or, for the marks, on `--panel-background`; (c) `--font-size` and
  `--font-size-small` are 13 px or more.
- [ ] **Step 3: Run it.** `npm --prefix studio/web test -- theme` Expected: FAIL (tokens missing).
- [ ] **Step 4: Set the look.** Use the skill `frontend-design`. Decide and write into
  `theme.css`: a light view ground; white cards with a thin border, a radius and a soft shadow;
  one accent; one font family for text and one with tabular figures for numbers, both as files
  in `src/lib/fonts/` (licence that allows it; the licence file beside them); the eight part
  colours from a scheme of Paul Tol that is made for a light ground ("bright" or "muted"), in
  his order; a ghost colour for a reference that reads on the light ground beside the parts; the
  outline of a selection (colour and casing). Map the tokens to the CSS variables of the kit
  (`--background`, `--foreground`, `--primary`, `--border`, `--radius`, ...) in the same file,
  and set the density: the base text 13 px, a control height that fits a row of 28 px.
- [ ] **Step 5: The gallery.** `/gallery` shows, with no server: the type scale, the tokens as
  swatches with their names, each kit component of Step 1 in its states (rest, hover, focus,
  disabled), and the eight part colours, the ghost and the outline as flat samples on the view
  ground.
- [ ] **Step 6: Run the tests and the guard set.** Expected: `theme.test.ts` PASS; the guard
  set passes; `pixi run -e studio e2e-page` passes (an end-to-end step that reads a colour of
  the old look changes in this commit).
- [ ] **Step 7: Pictures.** Take with Playwright (1600 x 900, WebGL2 on the GPU:
  `?gl=webgl2`, flags `--enable-gpu --ignore-gpu-blocklist --use-angle=gl`) the gallery and the
  page of today on a real server (`pixi run -e studio hs studio vessels/minipoc/minipoc.yaml
  --port 8790 --no-open`, with results kept) in three states: open, a part selected, the
  catamaran of the guide. Write them to the scratch folder under `task1/`. Report their paths.
- [ ] **Step 8: Commit.**

### Task 2: The path tree, from the server to the page model

**Gate:** logic.

**Files:**
- Modify: `studio/server/hydrosandbox_studio/tree.py`, `craft.py`, `jobs.py`, `testing.py`,
  `protocol.py`, `messages.py` (if it names a step), `studio/server/tests/test_messages.py`,
  `test_session.py`, `test_app.py`; `scripts/record_studio_session.py` (only if it names a
  step); the records `studio/web/src/lib/testing/{cat,minipoc,mistake_key}/` (made again with
  the script); `studio/web/src/lib/link/protocol.ts`, `link/session.svelte.ts`,
  `panels/tree.ts`, `panels/tree.test.ts`, `text/faults.ts`, `text/faults.test.ts`,
  `panels/TreePanel.svelte`, `panels/Workbench.svelte`, `studio/web/e2e/*.spec.ts` (the steps
  that read the tree).

**Interfaces:**
- Produces, server (`tree.py`):
  - `GROUPS: tuple[tuple[str, str], ...]` = `("references", "References")`, `("sources",
    "Source files")`, `("values", "Values")`, `("parts", "Parts")`, `("joints", "Joints")`,
    `("servos", "Servos")`, `("propulsion", "Propulsion")`, `("mass", "Mass")`, `("sensors",
    "Sensors")`, `("mesh", "Mesh")`.
  - `SECTIONS` = `("sources", "SOURCES", ("references", "sources"))`, `("craft", "CRAFT",
    ("values", "parts", "joints", "servos", "propulsion", "mass", "sensors", "mesh"))`.
  - `GROUP_OF_KEY` (replaces `STEP_OF`): `sources`, `axes` to `sources`; `references` to
    `references`; `values` to `values`; `parts`, `use`, `name` to `parts`; `body` to `mass`;
    `servos` to `servos`; `shafts` to `propulsion`; `frames` to `joints`; `mesh` to `mesh`.
  - `GROUP_OF_KIND`: `foil`, `strut`, `pod` to `parts`; `propeller`, `shaft` to `propulsion`;
    `point_mass` to `mass`; `radar` to `sensors`; `servo` to `servos`. The kind of a part is
    the text of its key `kind` in the data of its file. An error under `parts.<name>` goes to
    the group of that kind when the kind can be read, else to `parts`.
  - `node(id, label, state="good", count=None, note=None, thing=None, children=(), *,
    icon="group", mark=None, inside=None, group=None, gate=None) -> dict[str, Any]`.
  - `tree(...)` keeps its signature and returns the two section nodes. `find(nodes, id) ->
    dict[str, Any] | None` (by id, at any depth). `with_references` keeps its signature.
    `with_checks(nodes, rows) -> list[dict[str, Any]]` (a copy with the gate rows and all marks
    made again from the rows of `checks`; replaces `checks_node`). `error_groups(text, craft,
    failure) -> list[str | None]` (replaces `error_steps`). `waits(craft)` stays.
- Produces, messages: `PROTOCOL = 2` (server and page). Each error of the `craft` message has
  `group` (the id of its group, or null) in place of `step`. The thing `values` (kind
  `values`, key `["values"]`, its keys from `keys_of(text, ("values",), None)`) is in `things`
  when the top file has values.
- Produces, page (`protocol.ts`): `type Mark = "checked" | "fault" | "busy" | "unchecked"`;
  `TreeNode` gets `icon: string; mark: Mark | null; inside: string | null; group: string |
  null; gate: string | null`; `CraftError.group: string | null` (no `step`).

The node rules (server):

| Row | id | Fields |
|---|---|---|
| section | `s/<id>` | `icon="section"`; no selection field |
| group | the group id (`references`, `sources`, `values`, `parts`, `joints`, `servos`, `propulsion`, `mass`, `sensors`, `mesh`) | `icon="group"`, `group=<id>` |
| reference | `references/<name>` | `thing="references.<name>"`, `icon="reference"` |
| source file | `sources/<piece or ''>/<name>` | `group="sources"`, `inside=<name>`, `icon="source"`, `note` = the file |
| value | `values/<name>` | `group="values"`, `inside=<name>`, `icon="value"`, `note` = the text |
| piece (under Parts only) | `parts/<piece>` | `icon="piece"`, no selection field, `note` = `piece <file>` |
| part, servo, shaft | `<group>/<name>`, or `parts/<piece>/<name>` | `thing=<name>`, `icon` = its kind |
| flap | `<id of its foil>/flaps/<flap>` | `thing=<foil>`, `inside="flaps.<flap>"`, `icon="flap"`; one for each distinct second step of the keys `flaps.<flap>...` of the thing |
| frame | `joints/<name>`, nested by parent, the root is `body` | `thing="frames.<name>"` when it is a thing, `icon="joint"` with a joint, else `"frame"`; no part row below a frame |
| gate | `mesh/<gate name>` | `gate=<gate name>`, `icon="gate"`, `count` = the count of its rows, `note` = `<good> of <count> good` |

- A group with no row is not in the tree, unless an error has that group: then it is in the
  tree with no row and the mark `fault`. `mesh` is always in the tree.
- Gate rows: one for each distinct `name` of the rows of `checks` whose `thing` is not None,
  in the order of first use, except `craft.WAITING_GATE` (`source_position`).
- The mark of a thing row: the worst state of the rows of `checks` whose `thing` is that thing
  (`error` gives `fault`, `waiting` gives `busy`, `missing` gives `unchecked`, `good` gives
  `checked`); no such row gives null. A reference row: `error` gives `fault`, `waiting` gives
  `busy`, `missing` gives `unchecked`, `good` gives null. A flap, a value, a source, a piece
  and a section have no mark of their own; a piece takes the worst mark of its rows.
- The mark of a gate row: the worst state of its rows. The mark of `mesh`: `fault` for the
  state `error`; `unchecked` for `missing`; `busy` when the craft waits for a kept cut; else
  the worst mark of its gate rows.
- The mark of another group: `fault` when an error has that group, else the worst mark of its
  rows. The order from worst: `fault`, `busy`, `unchecked`, `checked`, null.
- `state`, `count` and `note` of a group keep the meaning that the step had in step 1.

- [ ] **Step 1: Write the failing server tests** in `test_messages.py` (use the helpers and
  crafts that the file has):
  - `test_the_tree_has_two_sections_and_the_groups_in_the_order_of_the_work`: for the guide
    catamaran, the ids of the two sections are `s/sources`, `s/craft`; the ids of their group
    rows are a sub-sequence of `GROUPS` in that order; `mesh` is the last.
  - `test_a_part_is_in_the_group_of_its_kind`: for the MiniPOC, `find(tree, "propulsion")` has
    the rows of the two propellers and the two shafts, `find(tree, "sensors")` the two radars,
    and no one of them is under `parts`; each row has `icon` equal to its kind.
  - `test_a_group_with_no_thing_is_not_in_the_tree`: the guide catamaran with no reference has
    no `references` group (Review Focus 2); a craft with no value has no `values` group.
  - `test_a_flap_is_a_row_below_its_foil`: the row has `thing` equal to the foil and `inside`
    equal to `flaps.<name>`, and the same key is a prefix of a key of `things[foil].keys`.
  - `test_the_gates_are_one_row_for_each_gate_name`: for the MiniPOC with its checks, the
    children of `mesh` have one row for each distinct gate name, no row `source_position`, and
    `count` sums to the count of the gate rows.
  - `test_the_mark_of_a_thing_is_the_worst_state_of_its_checks`: with made rows (`good`,
    `waiting`, `error`, `missing` on four things): the marks are `checked`, `busy`, `fault`,
    `unchecked`; a thing with no row has null; `parts` has `fault`.
  - `test_a_text_error_marks_its_group_and_keeps_the_tree` (Review Focus 1): for
    `mistake_key`, `craft.vessel` is null, the tree has the two sections, the group of the
    error has `mark == "fault"`, and each error has `group` and no `step`.
  - `test_an_error_under_body_shows_the_mass_group`: a text with a wrong key under `body`:
    the tree has the group `mass` with the mark `fault` and no row.
  - `test_the_values_are_a_thing`: `things["values"]["keys"]` has one row for each value, with
    `origin` and, for a formula, `result`; no row of the tree has `thing == "values"` (a value
    row selects the group `values` with `inside`).
- [ ] **Step 2: Run them.** `pixi run -e studio pytest -q studio/server/tests/test_messages.py`
  Expected: FAIL.
- [ ] **Step 3: Build the tree** in `tree.py` by the rules above; move each caller that finds a
  step by its label (`jobs.py`, `testing.py`, `with_references`) to `find` by id; `jobs.py`
  uses `with_checks` where it replaced the `Checks` step. Set `PROTOCOL = 2`. Rename `step` to
  `group` in `craft.py` and its users.
- [ ] **Step 4: Run the server tests.** Expected: PASS, except the test that says the records
  are current.
- [ ] **Step 5: Make the records again.**
  `pixi run -e studio python scripts/record_studio_session.py` (under the memory cap).
  Expected: the three record folders change; the server test of the records passes.
- [ ] **Step 6: Write the failing page tests** in `tree.test.ts` and `faults.test.ts` on the
  new records: `withReferenceGroups` puts the CAD groups below the reference rows inside
  `s/sources`; `openNodes` at the first tree opens both sections, each group with the mark
  `fault`, and `parts` at the first craft that builds; `findNode`, `ancestorsOf` and
  `nodeOfSelection` work two levels deeper; `labelOf(node)` is the label alone and
  `hoverOf(node): string | null` gives the note, the count and the word of the mark (table of
  7.2 of the design: `checked`, the message, `waits` or `runs`, `not checked`); `faultOfNode`
  finds the first error of a group by `error.group`.
- [ ] **Step 7: Adapt the page model.** `protocol.ts` (types, `PROTOCOL = 2`), `tree.ts`
  (`labelOf(node: TreeNode): string`, new `hoverOf`), `faults.ts` (`firstErrorOf(group, ...)`),
  `session.svelte.ts` if it reads `step`. `TreePanel.svelte` and `Workbench.svelte` show the new
  tree with the blocks of today (the look comes in Tasks 4 and 5). Change the end-to-end steps
  that read the tree (`panels.spec.ts` "the tree shows the seven steps" becomes "the tree
  shows the two sections and their groups").
- [ ] **Step 8: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 9: Commit.**

### Task 3: The forms of the selection, the crumb, the list of what is not good

**Gate:** logic.

**Files:**
- Modify: `studio/web/src/lib/state/selection.svelte.ts`, `selection.svelte.test.ts`,
  `panels/tree.ts`, `panels/tree.test.ts`, `view/show.ts`, `view/show.test.ts`,
  `routes/+page.svelte` (the calls of `keep`).
- Create: `studio/web/src/lib/panels/notgood.ts`, `notgood.test.ts`.

**Interfaces:**
- Produces (`selection.svelte.ts`), added to the class `Selection`:
  - `inside = $state<string | null>(null)`; `group = $state<string | null>(null)`;
    `gate = $state<string | null>(null)`.
  - `select(things: readonly string[], from: SelectionSource, inside: string | null = null)`.
    It clears `group` and `gate`.
  - `selectGroup(group: string, from: SelectionSource, inside: string | null = null): void` and
    `selectGate(gate: string, from: SelectionSource): void`. Each clears `things` and the
    other fields, adds one to `picks` and to `acts`.
  - `get empty(): boolean` (no thing, no group, no gate).
  - `keep(names: Iterable<string>, groups: Iterable<string>, gates: Iterable<string>): void`:
    a selected group or gate that is not in the lists is cleared; `inside` is cleared with its
    thing or group.
  - `clear()` clears all forms.
- Produces (`tree.ts`):
  - `type Target = { things: string[]; inside: string | null } | { group: string; inside:
    string | null } | { gate: string }`.
  - `targetOf(node: TreeNode): Target | null` (null for a section and a piece).
  - `nodeOfSelection(tree: TreeNode[], selection: Pick<Selection, "things" | "inside" |
    "group" | "gate">, clicked: string | null): string | null` (replaces the form of today).
  - `crumbOf(tree: TreeNode[], id: string): { id: string; label: string }[]`: the rows from the
    section to `id`; the first item is `{ id: "", label: "Craft" }` or `"Sources"` by the
    section.
  - `keysOfTree(tree: TreeNode[]): { groups: string[]; gates: string[] }`.
- Produces (`notgood.ts`): `type NotGood = { kind: "error" | "check"; label: string; detail:
  string; thing: string | null; gate: string | null; error: CraftError | null }`;
  `notGood(craft: CraftMessage | null): NotGood[]`: first each error of the text, then each
  row of `checks` whose state is not `good` (failed first, then waiting, then missing);
  `label` of a check is `<name> on <thing>` or `<name>`; `detail` is its value and limit and
  its message, as the note of step 1 (`value <v>, limit <l>: <message>`).
- Produces (`show.ts`): `shownOf` and `applyShown` each get a last parameter `mesh = false`
  (true when the group `mesh` or a gate is selected: the lattice of each part is shown). A
  selected thing is drawn whatever the layers say: `applyShown` shows a selected part when its
  loft layer is off for all parts or for that part, and a selected reference when its layer or
  its groups are off. Isolation of other things does not hide a selected thing.

- [ ] **Step 1: Write the failing tests.**
  - `selection.svelte.test.ts`: `selectGroup("mass", "tree")` gives `things == []`, `group ==
    "mass"`, `empty == false`, `picks` and `acts` one more; `select(["a"], "view")` after it
    gives `group == null`; `select(["foil"], "tree", "flaps.f1")` gives `inside ==
    "flaps.f1"`, and a later `select(["foil"], "view")` gives `inside == null`;
    `keep(["a"], ["parts"], [])` with the gate `g` selected gives `empty == true` and `from ==
    null` (Review Focus 4); `keep` with the selected group in the list changes nothing.
  - `tree.test.ts` on the MiniPOC record: `targetOf` of a flap row, a value row, a group row, a
    gate row, a piece row (null); `nodeOfSelection` finds the row of each of these forms, and
    for a part in a piece the row of the part; `crumbOf` of `rudder_port` is `Craft, Parts,
    aft, rudder_port`; of a reference `Sources, References, <name>`.
  - `notgood.test.ts`: on the record `mistake_key`, the first item is the error with its
    message; on the MiniPOC record all checks are good and the list is empty; with made rows
    the order is failed, waiting, missing.
  - `show.test.ts`: with the loft layer off, a selected part is visible and the other parts are
    not; with a reference layer off, the selected reference is visible; with nothing selected
    the layers decide; with `mesh` true and the lattice layer off, the lattice of each part is
    visible.
- [ ] **Step 2: Run them.** `npm --prefix studio/web test` Expected: FAIL.
- [ ] **Step 3: Implement** the interfaces above. `+page.svelte` calls `keep` with the things of
  the new craft and `keysOfTree(craft.tree)`, and gives `mesh` to the view from the selection.
- [ ] **Step 4: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 4: The blocks

**Gate:** look, with a logic part (the keys of the tree).

**Files:**
- Create in `studio/web/src/lib/blocks/`: `Card.svelte`, `Tree.svelte` (written again, our
  own), `tree_keys.ts`, `tree_keys.test.ts`, `Mark.svelte`, `Icon.svelte`, `icons/` (our SVG
  files), `Chip.svelte`, `Tool.svelte`, `Tooltip.svelte`, `Popover.svelte`, `Command.svelte`.
- The tree is a component of our own: `SvTree` of `@svgrid/grid` 3.0.40 takes no snippet for
  the content of a row (read in its type file), so it cannot show an icon and a mark.
- Modify: `blocks/Button.svelte`, `Switch.svelte`, `Segmented.svelte`, `Tabs.svelte`,
  `TextInput.svelte` (each on its kit component), `routes/gallery/+page.svelte`, each panel
  that imports `blocks/Panel.svelte`, `studio/web/package.json` (remove `@svgrid/grid`).
- Delete: `blocks/Panel.svelte`.
- Test: `tree_keys.test.ts`, `studio/web/e2e/blocks.spec.ts` (on `/gallery`).

**Interfaces:**
- Produces:
  - `Card.svelte`: props `title: string`, `small = $bindable(false)`, `width =
    $bindable<number | null>(null)` (a drag edge when not null), `onclose: (() => void) | null`,
    `kind: string | null` (a small word at the right of the title), snippets `children`,
    `foot`. It has the attribute `data-card` (the free area of the view reads it).
  - `Tree.svelte`: `type Row = { id: string; label: string; icon: string; mark: Mark | null;
    hover: string | null; header: boolean; children: Row[] }`; props `rows: Row[]`, `open:
    ReadonlySet<string>`, `selected: string | null`, `label: string`, `ontoggle(id: string,
    open: boolean)`, `onselect(id: string)`. Roles `tree`, `treeitem`, `group`; `aria-level`,
    `aria-expanded`, `aria-selected`; one row in the tab order. A header row (a section) shows
    its name in capitals with a chevron and is not selected. A row is `--row-height` high; a
    label that does not fit ends with an ellipsis and its full text is in the hover text. Indent
    guides. The selected row scrolls into view.
  - `tree_keys.ts`: `type Move = { focus: string | null; toggle: { id: string; open: boolean }
    | null; select: string | null }`; `moveOf(rows: Row[], open: ReadonlySet<string>, focus:
    string | null, key: string): Move`. Keys: `ArrowDown`, `ArrowUp` (the visible rows),
    `ArrowRight` (open a closed row, else go to its first child), `ArrowLeft` (close an open
    row, else go to its parent), `Home`, `End`, `Enter` and the space key (select; a header
    toggles).
  - `Mark.svelte`: prop `mark: Mark | null`, `word: string | null`. Shapes: a tick, a sign `!`,
    a turning ring, a hollow ring; `aria-label` is the word. With `prefers-reduced-motion` the
    ring does not turn.
  - `Icon.svelte`: prop `name: string`. A name of `icons/` (our SVG: `foil`, `strut`, `pod`,
    `propeller`, `shaft`, `radar`, `point_mass`, `joint`, `frame`, `flap`, `servo`, `piece`,
    `gate`, `reference`, `source`, `value`, `group`, `cadgroup`) or a name mapped to an icon of
    `@lucide/svelte`. An unknown name draws a plain dot (no error).
  - `Chip.svelte`: props `text: string`, `tone: "plain" | "accent" | "fault" | "good"`.
  - `Tool.svelte`: a tool of the ribbon: props `label: string`, `icon: string`, `pressed:
    boolean | null` (null: an action; a boolean: a switch, with `aria-pressed`), `title: string
    | null`, `onclick`. The icon is above the label.
  - `Tooltip.svelte`, `Popover.svelte` (props `open = $bindable(false)`, snippets `trigger`,
    `children`), `Command.svelte` (props `open = $bindable(false)`, `items: { id: string;
    label: string; hint: string | null }[]`, `onrun(id: string)`, `placeholder: string`).

- [ ] **Step 1: Write the failing test** `tree_keys.test.ts`: on a made tree (two sections, a
  group with two rows, one row with two children): `ArrowDown` from null focuses the first
  row; `ArrowRight` on a closed row gives `toggle {open: true}` and keeps the focus, on an open
  row focuses its first child; `ArrowLeft` on a child focuses its parent, on an open row closes
  it; `End` focuses the last visible row; `Enter` on a row gives `select`, on a header gives a
  toggle and no select; a key that is not in the list gives a move with all fields null.
- [ ] **Step 2: Run it.** Expected: FAIL.
- [ ] **Step 3: Write the blocks** and show each one in `/gallery` in its states, with the
  MiniPOC tree of the record in `Tree.svelte` (all marks shown in one sample).
- [ ] **Step 4: Write `blocks.spec.ts`** on `/gallery` (Review Focus 5): the arrow keys move the
  focus in the tree and the focused row has a visible focus ring (its outline width is not 0);
  Escape closes an open popover and the command list; each `Mark` has an `aria-label`; the
  computed font size of each text node of the gallery is 13 px or more.
- [ ] **Step 5: Move each panel** from `blocks/Panel.svelte` to `Card.svelte` and from `SvTree`
  to the new `Tree.svelte` (the layout of the page stays that of today), remove
  `@svgrid/grid` from `package.json` (slice 3 adds it again for the grid).
- [ ] **Step 6: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 7: Pictures** of `/gallery` and of the page (the three states of Task 1) to
  `task4/`. Report their paths.
- [ ] **Step 8: Commit.**

### Task 5: The shell

**Gate:** look.

**Files:**
- Create in `studio/web/src/lib/panels/`: `Header.svelte`, `Ribbon.svelte`, `FootLine.svelte`,
  `JobCard.svelte`, `TextCard.svelte`, `TreeCard.svelte`, `PanelCard.svelte`, `LayersCard.svelte`.
- Modify: `panels/Workbench.svelte`, `panels/ViewBar.svelte`, `panels/covers.ts`,
  `state/text.svelte.ts`, `state/text.svelte.test.ts`, `keys.ts`, `keys.test.ts`,
  `routes/+page.svelte`, `view/axes.ts` (the size of the marker), the end-to-end specs.
- Delete: `panels/TreePanel.svelte`, `ThingPanel.svelte`, `TextSide.svelte`, `JobStrip.svelte`,
  `LayersPanel.svelte`, `Band.svelte` (their content moves to the new files).
- Test: `studio/web/e2e/shell.spec.ts`.

**Interfaces:**
- Consumes: the blocks of Task 4; `crumbOf`, `targetOf`, `nodeOfSelection` of Task 3;
  `bandOf(session)` of `link/session.svelte.ts`.
- Produces:
  - `state/text.svelte.ts`, class `TextFocus`: `open = $state(false)` (the text card is
    closed at the start); `goToSelected()` and `showFault(fault)` set `open = true`;
    `close()`.
  - `keys.ts`: `F8` is the action `toggle_text` ("Open the text card at the line of the
    selected thing, or close it"); it replaces `show_text` in the key map (the tool `Show
    text` of the ribbon always opens the card at the line). A new action `quick_find` ("Find a
    row of the tree or a tool by its name") is on `Ctrl+K`: `KEY_MAP` gets the key `Ctrl+k`,
    and `actionOfKey` makes that name from an event with `ctrlKey` and no other modifier key
    (it calls `preventDefault` through `keyHandler`, as for the other keys).
  - `Header.svelte`: props `title: string`, `crumb: { id: string; label: string }[]`,
    `oncrumb(id: string)`, `lines: BandLine[]`, snippets `chip`, `find`. A band line shows in
    the fault colour with its sign.
  - `Ribbon.svelte`: props `kind: string | null` (the word at the left), `textOpen: boolean`,
    `ontext()`, snippet `tools`.
  - `FootLine.svelte`: props `name: string | null`, `kind: string | null`, `place: string |
    null` (`aft.yaml:31`), `link: string`, `backend: string`, `errors: number`.
  - `JobCard.svelte`: the jobs of `JobStrip` in a `Card`; small, its title is `Job status` and
    one line (`<n> jobs, <m> runs`, or `no job`); open, the list with the stop buttons.
  - `covers.ts`: `coveredRects` reads each `[data-card]`, the header, the ribbon and the foot
    line; the free area is between them.
- The layout: the header (`--header-height`) and the ribbon (`--ribbon-height`) are solid bars
  at the top; the foot line (`--foot-height`) at the bottom. Over the view: the tree card at
  the left; the panel card beside it, only when the selection is not empty (its close button
  clears the selection); the view bar at the top centre of the free area, with one button
  `Layers` that opens `LayersCard` in a popover; the text card at the right only when
  `focus.open`; the job card at the foot left; the axes marker at the foot right, at most
  160 x 90 px. `F9` hides all cards, the ribbon and the foot line; the header stays.
- In this task the panel card shows the content of `ThingPanel` of today for a thing and its
  title alone for a group or a gate (Task 6 fills it), and the ribbon shows `Show text`,
  `Isolate` and `Fit` for a selected thing (Task 7 makes the table of tools).

- [ ] **Step 1: Write the failing end-to-end tests** in `shell.spec.ts` (replay of the record):
  - at 1280 x 800 with a part selected and the text open, and at 1100 x 700 with a part
    selected: no two elements with `data-card` overlap, and each is inside the window under
    the ribbon and above the foot line (Review Focus 3);
  - with a made node whose label has 80 characters, the row has a hover text with the full
    label;
  - the text card is not in the page at the open; `F8` opens it at the line of the selected
    thing; `F8` closes it; `Show text` opens it at that line again;
  - a click on the second item of the crumb selects that group;
  - the close button of the panel card clears the selection, and the card is gone;
  - `F9` hides each card, the ribbon and the foot line, and the view is idle after it.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Build the shell.** Move the content of the deleted panels to the new files.
  Keep each behaviour that step 1 has and that this plan does not change: the first view, the
  pick, the hover, the text marks, the job stop, the band lines (now in the header), the
  small state and the width of a card, the filter box at the top of the tree. The state of the
  cards across a reload: keep what step 1 keeps (read `+page.svelte` and the state modules);
  if step 1 keeps none, add none and say so in the report. Move the selectors of
  `studio/web/scripts/measure_page.mjs` to the new elements.
- [ ] **Step 4: Change the end-to-end steps of step 1** that name a moved element (the layers
  panel, the job strip, the band, the buttons of the thing panel) to its new place, in the same
  commit. Do not delete a step whose behaviour stays.
- [ ] **Step 5: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 6: Pictures** on a real server with the MiniPOC (1600 x 900 and 1280 x 800): the
  open craft, a part selected, a reference selected, the text open, `F9`. To `task5/`. Report
  their paths.
- [ ] **Step 7: Commit.**

### Task 6: The panel of the selection

**Gate:** logic for `thing.ts`, look for the card.

**Files:**
- Modify: `studio/web/src/lib/panels/thing.ts`, `thing.test.ts`, `PanelCard.svelte`.
- Create: `panels/PanelGroup.svelte` (a group of rows that can be made small),
  `panels/panel_state.svelte.ts` (which groups are small, by kind), `e2e/panel.spec.ts`.

**Interfaces:**
- Consumes: `Selection` of Task 3; `Chip`, `Card`, `Mark` of Task 4.
- Produces (`thing.ts`):
  - `type KeyRow = { key: string; text: string; origin: string | null; result: string | null }`
    (it replaces the `KeyRow` of today; `origin` is the word of the chip: `typed`, `formula`,
    `file`, `default`, `computed`; the origin `source` of the server gives `file`).
  - `type Group = { id: string; title: string; rows: KeyRow[] }`.
  - `groupsOf(thing: Thing): Group[]`: the keys with one step go to the group `Keys`; the keys
    with more steps go to a group for their first step (`from`, `joint`), and for `flaps` to
    one group for each flap (`id` = `flaps.<name>`, `title` = the name of the flap). The order
    is the order of the keys of the server.
  - `checksOf(craft: CraftMessage, thing: string): Check[]`.
  - `tableOfGroup(tree: TreeNode[], craft: CraftMessage, scene: SceneMessage | null, group:
    string): { id: string; name: string; kind: string; frame: string | null; mark: Mark | null
    }[]` (each thing row of the group, at any depth).
  - `rowsOfGate(craft: CraftMessage, gate: string): Check[]`.
  - `madeFrom(things: Record<string, Thing>, source: string): string[]` (the things whose key
    `from.source` has that text).

What the card shows (table of section 8 of the design):

| Selection | Groups of the card, in this order |
|---|---|
| a thing | a line for a copy of a piece (the note of the thing, with its file and line as a link); the groups of `groupsOf`; `Computed` (the facts of `partFacts`, `frameFacts` or `referenceFacts` of today); for a reference, `Groups` (each CAD group with a switch: `layers.setGroup`); `Checks` (the rows of `checksOf`: name, value, limit, state as a mark and a word); at the foot the jobs of the thing |
| a thing with `inside` (a flap) | the same card; the group whose id is `inside` is open and scrolled into view |
| the group `values` | one table from `craft.things["values"].keys`: name, text, result; the row of `inside` is marked |
| the group `sources` | one table: name, file; for the row of `inside`, the list of `madeFrom` as links |
| the group `mesh` | the note of the group; one row for each gate row of the tree: name, mark, `<good> of <count> good`; a row selects that gate |
| a gate | one row for each row of `rowsOfGate`: the part as a link, value, limit, the state as a mark and a word, the message in the hover text |
| another group | the table of `tableOfGroup`; a row selects its thing |

- Each key row: the key as the file writes it, the text, the result of a formula as `= <result>`
  beside it, the chip of the origin. No unit column.
- The card has no button for Show text, Isolate and Fit (they are in the ribbon).
- The small state of each group is kept by the kind of the thing while the page is open.

- [ ] **Step 1: Write the failing tests** in `thing.test.ts` on the records: `groupsOf` of the
  front foil of the catamaran has the groups `Keys` and one for each flap, in the order of the
  keys, and a row with the origin `default`; a formula row has `result`; `groupsOf` of a frame
  has the group `joint`; `tableOfGroup(..., "parts")` of the MiniPOC has one row for each foil,
  strut and pod with its frame; `rowsOfGate` gives the rows of one gate name only; `madeFrom`
  of a source of the MiniPOC gives the parts made from it; `checksOf` of a part gives its gate
  rows and its `source_position` row.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement `thing.ts` and the card.**
- [ ] **Step 4: Write `panel.spec.ts`**: a click on a flap row opens the card of the foil with
  the group of that flap in view; a click on `Mesh` shows the gate rows and a click on one
  selects the gate (the crumb ends with it); a click on a part link of a gate selects the part;
  a group made small stays small for the next thing of the same kind; the card of a copy of a
  piece has the link to the line of the piece, and the click opens the text there.
- [ ] **Step 5: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 6: Pictures** (MiniPOC, real server): a part, a flap, `Values`, `Mesh`, a gate,
  `Parts`. To `task6/`. Report their paths.
- [ ] **Step 7: Commit.**

### Task 7: The tools of the ribbon, the layers, Quick find

**Gate:** logic for `ribbon.ts` and `find.ts`, look for the ribbon.

**Files:**
- Create: `studio/web/src/lib/panels/ribbon.ts`, `ribbon.test.ts`, `find.ts`, `find.test.ts`,
  `QuickFind.svelte`, `e2e/ribbon.spec.ts`.
- Modify: `panels/Ribbon.svelte`, `panels/LayersCard.svelte`, `panels/Workbench.svelte`,
  `keys.ts`.

**Interfaces:**
- Produces (`ribbon.ts`):
  - `type ToolSpec = { id: string; label: string; icon: string; group: string; pressed:
    boolean | null; title: string | null }`.
  - `toolsOf(selection: Pick<Selection, "things" | "group" | "gate">, craft: CraftMessage |
    null, scene: SceneMessage | null, layers: Layers): ToolSpec[]` and `kindWord(...)` (the
    word at the left of the ribbon: the kind of the thing in capitals, the label of the group,
    `GATE`, or null).
  - Tool ids and groups (section 9 of the design):

| Selection | Tools (`group`: ids) |
|---|---|
| nothing | none |
| one part with a loft (in `scene.parts`) | `Thing`: `show_text`, `isolate`, `fit`; `Display`: `loft`, `lattice`, `outlines`, `hinges` (switches of the layers of that part: `layers.visibleOf(layer, part)`) |
| a reference | `Thing`: `show_text`, `isolate`, `fit` |
| another thing | `Thing`: `show_text`, `fit` |
| a group or a gate | `Thing`: `fit` |

  - `isolate` is a switch (`pressed`) when the selected things are the isolated ones; a second
    click shows all again (`layers.showAll()`).
  - `title` of a tool has its key when `keys.ts` has one (`Show text (F8)`).
- Produces (`find.ts`): `type Hit = { id: string; label: string; hint: string | null; run:
  "row" | "tool" }`; `hitsOf(tree: TreeNode[], tools: ToolSpec[], query: string): Hit[]`: each
  row of the tree that `targetOf` can select (hint: its crumb as text) and each tool of the
  ribbon of now (hint: `tool`), whose label holds each word of the query (no case), the rows
  whose label starts with the query first; an empty query gives the tools, then the group rows;
  at most 50 hits.
- `LayersCard.svelte`: the layers of all parts and the references with their CAD groups (the
  content of `LayersPanel` of today less the block "Only <part>"); the layer `points` is not
  shown (it does nothing in this slice).

- [ ] **Step 1: Write the failing tests.** `ribbon.test.ts`: the table above on the MiniPOC
  record (a foil, a reference, a frame, the group `parts`, a gate, nothing); `pressed` of
  `lattice` follows `layers.set("lattice", true, part)`; `isolate` is pressed after
  `layers.isolate(things)`; the title of `show_text` ends with `(F8)`. `find.test.ts`: `rud`
  gives the rudder rows before a row that only holds `rud`; `port rud` gives `rudder_port`; a
  piece row and a section are not hits; the hint of `rudder_port` is `Craft › Parts › aft`;
  the empty query gives the tools first; 60 matching rows give 50 hits.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement** `ribbon.ts`, `find.ts`, the ribbon (each tool is a `Tool` block; the
  groups have their name under them, as in the reference pictures of SimScale), `QuickFind`
  (the block `Command`; `Ctrl+K` and a button in the header open it; Enter runs the hit: a row
  is selected with `from = "tree"`, a tool runs), the layers card.
- [ ] **Step 4: Write `ribbon.spec.ts`** (Review Focus 5): Tab from the header reaches each tool
  of the ribbon in its order, and Enter runs it; with a part selected the switch `Lattice`
  draws frames and the view is idle after; `Ctrl+K`, the text `rudder_port`, Enter selects the
  row and Escape closes the list with no selection change; with nothing selected the ribbon
  has no tool and still has the text switch.
- [ ] **Step 5: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 6: Pictures**: the ribbon for a part, a reference, nothing; Quick find open; the
  layers card open. To `task7/`. Report their paths.
- [ ] **Step 7: Commit.**

### Task 8: The state chip, its list, and a fault that opens the text

**Gate:** logic, with pictures.

**Files:**
- Create: `studio/web/src/lib/panels/StateChip.svelte`, `e2e/state.spec.ts`,
  `panels/fault_open.ts`, `fault_open.test.ts`.
- Modify: `panels/Header.svelte`, `panels/Workbench.svelte`.

**Interfaces:**
- Consumes: `notGood` of Task 3; `Popover`, `Chip`, `Mark` of Task 4; `firstFault`,
  `faultOfNode` of `text/faults.ts`.
- Produces (`fault_open.ts`): `errorsKey(craft: CraftMessage | null): string | null` (null with
  no error; else a text made of the file, the line and the message of each error, in their
  order); `class FaultOpen { take(key: string | null): boolean }`: true one time for each new
  key that is not null (the text card opens then); the same key again gives false; null
  forgets the last key.
- `StateChip.svelte`: props `rows: NotGood[]`, `onrow(row: NotGood)`. With no row: a tick and
  `all good`. With rows: a sign and `<n> not good`. A click opens the list in a popover: one
  line for each row with `label` and `detail`. `onrow` of an error opens the text at its line;
  of a check with a thing selects the thing; of a check with a gate and no thing selects the
  gate.
- The rule of the text card (section 12 of the design): when `FaultOpen.take(errorsKey(craft))`
  is true, the card opens at the first error (`focus.showFault(firstFault(...))`). A click on a
  row of the tree with the mark `fault` opens it at the fault of that row (`faultOfNode`). When
  the person closes the card and the same errors come again with a new generation, it stays
  closed.

- [ ] **Step 1: Write the failing tests.** `fault_open.test.ts`: `take("a")` true, `take("a")`
  false, `take("b")` true, `take(null)` false then `take("b")` true; `errorsKey` of the
  `mistake_key` record is not null and is equal for two craft messages with the same errors and
  two generations. `state.spec.ts` (replay): with the `mistake_key` record the text card is
  open at the line of the error with no click, the header has the line of the old picture, the
  chip says `1 not good` (or the count of the record) and its list has the error; a click on it
  marks its line (Review Focus 1); after the close of the card, a second `craft` message with
  the same errors and the next generation does not open it; with the MiniPOC record the chip
  says `all good`; with a made `craft` message that has one failed gate on `rudder_port`, the
  chip says `1 not good`, and a click on its row selects `rudder_port`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Remove the effect `faultShown` of `Workbench.svelte` in the same
  commit.
- [ ] **Step 4: Run the guard set and `e2e-page`.** Expected: PASS.
- [ ] **Step 5: Pictures**: the fault state (text open, chip list open) and the good state. To
  `task8/`. Report their paths.
- [ ] **Step 6: Commit.**

### Task 9: The pictures script, the picture tests, the times, the documents

**Gate:** logic for the tests; the pictures go to Denis.

**Files:**
- Create: `studio/web/scripts/pictures.mjs`, `studio/web/e2e/pictures.spec.ts`,
  `studio/web/e2e/pictures.spec.ts-snapshots/` (made by Playwright).
- Modify: `docs/write-a-craft.md` (section 14, "See the craft in the studio"), `README.md`,
  `docs/interface.md` (where they describe the screen), the design (a block "Results of slice
  1" at its end), `pixi.toml` (a task `pictures-page`).

**Interfaces:**
- Produces: `node studio/web/scripts/pictures.mjs --url <page url> --out <folder> [--gl
  hardware|software]`: the eight pictures of section 15 of the design at 1600 x 900 (the last
  at 1280 x 800), named `01-open.png`, `02-part.png`, `03-reference.png`, `04-group.png`,
  `05-fault.png` (needs a second url: `--fault-url`), `06-text.png`, `07-not-good.png`,
  `08-small.png`. It refuses the software renderer unless `--gl software`, as
  `measure_page.mjs` does.
- Produces: `pictures.spec.ts` on the replay: `toHaveScreenshot` of the header and ribbon, the
  tree card, the panel card of a part, the panel card of `Mesh`, the open chip list, each with
  the `canvas` masked. The accepted pictures are in the repository.

- [ ] **Step 1: Write `pictures.spec.ts`** and make the first accepted pictures
  (`npx playwright test pictures --update-snapshots`); run it a second time with no update.
  Expected: PASS two times in a row.
- [ ] **Step 2: Write `pictures.mjs`**, run it on a real server for the MiniPOC and for a copy
  of the MiniPOC with a wrong key (in the scratch folder), to `final/`.
- [ ] **Step 3: Measure the times** with `scripts/measure_workbench_page.py --gl hardware` (5
  runs): open with results kept, open with nothing kept, an orbit step, a pick to its mark.
  Check the contrast of each text colour of the page in the browser (computed colours of each
  text node against its ground; report each one under 4.5:1).
- [ ] **Step 4: Run the whole tiers one time**, each under the memory cap: `pixi run pytest -q`,
  the guard set, `pixi run -e studio e2e-page`.
- [ ] **Step 5: Write the documents.** The guide section 14, the README and `interface.md`
  describe the new screen (the sections of the tree, the marks, the ribbon, the keys F8, F9
  and Ctrl+K, the chip). The block "Results of slice 1" in the design: what exists, the
  tests and their counts, the times beside those of step 1, what differs from the design with
  each ruling of the run, the limits, what waits for Denis.
- [ ] **Step 6: Commit.**
