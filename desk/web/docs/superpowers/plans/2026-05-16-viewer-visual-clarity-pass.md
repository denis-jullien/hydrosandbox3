# Viewer visual-clarity pass — implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve the `/viewer` scene quality with three contained
changes — hull/foil shadows on water, matte foil material, and SMAA
anti-aliasing — without distorting the per-panel telemetry overlay
painted on foil vertices (γ, ventilation, α, V).

**Architecture:** All three changes layer onto the existing Threlte 8
+ three.js r181 stack. Shadows ride on three.js's built-in `shadowMap`
plus `castShadow` / `receiveShadow` flags on the existing meshes —
the Water shader's onBeforeCompile splice order (`<map_fragment>` for
diffuse, `<opaque_fragment>` for foam) sits around the lighting
chunks, so shadow attenuation arrives in `outgoingLight` before the
foam blend reads it. SMAA wires through the `postprocessing` package
driven on Threlte's `renderStage` with `autoRender` disabled so we own
the final render call; the water's refraction prepass keeps its own
RT and runs unchanged.

**Tech Stack:** Threlte 8 (`@threlte/core` 8.3, `@threlte/extras`
9.7), three.js r181, Svelte 5 runes, `postprocessing` ≥ 6 (new dep).

---

## Spec reference

See `docs/superpowers/specs/2026-05-16-viewer-visual-clarity-pass-design.md`
for goal, scope, and risk register. This plan covers only the in-scope
items from that spec.

## Verification model

These are pixel-level scene changes with no meaningful unit-test
surface. Each task ends with **explicit visual verification steps** in
the dev server. The TDD pattern (write failing test → make pass) does
not apply; instead each task documents:

