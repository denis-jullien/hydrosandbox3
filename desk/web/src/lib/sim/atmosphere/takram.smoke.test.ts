// Guards the patch-package fix for takram issue #111 (three r185+ removed struct().layout): the
// WebGPU entry must import and build its context under three 0.186.
import { describe, expect, it } from 'vitest';

describe('takram three-atmosphere WebGPU entry', () => {
    it('imports and constructs an AtmosphereContext', async () => {
        const m = await import('@takram/three-atmosphere/webgpu');
        const ctx = new m.AtmosphereContext();
        expect(ctx.matrixWorldToECEF.value.elements).toHaveLength(16);
        expect(typeof m.aerialPerspective).toBe('function');
        expect(typeof m.skyBackground).toBe('function');
    });
});

// Guards the patch-package change of takram's default asset URLs: their blue noise and star catalogue
// are self-hosted in static/takram-clouds (every instance and clone takes the default: nothing online).
describe("takram's default assets", () => {
    it('point at the self-hosted files, not GitHub', async () => {
        const { DEFAULT_STBN_URL } = await import('@takram/three-geospatial');
        const { DEFAULT_STARS_DATA_URL } = await import('@takram/three-atmosphere');
        expect(DEFAULT_STBN_URL).toBe('/takram-clouds/stbn.bin');
        expect(DEFAULT_STARS_DATA_URL).toBe('/takram-clouds/stars.bin');
    });
});
