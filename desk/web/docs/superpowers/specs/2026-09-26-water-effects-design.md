# Water Effects: Optics, Seabed, Wake / Foam, Spray — Design

Date: 2026-09-26 · Branch: `beauty` · Status: approved in conversation (sections 1–5), awaiting spec review

## Purpose

Make the viewer's water read as real water at speed — a white-water trail, strut wakes, spray,
water that is physically tinted and lets the foils read, an optional seabed — while keeping an
**inspect** setting where all of that steps aside so the controls and foils can be watched.

Inputs the user gave: their two research notes (`compass_artifact…83a2a4be…` "exact ocean
renderer", `compass_artifact…a813c5cd…` "spray and water–strut interaction"), Three.js Water Pro
as a look reference, Three-VFX as a particle reference.

## Decisions (from the conversation)

- One spec for all layers, built in order: optics → seabed → wake/foam → detail normals → spray.
- Approach **A**: in-house TSL layers (no particle library). Three-VFX considered: spray here is
  emitted per frame from contact lines computed from the boat state, which needs custom emitters in
  a young library and adds its own update loop; a small TSL compute system is simpler to own.
- Seabed: **adjustable depth** under the boat (3–30 m, default 8 m, on/off).
- Control: **master effects slider + per-effect sliders** (spray, foam/wake, clarity).
- Water colour: **physically based water types, chosen by location, overridable**.
- Wake: a **dynamic wave grid** (non-dispersive wave equation) instead of an analytic V: a moving
  source makes a V of half-angle asin(c/U), the Mach-like narrowing of strut wakes at high Froude
  number (Rabaud & Moisy 2013), and it handles turns and overlapping sources.
- The swell's parallel crests come from the simulator (fcs-sim `jonswap_components` gives all 64
  components one heading). The user will add directional spreading there later; the renderer adds
  only visual detail normals.

## Global constraints

- **The water's displacement is never changed** (surface exactness): every new layer changes
  normals, colour, roughness or draws on top — never the truth surface.
