import { describe, expect, it } from 'vitest';
import { Data3DTexture, Group, PerspectiveCamera, Texture, Vector3, type RenderTarget } from 'three';
import { CloudsRenderer } from './cloudsRenderer';
import { cloudsQuality } from './quality';
import { cloudsUniforms } from './media';
import { takramShadow, takramShadowTarget } from '$lib/sim/clouds/shadowSample';

describe('CloudsRenderer.update', () => {
    it('refreshes the camera matrices first (the clouds stage runs before three renders)', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        // No settings (deactivated): returns right after the camera refresh (no renderer calls).
        const cam = new PerspectiveCamera();
        cam.position.set(1, 2, 3);   // matrixWorld not updated yet
        r.update({} as never, cam, new Vector3(0, 1, 0), 0.016);
        expect(cam.matrixWorld.elements.slice(12, 15)).toEqual([1, 2, 3]);
    });
    it('deactivates without disposing (kept for the next Atmosphere mount)', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        r.setSettings({ preset: 'cumulus', coverage: 0.3, quality: 'low', windDirWorld: [1, 0, 0], windSpeed: 15 });
        r.deactivate();
        expect(r.active).toBe(false);
        r.setSettings({ preset: 'cumulus', coverage: 0.3, quality: 'low', windDirWorld: [1, 0, 0], windSpeed: 15 });
        expect(r.active).toBe(true);
    });
    it('re-renders the environment when takram\'s LUTs update (they are computed asynchronously)', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const listeners: Record<string, () => void> = {};
        const ctx = { lutNode: { addEventListener: (t: string, f: () => void) => (listeners[t] = f) } };
        new CloudsRenderer(ctx as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        expect(typeof listeners.update).toBe('function');
    });
    it('sets the shadow uniforms per mode: off without maps, hold keeps them (clouds and materials)', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        r.setSettings({ preset: 'cumulus', coverage: 0.3, quality: 'low', windDirWorld: [1, 0, 0], windSpeed: 15 });
        const q = cloudsQuality('low');
        takramShadowTarget.setSize(q.shadow.mapSize, q.shadow.mapSize);   // update() sizes it before the shadows
        const renderShadows = (sun: Vector3) => (r as unknown as { renderShadows(a: unknown, s: Vector3, q: unknown, m: unknown): void }).renderShadows({}, sun, q, {});
        const low = new Vector3(Math.cos(0.001), Math.sin(0.001), 0);   // ≈ 0.06°: the hold band
        renderShadows(low);                                             // nothing rendered yet
        expect(takramShadow.enabled.value).toBe(0);
        expect(cloudsUniforms.shadowTopHeight.value).toBe(0);
        (r as unknown as { held: unknown }).held = { sun: low.clone(), preset: 'cumulus', mapSize: q.shadow.mapSize };
        renderShadows(low);
        expect(takramShadow.enabled.value).toBe(1);
        expect(cloudsUniforms.shadowTopHeight.value).toBeGreaterThan(0);
        renderShadows(new Vector3(Math.cos(0.1), Math.sin(-0.1), 0));  // ≈ −5.7°: off
        expect(takramShadow.enabled.value).toBe(0);
    });
});

describe('CloudsRenderer resize (black blotches in the sky after a canvas resize)', () => {
    // three reallocates a render target's GPU textures on setSize only once it renders into it: the history
    // target the resolve reads first after a resize has not been (it was a copy destination once: each copy
    // into it failed after the canvas grew, a smaller canvas resolved against a misregistered history).
    // Re-initialising both alternating targets through the renderer reallocates them at the new size.
    it('re-initialises both history targets at their new size, once per size change', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        const inits: [RenderTarget, number, number][] = [];
        const renderer = { initRenderTarget: (t: RenderTarget) => inits.push([t, t.width, t.height]) };
        expect(r.resizeTargets(renderer as never, 844, 1150)).toBe(true);
        const { targets } = (r as unknown as { history: { targets: RenderTarget[] } }).history;
        for (const t of targets) expect(inits).toContainEqual([t, 844, 1150]);
        expect(r.resizeTargets(renderer as never, 844, 1150)).toBe(false);
        expect(inits).toHaveLength(2);
    });
});

describe('CloudsRenderer occluder cadence (its ~90 terrain draws were ≈ 2 ms of a frame\'s CPU)', () => {
    it('draws the occluder every 2nd frame, the clouds stopping at the last one between; at once when it reappears', () => {
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        const terrain = new Group();
        r.setOccluder(terrain);
        const drawn: unknown[] = [];
        const renderer = { setRenderTarget: () => {}, render: (o: unknown) => drawn.push(o) };
        const cam = new PerspectiveCamera();
        const pass = (r as unknown as { pass: { occluded: { value: number } } }).pass;
        const frame = () => (r as unknown as { renderClouds(a: unknown, c: unknown, m: unknown, w: number, h: number): void }).renderClouds(renderer, cam, { clouds: {}, resolve: {} }, 64, 64);
        const occluderDraws = () => drawn.filter((o) => o === terrain).length;
        frame();
        expect(occluderDraws()).toBe(1);                      // the first frame draws it
        const occluded: number[] = [];
        for (let i = 0; i < 8; i++) { frame(); occluded.push(pass.occluded.value); }
        expect(occluderDraws()).toBe(1 + 4);                  // then every 2nd frame …
        expect(occluded).toEqual([1, 1, 1, 1, 1, 1, 1, 1]);   // … the clouds stopping at it on every frame
        terrain.visible = false;
        frame();
        expect(pass.occluded.value).toBe(0);
        const before = occluderDraws();
        terrain.visible = true;
        frame();                                              // reappears: drawn now, not a frame later
        expect(occluderDraws()).toBe(before + 1);
        expect(pass.occluded.value).toBe(1);
    });
});

describe('CloudsRenderer occluder (terrain)', () => {
    const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
    it('stops the clouds at an occluder only while one is set and shown', () => {
        const r = new CloudsRenderer({} as never, { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture(), stbn: null });
        const active = () => (r as unknown as { occluderActive(): boolean }).occluderActive();
        expect(active()).toBe(false);
        const terrain = new Group();
        r.setOccluder(terrain);
        expect(active()).toBe(true);
        terrain.visible = false;                 // e.g. while the terrain's water level loads
        expect(active()).toBe(false);
        terrain.visible = true;
        r.setOccluder(null);
        expect(active()).toBe(false);
    });
});
