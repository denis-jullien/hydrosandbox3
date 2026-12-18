import { describe, expect, it } from 'vitest';
import { cubeSphereUv, weatherUvDelta } from './globeUv';

describe('cubeSphereUv', () => {
    it('maps each cube face centre to (0.5, 0.5)', () => {
        for (const [x, y, z] of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
            const [u, v] = cubeSphereUv(x * 7e6, y * 7e6, z * 7e6);
            expect(u).toBeCloseTo(0.5, 9);
            expect(v).toBeCloseTo(0.5, 9);
        }
    });
    it('stays in [0, 1] and moves continuously within a face', () => {
        const p = [4.36e6, 0.505e6, 4.61e6]; // ≈ Lake Geneva, ECEF metres
        const [u0, v0] = cubeSphereUv(p[0], p[1], p[2]);
        const [u1, v1] = cubeSphereUv(p[0] + 100, p[1], p[2]);
        for (const c of [u0, v0]) {
            expect(c).toBeGreaterThanOrEqual(0);
            expect(c).toBeLessThanOrEqual(1);
        }
        expect(Math.hypot(u1 - u0, v1 - v0)).toBeGreaterThan(0);
        expect(Math.hypot(u1 - u0, v1 - v0)).toBeLessThan(1e-4);
    });
});

describe('weatherUvDelta', () => {
    const p = { x: 4.36e6, y: 0.505e6, z: 4.61e6 };
    it('is zero at rest and linear in dt', () => {
        expect(weatherUvDelta(p, { x: 0, y: 0, z: 0 }, 1)).toEqual([0, 0]);
        const v = { x: 10, y: -5, z: 3 };
        const [a, b] = weatherUvDelta(p, v, 1);
        const [c, d] = weatherUvDelta(p, v, 2);
        expect(c).toBeCloseTo(2 * a, 12);
        expect(d).toBeCloseTo(2 * b, 12);
        expect(Math.hypot(a, b)).toBeGreaterThan(0);
    });
});
