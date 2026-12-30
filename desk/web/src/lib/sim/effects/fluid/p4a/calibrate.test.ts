import { describe, expect, it } from 'vitest';
import { DEFAULTS, SPAWN_K_WGSL, activeCells, calibrate } from './sim';
import { SPAWN_K } from '../../sheet';

describe('Particles4All lattice calibration', () => {
    it('puts a full lattice particle at the rest density (poly6 over h = 2d)', () => {
        const d = 0.005, rho0 = 1000, h = 2 * d;
        const { mass } = calibrate(d, rho0);
        const poly6 = 315 / (64 * Math.PI * h ** 9);
        let rho = 0;
        for (let i = -2; i <= 2; i++) for (let j = -2; j <= 2; j++) for (let k = -2; k <= 2; k++) {
            const r2 = (i * i + j * j + k * k) * d * d;
            if (r2 < h * h) rho += mass * poly6 * (h * h - r2) ** 3;
        }
        expect(rho / rho0).toBeCloseTo(1, 9);
        expect(mass).toBeGreaterThan(0.5 * rho0 * d ** 3);
        expect(mass).toBeLessThan(2 * rho0 * d ** 3);
    });
    it('gives a positive, finite λ denominator that scales with the spacing', () => {
        const a = calibrate(0.005, 1000).denomRest, b = calibrate(0.01, 1000).denomRest;
        expect(a).toBeGreaterThan(0);
        expect(Number.isFinite(a)).toBe(true);
        expect(b).toBeGreaterThan(0);
        expect(a / b).toBeCloseTo(4, 1);             // |∇C|² ∝ 1/h² at fixed ρ0
    });
});

describe('solver defaults', () => {
    it('one constraint iteration per sub-step (the spray is sparse)', () => {
        expect(DEFAULTS.iterations).toBe(1);
    });
});

describe('spawn layout', () => {
    it('the kernels\' spawn node count is the sheet\'s', () => {
        expect(SPAWN_K_WGSL).toBe(SPAWN_K);
    });
});

describe("the hash table's size for the live particles", () => {
    it('a power of two at least twice the live and new particles, between 4096 and the allocated table', () => {
        expect(activeCells(0, 0, 1 << 18)).toBe(4096);
        expect(activeCells(12000, 2000, 1 << 18)).toBe(32768);
        expect(activeCells(16384, 0, 1 << 18)).toBe(32768);
        expect(activeCells(16385, 0, 1 << 18)).toBe(65536);
        expect(activeCells(200000, 5000, 1 << 18)).toBe(1 << 18);
    });
});
