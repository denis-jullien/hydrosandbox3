# Dock workspace — design

## Goal

The plots keep running while the 3D viewer is on, and the user arranges the two freely: side by side,
tabbed (switch between them), floating, or hidden at an edge — one workspace instead of two pages,
its layout remembered per browser. Built on **SvDockManager** (`@svgrid/grid`, MIT, Svelte 5-native,
no runtime dependency beyond `esm-env`; <https://svgrid.com/docs/help/ui-components/sv-dock-manager/>).

## Decisions (from the brainstorm)

- A dock workspace, not two pages or a fixed split.
- **One panel per plot**, plus the 3D viewer, the stats (cards + attitude visualizer) and the ranger.
- The **left sidebar stays** as it is (parameters, setpoints, waves, CANopen objects), outside the dock.
- **Closing a plot's panel hides it** (its setup kept, reopened from a Panels menu); deleting a plot
  stays in Configure Graphs.
- **Editable plot titles** (shown on the tabs) and a **⚙ per plot panel** opening the editor at that plot.

### Revised while planning (2026-09-29)

- **Panels mounted once and moved.** SvDockManager renders a pane's content inside its tab group, so a
  drag, a float, an auto-hide or a maximize rebuilds it (the spike: 7 WebGPU devices for one viewer
  after float, re-dock, maximize, auto-hide and reveal). Every panel is mounted once in a hidden parking
  area and its node moved into the slot showing its pane (`workspace/portals`): one device through
  every move, and every panel keeps moving freely (the fallback — the viewer docked, tabs only — not needed).
- **`keepAlive` off:** with portals a panel persists anyway; keepAlive would keep inactive tabs as
  `display: none`, sizing the viewer's canvas 0 × 0.
- **Plots preset: the viewer at the right edge** (an auto-hide fly-out, 720 px), not a tab behind one
  plot — a plot-sized tab is too small to use.
- **The light theme and plot readability are planned separately** (independent of the dock); plot
  titles stay here (the tabs need them).

## Architecture

- **One route**, `/`: the sidebar, a thin workspace toolbar, and the dock filling the rest. `/viewer`
  redirects to `/?layout=3d` (the 3D preset), so old links keep working.
- **Panels** (pane ids):
  - `viewer` — today's `/viewer` page content as a component (`ViewerPanel`): canvas, HUD (FLIGHT, SEA,
    actuators, toolbar, graphics / diagnostics panels), overlays.
  - `stats` — the six stat cards and the attitude visualizer (`StatsPanel`).
  - `ranger` — the time-window scrubber (`RangerPanel`).
  - `plot:<id>` — one per plot of the graph setup (`PlotPanel`), titled by the plot's title.
- **Workspace toolbar** (`WorkspaceToolbar`): today's dashboard header (live / pause, the 10 / 30 / 60 s
  window, Configure Graphs, Params) plus **Layout** (presets 3D, Plots, Both; reset) and **Panels**
  (every panel, closed ones to reopen).
- SvDockManager options: `keepAlive` off (panels are mounted once and moved into their pane, see
  "Revised while planning"), `allowPopout` off (a WebGPU canvas cannot move to another browser window; in-page
  floating and auto-hide stay on).

## State

- **Graph setup** (`graph-config`, unchanged role): *what* each plot shows — series, `*` patterns, units,
  bands, scales — and the cards' fields. Plots gain a `title` (default: their series labels joined,
  e.g. "Height · Range · Speed").
- **Workspace** (new store `workspace`): *where* each panel is — the SvDockManager state, saved in
  localStorage (`fcs-workspace`), plus the set of hidden panes. Pure helpers keep it in step with the
  graph setup:
  - a plot without a pane (added in the editor) gets one, next to the last plot pane (else in the
    plots' stack of the active preset);
  - a pane whose plot no longer exists (deleted in the editor) is removed;
  - a pane the user closed is recorded as hidden, not re-added, and listed under Panels;
  - a saved layout from an older setup is reconciled this way on load; one that cannot be read falls
    back to the Both preset.
- **Plot view** (new store `plotView`): live / paused, the window, the x range — moved out of the
  dashboard page so every plot panel and the ranger follow the same range.
- **Telemetry** streams while the workspace is open (all topics, as the dashboard does today).

## Behaviour

- **Presets:** *3D* — the viewer alone, plots tabbed behind it; *Plots* — today's dashboard (stats on top,
  plots stacked, ranger at the bottom), the viewer tabbed behind; *Both* — viewer left, stats and plots
  stacked right, ranger along the bottom.
- **Hidden panels cost nothing:** the viewer stops rendering while its pane is not visible (an inactive
  tab, auto-hidden, closed) — the GPU is shared with the ROS simulator —, and resumes (its clock and
  pose catch up: the render clock follows the sim); a hidden chart skips drawing and catches up when
  shown.
- **Keys:** the viewer's shortcuts (F, G, X, V, D, H, M, manual input) keep working while the viewer is
  visible, and never while typing in a text field.
- Charts and the canvas resize with their panels (both already follow their container).

## One light theme

Light everywhere, for use in sunlight (the user's call): the sidebar, the workspace chrome, the plots
and the viewer's HUD (FLIGHT, SEA, actuators, toolbar chips, graphics and diagnostics panels) — the 3D
scene itself unchanged. High contrast (slate-900 text on white or near-white, no grey-on-grey values),
one type scale: a sans for labels, a mono for numbers.

## Plot readability

- **Tick labels never repeat:** as many decimals as the axis's tick spacing needs (today one decimal
  printed "0.3 m, 0.3 m, 0.2 m").
- **Live values in the legend:** each series shows its latest value when the cursor is not on the
  plot (today "--" until hovering).
- **Readable default labels** for a new series: the topic's last segment and the field's last
  segment(s), e.g. `fcs_vn300_quaternion_xyzw_pitch` → "vn300 · pitch" (the raw name as the tooltip);
  the card pickers show the same labels.
- Titles per plot (above).

## Risk and spike

SvDockManager's docs do not say whether moving a pane (dragging it into another group, floating it)
re-creates its content. The plan starts with a throwaway spike: the viewer's renderer must be the same
object (no WebGPU re-initialisation) after a tab switch, a drag into another group, floating and
re-docking. If moving re-creates it, the viewer pane is kept out of moves (docked, tabs only) and the
spec is revisited with the user.

## Testing

- Unit (first): the workspace helpers (sync with the plots, hidden panes, presets well-formed, restoring
  and reconciling a saved layout, an unreadable one), `plotView`, the plot title default, the tick
  decimals (no two equal labels), the readable field label.
- Live (headful, the sim running): plots advance while the viewer runs; the viewer's renderer the same
  object after tab switches, drags and floating; no GPU frames while the viewer is hidden (the frame
  counter stops); Svelte autofixer on every component; the full suite and the type check.

## Out of scope

- Pop-out to browser windows (WebGPU); several viewers; sharing layouts between browsers; the sidebar
  as a dock panel; per-panel time windows.
