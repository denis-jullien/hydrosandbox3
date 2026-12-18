# Render Foundation (sub-project 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move `/viewer` to native WebGPU on three 0.186, fix the orientation-dependent darkness, replace the LDR panorama with a physical sky that drives sun + environment lighting, make the hull glossy, add an anti-aliased tone-mapped render pipeline, and add Low/Medium/High quality presets.

**Architecture:** Pure, vitest-tested modules (`webgpu.ts`, `sun.ts`, `stores/environment.ts`, `stores/renderQuality.ts`, `vessel/geometry.ts`) feed thin Threlte components: `Scene.svelte` (SkyMesh + sun light + PMREM environment bake), `RenderPipeline.svelte` (three `RenderPipeline`: scene pass → renderOutput → FXAA/SMAA, replacing Threlte auto-render), `EnvironmentCard.svelte` (sidebar controls). Water displacement is untouched (surface-exactness rule); only its normal space and refraction term change.

**Tech Stack:** three 0.186.x (`three/webgpu`, `three/tsl`, `three/examples/jsm/objects/SkyMesh.js`, `three/examples/jsm/tsl/display/{FXAANode,SMAANode}.js`, `BufferGeometryUtils`), Threlte 8 (latest), Svelte 5 runes, vitest (node env).

**Spec:** `docs/superpowers/specs/2026-09-25-viewer-render-upgrade-design.md` (sub-project 1 section).

## Global Constraints

- Surface-exactness rule: do not change water displacement (`material.positionNode`, wave sum, fades).
- three ≥ 0.186 (r183 renamed `PostProcessing` → `RenderPipeline`; use `RenderPipeline`).
- Native WebGPU backend (no `forceWebGL`); `/viewer` shows a "WebGPU required" panel when unavailable.
- Sun presets: morning (15°, 100°), noon (60°, 180°), golden (6°, 250°), sunset (1°, 270°); azimuth from north, clockwise; three axes = (E, U, −N).
- Environment re-bake debounced 200 ms, only on sun / sky parameter change.
- Quality table: dpr 1 / min(dPR,1.5) / min(dPR,2); shadow 1024/2048/4096; refraction max edge 1024/1536/2048; AA fxaa/smaa/smaa. Default level `medium`.
- Hull: roughness 0.35, clearcoat 1.0, clearcoatRoughness 0.08, receiveShadow; foils/flaps roughness 0.3 metalness 0.
- Persistence via localStorage wrapped in try/catch; pages render correctly with nothing stored.
- Every new/changed `.svelte` passes Svelte MCP `svelte-autofixer` (CLAUDE.md). `npm run check`: no errors beyond the 7 pre-existing (uplot-zoom.ts ×6, Ranger.svelte ×1). `npx vitest run` green.
- npm is the package manager (package-lock.json is current; bun.lock is stale since Mar 2026 and is left alone). `rtk` is not installed.
- Commit trailers:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb
  ```

## Review Focus

1. Browser without WebGPU (or adapter null) → the gate panel shows with a reason, no canvas, no exceptions. Test in Task 1.
2. Corrupt / out-of-range localStorage (`{"sunElevationDeg": "x"}`, exposure 1e9, unknown quality) → defaults / clamped values. Tests in Tasks 3 and 4.
3. Sun below the horizon (sunset preset, slider to −5°) → no negative light intensity, no NaN direction. Test in Task 3.
4. Canvas resize / sidebar toggle → no WebGPU validation errors (spike acceptance in Task 1, re-checked in Task 9).
5. Sun change spam (dragging the slider) → one bake per 200 ms quiet period, previous PMREM target disposed. Verified in Task 5 by console count.

---

### Task 1: Upgrade to three 0.186 + native WebGPU + gate (spike)

**Files:**
- Modify: `package.json`, `package-lock.json`
- Create: `src/lib/sim/webgpu.ts`, `src/lib/sim/webgpu.test.ts`
- Modify: `src/routes/viewer/+page.svelte` (renderer creation, gate)

**Interfaces:**
- Produces: `checkWebGpu(nav: { gpu?: { requestAdapter(): Promise<unknown | null> } } | undefined): Promise<{ ok: true } | { ok: false; reason: string }>`

- [ ] **Step 1: Upgrade packages**

Run: `npm install three@^0.186.1 @types/three@latest @threlte/core@latest @threlte/extras@latest`
Then: `npx vitest run` and `npm run check` — record any new errors; fix API breaks (expected candidates: `PostProcessing` imports — none today; type changes in `WebGPURenderer`). Expected: vitest green, check at the 7 pre-existing errors.

- [ ] **Step 2: Write the failing test**

```ts
// src/lib/sim/webgpu.test.ts
import { describe, expect, it } from 'vitest';
import { checkWebGpu } from './webgpu';

describe('checkWebGpu', () => {
    it('reports a missing navigator.gpu', async () => {
        expect(await checkWebGpu({})).toEqual({ ok: false, reason: 'navigator.gpu is not available' });
        expect(await checkWebGpu(undefined)).toEqual({ ok: false, reason: 'navigator.gpu is not available' });
    });
    it('reports a null adapter and a throwing requestAdapter', async () => {
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => null } }))
            .toEqual({ ok: false, reason: 'no WebGPU adapter (GPU blocklisted or disabled)' });
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => { throw new Error('boom'); } } }))
            .toEqual({ ok: false, reason: 'requestAdapter failed: boom' });
    });
    it('is ok with an adapter', async () => {
        expect(await checkWebGpu({ gpu: { requestAdapter: async () => ({}) } })).toEqual({ ok: true });
    });
});
```

- [ ] **Step 3: Run it** — `npx vitest run src/lib/sim/webgpu.test.ts` — Expected: FAIL (module missing).

- [ ] **Step 4: Implement**

```ts
// src/lib/sim/webgpu.ts
// /viewer requires native WebGPU (compute for clouds / foam / spray in later sub-projects).

type GpuNavigator = { gpu?: { requestAdapter(): Promise<unknown | null> } } | undefined;

