import { describe, expect, it } from 'vitest';
import { ATMOSPHERE_EXPOSURE_KNOTS, atmosphereExposure } from './exposure';

describe('atmosphereExposure', () => {
    it('has measured knots from −18° (night) to 90° and hits them', () => {
        expect(ATMOSPHERE_EXPOSURE_KNOTS.length).toBeGreaterThanOrEqual(6);
        expect(ATMOSPHERE_EXPOSURE_KNOTS[0][0]).toBe(-18);
        expect(ATMOSPHERE_EXPOSURE_KNOTS.at(-1)![0]).toBe(90);
        for (const [e, x] of ATMOSPHERE_EXPOSURE_KNOTS) expect(atmosphereExposure(e)).toBeCloseTo(x, 6);
    });
    it('decreases as the sun rises and clamps outside the table (night uses −18°)', () => {
        const xs = [-18, -12, -9, -6, -1, 1, 4, 10, 25, 50, 90].map(atmosphereExposure);
        for (let i = 1; i < xs.length; i++) expect(xs[i]).toBeLessThan(xs[i - 1]);
        expect(atmosphereExposure(-40)).toBe(atmosphereExposure(-18));
    });
    it('puts the deep-twilight knot at −5°, where it was measured (the manual slider minimum)', () => {
        expect(atmosphereExposure(-5)).toBeCloseTo(45.9, 6);
    });
});
