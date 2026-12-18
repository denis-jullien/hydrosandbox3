// auxOutputsTracker — unified subscription on `/fcs/aux/*` channels
// (fcs_interfaces/msg/AuxOutput, CDR). Exposes a reactive Map<string,
// AuxOutputSample> keyed by `{contributor_name}/{output_name}`.
//
// Replaces the previous parallel paths: panelSignalsTracker (ROS
// Float32MultiArray) and augStatesTracker (JSON Float32Map). One
// transport, one decoder, one consumer-side store.

import { writable, get } from 'svelte/store';
import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MessageReader } from '@foxglove/rosmsg2-serialization';
import type { Channel } from '@foxglove/ws-protocol';
import { rosConnection } from '$lib/stores/ros-connection';

// CDR-wire enum values for AuxOutput.kind — order MUST match
// fcs_interfaces/msg/AuxOutput and KIND_TO_INT / RAMP_TO_INT in
// fcs-sandbox2 fcs_apps.aux_outputs.
export type AuxKind =
    | 'per_panel'
    | 'per_flap'
    | 'per_articulation'
    | 'per_actuator'
    | 'per_hull_cell'
    | 'per_blade'
    | 'per_dof'
    | 'per_wing'
    | 'scalar';

const KIND_INT_TO_STR: AuxKind[] = [
    'per_panel',
    'per_flap',
    'per_articulation',
    'per_actuator',
    'per_hull_cell',
    'per_blade',
    'per_dof',
    'per_wing',
    'scalar',
];

export type RampHint = 'auto' | 'sequential' | 'diverging' | 'regime';

const RAMP_INT_TO_STR: RampHint[] = [
    'auto', 'sequential', 'diverging', 'regime',
];

const TOPIC_PREFIX = '/fcs/aux/';

function rosStampSeconds(stamp: { sec: number; nanosec: number }): number {
    return stamp.sec + stamp.nanosec * 1e-9;
}

export interface AuxOutputSample {
    t: number;
    contributorName: string;
    outputName: string;
    kind: AuxKind;
    names: string[];
    unit: string;
    rangeMin: number;
    rangeMax: number;
    rampHint: RampHint;
    chordCount: number;
    values: Float32Array;
}

interface AuxOutputsState {
    samples: Map<string, AuxOutputSample>;
}

interface SubEntry {
    channelId: number;
    subscriptionId: number;
    reader: MessageReader;
    topic: string;
}

