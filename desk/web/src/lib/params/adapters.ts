// Each parameter source as rows (params/row) and a setter: the ROS nodes (vessel/nodeParams:
// controllers, waves), the simulator (stores/sim-params) and the CANopen objects (stores/telemetry).
import { derived, type Readable } from 'svelte/store';
import { paramGroups, type NodeParam } from '$lib/vessel/nodeParams';
import type { SimParamsState } from '$lib/stores/sim-params';
import type { Configuration, ParameterValues } from '$lib/types';
import { parseUnit, type ParamKind, type ParamRow } from './row';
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

export function simRows(state: SimParamsState): ParamRow[] {
    return state.descriptors.filter((d) => d.name in state.values).map((d) => ({
        name: d.name, label: d.label || d.name, unit: d.unit ?? '', group: d.group ?? '',
        kind: d.kind === 'bool' ? 'bool' : 'float', value: state.values[d.name],
        min: d.min, max: d.max, step: d.step, readOnly: false, description: d.name,
    }));
}

export function simSource(sim: Readable<SimParamsState> & { setValue(name: string, value: number | boolean): void }): ParamSource {
    return {
        id: 'sim', title: 'Simulator', rows: derived(sim, simRows),
        set: (name, value) => { if (typeof value !== 'string') sim.setValue(name, value); },
    };
}

const CANOPEN_KIND: Record<string, ParamKind> = { BOOLEAN: 'bool', UNSIGNED8: 'int', UNSIGNED16: 'int', REAL32: 'float' };
const CANOPEN_NAME = /^\/fcs_canopen\.obj_(0x[0-9A-Fa-f]+)_(\d+)$/;
const num = (v: unknown): number | undefined => (typeof v === 'number' ? v : undefined);

export const canopenName = (objId: string, subId: string): string => `/fcs_canopen.obj_${objId}_${subId}`;

export function canopenRows(config: Configuration | null, params: ParameterValues): ParamRow[] {
    if (!config) return [];
    const rows: ParamRow[] = [];
    for (const objId of Object.keys(config).sort()) {
        const obj = config[objId];
        for (const subId of Object.keys(obj.subIndices)) {
            const sub = obj.subIndices[subId];
            if (sub.name === 'NrOfObjects') continue;
            // Values at `${objId}_${subId}`, or positional under `${objId}` (legacy).
            const direct = params[`${objId}_${subId}`];
            const legacy = params[objId];
            const raw = direct !== undefined && !Array.isArray(direct) ? direct : Array.isArray(legacy) ? legacy[parseInt(subId, 10) - 1] : undefined;
            if (raw === undefined) continue;
            const kind = CANOPEN_KIND[sub.dataTypeCode] ?? 'float';
            const { label, unit } = parseUnit(sub.name);
            rows.push({
                name: canopenName(objId, subId), label, unit, group: obj.name, kind,
                value: kind === 'bool' ? Boolean(raw) : Number(raw),
                min: kind === 'bool' ? undefined : num(sub.lowLimit), max: kind === 'bool' ? undefined : num(sub.highLimit),
                step: undefined, readOnly: false, description: `${objId}.${subId}`,
            });
        }
    }
    return rows;
}

export function canopenSource(t: Readable<{ connected?: boolean; config: Configuration | null; params: ParameterValues }> & { setParameter(objectId: string, subIndex: string, value: number | boolean): void }): ParamSource {
    return {
        // No rows while disconnected: telemetry keeps its CANopen state across a disconnect.
        id: 'canopen', title: 'CANopen', rows: derived(t, (s) => (s.connected === false ? [] : canopenRows(s.config, s.params))),
        set: (name, value) => {
            const m = CANOPEN_NAME.exec(name);
            if (m && typeof value !== 'string') t.setParameter(m[1], m[2], value);
        },
    };
}
