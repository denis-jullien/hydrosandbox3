# Takram clouds TSL port — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Volumetric clouds from `@takram/three-clouds` (GLSL, MIT) ported to TSL on the takram WebGPU atmosphere, in the viewer's Atmosphere sky: layers, weather/shape textures, scattering, beer shadow maps (clouds self-shadowing and sun shadows on the sea and boat), quarter-resolution temporal upscaling, driven by the existing cloud preset / coverage / quality controls and the sea's wind direction.

**Architecture:** Pure TS modules (layers, quality, Bayer jitter, shadow-map frame, cube-sphere UV, asset parsing) are unit-tested. TSL modules port takram's shaders: `media` (weather + media sampling), `scattering`, `shadowPass` (2 fixed sun-aligned cascades), `cloudsPass` (quarter-res march, MRT colour + depth/velocity), `resolvePass` (temporal upscale). `CloudsRenderer` runs shadow → clouds → resolve each frame before the render stage, resolving into a stable module-level target that `RenderPipeline` composites over the aerial perspective where the scene depth is background. Materials read the near shadow map through a takram-free module. Everything that imports takram is reached only through `runtime.ts`'s dynamic imports.

**Tech Stack:** three 0.186.1 WebGPURenderer / TSL (`QuadMesh`, `RenderTarget` MRT, `outputStruct`), `@takram/three-atmosphere@0.19.1/webgpu` (`getSplitScalarIlluminance`, `getIndirectLuminanceToPoint`, AtmosphereContext), Svelte 5 / Threlte 8, vitest.

**Spec:** `docs/superpowers/specs/2026-09-26-takram-clouds-port-design.md`

## Global Constraints

- Branch `beauty`; before every commit `git branch --show-current` must print `beauty` (another session switches branches in this checkout) — stop if not.
- Never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore` (the user's uncommitted edits).
- No new npm dependencies; three 0.186.1 and takram 0.19.1 stay pinned.
- Water displacement unchanged (surface-exactness). Classic mode unchanged.
- Only `runtime.ts` (dynamically) reaches modules that import `@takram/*`; takram-free modules (`cloudsState.ts`, `cloudsOutput.ts`, `shadowSample.ts`, `clouds/layers.ts` …) may be imported statically.
- Texture reads inside ray-march loops use explicit LOD (`.level(…)`): implicit-derivative sampling is invalid in non-uniform control flow.
- `npx vitest run` green; `npm run check` shows only the 7 pre-existing errors (uplot-zoom.ts / Ranger.svelte); svelte-autofixer on every changed `.svelte`; `npm run build` passes.
- Code blocks below marked `file=<path>` are complete file contents (extract with the scratchpad `extract_files.py`).

## Review Focus

1. Sun below the horizon (real-time night, manual −5°) → finite cloud colours (no NaN/Inf smears), shadow passes skipped, material shadow 1.
2. Preset `clear` → no cloud passes and no composite; switching presets / coverage at runtime needs no reload and leaves no stale clouds.
3. Canvas sizes not divisible by 4 and resizes → no smearing or out-of-bounds texel loads at the right / bottom edge; history reset on resize.
4. Quality switch Low ↔ Medium ↔ High → materials built once per level (cached), no page errors; pipeline rebuilds dispose their old passes (no render-target leak).
5. Cloud textures or construction failing → Atmosphere renders without clouds and the card says "clouds unavailable".

---

### Task 1: Pure cloud modules (layers, quality, Bayer jitter, shadow frame, globe UV)

**Files:**
- Create: `src/lib/sim/atmosphere/clouds/layers.ts`, `quality.ts`, `temporal.ts`, `shadowFrame.ts`, `globeUv.ts`
- Test: `src/lib/sim/atmosphere/clouds/layers.test.ts`, `quality.test.ts`, `temporal.test.ts`, `shadowFrame.test.ts`, `globeUv.test.ts`

**Interfaces:**
- Produces: `CloudLayer`, `DEFAULT_LAYERS`, `layer(o)`, `presetLayers(preset): CloudLayer[]`, `intervalHeights(layers)`, `layerUniformValues(layers): LayerUniformValues`, `CloudsSettings`, `cloudsEnabled(preset)`; `CloudsQuality`, `cloudsQuality(level)`; `BAYER_INDICES`, `bayerSubpixel(frame): [x, y]`, `bayerJitter(frame): [x, y]`; `CascadeFrame`, `cascadeFrame(sunWorld, camera, halfExtent, mapSize, topHeight)`; `cubeSphereUv(x, y, z): [u, v]`, `weatherUvDelta(p, v, dt): [du, dv]`.

- [ ] **Step 1: Write the failing tests**

```ts file=src/lib/sim/atmosphere/clouds/layers.test.ts
import { describe, expect, it } from 'vitest';
import { DEFAULT_LAYERS, cloudsEnabled, intervalHeights, layer, layerUniformValues, presetLayers } from './layers';

// takram CloudLayers.test.ts (packIntervalHeights), ported.
describe('intervalHeights', () => {
    it('finds the gaps between separate layers', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 1 }), layer({ altitude: 2, height: 1 }), layer({ altitude: 4, height: 1 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [1, 3, 5], max: [2, 4, 6] });
    });
    it('merges intersecting layers', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 3 }), layer({ altitude: 2, height: 1 }), layer({ altitude: 4, height: 2 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [3, 0, 0], max: [4, 0, 0] });
    });
    it('merges contained layers (union)', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 3 }), layer({ altitude: 2, height: 0 }), layer({ altitude: 4, height: 4 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [3, 0, 0], max: [4, 0, 0] });
    });
});

describe('presetLayers', () => {
    const active = (p: Parameters<typeof presetLayers>[0]) => presetLayers(p).map((l) => l.height > 0);
    it('maps our presets onto takram\'s layers', () => {
        expect(active('cumulus')).toEqual([true, true, false, false]);
        expect(active('cumulus-cirrus')).toEqual([true, true, true, false]);
        expect(active('cirrus')).toEqual([false, false, true, false]);
        expect(active('clear')).toEqual([false, false, false, false]);
    });
    it('empties unused layers (no density)', () => {
        expect(presetLayers('cirrus')[0].densityScale).toBe(0);
    });
    it('clear draws nothing', () => {
        expect(cloudsEnabled('clear')).toBe(false);
        expect(cloudsEnabled('cumulus')).toBe(true);
    });
});

describe('layerUniformValues', () => {
    it('packs takram\'s default layers', () => {
        const v = layerUniformValues(DEFAULT_LAYERS);
        expect(v.minLayerHeights).toEqual([750, 1000, 7500, 0]);
        expect(v.maxLayerHeights).toEqual([1400, 2200, 8000, 0]);
        expect(v.minHeight).toBe(750);
        expect(v.maxHeight).toBe(8000);
        expect(v.shadowBottomHeight).toBe(750);
        expect(v.shadowTopHeight).toBe(2200);
        expect(v.shadowLayerMask).toEqual([1, 1, 0, 0]);
        expect(v.minIntervalHeights[0]).toBe(0);
        expect(v.maxIntervalHeights[0]).toBe(750);
        expect(v.minIntervalHeights[1]).toBe(2200);
        expect(v.maxIntervalHeights[1]).toBe(7500);
    });
    it('has no shadow-casting layer for cirrus only', () => {
        expect(layerUniformValues(presetLayers('cirrus')).shadowTopHeight).toBe(0);
    });
});
```

```ts file=src/lib/sim/atmosphere/clouds/quality.test.ts
import { describe, expect, it } from 'vitest';
import { cloudsQuality } from './quality';

describe('cloudsQuality', () => {
    it('follows takram\'s presets: Low drops detail and ground bounce, High is accurate', () => {
        const low = cloudsQuality('low');
        const high = cloudsQuality('high');
        expect(low.shapeDetail).toBe(false);
        expect(low.maxIterationCountToGround).toBe(0);
        expect(low.maxIterationCount).toBeLessThan(high.maxIterationCount);
        expect(high.accurateSunSkyLight).toBe(true);
        expect(high.turbulence).toBe(true);
        expect(cloudsQuality('medium').turbulence).toBe(false);
    });
    it('sizes the shadow maps per level', () => {
        expect(cloudsQuality('low').shadow.mapSize).toBe(256);
        expect(cloudsQuality('high').shadow.mapSize).toBe(512);
    });
});
```

```ts file=src/lib/sim/atmosphere/clouds/temporal.test.ts
import { describe, expect, it } from 'vitest';
import { bayerJitter, bayerSubpixel } from './temporal';

describe('Bayer temporal upscale', () => {
    it('visits each of the 16 sub-pixels once per 16 frames, starting at (0, 0)', () => {
        const seen = new Set<number>();
        for (let f = 0; f < 16; f++) {
            const [x, y] = bayerSubpixel(f);
            seen.add(y * 4 + x);
        }
        expect(seen.size).toBe(16);
        expect(bayerSubpixel(0)).toEqual([0, 0]);
        expect(bayerSubpixel(17)).toEqual(bayerSubpixel(1));
    });
    it('jitters to the sub-pixel centre, centred over a cycle', () => {
        let sx = 0, sy = 0;
        for (let f = 0; f < 16; f++) {
            const [x, y] = bayerJitter(f);
            expect(x).toBeGreaterThan(0);
            expect(x).toBeLessThan(1);
            sx += x;
            sy += y;
        }
        expect(sx / 16).toBeCloseTo(0.5, 9);
        expect(sy / 16).toBeCloseTo(0.5, 9);
    });
});
```

```ts file=src/lib/sim/atmosphere/clouds/shadowFrame.test.ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { sunDirection } from '$lib/sim/sun';
import { cascadeFrame } from './shadowFrame';

const sun = (el: number, az: number) => new Vector3(...sunDirection(el, az));

describe('cascadeFrame', () => {
    it('is orthonormal and perpendicular to the sun', () => {
        const s = sun(35, 120);
        const f = cascadeFrame(s, new Vector3(10, 2, -30), 6000, 512, 2200);
        expect(f.right.dot(s)).toBeCloseTo(0, 9);
        expect(f.up.dot(s)).toBeCloseTo(0, 9);
        expect(f.right.dot(f.up)).toBeCloseTo(0, 9);
        expect(f.right.length()).toBeCloseTo(1, 9);
        expect(f.up.length()).toBeCloseTo(1, 9);
    });
    it('keeps the map centre for sub-texel camera moves (no shimmer)', () => {
        const s = sun(35, 120);
        const texel = 12000 / 512;
        const a = cascadeFrame(s, new Vector3(0, 0, 0), 6000, 512, 2200);
        const b = cascadeFrame(s, new Vector3().addScaledVector(a.right, texel * 0.3), 6000, 512, 2200);
        expect(b.centre.dot(a.right)).toBeCloseTo(a.centre.dot(a.right), 6);
        expect(b.centre.dot(a.up)).toBeCloseTo(a.centre.dot(a.up), 6);
    });
    it('starts the rays above the cloud tops over the whole map', () => {
        for (const el of [10, 60]) {
            const s = sun(el, 200);
            const f = cascadeFrame(s, new Vector3(3000, 1, -8000), 60000, 512, 2200);
            for (const [x, y] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
                const p = f.centre.clone().addScaledVector(f.right, x * f.halfExtent).addScaledVector(f.up, y * f.halfExtent).addScaledVector(s, f.rayStart);
                expect(p.y).toBeGreaterThan(2200);
            }
        }
    });
});
```

```ts file=src/lib/sim/atmosphere/clouds/globeUv.test.ts
import { describe, expect, it } from 'vitest';
import { cubeSphereUv, weatherUvDelta } from './globeUv';

describe('cubeSphereUv', () => {
    it('maps each cube face centre to (0.5, 0.5)', () => {
        for (const [x, y, z] of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
            const [u, v] = cubeSphereUv(x * 7e6, y * 7e6, z * 7e6);
            expect(u).toBeCloseTo(0.5, 9);
            expect(v).toBeCloseTo(0.5, 9);
        }
    });
    it('stays in [0, 1] and moves continuously within a face', () => {
        const p = [4.36e6, 0.505e6, 4.61e6]; // ≈ Lake Geneva, ECEF metres
        const [u0, v0] = cubeSphereUv(p[0], p[1], p[2]);
        const [u1, v1] = cubeSphereUv(p[0] + 100, p[1], p[2]);
        for (const c of [u0, v0]) {
            expect(c).toBeGreaterThanOrEqual(0);
            expect(c).toBeLessThanOrEqual(1);
        }
        expect(Math.hypot(u1 - u0, v1 - v0)).toBeGreaterThan(0);
        expect(Math.hypot(u1 - u0, v1 - v0)).toBeLessThan(1e-4);
    });
});

describe('weatherUvDelta', () => {
    const p = { x: 4.36e6, y: 0.505e6, z: 4.61e6 };
    it('is zero at rest and linear in dt', () => {
        expect(weatherUvDelta(p, { x: 0, y: 0, z: 0 }, 1)).toEqual([0, 0]);
        const v = { x: 10, y: -5, z: 3 };
        const [a, b] = weatherUvDelta(p, v, 1);
        const [c, d] = weatherUvDelta(p, v, 2);
        expect(c).toBeCloseTo(2 * a, 12);
        expect(d).toBeCloseTo(2 * b, 12);
        expect(Math.hypot(a, b)).toBeGreaterThan(0);
    });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `npx vitest run src/lib/sim/atmosphere/clouds`
Expected: FAIL — the five modules do not exist ("Failed to resolve import").

- [ ] **Step 3: Implement the modules**

```ts file=src/lib/sim/atmosphere/clouds/layers.ts
// Takram cloud layers (CloudLayers.ts / uniforms.ts of @takram/three-clouds, MIT): four layers read
// from the local-weather texture's r, g, b, a channels, and the per-frame values the shaders use.
// Heights are metres above the atmosphere's bottom sphere (≈ sea level).

import type { CloudPreset } from '$lib/sim/clouds/params';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export interface DensityProfile { expTerm: number; exponent: number; linearTerm: number; constantTerm: number }
export interface CloudLayer {
    altitude: number;
    height: number;
    densityScale: number;
    shapeAmount: number;
    shapeDetailAmount: number;
    weatherExponent: number;
    shapeAlteringBias: number;
    coverageFilterWidth: number;
    densityProfile: DensityProfile;
    shadow: boolean;
}

const BASE: CloudLayer = {
    altitude: 0, height: 0, densityScale: 0.2, shapeAmount: 1, shapeDetailAmount: 1, weatherExponent: 1,
    shapeAlteringBias: 0.35, coverageFilterWidth: 0.6,
    densityProfile: { expTerm: 0, exponent: 0, linearTerm: 0.75, constantTerm: 0.25 }, shadow: false,
};

export const layer = (o: Partial<CloudLayer> = {}): CloudLayer =>
    ({ ...BASE, ...o, densityProfile: { ...BASE.densityProfile, ...o.densityProfile } });

const EMPTY = layer({ densityScale: 0 });

/** Takram's CloudLayers.DEFAULT: two shadow-casting cumulus layers and a thin high layer. */
export const DEFAULT_LAYERS: readonly CloudLayer[] = [
    layer({ altitude: 750, height: 650, shadow: true }),
    layer({ altitude: 1000, height: 1200, shadow: true }),
    layer({ altitude: 7500, height: 500, densityScale: 0.003, shapeAmount: 0.4, shapeDetailAmount: 0, coverageFilterWidth: 0.5 }),
    EMPTY,
];

