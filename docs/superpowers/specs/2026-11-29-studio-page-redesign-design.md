# The studio page, second design: the path tree and the screen that follows the selection

Status: approved by Denis on 2026-11-29.

This design follows the rules of `2026-11-28-studio-principles.md` (P1 to P16) and cites them
by number. It changes parts of `2026-11-28-studio-workbench-design.md` ("the workbench
design"); section 17 says which parts. The format of a craft is in `docs/write-a-craft.md`.

## 1. Intent and the reason

Step 1 of the page is built and merged (`main` 0baebd2). It works: the tree, the 3-D view, the
layers, the references, the pick and a read-only text. Its look is plain and its screen shows
many things at one time. Denis: "i want to vastly improve the ui/ ux, main inspiration being
starccm+ and simscale".

A second session of 2026-11-29 made HTML mockups and a hand-off file
(`~/claude-scratch/2026-11-29/studio-mockups/`). Denis on the main mockup `craft.html`: the
"look is ok but content is a bit of a mess", and it does "not match previous or ideal workflow
and is confusing". The measured cause: its tree has the order of the keys of the file (Values,
Body, Servos, Frames, Parts, Pieces, then Sources and References), its ribbon shows each tool
group at all times, and its text pane is always open.

This design sets the screen again:

- The tree is the path of the work, from the sources to a craft that is checked.
- The selection decides what the screen shows: the panel, the tools, the marks in the view.
- The screen shows one thing at a time.

The hand-off file is not a source for the builder. It says "no Svelte code yet", which is not
true, and it does not agree with the workbench design. This design is the one source. The
mockups stay as pictures of a look.

## 2. Decisions of Denis (2026-11-29)

1. The inspiration is STAR-CCM+ and SimScale.
2. `craft.html` is one input beside the others. Its look is accepted. Its content and its
   workflow are not.
3. The path tree of section 7, in three sections (Sources, Craft, Simulations): "look good".
4. From the second session (memory `studio-ui-direction-2026-11-29`): the 3-D view fills the
   window and the cards float over it; there is no mode switch, the selection picks the
   workspace; the tree is clean (section headers with a chevron and `+`, icon rows, indent
   guides, a status mark only where it is needed, no text at the right); a check against the
   reference is not a place, it belongs to the definition of the geometry; no stage rail; a
   live edit stays pending until "Keep in file"; live simulation comes later in the same page.
5. The mass: "i wanted to put rudder mass, so would be useful to have resulting cg".
6. The way to build: change the built page in place, slice by slice (approach A of section 5),
   in the order of section 16: "ok".
7. The controls come from `shadcn-svelte`, with Tailwind (section 14): "ok for shadcn". This
   changes decision 10 of the workbench design: `@svgrid/grid` stays for the table of a CSV
   file only.
8. The mass of the MiniPOC body (71.1 kg, `craft_mass_kg`) is the mass of the whole craft.

## 3. Goals, non-goals, anti-goals

Goals:

- R1. The tree is the path. A person reads from top to bottom what is to do and how far the
  work is (P16).
- R2. One selection sets the panel, the tools of the ribbon, the marks of the view and the
  dock (P5).
- R3. One thing at a time. The panel holds only the selected thing. The text is closed until
  the person opens it.
- R4. The look has the density and the calm of SimScale, with the light look of `craft.html`.
- R5. The mass items, the propellers and the radars are in the tree and are drawn. The core
  computes the resulting mass, centre of gravity and inertia; the page shows them (P3).
- R6. Each slice ends with pictures that Denis accepts. The pictures are kept and the next
  slice is compared with them.
- R7. All that step 1 does stays, with its time targets (section 15).

Non-goals of this design:

- The content of Trim and of Fly. Their place is kept (section 6); each gets its own design.
- Stations proposed from the reference, and the reverse distance ("not seen"). They are new
  functions of the core and get their own design.
- Handles in the 3-D view (slice 2 of the principles).
- A dark look. The colours are tokens, so a dark look can come later.
- A mass key on a foil or a strut. Today a mass is a part of the kind `point_mass`. A new key
  is a change of the file format with its own small design.
- The desktop shell.

Anti-goals: those of the principles, and five of this design:

- A rule of the core that is written a second time in the page.
- A mode switch or a stage rail.
- A tick that the core did not compute.
- A control that does nothing yet (a tool or a `+` of a later slice is not shown).
- The default look of a component kit, and a static mockup that lives beside the real page.

## 4. What exists

- The page, `studio/web/` (SvelteKit 3.4.1, Svelte 5, three 0.187.0): about 11 000 lines in
  `src/lib/`. `link/` (the messages and the session), `state/` (selection, layers, text),
  `view/` (the 3-D view, the pick, the camera) and `text/` (CodeMirror) stay. `panels/` (the
  layout and the panels), `blocks/` (seven thin wrappers of `@svgrid/grid`, 469 lines) and
  `theme.css` change.
- Tests: 184 unit tests, 30 end-to-end steps on recorded messages, 2 on a real server.
- The server builds the tree (`studio/server/hydrosandbox_studio/tree.py`): seven steps
  `Sources, References, Values, Parts, Frames, Mesh, Checks`. The keys `body`, `servos` and
  `shafts` are under `Parts`. The page has no copy of this table.
- The `scene` message has the frames, the propellers and the parts with a loft (foil, strut,
  pod). It has no point mass, no radar and no centre of gravity.
- The core: `hydrosandbox.sim.statics.masses(vessel, angles)` gives the rigid body and each
  point mass at its place for joint angles; `hydrosandbox.sim.body.mass_matrix_of` gives the
  mass matrix about the body origin. No function gives the total mass, the total centre of
  gravity and the inertia about it by name.
- A thing of the `craft` message has its keys with an origin and, for a formula, a result
  (`Thing.keys`). The panel of step 1 shows them. The body (the key `body`) is not a thing
  today; slice 2 makes it one.
- The look today: a dark view ground (`#3a4350`), white panels, the part colours of the
  "light" scheme of Paul Tol, which is made for a dark ground.

## 5. Approaches

- **A. Change the built page in place, slice by slice.** The view, the link and the selection
  stay with their tests. The first slice replaces the whole shell at one time, so the page is
  never half old. Chosen by Denis.
- **B. A new shell beside the old one, then move each feature.** A clean start, but two shells
  live side by side for weeks, and the style rule of the project (a change deletes the old
  surface in the same commit) exists to stop that.
- **C. Write the page again from the mockup code.** Not taken: it loses the tested view, and
  the mockup computes sample numbers in the page (against P3).

## 6. The screen

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│ minipoc   Craft › Parts › aft › rudder_port        ● 1 not good     [Quick find  Ctrl K] │ header
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ STRUT │ Show text  Isolate  Fit │ Loft  Lattice  Outlines  Frames │                 Text │ ribbon
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ┌ tree ───────────┐┌ rudder_port ─────┐   [fit][top][side][front][3/4][persp|ortho]      │
│ │ SOURCES         ││ strut        [x] │   [layers]                                       │
│ │  References     ││ Identity         │                                                  │
│ │  Source files   ││  kind   strut    │                                    ┌ text ─────┐ │
│ │ CRAFT           ││  frame  aft_rake │            the 3-D view            │ closed    │ │
│ │  Values         ││ Stations         │                                    │ until it  │ │
│ │  Parts          ││  5 rows          │                                    │ is opened │ │
│ │   aft           ││ Against the ref. │                                    └───────────┘ │
│ │    rudder_port ●││  ...             │                                                  │
│ │  Joints         │└──────────────────┘                                                  │
│ │  Servos         │                                                                      │
│ │  Propulsion     │                                                                      │
│ │  Mass           │                                                                      │
│ │  Sensors        │                       ┌ legend, or the dock of a run ┐               │
│ │  Mesh         ✓ │                       └──────────────────────────────┘      x fwd    │
│ └─────────────────┘                                                           y stbd     │
│ ┌ Job status ─────┐                                                           z down     │
│ └─────────────────┘                                                                      │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ rudder_port  strut  aft.yaml:31                         link good · WebGPU · 0 text errors│ foot line
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

The areas:

- **Header**, one line. The name of the craft. The crumb: the path of the selection in the
  tree; each step of it is a link. The state chip (section 11). Quick find. The piece-tabs
  slice puts the tabs in the place of the name of the craft: the craft tab and a tab for each
  open piece (`2026-11-30-studio-piece-tabs-design.md`, section 6.1).
- **Ribbon**, one row under the header. At its left, the kind of the selected thing. Then the
  tools of that kind in groups, each an icon with a label (section 9). At its right, the
  switch of the text card. The header and the ribbon are solid bars. All other areas float
  over the view.
- **Tree card**, at the left (section 7).
- **Panel card**, beside the tree, only when a thing or a group is selected (section 8). Its
  close button clears the selection.
- **View tools**, at the top centre of the free area: fit, the views, the projection, and one
  button that opens the layers (section 10).
- **Text card**, at the right, closed by default (section 12).
- **Job status card**, at the foot left: one line when it is small ("2 jobs, 1 runs"), the
  list of jobs with their stop buttons when it is open. It replaces the job strip at the foot
  centre (ruling P20 of step 1).
- **Foot centre**: the legend when the lofts are coloured by a quantity (slice 4), and the
  dock of plots when a run is selected (a later design). It is empty in slices 1 to 3.
- **Axes marker**, at the foot right, with the names of the body axes (P13). It is smaller
  than today (today 270 x 128 px). The view-tools slice replaced it by a small triad of the
  body axes under the view cube (`2026-11-30-studio-view-tools-design.md`, section 4).
- **Foot line**, one line: at the left the selected thing, its kind and its place in the text;
  at the right the state of the link, the back end of the view and the count of text errors.
  The band lines of step 1 (`connecting to the server`, `no link`, `old: the text has N
  errors`) show in the header, at the place of the state chip, in the fault colour with a
  sign. An old picture always has its mark (P9).

Rules that stay from the workbench design 9.1: the camera knows the free area; a pick does
not go through a card; the cards are not transparent; text is 13 px or more; the contrast
meets WCAG AA; a colour is never the only signal; each button has a label, or an icon with a
label. One key (F9) hides all cards.

Each card can be made small (its title only) and its width can be changed. Its place is fixed.

## 7. The tree is the path

### 7.1 The sections and the groups

The server builds this list. The page has no copy of it.

```
SOURCES
  References       each CAD file to measure against, with its groups below it
  Source files     the files that parts are made from (the keys `sources`, `axes`)
CRAFT
  Values           the names and formulas (the key `values`)
  Parts            foil, strut, pod: what meets the water. A piece is a row with its copies.
  Joints           the tree of frames; a frame with a joint, and a frame with none
  Servos           each servo (the key `servos`)
  Propulsion       shafts and propellers
  Mass             the body, then each point mass
  Sensors          each radar
  Mesh             the plan, and the gates below it
SIMULATIONS        not shown until the design of Trim gives it content
```

- The order is the order of the work: bring the sources, give the numbers, make the parts and
  check each against the CAD, then the joints, then what the parts carry, then the mesh.
- In the file, a propeller, a point mass and a radar are all under `parts`. The tree groups
  them by what they do. The crumb and the panel show the true key (`parts.radar_port`).
- A flap is a row below its foil (7.4 says what it selects).
- The step `Checks` of step 1 is not a row any more. Its rows go to two places:
  - A gate of the mesh: one row below `Mesh` for each gate name, with the worst mark of that
    gate on all parts (the MiniPOC has 8 gate names and 65 gate rows today; the tree gets 8).
  - A measure of a part (today the rows `source_position`: a part against its source): no row
    in the tree. It is in the mark of the part and in the panel of the part.
- The state chip of the header counts all that is not good (section 11).
- A group with no thing (a craft with no radar) is not shown.

### 7.2 A row

- An icon for the kind, then the name. No count and no note at the right. The note of a row
  (today "piece aft.yaml", "value ..., limit ...") is in its hover text and in the panel.
- A mark, only when there is something to say:

| State of the core | Mark | Word in the hover text |
|---|---|---|
| a check of this thing ran and is good | green tick | checked |
| a fault | red sign `!` | the message of the core |
| a job on this thing waits or runs | a turning ring | waits, runs |
| a check did not run or its result is missing | a hollow ring | not checked |
| the thing has no check | no mark | |

