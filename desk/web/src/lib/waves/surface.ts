// The sea of the plant shared by the water, the spray and the wake field: sea.ts's sum of all
// components, at full height near the vessel and faded out far from it, as a TSL function over a
// uniform array, plus its CPU twin waterHeight(). NED {n}: X_n north, Y_n east; three.js → NED: X_n = −z, Y_n = +x.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { Vector2, Vector4 } from 'three';
import { Fn, If, Loop, clamp, cos, float, int, length, normalize, sin, uniform, uniformArray, vec3 } from 'three/tsl';
import { SEA_ROWS, elevation, fadeWeight, heightBound, type SeaData } from './sea';

/** The sea has its full height to WAVE_FULL_RADIUS (m) from the vessel, then goes linearly to zero at
 *  WAVE_FADE_RADIUS (Godot's vertex_distance_clamped has 85 m). No source for the 45 m. */
export const WAVE_FULL_RADIUS = 45;
export const WAVE_FADE_RADIUS = 85;

// SEA_ROWS slots of vec4 (16 kB, a uniform array for the TSL sum; the spray has its own copy): for each
// component (amplitude × its weight in the fade, k cos χ, k sin χ, its phase ψ at the vessel now).
// The phase is made here each frame in float64, so a shader does one fetch, one cosine and one sine for
// each component, and its float32 sum keeps its precision hours into a run and far from the origin.
// The live slots are [0, n): in a fade the sea before, then the sea after; else the sea in use.
const SLOTS = SEA_ROWS;

const distanceFade = (d: number): number =>
    Math.min(1, Math.max(0, (WAVE_FADE_RADIUS - d) / (WAVE_FADE_RADIUS - WAVE_FULL_RADIUS)));

/** η at three.js world (x, z), time t, with the water's fade around the vessel at (cx, cz). */
export function waterHeight(sea: SeaData, x: number, z: number, t: number, cx: number, cz: number): number {
    const fade = distanceFade(Math.hypot(x - cx, z - cz));
    return fade === 0 ? 0 : elevation(sea, -z, x, t) * fade;
}

export const seaTexel = new Float32Array(SLOTS * 4);
const slots = Array.from({ length: SLOTS }, () => new Vector4());
const seaSlots: any = uniformArray(slots, 'vec4');

export const waveUniforms = {
    /** The vessel's world x/z of writeSea: the fade centre and the origin of the phases. */
    center: uniform(new Vector2()),
    fadeRadius: uniform(WAVE_FADE_RADIUS),
    // Live slots (≤ SLOTS): the sum loops over [0, n) only, so a calm sea costs zero iterations.
    n: uniform(0, 'int'),
};

/** The height bound of the sea in the slots (`heightBound`, m), for the spray. */
export const seaBound = { value: 0 };

/** The sea at sim time t with the vessel at three.js world (cx, cz), for the shaders of this frame. */
export function writeSea(sea: SeaData, t: number, cx: number, cz: number): void {
    waveUniforms.center.value.set(cx, cz);
    const weight = fadeWeight(sea, t);
    let n = 0;
    for (const [set, w] of [[sea.before, 1 - weight], [sea.after, weight]] as const) {
        if (w === 0) continue;
        const count = Math.min(set.amplitude.length, SLOTS - n);
        if (count < set.amplitude.length) {
            console.warn(`[waves] more than ${SLOTS} components: ${set.amplitude.length - count} left out`);
        }
        for (let i = 0; i < count; i++, n++) {
            seaTexel[4 * n]     = w * set.amplitude[i];
            seaTexel[4 * n + 1] = set.kN[i];
            seaTexel[4 * n + 2] = set.kE[i];
            seaTexel[4 * n + 3] = (set.kN[i] * -cz + set.kE[i] * cx - set.omega[i] * t + set.phase[i]) % (2 * Math.PI);
        }
    }
    for (let i = 0; i < n; i++) slots[i].fromArray(seaTexel, 4 * i);
    waveUniforms.n.value = n;
    seaBound.value = heightBound(sea);
}

// One-pass sea: returns vec3(η, ∂η/∂X_n, ∂η/∂Y_n) at three.js world xz, with the vessel-centred fade on
// all three. The sum is sea.ts's elevation() term by term, from the vessel; the gradient is analytic.
export const waveSurface = Fn(([xz]: [any]) => {
    const u = waveUniforms;
    const fromVessel: any = xz.sub(u.center).toVar();
    // three.js → NED: X_n = −z, Y_n = +x.
    const xN = fromVessel.y.negate().toVar(), yE = fromVessel.x.toVar();
    const acc = vec3(0, 0, 0).toVar();
    const fade = clamp(u.fadeRadius.sub(length(fromVessel)).div(u.fadeRadius.sub(WAVE_FULL_RADIUS)), 0, 1).toVar();
    // Slots [0, n), summed only where the fade leaves something: beyond it (most of the visible water
    // from a low camera) the sum was computed, then × 0.
    If(fade.greaterThan(0), () => {
        Loop({ start: int(0), end: u.n, condition: '<' }, ({ i }: { i: any }) => {
            const c: any = seaSlots.element(i).toVar();   // (a, kN, kE, ψ at the vessel)
            const psi = c.y.mul(xN).add(c.z.mul(yE)).add(c.w).toVar();
            // η += a cos ψ; ∂η/∂X_n −= a kN sin ψ; ∂η/∂Y_n −= a kE sin ψ.
            const s = c.x.mul(sin(psi)).negate().toVar();
            acc.addAssign(vec3(c.x.mul(cos(psi)), s.mul(c.y), s.mul(c.z)));
        });
    });
    return acc.mul(fade);
});

// World-space macro normal from the one-pass gradient: y = η(x_w, z_w) with x_w = Y_n,
// z_w = −X_n, so ∂η/∂x_w = ∂η/∂Y_n, ∂η/∂z_w = −∂η/∂X_n and n = normalize(−∂η/∂x_w, 1, −∂η/∂z_w).
export const macroNormal = Fn(([xz]: [any]) => {
    const s: any = waveSurface(xz);
    return normalize(vec3(s.z.negate(), float(1), s.y));
});
