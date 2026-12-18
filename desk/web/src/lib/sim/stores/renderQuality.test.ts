import { describe, expect, it } from 'vitest';
import { parseQuality, qualityPreset, refractionSize } from './renderQuality';

describe('qualityPreset', () => {
    it('matches the spec table', () => {
        expect(qualityPreset('low', 2)).toEqual({ dpr: 1, shadowMapSize: 1024, refractionMaxEdge: 1024, refractionScale: 0.5, antialias: 'fxaa' });
        expect(qualityPreset('medium', 2)).toEqual({ dpr: 1.5, shadowMapSize: 2048, refractionMaxEdge: 1536, refractionScale: 1, antialias: 'smaa' });
        expect(qualityPreset('high', 3)).toEqual({ dpr: 2, shadowMapSize: 4096, refractionMaxEdge: 2048, refractionScale: 1, antialias: 'smaa' });
    });
    it('never exceeds the device pixel ratio', () => {
        expect(qualityPreset('high', 1).dpr).toBe(1);
        expect(qualityPreset('medium', 1.25).dpr).toBe(1.25);
    });
});

describe('refractionSize', () => {
    it("the water's refraction prepass: the drawing buffer × the preset's scale, capped at its longest edge", () => {
        expect(refractionSize(722, 800, qualityPreset('medium', 1))).toEqual({ width: 722, height: 800 });   // full on Medium: the foils seen through the water
        expect(refractionSize(722, 800, qualityPreset('low', 1))).toEqual({ width: 361, height: 400 });      // half on Low
        expect(refractionSize(722, 800, qualityPreset('high', 1))).toEqual({ width: 722, height: 800 });     // full on High
        expect(refractionSize(1600, 1000, qualityPreset('high', 2))).toEqual({ width: 2048, height: 1280 }); // capped
        expect(refractionSize(1, 1, qualityPreset('low', 1))).toEqual({ width: 2, height: 2 });               // never empty
    });
});

describe('parseQuality', () => {
    it('defaults to medium on missing or unknown values', () => {
        expect(parseQuality(null)).toBe('medium');
        expect(parseQuality('ultra')).toBe('medium');
        expect(parseQuality('high')).toBe('high');
    });
});

// Under water the surface seen from below shows the scene above from the refraction prepass: at its usual
// size (≤ 1536 px, half on Low) the board came out magnified and jagged. While the underwater path runs it
// is the drawing buffer's size (then the final anti-aliasing smooths it like the rest), capped at 4096.
describe('the refraction prepass under water', () => {
    it('the full drawing buffer on every quality, capped at 4096 px', () => {
        expect(refractionSize(2282, 1352, { ...qualityPreset('low', 1), underwater: true })).toEqual({ width: 2282, height: 1352 });
        expect(refractionSize(2282, 1352, { ...qualityPreset('medium', 1), underwater: true })).toEqual({ width: 2282, height: 1352 });
        const big = refractionSize(3000, 2000, { ...qualityPreset('high', 2), underwater: true });
        expect(Math.max(big.width, big.height)).toBe(4096);
        expect(refractionSize(2282, 1352, qualityPreset('low', 1)).width).toBeLessThanOrEqual(1024);   // unchanged above water
    });
});
