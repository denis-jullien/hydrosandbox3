import { describe, expect, it } from 'vitest';
import { SAA_K, SAA_MAX, specularAARoughness } from './specularAA';

// Kaplanyan & Hoffman 2016: the normal's per-pixel variance adds to the GGX α² (α = roughness²).
const expected = (r: number, d2: number) => Math.min(1, (r ** 4 + Math.min(SAA_K * d2, SAA_MAX)) ** 0.25);

describe("specular AA (the water's highlight widened where its ripples are finer than a pixel)", () => {
    it('a flat normal leaves the roughness unchanged', () => {
        expect(specularAARoughness(0.02, 0, 0)).toBeCloseTo(0.02, 12);
    });
    it('the added variance is capped (SAA_MAX)', () => {
        expect(specularAARoughness(0.02, 50, 50)).toBeCloseTo(expected(0.02, 100), 12);
        expect(specularAARoughness(0.02, 50, 50)).toBeCloseTo(specularAARoughness(0.02, 500, 500), 12);
    });
    it('grows with the normal derivatives', () => {
        const a = specularAARoughness(0.02, 0.001, 0.001), b = specularAARoughness(0.02, 0.01, 0.01);
        expect(a).toBeGreaterThan(0.02);
        expect(b).toBeGreaterThan(a);
        expect(a).toBeCloseTo(expected(0.02, 0.002), 12);
    });
});
