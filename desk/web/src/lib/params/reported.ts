// Every parameter value the bridge reports — listing replies, subscribed updates, write replies —
// by name: the node's side of a write's confirmation (params/tracking), whatever the source.
import { readable, type Readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import type { ParamValue } from './row';

const isValue = (v: unknown): v is ParamValue => typeof v === 'number' || typeof v === 'boolean' || typeof v === 'string';

/** A reported value and its report's number (an unchanged value reported again gets a new one: a
 *  write back to the node's previous value is confirmed by that re-report). */
export interface Reported { value: ParamValue; seq: number }

let seq = 0;

export const reportedParams: Readable<ReadonlyMap<string, Reported>> = readable<ReadonlyMap<string, Reported>>(new Map(), (set) => {
    let current = new Map<string, Reported>();
    const off = rosConnection.on('parameterValues', (event) => {
        let next: Map<string, Reported> | null = null;
        for (const p of event.parameters as { name: string; value: unknown }[]) {
            if (!isValue(p.value)) continue;
            (next ??= new Map(current)).set(p.name, { value: p.value, seq: ++seq });
        }
        if (next) set((current = next));
    });
    const offConnection = rosConnection.subscribe((s) => {
        if (!s.connected && current.size > 0) set((current = new Map()));
    });
    return () => {
        off();
        offConnection();
    };
});
