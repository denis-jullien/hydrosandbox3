# Takram clouds port — completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the takram clouds port: light shafts, haze, clouds in the environment (ambient light + sea reflection), shadow-cascade fallback and fades, a sunset hold, a renderer singleton across sky switches, accurate ground bounce on High, repo hygiene.

**Architecture:** The cloud march moves from `cloudsPass.ts` into a reusable `march.ts` (screen pass + environment cube). The screen pass gains a shadow-length output; the resolve writes colour + aux (shadow length, front depth) into a 2-target history. A takram-side composite (clouds over the sky, then takram's analytic haze over every pixel) replaces the takram-free one; the aerial perspective receives the resolved shadow length. A cube environment (takram sky + low-quality clouds, PMREM) replaces `skyEnvironment()` once the clouds load. Materials read near + far shadow maps. The runtime keeps one clouds renderer for the session.

**Tech Stack:** three 0.186.1 WebGPU/TSL (`CubeCamera`, `pmremTexture`, MRT), `@takram/three-atmosphere@0.19.1/webgpu` (`sky`, `getIndirectLuminanceToPoint`, `getSplitScalarIlluminance`, `getSplitIlluminance`, `aerialPerspective` shadow length), Svelte 5 / Threlte 8, vitest.

**Spec:** `docs/superpowers/specs/2026-09-26-takram-clouds-port-design.md` (Addendum).

## Global Constraints

- Branch `beauty`; check `git branch --show-current` = `beauty` before every commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- No new npm dependencies; water displacement unchanged; Classic mode unchanged by this plan.
- Only `runtime.ts` (dynamic import) reaches modules importing `@takram/*`; `shadowSample.ts`, `cloudsState.ts`, `clouds/layers.ts`, `clouds/quality.ts`, `clouds/shadowFrame.ts`, `clouds/schedule.ts` stay takram-free.
- Texture reads inside loops / non-uniform branches use explicit LOD.
- Restart the dev server before every visual check (Vite HMR duplicates module singletons). The WebGPU shoot tool runs with vsync off (locked-screen rAF).
- `npx vitest run` green; `npm run check` only the 7 pre-existing errors; svelte-autofixer on changed `.svelte`; `npm run build` passes.

## Review Focus

1. Light shafts and haze with the sun low / below the horizon and with the preset `clear` → finite values, no haze without clouds, no shafts below Medium→High switch artefacts.
2. Hull pixels: haze uses the hull's own distance (no sea-distance haze on the near hull); sky pixels behind clouds: haze clamped at the clouds' front.
3. Environment: preset `clear` shows a clear-sky environment (no stale clouds); sun changes refresh it; no material rebuild per preset change.
4. Sky switches Atmosphere ↔ Classic: no texture re-fetch, no recompile after the first time, no leaked targets; failure still falls back ("clouds unavailable").
5. Shadow maps: material shadows continuous across the near/far boundary and fading at the far edge; sunset has no pop; below −3° no shadow work.

---

### Task 1: Pure additions — light-shaft/environment quality, shadow mode, environment schedule

**Files:**
- Modify: `src/lib/sim/atmosphere/clouds/quality.ts`, `src/lib/sim/atmosphere/clouds/shadowFrame.ts`
- Create: `src/lib/sim/atmosphere/clouds/schedule.ts`
- Test: `quality.test.ts`, `shadowFrame.test.ts`, `schedule.test.ts` (same folder)

**Interfaces — Produces:** `CloudsQuality.lightShafts`, `.maxShadowLengthIterationCount`, `.minShadowLengthStepSize`, `.maxShadowLengthRayDistance`; `ENVIRONMENT_QUALITY`; `shadowMode(sunY): 'render' | 'hold' | 'off'`; `environmentDue(sinceLast: number, sunAngleRad: number, force: boolean): boolean`.

- [ ] **Step 1: Failing tests** — append to `quality.test.ts`:

```ts
describe('light shafts and the environment march', () => {
    it('march light shafts on High only (takram presets)', () => {
        expect(cloudsQuality('high').lightShafts).toBe(true);
        expect(cloudsQuality('medium').lightShafts).toBe(false);
        expect(cloudsQuality('low').lightShafts).toBe(false);
    });
    it('keeps the environment march cheap', () => {
        expect(ENVIRONMENT_QUALITY.lightShafts).toBe(false);
        expect(ENVIRONMENT_QUALITY.shapeDetail).toBe(false);
        expect(ENVIRONMENT_QUALITY.maxIterationCount).toBeLessThanOrEqual(128);
    });
});
```

(import `ENVIRONMENT_QUALITY` next to `cloudsQuality`). Append to `shadowFrame.test.ts`:

```ts
describe('shadowMode', () => {
    const y = (deg: number) => Math.sin((deg * Math.PI) / 180);
    it('renders by day, holds around sunset, stops at night', () => {
        expect(shadowMode(y(30))).toBe('render');
        expect(shadowMode(y(0.1))).toBe('hold');
        expect(shadowMode(y(-2))).toBe('hold');
        expect(shadowMode(y(-5))).toBe('off');
    });
});
```

(import `shadowMode`). Create:

```ts file=src/lib/sim/atmosphere/clouds/schedule.test.ts
import { describe, expect, it } from 'vitest';
import { environmentDue } from './schedule';

describe('environmentDue', () => {
    it('refreshes once a second, on a sun move of half a degree, or when forced', () => {
        expect(environmentDue(0.2, 0, false)).toBe(false);
        expect(environmentDue(1.0, 0, false)).toBe(true);
        expect(environmentDue(0.2, (0.6 * Math.PI) / 180, false)).toBe(true);
        expect(environmentDue(0, 0, true)).toBe(true);
    });
});
```

- [ ] **Step 2: Run** `npx vitest run src/lib/sim/atmosphere/clouds` — Expected: FAIL (missing exports / module).

- [ ] **Step 3: Implement.** In `quality.ts` add to `CloudsQuality`:

```ts
    /** takram light shafts (shadow length); expensive — High only. */
    lightShafts: boolean;
    maxShadowLengthIterationCount: number;
    minShadowLengthStepSize: number;
    maxShadowLengthRayDistance: number;
```

set in `HIGH`: `lightShafts: true, maxShadowLengthIterationCount: 500, minShadowLengthStepSize: 50, maxShadowLengthRayDistance: 2e5,`; in `MEDIUM` and `LOW`: `lightShafts: false,`; and add

```ts
/** The environment cube's march (6 × 64² rays, refreshed about once a second). */
export const ENVIRONMENT_QUALITY: CloudsQuality = {
    ...LOW,
    maxIterationCount: 128,
    minStepSize: 150,
    maxIterationCountToSun: 1,
    shadowSampleCount: 1,
    lightShafts: false,
};
```

In `shadowFrame.ts` append:

```ts
export type ShadowMode = 'render' | 'hold' | 'off';

/** Beer shadow maps by the world sun direction's y: rendered with the sun above ≈ 0.3°, held (kept,
 *  not re-rendered; clouds at 1–2 km still see the sun) down to ≈ −3°, then off — no pop at sunset. */
export function shadowMode(sunY: number): ShadowMode {
    return sunY > 0.005 ? 'render' : sunY > -0.05 ? 'hold' : 'off';
}
```

```ts file=src/lib/sim/atmosphere/clouds/schedule.ts
// When the clouds' environment cube is re-rendered: the clouds drift, so about once a second, sooner
// when the sun moves (manual sliders), or on demand (preset change, first frame).

const PERIOD_S = 1;
const SUN_ANGLE_RAD = (0.5 * Math.PI) / 180;

export function environmentDue(sinceLast: number, sunAngleRad: number, force: boolean): boolean {
    return force || sinceLast >= PERIOD_S || sunAngleRad > SUN_ANGLE_RAD;
}
```

- [ ] **Step 4: Run** `npx vitest run src/lib/sim/atmosphere/clouds` — Expected: PASS.
- [ ] **Step 5: Commit** `clouds completion: quality flags for light shafts / environment march, sunset shadow mode, environment schedule`.

### Task 2: Shadow maps — near/far for materials, blended cascades, haze uniforms, hygiene

**Files:** Modify `src/lib/sim/clouds/shadowSample.ts` (rewrite), `src/lib/sim/atmosphere/clouds/shadowPass.ts` (`createShadowSampler`), `src/lib/sim/atmosphere/clouds/media.ts` (haze uniforms); Create `.gitattributes`; Test: `src/lib/sim/atmosphere/cloudsState.test.ts` (shadow frames exist).

**Interfaces — Produces:** `takramShadowTarget`, `takramFarShadowTarget`, `takramShadow { enabled, near: MapFrame, far: MapFrame }`; `cloudsUniforms.hazeDensityScale / hazeExponent / hazeScatteringCoefficient / hazeAbsorptionCoefficient`.

- [ ] **Step 1: Failing test** — in `cloudsState.test.ts` add:

```ts
    it('exposes the near and far shadow-map frames to the materials', () => {
        expect(takramShadow.near.halfExtent.value).toBeGreaterThan(0);
        expect(takramShadow.far.halfExtent.value).toBeGreaterThan(takramShadow.near.halfExtent.value);
    });
```

- [ ] **Step 2: Run** `npx vitest run src/lib/sim/atmosphere/cloudsState.test.ts` — Expected: FAIL (`near` undefined).

- [ ] **Step 3: Implement.**

```ts file=src/lib/sim/clouds/shadowSample.ts
// Takram-clouds sun shadow for sun-lit materials (hull, foils, water), without importing takram: the
// near (±6 km) and far (±60 km) beer shadow maps the clouds renderer draws into these targets, their
// frames, and the lookup. Texels: r front depth (km), g mean extinction, b max optical depth, a tail;
// below the clouds the optical depth is b + a. Near is used inside its inner 90 %, blended into far
// over its outer 10 %; far fades out over its outer 10 %.
import { HalfFloatType, Vector3 } from 'three';
import { RenderTarget } from 'three/webgpu';
import { Fn, If, dot, exp, float, min, mix, smoothstep, texture, uniform, vec2 } from 'three/tsl';

export const takramShadowTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });
export const takramFarShadowTarget = new RenderTarget(1, 1, { type: HalfFloatType, depthBuffer: false });

const mapFrame = (halfExtent: number) => ({
    centre: uniform(new Vector3()),
    right: uniform(new Vector3(1, 0, 0)),
    up: uniform(new Vector3(0, 0, -1)),
    halfExtent: uniform(halfExtent),
});
export type MapFrame = ReturnType<typeof mapFrame>;

export const takramShadow = {
    /** 1 while the takram clouds draw with the sun up (set by the clouds renderer). */
    enabled: uniform(0),
    near: mapFrame(6000),
    far: mapFrame(60000),
};

const nearMap = texture(takramShadowTarget.texture);
const farMap = texture(takramFarShadowTarget.texture);

/* eslint-disable @typescript-eslint/no-explicit-any */
const mapUv = (p: any, f: MapFrame): any => {
    const d = p.sub(f.centre);
    return vec2(dot(d, f.right), dot(d, f.up)).div(f.halfExtent.mul(2)).add(0.5);
};
const edge = (st: any): any => min(min(st.x, st.y), min(float(1).sub(st.x), float(1).sub(st.y)));
const opticalDepth = (map: any, st: any): any => {
    const t = map.sample(st).level(float(0));
    return t.b.add(t.a);
};

/** Direct-sun transmittance through the takram clouds above world position p (1 off the maps). */
export const takramCloudShadow = Fn(([p]: [any]) => {
    const s = takramShadow;
    const stN = mapUv(p, s.near).toVar();
    const stF = mapUv(p, s.far).toVar();
    const eN = edge(stN).toVar();
    const eF = edge(stF).toVar();
    const od = float(0).toVar();
    If(eN.greaterThan(0.1), () => {
        od.assign(opticalDepth(nearMap, stN));
    }).ElseIf(eF.greaterThan(0), () => {
        const far = opticalDepth(farMap, stF).mul(smoothstep(float(0), float(0.1), eF)).toVar();
        If(eN.greaterThan(0), () => {
            od.assign(mix(far, opticalDepth(nearMap, stN), eN.div(0.1)));
        }).Else(() => {
            od.assign(far);
        });
    });
    return exp(od.negate());
});
```

In `shadowPass.ts` replace the returned lookup of `createShadowSampler` (keep `cascadeUv`, `read`, `readPcf`; drop `inside`) with:

```ts
    const edge = (st: N): N => min(min(st.x, st.y), min(float(1).sub(st.x), float(1).sub(st.y)));
    return (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N): N => {
        const od = float(0).toVar();
        const toTop = raySphere(position, ctx.sunDirectionECEF, bottomRadius.add(u.shadowTopHeight)).far.toVar();
        If(toTop.greaterThan(0), () => {
            const world = ecefToWorld.mul(vec4(position.sub(ctx.altitudeCorrectionECEF), 1)).xyz.toVar();
            const stN = cascadeUv(world, near.c).toVar();
            const stF = cascadeUv(world, far.c).toVar();
            const eN = edge(stN).toVar();
            const eF = edge(stF).toVar();
            // Near inside its inner 90 %, blended into far over its outer 10 %; far fades at its edge.
            If(eN.greaterThan(0.1), () => {
                od.assign(readPcf(near.map, stN, toTop, distanceOffset, radius, phi));
            }).ElseIf(eF.greaterThan(0), () => {
                const f = readPcf(far.map, stF, toTop, distanceOffset, radius, phi).mul(smoothstep(float(0), float(0.1), eF)).toVar();
                If(eN.greaterThan(0), () => {
                    od.assign(mix(f, readPcf(near.map, stN, toTop, distanceOffset, radius, phi), eN.div(0.1)));
                }).Else(() => {
                    od.assign(f);
                });
            });
        });
        return od;
    };
```

(add `mix`, `smoothstep` to its `three/tsl` import). In `media.ts` `cloudsUniforms` add:

```ts
    // Haze (takram defaults).
    hazeDensityScale: uniform(3e-5),
    hazeExponent: uniform(1e-3),
    hazeScatteringCoefficient: uniform(0.9),
    hazeAbsorptionCoefficient: uniform(0.5),
```

Create `.gitattributes` with the line `static/takram-clouds/*.bin binary`.

- [ ] **Step 4: Run** `npx vitest run` then `npm run check` — Expected: tests pass (the renderer still references `takramShadow.centre` → fix in Task 4; if check fails only there, proceed — Task 4 rewrites the renderer; record a ruling if the order matters).
- [ ] **Step 5: Commit** `clouds completion: near + far shadow maps for materials, blended/faded cascades in the clouds, haze uniforms, .gitattributes`.

### Task 3: The reusable march, light shafts, 3-output pass, 2-output resolve, takram-side composite

**Files:** Create `src/lib/sim/atmosphere/clouds/march.ts`, `src/lib/sim/atmosphere/clouds/composite.ts`; Rewrite `cloudsPass.ts`, `resolvePass.ts`.

**Interfaces — Produces:** `createCloudMarch(ctx, media, shadow, q) → (ray: { rayDirection, cameraPosition, jitter, pcfPhi }) → { color, frontDepth, shadowLength }`; `createCloudsMaterial(ctx, march, pu)` (MRT: colour, depth/velocity, aux); `createResolveMaterial(pu, low: RenderTarget, history: RenderTarget)` (MRT: colour, aux); `createComposite(ctx, pu, history) → (color, sceneDepth: Texture) → node`; `shadowLengthNode(ctx, history)`.

- [ ] **Step 1: Implement `march.ts`** — move the body of today's `createCloudsMaterial.main` (irradiance precompute, `sunSky`, `marchOpticalDepth`, ray segment, primary loop, AP) into:

```ts file=src/lib/sim/atmosphere/clouds/march.ts
// takram clouds.frag's march in TSL, as a function emitting nodes inline (call inside a Fn): the
// primary march with secondary marches to the sun / ground, beer-shadow-map self-shadowing, takram's
// light shafts (shadow length; when the quality asks) and the aerial perspective to the clouds'
// front. Used by the quarter-res screen pass and by the environment cube.
/* eslint-disable @typescript-eslint/no-explicit-any */
import {
    Break, Continue, If, Loop, abs, any, dot, exp, float, length, log2, max, min, mix, normalize, select, vec2, vec3, vec4,
} from 'three/tsl';
import { getIndirectLuminanceToPoint, getSplitIlluminance, getSplitScalarIlluminance } from '@takram/three-atmosphere/webgpu';
import type { CloudsQuality } from './quality';
import { cloudsUniforms, insideLayerIntervals, type Media } from './media';
import { cubeSphereUv, rayIntersectsGround, raySphere, remapClamped } from './geometry';
import { multipleScattering, octavePhases } from './scattering';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;
const MAX_SHADOW_FILTER_RADIUS = 6;

export type ShadowSampler = (position: N, distanceOffset: N, radius: N, phi: N, bottomRadius: N) => N;
export interface CloudRay { rayDirection: N; cameraPosition: N; jitter: N; pcfPhi: N }
export interface CloudMarchResult { color: N; frontDepth: N; shadowLength: N }

export function createCloudMarch(ctx: N, media: Media, shadow: ShadowSampler, q: CloudsQuality) {
    const u = cloudsUniforms;
    return ({ rayDirection, cameraPosition, jitter, pcfPhi }: CloudRay): CloudMarchResult => {
        const P = ctx.parametersNode;
        const worldToUnit = P.worldToUnit;
        const bottomRadius = P.bottomRadius.div(worldToUnit).toVar();
        const sunDirection = ctx.sunDirectionECEF;
        const cameraHeight = ctx.cameraHeight;
        const cosTheta = dot(sunDirection, rayDirection).toVar();
        const phases = octavePhases(cosTheta, q.multiScatteringOctaves);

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
        // Ground irradiance under a sample: per point on High (takram ACCURATE_SUN_SKY_LIGHT).
        const groundLight = (position: N, normal: N, height: N): { sun: N; sky: N } => {
            if (q.accurateSunSkyLight) {
                const l = getSplitIlluminance(position.sub(normal.mul(height)).mul(worldToUnit), normal, sunDirection).toConst();
                return { sun: l.get('direct'), sky: l.get('indirect') };
            }
            return { sun: groundSun, sky: groundSky };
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
        const frontDepth: N = float(-1).toVar();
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
                            const g = groundLight(position, surfaceNormal, height);
                            const groundIrradiance = g.sky.add(g.sun.mul(float(1).sub(u.coverage)));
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

        // Light shafts (takram getShadowRayNearFar + marchShadowLength), before the aerial perspective.
        const shadowLength = float(0).toVar();
        if (q.lightShafts) {
            If(u.shadowTopHeight.greaterThan(0), () => {
                const sTop = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.shadowTopHeight));
                const sGround = raySphere(cameraPosition, rayDirection, bottomRadius);
                const shNear = select(cameraHeight.lessThan(u.shadowTopHeight), float(0), sTop.near).toVar();
                const shFar = min(select(ground, sGround.near, sTop.far), q.maxShadowLengthRayDistance).toVar();
                If(frontDepth.greaterThanEqual(0), () => {
                    shFar.assign(mix(shFar, min(frontDepth, shFar), color.a));   // clamp at the clouds, by alpha
                });
                If(shNear.greaterThanEqual(0).and(shFar.greaterThan(shNear)), () => {
                    const origin = rayDirection.mul(shNear).add(cameraPosition).toVar();
                    const maxDistance = shFar.sub(shNear).toVar();
                    const step = float(q.minShadowLengthStepSize).toVar();
                    const distance = step.mul(jitter).toVar();
                    Loop(q.maxShadowLengthIterationCount, () => {
                        If(distance.greaterThan(maxDistance), () => {
                            Break();
                        });
                        const od = shadow(rayDirection.mul(distance).add(origin), float(0), float(0), pcfPhi, bottomRadius);
                        shadowLength.addAssign(float(1).sub(exp(od.negate())).mul(step));
                        step.mulAssign(q.perspectiveStepScale);
                        distance.addAssign(step);
                    });
                });
            });
        }

        If(frontDepth.greaterThanEqual(0), () => {
            const frontPosition = rayDirection.mul(frontDepth).add(cameraPosition).toVar();
            const ap = getIndirectLuminanceToPoint(
                cameraPosition.mul(worldToUnit), frontPosition.mul(worldToUnit), vec2(shadowLength.mul(worldToUnit), 0), sunDirection,
            ).toConst();
            // takram's ray-marched radiance-to-point returns invalid values for some fronts (a
            // weighted depth between a near cumulus edge and far cirrus drew black outlines):
            // keep finite, transmittance in [0, 1], inscatter ≥ 0 (finite: |x| < 1e20, false for NaN).
            const finite = (x: N, fallback: number): N => select((abs(x) as N).lessThan(vec3(1e20)), x, vec3(fallback));
            const apT = finite(ap.get('transmittance'), 1).clamp(0, 1);
            const apL = max(finite(ap.get('luminance'), 0), vec3(0));
            color.assign(vec4(color.rgb.mul(apT).add(apL.mul(color.a)), color.a));
        });
        return { color, frontDepth, shadowLength };
    };
}

export type CloudMarch = ReturnType<typeof createCloudMarch>;
```

- [ ] **Step 2: Rewrite `cloudsPass.ts`** — keep `PassUniforms` / `createPassUniforms` / `clipToUv`; replace `createCloudsMaterial` with:

```ts
export function createCloudsMaterial(ctx: N, march: CloudMarch, pu: PassUniforms): NodeMaterial {
    const colorOut = property('vec4');
    const depthVelocityOut = property('vec4');
    const auxOut = property('vec4');
    const main = Fn(() => {
        // Ray through the full-res pixel this texel stands for this frame.
        const texel: N = screenCoordinate.xy.floor();
        const uvFull: N = texel.mul(4).add(pu.jitter.mul(4)).div(pu.fullResolution).toVar();
        const clip: N = pu.inverseProjection.mul(vec4(uvFull.x.mul(2).sub(1), uvFull.y.mul(-2).add(1), 0.5, 1));
        const worldDir: N = normalize(pu.cameraWorld.mul(vec4(clip.xyz.div(clip.w), 0)).xyz).toVar();
        const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(worldDir, 0)).xyz).toVar();
        const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
        const jitter = fract(interleavedGradientNoise(texel.add(0.5)).add(pu.frame.mul(0.618034))).toVar();
        const pcfPhi = interleavedGradientNoise(texel.add(pu.jitter.mul(37))).mul(Math.PI * 2).toVar();
        const r = march({ rayDirection, cameraPosition, jitter, pcfPhi });

        const depthVelocity = vec4(0).toVar();
        If(r.frontDepth.greaterThanEqual(0), () => {
            const frontPosition = rayDirection.mul(r.frontDepth).add(cameraPosition);
            const frontWorld: N = pu.ecefToWorld.mul(vec4(frontPosition.sub(ctx.altitudeCorrectionECEF), 1)).xyz;
            depthVelocity.assign(vec4(r.frontDepth.div(1000), uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(frontWorld, 1)))), 0));
        }).Else(() => {
            // No clouds: reproject the direction (at infinity).
            depthVelocity.assign(vec4(1e4, uvFull.sub(clipToUv(pu.prevViewProjection.mul(vec4(worldDir, 0)))), 0));
        });
        colorOut.assign(r.color);
        depthVelocityOut.assign(depthVelocity);
        auxOut.assign(vec4(r.shadowLength.div(1000), 0, 0, 1));   // km: fits half float
        return r.color;
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.outputNode = outputStruct(colorOut, depthVelocityOut, auxOut);
    material.name = 'TakramClouds';
    return material;
}
```

with imports trimmed to `{ Fn, If, fract, interleavedGradientNoise, normalize, outputStruct, property, screenCoordinate, uniform, vec2, vec4 }` from `three/tsl`, `type CloudMarch` from `./march`, and the header comment updated ("…the march lives in march.ts; outputs colour, (front depth km, velocity), (shadow length km)").

- [ ] **Step 3: Rewrite `resolvePass.ts`** — signature `createResolveMaterial(pu, low: RenderTarget, history: RenderTarget)`; the colour logic stays; add the aux output:

```ts
export function createResolveMaterial(pu: PassUniforms, low: RenderTarget, history: RenderTarget): NodeMaterial {
    const colorTex = texture(low.textures[0]);
    const dvTex = texture(low.textures[1]);
    const auxTex = texture(low.textures[2]);
    const colorOut = property('vec4');
    const auxOut = property('vec4');
    const main = Fn(() => {
        const p: N = screenCoordinate.xy.floor().toVar();
        const lowMax: N = ivec2(pu.lowResolution).sub(1);
        const low: N = ivec2(p.div(4).floor()).toVar();
        const at = (tex: N, dx: number, dy: number): N => tex.load(clamp(low.add(ivec2(dx, dy)), ivec2(0, 0) as N, lowMax));
        const current = at(colorTex, 0, 0).toVar();
        const out = current.toVar();
        const shadowLength = at(auxTex, 0, 0).x.toVar();
        const frontDepth = at(dvTex, 0, 0).x;   // km, nearest texel
        const sub = p.sub(p.div(4).floor().mul(4));
        If(sub.x.equal(pu.currentSub.x).and(sub.y.equal(pu.currentSub.y)).not(), () => {
            const best = vec4(1e7, 0, 0, 0).toVar();
            for (const [x, y] of NEIGHBORS) {
                const n = at(dvTex, x, y).toVar();
                If(n.x.lessThan(best.x), () => {
                    best.assign(n);
                });
            }
            const uvP: N = p.add(0.5).div(pu.fullResolution).toVar();
            const prevUv = uvP.sub(best.yz).toVar();
            // Low-res UV of this pixel (low texel k covers full-res pixels 4k … 4k + 3).
            const lowUv: N = uvP.mul(pu.fullResolution).div(pu.lowResolution.mul(4)).toVar();
            const lowTexel: N = vec2(1).div(pu.lowResolution);
            // No history yet (after a reset) or rejected: start from the upsampled new frame.
            out.assign(texture(low.textures[0], lowUv).level(float(0)));
            shadowLength.assign(texture(low.textures[2], lowUv).level(float(0)).x);
            If(pu.historyValid.greaterThan(0.5).and(prevUv.x.greaterThanEqual(0)).and(prevUv.x.lessThanEqual(1)).and(prevUv.y.greaterThanEqual(0)).and(prevUv.y.lessThanEqual(1)), () => {
                // Variance clipping (Salvi 2016) over the new texels around the pixel, bilinear.
                const m1 = vec4(0).toVar();
                const m2 = vec4(0).toVar();
                const s1 = float(0).toVar();
                const s2 = float(0).toVar();
                for (const [x, y] of [[0, 0], ...CROSS]) {
                    const at2 = lowUv.add(vec2(x, y).mul(lowTexel));
                    const n = texture(low.textures[0], at2).level(float(0));
                    const s = texture(low.textures[2], at2).level(float(0)).x;
                    m1.addAssign(n);
                    m2.addAssign(n.mul(n));
                    s1.addAssign(s);
                    s2.addAssign(s.mul(s));
                }
                const mean = m1.div(5);
                const sigma = max(m2.div(5).sub(mean.mul(mean)), vec4(0)).sqrt().mul(VARIANCE_GAMMA);
                const minColor = mean.sub(sigma);
                const maxColor = mean.add(sigma);
                out.assign(clipAABB(clamp(mean, minColor, maxColor), texture(history.textures[0], prevUv).level(float(0)), minColor, maxColor));
                const sMean = s1.div(5);
                const sSigma = max(s2.div(5).sub(sMean.mul(sMean)), float(0)).sqrt().mul(VARIANCE_GAMMA);
                shadowLength.assign(clamp(texture(history.textures[1], prevUv).level(float(0)).x, sMean.sub(sSigma), sMean.add(sSigma)));
            });
        });
        colorOut.assign(max(out, vec4(float(0))));
        auxOut.assign(vec4(max(shadowLength, float(0)), frontDepth, 0, 1));
        return colorOut;
    });
    const material = new NodeMaterial();
    material.colorNode = main();
    material.outputNode = outputStruct(colorOut, auxOut);
    material.name = 'TakramCloudsResolve';
    return material;
}
```

(imports: add `outputStruct`, `property`; `type RenderTarget` from `three/webgpu` instead of `Texture`; header comment: "…also resolves the shadow length (history aux .x) and passes the nearest front depth (.y), both km").

- [ ] **Step 4: Implement `composite.ts`**

```ts file=src/lib/sim/atmosphere/clouds/composite.ts
// The clouds over the scene, built on the takram side: clouds over sky pixels (takram cloudsEffect:
// colour · (1 − a) + clouds), then takram's analytic haze (clouds.frag approximateHaze) over every
// pixel — to the scene distance from this frame's depth, or over the sky to the cloud top /
// the clouds' resolved front — and the resolved shadow length as the aerial perspective's input.
/* eslint-disable @typescript-eslint/no-explicit-any */
import type { Texture } from 'three';
import type { RenderTarget } from 'three/webgpu';
import { Fn, If, dot, exp, float, getViewPosition, length, max, min, mix, normalize, saturate, screenUV, select, texture, vec2, vec3, vec4 } from 'three/tsl';
import { getSplitScalarIlluminance } from '@takram/three-atmosphere/webgpu';
import { cloudsUniforms } from './media';
import { rayIntersectsGround, raySphere, remapClamped } from './geometry';
import { phaseFunction } from './scattering';
import type { PassUniforms } from './cloudsPass';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;

/** (shadow length, 0) in the atmosphere's units: shadowed segment starting at the camera. */
export function shadowLengthNode(ctx: N, history: RenderTarget): N {
    return vec2(texture(history.textures[1], screenUV).x.mul(1000).mul(ctx.parametersNode.worldToUnit), 0);
}

export function createComposite(ctx: N, pu: PassUniforms, history: RenderTarget) {
    const u = cloudsUniforms;
    return (color: N, sceneDepth: Texture): N => Fn(() => {
        const P = ctx.parametersNode;
        const worldToUnit = P.worldToUnit;
        const bottomRadius = P.bottomRadius.div(worldToUnit).toVar();
        const sunDirection = ctx.sunDirectionECEF;
        const uv = screenUV;
        const clouds = texture(history.textures[0], uv);
        const aux = texture(history.textures[1], uv);
        const depth = texture(sceneDepth, uv).r.toVar();
        const sky = depth.greaterThanEqual(1).toVar();
        const c = color.toVar();
        const col = vec3(c.rgb).toVar();
        If(sky, () => {
            col.assign(c.rgb.mul(clouds.a.oneMinus()).add(clouds.rgb));
        });

        // Haze.
        const clip: N = pu.inverseProjection.mul(vec4(uv.x.mul(2).sub(1), uv.y.mul(-2).add(1), 0.5, 1));
        const worldDir: N = normalize(pu.cameraWorld.mul(vec4(clip.xyz.div(clip.w), 0)).xyz);
        const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(worldDir, 0)).xyz).toVar();
        const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
        const far = float(0).toVar();
        If(sky, () => {
            const ground = rayIntersectsGround(cameraPosition, rayDirection, bottomRadius);
            const top = raySphere(cameraPosition, rayDirection, bottomRadius.add(u.maxHeight)).far;
            const toGround = raySphere(cameraPosition, rayDirection, bottomRadius).near;
            far.assign(select(ground, toGround, top));
            far.assign(mix(far, min(aux.y.mul(1000), far), clouds.a));   // clamp at the clouds' front
        }).Else(() => {
            far.assign(length(getViewPosition(uv, depth, pu.inverseProjection)));
        });
        const l = getSplitScalarIlluminance(cameraPosition.mul(worldToUnit), sunDirection).toConst();
        const cameraHeight = ctx.cameraHeight;
        const modulation = remapClamped(u.coverage, float(0.2), float(0.4));
        const density = modulation.mul(u.hazeDensityScale).mul(exp(cameraHeight.mul(u.hazeExponent).negate()));
        // Blend the normal at the origin and at the horizon by their angle (takram).
        const nOrigin = normalize(cameraPosition);
        const nHorizon = cameraPosition.sub(rayDirection.mul(dot(cameraPosition, rayDirection))).div(bottomRadius);
        const normal = mix(nOrigin, nHorizon, remapClamped(dot(nOrigin, nHorizon), float(0.9), float(1)));
        const angle = max(dot(normal, rayDirection), 1e-5);
        const exponent = angle.mul(u.hazeExponent);
        const linearTerm = density.div(u.hazeExponent).div(angle);
        const expTerm = float(1).sub(exp(max(far, 0).mul(exponent).negate()));
        const shadowExpTerm = float(1).sub(exp(min(max(far, 0), aux.x.mul(1000)).mul(exponent).negate()));
        const opacity = saturate(float(1).sub(exp(expTerm.mul(linearTerm).negate())));
        const shadowOpacity = saturate(float(1).sub(exp(max(expTerm.sub(shadowExpTerm).mul(linearTerm), 0).negate())));
        const inscatter = l.get('direct').mul(phaseFunction(dot(sunDirection, rayDirection))).mul(shadowOpacity)
            .add(l.get('indirect').mul(RECIPROCAL_PI4).mul(u.skyLightScale).mul(opacity))
            .mul(u.hazeScatteringCoefficient.div(u.hazeAbsorptionCoefficient.add(u.hazeScatteringCoefficient)));
        col.assign(mix(col, inscatter, opacity));
        return vec4(col, c.a);
    })();
}
```

- [ ] **Step 5: Type-check** `npm run check` — expected: only errors from `cloudsRenderer.ts` (rewritten in Task 4) plus the 7 pre-existing; fix type-only issues in the new files (`N` annotations).
- [ ] **Step 6: Commit** `clouds completion: reusable march with light shafts and accurate ground bounce, 3-output pass, 2-output resolve, takram-side composite with haze`.

### Task 4: Environment cube, renderer rewrite (singleton-friendly), runtime, integration

**Files:** Create `src/lib/sim/atmosphere/clouds/environment.ts`; Rewrite `cloudsRenderer.ts`; Modify `runtime.ts`, `AtmosphereSky.svelte`, `RenderPipeline.svelte`; Delete `src/lib/sim/atmosphere/cloudsOutput.ts`; Test `cloudsRenderer.test.ts` (deactivate).

**Interfaces — Produces:** `CloudsRenderer`: `setSettings`, `update`, `deactivate()`, `dispose()`, `environmentNode`, `composite(color, depth)`, `shadowLength()`; runtime: `createClouds(base)` (session singleton, retried after failure), `cloudsComposite(color, depth) | null`, `cloudsShadowLength() | null`, `dropClouds()`, `aerialPerspective(color, depth, shadowLength?)`.

- [ ] **Step 1: Failing test** — in `cloudsRenderer.test.ts` add:

```ts
    it('deactivates without disposing (kept for the next Atmosphere mount)', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture() });
        r.setSettings({ preset: 'cumulus', coverage: 0.3, quality: 'low', windDirWorld: [1, 0, 0], windSpeed: 15 });
        r.deactivate();
        expect(r.active).toBe(false);
        r.setSettings({ preset: 'cumulus', coverage: 0.3, quality: 'low', windDirWorld: [1, 0, 0], windSpeed: 15 });
        expect(r.active).toBe(true);
    });
```

- [ ] **Step 2: Run** `npx vitest run src/lib/sim/atmosphere/clouds/cloudsRenderer.test.ts` — Expected: FAIL (`deactivate` / `active` missing, or constructor).

- [ ] **Step 3: Implement `environment.ts`**

```ts file=src/lib/sim/atmosphere/clouds/environment.ts
// The clouds in the environment (ambient light and reflections): takram's SkyEnvironmentNode,
// with the clouds. Each cube texel shows takram's sky (sun, moon, stars off) behind a low-quality
// march of the same clouds along its direction; three's PMREM filters it. Re-rendered by the clouds
// renderer on its schedule; the clouds term is off while the preset is clear.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { CubeCamera, HalfFloatType, Mesh, RGBAFormat, WebGLCubeRenderTarget as CubeRenderTarget } from 'three';
import { NodeMaterial, type WebGPURenderer } from 'three/webgpu';
import {
    Fn, If, cameraProjectionMatrixInverse, cameraWorldMatrix, float, interleavedGradientNoise, normalize, pmremTexture,
    positionGeometry, screenCoordinate, uniform, vec3, vec4,
} from 'three/tsl';
import { QuadGeometry } from '@takram/three-geospatial';
import { sky } from '@takram/three-atmosphere/webgpu';
import type { CloudMarch } from './march';

type N = any;

export class CloudsEnvironment {
    /** 1: clouds in the environment; 0: sky only (preset clear). */
    readonly clouds = uniform(0);
    readonly node: N;
    private readonly target: CubeRenderTarget;
    private readonly cubeCamera: CubeCamera;
    private readonly material = new NodeMaterial();
    private readonly mesh: Mesh;
    private readonly skyNode: N;

    constructor(ctx: N, march: CloudMarch, size = 64) {
        this.target = new CubeRenderTarget(size, { depthBuffer: false, type: HalfFloatType, format: RGBAFormat });
        this.cubeCamera = new CubeCamera(0.1, 1000, this.target);
        this.mesh = new Mesh(new QuadGeometry(), this.material);
        this.skyNode = sky();
        this.skyNode.showSun = false;
        this.skyNode.showMoon = false;
        this.skyNode.showStars = false;
        this.skyNode.useContextCamera = false;
        this.material.name = 'TakramCloudsEnvironment';
        this.material.vertexNode = vec4(positionGeometry.xy, 0, 1);
        this.material.fragmentNode = Fn(() => {
            const skyColor = vec3(this.skyNode).toVar();
            const out = vec4(skyColor, 1).toVar();
            If(this.clouds.greaterThan(0.5), () => {
                // The cube face camera's ray, like takram's sky node with useContextCamera = false.
                const view: N = cameraProjectionMatrixInverse.mul(vec4(positionGeometry.xy, 1, 1));
                const dirWorld: N = normalize(cameraWorldMatrix.mul(vec4(view.xyz.div(view.w), 0)).xyz);
                const rayDirection: N = normalize(ctx.matrixWorldToECEF.mul(vec4(dirWorld, 0)).xyz).toVar();
                const cameraPosition: N = ctx.cameraPositionECEF.add(ctx.altitudeCorrectionECEF).toVar();
                const r = march({ rayDirection, cameraPosition, jitter: interleavedGradientNoise(screenCoordinate.xy), pcfPhi: float(0) });
                out.assign(vec4(skyColor.mul(r.color.a.oneMinus()).add(r.color.rgb), 1));
            });
            return out;
        })();
        this.node = pmremTexture(this.target.texture);
    }

    update(renderer: WebGPURenderer): void {
        this.cubeCamera.update(renderer as never, this.mesh);
    }

    dispose(): void {
        this.target.dispose();
        this.material.dispose();
        this.mesh.geometry.dispose();
        this.skyNode.dispose?.();
    }
}
```

- [ ] **Step 4: Rewrite `cloudsRenderer.ts`**

```ts file=src/lib/sim/atmosphere/clouds/cloudsRenderer.ts
// Runs the takram clouds each frame, before the render stage: beer shadow maps (near and far, the
// materials read both), the quarter-res march (colour, depth/velocity, shadow length) and the
// temporal resolve into the 2-target history the composite and the aerial perspective read; the
// clouds' environment cube on its schedule. Wind moves the shape and weather textures. Materials are
// built per quality level on first use and cached; the runtime keeps one renderer per session
// (deactivate, not dispose, on a sky switch).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { HalfFloatType, Matrix4, Vector2, Vector3, type Camera, type PerspectiveCamera, type Texture } from 'three';
import { QuadMesh, RenderTarget, RendererUtils, type NodeMaterial, type WebGPURenderer } from 'three/webgpu';
import { texture, texture3D } from 'three/tsl';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';
import { takramFarShadowTarget, takramShadow, takramShadowTarget, type MapFrame } from '$lib/sim/clouds/shadowSample';
import type { CloudTextures } from './assets';
import { cloudsEnabled, layerUniformValues, presetLayers, type CloudsSettings, type LayerUniformValues } from './layers';
import { ENVIRONMENT_QUALITY, cloudsQuality } from './quality';
import { bayerJitter, bayerSubpixel, jitterFrame } from './temporal';
import { cascadeFrame, shadowMode } from './shadowFrame';
import { environmentDue } from './schedule';
import { weatherUvDelta } from './globeUv';
import { cloudsUniforms, createMedia, setLayerUniforms, type CloudTextureNodes } from './media';
import { createCascadeUniforms, createShadowMaterial, createShadowSampler, type CascadeUniforms } from './shadowPass';
import { createCloudsMaterial, createPassUniforms } from './cloudsPass';
import { createResolveMaterial } from './resolvePass';
import { createCloudMarch, type ShadowSampler } from './march';
import { createComposite, shadowLengthNode } from './composite';
import { CloudsEnvironment } from './environment';

const NEAR_EXTENT = 6000;
const FAR_EXTENT = 60000;

interface Materials { clouds: NodeMaterial; resolve: NodeMaterial; shadowNear: NodeMaterial; shadowFar: NodeMaterial }

export class CloudsRenderer {
    private readonly quad = new QuadMesh(undefined as never);
    private readonly low = new RenderTarget(1, 1, { count: 3, type: HalfFloatType, depthBuffer: false });
    private readonly resolve = new RenderTarget(1, 1, { count: 2, type: HalfFloatType, depthBuffer: false });
    private readonly history = new RenderTarget(1, 1, { count: 2, type: HalfFloatType, depthBuffer: false });
    private readonly textures: CloudTextures;
    private readonly nodes: CloudTextureNodes;
    private readonly pass = createPassUniforms();
    private readonly near: CascadeUniforms = createCascadeUniforms();
    private readonly far: CascadeUniforms = createCascadeUniforms();
    private readonly materials = new Map<QualityLevel, Materials>();
    private readonly shadowSamplers = new Map<number, ShadowSampler>();
    private environment: CloudsEnvironment | null = null;
    private settings: CloudsSettings | null = null;
    private layers: LayerUniformValues = layerUniformValues(presetLayers('clear'));
    private frame = 0;
    private fresh = true;
    private envSince = Infinity;
    private envForce = true;
    private readonly envSun = new Vector3();
    private state: any = undefined;
    private readonly size = new Vector2();
    private readonly prevViewProjection = new Matrix4();
    private readonly camWorld = new Vector3();
    private readonly camECEF = new Vector3();
    private readonly windECEF = new Vector3();
    private readonly scratch = new Vector3();
    private readonly compositeFn: ReturnType<typeof createComposite>;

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
        this.low.textures[2].name = 'TakramClouds.shadowLength';
        this.compositeFn = createComposite(ctx, this.pass, this.history);
    }

    /** Whether the clouds draw (settings given, preset not clear, not deactivated). */
    get active(): boolean {
        return this.settings !== null && cloudsEnabled(this.settings.preset);
    }

    setSettings(s: CloudsSettings): void {
        if (this.settings?.preset !== s.preset) {
            this.layers = layerUniformValues(presetLayers(s.preset));
            setLayerUniforms(this.layers);
            this.fresh = true;
            this.envForce = true;
        }
        cloudsUniforms.coverage.value = s.coverage;
        this.settings = s;
    }

    /** Sky switched away: stop drawing, keep textures, targets and materials for the next mount. */
    deactivate(): void {
        this.settings = null;
        takramShadow.enabled.value = 0;
        this.fresh = true;
        this.envForce = true;
    }

    /** The environment (sky + clouds, PMREM) for scene.environmentNode. */
    get environmentNode(): any {
        return this.environmentFor().node;
    }

    /** The clouds (+ haze) over the aerial-perspective colour; sceneDepth: this frame's depth. */
    composite(color: any, sceneDepth: Texture): any {
        return this.compositeFn(color, sceneDepth);
    }

    /** The resolved shadow length for takram's aerial perspective / sky. */
    shadowLength(): any {
        return shadowLengthNode(this.ctx, this.history);
    }

    private samplerFor(pcfSamples: number): ShadowSampler {
        let s = this.shadowSamplers.get(pcfSamples);
        if (!s) {
            s = createShadowSampler(
                this.ctx,
                { map: texture(takramShadowTarget.texture), c: this.near },
                { map: texture(takramFarShadowTarget.texture), c: this.far },
                this.pass.ecefToWorld,
                this.pass.shadowTexel,
                pcfSamples,
            );
            this.shadowSamplers.set(pcfSamples, s);
        }
        return s;
    }

    private environmentFor(): CloudsEnvironment {
        if (!this.environment) {
            const q = ENVIRONMENT_QUALITY;
            const media = createMedia(this.nodes, { shapeDetail: false, turbulence: false, shadowMask: false });
            this.environment = new CloudsEnvironment(this.ctx, createCloudMarch(this.ctx, media, this.samplerFor(q.shadowSampleCount), q));
        }
        return this.environment;
    }

    private materialsFor(level: QualityLevel): Materials {
        let m = this.materials.get(level);
        if (m) return m;
        const q = cloudsQuality(level);
        const shadowMedia = createMedia(this.nodes, { shapeDetail: false, turbulence: false, shadowMask: true });
        const media = createMedia(this.nodes, { shapeDetail: q.shapeDetail, turbulence: q.turbulence, shadowMask: false });
        m = {
            clouds: createCloudsMaterial(this.ctx, createCloudMarch(this.ctx, media, this.samplerFor(q.shadowSampleCount), q), this.pass),
            resolve: createResolveMaterial(this.pass, this.low, this.history),
            shadowNear: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.near, 0),
            shadowFar: createShadowMaterial(this.ctx, shadowMedia, q.shadow, this.far, 1),
        };
        this.materials.set(level, m);
        return m;
    }

    update(renderer: WebGPURenderer, camera: Camera, sunWorld: Vector3, dt: number): void {
        // This stage runs before three's render refreshes the camera (orbit / rig move it in place).
        camera.updateMatrixWorld();
        const s = this.settings;
        if (!s) return;
        const on = cloudsEnabled(s.preset);
        const env = this.environmentFor();
        env.clouds.value = on ? 1 : 0;
        const cam = camera as PerspectiveCamera;
        const q = cloudsQuality(s.quality);

        renderer.getDrawingBufferSize(this.size);
        const w = Math.max(1, this.size.x);
        const h = Math.max(1, this.size.y);
        if (w !== this.resolve.width || h !== this.resolve.height) {
            this.resolve.setSize(w, h);
            this.history.setSize(w, h);
            this.low.setSize(Math.ceil(w / 4), Math.ceil(h / 4));
            this.fresh = true;
        }
        if (takramShadowTarget.width !== q.shadow.mapSize) {
            takramShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);
            takramFarShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);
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
        try {
            if (on) this.renderShadows(renderer, sunWorld, q, this.materialsFor(s.quality));
            else takramShadow.enabled.value = 0;
            this.envSince += dt;
            const sunAngle = this.envSun.lengthSq() > 0 ? this.envSun.angleTo(sunWorld) : Math.PI;
            if (environmentDue(this.envSince, sunAngle, this.envForce)) {
                env.update(renderer);
                this.envSince = 0;
                this.envForce = false;
                this.envSun.copy(sunWorld);
            }
            if (on) this.renderClouds(renderer, cam, this.materialsFor(s.quality), w, h);
        } finally {
            RendererUtils.restoreRendererState(renderer, this.state);
        }
        if (!on) {
            this.fresh = true;
            return;
        }
        this.prevViewProjection.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
        this.frame = jitterFrame(this.frame + 1);
        this.fresh = false;
    }

    private renderShadows(renderer: WebGPURenderer, sunWorld: Vector3, q: ReturnType<typeof cloudsQuality>, m: Materials): void {
        const u = cloudsUniforms;
        const mode = this.layers.shadowTopHeight > 0 ? shadowMode(sunWorld.y) : 'off';
        u.shadowTopHeight.value = mode === 'off' ? 0 : this.layers.shadowTopHeight;
        takramShadow.enabled.value = mode === 'render' ? 1 : 0;
        if (mode !== 'render') return;   // 'hold': keep the last maps (the clouds still use them)
        this.pass.shadowTexel.value = 1 / q.shadow.mapSize;
        const cascades: [CascadeUniforms, RenderTarget, NodeMaterial, number, MapFrame][] = [
            [this.near, takramShadowTarget, m.shadowNear, NEAR_EXTENT, takramShadow.near],
            [this.far, takramFarShadowTarget, m.shadowFar, FAR_EXTENT, takramShadow.far],
        ];
        for (const [c, target, material, extent, shared] of cascades) {
            const f = cascadeFrame(sunWorld, this.camWorld, extent, q.shadow.mapSize, this.layers.shadowTopHeight);
            c.centre.value.copy(f.centre);
            c.right.value.copy(f.right);
            c.up.value.copy(f.up);
            c.halfExtent.value = f.halfExtent;
            c.rayStart.value = f.rayStart;
            c.sunWorld.value.copy(sunWorld).normalize();
            shared.centre.value.copy(f.centre);
            shared.right.value.copy(f.right);
            shared.up.value.copy(f.up);
            shared.halfExtent.value = f.halfExtent;
            renderer.setRenderTarget(target);
            this.quad.material = material;
            this.quad.render(renderer);
        }
    }

    private renderClouds(renderer: WebGPURenderer, cam: PerspectiveCamera, m: Materials, w: number, h: number): void {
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
        p.historyValid.value = this.fresh ? 0 : 1;
        renderer.setRenderTarget(this.low);
        this.quad.material = m.clouds;
        this.quad.render(renderer);
        renderer.setRenderTarget(this.resolve);
        this.quad.material = m.resolve;
        this.quad.render(renderer);
        renderer.copyTextureToTexture(this.resolve.textures[0], this.history.textures[0]);
        renderer.copyTextureToTexture(this.resolve.textures[1], this.history.textures[1]);
    }

    dispose(): void {
        this.deactivate();
        this.low.dispose();
        this.resolve.dispose();
        this.history.dispose();
        for (const m of this.materials.values()) for (const mat of Object.values(m)) mat.dispose();
        this.materials.clear();
        this.environment?.dispose();
        this.quad.dispose?.();
        for (const t of Object.values(this.textures)) t.dispose();
    }
}
```

- [ ] **Step 5: runtime.ts** — `CloudsHandle` gains `deactivate(): void; readonly environmentNode: unknown;`; `AtmosphereRuntime`:

```ts
    aerialPerspective(color: unknown, depth: unknown, shadowLength?: unknown): unknown;
    /** The session's clouds (loaded once; a failed load is retried on the next call). */
    createClouds(assetBase: string): Promise<CloudsHandle>;
    /** Clouds + haze over the aerial-perspective colour, or null without active clouds. */
    cloudsComposite(color: unknown, sceneDepth: Texture): unknown | null;
    /** The resolved light-shaft shadow length, or null without active clouds. */
    cloudsShadowLength(): unknown | null;
    /** A failing clouds frame: dispose the clouds (the next createClouds builds them again). */
    dropClouds(): void;
```

implementation (inside `loadAtmosphere`, before `runtime`):

```ts
        let clouds: Promise<import('./clouds/cloudsRenderer').CloudsRenderer> | null = null;
        let cloudsReady: import('./clouds/cloudsRenderer').CloudsRenderer | null = null;
```

and in the runtime object:

```ts
            aerialPerspective: (color, depth, shadowLength) =>
                w.aerialPerspective(color as never, depth as never, null, (shadowLength ?? null) as never),
            createClouds: (assetBase) => {
                clouds ??= Promise.all([import('./clouds/assets'), import('./clouds/cloudsRenderer')])
                    .then(async ([{ loadCloudTextures }, { CloudsRenderer }]) => new CloudsRenderer(ctx, await loadCloudTextures(assetBase)))
                    .then((r) => (cloudsReady = r))
                    .catch((e) => {
                        clouds = null;
                        throw e;
                    });
                return clouds;
            },
            cloudsComposite: (color, sceneDepth) => (cloudsReady?.active ? cloudsReady.composite(color, sceneDepth) : null),
            cloudsShadowLength: () => (cloudsReady?.active ? cloudsReady.shadowLength() : null),
            dropClouds: () => {
                cloudsReady?.dispose();
                cloudsReady = null;
                clouds = null;
            },
```

(import `type Texture` from three.)

- [ ] **Step 6: AtmosphereSky.svelte** — on load success: `clouds = h; scene.environmentNode = h.environmentNode as never;` (drop the `destroyed → h.dispose()` branch: `if (destroyed) return;`); `dropClouds(e)`: `console.error(...); runtime.dropClouds(); clouds = null; scene.environmentNode = runtime.skyEnvironment() as never; takramCloudsUnavailable.set(true);`; `onDestroy`: replace `clouds?.dispose()` with `clouds?.deactivate()`. Header comment: "…the clouds' environment (sky + clouds) replaces the sky environment once loaded".

- [ ] **Step 7: RenderPipeline.svelte** — drop the `cloudsOutput` import; in `rebuild`:

```ts
        const ap = mode === 'atmosphere' && atmosphere
            ? (atmosphere.aerialPerspective(scenePass.getTextureNode('output'), depth, withClouds ? atmosphere.cloudsShadowLength() : undefined) as { dispose(): void })
            : null;
        const composite = ap && withClouds ? atmosphere!.cloudsComposite(ap, scenePass.getTexture('depth')) : null;
        const color = composite ?? ap ?? scenePass;
```

Delete `src/lib/sim/atmosphere/cloudsOutput.ts`.

- [ ] **Step 8: Checks** — `npx vitest run`, `npm run check`, svelte-autofixer on the two components. Expected: green / 7 pre-existing / no issues.
- [ ] **Step 9: Commit** `clouds completion: environment cube with clouds, renderer rewrite (2-target history, shadow modes, schedule, deactivate), runtime singleton + composite/shadow-length, integration`.

### Task 5: Acceptance

- [ ] **Step 1:** Restart the dev server. Visual: Atmosphere, High, cumulus 0.35 at golden hour looking toward the sun (shafts), noon cumulus 0.6 (environment: hull/sea ambient darker than clear; sea reflects clouds), cumulus 0.3 noon at the horizon (haze), sunset through the horizon (no pop), preset clear (environment clear, no haze).
- [ ] **Step 2:** Switch Atmosphere ↔ Classic ×3 (network tab: textures fetched once; no errors), Low/Medium/High.
- [ ] **Step 3:** Frame time per quality with clouds (tilted view), as before.
- [ ] **Step 4:** README: mention light shafts, haze, clouds in reflections/ambient.
- [ ] **Step 5:** vitest / check / build; commit `clouds completion: acceptance, README`.
