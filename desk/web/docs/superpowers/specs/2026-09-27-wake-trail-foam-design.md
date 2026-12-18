# Wake Trail & Foam: the Strut Furrow, Bubble Lines, Splash Foam and Breaking — Design

Date: 2026-09-27 · Branch: `beauty` · Status: proposed (user: "do both" — pieces (b) and (c) of the
wake work in one spec; scope "B" (foilborne and hull-borne); trail representation "1" (one finer
world-fixed grid); "could the spray particles have an impact on the water?" — yes) · Follows
`2026-09-27-spectral-wake-design.md` (the linear solver, piece (a), done).

## Purpose

The eFoil photos' dominant wake feature is not a wave: behind each mast a narrow dark furrow
(20–50 cm wide, tens of metres long) — turbulent, rough water that reflects less sky — with a thin
white bubble line down its middle; where the spray falls back, white water; hull-borne (the tow
boat), a broad white turbulent wash. Linear wave theory (the spectral wake) cannot make these. The
current foam grid stamps a blob at each piercing point, decays it in place, and draws it through a
noise threshold: blotches and a flat stripe. The spray's landings add foam at 0.03 per kg per m²
and normal-only rain ripples within 40 m: invisible. This spec replaces all of it with one
world-fixed trail layer and makes the landings force the wave solver.

References: the user's photos (r1–r4); the research note's local features (run-up, ventilated
trough, turbulent trail); Poseidon (owenyuwono/poseidon, MIT) — its foam accumulator (inject → decay
→ tent-blur spread, area compensation, `src/ocean/maps.js`), its CPU-baked tiling detail texture
(cellular holes + fbm, `src/ocean/detailTexture.js`) and `docs/foam-research.md` (lifecycle,
measured decay, lace microstructure, foam shading).

## Decisions

- **Scope B:** foilborne (furrows, bubble lines, splash foam) and hull-borne (wash, breaking crests).
- **One world-fixed trail grid** (the foam grid's successor): toroidal addressing — the window slides
  with the boat and reuses the cells falling off astern, so it runs indefinitely at constant memory;
  the window is offset astern (the boat a quarter from its forward edge, along the smoothed heading).
- **State per cell: T (turbulence), F (surface foam), B (sub-surface bubbles), R (landing ripple
  intensity)** — one vec4 (f32 state, half-float display). F's "age" (fresh → residual albedo, stage
  A → B lifetime) is driven by its level, as the current measured optics already do: no age channel.
- **Poseidon reused, vendored with its MIT notice:** the accumulator dynamics (4-tap tent blur blended
  at w = s·dt, capped at 0.3; decay with a lifetime floor; an injection cap; area compensation) and the
  detail-texture baker.
- **Landings force the solver:** a momentum deposit grid on the strut band → a pressure impulse each
  frame (forward FFT) → splash rings and a rough landing patch from the wave physics.
- **Capillarity** in the dispersion: ω² = (g·k + σ·k³/ρ)·tanh(k·d), σ = 0.072 N/m.
- **Retired:** the old foam model (the contact capsule `contactFoam` / `contactRadius`, decay in place,
  no spread); its noise-threshold rendering (`Water.svelte`'s `gridFoam`); the Godot depth-edge foam
  under the Atmosphere sky (kept under Classic, which this work does not touch); the separate ripple
  texture (R moves into the trail texture). Kept: the toroidal addressing, the spray's atomic
  deposits, the measured foam optics (`foamOptics.ts`), the rain-ripple normals (now read from R).

## Architecture

- `src/lib/sim/effects/trail/` (new):
  - `params.ts` — the constants below.
  - `reference.ts` — a CPU copy of one trail step (small grids) for the tests.
  - `sources.ts` — pure: strut stamps (furrow width, centreline), hull-wash test, breaking injection,
    landing deposits; the window origin (astern offset) and the f64 lookup offsets.
  - `detailTexture.ts` — Poseidon's baker (vendored): a seamless tiling RGBA8 texture (R coarse
    cellular, G finer cellular, B low-frequency fbm, A higher-frequency fbm).
  - `trailField.ts` — the GPU grid (TSL): state ping-pong, one kernel per frame (clear entered cells,
    stamp sources, add landing deposits, add breaking and wash, decay, tent-blur spread, write the
    display texture), replacing `wakeField.ts` (deleted with its tests; `wakeStamp.test.ts`'s landing
    helpers move to `sources.ts`).
