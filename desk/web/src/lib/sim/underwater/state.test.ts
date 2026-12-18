import { describe, expect, it } from 'vitest';
import { PerspectiveCamera, WebGPUCoordinateSystem } from 'three';
import { PREPASS_SHRINK_S, cameraFloor, clampToFloor, classifyLens, createPrepassLatch, nearPlanePoint, underwaterActive } from './state';

describe('the lens', () => {
    it("the near-plane point of the screen centre is the camera's position moved by near along its view", () => {
        // WebGPU's clip space (near at depth 0, or 1 with reversed depth), as the viewer's camera.
        for (const reversed of [false, true]) {
            const cam = new PerspectiveCamera(55, 1, 0.1, 1000);
            cam.coordinateSystem = WebGPUCoordinateSystem;
            (cam as unknown as { _reversedDepth: boolean })._reversedDepth = reversed;
            cam.updateProjectionMatrix();
            cam.position.set(3, -0.5, 2);
            cam.lookAt(3, -0.5, -10);
            cam.updateMatrixWorld();
            const p = nearPlanePoint(cam.projectionMatrixInverse, cam.matrixWorld, 0, 0, reversed);
            expect(p.x).toBeCloseTo(3, 6);
            expect(p.y).toBeCloseTo(-0.5, 6);
            expect(p.z).toBeCloseTo(1.9, 6);
        }
    });
    it('below the surface is under', () => {
        expect(classifyLens(-0.2, 0)).toMatchObject({ under: true });
        expect(classifyLens(0.2, 0)).toMatchObject({ under: false });
        expect(classifyLens(-0.002, 0)).toMatchObject({ under: true });
    });
});

describe('when the underwater path runs', () => {
    // The local level is the waves' height at the camera already: only the wake (0.3 m) and a margin
    // (0.2 m: the near plane, the waves' change across it) lie above it — Hs on top of it counted the
    // waves twice and put the on-board camera on the underwater path in any real sea.
    it('inactive above the local water + 0.3 m wake + 0.2 m margin', () => {
        expect(underwaterActive(10, 0)).toBe(false);
        expect(underwaterActive(0.49, 0)).toBe(true);
        expect(underwaterActive(0.51, 0)).toBe(false);
        expect(underwaterActive(1.2, 0.8)).toBe(true);           // on a crest's height
        expect(underwaterActive(-3, 0)).toBe(true);
    });
});

describe('camera limits', () => {
    it('the floor: the seabed depth when shown, else 30 m', () => {
        expect(cameraFloor(true, 8)).toBe(-8);
        expect(cameraFloor(true, 20)).toBe(-20);
        expect(cameraFloor(false, 8)).toBe(-30);
    });
    it('clamps up to the floor (a margin above the seabed), leaves higher positions alone', () => {
        expect(clampToFloor(-9, -8)).toBeCloseTo(-7.9, 9);
        expect(clampToFloor(-2, -8)).toBe(-2);
    });
});

// The refraction prepass is drawing-buffer sized under water: it reallocated (≈ 30 MB) at every flip of the
// active state, i.e. with every wave for a camera just above the band. Large at once, small again only
// after PREPASS_SHRINK_S without the path.
describe('the prepass size hysteresis', () => {
    it('grows at once, shrinks after a steady inactive stretch only', () => {
        const big = createPrepassLatch();
        expect(big(false, 0.016)).toBe(false);
        expect(big(true, 0.016)).toBe(true);
        expect(big(false, 0.5)).toBe(true);                    // a wave dipped away: still large
        expect(big(true, 0.016)).toBe(true);
        expect(big(false, PREPASS_SHRINK_S - 0.1)).toBe(true);
        expect(big(false, 0.2)).toBe(false);
    });
});