- The mark of a group is the worst mark of its rows.
- The server gives the mark of each row. The rule of slice 1: the mark of a thing is the worst
  state of the rows of `checks` whose `thing` is that thing, as the server computes them
  today; `Mesh` takes its own state and the states of the gates. A rule that makes a part
  "checked" from its distance to the reference (a share within the tolerance) does not exist
  in the core today. It is a question of slice 4, not of this design.
- A `+` on a group adds a thing of that group. It comes with the editor (slice 3), not before.
- Section headers: a chevron and the name. Indent guides between the rows.
- The filter box of step 1 stays at the top of the tree.
- A row of a mirrored piece stays as today: the piece is a row, and each copy is a row below
  it (`rudder_stbd`, `rudder_port`).

### 7.3 What the server sends

Each node of `tree` in the `craft` message gets two more fields: `icon` (the kind of the row:
`section`, `group`, or the kind of the thing) and `mark` (one of `checked`, `fault`, `busy`,
`unchecked`, or null). `count` and `note` stay; the page uses them for the hover text and the
panel. A group node gets a key that the selection can hold (7.4). The protocol number goes up.

### 7.4 A group can be selected

Today the selection is the key of a thing. This design adds three forms. The server gives the
key of each row; the page does not make keys.

- **A group.** Each group row can be selected. The selection is the key of the group. The
  panel shows the table of the group (section 8).
- **A gate.** A gate row below `Mesh` can be selected. The selection is the key of the gate.
- **A place inside a thing.** The selection is a thing and a key path inside it. A flap row
  selects its foil with the path of that flap. The panel is the panel of the foil with the
  group of that flap open; the view marks the hinge line of that flap; the crumb ends with
  the flap. The row of a station (slice 3) uses the same form.

A section header (SOURCES, CRAFT) opens and closes; it is not selected.

## 8. What the selection shows

One selection for the whole page (workbench design 9.3). This table is the whole of the
"workspace": no other state picks what the screen shows. The piece-tabs slice makes it one
selection for each tab (`2026-11-30-studio-piece-tabs-design.md`, section 7.3).

| Selected | Panel | View |
|---|---|---|
| nothing | no panel | the craft as the layers say |
| a reference | its file, its groups with a switch each, its notes | the reference is shown, also when its layer is off |
| a source file | its path, what is made from it | no change |
| `Values` | the table of values: name, text, result | no change |
| a part (foil, strut, pod) | Identity; Stations (the count; the table in slice 3); Flaps; Against the reference (slice 4); Mass on its frame (slice 2); Computed | the part has its outline; its own layers apply |
| a frame or a joint | parent, pivot, axis, servo, limits; the slider (slice 5) | the pivot, the axis and the arc are drawn |
| a servo | its keys; what it drives, as links | the joints or flaps it drives are marked |
| a propeller or a shaft | its keys | the disc and the axis are drawn (slice 2) |
| `Mass`, the body, a point mass | the ledger (section 13) | the mass marks; the lofts are faint |
| a radar | position, beam direction, frame | the puck and the beam line (slice 2) |
| a flap | the panel of its foil, with the group of this flap open | the hinge line of this flap is marked |
| `Mesh` | the plan; one row for each gate name with its worst state | the lattice is shown |
| a gate | one row for each part: value, limit, state; a row is a link to the part | the lattice is shown |
| another group (`References`, `Source files`, `Parts`, `Joints`, `Servos`, `Propulsion`, `Sensors`) | one row for each thing of the group: name, kind, frame, mark; a row is a link to the thing | no change; Fit fits the things of the group |

Rules:

- A selected thing is always drawn, with the marks of its kind, whatever the layers say. The
  layers set what else is drawn.
- When the selected thing has no loft (a mass, a radar, a frame), the lofts are drawn faint, so
  that the marks read.
- A selected group puts no outline on its things: the view stays as it is. Only `Mass` and
  `Mesh` change what is drawn.
- The panel shows the keys that the kind of the thing takes, the defaults too, marked (P11).
  Each row is: the key as the file writes it (`mass_kg`: the unit is in the name), the value,
  and the origin of the number as a small chip (typed, formula, file, default, computed; P6).
  A formula shows its result beside it. The server sends all of this today (`Thing.keys`);
  its origin `source` shows as the chip "file". There is no separate unit: the key table of
  the core has none, and the page does not split a key name (P3).
- The panel is read-only until the editor (slice 3).
- A copy of a mirrored piece says which copy it is, and gives the line of the piece as a link.
- The groups of a panel can be made small. The panel keeps which groups are small, by kind.
- The foot of the panel shows the jobs of this thing and their state.

## 9. The ribbon

The ribbon shows the tools of the selected kind and no other tool. A tool is in the ribbon
from the slice that builds it. In slice 1 the tools are the actions and the switches that
step 1 has:

| Selected | Tools in slice 1 |
|---|---|
| nothing | none (the ribbon shows the name of the craft and the text switch) |
| a part | Show text, Isolate, Fit; the switches of its own layers (loft, lattice, section outlines, hinge lines) |
| a reference | Show text, Isolate, Fit |
| a frame, a servo, another thing | Show text, Fit |
| a group | Fit |

Later slices add tools at the kind they belong to: the mass marks (2); the station table, the
flap and the `+` actions (3); the distance colours and the cut (4); zero, least, most and the
ghost (5). The actions of the panel of step 1 (Show text, Isolate, Fit) move to the ribbon; the
panel has no buttons of its own for them. No action is only in a context menu (P16). The
piece-tabs slice adds `Open in tab` (a thing of a piece, or a piece row, in the craft tab) and
`Show in craft` (a thing in a piece tab); a piece tab has no Isolate
(`2026-11-30-studio-piece-tabs-design.md`, sections 6.1 and 6.2).

Each tool has a name and a text form where the core has one (P12). Quick find (Ctrl K) lists
each row of the tree and each tool by name, and runs or selects it.

## 10. The view tools and the layers

- The camera tools of step 1 stay in one bar at the top centre of the free area.
- The layers card of step 1 (a large card at the foot left) becomes a small card that opens
  from one button of that bar. It holds the layers of all parts and the references.
- The layers of one part ("only rudder_port" today) are switches in the ribbon when that part
  is selected.
- Scenes (workbench design 9.8) stay for a later slice.
- The view cube, the grid and the axis lines are in their own design:
  `2026-11-30-studio-view-tools-design.md` (the bar keeps its buttons; the 3/4 view moved by
  12 degrees to the corner of the cube).

## 11. The state chip and the list of what is not good (P9)

- The chip in the header says "all good" with a tick, or "N not good" with a sign. It counts
  the errors of the text, the gates that failed, the checks that failed, and the checks that
  wait or are missing.
- A click opens a list: one row for each, with its value and its limit. A row is a link to its
  thing and, for an error of the text, to its line.
- The chip and the list replace the panel "Checks" of the workbench design 9.9 and the step
  `Checks` of the tree.

## 12. The text card

- Closed by default. It opens with the switch in the ribbon, with one key, and with "Show
  text". It opens at the lines of the selected thing.
- A fault opens it. When the text gets an error, the card opens at the first error, with no
  click, as in step 1 (P9). A click on a row with a fault, or on a row of the list of the
  state chip, opens it at that line. A person who closes the card while the fault stays is not
  given it again for the same errors; the header keeps the fault line.
- Open, it is the text panel of step 1: tabs for the files, the marks, the search.
- The editor of the workbench design 9.4 comes in slice 3, in this card.
- The origin of a number shows in the panel. In the text, only the result of a formula shows
  beside it (9.4). The mockup put a chip on each line of the text; this design does not.

## 13. Mass, propulsion and sensors (slice 2)

### 13.1 What the core gives

- The `scene` gets the point masses (name, mass, place, frame) and the radars (name, place,
  beam direction, frame). The body gets its mass, its centre of gravity and its inertia.
- One new function of the core gives the totals for joint angles: the total mass, the total
  centre of gravity, the inertia about that centre, its three principal axes and the radius of
  gyration about each. It reads them from the mass matrix that the simulator uses
  (`mass_matrix_of` of the loads of `statics.masses`), so the page and the simulator cannot
  disagree. This is no new physics: it reads numbers that the core has.
- A test checks the totals against a case with a known answer (a body and one point mass).
- In slice 2 the totals are for zero angles. In slice 5 they follow the sliders.

### 13.2 What the view draws

| Thing | Drawing | Number beside it |
|---|---|---|
| the total centre of gravity | a disc in four quarters | the total mass |
| the body alone | a smaller hollow disc, only when it is not at the total | none |
| the inertia | three thin rings through the total centre of gravity, one about each principal axis, each with the radius of gyration about that axis | the three radii, in the panel |
| a point mass | a small ball at its place; its volume is in proportion to its mass | its mass |
| a radar | a small puck and a thin line along its beam direction | none |
| a propeller | a disc of its diameter on its axis | none |

- A ring of radius k about an axis is exact: a hoop of that radius with all the mass has the
  same inertia about that axis.
- A radar has no beam cone: the file has a position and a direction, and no beam angle.
- Each mark moves with its frame and can be picked. A pick selects its row.
- One layer, "Mass and sensors", keeps the marks on. They are always on for a selected mass
  item, radar or propeller (section 8).

### 13.3 The Mass panel

- One row for the body and one for each point mass: mass, place, frame.
- A result row: total mass, total centre of gravity, inertia about it, the radii of gyration.
- One line of text says: "The total is the body plus the point masses. If the mass of the body
  is the mass of the whole craft, take each item out of it." This is the case of the MiniPOC
  (decision 8): a rudder mass that is added as a point mass must come out of the mass of the
  body, and the centre of gravity and the inertia of the body change with it. The page gives
  no tool for this in slice 2; the person changes the numbers of the body in the text.
- The mass of a rudder is a part of the kind `point_mass` on the frame of the rudder, written
  one time in the piece file; the mirror gives both copies. The panel of a part lists the mass
  items on the frame of that part.
- A point mass has no inertia of its own. The panel says so.

## 14. The blocks and the packages

Decided by Denis on 2026-11-29 (decision 7 of section 2). The icon set, the plot package and
the versions are calls of this design.

| Need | Package | Version read on 2026-11-29 | From slice |
|---|---|---|---|
| buttons, switches, tabs, tooltips, popovers, menus, selects, dialogs, the command list | `shadcn-svelte` (its components are copied into the repository), on `bits-ui`, with `tailwindcss` and `@tailwindcss/vite` | 1.8.2, 2.22.0, 4.3.5 | 1 |
| icons | `@lucide/svelte` | 1.84.0 | 1 |
| the table of a CSV file | `@svgrid/grid` (stays) | 3.0.40 | 3 |
| live plots | `uplot` | 1.6.32 | with Fly |

- The stated needs of these packages fit Svelte 5.59 and Vite 8 (read on the npm registry).
  No one of them is tried in the page.
- This changes decision 10 of the workbench design (svgrid for all blocks) and ruling K2 of
  step 1 (no Tailwind).
- The reasons: the code of the components is ours, so a new version of a library cannot break
  the page (`@svgrid/grid` is five months old and gets about one version each day); the hard
  parts (the keys and the focus of a menu, a popover, a dialog) come ready.
- The page still uses each block through `src/lib/blocks/`, one file for each block. Each
  version is pinned.
- The tree: `shadcn-svelte` has no tree. The builder tries first to give the look of 7.2 to
  `SvTree` behind `blocks/Tree.svelte`. If it cannot take the look, the tree is a component of
  our own, and the results say which one it is.
- The icons of a foil, a strut, a pod, a propeller, a radar, a point mass, a joint, a flap and
  the centre of gravity are not in an icon set. They are ours to draw, as SVG, in one folder.
- The fallback, if the trial of section 19 fails: the controls stay on `@svgrid/grid` with our
  own CSS, the menus and popovers are the blocks of `@svgrid/grid`, and Denis is told before
  the slice goes on.

## 15. The look, the pictures and the tests

The look:

