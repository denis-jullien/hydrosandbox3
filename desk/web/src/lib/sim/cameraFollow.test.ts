import { describe, expect, it } from 'vitest';
import { Box3, BoxGeometry, Euler, Group, Mesh, PerspectiveCamera, Quaternion, Vector3 } from 'three';
import { createCameraModes, createHeadingFollow, eyeAboveHull, headingOf, localBox, nextCameraMode, POV_FOV, zoomFov } from './cameraFollow';

const deg = Math.PI / 180;
/** A vessel attitude (three's frame): heading about +Y, then pitch and roll (Euler YXZ). */
const attitude = (headingDeg: number, pitchDeg = 0, rollDeg = 0) => new Quaternion().setFromEuler(new Euler(pitchDeg * deg, headingDeg * deg, rollDeg * deg, 'YXZ'));

describe('heading', () => {
    it('is the rotation about the vertical, pitch and roll aside', () => {
        expect(headingOf(attitude(0))).toBeCloseTo(0, 9);
        expect(headingOf(attitude(30))).toBeCloseTo(30 * deg, 9);
        expect(headingOf(attitude(-120))).toBeCloseTo(-120 * deg, 9);
        expect(headingOf(attitude(30, 8, -12))).toBeCloseTo(30 * deg, 2);
    });
});

describe('heading follow', () => {
    const target = new Vector3(10, 0, -4);
    /** The camera's offset from the target in the vessel's heading frame (what the mode keeps). */
    const inHeadingFrame = (camera: Vector3, headingDeg: number) => camera.clone().sub(target).applyAxisAngle(new Vector3(0, 1, 0), -headingDeg * deg);

    it('keeps the camera where it is relative to the vessel as it turns (distance and height too)', () => {
        const follow = createHeadingFollow();
        const camera = new Vector3(13, 2, 1);
        const start = inHeadingFrame(camera, 10);
        for (const h of [10, 25, 60, 95]) follow.step(attitude(h), camera, target, true);
        expect(inHeadingFrame(camera, 95).distanceTo(start)).toBeLessThan(1e-9);
        expect(camera.y).toBeCloseTo(2, 9);
    });

    it('turns the short way through ±180°', () => {
        const follow = createHeadingFollow();
        const camera = new Vector3(13, 2, 1);
        const start = inHeadingFrame(camera, 179);
        follow.step(attitude(179), camera, target, true);
        follow.step(attitude(-179), camera, target, true);
        expect(inHeadingFrame(camera, -179).distanceTo(start)).toBeLessThan(1e-9);
    });

    it('off, the camera stays put; turned on, it starts from where it is (no jump)', () => {
        const follow = createHeadingFollow();
        const camera = new Vector3(13, 2, 1);
        follow.step(attitude(0), camera, target, false);
        follow.step(attitude(45), camera, target, false);
        expect(camera.toArray()).toEqual([13, 2, 1]);
        follow.step(attitude(90), camera, target, true);
        expect(camera.toArray()).toEqual([13, 2, 1]);
        follow.step(attitude(100), camera, target, true);
        expect(inHeadingFrame(camera, 100).distanceTo(inHeadingFrame(new Vector3(13, 2, 1), 90))).toBeLessThan(1e-9);
    });
});

