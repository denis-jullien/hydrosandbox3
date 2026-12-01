# Studio page: a tab for a piece

2026-11-30. A design for one slice of the studio page. It comes after the view tools
(`2026-11-30-studio-view-tools-design.md`; this slice is planned on `main` with the view
tools merged) and before the editor (slice 3 of
`2026-11-29-studio-page-redesign-design.md`, "the page design" below). The global
constraints, the tokens and the rules for tests, pictures and times of the page design apply
here. Words: a **piece** is a YAML file that the top file places under `use`
(`docs/write-a-craft.md`, section 6); a **copy** is one placed piece (one, or `stbd` and
`port` with `mirror: true`).

## 1. Intent and the reason

Denis wants to work on one piece with nothing else on the screen: "could i work on aft.yaml
alone?". He looked at Tau, where each tab shows the geometry of one source file with its code
beside it, and at the document tabs of Fusion.

Today the page shows the whole craft. `Isolate` hides the rest in the view, but the tree, the
names and the numbers stay those of the craft: `rudder_stbd` at a place in body axes, when
the file says `rudder` at a place from the origin of the piece. A person who edits `aft.yaml`
must do that change of names and of axes in the head.

A tab of a piece shows the piece as the file writes it: its names, its numbers, its files.

## 2. Decisions of Denis (2026-11-30)

1. A tab is a workspace for one piece, not only a saved view ("B i think").
2. A piece is always worked on inside the open craft. There is no need to open a piece file
   with no craft ("no" to pieces made before a craft exists or kept as a set for several
   boats). The core keeps its rule: a piece is not a top file.
3. The server makes each tab ("i will want 'The server makes each tab'"): the names and the
   numbers of a tab come from the server, in the axes of the piece. The page does not work
   them out.
4. State (asked after he read the largest risk of this design: "should we use a state
   management helper like tau", then "yes runed first"): plain values (the selection, the
   layers, the camera, the open rows of a tab) stay in Svelte 5 rune classes, one object for
   each tab. A process with states uses the library `runed` first (`FiniteStateMachine`;
   `PersistedState` for a value that the browser keeps); XState stays in reserve for a process
   with nested or parallel states. `runed` 0.35.1 is in the page through the kit; it becomes a
   direct dependency at that exact version, so that the page holds one copy.
5. Fewer test runs ("can you stop running so much test"): a task runs the test files that
   cover its change; the whole tiers run one time, on the final tree.

## 3. Goals, non-goals, anti-goals

Goals:

- One tab for the craft, always there, and one tab for each piece that the person opens.
- In a tab of a piece: the names as the file writes them; each place in the axes of the
  piece, from its origin; one copy in the view; the files of the piece in the text card; the
  things of the piece in the tree.
- Each tab keeps its own camera, layers, selection, open rows of the tree and place in the
  text. A change of tab loses nothing.
- The tab says where the craft places the piece, and gives a way back to each copy in the
  craft.

Non-goals:

- A piece opened with no craft (decision 2).
- A tab for a part of the top file. It has no file of its own; `Isolate` stays for it.
- A split view (the craft and a piece side by side).
- The edit of the text (slice 3). The tab is read only, as the page is today.
- The poses of the joints (slice 5). A tab shows zero joint angles, as the craft tab does.
- The list of the other crafts that use the same piece file. It matters when an edit is
  possible: slice 3 takes it.

Anti-goals:

- Two truths. The numbers of a tab must be the numbers of the built craft, moved to the axes
  of the piece. A second build of the piece alone, which can differ from the craft, is not
  wanted.
- A rule of the core copied in the page or in the server (which thing belongs to a piece,
  which values a piece reads, how a name gets its side).

## 4. What exists (facts of the code on `main`; checked on bd72445, and the view tools were
merged after it at e7fa2f1 with no change of the core or of the server)

- The view tools: a view cube at the top right of the free area with a triad of the body
  axes under it (`view/cube.ts`, `view/axes.ts`), a layer "Grid and axes" on the plane z = 0
  of the body axes (`view/grid.ts`), no axes marker card. `e2e/view.spec.ts` is 1984 lines;
  its split by subject and one guard that it lacks (the fade of the grid is round in the
  material) are the first step of this slice (results of the view tools, V20).

- The core places a piece with `Move(offset, mirror)`: a point as written goes to
  `point + offset`, and the port copy then gets `y -> -y` (`craft/place.py:133-160`). So for
  the copy as written (`stbd`, or the one copy of a piece with no mirror), a place in the
  axes of the piece is the place in body axes minus the offset. A direction does not change.
  `use.<name>.frame` gives the parent frame of the piece; it does not move a position.
- The offset is not kept: it is in the private `_Build.offsets` (`craft/build.py:386`,
  `399-422`). `Craft` has no field for it.
- A final name goes back to its piece, its copy and its written name: `made_by(craft)` gives
  `Made(kind, key, file, piece, copy)`, and the written name is `Made.key[1]`
  (`craft/result.py:312-342`).
- The values: one merged map of the values of each piece and of the top file; the top file
  wins (`craft/place.py:328-364`). No function lists the values that one piece reads;
  `names_of` gives the names of one formula (`craft/formula.py:210`).
- The scene (`export/scene.py:335`) has each array in body axes at zero joint angles, under
  final names.
- The server sends `session`, `craft` (with `tree` and `things`), `scene`, one `part` for each
  part, `reference`, `job`. The page sends only `open` and `stop`. A thing carries `piece`
  and `copy`. A gate row names its part by its final name. A mirrored pair shares one measure
  job.
- The page has one selection, one set of layers and one isolation for the whole page
  (`state/selection.svelte.ts`, `state/layers.svelte.ts`). It keeps nothing across a reload.
  The text card has one tab for each file of the session.

## 5. Approaches

1. **The page filters.** A tab is page state; the tree shows the rows whose thing has this
   `piece`; the view hides the rest. Small. But the names and the numbers stay those of the
   craft (final names, body axes). Denis did not choose it.
2. **The server makes each tab, from the built craft. Chosen (decision 3).** The core keeps
   the placement of each piece. The server takes the copy as written from the built craft,
   moves each place by minus the offset, and gives the names as written. One build, one
   truth: a number in the tab is the number of the craft, moved.
3. **The server builds the piece alone.** A second build from the description of the piece,
   with a zero offset. It needs a body that the piece does not have, stand-ins for the
   servos and the frames of the top file, and a mesh plan. It is a second truth (anti-goal).
   Not chosen.
4. **A piece as its own document, with no craft.** Ruled out by decision 2.

## 6. The screen

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ [cat_mass] [aft ×]   Piece › Parts › rudder          ● all good      [Quick find  Ctrl K] │ header
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ STRUT │ Show text  Show in craft  Fit │ Loft  Lattice  Outlines │                    Text │ ribbon
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ┌ tree ───────────┐┌ rudder ──────────┐                    [cube]     ┌ text ───────────┐ │
│ │ SOURCES         ││ strut        [x] │                    [triad]    │ [aft_mass.yaml] │ │
│ │  Source files   ││ in the craft:    │        one copy, as written,  │ [aft.yaml]      │ │
│ │ PIECE aft       ││  rudder_stbd     │        in the axes of the     │ [rudder...csv]  │ │
│ │  Placement      ││  rudder_port     │        piece                  │                 │ │
│ │  Values         ││ Keys ...         │                               │                 │ │
│ │  Parts          │└──────────────────┘                               └─────────────────┘ │
│ │   rudder      ● │                                                                       │
│ │   elevator      │                                                                       │
│ │  Joints         │                                                                       │
│ │  Servos   Mass  │                                                                       │
│ │  Mesh         ✓ │                                                                       │
│ └─────────────────┘                                                                       │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ rudder  strut  aft.yaml:31     piece aft, as written     link good · WebGL2 · 0 text errors│
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### 6.1 The tabs

- The tabs are in the header, at its left, in the place of the name of the craft. The first
  tab is the craft; it has the name of the craft and no close button. Each other tab has the
  `use` name of its piece and a close button. The crumb comes after the tabs.
- A tab is one `use` entry of the top file. A piece file that two `use` entries place gives
  two tabs.
