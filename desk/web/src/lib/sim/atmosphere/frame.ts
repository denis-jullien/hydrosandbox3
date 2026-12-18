// Local scene ↔ ECEF. World axes (x = East, y = Up, z = −North) at a geodetic point (WGS84):
// worldToECEF = ENU→ECEF (takram Ellipsoid) × world→ENU.

import { Matrix3, Matrix4, Vector3 } from 'three';
import { Ellipsoid, Geodetic, radians } from '@takram/three-geospatial';

const WORLD_TO_ENU = new Matrix4().set(
    1, 0, 0, 0,     // e = x
    0, 0, -1, 0,    // n = −z
    0, 1, 0, 0,     // u = y
    0, 0, 0, 1,
);

export function worldToECEF(latDeg: number, lonDeg: number, altM: number): Matrix4 {
    const origin = new Geodetic(radians(lonDeg), radians(latDeg), altM).toECEF();
    const enuToECEF = Ellipsoid.WGS84.getEastNorthUpFrame(origin, new Matrix4());
    return new Matrix4().multiplyMatrices(enuToECEF, WORLD_TO_ENU);
}

const scratch = new Vector3();
const geodetic = new Geodetic();
/** The geodetic position (degrees) of a point on the water plane (y = 0) through a world → ECEF frame. */
export function worldToGeodetic(frame: Matrix4, p: { x: number; z: number }): { latDeg: number; lonDeg: number } {
    geodetic.setFromECEF(scratch.set(p.x, 0, p.z).applyMatrix4(frame));
    return { latDeg: (geodetic.latitude * 180) / Math.PI, lonDeg: (geodetic.longitude * 180) / Math.PI };
}

const rot = new Matrix3();
export function worldDirToECEF(m: Matrix4, dirWorld: Vector3, out = new Vector3()): Vector3 {
    return out.copy(dirWorld).applyMatrix3(rot.setFromMatrix4(m)).normalize();
}
export function ecefDirToWorld(m: Matrix4, dirECEF: Vector3, out = new Vector3()): Vector3 {
    return out.copy(dirECEF).applyMatrix3(rot.setFromMatrix4(m).transpose()).normalize();
}
