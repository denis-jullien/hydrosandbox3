import { readFileSync } from 'fs';
import { describe, expect, it } from 'vitest';
import { CALM, elevation, fadeWeight, heightBound, seaFromMessage } from './sea';

// Heights of the core (desk/scripts/sea_fixture.py): Sea.height_m of Fade.at(t).
const fixture = JSON.parse(readFileSync('src/lib/waves/fixtures/plant_sea.json', 'utf8'));
const cases: any[] = fixture.cases;
const named = (name: string) => seaFromMessage(cases.find((c) => c.name === name));

describe('the sea of the page is the sea of the core', () => {
    it.each(cases.map((c) => [c.name, c] as const))('%s: the heights to 1e-9 m, all components, in and out of a fade', (_name, c) => {
        const sea = seaFromMessage(c);
        c.times_s.forEach((t: number, i: number) => fixture.points_ne_m.forEach(([n, e]: number[], j: number) =>
            expect(Math.abs(elevation(sea, n, e, t) - c.height_m[i][j])).toBeLessThan(1e-9)));
    });
    it('has the significant height of the core', () => {
        expect(named('jonswap225').heightM).toBeCloseTo(cases[1].significant_height_m, 12);
        expect(named('jonswap225')).toMatchObject({ kind: 'irregular' });
        expect(named('jonswap225').directionDeg).toBeCloseTo(180, 0);          // from north: toward south
        expect(named('regular')).toMatchObject({ kind: 'regular', heightM: expect.closeTo(0.4, 12), periodS: expect.closeTo(3, 12), directionDeg: expect.closeTo(210, 9) });
        expect(named('to_calm').kind).toBe('calm');
    });
    it('is calm without a message', () => {
        expect(elevation(CALM, 3, 4, 5)).toBe(0);
        expect(heightBound(CALM)).toBe(0);
    });
    it('a fade of length 0 is the new sea at once', () => {
        expect(fadeWeight({ ...CALM, fadeStartS: 3, fadeLengthS: 0 }, 0)).toBe(1);
    });
    it('refuses a table with arrays of different lengths', () => {
        const bad = { amplitude_m: [1], omega_rads: [], toward_rad: [0], phase_rad: [0] };
        expect(() => seaFromMessage({ before: bad, after: bad, fade_start_s: 0, fade_length_s: 0 })).toThrow('different lengths');
    });
});

describe('heightBound', () => {
    it('one component: its amplitude; hundreds: 2 Hs, not the sum of the amplitudes', () => {
        expect(heightBound(named('regular'))).toBeCloseTo(0.2, 12);
        const sea = named('jonswap225');
        expect(heightBound(sea)).toBeCloseTo(2 * sea.heightM, 12);
        expect(sea.after.amplitude.reduce((a, v) => a + v, 0)).toBeGreaterThan(3 * sea.heightM);
    });
    it('in a fade it holds the two seas', () => {
        expect(heightBound(named('fade'))).toBeCloseTo(2 * named('fade').heightM, 12);
        expect(heightBound(named('to_calm'))).toBeCloseTo(0.2, 12);
    });
});
