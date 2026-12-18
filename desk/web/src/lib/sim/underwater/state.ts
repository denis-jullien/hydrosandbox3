// The underwater state as plain numbers (spec 2026-10-03-underwater-view-design §1, 2, 7): the lens
// (the near-plane point a pixel looks through, above / below), when the underwater path runs, the camera's
// floor. nodes.ts mirrors the lens test.
import { Matrix4, Vector3, Vector4 } from 'three';

/** The wake's largest height (m), and the margin above it before the path stops (the near plane, the
 *  waves' change across it). */
const WAKE_MAX_M = 0.3, MARGIN_M = 0.2;
const FLOOR_NO_SEABED = 30, FLOOR_CLEARANCE = 0.1;

const _v = new Vector4();
/** The world point on the camera's near plane at NDC (x, y): depth 0 (forward) or 1 (reversed depth). */
export function nearPlanePoint(projInv: Matrix4, camWorld: Matrix4, ndcX: number, ndcY: number, reversed: boolean): Vector3 {
    _v.set(ndcX, ndcY, reversed ? 1 : 0, 1).applyMatrix4(projInv);
    return new Vector3(_v.x / _v.w, _v.y / _v.w, _v.z / _v.w).applyMatrix4(camWorld);
}

export function classifyLens(pointY: number, surfaceY: number): { under: boolean; dist: number } {
    const dist = pointY - surfaceY;
    return { under: dist < 0, dist };
}

/** Whether the path runs: `localWater` is the waves' height at the camera already (no Hs on top). */
export const underwaterActive = (camY: number, localWater: number): boolean =>
    camY <= localWater + WAKE_MAX_M + MARGIN_M;

export const cameraFloor = (seabedShown: boolean, seabedDepth: number): number => -(seabedShown ? seabedDepth : FLOOR_NO_SEABED);
export const clampToFloor = (y: number, floor: number): number => Math.max(y, floor + FLOOR_CLEARANCE);

/** The prepass returns to its usual size after this long without the underwater path. */
export const PREPASS_SHRINK_S = 3;
/** Whether the refraction prepass is drawing-buffer sized: at once when the path runs, back only after
 *  PREPASS_SHRINK_S without it (each resize reallocates ≈ 30 MB; the active state flips with the waves). */
export function createPrepassLatch() {
    let big = false, idle = 0;
    return (active: boolean, dt: number): boolean => {
        if (active) { big = true; idle = 0; }
        else if (big && (idle += dt) >= PREPASS_SHRINK_S) big = false;
        return big;
    };
}
