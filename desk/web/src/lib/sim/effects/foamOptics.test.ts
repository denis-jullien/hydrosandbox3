import { describe, expect, it } from 'vitest';
import { FOAM_ALBEDO_FRESH, FOAM_ALBEDO_RESIDUAL, FOAM_TINT, foamAlbedo } from './foamOptics';

describe('foamAlbedo', () => {
    it('fresh dense foam reflects ≈ 0.5, residual lace ≈ 0.05 (Koepke 1984, Whitlock 1982)', () => {
        expect(foamAlbedo(1)).toBeCloseTo(FOAM_ALBEDO_FRESH, 9);
        expect(foamAlbedo(0)).toBeCloseTo(FOAM_ALBEDO_RESIDUAL, 9);
        expect(FOAM_ALBEDO_FRESH).toBeLessThanOrEqual(0.55);
    });
    it('falls monotonically as the foam decays', () => {
        expect(foamAlbedo(0.6)).toBeGreaterThan(foamAlbedo(0.3));
    });
});

describe('FOAM_TINT', () => {
    it('is very slightly cyan-white (Kokhanovsky / Dierssen: R 0.30, G 0.33, B 0.35 relative), never neutral', () => {
        const [r, g, b] = FOAM_TINT;
        expect(b).toBeGreaterThan(g);
        expect(g).toBeGreaterThan(r);
        expect(r).toBeGreaterThan(0.8);
    });
});