function createAuxOutputsTracker() {
    const store = writable<AuxOutputsState>({ samples: new Map() });

    const subs: Map<string, SubEntry> = new Map();
    const subBySubId: Map<number, SubEntry> = new Map();
    let cleanupFns: Array<() => void> = [];
    let connected = false;
    let active = false;
    let consumers = 0;
    let frameHandle: number | null = null;
    const pendingSamples = new Map<string, AuxOutputSample>();

    function flushPendingSamples() {
        frameHandle = null;
        if (pendingSamples.size === 0) return;
        const updates = new Map(pendingSamples);
        pendingSamples.clear();
        store.update((s) => {
            const next = new Map(s.samples);
            for (const [key, sample] of updates) next.set(key, sample);
            return { samples: next };
        });
    }

    function queueSample(key: string, sample: AuxOutputSample) {
        pendingSamples.set(key, sample);
        if (frameHandle === null) {
            frameHandle = requestAnimationFrame(flushPendingSamples);
        }
    }

    function trySubscribeChannel(ch: Channel) {
        if (!ch.topic.startsWith(TOPIC_PREFIX)) return;
        if (subs.has(ch.topic)) return;
        try {
            const msgDef = parseMessageDefinition(ch.schema, { ros2: true });
            const reader = new MessageReader(msgDef);
            const subscriptionId = rosConnection.subscribeChannel(ch.id);
            const entry: SubEntry = {
                channelId: ch.id,
                subscriptionId,
                reader,
                topic: ch.topic,
            };
            subs.set(ch.topic, entry);
            subBySubId.set(subscriptionId, entry);
        } catch (e) {
            console.warn(
                `[auxOutputsTracker] schema parse failed for ${ch.topic}:`,
                e,
            );
        }
    }

    function setup() {
        if (active || !connected || consumers === 0) return;
        active = true;
        for (const ch of rosConnection.getChannels().values()) {
            trySubscribeChannel(ch);
        }
        const offAdvertise = rosConnection.on('advertise', (chs: Channel[]) => {
            for (const ch of chs) trySubscribeChannel(ch);
        });
        cleanupFns.push(offAdvertise);

        const offMessage = rosConnection.on('message', (event) => {
            const entry = subBySubId.get(event.subscriptionId);
            if (!entry) return;
            try {
                const msg = entry.reader.readMessage(event.data) as {
                    header: {
                        stamp: { sec: number; nanosec: number };
                        frame_id: string;
                    };
                    contributor_name: string;
                    output_name: string;
                    kind: number;
                    names: string[];
                    unit: string;
                    range_min: number;
                    range_max: number;
                    ramp_hint: number;
                    chord_count: number;
                    values: Float32Array;
                };
                const sample: AuxOutputSample = {
                    t: rosStampSeconds(msg.header.stamp),
                    contributorName: msg.contributor_name,
                    outputName: msg.output_name,
                    kind: KIND_INT_TO_STR[msg.kind] ?? 'scalar',
                    names: msg.names,
                    unit: msg.unit,
                    rangeMin: msg.range_min,
                    rangeMax: msg.range_max,
                    rampHint: RAMP_INT_TO_STR[msg.ramp_hint] ?? 'auto',
                    chordCount: msg.chord_count,
                    values: msg.values,
                };
                const key = `${sample.contributorName}/${sample.outputName}`;
                queueSample(key, sample);
            } catch (e) {
                console.warn(
                    `[auxOutputsTracker] decode failed for ${entry.topic}:`,
                    e,
                );
            }
        });
        cleanupFns.push(offMessage);
    }

    function teardown() {
        if (!active) return;
        active = false;
        for (const entry of subs.values()) {
            rosConnection.unsubscribeChannel(entry.subscriptionId);
        }
        subs.clear();
        subBySubId.clear();
        cleanupFns.forEach((fn) => fn());
        cleanupFns = [];
        if (frameHandle !== null) cancelAnimationFrame(frameHandle);
        frameHandle = null;
        pendingSamples.clear();
    }

    function reconcile() {
        if (connected && consumers > 0) setup();
        else teardown();
    }

    rosConnection.subscribe((s) => {
        const wasConnected = connected;
        connected = s.connected;
        reconcile();
        if (wasConnected && !connected) {
            store.set({ samples: new Map() });
        }
    });

    return {
        subscribe: store.subscribe,
        /** Keep aux channels subscribed while a visible consumer needs them. */
        acquire(): () => void {
            consumers += 1;
            reconcile();
            let released = false;
            return () => {
                if (released) return;
                released = true;
                consumers = Math.max(0, consumers - 1);
                reconcile();
            };
        },
        /** Sorted list of (contributor/output) keys filtered by kind.
         *  Pass `null` for all kinds. Used by the G-cycle on Wing. */
        getAvailable(kind: AuxKind | null): string[] {
            const state = get(store);
            const out: string[] = [];
            for (const [key, sample] of state.samples) {
                if (kind === null || sample.kind === kind) out.push(key);
            }
            return out.sort();
        },
        /** Snapshot map filtered by kind. */
        getByKind(kind: AuxKind): Map<string, AuxOutputSample> {
            const state = get(store);
            const out = new Map<string, AuxOutputSample>();
            for (const [key, sample] of state.samples) {
                if (sample.kind === kind) out.set(key, sample);
            }
            return out;
        },
    };
}

export const auxOutputsTracker = createAuxOutputsTracker();
