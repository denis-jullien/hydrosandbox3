# Viewer Panels Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The viewer keeps its HUD; Diagnostics becomes a dockable workspace panel (closed by default,
opened right of the viewer), and the graphics settings and Configure Graphs become non-modal side drawers.

**Architecture:** A `drawers` store (one drawer at a time) drives a `SideDrawer` component — fixed to the
right edge under the workspace toolbar, no overlay, no focus trap — rendered by `WorkspaceDrawers` in the
workspace page with either Configure Graphs or the graphics settings. Diagnostics joins the workspace's
panes (`diag`), mounted once and moved like the others; the pure layout helpers place it right of the
viewer and the workspace store keeps it closed by default and toggles it for D and the viewer's chip.

**Tech Stack:** Svelte 5, SvelteKit 2, Tailwind 4, `@svgrid/grid` 3.0.6 (patched), vitest 4 + happy-dom,
puppeteer (live check).

**Spec:** `docs/superpowers/specs/2026-09-30-viewer-panels-design.md`. Branch `light-theme` (it holds the
dock workspace and the plot readability work).

## Global Constraints

- The HUD stays as it is: the Flight, Sea and Actuators cards, the viewer's chips (reset, F arrows, G overlay, X exact, V graphics, D diag, ?) and the help keep their look and place.
- Diagnostics: pane id `diag`, title "Diagnostics"; starts closed on a first load, a preset and Reset; opens from D, the viewer's diag chip or Panels; opened, docks right of the viewer (30 % of the viewer's width, the viewer keeps 70 %), or as a tab of the first group when the viewer is not docked; D and the chip toggle it; the chip is highlighted while it is shown.
- Drawers: fixed to the right edge from under the workspace toolbar (36 px) to the bottom, 400 px wide (540 px from `sm`), a header with the title and ✕, the content scrolling; slides over the workspace (the layout does not move); non-modal (no overlay, no focus trap, the page behind clickable); one at a time; closes on ✕, Esc inside it, or its key / button again; above floating dock windows, below the toolbar's menus, pickers' lists and the Params sheet (which stays modal).
- Graphics: opened by V, the viewer's graphics chip and a Graphics button next to Configure Graphs; the chip highlighted while open. Configure Graphs: its toolbar button and a plot panel's ⚙ (scrolled to that plot); no grey overlay.
- V and D only while the viewer is visible and never while typing; the help reads "V graphics settings", "D diagnostics".
- Diagnostics and Graphics get the light look (the light table of `docs/superpowers/plans/2026-09-30-light-theme-plot-readability.md`), no card chrome of their own.
- New components in runes mode; the Svelte autofixer clean on every component written or changed (legacy-mode files keep `export let`; `$effect` suggestions that push into stores or the DOM are expected).
- Tests: `npx vitest run` green; `npx svelte-check --tsconfig ./tsconfig.json --threshold error` shows only the **7 known errors** (src/lib/plugins/uplot-zoom.ts ×6, src/lib/components/Ranger.svelte ×1).
- Commits: single-line messages ending with `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`; branch `light-theme`; never stage `.gitignore`, `.mcp.json`, `.claude/`; no push, no merge.
- Live checks: the dev server on http://localhost:5174 (running, mine), foxglove_bridge on 8865; headful Chrome on the user's desktop; never write a ROS parameter or setpoint, never arm manual input, never change a graphics setting or the graph setup.
- `rtk` is not installed: plain commands.

## Review Focus

1. **A plot panel's ⚙ pressed while the Graphics drawer is open** → Configure Graphs replaces it, scrolled to that plot (one drawer at a time). Test: Task 1 "a plot's ⚙ replaces an open drawer".
2. **D with the viewer floating, auto-hidden or closed** → Diagnostics opens as a tab of the first group, never lost. Test: Task 4 "with the viewer not docked…".
3. **A layout saved before this change** (no `diag` in it, nothing hidden) → Diagnostics stays closed, not suddenly shown. Test: Task 4 "Diagnostics starts closed…".
4. **Esc or V pressed while typing in a drawer's field** → the field keeps the key (Esc closes the drawer only from its own elements, V never toggles while typing). Tests: Task 2 "closes on Esc inside it" (and Esc outside does nothing), Task 3 "V toggles the graphics drawer" plus the existing typing-target test.
5. **The drawer over a floating dock window** → the drawer paints above it. Test: Task 6 live paint-order check.

## Decisions this plan makes (for review)

