# Spray v3: Droplet Parcels, Spray Lighting, Fall-back — Design

Date: 2026-09-28 · Branch: `beauty` · Status: approved in conversation ("ok, do it, actually get and
read the references"), builds on `2026-09-27-spray-v2-design.md`

## Purpose

User: "the white streak disappears in the middle of the up trajectory, I would expect a much more
physically correct behaviour with droplets spreading and coming back down, white opacity would come
from the lighting interaction with dense particles … even droplet interaction with the water
surface". Today the sheet fades out over 0.25 s while the droplets are sparse 1.5 cm dots spawned
only at its rim, so the water visibly vanishes mid-arc. v3 conserves the sheet's mass into droplet
parcels that fly, spread, drag, fall back and land, lit as a scattering medium whose whiteness comes
from its optical depth, and adds their landing to the water.

## References read (notes in the session scratchpad `research/`)

- Chapman 1971 (strut spray, read): the sheet is continuous, breaks up only after leaving the
  trailing edge; the lower quarter carries half the mass; exit speed ≈ 0.8 U; C_M = 0.37·(t/c)·F
  (table-corrected); the top ends in a thick slow lip.
- Villermaux 2007, Villermaux & Clanet 2002, Wang et al. 2018 (breakup, read): drop sizes
  gamma-distributed, p(x = d/⟨d⟩) = nⁿxⁿ⁻¹e⁻ⁿˣ/Γ(n), n ≈ 4; rim drops d = 1.9·√(σ/(ρ·a_rim)); the
  air speed relative to the sheet is only ≈ 0.5 U (flapping breakup 0.2–0.4 s, so the sheet tears
  at its edges and rim first).
- Gunn & Kinzer 1949 (terminal velocity, secondary table): v_t = 9.60 − 10.20·e^(−0.605·d[mm]) for
  d ≥ 0.4 mm (within 1.8 %), linear 4.5·d − 0.18 below (the table's 0.1–0.4 mm points exactly);
  drops ≤ 0.3 mm stop mid-flight (relaxation v_t/g ≈ 0.07 s) and trail as mist.
- Drop impact (Xiong 2026, Gielen 2017, Alventosa 2023, Huttunen 2026, read): spray lands at
  1.5–3.5 m/s, We = ρU²d/σ mostly < 182 → coalescence (crater, capillary rings λ 2–10 mm at
  0.25–0.5 m/s, calm by ≈ 90 ms); front splash only when We·cosθ ≥ 120, its secondary drops carry
  0.4–1.3 % of the mass. Falling drops make little foam; the bright white water is the strut's
  plunging root (Waniewski 2001).
- Ihmsen 2012, NVIDIA FleX, Lague Fluid-Sim, Chentanez & Müller 2010 (whitewater, read): none
  models the sheet → drop cascade; Chentanez conserves mass with particles of volume V_eff removed at
  launch and returned on landing — our fixed-mass parcel. Neighbour-count classification needs a
  particle fluid (we have a height field) — deferred.
- Light in droplet clouds (Kokhanovsky 2004, Wood 2006, read): τ = Σ n·Q·πr²·L; for mm drops the
  diffraction half of Q = 2 stays inside a pixel, so Q_eff = 1 with Henyey–Greenstein g ≈ 0.77
  (reflection/refraction part). Multiple scattering: Oz octaves (Wrenninge 2013; takram's clouds
  use them), Σ bⁿ·p(cⁿg)·e^(−aⁿτ_sun), a = b = c = ½, ramped by the local optical thickness (the plain
  sum doubles thin spray); thick layers whiten slowly (t = 1/(0.75τ(1−g) + 1.07)). Sparse drops
  refract ~165° of sky with 6 % loss (Garg & Nayar 2007): brighter than their background.
- Rendering (van der Laan 2009 / Green 2010 thickness buffer, McGuire & Bavoil 2013 WBOIT, Hillaire
  2015 particles as extinction, WebGPU-Ocean / Splash code, read): with α_i = 1 − e^(−τ_i) the
  transmittance of overlapping sprites is exactly exp(−Στ_i), in any order.
- Lagarde 2013 (rain ripples, read): expanding rings in a procedural normal layer, four time-shifted
  layers enabled by the rain intensity.
- Crest (read): an interactive wave grid cannot resolve mm drops (finest cell ≈ 8 cm): aggregate
  per texel; small rings belong in a normal layer.

## Decisions

- **Parcels drawn in the scene, not a half-res buffer.** Each parcel is a soft Gaussian of optical
  depth; α = 1 − e^(−τ) makes the transmittance order-independent (WBOIT's argument), the hardware
  depth test occludes it behind the hull at full resolution, and no pipeline pass or bilateral
  upsample is needed. Cost if wrong: overdraw at high intensity × (bounded by the budget).
- **A 3D density grid, not a sun-view τ map,** for self-shadowing and the local optical thickness:
  one atomic splat per parcel, a short march toward the sun per parcel.
- **Physics sets the amount** (Chapman at ×1 is a light haze for a 3 m foiler — the photos agree);
  the intensity × slider (unchanged) pushes it.
- Out of scope (deferred): splash secondaries (≤ 1.3 % of the mass), bubble / foam particle classes,
  height impulses into the wake grid, a volumetric mist ray-march.

## Design

### Parcels

- GPU state per parcel: position + age, velocity + life, (mass m, drop diameter d, initial size s₀,
  emitter), optics (τ_sun, τ_local, height above the water, 0) written by the shade pass.
- **Adaptive mass** per emitter and frame: m = max(0.2 g, ṁ·T_ALIVE / (0.8·slots)), T_ALIVE = 1 s, so
  the alive count fits the emitter's ring; appearance does not depend on m (τ ∝ m).
- **Drop size, mass-weighted:** a parcel is monodisperse; sampling by mass turns Gamma(n = 4) into
  Gamma(shape n + 3 = 7, rate 4) for d/⟨d⟩ (sum of 7 exponentials), clamped 0.1–4 mm. Mean
  ⟨d⟩(k) = mix(0.8 mm, 2 mm, k) — thin fast lower sheet → smaller drops, the thick top lip → big
  ones. Small parcels are rare by mass but have 10× the cross-section per mass: mist emerges (no mist
  fraction any more).

### Source: the sheet breaks into parcels

- Mass over the band: half in the lowest quarter ⇒ band position k = u² (u uniform).
- Breakup window per k: rim (k = 1) 0.02–0.10 s, base (k = 0) 0.08–0.25 s, linear in k; breakup age
  a = mix(a_min(k), a_max(k), u′). The sheet's **intact fraction** f(k, age) = 1 − clamp((age − a_min)
  / (a_max − a_min)) is the same function: the sheet material draws f (its tear threshold follows it),
  so film disappears exactly where parcels are born.
- CPU → GPU per emitter and side: a 4 (k) × 5 (age, 0.02–0.25 s) grid of sheet points (position,
  velocity) from the emission history (the ballistic sheet of v2); the kernel interpolates it
  bilinearly at (k, a) and adds a spread of 0.1·U.

### Flight

- Gravity plus quadratic drag in still air, k_d = g / v_t(d)² (exact terminal velocity), implicit
  step (as today).
- Parcel size s = s₀ + (0.1 + 0.05·U)·age, s₀ = 2.5 cm: the cluster spreads (mass-conserving
  dilution: peak τ ∝ 1/s²).

### Rendering

- Extinction cross-section C = 3m / (2ρd) (Q_eff = 1); peak optical depth τ₀ = C / (2πs²); the
  sprite covers ±2.5 s, τ(r) = τ₀·e^(−r²/2s²), α = 1 − e^(−τ), premultiplied, stretched along the
  screen velocity with τ₀ divided by the stretch.
- Radiance per parcel (vertex stage): albedo 0.95 ×
  [E_sun·(p_HG(0.77, Θ)·e^(−τ_sun) + (1 − e^(−2τ_local))·Σ_{n=1..3} ½ⁿ·p_HG(0.77·½ⁿ, Θ)·e^(−½ⁿτ_sun))
  + E_sky/π·0.9], E from takram at the parcel.
- Glints for sparse drops: the Fresnel share (Schlick at θ_i = (π − Θ)/2) on a twinkling hash,
  weighted by e^(−τ_local) (dense spray is smooth).
- Faded where the parcel meets the water (height above the wave surface < s).

### Density grid and shade pass

- A 96 × 32 × 96 grid of 8 cm cells (7.7 × 2.6 × 7.7 m, sea level − 0.3 m up) centred on the boat,
  u32 fixed-point cross-section. Per frame: update + splat → shade (τ_sun: 6 steps of 12 cm toward
  the sun; τ_local = σ·s; height above the water) → clear. Outside the grid σ = 0.

### Landing

- A parcel below the wave surface lands: foam += k_f·m / A_cell (faint, the rain zone), ripple
  intensity += k_r·m / A_cell into a new wake-grid channel (state.w, decaying τ = 0.15 s, a second
  display texture). Splash (We·cosθ ≥ 120) only adds more ripple (×2): no secondary parcels.
- The water's normal gains rain ripples (Lagarde): 5 cm cells, rings to 3 cm over 0.12 s, four
  time-shifted layers enabled by the ripple intensity, faded out beyond 40 m; normals only.

### Controls

Unchanged: effects / spray sliders and intensity × scale everything; inspect (0) shows none.

## Constraints

Water displacement never changed; Atmosphere only; each layer guarded; branch `beauty`; commit
trailer as in the session.

## Testing

- Unit (pure `parcels.ts`, `sheet.ts`): terminal velocity against the Gunn & Kinzer points; drag
  constant gives v_t at equilibrium; C and τ₀ (mass, diameter, size); k = u² puts half the mass below
  0.25; breakup window rim earlier than base, intact fraction 1 → 0 and consistent with the age
  sampling; mass-weighted diameter mean 1.75·⟨d⟩, clamped; adaptive mass floor / cap; impact Weber
  and splash flag; ripple / foam deposits; multiple-scattering term = single HG in the thin limit,
  bounded; spawn grid shape, null without history; ripple decay.
- Visual (sim foiling, ~6 m/s, Overboat photos): white at the strut continuing into a spreading arc
  that falls back 0.5–1.5 m aft; landing zone pitted; ×30 dense white; inspect → none. Frame time
  on High at ×1 and ×30.
