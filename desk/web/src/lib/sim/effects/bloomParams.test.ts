import { describe, expect, it } from 'vitest';
import { BLOOM_CLAMP, BLOOM_THRESHOLD, bloomClamp, bloomThreshold } from './bloomParams';

describe('the bloom threshold follows the exposure (only what renders brighter than white blooms)', () => {
    it('in HDR units: the exposed threshold divided by the exposure', () => {
        expect(bloomThreshold(1)).toBeCloseTo(BLOOM_THRESHOLD, 12);
        expect(bloomThreshold(2)).toBeCloseTo(BLOOM_THRESHOLD / 2, 12);
    });
    it('a zero exposure is guarded', () => {
        expect(Number.isFinite(bloomThreshold(0))).toBe(true);
    });
});

describe("the bloom's input clamp (the sun's disc is thousands of times white: unclamped it floods the frame)", () => {
    it('in HDR units: the exposed clamp divided by the exposure, above the threshold', () => {
        expect(bloomClamp(2)).toBeCloseTo(BLOOM_CLAMP / 2, 12);
        expect(bloomClamp(1)).toBeGreaterThan(bloomThreshold(1));
    });
});