export async function checkWebGpu(nav: GpuNavigator): Promise<{ ok: true } | { ok: false; reason: string }> {
    if (!nav?.gpu) return { ok: false, reason: 'navigator.gpu is not available' };
    try {
        const adapter = await nav.gpu.requestAdapter();
        return adapter ? { ok: true } : { ok: false, reason: 'no WebGPU adapter (GPU blocklisted or disabled)' };
    } catch (e) {
        return { ok: false, reason: `requestAdapter failed: ${(e as Error).message}` };
    }
}
```

Run the test — Expected: PASS (3).

- [ ] **Step 5: Native renderer + gate in `+page.svelte`**

In `createRenderer`, replace the `new WebGPURenderer({ canvas, antialias: true, forceWebGL: true })` block (and its comment about the WebGL2 backend) with:

```ts
                // Native WebGPU (compute needed by later render sub-projects). AA is done in the
                // RenderPipeline, so the canvas itself is not multisampled.
                const r = new WebGPURenderer({ canvas, antialias: false });
                void r.init();
                return r;
```

Add to the script:

```ts
    import { checkWebGpu } from '$lib/sim/webgpu';
    let gpu = $state<'checking' | 'ok' | string>('checking');
    onMount(() => {
        void checkWebGpu(navigator as unknown as Parameters<typeof checkWebGpu>[0])
            .then((r) => (gpu = r.ok ? 'ok' : r.reason));
    });
```

Wrap the `<Canvas>…</Canvas>` in `{#if gpu === 'ok'}` and add after it:

```svelte
        {:else if gpu !== 'checking'}
            <div class="absolute inset-0 flex items-center justify-center bg-slate-900 text-slate-100">
                <div class="max-w-md space-y-2 p-6 font-mono text-sm">
                    <div class="text-base font-semibold">WebGPU required</div>
                    <div class="text-slate-400">{gpu}</div>
                    <div class="text-slate-400">Use Chrome or Edge ≥ 121. On Linux enable Vulkan and
                        <span class="text-slate-200">chrome://flags/#enable-unsafe-webgpu</span>, then check chrome://gpu.</div>
                </div>
            </div>
        {/if}
```

- [ ] **Step 6: Spike acceptance** — `npm run dev`, start the sim (`cd ../fcs-sandbox2 && pixi run -e ros ros-view vessel:=minipoc`), open `/viewer` in the chrome-devtools browser. Evaluate `!!navigator.gpu && !!(await navigator.gpu.requestAdapter())`.
  - If true: toggle the sidebar (click the trigger) and resize the page (`resize_page` 1600×950 ↔ 1200×800) 20× alternately; then `list_console_messages` types error/warn → expect no WebGPU validation errors; screenshot → vessel visible, aspect correct.
  - If the automation browser has no WebGPU: STOP and ask the user to open `/viewer` in their Chrome and do the same resize/toggle check (external verification, not guessable).
  - If the resize bug recurs: apply the smallest workaround that passes and document it in a comment; if none passes, stop and report.

- [ ] **Step 7: Verify + commit** — autofixer on `+page.svelte`; `npm run check`; `npx vitest run`.

```bash
git add package.json package-lock.json src/lib/sim/webgpu.ts src/lib/sim/webgpu.test.ts src/routes/viewer/+page.svelte
git commit -m "viewer: three 0.186 + latest Threlte, native WebGPU (forceWebGL dropped; resize checked), WebGPU-required gate

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 2: Water lighting correctness

**Files:**
- Modify: `src/lib/sim/components/Water.svelte` (normalNode ~line 444-453; colorNode ~455-557; `makeTarget` ~157)

- [ ] **Step 1: Baseline screenshots** — with the sim running, capture `/viewer` at the default camera, then after orbiting the camera 90°, 180°, 270° around the vessel (drag on canvas via `evaluate_script` pointer events, as in the previous session) — save as `before-{0,90,180,270}.png` in the scratchpad. Note the water brightness change across the four.

- [ ] **Step 2: View-space normal** — add `cameraViewMatrix` to the `three/tsl` import and replace the normalNode block with:

```ts
    // normalNode is consumed as a VIEW-space normal (NodeMaterial.setupNormal → normalView), so
    // the world-space macro + ripple normal is rotated into view space here. Handing the world
    // normal over directly made the water lighting follow the camera.
    material.normalNode = Fn(() => {
        const xz = positionWorld.xz;
        const ripple = rippleNormal(xz, u_ripple_time);
        const world = normalize(macroFragment.add(ripple.sub(vec3(float(0), float(1), float(0)))));
        return cameraViewMatrix.transformDirection(world);
    })();
```

- [ ] **Step 3: Refraction as emission** — replace the tail of the colorNode Fn, from `const base = mix(` through the final `return …;` and the Fn's closing `})();`, keeping the foam lines, so that the colorNode Fn returns the albedo and a separate emissive node carries the transmitted light. Concretely, restructure `material.colorNode = Fn(() => { … })();` into a plain block that builds the same nodes and assigns both:

```ts
    {
        // (unchanged) sceneDepthSample … depthBlendPower, refrValid, depthColor, screenColor

        // Transmitted (refracted) light is emitted, not re-lit: as albedo it was multiplied by
        // IBL + sun a second time. base = refracted + scatter, split exactly:
        //   mix(a + b, edge, foam) = a·(1 − foam) + mix(b, edge, foam)
        const refracted = screenColor.mul(depthColor).mul(float(1).sub(depthBlendPower.mul(0.5)));
        const scatter = depthColor.mul(0.25).mul(depthBlendPower.mul(0.5));

        // (unchanged) z_depth, z_pos, z_dif, foam, macroForFresnel … surface_color

        material.colorNode = surface_color.mul(depthBlendPower).add(mix(scatter, u_edge_color, foam)).clamp(0, 1);
        material.emissiveNode = refracted.mul(foam.oneMinus());
    }
