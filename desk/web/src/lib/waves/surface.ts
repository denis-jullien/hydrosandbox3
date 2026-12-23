// The sea of the plant shared by the water, the spray and the wake field: sea.ts's sum of all
// components, at full height near the vessel and faded out far from it, as a TSL function over a
// float data texture, plus its CPU twin waterHeight(). NED {n}: X_n north, Y_n east; three.js → NED: X_n = −z, Y_n = +x.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DataTexture, FloatType, NearestFilter, RGBAFormat, Vector2 } from 'three';
import { Fn, If, Loop, clamp, cos, distance, float, int, ivec2, normalize, sin, texture, textureLoad, uniform, vec3 } from 'three/tsl';
import { SEA_ROWS, elevation, fadeWeight, heightBound, type SeaData } from './sea';

/** The sea has its full height to WAVE_FULL_RADIUS (m) from the vessel, then goes linearly to zero at
 *  WAVE_FADE_RADIUS (Godot's vertex_distance_clamped has 85 m). No source for the 45 m. */
export const WAVE_FULL_RADIUS = 45;
export const WAVE_FADE_RADIUS = 85;

// One float data texture, SEA_ROWS slots × 2 rows, RGBA32F, texel-fetched (NearestFilter, no mipmaps).
// Row 0 = (amplitude × its weight in the fade, omega, k, direction); row 1 = (phase, 0, 0, 0). The
// live slots are [0, n): in a fade the sea before, then the sea after; else the sea in use.
const SLOTS = SEA_ROWS;

const distanceFade = (d: number): number =>
    Math.min(1, Math.max(0, (WAVE_FADE_RADIUS - d) / (WAVE_FADE_RADIUS - WAVE_FULL_RADIUS)));

/** η at three.js world (x, z), time t, with the water's fade around the vessel at (cx, cz). */
export function waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number {
    const fade = distanceFade(Math.hypot(x - cx, z - cz));
    return fade === 0 ? 0 : elevation(sea, -z, x, t) * fade;
}

export const seaTexel = new Float32Array(SLOTS * 2 * 4);
export const seaTexture = new DataTexture(seaTexel, SLOTS, 2, RGBAFormat, FloatType);
seaTexture.minFilter = NearestFilter;
seaTexture.magFilter = NearestFilter;
seaTexture.generateMipmaps = false;
seaTexture.needsUpdate = true;

export const waveUniforms = {
    /** The shared local sim clock (poseTracker.currentSimT()). */
    t: uniform(0.0),
    /** The vessel's world x/z (the fade centre). */
    center: uniform(new Vector2()),
    fadeRadius: uniform(WAVE_FADE_RADIUS),
    // Live slots (≤ SLOTS): the sum loops over [0, n) only, so a calm sea costs zero iterations.
    n: uniform(0, 'int'),
};

/** The height bound of the sea in the texture (`heightBound`, m), for the spray. */
export const seaBound = { value: 0 };

let written: SeaData | null = null;
let writtenWeight = -1;

/** The sea at sim time t in the texture. Call it each frame: it writes only a new sea, and each
 *  frame of a fade. */
export function writeSea(sea: SeaData, t: number): void {
    const weight = fadeWeight(sea, t);
    if (sea === written && weight === writtenWeight) return;
    written = sea;
    writtenWeight = weight;
    let n = 0;
    for (const [set, w] of [[sea.before, 1 - weight], [sea.after, weight]] as const) {
        if (w === 0) continue;
        const count = Math.min(set.amplitude.length, SLOTS - n);
        if (count < set.amplitude.length) {
            console.warn(`[waves] more than ${SLOTS} components: ${set.amplitude.length - count} left out`);
        }
        for (let i = 0; i < count; i++, n++) {
            const r0 = n * 4;
            seaTexel[r0]     = w * set.amplitude[i];
            seaTexel[r0 + 1] = set.omega[i];
            seaTexel[r0 + 2] = set.k[i];
            seaTexel[r0 + 3] = set.direction[i];
            seaTexel[(SLOTS + n) * 4] = set.phase[i];
        }
    }
    (waveUniforms as any).n.value = n;
    seaBound.value = heightBound(sea);
    seaTexture.needsUpdate = true;
}

const t_sea = texture(seaTexture);

// One-pass sea: returns vec3(η, ∂η/∂X_n, ∂η/∂Y_n) at three.js world xz, vessel-centred fade applied
// to all three. The fields are sea.ts's elevation() term by term (NED {n}: X_n north, Y_n east, μ
// from north toward east); the gradient is analytic.
export const waveSurface = Fn(([xz]: [any]) => {
    const u = waveUniforms;
    // three.js → NED: X_n = −z, Y_n = +x.
    const xN = xz.y.negate().toVar();
    const yE = xz.x.toVar();
    const t = u.t;
    const acc = vec3(0, 0, 0).toVar();
    const addSlot = (i: any) => {
        // `any`: @types/three 0.186 types the texel swizzles below as vec3 (they are floats).
        const row0: any = textureLoad(t_sea, ivec2(i, int(0)));   // (amplitude, omega, k, direction)
        const row1: any = textureLoad(t_sea, ivec2(i, int(1)));   // (phase, 0, 0, 0)
        const a = row0.x, omega = row0.y, k = row0.z, mu = row0.w;
        const phi = row1.x;
        const cmu = cos(mu).toVar();
        const smu = sin(mu).toVar();
        // sea.ts elevation(): ψ = k (xN cos μ + yE sin μ) − ω t + φ.
        const psi = k.mul(xN.mul(cmu).add(yE.mul(smu))).sub(omega.mul(t)).add(phi).toVar();
        // η += a·cos ψ; ∂ψ/∂X_n = k cos μ, ∂ψ/∂Y_n = k sin μ, so ∂η/∂X_n −= a·k·cos μ·sin ψ and
        // ∂η/∂Y_n −= a·k·sin μ·sin ψ.
        const aks = a.mul(k).mul(sin(psi)).negate();
        acc.addAssign(vec3(a.mul(cos(psi)), aks.mul(cmu), aks.mul(smu)));
    };
    // The vessel-centred fade: distanceFade().
    const dist = distance(xz, u.center);
    const fade = clamp(u.fadeRadius.sub(dist).div(u.fadeRadius.sub(WAVE_FULL_RADIUS)), 0, 1).toVar();
    // Slots [0, n), summed only where the fade leaves something: beyond it (most of the visible water
    // from a low camera) the sum was computed, then × 0.
    If(fade.greaterThan(0), () => {
        Loop({ start: int(0), end: u.n, condition: '<' }, ({ i }: { i: any }) => addSlot(i));
    });
    return acc.mul(fade);
});

// World-space macro normal from the one-pass gradient: y = η(x_w, z_w) with x_w = Y_n,
// z_w = −X_n, so ∂η/∂x_w = ∂η/∂Y_n, ∂η/∂z_w = −∂η/∂X_n and n = normalize(−∂η/∂x_w, 1, −∂η/∂z_w).
export const macroNormal = Fn(([xz]: [any]) => {
    const s: any = waveSurface(xz);
    return normalize(vec3(s.z.negate(), float(1), s.y));
});
