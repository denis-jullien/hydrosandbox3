// The vortex rings of the craft and of its wake, `/fcs/view/flow` (hs_interfaces/ViewFlow), on the
// lattice of `/fcs/scene`, body FSD. A ring has one circulation Γ (m²/s); the strength of a line
// between two rings is the difference of their Γ: that net strength is drawn. Colours: Γ on a blue →
// grey → red map, symmetric about 0 over a range that rises at once and falls back over about 2 s. The
// paint of key G (overlay.ts) also reads the Γ of the rings.

import { readable, writable, type Readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';
import type { SceneLatticeMsg } from './scene';

type Numbers = ArrayLike<number>;

export const FLOW_TOPIC = '/fcs/view/flow';
/** The lines of the lattice; the lines of the wake along the flow, and across it. */
export const VORTEX_KIND = { LATTICE: 0, TRAILING: 1, SHED: 2 } as const;
export const VORTEX_KINDS = 3;

export interface ViewFlowMsg {
    stamp: { sec: number; nanosec: number }; epoch: number;
    /** R, and 12 R: the four corners of each ring, m, at the angles of the step. */
    ring_gamma: Numbers; ring_corners: Numbers;
    /** K S, the newest row first. */
    wake_gamma: Numbers;
    /** (K + 1) (S + P) 3, m: a part has one node more than it has strips. */
    wake_nodes: Numbers;
}

/** One kind's segments: `count` of them, 6 positions each (start xyz, end xyz), Γ each. */
export interface KindSegments { count: number; positions: Float32Array; gamma: Float32Array }

export type FlowLattice = Pick<SceneLatticeMsg, 'ring_strip' | 'ring_part' | 'part_names'>;

/** The strips of each part, and the last ring of each strip (at the trailing edge). */
function stripsOf(lattice: FlowLattice): { perPart: number[]; aft: number[] } {
    const aft: number[] = [];
    for (let r = 0; r < lattice.ring_strip.length; r++) aft[lattice.ring_strip[r]] = r;
    const perPart = lattice.part_names.map(() => 0);
    for (const r of aft) perPart[lattice.ring_part[r]]++;
    return { perPart, aft };
}

/** True when the plant has no rings to give: at low speed its wake is straight. */
export const noFlow = (m: ViewFlowMsg): boolean => m.ring_gamma.length === 0;

/** End points this close (m) are one point: the corners that two rings have in common. */
export const SNAP_M = 1e-5;

const segments = (n: number): KindSegments => ({ count: 0, positions: new Float32Array(6 * n), gamma: new Float32Array(n) });
function put(k: KindSegments, from: Numbers, a: number, to: Numbers, b: number, gamma: number): void {
    const at = 6 * k.count;
    for (let j = 0; j < 3; j++) {
        k.positions[at + j] = from[3 * a + j];
        k.positions[at + 3 + j] = to[3 * b + j];
    }
    k.gamma[k.count++] = gamma;
}

/** The lines with their net strength, by kind; null when the message does not fit the lattice (a scene of
 *  another craft). No line for a message with no rings (`noFlow`).
 *
 *  The wake starts at the trailing edge, but at a junction of two parts one node of it starts further aft,
 *  and the plant closes the space with rings of the strength of the trailing edge. So a line goes from
 *  each node of the trailing edge to its node of the wake, the trailing edge itself has no net strength,
 *  and the first line across the flow has the change of the last step. */
export function flowSegments(lattice: FlowLattice, m: ViewFlowMsg): KindSegments[] | null {
    if (noFlow(m)) return [segments(0), segments(0), segments(0)];
    const { perPart, aft } = stripsOf(lattice);
    const rings = lattice.ring_strip.length, strips = aft.length, columns = strips + perPart.length;
    const rows = m.wake_gamma.length / strips;
    if (m.ring_gamma.length !== rings || m.ring_corners.length !== 12 * rings || !Number.isInteger(rows)
        || m.wake_nodes.length !== (rows ? 3 * (rows + 1) * columns : 0)) return null;

    const bound = segments(4 * rings);
    const known = new Map<string, number>();
    const point = (c: number) => [0, 1, 2].map((j) => Math.round(m.ring_corners[3 * c + j] / SNAP_M)).join();
    for (let r = 0; r < rings; r++) {
        const points = [0, 1, 2, 3].map((i) => point(4 * r + i));
        for (let i = 0; i < 4; i++) {
            const next = (i + 1) % 4;
            const closed = rows > 0 && i === 2 && aft[lattice.ring_strip[r]] === r;
            const gamma = closed ? 0 : m.ring_gamma[r];
            // a ring beside this one goes along the line the other way
            const at = known.get(`${points[next]}|${points[i]}`);
            if (at !== undefined) { bound.gamma[at] -= gamma; continue; }
            known.set(`${points[i]}|${points[next]}`, bound.count);
            put(bound, m.ring_corners, 4 * r + i, m.ring_corners, 4 * r + next, gamma);
        }
    }

    const trailing = segments(rows ? (rows + 1) * columns : 0), shed = segments(rows ? (rows + 1) * strips : 0);
    /** Γ of strip `s` in row `k` of the wake; row -1 is the trailing edge, and there is none after the last. */
    const row = (k: number, s: number) => k < 0 ? m.ring_gamma[aft[s]] : k < rows ? m.wake_gamma[k * strips + s] : 0;
    for (let k = 0; k <= rows && rows; k++) {
        let first = 0, node = k * columns;
        for (const n of perPart) {
            for (let i = 0; i <= n; i++, node++) {
                const s = first + i;
                // to this node from the one before it: the strip on the left goes aft there, the other one back
                const gamma = (i > 0 ? row(k - 1, s - 1) : 0) - (i < n ? row(k - 1, s) : 0);
                if (k > 0) put(trailing, m.wake_nodes, node - columns, m.wake_nodes, node, gamma);
                else put(trailing, m.ring_corners, i < n ? 4 * aft[s] + 3 : 4 * aft[s - 1] + 2, m.wake_nodes, node, gamma);
                if (i < n) put(shed, m.wake_nodes, node, m.wake_nodes, node + 1, row(k, s) - row(k - 1, s));
            }
            first += n;
        }
    }
    return [bound, trailing, shed];
}

/** Below this fraction of the colour range a line of the wake is not drawn. */
export const QUIET = 1e-3;

/** Drops, in place, the lines of the wake with |Γ| under QUIET × range: in steady flight the lines across
 *  the flow have none. The lines of the lattice stay. */
export function dropQuiet(kinds: KindSegments[], range: number): KindSegments[] {
    const floor = QUIET * range;
    for (const kind of [VORTEX_KIND.TRAILING, VORTEX_KIND.SHED]) {
        const k = kinds[kind];
        let kept = 0;
        for (let i = 0; i < k.count; i++) {
            if (!(Math.abs(k.gamma[i]) >= floor)) continue;
            if (kept !== i) {
                k.gamma[kept] = k.gamma[i];
                k.positions.copyWithin(kept * 6, i * 6, i * 6 + 6);
            }
            kept++;
        }
        k.count = kept;
    }
    return kinds;
}

/** The largest |Γ| over every kind. */
export function frameMaxGamma(kinds: readonly KindSegments[]): number {
    let max = 0;
    for (const k of kinds) for (let i = 0; i < k.count; i++) max = Math.max(max, Math.abs(k.gamma[i]));
    return max;
}

/** The smallest colour range (m²/s): an unloaded frame is grey, not divided by zero. */
export const MIN_RANGE = 1e-6;
const FALL_TAU_S = 0.7;                         // ≈ 95 % of a fall in 2 s

/** The colour range after a frame: up to a larger max at once, down towards a smaller one over ~2 s. */
export function nextRange(previous: number, frameMax: number, dt: number): number {
    const target = Math.max(frameMax, MIN_RANGE);
    if (!(previous > target)) return target;
    return previous + (target - previous) * (1 - Math.exp(-Math.max(0, dt) / FALL_TAU_S));
}

// Linear RGB, before the exposure (the layer divides by it): zero a mid grey that stays visible on
// sky and water, the ends a saturated blue and red.
export const GREY: [number, number, number] = [0.3, 0.3, 0.3];
const RED: [number, number, number] = [0.9, 0.1, 0.06];
const BLUE: [number, number, number] = [0.08, 0.28, 1.0];

/** Γ's colour on the diverging map over ±range (clamped; non-finite: grey). */
export function divergingColour(gamma: number, range: number): [number, number, number] {
    const t = Number.isFinite(gamma) && range > 0 ? Math.max(-1, Math.min(1, gamma / range)) : 0;
    const end = t >= 0 ? RED : BLUE, a = Math.abs(t);
    return [GREY[0] + (end[0] - GREY[0]) * a, GREY[1] + (end[1] - GREY[1]) * a, GREY[2] + (end[2] - GREY[2]) * a];
}

/** Each segment's colour at both its ends (6 values per segment) into `out`. */
export function fillColours(gamma: Float32Array, count: number, range: number, out: Float32Array): void {
    for (let i = 0; i < count; i++) {
        const c = divergingColour(gamma[i], range);
        out.set(c, i * 6);
        out.set(c, i * 6 + 3);
    }
}

/** The last message, while something reads it: the plant copies its wake only then. */
export const viewFlow: Readable<ViewFlowMsg | null> = readable<ViewFlowMsg | null>(null, (set) => {
    const stop = watchTopics((topic) => topic === FLOW_TOPIC, (_topic, message: ViewFlowMsg) => set(message));
    return () => { stop(); set(null); };
});

/** The layer's current colour range (m²/s) and whether it is fixed, for its legend; null before a frame;
 *  'none' while the plant has no rings to give. */
export const vortexLegend = writable<{ range: number; fixed: boolean } | 'none' | null>(null);
export const NO_FLOW_TEXT = 'No rings at low speed: the plant has a straight wake';
