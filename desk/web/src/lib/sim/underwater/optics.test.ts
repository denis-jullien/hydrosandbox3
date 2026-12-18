import { describe, expect, it } from 'vitest';
import { GRAZING_MAX, beerLambert, fogChannel, grazingMirror, UNDERWATER_SIGMA_SCALE, sunkHit, sunkLength, underwaterLength } from './optics';

describe('Beer–Lambert fog', () => {
    it('attenuates by exp(−σd) and in-scatters what is lost', () => {
        expect(beerLambert(0.5, 2)).toBeCloseTo(Math.exp(-1), 12);
        const T = Math.exp(-1);
        expect(fogChannel(0.8, 0.5, 2, 0.1)).toBeCloseTo(0.8 * T + (1 - T) * 0.1, 12);
        expect(fogChannel(0.8, 0.5, 0, 0.1)).toBeCloseTo(0.8, 12);
    });
    it('no light (night): distant things go dark, not grey', () => {
        expect(fogChannel(0.8, 0.5, 100, 0)).toBeLessThan(1e-9);
    });
});

describe('underwater path length', () => {
    it('a ray from below that leaves the water counts only up to the surface', () => {
        expect(underwaterLength(-2, 1, 10, 0)).toBeCloseTo(2, 12);
        expect(underwaterLength(-2, 0.5, 10, 0)).toBeCloseTo(4, 12);
    });
    it('a ray staying under water counts whole; a camera above water and a ray going down counts its submerged part', () => {
        expect(underwaterLength(-2, -1, 10, 0)).toBe(10);
        expect(underwaterLength(1, -1, 3, 0)).toBeCloseTo(2, 12);
        expect(underwaterLength(1, 1, 3, 0)).toBe(0);
    });
});

// A pixel above the waterline whose ray slipped under the water mesh (between its vertices at a grazing
// angle, or past its edge) shows what lies under the water: fogged like an underwater pixel, only for the
// water above its point along the ray. The tolerance grows with distance (the mesh's vertices sparser,
// a crest's sag between them deeper).
describe('sunk hits', () => {
    it('the visible point below the sea surface at its place: sunk; the water itself or anything above: not', () => {
        expect(sunkHit(0.01, -0.005, 400, 0)).toBe(true);           // 2 m under at 400 m: the terrain under the sea
        expect(sunkHit(0.01, -0.005, 2, 0)).toBe(false);            // the water surface (within the tolerance)
        expect(sunkHit(1.5, -0.1, 15, 0)).toBe(false);              // the water seen from above, on its surface
        expect(sunkHit(1.5, 0.1, 50, 0)).toBe(false);               // the sky
        expect(sunkHit(1.5, -0.1, 15, 0.2)).toBe(true);             // 0.2 m below a crest, near
        expect(sunkHit(1.0, -0.02, 40, 0.26)).toBe(false);          // a crest 40 m out sagging 6 cm between vertices
    });
    it('a sunk ray is wet only through the water above its point (not from the flat level)', () => {
        expect(sunkLength(1.0, -0.02, 40, 0.26)).toBeCloseTo(3, 9);  // 6 cm under at |dirY| 0.02
        expect(sunkLength(0.01, -0.005, 400, 0)).toBeCloseTo(398, 9);  // 1.99 m under
        expect(sunkLength(0, -0.005, 100, 1)).toBe(100);             // capped at the ray
    });
});

describe('the fog length on the waterline', () => {
    it('a camera at the level whose lens is under: the whole ray down is wet (it was 0: neither below nor above)', () => {
        expect(underwaterLength(0, -0.01, 300, 0)).toBe(0);             // the camera test alone
        expect(underwaterLength(0, -0.01, 300, 0, true)).toBe(300);
        expect(underwaterLength(0.02, -0.01, 300, 0, true)).toBe(300);  // in a crest above the level
        expect(underwaterLength(0.02, 0.01, 300, 0, true)).toBe(0);     // going up from there: out at once
    });
});

// A working sim to study control: the vessel must stay readable from below. The water type's own σ (the
// surface's colour) left the hull a few metres away half gone (lake: green 1/e at 7 m, red at 2 m); the
// underwater view uses a fraction of it.
describe('underwater visibility', () => {
    it('every water type at its default clarity: green 1/e ≥ 25 m, red ≥ 7 m under water', async () => {
        const { WATER_TYPES } = await import('$lib/sim/effects/waterTypes');
        for (const t of Object.values(WATER_TYPES)) {
            expect(1 / (t.sigma[1] * UNDERWATER_SIGMA_SCALE)).toBeGreaterThanOrEqual(25);
            expect(1 / (t.sigma[0] * UNDERWATER_SIGMA_SCALE)).toBeGreaterThanOrEqual(7);
        }
    });
});

// The waterline's ribbon in split shots (the user's references): just under the line the surface is seen
// edge-on from below and mirrors totally — a bright strip reflecting the underwater scene. Only at grazing
// incidence (the control study looks up at the vessel at much steeper angles, through the surface).
describe('grazing mirror from below', () => {
    // Too strong at first (the user, 2026-10-04: it hid the boat at useful angles): only within ~10° of
    // edge-on, at most GRAZING_MAX, and never where the vessel is behind (underside.ts: sky only).
    it('none under ~80° of incidence, GRAZING_MAX beyond ~86°, smooth between', () => {
        const at = (deg: number) => grazingMirror(Math.cos(deg * Math.PI / 180));
        expect(at(89)).toBeCloseTo(GRAZING_MAX, 9);
        expect(at(87)).toBeCloseTo(GRAZING_MAX, 9);
        expect(at(79)).toBe(0);
        expect(at(60)).toBe(0);                     // looking up at the board
        expect(at(83)).toBeGreaterThan(0);
        expect(at(83)).toBeLessThan(GRAZING_MAX);
        expect(GRAZING_MAX).toBeLessThan(1);
    });
});
