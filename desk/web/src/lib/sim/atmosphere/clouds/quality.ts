// Takram's cloud quality presets (qualityPresets.ts), minus the deferred features (light shafts,
// haze), mapped onto our Low / Medium / High.

import type { QualityLevel } from '$lib/sim/stores/renderQuality';

export interface CloudsQuality {
    shapeDetail: boolean;
    turbulence: boolean;
    /** Sun/sky light evaluated per sample (else interpolated between the layer bottom and top). */
    accurateSunSkyLight: boolean;
    multiScatteringOctaves: number;
    maxIterationCount: number;
    minStepSize: number;
    maxStepSize: number;
    maxRayDistance: number;
    perspectiveStepScale: number;
    minDensity: number;
    minExtinction: number;
    minTransmittance: number;
    maxIterationCountToSun: number;
    maxIterationCountToGround: number;
    minSecondaryStepSize: number;
    secondaryStepScale: number;
    /** PCF taps on the beer shadow map near the horizon (1 = none). */
    shadowSampleCount: number;
    /** takram light shafts (shadow length); expensive — High only. */
    lightShafts: boolean;
    maxShadowLengthIterationCount: number;
    minShadowLengthStepSize: number;
    maxShadowLengthRayDistance: number;
    shadow: {
        mapSize: number;
        maxIterationCount: number;
        minStepSize: number;
        maxStepSize: number;
        minDensity: number;
        minExtinction: number;
        minTransmittance: number;
    };
}

const HIGH: CloudsQuality = {
    shapeDetail: true,
    turbulence: true,
    accurateSunSkyLight: true,
    multiScatteringOctaves: 8,
    maxIterationCount: 500,
    minStepSize: 50,
    maxStepSize: 1000,
    maxRayDistance: 2e5,
    perspectiveStepScale: 1.01,
    minDensity: 1e-5,
    minExtinction: 1e-5,
    minTransmittance: 1e-2,
    maxIterationCountToSun: 2,
    maxIterationCountToGround: 3,
    minSecondaryStepSize: 100,
    secondaryStepScale: 2,
    shadowSampleCount: 8,
    lightShafts: true,
    maxShadowLengthIterationCount: 500,
    minShadowLengthStepSize: 50,
    // takram: 2e5. Light shafts remove all scattering along the shadowed stretch (shadowed air is
    // still sky-lit in reality); tens of km of it near the horizon turned sky gaps black.
    maxShadowLengthRayDistance: 1e4,
    shadow: { mapSize: 512, maxIterationCount: 50, minStepSize: 100, maxStepSize: 1000, minDensity: 1e-5, minExtinction: 1e-5, minTransmittance: 1e-4 },
};

const MEDIUM: CloudsQuality = {
    ...HIGH,
    turbulence: false,
    accurateSunSkyLight: false,
    lightShafts: false,
    minDensity: 1e-4,
    minExtinction: 1e-4,
    maxIterationCountToSun: 2,
    maxIterationCountToGround: 1,
    shadow: { ...HIGH.shadow, minDensity: 1e-4, minExtinction: 1e-4, mapSize: 256 },
};

const LOW: CloudsQuality = {
    ...HIGH,
    shapeDetail: false,
    lightShafts: false,
    turbulence: false,
    accurateSunSkyLight: false,
    maxIterationCount: 200,
    minStepSize: 100,
    maxRayDistance: 1e5,
    minDensity: 1e-4,
    minExtinction: 1e-4,
    minTransmittance: 1e-1,
    maxIterationCountToGround: 0,
    maxIterationCountToSun: 1,
    shadowSampleCount: 1,
    shadow: { ...HIGH.shadow, maxIterationCount: 25, minDensity: 1e-4, minExtinction: 1e-4, minTransmittance: 1e-2, mapSize: 256 },
};

/** The environment cube's march (6 × 64² rays, refreshed about once a second). */
export const ENVIRONMENT_QUALITY: CloudsQuality = {
    ...LOW,
    maxIterationCount: 128,
    minStepSize: 150,
    maxIterationCountToSun: 1,
    shadowSampleCount: 1,
    lightShafts: false,
};

const LEVELS: Record<QualityLevel, CloudsQuality> = { low: LOW, medium: MEDIUM, high: HIGH };

export const cloudsQuality = (level: QualityLevel): CloudsQuality => LEVELS[level];
