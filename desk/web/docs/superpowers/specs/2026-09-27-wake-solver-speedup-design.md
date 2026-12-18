# Wake Solver Speed-up and a Finer Strut Band — Design

Date: 2026-09-27 · Branch: `beauty` · Status: proposed (user: "b first" — the solver before the wake
look; High "2048² at 2 cm, 41 m"; the FFT approach 1, our own workgroup-memory FFT, after reading
rayan-syed/wgpu-fft; sections 1–3 "ok") · Follows `2026-09-27-spectral-wake-design.md` (the solver)
and `2026-09-27-wake-trail-foam-design.md` (the trail). Piece B of two; piece A (the wake look:
shader ripples in the furrow, less white, the fine tile aft) follows in its own spec.

## Purpose

The eFoil photos' dark furrow (r1) is surface shape and light: a 20–50 cm strip of short steep
waves behind the mast, tens of metres long. The spectral wake already computes the strut's V (the
readback of the strut band's slopes shows two narrow lines behind the struts, slopes 0.05–0.13), and
the water shader lights every pixel from it — but at 4 cm cells the lines are 1–3 cells wide (no
ripples inside), they end at the box ≈ 13 m astern, and every forcing element is floored to 6 cm
(`SIGMA_MIN`, sized for Medium), which filters out the waves shorter than ≈ 12 cm at the source.
A 2 cm grid over 41 m would resolve the 5–15 cm chop of r1 over ≈ 29 m astern from physics; today's
FFT makes that cost tens of milliseconds (one 2048² transform ≈ 10 ms with today's kernels, ≈ 5
per frame). This spec makes the solver fast enough and the forcing thin enough.

## Measured baseline (RTX 5060 Ti, High, 6 m/s cruise, GPU time with the render loop paused)

| Per frame | Strut band 512² at 4 cm | Broad band 256² at 1 m |
|---|---|---|
| Sponge (every 3 substeps, 2 FFTs) | 0.34 ms | 0.18 |
| Output (1 inverse FFT) | 0.13 | 0.08 |
| Splash forcing (raster + forward FFT) | 0.12 | — |
| Forcing spectrum (80 elements) | 0.10 | 0.04 |
| 4 substeps | 0.17 | 0.20 |
| Total | ≈ 0.85 | ≈ 0.5 |

One inverse FFT (two complex lanes): 256² 0.066 ms, 512² 0.117, 1024² 0.83 (the 16 MB field falls
out of the 32 MB L2 with its scratch; 21 global passes). The viewer's frame on High: ≈ 5.4 ms.
The adapter offers 48 KB of workgroup storage, 1024 invocations per workgroup, subgroups.

## Decisions

- **High: strut band 2048² at 2 cm (40.96 m)**, the boat a quarter from its forward edge (as today):
  ≈ 29 m of box astern of the boat minus the sponge ring. Budget: the whole solver ≤ 4 ms on the
  reference GPU (the frame ≈ 8–9 ms). Fallback 1024² at 2 cm (20.48 m).
- **Medium: 1024² at 2 cm** if its solver stays within today's Medium + 0.5 ms (measured in the
  first task), else 512² at 4 cm. **Low** unchanged (broad band only).
- **Our own workgroup-memory FFT** (approach 1): rayan-syed/wgpu-fft is one global dispatch per
  butterfly stage (as ours), single lane, has bit-reversal passes, and carries no licence; VkFFT (the
  reference for on-chip FFTs) has no WebGPU backend.
- **The forcing floor follows the grid**, made possible by an exact **swept kick** (a moving source
  averaged over its substep), so a 2 cm strut stays continuous at speed with ≤ 4 substeps.
- Kept: the band maths (linear dispersive, capillarity, Strang kicks, exact rotation, spectral
  shift, sponge, band split 1.6→2.4 rad/m), the FFT's interface and output convention (centred,
  unnormalised both ways, two complex lanes per vec4), the forcing elements, the output texture
  format, the strut box astern.

## Architecture