- The reference pictures are in `~/claude-scratch/2026-11-29/studio-redesign/references/`:
  three of SimScale, one of SolidCraft, one of PhysCAD, the mockup (`mockup-craft-look.png`)
  and the page of step 1. They are not in the repository (they show products of other
  companies).
- A light view ground, white cards with a thin border and a soft shadow, one accent colour.
- Density: text of 13 px, a row of about 28 px, a tree card of about 260 px, a panel card of
  about 340 px. The sizes are tokens in `theme.css`.
- The colours of the parts are chosen again for a light ground: a scheme that stays distinct
  for a person with a colour vision deficiency (as today, a scheme of Paul Tol), each colour
  with a contrast of 3:1 or more on the ground. The ghost of a reference and the outline of a
  selection are chosen again too.
- The font is in the repository; the page loads nothing from the network (P14).
- The builder uses the skill `frontend-design` at the start of slice 1 for the type, the
  colours and the spacing, and the result is shown to Denis as pictures before the other
  tasks of the slice.

The pictures:

- One script takes a fixed list of pictures of the page (1600 x 900, the GL of the GPU): the
  open craft, a selected part, a selected reference, a group, a fault in the text, the open
  text, the open list of the state chip, the small window (1280 x 800).
- The pictures go to `~/claude-scratch/<date>/studio-redesign/<slice>/` and to Denis.
- For the tests, Playwright compares pictures of the cards with the 3-D view masked (the
  pixels of the view change with the GPU). The accepted pictures of the cards are in the
  repository.

The tests:

- The unit tests and the end-to-end steps of step 1 pass, or change in the same commit as the
  surface that they test.
- The time targets of the workbench design section 4 stay. The times of step 1 are measured
  again at the end of slice 1 with `scripts/measure_workbench_page.py` (step 1: open with
  results kept 2.12 s, an orbit step 33.4 ms, a pick to its mark 8.0 ms).
- The contrast of each text colour is checked in a browser at the end of each slice.

How a slice is run: one plan for each slice. A task that sets a look is built by one builder
and judged on pictures. A task with logic (the selection of a group, the marks from the
server, the totals of the core) has a test first and a review. The whole default tier runs one
time at the end of a slice. Denis sees the pictures before the merge, and the merge is his.

## 16. The slices

Each slice gives a page that works.

1. **The shell and the path tree**, on what the page does today. The header, the ribbon, the
   tree of section 7, the panel of section 8, the view tools and the layers of section 10, the
   state chip, the text card closed by default, the job status card, the foot line, the new
   tokens and colours. The server sends the new tree. Done when: each action of step 1 can
   still be reached; Denis accepts the pictures; the times are measured.
2. **Mass, propulsion and sensors** (section 13).
3. **The editor** (workbench design 9.4, with its carry-over: section 8 of the results of
   step 1, and the edit time of question 7 of plan A). The panel becomes a second way to edit
   the same text (P2). The `+` of a group. A live edit that is pending. This slice gets a
   short design of its own for the edit from a panel.
4. **The reference tools on a part** (workbench design 9.6): the distance colours, the legend,
   the cut and its section, and the rule of the mark "checked".
5. **The joints** (workbench design 9.7): the sliders, the poses, the totals of the mass at
   the angles.
6. **Rhino references and scenes** (what is left of step 5 of the workbench design).

Later, each with its own design: Trim; Fly; stations proposed from the reference; the reverse
distance.

The piece-tabs slice (`2026-11-30-studio-piece-tabs-design.md`) comes before slice 3: the
editor then edits in a tab.

## 17. What this design changes in the workbench design

| Workbench design | Now |
|---|---|
| 9.1 the screen | section 6. The rules of legibility of 9.1 stay. |
| 9.2 the tree (seven steps, a state and a count on each step) | section 7 |
| 9.3 the selection | stays; a group can be selected (7.4) |
| 9.4 the editor | stays, in the text card (section 12); the panel edits too (slice 3) |
| 9.5 the view | stays; the ground is light; the layers move (section 10) |
| 9.6, 9.7 the two checks | stay; their tools are in the ribbon and in the panel of the thing |
| 9.8 scenes | stays, slice 6 |
| 9.9 the panel "Checks" and the job strip | the state chip with its list (section 11); the job status card (section 6) |
| 9.10 the blocks, decision 10 | section 14 |
| 11, plan B steps 2 to 5 | section 16 |
| ruling K2 (no Tailwind), ruling P20 (the job strip at the foot centre) | changed (sections 14 and 6) |

From the hand-off file and the mockups, this design takes: the view that fills the window,
the floating cards, the selection that picks the workspace, the clean tree, the header with a
crumb, the origin chips in the panel, the reference as a layer of the definition, Quick find.
It does not take: the tree in the order of the file, a ribbon with all groups at all times,
the text that is always open, a chip on each line of the text, its build order.

## 18. Left to the builder

- The exact sizes, the font, the accent colour and the part colours, within section 15.
- The icon of each kind.
- The key that opens the text card, and the other keys (the key map stays one file).
- How the cards keep their state (small, width, the small groups of a panel) across a reload
  (P10), until scenes exist.
- `SvTree` or a tree of our own (section 14).
- The name and the module of the function of the totals (13.1), and the names of the new
  fields of the `scene`.
- How the page behaves at 1100 x 700 (a limit of step 1): at least, no card covers another.

## 19. Risks and what is not known

- `shadcn-svelte` with Tailwind 4 on SvelteKit 3.4.1 and Vite 8 is not tried. Slice 1 starts
  with a trial of one day at most: one button, one popover and one menu in the page, the
  build, the tests. If it fails, the fallback of section 14 applies.
- A kit gives a roomy look by default. The density of section 15 is set as tokens in the
  first task, before any component is used.
- The part colours on a light ground are not chosen. The ghost of a reference (pale grey on a
  dark ground today) needs a new answer.
- More DOM (a ribbon, chips) can cost time. The times are measured at the end of slice 1.
- WebGPU on the NVIDIA card is still not tried (a wait of step 1).
- A view cube like the one of SimScale (`three-viewport-gizmo` 2.2.0) is not tried on the
  WebGPU renderer. Slice 1 keeps the axes marker of step 1, smaller.
- The view-tools design (`2026-11-30-studio-view-tools-design.md`, sections 3 and 6, and its
  results) closes the two risks above: the cube and the NVIDIA card on WebGPU were tried.

## 20. Open for Denis

1. The questions that step 1 left for Denis are not answered by this design (section 7 of
   "Results of plan B, step 1" in the workbench design: the pick rule P21, WebGPU on the
   NVIDIA card, the threads of numpy, which file is the hull, and the others). No one of them
   stops slice 1. Each comes back when a slice needs its answer.
2. A tool that takes a mass item out of the body (decision 8) is not designed.

## Results of slice 1 (2026-11-30)

This block is the record of the build of slice 1 ("the shell and the path tree"), on the
branch `studio-shell` (from `main` 0baebd2), in nine tasks and one fix wave of the final
review. The text above is the approved design and is not changed. Where the build differs from
it, item 4 says so. Each number says
how it was measured. The records of the run (the ledger, the reports, the pictures, the logs)
are outside the repository, in `~/claude-scratch/2026-11-29/studio-redesign/slice1/`.

### 1. What exists

The server (`studio/server/hydrosandbox_studio/`), protocol 2:

- `tree.py` builds the tree of section 7: two sections (`SOURCES`, `CRAFT`) and the groups
  `References`, `Source files`, `Values`, `Parts`, `Joints`, `Servos`, `Propulsion`, `Mass`,
  `Sensors`, `Mesh`, in that order (`GROUPS`, `SECTIONS`). A thing goes to the group of its
  kind (`GROUP_OF_KIND`). A group with no row is not sent, but for `Mesh` and for a group with
  an error: a group with an error is sent with no row (with an error of a whole file, each
  group: S14). Each node has `icon` and `mark` (`checked`, `fault`,
  `busy`, `unchecked` or null) and the keys of the selection (`thing`, `inside`, `group`,
  `gate`). `Mesh` has one row for each gate name; the
  rows `source_position` are in the marks of their parts. The MiniPOC: parts 9, propulsion 4,
  sensors 2, servos 6, 8 gate names under Mesh.
- Each row of `checks` has `mark` (`craft.marked`, from `MARK_OF_STATE` of `craft.py`). Each
  `reference` message has `marks` for its row and for `References`. Each error has `group`,
  not `step` (the piece tabs, P25, deleted `group`: a group node in error has `error`, the
  index of its first error). A thing row with a fault has the message of its first failed check in its
  `note`, and a group with an error of the text the message of its first error; a gate row
  has its count of good parts, and a group whose fault comes from its rows has no message of
  its own. `Mesh` always has a note of its own (what it shows, why it is missing, or the
  message of the core when the mesh failed); it does not carry the message of a gate that
  failed. The ids `references`, `parts` and `mesh` of `GROUPS` are a part of the protocol: the
  page names them from one object, `GROUP` of `protocol.ts` (S29). A refused page gets both
  protocol numbers and three remedies in the order of their cost: load the page again, start
  the server again, build the page again.

The page (`studio/web/`):

- The controls: `shadcn-svelte` 1.8.2 on `bits-ui` 2.22.0, `tailwindcss` 4.3.5,
  `@lucide/svelte` 1.84.0. Sixteen kit folders in `src/lib/kit/`; the page uses them only
  through the blocks of `src/lib/blocks/`. `@svgrid/grid` is removed. The fonts are IBM Plex
  Sans and Mono, as files (OFL). `theme.css` holds the tokens: light view ground `#eef1f4`,
  white cards, one accent `#1c58c7`, text 13 px, row 28 px, control 24 px.
- The blocks: `Tree` (our own, not `SvTree`: rows of 28 px with icon, mark and indent guides,
  the roles `tree`, `treeitem`, `group`, one row in the tab order), `Card`, `Mark` (four
  shapes, each with a word), `Icon` (17 drawings of our own and 11 of Lucide), `Chip`, `Tool`,
  `Tooltip`, `Popover`, `Command`, `Button`, `Switch`, `Segmented`, `Tabs`, `TextInput`.
- The shell of section 6 (`src/lib/panels/`): `Header` (the name, the crumb as links, the
  fault lines, the state chip, Quick find), `Ribbon`, `TreeCard`, `PanelCard` (with
  `PanelThing`, `PanelTable`, `PanelGroup`, `KeyRows`, `CheckRows`), `TextCard` (closed at the
  open), `JobCard` (small at the open: `no job` or `<n> jobs, <m> running`, with
  `, <k> failed` when a job failed), `LayersCard` (in a popover of the bar of the view),
  `FootLine`, `StateChip` with its list, `QuickFind`. The rules as pure functions with unit tests: `tree.ts`, `thing.ts`, `ribbon.ts`, `find.ts`,
  `notgood.ts`, `fault_open.ts`, `shell.ts`. The band, the job strip, the side panels and
  `Panel.svelte` of step 1 are deleted.
- The selection has four forms (section 7.4): things, a thing with an `inside` (a flap), a
  group with an `inside` (a value, a source), a gate. The cursor in the text selects things,
  or the group Values with the value under the cursor (`targetAt` of `text/places.ts`: the
  page finds such a group from the rows of the tree). `shownOf` is the one rule of what the
  view draws and what a pick can hit; a selected part or reference is drawn whatever the
  isolation, the layers of all parts and the layer of the reference say, but its own layers
  apply (the own switches of the part, the CAD groups of the reference; design 8).
- One subject for the ribbon, the panel card, the crumb and the foot line (`subjectOf` of
  `shell.ts`): the thing of the row of the selection, else the first selected thing. A flap
  has its own name and the kind `flap`, and the card says `flap of <foil>` with the foil as a
  link. A servo has the group `Drives` with links to what it drives (`drivesOf` of
  `thing.ts`, from the scene).
- The tree: a click on a row selects it and opens it when it is closed; it never closes it;
  the chevron opens and closes (L7). A new tree does not open again a row that the person
  closed. The page reads the marks, not the states, of the rows (`state` only for Mesh: a
  Mesh with an error has no scene).
- Quick find lists the rows of the tree, the tools of the ribbon and the tools that are always
  there (`page_tools.ts`: Text, Fit all, the five views, Perspective, Orthographic, Layers,
  Hide the cards), each with the action of its control.
