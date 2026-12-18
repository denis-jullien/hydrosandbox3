// src/lib/stores/telemetry.ts
// The dashboard's telemetry over the Foxglove WebSocket: every topic, whatever its message type —
// each number and boolean of a message is a field named after its topic and path (stores/flatten) —
// and the CANopen object parameters (/fcs_canopen.obj_*).
import { writable } from 'svelte/store';
import { rosConnection } from './ros-connection';
import { graphConfig } from './graph-config';
import { flattenMessage, topicPrefix, type FieldPath } from './flatten';
import { distinctLabels } from './fieldLabels';
import { usedFields } from './graphFields';
import { appendRows, createRowClock, snapshotRow, type Row } from './telemetryRows';
import { watchTopics } from '$lib/ros/topics';
import { rosTimestampToSeconds } from '$lib/types';
import type { RosTimestamp, Configuration, ParameterValues } from '$lib/types';

interface TelemetryState {
    connected: boolean;
    connections: Record<string, boolean>;
    /** Graph rows: 'time' and each field in use (plotted, or a stat card's); null before a field was seen. */
    data: Map<string, (number | null)[]>;
    /** The latest value of each field in use. */
    current: Record<string, number>;
    config: Configuration | null;
    params: ParameterValues;
}

/** Rows kept (2 min at 50 rows/s); trimmed in batches, not a shift per row. */
const MAX_ROWS = 6000;
const TRIM_AT = MAX_ROWS + 600;

