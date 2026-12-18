import { describe, expect, it } from 'vitest';
import { DEFAULTS, SPAWN_K_WGSL, WAKE_BOUND, activeCells, calibrate, substepsFor, waveBound } from './sim';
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

describe('wave height bound (landing test skipped above it)', () => {
    it('is the sum of the live components’ amplitudes (the fade is ≤ 1)', () => {
        const sea = new Float32Array(64 * 2 * 4);
        sea[0] = 0.3; sea[4] = -0.2; sea[8] = 5;          // slots 0, 1 live (n = 2); slot 2 unused
        expect(waveBound(sea, 2)).toBeCloseTo(0.5, 6);                // float32 data
        expect(waveBound(sea, 0)).toBe(0);
    });
    it('adds the wake margin when the wake displaces the surface', () => {
        const sea = new Float32Array(64 * 2 * 4);
        sea[0] = 0.3;                                            // one live component, amplitude 0.3
        expect(waveBound(sea, 1)).toBeCloseTo(0.3, 6);
        expect(waveBound(sea, 1, true)).toBeCloseTo(0.3 + WAKE_BOUND, 6);
    });
});

describe('solver defaults', () => {
    it('one constraint iteration per sub-step (many sub-steps; the spray is sparse)', () => {
        expect(DEFAULTS.iterations).toBe(1);
    });
    // Measured live (fixed 1/60 s load, ~5.4k particles, 6 m/s): 0.6 h → 9 sub-steps, 2.75 ms of GPU a
    // frame; 1.0 h → 6, 1.88 ms (−32 %), no runaway particle (none over 8 m/s, top speed 3.8–4.4 vs
    // 4.4–4.9 m/s), the same live count — the GPU the ROS simulator shares.
    it('sub-steps keep a particle under 1.0 h per step, 1…12', () => {
        expect(substepsFor(1 / 60, 4, 0.01)).toBe(Math.ceil((4 / 60) / 0.01));
        expect(substepsFor(1 / 60, 0, 0.01)).toBe(Math.ceil((1 / 60) / 0.01));
        expect(substepsFor(1 / 60, 3, 0.01)).toBe(5);
        expect(substepsFor(1 / 20, 40, 0.01)).toBe(12);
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
