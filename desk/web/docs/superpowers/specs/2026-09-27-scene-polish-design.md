# Scene Polish: the Boat's Reflection, Bloom, Anti-Shimmer, Ambient Occlusion, the Shadow Fit — Design

Date: 2026-09-27 · Branch: `beauty` · Status: proposed while the user is away (user: "do scene polish
while i'm away", after the survey of SSAO / SSR / volumetric lighting / bloom; the design and plan
self-approved per that instruction — every call is a ledgered ruling for the user's review).

## Purpose

The viewer's frame is physically lit (takram atmosphere, aerial perspective, cloud light shafts,
AgX / ACES, auto exposure), but a few cues a photo carries are missing: the boat is not mirrored in
the water (r1: the mast's reflection), the sun's glints clip to flat white, distant ripples and thin
struts shimmer (more so with the 2 cm strut band), the boat's creases lack contact darkening, and its
self-shadows are soft (a 60 m shadow box for a 10 m boat). Each fix below is a known technique three
r186 ships; each gets a Graphics-panel switch so the user can compare.

## Decisions

- **The boat's reflection by the planar mirror**, not SSR: the water already mirrors the terrain
  with three's `reflector` (half resolution, depth); SSR cannot reflect the hull's underside (off
  screen from above). The mirror becomes the water's reflector for the terrain and the vessel.
- **Bloom on the HDR image**, threshold tied to the exposure (only glints and the sun bloom).
- **Anti-shimmer:** specular anti-aliasing in the water shader (always) and temporal anti-aliasing
  (TRAA) on High in place of SMAA.
- **GTAO on the vessel only** (a per-material mask keeps it off the water and the terrain), High.
- **The shadow fit** (approved earlier in the session, queued): the sun's shadow camera fitted to the
  vessel, snapped to texels, the normal bias scaled to the texel.
- Rejected: SSR (see above), SSGI (little gain outdoors, costly), the god-rays node (takram's cloud
  light shafts exist), depth of field / motion blur (wrong for a monitoring view), lens effects.

## Tiers and switches

| Effect | Low | Medium | High | Switch (Graphics panel, Render tab; session) |
|---|---|---|---|---|
| Boat reflection | — | on | on | reflection |
| Bloom | on | on | on | bloom |
| Specular AA (water) | on | on | on | specular AA |
| TRAA | — (FXAA) | — (SMAA) | on (else SMAA) | temporal AA |
| GTAO (vessel) | — | — | on | ambient occlusion |
| Shadow fit | on | on | on | — (a fix, no switch) |

A switch can turn an effect off on its tier or on where the tier leaves it off, except where the device
cannot (the reflection needs `canMirrorTerrain` — 18 sampled textures in the water's fragment).
The Atmosphere sky only (the Classic sky keeps its own water shading); the shadow fit in both skies.

## Architecture

- `src/lib/sim/stores/renderFeatures.ts` (new): `RenderFeature` ids, the tier defaults
  (`featureDefaults(quality)`), the session overrides (a store), `effectiveFeatures(quality,
  overrides, device)` → booleans. Pure, tested.
- **Reflection:** `src/lib/sim/effects/waterReflection.ts` (from `terrain/reflection.ts`): the
  reflector's virtual camera sees `TERRAIN_LAYER` and a new `VESSEL_LAYER`; `lightMirrorLayers(light)`
  (was `lightTerrainLayer`) enables both on the sun and moon; the vessel's meshes enable
  `VESSEL_LAYER` where `description.ts` builds them (the force arrows and cones, added later, stay
  out). A `WaterReflection` owner inside `AtmosphereSky` creates it when the feature is on (the
  terrain no longer owns it); the store `waterReflection` (was `terrainReflection`) feeds the water's
  environment node, unchanged (radiance swapped under the mirrored mask — terrain or boat).
- **Pipeline** (`RenderPipeline.svelte`): the scene pass gains an MRT when TRAA or GTAO is on —
  `output`, `velocity` (TRAA), `aoMask` (GTAO: 1 by default, 0 from the water's and the terrain's
  `mrtNode`). Order: scene → GTAO (`color × mix(1, ao, aoMask)`, half resolution, normals from depth)
  → aerial perspective → clouds → TRAA → the fluid spray composite → bloom (`hdr + bloom(hdr)`) →
  tone mapping → FXAA / SMAA (skipped when TRAA runs). Rebuilt when a feature changes.
- **Bloom threshold:** the bloom node's threshold uniform = `BLOOM_THRESHOLD / exposure` each frame
  (the exposure is applied by the tone mapping), strength `BLOOM_STRENGTH`, radius `BLOOM_RADIUS`
  (tuned by eye; initial 1.0 / 0.08 / 0.35).
- **Specular AA** (`Water.svelte`): roughness² += min(SAA_K · (|∂n/∂x|² + |∂n/∂y|²), SAA_MAX)
  (Kaplanyan & Hoffman 2016's filtered roughness; `dFdx` / `dFdy` of the world normal), a pure
  mirror `specularAARoughness(r, dx2, dy2)` for the tests; SAA_K = 0.25, SAA_MAX = 0.18.
- **Shadow fit** (`src/lib/sim/shadowFit.ts`, new, pure): from the vessel's bounding sphere (computed
  when the vessel loads), the sun direction and the map size → the orthographic half-extent
  (radius · 1.15), the light target snapped to the texel grid in light space, normal bias
  = 1.5 texels, bias unchanged; applied by `AtmosphereSky` and `ClassicSky` each frame.

## Testing

Vitest: the tier table and the effective features (device and tier limits, overrides); the bloom
threshold mapping; `specularAARoughness` (flat → unchanged, capped, monotone); the shadow fit (the
box holds the sphere, the half-extent follows the radius, the snapped target moves in whole texels
and within half a texel of the true target, the normal bias scales with the texel); the vessel
meshes on `VESSEL_LAYER` (description build); the mirror camera's layers. GPU: no validation errors
with every switch on and off on each tier; captures before / after per effect (low grazing and a
three-quarter view); the frame-time A/B.

## Performance

On the reference GPU (RTX 5060 Ti) at High: all effects ≤ +3 ms per frame over today; Medium ≤ +1.5 ms.
A miss turns the costliest effect off by default on that tier (reported), the switch kept.

## Failure handling

Each effect is guarded where it is built: a failure logs once and leaves that effect off (the
pipeline rebuilds without it). The reflection keeps today's device check.

## Out of scope

SSR, SSGI, god rays, depth of field, motion blur, lens effects; the boat's reflection under the
Classic sky; reflections of the spray.
