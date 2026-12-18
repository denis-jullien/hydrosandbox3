# Viewer panels — design

## Goal

The viewer keeps a dedicated, compact HUD over the 3D view, while the two big panels that sit on its right
edge today move to where they work best: **diagnostics** — live data watched while flying — becomes a
dockable workspace panel, and the **graphics settings** — tuned while watching the scene — become a side
drawer like Configure Graphs, without greying the screen, so every change is seen as it is made.

## Decisions (from the brainstorm, 2026-09-30)

- **The HUD stays as it is:** the Flight, Sea and Actuators cards, the viewer's chips (reset, F arrows,
  G overlay, X exact, V graphics, ?) and the help keep their look and place over the 3D view.
  (The light-HUD tasks of `plans/2026-09-30-light-theme-plot-readability.md`, Tasks 5–6, are dropped.)
- **The diagnostics become three workspace panels** — Actuators, Sensors, Plant (revised 2026-09-30: no
  tabs inside a tab, no D key or diag chip) — each dockable, tabbable, floatable, closable and listed under
  Panels. They start closed in every layout; opened, the first docks **to the right of the viewer**.
- **Graphics settings and Configure Graphs become non-modal side drawers:** they slide in from the right
  over the workspace, **no grey overlay, the rest stays usable** — the 3D view and the plots update live
  behind them.
- A floating window over the viewer (a dock window with a title bar) is **not** used: rejected as heavy.

## Diagnostics panels

- **Panes:** `diag:actuators`, `diag:sensors`, `diag:plant` ("Actuators", "Sensors", "Plant") join the known
  panes (after the plots); each panel is mounted once and moved like the others (workspace/portals), and
  draws nothing while not visible. No tab strip of their own: the dock's tabs are the only tabs.
- **Closed by default:** a first load, Layout → a preset and Reset leave them closed (hidden). Each opens
  from **Panels**; there is no key or viewer chip for them.
- **Placement when opened:** with another diagnostics panel docked, one more tab of its group (in front);
  else split to the right of the viewer's tab group with 30 % of the viewer's width (the viewer keeps 70 %,
  the rest of the row unmoved); if the viewer is not docked (floating, auto-hidden, closed), as a tab of
  the first group.
- **Look:** they sit in white panes — the light look (the light table of
  `plans/2026-09-30-light-theme-plot-readability.md`), no card chrome of their own (the pane's tab is the title).

## Side drawers (Graphics, Configure Graphs)

- **One drawer component** (`SideDrawer`): fixed to the right edge, from under the workspace toolbar to the
  bottom, 400 px wide (540 px from the `sm` breakpoint, as the Configure Graphs sheet today), a header with
  its title and ✕, its content scrolling. It slides over the workspace (the layout does not move — pushing
  would resize the viewer and the plots on every open). **Non-modal:** no overlay, no focus trap, the page
  behind stays clickable and scrollable.
- **One drawer at a time:** opening one closes the other.
- **Closing:** ✕, Esc while focus is inside it, the key or button that opened it again.
- **Graphics** (the Scene / Water / Render tabs of today's Graphics panel, unchanged in function): opened by
  **V**, the viewer's **graphics** chip, and a new **Graphics** button in the workspace toolbar next to
  Configure Graphs. The chip is highlighted while it is open. Light look.
- **Configure Graphs** (today's sheet content, unchanged in function): opened by its toolbar button and a
  plot panel's ⚙ (still scrolled to that plot). Its grey overlay goes.
- **Above the dock, under menus:** the drawer paints above floating dock windows and below the toolbar's
  menus, the pickers' lists and the Params sheet (which stays modal).

## Keys

- V toggles the Graphics drawer — as today, only while the viewer is visible and
  never while typing (a drawer's inputs, sliders and lists count as typing targets).
- The help popover names it: "V graphics settings". D no longer does anything.

## State

- `viewerOptions` loses `graphicsPanelOpen`, `diagPanelOpen` and their toggles (the viewer has no side panel
  any more).
- A `drawers` store: `{ open: 'graphs' | 'graphics' | null; plotId: number | null }` with `open(kind,
  plotId?)`, `close()`, `toggle(kind)`; it replaces `graphEditor` (a plot panel's ⚙ opens `'graphs'` at its
  plot).
- The workspace store keeps the diagnostics closed by default (`CLOSED_BY_DEFAULT`); Panels reopens them
  with their placement (no toggle: no key or chip opens them).

## Testing

- Unit (first): the diagnostics' placement (the first right of the viewer, 30 %; the next as a tab with it;
  a tab of the first group when the viewer is not docked), closed by default on load, preset and reset; the
  `drawers` store (one at a time, toggle, ⚙ at a plot); V reaching the drawer, D doing nothing.
- Component: `SideDrawer` renders no overlay, leaves the page clickable, closes on Esc and ✕.
- Live (read-only, the sim running): a diagnostics panel opened from Panels lands right of the viewer; V opens the
  drawer over the view with the scene still moving and clickable; Configure Graphs without a grey overlay,
  a plot updating behind it; no setting changed, no parameter written.

## Out of scope

- The HUD's look (kept), the sidebar (kept), the Params sheet (kept modal).
- A drawer pushing the layout, several drawers at once, drawers on other edges.