### The FFT (`src/lib/sim/effects/wake/fft.ts`)

- Same interface: `new FFT(N)`, `build(field, scratch, inverse): kernels[]`, `selfTest(renderer)`;
  the band code keeps its call sites. `scratch` is unused by the new kernels (kept in the signature
  for the fallback).
- One kernel, one workgroup of 256 invocations per row (N/256 points each: 4 at 1024, 8 at 2048):
  load the row into a `workgroupArray` of N vec4 in bit-reversed order (the centring sign
  (−1)^(x+y) applied on load for the forward transform), log2(N) in-place radix-2 stages with a
  `workgroupBarrier` between them, twiddles computed inline (cos/sin; the inverse conjugated), store
  the row back (the centring sign applied on store for the inverse). The column pass is the same
  kernel addressing columns. A 2D transform = 2 dispatches (was 2·log2(N) + 1).
- Workgroup storage: N · 16 B — 16 KB at 1024 (WebGPU's guaranteed minimum), 32 KB at 2048
  (requested). N ≤ 2048 asserted.
- If the column pass's strided reads miss the benchmark: a tiled transpose kernel between the passes
  (3 dispatches).
- The old radix-2 FFT stays in the file as `GlobalFFT` (the fallback).

### The band's frame (`src/lib/sim/effects/wake/band.ts`)

Per band and frame, batched into one compute call as today:

1. **Hull pressure** (only while hull-borne): raster → forward FFT → store (unchanged).
2. **Advance** — one kernel over the modes, replacing `forcing` and the per-substep `modesSteps`:
   - kx, kz from the mode index; K = k·tanh(k·d), ω² = K·(g + σk²/ρ), a = K/ω computed inline (the
     `modes` table buffer retires; `modeTable` stays as the CPU reference and test oracle);
   - the forcing spectrum F̂ = Σ_j S_j·e^{−k·h_j}·e^{−k²σ_j²/2}·e^{−ik·x_j} summed inline over the
     elements, which the CPU packs sorted by depth h (ascending): the loop stops at the first element
     with k·h_j > 9.2 (e^{−k·h} < 10⁻⁴) — the deep foil panels cost nothing for the short waves (the
     `force` buffer retires);
   - n substeps (1…4), each: half kick with F̂ · e^{ik·drift_s} · sinc(k·v·h/2), exact rotation by
     ω·h (cos, sin computed once per mode), half kick, damping e^{−γ(k)·h}; the spectral shift
     e^{ik·Δ} at the first. State read once, written once.
3. **Sponge, once per frame** (was every 3 substeps): pack Z = η̂ + iφ̂ → inverse FFT → in space
   Z ← (η + i·(φ − I/ρ))·mask^{n/3} with I = splash deposit · 10⁻⁶ / dx² (N·s/m², the deposits read
   and cleared here) → forward FFT → unpack. The per-application mask is the old one raised to n/3:
   the same absorption per unit time. The splash's own raster and forward FFT retire (the hull's
   pressure path keeps its raster).
4. **Output** (unchanged): pack → inverse FFT → texture (η, ∂η/∂x, ∂η/∂z, fold) and the η buffer.

FFTs per frame: 3 (4 hull-borne), was ≈ 4.7 at cruise.

### Forcing (`src/lib/sim/effects/wake/forcing.ts`, `params.ts`)

- **Swept kick:** a source moving at the boat's velocity v over a substep of length h, centred on the
  substep's midpoint (the existing drift), has the time-averaged spectrum
  (1/h)·∫_{−h/2}^{h/2} e^{−ik·(x_m + vτ)} dτ = e^{−ik·x_m}·sinc(k·v·h/2), sinc x = sin x / x.
- **Floor:** `SIGMA_MIN` becomes per quality — the strut band's cell (2 cm High and Medium at
  1024² or 2048², 4 cm at 512²), 0.06 m on Low — still applied once before banding, so both bands see
  the same σ and their sum stays the unsplit forcing.
