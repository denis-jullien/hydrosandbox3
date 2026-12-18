# Water Effects Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Physically tinted water with a seabed, a world-locked wake + foam grid, multi-direction detail normals and GPU strut spray, all scaled by an effects level (0 inspect … 1 realistic), without ever changing the water's displacement.

**Architecture:** The water's wave function moves to `src/lib/waves/surface.ts` (TSL, shared) with a CPU twin. New layers live in `src/lib/sim/effects/`: pure modules (levels, water types, grid maths, emitters, spray maths) unit-tested; GPU modules (optics uniforms, seabed, wake field, detail normals, spray) wired by one `WaterEffects.svelte` mounted with the Atmosphere sky. The water shader reads the layers through module-level uniforms / nodes in `effects/waterHooks.ts`.

**Tech Stack:** three 0.186.1 WebGPU / TSL (compute: `instancedArray`, `StorageTexture`, `textureStore`, `atomicAdd`, `uniformArray`; `SpriteNodeMaterial` with `sprite.count`), Threlte 8, Svelte 5 runes, vitest.

**Spec:** `docs/superpowers/specs/2026-09-26-water-effects-design.md`

## Global Constraints

- The water's displacement is never changed (`material.positionNode` in `Water.svelte` keeps evaluating exactly the same sum and fade).
- Atmosphere sky only; Classic keeps today's water (every water-shader change is behind `u_atmosphere`).
- Each layer independent: a layer whose build or update throws is dropped (console.error + card note), the water stays.
- No network dependency.
- Branch `beauty`: `test "$(git branch --show-current)" = beauty` before every commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- Commit trailer: `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`.
- Restart the dev server before every visual check (HMR duplicates module singletons); screenshots via `scratchpad/shoot.cjs` (`QS="?port=1"` to run without the sim, else with it).
- Water fragment sampled-texture budget: 16 without terrain reflection, `WATER_WITH_TERRAIN_REFLECTION` (webgpu.ts) with it; Task 5 adds one texture.

## Review Focus

1. Wave displacement exactness: after Task 1 the water surface must be pixel-identical (same nodes) — any refactor slip moves the waterline on the foils.
2. Toroidal grid seam: foam / wake must stay world-locked while the boat crosses cell and window boundaries (no sliding, no stale stripe at the leading edge).
3. Inspect (master 0): every effect off, water at its clearest — the foils must read at least as well as before this plan.
4. A 16-sampled-texture adapter: the water must still compile with the wake grid (terrain reflection off there).
5. Spray at rest / slow / reversing: no emission below the Froude ramp, no NaN from zero speed or zero-length axes.

---

### Task 1: Shared wave surface

**Files:**
- Create: `src/lib/waves/surface.ts`, `src/lib/waves/surface.test.ts`
- Modify: `src/lib/sim/components/Water.svelte` (remove the inline sea texture / uniforms / `waveSurface` / `macroNormal`, import them)

