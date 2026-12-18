// src/lib/types.ts

export interface SubIndex {
    name: string;
    dataTypeCode: "UNSIGNED8" | "UNSIGNED16" | "REAL32" | "BOOLEAN";
    /** The descriptor's range; undefined without one (none invented). */
    lowLimit?: number | boolean;
    highLimit?: number | boolean;
    rosType?: number; // ROS 2 param type: 1=BOOL, 2=INTEGER, 3=DOUBLE
}

export interface ObjectEntry {
    name: string; // e.g., "PID Pitch"
    subIndices: Record<string, SubIndex>;
}

export type Configuration = Record<string, ObjectEntry>;

// The structure of the values coming from WS
export type ParameterValues = Record<string, number[] | boolean | number>;

export interface GraphSeriesConfig {
    plot_number: number;
    range: "auto" | [number, number]; // Handle explicit ranges if sent later
    units: string;
}

export type GraphConfiguration = Record<string, GraphSeriesConfig>;

// ROS helper types
export interface RosQuaternion {
    x: number;
    y: number;
    z: number;
    w: number;
}

export interface RosTimestamp {
    sec: number;
    nanosec: number;
}

export function quaternionToEuler(q: RosQuaternion): { roll: number; pitch: number; yaw: number } {
    const sinr_cosp = 2 * (q.w * q.x + q.y * q.z);
    const cosr_cosp = 1 - 2 * (q.x * q.x + q.y * q.y);
    const roll = Math.atan2(sinr_cosp, cosr_cosp) * (180 / Math.PI);

    const sinp = 2 * (q.w * q.y - q.z * q.x);
    const pitch = Math.asin(Math.min(1, Math.max(-1, sinp))) * (180 / Math.PI);

    const siny_cosp = 2 * (q.w * q.z + q.x * q.y);
    const cosy_cosp = 1 - 2 * (q.y * q.y + q.z * q.z);
    const yaw = Math.atan2(siny_cosp, cosy_cosp) * (180 / Math.PI);

    return { roll, pitch, yaw };
}

export function rosTimestampToSeconds(stamp: RosTimestamp): number {
    return stamp.sec + stamp.nanosec / 1e9;
}

// Graph configuration types for new store
export interface SeriesConfig {
    key: string;
    label: string;
    units: string;
    color?: string;
    bandWith?: string; // Key of another series to create a color fill band between
}

// Scale/axis configuration per unit
export interface ScaleConfig {
    range: 'auto' | [number, number];
}

export interface PlotConfig {
    id: number;
    /** Shown on the plot's tab; empty: its series' labels. */
    title?: string;
    series: SeriesConfig[];
    // Scale config per unit (Y-axis range settings)
    scales?: Record<string, ScaleConfig>;
}

/** The dashboard's stat cards: the attitude visualizer shows the pitch and roll cards' fields, the
 *  ranger the height card's history. */
export const STAT_ROLES = ['status', 'speed', 'height', 'target', 'pitch', 'roll'] as const;
export type StatRole = (typeof STAT_ROLES)[number];
export const STAT_CARDS: Record<StatRole, { label: string; unit: string; color?: string }> = {
    status: { label: 'INS Status', unit: '', color: 'text-pink-600' },
    speed: { label: 'Speed', unit: 'm/s', color: 'text-blue-600' },
    height: { label: 'Height', unit: 'm', color: 'text-emerald-600' },
    target: { label: 'Target', unit: 'm', color: 'text-slate-400' },
    pitch: { label: 'Pitch', unit: 'deg' },
    roll: { label: 'Roll', unit: 'deg', color: 'text-amber-600' }
};

export interface GraphConfigState {
    plots: PlotConfig[];
    /** Each stat card's field ('' for none). */
    stats: Record<StatRole, string>;
    availableFields: string[];
    /** Each available field's readable label (runtime, not saved). */
    fieldLabels: Record<string, string>;
}