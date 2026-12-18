// The furrow's shading (spec 2026-09-27-wake-look-design.md §1): the trail's turbulence T sets the
// water's extra small-scale slope variance σ² = S_FURROW²·T, split evenly between two capillary-chop
// scales. Where a scale spans ≥ 4 pixels it is drawn as ripple normals (the fine-ripple noise texture
// the water already binds, sampled at the scale); at ≤ 2 pixels its variance becomes GGX roughness
// (α² += 2σ²). The total variance is conserved across the switch: the furrow keeps its darkness.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { float, smoothstep, vec2 } from 'three/tsl';

/** The RMS slope per axis of fully turbulent water (T = 1): the variance σ² = S²·T is per axis (the
 *  total RMS slope is √2·S, 0.28 at T = 1) — α² ≈ 2σ² is the GGX relation for a per-axis σ². */
export const S_FURROW = 0.2;
/** The two ripple wavelengths (m). */
export const FURROW_SCALES = [0.04, 0.12] as const;
/** The water's fine-ripple noise texture (Water.svelte builds it from this): its noise period sets the
 *  ripples' scale, so both read one definition. */
export const FINE_RIPPLE_NOISE = { size: 256, frequency: 0.11 } as const;
/** The fine-ripple texture's noise period in uv (one noise cell per 1/frequency texels). */
export const FINE_RIPPLE_PERIOD_UV = 1 / (FINE_RIPPLE_NOISE.frequency * FINE_RIPPLE_NOISE.size);
const G = 9.81, GAMMA = 0.072, RHO = 1000;

/** Capillary-gravity phase speed (m/s): c = √(gλ/2π + 2πγ/(ρλ)). */
export const capillaryPhaseSpeed = (lambda: number): number =>
    Math.sqrt((G * lambda) / (2 * Math.PI) + (2 * Math.PI * GAMMA) / (RHO * lambda));

const smooth = (a: number, b: number, x: number): number => {
    const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
};
/** 1 while the wavelength spans ≥ 4 pixels (footprint ≤ λ/4), 0 at ≤ 2 (footprint ≥ λ/2). */
export const resolvedFraction = (lambda: number, footprint: number): number => 1 - smooth(lambda / 4, lambda / 2, footprint);

/** The variance drawn (Σ σᵢ²rᵢ²) and left to the roughness (Σ σᵢ²(1 − rᵢ²)), σᵢ² = σ²/2. */
export function furrowVariance(T: number, footprint: number): { drawn: number; unresolved: number } {
    const s2 = (S_FURROW * S_FURROW * Math.max(0, T)) / FURROW_SCALES.length;
    let drawn = 0, unresolved = 0;
    for (const lambda of FURROW_SCALES) {
        const r = resolvedFraction(lambda, footprint);
        drawn += s2 * r * r;
        unresolved += s2 * (1 - r * r);
    }
    return { drawn, unresolved };
}

/** GGX α² from a Gaussian slope variance: α² ≈ 2σ². */
export const alpha2FromVariance = (v: number): number => 2 * v;

/** The RMS per axis of an RGBA8 normal map's encoded xy (rgb = n·0.5 + 0.5; for small slopes xy ≈
 *  the slope): the drawn ripples' normaliser. */
export function normalMapSlopeRms(data: ArrayLike<number>): number {
    let sum = 0, count = 0;
    for (let i = 0; i + 1 < data.length; i += 4) {
        const nx = data[i] / 127.5 - 1, ny = data[i + 1] / 127.5 - 1;
        sum += nx * nx + ny * ny;
        count += 2;
    }
    return count ? Math.sqrt(sum / count) : 0;
}

// Scroll directions (unit), two per scale, 120° apart.
const DIRS: [number, number][][] = [[[0.866, 0.5], [-0.866, 0.5]], [[0, 1], [-0.866, -0.5]]];

/** TSL: the drawn xz slope and the unresolved variance at a water fragment (mirrors furrowVariance). */
export function furrowRippleNode(tex: any, xz: any, time: any, T: any, footprint: any, slopeRms: number): { slope: any; unresolved: any } {
    const s2: any = T.max(0).mul((S_FURROW * S_FURROW) / FURROW_SCALES.length);
    let slope: any = vec2(0, 0), unresolved: any = float(0);
    FURROW_SCALES.forEach((lambda, i) => {
        const r: any = float(1).sub(smoothstep(lambda / 4, lambda / 2, footprint));
        const k = FINE_RIPPLE_PERIOD_UV / lambda, drift = capillaryPhaseSpeed(lambda) * k;
        const [d1, d2] = DIRS[i];
        // Level 0: the r-switch handles the aliasing; the mipmaps would drop variance r still counts drawn.
        const a: any = tex.sample(xz.mul(k).add(vec2(d1[0], d1[1]).mul(time.mul(drift)))).level(0).xy.mul(2).sub(1);
        const b: any = tex.sample(xz.mul(k).add(vec2(d2[0], d2[1]).mul(time.mul(drift))).add(0.37)).level(0).xy.mul(2).sub(1);
        // Two independent samples: their sum has √2 × the RMS — unit RMS per axis, then σᵢ·rᵢ.
        const unit = a.add(b).mul(1 / (Math.SQRT2 * Math.max(slopeRms, 1e-3)));
        slope = slope.add(unit.mul(s2.sqrt().mul(r)));
        unresolved = unresolved.add(s2.mul(float(1).sub(r.mul(r))));
    });
    return { slope, unresolved };
}
