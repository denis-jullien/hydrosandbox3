# Viewer render upgrade: port takram three-clouds to TSL (WebGPU)

2026-09-26. Follows the takram atmosphere adoption
(`docs/superpowers/specs/2026-09-26-takram-atmosphere-design.md`). The user chose "Port takram
clouds to TSL" and asked for the port to run end to end without interruption; the design
decisions below are the implementer's (Claude's), recorded here with their reasons so they can
be revisited. Branch: `beauty`.

## Intent

In the Atmosphere sky, volumetric clouds from takram's `@takram/three-clouds` (MIT) — its cloud
layers, weather/shape/detail textures, scattering model (multi-octave multiple scattering,
two-lobe Henyey-Greenstein, powder, sky and ground-bounce light), beer shadow maps and quarter
resolution temporal upscaling — ported from GLSL (postprocessing/WebGL) to TSL running on the
takram WebGPU atmosphere we already use. The clouds cast shadows on the sea and the boat, drift
with the sea's direction, follow the existing cloud preset / coverage / quality controls, and
Classic mode is unchanged. Surface-exactness is unaffected (no
change to water displacement).

## Upstream state (checked 2026-09-26)

- `@takram/three-clouds@0.7.6` is WebGL/postprocessing only (no `/webgpu` entry).
- Upstream branch `webgpu/clouds` (last commit 2026-04-10) ports only the procedural noise
  textures (`CloudShapeNode`, `LocalWeatherNode`, `TurbulenceNode`, …) — not the ray march, the
  shadows or the temporal resolve. The npm package ships those textures precomputed
  (`assets/shape.bin` 128³ R8, `shape_detail.bin` 32³ R8, `local_weather.png`,
  `turbulence.png`), so the port uses the assets and skips procedural generation.
- Takram's WebGPU atmosphere exposes the TSL functions the clouds need:
  `getSplitScalarIlluminance(point, lightDir)` (sun + sky irradiance at a point, luminance units)
  and `getIndirectLuminanceToPoint(camera, point, shadowLength, lightDir)` (aerial perspective
  inscatter + transmittance), both reading the renderer-wide atmosphere context we install.

## Decisions (implementer)

