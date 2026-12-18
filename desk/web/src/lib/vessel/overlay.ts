// What each painted mesh shows for the selected aux signal: a per-panel signal paints every
// mesh from the shared panel-colour texture (mode 1) unless the mesh's sidecar names panels
// beyond the sample; a per-flap signal tints each flap mesh with its own value by joint name
// (mode 2); anything else, and no selection, leaves the base colour (mode 0).

import { panelColours, type RampHint } from './panels';

export type PaintMode = 0 | 1 | 2;

export interface PaintTarget {
    joint: string;
    flap: boolean;
    maxPanel: number;
}

export interface OverlaySample {
    kind: string;
    names: string[];
    values: ArrayLike<number>;
    rampHint: RampHint;
    rangeMin: number;
    rangeMax: number;
}

export interface OverlayPlan {
    panelRgba: Uint8Array | null;
    modes: { mode: PaintMode; rgb: [number, number, number] }[];
}

const BASE = { mode: 0 as PaintMode, rgb: [0, 0, 0] as [number, number, number] };

export function planOverlay(sample: OverlaySample | null, targets: PaintTarget[]): OverlayPlan {
    if (sample?.kind === 'per_panel') {
        const panelRgba = panelColours(sample.values, sample.rampHint, sample.rangeMin, sample.rangeMax);
        const n = sample.values.length;
        return {
            panelRgba,
            modes: targets.map((t) => (t.maxPanel < n ? { mode: 1 as PaintMode, rgb: BASE.rgb } : BASE)),
        };
    }
    if (sample?.kind === 'per_flap') {
        const rgba = panelColours(sample.values, sample.rampHint, sample.rangeMin, sample.rangeMax);
        return {
            panelRgba: null,
            modes: targets.map((t) => {
                const i = t.flap ? sample.names.indexOf(t.joint) : -1;
                if (i < 0) return BASE;
                return { mode: 2 as PaintMode, rgb: [rgba[4 * i] / 255, rgba[4 * i + 1] / 255, rgba[4 * i + 2] / 255] };
            }),
        };
    }
    return { panelRgba: null, modes: targets.map(() => BASE) };
}
