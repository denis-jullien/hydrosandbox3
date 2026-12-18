import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Matrix4, PerspectiveCamera, Vector3, type Camera } from 'three';
import { GoogleTilesLayer, type SeaProbe } from './googleTilesLayer';
import { googleFailedKey, googleTilesStatus } from './googleState';
import { terrainWaterLevel } from './active';
import type { XZ } from '$lib/sim/stores/mapAnchor';

describe('GoogleTilesLayer', () => {
    // The tile plugins create a canvas at construction (Node has none; nothing is drawn here).
    beforeAll(() => vi.stubGlobal('OffscreenCanvas', class { width = 1; height = 1; getContext() { return null; } }));
    afterEach(() => {
        vi.useRealTimers();
        vi.restoreAllMocks();
        googleFailedKey.set(null);
    });
    // The root tileset in (what a signed-in session has): levelling attempts count from there.
    const rootIn = (layer: GoogleTilesLayer) => ((layer.tiles as unknown as { rootTileset: object }).rootTileset = { root: {} });
    const stats = (layer: GoogleTilesLayer) => (layer.tiles as unknown as { stats: { downloading: number } }).stats;
    const quiet = () => {
        vi.spyOn(console, 'warn').mockImplementation(() => {});
        vi.spyOn(console, 'error').mockImplementation(() => {});
        vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 503 }));
    };
    /** A layer and the viewer driving it: `frames(n)` renders n frames a second apart (update() drives the
     *  levelling; the tiles' own update is stubbed — no network), `clock.t` is the layer's time. */
    const viewed = (token: string, options: { probe?: SeaProbe; anchor?: () => XZ } = {}) => {
        const clock = { t: 0 };
        const layer = new GoogleTilesLayer(token, { ...options, now: () => clock.t });
        vi.spyOn(layer.tiles, 'update').mockImplementation(() => {});
        vi.spyOn(layer.tiles as unknown as { setResolutionFromRenderer: () => boolean }, 'setResolutionFromRenderer').mockImplementation(() => true);
        const camera = new PerspectiveCamera();
        const frames = (n = 1) => {
            for (let i = 0; i < n; i++) {
                clock.t += 1000;
                layer.update(camera, {} as never);
            }
        };
        layer.setFrame(new Matrix4());
        return { layer, clock, frames, camera };
    };

    it("signs in to Google's tiles with the key, and loads", () => {
        quiet();
        const layer = new GoogleTilesLayer('test-key');
        const auth = layer.tiles.getPluginByName('GOOGLE_CLOUD_AUTH_PLUGIN') as { apiToken: string } | null;
        expect(auth?.apiToken).toBe('test-key');
        expect(get(googleTilesStatus)).toEqual({ state: 'loading' });
        layer.dispose();
        expect(get(googleTilesStatus)).toEqual({ state: 'idle' });
    });

    it("a Cesium ion token signs in through ion to Google's tiles (asset 2275207)", () => {
        quiet();
        const token = 'eyJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJ0ZXN0In0.sig';
        const layer = new GoogleTilesLayer(token);
        const ion = layer.tiles.getPluginByName('CESIUM_ION_AUTH_PLUGIN') as { apiToken: string; assetId: string; autoRefreshToken: boolean } | null;
        expect(ion?.apiToken).toBe(token);
        expect(ion?.assetId).toBe('2275207');
        expect(ion?.autoRefreshToken).toBe(true);
        expect(layer.tiles.getPluginByName('GOOGLE_CLOUD_AUTH_PLUGIN')).toBeNull();   // ion hands over to Google's session itself
        expect((layer.tiles as unknown as { rootURL: string }).rootURL).toBe('https://api.cesium.com/v1/assets/2275207/endpoint');
        layer.dispose();
    });

    it('a failed root tileset (a rejected key) is an error with its reason, the key marked failed; kept past dispose (the fallback says why)', () => {
        quiet();
        const layer = new GoogleTilesLayer('bad-key');
        layer.tiles.dispatchEvent({ type: 'load-error', tile: null, error: new Error('403 Forbidden'), url: '' } as never);
        expect(get(googleTilesStatus)).toEqual({ state: 'error', message: '403 Forbidden' });
        expect(get(googleFailedKey)).toBe('bad-key');
        layer.dispose();
        expect(get(googleTilesStatus)).toEqual({ state: 'error', message: '403 Forbidden' });
        new GoogleTilesLayer('next-key').dispose();          // a new key starts afresh
        expect(get(googleTilesStatus)).toEqual({ state: 'idle' });
    });

    it("a replaced layer's late root failure changes nothing: its token not marked failed, the status kept", () => {
        quiet();
        const old = new GoogleTilesLayer('old-key');
        old.dispose();                                      // the token changed while its root was loading
        const next = new GoogleTilesLayer('new-key');
        old.tiles.dispatchEvent({ type: 'load-error', tile: null, error: new Error('403 Forbidden'), url: '' } as never);
        expect(get(googleFailedKey)).toBeNull();
        expect(get(googleTilesStatus)).toEqual({ state: 'loading' });
        next.dispose();
    });

    it('a disposed layer publishes no water level from a read still in flight', async () => {
        quiet();
        const layer = new GoogleTilesLayer('k', { probe: () => null });
        layer.setFrame(new Matrix4());
        layer.setLocation(39.43874, -0.31333, 0);
        layer.dispose();
        await new Promise((r) => setTimeout(r, 0));
        expect(get(terrainWaterLevel)).toBeNull();
    });

    it('stays hidden until the sea is found, then lifts it to y = 0 and shows', () => {
        quiet();
        let sea: number | null = null;
        const { layer, frames } = viewed('k', { probe: () => sea });
        layer.setLocation(39.43874, -0.31333, 0);
        frames();
        expect(layer.group.visible).toBe(false);
        sea = 49.7;
        frames(2);
        expect(layer.group.visible).toBe(true);
        expect(layer.group.matrix.elements[13]).toBeCloseTo(-49.7, 9);
        expect(get(googleTilesStatus)).toEqual({ state: 'streaming' });
        layer.dispose();
    });

    it("levelling advances only with the viewer's frames: none (a hidden viewer, a background tab), no readings", () => {
        quiet();
        vi.useFakeTimers();
        const probe = vi.fn(() => 49.7);
        const { layer, frames } = viewed('k', { probe });
        rootIn(layer);
        layer.setLocation(39.43874, -0.31333, 0);
        vi.advanceTimersByTime(60000);
        expect(probe).not.toHaveBeenCalled();
        expect(layer.group.visible).toBe(false);
        frames(2);
        expect(layer.group.visible).toBe(true);
        layer.dispose();
    });

    it('a location change hides it until re-levelled there', () => {
        quiet();
        const { layer, frames } = viewed('k', { probe: () => 49.7 });
        layer.setLocation(39.43874, -0.31333, 0);
        frames(2);
        expect(layer.group.visible).toBe(true);
        layer.setLocation(43.05, 5.9, 0);
        expect(layer.group.visible).toBe(false);
        frames(2);
        expect(layer.group.visible).toBe(true);
        layer.dispose();
    });

    it('no sea in 30 attempts with the tileset in: shown unlevelled, said so', () => {
        quiet();
        const { layer, frames } = viewed('k', { probe: () => null });
        rootIn(layer);
        layer.setLocation(39.43874, -0.31333, 0);
        frames(29);
        expect(layer.group.visible).toBe(false);
        frames();
        expect(layer.group.visible).toBe(true);
        expect(get(googleTilesStatus)).toEqual({ state: 'unlevelled' });
        layer.dispose();
    });

    it('a frozen page or a slow sign-in does not use up the give-up: attempts count once the tileset is in', () => {
        quiet();
        const { layer, clock, frames } = viewed('k', { probe: () => null });
        layer.setLocation(39.43874, -0.31333, 0);
        clock.t += 45000;                                   // the page froze 45 s (shaders compiling)
        frames(5);                                          // frames with no tileset yet
        expect(layer.group.visible).toBe(false);
        expect(get(googleTilesStatus)).toEqual({ state: 'loading' });
        rootIn(layer);
        frames(29);
        expect(layer.group.visible).toBe(false);
        frames();
        expect(get(googleTilesStatus)).toEqual({ state: 'unlevelled' });
        layer.dispose();
    });

    it("probes the sea around the location's world point — the map anchor — not the world origin", () => {
        quiet();
        const at: number[][] = [];
        const { layer, frames } = viewed('k', { probe: (_g, x, z) => (at.push([x, z]), 40), anchor: () => ({ x: 1200, z: -300 }) });
        layer.setLocation(39.43874, -0.31333, 0);
        frames();
        expect(at).toEqual([[1200, -300], [1230, -300], [1170, -300], [1200, -270], [1200, -330]]);
        layer.dispose();
    });

    it('levels only once the sea it finds holds still: the same height two readings running, nothing left to load', () => {
        quiet();
        let sea = 40;
        const a = viewed('k', { probe: () => sea, anchor: () => ({ x: 0, z: 0 }) });
        a.layer.setLocation(39.43874, -0.31333, 0);
        a.frames();
        expect(a.layer.group.visible).toBe(false);          // one reading
        sea = 41;                                           // a finer tile came in
        a.frames();
        expect(a.layer.group.visible).toBe(false);
        a.frames();
        expect(a.layer.group.visible).toBe(true);
        expect(a.layer.group.matrix.elements[13]).toBeCloseTo(-41, 9);
        a.layer.dispose();

        const b = viewed('k', { probe: () => 40, anchor: () => ({ x: 0, z: 0 }) });
        stats(b.layer).downloading = 1;
        b.layer.setLocation(39.43874, -0.31333, 0);
        b.frames(3);
        expect(b.layer.group.visible).toBe(false);          // tiles still coming
        stats(b.layer).downloading = 0;
        b.frames();
        expect(b.layer.group.visible).toBe(false);          // the first reading with all in
        b.frames();
        expect(b.layer.group.visible).toBe(true);
        b.layer.dispose();
    });

    it('a sea that never settles in 30 attempts: placed at the latest reading', () => {
        quiet();
        const { layer, frames } = viewed('k', { probe: () => 40, anchor: () => ({ x: 0, z: 0 }) });
        rootIn(layer);
        stats(layer).downloading = 1;
        layer.setLocation(39.43874, -0.31333, 0);
        frames(29);
        expect(layer.group.visible).toBe(false);
        frames();
        expect(layer.group.visible).toBe(true);
        expect(layer.group.matrix.elements[13]).toBeCloseTo(-40, 9);
        expect(get(googleTilesStatus)).toEqual({ state: 'streaming' });
        layer.dispose();
    });

    it('while levelling, a camera looking down on the location has its tiles refine (wherever the view is); dropped once levelled', () => {
        quiet();
        const { layer, frames, camera } = viewed('k', { probe: () => 40, anchor: () => ({ x: 1200, z: -300 }) });
        layer.setLocation(39.43874, -0.31333, 0);
        const cameras = () => (layer.tiles as unknown as { cameras: Camera[] }).cameras;
        expect(cameras()).toHaveLength(1);
        const probeCamera = cameras()[0];
        frames();
        expect(cameras()).toEqual([probeCamera, camera]);
        expect([probeCamera.position.x, probeCamera.position.z]).toEqual([1200, -300]);
        expect(probeCamera.getWorldDirection(new Vector3()).y).toBeCloseTo(-1, 9);
        frames();
        expect(layer.group.visible).toBe(true);
        expect(cameras()).toEqual([camera]);
        layer.dispose();
    });

    it('a frame change re-places it at once with the lift it has; dispose stops levelling', () => {
        quiet();
        const probe = vi.fn(() => 49.7);
        const { layer, frames } = viewed('k', { probe });
        layer.setLocation(39.43874, -0.31333, 0);
        frames(2);
        const b = new Matrix4().makeTranslation(-5000, 0, 800);
        layer.setFrame(b);
        const expected = new Matrix4().makeTranslation(0, -49.7, 0).multiply(b.clone().invert());
        expect(layer.group.matrix.elements.every((v, i) => Math.abs(v - expected.elements[i]) < 1e-6)).toBe(true);
        layer.setLocation(43.05, 5.9, 0);
        layer.dispose();
        const calls = probe.mock.calls.length;
        frames(5);
        expect(probe.mock.calls.length).toBe(calls);
    });
});
