# Viewer Pilot HUD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the controller setpoints back in the left sidebar with units and sane ranges, add armed keyboard + gamepad control of speed (cruise) and turn rate (spring-return), rework the `/viewer` HUD (flight card actual→target, actuator strip, toolbar chips), and remove the white foam halo around the hull.

**Architecture:** Pure, vitest-tested cores (`setpointSpec`, throttled writer, `inputMapping`, `manualInput` core, `flight`) under `src/lib/vessel/`; thin Svelte 5 components consume them. Setpoints are the controller node's ROS parameters (SI, rad) written through `rosConnection.setParameters`, now optimistic + throttled. Browser device wiring (keyboard listeners, Gamepad API polling, rAF loop) lives in one module started by `/viewer`.

**Tech Stack:** SvelteKit + Svelte 5 (runes in new components), svelte stores, Tailwind 4, shadcn-svelte (bits-ui) components, Threlte/three TSL (Water), vitest (node env).

**Spec:** `docs/superpowers/specs/2026-09-24-viewer-pilot-hud-design.md`

## Global Constraints

- Setpoints on the wire are SI; pitch, roll, turn_rate in rad / rad/s. Display units: height m, pitch °, roll °, speed m/s, turn_rate °/s.
- Display ranges/steps: height −0.5…1.0 / 0.01; pitch −10…10 / 0.1; roll −20…20 / 0.5; speed 0…15 / 0.1; turn_rate −30…30 / 0.5; unknown keys ±10 / 0.01, unit `''`, ×1.
- Writes: at most one `setParameters` per 100 ms; one `getParameters` re-list 500 ms after the last send of a burst.
- Manual input: tap ±0.1 m/s; ramp 1.0 m/s per s at full axis; turn full scale 30 °/s; key turn axis rises 3 /s, falls 6 /s; key hold delay 300 ms; stick deadzone 0.12 radial.
- Keys (by `event.code`): ↑/W, ↓/S speed; ←/Q port, →/E starboard; Space stop; M arm toggle. Ignored while an INPUT/TEXTAREA/contenteditable has focus or with Ctrl/Meta/Alt. Existing F/G/D stay; H and `?` toggle help.
- Gamepad (standard mapping): left stick Y (up = faster) or RT−LT → speed axis; right stick X → turn; B (button 1) stop; Start (button 9) arm toggle on press edge.
- New Svelte components use runes; every new/changed `.svelte` file must pass the Svelte MCP `svelte-autofixer` with no issues (CLAUDE.md).
- `npm run check` must show no errors beyond the 7 pre-existing ones (6 in `src/lib/plugins/uplot-zoom.ts`, 1 in `src/lib/components/Ranger.svelte`).
- Tests: `npx vitest run` (node environment, `src/**/*.test.ts`). Baseline 43 passing.
- `rtk` is not installed on this machine: use plain `git` / `npm` / `npx`.
- Every commit message ends with:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb
  ```

## Review Focus

1. Window loses focus / tab hidden while a turn or speed key is held → the key counts as released (no stuck turn). Test in Task 4 (`clear`).
2. Arming before the controller has listed its `speed` setpoint → arming is refused and nothing is written (never sends speed 0). Test in Task 5.
3. Idle gamepad with stick drift inside the deadzone → no speed creep, no turn. Test in Task 4.
4. Arrow keys while editing a sidebar number input → not manual input. Test in Task 4 (`isTypingTarget`); wiring in Task 6.
5. Speed typed in the sidebar while armed → manual input continues from the typed value instead of snapping back on the next tick. Test in Task 5 (`syncSpeed`).
6. (bonus) Start held while the pad is (re)selected → no spurious arm toggle. Test in Task 4 (`reset`).

---

### Task 1: Setpoint display spec

**Files:**
- Create: `src/lib/vessel/setpointSpec.ts`
- Test: `src/lib/vessel/setpointSpec.test.ts`

**Interfaces:**
- Produces: `interface SetpointSpec { key; unit; min; max; step; scale }` (min/max/step in display units, `SI = display × scale`); `SETPOINT_SPECS`; `specOf(key): SetpointSpec`; `toDisplay(key, si): number`; `toSi(key, display): number`; `compareKeys(a, b): number`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/vessel/setpointSpec.test.ts
import { describe, expect, it } from 'vitest';
import { compareKeys, specOf, toDisplay, toSi } from './setpointSpec';

describe('setpointSpec', () => {
    it('shows angles in degrees and writes radians', () => {
        expect(toDisplay('pitch', Math.PI / 180)).toBeCloseTo(1);
        expect(toSi('turn_rate', 30)).toBeCloseTo((30 * Math.PI) / 180);
        expect(toDisplay('speed', 6)).toBe(6);
        expect(specOf('roll')).toMatchObject({ unit: '°', min: -20, max: 20, step: 0.5 });
    });

    it('falls back to raw ±10 for unknown keys', () => {
        expect(specOf('gain')).toEqual({ key: 'gain', unit: '', min: -10, max: 10, step: 0.01, scale: 1 });
        expect(toSi('gain', 3)).toBe(3);
    });

    it('orders known keys as the table, then unknown alphabetically', () => {
        expect(['zeta', 'speed', 'alpha', 'height', 'turn_rate'].sort(compareKeys))
            .toEqual(['height', 'speed', 'turn_rate', 'alpha', 'zeta']);
    });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/lib/vessel/setpointSpec.test.ts`
Expected: FAIL — cannot resolve `./setpointSpec`.

- [ ] **Step 3: Write the implementation**

```ts
// src/lib/vessel/setpointSpec.ts
// Viewer-side display spec for the controller's setpoints. The controller declares them as bare
// ROS double parameters (SI, angles in rad) with no descriptors, so the units, ranges and steps
// of the known keys live here; unknown keys fall back to raw ±10.

export interface SetpointSpec {
    key: string;
    /** Display unit. */
    unit: string;
    /** Range and step, display units. */
    min: number;
    max: number;
    step: number;
    /** SI = display × scale. */
    scale: number;
}

const DEG = Math.PI / 180;

export const SETPOINT_SPECS: readonly SetpointSpec[] = [
    { key: 'height',    unit: 'm',   min: -0.5, max: 1.0, step: 0.01, scale: 1 },
    { key: 'pitch',     unit: '°',   min: -10,  max: 10,  step: 0.1,  scale: DEG },
    { key: 'roll',      unit: '°',   min: -20,  max: 20,  step: 0.5,  scale: DEG },
    { key: 'speed',     unit: 'm/s', min: 0,    max: 15,  step: 0.1,  scale: 1 },
    { key: 'turn_rate', unit: '°/s', min: -30,  max: 30,  step: 0.5,  scale: DEG },
];

export function specOf(key: string): SetpointSpec {
    return SETPOINT_SPECS.find((s) => s.key === key)
        ?? { key, unit: '', min: -10, max: 10, step: 0.01, scale: 1 };
}

export const toDisplay = (key: string, si: number): number => si / specOf(key).scale;
export const toSi = (key: string, display: number): number => display * specOf(key).scale;

/** Table order for known keys, then unknown keys alphabetically. */
export function compareKeys(a: string, b: string): number {
    const rank = (k: string) => {
        const i = SETPOINT_SPECS.findIndex((s) => s.key === k);
        return i < 0 ? SETPOINT_SPECS.length : i;
    };
    return rank(a) - rank(b) || a.localeCompare(b);
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `npx vitest run src/lib/vessel/setpointSpec.test.ts`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/vessel/setpointSpec.ts src/lib/vessel/setpointSpec.test.ts
git commit -m "vessel: setpointSpec — display units/ranges for the controller setpoints (angles in °, SI on the wire), unknown keys ±10

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: Optimistic, throttled setpoint writes

**Files:**
- Modify: `src/lib/vessel/controllerParams.ts` (store becomes writable-backed; `setSetpoint` rewritten; new `createThrottledWriter`, `setpointsByKey`)
- Test: `src/lib/vessel/controllerParams.test.ts` (append)

**Interfaces:**
- Consumes: `rosConnection.setParameters(params: {name, value, type}[])`, `rosConnection.getParameters(names, id)`.
- Produces:
  - `createThrottledWriter(send: (params: {name: string; value: number}[]) => void, relist: () => void, period = 100, relistDelay = 500): { write(name: string, value: number): void; dispose(): void }`
  - `controllerSetpoints: Readable<Setpoint[]>` (unchanged shape)
  - `setpointsByKey: Readable<Map<string, Setpoint>>` (first controller node wins per key)
  - `setSetpoint(name: string, si: number): void` — updates the store immediately, sends through the throttled writer.
  - constants `WRITE_PERIOD_MS = 100`, `RELIST_AFTER_WRITE_MS = 500`.

- [ ] **Step 1: Write the failing test** (append to `controllerParams.test.ts`; add `createThrottledWriter` to the existing import line)

```ts
import { createThrottledWriter, relistWhileEmpty, setpointsOf } from './controllerParams';

