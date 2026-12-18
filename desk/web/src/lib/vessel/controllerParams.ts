// The controllers' ROS parameters (fcs-sandbox2 fcs_apps.ros.controller): the nodes named
// fcs_<vessel>_controller, found among the parameters the bridge lists, each kept by the generic
// node store (nodeParams: values, kinds, ranges and descriptions from the node itself). The sidebar
// does not show them (it shows the nodes of config/nodes.ts); the setpoints stay here until slice 4
// (live desk design 7.3: a setpoint topic). Their setpoints — what the flight HUD and manual input read and write —
// are the node's writable, un-namespaced numbers, with the ranges their descriptors give (the
// `tuning.*` knobs are namespaced; `strategy` and `cache_dir` are read-only strings). SI, as ROS.

import { readable, type Readable } from 'svelte/store';
import { rosConnection } from '$lib/stores/ros-connection';
import { nodeParamsOf, type NodeParam } from './nodeParams';
import { relistWhileEmpty } from './paramSync';

const CONTROLLER_NODE = /^\/?(fcs_[A-Za-z0-9_]+_controller)\./;
const REQUEST_ID = 'viewer-controller-nodes';

export interface Setpoint {
    name: string;
    node: string;
    key: string;
    /** SI */
    value: number;
    /** The descriptor's range, SI; undefined without one. */
    min?: number;
    max?: number;
    /** The node's unit (SI, its descriptor's), '' for none. */
    unit: string;
}

/** The controller nodes among the listed parameters' names, sorted. */
export function controllerNodesOf(parameters: { name: string; value?: unknown }[]): string[] {
    const nodes = new Set<string>();
    for (const { name } of parameters) {
        const match = CONTROLLER_NODE.exec(name);
        if (match) nodes.add(match[1]);
    }
    return [...nodes].sort();
}

/** A controller node's setpoints: its writable, un-namespaced numbers. */
export function setpointsOfRows(node: string, rows: NodeParam[]): Setpoint[] {
    return rows
        .filter((r) => (r.kind === 'float' || r.kind === 'int') && !r.readOnly && !r.key.includes('.'))
        .map((r) => ({ name: r.name, node, key: r.key, value: r.value as number, min: r.min, max: r.max, unit: r.unit }));
}

/** The controller nodes the bridge lists parameters for (re-listed while none has turned up: a
 *  controller declares its parameters only once its strategy is built, seconds for MPC). */
export const controllerNodes: Readable<string[]> = readable<string[]>([], (set) => {
    const relist = relistWhileEmpty(() => rosConnection.getParameters([], REQUEST_ID));
    let connected = false;
    let shown = '';
    const off = rosConnection.on('parameterValues', (event) => {
        if (event.id !== REQUEST_ID) return;
        const nodes = controllerNodesOf(event.parameters);
        if (nodes.join('\n') !== shown) {
            shown = nodes.join('\n');
            set(nodes);
        }
        relist.update(connected, nodes.length === 0);
    });
    const offConnection = rosConnection.subscribe((state) => {
        connected = state.connected;
        if (connected) rosConnection.getParameters([], REQUEST_ID);
        else {
            shown = '';
            set([]);
        }
        relist.update(connected, true);
    });
    return () => {
        off();
        offConnection();
        relist.stop();
    };
});


/** Setpoints by key over every controller node (first node wins), SI. */
export const setpointsByKey: Readable<Map<string, Setpoint>> = readable(new Map<string, Setpoint>(), (set) => {
    const rowsOf = new Map<string, NodeParam[]>();
    const offs = new Map<string, () => void>();
    const publish = () => {
        const out = new Map<string, Setpoint>();
        for (const node of [...rowsOf.keys()].sort()) {
            for (const s of setpointsOfRows(node, rowsOf.get(node)!)) if (!out.has(s.key)) out.set(s.key, s);
        }
        set(out);
    };
    const offNodes = controllerNodes.subscribe((nodes) => {
        for (const [node, off] of offs) {
            if (nodes.includes(node)) continue;
            off();
            offs.delete(node);
            rowsOf.delete(node);
        }
        for (const node of nodes) {
            if (offs.has(node)) continue;
            offs.set(node, nodeParamsOf(node).params.subscribe((rows) => {
                rowsOf.set(node, rows);
                publish();
            }));
        }
        publish();
    });
    return () => {
        offNodes();
        for (const off of offs.values()) off();
    };
});

// Slice 4 (controller desk) replaces this write with the topic /fcs/controller/setpoint (design 7.3).
/** Writes one setpoint (SI) through its node's store: shown at once, sent throttled. */
export function setSetpoint(name: string, value: number): void {
    const node = CONTROLLER_NODE.exec(name)?.[1];
    if (node) nodeParamsOf(node).set(name, value);
}