| Topic | Decision | Why |
| --- | --- | --- |
| Textures | Copy takram's 4 precomputed assets to `static/takram-clouds/` with its MIT licence; load them at runtime | Upstream loads them from GitHub media at runtime; bundling them removes a network dependency; procedural generation is not needed |
| Blue noise | Interleaved gradient noise animated per frame instead of takram's STBN 3D texture | No extra asset; temporal accumulation hides the difference |
| Scene depth | The cloud march ignores scene depth; the composite applies clouds only where the scene depth is background | Our scene (sea + boat, camera a few metres up) never reaches the cloud layers (≥ 750 m); removes the depth input, depth-aware velocity and edge halos at quarter resolution |
| Shadows | Beer shadow map with **2 fixed sun-aligned cascades centred on the camera** (near ±6 km, far ±60 km), texel-snapped, no temporal resolve, no jitter | Takram's frustum-split CSM exists for terrain at any scale; our view is a small sea patch plus distant clouds. Fixed cascades are simple and temporally stable |
| Temporal | Quarter-resolution march with the 4×4 Bayer jitter and full-resolution resolve (variance clipping, history copied from the resolve target), as takram's `TEMPORAL_UPSCALE`. The jitter is applied in UV space (the low-res texel's ray is cast through full-res pixel `4·texel + sub`) instead of skewing the projection matrix | It is what makes 200–500 march steps affordable; the UV form is exact for sizes not divisible by 4 |
| Frames | ECEF → world for points uses our own inverse of the frame matrix (takram's `matrixECEFToWorld` is the transpose — correct for directions only, our frame has a translation) | Correct velocities and shadow lookups |
| Features in | Cloud layers (takram's 3 default layers), shape detail (not Low), turbulence (High), powder, sky light, ground bounce (Medium/High), BSM self-shadowing + PCF near the horizon, per-sample sun/sky light on High ("accurate") else interpolated between the cloud-layer bottom and top, aerial perspective on clouds | Takram's quality presets, minus the deferred features |
| Deferred | Light shafts (shadow length), haze, accurate (Draine) phase function, moonlit clouds, clouds in the sky environment (so ambient light is clear-sky light under overcast, and the sea reflects a clear sky) | Each is separable; the last two share one fix — rendering the clouds into the environment cube — which is its own piece of work |
| Materials | Hull / foil / water sun shadow × takram BSM transmittance in Atmosphere mode (a uniform switch in the existing `cloudReceivedShadow`), classic cloud shadow in Classic | Reuses the existing hook; one material graph for both modes |
| Water reflection | Deferred (see above). Planning found the water's sky reflection comes from three's PBR environment lighting (`scene.environmentNode`), which cannot take a screen-space term per reflected direction; an additive emissive hack would double-count the sky behind the clouds | The principled fix is clouds in the environment cube |
| Controls | Cloud preset + coverage re-enabled under Atmosphere. `clear` → clouds off (no passes run); `cumulus` → layers 0–1; `cumulus-cirrus` → layers 0–2; `cirrus` → layer 2. Coverage slider → takram `coverage` | Same controls, same meaning in both skies |
| Quality | Our Low / Medium / High → takram `low` / `medium` / `high` presets (minus deferred features) | Direct mapping |
| Wind | Clouds drift at the existing `CLOUD_DRIFT_MPS` along `windDirection(sea)`: the shape offset moves by the ECEF wind velocity, the weather offset by the cube-sphere UV delta of that motion at the camera | Matches Classic's drift |
| Failure | Clouds are loaded inside the atmosphere runtime's dynamic import; if their construction throws, Atmosphere renders without clouds and the card says "clouds unavailable" | Same pattern as the atmosphere fallback |
| Precision | Cloud colour, history and shadow targets HalfFloat | float32 filtering is optional in WebGPU; night clouds are dark anyway |

## 1. Module layout (`src/lib/sim/atmosphere/clouds/`)

Pure TypeScript (unit-tested, no takram import):
- `layers.ts` — `CloudLayer` type, `DEFAULT_LAYERS` (takram's 3 layers + an empty 4th),
  `intervalHeights(layers)` (gaps between layers, port of `packIntervalHeights` and its tests),
  `layerUniformValues(layers)` (min/max heights, shadow top/bottom, masks, packed vec4s),
  `presetLayers(preset)`.
- `quality.ts` — `cloudsQuality(level)`: march/shadow parameters per level (from takram's
  `qualityPresets`).
- `temporal.ts` — `BAYER_INDICES`, `bayerSubpixel(frame)`, `bayerJitter(frame)`.
- `shadowFrame.ts` — `cascadeFrame(sunDirWorld, cameraWorld, halfExtent, mapSize, topHeight)`:
  the sun-perpendicular map frame (centre texel-snapped, right/up axes, ray start distance above
  the cloud tops).
- `globeUv.ts` — `cubeSphereUv(p)` (mirror of the shader function) and
  `weatherUvDelta(positionECEF, velocityECEF, dt)`.
- `assets.ts` — `parseVolume(buffer, size)` → `Data3DTexture` (R8, repeat, linear) with a size
  check; `loadCloudTextures(base)`.

TSL (verified in the browser):
- `media.ts` — `remapClamped`, `cubeSphereUvNode`, `sampleWeather`, `sampleMedia`,
  `insideLayerIntervals`, shared uniforms (`cloudsUniforms`).
- `scattering.ts` — `phaseFunction` (two-lobe HG), `approximateMultipleScattering`.
- `shadowPass.ts` — BSM march per cascade → RGBA (front depth, mean extinction, max optical
  depth, tail) into a HalfFloat target per cascade; `sampleShadowOpticalDepth(positionECEF, …)`.
- `cloudsPass.ts` — primary march (quarter res, MRT colour + depth/velocity).
- `resolvePass.ts` — temporal upscale + variance clipping into ping-pong history targets.
- `CloudsRenderer.ts` — owns textures, targets and quads; `update(renderer, camera, frame, dt)`
  runs shadow → clouds → resolve; exposes `texture` (resolved RGBA), `visible`.

Outside the folder:
- `shadowSample.ts` (`src/lib/sim/clouds/`) — takram-independent BSM sampling for materials
  (`takramCloudShadow(positionWorld)`), fed by uniforms the renderer updates.
- `runtime.ts` — `createClouds()` on the runtime, loaded with the atmosphere imports.
- `AtmosphereSky.svelte` — creates the clouds renderer, drives it per frame (preset, coverage,
  quality, wind, sun), toggles the material shadow switch.
- `RenderPipeline.svelte` — Atmosphere composite:
  `out = ap.rgb · (1 − clouds.a) + clouds.rgb` where the scene depth is background.
- `EnvironmentCard.svelte` — cloud controls enabled in both skies; "clouds unavailable" note.

## 2. Shader port rules

- Takram GLSL semantics are kept (constants, defaults, formulas); units are metres in ECEF with
  takram's altitude correction; calls into the atmosphere functions convert to its unit space
  (`× worldToUnit`).
- `#ifdef` features become JS build-time switches (separate materials per quality level).
- Loops use `Loop` + `Break` / `Continue`; takram's `out` parameters become returned vec4 / struct
  values.

## 3. Testing

- vitest: layer intervals (takram's 3 cases), preset → layers, quality mapping, Bayer sub-pixels
  (a permutation of the 16, centred jitter), cascade frame (orthonormal, texel snapping keeps the
  centre for sub-texel camera moves, ray starts above the cloud tops), cube-sphere UV (range,
  continuity) and wind delta (zero at rest, linear in dt), volume parsing (size check).
- svelte-autofixer, `npm run check` (7 pre-existing), `npm run build`.
- Visual (scratchpad WebGPU tool): each preset × coverage at noon / golden / sunset; cloud shadows
  on the sea and the boat; drift over time; night; switching
  presets, qualities and skies without page errors; frame time per quality.

## Addendum (2026-09-26): completing the port

The user asked to "complete the port". Scope, decided by the implementer: the takram features the
first pass deferred, the cloud-aware environment the spec listed as deferred, and the final
review's deferred minors. Moonlit clouds stay out (takram has none either).

| Topic | Decision | Why |
| --- | --- | --- |
| Light shafts | takram's `marchShadowLength` on High (as takram's presets), written as a third output of the quarter-res pass, resolved temporally with the clouds, and fed to takram's aerial perspective / sky as `shadowLength = (length, 0)` (shadowed segment starting at the camera) | takram's WebGPU AP already consumes a shadow-length node; the (x, y) convention puts the shadow where cloud shadows are: between the camera and the clouds / surface |
| Haze | takram's `approximateHaze`, evaluated per full-res pixel in the composite (closed form), with the scene distance from this frame's depth and, over the sky, clamped at the clouds' resolved front depth | The composite has exact depth; the quarter-res march ignores scene depth (hull pixels would get the haze of the sea behind them) |
| Composite | Moves to the takram side (the clouds renderer builds it; `runtime.cloudsComposite(color, depth)`): clouds over sky pixels, then haze over every pixel | It needs takram's irradiance functions |
| Resolve outputs | History becomes 2 targets: colour, and aux = (shadow length km, front depth km) | Shafts and haze need them at full resolution |
| Clouds in the environment | Our own cube environment (64², like takram's `SkyEnvironmentNode`): takram's sky with sun/moon/stars off, composited with a low-quality march of the same clouds along each texel's direction, PMREM-filtered; refreshed every second (clouds drift) and on a sun change; replaces `skyEnvironment()` once the clouds load (one material rebuild), clouds term off while the preset is clear | Ambient light darkens under overcast and the sea reflects the clouds — the principled fix the spec named |
| Shadow cascades | Materials fall back to the far map outside the near one; near→far blend over the near map's outer 10 %; far map fades out over its outer 10 % | Removes the sunlit band beyond 6 km and the seam at 60 km |
| Sunset | Shadow maps render with the sun above 0.3°, are held (not re-rendered, still used by the clouds) down to −3°, then off | No pop when the sun crosses the horizon |
| Lifetime | The clouds renderer (textures, materials, targets) is a runtime singleton: a sky switch deactivates it instead of disposing | No 2.8 MB re-fetch and recompile per switch |
| Ground bounce (High) | Per-sample ground irradiance at the point below the sample (takram `ACCURATE_SUN_SKY_LIGHT`) | Fidelity |
| Repo | `.gitattributes`: `static/takram-clouds/*.bin binary`; the redundant output clear removed | Hygiene |
