// Pose conversions between the ROS view frames (REP-103: `map` ENU, `base_link` FLU) and the
// viewer. The vessel group's local frame stays body FSD mapped by coord.ts, (x, y, z) →
// (y, −z, −x), so the camera rig and water keep working; the URDF robot (root `base_link`, FLU)
// hangs under it through FLU_TO_VESSEL.
//
//   world position  = A · t_ENU             A: ENU → three, (E, N, U) → (E, U, −N)
//   group rotation  = A · R_ENU←FLU · Mᵀ    M = FLU_TO_VESSEL
//
// A level boat heading north gets the identity, as the old NED `/fcs/pose` path gave.

import { Matrix4, Quaternion, Vector3 } from 'three';

export function enuToThree(e: number, n: number, u: number, out = new Vector3()): Vector3 {
    return out.set(e, u, -n);
}

// Matrix4.set is row-major.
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
