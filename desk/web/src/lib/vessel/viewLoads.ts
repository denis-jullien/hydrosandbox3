// The loads of the plant (`/fcs/view/loads`, hs_interfaces/ViewLoads) on the lattice of `/fcs/scene`.
// The force arrows (linkOverlays.ts), the paint of key G (overlay.ts), the elevator loads
// (stores/stripLoadsTracker.ts) and the wake (effects/wake) read them. The solver computes each load; this file only gives it its part and
// its strip. A load is in the axes of the frame of its part: the axes of the link of the scene
// (scene.ts), whose origin is the body origin at zero angles.
import { derived, readable, type Readable } from 'svelte/store';
import { Vector3 } from 'three';
import { watchTopics } from '$lib/ros/topics';
import type { Mat, StructuralSample, Vec, WireStrip } from '$lib/sim/stripLoads';
import { vesselScene, type SceneLatticeMsg } from './scene';

type Numbers = ArrayLike<number>;

export const LOADS_TOPIC = '/fcs/view/loads';

export interface ViewLoadsMsg {
    stamp: { sec: number; nanosec: number }; epoch: number;
    /** 3 S, N, body FSD: the lattice force of each strip. */
    strip_force_n: Numbers;
    /** 12 P: the rotation (row by row) and the origin (m) of the frame of each part. */
    part_pose: Numbers;
    /** 6 P: the force and the moment about the origin of the frame. */
    part_wrench: Numbers;
    /** 6 S: the force and the moment about the quarter chord of the strip. */
    strip_wrench: Numbers;
    /** S: the lift coefficient of each strip; empty for a craft with no section tables. */
    strip_cl: Numbers;
    hull_lift_n: Numbers; hull_point_m: Numbers; hull_width_m: Numbers;
}

export type LoadsLattice = Pick<SceneLatticeMsg, 'ring_strip' | 'ring_part' | 'part_names' | 'part_frames' | 'strip_points' | 'strip_ends'>;
type StripGeometry = Omit<WireStrip, 'force_N' | 'moment_at_reference_Nm'>;
interface PartGeometry {
    name: string; frame: string;
    /** The mean of the quarter chords of its strips, in its link. */
    centre: Vector3;
    /** The first quarter chord station: the default origin of the wing frame, in its link. */
    datum: Vec;
}
export interface LoadsGeometry { parts: PartGeometry[]; strips: StripGeometry[] }

const triple = (v: Numbers, at: number): Vec => [v[at], v[at + 1], v[at + 2]];
const minus = (a: Vec, b: Vec): Vec => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];

const known = new WeakMap<LoadsLattice, LoadsGeometry>();
/** The parts and the strips of a lattice, at zero angles (made one time for each lattice). The points
 *  of a strip are from the datum of its part. */
export function loadsGeometry(lattice: LoadsLattice): LoadsGeometry {
    let made = known.get(lattice);
    if (made) return made;
    const count = lattice.strip_points.length / 3;
    const part = new Int32Array(count);
    for (let r = 0; r < lattice.ring_strip.length; r++) part[lattice.ring_strip[r]] = lattice.ring_part[r];
    const parts = lattice.part_names.map((name, p): PartGeometry => {
        const centre = new Vector3();
        let first = -1, n = 0;
        for (let s = 0; s < count; s++) {
            if (part[s] !== p) continue;
            if (first < 0) first = s;
            centre.add(new Vector3(...triple(lattice.strip_points, 3 * s)));
            n++;
        }
        return { name, frame: lattice.part_frames[p], centre: centre.divideScalar(Math.max(1, n)),
            datum: first < 0 ? [0, 0, 0] : triple(lattice.strip_ends, 6 * first) };
    });
    const along = parts.map(() => ({ index: 0, s: 0 }));
    const strips = Array.from(part, (p, s): StripGeometry => {
        const { name, datum } = parts[p], at = along[p];
        const a = minus(triple(lattice.strip_ends, 6 * s), datum), b = minus(triple(lattice.strip_ends, 6 * s + 3), datum);
        const start = at.s;
        at.s += Math.hypot(...minus(b, a));
        return { panel_index: s, strip_index: at.index++, wing_link: name, s_start_m: start, s_end_m: at.s,
            a_m: a, b_m: b, reference_m: minus(triple(lattice.strip_points, 3 * s), datum), valid: true };
    });
    made = { parts, strips };
    known.set(lattice, made);
    return made;
}

/** True when the message has a load for each part and strip of the lattice (step 0 has none; a scene
 *  of another craft has other counts). */
const fits = (lattice: LoadsLattice, m: ViewLoadsMsg): boolean =>
    m.part_wrench.length === 6 * lattice.part_names.length && m.part_pose.length === 12 * lattice.part_names.length
    && m.strip_wrench.length === 2 * lattice.strip_points.length;

export interface PartLoad { part: string; frame: string; centre: Vector3; force: Vector3; torque: Vector3 }

/** The load of each part in its link; none when the message does not fit the lattice. */
export function partLoads(lattice: LoadsLattice, m: ViewLoadsMsg): PartLoad[] {
    if (!fits(lattice, m)) return [];
    return loadsGeometry(lattice).parts.map(({ name, frame, centre }, p) => ({ part: name, frame, centre,
        force: new Vector3(...triple(m.part_wrench, 6 * p)), torque: new Vector3(...triple(m.part_wrench, 6 * p + 3)) }));
}

/** The load of each strip with its geometry, for the recorder; null when the message does not fit. */
export function structuralSample(lattice: LoadsLattice, m: ViewLoadsMsg): StructuralSample | null {
    if (!fits(lattice, m)) return null;
    const { parts, strips } = loadsGeometry(lattice);
    return {
        epoch: String(m.epoch), time_s: m.stamp.sec + m.stamp.nanosec * 1e-9,
        frames: parts.map(({ name, datum }, p) => {
            const r: Mat = [triple(m.part_pose, 12 * p), triple(m.part_pose, 12 * p + 3), triple(m.part_pose, 12 * p + 6)];
            const o = triple(m.part_pose, 12 * p + 9);
            return { wing_link: name, frame_id: `${name}/quarter_chord_datum`, datum_link_m: datum, rotation_to_body: r,
                origin_body_m: r.map((row, i) => row[0] * datum[0] + row[1] * datum[1] + row[2] * datum[2] + o[i]) as Vec };
        }),
        strips: strips.map((strip, s) => ({ ...strip, force_N: triple(m.strip_wrench, 6 * s),
            moment_at_reference_Nm: triple(m.strip_wrench, 6 * s + 3) })),
    };
}

/** The last message of the plant. */
export const viewLoads: Readable<ViewLoadsMsg | null> = readable<ViewLoadsMsg | null>(null, (set) => {
    const stop = watchTopics((t) => t === LOADS_TOPIC, (_t, m: ViewLoadsMsg) => set(m));
    return () => { stop(); set(null); };
});

/** The load of each part of the craft of the scene. */
export const vesselLoads: Readable<PartLoad[]> = derived([vesselScene, viewLoads],
    ([$scene, $loads]) => ($scene.vessel && $loads ? partLoads($scene.vessel.scene.lattice, $loads) : []));