- The state chip does not show while the link is lost or a new link waits for its craft
  (`chipShown` of `shell.ts`). The fault of the text card goes when the errors change or are
  fixed (`FaultOpen`). A click on the view while the layers card or the list of the chip is
  open only closes it.
- The keys (`keys.ts`, one file): F8 opens or closes the text card, F9 hides all but the header
  and the view, Ctrl+K opens Quick find.
- The axes marker is 160 x 88 px (270 x 128 in step 1).
- `studio/web/scripts/pictures.mjs` (task `pixi run -e studio pictures-page`) takes the eight
  pictures of section 15 on two running servers (a craft that builds and a craft with an
  error of the text). It refuses a software rasteriser (SwiftShader, llvmpipe, softpipe, a
  "Software" renderer) unless `--gl software`, with `measure_page.mjs` (one rule,
  `scripts/renderer.mjs`).
- The task `build-page` installs the npm packages of the page (`npm ci`), then builds it: the
  page is built again after each update of the repository.

The pictures of the end of the slice, 1600 x 900 and 1280 x 800, WebGL2 on the GL of the
NVIDIA card: `~/claude-scratch/2026-11-29/studio-redesign/slice1/final/` (`01-open.png` to
`08-small.png`; the fault is a copy of the MiniPOC with the key `uper` in `aft.yaml`), and after
the fix wave in `slice1/final-2/` (the same eight, the same way). They are not in the
repository.

### 2. The tests and their counts

The counts grew in the slice from those of step 1 (item 3 of its results): server tests 84 to
101, page unit tests 184 to 354, end-to-end steps on recorded messages 30 to 86, on a real
server 2 (the same two). Each task ran its own tests first and a guard set; the whole tiers ran
one time, in Task 9, on the end of the slice, each under a 6 GB memory cap:

| Tier | Result | Time |
|---|---|---|
| `pixi run pytest -q` (the default tier) | 2615 passed, 1 skipped, 173 deselected | 9 min 4 s |
| `pixi run -e studio test-studio` | 101 passed | 92 s |
| `pixi run -e studio typecheck-studio`, `lint-studio` | 0 errors; all checks passed | 3 s |
| `npm --prefix studio/web test` (vitest) | 354 passed (36 files) | 2 s |
| `npm --prefix studio/web run check`, `run lint` | 0 errors, 0 warnings; formatting clean | 7 s |
| `pixi run -e studio e2e-page` (build, `e2e`, `e2e:server`) | 86 passed, then 2 passed | 2 min 29 s |
| `pixi run pytest -q tests/test_guide.py tests/test_readme.py`, after the documents | 29 passed, 1 deselected | 36 s |

After the fix wave of the final review the counts are: server tests 102, page unit tests 369
(39 files), end-to-end steps on recorded messages 99, on a real server 2. The tiers ran one
time on the end of the wave, each under a 6 GB memory cap. The whole default tier of the core
did not run again (S31: no file of the core changed); four of its files ran:

| Tier | Result | Time |
|---|---|---|
| `pixi run -e studio test-studio` | 102 passed | 91 s |
| `pixi run -e studio typecheck-studio`, `lint-studio` | 0 errors; all checks passed | 3 s |
| `npm --prefix studio/web test` (vitest) | 369 passed (39 files) | 2 s |
| `npm --prefix studio/web run check`, `run lint` | 0 errors, 0 warnings; formatting clean | 8 s |
| `pixi run -e studio e2e-page` (build, `e2e`, `e2e:server`) | 99 passed, then 2 passed | 2 min 49 s |
| `pixi run pytest -q tests/test_guide.py tests/test_readme.py tests/test_cli.py tests/test_import_boundary.py` | 123 passed, 1 deselected | 97 s |

The fix wave added tests for each finding: `show.test.ts` (the own layers of a selected part
and the CAD groups of a selected reference), `shell.test.ts` (one subject with two things
selected, the flap, `chipShown`), `places.test.ts` (`targetAt`), `fault_open.test.ts`,
`thing.test.ts` (`drivesOf`, `ownerOf`), `page_tools.test.ts`, `find.test.ts`,
`tree_open.svelte.test.ts`, `marks.test.ts`, the server tests of the refusal and of a failed
reference after a stopped one, and end-to-end steps for each (`ribbon.spec.ts`,
`text.spec.ts`, `state.spec.ts`, `shell.spec.ts`, `panel.spec.ts`, `panels.spec.ts`,
`blocks.spec.ts`, `classes.spec.ts` now also reads the classes of the markup, and one step of
`skeleton.spec.ts`). The accepted picture of the open list of the chip is new (the two rows
are now two failed gates on parts, as the server can send them); two runs in a row with no
update passed.

What the new tests hold, by task:

- Server (`studio/server/tests/`): the sections and the groups in their order, the groups by
  kind, the marks of the rows and of the groups (each rule of S8 to S14), the keys of the
  selection on each row, the `marks` of a `reference` message, `Check.mark`, protocol 2.
- Page unit tests: the tokens and the contrast rules of `theme.css` (`theme.test.ts`),
  `tree.ts` (rows, marks, hover text, keys of the tree, crumb, target of a row),
  `selection.svelte.ts` (the four forms, `keep`), `tree_keys.ts` (the keys of the block
  Tree), `shell.ts`, `thing.ts` (key groups, checks, tables), `panel_state.svelte.ts`,
  `ribbon.ts` (the tools of each kind, Fit only when drawn, each tool has an action),
  `find.ts`, `notgood.ts`, `fault_open.ts`.
- End-to-end on recorded messages (`e2e/`): `blocks.spec.ts`, `classes.spec.ts` (S16),
  `shell.spec.ts` (no card covers another at 1100 x 700 and 1280 x 800; F8, F9; the crumb),
  `panel.spec.ts`, `ribbon.spec.ts` (Fit of a gate, of Parts; As all), `state.spec.ts` (the
  chip, its list, the fault rule, the keys of the list), and the specs of step 1, changed with
  the surface that they test.
- The picture tests (`e2e/pictures.spec.ts`, Task 9): five pictures of the cards on the record
  of the guide catamaran: the header and the ribbon with rudder_port selected, the tree card,
  the panel card of rudder_port, the panel card of Mesh, the open list of the chip (two rows
  not good). The canvas is hidden by the style sheet `e2e/pictures.css`. The accepted pictures
  are in `e2e/pictures.spec.ts-snapshots/`; two runs in a row with no update passed.

The contrast check of section 15 (Task 9; `slice1/task9/contrast.mjs`, `contrast.json`): in
Chrome on the GL of the GPU, on the MiniPOC and on its copy with a wrong key, in 14 states of
the page (open; a part selected; the pointer on a ribbon tool; the text card open; Values; Mesh;
a reference; a typed filter; the layers card; the job card open; Quick find empty and with
`rud`; the fault; the open list of the chip). Each element with its own text, an input value
or a placeholder: its colour (with the opacity of its ancestors) against its ground (the
background colours of its ancestors composed on the view ground). 2127 texts, 19 pairs of a
text colour and a ground: no text under 4.5:1 (the lowest: the green `y` of the axes marker,
5.08:1 on white; the chosen item of the projection switch, 5.2:1; `Ctrl K` in the header,
5.64:1). No text under 13 px. The hover texts (`title`) are drawn by the browser and are not
in the check.

### 3. The times

The page script `scripts/measure_workbench_page.py --gl hardware`, 2026-11-30, on the page of
the end of the slice (MiniPOC; each server under a 6 GB memory cap; a headless Chrome through
Playwright with `--enable-gpu --ignore-gpu-blocklist --use-angle=gl`; WebGL2 back end; the
median of 5 opens after one open, each open a new server and a new browser). The GL renderer
of each run: `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL ES
3.2)`. The open mode of `studio/web/scripts/measure_page.mjs` (its selector of a running job
in the job status card, new in Task 5) ran with no change. The results are in
`~/claude-scratch/2026-11-29/studio-redesign/slice1/task9/measure/page_times.json`.

| What | Target (workbench design 4) | Step 1 | Slice 1, median | The 5 values | Result |
|---|---|---|---|---|---|
| Open with results kept, to the first frame with all parts and both references | under 3 s | 2.12 s | 1.95 s | 1.94, 1.94, 2.19, 1.96, 1.95 | met |
| Open with nothing kept, to the same frame | under 30 s, with progress | 10.04 s | 8.99 s | 9.22, 8.94, 8.99, 9.02, 8.97 | met |
| Open with nothing kept, to the `craft` message with no waiting check | | 12.55 s | 11.27 s | 11.50, 11.21, 11.27, 11.30, 11.24 | |
| An orbit step, from the pointer move to the next animation frame after its draw (median of 50) | none | 33.4 ms | 33.4 ms | 33.3 to 33.7 ms; no long task | |
| A pick click to the mark of its key in the text (median of 20) | none | 8.0 ms | 9.0 ms | 6.9 to 12.7 ms; no long task | |

After the fix wave the times were measured again the same way (5 runs, the same GL renderer;
`slice1/fix-wave/measure/page_times.json`): no median moved by more than 5 % (open with results
kept 1.95 s, with nothing kept 9.04 s and 11.31 s, orbit step 33.3 ms, pick 9.0 ms).

The text card is closed at the open of the page now: the pick measure opens it with F8 before
its counted clicks, and then measures as in step 1 (from the pointer up to the mark of the key
in the text, with the panel card, the tree, the crumb and the ribbon). A pick is 1.0 ms slower
than in step 1. The orbit step is two display frames at 60 Hz, as in step 1.

The main thread has three long tasks in each open with results kept (about 0.10 s, 0.08 s and
0.27 s; the first is 0.31 s in the third open). The server starts in 0.21 s (median; not in the
times). What crosses the websocket at the open with results kept: JSON 222 581 B in 15 frames
(253 288 B in step 1: the tree has no row for each of the 65 checks now), arrays 15 661 564 B in
54 frames (the same). Peak memory (VmHWM) of an open with nothing kept, 5 opens: server 160 to
161 MB, worker 589 to 618 MB.

### 4. What differs from the design

The rulings of the run, in the order of the ledger. `S` is a ruling of the controller on the
plan or on a finding; `L` is a ruling on the look, from the pictures.

- S1: Task 3 changes the callers of the functions it changes (`Workbench.svelte`,
  `TreePanel.svelte`), which the plan did not list.
- S2: `rowsOf(tree)` in `panels/tree.ts` makes the rows of the block `Tree` from the tree of
  the server (the plan named no function for it).
- S3: the key Ctrl+K came with Quick find in Task 7, not before it: no key that does nothing.
- S4: the gallery of Task 1 used the kit directly; Task 4 moved it to the blocks.
- S5: Task 1 was judged on pictures only; Tasks 4 and 5 on pictures and a review; the other
  tasks on a review.
- S6: the models of the builders and the reviewers (a ruling of the process).
- S7: the part colours A (eight distinct colours of Paul Tol, each fill at 3:1 or more on the
  ground) are in the tree; the choice between A and B goes to Denis (item 6).
- S8: the mark of `Mesh` also takes the rows of `checks` with no thing: a failed load job
  gives `fault`, a stopped one `unchecked`.
- S9: an error of no group (a fault of a whole file) marks each group but `Mesh` with
  `fault`, as step 1 marked its five text steps.
- S10: each `reference` message has `marks` (its row and `References`), computed by the
  server, so that the page has no copy of the mark rule.
- S11: in the rule of `Mesh`, "the craft waits for a kept cut" comes before `missing` (in the
  order of the plan, `busy` could not occur).
- S12: the `inside` of a source row is `<piece or ''>/<name>`: the name alone is not unique
  (the MiniPOC has two sources `front`).
- S13: a row with a fault has the message of the core in its `note`, so that its hover text
  gives it; `busy` keeps the one word `waits`.
- S14: with an error of a whole file, each group but `Mesh` is in the tree with `fault`, also
  a group with no row.
- S15: when a new picture comes, an `inside` that is gone (a flap, a value) is cleared and its
  thing or group stays selected.
- L1: a group row of the tree has no icon; its label is in line with the labels of the thing
  rows at the same depth.
