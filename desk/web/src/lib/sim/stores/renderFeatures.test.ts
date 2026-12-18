import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { effectiveFeatures, featureDefaults, renderFeatureOverrides } from './renderFeatures';

describe('render features (spec: tiers, switches, device limits)', () => {
    it('the tier defaults', () => {
        expect(featureDefaults('low')).toEqual({ reflection: false, bloom: true, specularAA: true, traa: false, ao: false });
        expect(featureDefaults('medium')).toEqual({ reflection: true, bloom: true, specularAA: true, traa: false, ao: false });
        expect(featureDefaults('high')).toEqual({ reflection: true, bloom: true, specularAA: true, traa: true, ao: true });
    });
    it('a switch wins over the tier, both ways', () => {
        expect(effectiveFeatures('medium', { traa: true }, { mirror: true }).traa).toBe(true);
        expect(effectiveFeatures('high', { bloom: false }, { mirror: true }).bloom).toBe(false);
    });
    it('no reflection on a device that cannot mirror (Review Focus 2), whatever the switch says', () => {
        expect(effectiveFeatures('high', { reflection: true }, { mirror: false }).reflection).toBe(false);
    });
    it('the session overrides: set, then clear with null', () => {
        renderFeatureOverrides.setFeature('ao', false);
        expect(get(renderFeatureOverrides)).toEqual({ ao: false });
        renderFeatureOverrides.setFeature('ao', null);
        expect(get(renderFeatureOverrides)).toEqual({});
        renderFeatureOverrides.setFeature('bloom', false);
        renderFeatureOverrides.reset();
        expect(get(renderFeatureOverrides)).toEqual({});
    });
});
