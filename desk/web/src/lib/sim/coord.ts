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

import { Vector3 } from 'three';

/**
 * Convert a body-frame vector (offset, force, velocity, ...) to three.js
 * world frame. Direction-only — no translation.
 */
export function fcsVecToThree(x: number, y: number, z: number): Vector3 {
    return new Vector3(y, -z, -x);
}