describe('createThrottledWriter', () => {
    it('sends the first write at once and coalesces a burst to the latest value per name', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        w.write('a', 1);
        expect(send).toHaveBeenLastCalledWith([{ name: 'a', value: 1 }]);
        w.write('a', 2);
        w.write('b', 5);
        w.write('a', 3);
        expect(send).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(100);
        expect(send).toHaveBeenCalledTimes(2);
        expect(send).toHaveBeenLastCalledWith([{ name: 'a', value: 3 }, { name: 'b', value: 5 }]);
        vi.advanceTimersByTime(100);
        expect(send).toHaveBeenCalledTimes(2);          // nothing pending → nothing sent
        w.dispose();
        vi.useRealTimers();
    });

    it('re-lists once, relistDelay after the last send of a burst', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        for (let i = 0; i < 10; i++) {                  // sends at t = 0, 100, …, 900
            w.write('a', i);
            vi.advanceTimersByTime(100);
        }
        expect(send).toHaveBeenCalledTimes(10);
        vi.advanceTimersByTime(399);                    // t = 1399
        expect(relist).not.toHaveBeenCalled();
        vi.advanceTimersByTime(1);                      // t = 1400 = 900 + 500
        expect(relist).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(5000);
        expect(relist).toHaveBeenCalledTimes(1);
        vi.useRealTimers();
    });

    it('dispose drops pending writes and the re-list', () => {
        vi.useFakeTimers();
        const send = vi.fn();
        const relist = vi.fn();
        const w = createThrottledWriter(send, relist, 100, 500);
        w.write('a', 1);
        w.write('a', 2);
        w.dispose();
        vi.advanceTimersByTime(5000);
        expect(send).toHaveBeenCalledTimes(1);
        expect(relist).not.toHaveBeenCalled();
        vi.useRealTimers();
    });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/lib/vessel/controllerParams.test.ts`
Expected: FAIL — `createThrottledWriter is not a function`.

- [ ] **Step 3: Implement** — in `controllerParams.ts`:

Change the import line to `import { derived, writable } from 'svelte/store';` and add after `RELIST_PERIOD_MS`:

```ts
export const WRITE_PERIOD_MS = 100;
export const RELIST_AFTER_WRITE_MS = 500;
```

Add after `relistWhileEmpty`:

```ts
/** Coalesces setpoint writes: the first goes out at once, later ones at most every `period` ms
 *  carrying the latest value per name; `relist` fires once, `relistDelay` ms after the last send
 *  of a burst, to confirm what the controller holds. */