function createTelemetryStore() {
    const { subscribe, update } = writable<TelemetryState>({
        connected: false,
        connections: {},
        data: new Map([['time', []]]),
        current: {},
        config: null,
        params: {}
    });

    let currentConfig: Configuration | null = null;
    let cleanupFns: Array<() => void> = [];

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

    function setupSubscriptions() {
        fetchParameters();
    }

    interface ParameterDescriptor {
        name: string;
        type: number;
        description: string;
        floating_point_range?: Array<{ from_value: number; to_value: number; step: number }>;
        integer_range?: Array<{ from_value: number; to_value: number; step: number }>;
    }

    function fetchParameters() {
        // Step 1: Use foxglove parameter protocol to get all parameter values
        const requestId = 'telemetry-params';
        rosConnection.getParameters([], requestId);

        const offParams = rosConnection.on('parameterValues', (event) => {
            if (event.id !== requestId) return;
            offParams(); // one-shot

            const allParams = event.parameters as Array<{ name: string; value: unknown }>;
            const objParams = allParams.filter(p => p.name.startsWith('/fcs_canopen.obj_'));

            if (objParams.length === 0) {
                console.log('[Telemetry] No obj_* parameters found');
                return;
            }

            // Extract just the parameter names (strip node prefix for the service call)
            const paramNames = objParams.map(p => p.name.replace('/fcs_canopen.', ''));

            // Step 2: Get parameter descriptors via service call (foxglove params don't include ranges)
            rosConnection.callService<{ descriptors: ParameterDescriptor[] }>(
                '/fcs_canopen/describe_parameters',
                { names: paramNames }
            ).then(descResult => {
                const descriptors = descResult.descriptors;
                buildConfig(paramNames, objParams, descriptors);
            }).catch((error) => {
                // Descriptors not available — build config without ranges
                console.warn('[Telemetry] Failed to get parameter descriptors, using defaults:', error);
                buildConfig(paramNames, objParams, null);
            });
        });
        cleanupFns.push(offParams);
    }

    function buildConfig(
        paramNames: string[],
        objParams: Array<{ name: string; value: unknown }>,
        descriptors: ParameterDescriptor[] | null
    ) {
        const config: Configuration = {};
        const params: ParameterValues = {};

        paramNames.forEach((name, i) => {
            const match = name.match(/^obj_(0x[0-9A-Fa-f]+)_(\d+)$/);
            if (!match) return;

            const [, objectId, subIndex] = match;
            const value = objParams[i].value;
            const descriptor = descriptors?.[i];

            if (!config[objectId]) {
                config[objectId] = { name: `Object ${objectId}`, subIndices: {} };
            }

            // Parse description for object name
            const descParts = (descriptor?.description || '').split('.');
            if (descParts.length >= 2) {
                config[objectId].name = descParts[0];
            }
            const subName = descParts.length >= 2 ? descParts.slice(1).join('.') : descriptor?.description || `Sub ${subIndex}`;

            // Determine data type and limits using descriptor type field
            // ROS 2 parameter types: 1=BOOL, 2=INTEGER, 3=DOUBLE
            let dataTypeCode: "UNSIGNED8" | "UNSIGNED16" | "REAL32" | "BOOLEAN" = "REAL32";
            let lowLimit: number | boolean | undefined;
            let highLimit: number | boolean | undefined;
            let paramValue: number | boolean = 0;
            const descType = descriptor?.type;

            if (descType === 1 || typeof value === 'boolean') {
                dataTypeCode = "BOOLEAN";
                lowLimit = false;
                highLimit = true;
                paramValue = Boolean(value);
            } else if (descType === 2) {
                dataTypeCode = "UNSIGNED16";
                paramValue = Number(value);
                if (descriptor?.integer_range && descriptor.integer_range.length > 0) {
                    lowLimit = descriptor.integer_range[0].from_value;
                    highLimit = descriptor.integer_range[0].to_value;
                }
            } else {
                dataTypeCode = "REAL32";
                paramValue = Number(value);
                if (descriptor?.floating_point_range && descriptor.floating_point_range.length > 0) {
                    lowLimit = descriptor.floating_point_range[0].from_value;
                    highLimit = descriptor.floating_point_range[0].to_value;
                }
            }

            config[objectId].subIndices[subIndex] = {
                name: subName || `Sub ${subIndex}`,
                dataTypeCode,
                lowLimit,
                highLimit,
                rosType: descType
            };

            const key = `${objectId}_${subIndex}`;
            params[key] = paramValue;
        });

        console.log(`[Telemetry] Loaded ${paramNames.length} parameters`);
        currentConfig = config;
        update(s => ({ ...s, config, params }));

        // Subscribe to live parameter changes
        subscribeToParameterUpdates(paramNames);
    }

    function subscribeToParameterUpdates(paramNames: string[]) {
        // Subscribe using foxglove parameter protocol
        const fullNames = paramNames.map(n => `/fcs_canopen.${n}`);
        rosConnection.subscribeParameterUpdates(fullNames);

        const offUpdates = rosConnection.on('parameterValues', (event) => {
            // Skip our own fetch responses
            if (event.id) return;

            const changed = event.parameters as Array<{ name: string; value: unknown }>;
            if (changed.length === 0) return;

            update(s => {
                const params = { ...s.params };
                let updated = false;

                for (const param of changed) {
                    const name = param.name.replace('/fcs_canopen.', '');
                    const match = name.match(/^obj_(0x[0-9A-Fa-f]+)_(\d+)$/);
                    if (!match) continue;

                    const key = `${match[1]}_${match[2]}`;
                    params[key] = param.value as number | boolean;
                    updated = true;
                }

                return updated ? { ...s, params } : s;
            });
        });
        cleanupFns.push(offUpdates);

        console.log('[Telemetry] Subscribed to parameter updates');
    }

    function cleanupSubscriptions() {
        pendingRows = [];
        rowClock.reset();

        // Remove event listeners
        cleanupFns.forEach(fn => fn());
        cleanupFns = [];

        currentConfig = null;
    }

    // Subscribe to connection state changes
    rosConnection.subscribe(state => {
        update(s => ({
            ...s,
            connected: state.connected,
            connections: { [state.url || 'foxglove']: state.connected }
        }));

        if (state.connected) {
            setupSubscriptions();
        } else {
            cleanupSubscriptions();
        }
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
        },
        setParameter: (objectId: string, subIndex: string, value: number | boolean, localOnly = false) => {
            // Update local state immediately (optimistic update)
            const key = `${objectId}_${subIndex}`;
            update(s => ({
                ...s,
                params: { ...s.params, [key]: value }
            }));

            if (localOnly) return;

            const paramName = `/fcs_canopen.obj_${objectId}_${subIndex}`;

            // Look up the parameter's ROS type from config
            const subConfig = currentConfig?.[objectId]?.subIndices?.[subIndex];
            const rosType = subConfig?.rosType;

            let paramValue: number | boolean;
            let paramType: "float64" | undefined;
            if (rosType === 1) {
                // BOOL
                paramValue = Boolean(value);
            } else if (rosType === 2) {
                // INTEGER — must send as integer
                paramValue = Math.round(Number(value));
            } else {
                // DOUBLE (type 3 or unknown) — tag as float64 so foxglove sends as double
                paramValue = Number(value);
                paramType = 'float64';
            }

            rosConnection.setParameters([{ name: paramName, value: paramValue, type: paramType }]);
        }
    };
}

export const telemetry = createTelemetryStore();
