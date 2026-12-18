// Viewer environment: sun position (preset or custom), exposure, clouds, terrain. Persisted per browser.

import { writable } from 'svelte/store';
import { CLOUD_PRESETS, type CloudPreset } from '$lib/sim/clouds/params';

export type SunPreset = 'morning' | 'noon' | 'golden' | 'sunset';
export type SunMode = 'manual' | 'realtime';
export type ToneMappingMode = 'aces' | 'agx';

export const SUN_PRESETS: Record<SunPreset, { elevationDeg: number; azimuthDeg: number }> = {
    morning: { elevationDeg: 15, azimuthDeg: 100 },
    noon:    { elevationDeg: 60, azimuthDeg: 180 },
    golden:  { elevationDeg: 6,  azimuthDeg: 250 },
    sunset:  { elevationDeg: 1,  azimuthDeg: 270 },
};

export interface EnvironmentState {
    preset: SunPreset | 'custom';
    sunElevationDeg: number;
    sunAzimuthDeg: number;
    exposure: number;
    clouds: CloudPreset;
    /** Cumulus coverage 0…1. */
    cloudCoverage: number;
    /** Manual sliders, or the real sun/moon at the location. */
    sunMode: SunMode;
    /** Real-time instant (ISO); null = now. */
    realtimeOverride: string | null;
    /** Exposure adapts to the scene brightness (±2 EV around the sun curve). */
    autoExposure: boolean;
    toneMapping: ToneMappingMode;
    /** Streamed real terrain around the location (online). */
    terrain: boolean;
}

/** Relative to atmosphere/exposure.ts atmosphereExposure(elevation) — 1 = the measured pleasant brightness. */
export const DEFAULT_EXPOSURE = 1.0;
export const DEFAULT_CLOUDS: CloudPreset = 'cumulus-cirrus';
export const DEFAULT_CLOUD_COVERAGE = 0.45;
export const DEFAULT_ENVIRONMENT: EnvironmentState = {
    preset: 'noon',
    sunElevationDeg: SUN_PRESETS.noon.elevationDeg,
    sunAzimuthDeg: SUN_PRESETS.noon.azimuthDeg,
    exposure: DEFAULT_EXPOSURE,
    clouds: DEFAULT_CLOUDS,
    cloudCoverage: DEFAULT_CLOUD_COVERAGE,
    sunMode: 'manual',
    realtimeOverride: null,
    autoExposure: true,
    toneMapping: 'agx',
    terrain: true,
};

const STORAGE_KEY = 'fcs-viewer-environment';
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const wrap360 = (v: number) => ((v % 360) + 360) % 360;
const isPreset = (p: unknown): p is SunPreset => typeof p === 'string' && p in SUN_PRESETS;

export function parseEnvironment(raw: string | null): EnvironmentState {
    if (!raw) return DEFAULT_ENVIRONMENT;
    let v: Partial<Record<keyof EnvironmentState, unknown>>;
    try {
        v = JSON.parse(raw);
    } catch {
        return DEFAULT_ENVIRONMENT;
    }
    const { sunElevationDeg: el, sunAzimuthDeg: az, exposure: ex, preset } = v ?? {};
    if (typeof el !== 'number' || typeof az !== 'number' || typeof ex !== 'number') return DEFAULT_ENVIRONMENT;
    if (![el, az, ex].every(Number.isFinite)) return DEFAULT_ENVIRONMENT;
    const { clouds, cloudCoverage, sunMode, realtimeOverride, autoExposure, toneMapping, terrain } = v as {
        clouds?: unknown; cloudCoverage?: unknown; sunMode?: unknown; realtimeOverride?: unknown;
        autoExposure?: unknown; toneMapping?: unknown; terrain?: unknown;
    };
    const cloudsOk = typeof clouds === 'string' && (CLOUD_PRESETS as string[]).includes(clouds);
    const coverageOk = typeof cloudCoverage === 'number' && Number.isFinite(cloudCoverage);
    return {
        preset: isPreset(preset) ? preset : 'custom',
        sunElevationDeg: clamp(el, -5, 90),
        sunAzimuthDeg: wrap360(az),
        exposure: clamp(ex, 0.05, 4),
        clouds: cloudsOk ? (clouds as CloudPreset) : DEFAULT_CLOUDS,
        cloudCoverage: coverageOk ? clamp(cloudCoverage as number, 0, 1) : DEFAULT_CLOUD_COVERAGE,
        sunMode: sunMode === 'realtime' ? 'realtime' : 'manual',
        realtimeOverride: typeof realtimeOverride === 'string' && !Number.isNaN(Date.parse(realtimeOverride)) ? realtimeOverride : null,
        autoExposure: typeof autoExposure === 'boolean' ? autoExposure : true,
        toneMapping: toneMapping === 'aces' ? 'aces' : 'agx',
        terrain: typeof terrain === 'boolean' ? terrain : true,
    };
}

function load(): EnvironmentState {
    try {
        return parseEnvironment(localStorage.getItem(STORAGE_KEY));
    } catch {
        return DEFAULT_ENVIRONMENT;
    }
}

function createEnvironment() {
    const store = writable<EnvironmentState>(typeof localStorage === 'undefined' ? DEFAULT_ENVIRONMENT : load());
    store.subscribe((s) => {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
        } catch {
            /* storage unavailable: session-only */
        }
    });
    return {
        subscribe: store.subscribe,
        setPreset(p: SunPreset) {
            store.update((s) => ({ ...s, preset: p, sunElevationDeg: SUN_PRESETS[p].elevationDeg, sunAzimuthDeg: SUN_PRESETS[p].azimuthDeg }));
        },
        setSun(elevDeg: number, azDeg: number) {
            store.update((s) => ({ ...s, preset: 'custom', sunElevationDeg: clamp(elevDeg, -5, 90), sunAzimuthDeg: wrap360(azDeg) }));
        },
        setClouds(p: CloudPreset) {
            store.update((s) => ({ ...s, clouds: p }));
        },
        setCloudCoverage(x: number) {
            store.update((s) => ({ ...s, cloudCoverage: clamp(x, 0, 1) }));
        },
        setSunMode(m: SunMode) {
            store.update((s) => ({ ...s, sunMode: m }));
        },
        setAutoExposure(on: boolean) {
            store.update((s) => ({ ...s, autoExposure: on }));
        },
        setToneMapping(m: ToneMappingMode) {
            store.update((s) => ({ ...s, toneMapping: m }));
        },
        setTerrain(on: boolean) {
            store.update((s) => ({ ...s, terrain: on }));
        },
        setRealtimeOverride(iso: string | null) {
            store.update((s) => ({ ...s, realtimeOverride: iso && !Number.isNaN(Date.parse(iso)) ? iso : null }));
        },
        setExposure(x: number) {
            store.update((s) => ({ ...s, exposure: clamp(x, 0.05, 4) }));
        },
    };
}

export const environment = createEnvironment();
