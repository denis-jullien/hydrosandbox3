# Dock Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One route `/` where the 3D viewer, the stats, the time window and one panel per plot sit in a
dock the user arranges freely (side by side, tabbed, floating, hidden at an edge), remembered per browser,
the plots running while the viewer is on.

**Architecture:** SvDockManager (`@svgrid/grid`) owns the layout (a serializable `DockManagerState`). The
library renders a pane's content inside its tab group, so a move would rebuild it — the viewer's WebGPU
renderer too. So every panel is mounted **once** in a hidden parking area and its DOM node is moved into
the slot the dock renders for it (`workspace/portals`); a slot with a size is "visible", and a panel
that is not visible renders nothing (the viewer skips its frames, a chart its drawing). Pure helpers
(`workspace/layout`) build the presets, keep the dock in step with the graph setup's plots and read a
saved layout back; a store (`workspace/store`) persists it; `workspace/plotView` holds the shared x range.

**Tech Stack:** Svelte 5 (runes in new components), SvelteKit 2, `@svgrid/grid` 3.0.6 (SvDockManager),
bits-ui 2 (DropdownMenu), uPlot, Threlte 8 / three r186 WebGPU, vitest 4 + happy-dom.

**Spec:** `docs/superpowers/specs/2026-09-29-dock-workspace-design.md` — this plan implements its
Architecture, State and Behaviour sections and the plot titles. Its **One light theme** and **Plot
readability** sections (tick decimals, live legend values, readable labels) are independent of the dock
and get their own plan next (ruling R6).

## Global Constraints

- The dock is `@svgrid/grid` **3.0.6** (MIT; its only runtime dependency is `esm-env`).
- One route, `/`: the sidebar, a thin workspace toolbar, the dock filling the rest. `/viewer` redirects to `/?layout=3d`.
- Pane ids: `viewer`, `stats`, `ranger`, `plot:<id>` (one per plot of the graph setup, titled by the plot's title).
- The workspace — the dock's state and the hidden panes — is saved in localStorage **`fcs-workspace`**; one that cannot be read falls back to the **Both** preset.
- `allowPopout` off (a WebGPU canvas cannot move to another browser window); in-page floating and auto-hide stay on.
- The left sidebar stays outside the dock, unchanged (ROS parameters only).
- Closing a pane hides it (its setup kept, reopened from **Panels**); deleting a plot stays in Configure Graphs.
- Presets: **3D** (the viewer alone, plots tabbed behind it), **Plots** (stats on top, plots stacked, time window at the bottom), **Both** (viewer left, stats and plots stacked right, time window along the bottom).
- Hidden panels cost nothing: the viewer renders no frame while its pane is not visible (inactive tab, auto-hidden, closed) and resumes (its clock catches up); a hidden chart skips drawing and catches up when shown.
- The viewer's shortcuts (F, G, X, V, D, H, ?, manual input's keys) work only while the viewer is visible, never while typing in a text field.
- Telemetry streams while the workspace is open (all topics, as the dashboard does today).
- New components in runes mode; the Svelte autofixer clean on every component written or changed (AppSidebar stays in legacy mode: its `$:` report is expected).
- Tests: `npx vitest run` green; `npx svelte-check --tsconfig ./tsconfig.json --threshold error` shows only the **7 known errors** (src/lib/plugins/uplot-zoom.ts ×6, src/lib/components/Ranger.svelte ×1).
- Commits: single-line messages ending with the two trailer lines (`Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`, `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`); branch `dock-workspace`; never stage `.gitignore`, `.mcp.json`, `.claude/`; no push, no merge.
- Live checks: the dev server on http://localhost:5174 (already running), foxglove_bridge on 8865; headful Chrome opens on the user's desktop; never write a ROS parameter or setpoint, never arm manual input.
- `rtk` is not installed: plain commands.

## Review Focus

1. **A floating window closed with several panes** (the library emits one `window/close` event, no close per pane) → every pane in it is listed under Panels as closed, none lost. Test: Task 4 "a floating window closed with several panes hides them all".
2. **The viewer hidden while a manual-input key is held** → the key is released (no turn left commanded); the gamepad keeps driving. Test: Task 8 "releases held keys when the viewer hides".
3. **The viewer moved** (tab switch, drag into another group, float, re-dock, auto-hide and reveal, maximize) → the same renderer, never a second WebGPU device. Tests: Task 1 spike, Task 10 live `requestDevice` count.
4. **A plot panel behind another tab while telemetry streams** → no drawing, caught up at once when shown. Tests: Task 7 "draws only while visible", Task 10 live.
5. **A saved layout from an older setup** (a deleted plot, a new plot, duplicate node ids, a corrupt entry) → reconciled, or the Both preset — never a blank or crashing dock. Tests: Task 3 "saved layouts", Task 4 "a saved layout comes back reconciled", "an unreadable saved layout falls back to Both".

## Decisions this plan makes (for review)

- **R1 — Portals.** The library renders `pane(p)` inside each tab group (`DockNodeView.svelte`: `{@render ctx.pane(p)}` in the leaf's `{#each}`; auto-hide renders a fly-out only while revealed; maximize renders a separate layout), so a drag, float, auto-hide or maximize re-creates the content. The spec's fallback was to lock the viewer (tabs only); instead every panel is mounted once and moved (DOM node) into its slot, which keeps free movement for all panels. The spike (Task 1) confirms both the re-creation and the fix. Cost if wrong: the spike shows it and the spec's fallback applies.
- **R2 — `keepAlive` off** (spec: on). With portals a panel persists anyway; keepAlive would keep inactive tabs as `display: none`, sizing the viewer's canvas 0 × 0. Off, an inactive tab's slot unmounts and its panel waits in the parking area at a fixed size.
- **R3 — Plots preset: the viewer at the right edge** (auto-hide fly-out, 720 px) rather than a tab behind one plot: a plot-sized tab (~150–250 px tall) is too small to use; the edge fly-out opens it large in one click.
- **R4 — The sidebar's Dashboard / 3D Viewer links go** (one route; the toolbar's Layout menu replaces them). The sidebar is otherwise unchanged.
- **R5 — Manual input's keyboard follows the viewer's visibility; the gamepad does not** (driving with the pad while watching the plots stays possible); keys held when the viewer hides are released.
- **R6 — Light theme and plot readability in a separate plan** (independent of the dock). Plot titles are here: the tabs need them.
- **R7 — Layout menu:** a preset keeps closed panes closed; **Reset** shows every pane again (Both).
- **R8 — Chart and Ranger events become callback props** (`onZoom`, `onInteract`, `onChange`): the new panels are runes components.

## File structure

| File | Responsibility |
|---|---|
| `src/lib/workspace/portals.ts` (new) | Panels mounted once, moved into the slot showing them; visibility per pane |
| `src/lib/workspace/layout.ts` (new) | Pane ids, presets, sync with the plots, saved-layout parsing, `?layout=` |
| `src/lib/workspace/store.ts` (new) | The workspace store: dock state + hidden panes, persisted |
| `src/lib/workspace/plotView.ts` (new) | Live / paused, window, shared x range |
| `src/lib/workspace/plotGroup.ts` (new) | A plot's chart config (moved from the dashboard page), chart data, title |
| `src/lib/stores/graphEditor.ts` (new) | Graph editor open / at which plot |
| `src/lib/workspace/PlotPanel.svelte`, `StatsPanel.svelte`, `RangerPanel.svelte` (new) | The dashboard's pieces as panels |
| `src/lib/sim/components/ViewerPanel.svelte` (moved from `src/routes/viewer/+page.svelte`) | The viewer as a panel |
| `src/lib/sim/viewerKeys.ts` (new) | Viewer shortcuts, gated |
| `src/lib/workspace/WorkspaceDock.svelte`, `WorkspacePanels.svelte`, `WorkspaceToolbar.svelte` (new) | The dock, the parking area, the toolbar |
| `src/routes/+page.svelte` (replaced) | The workspace |
| `src/routes/viewer/+page.ts`, `+page.svelte` | Redirect to `/?layout=3d` |
| `src/lib/components/Chart.svelte`, `Ranger.svelte` | Fill mode, drawing gated, callback props |
| `src/lib/components/GraphConfigEditor.svelte`, `src/lib/stores/graph-config.ts`, `src/lib/types.ts` | Plot titles, editor opened at a plot |
| `src/lib/vessel/manualInputDevices.ts` | Keyboard gated by the viewer's visibility |
| `src/lib/components/AppSidebar.svelte` | Page links removed |
| Removed: `src/lib/components/HeaderToolbar.svelte` | (its controls move to WorkspaceToolbar) |

---

### Task 1: The dock library and the spike

**Files:**
- Modify: `package.json`, `package-lock.json` (dependency)
- Create: `src/lib/workspace/dockLibrary.test.ts`
- Create then delete (never committed): `src/routes/spike-dock/+page.svelte`, scratchpad `steps-spike.cjs`

**Interfaces:**
- Produces: `@svgrid/grid` installed; the ledger records the spike's verdict (portal keeps the device: yes/no).

- [ ] **Step 1: Install the library**

Run: `npm install @svgrid/grid@3.0.6`
Expected: `added 2 packages` (grid + esm-env) or similar, no peer warnings about svelte.

- [ ] **Step 2: Pin the library's model as the workspace uses it**

Create `src/lib/workspace/dockLibrary.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { addPaneToMain, allManagerPaneIds, dockManagerClosePane, dockPane, type DockManagerState } from '@svgrid/grid';

// The dock library's pure model, as the workspace relies on it (a change here breaks saved layouts).
describe('@svgrid/grid dock model', () => {
    it('adds, lists and closes panes', () => {
        let s: DockManagerState = { main: null, floating: [], autoHide: [] };
        s = addPaneToMain(s, dockPane('a', 'A'), () => 'n1');
        s = addPaneToMain(s, dockPane('b', 'B'), () => 'n2');
        expect(allManagerPaneIds(s)).toEqual(['a', 'b']);
        s = dockManagerClosePane(s, 'a');
        expect(allManagerPaneIds(s)).toEqual(['b']);
    });
});
```

- [ ] **Step 3: Run it**

Run: `npx vitest run src/lib/workspace/dockLibrary.test.ts`
Expected: PASS (1 test). If the import fails to resolve or transform, add `server: { deps: { inline: ['@svgrid/grid'] } }` inside `test` in `vite.config.ts`, re-run, and ledger the change.

- [ ] **Step 4: Write the throwaway spike page**

Create `src/routes/spike-dock/+page.svelte` (do not commit):

```svelte
<script lang="ts">
    import { SvDockManager, dockGroup, dockTabs, dockPane, dockPaneOnto, dockWindowOnto, findTabsWithPane, type DockManagerState } from '@svgrid/grid';

    // ?direct renders the content in the pane snippet (the library's way); else portals.
    const direct = new URLSearchParams(location.search).has('direct');
    let workspace = $state.raw<DockManagerState>({
        main: dockGroup('row', [dockTabs([dockPane('gpu', 'GPU'), dockPane('a', 'A')]), dockTabs([dockPane('b', 'B')])]),
        floating: [], autoHide: [],
    });
    let n = 0;
    const gen = () => `sp-${++n}`;
    const spike = { devices: 0, frames: 0, canvas: null as HTMLCanvasElement | null,
        moveToB: () => { workspace = dockPaneOnto(workspace, 'gpu', findTabsWithPane(workspace.main!, 'b')!.id, 'center', gen); },
        redock: () => { workspace = dockWindowOnto(workspace, workspace.floating[0].id, findTabsWithPane(workspace.main!, 'b')!.id, 'left', gen); },
    };
    (window as unknown as { __spike: typeof spike }).__spike = spike;

    // Portals: a body lives in its home (parking) and moves into the latest slot showing its pane.
    const bodies = new Map<string, HTMLElement>(), homes = new Map<string, HTMLElement>(), slots = new Map<string, HTMLElement[]>();
    function place(id: string) {
        const b = bodies.get(id);
        if (!b) return;
        const target = slots.get(id)?.at(-1) ?? homes.get(id)!;
        if (b.parentElement !== target) target.appendChild(b);
    }
    const body = (id: string) => (el: HTMLElement) => { bodies.set(id, el); homes.set(id, el.parentElement!); place(id); return () => { bodies.delete(id); }; };
    const slot = (id: string) => (el: HTMLElement) => {
        slots.set(id, [...(slots.get(id) ?? []), el]);
        place(id);
        return () => { slots.set(id, (slots.get(id) ?? []).filter((x) => x !== el)); place(id); };
    };

    // A WebGPU canvas counting device creations and frames.
    function gpu(canvas: HTMLCanvasElement) {
        let raf = 0, stopped = false;
        void (async () => {
            const device = await (await navigator.gpu.requestAdapter())!.requestDevice();
            spike.devices++;
            spike.canvas = canvas;
            const ctx = canvas.getContext('webgpu')!;
            ctx.configure({ device, format: navigator.gpu.getPreferredCanvasFormat() });
            const loop = () => {
                if (stopped) return;
                const w = Math.max(1, canvas.clientWidth), h = Math.max(1, canvas.clientHeight);
                if (canvas.width !== w) canvas.width = w;
                if (canvas.height !== h) canvas.height = h;
                const enc = device.createCommandEncoder();
                enc.beginRenderPass({ colorAttachments: [{ view: ctx.getCurrentTexture().createView(), loadOp: 'clear', storeOp: 'store', clearValue: { r: 0.1, g: 0.4, b: 0.8, a: 1 } }] }).end();
                device.queue.submit([enc.finish()]);
                spike.frames++;
                raf = requestAnimationFrame(loop);
            };
            loop();
        })();
        return () => { stopped = true; cancelAnimationFrame(raf); };
    }
</script>

{#snippet content(id: string)}
    {#if id === 'gpu'}<canvas class="h-full w-full" {@attach gpu}></canvas>{:else}<div class="p-4">{id}</div>{/if}
{/snippet}

<div class="h-full w-full">
    <SvDockManager bind:workspace allowPopout={false}>
        {#snippet pane(p)}
            {#if direct}{@render content(p.id)}{:else}<div class="h-full w-full" {@attach slot(p.id)}></div>{/if}
        {/snippet}
    </SvDockManager>
</div>
{#if !direct}
    <div class="pointer-events-none invisible fixed top-0 -left-[20000px] h-[600px] w-[800px]">
        {#each ['gpu', 'a', 'b'] as id (id)}
            <div class="absolute inset-0"><div class="h-full w-full" {@attach body(id)}>{@render content(id)}</div></div>
        {/each}
    </div>
{/if}
```

