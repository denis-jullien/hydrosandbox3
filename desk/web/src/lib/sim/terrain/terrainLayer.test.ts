import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Matrix4 } from 'three';
import { TerrainLayer } from './terrainLayer';
import { terrainWaterLevel } from './active';

// Final review minor #5: a map-anchor move (a frame change) re-fetched the water level and left the
// terrain at its old placement until the fetch returned.
describe('TerrainLayer placement', () => {
    // The tile plugins create a canvas at construction (Node has none; nothing is drawn here).
    beforeAll(() => vi.stubGlobal('OffscreenCanvas', class { width = 1; height = 1; getContext() { return null; } }));
    afterEach(() => vi.restoreAllMocks());
    const flush = () => new Promise((r) => setTimeout(r, 0));
    it('a frame change re-places the terrain at once, with the known lift, without re-sampling the level', async () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 503 }));
        const layer = new TerrainLayer();
        const a = new Matrix4().makeTranslation(1000, 2000, 3000);
        layer.setFrame(a);
        layer.setLocation(46.45, 6.6, 372);
        await flush(); await flush();
        expect(layer.group.visible).toBe(true);                       // placed (level unavailable: the altitude)
        expect(layer.group.matrix.equals(a.clone().invert())).toBe(true);
        const calls = fetchSpy.mock.calls.length;
        const b = new Matrix4().makeTranslation(-5000, 0, 800);
        layer.setFrame(b);
        expect(layer.group.matrix.equals(b.clone().invert())).toBe(true);   // at once
        expect(fetchSpy.mock.calls.length).toBe(calls);               // no new level fetch
        layer.dispose();
    });
    it('a location change withdraws the published level until the new one is measured', async () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 503 }));
        const layer = new TerrainLayer();
        layer.setFrame(new Matrix4());
        layer.setLocation(46.45, 6.6, 372);
        await flush(); await flush();
        expect(get(terrainWaterLevel)).toBe(372);
        layer.setLocation(43.05, 5.9, 0);
        expect(get(terrainWaterLevel)).toBeNull();
        await flush(); await flush();
        expect(get(terrainWaterLevel)).toBe(0);
        layer.dispose();
    });
});
