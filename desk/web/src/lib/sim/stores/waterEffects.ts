// Water & effects settings (Atmosphere sky): the master effects level (0 inspect … 1 realistic),
// per-effect levels, water clarity (visibility ×), the seabed and the water type. Persisted.
import { writable } from 'svelte/store';

export type WaterTypeChoice = 'auto' | 'ocean' | 'coastal' | 'lake';
export interface WaterEffectsState {
    master: number;
    spray: number;
    foam: number;
    /** Visibility multiplier within the water type (σ is divided by it). */
    clarity: number;
    seabed: boolean;
    seabedDepthM: number;
    waterType: WaterTypeChoice;
    /** Spray intensity × on top of physical (1 = the physics; up to 50 for a race-boat look). */
    sprayBoost: number;
    /** The spray's look (Graphics panel → spray look). */
    sprayLook: SprayLook;
    /** The surface seen from below: how much its ripples warp the scene above (0 none … 0.06 strong). */
    surfaceWarp: number;
    /** The surface seen from below, its components: the ripples' mottled light, the sun's glints, the grazing mirror. */
    below: BelowComponents;
}
export interface BelowComponents { ripples: boolean; glints: boolean; mirror: boolean }
export const DEFAULT_BELOW: BelowComponents = { ripples: true, glints: true, mirror: true };
/** The spray's look: its opacity, the fine-drop haze's share of it, the scattered light, the glint. */
export interface SprayLook { opacity: number; haze: number; brightness: number; glint: number }
/** Discreet defaults, the distant fine-drop haze kept faint (chosen by eye); all at 1 is the physical look. */
export const DEFAULT_SPRAY_LOOK: SprayLook = { opacity: 0.7, haze: 0.25, brightness: 0.8, glint: 1 };
export const DEFAULT_WATER_EFFECTS: WaterEffectsState = {
    master: 1, spray: 1, foam: 1, clarity: 1, seabed: true, seabedDepthM: 8, waterType: 'auto', sprayBoost: 1,
    sprayLook: DEFAULT_SPRAY_LOOK, surfaceWarp: 0.03, below: DEFAULT_BELOW,
};
const KEY = 'fcs-viewer-water-effects';
const CHOICES: WaterTypeChoice[] = ['auto', 'ocean', 'coastal', 'lake'];
const num = (v: unknown, lo: number, hi: number, d: number) =>
    typeof v === 'number' && Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : d;

export function parseWaterEffects(raw: string | null): WaterEffectsState {
    if (!raw) return DEFAULT_WATER_EFFECTS;
    let v: Record<string, unknown>;
    try {
        v = JSON.parse(raw) ?? {};
    } catch {
        return DEFAULT_WATER_EFFECTS;
    }
    const d = DEFAULT_WATER_EFFECTS;
    return {
        master: num(v.master, 0, 1, d.master),
        spray: num(v.spray, 0, 1, d.spray),
        foam: num(v.foam, 0, 1, d.foam),
        clarity: num(v.clarity, 0.25, 2, d.clarity),
        seabed: typeof v.seabed === 'boolean' ? v.seabed : d.seabed,
        seabedDepthM: num(v.seabedDepthM, 3, 30, d.seabedDepthM),
        waterType: CHOICES.includes(v.waterType as WaterTypeChoice) ? (v.waterType as WaterTypeChoice) : d.waterType,
        sprayBoost: num(v.sprayBoost, 1, 50, d.sprayBoost),
        sprayLook: parseSprayLook(v.sprayLook),
        surfaceWarp: num(v.surfaceWarp, 0, 0.06, d.surfaceWarp),
        below: parseBelow(v.below),
    };
}

function parseBelow(v: unknown): BelowComponents {
    const o = v && typeof v === 'object' ? (v as Record<string, unknown>) : {};
    const b = (k: keyof BelowComponents) => (typeof o[k] === 'boolean' ? (o[k] as boolean) : DEFAULT_BELOW[k]);
    return { ripples: b('ripples'), glints: b('glints'), mirror: b('mirror') };
}

function parseSprayLook(v: unknown): SprayLook {
    const o = v && typeof v === 'object' ? (v as Record<string, unknown>) : {};
    const d = DEFAULT_SPRAY_LOOK;
    return {
        opacity: num(o.opacity, 0, 2, d.opacity),
        haze: num(o.haze, 0, 2, d.haze),
        brightness: num(o.brightness, 0.25, 2, d.brightness),
        glint: num(o.glint, 0, 2, d.glint),
    };
}

function load(): WaterEffectsState {
    try {
        return parseWaterEffects(localStorage.getItem(KEY));
    } catch {
        return DEFAULT_WATER_EFFECTS;
    }
}
const store = writable<WaterEffectsState>(typeof localStorage === 'undefined' ? DEFAULT_WATER_EFFECTS : load());
store.subscribe((s) => {
    try {
        localStorage.setItem(KEY, JSON.stringify(s));
    } catch {
        /* storage unavailable: session-only */
    }
});
/** A water & effects layer dropped after a failure (card note), or null. */
export const effectsNote = writable<string | null>(null);

export const waterEffects = {
    subscribe: store.subscribe,
    update(patch: Partial<WaterEffectsState>) {
        store.update((s) => parseWaterEffects(JSON.stringify({ ...s, ...patch })));
    },
};
