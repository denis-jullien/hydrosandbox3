// Frame-locked overlays, parented to the links of the vessel (the frames of `/fcs/scene`) so link-frame data needs no transform:
// the load of each part (viewLoads.ts: force and moment about the link origin, in its axes) → an arrow on
// the line of action (p = F × M / |F|² + t·F), drawn at the point of that line nearest the mean quarter
// chord of the part. Its scale and its body follow the size of the craft (arrowScale); the body is a
// shaft with a tip (three's ArrowHelper shaft is a line, 1 px in WebGPU);
// a range cone for each radar: `/fcs/sensors/<name>` (hs_interfaces/RadarSample: the distance), its
// place and boresight from `/fcs/scene` (SceneRadar, in the frame of the radar: the links have their
// origin at the body origin with the body axes), its half angle from `/fcs/plant/run` (the beam is in
// the run, not in the craft) → a cone from the radar point along the boresight out to the distance.

import { derived, readable, type Readable } from 'svelte/store';
import { Box3, ConeGeometry, CylinderGeometry, Group, Mesh, MeshStandardMaterial, Quaternion, Vector3, type Object3D } from 'three';
import { messageType, watchTopics } from '$lib/ros/topics';
import { SENSOR_PREFIX } from './vn300';
import { plantRun, type PlantRunMsg } from './plantRun';
import { vesselScene } from './scene';

/** The arrows of fcs-webgui were made for the SiFly: 1 m for 500 N, a 2.5 cm shaft, a 12 cm tip and no
 *  arrow below 5 N, on a lattice of 0.8 m. A weight goes as the cube of the size, so 1 m of arrow is for a
 *  force that goes as its square: the arrows of each craft then have about the same length against it. */
const REFERENCE = { extent: 0.8, newtonsPerMetre: 500, minNewtons: 5 };
export interface ArrowScale { newtonsPerMetre: number; minNewtons: number; size: number }
/** The scale for the lattice points of a craft (3 S, m): `size` against the SiFly, the force of 1 m
 *  with one digit. */
export function arrowScale(points: ArrayLike<number>): ArrowScale {
    const box = new Box3().setFromArray(points);
    const size = points.length ? Math.max(...box.getSize(_rel).toArray()) / REFERENCE.extent : 1;
    const newtonsPerMetre = Number((REFERENCE.newtonsPerMetre * size * size).toPrecision(1));
    return { newtonsPerMetre, minNewtons: newtonsPerMetre * REFERENCE.minNewtons / REFERENCE.newtonsPerMetre, size };
}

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

const SHAFT_RADIUS = 0.025;
const TIP_RADIUS = 0.06;
const TIP_LENGTH = 0.12;
/** One colour per part, in the order of the lattice (the first four the Godot viewer's), cycled beyond eight. */
export const ARROW_PALETTE = [0xffd24a, 0x5bd1ff, 0xff7a5b, 0xa3ff5b, 0xc77dff, 0xff5bb0, 0x5bffd1, 0xffa83b];

const UP = new Vector3(0, 1, 0);

/** A force arrow along +y from its origin: a unit shaft (scaled to the length) and a tip. Lit like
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
 *  (below `minNewtons`: a tip with no shaft would point anywhere at trim). */
export function setForceArrow(arrow: Group, F: Vector3, M: Vector3, centre: Vector3, scale: ArrowScale): boolean {
    const n = F.length();
    if (n < scale.minNewtons || !arrowAnchor(F, M, centre, arrow.position)) return false;
    arrow.quaternion.copy(_q.setFromUnitVectors(UP, _dir.copy(F).divideScalar(n)));
    arrow.scale.setScalar(scale.size);
    const length = n / scale.newtonsPerMetre / scale.size;
    arrow.getObjectByName('shaft')!.scale.y = length;
    arrow.getObjectByName('tip')!.position.y = length;
    return true;
}
const _q = new Quaternion();

export function disposeForceArrow(arrow: Group): void {
    arrow.removeFromParent();
    arrow.traverse((o) => { if ((o as Mesh).isMesh) (o as Mesh).geometry.dispose(); });
    ((arrow.getObjectByName('shaft') as Mesh).material as MeshStandardMaterial).dispose();
}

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

/** The latest sample of each radar by its name (the topic `/fcs/sensors/<name>` of type RadarSample). */
export const radarReadings: Readable<Map<string, RadarReading>> = readable(new Map<string, RadarReading>(), (set) => {
    const latest = new Map<string, RadarReading>();
    return watchTopics((topic, channel) => topic.startsWith(SENSOR_PREFIX) && messageType(channel) === RADAR_TYPE,
        (topic, m: { distance_m: number; status: number; reason: string }) => {
            latest.set(topic.slice(SENSOR_PREFIX.length), { distance: m.distance_m, status: m.status, reason: m.reason });
            set(new Map(latest));
        });
});

/** The arrow scale of the craft of the scene. */
export const vesselArrowScale: Readable<ArrowScale | null> = derived(vesselScene,
    ($scene) => ($scene.vessel ? arrowScale($scene.vessel.scene.lattice.strip_points) : null));

/** The beam of each radar: the scene, the run and the readings. */
export const radars: Readable<RadarBeam[]> = derived([vesselScene, plantRun, radarReadings],
    ([$scene, $run, $readings]) => radarBeams($scene.vessel?.scene.radars ?? [], $run, $readings));
