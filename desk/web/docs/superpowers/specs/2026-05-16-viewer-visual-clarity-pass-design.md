# Viewer visual-clarity pass — design

## Goal

Improve perceived visual quality of `/viewer` **without compromising
readability of telemetry overlays** painted onto foil vertices (γ,
ventilation, α, V…). Effects that add glow, shift hue, or composite
imagery over the foil surface are explicitly out — they would mis-
represent the displayed values.

## In scope

Three contained changes:

1. **Shadows** — hull and foils cast shadows onto the water surface so
   the vessel is visually anchored in the scene.
2. **Matte foil material** — replace the current semi-metallic foil
   shading with a flat composite-like surface so the vertex-color
   overlay is the dominant signal on the foil, with no moving specular
   highlight masking the mid-range of the color ramp.
3. **SMAA** — single-pass morphological anti-aliasing to clean foil
   silhouettes and overlay banding at glancing angles.

## Out of scope

- Bloom, tone-mapping overrides, color grading LUTs — distort overlay
  hue/brightness.
- Caustics on foils — composite over the overlay.
- Wake / spray particles — separate follow-up.
- Cascaded or contact shadows — single directional shadow map is
  sufficient for one vessel + nearby water.
- Outer-ring (3× scale) water tiles receiving shadows — too far from
  the light frustum to matter, and we want the frustum tight enough to
  preserve resolution on the close water.

## Design

### 1. Shadows

**Renderer** (`Scene.svelte`, alongside the existing `toneMappingExposure` write):

- `renderer.shadowMap.enabled = true`
- `renderer.shadowMap.type = PCFSoftShadowMap`

**Directional light** (`Scene.svelte`):

- `castShadow={true}`
- Orthographic frustum sized for the vessel + ~30 m of surrounding
  water on each side (`left/right/top/bottom = ±30`, `near 0.5`,
  `far 200`).
- `shadow.mapSize = 2048×2048`.
- `shadow.bias = -0.0003`, `shadow.normalBias = 0.05` (tunable
  in-browser; wave-displaced water + thin foil trailing edges are the
  two acne risks).
- The light's `target` follows the vessel's position each frame so the
  shadow frustum tracks the focus area. Same `useTask` pattern the
  CameraRig already uses; light + target both live under `Scene` so the
  scene component owns the follow.

**Casters**:

- `Hull.svelte`: traverse `$gltf.scene` on load, set `castShadow=true`
  on every `Mesh`. Procedural box fallback also gets `castShadow`.
- `Wing.svelte`: main mesh + each flap mesh `castShadow=true`.

**Receivers**:

- `Water.svelte`: center tile and 8 medium-ring tiles receive shadows;
  the 8 outer ring tiles do not (set `receiveShadow` only on the
  subdivided tiles).

**Splice-order verification** (water onBeforeCompile):

The existing splices touch `<map_fragment>` (diffuseColor) and
`<opaque_fragment>` (foam blend). Three.js's lights-fragment chunks
that apply shadow attenuation to direct lighting run between these
two, so the shadow factor is already baked into `outgoingLight`
before the foam blend overrides it. No additional splice should be
needed for shadow support, but this is verified in-browser as part
of the implementation.

### 2. Matte foil

`Wing.svelte` main `MeshStandardMaterial`:

- `metalness: 0.6 → 0.05`
- `roughness: 0.3 → 0.55`
- `side: 2` unchanged (double-sided).

No code-path changes; the overlay-active branch already swaps the base
color to white so the vertex colors read at full brightness, and the
matte response keeps that brightness uniform across view angles.

### 3. SMAA

**Dependency**: add `postprocessing` to devDependencies.

**Integration**: wrap canvas children in an `<EffectComposer>` from
`@threlte/extras`, with a single `<SMAA>` effect. Renderer tone
mapping (ACES, exposure 1.0) stays authoritative — the composer is
SMAA-only, no tonemap pass.

**Refraction-prepass compatibility**: the water's refraction prepass
runs via `useStage` before the main render. The composer replaces the
main render stage. The prepass renders to its own `WebGLRenderTarget`
and the foam shader samples from that RT — composer-driven main
rendering does not touch the prepass RT, so they coexist. Verified
in-browser.

## Verification

Visual checks (no unit-test surface):

- Open `/viewer` after the changes; hull casts a visible shadow on the
  water surface that moves as the boat translates.
- Cycle `G` to enable the γ overlay; foil shows green→yellow→red
  bands cleanly without a sweeping white specular streak masking the
  mid-band.
- Foil silhouettes at glancing camera angles are AA-smoothed.
- No shadow acne on wave crests; no z-fighting at the foil/water
  intersection.
- Underwater refraction through the water surface (looking down
  through it at submerged foil) still works.
- Force arrows + HUD cards unchanged.

## Risk register

- **Shadow acne on displaced wave crests**: mitigated by `normalBias`
  on the light and PCFSoft. If still visible, raise `bias` magnitude.
- **Self-shadowing on thin foil trailing edge**: if visible, set
  `material.shadowSide = FrontSide` on the wing main material to
  prevent the backface from self-shadowing the front.
- **Composer + prepass interaction**: if the prepass RT is cleared by
  the composer's first pass we'll see foam-edge breakage; mitigation
  is to keep the prepass on its current `useStage` (runs *before* the
  main composer stage).
- **Threlte 8 `<EffectComposer>` API surface**: verified against
  `@threlte/extras@9.7.1` during implementation; if the wrapper does
  not exist in that version we wire `postprocessing` directly via
  `useThrelte()`.