export function createThrottledWriter(
    send: (params: { name: string; value: number }[]) => void,
    relist: () => void,
    period = WRITE_PERIOD_MS,
    relistDelay = RELIST_AFTER_WRITE_MS,
) {
    const pending = new Map<string, number>();
    let sendTimer: ReturnType<typeof setTimeout> | null = null;
    let relistTimer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
        send([...pending].map(([name, value]) => ({ name, value })));
        pending.clear();
        if (relistTimer !== null) clearTimeout(relistTimer);
        relistTimer = setTimeout(() => {
            relistTimer = null;
            relist();
        }, relistDelay);
        sendTimer = setTimeout(() => {
            sendTimer = null;
            if (pending.size > 0) flush();
        }, period);
    };
    return {
        write(name: string, value: number) {
            pending.set(name, value);
            if (sendTimer === null) flush();
        },
        dispose() {
            if (sendTimer !== null) clearTimeout(sendTimer);
            if (relistTimer !== null) clearTimeout(relistTimer);
            sendTimer = relistTimer = null;
            pending.clear();
        },
    };
}
```

Replace `export const controllerSetpoints = readable<Setpoint[]>([], (set) => {` with
`const setpoints = writable<Setpoint[]>([], (set) => {` (body unchanged), and replace the old `setSetpoint` with:

```ts
export const controllerSetpoints = { subscribe: setpoints.subscribe };

/** Setpoints by key (first controller node wins), SI. */
export const setpointsByKey = derived(setpoints, (list) => {
    const out = new Map<string, Setpoint>();
    for (const s of list) if (!out.has(s.key)) out.set(s.key, s);
    return out;
});

const writer = createThrottledWriter(
    (params) => rosConnection.setParameters(params.map((p) => ({ ...p, type: 'float64' as const }))),
    () => rosConnection.getParameters([], REQUEST_ID),
);

/** Writes one setpoint (SI): shown at once, sent throttled, confirmed by a re-list after the burst. */
export function setSetpoint(name: string, value: number): void {
    setpoints.update((list) => list.map((s) => (s.name === name ? { ...s, value } : s)));
    writer.write(name, value);
}
```

Update the file's header comment: append "Writes are optimistic (the store shows them at once) and throttled to one setParameters per 100 ms, with a re-list 500 ms after a burst."

- [ ] **Step 4: Run tests**

Run: `npx vitest run src/lib/vessel/controllerParams.test.ts`
Expected: PASS (existing 2 describe blocks + 3 new tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/vessel/controllerParams.ts src/lib/vessel/controllerParams.test.ts
git commit -m "vessel: setpoint writes optimistic + throttled (≤1 setParameters/100 ms, re-list 500 ms after a burst), setpointsByKey

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Setpoints in the sidebar, Control tab removed

**Files:**
- Create: `src/lib/components/SetpointsCard.svelte`
- Modify: `src/lib/components/AppSidebar.svelte` (mount card, placeholder condition)
- Modify: `src/lib/sim/components/hud/DiagPanel.svelte` (drop Control tab)
- Delete: `src/lib/sim/components/hud/tabs/ControlTab.svelte`

**Interfaces:**
- Consumes: `controllerSetpoints`, `setSetpoint` (Task 2); `specOf`, `toDisplay`, `toSi`, `compareKeys` (Task 1); `ParameterControl` props `{label, name, unit, value, min, max, step, kind, onChange}`.

- [ ] **Step 1: Create `SetpointsCard.svelte`**

```svelte
<!--
  SetpointsCard — the controller's setpoints (live ROS parameters of the
  `fcs_<vessel>_controller` node, SI) in the sidebar, shown in the display
  units of `setpointSpec` (angles in degrees). Hidden until the controller
  lists them.
-->
<script lang="ts">
    import { controllerSetpoints, setSetpoint } from '$lib/vessel/controllerParams';
    import { compareKeys, specOf, toDisplay, toSi } from '$lib/vessel/setpointSpec';
    import {
        SidebarGroup, SidebarGroupLabel, SidebarGroupContent,
        SidebarMenu, SidebarMenuItem,
    } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';
    import ParameterControl from './ParameterControl.svelte';

    const rows = $derived([...$controllerSetpoints].sort((a, b) => compareKeys(a.key, b.key)));
</script>

{#if rows.length > 0}
    <SidebarGroup>
        <SidebarGroupLabel class="text-blue-600 font-bold text-xs uppercase tracking-wider">
            Setpoints
        </SidebarGroupLabel>
        <SidebarGroupContent class="px-2">
            <SidebarMenu>
                {#each rows as s (s.name)}
                    {@const spec = specOf(s.key)}
                    <SidebarMenuItem>
                        <ParameterControl
                            label={s.key}
                            name={s.name}
                            unit={spec.unit}
                            kind="float"
                            value={toDisplay(s.key, s.value)}
                            min={spec.min}
                            max={spec.max}
                            step={spec.step}
                            onChange={(v) => setSetpoint(s.name, toSi(s.key, v as number))}
                        />
                    </SidebarMenuItem>
                {/each}
            </SidebarMenu>
        </SidebarGroupContent>
    </SidebarGroup>
    <Separator class="bg-slate-100" />
{/if}
```

- [ ] **Step 2: Run svelte-autofixer on it** (Svelte MCP `svelte-autofixer`, desired Svelte version 5). Fix and re-run until no issues.

- [ ] **Step 3: Mount in `AppSidebar.svelte`**

Add imports:
```ts
    import SetpointsCard from './SetpointsCard.svelte';
    import { controllerSetpoints } from '$lib/vessel/controllerParams';
```
Directly above `<SimParamsCard />` in `<SidebarContent>` add:
```svelte
        <!-- Controller setpoints (fcs_<vessel>_controller ROS parameters). -->
        <SetpointsCard />
```
Change the placeholder branch `{:else if $simParams.descriptors.length === 0}` to
`{:else if $simParams.descriptors.length === 0 && $controllerSetpoints.length === 0}`.

- [ ] **Step 4: Drop the Control tab from `DiagPanel.svelte`**

Remove `import ControlTab from './tabs/ControlTab.svelte';`, change to:
```ts
    type TabId = 'actuators' | 'sensors' | 'plant';
    …
    const TABS: TabDef[] = [
        { id: 'actuators', label: 'Actuators' },
        { id: 'sensors',   label: 'Sensors'   },
        { id: 'plant',     label: 'Plant'     },
    ];

    let activeTab = $state<TabId>('actuators');
```
and the content block to:
```svelte
        {#if activeTab === 'actuators'}
            <ActuatorsTab />
        {:else if activeTab === 'sensors'}
            <SensorsTab />
        {:else if activeTab === 'plant'}
            <PlantTab />
        {/if}
```
In the header comment delete the `Control …` line and add: "Controller setpoints live in the left sidebar (SetpointsCard)."

Then: `git rm src/lib/sim/components/hud/tabs/ControlTab.svelte`

- [ ] **Step 5: Autofixer on `AppSidebar.svelte` and `DiagPanel.svelte`**; then `npm run check` — expect only the 7 pre-existing errors; `npx vitest run` — all pass.

- [ ] **Step 6: Commit**

```bash
git add -A src/lib/components/SetpointsCard.svelte src/lib/components/AppSidebar.svelte src/lib/sim/components/hud/DiagPanel.svelte src/lib/sim/components/hud/tabs/ControlTab.svelte
git commit -m "sidebar: controller setpoints back in the left panel (SetpointsCard, units + ranges from setpointSpec); drop the right-panel Control tab

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Input mapping (keyboard + gamepad → axes)

**Files:**
- Create: `src/lib/vessel/inputMapping.ts`
- Test: `src/lib/vessel/inputMapping.test.ts`

**Interfaces:**
- Produces:
  - `interface InputFrame { speedAxis: number; speedTap: -1 | 0 | 1; turnAnalog: number; turnKey: -1 | 0 | 1; stop: boolean; toggleArm: boolean }`
  - `EMPTY_FRAME: InputFrame`, `KEY_HOLD_DELAY_MS = 300`, `DEADZONE = 0.12`, `MANUAL_KEYS: Set<string>`
  - `createKeyboardAxes(): { keydown(code: string, now: number, repeat?: boolean): void; keyup(code: string): void; clear(): void; frame(now: number): InputFrame }`
  - `interface PadLike { axes: readonly number[]; buttons: readonly { pressed: boolean; value: number }[] }`
  - `deadzone(x: number, y: number, dz?: number): [number, number]`
  - `createGamepadAxes(): { reset(): void; frame(pad: PadLike): InputFrame }`
  - `mergeFrames(keyboard: InputFrame, pad: InputFrame): InputFrame`
  - `isTypingTarget(el: { tagName?: string; isContentEditable?: boolean } | null): boolean`

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/vessel/inputMapping.test.ts
import { describe, expect, it } from 'vitest';
import {
    createGamepadAxes, createKeyboardAxes, deadzone, EMPTY_FRAME, isTypingTarget,
    KEY_HOLD_DELAY_MS, mergeFrames, type PadLike,
} from './inputMapping';

function pad(axes: number[] = [0, 0, 0, 0], pressed: Record<number, number> = {}): PadLike {
    const buttons = Array.from({ length: 17 }, (_, i) => ({ pressed: (pressed[i] ?? 0) > 0.5, value: pressed[i] ?? 0 }));
    return { axes, buttons };
}

describe('createKeyboardAxes', () => {
    it('a speed key press is one tap, consumed by the frame; holding ramps after the hold delay', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowUp', 0);
        expect(kb.frame(16)).toMatchObject({ speedTap: 1, speedAxis: 0 });
        expect(kb.frame(32)).toMatchObject({ speedTap: 0, speedAxis: 0 });
        expect(kb.frame(KEY_HOLD_DELAY_MS)).toMatchObject({ speedTap: 0, speedAxis: 1 });
        kb.keyup('ArrowUp');
        expect(kb.frame(KEY_HOLD_DELAY_MS + 16).speedAxis).toBe(0);
        kb.keydown('KeyS', 1000);
        expect(kb.frame(1016).speedTap).toBe(-1);
    });

    it('ignores auto-repeat keydowns (no extra taps)', () => {
        const kb = createKeyboardAxes();
        kb.keydown('KeyW', 0);
        kb.frame(10);
        kb.keydown('KeyW', 40, true);
        kb.keydown('KeyW', 80);                          // still held → not a new press
        expect(kb.frame(90).speedTap).toBe(0);
    });

    it('turn keys are held axes; stop and arm are one-shot', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowRight', 0);
        expect(kb.frame(1).turnKey).toBe(1);
        kb.keydown('KeyQ', 2);
        expect(kb.frame(3).turnKey).toBe(0);             // both held cancel
        kb.keyup('ArrowRight');
        expect(kb.frame(4).turnKey).toBe(-1);
        kb.keydown('Space', 5);
        kb.keydown('KeyM', 5);
        expect(kb.frame(6)).toMatchObject({ stop: true, toggleArm: true });
        expect(kb.frame(7)).toMatchObject({ stop: false, toggleArm: false });
    });

    it('clear releases everything (window blur while a key is held)', () => {
        const kb = createKeyboardAxes();
        kb.keydown('ArrowLeft', 0);
        kb.keydown('ArrowUp', 0);
        kb.clear();
        expect(kb.frame(1000)).toEqual(EMPTY_FRAME);
    });
});

describe('gamepad', () => {
    it('deadzone zeroes drift and rescales to reach 1 at full tilt', () => {
        expect(deadzone(0.1, -0.05)).toEqual([0, 0]);
        expect(deadzone(1, 0)[0]).toBeCloseTo(1);
        expect(deadzone(0.56, 0)[0]).toBeCloseTo(0.5);
    });

    it('idle pad with drift reads nothing', () => {
        const g = createGamepadAxes();
        expect(g.frame(pad([0.05, -0.08, 0.11, 0.02], { 6: 0.05, 7: 0.1 }))).toEqual(EMPTY_FRAME);
    });

    it('left stick up / RT speeds up, right stick X turns, B stops', () => {
        const g = createGamepadAxes();
        expect(g.frame(pad([0, -1, 0, 0])).speedAxis).toBeCloseTo(1);
        expect(g.frame(pad([0, 0, 0, 0], { 7: 1 })).speedAxis).toBeCloseTo(1);
        expect(g.frame(pad([0, 0, 0, 0], { 6: 1 })).speedAxis).toBeCloseTo(-1);
        expect(g.frame(pad([0, 0, -1, 0])).turnAnalog).toBeCloseTo(-1);
        expect(g.frame(pad([0, 0, 0, 0], { 1: 1 })).stop).toBe(true);
    });

    it('Start toggles arm on the press edge only, and not if held when the pad is (re)selected', () => {
        const g = createGamepadAxes();
        g.reset();
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(false);   // held since selection
        expect(g.frame(pad()).toggleArm).toBe(false);
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(true);
        expect(g.frame(pad([0, 0, 0, 0], { 9: 1 })).toggleArm).toBe(false);
    });
});

describe('mergeFrames', () => {
    it('keyboard speed wins when non-zero; taps, turn keys and one-shots combine', () => {
        const kb = { ...EMPTY_FRAME, speedAxis: -1, speedTap: 1 as const, turnKey: 1 as const, toggleArm: true };
        const gp = { ...EMPTY_FRAME, speedAxis: 0.5, turnAnalog: -0.3, stop: true };
        expect(mergeFrames(kb, gp)).toEqual({
            speedAxis: -1, speedTap: 1, turnAnalog: -0.3, turnKey: 1, stop: true, toggleArm: true,
        });
        expect(mergeFrames(EMPTY_FRAME, gp).speedAxis).toBe(0.5);
    });
});

describe('isTypingTarget', () => {
    it('is true for inputs, textareas and contenteditable, false otherwise', () => {
        expect(isTypingTarget({ tagName: 'INPUT' })).toBe(true);
        expect(isTypingTarget({ tagName: 'TEXTAREA' })).toBe(true);
        expect(isTypingTarget({ tagName: 'DIV', isContentEditable: true })).toBe(true);
        expect(isTypingTarget({ tagName: 'CANVAS' })).toBe(false);
        expect(isTypingTarget(null)).toBe(false);
    });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/lib/vessel/inputMapping.test.ts`
Expected: FAIL — cannot resolve `./inputMapping`.

- [ ] **Step 3: Write the implementation**

```ts
// src/lib/vessel/inputMapping.ts
// Pure mapping from raw keyboard / gamepad state to the manual-input frame (see manualInput.ts).
// No DOM access, so vitest drives it with plain objects; manualInputDevices.ts feeds it events.

export interface InputFrame {
    /** Speed ramp, −1..1: a speed key held past the hold delay, left stick Y, RT − LT. */
    speedAxis: number;
    /** One-step speed nudge from a key press since the last frame. */
    speedTap: -1 | 0 | 1;
    /** Analog turn, −1 (port) .. 1 (starboard), right stick X; 0 when centred. */
    turnAnalog: number;
    /** Held turn keys: −1 port, +1 starboard, 0 none / both. */
    turnKey: -1 | 0 | 1;
    /** Speed to 0 (Space, B). */
    stop: boolean;
    /** Arm / disarm (M, Start press edge). */
    toggleArm: boolean;
}

export const EMPTY_FRAME: InputFrame = {
    speedAxis: 0, speedTap: 0, turnAnalog: 0, turnKey: 0, stop: false, toggleArm: false,
};

export const KEY_HOLD_DELAY_MS = 300;
export const DEADZONE = 0.12;

const SPEED_UP = ['ArrowUp', 'KeyW'];
const SPEED_DOWN = ['ArrowDown', 'KeyS'];
const TURN_PORT = ['ArrowLeft', 'KeyQ'];
const TURN_STARBOARD = ['ArrowRight', 'KeyE'];
export const MANUAL_KEYS = new Set([
    ...SPEED_UP, ...SPEED_DOWN, ...TURN_PORT, ...TURN_STARBOARD, 'Space', 'KeyM',
]);

const sign = (up: boolean, down: boolean): -1 | 0 | 1 => (up === down ? 0 : up ? 1 : -1);

/** Held-key tracker over `event.code`s; `frame(now)` reads the axes and consumes one-shots. */
export function createKeyboardAxes() {
    const held = new Map<string, number>();              // code → time pressed, ms
    let tap: -1 | 0 | 1 = 0;
    let stop = false;
    let toggleArm = false;
    return {
        keydown(code: string, now: number, repeat = false) {
            if (repeat || held.has(code)) return;
            held.set(code, now);
            if (SPEED_UP.includes(code)) tap = 1;
            else if (SPEED_DOWN.includes(code)) tap = -1;
            else if (code === 'Space') stop = true;
            else if (code === 'KeyM') toggleArm = true;
        },
        keyup(code: string) {
            held.delete(code);
        },
        clear() {
            held.clear();
            tap = 0;
            stop = false;
            toggleArm = false;
        },
        frame(now: number): InputFrame {
            const isHeld = (codes: string[]) => codes.some((c) => held.has(c));
            const heldLong = (codes: string[]) =>
                codes.some((c) => held.has(c) && now - held.get(c)! >= KEY_HOLD_DELAY_MS);
            const out: InputFrame = {
                speedAxis: sign(heldLong(SPEED_UP), heldLong(SPEED_DOWN)),
                speedTap: tap,
                turnAnalog: 0,
                turnKey: sign(isHeld(TURN_STARBOARD), isHeld(TURN_PORT)),
                stop,
                toggleArm,
            };
            tap = 0;
            stop = false;
            toggleArm = false;
            return out;
        },
    };
}

export interface PadLike {
    axes: readonly number[];
    buttons: readonly { pressed: boolean; value: number }[];
}

/** Radial deadzone, rescaled so the deadzone edge reads 0 and full tilt 1. */
export function deadzone(x: number, y: number, dz = DEADZONE): [number, number] {
    const r = Math.hypot(x, y);
    if (r <= dz) return [0, 0];
    const k = Math.min(1, (r - dz) / (1 - dz)) / r;
    return [x * k, y * k];
}

// Standard mapping: axes 0/1 left stick, 2/3 right stick (Y down positive);
// buttons 1 B, 6 LT, 7 RT, 9 Start.
export function createGamepadAxes() {
    let prevStart = true;                                // a Start held at selection is not a press
    return {
        reset() {
            prevStart = true;
        },
        frame(p: PadLike): InputFrame {
            const [, ly] = deadzone(p.axes[0] ?? 0, p.axes[1] ?? 0);
            const [rx] = deadzone(p.axes[2] ?? 0, p.axes[3] ?? 0);
            const rawTrigger = (p.buttons[7]?.value ?? 0) - (p.buttons[6]?.value ?? 0);
            const trigger = Math.abs(rawTrigger) > DEADZONE ? rawTrigger : 0;
            const start = p.buttons[9]?.pressed ?? false;
            const out: InputFrame = {
                speedAxis: Math.max(-1, Math.min(1, trigger - ly)) || 0,
                speedTap: 0,
                turnAnalog: rx || 0,
                turnKey: 0,
                stop: p.buttons[1]?.pressed ?? false,
                toggleArm: start && !prevStart,
            };
            prevStart = start;
            return out;
        },
    };
}

export function mergeFrames(keyboard: InputFrame, pad: InputFrame): InputFrame {
    return {
        speedAxis: keyboard.speedAxis !== 0 ? keyboard.speedAxis : pad.speedAxis,
        speedTap: keyboard.speedTap,
        turnAnalog: pad.turnAnalog,
        turnKey: keyboard.turnKey,
        stop: keyboard.stop || pad.stop,
        toggleArm: keyboard.toggleArm || pad.toggleArm,
    };
}

export function isTypingTarget(el: { tagName?: string; isContentEditable?: boolean } | null): boolean {
    if (!el) return false;
    return el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable === true;
}
```

(`|| 0` turns `-0` into `0` so `toEqual(EMPTY_FRAME)` holds.)

- [ ] **Step 4: Run test to verify it passes**

Run: `npx vitest run src/lib/vessel/inputMapping.test.ts`
Expected: PASS (all tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/vessel/inputMapping.ts src/lib/vessel/inputMapping.test.ts
git commit -m "vessel: inputMapping — keyboard (tap / hold-ramp / held turn, blur clear) and standard-gamepad (radial deadzone, RT−LT, Start edge) to manual-input frames

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Manual input core + store

**Files:**
- Create: `src/lib/vessel/manualInput.ts`
- Test: `src/lib/vessel/manualInput.test.ts`

**Interfaces:**
- Consumes: `InputFrame` (Task 4); `specOf`, `toSi` (Task 1); `setpointsByKey`, `setSetpoint` (Task 2); `rosConnection.subscribe` (state has `connected: boolean`).
- Produces:
  - `createManualInput(emit: (key: 'speed' | 'turn_rate', si: number) => void): { state(): ManualInputState; arm(currentSpeed: number | undefined): boolean; disarm(): void; syncSpeed(si: number): void; tick(dt: number, f: InputFrame): void }`
  - `interface ManualInputState { armed: boolean; speed: number; turnRate: number }` (SI)
  - `manualInput` store: `subscribe` (value `ManualInputView = ManualInputState & { source: string | null; refused: boolean }`), `arm(): void`, `disarm(): void`, `toggleArm(): void`, `tick(dt, frame): void`, `setSource(id: string | null): void`, `start(): () => void`.
  - constants `SPEED_STEP = 0.1`, `SPEED_RAMP = 1.0`, `TURN_KEY_RISE = 3`, `TURN_KEY_FALL = 6`.

- [ ] **Step 1: Write the failing test** (core only — the store is thin wiring verified in the browser)

```ts
// src/lib/vessel/manualInput.test.ts
import { describe, expect, it, vi } from 'vitest';
import { EMPTY_FRAME, type InputFrame } from './inputMapping';
import { createManualInput, SPEED_RAMP, SPEED_STEP } from './manualInput';

const DEG = Math.PI / 180;
const frame = (f: Partial<InputFrame>): InputFrame => ({ ...EMPTY_FRAME, ...f });

function setup() {
    const emit = vi.fn();
    return { emit, m: createManualInput(emit) };
}

describe('createManualInput', () => {
    it('does nothing while disarmed', () => {
        const { emit, m } = setup();
        m.tick(0.1, frame({ speedTap: 1, turnKey: 1 }));
        expect(emit).not.toHaveBeenCalled();
        expect(m.state().armed).toBe(false);
    });

    it('refuses to arm while the speed setpoint is unknown, and emits nothing', () => {
        const { emit, m } = setup();
        expect(m.arm(undefined)).toBe(false);
        m.tick(0.1, frame({ speedTap: 1 }));
        expect(emit).not.toHaveBeenCalled();
    });

    it('arms from the current speed; first tick zeroes turn_rate only', () => {
        const { emit, m } = setup();
        expect(m.arm(6)).toBe(true);
        m.tick(0.016, EMPTY_FRAME);
        expect(emit.mock.calls).toEqual([['turn_rate', 0]]);
    });

    it('taps step the speed, holds ramp it, releases hold it, clamped to 0..15 m/s', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.016, frame({ speedTap: 1 }));
        expect(emit).toHaveBeenLastCalledWith('speed', 6 + SPEED_STEP);
        m.tick(0.5, frame({ speedAxis: 1 }));
        expect(m.state().speed).toBeCloseTo(6 + SPEED_STEP + 0.5 * SPEED_RAMP);
        const calls = emit.mock.calls.length;
        m.tick(0.5, EMPTY_FRAME);
        expect(emit.mock.calls.length).toBe(calls);      // unchanged → nothing emitted
        m.tick(100, frame({ speedAxis: 1 }));
        expect(m.state().speed).toBe(15);
        m.tick(0.016, frame({ stop: true }));
        expect(emit).toHaveBeenLastCalledWith('speed', 0);
        m.tick(0.016, frame({ speedTap: -1 }));
        expect(m.state().speed).toBe(0);
    });

    it('turn keys ramp toward ±30 °/s and spring back to 0 on release; stick is proportional', () => {
        const { m } = setup();
        m.arm(6);
        m.tick(0.1, frame({ turnKey: 1 }));
        expect(m.state().turnRate).toBeCloseTo(0.3 * 30 * DEG);
        m.tick(1, frame({ turnKey: 1 }));
        expect(m.state().turnRate).toBeCloseTo(30 * DEG);
        m.tick(0.1, EMPTY_FRAME);
        expect(m.state().turnRate).toBeCloseTo(0.4 * 30 * DEG);
        m.tick(1, EMPTY_FRAME);
        expect(m.state().turnRate).toBe(0);
        m.tick(0.016, frame({ turnAnalog: -0.5 }));
        expect(m.state().turnRate).toBeCloseTo(-15 * DEG);
    });

    it('disarm zeroes turn_rate once and leaves speed alone', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.5, frame({ turnKey: 1 }));
        emit.mockClear();
        m.disarm();
        m.disarm();
        expect(emit.mock.calls).toEqual([['turn_rate', 0]]);
        m.tick(0.1, frame({ speedTap: 1 }));
        expect(emit.mock.calls.length).toBe(1);
    });

    it('follows a speed written elsewhere while armed, without emitting it back', () => {
        const { emit, m } = setup();
        m.arm(6);
        m.tick(0.016, EMPTY_FRAME);
        emit.mockClear();
        m.syncSpeed(8);
        expect(emit).not.toHaveBeenCalled();
        m.tick(0.016, frame({ speedTap: 1 }));
        expect(emit).toHaveBeenLastCalledWith('speed', 8.1);
    });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/lib/vessel/manualInput.test.ts`
Expected: FAIL — cannot resolve `./manualInput`.

- [ ] **Step 3: Write the implementation**

```ts
// src/lib/vessel/manualInput.ts
// Manual speed / turn-rate input. The core is pure: advanced once per animation frame with the
// merged InputFrame, it emits the controller's `speed` and `turn_rate` setpoints (SI) only while
// armed and only when they change — speed as cruise control (taps step, holds ramp, release
// holds), turn rate spring-returning to 0. The store wires it to the controller setpoints and
// disarms when ROS drops or the setpoints disappear; manualInputDevices.ts feeds it frames.

import { get, writable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { setpointsByKey, setSetpoint } from './controllerParams';
import type { InputFrame } from './inputMapping';
import { specOf, toSi } from './setpointSpec';

export const SPEED_STEP = 0.1;       // m/s per tap
export const SPEED_RAMP = 1.0;       // m/s per s at full axis
export const TURN_KEY_RISE = 3;      // turn-axis units per s toward ±1 while a turn key is held
export const TURN_KEY_FALL = 6;      // back toward 0 on release

export interface ManualInputState {
    armed: boolean;
    /** m/s */
    speed: number;
    /** rad/s */
    turnRate: number;
}

export type ManualSetpoint = 'speed' | 'turn_rate';

const round = (v: number) => Math.round(v * 1000) / 1000;

function approach(v: number, target: number, maxStep: number): number {
    return v < target ? Math.min(target, v + maxStep) : Math.max(target, v - maxStep);
}

export function createManualInput(emit: (key: ManualSetpoint, si: number) => void) {
    const speedSpec = specOf('speed');
    const speedMin = toSi('speed', speedSpec.min);
    const speedMax = toSi('speed', speedSpec.max);
    const turnMax = toSi('turn_rate', specOf('turn_rate').max);
    let armed = false;
    let speed = 0;
    let turnRate = 0;
    let keyTurn = 0;
    let sentSpeed: number | null = null;
    let sentTurn: number | null = null;

    return {
        state: (): ManualInputState => ({ armed, speed, turnRate }),

        /** Arms from the controller's current speed; refused (false) while it is unknown. */
        arm(currentSpeed: number | undefined): boolean {
            if (armed) return true;
            if (currentSpeed === undefined || !Number.isFinite(currentSpeed)) return false;
            armed = true;
            speed = currentSpeed;
            turnRate = 0;
            keyTurn = 0;
            sentSpeed = round(currentSpeed);
            sentTurn = null;                             // turn_rate 0 goes out on the first tick
            return true;
        },

        /** Zeroes turn_rate once; speed stays where it is. */
        disarm() {
            if (!armed) return;
            armed = false;
            turnRate = 0;
            keyTurn = 0;
            sentSpeed = sentTurn = null;
            emit('turn_rate', 0);
        },

        /** Follows a speed setpoint written elsewhere (the sidebar) while armed, without emitting. */
        syncSpeed(si: number) {
            if (!armed || round(si) === sentSpeed) return;
            speed = si;
            sentSpeed = round(si);
        },

        tick(dt: number, f: InputFrame) {
            if (!armed) return;
            speed = f.stop ? 0 : speed + f.speedTap * SPEED_STEP + f.speedAxis * SPEED_RAMP * dt;
            speed = Math.min(speedMax, Math.max(speedMin, speed));
            keyTurn = approach(keyTurn, f.turnKey, (f.turnKey !== 0 ? TURN_KEY_RISE : TURN_KEY_FALL) * dt);
            turnRate = (f.turnAnalog !== 0 ? f.turnAnalog : keyTurn) * turnMax;
            const s = round(speed);
            const t = round(turnRate);
            if (s !== sentSpeed) {
                sentSpeed = s;
                emit('speed', s);
            }
            if (t !== sentTurn) {
                sentTurn = t;
                emit('turn_rate', t);
            }
        },
    };
}

export interface ManualInputView extends ManualInputState {
    /** Active gamepad id, null when none (the keyboard is always available). */
    source: string | null;
    /** Last arm attempt was refused (no speed setpoint listed yet). */
    refused: boolean;
}

function createManualInputStore() {
    const view = writable<ManualInputView>({ armed: false, speed: 0, turnRate: 0, source: null, refused: false });
    const core = createManualInput((key, si) => {
        const s = get(setpointsByKey).get(key);
        if (s) setSetpoint(s.name, si);
    });
    const publish = (extra: Partial<ManualInputView> = {}) => {
        const next = { ...core.state(), ...extra };
        const cur = get(view);
        if (Object.entries(next).some(([k, v]) => cur[k as keyof ManualInputView] !== v)) {
            view.update((v) => ({ ...v, ...next }));
        }
    };
    const arm = () => {
        const ok = core.arm(get(setpointsByKey).get('speed')?.value);
        publish({ refused: !ok });
    };
    const disarm = () => {
        core.disarm();
        publish();
    };
    const toggleArm = () => (core.state().armed ? disarm() : arm());

    return {
        subscribe: view.subscribe,
        arm,
        disarm,
        toggleArm,
        tick(dt: number, f: InputFrame) {
            if (f.toggleArm) toggleArm();
            core.tick(dt, f);
            publish();
        },
        setSource(source: string | null) {
            publish({ source });
        },
        /** Auto-disarm on ROS loss / setpoints gone, speed follow; the returned stop also disarms. */
        start(): () => void {
            const offSetpoints = setpointsByKey.subscribe((map) => {
                const speed = map.get('speed');
                if (!speed) disarm();
                else core.syncSpeed(speed.value);
                publish();
            });
            const offRos = rosConnection.subscribe((state) => {
                if (!state.connected) disarm();
            });
            return () => {
                offSetpoints();
                offRos();
                disarm();
            };
        },
    };
}

export const manualInput = createManualInputStore();
```

- [ ] **Step 4: Run tests**

Run: `npx vitest run src/lib/vessel/manualInput.test.ts`
Expected: PASS (7 tests). Then `npx vitest run` — all pass.

- [ ] **Step 5: Commit**

```bash
git add src/lib/vessel/manualInput.ts src/lib/vessel/manualInput.test.ts
git commit -m "vessel: manualInput — armed cruise-control speed (tap 0.1 m/s, ramp 1 m/s/s) and spring-return turn rate (±30 °/s), emits only on change; store disarms on ROS / setpoint loss and follows sidebar speed

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Device wiring, sidebar Manual input card, /viewer mount

**Files:**
- Create: `src/lib/vessel/manualInputDevices.ts`
- Create: `src/lib/components/ManualInputCard.svelte`
- Modify: `src/lib/components/AppSidebar.svelte` (mount card on `/viewer`)
- Modify: `src/routes/viewer/+page.svelte` (start devices in `onMount`)

**Interfaces:**
- Consumes: `createKeyboardAxes`, `createGamepadAxes`, `mergeFrames`, `isTypingTarget`, `MANUAL_KEYS`, `EMPTY_FRAME` (Task 4); `manualInput` store (Task 5); `toDisplay` (Task 1).
- Produces: `startManualInputDevices(): () => void`.

- [ ] **Step 1: Create `manualInputDevices.ts`**

```ts
// src/lib/vessel/manualInputDevices.ts
// Browser wiring for manual input: keyboard listeners, the first gamepad (standard mapping
// preferred) polled once per animation frame, and the frame loop feeding `manualInput`.
// Started by /viewer; the returned function stops everything and disarms.

import { get } from 'svelte/store';
import {
    createGamepadAxes, createKeyboardAxes, EMPTY_FRAME, isTypingTarget, MANUAL_KEYS, mergeFrames,
} from './inputMapping';
import { manualInput } from './manualInput';

export function startManualInputDevices(): () => void {
    const keyboard = createKeyboardAxes();
    const gamepad = createGamepadAxes();
    const stopStore = manualInput.start();
    let padIndex: number | null = null;

    const pads = () => (navigator.getGamepads?.() ?? []).filter((p): p is Gamepad => !!p && p.connected);
    const pickPad = () => {
        const all = pads();
        const pad = all.find((p) => p.mapping === 'standard') ?? all[0] ?? null;
        padIndex = pad ? pad.index : null;
        gamepad.reset();
        manualInput.setSource(pad ? pad.id : null);
    };

    const onKeyDown = (e: KeyboardEvent) => {
        if (!MANUAL_KEYS.has(e.code) || e.ctrlKey || e.metaKey || e.altKey) return;
        if (isTypingTarget(e.target as HTMLElement | null)) return;
        keyboard.keydown(e.code, performance.now(), e.repeat);
        if (e.code === 'KeyM' || get(manualInput).armed) e.preventDefault();
    };
    const onKeyUp = (e: KeyboardEvent) => keyboard.keyup(e.code);
    const onBlur = () => keyboard.clear();
    const onVisibility = () => {
        if (document.hidden) keyboard.clear();
    };
    const onPadConnected = () => {
        if (padIndex === null) pickPad();
    };
    const onPadDisconnected = (e: GamepadEvent) => {
        if (e.gamepad.index !== padIndex) return;
        manualInput.disarm();
        pickPad();
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);
    window.addEventListener('blur', onBlur);
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('gamepadconnected', onPadConnected);
    window.addEventListener('gamepaddisconnected', onPadDisconnected);
    pickPad();

    let last = performance.now();
    let raf = requestAnimationFrame(function loop(now: number) {
        const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
        last = now;
        const pad = padIndex !== null ? navigator.getGamepads?.()[padIndex] ?? null : null;
        manualInput.tick(dt, mergeFrames(keyboard.frame(now), pad ? gamepad.frame(pad) : EMPTY_FRAME));
        raf = requestAnimationFrame(loop);
    });

    return () => {
        cancelAnimationFrame(raf);
        window.removeEventListener('keydown', onKeyDown);
        window.removeEventListener('keyup', onKeyUp);
        window.removeEventListener('blur', onBlur);
        document.removeEventListener('visibilitychange', onVisibility);
        window.removeEventListener('gamepadconnected', onPadConnected);
        window.removeEventListener('gamepaddisconnected', onPadDisconnected);
        manualInput.setSource(null);
        stopStore();
    };
}
```

- [ ] **Step 2: Create `ManualInputCard.svelte`**

```svelte
<!--
  ManualInputCard — sidebar group on /viewer: arm switch (also M / gamepad
  Start), input sources, live speed / turn targets while armed, and the
  key / button legend. State from the `manualInput` store.
-->
<script lang="ts">
    import { manualInput } from '$lib/vessel/manualInput';
    import { toDisplay } from '$lib/vessel/setpointSpec';
    import { Switch } from '$lib/components/ui/switch';
    import { SidebarGroup, SidebarGroupLabel, SidebarGroupContent } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';
    import { Gamepad2, Keyboard } from '@lucide/svelte';

    const KEYS: [string, string][] = [
        ['M', 'arm / disarm'],
        ['↑ ↓  W S', 'speed ± (hold = ramp)'],
        ['← →  Q E', 'turn (release = straight)'],
        ['Space', 'speed 0'],
    ];
    const PAD: [string, string][] = [
        ['Start', 'arm / disarm'],
        ['L-stick ↕  RT LT', 'speed ramp'],
        ['R-stick ↔', 'turn'],
        ['B', 'speed 0'],
    ];
</script>

<SidebarGroup>
    <SidebarGroupLabel class="text-blue-600 font-bold text-xs uppercase tracking-wider">
        Manual input
    </SidebarGroupLabel>
    <SidebarGroupContent class="px-2 space-y-2 text-xs">
        <div class="flex items-center justify-between rounded-md border px-2 py-1.5
                    {$manualInput.armed ? 'border-emerald-300 bg-emerald-50' : 'border-slate-200'}">
            <span class={$manualInput.armed ? 'font-semibold text-emerald-700' : 'text-slate-500'}>
                {$manualInput.armed ? 'ARMED' : 'Disarmed'}
            </span>
            <Switch
                aria-label="Arm manual input"
                bind:checked={() => $manualInput.armed, (v) => (v ? manualInput.arm() : manualInput.disarm())}
            />
        </div>
        {#if $manualInput.refused && !$manualInput.armed}
            <div class="text-amber-600">No speed setpoint yet — waiting for the controller.</div>
        {/if}
        {#if $manualInput.armed}
            <div class="grid grid-cols-2 gap-2 font-mono">
                <div><span class="text-slate-400">speed</span> {toDisplay('speed', $manualInput.speed).toFixed(1)} m/s</div>
                <div><span class="text-slate-400">turn</span> {toDisplay('turn_rate', $manualInput.turnRate).toFixed(1)} °/s</div>
            </div>
        {/if}
        <div class="space-y-1 text-slate-600">
            <div class="flex items-center gap-1.5"><Keyboard class="h-3.5 w-3.5 shrink-0" /> keyboard</div>
            <div class="flex items-center gap-1.5 {$manualInput.source ? '' : 'text-slate-400'}">
                <Gamepad2 class="h-3.5 w-3.5 shrink-0" />
                <span class="truncate" title={$manualInput.source ?? ''}>
                    {$manualInput.source ?? 'no gamepad — press a button on it'}
                </span>
            </div>
        </div>
        <dl class="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-[11px] text-slate-500">
            {#each KEYS as [k, what] (k)}
                <dt class="font-mono text-slate-700">{k}</dt><dd>{what}</dd>
            {/each}
        </dl>
        <dl class="grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5 text-[11px] text-slate-500">
            {#each PAD as [k, what] (k)}
                <dt class="font-mono text-slate-700">{k}</dt><dd>{what}</dd>
            {/each}
        </dl>
    </SidebarGroupContent>
</SidebarGroup>
<Separator class="bg-slate-100" />
```

- [ ] **Step 3: Autofixer on `ManualInputCard.svelte`** until clean. If the function binding on `Switch` is flagged or fails type-check, use `checked={$manualInput.armed}` + `onCheckedChange={(v) => (v ? manualInput.arm() : manualInput.disarm())}` instead and verify in the browser (Task 10) that a refused arm leaves the switch off.

- [ ] **Step 4: Mount in `AppSidebar.svelte`** — import `import ManualInputCard from './ManualInputCard.svelte';` and directly below `<SetpointsCard />` add:

```svelte
        {#if currentPath === '/viewer'}
            <ManualInputCard />
        {/if}
```

- [ ] **Step 5: Start devices in `/viewer`** — in `src/routes/viewer/+page.svelte` add `import { startManualInputDevices } from '$lib/vessel/manualInputDevices';` and in `onMount`, after `telemetry.connect(...)`: `const stopManualInput = startManualInputDevices();`; change the cleanup to:

```ts
        return () => {
            window.removeEventListener('keydown', onKey);
            stopManualInput();
        };
```

- [ ] **Step 6: Verify** — autofixer on `AppSidebar.svelte` and `+page.svelte`; `npm run check` (only 7 pre-existing errors); `npx vitest run` passes.

- [ ] **Step 7: Commit**

```bash
git add src/lib/vessel/manualInputDevices.ts src/lib/components/ManualInputCard.svelte src/lib/components/AppSidebar.svelte src/routes/viewer/+page.svelte
git commit -m "viewer: keyboard + gamepad manual input (rAF-polled Gamepad API, blur clears keys, pad disconnect disarms) and sidebar Manual input card (arm switch, sources, legend)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: Flight card (actual → target)

**Files:**
- Create: `src/lib/vessel/flight.ts`
- Test: `src/lib/vessel/flight.test.ts`
- Create: `src/lib/sim/components/hud/FlightCard.svelte`

**Interfaces:**
- Consumes: `setpointsByKey` (Task 2); `toDisplay` (Task 1); `vn300` (`omega` body FSD rad/s, `quaternion`, `velNed`); `quaternionToEuler` (degrees); `poseTracker`, `renderTiming`.
- Produces: `yawRate(omega: readonly number[], roll: number, pitch: number): number` (rad/s, rad in); `TOLERANCE: Record<string, number>` (display units); `offTarget(key: string, actual: number | undefined, target: number | undefined): boolean`; `FlightCard.svelte` (no props).

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/vessel/flight.test.ts
import { describe, expect, it } from 'vitest';
import { offTarget, yawRate } from './flight';

describe('yawRate', () => {
    it('is the body z rate when level, the body y rate at 90° roll, scaled by 1/cos θ', () => {
        expect(yawRate([0.1, 0.2, 0.3], 0, 0)).toBeCloseTo(0.3);
        expect(yawRate([0, 0.2, 0.3], Math.PI / 2, 0)).toBeCloseTo(0.2);
        expect(yawRate([0, 0, 0.3], 0, Math.PI / 3)).toBeCloseTo(0.6);
    });
});

describe('offTarget', () => {
    it('flags values beyond the per-key tolerance, never missing ones or unknown keys', () => {
        expect(offTarget('height', 0.2, 0.26)).toBe(true);
        expect(offTarget('height', 0.2, 0.24)).toBe(false);
        expect(offTarget('speed', 6, undefined)).toBe(false);
        expect(offTarget('speed', Number.NaN, 6)).toBe(false);
        expect(offTarget('gain', 0, 100)).toBe(false);
    });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `npx vitest run src/lib/vessel/flight.test.ts` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement `flight.ts`**

```ts
// src/lib/vessel/flight.ts
// Flight-card helpers: NED yaw rate from the VN-300's body rates, and when a measured value is
// far enough from its setpoint to highlight.

/** NED yaw rate ψ̇ (rad/s) from body FSD rates ω = [p, q, r] (rad/s) and roll φ / pitch θ (rad). */
export function yawRate(omega: readonly number[], roll: number, pitch: number): number {
    const q = omega[1] ?? 0;
    const r = omega[2] ?? 0;
    return (q * Math.sin(roll) + r * Math.cos(roll)) / Math.cos(pitch);
}

/** Highlight threshold per setpoint key, display units (m, °, m/s, °/s). */
export const TOLERANCE: Record<string, number> = {
    height: 0.05, pitch: 1, roll: 2, speed: 0.5, turn_rate: 3,
};

export function offTarget(key: string, actual: number | undefined, target: number | undefined): boolean {
    const tol = TOLERANCE[key];
    if (tol === undefined || actual === undefined || target === undefined) return false;
    if (!Number.isFinite(actual) || !Number.isFinite(target)) return false;
    return Math.abs(actual - target) > tol;
}
```

- [ ] **Step 4: Run test** — `npx vitest run src/lib/vessel/flight.test.ts` — Expected: PASS.

- [ ] **Step 5: Create `FlightCard.svelte`**

```svelte
<!--
  FlightCard — top-left HUD: h, θ, φ, |v|, ψ̇ as `actual → target`. Actuals
  from /tf (height) and /fcs/vn300 (attitude, speed, yaw rate); targets are
  the controller setpoints of the same key in display units. A row turns
  amber when it is off target beyond flight.ts TOLERANCE. Render timing in
  a dim footer.
-->
<script lang="ts">
    import { Card, CardContent } from '$lib/components/ui/card';
    import { poseTracker, renderTiming } from '$lib/sim/stores/poseTracker';
    import { vn300 } from '$lib/vessel/vn300';
    import { quaternionToEuler } from '$lib/types';
    import { setpointsByKey } from '$lib/vessel/controllerParams';
    import { specOf, toDisplay } from '$lib/vessel/setpointSpec';
    import { offTarget, yawRate } from '$lib/vessel/flight';

    const DEG = 180 / Math.PI;
    const ROWS = [
        { key: 'height',    label: 'h',  digits: 3 },
        { key: 'pitch',     label: 'θ',  digits: 1 },
        { key: 'roll',      label: 'φ',  digits: 1 },
        { key: 'speed',     label: 'v',  digits: 2 },
        { key: 'turn_rate', label: 'ψ̇', digits: 1 },
    ];

    const attitude = $derived($vn300 ? quaternionToEuler($vn300.quaternion) : null);   // NED, degrees
    const actual = $derived<Record<string, number | undefined>>({
        height: $poseTracker.buffer.at(-1)?.positionThree.y,
        pitch: attitude?.pitch,
        roll: attitude?.roll,
        speed: $vn300 ? Math.hypot(...$vn300.velNed) : undefined,
        turn_rate: $vn300 && attitude
            ? yawRate($vn300.omega, attitude.roll / DEG, attitude.pitch / DEG) * DEG
            : undefined,
    });

    function target(key: string): number | undefined {
        const s = $setpointsByKey.get(key);
        return s ? toDisplay(key, s.value) : undefined;
    }

    function fmt(v: number | undefined | null, digits: number): string {
        return v === undefined || v === null || !Number.isFinite(v) ? '—' : v.toFixed(digits);
    }
</script>

<Card class="bg-slate-900/80 backdrop-blur-sm text-slate-100 border-slate-700 font-mono">
    <CardContent class="p-3 text-xs min-w-[220px]">
        <div class="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">Flight</div>
        <div class="grid grid-cols-[1.5rem_auto_auto_auto] gap-x-2 gap-y-0.5 items-baseline">
            {#each ROWS as row (row.key)}
                {@const a = actual[row.key]}
                {@const t = target(row.key)}
                <span class="text-slate-400">{row.label}</span>
                <span class="text-right tabular-nums text-sm {offTarget(row.key, a, t) ? 'text-amber-300' : 'text-slate-50'}">
                    {fmt(a, row.digits)}
                </span>
                <span class="text-right tabular-nums text-slate-500">
                    {#if t !== undefined}→ {fmt(t, row.digits)}{/if}
                </span>
                <span class="text-slate-500 text-[10px]">{specOf(row.key).unit}</span>
            {/each}
        </div>
        <div class="mt-2 pt-1.5 border-t border-slate-700/70 text-[10px] text-slate-500 tabular-nums">
            {fmt($renderTiming.frameTimeMs, 1)} ms frame · Δ {fmt($renderTiming.offsetToLatestMs, 0)} ms · t {fmt($renderTiming.renderSimT, 1)} s
        </div>
    </CardContent>
</Card>
```

- [ ] **Step 6: Autofixer on `FlightCard.svelte`** until clean.

- [ ] **Step 7: Commit** (FlightCard is mounted in Task 8)

```bash
git add src/lib/vessel/flight.ts src/lib/vessel/flight.test.ts src/lib/sim/components/hud/FlightCard.svelte
git commit -m "viewer: FlightCard — h/θ/φ/|v|/ψ̇ as actual → setpoint, amber when off target; ψ̇ from VN-300 body rates

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: Actuator strip, toolbar chips, help popover, layout

**Files:**
- Create: `src/lib/sim/components/hud/ActuatorStrip.svelte`
- Create: `src/lib/sim/components/hud/ViewerToolbar.svelte`
- Modify: `src/lib/sim/stores/viewerOptions.ts` (`helpOpen`, `toggleHelp`, `diagPanelOpen` default false)
- Modify: `src/routes/viewer/+page.svelte` (layout, H/? key, select-none, header comment)
- Delete: `src/lib/sim/components/hud/TelemetryCard.svelte`, `ControlsCard.svelte`, `HelpCard.svelte`

**Interfaces:**
- Consumes: `servoTracker` (`positions: Map<string, rad>`), `actuatorCommands` (`angles: Map<string, rad>`, `shaftSpeeds: Map<string, rev/s>`), `viewerOptions` (`showArrows`, `overlaySignal`, `diagPanelOpen`, `toggleArrows`, `cycleOverlay`, `toggleDiagPanel`), `FlightCard` (Task 7).
- Produces: `viewerOptions.helpOpen: boolean`, `viewerOptions.toggleHelp(): void`.

- [ ] **Step 1: `viewerOptions.ts`** — add to `ViewerOptions`:
```ts
    /** Key / camera help popover under the toolbar. Toggle with H or ?. */
    helpOpen: boolean;
```
`INITIAL`: `diagPanelOpen: false, helpOpen: false,`. Add
```ts
    function toggleHelp() {
        update((s) => ({ ...s, helpOpen: !s.helpOpen }));
    }
```
and `toggleHelp` to the returned object. Update the `diagPanelOpen` doc comment to "Right-side diagnostics panel. Toggle with D; closed by default."

- [ ] **Step 2: Create `ActuatorStrip.svelte`**

```svelte
<!--
  ActuatorStrip — bottom-left HUD. One bar per control surface centred at 0
  (full scale ±20°): fill = measured position (/joint_states), amber tick =
  controller command (/fcs/actuator_commands). One bar per propeller, fill =
  commanded shaft speed, full scale = max seen (≥ 60 rev/s).
-->
<script lang="ts">
    import { Card, CardContent } from '$lib/components/ui/card';
    import { servoTracker } from '$lib/sim/stores/servoTracker';
    import { actuatorCommands } from '$lib/vessel/actuatorCommands';

    const SERVO_FULL_SCALE_DEG = 20;
    const PROP_MIN_FULL_SCALE = 60;
    const DEG = 180 / Math.PI;

    const servos = $derived(
        [...$servoTracker.positions].map(([name, rad]) => ({
            name,
            actual: rad * DEG,
            cmd: ($actuatorCommands?.angles.get(name) ?? Number.NaN) * DEG,
        })),
    );
    const props = $derived([...($actuatorCommands?.shaftSpeeds ?? new Map<string, number>())]);
    let maxSeen = PROP_MIN_FULL_SCALE;
    const propScale = $derived.by(() => {
        for (const [, v] of props) maxSeen = Math.max(maxSeen, Math.abs(v));
        return maxSeen;
    });

    /** −50..50 (% of bar width from the centre). */
    const pct = (v: number, full: number) => Math.max(-1, Math.min(1, v / full)) * 50;
    const fmt = (v: number, digits = 1) => (Number.isFinite(v) ? v.toFixed(digits) : '—');
</script>

{#if servos.length > 0 || props.length > 0}
    <Card class="bg-slate-900/80 backdrop-blur-sm text-slate-100 border-slate-700 font-mono">
        <CardContent class="p-3 text-[11px] w-[340px] space-y-1">
            <div class="text-[10px] uppercase tracking-wider text-slate-400 mb-1">Actuators</div>
            {#each servos as s (s.name)}
                {@const p = pct(s.actual, SERVO_FULL_SCALE_DEG)}
                <div class="grid grid-cols-[4.5rem_1fr_4rem] items-center gap-2">
                    <span class="text-slate-400 truncate" title={s.name}>{s.name}</span>
                    <div class="relative h-2 rounded-full bg-slate-700/60">
                        <div class="absolute inset-y-0 left-1/2 w-px bg-slate-500"></div>
                        <div
                            class="absolute inset-y-0 rounded-full bg-sky-400"
                            style="left: {50 + Math.min(0, p)}%; width: {Math.abs(p)}%"
                        ></div>
                        {#if Number.isFinite(s.cmd)}
                            <div
                                class="absolute -inset-y-0.5 w-0.5 -translate-x-1/2 bg-amber-300"
                                style="left: {50 + pct(s.cmd, SERVO_FULL_SCALE_DEG)}%"
                                title="cmd {fmt(s.cmd)}°"
                            ></div>
                        {/if}
                    </div>
                    <span class="text-right tabular-nums">{fmt(s.actual)}°</span>
                </div>
            {/each}
            {#each props as [name, speed], i (name)}
                <div class="grid grid-cols-[4.5rem_1fr_4rem] items-center gap-2 {i === 0 ? 'pt-1.5' : ''}">
                    <span class="text-slate-400 truncate" title={name}>{name}</span>
                    <div class="relative h-2 rounded-full bg-slate-700/60">
                        <div
                            class="absolute inset-y-0 left-0 rounded-full bg-emerald-400"
                            style="width: {Math.min(100, (Math.abs(speed) / propScale) * 100)}%"
                        ></div>
                    </div>
                    <span class="text-right tabular-nums">{fmt(speed, 0)} rev/s</span>
                </div>
            {/each}
        </CardContent>
    </Card>
{/if}
```

- [ ] **Step 3: Create `ViewerToolbar.svelte`**

```svelte
<!--
  ViewerToolbar — top-right chips mirroring the viewer toggles (F arrows,
  G overlay, D diagnostics panel, ? help); clickable, highlighted when on.
  The help popover lists camera, layer and manual-input keys.
-->
<script lang="ts">
    import { viewerOptions } from '$lib/sim/stores/viewerOptions';

    function chip(on: boolean): string {
        return [
            'px-2 py-1 rounded-md border font-mono text-[11px] backdrop-blur-sm transition-colors',
            on
                ? 'bg-sky-500/25 border-sky-400/60 text-sky-50'
                : 'bg-slate-900/70 border-slate-700 text-slate-400 hover:text-slate-100',
        ].join(' ');
    }

    const HELP: [string, [string, string][]][] = [
        ['Camera', [['drag', 'orbit'], ['wheel', 'zoom'], ['right-drag', 'pan']]],
        ['Layers', [['F', 'force arrows'], ['G', 'cycle panel overlay'], ['D', 'diagnostics panel']]],
        ['Manual input', [['M / Start', 'arm'], ['↑↓ W S', 'speed'], ['←→ Q E', 'turn'], ['Space / B', 'speed 0']]],
        ['', [['H / ?', 'this help']]],
    ];
</script>

<div class="flex flex-col items-end gap-2">
    <div class="flex gap-1.5">
        <button type="button" class={chip($viewerOptions.showArrows)} onclick={viewerOptions.toggleArrows} title="Force arrows (F)">
            <span class="text-slate-500">F</span> arrows
        </button>
        <button type="button" class={chip($viewerOptions.overlaySignal !== null)} onclick={viewerOptions.cycleOverlay} title="Cycle panel overlay (G)">
            <span class="text-slate-500">G</span>
            <span class="inline-block max-w-[14rem] truncate align-bottom">{$viewerOptions.overlaySignal ?? 'overlay'}</span>
        </button>
        <button type="button" class={chip($viewerOptions.diagPanelOpen)} onclick={viewerOptions.toggleDiagPanel} title="Diagnostics panel (D)">
            <span class="text-slate-500">D</span> diag
        </button>
        <button type="button" class={chip($viewerOptions.helpOpen)} onclick={viewerOptions.toggleHelp} title="Help (H)" aria-label="Help">
            ?
        </button>
    </div>
    {#if $viewerOptions.helpOpen}
        <div class="w-64 rounded-md border border-slate-700 bg-slate-900/90 p-3 font-mono text-[11px] text-slate-200 backdrop-blur-sm space-y-2">
            {#each HELP as [title, rows] (title)}
                <div>
                    {#if title}<div class="text-[10px] uppercase tracking-wider text-slate-400 mb-0.5">{title}</div>{/if}
                    {#each rows as [k, what] (k)}
                        <div class="flex justify-between gap-3"><span class="text-slate-400">{k}</span><span>{what}</span></div>
                    {/each}
                </div>
            {/each}
        </div>
    {/if}
</div>
```

- [ ] **Step 4: Rework `+page.svelte` layout**

Imports: remove `TelemetryCard`, `ControlsCard`, `HelpCard`; add
```ts
    import FlightCard from '$lib/sim/components/hud/FlightCard.svelte';
    import ActuatorStrip from '$lib/sim/components/hud/ActuatorStrip.svelte';
    import ViewerToolbar from '$lib/sim/components/hud/ViewerToolbar.svelte';
```
In `onKey`, after the `KeyD` branch add:
```ts
            } else if (e.code === 'KeyH' || e.key === '?') {
                viewerOptions.toggleHelp();
                e.preventDefault();
```
Root div class: add `select-none` → `class="relative h-screen w-full overflow-hidden select-none bg-gradient-to-b from-sky-200 to-slate-300"`.
Replace the HUD blocks (top-left, right-side, bottom-left, bottom-right) with:
```svelte
    <!-- Top-left: sidebar toggle + flight card -->
    <div class="absolute top-3 left-3 z-10 flex items-start gap-2">
        <SidebarTrigger class="bg-white/80 hover:bg-white shadow-sm border border-slate-200 backdrop-blur-sm h-8 w-8" />
        <FlightCard />
    </div>

    <!-- Top-right: layer / panel / help chips -->
    <div class="absolute top-3 right-3 z-20">
        <ViewerToolbar />
    </div>

    <!-- Right: diagnostics (Actuators / Sensors / Plant), D toggles -->
    {#if $viewerOptions.diagPanelOpen}
        <div class="absolute top-14 right-3 bottom-3 z-10 w-96 max-w-[40vw]">
            <DiagPanel />
        </div>
    {/if}

    <!-- Bottom-left: actuator bars -->
    <div class="absolute bottom-3 left-3 z-10">
        <ActuatorStrip />
    </div>
```
Replace the header comment's layout list with:
```
  Layout slots:
    top-left      SidebarTrigger + FlightCard (actual → setpoint)
    top-right     ViewerToolbar (F / G / D / ? chips + help popover)
    right-side    DiagPanel (Actuators / Sensors / Plant), D, closed by default
    bottom-left   ActuatorStrip (surface deflection vs cmd, shaft speeds)
    center        Connection / description-waiting overlays
  Setpoints and manual input (keyboard / gamepad) live in the left sidebar;
  startManualInputDevices() runs while this page is mounted.
```

Then: `git rm src/lib/sim/components/hud/TelemetryCard.svelte src/lib/sim/components/hud/ControlsCard.svelte src/lib/sim/components/hud/HelpCard.svelte`

- [ ] **Step 5: Verify** — autofixer on `ActuatorStrip.svelte`, `ViewerToolbar.svelte`, `+page.svelte` until clean; `grep -rn "TelemetryCard\|ControlsCard\|HelpCard" src` → no hits; `npm run check` (7 pre-existing only); `npx vitest run` passes.

- [ ] **Step 6: Commit**

```bash
git add -A src/lib/sim/components/hud src/lib/sim/stores/viewerOptions.ts src/routes/viewer/+page.svelte
git commit -m "viewer: pilot HUD layout — FlightCard top-left, ActuatorStrip bars bottom-left, toolbar chips + help popover (H/?) top-right, diag panel closed by default; HUD not text-selectable on orbit drag; delete TelemetryCard/ControlsCard/HelpCard

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: Foam halo fix

**Files:**
- Modify: `src/lib/sim/components/Water.svelte` (TSL import list ~line 49; `REFRACTION_TARGET_MAX_EDGE` ~line 67; foam block ~lines 431-441)

- [ ] **Step 1: Import `smoothstep`** — add `smoothstep,` to the `three/tsl` import list (alphabetical, after `sin,`).

- [ ] **Step 2: Raise the prepass resolution** — `const REFRACTION_TARGET_MAX_EDGE = 1280;` → `2048`.

- [ ] **Step 3: Mask foam to scene-behind-water** — replace

```ts
        // mix(edge_color, base, step(edge_scale, z_dif)) — when z_dif
        // is below edge_scale (close to shore) step returns 0 and we
        // pick edge_color; otherwise the depth-tinted base. Matches
        // Godot line 144 (renamed `color` → `base`).
        const depth_color_adj = mix(u_edge_color, base, step(u_edge_scale, z_dif));
```
with
```ts
        // Foam where the scene is just behind the water (0 ≤ z_dif <
        // edge_scale), soft over the last 40 %. Godot's bare
        // step(edge_scale, z_dif) also foams z_dif < 0 — pixels whose
        // (lower-res) prepass depth sample hit geometry IN FRONT of the
        // water, i.e. every hull silhouette texel — which drew a white
        // pixelated halo around the hull.
        const foam = step(float(0), z_dif)
            .mul(smoothstep(u_edge_scale.mul(0.6), u_edge_scale, z_dif).oneMinus());
        const depth_color_adj = mix(base, u_edge_color, foam);
```

- [ ] **Step 4: Autofixer on `Water.svelte`**, `npm run check` (7 pre-existing only).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/Water.svelte
git commit -m "water: foam only where the scene is behind the water (soft edge) — no white halo at hull silhouettes; refraction prepass up to 2048 px

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 10: README + end-to-end check in the browser

**Files:**
- Modify: `README.md` (ROS viewer section, lines 33-36)

- [ ] **Step 1: README** — replace the sentence starting `Keys: G cycles …` through `… D the diagnostics panel.` with:

```
Keys: G
cycles the per-panel / per-flap signal painted on the foil surfaces, F toggles the per-wing force
arrows, D the diagnostics panel, H (or ?) the help. The controller setpoints (height, pitch, roll,
speed, turn rate) are in the left sidebar; arm manual input there, with M or a gamepad's Start,
then ↑/↓ (W/S, left stick, RT/LT) step or ramp the speed, which holds on release, ←/→ (Q/E, right
stick) turn while held, Space / B set speed 0.
```

- [ ] **Step 2: Full checks** — `npx vitest run` (all pass; report count), `npm run check` (only the 7 pre-existing errors).

- [ ] **Step 3: Run the stack** — in background: `cd /home/denis/chGit/fcs-sandbox2 && pixi run -e ros ros-view vessel:=minipoc`; and `cd /home/denis/chGit/fcs-webgui && npm run dev`. If the sim cannot start, report that and do the UI-only checks against the "Waiting for sim connection…" state.

- [ ] **Step 4: Browser checks** (chrome-devtools MCP, `http://localhost:5173/viewer`):
  1. Screenshot: sidebar shows Setpoints with `[m]`, `[°]`, `[m/s]`, `[°/s]` labels and Manual input card; flight card shows `→ target`; actuator bars; toolbar chips; no diag panel.
  2. Zoom the camera to the hull (scroll) and screenshot: no white pixelated fringe at the silhouette; waterline foam soft.
  3. Press `ArrowUp` while disarmed → speed setpoint unchanged. Press `M` → card shows ARMED. Press `ArrowUp` → sidebar speed +0.1 within ~0.6 s (re-list). Hold `ArrowRight` ~1 s → flight card ψ̇ target → 30.0, release → back to 0.0. Press `Space` → speed 0. Press `M` → Disarmed.
  4. Drag on the canvas → no text highlighted.
  5. Click into the sidebar speed input, press ArrowUp → changes only the input, not manual input.
  6. `list_console_messages` — no new errors.

- [ ] **Step 5: Commit**

```bash
git add README.md
git commit -m "README: viewer pilot HUD — sidebar setpoints, manual input keys / gamepad, H help

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

Gamepad input cannot be exercised by the browser automation; tell the user to verify it with a pad.
