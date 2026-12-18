import { describe, expect, it } from 'vitest';
import { DETAIL_WAVES, detailStrength, minCrossingDeg } from './detailNormals';

describe('DETAIL_WAVES', () => {
    it('10 short waves whose directions cross at ≥ 25° pairwise (no straight lines)', () => {
        expect(DETAIL_WAVES).toHaveLength(10);
        expect(minCrossingDeg(DETAIL_WAVES)).toBeGreaterThanOrEqual(25);
        for (const w of DETAIL_WAVES) expect(w.wavelength).toBeLessThan(3);
    });
});

describe('detailStrength', () => {
    it('is off with foam level 0, grows with the sea state, capped', () => {
        expect(detailStrength(0, 1)).toBe(0);
        expect(detailStrength(1, 1)).toBeGreaterThan(detailStrength(1, 0));
        expect(detailStrength(1, 10)).toBeLessThanOrEqual(1);
    });
});
