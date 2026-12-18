// The camera under water (spec §2): the orbit may go below the horizon; the camera and its orbit target
// stay above the floor (the seabed, else 30 m: underwater/state.ts cameraFloor).
import type { Vector3 } from 'three';
import { clampToFloor } from './state';

export const UNDERWATER_POLAR = 0.95 * Math.PI;

export function applyFloor(camera: { position: Vector3 }, target: Vector3, floor: number): boolean {
    const cy = clampToFloor(camera.position.y, floor), ty = clampToFloor(target.y, floor);
    const moved = cy !== camera.position.y || ty !== target.y;
    camera.position.y = cy;
    target.y = ty;
    return moved;
}