- S16: an end-to-end test (`e2e/classes.spec.ts`) fails when a class of a `<style>` block of
  our components has the name of a global one-class rule of the built CSS (a class `fixed`,
  `ring`, `filter` or `text-input` took the style of the Tailwind utility of that name).
- S17: the chosen item of `Segmented` has a sign that is not a colour (it has a bar under it
  and `aria-checked`: nothing to do).
- S18: the gallery may use the kit directly for a component that has no block (dropdown menu,
  collapsible, scroll area, separator); the rule "only through the blocks" binds the page.
- S19: the tree brings a newly selected row into view; after a change of the rows it brings
  the selected row back only if it was in view before (a person who scrolled away stays).
- L2: with nothing selected the ribbon shows no word (section 9 said the name of the craft;
  the header has it).
- L3: the kind word of the ribbon, the panel card and the foot line is the kind of the row
  (`strut`, `foil`, `reference`), not `Thing.kind` (`part`).
- L4: a typed value has no origin chip (its hover text says `typed`); `formula`, `file`,
  `default` and `computed` have one.
- L5: `Computed` leaves out a fact that a key row of the same thing shows.
- L6: a check row is one line (mark, name, value, word); its limit and its message are in the
  hover text, and under the row when it is not good.
- S20: the keys of a thing are put in groups by one rule with no table of key names: a key of
  three or more named steps goes to the group of its first two steps; a step of digits is a
  list index. A part thus has `Keys`, a group for each first step (`from`), one group for each
  flap, `Computed` and `Checks`, not the groups "Identity, Stations, Flaps" of section 8.
- S21: each row of `checks` has `mark` from the server, and the page has no table from a
  state to a mark; the protocol stays 2 (not yet merged).
- S22: for a reference, the keys `match.<part>.<index>` are one group `match`.
- S23: `Fit` shows only when the view draws something of the selection, and `Hinges` only for
  a part with flaps (the table of section 9 gave Fit to each thing and group).
- S24: `Lattice` shows only for a part that has a lattice (a pod has none).
- S25: the tool `As all` gives a part the layers of all parts again (step 1 had "Same as all"
  in its layers panel).
- S26: the final review of the branch is two reviewers: A (the server, the protocol, the
  scripts, the documents, the end-to-end tests) and B (the page source); the generated kit,
  the lock file, the records, the fonts and the pictures are not in their diffs.
- S27: the fix round of Task 9 (three sentences of documents) is checked by reviewer A.
- S28: the hinge line of a selected flap is not marked in the view in slice 1: the `scene`
  names no flap (only its order), and the page does not guess that the order of the keys is
  the order of the scene. It moves to slice 5 (the joints), where the scene must name its
  flaps.
- S29: the ids `references`, `parts`, `mesh` of the groups are a part of the protocol; the page
  names them from one object (`GROUP` of `protocol.ts`).
- S30: the namespace of the thing `values` is not fixed in slice 1 (a part with the name
  `values` replaces the table of Values); slice 2 decides it with the thing of the body.
- S31: after the fix wave the whole default tier of the core does not run again (no file of
  the core changed); the guard set, the whole end-to-end tier and four core test files run.
- S32: the job status card keeps its own sign for the state of a job: a job is not a check,
  and the server has no mark for a job.
- S33: the fix wave takes each Important finding of the two final reviews and each Minor
  finding that a person meets or that is one small change; the others wait, with a record.
- L7: a click on the label of a row of the tree selects it and opens it when it is closed; it
  never closes it; the chevron opens and closes it.
- S34: the one check of the fix wave ran on the model of the task reviews, not on the smaller
  model of S6: the fix diff was 333 kB in 67 files.
- S35: the four Minor items of that check were not fixed in the run (one fix wave only). They
  went to Denis; see "After the merge" at the end of this block.

Not built in slice 1 (with a ruling): the hinge line of a selected flap is not marked in the
view (section 8, "a flap"; S28: slice 5).

Also different from the text above, with no ruling:

- The tree is a component of our own, not `SvTree` (section 14 asks the results to say so).
  `@svgrid/grid` is removed; the table of a CSV file (slice 3) needs a block again.
- F9 hides all but the header and the view (section 6: "one key hides all cards"). The lines
  of the header stay.
- The hover text of a row with `busy` is `waits` (section 7.2 says "waits, runs"); that of a
  fault is `fault · <message>`.
- The block `Tooltip` is used only in the gallery. The hover texts of the page are `title`
  attributes, which the browser draws.
- The `Frames` switch of the sketch of section 6 is not in the ribbon: frames are a layer of
  all parts, in the layers card.
- When only checks wait, the chip has the sign `busy` in the text colour, not a fault. Below
  1280 px, Quick find shows its icon only and `all good` its tick only (each with a hover text
  and a name for a screen reader).
- With a craft that does not build, the header gives the name of the top file
  (`minipoc.yaml`), not the name of the craft.
- The command line of `shadcn-svelte` reads its registry on `shadcn-svelte.com` when a
  component is added; it added four components (`dialog`, `input-group`, `textarea`,
  `toggle`) that the twelve of the plan import. The page loads nothing from the network.
- Task 9: the picture tests hide the canvas with a style sheet (`e2e/pictures.css`, the option
  `stylePath`), and do not use the option `mask` of Playwright: `mask` paints the box of the
  canvas over the picture, and the canvas is under each card, so each picture was one pink
  box.

### 5. Limits

These are the limits that a person can meet. The limits of step 1 (item 6 of "Results of plan
B, step 1" in the workbench design) stay, but for three: the axes marker is now 160 x 88 px;
Show text, Isolate and Fit are in the ribbon, not at the foot of the panel; at 1100 x 700 and
1280 x 800 no card covers another (an end-to-end test checks it).

The layout:

- In a window narrower than about 1000 px the cards can cover each other (the tests check
  1100 x 700 and 1280 x 800).
- The open layers card can be 584 px high (measured in Task 5): at 1280 x 800 it covers a part
  of the axes marker.
  Its width is that of the tree card at the open of the page, not after a drag of its edge.
- The open list of the state chip covers the right end of the bar of the view (the button
  Layers at 1600 x 900).
- The crumb: many short steps and a very long last step can still cut the last step.
- Below 1280 px Quick find shows no sign of the key Ctrl K, only its hover text.
- At 1280 x 800 the panel card of a part scrolls: its last check rows are under its foot.
- In the panel card of a reference, a long file path breaks in the middle of a word. The note
  of `Mesh` shows the back quotes of the server (``the plan of the `mesh` key``).

The tree, the panel and the chip:

- After an isolation, a part that is not isolated can be selected from the tree: the isolation
  does not hide it while it is selected, and its own switches apply to it.
- A selected part whose own Loft switch is off is not drawn, but Fit still shows for it and
  fits the view to a part that is hidden.
- A reference that was read, with its layer on and each of its CAD groups off, counts as
  drawn: `Fit` of the group `References` then shows and does nothing. The same reference, when
  it is selected, is not drawn, but Isolate and Fit show for it: Fit does nothing, and Isolate
  hides each part, so the view is empty.
- With no scene (a craft that waits for its cut), a copy of a piece shows no frame in the table
  of its group.
- A value in the list of the chip and in the detail of a check row is written as JavaScript
  writes a number (`4`, `1e-5`), not as the core writes it (`4.0`).
- A part with the name of a group that is also a thing (`values`) replaces the table of that
  group (S30).
- When the rows change while the list of the chip is open, the focus is lost.
- While the list of Quick find is open, a new picture makes its first item the chosen one
  again.
- Ctrl+K needs a keyboard layout with Latin letters; with another layout, use the button
  Quick find.
- Each new set of errors moves the text card to the first error, also while it is open. With
  the editor of slice 3, a key that moves an error would move the cursor: the plan of slice 3
  must change this.
- The editor of the text card is made again at each open of the card: a close loses the
  cursor, the scroll and the open file tab (slice 3 writes the card again).
- Quick find makes the crumb of each row again at each key (it starts to cost at about 2000
  rows), and the tree card has each open row in the document (about 5000 rows).

The tests and the build:

- The accepted pictures of `e2e/pictures.spec.ts` are made on this machine with its Chrome:
  on another machine or another Chrome the font drawing can differ by some pixels, and the
  picture tests can need new accepted pictures (`npx playwright test pictures
  --update-snapshots`). They replay the
  record of the guide catamaran (`src/lib/testing/cat/`, in the repository): a new record
  (`scripts/record_studio_session.py`) can change them too.
- No recorded craft has a real failed gate: the page tests make one from a recorded craft, with
  the marks of the tree as the server makes them (`withChecks` of `e2e/replay.ts`).
- The replay end-to-end log has `[WebServer] ECONNREFUSED 127.0.0.1:8790` lines from the
  proxy of Vite (they were there in step 1).
- The build warns of a chunk over 1000 kB (the page with three.js, 1 020 101 B, gzip
  279 442 B). The built page is 2 049 427 B (gzip 567 081 B); step 1 was 1 505 968 B (gzip
  440 102 B).
- The server builds the tree in about 4.5 ms for the MiniPOC on each `craft` message (0.2 ms in
  step 1; measured in Task 2), from the keys of the flaps of each part.

### 6. What waits for Denis

Decided by Denis in this run: the design ("ok"); `shadcn-svelte` with Tailwind; the mass of
the MiniPOC body (71.1 kg) is the mass of the whole craft (decision 8). The merge of
`studio-shell` is his decision, after the pictures.

1. **The pictures of the slice** (section 15, R6): `final-2/01-open.png` to `08-small.png` in
   `~/claude-scratch/2026-11-29/studio-redesign/slice1/` (after the fix wave; `final/` before
   it). Does he accept them? They are the
   pictures that slice 2 is compared with.
2. **The colours of the parts.** A, in the tree now: eight distinct colours of a scheme of
   Paul Tol, each fill at 3:1 or more on the ground. The view looks heavy and the ghost of a
   reference is dark. B, a trial (pictures only, `slice1/task1/compare-A-B.png`, values in
   `slice1/task1/variant-B.css`): eight tints of one pale blue and a light ghost. With B the
   rule of 3:1 must move from the fill of a part to its edge: the section outlines take the
   part colour x 0.35 (a number in `view/parts.ts`, not a token), the ghost opacity is
   `GHOST_OPACITY = 0.35` in `view/references.ts`, and 9 tests of `theme.test.ts` fail until
   the rule moves. The controller recommends B with a darker edge. The change is one commit of
   the tokens, the two numbers above and the tests, and new pictures.
   Denis, 2026-11-30: his answer was "2 a". The controller reads it as "A stays" for this
   item, and told him so. Nothing changes in the tree.
3. **One fault shows in four places**: the line of the header, the chip, the text card and the
   foot line (picture `05-fault.png`). The controller would drop the line of the header if
   Denis finds it too much.
   Denis, 2026-11-30: "ok drop". Done; see "After the merge".
4. **The rulings that change what the approved design says**, for Denis to accept or to
   reverse (each: the ruling, then what the design said):
   - S20: the keys of a thing are put in groups by their first steps (`Keys`, `from`, one group
     for each flap, `Computed`, `Checks`); section 8 said "Identity; Stations; Flaps; ...".
   - L2: with nothing selected the ribbon shows no word; section 9 said the name of the craft.
   - L4: a typed value has no origin chip; section 8 said a chip for each origin (typed,
     formula, file, default, computed).
   - L6: a check row is one line, its limit and message in the hover text (and under the row
     when it is not good); section 8 said "value, limit, state" on each row.
   - S23 to S25: `Fit` only when the view draws something of the selection, `Hinges` only for a
     part with flaps, `Lattice` only for a part with a lattice, and the tool `As all`; section 9
     gave Fit to each thing and group and each layer switch to each part.
   - L7: a click on a row of the tree never closes it (the chevron does); section 7.4 said only
     that a section header opens and closes.
   - S28: the hinge line of a selected flap is not marked in the view until slice 5; section 8
     said "the hinge line of this flap is marked".
5. **The questions of step 1 stay open** (section 7 of "Results of plan B, step 1" in the
   workbench design): the pick rule P21, WebGPU on the NVIDIA card, the threads of numpy in
   the worker, which file is the hull (`shell_1`), and the others. No one of them stops slice
   2.

### 7. After the merge (2026-11-30)

Denis saw the pictures and chose the merge: `main` went to the head of `studio-shell` with no
merge commit. On the merged tree the page builds, and the end-to-end tier passes (99 steps on
recorded messages, 2 on a real server).

His answers of the same day, and what one commit after the merge changes:

- **No line in the header for a craft that does not build** ("ok drop"). The state chip
  (`<count> not good`, with one row for each error in its list), the red mark of the group in
  the tree, the text card at the first error and the count of the foot line say it. `bandOf`
  (`session.svelte.ts`) makes no line for that state. The other lines of the header stay: a
  refusal, no link, a link that waits, an old picture, a craft that waits for its cut. The
  test of the narrow header now uses the line of a craft that waits for its cut, at 480 px.
- **The colours of the parts**: A stays (item 6.2).
- **The rulings that change the design** (item 6.4): Denis reads them later.
- **The four Minor items of the last check** ("ok do it", S35): the sentence about `Mesh` in
  item 4 is corrected; the limit of a selected reference with each CAD group off is in item 5;
  the two long lines are cut (`text/editor.ts`, the guide); `runToolById` of `Workbench.svelte`
  throws for an id of no tool, as `runTool` does.

The tiers on that commit, each under the 6 GB cap: page unit tests 369, type check and lint
clean, the guide and README tests 29, the end-to-end tier 99 and 2. The server and the core
have no change. The eight pictures after it: `slice1/final-3/` (the header of `05-fault.png`
and `07-not-good.png` has the chip only).

Not done, with a record: the literal `"parts"` in the gallery route (it could use `GROUP`);
`view.spec.ts` writes one picture to a relative path; the class guard does not catch a marker
class of Tailwind (`group`, `peer`).

## Results of slice 2 (2026-11-30)

This block is the record of the build of slice 2 ("mass, propulsion and sensors", section 13),
on the branch `studio-mass` (from `main` e3f68f4), in six tasks. The text above is the approved
design and is not changed. Where the build differs from it, item 4 says so. Each number says
how it was found: "measured in Task 6" (the logs are in the scratch folder below), or "reported
by Task N" (the report of that task). The records of the run (the ledger, the reports, the
reviews, the pictures, the logs) are outside the repository, in
`~/claude-scratch/2026-11-30/studio-redesign/slice2/` and in the folder of the run of the
plan. A final review of the whole branch comes after Task 6; the controller adds its results
to this block.

