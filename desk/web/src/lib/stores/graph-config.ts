// src/lib/stores/graph-config.ts
import { writable, get } from 'svelte/store';
import type { GraphConfigState, PlotConfig, SeriesConfig, StatRole } from '$lib/types';

/** The HS desk setup: not the key of fcs-webgui ('fcs-dashboard-config'), whose FS2 fields name nothing
 *  here when the desk is served on the same origin. That key and its older
 *  'fcs-graph-config' are left as they are (fcs-webgui owns them). */
const STORAGE_KEY = 'hs-desk-dashboard-config';

// Field names are the topic and the path in its message (stores/flatten); a '*' stands for every
// field it matches (stores/graphFields), so the defaults name no craft's actuators or sensors (the
// MiniPOC names its VN-300 "imu", the SiFly "vn300": vessels/*/plant.py). They follow the HS plant
// (hs_plant/plant_node.py): /tf map → base_link (ENU: z up), /fcs/sensors/<name> (Vn300Sample: body
// FSD, NED; RadarSample), /fcs/actuators/state ("<thing>.angle" rad, "<thing>.speed" rev/s).
// Not in the defaults: the commands (/fcs/actuators/command has one list of rad and rev/s by control
// name, so a plot of it mixes units and a band cannot pair a control with a thing by name).
// "Fz by part" is /fcs/view/parts (body FSD: lift is negative): the plant sends it while a plot reads it.
const HEIGHT = 'tf_transforms_base_link_transform_translation_z';
// The HS sample status of a sensor (not the VN-300 register ins_status).
const STATUS = 'fcs_sensors_*_status';
const SPEED = 'fcs_sensors_*_vel_body_ms_0';
const PITCH = 'fcs_sensors_*_quaternion_xyzw_pitch';
const ROLL = 'fcs_sensors_*_quaternion_xyzw_roll';

const DEFAULT_CONFIG: GraphConfigState = {
    plots: [
        {
            id: 0,
            series: [
                { key: HEIGHT, label: 'Height', units: 'm' },
                { key: 'fcs_sensors_*_distance_m', label: 'Range', units: 'm' },
                { key: SPEED, label: 'Speed', units: 'm/s' }
            ]
        },
        {
            id: 1,
            series: [
                { key: PITCH, label: 'Pitch', units: 'deg' },
                { key: ROLL, label: 'Roll', units: 'deg' },
                { key: 'fcs_sensors_*_omega_rad_2', label: 'Yaw rate', units: 'rad/s' }
            ]
        },
        {
            id: 2,
            series: [{ key: 'fcs_actuators_state_values_*_angle', label: 'Angle', units: 'rad' }]
        },
        {
            id: 3,
            series: [{ key: 'fcs_actuators_state_values_*_speed', label: 'Shaft', units: 'rev/s' }]
        },
        {
            id: 4,
            title: 'Fz by part',
            series: [{ key: 'fcs_view_parts_force_z_n_*', label: 'Fz', units: 'N' }]
        }
    ],
    // A stat card's key may be a pattern: the first field that it matches (graphFields.statField).
    stats: { status: STATUS, speed: SPEED, height: HEIGHT, target: '', pitch: PITCH, roll: ROLL },
    availableFields: [],
    fieldLabels: {}
};

function loadConfig(): GraphConfigState {
    if (typeof localStorage === 'undefined') return DEFAULT_CONFIG;

    try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
            const parsed = JSON.parse(saved);
            // A setup saved with the old INS card field (the register): back to the default.
            if (typeof parsed.stats?.status === 'string' && parsed.stats.status.endsWith('_ins_status')) delete parsed.stats.status;
            return { ...DEFAULT_CONFIG, ...parsed, stats: { ...DEFAULT_CONFIG.stats, ...parsed.stats }, availableFields: [], fieldLabels: {} };
        }
    } catch (e) {
        console.warn('[GraphConfig] Failed to load from localStorage:', e);
    }
    return DEFAULT_CONFIG;
}

function saveConfig(config: GraphConfigState) {
    if (typeof localStorage === 'undefined') return;

    try {
        // Don't save availableFields - it's runtime data
        const toSave = { plots: config.plots, stats: config.stats };
        localStorage.setItem(STORAGE_KEY, JSON.stringify(toSave));
    } catch (e) {
        console.warn('[GraphConfig] Failed to save to localStorage:', e);
    }
}

