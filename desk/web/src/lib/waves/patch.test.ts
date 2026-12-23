import { readFileSync } from 'fs';
import { describe, expect, it } from 'vitest';
import { SeaPatch } from './patch';
import { seaFromMessage } from './sea';
import { waterHeight } from './surface';

const cases: any[] = JSON.parse(readFileSync('src/lib/waves/fixtures/plant_sea.json', 'utf8')).cases;
const sea = seaFromMessage(cases.find((c) => c.name === 'jonswap225'));

describe('SeaPatch', () => {
    it('is waterHeight to 1 mm in a sea of Hs 0.3 m, Tp 3 s', () => {
        const p = new SeaPatch();
        p.begin(sea, 7.3, 120, -40);
        let worst = 0;
        for (let i = 0; i < 400; i++) {
            const x = 120 + 5 * Math.sin(1.7 * i), z = -40 + 5 * Math.cos(2.9 * i);
            worst = Math.max(worst, Math.abs(p.height(x, z) - waterHeight(sea, x, z, 7.3, 120, -40)));
        }
        expect(worst).toBeLessThan(1e-3);
    });
    it('follows the frame: another time or place gives other heights, and off the grid it is waterHeight', () => {
        const p = new SeaPatch();
        expect(p.height(0, 0)).toBe(0);
        p.begin(sea, 1, 0, 0);
        const first = p.height(0.3, 0.2);
        p.begin(sea, 2, 0, 0);
        expect(p.height(0.3, 0.2)).not.toBeCloseTo(first, 4);
        expect(p.height(30, 0)).toBe(waterHeight(sea, 30, 0, 2, 0, 0));
    });
});
