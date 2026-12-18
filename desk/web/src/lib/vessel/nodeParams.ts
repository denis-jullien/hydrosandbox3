// A ROS node's parameters for the sidebar, derived from the node itself — nothing keyed on names:
// the names and values listed through the bridge's parameter capability (`/<node>.<key>`), the
// types, ranges, steps, read-only flags, descriptions, a quantity's unit (additional_constraints
// `{"unit": "m"}`) and a string's fixed values (`{"enum": [...]}`) from its describe_parameters service (as the CANopen rows read theirs). Writes are optimistic, throttled and typed by the descriptor (an
// integer untagged, a double float64 — a float is rejected by an integer parameter), with a
// re-list after a burst, as the controller's setpoints.

import { get, writable, type Readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { createThrottledWriter, mergeListed, relistWhileEmpty } from './paramSync';

export type ParamKind = 'bool' | 'int' | 'float' | 'string';
export type ParamValue = number | boolean | string;

export interface NodeParam {
    /** The bridge's name (`/<node>.<key>`), as written back. */
    name: string;
    key: string;
    kind: ParamKind;
    value: ParamValue;
    min: number | undefined;
    max: number | undefined;
    step: number | undefined;
    readOnly: boolean;
    description: string;
    /** A string parameter's fixed values (its descriptor's `{"enum": [...]}`), else undefined. */
    options: string[] | undefined;
    /** Its unit (its descriptor's `{"unit": "m"}`, SI as ROS), '' for none. */
    unit: string;
}

interface Range { from_value: number; to_value: number; step: number }
export interface RosParamDescriptor {
    name: string;
    type: number;
    description?: string;
    read_only?: boolean;
    floating_point_range?: Range[];
    integer_range?: Range[];
    /** Free text; `{"enum": ["a", "b"]}` declares a string parameter's fixed values, `{"unit": "m"}` a unit. */
    additional_constraints?: string;
}

/** The additional_constraints JSON object, or null (not JSON, not an object). */
function constraintsObject(constraints: string | undefined): Record<string, unknown> | null {
    if (!constraints) return null;
    try {
        const parsed: unknown = JSON.parse(constraints);
        return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed) ? (parsed as Record<string, unknown>) : null;
    } catch {
        return null;
    }
}

/** The unit an additional_constraints string declares (`{"unit": "m"}`), else ''. */
export function constraintUnit(constraints: string | undefined): string {
    const unit = constraintsObject(constraints)?.unit;
    return typeof unit === 'string' ? unit : '';
}

/** The values an additional_constraints string declares: `{"enum": [...]}` with a non-empty list
 *  of strings (once each, in order), else undefined (not JSON, other shapes: ignored). */
export function enumOptions(constraints: string | undefined): string[] | undefined {
    const values = constraintsObject(constraints)?.enum;
    if (!Array.isArray(values) || values.length === 0 || !values.every((v) => typeof v === 'string')) return undefined;
    return [...new Set(values as string[])];
}

// rcl_interfaces/ParameterType (arrays and byte arrays are not shown).
const KIND_OF_TYPE: Record<number, ParamKind> = { 1: 'bool', 2: 'int', 3: 'float', 4: 'string' };
/** rclpy's own parameters, not the node's. */
const ROS_INTERNAL = new Set(['use_sim_time', 'start_type_description_service']);

function kindOfValue(v: unknown): ParamKind | undefined {
    if (typeof v === 'boolean') return 'bool';
    if (typeof v === 'string') return 'string';
    if (typeof v === 'number') return 'float';
    return undefined;
}

const keyIn = (node: string, name: string): string | null => {
    const prefix = `${node}.`, n = name.startsWith('/') ? name.slice(1) : name;
    return n.startsWith(prefix) ? n.slice(prefix.length) : null;
};

/** The node's listed parameters as rows, typed and bounded by their descriptors (by key; without
 *  one, the kind from the value and no range), sorted by key. */
export function nodeParamRows(node: string, listed: { name: string; value: unknown }[], descriptors: RosParamDescriptor[]): NodeParam[] {
    const byKey = new Map(descriptors.map((d) => [d.name, d]));
    const rows: NodeParam[] = [];
    for (const p of listed) {
        const key = keyIn(node, p.name);
        if (key === null || ROS_INTERNAL.has(key)) continue;
        const d = byKey.get(key);
        const kind = d ? KIND_OF_TYPE[d.type] : kindOfValue(p.value);
        if (!kind) continue;
        const r = kind === 'int' ? d?.integer_range?.[0] : kind === 'float' ? d?.floating_point_range?.[0] : undefined;
        rows.push({
            name: p.name, key, kind, value: p.value as ParamValue,
            // Number(): an integer range decodes as int64, a BigInt (the unit scaling cannot mix it with numbers).
            min: r ? Number(r.from_value) : undefined, max: r ? Number(r.to_value) : undefined, step: r && Number(r.step) > 0 ? Number(r.step) : undefined,
            readOnly: !!d?.read_only, description: d?.description ?? '',
            options: kind === 'string' ? enumOptions(d?.additional_constraints) : undefined,
            unit: constraintUnit(d?.additional_constraints),
        });
    }
    return rows.sort((a, b) => a.key.localeCompare(b.key));
}

