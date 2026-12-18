# Volumetric Clouds (sub-project 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Volumetric fair-weather cumulus + a 2D cirrus layer in the `/viewer` sky, drifting with the sea's wind direction, included in the environment bake (re-baked periodically), casting moving cloud shadows on water, hull and foils, controlled from the Environment card.

**Architecture:** Pure, tested decision modules (`clouds/params.ts`, `clouds/wind.ts`, `skyControl.ts` bake scheduler + sized baker, environment store fields). A TSL cloud runtime (`clouds/noise.ts` periodic Perlin/Worley written once by compute into `Storage3DTexture`s; `clouds/field.ts` density + cloud shadow; `clouds/CloudSky.ts` a `SkyMesh` subclass that composites cirrus + ray-marched cumulus over the atmosphere). `Scene.svelte` owns the uniforms' updates, wind drift and bake scheduling; materials get `receivedShadowNode = shadow × cloudShadow(positionWorld)`.

**Tech Stack:** three 0.186.1 (`three/webgpu`: `Storage3DTexture`, `MeshPhysicalNodeMaterial`, `PMREMGenerator`; `three/tsl`: `Fn`, `Loop`, `If`, `Break`, `textureStore`, `texture3D`, `instanceIndex`, `screenCoordinate`), Threlte 8, Svelte 5, vitest.

**Spec:** `docs/superpowers/specs/2026-09-25-volumetric-clouds-design.md`

## Global Constraints

- Water displacement untouched (surface-exactness rule).
- Cumulus slab 1500–2800 m, max ray distance 30 km; cirrus plane 8000 m.
- Drift `CLOUD_DRIFT_MPS = 15` along `windDirection(sea)`: sea `directionDeg` when `sea.model !== 'none'`, else `DEFAULT_WIND_DIR_DEG = 60`; three axes (x = E, z = −N).
- Presets `'clear' | 'cumulus' | 'cumulus-cirrus' | 'cirrus'`, default `'cumulus-cirrus'`; `cloudCoverage` 0…1 default 0.45.
- Quality: steps 0/32/64, lightSteps 0/4/6 for Low/Medium/High; Low is not volumetric (SkyMesh 2D clouds at the same coverage when cumulus is on).
- Env bake: 200 ms debounce on sun/cloud changes; every `CLOUD_REBAKE_S = 15` s while any cloud layer is on; ≤ 1 pending; PMREM size 128 (Low/Medium) / 256 (High); worst frame during a periodic bake ≤ 20 ms (else lower size or lengthen interval, record the choice).
- Quality switches change uniforms only (no material rebuilds).
- Storage persistence via try/catch; stored environments from sub-project 1 (no cloud fields) keep their sun/exposure values.
- svelte-autofixer clean on changed `.svelte`; `npm run check` no errors beyond the 7 pre-existing; `npx vitest run` green; `npm run build` ok.
- Visual checks use the scratchpad WebGPU tool: `HEADFUL=1 node <scratchpad>/shoot.cjs <prefix> [steps.cjs]` (Chrome with `--ignore-gpu-blocklist` on localhost; the devtools-MCP Chrome has no WebGPU adapter). Sim: `cd ../fcs-sandbox2 && pixi run -e ros ros-view vessel:=minipoc`; dev: `npm run dev -- --port 5173`.
- npm (not bun); `rtk` absent. Commit trailers:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb
  ```

## Review Focus

1. Stored environment from sub-project 1 (no `clouds` / `cloudCoverage`) → sun/exposure kept, cloud fields defaulted. Test in Task 2.
2. Sea goes calm / model `none` / NaN direction → drift falls back to 60°, no NaN offsets. Test in Task 1.
3. Quality switch Low↔High while cloudy → no shader rebuild hitch (uniform-only), PMREM target replaced once on size change. Test (baker size) in Task 3; hitch measured in Task 7.
4. Sun below horizon or clear preset → cloud shadow exactly 1 (no darkening). Covered by the shader branch; verified visually in Task 6 (sunset + clear screenshots).
5. Periodic bake while a debounced bake is pending or in flight → never two bakes at once. Test in Task 3.

---

### Task 1: Cloud parameters + wind direction (pure)

**Files:**
- Create: `src/lib/sim/clouds/params.ts`, `src/lib/sim/clouds/params.test.ts`
- Create: `src/lib/sim/clouds/wind.ts`, `src/lib/sim/clouds/wind.test.ts`

**Interfaces:**
- Produces:
  - `type CloudPreset = 'clear' | 'cumulus' | 'cumulus-cirrus' | 'cirrus'`; `CLOUD_PRESETS: CloudPreset[]`
  - `interface CloudParams { cumulus: boolean; cirrus: boolean; coverage: number; volumetric: boolean; steps: number; lightSteps: number }`
  - `cloudParams(preset: CloudPreset, coverage: number, quality: QualityLevel): CloudParams`
  - `DEFAULT_WIND_DIR_DEG = 60`, `CLOUD_DRIFT_MPS = 15`
  - `windDirection(sea: { model: string; directionDeg: number }): [number, number, number]` (three-space unit vector, y = 0)

- [ ] **Step 1: Write the failing tests**

```ts
// src/lib/sim/clouds/params.test.ts
import { describe, expect, it } from 'vitest';
import { cloudParams } from './params';

describe('cloudParams', () => {
    it('maps presets to layers', () => {
        expect(cloudParams('clear', 0.45, 'high')).toMatchObject({ cumulus: false, cirrus: false });
        expect(cloudParams('cumulus', 0.45, 'high')).toMatchObject({ cumulus: true, cirrus: false });
        expect(cloudParams('cumulus-cirrus', 0.45, 'high')).toMatchObject({ cumulus: true, cirrus: true });
        expect(cloudParams('cirrus', 0.45, 'high')).toMatchObject({ cumulus: false, cirrus: true });
    });
    it('scales ray-march steps with quality; Low is not volumetric', () => {
        expect(cloudParams('cumulus', 0.5, 'low')).toMatchObject({ volumetric: false, steps: 0, lightSteps: 0 });
        expect(cloudParams('cumulus', 0.5, 'medium')).toMatchObject({ volumetric: true, steps: 32, lightSteps: 4 });
        expect(cloudParams('cumulus', 0.5, 'high')).toMatchObject({ volumetric: true, steps: 64, lightSteps: 6 });
    });
    it('clamps coverage to 0…1 and reports 0 when there is no cumulus', () => {
        expect(cloudParams('cumulus', 1.7, 'medium').coverage).toBe(1);
        expect(cloudParams('cumulus', -0.2, 'medium').coverage).toBe(0);
        expect(cloudParams('cirrus', 0.6, 'medium').coverage).toBe(0);
    });
});
```

```ts
// src/lib/sim/clouds/wind.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_WIND_DIR_DEG, windDirection } from './wind';

