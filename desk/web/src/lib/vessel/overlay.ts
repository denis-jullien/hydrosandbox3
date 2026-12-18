// What each painted mesh shows for the selected aux signal: a per-panel signal paints every
// mesh from the shared panel-colour texture (mode 1) unless the mesh has strips beyond the
// sample; a per-flap signal tints each flap mesh with its own value by signal name (mode 2);
// anything else, and no selection, leaves the base colour (mode 0).
//
// The ramp and the normalisation are the old Wing.svelte's: regime/sequential signals with a
// finite, non-degenerate declared range map absolutely, (v − min)/(max − min); everything else
// auto-ranges by |v| / max|v| over the finite values of the sample. Non-finite values paint grey.
// Colours are linear RGB, as the old vertex colours were.

export type RampHint = 'auto' | 'sequential' | 'diverging' | 'regime';

const GREY = 128;

/** Green (0) → yellow (0.5) → red (1), clamped. */
export function colourRamp(t: number): [number, number, number] {
    const v = Math.max(0, Math.min(1, t));
    return v < 0.5 ? [v * 2, 1, 0] : [1, 1 - (v - 0.5) * 2, 0];
}

function normaliser(values: ArrayLike<number>, rampHint: RampHint, rangeMin: number,
                    rangeMax: number): (v: number) => number {
    const span = rangeMax - rangeMin;
    if ((rampHint === 'regime' || rampHint === 'sequential')
        && Number.isFinite(rangeMin) && Number.isFinite(rangeMax) && span > 1e-9) {
        return (v) => (v - rangeMin) / span;
    }
    let maxAbs = 1e-9;
    for (let i = 0; i < values.length; i++) {
        const a = Math.abs(values[i]);
        if (Number.isFinite(a) && a > maxAbs) maxAbs = a;
    }
    return (v) => Math.abs(v) / maxAbs;
}

/** RGBA8 per value (alpha 255). */
export function panelColours(values: ArrayLike<number>, rampHint: RampHint, rangeMin: number,
                             rangeMax: number): Uint8Array {
    const normalise = normaliser(values, rampHint, rangeMin, rangeMax);
    const rgba = new Uint8Array(values.length * 4);
    for (let i = 0; i < values.length; i++) {
        const v = values[i];
        const [r, g, b] = Number.isFinite(v)
            ? colourRamp(normalise(v)).map((c) => Math.round(c * 255))
            : [GREY, GREY, GREY];
        rgba.set([r, g, b, 255], 4 * i);
    }
    return rgba;
}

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