```

(Remove the now-unused `base` and `depth_color_adj`.)

- [ ] **Step 4: HDR refraction target** — in `makeTarget`, add `type: HalfFloatType` to the `RenderTarget` options (import `HalfFloatType` from `three`) so the prepass keeps linear HDR instead of 8-bit.

- [ ] **Step 5: Verify** — autofixer on `Water.svelte`; `npm run check`. Capture `after-{0,90,180,270}.png` at the same four camera angles. Expected: water brightness roughly constant across angles (no darkening toward/away from the sun beyond the fresnel/specular change); visually compare with `before-*`.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/components/Water.svelte
git commit -m "water: normal handed over in view space (world normal made lighting follow the camera — the orientation darkening), refraction emitted instead of re-lit, HDR refraction target

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 3: Sun maths + environment store

**Files:**
- Create: `src/lib/sim/sun.ts`, `src/lib/sim/sun.test.ts`
- Create: `src/lib/sim/stores/environment.ts`, `src/lib/sim/stores/environment.test.ts`

**Interfaces:**
- Produces:
  - `sunDirection(elevDeg: number, azDeg: number): [number, number, number]` (three space unit vector)
  - `sunLight(elevDeg: number): { color: [number, number, number]; intensity: number }` (intensity factor 0..1, colour linear RGB, max component 1)
  - `SUN_PRESETS: Record<SunPreset, { elevationDeg: number; azimuthDeg: number }>`, `type SunPreset = 'morning' | 'noon' | 'golden' | 'sunset'`
  - `interface EnvironmentState { preset: SunPreset | 'custom'; sunElevationDeg: number; sunAzimuthDeg: number; exposure: number }`
  - `DEFAULT_ENVIRONMENT`, `parseEnvironment(raw: string | null): EnvironmentState`
  - `environment` store: `subscribe`, `setPreset(p: SunPreset)`, `setSun(elevDeg, azDeg)`, `setExposure(x)`

- [ ] **Step 1: Write the failing tests**

```ts
// src/lib/sim/sun.test.ts
import { describe, expect, it } from 'vitest';
import { sunDirection, sunLight } from './sun';

describe('sunDirection', () => {
    it('maps azimuth from north clockwise onto three (E, U, −N)', () => {
        const [nx, , nz] = sunDirection(0, 0);
        expect(nx).toBeCloseTo(0); expect(nz).toBeCloseTo(-1);          // north
        const [ex, , ez] = sunDirection(0, 90);
        expect(ex).toBeCloseTo(1); expect(ez).toBeCloseTo(0);           // east
        const [sx, , sz] = sunDirection(0, 180);
        expect(sx).toBeCloseTo(0); expect(sz).toBeCloseTo(1);           // south
    });
    it('is the zenith at 90° and a unit vector below the horizon', () => {
        const z = sunDirection(90, 123);
        expect(z[1]).toBeCloseTo(1);
        const b = sunDirection(-5, 270);
        expect(Math.hypot(...b)).toBeCloseTo(1);
        expect(b[1]).toBeLessThan(0);
        expect(b.every(Number.isFinite)).toBe(true);
    });
});

describe('sunLight', () => {
    it('is dark below −2°, ramps up with elevation, never negative', () => {
        expect(sunLight(-5).intensity).toBe(0);
        expect(sunLight(-2).intensity).toBe(0);
        const xs = [-1, 0, 2, 5, 10, 30, 60, 90].map((e) => sunLight(e).intensity);
        for (let i = 1; i < xs.length; i++) expect(xs[i]).toBeGreaterThanOrEqual(xs[i - 1]);
        expect(sunLight(60).intensity).toBe(1);
    });
    it('reddens toward the horizon and is white high up', () => {
        const low = sunLight(2).color;
        const high = sunLight(60).color;
        expect(high).toEqual([1, 1, 1]);
        expect(low[2] / low[0]).toBeLessThan(0.6);
        expect(Math.max(...low)).toBeCloseTo(1);
    });
});
```

```ts
// src/lib/sim/stores/environment.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_ENVIRONMENT, parseEnvironment, SUN_PRESETS } from './environment';

describe('parseEnvironment', () => {
    it('defaults on missing or corrupt storage', () => {
        expect(parseEnvironment(null)).toEqual(DEFAULT_ENVIRONMENT);
        expect(parseEnvironment('{not json')).toEqual(DEFAULT_ENVIRONMENT);
        expect(parseEnvironment('{"sunElevationDeg":"x"}')).toEqual(DEFAULT_ENVIRONMENT);
    });
    it('clamps out-of-range values and keeps valid ones', () => {
        const got = parseEnvironment(JSON.stringify({
            preset: 'custom', sunElevationDeg: 120, sunAzimuthDeg: 400, exposure: 1e9,
        }));
        expect(got).toEqual({ preset: 'custom', sunElevationDeg: 90, sunAzimuthDeg: 40, exposure: 4 });
    });
    it('the default is the noon preset', () => {
        expect(DEFAULT_ENVIRONMENT).toMatchObject({
            preset: 'noon',
            sunElevationDeg: SUN_PRESETS.noon.elevationDeg,
            sunAzimuthDeg: SUN_PRESETS.noon.azimuthDeg,
        });
    });
});
```

- [ ] **Step 2: Run them** — `npx vitest run src/lib/sim/sun.test.ts src/lib/sim/stores/environment.test.ts` — Expected: FAIL (modules missing).

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/sun.ts
// Sun direction and light from elevation / azimuth. Azimuth from north, clockwise; three space
// is (E, U, −N). The light colour reddens toward the horizon (longer air path) and the light
// fades out just below it.

const RAD = Math.PI / 180;

export function sunDirection(elevDeg: number, azDeg: number): [number, number, number] {
    const el = elevDeg * RAD;
    const az = azDeg * RAD;
    return [Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)];
}

const HORIZON_COLOUR: [number, number, number] = [1.0, 0.5, 0.25];

function smoothstep(a: number, b: number, x: number): number {
    const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
}

export function sunLight(elevDeg: number): { color: [number, number, number]; intensity: number } {
    const intensity = smoothstep(-2, 12, elevDeg);
    const white = smoothstep(0, 30, elevDeg);
    const color = HORIZON_COLOUR.map((c) => c + (1 - c) * white) as [number, number, number];
    return { color, intensity };
}
```

(`smoothstep(-2, 12, 60) = 1`, and `smoothstep(0, 30, e) = 1` for e ≥ 30, so noon is exactly white at full intensity.)