const PRESET_LAYERS: Record<CloudPreset, readonly boolean[]> = {
    clear: [false, false, false],
    cumulus: [true, true, false],
    'cumulus-cirrus': [true, true, true],
    cirrus: [false, false, true],
};

/** Our cloud presets over takram's layers; unused layers are empty (height 0, density 0). */
export function presetLayers(preset: CloudPreset): CloudLayer[] {
    const on = PRESET_LAYERS[preset];
    return DEFAULT_LAYERS.map((l, i) => (on[i] ? l : EMPTY));
}

export const cloudsEnabled = (preset: CloudPreset): boolean => preset !== 'clear';

export interface CloudsSettings {
    preset: CloudPreset;
    coverage: number;
    quality: QualityLevel;
    /** Unit wind direction in world space (x = E, y = U, z = −N). */
    windDirWorld: [number, number, number];
    windSpeed: number;
}

type V3 = [number, number, number];
type V4 = [number, number, number, number];

/** Gaps between the layers' height ranges (up to 3; takram's packIntervalHeights); unused [0, 0]. */
export function intervalHeights(layers: readonly CloudLayer[]): { min: V3; max: V3 } {
    const entries = layers.flatMap((l) => [{ value: l.altitude, flag: 0 }, { value: l.altitude + l.height, flag: 1 }]);
    entries.sort((a, b) => (a.value !== b.value ? a.value - b.value : a.flag - b.flag));
    const min: V3 = [0, 0, 0];
    const max: V3 = [0, 0, 0];
    let n = 0;
    let balance = 0;
    entries.forEach((e, i) => {
        if (balance === 0 && i > 0 && n < 3) {
            min[n] = entries[i - 1].value;
            max[n] = e.value;
            n++;
        }
        balance += e.flag === 0 ? 1 : -1;
    });
    return { min, max };
}

export interface LayerUniformValues {
    minLayerHeights: V4;
    maxLayerHeights: V4;
    minIntervalHeights: V3;
    maxIntervalHeights: V3;
    densityScales: V4;
    shapeAmounts: V4;
    shapeDetailAmounts: V4;
    weatherExponents: V4;
    shapeAlteringBiases: V4;
    coverageFilterWidths: V4;
    expTerms: V4;
    exponents: V4;
    linearTerms: V4;
    constantTerms: V4;
    minHeight: number;
    maxHeight: number;
    shadowBottomHeight: number;
    shadowTopHeight: number;
    shadowLayerMask: V4;
}

/** takram's updateCloudLayerUniforms as plain values. */
export function layerUniformValues(layers: readonly CloudLayer[]): LayerUniformValues {
    const pack = (f: (l: CloudLayer) => number) => layers.map(f) as V4;
    const iv = intervalHeights(layers);
    let minHeight = Infinity;
    let maxHeight = 0;
    let shadowBottom = Infinity;
    let shadowTop = 0;
    for (const l of layers) {
        if (l.height <= 0) continue;
        minHeight = Math.min(minHeight, l.altitude);
        maxHeight = Math.max(maxHeight, l.altitude + l.height);
        if (l.shadow) {
            shadowBottom = Math.min(shadowBottom, l.altitude);
            shadowTop = Math.max(shadowTop, l.altitude + l.height);
        }
    }
    return {
        minLayerHeights: pack((l) => l.altitude),
        maxLayerHeights: pack((l) => l.altitude + l.height),
        minIntervalHeights: iv.min,
        maxIntervalHeights: iv.max,
        densityScales: pack((l) => l.densityScale),
        shapeAmounts: pack((l) => l.shapeAmount),
        shapeDetailAmounts: pack((l) => l.shapeDetailAmount),
        weatherExponents: pack((l) => l.weatherExponent),
        shapeAlteringBiases: pack((l) => l.shapeAlteringBias),
        coverageFilterWidths: pack((l) => l.coverageFilterWidth),
        expTerms: pack((l) => l.densityProfile.expTerm),
        exponents: pack((l) => l.densityProfile.exponent),
        linearTerms: pack((l) => l.densityProfile.linearTerm),
        constantTerms: pack((l) => l.densityProfile.constantTerm),
        minHeight: minHeight === Infinity ? 0 : minHeight,
        maxHeight,
        shadowBottomHeight: shadowBottom === Infinity ? 0 : shadowBottom,
        shadowTopHeight: shadowTop,
        shadowLayerMask: pack((l) => (l.shadow && l.height > 0 ? 1 : 0)),
    };
}
```

```ts file=src/lib/sim/atmosphere/clouds/quality.ts
// Takram's cloud quality presets (qualityPresets.ts), minus the deferred features (light shafts,
// haze), mapped onto our Low / Medium / High.

import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export interface CloudsQuality {
    shapeDetail: boolean;
    turbulence: boolean;
    /** Sun/sky light evaluated per sample (else interpolated between the layer bottom and top). */
    accurateSunSkyLight: boolean;
    multiScatteringOctaves: number;
    maxIterationCount: number;
    minStepSize: number;
    maxStepSize: number;
    maxRayDistance: number;
    perspectiveStepScale: number;
    minDensity: number;
    minExtinction: number;
    minTransmittance: number;
    maxIterationCountToSun: number;
    maxIterationCountToGround: number;
    minSecondaryStepSize: number;
    secondaryStepScale: number;
    /** PCF taps on the beer shadow map near the horizon (1 = none). */
    shadowSampleCount: number;
    shadow: {
        mapSize: number;
        maxIterationCount: number;
        minStepSize: number;
        maxStepSize: number;
        minDensity: number;
        minExtinction: number;
        minTransmittance: number;
    };
}

const HIGH: CloudsQuality = {
    shapeDetail: true,
    turbulence: true,
    accurateSunSkyLight: true,
    multiScatteringOctaves: 8,
    maxIterationCount: 500,
    minStepSize: 50,
    maxStepSize: 1000,
    maxRayDistance: 2e5,
    perspectiveStepScale: 1.01,
    minDensity: 1e-5,
    minExtinction: 1e-5,
    minTransmittance: 1e-2,
    maxIterationCountToSun: 2,
    maxIterationCountToGround: 3,
    minSecondaryStepSize: 100,
    secondaryStepScale: 2,
    shadowSampleCount: 8,
    shadow: { mapSize: 512, maxIterationCount: 50, minStepSize: 100, maxStepSize: 1000, minDensity: 1e-5, minExtinction: 1e-5, minTransmittance: 1e-4 },
};

const MEDIUM: CloudsQuality = {
    ...HIGH,
    turbulence: false,
    accurateSunSkyLight: false,
    minDensity: 1e-4,
    minExtinction: 1e-4,
    maxIterationCountToSun: 2,
    maxIterationCountToGround: 1,
    shadow: { ...HIGH.shadow, minDensity: 1e-4, minExtinction: 1e-4, mapSize: 256 },
};

const LOW: CloudsQuality = {
    ...HIGH,
    shapeDetail: false,
    turbulence: false,
    accurateSunSkyLight: false,
    maxIterationCount: 200,
    minStepSize: 100,
    maxRayDistance: 1e5,
    minDensity: 1e-4,
    minExtinction: 1e-4,
    minTransmittance: 1e-1,
    maxIterationCountToGround: 0,
    maxIterationCountToSun: 1,
    shadowSampleCount: 1,
    shadow: { ...HIGH.shadow, maxIterationCount: 25, minDensity: 1e-4, minExtinction: 1e-4, minTransmittance: 1e-2, mapSize: 256 },
};

const LEVELS: Record<QualityLevel, CloudsQuality> = { low: LOW, medium: MEDIUM, high: HIGH };

export const cloudsQuality = (level: QualityLevel): CloudsQuality => LEVELS[level];
```

```ts file=src/lib/sim/atmosphere/clouds/temporal.ts
// Quarter-resolution temporal upscale (takram bayer.ts / cloudsResolve.frag): each frame the
// clouds are marched for one full-res pixel of every 4×4 block, in Bayer order over 16 frames.

/** BAYER_INDICES[y * 4 + x] = the frame (mod 16) at which sub-pixel (x, y) is marched. */
export const BAYER_INDICES: readonly number[] = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];

/** The 4×4 sub-pixel (x, y; y down) marched at this frame. */
export function bayerSubpixel(frame: number): [number, number] {
    const i = BAYER_INDICES.indexOf(((frame % 16) + 16) % 16);
    return [i % 4, Math.floor(i / 4)];
}

/** The marched sub-pixel's centre within its 4×4 block, in [0, 1]². */
export function bayerJitter(frame: number): [number, number] {
    const [x, y] = bayerSubpixel(frame);
    return [(x + 0.5) / 4, (y + 0.5) / 4];
}
```

```ts file=src/lib/sim/atmosphere/clouds/shadowFrame.ts
// Frame of one beer-shadow-map cascade: a square of ±halfExtent in the plane perpendicular to the
// sun through the camera, texel-snapped so it does not shimmer as the camera moves; each texel's
// ray starts rayStart along the sun from that plane, above the cloud tops, and marches towards −sun.
// World space (x = E, y = U, z = −N), metres.

import { Vector3 } from 'three';

export interface CascadeFrame {
    centre: Vector3;
    right: Vector3;
    up: Vector3;
    halfExtent: number;
    rayStart: number;
}

const Y = new Vector3(0, 1, 0);
const NORTH = new Vector3(0, 0, -1);

