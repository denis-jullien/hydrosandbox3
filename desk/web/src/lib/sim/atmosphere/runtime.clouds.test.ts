// The runtime's session clouds: one renderer (textures loaded once), rebuilt after dropClouds or a
// failed load, disposed with the runtime.
import { describe, expect, it, vi } from 'vitest';
import { Data3DTexture, Texture } from 'three';

let fail = false;
vi.mock('./clouds/assets', () => ({
    loadCloudTextures: async () => {
        if (fail) throw new Error('404');
        const vol = () => new Data3DTexture(new Uint8Array(1), 1, 1, 1);
        return { shape: vol(), shapeDetail: vol(), localWeather: new Texture(), turbulence: new Texture() };
    },
}));

import { loadAtmosphere } from './runtime';

describe('runtime clouds', () => {
    it('loads once, retries after a failure, rebuilds after dropClouds, disposes with the runtime', async () => {
        const rt = (await loadAtmosphere())!;
        fail = true;
        const failed = rt.createClouds('/x');
        await expect(failed).rejects.toThrow('404');
        fail = false;
        const a = rt.createClouds('/x');
        expect(a).not.toBe(failed);                       // retried
        const ra = await a;
        expect(rt.createClouds('/x')).toBe(a);            // cached
        rt.dropClouds();
        const b = rt.createClouds('/x');
        expect(b).not.toBe(a);                            // rebuilt
        const rb = (await b) as unknown as { dispose(): void };
        expect(rb).not.toBe(ra);
        const spy = vi.spyOn(rb, 'dispose');
        rt.dispose();
        expect(spy).toHaveBeenCalled();
    });
});

describe('runtime dropClouds', () => {
    it('tells the listeners (the sky owns the drop) and disposes the dropped renderer after the frame', async () => {
        vi.useFakeTimers();
        const rt = (await loadAtmosphere())!;
        const r = (await rt.createClouds('/x')) as unknown as { dispose(): void };
        const spy = vi.spyOn(r, 'dispose');
        const dropped = vi.fn();
        const off = rt.onCloudsDropped(dropped);
        rt.dropClouds();
        expect(dropped).toHaveBeenCalledTimes(1);
        expect(spy).not.toHaveBeenCalled();                 // the current frame may still use it
        vi.runAllTimers();
        expect(spy).toHaveBeenCalledTimes(1);
        off();
        rt.dropClouds();
        expect(dropped).toHaveBeenCalledTimes(1);           // unsubscribed
        vi.useRealTimers();
    });
});