- **R1 — "30 % of that row" read as 30 % of the viewer's width:** the viewer keeps 70 % of what it had; the rest of the row (the stats and plots column) does not move.
- **R2 — Files stay where they are:** GraphicsPanel and DiagPanel remain in `src/lib/sim/components/hud/` (renaming would churn imports for no behaviour).
- **R3 — `graphEditor` is replaced by `drawers`** (the spec's State section), and GraphConfigEditor becomes the drawer's content (its own trigger button moves to the toolbar).

---

### Task 1: The drawers store

**Files:**
- Create: `src/lib/stores/drawers.ts`; Test: `src/lib/stores/drawers.test.ts`
- Delete: `src/lib/stores/graphEditor.ts`, `src/lib/stores/graphEditor.test.ts`
- Modify: `src/lib/components/GraphConfigEditor.svelte`, `src/lib/workspace/PlotPanel.svelte`, `src/lib/workspace/PlotPanel.svelte.test.ts`

**Interfaces:**
- Produces: `type DrawerKind = 'graphs' | 'graphics'`; `interface DrawersState { open: DrawerKind | null; plotId: number | null }`; `drawers` with `subscribe`, `open(kind: DrawerKind, plotId?: number | null)`, `close()`, `toggle(kind: DrawerKind)`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/stores/drawers.test.ts`:

```ts
import { beforeEach, describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { drawers } from './drawers';

describe('side drawers', () => {
    beforeEach(() => drawers.close());

    it('one at a time: opening one closes the other', () => {
        drawers.open('graphics');
        expect(get(drawers)).toEqual({ open: 'graphics', plotId: null });
        drawers.open('graphs');
        expect(get(drawers)).toEqual({ open: 'graphs', plotId: null });
    });

    it("a plot's ⚙ replaces an open drawer, at that plot", () => {
        drawers.open('graphics');
        drawers.open('graphs', 4);
        expect(get(drawers)).toEqual({ open: 'graphs', plotId: 4 });
    });

    it('its key or button toggles it; close closes whatever is open', () => {
        drawers.toggle('graphics');
        expect(get(drawers).open).toBe('graphics');
        drawers.toggle('graphics');
        expect(get(drawers).open).toBeNull();
        drawers.toggle('graphs');
        drawers.toggle('graphics');
        expect(get(drawers).open).toBe('graphics');
        drawers.close();
        expect(get(drawers)).toEqual({ open: null, plotId: null });
    });
});
```

In `src/lib/workspace/PlotPanel.svelte.test.ts`: `import { graphEditor } from '$lib/stores/graphEditor';` → `import { drawers } from '$lib/stores/drawers';` and `expect(get(graphEditor)).toEqual({ open: true, plotId: 4 });` → `expect(get(drawers)).toEqual({ open: 'graphs', plotId: 4 });`

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/stores/drawers.test.ts src/lib/workspace/PlotPanel.svelte.test.ts`
Expected: FAIL — `./drawers` / `$lib/stores/drawers` unresolved.

- [ ] **Step 3: Implement and switch the users**

Create `src/lib/stores/drawers.ts`:

```ts
// The workspace's side drawers (SideDrawer): Configure Graphs ('graphs', at a plot from its panel's ⚙)
// or the graphics settings ('graphics') — one at a time.
import { writable } from 'svelte/store';

export type DrawerKind = 'graphs' | 'graphics';
export interface DrawersState { open: DrawerKind | null; plotId: number | null }

function createDrawers() {
    const { subscribe, set, update } = writable<DrawersState>({ open: null, plotId: null });
    return {
        subscribe,
        open: (kind: DrawerKind, plotId: number | null = null) => set({ open: kind, plotId }),
        close: () => set({ open: null, plotId: null }),
        toggle: (kind: DrawerKind) => update((s) => (s.open === kind ? { open: null, plotId: null } : { open: kind, plotId: null })),
    };
}

export const drawers = createDrawers();
```

Run: `git rm src/lib/stores/graphEditor.ts src/lib/stores/graphEditor.test.ts`

`src/lib/workspace/PlotPanel.svelte`: `import { graphEditor } from '$lib/stores/graphEditor';` → `import { drawers } from '$lib/stores/drawers';` and `onclick={() => graphEditor.open(plot.id)}` → `onclick={() => drawers.open('graphs', plot.id)}`.

`src/lib/components/GraphConfigEditor.svelte` (still a sheet until Task 3):
- `import { graphEditor } from '$lib/stores/graphEditor';` → `import { drawers } from '$lib/stores/drawers';`
- in the scroll `$effect`: `const id = $graphEditor.open ? $graphEditor.plotId : null;` → `const id = $drawers.open === 'graphs' ? $drawers.plotId : null;`
- `<Sheet.Root bind:open={() => $graphEditor.open, (v) => (v ? graphEditor.open($graphEditor.plotId) : graphEditor.close())}>` → `<Sheet.Root bind:open={() => $drawers.open === 'graphs', (v) => (v ? drawers.open('graphs', $drawers.plotId) : drawers.close())}>`

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/stores/drawers.test.ts src/lib/workspace/PlotPanel.svelte.test.ts` → PASS (3 + 2).
Run: `grep -rn graphEditor src` → nothing. The Svelte autofixer on GraphConfigEditor.svelte and PlotPanel.svelte.

- [ ] **Step 5: Commit**

```bash
git add src/lib/stores/drawers.ts src/lib/stores/drawers.test.ts src/lib/stores/graphEditor.ts src/lib/stores/graphEditor.test.ts src/lib/components/GraphConfigEditor.svelte src/lib/workspace/PlotPanel.svelte src/lib/workspace/PlotPanel.svelte.test.ts
git commit -m "drawers store: Configure Graphs or the graphics settings, one at a time, a plot's ⚙ opening Configure Graphs at it (replaces graphEditor)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: The side drawer

**Files:**
- Create: `src/lib/components/SideDrawer.svelte`; Test: `src/lib/components/SideDrawer.svelte.test.ts`

**Interfaces:**
- Produces: `SideDrawer` props `{ title: string; onClose: () => void; children: Snippet }`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/components/SideDrawer.svelte.test.ts`:

```ts
// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { createRawSnippet, flushSync, mount, unmount } from 'svelte';
import SideDrawer from './SideDrawer.svelte';

function render() {
    const onClose = vi.fn();
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(SideDrawer, {
        target,
        props: { title: 'Graphics', onClose, children: createRawSnippet(() => ({ render: () => '<p><input aria-label="field"></p>' })) },
    });
    flushSync();
    return { target, onClose, destroy: () => { unmount(c); target.remove(); } };
}

describe('SideDrawer', () => {
    it('a titled side panel and nothing else: no overlay, not modal, the page left usable', () => {
        const t = render();
        expect(t.target.children.length).toBe(1);
        const aside = t.target.firstElementChild as HTMLElement;
        expect(aside.tagName).toBe('ASIDE');
        expect(aside.getAttribute('aria-label')).toBe('Graphics');
        expect(aside.getAttribute('role')).toBeNull();
        expect(aside.querySelector('h2')!.textContent).toBe('Graphics');
        expect(document.body.style.pointerEvents).toBe('');
        t.destroy();
    });

    it('closes on ✕ and on Esc inside it (Esc elsewhere does nothing)', () => {
        const t = render();
        (t.target.querySelector('button[aria-label="Close Graphics"]') as HTMLButtonElement).click();
        t.target.querySelector('input')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        expect(t.onClose).toHaveBeenCalledTimes(2);
        t.destroy();
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/components/SideDrawer.svelte.test.ts`
Expected: FAIL — `./SideDrawer.svelte` not found.

- [ ] **Step 3: Implement**

Create `src/lib/components/SideDrawer.svelte`:

```svelte
<!--
  SideDrawer — a panel sliding in over the workspace's right edge (under the 36 px toolbar): its title,
  ✕, its content scrolling. Non-modal: no overlay, no focus trap, the page behind stays live and usable
  (the 3D view and the plots update while a setting changes). Esc inside it closes it. Above the dock's
  floating windows (the dock is an isolated stacking context), below menus and modal sheets (z 50).
-->
<script lang="ts">
    import type { Snippet } from 'svelte';
    import { fly } from 'svelte/transition';
    import { X } from '@lucide/svelte';

    let { title, onClose, children }: { title: string; onClose: () => void; children: Snippet } = $props();
</script>

<aside aria-label={title} in:fly={{ x: 48, duration: 150 }}
    class="fixed top-9 right-0 bottom-0 z-40 flex w-[400px] max-w-full flex-col border-l border-slate-200 bg-white shadow-xl sm:w-[540px]"
    onkeydown={(e) => { if (e.key === 'Escape') onClose(); }}>
    <header class="flex h-11 shrink-0 items-center gap-2 border-b border-slate-200 px-4">
        <h2 class="flex-1 truncate text-sm font-semibold text-slate-900">{title}</h2>
        <button type="button" aria-label="Close {title}" onclick={onClose}
            class="flex h-8 w-8 items-center justify-center rounded text-slate-600 hover:bg-slate-100 hover:text-slate-950">
            <X class="h-4 w-4" />
        </button>
    </header>
    <div class="min-h-0 flex-1 overflow-y-auto">
        {@render children()}
    </div>
</aside>
```

- [ ] **Step 4: Run them to see them pass; autofixer**

Run: `npx vitest run src/lib/components/SideDrawer.svelte.test.ts` → PASS (2).
The Svelte autofixer on SideDrawer.svelte (an a11y note about a keydown on a non-interactive `aside` may appear: keep the handler — Esc must close the drawer from any of its elements — and add `<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->` above the `aside` only if the autofixer reports it as an issue).

- [ ] **Step 5: Commit**

```bash
git add src/lib/components/SideDrawer.svelte src/lib/components/SideDrawer.svelte.test.ts
git commit -m "SideDrawer: a panel over the workspace's right edge, non-modal (no overlay, no focus trap), Esc inside it or ✕ closing it

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Configure Graphs and the graphics settings as drawers

**Files:**
- Create: `src/lib/workspace/WorkspaceDrawers.svelte`, `src/lib/sim/components/hud/lightPanels.test.ts`
- Modify: `src/routes/+page.svelte`, `src/lib/workspace/WorkspaceToolbar.svelte`, `src/lib/components/GraphConfigEditor.svelte`, `src/lib/sim/components/hud/GraphicsPanel.svelte`, `src/lib/sim/components/hud/ViewerToolbar.svelte`, `src/lib/sim/components/ViewerPanel.svelte`, `src/lib/sim/viewerKeys.ts`, `src/lib/sim/viewerKeys.test.ts`, `src/lib/sim/stores/viewerOptions.ts`, `src/lib/sim/stores/viewerOptions.test.ts`

**Interfaces:**
- Consumes: `drawers` (Task 1), `SideDrawer` (Task 2).
- Produces: `lightPanels.test.ts` with a `LIGHT` list (Task 5 extends it).

- [ ] **Step 1: Write the failing tests**

Create `src/lib/sim/components/hud/lightPanels.test.ts`:

```ts
import { describe, expect, it } from 'vitest';

// The graphics settings (a drawer) and Diagnostics (a workspace panel) sit on white: light, without a
// card of their own (the drawer or the pane is their frame).
const sources = import.meta.glob(['./GraphicsPanel.svelte', './DiagPanel.svelte', './tabs/*.svelte'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const DARK = /(?<![\w-])(?:bg-slate-[6-9]00(?:\/\d+)?|(?:hover:)?text-slate-(?:50|100|200|300)|border-slate-[6-8]00(?:\/\d+)?|text-(?:amber|rose|red|emerald|sky)-(?:50|100|200|300|400)|bg-(?:sky|emerald|red|amber|rose)-500\/\d+|hover:bg-slate-800(?:\/\d+)?)(?![\w-])/g;
const LIGHT = ['./GraphicsPanel.svelte'];

describe('light panels', () => {
    for (const file of LIGHT) {
        it(`${file}: no dark classes, no card`, () => {
            expect(sources[file], file).toBeDefined();
            expect(sources[file].match(DARK) ?? []).toEqual([]);
            expect(sources[file]).not.toMatch(/<Card\b/);
        });
    }
});
```

In `src/lib/sim/viewerKeys.test.ts`:
- after the `vi.mock('$lib/sim/stores/viewerOptions', …)` line add:

```ts
const dr = vi.hoisted(() => ({ toggle: vi.fn() }));
vi.mock('$lib/stores/drawers', () => ({ drawers: dr }));
```

- add the test:

```ts
    it('V toggles the graphics drawer', () => {
        const e = key('KeyV');
        expect(viewerKey(e, true)).toBe(true);
        expect(dr.toggle).toHaveBeenCalledWith('graphics');
    });
```

- in `'nothing while typing in a field'`, `expect(vo.toggleGraphicsPanel).not.toHaveBeenCalled();` → `expect(dr.toggle).not.toHaveBeenCalled();`, and remove `toggleGraphicsPanel: vi.fn(),` from the `vo` mock.

In `src/lib/sim/stores/viewerOptions.test.ts`, replace the `describe('the right-side panels (Graphics V, Diagnostics D) share one slot', …)` block with:

```ts
describe('the diagnostics panel (D)', () => {
    it('toggles', () => {
        expect(get(viewerOptions).diagPanelOpen).toBe(false);
        viewerOptions.toggleDiagPanel();
        expect(get(viewerOptions).diagPanelOpen).toBe(true);
        viewerOptions.toggleDiagPanel();
        expect(get(viewerOptions).diagPanelOpen).toBe(false);
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/sim/components/hud/lightPanels.test.ts src/lib/sim/viewerKeys.test.ts src/lib/sim/stores/viewerOptions.test.ts`
Expected: FAIL — GraphicsPanel's dark classes and `<Card`; V calls `viewerOptions.toggleGraphicsPanel` (not mocked any more: TypeError), not `drawers.toggle`.

- [ ] **Step 3: The graphics settings as drawer content**

`src/lib/sim/components/hud/GraphicsPanel.svelte`:
- header comment's first line → `Graphics settings, the content of the workspace's Graphics drawer (V, the viewer's graphics chip, the toolbar's Graphics button).`
- remove `import { Card, CardContent } from '$lib/components/ui/card';`
- `chip` becomes:

```ts
    function chip(on: boolean): string {
        return [
            'flex-1 rounded-md border px-2 py-1 text-[12px] capitalize transition-colors disabled:opacity-40 disabled:pointer-events-none',
            on ? 'bg-sky-100 border-sky-600 text-sky-900' : 'border-slate-300 text-slate-700 hover:text-slate-950 hover:bg-slate-100',
        ].join(' ');
    }
```

- the shell: `<Card class="py-0 gap-0 bg-slate-900/80 backdrop-blur-sm text-slate-100 border-slate-700 font-mono h-full flex flex-col">` → `<div class="flex h-full flex-col bg-white font-sans text-slate-900">`; its closing `</Card>` → `</div>`; the tab strip `<div class="flex border-b border-slate-700 shrink-0">` → `<div class="flex shrink-0 border-b border-slate-200">`; the tab buttons' class list →

```ts
                class={[
                    'flex-1 px-3 py-2 text-[11px] font-semibold uppercase tracking-wider transition-colors',
                    'border-r border-slate-200 last:border-r-0',
                    activeTab === tab.id ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:text-slate-950 hover:bg-slate-100',
                ].join(' ')}
```

- `<CardContent class="p-3 flex-1 overflow-auto space-y-3 text-[11px] text-slate-300">` → `<div class="flex-1 space-y-3 overflow-auto p-4 text-[12px] text-slate-700">`; its closing `</CardContent>` → `</div>`
- every other class by the light table (warnings `text-amber-800`, the reset link `text-slate-600 hover:text-slate-950`, dividers `border-t border-slate-200`, hints `text-slate-600`); slider readouts and other numbers get `font-mono tabular-nums`.

- [ ] **Step 4: Configure Graphs as drawer content**

`src/lib/components/GraphConfigEditor.svelte`:
- header comment (add one if none): `<!-- GraphConfigEditor — the graph setup (the cards' fields, each plot's title and series), the content of the workspace's Configure Graphs drawer. -->`
- remove `import * as Sheet from '$lib/components/ui/sheet';` and `GripVertical` from the lucide import
- replace everything from `<Sheet.Root …>` down to `<div class="py-4 space-y-6">` (the root, the trigger, the content and header) with:

```svelte
<div class="space-y-6 p-4">
    <p class="text-sm text-slate-600">
        Choose each card's field and the data series on each plot: a field is a topic and the path in its message, and a '*' in a series stands for every field it matches. Use the fill option to shade the area between two series. Changes are saved automatically.
    </p>

        <div class="space-y-6">
```

- replace the end, from `<Sheet.Footer>` to `</Sheet.Root>`, with:

```svelte
    <div class="flex justify-between gap-2 border-t border-slate-200 pt-4">
        <Button variant="outline" onclick={handleReset} class="gap-2">
            <RotateCcw class="w-4 h-4" />
            Reset to Defaults
        </Button>
        <Button onclick={drawers.close}>Done</Button>
    </div>
</div>
```

(The body in between keeps its content; re-indent it one level less.)

- [ ] **Step 5: The drawers in the workspace; the keys and chips**

Create `src/lib/workspace/WorkspaceDrawers.svelte`:

```svelte
<!--
  WorkspaceDrawers — the side drawer open, if any (stores/drawers): Configure Graphs or the graphics
  settings. Non-modal: the workspace behind stays live and usable, so every change shows as it is made.
-->
<script lang="ts">
    import SideDrawer from '$lib/components/SideDrawer.svelte';
    import GraphConfigEditor from '$lib/components/GraphConfigEditor.svelte';
    import GraphicsPanel from '$lib/sim/components/hud/GraphicsPanel.svelte';
    import { drawers } from '$lib/stores/drawers';
</script>

{#if $drawers.open === 'graphs'}
    <SideDrawer title="Graph Configuration" onClose={drawers.close}><GraphConfigEditor /></SideDrawer>
{:else if $drawers.open === 'graphics'}
    <SideDrawer title="Graphics" onClose={drawers.close}><GraphicsPanel /></SideDrawer>
{/if}
```

`src/routes/+page.svelte`: import `WorkspaceDrawers from '$lib/workspace/WorkspaceDrawers.svelte'` and add `<WorkspaceDrawers />` after `<WorkspacePanels {portals} />`; add to the header comment: `Configure Graphs and the graphics settings open as side drawers over it.`

`src/lib/workspace/WorkspaceToolbar.svelte`:
- imports: remove `GraphConfigEditor`; add `import { Button } from '$lib/components/ui/button';`, `import { drawers } from '$lib/stores/drawers';`, and `GripVertical, SlidersHorizontal` to the lucide import
- header comment: `Configure Graphs` → `Configure Graphs and Graphics (side drawers)`
- replace `<GraphConfigEditor />` with:

```svelte
    <Button variant="outline" size="sm" aria-pressed={$drawers.open === 'graphs'} onclick={() => drawers.toggle('graphs')}
        class="h-7 gap-1 text-xs {$drawers.open === 'graphs' ? 'bg-slate-100' : ''}">
        <GripVertical class="h-3 w-3" /> Configure Graphs
    </Button>
    <Button variant="outline" size="sm" aria-pressed={$drawers.open === 'graphics'} onclick={() => drawers.toggle('graphics')}
        class="h-7 gap-1 text-xs {$drawers.open === 'graphics' ? 'bg-slate-100' : ''}">
        <SlidersHorizontal class="h-3 w-3" /> Graphics
    </Button>
```

`src/lib/sim/viewerKeys.ts`: add `import { drawers } from '$lib/stores/drawers';` and `KeyV: viewerOptions.toggleGraphicsPanel,` → `KeyV: () => drawers.toggle('graphics'),`; the header comment's `V graphics` → `V graphics settings (a drawer)`.

`src/lib/sim/stores/viewerOptions.ts`: remove `graphicsPanelOpen` (its field and doc in the state interface, its default), the `toggleGraphicsPanel` function and its export; `toggleDiagPanel` becomes `update((s) => ({ ...s, diagPanelOpen: !s.diagPanelOpen }));` (its doc: the diagnostics panel, until it becomes a workspace panel).

`src/lib/sim/components/hud/ViewerToolbar.svelte`:
- `import { drawers } from '$lib/stores/drawers';`
- the graphics chip: `class={chip($viewerOptions.graphicsPanelOpen)} onclick={viewerOptions.toggleGraphicsPanel} title="Graphics panel: sky, water & effects, quality (V)"` → `class={chip($drawers.open === 'graphics')} onclick={() => drawers.toggle('graphics')} title="Graphics settings: sky, water & effects, quality (V)"`
- the help row `['V', 'graphics (sky, water, quality)']` → `['V', 'graphics settings']`

`src/lib/sim/components/ViewerPanel.svelte`: remove `import GraphicsPanel …`; the right-side block becomes

```svelte
    <!-- Right: diagnostics (Actuators / Sensors / Plant), D -->
    {#if $viewerOptions.diagPanelOpen}
        <div class="absolute top-14 right-3 bottom-3 z-30 w-96 max-w-[calc(100%-1.5rem)]">
            <DiagPanel />
        </div>
    {/if}
```

and the header comment's `right-side    GraphicsPanel (Scene / Water / Render), V, or DiagPanel (Actuators / Sensors /` lines → `right-side    DiagPanel (Actuators / Sensors / Plant), D — closed by default (the graphics settings are a workspace drawer, V)`.

- [ ] **Step 6: Run the tests, the autofixer, the type check; look**

Run: `npx vitest run src/lib/sim/components/hud/lightPanels.test.ts src/lib/sim/viewerKeys.test.ts src/lib/sim/stores/viewerOptions.test.ts src/lib/components/SideDrawer.svelte.test.ts src/lib/stores/drawers.test.ts` → PASS.
Run: `grep -rn "graphicsPanelOpen\|toggleGraphicsPanel\|ui/sheet" src/lib/components/GraphConfigEditor.svelte src/lib/sim src/lib/workspace` → nothing.
The Svelte autofixer on every component changed. `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.
Live (read-only): `/` — Configure Graphs and Graphics open as drawers, no grey overlay, the plots and the scene still moving and clickable behind; ✕, Esc and the button close them; no setting changed.

- [ ] **Step 7: Commit**

```bash
git add src/lib/workspace/WorkspaceDrawers.svelte src/lib/sim/components/hud/lightPanels.test.ts src/routes/+page.svelte src/lib/workspace/WorkspaceToolbar.svelte src/lib/components/GraphConfigEditor.svelte src/lib/sim/components/hud/GraphicsPanel.svelte src/lib/sim/components/hud/ViewerToolbar.svelte src/lib/sim/components/ViewerPanel.svelte src/lib/sim/viewerKeys.ts src/lib/sim/viewerKeys.test.ts src/lib/sim/stores/viewerOptions.ts src/lib/sim/stores/viewerOptions.test.ts
git commit -m "Configure Graphs and the graphics settings as side drawers over the workspace (no grey overlay: the view and the plots update behind them; V, the viewer's chip and a toolbar Graphics button open the graphics one), the graphics settings light

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Diagnostics in the workspace's layout

**Files:**
- Modify: `src/lib/workspace/layout.ts`, `src/lib/workspace/layout.test.ts`, `src/lib/workspace/store.ts`, `src/lib/workspace/store.test.ts`

**Interfaces:**
- Produces: `PaneKind` gains `'diag'`; `DIAG_PANE: PaneInfo` (`{ id: 'diag', title: 'Diagnostics', kind: 'diag' }`); `knownPanes(plots)` ends with `DIAG_PANE`; `CLOSED_BY_DEFAULT: readonly string[]` (`['diag']`); `workspace.toggle(id: string): void`.

- [ ] **Step 1: Write the failing tests**

Append to `src/lib/workspace/layout.test.ts`'s top `describe` (import `dockManagerClosePane` from `@svgrid/grid` and `type DockGroup`):

```ts
    describe('Diagnostics', () => {
        const parentOf = (n: DockNode, id: string): DockGroup | null => {
            if (n.type === 'tabs') return null;
            if (n.children.some((c) => c.id === id)) return n;
            for (const c of n.children) { const g = parentOf(c, id); if (g) return g; }
            return null;
        };

        it('opens right of the viewer, 30 % of its width (the rest of the row unmoved)', () => {
            const both = presetLayout('both', panes);
            const s = syncPanes(both, panes, new Set());
            const main = s.main!;
            const viewer = findTabsWithPane(main, 'viewer')!, diag = findTabsWithPane(main, 'diag')!;
            const row = parentOf(main, diag.id)!;
            const vi = row.children.findIndex((c) => c.id === viewer.id), di = row.children.findIndex((c) => c.id === diag.id);
            expect(di).toBe(vi + 1);
            expect(row.sizes[di] / (row.sizes[vi] + row.sizes[di])).toBeCloseTo(0.3, 5);
            const beforeRow = parentOf(both.main!, viewer.id)!;
            expect(row.sizes.at(-1)).toBeCloseTo(beforeRow.sizes.at(-1)!, 5);
        });

        it('with the viewer not docked (closed, floating, at an edge), as a tab of the first group', () => {
            const s = syncPanes(dockManagerClosePane(presetLayout('both', panes), 'viewer'), panes, new Set(['viewer']));
            expect(ids(s)).toContain('diag');
            expect(findTabsWithPane(s.main!, 'diag')!.panes.length).toBeGreaterThan(1);
        });
    });
```

and change the existing expectations: in `'knows the viewer, the stats, the time window and a pane per plot'` the id list gains `'diag'` at its end; in `'every preset shows every pane once…'` → `expect(ids(s)).toEqual(panes.map((p) => p.id).filter((id) => id !== 'diag').sort());` (presets leave Diagnostics closed).

Append to `src/lib/workspace/store.test.ts`'s top `describe`:

```ts
    it('Diagnostics starts closed: a first load, an older saved layout, a preset, reset', () => {
        const fresh = createWorkspace(memory());
        fresh.load(panes);
        expect(shown(fresh)).not.toContain('diag');
        const older = createWorkspace(memory({ [WORKSPACE_KEY]: serialize({ dock: presetLayout('both', panes), hidden: [] }) }));
        older.load(panes);
        expect(shown(older)).not.toContain('diag');
        fresh.toggle('diag');
        fresh.preset('plots', panes);
        expect(shown(fresh)).not.toContain('diag');
        fresh.toggle('diag');
        fresh.reset(panes);
        expect(shown(fresh)).not.toContain('diag');
    });

    it('toggle opens and closes a pane (D, the diag chip), the known panes remembered', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.toggle('diag');
        expect(shown(w)).toContain('diag');
        expect(get(w).hidden.has('diag')).toBe(false);
        w.toggle('diag');
        expect(shown(w)).not.toContain('diag');
        expect(get(w).hidden.has('diag')).toBe(true);
    });
```

and change the existing expectations (Diagnostics now starts in `hidden`):
- `'a pane the user closed is hidden, stays hidden, and comes back when reopened'`: `expect([...get(w).hidden]).toEqual(['plot:1']);` → `expect([...get(w).hidden]).toEqual(['diag', 'plot:1']);` and `expect(get(w).hidden.size).toBe(0);` → `expect([...get(w).hidden]).toEqual(['diag']);`
- `'a floating window closed with several panes hides them all…'`: `toEqual(['plot:0', 'plot:1'])` → `toEqual(['diag', 'plot:0', 'plot:1'])`
- `'a preset keeps closed panes closed; reset shows every pane again'`: `expect(get(w).hidden.size).toBe(0);` → `expect([...get(w).hidden]).toEqual(['diag']);`
- `'a closed plot deleted from the setup is forgotten'`: `expect(get(w).hidden.size).toBe(0);` → `expect([...get(w).hidden]).toEqual(['diag']);`

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/workspace/layout.test.ts src/lib/workspace/store.test.ts`
Expected: FAIL — no `diag` pane; `w.toggle is not a function`.

- [ ] **Step 3: Implement the layout rule**

In `src/lib/workspace/layout.ts`:
- imports: add `dockSetSizes` to the `@svgrid/grid` import
- `export type PaneKind = 'viewer' | 'stats' | 'ranger' | 'plot';` → `export type PaneKind = 'viewer' | 'stats' | 'ranger' | 'plot' | 'diag';`
- after `FIXED_PANES` add:

```ts
/** Diagnostics (Actuators, Sensors, Plant): closed until asked for (D, the viewer's chip, Panels). */
export const DIAG_PANE: PaneInfo = { id: 'diag', title: 'Diagnostics', kind: 'diag' };
/** Panes closed on a first load, a preset and Reset. */
export const CLOSED_BY_DEFAULT: readonly string[] = [DIAG_PANE.id];
```

- `knownPanes` returns `[...FIXED_PANES, ...plots.map(…), DIAG_PANE]` (its doc: `…then one per plot in the setup's order, then Diagnostics.`)
- before `syncPanes` add:

```ts
function parentGroup(n: DockNode, childId: string): DockGroup | null {
    if (n.type === 'tabs') return null;
    if (n.children.some((c) => c.id === childId)) return n;
    for (const c of n.children) {
        const g = parentGroup(c, childId);
        if (g) return g;
    }
    return null;
}

/** A pane docked right of the viewer with 30 % of the viewer's width (the viewer keeps 70 %, the rest
 *  of the row unmoved); a tab of the first group when the viewer is not docked. */
function besideViewer(s: DockManagerState, pane: DockPane, gen: () => string): DockManagerState {
    const viewer = s.main ? findTabsWithPane(s.main, 'viewer') : null;
    if (!s.main || !viewer) return addPaneToMain(s, pane, gen);
    // The sizes before, by child id: the row's other children keep theirs whatever the dock does on insert.
    const before = parentGroup(s.main, viewer.id);
    const was = new Map(before ? before.children.map((c, i) => [c.id, before.sizes[i]] as const) : []);
    let main = dockInto(s.main, viewer.id, pane, 'right', gen);
    const leaf = findTabsWithPane(main, pane.id)!;
    const row = parentGroup(main, leaf.id);
    if (row) {
        // Extended: the viewer's row took the new pane (its former siblings are in it); else a new row
        // [viewer, pane] wraps the viewer and splits its whole share.
        const extended = row.children.some((c) => c.id !== viewer.id && c.id !== leaf.id && was.has(c.id));
        const share = extended ? (was.get(viewer.id) ?? 0) : 1;
        const sizes = row.children.map((c) => (c.id === viewer.id ? share * 0.7 : c.id === leaf.id ? share * 0.3 : (was.get(c.id) ?? 0)));
        main = dockSetSizes(main, row.id, sizes);
    }
    return { ...s, main };
}
```

- in `syncPanes`' add loop, right after `gen ??= createIdGen(s);` add:

```ts
        if (p.kind === 'diag') {
            s = besideViewer(s, toPane(p), gen);
            present.add(p.id);
            continue;
        }
```

- `syncPanes`' doc gains ` Diagnostics right of the viewer.` after `…anything else as a tab of the first group.`

- [ ] **Step 4: Implement the store**

In `src/lib/workspace/store.ts`:
- import `CLOSED_BY_DEFAULT` from `./layout`, and `dockManagerClosePane` with `allManagerPaneIds` from `@svgrid/grid`
- after `const onlyKnown = …` add:

```ts
    // The panes last given (load, sync…): a key or chip can toggle a pane without knowing the plots.
    let known: readonly PaneInfo[] = [];
    const withDefaults = (hidden: Iterable<string>, dock: DockManagerState) => {
        const present = new Set(allManagerPaneIds(dock));
        return new Set([...hidden, ...CLOSED_BY_DEFAULT.filter((id) => !present.has(id))]);
    };
```

- `load`: set `known = panes;` first; `const hidden = onlyKnown(saved?.hidden ?? [], panes);` → `const hidden = withDefaults(onlyKnown(saved?.hidden ?? [], panes), saved?.dock ?? { main: null, floating: [], autoHide: [] });`
- `changed`, `sync`: set `known = panes;` first (`reopen` does it in its new local function)
- `preset`: set `known = panes;` first; `const hidden = new Set(get(state).hidden);` → `const hidden = new Set([...get(state).hidden, ...CLOSED_BY_DEFAULT]);`
- `reset`: set `known = panes;` first; `hidden: new Set()` → `hidden: new Set(CLOSED_BY_DEFAULT)`
- move `reopen` out of the returned object into a local function defined before `return {` (so `toggle` can call it without `this`):

```ts
    const reopen = (id: string, panes: readonly PaneInfo[]): void => {
        known = panes;
        const cur = get(state);
        const hidden = new Set(cur.hidden);
        hidden.delete(id);
        commit({ dock: syncPanes(cur.dock, panes, hidden), hidden });
    };
```

  and in the returned object replace the `reopen(id, panes) { … },` method with `reopen,` followed by:

```ts
        /** A pane shown is closed (hidden), a pane not shown opened where it belongs (D, the diag chip). */
        toggle(id: string): void {
            const cur = get(state);
            if (!allManagerPaneIds(cur.dock).includes(id)) {
                reopen(id, known);
                return;
            }
            commit({ dock: dockManagerClosePane(cur.dock, id), hidden: new Set([...cur.hidden, id]) });
        },
```

- [ ] **Step 5: Run them to see them pass**

Run: `npx vitest run src/lib/workspace/layout.test.ts src/lib/workspace/store.test.ts` → PASS.
Run: `npx vitest run` → all pass (report the count). `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.

- [ ] **Step 6: Commit**

```bash
git add src/lib/workspace/layout.ts src/lib/workspace/layout.test.ts src/lib/workspace/store.ts src/lib/workspace/store.test.ts
git commit -m "workspace: a Diagnostics pane, closed on a first load, a preset and Reset (older saved layouts too), opened right of the viewer with 30 % of its width (a tab when the viewer is not docked), toggled by the store for D and the viewer's chip

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Diagnostics as a workspace panel

**Files:**
- Modify: `src/lib/sim/components/hud/DiagPanel.svelte`, `src/lib/sim/components/hud/tabs/ActuatorsTab.svelte`, `PlantTab.svelte`, `SensorsTab.svelte`, `src/lib/sim/components/hud/lightPanels.test.ts`, `src/lib/workspace/WorkspacePanels.svelte`, `src/lib/sim/viewerKeys.ts`, `src/lib/sim/viewerKeys.test.ts`, `src/lib/sim/components/hud/ViewerToolbar.svelte`, `src/lib/sim/components/ViewerPanel.svelte`, `src/lib/sim/stores/viewerOptions.ts`, `src/lib/sim/stores/viewerOptions.test.ts`
- Create: `src/lib/sim/components/hud/DiagPanel.svelte.test.ts`, `src/lib/sim/components/hud/testing/TabStub.svelte`

**Interfaces:**
- Consumes: `workspace.toggle` (Task 4), `DIAG_PANE` / `plotPaneId` (layout), portals (existing).
- Produces: `DiagPanel` props `{ visible: boolean }`.

- [ ] **Step 1: Write the failing tests**

In `lightPanels.test.ts`, `LIGHT` becomes `['./GraphicsPanel.svelte', './DiagPanel.svelte', './tabs/ActuatorsTab.svelte', './tabs/PlantTab.svelte', './tabs/SensorsTab.svelte']`.

Create `src/lib/sim/components/hud/testing/TabStub.svelte`:

```svelte
<!-- A diagnostics tab's stand-in in component tests (the tabs read live ROS stores). -->
<div data-testid="diag-tab"></div>
```

Create `src/lib/sim/components/hud/DiagPanel.svelte.test.ts`:

```ts
// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('./tabs/ActuatorsTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));
vi.mock('./tabs/SensorsTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));
vi.mock('./tabs/PlantTab.svelte', async () => ({ default: (await import('./testing/TabStub.svelte')).default }));

import DiagPanel from './DiagPanel.svelte';

describe('DiagPanel', () => {
    it('draws its tab only while visible, keeping the tab chosen', () => {
        const props = $state({ visible: false });
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(DiagPanel, { target, props });
        flushSync();
        expect(target.querySelector('[data-testid="diag-tab"]')).toBeNull();
        props.visible = true;
        flushSync();
        (target.querySelector('button[title="View Plant"]') as HTMLButtonElement).click();
        flushSync();
        expect(target.querySelector('[data-testid="diag-tab"]')).not.toBeNull();
        props.visible = false;
        flushSync();
        props.visible = true;
        flushSync();
        expect(target.querySelector('button[title="View Plant"]')!.className).toContain('bg-slate-100');
        unmount(c);
        target.remove();
    });
});
```

In `src/lib/sim/viewerKeys.test.ts`:
- add after the drawers mock:

```ts
const ws = vi.hoisted(() => ({ toggle: vi.fn() }));
vi.mock('$lib/workspace/store', () => ({ workspace: ws }));
```

- remove `toggleDiagPanel: vi.fn(),` from the `vo` mock; in `'never for a key something else already handled (an open menu)'` → `expect(ws.toggle).not.toHaveBeenCalled();` in place of `expect(vo.toggleDiagPanel).not.toHaveBeenCalled();`
- add:

```ts
    it('D toggles the Diagnostics panel', () => {
        expect(viewerKey(key('KeyD'), true)).toBe(true);
        expect(ws.toggle).toHaveBeenCalledWith('diag');
    });
```

In `src/lib/sim/stores/viewerOptions.test.ts`, delete the `describe('the diagnostics panel (D)', …)` block.

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/sim/components/hud/lightPanels.test.ts src/lib/sim/components/hud/DiagPanel.svelte.test.ts src/lib/sim/viewerKeys.test.ts`
Expected: FAIL — DiagPanel and the tabs' dark classes and `<Card`; the tab drawn while hidden; D not reaching `workspace.toggle`.

- [ ] **Step 3: Diagnostics as a light panel**

`src/lib/sim/components/hud/DiagPanel.svelte`:
- header comment's first line → `Diagnostics, a workspace panel (D, the viewer's diag chip, Panels): tabbed, its tab drawn only while the panel is visible.`
- remove `import { Card, CardContent } from '$lib/components/ui/card';`; add `let { visible }: { visible: boolean } = $props();` after `TABS`
- the shell: `<Card class="…">` → `<div class="flex h-full flex-col bg-white font-sans text-slate-900">`, `</Card>` → `</div>`; the tab strip → `<div class="flex shrink-0 border-b border-slate-200">`; the tab buttons' class list →

```ts
                class={[
                    'flex-1 px-3 py-2 text-[11px] font-semibold uppercase tracking-wider transition-colors',
                    'border-r border-slate-200 last:border-r-0',
                    activeTab === tab.id
                        ? 'bg-slate-100 text-slate-900'
                        : 'text-slate-600 hover:text-slate-950 hover:bg-slate-100',
                ].join(' ')}
```

- `<CardContent class="p-3 flex-1 overflow-auto">` → `<div class="flex-1 overflow-auto p-3">` and `</CardContent>` → `</div>`; its `{#if activeTab === 'actuators'}` chain is wrapped in `{#if visible} … {/if}`.

The three tabs, by the light table; PlantTab's selector buttons:

```ts
                    class={[
                        'px-2 py-0.5 text-[10px] rounded border',
                        selected === key
                            ? 'bg-slate-200 border-slate-500 text-slate-900'
                            : 'bg-slate-100 border-slate-300 text-slate-600 hover:text-slate-950',
                    ].join(' ')}
```

numbers `font-mono tabular-nums`, labels sans.

- [ ] **Step 4: In the workspace; the key, the chip, the viewer**

`src/lib/workspace/WorkspacePanels.svelte`: import `DiagPanel from '$lib/sim/components/hud/DiagPanel.svelte'` and add after the plots' `{#each}`:

```svelte
    <div class="absolute inset-0"><div class="h-full w-full" {@attach portals.body('diag')}><DiagPanel visible={visible.current.get('diag') ?? false} /></div></div>
```

`src/lib/sim/viewerKeys.ts`: `import { workspace } from '$lib/workspace/store';` and `KeyD: viewerOptions.toggleDiagPanel,` → `KeyD: () => workspace.toggle('diag'),`; the header comment's `D diagnostics` → `D diagnostics (a workspace panel)`.

`src/lib/sim/components/hud/ViewerToolbar.svelte`:
- `import { workspace } from '$lib/workspace/store';` and `import { allManagerPaneIds } from '@svgrid/grid';`; add `const diagShown = $derived(allManagerPaneIds($workspace.dock).includes('diag'));`
- the diag chip: `class={chip($viewerOptions.diagPanelOpen)} onclick={viewerOptions.toggleDiagPanel} title="Diagnostics panel (D)"` → `class={chip(diagShown)} onclick={() => workspace.toggle('diag')} title="Diagnostics panel (D)"`

`src/lib/sim/stores/viewerOptions.ts`: remove `diagPanelOpen` (field, doc, default) and `toggleDiagPanel` (function, export).

`src/lib/sim/components/ViewerPanel.svelte`: remove `import DiagPanel …` and the `{#if $viewerOptions.diagPanelOpen} … {/if}` block with its comment; the header comment's `right-side` line → removed (the viewer has no side panel); keep `viewerOptions` if still used, else drop its import.

- [ ] **Step 5: Run the tests, the autofixer, the type check; look**

Run: `npx vitest run src/lib/sim/components/hud/lightPanels.test.ts src/lib/sim/components/hud/DiagPanel.svelte.test.ts src/lib/sim/viewerKeys.test.ts src/lib/sim/stores/viewerOptions.test.ts` → PASS.
Run: `grep -rn "diagPanelOpen\|toggleDiagPanel" src` → nothing.
The Svelte autofixer on every component changed; `npx vitest run` → all pass; `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.
Live (read-only): `/` in Both — D opens Diagnostics right of the viewer (light, its three tabs), D closes it; Panels lists Diagnostics.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/components/hud/DiagPanel.svelte src/lib/sim/components/hud/DiagPanel.svelte.test.ts src/lib/sim/components/hud/testing/TabStub.svelte src/lib/sim/components/hud/tabs/ActuatorsTab.svelte src/lib/sim/components/hud/tabs/PlantTab.svelte src/lib/sim/components/hud/tabs/SensorsTab.svelte src/lib/sim/components/hud/lightPanels.test.ts src/lib/workspace/WorkspacePanels.svelte src/lib/sim/viewerKeys.ts src/lib/sim/viewerKeys.test.ts src/lib/sim/components/hud/ViewerToolbar.svelte src/lib/sim/components/ViewerPanel.svelte src/lib/sim/stores/viewerOptions.ts src/lib/sim/stores/viewerOptions.test.ts
git commit -m "Diagnostics as a workspace panel (D and the viewer's diag chip toggle it, right of the viewer), light, its tab drawn only while visible; the viewer has no side panel any more

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Live check and docs

**Files:**
- Create (scratchpad, not committed): `steps-viewer-panels.cjs`
- Modify: `README.md`, `docs/superpowers/plans/2026-09-30-light-theme-plot-readability.md` (status)

- [ ] **Step 1: The live check**

Create the scratchpad file `steps-viewer-panels.cjs`:

```js
// Diagnostics and the drawers, read-only: nothing chosen, no setting changed.
module.exports = async (page, shot) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const tabs = () => page.evaluate(() => [...document.querySelectorAll('[data-dock-tab]')].map((t) => t.getAttribute('data-dock-tab')));
  const btn = (text) => page.evaluate((t) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === t)?.click(), text);
  const layout = async (item) => {
    await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Layout')?.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, pointerType: 'mouse' })));
    await wait(300);
    await page.evaluate((i) => [...document.querySelectorAll('[role="menuitem"]')].find((m) => m.textContent.trim().startsWith(i))?.click(), item);
    await wait(800);
  };
  await layout('Reset'); await wait(1000);
  console.log('diag closed at first:', !(await tabs()).includes('diag'));
  await page.mouse.click(600, 500); await page.keyboard.press('KeyD'); await wait(800);
  console.log('D opens diag:', (await tabs()).includes('diag')); await shot('diag');
  await page.keyboard.press('KeyD'); await wait(500);
  console.log('D closes diag:', !(await tabs()).includes('diag'));
  await page.keyboard.press('KeyV'); await wait(600);
  const g = await page.evaluate(() => ({ drawer: document.querySelector('aside[aria-label="Graphics"]') !== null, overlay: [...document.querySelectorAll('body > *')].some((e) => getComputedStyle(e).position === 'fixed' && getComputedStyle(e).inset === '0px' && getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)'), bodyPointer: getComputedStyle(document.body).pointerEvents }));
  console.log('V opens the graphics drawer, non-modal:', JSON.stringify(g)); await shot('graphics');
  const hit = await page.evaluate(() => { const el = document.elementFromPoint(400, 400); return el?.closest('.sv-dock__content') ? 'workspace' : el?.tagName; });
  console.log('the workspace behind is clickable:', hit);
  await page.keyboard.press('Escape'); await wait(300);
  await page.evaluate(() => document.querySelector('aside[aria-label="Graphics"] input, aside[aria-label="Graphics"] button')?.focus());
  await page.keyboard.press('Escape'); await wait(400);
  console.log('Esc inside closes it:', await page.evaluate(() => document.querySelector('aside[aria-label="Graphics"]') === null));
  await btn('Configure Graphs'); await wait(600); await shot('graphs');
  console.log('Configure Graphs drawer, no overlay:', await page.evaluate(() => document.querySelector('aside[aria-label="Graph Configuration"]') !== null && getComputedStyle(document.body).pointerEvents !== 'none'));
  await btn('Done'); await wait(400);
  await layout('Reset');
};
```

Run (from the scratchpad): `HEADFUL=1 BASE=http://localhost:5174 PAGE=/ WAIT=12000 node shoot.cjs vp steps-viewer-panels.cjs`
Expected: `diag closed at first: true`, `D opens diag: true`, `D closes diag: true`, the graphics drawer `{"drawer":true,"overlay":false,"bodyPointer":"auto"}`, `the workspace behind is clickable: workspace`, `Esc inside closes it: true`, `Configure Graphs drawer, no overlay: true`. Look at the three screenshots.

Paint order: float a plot panel (its Float button), drag it under the right edge, open Graphics (V), and with `page.addStyleTag({ content: '* { pointer-events: auto !important; }' })` check `document.elementFromPoint` at the window's centre is inside `aside[aria-label="Graphics"]`.

- [ ] **Step 2: Docs**

README `## Dashboard`: `Configure Graphs at that plot` → `Configure Graphs at that plot (a side drawer, like the Graphics settings: no grey overlay, the workspace updates behind it)`; after `Panels reopens a closed panel;` add ` Diagnostics (D) opens right of the viewer;`.
README `## ROS viewer`: `V the Graphics panel, D the diagnostics panel (one of the two at a time, on the right)` → `V the graphics settings (a drawer), D the Diagnostics panel (in the workspace)`.
The light-theme plan's `## Status` gains: `Tasks 5–6 dropped (the HUD keeps its look); Tasks 7–8's light table applied to the graphics settings and Diagnostics by plans/2026-09-30-viewer-panels.md; Task 9 still on hold.`

- [ ] **Step 3: The whole suite and the type check**

Run: `npx vitest run` → all pass. `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.

- [ ] **Step 4: Commit**

```bash
git add README.md docs/superpowers/plans/2026-09-30-light-theme-plot-readability.md
git commit -m "docs: Diagnostics a workspace panel (D), the graphics settings and Configure Graphs side drawers without a grey overlay; live: D opens and closes Diagnostics, the drawers non-modal with the workspace clickable behind

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
