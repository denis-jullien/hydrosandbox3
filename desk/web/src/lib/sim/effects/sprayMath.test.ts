import { describe, expect, it } from 'vitest';
import { SPRAY_BUDGET, froudeRamp, sprayRate } from './sprayMath';

describe('froudeRamp', () => {
    it('0 below chord Froude 1, 1 above 3, smooth between', () => {
        expect(froudeRamp(0.5)).toBe(0);
        expect(froudeRamp(4)).toBe(1);
        expect(froudeRamp(2)).toBeCloseTo(0.5, 6);
    });
});

describe('sprayRate', () => {
    it('follows Chapman: ∝ (t/c)·Fr_c·ρ·U·t², zero at rest', () => {
        const e = { flowSpeed: 10, chord: 0.2, thickness: 0.024 };
        const g = 9.81, frc = 10 / Math.sqrt(g * 0.2);
        expect(sprayRate(e)).toBeCloseTo(0.37 * (0.024 / 0.2) * frc * 1000 * 10 * 0.024 ** 2, 6);
        expect(sprayRate({ ...e, flowSpeed: 0 })).toBe(0);
        expect(sprayRate({ ...e, thickness: 0 })).toBe(0);
    });
    it('grows faster than linearly with speed (Fr_c and U)', () => {
        const e = { chord: 0.2, thickness: 0.024 };
        expect(sprayRate({ ...e, flowSpeed: 12 })).toBeGreaterThan(sprayRate({ ...e, flowSpeed: 6 }) * 3);
    });
});

describe('SPRAY_BUDGET (fluid particles)', () => {
    it('none on Low, 16k on Medium, 65k on High', () => {
        expect(SPRAY_BUDGET.low).toBe(0);
        expect(SPRAY_BUDGET.medium).toBe(16384);
        expect(SPRAY_BUDGET.high).toBe(65536);
    });
});