export function cascadeFrame(sunWorld: Vector3, camera: Vector3, halfExtent: number, mapSize: number, topHeight: number): CascadeFrame {
    const s = sunWorld.clone().normalize();
    const right = new Vector3().crossVectors(Math.abs(s.y) > 0.99 ? NORTH : Y, s).normalize();
    const up = new Vector3().crossVectors(s, right).normalize();
    const texel = (2 * halfExtent) / mapSize;
    const a = Math.round(camera.dot(right) / texel) * texel;
    const b = Math.round(camera.dot(up) / texel) * texel;
    const centre = new Vector3().addScaledVector(right, a).addScaledVector(up, b).addScaledVector(s, camera.dot(s));
    // Corners sit at most halfExtent below the centre (right is horizontal, |up.y| ≤ 1).
    const rayStart = Math.min((topHeight + halfExtent + Math.max(0, -centre.y)) / Math.max(s.y, 0.01) + 1000, 4e6);
    return { centre, right, up, halfExtent, rayStart };
}
```

```ts file=src/lib/sim/atmosphere/clouds/globeUv.ts
// takram clouds' getCubeSphereUv (clouds.glsl) in JS, mirrored exactly by the TSL version in
// geometry.ts: the weather texture's UV on the globe. Used to move the weather with the wind.

export function cubeSphereUv(x: number, y: number, z: number): [number, number] {
    const len = Math.hypot(x, y, z);
    const n = [x / len, y / len, z / len];
    const f = n.map(Math.abs);
    let m: [number, number];
    if (f[1] > f[0] && f[1] > f[2]) m = n[1] > 0 ? [-n[0], n[2]] : [n[0], n[2]];
    else if (f[0] > f[1] && f[0] > f[2]) m = n[0] > 0 ? [n[1], n[2]] : [-n[1], n[2]];
    else m = n[2] > 0 ? [n[0], n[1]] : [n[0], -n[1]];
    const m2x = m[0] * m[0];
    const m2y = m[1] * m[1];
    const q = -2 * m2x + 2 * m2y - 3;
    const ux = Math.sqrt(Math.max(0, 1.5 + m2x - m2y - 0.5 * Math.sqrt(Math.max(0, -24 * m2x + q * q)))) * (m[0] > 0 ? 1 : -1);
    const uy = Math.sqrt(6 / (3 - ux * ux)) * m[1];
    return [ux * 0.5 + 0.5, uy * 0.5 + 0.5];
}

type V = { x: number; y: number; z: number };

