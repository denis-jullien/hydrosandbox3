import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { UNDERWATER_POLAR, applyFloor } from './cameraLimits';

describe('camera limits under water', () => {
    it('the orbit may go well below the horizon (0.95 π)', () => {
        expect(UNDERWATER_POLAR).toBeCloseTo(0.95 * Math.PI);
    });
    it('the camera and its target are kept above the floor; above it nothing moves', () => {
        const cam = { position: new Vector3(0, -9, 0) }, target = new Vector3(0, -12, 0);
        expect(applyFloor(cam, target, -8)).toBe(true);
        expect(cam.position.y).toBeCloseTo(-7.9);
        expect(target.y).toBeCloseTo(-7.9);
        const cam2 = { position: new Vector3(0, 2, 0) }, t2 = new Vector3(0, 0.5, 0);
        expect(applyFloor(cam2, t2, -8)).toBe(false);
    });
    it('a raised floor (the seabed moved up, or shown again) lifts a camera that was deeper', () => {
        const cam = { position: new Vector3(0, -20, 0) }, target = new Vector3(0, -1, 0);
        applyFloor(cam, target, -12);
        expect(cam.position.y).toBeCloseTo(-11.9);
    });
});
