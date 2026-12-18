import { describe, expect, it } from 'vitest';
import { Texture } from 'three';
import { texture } from 'three/tsl';
import { loadAtmosphere } from './runtime';

describe('atmosphere runtime', () => {
    it('draws no stars: the sky the aerial perspective paints leaves them out (their full-screen pass never runs)', async () => {
        const rt = await loadAtmosphere();
        expect(rt).not.toBeNull();
        const ap = rt!.aerialPerspective(texture(new Texture()), texture(new Texture())) as { skyNode: { showStars: boolean } };
        expect(ap.skyNode.showStars).toBe(false);
    });

    it('exposes the local frame (world → ECEF) so the sky needs no static geospatial import', async () => {
        const rt = await loadAtmosphere();
        const m = rt!.worldToECEF(46.45, 6.6, 372);
        expect(m.elements).toHaveLength(16);
        const up = rt!.worldDirToECEF(m, { x: 0, y: 1, z: 0 } as never);
        expect(Math.hypot(up.x, up.y, up.z)).toBeCloseTo(1, 6);
    });

    it('converts a world point to geodetic through a frame (the map anchor needs no static geospatial import)', async () => {
        const rt = await loadAtmosphere();
        const g = rt!.worldToGeodetic(rt!.worldToECEF(46.45, 6.6, 372), { x: 0, z: 0 });
        expect(g.latDeg).toBeCloseTo(46.45, 6);
        expect(g.lonDeg).toBeCloseTo(6.6, 6);
    });
});

