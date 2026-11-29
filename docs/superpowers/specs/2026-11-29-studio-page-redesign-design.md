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
  tree; each step of it is a link. The state chip (section 11). Quick find.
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
  than today (today 270 x 128 px).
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
"workspace": no other state picks what the screen shows.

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
panel has no buttons of its own for them. No action is only in a context menu (P16).

Each tool has a name and a text form where the core has one (P12). Quick find (Ctrl K) lists
each row of the tree and each tool by name, and runs or selects it.

## 10. The view tools and the layers

- The camera tools of step 1 stay in one bar at the top centre of the free area.
- The layers card of step 1 (a large card at the foot left) becomes a small card that opens
  from one button of that bar. It holds the layers of all parts and the references.
- The layers of one part ("only rudder_port" today) are switches in the ribbon when that part
  is selected.
- Scenes (workbench design 9.8) stay for a later slice.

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

## 20. Open for Denis

1. The questions that step 1 left for Denis are not answered by this design (section 7 of
   "Results of plan B, step 1" in the workbench design: the pick rule P21, WebGPU on the
   NVIDIA card, the threads of numpy, which file is the hull, and the others). No one of them
   stops slice 1. Each comes back when a slice needs its answer.
2. A tool that takes a mass item out of the body (decision 8) is not designed.
