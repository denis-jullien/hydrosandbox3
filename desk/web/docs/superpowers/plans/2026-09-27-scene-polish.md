# Scene Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The boat mirrored in the water, bloom on glints, specular AA and TRAA against shimmer, GTAO on the vessel, a fitted sun shadow — each switchable in the Graphics panel.

**Architecture:** A pure `renderFeatures` module decides what runs (tier defaults, session overrides, device limits); `RenderPipeline.svelte` builds the post chain from it (MRT when TRAA / GTAO run); the water's planar mirror moves out of the terrain into a `WaterReflection` owner that also sees a `VESSEL_LAYER`; `shadowFit.ts` fits the sun's shadow camera to the vessel in both skies.

**Tech Stack:** TypeScript, Svelte 5, three.js 0.186 WebGPU / TSL (`bloom`, `ao` (GTAO), `traa`, `mrt`, `velocity`, `reflector`, `dFdx` / `dFdy`), Vitest.

**Spec:** `docs/superpowers/specs/2026-09-27-scene-polish-design.md`

## Global Constraints

- Branch `beauty`; verify before each commit; never stage `.gitignore`, `.mcp.json`, `.claude/`, `.ignore`.
- Commit trailers: `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01W5KQt9aCyVphk2GhMSKdAb`.
- Svelte autofixer on every changed `.svelte` file; do not run svelte-check while captures run (it reloads the page).
- Tiers (verbatim): reflection Medium + High; bloom all; specular AA all; TRAA High (else FXAA Low / SMAA Medium); GTAO High; shadow fit all.
- Budget: High ≤ +3 ms per frame, Medium ≤ +1.5 ms (reference RTX 5060 Ti); a miss turns the costliest effect off by default on that tier, reported.
- Initial tuning: BLOOM_THRESHOLD 1.0, BLOOM_STRENGTH 0.08, BLOOM_RADIUS 0.35; SAA_K 0.25, SAA_MAX 0.18; shadow half-extent = radius · 1.15, normal bias = 1.5 texels; GTAO resolution 0.5, 16 samples.

## Review Focus

1. **A switch or quality change mid-flight:** the pipeline rebuilds (MRT on / off), the reflection is created / disposed; no validation error, no leaked render targets — Task 1's effective-feature tests + Task 8's GPU sweep over every switch on each tier.
2. **A 16-sampled-texture device:** no reflection whatever the switch says — Task 1 test.
3. **The spray under TRAA:** composited after the TRAA resolve (no ghosting, no jitter) — Task 7's pipeline order + capture.
4. **The water and terrain under GTAO:** masked out (no darkened troughs, no dark terrain halos) — Task 6's mask + capture.
5. **A vessel reload (a new robot description):** the reflection layer and the shadow sphere follow the new meshes — Task 5 (layer set at build) + Task 2 (the sphere recomputed on a new vessel group / geometry).

---

### Task 1: Render features (tiers, switches, device limits) and the Render-tab switches

**Files:** Create `src/lib/sim/stores/renderFeatures.ts`, `src/lib/sim/stores/renderFeatures.test.ts`; Modify `src/lib/sim/components/hud/GraphicsPanel.svelte` (Render tab).

**Produces:** `type RenderFeature = 'reflection' | 'bloom' | 'specularAA' | 'traa' | 'ao'`; `featureDefaults(q): Record<RenderFeature, boolean>`; `renderFeatureOverrides` (writable `Partial<Record<RenderFeature, boolean>>`, session) with `setFeature(f, on | null)`; `effectiveFeatures(q, overrides, device: { mirror: boolean }): Record<RenderFeature, boolean>`; `renderFeatures` (derived store over `renderQuality`, the overrides and `deviceSampledTextures` via `canMirrorTerrain`).

- [ ] Step 1: tests — defaults per tier (the spec table); an override wins; `reflection` false without `mirror` even when overridden on; `traa` override on Medium allowed.
- [ ] Step 2: run → FAIL (module missing).
- [ ] Step 3: implement:

