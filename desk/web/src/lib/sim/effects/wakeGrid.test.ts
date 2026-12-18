import { describe, expect, it } from 'vitest';
import { windowOrigin, worldCell, wrap } from './wakeGrid';

describe('toroidal grid', () => {
    it('wraps indices into [0, n)', () => {
        expect(wrap(5, 4)).toBe(1);
        expect(wrap(-1, 4)).toBe(3);
    });
    it('the window starts n/2 cells before the centre cell', () => {
        expect(windowOrigin(0.5, 0.15, 8)).toBe(3 - 4);   // cell 3 − 4
        expect(windowOrigin(-0.2, 0.15, 8)).toBe(-2 - 4);
    });
    it('maps a buffer cell to the unique world cell of the window it is congruent to', () => {
        const n = 8, origin = 13;                     // window = world cells 13 … 20
        const cells = Array.from({ length: n }, (_, b) => worldCell(b, origin, n)).sort((a, b) => a - b);
        expect(cells).toEqual([13, 14, 15, 16, 17, 18, 19, 20]);
        for (let b = 0; b < n; b++) expect(wrap(worldCell(b, origin, n), n)).toBe(b);
    });
    it('a buffer cell keeps its world cell while the window moves by less than a window', () => {
        expect(worldCell(5, 13, 8)).toBe(13);      // 13 ≡ 5
        expect(worldCell(5, 10, 8)).toBe(13);
    });
});
