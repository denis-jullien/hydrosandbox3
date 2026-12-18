// takram clouds.frag scattering: two-lobe Henyey-Greenstein phase function and the multi-octave
// multiple-scattering approximation (Wrenninge, "Oz: The Great and Volumetric").
/* eslint-disable @typescript-eslint/no-explicit-any */
import { dot, exp, float, max, pow, vec2 } from 'three/tsl';

type N = any;
const RECIPROCAL_PI4 = 0.07957747154594767;
const G = [0.7, -0.2];      // SCATTER_ANISOTROPY_1 / _2
const LOBE_MIX = 0.5;       // SCATTER_ANISOTROPY_MIX

const henyeyGreenstein = (g: N, cosTheta: N): N => {
    const g2 = g.mul(g);
    return g2.oneMinus().div(max(vec2(1e-7), pow(g2.add(1).sub(g.mul(2).mul(cosTheta)), vec2(1.5)))).mul(RECIPROCAL_PI4);
};

/** Phase function with the anisotropy attenuated (Frostbite-style) by `attenuation`. */
export const phaseFunction = (cosTheta: N, attenuation = 1): N =>
    dot(henyeyGreenstein(vec2(G[0] * attenuation, G[1] * attenuation), cosTheta), vec2(1 - LOBE_MIX, LOBE_MIX));

/** The octaves' phase values (constant along a ray): evaluate once, before the march. */
export function octavePhases(cosTheta: N, octaves: number): N[] {
    const out: N[] = [];
    for (let i = 0, c = 1; i < octaves; i++, c *= 0.5) out.push(phaseFunction(cosTheta, c).toVar());
    return out;
}

/** Σ aⁱ·exp(−τ·bⁱ)·phase(cⁱ), a = b = c = 0.5. */
export function multipleScattering(opticalDepth: N, phases: N[]): N {
    let s: N = float(0);
    phases.forEach((p, i) => {
        const k = 0.5 ** i;
        s = s.add(exp(opticalDepth.mul(-k)).mul(p).mul(k));
    });
    return s;
}
