# Viewer render upgrade: roadmap + sub-project 1 (WebGPU, lighting, sky, hull)

2026-09-25. Approved in brainstorming. Research inputs: Three.js Water Pro / Sky Pro docs
(threejswaterpro.com, threejsskypro.com), CK42BB/procedural-clouds-threejs (MIT), and a survey of
this repo's render path and fcs-sandbox2's wave model.

## Intent

`/viewer` should look like a modern ocean render — glossy hull, believable water with detail,
foam and a trail, a physical sky with volumetric clouds — **without ever lying about the
surface where the vessel meets it**. The water height at the hull and foils is the fcs-sim
Airy field from `/fcs/waves` (TS copy matches fcs-sim goldens to 1e-9, same sim time); every
visual addition is either shading-only near the vessel or displacement far from it.

## Decisions (user)

| Topic | Decision |
| --- | --- |
| Renderer | Upgrade three / Threlte freely; WebGPU may be required |
| Water | Build on our exact Airy field (not Water Pro: no API to inject our components; best features WebGPU-only; forking cost) |
| Sky | Build (not Sky Pro) — TSL SkyMesh now, volumetric clouds as their own sub-project using CK42BB/procedural-clouds-threejs as the reference recipe (MIT, credited) |
| Wake | Foam trail only — no wake height anywhere |
| Hardware | Quality presets Low / Medium / High (laptop iGPU … desktop dGPU) |
| Reflections | Glossy hull; boat reflected in the water (SSR); spray at the struts |

## Invariant (all sub-projects)

**Surface-exactness rule.** For any world point within `EXACT_RADIUS` of the vessel (hull
bounding box + foils, +1 m margin), the rendered water height is exactly the `/fcs/waves` Airy
elevation at the current sim time. Detail layers (FFT, ripples, trail) may change normals, colour
and foam there, never height. Beyond `EXACT_RADIUS + BLEND` a detail displacement may fade in.

## Roadmap

1. **Foundation — WebGPU, lighting, sky, hull** (this spec, detailed below).
2. **Volumetric clouds.** TSL port of the procedural-clouds recipe: 128³ Perlin-Worley noise
   generated once by compute; slab ray-march (coverage map + detail erosion + altitude fade);
   sun light-march self-shadowing, two-lobe Henyey-Greenstein, Beer-powder, silver lining;
   half-resolution + blue-noise jitter + temporal reprojection; cloud-type presets
   (cumulus, stratocumulus, altocumulus, cirrus, overcast); clouds included in the environment
   bake; god-ray pass. Quality presets scale steps / resolution.
3. **Water shading + detail.** Dielectric Fresnel (IOR 1.33) with roughness-aware environment
   mip; Beer-Lambert per-channel absorption; crest subsurface term; sun glints; compute FFT
   detail cascade(s) sized from the sea's wind / peak (normals-only inside `EXACT_RADIUS`);
   whitecaps from Airy-gradient + detail steepness accumulated/decayed in a compute texture;
   refined hull/strut intersection foam; sky-coloured distance haze.
4. **Foam trail + spray.** Camera-centred compute foam grid (advect, diffuse, decay) fed by
   emitters at the transom and every strut/foil surface-piercing point; shading only. Compute
   spray particles emitted where piercing points move faster than a threshold, spawned on the
   exact surface (`sea.elevation`).
5. **Reflections + bloom.** SSR of the vessel on the water (High preset), bloom on glints,
   optional god rays tuning.

Each sub-project gets its own spec → plan → implementation cycle; 2–5 are recorded here only.

## Sub-project 1 — Foundation

### Diagnosis being fixed ("very dark depending on orientation")

1. `Water.svelte` hands a **world-space** normal to `material.normalNode`; in three r181
   `NodeMaterial.setupNormal()` returns `normalNode` as-is and `Normal.js` uses it as
   `normalView`. Water lighting follows the camera. (Verified in `node_modules/three`.)
2. The sky is an 8-bit LDR panorama whose lower half is near-black (sRGB ≈ 0.07–0.16 below the
   horizon); any normal tipped down samples black IBL.
3. The refraction colour is fed into `colorNode` (albedo) and gets lit again by IBL + sun.
4. Weak sun (intensity 1.0 under physical lights), very dark linear albedos, roughness 0.8
   everywhere, no fill.

### 1.1 WebGPU renderer + upgrade (spike first)

- Upgrade `three` → 0.186.x, `@types/three` to match, `@threlte/core` / `@threlte/extras` to
  latest (peer `three >= 0.172`). Fix any API breaks.