export interface ParamGroup {
    /** The dotted namespace the rows share ('' for none). */
    namespace: string;
    rows: (NodeParam & { label: string })[];
}

/** Rows grouped by their dotted namespace (the key up to its last dot), the un-namespaced first,
 *  then the namespaces in order, each row labelled by its last segment. */
export function paramGroups(rows: NodeParam[]): ParamGroup[] {
    const groups = new Map<string, ParamGroup['rows']>();
    for (const row of [...rows].sort((a, b) => a.key.localeCompare(b.key))) {
        const dot = row.key.lastIndexOf('.');
        const namespace = dot < 0 ? '' : row.key.slice(0, dot);
        if (!groups.has(namespace)) groups.set(namespace, []);
        groups.get(namespace)!.push({ ...row, label: row.key.slice(dot + 1) });
    }
    return [...groups].sort(([a], [b]) => (a === '' ? -1 : b === '' ? 1 : a.localeCompare(b)))
        .map(([namespace, grouped]) => ({ namespace, rows: grouped }));
}

/** A row's new value as the bridge's setParameters takes it. */
export function bridgeValue(p: NodeParam, v: ParamValue): { name: string; value: ParamValue; type?: 'float64' } {
    if (p.kind === 'int') return { name: p.name, value: Math.round(Number(v)) };
    if (p.kind === 'float') return { name: p.name, value: Number(v), type: 'float64' };
    if (p.kind === 'bool') return { name: p.name, value: Boolean(v) };
    return { name: p.name, value: String(v) };
}

/** The live parameters of `node` (hidden until it lists some) and a setter. */
export function createNodeParams(node: string) {
    const requestId = `viewer-node-params-${node}`;
    let writeSeq = 0;
    let listRequestedAt = 0;
    const writtenAt = new Map<string, number>();
    let descriptors: RosParamDescriptor[] = [];
    let described = '';                       // the key set the descriptors are for

    function requestList(): void {
        listRequestedAt = writeSeq;
        rosConnection.getParameters([], requestId);
    }

    const store = writable<NodeParam[]>([], (set, update) => {
        const relist = relistWhileEmpty(requestList);
        let connected = false;
        let empty = true;
        const show = (listed: { name: string; value: unknown }[]) =>
            update((local) => mergeListed(nodeParamRows(node, listed, descriptors), local, writtenAt, listRequestedAt));
        const off = rosConnection.on('parameterValues', (event) => {
            if (event.id !== requestId) return;
            const listed = event.parameters.filter((p) => keyIn(node, p.name) !== null);
            empty = listed.length === 0;
            relist.update(connected, empty);
            const keys = listed.map((p) => keyIn(node, p.name)!).filter((k) => !ROS_INTERNAL.has(k));
            const keySet = [...keys].sort().join('\n');
            if (keys.length === 0 || keySet === described) return show(listed);
            // New names: describe them once (types, ranges), then show; without the service, by value.
            rosConnection.callService<{ descriptors: RosParamDescriptor[] }>(`/${node}/describe_parameters`, { names: keys }).then(
                (r) => {
                    descriptors = (r.descriptors ?? []).map((dd, i) => ({ ...dd, name: dd.name || keys[i] }));
                    described = keySet;
                    show(listed);
                },
                (e) => {
                    console.warn(`[params] ${node}: no parameter descriptors, kinds from the values`, e);
                    descriptors = [];
                    described = keySet;
                    show(listed);
                },
            );
        });
        const offConnection = rosConnection.subscribe((state) => {
            connected = state.connected;
            if (connected) requestList();
            else {
                set([]);
                empty = true;
                described = '';
            }
            relist.update(connected, empty);
        });
        return () => {
            off();
            offConnection();
            relist.stop();
        };
    });

    const writer = createThrottledWriter<ParamValue>(
        (list) => rosConnection.setParameters(list.map(({ name, value }) => {
            const row = get(store).find((p) => p.name === name);
            return row ? bridgeValue(row, value) : { name, value };
        })),
        requestList,
    );

    return {
        params: { subscribe: store.subscribe } as Readable<NodeParam[]>,
        /** Writes one parameter: shown at once, sent throttled, confirmed by a re-list after the burst. */
        set(name: string, value: ParamValue): void {
            writtenAt.set(name, ++writeSeq);
            store.update((list) => list.map((p) => (p.name === name ? { ...p, value } : p)));
            writer.write(name, value);
        },
    };
}

const nodes = new Map<string, ReturnType<typeof createNodeParams>>();

/** The live parameters of `node`, one store per node, made on first use (the sidebar and the
 *  setpoints of a controller share it). */
export function nodeParamsOf(node: string): ReturnType<typeof createNodeParams> {
    let params = nodes.get(node);
    if (!params) nodes.set(node, (params = createNodeParams(node)));
    return params;
}
