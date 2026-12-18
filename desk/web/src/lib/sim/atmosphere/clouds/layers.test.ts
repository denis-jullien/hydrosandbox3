import { describe, expect, it } from 'vitest';
import { DEFAULT_LAYERS, cloudsEnabled, intervalHeights, layer, layerUniformValues, presetLayers } from './layers';

// takram CloudLayers.test.ts (packIntervalHeights), ported.
describe('intervalHeights', () => {
    it('finds the gaps between separate layers', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 1 }), layer({ altitude: 2, height: 1 }), layer({ altitude: 4, height: 1 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [1, 3, 5], max: [2, 4, 6] });
    });
    it('merges intersecting layers', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 3 }), layer({ altitude: 2, height: 1 }), layer({ altitude: 4, height: 2 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [3, 0, 0], max: [4, 0, 0] });
    });
    it('merges contained layers (union)', () => {
        const iv = intervalHeights([layer({ altitude: 0, height: 3 }), layer({ altitude: 2, height: 0 }), layer({ altitude: 4, height: 4 }), layer({ altitude: 6, height: 1 })]);
        expect(iv).toEqual({ min: [3, 0, 0], max: [4, 0, 0] });
    });
});

describe('presetLayers', () => {
    const active = (p: Parameters<typeof presetLayers>[0]) => presetLayers(p).map((l) => l.height > 0);
    it('maps our presets onto takram\'s layers', () => {
        expect(active('cumulus')).toEqual([true, true, false, false]);
        expect(active('cumulus-cirrus')).toEqual([true, true, true, false]);
        expect(active('cirrus')).toEqual([false, false, true, false]);
        expect(active('clear')).toEqual([false, false, false, false]);
    });
    it('empties unused layers (no density)', () => {
        expect(presetLayers('cirrus')[0].densityScale).toBe(0);
    });
    it('clear draws nothing', () => {
        expect(cloudsEnabled('clear')).toBe(false);
        expect(cloudsEnabled('cumulus')).toBe(true);
    });
});

describe('layerUniformValues', () => {
    it('packs takram\'s default layers', () => {
        const v = layerUniformValues(DEFAULT_LAYERS);
        expect(v.minLayerHeights).toEqual([750, 1000, 7500, 0]);
        expect(v.maxLayerHeights).toEqual([1400, 2200, 8000, 0]);
        expect(v.minHeight).toBe(750);
        expect(v.maxHeight).toBe(8000);
        expect(v.shadowBottomHeight).toBe(750);
        expect(v.shadowTopHeight).toBe(2200);
        expect(v.shadowLayerMask).toEqual([1, 1, 0, 0]);
        expect(v.minIntervalHeights[0]).toBe(0);
        expect(v.maxIntervalHeights[0]).toBe(750);
        expect(v.minIntervalHeights[1]).toBe(2200);
        expect(v.maxIntervalHeights[1]).toBe(7500);
    });
    it('has no shadow-casting layer for cirrus only', () => {
        expect(layerUniformValues(presetLayers('cirrus')).shadowTopHeight).toBe(0);
    });
});
