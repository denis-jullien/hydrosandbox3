import { describe, expect, it, vi } from 'vitest';
import { bilinearHeight, sampleHeightAt, HEIGHT_ZOOM, TILE_TIMEOUT_MS } from './heightAt';
import { lonLatToTile } from './sources';

describe('the DEM height under a point', () => {
    // A 4 × 4 tile whose height is 10 × its column + its row.
    const h = Float32Array.from({ length: 16 }, (_, i) => 10 * (i % 4) + Math.floor(i / 4));
    it('bilinear between the four pixel centres around the point, clamped to the tile', () => {
        expect(bilinearHeight(h, 4, 0.5, 0.5)).toBeCloseTo(0, 12);         // pixel (0, 0)'s centre
        expect(bilinearHeight(h, 4, 1.0, 0.5)).toBeCloseTo(5, 12);         // between columns 0 and 1
        expect(bilinearHeight(h, 4, 2.5, 3.0)).toBeCloseTo(22.5, 12);      // column 2, between rows 2 and 3
        expect(bilinearHeight(h, 4, 0, 0)).toBeCloseTo(0, 12);             // clamped at the corner
        expect(bilinearHeight(h, 4, 4, 4)).toBeCloseTo(33, 12);
    });
    it("reads the z12 tile holding the point, at the point's pixel; a tile is loaded once", async () => {
        const t = lonLatToTile(6.6, 46.45, HEIGHT_ZOOM);
        const flat = new Float32Array(256 * 256).fill(372);
        const load = vi.fn(async () => flat);
        expect(await sampleHeightAt(46.45, 6.6, load)).toBeCloseTo(372, 6);
        await sampleHeightAt(46.45, 6.6, load);
        expect(load).toHaveBeenCalledTimes(1);
        expect(load).toHaveBeenCalledWith(HEIGHT_ZOOM, t.x, t.y);
    });
    it('a tile that cannot be read gives null (the anchor counts it as water), and is retried next time', async () => {
        const load = vi.fn(async () => { throw new Error('terrarium 404'); });
        expect(await sampleHeightAt(10, 10, load)).toBeNull();
        expect(await sampleHeightAt(10, 10, load)).toBeNull();
        expect(load).toHaveBeenCalledTimes(2);
    });
    // Final review minor #7: with no timeout a hung fetch kept the anchor's check "in flight" for good.
    it('a tile fetch that hangs is given up after 10 s (null: water), so the land checks carry on', async () => {
        vi.useFakeTimers();
        const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation((_url, init) => new Promise((_, reject) => {
            init!.signal!.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
        }));
        expect(TILE_TIMEOUT_MS).toBe(10000);
        const read = sampleHeightAt(-33.9, 151.2);                  // the default loader (fetch)
        await vi.advanceTimersByTimeAsync(TILE_TIMEOUT_MS);
        expect(await read).toBeNull();
        fetchSpy.mockRestore();
        vi.useRealTimers();
    });
});

