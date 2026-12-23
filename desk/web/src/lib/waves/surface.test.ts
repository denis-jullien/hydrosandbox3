import { readFileSync } from 'fs';
import { describe, expect, it } from 'vitest';
import { SEA_ROWS, elevation, seaFromMessage } from './sea';
import { WAVE_FADE_RADIUS, WAVE_FULL_RADIUS, seaBound, seaTexel, seaTexture, waterHeight, waveUniforms, writeSea } from './surface';

const cases: any[] = JSON.parse(readFileSync('src/lib/waves/fixtures/plant_sea.json', 'utf8')).cases;
const named = (name: string) => seaFromMessage(cases.find((c) => c.name === name));
const row = (i: number) => Array.from(seaTexel.slice(4 * i, 4 * i + 4));

describe('waterHeight', () => {
    it('is the elevation (three x → east, z → −north), full to 45 m from the vessel, zero from 85 m', () => {
        const sea = named('regular'), t = 12.3;
        const at = (d: number) => [waterHeight(sea, 3 + d, -4, t, 3, -4), elevation(sea, 4, 3 + d, t)];
        for (const d of [0, 10, WAVE_FULL_RADIUS]) { const [h, e] = at(d); expect(h).toBeCloseTo(e, 12); }
        const [half, e] = at((WAVE_FULL_RADIUS + WAVE_FADE_RADIUS) / 2);
        expect(half).toBeCloseTo(0.5 * e, 12);
        expect(at(WAVE_FADE_RADIUS + 1)[0]).toBe(0);
    });
});

describe('writeSea', () => {
    it('packs every component: rows (a, ω, k, χ) / (φ, 0, 0, 0)', () => {
        const sea = named('components450');
        writeSea(sea, 0);
        expect(waveUniforms.n.value).toBe(450);
        expect(seaTexel.length).toBe(2 * SEA_ROWS * 4);
        const s = sea.after;
        expect(row(449)).toEqual([s.amplitude[449], s.omega[449], s.k[449], s.direction[449]].map(Math.fround));
        expect(row(SEA_ROWS + 449)).toEqual([Math.fround(s.phase[449]), 0, 0, 0]);
        expect(seaBound.value).toBeCloseTo(2 * sea.heightM, 9);
    });
    it('in a fade: the sea before, then the sea after, each with its weight; after it: the new sea only', () => {
        const sea = named('fade');                    // regular → jonswap225, from 10 s over 5 s
        writeSea(sea, 11);
        expect(waveUniforms.n.value).toBe(226);
        expect(row(0)[0]).toBeCloseTo(0.8 * 0.2, 6);
        expect(row(1)[0]).toBeCloseTo(0.2 * sea.after.amplitude[0], 9);
        writeSea(sea, 15);
        expect(waveUniforms.n.value).toBe(225);
        expect(row(0)[0]).toBe(Math.fround(sea.after.amplitude[0]));
    });
    it('writes nothing for a sea that does not change', () => {
        const sea = named('regular');
        writeSea(sea, 1);
        const version = seaTexture.version;
        writeSea(sea, 2);
        expect(seaTexture.version).toBe(version);
    });
});