/** Weather-UV change of a point p (ECEF) carried by velocity v (m/s, ECEF) over dt seconds. */
export function weatherUvDelta(p: V, v: V, dt: number): [number, number] {
    if (v.x === 0 && v.y === 0 && v.z === 0) return [0, 0];
    // Central difference over a 1 m displacement, scaled: linear in dt, no float cancellation.
    const len = Math.hypot(v.x, v.y, v.z);
    const d = { x: v.x / len, y: v.y / len, z: v.z / len };
    const [u1, v1] = cubeSphereUv(p.x + d.x, p.y + d.y, p.z + d.z);
    const [u0, v0] = cubeSphereUv(p.x - d.x, p.y - d.y, p.z - d.z);
    const k = (len * dt) / 2;
    return [(u1 - u0) * k, (v1 - v0) * k];
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `npx vitest run src/lib/sim/atmosphere/clouds`
Expected: PASS (5 files).

- [ ] **Step 5: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add src/lib/sim/atmosphere/clouds/
git commit -m "clouds port: pure modules — takram layers/intervals, quality presets, Bayer upscale order, shadow-map cascade frame, cube-sphere UV + wind delta"
```

### Task 2: Cloud textures (takram's precomputed assets) and loader

**Files:**
- Create: `static/takram-clouds/{shape.bin,shape_detail.bin,local_weather.png,turbulence.png,LICENSE}` (copied from `@takram/three-clouds@0.7.6` `assets/`, npm pack into the scratchpad)
- Create: `src/lib/sim/atmosphere/clouds/assets.ts`
- Test: `src/lib/sim/atmosphere/clouds/assets.test.ts`

**Interfaces:**
- Produces: `parseVolume(buffer: ArrayBuffer, size: number): Data3DTexture`, `CloudTextures { shape, shapeDetail, localWeather, turbulence }`, `loadCloudTextures(base: string): Promise<CloudTextures>`.

- [ ] **Step 1: Write the failing test**

```ts file=src/lib/sim/atmosphere/clouds/assets.test.ts
import { describe, expect, it } from 'vitest';
import { RedFormat, RepeatWrapping } from 'three';
import { parseVolume } from './assets';

describe('parseVolume', () => {
    it('wraps a size³ R8 volume as a repeating 3D texture', () => {
        const t = parseVolume(new Uint8Array(4 * 4 * 4).buffer, 4);
        expect(t.image.width).toBe(4);
        expect(t.image.depth).toBe(4);
        expect(t.format).toBe(RedFormat);
        expect(t.wrapR).toBe(RepeatWrapping);
    });
    it('rejects a truncated file', () => {
        expect(() => parseVolume(new Uint8Array(10).buffer, 4)).toThrow(/64/);
    });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run src/lib/sim/atmosphere/clouds/assets.test.ts`
Expected: FAIL — module missing.

- [ ] **Step 3: Copy the assets and implement the loader**

```bash
S=/tmp/claude-1000/-home-denis-chGit-fcs-webgui/c38e070d-b660-49e1-8983-7035681ea4f1/scratchpad/tkclouds/package
mkdir -p static/takram-clouds && cp $S/assets/{shape.bin,shape_detail.bin,local_weather.png,turbulence.png} static/takram-clouds/
gh api repos/takram-design-engineering/three-geospatial/contents/LICENSE --jq .content | base64 -d > static/takram-clouds/LICENSE
```

```ts file=src/lib/sim/atmosphere/clouds/assets.ts
// takram three-clouds' precomputed textures (MIT, static/takram-clouds/LICENSE): the Perlin-Worley
// shape volume (128³ R8), the detail volume (32³ R8), the local-weather map (one layer per RGBA
// channel) and the turbulence map.

import { Data3DTexture, LinearFilter, LinearMipmapLinearFilter, NoColorSpace, RedFormat, RepeatWrapping, TextureLoader, UnsignedByteType, type Texture } from 'three';

export function parseVolume(buffer: ArrayBuffer, size: number): Data3DTexture {
    const data = new Uint8Array(buffer);
    if (data.length !== size ** 3) throw new Error(`cloud volume: expected ${size ** 3} bytes, got ${data.length}`);
    const t = new Data3DTexture(data, size, size, size);
    t.format = RedFormat;
    t.type = UnsignedByteType;
    t.minFilter = LinearFilter;
    t.magFilter = LinearFilter;
    t.wrapS = t.wrapT = t.wrapR = RepeatWrapping;
    t.colorSpace = NoColorSpace;
    t.needsUpdate = true;
    return t;
}

export interface CloudTextures {
    shape: Data3DTexture;
    shapeDetail: Data3DTexture;
    localWeather: Texture;
    turbulence: Texture;
}

async function fetchVolume(url: string, size: number): Promise<Data3DTexture> {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`cloud volume ${url}: HTTP ${res.status}`);
    return parseVolume(await res.arrayBuffer(), size);
}

async function loadMap(url: string, mipmaps: boolean): Promise<Texture> {
    const t = await new TextureLoader().loadAsync(url);
    t.wrapS = t.wrapT = RepeatWrapping;
    t.colorSpace = NoColorSpace;
    t.generateMipmaps = mipmaps;
    t.minFilter = mipmaps ? LinearMipmapLinearFilter : LinearFilter;
    t.magFilter = LinearFilter;
    t.needsUpdate = true;
    return t;
}

export async function loadCloudTextures(base: string): Promise<CloudTextures> {
    const [shape, shapeDetail, localWeather, turbulence] = await Promise.all([
        fetchVolume(`${base}/shape.bin`, 128),
        fetchVolume(`${base}/shape_detail.bin`, 32),
        loadMap(`${base}/local_weather.png`, true),
        loadMap(`${base}/turbulence.png`, false),
    ]);
    return { shape, shapeDetail, localWeather, turbulence };
}
```

- [ ] **Step 4: Run it to verify it passes**

Run: `npx vitest run src/lib/sim/atmosphere/clouds/assets.test.ts`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add static/takram-clouds src/lib/sim/atmosphere/clouds/assets.ts src/lib/sim/atmosphere/clouds/assets.test.ts
git commit -m "clouds port: takram's precomputed cloud textures (MIT) bundled under static/, loader"
```

### Task 3: Takram-free shared state — output target, composite, material shadow switch

**Files:**
- Create: `src/lib/sim/atmosphere/cloudsState.ts` (stores), `src/lib/sim/atmosphere/cloudsOutput.ts` (output target + composite), `src/lib/sim/clouds/shadowSample.ts`
- Modify: `src/lib/sim/clouds/field.ts` (`cloudReceivedShadow` switches to the takram shadow when enabled)
- Test: `src/lib/sim/atmosphere/cloudsState.test.ts`

**Interfaces:**
- Produces: `takramCloudsActive: Writable<boolean>`, `takramCloudsUnavailable: Writable<boolean>`; `cloudsOutputTarget: RenderTarget`, `compositeClouds(color, depth)`; `takramShadowTarget: RenderTarget`, `takramShadow { enabled, centre, right, up, halfExtent }` (uniform nodes), `takramCloudShadow(p)`.

- [ ] **Step 1: Write the failing test**

```ts file=src/lib/sim/atmosphere/cloudsState.test.ts
import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { takramCloudsActive, takramCloudsUnavailable } from './cloudsState';
import { takramShadow } from '$lib/sim/clouds/shadowSample';

describe('takram clouds shared state', () => {
    it('starts inactive, available, with the material shadow off', () => {
        expect(get(takramCloudsActive)).toBe(false);
        expect(get(takramCloudsUnavailable)).toBe(false);
        expect(takramShadow.enabled.value).toBe(0);
    });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run src/lib/sim/atmosphere/cloudsState.test.ts`
Expected: FAIL — modules missing.

- [ ] **Step 3: Implement**

```ts file=src/lib/sim/atmosphere/cloudsState.ts
// Whether the takram clouds are drawing and whether they failed to load — plain stores, so the
// sidebar and the render pipeline can read them on any route without importing takram.
import { writable } from 'svelte/store';

export const takramCloudsActive = writable(false);
export const takramCloudsUnavailable = writable(false);
```

```ts file=src/lib/sim/atmosphere/cloudsOutput.ts
// The takram clouds' resolved image, shared with the render pipeline without importing takram: the
// clouds renderer resolves into this target (its texture object never changes), and the pipeline
// composites it over the aerial-perspective scene where the scene depth is background.
import { HalfFloatType } from 'three';
import { RenderTarget } from 'three/webgpu';
import { screenUV, select, texture, vec4 } from 'three/tsl';

export const cloudsOutputTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });

/** takram cloudsEffect.frag: colour · (1 − clouds.a) + clouds.rgb (premultiplied), sky pixels only. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function compositeClouds(color: any, depth: any): any {
    const clouds = texture(cloudsOutputTarget.texture, screenUV);
    return select(depth.r.greaterThanEqual(1), vec4(color.rgb.mul(clouds.a.oneMinus()).add(clouds.rgb), color.a), color);
}
```

```ts file=src/lib/sim/clouds/shadowSample.ts
// Takram-clouds sun shadow for sun-lit materials (hull, foils, water), without importing takram: the
// near beer shadow map (the clouds renderer draws it into takramShadowTarget), its frame, and the
// lookup. Texels: r front depth (km), g mean extinction, b max optical depth, a optical-depth tail;
// below the clouds the optical depth is b + a.
import { HalfFloatType, Vector3 } from 'three';
import { RenderTarget } from 'three/webgpu';
import { Fn, dot, exp, float, min, mix, smoothstep, texture, uniform, vec2 } from 'three/tsl';

export const takramShadowTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });

export const takramShadow = {
    /** 1 while the takram clouds draw with the sun up (set by the clouds renderer). */
    enabled: uniform(0),
    centre: uniform(new Vector3()),
    right: uniform(new Vector3(1, 0, 0)),
    up: uniform(new Vector3(0, 0, -1)),
    halfExtent: uniform(6000),
};

const shadowMap = texture(takramShadowTarget.texture);

/** Direct-sun transmittance through the takram clouds above world position p (1 off the map). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const takramCloudShadow = Fn(([p]: [any]) => {
    const s = takramShadow;
    const d = p.sub(s.centre);
    const st = vec2(dot(d, s.right), dot(d, s.up)).div(s.halfExtent.mul(2)).add(0.5).toVar();
    const edge = min(min(st.x, st.y), min(float(1).sub(st.x), float(1).sub(st.y)));
    const t = shadowMap.sample(st).level(0);
    return mix(float(1), exp(t.b.add(t.a).negate()), smoothstep(0, 0.05, edge));
});
```

In `src/lib/sim/clouds/field.ts`: add `If` to the `three/tsl` import, import `{ takramCloudShadow, takramShadow } from './shadowSample'`, and replace `cloudReceivedShadow` with:

```ts
/** receivedShadowNode for sun-lit materials: the light's shadow × the cloud transmittance above
 *  the fragment — takram's beer shadow map under the Atmosphere sky's clouds, else ours (dims
 *  direct sun only; environment light is untouched). */
// Cast: @types/three types receivedShadowNode as `() => Node`, but three calls it with the shadow
// term (see NodeMaterial.receivedShadowNode docs).
export const cloudReceivedShadow = Fn(([shadow]: [any]) => {
    const t = float(1).toVar();
    If(takramShadow.enabled.greaterThan(0.5), () => {
        t.assign(takramCloudShadow(positionWorld));
    }).Else(() => {
        t.assign(cloudShadow(positionWorld));
    });
    return shadow.mul(t);
}) as unknown as NonNullable<NodeMaterial['receivedShadowNode']>;
```

- [ ] **Step 4: Run the tests**

Run: `npx vitest run` then `npm run check`
Expected: all pass; check shows only the 7 pre-existing errors.

- [ ] **Step 5: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add src/lib/sim/atmosphere/cloudsState.ts src/lib/sim/atmosphere/cloudsState.test.ts src/lib/sim/atmosphere/cloudsOutput.ts src/lib/sim/clouds/shadowSample.ts src/lib/sim/clouds/field.ts
git commit -m "clouds port: takram-free shared state — output target + composite, near shadow map lookup, material shadow switch"
```

### Task 4: TSL building blocks — geometry, weather/media, scattering

**Files:**
- Create: `src/lib/sim/atmosphere/clouds/geometry.ts`, `media.ts`, `scattering.ts`

**Interfaces:**
- Consumes: `LayerUniformValues` (Task 1).
- Produces: `remapClamped(x, a, b)`, `raySphere(o, d, r) → { near, far }`, `rayIntersectsGround(o, d, R)`, `cubeSphereUv(p)` (TSL); `cloudsUniforms`, `setLayerUniforms(v)`, `insideLayerIntervals(h)`, `CloudTextureNodes`, `createMedia(tex, opts) → { sampleWeather(uv, height, mip) → { heightFraction, density }, sampleMedia(w, position, uv, mip, jitter) → { weight, scattering, extinction } }`; `phaseFunction(cosTheta, attenuation)`, `octavePhases(cosTheta, octaves)`, `multipleScattering(opticalDepth, phases)`.

These are shader code: no unit test can execute them (node has no GPU). They are verified by `npm run check` here and compiled/rendered in the browser from Task 6 on; Task 1's JS `cubeSphereUv` is the reference the TSL one mirrors.

- [ ] **Step 1: Implement**

```ts file=src/lib/sim/atmosphere/clouds/geometry.ts
// Small TSL helpers from takram's core shaders (math, raySphereIntersection) and clouds.glsl.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { If, abs, dot, float, length, max, normalize, saturate, select, sqrt, vec2 } from 'three/tsl';

type N = any;
const nd = (v: N): N => (typeof v === 'number' ? float(v) : v);

export const remapClamped = (x: N, a: N, b: N): N => saturate(nd(x).sub(a).div(nd(b).sub(a)));

/** Ray (origin o, unit direction d) vs sphere of radius r at the origin: distances, −1 if missed.
 *  |o|² − r² is computed as (|o| − r)(|o| + r): ECEF metres squared lose float precision. */
export function raySphere(o: N, d: N, r: N): { near: N; far: N } {
    const b = dot(o, d).toVar();
    const lo = length(o);
    const c = lo.sub(r).mul(lo.add(r));
    const disc = b.mul(b).sub(c).toVar();
    const s = sqrt(max(disc, 0));
    const hit = disc.greaterThanEqual(0);
    return { near: select(hit, b.negate().sub(s), float(-1)), far: select(hit, b.negate().add(s), float(-1)) };
}

/** takram rayIntersectsGround: the ray points down and passes within the bottom sphere. */
export function rayIntersectsGround(o: N, d: N, bottomRadius: N): N {
    const r = length(o);
    const mu = dot(o, d).div(r);
    return mu.lessThan(0).and(r.mul(sqrt(max(float(1).sub(mu.mul(mu)), 0))).lessThanEqual(bottomRadius));
}

/** takram getCubeSphereUv (mirrored by globeUv.ts). */
export function cubeSphereUv(position: N): N {
    const n = normalize(position).toVar();
    const f = abs(n).toVar();
    const m = vec2(0).toVar();
    If(f.y.greaterThan(f.x).and(f.y.greaterThan(f.z)), () => {
        m.assign(select(n.y.greaterThan(0), vec2(n.x.negate(), n.z), n.xz));
    }).ElseIf(f.x.greaterThan(f.y).and(f.x.greaterThan(f.z)), () => {
        m.assign(select(n.x.greaterThan(0), n.yz, vec2(n.y.negate(), n.z)));
    }).Else(() => {
        m.assign(select(n.z.greaterThan(0), n.xy, vec2(n.x, n.y.negate())));
    });
    const m2 = m.mul(m).toVar();
    const q = dot(m2, vec2(-2, 2)).sub(3).toVar();
    const inner = sqrt(max(m2.x.mul(-24).add(q.mul(q)), 0));
    const ux = sqrt(max(float(1.5).add(m2.x).sub(m2.y).sub(inner.mul(0.5)), 0)).mul(select(m.x.greaterThan(0), float(1), float(-1))).toVar();
    const uy = sqrt(float(6).div(float(3).sub(ux.mul(ux)))).mul(m.y);
    return vec2(ux, uy).mul(0.5).add(0.5);
}
```

```ts file=src/lib/sim/atmosphere/clouds/media.ts
// takram clouds.glsl + parameters.glsl in TSL: the cloud-layer uniforms, weather sampling and the
// participating media (density, scattering, extinction). ECEF metres.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector2, Vector3, Vector4 } from 'three';
import { If, dot, exp, float, length, max, mix, normalize, pow, saturate, uniform, vec3, vec4 } from 'three/tsl';
import type { LayerUniformValues } from './layers';
import { remapClamped } from './geometry';

type N = any;

export const cloudsUniforms = {
    coverage: uniform(0.3),
    localWeatherRepeat: uniform(new Vector2(100, 100)),
    localWeatherOffset: uniform(new Vector2()),
    shapeRepeat: uniform(new Vector3().setScalar(0.0003)),
    shapeOffset: uniform(new Vector3()),
    shapeDetailRepeat: uniform(new Vector3().setScalar(0.006)),
    shapeDetailOffset: uniform(new Vector3()),
    turbulenceRepeat: uniform(new Vector2(20, 20)),
    turbulenceDisplacement: uniform(350),
    scatteringCoefficient: uniform(1),
    absorptionCoefficient: uniform(0),
    skyLightScale: uniform(1),
    groundBounceScale: uniform(1),
    powderScale: uniform(0.8),
    powderExponent: uniform(150),
    minLayerHeights: uniform(new Vector4()),
    maxLayerHeights: uniform(new Vector4()),
    minIntervalHeights: uniform(new Vector3()),
    maxIntervalHeights: uniform(new Vector3()),
    densityScales: uniform(new Vector4()),
    shapeAmounts: uniform(new Vector4()),
    shapeDetailAmounts: uniform(new Vector4()),
    weatherExponents: uniform(new Vector4(1, 1, 1, 1)),
    shapeAlteringBiases: uniform(new Vector4()),
    coverageFilterWidths: uniform(new Vector4()),
    expTerms: uniform(new Vector4()),
    exponents: uniform(new Vector4()),
    linearTerms: uniform(new Vector4()),
    constantTerms: uniform(new Vector4()),
    minHeight: uniform(0),
    maxHeight: uniform(0),
    shadowBottomHeight: uniform(0),
    /** Top of the shadow-casting layers; 0 disables the beer shadow map lookups. */
    shadowTopHeight: uniform(0),
    shadowLayerMask: uniform(new Vector4()),
};

export function setLayerUniforms(v: LayerUniformValues): void {
    const u = cloudsUniforms;
    u.minLayerHeights.value.fromArray(v.minLayerHeights);
    u.maxLayerHeights.value.fromArray(v.maxLayerHeights);
    u.minIntervalHeights.value.fromArray(v.minIntervalHeights);
    u.maxIntervalHeights.value.fromArray(v.maxIntervalHeights);
    u.densityScales.value.fromArray(v.densityScales);
    u.shapeAmounts.value.fromArray(v.shapeAmounts);
    u.shapeDetailAmounts.value.fromArray(v.shapeDetailAmounts);
    u.weatherExponents.value.fromArray(v.weatherExponents);
    u.shapeAlteringBiases.value.fromArray(v.shapeAlteringBiases);
    u.coverageFilterWidths.value.fromArray(v.coverageFilterWidths);
    u.expTerms.value.fromArray(v.expTerms);
    u.exponents.value.fromArray(v.exponents);
    u.linearTerms.value.fromArray(v.linearTerms);
    u.constantTerms.value.fromArray(v.constantTerms);
    u.minHeight.value = v.minHeight;
    u.maxHeight.value = v.maxHeight;
    u.shadowBottomHeight.value = v.shadowBottomHeight;
    u.shadowTopHeight.value = v.shadowTopHeight;
    u.shadowLayerMask.value.fromArray(v.shadowLayerMask);
}

/** Inside a gap between layers (nothing to sample). */
export function insideLayerIntervals(h: N): N {
    const u = cloudsUniforms;
    const inside = (c: 'x' | 'y' | 'z') => h.greaterThan(u.minIntervalHeights[c]).and(h.lessThan(u.maxIntervalHeights[c]));
    return inside('x').or(inside('y')).or(inside('z'));
}

export interface CloudTextureNodes {
    shape: N;
    shapeDetail: N;
    localWeather: N;
    turbulence: N;
}

export interface MediaOptions {
    shapeDetail: boolean;
    turbulence: boolean;
    /** Beer shadow maps: only the shadow-casting layers. */
    shadowMask: boolean;
}

export interface WeatherSample { heightFraction: N; density: N }
export interface MediaSample { weight: N; scattering: N; extinction: N }

export function createMedia(tex: CloudTextureNodes, opts: MediaOptions) {
    const u = cloudsUniforms;

    // Semi-circle rounding of the clouds towards the top.
    const shapeAltering = (hf: N): N => {
        const x = pow(hf, u.shapeAlteringBiases).mul(2).sub(1).clamp(-1, 1);
        return vec4(1).sub(x.mul(x));
    };
    const layerDensity = (hf: N): N => u.expTerms.mul(exp(u.exponents.mul(hf))).add(u.linearTerms.mul(hf)).add(u.constantTerms);

    function sampleWeather(uv: N, height: N, mipLevel: N): WeatherSample {
        const heightFraction = remapClamped(vec4(height), u.minLayerHeights, u.maxLayerHeights).toVar();
        let local = pow(tex.localWeather.sample(uv.mul(u.localWeatherRepeat).add(u.localWeatherOffset)).level(mipLevel), u.weatherExponents);
        if (opts.shadowMask) local = local.mul(u.shadowLayerMask);
        // Skybolt's coverage modulation.
        const factor = vec4(1).sub(u.coverage.mul(shapeAltering(heightFraction))).toVar();
        const density = remapClamped(mix(local, vec4(1), u.coverageFilterWidths), factor, factor.add(u.coverageFilterWidths)).toVar();
        return { heightFraction, density };
    }

    function sampleMedia(w: WeatherSample, position: N, uv: N, mipLevel: N, jitter: N): MediaSample {
        const evolution = normalize(position).negate().mul(length(u.localWeatherOffset).mul(2e4));
        let turbulence: N = vec3(0);
        if (opts.turbulence) {
            const t = tex.turbulence.sample(uv.mul(u.localWeatherRepeat).mul(u.turbulenceRepeat)).level(0).rgb;
            turbulence = t.mul(2).sub(1).mul(u.turbulenceDisplacement).mul(dot(w.density, remapClamped(w.heightFraction, vec4(0.3), vec4(0)))).toVar();
        }
        const shape = tex.shape.sample(position.add(evolution).add(turbulence).mul(u.shapeRepeat).add(u.shapeOffset)).level(0).r;
        const density = remapClamped(w.density, vec4(float(1).sub(shape)).mul(u.shapeAmounts), vec4(1)).toVar();
        if (opts.shapeDetail) {
            If(mipLevel.mul(0.5).add(jitter.sub(0.5).mul(0.5)).lessThan(0.5), () => {
                const detail = tex.shapeDetail.sample(position.add(turbulence).mul(u.shapeDetailRepeat).add(u.shapeDetailOffset)).level(0).r;
                // Fluffy at the top, whippy at the bottom.
                const modifier = mix(vec4(pow(detail, 6)), vec4(float(1).sub(detail)), remapClamped(w.heightFraction, vec4(0.2), vec4(0.4)));
                const m = mix(vec4(0), modifier, u.shapeDetailAmounts);
                density.assign(remapClamped(density.mul(2), m.mul(0.5), vec4(1)));
            });
        }
        const d = saturate(density.mul(u.densityScales).mul(layerDensity(w.heightFraction))).toVar();
        const sum = d.x.add(d.y).add(d.z).add(d.w).toVar();
        const scattering = sum.mul(u.scatteringCoefficient).toVar();
        return {
            weight: d.div(max(sum, 1e-7)),
            scattering,
            extinction: sum.mul(u.absorptionCoefficient).add(scattering).toVar(),
        };
    }

    return { sampleWeather, sampleMedia };
}

export type Media = ReturnType<typeof createMedia>;
```

```ts file=src/lib/sim/atmosphere/clouds/scattering.ts
// takram clouds.frag scattering: two-lobe Henyey-Greenstein phase function and the multi-octave
// multiple-scattering approximation (Wrenninge, "Oz: The Great and Volumetric").
/* eslint-disable @typescript-eslint/no-explicit-any */
import { dot, exp, float, max, pow, vec2 } from 'three/tsl';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;
const G = [0.7, -0.2];      // SCATTER_ANISOTROPY_1 / _2
const LOBE_MIX = 0.5;       // SCATTER_ANISOTROPY_MIX

const henyeyGreenstein = (g: N, cosTheta: N): N => {
    const g2 = g.mul(g);
    return g2.oneMinus().div(max(vec2(1e-7), pow(g2.add(1).sub(g.mul(2).mul(cosTheta)), vec2(1.5)))).mul(RECIPROCAL_PI4);
};

/** Phase function with the anisotropy attenuated (Frostbite-style) by `attenuation`. */
export const phaseFunction = (cosTheta: N, attenuation = 1): N =>
    dot(henyeyGreenstein(vec2(G[0] * attenuation, G[1] * attenuation), cosTheta), vec2(1 - LOBE_MIX, LOBE_MIX));

/** The octaves' phase values (constant along a ray): evaluate once, before the march. */
export function octavePhases(cosTheta: N, octaves: number): N[] {
    const out: N[] = [];
    for (let i = 0, c = 1; i < octaves; i++, c *= 0.5) out.push(phaseFunction(cosTheta, c).toVar());
    return out;
}

/** Σ aⁱ·exp(−τ·bⁱ)·phase(cⁱ), a = b = c = 0.5. */
export function multipleScattering(opticalDepth: N, phases: N[]): N {
    let s: N = float(0);
    phases.forEach((p, i) => {
        const k = 0.5 ** i;
        s = s.add(exp(opticalDepth.mul(-k)).mul(p).mul(k));
    });
    return s;
}
```

- [ ] **Step 2: Type-check**

Run: `npm run check`
Expected: only the 7 pre-existing errors.

- [ ] **Step 3: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add src/lib/sim/atmosphere/clouds/geometry.ts src/lib/sim/atmosphere/clouds/media.ts src/lib/sim/atmosphere/clouds/scattering.ts
git commit -m "clouds port: TSL building blocks — ray/sphere + cube-sphere UV, cloud-layer uniforms, weather and media sampling, phase function + multiple scattering"
```

### Task 5: Passes and the clouds renderer

**Files:**
- Create: `src/lib/sim/atmosphere/clouds/shadowPass.ts`, `cloudsPass.ts`, `resolvePass.ts`, `cloudsRenderer.ts`
- Modify: `src/lib/sim/atmosphere/runtime.ts` (`CloudsHandle`, `createClouds`)

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces: `CloudsRenderer` (`setSettings(s: CloudsSettings)`, `update(renderer, camera, sunWorld, dt)`, `dispose()`); `AtmosphereRuntime.createClouds(assetBase: string): Promise<CloudsHandle>`.

- [ ] **Step 1: Implement the shadow pass**

```ts file=src/lib/sim/atmosphere/clouds/shadowPass.ts
// takram shadow.frag in TSL: one beer-shadow-map cascade. Each texel marches the clouds from above
// the cloud tops towards −sun and stores (front depth km, mean extinction, max optical depth, tail).
// No temporal pass and no jitter (fixed steps are temporally stable; the spec's decision).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector3 } from 'three';
import { NodeMaterial } from 'three/webgpu';
import { Break, Continue, Fn, If, Loop, any, clamp, cos, dot, exp, float, length, max, min, screenUV, select, sin, uniform, vec2, vec4 } from 'three/tsl';
import type { CloudsQuality } from './quality';
import { cloudsUniforms, insideLayerIntervals, type Media } from './media';
import { cubeSphereUv, raySphere } from './geometry';

type N = any;

export interface CascadeUniforms { centre: N; right: N; up: N; halfExtent: N; rayStart: N; sunWorld: N }

export const createCascadeUniforms = (): CascadeUniforms => ({
    centre: uniform(new Vector3()),
    right: uniform(new Vector3(1, 0, 0)),
    up: uniform(new Vector3(0, 0, -1)),
    halfExtent: uniform(6000),
    rayStart: uniform(1e4),
    sunWorld: uniform(new Vector3(0, 1, 0)),
});

const OPTICAL_DEPTH_TAIL_SCALE = 2;

export function createShadowMaterial(ctx: N, media: Media, q: CloudsQuality['shadow'], c: CascadeUniforms, mipLevel: number): NodeMaterial {
    const u = cloudsUniforms;
    const main = Fn(() => {
        const P = ctx.parametersNode;
        const bottomRadius = P.bottomRadius.div(P.worldToUnit).toVar();
        const st = screenUV;
        const pWorld = c.centre
            .add(c.right.mul(st.x.sub(0.5).mul(2).mul(c.halfExtent)))
            .add(c.up.mul(st.y.sub(0.5).mul(2).mul(c.halfExtent)))
            .add(c.sunWorld.mul(c.rayStart));
        const origin = ctx.matrixWorldToECEF.mul(vec4(pWorld, 1)).xyz.add(ctx.altitudeCorrectionECEF).toVar();
        const dir = ctx.sunDirectionECEF.negate().toVar();
        const top = raySphere(origin, dir, bottomRadius.add(u.shadowTopHeight)).near;
        const bottom = raySphere(origin, dir, bottomRadius.add(u.shadowBottomHeight)).near;
        const rayNear = max(top, 0).toVar();
        const rayFar = select(bottom.lessThan(0), float(1e6), bottom).toVar();
        const rayOrigin = dir.mul(rayNear).add(origin).toVar();
        const maxRayDistance = max(rayFar.sub(rayNear), 0).toVar();
        const stepSize = clamp(maxRayDistance.div(q.maxIterationCount), q.minStepSize, q.maxStepSize).toVar();
        const rayDistance = stepSize.mul(0.5).toVar();
        const extinctionSum = float(0).toVar();
        const maxOpticalDepth = float(0).toVar();
        const tail = float(0).toVar();
        const transmittance = float(1).toVar();
        const weightedDistanceSum = float(0).toVar();
        const transmittanceSum = float(0).toVar();
        const count = float(0).toVar();
        const mip = float(mipLevel);
        Loop(q.maxIterationCount, () => {
            If(rayDistance.greaterThan(maxRayDistance), () => {
                Break();
            });
            const position = dir.mul(rayDistance).add(rayOrigin).toVar();
            const height = length(position).sub(bottomRadius).toVar();
            If(insideLayerIntervals(height), () => {
                rayDistance.addAssign(stepSize);
                Continue();
            });
            const uv = cubeSphereUv(position).toVar();
            const w = media.sampleWeather(uv, height, mip);
            If(any(w.density.greaterThan(vec4(q.minDensity))), () => {
                const m = media.sampleMedia(w, position, uv, mip, float(0.5));
                If(m.extinction.greaterThan(q.minExtinction), () => {
                    extinctionSum.addAssign(m.extinction);
                    maxOpticalDepth.addAssign(m.extinction.mul(stepSize));
                    transmittance.mulAssign(exp(m.extinction.mul(stepSize).negate()));
                    weightedDistanceSum.addAssign(rayDistance.mul(transmittance));
                    transmittanceSum.addAssign(transmittance);
                    count.addAssign(1);
                });
            });
            If(transmittance.lessThanEqual(q.minTransmittance), () => {
                // Most optical depth sits beyond the minimum-transmittance point (takram's tail).
                tail.assign(min(stepSize.mul(OPTICAL_DEPTH_TAIL_SCALE).mul(exp(float(1).sub(count))), stepSize.mul(0.5)));
                Break();
            });
            rayDistance.addAssign(stepSize);
        });
        const frontDepth = min(weightedDistanceSum.div(max(transmittanceSum, 1e-7)), maxRayDistance);
        return select(
            count.greaterThan(0),
            vec4(frontDepth.div(1000), extinctionSum.div(max(count, 1)), maxOpticalDepth, tail),
            vec4(maxRayDistance.div(1000), 0, 0, 0),
        );
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.name = 'TakramCloudsShadow';
    return material;
}

/** takram readShadowOpticalDepth / sampleShadowOpticalDepth over two fixed cascades (near, far). */
export function createShadowSampler(ctx: N, near: { map: N; c: CascadeUniforms }, far: { map: N; c: CascadeUniforms }, ecefToWorld: N, texelSize: N, pcfSamples: number) {
    const u = cloudsUniforms;
    const cascadeUv = (world: N, c: CascadeUniforms): N => {
        const d = world.sub(c.centre);
        return vec2(dot(d, c.right), dot(d, c.up)).div(c.halfExtent.mul(2)).add(0.5);
    };
    const inside = (st: N): N => st.x.greaterThan(0).and(st.x.lessThan(1)).and(st.y.greaterThan(0)).and(st.y.lessThan(1));
    const read = (map: N, st: N, toTop: N, offset: N): N => {
        const s = map.sample(st).level(0);
        const toFront = max(toTop.sub(offset).sub(s.r.mul(1000)), 0);
        return min(s.b.add(s.a), s.g.mul(toFront));
    };
    const readPcf = (map: N, st: N, toTop: N, offset: N, radius: N, phi: N): N => {
        if (pcfSamples <= 1) return read(map, st, toTop, offset);
        const out = float(0).toVar();
        If(radius.lessThan(0.1), () => {
            out.assign(read(map, st, toTop, offset));
        }).Else(() => {
            let sum: N = float(0);
            for (let i = 0; i < pcfSamples; i++) {
                // Vogel disk.
                const r = Math.sqrt((i + 0.5) / pcfSamples);
                const theta = phi.add(i * 2.399963229728653);
                const o = vec2(cos(theta), sin(theta)).mul(r).mul(radius).mul(texelSize);
                sum = sum.add(read(map, st.add(o), toTop, offset));
            }
            out.assign(sum.div(pcfSamples));
        });
        return out;
    };
    return (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N): N => {
        const od = float(0).toVar();
        const toTop = raySphere(position, ctx.sunDirectionECEF, bottomRadius.add(u.shadowTopHeight)).far.toVar();
        If(toTop.greaterThan(0), () => {
            const world = ecefToWorld.mul(vec4(position.sub(ctx.altitudeCorrectionECEF), 1)).xyz.toVar();
            const stN = cascadeUv(world, near.c).toVar();
            const stF = cascadeUv(world, far.c).toVar();
            If(inside(stN), () => {
                od.assign(readPcf(near.map, stN, toTop, distanceOffset, radius, phi));
            }).ElseIf(inside(stF), () => {
                od.assign(readPcf(far.map, stF, toTop, distanceOffset, radius, phi));
            });
        });
        return od;
    };
}
```

- [ ] **Step 2: Implement the clouds pass**

```ts file=src/lib/sim/atmosphere/clouds/cloudsPass.ts
// takram clouds.vert + clouds.frag in TSL: the primary march at quarter resolution. Low-res texel
// t casts its ray through full-res pixel 4t + (this frame's Bayer sub-pixel); it writes the clouds'
// luminance (premultiplied, with aerial perspective to the clouds' front) and alpha, and
// (front depth km, velocity) for the temporal resolve. The march ignores scene depth (the spec).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Matrix4, Vector2 } from 'three';
import { NodeMaterial } from 'three/webgpu';
import {
    Break, Continue, Fn, If, Loop, any, dot, exp, float, fract, interleavedGradientNoise, length, log2, max, min, mix,
    normalize, outputStruct, property, screenCoordinate, select, uniform, vec2, vec3, vec4,
} from 'three/tsl';
import { getIndirectLuminanceToPoint, getSplitScalarIlluminance } from '@takram/three-atmosphere/webgpu';
import type { CloudsQuality } from './quality';
import { cloudsUniforms, insideLayerIntervals, type Media } from './media';
import { cubeSphereUv, rayIntersectsGround, raySphere, remapClamped } from './geometry';
import { multipleScattering, octavePhases } from './scattering';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;
const MAX_SHADOW_FILTER_RADIUS = 6;

export interface PassUniforms {
    fullResolution: N;
    lowResolution: N;
    jitter: N;
    currentSub: N;
    frame: N;
    inverseProjection: N;
    cameraWorld: N;
    prevViewProjection: N;
    ecefToWorld: N;
    shadowTexel: N;
}

export const createPassUniforms = (): PassUniforms => ({
    fullResolution: uniform(new Vector2(1, 1)),
    lowResolution: uniform(new Vector2(1, 1)),
    jitter: uniform(new Vector2(0.125, 0.125)),
    currentSub: uniform(new Vector2()),
    frame: uniform(0),
    inverseProjection: uniform(new Matrix4()),
    cameraWorld: uniform(new Matrix4()),
    prevViewProjection: uniform(new Matrix4()),
    ecefToWorld: uniform(new Matrix4()),
    shadowTexel: uniform(1 / 512),
});

type ShadowSampler = (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N) => N;

const clipToUv = (c: N): N => vec2(c.x.div(c.w).mul(0.5).add(0.5), c.y.div(c.w).mul(-0.5).add(0.5));

export function createCloudsMaterial(ctx: N, media: Media, shadow: ShadowSampler, q: CloudsQuality, pu: PassUniforms): NodeMaterial {
    const u = cloudsUniforms;
    const colorOut = property('vec4');
    const depthVelocityOut = property('vec4');

    const main = Fn(() => {
        const P = ctx.parametersNode;
        const worldToUnit = P.worldToUnit;
        const bottomRadius = P.bottomRadius.div(worldToUnit).toVar();
        const sunDirection = ctx.sunDirectionECEF;

        // Ray through the full-res pixel this texel stands for this frame.
        const texel = screenCoordinate.xy.floor();
        const uvFull = texel.mul(4).add(pu.jitter.mul(4)).div(pu.fullResolution).toVar();
        const clip = pu.inverseProjection.mul(vec4(uvFull.x.mul(2).sub(1), uvFull.y.mul(-2).add(1), 0.5, 1));
        const worldDir = normalize(pu.cameraWorld.mul(vec4(clip.xyz.div(clip.w), 0)).xyz).toVar();
        const rayDirection = normalize(ctx.matrixWorldToECEF.mul(vec4(worldDir, 0)).xyz).toVar();
        const cameraPosition = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
        const cameraHeight = ctx.cameraHeight;
        const cosTheta = dot(sunDirection, rayDirection).toVar();
        const phases = octavePhases(cosTheta, q.multiScatteringOctaves);
        const jitter = fract(interleavedGradientNoise(texel.add(0.5)).add(pu.frame.mul(0.618034))).toVar();
        const pcfPhi = interleavedGradientNoise(texel.add(pu.jitter.mul(37))).mul(Math.PI * 2).toVar();

        // Sun and sky light: interpolated between the layers' bottom and top above the camera
        // (takram's vertex-stage approximation), or per sample on High. Ground light at the camera.
        const surfaceN = normalize(cameraPosition);
        const lMin = getSplitScalarIlluminance(surfaceN.mul(bottomRadius.add(u.minHeight)).mul(worldToUnit), sunDirection).toConst();
        const lMax = getSplitScalarIlluminance(surfaceN.mul(bottomRadius.add(u.maxHeight)).mul(worldToUnit), sunDirection).toConst();
        const lGround = getSplitScalarIlluminance(cameraPosition.mul(worldToUnit), sunDirection).toConst();
        const minSun = lMin.get('direct').toVar();
        const minSky = lMin.get('indirect').toVar();
        const maxSun = lMax.get('direct').toVar();
        const maxSky = lMax.get('indirect').toVar();
        const groundSun = lGround.get('direct').toVar();
        const groundSky = lGround.get('indirect').toVar();
        const sunSky = (position: N, height: N): { sun: N; sky: N } => {
            if (q.accurateSunSkyLight) {
                const l = getSplitScalarIlluminance(position.mul(worldToUnit), sunDirection).toConst();
                return { sun: l.get('direct'), sky: l.get('indirect') };
            }
            const a = remapClamped(height, u.minHeight, u.maxHeight);
            return { sun: mix(minSun, maxSun, a), sky: mix(minSky, maxSky, a) };
        };

        // Secondary march (to the sun / to the ground): optical depth over growing steps.
        const marchOpticalDepth = (origin: N, dir: N, maxIter: number, mipLevel: N): { opticalDepth: N; rayDistance: N } => {
            const opticalDepth = float(0.5).toVar();   // takram's fudge when no step is taken
            const rayDistance = float(0).toVar();
            if (maxIter === 0) return { opticalDepth, rayDistance };
            const count = max(float(maxIter + 1).sub(mipLevel.mul(maxIter)).sub(jitter), 0).floor().toVar();
            If(count.greaterThanEqual(1), () => {
                opticalDepth.assign(0);
                const step = float(q.minSecondaryStepSize).div(count).toVar();
                const next = step.mul(jitter).toVar();
                Loop(maxIter, ({ i }: { i: N }) => {
                    If(float(i).greaterThanEqual(count), () => {
                        Break();
                    });
                    rayDistance.assign(next);
                    const position = dir.mul(next).add(origin).toVar();
                    const uv = cubeSphereUv(position).toVar();
                    const w = media.sampleWeather(uv, length(position).sub(bottomRadius), mipLevel);
                    const m = media.sampleMedia(w, position, uv, mipLevel, jitter);
                    opticalDepth.addAssign(m.extinction.mul(step));
                    next.addAssign(step);
                    step.mulAssign(q.secondaryStepScale);
                });
            });
            return { opticalDepth, rayDistance };
        };

        // Ray segment through the cloud layers (takram getRayNearFar).
        const ground = rayIntersectsGround(cameraPosition, rayDirection, bottomRadius).toVar();
        const sMin = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.minHeight));
        const sMax = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.maxHeight));
        const rayNear = float(-1).toVar();
        const rayFar = float(-1).toVar();
        If(cameraHeight.lessThan(u.minHeight), () => {
            If(ground.not(), () => {
                rayNear.assign(sMin.far);
                rayFar.assign(min(sMax.far, q.maxRayDistance));
            });
        }).ElseIf(cameraHeight.lessThan(u.maxHeight), () => {
            rayNear.assign(0);
            rayFar.assign(select(ground, sMin.near, sMax.far));
        }).Else(() => {
            rayNear.assign(sMax.near);
            rayFar.assign(select(ground, sMin.near, sMax.far));
        });

        const color = vec4(0).toVar();
        const frontDepth = float(-1).toVar();
        If(rayNear.greaterThanEqual(0).and(rayFar.greaterThan(rayNear)), () => {
            const rayOrigin = rayDirection.mul(rayNear).add(cameraPosition).toVar();
            const maxRayDistance = rayFar.sub(rayNear).toVar();
            const stepSize = float(q.minStepSize).add(rayNear.mul(q.perspectiveStepScale - 1)).toVar();
            const rayDistance = stepSize.mul(jitter).mul(2).toVar();
            const radiance = vec3(0).toVar();
            const transmittance = float(1).toVar();
            const weightedDistanceSum = float(0).toVar();
            const transmittanceSum = float(0).toVar();
            Loop(q.maxIterationCount, () => {
                If(rayDistance.greaterThan(maxRayDistance), () => {
                    Break();
                });
                const position = rayDirection.mul(rayDistance).add(rayOrigin).toVar();
                const height = length(position).sub(bottomRadius).toVar();
                const mipLevel = log2(max(float(1), rayDistance.mul(1e-5).add(1))).toVar();
                If(insideLayerIntervals(height), () => {
                    stepSize.mulAssign(q.perspectiveStepScale);
                    rayDistance.addAssign(mix(stepSize, q.maxStepSize, min(mipLevel, 1)));
                    Continue();
                });
                const uv = cubeSphereUv(position).toVar();
                const w = media.sampleWeather(uv, height, mipLevel);
                If(any(w.density.greaterThan(vec4(q.minDensity))).not(), () => {
                    // Longer steps through empty space.
                    stepSize.mulAssign(q.perspectiveStepScale);
                    rayDistance.addAssign(mix(stepSize, q.maxStepSize, min(mipLevel, 1)));
                    Continue();
                });
                const m = media.sampleMedia(w, position, uv, mipLevel, jitter);
                If(m.extinction.greaterThan(q.minExtinction), () => {
                    const light = sunSky(position, height);
                    const surfaceNormal = normalize(position).toVar();
                    const toSun = marchOpticalDepth(position, sunDirection, q.maxIterationCountToSun, mipLevel);
                    const opticalDepth = toSun.opticalDepth.toVar();
                    If(height.lessThan(u.shadowTopHeight), () => {
                        // Beer shadow map beyond the marched distance; PCF only with the sun low.
                        const radius = remapClamped(dot(sunDirection, surfaceNormal), float(0.1), float(0)).mul(MAX_SHADOW_FILTER_RADIUS);
                        opticalDepth.addAssign(shadow(position, toSun.rayDistance, radius, pcfPhi, bottomRadius));
                    });
                    const L = light.sun.mul(multipleScattering(opticalDepth, phases)).toVar();
                    if (q.maxIterationCountToGround > 0) {
                        If(height.lessThan(u.shadowTopHeight).and(mipLevel.lessThan(0.5)), () => {
                            const toGround = marchOpticalDepth(position, surfaceNormal.negate(), q.maxIterationCountToGround, mipLevel);
                            const groundIrradiance = groundSky.add(groundSun.mul(float(1).sub(u.coverage)));
                            const bounced = groundIrradiance.mul(0.3 / Math.PI).mul(exp(toGround.opticalDepth.negate()));
                            L.addAssign(bounced.mul(RECIPROCAL_PI4).mul(u.groundBounceScale));
                        });
                    }
                    // Crude sky gradient: better than none in the shadows.
                    const skyGradient = dot(w.heightFraction.mul(0.5).add(0.5), m.weight);
                    L.addAssign(light.sky.mul(RECIPROCAL_PI4).mul(skyGradient).mul(u.skyLightScale));
                    L.mulAssign(m.scattering);
                    L.mulAssign(float(1).sub(u.powderScale.mul(exp(m.extinction.mul(u.powderExponent).negate()))));
                    // Energy-conserving integration (Frostbite 2016, 5.6.3).
                    const t = exp(m.extinction.mul(stepSize).negate()).toVar();
                    radiance.addAssign(transmittance.mul(L.sub(L.mul(t)).div(max(m.extinction, 1e-7))));
                    transmittance.mulAssign(t);
                    // Aerial-perspective front (Frostbite 2016, 5.9.1).
                    weightedDistanceSum.addAssign(rayDistance.mul(transmittance));
                    transmittanceSum.addAssign(transmittance);
                });
                If(transmittance.lessThanEqual(q.minTransmittance), () => {
                    Break();
                });
                stepSize.mulAssign(q.perspectiveStepScale);
                rayDistance.addAssign(stepSize);
            });
            color.assign(vec4(radiance, remapClamped(transmittance, float(1), float(q.minTransmittance))));
            If(transmittanceSum.greaterThan(0), () => {
                frontDepth.assign(rayNear.add(weightedDistanceSum.div(transmittanceSum)));
            });
        });

        const depthVelocity = vec4(0).toVar();
        If(frontDepth.greaterThanEqual(0), () => {
            const frontPosition = rayDirection.mul(frontDepth).add(cameraPosition).toVar();
            const ap = getIndirectLuminanceToPoint(cameraPosition.mul(worldToUnit), frontPosition.mul(worldToUnit), vec2(0), sunDirection).toConst();
            color.assign(vec4(color.rgb.mul(ap.get('transmittance')).add(ap.get('luminance').mul(color.a)), color.a));
            const frontWorld = pu.ecefToWorld.mul(vec4(frontPosition.sub(ctx.altitudeCorrectionECEF), 1)).xyz;
            depthVelocity.assign(vec4(frontDepth.div(1000), uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(frontWorld, 1)))), 0));
        }).Else(() => {
            // No clouds: reproject the direction (at infinity).
            depthVelocity.assign(vec4(1e4, uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(worldDir, 0)))), 0));
        });
        colorOut.assign(color);
        depthVelocityOut.assign(depthVelocity);
        return color;
    });

    const material = new NodeMaterial();
    material.colorNode = main();
    material.outputNode = outputStruct(colorOut, depthVelocityOut);
    material.name = 'TakramClouds';
    return material;
}
```

- [ ] **Step 3: Implement the resolve pass**

```ts file=src/lib/sim/atmosphere/clouds/resolvePass.ts
// takram cloudsResolve.frag (TEMPORAL_UPSCALE) in TSL: full-res pixels marched this frame take the
// new low-res texel; the others reproject the history along the closest-depth velocity of their
// 3×3 low-res neighbourhood, variance-clipped against the new texels (γ = 2).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { NodeMaterial } from 'three/webgpu';
import { Fn, If, abs, clamp, float, ivec2, max, screenCoordinate, select, texture, vec4 } from 'three/tsl';
import type { Texture } from 'three';
import type { PassUniforms } from './cloudsPass';

type N = any;
const VARIANCE_GAMMA = 2;
const NEIGHBORS = [[-1, -1], [-1, 0], [-1, 1], [0, -1], [0, 0], [0, 1], [1, -1], [1, 0], [1, 1]];
const CROSS = [[1, 0], [0, -1], [0, 1], [-1, 0]];

// Playdead's AABB clip.
const clipAABB = (current: N, history: N, minColor: N, maxColor: N): N => {
    const pClip = maxColor.rgb.add(minColor.rgb).mul(0.5);
    const eClip = maxColor.rgb.sub(minColor.rgb).mul(0.5).add(1e-7);
    const vClip = history.sub(vec4(pClip, current.a));
    const a = abs(vClip.xyz.div(eClip));
    const ma = max(a.x, max(a.y, a.z));
    return select(ma.greaterThan(1), vec4(pClip, current.a).add(vClip.div(ma)), history);
};

export function createResolveMaterial(pu: PassUniforms, lowColor: Texture, lowDepthVelocity: Texture, history: Texture): NodeMaterial {
    const colorTex = texture(lowColor);
    const dvTex = texture(lowDepthVelocity);
    const main = Fn(() => {
        const p = screenCoordinate.xy.floor().toVar();
        const lowMax = ivec2(pu.lowResolution).sub(1);
        const low = ivec2(p.div(4).floor()).toVar();
        const at = (tex: N, dx: number, dy: number): N => tex.load(clamp(low.add(ivec2(dx, dy)), ivec2(0), lowMax));
        const current = at(colorTex, 0, 0).toVar();
        const out = current.toVar();
        const sub = p.sub(p.div(4).floor().mul(4));
        If(sub.x.equal(pu.currentSub.x).and(sub.y.equal(pu.currentSub.y)).not(), () => {
            const best = vec4(1e7, 0, 0, 0).toVar();
            for (const [x, y] of NEIGHBORS) {
                const n = at(dvTex, x, y).toVar();
                If(n.x.lessThan(best.x), () => {
                    best.assign(n);
                });
            }
            const prevUv = p.add(0.5).div(pu.fullResolution).sub(best.yz).toVar();
            If(prevUv.x.greaterThanEqual(0).and(prevUv.x.lessThanEqual(1)).and(prevUv.y.greaterThanEqual(0)).and(prevUv.y.lessThanEqual(1)), () => {
                const hist = texture(history, prevUv).level(0);
                // Variance clipping (Salvi 2016) over the new texel and its 4 neighbours.
                const m1 = current.toVar();
                const m2 = current.mul(current).toVar();
                for (const [x, y] of CROSS) {
                    const n = at(colorTex, x, y);
                    m1.addAssign(n);
                    m2.addAssign(n.mul(n));
                }
                const mean = m1.div(5);
                const sigma = max(m2.div(5).sub(mean.mul(mean)), vec4(0)).sqrt().mul(VARIANCE_GAMMA);
                const minColor = mean.sub(sigma);
                const maxColor = mean.add(sigma);
                out.assign(clipAABB(clamp(mean, minColor, maxColor), hist, minColor, maxColor));
            });
        });
        return max(out, vec4(float(0)));
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.name = 'TakramCloudsResolve';
    return material;
}
```

- [ ] **Step 4: Implement the renderer**

```ts file=src/lib/sim/atmosphere/clouds/cloudsRenderer.ts
// Runs the takram clouds each frame, before the render stage: beer shadow maps (near cascade into
// the shared takramShadowTarget the materials read, far cascade for the clouds' self-shadowing),
// the quarter-res march and the temporal resolve into cloudsOutputTarget (composited by the
// render pipeline). Wind moves the shape and weather textures. Materials are built per quality level
// on first use and cached.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { HalfFloatType, Matrix4, Vector2, Vector3, type Camera, type PerspectiveCamera } from 'three';
import { QuadMesh, RenderTarget, RendererUtils, type NodeMaterial, type WebGPURenderer } from 'three/webgpu';
import { texture, texture3D } from 'three/tsl';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { cloudsOutputTarget } from '../cloudsOutput';
import { takramShadow, takramShadowTarget } from '$lib/sim/clouds/shadowSample';
import type { CloudTextures } from './assets';
import { cloudsEnabled, layerUniformValues, presetLayers, type CloudsSettings, type LayerUniformValues } from './layers';
import { cloudsQuality } from './quality';
import { bayerJitter, bayerSubpixel } from './temporal';
import { cascadeFrame } from './shadowFrame';
import { weatherUvDelta } from './globeUv';
import { cloudsUniforms, createMedia, setLayerUniforms, type CloudTextureNodes } from './media';
import { createCascadeUniforms, createShadowMaterial, createShadowSampler, type CascadeUniforms } from './shadowPass';
import { createCloudsMaterial, createPassUniforms } from './cloudsPass';
import { createResolveMaterial } from './resolvePass';

const NEAR_EXTENT = 6000;
const FAR_EXTENT = 60000;

interface Materials { clouds: NodeMaterial; resolve: NodeMaterial; shadowNear: NodeMaterial; shadowFar: NodeMaterial }

export class CloudsRenderer {
    private readonly quad = new QuadMesh();
    private readonly low = new RenderTarget(1, 1, { count: 2, type: HalfFloatType, depthBuffer: false });
    private readonly resolve = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });
    private readonly farShadow = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });
    private readonly textures: CloudTextures;
    private readonly nodes: CloudTextureNodes;
    private readonly pass = createPassUniforms();
    private readonly near: CascadeUniforms = createCascadeUniforms();
    private readonly far: CascadeUniforms = createCascadeUniforms();
    private readonly materials = new Map<QualityLevel, Materials>();
    private settings: CloudsSettings | null = null;
    private layers: LayerUniformValues = layerUniformValues(presetLayers('clear'));
    private frame = 0;
    private fresh = true;
    private state: any = undefined;
    private readonly size = new Vector2();
    private readonly prevViewProjection = new Matrix4();
    private readonly camWorld = new Vector3();
    private readonly camECEF = new Vector3();
    private readonly windECEF = new Vector3();
    private readonly scratch = new Vector3();

    constructor(private readonly ctx: any, textures: CloudTextures) {
        this.textures = textures;
        this.nodes = {
            shape: texture3D(textures.shape),
            shapeDetail: texture3D(textures.shapeDetail),
            localWeather: texture(textures.localWeather),
            turbulence: texture(textures.turbulence),
        };
        this.low.textures[0].name = 'TakramClouds.color';
        this.low.textures[1].name = 'TakramClouds.depthVelocity';
    }

    setSettings(s: CloudsSettings): void {
        if (this.settings?.preset !== s.preset) {
            this.layers = layerUniformValues(presetLayers(s.preset));
            setLayerUniforms(this.layers);
            this.fresh = true;
        }
        cloudsUniforms.coverage.value = s.coverage;
        this.settings = s;
    }

    private materialsFor(level: QualityLevel): Materials {
        let m = this.materials.get(level);
        if (m) return m;
        const q = cloudsQuality(level);
        const shadowMedia = createMedia(this.nodes, { shapeDetail: false, turbulence: false, shadowMask: true });
        const media = createMedia(this.nodes, { shapeDetail: q.shapeDetail, turbulence: q.turbulence, shadowMask: false });
        const sampler = createShadowSampler(
            this.ctx,
            { map: texture(takramShadowTarget.texture), c: this.near },
            { map: texture(this.farShadow.texture), c: this.far },
            this.pass.ecefToWorld,
            this.pass.shadowTexel,
            q.shadowSampleCount,
        );
        m = {
            clouds: createCloudsMaterial(this.ctx, media, sampler, q, this.pass),
            resolve: createResolveMaterial(this.pass, this.low.textures[0], this.low.textures[1], cloudsOutputTarget.texture),
            shadowNear: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.near, 0),
            shadowFar: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.far, 1),
        };
        this.materials.set(level, m);
        return m;
    }

    update(renderer: WebGPURenderer, camera: Camera, sunWorld: Vector3, dt: number): void {
        const s = this.settings;
        if (!s || !cloudsEnabled(s.preset)) {
            takramShadow.enabled.value = 0;
            this.fresh = true;
            return;
        }
        const cam = camera as PerspectiveCamera;
        const q = cloudsQuality(s.quality);
        const m = this.materialsFor(s.quality);

        renderer.getDrawingBufferSize(this.size);
        const w = Math.max(1, this.size.x);
        const h = Math.max(1, this.size.y);
        if (w !== this.resolve.width || h !== this.resolve.height) {
            this.resolve.setSize(w, h);
            cloudsOutputTarget.setSize(w, h);
            this.low.setSize(Math.ceil(w / 4), Math.ceil(h / 4));
            this.fresh = true;
        }
        if (takramShadowTarget.width !== q.shadow.mapSize) {
            takramShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);
            this.farShadow.setSize(q.shadow.mapSize, q.shadow.mapSize);
        }

        // Wind: the textures move with the wind at the camera.
        const frameMatrix: Matrix4 = this.ctx.matrixWorldToECEF.value;
        const u = cloudsUniforms;
        this.windECEF.fromArray(s.windDirWorld).transformDirection(frameMatrix).multiplyScalar(s.windSpeed);
        u.shapeOffset.value.sub(this.scratch.copy(this.windECEF).multiply(u.shapeRepeat.value).multiplyScalar(dt));
        u.shapeDetailOffset.value.sub(this.scratch.copy(this.windECEF).multiply(u.shapeDetailRepeat.value).multiplyScalar(dt));
        cam.getWorldPosition(this.camWorld);
        this.camECEF.copy(this.camWorld).applyMatrix4(frameMatrix).add(this.ctx.altitudeCorrectionECEF.value);
        const [du, dv] = weatherUvDelta(this.camECEF, this.windECEF, dt);
        u.localWeatherOffset.value.x -= du * u.localWeatherRepeat.value.x;
        u.localWeatherOffset.value.y -= dv * u.localWeatherRepeat.value.y;
        this.pass.ecefToWorld.value.copy(frameMatrix).invert();

        this.state = RendererUtils.resetRendererState(renderer, this.state);
        if (this.fresh) {
            renderer.setRenderTarget(cloudsOutputTarget);
            renderer.clear();
        }

        // Beer shadow maps (sun up and a shadow-casting layer only).
        const shadows = sunWorld.y > 0 && this.layers.shadowTopHeight > 0;
        u.shadowTopHeight.value = shadows ? this.layers.shadowTopHeight : 0;
        takramShadow.enabled.value = shadows ? 1 : 0;
        if (shadows) {
            this.pass.shadowTexel.value = 1 / q.shadow.mapSize;
            const cascades: [CascadeUniforms, RenderTarget, NodeMaterial, number][] = [
                [this.near, takramShadowTarget, m.shadowNear, NEAR_EXTENT],
                [this.far, this.farShadow, m.shadowFar, FAR_EXTENT],
            ];
            for (const [c, target, material, extent] of cascades) {
                const f = cascadeFrame(sunWorld, this.camWorld, extent, q.shadow.mapSize, this.layers.shadowTopHeight);
                c.centre.value.copy(f.centre);
                c.right.value.copy(f.right);
                c.up.value.copy(f.up);
                c.halfExtent.value = f.halfExtent;
                c.rayStart.value = f.rayStart;
                c.sunWorld.value.copy(sunWorld).normalize();
                renderer.setRenderTarget(target);
                this.quad.material = material;
                this.quad.render(renderer);
            }
            takramShadow.centre.value.copy(this.near.centre.value);
            takramShadow.right.value.copy(this.near.right.value);
            takramShadow.up.value.copy(this.near.up.value);
            takramShadow.halfExtent.value = this.near.halfExtent.value;
        }

        // Quarter-res march + temporal resolve.
        const [jx, jy] = bayerJitter(this.frame);
        const [sx, sy] = bayerSubpixel(this.frame);
        const p = this.pass;
        p.fullResolution.value.set(w, h);
        p.lowResolution.value.set(this.low.width, this.low.height);
        p.jitter.value.set(jx, jy);
        p.currentSub.value.set(sx, sy);
        p.frame.value = this.frame;
        p.inverseProjection.value.copy(cam.projectionMatrixInverse);
        p.cameraWorld.value.copy(cam.matrixWorld);
        if (this.fresh) this.prevViewProjection.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
        p.prevViewProjection.value.copy(this.prevViewProjection);
        renderer.setRenderTarget(this.low);
        this.quad.material = m.clouds;
        this.quad.render(renderer);
        renderer.setRenderTarget(this.resolve);
        this.quad.material = m.resolve;
        this.quad.render(renderer);
        renderer.copyTextureToTexture(this.resolve.texture, cloudsOutputTarget.texture);
        RendererUtils.restoreRendererState(renderer, this.state);

        this.prevViewProjection.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
        this.frame++;
        this.fresh = false;
    }

    dispose(): void {
        takramShadow.enabled.value = 0;
        this.low.dispose();
        this.resolve.dispose();
        this.farShadow.dispose();
        for (const m of this.materials.values()) for (const mat of Object.values(m)) mat.dispose();
        this.materials.clear();
        this.quad.dispose?.();
        for (const t of Object.values(this.textures)) t.dispose();
    }
}
```

In `src/lib/sim/atmosphere/runtime.ts` add (type import, interface members, implementation inside the runtime object):

```ts
import type { CloudsSettings } from './clouds/layers';

/** The takram clouds (clouds/cloudsRenderer.ts), created on demand by the Atmosphere sky. */
export interface CloudsHandle {
    setSettings(s: CloudsSettings): void;
    update(renderer: WebGPURenderer, camera: Camera, sunDirWorld: Vector3, dt: number): void;
    dispose(): void;
}
// AtmosphereRuntime:
    /** Loads the cloud textures from assetBase and builds the clouds (rejects on failure). */
    createClouds(assetBase: string): Promise<CloudsHandle>;
// runtime object:
            createClouds: async (assetBase) => {
                const [{ loadCloudTextures }, { CloudsRenderer }] = await Promise.all([
                    import('./clouds/assets'),
                    import('./clouds/cloudsRenderer'),
                ]);
                return new CloudsRenderer(ctx, await loadCloudTextures(assetBase));
            },
```

- [ ] **Step 5: Type-check and test**

Run: `npm run check` then `npx vitest run`
Expected: only the 7 pre-existing check errors; all tests pass.

- [ ] **Step 6: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add src/lib/sim/atmosphere/clouds/shadowPass.ts src/lib/sim/atmosphere/clouds/cloudsPass.ts src/lib/sim/atmosphere/clouds/resolvePass.ts src/lib/sim/atmosphere/clouds/cloudsRenderer.ts src/lib/sim/atmosphere/runtime.ts
git commit -m "clouds port: beer shadow map cascades, quarter-res cloud march with aerial perspective, temporal resolve, clouds renderer; runtime.createClouds"
```

### Task 6: Integration — Atmosphere sky, composite, controls; first light

**Files:**
- Modify: `src/lib/sim/components/AtmosphereSky.svelte`, `src/lib/sim/components/RenderPipeline.svelte`, `src/lib/components/EnvironmentCard.svelte`

**Interfaces:**
- Consumes: `runtime.createClouds`, `CloudsHandle`, `takramCloudsActive`, `takramCloudsUnavailable`, `compositeClouds`, `cloudsEnabled`, `windDirection`, `CLOUD_DRIFT_MPS`.

- [ ] **Step 1: AtmosphereSky drives the clouds**

Replace the header comment's last sentence with "Takram clouds (created on demand) follow the cloud preset / coverage / quality and drift with the sea; their beer shadow map shades the sun on the materials." Add imports:

```ts
    import { useStage } from '@threlte/core';
    import { base } from '$app/paths';
    import type { CloudsHandle } from '$lib/sim/atmosphere/runtime';
    import { takramCloudsActive, takramCloudsUnavailable } from '$lib/sim/atmosphere/cloudsState';
    import { cloudsEnabled } from '$lib/sim/atmosphere/clouds/layers';
    import { takramShadow } from '$lib/sim/clouds/shadowSample';
    import { CLOUD_DRIFT_MPS, windDirection } from '$lib/sim/clouds/wind';
    import { environment } from '$lib/sim/stores/environment';
    import { renderQuality } from '$lib/sim/stores/renderQuality';
    import { sea } from '$lib/waves/store';
```

(`useStage` joins the existing `@threlte/core` import; `renderQuality` joins the `qualitySettings` import.) Change `const { scene, camera } = useThrelte();` to `const { scene, camera, renderer, mainStage, renderStage } = useThrelte();`. Keep a world sun vector in the frame effect (`sunWorld.fromArray(sunDirection(s.elevationDeg, s.azimuthDeg))` next to `runtime.setSun(...)`, with `const sunWorld = new Vector3();` declared beside `sunECEF`). Then add, before `onDestroy`:

```ts
    // Takram clouds: built once textures load; failure leaves the sky clear with a card note.
    let clouds = $state.raw<CloudsHandle | null>(null);
    let destroyed = false;
    runtime.createClouds(`${base}/takram-clouds`).then(
        (h) => {
            if (destroyed) h.dispose();
            else clouds = h;
            takramCloudsUnavailable.set(false);
        },
        (e) => {
            console.error('[atmosphere] takram clouds unavailable', e);
            takramCloudsUnavailable.set(true);
        },
    );
    const cloudSettings = $derived({
        preset: $environment.clouds,
        coverage: $environment.cloudCoverage,
        quality: $renderQuality,
        windDirWorld: windDirection($sea),
        windSpeed: CLOUD_DRIFT_MPS,
    });
    $effect(() => {
        const s = cloudSettings;
        clouds?.setSettings(s);
        takramCloudsActive.set(clouds !== null && cloudsEnabled(s.preset));
    });
    // After the vessel/camera update, before the canvas render (and the water's refraction prepass
    // reads the fresh cloud shadow).
    const cloudsStage = useStage('takram-clouds', { after: mainStage, before: renderStage });
    useTask((delta) => {
        const cam = camera.current;
        if (clouds && cam) clouds.update(renderer as never, cam, sunWorld, Math.min(delta, 0.1));
    }, { stage: cloudsStage });
```

and in `onDestroy` add first:

```ts
        destroyed = true;
        clouds?.dispose();
        takramCloudsActive.set(false);
        takramShadow.enabled.value = 0;
```

- [ ] **Step 2: RenderPipeline composites the clouds and disposes replaced passes**

In `RenderPipeline.svelte`: import `compositeClouds` from `$lib/sim/atmosphere/cloudsOutput` and `takramCloudsActive` from `$lib/sim/atmosphere/cloudsState`; add `const clouds = $derived(sky === 'atmosphere' && $takramCloudsActive);`; extend `builtFor` with `clouds: boolean`; replace `rebuild` with:

```ts
    // Nodes of the current pipeline, disposed when it is rebuilt (pass and AA render targets).
    let owned: { dispose(): void }[] = [];

    function rebuild(cam: Camera, aa: 'fxaa' | 'smaa', mode: SkyMode, withClouds: boolean) {
        const scenePass = pass(scene, cam, { samples: 0 });
        const depth = scenePass.getTextureNode('depth');
        // Atmosphere mode: takram's aerial perspective (it also paints the sky where depth = 1),
        // then the takram clouds over the sky.
        const ap = mode === 'atmosphere' && atmosphere
            ? (atmosphere.aerialPerspective(scenePass.getTextureNode('output'), depth) as { dispose(): void })
            : null;
        const color = ap ? (withClouds ? compositeClouds(ap, depth) : ap) : scenePass;
        const output = renderOutput(color as never);
        const aaNode = aa === 'fxaa' ? fxaa(output) : smaa(output);
        pipeline.outputNode = aaNode;
        pipeline.needsUpdate = true;
        for (const n of owned) n.dispose();
        owned = [scenePass, aaNode, ...(ap ? [ap] : [])];
        builtFor = { camera: cam, aa, sky: mode, clouds: withClouds };
    }
```

and the task's rebuild condition to `if (builtFor?.camera !== cam || builtFor.aa !== aa || builtFor.sky !== sky || builtFor.clouds !== clouds) rebuild(cam, aa, sky, clouds);`; in `onDestroy` add `for (const n of owned) n.dispose();`. Update the header comment: "…Atmosphere mode: aerial perspective, then the takram clouds composited over the sky…".

- [ ] **Step 3: Environment card — cloud controls in both skies**

In `EnvironmentCard.svelte`: import `takramCloudsUnavailable` from `$lib/sim/atmosphere/cloudsState`; remove `disabled={sky === 'atmosphere'}` from the cloud preset chips and the coverage slider; replace the "clouds: coming with the takram clouds port" note with

```svelte
            {#if sky === 'atmosphere' && $takramCloudsUnavailable}
                <div class="text-amber-600">clouds unavailable</div>
            {/if}
```

and the header comment's "clouds (Classic sky only until the takram clouds port)" with "clouds (ours in Classic, takram's in Atmosphere)".

- [ ] **Step 4: Autofixer, check, tests**

Run svelte-autofixer on the three components until no issues; `npm run check`; `npx vitest run`.
Expected: no autofixer issues; 7 pre-existing check errors; all tests pass.

- [ ] **Step 5: First light (browser)**

With the dev server and sim running, `HEADFUL=1 node shoot.cjs x-c6/first steps-c6.cjs` where the steps select Atmosphere, manual noon, `cumulus`, coverage 0.5, look up (drag), wait 4 s, shoot; then golden, sunset.
Expected: no page errors / WGSL errors in the logs; clouds visible in the sky with lit tops and darker bases; the sea and hull show moving cloud shadows at noon. Debug any compile or visual problem here (systematic-debugging), keeping each fix in the file it belongs to.

- [ ] **Step 6: Commit**

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add src/lib/sim/components/AtmosphereSky.svelte src/lib/sim/components/RenderPipeline.svelte src/lib/components/EnvironmentCard.svelte
git commit -m "clouds port: Atmosphere sky drives the takram clouds (preset/coverage/quality/wind), pipeline composites them over the sky and disposes replaced passes, cloud controls enabled in both skies"
```

### Task 7: Acceptance — look, shadows, drift, night, switching, performance, README

**Files:**
- Modify (tuning only, if needed): `src/lib/sim/atmosphere/clouds/media.ts` (`cloudsUniforms` defaults), `layers.ts` (preset mapping); `README.md`

- [ ] **Step 1: Visual matrix**

Shoot Atmosphere × {cumulus, cumulus-cirrus, cirrus} × coverage {0.3, 0.6} × sun {noon, golden, sunset} looking at the horizon and up.
Expected: plausible clouds (defined bases, bright sunlit tops, darker undersides at sunset, thin high cirrus), no banding / black holes / NaN pixels, no seam at the cube-sphere face edge. If coverage feels off relative to Classic, tune the coverage mapping and record a ruling.

- [ ] **Step 2: Shadows and drift**

At noon with cumulus 0.6, two shots 10 s apart at the default camera.
Expected: cloud shadows on the sea and the boat, moving between the shots in the sea's direction.

- [ ] **Step 3: Night, switching, failure**

Real-time 2026-09-26 22:00 with cumulus: clouds dark against the stars, no NaN. Switch presets (clear ↔ cumulus ↔ cirrus), qualities (Low ↔ Medium ↔ High) and skies (Atmosphere ↔ Classic) three times: no page errors, clouds reappear after a clear. Temporarily point the asset base at a missing folder: the sky stays clear, the card shows "clouds unavailable", the console has one error (revert).

- [ ] **Step 4: Performance**

Frame time per quality in Atmosphere with cumulus 0.6 (the scratchpad rAF probe, 240 frames).
Expected: recorded in the ledger; High within the display's vsync on this machine or the step counts noted.

- [ ] **Step 5: README**

In `README.md`'s viewer paragraph, change "clear sky until the clouds port" to "volumetric clouds ported from `@takram/three-clouds` (TSL, MIT textures in `static/takram-clouds/`) that follow the cloud preset / coverage / quality, drift with the sea and shade the sea and the boat" and "the clouds (Classic sky)" to "the clouds (both skies)".

- [ ] **Step 6: Final checks and commit**

Run: `npx vitest run`, `npm run check`, `npm run build`.
Expected: all pass (7 pre-existing check errors).

```bash
[ "$(git branch --show-current)" = beauty ] || exit 1
git add README.md src/lib/sim/atmosphere/clouds/
git commit -m "clouds port: acceptance — tuning, README"
```
