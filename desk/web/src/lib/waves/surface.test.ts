import { describe, expect, it } from 'vitest';
import { CALM, elevation, type SeaData } from './sea';
import { WAVE_FADE_RADIUS, seaTexel, waterHeight, waveUniforms, writeSea } from './surface';

const sea: SeaData = {
    ...CALM, model: 'regular',
    current: { amplitude: [0.3], omega: [1.2], k: [0.15], direction: [0.4], phase: [0.7] },
};

describe('waterHeight', () => {
    it('is sea.ts elevation (three x → east, z → −north) under the vessel-centred fade', () => {
        const t = 12.3;
        expect(waterHeight(sea, 3, -4, t, 3, -4)).toBeCloseTo(elevation(sea, 4, 3, t), 12);   // at the centre: fade 1
        const half = waterHeight(sea, 3 + WAVE_FADE_RADIUS / 2, -4, t, 3, -4);
        expect(half).toBeCloseTo(0.5 * elevation(sea, 4, 3 + WAVE_FADE_RADIUS / 2, t), 12);
        expect(waterHeight(sea, 3 + WAVE_FADE_RADIUS * 2, -4, t, 3, -4)).toBe(0);
    });
});

describe('writeSea', () => {
    it('packs the components in slots 0–63, rows (a, ω, k, μ) / (φ, 0, 0, 0)', () => {
        writeSea(sea);
        const slots = 64;
        expect(seaTexel.length).toBe(slots * 2 * 4);
        expect(Array.from(seaTexel.slice(0, 4))).toEqual([0.3, 1.2, 0.15, 0.4].map(Math.fround));
        expect(Array.from(seaTexel.slice(slots * 4, slots * 4 + 4))).toEqual([0.7, 0, 0, 0].map(Math.fround));
        expect(waveUniforms.n.value).toBe(1);
    });
});
