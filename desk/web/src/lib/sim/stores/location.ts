// Where the local scene sits on Earth (drives takram's frame and the real-time sun). Persisted.

import { writable } from 'svelte/store';

export type LocationPreset = 'lake-geneva' | 'mediterranean' | 'north-sea' | 'valencia-harbour';
export const LOCATION_PRESETS: Record<LocationPreset, { latitudeDeg: number; longitudeDeg: number; altitudeM: number }> = {
    'lake-geneva':   { latitudeDeg: 46.45, longitudeDeg: 6.60, altitudeM: 372 },
    'mediterranean': { latitudeDeg: 43.05, longitudeDeg: 5.90, altitudeM: 0 },   // off Cap Sicié (43.10 was ~1 km inland)
    'north-sea':     { latitudeDeg: 54.00, longitudeDeg: 7.00, altitudeM: 0 },
    'valencia-harbour': { latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 },   // the commercial port's basin
};

export interface LocationState {
    preset: LocationPreset | 'custom';
    latitudeDeg: number;
    longitudeDeg: number;
    altitudeM: number;
}

export const DEFAULT_LOCATION: LocationState = { preset: 'lake-geneva', ...LOCATION_PRESETS['lake-geneva'] };

const KEY = 'fcs-viewer-location';
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const wrapLon = (v: number) => ((((v + 180) % 360) + 360) % 360) - 180;
const isPreset = (p: unknown): p is LocationPreset => typeof p === 'string' && Object.hasOwn(LOCATION_PRESETS, p);

/** A lat/lon/alt input field's value; null for an emptied or invalid field (keep the old value). */
export function parseCoordinateInput(text: string): number | null {
    if (text.trim() === '') return null;
    const v = Number(text);
    return Number.isFinite(v) ? v : null;
}

export function parseLocation(raw: string | null): LocationState {
    if (!raw) return DEFAULT_LOCATION;
    let v: Record<string, unknown>;
    try {
        v = JSON.parse(raw);
    } catch {
        return DEFAULT_LOCATION;
    }
    const { latitudeDeg: la, longitudeDeg: lo, altitudeM: al, preset } = v ?? {};
    if (![la, lo, al].every((x) => typeof x === 'number' && Number.isFinite(x))) return DEFAULT_LOCATION;
    return {
        preset: isPreset(preset) ? preset : 'custom',
        latitudeDeg: clamp(la as number, -90, 90),
        longitudeDeg: wrapLon(lo as number),
        altitudeM: clamp(al as number, -100, 5000),
    };
}

function load(): LocationState {
    try {
        return parseLocation(localStorage.getItem(KEY));
    } catch {
        return DEFAULT_LOCATION;
    }
}

function createLocation() {
    const store = writable<LocationState>(typeof localStorage === 'undefined' ? DEFAULT_LOCATION : load());
    store.subscribe((s) => {
        try {
            localStorage.setItem(KEY, JSON.stringify(s));
        } catch {
            /* session-only */
        }
    });
    return {
        subscribe: store.subscribe,
        setPreset(p: LocationPreset) {
            store.set({ preset: p, ...LOCATION_PRESETS[p] });
        },
        setCustom(lat: number, lon: number, alt: number) {
            store.set(parseLocation(JSON.stringify({ preset: 'custom', latitudeDeg: lat, longitudeDeg: lon, altitudeM: alt })));
        },
    };
}

export const location = createLocation();
