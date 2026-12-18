// The sun's shadow camera fitted to the vessel (spec 2026-09-27-scene-polish-design.md): an
// orthographic box just around the vessel's bounding sphere (every receiver in the boat's shadow lies
// on a light ray through the boat, so the box's cross-section needs to hold the boat only), its centre
// snapped to the shadow map's texel grid in the light's plane (the edges do not crawl as the boat
// moves), the normal bias in texels.
import { Box3, Matrix4, Sphere, Vector3, type Mesh, type Object3D } from 'three';

export const SHADOW_MARGIN = 1.15;
/** Normal bias in texels: 8 (≈ 2.7 cm at High's fitted box); 1.5 stippled the inner hulls at noon. */
export const NORMAL_BIAS_TEXELS = 8;
/** …capped (m): on Low's 1024 map 8 texels are 11 cm and the shadows detach at contacts; 5 cm is the
 *  old fixed value. */
export const NORMAL_BIAS_MAX = 0.05;

const _up = new Vector3();
/** The light camera's right / up axes as three's lookAt builds them (z = the sun direction). */
export function lightBasis(sunDir: Vector3): { right: Vector3; up: Vector3 } {
    const z = sunDir.clone().normalize();
    _up.set(0, 1, 0);
    let right = new Vector3().crossVectors(_up, z);
    if (right.lengthSq() < 1e-12) {                  // the sun overhead: three nudges z the same way
        z.z += 0.0001;
        z.normalize();
        right = new Vector3().crossVectors(_up, z);
    }
    right.normalize();
    return { right, up: new Vector3().crossVectors(z, right) };
}

export interface ShadowFit { half: number; target: Vector3; normalBias: number }

export function fitShadow(center: Vector3, radius: number, sunDir: Vector3, mapSize: number): ShadowFit {
    const half = radius * SHADOW_MARGIN, texel = (2 * half) / mapSize;
    const { right, up } = lightBasis(sunDir);
    const a = center.dot(right), b = center.dot(up);
    const target = center.clone()
        .addScaledVector(right, Math.round(a / texel) * texel - a)
        .addScaledVector(up, Math.round(b / texel) * texel - b);
    return { half, target, normalBias: Math.min(NORMAL_BIAS_TEXELS * texel, NORMAL_BIAS_MAX) };
}

const _box = new Box3(), _m = new Matrix4(), _inv = new Matrix4();
/** The bounding sphere of the group's shadow-casting meshes, in the group's frame (null: none). */
export function vesselLocalSphere(group: Object3D): Sphere | null {
    const box = new Box3();
    group.updateMatrixWorld(true);
    _inv.copy(group.matrixWorld).invert();
    group.traverse((o) => {
        const mesh = o as Mesh;
        if (!mesh.isMesh || !mesh.castShadow) return;
        const g = mesh.geometry;
        if (!g.boundingBox) g.computeBoundingBox();
        _box.copy(g.boundingBox!).applyMatrix4(_m.multiplyMatrices(_inv, mesh.matrixWorld));
        box.union(_box);
    });
    return box.isEmpty() ? null : box.getBoundingSphere(new Sphere());
}

/** The shadow-casting meshes' count and first mesh (a new vessel description — a new robot inside
 *  the same vessel group, even with the same mesh count — changes the first mesh: recompute). */
export function castingMeshes(group: Object3D): { count: number; first: Object3D | null } {
    let count = 0, first: Object3D | null = null;
    group.traverse((o) => {
        if ((o as Mesh).isMesh && (o as Mesh).castShadow) { count++; first ??= o; }
    });
    return { count, first };
}

/** Each frame after the fit: the sun's shadow map drawn by the frame's first render (the water's
 *  refraction prepass), then reused — with three's auto update every render call with another camera
 *  (the water's mirror) drew it again. */
export function shadowOnceAFrame(shadow: { autoUpdate: boolean; needsUpdate: boolean }): void {
    shadow.autoUpdate = false;
    shadow.needsUpdate = true;
}

type ShadowLight = { shadow: { camera: { left: number; right: number; top: number; bottom: number; updateProjectionMatrix(): void }; mapSize: { width: number }; normalBias: number } };

/** Per frame for a sky's sun: the shadow box around the vessel (its sphere recomputed when the
 *  vessel's meshes change), the light's target snapped to the texel grid. False: no vessel yet
 *  (the caller keeps its default box). */
export function createShadowFitter() {
    let sphere: Sphere | null = null, count = -1, first: Object3D | null = null, of: Object3D | null = null, frames = 0;
    const center = new Vector3();
    return {
        update(light: ShadowLight, lightTarget: Object3D, vessel: Object3D | undefined, sunDir: Vector3): boolean {
            if (!vessel) return false;
            if (vessel !== of || frames++ % 60 === 0) {
                const m = castingMeshes(vessel);
                if (vessel !== of || m.count !== count || m.first !== first) {
                    of = vessel; count = m.count; first = m.first; sphere = vesselLocalSphere(vessel);
                }
            }
            if (!sphere) return false;
            center.copy(sphere.center).applyMatrix4(vessel.matrixWorld);
            const fit = fitShadow(center, sphere.radius, sunDir, light.shadow.mapSize.width);
            lightTarget.position.copy(fit.target);
            const cam = light.shadow.camera;
            if (Math.abs(cam.right - fit.half) > 1e-6) {
                cam.left = -fit.half; cam.right = fit.half; cam.top = fit.half; cam.bottom = -fit.half;
                cam.updateProjectionMatrix();
            }
            light.shadow.normalBias = fit.normalBias;
            return true;
        },
    };
}
