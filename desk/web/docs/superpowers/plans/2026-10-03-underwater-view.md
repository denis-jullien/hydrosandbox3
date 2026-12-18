# Underwater View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the viewer's camera go under the water — including sitting on the waterline with the frame split above / below — with an underwater look: absorption fog from the water type, the surface from below (Snell's window, total internal reflection), light shafts and a wet lens.

**Architecture:** A per-frame CPU state (`underwater/state.ts`, driven by a small `Underwater.svelte` task) decides whether the camera is near/below the water and feeds module uniforms (`underwater/hooks.ts`). The post chain gets one `underwater` stage after the aerial perspective: an analytic per-pixel mask (the sea height at each pixel's near-plane point, the same wave + wake function the water's vertices use) mixes the above-water result with a Beer–Lambert-fogged one, plus a meniscus band and half-resolution light shafts; both are skipped at runtime (`If` / gated render-to-texture) while the camera is clearly above water. The water gets separate underside meshes (BackSide material) shown only while active; the wet lens is an overlay drawn after the pipeline only while it runs. All numerics live in pure TypeScript twins that are unit-tested; the TSL mirrors are checked live.

**Tech Stack:** Svelte 5, Threlte, three r186 WebGPU / TSL, takram three-atmosphere, vitest (node + happy-dom).

**Spec:** `docs/superpowers/specs/2026-10-03-underwater-view-design.md`

## Global Constraints

- Mask: analytic, per pixel at the near plane: sea height = `waveSurface(xz).x` + (broad band η + strut band η) × `wakeBands.height` (the exact-surface toggle X removes the wake heights here too).
- Mask: per pixel; an 8 × 8 block pre-pass only if Task 10 measures the mask over the budget (spec §1).
- Meniscus: |near-plane point − surface| < 3 mm.
- Camera: polar limit 0.95 π in free and follow; floor = seabed depth when the seabed is shown (default 8 m), else 30 m; camera and orbit target above the floor; on board unchanged; no snapping at the surface.
- takram keeps the real camera (its `constrainCamera` clamps a viewer below its ground; no proxy).
- Fog: per channel `exp(−σ d)` with σ = `waterHooks.optics.sigma` (water type × clarity), in-scatter `(1 − exp(−σ d)) · body · L`; a ray crossing the surface is fogged only for its underwater length.
- Snell: n = 1.333, critical angle asin(1/1.333) ≈ 48.6°.
- Shafts: half resolution, 16 samples, up to 40 m, off on Low quality, zero with the sun below the horizon.
- Wet lens: going up 6–12 droplets, slide and fade over 1.5 s, 0.3 s blur at the start; going down 0.3 s blur only; no cost while inactive; on every quality.
- Inactive while camera y > mean water level + significant height + 0.3 m + 0.5 m: nothing of the above runs.
- Cost target ≤ 1 ms at 2282 × 1352, measured at the WebGPU level (20th percentile, same-session A/B).
- Out of scope: floating particles; the terrain under the waterline (stays cut away); any change to the above-water look.
- Repo rules: single-line commit messages with the session trailers; `npx vitest run`, `npx svelte-check --threshold error` (1 pre-existing error in `Ranger.svelte`); Svelte autofixer on changed components; no `svelte-check` while a live measurement runs.

## Review Focus

1. The camera exactly on a crest / trough line with the boat's wake under the lens — the waterline must follow the wake's heights too (Task 6 test: `surfaceHeightNode` includes both bands × `wakeBands.height`).
2. Toggling the seabed off or changing its depth while the camera is below it — the camera must rise to the new floor, not stay inside the seabed (Task 5 test).
3. The exact-surface toggle (X) while underwater — mask and water vertices must agree (Task 6 test: height factor read from `wakeBands.height`).
4. Night / sun below the horizon underwater — shafts zero, fog still lit by the sky's indirect light (Task 8 test `shaftStrength` returns 0 below the horizon; Task 1 fog test with zero direct light).
5. Quality switched to Low while underwater — shafts stop rendering at once (Task 8 test `shaftsDue`).

## File Structure

- Create `src/lib/sim/underwater/optics.ts` — pure TS: Snell window, Fresnel transmission, Beer–Lambert fog, underwater path length.
- Create `src/lib/sim/underwater/state.ts` — pure TS: near-plane point, lens classification (mask / meniscus), activity range, camera floor, wet-lens timeline.
- Create `src/lib/sim/underwater/hooks.ts` — module uniforms the nodes read (active, water level, camera floor, sky environment slot, shaft switch).
- Create `src/lib/sim/underwater/nodes.ts` — TSL: surface height at a point, the mask, the fog composite with the meniscus.
- Create `src/lib/sim/underwater/underside.ts` — TSL: the underside material (Snell window / total internal reflection).
- Create `src/lib/sim/underwater/shafts.ts` — TSL: light shafts node + `shaftsDue`, `shaftStrength`.
- Create `src/lib/sim/underwater/wetLens.ts` — the wet-lens overlay (copy + quad), driven by the timeline.
- Create `src/lib/sim/effects/caustics.ts` — the caustic pattern shared by the seabed and the shafts (moved out of `seabed.ts`).
- Create `src/lib/sim/effects/sunShadowSampler.ts` — the sun shadow-map lookup shared by the spray and the shafts (moved out of `fluid/surface.ts`).
- Create `src/lib/sim/components/Underwater.svelte` — the per-frame state task (mounted in `Scene.svelte`).
- Modify `src/lib/sim/components/CameraRig.svelte`, `AtmosphereSky.svelte`, `RenderPipeline.svelte`, `Water.svelte`, `Scene.svelte`; `src/lib/sim/effects/pipelineOrder.ts`, `seabed.ts`, `fluid/surface.ts`.

---

### Task 1: Underwater optics (pure)

**Files:**
- Create: `src/lib/sim/underwater/optics.ts`
- Test: `src/lib/sim/underwater/optics.test.ts`

**Interfaces:**
- Produces: `WATER_IOR = 1.333`, `CRITICAL_ANGLE` (rad), `refractFromBelow(dirUp: [x,y,z], normal: [x,y,z]): [x,y,z] | null` (null = total internal reflection), `fresnelTransmission(cosI: number): number`, `beerLambert(sigma: number, d: number): number`, `fogChannel(scene: number, sigma: number, d: number, inscatter: number): number`, `underwaterLength(camY: number, dirY: number, dist: number, surfaceY: number): number`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { CRITICAL_ANGLE, WATER_IOR, beerLambert, fogChannel, fresnelTransmission, refractFromBelow, underwaterLength } from './optics';

describe('Snell window (looking up from below)', () => {
    it('the critical angle is asin(1/1.333) ≈ 48.6°', () => {
        expect(WATER_IOR).toBe(1.333);
        expect((CRITICAL_ANGLE * 180) / Math.PI).toBeCloseTo(48.6, 1);
    });
    it('straight up passes straight through; inside the window it bends away from the normal', () => {
        expect(refractFromBelow([0, 1, 0], [0, 1, 0])).toEqual([0, 1, 0]);
        const a = 30 * Math.PI / 180;
        const out = refractFromBelow([Math.sin(a), Math.cos(a), 0], [0, 1, 0])!;
        expect(Math.asin(out[0])).toBeCloseTo(Math.asin(WATER_IOR * Math.sin(a)), 6);
    });
    it('beyond the critical angle: total internal reflection (null)', () => {
        const a = CRITICAL_ANGLE + 0.01;
        expect(refractFromBelow([Math.sin(a), Math.cos(a), 0], [0, 1, 0])).toBeNull();
    });
    it('Fresnel transmission: ≈ 0.98 straight up, 0 at the critical angle and beyond', () => {
        expect(fresnelTransmission(1)).toBeCloseTo(0.98, 2);
        expect(fresnelTransmission(Math.cos(CRITICAL_ANGLE + 0.01))).toBe(0);
    });
});

describe('Beer–Lambert fog', () => {
    it('attenuates by exp(−σd) and in-scatters what is lost', () => {
        expect(beerLambert(0.5, 2)).toBeCloseTo(Math.exp(-1), 12);
        const T = Math.exp(-1);
        expect(fogChannel(0.8, 0.5, 2, 0.1)).toBeCloseTo(0.8 * T + (1 - T) * 0.1, 12);
        expect(fogChannel(0.8, 0.5, 0, 0.1)).toBeCloseTo(0.8, 12);
    });
    it('no light (night): distant things go dark, not grey', () => {
        expect(fogChannel(0.8, 0.5, 100, 0)).toBeLessThan(1e-9);
    });
});

