import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { packRunup } from './runup';

describe('run-up hump packing', () => {
    it("each strut's leading edge relative to the fine tile, height min(U²/2g, chord/2), σ = chord/2; ≤ 8", () => {
        const s = { point: new Vector3(100005, 0, 7), chordDir: new Vector3(1, 0, 0), chord: 0.1, flowSpeed: 8 };
        const out = new Float32Array(32);
        expect(packRunup([s], 100000, 5, out)).toBe(1);
        expect([...out.slice(0, 4)].map((v) => +v.toFixed(4))).toEqual([4.95, 2, 0.05, 0.05]);
        expect(packRunup(Array(10).fill(s), 100000, 5, out)).toBe(8);
        expect(packRunup([], 0, 0, out)).toBe(0);
    });
});
