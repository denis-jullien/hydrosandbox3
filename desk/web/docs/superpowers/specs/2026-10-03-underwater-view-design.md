# Underwater view

## Goal

Let the viewer's camera go under the water and look right there, including sitting on the waterline with
the frame split between above and below. The main use is a working sim to study control: seeing the foils,
the vortex sheet and the boat from below or side-on, clearly, in a scene that reads as water.

Decided (user, 2026-10-03 / 04):
- the full underwater look, with the camera allowed on the transition;
- the vessel must stay readable from below at every useful angle — this overrides physical accuracy where
  they conflict (no Snell's window, clearer water than the surface colour implies);
- built and removed at the user's request: the wet lens (droplets, then the crossing blur), the marched
  light shafts (a streaky curtain ending in a wall; the references show a few straight bands — may come
  back in that form), the lens-style meniscus;
- no floating particles, no shore seen from below (the terrain stays cut away under the waterline);
- the mask is analytic, not a stencil/geometry mask.

## Scope

In: the waterline split and its ribbon, the camera limits, absorption and scattering under water, the
surface seen from below (see-through, warped, a grazing mirror), quality and cost, tests.

Out: floating particles; the terrain/shore under the waterline. Above-water changes made along the way:
takram's aerial-perspective NaNs next to the camera replaced by the scene colour (a black flicker on the
on-board camera, present before this work); the radar cones on their own layer, drawn by
an overlay pass composited after the haze and the underwater fog, depth-tested against the scene without
the water (in the scene they took the haze of what lay behind them, vanished over the sky, and through the
surface from below); the orbit's polar limit
lifted to 0.95 π.

## 1. Waterline split

In the post chain after takram's aerial perspective and clouds (`underwater/nodes.ts`), per pixel: the
point of the camera's near plane it looks through, against the sea height there. The sea is taken as the
plane through the camera's point — the waves' height and slope there from the CPU (`Underwater.svelte`,
central differences of `waterHeight`), the spectral wake's from its texture at the camera (× the
exact-surface factor X). The near plane is ~10 cm across and the sea flat over it; the plane gives a
straight, clean split with no per-pixel wave sum (that cost, and the wake's coarse texels stepped the line).
The two sides are chosen with `select` (no NaN from the unused one).

The ribbon of split shots (the user's references) is the surface itself seen edge-on, not a lens effect:
from below it mirrors at grazing incidence (§4), from above the top water's own grazing reflection.

## 2. Camera

- Free and follow modes orbit below the surface (polar limit 0.95 π) down to a floor: the seabed's depth
  when shown (default 8 m), else 30 m; camera and target kept above it. On board: unchanged.
- No snapping at the surface. takram keeps the real camera (its `constrainCamera` clamps a viewer below its
  bottom radius; no proxy needed).

## 3. Absorption and scattering

For underwater pixels: the scene attenuated per channel by `exp(−σ·d)`, σ = 0.15 × the water type's
absorption × the clarity slider (`UNDERWATER_SIGMA_SCALE`: green 1/e ≥ 25 m for every type, so the vessel
stays readable), d the ray's length in water (it starts in water where the pixel's near-plane point is
under the surface; going up it leaves at the level). In-scattered light replaces what is lost: the body
colour lit by takram's illuminance at the surface above the camera, dimmed with depth, brighter looking up.
Where nothing was drawn (empty depth) the fog is over takram's sky, not the scene pass's black. Above the
split, rays that slipped under the water mesh (grazing, past its edge) are fogged through the water above
their point (`sunkHit`, a tolerance growing with distance).

## 4. The surface seen from below

The water's back faces (`underwater/underside.ts`, unlit), on the water's own displaced geometry:

- See-through: what lies above (the refraction prepass, rendered from this camera — hull, struts) or the
  sky along the view. The prepass is drawing-buffer sized while under water (and 3 s after: each resize
  reallocates it), so the board is sharp.
- Warped and blurred like the top water's look-through: by the wave geometry's normal (the waves' and the
  wake's slopes, per vertex — not the ripple layers, which made it swim), in view space, growing with the
  distance behind the surface (the hull just above stays clear, the sky ripples). Warped reads landing on
  something in front of the surface are rejected. Strength: Graphics → "warp from below" (0 … 0.06,
  default 0.03).
- The sky through it: the clouds' environment cube, rendered into a second buffer and crossfaded over
  0.7 s at each refresh (it refreshes about once a second and snapped). A forced or sun-driven refresh
  finishes a fade first; the periodic one waits for it.
- A grazing mirror (total internal reflection kept only near edge-on, ≈ 80–86° incidence, at most 75 %):
  the underwater scene along the reflected ray from the prepass, fogged, else the in-scatter. Never where
  anything drawn above the water is behind (the vessel stays visible at every angle).
- A faint sheen of the lit body colour at grazing angles; foam and the trail lit by the sky and sun.

## 5. Performance

- Inactive while the camera is clearly above the water (camera y above the waves' height at the camera +
  0.3 m wake + 0.2 m): the composite's branch is skipped, the underside meshes hidden. Measured at
  2282 × 1352: above water unchanged (6.1 ms both).
- Under water (WebGPU timestamps, p20, in-session on/off): ≈ 0.4 ms at the waterline, ≈ 0.45 ms looking
  up at the board (the underside ≈ 0.25 ms, the composite ≈ 0.1 ms, the full-size prepass ≈ 0.15 ms).

## 6. Testing

Unit tests: the fog against Beer–Lambert, the ray's length in water (including on the waterline), sunk
hits, the visibility per water type, the grazing mirror's range, the camera floor and polar limit, the
active band, the prepass latch, the environment double buffer and its refresh rules, the sky samples'
registry and reset, the graphs reading the scene camera (not the post pass's) and no per-pixel wave sum.

Live checks (2282 × 1352, headful WebGPU): the split at calm and in short chop, the boat from below and
side-on at shallow angles, the black flicker gone (on board and under water), the radar cones against the
sky. Still to check with the sim: a real `/fcs/waves` sea at the waterline, the foils and vortex sheet
from below (the vortex layer is on its own branch).
