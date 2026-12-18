# Light Theme and Plot Readability Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Plots that read at a glance (distinct tick labels, the latest values in the legend, readable
series names) and a viewer HUD that is light and high-contrast for use in sunlight.

**Architecture:** Plot readability is three small pure helpers — tick decimals and the legend's sample
(`components/chartFormat.ts`), field paths from the flattener and labels built from them
(`stores/flatten.ts`, `stores/fieldLabels.ts`) — wired into Chart, telemetry, the graph setup and its
editor. The light theme swaps the HUD's dark classes for light ones by one exact table, guarded by a
source-scan test that lists each converted component; the 3D scene is untouched.

**Tech Stack:** Svelte 5, SvelteKit 2, Tailwind 4, uPlot, vitest 4 + happy-dom, puppeteer (live check).

**Spec:** `docs/superpowers/specs/2026-09-29-dock-workspace-design.md` — sections **One light theme** and
**Plot readability** (plot titles are already done on `dock-workspace`). Branch `light-theme`, cut from
`dock-workspace` at 1ef0b43.

## Status (2026-09-30)

**Tasks 1–4 (plot readability) go ahead. Tasks 5–9 (the light HUD and the stats' text) and Task 10's
contrast check are on hold:** the user is not sure about restyling the viewer's overlay and wants a more
refined, flexible overlay first — a design pass on the viewer overlay (and on the dock library) comes
before any HUD change. Task 10 shrinks to the README sentence on plot readability and the suite.

Update (2026-09-30, after the viewer-panels design): Tasks 5–6 dropped (the HUD keeps its look); Tasks
7–8's light table applied to the graphics settings and Diagnostics by `plans/2026-09-30-viewer-panels.md`;
Task 9 done in the polish pass (2026-09-30).

## Global Constraints

- Light for use in sunlight: the workspace chrome, the plots and the viewer's HUD (FLIGHT, SEA, actuators, toolbar chips, graphics and diagnostics panels) — **the 3D scene itself unchanged**.
- High contrast: slate-900 text on white or near-white, no grey-on-grey values.
- One type scale: a sans for labels, a mono for numbers.
- Tick labels never repeat: as many decimals as the axis's tick spacing needs (one decimal printed "0.3 m, 0.3 m, 0.2 m").
- Live values in the legend: each series shows its latest value when the cursor is not on the plot (today "--" until hovering).
- Readable default labels for a new series: the topic's last segment and the field's last segment(s), e.g. `fcs_vn300_quaternion_xyzw_pitch` → "vn300 · pitch" (the raw name as the tooltip); the card pickers show the same labels.
- The sidebar is **not** restyled (ruling R1).
- New components in runes mode; the Svelte autofixer clean on every component written or changed (legacy-mode files — Chart.svelte, Ranger.svelte, MiniStat.svelte — keep legacy mode; their `export let` report is expected).
- Tests: `npx vitest run` green; `npx svelte-check --tsconfig ./tsconfig.json --threshold error` shows only the **7 known errors** (src/lib/plugins/uplot-zoom.ts ×6, src/lib/components/Ranger.svelte ×1).
- Commits: single-line messages ending with `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`; branch `light-theme`; never stage `.gitignore`, `.mcp.json`, `.claude/`; no push, no merge.
- Live checks: the dev server on http://localhost:5174 (running), foxglove_bridge on 8865, headful Chrome on the user's desktop; never write a ROS parameter or setpoint, never arm manual input.
- `rtk` is not installed: plain commands.

## Review Focus

1. **HUD text over a bright sky or sea** (the cards are translucent) → still readable: every HUD text at least 4.5:1 against its card composited over white and over black. Test: Task 10's live contrast check.
2. **An axis with a tiny (1e-4) or huge (2500) tick spacing, negative values, a value a hair below zero** → distinct labels, never "-0.00". Test: Task 1 "labels stay distinct…" and "never -0".
3. **A series with no sample yet, or a chart with no data** → the legend shows "--", never "NaN" or a stale value; back on the plot the cursor's values. Test: Task 2 `latestIndex` on empty data; Task 10 live.
4. **A topic whose name has underscores** (`/fcs/actuator_commands`) → the label uses its real last segment "actuator_commands", not a guess from the flattened key. Test: Task 4 "a topic with underscores…".
5. **Two fields that would read the same** (two orientations in one message → both "pitch") → labels stay distinct in the pickers (the whole path for those). Test: Task 4 "labels stay distinct…".

## Decisions this plan makes (for review)

- **R1 — The sidebar keeps its current look.** The spec lists the sidebar under the light theme with high contrast, but you rejected the high-contrast sidebar and restored the old one (grey labels, blue titles) on 2026-09-29; that later decision wins. It is already light.
- **R2 — Workspace chrome and plots:** already light; only text below 4.5:1 on white changes — the stat cards' labels and the attitude visualizer's caption (`text-slate-400` → `text-slate-600`). Nothing else in the chrome is restyled.
- **R3 — The "GTA wasted" overlay keeps its styling** (a scene effect, not HUD text).
- **R4 — Readable labels come from the flattener's own path** (the flattened key cannot be split back: `/fcs/actuator_commands` and `/fcs/actuator/commands` flatten alike). Existing series keep their labels; only new series and the pickers use the readable ones.

## The light table (Tasks 5–8)

Every class on the left becomes the class on the right, in the files each task names (a divider is a
`border-t`/`border-b`/`border-r` line; a card or chip border is the element's own outline):

| dark | light |
|---|---|
| `bg-slate-900/80`, `bg-slate-900/85`, `bg-slate-900/90`, `bg-slate-900/70` | `bg-white/95` |
| `bg-slate-900` (the full-screen WebGPU notice) | `bg-white` |
| `text-slate-50`, `text-slate-100` | `text-slate-900` |
| `text-slate-200` | `text-slate-800` |
| `text-slate-300` | `text-slate-700` |
| `text-slate-400`, `text-slate-500` | `text-slate-600` |
| `text-slate-600` | `text-slate-500` |
| `hover:text-slate-100`, `hover:text-slate-200` | `hover:text-slate-950` |
| `border-slate-700`, `border-slate-700/70`, `border-slate-800/50` (dividers) | `border-slate-200` |
| `border-slate-700`, `border-slate-600` (card and chip outlines) | `border-slate-300` |
| `border-slate-500`, `border-slate-400` | `border-slate-500` |
| `bg-slate-800`, `bg-slate-800/50` | `bg-slate-100` |
| `hover:bg-slate-800`, `hover:bg-slate-800/50` | `hover:bg-slate-100` |
| `bg-slate-700`, `bg-slate-700/60` | `bg-slate-200` |
| `bg-slate-600`, `bg-slate-500` | `bg-slate-400` |
| `text-amber-300`, `text-amber-400` | `text-amber-800` |
| `bg-amber-300` | `bg-amber-600` |
| `text-rose-400` | `text-rose-700` |
| `bg-sky-400` | `bg-sky-600` |
| `bg-emerald-400` | `bg-emerald-600` |
| `border-emerald-400` | `border-emerald-600` |
| `text-emerald-200` | `text-emerald-800` |
| `bg-rose-500/70` | `bg-rose-600` |
| `bg-emerald-500/70` | `bg-emerald-600` |
| `bg-sky-500/25 border-sky-400/60 text-sky-50` | `bg-sky-100 border-sky-600 text-sky-900` |
| `bg-emerald-500/25 border-emerald-400/60 text-emerald-50` | `bg-emerald-100 border-emerald-600 text-emerald-900` |
| `bg-red-500/25 border-red-400/60 text-red-50` | `bg-red-100 border-red-600 text-red-900` |
| `bg-amber-500/25 border-amber-400/60 text-amber-50` | `bg-amber-100 border-amber-600 text-amber-900` |

Type: a card or panel's `font-mono` becomes `font-sans`; every element showing a number (it carries
`tabular-nums`, or is a readout such as a slider's value) gets `font-mono tabular-nums`.

---

### Task 1: Tick labels as precise as their spacing

**Files:**
- Create: `src/lib/components/chartFormat.ts`
- Test: `src/lib/components/chartFormat.test.ts`
- Modify: `src/lib/components/Chart.svelte` (the y axes' `values`)

**Interfaces:**
- Produces: `decimalsFor(incr: number): number`; `tickLabels(splits: readonly (number | null)[], incr: number, unit: string): string[]`

- [ ] **Step 1: Write the failing tests**

Create `src/lib/components/chartFormat.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { decimalsFor, tickLabels } from './chartFormat';

describe('tick labels', () => {
    it('as many decimals as the tick spacing needs', () => {
        expect(decimalsFor(5)).toBe(0);
        expect(decimalsFor(2.5)).toBe(1);
        expect(decimalsFor(0.25)).toBe(2);
        expect(decimalsFor(0.05)).toBe(2);
        expect(decimalsFor(1e-7)).toBe(7);
        expect(decimalsFor(2.5e-5)).toBe(6);
        expect(decimalsFor(0)).toBe(0);
    });

    it('0.05 m apart: 0.20 m, 0.25 m, … (one decimal printed 0.3 m, 0.3 m, 0.2 m)', () => {
        expect(tickLabels([0.2, 0.25, 0.3, 0.35], 0.05, 'm')).toEqual(['0.20 m', '0.25 m', '0.30 m', '0.35 m']);
    });

    it('labels stay distinct for tiny and huge spacings and negative values', () => {
        for (const incr of [1e-4, 0.002, 0.25, 5, 2500]) {
            const splits = [-2, -1, 0, 1, 2].map((k) => k * incr);
            const labels = tickLabels(splits, incr, 'deg');
            expect(new Set(labels).size, `incr ${incr}: ${labels}`).toBe(labels.length);
        }
    });

    it('never -0, no unit when there is none, nothing for a missing tick', () => {
        expect(tickLabels([-0.00001, 0.05], 0.05, 'm')).toEqual(['0.00 m', '0.05 m']);
        expect(tickLabels([1, 2], 1, '')).toEqual(['1', '2']);
        expect(tickLabels([null, 1], 1, 'N')).toEqual(['', '1 N']);
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/components/chartFormat.test.ts`
Expected: FAIL — `Failed to resolve import "./chartFormat"`.

- [ ] **Step 3: Implement**

Create `src/lib/components/chartFormat.ts`:

```ts
// Chart text: axis tick labels as precise as their spacing (one decimal printed "0.3 m, 0.3 m, 0.2 m"
// for ticks 0.05 m apart), and the legend's sample while the cursor is off the plot (the latest).

/** Decimals that print a tick increment exactly (uPlot's are 1, 2, 2.5 or 5 × 10ⁿ: 0.25 → 2, 5 → 0). */
export function decimalsFor(incr: number): number {
    if (!Number.isFinite(incr) || incr <= 0) return 0;
    const s = String(parseFloat(incr.toPrecision(12)));
    const exp = /e-(\d+)$/.exec(s);
    if (exp) return Number(exp[1]) + (s.slice(0, s.indexOf('e')).split('.')[1]?.length ?? 0);
    return s.split('.')[1]?.length ?? 0;
}

/** A y axis's tick labels with their unit: distinct for distinct ticks, never "-0". */
export function tickLabels(splits: readonly (number | null)[], incr: number, unit: string): string[] {
    const d = decimalsFor(incr);
    return splits.map((v) => {
        if (v == null) return '';
        const s = (Math.abs(v) < 0.5 * 10 ** -d ? 0 : v).toFixed(d);
        return unit ? `${s} ${unit}` : s;
    });
}
```

In `src/lib/components/Chart.svelte`, add `import { tickLabels } from './chartFormat';` to the imports and replace the y axis's
`values: (u: uPlot, vals: number[]) => vals.map(v => v != null ? v.toFixed(1) + ' ' + axis.label : '')`
with
`values: (u: uPlot, vals: number[], _axis: number, _space: number, incr: number) => tickLabels(vals, incr, axis.label)`.

- [ ] **Step 4: Run them to see them pass; check the type and the autofixer**

Run: `npx vitest run src/lib/components/chartFormat.test.ts` → PASS (4 tests).
Run: `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.

- [ ] **Step 5: Commit**

```bash
git add src/lib/components/chartFormat.ts src/lib/components/chartFormat.test.ts src/lib/components/Chart.svelte
git commit -m "plots: tick labels as precise as the tick spacing (0.20 m, 0.25 m — one decimal printed 0.3 m, 0.3 m, 0.2 m), never -0

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: The latest values in the legend

**Files:**
- Modify: `src/lib/components/chartFormat.ts`, `src/lib/components/chartFormat.test.ts`, `src/lib/components/Chart.svelte`

**Interfaces:**
- Produces: `latestIndex(data: readonly (readonly unknown[])[]): number` (−1 when there is no sample)

- [ ] **Step 1: Write the failing test**

Append to `src/lib/components/chartFormat.test.ts` (and import `latestIndex`):

```ts
describe("the legend's sample off the plot", () => {
    it('the latest sample, or none before the first', () => {
        expect(latestIndex([[0, 1, 2], [5, 6, 7]])).toBe(2);
        expect(latestIndex([[], []])).toBe(-1);
        expect(latestIndex([])).toBe(-1);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/components/chartFormat.test.ts`
Expected: FAIL — `latestIndex is not a function` (or not exported).

- [ ] **Step 3: Implement**

Append to `src/lib/components/chartFormat.ts`:

```ts
/** The legend's sample while the cursor is off the plot: the latest (−1: none yet). */
export const latestIndex = (data: readonly (readonly unknown[])[]): number => (data[0]?.length ?? 0) - 1;
```

In `src/lib/components/Chart.svelte`:
- import `latestIndex` next to `tickLabels`;
- after `const heightFor = …` add:

```ts
    /** The cursor off the plot: the legend shows each series' latest value, not "--". */
    function showLatest(chart: uPlot): void {
        const off = chart.cursor.left == null || chart.cursor.left < 0;
        const idx = latestIndex(chart.data as unknown as unknown[][]);
        if (off && idx >= 0) chart.setLegend({ idx }, false);
    }
```

- in `buildOptions`' `hooks`, add `setCursor: [(chart) => showLatest(chart)],` and, inside the existing `ready` hook's function, `showLatest(chart);` as its first line;
- in the `$: if (u && data && active) {` block, after `u.setData(data);` add `showLatest(u);`.

- [ ] **Step 4: Run it to see it pass; check it live**

Run: `npx vitest run src/lib/components/chartFormat.test.ts` → PASS (5 tests).
Live (read-only): create the scratchpad file `steps-legend.cjs`:

```js
// The legends with the mouse off the plots: numbers, not "--".
module.exports = async (page) => {
  await page.mouse.move(5, 5);
  await new Promise((r) => setTimeout(r, 3000));
  console.log('LEGEND', JSON.stringify(await page.evaluate(() => [...document.querySelectorAll('.chart-fill .u-legend .u-value')].map((e) => e.textContent).slice(0, 12))));
};
```

Run (from the scratchpad): `HEADFUL=1 BASE=http://localhost:5174 PAGE=/ WAIT=12000 node shoot.cjs legend steps-legend.cjs`
Expected: the values are numbers (a series without a sample yet stays `--`).

- [ ] **Step 5: Commit**

```bash
git add src/lib/components/chartFormat.ts src/lib/components/chartFormat.test.ts src/lib/components/Chart.svelte
git commit -m "plots: the legend shows each series' latest value while the cursor is off the plot (it showed -- until hovering)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Each field's path, from the flattener

**Files:**
- Modify: `src/lib/stores/flatten.ts`
- Test: `src/lib/stores/flatten.test.ts` (extend)

**Interfaces:**
- Produces: `interface FieldPath { segments: string[]; last: 'key' | 'element' | 'euler' }`; `flattenMessage(prefix: string, msg: unknown, paths?: Map<string, FieldPath>): Record<string, number> | null` (unchanged result; `paths` filled per field when given)

- [ ] **Step 1: Write the failing test**

Append to `src/lib/stores/flatten.test.ts`'s `describe` (import `type FieldPath` too):

```ts
    it("records each field's path: its names and what the last one is (a key, an element, a derived angle)", () => {
        const paths = new Map<string, FieldPath>();
        flattenMessage('fcs_vn300', { quaternion_xyzw: [0, 0, 0, 1], vel_body_ms: [1, 2, 3], ins_status: 2 }, paths);
        expect(paths.get('fcs_vn300_quaternion_xyzw_pitch')).toEqual({ segments: ['quaternion_xyzw', 'pitch'], last: 'euler' });
        expect(paths.get('fcs_vn300_vel_body_ms_0')).toEqual({ segments: ['vel_body_ms', '0'], last: 'element' });
        expect(paths.get('fcs_vn300_ins_status')).toEqual({ segments: ['ins_status'], last: 'key' });

        flattenMessage('fcs_sample', { actuator_names: ['flap_P'], actuator_positions_rad: [0.1] }, paths);
        expect(paths.get('fcs_sample_actuator_positions_rad_flap_P')).toEqual({ segments: ['actuator_positions_rad', 'flap_P'], last: 'element' });

        flattenMessage('tf', { transforms: [{ child_frame_id: 'base_link', transform: { translation: { x: 1, y: 2, z: 3 } } }] }, paths);
        expect(paths.get('tf_transforms_base_link_transform_translation_z')).toEqual({ segments: ['transforms', 'base_link', 'transform', 'translation', 'z'], last: 'key' });
    });
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/stores/flatten.test.ts`
Expected: FAIL — `expected undefined to deeply equal { segments: … }` (no paths recorded).

- [ ] **Step 3: Implement**

In `src/lib/stores/flatten.ts`:
- after `type Leaf = …` add:

```ts
/** Where a field sits in its message: its path's names (as the message names them), and what the last
 *  one is — an object's key, an array element's name or index, or a roll / pitch / yaw derived from an
 *  orientation. */
export interface FieldPath { segments: string[]; last: 'key' | 'element' | 'euler' }
```

- `flattenMessage`'s signature → `export function flattenMessage(prefix: string, msg: unknown, paths?: Map<string, FieldPath>): Record<string, number> | null {` and its doc comment gains ` Each field's path goes into \`paths\` when given.`
- replace `put`, `euler` and `visit` with:

```ts
    const put = (key: string, v: number, segments: string[], last: FieldPath['last']): boolean => {
        out[key] = v;
        paths?.set(key, { segments, last });
        return ++count <= MAX_FIELDS;
    };

    const euler = (path: string, segments: string[], q: { x: number; y: number; z: number; w: number }): boolean => {
        const e = quaternionToEuler(q);
        return put(`${path}_roll`, e.roll, [...segments, 'roll'], 'euler')
            && put(`${path}_pitch`, e.pitch, [...segments, 'pitch'], 'euler')
            && put(`${path}_yaw`, e.yaw, [...segments, 'yaw'], 'euler');
    };

    // key: v's field name in parent (null for array elements and the message itself); last: what v is to its parent.
    const visit = (path: string, segments: string[], v: unknown, parent: Record<string, unknown> | null, key: string | null, last: FieldPath['last']): boolean => {
        if (isLeaf(v)) return put(path, toNumber(v), segments, last);
        if (isArrayLike(v)) {
            if (v.length > MAX_ARRAY) return false;
            if (v.length === 0) return true;
            const first = v[0];
            if (isLeaf(first)) {
                const names = parent && key !== null ? precedingNames(parent, key, v.length) : null;
                for (let i = 0; i < v.length; i++) {
                    const name = names ? names[i] : String(i);
                    if (!put(`${path}_${safe(name)}`, toNumber(v[i] as Leaf), [...segments, name], 'element')) return false;
                }
                if (key !== null && isXyzwArray(key, v)) {
                    const [x, y, z, w] = Array.from(v as ArrayLike<Leaf>, toNumber);
                    return euler(path, segments, { x, y, z, w });
                }
                return true;
            }
            if (isObject(first)) {
                const names = elementNames(v);
                for (let i = 0; i < v.length; i++) {
                    const name = names ? names[i] : String(i);
                    if (!visit(`${path}_${safe(name)}`, [...segments, name], v[i], null, null, 'element')) return false;
                }
            }
            return true;
        }
        if (isObject(v)) {
            for (const [k, child] of Object.entries(v)) {
                if (k === 'header') continue;
                if (!visit(`${path}_${safe(k)}`, [...segments, k], child, v, k, 'key')) return false;
            }
            if (isQuaternion(v)) return euler(path, segments, v as { x: number; y: number; z: number; w: number });
        }
        return true;
    };

    return visit(prefix, [], msg, null, null, 'key') ? out : null;
```

(`safe(String(i))` is the index unchanged, so the keys are exactly as before.)

- [ ] **Step 4: Run them to see them pass**

Run: `npx vitest run src/lib/stores/flatten.test.ts` → PASS (all, the existing ones unchanged).

- [ ] **Step 5: Commit**

```bash
git add src/lib/stores/flatten.ts src/lib/stores/flatten.test.ts
git commit -m "flatten: each field's path recorded on request (its names as the message has them, and whether the last is a key, an element or a derived angle) for readable labels

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Readable field labels in the editor

**Files:**
- Create: `src/lib/stores/fieldLabels.ts`; Test: `src/lib/stores/fieldLabels.test.ts`
- Modify: `src/lib/types.ts` (GraphConfigState), `src/lib/stores/graph-config.ts` (setAvailableFields, defaults, load, reset), `src/lib/stores/telemetry.ts` (record paths, publish labels), `src/lib/components/GraphConfigEditor.svelte` (pickers, new series label)
- Test: `src/lib/stores/graph-config.test.ts` (extend)

**Interfaces:**
- Consumes (Task 3): `FieldPath`, `flattenMessage(prefix, msg, paths)`.
- Produces: `fieldLabel(topic: string, path: FieldPath): string`; `distinctLabels(fields: ReadonlyMap<string, { topic: string; path: FieldPath }>): Map<string, string>`; `GraphConfigState.fieldLabels: Record<string, string>`; `graphConfig.setAvailableFields(fields: string[], labels?: Record<string, string>)`.

- [ ] **Step 1: Write the failing tests**

Create `src/lib/stores/fieldLabels.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { distinctLabels, fieldLabel } from './fieldLabels';

describe('readable field labels', () => {
    it("the topic's last segment and the field's last segment (vn300 · pitch)", () => {
        expect(fieldLabel('/fcs/vn300', { segments: ['quaternion_xyzw', 'pitch'], last: 'euler' })).toBe('vn300 · pitch');
        expect(fieldLabel('/fcs/vn300', { segments: ['ins_status'], last: 'key' })).toBe('vn300 · ins_status');
    });

    it("an array element keeps its array's name; an x / y / z / w its parent's", () => {
        expect(fieldLabel('/fcs/vn300', { segments: ['vel_body_ms', '0'], last: 'element' })).toBe('vn300 · vel_body_ms 0');
        expect(fieldLabel('/fcs/sample', { segments: ['actuator_positions_rad', 'flap_P'], last: 'element' })).toBe('sample · actuator_positions_rad flap_P');
        expect(fieldLabel('/tf', { segments: ['transforms', 'base_link', 'transform', 'translation', 'z'], last: 'key' })).toBe('tf · translation z');
    });

    it('a topic with underscores keeps its real last segment', () => {
        expect(fieldLabel('/fcs/actuator_commands', { segments: ['angle_commands_rad', 'flap_P'], last: 'element' })).toBe('actuator_commands · angle_commands_rad flap_P');
    });

    it('labels stay distinct: fields that would read the same show their whole path', () => {
        const labels = distinctLabels(new Map([
            ['a_imu_orientation_pitch', { topic: '/a', path: { segments: ['imu', 'orientation', 'pitch'], last: 'euler' as const } }],
            ['a_ref_orientation_pitch', { topic: '/a', path: { segments: ['ref', 'orientation', 'pitch'], last: 'euler' as const } }],
            ['a_speed', { topic: '/a', path: { segments: ['speed'], last: 'key' as const } }],
        ]));
        expect(labels.get('a_imu_orientation_pitch')).toBe('a · imu orientation pitch');
        expect(labels.get('a_ref_orientation_pitch')).toBe('a · ref orientation pitch');
        expect(labels.get('a_speed')).toBe('a · speed');
    });
});
```

Append to `src/lib/stores/graph-config.test.ts`'s `describe`:

```ts
    it('the available fields come with their readable labels (runtime only)', () => {
        graphConfig.setAvailableFields(['fcs_vn300_quaternion_xyzw_pitch'], { fcs_vn300_quaternion_xyzw_pitch: 'vn300 · pitch' });
        expect(get(graphConfig).fieldLabels).toEqual({ fcs_vn300_quaternion_xyzw_pitch: 'vn300 · pitch' });
        graphConfig.setAvailableFields([]);
        expect(get(graphConfig).fieldLabels).toEqual({});
    });
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/stores/fieldLabels.test.ts src/lib/stores/graph-config.test.ts`
Expected: FAIL — `./fieldLabels` unresolved; `fieldLabels` undefined.

- [ ] **Step 3: Implement the labels and the setup's field list**

Create `src/lib/stores/fieldLabels.ts`:

```ts
// Readable names for the dashboard's fields — the editor's pickers and a new series' label: the topic's
// last segment and the field's last segment(s) ("vn300 · pitch" for fcs_vn300_quaternion_xyzw_pitch),
// from the flattener's own path (a flattened key cannot be split back: /fcs/actuator_commands and
// /fcs/actuator/commands flatten alike). The raw name stays the tooltip.
import type { FieldPath } from './flatten';

const COMPONENT = /^[xyzw]$/;
const topicName = (topic: string): string => topic.split('/').filter(Boolean).at(-1) ?? topic;

/** An array element keeps its array's name, an x / y / z / w its parent's; a derived angle stands alone. */
export function fieldLabel(topic: string, path: FieldPath): string {
    const s = path.segments;
    const last = s.at(-1) ?? '';
    const parent = s.at(-2);
    const tail = path.last === 'euler' || parent === undefined ? [last]
        : path.last === 'element' || COMPONENT.test(last) ? [parent, last] : [last];
    return `${topicName(topic)} · ${tail.join(' ')}`;
}

/** Every field's label, distinct: fields that would read the same show their whole path instead. */
export function distinctLabels(fields: ReadonlyMap<string, { topic: string; path: FieldPath }>): Map<string, string> {
    const short = new Map([...fields].map(([key, f]) => [key, fieldLabel(f.topic, f.path)]));
    const uses = new Map<string, number>();
    for (const label of short.values()) uses.set(label, (uses.get(label) ?? 0) + 1);
    return new Map([...short].map(([key, label]) => {
        if (uses.get(label) === 1) return [key, label];
        const f = fields.get(key)!;
        return [key, `${topicName(f.topic)} · ${f.path.segments.join(' ')}`];
    }));
}
```

In `src/lib/types.ts`, `GraphConfigState` gains after `availableFields: string[];`:

```ts
    /** Each available field's readable label (runtime, not saved). */
    fieldLabels: Record<string, string>;
```

In `src/lib/stores/graph-config.ts`:
- `DEFAULT_CONFIG`: after `availableFields: []` add `, fieldLabels: {}` (keep the object's formatting);
- in `loadConfig`: `availableFields: [] };` → `availableFields: [], fieldLabels: {} };`;
- `setAvailableFields(fields: string[]) { update(state => ({ ...state, availableFields: fields })); }` →

```ts
        setAvailableFields(fields: string[], labels: Record<string, string> = {}) {
            update(state => ({ ...state, availableFields: fields, fieldLabels: labels }));
        },
```

- in `reset()`: `availableFields: get({ subscribe }).availableFields` → `availableFields: get({ subscribe }).availableFields, fieldLabels: get({ subscribe }).fieldLabels`.

- [ ] **Step 4: Implement telemetry and the editor**

In `src/lib/stores/telemetry.ts`:
- imports: `import { flattenMessage, topicPrefix, type FieldPath } from './flatten';` and `import { distinctLabels } from './fieldLabels';`
- after `const prefixes = new Map<string, string>();` add `const fieldInfo = new Map<string, { topic: string; path: FieldPath }>();`
- in `flush()`: `graphConfig.setAvailableFields([...latestValues.keys()].sort());` → `graphConfig.setAvailableFields([...latestValues.keys()].sort(), Object.fromEntries(distinctLabels(fieldInfo)));`
- in `onTopicMessage`, replace

```ts
        for (const key in fields) {
            if (!latestValues.has(key)) fieldsSeen = true;
            latestValues.set(key, fields[key]);
        }
```

with

```ts
        let fresh = false;
        for (const key in fields) {
            if (!latestValues.has(key)) fresh = true;
            latestValues.set(key, fields[key]);
        }
        if (fresh) {
            // New fields (rare): their paths, for the readable labels.
            fieldsSeen = true;
            const paths = new Map<string, FieldPath>();
            flattenMessage(prefix, message, paths);
            for (const [key, path] of paths) fieldInfo.set(key, { topic, path });
        }
```

In `src/lib/components/GraphConfigEditor.svelte`:
- after `const availableFields = $derived($graphConfig.availableFields);` add:

```ts
    // Readable names (the raw field as the tooltip).
    const labelOf = (field: string): string => $graphConfig.fieldLabels[field] ?? field;
```

- `addSeriesToPlot`: `label: fieldKey,` → `label: labelOf(fieldKey),`
- the card picker trigger `<span class="truncate">{stats[role] || 'None'}</span>` → `<span class="truncate" title={stats[role]}>{stats[role] ? labelOf(stats[role]) : 'None'}</span>`
- in the card picker, `<Select.Item value={stats[role]} label={stats[role]}>{stats[role]}</Select.Item>` → `<Select.Item value={stats[role]} label={labelOf(stats[role])} title={stats[role]}>{labelOf(stats[role])}</Select.Item>`
- both `<Select.Item value={field} label={field}>{field}</Select.Item>` (card picker and "Add series...") → `<Select.Item value={field} label={labelOf(field)} title={field}>{labelOf(field)}</Select.Item>`

- [ ] **Step 5: Run the tests, the autofixer, the type check; look at it live**

Run: `npx vitest run src/lib/stores/fieldLabels.test.ts src/lib/stores/graph-config.test.ts src/lib/stores/flatten.test.ts` → PASS.
The Svelte autofixer on GraphConfigEditor.svelte (suggestions about its scrolling `$effect` are expected).
Run: `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.
Live (read-only): open Configure Graphs, open the INS Status card picker → items read like "vn300 · ins_status", the raw name on hover. Close without choosing.

- [ ] **Step 6: Commit**

```bash
git add src/lib/stores/fieldLabels.ts src/lib/stores/fieldLabels.test.ts src/lib/types.ts src/lib/stores/graph-config.ts src/lib/stores/graph-config.test.ts src/lib/stores/telemetry.ts src/lib/components/GraphConfigEditor.svelte
git commit -m "readable field names: the topic's last segment and the field's (vn300 · pitch, sample · actuator_positions_rad flap_P, tf · translation z; distinct when two would read alike) in the editor's pickers and as a new series' label, the raw name as the tooltip

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Light HUD — the cards and the viewer's notices

**Files:**
- Create: `src/lib/sim/components/hud/lightHud.test.ts`
- Modify: `src/lib/sim/components/hud/FlightCard.svelte`, `SeaCard.svelte`, `ActuatorStrip.svelte`, `src/lib/sim/components/ViewerPanel.svelte` (its notices: the WebGPU screen, "Waiting for sim connection…", the vessel description line)

**Interfaces:**
- Produces: `lightHud.test.ts` with a `LIGHT` list that Tasks 6–8 extend.

- [ ] **Step 1: Write the failing test**

Create `src/lib/sim/components/hud/lightHud.test.ts`:

```ts
import { describe, expect, it } from 'vitest';

// The viewer's HUD is light for sunlight: no dark card and no pale text left in these components
// (the 3D scene and the "wasted" overlay excepted).
const sources = import.meta.glob(['./*.svelte', './tabs/*.svelte', '../ViewerPanel.svelte'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const DARK = /(?<![\w-])(?:bg-slate-[6-9]00(?:\/\d+)?|(?:hover:)?text-slate-(?:50|100|200|300)|border-slate-[6-8]00(?:\/\d+)?|text-(?:amber|rose|red|emerald|sky)-(?:50|100|200|300|400)|bg-(?:sky|emerald|red|amber|rose)-500\/\d+|hover:bg-slate-800(?:\/\d+)?)(?![\w-])/g;
const LIGHT = ['./FlightCard.svelte', './SeaCard.svelte', './ActuatorStrip.svelte', '../ViewerPanel.svelte'];

describe('light HUD', () => {
    for (const file of LIGHT) {
        it(`${file}: no dark classes`, () => {
            expect(sources[file], file).toBeDefined();
            expect(sources[file].match(DARK) ?? []).toEqual([]);
        });
    }
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts`
Expected: FAIL — each file lists its dark classes (e.g. `bg-slate-900/80`, `text-slate-100`).

- [ ] **Step 3: Convert**

In the four files, replace every class by **the light table** above (e.g. FlightCard's card `bg-slate-900/80 backdrop-blur-sm text-slate-100 font-mono {armed ? 'border-emerald-400' : 'border-slate-700'}` → `bg-white/95 backdrop-blur-sm text-slate-900 font-sans shadow-sm {armed ? 'border-emerald-600' : 'border-slate-300'}`; its MANUAL chip `border-emerald-400 bg-emerald-500/25 text-emerald-200` / `border-slate-600 text-slate-300 hover:bg-slate-800` → `border-emerald-600 bg-emerald-100 text-emerald-800` / `border-slate-300 text-slate-700 hover:bg-slate-100`; its dot `bg-emerald-400` / `border border-slate-400` → `bg-emerald-600` / `border border-slate-500`). Apply the table's type rule: the cards `font-sans`; FlightCard's actual, target and footer numbers, SeaCard's summary line and transition line (numbers), ActuatorStrip's value columns get `font-mono tabular-nums`. ViewerPanel's WebGPU screen becomes `bg-white text-slate-900` with `text-slate-600` detail and `text-slate-800` flag names; its two notices `bg-white/95 text-slate-900` / `bg-white/95 text-slate-800` with `shadow-sm border border-slate-300`.

- [ ] **Step 4: Run it to see it pass; autofixer; look at it**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → PASS (4 tests).
The Svelte autofixer on the four files (ViewerPanel's store / `$effect` suggestions are expected).
Live (read-only): the scratchpad `shoot.cjs`, `HEADFUL=1 BASE=http://localhost:5174 PAGE=/viewer` → look at the screenshot: light Flight, Sea and Actuators cards, readable over the sea and the sky.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/hud/lightHud.test.ts src/lib/sim/components/hud/FlightCard.svelte src/lib/sim/components/hud/SeaCard.svelte src/lib/sim/components/hud/ActuatorStrip.svelte src/lib/sim/components/ViewerPanel.svelte
git commit -m "light HUD: the Flight, Sea and Actuators cards and the viewer's notices light and high-contrast for sunlight (labels in sans, numbers in mono), guarded by a test that no dark class is left

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Light HUD — the toolbar chips and the help

**Files:**
- Modify: `src/lib/sim/components/hud/ViewerToolbar.svelte`, `src/lib/sim/components/hud/lightHud.test.ts` (LIGHT list)

- [ ] **Step 1: Extend the guard**

In `lightHud.test.ts`, add `'./ViewerToolbar.svelte'` to `LIGHT`.

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts`
Expected: FAIL for `./ViewerToolbar.svelte` (its chips, reset chip and help popover classes).

- [ ] **Step 3: Convert**

Replace `chip`:

```ts
    function chip(on: boolean): string {
        return [
            'px-2 py-1 rounded-md border font-sans text-[11px] font-medium backdrop-blur-sm transition-colors',
            on
                ? 'bg-sky-100 border-sky-600 text-sky-900'
                : 'bg-white/90 border-slate-300 text-slate-800 hover:text-slate-950 hover:bg-white',
        ].join(' ');
    }
```

and `resetChip`'s tones and base:

```ts
    function resetChip(phase: keyof typeof RESET_LABEL): string {
        const tone = phase === 'done' ? 'bg-emerald-100 border-emerald-600 text-emerald-900'
            : phase === 'failed' ? 'bg-red-100 border-red-600 text-red-900'
            : phase === 'pending' ? 'bg-amber-100 border-amber-600 text-amber-900'
            : 'bg-white/90 border-slate-300 text-slate-800 hover:text-slate-950 hover:bg-white';
        return `px-2 py-1 rounded-md border font-sans text-[11px] font-medium backdrop-blur-sm transition-colors ${tone}`;
    }
```

The key letters inside the chips (`<span class="text-slate-500">F</span>` …) → `text-slate-600 font-mono`. The help popover `w-80 rounded-md border border-slate-700 bg-slate-900/90 p-3 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-2` → `w-80 rounded-md border border-slate-300 bg-white/95 p-3 font-sans text-[11px] text-slate-800 shadow-md backdrop-blur-sm space-y-2`; its headings and key names by the table (`text-slate-400` → `text-slate-600`; key names `font-mono`).

- [ ] **Step 4: Run it to see it pass; autofixer; look**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → PASS (5).
Autofixer on ViewerToolbar.svelte. Live (read-only): chips readable; the arrows chip (press F) shows the light "on" state; H opens the light help.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/hud/ViewerToolbar.svelte src/lib/sim/components/hud/lightHud.test.ts
git commit -m "light HUD: the viewer's toolbar chips (reset, layers, panels) and the help popover light and high-contrast

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: Light HUD — the Graphics panel

**Files:**
- Modify: `src/lib/sim/components/hud/GraphicsPanel.svelte`, `src/lib/sim/components/hud/lightHud.test.ts`

- [ ] **Step 1: Extend the guard**

Add `'./GraphicsPanel.svelte'` to `LIGHT`.

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → FAIL for `./GraphicsPanel.svelte`.

- [ ] **Step 3: Convert**

Replace `chip`:

```ts
    function chip(on: boolean): string {
        return [
            'flex-1 rounded-md border px-2 py-1 text-[11px] capitalize transition-colors disabled:opacity-40 disabled:pointer-events-none',
            on ? 'bg-sky-100 border-sky-600 text-sky-900' : 'border-slate-300 text-slate-700 hover:text-slate-950 hover:bg-slate-100',
        ].join(' ');
    }
```

The tab buttons' class list:

```ts
                class={[
                    'flex-1 px-3 py-2 text-[10px] font-semibold uppercase tracking-wider transition-colors',
                    'border-r border-slate-200 last:border-r-0',
                    activeTab === tab.id ? 'bg-slate-100 text-slate-900' : 'text-slate-600 hover:text-slate-950 hover:bg-slate-100',
                ].join(' ')}
```

Every other class by the light table: the card (`bg-white/95 … text-slate-900 border-slate-300 font-sans shadow-sm`), the tab strip divider `border-b border-slate-200`, the body `text-slate-700`, section dividers `border-t border-slate-200`, warnings `text-amber-800`, the reset link `text-slate-600 hover:text-slate-950`; slider readouts (the `w-10 text-right` spans and other numbers) get `font-mono tabular-nums`.

- [ ] **Step 4: Run it to see it pass; autofixer; look**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → PASS (6).
Autofixer on GraphicsPanel.svelte. Live (read-only): press V, look at each tab (Scene, Water, Render) — do not change any setting.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/hud/GraphicsPanel.svelte src/lib/sim/components/hud/lightHud.test.ts
git commit -m "light HUD: the Graphics panel (Scene, Water, Render) light and high-contrast, its readouts in mono

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: Light HUD — the diagnostics panel and its tabs

**Files:**
- Modify: `src/lib/sim/components/hud/DiagPanel.svelte`, `src/lib/sim/components/hud/tabs/ActuatorsTab.svelte`, `PlantTab.svelte`, `SensorsTab.svelte`, `src/lib/sim/components/hud/lightHud.test.ts`

- [ ] **Step 1: Extend the guard**

Add `'./DiagPanel.svelte'`, `'./tabs/ActuatorsTab.svelte'`, `'./tabs/PlantTab.svelte'`, `'./tabs/SensorsTab.svelte'` to `LIGHT`.

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → FAIL for DiagPanel, ActuatorsTab and PlantTab (SensorsTab has no dark class and passes).

- [ ] **Step 3: Convert**

DiagPanel's tab buttons:

```ts
                class={[
                    'flex-1 px-3 py-2 text-[10px] font-semibold uppercase tracking-wider transition-colors',
                    'border-r border-slate-200 last:border-r-0',
                    activeTab === tab.id
                        ? 'bg-slate-100 text-slate-900'
                        : 'text-slate-600 hover:text-slate-950 hover:bg-slate-100',
                ].join(' ')}
```

PlantTab's selector buttons:

```ts
                    class={[
                        'px-2 py-0.5 text-[10px] rounded border',
                        selected === key
                            ? 'bg-slate-200 border-slate-500 text-slate-900'
                            : 'bg-slate-100 border-slate-300 text-slate-600 hover:text-slate-950',
                    ].join(' ')}
```

Every other class by the light table (DiagPanel's card and divider; the tabs' bars, labels, warnings `text-amber-800`, `text-rose-700`, fills `bg-sky-600` / `bg-emerald-600` / `bg-rose-600`); numbers `font-mono tabular-nums`, labels `font-sans`.

- [ ] **Step 4: Run it to see it pass; autofixer; look**

Run: `npx vitest run src/lib/sim/components/hud/lightHud.test.ts` → PASS (10).
Autofixer on the four files. Live (read-only): press D, look at Actuators, Sensors and Plant.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/hud/DiagPanel.svelte src/lib/sim/components/hud/tabs/ActuatorsTab.svelte src/lib/sim/components/hud/tabs/PlantTab.svelte src/lib/sim/components/hud/tabs/SensorsTab.svelte src/lib/sim/components/hud/lightHud.test.ts
git commit -m "light HUD: the diagnostics panel (Actuators, Sensors, Plant) light and high-contrast

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: The stats' low-contrast text

**Files:**
- Modify: `src/lib/components/MiniStat.svelte`, `src/lib/workspace/StatsPanel.svelte`
- Test: `src/lib/workspace/lightChrome.test.ts`

- [ ] **Step 1: Write the failing test**

Create `src/lib/workspace/lightChrome.test.ts`:

```ts
import { describe, expect, it } from 'vitest';

// The workspace is already light; its text below 4.5:1 on white (grey-on-white labels) is darkened.
const sources = import.meta.glob(['./StatsPanel.svelte', '../components/MiniStat.svelte'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

describe('workspace contrast', () => {
    for (const [file, src] of Object.entries(sources)) {
        it(`${file}: no text lighter than slate-500 on white`, () => {
            expect(src.match(/(?<![\w-])text-slate-(?:100|200|300|400)(?![\w-])/g) ?? []).toEqual([]);
        });
    }
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/workspace/lightChrome.test.ts` → FAIL (MiniStat's label `text-slate-400`, StatsPanel's caption `text-slate-400`).

- [ ] **Step 3: Convert**

`MiniStat.svelte`: the label's `text-slate-400` → `text-slate-600`. `StatsPanel.svelte`: the "ATTITUDE VISUALIZER" caption's `text-slate-400` → `text-slate-600`.

- [ ] **Step 4: Run it to see it pass**

Run: `npx vitest run src/lib/workspace/lightChrome.test.ts` → PASS (2). Autofixer on StatsPanel.svelte (MiniStat is legacy mode: its `export let` report is expected).

- [ ] **Step 5: Commit**

```bash
git add src/lib/components/MiniStat.svelte src/lib/workspace/StatsPanel.svelte src/lib/workspace/lightChrome.test.ts
git commit -m "stats: the cards' labels and the attitude visualizer's caption darkened to read in sunlight (slate-400 on white was 2.6:1)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 10: Live check and docs

**Files:**
- Create (scratchpad, not committed): `steps-contrast.cjs`
- Modify: `README.md`, `docs/superpowers/specs/2026-09-29-dock-workspace-design.md` (R1 note)

- [ ] **Step 1: The contrast check**

Create the scratchpad file `steps-contrast.cjs`:

```js
// Every HUD text's contrast against its card, the card composited over white and over black (the
// scene behind a translucent card can be either). Read-only; opens D, V and H panels and closes them.
module.exports = async (page, shot) => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const measure = () => page.evaluate(() => {
    const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
    const lum = ([r, g, b]) => { const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
    const over = (fg, a, bg) => fg.map((c, i) => c * a + bg[i] * (1 - a));
    const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
    const bgOf = (el, base) => { const chain = []; for (let e = el; e; e = e.parentElement) chain.push(e); let c = base; for (const e of chain.reverse()) { const v = rgb(getComputedStyle(e).backgroundColor); if (v.length >= 3) c = over(v.slice(0, 3), v[3] ?? 1, c); } return c; };
    // The viewer's cards and chips (inside its root), and the help popover (portaled to the body).
    const roots = [...document.querySelectorAll('[data-slot="card"], .sv-dock__content button, [role="dialog"]')]
      .filter((r) => r.matches('[role="dialog"]') || r.closest('.relative.h-full.w-full.overflow-hidden'));
    let worst = { ratio: 99 };
    for (const root of roots) for (const el of root.querySelectorAll('*')) {
      if (![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
      const s = getComputedStyle(el); if (s.visibility === 'hidden' || s.display === 'none' || +s.opacity < 0.5) continue;
      const fg = rgb(s.color).slice(0, 3);
      for (const base of [[255, 255, 255], [0, 0, 0]]) { const r = ratio(fg, bgOf(el, base)); if (r < worst.ratio) worst = { ratio: +r.toFixed(2), text: el.textContent.trim().slice(0, 30), color: s.color }; }
    }
    return worst;
  });
  await wait(2000); console.log('cards', JSON.stringify(await measure())); await shot('hud');
  await page.mouse.click(700, 500);
  for (const key of ['KeyD', 'KeyV', 'KeyH']) { await page.keyboard.press(key); await wait(600); console.log(key, JSON.stringify(await measure())); await shot(key); await page.keyboard.press(key); await wait(300); }
};
```

Run (from the scratchpad): `HEADFUL=1 BASE=http://localhost:5174 PAGE=/viewer WAIT=14000 node shoot.cjs contrast steps-contrast.cjs`
Expected: every line's `ratio` ≥ 4.5. Look at the four screenshots. A ratio below 4.5 names its text and colour: darken that class one step and re-run.

- [ ] **Step 2: The legend and the labels, live**

With the same harness on `PAGE=/`: the legends show numbers with the mouse off the plots; Configure Graphs' card picker lists readable labels. Read-only — close the editor without choosing.

- [ ] **Step 3: Docs**

README `## Dashboard`: after the sentence ending `…until shown.` add `Tick labels carry as many decimals as their spacing needs, the legend shows each series' latest value while the cursor is off the plot, and the editor names fields readably ("vn300 · pitch", the raw name on hover).` README `## ROS viewer`: after `…a sea change shows its front coming before the boat meets it.` add ` Its HUD is light and high-contrast for use in sunlight.`
Spec, `### Revised while planning (2026-09-29)`: add `- **The sidebar keeps its current look** (2026-09-30): the user restored the grey-label sidebar after trying a high-contrast one; the light theme covers the workspace chrome, the plots and the viewer's HUD.`

- [ ] **Step 4: The whole suite and the type check**

Run: `npx vitest run` → all pass. `npx svelte-check --tsconfig ./tsconfig.json --threshold error 2>&1 | tail -1` → 7 errors.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/superpowers/specs/2026-09-29-dock-workspace-design.md
git commit -m "docs: plot readability (tick decimals, latest values in the legend, readable field names) and the light HUD; the spec notes the sidebar keeps its look; live: every HUD text at least 4.5:1 over white and black

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