- `wake/band.ts` — the output gains the fold measure in its free channel; the strut band gains a
  splash-deposit buffer, its raster + forward FFT into the forcing; `modeTable` gains capillarity.
- `fluid/p4a` — the finalize kernel adds each landing's vertical momentum to the strut band's splash
  deposits (band-relative cell, the existing `wakeB1` slot), one more storage binding (10).
- `waterHooks.ts` — the trail texture + uniforms (window origin f64 offset, cell size, N, on) replace
  the wake and ripple textures; the detail texture.
- `Water.svelte` — the furrow depth (fine tile), roughness and normal noise, bubbles, textured foam;
  the depth-edge foam gated to Classic.
- `WaterEffects.svelte` — builds the trail field per quality, feeds it (emitters, hull, the bands'
  fold, the spray's deposits), guarded.

| Quality | Trail grid | Window | Furrow depth | Splash forcing |
|---|---|---|---|---|
| Low | 1024² at 15 cm | 154 m | — (roughness, foam, bubbles) | — (no strut band) |
| Medium | 1024² at 7.5 cm | 77 m | fine tile | strut band 256² |
| High | 2048² at 5 cm | 102 m | fine tile | strut band 512² |

## Sources (stamped each frame, world-fixed)

1. **Struts** (each emitter, along its trailing-edge segment from last frame's point to this frame's):
   - T = max(T, g_T(d)·min(1, U/4)), g_T a Gaussian across the path of full width
     W = clamp(0.2 m + 2·t·U/5, 0.2 m, 0.5 m) (t thickness, U flow speed): the furrow, none at rest;
   - B = max(B, g_B(d)·b), width t + 0.03 m, b = 1 when the strut sprays (`sprayRate` > 0), else 0.4:
     the bubble line.
2. **Spray landings** (the existing atomic deposits, kg per cell): F += 0.3·m/area (was 0.03: the
   fall-back zone whitens), B += 0.6·m/area; R as today (the rain-ripple intensity).
3. **Breaking crests:** the bands' fold measure f = IFFT(|k|·η̂) (a·k·cos for a sine: the steepness)
   summed over both bands, sampled at the cell: F += 5·max(0, f − 0.3)·dt.
4. **Hull wash** (only while `hullWet`): cells whose posed hull bottom lies below the sea get
   T = max(T, min(1, U/3)) and F += 2·min(1, U/3)·dt (the churned water trails behind the hull).

## Dynamics (per cell, after the sources)

- **Decay:** T with τ = 20 s; B with τ = 3 s; F with τ(F) = 2 s + 8 s·(1 − smoothstep(0.1, 0.6, F)) —
  dense crest foam (stage A) fades in seconds, the lace it leaves (stage B) lasts ≈ 5× longer
  (Poseidon's research); R as today (τ = 0.15 s). Lifetime floor 10⁻³ s (Poseidon's TAU_FLOOR).
- **Spread:** Poseidon's 4-tap tent (±0.5 texel diagonals, second moment 0.5 texel²) blended at
  w = 2·D·dt / (0.5·dx²), capped at 0.3: a physical diffusion D independent of the cell size and the
  frame rate — D_T = 0.01 m²/s (the furrow widens to σ ≈ 0.6 m over its 20 s), D_F = 0.004,
  D_B = 0.002, D_R = 0.
- **Caps:** F ≤ 8 (Poseidon's FOAM_F_MAX); T, B ≤ 1.
- **Area compensation:** a gain on injected F so that blurring conserves the rendered white area, not
  only the integral — re-measured for this spec's render threshold (Poseidon's 1.048 was measured for
  its own shader).
- **Window:** cells entering the window are cleared; a window jump (teleport, the level back from 0
  far away) clears the grid; the display is faded over the outer 8 % of the window (no hard cut).

## Splash forcing (the strut band)

Each landing adds m·|v_y| (its vertical momentum, N·s) to its strut-band cell (atomic u32, × 10⁶).
Each frame the band reads and clears the buffer into a pressure impulse I = dep·10⁻⁶ / dx² (N·s/m²),
forward-FFTs it and adds I/Δt_frame to the frame's pressure forcing (split-weighted as the hull
patch). Capillarity enters `modeTable` (ω² = K·(g + σ·k²/ρ), K = k·tanh(k·d)); the rotation's a = K/ω
and the energy ½(g + σk²/ρ)|η̂|² + ½K|φ̂|² follow.