describe('camera modes', () => {
    it('cycle free → follow → on board → free', () => {
        expect(nextCameraMode('free')).toBe('follow');
        expect(nextCameraMode('follow')).toBe('pov');
        expect(nextCameraMode('pov')).toBe('free');
    });

    it('the on-board eye: above the hull at mid-length (20 cm over its top), centred', () => {
        const eye = eyeAboveHull(new Box3(new Vector3(-0.3, -0.1, -1.4), new Vector3(0.3, 0.25, 0)));
        expect(eye.toArray()).toEqual([0, 0.45, -0.7]);
    });

    it('the wheel zooms the on-board view by its field of view, within 20–90°', () => {
        expect(zoomFov(POV_FOV, 0)).toBe(POV_FOV);
        expect(zoomFov(POV_FOV, -100)).toBeLessThan(POV_FOV);
        expect(zoomFov(POV_FOV, 100)).toBeGreaterThan(POV_FOV);
        expect(zoomFov(POV_FOV, -1e6)).toBe(20);
        expect(zoomFov(POV_FOV, 1e6)).toBe(90);
    });

    const vessel = (headingDeg: number, pitchDeg = 0, rollDeg = 0, at = new Vector3(5, 0.3, -2)) => ({ position: at.clone(), quaternion: attitude(headingDeg, pitchDeg, rollDeg) });
    const eye = new Vector3(0, 0.45, -0.7);

    it('on board: the camera fixed in the vessel\'s frame — heading, pitch and roll — looking ahead and a little down', () => {
        const modes = createCameraModes();
        const camera = new PerspectiveCamera(55);
        const target = new Vector3(5, 0.3, -2.5);
        for (const [h, p, r] of [[0, 0, 0], [40, 6, -15], [-90, -4, 20]] as const) {
            const v = vessel(h, p, r);
            const out = modes.step('pov', v, camera, target, eye);
            expect(out.orbit).toBe(false);
            // In the vessel's frame the camera sits at the eye, facing its forward (−Z) tilted down.
            const inv = v.quaternion.clone().invert();
            const local = camera.position.clone().sub(v.position).applyQuaternion(inv);
            expect(local.distanceTo(eye)).toBeLessThan(1e-9);
            const look = new Vector3(0, 0, -1).applyQuaternion(camera.quaternion).applyQuaternion(inv);
            expect(look.z).toBeLessThan(-0.95);
            expect(look.y).toBeLessThan(-0.05);
            expect(Math.abs(look.x)).toBeLessThan(1e-9);
        }
    });

    it('back from on board, the orbit camera returns to where it was around its target (field of view reset)', () => {
        const modes = createCameraModes();
        const camera = new PerspectiveCamera(55);
        camera.position.set(8, 3, 2);
        const target = new Vector3(5, 0.3, -2.5);
        const offset = camera.position.clone().sub(target);
        modes.step('pov', vessel(0), camera, target, eye);
        camera.fov = 30;
        target.add(new Vector3(4, 0, 0));                  // the vessel moved on meanwhile
        const out = modes.step('free', vessel(0), camera, target, eye);
        expect(camera.position.clone().sub(target).distanceTo(offset)).toBeLessThan(1e-9);
        expect(camera.fov).toBe(55);
        expect(out).toEqual({ orbit: true, aim: true });
    });

    it('follow turns the camera and asks to re-aim at the target (else the vessel slides off screen); free does neither', () => {
        const modes = createCameraModes();
        const camera = new PerspectiveCamera(55);
        camera.position.set(8, 3, 2);
        const target = new Vector3(5, 0.3, -2.5);
        expect(modes.step('free', vessel(0), camera, target, eye)).toEqual({ orbit: true, aim: false });
        expect(modes.step('follow', vessel(0), camera, target, eye)).toEqual({ orbit: true, aim: false });
        expect(modes.step('follow', vessel(20), camera, target, eye)).toEqual({ orbit: true, aim: true });
    });
});

describe('the hull box', () => {
    it("is taken in the vessel's own frame, whatever its pose (its meshes' offsets included)", () => {
        const vessel = new Group();
        vessel.position.set(40, 0.3, -12);
        vessel.quaternion.copy(attitude(70, 5, -10));
        const link = new Group();
        link.position.set(0, 0.1, -0.5);
        const hull = new Mesh(new BoxGeometry(0.6, 0.2, 1.2));
        link.add(hull);
        vessel.add(link);
        const box = localBox(vessel, [hull]);
        // Float32 geometry: to 5 decimals.
        expect(box.min.distanceTo(new Vector3(-0.3, 0, -1.1))).toBeLessThan(1e-5);
        expect(box.max.distanceTo(new Vector3(0.3, 0.2, 0.1))).toBeLessThan(1e-5);
    });
});
