// Takram cloud layers (CloudLayers.ts / uniforms.ts of @takram/three-clouds, MIT): four layers read
// from the local-weather texture's r, g, b, a channels, and the per-frame values the shaders use.
// Heights are metres above the atmosphere's bottom sphere (≈ sea level).

import type { CloudPreset } from '$lib/sim/clouds/params';
import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export interface DensityProfile { expTerm: number; exponent: number; linearTerm: number; constantTerm: number }
export interface CloudLayer {
    altitude: number;
    height: number;
    densityScale: number;
    shapeAmount: number;
    shapeDetailAmount: number;
    weatherExponent: number;
    shapeAlteringBias: number;
    coverageFilterWidth: number;
    densityProfile: DensityProfile;
    shadow: boolean;
}

const BASE: CloudLayer = {
    altitude: 0, height: 0, densityScale: 0.2, shapeAmount: 1, shapeDetailAmount: 1, weatherExponent: 1,
    shapeAlteringBias: 0.35, coverageFilterWidth: 0.6,
    densityProfile: { expTerm: 0, exponent: 0, linearTerm: 0.75, constantTerm: 0.25 }, shadow: false,
};

export const layer = (o: Partial<CloudLayer> = {}): CloudLayer =>
    ({ ...BASE, ...o, densityProfile: { ...BASE.densityProfile, ...o.densityProfile } });

const EMPTY = layer({ densityScale: 0 });

/** Takram's CloudLayers.DEFAULT: two shadow-casting cumulus layers and a thin high layer. */
export const DEFAULT_LAYERS: readonly CloudLayer[] = [
    layer({ altitude: 750, height: 650, shadow: true }),
    layer({ altitude: 1000, height: 1200, shadow: true }),
    layer({ altitude: 7500, height: 500, densityScale: 0.003, shapeAmount: 0.4, shapeDetailAmount: 0, coverageFilterWidth: 0.5 }),
    EMPTY,
];

const PRESET_LAYERS: Record<CloudPreset, readonly boolean[]> = {
    clear: [false, false, false],
    cumulus: [true, true, false],
    'cumulus-cirrus': [true, true, true],
    cirrus: [false, false, true],
};

/** Our cloud presets over takram's layers; unused layers are empty (height 0, density 0). */
export function presetLayers(preset: CloudPreset): CloudLayer[] {
    const on = PRESET_LAYERS[preset];
    return DEFAULT_LAYERS.map((l, i) => (on[i] ? l : EMPTY));
}

export const cloudsEnabled = (preset: CloudPreset): boolean => preset !== 'clear';

export interface CloudsSettings {
    preset: CloudPreset;
    coverage: number;
    quality: QualityLevel;
    /** Unit wind direction in world space (x = E, y = U, z = −N). */
    windDirWorld: [number, number, number];
    windSpeed: number;
}

type V3 = [number, number, number];
type V4 = [number, number, number, number];

/** Gaps between the layers' height ranges (up to 3; takram's packIntervalHeights); unused [0, 0]. */
export function intervalHeights(layers: readonly CloudLayer[]): { min: V3; max: V3 } {
    const entries = layers.flatMap((l) => [{ value: l.altitude, flag: 0 }, { value: l.altitude + l.height, flag: 1 }]);
    entries.sort((a, b) => (a.value !== b.value ? a.value - b.value : a.flag - b.flag));
    const min: V3 = [0, 0, 0];
    const max: V3 = [0, 0, 0];
    let n = 0;
    let balance = 0;
    entries.forEach((e, i) => {
        if (balance === 0 && i > 0 && n < 3) {
            min[n] = entries[i - 1].value;
            max[n] = e.value;
            n++;
        }
        balance += e.flag === 0 ? 1 : -1;
    });
    return { min, max };
}

export interface LayerUniformValues {
    minLayerHeights: V4;
    maxLayerHeights: V4;
    minIntervalHeights: V3;
    maxIntervalHeights: V3;
    densityScales: V4;
    shapeAmounts: V4;
    shapeDetailAmounts: V4;
    weatherExponents: V4;
    shapeAlteringBiases: V4;
    coverageFilterWidths: V4;
    expTerms: V4;
    exponents: V4;
    linearTerms: V4;
    constantTerms: V4;
    minHeight: number;
    maxHeight: number;
    shadowBottomHeight: number;
    shadowTopHeight: number;
    shadowLayerMask: V4;
}

/** takram's updateCloudLayerUniforms as plain values. */
export function layerUniformValues(layers: readonly CloudLayer[]): LayerUniformValues {
    const pack = (f: (l: CloudLayer) => number) => layers.map(f) as V4;
    const iv = intervalHeights(layers);
    let minHeight = Infinity;
    let maxHeight = 0;
    let shadowBottom = Infinity;
    let shadowTop = 0;
    for (const l of layers) {
        if (l.height <= 0) continue;
        minHeight = Math.min(minHeight, l.altitude);
        maxHeight = Math.max(maxHeight, l.altitude + l.height);
        if (l.shadow) {
            shadowBottom = Math.min(shadowBottom, l.altitude);
            shadowTop = Math.max(shadowTop, l.altitude + l.height);
        }
    }
    return {
        minLayerHeights: pack((l) => l.altitude),
        maxLayerHeights: pack((l) => l.altitude + l.height),
        minIntervalHeights: iv.min,
        maxIntervalHeights: iv.max,
        densityScales: pack((l) => l.densityScale),
        shapeAmounts: pack((l) => l.shapeAmount),
        shapeDetailAmounts: pack((l) => l.shapeDetailAmount),
        weatherExponents: pack((l) => l.weatherExponent),
        shapeAlteringBiases: pack((l) => l.shapeAlteringBias),
        coverageFilterWidths: pack((l) => l.coverageFilterWidth),
        expTerms: pack((l) => l.densityProfile.expTerm),
        exponents: pack((l) => l.densityProfile.exponent),
        linearTerms: pack((l) => l.densityProfile.linearTerm),
        constantTerms: pack((l) => l.densityProfile.constantTerm),
        minHeight: minHeight === Infinity ? 0 : minHeight,
        maxHeight,
        shadowBottomHeight: shadowBottom === Infinity ? 0 : shadowBottom,
        shadowTopHeight: shadowTop,
        shadowLayerMask: pack((l) => (l.shadow && l.height > 0 ? 1 : 0)),
    };
}
