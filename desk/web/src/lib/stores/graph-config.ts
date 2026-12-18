// src/lib/stores/graph-config.ts
import { writable, get } from 'svelte/store';
import type { GraphConfigState, PlotConfig, SeriesConfig, StatRole } from '$lib/types';

const STORAGE_KEY = 'fcs-dashboard-config';
/** The old setup (the canopen contract's short names, no stat cards): nothing it names arrives now. */
const OLD_STORAGE_KEY = 'fcs-graph-config';

// Field names are the topic and the path in its message (stores/flatten); a '*' stands for every
// field it matches (stores/graphFields), so the defaults name no vessel's actuators, sensors or wings.
// They follow the simulator's contract (fcs_interfaces): /tf map → base_link, /fcs/vn300 (body FSD,
// NED), /fcs/sample (the plant as the controller reads it), /fcs/actuator_commands, /fcs/forces/<wing>.
const HEIGHT = 'tf_transforms_base_link_transform_translation_z';
const SPEED = 'fcs_vn300_vel_body_ms_0';
const PITCH = 'fcs_vn300_quaternion_xyzw_pitch';
const ROLL = 'fcs_vn300_quaternion_xyzw_roll';

const DEFAULT_CONFIG: GraphConfigState = {
    plots: [
        {
            id: 0,
            series: [
                { key: HEIGHT, label: 'Height', units: 'm' },
                { key: 'fcs_sample_rangefinder_distances_m_*', label: 'Range', units: 'm' },
                { key: SPEED, label: 'Speed', units: 'm/s' }
            ]
        },
        {
            id: 1,
            series: [
                { key: PITCH, label: 'Pitch', units: 'deg' },
                { key: ROLL, label: 'Roll', units: 'deg' },
                { key: 'fcs_vn300_omega_rad_2', label: 'Yaw rate', units: 'rad/s' }
            ]
        },
        {
            id: 2,
            series: [
                { key: 'fcs_sample_actuator_positions_rad_*', label: 'Position', units: 'rad', bandWith: 'fcs_actuator_commands_angle_commands_rad_*' },
                { key: 'fcs_actuator_commands_angle_commands_rad_*', label: 'Command', units: 'rad' }
            ]
        },
        {
            id: 3,
            series: [
                { key: 'fcs_sample_shaft_speeds_revps_*', label: 'Shaft', units: 'rev/s', bandWith: 'fcs_actuator_commands_shaft_speeds_revps_*' },
                { key: 'fcs_actuator_commands_shaft_speeds_revps_*', label: 'Command', units: 'rev/s' }
            ]
        },
        {
            id: 4,
            series: [{ key: 'fcs_forces_*_wrench_force_z', label: 'Fz', units: 'N' }]
        }
    ],
    stats: { status: 'fcs_vn300_ins_status', speed: SPEED, height: HEIGHT, target: '', pitch: PITCH, roll: ROLL },
    availableFields: [],
    fieldLabels: {}
};

function loadConfig(): GraphConfigState {
    if (typeof localStorage === 'undefined') return DEFAULT_CONFIG;

    try {
        localStorage.removeItem(OLD_STORAGE_KEY);
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
            const parsed = JSON.parse(saved);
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
