import { readFileSync } from 'fs';
import { describe, expect, it } from 'vitest';
import { CELLS_PER_WAVE, gridFor, planGrid, splineShare } from './grid';
import { elevation, seaFromMessage } from './sea';
import { WAVE_FADE_RADIUS, gridSlots, waveUniforms, writeSea } from './surface';

const cases: any[] = JSON.parse(readFileSync('src/lib/waves/fixtures/plant_sea.json', 'utf8')).cases;
const named = (name: string) => seaFromMessage(cases.find((c) => c.name === name));

/** The CPU twin of the kernel and the read: (η, ∂η/∂x, ∂η/∂z) of the spline, x and z from the vessel. */
function read(x: number, z: number): number[] {
    const u = waveUniforms, cell = u.cell.value, n = u.grid.value as number;
    const node = (i: number, j: number) => {
        let s = 0;
        for (let k = 0; k < n; k++) { const c = gridSlots[k]; s += c.x * Math.cos(c.y * i * cell + c.z * j * cell + c.w); }
        return s;
    };
    const w = (t: number) => [(1 - t) ** 3 / 6, (3 * t ** 3 - 6 * t ** 2 + 4) / 6, (-3 * t ** 3 + 3 * t ** 2 + 3 * t + 1) / 6, t ** 3 / 6];
    const d = (t: number) => [-((1 - t) ** 2) / 2, 1.5 * t * t - 2 * t, -1.5 * t * t + t + 0.5, t * t / 2];
    const cx = (x - u.first.value.x) / cell, cz = (z - u.first.value.y) / cell, i0 = Math.floor(cx), j0 = Math.floor(cz);
    const [wx, wz, dx, dz] = [w(cx - i0), w(cz - j0), d(cx - i0), d(cz - j0)];
    const out = [0, 0, 0];
    for (let j = 0; j < 4; j++) for (let i = 0; i < 4; i++) {
        const c = node(i0 - 1 + i, j0 - 1 + j);
        out[0] += c * wx[i] * wz[j]; out[1] += (c * dx[i] * wz[j]) / cell; out[2] += (c * wx[i] * dz[j]) / cell;
    }
    return out;
}

describe('the grid of the sea', () => {
    it('takes the smallest grid that has the cells for the shortest wave', () => {
        expect(gridFor(10, 85).side).toBe(256);
        expect(gridFor(2, 85).side).toBe(512);
        expect(gridFor(0.65, 85).side).toBe(1024);
        expect(gridFor(0.1, 85).side).toBe(1024);
        const { side, cell } = gridFor(0.65, 85);
        expect((side / 2) * cell).toBeGreaterThan(85 + 3 * cell);
        expect(0.65 / cell).toBeGreaterThan(CELLS_PER_WAVE);
    });
    it('leaves few components, and those too short for it, to the direct sum', () => {
        expect(planGrid(named('regular'), WAVE_FADE_RADIUS)).toBeNull();
        writeSea(named('regular'), 1, 0, 0);
        expect([waveUniforms.direct.value, waveUniforms.grid.value]).toEqual([1, 0]);
        const sea = named('components450');
        writeSea(sea, 1, 0, 0);
        const short = sea.after.k.filter((k) => k > planGrid(sea, WAVE_FADE_RADIUS)!.kMax).length;
        expect([waveUniforms.direct.value, waveUniforms.grid.value]).toEqual([short, 450 - short]);
    });
    it('gives the height and the slopes of the sea, far out and hours into a run', () => {
        const sea = named('components450'), h = 1e-4;
        for (const [t, cx, cz] of [[7.3, 30, -12], [7200, 40000, -25000]]) {
            writeSea(sea, t, cx, cz);
            expect(waveUniforms.direct.value).toBe(0);
            const eta = (x: number, z: number) => elevation(sea, -(cz + z), cx + x, t);
            let e = 0, es = 0, s2 = 0, n = 0;
            for (let i = 0; i < 60; i++) {
                const x = 80 * Math.sin(12.9898 * i), z = 80 * Math.sin(78.233 * i + 1);
                const got = read(x, z);
                const want = [eta(x, z), (eta(x + h, z) - eta(x - h, z)) / (2 * h), (eta(x, z + h) - eta(x, z - h)) / (2 * h)];
                e += (got[0] - want[0]) ** 2; n++;
                es += (got[1] - want[1]) ** 2 + (got[2] - want[2]) ** 2;
                s2 += want[1] ** 2 + want[2] ** 2;
            }
            expect(Math.sqrt(e / n)).toBeLessThan(0.001 * sea.heightM);
            expect(Math.sqrt(es / s2)).toBeLessThan(0.01);
        }
    });
    it('keeps its nodes on the same points of the world as the vessel moves', () => {
        const sea = named('components450'), at = () => (waveUniforms.first.value.x + waveUniforms.center.value.x) / waveUniforms.cell.value;
        writeSea(sea, 0, 10.02, 0);
        const a = at();
        writeSea(sea, 0, 11.77, 0);
        expect(Math.abs(at() - a - Math.round(at() - a))).toBeLessThan(1e-4);
    });
    it('the share of the spline is that of its nodes to the fourth order', () => {
        for (const x of [0, 0.3, 0.8]) expect(splineShare(x)).toBeCloseTo((2 + Math.cos(x)) / 3, 2);
    });
});