```ts
// src/lib/sim/stores/environment.ts
// Viewer environment: sun position (preset or custom), exposure. Persisted per browser.

import { writable } from 'svelte/store';

export type SunPreset = 'morning' | 'noon' | 'golden' | 'sunset';

export const SUN_PRESETS: Record<SunPreset, { elevationDeg: number; azimuthDeg: number }> = {
    morning: { elevationDeg: 15, azimuthDeg: 100 },
    noon:    { elevationDeg: 60, azimuthDeg: 180 },
    golden:  { elevationDeg: 6,  azimuthDeg: 250 },
    sunset:  { elevationDeg: 1,  azimuthDeg: 270 },
};

export interface EnvironmentState {
    preset: SunPreset | 'custom';
    sunElevationDeg: number;
    sunAzimuthDeg: number;
    exposure: number;
}

export const DEFAULT_EXPOSURE = 0.5;
export const DEFAULT_ENVIRONMENT: EnvironmentState = {
    preset: 'noon',
    sunElevationDeg: SUN_PRESETS.noon.elevationDeg,
    sunAzimuthDeg: SUN_PRESETS.noon.azimuthDeg,
    exposure: DEFAULT_EXPOSURE,
};

const STORAGE_KEY = 'fcs-viewer-environment';
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const wrap360 = (v: number) => ((v % 360) + 360) % 360;
const isPreset = (p: unknown): p is SunPreset => typeof p === 'string' && p in SUN_PRESETS;

export function parseEnvironment(raw: string | null): EnvironmentState {
    if (!raw) return DEFAULT_ENVIRONMENT;
    let v: Partial<Record<keyof EnvironmentState, unknown>>;
    try {
        v = JSON.parse(raw);
    } catch {
        return DEFAULT_ENVIRONMENT;
    }
    const { sunElevationDeg: el, sunAzimuthDeg: az, exposure: ex, preset } = v ?? {};
    if (typeof el !== 'number' || typeof az !== 'number' || typeof ex !== 'number') return DEFAULT_ENVIRONMENT;
    if (![el, az, ex].every(Number.isFinite)) return DEFAULT_ENVIRONMENT;
    return {
        preset: isPreset(preset) ? preset : 'custom',
        sunElevationDeg: clamp(el, -5, 90),
        sunAzimuthDeg: wrap360(az),
        exposure: clamp(ex, 0.05, 4),
    };
}

function load(): EnvironmentState {
    try {
        return parseEnvironment(localStorage.getItem(STORAGE_KEY));
    } catch {
        return DEFAULT_ENVIRONMENT;
    }
}

function createEnvironment() {
    const store = writable<EnvironmentState>(typeof localStorage === 'undefined' ? DEFAULT_ENVIRONMENT : load());
    store.subscribe((s) => {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
        } catch {
            /* storage unavailable: session-only */
        }
    });
    return {
        subscribe: store.subscribe,
        setPreset(p: SunPreset) {
            store.update((s) => ({ ...s, preset: p, sunElevationDeg: SUN_PRESETS[p].elevationDeg, sunAzimuthDeg: SUN_PRESETS[p].azimuthDeg }));
        },
        setSun(elevDeg: number, azDeg: number) {
            store.update((s) => ({ ...s, preset: 'custom', sunElevationDeg: clamp(elevDeg, -5, 90), sunAzimuthDeg: wrap360(azDeg) }));
        },
        setExposure(x: number) {
            store.update((s) => ({ ...s, exposure: clamp(x, 0.05, 4) }));
        },
    };
}

export const environment = createEnvironment();
```

- [ ] **Step 4: Run tests** — Expected: PASS (sun 4, environment 3). Full `npx vitest run` green.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/sun.ts src/lib/sim/sun.test.ts src/lib/sim/stores/environment.ts src/lib/sim/stores/environment.test.ts
git commit -m "viewer: sun direction/light from elevation + azimuth (reddening, below-horizon fade) and persisted environment store (presets, exposure, clamped parsing)

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 4: Quality presets store

**Files:**
- Create: `src/lib/sim/stores/renderQuality.ts`, `src/lib/sim/stores/renderQuality.test.ts`

**Interfaces:**
- Produces: `type QualityLevel = 'low' | 'medium' | 'high'`; `interface QualityPreset { dpr: number; shadowMapSize: number; refractionMaxEdge: number; antialias: 'fxaa' | 'smaa' }`; `qualityPreset(level: QualityLevel, devicePixelRatio: number): QualityPreset`; `parseQuality(raw: string | null): QualityLevel`; `renderQuality` store (`subscribe`, `set(level)`); `qualitySettings: Readable<QualityPreset>`.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/sim/stores/renderQuality.test.ts
import { describe, expect, it } from 'vitest';
import { parseQuality, qualityPreset } from './renderQuality';

describe('qualityPreset', () => {
    it('matches the spec table', () => {
        expect(qualityPreset('low', 2)).toEqual({ dpr: 1, shadowMapSize: 1024, refractionMaxEdge: 1024, antialias: 'fxaa' });
        expect(qualityPreset('medium', 2)).toEqual({ dpr: 1.5, shadowMapSize: 2048, refractionMaxEdge: 1536, antialias: 'smaa' });
        expect(qualityPreset('high', 3)).toEqual({ dpr: 2, shadowMapSize: 4096, refractionMaxEdge: 2048, antialias: 'smaa' });
    });
    it('never exceeds the device pixel ratio', () => {
        expect(qualityPreset('high', 1).dpr).toBe(1);
        expect(qualityPreset('medium', 1.25).dpr).toBe(1.25);
    });
});

describe('parseQuality', () => {
    it('defaults to medium on missing or unknown values', () => {
        expect(parseQuality(null)).toBe('medium');
        expect(parseQuality('ultra')).toBe('medium');
        expect(parseQuality('high')).toBe('high');
    });
});
```

- [ ] **Step 2: Run** — Expected: FAIL (module missing).

- [ ] **Step 3: Implement**

```ts
// src/lib/sim/stores/renderQuality.ts
// Render quality presets (laptop iGPU … desktop dGPU). Later render sub-projects add keys.

import { derived, writable } from 'svelte/store';

export type QualityLevel = 'low' | 'medium' | 'high';

export interface QualityPreset {
    dpr: number;
    shadowMapSize: number;
    refractionMaxEdge: number;
    antialias: 'fxaa' | 'smaa';
}

