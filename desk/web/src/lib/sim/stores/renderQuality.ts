// Render quality presets (laptop iGPU … desktop dGPU). Later render sub-projects add keys.

import { derived, writable } from 'svelte/store';

export type QualityLevel = 'low' | 'medium' | 'high';

export interface QualityPreset {
    dpr: number;
    shadowMapSize: number;
    refractionMaxEdge: number;
    /** The water's refraction prepass at this fraction of the drawing buffer: full on Medium and High
     *  (half showed the foils under the water blocky on a large screen), half on Low. */
    refractionScale: number;
    antialias: 'fxaa' | 'smaa';
}

const TABLE: Record<QualityLevel, Omit<QualityPreset, 'dpr'> & { maxDpr: number }> = {
    low:    { maxDpr: 1,   shadowMapSize: 1024, refractionMaxEdge: 1024, refractionScale: 0.5, antialias: 'fxaa' },
    medium: { maxDpr: 1.5, shadowMapSize: 2048, refractionMaxEdge: 1536, refractionScale: 1,   antialias: 'smaa' },
    high:   { maxDpr: 2,   shadowMapSize: 4096, refractionMaxEdge: 2048, refractionScale: 1,   antialias: 'smaa' },
};

export function qualityPreset(level: QualityLevel, devicePixelRatio: number): QualityPreset {
    const { maxDpr, ...rest } = TABLE[level];
    return { dpr: Math.min(maxDpr, devicePixelRatio), ...rest };
}

/** The water's refraction prepass size: the drawing buffer (CSS size × dpr) × the preset's scale,
 *  capped at its longest edge, 2 px at least. */
/** The largest edge (px) of the refraction prepass while the underwater path runs. */
const UNDERWATER_REFRACTION_MAX_EDGE = 4096;

/** The water's refraction prepass size. `underwater`: the surface seen from below shows the scene above
 *  from it — at the drawing buffer's size then (smaller, the board came out magnified and jagged). */
export function refractionSize(w: number, h: number, q: Pick<QualityPreset, 'dpr' | 'refractionMaxEdge' | 'refractionScale'> & { underwater?: boolean }): { width: number; height: number } {
    const scale = q.underwater ? 1 : q.refractionScale;
    const maxEdge = q.underwater ? UNDERWATER_REFRACTION_MAX_EDGE : q.refractionMaxEdge;
    const width = Math.max(2, Math.floor(w * q.dpr * scale));
    const height = Math.max(2, Math.floor(h * q.dpr * scale));
    const cap = Math.min(1, maxEdge / Math.max(width, height));
    return { width: Math.max(2, Math.floor(width * cap)), height: Math.max(2, Math.floor(height * cap)) };
}

export function parseQuality(raw: string | null): QualityLevel {
    return raw === 'low' || raw === 'medium' || raw === 'high' ? raw : 'medium';
}

const STORAGE_KEY = 'fcs-viewer-quality';

function load(): QualityLevel {
    try {
        return parseQuality(localStorage.getItem(STORAGE_KEY));
    } catch {
        return 'medium';
    }
}

const level = writable<QualityLevel>(typeof localStorage === 'undefined' ? 'medium' : load());
level.subscribe((l) => {
    try {
        localStorage.setItem(STORAGE_KEY, l);
    } catch {
        /* session-only */
    }
});

export const renderQuality = { subscribe: level.subscribe, set: level.set };
export const qualitySettings = derived(level, (l) =>
    qualityPreset(l, typeof window === 'undefined' ? 1 : window.devicePixelRatio || 1));
