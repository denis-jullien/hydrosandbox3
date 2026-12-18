// Frame of one beer-shadow-map cascade: a square of ±halfExtent in the plane perpendicular to the
// sun through the camera, texel-snapped so it does not shimmer as the camera moves; each texel's
// ray starts rayStart along the sun from that plane, above the cloud tops, and marches towards −sun.
// World space (x = E, y = U, z = −N), metres.

import { Vector3 } from 'three';

export interface CascadeFrame {
    centre: Vector3;
    right: Vector3;
    up: Vector3;
    halfExtent: number;
    rayStart: number;
}

const Y = new Vector3(0, 1, 0);
const NORTH = new Vector3(0, 0, -1);

export function cascadeFrame(sunWorld: Vector3, camera: Vector3, halfExtent: number, mapSize: number, topHeight: number): CascadeFrame {
    const s = sunWorld.clone().normalize();
    const right = new Vector3().crossVectors(Math.abs(s.y) > 0.99 ? NORTH : Y, s).normalize();
    const up = new Vector3().crossVectors(s, right).normalize();
    const texel = (2 * halfExtent) / mapSize;
    const a = Math.round(camera.dot(right) / texel) * texel;
    const b = Math.round(camera.dot(up) / texel) * texel;
    const centre = new Vector3().addScaledVector(right, a).addScaledVector(up, b).addScaledVector(s, camera.dot(s));
    // Corners sit at most halfExtent below the centre (right is horizontal, |up.y| ≤ 1).
    const rayStart = Math.min((topHeight + halfExtent + Math.max(0, -centre.y)) / Math.max(s.y, 0.01) + 1000, 4e6);
    return { centre, right, up, halfExtent, rayStart };
}

export type ShadowMode = 'render' | 'hold' | 'off';

/** Beer shadow maps by the world sun direction's y: rendered with the sun above ≈ 0.3°, held (kept,
 *  not re-rendered; clouds at 1–2 km still see the sun) down to ≈ −3°, then off — no pop at sunset. */
export function shadowMode(sunY: number): ShadowMode {
    return sunY > 0.005 ? 'render' : sunY > -0.05 ? 'hold' : 'off';
}

/** The maps a 'hold' would keep: rendered for this preset and map size, with the sun then (angle to
 *  now); null when nothing was rendered yet. */
export interface HeldMaps { sunAngleRad: number; sameLayers: boolean; sameSize: boolean }

/** While the sun is up the maps are re-rendered every SHADOW_EVERY frames: the clouds drift well under a
 *  metre meanwhile (two 256² cascades a frame were ≈ 0.11 ms); at once when they no longer fit — nothing
 *  rendered yet, another preset or size, or a sun moved more than SUN_MOVE_RAD (the manual sliders). */
export const SHADOW_EVERY = 4;
const SUN_MOVE_RAD = (0.1 * Math.PI) / 180;
export function shadowRenderDue(framesSince: number, held: HeldMaps | null): boolean {
    return !held || !held.sameLayers || !held.sameSize || held.sunAngleRad > SUN_MOVE_RAD || framesSince >= SHADOW_EVERY;
}

/** shadowMode, with 'hold' only for maps that still fit (else 'off'): same preset and size, and a
 *  sun within 3° of the one they were rendered for (not the previous evening's). */
export function shadowModeFor(sunY: number, held: HeldMaps | null): ShadowMode {
    const mode = shadowMode(sunY);
    if (mode !== 'hold') return mode;
    return held && held.sameLayers && held.sameSize && held.sunAngleRad < 0.05 ? 'hold' : 'off';
}