**Interfaces:**
- Produces: `WAVE_FADE_RADIUS = 85`; `waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number` (three.js world x/z, the water's vessel-centred fade applied); `waveUniforms` `{ t, center, fadeRadius, mode, t0, lead, rampM, rampS, nPrev, nCur }`; `seaTexel: Float32Array`; `seaTexture: DataTexture`; `writeSea(data: SeaData): void`; `waveSurface: (xz) => vec3(η, ∂η/∂X_n, ∂η/∂Y_n)` (TSL Fn); `macroNormal: (xz) => vec3` (TSL Fn).

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/waves/surface.test.ts
import { describe, expect, it } from 'vitest';
import { CALM, type SeaData } from './sea';
import { elevation } from './sea';
import { WAVE_FADE_RADIUS, seaTexel, waterHeight, waveUniforms, writeSea } from './surface';

const sea: SeaData = {
    ...CALM, mode: 'steady', model: 'regular',
    current: { amplitude: [0.3], omega: [1.2], k: [0.15], direction: [0.4], phase: [0.7], groupVelocity: [4], origin: [0, 0] },
};

describe('waterHeight', () => {
    it('is sea.ts elevation (three x → east, z → −north) under the vessel-centred fade', () => {
        const t = 12.3;
        expect(waterHeight(sea, 3, -4, t, 3, -4)).toBeCloseTo(elevation(sea, 4, 3, t), 12);   // at the centre: fade 1
        const half = waterHeight(sea, 3 + WAVE_FADE_RADIUS / 2, -4, t, 3, -4);
        expect(half).toBeCloseTo(0.5 * elevation(sea, 4, 3 + WAVE_FADE_RADIUS / 2, t), 12);
        expect(waterHeight(sea, 3 + WAVE_FADE_RADIUS * 2, -4, t, 3, -4)).toBe(0);
    });
});

describe('writeSea', () => {
    it('packs previous in slots 0–63 and current in 64–127, rows (a, ω, k, μ) / (φ, Vg, oN, oE)', () => {
        writeSea(sea);
        const slot = 64, slots = 128;
        expect(Array.from(seaTexel.slice(slot * 4, slot * 4 + 4))).toEqual([0.3, 1.2, 0.15, 0.4].map(Math.fround));
        expect(Array.from(seaTexel.slice((slots + slot) * 4, (slots + slot) * 4 + 4))).toEqual([0.7, 4, 0, 0].map(Math.fround));
        expect(waveUniforms.nPrev.value).toBe(0);
        expect(waveUniforms.nCur.value).toBe(1);
        expect(waveUniforms.mode.value).toBe(0);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/waves/surface`
Expected: FAIL — cannot find module `./surface`.

- [ ] **Step 3: Implement `surface.ts`**

Move, verbatim in behaviour, from `Water.svelte` lines 222–277 (sea texture, uniforms, `writeSet`, `writeSea`), 322–388 (`tanhClamped`, `t_sea`, `waveSurface`, `macroNormal`), with the uniforms gathered in `waveUniforms` and `u_wave_t` / `u_ocean_center_xz` / `u_wave_fade_radius` renamed `waveUniforms.t` / `.center` / `.fadeRadius`:

```ts
// src/lib/waves/surface.ts
// The /fcs/waves sea surface shared by the water, the spray and the wake field: sea.ts's Airy sum
// under the per-component envelopes with the water's vessel-centred fade (Godot's
// vertex_distance_clamped), as a TSL function over a float data texture, plus its CPU twin
// waterHeight(). NED {n}: X_n north, Y_n east; three.js → NED: X_n = −z, Y_n = +x.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DataTexture, FloatType, NearestFilter, RGBAFormat, Vector2 } from 'three';
import { Fn, Loop, clamp, cos, distance, exp, float, int, ivec2, max, min, normalize, select, sin, texture, textureLoad, uniform, vec3 } from 'three/tsl';
import { elevation, type SeaData, type WaveSetData } from './sea';

export const WAVE_FADE_RADIUS = 85;
const SLOTS_PER_SET = 64;
const SLOTS = 2 * SLOTS_PER_SET;

/** η at three.js world (x, z), time t, with the water's fade around the vessel at (cx, cz). */
export function waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number {
    const fade = Math.max(1 - Math.min(Math.hypot(x - cx, z - cz) / WAVE_FADE_RADIUS, 1), 0);
    return fade === 0 ? 0 : elevation(sea, -z, x, t) * fade;
}

export const seaTexel = new Float32Array(SLOTS * 2 * 4);
export const seaTexture = new DataTexture(seaTexel, SLOTS, 2, RGBAFormat, FloatType);
seaTexture.minFilter = NearestFilter;
seaTexture.magFilter = NearestFilter;
seaTexture.generateMipmaps = false;
seaTexture.needsUpdate = true;

export const waveUniforms = {
    /** The shared local sim clock (poseTracker.currentSimT()). */
    t: uniform(0.0),
    /** The vessel's world x/z (the fade centre). */
    center: uniform(new Vector2()),
    fadeRadius: uniform(WAVE_FADE_RADIUS),
    mode: uniform(0.0),     // 0 steady, 1 front, 2 time (sea.ts SeaMode)
    t0: uniform(0.0),
    lead: uniform(0.0),
    rampM: uniform(1.0),
    rampS: uniform(1.0),
    nPrev: uniform(0, 'int'),
    nCur: uniform(0, 'int'),
};
const MODE_CODE = { steady: 0, front: 1, time: 2 } as const;

function writeSet(s: WaveSetData, base: number): number {
    const n = Math.min(s.amplitude.length, SLOTS_PER_SET);
    if (s.amplitude.length > SLOTS_PER_SET) console.warn(`[waves] ${s.amplitude.length} wave components > ${SLOTS_PER_SET} slots; truncated`);
    for (let i = 0; i < n; i++) {
        const r0 = (base + i) * 4;
        const r1 = (SLOTS + base + i) * 4;
        seaTexel[r0] = s.amplitude[i];
        seaTexel[r0 + 1] = s.omega[i];
        seaTexel[r0 + 2] = s.k[i];
        seaTexel[r0 + 3] = s.direction[i];
        seaTexel[r1] = s.phase[i];
        seaTexel[r1 + 1] = s.groupVelocity[i];
        seaTexel[r1 + 2] = s.origin[0];
        seaTexel[r1 + 3] = s.origin[1];
    }
    return n;
}

export function writeSea(data: SeaData): void {
    const u = waveUniforms as any;
    seaTexel.fill(0);
    u.nPrev.value = writeSet(data.previous, 0);
    u.nCur.value = writeSet(data.current, SLOTS_PER_SET);
    seaTexture.needsUpdate = true;
    u.mode.value = MODE_CODE[data.mode];
    u.t0.value = data.t0;
    u.lead.value = data.leadS;
    u.rampM.value = data.rampM > 0 ? data.rampM : 1;
    u.rampS.value = data.rampS > 0 ? data.rampS : 1;
}

// … tanhClamped, t_sea = texture(seaTexture), waveSurface (body unchanged, reading waveUniforms.*),
// macroNormal — copied from Water.svelte with only the uniform names changed.
```

In `Water.svelte`: delete the moved code; `import { macroNormal, seaTexture, waveSurface, waveUniforms, writeSea } from '$lib/waves/surface';`; keep `const offSea = sea.subscribe(writeSea);`; in the per-frame task write `waveUniforms.t.value = poseTracker.currentSimT()` and `waveUniforms.center.value.set(group.position.x, group.position.z)`; remove `seaTexture.dispose()` from `onDestroy` (module-owned, session lifetime); drop now-unused imports.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/waves && npx tsc --noEmit -p . 2>&1 | grep -E "waves|Water" ; true`
Expected: PASS; no type errors in the touched files.

- [ ] **Step 5: Visual A/B**

Restart the dev server; shoot `steps-one.cjs` with the sim running (swell): the water surface, waterline on the foils and highlights identical to before (compare against a screenshot taken at the plan's BASE).

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/waves/surface.ts src/lib/waves/surface.test.ts src/lib/sim/components/Water.svelte && git commit -m "water: the sea surface as a shared module (TSL wave function + CPU twin waterHeight with the vessel-centred fade)"
```

---

### Task 2: Effects store, levels, card controls

**Files:**
- Create: `src/lib/sim/stores/waterEffects.ts`, `src/lib/sim/stores/waterEffects.test.ts`, `src/lib/sim/effects/levels.ts`, `src/lib/sim/effects/levels.test.ts`
- Modify: `src/lib/components/EnvironmentCard.svelte`

**Interfaces:**
- Produces: `WaterTypeChoice = 'auto' | 'ocean' | 'coastal' | 'lake'`; `WaterEffectsState { master, spray, foam, clarity, seabed, seabedDepthM, waterType }`; `DEFAULT_WATER_EFFECTS`; `parseWaterEffects(raw: string | null)`; `waterEffects` store with `update(patch: Partial<WaterEffectsState>)`; `effectiveLevels(s) → { spray: number; foam: number; visibility: number }`; `INSPECT_VISIBILITY = 3.3`.

- [ ] **Step 1: Write the failing tests**

```ts
// src/lib/sim/stores/waterEffects.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_WATER_EFFECTS, parseWaterEffects } from './waterEffects';

describe('parseWaterEffects', () => {
    it('defaults on missing / corrupt storage', () => {
        expect(parseWaterEffects(null)).toEqual(DEFAULT_WATER_EFFECTS);
        expect(parseWaterEffects('{nope')).toEqual(DEFAULT_WATER_EFFECTS);
    });
    it('defaults: realistic, seabed on at 8 m, water type from the location', () => {
        expect(DEFAULT_WATER_EFFECTS).toEqual({ master: 1, spray: 1, foam: 1, clarity: 1, seabed: true, seabedDepthM: 8, waterType: 'auto' });
    });
    it('clamps and validates each field, keeping the valid ones', () => {
        expect(parseWaterEffects(JSON.stringify({ master: 3, spray: -1, foam: 0.4, clarity: 9, seabed: false, seabedDepthM: 1, waterType: 'lake' })))
            .toEqual({ master: 1, spray: 0, foam: 0.4, clarity: 2, seabed: false, seabedDepthM: 3, waterType: 'lake' });
        expect(parseWaterEffects(JSON.stringify({ clarity: 'x', seabedDepthM: 99, waterType: 'mud' })))
            .toMatchObject({ clarity: 1, seabedDepthM: 30, waterType: 'auto' });
    });
});
```

```ts
// src/lib/sim/effects/levels.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_WATER_EFFECTS } from '$lib/sim/stores/waterEffects';
import { INSPECT_VISIBILITY, effectiveLevels } from './levels';

const s = (patch = {}) => ({ ...DEFAULT_WATER_EFFECTS, ...patch });

describe('effectiveLevels', () => {
    it('scales each effect by the master', () => {
        expect(effectiveLevels(s({ master: 0.5, spray: 0.8, foam: 0.4 }))).toMatchObject({ spray: 0.4, foam: 0.2 });
    });
    it('inspect (master 0): no spray or foam, the clearest water', () => {
        expect(effectiveLevels(s({ master: 0, clarity: 0.5 }))).toEqual({ spray: 0, foam: 0, visibility: INSPECT_VISIBILITY });
    });
    it('realistic (master 1): visibility is the clarity slider', () => {
        expect(effectiveLevels(s({ clarity: 1.5 })).visibility).toBeCloseTo(1.5, 12);
    });
});
```

- [ ] **Step 2: Run to verify they fail**

Run: `npx vitest run src/lib/sim/stores/waterEffects src/lib/sim/effects/levels`
Expected: FAIL — modules not found.

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/stores/waterEffects.ts
// Water & effects settings (Atmosphere sky): the master effects level (0 inspect … 1 realistic),
// per-effect levels, water clarity (visibility ×), the seabed and the water type. Persisted.
import { writable } from 'svelte/store';

export type WaterTypeChoice = 'auto' | 'ocean' | 'coastal' | 'lake';
export interface WaterEffectsState {
    master: number; spray: number; foam: number;
    /** Visibility multiplier within the water type (σ is divided by it). */
    clarity: number;
    seabed: boolean; seabedDepthM: number; waterType: WaterTypeChoice;
}
export const DEFAULT_WATER_EFFECTS: WaterEffectsState = { master: 1, spray: 1, foam: 1, clarity: 1, seabed: true, seabedDepthM: 8, waterType: 'auto' };
const KEY = 'fcs-viewer-water-effects';
const CHOICES: WaterTypeChoice[] = ['auto', 'ocean', 'coastal', 'lake'];
const num = (v: unknown, lo: number, hi: number, d: number) =>
    typeof v === 'number' && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d;

export function parseWaterEffects(raw: string | null): WaterEffectsState {
    if (!raw) return DEFAULT_WATER_EFFECTS;
    let v: Record<string, unknown>;
    try { v = JSON.parse(raw) ?? {}; } catch { return DEFAULT_WATER_EFFECTS; }
    const d = DEFAULT_WATER_EFFECTS;
    return {
        master: num(v.master, 0, 1, d.master), spray: num(v.spray, 0, 1, d.spray), foam: num(v.foam, 0, 1, d.foam),
        clarity: num(v.clarity, 0.25, 2, d.clarity),
        seabed: typeof v.seabed === 'boolean' ? v.seabed : d.seabed,
        seabedDepthM: num(v.seabedDepthM, 3, 30, d.seabedDepthM),
        waterType: CHOICES.includes(v.waterType as WaterTypeChoice) ? (v.waterType as WaterTypeChoice) : d.waterType,
    };
}

function load(): WaterEffectsState {
    try { return parseWaterEffects(localStorage.getItem(KEY)); } catch { return DEFAULT_WATER_EFFECTS; }
}
const store = writable<WaterEffectsState>(typeof localStorage === 'undefined' ? DEFAULT_WATER_EFFECTS : load());
store.subscribe((s) => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* session-only */ } });
export const waterEffects = {
    subscribe: store.subscribe,
    update(patch: Partial<WaterEffectsState>) {
        store.update((s) => parseWaterEffects(JSON.stringify({ ...s, ...patch })));
    },
};
```

```ts
// src/lib/sim/effects/levels.ts
// Effective levels: each effect × the master; visibility blends from the inspect value (σ × 0.3,
// the clearest) at master 0 to the clarity slider at master 1.
import type { WaterEffectsState } from '$lib/sim/stores/waterEffects';

export const INSPECT_VISIBILITY = 3.3;

export function effectiveLevels(s: WaterEffectsState): { spray: number; foam: number; visibility: number } {
    return {
        spray: s.master * s.spray,
        foam: s.master * s.foam,
        visibility: INSPECT_VISIBILITY + (s.clarity - INSPECT_VISIBILITY) * s.master,
    };
}
```

Card (`EnvironmentCard.svelte`), after the terrain chip block, a "water & effects" block (disabled unless `sky === 'atmosphere'`), same markup as the existing sliders/chips:

```svelte
<div class="space-y-1">
    <span>water &amp; effects</span>
    <label class="block space-y-1">
        <span class="flex justify-between"><span>effects (inspect … realistic)</span><span class="font-mono">{Math.round($waterEffects.master * 100)}%</span></span>
        <input class="w-full" type="range" min="0" max="1" step="0.01" value={$waterEffects.master} disabled={sky !== 'atmosphere'}
            oninput={(e) => waterEffects.update({ master: value(e) })} />
    </label>
    {#each [['spray', 'spray'], ['foam', 'foam & wake']] as [key, label] (key)}
        <label class="block space-y-1">
            <span class="flex justify-between"><span>{label}</span><span class="font-mono">{Math.round($waterEffects[key as 'spray' | 'foam'] * 100)}%</span></span>
            <input class="w-full" type="range" min="0" max="1" step="0.01" value={$waterEffects[key as 'spray' | 'foam']} disabled={sky !== 'atmosphere'}
                oninput={(e) => waterEffects.update({ [key]: value(e) })} />
        </label>
    {/each}
    <label class="block space-y-1">
        <span class="flex justify-between"><span>clarity</span><span class="font-mono">{$waterEffects.clarity.toFixed(2)}×</span></span>
        <input class="w-full" type="range" min="0.25" max="2" step="0.05" value={$waterEffects.clarity} disabled={sky !== 'atmosphere'}
            oninput={(e) => waterEffects.update({ clarity: value(e) })} />
    </label>
    <div class="flex gap-1">
        {#each WATER_TYPES_UI as t (t)}
            <button type="button" class={chip($waterEffects.waterType === t && sky === 'atmosphere')} disabled={sky !== 'atmosphere'}
                onclick={() => waterEffects.update({ waterType: t })}>{t}</button>
        {/each}
    </div>
    <div class="flex items-center gap-2">
        <button type="button" class={chip($waterEffects.seabed && sky === 'atmosphere')} disabled={sky !== 'atmosphere'}
            onclick={() => waterEffects.update({ seabed: !$waterEffects.seabed })}>seabed</button>
        <input class="flex-1" type="range" min="3" max="30" step="1" value={$waterEffects.seabedDepthM}
            disabled={sky !== 'atmosphere' || !$waterEffects.seabed} oninput={(e) => waterEffects.update({ seabedDepthM: value(e) })} />
        <span class="font-mono w-10 text-right">{$waterEffects.seabedDepthM} m</span>
    </div>
</div>
```

with `import { waterEffects, type WaterTypeChoice } from '$lib/sim/stores/waterEffects';` and `const WATER_TYPES_UI: WaterTypeChoice[] = ['auto', 'ocean', 'coastal', 'lake'];`. Run `svelte-autofixer` on the card until clean.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/stores/waterEffects src/lib/sim/effects/levels`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/stores/waterEffects.ts src/lib/sim/stores/waterEffects.test.ts src/lib/sim/effects/levels.ts src/lib/sim/effects/levels.test.ts src/lib/components/EnvironmentCard.svelte && git commit -m "water effects: settings store (master / spray / foam / clarity / seabed / water type), effective levels, card controls"
```

---

### Task 3: Water types and optics

**Files:**
- Create: `src/lib/sim/effects/waterTypes.ts`, `src/lib/sim/effects/waterTypes.test.ts`, `src/lib/sim/effects/waterHooks.ts`, `src/lib/sim/components/WaterEffects.svelte`
- Modify: `src/lib/sim/components/Water.svelte` (Atmosphere colour branch), `src/lib/sim/components/Scene.svelte` (mount `WaterEffects` with the Atmosphere sky)

**Interfaces:**
- Consumes: `effectiveLevels` (Task 2), `waterEffects` store, `location` store.
- Produces: `WaterTypeId = 'ocean' | 'coastal' | 'lake'`; `WATER_TYPES: Record<WaterTypeId, { sigma: [number, number, number]; body: [number, number, number] }>`; `resolveWaterType(choice, preset) → WaterTypeId`; `effectiveSigma(id, visibility) → [r, g, b]`; `waterHooks.optics = { sigma: uniform(Vector3), body: uniform(Color) }`; `applyOptics(id, visibility)`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/sim/effects/waterTypes.test.ts
import { describe, expect, it } from 'vitest';
import { WATER_TYPES, effectiveSigma, resolveWaterType } from './waterTypes';

describe('resolveWaterType', () => {
    it('picks the type from the location preset under auto', () => {
        expect(resolveWaterType('auto', 'lake-geneva')).toBe('lake');
        expect(resolveWaterType('auto', 'mediterranean')).toBe('ocean');
        expect(resolveWaterType('auto', 'north-sea')).toBe('coastal');
        expect(resolveWaterType('auto', 'custom')).toBe('ocean');
    });
    it('an explicit choice wins', () => {
        expect(resolveWaterType('coastal', 'lake-geneva')).toBe('coastal');
    });
});

describe('WATER_TYPES', () => {
    it('attenuate red most (water absorbs red), ocean clearest in blue, coastal murkiest', () => {
        for (const t of Object.values(WATER_TYPES)) expect(t.sigma[0]).toBeGreaterThan(t.sigma[2]);
        expect(WATER_TYPES.ocean.sigma[2]).toBeLessThan(WATER_TYPES.lake.sigma[2]);
        expect(WATER_TYPES.coastal.sigma[1]).toBeGreaterThan(WATER_TYPES.lake.sigma[1]);
    });
    it('keeps 1 m of water readable at visibility 1 (foils 0.3–1 m deep): green transmittance > 0.75 in ocean and lake', () => {
        expect(Math.exp(-WATER_TYPES.ocean.sigma[1])).toBeGreaterThan(0.75);
        expect(Math.exp(-WATER_TYPES.lake.sigma[1])).toBeGreaterThan(0.75);
    });
});

describe('effectiveSigma', () => {
    it('divides σ by the visibility', () => {
        expect(effectiveSigma('ocean', 2)).toEqual(WATER_TYPES.ocean.sigma.map((s) => s / 2));
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/waterTypes`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/effects/waterTypes.ts
// Water types: per-channel attenuation σ (m⁻¹, absorption + scattering; Jerlov / Pope & Fry
// orders of magnitude, tuned so foils 0.3–1 m deep read at visibility 1) and the body (in-scatter)
// albedo seen where no geometry is behind the water.
import type { LocationPreset } from '$lib/sim/stores/location';
import type { WaterTypeChoice } from '$lib/sim/stores/waterEffects';

export type WaterTypeId = 'ocean' | 'coastal' | 'lake';
type RGB = [number, number, number];
export const WATER_TYPES: Record<WaterTypeId, { sigma: RGB; body: RGB }> = {
    ocean:   { sigma: [0.45, 0.07, 0.035], body: [0.004, 0.028, 0.072] },   // Jerlov I–II: deep blue
    coastal: { sigma: [0.60, 0.26, 0.30],  body: [0.018, 0.060, 0.052] },   // Jerlov 3C: green-blue
    lake:    { sigma: [0.50, 0.14, 0.18],  body: [0.010, 0.050, 0.056] },   // alpine lake: cyan-green
};
const AUTO: Record<LocationPreset | 'custom', WaterTypeId> = {
    'lake-geneva': 'lake', mediterranean: 'ocean', 'north-sea': 'coastal', custom: 'ocean',
};
export function resolveWaterType(choice: WaterTypeChoice, preset: LocationPreset | 'custom'): WaterTypeId {
    return choice === 'auto' ? AUTO[preset] : choice;
}
export function effectiveSigma(id: WaterTypeId, visibility: number): RGB {
    return WATER_TYPES[id].sigma.map((s) => s / visibility) as RGB;
}
```

```ts
// src/lib/sim/effects/waterHooks.ts
// What the water shader reads from the effects layers (module uniforms / nodes, so the water's
// node graph is built once): the optics (σ, body albedo). Later tasks add the wake grid and
// detail normals here.
import { Color, Vector3 } from 'three';
import { uniform } from 'three/tsl';
import { WATER_TYPES, effectiveSigma, type WaterTypeId } from './waterTypes';

export const optics = {
    sigma: uniform(new Vector3(...WATER_TYPES.ocean.sigma)),
    body: uniform(new Color(...WATER_TYPES.ocean.body)),
};

export function applyOptics(id: WaterTypeId, visibility: number): void {
    optics.sigma.value.set(...effectiveSigma(id, visibility));
    optics.body.value.setRGB(...WATER_TYPES[id].body);
}
```

`Water.svelte`, inside the colour block (keep the Classic expressions as they are, add the Atmosphere ones and select by `u_atmosphere`):

```ts
// Atmosphere: per-channel Beer–Lambert through the water thickness `gap` (m) — scene · e^(−σd)
// emitted where real geometry is behind the water, body albedo · (1 − e^(−σd)) lit.
const T = exp(optics.sigma.mul(gap.max(0)).negate()).mul(refrValid);
const sceneBehind = textureLevel(refractTarget.texture, screenUV, gap.mul(0.12).clamp(0, 2.5)).rgb;
const atmoAlbedo = mix(vec3(optics.body).mul(vec3(1).sub(T)), u_edge_color, foam);
const atmoEmissive = sceneBehind.mul(T).mul(foam.oneMinus());
material.colorNode = mix(classicAlbedo, atmoAlbedo, u_atmosphere);
material.emissiveNode = mix(classicEmissive, atmoEmissive, u_atmosphere);
```

where today's two assignments become consts first:

```ts
const classicAlbedo = surface_color.mul(depthBlendPower).add(mix(scatter, u_edge_color, foam)).clamp(0, 1);
const classicEmissive = refracted.mul(foam.oneMinus());
```

Import `optics` from `$lib/sim/effects/waterHooks`.

```svelte
<!-- src/lib/sim/components/WaterEffects.svelte -->
<!--
  WaterEffects — the water & effects layers under the Atmosphere sky (effects/): optics from the
  water type and the effective visibility. Later tasks add the seabed, wake field, detail normals
  and spray here.
-->
<script lang="ts">
    import type { Group } from 'three';
    import { waterEffects } from '$lib/sim/stores/waterEffects';
    import { location } from '$lib/sim/stores/location';
    import { effectiveLevels } from '$lib/sim/effects/levels';
    import { resolveWaterType } from '$lib/sim/effects/waterTypes';
    import { applyOptics } from '$lib/sim/effects/waterHooks';

    let { target }: { target?: Group } = $props();
    void target;

    const levels = $derived(effectiveLevels($waterEffects));
    const waterType = $derived(resolveWaterType($waterEffects.waterType, $location.preset));
    $effect(() => applyOptics(waterType, levels.visibility));
</script>
```

`Scene.svelte`: inside the Atmosphere branch, after `<AtmosphereSky … />`, add `<WaterEffects {target} />` (import it).

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects && npx tsc --noEmit -p . 2>&1 | grep -E "effects|Water" ; true`
Expected: PASS, no new type errors.

- [ ] **Step 5: Visual check**

Restart the dev server. `QS="?port=1"` shots at Lake Geneva (lake), Mediterranean (ocean), North Sea (coastal); master 0 vs 1; clarity 0.5 / 2. Expected: the foils read at least as well as before at master 1 in ocean/lake, clearly at master 0; open water shows the type's body colour; Classic unchanged (switch sky, compare).

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/effects/waterTypes.ts src/lib/sim/effects/waterTypes.test.ts src/lib/sim/effects/waterHooks.ts src/lib/sim/components/WaterEffects.svelte src/lib/sim/components/Water.svelte src/lib/sim/components/Scene.svelte && git commit -m "water: physically tinted optics under the Atmosphere sky (water types by location, per-channel Beer–Lambert through the refraction depth, clarity / inspect visibility)"
```

---

### Task 4: Seabed

**Files:**
- Create: `src/lib/sim/effects/seabed.ts`, `src/lib/sim/effects/seabed.test.ts`
- Modify: `src/lib/sim/components/WaterEffects.svelte`

**Interfaces:**
- Consumes: `optics` (Task 3), `cloudReceivedShadow` (`$lib/sim/clouds/field`), the sea store (`heightM`), `effectiveSun` + `sunDirection` (`$lib/sim/sun`) — `cloudUniforms.sunDir` is written only by the Classic sky, so the seabed gets its own sun uniform.
- Produces: `snapToCell(v, cell): number`; `causticStrength(seaHeightM, sunY): number`; `class Seabed { readonly mesh: Mesh; update(o: { x: number; z: number; depthM: number; visible: boolean; seaHeightM: number; sunDir: Vector3 }): void; dispose(): void }`; `seabedUniforms { depth, center, caustics, sunDir }`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/sim/effects/seabed.test.ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { Seabed, causticStrength, snapToCell } from './seabed';

describe('snapToCell', () => {
    it('snaps to the nearest cell multiple (the floor never swims)', () => {
        expect(snapToCell(12.4, 10)).toBe(10);
        expect(snapToCell(-15.1, 10)).toBe(-20);
        expect(snapToCell(0, 10)).toBe(0);
    });
});

describe('causticStrength', () => {
    it('grows with the sea state and vanishes with the sun below ~3°', () => {
        expect(causticStrength(1, 0.5)).toBeGreaterThan(causticStrength(0, 0.5));
        expect(causticStrength(1, 0.02)).toBe(0);
    });
});

describe('Seabed', () => {
    it('follows the boat snapped, at −depth, hidden when off', () => {
        const s = new Seabed();
        s.update({ x: 13, z: -27, depthM: 8, visible: true, seaHeightM: 0.3, sunDir: new Vector3(0, 1, 0) });
        expect([s.mesh.position.x, s.mesh.position.y, s.mesh.position.z]).toEqual([10, -8, -30]);
        expect(s.mesh.visible).toBe(true);
        s.update({ x: 13, z: -27, depthM: 8, visible: false, seaHeightM: 0.3, sunDir: new Vector3(0, 1, 0) });
        expect(s.mesh.visible).toBe(false);
        s.dispose();
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/seabed`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/effects/seabed.ts
// The seabed at a chosen depth under the boat: a 400 m square snapped to 10 m (no swimming),
// procedural sand / algae / rock patches blended softly, caustics projected along the sun (worley
// layers, strength by sea state and sun height), the downwelling light attenuated by the water type,
// faded to the water's body colour at its edge. The water's refraction prepass sees it.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Mesh, PlaneGeometry, Vector2, Vector3 } from 'three';
import { MeshStandardNodeMaterial } from 'three/webgpu';
import { Fn, abs, distance, exp, float, max, mix, mx_fractal_noise_float, mx_worley_noise_float, positionWorld, pow, sin, smoothstep, time, uniform, vec2, vec3 } from 'three/tsl';
import { cloudReceivedShadow } from '$lib/sim/clouds/field';
import { optics } from './waterHooks';

const SIZE = 400;
const CELL = 10;
export const snapToCell = (v: number, cell: number): number => Math.round(v / cell) * cell + 0;
/** Caustic strength 0…1 from the significant wave height (m) and the sun's world y. */
export const causticStrength = (seaHeightM: number, sunY: number): number =>
    sunY < 0.05 ? 0 : Math.min(1, 0.35 + seaHeightM * 1.5) * Math.min(1, (sunY - 0.05) / 0.25);

export const seabedUniforms = { depth: uniform(8), center: uniform(new Vector2()), caustics: uniform(0), sunDir: uniform(new Vector3(0, 1, 0)) };

function createMaterial(): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ roughness: 1, metalness: 0 });
    m.name = 'Seabed';
    m.receivedShadowNode = cloudReceivedShadow;
    const u = seabedUniforms;
    m.colorNode = Fn(() => {
        const p = positionWorld.xz;
        const patches = mx_fractal_noise_float(vec3(p.mul(0.03), 0), 4, 2, 0.5);
        const detail = mx_fractal_noise_float(vec3(p.mul(0.15), 1.7), 3, 2, 0.5);
        const sand = vec3(0.55, 0.48, 0.34).mul(sin(p.x.mul(2.1).add(p.y.mul(0.7)).add(detail.mul(3))).mul(0.08).add(1));
        const algae = vec3(0.10, 0.15, 0.06);
        const rock = vec3(0.18, 0.17, 0.15);
        const algaeMask = smoothstep(0.05, 0.35, patches);
        const rockMask = smoothstep(0.3, 0.6, detail).mul(smoothstep(0.2, -0.2, patches));
        const base = mix(mix(sand, algae, algaeMask), rock, rockMask);
        // Caustics: worley ridges projected along the sun from the surface to this depth.
        const sun: any = u.sunDir;
        const q = p.sub(sun.xz.div(max(sun.y, 0.2)).mul(u.depth));
        const c1 = mx_worley_noise_float(vec3(q.mul(0.9), time.mul(0.35)));
        const c2 = mx_worley_noise_float(vec3(q.mul(1.3).add(7.1), time.mul(0.27)));
        const caustic = pow(float(1).sub(c1), 6).add(pow(float(1).sub(c2), 6)).mul(u.caustics);
        // Downwelling light through the water column (slant path along the sun).
        const down = exp(vec3(optics.sigma).mul(u.depth.div(max(abs(sun.y), 0.2))).negate());
        const lit = base.mul(down).mul(caustic.mul(1.5).add(1));
        const edge = smoothstep(SIZE * 0.35, SIZE * 0.5, distance(p, u.center));
        return mix(lit, vec3(optics.body), edge);
    })();
    return m;
}

export class Seabed {
    readonly mesh: Mesh;
    constructor() {
        const g = new PlaneGeometry(SIZE, SIZE, 1, 1);
        g.rotateX(-Math.PI / 2);
        this.mesh = new Mesh(g, createMaterial());
        this.mesh.receiveShadow = true;
        this.mesh.name = 'Seabed';
    }
    update({ x, z, depthM, visible, seaHeightM, sunDir }: { x: number; z: number; depthM: number; visible: boolean; seaHeightM: number; sunDir: Vector3 }): void {
        this.mesh.visible = visible;
        this.mesh.position.set(snapToCell(x, CELL), -depthM, snapToCell(z, CELL));
        seabedUniforms.depth.value = depthM;
        seabedUniforms.center.value.set(x, z);
        seabedUniforms.sunDir.value.copy(sunDir);
        seabedUniforms.caustics.value = causticStrength(seaHeightM, sunDir.y);
    }
    dispose(): void {
        this.mesh.removeFromParent();
        this.mesh.geometry.dispose();
        (this.mesh.material as MeshStandardNodeMaterial).dispose();
    }
}
```

(The test's `snapToCell(-15.1, 10)` expectation of −20 follows `Math.round(-1.51) = -2`.)

`WaterEffects.svelte`: `const { scene } = useThrelte(); const seabed = new Seabed(); scene.add(seabed.mesh);` a `useTask` that calls `seabed.update({ x: target?.position.x ?? 0, z: target?.position.z ?? 0, depthM: $waterEffects.seabedDepthM, visible: $waterEffects.seabed, seaHeightM: $sea.heightM, sunDir })` with `sunDir.fromArray(sunDirection($effectiveSun.elevationDeg, $effectiveSun.azimuthDeg))` (read stores with `get` inside the task, or keep `$state` copies updated by `$effect`), and `onDestroy(() => seabed.dispose())`. Wrap construction / update in the layer guard (Task 5 introduces `guardLayer`; here a local try/catch that logs and hides the floor).

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects/seabed`
Expected: PASS.

- [ ] **Step 5: Visual check**

Restart; `QS="?port=1"`, calm, Mediterranean (ocean): seabed patches and moving caustics visible at 8 m, fading at 20–30 m and in coastal water; no visible edge; off → open water as before; sun low → no caustics.

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/effects/seabed.ts src/lib/sim/effects/seabed.test.ts src/lib/sim/components/WaterEffects.svelte && git commit -m "water: seabed at an adjustable depth (sand / algae / rock patches, sun-projected caustics, downwelling through the water type, edge fade)"
```

---

### Task 5: Emitters and the wake + foam grid

**Files:**
- Create: `src/lib/sim/effects/wakeGrid.ts`, `src/lib/sim/effects/wakeGrid.test.ts`, `src/lib/sim/effects/emitters.ts`, `src/lib/sim/effects/emitters.test.ts`, `src/lib/sim/effects/wakeField.ts`, `src/lib/sim/effects/guard.ts`, `src/lib/sim/effects/guard.test.ts`
- Modify: `src/lib/sim/effects/waterHooks.ts` (wake texture + `wakeSample`), `src/lib/sim/components/Water.svelte` (normal tilt + foam, Atmosphere), `src/lib/sim/components/WaterEffects.svelte`, `src/lib/sim/webgpu.ts` + test (`WATER_WITH_TERRAIN_REFLECTION = 18`), `src/lib/components/EnvironmentCard.svelte` (layer note)

**Interfaces:**
- Consumes: `waterHeight` (Task 1), `effectiveLevels` (Task 2), `waterHooks` (Task 3).
- Produces:
  - `wakeGrid.ts`: `GRID_N = 1024`; `wrap(i, n)`; `windowOrigin(center: number, dx: number, n: number): number`; `worldCell(b: number, origin: number, n: number): number`; `substeps(c: number, dt: number, dx: number): number`.
  - `emitters.ts`: `interface PartAxes { span: Vector3; chord: Vector3; side: Vector3; spanLength: number; chordLength: number; thickness: number; center: Vector3 }`; `partAxes(geometry: BufferGeometry): PartAxes`; `waterline(bottom: Vector3, top: Vector3, height: (x: number, z: number) => number): Vector3 | null`; `class FrameVelocity { update(p: Vector3, q: Quaternion, dt: number): void; linear: Vector3; angular: Vector3 }`; `interface Emitter { point: Vector3; prev: Vector3; chordDir: Vector3; sideDir: Vector3; spanDir: Vector3; flowSpeed: number; chord: number; thickness: number; leeway: number; pointVelocity: Vector3 }`; `class Emitters { constructor(root: Object3D); update(height, boat: { position: Vector3; velocity: Vector3; angular: Vector3 }): Emitter[] }`.
  - `wakeField.ts`: `class WakeField { constructor(); step(renderer, emitters: Emitter[], center: Vector3, dt: number, foamLevel: number, wakeOn: boolean): void; depositBuffer; dispose(): void }`.
  - `guard.ts`: `guardLayer(name, fn, onDrop)`.
  - `waterHooks.ts`: `wake = { texture: StorageTexture; dx: uniform; center: uniform(Vector2); level: uniform; on: uniform }`, `wakeSample(xz): vec4(dh/dx, dh/dz, foam, h)` (0 outside the window).

- [ ] **Step 1: Write the failing tests**

```ts
// src/lib/sim/effects/wakeGrid.test.ts
import { describe, expect, it } from 'vitest';
import { substeps, windowOrigin, worldCell, wrap } from './wakeGrid';

describe('toroidal grid', () => {
    it('wraps indices into [0, n)', () => {
        expect(wrap(5, 4)).toBe(1);
        expect(wrap(-1, 4)).toBe(3);
    });
    it('the window starts n/2 cells before the centre cell', () => {
        expect(windowOrigin(0.5, 0.15, 8)).toBe(3 - 4);   // cell 3 − 4
        expect(windowOrigin(-0.2, 0.15, 8)).toBe(-2 - 4);
    });
    it('maps a buffer cell to the unique world cell of the window it is congruent to', () => {
        const n = 8, origin = 13;                     // window = world cells 13 … 20
        const cells = Array.from({ length: n }, (_, b) => worldCell(b, origin, n)).sort((a, b) => a - b);
        expect(cells).toEqual([13, 14, 15, 16, 17, 18, 19, 20]);
        for (let b = 0; b < n; b++) expect(wrap(worldCell(b, origin, n), n)).toBe(b);
    });
    it('a buffer cell keeps its world cell while the window moves by less than a window', () => {
        expect(worldCell(5, 13, 8)).toBe(13);      // 13 ≡ 5
        expect(worldCell(5, 10, 8)).toBe(13);
    });
});

describe('substeps', () => {
    it('keeps the Courant number c·dt/dx below 0.45', () => {
        expect(substeps(3, 1 / 60, 0.15)).toBe(1);
        expect(substeps(3, 1 / 20, 0.15)).toBe(3);
        expect(substeps(3, 0, 0.15)).toBe(1);
    });
});
```

```ts
// src/lib/sim/effects/emitters.test.ts
import { describe, expect, it } from 'vitest';
import { BoxGeometry, Group, Mesh, MeshBasicMaterial, Quaternion, Vector3 } from 'three';
import { Emitters, FrameVelocity, partAxes, waterline } from './emitters';

describe('partAxes', () => {
    it('span = longest box axis, then chord, then thickness', () => {
        const a = partAxes(new BoxGeometry(0.3, 2, 0.05));   // chord x, span y, thickness z
        expect(a.span.toArray().map(Math.abs)).toEqual([0, 1, 0]);
        expect(a.chord.toArray().map(Math.abs)).toEqual([1, 0, 0]);
        expect([a.spanLength, a.chordLength, a.thickness]).toEqual([2, 0.3, 0.05]);
    });
});

describe('waterline', () => {
    it('finds where the span crosses the surface', () => {
        const p = waterline(new Vector3(0, -1, 0), new Vector3(0, 1, 0), () => 0.25);
        expect(p!.y).toBeCloseTo(0.25, 4);
    });
    it('is null when the part is fully in or out', () => {
        expect(waterline(new Vector3(0, 1, 0), new Vector3(0, 2, 0), () => 0)).toBeNull();
        expect(waterline(new Vector3(0, -2, 0), new Vector3(0, -1, 0), () => 0)).toBeNull();
    });
});

describe('FrameVelocity', () => {
    it('derives linear and angular velocity from successive poses', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(0, 0, 0), new Quaternion(), 0.1);
        v.update(new Vector3(1, 0, 0), new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), 0.1), 0.1);
        expect(v.linear.x).toBeCloseTo(10, 6);
        expect(v.angular.y).toBeCloseTo(1, 3);
    });
    it('stays at rest on a zero dt', () => {
        const v = new FrameVelocity();
        v.update(new Vector3(), new Quaternion(), 0);
        expect(v.linear.length()).toBe(0);
    });
});

describe('Emitters', () => {
    it('emits for a strut crossing the surface, not for the hull (largest part) or dry parts', () => {
        const boat = new Group();
        const hull = new Mesh(new BoxGeometry(4, 0.6, 1.5), new MeshBasicMaterial()); hull.position.y = 1.2;
        const strut = new Mesh(new BoxGeometry(0.2, 1.6, 0.03), new MeshBasicMaterial()); strut.position.y = 0.2;
        const flag = new Mesh(new BoxGeometry(0.1, 0.4, 0.01), new MeshBasicMaterial()); flag.position.y = 3;
        boat.add(hull, strut, flag);
        boat.updateMatrixWorld(true);
        // The strut's chord is along x: the boat moves −x, the water flows +x along the chord.
        const e = new Emitters(boat).update(() => 0, { position: new Vector3(), velocity: new Vector3(-8, 0, 0), angular: new Vector3() });
        expect(e).toHaveLength(1);
        expect(e[0].point.y).toBeCloseTo(0, 3);
        expect(e[0].flowSpeed).toBeCloseTo(8, 3);
        expect(e[0].thickness).toBeCloseTo(0.03, 6);
    });
});
```

```ts
// src/lib/sim/effects/guard.test.ts
import { describe, expect, it, vi } from 'vitest';
import { guardLayer } from './guard';

describe('guardLayer', () => {
    it('runs the layer and drops it once on a throw', () => {
        const drop = vi.fn();
        const run = guardLayer('wake', () => { throw new Error('boom'); }, drop);
        run(); run();
        expect(drop).toHaveBeenCalledTimes(1);
        expect(drop).toHaveBeenCalledWith('wake', expect.any(Error));
    });
});
```

- [ ] **Step 2: Run to verify they fail**

Run: `npx vitest run src/lib/sim/effects`
Expected: FAIL — modules not found.

- [ ] **Step 3: Implement the pure modules**

```ts
// src/lib/sim/effects/wakeGrid.ts
// The wake + foam grid's toroidal addressing: buffer cell b holds world cell w ≡ b (mod n) inside
// the current window [origin, origin + n); a window move reassigns only the cells that left it.
export const GRID_N = 1024;
export const wrap = (i: number, n: number): number => ((i % n) + n) % n;
export const windowOrigin = (center: number, dx: number, n: number): number => Math.floor(center / dx) - n / 2;
export const worldCell = (b: number, origin: number, n: number): number => origin + wrap(b - origin, n);
export const substeps = (c: number, dt: number, dx: number): number => Math.max(1, Math.ceil((c * dt) / dx / 0.45));
```

```ts
// src/lib/sim/effects/guard.ts
// A layer's per-frame work, dropped (once) when it throws: logged, the owner hides the layer and
// shows a card note; the water never depends on a layer.
export function guardLayer(name: string, fn: () => void, onDrop: (name: string, e: unknown) => void): () => void {
    let dropped = false;
    return () => {
        if (dropped) return;
        try { fn(); } catch (e) {
            dropped = true;
            console.error(`[water effects] ${name} dropped`, e);
            onDrop(name, e);
        }
    };
}
```

```ts
// src/lib/sim/effects/emitters.ts
// Surface-piercing parts of the vessel, found geometrically (any mesh but the hull — the largest —
// whose span crosses the water): the waterline point along its span (bisection on the exact
// surface), the flow at that point (boat velocity + ω × r) along its chord, its chord / thickness.
import { Box3, Quaternion, Vector3, type BufferGeometry, type Mesh, type Object3D } from 'three';

export interface PartAxes { span: Vector3; chord: Vector3; side: Vector3; spanLength: number; chordLength: number; thickness: number; center: Vector3 }
export interface Emitter {
    point: Vector3; prev: Vector3; chordDir: Vector3; sideDir: Vector3; spanDir: Vector3;
    flowSpeed: number; chord: number; thickness: number; leeway: number; pointVelocity: Vector3;
}
type Height = (x: number, z: number) => number;

const AXES = [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)];
export function partAxes(geometry: BufferGeometry): PartAxes {
    geometry.computeBoundingBox();
    const b = geometry.boundingBox!;
    const size = b.getSize(new Vector3()).toArray();
    const order = [0, 1, 2].sort((i, j) => size[j] - size[i]);
    return {
        span: AXES[order[0]].clone(), chord: AXES[order[1]].clone(), side: AXES[order[2]].clone(),
        spanLength: size[order[0]], chordLength: size[order[1]], thickness: size[order[2]],
        center: b.getCenter(new Vector3()),
    };
}

/** The point on bottom → top where it crosses the surface (y = height(x, z)), or null. */
export function waterline(bottom: Vector3, top: Vector3, height: Height): Vector3 | null {
    const f = (p: Vector3) => p.y - height(p.x, p.z);
    let lo = bottom.clone(), hi = top.clone();
    if (f(lo) > 0) [lo, hi] = [hi, lo];
    if (f(lo) > 0 || f(hi) < 0) return null;
    const mid = new Vector3();
    for (let i = 0; i < 24; i++) {
        mid.lerpVectors(lo, hi, 0.5);
        if (f(mid) < 0) lo.copy(mid); else hi.copy(mid);
    }
    return mid.lerpVectors(lo, hi, 0.5).clone();
}

export class FrameVelocity {
    readonly linear = new Vector3();
    readonly angular = new Vector3();
    private readonly p = new Vector3();
    private readonly q = new Quaternion();
    private primed = false;
    update(p: Vector3, q: Quaternion, dt: number): void {
        if (this.primed && dt > 0) {
            this.linear.subVectors(p, this.p).divideScalar(dt);
            const dq = q.clone().multiply(this.q.clone().invert());
            if (dq.w < 0) dq.set(-dq.x, -dq.y, -dq.z, -dq.w);
            const s = Math.sqrt(1 - Math.min(1, dq.w * dq.w));
            const angle = 2 * Math.acos(Math.min(1, dq.w));
            if (s > 1e-6) this.angular.set(dq.x / s, dq.y / s, dq.z / s).multiplyScalar(angle / dt);
            else this.angular.set(0, 0, 0);
        }
        this.p.copy(p);
        this.q.copy(q);
        this.primed = true;
    }
}

interface Part { mesh: Mesh; axes: PartAxes; prev: Vector3 | null }

export class Emitters {
    private readonly parts: Part[] = [];
    constructor(root: Object3D) {
        const meshes: Mesh[] = [];
        root.traverse((o) => { if ((o as Mesh).isMesh) meshes.push(o as Mesh); });
        const volume = (m: Mesh) => { const s = new Box3().setFromObject(m).getSize(new Vector3()); return s.x * s.y * s.z; };
        const hull = meshes.reduce<Mesh | null>((a, m) => (!a || volume(m) > volume(a) ? m : a), null);
        for (const m of meshes) if (m !== hull) this.parts.push({ mesh: m, axes: partAxes(m.geometry), prev: null });
    }
    update(height: Height, boat: { position: Vector3; velocity: Vector3; angular: Vector3 }): Emitter[] {
        const out: Emitter[] = [];
        for (const part of this.parts) {
            const { mesh, axes } = part;
            const w = mesh.matrixWorld;
            const half = axes.span.clone().multiplyScalar(axes.spanLength / 2);
            const bottom = axes.center.clone().sub(half).applyMatrix4(w);
            const top = axes.center.clone().add(half).applyMatrix4(w);
            const p = waterline(bottom, top, height);
            if (!p) { part.prev = null; continue; }
            const dir = (v: Vector3) => v.clone().transformDirection(w);
            const spanDir = dir(axes.span), chordDir = dir(axes.chord), sideDir = dir(axes.side);
            const r = p.clone().sub(boat.position);
            const pointVelocity = boat.velocity.clone().add(boat.angular.clone().cross(r));
            const flow = pointVelocity.clone().negate();                       // water relative to the part
            const along = flow.dot(chordDir), across = flow.dot(sideDir);
            out.push({
                point: p, prev: part.prev ?? p.clone(), chordDir: along >= 0 ? chordDir : chordDir.negate(), sideDir, spanDir,
                flowSpeed: Math.abs(along), chord: axes.chordLength, thickness: axes.thickness,
                leeway: Math.atan2(across, Math.abs(along) || 1e-9), pointVelocity,
            });
            part.prev = p.clone();
        }
        return out;
    }
}
```

(URDF meshes sit in their link frames with the geometry in metres; the box-axis assumption holds for struts and rudders modelled along their link axes. If a vessel's strut geometry is not axis-aligned, `partAxes` still returns the box axes — a ruling for a later principal-component version.)

- [ ] **Step 4: Run the pure tests**

Run: `npx vitest run src/lib/sim/effects`
Expected: PASS.

- [ ] **Step 5: Implement the GPU wake field and the water hook**

```ts
// src/lib/sim/effects/waterHooks.ts — additions
import { HalfFloatType, LinearFilter, RepeatWrapping, Vector2 } from 'three';
import { StorageTexture } from 'three/webgpu';
import { distance, float, smoothstep, texture, uniform, vec4 } from 'three/tsl';
import { GRID_N } from './wakeGrid';

const wakeTexture = new StorageTexture(GRID_N, GRID_N);
wakeTexture.type = HalfFloatType;
wakeTexture.wrapS = wakeTexture.wrapT = RepeatWrapping;
wakeTexture.minFilter = wakeTexture.magFilter = LinearFilter;
export const wake = {
    texture: wakeTexture,
    dx: uniform(0.15), center: uniform(new Vector2()), level: uniform(0), on: uniform(0),
};
/** (∂h/∂x, ∂h/∂z, foam, h) at world xz: texel (wx mod N, wz mod N) ⇒ uv = xz / (N·dx). */
export const wakeSample = (xz: any): any => {
    const extent = wake.dx.mul(GRID_N);
    const inside = smoothstep(extent.mul(0.5), extent.mul(0.42), distance(xz, wake.center)).mul(wake.on);
    return texture(wake.texture, xz.div(extent)).mul(inside);
};
```

```ts
// src/lib/sim/effects/wakeField.ts
// The wake + foam grid (GPU): state buffers A/B (h, h⁻, foam, 0) ping-ponged by a damped wave
// equation, sub-stepped under the Courant limit, stirred by each emitter's contact segment
// (a moving depression ⇒ a V of half-angle asin(c/U)), foam injected along the segments and from
// spray impacts (atomic deposit buffer), decayed; each step writes the water's display texture
// (∂h/∂x, ∂h/∂z, foam, h) at the toroidal texel of each world cell.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector2, Vector4 } from 'three';
import type { WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, Loop, atomicLoad, atomicStore, float, instanceIndex, instancedArray, int, ivec2, max, min, mix, smoothstep,
    textureStore, uniform, uniformArray, vec2, vec4,
} from 'three/tsl';
import { GRID_N, substeps, windowOrigin } from './wakeGrid';
import { wake } from './waterHooks';
import type { Emitter } from './emitters';

const N = GRID_N;
const MAX_SOURCES = 16;
export const WAKE_SPEED = 3;          // c (m/s): V half-angle asin(c/U) ≈ 22° at 8 m/s, 11.5° at 15 m/s
const DAMP = 0.996;
const FOAM_DEPOSIT_SCALE = 1 / 1000;  // deposit buffer holds foam × 1000 as u32

export class WakeField {
    private readonly a = instancedArray(N * N, 'vec4');
    private readonly b = instancedArray(N * N, 'vec4');
    readonly depositBuffer = instancedArray(N * N, 'uint').toAtomic();
    private readonly u = {
        origin: uniform(new Vector2()), prevOrigin: uniform(new Vector2()),
        courant2: uniform(0), foamDecay: uniform(1), wakeGain: uniform(0), foamGain: uniform(0), dt: uniform(0),
        nSources: uniform(0, 'int'),
        seg: uniformArray(Array.from({ length: MAX_SOURCES }, () => new Vector4()), 'vec4'),     // x0, z0, x1, z1
        src: uniformArray(Array.from({ length: MAX_SOURCES }, () => new Vector4()), 'vec4'),     // radius, depth, foam, 0
    };
    private readonly steps: [any, any];
    private flip = false;
    private origin: [number, number] | null = null;

    constructor() {
        this.steps = [this.kernel(this.a, this.b), this.kernel(this.b, this.a)];
    }

    private kernel(src: any, dst: any): any {
        const u = this.u;
        const wrapI = (i: any) => i.mod(N).add(N).mod(N);
        return Fn(() => {
            const i = instanceIndex;
            const bx = int(i.mod(N)), bz = int(i.div(N));
            const ox = int(u.origin.x), oz = int(u.origin.y);
            const wx = ox.add(wrapI(bx.sub(ox))), wz = oz.add(wrapI(bz.sub(oz)));
            const at = (x: any, z: any) => src.element(wrapI(z).mul(N).add(wrapI(x)));
            const s: any = src.element(i);
            const h = s.x.toVar(), hPrev = s.y.toVar(), foam = s.z.toVar();
            // Cells that entered the window this frame hold another world cell's data: clear.
            const px = int(u.prevOrigin.x), pz = int(u.prevOrigin.y);
            If(wx.lessThan(px).or(wx.greaterThanEqual(px.add(N))).or(wz.lessThan(pz)).or(wz.greaterThanEqual(pz.add(N))), () => {
                h.assign(0); hPrev.assign(0); foam.assign(0);
            });
            const lap = at(bx.add(1), bz).x.add(at(bx.sub(1), bz).x).add(at(bx, bz.add(1)).x).add(at(bx, bz.sub(1)).x).sub(h.mul(4));
            const hNew = h.mul(2).sub(hPrev).add(lap.mul(u.courant2)).mul(DAMP).toVar();
            const p = vec2(float(wx).add(0.5), float(wz).add(0.5)).mul(wake.dx);
            Loop({ start: int(0), end: u.nSources, condition: '<' }, ({ i: k }: any) => {
                const sg: any = u.seg.element(k), sp: any = u.src.element(k);
                const a = sg.xy, ab = sg.zw.sub(sg.xy);
                const t = p.sub(a).dot(ab).div(max(ab.dot(ab), 1e-6)).clamp(0, 1);
                const d = p.sub(a.add(ab.mul(t))).length();
                const w = smoothstep(sp.x, float(0), d);
                hNew.assign(mix(hNew, sp.y.negate().mul(u.wakeGain), w));
                foam.addAssign(w.mul(sp.z).mul(u.foamGain).mul(u.dt));
            });
            foam.addAssign(float(atomicLoad(this.depositBuffer.element(i))).mul(FOAM_DEPOSIT_SCALE));
            atomicStore(this.depositBuffer.element(i), 0);
            foam.assign(min(foam.mul(u.foamDecay), 1));
            dst.element(i).assign(vec4(hNew, h, foam, 0));
            const inv2dx = float(0.5).div(wake.dx);
            const dhdx = at(bx.add(1), bz).x.sub(at(bx.sub(1), bz).x).mul(inv2dx);
            const dhdz = at(bx, bz.add(1)).x.sub(at(bx, bz.sub(1)).x).mul(inv2dx);
            textureStore(wake.texture, ivec2(bx, bz), vec4(dhdx, dhdz, foam, hNew));
        })().compute(N * N);
    }

    step(renderer: WebGPURenderer, emitters: readonly Emitter[], center: { x: number; z: number }, dt: number, foamLevel: number, wakeOn: boolean): void {
        const u = this.u as any;
        const dx = wake.dx.value as number;
        const origin: [number, number] = [windowOrigin(center.x, dx, N), windowOrigin(center.z, dx, N)];
        const prev = this.origin ?? origin;
        u.prevOrigin.value.set(prev[0], prev[1]);
        u.origin.value.set(origin[0], origin[1]);
        this.origin = origin;
        wake.center.value.set(center.x, center.z);
        const n = Math.min(emitters.length, MAX_SOURCES);
        u.nSources.value = n;
        for (let k = 0; k < n; k++) {
            const e = emitters[k];
            u.seg.array[k].set(e.prev.x, e.prev.z, e.point.x, e.point.z);
            u.src.array[k].set(Math.max(e.thickness * 2, dx), e.thickness * Math.min(e.flowSpeed / 8, 1.5), e.thickness * e.flowSpeed * 4, 0);
        }
        const steps = substeps(WAKE_SPEED, dt, dx);
        const h = dt / steps;
        u.courant2.value = wakeOn ? (WAKE_SPEED * h / dx) ** 2 : 0;
        u.wakeGain.value = wakeOn ? foamLevel : 0;
        u.foamGain.value = foamLevel;
        u.foamDecay.value = Math.exp(-h / (3 + 3 * foamLevel));
        u.dt.value = h;
        for (let s = 0; s < steps; s++) {
            renderer.compute(this.steps[this.flip ? 1 : 0]);
            this.flip = !this.flip;
            u.prevOrigin.value.set(origin[0], origin[1]);          // only the first sub-step clears
        }
    }

    dispose(): void {
        for (const k of this.steps) k.dispose?.();
    }
}
```

`Water.svelte` (Atmosphere only):
- Normal: before the grazing clamp, `const wakeS = wakeSample(xz); const nWake = normalize(n.add(vec3(wakeS.x.negate(), 0, wakeS.y.negate()).mul(wake.level).mul(u_atmosphere)));` and use `nWake` in place of `n` for the clamp.
- Foam: `const gridFoam = wakeSample(positionWorld.xz).z.mul(smoothstep(0.35, 0.75, t_fine.sample(positionWorld.xz.div(1.3)).r.add(wakeSample(positionWorld.xz).z.mul(0.4)))).mul(u_atmosphere);` and `const foamAll = max(foam, gridFoam)` used in the Atmosphere albedo / emissive (Task 3's `atmoAlbedo` / `atmoEmissive`).
- `webgpu.ts`: `WATER_WITH_TERRAIN_REFLECTION = 18`; update its test (`canMirrorTerrain(17)` false, `canMirrorTerrain(18)` true).

`WaterEffects.svelte`: create `const velocity = new FrameVelocity()`, `let emitters: Emitters | null` (built once the vessel has meshes: retry each frame until `target` has ≥ 2 meshes), `const wakeField = new WakeField()`; a `useStage('water-effects', { after: mainStage, before: renderStage })` task: update `velocity` from `target.position/quaternion` with `dt`; `const height = (x, z) => waterHeight(get(sea), x, z, poseTracker.currentSimT(), target.position.x, target.position.z)`; `const list = emitters?.update(height, { position: target.position, velocity: velocity.linear, angular: velocity.angular }) ?? []`; set `wake.level.value = levels.foam`, `wake.on.value = levels.foam > 0 ? 1 : 0`; when `levels.foam > 0`, run the guarded wake step. The guarded runner is created ONCE (`const runWake = guardLayer('wake', () => wakeField.step(renderer, frame.list, frame.center, frame.dt, frame.foam, frame.wakeOn), drop)`, reading a per-frame `frame` object the task fills), so a drop sticks. Expose `list` to the spray (Task 7) through a local variable. `drop(name)` sets a `$state` note that the card shows (`water effects: <name> unavailable`) through a small `effectsNote` writable exported from `waterEffects.ts`.

- [ ] **Step 6: Run the tests**

Run: `npx vitest run`
Expected: all PASS (webgpu test updated).

- [ ] **Step 7: Visual + budget checks**

Restart. With the sim (boat foiling): a white trail behind each strut and rudder, a narrow V wake in the reflections behind them, world-locked (foam stays put as the boat moves away; no stripe at the window's leading edge); foam level 0 → none; master 0 → none. Temporarily set `WANTED_SAMPLED_TEXTURES = 18` in webgpu.ts, restart, check no "sampled textures" error with terrain on; revert to 32.

- [ ] **Step 8: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/effects src/lib/sim/components/Water.svelte src/lib/sim/components/WaterEffects.svelte src/lib/sim/webgpu.ts src/lib/sim/webgpu.test.ts src/lib/sim/stores/waterEffects.ts src/lib/components/EnvironmentCard.svelte && git commit -m "water: world-locked wake + foam grid (damped wave equation stirred by the struts' contact lines — Mach-like V wakes —, foam trail, toroidal window), emitters found geometrically on the vessel"
```

---

### Task 6: Detail normals

**Files:**
- Create: `src/lib/sim/effects/detailNormals.ts`, `src/lib/sim/effects/detailNormals.test.ts`
- Modify: `src/lib/sim/effects/waterHooks.ts` (`detail` uniforms), `src/lib/sim/components/Water.svelte` (Atmosphere normal), `src/lib/sim/components/WaterEffects.svelte` (strength)

**Interfaces:**
- Produces: `DETAIL_WAVES: readonly { dirDeg: number; wavelength: number; amp: number }[]`; `minCrossingDeg(waves): number`; `detailSlope(xz, t): vec2` (TSL, Σ a·k·cos(k·d̂·x − ωt) d̂ with ω = √(g k), × `detail.strength`); `detail = { strength: uniform(0) }`; `detailStrength(foamLevel, seaHeightM): number`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/sim/effects/detailNormals.test.ts
import { describe, expect, it } from 'vitest';
import { DETAIL_WAVES, detailStrength, minCrossingDeg } from './detailNormals';

describe('DETAIL_WAVES', () => {
    it('10 short waves whose directions cross at ≥ 25° pairwise (no straight lines)', () => {
        expect(DETAIL_WAVES).toHaveLength(10);
        expect(minCrossingDeg(DETAIL_WAVES)).toBeGreaterThanOrEqual(25);
        for (const w of DETAIL_WAVES) expect(w.wavelength).toBeLessThan(3);
    });
});

describe('detailStrength', () => {
    it('is off with foam level 0, grows with the sea state, capped', () => {
        expect(detailStrength(0, 1)).toBe(0);
        expect(detailStrength(1, 1)).toBeGreaterThan(detailStrength(1, 0));
        expect(detailStrength(1, 10)).toBeLessThanOrEqual(1);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/detailNormals`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/effects/detailNormals.ts
// Visual-only short-crested detail: 10 short gravity waves in two layers of 5 whose directions
// spread over the circle, so the surface lighting never reads as straight parallel lines. Slopes
// only (normals), strength by the foam/wake level and the sea state.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { cos, float, uniform, vec2 } from 'three/tsl';

export const DETAIL_WAVES = [
    { dirDeg: 0, wavelength: 2.3, amp: 0.012 }, { dirDeg: 72, wavelength: 1.9, amp: 0.010 },
    { dirDeg: 144, wavelength: 2.1, amp: 0.011 }, { dirDeg: 216, wavelength: 1.7, amp: 0.009 },
    { dirDeg: 288, wavelength: 2.0, amp: 0.010 }, { dirDeg: 36, wavelength: 0.9, amp: 0.004 },
    { dirDeg: 108, wavelength: 0.75, amp: 0.0035 }, { dirDeg: 180, wavelength: 0.85, amp: 0.004 },
    { dirDeg: 252, wavelength: 0.7, amp: 0.003 }, { dirDeg: 324, wavelength: 0.8, amp: 0.0035 },
] as const;

export function minCrossingDeg(waves: readonly { dirDeg: number }[]): number {
    let m = 180;
    for (let i = 0; i < waves.length; i++) for (let j = i + 1; j < waves.length; j++) {
        const d = Math.abs(((waves[i].dirDeg - waves[j].dirDeg + 540) % 360) - 180);
        m = Math.min(m, d);
    }
    return m;
}

export const detailStrength = (foamLevel: number, seaHeightM: number): number =>
    foamLevel === 0 ? 0 : Math.min(1, foamLevel * (0.5 + Math.min(seaHeightM, 1.5) / 1.5 * 0.5));

export const detail = { strength: uniform(0) };

const G = 9.81;
/** Σ slope (∂h/∂x, ∂h/∂z) of the detail waves at world xz, time t. */
export const detailSlope = (xz: any, t: any): any => {
    let s: any = vec2(0, 0);
    for (const w of DETAIL_WAVES) {
        const k = (2 * Math.PI) / w.wavelength, om = Math.sqrt(G * k);
        const dx = Math.cos((w.dirDeg * Math.PI) / 180), dz = Math.sin((w.dirDeg * Math.PI) / 180);
        const phase = xz.x.mul(k * dx).add(xz.y.mul(k * dz)).sub(t.mul(om));
        s = s.add(vec2(dx, dz).mul(cos(phase).mul(-w.amp * k)));
    }
    return s.mul(detail.strength).mul(float(1));
};
```

(The minimum pairwise crossing of this table is 36°; the test asks ≥ 25°.)

`Water.svelte` (Atmosphere): in the normal, `const ds = detailSlope(xz, u_ripple_time).mul(rippleFade).mul(u_atmosphere);` added as `vec3(ds.x.negate(), 0, ds.y.negate())` before the wake term. `WaterEffects.svelte`: `detail.strength.value = detailStrength(levels.foam, $sea.heightM)`.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects/detailNormals`
Expected: PASS.

- [ ] **Step 5: Visual check**

Restart; with the sim's swell: the reflections break up into cross-hatched short crests; straight lines softened (not removed — geometry is the sim's); foam level 0 → today's look.

- [ ] **Step 6: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/effects/detailNormals.ts src/lib/sim/effects/detailNormals.test.ts src/lib/sim/effects/waterHooks.ts src/lib/sim/components/Water.svelte src/lib/sim/components/WaterEffects.svelte && git commit -m "water: multi-direction detail normals (visual-only short crests, by foam level and sea state)"
```

---

### Task 7: Spray

**Files:**
- Create: `src/lib/sim/effects/sprayMath.ts`, `src/lib/sim/effects/sprayMath.test.ts`, `src/lib/sim/effects/spray.ts`
- Modify: `src/lib/sim/components/WaterEffects.svelte`

**Interfaces:**
- Consumes: `Emitter[]` (Task 5), `WakeField.depositBuffer` (Task 5), `waveSurface` (Task 1), `effectiveLevels` (Task 2), `renderQuality`.
- Produces: `froudeRamp(frc)`; `sprayRate(e: { flowSpeed; chord; thickness }): number` (kg/s, Chapman × ramp); `spawnCount(rate, dt, mRep, carry) → { count, carry }`; `slotIsNew(k, head, count, slots): boolean`; `SPRAY_BUDGET: Record<QualityLevel, number>`; `class Spray { readonly object: Sprite; update(renderer, emitters, dt, level): void; dispose(): void }`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/sim/effects/sprayMath.test.ts
import { describe, expect, it } from 'vitest';
import { SPRAY_BUDGET, froudeRamp, slotIsNew, spawnCount, sprayRate } from './sprayMath';

describe('froudeRamp', () => {
    it('0 below chord Froude 1, 1 above 3, smooth between', () => {
        expect(froudeRamp(0.5)).toBe(0);
        expect(froudeRamp(4)).toBe(1);
        expect(froudeRamp(2)).toBeCloseTo(0.5, 6);
    });
});

describe('sprayRate', () => {
    it('follows Chapman: ∝ (t/c)·Fr_c·ρ·U·t², zero at rest', () => {
        const e = { flowSpeed: 10, chord: 0.2, thickness: 0.024 };
        const g = 9.81, frc = 10 / Math.sqrt(g * 0.2);
        expect(sprayRate(e)).toBeCloseTo(0.37 * (0.024 / 0.2) * frc * 1000 * 10 * 0.024 ** 2, 6);
        expect(sprayRate({ ...e, flowSpeed: 0 })).toBe(0);
        expect(sprayRate({ ...e, thickness: 0 })).toBe(0);
    });
    it('doubles faster than linearly with speed (Fr_c and U)', () => {
        const e = { chord: 0.2, thickness: 0.024 };
        expect(sprayRate({ ...e, flowSpeed: 12 })).toBeGreaterThan(sprayRate({ ...e, flowSpeed: 6 }) * 3);
    });
});

describe('spawnCount', () => {
    it('carries the fractional remainder', () => {
        expect(spawnCount(10, 0.016, 0.1, 0)).toEqual({ count: 1, carry: expect.closeTo(0.6, 6) });
        expect(spawnCount(10, 0.016, 0.1, 0.6).count).toBe(2);
        expect(spawnCount(0, 0.016, 0.1, 0.3)).toEqual({ count: 0, carry: 0.3 });
    });
});

describe('slotIsNew', () => {
    it('marks count slots from the head, wrapping the ring', () => {
        expect([0, 1, 2, 3, 4, 5, 6, 7].map((k) => slotIsNew(k, 6, 3, 8))).toEqual([true, false, false, false, false, false, true, true]);
    });
});

describe('SPRAY_BUDGET', () => {
    it('none on Low, more on High', () => {
        expect(SPRAY_BUDGET.low).toBe(0);
        expect(SPRAY_BUDGET.high).toBeGreaterThan(SPRAY_BUDGET.medium);
    });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npx vitest run src/lib/sim/effects/sprayMath`
Expected: FAIL — module not found.

- [ ] **Step 3: Implement the maths**

```ts
// src/lib/sim/effects/sprayMath.ts
// Strut spray rates (Chapman 1971, NUC TP 251: ṁ = C_M·ρ·U·t², C_M ≈ 0.37·(t/c)·Fr_c, a scaling
// law refitted from the tabulated data), ramped in over chord Froude 1–3; spawn counts with the
// fractional carry; emitter ring slots.
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

const G = 9.81, RHO = 1000;
export const SPRAY_BUDGET: Record<QualityLevel, number> = { low: 0, medium: 16384, high: 49152 };
export const MAX_EMITTERS = 8;

export function froudeRamp(frc: number): number {
    const x = Math.min(1, Math.max(0, (frc - 1) / 2));
    return x * x * (3 - 2 * x);
}

export function sprayRate({ flowSpeed: u, chord: c, thickness: t }: { flowSpeed: number; chord: number; thickness: number }): number {
    if (!(u > 0) || !(t > 0) || !(c > 0)) return 0;
    const frc = u / Math.sqrt(G * c);
    return 0.37 * (t / c) * frc * RHO * u * t * t * froudeRamp(frc);
}

export function spawnCount(rate: number, dt: number, mRep: number, carry: number): { count: number; carry: number } {
    const n = (rate * dt) / mRep + carry;
    const count = Math.floor(n);
    return { count, carry: n - count };
}

export const slotIsNew = (k: number, head: number, count: number, slots: number): boolean =>
    ((k - head) % slots + slots) % slots < count;
```

- [ ] **Step 4: Run the maths tests**

Run: `npx vitest run src/lib/sim/effects/sprayMath`
Expected: PASS.

- [ ] **Step 5: Implement the GPU spray**

```ts
// src/lib/sim/effects/spray.ts
// GPU spray: one fixed particle buffer, a ring of slots per emitter (deterministic hash spawn, no
// atomics for allocation), one compute pass: spawn (strut sheet launch: ≈ 0.8·U_c relative, up/aft
// 20° ± 6°, ±10° splay to the pressure side, along the wetted band), gravity + quadratic drag
// against the apparent wind (droplets fall, mist lingers), kill on the exact surface with a foam
// deposit into the wake grid. Drawn as camera-facing sprites stretched along the screen velocity,
// lit with a forward-scattering bias, premultiplied, no depth write.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector4 } from 'three';
import { Sprite, SpriteNodeMaterial, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, atan, atomicAdd, cameraProjectionMatrix, cameraViewMatrix, cos, float, hash, instanceIndex, instancedArray, int,
    max, mix, normalize, select, sin, smoothstep, uint, uniform, uniformArray, vec2, vec3, vec4,
} from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { GRID_N } from './wakeGrid';
import { wake } from './waterHooks';
import { MAX_EMITTERS, spawnCount, sprayRate } from './sprayMath';
import type { Emitter } from './emitters';

const M_REP = 0.004;               // kg represented by one particle (LOD knob)
const MIST_FRACTION = 0.15;
const DEG = Math.PI / 180;

export class Spray {
    readonly object: Sprite;
    private readonly count: number;
    private readonly slots: number;
    private readonly pos: any;      // vec4(xyz, age)
    private readonly vel: any;      // vec4(xyz, life; ≤ 0 = dead)
    private readonly u: any;
    private readonly heads = new Array(MAX_EMITTERS).fill(0);
    private readonly carry = new Array(MAX_EMITTERS).fill(0);
    private readonly kernel: any;
    private tick = 0;

    constructor(count: number, depositBuffer: any) {
        this.count = count;
        this.slots = Math.floor(count / MAX_EMITTERS);
        this.pos = instancedArray(count, 'vec4');
        this.vel = instancedArray(count, 'vec4');
        const E = () => uniformArray(Array.from({ length: MAX_EMITTERS }, () => new Vector4()), 'vec4');
        this.u = {
            dt: uniform(0), tick: uniform(0, 'uint'), level: uniform(0),
            e0: E(),   // point xyz, U_c
            e1: E(),   // chord dir (downstream) xyz, chord
            e2: E(),   // side dir xyz, leeway
            e3: E(),   // span dir xyz, thickness
            e4: E(),   // point velocity xyz, 0
            ring: E(), // head, count, 0, 0
        };
        this.kernel = this.build(depositBuffer);
        this.object = this.buildSprite();
    }

    private build(deposit: any): any {
        const u = this.u, S = this.slots;
        return Fn(() => {
            const i = instanceIndex;
            const e = int(i.div(S)), k = i.mod(S);
            const p: any = this.pos.element(i), v: any = this.vel.element(i);
            const ring: any = u.ring.element(e);
            const head = uint(ring.x), n = uint(ring.y);
            const isNew = k.add(uint(S)).sub(head).mod(uint(S)).lessThan(n).and(e.lessThan(MAX_EMITTERS));
            If(isNew, () => {
                const seed = i.add(u.tick.mul(7919));
                const r = (s: number) => hash(seed.add(s * 104729));
                const e0: any = u.e0.element(e), e1: any = u.e1.element(e), e2: any = u.e2.element(e), e3: any = u.e3.element(e), e4: any = u.e4.element(e);
                const chordDir = e1.xyz, side = e2.xyz, spanDir = e3.xyz;
                const up = select(spanDir.y.lessThan(0), spanDir.negate(), spanDir);
                // Wetted band: waterline → ½ chord above, weighted low; at the trailing edge.
                const band = r(1).mul(r(1)).mul(e1.w.mul(0.5));
                const start = e0.xyz.add(up.mul(band)).add(chordDir.mul(e1.w.mul(0.5)));
                const theta = float(20 * DEG).add(r(2).mul(2).sub(1).mul(6 * DEG));
                const splay = r(3).mul(2).sub(1).mul(10 * DEG).add(e2.w.mul(0.3));
                const dir = normalize(chordDir.mul(cos(theta)).add(up.mul(sin(theta))).add(side.mul(sin(splay))));
                const speed = e0.w.mul(0.8).mul(r(4).mul(0.2).add(0.9));
                const mist = r(5).lessThan(MIST_FRACTION);
                p.assign(vec4(start, 0));
                v.assign(vec4(e4.xyz.add(dir.mul(speed)), select(mist, float(2.5), float(1.2)).mul(r(6).mul(0.5).add(0.75))));
            }).ElseIf(v.w.greaterThan(0).and(p.w.lessThan(v.w)), () => {
                const mist = v.w.greaterThan(1.6);
                const drag = select(mist, float(1.2), float(0.04));
                const vel = v.xyz.toVar();
                vel.addAssign(vec3(0, -9.81, 0).sub(vel.mul(vel.length()).mul(drag)).mul(u.dt));
                const np = p.xyz.add(vel.mul(u.dt));
                p.assign(vec4(np, p.w.add(u.dt)));
                v.assign(vec4(vel, v.w));
                If(np.y.lessThan(waveSurface(np.xz).x), () => {
                    v.assign(vec4(vel, 0));
                    const extent = wake.dx.mul(GRID_N);
                    const t = np.xz.div(extent).fract().mul(GRID_N).floor();
                    atomicAdd(deposit.element(int(t.y).mul(GRID_N).add(int(t.x))), uint(select(mist, float(0), float(40))));
                });
            }).Else(() => {
                v.assign(vec4(v.xyz, 0));
            });
        })().compute(this.count);
    }

    private buildSprite(): Sprite {
        const m = new SpriteNodeMaterial({ transparent: true, depthWrite: false });
        const p: any = this.pos.toAttribute(), v: any = this.vel.toAttribute();
        const alive = v.w.greaterThan(0).and(p.w.lessThan(v.w));
        const mist = v.w.greaterThan(1.6);
        m.positionNode = p.xyz;
        // Stretch along the screen-space velocity (motion-blur look).
        const vs: any = cameraProjectionMatrix.mul(cameraViewMatrix).mul(vec4(v.xyz, 0));
        m.rotationNode = atan(vs.y, vs.x);
        const size = select(mist, float(0.35), float(0.025)).mul(this.u.level.mul(0.5).add(0.5));
        const stretch = select(mist, float(1), v.xyz.length().mul(0.02).add(1).min(6));
        m.scaleNode = vec2(size.mul(stretch), size).mul(select(alive, float(1), float(0)));
        const fadeIn = smoothstep(0, 0.05, p.w), fadeOut = smoothstep(v.w, v.w.mul(0.6), p.w);
        const alpha = select(mist, float(0.12), float(0.8)).mul(fadeIn).mul(fadeOut);
        m.colorNode = vec4(vec3(0.95, 0.97, 1.0).mul(alpha), alpha);
        m.premultipliedAlpha = true;
        m.lights = true;
        const s = new Sprite(m);
        s.count = this.count;
        s.frustumCulled = false;
        s.renderOrder = 10;
        return s;
    }

    update(renderer: WebGPURenderer, emitters: readonly Emitter[], dt: number, level: number): void {
        const u = this.u;
        u.dt.value = dt;
        u.tick.value = ++this.tick;
        u.level.value = level;
        for (let k = 0; k < MAX_EMITTERS; k++) {
            const e = emitters[k];
            if (!e || level === 0) { u.ring.array[k].set(this.heads[k], 0, 0, 0); continue; }
            const { count, carry } = spawnCount(sprayRate(e) * level, dt, M_REP, this.carry[k]);
            this.carry[k] = carry;
            const n = Math.min(count, this.slots);
            u.ring.array[k].set(this.heads[k], n, 0, 0);
            this.heads[k] = (this.heads[k] + n) % this.slots;
            u.e0.array[k].set(e.point.x, e.point.y, e.point.z, e.flowSpeed);
            u.e1.array[k].set(e.chordDir.x, e.chordDir.y, e.chordDir.z, e.chord);
            u.e2.array[k].set(e.sideDir.x, e.sideDir.y, e.sideDir.z, e.leeway);
            u.e3.array[k].set(e.spanDir.x, e.spanDir.y, e.spanDir.z, e.thickness);
            u.e4.array[k].set(e.pointVelocity.x, e.pointVelocity.y, e.pointVelocity.z, 0);
        }
        renderer.compute(this.kernel);
    }

    dispose(): void {
        this.object.removeFromParent();
        (this.object.material as SpriteNodeMaterial).dispose();
        this.kernel.dispose?.();
    }
}

```

`WaterEffects.svelte`: when `SPRAY_BUDGET[quality] > 0`, `const spray = new Spray(SPRAY_BUDGET[quality], wakeField.depositBuffer)` (rebuild on a quality change), `scene.add(spray.object)`, and in the effects task after the wake step: `spray.object.visible = levels.spray > 0; if (levels.spray > 0) runSpray()` with `const runSpray = guardLayer('spray', () => spray.update(renderer, frame.list, frame.dt, frame.spray), drop)` created once alongside `runWake`; dispose on destroy.

- [ ] **Step 6: Run the tests**

Run: `npx vitest run`
Expected: all PASS.

- [ ] **Step 7: Visual + performance checks**

Restart. With the sim foiling: spray sheets leave the struts / rudders up and aft, hang behind as the boat sails out of them, droplets fall back and add foam where they land, mist lingers; nothing at rest or below Fr_c ≈ 1; spray 0 or master 0 → none; Medium vs High density. Frame time (`steps-perf.cjs`) on High ≤ 1.5 ms above the plan's BASE with everything at 1.

- [ ] **Step 8: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add src/lib/sim/effects/sprayMath.ts src/lib/sim/effects/sprayMath.test.ts src/lib/sim/effects/spray.ts src/lib/sim/components/WaterEffects.svelte && git commit -m "water: GPU strut spray (Chapman-scaled rates, sheet launch from the contact lines, drag, surface kill with foam deposit, stretched lit sprites) by the spray level"
```

---

### Task 8: README and final review

**Files:**
- Modify: `README.md` (ROS viewer section: the water & effects controls, inspect vs realistic, water types, seabed, wake / foam, spray; the swell's parallel crests come from the simulator's unidirectional spectrum)

- [ ] **Step 1:** Add the paragraph; `npx vitest run` → all PASS.
- [ ] **Step 2: Commit**

```bash
test "$(git branch --show-current)" = beauty && git add README.md && git commit -m "README: water & effects (levels, water types, seabed, wake / foam, detail normals, spray)"
```

- [ ] **Step 3:** Final whole-branch review (fresh reviewer, most capable model) over BASE..HEAD with the Review Focus list; fix pass per executing-plans.
