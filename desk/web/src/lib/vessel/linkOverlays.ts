// Frame-locked overlays, parented to the links of the vessel (the frames of `/fcs/scene`) so link-frame data needs no transform:
// `/fcs/forces/<wing>` (WrenchStamped about the wing link origin, in its frame) → an arrow on
// the line of action (p = F × M / |F|² + t·F), drawn at the surface (the point of that line nearest the
// link's visual), 1 m per 500 N (the Studio markers' scale), with a body: a 2.5 cm shaft and a 12 cm
// tip (three's ArrowHelper shaft is a line, 1 px in WebGPU);
// a range cone for each radar: `/fcs/sensors/<name>` (hs_interfaces/RadarSample: the distance), its
// place and boresight from `/fcs/scene` (SceneRadar, in the frame of the radar: the links have their
// origin at the body origin with the body axes), its half angle from `/fcs/plant/run` (the beam is in
// the run, not in the craft) → a cone from the radar point along the boresight out to the distance.

import { derived, readable, type Readable } from 'svelte/store';
import { Box3, ConeGeometry, CylinderGeometry, Group, Matrix4, Mesh, MeshStandardMaterial, Quaternion, Vector3, type Object3D } from 'three';
import { messageType, watchTopics } from '$lib/ros/topics';
import { SENSOR_PREFIX } from './vn300';
import { plantRun, type PlantRunMsg } from './plantRun';
import { vesselScene } from './scene';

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

/** The cone of a beam: out to the distance, its radius by the half angle; null with no distance (a
 *  sample with status INVALID has NaN: HS sends no largest range to draw a cone to). */
export function coneShape(distance: number, halfAngle: number): { length: number; radius: number } | null {
    if (!Number.isFinite(distance) || distance < 0) return null;
    return { length: distance, radius: distance * Math.tan(halfAngle) };
}

export const RADAR_TYPE = 'hs_interfaces/RadarSample';
/** The status codes of hydrosandbox.sensors Status (sensors/element.py:35-39). */
export const SENSOR_STATUS = ['MEASURED', 'COASTING', 'ACQUIRING', 'OK', 'INVALID'] as const;
/** A status of a value that the sensor measured now (MEASURED, OK): not a held or a searched one. */
export const measuredNow = (status: number): boolean => status === 0 || status === 3;

export interface RadarReading { distance: number; status: number; reason: string }
export interface SceneRadarMsg { name: string; frame: string; point: ArrayLike<number>; boresight: ArrayLike<number> }
export interface RadarBeam extends RadarReading {
    name: string;
    frame: string;
    point: Vector3;
    boresight: Vector3;
    halfAngle: number;
}

const warned = new Set<string>();
/** One warning per radar name: a radar of the scene that the run does not name (another run file
 *  than the craft of the scene) gets no cone. */
function warnOnce(name: string): void {
    if (warned.has(name)) return;
    warned.add(name);
    console.warn(`[radars] ${name} of /fcs/scene is not in the radar_names of /fcs/plant/run: no range cone`);
}

/** A beam for each radar of the scene that the run gives a half angle (PlantRun.radar_names), in the
 *  order of the scene; the reading NaN until its first sample. */
export function radarBeams(radars: readonly SceneRadarMsg[], run: Pick<PlantRunMsg, 'radar_names' | 'radar_half_angle_rad'> | null,
                           samples: ReadonlyMap<string, RadarReading>): RadarBeam[] {
    if (!run) return [];
    const out: RadarBeam[] = [];
    for (const r of radars) {
        const i = run.radar_names.indexOf(r.name);
        if (i < 0 || i >= run.radar_half_angle_rad.length) {
            warnOnce(r.name);
            continue;
        }
        const reading = samples.get(r.name) ?? { distance: Number.NaN, status: 4, reason: '' };
        out.push({
            name: r.name, frame: r.frame, ...reading,
            point: new Vector3().fromArray(Array.from(r.point)),
            boresight: new Vector3().fromArray(Array.from(r.boresight)).normalize(),
            halfAngle: run.radar_half_angle_rad[i],
        });
    }
    return out;
}

const _x = new Vector3(1, 0, 0);
/** A unit cone along +x from its apex (radius 1 at x = 1) set to a beam: apex at the radar point,
 *  +x to the boresight, scaled to the shape, in the frame of the radar. */
export function placeCone(cone: Object3D, beam: Pick<RadarBeam, 'point' | 'boresight'>, shape: { length: number; radius: number }): void {
    cone.position.copy(beam.point);
    cone.quaternion.setFromUnitVectors(_x, beam.boresight);
    cone.scale.set(shape.length, shape.radius, shape.radius);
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

/** The latest sample of each radar by its name (the topic `/fcs/sensors/<name>` of type RadarSample). */
export const radarReadings: Readable<Map<string, RadarReading>> = readable(new Map<string, RadarReading>(), (set) => {
    const latest = new Map<string, RadarReading>();
    return watchTopics((topic, channel) => topic.startsWith(SENSOR_PREFIX) && messageType(channel) === RADAR_TYPE,
        (topic, m: { distance_m: number; status: number; reason: string }) => {
            latest.set(topic.slice(SENSOR_PREFIX.length), { distance: m.distance_m, status: m.status, reason: m.reason });
            set(new Map(latest));
        });
});

/** The beam of each radar: the scene, the run and the readings. */
export const radars: Readable<RadarBeam[]> = derived([vesselScene, plantRun, radarReadings],
    ([$scene, $run, $readings]) => radarBeams($scene.vessel?.scene.radars ?? [], $run, $readings));
