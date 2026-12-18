import { describe, expect, it } from 'vitest';
import { RIPPLE_LAYERS, layerWeights } from './rainRipples';

describe('rain ripple layers (Lagarde 2013)', () => {
    it('four time-shifted layers switch on one after another with the landing intensity', () => {
        expect(RIPPLE_LAYERS).toBe(4);
        expect(layerWeights(0)).toEqual([0, 0, 0, 0]);
        expect(layerWeights(0.25)).toEqual([1, 0, 0, 0]);
        expect(layerWeights(0.5)).toEqual([1, 1, 0, 0]);
        expect(layerWeights(1)).toEqual([1, 1, 1, 1]);
        const w = layerWeights(0.6);
        expect(w[2]).toBeCloseTo(0.4, 10);
        expect(w[3]).toBe(0);
    });
});
