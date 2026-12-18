# The spray look — design

**Goal:** the strut spray reads as water: a thin clear sheet at the strut breaking into drops that
are mostly transparent, bright where they scatter the sun (strongly when backlit), darker in shade,
warm at golden hour, fading into a faint haze at a distance — never glitter. The spray's landing
bubbles are fainter, never white.

**Today (surface.ts `composite`):** where the smoothed depth surface is in front of the scene the
pixel is replaced (alpha 1). Its colour mixes the refracted background, the sky reflection and a
needle glint (`pow(r·s, 600)·60`) with a fixed white (up to 80 % by the aerated share), all lit by
takram's illuminance at the camera (constants under the Classic sky). A 5 mm drop is ≈ 0.25 px at
20 m (≈ 1020 px per metre at 1 m): beyond a few metres every drop is sub-pixel, its splat covers a
pixel centre or not, and flickers in and out fully opaque — the sparkle.

**Unchanged:** the particle simulation, the depth splat and its narrow-range filter, the spray and
foam levels, the composite's place in the render pipeline.

## 1. Transparency from coverage

- The thickness pass (half resolution, additive, RGBA half float) writes four values per splat
  fragment: the chord (r, as today), the aerated chord (g, as today), the **coverage** (b: the share
  of the thickness texel the drop covers) and the **coverage × view depth** (a).
- A splat's projected radius in thickness texels is r_px = radius · pxPerM / depth / 2 (the target is
  half resolution). At r_px ≥ R_MIN = 1.5 (a smaller footprint covers 1–4 texel centres and its sum
  still jumps as the drop moves) the splat is drawn as today (the ray–ellipsoid mask) and
  each covered fragment adds coverage 1. Below, it is drawn at R_MIN with a Gaussian footprint (no
  ray mask) whose total weight is the true area ratio (r_px / R_MIN)²: a far drop is a stable faint
  smudge, not a pixel popping in and out. Its chord scales by the same weight.
- The composite's opacity is α = 1 − e^(−coverage) (bilinear from the half-resolution target: soft
  edges). The dense sheet at the strut (many overlapping drops) stays nearly opaque; loose drops and
  the fringes are see-through.
- The spray's depth for occlusion and lighting is the smoothed surface depth where the surface exists,
  else the coverage-weighted depth a / b (the haze of sub-pixel drops has no surface). The spray shows
  where that depth is in front of the scene (3 mm margin, as today).
- The output is mix(scene colour, spray colour, α) instead of a replacement.

## 2. Lighting where the spray is

- The spray pixel's world position is the camera position plus the view ray × its depth (§1).
- **Light:** the Atmosphere sky evaluates takram's `illuminanceAt` there (direct sun, indirect sky).
  The Classic sky publishes its sun's colour × intensity and its ambient colour as uniforms each frame
  (`classicSprayLight`), replacing the constants.
- **Sun shadow:** the active sky publishes its sun's shadow map (depth texture) and shadow matrix each
  frame (`sunShadow`: texture, matrix, on); the composite looks up the world position in it (4 taps,
  three's shadow-map depth convention) → visibility V. No map yet or outside the map → V = 1.
- **Two parts per pixel.** The surface weight w (§3) and the aerated share `aer` (as today) split it:
  - clear water, weight w·(1 − aer): the refracted, absorbed background, the sky reflection (Fresnel)
    and the glint (§3), as today apart from the glint and V;
  - scattering, weight 1 − w·(1 − aer): albedo 0.9 × (E_sun · V · p(μ) + E_sky / 2π) (the sky's radiance over the upper half of the sphere). The droplets'
    phase function p mixes Henyey–Greenstein (g = 0.7) with isotropic scattering, the isotropic share
    s = 0.3 + 0.5·(1 − e^(−coverage/2)) (dense spray scatters many times: more isotropic, whiter);
    μ = −sunDir · toCamera (1 when the camera looks through the spray at the sun: the backlit glow).
  - The sun's colour carries through E_sun (warm at golden hour).
- This replaces the fixed white.

## 3. The distance fade and the glint

- **Surface weight:** w = max(smoothstep(1.5, 4, s_px), smoothstep(2, 6, coverage)), with s_px =
  D0 · pxPerM / depth (the drop's diameter in pixels, D0 = 5 mm): resolved drops or a dense sheet read
  as liquid (normals, reflection, glint, refraction); loose sub-pixel drops read as the lit haze of §2.
- **Glint:** a normalised Blinn-Phong lobe D = (m + 2)/(2π) · (n·h)^m, m = 2/α_g² − 2, α_g =
  mix(0.35, 0.08, w); specular = F · D · E_sun · V / 4, its peak capped at GLINT_CAP · E_sun / π with
  GLINT_CAP = 4 (no single pixel spikes into bloom). Big near drops keep a crisp highlight; far ones
  a soft sheen.

## 4. The landing bubbles

- `BUBBLE_PER_KG` 0.6 → 0.3, and the landing deposit raises B at most to LANDING_B_MAX = 0.45, below
  the white core's 0.6 (`B = max(B, min(B + landed, LANDING_B_MAX))`): a landing patch is at most a
  light turquoise tint fading in about a second; the white core stays the struts' streak alone.

## Performance and fallbacks

- About +0.1–0.2 ms (the coverage rides in the existing thickness target; a few shadow taps and the
  scattering maths per spray pixel); budget +0.3 ms on High.
- No shadowed sun → V = 1; the Classic sky → its uniforms; the spray level 0 → no spray as today.

## Testing and acceptance

**Unit tests (vitest), on pure mirrors of the shader maths:**
- a splat's coverage: 1 per covered texel at r_px ≥ R_MIN; below, drawn at R_MIN with the total weight
  (r_px / R_MIN)² (the footprint's weights sum to the area ratio); α = 1 − e^(−coverage);
- the phase function integrates to 1 over the sphere for any g and isotropic share; backlit (μ = 1) is
  far brighter than front-lit (μ = −1); the isotropic share grows with coverage;
- the world-to-shadow lookup (a point on the light's axis maps to the map's centre; outside → lit);
- the surface weight against drop size and coverage;
- the glint lobe's energy is constant across α_g, its peak falls as α_g grows and never exceeds the cap;
- the landing cap: landings alone never raise B above 0.45; a streak's B above it is kept.

**On screen, before and after:** noon, golden hour and backlit (camera facing the sun), each close and
far; the Classic sky; the spray in the hull's shadow darker. A sparkle measure: the mean frame-to-frame
difference in the far spray over two consecutive frames drops clearly against today.