- [ ] **Step 5: Write the spike's browser steps**

Create the scratchpad file `steps-spike.cjs` (next to the scratchpad's `shoot.cjs`, the session's puppeteer harness):

```js
// The dock spike: is the WebGPU canvas (and its device) the same after each dock move?
module.exports = async (page) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const state = async (step) => console.log(step, JSON.stringify(await page.evaluate(() => ({
    devices: __spike.devices, frames: __spike.frames,
    same: document.querySelector('canvas') === __spike.canvas, connected: !!__spike.canvas?.isConnected,
  }))));
  const click = (sel) => page.evaluate((s) => document.querySelector(s)?.click(), sel);
  await wait(1500); await state('start');
  await page.click('[data-dock-tab="a"]'); await wait(300); await page.click('[data-dock-tab="gpu"]'); await wait(500); await state('tab-switch');
  await page.evaluate(() => __spike.moveToB()); await wait(500); await state('drag-into-B');
  await click('button[aria-label="Float GPU"]'); await wait(500); await state('float');
  await page.evaluate(() => __spike.redock()); await wait(500); await state('redock');
  await click('button[aria-label="Maximize panel"]'); await wait(500); await state('maximize');
  await click('button[aria-label="Maximize panel"]'); await wait(300);
  await page.evaluate(() => { const leaf = [...document.querySelectorAll('[data-dock-tab="gpu"]')][0]?.closest('.sv-dock__leaf'); leaf?.querySelector('button[aria-label="Auto-hide panel"]')?.click(); });
  await wait(500); await state('auto-hidden');
  await click('.sv-dockmgr__stab[title="GPU"]'); await wait(500); await state('revealed');
};
```

- [ ] **Step 6: Run the spike, portals then direct**

Run (from the scratchpad): `HEADFUL=1 BASE=http://localhost:5174 PAGE=/spike-dock WAIT=6000 node shoot.cjs spike steps-spike.cjs`
then: `HEADFUL=1 BASE=http://localhost:5174 PAGE=/spike-dock QS='?direct' WAIT=6000 node shoot.cjs spike-direct steps-spike.cjs`
Expected (portals): every line `devices: 1`, `same: true`, `connected: true` (on `auto-hidden` the canvas waits parked: `same: true`, frames still counting).
Expected (direct, the control): `devices` above 1 after `drag-into-B` or `float` (the library re-creates the content).

- [ ] **Step 7: Decide, clean up, record**