describe('windDirection', () => {
    it('follows the sea direction (NED degrees, toward) in three space (x = E, z = −N)', () => {
        const [nx, ny, nz] = windDirection({ model: 'jonswap', directionDeg: 0 });
        expect(nx).toBeCloseTo(0); expect(ny).toBe(0); expect(nz).toBeCloseTo(-1);   // toward north
        const [ex, , ez] = windDirection({ model: 'jonswap', directionDeg: 90 });
        expect(ex).toBeCloseTo(1); expect(ez).toBeCloseTo(0);                       // toward east
    });
    it('falls back to the default direction for a calm or invalid sea', () => {
        const d = windDirection({ model: 'jonswap', directionDeg: DEFAULT_WIND_DIR_DEG });
        expect(windDirection({ model: 'none', directionDeg: 0 })).toEqual(d);
        expect(windDirection({ model: 'jonswap', directionDeg: Number.NaN })).toEqual(d);
    });
});
```

- [ ] **Step 2: Run** — `npx vitest run src/lib/sim/clouds` — Expected: FAIL (modules missing).

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/clouds/params.ts
// Cloud preset × quality → what the sky and shadow shaders draw.

import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export type CloudPreset = 'clear' | 'cumulus' | 'cumulus-cirrus' | 'cirrus';
export const CLOUD_PRESETS: CloudPreset[] = ['clear', 'cumulus', 'cumulus-cirrus', 'cirrus'];

export interface CloudParams {
    cumulus: boolean;
    cirrus: boolean;
    /** Cumulus coverage 0…1 (0 when there is no cumulus). */
    coverage: number;
    /** Ray-marched cumulus; false = SkyMesh's 2D clouds stand in (Low). */
    volumetric: boolean;
    steps: number;
    lightSteps: number;
}

const MARCH: Record<QualityLevel, { steps: number; lightSteps: number }> = {
    low: { steps: 0, lightSteps: 0 },
    medium: { steps: 32, lightSteps: 4 },
    high: { steps: 64, lightSteps: 6 },
};

export function cloudParams(preset: CloudPreset, coverage: number, quality: QualityLevel): CloudParams {
    const cumulus = preset === 'cumulus' || preset === 'cumulus-cirrus';
    const cirrus = preset === 'cirrus' || preset === 'cumulus-cirrus';
    return {
        cumulus,
        cirrus,
        coverage: cumulus ? Math.min(1, Math.max(0, coverage)) : 0,
        volumetric: quality !== 'low',
        ...MARCH[quality],
    };
}
```

```ts
// src/lib/sim/clouds/wind.ts
// Cloud drift direction: the sea's propagation direction when a sea is set (a wind sea travels
// with the wind), else a fixed default. NED degrees → three space (x = E, z = −N).

export const DEFAULT_WIND_DIR_DEG = 60;
export const CLOUD_DRIFT_MPS = 15;

export function windDirection(sea: { model: string; directionDeg: number }): [number, number, number] {
    const deg = sea.model !== 'none' && Number.isFinite(sea.directionDeg) ? sea.directionDeg : DEFAULT_WIND_DIR_DEG;
    const r = (deg * Math.PI) / 180;
    return [Math.sin(r), 0, -Math.cos(r)];
}
```

- [ ] **Step 4: Run** — Expected: PASS (5). Full suite green.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/clouds/params.ts src/lib/sim/clouds/params.test.ts src/lib/sim/clouds/wind.ts src/lib/sim/clouds/wind.test.ts
git commit -m "clouds: preset × quality parameters and drift direction from the sea (calm fallback)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: Environment store cloud fields + card controls

**Files:**
- Modify: `src/lib/sim/stores/environment.ts`, `src/lib/sim/stores/environment.test.ts`
- Modify: `src/lib/components/EnvironmentCard.svelte`

**Interfaces:**
- Consumes: `CloudPreset`, `CLOUD_PRESETS` (Task 1).
- Produces: `EnvironmentState` gains `clouds: CloudPreset` and `cloudCoverage: number`; `DEFAULT_CLOUDS = 'cumulus-cirrus'`, `DEFAULT_CLOUD_COVERAGE = 0.45`; store methods `setClouds(p: CloudPreset)`, `setCloudCoverage(x: number)`.

- [ ] **Step 1: Failing tests** — append to `environment.test.ts`:

```ts
describe('parseEnvironment cloud fields', () => {
    it('keeps a sub-project-1 environment (no cloud fields) and defaults the clouds', () => {
        const got = parseEnvironment(JSON.stringify({ preset: 'golden', sunElevationDeg: 6, sunAzimuthDeg: 250, exposure: 1.3 }));
        expect(got).toEqual({
            preset: 'golden', sunElevationDeg: 6, sunAzimuthDeg: 250, exposure: 1.3,
            clouds: 'cumulus-cirrus', cloudCoverage: 0.45,
        });
    });
    it('validates the preset and clamps coverage', () => {
        const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
        expect(parseEnvironment(JSON.stringify({ ...base, clouds: 'storm', cloudCoverage: 3 })))
            .toMatchObject({ clouds: 'cumulus-cirrus', cloudCoverage: 1 });
        expect(parseEnvironment(JSON.stringify({ ...base, clouds: 'cirrus', cloudCoverage: 'x' })))
            .toMatchObject({ clouds: 'cirrus', cloudCoverage: 0.45 });
    });
});
```

- [ ] **Step 2: Run** — `npx vitest run src/lib/sim/stores/environment.test.ts` — Expected: FAIL (fields missing).

