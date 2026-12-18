import { describe, expect, it } from 'vitest';
import { Quaternion, Vector3 } from 'three';
import { enuToThree, fcsVecToThree, FLU_TO_VESSEL, FSD_TO_VESSEL, vesselPoseFromTf } from './coord';

const deg = Math.PI / 180;
const about = (x: number, y: number, z: number, angle: number) =>
    new Quaternion().setFromAxisAngle(new Vector3(x, y, z).normalize(), angle);
// FLU → ENU rotation of a level boat heading north: FLU x → north.
const north = about(0, 0, 1, 90 * deg);

function pose(q: Quaternion, t = { x: 0, y: 0, z: 0 }) {
    const position = new Vector3();
    const quaternion = new Quaternion();
    vesselPoseFromTf(t, { x: q.x, y: q.y, z: q.z, w: q.w }, position, quaternion);
    return { position, quaternion };
}

function expectClose(v: Vector3, x: number, y: number, z: number) {
    expect(v.distanceTo(new Vector3(x, y, z))).toBeLessThan(1e-9);
}

// Vessel-group local frame = body FSD through coord.ts: forward −z, starboard +x, up +y.
const FORWARD = new Vector3(0, 0, -1);
const STARBOARD = new Vector3(1, 0, 0);

describe('enuToThree', () => {
    it('maps east, north, up to three +x, −z, +y', () => {
        expectClose(enuToThree(1, 2, 3), 1, 3, -2);
    });
});

describe('FSD_TO_VESSEL', () => {
    it('sends body FSD forward, starboard, down to vessel −z, +x, −y (fcsVecToThree)', () => {
        for (const [x, y, z] of [[1, 0, 0], [0, 1, 0], [0, 0, 1], [0.3, -0.7, 2]]) {
            const v = fcsVecToThree(x, y, z);
            expectClose(new Vector3(x, y, z).applyQuaternion(FSD_TO_VESSEL), v.x, v.y, v.z);
        }
        expectClose(new Vector3(1, 0, 0).applyQuaternion(FSD_TO_VESSEL), 0, 0, -1);
        expectClose(new Vector3(0, 0, 1).applyQuaternion(FSD_TO_VESSEL), 0, -1, 0);
    });
});

describe('FLU_TO_VESSEL', () => {
    it('sends FLU forward, left, up to vessel −z, −x, +y', () => {
        expectClose(new Vector3(1, 0, 0).applyQuaternion(FLU_TO_VESSEL), 0, 0, -1);
        expectClose(new Vector3(0, 1, 0).applyQuaternion(FLU_TO_VESSEL), -1, 0, 0);
        expectClose(new Vector3(0, 0, 1).applyQuaternion(FLU_TO_VESSEL), 0, 1, 0);
    });
});

describe('vesselPoseFromTf', () => {
    it('gives the identity for a level boat heading north, as the NED path did', () => {
        expect(pose(north).quaternion.angleTo(new Quaternion())).toBeLessThan(1e-9);
    });
    it('points the bow along three +x when heading east', () => {
        expectClose(FORWARD.clone().applyQuaternion(pose(new Quaternion()).quaternion), 1, 0, 0);
    });
    it('raises the bow for a nose-up pitch', () => {
        const q = north.clone().multiply(about(0, 1, 0, -10 * deg));   // −10° about FLU left
        expectClose(FORWARD.clone().applyQuaternion(pose(q).quaternion), 0, Math.sin(10 * deg), -Math.cos(10 * deg));
    });
    it('lowers starboard for a positive (starboard-down) roll', () => {
        const q = north.clone().multiply(about(1, 0, 0, 10 * deg));    // +10° about FLU forward
        expectClose(STARBOARD.clone().applyQuaternion(pose(q).quaternion), Math.cos(10 * deg), -Math.sin(10 * deg), 0);
    });
    it('places the boat at the ENU translation', () => {
        expectClose(pose(north, { x: 1, y: 2, z: 3 }).position, 1, 3, -2);
    });
});
