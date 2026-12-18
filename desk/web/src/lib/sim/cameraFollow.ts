// The viewer's camera modes (C cycles them): free — the orbit camera keeps its world direction; follow —
// it also turns about the vertical through its target by the vessel's heading change each frame, so it
// keeps its place relative to the vessel as it turns (heading only: the horizon level), the user's orbit
// and zoom on top; on board — a first-person view from above the hull, fixed in the vessel's frame
// (heading, pitch and roll: the horizon tilts with it), the wheel zooming its field of view; back to the
// orbit camera where it was.
import { Box3, Matrix4, PerspectiveCamera, Quaternion, Vector3, type Mesh, type Object3D } from 'three';

export type CameraMode = 'free' | 'follow' | 'pov';
const CYCLE: readonly CameraMode[] = ['free', 'follow', 'pov'];
export const nextCameraMode = (mode: CameraMode): CameraMode => CYCLE[(CYCLE.indexOf(mode) + 1) % CYCLE.length];

/** The orbit camera's field of view, and the on-board view's first. */
export const ORBIT_FOV = 55;
export const POV_FOV = 55;
const FOV_MIN = 20, FOV_MAX = 90;
/** The on-board eye above the hull's top (m), and its look below the vessel's forward (rad). */
const EYE_ABOVE = 0.2;
const LOOK_DOWN = (8 * Math.PI) / 180;
/** A camera looks along its −Z: turned about its X by −LOOK_DOWN it looks a little down. */
const TILT = new Quaternion().setFromAxisAngle(new Vector3(1, 0, 0), -LOOK_DOWN);

/** Body +x (forward) in three's frame (coord.ts: FSD x → −three z). */
const FORWARD = new Vector3(0, 0, -1);
const UP = new Vector3(0, 1, 0);
const scratch = new Vector3();

/** The vessel's heading (rad): the rotation about three's up axis of its forward direction, levelled. */
export function headingOf(q: Quaternion): number {
    const f = scratch.copy(FORWARD).applyQuaternion(q);
    return Math.atan2(-f.x, -f.z);
}

export function createHeadingFollow() {
    let last: number | null = null;
    return {
        /** A frame: with `on`, the camera (position, moved in place) turned about the vertical through
         *  `target` by the heading's change since the last frame followed; off, nothing (and the next
         *  frame on starts from there). True when it turned the camera (then to aim at the target again). */
        step(vessel: Quaternion, camera: Vector3, target: Vector3, on: boolean): boolean {
            if (!on) {
                last = null;
                return false;
            }
            const heading = headingOf(vessel);
            // A rotation: through ±180° a change of −358° turns it as +2° does.
            const turned = last !== null && heading !== last;
            if (turned) camera.sub(target).applyAxisAngle(UP, heading - last!).add(target);
            last = heading;
            return turned;
        },
    };
}

/** The box of `meshes` (under `root`) in `root`'s own frame, whatever its pose. */
export function localBox(root: Object3D, meshes: readonly Mesh[]): Box3 {
    root.updateWorldMatrix(true, true);
    const toRoot = new Matrix4().copy(root.matrixWorld).invert();
    const box = new Box3(), part = new Box3(), m = new Matrix4();
    for (const mesh of meshes) {
        if (!mesh.geometry.boundingBox) mesh.geometry.computeBoundingBox();
        box.union(part.copy(mesh.geometry.boundingBox!).applyMatrix4(m.multiplyMatrices(toRoot, mesh.matrixWorld)));
    }
    return box;
}

/** The on-board eye in the vessel's frame: above its hull's box (in that frame) at mid-length, centred. */
export function eyeAboveHull(hull: Box3): Vector3 {
    return new Vector3((hull.min.x + hull.max.x) / 2, hull.max.y + EYE_ABOVE, (hull.min.z + hull.max.z) / 2);
}

/** The on-board field of view after a wheel turn of `deltaY` (up: narrower, zooming in). */
export function zoomFov(fov: number, deltaY: number): number {
    return Math.min(FOV_MAX, Math.max(FOV_MIN, fov * Math.exp(deltaY * 0.001)));
}

export function createCameraModes() {
    const follow = createHeadingFollow();
    let orbitOffset: Vector3 | null = null;   // the orbit camera around its target, kept while on board
    return {
        /** A frame in `mode`: the camera moved as the mode has it (the vessel's pose; the orbit camera's
         *  `target`; the on-board `eye` in the vessel's frame, null until the hull is known). `orbit`: the
         *  orbit controls on; `aim`: the camera to aim at its target again (turned, or back from on board). */
        step(mode: CameraMode, vessel: { position: Vector3; quaternion: Quaternion }, camera: PerspectiveCamera, target: Vector3, eye: Vector3 | null): { orbit: boolean; aim: boolean } {
            if (mode === 'pov') {
                if (!orbitOffset) {
                    orbitOffset = camera.position.clone().sub(target);
                    camera.fov = POV_FOV;
                    camera.updateProjectionMatrix();
                }
                follow.step(vessel.quaternion, camera.position, target, false);
                if (eye) {
                    camera.position.copy(eye).applyQuaternion(vessel.quaternion).add(vessel.position);
                    camera.quaternion.copy(vessel.quaternion).multiply(TILT);
                }
                return { orbit: false, aim: false };
            }
            let back = false;
            if (orbitOffset) {
                camera.position.copy(target).add(orbitOffset);
                orbitOffset = null;
                camera.fov = ORBIT_FOV;
                camera.updateProjectionMatrix();
                back = true;
            }
            const turned = follow.step(vessel.quaternion, camera.position, target, mode === 'follow');
            return { orbit: true, aim: back || turned };
        },
    };
}