const TABLE: Record<QualityLevel, Omit<QualityPreset, 'dpr'> & { maxDpr: number }> = {
    low:    { maxDpr: 1,   shadowMapSize: 1024, refractionMaxEdge: 1024, antialias: 'fxaa' },
    medium: { maxDpr: 1.5, shadowMapSize: 2048, refractionMaxEdge: 1536, antialias: 'smaa' },
    high:   { maxDpr: 2,   shadowMapSize: 4096, refractionMaxEdge: 2048, antialias: 'smaa' },
};

export function qualityPreset(level: QualityLevel, devicePixelRatio: number): QualityPreset {
    const { maxDpr, ...rest } = TABLE[level];
    return { dpr: Math.min(maxDpr, devicePixelRatio), ...rest };
}

export function parseQuality(raw: string | null): QualityLevel {
    return raw === 'low' || raw === 'medium' || raw === 'high' ? raw : 'medium';
}

const STORAGE_KEY = 'fcs-viewer-quality';

function load(): QualityLevel {
    try {
        return parseQuality(localStorage.getItem(STORAGE_KEY));
    } catch {
        return 'medium';
    }
}

const level = writable<QualityLevel>(typeof localStorage === 'undefined' ? 'medium' : load());
level.subscribe((l) => {
    try {
        localStorage.setItem(STORAGE_KEY, l);
    } catch {
        /* session-only */
    }
});

export const renderQuality = { subscribe: level.subscribe, set: level.set };
export const qualitySettings = derived(level, (l) =>
    qualityPreset(l, typeof window === 'undefined' ? 1 : window.devicePixelRatio || 1));
```

- [ ] **Step 4: Run** — Expected: PASS (3). Full suite green.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/stores/renderQuality.ts src/lib/sim/stores/renderQuality.test.ts
git commit -m "viewer: render quality presets Low/Medium/High (dpr, shadow map, refraction edge, AA), persisted

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 5: Physical sky, sun light, environment bake

**Files:**
- Modify: `src/lib/sim/components/Scene.svelte` (rewrite)
- Delete: `static/textures/sky/sky_panorama.png`

**Interfaces:**
- Consumes: `environment` (Task 3), `sunDirection`, `sunLight` (Task 3), `qualitySettings.shadowMapSize` (Task 4).

- [ ] **Step 1: Rewrite `Scene.svelte`**

```svelte
<!--
  Scene — physical sky (TSL SkyMesh, HDR, with its built-in 2D cloud layer until the volumetric
  clouds sub-project), the sun DirectionalLight driven by the environment store, and
  scene.environment = PMREM of the sky alone, re-baked 200 ms after the sun stops changing.
  The sky box follows the camera (its shader uses positionWorld − cameraPosition); the light
  follows the vessel along the sun direction so the shadow frustum stays on it.
-->
<script lang="ts">
    import { T, useTask, useThrelte } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { DirectionalLight, Group, Object3D, PCFSoftShadowMap, Scene as ThreeScene, Vector3 } from 'three';
    import { PMREMGenerator, type RenderTarget, type WebGPURenderer } from 'three/webgpu';
    import { SkyMesh } from 'three/examples/jsm/objects/SkyMesh.js';
    import Water from './Water.svelte';
    import { environment } from '$lib/sim/stores/environment';
    import { qualitySettings } from '$lib/sim/stores/renderQuality';
    import { sunDirection, sunLight } from '$lib/sim/sun';

    let { target }: { target?: Group | undefined } = $props();

    const { scene, renderer, camera } = useThrelte();
    const gpu = renderer as unknown as WebGPURenderer;
    gpu.shadowMap.enabled = true;
    gpu.shadowMap.type = PCFSoftShadowMap;

    /** Sun DirectionalLight intensity at full sun (tuned in Task 9 against the sky). */
    const SUN_INTENSITY = 6;
    const SKY_SCALE = 450;          // box half-extent 225 m, corners < camera far (500)
    const LIGHT_DISTANCE = 100;     // inside the shadow camera's near 30 / far 200 slab
    const BAKE_DEBOUNCE_MS = 200;

    const sky = new SkyMesh();
    sky.scale.setScalar(SKY_SCALE);
    sky.turbidity.value = 3;
    sky.rayleigh.value = 1.5;
    sky.mieCoefficient.value = 0.005;
    sky.mieDirectionalG.value = 0.8;
    sky.cloudCoverage.value = 0.3;
    sky.cloudDensity.value = 0.4;
    sky.cloudElevation.value = 0.5;
    scene.add(sky);

    const pmrem = new PMREMGenerator(gpu);
    const envScene = new ThreeScene();
    let envTarget: RenderTarget | null = null;
    let bakeTimer: ReturnType<typeof setTimeout> | null = null;
    let destroyed = false;

    async function bake() {
        await gpu.init();
        if (destroyed) return;
        const at = sky.position.clone();
        sky.position.set(0, 0, 0);
        envScene.add(sky);                               // moves it out of `scene`
        const next = pmrem.fromScene(envScene);
        scene.add(sky);
        sky.position.copy(at);
        envTarget?.dispose();
        envTarget = next;
        scene.environment = next.texture;
    }

    const sunDir = new Vector3();
    let dirLight = $state<DirectionalLight | undefined>(undefined);
    const lightTarget = new Object3D();
    scene.add(lightTarget);

    $effect(() => {
        const { sunElevationDeg: el, sunAzimuthDeg: az } = $environment;
        sunDir.fromArray(sunDirection(el, az));
        sky.sunPosition.value.copy(sunDir);
        const { color, intensity } = sunLight(el);
        if (dirLight) {
            dirLight.color.setRGB(color[0], color[1], color[2]);
            dirLight.intensity = intensity * SUN_INTENSITY;
            dirLight.castShadow = intensity > 0;
        }
        if (bakeTimer !== null) clearTimeout(bakeTimer);
        bakeTimer = setTimeout(() => void bake(), BAKE_DEBOUNCE_MS);
    });

    $effect(() => {
        const size = $qualitySettings.shadowMapSize;
        if (!dirLight || dirLight.shadow.mapSize.x === size) return;
        dirLight.shadow.mapSize.set(size, size);
        dirLight.shadow.map?.dispose();
        dirLight.shadow.map = null;
    });

    useTask(() => {
        const cam = camera.current;
        if (cam) sky.position.copy(cam.position);
        if (!target || !dirLight) return;
        lightTarget.position.copy(target.position);
        dirLight.position.copy(target.position).addScaledVector(sunDir, LIGHT_DISTANCE);
    });

    onDestroy(() => {
        destroyed = true;
        if (bakeTimer !== null) clearTimeout(bakeTimer);
        scene.remove(sky);
        scene.remove(lightTarget);
        if (scene.environment === envTarget?.texture) scene.environment = null;
        envTarget?.dispose();
        pmrem.dispose();
        sky.geometry.dispose();
        (sky.material as { dispose(): void }).dispose();
    });