function createGraphConfigStore() {
    const { subscribe, set, update } = writable<GraphConfigState>(loadConfig());

    return {
        subscribe,

        addPlot() {
            update(state => {
                const maxId = state.plots.reduce((max, p) => Math.max(max, p.id), -1);
                const newPlot: PlotConfig = { id: maxId + 1, series: [] };
                const newState = { ...state, plots: [...state.plots, newPlot] };
                saveConfig(newState);
                return newState;
            });
        },

        removePlot(plotId: number) {
            update(state => {
                const newState = { ...state, plots: state.plots.filter(p => p.id !== plotId) };
                saveConfig(newState);
                return newState;
            });
        },

        setTitle(plotId: number, title: string) {
            update(state => {
                const newState = { ...state, plots: state.plots.map(p => (p.id === plotId ? { ...p, title } : p)) };
                saveConfig(newState);
                return newState;
            });
        },

        addSeries(plotId: number, series: SeriesConfig) {
            update(state => {
                const newState = {
                    ...state,
                    plots: state.plots.map(p =>
                        p.id === plotId ? { ...p, series: [...p.series, series] } : p
                    )
                };
                saveConfig(newState);
                return newState;
            });
        },

        removeSeries(plotId: number, seriesKey: string) {
            update(state => {
                const newState = {
                    ...state,
                    plots: state.plots.map(p =>
                        p.id === plotId
                            ? { ...p, series: p.series.filter(s => s.key !== seriesKey) }
                            : p
                    )
                };
                saveConfig(newState);
                return newState;
            });
        },

        updateSeries(plotId: number, seriesKey: string, updates: Partial<SeriesConfig>) {
            update(state => {
                const newState = {
                    ...state,
                    plots: state.plots.map(p =>
                        p.id === plotId
                            ? {
                                  ...p,
                                  series: p.series.map(s =>
                                      s.key === seriesKey ? { ...s, ...updates } : s
                                  )
                              }
                            : p
                    )
                };
                saveConfig(newState);
                return newState;
            });
        },

        setBand(plotId: number, seriesKey: string, bandWithKey: string | undefined) {
            update(state => {
                const newState = {
                    ...state,
                    plots: state.plots.map(p =>
                        p.id === plotId
                            ? {
                                  ...p,
                                  series: p.series.map(s =>
                                      s.key === seriesKey ? { ...s, bandWith: bandWithKey } : s
                                  )
                              }
                            : p
                    )
                };
                saveConfig(newState);
                return newState;
            });
        },

        setScaleRange(plotId: number, unit: string, range: 'auto' | [number, number]) {
            update(state => {
                const newState = {
                    ...state,
                    plots: state.plots.map(p =>
                        p.id === plotId
                            ? {
                                  ...p,
                                  scales: {
                                      ...p.scales,
                                      [unit]: { range }
                                  }
                              }
                            : p
                    )
                };
                saveConfig(newState);
                return newState;
            });
        },

        moveSeries(fromPlotId: number, toPlotId: number, seriesKey: string) {
            update(state => {
                const fromPlot = state.plots.find(p => p.id === fromPlotId);
                const series = fromPlot?.series.find(s => s.key === seriesKey);
                if (!series) return state;

                const newState = {
                    ...state,
                    plots: state.plots.map(p => {
                        if (p.id === fromPlotId) {
                            return { ...p, series: p.series.filter(s => s.key !== seriesKey) };
                        }
                        if (p.id === toPlotId) {
                            return { ...p, series: [...p.series, series] };
                        }
                        return p;
                    })
                };
                saveConfig(newState);
                return newState;
            });
        },

        /** A stat card's field ('' for none). */
        setStat(role: StatRole, key: string) {
            update(state => {
                const newState = { ...state, stats: { ...state.stats, [role]: key } };
                saveConfig(newState);
                return newState;
            });
        },

        setAvailableFields(fields: string[], labels: Record<string, string> = {}) {
            update(state => ({ ...state, availableFields: fields, fieldLabels: labels }));
        },

        reset() {
            const newState = { ...DEFAULT_CONFIG, availableFields: get({ subscribe }).availableFields, fieldLabels: get({ subscribe }).fieldLabels };
            set(newState);
            saveConfig(newState);
        }
    };
}

export const graphConfig = createGraphConfigStore();