```ts
export type RenderFeature = 'reflection' | 'bloom' | 'specularAA' | 'traa' | 'ao';
export const RENDER_FEATURES: RenderFeature[] = ['reflection', 'bloom', 'specularAA', 'traa', 'ao'];
const TIERS: Record<QualityLevel, Record<RenderFeature, boolean>> = {
    low: { reflection: false, bloom: true, specularAA: true, traa: false, ao: false },
    medium: { reflection: true, bloom: true, specularAA: true, traa: false, ao: false },
    high: { reflection: true, bloom: true, specularAA: true, traa: true, ao: true },
};
export const featureDefaults = (q: QualityLevel) => ({ ...TIERS[q] });
export function effectiveFeatures(q, overrides, device) {
    const f = { ...TIERS[q], ...overrides };
    if (!device.mirror) f.reflection = false;
    return f;
}
```

  plus the overrides store (`setFeature(f, on)`; `null` clears) and the derived `renderFeatures`.
- [ ] Step 4: run → PASS. Step 5: the Render tab lists the five switches (chip per feature, lit when effective; clicking sets the override to the opposite of the effective value; a "defaults" chip clears the overrides; the reflection chip disabled without `mirror`). Autofixer; commit.

### Task 2: The shadow fit

**Files:** Create `src/lib/sim/shadowFit.ts`, `shadowFit.test.ts`; Modify `AtmosphereSky.svelte`, `ClassicSky.svelte`.

**Produces:** `fitShadow(center: Vector3, radius: number, sunDir: Vector3, mapSize: number, out?): { half: number; target: Vector3; normalBias: number }` — half = radius · 1.15; texel = 2·half / mapSize; the target = center snapped in the light's (right, up) basis to the texel grid (the along-light component kept); normalBias = 1.5 · texel. `vesselSphere(group): Sphere | null` (Box3.setFromObject over meshes → sphere; recomputed when the group's mesh count changes).

