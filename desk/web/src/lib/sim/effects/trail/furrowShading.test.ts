import { describe, expect, it } from 'vitest';
import { DataTexture } from 'three';
import { float, texture, vec2, vec4 } from 'three/tsl';
import {
    FURROW_SCALES, S_FURROW, alpha2FromVariance, capillaryPhaseSpeed, furrowRippleNode, furrowVariance,
    normalMapSlopeRms, resolvedFraction,
} from './furrowShading';

describe('the furrow shading (spec §1)', () => {
    it('a scale is drawn while it spans ≥ 4 pixels, roughness at ≤ 2', () => {
        expect(resolvedFraction(0.04, 0.005)).toBe(1);
        expect(resolvedFraction(0.04, 0.01)).toBe(1);          // 4 px per wavelength
        expect(resolvedFraction(0.04, 0.02)).toBe(0);          // 2 px
        const mid = resolvedFraction(0.04, 0.015);
        expect(mid).toBeGreaterThan(0);
        expect(mid).toBeLessThan(1);
    });
    it('conserves the slope variance across the switch: drawn + unresolved = S²·T at any distance', () => {
        for (const fp of [0.001, 0.01, 0.015, 0.03, 0.1, 1]) {
            const v = furrowVariance(0.7, fp);
            expect(v.drawn + v.unresolved).toBeCloseTo(S_FURROW * S_FURROW * 0.7, 12);
        }
        expect(furrowVariance(0.7, 0.001).unresolved).toBeCloseTo(0, 12);    // near: all drawn
        expect(furrowVariance(0.7, 1).drawn).toBeCloseTo(0, 12);             // far: all roughness
    });
    it('no trail, no change (Review Focus 1)', () => {
        expect(furrowVariance(0, 0.01)).toEqual({ drawn: 0, unresolved: 0 });
    });
    it('α² ≈ 2σ² (a Gaussian slope distribution)', () => {
        expect(alpha2FromVariance(0.02)).toBeCloseTo(0.04, 12);
    });
    it('the two scales and their capillary-gravity phase speeds (0.27 and 0.44 m/s)', () => {
        expect(FURROW_SCALES).toEqual([0.04, 0.12]);
        expect(capillaryPhaseSpeed(0.04)).toBeCloseTo(0.272, 3);
        expect(capillaryPhaseSpeed(0.12)).toBeCloseTo(0.437, 3);
    });
    it("the normal map's xy RMS (the drawn ripples' normaliser): 0 flat, the tilt when uniform", () => {
        expect(normalMapSlopeRms(new Uint8Array([128, 128, 255, 255, 128, 128, 255, 255]))).toBeCloseTo(0, 2);
        const tilt = Math.round((0.2 * 0.5 + 0.5) * 255);
        expect(normalMapSlopeRms(new Uint8Array([tilt, 128, 250, 255]))).toBeCloseTo(0.2 / Math.SQRT2, 2);
    });
    // Final review minor: through the mipmaps a scale lost ~25–30 % of its variance at 2–4 px per
    // wavelength while r = 1 counted it drawn; the r-switch handles the aliasing, so level 0.
    it('samples the ripple texture at mip level 0 (four reads: two per scale)', () => {
        const levels: number[] = [];
        const tex = { sample: () => ({ level: (l: number) => { levels.push(l); return vec4(0.5, 0.5, 1, 1); } }) };
        furrowRippleNode(tex, vec2(0, 0), float(0), float(0.5), float(0.01), 0.1);
        expect(levels).toEqual([0, 0, 0, 0]);
    });
    it('builds the TSL pair (slope, unresolved) from a texture node', () => {
        const tex = texture(new DataTexture(new Uint8Array(4), 1, 1));
        const n = furrowRippleNode(tex, vec2(0, 0), float(0), float(0.5), float(0.01), 0.1);
        expect(n.slope).toBeTruthy();
        expect(n.unresolved).toBeTruthy();
    });
});