- A tab opens from: the tool `Open in tab` of the ribbon, when the selection in the craft tab
  is a piece row or a thing of a piece; a double click on a piece row of the tree; the
  button `+` at the end of the tab strip, which lists each piece of the craft (a piece with
  no part has no row in the craft tree: the list is its way in); Quick find (`Open aft in a
  tab`). If the tab is open, the page goes to it. When the selection was a thing of the piece
  (also of the port copy), the new tab has that thing selected, under its written name.
  (The first form of this design opened a tab from "the row of a piece file under `Source
  files`": that group lists the source files of the geometry, not the YAML files, so it has
  no such row.)
- The tool `Show in craft` of a piece tab goes to the craft tab and selects there the copy as
  written of the selected thing.
- With more tabs than the width holds, the strip of tabs scrolls; the active tab stays in
  sight.
- The page keeps the list of open tabs and the active one across a reload, by the path of the
  top file, in the storage of the browser (`PersistedState` of the library `runed`: Denis,
  2026-11-30, "yes runed first"). A tab whose `use` entry is no longer in the craft
  closes, and the page says so one time in the foot line.

### 6.2 What a piece tab shows

- **The tree.** The sections are `SOURCES` (the files of the piece: its YAML file, the files
  that it includes, its tables, its source files) and `PIECE <use>`, with the groups
  `Placement`, `Values`, `Parts`, `Joints`, `Servos`, `Propulsion`, `Mass`, `Sensors`, `Mesh`.
  A group with nothing in it is not shown, except `Placement`. There is no `References`
  group and no `SIMULATIONS` section: they belong to the craft.
- **The names** are the names of the file: `rudder`, `yaw`, `rake`.
- **`Placement`** is one row. Its card gives the keys of the `use` entry (`file`, `at_m`,
  `frame`, `mirror`), each with its text, its result and the file and line that hold it (the
  keys of one entry can be in two files: `cat_mass.yaml` gives `file`, `cat.yaml` gives
  `at_m` and `mirror`), the offset in body axes as a result, and the final names of each
  thing in each copy; each name is a link to the craft tab.
- **A link to a place in the top file** (a key of the `use` entry, a value of the top file)
  goes to the craft tab: it opens the text card there at that line, and selects the piece
  row or the value row when the craft tree has one. The text card of a piece tab never
  shows a file that is not of the piece.
- **`Values`** lists the values that the piece reads, each with the value in effect and the
  file that holds it:
  - a value of the piece itself;
  - a value of the top file, or of another piece file (the merged map lets a piece read
    it): its row is a link to the craft tab;
  - a value that the piece writes and the top file replaces: the row gives the value of the
    top file, which is the one in effect, and says that it replaces the text of the piece.
  A value that only the `use` entry reads (in `at_m`) is not in this list: it shows in the
  card of `Placement`, in the formula.
- **The card of a thing** gives its keys as the file writes them, and one group "In the
  craft" with its final names (`rudder_stbd`, `rudder_port`) as links. A key shows as the
  file writes it (the `at_m` of `rake` is `[0.0, 0.0, 0.05]`, from the pivot of its parent).
  A place that the server computes (a pivot, a point, the place of a point mass) is in the
  axes of the piece (the pivot of `rake` is the pivot of `yaw` plus 0.05 m in z).
- **`Mass`** lists the point masses of the piece: mass, place in the axes of the piece,
  frame. It has no totals; one line says that the totals are in the craft tab.
- **`Mesh`** and the mark of a part give the state of the copy as written. When the other
  copy has a worse state, the row has the worse mark and its card says which copy, with a
  link.
- **The view** draws the copy as written, alone, with its marks (frames, pivots, hinge
  lines, point masses, radars, propellers), in the axes of the piece. The triad under the
  cube shows the axes of the piece (they are parallel to the body axes), and its hover text
  says so: `Axes of the piece: x forward, y starboard, z down, from the origin of the piece`.
  The layers and the view tools work as in the craft tab. `Isolate` is not in a piece tab.
- **A reference** of the craft is a layer of the tab too: it is drawn moved with the piece,
  so that it lies around the copy as written as it does in the craft. It is off at the start
  in a piece tab.
- **The text card** has the files of the piece only, the piece file first.
- **The foot line** says `piece aft, as written` beside the place in the text.
- **The view tools** work as in the craft tab. The cube is at the top right of the free
  area. The layer "Grid and axes" is the plane z = 0 of the axes of the piece, with its
  lines through the origin of the piece; the three axis lines start there.
- **A craft that does not build:** the tab still has its tree from the text (as the craft tab
  does); the view says that it needs a craft that builds.
- **A text with an error, after a good picture:** as the craft tab. Today the server sends
  no old picture (a text error gives a craft message with no vessel and no scene, and the
  page drops its scene); the numbers of a piece are a part of the scene message, so a piece
  tab keeps or loses them with the scene. An old picture with its mark (P9) is for the
  editor (slice 3), for the craft and for a piece in the same way.

### 6.3 What stays one for the page

The link, the jobs and the job status card, the state chip, Quick find (it finds in the
active tab first, then in the others, and says the tab), the text errors.

## 7. How it is made

### 7.1 The core

- `Craft` keeps the placement of each piece: for each `use` name, the offset in body axes
  (three numbers), the frame, the mirror, and the copies. Public, read only.
- One function gives, for a `use` name, the names of the values that the piece reads (its
  own and those of the top file), through the formulas of its keys and of its tables.
- One function gives the scene of a piece from the scene of the craft: it keeps the things
  whose `Made.piece` is this `use` and whose copy is the copy as written, moves each place by
  minus the offset (the directions do not change), and gives the written names, the names in
  the signals too. The frame that carries the piece is outside it: the root of the scene of
  the piece is the origin of the piece.
- No new geometry: no second build, no second mesh.

### 7.2 The server (protocol 4)

- The `craft` message gets `pieces`: for each `use` entry, in the order of the file, its
  `use` name, its files, its placement, its tree (as section 6.2), and its things (keys as
  written, final names of each copy). With a craft that does not build, the tree and the
  things come from the text, with no numbers.
- The `scene` message gets, for each piece, the small numbers of its scene in the axes of
  the piece (frames, pivots, hinge ends, point masses, radars, propellers), and for each
  part of the piece the final name of the part of the craft that has its arrays.
- The arrays of a part are not sent a second time. The page draws the arrays of the copy as
  written in a group that it moves by minus the offset. This is a placement of a drawing
  from numbers that the server sent, which the page design allows.
- The page sends no new message: each piece comes with the craft. A piece is small beside
  the arrays of the parts.
- The recorded sessions of the page tests are made again.

### 7.3 The page

- The state that is one for the page today becomes one for each tab: the selection, the
  layers and the isolation, the camera, the open rows and the filter of the tree, the open
  file and the cursor of the text card. The open state of the groups of a panel stays by
  kind, for all tabs.
- The tree, the panel, the ribbon, the crumb, the view and the text card read the active
  tab. A piece tab gives them the tree, the things and the scene of its piece in the same
  form as those of the craft, so that the same components show both.
- `shownOf` stays the one rule of what is drawn and what can be picked. In a piece tab it
  gets the scene of the piece.
- A pick in a piece tab selects the thing of the piece (written name).
- A new craft from the server (a new generation) keeps each tab and, in each tab, the
  selection that still exists, by written name.

## 8. Tests, pictures and times

Each task runs the test files that cover its change, and no whole tier (decision 5). The
whole tiers run one time, on the final tree: the page tiers, the server tests, and the core
tier (the core changes in this slice). The page test tier draws in software (about 8 minutes
for one run).

- Core: for the sample catamaran, each point of the scene of the piece `aft` is the point of
  `rudder_stbd` minus the offset, and a point that the file writes as three numbers under
  the `body` of the piece has those numbers (a frame with a parent is written from the
  pivot of its parent: its pivot is the sum); the names are the written names; a piece with no
  mirror; a piece on a frame of another mirrored piece (`frame: rake_stbd`); a piece whose file
  includes another (`aft_mass.yaml`); the values that a piece reads, with one value of the top
  file read through another value.
- Server: `pieces` for a craft with no piece (an empty list, and then no tool `Open in tab`),
  with a mirrored piece, with a craft that does not build; the tree of a piece; protocol 4
  refuses a page of protocol 3.
- Page: the state of each tab is its own (a selection in one tab does not change the other);
  open, close, reload; a tab whose piece went; the view of a piece tab draws only the copy as
  written; a pick gives the written name; `Show in craft` and `Open in tab` go both ways.
- Pictures: two new standard pictures (a piece tab with a part selected; the `Placement`
  card). Denis sees them before a merge.
- Times: the open of the page (the `craft` message is larger) and a change of tab (new).
  A time more than 10 % slower than `main` is reported with its cause; it is not tuned. The
  change of tab draws its first frame in less than 100 ms on the MiniPOC (a target; a miss
  is reported).

## 9. What this changes in the page design

- Section 6: the header has the tabs in the place of the name of the craft.
- Section 8: "One selection for the whole page" becomes one selection for each tab.
- Section 9: the ribbon gets `Open in tab` (craft tab) and `Show in craft` (piece tab).
- Section 16: this slice comes before slice 3; the editor then edits in a tab.

## 10. Left to the builder

The names of the new functions and fields; the form of `pieces` in the messages; how the
page holds the state of a tab; the look of the tabs within the tokens of the page design; the
key of the stored tabs; the order of the tasks.

## 11. My calls, for Denis to check

1. A tab is a `use` entry (a piece). A part of the top file has no tab (section 3).
2. The view shows the copy as written only; the port copy is in the craft tab (section 6.2).
3. The tabs are in the header line, not in a row of their own (section 6.1).
4. `Isolate` stays in the craft tab, for each kind; a piece tab has no `Isolate`.
5. A reference shows in a piece tab, moved with the piece, off at the start.
6. The text card of a piece tab has the files of the piece only.
7. The page keeps the open tabs across a reload.
8. The list of the other crafts that use the piece file waits for the editor.
9. Each piece comes with the craft; the page asks for nothing.
10. A link to the top file goes to the craft tab; the text card of a piece tab does not open
    a file of the top (section 6.2). The other choice: the text card of the tab can open it.
11. The `Values` of a piece give the value in effect and its file; a replaced value says so
    (section 6.2).
12. The button `+` of the tab strip lists each piece of the craft (section 6.1).

## 12. Risks and what is not known

- The state of the page is one object for the whole page in many places. To make it one for
  each tab touches the tree, the panel, the ribbon, the view and the text card. This is the
  large part of the work.
- The header line at 1280 px holds the tabs, the crumb, the chip and Quick find. With three
  tabs it can be too narrow; the look task measures it.
- A piece on a moving frame: at joint angles that are not zero (slice 5), "the axes of the
  piece" need a rule. Slice 5 must give it.

## Results of the piece-tabs slice (2026-12-01)

This block is the record of the build of this design on the branch `studio-piece-tabs` (from
`main` e7fa2f1), in eight tasks of the plan
`docs/superpowers/plans/2026-11-30-studio-piece-tabs.md`: Task 1 (the view tests in three files
and the guard of the round fade), Task 2 (the core), Task 3 (the server, protocol 4), Task 4 (the
state of the page for each tab), Task 5 (the tabs, the tree, the panel and the text of a piece
tab), Task 6 (the view of a piece tab), Task 7 (the look) and Task 8 (the times, the whole tiers
one time, the documents). Each of Tasks 1 to 7 had a review; Tasks 2 to 7 each had one fix round
and a second review of the fix. The text above is the design that Denis approved, plus the
changes of commit 5f29204 (the facts of the server: the button `+`, no old picture, no `Values`
for `aft`), which he has not seen (P11). Where the build differs from it, item 4 says so. Each
number says how it was found: "measured in Task 8" (the logs are in
`~/claude-scratch/2026-11-30/studio-piece-tabs/task8/`, below `task8/`), or "reported by Task
N" (the report of that task). The records of the run (the ledger, the reports, the reviews, the
list of rulings, the pictures, the logs) are outside the repository, in
`~/claude-scratch/2026-11-30/studio-piece-tabs/` and in the folder of the run of the plan. A
final review of the whole branch came after Task 8 (P23), then one fix wave: item 8 gives them.
Items 1 to 7 give the branch before the fix wave, with the words that the fix wave corrected.

### 1. What exists

The core (`src/hydrosandbox/`; Task 2):

- `hs.craft.Placement(use, file, offset_m, frame, mirror, copies, written)`: a frozen record of
  one `use` entry. `file` is the piece file that the entry names; `offset_m` is the place of the
  origin of the piece in body axes; `frame` is the final name of the frame that carries the copy
  as written; `copies` is `("stbd", "port")`, or `()` with no mirror; `written` gives each written
  name of a frame, a servo, a shaft or a part of the piece with its final names, in the order of
  the copies.
- `Craft.placements`: one `Placement` for each `use` entry, in the order of `use`; empty with no
  piece. The offset comes from `_Build.offset` (the one evaluation of `use.<name>.at_m`).
- `hs.craft.piece_values(craft, use)`: the values that the piece writes and the values of the
  merged map that it reads (through its keys, its table cells and the formulas in effect), in the
  order of the merged values (P8).
- `hs.craft.piece_scene(scene, craft, use)` gives `hs.export.PieceScene` (`use`, `offset_m`,
  `frame`, `parts`, `frames`, `point_masses`, `radars`, `propellers`, `final`), not a `Scene`
  (P7, P9). It keeps the things of the copy as written, moves each place by minus the offset,
  and gives the written names (also in the signals). A direction does not change. The frame that
  carries the piece becomes the root `body`. A wrong `use` gives `InvalidDefinition` with the
  nearest name and the list of the pieces.
- No second build and no second mesh. `docs/interface.md` has the new names.

The server (`studio/server/hydrosandbox_studio/`; Task 3), protocol 4:

- The `craft` message has `pieces`: one entry for each `use` entry, in the order of `use`
  (`pieces.py`): `use`, `file`, `files` (the piece file first, then its includes and its tables),
  `placement` (`file`, `at_m`, `frame`, `mirror`, each with `text`, `origin`, `result`, `file`,
  `line`; `offset_m`; `copies`), `tree` (the sections `SOURCES` and `PIECE <use>`), `things` and
  `marks` (only the nodes whose other copy has a worse mark, P14). The list is empty for a craft
  with no piece. With a craft that does not build, the tree and the things come from the text and
  each result is null; there is no `Values` group then (P10).
- The ids of a piece: a thing is `piece.<use>.<id>` (`piece.aft.rudder`, `piece.aft.frames.yaw`,
  `piece.front_strut.top.values`); a node of a piece tree has the prefix `piece/<use>/`
  (`craft.piece_prefix`). Each thing of the craft has `written` and `in_piece`; each thing of a
  piece has `names` and `in_craft` (the copy as written first). A thing of a piece has no `keys`,
  except the values thing (P14). A group node that has a thing carries its `thing` id (P12). A
  group node in error carries the index of its first error in `errors` (`error`; the fix wave,
  P25).
- The `scene` message has `pieces`: for each piece `offset_m`, `frames`, `point_masses`,
  `radars` and `propellers` in the axes of the piece with the written names, and `parts` (each
  written name to the final name of the part of the craft whose arrays the page draws). The
  arrays are not sent again. The page sends no new message.
- The page of protocol 3 is refused (a test). The recorded sessions of the page tests were made
  again.

The page (`studio/web/`; Tasks 4 to 7):

- `state/tabs.svelte.ts`: `TabState` (one for each tab: `selection`, `layers` with the isolation,
  `treeOpen`, `filter`, `clicked`, `text` with the open file and the place of each file, `view`)
  and `Tabs` (`list`, `active`, `open`, `go`, `close`, `keepPieces`, `take` with the gate of P16,
  `remember`, `wire`). The browser keeps the `use` names of the open piece tabs and the id of the
  active tab (`PersistedState` of `runed` 0.35.1, a direct dependency at that exact version; key
  `studio.tabs.<folder>/<top>`), not a camera and not a selection. The session, the jobs, the
  hover, the small groups of a panel, the state chip, Quick find, F9 and the text errors stay one
  for the page.
- The tab strip (`panels/TabStrip.svelte`) is at the left of the header: the craft tab (the name
  of the craft, no close button), then a tab for each open piece (the piece icon, the `use` name,
  a close button), then the button `+` (`Open a piece in a tab`, P11), then a 1 px rule and the
  crumb. The active tab is open to the ribbon, with an accent bar on its top and a label of
  weight 600. The arrow keys, Home and End move to a tab; Delete closes a piece tab. The strip
  scrolls with the active tab in sight; a fade and a shadow show the cut edges (Task 7).
- The four ways to open a tab (P11): the tool `Open in tab` of the ribbon of the craft tab; a
  double click on a piece row of the craft tree; the list of the button `+`; Quick find
  (`Open <use> in a tab`). An open tab is not opened again: the page goes to it.
- A piece tab (`panels/tabs.ts` `pieceCraft`, `panels/tab_links.ts` `TabLinks`): the tree of the
  piece; the card of a thing with the keys of the copy as written and the group `In the craft`
  (each final name as a link to the craft tab); the card `Placement`
  (`panels/PanelPlacement.svelte`: the group `use <use>`, the group `Offset` in
  `(m, body axes)`, the group `In the craft`); `Values` with `replaces <text>`; `Mass` with the
  point masses of the piece and the line `The totals of the craft are in the craft tab.`; the
  text card with the files of the piece; the crumb `Piece › …`; the foot line
  `piece <use>, as written`; the ribbon tool `Show in craft`. Quick find finds in the active tab
  first, then in the other open tabs, with `tab <name> · ` in the hint.
- The view of a piece tab (Task 6): `view/tab_scene.ts` `sceneOfTab` is the one builder of the
  scene of a tab, with the links as data (`frameThings`, `drivers`, `craftParts`, `names`,
  `signals`, `axes`; P19). `placeArrays` moves the arrays, the hinge lines, the references and
  the outline by minus `offset_m` in one place (P20). The view draws the copy as written alone,
  in the axes of the piece; the grid and the axis lines are on the plane z = 0 of the piece, from
  its origin; the hover text of the cube is `Axes of the piece: x forward, y starboard, z down,
  from the origin of the piece`. A reference is a layer of the tab, off at the start. With no
  scene the view says `The view of a piece needs a craft that builds.`; after the fix wave,
  when the craft builds and its mesh failed, `The view of a piece needs a mesh that is good.`
  (M9).
- `e2e/view.spec.ts` is in three files (`view.spec.ts` 483 lines, `cube.spec.ts` 984,
  `grid.spec.ts` 697 after Task 1 and 700 now, with `view_helpers.ts`), with the guard of the
  round fade of the grid (V20 of the view tools): measured 0.986, bounds 0.7 to 1.26; a copy of the page with a square fade
  gives 1.571 and fails (reported by Task 1).
- `studio/web/scripts/pictures.mjs` makes two new pictures: `15-piece-tab.png` (the tab `aft`
  with `rudder` selected) and `16-placement.png` (the card `Placement`).

The standard pictures of the end of the slice, 1600 x 900, WebGL2 on the GL of the NVIDIA card:
`~/claude-scratch/2026-11-30/studio-piece-tabs/final/` (`01-open.png` to `16-placement.png`;
reported by Task 7). They are not in the repository.

### 2. The tests and their counts

The counts at the end of the view tools (`main`, item 2 of the results of the view tools): page
unit tests 493 (48 files), end-to-end steps 133 on recorded messages and 3 on a real server,
server tests 107, the core default tier 2628 passed (on `282dbc4`). The counts at the head of
this branch: page unit tests 553 (53 files), end-to-end steps 144 and 3, server tests 124, the
core default tier 2652 passed.

Each task ran only the test files that cover its change (decision 5; P1 allowed the whole unit
run of the page in a task that says so). The whole tiers ran one time, in Task 8, on `e8b5d7d`
(the tree clean: `git status` gave no changed tracked file), one at a time, each under a 6 GB
memory cap, in this order (logs in `task8/logs/`; the ledger of the runs is `task8/runs.md`):

| Tier | Result | Time |
|---|---|---|
| `npm --prefix studio/web run check` | 0 errors, 0 warnings (2134 files) | 6 s |
| `npm --prefix studio/web run lint` | all matched files use the Prettier style | 4 s |
| `npm --prefix studio/web test` (vitest) | 553 passed (53 files) | 4 s |
| `pixi run -e studio typecheck-studio` | 0 errors, 0 warnings, 0 notes | 3 s |
| `pixi run -e studio lint-studio` | all checks passed | under 1 s |
| `pixi run -e studio test-studio` | 124 passed | 102 s |
| `pixi run -e studio e2e-page` (build, `e2e`, `e2e:server`) | 144 passed (8.9 min), then 3 passed (15.6 s) | 557 s |
| `pixi run pytest -q` (the core default tier) | 2652 passed, 1 skipped, 173 deselected (the slow marks of `pyproject.toml`) | 721 s |
| `pixi run pytest -q tests/test_guide.py tests/test_readme.py`, after the documents | 29 passed, 1 deselected | 35 s |

No tier failed, so no test ran a second time. `e2e-page` builds the page into `studio/web/build`
(the folder that a studio server of the checkout serves) before its tests. Its replay part took
8.9 minutes for 144 steps (the view tools: 7.9 minutes for 133 steps on `0d4b61a`). The core
tier ran the tests of the new core functions on e8b5d7d, and the tests of the guide on the old
guide text; Step 5 ran the tests of the guide on the new text (the last row of the table). The
reason of the one skipped test was not read (`-q` does not print it). It is not new: the earlier
whole runs had the same one skip (the page design, the results of slices 1 and 2).

The focused runs of the tasks (reported by each task; each on the tree of that task):

- Task 1: the three view files, 28 passed (one call site runs for two back ends); `check` 0
  errors, `lint` clean.
- Task 2: the three core test files, 39 passed (red first: 9 failed and 1 collection error; two
  mutations, the sign of the offset and the copy, give 2 failed each); the fix round: the four
  focused files 50 passed, `test_build`, `test_place`, `test_text` 124 passed, the import
  boundary and the readme 20 passed, the server files `test_pieces` and `test_messages` 56
  passed.
- Task 3: the server files `test_pieces`, `test_messages`, `test_app` and the record tests 77
  passed; page `session protocol` 15 and `ribbon.test`, `thing.test` 43 passed; the fix round:
  the server files with `test_session` 111 passed and 1 failed (its own test read the old form of
  `marks`; fixed; it then passed alone), page 58 passed.
- Task 4: the whole unit run 506 (49 files), then 510 (50 files) in the fix round; after one
  build, 80 end-to-end steps with no change of a test body, then 24 in the fix round.
- Task 5: unit 528, then 537 in the fix round (the whole run); server 61; end to end one file at
  a time: `tabs` 7 then 9, `shell` 17, `panel` 17, `panels` 7, `ribbon` 11, `text` 14, `state`
  12, `pick` 7, `blocks` 12, `classes` 3, `pictures` 5.
- Task 6: unit 549, then the 4 files that its second commit touches, 66 passed, then 552 in the
  fix round (the whole run); end to end `tabs` 11 (the 3 new or changed steps red on the old
  build), `view` 11, `pick` 7, `grid` 6, `ribbon` 11, `panel` 17, 2 titles of `cube`.
- Task 7: unit `workbench.svelte.test.ts` and `theme.test.ts` 102, then 103; `tabs` 11, `shell`
  17, `panel` 17, `panels` 7; `pictures` 3 passed and 2 failed (the two header pictures),
  accepted after a look (in the fix round a second run gave 5 passed). The controller ran
  `shell.spec.ts -g "80 characters"` after the fix round: 2 passed.
- Not run by any task: the whole `e2e-page`, the whole server tier and the whole core tier
  (Task 8 ran them, above).

What the new tests hold (reported by each task):

- The core: the placement of the mirrored `aft` of the guide catamaran (offset (-0.765,
  0.381541, 0.069)); a point that the file writes as three numbers keeps them in the scene of
  the piece (the pivot of `rake` is the pivot of `yaw` plus (0, 0, 0.05) within 1e-12; P2); a
  piece with no mirror, a piece on `frame: rake_stbd`, a piece whose file includes another, a
  mirrored piece with no frame and no part at y = 0; the values that a piece reads, also through
  the formula in effect; a table of each field of each scene record (moved, renamed or kept);
  the refusal of a wrong `use`.
- The server: `pieces` of a craft with no piece (empty), of a mirrored piece, of a craft that
  does not build, of a piece file with only a header; the tree and the things of a piece; a
  replaced value; protocol 4 refuses a page of protocol 3.
- The page: the state of each tab is its own (a mount test of `Workbench` with two tabs, red
  without `{#key tab}`); open, close, reload; a tab whose piece went; the gate of P16; the four
  ways to open a tab; `Show in craft` and the links of `In the craft`; Quick find in the other
  tabs; the view of a piece tab draws only the copy as written (2 parts of `aft`); a pick gives
  the written name; the first fit of `aft` fills the free area (519 px against 173 px with the
  camera of the craft); the ball of `rudder_mass` on its rudder; a change of
  tab draws frames until the view of the tab is drawn, then none, and a pointer over the tabs
  and the list of `+` draw no frame; the builder of P19 against the old rules for `cat_mass` and
  the MiniPOC.

### 3. The times

All measured in Task 8, one run, interleaved with `main`. A is `main` (e7fa2f1), B the code tree
e8b5d7d (the head before the commit of these documents). The protocol changed (3 to 4) and the
core changed, so each page had the server and the core of its own tree:

- A: the page built in a git worktree of `main` (`npm ci`, `npm run build`; copied to
  `task8/build-A`), served by the server and the core of that worktree: the server ran with the
  pixi environment of the checkout and `PYTHONPATH` set to the folders `src` and `studio/server`
  of the worktree.
- B: the page that the tier `e2e-page` built from e8b5d7d into `studio/web/build`, copied to
  `task8/build-B`, served by the server and the core of the checkout. It was built with the npm
  packages installed in the checkout (`e2e-page` runs no `npm ci`); A was built after `npm ci`.
- The proof of the code of each round: the `session` message that each page received gives
  `protocol: 3` in each A round and `protocol: 4` in each B round (10 of 10 rounds;
  `task8/ab/table.txt`). The A pages show no tab, the B pages one tab or more.

The same copy of the kept results of the MiniPOC for all rounds (`task8/kept-minipoc`, copied
from the kept folder of the checkout), the measure scripts of the checkout
(`scripts/measure_workbench_page.py` and `studio/web/scripts/measure_page.mjs`, the same on
`main` and on the head), and two scratch scripts for the new measures (`task8/extra.py`,
`task8/tabs.mjs`; no measure script of the repository changed). The order of the rounds: A B B
A A B B A A B, from 08:19:04 to 08:49:47 (`task8/ab/run.log`). Each round is
`measure_workbench_page.py --runs 1` (one counted open with results kept and one with nothing
kept, each after one open that is not counted, then one page that is open), then `extra.py` on
one more page of a new server (the sizes of the messages; on B the change of tab). So each value
of A and of B is the median of 5 pages. Each server and each script ran under a 6 GB memory cap;
a headless Chrome with `--enable-gpu --ignore-gpu-blocklist --use-angle=gl`, `?gl=webgl2`, 1600 x
900. The GL renderer of each page: `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060
Ti/PCIe/SSE2, OpenGL ES 3.2)`. The kept results served each open with results kept on A and on B:
its first frame comes at 1.87 to 2.17 s, against 8.88 to 9.06 s with nothing kept.
The results: `task8/ab/<round>-<A|B>/` and `task8/ab/<round>-<A|B>-extra/`; the table:
`task8/ab/table.txt`.

| What | A, median | B, median | Change | A: rounds 1, 4, 5, 8, 9 | B: rounds 2, 3, 6, 7, 10 |
|---|---|---|---|---|---|
| Open with results kept, to the first frame with all parts and both references | 2.130 s | 1.891 s | -11.2 % | 1.955, 2.169, 2.130, 1.872, 2.160 | 1.896, 1.884, 2.157, 1.876, 1.891 |
| The same, to the `scene` message | 1.615 s | 1.624 s | +0.5 % | 1.675, 1.623, 1.601, 1.610, 1.615 | 1.626, 1.619, 1.628, 1.605, 1.624 |
| Open with nothing kept, to the same first frame | 8.968 s | 8.966 s | 0 % | 8.983, 9.061, 8.905, 8.968, 8.890 | 8.968, 9.014, 8.881, 8.963, 8.966 |
| An orbit step (50 steps on each page) | 33.3 ms | 33.3 ms | 0 % | 33.35, 33.4, 33.3, 33.3, 33.3 | 33.3, 33.35, 33.3, 33.3, 33.4 |
| A pick click to the mark of its key in the text (20 picks on each page) | 10.25 ms | 10.15 ms | -1.0 % | 10.85, 9.9, 9.15, 10.25, 10.45 | 9.8, 10.9, 10.15, 9.45, 10.35 |
| A pick with the layer "Mass and sensors" on | 10.5 ms | 9.7 ms | -7.6 % | 10.4, 10.6, 10.95, 9.8, 10.5 | 9.5, 9.55, 9.9, 10.0, 9.7 |
| A click on the row `Mass` to the frame after its marks (20 clicks) | 48.0 ms | 47.9 ms | -0.2 % | | |
| The work of the main thread in each drawn frame of an orbit, `Parts` / `Mass` | 1.0 / 1.5 ms | 1.0 / 1.4 ms | 0 / -6.7 % | | |
| The work of the input handlers of each pointer move of that orbit, `Parts` / `Mass` | 0.3 / 0.4 ms | 0.4 / 0.3 ms | **+33 %** / -25 % | 0.3, 0.3, 0.3, 0.4, 0.3 | 0.3, 0.4, 0.4, 0.4, 0.35 |
| A click that clears the selection, to the frame after its frame (5 clicks) | 21.0 ms | 20.6 ms | -1.9 % | | |
| The same, the first click of each page | 21.0 ms | 29.2 ms | **+39 %** | 21.0, 23.0, 30.3, 20.8, 20.5 | 19.9, 31.0, 29.2, 17.9, 31.1 |
| A click on the face Top / Stbd of the cube, to the frame after the last frame of the turn | 424.3 / 174.6 ms | 424.6 / 174.5 ms | 0 % | | |
| The server start, to its address line | 0.229 s | 0.227 s | -1.1 % | | |

No long task (50 ms or more) in any orbit, pick, click on `Mass`, or change of tab, on A or on
B. Four long tasks in each open with results kept, on A and on B (in all 730 and 686 ms,
medians).

The times more than 10 % slower than A, with what the data shows:

- **The work of the input handlers of a move with `Parts` (0.3 to 0.4 ms, +33 %).** The cause
  is not shown. The difference is one step of the clock of the page (0.1 ms); with `Mass` the
  change is the other way (0.4 to 0.3 ms). The view tools measured the same +33 % on this row
  (their item 3).
- **The first click that clears the selection (21.0 to 29.2 ms, +39 %).** The extra time is
  before the drawn frame starts: in each first click the drawn frame starts 4.4 to 14.6 ms after
  the click (A 4.4, 6.6, 13.7, 4.8, 4.9 ms; B 5.2, 14.4, 12.6, 5.3, 14.6 ms). The work of that
  frame is the same (A 1.7 to 2.5 ms, B 2.0 to 2.6 ms), and the next frame comes 16.6 to 16.7 ms
  later on both. This agrees with the wait for the display frame (a click falls in a frame of
  16.7 ms: three first clicks of B came late in it, one of A). The measure does not split the
  work of the click handler from that wait, so the cause is not shown.

The open with results kept is not slower on B. Its first frame comes either 8 to 40 ms after
the second reference (1.87 to 1.96 s) or 278 to 289 ms after it (2.13 to 2.17 s), on A and
on B: three rounds of A and one of B are in the late group. The `scene` message, the last part
and the references come at the same times on A and B. Why some first frames come late is not
shown.

The change of tab (new, B only; MiniPOC, the piece `aft` with its two parts; `tabs.mjs` on one
more page of each B round: the first open of the tab from the list of `+`, then 10 changes each
way by a click on a tab). The time starts at the `click` event (capture phase on the window) and
ends at the stamp that the page puts after the draw of the stage (`__studio.times.lastFrame`);
"the next frame" is the animation frame after the one that sees the stamp (the script looks for
the stamp in each animation frame).

| Change | To the first frame (median; least to most) | To the next frame after it | Frames in 1 s | Parts drawn in the first frame | Count |
|---|---|---|---|---|---|
| The craft tab to the tab `aft` | 20.1 ms (19.2 to 23.6) | 47.5 ms | 1 | 2 (`rudder_stbd`, `elevator_stbd`) | 50 |
| The tab `aft` to the craft tab | 22.2 ms (19.8 to 26.1) | 47.6 ms | 1 | 9 | 50 |
| The first open of the tab `aft` (the list of `+`) | 21.6 ms (20.6 to 23.3) | 45.1 ms | 1 | 2 | 5 |

The medians of the five pages: craft to piece 19.9 to 20.4 ms, piece to craft 21.7 to 22.6 ms. A
`performance.mark` pair (the click, and the first animation frame of the measure that sees the
drawn frame) gives 30.0 to 31.2 ms: that animation frame comes up to one display frame after the
stamp. The first frame after each change has the parts of the tab that is entered, and no other
frame comes in the next second. The target of the design (the first frame in less than 100 ms on
the MiniPOC) is met: 26.1 ms at most. The time is not split: the part of the wait for the display
frame (up to 16.7 ms) and the part of the work of the change (the part objects made again) are
not measured apart.

The size of the JSON messages of the open (bytes of the text of each websocket frame, as the page
received it; each message the same on each round within 1 B; `task8/ab/table.txt`):

| Message | A | B | Change |
|---|---|---|---|
| MiniPOC, `craft` (the first; the open sends it two times) | 101 744 | 119 135 | +17 391 (+17.1 %) |
| MiniPOC, `craft` (the second) | 101 724 | 119 115 | +17 391 (+17.1 %) |
| MiniPOC, `scene` | 4 047 | 5 114 | +1 067 (+26.4 %) |
| MiniPOC, all JSON frames of the open (until the first frame with all parts and references, then 1 s; `websocket_at_open` of `page_times.json`, median of the 5 rounds: A 226 555 to 226 557, B 262 402 to 262 408) | 226 556 | 262 405 | +35 849 (+15.8 %) |
| `cat_mass`, `craft` (the first, before its jobs end) | 63 838 | 78 960 | +15 122 (+23.7 %) |
| `cat_mass`, `craft` (the last, after its jobs) | 67 441 | 82 571 | +15 130 (+22.4 %) |
| `cat_mass`, `scene` | 3 775 | 4 913 | +1 138 (+30.1 %) |

The arrays (binary frames) do not change: 15 661 564 B at each open of the MiniPOC. The sizes of
`cat_mass` are from rounds 1 (A) and 2 (B), each on a server with an empty kept folder (its first
open builds it). Task 3 measured the `craft` message with its own script
(`task3/sizes.py`: `json.dumps` of the message, not the bytes on the link, made with an empty
kept folder): MiniPOC 95 693 B on `main` and 113 061 B after its fix round, `cat_mass` 63 811
and 78 925 B. The two methods do not give the same bytes; the growth is about the same (+17 368
against +17 391 B for the MiniPOC).

The size of the built page (the files `.js`, `.css` and `.html`; gzip at level 9; from
`page_times.json`): A 2 171 716 B (gzip 609 011 B), B 2 228 296 B (gzip 622 369 B): +56 580 B
(+2.6 %), gzip +13 358 B (+2.2 %).

The machine: one RTX 5060 Ti (16 GB, 11.5 GB free, 0 to 11 % in use at the start of each round),
shared with the desktop and the corpus server (202 MiB, idle); a studio server of the user (idle,
not used); no other heavy job of this task at the same time. The load average was 0.34 to 2.92
at the start of the rounds (`task8/ab/machine-*.txt`). Rounds 1 to 3 had 2.24 to 2.92,
and round 1 started soon after the core tier and the build of A; the cause of that load is not
shown.

### 4. What differs from the design

Found in Task 8, section by section, against the code tree `e8b5d7d` (the head before the commit
of these documents):

- Section 6.1, the ways to open a tab: the button `+` at the end of the tab strip is new (P11).
  The first form of the design opened a tab from "the row of a piece file under `Source
  files`": that group lists the source files of the geometry (the `.foil` files), so it has no
  such row. The design text above has this change (commit 5f29204); Denis did not see it.
- Section 6.1, the tabs: a piece tab has a small piece icon in front of its label (P24, Task 7).
  The design does not name it. The active tab is open to the ribbon with an accent bar on its top
  (Task 7).
- Section 6.2, the tree: the section `SOURCES` of a piece tab has the group `Source files` only
  (the source files of the geometry of the piece). The YAML files and the tables of the piece are
  in the text card, not in the tree. The design says that `SOURCES` has "its YAML file, the files
  that it includes, its tables, its source files".
- Section 6.2, `Values`: with a craft that does not build, a piece has no `Values` group (P10:
  `piece_values` needs a built craft). `piece_values` also lists a value that the piece writes
  and nothing reads (P8).
- Section 6.2, the card `Placement`: a key-row card as the other cards (Task 7): the group
  `use <use>` (each key with its text, its result after `=` when the result is not the text, its
  chip and its `file:line` as a link), the group `Offset` (`x, y, z (m, body axes)`, P22) and
  the group `In the craft` (each thing of the piece in the order of its tree, with its kind and a
  link to each copy). The links of a row of `In the craft` are not in two aligned columns (M6 of
  Task 7, item 6).
- Section 6.2, a text with an error after a good picture: there is no old picture (P10). The
  server never sends `old: true`; a text error gives a `craft` message with no vessel and no
  scene, and the page drops its scene. A piece tab keeps or loses its numbers with the scene, as
  the craft tab does. With an error in the message (of the text, the build or the mesh), the
  open tabs stay (P16, P26): a piece tab whose piece is not in the message says `The piece '<use>' is not in the craft now.`, and a piece tab
  whose error is in a file of the craft says `The text has an error: see the craft tab.` (a
  link).
- Section 6.2, the view: the objects in body axes (the arrays of the parts, the hinge lines, the
  references, the outline) are moved by minus the offset in one group; the frames and the point
  masses of a piece come from the server in the axes of the piece and are not moved (P20). The
  plan said one moved group for all.
- Section 6.2, what a piece tab does not show: the port copy; the things of the top file and of
  the other pieces; the group `References`; the totals of the mass (the disc
  of the total, the disc of the body, the rings; the result block); `Isolate` and `Open in tab`
  in the ribbon; the `Computed` row of a flap (the core gives the written name of its signal,
  `result.py` `piece_scene`; the server does not send it, `scene.py` `pieces_of`).
  The ball of a point mass keeps the size of the craft tab (item 5).
- Section 6.3, Quick find: as the design says, after the fix round of Task 5 (the active tab
  first, then the other open tabs, `tab <name> · ` in the hint).
- Section 7.1, the core: the scene of a piece is `hs.export.PieceScene`, not a `Scene` (P7), and
  the function is `hs.craft.piece_scene` (P9). The list of values is `hs.craft.piece_values`
  (P8). `Craft.placements` reads the `at_m` of each piece, so an `at_m` that cannot be worked out
  now stops the load also for a piece with no part and no frame (P15).
- Section 7.2, the server: a thing of a piece has no `keys` (the page reads the keys of the craft
  thing that `in_craft[0]` names), and `marks` holds only the nodes with a worse copy (P14). The
  rule of the server for "the tables of a piece" (`tree.py` `_tables`) is a copy of a rule of the
  core (P13, parked).
- Section 7.3, the page: the page links a thing to its item of the scene by two string rules of
  the craft (older than this slice). They are now in one builder, `view/tab_scene.ts` (P19); in a
  piece tab the links come from fields, except the owner of a signal (P21). The true cure (the
  server sends the links: Option B of P19) is parked for the editor slice.
- Section 7.3, a change of tab: the part objects of the view are made again at each change (the
  old ones are disposed). Item 3 gives the time.
- Section 8, the pictures: two new standard pictures (15 and 16), as the design says. Two
  accepted pictures of `e2e/pictures.spec.ts` changed: `header-and-ribbon` and
  `header-and-ribbon-point-mass` (the header only: the tabs, the `+`, the rule; Tasks 5 and 7).
- Section 8, the tests: an older test changed its expected value: `e2e/shell.spec.ts`, "80
  characters at 1100 px" (P17); after Task 7 the selected step of the crumb is whole again at
  1100 px.
- Section 9: the four changes of the page design are as the design says. The page design has one
  sentence for each now (sections 6, 8, 9 and 16).

### 5. Limits

These are the limits that a person can meet. The limits of slices 1 and 2 and of the view tools
stay.

- A flap has no `Computed` row in a piece tab: the core gives the written name of its signal
  (`result.py` `piece_scene`), but the server does not send it (`scene.py` `pieces_of`; M6 of
  the final review).
- A click on a piece row while a thing is selected keeps the selection (the old rule: a piece
  row selects nothing): `Open in tab` then opens the piece of the selected thing, not the piece
  of the row, and it is not there when the selected thing is not of a piece. A double click
  opens the tab of the row.
- The ball of a point mass has the same size in metres in the two tabs, so it is large against a
  single piece (about 86 px on a rudder of about 70 px chord in the picture of Task 7).
- `Drives` and the marks of a servo in a piece tab depend on the form of a signal name (P21).
- A tab of a piece that was truly deleted stays open while the craft has an error: of the text,
  the build or the mesh (P16, P26).
- At a narrow window with a very long craft name the last step of the crumb is not whole: with a
  name of 80 characters it is whole at 1100 px and cut by 25.6 px at 1280 px (P17; reported by
  Task 7).
- Each piece tab is about 23 px wider than before Task 7 (the icon, a wider close button): at
  1280 px with eight tabs (seven piece tabs) `keel_fin` is hidden by about 67 px and
  `rudder_port` is cut by 19.9 px; before Task 7 all were in sight (P24; reported by Task 7). A
  plain turn of the mouse wheel cannot reach a hidden tab; the list of `+` and the arrow keys
  can.
- A reload keeps the open tabs and the active tab, not the camera, the selection or the layers of
  a tab.
- With a YAML error in the top file a piece tab shows two lines (`The piece '<use>' is not in
  the craft now.` and `The text has an error: see the craft tab.`; reported by Task 5).
- A change of tab loses an open search and the folds of the text card (the text card is made
  again for each tab; reported by Task 4).
- In a piece tab with no scene the references are disposed and made again at the return to the
  craft tab (a cost only; reported by Task 6).
- The `references.` prefix rule of the page is still in several files, and `BODY = "top.body"`
  is still an id that the page names (older than this slice; parked with P19).
- A piece on a moving frame: at joint angles that are not zero (slice 5) "the axes of the piece"
  need a rule (section 12). The tabs show zero joint angles.

### 6. The rulings of the run

The controller made these rulings (P25 to P28 in the fix wave after the final review); Denis has
not ruled on them. Each is in the words of the list
of rulings of the run (`rulings.md` in the folder of the run of the plan), with its cost if it is
wrong. "(D)" marks a ruling that changes what the approved design says, or that Denis must see
first.

- P1: the whole unit run of the page (`npm --prefix studio/web test`, under one minute) is
  allowed where a task says so. Cost: one minute for each such run.
- P2: Task 2 checks "as written" on the three-number pivot of `rake`; `yaw` is checked through
  `yaw_stbd` minus the offset. Cost: one formula point is checked only through the craft.
- P3: did not apply (`mistake_key` has pieces).
- P4: models: implementers and task reviewers on Opus, small re-reviews on Sonnet, the look task
  and the final review on Fable (see P23). Cost: money, or a weaker task.
- P5: no approval round for the plan (Denis approved the design and said "tabs"). Cost: work on
  a plan that he would have changed.
- P6: the review of Task 1 ran on Sonnet, at the same time as Task 2. Cost: a changed test body
  that nobody saw.
- P7: `piece_scene` gives `hs.export.PieceScene`, not a `Scene`. Cost: one more record type.
- P8: `hs.craft.piece_values(craft, use)` gives the values that the piece writes and reads.
  Cost: the name; a value that nothing reads is listed.
- P9: `piece_scene` is in `hydrosandbox.craft` (`hs.craft.piece_scene(scene, craft, use)`);
  `PieceScene` stays in `export`. Cost: the name of one server call.
- P10: plan defects that server facts decided: `front_strut` for the Values test (`aft` has no
  Values); no old-picture path (the server never sends `old: true`; for the editor slice); the
  forms of the thing and node ids; no Values with no craft; the form of `placement`. Cost: none
  seen.
- P11 (D): the design said "a row of a piece file under Source files" opens a tab: there is no
  such row. A tab opens from the tool `Open in tab`, a double click on a piece row, Quick find,
  and a new `+` button at the end of the tab strip that lists each piece. Cost: one more control
  in the header, which Denis did not see in the approved design.
- P12: each group node that has a thing carries its `thing` id (`top.values` for the craft,
  `piece.<use>.top.values` for a piece); the page reads `node.thing` and no longer makes the id by
  a rule (`TOP + group` is gone). Cost: none seen.
- P13: parked: the `_tables` rule of the server (`tree.py`) is a copy of a core rule; the cure is
  in the core text pass, later. Cost: one file too many or too few in the text card of a piece
  tab.
- P14: a leaner message: a thing of a piece has no `keys` (the page reads the thing of the craft
  that `in_craft[0]` names), and `marks` only where `worse` is not null. Cost: none seen.
- P15 (D, the loader): a piece with no part and no frame whose `at_m` cannot be worked out (1/0,
  the root of a negative number, overflow) now stops the load with a Formula error. Cost: such a
  file loaded before and stops now.
- P16 (words corrected by P26): the tabs are pruned only by a `craft` message with no error at
  all: of the text, the build or the mesh (`Tabs.take`). With an error, a piece tab whose piece
  is not in the message stays open with one line in its tree card. Cost: a tab of a piece that
  is truly gone stays until the craft builds and its mesh is good.
- P17: at 1100 px with a craft name of 80 characters the selected step of the crumb was cut by
  about 34 px after the tabs came; accepted for Task 5, and the look task gave the room back (the
  step is whole at 1100 px; at 1280 px it is still cut by 25.6 px, it was 61.6). Cost: at a
  narrow window with a very long name the last step of the crumb is not whole.
- P18: the per-selection `Fit`, the layer switches of a part, `Drives`, `Mass on its frame`, the
  `Computed` of a part and the pivot of a frame were gone in a piece tab after Task 5 and came
  back in Task 6. Cost: none now (closed).
- P19: the page linked a thing to its item of the scene by two string rules of the craft, older
  than this slice, in five places. They are now in one builder (`view/tab_scene.ts`) that gives
  the scene of the active tab with the links as data. The true cure (the server sends the links:
  a server change, a new protocol, new records) is parked for the editor slice. Cost: the craft
  tab still makes the thing of a frame and the owner of a signal from the form of an id, in one
  place.
- P20: only objects in body axes (the arrays of the parts, the hinge lines, the references) are
  moved by minus the offset of the piece; the frames and the point masses of a piece come from
  the server in the axes of the piece and are not moved. The plan said one moved group for all.
  Cost: none seen (a second move would be a fault; a test checks the ball on the rudder).
- P21: in a piece tab the owner of a signal (for `Drives` and the marks of a servo) uses the same
  one rule of the craft half through `in_craft[0]`: a stated exception to P19. Reading the YAML
  keys in the page would copy a core rule. The cure is that of P19. Cost: `Drives` in a piece tab
  depends on the form of a signal name.
- P22: the card `Placement` keeps `(m, body axes)`: the place of a piece in the craft is in body
  axes. Cost: one label.
- P23: the look task was taken over by a new implementer on Opus after the first one (Fable)
  stopped at a usage limit; the final review also runs on Opus. Cost: a weaker judgement of the
  look and of the whole branch; the controller looked at each picture.
- P24: the small piece icon in front of the label of a piece tab stays: it tells a piece tab from
  the craft tab at a glance. Cost: about 18 px for each piece tab; at 1280 px with seven piece
  tabs one tab is hidden that was in sight before the look task (a fade shows it; the `+` list and
  the arrow keys reach it). Denis decides.
- P25: the fix of I1 of the final review: each group node in error carries the index of its
  first error in `errors`; the page reads it; the `group` field of an error, which no code
  reads after the fix, is deleted; the protocol stays 4; the records are made again.
  Cost: page and server code changed after the whole tiers of Task 8, so the server tier and the
  page end-to-end tier run one more time; the core tier does not run again (no change in
  `src/`).
- P26: the gate of P16 stays; its words change: the tabs are pruned only by a `craft` message
  with no error at all (text, build or mesh). Cost: the tab of a piece that went stays open
  until the craft builds and its mesh is good.
- P27: `Tabs.remember` gives no result. Cost: when another top file is opened, the piece tabs of
  the last one close with no line in the foot (they come back with their craft). Review Focus 4
  of the plan has one case less (no foot line for another top file).
- P28: the fix wave took I1, M1, M2, M3, M4, M5, M7, M8, M9; M6 (the server sends the links and
  the written signal of a flap: Option B of P19), M10, M11, M12 wait. Cost: after the merge
  Option B needs a new protocol number and a record run.
- P29: no second fix wave. The four document items of the re-review of the fix wave (N1, N4,
  N5, N6) are in the last commit of documents, which the controller wrote, with the line of the
  whole tiers. N2 and N3 wait (item 8). Cost: two fields with no reader in a private record of
  the server until the next slice; the F8 wiring in a piece tab is held only by a unit test of
  the class; the document edits of the controller had no review.

Denis has ruled on none of P25 to P29.

### 7. What waits for Denis

1. The merge of `studio-piece-tabs`. He sees the pictures first: `final/15-piece-tab.png`,
   `final/16-placement.png`, and the header in each other picture of `final/`.
2. The rulings marked (D): P11 (the button `+`) and P15 (the loader stops on an `at_m` that
   cannot be worked out). The other rulings of item 6 wait for his check too; (D) first.
3. `In the craft` of the card `Placement` (M6 of Task 7): the longest row needs 411 px in a card
   of 314 px, so two aligned link columns do not fit at the default width. The three options of
   Task 7: (a) each row on two lines, the links in two aligned columns under the name (about
   130 px more height for seven rows); (b) a wider default card, 437 px or more; (c) as now (the
   port column lines up at the right; a row that has no room puts its links on a second line).
   Built: (c).
4. The piece icon of a piece tab (P24): about 18 px for each piece tab (with the close button 4 px
   wider, about 23 px). Measured by Task 7 at 1280 px with eight tabs: `keel_fin` is hidden by
   about 67 px and `rudder_port` is cut by 19.9 px; before Task 7 all were in sight. Keep it, or
   drop it (the head `PIECE`, the crumb and the
   foot line still say it)?
5. The ball of a point mass in a piece tab: about 86 px on a rudder of about 70 px chord. Keep
   the scale of the craft, or scale it by the size of the piece?
6. Option B of P19 (and of P21): the server sends the links of the scene (the thing of each
   frame, the servo or the shaft of each signal, the written signal of a flap). It is a server
   change and new records. Before the merge it needs no new protocol number (protocol 4 is new
   on this branch); after the merge it needs one (M6 of the final review, P28). Parked for the
   editor slice.
7. The two other questions of Task 7 for him (`task-7-report.md`, item 12): the close sign of a
   tab that is not active (light at rest now, or hidden until a hover or a focus), and the line
   `The text has an error: see the craft tab.` (a link in the accent with the fault sign now, or
   muted words).

### 8. The final review and the fix wave

The final review read the whole branch at 7cb2ef3 (`final-review.md` in the folder of the run of
the plan). Verdict: ready after fixes. 0 Critical, 1 Important, 12 Minor.

What the fix wave fixed (P25 to P28). I1, M5, M7, M8 and M9 each have a test that was written
first and that failed before the fix. M1 and M4 have guard tests that pass also before the wave.
M2 and M3 have no new test.

- I1: in a piece tab a click on a group with a fault of the text showed no fault, or the fault
  of another file. Now each group node in error carries the index of its first error in
  `errors` (in the craft tree and in each piece tree; an error under `use.<use>` goes to the
  `Placement` of that piece). The page reads that index (`text/faults.ts`); the lookup by
  `group` and its fallback are gone. Then no code read the `group` field of an error, so it
  is deleted (`CraftError` has no `group`; the server keeps its own rule to mark the group
  nodes). The protocol stays 4. The records were made again: the JSON of `cat`, `cat_mass`
  (both files), `minipoc` and `mistake_key` changed (the field `error` of the nodes; in
  `mistake_key` also no `group` on its error); no `.bin` frame changed.
- M1: the words of the gate of P16 (P26). M2: `Tabs.remember` gives no result (P27).
- M3: three false comments. M4: a test holds the stop of the load of P15 (a piece with only
  values, `at_m: [0, 1/0, 0]`: a `Formula` error at `use.only.at_m.1`); no change in `src/`.
- M5: in a piece tab the card of a part shows the jobs of its copy as written.
- M7: `Show in craft` is in the ribbon only when the selected thing has a copy in the craft.
- M8: in a piece tab, F8 and the switch `Text` of the ribbon on a value whose value in effect is
  in the top file go to the craft tab at its line (`TabLinks.goToSelected`), as the table of the
  card does.
- M9: a piece tab of a craft that builds and whose mesh failed says `The view of a piece needs
  a mesh that is good.`.

What waits (P28):

- M6: the server does not send the written signal of a flap nor the links of the scene (Option
  B of P19); before the merge that is a field and a record run, after it a new protocol too.
- M10: a new piece tab before its scene says `needs a craft that builds` for a moment.
- M11: the page splits the check rows of each copy again (`pieceCraft`), as the server does.
- M12: one test of Task 4 cannot fail; no test of the place of a hinge line in a piece tab.

The focused runs of the fix wave are in `final-fix-report.md` (the folder of the run of the
plan); the page unit tests are 559 now (53 files). The counts to expect in the whole tiers:
end-to-end steps 145 on recorded messages (144 + 1) and 3 on a real server, server tests 126
(124 + 2). The core default tier has one test more than item 2 gives (M4); by P25 it does not
run again.

Whole tiers after the fix wave, one time each, on the code tree `6439776` (tracked tree clean,
each under the 6 GB cap): `pixi run -e studio test-studio` gave `126 passed in 101.56s`;
`pixi run -e studio e2e-page` gave `145 passed (8.9m)` on recorded messages, then `3 passed
(15.5s)` on a real server. The counts are the expected ones. The core default tier did not run
again (P25).

The re-review of the fix wave (`final-rereview.md`): ready, 0 Critical, 0 Important, 6 Minor.
Each item of the wave is fixed as ruled. Four Minor items were words of the documents and are
fixed in this commit (P29). What waits from it:

- N2: the fields `groups` and `whole` of the record `Failed` (`tree.py` of the server) have no
  reader after the wave.
- N3: no test fails if the F8 wiring of M8 in the page goes back (the unit test checks the
  class `TabLinks`; no end-to-end step presses F8 on a value of the top file in a piece tab).
- Not proved end to end: a run in which a real server gives the index for a real fault in a
  piece file and the page opens it (the server half and the page half each have their tests);
  no page test clicks `Placement` in error.
- Seen in that review, older than the wave, a reading that was not run: when the craft builds
  and its mesh fails, the tree card of a piece tab says `The text has an error: see the craft
  tab.`, and a click on the Mesh of the piece in error shows nothing.