- [ ] Step 1: tests — the box holds the sphere (half ≥ radius); half ∝ radius; moving the center by 0.3 texel along the light's right axis leaves the snapped target unchanged, by 1.2 texels moves it exactly one texel; |snapped − center| ≤ texel·√2/2 in the light plane; normalBias ∝ texel.
- [ ] Step 2: FAIL. Step 3: implement (light basis: forward = −sunDir, right = normalize(up × forward) with up = (0,1,0) unless near-parallel, up' = forward × right). Step 4: PASS.
- [ ] Step 5: wire: each frame (both skies) `const s = vesselSphere(target)`; if s: `fitShadow(s.center, s.radius, sunWorld, mapSize)` → `lightTarget.position.copy(fit.target)`, the light at target + sunDir·100 (as now), `shadow.camera.left/right/top/bottom = ∓half`, `updateProjectionMatrix()` when half changes, `shadow.normalBias = fit.normalBias`; without a vessel the old ±30 m box. GPU check: the boat's shadows sharper (capture), no shadow acne, no clipping of the boat's shadow on the water at low sun (golden preset). Commit.

### Task 3: Specular anti-aliasing on the water

**Files:** Create `src/lib/sim/effects/specularAA.ts`, `.test.ts`; Modify `Water.svelte` (roughnessNode), `renderFeatures` hook uniform in `waterHooks.ts` (`specularAA: uniform(1)`).

**Produces:** `SAA_K = 0.25`, `SAA_MAX = 0.18`, `specularAARoughness(r, dx2, dy2) = sqrt(min(1, r² + min(SAA_K·(dx2 + dy2), SAA_MAX)))`.

- [ ] Step 1: tests — flat normal (0, 0) → r unchanged; large derivatives → capped at √(r² + SAA_MAX); monotone in dx2 + dy2. Step 2: FAIL. Step 3: implement + the TSL mirror in the water fragment: `const n = <the world normal used by normalNode>; const d2 = dot(dFdx(n), dFdx(n)).add(dot(dFdy(n), dFdy(n)))`; `roughness = sqrt(min(1, r·r + min(SAA_K·d2, SAA_MAX)·specularAA))` where `r` is today's roughness node. Step 4: PASS. Step 5: GPU capture at a distance (sparkle reduced), autofixer, commit.

### Task 4: Bloom

**Files:** Create `src/lib/sim/effects/bloomParams.ts`, `.test.ts`; Modify `RenderPipeline.svelte`.

**Produces:** `BLOOM_THRESHOLD`, `BLOOM_STRENGTH`, `BLOOM_RADIUS`, `bloomThreshold(exposure) = BLOOM_THRESHOLD / max(exposure, 1e-6)`.

- [ ] Step 1: test the mapping (exposure 2 → half the threshold; 0 guarded). Step 2: FAIL. Step 3: implement; in `rebuild`, after the fluid composite: `if (features.bloom) { const b = bloom(color, BLOOM_STRENGTH, BLOOM_RADIUS, bloomThreshold(1)); bloomNode = b; color = color.add(b); owned.push(b) }`; each frame `bloomNode.threshold.value = bloomThreshold(gpu.toneMappingExposure)`; the rebuild key gains the features. Step 4: PASS. Step 5: GPU capture (glints glow, the sky does not), tune strength if needed (ruling), commit.

### Task 5: The boat's reflection

**Files:** Move `src/lib/sim/terrain/reflection.ts` → `src/lib/sim/effects/waterReflection.ts` (+ `VESSEL_LAYER = 6`, `createWaterReflection`, `lightMirrorLayers`, the virtual camera on both layers); Modify `terrain/active.ts` (store → `waterReflection` in `effects/waterReflection.ts`'s sibling `effects/reflectionState.ts`), `terrainLayer.ts` (import path), `description.ts` (meshes enable `VESSEL_LAYER`), `Terrain.svelte` (no reflector), `AtmosphereSky.svelte` (the owner: create when `renderFeatures.reflection`, track the camera, dispose), `Water.svelte` (subscribe to `waterReflection`); Test `src/lib/vessel/description.test.ts` (layer), `src/lib/sim/effects/waterReflection.test.ts` (the virtual camera's layers).

- [ ] Step 1: tests — a built description's meshes have `layers.isEnabled(VESSEL_LAYER)`; `mirrorLayers()` mask = TERRAIN | VESSEL. Step 2: FAIL. Step 3: implement. Step 4: PASS (the full suite). Step 5: GPU: the boat mirrored (low view capture), the terrain still mirrored with terrain on, no errors; Medium and High; Low without. Commit.

### Task 6: MRT and GTAO on the vessel

**Files:** Modify `RenderPipeline.svelte` (MRT `{ output, aoMask }` when `ao`; `ao(depth, null, cam)` with resolutionScale 0.5; `color = color × mix(1, ao.r, aoMask)` before the aerial perspective), `Water.svelte` and `terrain/material.ts` (`material.mrtNode = mrt({ aoMask: float(0) })`); Create `src/lib/sim/effects/aoParams.ts` (radius, samples, scale) + test of the mask mix helper `aoApply(color, ao, mask)` mirror (pure CPU: 1 → full, 0 → none).

- [ ] Steps: test the helper (FAIL → PASS); wire; GPU: creases under the canopy and between the hulls darker, the water and terrain unchanged (A/B captures), no errors; commit.

### Task 7: TRAA on High

**Files:** Modify `RenderPipeline.svelte`: MRT gains `velocity` when `traa`; `color = traa(color, depth, velocity, cam)` after the clouds, before the fluid composite; the AA node skipped (TRAA output goes to tone mapping directly); Test: a pure `pipelineOrder(features)` helper in `src/lib/sim/effects/pipelineOrder.ts` returning the stage list — tested for the order (ao before aerial, traa before fluid, bloom after fluid, AA only without TRAA).

- [ ] Steps: test (FAIL → PASS); wire using the helper's order; GPU: the water's distant sparkle and the rails' crawl calmer (a short capture pair), the spray not ghosted, no errors; if TRAA smears the moving water badly, default it off on High (ruling) and keep the switch. Commit.

### Task 8: Performance gate, the sweep, captures, README

- [ ] Frame-time A/B on High and Medium (all features default vs all off): within budget, else rule per the constraint.
- [ ] GPU sweep: each switch toggled on each tier, quality switched with features on: no validation errors (Review Focus 1).
- [ ] Captures for the user: per effect before / after (low grazing + three-quarter), and all-on vs all-off.
- [ ] README: a sentence on the polish (the boat's reflection, bloom, TRAA / specular AA, GTAO, the fitted shadow; switches in the Graphics panel).
- [ ] Full suite, svelte-check (only the pre-existing errors), commit.
