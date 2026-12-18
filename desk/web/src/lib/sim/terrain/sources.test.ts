import { describe, expect, it, vi } from 'vitest';
import { IMAGERY_CHAIN, decodeTerrarium, fetchChain, imageryFor, lonLatToTile, tileUrl, waterLevelFrom, windowPixels } from './sources';

describe('lonLatToTile', () => {
    it('puts the whole world in tile 0 at zoom 0, the centre half way', () => {
        expect(lonLatToTile(0, 0, 0)).toEqual({ x: 0, y: 0, fx: 128, fy: 128 });
    });
    it('finds Lausanne at zoom 12', () => {
        const t = lonLatToTile(6.63, 46.51, 12);
        expect([t.x, t.y]).toEqual([2123, 1448]);
        expect(t.fx).toBeCloseTo(0.4347 * 256, 0);
        expect(t.fy).toBeCloseTo(0.8081 * 256, 0);
    });
});

describe('tileUrl', () => {
    it('fills z, x and y', () => {
        expect(tileUrl('https://a/{z}/{x}/{y}.png', 12, 2123, 1448)).toBe('https://a/12/2123/1448.png');
        expect(tileUrl('https://b?M={z}&R={y}&C={x}', 3, 4, 5)).toBe('https://b?M=3&R=5&C=4');
    });
});

describe('decodeTerrarium', () => {
    it('decodes metres from RGB', () => {
        expect(decodeTerrarium(128, 0, 0)).toBe(0);
        expect(decodeTerrarium(129, 118, 0)).toBe(374);
        expect(decodeTerrarium(127, 255, 128)).toBe(-0.5);
    });
});

describe('waterLevelFrom', () => {
    it('is the lowest height (the lake surface next to a shore)', () => {
        expect(waterLevelFrom([372.4, 372.1, 380, 395])).toBeCloseTo(372.1);
    });
    it('never goes below sea level (bathymetry)', () => {
        expect(waterLevelFrom([-40, -12, -3])).toBe(0);
    });
    it('is sea level without samples', () => {
        expect(waterLevelFrom([])).toBe(0);
    });
});

describe('IMAGERY_CHAIN', () => {
    it('tries SWISSIMAGE, then IGN, then the global Sentinel-2 mosaic', () => {
        expect(IMAGERY_CHAIN).toHaveLength(3);
        expect(IMAGERY_CHAIN[0]).toContain('swissimage');
        expect(IMAGERY_CHAIN[1]).toContain('ORTHOIMAGERY');
        expect(IMAGERY_CHAIN[2]).toContain('s2cloudless');
    });
});

describe('fetchChain', () => {
    const image = () => new Response(new Uint8Array([1, 2, 3]), { status: 200, headers: { 'content-type': 'image/jpeg' } });
    const templates = ['https://a/{z}/{x}/{y}', 'https://b/{z}/{x}/{y}', 'https://c/{z}/{x}/{y}'];

    it('returns the first source that serves an image', async () => {
        const f = vi.fn(async (_url: string) => image());
        const r = await fetchChain(templates, 1, 2, 3, f);
        expect(r.ok).toBe(true);
        expect(f).toHaveBeenCalledTimes(1);
        expect(f.mock.calls[0][0]).toBe('https://a/1/2/3');
    });

    it('falls through errors, non-images and rejections', async () => {
        const f = vi.fn()
            .mockResolvedValueOnce(new Response('nope', { status: 400 }))
            .mockResolvedValueOnce(new Response('<xml/>', { status: 200, headers: { 'content-type': 'application/xml' } }))
            .mockResolvedValueOnce(image());
        const r = await fetchChain(templates, 1, 2, 3, f);
        expect(r.headers.get('content-type')).toBe('image/jpeg');
        expect(f.mock.calls.map((c) => c[0])).toEqual(['https://a/1/2/3', 'https://b/1/2/3', 'https://c/1/2/3']);

        const g = vi.fn().mockRejectedValueOnce(new TypeError('network')).mockResolvedValueOnce(image());
        await expect(fetchChain(templates, 1, 2, 3, g)).resolves.toBeInstanceOf(Response);
    });

    it('throws when every source fails', async () => {
        const f = vi.fn(async () => new Response('', { status: 404 }));
        await expect(fetchChain(templates, 1, 2, 3, f)).rejects.toThrow(/no imagery/);
        expect(f).toHaveBeenCalledTimes(3);
    });

    it('stops at once when aborted', async () => {
        const abort = new DOMException('aborted', 'AbortError');
        const f = vi.fn().mockRejectedValueOnce(abort);
        await expect(fetchChain(templates, 1, 2, 3, f)).rejects.toBe(abort);
        expect(f).toHaveBeenCalledTimes(1);
    });
});

describe('windowPixels', () => {
    it('lists the pixels around a point', () => {
        expect(windowPixels(10.4, 20.7, 1)).toEqual([
            [9, 19], [10, 19], [11, 19], [9, 20], [10, 20], [11, 20], [9, 21], [10, 21], [11, 21],
        ]);
    });
    it('stays inside the tile', () => {
        expect(windowPixels(0.2, 255.9, 1)).toEqual([[0, 254], [1, 254], [0, 255], [1, 255]]);
    });
});

describe('imageryFor', () => {
    it('tries SWISSIMAGE then IGN then EOX around Lake Geneva (both shores)', () => {
        const t = lonLatToTile(6.6, 46.4, 14);
        expect(imageryFor(14, t.x, t.y)).toEqual(IMAGERY_CHAIN);
    });
    it('skips SWISSIMAGE in southern France', () => {
        const t = lonLatToTile(5.9, 43.05, 14);
        expect(imageryFor(14, t.x, t.y)).toEqual([IMAGERY_CHAIN[1], IMAGERY_CHAIN[2]]);
    });
    it('only asks EOX elsewhere', () => {
        const t = lonLatToTile(7.0, 54.0, 14);
        expect(imageryFor(14, t.x, t.y)).toEqual([IMAGERY_CHAIN[2]]);
    });
    it('keeps a source whose area a large tile only touches', () => {
        expect(imageryFor(0, 0, 0)).toEqual(IMAGERY_CHAIN);
    });
});
