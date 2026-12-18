import { describe, expect, it } from 'vitest';
import { sunDirection } from './sun';

describe('sunDirection', () => {
    it('maps azimuth from north clockwise onto three (E, U, −N)', () => {
        const [nx, , nz] = sunDirection(0, 0);
        expect(nx).toBeCloseTo(0); expect(nz).toBeCloseTo(-1);          // north
        const [ex, , ez] = sunDirection(0, 90);
        expect(ex).toBeCloseTo(1); expect(ez).toBeCloseTo(0);           // east
        const [sx, , sz] = sunDirection(0, 180);
        expect(sx).toBeCloseTo(0); expect(sz).toBeCloseTo(1);           // south
    });
    it('is the zenith at 90° and a unit vector below the horizon', () => {
        const z = sunDirection(90, 123);
        expect(z[1]).toBeCloseTo(1);
        const b = sunDirection(-5, 270);
        expect(Math.hypot(...b)).toBeCloseTo(1);
        expect(b[1]).toBeLessThan(0);
        expect(b.every(Number.isFinite)).toBe(true);
    });
});
