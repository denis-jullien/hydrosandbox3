// src/lib/stores/telemetry.ts
// The dashboard's telemetry over the Foxglove WebSocket: every topic, whatever its message type —
// each number and boolean of a message is a field named after its topic and path (stores/flatten).
import { writable } from 'svelte/store';
import { rosConnection } from './ros-connection';
import { graphConfig } from './graph-config';
import { flattenMessage, topicPrefix, type FieldPath } from './flatten';
import { distinctLabels } from './fieldLabels';
import { usedFields } from './graphFields';
import { appendRows, createRowClock, snapshotRow, type Row } from './telemetryRows';
import { watchTopics } from '$lib/ros/topics';
import { rosTimestampToSeconds } from '$lib/types';
import type { RosTimestamp } from '$lib/types';

interface TelemetryState {
    connected: boolean;
    connections: Record<string, boolean>;
    /** Graph rows: 'time' and each field in use (plotted, or a stat card's); null before a field was seen. */
    data: Map<string, (number | null)[]>;
    /** The latest value of each field in use. */
    current: Record<string, number>;
}

/** Rows kept (2 min at 50 rows/s); trimmed in batches, not a shift per row. */
const MAX_ROWS = 6000;
const TRIM_AT = MAX_ROWS + 600;

function createTelemetryStore() {
    const { subscribe, update } = writable<TelemetryState>({
        connected: false,
        connections: {},
        data: new Map([['time', []]]),
        current: {}
    });

    // Every field's latest value (sample & hold); a history only for the fields in use.
    const latestValues = new Map<string, number>();
    let inUse: readonly string[] = [];
    let fieldsSeen = false;
    graphConfig.subscribe((config) => {
        inUse = [...usedFields(config, config.availableFields)];
    });

    const prefixes = new Map<string, string>();
    const fieldInfo = new Map<string, { topic: string; path: FieldPath }>();
    const rowClock = createRowClock();
    let pendingRows: Row[] = [];
    let rafId: number | null = null;

    function schedule() {
        if (rafId === null) rafId = requestAnimationFrame(flush);
    }

    /** The graphs start afresh (a simulator restart): the rows emptied. */
    function restartGraphs() {
        pendingRows = [];
        update((state) => ({ ...state, data: new Map([...state.data.keys()].map((k) => [k, [] as (number | null)[]])) }));
    }

    /** Once a frame: the new fields listed, the rows appended, the stat values refreshed. */
    function flush() {
        rafId = null;
        if (fieldsSeen) {
            fieldsSeen = false;
            graphConfig.setAvailableFields([...latestValues.keys()].sort(), Object.fromEntries(distinctLabels(fieldInfo)));
        }
        const rows = pendingRows;
        pendingRows = [];

        update((state) => {
            const data = state.data;
            appendRows(data, rows, inUse, MAX_ROWS, TRIM_AT);

            const current: Record<string, number> = {};
            for (const key of inUse) {
                const v = latestValues.get(key);
                if (v !== undefined) current[key] = v;
            }
            // A new Map each frame (the arrays are shared, pushed in place): consumers reading
            // `$telemetry.data` see a new reference.
            return { ...state, data: rows.length ? new Map(data) : data, current };
        });
    }

    /** A message of any topic: its fields, and a row if its stamp paces them (telemetryRows); a topic
     *  that is not telemetry (flattenMessage → null) is dropped. */
    function onTopicMessage(topic: string, message: unknown): false | void {
        let prefix = prefixes.get(topic);
        if (prefix === undefined) prefixes.set(topic, (prefix = topicPrefix(topic)));
        const fields = flattenMessage(prefix, message);
        if (fields === null) {
            console.log(`[Telemetry] ${topic}: not telemetry (a long array or too many fields), unsubscribed`);
            return false;
        }
        let fresh = false;
        for (const key in fields) {
            if (!latestValues.has(key)) fresh = true;
            latestValues.set(key, fields[key]);
        }
        if (fresh) {
            // New fields (rare): their paths, for the readable labels.
            fieldsSeen = true;
            const paths = new Map<string, FieldPath>();
            flattenMessage(prefix, message, paths);
            for (const [key, path] of paths) fieldInfo.set(key, { topic, path });
        }
        const stamp = (message as { header?: { stamp?: RosTimestamp } }).header?.stamp;
        if (stamp && typeof stamp.sec === 'number') {
            const time = rosTimestampToSeconds(stamp);
            const event = rowClock.offer(topic, time, performance.now());
            if (event === 'restart') restartGraphs();
            if (event) pendingRows.push(snapshotRow(time, inUse, latestValues));
        }
        schedule();
    }

    // Topics stream only while a page shows them (the dashboard): the viewer decodes none of them.
    let streams = 0;
    let stopTopics: (() => void) | null = null;
    function stream(): () => void {
        if (streams++ === 0) stopTopics = watchTopics(() => true, onTopicMessage);
        return () => {
            if (--streams > 0) return;
            stopTopics?.();
            stopTopics = null;
        };
    }

    function cleanupSubscriptions() {
        pendingRows = [];
        rowClock.reset();
    }

    // Subscribe to connection state changes
    rosConnection.subscribe(state => {
        update(s => ({
            ...s,
            connected: state.connected,
            connections: { [state.url || 'foxglove']: state.connected }
        }));

        if (!state.connected) cleanupSubscriptions();
    });

    return {
        subscribe,
        /** Stream every topic's fields while the returned stop is not called (the dashboard's mount). */
        stream,
        connect: (url?: string) => {
            rosConnection.connect(url);
        },
        disconnect: () => {
            cleanupSubscriptions();
            rosConnection.disconnect();
        }
    };
}

export const telemetry = createTelemetryStore();
