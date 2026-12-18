// CPU reference of one trail step (tests only): Poseidon's tent spread blended at the physical
// diffusion, then decay, per channel — as trailField.ts on the GPU.
import { D_B, D_F, D_T, TAU_B, TAU_FLOOR, TAU_R, TAU_T, blurWeight, tauFoam } from './params';

/** Toroidal 3×3 tent: centre 0.25, edges 0.125, corners 0.0625 (second moment 0.5 texel²). */
export function tent(f: Float64Array, n: number): Float64Array {
    const out = new Float64Array(f.length), at = (x: number, z: number) => f[((z + n) % n) * n + ((x + n) % n)];
    for (let z = 0; z < n; z++) for (let x = 0; x < n; x++)
        out[x + z * n] = 0.25 * at(x, z) + 0.125 * (at(x + 1, z) + at(x - 1, z) + at(x, z + 1) + at(x, z - 1))
            + 0.0625 * (at(x + 1, z + 1) + at(x - 1, z + 1) + at(x + 1, z - 1) + at(x - 1, z - 1));
    return out;
}

export class RefTrail {
    readonly T: Float64Array; readonly F: Float64Array; readonly B: Float64Array; readonly R: Float64Array;
    private readonly decay: boolean;
    constructor(readonly n: number, readonly dx: number, opts: { decay?: boolean } = {}) {
        this.T = new Float64Array(n * n); this.F = new Float64Array(n * n); this.B = new Float64Array(n * n); this.R = new Float64Array(n * n);
        this.decay = opts.decay ?? true;
    }
    step(dt: number): void {
        const blend = (f: Float64Array, D: number) => {
            const w = blurWeight(D, dt, this.dx), t = tent(f, this.n);
            for (let i = 0; i < f.length; i++) f[i] += (t[i] - f[i]) * w;
        };
        blend(this.T, D_T); blend(this.F, D_F); blend(this.B, D_B);
        if (!this.decay) return;
        const k = (tau: number) => Math.exp(-dt / Math.max(tau, TAU_FLOOR));
        for (let i = 0; i < this.T.length; i++) {
            this.T[i] *= k(TAU_T); this.B[i] *= k(TAU_B); this.R[i] *= k(TAU_R); this.F[i] *= k(tauFoam(this.F[i]));
        }
    }
}