### 1. What exists

The core (Task 1):

- `sim/body.py`: `MassTotals` and `totals_of(mass_matrix)`. It reads the (6, 6) mass matrix
  about the body origin that the simulator uses: the mass is `M[0, 0]`; the centre of gravity
  comes from `M[3:, :3] = m S(r_g)` (`fossen2011` Eq. 3.44); the inertia about the centre of
  gravity is `M[3:, 3:] + m S(r_g) S(r_g)` (the parallel-axis theorem, `lewandowski2004`
  section 5); the principal axes come from `numpy.linalg.eigh`, and the radius of gyration
  about each is `k = sqrt(I / m)` (`uicker2017` section 12.3). An inertia whose products are
  below `1e-12` of its largest moment takes the body axes. Else the axes have a fixed order
  (the axis nearest x first, then y) and are right-handed. No new physics.
- `export/scene.py`: `Scene.body` (`BodyScene`), `Scene.point_masses` (`PointMassScene`),
  `Scene.radars` (`RadarScene`, a unit boresight), `PropellerScene.signal` (for example
  `shaft_port.speed`), and `mass_totals(scene, angles=None)`: `totals_of` of the mass matrix
  at the joint angles, with the angle rules of `pose` (one helper for both). `None` is zero
  joint angles.
- The sample craft `tests/craft/data/guide/cat_mass.yaml` (the guide catamaran, the body
  `71.1 - 2 * 0.4` kg, a radar at the bow) and the piece `aft_mass.yaml` (a point mass
  `rudder_mass` of 0.4 kg on the frame `rake`; the mirror gives `rudder_mass_stbd` and
  `rudder_mass_port`). The guide block "The mass of a rudder." in section 6 of
  `docs/write-a-craft.md` quotes both files whole.

The server (Task 2), protocol 3:

- The `scene` message has `mass` (`body`: mass, centre of gravity, inertia; `total`: the
  totals of `mass_totals` at zero joint angles: `mass_kg`, `cg_m`, `inertia_cg_kgm2`, `axes`,
  `gyration_m`), `point_masses`, `radars`, and `signal` on each propeller. A number that is
  not finite is sent as null.
- The things `top.values` and `top.body` (the namespace of S30 of slice 1 is closed: a part
  with the name `values` or `body` keeps its own thing). The row `mass/body` (label `body`,
  icon `body`) is the first row of `Mass`, also for a craft that waits for its cut. The
  MiniPOC: `Mass` has the body only; `Propulsion` 4 rows; `Sensors` 2 rows.
- `scripts/record_studio_session.py` records `cat_mass` too (the page tests replay it).

The page (Tasks 3 to 5, `studio/web/`):

- The marks of the view: `view/mass_marks.ts` (which items have a mark, the class
  `MassMarks`), `view/mark_shapes.ts` (the numbers of each shape), `view/mark_pick.ts` (the
  pick shapes), `view/gyration.ts` (the sign of each ring), `view/mass_labels.ts` and
  `panels/MarkLabels.svelte` (the numbers beside the marks). The sizes are reported by Task 5.
  The disc of the total centre of gravity is in four quarters, of radius 10 px on the screen
  at each zoom, with the total mass as a label. The hollow disc of the body (radius 6 px) is
  under it, only when the two centres are more than 1 mm apart. Three rings of 1.5 px through
  the total centre of gravity, each about its principal axis with the radius of gyration as
  radius (`norton1999` section 10.7), each with a colour and a dash (full, dashes, a dash and
  a dot). A ball for each point mass: its volume is in proportion to its mass, between 0.007
  and 0.08 of the size of the craft; its mass is a label when it is selected. A radar: a puck
  of radius 7 px and a beam line 0.15 of the size of the craft long. A propeller: the rim of a
  disc of its diameter, a light disc in it, and a line on its axis. Each mark is on a light
  casing and is drawn over the lofts. A chosen mark has the selection colour; the rings keep
  their colours.
- `shownOf` (`view/show.ts`) is still the one rule of what the view draws: a mark shows with
  the layer `mass`, for its selected thing, for a selected shaft that drives the propeller,
  and (the mass marks only) for the group `Mass`. The lofts are faint (0.25) when the group
  `Mass` is selected or when each selected thing is a mass item, a radar, a propeller or a
  shaft that drives a propeller.
- The layer "Mass and sensors" under the heading `Marks` of the layers card, off at the start.
- A shown mark on the ray wins the pick over a part and a reference (M9). A ring is picked
  within 4 CSS px. The discs and the rings select `top.body`.
- Fit and the first view hold each shown mark by its points (M12).
- The Mass card (`panels/PanelMass.svelte`, `panels/mass.ts`): the group `Items` (one row for
  the body and one for each point mass: mass, place, frame; a row selects its thing) and the
  group `Totals of the craft` (`panels/MassTotals.svelte`: `total mass`, `centre of gravity
  (m)`, `inertia about it (kg m2)` in three rows, `principal axes` with `axis 1` to `axis 3`,
  each with the sign of its ring, its radius of gyration and its direction), then the line of
  section 13.3. With no scene the rows show `–` and the block says "The totals need a craft
  that builds." The card of the body and the card of a point mass have the same result block;
  a point mass says "A point mass has no inertia of its own." The card of a part has the group
  `Mass on its frame` when a point mass is on its frame.
- The kind word of a row whose icon name has `_` has a space (`POINT MASS`, `point mass`):
  one function `kindText(icon)` (M3). The icon `body` is the sign of the total centre of
  gravity.
- The ribbon of the body, a point mass, a radar, a propeller and a shaft: Show text, and Fit
  when their mark is drawn; no Isolate.
- `__studio.marks` and `__studio.pickAt` for the tests and the measures.
- `studio/web/scripts/pictures.mjs` takes `--mass-url` for the pictures `09-mass.png`,
  `10-point-mass.png` and `11-propulsion.png` (Task 5). `studio/web/scripts/measure_page.mjs`
  and `scripts/measure_workbench_page.py` have the new measures of item 3 (Task 6, M4).

The pictures of the end of the slice, 1600 x 900, WebGL2 on the GL of the NVIDIA card:
`~/claude-scratch/2026-11-30/studio-redesign/slice2/final/` (`01-open.png` to
`11-propulsion.png`; 01 to 08 are pixel for pixel those of slice 1, reported by Task 5). They
are not in the repository.

### 2. The tests and their counts

The counts grew in the slice from those at the end of slice 1 (item 7 of its results): core
default tier 2615 to 2627 passed, server tests 102 to 107, page unit tests 369 (39 files) to 434
(45 files), end-to-end steps on recorded messages 99 to 114, on a real server 2 (the same two).
Each task ran its own tests first and a guard set; the whole tiers ran one time, in Task 6, on
`c38c219` with the two measure scripts of Task 6, each under a 6 GB memory cap (measured in
Task 6; logs in `slice2/task6/tiers/`):

| Tier | Result | Time |
|---|---|---|
| `pixi run pytest -q` (the default tier) | 2627 passed, 1 skipped, 173 deselected | 11 min 40 s |
| `pixi run -e studio test-studio` | 107 passed | 99 s |
| `pixi run -e studio typecheck-studio`, `lint-studio` | 0 errors; all checks passed | 3 s |
| `npm --prefix studio/web test` (vitest) | 434 passed (45 files) | 3 s |
| `npm --prefix studio/web run check`, `run lint` | 0 errors, 0 warnings; formatting clean | 8 s |
| `pixi run -e studio e2e-page` (build, `e2e`, `e2e:server`) | 114 passed, then 2 passed | 3 min 28 s |
| `pixi run pytest -q tests/test_guide.py tests/test_readme.py`, after the documents | 29 passed, 1 deselected | 36 s |

The default tier took 2 min 36 s more than in slice 1 (9 min 4 s). Its log says that the 36
reference results were computed in this run; in slice 1 they were read.

The fix wave after the final review (item 8) added one core test (`tests/sim/test_body.py`)
and two page unit tests (`panels/mass.test.ts`), and new assertions in two end-to-end steps.
Its runs, each under a 6 GB memory cap (logs in `slice2/fix-wave/`): `pytest -q` on
`tests/sim/test_body.py`, `tests/export/test_scene.py`, `tests/test_guide.py`,
`tests/test_readme.py` and `tests/test_import_boundary.py` 83 passed; `test-studio` 107
passed; `typecheck-studio`, `lint-studio` clean; vitest 436 passed (45 files); `check` 0
errors, 0 warnings; `lint` clean; `e2e-page` 114 passed, then 2 passed; `tests/test_guide.py`
and `tests/test_readme.py` after the documents 29 passed. The whole core tier ran on `6a21654`
(2627 passed) and one more time on `282dbc4`, the tree after the fix wave: 2628 passed, 1
skipped, 173 deselected in 703 s (the one new test is the hand case of `totals_of`).

What the new tests hold, by task (reported by each task):

- Task 1, core: `tests/sim/test_body.py` (a body and one point mass with a known answer; the
  body alone; an inertia with products; two and three equal principal values: unit axes at
  right angles, det +1, no NaN, two runs equal; read-only arrays) and `tests/export/test_scene.py`
  (the body, the point masses and the radars of cat_mass; a unit boresight; the totals of
  cat_mass, 71.1 kg, y of the centre of gravity 0 within 1e-12, equal bit for bit to
  `totals_of` of the mass matrix; a craft with no point mass has the totals of its body; a
  point mass moves with its frame at a yaw of 0.2 rad; the angle rules of `pose`).
- Task 2, server: the `scene` message of cat_mass (71.1 kg, 70.3 kg, two point masses that
  mirror in y, total y 0, the radar, the propeller signals), a craft with no point mass, the
  body as a thing and the first row of `Mass`, a part with the name `values` or `body`, the
  body row with no craft; a page of protocol 2 is refused.
