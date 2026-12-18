// src/lib/stores/telemetry.ts
// The dashboard's telemetry over the Foxglove WebSocket, whatever the message type: each number and
// boolean of a message is a field named after its topic and path (stores/flatten). The field list
// comes from the schema of each advertised channel (stores/schemaFields) with no subscription; a
// topic is subscribed only while a plot, a band or a stat card uses one of its fields (live desk
// design 6.3), and the fields of its lists come with its messages.
import { writable } from 'svelte/store';
import type { Channel } from '@foxglove/ws-protocol';
import { rosConnection } from './ros-connection';
import { graphConfig } from './graph-config';
import { flattenMessage, topicPrefix, type FieldPath } from './flatten';
import { distinctLabels } from './fieldLabels';
import { topicWanted, usedFields, wantedKeys } from './graphFields';
import { schemaFields, type SchemaFields } from './schemaFields';
import { appendRows, createRowClock, messageStamp, rowsKept, snapshotRow, type Row } from './telemetryRows';
import { watchTopics, type TopicWatch } from '$lib/ros/topics';
import { plantRun } from '$lib/vessel/plantRun';
import { rosTimestampToSeconds } from '$lib/types';

interface TelemetryState {
    connected: boolean;
    connections: Record<string, boolean>;
    /** Graph rows: 'time' and each field in use (plotted, or a stat card's); null before a field was seen. */
    data: Map<string, (number | null)[]>;
    /** The latest value of each field in use. */
    current: Record<string, number>;
    /** The rows kept: the largest plot window at the row rate of the plant run (telemetryRows.rowsKept). */
    maxRows: number;
}

/** Rows are trimmed in batches, not a shift per row: past 110 % of the rows kept (WG: 6600 for 6000). */
const trimOf = (rows: number): number => rows + Math.ceil(rows / 10);

function createTelemetryStore() {
    const { subscribe, update } = writable<TelemetryState>({
        connected: false,
        connections: {},
        data: new Map([['time', []]]),
        current: {},
        maxRows: rowsKept(undefined),
    });

    // Every field's latest value (sample & hold); a history only for the fields in use.
    const latestValues = new Map<string, number>();
    let inUse: readonly string[] = [];
    let wanted: readonly string[] = [];
    let fieldsSeen = false;
    let watch: TopicWatch | null = null;
    let maxRows = rowsKept(undefined);
    let trimAt = trimOf(maxRows);
    graphConfig.subscribe((config) => {
        inUse = [...usedFields(config, config.availableFields)];
        const keys = wantedKeys(config);
        if (keys.join('\n') === wanted.join('\n')) return;
        wanted = keys;
        watch?.rescan();
    });

    const prefixes = new Map<string, string>();
    const fieldInfo = new Map<string, { topic: string; path: FieldPath }>();
    /** The schema fields of each channel, made once (null: its schema does not parse). */
    const schemas = new Map<number, { channel: Channel; fields: SchemaFields | null }>();
    function schemaOf(channel: Channel): SchemaFields | null {
        let s = schemas.get(channel.id);
        if (!s || s.channel !== channel) {
            schemas.set(channel.id, (s = { channel, fields: schemaFields(topicPrefix(channel.topic), channel.schema) }));
        }
        return s.fields;
    }
    /** A channel is subscribed while a used key can name one of its fields. */
    const used = (_topic: string, channel: Channel): boolean => {
        const fields = schemaOf(channel);
        return fields !== null && fields.telemetry && topicWanted(fields, wanted);
    };
    /** The fields of the channels advertised now and of the messages seen, with their paths. */
    function availableFields(): { fields: string[]; info: Map<string, { topic: string; path: FieldPath }> } {
        const info = new Map(fieldInfo);
        const live = new Set<number>();
        for (const channel of rosConnection.getChannels().values()) {
            live.add(channel.id);
            const fields = schemaOf(channel);
            if (!fields?.telemetry) continue;
            for (const [key, path] of fields.fields) if (!info.has(key)) info.set(key, { topic: channel.topic, path });
        }
        for (const id of [...schemas.keys()]) if (!live.has(id)) schemas.delete(id);
        return { fields: [...info.keys()].sort(), info };
    }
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
            const { fields, info } = availableFields();
            graphConfig.setAvailableFields(fields, Object.fromEntries(distinctLabels(info)));
        }
        const rows = pendingRows;
        pendingRows = [];

        update((state) => {
            const data = state.data;
            appendRows(data, rows, inUse, maxRows, trimAt);

            const current: Record<string, number> = {};
            for (const key of inUse) {
                const v = latestValues.get(key);
                if (v !== undefined) current[key] = v;
            }
            // A new Map each frame (the arrays are shared, pushed in place): consumers reading
            // `$telemetry.data` see a new reference.
            return { ...state, data: rows.length ? new Map(data) : data, current, maxRows };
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
        const stamp = messageStamp(message);
        if (stamp) {
            const time = rosTimestampToSeconds(stamp);
            const event = rowClock.offer(topic, time, performance.now());
            if (event === 'restart') restartGraphs();
            if (event) pendingRows.push(snapshotRow(time, inUse, latestValues));
        }
        schedule();
    }

    /** A new row count from the step of the plant run; the rows above it go at the next append. */
    function setRows(dtS: number | undefined) {
        const rows = rowsKept(dtS);
        if (rows === maxRows) return;
        maxRows = rows;
        trimAt = trimOf(rows);
        update((state) => ({ ...state, maxRows }));
    }

    // Topics stream only while a page shows them (the dashboard), and only those in use.
    let streams = 0;
    let stopStream: (() => void) | null = null;
    function stream(): () => void {
        if (streams++ === 0) {
            const listed = () => { fieldsSeen = true; schedule(); };
            const offs = [
                rosConnection.on('advertise', listed),
                rosConnection.on('unadvertise', listed),
                rosConnection.subscribe(listed),
                plantRun.subscribe((run) => setRows(run?.dt_s)),
            ];
            watch = watchTopics(used, onTopicMessage);
            stopStream = () => {
                watch?.();
                watch = null;
                offs.forEach((off) => off());
            };
        }
        return () => {
            if (--streams > 0) return;
            stopStream?.();
            stopStream = null;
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
        /** Stream the fields in use while the returned stop is not called (the dashboard's mount). */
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
