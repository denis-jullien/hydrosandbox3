import { describe, expect, it } from 'vitest';
import { createDefaultN8AOConfiguration } from './ao/n8ao/math';
import { AO_MASK_TOLERANCE, applyN8AOSettings, aoApply, aoMaskFromDepth } from './aoParams';

describe("the vessel's ambient occlusion (the boat only: the water, its reflection and the terrain excluded)", () => {
    it('the boat is the visible surface: the vessel pass saw it at the scene depth', () => {
        expect(aoMaskFromDepth(-12, -12, 0.98)).toBe(1);
        expect(aoMaskFromDepth(-12 * (1 + AO_MASK_TOLERANCE * 0.5), -12, 0.98)).toBe(1);   // the two passes' rounding
    });
    it('something in front of the boat (the water over a foil, a spray drop): no AO, at any height — no seam at the sea', () => {
        expect(aoMaskFromDepth(-11.9, -12, 0.98)).toBe(0);
        expect(aoMaskFromDepth(-12 * (1 - AO_MASK_TOLERANCE * 2), -12, 0.98)).toBe(0);
    });
    it('no boat at the pixel (the vessel pass cleared to depth 1): none, even where the sky is at depth 1 too', () => {
        expect(aoMaskFromDepth(-1e5, -1e5, 1)).toBe(0);
    });
    it('the blend: mask 0 keeps the colour, mask 1 multiplies by the AO', () => {
        expect(aoApply(0.8, 0.5, 0)).toBeCloseTo(0.8, 12);
        expect(aoApply(0.8, 0.5, 1)).toBeCloseTo(0.4, 12);
    });
});

describe('the N8AO settings', () => {
    it('half resolution with depth-aware upsampling; the AO factor alone, linear (the pipeline blends it under the mask)', () => {
        const c = createDefaultN8AOConfiguration();
        applyN8AOSettings(c);
        expect(c.halfRes).toBe(true);
        expect(c.depthAwareUpsampling).toBe(true);
        expect(c.renderMode).toBe(1);                // "AO": the factor, not the composite
        expect(c.gammaCorrection).toBe(false);       // HDR linear, before the tone mapping
        expect(c.screenSpaceRadius).toBe(false);     // metres: the boat's creases
    });
    it('no transparency passes, no accumulation (the camera follows the boat: every frame moves)', () => {
        const c = createDefaultN8AOConfiguration();
        applyN8AOSettings(c);
        expect(c.transparencyAware).toBe(false);
        expect(c.accumulate).toBe(false);
    });
});
