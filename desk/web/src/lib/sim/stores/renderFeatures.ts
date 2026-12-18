// The scene-polish effects (spec 2026-09-27-scene-polish-design.md): which run, from the render
// quality's defaults, the Graphics panel's session switches and the device's limits.
import { derived, writable } from 'svelte/store';
import { renderQuality, type QualityLevel } from './renderQuality';
import { canMirrorTerrain, deviceSampledTextures } from '$lib/sim/webgpu';

export type RenderFeature = 'reflection' | 'bloom' | 'specularAA' | 'traa' | 'ao';
export const RENDER_FEATURES: RenderFeature[] = ['reflection', 'bloom', 'specularAA', 'traa', 'ao'];
export type RenderFeatures = Record<RenderFeature, boolean>;
export type FeatureOverrides = Partial<RenderFeatures>;

const TIERS: Record<QualityLevel, RenderFeatures> = {
    low: { reflection: false, bloom: true, specularAA: true, traa: false, ao: false },
    medium: { reflection: true, bloom: true, specularAA: true, traa: false, ao: false },
    high: { reflection: true, bloom: true, specularAA: true, traa: true, ao: true },
};

export const featureDefaults = (q: QualityLevel): RenderFeatures => ({ ...TIERS[q] });

/** The tier's defaults, the switches on top; the reflection only where the water may sample the
 *  mirror's textures (18 sampled textures in its fragment stage). */
export function effectiveFeatures(q: QualityLevel, overrides: FeatureOverrides, device: { mirror: boolean }): RenderFeatures {
    const f = { ...TIERS[q], ...overrides };
    if (!device.mirror) f.reflection = false;
    return f;
}

function createOverrides() {
    const { subscribe, update, set } = writable<FeatureOverrides>({});
    return {
        subscribe,
        /** On / off for this session; null returns the feature to its tier's default. */
        setFeature(f: RenderFeature, on: boolean | null) {
            update((s) => {
                const n = { ...s };
                if (on === null) delete n[f];
                else n[f] = on;
                return n;
            });
        },
        reset: () => set({}),
    };
}
/** The Graphics panel's switches (session only). */
export const renderFeatureOverrides = createOverrides();

export const renderFeatures = derived([renderQuality, renderFeatureOverrides, deviceSampledTextures], ([q, o, t]) =>
    effectiveFeatures(q, o, { mirror: canMirrorTerrain(t) }));
