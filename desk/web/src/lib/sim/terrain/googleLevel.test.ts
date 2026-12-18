import { describe, expect, it } from 'vitest';
import { MIN_SEA_HITS, SEA_PROBES, seaLiftFrom } from './googleLevel';

describe("levelling on Google's sea", () => {
    it('lifts by minus the median sea height (the geoid-to-ellipsoid gap, ~50 m at Valencia)', () => {
        expect(seaLiftFrom([49.6, 49.8, 49.7])).toBeCloseTo(-49.7, 9);
        expect(seaLiftFrom([49.6, 49.8, 49.7, 49.9])).toBeCloseTo(-49.75, 9);
    });

    it('a moored ship under one probe does not lift the sea (the median ignores it)', () => {
        expect(seaLiftFrom([49.7, 61.0, 49.7, 49.6, 49.8])).toBeCloseTo(-49.7, 9);
    });

    it('too few hits: no lift yet', () => {
        expect(MIN_SEA_HITS).toBe(3);
        expect(seaLiftFrom([49.7, 49.8])).toBeNull();
        expect(seaLiftFrom([])).toBeNull();
    });

    it('probes the location and four points 30 m around it', () => {
        expect(SEA_PROBES).toEqual([[0, 0], [30, 0], [-30, 0], [0, 30], [0, -30]]);
    });
});
