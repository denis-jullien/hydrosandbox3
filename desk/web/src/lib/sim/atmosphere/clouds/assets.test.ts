import { describe, expect, it, vi } from 'vitest';
import { NearestFilter, RedFormat, RepeatWrapping, Texture, TextureLoader } from 'three';
import { loadCloudTextures, loadSTBN, parseSTBN, parseVolume, stbnTexel } from './assets';

describe('parseVolume', () => {
    it('wraps a size³ R8 volume as a repeating 3D texture', () => {
        const t = parseVolume(new Uint8Array(4 * 4 * 4).buffer, 4);
        expect(t.image.width).toBe(4);
        expect(t.image.depth).toBe(4);
        expect(t.format).toBe(RedFormat);
        expect(t.wrapR).toBe(RepeatWrapping);
    });
    it('rejects a truncated file', () => {
        expect(() => parseVolume(new Uint8Array(10).buffer, 4)).toThrow(/64/);
    });
});

describe('the STBN (spatiotemporal blue noise) volume the march jitters its start with', () => {
    it("wraps takram's 128 × 128 × 64 R8 volume, read texel for texel (nearest), repeating", () => {
        const t = parseSTBN(new Uint8Array(128 * 128 * 64).buffer);
        expect([t.image.width, t.image.height, t.image.depth]).toEqual([128, 128, 64]);
        expect(t.format).toBe(RedFormat);
        expect([t.minFilter, t.magFilter]).toEqual([NearestFilter, NearestFilter]);
        expect(t.wrapS).toBe(RepeatWrapping);
        expect(() => parseSTBN(new Uint8Array(128 * 128).buffer)).toThrow(/1048576/);
    });
    it('each low-res texel reads its own column, one layer per frame, cycling every 64 frames', () => {
        expect(stbnTexel(5, 7, 0)).toEqual([5, 7, 0]);
        expect(stbnTexel(130, 260, 65)).toEqual([2, 4, 1]);
        expect(stbnTexel(5, 7, 64)).toEqual(stbnTexel(5, 7, 0));
    });
    it('a failed download leaves the march on its fallback noise (null), never the clouds off', async () => {
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
        const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 404 }));
        expect(await loadSTBN('https://example.invalid/stbn.bin')).toBeNull();
        expect(warn).toHaveBeenCalled();
        fetchSpy.mockRestore(); warn.mockRestore();
    });
});

describe('loadCloudTextures', () => {
    it('reads every texture, the blue noise included, from the self-hosted base — nothing online', async () => {
        const sizes: Record<string, number> = { 'shape.bin': 128 ** 3, 'shape_detail.bin': 32 ** 3, 'stbn.bin': 128 * 128 * 64 };
        const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (url) => {
            const n = sizes[String(url).split('/').pop()!];
            return n ? new Response(new Uint8Array(n)) : new Response(null, { status: 404 });
        });
        const maps = vi.spyOn(TextureLoader.prototype, 'loadAsync').mockImplementation(async () => new Texture());
        const t = await loadCloudTextures('/base/takram-clouds');
        const urls = fetchSpy.mock.calls.map(([u]) => String(u));
        expect(urls).toContain('/base/takram-clouds/stbn.bin');
        expect(urls.every((u) => u.startsWith('/base/takram-clouds/'))).toBe(true);
        expect(t.stbn?.image.depth).toBe(64);
        fetchSpy.mockRestore(); maps.mockRestore();
    });
});

