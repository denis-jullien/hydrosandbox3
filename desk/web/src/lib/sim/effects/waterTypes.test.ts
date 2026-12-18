import { describe, expect, it } from 'vitest';
import { WATER_TYPES, effectiveSigma, resolveWaterType } from './waterTypes';

describe('resolveWaterType', () => {
    it('picks the type from the location preset under auto', () => {
        expect(resolveWaterType('auto', 'lake-geneva')).toBe('lake');
        expect(resolveWaterType('auto', 'mediterranean')).toBe('ocean');
        expect(resolveWaterType('auto', 'north-sea')).toBe('coastal');
        expect(resolveWaterType('auto', 'custom')).toBe('ocean');
    });
    it('an explicit choice wins', () => {
        expect(resolveWaterType('coastal', 'lake-geneva')).toBe('coastal');
    });
});

describe('WATER_TYPES', () => {
    it('attenuate red most (water absorbs red), ocean clearest in blue, coastal murkiest', () => {
        for (const t of Object.values(WATER_TYPES)) expect(t.sigma[0]).toBeGreaterThan(t.sigma[2]);
        expect(WATER_TYPES.ocean.sigma[2]).toBeLessThan(WATER_TYPES.lake.sigma[2]);
        expect(WATER_TYPES.coastal.sigma[1]).toBeGreaterThan(WATER_TYPES.lake.sigma[1]);
    });
    it('keeps 1 m of water readable at visibility 1 (foils 0.3–1 m deep): green transmittance > 0.75 in ocean and lake', () => {
        expect(Math.exp(-WATER_TYPES.ocean.sigma[1])).toBeGreaterThan(0.75);
        expect(Math.exp(-WATER_TYPES.lake.sigma[1])).toBeGreaterThan(0.75);
    });
});

describe('effectiveSigma', () => {
    it('divides σ by the visibility', () => {
        expect(effectiveSigma('ocean', 2)).toEqual(WATER_TYPES.ocean.sigma.map((s) => s / 2));
    });
});

describe('Valencia harbour', () => {
    it("auto: a harbour basin's coastal water", () => {
        expect(resolveWaterType('auto', 'valencia-harbour')).toBe('coastal');
    });
});