</script>

<T.DirectionalLight
    bind:ref={dirLight}
    castShadow
    target={lightTarget}
    shadow.bias={-0.0003}
    shadow.normalBias={0.05}
    shadow.camera.near={30}
    shadow.camera.far={200}
    shadow.camera.left={-30}
    shadow.camera.right={30}
    shadow.camera.top={30}
    shadow.camera.bottom={-30}
/>

<Water {target} />
```

- [ ] **Step 2: Delete the panorama** — `git rm static/textures/sky/sky_panorama.png`; `grep -rn sky_panorama src README.md` → no hits.

- [ ] **Step 3: Verify** — autofixer on `Scene.svelte`; `npm run check`; run the viewer: screenshot (sky visible with sun and light clouds, horizon not black, hull and water lit). Bake count check: add a temporary `console.count('env-bake')` in `bake()`, drag the elevation value through 20 values within 1 s via `evaluate_script` calling the store (import is not reachable from the page — instead press through presets rapidly with the Environment card in Task 8, or temporarily expose `window.__env = environment` in dev) → expect 1 count after the burst; remove the temporary line before committing.

- [ ] **Step 4: Commit**

```bash
git add -A src/lib/sim/components/Scene.svelte static/textures/sky/sky_panorama.png
git commit -m "viewer: physical SkyMesh sky (HDR, clouds) + sun light from the environment store + PMREM environment bake on sun change (debounced); 19 MB LDR panorama removed

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 6: Render pipeline (AA + tone mapping + exposure) and quality wiring

**Files:**
- Create: `src/lib/sim/components/RenderPipeline.svelte`
- Modify: `src/routes/viewer/+page.svelte` (mount it, `dpr` from quality)
- Modify: `src/lib/sim/components/Water.svelte` (`REFRACTION_TARGET_MAX_EDGE` → quality store)

**Interfaces:**
- Consumes: `environment.exposure` (Task 3), `qualitySettings` (Task 4).

- [ ] **Step 1: Create `RenderPipeline.svelte`**

```svelte
<!--
  RenderPipeline — replaces Threlte's auto-render with three's RenderPipeline:
  scene pass → renderOutput (ACES tone mapping at the environment exposure, sRGB) → FXAA/SMAA
  (both need the tone-mapped sRGB image). Runs in Threlte's render stage, after the water
  refraction prepass stage.
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { onDestroy } from 'svelte';
    import { get } from 'svelte/store';
    import type { Camera } from 'three';
    import { RenderPipeline, type WebGPURenderer } from 'three/webgpu';
    import { pass, renderOutput } from 'three/tsl';
    import { fxaa } from 'three/examples/jsm/tsl/display/FXAANode.js';
    import { smaa } from 'three/examples/jsm/tsl/display/SMAANode.js';
    import { environment } from '$lib/sim/stores/environment';
    import { qualitySettings } from '$lib/sim/stores/renderQuality';

    const { renderer, scene, camera, autoRender, renderStage } = useThrelte();
    const gpu = renderer as unknown as WebGPURenderer;
    const pipeline = new RenderPipeline(gpu);
    pipeline.outputColorTransform = false;

    let builtFor: { camera: Camera; aa: 'fxaa' | 'smaa' } | null = null;

    function rebuild(cam: Camera, aa: 'fxaa' | 'smaa') {
        const output = renderOutput(pass(scene, cam));
        pipeline.outputNode = aa === 'fxaa' ? fxaa(output) : smaa(output);
        pipeline.needsUpdate = true;
        builtFor = { camera: cam, aa };
    }

    $effect(() => {
        gpu.toneMappingExposure = $environment.exposure;
    });

    autoRender.set(false);
    useTask(() => {
        const cam = camera.current;
        if (!cam) return;
        const aa = get(qualitySettings).antialias;
        if (builtFor?.camera !== cam || builtFor.aa !== aa) rebuild(cam, aa);
        pipeline.render();
    }, { stage: renderStage, autoInvalidate: false });

    onDestroy(() => {
        autoRender.set(true);
        pipeline.dispose();
    });
</script>
```

- [ ] **Step 2: Mount + dpr** — in `+page.svelte`: `import RenderPipeline from '$lib/sim/components/RenderPipeline.svelte';` and `import { qualitySettings } from '$lib/sim/stores/renderQuality';`; add `<RenderPipeline />` inside `<Canvas>` after `<Vessel …/>`; replace `dpr={renderDpr}` with `dpr={$qualitySettings.dpr}` and delete `const renderDpr = 1;`.

- [ ] **Step 3: Refraction edge from quality** — in `Water.svelte` replace `const REFRACTION_TARGET_MAX_EDGE = 2048;` with a subscription: `import { qualitySettings } from '$lib/sim/stores/renderQuality';`, make `refractionSize(w, h, maxEdge)` take the edge, and resize the target from both `ctx.size` and `qualitySettings`:

```ts
    let maxEdge = get(qualitySettings).refractionMaxEdge;
    const resizeRefraction = () => {
        const s = get(ctx.size);
        const { width, height } = refractionSize(s.width, s.height, maxEdge);
        refractTarget.setSize(width, height);
    };
    const offSize = ctx.size.subscribe(resizeRefraction);
    const offQuality = qualitySettings.subscribe((q) => {
        maxEdge = q.refractionMaxEdge;
        resizeRefraction();
    });
```

(initial target size computed with `maxEdge`; call `offQuality()` in `onDestroy`).

