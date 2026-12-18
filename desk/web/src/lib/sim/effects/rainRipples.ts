// Rain ripples where the spray lands (Lagarde 2013, "Water drop 2b – Dynamic rain and its
// effects"): procedural expanding rings in 5 cm cells — one drop per cell per cycle, at a jittered
// centre, a ring growing to 3 cm over ≈ 0.12 s (capillary rings of mm drops: 0.25–0.5 m/s, calm by
// ≈ 90 ms) — in four time-shifted layers that switch on one after another with the landing intensity
// (the wake grid's ripple channel). Slopes only (normals): the surface is never displaced.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { clamp, float, fract, hash, length, normalize, select, sin, vec2 } from 'three/tsl';

export const RIPPLE_LAYERS = 4;
const CELL = 0.05;          // m
const RING_MAX = 0.03;      // m
const PERIODS = [0.12, 0.102, 0.112, 0.136];   // s, per layer (Lagarde's 1, 0.85, 0.93, 1.13)
const SHIFTS = [0, 0.2, 0.45, 0.7];            // time offsets (cycles)
const AMP = 0.35;

/** Weight of each layer for a landing intensity 0…1: saturate((I − i/4)·4). */
export const layerWeights = (intensity: number): number[] =>
    Array.from({ length: RIPPLE_LAYERS }, (_, i) => Math.min(1, Math.max(0, (intensity - i / RIPPLE_LAYERS) * RIPPLE_LAYERS)));

/** Σ ring slopes (∂h/∂x, ∂h/∂z) at world xz, time t, for a landing intensity (TSL). */
export function rainRippleSlope(xz: any, t: any, intensity: any): any {
    let s: any = vec2(0, 0);
    for (let i = 0; i < RIPPLE_LAYERS; i++) {
        const w = clamp(intensity.sub(i / RIPPLE_LAYERS).mul(RIPPLE_LAYERS), 0, 1);
        // Each layer on its own shifted cell grid.
        const g = xz.div(CELL).add(vec2(0.37 * i, 0.61 * i));
        const cell = g.floor();
        const seed = cell.x.mul(157).add(cell.y.mul(113)).add(i * 71).abs();
        const jitter = vec2(hash(seed), hash(seed.add(19))).sub(0.5).mul(0.4);
        const d = fract(g).sub(0.5).sub(jitter).mul(CELL);
        const r = length(d);
        const cycle = t.div(PERIODS[i]).add(SHIFTS[i]).add(hash(seed.add(7)));
        const phase = fract(cycle);
        // One drop per cell per cycle, present with the layer's weight.
        const on = hash(seed.add(cycle.floor().mul(31)).abs()).lessThan(w);
        // Lagarde's ring: x = 1 − r/R (inverse normalised distance), the crest at x = 1 − phase,
        // fading as it grows.
        const x = float(1).sub(r.div(RING_MAX)).max(0);
        const ring = sin(clamp(phase.sub(1).add(x).mul(9), 0, 3).mul(Math.PI)).mul(x).mul(float(1).sub(phase));
        s = s.add(normalize(d.add(1e-6)).mul(ring.mul(AMP)).mul(select(on, float(1), float(0))));
    }
    return s;
}