- **Substeps:** n = ⌈U·dt / 0.03 m⌉ clamped to 1…4 (today's count at cruise; no longer tied to σ).
- `packElements` sorts by depth before packing (ascending h).

### Quality and consumers

| Quality | Broad band | Strut band | Condition |
|---|---|---|---|
| Low | 256² at 1 m | — | |
| Medium | 256² at 1 m | 1024² at 2 cm (20.48 m) | its solver ≤ today's Medium + 0.5 ms, else 512² at 4 cm |
| High | 256² at 1 m | 2048² at 2 cm (40.96 m) | 32 KB workgroup storage granted, else 1024² at 2 cm |

- **Limits** (`src/lib/sim/webgpu.ts`): `checkWebGpu` asks `maxComputeWorkgroupStorageSize` =
  min(adapter, 32768) when the adapter offers more than 16384; the granted value goes to a store
  (as `deviceSampledTextures`), which the band table reads.
- **The strut band's texture sized to the band** (`waterHooks.ts`): the strut slot holds one
  `texture()` node whose value is swapped when the bands rebuild (the trail texture's pattern); the
  water material, the trail's fold sampling and the spray's lookups follow. A fixed 2048² texture
  would cost 32 MB on every quality.
- The spray's WGSL band lookups, the splash deposit buffer and the η buffer are already generic in N.
- GPU memory on High ≈ 250 MB (state 64 MB, FFT field 64, hull spectrum 64, η 16, splash 16,
  texture 32); the retired `modes`, `force` and `fscr` buffers offset part of it.

## Testing

Vitest (CPU):

1. **FFT index maths:** a CPU copy of the kernel's addressing (bit-reversed load, stage pairing,
   inline twiddles, centring signs) matches the reference FFT for N = 8…2048, both directions, both
   lanes.
2. **Swept kick:** a σ = 2 cm source towed at 6 m/s with 4 substeps (reference solver, small grid)
   leaves a continuous track — the along-track modulation of |η| within 2 m behind the source < 10 %;
   the same run without the sinc factor beads (the RED case).
3. **Sponge once per frame:** the existing moving-box tests (no re-entry ahead at cruise, the
   Nyquist guard) hold with mask^{n/3} per frame.
4. **Splash in space:** an impulse applied as φ −= I/ρ in space equals `kickImpulse` in k.
5. **Inline modes:** the advance kernel's K, ω, a formula equals `modeTable` at sample modes.
6. **Depth cull:** dropping elements with k·h > 9.2 changes η̂ by < 10⁻⁴ relative.
7. **Tables:** the quality table and its fallbacks (32 KB not granted → High 1024²; the FFT
   self-test failed → 512² / 256² with `GlobalFFT`); `SIGMA_MIN` per quality; the substep count.

GPU: the FFT self-test at start-up (both directions, both lanes, both N); the benchmark gate below;
the `?wakeprof` band readback (no NaN, slopes of the strut V present); a visual check against the
aft-box probe views.

## Performance gate

Measured as the baseline (GPU time, render loop paused, the reference GPU):

- First task, the FFT alone: 1024² ≤ 0.25 ms and 2048² ≤ 1.0 ms per inverse transform — else the
  tiled transpose, then re-measure.
- Final: High's whole solver ≤ 4 ms; Medium's within today's Medium + 0.5 ms. A miss drops that
  quality to its fallback (High 1024² at 2 cm; Medium 512² at 4 cm), reported to the user.

## Failure handling

- The FFT self-test fails at start-up (a driver's workgroup-memory bug): `GlobalFFT` with High at
  512² / 4 cm and Medium at 256² / 6 cm (today's costs), logged once; the layer stays.
- 32 KB not granted: High at 1024².
- Construction fails (memory, validation, inside the existing validation scope): the wave layer
  drops, the plain sea stays (as today).
- A quality change rebuilds the bands and swaps the strut texture.

## Out of scope

Piece A (shader ripples inside the furrow, trimming the white, the fine tile aft); a finer trail
grid; sharing one inverse FFT between the sponge and the output; subgroup operations.
