// The load that key G paints on the foils (live desk design 7.6), one colour for each strip from
// `/fcs/view/loads` (viewLoads.ts): the force of a strip per metre of its span, or its lift
// coefficient (hs_interfaces/ViewLoads.strip_cl); or one colour for each ring of the lattice from
// `/fcs/view/flow` (vortices.ts): its circulation. A load by ring is not here: the lift corrections of the
// plant act on a strip. Robot.svelte paints it, LoadLegend.svelte shows its colours and its range.
import { Color } from 'three';
import { derived, type Readable } from 'svelte/store';
import { viewerOptions, type OverlaySignal } from '$lib/sim/stores/viewerOptions';
import { vesselScene } from './scene';
import { noFlow, viewFlow, type ViewFlowMsg } from './vortices';
import { loadsGeometry, viewLoads, type LoadsLattice, type ViewLoadsMsg } from './viewLoads';

export type LoadSignal = NonNullable<OverlaySignal>;

/** 1: each triangle has the colour of its strip (paint.ts); 2: that of its ring; 0: the colour of the part. */
export type PaintMode = 0 | 1 | 2;
export interface PaintTarget { maxPanel: number; maxRing: number }

export interface LoadPaint {
    signal: LoadSignal;
    /** One RGBA for each strip, or each ring for `gamma` (linear, alpha 255); null while no value came. */
    rgba: Uint8Array | null;
    /** The value of the last colour. */
    range: number;
    /** True when the plant has no such value: a craft with no section tables has no lift coefficient. */
    missing: boolean;
}

type Rgb = [number, number, number];
const SIGNED: Rgb[] = [[70, 145, 255], [150, 150, 150], [245, 80, 60]];
/** The colours from 0 to the range (a force), and from minus to plus the range (a coefficient, or Γ as in
 *  the vortex layer), sRGB. */
export const LOAD_COLOURS: Record<LoadSignal, Rgb[]> = {
    force: [[40, 190, 80], [250, 215, 50], [230, 50, 40]],
    cl: SIGNED,
    gamma: SIGNED,
};
const GREY: Rgb = [90, 90, 90];
const linear = ([r, g, b]: Rgb): Color => new Color().setRGB(r / 255, g / 255, b / 255, 'srgb');

/** The values of the strips, N/m or no unit; null when the message has none for this lattice. */
export function loadValues(lattice: LoadsLattice, m: ViewLoadsMsg, signal: 'force' | 'cl'): number[] | null {
    const { strips } = loadsGeometry(lattice);
    if (signal === 'cl') return m.strip_cl.length === strips.length && strips.length > 0 ? Array.from(m.strip_cl) : null;
    if (m.strip_wrench.length !== 6 * strips.length || strips.length === 0) return null;
    return strips.map(({ s_start_m, s_end_m }, s) =>
        Math.hypot(m.strip_wrench[6 * s], m.strip_wrench[6 * s + 1], m.strip_wrench[6 * s + 2]) / (s_end_m - s_start_m));
}

/** The range for these values: 1, 2 or 5 times a power of ten, at least the largest size. A larger
 *  range from the message before (`held`) stays while the largest size is above 0.4 of it, so that
 *  the colours do not jump at a limit. */
export function loadRange(values: readonly number[], held = 0): number {
    const top = values.reduce((most, v) => (Number.isFinite(v) ? Math.max(most, Math.abs(v)) : most), 0);
    if (top <= held && top > 0.4 * held) return held;
    if (top === 0) return held || 1;
    const decade = 10 ** Math.floor(Math.log10(top));
    return Number(([1, 2, 5, 10].find((k) => top <= k * decade * (1 + 1e-9))! * decade).toPrecision(1));
}

/** One RGBA for each value; a value that is not a number is dark grey. */
export function loadRgba(values: readonly number[], signal: LoadSignal, range: number): Uint8Array {
    const [low, middle, high] = LOAD_COLOURS[signal].map(linear);
    const grey = linear(GREY), colour = new Color();
    const rgba = new Uint8Array(4 * values.length);
    values.forEach((v, s) => {
        const t = Math.max(0, Math.min(1, signal !== 'force' ? (v / range + 1) / 2 : v / range));
        if (!Number.isFinite(v)) colour.copy(grey);
        else if (t < 0.5) colour.copy(low).lerp(middle, 2 * t);
        else colour.copy(middle).lerp(high, 2 * t - 1);
        rgba.set([colour.r, colour.g, colour.b, 1].map((c) => Math.round(c * 255)), 4 * s);
    });
    return rgba;
}

const signal: Readable<OverlaySignal> = derived(viewerOptions, ($options) => $options.overlaySignal);

/** The load paint; null while it is off. It reads a topic only while its signal is on. */
export const loadPaint: Readable<LoadPaint | null> = derived([vesselScene, signal], ([$scene, $signal], set) => {
    if ($signal === null) { set(null); return; }
    const lattice = $scene.vessel?.scene.lattice;
    let range = 0;
    const show = (values: number[] | null, missing = false) => {
        if (values) range = loadRange(values, range);
        set({ signal: $signal, rgba: values && loadRgba(values, $signal, range), range, missing });
    };
    if ($signal === 'gamma') {
        return viewFlow.subscribe((m: ViewFlowMsg | null) =>
            show(lattice && m && m.ring_gamma.length === lattice.ring_strip.length ? Array.from(m.ring_gamma) : null, !!m && noFlow(m)));
    }
    return viewLoads.subscribe((m) => show(lattice && m ? loadValues(lattice, m, $signal) : null,
        $signal === 'cl' && !!m && m.strip_wrench.length > 0 && m.strip_cl.length === 0));
}, null as LoadPaint | null);
