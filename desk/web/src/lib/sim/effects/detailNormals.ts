// Visual-only short-crested detail: 10 short gravity waves in two layers of 5 whose directions
// spread over the circle, so the surface lighting never reads as straight parallel lines. Slopes
// only (normals), strength by the foam/wake level and the sea state.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { cos, uniform, vec2 } from 'three/tsl';

export const DETAIL_WAVES = [
    { dirDeg: 0, wavelength: 2.3, amp: 0.012 }, { dirDeg: 72, wavelength: 1.9, amp: 0.010 },
    { dirDeg: 144, wavelength: 2.1, amp: 0.011 }, { dirDeg: 216, wavelength: 1.7, amp: 0.009 },
    { dirDeg: 288, wavelength: 2.0, amp: 0.010 }, { dirDeg: 36, wavelength: 0.9, amp: 0.004 },
    { dirDeg: 108, wavelength: 0.75, amp: 0.0035 }, { dirDeg: 180, wavelength: 0.85, amp: 0.004 },
    { dirDeg: 252, wavelength: 0.7, amp: 0.003 }, { dirDeg: 324, wavelength: 0.8, amp: 0.0035 },
] as const;

export function minCrossingDeg(waves: readonly { dirDeg: number }[]): number {
    let m = 180;
    for (let i = 0; i < waves.length; i++) {
        for (let j = i + 1; j < waves.length; j++) {
            const d = Math.abs(((waves[i].dirDeg - waves[j].dirDeg + 540) % 360) - 180);
            m = Math.min(m, d);
        }
    }
    return m;
}

/** 0…1 from the effective foam / wake level and the significant wave height (m). */
export const detailStrength = (foamLevel: number, seaHeightM: number): number =>
    foamLevel === 0 ? 0 : Math.min(1, foamLevel * (0.5 + (Math.min(seaHeightM, 1.5) / 1.5) * 0.5));

export const detail = { strength: uniform(0) };

const G = 9.81;
/** Σ slope (∂h/∂x, ∂h/∂z) of the detail waves at world xz, time t (deep-water dispersion). */
export const detailSlope = (xz: any, t: any): any => {
    let s: any = vec2(0, 0);
    for (const w of DETAIL_WAVES) {
        const k = (2 * Math.PI) / w.wavelength, om = Math.sqrt(G * k);
        const dx = Math.cos((w.dirDeg * Math.PI) / 180), dz = Math.sin((w.dirDeg * Math.PI) / 180);
        const phase = xz.x.mul(k * dx).add(xz.y.mul(k * dz)).sub(t.mul(om));
        s = s.add(vec2(dx, dz).mul(cos(phase).mul(-w.amp * k)));
    }
    return s.mul(detail.strength);
};
