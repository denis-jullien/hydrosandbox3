// Frame-locked overlays, parented to the links of the vessel (the frames of `/fcs/scene`) so link-frame data needs no transform:
// `/fcs/forces/<wing>` (WrenchStamped about the wing link origin, in its frame) → an arrow on
// the line of action (p = F × M / |F|² + t·F), drawn at the surface (the point of that line nearest the
// link's visual), 1 m per 500 N (the Studio markers' scale), with a body: a 2.5 cm shaft and a 12 cm
// tip (three's ArrowHelper shaft is a line, 1 px in WebGPU);
// `/fcs/sensor/<rf>` (Range in its link, +x boresight) → a cone of the field of view out to the
// reading, or to max range when there is no echo.

import { readable } from 'svelte/store';
import { Box3, ConeGeometry, CylinderGeometry, Group, Matrix4, Mesh, MeshStandardMaterial, Quaternion, Vector3, type Object3D } from 'three';
import { watchTopics } from '$lib/ros/topics';

export const NEWTONS_PER_METRE = 500;

export function lineOfAction(F: Vector3, M: Vector3, out = new Vector3()): Vector3 | null {
    const f2 = F.lengthSq();
    if (f2 < 1e-12) return null;
    return out.crossVectors(F, M).divideScalar(f2);
}

/** The point of the wrench's line of action nearest `centre` (the surface): where its arrow is drawn. */
export function arrowAnchor(F: Vector3, M: Vector3, centre: Vector3, out = new Vector3()): Vector3 | null {
    const p0 = lineOfAction(F, M, out);
    if (!p0) return null;
    const d = _dir.copy(F).normalize();
    return p0.addScaledVector(d, _rel.subVectors(centre, p0).dot(d));
}
const _dir = new Vector3();
const _rel = new Vector3();

/** Below this a surface shows no arrow (a fixed-size tip would point anywhere at trim). */
export const MIN_ARROW_N = 5;
const SHAFT_RADIUS = 0.025;
const TIP_RADIUS = 0.06;
const TIP_LENGTH = 0.12;
/** One colour per surface (the first four the Godot viewer's), cycled beyond eight. */
export const ARROW_PALETTE = [0xffd24a, 0x5bd1ff, 0xff7a5b, 0xa3ff5b, 0xc77dff, 0xff5bb0, 0x5bffd1, 0xffa83b];

/** Each wing's arrow colour, the wings ranked by the frame order of the scene (stable whatever message
 *  arrives first). */
export function wingColours(wings: Iterable<string>, linkOrder: readonly string[]): Map<string, number> {
    const rank = (w: string) => { const i = linkOrder.indexOf(w); return i < 0 ? Infinity : i; };
    const sorted = [...wings].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
    return new Map(sorted.map((w, i) => [w, ARROW_PALETTE[i % ARROW_PALETTE.length]]));
}
const UP = new Vector3(0, 1, 0);

/** A force arrow along +y from its origin: a unit shaft (scaled to the length) and a fixed tip. Lit like
 *  the boat: a flat colour under the takram sky's exposure (≈ 3–12×) saturated to white. */
export function createForceArrow(colour = ARROW_PALETTE[0]): Group {
    const material = new MeshStandardMaterial({ color: colour, roughness: 0.5, metalness: 0 });
    const shaft = new Mesh(new CylinderGeometry(SHAFT_RADIUS, SHAFT_RADIUS, 1, 10).translate(0, 0.5, 0), material);
    shaft.name = 'shaft';
    const tip = new Mesh(new ConeGeometry(TIP_RADIUS, TIP_LENGTH, 16).translate(0, TIP_LENGTH / 2, 0), material);
    tip.name = 'tip';
    const arrow = new Group();
    arrow.add(shaft, tip);
    return arrow;
}

/** Places the arrow for a wrench (link frame) at the surface centre's point of its line; false: none
 *  (below MIN_ARROW_N). */
export function setForceArrow(arrow: Group, F: Vector3, M: Vector3, centre: Vector3): boolean {
    const n = F.length();
    if (n < MIN_ARROW_N || !arrowAnchor(F, M, centre, arrow.position)) return false;
    arrow.quaternion.copy(_q.setFromUnitVectors(UP, _dir.copy(F).divideScalar(n)));
    const length = n / NEWTONS_PER_METRE;
    arrow.getObjectByName('shaft')!.scale.y = length;
    arrow.getObjectByName('tip')!.position.y = length;
    return true;
}
const _q = new Quaternion();

export function setArrowColour(arrow: Group, colour: number): void {
    ((arrow.getObjectByName('shaft') as Mesh).material as MeshStandardMaterial).color.setHex(colour);
}

export function disposeForceArrow(arrow: Group): void {
    arrow.removeFromParent();
    arrow.traverse((o) => { if ((o as Mesh).isMesh) (o as Mesh).geometry.dispose(); });
    ((arrow.getObjectByName('shaft') as Mesh).material as MeshStandardMaterial).dispose();
}

/** The centre of a link's own vessel meshes (scene.ts marks them `userData.vesselPart`; not the
 *  overlays hung on the link), in the link's frame; null for a link with no mesh. The links of the
 *  scene are siblings, so no other link's meshes are below it. World matrices must be current. */
export function visualCentre(link: Object3D, out = new Vector3()): Vector3 | null {
    const box = new Box3();
    const toLink = new Matrix4().copy(link.matrixWorld).invert();
    link.traverse((o) => {
        const m = o as Mesh;
        if (!m.isMesh || !m.userData.vesselPart) return;
        if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
        box.union(m.geometry.boundingBox!.clone().applyMatrix4(_m.multiplyMatrices(toLink, m.matrixWorld)));
    });
    return box.isEmpty() ? null : box.getCenter(out);
}
const _m = new Matrix4();

export function coneShape(range: number, fieldOfView: number, maxRange: number) {
    const echo = Number.isFinite(range);
    const length = echo ? range : maxRange;
    return { length, radius: length * Math.tan(fieldOfView / 2), echo };
}

type Xyz = { x: number; y: number; z: number };

export const wrenches = readable(new Map<string, { force: Vector3; torque: Vector3 }>(), (set) => {
    const latest = new Map<string, { force: Vector3; torque: Vector3 }>();
    return watchTopics((topic) => topic.startsWith('/fcs/forces/'),
        (_topic, message: { header: { frame_id: string }; wrench: { force: Xyz; torque: Xyz } }) => {
            const { force: f, torque: m } = message.wrench;
            latest.set(message.header.frame_id, {
                force: new Vector3(f.x, f.y, f.z), torque: new Vector3(m.x, m.y, m.z),
            });
            set(new Map(latest));
        });
});

export const ranges = readable(
    new Map<string, { range: number; fieldOfView: number; minRange: number; maxRange: number }>(),
    (set) => {
        const latest = new Map<string, { range: number; fieldOfView: number; minRange: number; maxRange: number }>();
        return watchTopics((topic) => topic.startsWith('/fcs/sensor/'),
            (_topic, message: { header: { frame_id: string }; range: number; field_of_view: number; min_range: number; max_range: number }) => {
                latest.set(message.header.frame_id, {
                    range: message.range, fieldOfView: message.field_of_view,
                    minRange: message.min_range, maxRange: message.max_range,
                });
                set(new Map(latest));
            });
    },
);
