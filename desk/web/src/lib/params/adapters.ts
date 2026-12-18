// Each parameter source as rows (params/row) and a setter: the ROS nodes (vessel/nodeParams:
// controllers, waves).
import { derived, type Readable } from 'svelte/store';
import { paramGroups, type NodeParam } from '$lib/vessel/nodeParams';
import { parseUnit, type ParamRow } from './row';
import { displayUnit } from './units';
import type { ParamSource } from './source';

/** Node rows in display units: the node's unit (else a trailing `[unit]` in the key), radians as
 *  degrees with the value, range and step scaled (units.ts). */
export function nodeRows(params: NodeParam[]): ParamRow[] {
    return paramGroups(params).flatMap((g) => g.rows.map((r) => {
        const parsed = parseUnit(r.label);
        const { unit, scale } = displayUnit(r.unit || parsed.unit);
        const show = (v: number | undefined) => (v === undefined ? undefined : v / scale);
        return {
            name: r.name, label: parsed.label, unit, group: g.namespace, kind: r.kind,
            value: typeof r.value === 'number' ? r.value / scale : r.value,
            min: show(r.min), max: show(r.max), step: show(r.step), readOnly: r.readOnly, description: r.description,
            ...(r.options ? { options: r.options } : {}),
        };
    }));
}

/** A node as a parameter source: rows in display units, a write converted back to the node's (SI). */
export function nodeSource(id: string, title: string, node: { params: Readable<NodeParam[]>; set(name: string, value: number | boolean | string): void }): ParamSource {
    let scales = new Map<string, number>();
    const rows = derived(node.params, (params) => {
        scales = new Map(params.map((p) => [p.name, displayUnit(p.unit || parseUnit(p.key).unit).scale]));
        return nodeRows(params);
    });
    return { id, title, rows, set: (name, value) => node.set(name, typeof value === 'number' ? value * (scales.get(name) ?? 1) : value) };
}