- Task 3, page: the items with a mark, the geometry of each mark, the pick of each shape (a
  mark wins over a part at any depth, the nearest of two marks wins, a ball at the total
  centre of gravity wins over the disc), `shownOf.mass` and `faint`, Fit of the marks; end to
  end: the switch "Mass and sensors" (off at the start), the group `Mass`, a click on a ball
  and on the disc of the total.
- Task 4, page: the ledger (`mass.ts`: the items in the order of the tree, the totals of the
  message and not a sum; a test changes the total to 5 kg and reads 5 kg), the formats, the
  kind word; end to end: the Mass card of cat_mass and of the MiniPOC, a craft with no scene,
  the cards of a radar, a propeller and a shaft, `Mass on its frame`.
- Task 5, page: the size of the marks on the screen, the signs of the rings, the label places
  (on no card, not on another mark of its thing), the least ball, `inertiaText`, Fit by
  points, the new tokens with their contrast; two new accepted pictures
  (`panel-card-mass-linux.png`, `header-and-ribbon-point-mass-linux.png`); no old accepted
  picture changed. Task 2 changed one (`tree-card-linux.png`: the new closed row `Mass`).

### 3. The times

The page script `scripts/measure_workbench_page.py --gl hardware`, 2026-11-30, on the page of
the end of the slice (`c38c219` and the two measure scripts of Task 6), as in slice 1: the
MiniPOC; each server under a 6 GB memory cap; a headless Chrome through Playwright with
`--enable-gpu --ignore-gpu-blocklist --use-angle=gl`; the WebGL2 back end (`?gl=webgl2`); the
median of 5 opens after one open, each open a new server and a new browser. The GL renderer of
each run: `ANGLE (NVIDIA Corporation, NVIDIA GeForce RTX 5060 Ti/PCIe/SSE2, OpenGL ES 3.2)`.
The measures of a page that is open now run on 5 pages (5 servers), not on one: the table
gives the median of the 5 medians of the pages. All measured in Task 6; the results are in
`~/claude-scratch/2026-11-30/studio-redesign/slice2/task6/measure/page_times.json`. The column
"Slice 1" gives the values of slice 1 after its fix wave
(`~/claude-scratch/2026-11-29/studio-redesign/slice1/fix-wave/measure/page_times.json`), not
those of the first table of its results.

| What | Slice 1 | Slice 2, median | The 5 values | Change |
|---|---|---|---|---|
| Open with results kept, to the first frame with all parts and both references | 1.95 s | 1.98 s | 1.94, 1.98, 1.97, 2.34, 2.25 | +1.5 % |
| Open with nothing kept, to the same frame | 9.04 s | 9.03 s | 8.92, 9.03, 8.97, 9.71, 9.44 | -0.2 % |
| Open with nothing kept, to the `craft` message with no waiting check | 11.31 s | 11.29 s | 11.21, 11.29, 11.26, 12.11, 11.78 | -0.2 % |
| An orbit step (50 steps on each page) | 33.3 ms | 33.3 ms | 33.3, 33.35, 33.35, 33.3, 33.3; no long task | 0 % |
| A pick click to the mark of its key in the text (20 picks on each page) | 9.0 ms | 9.95 ms | 10.1, 9.7, 9.95, 9.75, 10.0; no long task | +10.6 % (5 pages); +12 % (first page, the slice 1 method) |
| New: a click on the row `Mass` to the next animation frame after the first frame with its marks (20 clicks on each page) | | 47.9 ms | 48.0, 47.9, 47.9, 47.95, 47.9; each click 47.1 to 48.3 ms; no long task | |
| New: an orbit step with the group `Parts` selected (50 steps) | | 33.4 ms | 33.3, 33.4, 33.4, 33.4, 33.4 | |
| New: an orbit step with the group `Mass` selected (50 steps; the marks and the label of the total show) | | 33.4 ms | 33.4, 33.4, 33.35, 33.4, 33.3; no long task | |
| New: the work of the main thread in a frame of that orbit, `Parts` / `Mass` | | 0.8 / 1.2 ms | 0.7 to 0.9 / 1.1 to 1.3 | |
| New: a pick with the layer "Mass and sensors" on | | 9.75 ms | 10.25, 9.75, 10.2, 9.75, 9.35; no long task | |

The pick is 10.6 % slower than the number of slice 1 (on the first page alone, the method of
slice 1, it is 10.1 ms, +12 %). The measures do not separate the code from the machine. The
facts: the page of slice 1 (`e3f68f4`, its own server, its own script) ran on the same machine
on the same day, on one page of 20 picks, after the run of slice 2 and not interleaved with it.
Its pick was 10.85 ms (7.0 to 17.1 ms), against 10.1 ms on the first page of slice 2. Its opens
were also slower (results kept 2.32 s against 1.98 s, nothing kept 9.41 s against 9.03 s):
this suggests that the state of the machine moved between the two runs
(`slice2/task6/ab/measure/page_times.json`). The picks take two parts in turn, and their times
are in two groups (`rudder_stbd` about 7 to 9 ms, `front_foil` about 11 to 14 ms): the median
of 20 picks lies between the two groups. An interleaved run of the two pages, 5 pages each,
would separate the code from the machine; it was not done (M14). The pick was not tuned.

What the new times say:

- A click on `Mass` is about three display frames at 60 Hz. Its measure ends as the measure
  of an orbit step ends (two frames): at the next animation frame after the draw. So the click
  takes one frame more than an orbit step. The script does not split the work of the click
  (the tree, the Mass card, the marks). On the MiniPOC `Mass` shows the marks of the body and
  one label; on cat_mass (the body, two balls, one label) the click is 47.85 ms (39.1 to
  48.3 ms).
- The orbit step with the group `Mass` selected (33.4 ms) is the same as with the group
  `Parts` (33.4 ms) and as the plain orbit step of the same run (33.3 ms): two display
  frames. The draw of the marks and their labels (`relabel` of `routes/+page.svelte`:
  `Drawing.labels`, `stage.toScreen`, `coveredRects`) add about 0.4 ms of the main thread to
  each frame (cat_mass: 0.5 against 0.9 ms); the script does not split the two. The work of a
  frame is the time of the callbacks of that animation frame with their microtasks (the draw
  call, the labels, the forced layout of `coveredRects`); it does not include the style, the
  layout and the paint of the browser after it, or the GPU. A hook of the script measures it;
  it goes in after the measures of slice 1, so they run as in slice 1. The click on `Mass` and
  the pick with the layer on run with it (the hook adds two clock reads and one microtask to
  each callback).
- The pick with the layer on (all marks shown, a hover builds the maps of the marks) is not
  slower than with the layer off on the same pages. On cat_mass with the layer on, a click at
  the centre of the box of `front_foil` selects the body: a mark of the body is over it (M9).
  So that measure has no result on cat_mass.
- The other numbers of the open (measured in Task 6): the server starts in 0.22 s (median).
  What crosses the websocket at the open with results kept: JSON 226 557 B in 15 frames
  (222 581 B in slice 1: the mass, the point masses and the radars of the `scene`), arrays
  15 661 564 B in 54 frames (the same). Three long tasks in each open with results kept (about
  0.11 s, 0.07 s and 0.27 s; the first is 0.46 s in the fourth open). Peak memory (VmHWM) of an
  open with nothing kept: server 161 to 162 MB, worker 586 to 614 MB. The built page is
  2 085 385 B (gzip 578 117 B); slice 1 was 2 049 427 B (gzip 567 081 B).

The machine: one RTX 5060 Ti (16 GB, about 12.4 GB free, 0 % in use at the start), shared
with the desktop, Zed and the corpus server (idle); no other heavy job of this run at the same
time. The load average was 0.33 at the start of the measure (`task6/measure/machine-before.txt`).
The A/B run of the pick has no load record.

### 4. What differs from the design

The rulings of the controller in this run, in the order of the ledger, each with its cost if
it is wrong (in the words of the list of rulings of the run, `task-6-rulings.md` in the folder
of the run of the plan). "(D)" marks a ruling that changes what section 8, 9 or 13 says;
the others are choices that the design left open. Denis has not seen them.

- M1: Task 3 changed `view/parts.ts`, `view/sets.ts`, `view/marks.ts` and `routes/+page.svelte`
  (the file list of the plan missed them). Cost if wrong: none.
- M2: the layer "Mass and sensors" is off at the start. The marks show for a selected item and
  for the group Mass. Reason: the design says only that the layer keeps the marks on, and the
  view of slice 1 must not change before the person asks. Cost if wrong: one default to flip.
- M3: the kind word of a row whose icon name has `_` shows a space (`POINT MASS`, `point
  mass`). One function `kindText(icon)` makes the word in each place. Cost if wrong: one line.
- M4: Task 6 may change `studio/web/scripts/measure_page.mjs` and
  `scripts/measure_workbench_page.py` for the new time. Cost if wrong: none.
- M5: models of the run: builders of Tasks 1 to 4 and 6 and each task reviewer on Opus, the
  look task and the final review on Fable, the small re-reviews on Sonnet. Cost if wrong:
  money or a weaker task.
- M6: the look task (Task 5) got the pictures judged by the controller and a code review. Cost
  if wrong: one review seat.
- M7: the axes in a plane of two equal principal values stay as `numpy.linalg.eigh` gives
  them. Any pair in that plane is a correct pair of principal axes and the radii of gyration
  are equal there; the page gives no meaning to which pair it is. Cost if wrong: two rings of
  equal radius can sit at another angle on another machine.
- M8: the page reads the Values table with the key `top.` + group id. Cost if wrong: an empty
  Values table if the server renames the id (the end-to-end tests catch it). (The final review
  can change this.)
- M9 (D): a shown mark on the ray wins the pick over a part and over a reference, at any depth.
  Reason: the marks are drawn over the lofts, so what the person sees at that pixel is the
  mark; the plan's test line "a shown part in front of a mark wins" was wrong. Ring tolerance:
  4 CSS px. Cost if wrong: with the layer on, a click on a ring or on the disc of the centre of
  gravity selects the body, not the part behind it.
- M10: with no scene the Mass card shows its rows with no number and the line "The totals need
  a craft that builds." The keys of the body are on the card of the body. Reason: the Mass card
  shows numbers of the scene only, so it never mixes a number of the file with a number of the
  core. Cost if wrong: one click more to read the mass of the body of a craft that does not
  build.
- M11: the hollow disc of the body is drawn under the disc of the total and has a fixed size on
  the screen. On the sample craft the two centres are 5 px apart at the fit zoom, so the hollow
  disc is hidden there; a zoom parts them. Cost if wrong: one draw order to flip; at the fit
  zoom the person does not see that the body centre differs from the total.
- M12: Fit and the first view hold each shown mark by its points, not by a box. The craft is
  20 % nearer than with the box (538 px against 446 px on the sample craft). Cost if wrong:
  none seen.
- M13: look choices: the least ball radius is 0.007 of the craft size (a 1 g ball was 1.9 px
  at 1280 x 800); the rings keep their colours when the body is selected; a selected solid mark
  has the selection colour and no outline line; the outlines of faint stations use a lighter
  ink. Cost if wrong: constants and one rule each.
- M14: the pick time of +10.6 % (9.95 ms against 9.0 ms; first page 10.1 ms, +12 %) is
  reported and not tuned. The measures do not separate the code from the machine (see the
  times). Cost if wrong: a real slowdown of about 1 ms in the pick stays until a clean
  interleaved measure is made.
- M15 (D): the mass of a point mass is beside its ball only when that point mass is selected,
  not for each ball when the group `Mass` is selected (design 13.2 gives "its mass" beside each
  ball). Reason: the labels have no rule yet that keeps two labels apart, and the ledger of the
  Mass card gives each mass. Cost if wrong: one rule in `labelTexts` (and a rule for labels
  that meet).
