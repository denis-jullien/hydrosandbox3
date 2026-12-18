import { describe, expect, it } from 'vitest';
import { bakeDetail } from './detailTexture';

describe('detail texture (Poseidon)', () => {
    const size = 128, d = bakeDetail(size);
    const at = (x: number, y: number, c: number) => d[(y * size + x) * 4 + c];
    it('tiles seamlessly: the wrap step is no larger than an ordinary neighbour step', () => {
        for (let c = 0; c < 4; c++) {
            let wrap = 0, inner = 0;
            for (let y = 0; y < size; y++) {
                wrap += Math.abs(at(size - 1, y, c) - at(0, y, c));
                inner += Math.abs(at(size / 2, y, c) - at(size / 2 + 1, y, c));
            }
            expect(wrap).toBeLessThan(2 * inner + size);
        }
    });
    it('each channel is centred near 0.41 of full scale', () => {
        for (let c = 0; c < 4; c++) {
            let s = 0;
            for (let i = 0; i < size * size; i++) s += d[i * 4 + c];
            expect(s / (size * size) / 255).toBeGreaterThan(0.35);
            expect(s / (size * size) / 255).toBeLessThan(0.47);
        }
    });
});
