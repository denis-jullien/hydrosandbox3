import { describe, expect, it } from 'vitest';
import { ResolveHistory } from './history';

// The temporal resolve copied its two outputs into a history target every frame (2 full-resolution
// copies, ≈ 0.1 ms at 2282×1352). Two targets alternate instead: the resolve reads the one it wrote last
// frame and writes the other; the composite and the aerial perspective read the one just written.
describe('the clouds\' resolve history (two alternating targets, no copies)', () => {
    it('the resolve writes the target its history does not read; the composite then reads what it wrote', () => {
        const h = new ResolveHistory();
        for (let frame = 0; frame < 4; frame++) {
            const w = h.begin();
            const read = h.prev.color.value;
            expect(w.textures[0]).not.toBe(read);
            expect(h.prev.aux.value).toBe(h.targets.find((t) => t !== w)!.textures[1]);
            h.end();
            expect(h.latest.color.value).toBe(w.textures[0]);
            expect(h.latest.aux.value).toBe(w.textures[1]);
        }
    });
    it('next frame\'s history is this frame\'s output', () => {
        const h = new ResolveHistory();
        const first = h.begin();
        h.end();
        h.begin();
        expect(h.prev.color.value).toBe(first.textures[0]);
        expect(h.prev.aux.value).toBe(first.textures[1]);
    });
    it('resizes both targets', () => {
        const h = new ResolveHistory();
        h.setSize(844, 1150);
        for (const t of h.targets) expect([t.width, t.height]).toEqual([844, 1150]);
    });
});
