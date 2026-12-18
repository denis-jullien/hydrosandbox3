# Spray v2: Strut Sheets, Contact White Water — Design

Date: 2026-09-27 · Branch: `beauty` · Status: approved in conversation ("ok"), builds on
`2026-09-26-water-effects-design.md`

## Purpose

Make the strut spray read like the reference photos of a 3 m foiler (Overboat) at ~20 kn: a thin
translucent **sheet** climbing each strut and peeling off aft as a fan (0.3–0.6 m high on the rear
strut), bright **aerated white water** at and just behind each piercing point, a small crest on each
side, a few glittering droplets, very little mist. The current droplet-only spray and thin foam
line read as sparse dots. A plume spike (2026-09-26) showed the gain comes from these primitives,
not from a library: in-house, on the existing emitters, spray compute and foam grid.

## Decisions

- In-house (no plume / Three-VFX): plume could not take per-particle velocities from our physics,
  caps depth sort at 1024 / emitter, and its ribbons misbehaved.
- Physics scale stays physical by default (it matches the 3 m reference); a **spray intensity ×**
  control (1–50) pushes toward the AC75 look.
- Visual only: the sheet, droplets and white water never displace the water surface.

## Design

### Sheet (new)

- Per emitter (surface-piercing strut / rudder) and per side (±): a ribbon grid of K = 10 columns
  (the wetted band, waterline → top of the band) × M = 14 rows (ages 0 → 0.45 s).
- An **emission history** per emitter (ring buffer, one entry per frame: time, contact point, point
  velocity, chord / span / side directions, flow speed) is sampled at t − age for each row; row
  vertices are ballistic: `p = p₀ + v₀·a + ½·g·a²`, with `v₀ = pointVelocity + launch(k, side)`.
- Launch (Chapman / reference): exit speed 0.8·U_c·(1 − 0.2k); elevation above the waterplane
  8° (bottom of the band) → 35° (top); side splay ±(8° + 10°·k); band height = min(½·chord,
  0.3 m)·ramp. At U = 6 m/s the top rim apex is ≈ (0.8·6·sin 35°)²/2g ≈ 0.4 m — the photo scale.
- Faded out below chord Froude 1 (froudeRamp), by the spray level (× intensity), and near age 0.45 s.
- Material: translucent water film — lit standard material (sky reflection, sun glint), white-ish
  albedo rising with age (aeration), opacity from the thickness profile (thicker low), streaky noise
  that opens holes with age (tearing), rim fade; double-sided, no depth write.
- One dynamic geometry for all sheets (≤ 8 emitters × 2 sides), rebuilt on the CPU per frame
  (≈ 2.2k vertices); inactive sheets collapse to degenerate triangles.

### Droplets (changed)

- Spawned from the sheet **rim** at breakup (the top row between ages 0.12 and 0.3 s): position and
  velocity from the same ballistic history, plus a small random spread; soft round sprites.
- Mist reduced to ~5 % of particles, fainter.
- Rate: Chapman × spray level × intensity.

### Contact white water (changed foam grid stamping)

- Around each piercing point a bright aerated patch: foam stamped at full level over radius
  r_c = clamp(0.12 + 4·t·U_c/6, 0.12, 0.6) m (≈ 0.2–0.4 m for minipoc), and along the segment behind
  it (the white wake), decaying as today.
- Side crests: a small positive bump stamped at the strut's leading edge (half a chord upstream) in
  addition to the depression at the trailing edge — the wave equation raises a crest on each side.

### Controls

- New **spray intensity ×** slider (1–50, default 1) in the water & effects group; the spray slider
  and master still scale everything; inspect (master 0) shows none of it.

## Constraints

- Water displacement never changed; Atmosphere sky only; each layer guarded (a failing sheet drops
  with a card note); branch `beauty`, commit trailer as in the session.

## Testing

- Unit: emission history (push, sample by age with interpolation, capacity); sheet launch (apex
  height ≈ physics at 6 m/s; splay symmetric; bottom flatter than top); sheet vertices (count,
  degenerate when inactive, ages increasing along rows); rim breakup sample; intensity store field.
- Visual: side by side with the reference photos (sim foiling at ~6 m/s): sheet visible at the
  rear strut / rudders 0.3–0.6 m, white patch at the piercing, few droplets; inspect → none;
  intensity × 30 → dense spray. Frame time on High.
