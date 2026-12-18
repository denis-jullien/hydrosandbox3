# Spectral Wake: Linear Dispersive Free Surface Around the Vessel — Design

Date: 2026-09-27 · Branch: `beauty` · Status: proposed (user: "do A", "2", sections 1–3 "ok") ·
Replaces the wake grid's wave equation (`wakeField.ts` heights and slopes); its foam stays.
First of three pieces: this solver + surface displacement; then the strut furrow and local features;
then a foam rebuild (each its own spec).

## Purpose

The current wake is a non-dispersive wave equation (`WAKE_SPEED` 3 m/s, V half-angle asin(c/U):
22° at 8 m/s, 11.5° at 15 m/s instead of Kelvin's 19.47°), forced by clamping the height at the
struts, shown as normals only. It cannot make a Kelvin wake, nor the unsteady wakes of take-off,
turns and heave — the cases a flight-control viewer cares about. A linear potential-flow solver in
wavenumber space gets them right at a similar cost, forced by the loads the simulator already
streams, and deforms the surface (small on foils — a few cm — but it shapes reflections and
silhouettes; hull-borne it is large).

References: the user's research note (linear dispersive solver, e^{−kh} depth attenuation, Strang
kicks, spectral shift, sponge, two bands); Tessendorf, "eWave: Using an Exponential Solver on the
iWave Problem" (2014); Canabal et al., "Dispersion Kernels for Water Wave Simulation" (2016); the
eFoil photos (a narrow dark furrow behind the mast, a faint broad disturbance; the foiling boat of
the tow photo barely marks the water); FFT from Poseidon (owenyuwono/poseidon, MIT, itself from
gasgiant/FFT-Ocean, MIT).

## Decisions

- **Viewer-owned, visual (option A).** The viewer runs the solver; the rendered surface becomes
  sea + wake. The surface-exactness rule of the earlier specs (height near the vessel = the
  `/fcs/waves` elevation) becomes a toggle: **exact surface** removes the wake from the displacement
  and from the spray's contact and landing, keeping its slopes (the old "shading only near the
  vessel"). The solver's inputs are the simulator's own (per-panel Γ, panel geometry, pose), so the
  simulator can own the same solver later without a redesign.
- **Two spectral bands** (research note): a broad band for foil troughs and Kelvin waves, a strut
  band for the strut V, the forcing split between them by a smooth partition of unity in k (the sum
  is exact, nothing counted twice). Rejected: one 512² band at 0.3 m (the strut V, λ ≈ 0.2 m,
  unresolved; wake cut ~75 m behind); a steady Kelvin texture for the broad band (wrong in take-off,
  turns, heave).
- **A fine water tile around the boat (option 2):** ≈ 20 m at 8 cm vertex spacing, snapped to its
  vertex grid (no shimmer as the boat moves), so the strut band displaces the surface where the
  furrow will sit; the 0.30 m tiles show it as normals only.
- **FFT: Poseidon's TSL butterfly FFT**, vendored with its MIT notice, extended with the forward
  transform (un-conjugated twiddles) and two complex fields packed per vec4 (one batched pass for
  η and its gradients).

## Architecture

New module `src/lib/sim/effects/wake/`:

- `fft.ts` — the vendored FFT (inverse + forward, vec4-packed pairs), with its start-up self-test
  (known spectra → analytic results, both directions).
- `band.ts` — one solver band: state (η̂, φ̂) per mode in a storage buffer; per substep one kernel
  over all modes (forcing kick, rotation, damping, spectral shift); every 3 steps the sponge; per
  frame the output inverse FFT → a half-float storage texture (η, ∂η/∂x, ∂η/∂z).
- `forcing.ts` — pure: forcing elements from the telemetry and geometry (below); the band split
  weights; the hull draft raster.
- `reference.ts` — a CPU copy of the band maths on small grids (a plain radix-2 FFT) for the tests.
- `wake.ts` — the owner: bands per quality, telemetry subscription (Γ, panels), per-frame step,
  anchors, the textures and uniforms the water material and the spray sample, readback of the wake
  height at the struts, dispose.

Integration:

- `Water.svelte`: displacement = sea + broad band everywhere + strut band on the fine tile; normals
  add both bands' gradients (strut band as normals on the coarse tiles); the coarse tiles discard
  fragments inside the fine tile; the fine tile has a skirt at its edge (hides the seam); the old
  wake-grid slope tilt is removed (the foam channel stays).
- `wakeField.ts`: the wave equation goes (h, h⁻, courant substeps, emitter stirring, `WAKE_SPEED`,
  the slope output); foam stamping, decay and the spray deposits stay.
- Spray (`fluid/p4a`): landing on sea + wake (the WGSL samples the band textures); the CPU waterline
  contact (`emitters.ts`) adds the wake height at each strut read back asynchronously (one frame
  late). The hull map and the forcing use the sea only (no feedback).
- Viewer options: an **exact surface** toggle.
- README: the surface sentence becomes "sea + wake; the exact-surface toggle shows the simulator's
  sea alone".

| Quality | Broad band | Strut band | Fine tile |
|---|---|---|---|
| Low | 256² at 1 m | — | — |
| Medium | 256² at 1 m | 256² at 6 cm (15.4 m) | 20 m at 8 cm |
| High | 256² at 1 m | 512² at 4 cm (20.5 m) | 20 m at 8 cm |

The broad band places the boat a quarter of the box from its forward edge (most of the box astern);
the strut band centres it.

## Physics

- **Dispersion:** ω² = g·k·tanh(k·d); d the scene's water depth where the seabed layer knows it,
  else deep water (tanh → 1).
