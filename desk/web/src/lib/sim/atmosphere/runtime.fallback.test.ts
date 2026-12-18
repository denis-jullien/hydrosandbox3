// A broken @takram/three-geospatial (e.g. after an upgrade) must only stop the 3D viewer (its card says
// why): the runtime module (imported statically by the sidebar on every route) has to stay loadable.
import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

vi.mock('@takram/three-geospatial', () => {
    throw new Error('geospatial core broken');
});

describe('atmosphere runtime with a broken geospatial core', () => {
    it('still loads and gives up (loadAtmosphere → null), keeping the error for the viewer\'s card', async () => {
        const errors = vi.spyOn(console, 'error').mockImplementation(() => {});
        const m = await import('./runtime');
        expect(await m.loadAtmosphere()).toBeNull();
        expect(get(m.atmosphereError)).toMatch(/\S/);                 // vitest wraps the mock's throw in its own message
        errors.mockRestore();
    });
});
