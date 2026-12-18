import { describe, expect, it } from 'vitest';
import { offTarget, yawRate } from './flight';

describe('yawRate', () => {
    it('is the body z rate when level, the body y rate at 90° roll, scaled by 1/cos θ', () => {
        expect(yawRate([0.1, 0.2, 0.3], 0, 0)).toBeCloseTo(0.3);
        expect(yawRate([0, 0.2, 0.3], Math.PI / 2, 0)).toBeCloseTo(0.2);
        expect(yawRate([0, 0, 0.3], 0, Math.PI / 3)).toBeCloseTo(0.6);
    });
});

describe('offTarget', () => {
    it('flags values beyond the per-key tolerance, never missing ones or unknown keys', () => {
        expect(offTarget('height', 0.2, 0.26)).toBe(true);
        expect(offTarget('height', 0.2, 0.24)).toBe(false);
        expect(offTarget('speed', 6, undefined)).toBe(false);
        expect(offTarget('speed', Number.NaN, 6)).toBe(false);
        expect(offTarget('gain', 0, 100)).toBe(false);
    });
});