- **Substep (Strang):** half kick (η̂ += ½dt·Q̂, φ̂ −= ½dt·P̂/ρ) → exact rotation of (η̂, φ̂) by ω·dt
  (η̂′ = η̂·cos + a·φ̂·sin, φ̂′ = φ̂·cos − η̂·sin/a, a = k·tanh(kd)/ω; the k = 0 mode held) → half kick →
  damping e^{−γ(k)·dt}, γ = 0.02 s⁻¹ + 2 s⁻¹·(k/k_max)⁴ (k_max the band's Nyquist wavenumber: grid
  noise near the shortest wavelength dies within a second). Substeps n = ⌈U·dt / (σ_min/2)⌉, 1…4 per band per frame.
- **Following the boat:** grids aligned with the world axes (never rotated: turns are natural);
  each frame the spectrum is multiplied by e^{ik·Δ} for the boat's move Δ (exact, sub-cell); origins
  held relative to an anchor in f64 on the CPU (precise ~100 km out).
- **Sponge:** every 3 steps, inverse FFT of the packed (η + iφ), multiply by a mask falling smoothly
  to 0 over the outer 10% ring, forward FFT, unpack (η̂(k) = (Z(k) + Z̄(−k))/2, φ̂(k) = (Z(k) − Z̄(−k))/2i).
- **Band split:** weights w_b(k) + w_s(k) = 1 with a smooth transition around k = 2 rad/m (λ ≈ 3 m,
  1.6 → 2.4 rad/m); each band's forcing is multiplied by its weight.
- **Forcing element j** (position x_j relative to the band origin, depth h_j ≥ 0, footprint σ_j,
  strength S_j): F̂_j(k) = S_j · e^{−k·h_j} · e^{−k²σ_j²/2} · e^{−i k·x_j}, scaled so the inverse
  FFT returns metres (pinned by the 2D vortex test). Elements capped at 64 per band.
  - **Foil lift — pressure load (P):** one element per lifting-line panel: S = ρ·U·Γ·Δs × the up
    component of the lift direction (upward lift pushes the water down: a trough); h = the control
    point's depth below the sea; σ = ½·max(chord, Δs); Γ (20 Hz) held between updates, faded out
    when older than 0.5 s. Panel geometry (`/fcs/panels`: control points, bound-vortex ends, chords,
    spans, link names) is in the vessel frame, posed per frame.
  - **Strut thickness — volume source (Q):** per strut (the effects layer's detected emitters),
    4 depth samples from the waterline to the foil junction; a source Q = U·t·Δz at the leading edge
    and a sink −Q at the trailing edge, attenuated by e^{−k·z}; σ = max(t, band cell); coefficient 1
    (pinned by the strut test).
  - **Hull — pressure patch (P):** p = ρ·g·T(x, z), draft T = max(0, sea − hull bottom) from the
    160² hull height map and the pose, rasterised on each band's grid, forward-FFT'd, split by the
    band weights; skipped entirely when T = 0 everywhere (foilborne).
- **Output per frame and band:** one batched inverse FFT of the packed pairs (η̂ + i·ik_x·η̂,
  ik_z·η̂) → η, ∂η/∂x, ∂η/∂z → half-float texture. Samplers use coordinates relative to the band
  origin (f64 offsets from the CPU, small f32 on the GPU): no jitter at the 4 cm scale.

## Testing

Vitest on `reference.ts` and `forcing.ts`:

1. A free mode oscillates at ω(k); energy conserved with the damping off.
2. The spectral shift equals the translated field (sub-cell included).
3. The band weights sum to 1 at every k; the two bands' forcing sums to the unsplit forcing.
4. 2D vortex: a spanwise-uniform lifting element towed at U, depth h — downstream amplitude
   ≈ (2Γ/U)·e^{−k₀h} (k₀ = g/U²) within 15 %, wavelength 2πU²/g within 5 %.
5. Kelvin: a towed surface pressure point — cusp half-angle 19.47° ± 1.5°.
6. Strut: the V narrows as the chord Froude number rises (the source coefficient pinned here).
7. Forcing builders: Γ + panels → positions, depths, trough sign; hull draft → zero pressure when
   foilborne; strut source/sink pairs; stale Γ fades.
8. Sampling offsets precise 100 km from the origin.

GPU: the FFT self-test at start-up (both directions); a failure drops the wake layer. Visual
acceptance: ×1 cruise, take-off, a turn, and the exact-surface toggle, against the references.

## Performance

GPU per frame: ≈ 1 ms High, 0.4 ms Medium, 0.2 ms Low, measured with a `?wakeprof` per-pass
timestamp profiler (as `?fluidprof`). Per substep one kernel over the modes; the sponge every 3
steps; one output inverse FFT per frame; idle skip when the boat is stopped and the field has
decayed. The fine tile is ≈ 62k vertices.

## Failure handling

- GPU limits checked, construction inside a validation error scope (the spray's `checkDevice` /
  `withValidation`); any failure drops the wake layer only — the plain sea stays.
- No Γ or panels (an older simulator): foil forcing omitted, logged once; struts and hull still work.
- A teleport or pose jump, or a new simulator epoch: the state is cleared (no shift across a jump).
- A quality change rebuilds the bands and the fine tile.
- The foam & wake level at 0: nothing runs. The exact-surface toggle: no displacement, slopes kept.

## Out of scope (later pieces)

- The strut furrow and local nonlinear features (leading-edge run-up hump, ventilated trough, the
  turbulent trail and its roughness).
- The foam rebuild (world-fixed foam fed by the trail, spray landings and breaking crests; spreading,
  decay, bubble texture).
- Simulator ownership (the same solver in fcs-sandbox2 so sensors and the rear foil see the wake).