- A precise check ("hull shadow appears on water surface, moves with
  vessel translation"),
- An anti-check ("γ overlay still shows green→yellow→red bands without
  a sweeping specular streak"),
- A non-regression check ("foam edges still visible on wave crests").

If a check fails, the task is incomplete — fix and re-verify before
moving on.

---

## File map

**Modified:**
- `src/lib/sim/components/Scene.svelte` — renderer shadow flags, light
  shadow config, light target follow, post-processing composer wiring.
- `src/lib/sim/components/Hull.svelte` — `castShadow` on glTF meshes +
  procedural box fallback.
- `src/lib/sim/components/Wing.svelte` — `castShadow` on main + flap
  meshes; matte material values.
- `src/lib/sim/components/Water.svelte` — `receiveShadow` on center +
  medium-ring tiles only.
- `package.json` — add `postprocessing` devDependency.

**Created:** none. All changes layer onto existing components.

---

## Task 1: Matte foil material

Smallest, lowest-risk change. Doing it first proves the overlay
readability win independently of shadows, and de-risks the bigger
shadow task that follows.

**Files:**
- Modify: `src/lib/sim/components/Wing.svelte:49-54`

- [ ] **Step 1: Edit the main material values**

In `src/lib/sim/components/Wing.svelte`, replace the
`mainMaterial = new MeshStandardMaterial({...})` block (lines 49-54)
with these values:

```ts
const mainMaterial = new MeshStandardMaterial({
    color: BASE_COLOR_HEX,
    roughness: 0.55,
    metalness: 0.05,
    side: 2,
});
```

Only `roughness` (0.3 → 0.55) and `metalness` (0.6 → 0.05) change.
`color` and `side` stay the same. The base-color-swap logic in
`repaintMain` is unaffected.

- [ ] **Step 2: Verify dev server still builds and type-checks**

Run: `npm run check`
Expected: zero errors. (Material values are numbers; types unchanged.)

- [ ] **Step 3: Visual verification in browser**

Start the dev server: `npm run dev`

Open `/viewer`. With telemetry disconnected the foil shows the dark
slate base color; check it still renders (no NaN/black foil).

Connect the sim, then press `G` to cycle the panel signal until γ is
active. **Check:**
- γ overlay green→yellow→red bands read uniformly across the foil
  surface as the camera orbits.
- No sweeping white specular highlight is visible across the overlay
  while rotating — the surface should feel matte/composite.
- When the overlay is OFF (press `G` until none), the foil is still
  visible as a flat dark slate (not pitch black, not glossy).

- [ ] **Step 4: Commit**

```bash
git add src/lib/sim/components/Wing.svelte
git commit -m "viewer: matte foil material so γ overlay reads without spec streak"
```

---

## Task 2: Enable shadow pipeline + directional light shadow

This task gives the directional light a configured shadow camera and
makes it track the vessel — but nothing casts or receives yet. After
this task the scene looks identical; we verify the light has the
expected shadow properties by inspecting `renderer.shadowMap.enabled`
in DevTools.

**Files:**
- Modify: `src/lib/sim/components/Scene.svelte`

- [ ] **Step 1: Update imports**

In `Scene.svelte`, modify the two existing imports:

```ts
import { T, useThrelte, useTask } from '@threlte/core';
import {
    EquirectangularReflectionMapping, Group, Object3D, PCFSoftShadowMap,
    PMREMGenerator, SRGBColorSpace, TextureLoader,
} from 'three';
```

Added: `useTask` (from `@threlte/core`), `Object3D` + `PCFSoftShadowMap`
(from `three`).

- [ ] **Step 2: Enable renderer shadow pipeline**

In the `<script>` body, immediately after the existing
`renderer.toneMappingExposure = 1.0;` line, add:

```ts
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = PCFSoftShadowMap;
```

- [ ] **Step 3: Add a follow-target Object3D for the directional light**

After the `scene.environment` setup (after the texture loader callback
closes), add:

```ts
const lightTarget = new Object3D();
scene.add(lightTarget);

useTask(() => {
    if (target) lightTarget.position.copy(target.position);
});
```

The `Object3D` lives in the scene (not as a `<T>` element) because we
need a stable reference for `DirectionalLight.target`. `target` is the
existing `target: Group | undefined` prop already destructured at the
top of the script.

- [ ] **Step 4: Configure the DirectionalLight for shadows**

Replace the existing `<T.DirectionalLight>` element with:

```svelte
<T.DirectionalLight
    position={[60, 80, 40]}
    intensity={1.0}
    color="#ffffff"
    castShadow
    target={lightTarget}
    shadow.mapSize.width={2048}
    shadow.mapSize.height={2048}
    shadow.bias={-0.0003}
    shadow.normalBias={0.05}
    shadow.camera.near={30}
    shadow.camera.far={200}
    shadow.camera.left={-30}
    shadow.camera.right={30}
    shadow.camera.top={30}
    shadow.camera.bottom={-30}
/>
```

Threlte's `pierce` syntax (`shadow.mapSize.width={…}`) writes nested
properties on the light. The near/far/left/right/top/bottom values
size an orthographic shadow frustum that covers a 60 m × 60 m area
around the light's target (the vessel), at depths 30 m–200 m along the
light direction. Light position `[60, 80, 40]` puts the light ~110 m
from origin, so the frustum encloses the vessel + ~30 m surrounding
water.

- [ ] **Step 5: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 6: Visual verification (light moves with vessel)**

`npm run dev`, open `/viewer`, connect the sim.

The scene looks identical to before (nothing casts/receives yet). To
verify the light is properly configured, open DevTools and in the
console enter:

```js
__THRELTE__?.scene?.children
    ?.filter((c) => c.isDirectionalLight)?.[0]?.shadow?.camera?.right
```

Expected: `30`. (If `__THRELTE__` isn't exposed, skip this check —
visible regressions in later tasks will catch a misconfig.)

- [ ] **Step 7: Commit**

```bash
git add src/lib/sim/components/Scene.svelte
git commit -m "viewer: enable shadow pipeline + ortho frustum on directional light"
```

---

## Task 3: Hull casts shadow

**Files:**
- Modify: `src/lib/sim/components/Hull.svelte`

- [ ] **Step 1: Set castShadow on glTF meshes**

`Hull.svelte` renders `<T is={$gltf.scene} />` for the loaded mesh. We
walk the scene graph and set `castShadow=true` on every `Mesh` node
once the gltf store has resolved. Add `Mesh` to the `three` import at
the top (the file currently doesn't import from `three` directly, so
add the import line), then add an `$effect` after the
`const gltf = url ? useGltf(url) : null;` line:

```ts
import type { Mesh } from 'three';

$effect(() => {
    if (!gltf) return;
    const loaded = $gltf;
    if (!loaded) return;
    loaded.scene.traverse((obj) => {
        if ((obj as Mesh).isMesh) (obj as Mesh).castShadow = true;
    });
});
```

The `if (!gltf) return;` is a static check (gltf is null only when
the URL is empty, i.e. no mesh_path); the `if (!loaded) return;` is
the per-frame reactive check that handles the in-flight load.

- [ ] **Step 2: Set castShadow on the box fallback**

The procedural box fallback (`<T.Mesh>` inside the `{:else}` branch)
needs `castShadow` too. Update that element:

```svelte
<T.Mesh castShadow>
    <T.BoxGeometry args={[1.6, 0.25, 0.5]} />
    <T.MeshStandardMaterial color="#475569" roughness={0.5} metalness={0.3} />
</T.Mesh>
```

- [ ] **Step 3: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 4: Visual verification (no visible change yet)**

The shadow won't appear until the water receives it (Task 5). What
must be true now: scene still renders, no console errors mentioning
"shadow", hull is still visible at its usual position.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/Hull.svelte
git commit -m "viewer: hull glTF + box fallback cast shadows"
```

---

## Task 4: Wings cast shadow

**Files:**
- Modify: `src/lib/sim/components/Wing.svelte:230-249`

- [ ] **Step 1: Add castShadow to main mesh**

In the `<T.Group position={...}>` block at the bottom of `Wing.svelte`,
add `castShadow` to the main mesh:

```svelte
<T.Mesh geometry={built.main} material={mainMaterial} castShadow />
```

- [ ] **Step 2: Add castShadow to flap meshes**

Inside the `{#each built.flaps as flap}` block, add `castShadow` to
the flap mesh:

```svelte
<T.Mesh geometry={flap.geometry} castShadow>
    <T.MeshStandardMaterial
        color="#ea580c"
        roughness={0.4}
        metalness={0.3}
        side={2}
    />
</T.Mesh>
```

- [ ] **Step 3: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 4: Visual verification (still no visible change)**

Still no visible shadow until Task 5. Confirm: foil still renders, γ
overlay still works, flaps still hinge with servo input.

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/Wing.svelte
git commit -m "viewer: wing main + flap meshes cast shadows"
```

---

## Task 5: Water receives shadow

This is the task where the shadow becomes visible. Water tiles are
rendered from `TILE_GRID` via a `{#each}` block at the bottom of
`Water.svelte`. Adding `receiveShadow` as a Threlte prop on `<T.Mesh>`
is enough — no imperative changes needed.

**Files:**
- Modify: `src/lib/sim/components/Water.svelte:621-629`

- [ ] **Step 1: Set receiveShadow on subdivided tiles via the {#each} block**

At the bottom of `Water.svelte`, replace the existing tile loop:

```svelte
<T.Group bind:ref={group} scale={[GROUP_SCALE_XZ, 1, GROUP_SCALE_XZ]}>
    {#each TILE_GRID as tile, i (i)}
        <T.Mesh
            geometry={tileGeometry(tile.sub)}
            {material}
            position={[tile.x * TILE_SIZE, 0, tile.z * TILE_SIZE]}
            scale={[tile.scale, 1, tile.scale]}
            receiveShadow={tile.sub > 0}
        />
    {/each}
</T.Group>
```

Only the `receiveShadow={tile.sub > 0}` prop is new. Tiles with
`sub === 0` (the 8 outer-ring 3× tiles) skip shadow reception; the
center (sub=199) and 8 medium-ring (sub=99) tiles receive.

- [ ] **Step 2: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 3: Visual verification (shadow visible)**

`npm run dev`, open `/viewer`, connect the sim.

**Required checks:**
- Hull casts a visible dark shadow on the water surface.
- The shadow moves as the vessel translates.
- Foil shadows visible on the water beneath the foils.
- No bright "shadow acne" stipple pattern on wave crests near the
  shadow. (If present, increase `shadow.normalBias` from 0.05 to 0.08
  in `Scene.svelte` and re-verify.)
- The foam edge along the hull waterline is still visible.
- Underwater refraction (looking down through the water at a
  submerged foil) still works — no flat black where the water should
  be transparent.
- γ overlay on the foil still reads correctly.

**Acne / artifact recovery:**
If shadows are speckled on wave crests, the bias values may need
tuning:
- Bias too low (magnitude): acne. Move from `-0.0003` toward `-0.001`.
- Bias too high (magnitude): "peter-panning" (shadow detached from
  caster). Move back toward `-0.0001`.
- Normal-bias too low: similar acne on grazing-angle surfaces. Raise
  from `0.05` toward `0.1`.

Self-shadowing on the thin foil trailing edge: if the foil shows
dark stripes on its lit side, add `mainMaterial.shadowSide = FrontSide`
in `Wing.svelte` after the material constructor.

- [ ] **Step 4: Commit**

```bash
git add src/lib/sim/components/Water.svelte
git commit -m "viewer: water center+medium tiles receive shadows"
```

---

## Task 6: Install postprocessing package

**Files:**
- Modify: `package.json`

- [ ] **Step 1: Add the dependency**

```bash
npm install --save-dev postprocessing
```

This adds `postprocessing` (≥ 6.x) to `devDependencies`. It pulls in
three.js types compatible with our r181 install.

- [ ] **Step 2: Verify install + lockfile**

```bash
npm ls postprocessing
```

Expected: `postprocessing@6.x.y` listed. Lockfile updated.

- [ ] **Step 3: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 4: Commit**

```bash
git add package.json package-lock.json
git commit -m "deps: add postprocessing for SMAA composer"
```

---

## Task 7: Wire SMAA via EffectComposer

The `postprocessing` lib drives its own composer; we disable
Threlte's auto-render and run `composer.render(delta)` on Threlte's
`renderStage` so the prepass + main render order is preserved.

**Files:**
- Modify: `src/lib/sim/components/Scene.svelte`

- [ ] **Step 1: Import composer + SMAA effect**

At the top of `Scene.svelte`:

```ts
import { EffectComposer, EffectPass, RenderPass, SMAAEffect, SMAAPreset } from 'postprocessing';
```

- [ ] **Step 2: Build composer when renderer + camera + size are available**

`useThrelte()` already returns `renderer`, `scene`, and `size`. Add
`camera`, `autoRender`, and `renderStage` to the destructure:

```ts
const { scene, renderer, camera, autoRender, renderStage, size } = useThrelte();
```

Then, after the existing renderer config writes (tone-mapping +
shadow flags), add the composer build inside an `$effect.root` so we
own the lifecycle:

```ts
let composer: EffectComposer | undefined;

$effect(() => {
    const cam = $camera;
    if (!cam) return;
    composer = new EffectComposer(renderer);
    composer.addPass(new RenderPass(scene, cam));
    composer.addPass(new EffectPass(cam, new SMAAEffect({ preset: SMAAPreset.HIGH })));
    autoRender.set(false);
    return () => {
        composer?.dispose();
        composer = undefined;
        autoRender.set(true);
    };
});

$effect(() => {
    const s = $size;
    composer?.setSize(s.width, s.height);
});

renderStage.createTask(Symbol('viewer-smaa-composer'), (delta) => {
    composer?.render(delta);
});
```

Notes:
- `autoRender.set(false)` disables Threlte's built-in render task; our
  composer-driven render replaces it.
- The `renderStage.createTask` runs on Threlte's render stage each
  frame — same stage the default renderer used. The water's
  refraction prepass runs on its own earlier stage via `useStage`, so
  the prepass RT is populated before the composer runs.
- `composer.dispose()` on cleanup (and re-enabling `autoRender`) keeps
  hot-module-reload from leaking resources.

- [ ] **Step 3: Type-check**

Run: `npm run check`
Expected: zero errors.

- [ ] **Step 4: Visual verification (SMAA active)**

`npm run dev`, open `/viewer`, connect the sim.

**Required checks:**
- Foil silhouettes at glancing camera angles are smooth — no
  staircase aliasing on the trailing edge.
- γ overlay color bands have clean (not pixelated) boundaries.
- Hull shadow on water still visible (composer did not break shadow
  pass).
- Water foam edges along the hull waterline still visible (refraction
  prepass still works).
- Underwater refraction still works (foil visible through water).
- HUD overlays (TelemetryCard, ControlsCard, HelpCard) render
  correctly above the canvas (post-processing only affects the
  canvas content, HUD is plain DOM).
- No console errors.

**Failure modes & recovery:**
- Blank canvas → autoRender disabled but composer never rendered.
  Check `$camera` is defined when the `$effect` ran; if not, the
  composer was never built. Inspect with `console.log(composer)` in
  the effect.
- Foam missing → refraction prepass RT got clobbered. Verify the
  prepass `useStage` ran before `renderStage`; if `useStage` doesn't
  declare a `before: renderStage` relationship, add one in the
  prepass.
- Flickering between SMAA and no-SMAA → both auto-render and
  composer running. Confirm `autoRender.set(false)` actually took
  effect (the `$effect`'s teardown order matters on HMR).

- [ ] **Step 5: Commit**

```bash
git add src/lib/sim/components/Scene.svelte
git commit -m "viewer: SMAA via postprocessing composer on Threlte renderStage"
```

---

## Task 8: Final integration verification

**Files:** none modified — verification only.

- [ ] **Step 1: Fresh dev-server check on all three changes together**

`npm run dev`, open `/viewer`, connect the sim. Run through the full
checklist:

1. **Matte foil**: γ overlay reads cleanly across all camera angles,
   no specular streak.
2. **Hull shadow on water**: visible, moves with vessel, no acne on
   wave crests.
3. **Foil shadows on water**: visible beneath foils when the vessel
   is in low-flying state.
4. **SMAA**: foil silhouettes smooth; γ band boundaries clean.
5. **Refraction prepass**: foam edges around hull waterline visible;
   submerged foils visible through water surface.
6. **HUD**: TelemetryCard / ControlsCard / HelpCard render normally.
7. **Keybinds**: `F` toggles force arrows, `G` cycles panel signals.
8. **Camera**: orbit/zoom/follow still work.

- [ ] **Step 2: Check console + performance**

DevTools console: zero errors, zero shader-compile warnings (a few
"THREE.WebGLProgram: shader error" warnings during initial PMREM
compile are expected — those existed before).

Performance tab: check FPS hasn't dropped noticeably (shadow map +
SMAA together cost ~1-2 ms on a modern GPU). If FPS dropped
significantly, halve `shadow.mapSize` to 1024 and re-measure.

- [ ] **Step 3: Final commit (if any tuning needed)**

If shadow bias or map size were tuned during verification:

```bash
git add src/lib/sim/components/Scene.svelte
git commit -m "viewer: tune shadow bias / map size"
```

Otherwise skip — all the meaningful changes have been committed in
their respective tasks.

---

## Notes for the executor

- **Do not** introduce bloom, color grading, caustics, or tone-map
  overrides during this work. The whole point of this pass is that
  the foil overlay stays a truthful display.
- **Do not** turn on shadows for outer-ring water tiles — the spec
  excludes them on purpose.
- If a verification check fails and you can't recover within the
  step's documented recovery options, stop and surface the failure.
  Don't silently merge a broken visual change.
- Single-line commit messages, no body paragraphs (matches repo
  convention).