describe('underwater path length', () => {
    it('a ray from below that leaves the water counts only up to the surface', () => {
        expect(underwaterLength(-2, 1, 10, 0)).toBeCloseTo(2, 12);
        expect(underwaterLength(-2, 0.5, 10, 0)).toBeCloseTo(4, 12);
    });
    it('a ray staying under water counts whole; a camera above water and a ray going down counts its submerged part', () => {
        expect(underwaterLength(-2, -1, 10, 0)).toBe(10);
        expect(underwaterLength(1, -1, 3, 0)).toBeCloseTo(2, 12);
        expect(underwaterLength(1, 1, 3, 0)).toBe(0);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/optics.test.ts`
Expected: FAIL — `Cannot find module './optics'`.

- [ ] **Step 3: Implement**

```ts
// The underwater optics (spec 2026-10-03-underwater-view-design §3–4), as plain numbers: the TSL in
// nodes.ts / underside.ts mirrors these and is checked live. Up is +y (three space).

export const WATER_IOR = 1.333;
export const CRITICAL_ANGLE = Math.asin(1 / WATER_IOR);

type V3 = [number, number, number];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** A ray going up through the surface (normal pointing up, out of the water): the refracted ray in air,
 *  or null beyond the critical angle (total internal reflection). */
export function refractFromBelow(dir: V3, normal: V3): V3 | null {
    const eta = WATER_IOR;                               // n_water / n_air
    const cosI = dot(dir, normal);
    const k = 1 - eta * eta * (1 - cosI * cosI);
    if (k < 0) return null;
    const a = eta, b = cosI * eta - Math.sqrt(k);
    // Snell in vector form for the ray leaving the denser medium: t = η d − (η cosI − √k) n
    return [a * dir[0] - b * normal[0], a * dir[1] - b * normal[1], a * dir[2] - b * normal[2]];
}

/** Fresnel transmission (Schlick, F0 = 0.02) for a ray from below at cos θi; 0 beyond the critical angle. */
export function fresnelTransmission(cosI: number): number {
    const sinI2 = 1 - cosI * cosI;
    if (WATER_IOR * WATER_IOR * sinI2 >= 1) return 0;
    const cosT = Math.sqrt(1 - WATER_IOR * WATER_IOR * sinI2);      // the transmitted angle's cosine
    return 1 - (0.02 + 0.98 * Math.pow(1 - cosT, 5));
}

export const beerLambert = (sigma: number, d: number): number => Math.exp(-sigma * Math.max(0, d));

/** One channel seen through d metres of water: attenuated, plus the in-scattered light it lost. */
export function fogChannel(scene: number, sigma: number, d: number, inscatter: number): number {
    const T = beerLambert(sigma, d);
    return scene * T + (1 - T) * inscatter;
}

/** The part of a ray (from camY along a unit direction with y component dirY, dist long) below the
 *  surface at surfaceY. */
export function underwaterLength(camY: number, dirY: number, dist: number, surfaceY: number): number {
    const below = camY < surfaceY;
    if (Math.abs(dirY) < 1e-9) return below ? dist : 0;
    const tSurface = (surfaceY - camY) / dirY;                       // where the ray meets the surface
    if (below) return tSurface > 0 ? Math.min(dist, tSurface) : dist;
    return tSurface > 0 ? Math.max(0, dist - tSurface) : 0;
}
```

- [ ] **Step 4: Run the test**

Run: `npx vitest run src/lib/sim/underwater/optics.test.ts`
Expected: PASS (9 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/optics.ts src/lib/sim/underwater/optics.test.ts
git commit -m "feat: underwater optics (Snell window, Fresnel transmission, Beer–Lambert fog, underwater path length)"
```

---

### Task 2: Lens state and camera limits (pure)

**Files:**
- Create: `src/lib/sim/underwater/state.ts`
- Test: `src/lib/sim/underwater/state.test.ts`

**Interfaces:**
- Produces: `MENISCUS_M = 0.003`, `nearPlanePoint(projInv: Matrix4, camWorld: Matrix4, ndcX: number, ndcY: number, reversed: boolean): Vector3`, `classifyLens(pointY: number, surfaceY: number): { under: boolean; meniscus: boolean; dist: number }`, `underwaterActive(camY: number, waterLevel: number, hs: number): boolean`, `cameraFloor(seabedShown: boolean, seabedDepth: number): number`, `clampToFloor(y: number, floor: number): number`, `createWetLensTimeline(): { update(submerged: boolean, dt: number): WetLensFrame }` with `WetLensFrame = { kind: 'none' | 'drops' | 'blur'; t: number; seed: number }`, `WET_LENS_DROPS_S = 1.5`, `WET_LENS_BLUR_S = 0.3`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { Matrix4, PerspectiveCamera } from 'three';
import { MENISCUS_M, WET_LENS_BLUR_S, WET_LENS_DROPS_S, cameraFloor, clampToFloor, classifyLens, createWetLensTimeline, nearPlanePoint, underwaterActive } from './state';

describe('the lens', () => {
    it("the near-plane point of the screen centre is the camera's position moved by near along its view", () => {
        const cam = new PerspectiveCamera(55, 1, 0.1, 1000);
        cam.position.set(3, -0.5, 2);
        cam.lookAt(3, -0.5, -10);
        cam.updateMatrixWorld();
        for (const reversed of [false, true]) {
            const p = nearPlanePoint(cam.projectionMatrixInverse, cam.matrixWorld, 0, 0, reversed);
            expect(p.x).toBeCloseTo(3, 6);
            expect(p.y).toBeCloseTo(-0.5, 6);
            expect(p.z).toBeCloseTo(1.9, 6);
        }
    });
    it('below the surface is under; within 3 mm is the meniscus', () => {
        expect(classifyLens(-0.2, 0)).toMatchObject({ under: true, meniscus: false });
        expect(classifyLens(0.2, 0)).toMatchObject({ under: false, meniscus: false });
        expect(classifyLens(-0.002, 0)).toMatchObject({ under: true, meniscus: true });
        expect(classifyLens(0.0029, 0).meniscus).toBe(true);
        expect(MENISCUS_M).toBe(0.003);
    });
});

describe('when the underwater path runs', () => {
    it('inactive while the camera is clearly above the waves (Hs + 0.3 m wake + 0.5 m margin)', () => {
        expect(underwaterActive(10, 0, 1)).toBe(false);
        expect(underwaterActive(1.79, 0, 1)).toBe(true);
        expect(underwaterActive(1.81, 0, 1)).toBe(false);
        expect(underwaterActive(-3, 0, 0)).toBe(true);
    });
});

describe('camera limits', () => {
    it('the floor: the seabed depth when shown, else 30 m', () => {
        expect(cameraFloor(true, 8)).toBe(-8);
        expect(cameraFloor(true, 20)).toBe(-20);
        expect(cameraFloor(false, 8)).toBe(-30);
    });
    it('clamps up to the floor (a margin above the seabed), leaves higher positions alone', () => {
        expect(clampToFloor(-9, -8)).toBeCloseTo(-7.9, 9);
        expect(clampToFloor(-2, -8)).toBe(-2);
    });
});

describe('wet lens timeline', () => {
    it('going up: drops for 1.5 s; going down: a 0.3 s blur; nothing otherwise', () => {
        const w = createWetLensTimeline();
        expect(w.update(false, 0.016).kind).toBe('none');
        expect(w.update(true, 0.016).kind).toBe('blur');            // dived
        expect(w.update(true, WET_LENS_BLUR_S).kind).toBe('none');
        const up = w.update(false, 0.016);                           // surfaced
        expect(up.kind).toBe('drops');
        expect(up.t).toBe(0);
        expect(w.update(false, WET_LENS_DROPS_S / 2).t).toBeCloseTo(WET_LENS_DROPS_S / 2, 9);
        expect(w.update(false, WET_LENS_DROPS_S).kind).toBe('none');
    });
    it('each surfacing gets new droplets (its seed changes)', () => {
        const w = createWetLensTimeline();
        w.update(true, 0.016);
        const a = w.update(false, 0.016).seed;
        w.update(true, 0.016);
        const b = w.update(false, 0.016).seed;
        expect(a).not.toBe(b);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/state.test.ts`
Expected: FAIL — `Cannot find module './state'`.

- [ ] **Step 3: Implement**

```ts
// The underwater state as plain numbers (spec 2026-10-03-underwater-view-design §1, 2, 6, 7): the lens
// (the near-plane point a pixel looks through, above / below / on the meniscus), when the underwater path
// runs, the camera's floor, the wet lens's timeline. nodes.ts mirrors the lens test.
import { Matrix4, Vector3, Vector4 } from 'three';

export const MENISCUS_M = 0.003;
/** The wake's largest height (m), and the margin above the waves before the path stops. */
const WAKE_MAX_M = 0.3, MARGIN_M = 0.5;
const FLOOR_NO_SEABED = 30, FLOOR_CLEARANCE = 0.1;
export const WET_LENS_DROPS_S = 1.5;
export const WET_LENS_BLUR_S = 0.3;

const _v = new Vector4();
/** The world point on the camera's near plane at NDC (x, y): depth 0 (forward) or 1 (reversed depth). */
export function nearPlanePoint(projInv: Matrix4, camWorld: Matrix4, ndcX: number, ndcY: number, reversed: boolean): Vector3 {
    _v.set(ndcX, ndcY, reversed ? 1 : 0, 1).applyMatrix4(projInv);
    return new Vector3(_v.x / _v.w, _v.y / _v.w, _v.z / _v.w).applyMatrix4(camWorld);
}

export function classifyLens(pointY: number, surfaceY: number): { under: boolean; meniscus: boolean; dist: number } {
    const dist = pointY - surfaceY;
    return { under: dist < 0, meniscus: Math.abs(dist) < MENISCUS_M, dist };
}

export const underwaterActive = (camY: number, waterLevel: number, hs: number): boolean =>
    camY <= waterLevel + Math.max(0, hs) + WAKE_MAX_M + MARGIN_M;

export const cameraFloor = (seabedShown: boolean, seabedDepth: number): number => -(seabedShown ? seabedDepth : FLOOR_NO_SEABED);
export const clampToFloor = (y: number, floor: number): number => Math.max(y, floor + FLOOR_CLEARANCE);

export interface WetLensFrame { kind: 'none' | 'drops' | 'blur'; t: number; seed: number }

/** The wet lens's state from whether the camera's lens is submerged each frame. */
export function createWetLensTimeline() {
    let was: boolean | null = null;
    let kind: WetLensFrame['kind'] = 'none';
    let t = 0, seed = 0;
    return {
        update(submerged: boolean, dt: number): WetLensFrame {
            if (was !== null && submerged !== was) {
                kind = submerged ? 'blur' : 'drops';
                t = 0;
                if (!submerged) seed = (seed * 1664525 + 1013904223) >>> 0 || 1;
            } else if (kind !== 'none') {
                t += dt;
                if (t >= (kind === 'drops' ? WET_LENS_DROPS_S : WET_LENS_BLUR_S)) kind = 'none';
            }
            was = submerged;
            return { kind, t, seed };
        },
    };
}
```

- [ ] **Step 4: Run the test**

Run: `npx vitest run src/lib/sim/underwater/state.test.ts`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/state.ts src/lib/sim/underwater/state.test.ts
git commit -m "feat: underwater lens state (near-plane point, meniscus, activity range, camera floor, wet-lens timeline)"
```

---

### Task 3: Hooks and the per-frame state

**Files:**
- Create: `src/lib/sim/underwater/hooks.ts`
- Create: `src/lib/sim/components/Underwater.svelte`
- Modify: `src/lib/sim/components/Scene.svelte`, `src/lib/sim/components/AtmosphereSky.svelte` (lines ~63–66, ~125, ~141)
- Test: `src/lib/sim/underwater/hooks.test.ts`

**Interfaces:**
- Consumes: Task 2 `underwaterActive`, `cameraFloor`; `waves/surface.ts` `waterHeight(sea, x, z, t, cx, cz)`; `$lib/waves/store` `sea`; `stores/waterEffects` (`seabed`, `seabedDepthM`); `poseTracker.currentSimT()`.
- Produces: `underwater = { active: uniform(0), waterLevel: uniform(0), floor: uniform(-8), shafts: uniform(0), state: { active: boolean; lensUnder: boolean; floor: number; waterLevel: number } }`, `underwaterSky = { env: pmremTexture(BLANK) }`, `setUnderwaterSky(cubeTexture: Texture): void`, `updateUnderwater(input: { camY: number; localWater: number; hs: number; seabed: boolean; seabedDepth: number; quality: QualityLevel }): void`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { underwater, updateUnderwater } from './hooks';

describe('underwater hooks', () => {
    it('active near / below the water, with the floor and the shafts switch (off on Low)', () => {
        updateUnderwater({ camY: 20, localWater: 0, hs: 0.5, seabed: true, seabedDepth: 8, quality: 'medium' });
        expect(underwater.active.value).toBe(0);
        expect(underwater.shafts.value).toBe(0);
        updateUnderwater({ camY: -1, localWater: 0.1, hs: 0.5, seabed: true, seabedDepth: 12, quality: 'medium' });
        expect(underwater.active.value).toBe(1);
        expect(underwater.floor.value).toBe(-12);
        expect(underwater.waterLevel.value).toBeCloseTo(0.1);
        expect(underwater.shafts.value).toBe(1);
        expect(underwater.state.lensUnder).toBe(true);
        updateUnderwater({ camY: -1, localWater: 0.1, hs: 0.5, seabed: false, seabedDepth: 12, quality: 'low' });
        expect(underwater.floor.value).toBe(-30);
        expect(underwater.shafts.value).toBe(0);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/hooks.test.ts`
Expected: FAIL — `Cannot find module './hooks'`.

- [ ] **Step 3: Implement `hooks.ts`**

```ts
// What the underwater nodes read (module uniforms, so node graphs are built once) and the per-frame update
// (Underwater.svelte): whether the path runs, the local water level, the camera floor, the shafts switch,
// and the sky environment the underside samples. takram keeps the real camera (its constrainCamera).
import { CubeTexture, type Texture } from 'three';
import { pmremTexture, uniform } from 'three/tsl';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { cameraFloor, underwaterActive } from './state';

export const underwater = {
    active: uniform(0),
    waterLevel: uniform(0),
    floor: uniform(-8),
    shafts: uniform(0),
    state: { active: false, lensUnder: false, floor: -8, waterLevel: 0 },
};

const BLANK_SKY = new CubeTexture();
/** The sky (+ clouds) environment the underside refracts through Snell's window (AtmosphereSky sets it). */
export const underwaterSky = { env: pmremTexture(BLANK_SKY) };
export function setUnderwaterSky(cube: Texture): void {
    (underwaterSky.env as unknown as { value: Texture }).value = cube;
}

export function updateUnderwater(i: { camY: number; localWater: number; hs: number; seabed: boolean; seabedDepth: number; quality: QualityLevel }): void {
    const active = underwaterActive(i.camY, i.localWater, i.hs);
    const floor = cameraFloor(i.seabed, i.seabedDepth);
    underwater.active.value = active ? 1 : 0;
    underwater.waterLevel.value = i.localWater;
    underwater.floor.value = floor;
    underwater.shafts.value = active && i.quality !== 'low' ? 1 : 0;
    Object.assign(underwater.state, { active, lensUnder: i.camY < i.localWater, floor, waterLevel: i.localWater });
}
```

- [ ] **Step 4: Run the test**

Run: `npx vitest run src/lib/sim/underwater/hooks.test.ts`
Expected: PASS (1 test). If `pmremTexture(BLANK_SKY)` throws in node, build it lazily: `let env: any = null; export const underwaterSkyEnv = () => (env ??= pmremTexture(BLANK_SKY));` and use that accessor in Task 7.

- [ ] **Step 5: The per-frame task and the sky wiring**

`src/lib/sim/components/Underwater.svelte`:

```svelte
<!--
  Underwater — the per-frame underwater state (underwater/hooks.ts): whether the camera is near or below the
  water (the path runs), the local water level under it, the camera floor and the shafts switch. Runs in
  the main stage, before the render.
-->
<script lang="ts">
    import { useTask, useThrelte } from '@threlte/core';
    import { get } from 'svelte/store';
    import { sea } from '$lib/waves/store';
    import { waterHeight } from '$lib/waves/surface';
    import { poseTracker } from '$lib/sim/stores/poseTracker';
    import { waterEffects } from '$lib/sim/stores/waterEffects';
    import { renderQuality } from '$lib/sim/stores/renderQuality';
    import { updateUnderwater } from '$lib/sim/underwater/hooks';
    import type { Group } from 'three';

    let { target }: { target?: Group } = $props();
    const { camera } = useThrelte();

    useTask(() => {
        const cam = camera.current;
        if (!cam) return;
        cam.updateMatrixWorld();
        const x = cam.matrixWorld.elements[12], y = cam.matrixWorld.elements[13], z = cam.matrixWorld.elements[14];
        const s = get(sea);
        const t = poseTracker.currentSimT();
        const local = waterHeight(s, x, z, t, target?.position.x ?? 0, target?.position.z ?? 0);
        const fx = get(waterEffects);
        updateUnderwater({ camY: y, localWater: local, hs: s.heightM ?? 0, seabed: fx.seabed, seabedDepth: fx.seabedDepthM, quality: get(renderQuality) });
    });
</script>
```

(Check the names before writing: `sea` store's value type has `heightM` — `WaterEffects.svelte` reads `$sea.heightM`; `poseTracker.currentSimT` — `waves/surface.ts` documents `waveUniforms.t` as `poseTracker.currentSimT()`. If `sea`'s value is not a `SeaData`, take the `SeaData` the store holds the way `writeSea` receives it in `Water.svelte`: `sea.subscribe(writeSea)`.)

`Scene.svelte`: add `import Underwater from './Underwater.svelte';` and `<Underwater {target} />` before `<Water {target} />`.

`AtmosphereSky.svelte`:
- `import { setUnderwaterSky } from '$lib/sim/underwater/hooks';`
- where it sets `scene.environmentNode = skyEnv` (≈ lines 66, 141): also `setUnderwaterSky((skyEnv as never as { renderTarget: { texture: Texture } }).renderTarget.texture);` (takram's `SkyEnvironmentNode` keeps its cube target in `renderTarget`);
- where it sets `scene.environmentNode = h.environmentNode` (≈ line 125, the clouds' environment): also `setUnderwaterSky(h.environmentTarget.texture)` — add to `CloudsEnvironment` (`atmosphere/clouds/environment.ts`) a getter `get environmentTarget() { return this.target; }` and expose it through the handle as `environmentTarget` beside `environmentNode` (the runtime's `CloudsHandle` interface: add `readonly environmentTarget: { texture: Texture }`).

- [ ] **Step 6: Run the suite and svelte-check**

Run: `npx vitest run` → all pass. `npx svelte-check --threshold error` → 1 error (Ranger.svelte, pre-existing).

- [ ] **Step 7: Commit**

```bash
git add src/lib/sim/underwater/hooks.ts src/lib/sim/underwater/hooks.test.ts src/lib/sim/components/Underwater.svelte src/lib/sim/components/Scene.svelte src/lib/sim/components/AtmosphereSky.svelte src/lib/sim/atmosphere/clouds/environment.ts src/lib/sim/atmosphere/runtime.ts
git commit -m "feat: underwater state per frame (active range, local water level, camera floor, shafts switch), the sky environment for the underside"
```

---

### Task 4: Shared caustics and sun-shadow sampler (refactor)

**Files:**
- Create: `src/lib/sim/effects/caustics.ts`, `src/lib/sim/effects/sunShadowSampler.ts`
- Modify: `src/lib/sim/effects/seabed.ts` (the caustic lines in `createMaterial`), `src/lib/sim/effects/fluid/surface.ts` (lines ~60–67 `shadow*`, 251–258 `sunVisibility`, ~284–286)
- Test: `src/lib/sim/effects/caustics.test.ts`, existing `seabed.test.ts`, `fluid/surface.test.ts`

**Interfaces:**
- Produces: `causticPattern(q: Node<vec2>, time: Node<float>, sharpness: number): Node<float>` (two drifting ridged-noise layers; the seabed uses sharpness 10), `CAUSTIC_SHARPNESS_SEABED = 10`; `createSunShadowSampler(): { visibility(pW: Node<vec3>): Node<float>; sync(): void; dispose(): void }` (reads `sunShadow.light`, PCF 2×2, visibility 1 without a comparable map).

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { vec2, float } from 'three/tsl';
import { CAUSTIC_SHARPNESS_SEABED, causticPattern } from './caustics';
import { createSunShadowSampler } from './sunShadowSampler';

describe('shared caustics', () => {
    it('builds a float node for a point and time (the seabed sharpness 10)', () => {
        const n = causticPattern(vec2(1, 2), float(0), CAUSTIC_SHARPNESS_SEABED) as unknown as { isNode: boolean };
        expect(n.isNode).toBe(true);
        expect(CAUSTIC_SHARPNESS_SEABED).toBe(10);
    });
});

describe('sun shadow sampler', () => {
    it('builds a visibility node; without a shadow map it is off (visibility 1)', () => {
        const s = createSunShadowSampler();
        expect((s.visibility(vec2(0, 0).xxy as never) as unknown as { isNode: boolean }).isNode).toBe(true);
        s.sync();
        s.dispose();
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/effects/caustics.test.ts`
Expected: FAIL — `Cannot find module './caustics'`.

- [ ] **Step 3: Implement**

`caustics.ts` (the seabed's lines, verbatim, made a function):

```ts
// Caustic lines: ridged noise (thin bright lines where the noise crosses zero), two drifting layers at
// different scales — the seabed's, shared with the underwater light shafts (sharpness: the ridges' power).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { abs, float, mx_noise_float, pow, vec3 } from 'three/tsl';

export const CAUSTIC_SHARPNESS_SEABED = 10;

export function causticPattern(q: any, time: any, sharpness: number): any {
    const c1 = abs(mx_noise_float(vec3(q.mul(0.8), time.mul(0.3))));
    const c2 = abs(mx_noise_float(vec3(q.mul(1.7).add(7.1), time.mul(0.23))));
    return pow(float(1).sub(c1), sharpness).add(pow(float(1).sub(c2), sharpness).mul(0.6));
}
```

`seabed.ts`: replace the two `c1` / `c2` lines and the `caustic` expression with
`const caustic = causticPattern(q, time, CAUSTIC_SHARPNESS_SEABED).mul(u.caustics);`
and import `{ CAUSTIC_SHARPNESS_SEABED, causticPattern } from './caustics'` (drop `abs`, `mx_noise_float`, `pow` from its imports if now unused).

`sunShadowSampler.ts` (FluidSurface's shadow fields and `sunVisibility`, moved):

```ts
// The sun's shadow map as a visibility node (read as three's ShadowNode reads it: sprayOptics.shadowCoord),
// PCF 2×2, 1 without a comparable map — the spray's, shared with the underwater light shafts.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DepthTexture, LessEqualCompare, Matrix4 } from 'three';
import { float, mix, select, texture, uniform, vec2 } from 'three/tsl';
import { biasedShadowDepth } from '$lib/sim/depthBuffer';
import { comparableShadowMap, sunShadow, tslShadowCoord, tslShadowInside } from './fluid/sprayOptics';

export function createSunShadowSampler() {
    const placeholder = (() => { const t = new DepthTexture(1, 1); t.compareFunction = LessEqualCompare; return t; })();
    const tex: any = texture(placeholder);
    const u = {
        on: uniform(0), bias: uniform(0), texel: uniform(1 / 1024),
        matrix: uniform(new Matrix4()).onRenderUpdate(() => { const L = sunShadow.light; if (L) u.matrix.value.copy(L.shadow.matrix); }),
    };
    return {
        visibility(pW: any): any {
            const c: any = tslShadowCoord(u.matrix, pW);
            const z: any = biasedShadowDepth(c.z, u.bias);
            const tap = (dx: number, dy: number): any => tex.sample(c.xy.add(vec2(dx, dy).mul(u.texel))).compare(z);
            const pcf: any = tap(-0.5, -0.5).add(tap(0.5, -0.5)).add(tap(-0.5, 0.5)).add(tap(0.5, 0.5)).mul(0.25);
            return mix(float(1), select(tslShadowInside(c), pcf, float(1)), u.on);
        },
        /** Each frame: the current sun's map (or the placeholder), bias and texel. */
        sync(): void {
            const L = sunShadow.light, map = comparableShadowMap(L);
            tex.value = map ?? placeholder;
            u.on.value = map ? 1 : 0;
            if (L) { u.bias.value = L.shadow.bias; u.texel.value = 1 / L.shadow.mapSize.width; }
        },
        dispose(): void { placeholder.dispose(); },
    };
}
```

`fluid/surface.ts`: replace `shadowPlaceholder`, `shadowTex`, `shadow` and `sunVisibility` with `private readonly sun = createSunShadowSampler();`; `this.sunVisibility(pW)` → `this.sun.visibility(pW)`; the block at ≈ 283–286 (`const L = sunShadow.light, map = …`) → `this.sun.sync();`; `this.shadowPlaceholder.dispose()` → `this.sun.dispose()`. Remove the now-unused imports.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/effects/caustics.test.ts src/lib/sim/effects/seabed.test.ts src/lib/sim/effects/fluid/`
Expected: PASS (all, the seabed and fluid tests unchanged).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/effects/caustics.ts src/lib/sim/effects/caustics.test.ts src/lib/sim/effects/sunShadowSampler.ts src/lib/sim/effects/seabed.ts src/lib/sim/effects/fluid/surface.ts
git commit -m "refactor: the caustic pattern and the sun shadow-map sampler shared (seabed, spray; the underwater shafts next)"
```

---

### Task 5: Camera below the surface

**Files:**
- Modify: `src/lib/sim/components/CameraRig.svelte` (OrbitControls `maxPolarAngle`, the `useTask` after `modes.step`)
- Test: `src/lib/sim/underwater/cameraLimits.test.ts`, Create: `src/lib/sim/underwater/cameraLimits.ts`

**Interfaces:**
- Consumes: Task 2 `clampToFloor`; Task 3 `underwater.state.floor`.
- Produces: `UNDERWATER_POLAR = 0.95 * Math.PI`, `applyFloor(camera: { position: Vector3 }, target: Vector3, floor: number): boolean` (true when it moved anything).

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { UNDERWATER_POLAR, applyFloor } from './cameraLimits';

describe('camera limits under water', () => {
    it('the orbit may go well below the horizon (0.95 π)', () => {
        expect(UNDERWATER_POLAR).toBeCloseTo(0.95 * Math.PI);
    });
    it('the camera and its target are kept above the floor; above it nothing moves', () => {
        const cam = { position: new Vector3(0, -9, 0) }, target = new Vector3(0, -12, 0);
        expect(applyFloor(cam, target, -8)).toBe(true);
        expect(cam.position.y).toBeCloseTo(-7.9);
        expect(target.y).toBeCloseTo(-7.9);
        const cam2 = { position: new Vector3(0, 2, 0) }, t2 = new Vector3(0, 0.5, 0);
        expect(applyFloor(cam2, t2, -8)).toBe(false);
    });
    it('a raised floor (the seabed moved up, or shown again) lifts a camera that was deeper', () => {
        const cam = { position: new Vector3(0, -20, 0) }, target = new Vector3(0, -1, 0);
        applyFloor(cam, target, -12);
        expect(cam.position.y).toBeCloseTo(-11.9);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/cameraLimits.test.ts`
Expected: FAIL — `Cannot find module './cameraLimits'`.

- [ ] **Step 3: Implement**

```ts
// The camera under water (spec §2): the orbit may go below the horizon; the camera and its orbit target
// stay above the floor (the seabed, else 30 m: underwater/state.ts cameraFloor).
import type { Vector3 } from 'three';
import { clampToFloor } from './state';

export const UNDERWATER_POLAR = 0.95 * Math.PI;

export function applyFloor(camera: { position: Vector3 }, target: Vector3, floor: number): boolean {
    const cy = clampToFloor(camera.position.y, floor), ty = clampToFloor(target.y, floor);
    const moved = cy !== camera.position.y || ty !== target.y;
    camera.position.y = cy;
    target.y = ty;
    return moved;
}
```

`CameraRig.svelte`:
- `import { UNDERWATER_POLAR, applyFloor } from '$lib/sim/underwater/cameraLimits';` and `import { underwater } from '$lib/sim/underwater/hooks';`
- `maxPolarAngle={Math.PI * 0.49}` → `maxPolarAngle={UNDERWATER_POLAR}`
- after `const { orbit, aim } = modes.step(…); controls.enabled = orbit; if (aim) controls.update();` add:
  ```ts
  // Under water: never through the seabed (the floor follows the seabed's depth and visibility).
  if (mode !== 'pov' && applyFloor(controls.object, controls.target, underwater.state.floor)) controls.update();
  ```

- [ ] **Step 4: Run the tests and the autofixer**

Run: `npx vitest run src/lib/sim/underwater/ src/lib/sim/cameraFollow.test.ts` → PASS. Svelte autofixer on `CameraRig.svelte` → no issues.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/cameraLimits.ts src/lib/sim/underwater/cameraLimits.test.ts src/lib/sim/components/CameraRig.svelte
git commit -m "feat: the camera may go below the surface (orbit to 0.95 π), kept above the seabed (or 30 m)"
```

---

### Task 6: Mask, meniscus and fog in the post chain

**Files:**
- Create: `src/lib/sim/underwater/nodes.ts`
- Modify: `src/lib/sim/effects/pipelineOrder.ts` (+ its test), `src/lib/sim/components/RenderPipeline.svelte` (after `let color: unknown = composite ?? ap;`)
- Test: `src/lib/sim/underwater/nodes.test.ts`, `src/lib/sim/effects/pipelineOrder.test.ts`

**Interfaces:**
- Consumes: Task 1 constants (`WATER_IOR` not needed here); Task 2 `MENISCUS_M`; Task 3 `underwater` uniforms; `waves/surface.ts` `waveSurface`; `waterHooks` `bandSample`, `wakeBands`, `optics`; the atmosphere runtime's `illuminanceAt(pointWorld)`; `depthBuffer.ts` `REVERSED_DEPTH`, `isFarDepth`.
- Produces: `surfaceHeightNode(xz: Node<vec2>): Node<float>`, `lensNode(): { under: Node<float>; dist: Node<float> }` (per pixel, at the near plane), `underwaterComposite(o: { base: Node<vec4>; aerial: Node<vec4>; depth: Node<float>; shafts?: Node<vec3>; illuminanceAt: (p: Node<vec3>) => { direct: Node; indirect: Node } }): Node<vec4>`; `pipelineOrder` gains stage `'underwater'` right after `'aerial'` / `'clouds'`.

- [ ] **Step 1: Write the failing tests**

`pipelineOrder.test.ts` — change the first expectation to include the stage, add one:

```ts
    it('every effect on, with the clouds and the spray: no FXAA / SMAA after TRAA', () => {
        expect(pipelineOrder(all, atmo)).toEqual(['scene', 'ao', 'aerial', 'clouds', 'underwater', 'traa', 'fluid', 'bloom', 'tonemap']);
    });
    it('the underwater stage follows the haze and the clouds, before TRAA (it is jittered with the scene)', () => {
        const o = pipelineOrder({ ao: false, traa: true, bloom: false }, { clouds: false, fluid: false, aa: 'smaa' });
        expect(o.indexOf('underwater')).toBe(o.indexOf('aerial') + 1);
        expect(o.indexOf('underwater')).toBeLessThan(o.indexOf('traa'));
    });
```

and update `'nothing optional: …'` to `['scene', 'aerial', 'underwater', 'tonemap', 'fxaa']`.

`nodes.test.ts`:

```ts
import { describe, expect, it } from 'vitest';
import { vec2, vec4, float } from 'three/tsl';
import { lensNode, surfaceHeightNode, underwaterComposite } from './nodes';

const isNode = (n: unknown) => (n as { isNode?: boolean }).isNode === true;

describe('underwater nodes (graphs build; the numbers are the TS twins’, checked live)', () => {
    it("the surface height includes the waves and both wake bands' heights × the exact-surface factor", () => {
        const h = surfaceHeightNode(vec2(1, 2));
        expect(isNode(h)).toBe(true);
        const src = String((surfaceHeightNode as unknown as { toString(): string }).toString());
        expect(src).toMatch(/waveSurface/);
        expect(src).toMatch(/broad/);
        expect(src).toMatch(/strut/);
        expect(src).toMatch(/wakeBands\.height/);
    });
    it('the lens node gives under and dist; the composite returns a colour node', () => {
        const l = lensNode();
        expect(isNode(l.under) && isNode(l.dist)).toBe(true);
        const c = underwaterComposite({ base: vec4(0, 0, 0, 1), aerial: vec4(1, 1, 1, 1), depth: float(0.5), illuminanceAt: () => ({ direct: vec4(1).xyz, indirect: vec4(1).xyz }) });
        expect(isNode(c)).toBe(true);
    });
});
```

- [ ] **Step 2: Run them to see them fail**

Run: `npx vitest run src/lib/sim/underwater/nodes.test.ts src/lib/sim/effects/pipelineOrder.test.ts`
Expected: FAIL — `Cannot find module './nodes'`; the pipeline order without `'underwater'`.

- [ ] **Step 3: Implement**

`pipelineOrder.ts`: after `if (o.clouds) s.push('clouds');` add `s.push('underwater');` and add `'underwater'` to the `Stage` union.

`nodes.ts`:

```ts
// The underwater view in the post chain (spec §1, §3): the lens test per pixel at the near plane (the sea
// height there — the waves and the wake's heights, as the water's vertices — against the point's height),
// the meniscus band, and the fog for underwater pixels (Beer–Lambert with the water type's σ, the body
// colour in-scattered, a ray leaving the water fogged only to the surface). Skipped while inactive.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Fn, If, abs, cameraFar, cameraNear, cameraPosition, cameraProjectionMatrixInverse, cameraWorldMatrix, exp, float, getViewPosition, length, max, min, mix, normalize, screenUV, select, smoothstep, vec2, vec3, vec4 } from 'three/tsl';
import { waveSurface } from '$lib/waves/surface';
import { bandSample, optics, wakeBands } from '$lib/sim/effects/waterHooks';
import { REVERSED_DEPTH, isFarDepth } from '$lib/sim/depthBuffer';
import { MENISCUS_M } from './state';
import { underwater } from './hooks';

/** The water's height at world xz: the waves plus both wake bands' heights × the exact-surface factor. */
export const surfaceHeightNode = Fn(([xz]: [any]) => {
    const waves: any = waveSurface(xz);
    const broad: any = bandSample(wakeBands.broad, xz.sub(wakeBands.broad.origin));
    const strut: any = bandSample(wakeBands.strut, xz.sub(wakeBands.strut.origin));
    return waves.x.add(broad.x.add(strut.x).mul(wakeBands.height));
});

/** The pixel's near-plane point, in world space. */
const nearPoint = (): any => {
    const ndc = vec4(screenUV.x.mul(2).sub(1), screenUV.y.oneMinus().mul(2).sub(1), float(REVERSED_DEPTH ? 1 : 0), 1);
    const v: any = cameraProjectionMatrixInverse.mul(ndc);
    return cameraWorldMatrix.mul(vec4(v.xyz.div(v.w), 1)).xyz;
};

/** Per pixel: under (1 / 0) and the signed distance of its near-plane point to the surface (m). */
export function lensNode(): { under: any; dist: any } {
    const p: any = nearPoint();
    const dist: any = p.y.sub(surfaceHeightNode(p.xz)).toVar();
    return { under: select(dist.lessThan(0), float(1), float(0)), dist };
}

export function underwaterComposite(o: { base: any; aerial: any; depth: any; shafts?: any; illuminanceAt: (p: any) => { direct: any; indirect: any } }): any {
    return Fn(() => {
        const out = vec4(o.aerial).toVar();
        If(underwater.active.greaterThan(0.5), () => {
            const lens = lensNode();
            const d = o.depth.toVar();
            // The view ray and the distance to the visible surface (far: 200 m of water, beyond which it is opaque).
            const viewPos: any = getViewPosition(screenUV, d, cameraProjectionMatrixInverse);
            const dist = select(isFarDepth(d), float(200), length(viewPos)).toVar();
            const dirW: any = normalize(cameraWorldMatrix.mul(vec4(viewPos.xyz, 0)).xyz);
            // The part of the ray under the surface (underwater/optics.ts underwaterLength, with the local level).
            const level = underwater.waterLevel;
            const camY = cameraPosition.y;
            const tSurf = level.sub(camY).div(select(abs(dirW.y).lessThan(1e-6), float(1e-6), dirW.y));
            const below = camY.lessThan(level);
            const wetLen = select(below, select(tSurf.greaterThan(0), min(dist, tSurf), dist), select(tSurf.greaterThan(0), max(float(0), dist.sub(tSurf)), float(0)));
            // In-scattered light: the body colour lit by the sky and sun at the surface above the camera,
            // dimmed with depth below it, brighter looking up.
            const light = o.illuminanceAt(vec3(cameraPosition.x, level, cameraPosition.z));
            const depthBelow = max(float(0), level.sub(camY));
            const down = exp(vec3(optics.sigma).mul(depthBelow).negate());
            const up = smoothstep(float(-0.5), float(1), dirW.y).mul(0.6).add(0.4);
            const inscatter = vec3(optics.body as never).mul(vec3(light.direct).add(vec3(light.indirect))).mul(1 / Math.PI).mul(down).mul(up);
            const T = exp(vec3(optics.sigma).mul(wetLen).negate());
            const fogged = vec3(o.base.rgb).mul(T).add(vec3(1).sub(T).mul(inscatter)).add(o.shafts ? vec3(o.shafts) : vec3(0));
            const under = mix(vec3(o.aerial.rgb), fogged, lens.under);
            // The meniscus: a dark band within 3 mm of the surface, its upper edge bright.
            const m = smoothstep(float(MENISCUS_M), float(0), abs(lens.dist));
            const edge = smoothstep(float(MENISCUS_M * 0.3), float(0), abs(lens.dist.sub(MENISCUS_M * 0.8)));
            out.rgb.assign(mix(under, under.mul(0.15), m).add(vec3(edge).mul(0.6)));
        });
        return out;
    })();
}
```

`RenderPipeline.svelte`, after `let color: unknown = composite ?? ap;`:

```ts
        // Under water (underwater/nodes.ts): the fog for underwater pixels, the meniscus — skipped at
        // runtime while the camera is clearly above the water.
        if (stages.includes('underwater')) {
            color = own.own(convertToTexture(underwaterComposite({
                base, aerial: color, depth, shafts: shaftsNode ?? undefined,
                illuminanceAt: atmosphere.illuminanceAt as never,
            }) as never));
        }
```

(`shaftsNode` arrives in Task 8; until then declare `const shaftsNode: unknown = null;` just above this block.) Import `underwaterComposite` from `$lib/sim/underwater/nodes`.

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/underwater/ src/lib/sim/effects/pipelineOrder.test.ts` → PASS. If `toString()` on the `Fn` does not carry source names, replace that assertion by building `surfaceHeightNode` with `wakeBands.height.value = 0` and `1` and asserting the two graphs differ in their uniform references (`JSON.stringify` of `node.getNodeType` is not enough — compare `wakeBands.height` being reachable via `node.traverse`).

- [ ] **Step 5: Run the suite, svelte-check, autofixer on RenderPipeline**

Run: `npx vitest run` → all pass; `npx svelte-check --threshold error` → 1 pre-existing.

- [ ] **Step 6: Commit**

```bash
git add src/lib/sim/underwater/nodes.ts src/lib/sim/underwater/nodes.test.ts src/lib/sim/effects/pipelineOrder.ts src/lib/sim/effects/pipelineOrder.test.ts src/lib/sim/components/RenderPipeline.svelte
git commit -m "feat: the underwater stage — per-pixel lens test at the near plane (waves + wake heights), meniscus, Beer–Lambert fog from the water type, skipped while above water"
```

---

### Task 7: The surface seen from below

**Files:**
- Create: `src/lib/sim/underwater/underside.ts`
- Modify: `src/lib/sim/components/Water.svelte` (the tile meshes at the end of the template; the material section)
- Test: `src/lib/sim/underwater/underside.test.ts`

**Interfaces:**
- Consumes: Task 3 `underwater`, `underwaterSky.env`; the water's `material.positionNode` and its world normal node (`nWater` in `Water.svelte`); `optics`; `trailSample`.
- Produces: `createUndersideMaterial(o: { positionNode: Node; normalWorld: Node; foam: Node<float>; refraction: Texture; refractionDepth: Texture }): MeshStandardNodeMaterial` (BackSide, unlit: emissive only), `undersideVisible(): boolean` reading `underwater.state.active`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { BackSide, DataTexture, DepthTexture } from 'three';
import { float, positionLocal, vec3 } from 'three/tsl';
import { createUndersideMaterial, undersideVisible } from './underside';
import { updateUnderwater } from './hooks';

describe('the water from below', () => {
    it('a back-face material sharing the water vertex displacement, lit by emission only', () => {
        const m = createUndersideMaterial({ positionNode: positionLocal, normalWorld: vec3(0, 1, 0), foam: float(0), refraction: new DataTexture(), refractionDepth: new DepthTexture(1, 1) });
        expect(m.side).toBe(BackSide);
        expect(m.positionNode).toBe(positionLocal);
        expect(m.emissiveNode).toBeTruthy();
        m.dispose();
    });
    it('shown only while the underwater path runs', () => {
        updateUnderwater({ camY: 50, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'medium' });
        expect(undersideVisible()).toBe(false);
        updateUnderwater({ camY: -1, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'medium' });
        expect(undersideVisible()).toBe(true);
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/underside.test.ts`
Expected: FAIL — `Cannot find module './underside'`.

- [ ] **Step 3: Implement**

```ts
// The water seen from below (spec §4): a back-face material on the water's own displaced geometry. Inside
// Snell's window (incidence under ≈ 48.6°) the refracted ray's sky (the sky environment) or what lies
// above the surface (the refraction prepass, rendered from this camera), × Fresnel transmission; beyond
// it total internal reflection: the in-scattered underwater colour, a silvery-green ceiling. The trail's
// foam shows as brighter patches. Emission only (it is light arriving from above / reflected inside).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { BackSide, type Texture } from 'three';
import { MeshStandardNodeMaterial } from 'three/webgpu';
import { Fn, cameraPosition, exp, float, max, mix, normalize, positionWorld, pow, refract, screenUV, select, step, texture, vec3 } from 'three/tsl';
import { forwardDepth } from '$lib/sim/depthBuffer';
import { optics } from '$lib/sim/effects/waterHooks';
import { WATER_IOR } from './optics';
import { underwater, underwaterSky } from './hooks';

export function createUndersideMaterial(o: { positionNode: any; normalWorld: any; foam: any; refraction: Texture; refractionDepth: Texture }): MeshStandardNodeMaterial {
    const m = new MeshStandardNodeMaterial({ side: BackSide, roughness: 1, metalness: 0 });
    m.name = 'WaterUnderside';
    m.positionNode = o.positionNode;
    m.colorNode = vec3(0);
    m.emissiveNode = Fn(() => {
        const n = normalize(o.normalWorld).negate();                       // pointing down, into the water
        const v = normalize(positionWorld.sub(cameraPosition));             // from the eye, going up
        const t: any = refract(v, n, float(WATER_IOR));                     // zero vector beyond the critical angle
        const inside = step(float(1e-4), t.dot(t));
        const cosT = max(float(0), t.dot(n.negate()));
        const fresnelT = float(1).sub(float(0.02).add(float(0.98).mul(pow(float(1).sub(cosT), 5)))).mul(inside);
        // Above the surface: the refraction prepass where it saw something, else the sky along the ray.
        const behind = texture(o.refractionDepth, screenUV).x;
        const sceneAbove = texture(o.refraction, screenUV).rgb;
        const sky = (underwaterSky.env as any).sample ? (underwaterSky.env as any).sample(normalize(t)) : vec3(0);
        const above = select(forwardDepth(behind).lessThan(0.9999), sceneAbove, vec3(sky));
        // Beyond the window: the underwater colour reflected (the body colour, dimmed with depth below).
        const depthBelow = max(float(0), underwater.waterLevel.sub(cameraPosition.y));
        const reflected = vec3(optics.body as never).mul(exp(vec3(optics.sigma).mul(depthBelow).negate())).mul(0.6);
        const water = mix(reflected, vec3(above), fresnelT);
        return mix(water, vec3(0.6, 0.65, 0.65), o.foam.clamp(0, 1));
    })();
    return m;
}

export const undersideVisible = (): boolean => underwater.state.active;
```

Check `pmremTexture` sampling: in TSL a PMREM node is sampled with a direction by building `pmremTexture(texture, uvNode, levelNode)`; if `underwaterSky.env.sample` is undefined, build `pmremTexture((underwaterSky.env as any).value, normalize(t), float(0))` instead and keep the slot's value swaps working by reading `.value` each build (the material rebuilds when `setUnderwaterSky` sets `m.needsUpdate = true` — add a listener list in `hooks.ts`: `onUnderwaterSky(cb)`).

`Water.svelte`:
- import `{ createUndersideMaterial, undersideVisible }` and `useTask` already imported;
- after `material.emissiveNode = atmoEmissive;` block, build `const underside = createUndersideMaterial({ positionNode: material.positionNode, normalWorld: nWater, foam: trF.y.mul(trail.show), refraction: refractTarget.texture, refractionDepth: refractTarget.depthTexture! });`
- in the template, after the subdivided tiles' `{#each}` and the flat mesh, add a second group with the same meshes using `material={underside}` and `visible={undersideOn}`, where `let undersideOn = $state(false);` and in the existing per-frame task `undersideOn = undersideVisible();` (only assign when it changes, to avoid reactivity churn: `if (undersideOn !== v) undersideOn = v;`);
- the refraction prepass hides the underside meshes too: add their group to the `renderHiding([...])` list;
- dispose `underside` in `onDestroy`.

- [ ] **Step 4: Run the tests and autofixer**

Run: `npx vitest run src/lib/sim/underwater/ src/lib/sim/components/` → PASS. Svelte autofixer on `Water.svelte`.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/underside.ts src/lib/sim/underwater/underside.test.ts src/lib/sim/components/Water.svelte src/lib/sim/underwater/hooks.ts
git commit -m "feat: the water seen from below — Snell's window (sky and the scene above, Fresnel transmission) and total internal reflection beyond, foam as brighter patches; underside meshes only while underwater"
```

---

### Task 8: Light shafts

**Files:**
- Create: `src/lib/sim/underwater/shafts.ts`
- Modify: `src/lib/sim/components/RenderPipeline.svelte` (replace the `shaftsNode = null` placeholder from Task 6)
- Test: `src/lib/sim/underwater/shafts.test.ts`

**Interfaces:**
- Consumes: Task 3 `underwater` (`active`, `shafts`, `waterLevel`); Task 4 `causticPattern`, `createSunShadowSampler`; Task 1 `WATER_IOR`; `optics`; the sun direction (`seabedUniforms.sunDir`, already the world sun direction each frame).
- Produces: `SHAFT_SAMPLES = 16`, `SHAFT_RANGE_M = 40`, `shaftStrength(sunY: number): number` (0 below the horizon, smooth up to 1 at 25°), `shaftsDue(): boolean` (`underwater.shafts.value > 0.5`), `createShafts(depth: Node<float>): { node: Node<vec3>; rtt: RTTNode; sync(): void; dispose(): void }` (half resolution; its render skipped unless due).

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { float } from 'three/tsl';
import { SHAFT_RANGE_M, SHAFT_SAMPLES, createShafts, shaftStrength, shaftsDue } from './shafts';
import { updateUnderwater } from './hooks';

describe('light shafts', () => {
    it('16 samples up to 40 m', () => {
        expect(SHAFT_SAMPLES).toBe(16);
        expect(SHAFT_RANGE_M).toBe(40);
    });
    it('none with the sun at or below the horizon; full from ~25° up', () => {
        expect(shaftStrength(-0.1)).toBe(0);
        expect(shaftStrength(0)).toBe(0);
        expect(shaftStrength(Math.sin(25 * Math.PI / 180))).toBeCloseTo(1, 6);
        expect(shaftStrength(0.2)).toBeGreaterThan(0);
    });
    it('due only while underwater and not on Low (a quality switch stops them at once)', () => {
        updateUnderwater({ camY: -1, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'medium' });
        expect(shaftsDue()).toBe(true);
        updateUnderwater({ camY: -1, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'low' });
        expect(shaftsDue()).toBe(false);
        updateUnderwater({ camY: 50, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'high' });
        expect(shaftsDue()).toBe(false);
    });
    it('its half-resolution pass does not render while not due', () => {
        const s = createShafts(float(0.5));
        updateUnderwater({ camY: 50, localWater: 0, hs: 0, seabed: true, seabedDepth: 8, quality: 'high' });
        expect(s.rtt.updateBefore({} as never)).toBeUndefined();     // gated: the real render never runs
        s.dispose();
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/shafts.test.ts`
Expected: FAIL — `Cannot find module './shafts'`.

- [ ] **Step 3: Implement**

```ts
// Underwater light shafts (spec §5): a half-resolution pass for underwater pixels — along each view ray (to
// the scene or 40 m) 16 samples accumulate in-scattered sunlight: the surface's wave pattern projected along
// the refracted sun (the caustics, sharpened into shafts) × the sun's shadow map (the boat's gaps),
// attenuated through the water above and along the ray. Off on Low; zero with the sun below the horizon.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Fn, Loop, cameraPosition, cameraProjectionMatrixInverse, cameraWorldMatrix, exp, float, getViewPosition, int, length, max, min, normalize, screenUV, select, time, uniform, vec3, vec4, convertToTexture } from 'three/tsl';
import { causticPattern } from '$lib/sim/effects/caustics';
import { createSunShadowSampler } from '$lib/sim/effects/sunShadowSampler';
import { seabedUniforms } from '$lib/sim/effects/seabed';
import { optics } from '$lib/sim/effects/waterHooks';
import { isFarDepth } from '$lib/sim/depthBuffer';
import { throttleUpdateBefore } from '$lib/sim/frameCadence';
import { WATER_IOR } from './optics';
import { underwater } from './hooks';

export const SHAFT_SAMPLES = 16;
export const SHAFT_RANGE_M = 40;
const SHARPNESS = 24;                         // the caustics' ridges sharpened into shafts

export function shaftStrength(sunY: number): number {
    if (sunY <= 0) return 0;
    const t = Math.min(1, sunY / Math.sin(25 * Math.PI / 180));
    return t * t * (3 - 2 * t);
}
export const shaftsDue = (): boolean => (underwater.shafts.value as number) > 0.5;

export function createShafts(depth: any) {
    const sun = createSunShadowSampler();
    const strength = uniform(0);
    const node = Fn(() => {
        const d = depth.toVar();
        const viewPos: any = getViewPosition(screenUV, d, cameraProjectionMatrixInverse);
        const dist = min(select(isFarDepth(d), float(SHAFT_RANGE_M), length(viewPos)), float(SHAFT_RANGE_M));
        const dir = normalize(cameraWorldMatrix.mul(vec4(viewPos.xyz, 0)).xyz);
        // The sun's direction under water (refracted at a flat surface): its xz shrinks by 1/n.
        const s: any = seabedUniforms.sunDir;
        const refr = normalize(vec3(s.x.div(WATER_IOR), s.y, s.z.div(WATER_IOR)));
        const acc = vec3(0).toVar();
        const step = dist.div(SHAFT_SAMPLES);
        Loop({ start: int(0), end: int(SHAFT_SAMPLES), condition: '<' }, ({ i }: any) => {
            const p: any = cameraPosition.add(dir.mul(float(i).add(0.5).mul(step)));
            const depthBelow = max(float(0), underwater.waterLevel.sub(p.y));
            // Where the sun's ray through p crossed the surface.
            const q = p.xz.add(refr.xz.div(max(refr.y, 0.2)).mul(depthBelow));
            const pattern = causticPattern(q, time, SHARPNESS);
            const light = exp(vec3(optics.sigma).mul(depthBelow.div(max(refr.y, 0.2)).add(float(i).add(0.5).mul(step))).negate());
            acc.addAssign(light.mul(pattern).mul(sun.visibility(p)).mul(select(p.y.lessThan(underwater.waterLevel), float(1), float(0))));
        });
        return acc.mul(step).mul(vec3(optics.body as never)).mul(strength).mul(0.15);
    })();
    const rtt: any = convertToTexture(node);
    rtt.setResolutionScale?.(0.5);
    throttleUpdateBefore(rtt, shaftsDue);
    return {
        node: rtt,
        rtt,
        /** Each frame: the sun's shadow map and the strength from the sun's height. */
        sync(): void {
            sun.sync();
            strength.value = shaftStrength(seabedUniforms.sunDir.value.y);
        },
        dispose(): void { rtt.dispose?.(); sun.dispose(); },
    };
}
```

`RenderPipeline.svelte`: replace `const shaftsNode: unknown = null;` with
```ts
        const shafts = stages.includes('underwater') ? createShafts(depth) : null;
        if (shafts) own.own(shafts);
        const shaftsNode = shafts?.node ?? null;
        shaftsSync = shafts ? () => shafts.sync() : null;
```
declare `let shaftsSync: (() => void) | null = null;` at component level and call `shaftsSync?.();` in the per-frame `useTask` before `pipeline.render()`. (`own.own(x)` calls `x.dispose()` on the next rebuild — `createShafts` returns an object with `dispose`.)

- [ ] **Step 4: Run the tests**

Run: `npx vitest run src/lib/sim/underwater/ src/lib/sim/effects/` → PASS.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/shafts.ts src/lib/sim/underwater/shafts.test.ts src/lib/sim/components/RenderPipeline.svelte
git commit -m "feat: underwater light shafts — half resolution, 16 samples to 40 m, the surface pattern along the refracted sun × the sun's shadow, off on Low and while above water"
```

---

### Task 9: Wet lens

**Files:**
- Create: `src/lib/sim/underwater/wetLens.ts`
- Modify: `src/lib/sim/components/RenderPipeline.svelte` (the per-frame task, after `pipeline.render()`)
- Test: `src/lib/sim/underwater/wetLens.test.ts`

**Interfaces:**
- Consumes: Task 2 `createWetLensTimeline`, `WetLensFrame`; Task 3 `underwater.state.lensUnder`.
- Produces: `class WetLensOverlay { constructor(); frame(renderer: WebGPURenderer, dt: number): boolean /* drew */; dispose(): void }` — copies the canvas and draws only while the timeline is not `'none'`.

- [ ] **Step 1: Write the failing test**

```ts
import { describe, expect, it } from 'vitest';
import { WetLensOverlay } from './wetLens';
import { underwater } from './hooks';

const renderer = () => {
    const calls: string[] = [];
    return {
        calls,
        r: {
            getDrawingBufferSize: (v: { set(x: number, y: number): unknown }) => v.set(64, 32),
            copyFramebufferToTexture: () => calls.push('copy'),
            setRenderTarget: () => {},
            getRenderTarget: () => null,
            autoClear: true,
            render: () => calls.push('draw'),
        },
    };
};

describe('wet lens overlay', () => {
    it('costs nothing while the lens stays dry or wet', () => {
        const o = new WetLensOverlay();
        const { r, calls } = renderer();
        underwater.state.lensUnder = false;
        expect(o.frame(r as never, 0.016)).toBe(false);
        expect(o.frame(r as never, 0.016)).toBe(false);
        expect(calls).toEqual([]);
        o.dispose();
    });
    it('surfacing: copies the frame and draws the droplets for 1.5 s', () => {
        const o = new WetLensOverlay();
        const { r, calls } = renderer();
        underwater.state.lensUnder = true;
        o.frame(r as never, 0.016);
        o.frame(r as never, 0.5);                    // the dive's blur ends
        underwater.state.lensUnder = false;
        expect(o.frame(r as never, 0.016)).toBe(true);
        expect(calls.slice(-2)).toEqual(['copy', 'draw']);
        expect(o.frame(r as never, 1.6)).toBe(false);
        o.dispose();
    });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `npx vitest run src/lib/sim/underwater/wetLens.test.ts`
Expected: FAIL — `Cannot find module './wetLens'`.

- [ ] **Step 3: Implement**

```ts
// The wet lens (spec §6), drawn after the pipeline only while it runs: surfacing, 6–12 droplets that
// refract the frame behind them, slide down and fade over 1.5 s, with a 0.3 s blur first; diving, a 0.3 s
// blur. The frame is copied to a texture only then — no cost otherwise.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { FramebufferTexture, NearestFilter, Vector2 } from 'three';
import { NodeMaterial, QuadMesh, type WebGPURenderer } from 'three/webgpu';
import { Fn, Loop, float, hash, int, length, max, mix, screenUV, smoothstep, texture, uniform, vec2, vec4 } from 'three/tsl';
import { WET_LENS_BLUR_S, WET_LENS_DROPS_S, createWetLensTimeline } from './state';
import { underwater } from './hooks';

const MAX_DROPS = 12;

export class WetLensOverlay {
    private readonly timeline = createWetLensTimeline();
    private readonly size = new Vector2();
    private frameTex = new FramebufferTexture(1, 1);
    private readonly u = { t: uniform(0), kind: uniform(0), seed: uniform(0), aspect: uniform(1) };
    private readonly tex: any = texture(this.frameTex);
    private readonly quad: QuadMesh;

    constructor() {
        this.frameTex.minFilter = this.frameTex.magFilter = NearestFilter;
        const m = new NodeMaterial();
        m.name = 'WetLens';
        const u = this.u, tex = this.tex;
        m.fragmentNode = Fn(() => {
            const uv = screenUV.toVar();
            const blurT = max(float(0), float(1).sub(u.t.div(WET_LENS_BLUR_S)));
            // A cheap blur: 4 taps, wider at the start.
            const r = blurT.mul(0.006);
            const blurred = tex.sample(uv.add(vec2(r, 0))).add(tex.sample(uv.sub(vec2(r, 0)))).add(tex.sample(uv.add(vec2(0, r)))).add(tex.sample(uv.sub(vec2(0, r)))).mul(0.25);
            const out = vec4(blurred).toVar();
            // Droplets (surfacing only): placed by the seed, sliding down, fading over 1.5 s.
            const life = float(1).sub(u.t.div(WET_LENS_DROPS_S)).clamp(0, 1).mul(u.kind.equal(1).select(float(1), float(0)));
            Loop({ start: int(0), end: int(MAX_DROPS), condition: '<' }, ({ i }: any) => {
                const k = float(i).add(u.seed.mul(0.001));
                const c = vec2(hash(k), hash(k.add(17.3)).add(u.t.mul(hash(k.add(3.1)).mul(0.25))));
                const radius = hash(k.add(9.7)).mul(0.03).add(0.012);
                const d = length(uv.sub(c).mul(vec2(u.aspect, 1))).div(radius);
                const inDrop = smoothstep(float(1), float(0.85), d).mul(life).mul(float(i).lessThan(hash(u.seed).mul(6).add(6)).select(float(1), float(0)));
                const lens = tex.sample(uv.add(uv.sub(c).mul(-0.6).mul(d.oneMinus().max(0))));
                out.assign(mix(out, lens.mul(1.08), inDrop));
            });
            return vec4(out.rgb, 1);
        })();
        this.quad = new QuadMesh(m);
    }

    /** One frame after the pipeline rendered to the canvas; true when it drew. */
    frame(renderer: WebGPURenderer, dt: number): boolean {
        const f = this.timeline.update(underwater.state.lensUnder, dt);
        if (f.kind === 'none') return false;
        renderer.getDrawingBufferSize(this.size);
        if (this.frameTex.image.width !== this.size.x || this.frameTex.image.height !== this.size.y) {
            this.frameTex.dispose();
            this.frameTex = new FramebufferTexture(this.size.x, this.size.y);
            this.tex.value = this.frameTex;
        }
        this.u.t.value = f.t;
        this.u.kind.value = f.kind === 'drops' ? 1 : 0;
        this.u.seed.value = f.seed % 10007;
        this.u.aspect.value = this.size.x / this.size.y;
        renderer.copyFramebufferToTexture(this.frameTex);
        const auto = renderer.autoClear;
        renderer.autoClear = false;
        this.quad.render(renderer);
        renderer.autoClear = auto;
        return true;
    }

    dispose(): void {
        this.frameTex.dispose();
        (this.quad.material as NodeMaterial).dispose();
    }
}
```

The test's stub renderer has `render` but `QuadMesh.render(renderer)` calls `renderer.render(this, camera)` — that records `'draw'` as expected.

`RenderPipeline.svelte`: `const wetLens = new WetLensOverlay();` at component level; in the per-frame task, right after `pipeline.render()`: `wetLens.frame(gpu, Math.min(delta, 0.1));`; in `onDestroy`: `wetLens.dispose();`.

- [ ] **Step 4: Run the tests and autofixer**

Run: `npx vitest run src/lib/sim/underwater/` → PASS. Autofixer on `RenderPipeline.svelte`.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/underwater/wetLens.ts src/lib/sim/underwater/wetLens.test.ts src/lib/sim/components/RenderPipeline.svelte
git commit -m "feat: wet lens at the surface — droplets sliding and fading over 1.5 s with a short blur surfacing, a blur diving; drawn only while it runs"
```

---

### Task 10: Live verification and cost

**Files:** none (scratch scripts under the session scratchpad).

- [ ] **Step 1: Full checks**

Run: `npx vitest run` → all pass; `npx svelte-check --threshold error` → 1 pre-existing (Ranger.svelte).

- [ ] **Step 2: Live, headful WebGPU, 2560 × 1440 page, viewer in the 3D layout maximized (canvas ≈ 2282 × 1352)**

With the sim running. Do not click by bare text (the flight card's MANUAL arms the sim); drive the camera with `page.mouse` drags on the canvas and the wheel. Shots and checks:
1. Calm sea, camera lowered until the waterline crosses the middle of the frame: a smooth line following the waves, the meniscus band, fog below, the sky above.
2. A moderate sea (if the sim offers one): the waterline moving with the waves, no staircase.
3. Under the boat looking up: Snell's window bright with the sky, the silvery-green ceiling beyond, foam patches, the hull and foils fogged with distance.
4. The vortex layer on (B): the sheet seen from below, fogged with distance.
5. Crossing up and down: the droplets and the blur, then gone.
6. Light shafts visible with the sun up; none at night (Graphics → sun below the horizon).
7. Seabed off / depth changed while below: the camera rises to the new floor.

- [ ] **Step 3: Cost**

Inject the WebGPU-level profiler (exact timestamps: Chrome with `--enable-webgpu-developer-features --enable-dawn-features=allow_unsafe_apis`), compare per-pass 20th-percentile times in one session: camera clearly above water (must equal today's frame: the new stage skipped, the shafts and wet-lens passes absent) vs camera below (mask + fog + shafts + underside ≤ 1 ms total). Record the numbers in the final report. If the mask alone exceeds ~0.4 ms, add the 8 × 8 block pre-pass (spec §1): a `convertToTexture` at 1/8 resolution of `min` / `max` of `lensNode().dist` at the block's 4 corners, read by `underwaterComposite` to skip `lensNode()` where both have the same sign and |min| exceeds the waves' slope × block size — test-first, as a follow-up task.

- [ ] **Step 4: Report** — the shots, the numbers, anything off spec (as rulings).
