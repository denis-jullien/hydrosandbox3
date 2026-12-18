# Parameter Panel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every parameter in the sidebar — controller and wave nodes, CANopen objects, simulator parameters — is one touch control that writes only what the user meant, shows what the node confirmed, marks and reverts what changed since connecting, and can be found by filter.

**Architecture:** Each source becomes a `ParamSource` (rows + setter) through an adapter; `trackSource` wraps it with the node's reported values (one global map fed by every bridge `parameterValues` event), per-row write confirmation and references (the first value after connecting). One `ParamCard` renders any tracked source; one `ParamControl` renders a row, its − / + driven by a pure press controller (pointer events, hold repeat and acceleration). Pure logic lives in `src/lib/params/` and is unit-tested; the components stay thin.

**Tech Stack:** Svelte 5 (runes in new components; `AppSidebar.svelte` is legacy `$:` mode), svelte/store, Tailwind, vitest 4 (node env; happy-dom per file where the DOM is needed).

**Spec:** `docs/superpowers/specs/2026-09-29-parameter-panel-design.md`

## Global Constraints

- One control for every source: the generic node cards, the CANopen objects and the simulator's parameters.
- − / + are the control (touchscreen); the bar is a read-only indicator of the value in its range; typing a value stays possible.
- Edits apply immediately (throttled while holding), confirmed by the node's read-back.
- "Changed" means since connecting: a parameter's reference is its value when first read after the connection; revert per parameter and per card.
- Light, high contrast (slate-900 text on white, no grey-on-grey values); − / + at least 44 × 44 px.
- A bound only from the parameter: without a declared range no bar, no labels, no clamping.
- Live checks: no parameter written without the user's go-ahead.
- Run the Svelte autofixer (MCP `svelte-autofixer`) on every new or changed `.svelte` file until it reports no issues.
- Commits: on branch `beauty`, a single-line message, the trailers `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`; never stage `.gitignore`, `.mcp.json`, `.claude/`.

## Review Focus

- A reply the node sent before a write (its old value) arriving after the write must not flag the write — pinned in Task 2 (`onReport` keeps pending on the pre-write value) and Task 4.
- A throttled burst (1.1 then 1.2 sent 100 ms apart) where the node first reports 1.1 must stay pending, then confirm 1.2 — pinned in Task 2.
- A node that clamps a written value to its own range must show the node's value, flagged, never the refused one — pinned in Task 4.
- A reconnect while a write is pending must reset references and write states — pinned in Task 4.
- Float noise in a read-back (0.30000000000000004 for 0.3) must confirm, not flag — pinned in Task 2.

---

## File structure

- `src/lib/params/row.ts` — the `ParamRow` model, `parseUnit`.
- `src/lib/params/tracking.ts` — write-confirmation states and transitions (pure), `sameValue`.
- `src/lib/params/reported.ts` — `reportedParams`: every value the bridge reports, by name.
- `src/lib/params/references.ts` — first-seen references, `isChanged`.
- `src/lib/params/source.ts` — `ParamSource`, `TrackedRow`, `TrackedSource`, `trackSource`.
- `src/lib/params/index.ts` — `trackedSource(id, make)`: the app's tracked sources, one per id.
- `src/lib/params/adapters.ts` — node, simulator and CANopen sources.
- `src/lib/params/view.ts` — filter, groups, "more", the collapsed-groups store, the filter store.
- `src/lib/params/press.ts` — the − / + press controller.
- `src/lib/components/ParamControl.svelte`, `src/lib/components/ParamCard.svelte` — the UI.
- Modify: `src/lib/components/AppSidebar.svelte`, `src/lib/stores/telemetry.ts` (no invented CANopen limits), `src/lib/types.ts` (limits optional), `README.md`.
- Delete (Task 8): `src/lib/components/ParameterControl.svelte`, `src/lib/components/NodeParamsCard.svelte`, `src/lib/components/SimParamsCard.svelte`.
- Kept: `src/lib/components/paramControl.ts` (`hasRange`, `limit`, `stepFor`, `roundToStep`, `nudge` — committed in a5b30bf), used by `ParamControl`.

---

### Task 1: The row model

**Files:**
- Create: `src/lib/params/row.ts`
- Test: `src/lib/params/row.test.ts`, and add one case to `src/lib/components/paramControl.test.ts`

**Interfaces:**
- Produces: `type ParamKind = 'bool' | 'int' | 'float' | 'string'`, `type ParamValue = number | boolean | string`, `interface ParamRow { name: string; label: string; unit: string; group: string; kind: ParamKind; value: ParamValue; min?: number; max?: number; step?: number; readOnly: boolean; description: string }`, `parseUnit(label: string): { label: string; unit: string }`.

- [ ] **Step 1: Write the failing test**

