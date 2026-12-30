// The load of each joint, flap and moving panel about its axis (`/fcs/view/hinges`,
// hs_interfaces/HingeLoads), by its name in /joint_states, for the Actuators pane. The plant sends it
// only while something reads it: the pane, or a plot.
import { readable, type Readable } from 'svelte/store';
import { watchTopics } from '$lib/ros/topics';

export const HINGES_TOPIC = '/fcs/view/hinges';

export interface HingeLoadsMsg {
    epoch: number; names: string[];
    /** N m, positive toward a positive angle; NaN with no value (a moving panel). */
    load_nm: ArrayLike<number>;
    /** N m, the check value of the lattice; NaN for a joint. */
    lattice_nm: ArrayLike<number>;
}

export interface HingeLoad {
    /** The load, or the lattice value when the plant has no other. */
    load: number;
    /** True when `load` is the lattice value. */
    latticeOnly: boolean;
    /** NaN for a joint. */
    lattice: number;
    /** The load with the largest size since the start of the reading (or the reset of the plant). */
    peak: number;
}

/** The loads of a message, with the peaks of `before` (the loads of the message before it, of the same epoch). */
export function hingeLoadsOf(m: HingeLoadsMsg, before: ReadonlyMap<string, HingeLoad>): Map<string, HingeLoad> {
    return new Map(m.names.map((name, i) => {
        const latticeOnly = !Number.isFinite(m.load_nm[i]);
        const load = latticeOnly ? m.lattice_nm[i] : m.load_nm[i];
        const peak = before.get(name)?.peak ?? Number.NaN;
        return [name, { load, latticeOnly, lattice: m.lattice_nm[i],
            peak: Number.isFinite(peak) && !(Math.abs(load) > Math.abs(peak)) ? peak : load }];
    }));
}

/** The last loads, by name; empty with no message. */
export const hingeLoads: Readable<ReadonlyMap<string, HingeLoad>> = readable<ReadonlyMap<string, HingeLoad>>(new Map(), (set) => {
    let loads: ReadonlyMap<string, HingeLoad> = new Map();
    let epoch: number | null = null;
    const stop = watchTopics((t) => t === HINGES_TOPIC, (_t, m: HingeLoadsMsg) => {
        loads = hingeLoadsOf(m, m.epoch === epoch ? loads : new Map());
        epoch = m.epoch;
        set(loads);
    });
    return () => { stop(); set(new Map()); };
});
