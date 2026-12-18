// Which terrain the viewer streams: the open data (AWS Terrarium elevation + aerial imagery) or Google's
// Photorealistic 3D Tiles, with the user's token — a Cesium ion token (the tiles through ion) or a Google
// Maps Platform key — saved in this browser only.
import { writable } from 'svelte/store';

export type TerrainSource = 'open' | 'google';
export interface TerrainSourceState { source: TerrainSource; token: string }

const KEY = 'fcs-terrain-source';
const DEFAULT: TerrainSourceState = { source: 'open', token: '' };

export function parseTerrainSource(raw: string | null): TerrainSourceState {
    if (!raw) return DEFAULT;
    let v: Record<string, unknown>;
    try {
        v = JSON.parse(raw) ?? {};
    } catch {
        return DEFAULT;
    }
    return {
        source: v.source === 'google' ? 'google' : 'open',
        // googleKey: saved before the field took ion tokens
        token: typeof v.token === 'string' ? v.token : typeof v.googleKey === 'string' ? v.googleKey : '',
    };
}

export function createTerrainSource(storage: Pick<Storage, 'getItem' | 'setItem'> | null) {
    let initial = DEFAULT;
    try {
        initial = parseTerrainSource(storage?.getItem(KEY) ?? null);
    } catch {
        initial = DEFAULT;
    }
    const store = writable<TerrainSourceState>(initial);
    store.subscribe((s) => {
        try {
            storage?.setItem(KEY, JSON.stringify(s));
        } catch {
            // storage blocked: the choice lasts the session
        }
    });
    return {
        subscribe: store.subscribe,
        setSource: (source: TerrainSource) => store.update((s) => ({ ...s, source })),
        setToken: (token: string) => store.update((s) => ({ ...s, token: token.trim() })),
    };
}

export const terrainSource = createTerrainSource(typeof localStorage === 'undefined' ? null : localStorage);

/** The terrain to mount: Google's tiles when chosen, a token is set and that token has not failed (a
 *  rejected token, a failed session); the open data otherwise. */
export function terrainLayerKind(source: TerrainSource, token: string, tokenFailed: boolean): TerrainSource {
    return source === 'google' && token !== '' && !tokenFailed ? 'google' : 'open';
}

/** A Cesium ion token is a JWT (eyJ… in three dotted parts); anything else is taken for a Google key. */
export const tilesTokenKind = (token: string): 'ion' | 'google' =>
    /^eyJ[\w-]*\.[\w-]+\.[\w-]+$/.test(token) ? 'ion' : 'google';