- Atmosphere sky only (Classic keeps today's water as the fallback), like the terrain and clouds.
- Each layer is independent: a layer that fails to build drops with a card note; the water stays.
- No network dependency.
- Branch `beauty`; check the branch before each commit; never stage `.gitignore`, `.mcp.json`,
  `.claude/`, `.ignore`. Commit trailer as in the session.
- Restart the dev server before every visual check.

## Architecture

```
src/lib/waves/surface.ts          wave function (TSL) shared by water, particles, seabed caustics
src/lib/sim/effects/
  levels.ts                        effective levels from the store (pure)
  waterTypes.ts                    water type table + auto selection (pure)
  emitters.ts                      surface-piercing parts → contact points, flow, rates (pure + CPU)
  wakeField.ts                     wake + foam grid (compute, world-locked toroidal)
  detailNormals.ts                 multi-direction ripple normals (TSL)
  spray.ts                         particle buffers, spawn/update compute, render material
  seabed.ts                        floor mesh + material (sand / algae / rock, caustics)
  WaterEffects.ts                  owns the above per frame; disposed on unmount
src/lib/sim/components/WaterEffects.svelte   thin component (useTask before the render stage)
```

- **Wave function extraction.** `Water.svelte`'s inline `waveSurface` (the Airy sum under the
  sea's envelopes, from its uniforms) moves to `waves/surface.ts` as a factory over the same
  uniforms, returning the height (and its derivatives where the water needs them). The water uses
  it unchanged (same nodes, same result); compute kernels call it for surface kills; `sea.ts`
  `elevation()` stays the CPU twin.
- `WaterEffects` is mounted with the water under the Atmosphere sky; it reads the vessel's meshes
  (from the Robot component's scene), the pose tracker (position, velocity; angular velocity from
  frame-to-frame rotation), the sea store, the effects store and the render quality.
- The water material gets new inputs through module uniforms/nodes (wake normal, foam, water
  type), keeping `Water.svelte`'s displacement path untouched.

## Layers

### 1. Water optics and water types

- Water types: per-channel attenuation σ (m⁻¹, absorption + scattering) and a body (scatter)
  colour: **clear ocean** (Jerlov I–II: deep blue, very clear), **coastal** (Jerlov 3C: green-
  blue, murkier), **alpine lake** (Lake Geneva cyan-green). Values tuned from the Jerlov / Pope &
  Fry tables so foils 0.3–1 m deep read clearly in ocean and lake at default clarity.
- Auto: location preset → type (lake-geneva → lake, mediterranean → ocean, north-sea → coastal,
  custom → ocean). Chips override (Auto / Ocean / Coastal / Lake).
- Clarity slider divides σ (0.25×–2× visibility). Effective clarity blends toward the type's
  clearest (σ × 0.3) as the master level drops (inspect = clearest).
- Refraction (Atmosphere branch of the water colour): transmitted =
  `scene(uv′) · e^(−σ·d) + body · (1 − e^(−σ·d))`, `d` the water thickness along the view from the
  refraction prepass depth (as today's depth blend computes it). No geometry below (deep water):
  body colour. The leak guard (refract only real geometry behind the water) and the hull edge foam
  stay. Classic keeps the Godot constants.

### 2. Seabed

- A floor mesh at `y = −depth` under the boat: ~300 m square, a few rings coarser outward, origin
  snapped to its cell size (no swimming), alpha/colour fading to the water body colour at its edge.
- Drawn in the normal scene (so the water's refraction prepass — scene without water — sees it).
- Material: procedural (TSL noise, fbm) patches of rippled sand, green-brown algae and darker rock,
  blended softly ("less defined"); roughness 1; lit by the sun and sky like the scene.
- Caustics: an animated caustic pattern (layered voronoi) projected along the sun, strength ∝ sea
  state and sun elevation, × the cloud shadow at that point.
- Settings: on/off (default on), depth 3–30 m (default 8 m). The water's absorption hides a deep
  floor or one seen through murky water — no special case.
- Terrain: the terrain's lake bed stays discarded under the water; the seabed only covers the
  boat's surroundings.

### 3. Wake and foam grid

- One world-locked grid around the boat, toroidal addressing (cells that scroll in at the leading
  edge are cleared). Medium/High: 1024² at 0.15 m (≈ 154 m); Low: 512² at 0.3 m, foam only.
- Channels: wake height `h`, previous `h⁻` (ping-pong), foam `f`.
- Wake: `h⁺ = (2h − h⁻ + (c·dt/dx)²·∇²h)·damp`, sub-stepped so `c·dt/dx < 0.5`; `c` tuned so the
  V half-angle asin(c/U) is ≈ 20° at 8 m/s, ≈ 11° at 15 m/s; sources: each emitter's contact
  point stamps a small displacement (∝ thickness × speed, × level) along its path since last step.
- Foam: injected along each contact line (width ∝ thickness, strength ∝ Chapman rate) and by spray
  impacts; decays `f ← f·e^(−dt/τ)`, τ = 3–6 s by level; slight diffusion.
- Water shader (Atmosphere): wake → normal tilt only (∇h), faded at the grid edge; foam → albedo
  and roughness through a scrolling foam noise, faded with distance.
- Level 0 (or inspect): the grid is not updated or sampled (no cost).

### 4. Detail normals

- Two scrolling ripple layers of ~5 components each, directions spread widely (crossing angles
  40–70°) so straight lines break up; strength ∝ foam/wake level × sea state; faded with distance
  by the water's existing ripple fade. Normals only.

### 5. Spray

- **Emitters (CPU, per frame).** Surface-piercing parts are found geometrically: each vessel mesh
  (not the hull while it clears the water) whose world bounds span the local surface. Per mesh,
  once: principal axes from its geometry (span = longest, then chord, then thickness) and extents.
  Per frame: the waterline point along the span by bisection on `elevation()`; flow speed at that
  point from boat velocity + ω × r, its chordwise part `U_c`, leeway α; chord Froude
  `Fr_c = U_c/√(g·c)`. The hull becomes an emitter only while it touches (chine points).
- **Rate.** Chapman: `ṁ ∝ (t/c)·Fr_c·ρ·U_c·t²`, ramped in over `Fr_c` 1–3, × spray level; spawn
  count = `ṁ·dt / m_rep` with the fractional remainder carried per emitter.
- **Buffers.** One fixed particle buffer by quality (Low 0, Medium 16k, High 48k); each emitter
  owns a ring of slots; spawning is deterministic (hash of emitter, tick, slot), no atomics.
- **Launch.** Relative speed ≈ 0.8 U_c; direction up/aft at 20° ± 6° above the local waterplane,
  splay ±10° biased to the pressure side by α; positions along the wetted band from the waterline to
  ≈ ½ chord above it, weighted to the lower part; world velocity = strut point velocity + launch.
- **Update (one compute pass).** Gravity, quadratic drag (droplets fall, mist lingers) relative to
  the apparent wind; kill on the exact surface (shared wave function) → deposit foam into the grid.
- **Classes.** Droplets (~85%): velocity-stretched billboards, ≥ 1.5 px; mist (~15%): large soft
  low-alpha sprites.
- **Shading.** Two-term Henyey–Greenstein phase (g ≈ 0.8 forward + small back lobe) × sun, sky
  ambient, a Fresnel glint on large drops; premultiplied blending, no depth write, no sorting;
  faded near the local surface height (no hard line).
- Level 0 (or inspect): passes skipped. Level scales the rate and the mist size.
- **Out of scope:** sheet ribbons (a dense droplet band near the strut stands in), lens droplets,
  ventilation, spray shadows, underwater views.

## Controls

Environment card, "water & effects" group (Atmosphere):

| Control | Range / values | Default |
|---|---|---|
| effects (master) | 0 inspect … 1 realistic | 1 |
| spray | 0 … 1 | 1 |
| foam & wake (incl. detail normals) | 0 … 1 | 1 |
| clarity | 0.25× … 2× | 1× |
| seabed | on / off, depth 3 … 30 m | on, 8 m |
| water type | Auto / Ocean / Coastal / Lake | Auto |

Effective level = master × the effect's slider; clarity blends toward the clearest as master drops.
Persisted in the environment store (validated like its other fields).

## Quality and performance

- Low: optics + seabed, foam-only grid 512², no spray. Medium: grid 1024², spray 16k. High: grid
  1024² + finer foam noise, spray 48k.
- Target on High: ≤ 1.5 ms GPU extra; measured per step with the frame-time probe.

## Error handling

- Each compute pass / material build is guarded; a failure drops that layer (card note), the rest
  continues; the water never depends on a layer being present.
- Missing or empty sea data (calm): wake and foam still work (flat surface); spray rates follow the
  boat speed only.

## Testing

- Unit (vitest, pure logic): waterline bisection vs `elevation()`; principal axes of a box mesh;
  Chapman rate scaling and the Froude ramp; level mixing (master × effect, clarity blend); water
  type auto selection; toroidal grid addressing / leading-edge clearing; emitter ring slot
  allocation; store parsing of the new fields.
- The wave function extraction: the water's output unchanged (same nodes; visual A/B).
- Visual checks (screenshots) at each step: calm and swell, slow and foiling, each quality level,
  inspect vs realistic; frame time per quality.

## Build order

1. Wave function extraction (no visual change).
2. Effects store + card controls + level mixing.
3. Water optics + water types.
4. Seabed.
5. Wake + foam grid (and the water's use of it).
6. Detail normals.
7. Spray (emitters, compute, rendering, foam deposit).

Each step works on its own and is committed.