If portals kept `devices: 1` through every step: go on with this plan. If not: stop and tell the user (the spec's fallback — the viewer docked, tabs only — needs their word).
Delete the spike: `rm -r src/routes/spike-dock` (and the scratchpad step file may stay). Ledger: `Task 1: spike — portals devices 1 through tab switch, drag, float, re-dock, maximize, auto-hide, reveal; direct devices N after …`.

- [ ] **Step 8: Commit**

```bash
git add package.json package-lock.json src/lib/workspace/dockLibrary.test.ts
git commit -m "workspace: @svgrid/grid 3.0.6 (SvDockManager), its dock model pinned by a test; spike: a panel mounted once and moved into its pane keeps the viewer's WebGPU device through tab switches, drags, floating, maximize and auto-hide (the library itself rebuilds a moved pane)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
(Add `vite.config.ts` if Step 3 needed the inline setting.)

---

### Task 2: Portals

**Files:**
- Create: `src/lib/workspace/portals.ts`
- Test: `src/lib/workspace/portals.test.ts`

**Interfaces:**
- Produces:
  - `type SizeWatch = (el: HTMLElement, onSize: (width: number, height: number) => void) => () => void`
  - `resizeWatch: SizeWatch` (ResizeObserver)
  - `interface Portals { body(id: string): (el: HTMLElement) => () => void; slot(id: string): (el: HTMLElement) => () => void; visible: Readable<ReadonlyMap<string, boolean>> }`
  - `createPortals(watch?: SizeWatch): Portals`

- [ ] **Step 1: Write the failing tests**

Create `src/lib/workspace/portals.test.ts`:

```ts
// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { createPortals, type SizeWatch } from './portals';

function setup() {
    const watched = new Map<HTMLElement, (w: number, h: number) => void>();
    const watch: SizeWatch = (el, cb) => {
        watched.set(el, cb);
        return () => watched.delete(el);
    };
    const portals = createPortals(watch);
    const home = document.createElement('div');
    const body = document.createElement('div');
    home.appendChild(body);
    document.body.append(home);
    const slot = () => {
        const el = document.createElement('div');
        document.body.append(el);
        return el;
    };
    const size = (el: HTMLElement, w: number, h: number) => watched.get(el)?.(w, h);
    const shown = () => get(portals.visible).get('viewer') ?? false;
    return { portals, home, body, slot, size, shown, watched };
}

// A pane's content is one element moved between its home and the slot the dock shows it in: never
// re-created (the viewer's WebGPU renderer lives in it).
describe('portals', () => {
    it('a body waits at home while no slot shows it', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(t.home);
        expect(t.shown()).toBe(false);
    });

    it('moves into its slot as the same element', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const s = t.slot();
        t.portals.slot('viewer')(s);
        expect(s.firstElementChild).toBe(t.body);
    });

    it('the latest slot wins; its removal hands the body back to the earlier slot, then home', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const a = t.slot(), b = t.slot();
        const offA = t.portals.slot('viewer')(a);
        const offB = t.portals.slot('viewer')(b);
        expect(t.body.parentElement).toBe(b);
        offB();
        expect(t.body.parentElement).toBe(a);
        offA();
        expect(t.body.parentElement).toBe(t.home);
    });

    it('a slot attached before its body receives it when the body arrives', () => {
        const t = setup();
        const s = t.slot();
        t.portals.slot('viewer')(s);
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(s);
    });

    it('is visible only while its slot has a size', () => {
        const t = setup();
        t.portals.body('viewer')(t.body);
        const s = t.slot();
        const off = t.portals.slot('viewer')(s);
        expect(t.shown()).toBe(false);
        t.size(s, 400, 300);
        expect(t.shown()).toBe(true);
        t.size(s, 0, 0);
        expect(t.shown()).toBe(false);
        t.size(s, 400, 300);
        off();
        expect(t.shown()).toBe(false);
        expect(t.watched.has(s)).toBe(false);
    });

    it("a body's teardown sends it home (a re-run attachment finds its home again)", () => {
        const t = setup();
        const off = t.portals.body('viewer')(t.body);
        const s = t.slot();
        t.portals.slot('viewer')(s);
        off();
        expect(t.body.parentElement).toBe(t.home);
        t.portals.body('viewer')(t.body);
        expect(t.body.parentElement).toBe(s);
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/portals.test.ts`
Expected: FAIL — `Failed to resolve import "./portals"`.

- [ ] **Step 3: Implement**

Create `src/lib/workspace/portals.ts`:

```ts
// Workspace panels mounted once and moved, never re-created: the dock library renders a pane's
// snippet inside its tab group, so a drag, a float, an auto-hide or a maximize would rebuild it (the
// viewer's WebGPU renderer too). Each panel's body lives in its home (a hidden parking area) and is
// appended into the slot the dock renders for its pane — the latest one, if several — or goes home
// when none is left. A pane is visible while its slot has a size (an inactive tab, a closed or
// collapsed pane has no slot, or none with a size).
import { writable, type Readable } from 'svelte/store';

/** Watches an element's size; returns the stop. */
export type SizeWatch = (el: HTMLElement, onSize: (width: number, height: number) => void) => () => void;

export const resizeWatch: SizeWatch = (el, onSize) => {
    const ro = new ResizeObserver(([e]) => onSize(e.contentRect.width, e.contentRect.height));
    ro.observe(el);
    return () => ro.disconnect();
};

export interface Portals {
    /** The panel's body (its parent at attach time is its home). */
    body(id: string): (el: HTMLElement) => () => void;
    /** Where the dock shows the pane. */
    slot(id: string): (el: HTMLElement) => () => void;
    /** Pane id → shown with a size. */
    visible: Readable<ReadonlyMap<string, boolean>>;
}

interface Slot { el: HTMLElement; sized: boolean; stop: () => void }

export function createPortals(watch: SizeWatch = resizeWatch): Portals {
    const bodies = new Map<string, { el: HTMLElement; home: HTMLElement }>();
    const slots = new Map<string, Slot[]>();
    let shown = new Map<string, boolean>();
    const visible = writable<ReadonlyMap<string, boolean>>(shown);

    function place(id: string): void {
        const top = slots.get(id)?.at(-1);
        const b = bodies.get(id);
        if (b) {
            const target = top?.el ?? b.home;
            if (b.el.parentElement !== target) target.appendChild(b.el);
        }
        const now = !!top?.sized;
        if ((shown.get(id) ?? false) !== now) {
            shown = new Map(shown).set(id, now);
            visible.set(shown);
        }
    }

    return {
        body: (id) => (el) => {
            const home = el.parentElement as HTMLElement;
            bodies.set(id, { el, home });
            place(id);
            return () => {
                if (bodies.get(id)?.el !== el) return;
                bodies.delete(id);
                if (el.parentElement !== home) home.appendChild(el);
            };
        },
        slot: (id) => (el) => {
            const entry: Slot = { el, sized: false, stop: () => {} };
            slots.set(id, [...(slots.get(id) ?? []), entry]);
            entry.stop = watch(el, (w, h) => {
                entry.sized = w > 0 && h > 0;
                place(id);
            });
            place(id);
            return () => {
                entry.stop();
                slots.set(id, (slots.get(id) ?? []).filter((s) => s !== entry));
                place(id);
            };
        },
        visible,
    };
}
```

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/workspace/portals.test.ts`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/workspace/portals.ts src/lib/workspace/portals.test.ts
git commit -m "workspace/portals: a panel mounted once in its home, moved into the slot the dock shows it in (the latest, else home), visible while that slot has a size — a moved pane never rebuilt

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Layout helpers — presets, sync with the plots, saved layouts

**Files:**
- Create: `src/lib/workspace/layout.ts`
- Test: `src/lib/workspace/layout.test.ts`

**Interfaces:**
- Consumes: `@svgrid/grid` — `addPaneToMain, allManagerIds, allManagerPaneIds, allPaneIds, dedupeManagerNodeIds, dockInto, dockManagerClosePane, dockNormalize, findTabsWithPane` and types `DockManagerState, DockNode, DockGroup, DockPane, DockTabs`.
- Produces:
  - `type PaneKind = 'viewer' | 'stats' | 'ranger' | 'plot'`; `interface PaneInfo { id: string; title: string; kind: PaneKind }`
  - `type PresetName = '3d' | 'plots' | 'both'`; `PRESETS: PresetName[]`
  - `FIXED_PANES: readonly PaneInfo[]`; `plotPaneId(plotId: number): string`
  - `knownPanes(plots: readonly { id: number; title: string }[]): PaneInfo[]`
  - `createIdGen(state: DockManagerState): () => string`
  - `presetLayout(name: PresetName, panes: readonly PaneInfo[]): DockManagerState`
  - `syncPanes(state: DockManagerState, panes: readonly PaneInfo[], hidden: ReadonlySet<string>): DockManagerState` (same object when unchanged)
  - `interface SavedWorkspace { dock: DockManagerState; hidden: string[] }`; `parseSaved(raw: string | null): SavedWorkspace | null`; `serialize(w: SavedWorkspace): string`
  - `presetFromQuery(search: URLSearchParams): PresetName | null`

- [ ] **Step 1: Write the failing tests**

Create `src/lib/workspace/layout.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { allManagerIds, allManagerPaneIds, allPaneIds, findTabsWithPane, type DockManagerState, type DockNode } from '@svgrid/grid';
import { createIdGen, knownPanes, parseSaved, presetFromQuery, presetLayout, PRESETS, serialize, syncPanes } from './layout';

const plots = [{ id: 0, title: 'Height · Speed' }, { id: 1, title: 'Pitch' }, { id: 2, title: 'Actuators' }];
const panes = knownPanes(plots);
const ids = (s: DockManagerState) => [...allManagerPaneIds(s)].sort();
const wellFormed = (n: DockNode | null): boolean =>
    !n || n.type === 'tabs' || (n.children.length >= 2 && n.children.every(wellFormed));

describe('workspace layout', () => {
    it('knows the viewer, the stats, the time window and a pane per plot', () => {
        expect(panes.map((p) => p.id)).toEqual(['viewer', 'stats', 'ranger', 'plot:0', 'plot:1', 'plot:2']);
        expect(panes[3].title).toBe('Height · Speed');
    });

    it('every preset shows every pane once, unique node ids, no empty or single-child group', () => {
        for (const name of PRESETS) {
            const s = presetLayout(name, panes);
            expect(ids(s)).toEqual(panes.map((p) => p.id).sort());
            const all = allManagerIds(s);
            expect(new Set(all).size).toBe(all.length);
            expect(wellFormed(s.main)).toBe(true);
        }
    });

    it('3D: every pane a tab of one group, the viewer in front', () => {
        const s = presetLayout('3d', panes);
        expect(s.main?.type === 'tabs' && s.main.panes[s.main.active].id).toBe('viewer');
    });

    it('Plots: stats, plots and time window stacked; the viewer at the right edge', () => {
        const s = presetLayout('plots', panes);
        expect(s.main?.type === 'group' && s.main.direction).toBe('column');
        expect(allPaneIds(s.main!)).toEqual(['stats', 'plot:0', 'plot:1', 'plot:2', 'ranger']);
        expect(s.autoHide.map((e) => [e.side, e.leaf.panes.map((p) => p.id)])).toEqual([['right', ['viewer']]]);
    });

    it('Both: the viewer left, stats and plots right, the time window along the bottom', () => {
        const s = presetLayout('both', panes);
        expect(s.main?.type === 'group' && s.main.direction).toBe('column');
        expect(allPaneIds(s.main!)).toEqual(['viewer', 'stats', 'plot:0', 'plot:1', 'plot:2', 'ranger']);
    });

    it('a preset leaves out the panes it is not given (hidden ones)', () => {
        const s = presetLayout('both', panes.filter((p) => p.id !== 'viewer' && p.id !== 'stats'));
        expect(ids(s)).toEqual(['plot:0', 'plot:1', 'plot:2', 'ranger']);
        expect(wellFormed(s.main)).toBe(true);
    });

    describe('in step with the plots', () => {
        const both = presetLayout('both', panes);

        it('the same layout back when nothing changed', () => {
            expect(syncPanes(both, panes, new Set())).toBe(both);
        });

        it('a new plot docks below the last plot, in a group of its own', () => {
            const s = syncPanes(both, knownPanes([...plots, { id: 7, title: 'New' }]), new Set());
            const order = allPaneIds(s.main!);
            expect(order.indexOf('plot:7')).toBe(order.indexOf('plot:2') + 1);
            expect(findTabsWithPane(s.main!, 'plot:7')!.panes.map((p) => p.id)).toEqual(['plot:7']);
        });

        it('with the plots tabbed (3D), a new plot is one more tab', () => {
            const s = syncPanes(presetLayout('3d', panes), knownPanes([...plots, { id: 7, title: 'New' }]), new Set());
            expect(s.main?.type === 'tabs' && s.main.panes.map((p) => p.id)).toContain('plot:7');
        });

        it("a deleted plot's pane goes; a renamed plot's tab follows", () => {
            const s = syncPanes(both, knownPanes([plots[0], { id: 1, title: 'Attitude' }]), new Set());
            expect(ids(s)).not.toContain('plot:2');
            expect(findTabsWithPane(s.main!, 'plot:1')!.panes[0].title).toBe('Attitude');
        });

        it('a hidden pane is not brought back; one neither shown nor hidden is', () => {
            const without = syncPanes(both, panes.filter((p) => p.id !== 'stats'), new Set());
            expect(ids(syncPanes(without, panes, new Set(['stats'])))).not.toContain('stats');
            expect(ids(syncPanes(without, panes, new Set()))).toContain('stats');
        });

        it('everything closed, a reopened pane fills the dock', () => {
            const empty: DockManagerState = { main: null, floating: [], autoHide: [] };
            const hidden = new Set(panes.map((p) => p.id).filter((id) => id !== 'viewer'));
            const s = syncPanes(empty, panes, hidden);
            expect(s.main?.type === 'tabs' && s.main.panes.map((p) => p.id)).toEqual(['viewer']);
        });
    });

    it('fresh node ids never collide with a restored layout', () => {
        const s = presetLayout('both', panes);
        const gen = createIdGen(s);
        const taken = new Set(allManagerIds(s));
        for (let i = 0; i < 20; i++) expect(taken.has(gen())).toBe(false);
    });

    describe('saved layouts', () => {
        it('read back as written', () => {
            const dock = presetLayout('both', panes);
            expect(parseSaved(serialize({ dock, hidden: ['stats'] }))).toEqual({ dock: { ...dock, maximizedLeaf: null }, hidden: ['stats'] });
        });

        it('unreadable ones are refused (nothing, not JSON, another version, a broken tree)', () => {
            expect(parseSaved(null)).toBeNull();
            expect(parseSaved('{')).toBeNull();
            expect(parseSaved(JSON.stringify({ version: 2, dock: presetLayout('both', panes), hidden: [] }))).toBeNull();
            const broken = { main: { type: 'group', id: 'g', direction: 'row', children: [{}], sizes: [1] }, floating: [], autoHide: [] };
            expect(parseSaved(JSON.stringify({ version: 1, dock: broken, hidden: [] }))).toBeNull();
        });

        it('duplicate node ids are renumbered, pane ids kept', () => {
            const dock: DockManagerState = {
                main: { type: 'group', id: 'g', direction: 'row', sizes: [0.5, 0.5], children: [
                    { type: 'tabs', id: 'x', panes: [{ id: 'viewer', title: '3D viewer' }], active: 0 },
                    { type: 'tabs', id: 'x', panes: [{ id: 'stats', title: 'Stats' }], active: 0 },
                ] },
                floating: [], autoHide: [],
            };
            const read = parseSaved(serialize({ dock, hidden: [] }))!;
            const all = allManagerIds(read.dock);
            expect(new Set(all).size).toBe(all.length);
            expect(allManagerPaneIds(read.dock)).toEqual(['viewer', 'stats']);
        });
    });

    it('?layout= names a preset, or nothing', () => {
        expect(presetFromQuery(new URLSearchParams('layout=3d'))).toBe('3d');
        expect(presetFromQuery(new URLSearchParams('layout=plots'))).toBe('plots');
        expect(presetFromQuery(new URLSearchParams('layout=grid'))).toBeNull();
        expect(presetFromQuery(new URLSearchParams(''))).toBeNull();
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/layout.test.ts`
Expected: FAIL — `Failed to resolve import "./layout"`.

- [ ] **Step 3: Implement**

Create `src/lib/workspace/layout.ts`:

```ts
// The workspace's panes and their layouts (the dock library's DockManagerState): the three presets,
// the dock kept in step with the graph setup's plots, and a saved layout read back.
import {
    addPaneToMain, allManagerIds, allManagerPaneIds, allPaneIds, dedupeManagerNodeIds, dockInto,
    dockManagerClosePane, dockNormalize, findTabsWithPane,
    type DockGroup, type DockManagerState, type DockNode, type DockPane, type DockTabs,
} from '@svgrid/grid';

export type PaneKind = 'viewer' | 'stats' | 'ranger' | 'plot';
export interface PaneInfo { id: string; title: string; kind: PaneKind }
export type PresetName = '3d' | 'plots' | 'both';
export const PRESETS: PresetName[] = ['3d', 'plots', 'both'];

export const FIXED_PANES: readonly PaneInfo[] = [
    { id: 'viewer', title: '3D viewer', kind: 'viewer' },
    { id: 'stats', title: 'Stats', kind: 'stats' },
    { id: 'ranger', title: 'Time window', kind: 'ranger' },
];
export const plotPaneId = (plotId: number): string => `plot:${plotId}`;

/** Every pane the workspace knows: the fixed ones, then one per plot in the setup's order. */
export function knownPanes(plots: readonly { id: number; title: string }[]): PaneInfo[] {
    return [...FIXED_PANES, ...plots.map((p) => ({ id: plotPaneId(p.id), title: p.title, kind: 'plot' as const }))];
}

/** Fresh node ids, unique against everything already in `state` (a restored layout included). */
export function createIdGen(state: DockManagerState): () => string {
    const taken = new Set(allManagerIds(state));
    let n = 0;
    return () => {
        let id: string;
        do id = `ws-${++n}`; while (taken.has(id));
        taken.add(id);
        return id;
    };
}

// The time window's tab group keeps room for its 40 px strip under the tab bar.
const toPane = (p: PaneInfo): DockPane => (p.kind === 'ranger' ? { id: p.id, title: p.title, minSize: 72 } : { id: p.id, title: p.title });
const leaf = (id: string, panes: PaneInfo[]): DockTabs | null => (panes.length ? { type: 'tabs', id, panes: panes.map(toPane), active: 0 } : null);

/** A row or column of the parts present, their weights renormalized; null when none is. */
function split(id: string, direction: 'row' | 'column', parts: [DockNode | null, number][]): DockNode | null {
    const kept = parts.filter((p): p is [DockNode, number] => p[0] !== null);
    if (kept.length === 0) return null;
    const total = kept.reduce((a, [, w]) => a + w, 0);
    const group: DockGroup = { type: 'group', id, direction, children: kept.map(([n]) => n), sizes: kept.map(([, w]) => w / total) };
    return dockNormalize(group);
}

export function presetLayout(name: PresetName, panes: readonly PaneInfo[]): DockManagerState {
    const of = (kind: PaneKind) => panes.filter((p) => p.kind === kind);
    const plots = of('plot');
    const plotParts = (weight: number): [DockNode | null, number][] => plots.map((p) => [leaf(`ws-${p.id}`, [p]), weight / plots.length]);
    if (name === '3d') {
        return { main: leaf('ws-main', [...of('viewer'), ...of('stats'), ...plots, ...of('ranger')]), floating: [], autoHide: [] };
    }
    if (name === 'plots') {
        const main = split('ws-root', 'column', [[leaf('ws-stats', of('stats')), 0.16], ...plotParts(0.78), [leaf('ws-ranger', of('ranger')), 0.06]]);
        const viewer = leaf('ws-viewer', of('viewer'));
        return { main, floating: [], autoHide: viewer ? [{ id: 'ws-ah-viewer', side: 'right', leaf: viewer, size: 720 }] : [] };
    }
    const right = split('ws-right', 'column', [[leaf('ws-stats', of('stats')), 0.2], ...plotParts(0.8)]);
    const top = split('ws-top', 'row', [[leaf('ws-viewer', of('viewer')), 0.55], [right, 0.45]]);
    return { main: split('ws-root', 'column', [[top, 0.92], [leaf('ws-ranger', of('ranger')), 0.08]]), floating: [], autoHide: [] };
}

function retitleLeaf(l: DockTabs, known: Map<string, PaneInfo>): DockTabs {
    let changed = false;
    const panes = l.panes.map((p) => {
        const title = known.get(p.id)?.title;
        if (title === undefined || title === p.title) return p;
        changed = true;
        return { ...p, title };
    });
    return changed ? { ...l, panes } : l;
}
function retitleNode(n: DockNode, known: Map<string, PaneInfo>): DockNode {
    if (n.type === 'tabs') return retitleLeaf(n, known);
    let changed = false;
    const children = n.children.map((c) => {
        const r = retitleNode(c, known);
        if (r !== c) changed = true;
        return r;
    });
    return changed ? { ...n, children } : n;
}
function retitle(s: DockManagerState, known: Map<string, PaneInfo>): DockManagerState {
    const main = s.main && retitleNode(s.main, known);
    const floating = s.floating.map((w) => { const l = retitleLeaf(w.leaf, known); return l === w.leaf ? w : { ...w, leaf: l }; });
    const autoHide = s.autoHide.map((e) => { const l = retitleLeaf(e.leaf, known); return l === e.leaf ? e : { ...e, leaf: l }; });
    const same = main === s.main && floating.every((w, i) => w === s.floating[i]) && autoHide.every((e, i) => e === s.autoHide[i]);
    return same ? s : { ...s, main, floating, autoHide };
}

/** The dock in step with the known panes: panes of deleted plots removed, titles current, a known
 *  pane neither shown nor hidden added — a plot next to the last plot (one more tab where the plots
 *  are tabbed, else below it), anything else as a tab of the first group. The same object back when
 *  nothing changed. */
export function syncPanes(state: DockManagerState, panes: readonly PaneInfo[], hidden: ReadonlySet<string>): DockManagerState {
    const known = new Map(panes.map((p) => [p.id, p]));
    let s = state;
    for (const id of allManagerPaneIds(s)) if (!known.has(id)) s = dockManagerClosePane(s, id);
    s = retitle(s, known);
    const present = new Set(allManagerPaneIds(s));
    let gen: (() => string) | null = null;
    for (const p of panes) {
        if (present.has(p.id) || hidden.has(p.id)) continue;
        gen ??= createIdGen(s);
        const lastPlot = p.kind === 'plot' && s.main ? allPaneIds(s.main).filter((id) => id.startsWith('plot:')).at(-1) : undefined;
        const target = lastPlot && s.main ? findTabsWithPane(s.main, lastPlot) : null;
        s = target && s.main
            ? { ...s, main: dockInto(s.main, target.id, toPane(p), target.panes.length > 1 ? 'center' : 'bottom', gen) }
            : addPaneToMain(s, toPane(p), gen);
        present.add(p.id);
    }
    return s;
}

export interface SavedWorkspace { dock: DockManagerState; hidden: string[] }

const isPane = (p: unknown): boolean => !!p && typeof (p as DockPane).id === 'string' && typeof (p as DockPane).title === 'string';
const isLeaf = (n: unknown): n is DockTabs => {
    const t = n as DockTabs;
    return !!t && t.type === 'tabs' && typeof t.id === 'string' && Array.isArray(t.panes) && t.panes.every(isPane) && typeof t.active === 'number';
};
function isNode(n: unknown): n is DockNode {
    if (isLeaf(n)) return true;
    const g = n as DockGroup;
    return !!g && g.type === 'group' && typeof g.id === 'string' && (g.direction === 'row' || g.direction === 'column')
        && Array.isArray(g.children) && g.children.length > 0 && g.children.every(isNode)
        && Array.isArray(g.sizes) && g.sizes.length === g.children.length && g.sizes.every((x) => typeof x === 'number');
}
const isNum = (x: unknown): boolean => typeof x === 'number' && Number.isFinite(x);

/** A saved workspace, or null when it cannot be read (then the caller takes the Both preset). */
export function parseSaved(raw: string | null): SavedWorkspace | null {
    if (!raw) return null;
    try {
        const v = JSON.parse(raw) as { version?: unknown; dock?: Record<string, unknown>; hidden?: unknown };
        const d = v?.dock;
        if (v?.version !== 1 || !d || !(d.main === null || isNode(d.main)) || !Array.isArray(d.floating) || !Array.isArray(d.autoHide)) return null;
        const floatingOk = d.floating.every((w: Record<string, unknown>) => w && typeof w.id === 'string' && isLeaf(w.leaf) && [w.x, w.y, w.width, w.height, w.z].every(isNum));
        const autoHideOk = d.autoHide.every((e: Record<string, unknown>) => e && typeof e.id === 'string' && isLeaf(e.leaf) && ['left', 'right', 'top', 'bottom'].includes(e.side as string) && isNum(e.size));
        if (!floatingOk || !autoHideOk) return null;
        const hidden = Array.isArray(v.hidden) ? v.hidden.filter((h): h is string => typeof h === 'string') : [];
        const dock = { main: d.main, floating: d.floating, autoHide: d.autoHide, maximizedLeaf: null } as DockManagerState;
        return { dock: dedupeManagerNodeIds(dock), hidden };
    } catch {
        return null;
    }
}

export const serialize = (w: SavedWorkspace): string => JSON.stringify({ version: 1, dock: w.dock, hidden: w.hidden });

/** `?layout=3d|plots|both` (the /viewer redirect asks for 3d). */
export function presetFromQuery(search: URLSearchParams): PresetName | null {
    const v = search.get('layout');
    return PRESETS.includes(v as PresetName) ? (v as PresetName) : null;
}
```

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/workspace/layout.test.ts`
Expected: PASS (18 tests). If "read back as written" fails only on `maximizedLeaf` (the library dropping a null key), compare the read-back without it and ledger the ruling.

- [ ] **Step 5: Commit**

```bash
git add src/lib/workspace/layout.ts src/lib/workspace/layout.test.ts
git commit -m "workspace/layout: the panes (viewer, stats, time window, a pane per plot), the 3D / Plots / Both presets, the dock kept in step with the plots (a new plot beside the last, a deleted one gone, titles current, closed panes left closed) and a saved layout read back or refused

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: The workspace store

**Files:**
- Create: `src/lib/workspace/store.ts`
- Test: `src/lib/workspace/store.test.ts`

**Interfaces:**
- Consumes (Task 3): `parseSaved, presetLayout, serialize, syncPanes, PaneInfo, PresetName`.
- Produces:
  - `WORKSPACE_KEY = 'fcs-workspace'`
  - `interface WorkspaceState { dock: DockManagerState; hidden: ReadonlySet<string> }`
  - `createWorkspace(storage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'> | null)` returning `{ subscribe, load(panes), changed(dock, panes), sync(panes), preset(name, panes), reset(panes), reopen(id, panes) }` (all `panes: readonly PaneInfo[]`)
  - `workspace` (the app's instance on localStorage)

- [ ] **Step 1: Write the failing tests**

Create `src/lib/workspace/store.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { allManagerPaneIds, closeWindow, dockManagerClosePane, dockPaneOnto, floatPane } from '@svgrid/grid';
import { createWorkspace, WORKSPACE_KEY } from './store';
import { knownPanes, presetLayout, serialize } from './layout';

function memory(initial: Record<string, string> = {}) {
    const map = new Map(Object.entries(initial));
    return {
        map,
        getItem: (k: string) => map.get(k) ?? null,
        setItem: (k: string, v: string) => void map.set(k, v),
        removeItem: (k: string) => void map.delete(k),
    };
}
const plots = [{ id: 0, title: 'A' }, { id: 1, title: 'B' }];
const panes = knownPanes(plots);
const shown = (w: ReturnType<typeof createWorkspace>) => [...allManagerPaneIds(get(w).dock)].sort();
let n = 0;
const gen = () => `t-${++n}`;

describe('workspace store', () => {
    it('nothing saved: the Both preset, saved', () => {
        const s = memory();
        const w = createWorkspace(s);
        w.load(panes);
        expect(get(w).dock).toEqual(presetLayout('both', panes));
        expect(s.map.has(WORKSPACE_KEY)).toBe(true);
    });

    it('a saved layout comes back reconciled (a plot added since, a deleted one gone)', () => {
        const w = createWorkspace(memory({ [WORKSPACE_KEY]: serialize({ dock: presetLayout('3d', panes), hidden: [] }) }));
        w.load(knownPanes([plots[0], { id: 5, title: 'E' }]));
        expect(shown(w)).toEqual(['plot:0', 'plot:5', 'ranger', 'stats', 'viewer']);
    });

    it('an unreadable saved layout falls back to Both', () => {
        const w = createWorkspace(memory({ [WORKSPACE_KEY]: 'not json' }));
        w.load(panes);
        expect(get(w).dock).toEqual(presetLayout('both', panes));
    });

    it('the layout survives a reload (a new store reads what the last one wrote)', () => {
        const s = memory();
        const a = createWorkspace(s);
        a.load(panes);
        a.preset('3d', panes);
        const b = createWorkspace(s);
        b.load(panes);
        expect(get(b).dock.main?.type).toBe('tabs');
    });

    it('a pane the user closed is hidden, stays hidden, and comes back when reopened', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'plot:1'), panes);
        expect([...get(w).hidden]).toEqual(['plot:1']);
        w.sync(panes);
        expect(shown(w)).not.toContain('plot:1');
        w.reopen('plot:1', panes);
        expect(shown(w)).toContain('plot:1');
        expect(get(w).hidden.size).toBe(0);
    });

    it('a floating window closed with several panes hides them all (no close event per pane)', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        let d = floatPane(get(w).dock, 'plot:0', { x: 10, y: 10, width: 300, height: 200 }, gen);
        d = dockPaneOnto(d, 'plot:1', d.floating[0].leaf.id, 'center', gen);
        d = closeWindow(d, d.floating[0].id);
        w.changed(d, panes);
        expect([...get(w).hidden].sort()).toEqual(['plot:0', 'plot:1']);
    });

    it('a preset keeps closed panes closed; reset shows every pane again', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'stats'), panes);
        w.preset('plots', panes);
        expect(shown(w)).not.toContain('stats');
        w.reset(panes);
        expect(shown(w)).toContain('stats');
        expect(get(w).hidden.size).toBe(0);
    });

    it('a closed plot deleted from the setup is forgotten', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'plot:1'), panes);
        w.sync(knownPanes([plots[0]]));
        expect(get(w).hidden.size).toBe(0);
    });

    it('storage refusing to save keeps the layout for the session', () => {
        const w = createWorkspace({ getItem: () => null, setItem: () => { throw new Error('quota'); }, removeItem: () => {} });
        w.load(panes);
        expect(get(w).dock.main).not.toBeNull();
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/store.test.ts`
Expected: FAIL — `Failed to resolve import "./store"`.

- [ ] **Step 3: Implement**

Create `src/lib/workspace/store.ts`:

```ts
// The workspace: where each pane is (the dock's state) and which panes the user closed, remembered
// per browser (localStorage 'fcs-workspace') and kept in step with the graph setup's plots. A known
// pane missing from the dock after a change was closed by the user (a tab's ×, a floating window's
// close — which closes all its panes in one event): it stays hidden until reopened from Panels.
import { get, writable } from 'svelte/store';
import { allManagerPaneIds, type DockManagerState } from '@svgrid/grid';
import { parseSaved, presetLayout, serialize, syncPanes, type PaneInfo, type PresetName } from './layout';

export const WORKSPACE_KEY = 'fcs-workspace';
export interface WorkspaceState { dock: DockManagerState; hidden: ReadonlySet<string> }
type Storage_ = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

export function createWorkspace(storage: Storage_ | null) {
    const state = writable<WorkspaceState>({ dock: { main: null, floating: [], autoHide: [] }, hidden: new Set() });
    const commit = (next: WorkspaceState): void => {
        state.set(next);
        try {
            storage?.setItem(WORKSPACE_KEY, serialize({ dock: next.dock, hidden: [...next.hidden] }));
        } catch {
            // storage full or blocked: the layout lasts the session
        }
    };
    const onlyKnown = (hidden: Iterable<string>, panes: readonly PaneInfo[]) => new Set([...hidden].filter((h) => panes.some((p) => p.id === h)));

    return {
        subscribe: state.subscribe,
        /** The saved layout reconciled with the known panes, else the Both preset. */
        load(panes: readonly PaneInfo[]): void {
            let saved = null;
            try {
                saved = parseSaved(storage?.getItem(WORKSPACE_KEY) ?? null);
            } catch {
                saved = null;
            }
            const hidden = onlyKnown(saved?.hidden ?? [], panes);
            commit({ dock: saved ? syncPanes(saved.dock, panes, hidden) : presetLayout('both', panes), hidden });
        },
        /** After a change in the dock: a known pane gone from it was closed. */
        changed(dock: DockManagerState, panes: readonly PaneInfo[]): void {
            const present = new Set(allManagerPaneIds(dock));
            const hidden = new Set(get(state).hidden);
            for (const p of panes) if (!present.has(p.id)) hidden.add(p.id);
            commit({ dock, hidden });
        },
        /** The graph setup changed: panes added, removed, renamed. */
        sync(panes: readonly PaneInfo[]): void {
            const cur = get(state);
            const hidden = onlyKnown(cur.hidden, panes);
            const dock = syncPanes(cur.dock, panes, hidden);
            if (dock !== cur.dock || hidden.size !== cur.hidden.size) commit({ dock, hidden });
        },
        /** A preset; closed panes stay closed. */
        preset(name: PresetName, panes: readonly PaneInfo[]): void {
            const cur = get(state);
            commit({ dock: presetLayout(name, panes.filter((p) => !cur.hidden.has(p.id))), hidden: cur.hidden });
        },
        /** Every pane shown again, as Both. */
        reset(panes: readonly PaneInfo[]): void {
            commit({ dock: presetLayout('both', panes), hidden: new Set() });
        },
        reopen(id: string, panes: readonly PaneInfo[]): void {
            const cur = get(state);
            const hidden = new Set(cur.hidden);
            hidden.delete(id);
            commit({ dock: syncPanes(cur.dock, panes, hidden), hidden });
        },
    };
}

export const workspace = createWorkspace(typeof localStorage === 'undefined' ? null : localStorage);
```

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/workspace/store.test.ts`
Expected: PASS (9 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/workspace/store.ts src/lib/workspace/store.test.ts
git commit -m "workspace/store: the dock's state and the closed panes, saved per browser (fcs-workspace), reconciled with the plots on load (unreadable: Both), a pane gone from the dock after a change hidden until reopened (a floating window's close hides all its panes), presets keep closed panes closed, reset shows them all

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: The plot view

**Files:**
- Create: `src/lib/workspace/plotView.ts`
- Test: `src/lib/workspace/plotView.test.ts`

**Interfaces:**
- Produces: `WINDOWS = [10, 30, 60] as const`; `interface PlotViewState { live: boolean; window: number; range: [number, number] }`; `createPlotView()` → `{ subscribe, toggleLive(), setWindow(s: number), follow(time: readonly number[]), pick(range), zoom(range), interact() }`; `plotView`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/workspace/plotView.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { createPlotView } from './plotView';

// What every plot shows along x (and the time window's selection).
describe('plot view', () => {
    it('live: the last window of the data, clipped to the oldest sample', () => {
        const v = createPlotView();
        v.follow([0, 10, 50]);
        expect(get(v).range).toEqual([20, 50]);
        v.follow([0, 5]);
        expect(get(v).range).toEqual([0, 5]);
    });

    it('the window sets how much', () => {
        const v = createPlotView();
        v.setWindow(10);
        v.follow([0, 50]);
        expect(get(v).range).toEqual([40, 50]);
    });

    it('a range picked on the time window stops following', () => {
        const v = createPlotView();
        v.pick([3, 7]);
        v.follow([0, 100]);
        expect(get(v)).toMatchObject({ live: false, range: [3, 7] });
    });

    it("a chart's zoom echoing the live range changes nothing; a real zoom stops following", () => {
        const v = createPlotView();
        v.follow([0, 50]);
        v.zoom([20.005, 50]);
        expect(get(v).live).toBe(true);
        v.zoom([30, 40]);
        expect(get(v)).toMatchObject({ live: false, range: [30, 40] });
    });

    it('a tap on a chart stops following; live again follows', () => {
        const v = createPlotView();
        v.interact();
        expect(get(v).live).toBe(false);
        v.toggleLive();
        v.follow([0, 50]);
        expect(get(v)).toMatchObject({ live: true, range: [20, 50] });
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/plotView.test.ts`
Expected: FAIL — `Failed to resolve import "./plotView"`.

- [ ] **Step 3: Implement**

Create `src/lib/workspace/plotView.ts`:

```ts
// What every plot shows along x — live (the last `window` seconds of the data) or a range the user
// picked (the time window, a zoom, a tap) — shared by every plot panel and the time window.
import { writable } from 'svelte/store';

export const WINDOWS = [10, 30, 60] as const;
export interface PlotViewState { live: boolean; window: number; range: [number, number] }

export function createPlotView() {
    const { subscribe, update } = writable<PlotViewState>({ live: true, window: 30, range: [0, 10] });
    return {
        subscribe,
        toggleLive: () => update((s) => ({ ...s, live: !s.live })),
        setWindow: (window: number) => update((s) => ({ ...s, window })),
        /** Live: the range ends at the newest sample. */
        follow(time: readonly number[]): void {
            if (time.length === 0) return;
            update((s) => {
                if (!s.live) return s;
                const max = time[time.length - 1];
                const min = Math.max(time[0], max - s.window);
                return s.range[0] === min && s.range[1] === max ? s : { ...s, range: [min, max] };
            });
        },
        /** A range picked on the time window. */
        pick: (range: [number, number]) => update((s) => ({ ...s, live: false, range })),
        /** A chart's zoom; a live update echoed back (its min within 0.01 s) is no zoom. */
        zoom: (range: [number, number]) => update((s) => (Math.abs(range[0] - s.range[0]) > 0.01 ? { ...s, live: false, range } : s)),
        /** A tap or drag on a chart. */
        interact: () => update((s) => (s.live ? { ...s, live: false } : s)),
    };
}

export const plotView = createPlotView();
```

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/workspace/plotView.test.ts`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/workspace/plotView.ts src/lib/workspace/plotView.test.ts
git commit -m "workspace/plotView: live or paused, the 10 / 30 / 60 s window and the x range, out of the dashboard page so every plot panel and the time window share it

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Plot titles, and the editor opened at a plot

**Files:**
- Modify: `src/lib/types.ts:76-81` (PlotConfig), `src/lib/stores/graph-config.ts` (setTitle), `src/lib/components/GraphConfigEditor.svelte`
- Create: `src/lib/workspace/plotGroup.ts` (plotTitle), `src/lib/stores/graphEditor.ts`
- Test: `src/lib/workspace/plotGroup.test.ts`, `src/lib/stores/graphEditor.test.ts`, `src/lib/stores/graph-config.test.ts`

**Interfaces:**
- Produces: `PlotConfig.title?: string`; `graphConfig.setTitle(plotId: number, title: string)`; `plotTitle(plot: PlotConfig, index: number): string`; `graphEditor` store `{ open: boolean; plotId: number | null }` with `open(plotId?: number | null)`, `close()`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/workspace/plotGroup.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { plotTitle } from './plotGroup';

describe('plot title', () => {
    const series = [
        { key: 'h', label: 'Height', units: 'm' },
        { key: 'fcs_sample_rangefinder_distances_m_*', label: 'Range', units: 'm' },
        { key: 'v', label: 'Speed', units: 'm/s' },
    ];
    it("its title, else its series' labels joined", () => {
        expect(plotTitle({ id: 0, series, title: '  Flight  ' }, 0)).toBe('Flight');
        expect(plotTitle({ id: 0, series }, 0)).toBe('Height · Range · Speed');
        expect(plotTitle({ id: 0, series, title: '' }, 0)).toBe('Height · Range · Speed');
    });
    it('each label once; an empty plot by its place', () => {
        expect(plotTitle({ id: 0, series: [series[0], { key: 'h2', label: 'Height', units: 'm' }] }, 0)).toBe('Height');
        expect(plotTitle({ id: 3, series: [] }, 2)).toBe('Plot 3');
    });
});
```

Create `src/lib/stores/graphEditor.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { graphEditor } from './graphEditor';

describe('graph editor', () => {
    it('opens at a plot (a plot panel\'s ⚙), or at the top; closes', () => {
        graphEditor.open(4);
        expect(get(graphEditor)).toEqual({ open: true, plotId: 4 });
        graphEditor.open();
        expect(get(graphEditor)).toEqual({ open: true, plotId: null });
        graphEditor.close();
        expect(get(graphEditor)).toEqual({ open: false, plotId: null });
    });
});
```

Create `src/lib/stores/graph-config.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { graphConfig } from './graph-config';

describe('graph setup', () => {
    it("a plot's title is set, the other plots untouched", () => {
        const [first, second] = get(graphConfig).plots;
        graphConfig.setTitle(first.id, 'Flight');
        const plots = get(graphConfig).plots;
        expect(plots[0].title).toBe('Flight');
        expect(plots[1]).toEqual(second);
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/plotGroup.test.ts src/lib/stores/graphEditor.test.ts src/lib/stores/graph-config.test.ts`
Expected: FAIL — unresolved `./plotGroup`, `./graphEditor`; `graphConfig.setTitle is not a function`.

- [ ] **Step 3: Implement**

In `src/lib/types.ts`, PlotConfig becomes:

```ts
export interface PlotConfig {
    id: number;
    /** Shown on the plot's tab; empty: its series' labels. */
    title?: string;
    series: SeriesConfig[];
    // Scale config per unit (Y-axis range settings)
    scales?: Record<string, ScaleConfig>;
}
```

In `src/lib/stores/graph-config.ts`, after `removePlot(...) { ... },` add:

```ts
        setTitle(plotId: number, title: string) {
            update(state => {
                const newState = { ...state, plots: state.plots.map(p => (p.id === plotId ? { ...p, title } : p)) };
                saveConfig(newState);
                return newState;
            });
        },
```

Create `src/lib/workspace/plotGroup.ts`:

```ts
// A plot of the graph setup as its panel shows it: its title (and, from the dashboard page, its
// chart configuration).
import type { PlotConfig } from '$lib/types';

/** Its title; else its series' labels, each once, joined ("Height · Range · Speed"); else "Plot n". */
export function plotTitle(plot: PlotConfig, index: number): string {
    const title = plot.title?.trim();
    if (title) return title;
    const labels = [...new Set(plot.series.map((s) => s.label.trim()).filter(Boolean))];
    return labels.length ? labels.join(' · ') : `Plot ${index + 1}`;
}
```

Create `src/lib/stores/graphEditor.ts`:

```ts
// The graph setup's editor (GraphConfigEditor): open or closed, and the plot to show first (a plot
// panel's ⚙).
import { writable } from 'svelte/store';

export interface GraphEditorState { open: boolean; plotId: number | null }

function createGraphEditor() {
    const { subscribe, set } = writable<GraphEditorState>({ open: false, plotId: null });
    return {
        subscribe,
        open: (plotId: number | null = null) => set({ open: true, plotId }),
        close: () => set({ open: false, plotId: null }),
    };
}

export const graphEditor = createGraphEditor();
```

In `src/lib/components/GraphConfigEditor.svelte`:
- imports: add `import { graphEditor } from '$lib/stores/graphEditor';` and `import { plotTitle } from '$lib/workspace/plotGroup';`
- replace `let open = $state(false);` with:

```ts
    // Opened from the toolbar, or at a plot from its panel's ⚙ (scrolled to it).
    $effect(() => {
        const id = $graphEditor.open ? $graphEditor.plotId : null;
        if (id === null) return;
        requestAnimationFrame(() => document.getElementById(`plot-editor-${id}`)?.scrollIntoView({ block: 'start', behavior: 'smooth' }));
    });
```

- replace `<Sheet.Root bind:open>` with `<Sheet.Root bind:open={() => $graphEditor.open, (v) => (v ? graphEditor.open($graphEditor.plotId) : graphEditor.close())}>`
- the plot card: `<div class="border border-slate-200 rounded-lg bg-white">` becomes `<div id="plot-editor-{plot.id}" class="border border-slate-200 rounded-lg bg-white">`
- replace `<span class="text-sm font-medium text-slate-700">Plot {plotIndex + 1}</span>` with:

```svelte
                        <input class="h-7 min-w-0 flex-1 rounded border border-slate-200 bg-white px-2 text-sm font-medium text-slate-900 placeholder:text-slate-500"
                            aria-label="Plot {plotIndex + 1} title" value={plot.title ?? ''} placeholder={plotTitle({ ...plot, title: '' }, plotIndex)}
                            onchange={(e) => graphConfig.setTitle(plot.id, e.currentTarget.value)} />
```

and give that header row a gap: its `class="flex items-center justify-between px-3 py-2 ..."` becomes `class="flex items-center justify-between gap-2 px-3 py-2 ..."` (the rest of the class list unchanged).

- [ ] **Step 4: Run them to see them pass, and check the editor**

Run: `npx vitest run src/lib/workspace/plotGroup.test.ts src/lib/stores/graphEditor.test.ts src/lib/stores/graph-config.test.ts`
Expected: PASS (4 tests).
Then the Svelte autofixer on `src/lib/components/GraphConfigEditor.svelte` until it reports no issue.

- [ ] **Step 5: Commit**

```bash
git add src/lib/types.ts src/lib/stores/graph-config.ts src/lib/stores/graph-config.test.ts src/lib/stores/graphEditor.ts src/lib/stores/graphEditor.test.ts src/lib/workspace/plotGroup.ts src/lib/workspace/plotGroup.test.ts src/lib/components/GraphConfigEditor.svelte
git commit -m "plot titles: each plot's title edited in Configure Graphs (empty: its series' labels joined, e.g. Height · Range · Speed), the editor openable at a plot (graphEditor: a plot panel's ⚙ scrolls it into view)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: The plot, stats and time-window panels

**Files:**
- Modify: `src/lib/components/Chart.svelte`, `src/lib/components/Ranger.svelte`, `src/routes/+page.svelte` (its three event bindings only), `src/lib/workspace/plotGroup.ts`
- Create: `src/lib/workspace/PlotPanel.svelte`, `StatsPanel.svelte`, `RangerPanel.svelte`, `src/lib/workspace/testing/ChartStub.svelte`
- Test: `src/lib/workspace/plotGroup.test.ts` (extend), `src/lib/workspace/PlotPanel.svelte.test.ts`

**Interfaces:**
- Consumes: `plotView` (Task 5), `graphEditor` (Task 6).
- Produces:
  - `plotGroup(plot: PlotConfig, availableFields: string[]): PlotGroup` with `PlotGroup = { id: number; series: { key: string; label: string; unit: string; color: string; scale: string }[]; bands: { series: [number, number]; fill: string }[]; scales: Record<string, { auto: boolean; range?: [number, number] }>; axes: { scale: string; label: string }[] }`
  - `chartData(keys: string[], dataMap: Map<string, (number | null)[]>): [number[], ...(number | null)[][]]`
  - Chart props `fill?: boolean` (default false), `active?: boolean` (default true), `onZoom?: (range: [number, number]) => void`, `onInteract?: () => void`; Ranger prop `onChange?: (range: [number, number]) => void`
  - `PlotPanel` props `{ plot: PlotConfig; visible: boolean }`; `StatsPanel`, `RangerPanel` no props

- [ ] **Step 1: Write the failing tests**

Append to `src/lib/workspace/plotGroup.test.ts`:

```ts
import { chartData, plotGroup } from './plotGroup';

describe('plot chart configuration', () => {
    it('a y scale per unit (auto unless a range is set), an axis per unit, bands between series', () => {
        const g = plotGroup({
            id: 2,
            series: [
                { key: 'pos', label: 'Position', units: 'rad', bandWith: 'cmd' },
                { key: 'cmd', label: 'Command', units: 'rad' },
                { key: 'v', label: 'Speed', units: 'm/s' },
            ],
            scales: { 'm/s': { range: [0, 15] } },
        }, []);
        expect(g.scales).toEqual({ rad: { auto: true }, 'm/s': { auto: false, range: [0, 15] } });
        expect(g.axes).toEqual([{ scale: 'rad', label: 'rad' }, { scale: 'm/s', label: 'm/s' }]);
        expect(g.bands.map((b) => b.series)).toEqual([[1, 2]]);
        expect(g.series.map((s) => s.scale)).toEqual(['rad', 'rad', 'm/s']);
    });

    it('chart data: time first, a missing field as nulls', () => {
        const data = new Map<string, (number | null)[]>([['time', [0, 1]], ['a', [5, 6]]]);
        expect(chartData(['a', 'b'], data)).toEqual([[0, 1], [5, 6], [null, null]]);
    });
});
```

Create `src/lib/workspace/testing/ChartStub.svelte`:

```svelte
<!-- Chart's stand-in in component tests (uPlot needs a canvas): records its props. -->
<script lang="ts">
    let props: Record<string, unknown> = $props();
    $effect(() => {
        (globalThis as { __chartProps?: Record<string, unknown> }).__chartProps = { ...props };
    });
</script>
```

Create `src/lib/workspace/PlotPanel.svelte.test.ts`:

```ts
// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';

vi.mock('$lib/components/Chart.svelte', async () => ({ default: (await import('./testing/ChartStub.svelte')).default }));

import PlotPanel from './PlotPanel.svelte';
import { graphEditor } from '$lib/stores/graphEditor';

const plot = { id: 4, title: 'Height', series: [{ key: 'h', label: 'Height', units: 'm' }] };
const chartProps = () => (globalThis as { __chartProps?: Record<string, unknown> }).__chartProps!;

function render(visible: boolean) {
    const props = $state({ plot, visible });
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(PlotPanel, { target, props });
    flushSync();
    return { props, target, destroy: () => { unmount(c); target.remove(); } };
}

describe('PlotPanel', () => {
    it('its ⚙ opens the graph setup at this plot', () => {
        const t = render(true);
        (t.target.querySelector('button[aria-label="Configure this plot"]') as HTMLButtonElement).click();
        expect(get(graphEditor)).toEqual({ open: true, plotId: 4 });
        t.destroy();
    });

    it('draws only while visible (caught up when shown), filling its pane', () => {
        const t = render(false);
        expect(chartProps()).toMatchObject({ active: false, fill: true });
        t.props.visible = true;
        flushSync();
        expect(chartProps().active).toBe(true);
        t.destroy();
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/plotGroup.test.ts src/lib/workspace/PlotPanel.svelte.test.ts`
Expected: FAIL — `plotGroup` / `chartData` not exported; `./PlotPanel.svelte` not found.

- [ ] **Step 3: Implement — the chart configuration**

Append to `src/lib/workspace/plotGroup.ts` (moved from the dashboard page's `plotGroups`, same rules):

```ts
import { expandSeries } from '$lib/stores/graphFields';
import { getColor } from '$lib/utils/colors';

export interface PlotGroup {
    id: number;
    series: { key: string; label: string; unit: string; color: string; scale: string }[];
    bands: { series: [number, number]; fill: string }[];
    scales: Record<string, { auto: boolean; range?: [number, number] }>;
    axes: { scale: string; label: string }[];
}

/** A plot's chart: its series ('*' patterns expanded), a y scale and axis per unit (auto unless a
 *  range is set), a band between a series and its `bandWith`. */
export function plotGroup(plot: PlotConfig, availableFields: string[]): PlotGroup {
    const expanded = expandSeries(plot.series, availableFields);
    const units = [...new Set(expanded.map((s) => s.units))];
    const series = expanded.map((s, i) => ({ key: s.key, label: s.label, unit: s.units, color: getColor(i), scale: s.units }));
    const bands: PlotGroup['bands'] = [];
    expanded.forEach((s, i) => {
        if (!s.bandWith) return;
        const j = expanded.findIndex((t) => t.key === s.bandWith);
        // uPlot series indices are 1-based (0 is time)
        if (j !== -1) bands.push({ series: [i + 1, j + 1], fill: series[i].color + '1A' });
    });
    const scales: PlotGroup['scales'] = {};
    for (const unit of units) {
        const range = plot.scales?.[unit]?.range;
        scales[unit] = Array.isArray(range) ? { auto: false, range } : { auto: true };
    }
    return { id: plot.id, series, bands, scales, axes: units.map((unit) => ({ scale: unit, label: unit })) };
}

/** A chart's data: the time column, then each key's column (nulls when missing). */
export function chartData(keys: string[], dataMap: Map<string, (number | null)[]>): [number[], ...(number | null)[][]] {
    const t = (dataMap.get('time') ?? []) as number[];
    return [t, ...keys.map((k) => dataMap.get(k) ?? new Array<number | null>(t.length).fill(null))];
}
```

(Move these two imports to the top of the file with the existing `import type { PlotConfig }`.)

- [ ] **Step 4: Implement — Chart and Ranger**

`src/lib/components/Chart.svelte`:
- after `export let axes ...` add:

```ts
    // Fill the container's height (a dock pane) instead of 250 px; draw only while active (a hidden
    // pane skips drawing and catches up when shown).
    export let fill = false;
    export let active = true;
    export let onZoom: ((range: [number, number]) => void) | undefined = undefined;
    export let onInteract: (() => void) | undefined = undefined;

    const legendHeight = (): number => (u?.root.querySelector('.u-legend') as HTMLElement | null)?.offsetHeight ?? 0;
    const heightFor = (h: number): number => (fill ? Math.max(80, h - legendHeight()) : 250);
```

- remove `import ... createEventDispatcher` from the svelte import and the line `const dispatch = createEventDispatcher();`
- `dispatch('zoom', [chart.scales.x.min, chart.scales.x.max]);` → `onZoom?.([chart.scales.x.min, chart.scales.x.max!]);`
- the three `dispatch('interact')` → `onInteract?.()`
- in `buildOptions`, `height: 250,` → `height: heightFor(chartDiv?.clientHeight ?? 250),`
- in `createChart`, after `u = new uPlot(opts, data, chartDiv);` add `if (fill) u.setSize({ width: chartDiv.clientWidth, height: heightFor(chartDiv.clientHeight) });`
- the ResizeObserver callback → `if (u) u.setSize({ width: entries[0].contentRect.width, height: heightFor(entries[0].contentRect.height) });`
- `$: if (u && data) {` → `$: if (u && data && active) {`
- the root → `<div class="bg-white shadow-sm overflow-hidden {fill ? 'h-full' : ''}" bind:this={chartDiv}></div>`

`src/lib/components/Ranger.svelte`:
- remove `createEventDispatcher` from the import and `const dispatch = createEventDispatcher();`
- add `export let onChange: ((range: [number, number]) => void) | undefined = undefined;` after `export let viewRange`
- `dispatch('change', [min, max]);` → `onChange?.([min, max]);`

`src/routes/+page.svelte` (the dashboard, until Task 9 replaces it):
- `on:zoom={onChartZoom}` → `onZoom={(r) => onChartZoom(new CustomEvent('zoom', { detail: r }))}`
- `on:interact={() => isLive = false}` → `onInteract={() => (isLive = false)}`
- `on:change={onRangerChange}` → `onChange={(r) => onRangerChange(new CustomEvent('change', { detail: r }))}`

- [ ] **Step 5: Implement — the panels**

Create `src/lib/workspace/PlotPanel.svelte`:

```svelte
<!--
  PlotPanel — one plot of the graph setup in its dock pane: its chart filling the pane (the x range
  shared through plotView), ⚙ opening the setup's editor at this plot; drawing skipped while the pane
  is not visible, caught up when shown.
-->
<script lang="ts">
    import Chart from '$lib/components/Chart.svelte';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { graphEditor } from '$lib/stores/graphEditor';
    import { plotView } from './plotView';
    import { chartData, plotGroup } from './plotGroup';
    import type { PlotConfig } from '$lib/types';
    import { Settings } from '@lucide/svelte';

    let { plot, visible }: { plot: PlotConfig; visible: boolean } = $props();
    const group = $derived(plotGroup(plot, $graphConfig.availableFields));
</script>

<div class="relative h-full w-full bg-white">
    <button type="button" class="absolute top-1 right-1 z-10 flex h-7 w-7 items-center justify-center rounded border border-slate-200 bg-white/90 text-slate-600 hover:text-slate-900"
        aria-label="Configure this plot" title="Configure this plot" onclick={() => graphEditor.open(plot.id)}>
        <Settings class="h-4 w-4" />
    </button>
    <Chart fill active={visible}
        data={chartData(group.series.map((s) => s.key), $telemetry.data)}
        series={group.series.map((s) => ({ label: s.label, stroke: s.color, width: 1.5, scale: s.scale }))}
        bands={group.bands} scales={group.scales} axes={group.axes} syncKey="boat_sync"
        xRange={$plotView.range} onZoom={plotView.zoom} onInteract={plotView.interact} />
</div>
```

Create `src/lib/workspace/StatsPanel.svelte`:

```svelte
<!--
  StatsPanel — the attitude visualizer (the Pitch and Roll cards' fields) and the six stat cards, each
  showing the field Configure Graphs picked for it.
-->
<script lang="ts">
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import BoatScene from '$lib/components/BoatScene.svelte';
    import MiniStat from '$lib/components/MiniStat.svelte';
    import { STAT_CARDS, STAT_ROLES, type StatRole } from '$lib/types';

    const value = (role: StatRole): number | undefined => $telemetry.current[$graphConfig.stats[role]];
</script>

<div class="flex h-full w-full bg-white">
    <div class="relative w-[250px] shrink-0 border-r border-slate-200 bg-slate-100/50 md:w-[350px]">
        <BoatScene pitch={value('pitch') || 0} roll={value('roll') || 0} />
        <div class="pointer-events-none absolute bottom-2 left-2 font-mono text-[10px] text-slate-400">ATTITUDE VISUALIZER</div>
    </div>
    <div class="grid flex-1 grid-cols-6 items-center">
        {#each STAT_ROLES as role (role)}
            <MiniStat label={STAT_CARDS[role].label} value={value(role)} unit={STAT_CARDS[role].unit} color={STAT_CARDS[role].color} />
        {/each}
    </div>
</div>
```

Create `src/lib/workspace/RangerPanel.svelte`:

```svelte
<!-- RangerPanel — the time window: the Height card's history, the plots' shared range selected on it. -->
<script lang="ts">
    import Ranger from '$lib/components/Ranger.svelte';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { plotView } from './plotView';
    import { chartData } from './plotGroup';
</script>

<div class="h-full w-full bg-white">
    <Ranger data={chartData([$graphConfig.stats.height], $telemetry.data)} viewRange={$plotView.range} onChange={plotView.pick} />
</div>
```

- [ ] **Step 6: Run the tests, the autofixer and the type check**

Run: `npx vitest run src/lib/workspace/plotGroup.test.ts src/lib/workspace/PlotPanel.svelte.test.ts`
Expected: PASS (6 tests).
The Svelte autofixer on Chart.svelte, Ranger.svelte, PlotPanel.svelte, StatsPanel.svelte, RangerPanel.svelte, ChartStub.svelte until no issue (Chart and Ranger are legacy-mode files: keep them legacy).
Run: `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1`
Expected: `svelte-check found 7 errors` (the known ones).

- [ ] **Step 7: Commit**

```bash
git add src/lib/components/Chart.svelte src/lib/components/Ranger.svelte src/routes/+page.svelte src/lib/workspace/plotGroup.ts src/lib/workspace/plotGroup.test.ts src/lib/workspace/PlotPanel.svelte src/lib/workspace/PlotPanel.svelte.test.ts src/lib/workspace/StatsPanel.svelte src/lib/workspace/RangerPanel.svelte src/lib/workspace/testing/ChartStub.svelte
git commit -m "workspace panels: a plot (its chart filling the pane, drawing only while visible, ⚙ opening the setup at it), the stats (attitude visualizer and cards) and the time window; the plot chart configuration out of the dashboard page (plotGroup), Chart and Ranger events as callback props

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: The viewer as a panel

**Files:**
- Create: `src/lib/sim/viewerKeys.ts`; Test: `src/lib/sim/viewerKeys.test.ts`
- Modify: `src/lib/vessel/manualInputDevices.ts`; Test: `src/lib/vessel/manualInputDevices.test.ts` (extend)
- Move: `src/routes/viewer/+page.svelte` → `src/lib/sim/components/ViewerPanel.svelte`
- Create: `src/routes/viewer/+page.svelte` (a thin wrapper until Task 9)

**Interfaces:**
- Produces: `viewerKey(e: KeyboardEvent, visible: boolean): boolean`; `startManualInputDevices(opts?: { keysActive?: Readable<boolean> }): () => void`; `ViewerPanel` props `{ visible: boolean }`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/sim/viewerKeys.test.ts`:

```ts
// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';

const vo = vi.hoisted(() => ({
    toggleArrows: vi.fn(), cycleOverlay: vi.fn(), toggleDiagPanel: vi.fn(),
    toggleGraphicsPanel: vi.fn(), toggleExactSurface: vi.fn(), toggleHelp: vi.fn(),
}));
vi.mock('$lib/sim/stores/viewerOptions', () => ({ viewerOptions: vo }));

import { viewerKey } from './viewerKeys';

const key = (code: string, init: KeyboardEventInit = {}, target?: EventTarget) => {
    const e = new KeyboardEvent('keydown', { code, cancelable: true, ...init });
    if (target) Object.defineProperty(e, 'target', { value: target });
    return e;
};

describe('viewer shortcuts', () => {
    beforeEach(() => vi.clearAllMocks());

    it('F toggles the force arrows while the viewer is visible', () => {
        const e = key('KeyF');
        expect(viewerKey(e, true)).toBe(true);
        expect(vo.toggleArrows).toHaveBeenCalledOnce();
        expect(e.defaultPrevented).toBe(true);
    });

    it('nothing while the viewer is hidden (an inactive tab, closed, collapsed)', () => {
        const e = key('KeyF');
        expect(viewerKey(e, false)).toBe(false);
        expect(vo.toggleArrows).not.toHaveBeenCalled();
        expect(e.defaultPrevented).toBe(false);
    });

    it('nothing while typing in a field', () => {
        expect(viewerKey(key('KeyV', {}, document.createElement('input')), true)).toBe(false);
        expect(vo.toggleGraphicsPanel).not.toHaveBeenCalled();
    });

    it('H, and ? on any layout, open the help', () => {
        viewerKey(key('KeyH'), true);
        viewerKey(key('Slash', { key: '?' }), true);
        expect(vo.toggleHelp).toHaveBeenCalledTimes(2);
    });
});
```

Append to `src/lib/vessel/manualInputDevices.test.ts` (and add `import { writable } from 'svelte/store';` at the top):

```ts
describe('startManualInputDevices, keys following the viewer', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
    });
    afterEach(() => vi.useRealTimers());
    const lastFrame = () => mi.tick.mock.calls.at(-1)?.[1] as { turnKey: number } | undefined;

    it('ignores the keys while the viewer is hidden (not swallowed, not steering)', () => {
        const stop = startManualInputDevices({ keysActive: writable(false) });
        const e = new KeyboardEvent('keydown', { code: 'ArrowLeft', cancelable: true });
        window.dispatchEvent(e);
        expect(e.defaultPrevented).toBe(false);
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(0);
        stop();
    });

    it('releases held keys when the viewer hides (no turn left commanded)', () => {
        const active = writable(true);
        const stop = startManualInputDevices({ keysActive: active });
        window.dispatchEvent(new KeyboardEvent('keydown', { code: 'ArrowLeft', cancelable: true }));
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(-1);
        active.set(false);
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(0);
        stop();
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/sim/viewerKeys.test.ts src/lib/vessel/manualInputDevices.test.ts`
Expected: FAIL — `./viewerKeys` unresolved; the hidden-viewer key is swallowed (`defaultPrevented` true) and steers.

- [ ] **Step 3: Implement the key gates**

Create `src/lib/sim/viewerKeys.ts`:

```ts
// The viewer's layer / panel shortcuts — F arrows, G overlay, X exact surface, V graphics, D
// diagnostics, H or ? help — by `code` (any keyboard layout), only while the viewer is visible and
// never while typing in a field.
import { isTypingTarget } from '$lib/vessel/inputMapping';
import { viewerOptions } from '$lib/sim/stores/viewerOptions';

const ACTIONS: Record<string, () => void> = {
    KeyF: viewerOptions.toggleArrows,
    KeyG: viewerOptions.cycleOverlay,
    KeyX: viewerOptions.toggleExactSurface,
    KeyV: viewerOptions.toggleGraphicsPanel,
    KeyD: viewerOptions.toggleDiagPanel,
    KeyH: viewerOptions.toggleHelp,
};

/** Handles a viewer shortcut; true when it did (the event then prevented). */
export function viewerKey(e: KeyboardEvent, visible: boolean): boolean {
    if (!visible || isTypingTarget(e.target as HTMLElement | null)) return false;
    const act = ACTIONS[e.code] ?? (e.key === '?' ? viewerOptions.toggleHelp : undefined);
    if (!act) return false;
    act();
    e.preventDefault();
    return true;
}
```

In `src/lib/vessel/manualInputDevices.ts`:
- header comment's last line `// Started by /viewer; the returned function stops everything and disarms.` → `// Started by the viewer panel; its keys only while the viewer is visible (keysActive: held keys are
// released when it hides — the gamepad keeps working); the returned function stops everything and disarms.`
- add `import { get, type Readable } from 'svelte/store';`
- signature → `export function startManualInputDevices(opts: { keysActive?: Readable<boolean> } = {}): () => void {`
- first line of `onKeyDown` → `if (!MANUAL_KEYS.has(e.code) || e.ctrlKey || e.metaKey || e.altKey || (opts.keysActive && !get(opts.keysActive))) return;`
- after `pickPad();` add:

```ts
    // The viewer hidden: the keys it held let go (a held turn would stay commanded).
    const stopKeysActive = opts.keysActive?.subscribe((active) => {
        if (!active) keyboard.clear();
    });
```

- in the returned stop function, before `manualInput.setSource(null);` add `stopKeysActive?.();`

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/sim/viewerKeys.test.ts src/lib/vessel/manualInputDevices.test.ts`
Expected: PASS (4 + 5 tests).

- [ ] **Step 5: Move the viewer page into a panel**

Run: `git mv src/routes/viewer/+page.svelte src/lib/sim/components/ViewerPanel.svelte`

Then in `ViewerPanel.svelte`:
- the header comment's first lines `/viewer — full-screen 3D sim viewer.` → `ViewerPanel — the 3D sim viewer as a workspace panel: it renders (every Threlte task, the simulations' steps with them) only while \`visible\`; its shortcuts and manual input's keys too.`; the `top-left` layout line → `top-left      FlightCard (actual → setpoint, manual-input arm chip) + SeaCard (/fcs/waves)`; the line `startManualInputDevices() runs while this page is mounted.` → `startManualInputDevices() runs while the panel is mounted (the workspace mounts it once).`
- imports: remove `import { bridgeSocketUrl } from '$lib/ros/url';` and `import { SidebarTrigger } from '$lib/components/ui/sidebar';` (keep `viewerOptions`: the graphics / diagnostics `{#if $viewerOptions...}` uses it); add `import { writable } from 'svelte/store';` and `import { viewerKey } from '$lib/sim/viewerKeys';`
- after the imports add:

```ts
    let { visible }: { visible: boolean } = $props();
    // Manual input's keys follow the panel's visibility.
    const keysActive = writable(false);
    $effect(() => keysActive.set(visible));
```

- in the second `onMount`: delete `telemetry.connect(bridgeSocketUrl(window.location.href));` (the workspace connects); `startManualInputDevices()` → `startManualInputDevices({ keysActive })`; replace the whole `const onKey = (e: KeyboardEvent) => { ... };` block (the comment above it included) with `const onKey = (e: KeyboardEvent) => void viewerKey(e, visible);`
- in `createRenderer`: `{ if (limit(time, $frameCap)) cb(time, frame); }` → `{ if (visible && limit(time, $frameCap)) cb(time, frame); }` and extend the comment above with `// Not visible (an inactive tab, auto-hidden, closed): no frame at all — the GPU is shared with the ROS simulator.`
- the root `<div class="relative h-screen w-full ...">` → `h-full` instead of `h-screen`
- the top-left block: delete the `<SidebarTrigger ... />` line and update its comment to `<!-- Top-left: flight card + sea card -->`

Create `src/routes/viewer/+page.svelte` (replaced by the redirect in Task 9):

```svelte
<!-- /viewer — the viewer panel full screen (until the workspace hosts it). -->
<script lang="ts">
    import { onMount } from 'svelte';
    import ViewerPanel from '$lib/sim/components/ViewerPanel.svelte';
    import { SidebarTrigger } from '$lib/components/ui/sidebar';
    import { telemetry } from '$lib/stores/telemetry';
    import { bridgeSocketUrl } from '$lib/ros/url';

    onMount(() => telemetry.connect(bridgeSocketUrl(window.location.href)));
</script>

<div class="relative h-screen w-full">
    <ViewerPanel visible={true} />
    <div class="absolute right-3 bottom-3 z-30">
        <SidebarTrigger class="h-8 w-8 border border-slate-200 bg-white/80 shadow-sm backdrop-blur-sm hover:bg-white" />
    </div>
</div>
```

- [ ] **Step 6: Check it**

The Svelte autofixer on ViewerPanel.svelte and the new `src/routes/viewer/+page.svelte` until no issue.
Run: `npx vitest run` → all pass. `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.
Read-only look: the scratchpad `shoot.cjs` with `BASE=http://localhost:5174 PAGE=/viewer` → the viewer renders as before (HUD, sidebar trigger bottom-right).

- [ ] **Step 7: Commit**

```bash
git add src/lib/sim/viewerKeys.ts src/lib/sim/viewerKeys.test.ts src/lib/vessel/manualInputDevices.ts src/lib/vessel/manualInputDevices.test.ts src/lib/sim/components/ViewerPanel.svelte src/routes/viewer/+page.svelte
git commit -m "viewer as a panel (ViewerPanel): no frame while not visible (every Threlte task skipped: the GPU is the ROS simulator's too), its shortcuts and manual input's keys only while visible (held keys let go when it hides, the gamepad keeps driving), never while typing

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: The workspace route

**Files:**
- Create: `src/lib/workspace/WorkspaceDock.svelte`, `WorkspacePanels.svelte`, `WorkspaceToolbar.svelte`, `src/routes/viewer/+page.ts`
- Replace: `src/routes/+page.svelte`, `src/routes/viewer/+page.svelte`
- Modify: `src/lib/components/AppSidebar.svelte` (page links)
- Delete: `src/lib/components/HeaderToolbar.svelte`

**Interfaces:**
- Consumes: `createPortals, Portals` (Task 2); `knownPanes, presetFromQuery, plotPaneId, PaneInfo, PresetName` (Task 3); `workspace` (Task 4); `plotView, WINDOWS` (Task 5); `plotTitle` (Task 6); the panels (Tasks 7–8).

- [ ] **Step 1: The parking area**

Create `src/lib/workspace/WorkspacePanels.svelte`:

```svelte
<!--
  WorkspacePanels — every panel mounted once, here in a hidden parking area (1024 × 768, off screen),
  and moved into the dock's slot showing its pane (workspace/portals): a drag, a float or an auto-hide
  never rebuilds a panel (the viewer's WebGPU renderer included). Each panel knows whether it is visible.
-->
<script lang="ts">
    import { fromStore } from 'svelte/store';
    import type { Portals } from './portals';
    import { graphConfig } from '$lib/stores/graph-config';
    import { plotPaneId } from './layout';
    import ViewerPanel from '$lib/sim/components/ViewerPanel.svelte';
    import StatsPanel from './StatsPanel.svelte';
    import RangerPanel from './RangerPanel.svelte';
    import PlotPanel from './PlotPanel.svelte';

    let { portals }: { portals: Portals } = $props();
    const visible = $derived(fromStore(portals.visible));
</script>

<div class="pointer-events-none invisible fixed top-0 -left-[20000px] h-[768px] w-[1024px]" aria-hidden="true">
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('viewer')}><ViewerPanel visible={visible.current.get('viewer') ?? false} /></div></div>
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('stats')}><StatsPanel /></div></div>
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('ranger')}><RangerPanel /></div></div>
    {#each $graphConfig.plots as plot (plot.id)}
        {@const id = plotPaneId(plot.id)}
        <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body(id)}><PlotPanel {plot} visible={visible.current.get(id) ?? false} /></div></div>
    {/each}
</div>
```

- [ ] **Step 2: The dock**

Create `src/lib/workspace/WorkspaceDock.svelte`:

```svelte
<!--
  WorkspaceDock — the dock (SvDockManager) filling the workspace: a slot per shown pane, its panel
  moved in by workspace/portals; the layout from the workspace store (load, a preset, a reopen, the
  plots' sync) and back to it after every change in the dock (a drag, a close).
-->
<script lang="ts">
    import { untrack } from 'svelte';
    import { fromStore } from 'svelte/store';
    import { SvDockManager, type DockManagerState } from '@svgrid/grid';
    import type { Portals } from './portals';
    import type { PaneInfo } from './layout';
    import { workspace } from './store';

    let { portals, panes }: { portals: Portals; panes: PaneInfo[] } = $props();
    const ws = fromStore(workspace);
    let dock = $state.raw<DockManagerState>(untrack(() => ws.current.dock));

    // The store's layout into the dock (only when the store changed; the dock's own changes arrive
    // through onChange first).
    $effect(() => {
        const d = ws.current.dock;
        untrack(() => {
            if (d !== dock) dock = d;
        });
    });
    // The graph setup's plots: panes added, removed, renamed.
    $effect(() => workspace.sync(panes));
</script>

<div class="h-full w-full">
    <SvDockManager bind:workspace={dock} keepAlive={false} allowPopout={false} onChange={(d) => workspace.changed(d, panes)}>
        {#snippet pane(p)}
            <div class="h-full w-full" {@attach portals.slot(p.id)}></div>
        {/snippet}
    </SvDockManager>
</div>
```

- [ ] **Step 3: The toolbar**

Create `src/lib/workspace/WorkspaceToolbar.svelte`:

```svelte
<!--
  WorkspaceToolbar — the sidebar toggle, live / resume and the plots' window, the Layout menu (3D,
  Plots, Both; Reset shows every panel again), the Panels menu (closed panels to reopen), Configure
  Graphs and the parameter files.
-->
<script lang="ts">
    import { DropdownMenu } from 'bits-ui';
    import { LayoutGrid, PanelsTopLeft, Pause, Play } from '@lucide/svelte';
    import { allManagerPaneIds } from '@svgrid/grid';
    import { SidebarTrigger } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';
    import GraphConfigEditor from '$lib/components/GraphConfigEditor.svelte';
    import ParamsSheet from '$lib/components/ParamsSheet.svelte';
    import { plotView, WINDOWS } from './plotView';
    import { workspace } from './store';
    import { PRESETS, type PaneInfo, type PresetName } from './layout';

    let { panes }: { panes: PaneInfo[] } = $props();
    const shown = $derived(new Set(allManagerPaneIds($workspace.dock)));
    const PRESET_LABEL: Record<PresetName, string> = { '3d': '3D', plots: 'Plots', both: 'Both' };
    const triggerClass = 'flex h-7 items-center gap-1 rounded border border-slate-200 px-2 text-xs font-medium text-slate-800 hover:bg-slate-50';
    const menuClass = 'z-50 min-w-44 rounded-md border border-slate-200 bg-white p-1 text-sm text-slate-900 shadow-md';
    const itemClass = 'flex h-8 cursor-default items-center gap-2 rounded px-2 outline-none select-none data-[disabled]:text-slate-400 data-[highlighted]:bg-slate-100';
</script>

<div class="flex h-9 shrink-0 items-center gap-2 border-b border-slate-200 bg-white px-2">
    <SidebarTrigger class="h-7 w-7" />
    <button type="button" class="flex h-7 items-center gap-1 rounded px-2 text-xs font-medium {$plotView.live ? 'bg-emerald-50 text-emerald-700' : 'text-slate-700'}"
        onclick={plotView.toggleLive}>
        {#if $plotView.live}<Pause class="h-3 w-3" /> LIVE{:else}<Play class="h-3 w-3" /> RESUME{/if}
    </button>
    {#if $plotView.live}
        {#each WINDOWS as s (s)}
            <button type="button" onclick={() => plotView.setWindow(s)}
                class="h-6 rounded border px-1.5 text-[11px] {$plotView.window === s ? 'border-slate-300 bg-white font-bold shadow-sm' : 'border-transparent text-slate-500 hover:text-slate-800'}">{s}s</button>
        {/each}
    {:else}
        <span class="ml-1 text-xs font-medium text-amber-700">History mode</span>
    {/if}
    <div class="flex-1"></div>
    <DropdownMenu.Root>
        <DropdownMenu.Trigger class={triggerClass}><LayoutGrid class="h-3.5 w-3.5" /> Layout</DropdownMenu.Trigger>
        <DropdownMenu.Portal>
            <DropdownMenu.Content class={menuClass} align="end" sideOffset={4}>
                {#each PRESETS as name (name)}
                    <DropdownMenu.Item class={itemClass} onSelect={() => workspace.preset(name, panes)}>{PRESET_LABEL[name]}</DropdownMenu.Item>
                {/each}
                <DropdownMenu.Separator class="my-1 h-px bg-slate-200" />
                <DropdownMenu.Item class={itemClass} onSelect={() => workspace.reset(panes)}>Reset (every panel shown)</DropdownMenu.Item>
            </DropdownMenu.Content>
        </DropdownMenu.Portal>
    </DropdownMenu.Root>
    <DropdownMenu.Root>
        <DropdownMenu.Trigger class={triggerClass}><PanelsTopLeft class="h-3.5 w-3.5" /> Panels</DropdownMenu.Trigger>
        <DropdownMenu.Portal>
            <DropdownMenu.Content class={menuClass} align="end" sideOffset={4}>
                {#each panes as p (p.id)}
                    <DropdownMenu.Item class={itemClass} disabled={shown.has(p.id)} onSelect={() => workspace.reopen(p.id, panes)}>
                        <span class="w-3 text-emerald-700">{shown.has(p.id) ? '✓' : ''}</span>{p.title}
                    </DropdownMenu.Item>
                {/each}
            </DropdownMenu.Content>
        </DropdownMenu.Portal>
    </DropdownMenu.Root>
    <Separator orientation="vertical" class="h-4 bg-slate-200" />
    <GraphConfigEditor />
    <ParamsSheet />
    <div class="pl-1 font-mono text-[10px] text-slate-500">FCS-DASH-V2</div>
</div>
```

- [ ] **Step 4: The route**

Replace `src/routes/+page.svelte` entirely:

```svelte
<!--
  / — the workspace: the toolbar, then the dock (the 3D viewer, the stats, the time window and a panel
  per plot, arranged freely and remembered per browser). ?layout=3d|plots|both applies that preset
  once (/viewer redirects to ?layout=3d). Every topic streams while it is open.
-->
<script lang="ts">
    import { onMount } from 'svelte';
    import { page } from '$app/state';
    import { goto } from '$app/navigation';
    import { telemetry } from '$lib/stores/telemetry';
    import { graphConfig } from '$lib/stores/graph-config';
    import { bridgeSocketUrl } from '$lib/ros/url';
    import { createPortals } from '$lib/workspace/portals';
    import { knownPanes, presetFromQuery } from '$lib/workspace/layout';
    import { workspace } from '$lib/workspace/store';
    import { plotView } from '$lib/workspace/plotView';
    import { plotTitle } from '$lib/workspace/plotGroup';
    import WorkspaceToolbar from '$lib/workspace/WorkspaceToolbar.svelte';
    import WorkspaceDock from '$lib/workspace/WorkspaceDock.svelte';
    import WorkspacePanels from '$lib/workspace/WorkspacePanels.svelte';

    const portals = createPortals();
    const panes = $derived(knownPanes($graphConfig.plots.map((p, i) => ({ id: p.id, title: plotTitle(p, i) }))));

    // The layout before the dock mounts: the saved one (reconciled), else Both; ?layout= once.
    workspace.load(panes);
    const asked = presetFromQuery(page.url.searchParams);
    if (asked) workspace.preset(asked, panes);

    onMount(() => {
        if (page.url.searchParams.has('layout')) void goto('/', { replaceState: true, keepFocus: true, noScroll: true });
        telemetry.connect(bridgeSocketUrl(window.location.href));
        return telemetry.stream();
    });
    // Live: the plots' range ends at the newest sample.
    $effect(() => plotView.follow(($telemetry.data.get('time') ?? []) as number[]));
</script>

<div class="flex h-full w-full flex-col overflow-hidden bg-slate-50">
    <WorkspaceToolbar {panes} />
    <div class="min-h-0 flex-1 p-1">
        <WorkspaceDock {portals} {panes} />
    </div>
    <WorkspacePanels {portals} />
</div>
```

Replace `src/routes/viewer/+page.svelte` with:

```svelte
<!-- /viewer → /?layout=3d (+page.ts): the viewer is a workspace panel. -->
```

Create `src/routes/viewer/+page.ts`:

```ts
// Old links to /viewer open the workspace's 3D preset.
import { redirect } from '@sveltejs/kit';

export const load = (): never => redirect(307, '/?layout=3d');
```

- [ ] **Step 5: The sidebar and the old header**

In `src/lib/components/AppSidebar.svelte`: delete the `<div class="flex flex-wrap gap-1 mt-2">` block holding the Dashboard and 3D Viewer links, the `$: currentPath = $page.url.pathname;` line, and the now unused imports (`page` from `$app/stores`, `LayoutDashboard, Box` from `@lucide/svelte`).
Run: `git rm src/lib/components/HeaderToolbar.svelte` (check first: `grep -rn HeaderToolbar src` shows no other user).

- [ ] **Step 6: Check it**

The Svelte autofixer on WorkspaceDock, WorkspacePanels, WorkspaceToolbar, `src/routes/+page.svelte`, `src/routes/viewer/+page.svelte`, AppSidebar (its `$:` legacy-mode report expected) until no other issue.
Run: `npx vitest run` → all pass. `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.
Read-only look: the scratchpad `shoot.cjs` with `BASE=http://localhost:5174 PAGE=/ WAIT=12000` → the toolbar, the Both layout (viewer left, stats and plots right, the time window at the bottom), the plots moving; `PAGE=/viewer` lands on `/` with the 3D preset.

- [ ] **Step 7: Commit**

```bash
git add src/lib/workspace/WorkspaceDock.svelte src/lib/workspace/WorkspacePanels.svelte src/lib/workspace/WorkspaceToolbar.svelte src/routes/+page.svelte src/routes/viewer/+page.svelte src/routes/viewer/+page.ts src/lib/components/AppSidebar.svelte src/lib/components/HeaderToolbar.svelte
git commit -m "workspace on /: the toolbar (live, window, Layout: 3D / Plots / Both / Reset, Panels to reopen closed ones, Configure Graphs, parameter files) and the dock (SvDockManager) with the viewer, the stats, the time window and a panel per plot, each mounted once and moved into its pane; /viewer redirects to the 3D preset; the sidebar's page links gone

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 10: Live check and docs

**Files:**
- Create (scratchpad, not committed): `preinject-gpucount.js`, `steps-workspace.cjs`
- Modify: `README.md` (Dashboard and ROS viewer sections), `docs/superpowers/specs/2026-09-29-dock-workspace-design.md` (rulings R1–R3, R6)

- [ ] **Step 1: Count WebGPU devices and submits**

Create the scratchpad file `preinject-gpucount.js`:

```js
// Counts WebGPU device creations and queue submissions (a re-created viewer makes a second device;
// a hidden viewer submits nothing).
(() => {
  const c = (globalThis.__gpuCount = { devices: 0, submits: 0 });
  const rd = GPUAdapter.prototype.requestDevice;
  GPUAdapter.prototype.requestDevice = function (...a) { c.devices++; return rd.apply(this, a); };
  const sub = GPUQueue.prototype.submit;
  GPUQueue.prototype.submit = function (...a) { c.submits++; return sub.apply(this, a); };
})();
```

- [ ] **Step 2: Write the live steps**

Create the scratchpad file `steps-workspace.cjs`:

```js
// The workspace against the running sim (read-only: no parameter, no setpoint, never armed).
module.exports = async (page, shot) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const gpu = () => page.evaluate(() => ({ ...globalThis.__gpuCount }));
  const submitsOver = async (ms) => { const a = (await gpu()).submits; await wait(ms); return (await gpu()).submits - a; };
  const click = (sel) => page.evaluate((s) => { const el = document.querySelector(s); el?.click(); return !!el; }, sel);
  const menu = async (trigger, item) => {
    await page.evaluate((t) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === t)?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, pointerType: 'mouse' })), trigger);
    await wait(300);
    await page.evaluate((i) => [...document.querySelectorAll('[role="menuitem"]')].find((m) => m.textContent.trim().startsWith(i))?.click(), item);
    await wait(800);
  };
  const axis = () => page.evaluate(() => document.querySelector('[data-dock-tab^="plot:"]') && [...document.querySelectorAll('.u-axis')][0]?.textContent);
  const log = async (step, extra = {}) => console.log(step, JSON.stringify({ ...(await gpu()), ...extra }));

  await wait(3000); await log('both'); await shot('both');
  const a1 = await axis(); await wait(2500); const a2 = await axis();
  console.log('plots advance while the viewer runs:', a1 !== a2, '| viewer submits/2s:', await submitsOver(2000));
  await menu('Layout', '3D'); await log('3d'); await shot('3d');
  await click('[data-dock-tab="plot:0"]'); await wait(800);
  console.log('viewer behind a plot tab — submits/2s:', await submitsOver(2000));
  await click('[data-dock-tab="viewer"]'); await wait(800);
  console.log('viewer shown again — submits/2s:', await submitsOver(2000));
  await click('button[aria-label="Float 3D viewer"]'); await wait(1000); await log('floated'); await shot('floated');
  await menu('Layout', 'Both'); await log('both-again');
  await page.evaluate(() => [...document.querySelectorAll('[data-dock-tab="viewer"]')][0]?.closest('.sv-dock__leaf')?.querySelector('button[aria-label="Auto-hide panel"]')?.click());
  await wait(800); console.log('viewer auto-hidden — submits/2s:', await submitsOver(2000));
  await click('.sv-dockmgr__stab[title="3D viewer"]'); await wait(1000); await log('revealed'); await shot('revealed');
  await menu('Layout', 'Plots'); await log('plots'); await shot('plots');
  await menu('Layout', 'Reset'); await log('reset');
};
```

- [ ] **Step 3: Run it**

Run (from the scratchpad): `HEADFUL=1 PREINJECT=preinject-gpucount.js BASE=http://localhost:5174 PAGE=/ WAIT=15000 node shoot.cjs ws steps-workspace.cjs`
Expected: `devices: 1` on every line; `plots advance while the viewer runs: true`; submits/2s **0** behind a plot tab and while auto-hidden, above 0 when shown; the screenshots show each layout. Look at every screenshot. If a count is off, use superpowers:systematic-debugging before any fix.
Also: in the running workspace, focus the filter box in the sidebar and type `f` — the force arrows do not toggle.

- [ ] **Step 4: Docs**

In `README.md`, replace the `## Dashboard` section's first sentence `` `/` plots the telemetry of the viewer's bridge (one connection, one parameter panel): every topic, `` with:

```
`/` is the workspace: a dock holding the 3D viewer, the stats (attitude visualizer and cards), the time
window and a panel per plot, arranged freely — side by side, tabbed, floating or hidden at an edge (drag
a tab; each panel's ⤢ maximizes, ▿ hides it at an edge, ▢ floats it) — and remembered per browser. The
toolbar's Layout menu has three presets (3D, Plots, Both) and Reset; Panels reopens a closed panel; a
plot panel's ⚙ opens Configure Graphs at that plot, where each plot's title (its tab) is edited. A
hidden panel costs nothing: the viewer renders no frame, a plot draws nothing until shown. The plots
show the telemetry of the viewer's bridge (one connection, one parameter panel): every topic,
```

and in `## ROS viewer`, `` `/viewer` renders the vessel `` → `` The viewer panel (`/viewer` opens the workspace's 3D preset) renders the vessel ``; after its key list, add the sentence `Its keys work while the viewer panel is visible, never while typing in a field.`

In the spec, under `## Decisions (from the brainstorm)` add a `Revised while planning` list with R1 (portals: every panel mounted once and moved into its pane; the spike's result), R2 (keepAlive off), R3 (Plots preset: the viewer at the right edge), R6 (light theme and plot readability planned separately), and change the Architecture line ``SvDockManager options: `keepAlive` on`` accordingly.

- [ ] **Step 5: The whole suite and the type check**

Run: `npx vitest run` → all pass (report the count).
Run: `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → `7 errors`.

- [ ] **Step 6: Commit**

```bash
git add README.md docs/superpowers/specs/2026-09-29-dock-workspace-design.md
git commit -m "workspace docs: README (the dock, its presets, Panels, ⚙, hidden panels costing nothing, /viewer → 3D preset) and the spec's decisions revised while planning (panels mounted once and moved, keepAlive off, the Plots preset's viewer at the edge, theme and plot readability planned apart); live: one WebGPU device through every move, no GPU submit while the viewer is hidden

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
