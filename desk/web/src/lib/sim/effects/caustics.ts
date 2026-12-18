// Caustic lines: ridged noise (thin bright lines where the noise crosses zero), two drifting layers at
// different scales — the seabed's (sharpness: the ridges' power).
/* eslint-disable @typescript-eslint/no-explicit-any */
import { abs, float, mx_noise_float, pow, vec3 } from 'three/tsl';

export const CAUSTIC_SHARPNESS_SEABED = 10;

export function causticPattern(q: any, time: any, sharpness: number): any {
    const c1 = abs(mx_noise_float(vec3(q.mul(0.8), time.mul(0.3))));
    const c2 = abs(mx_noise_float(vec3(q.mul(1.7).add(7.1), time.mul(0.23))));
    return pow(float(1).sub(c1), sharpness).add(pow(float(1).sub(c2), sharpness).mul(0.6));
}