- M16 (D): the card of the body and the card of a point mass show their keys and the result
  block; the ledger is on the card of the group `Mass` only (design section 8 gives "the
  ledger" for the three). Reason: a thing card shows the keys of its thing, as each other kind.
  Cost if wrong: one click to the group to read the ledger.
- M17 (D): a selected body shows the marks of the body: the disc of the total with the total
  mass beside it, the rings, and the hollow disc of the body when the two centres are more than
  1 mm apart; a selected point mass shows its own ball, not each mass mark (design section 8:
  "the mass marks"). Reason: the selection stays the thing that reads first; the group `Mass`
  and the layer show all. Cost if wrong: one rule in `shownOf`.
- M18 (D): the ribbon has no tool for the marks; the one switch is "Mass and sensors" in the
  layers card (design section 9 names a ribbon tool). Reason: one place for one switch. Cost if
  wrong: one tool to add.
- M19 (D): the group `Mass on its frame` of a part card lists the point masses on that frame,
  not the body (design 13.3: "the mass items on the frame"). Reason: the body is on the root
  frame, so each part of the root frame would list it. Cost if wrong: one row.
- M20: the Mass card says "A point mass has no inertia of its own." when the ledger has a point
  mass (design 13.3; added in the fix wave after the final review). Cost if wrong: one line of
  text.
- M21: the small items that the final review said can wait are not fixed; they are listed for
  the plans of slice 3 and slice 5 (item 8). Cost if wrong: they stay as known small faults
  until those slices.
- M22: the entry `"body": "mass"` stays in `GROUP_OF_KIND` of `tree.py`. The final review
  called it dead; a part written with `kind: body` reads it, so that mistake shows under
  `Mass`. Cost if wrong: none; one line.
- M23: no second fix wave. The controller wrote the last commit of the branch, with documents
  only: M22 and M23, the result of the review of the wave, the last core tier, the trial on
  WebGPU, and three sentences that the review of the wave named. Cost if wrong: a sentence of
  a document that no reviewer read.

Deviations that the reviewer of Task 5 named and the controller accepted:

- A click in a gap of a dashed ring picks the ring.
- A radar puck is picked as a disc of 7 px that faces the camera; from its side the drawn puck
  is 14 x 5 px.
- The axis line of a propeller and the beam line of a radar are drawn and not picked.
- The white under each mark (`--mass-light`) and the 12 % fill of a propeller disc do not have
  3:1 on the view ground. Each lies under or inside an ink mark.

Calls of the controller before the run (in the plan): the thing ids `top.values` and
`top.body`, and the node `mass/body`; a sample craft `cat_mass.yaml` with a 0.4 kg rudder mass
on each side, for the guide and the tests (the MiniPOC has no point mass; the real rudder mass
is Denis's number to give).

Also different from the text above, with no ruling:

- Section 13.2, "Each mark moves with its frame": each mark is in the group of its frame, but
  the groups have no transform. This is true at zero joint angles only, which is all that
  slice 2 shows; slice 5 must move the groups.
- Section 13.2, the ball of a point mass: its volume is in proportion to its mass between a
  least and a most size (0.007 and 0.08 of the size of the craft), so a ball of 1 g can be seen
  and a ball heavier than the body is not larger than the craft.
- Section 13.2, the body alone: "only when it is not at the total" is "more than 1 mm from the
  total".
- Section 13.2, a propeller: also a light disc inside the rim and a line on its axis (section
  8 says "the disc and the axis are drawn").
- Section 13.3, "a result row": the result block is on three cards (Mass, the body, a point
  mass), one component `MassTotals.svelte`. The row of each axis has the sign of its ring
  (colour and dash) and the word `axis 1`, `axis 2` or `axis 3`.

### 5. Limits

These are the limits that a person can meet. The limits of slice 1 (item 5 of its results)
stay.

- The marks do not follow Isolate (the design gives no rule).
- A shown mark takes the clicks on the lofts under it (M9): a disc, a ring, a ball, a puck and
  the whole disc of a propeller (a light fill that a person sees through). This is also true
  with the layer off, for each mark that the selection shows (`Mass`, the body, a point mass, a
  radar, a propeller or its shaft), so to turn the layer off does not help then. To select
  such a part, click its row in the tree. On cat_mass with the layer on, a click at the centre
  of the box of `front_foil` selects the body (measured in Task 6).
- Between two marks the pick takes the nearest on the ray, but the draw is by layer: a ball and
  a puck are drawn over each line and each disc. So a ring that is nearer than a ball, within
  4 px of the pointer, wins a click on a pixel where the person sees the ball.
- The card of a point mass does not show its place as numbers when `position_m` is a formula;
  the place is on the Mass card.
- The totals are for zero joint angles (design; the sliders come in slice 5).
- On the dark ghost hull of the MiniPOC the light casing of the rings is strong.
- A ball at the total centre of gravity that is larger than 10 px on the screen hides the disc
  of the total.
- The ring colours are not checked with a model of a colour vision deficiency; the dash and
  the word `axis k` are the other signals.
- At 1280 x 800 the last line of the note of the Mass card needs a scroll.
- A label of a mark can stay under a card that grows with no new frame, until the next frame.
- With the group `Mass` selected, each frame has about 0.4 ms more work of the main thread (the
  draw of the marks and their labels; the script does not split the two; measured in Task 6).
  The orbit step does not change.

### 6. What waits for Denis

1. The merge of `studio-mass` (he sees the pictures first: `slice2/final/09-mass.png`,
   `10-point-mass.png`, `11-propulsion.png`).
2. Each ruling of item 4, most of all M2 (the layer is off at the start), M9 (a mark wins the
   click over a loft), M10 (no numbers on the Mass card with no scene), M11 (the hollow disc
   under the disc of the total). The rulings M15 to M19 change the design (sections 8, 9 and
   13): the number beside each ball (M15), the cards of the body and of a point mass (M16),
   the marks of a selected body or point mass (M17), no ribbon tool for the marks (M18), and
   `Mass on its frame` with no body (M19).
3. His real rudder mass and its place (the sample craft uses 0.4 kg).
4. A tool that takes a mass item out of the body (design 20.2) is not built.
5. An interleaved measure of the pick, slice 1 page against slice 2 page (his call if he wants
   it; M14).
6. The number beside each ball: only for a selected point mass (M15).
7. The pick between two marks: the nearest on the ray wins, not the mark that is drawn on top
   (item 5).
8. What a shown mark takes from the lofts under it: each click, also with the layer off when
   `Mass` or the body is selected (item 5, M9).
9. A trial of the page on WebGPU with the NVIDIA card: each test, picture and measure of the
   slice uses WebGL2; one trial on the software adapter drew the marks (item 8).
10. Older: the rulings of slice 1 marked (D) (item 6.4 of its results); the view cube trial
    (`@taulabs/three-viewport-gizmo`).

### 7. Known small items, not fixed

The task reviews named these Minor items; the controller deferred them (the fix wave of the
final review fixed some of them, item 8; these stay):

- Core: no test reaches the branch of `totals_of` that turns `axes[2]` for a right-handed set
  (if it runs, `axes[2]` points negative along z, against its docstring); with two equal
  principal values and products, the test compares two runs in one process only;
  `totals_of` does not check its input (shape (6, 6), mass > 0); two `_read_only` helpers that
  differ (`body.py`, `scene.py`).
- Server: `tree.py` takes the name `body` from two sources; its filter of taken ids runs for
  four groups (only `mass` can have one); `test_messages.py` compares the message with
  `mass_totals` of the same scene (a pass-through check).
- Protocol: `protocol.ts` types `mass_kg` and the totals as `number`; the server can send null.
- The page makes keys that the server could send: the thing of a group (`TOP + group`, M8),
  the frame of the body (the frame with no parent; one helper, `rootFrame` of `view/sets.ts`).
- The page code: `Pointed.forget` treats the hover of a mark as a reference; `view/pick.ts`
  and `view/mass_labels.ts` import from `panels/` (the wrong direction); `faint` counts an item
  with no mark; each hover makes new maps (measured: the pick with the layer on is not slower);
  the ring tolerance is 4 px in the plane of the ring, so a ring seen near its edge has a
  narrower band on the screen (not wider), and a click 1 px off the line can miss there; the
  branch of `subjectOf` for a group or a gate sets the kind with no `kindText`; `MARK_COLOURS`
  copies `theme.css` (a test guards it); two long comment lines (`pointed.svelte.ts`,
  `pick.ts`); the type parameter of `mesh<M extends Material>` adds nothing;
  `LineBatch.restyle` says "same opacity" and does not check it; the name of a ledger row for
  a screen reader words the place in another way than the visible text; `mass_marks.ts` is
  still 793 lines; the test helper `points` is in two test files.
- The tests: the fixture `minipocScene` copies two rules of the server in test code (a recorded
  MiniPOC scene is better); two weak end-to-end assertions (`e2e/ribbon.spec.ts`, a value that
  was already `[]`; `e2e/view.spec.ts`, no wait before a read).
- Output noise older than this slice: the Vite warning of a chunk over 1000 kB; a hint of
  vitest about happy-dom.

### 8. The final review and the fix wave

A review of the whole branch (`e3f68f4..6a21654`; it also read `b88a4d0`) found no Critical
issue, 3 Important and 13 Minor. Its checks: `totals_of` against a direct sum on 20 000 random
bodies with 0 to 3 point masses, 0 differences; the branch that turns the third axis never ran
on 2 000 000 random sets (it is a guard); the matrix form is `fossen2011` Theorem 3.1, Eq. 3.34.

What the fix wave did (the items A1 to A8 of its list):

- A1: the kind of a ledger item is the icon of its row, as the server sends it; each item keeps
  the id of its row, so `PanelMass` does not search the tree again; the comment of `pointRow`
  is correct.
- A2: the Mass card says "A point mass has no inertia of its own." when the ledger has a point
  mass (M20); one constant for the two cards; the accepted picture `panel-card-mass-linux.png`
  has the new sentence.
- A3: one helper for the frame with no parent (`rootFrame`, `view/sets.ts`).
- A4: `"body": "mass"` in `GROUP_OF_KIND` of `tree.py` is kept (M22): `error_groups` and the
  rows of `tree()` read it for a part whose text says `kind: body` (its error and its row go
  to `Mass`; with no entry they go to `Parts`). No test reads the entry.
- A5: a hand case of `totals_of` with a point mass off the axes (the product term -4/3).
- A6: the docstring of `totals_of` gives `fossen2011` Theorem 3.1, Eq. 3.34.
- A7: `hs.export.MassTotals`, listed in `docs/interface.md`.
- A8: `BALL_SCALE` is not exported; `MarkLabels.svelte` drops the size of a label that went,
  its local `window` is `windowSize`, and its long comment line is wrapped.
- The documents: the faint rule of item 1; the rulings M15 to M21 of item 4; the limits of
  item 5 (what a shown mark takes, the pick between two marks); the source of the slice 1
  column, the change of the pick, the load average and the plain orbit step in item 3; the
  counts of item 2; items 6 and 7; in the guide, the limit of a shown mark and where to change
  the body.

For the plan of slice 3: the move of `displayName` and of the number formats out of `panels/`
(two view modules import them); `Pointed.forget` for a mark; the two end-to-end reads with no
wait; the decision on the thing id `TOP + group` (M8).

For the plan of slice 5: the protocol types that allow null; the frame of the body from the
server; the transform of the frame groups of the marks; the split of the builders of
`mass_marks.ts`; a record of the page tests with a propeller (today the propeller mark runs on
a scene made in test code).

The review of the wave (`b88a4d0..282dbc4`): each item is done, with no new Critical or
Important issue. The reviewer worked the hand case of A5 again by pencil and by a direct sum
(mass 3, centre of gravity (1/3, 2/3, 0), inertia [[11, -4, 0], [-4, 8, 0], [0, 0, 19]] / 3).
It named three sentences of the documents; the last commit corrects them (M23).

The marks on the WebGPU back end: one trial by the controller, after the wave. cat_mass, the
page with no `?gl=webgl2`, 1600 x 895: the foot says `WebGPU`, the group `Mass` shows the disc
with its label, the three rings and the two balls as on WebGL2, and the console has no
message. The adapter of that browser was the software one (SwiftShader), not the NVIDIA card.
Each test, picture and measure of the slice uses `?gl=webgl2`. WebGPU on the NVIDIA card is
still not tried.
