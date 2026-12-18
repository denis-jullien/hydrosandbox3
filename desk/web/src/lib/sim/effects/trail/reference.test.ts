import { describe, expect, it } from 'vitest';
import { BLUR_W_MAX, D_F, D_T, FOAM_GAIN, RENDER_FOAM, TAU_B, TAU_T, blurWeight, tauFoam } from './params';
import { RefTrail, tent } from './reference';

describe('trail decay', () => {
    it('T and B at their lifetimes; F from 2 s dense to 10 s thin', () => {
        const r = new RefTrail(8, 0.05);
        r.T.fill(1); r.B.fill(1);
        for (let s = 0; s < 1200; s++) r.step(1 / 60);                   // 20 s
        expect(r.T[0]).toBeCloseTo(Math.exp(-20 / TAU_T), 3);
        expect(r.B[0]).toBeCloseTo(Math.exp(-20 / TAU_B), 3);
        expect(tauFoam(1)).toBeCloseTo(2, 9);
        expect(tauFoam(0.05)).toBeCloseTo(10, 9);
        expect(tauFoam(0.3)).toBeGreaterThan(tauFoam(0.5));
    });
});

describe('trail spread (Poseidon tent, physical diffusion)', () => {
    it('the tent conserves the total', () => {
        const n = 32, f = new Float64Array(n * n).map((_, i) => (i * 7919) % 13);
        const t = tent(f, n);
        expect(t.reduce((a, b) => a + b, 0)).toBeCloseTo(f.reduce((a, b) => a + b, 0), 9);
    });
    it('variance grows at 2·D per second whatever the cell size and frame rate', () => {
        for (const [dx, dt] of [[0.05, 1 / 60], [0.1, 1 / 30]] as const) {
            const n = 128, r = new RefTrail(n, dx, { decay: false });
            r.T[n / 2 + (n / 2) * n] = 1;
            for (let s = 0; s < Math.round(2 / dt); s++) r.step(dt);         // 2 s
            let m2 = 0, sum = 0;
            for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) {
                const v = r.T[x + z * n]; sum += v; m2 += v * ((x - n / 2) * dx) ** 2;
            }
            expect(m2 / sum / (2 * D_T * 2)).toBeCloseTo(1, 1);
        }
    });
    it('the blend weight never exceeds 0.3', () => {
        expect(blurWeight(1, 1, 0.01)).toBe(BLUR_W_MAX);
    });
});

describe('foam area compensation (FOAM_GAIN)', () => {
    it("a disk at twice the render threshold keeps 90–110 % of its white area after 10 s of spread", () => {
        const n = 256, dx = 0.05, r = new RefTrail(n, dx, { decay: false });
        let area0 = 0;
        for (let z = 0; z < n; z++) for (let x = 0; x < n; x++) {
            const d = Math.hypot((x - n / 2) * dx, (z - n / 2) * dx);
            const f = 2 * RENDER_FOAM * Math.min(1, Math.max(0, (0.55 - d) / 0.1));
            if (f > RENDER_FOAM) area0++;
            r.F[x + z * n] = FOAM_GAIN * f;
        }
        for (let s = 0; s < 600; s++) r.step(1 / 60);
        const area = r.F.filter((v) => v > RENDER_FOAM).length;
        expect(area / area0).toBeGreaterThan(0.9);
        expect(area / area0).toBeLessThan(1.1);
        void D_F;
    });
});
