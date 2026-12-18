import { describe, expect, it, vi } from 'vitest';
import { NodeOwner } from './nodeOwner';

describe("a pipeline build's node owner (final review: leaked render targets on every rebuild)", () => {
    const node = (rtt = false) => ({ dispose: vi.fn(), isRTTNode: rtt });
    it('disposes everything it owns once, then forgets it', () => {
        const o = new NodeOwner(), a = node(), b = node(true);
        expect(o.own(a)).toBe(a);
        o.own(b); o.own(a);
        o.disposeAll();
        expect(a.dispose).toHaveBeenCalledTimes(1);
        expect(b.dispose).toHaveBeenCalledTimes(1);
        expect(o.size).toBe(0);
    });
    it("owns the copy a wrapped input was converted into (TRAA's beautyNode; its dispose leaves it)", () => {
        const o = new NodeOwner(), beauty = node(true), t = { ...node(), beautyNode: beauty };
        o.ownWithInput(t);
        expect(o.size).toBe(2);
        o.disposeAll();
        expect(beauty.dispose).toHaveBeenCalledTimes(1);
    });
    it("and SMAA's / FXAA's textureNode copy (smaa(node) wraps node in convertToTexture); not a plain texture input", () => {
        const o = new NodeOwner(), copy = node(true), aa = { ...node(), textureNode: copy };
        o.ownWithInput(aa);
        o.ownWithInput({ ...node(), textureNode: { isTextureNode: true, dispose: vi.fn() } });   // e.g. a pass texture
        expect(o.size).toBe(3);
    });
    it('ignores what cannot be disposed (a plain TSL node)', () => {
        const o = new NodeOwner();
        o.own({ plain: true });
        o.own(null);
        expect(o.size).toBe(0);
    });
});
