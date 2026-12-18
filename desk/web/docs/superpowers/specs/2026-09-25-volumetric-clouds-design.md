# Viewer render upgrade, sub-project 2: volumetric clouds

2026-09-25. Approved in brainstorming. Roadmap and invariants:
`2026-09-25-viewer-render-upgrade-design.md` (sub-project 1 shipped: native WebGPU on three 0.186,
SkyMesh sky, sun + PMREM environment via a reused target, RenderPipeline, quality presets,
Environment card). Technique reference: CK42BB/procedural-clouds-threejs (MIT) — slab ray-march,
Perlin-Worley density, light-march self-shadowing, two-lobe Henyey-Greenstein, Beer-powder,
silver lining; ported to TSL here.

## Intent

The sky gets real volumetric fair-weather cumulus and a high cirrus layer that drift with the
wind, light the scene through the environment bake, and cast moving shadows on the sea and the
vessel. Surface-exactness is unaffected (no water displacement changes).

## Decisions (user)

| Topic | Decision |
| --- | --- |
| Cloud types | Fair-weather cumulus (volumetric) + high cirrus layer (2D) |
| Motion | Drift with the wind; direction from `/fcs/waves` `directionDeg` when a sea is set |
| Lighting | Clouds dim the direct sun locally via cloud shadows on water, hull, foils |
| God rays | Deferred to sub-project 5 |

## Architecture

Clouds are part of the sky, not a post pass: the cumulus slab (1.5–2.8 km) and cirrus (~8 km)
are always beyond the rendered water (~270 m) and never in front of the vessel. The sky
material therefore draws them per sky pixel, and they reach the background, the PMREM
environment bake, the water's refraction prepass and the reflections without extra passes.

### Cloud field (`$lib/sim/clouds/`)

- `noise.ts` — at start-up one compute pass fills a `Storage3DTexture` 128³ (R: Perlin-Worley
  base shape, G/B/A: Worley octaves) and a 32³ detail texture, using three's MaterialX noise
  (`mx_noise_float`, `mx_worley_noise_float`); tiling.
- `field.ts` (TSL) — `cloudDensity(pWorld, detail: boolean)`: world-anchored position
  `p + windOffset`; coverage map (low-frequency base, remapped by coverage); height profile
  (flat base, rounded top) across the slab; detail erosion when `detail`. Shared by the sky and
  the shadows so they always agree.
- `wind.ts` (pure) — `windDirection(sea)`: the sea's `directionDeg` (propagation direction, NED
  degrees) when `sea.model !== 'none'`, else `DEFAULT_WIND_DIR_DEG = 60`; returned as a three-space
  unit vector (x = E, z = −N). Drift speed `CLOUD_DRIFT_MPS = 15`; `windOffset = dir · speed · t`
  with t in seconds of wall clock.

### Sky (`CloudSky`)

- `CloudSky extends SkyMesh` and wraps its `colorNode`: atmosphere (SkyMesh) → cirrus layer →
  cumulus composite. SkyMesh's built-in 2D clouds are the Low-quality stand-in only.
- Cumulus ray-march (Medium/High): intersect the view ray with the slab (max distance 30 km);
  `steps` view samples with a fixed per-pixel interleaved-gradient-noise jitter; at each sample
  with density > 0 a `lightSteps` march toward the sun; lighting = sun colour × Beer-powder ×
  (HG(g=0.3) + 0.5·HG(g=0.8)) + silver lining + ambient from the zenith sky colour; front-to-back
  compositing with early exit at α > 0.98; distance fade into the atmosphere colour (aerial
  perspective) toward the horizon.
- Cirrus: 2D streaky fbm on a plane at 8 km, stretched along the wind, thin, lit by the sun
  colour; drawn behind the cumulus.
- Quality: uniforms and `If` branches select the path (no material rebuilds on switch).

### Cloud shadows

- `cloudShadow(pWorld)` (TSL): march 3 coverage-only density samples along the sun direction
  through the slab from the point's sun-ray intersection; returns transmittance
  `exp(−k · opticalDepth)`, 1 when the preset has no cumulus or the sun is below the horizon.
- Applied through `material.receivedShadowNode = (shadow) => shadow · cloudShadow(positionWorld)`
  on the water, hull and foils (so direct sun is dimmed under clouds; environment light is not).
  The hull switches to `MeshPhysicalNodeMaterial` for this (same parameters as today).

### Environment bake

- The existing reused-target baker also runs while clouds drift: `bakeScheduler` (pure) fires on
  sun / cloud-setting changes (200 ms debounce) and every `CLOUD_REBAKE_S = 15` s while a cloudy
  preset is active; never more than one bake pending.
- PMREM size from quality: 128 (Low/Medium), 256 (High).
- Acceptance: the worst frame during a periodic bake ≤ 20 ms on the dev machine; if exceeded,
  lower the size or lengthen the interval and record the choice.

### Controls

- Environment store gains `clouds: 'clear' | 'cumulus' | 'cumulus-cirrus' | 'cirrus'`
  (default `'cumulus-cirrus'`) and `cloudCoverage` 0…1 (default 0.45), parsed/clamped like the
  existing fields.
- Environment card: cloud preset chips and a coverage slider.
- `cloudParams(preset, coverage, quality)` (pure) → `{ cumulus: boolean; cirrus: boolean;
  coverage; steps; lightSteps; volumetric: boolean }` with steps 0/32/64 and lightSteps 0/4/6 for
  Low/Medium/High (`volumetric` false on Low: SkyMesh 2D clouds at the same coverage instead).

## Testing

- vitest: `cloudParams` table (presets × quality), `windDirection` (sea direction, calm
  fallback, axis convention), `bakeScheduler` (debounce, periodic only when cloudy, single
  pending, stop), environment store parse/clamp for the new fields.
- svelte-autofixer clean, `npm run check` no new errors, `npm run build` ok.
- Visual (scratchpad WebGPU screenshot tool): each cloud preset at noon and golden hour; cloud
  shadow patches visible on the sea and moving between two shots 5 s apart; water reflections
  show the clouds; no banding at Medium.
- Performance: frame time per quality preset; worst frame during a periodic bake.