`src/lib/params/row.test.ts`:
```ts
import { describe, expect, it } from 'vitest';
import { parseUnit } from './row';

// A trailing [unit] in a parameter's name is its unit (the controller's height[m], speed[m/s]).
describe('parseUnit', () => {
    it('splits a trailing [unit] off the label', () => {
        expect(parseUnit('height[m]')).toEqual({ label: 'height', unit: 'm' });
        expect(parseUnit('turn_rate[°/s]')).toEqual({ label: 'turn_rate', unit: '°/s' });
        expect(parseUnit('speed [m/s]')).toEqual({ label: 'speed', unit: 'm/s' });
    });
    it('leaves a label without one as it is', () => {
        expect(parseUnit('gamma')).toEqual({ label: 'gamma', unit: '' });
        expect(parseUnit('a[b]c')).toEqual({ label: 'a[b]c', unit: '' });
    });
});
```
Append to `src/lib/components/paramControl.test.ts`:
```ts
describe('a typed value for an integer parameter', () => {
    it('rounds to a whole number', () => {
        expect(roundToStep(2.7, 1, true)).toBe(3);
    });
});
```
(and add `roundToStep` to that file's import from `./paramControl`).

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/row.test.ts`
Expected: FAIL — `Cannot find module './row'`.

- [ ] **Step 3: Implement**

`src/lib/params/row.ts`:
```ts
// A parameter as the sidebar shows it, whatever its source (a ROS node, a CANopen object, the
// simulator): adapters (params/adapters) turn each source's model into rows.

export type ParamKind = 'bool' | 'int' | 'float' | 'string';
export type ParamValue = number | boolean | string;

export interface ParamRow {
    /** The name written back through the bridge (`/<node>.<key>`, `/fcs_canopen.obj_…`, the sim's). */
    name: string;
    label: string;
    /** '' when the name carries none. */
    unit: string;
    /** '' for none. */
    group: string;
    kind: ParamKind;
    /** The source's value (optimistic after a write: the tracked row shows the node's). */
    value: ParamValue;
    min?: number;
    max?: number;
    step?: number;
    readOnly: boolean;
    description: string;
}

/** A trailing `[unit]` in a label is its unit: `height[m]` → height, m. */
export function parseUnit(label: string): { label: string; unit: string } {
    const m = /^(.*?)\s*\[([^\]]+)\]\s*$/.exec(label);
    return m ? { label: m[1], unit: m[2] } : { label, unit: '' };
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/params/row.test.ts src/lib/components/paramControl.test.ts`
Expected: PASS (all).

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/row.ts src/lib/params/row.test.ts src/lib/components/paramControl.test.ts
git commit -m "params: the row model every source maps to, units from a trailing [unit] in the name" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: Write confirmation and the reported values

**Files:**
- Create: `src/lib/params/tracking.ts`, `src/lib/params/reported.ts`
- Test: `src/lib/params/tracking.test.ts`, `src/lib/params/reported.test.ts`

**Interfaces:**
- Consumes: `ParamValue` (Task 1).
- Produces: `type WriteStatus = 'idle' | 'pending' | 'confirmed' | 'flagged' | 'unconfirmed'`; `interface WriteState { status: WriteStatus; written?: ParamValue; before?: ParamValue; burst: ParamValue[]; at: number }`; `IDLE: WriteState`; `CONFIRM_TIMEOUT_MS = 2000`; `sameValue(a, b, step?): boolean`; `onWrite(s, value, before, now): WriteState`; `onReport(s, reported, step?): WriteState`; `onTick(s, now, timeout?): WriteState`; `reportedParams: Readable<ReadonlyMap<string, ParamValue>>`.

- [ ] **Step 1: Write the failing tests**

`src/lib/params/tracking.test.ts`:
```ts
import { describe, expect, it } from 'vitest';
import { CONFIRM_TIMEOUT_MS, IDLE, onReport, onTick, onWrite, sameValue } from './tracking';

// A written parameter is pending until the node reports it: confirmed when it reports the written
// value, flagged when another one, unconfirmed after CONFIRM_TIMEOUT_MS without either.
describe('write confirmation', () => {
    it('pending until the node reports the written value, then confirmed', () => {
        const p = onWrite(IDLE, 1.2, 1.0, 1000);
        expect(p).toMatchObject({ status: 'pending', written: 1.2, before: 1.0, at: 1000 });
        expect(onReport(p, 1.2).status).toBe('confirmed');
    });

    it('a reply sent before the write (the old value) keeps it pending', () => {
        const p = onWrite(IDLE, 1.2, 1.0, 0);
        expect(onReport(p, 1.0).status).toBe('pending');
    });

    it('another value flags it (the node clamped or refused it)', () => {
        expect(onReport(onWrite(IDLE, 5, 1, 0), 4).status).toBe('flagged');
    });

    it('a throttled burst awaits its last value: an earlier one reported keeps it pending', () => {
        let s = onWrite(IDLE, 1.1, 1.0, 0);
        s = onWrite(s, 1.2, 1.15, 50);
        expect(s).toMatchObject({ written: 1.2, before: 1.0, burst: [1.1] });
        expect(onReport(s, 1.1).status).toBe('pending');
        expect(onReport(s, 1.2).status).toBe('confirmed');
    });

    it('unconfirmed after CONFIRM_TIMEOUT_MS; a late report still settles it', () => {
        const p = onWrite(IDLE, 2, 1, 0);
        expect(onTick(p, CONFIRM_TIMEOUT_MS - 1).status).toBe('pending');
        const u = onTick(p, CONFIRM_TIMEOUT_MS);
        expect(u.status).toBe('unconfirmed');
        expect(onReport(u, 2).status).toBe('confirmed');
    });

    it('float noise in the read-back confirms; within half a step too', () => {
        expect(sameValue(0.3, 0.30000000000000004)).toBe(true);
        expect(onReport(onWrite(IDLE, 0.3, 0.2, 0), 0.30000000000000004).status).toBe('confirmed');
        expect(sameValue(1.0, 1.004, 0.01)).toBe(true);
        expect(sameValue(1.0, 1.02, 0.01)).toBe(false);
        expect(sameValue(true, true)).toBe(true);
        expect(sameValue('a', 'b')).toBe(false);
    });

    it('reports change nothing when no write is in flight', () => {
        expect(onReport(IDLE, 3)).toBe(IDLE);
        const c = onReport(onWrite(IDLE, 2, 1, 0), 2);
        expect(onReport(c, 9)).toBe(c);
    });
});
```
`src/lib/params/reported.test.ts`:
```ts
import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

const fake = vi.hoisted(() => ({
    listeners: new Set<(e: { id?: string; parameters: { name: string; value: unknown }[] }) => void>(),
    subs: new Set<(s: { connected: boolean }) => void>(),
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: {
        on: (_event: string, cb: (e: never) => void) => { fake.listeners.add(cb); return () => fake.listeners.delete(cb); },
        subscribe: (cb: (s: { connected: boolean }) => void) => { fake.subs.add(cb); cb({ connected: true }); return () => fake.subs.delete(cb); },
    },
}));
const { reportedParams } = await import('./reported');
const report = (parameters: { name: string; value: unknown }[], id?: string) => fake.listeners.forEach((cb) => cb({ id, parameters }));

// Every value the bridge reports (listings, subscribed updates, write replies), by name.
describe('reportedParams', () => {
    it('keeps the last reported value per name, from any reply; drops arrays and unknown types', () => {
        const seen: ReadonlyMap<string, unknown>[] = [];
        const off = reportedParams.subscribe((m) => seen.push(m));
        report([{ name: '/fcs_waves.height', value: 0.1 }, { name: '/n.arr', value: [1, 2] }], 'list');
        report([{ name: '/fcs_waves.height', value: 0.2 }, { name: '/fcs_canopen.obj_0x2000_1', value: true }]);
        const m = get(reportedParams);
        expect(m.get('/fcs_waves.height')).toBe(0.2);
        expect(m.get('/fcs_canopen.obj_0x2000_1')).toBe(true);
        expect(m.has('/n.arr')).toBe(false);
        const before = seen.length;
        report([{ name: '/fcs_waves.height', value: 0.2 }]);
        expect(seen.length).toBe(before);            // an unchanged value publishes nothing
        off();
    });

    it('forgets everything on a disconnect', () => {
        const off = reportedParams.subscribe(() => {});
        report([{ name: '/x.y', value: 1 }]);
        fake.subs.forEach((cb) => cb({ connected: false }));
        expect(get(reportedParams).size).toBe(0);
        off();
    });
});
```

- [ ] **Step 2: Run to verify they fail**

Run: `npx vitest run src/lib/params/tracking.test.ts src/lib/params/reported.test.ts`
Expected: FAIL — modules not found.

- [ ] **Step 3: Implement**

`src/lib/params/tracking.ts`:
```ts
// A written parameter's confirmation: pending until the node reports the written value
// (confirmed) or another one (flagged — clamped, refused); unconfirmed after CONFIRM_TIMEOUT_MS
// without either. A report of the value before the write, or of an earlier value of a throttled
// burst, is a reply sent before the last write reached the node: still pending.
import type { ParamValue } from './row';

export type WriteStatus = 'idle' | 'pending' | 'confirmed' | 'flagged' | 'unconfirmed';
export interface WriteState {
    status: WriteStatus;
    /** The value last written (the one awaited). */
    written?: ParamValue;
    /** The node's value before the burst. */
    before?: ParamValue;
    /** The burst's earlier written values. */
    burst: ParamValue[];
    /** When the last write went out (ms). */
    at: number;
}

export const IDLE: WriteState = { status: 'idle', burst: [], at: 0 };
export const CONFIRM_TIMEOUT_MS = 2000;

/** Equal values: numbers within half a step, or within float noise. */
export function sameValue(a: ParamValue | undefined, b: ParamValue | undefined, step = 0): boolean {
    if (typeof a === 'number' && typeof b === 'number') {
        return Math.abs(a - b) <= Math.max(step / 2, 1e-9 * Math.max(1, Math.abs(a), Math.abs(b)));
    }
    return a === b;
}

export function onWrite(s: WriteState, value: ParamValue, before: ParamValue | undefined, now: number): WriteState {
    if (s.status === 'pending') return { status: 'pending', written: value, before: s.before, burst: [...s.burst, s.written as ParamValue], at: now };
    return { status: 'pending', written: value, before, burst: [], at: now };
}

export function onReport(s: WriteState, reported: ParamValue, step = 0): WriteState {
    if (s.status !== 'pending' && s.status !== 'unconfirmed') return s;
    if (sameValue(reported, s.written, step)) return { ...s, status: 'confirmed' };
    if (sameValue(reported, s.before, step) || s.burst.some((v) => sameValue(reported, v, step))) return s;
    return { ...s, status: 'flagged' };
}

export function onTick(s: WriteState, now: number, timeout = CONFIRM_TIMEOUT_MS): WriteState {
    return s.status === 'pending' && now - s.at >= timeout ? { ...s, status: 'unconfirmed' } : s;
}
```
`src/lib/params/reported.ts`:
```ts
// Every parameter value the bridge reports — listing replies, subscribed updates, write replies —
// by name: the node's side of a write's confirmation (params/tracking), whatever the source.
import { readable, type Readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import type { ParamValue } from './row';

const isValue = (v: unknown): v is ParamValue => typeof v === 'number' || typeof v === 'boolean' || typeof v === 'string';

export const reportedParams: Readable<ReadonlyMap<string, ParamValue>> = readable<ReadonlyMap<string, ParamValue>>(new Map(), (set) => {
    let current = new Map<string, ParamValue>();
    const off = rosConnection.on('parameterValues', (event) => {
        let next: Map<string, ParamValue> | null = null;
        for (const p of event.parameters as { name: string; value: unknown }[]) {
            if (!isValue(p.value) || current.get(p.name) === p.value) continue;
            (next ??= new Map(current)).set(p.name, p.value);
        }
        if (next) set((current = next));
    });
    const offConnection = rosConnection.subscribe((s) => {
        if (!s.connected && current.size > 0) set((current = new Map()));
    });
    return () => {
        off();
        offConnection();
    };
});
```

- [ ] **Step 4: Run to verify they pass**

Run: `npx vitest run src/lib/params/tracking.test.ts src/lib/params/reported.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/tracking.ts src/lib/params/tracking.test.ts src/lib/params/reported.ts src/lib/params/reported.test.ts
git commit -m "params: write confirmation (pending until the node reports the written value, flagged on another, unconfirmed after 2 s; stale replies and a burst's earlier values keep it pending) and every value the bridge reports, by name" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: References since connecting

**Files:**
- Create: `src/lib/params/references.ts`
- Test: `src/lib/params/references.test.ts`

**Interfaces:**
- Consumes: `ParamValue` (Task 1), `sameValue` (Task 2).
- Produces: `createReferences(): { observe(name: string, value: ParamValue): void; get(name: string): ParamValue | undefined; reset(): void }`; `isChanged(value: ParamValue, reference: ParamValue | undefined, step?: number): boolean`.

- [ ] **Step 1: Write the failing test**

`src/lib/params/references.test.ts`:
```ts
import { describe, expect, it } from 'vitest';
import { createReferences, isChanged } from './references';

// "Changed" means since connecting: a parameter's reference is its first value after the connection.
describe('references', () => {
    it('the first observed value is kept; reset forgets them (a reconnection)', () => {
        const r = createReferences();
        r.observe('/n.a', 1);
        r.observe('/n.a', 2);
        expect(r.get('/n.a')).toBe(1);
        r.reset();
        expect(r.get('/n.a')).toBeUndefined();
        r.observe('/n.a', 3);
        expect(r.get('/n.a')).toBe(3);
    });

    it('changed when the value differs from its reference (by more than half a step)', () => {
        expect(isChanged(1.2, 1.0)).toBe(true);
        expect(isChanged(1.004, 1.0, 0.01)).toBe(false);
        expect(isChanged(true, true)).toBe(false);
        expect(isChanged(5, undefined)).toBe(false);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/references.test.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

`src/lib/params/references.ts`:
```ts
// "Changed since connecting": each parameter's first value after the connection is its reference.
import type { ParamValue } from './row';
import { sameValue } from './tracking';

export function createReferences() {
    const refs = new Map<string, ParamValue>();
    return {
        observe(name: string, value: ParamValue): void {
            if (!refs.has(name)) refs.set(name, value);
        },
        get: (name: string): ParamValue | undefined => refs.get(name),
        reset(): void {
            refs.clear();
        },
    };
}

/** The value differs from its reference (none: not changed). */
export const isChanged = (value: ParamValue, reference: ParamValue | undefined, step = 0): boolean =>
    reference !== undefined && !sameValue(value, reference, step);
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/params/references.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/references.ts src/lib/params/references.test.ts
git commit -m "params: references since connecting (each parameter's first value after the connection) and isChanged" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Tracked sources

**Files:**
- Create: `src/lib/params/source.ts`, `src/lib/params/index.ts`
- Test: `src/lib/params/source.test.ts`

**Interfaces:**
- Consumes: `ParamRow`, `ParamValue` (Task 1); `WriteState`, `IDLE`, `onWrite`, `onReport`, `onTick` (Task 2); `createReferences`, `isChanged` (Task 3); `reportedParams` (Task 2).
- Produces:
  - `interface ParamSource { id: string; title: string; rows: Readable<ParamRow[]>; set(name: string, value: ParamValue): void }`
  - `interface TrackedRow extends ParamRow { reference?: ParamValue; changed: boolean; write: WriteState; shown: ParamValue }`
  - `interface TrackedSource { id: string; title: string; rows: Readable<TrackedRow[]>; set(name: string, value: ParamValue): void; revert(name: string): void; revertAll(): void }`
  - `trackSource(source: ParamSource, deps: { reported: Readable<ReadonlyMap<string, ParamValue>>; connection: Readable<{ connected: boolean }>; now?: () => number; tickMs?: number }): TrackedSource`
  - `trackedSource(id: string, make: () => ParamSource): TrackedSource` (index.ts; the app's, one per id).

- [ ] **Step 1: Write the failing test**

`src/lib/params/source.test.ts`:
```ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';
import type { ParamRow, ParamValue } from './row';
import { trackSource, type ParamSource } from './source';
import { CONFIRM_TIMEOUT_MS } from './tracking';

const row = (name: string, value: ParamValue, extra: Partial<ParamRow> = {}): ParamRow => ({
    name, label: name, unit: '', group: '', kind: 'float', value, readOnly: false, description: '', ...extra,
});

function setup() {
    const rows = writable<ParamRow[]>([row('/n.a', 1.0, { step: 0.01 })]);
    const reported = writable<ReadonlyMap<string, ParamValue>>(new Map([['/n.a', 1.0]]));
    const connection = writable({ connected: true });
    const writes: [string, ParamValue][] = [];
    const source: ParamSource = {
        id: 'n', title: 'N', rows,
        set: (name, value) => {
            writes.push([name, value]);
            rows.update((list) => list.map((r) => (r.name === name ? { ...r, value } : r)));   // optimistic, as the sources
        },
    };
    const tracked = trackSource(source, { reported, connection, tickMs: 50 });
    const off = tracked.rows.subscribe(() => {});
    const at = (name: string) => get(tracked.rows).find((r) => r.name === name)!;
    return { rows, reported, connection, writes, tracked, off, at };
}

describe('a tracked parameter source', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it('pending shows the written value; the node reporting it confirms; changed since connecting, revert writes the reference', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.2);
        expect(t.at('/n.a')).toMatchObject({ shown: 1.2, write: { status: 'pending' }, reference: 1.0 });
        t.reported.set(new Map([['/n.a', 1.2]]));
        expect(t.at('/n.a')).toMatchObject({ shown: 1.2, write: { status: 'confirmed' }, changed: true });
        t.tracked.revert('/n.a');
        expect(t.writes.at(-1)).toEqual(['/n.a', 1.0]);
        t.off();
    });

    it('a node that clamps the value: flagged, the node\'s value shown (never the refused one)', () => {
        const t = setup();
        t.tracked.set('/n.a', 9);
        t.reported.set(new Map([['/n.a', 4]]));
        expect(t.at('/n.a')).toMatchObject({ shown: 4, write: { status: 'flagged' } });
        t.off();
    });

    it('a stale reply keeps it pending; no reply within CONFIRM_TIMEOUT_MS: unconfirmed', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.5);
        t.reported.set(new Map([['/n.a', 1.0], ['/other', 1]]));   // the old value again (a reply sent before the write)
        expect(t.at('/n.a').write.status).toBe('pending');
        vi.advanceTimersByTime(CONFIRM_TIMEOUT_MS + 100);
        expect(t.at('/n.a').write.status).toBe('unconfirmed');
        t.off();
    });

    it('a reconnection forgets the references and the write states', () => {
        const t = setup();
        t.tracked.set('/n.a', 1.5);
        t.connection.set({ connected: false });
        t.rows.set([]);
        t.reported.set(new Map());
        t.connection.set({ connected: true });
        t.rows.set([row('/n.a', 1.5, { step: 0.01 })]);
        expect(t.at('/n.a')).toMatchObject({ reference: 1.5, changed: false, write: { status: 'idle' } });
        t.off();
    });

    it('revert all reverts every changed, writable row', () => {
        const t = setup();
        t.rows.set([row('/n.a', 1.0, { step: 0.01 }), row('/n.b', 2.0), row('/n.c', 3.0, { readOnly: true })]);
        t.tracked.set('/n.a', 1.1);
        t.tracked.set('/n.b', 2.5);
        t.reported.set(new Map([['/n.a', 1.1], ['/n.b', 2.5], ['/n.c', 3.0]]));
        t.writes.length = 0;
        t.tracked.revertAll();
        expect(t.writes).toEqual([['/n.a', 1.0], ['/n.b', 2.0]]);
        t.off();
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/source.test.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

`src/lib/params/source.ts`:
```ts
// A parameter source (params/adapters) with the node's side added: each write's confirmation (params/
// tracking, from the values the bridge reports) and each parameter's reference since connecting
// (params/references). The control shows the written value while pending, else the node's last
// report, else the source's value — never an optimistic value the node refused.
import { get, readable, writable, type Readable } from 'svelte/store';
import type { ParamRow, ParamValue } from './row';
import { createReferences, isChanged } from './references';
import { IDLE, onReport, onTick, onWrite, type WriteState } from './tracking';

export interface ParamSource {
    id: string;
    title: string;
    rows: Readable<ParamRow[]>;
    set(name: string, value: ParamValue): void;
}

export interface TrackedRow extends ParamRow {
    /** The value first read after connecting; undefined before. */
    reference?: ParamValue;
    changed: boolean;
    write: WriteState;
    shown: ParamValue;
}

export interface TrackedSource {
    id: string;
    title: string;
    rows: Readable<TrackedRow[]>;
    set(name: string, value: ParamValue): void;
    revert(name: string): void;
    revertAll(): void;
}

export interface TrackDeps {
    reported: Readable<ReadonlyMap<string, ParamValue>>;
    connection: Readable<{ connected: boolean }>;
    now?: () => number;
    tickMs?: number;
}

export function trackSource(source: ParamSource, deps: TrackDeps): TrackedSource {
    const now = deps.now ?? (() => Date.now());
    const refs = createReferences();
    const writes = writable(new Map<string, WriteState>());
    let latestRows: ParamRow[] = [];
    let latestReported: ReadonlyMap<string, ParamValue> = new Map();
    let published: TrackedRow[] = [];
    const stepOf = (name: string) => latestRows.find((r) => r.name === name)?.step ?? 0;

    const rows = readable<TrackedRow[]>([], (set) => {
        let ticker: ReturnType<typeof setInterval> | null = null;
        const publish = () => {
            const w = get(writes);
            published = latestRows.map((r) => {
                refs.observe(r.name, r.value);
                const reference = refs.get(r.name);
                const write = w.get(r.name) ?? IDLE;
                const node = latestReported.get(r.name);
                const shown = write.status === 'pending' && write.written !== undefined ? write.written : node ?? r.value;
                return { ...r, reference, write, shown, changed: isChanged(shown, reference, r.step) };
            });
            set(published);
            const pending = [...w.values()].some((s) => s.status === 'pending');
            if (pending && ticker === null) {
                ticker = setInterval(() => writes.update((m) => new Map([...m].map(([k, s]) => [k, onTick(s, now())]))), deps.tickMs ?? 250);
            } else if (!pending && ticker !== null) {
                clearInterval(ticker);
                ticker = null;
            }
        };
        const offRows = source.rows.subscribe((r) => {
            latestRows = r;
            publish();
        });
        const offReported = deps.reported.subscribe((rep) => {
            latestReported = rep;
            writes.update((m) => new Map([...m].map(([k, s]) => {
                const v = rep.get(k);
                return [k, v === undefined ? s : onReport(s, v, stepOf(k))];
            })));
        });
        const offWrites = writes.subscribe(publish);
        const offConnection = deps.connection.subscribe((c) => {
            if (c.connected) return;
            refs.reset();
            writes.set(new Map());
        });
        return () => {
            offRows();
            offReported();
            offWrites();
            offConnection();
            if (ticker !== null) clearInterval(ticker);
        };
    });

    function set(name: string, value: ParamValue): void {
        const before = latestReported.get(name) ?? latestRows.find((r) => r.name === name)?.value;
        writes.update((m) => new Map(m).set(name, onWrite(m.get(name) ?? IDLE, value, before, now())));
        source.set(name, value);
    }
    function revert(name: string): void {
        const r = published.find((p) => p.name === name);
        if (r && r.reference !== undefined && !r.readOnly) set(name, r.reference);
    }
    return {
        id: source.id,
        title: source.title,
        rows,
        set,
        revert,
        revertAll: () => published.filter((r) => r.changed && !r.readOnly).forEach((r) => revert(r.name)),
    };
}
```
`src/lib/params/index.ts`:
```ts
// The app's tracked parameter sources, one per id (the sidebar asks for them on every render).
import { rosConnection } from '$lib/stores/ros-connection';
import { reportedParams } from './reported';
import { trackSource, type ParamSource, type TrackedSource } from './source';

const cache = new Map<string, TrackedSource>();

export function trackedSource(id: string, make: () => ParamSource): TrackedSource {
    let t = cache.get(id);
    if (!t) cache.set(id, (t = trackSource(make(), { reported: reportedParams, connection: rosConnection })));
    return t;
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/params/source.test.ts`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/source.ts src/lib/params/source.test.ts src/lib/params/index.ts
git commit -m "params: tracked sources — each write pending until confirmed by the node's report (flagged, unconfirmed), the node's value shown, references since connecting, revert and revert all, reset on a reconnection" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: The three sources

**Files:**
- Create: `src/lib/params/adapters.ts`
- Modify: `src/lib/types.ts:3-9` (limits optional), `src/lib/stores/telemetry.ts:205-236` (no invented ±1000)
- Test: `src/lib/params/adapters.test.ts`

**Interfaces:**
- Consumes: `ParamRow`, `parseUnit` (Task 1); `ParamSource` (Task 4); `NodeParam`, `paramGroups` (`$lib/vessel/nodeParams`); `SimParamsState` (`$lib/stores/sim-params`); `Configuration`, `ParameterValues` (`$lib/types`).
- Produces: `nodeRows(params: NodeParam[]): ParamRow[]`; `nodeSource(id: string, title: string, node: { params: Readable<NodeParam[]>; set(name: string, value: number | boolean | string): void }): ParamSource`; `simRows(state: SimParamsState): ParamRow[]`; `simSource(sim: Readable<SimParamsState> & { setValue(name: string, value: number | boolean): void }): ParamSource`; `canopenName(objId: string, subId: string): string`; `canopenRows(config: Configuration | null, params: ParameterValues): ParamRow[]`; `canopenSource(t: Readable<{ config: Configuration | null; params: ParameterValues }> & { setParameter(objectId: string, subIndex: string, value: number | boolean): void }): ParamSource`.

- [ ] **Step 1: Write the failing test**

`src/lib/params/adapters.test.ts`:
```ts
import { describe, expect, it } from 'vitest';
import { get, writable } from 'svelte/store';
import type { NodeParam } from '$lib/vessel/nodeParams';
import type { Configuration } from '$lib/types';
import { canopenName, canopenRows, canopenSource, nodeRows, simRows } from './adapters';

const np = (key: string, value: number | boolean | string, extra: Partial<NodeParam> = {}): NodeParam => ({
    name: `/fcs_sifly_controller.${key}`, key, kind: 'float', value, min: undefined, max: undefined, step: undefined, readOnly: false, description: '', ...extra,
});

describe('node rows', () => {
    it('grouped by dotted namespace, labelled by the last segment, the unit from a trailing [unit]', () => {
        const rows = nodeRows([np('height[m]', 0.3, { min: -0.5, max: 1 }), np('tuning.weight.height', 400, { description: 'w' })]);
        expect(rows.map((r) => [r.group, r.label, r.unit, r.value, r.min, r.max])).toEqual([
            ['', 'height', 'm', 0.3, -0.5, 1],
            ['tuning.weight', 'height', '', 400, undefined, undefined],
        ]);
        expect(rows[1]).toMatchObject({ name: '/fcs_sifly_controller.tuning.weight.height', description: 'w', kind: 'float' });
    });
});

describe('simulator rows', () => {
    it('from its descriptors, once a value is known', () => {
        const rows = simRows({
            descriptors: [{ name: 'k', label: 'Gain', unit: 'N', group: 'Setpoints', min: 0, max: 5 }, { name: 'z', label: 'Z', unit: '', group: 'G' }],
            values: { k: 2 },
        });
        expect(rows).toEqual([{ name: 'k', label: 'Gain', unit: 'N', group: 'Setpoints', kind: 'float', value: 2, min: 0, max: 5, step: undefined, readOnly: false, description: 'k' }]);
    });
});

describe('CANopen rows', () => {
    const config: Configuration = {
        '0x2000': { name: 'PID Pitch', subIndices: {
            '0': { name: 'NrOfObjects', dataTypeCode: 'UNSIGNED8' },
            '1': { name: 'Kp', dataTypeCode: 'REAL32', lowLimit: 0, highLimit: 10 },
            '2': { name: 'Enable', dataTypeCode: 'BOOLEAN' },
            '3': { name: 'Ti[s]', dataTypeCode: 'REAL32' },
        } },
    };
    it('an object is a group, a sub-index a row; limits only when declared; the unit from the name', () => {
        const rows = canopenRows(config, { '0x2000_1': 2.5, '0x2000_2': true, '0x2000_3': 400 });
        expect(rows.map((r) => [r.name, r.group, r.label, r.unit, r.kind, r.value, r.min, r.max])).toEqual([
            [canopenName('0x2000', '1'), 'PID Pitch', 'Kp', '', 'float', 2.5, 0, 10],
            [canopenName('0x2000', '2'), 'PID Pitch', 'Enable', '', 'bool', true, undefined, undefined],
            [canopenName('0x2000', '3'), 'PID Pitch', 'Ti', 's', 'float', 400, undefined, undefined],
        ]);
        expect(canopenName('0x2000', '1')).toBe('/fcs_canopen.obj_0x2000_1');
    });
    it('writes through telemetry.setParameter (object, sub-index)', () => {
        const calls: [string, string, number | boolean][] = [];
        const t = Object.assign(writable({ config, params: { '0x2000_1': 2.5 } }), { setParameter: (o: string, s: string, v: number | boolean) => calls.push([o, s, v]) });
        const src = canopenSource(t);
        expect(get(src.rows)).toHaveLength(1);
        src.set('/fcs_canopen.obj_0x2000_1', 3);
        expect(calls).toEqual([['0x2000', '1', 3]]);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/adapters.test.ts`
Expected: FAIL — module not found (and a type error on the limit-less sub-indices until Step 3's types change).

- [ ] **Step 3: Implement**

`src/lib/types.ts` — make the limits optional (no source invents them):
```ts
export interface SubIndex {
    name: string;
    dataTypeCode: "UNSIGNED8" | "UNSIGNED16" | "REAL32" | "BOOLEAN";
    /** The descriptor's range; undefined without one (none invented). */
    lowLimit?: number | boolean;
    highLimit?: number | boolean;
    rosType?: number; // ROS 2 param type: 1=BOOL, 2=INTEGER, 3=DOUBLE
}
```
`src/lib/stores/telemetry.ts` in `buildConfig` — replace the two defaults:
```ts
            let lowLimit: number | boolean | undefined;
            let highLimit: number | boolean | undefined;
```
(the rest of the block is unchanged: booleans set false / true; the ranges from `integer_range` / `floating_point_range` when present).

`src/lib/params/adapters.ts`:
```ts
// Each parameter source as rows (params/row) and a setter: the ROS nodes (vessel/nodeParams:
// controllers, waves), the simulator (stores/sim-params) and the CANopen objects (stores/telemetry).
import { derived, type Readable } from 'svelte/store';
import { paramGroups, type NodeParam } from '$lib/vessel/nodeParams';
import type { SimParamsState } from '$lib/stores/sim-params';
import type { Configuration, ParameterValues } from '$lib/types';
import { parseUnit, type ParamKind, type ParamRow } from './row';
import type { ParamSource } from './source';

export function nodeRows(params: NodeParam[]): ParamRow[] {
    return paramGroups(params).flatMap((g) => g.rows.map((r) => {
        const { label, unit } = parseUnit(r.label);
        return {
            name: r.name, label, unit, group: g.namespace, kind: r.kind, value: r.value,
            min: r.min, max: r.max, step: r.step, readOnly: r.readOnly, description: r.description,
        };
    }));
}

export function nodeSource(id: string, title: string, node: { params: Readable<NodeParam[]>; set(name: string, value: number | boolean | string): void }): ParamSource {
    return { id, title, rows: derived(node.params, nodeRows), set: (name, value) => node.set(name, value) };
}

export function simRows(state: SimParamsState): ParamRow[] {
    return state.descriptors.filter((d) => d.name in state.values).map((d) => ({
        name: d.name, label: d.label || d.name, unit: d.unit ?? '', group: d.group ?? '',
        kind: d.kind === 'bool' ? 'bool' : 'float', value: state.values[d.name],
        min: d.min, max: d.max, step: d.step, readOnly: false, description: d.name,
    }));
}

export function simSource(sim: Readable<SimParamsState> & { setValue(name: string, value: number | boolean): void }): ParamSource {
    return {
        id: 'sim', title: 'Simulator', rows: derived(sim, simRows),
        set: (name, value) => { if (typeof value !== 'string') sim.setValue(name, value); },
    };
}

const CANOPEN_KIND: Record<string, ParamKind> = { BOOLEAN: 'bool', UNSIGNED8: 'int', UNSIGNED16: 'int', REAL32: 'float' };
const CANOPEN_NAME = /^\/fcs_canopen\.obj_(0x[0-9A-Fa-f]+)_(\d+)$/;
const num = (v: unknown): number | undefined => (typeof v === 'number' ? v : undefined);

export const canopenName = (objId: string, subId: string): string => `/fcs_canopen.obj_${objId}_${subId}`;

export function canopenRows(config: Configuration | null, params: ParameterValues): ParamRow[] {
    if (!config) return [];
    const rows: ParamRow[] = [];
    for (const objId of Object.keys(config).sort()) {
        const obj = config[objId];
        for (const subId of Object.keys(obj.subIndices)) {
            const sub = obj.subIndices[subId];
            if (sub.name === 'NrOfObjects') continue;
            // Values at `${objId}_${subId}`, or positional under `${objId}` (legacy).
            const direct = params[`${objId}_${subId}`];
            const legacy = params[objId];
            const raw = direct !== undefined && !Array.isArray(direct) ? direct : Array.isArray(legacy) ? legacy[parseInt(subId, 10) - 1] : undefined;
            if (raw === undefined) continue;
            const kind = CANOPEN_KIND[sub.dataTypeCode] ?? 'float';
            const { label, unit } = parseUnit(sub.name);
            rows.push({
                name: canopenName(objId, subId), label, unit, group: obj.name, kind,
                value: kind === 'bool' ? Boolean(raw) : Number(raw),
                min: kind === 'bool' ? undefined : num(sub.lowLimit), max: kind === 'bool' ? undefined : num(sub.highLimit),
                step: undefined, readOnly: false, description: `${objId}.${subId}`,
            });
        }
    }
    return rows;
}

export function canopenSource(t: Readable<{ config: Configuration | null; params: ParameterValues }> & { setParameter(objectId: string, subIndex: string, value: number | boolean): void }): ParamSource {
    return {
        id: 'canopen', title: 'CANopen', rows: derived(t, (s) => canopenRows(s.config, s.params)),
        set: (name, value) => {
            const m = CANOPEN_NAME.exec(name);
            if (m && typeof value !== 'string') t.setParameter(m[1], m[2], value);
        },
    };
}
```

- [ ] **Step 4: Run to verify it passes, the suite and the types**

Run: `npx vitest run src/lib/params/adapters.test.ts && npx vitest run 2>&1 | grep -E "Test Files|Tests " && npx svelte-check --threshold error --output machine 2>&1 | grep -E "ERROR|COMPLETED"`
Expected: PASS; the suite passes; the type check lists only the 7 known errors (`src/lib/plugins/uplot-zoom.ts`, `src/lib/components/Ranger.svelte:59`) — `AppSidebar.svelte`'s `Number(sub.lowLimit)` still type-checks (`Number(undefined)` is allowed) and is replaced in Task 8.

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/adapters.ts src/lib/params/adapters.test.ts src/lib/types.ts src/lib/stores/telemetry.ts
git commit -m "params: the ROS node, simulator and CANopen sources as rows; CANopen limits only from its descriptors (an invented ±1000 clamped writes)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Filter, groups, "more"

**Files:**
- Create: `src/lib/params/view.ts`
- Test: `src/lib/params/view.test.ts`

**Interfaces:**
- Consumes: `ParamRow` (Task 1).
- Produces: `matchesFilter(row: ParamRow, query: string): boolean`; `splitMore<R extends ParamRow>(rows: R[]): { main: R[]; more: R[] }`; `groupRows<R extends ParamRow>(rows: R[]): { group: string; rows: R[] }[]`; `paramFilter: Writable<string>`; `collapsedGroups: Readable<Set<string>> & { toggle(key: string): void }` (localStorage `fcs-param-groups`).

- [ ] **Step 1: Write the failing test**

`src/lib/params/view.test.ts`:
```ts
// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import type { ParamRow } from './row';
import { collapsedGroups, groupRows, matchesFilter, splitMore } from './view';

const row = (name: string, extra: Partial<ParamRow> = {}): ParamRow => ({
    name, label: name.split('.').pop()!, unit: '', group: '', kind: 'float', value: 1, readOnly: false, description: '', ...extra,
});

describe('finding parameters', () => {
    it('the filter matches the label, the name, the description or the group, ignoring case', () => {
        const r = row('/fcs_waves.height', { description: 'significant wave height', group: 'sea' });
        for (const q of ['HEIGHT', 'fcs_waves', 'significant', 'sea', '  ']) expect(matchesFilter(r, q)).toBe(true);
        expect(matchesFilter(r, 'speed')).toBe(false);
    });

    it('text and read-only rows go under "more"', () => {
        const rows = [row('a'), row('b', { kind: 'string' }), row('c', { readOnly: true }), row('d', { kind: 'bool' })];
        const { main, more } = splitMore(rows);
        expect(main.map((r) => r.name)).toEqual(['a', 'd']);
        expect(more.map((r) => r.name)).toEqual(['b', 'c']);
    });

    it('groups: the ungrouped first, then by name, rows in their order', () => {
        const g = groupRows([row('x', { group: 'tuning.weight' }), row('y'), row('z', { group: 'observer' }), row('w', { group: 'tuning.weight' })]);
        expect(g.map((e) => [e.group, e.rows.map((r) => r.name)])).toEqual([['', ['y']], ['observer', ['z']], ['tuning.weight', ['x', 'w']]]);
    });

    it('a collapsed group is remembered', () => {
        collapsedGroups.toggle('node:fcs_waves/transition');
        expect(get(collapsedGroups).has('node:fcs_waves/transition')).toBe(true);
        expect(JSON.parse(localStorage.getItem('fcs-param-groups')!)).toContain('node:fcs_waves/transition');
        collapsedGroups.toggle('node:fcs_waves/transition');
        expect(get(collapsedGroups).has('node:fcs_waves/transition')).toBe(false);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/view.test.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

`src/lib/params/view.ts`:
```ts
// Finding parameters: the sidebar's filter, the groups (collapsible, remembered) and each card's
// "more" (text and read-only rows).
import { writable } from 'svelte/store';
import type { ParamRow } from './row';

export function matchesFilter(row: ParamRow, query: string): boolean {
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return [row.label, row.name, row.description, row.group].some((s) => s.toLowerCase().includes(q));
}

/** Editable numbers and booleans, and the rest (text, read-only) for the card's "more". */
export function splitMore<R extends ParamRow>(rows: R[]): { main: R[]; more: R[] } {
    const main: R[] = [], more: R[] = [];
    for (const r of rows) (r.readOnly || r.kind === 'string' ? more : main).push(r);
    return { main, more };
}

/** The ungrouped first, then the groups by name; rows keep their order. */
export function groupRows<R extends ParamRow>(rows: R[]): { group: string; rows: R[] }[] {
    const groups = new Map<string, R[]>();
    for (const r of rows) {
        if (!groups.has(r.group)) groups.set(r.group, []);
        groups.get(r.group)!.push(r);
    }
    return [...groups].sort(([a], [b]) => (a === '' ? -1 : b === '' ? 1 : a.localeCompare(b))).map(([group, grouped]) => ({ group, rows: grouped }));
}

export const paramFilter = writable('');

const COLLAPSED_KEY = 'fcs-param-groups';
function loadCollapsed(): Set<string> {
    try {
        return new Set(JSON.parse(localStorage.getItem(COLLAPSED_KEY) ?? '[]') as string[]);
    } catch {
        return new Set();
    }
}

/** Collapsed groups by `${sourceId}/${group}`, remembered in the browser. */
export const collapsedGroups = (() => {
    const store = writable<Set<string>>(typeof localStorage === 'undefined' ? new Set() : loadCollapsed());
    return {
        subscribe: store.subscribe,
        toggle(key: string): void {
            store.update((set) => {
                const next = new Set(set);
                if (next.has(key)) next.delete(key);
                else next.add(key);
                try {
                    localStorage.setItem(COLLAPSED_KEY, JSON.stringify([...next]));
                } catch {
                    // storage unavailable: kept for the session
                }
                return next;
            });
        },
    };
})();
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/params/view.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/view.ts src/lib/params/view.test.ts
git commit -m "params: the sidebar filter, groups (collapsible, remembered) and each card's \"more\" for text and read-only rows" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: The press controller

**Files:**
- Create: `src/lib/params/press.ts`
- Test: `src/lib/params/press.test.ts`

**Interfaces:**
- Produces: `HOLD_DELAY_MS = 300`, `HOLD_PERIOD_MS = 80`, `ACCEL_AFTER_MS = 1500`, `ACCEL_FACTOR = 10`; `createPress(onStep: (direction: 1 | -1, multiplier: number) => void, now?: () => number): { down(direction: 1 | -1): void; up(): void }`.

- [ ] **Step 1: Write the failing test**

`src/lib/params/press.test.ts`:
```ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ACCEL_AFTER_MS, ACCEL_FACTOR, HOLD_DELAY_MS, HOLD_PERIOD_MS, createPress } from './press';

// − / + on a touchscreen: one tap is one step whatever the device (the component feeds it pointer
// events only: a tap's emulated mouse events stepped it twice), a hold repeats, then ×10.
describe('the press controller', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it('a tap is one step', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => steps.push(d * m), () => Date.now());
        p.down(1);
        p.up();
        vi.advanceTimersByTime(2000);
        expect(steps).toEqual([1]);
    });

    it('a second down while held is ignored (no double press)', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => steps.push(d * m), () => Date.now());
        p.down(1);
        p.down(1);
        p.up();
        expect(steps).toEqual([1]);
    });

    it('a hold repeats every HOLD_PERIOD_MS after HOLD_DELAY_MS, ×ACCEL_FACTOR after ACCEL_AFTER_MS', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => steps.push(d * m), () => Date.now());
        p.down(-1);
        vi.advanceTimersByTime(HOLD_DELAY_MS + 4 * HOLD_PERIOD_MS);
        expect(steps).toEqual([-1, -1, -1, -1, -1]);
        vi.advanceTimersByTime(ACCEL_AFTER_MS);
        expect(steps.at(-1)).toBe(-ACCEL_FACTOR);
        p.up();
        const n = steps.length;
        vi.advanceTimersByTime(1000);
        expect(steps.length).toBe(n);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/params/press.test.ts`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

`src/lib/params/press.ts`:
```ts
// − / + pressed on a touchscreen or with a mouse (the component feeds pointer events only): one
// step at once, then after HOLD_DELAY_MS one every HOLD_PERIOD_MS, ×ACCEL_FACTOR once held
// ACCEL_AFTER_MS; a second down while held is ignored.

export const HOLD_DELAY_MS = 300;
export const HOLD_PERIOD_MS = 80;
export const ACCEL_AFTER_MS = 1500;
export const ACCEL_FACTOR = 10;

export function createPress(onStep: (direction: 1 | -1, multiplier: number) => void, now: () => number = () => performance.now()) {
    let delay: ReturnType<typeof setTimeout> | null = null;
    let repeat: ReturnType<typeof setInterval> | null = null;
    let active = false;
    let started = 0;
    const up = (): void => {
        active = false;
        if (delay !== null) clearTimeout(delay);
        if (repeat !== null) clearInterval(repeat);
        delay = repeat = null;
    };
    return {
        down(direction: 1 | -1): void {
            if (active) return;
            active = true;
            started = now();
            onStep(direction, 1);
            delay = setTimeout(() => {
                repeat = setInterval(() => onStep(direction, now() - started >= ACCEL_AFTER_MS ? ACCEL_FACTOR : 1), HOLD_PERIOD_MS);
            }, HOLD_DELAY_MS);
        },
        up,
    };
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `npx vitest run src/lib/params/press.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/params/press.ts src/lib/params/press.test.ts
git commit -m "params: the − / + press controller — a tap one step, a hold repeating after 300 ms every 80 ms, ×10 after 1.5 s, a second down ignored" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: The control, the card, the sidebar

**Files:**
- Create: `src/lib/components/ParamControl.svelte`, `src/lib/components/ParamCard.svelte`
- Modify: `src/lib/components/AppSidebar.svelte`
- Delete: `src/lib/components/ParameterControl.svelte`, `src/lib/components/NodeParamsCard.svelte`, `src/lib/components/SimParamsCard.svelte`

**Interfaces:**
- Consumes: `TrackedRow`, `TrackedSource` (Task 4); `trackedSource` (Task 4, index.ts); `nodeSource`, `simSource`, `canopenSource` (Task 5); `collapsedGroups`, `groupRows`, `matchesFilter`, `paramFilter`, `splitMore` (Task 6); `createPress` (Task 7); `hasRange`, `limit`, `nudge`, `roundToStep`, `stepFor` (`$lib/components/paramControl`); `ParamValue` (Task 1).
- Produces: `<ParamControl row onSet onRevert />`, `<ParamCard source />`.

These are thin views over tested logic: the spec's component behaviours are pinned by the pure tests — a tap is one step, a hold repeats and accelerates (Task 7), no step past a range and a value outside any invented range kept (`paramControl.test.ts`, a5b30bf) — and by the live touch check (Task 9); their own checks are the autofixer and the type check.

- [ ] **Step 1: Write `ParamControl.svelte`**

```svelte
<!--
  ParamControl — one parameter, whatever its source (params/source TrackedRow). − / + are the
  control (pointer events only — one tap is one step on a touchscreen too; a hold repeats and
  accelerates: params/press), sized from the parameter's step, its range, else its reference; a typed
  value applies on enter / blur; the bar only shows the value in a declared range. Beside the label:
  its write's state (… sending, ✓ confirmed, ! the node holds another value, ? no reply) and, when it
  changed since connecting, "was …" with ↺. Light, high contrast, 44 px targets.
-->
<script lang="ts">
    import { onDestroy } from 'svelte';
    import type { TrackedRow } from '$lib/params/source';
    import type { ParamValue } from '$lib/params/row';
    import { hasRange, limit, nudge, roundToStep, stepFor } from '$lib/components/paramControl';
    import { createPress } from '$lib/params/press';
    import { Switch } from '$lib/components/ui/switch';

    let { row, onSet, onRevert }: { row: TrackedRow; onSet: (v: ParamValue) => void; onRevert: () => void } = $props();

    const isInt = $derived(row.kind === 'int');
    const num = $derived(typeof row.shown === 'number' ? row.shown : Number(row.shown) || 0);
    const baseStep = $derived(stepFor({
        min: row.min, max: row.max, step: row.step, integer: isInt,
        value: typeof row.reference === 'number' ? row.reference : num,
    }));
    const ranged = $derived(hasRange(row.min, row.max));
    const fmt = (v: ParamValue | undefined): string => (typeof v === 'number' ? String(parseFloat(v.toPrecision(6))) : String(v ?? ''));

    // A hold steps from its own last write, not from a value the node has yet to report.
    let current = 0;
    $effect(() => {
        current = num;
    });
    const press = createPress((direction, multiplier) => {
        current = nudge(current, direction, { min: row.min, max: row.max, step: baseStep * multiplier, integer: isInt });
        onSet(current);
    });
    onDestroy(press.up);

    function typed(e: Event): void {
        const raw = (e.currentTarget as HTMLInputElement).value;
        const n = isInt ? Math.round(parseFloat(raw)) : parseFloat(raw);
        if (Number.isFinite(n)) onSet(roundToStep(limit(n, row.min, row.max), baseStep, isInt));
    }

    const STATUS = {
        pending: { mark: '…', tone: 'text-slate-600', title: 'sending' },
        confirmed: { mark: '✓', tone: 'text-emerald-700', title: 'confirmed by the node' },
        flagged: { mark: '!', tone: 'text-red-700', title: 'the node holds another value' },
        unconfirmed: { mark: '?', tone: 'text-amber-700', title: 'no reply from the node' },
    } as const;
    const buttonClass = 'h-11 w-11 shrink-0 rounded-md border border-slate-400 bg-white text-xl font-semibold text-slate-900 select-none touch-none active:bg-slate-200 disabled:opacity-40';
</script>

<div class="py-1.5 {row.readOnly ? 'opacity-70' : ''}">
    <div class="flex min-h-7 items-center gap-2">
        <span class="flex-1 truncate text-sm font-medium text-slate-900" title={row.description || row.name}>
            {row.label}{#if row.unit}<span class="text-slate-600"> [{row.unit}]</span>{/if}
        </span>
        {#if row.write.status !== 'idle'}
            {@const s = STATUS[row.write.status]}
            <span class="text-sm font-bold {s.tone}" title={s.title}>{s.mark}</span>
        {/if}
        {#if row.changed}
            <span class="text-xs tabular-nums text-blue-800" title="its value when the viewer connected">was {fmt(row.reference)}</span>
            {#if !row.readOnly}
                <button type="button" class="h-8 w-8 rounded-md border border-slate-400 text-slate-900 active:bg-slate-200"
                    onclick={onRevert} aria-label="Revert {row.label}" title="Back to {fmt(row.reference)}">↺</button>
            {/if}
        {/if}
    </div>
    {#if row.write.status === 'flagged'}
        <div class="text-xs text-red-700">node: {fmt(row.shown)}</div>
    {:else if row.write.status === 'unconfirmed' && row.write.written !== undefined}
        {@const again = row.write.written}
        <button type="button" class="h-9 rounded-md border border-amber-600 px-2 text-xs font-medium text-amber-800 active:bg-amber-50"
            onclick={() => onSet(again)}>no reply — send {fmt(again)} again</button>
    {/if}
    {#if row.kind === 'bool'}
        <Switch class="origin-left scale-125" checked={row.shown === true} disabled={row.readOnly} onCheckedChange={(v) => onSet(v)} />
    {:else if row.kind === 'string'}
        <input class="h-11 w-full rounded-md border border-slate-400 bg-white px-2 font-mono text-sm text-slate-900"
            value={String(row.shown)} disabled={row.readOnly}
            onchange={(e) => onSet((e.currentTarget as HTMLInputElement).value)} />
    {:else}
        <div class="flex items-center gap-1.5">
            <button type="button" class={buttonClass} disabled={row.readOnly || (row.min !== undefined && num <= row.min)}
                onpointerdown={(e) => { e.preventDefault(); press.down(-1); }} onpointerup={press.up} onpointerleave={press.up} onpointercancel={press.up}
                aria-label="Decrease {row.label}">−</button>
            <input type="text" inputmode={isInt ? 'numeric' : 'decimal'} value={fmt(row.shown)} disabled={row.readOnly}
                class="h-11 min-w-0 flex-1 rounded-md border border-slate-400 bg-white text-center font-mono text-base tabular-nums text-slate-900"
                onchange={typed} onkeydown={(e) => { if (e.key === 'Enter') (e.currentTarget as HTMLInputElement).blur(); }} />
            <button type="button" class={buttonClass} disabled={row.readOnly || (row.max !== undefined && num >= row.max)}
                onpointerdown={(e) => { e.preventDefault(); press.down(1); }} onpointerup={press.up} onpointerleave={press.up} onpointercancel={press.up}
                aria-label="Increase {row.label}">+</button>
        </div>
        {#if ranged && row.min !== undefined && row.max !== undefined}
            <div class="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-200">
                <div class="h-full bg-blue-700" style="width: {Math.max(0, Math.min(100, ((num - row.min) / (row.max - row.min)) * 100))}%"></div>
            </div>
            <div class="flex justify-between font-mono text-[11px] text-slate-600">
                <span>{fmt(row.min)}</span><span>{fmt(row.max)}</span>
            </div>
        {/if}
    {/if}
</div>
```

- [ ] **Step 2: Write `ParamCard.svelte`**

```svelte
<!--
  ParamCard — one parameter source (params/source TrackedSource): its rows by group (collapsible,
  remembered; all open while filtering), text and read-only rows under "more", the sidebar filter
  applied, the changed count and "revert all" in the header. Hidden while nothing matches.
-->
<script lang="ts">
    import type { TrackedSource } from '$lib/params/source';
    import { collapsedGroups, groupRows, matchesFilter, paramFilter, splitMore } from '$lib/params/view';
    import ParamControl from './ParamControl.svelte';

    let { source }: { source: TrackedSource } = $props();
    const rows = $derived(source.rows);
    let moreOpen = $state(false);

    const filtering = $derived($paramFilter.trim() !== '');
    const visible = $derived($rows.filter((r) => matchesFilter(r, $paramFilter)));
    const split = $derived(splitMore(visible));
    const groups = $derived(groupRows(split.main));
    const changedCount = $derived($rows.filter((r) => r.changed && !r.readOnly).length);
</script>

{#if visible.length > 0}
    <section class="border-b border-slate-200 px-3 py-2">
        <header class="flex items-center gap-2 py-1">
            <h3 class="flex-1 text-sm font-bold uppercase tracking-wide text-slate-900">{source.title}</h3>
            {#if changedCount > 0}
                <span class="text-xs text-blue-800">{changedCount} changed</span>
                <button type="button" class="h-9 rounded-md border border-slate-400 px-2 text-xs font-medium text-slate-900 active:bg-slate-200"
                    onclick={source.revertAll}>revert all</button>
            {/if}
        </header>
        {#each groups as g (g.group)}
            {@const key = `${source.id}/${g.group}`}
            {@const collapsed = !filtering && $collapsedGroups.has(key)}
            {#if g.group}
                <button type="button" class="flex h-9 w-full items-center gap-1 text-left text-xs font-semibold uppercase tracking-wider text-slate-700"
                    aria-expanded={!collapsed} onclick={() => collapsedGroups.toggle(key)}>
                    <span class="w-4">{collapsed ? '▸' : '▾'}</span>{g.group}
                </button>
            {/if}
            {#if !collapsed}
                {#each g.rows as row (row.name)}
                    <ParamControl {row} onSet={(v) => source.set(row.name, v)} onRevert={() => source.revert(row.name)} />
                {/each}
            {/if}
        {/each}
        {#if split.more.length > 0}
            <button type="button" class="flex h-9 w-full items-center gap-1 text-left text-xs font-semibold text-slate-700"
                aria-expanded={moreOpen || filtering} onclick={() => (moreOpen = !moreOpen)}>
                <span class="w-4">{moreOpen || filtering ? '▾' : '▸'}</span>more ({split.more.length})
            </button>
            {#if moreOpen || filtering}
                {#each split.more as row (row.name)}
                    <ParamControl {row} onSet={(v) => source.set(row.name, v)} onRevert={() => source.revert(row.name)} />
                {/each}
            {/if}
        {/if}
    </section>
{/if}
```
If the autofixer rejects `$rows` on a `$derived` store, replace `const rows = $derived(source.rows);` with `const rows = source.rows;` (each card is keyed by its source, so the store never changes under a mounted card) and re-run the autofixer.

- [ ] **Step 3: Switch `AppSidebar.svelte` over**

In the `<script>`: remove the imports of `ParameterControl`, `SimParamsCard`, `NodeParamsCard` and the `objectIds` reactive line; add
```ts
    import ParamCard from './ParamCard.svelte';
    import { paramFilter } from '$lib/params/view';
    import { trackedSource } from '$lib/params';
    import { canopenSource, nodeSource, simSource } from '$lib/params/adapters';

    const waves = trackedSource('node:fcs_waves', () => nodeSource('node:fcs_waves', 'Waves', waveNode));
    const sim = trackedSource('sim', () => simSource(simParams));
    const canopen = trackedSource('canopen', () => canopenSource(telemetry));
    const controller = (node: string) =>
        trackedSource(`node:${node}`, () => nodeSource(`node:${node}`, node.replace(/^fcs_|_controller$/g, '') + ' controller', controllerParams(node)));
```
Replace everything inside `<SidebarContent class="bg-white">` … `</SidebarContent>` with:
```svelte
        <div class="px-3 pt-3">
            <input type="search" placeholder="Filter parameters" bind:value={$paramFilter}
                class="h-11 w-full rounded-md border border-slate-400 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-500" />
        </div>
        {#each $controllerNodes as node (node)}
            <ParamCard source={controller(node)} />
        {/each}
        <ParamCard source={waves} />
        {#if currentPath === '/viewer'}
            <ManualInputCard />
        {/if}
        <ParamCard source={sim} />
        <ParamCard source={canopen} />
        {#if !$telemetry.config && $simParams.descriptors.length === 0 && $controllerNodes.length === 0}
            <div class="p-4 text-center text-sm text-slate-600">Waiting for configuration...</div>
        {/if}
```
Then delete the three replaced components:
```bash
git rm src/lib/components/ParameterControl.svelte src/lib/components/NodeParamsCard.svelte src/lib/components/SimParamsCard.svelte
```

- [ ] **Step 4: Autofixer, type check, suite**

Run the Svelte MCP `svelte-autofixer` on `src/lib/components/ParamControl.svelte`, `src/lib/components/ParamCard.svelte` and `src/lib/components/AppSidebar.svelte` (desired version 5) until no issues (suggestions about pre-existing `$:` code in `AppSidebar.svelte` are out of scope). Then:
Run: `npx svelte-check --threshold error --output machine 2>&1 | grep -E "ERROR|COMPLETED" && npx vitest run 2>&1 | grep -E "Test Files|Tests "`
Expected: only the 7 known errors; the suite passes. `grep -rn "ParameterControl\|NodeParamsCard\|SimParamsCard" src` prints nothing.

- [ ] **Step 5: Commit**

```bash
git add src/lib/components/ParamControl.svelte src/lib/components/ParamCard.svelte src/lib/components/AppSidebar.svelte
git commit -m "sidebar: every parameter source (controllers, waves, simulator, CANopen) in one card and one touch control — − / + by pointer events, holds accelerating, the node's confirmation, changes since connecting with revert, a filter, collapsible groups, text and read-only under more; the three old cards removed" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: Live check and README

**Files:**
- Modify: `README.md` (the ROS viewer section's sidebar sentence)

- [ ] **Step 1: Look at it against the sim (read-only)**

With the ROS sim and bridge up (`ss -ltn | grep 8865`) and the dev server on 5174, capture the viewer headful (scratchpad `shoot.cjs`, `HEADFUL=1 BASE=http://localhost:5174 PAGE=/viewer`). Check in the screenshot: the controller and Waves cards; rows without a declared range show no bar; units in brackets; groups with ▾; the filter box. Type `height` in the filter through the page (`page.type('input[type=search]', 'height')`) and screenshot: only matching rows.

- [ ] **Step 2: One confirmed write and one revert, with the user's go-ahead**

Ask the user which parameter may be touched (e.g. `/fcs_waves.height`). With the go-ahead: emulate touch (`await page.emulate(puppeteer.KnownDevices['iPad Pro 11'])` or CDP `Emulation.setTouchEmulationEnabled`), `page.touchscreen.tap` its + once → exactly one step written, the row shows `…` then `✓`, "was …" and ↺; tap ↺ → the reference is written back and confirmed. Report the before / after values.

- [ ] **Step 3: README**

In `README.md`'s ROS viewer section, replace the sentence about the sidebar's setpoints and wave parameters with:
```
The left sidebar holds every parameter — each controller node's, the wave node's (`/fcs_waves`), the
simulator's and the CANopen objects' — as one touch control: − / + (a hold repeats and speeds up),
a typed value, a bar only for a declared range; each write shows the node's confirmation (✓, ! when
it holds another value, ? without a reply), a parameter changed since connecting shows "was …" and ↺
(each card: revert all); a filter at the top, groups collapse.
```

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "README: the sidebar's parameter controls (touch − / +, confirmation, changes since connecting, filter)" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>" -m "Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
