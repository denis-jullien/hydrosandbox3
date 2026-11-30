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
