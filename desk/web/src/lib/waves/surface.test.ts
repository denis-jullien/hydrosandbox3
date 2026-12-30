import { readFileSync } from 'fs';
import { describe, expect, it } from 'vitest';
import { elevation, seaFromMessage } from './sea';
import { splineShare } from './grid';
import { WAVE_FADE_RADIUS, WAVE_FULL_RADIUS, seaBound, directTexel, gridSlots, waterHeight, waveUniforms, writeSea } from './surface';

const cases: any[] = JSON.parse(readFileSync('src/lib/waves/fixtures/plant_sea.json', 'utf8')).cases;
const named = (name: string) => seaFromMessage(cases.find((c) => c.name === name));
const row = (i: number) => Array.from(directTexel.slice(4 * i, 4 * i + 4));
const live = () => (waveUniforms.direct.value as number) + (waveUniforms.grid.value as number);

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

/** The components as the shaders have them, summed (those on the grid without the spline's share): η at three.js (x, z), the vessel at (cx, cz), no fade. */
function shaderSum(x: number, z: number, cx: number, cz: number): number {
    let eta = 0;
    const { cell, first } = waveUniforms;
    for (let i = 0; i < (waveUniforms.grid.value as number); i++) {
        const { x: a, y: kx, z: kz, w: psi } = gridSlots[i];
        eta += a * splineShare(kx * cell.value) * splineShare(kz * cell.value) * Math.cos(kx * (x - cx - first.value.x) + kz * (z - cz - first.value.y) + psi);
    }
    for (let i = 0; i < (waveUniforms.direct.value as number); i++) {
        const [a, kN, kE, psi] = row(i);
        eta += a * Math.cos(kN * -(z - cz) + kE * (x - cx) + psi);
    }
    return eta;
}

describe('writeSea', () => {
    it('packs every component from the vessel: the sum of the shaders is the sea, hours into a run and far out', () => {
        const sea = named('components450');
        for (const [t, cx, cz] of [[0, 0, 0], [7.3, 30, -12], [7200, 40000, -25000]]) {
            writeSea(sea, t, cx, cz);
            expect(live()).toBe(450);
            expect(waveUniforms.center.value.toArray()).toEqual([cx, cz]);
            for (const [dx, dz] of [[0, 0], [3, -2], [-20, 35]]) {
                expect(shaderSum(cx + dx, cz + dz, cx, cz)).toBeCloseTo(elevation(sea, -(cz + dz), cx + dx, t), 5);
            }
        }
        expect(seaBound.value).toBeCloseTo(2 * sea.heightM, 9);
    });
    it('in a fade: the sea before, then the sea after, each with its weight; after it: the new sea only', () => {
        const sea = named('fade');                    // regular → jonswap225, from 10 s over 5 s
        writeSea(sea, 11, 5, 6);
        expect(live()).toBe(226);
        const all = [...gridSlots.slice(0, waveUniforms.grid.value as number).map((c) => c.x), ...directTexel.slice(0, 4 * (waveUniforms.direct.value as number)).filter((_, i) => i % 4 === 0)];
        expect(Math.max(...all)).toBeCloseTo(0.8 * 0.2, 2);
        expect(shaderSum(8, 9, 5, 6)).toBeCloseTo(elevation(sea, -9, 8, 11), 5);
        writeSea(sea, 15, 5, 6);
        expect(live()).toBe(225);
        expect(shaderSum(8, 9, 5, 6)).toBeCloseTo(elevation(sea, -9, 8, 15), 5);
    });
});