- [ ] **Step 4: Verify** — autofixer on the three files; `npm run check`; viewer screenshot: edges anti-aliased (compare hull silhouette crop with a Task 5 screenshot), exposure change visible when calling the store (`window.__env` dev hook or Task 8 card); no console errors.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/RenderPipeline.svelte src/routes/viewer/+page.svelte src/lib/sim/components/Water.svelte
git commit -m "viewer: RenderPipeline (scene → ACES at environment exposure → FXAA/SMAA per quality) replaces auto-render; dpr and refraction resolution from the quality preset

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 7: Glossy hull + creased normals

**Files:**
- Create: `src/lib/vessel/geometry.ts`, `src/lib/vessel/geometry.test.ts`
- Modify: `src/lib/vessel/description.ts` (`loadMesh`, `HULL_COLOUR`)
- Modify: `src/lib/vessel/paint.ts` (foil/flap material)

**Interfaces:**
- Produces: `smoothHullGeometry(geometry: BufferGeometry, creaseDeg?: number): BufferGeometry` (indexed, creased normals).

Note (spec 1.4 deviation, to be ledgered): only the hull (meshes without a `.panels` sidecar) is creased. `toCreasedNormals` hashes positions at 1 cm, which would blend normals across the thin foil trailing edges; foils are painted per facet anyway and keep flat normals.

- [ ] **Step 1: Write the failing test**

```ts
// src/lib/vessel/geometry.test.ts
import { describe, expect, it } from 'vitest';
import { BoxGeometry, CylinderGeometry } from 'three';
import { smoothHullGeometry } from './geometry';

const normalAt = (g: ReturnType<typeof smoothHullGeometry>, i: number) => {
    const n = g.getAttribute('normal');
    return [n.getX(i), n.getY(i), n.getZ(i)];
};

describe('smoothHullGeometry', () => {
    it('keeps 90° edges crisp (cube vertex normals stay on the face axes) and indexes the result', () => {
        const g = smoothHullGeometry(new BoxGeometry(1, 1, 1).toNonIndexed());
        expect(g.index).not.toBeNull();
        for (let i = 0; i < g.getAttribute('normal').count; i++) {
            const n = normalAt(g, i).map(Math.abs).sort((a, b) => b - a);
            expect(n[0]).toBeCloseTo(1);
            expect(n[1]).toBeCloseTo(0);
        }
    });

    it('smooths a finely faceted curved surface (cylinder side normals are radial)', () => {
        const src = new CylinderGeometry(0.5, 0.5, 1, 64, 1, true).toNonIndexed();
        const g = smoothHullGeometry(src);
        const pos = g.getAttribute('position');
        for (let i = 0; i < pos.count; i++) {
            const [nx, ny, nz] = normalAt(g, i);
            const r = Math.hypot(pos.getX(i), pos.getZ(i));
            expect(ny).toBeCloseTo(0, 5);
            expect(nx).toBeCloseTo(pos.getX(i) / r, 2);
            expect(nz).toBeCloseTo(pos.getZ(i) / r, 2);
        }
        expect(pos.count).toBeLessThan(src.getAttribute('position').count);
    });
});
```

- [ ] **Step 2: Run** — Expected: FAIL (module missing).

- [ ] **Step 3: Implement**

```ts
// src/lib/vessel/geometry.ts
// STL meshes arrive as flat-shaded triangle soup. For the hull: weld, recompute normals smooth
// across edges flatter than the crease angle (curved panels read smooth, chines stay crisp),
// weld again so the result is indexed (the hull STL is ~311k triangles).

import { type BufferGeometry } from 'three';
import { mergeVertices, toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

export function smoothHullGeometry(geometry: BufferGeometry, creaseDeg = 30): BufferGeometry {
    const welded = mergeVertices(geometry);
    const creased = toCreasedNormals(welded, (creaseDeg * Math.PI) / 180);
    const result = mergeVertices(creased);
    for (const g of new Set([geometry, welded, creased])) if (g !== result) g.dispose();
    return result;
}
```

- [ ] **Step 4: Run** — Expected: PASS (2).

- [ ] **Step 5: Use it** — in `description.ts`:
  - `import { BufferAttribute, Mesh, MeshPhysicalMaterial, MeshStandardMaterial, type Object3D } from 'three';` and `import { smoothHullGeometry } from './geometry';`
  - `export const HULL_COLOUR = '#22314f';` (navy)
  - Replace the `const mesh = new Mesh(geometry, new MeshStandardMaterial({…}));` + `castShadow` lines with:

```ts
    // The hull (no sidecar) gets smooth creased normals and a clearcoat paint; foils keep their
    // flat per-facet normals (panel paint) and are re-materialled by paint.ts.
    const hull = maxPanel === null;
    const mesh = hull
        ? new Mesh(smoothHullGeometry(geometry), new MeshPhysicalMaterial({
            color: HULL_COLOUR, roughness: 0.35, metalness: 0.0, clearcoat: 1.0, clearcoatRoughness: 0.08,
        }))
        : new Mesh(geometry, new MeshStandardMaterial({ color: FOIL_COLOUR, roughness: 0.3, metalness: 0.0 }));
    mesh.castShadow = true;
    mesh.receiveShadow = hull;
```

  (WebGPURenderer converts `MeshPhysicalMaterial` to its node equivalent; the classic class keeps `description.ts` importable in node tests.)
  - In `paint.ts` replace `new MeshStandardNodeMaterial({ roughness: 0.8, metalness: 0.0 })` with `new MeshPhysicalNodeMaterial({ roughness: 0.3, metalness: 0.0 })` (import from `three/webgpu`; update the `#materials` array type).

- [ ] **Step 6: Verify** — `npx vitest run` (description tests still pass: flap/foil colours unchanged); autofixer n/a (ts only); `npm run check`; viewer screenshot close to the hull: smooth curved topsides, crisp chines, clearcoat sky reflection, navy colour.

- [ ] **Step 7: Commit**

