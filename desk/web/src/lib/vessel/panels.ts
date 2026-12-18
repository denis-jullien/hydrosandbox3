// Per-panel colours and the `.panels` sidecar (fcs-sandbox2 fcs_apps.description.panel_split:
// one little-endian uint16 global lifting-line panel index per STL facet, in file order).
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

/** The per-vertex `panel` attribute of a non-indexed geometry of `vertexCount` vertices (STLLoader:
 *  vertex i belongs to facet ⌊i/3⌋) from its sidecar. Throws when the counts differ. */
export function expandFacetPanels(sidecar: ArrayBuffer, vertexCount: number): Float32Array {
    if (sidecar.byteLength % 2 !== 0) throw new Error(`sidecar length ${sidecar.byteLength} bytes is odd`);
    const facets = sidecar.byteLength / 2;
    if (vertexCount !== facets * 3) {
        throw new Error(`sidecar has ${facets} facets, mesh has ${vertexCount / 3}`);
    }
    const view = new DataView(sidecar);
    const panel = new Float32Array(vertexCount);
    for (let f = 0; f < facets; f++) panel.fill(view.getUint16(2 * f, true), 3 * f, 3 * f + 3);
    return panel;
}
