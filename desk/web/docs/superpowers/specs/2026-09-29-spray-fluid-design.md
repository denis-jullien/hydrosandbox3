# Spray v4: Particle Fluid (Particles4All PBF) — Design

Date: 2026-09-29 · Branch: `beauty` · Status: proposed (from the spike `spike-fluid`, user: "A, keep
going", eFoil reference photos) · Replaces the v3 parcels and the sheet mesh.

## Purpose

The v3 parcels read as "white fumes" (a scattering medium). Strut spray is liquid: an inline sheet
leaving each strut's trailing edge (the rooster tail), low, translucent near the strut, tearing into
ligaments and glinting drops, falling back — and on this boat, whose hull rides ≈ 0.15 m above the
water, largely deflected by the hull bottom and squeezed out sideways. A real particle fluid gives
that behaviour; screen-space fluid rendering makes it look like water.

## Decisions (validated in the spike)

- **Solver: Position Based Fluids from Particles4All** (matsuoka-601, MIT — vendored with its licence),
  raw WebGPU compute on three's device (`renderer.backend.device`): counting-sort neighbour search,
  density constraint (C ≥ 0, relative ε, ω 1.03), XSPH, Akinci 2013 surface tension, anisotropic
  kernels (Yu & Turk). Dense MLS-MPM was rejected (the spray volume is mostly air: ~720k cells for 4k
  particles, 32 ms); TSL ports hit code-generation limits (uint atomics, bit ops in nested scopes).
- **Open air, not a box:** a hashed cell table (2^18) instead of the dense grid; dead particles sort
  into a last bucket, so the free slots are the contiguous tail the emitter writes into.
- **Positions relative to an anchor** near the boat (32 m cells, shifted on the GPU): float32 cannot
  hold a 1 ms step's displacement ~100 km from the world origin.
- **Emission by sheet area, not mass:** a 0.6 mm and a 5 mm sheet look alike at 5 m; the sheet is a
  regular lattice at 1.25·d (Particles4All's hose: random placement makes close pairs that explode),
  laid out along the trailing edge's path (edge + (v − v_strut)·τ), from the edge itself (no gap),
  one inline sheet per strut (launch horizontal at the waterline → 28° at the top of the band, ±3° spread), 2 layers at ×1, more with
  intensity ×.
- **Hull contact:** our 2.5D hull map projected in the position solve; the push is recorded and not
  turned into velocity (v = Δx/dt would fling the water), the velocity into the hull removed (FleX
  style), a deep push absorbs the water.
- **Landing:** particles die on the real wave surface (our Airy sum ported to WGSL) and feed the wake
  grid's foam and rain-ripple deposit buffers.
- **Rendering in TSL:** ellipsoid depth splats (ray–ellipsoid, anchor-relative, rays from the screen
  position), Particles4All's narrow-range filter (separable, twice), thickness = ellipsoid chord +
  aeration share, composited in the render pipeline before tone mapping with the scene camera's
  matrices (the pipeline pass's `camera*` nodes are its quad camera): Fresnel, takram sun / sky
  illuminance (reflection, glint, aerated white), screen-space refraction, Beer–Lambert, hidden behind
  the scene (hull).

## Scope

- New: `effects/fluid/p4a/{sim,wgsl}.ts` + `LICENSE-Particles4All`, `effects/fluid/fluid.ts` (the
  wrapper: anchor, emitters, waves, hull, deposits), `effects/fluid/surface.ts` (splat, filter,
  composite), `sheet.ts` launch profiles (`FAN_LAUNCH`, `INLINE_LAUNCH`).
- Changed: `WaterEffects.svelte` (the fluid replaces the parcel spray and the sheet mesh),
  `RenderPipeline.svelte` (fluid composite hook), `webgpu.ts` (no new limits needed: ≤ 8 storage
  buffers per kernel).
- Removed: `spray.ts`, `sprayGrid.ts`, `sheetMesh.ts` and their tests (parcels / sheet mesh);
  `parcels.ts` keeps what the fluid still uses (Weber etc. are dropped with the parcels).
- Kept: emitters, histories / spawn grids, hull map, wake grid (foam, ripples), rain ripples, levels,
  intensity ×.

## Budgets and controls

- Particles by quality: Low none, Medium 16k, High 65k; intensity × adds layers (≤ 6).
- Level 0 (inspect / spray off): no step, nothing drawn. Each part guarded: a failure drops the fluid
  with a card note.
- Measured in the spike: ≈ +1.5–2 ms per frame for 6k–32k particles (×1–×10).

## Testing

- Unit: lattice calibration (mass, rest denominator), emitter table packing and counts (area,
  layers, one inline sheet), anchor shifts, launch profiles, wave height CPU/GPU parity data (the WGSL
  mirrors `waterHeight`), hull push bookkeeping (pure mirror), deposit amounts.
- Visual: side / top / close views at ×1 / ×10 against the eFoil and Overboat photos; inspect → none;
  frame time on High.
