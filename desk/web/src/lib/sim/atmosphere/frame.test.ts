import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { ecefDirToWorld, worldDirToECEF, worldToECEF, worldToGeodetic } from './frame';

const RAD = Math.PI / 180;
const close = (a: Vector3, b: Vector3) => expect(a.distanceTo(b)).toBeLessThan(1e-6);

describe('worldToECEF', () => {
    const lat = 46.45, lon = 6.6;
    const m = worldToECEF(lat, lon, 372);
    const east = new Vector3(-Math.sin(lon * RAD), Math.cos(lon * RAD), 0);
    const north = new Vector3(-Math.sin(lat * RAD) * Math.cos(lon * RAD), -Math.sin(lat * RAD) * Math.sin(lon * RAD), Math.cos(lat * RAD));
    const up = new Vector3(Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD));

    it('maps world x→east, y→up, z→south at the geodetic point', () => {
        close(worldDirToECEF(m, new Vector3(1, 0, 0)), east);
        close(worldDirToECEF(m, new Vector3(0, 1, 0)), up);
        close(worldDirToECEF(m, new Vector3(0, 0, -1)), north);
    });
    it('puts the world origin at the WGS84 point (within 1 m of the spherical estimate direction, radius ≈ 6.37e6 m)', () => {
        const o = new Vector3().setFromMatrixPosition(m);
        expect(o.length()).toBeGreaterThan(6.36e6);
        expect(o.length()).toBeLessThan(6.38e6);
        expect(o.clone().normalize().angleTo(up)).toBeLessThan(0.004);   // geodetic vs geocentric latitude
    });
    it('round-trips directions (orthonormal rotation)', () => {
        const d = new Vector3(0.3, 0.8, -0.52).normalize();
        close(ecefDirToWorld(m, worldDirToECEF(m, d)), d);
    });
});

describe('worldToGeodetic', () => {
    it("a water-plane point's geodetic position through an (anchored) frame: the origin is the location, x east, −z north", () => {
        const m = worldToECEF(46.45, 6.6, 372);
        const g = worldToGeodetic(m, { x: 0, z: 0 });
        expect(g.latDeg).toBeCloseTo(46.45, 6);
        expect(g.lonDeg).toBeCloseTo(6.6, 6);
        expect((worldToGeodetic(m, { x: 1000, z: 0 }).lonDeg - 6.6) * 111320 * Math.cos((46.45 * Math.PI) / 180)).toBeCloseTo(1000, -1);
        expect(worldToGeodetic(m, { x: 0, z: -1000 }).latDeg).toBeGreaterThan(46.45);
    });
});

