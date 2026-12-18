import { describe, expect, it } from 'vitest';
import { BoxGeometry, Group, Mesh, MeshBasicMaterial, Vector3 } from 'three';
import { NORMAL_BIAS_MAX, NORMAL_BIAS_TEXELS, createShadowFitter, fitShadow, lightBasis, shadowOnceAFrame, vesselLocalSphere } from './shadowFit';

describe('the shadow fit (the sun shadow camera around the vessel)', () => {
    const sun = new Vector3(0.3, 0.8, 0.52).normalize();
    it('the box holds the sphere, its half-extent follows the radius, the normal bias the texel', () => {
        const a = fitShadow(new Vector3(1, 2, 3), 6, sun, 4096), b = fitShadow(new Vector3(1, 2, 3), 9, sun, 4096);
        expect(a.half).toBeGreaterThanOrEqual(6);
        expect(b.half / a.half).toBeCloseTo(1.5, 9);
        expect(b.normalBias / a.normalBias).toBeCloseTo(1.5, 9);         // below the cap
        expect(a.normalBias).toBeCloseTo(NORMAL_BIAS_TEXELS * (2 * a.half / 4096), 12);
    });
    it("the normal bias is capped (final review: Low's 1024 map gave 11 cm, the shadows detached at contacts)", () => {
        const low = fitShadow(new Vector3(), 6, sun, 1024);
        expect(low.normalBias).toBeLessThanOrEqual(NORMAL_BIAS_MAX);
        expect(NORMAL_BIAS_MAX).toBeCloseTo(0.05, 12);
    });
    it('the target snaps to whole texels in the light plane (no shimmer as the boat moves)', () => {
        const c = new Vector3(10.37, 0.4, -7.91), f0 = fitShadow(c, 6, sun, 4096), texel = 2 * f0.half / 4096;
        const { right } = lightBasis(sun);
        const f1 = fitShadow(c.clone().addScaledVector(right, 0.3 * texel), 6, sun, 4096);
        const f2 = fitShadow(c.clone().addScaledVector(right, 1.2 * texel), 6, sun, 4096);
        const d1 = f1.target.clone().sub(f0.target).dot(right) / texel, d2 = f2.target.clone().sub(f0.target).dot(right) / texel;
        expect([0, 1]).toContain(Math.round(d1));
        expect(Math.abs(d1 - Math.round(d1))).toBeLessThan(1e-6);
        expect(Math.abs(d2 - Math.round(d2))).toBeLessThan(1e-6);
        expect(Math.round(d2) - Math.round(d1)).toBeGreaterThanOrEqual(0);
        const { up } = lightBasis(sun), off = f0.target.clone().sub(c);
        expect(Math.hypot(off.dot(right), off.dot(up))).toBeLessThanOrEqual(texel * Math.SQRT1_2 + 1e-9);
        expect(Math.abs(off.dot(sun))).toBeLessThan(1e-9);      // along the light: unchanged
    });
    it("the vessel's sphere: its shadow-casting meshes only (not the arrows), in the group's frame", () => {
        const g = new Group(), mat = new MeshBasicMaterial();
        const hull = new Mesh(new BoxGeometry(10, 1, 3), mat); hull.castShadow = true;
        const mast = new Mesh(new BoxGeometry(0.2, 4, 0.2), mat); mast.castShadow = true; mast.position.set(2, 2, 0);
        const arrow = new Mesh(new BoxGeometry(0.1, 30, 0.1), mat);
        g.add(hull, mast, arrow);
        g.position.set(100, 0, 50);
        g.updateMatrixWorld(true);
        const s = vesselLocalSphere(g)!;
        expect(s.radius).toBeGreaterThan(5);
        expect(s.radius).toBeLessThan(7);
        expect(Math.abs(s.center.x)).toBeLessThan(1);      // local, not the group's world position
    });
});

describe('the shadow fitter follows a reloaded vessel (final review: same mesh count, new geometry)', () => {
    const robot = (len: number) => {
        const r = new Group(), mat = new MeshBasicMaterial();
        for (const x of [-1, 1]) { const m = new Mesh(new BoxGeometry(len, 1, 1), mat); m.castShadow = true; m.position.x = x; r.add(m); }
        return r;
    };
    it('a new robot inside the same vessel group refits the box within a second (60 frames)', () => {
        const vessel = new Group(), target = new Group();
        vessel.add(robot(4));
        const light = { shadow: { camera: { left: -30, right: 30, top: 30, bottom: -30, updateProjectionMatrix() {} }, mapSize: { width: 4096 }, normalBias: 0 } };
        const fitter = createShadowFitter(), sun = new Vector3(0, 1, 0.3).normalize();
        fitter.update(light, target, vessel, sun);
        const small = light.shadow.camera.right;
        vessel.remove(vessel.children[0]);
        vessel.add(robot(16));                                          // the same two meshes, 4× longer
        for (let i = 0; i < 61; i++) fitter.update(light, target, vessel, sun);
        expect(light.shadow.camera.right).toBeGreaterThan(small * 2);
    });
});

describe('shadowOnceAFrame', () => {
    it("the sun's shadow map drawn once a frame (the first render after the fit), not once per render call", () => {
        const shadow = { autoUpdate: true, needsUpdate: false };
        shadowOnceAFrame(shadow);
        expect(shadow).toEqual({ autoUpdate: false, needsUpdate: true });
    });
});