- [ ] **Step 3: Implement** in `environment.ts`:
  - `import { CLOUD_PRESETS, type CloudPreset } from '$lib/sim/clouds/params';`
  - `EnvironmentState` add `clouds: CloudPreset; cloudCoverage: number;`
  - `export const DEFAULT_CLOUDS: CloudPreset = 'cumulus-cirrus'; export const DEFAULT_CLOUD_COVERAGE = 0.45;` and add both to `DEFAULT_ENVIRONMENT`.
  - In `parseEnvironment`, after building the sun/exposure fields:

```ts
    const { clouds, cloudCoverage } = v as { clouds?: unknown; cloudCoverage?: unknown };
    const cloudsOk = typeof clouds === 'string' && (CLOUD_PRESETS as string[]).includes(clouds);
    const coverageOk = typeof cloudCoverage === 'number' && Number.isFinite(cloudCoverage);
    return {
        preset: …, sunElevationDeg: …, sunAzimuthDeg: …, exposure: …,          // unchanged
        clouds: cloudsOk ? (clouds as CloudPreset) : DEFAULT_CLOUDS,
        cloudCoverage: coverageOk ? clamp(cloudCoverage as number, 0, 1) : DEFAULT_CLOUD_COVERAGE,
    };
```

  - Store methods:

```ts
        setClouds(p: CloudPreset) {
            store.update((s) => ({ ...s, clouds: p }));
        },
        setCloudCoverage(x: number) {
            store.update((s) => ({ ...s, cloudCoverage: clamp(x, 0, 1) }));
        },
```

  Update the existing test `'clamps out-of-range values and keeps valid ones'` expectation to include `clouds: 'cumulus-cirrus', cloudCoverage: 0.45` (the fields are defaulted when absent).

- [ ] **Step 4: Card** — in `EnvironmentCard.svelte` import `CLOUD_PRESETS` and add after the exposure slider (before render quality):

```svelte
        <div class="space-y-1">
            <span>clouds</span>
            <div class="flex flex-wrap gap-1">
                {#each CLOUD_PRESETS as c (c)}
                    <button type="button" class={chip($environment.clouds === c)} onclick={() => environment.setClouds(c)}>{c.replace('-', ' + ')}</button>
                {/each}
            </div>
        </div>
        <label class="block space-y-1">
            <span class="flex justify-between"><span>cloud coverage</span><span class="font-mono">{Math.round($environment.cloudCoverage * 100)}%</span></span>
            <input class="w-full" type="range" min="0" max="1" step="0.01" value={$environment.cloudCoverage}
                oninput={(e) => environment.setCloudCoverage(value(e))} />
        </label>
```

- [ ] **Step 5: Verify** — vitest green; autofixer on the card; `npm run check`.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/stores/environment.ts src/lib/sim/stores/environment.test.ts src/lib/components/EnvironmentCard.svelte
git commit -m "environment: cloud preset + coverage (persisted, sub-project-1 storage kept), Environment card controls

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Bake scheduler + sized baker

**Files:**
- Modify: `src/lib/sim/skyControl.ts`, `src/lib/sim/skyControl.test.ts`
- Modify: `src/lib/sim/components/Scene.svelte` (use the scheduler; no clouds yet)

**Interfaces:**
- Produces:
  - `createEnvBaker(pmrem)` → `bake(scene, size: number): T` (reuses the target while `size` is unchanged; disposes and re-allocates on a size change)
  - `createBakeScheduler(opts: { bake: () => Promise<void>; debounceMs: number; periodMs: number }): { change(): void; setPeriodic(on: boolean): void; dispose(): void }`
  - `needsRebake` is removed (the scheduler decides; Scene only calls `change()` when sun/cloud inputs change).

- [ ] **Step 1: Failing tests** — in `skyControl.test.ts`, replace the `needsRebake` describe with:

```ts
describe('createBakeScheduler', () => {
    const flush = () => new Promise((r) => setImmediate(r));

    it('debounces changes into one bake', async () => {
        vi.useFakeTimers();
        const bake = vi.fn(async () => {});
        const s = createBakeScheduler({ bake, debounceMs: 200, periodMs: 15000 });
        s.change(); s.change(); vi.advanceTimersByTime(199); s.change();
        vi.advanceTimersByTime(199);
        expect(bake).not.toHaveBeenCalled();
        vi.advanceTimersByTime(1);
        expect(bake).toHaveBeenCalledTimes(1);
        s.dispose();
        vi.useRealTimers();
    });

    it('bakes periodically only while periodic is on', () => {
        vi.useFakeTimers();
        const bake = vi.fn(async () => {});
        const s = createBakeScheduler({ bake, debounceMs: 200, periodMs: 15000 });
        vi.advanceTimersByTime(60000);
        expect(bake).not.toHaveBeenCalled();
        s.setPeriodic(true);
        vi.advanceTimersByTime(45000);
        expect(bake).toHaveBeenCalledTimes(3);
        s.setPeriodic(false);
        vi.advanceTimersByTime(45000);
        expect(bake).toHaveBeenCalledTimes(3);
        s.dispose();
        vi.useRealTimers();
    });

    it('never runs two bakes at once; a request during a bake runs once after it', async () => {
        let release!: () => void;
        const bake = vi.fn(() => new Promise<void>((r) => { release = r; }));
        vi.useFakeTimers();
        const s = createBakeScheduler({ bake, debounceMs: 10, periodMs: 100 });
        s.setPeriodic(true);
        s.change();
        vi.advanceTimersByTime(10);                         // bake #1 starts
        expect(bake).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(300);                        // periodic ticks while in flight
        s.change(); vi.advanceTimersByTime(10);
        expect(bake).toHaveBeenCalledTimes(1);
        vi.useRealTimers();
        release(); await flush(); await flush();
        expect(bake).toHaveBeenCalledTimes(2);              // exactly one follow-up
        s.dispose();
    });
});
```

and extend the baker test:

