// Coordinate-frame conversion from Fossen body-FSD (the sim's native
// frame) to three.js's right-handed Y-up world.
//
// Body-FSD:   +x forward, +y starboard, +z down
// three.js:   +x right,   +y up,        +z back
//
// Mapping:
//   FCS x →  -three.z   (forward → into screen / out of camera)
//   FCS y →  +three.x   (starboard → right)
//   FCS z →  -three.y   (down → bottom of screen)
//
// The vessel group's local frame is this mapping of body FSD. The craft of `/fcs/scene` (body
// FSD) hangs under it through FSD_TO_VESSEL. The pose of the vessel group comes from the
// `map → base_link` transform of `/tf` (REP-103: `map` ENU, `base_link` FLU):
//
//   world position  = A · t_ENU             A: ENU → three, (E, N, U) → (E, U, −N)
//   group rotation  = A · R_ENU←FLU · Mᵀ    M = FLU_TO_VESSEL
//
// A level boat heading north gets the identity, as the old NED `/fcs/pose` path gave.

import { Matrix4, Quaternion, Vector3 } from 'three';

/**
 * Convert a body-frame vector (offset, force, velocity, ...) to three.js
 * world frame. Direction-only — no translation.
 */
export function fcsVecToThree(x: number, y: number, z: number): Vector3 {
    return new Vector3(y, -z, -x);
}

// Matrix4.set is row-major.

/** Body FSD → vessel frame: (x, y, z) → (y, −z, −x), the mapping of fcsVecToThree as a turn. */
export const FSD_TO_VESSEL = new Quaternion().setFromRotationMatrix(new Matrix4().set(
    0, 1, 0, 0,
    0, 0, -1, 0,
    -1, 0, 0, 0,
    0, 0, 0, 1,
));

export function enuToThree(e: number, n: number, u: number, out = new Vector3()): Vector3 {
    return out.set(e, u, -n);
}

const ENU_TO_THREE = new Quaternion().setFromRotationMatrix(new Matrix4().set(
    1, 0, 0, 0,
    0, 0, 1, 0,
    0, -1, 0, 0,
    0, 0, 0, 1,
));

/** FLU → vessel frame: forward → −z, left → −x, up → +y. */
export const FLU_TO_VESSEL = new Quaternion().setFromRotationMatrix(new Matrix4().set(
    0, -1, 0, 0,
    0, 0, 1, 0,
    -1, 0, 0, 0,
    0, 0, 0, 1,
));

const VESSEL_TO_FLU = FLU_TO_VESSEL.clone().invert();
const rotation = new Quaternion();

/** The vessel group's pose from the `map → base_link` transform (ENU translation, FLU → ENU
 *  rotation). */
export function vesselPoseFromTf(
    translation: { x: number; y: number; z: number },
    rotationEnu: { x: number; y: number; z: number; w: number },
    outPosition: Vector3,
    outQuaternion: Quaternion,
): void {
    enuToThree(translation.x, translation.y, translation.z, outPosition);
    rotation.set(rotationEnu.x, rotationEnu.y, rotationEnu.z, rotationEnu.w);
    outQuaternion.copy(ENU_TO_THREE).multiply(rotation).multiply(VESSEL_TO_FLU);
}
