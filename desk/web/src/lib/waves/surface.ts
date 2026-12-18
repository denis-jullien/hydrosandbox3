// The /fcs/waves sea surface shared by the water, the spray and the wake field: sea.ts's Airy sum
// with the water's vessel-centred fade (Godot's
// vertex_distance_clamped), as a TSL function over a float data texture, plus its CPU twin
// waterHeight(). NED {n}: X_n north, Y_n east; three.js → NED: X_n = −z, Y_n = +x.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { DataTexture, FloatType, NearestFilter, RGBAFormat, Vector2 } from 'three';
import { Fn, If, Loop, cos, distance, float, int, ivec2, max, min, normalize, sin, texture, textureLoad, uniform, vec3 } from 'three/tsl';
import { elevation, type SeaData, type WaveSetData } from './sea';

export const WAVE_FADE_RADIUS = 85;

// One float data texture, 64 slots × 2 rows, RGBA32F, texel-fetched (NearestFilter, no mipmaps),
// fcs-sim CAPACITY = 64. Row 0 = (amplitude, omega, k, direction); row 1 = (phase, 0, 0, 0). Unused
// slots are zero (amplitude 0 → contributes 0).
const SLOTS = 64;

/** η at three.js world (x, z), time t, with the water's fade around the vessel at (cx, cz). */
export function waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number {
    const fade = Math.max(1 - Math.min(Math.hypot(x - cx, z - cz) / WAVE_FADE_RADIUS, 1), 0);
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
    // Live slots (≤ 64): the sum loops over [0, n) only, so a calm sea costs zero iterations.
    n: uniform(0, 'int'),
};

function writeSet(s: WaveSetData): number {
    const n = Math.min(s.amplitude.length, SLOTS);
    if (s.amplitude.length > SLOTS) {
        console.warn(`[waves] ${s.amplitude.length} wave components > ${SLOTS} slots; truncated`);
    }
    for (let i = 0; i < n; i++) {
        const r0 = i * 4;               // row 0
        const r1 = (SLOTS + i) * 4;     // row 1
        seaTexel[r0]     = s.amplitude[i];
        seaTexel[r0 + 1] = s.omega[i];
        seaTexel[r0 + 2] = s.k[i];
        seaTexel[r0 + 3] = s.direction[i];
        seaTexel[r1]     = s.phase[i];
    }
    return n;
}

export function writeSea(data: SeaData): void {
    seaTexel.fill(0);
    (waveUniforms as any).n.value = writeSet(data.current);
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
        // sea.ts elevation(): θ = ω t − k (xN cos μ + yE sin μ) + φ.
        const theta = omega.mul(t).sub(k.mul(xN.mul(cmu).add(yE.mul(smu)))).add(phi).toVar();
        // η += a·cos θ (sea.ts elevation()); ∂θ/∂X_n = −k cos μ, ∂θ/∂Y_n = −k sin μ, so
        // ∂η/∂X_n += a·k·cos μ·sin θ and ∂η/∂Y_n += a·k·sin μ·sin θ.
        const aks = a.mul(k).mul(sin(theta));
        acc.addAssign(vec3(a.mul(cos(theta)), aks.mul(cmu), aks.mul(smu)));
    };
    // Vessel-centred fade — Godot's `vertex_distance_clamped` (clamp(dist, 0, 85)/85 then
    // (1.0 - that) in the multiplier).
    const dist = distance(xz, u.center);
    const fade = max(float(1.0).sub(min(dist.div(u.fadeRadius), float(1.0))), float(0.0)).toVar();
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