- Drop `forceWebGL: true`; `await renderer.init()` before first frame.
- **Spike acceptance** (on the user's machine, Linux Chrome): toggle the sidebar and resize the
  window 20× → no WebGPU validation errors, no black / frozen frames, correct aspect. If the
  resize bug recurs, apply the smallest workaround that passes (e.g. render to an explicitly
  sized target recreated on resize) and document it; if no workaround passes, stop and report.
- `checkWebGpu(nav)` (pure, `$lib/sim/webgpu.ts`): `navigator.gpu` present and
  `requestAdapter()` non-null → ok; else a reason. `/viewer` shows a full-screen
  "WebGPU required" panel with the reason and hints (Chrome/Edge ≥ 121; on Linux enable Vulkan /
  `chrome://flags/#enable-unsafe-webgpu`) instead of the canvas.

### 1.2 Water lighting correctness

- `normalNode` = `cameraViewMatrix.transformDirection(worldNormal)` (not `transformNormalToView`,
  which is local→view; the water group is scaled ×6).
- Refraction moves from `colorNode` to `emissiveNode` (transmitted light is not re-lit);
  `colorNode` keeps only the depth-tinted scattering colour. Visual parity target: same look at
  noon from the default camera, no darkening when orbiting.
- Displacement untouched (surface-exactness rule).

### 1.3 Physical sky, sun, environment

- `SkyMesh` (TSL, three examples) as the background, HDR. Parameters: turbidity, rayleigh,
  mieCoefficient, mieDirectionalG with defaults tuned for a clear maritime day.
- `environment` store (`$lib/sim/stores/environment.ts`): `{ sunElevationDeg, sunAzimuthDeg,
  exposure, preset }`, presets `morning (15°, 100°)`, `noon (60°, 180°)`,
  `golden (6°, 250°)`, `sunset (1°, 270°)`; persisted in localStorage (try/catch).
- Pure `sun.ts`: `sunDirection(elevDeg, azDeg)` → three-space unit vector (azimuth from north,
  clockwise; three = E, U, −N); `sunLight(elevDeg)` → `{ color, intensity }` with
  atmospheric reddening and fade below the horizon.
- DirectionalLight direction / colour / intensity follow the store; shadow camera keeps
  following the vessel (existing offset logic, now along the sun direction).
- `scene.environment` = PMREM of a sky-only scene (`PMREMGenerator.fromScene`), re-baked only
  when sun / sky parameters change (debounced 200 ms). The 19 MB `sky_panorama.png` is removed.
- Sidebar "Environment" card on `/viewer`: preset buttons, elevation / azimuth sliders,
  exposure slider, quality selector (1.6).

### 1.4 Hull and foils

- Geometry pipeline in `description.ts` `loadMesh`: `mergeVertices` → `toCreasedNormals(30°)` →
  `mergeVertices` (smooth curved surfaces, crisp chines, indexed; `panel` attribute preserved
  because merging requires equal attributes).
- Hull: `MeshPhysicalNodeMaterial` — base colour in linear space (navy), roughness 0.35,
  clearcoat 1.0, clearcoatRoughness 0.08, `receiveShadow` on.
- Foils / flaps (paint.ts): `MeshPhysicalNodeMaterial`, roughness 0.3, metalness 0.0 (painted
  composite look), existing paint modes unchanged.
- Colours defined as sRGB constants converted explicitly.

### 1.5 Post-processing

- `PostProcessing` (three/webgpu) chain: `pass(scene, camera)` → anti-aliasing (SMAA on
  Medium/High, FXAA on Low) → tone mapping (ACES Filmic) with `exposure` from the store →
  output colour space. Threlte's auto-render replaced by a render-stage task calling
  `postProcessing.render()`. The water refraction prepass keeps working (renders before).

### 1.6 Quality presets

`renderQuality` store (`$lib/sim/stores/renderQuality.ts`), persisted, selector in the
Environment card. Pure preset table (`qualityPreset(level)`):

| key | Low | Medium | High |
| --- | --- | --- | --- |
| dpr | 1 | min(devicePixelRatio, 1.5) | min(devicePixelRatio, 2) |
| shadowMapSize | 1024 | 2048 | 4096 |
| refractionMaxEdge | 1024 | 1536 | 2048 |
| antialias | fxaa | smaa | smaa |

Sub-projects 2–5 add keys (cloud steps, FFT size, SSR on/off, spray count).

### 1.7 Not in sub-project 1

Hull masking is dropped: the hull STL is closed (positive signed volume, consistent winding), so
water inside it is always depth-occluded. Clouds, water shading beyond 1.2, trail, spray, SSR
are sub-projects 2–5.

### Testing

- vitest: `checkWebGpu` (no gpu / null adapter / ok), `sunDirection` (cardinal azimuths,
  zenith, horizon), `sunLight` (monotone intensity, reddening at low sun, zero below −2°),
  `qualityPreset` table, environment store persistence (bad JSON ignored), crease pipeline on
  synthetic geometry (cube keeps 90° edges flat-shaded; a 64-segment cylinder's side normals
  are smooth; result indexed; custom attribute preserved).
- svelte-autofixer clean; `npm run check` no new errors; `npm run build` ok.
- Visual acceptance with the minipoc sim, before/after screenshots from fixed cameras:
  default view, looking straight down, toward and away from the sun, each sun preset;
  **orbiting 360° no longer darkens the water**; hull reads as glossy navy with crisp chines.
- Frame time per preset recorded (Chrome performance panel / renderTiming.frameTimeMs).
