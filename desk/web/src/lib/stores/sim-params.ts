// Sim parameters store — Foxglove-protocol live tunables for the
// hydrofoil sim (non-CANopen). Descriptors arrive on the JSON channel
// `/fcs/sim_param_descriptors` (latched-by-heartbeat from the Python
// FoxgloveBridge); current values flow through the standard Foxglove
// getParameters / setParameters / subscribeParameterUpdates protocol.
//
// Shape per descriptor (matches FoxgloveBridge.register_parameter):
//   { name: 'z_ref', label: 'Ride height', unit: 'm',
//     group: 'Setpoints', min: -0.5, max: 0.0, step: 0.005 }

import { writable } from 'svelte/store';
import { rosConnection } from './ros-connection';
import type { Channel } from '@foxglove/ws-protocol';

export interface SimParamDescriptor {
    name: string;
    label: string;
    unit: string;
    group: string;
    /** Renderer hint — `'float'` (default) → slider; `'bool'` → toggle. */
    kind?: 'float' | 'bool';
    min?: number;
    max?: number;
    step?: number;
}

export type SimParamValue = number | boolean;

export interface SimParamsState {
    descriptors: SimParamDescriptor[];
    // Current values keyed by descriptor.name. Populated by
    // parameterValues events; updates flow back through setValue.
    values: Record<string, SimParamValue>;
}

const DESCRIPTOR_TOPIC = '/fcs/sim_param_descriptors';
const GET_REQUEST_ID = 'sim-params-initial';

function createSimParamsStore() {
    const { subscribe, update, set } = writable<SimParamsState>({
        descriptors: [],
        values: {},
    });

    let descriptorSubId: number | null = null;
    let subscribedNames = new Set<string>();
    let cleanupFns: Array<() => void> = [];

    function decodeJson(data: DataView): unknown {
        const text = new TextDecoder().decode(data);
        try {
            return JSON.parse(text);
        } catch {
            return null;
        }
    }

    function handleDescriptorMessage(msg: unknown) {
        if (!msg || typeof msg !== 'object') return;
        const params = (msg as { params?: SimParamDescriptor[] }).params;
        if (!Array.isArray(params)) return;

        const newNames = new Set(params.map((p) => p.name));
        update((s) => ({ ...s, descriptors: params }));

        // Subscribe to live updates for any names we don't yet track,
        // and pull current values via getParameters.
        const toSubscribe = params
            .map((p) => p.name)
            .filter((n) => !subscribedNames.has(n));
        if (toSubscribe.length > 0) {
            rosConnection.subscribeParameterUpdates(toSubscribe);
            rosConnection.getParameters(toSubscribe, GET_REQUEST_ID);
            toSubscribe.forEach((n) => subscribedNames.add(n));
        }

        // Drop stale subscriptions for descriptors that disappeared.
        const stale = Array.from(subscribedNames).filter((n) => !newNames.has(n));
        if (stale.length > 0) {
            rosConnection.unsubscribeParameterUpdates(stale);
            stale.forEach((n) => subscribedNames.delete(n));
        }
    }

    function trySubscribeDescriptors() {
        // Find the descriptor channel and subscribe. The channel might
        // already be advertised (we connected after the sim started)
        // or arrive later (sim restarted) — `setup` handles both.
        const channels = rosConnection.getChannels();
        for (const ch of channels.values()) {
            if (ch.topic === DESCRIPTOR_TOPIC && descriptorSubId === null) {
                descriptorSubId = rosConnection.subscribeChannel(ch.id);
                return;
            }
        }
    }

    function setup() {
        // Already-advertised path
        trySubscribeDescriptors();

        // Future-advertised path
        const offAdvertise = rosConnection.on('advertise', (chs: Channel[]) => {
            for (const ch of chs) {
                if (ch.topic === DESCRIPTOR_TOPIC && descriptorSubId === null) {
                    descriptorSubId = rosConnection.subscribeChannel(ch.id);
                }
            }
        });
        cleanupFns.push(offAdvertise);

        // Unadvertise — bridge restarted, clear and wait
        const offUnadvertise = rosConnection.on('unadvertise', (ids: number[]) => {
            const channels = rosConnection.getChannels();
            for (const id of ids) {
                if (!channels.has(id)) {
                    // We had it subscribed but it's gone now.
                    descriptorSubId = null;
                    subscribedNames.clear();
                    set({ descriptors: [], values: {} });
                }
            }
        });
        cleanupFns.push(offUnadvertise);

        // Channel messages — decode JSON descriptors
        const offMessage = rosConnection.on('message', (event) => {
            if (event.subscriptionId !== descriptorSubId) return;
            const msg = decodeJson(event.data);
            handleDescriptorMessage(msg);
        });
        cleanupFns.push(offMessage);

        // Parameter values — initial fetch + live updates from the bridge
        const offValues = rosConnection.on('parameterValues', (event) => {
            update((s) => {
                const values = { ...s.values };
                for (const p of event.parameters) {
                    if (typeof p.value === 'number' || typeof p.value === 'boolean') {
                        values[p.name] = p.value;
                    }
                }
                return { ...s, values };
            });
        });
        cleanupFns.push(offValues);
    }

    function teardown() {
        if (descriptorSubId !== null) {
            rosConnection.unsubscribeChannel(descriptorSubId);
            descriptorSubId = null;
        }
        if (subscribedNames.size > 0) {
            rosConnection.unsubscribeParameterUpdates(Array.from(subscribedNames));
            subscribedNames.clear();
        }
        cleanupFns.forEach((fn) => fn());
        cleanupFns = [];
        set({ descriptors: [], values: {} });
    }

    // Tie lifecycle to ros-connection's connected state — set up when
    // the WS is open, tear down on disconnect.
    rosConnection.subscribe((state) => {
        if (state.connected) {
            setup();
        } else {
            teardown();
        }
    });

    return {
        subscribe,
        /** Set a sim parameter; optimistic local update + server send. */
        setValue(name: string, value: SimParamValue) {
            update((s) => ({
                ...s,
                values: { ...s.values, [name]: value },
            }));
            // Foxglove's protocol `type` field only enumerates the
            // primitive-vs-array distinction (`'float64' | 'byte_array'
            // | 'float64_array'`) — bool values are carried via the
            // JSON `value` itself (`true` / `false`) with no explicit
            // type tag. Leave `type` undefined for bools.
            rosConnection.setParameters([
                typeof value === 'boolean'
                    ? { name, value }
                    : { name, value, type: 'float64' },
            ]);
        },
    };
}

export const simParams = createSimParamsStore();