## Rendering (`Water.svelte`, Atmosphere sky)

- **Furrow depth:** −0.03 m·T added to the displacement on the fine tile (hidden by the exact-surface
  toggle, like the wake's heights).
- **Run-up hump:** at each strut's leading edge a Gaussian bump of height min(U²/2g, 0.5·chord)
  (Chapman: the sheet climbs about half a chord) and σ = chord/2, on the fine tile, from a uniform
  array of ≤ 8 struts (position, height, σ) the effects layer fills each frame; hidden by the
  exact-surface toggle.
- **Furrow darkness:** roughness + 0.35·T and a normal tilt 0.15·T from the detail texture's fbm (A):
  the sky's mirror blurs — the dark stripe of the photos.
- **Bubbles:** the body colour towards the turquoise bubble tint by B, a white core where B > 0.6.
- **Foam:** F·gain as an opacity pulling the detail texture's cellular holes (R, G) and streaks (B);
  albedo fresh → residual with the F level (`foamOptics.ts`).
- **Samplers:** the trail texture takes the wake texture's slot, the ripple texture is retired (R),
  the detail texture takes its slot: the fragment stage stays at 16.

## Testing

Vitest on `trail/reference.ts`, `trail/sources.ts`, `trail/detailTexture.ts` and the band additions:

1. Decay: T, B at their τ; F's two-stage lifetime (2 s dense, 10 s thin).
2. Spread: the tent blend conserves Σ T (without decay), its variance grows at 2·D per second at any
   frame rate and cell size, the 0.3 cap holds.
3. Area compensation: a test patch's area above the render threshold after 10 s of spread stays within
   10 % of its injected area (the gain calibrated here).
4. Window: the astern offset follows the smoothed heading; entered cells cleared; a jump clears; the
   lookup offsets are exact 100 km out.
5. Sources: the furrow width W(t, U) and its fade at rest; B on the centreline, stronger when spraying;
   hull wash only when wet; breaking zero below f = 0.3, growing above; landing deposits' scaling; the
   run-up height min(U²/2g, 0.5·chord).
6. Band additions: the fold measure of a sine is a·k·cos; the capillary ω matches √((gk + σk³/ρ)·k)
   in deep water; a single splash impulse radiates rings at the capillary-gravity group velocity.
7. Detail texture: seamless (opposite edges match), channels in range.

GPU: the `?wakeprof` probe reads back the trail state (max, NaN) and the band's splash deposit.
Acceptance: cruise against r1–r3 (the furrow, the bubble line), the fall-back zone against r2, splash
rings at the struts; hull wash / breaking when the simulator goes hull-borne during the shots (their
tests cover them otherwise).

## Performance

GPU per frame on top of today: ≈ +0.8 ms High, +0.4 Medium, +0.2 Low (the frame-time A/B, foam &
wake on / off). GPU memory on High ≈ 200 MB (the 2048² state ping-pong 2 × 64 MB, the display 32 MB,
the deposits).

## Failure handling

- Guarded: a trail failure drops the foam and furrow (the water stays); no splash deposits → the
  solver runs without them.
- Foam & wake level 0: nothing runs; back from 0 the window jump clears.
- A teleport: the window jumps, cleared. A quality change rebuilds the grid.
- The spray's landing kernel binds 10 storage buffers (the viewer asks for 10; its device check rises
  to 10).

## Out of scope

Advection by wind or currents and Langmuir windrows (the water is still); simulator ownership of
any of this.
