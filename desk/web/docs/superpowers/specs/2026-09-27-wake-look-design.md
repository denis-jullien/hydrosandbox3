# The wake look — design

**Goal:** the wake reads like the user's reference photos. On flat water (r1) each strut leaves a
dark, rippled furrow made by the surface and the light, with little white. Seen from above (r3), a
narrow, lacy bubble trail breaks up and fades, never a solid white band.

**Today:** from above, two thick solid-white bands follow the struts, mostly the spray's landing
foam over a 3 s bubble line. From low, the furrow barely reads: its "roughness" only blurs the
sky's reflection (it does not darken it), and its turbulent tilts never reach the reflectance.

**Builds on:** the strut band (1024² at 2 cm, a 20.48 m box with the boat a quarter back), the
trail grid (a 77 m world-fixed window: furrow turbulence T, bubbles B, foam F, landing ripples R),
the fine tile (20 m at 8 cm, centred on the boat today), the emitters (every thin, long vessel part
whose span crosses the water: struts, foils, rudders alike).

**Out of scope:** ventilation (the user adds it to the simulator later: no breach mechanic here);
a foil breaking the surface level along its whole span still emits at one point of its span line;
no new grids or render targets.

## 1. The furrow's shading: one slope variance

The trail's turbulence T at a fragment (`trF.x`, 0–1) sets the water's extra small-scale slope
variance: σ²(T) = S_FURROW² · T, with S_FURROW = 0.2 (the RMS slope of fully turbulent water; a
named constant in `trail/params.ts`). It is split evenly between two ripple scales, λ₁ = 4 cm and
λ₂ = 12 cm: σᵢ² = σ²/2.

- **Drawn where resolved.** Each scale is a capillary chop normal: the water's existing fine-ripple
  noise texture (`t_fine`, already bound: the fragment stage is at its 16-sampler limit, so no new
  texture), sampled twice per scale at xz/λᵢ, the two samples scrolled 120° apart at the scale's
  phase speed and averaged (capillary-gravity: c = √(gλ/2π + 2πγ/(ρλ)), γ = 0.072 N/m; 0.27 m/s at
  4 cm, 0.44 m/s at 12 cm). A scale's resolved fraction rᵢ is 1 while its
  wavelength spans ≥ 4 pixels and 0 at ≤ 2 pixels (smoothstep between), from the fragment's
  footprint |fwidth(positionWorld)|. Its slope amplitude is σᵢ · rᵢ.
- **Roughness where not.** The unresolved variance u = Σ σᵢ²·(1 − rᵢ²) joins the GGX roughness:
  α² += 2u (α² ≈ 2σ² for a Gaussian slope distribution). Across the switch the total σ² is
  conserved (drawn σᵢ²rᵢ² + unresolved σᵢ²(1 − rᵢ²)), so the furrow keeps its darkness from
  1 m to 50 m instead of shimmering or turning glassy. Three's image-based lighting lowers the
  specular at grazing angles with roughness, which is the darkening of r1.
- **Into the reflectance.** The drawn ripples and the existing turbulent swirls (the detail
  texture's fbm, `TILT_T`) join both the lighting normal (`nWater`) and the colour's Fresnel normal
  (`nForFresnel`), which today carries neither.
- **Replaced:** the roughness fake `0.02 + T · ROUGH_T` becomes `0.02` plus the unresolved
  variance above (`ROUGH_T` retired).
- **Unchanged:** the strut band's slopes near the boat stay the main geometry (nothing white covers
  them after §2); the furrow's depth on the fine tile; the specular AA (it still adds the variance
  of the drawn normals within a pixel).
- **Reach:** wherever the trail holds T: 77 m astern, fading over its 20 s life as it spreads. Low
  gets it too (its trail records T; only the fine-tile furrow depth is Medium/High).

## 2. The white budget

- **The bubble streak behind each emitter:** `TAU_B` 3 s → 0.6 s. Its strength no longer doubles
  when the part sprays (`bubbleStrength(sprays)` retired): B's stamp strength is
  `BUBBLE_STREAK · furrowStrength(U)`, BUBBLE_STREAK = 1. At 6 m/s the bright core (B > 0.6) lasts
  about 1.8 m behind the part and the visible streak (B > 0.25) about 5 m.
- **Spray landings:** bubbles only. `landingDeposits` returns `{ bubbles, ripple }` (bubbles =
  BUBBLE_PER_KG · m / dx²); the trail kernel adds the landing deposit to B and no longer to F. With
  the new `TAU_B` a landing patch is gone in about a second. The splash rings (R) and the push on
  the wave solver are unchanged.
- **Lasting lacy white (F, Poseidon's two-stage foam):** only breaking crests (the bands' fold) and
  hull wash, both unchanged.

## 3. The fine tile follows the strut band

- The tile keeps the boat a quarter of its length from its front edge along the bands' smoothed
  heading (the strut band's own easing, 0 at rest), snapped to the tile's 8 cm vertex grid: 5 m ahead
  and 15 m astern at cruise, the 1024² strut box's reach to within 12 cm; in a turn it swings with the
  band's 2 s lag; at rest it centres on the boat. The same span holds with the Graphics panel's 2048²
  (a 41 m box): centring on that box would put the boat at the tile's front edge (final review).
- The wake publishes that heading after its step (`wakeBands.forwardF64`); Water places the tile from
  it and this frame's boat position on the next frame. While the wake is not ready, the tile centres
  on the boat as today.
- Everything keyed on the tile's centre follows: the coarse tiles' cut-out (`fineBox`), the
  trail's fine lookup offset, the strut band's fine offset (`slot.fine`). The run-up hump and a
  hull-borne bow wave stay inside the 5 m ahead.

## Performance and unchanged behaviour

- About +0.1 ms per frame (four texture reads and the variance maths per water fragment). The white
  budget is constants; the tile's move costs nothing.
- The trail-layer switch still hides the furrow shading and the white. The exact surface (X) still
  hides only the wake's heights; the furrow ripples are shading and stay.

## Testing and acceptance

**Unit tests (vitest):**
- the resolved fraction of a scale against the pixel footprint (1 at ≥ 4 pixels per wavelength, 0
  at ≤ 2), and the conservation of σ² across it; α² from the unresolved variance;
- the capillary-gravity phase speed of the two scales;
- the streak's lengths at 6 m/s from `TAU_B` (core ≈ 1.8 m, streak ≈ 5 m); the stamp's B strength
  independent of spraying;
- landings deposit bubbles and ripples, no foam;
- the tile's centre from the boat and the smoothed heading (5 m ahead, 15 m astern, whatever the
  strut band's size), snapped; on the boat at rest and while the wake is not ready.

**On screen, side by side with the references:**
- a low cruise view against r1: a dark, rippled furrow well astern, a short streak;
- from above against r3: no solid bands, brief bubble patches where the spray lands, lace only
  from breaking and wash;
- a turn: the tile tracks the band (the 2 cm pattern stays on the tile);
- the seam check: no square around the tile.