```bash
git add src/lib/vessel/geometry.ts src/lib/vessel/geometry.test.ts src/lib/vessel/description.ts src/lib/vessel/paint.ts
git commit -m "vessel: glossy navy clearcoat hull with creased smooth normals (welded + indexed), shadow-receiving; foils/flaps roughness 0.3

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 8: Environment card in the sidebar

**Files:**
- Create: `src/lib/components/EnvironmentCard.svelte`
- Modify: `src/lib/components/AppSidebar.svelte` (mount on `/viewer`)

**Interfaces:**
- Consumes: `environment`, `SUN_PRESETS` (Task 3); `renderQuality`, `QualityLevel` (Task 4).

- [ ] **Step 1: Create the card**

```svelte
<!--
  EnvironmentCard — /viewer sidebar: sun presets + elevation / azimuth, exposure, render quality.
-->
<script lang="ts">
    import { environment, SUN_PRESETS, type SunPreset } from '$lib/sim/stores/environment';
    import { renderQuality, type QualityLevel } from '$lib/sim/stores/renderQuality';
    import { SidebarGroup, SidebarGroupLabel, SidebarGroupContent } from '$lib/components/ui/sidebar';
    import { Separator } from '$lib/components/ui/separator';

    const PRESETS = Object.keys(SUN_PRESETS) as SunPreset[];
    const LEVELS: QualityLevel[] = ['low', 'medium', 'high'];

    function chip(on: boolean): string {
        return [
            'flex-1 rounded-md border px-2 py-1 text-xs capitalize transition-colors',
            on ? 'border-blue-300 bg-blue-50 text-blue-700' : 'border-slate-200 text-slate-600 hover:bg-slate-50',
        ].join(' ');
    }
    const value = (e: Event) => Number((e.currentTarget as HTMLInputElement).value);
</script>

<SidebarGroup>
    <SidebarGroupLabel class="text-blue-600 font-bold text-xs uppercase tracking-wider">Environment</SidebarGroupLabel>
    <SidebarGroupContent class="px-2 space-y-3 text-xs text-slate-600">
        <div class="flex gap-1">
            {#each PRESETS as p (p)}
                <button type="button" class={chip($environment.preset === p)} onclick={() => environment.setPreset(p)}>{p}</button>
            {/each}
        </div>
        <label class="block space-y-1">
            <span class="flex justify-between"><span>sun elevation</span><span class="font-mono">{$environment.sunElevationDeg.toFixed(0)}°</span></span>
            <input class="w-full" type="range" min="-5" max="90" step="1" value={$environment.sunElevationDeg}
                oninput={(e) => environment.setSun(value(e), $environment.sunAzimuthDeg)} />
        </label>
        <label class="block space-y-1">
            <span class="flex justify-between"><span>sun azimuth</span><span class="font-mono">{$environment.sunAzimuthDeg.toFixed(0)}°</span></span>
            <input class="w-full" type="range" min="0" max="359" step="1" value={$environment.sunAzimuthDeg}
                oninput={(e) => environment.setSun($environment.sunElevationDeg, value(e))} />
        </label>
        <label class="block space-y-1">
            <span class="flex justify-between"><span>exposure</span><span class="font-mono">{$environment.exposure.toFixed(2)}</span></span>
            <input class="w-full" type="range" min="0.05" max="4" step="0.01" value={$environment.exposure}
                oninput={(e) => environment.setExposure(value(e))} />
        </label>
        <div class="space-y-1">
            <span>render quality</span>
            <div class="flex gap-1">
                {#each LEVELS as l (l)}
                    <button type="button" class={chip($renderQuality === l)} onclick={() => renderQuality.set(l)}>{l}</button>
                {/each}
            </div>
        </div>
    </SidebarGroupContent>
</SidebarGroup>
<Separator class="bg-slate-100" />
```

- [ ] **Step 2: Mount** — in `AppSidebar.svelte` import `EnvironmentCard` and add it inside the existing `{#if currentPath === '/viewer'}` block, after `<ManualInputCard />`.

- [ ] **Step 3: Verify** — autofixer on both; `npm run check`; in the browser: click each preset (sky/sun move, hull shading follows after the bake), drag elevation (bake count stays 1 per burst — the Task 5 check if not done there), exposure slider brightens/darkens, quality buttons change edge AA and sharpness; reload → settings persist.

- [ ] **Step 4: Commit**

```bash
git add src/lib/components/EnvironmentCard.svelte src/lib/components/AppSidebar.svelte
git commit -m "sidebar: Environment card on /viewer — sun presets, elevation/azimuth, exposure, render quality

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```

---

### Task 9: Tuning, visual acceptance, performance, README

**Files:**
- Modify: `src/lib/sim/components/Scene.svelte` (`SUN_INTENSITY`), `src/lib/sim/stores/environment.ts` (`DEFAULT_EXPOSURE`) — tuning only
- Modify: `README.md` (ROS viewer section)

- [ ] **Step 1: Tune** — at the noon preset, default camera: adjust `SUN_INTENSITY` and `DEFAULT_EXPOSURE` until (a) the sky near the horizon is not clipped white, (b) the hull's sunlit side reads as navy (not black, not grey), (c) the water mid-tones are a saturated blue. Check golden and sunset presets still read (warm light, no black scene). Record final values. Keep environment tests green (update the default-exposure value only through the constant).

- [ ] **Step 2: Acceptance screenshots** (scratchpad, fixed cameras): default, straight down, toward the sun, away from the sun, each preset; plus a 360° orbit in 8 steps at noon → water brightness does not collapse at any step. Resize/sidebar-toggle 10× again → no console errors.

- [ ] **Step 3: Performance** — for each quality level read `renderTiming.frameTimeMs` from the FlightCard footer after 10 s of flight; record Low/Medium/High frame times.

- [ ] **Step 4: README** — in the ROS viewer section add: "The viewer needs WebGPU (Chrome/Edge ≥ 121; on Linux enable Vulkan / `chrome://flags/#enable-unsafe-webgpu`). The sidebar's Environment card sets the sun (presets or elevation/azimuth), exposure and render quality (Low/Medium/High)."

- [ ] **Step 5: Final checks + commit** — `npx vitest run`, `npm run check`, `npm run build`.

```bash
git add src/lib/sim/components/Scene.svelte src/lib/sim/stores/environment.ts README.md
git commit -m "viewer: sun intensity / exposure tuned against the physical sky; README: WebGPU requirement + Environment card

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb"
```