```ts
    it('re-allocates the target when the bake size changes', () => {
        const made: Array<{ texture: object; dispose: ReturnType<typeof vi.fn>; size: number }> = [];
        type Target = (typeof made)[number];
        const fromScene = vi.fn((_s: unknown, _g: number, _n: number, _f: number, o: { renderTarget: Target | null; size: number }) => {
            if (o.renderTarget) return o.renderTarget;
            const t = { texture: {}, dispose: vi.fn(), size: o.size };
            made.push(t);
            return t;
        });
        const baker = createEnvBaker<Target>({ fromScene });
        const a = baker.bake({}, 128);
        expect(baker.bake({}, 128)).toBe(a);
        const b = baker.bake({}, 256);
        expect(b).not.toBe(a);
        expect(a.dispose).toHaveBeenCalledTimes(1);
        expect(b.size).toBe(256);
    });
```

(Update the existing baker test's calls to `baker.bake(scene, 256)` and its `fromScene` option expectations to `{ renderTarget: null, size: 256 }` / `{ renderTarget: first, size: 256 }`; update the import line to `import { createBakeScheduler, createEnvBaker, sunDiscVisible } from './skyControl';`.)

- [ ] **Step 2: Run** — Expected: FAIL (`createBakeScheduler` missing, baker signature).

- [ ] **Step 3: Implement** in `skyControl.ts`: delete `SunKey`/`needsRebake`; change `PmremLike` options to `{ renderTarget: T | null; size: number }` and the baker to:

```ts
export function createEnvBaker<T extends { dispose(): void }>(pmrem: PmremLike<T>) {
    let target: T | null = null;
    let targetSize = 0;
    return {
        bake(scene: unknown, size: number): T {
            if (target && targetSize !== size) {
                target.dispose();
                target = null;
            }
            target = pmrem.fromScene(scene, 0, 0.1, 100, { renderTarget: target, size });
            targetSize = size;
            return target;
        },
        dispose() {
            target?.dispose();
            target = null;
        },
    };
}

/** Change-triggered (debounced) and periodic environment bakes; never two at once — a request
 *  arriving during a bake runs once after it. */
export function createBakeScheduler(opts: { bake: () => Promise<void>; debounceMs: number; periodMs: number }) {
    let debounce: ReturnType<typeof setTimeout> | null = null;
    let periodic: ReturnType<typeof setInterval> | null = null;
    let running = false;
    let again = false;
    let disposed = false;
    const run = () => {
        if (disposed) return;
        if (running) {
            again = true;
            return;
        }
        running = true;
        void opts.bake().finally(() => {
            running = false;
            if (again && !disposed) {
                again = false;
                run();
            }
        });
    };
    return {
        change() {
            if (debounce !== null) clearTimeout(debounce);
            debounce = setTimeout(() => {
                debounce = null;
                run();
            }, opts.debounceMs);
        },
        setPeriodic(on: boolean) {
            if (on && periodic === null) periodic = setInterval(() => { if (debounce === null) run(); }, opts.periodMs);
            if (!on && periodic !== null) {
                clearInterval(periodic);
                periodic = null;
            }
        },
        dispose() {
            disposed = true;
            if (debounce !== null) clearTimeout(debounce);
            if (periodic !== null) clearInterval(periodic);
        },
    };
}
```

- [ ] **Step 4: Scene uses the scheduler** — in `Scene.svelte`: import `createBakeScheduler` (drop `needsRebake`, `SunKey`); add `const PMREM_SIZE = { low: 128, medium: 128, high: 256 } as const;` and `const CLOUD_REBAKE_MS = 15000;`. Replace `bakeTimer`/`baked`/`bake(sun)` with:

```ts
    let pmremSize: number = PMREM_SIZE[get(renderQuality)];
    async function bake() {
        await gpu.init();
        if (destroyed) return;
        const at = sky.position.clone();
        sky.position.set(0, 0, 0);
        envScene.add(sky);                               // moves it out of `scene`
        const target = baker.bake(envScene, pmremSize);
        scene.add(sky);
        sky.position.copy(at);
        scene.environment = target.texture;              // same texture while the size holds
    }
    const scheduler = createBakeScheduler({ bake, debounceMs: BAKE_DEBOUNCE_MS, periodMs: CLOUD_REBAKE_MS });
```

  In the sun `$effect`, replace the two `bakeTimer` lines with `scheduler.change();`. Add:

```ts
    $effect(() => {
        const size = PMREM_SIZE[$renderQuality];
        if (size === pmremSize) return;
        pmremSize = size;
        scheduler.change();
    });
```

  (import `renderQuality` from the quality store and `get` from `svelte/store`). In `onDestroy` replace the `bakeTimer` clear with `scheduler.dispose();`.

- [ ] **Step 5: Verify** — vitest green; autofixer on `Scene.svelte`; `npm run check`; screenshot tool at noon + golden: lighting unchanged from sub-project 1; console clean.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/skyControl.ts src/lib/sim/skyControl.test.ts src/lib/sim/components/Scene.svelte
git commit -m "viewer: bake scheduler (debounced + periodic, never overlapping) and PMREM size per quality (target re-allocated only on size change)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Tiling cloud noise (compute)

**Files:**
- Create: `src/lib/sim/clouds/noise.ts`

**Interfaces:**
- Produces: `SHAPE_SIZE = 128`, `DETAIL_SIZE = 32`, `shapeTexture: Storage3DTexture` (R: Perlin-Worley shape, G: low-frequency Worley for coverage/cirrus, B: Worley fbm), `detailTexture: Storage3DTexture` (R: Worley fbm), `initCloudNoise(renderer: WebGPURenderer): void` (idempotent).

- [ ] **Step 1: Implement**

```ts
// src/lib/sim/clouds/noise.ts
// Tiling 3D cloud noise, generated once on the GPU. Periodic gradient (Perlin) and cellular
// (Worley) noise — lattice coordinates wrapped by the period — written by a compute pass into
// Storage3DTextures sampled with RepeatWrapping, so every octave's period divides the texture.

import { LinearFilter, RepeatWrapping, Storage3DTexture, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, Loop, clamp, dot, float, floor, fract, instanceIndex, min, mix, mod, sin, sqrt,
    textureStore, vec3, vec4,
} from 'three/tsl';

export const SHAPE_SIZE = 128;
export const DETAIL_SIZE = 32;

function makeTexture(n: number): Storage3DTexture {
    const t = new Storage3DTexture(n, n, n);
    t.wrapS = t.wrapT = t.wrapR = RepeatWrapping;
    t.minFilter = t.magFilter = LinearFilter;
    t.generateMipmaps = false;
    return t;
}

export const shapeTexture = makeTexture(SHAPE_SIZE);
export const detailTexture = makeTexture(DETAIL_SIZE);

// Integer lattice point → pseudo-random vec3 in [0, 1). Inputs stay small (≤ 64), where the
// sin hash is stable across GPUs.
const hash33 = Fn(([c]: [any]) => {
    const p = vec3(dot(c, vec3(127.1, 311.7, 74.7)), dot(c, vec3(269.5, 183.3, 246.1)), dot(c, vec3(113.5, 271.9, 124.6)));
    return fract(sin(p).mul(43758.5453123));
});

/** Periodic Worley: 1 − F1 distance, p in cells, period in cells. */
const worley = Fn(([p, period]: [any, any]) => {
    const cell = floor(p).toVar();
    const f = fract(p).toVar();
    const best = float(8).toVar();
    Loop(3, 3, 3, ({ i, j, k }: { i: any; j: any; k: any }) => {
        const o = vec3(float(i).sub(1), float(j).sub(1), float(k).sub(1));
        const feature = o.add(hash33(mod(cell.add(o), period))).sub(f);
        best.assign(min(best, dot(feature, feature)));
    });
    return float(1).sub(clamp(sqrt(best), 0, 1));
});

/** Periodic gradient noise ≈ [−1, 1]; p in cells, period in cells. */
const perlin = Fn(([p, period]: [any, any]) => {
    const i0 = floor(p).toVar();
    const f = fract(p).toVar();
    const u = f.mul(f).mul(f).mul(f.mul(f.mul(6).sub(15)).add(10)).toVar();
    const g = (x: number, y: number, z: number) => {
        const c = vec3(x, y, z);
        const grad = hash33(mod(i0.add(c), period)).mul(2).sub(1);
        return dot(grad, f.sub(c));
    };
    const x00 = mix(g(0, 0, 0), g(1, 0, 0), u.x);
    const x10 = mix(g(0, 1, 0), g(1, 1, 0), u.x);
    const x01 = mix(g(0, 0, 1), g(1, 0, 1), u.x);
    const x11 = mix(g(0, 1, 1), g(1, 1, 1), u.x);
    return mix(mix(x00, x10, u.y), mix(x01, x11, u.y), u.z).mul(1.6);
});

const worleyFbm = (uvw: any, base: number) =>
    worley(uvw.mul(base), float(base)).mul(0.625)
        .add(worley(uvw.mul(base * 2), float(base * 2)).mul(0.25))
        .add(worley(uvw.mul(base * 4), float(base * 4)).mul(0.125));

const perlinFbm = (uvw: any, base: number) =>
    perlin(uvw.mul(base), float(base)).mul(0.57)
        .add(perlin(uvw.mul(base * 2), float(base * 2)).mul(0.29))
        .add(perlin(uvw.mul(base * 4), float(base * 4)).mul(0.14));

function voxel(n: number) {
    const id = instanceIndex;
    const x = id.mod(n), y = id.div(n).mod(n), z = id.div(n * n);
    return { x, y, z, uvw: vec3(float(x), float(y), float(z)).add(0.5).div(n) };
}

const fillShape = Fn(() => {
    const { x, y, z, uvw } = voxel(SHAPE_SIZE);
    const p01 = clamp(perlinFbm(uvw, 4).mul(0.5).add(0.5), 0, 1);
    const wf = worleyFbm(uvw, 4);
    // Perlin-Worley: remap(perlin, wf − 1, 1, 0, 1) — billowy cells with Perlin connectivity.
    const shape = clamp(p01.sub(wf).add(1).div(float(2).sub(wf)), 0, 1);
    const coverage = worley(uvw.mul(2), float(2));
    textureStore(shapeTexture, vec3(x, y, z), vec4(shape, coverage, wf, 1));
});

const fillDetail = Fn(() => {
    const { x, y, z, uvw } = voxel(DETAIL_SIZE);
    textureStore(detailTexture, vec3(x, y, z), vec4(worleyFbm(uvw, 2), 0, 0, 1));
});

const shapeCompute = fillShape().compute(SHAPE_SIZE ** 3).setName('cloudShapeNoise');
const detailCompute = fillDetail().compute(DETAIL_SIZE ** 3).setName('cloudDetailNoise');

let generated = false;

/** Fill both textures once (call after `await renderer.init()`). */
export function initCloudNoise(renderer: WebGPURenderer): void {
    if (generated) return;
    renderer.compute(shapeCompute);
    renderer.compute(detailCompute);
    generated = true;
}
```

- [ ] **Step 2: Temporary debug view** — to verify the texture before the sky uses it, temporarily add to `Scene.svelte` (after `scene.add(sky)`):

```ts
    // TEMP noise check (removed before commit)
    import('$lib/sim/clouds/noise').then(async ({ shapeTexture, initCloudNoise }) => {
        await gpu.init();
        initCloudNoise(gpu);
        const { MeshBasicNodeMaterial, Mesh, PlaneGeometry } = await import('three/webgpu');
        const { texture3D, uv, vec3: v3 } = await import('three/tsl');
        const m = new MeshBasicNodeMaterial();
        m.colorNode = texture3D(shapeTexture, null, 0).sample(v3(uv().mul(2), 0.3)).rgb;   // 2×2 tiles
        const q = new Mesh(new PlaneGeometry(8, 8), m);
        q.position.set(0, 6, 0);
        scene.add(q);
    });
```

  Screenshot: expect billowy cells (R), large soft cells (G), cellular fbm (B) with **no seams** at the tile boundaries of the 2×2 repeat; console free of WebGPU validation errors. Measure generation time: wrap the two `renderer.compute` calls in `performance.now()` + `await renderer.computeAsync?.()`-free timing (log the wall time until the next frame) and record it. Remove the TEMP block.

- [ ] **Step 3: Verify + commit** — `npm run check` (noise.ts compiles), vitest green.

```bash
git add src/lib/sim/clouds/noise.ts
git commit -m "clouds: tiling 3D noise (periodic Perlin + Worley in TSL) generated once by compute into Storage3DTextures

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Cloud field + CloudSky (cumulus + cirrus) in the scene

**Files:**
- Create: `src/lib/sim/clouds/field.ts`, `src/lib/sim/clouds/CloudSky.ts`
- Modify: `src/lib/sim/components/Scene.svelte`

**Interfaces:**
- Consumes: `shapeTexture`, `detailTexture`, `initCloudNoise` (Task 4); `cloudParams` (Task 1); `windDirection`, `CLOUD_DRIFT_MPS` (Task 1); environment cloud fields (Task 2); `sunLight` (sub-project 1).
- Produces:
  - `cloudUniforms` (shared): `windOffset: vec3`, `coverage`, `cumulus` (0/1), `cirrus` (0/1), `volumetric` (0/1), `steps`, `lightSteps`, `sunDir: vec3`, `sunColor: color`, `sunScale`
  - `cloudDensity(p)` (shape + detail) and `cloudCoverageDensity(p)` (coverage only) (TSL), `cloudShadow(p)` (TSL, used in Task 6)
  - `class CloudSky extends SkyMesh`

- [ ] **Step 1: `field.ts`**

```ts
// src/lib/sim/clouds/field.ts
// World-anchored cloud density shared by the sky ray-march and the cloud shadows, so a shadow
// always sits under its cloud. Units: metres, three space (y up).

import { Color, Vector3 } from 'three';
import {
    Fn, Loop, clamp, exp, float, max, mix, select, smoothstep, texture3D, uniform, vec3,
} from 'three/tsl';
import { detailTexture, shapeTexture } from './noise';

export const SLAB_BOTTOM = 1500;
export const SLAB_TOP = 2800;
const THICKNESS = SLAB_TOP - SLAB_BOTTOM;
const SHAPE_SCALE = 1 / 6000;      // shape texture repeats every 6 km
const COVERAGE_SCALE = 1 / 24000;  // coverage map every 24 km
const DETAIL_SCALE = 1 / 700;

export const cloudUniforms = {
    windOffset: uniform(new Vector3()),
    coverage: uniform(0.45),
    cumulus: uniform(1),
    cirrus: uniform(1),
    volumetric: uniform(1),
    steps: uniform(32),
    lightSteps: uniform(4),
    sunDir: uniform(new Vector3(0, 1, 0)),
    sunColor: uniform(new Color(1, 1, 1)),
    /** Sun radiance on the clouds relative to SkyMesh's sky units (tuned in Task 5 step 4). */
    sunScale: uniform(12),
    /** Extinction per metre at density 1. */
    sigma: uniform(0.012),
};

const shapeTex = texture3D(shapeTexture, null, 0);
const detailTex = texture3D(detailTexture, null, 0);

// `detail` is a JS build-time switch (a TSL Fn argument would become a node), so two functions.
const makeDensity = (detail: boolean) => Fn(([p]: [any]) => {
    const u = cloudUniforms;
    const q = p.add(u.windOffset);
    const h = clamp(p.y.sub(SLAB_BOTTOM).div(THICKNESS), 0, 1);
    const profile = smoothstep(0, 0.1, h).mul(smoothstep(1, 0.55, h));      // flat base, rounded top
    const weather = shapeTex.sample(vec3(q.x, 0.37 * 1e4, q.z).mul(COVERAGE_SCALE)).g;
    const cov = clamp(u.coverage.mul(mix(0.55, 1.45, weather)), 0.001, 1);
    const base = shapeTex.sample(q.mul(SHAPE_SCALE)).r.mul(profile);
    let d = clamp(base.sub(float(1).sub(cov)).div(cov), 0, 1);
    if (detail) {
        const n = detailTex.sample(q.mul(DETAIL_SCALE)).r;
        d = clamp(d.sub(n.mul(float(1).sub(d)).mul(0.4)), 0, 1);
    }
    return d.mul(u.cumulus);
});
/** Full density (shape + detail erosion): the sky ray-march. */
export const cloudDensity = makeDensity(true);
/** Coverage-only density (no detail): light march and shadows. */
export const cloudCoverageDensity = makeDensity(false);

/** Direct-sun transmittance through the cumulus above p (3 coverage-only samples along the sun). */
export const cloudShadow = Fn(([p]: [any]) => {
    const u = cloudUniforms;
    const up = max(u.sunDir.y, 0.05);
    const tau = float(0).toVar();
    Loop(3, ({ i }: { i: any }) => {
        const hgt = float(SLAB_BOTTOM).add(float(i).add(0.5).div(3).mul(THICKNESS));
        const t = hgt.sub(p.y).div(up);
        tau.addAssign(cloudCoverageDensity(p.add(u.sunDir.mul(t))));
    });
    const trans = exp(tau.mul(THICKNESS / 3).mul(u.sigma).mul(0.35).negate());
    const lit = u.sunDir.y.greaterThan(0.02).and(u.cumulus.greaterThan(0.5));
    return select(lit, max(trans, 0.25), float(1));
});
```

- [ ] **Step 2: `CloudSky.ts`**

```ts
// src/lib/sim/clouds/CloudSky.ts
// SkyMesh + clouds: the atmosphere colour (SkyMesh) → cirrus plane at 8 km → ray-marched cumulus
// slab, composited per sky pixel. Because clouds are part of the sky they reach the background,
// the PMREM environment bake, the water's refraction prepass and its reflections.

import { SkyMesh } from 'three/examples/jsm/objects/SkyMesh.js';
import {
    Break, Fn, If, Loop, cameraPosition, clamp, dot, exp, float, fract, int, max, min, mix,
    normalize, positionWorld, pow, screenCoordinate, smoothstep, texture3D, vec2, vec3, vec4,
} from 'three/tsl';
import { SLAB_BOTTOM, SLAB_TOP, cloudCoverageDensity, cloudDensity, cloudUniforms as u } from './field';
import { shapeTexture } from './noise';

const MAX_DIST = 30000;
const CIRRUS_ALT = 8000;
const PI4 = 4 * Math.PI;

const hg = (cosT: any, g: number) =>
    float(1 - g * g).div(float(PI4).mul(pow(float(1 + g * g).sub(cosT.mul(2 * g)), 1.5)));

// Interleaved gradient noise: a fixed per-pixel jitter that breaks up ray-march banding.
const ign = () => fract(float(52.9829189).mul(fract(dot(screenCoordinate.xy, vec2(0.06711056, 0.00583715)))));

const cirrusLayer = Fn(([dir, sky]: [any, any]) => {
    const t = float(CIRRUS_ALT).sub(cameraPosition.y).div(max(dir.y, 0.01));
    const pw = cameraPosition.add(dir.mul(t)).add(u.windOffset.mul(2));
    // Stretch along the wind: rotate xz into the wind frame.
    const w = normalize(vec2(u.windOffset.x, u.windOffset.z).add(vec2(1e-3, 0)));
    const along = pw.x.mul(w.x).add(pw.z.mul(w.y));
    const across = pw.z.mul(w.x).sub(pw.x.mul(w.y));
    const g = texture3D(shapeTexture, null, 0).sample(vec3(along.div(40000), across.div(5000), 0.61)).g;
    const alpha = smoothstep(0.55, 0.9, g).mul(0.45).mul(smoothstep(0.02, 0.15, dir.y)).mul(u.cirrus);
    const col = mix(sky, u.sunColor.mul(u.sunScale).mul(0.12), 0.7);
    return vec4(col, alpha);
});

const cumulusLayer = Fn(([dir, sky]: [any, any]) => {
    const result = vec4(0, 0, 0, 0).toVar();
    If(dir.y.greaterThan(0.01).and(u.volumetric.greaterThan(0.5)).and(u.cumulus.greaterThan(0.5)), () => {
        const t0 = float(SLAB_BOTTOM).sub(cameraPosition.y).div(dir.y);
        const t1 = min(float(SLAB_TOP).sub(cameraPosition.y).div(dir.y), MAX_DIST);
        If(t1.greaterThan(t0), () => {
            const stepLen = t1.sub(t0).div(u.steps);
            const jitter = ign();
            const cosT = dot(dir, u.sunDir);
            const phase = hg(cosT, 0.3).add(hg(cosT, 0.8).mul(0.5));
            const T = float(1).toVar();
            const col = vec3(0, 0, 0).toVar();
            Loop({ start: int(0), end: int(u.steps) }, ({ i }: { i: any }) => {
                const p = cameraPosition.add(dir.mul(t0.add(float(i).add(jitter).mul(stepLen))));
                const d = cloudDensity(p);
                If(d.greaterThan(0.002), () => {
                    // Light march toward the sun (coverage-only density).
                    const tauL = float(0).toVar();
                    const lstep = float(SLAB_TOP - SLAB_BOTTOM).div(u.lightSteps).div(max(u.sunDir.y, 0.2));
                    Loop({ start: int(0), end: int(u.lightSteps) }, ({ i: j }: { i: any }) => {
                        tauL.addAssign(cloudCoverageDensity(p.add(u.sunDir.mul(float(j).add(0.5).mul(lstep)))).mul(lstep));
                    });
                    const beer = exp(tauL.mul(u.sigma).negate());
                    const powder = float(1).sub(exp(tauL.mul(u.sigma).mul(2).negate()));
                    const light = beer.mul(mix(float(1), powder, 0.5)).mul(2);
                    const silver = pow(max(cosT, 0), 8).mul(beer).mul(0.5);
                    const scatter = u.sunColor.mul(u.sunScale).mul(light.mul(phase).add(silver))
                        .add(sky.mul(0.55));                                    // ambient from the sky
                    const Ts = exp(d.mul(u.sigma).mul(stepLen).negate());
                    col.addAssign(scatter.mul(T).mul(float(1).sub(Ts)));
                    T.mulAssign(Ts);
                });
                If(T.lessThan(0.02), () => Break());
            });
            // Aerial perspective: far clouds dissolve into the sky.
            const fade = exp(t0.div(MAX_DIST * 0.6).negate());
            result.assign(vec4(mix(sky, col.div(max(float(1).sub(T), 1e-3)), fade), float(1).sub(T).mul(fade)));
        });
    });
    return result;
});

export class CloudSky extends SkyMesh {
    constructor() {
        super();
        const material = this.material as { colorNode: any };
        const atmosphere = material.colorNode;
        material.colorNode = Fn(() => {
            const dir = normalize(positionWorld.sub(cameraPosition));
            const sky = atmosphere.rgb.toVar();
            const cirrus = cirrusLayer(dir, sky);
            sky.assign(mix(sky, cirrus.rgb, cirrus.a));
            const cumulus = cumulusLayer(dir, sky);
            return vec4(mix(sky, cumulus.rgb, cumulus.a), 1);
        })();
    }
}
```

(Unused imports flagged by `npm run check` are removed during Step 5.)

- [ ] **Step 3: Scene wiring** — in `Scene.svelte`:
  - Replace `import { SkyMesh } …` with `import { CloudSky } from '$lib/sim/clouds/CloudSky';`, `import { cloudUniforms } from '$lib/sim/clouds/field';`, `import { initCloudNoise } from '$lib/sim/clouds/noise';`, `import { cloudParams } from '$lib/sim/clouds/params';`, `import { CLOUD_DRIFT_MPS, windDirection } from '$lib/sim/clouds/wind';`, `import { sea } from '$lib/waves/store';`.
  - `const sky = new CloudSky();` (keep the atmosphere settings; `cloudCoverage` is now driven below).
  - At the start of `bake()`, after `await gpu.init()`: `initCloudNoise(gpu);`. Also call `void gpu.init().then(() => initCloudNoise(gpu));` once right after creating the sky so the background has clouds before the first bake.
  - In the sun effect also set `cloudUniforms.sunDir.value.copy(sunDir); cloudUniforms.sunColor.value.setRGB(color[0], color[1], color[2]);`.
  - Clouds effect:

```ts
    const clouds = $derived(cloudParams($environment.clouds, $environment.cloudCoverage, $renderQuality));
    $effect(() => {
        const c = clouds;
        cloudUniforms.cumulus.value = c.cumulus ? 1 : 0;
        cloudUniforms.cirrus.value = c.cirrus ? 1 : 0;
        cloudUniforms.coverage.value = c.coverage;
        cloudUniforms.volumetric.value = c.volumetric ? 1 : 0;
        cloudUniforms.steps.value = Math.max(1, c.steps);
        cloudUniforms.lightSteps.value = Math.max(1, c.lightSteps);
        sky.cloudCoverage.value = !c.volumetric && c.cumulus ? c.coverage : 0;   // Low: SkyMesh 2D clouds
        scheduler.setPeriodic(c.cumulus || c.cirrus);
        scheduler.change();
    });
```

  - Wind drift in the existing `useTask`, which becomes `useTask((delta) => { … })`: before the camera/sky code add

```ts
        windOffset.addScaledVector(windDir, CLOUD_DRIFT_MPS * delta);
        cloudUniforms.windOffset.value.copy(windOffset);
```

  with `const windOffset = new Vector3(); const windDir = new Vector3(...windDirection({ model: 'none', directionDeg: 0 }));` and `const offSea = sea.subscribe((s) => windDir.fromArray(windDirection(s)));` (call `offSea()` in `onDestroy`).

- [ ] **Step 4: Tune** (screenshot tool, noon + golden, preset cumulus + cirrus, coverage 45 %, quality Medium): adjust only `sunScale`, `sigma`, the profile smoothsteps and `mix(0.55, 1.45, weather)` range until (a) cumulus read as white/grey rounded clouds with darker flat bases, not flat fog; (b) coverage 45 % shows clear blue gaps; (c) the horizon has no hard cloud edge (fade works); (d) no visible banding at Medium; (e) cirrus are faint streaks aligned with the drift. Record final constants.

- [ ] **Step 5: Verify** — `npm run check` (fix unused imports/types), autofixer on `Scene.svelte`, vitest green; screenshots at Low (2D clouds), Medium, High; console clean.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/clouds/field.ts src/lib/sim/clouds/CloudSky.ts src/lib/sim/components/Scene.svelte
git commit -m "clouds: CloudSky — ray-marched cumulus slab (light-march, two-lobe HG, Beer-powder, silver lining, aerial fade) + cirrus plane over SkyMesh's atmosphere, drifting with the sea's direction; Low keeps SkyMesh 2D clouds

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Cloud shadows on water, hull, foils

**Files:**
- Modify: `src/lib/sim/components/Water.svelte` (material), `src/lib/vessel/description.ts` (hull material), `src/lib/vessel/paint.ts` (foil/flap materials)

**Interfaces:**
- Consumes: `cloudShadow` (Task 5).
- Produces: `cloudReceivedShadow` helper in `field.ts`: `export const cloudReceivedShadow = Fn(([shadow]: [any]) => shadow.mul(cloudShadow(positionWorld)));`

- [ ] **Step 1: Helper** — add `cloudReceivedShadow` to `field.ts` (import `positionWorld`).

- [ ] **Step 2: Apply** —
  - `Water.svelte`: after the material is created, `material.receivedShadowNode = cloudReceivedShadow;` and set `receiveShadow` on **all** tiles (outer tiles too) so the hook runs everywhere.
  - `description.ts`: hull material → `new MeshPhysicalNodeMaterial({ color: HULL_COLOUR, roughness: 0.35, metalness: 0.0, clearcoat: 1.0, clearcoatRoughness: 0.08 })` from `three/webgpu`, then `.receivedShadowNode = cloudReceivedShadow`; foil placeholder material likewise gets it (it is replaced by paint anyway).
  - `paint.ts`: painted materials get `receivedShadowNode = cloudReceivedShadow`; set `receiveShadow = true` on painted meshes.

- [ ] **Step 3: Beyond-frustum check** — shadow camera covers ±30 m. Screenshot from a high camera (zoomed out) at noon with cumulus 60 %: cloud shadow patches must appear on water far from the vessel. If they only appear within ±30 m (the shadow node skips `receivedShadowNode` outside the frustum), fall back for the water: multiply the direct-light-dependent part in `colorNode` by `cloudShadow(positionWorld)` and remove the water's `receivedShadowNode`; record the ruling.

- [ ] **Step 4: Verify** — vitest (description tests: materials' `.color` still match), `npm run check`; screenshots: (a) noon cumulus 60 %: shadow patches on sea and, when under one, the hull darkened; (b) two shots 5 s apart: patches moved along the drift; (c) sunset and clear presets: no darkening anywhere.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/clouds/field.ts src/lib/sim/components/Water.svelte src/lib/vessel/description.ts src/lib/vessel/paint.ts
git commit -m "clouds: moving cloud shadows (direct sun × cumulus transmittance) on water, hull and foils via receivedShadowNode

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: Periodic bake cost + quality hitch

**Files:**
- Modify (only if the budget is exceeded): `src/lib/sim/components/Scene.svelte` (`PMREM_SIZE`, `CLOUD_REBAKE_MS`)

- [ ] **Step 1: Measure** — steps script: cumulus + cirrus, Medium; record the worst rAF interval over 40 s (covers two periodic bakes) and the worst frame within 1 s of a Low→High and High→Low switch.
- [ ] **Step 2: Budget** — periodic-bake worst frame ≤ 20 ms. If exceeded: first lower `PMREM_SIZE.high`/`medium` (256→128, 128→64) and re-measure; if still exceeded, raise `CLOUD_REBAKE_MS` to 30000. Record the choice as a ruling.
- [ ] **Step 3: Commit** (only if constants changed)

```bash
git add src/lib/sim/components/Scene.svelte
git commit -m "clouds: periodic environment bake within the 20 ms frame budget (<values>)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: Acceptance, performance, README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Acceptance screenshots** — each cloud preset at noon and golden (Medium); cumulus at Low/Medium/High; a view where the water reflects clouds; a top-down view with cloud shadows.
- [ ] **Step 2: Performance** — rAF average per quality with cumulus + cirrus; record.
- [ ] **Step 3: README** — extend the Environment card sentence: "… sets the sun …, clouds (clear / cumulus / cumulus + cirrus / cirrus, coverage; they drift with the sea's direction and shade the sea and the boat) and the render quality …".
- [ ] **Step 4: Final checks + commit** — vitest, check, build.

```bash
git add README.md
git commit -m "README: clouds in the Environment card

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
