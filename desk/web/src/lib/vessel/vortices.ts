// The lifting line's vortex system, `/fcs/vortices` (fcs_interfaces/VortexSegments, fcs-sandbox2 spec
// 2026-10-03-vortex-topic-design): per segment its end points (flat float32 xyz, base_link_fsd — the
// layer is parented to the body link of the scene, so no axis is handled here), its circulation Γ (m²/s, positive
// along start → end), its kind and panel. The simulator publishes per horseshoe on purpose; neighbouring
// horseshoes share their legs, joints and buffer rows exactly, so the net strength is their signed sum
// (reversed end points count −Γ): summed here unless raw. Colours: Γ on a blue → grey → red map,
// symmetric about 0 over a range that rises at once and falls back over about 2 s.

import { readable, writable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export const VORTICES_TOPIC = '/fcs/vortices';
export const VORTEX_KIND = { BOUND: 0, JOINT: 1, TRAILING_LEG: 2, BUFFER_TRAILING: 3, BUFFER_SHED: 4 } as const;
export const VORTEX_KINDS = 5;

export interface VortexMessage {
    starts_xyz: ArrayLike<number>;
    ends_xyz: ArrayLike<number>;
    gamma: ArrayLike<number>;
    kinds: ArrayLike<number>;
    panels?: ArrayLike<number>;
    leg_length?: number;
}

/** One kind's segments: `count` of them, 6 positions each (start xyz, end xyz), Γ each. */
export interface KindSegments { count: number; positions: Float32Array; gamma: Float32Array }

/** End points this close (m) are one point: neighbouring horseshoes' shared end points. */
export const SNAP_M = 1e-6;
const snap = (v: number) => Math.round(v / SNAP_M);

/** The message's segments by kind (index = kind), coincident segments of a kind summed unless raw. */
export function segmentsByKind(m: VortexMessage, { raw }: { raw: boolean }): KindSegments[] {
    const n = Math.min(Math.floor(m.starts_xyz.length / 3), Math.floor(m.ends_xyz.length / 3), m.gamma.length, m.kinds.length);
    const counts = new Array<number>(VORTEX_KINDS).fill(0);
    for (let i = 0; i < n; i++) if (m.kinds[i] < VORTEX_KINDS) counts[m.kinds[i]]++;
    const out = counts.map((c) => ({ count: 0, positions: new Float32Array(c * 6), gamma: new Float32Array(c) }));
    // Summing: one entry per (kind, unordered end point pair), oriented as first seen.
    const merged = raw ? null : new Map<string, number>();
    for (let i = 0; i < n; i++) {
        const kind = m.kinds[i];
        if (kind >= VORTEX_KINDS) continue;
        const k = out[kind];
        const g = m.gamma[i];
        if (merged) {
            const a = `${snap(m.starts_xyz[i * 3])},${snap(m.starts_xyz[i * 3 + 1])},${snap(m.starts_xyz[i * 3 + 2])}`;
            const b = `${snap(m.ends_xyz[i * 3])},${snap(m.ends_xyz[i * 3 + 1])},${snap(m.ends_xyz[i * 3 + 2])}`;
            const at = merged.get(`${kind}|${a}|${b}`);
            if (at !== undefined) { k.gamma[at] += g; continue; }
            const back = merged.get(`${kind}|${b}|${a}`);
            if (back !== undefined) { k.gamma[back] -= g; continue; }
            merged.set(`${kind}|${a}|${b}`, k.count);
        }
        for (let j = 0; j < 3; j++) {
            k.positions[k.count * 6 + j] = m.starts_xyz[i * 3 + j];
            k.positions[k.count * 6 + 3 + j] = m.ends_xyz[i * 3 + j];
        }
        k.gamma[k.count] = g;
        k.count++;
    }
    return out;
}

/** Below this fraction of the colour range a buffer memory segment is not drawn. */
export const QUIET_MEMORY = 1e-3;

/** Buffer mode: the memory rows (kinds 3–4) of neighbouring horseshoes cancel in steady flight (their
 *  signed sum ≈ 0) and, drawn, hid the frozen system. Drops, in place, the summed kind 3–4 segments with
 *  |Γ| under QUIET_MEMORY × range, so the memory shows only in transients and turns; kinds 0–2 are kept. */
export function dropQuietMemory(kinds: KindSegments[], range: number): KindSegments[] {
    const floor = QUIET_MEMORY * range;
    for (const kind of [VORTEX_KIND.BUFFER_TRAILING, VORTEX_KIND.BUFFER_SHED]) {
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

/** The latest message, while subscribed (the layer subscribes only while shown). */
export const vortexMessages = readable<VortexMessage | null>(null, (set) =>
    watchTopics((topic) => topic === VORTICES_TOPIC, (_topic, message: VortexMessage) => set(message)));

/** The layer's current colour range (m²/s) and whether it is fixed, for its legend; null before a frame. */
export const vortexLegend = writable<{ range: number; fixed: boolean } | null>(null);

