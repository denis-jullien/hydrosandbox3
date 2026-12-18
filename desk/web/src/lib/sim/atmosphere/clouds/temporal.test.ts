import { describe, expect, it } from 'vitest';
import { HISTORY_BLEND_MIN, MARCHED_WEIGHT, bayerJitter, bayerSubpixel, historyBlend, jitterFrame, marchedPixel } from './temporal';

describe('Bayer temporal upscale', () => {
    it('visits each of the 16 sub-pixels once per 16 frames, starting at (0, 0)', () => {
        const seen = new Set<number>();
        for (let f = 0; f < 16; f++) {
            const [x, y] = bayerSubpixel(f);
            seen.add(y * 4 + x);
        }
        expect(seen.size).toBe(16);
        expect(bayerSubpixel(0)).toEqual([0, 0]);
        expect(bayerSubpixel(17)).toEqual(bayerSubpixel(1));
    });
    it('jitters to the sub-pixel centre, centred over a cycle', () => {
        let sx = 0, sy = 0;
        for (let f = 0; f < 16; f++) {
            const [x, y] = bayerJitter(f);
            expect(x).toBeGreaterThan(0);
            expect(x).toBeLessThan(1);
            sx += x;
            sy += y;
        }
        expect(sx / 16).toBeCloseTo(0.5, 9);
        expect(sy / 16).toBeCloseTo(0.5, 9);
    });
});

describe('jitterFrame', () => {
    it('wraps the frame counter (float32 jitter stays fine over long sessions) without breaking the Bayer order', () => {
        const f = 60 * 3600 * 5 + 7;   // five hours at 60 fps
        expect(jitterFrame(f)).toBeLessThan(1024);
        expect(bayerSubpixel(jitterFrame(f))).toEqual(bayerSubpixel(f));
    });
    // The clip box comes from this frame's quarter-res texels, which jump where a cloud meets the terrain
    // (the marched sub-pixel lands on either): snapping the history to it made those pixels flicker.
    it('the history moves a quarter of the way to its clipped value when just outside the box, snaps when far out', () => {
        expect(HISTORY_BLEND_MIN).toBe(0.25);
        expect(historyBlend(1)).toBeCloseTo(0.25, 12);                     // at the box: the jitter, damped 4×
        expect(historyBlend(1.5)).toBeCloseTo(0.5, 12);
        expect(historyBlend(2.5)).toBe(1);                                 // far out: a real change, no ghost
        expect(historyBlend(10)).toBe(1);
        for (let m = 1; m < 3; m += 0.1) expect(historyBlend(m + 0.1)).toBeGreaterThanOrEqual(historyBlend(m));
        expect(historyBlend(2, 1)).toBe(1);                                // min 1: the previous snap
    });
    // The march starts at a per-frame offset (it hides the fixed steps' banding) that only averages out
    // over frames: taking the pixel's new sample outright showed it as flicker on thin clouds.
    it('the pixel marched this frame averages its new sample into its history (the start jitter averages out)', () => {
        expect(MARCHED_WEIGHT).toBe(0.5);
        expect(marchedPixel(0.2, 0.6, true)).toBeCloseTo(0.4, 12);
        expect(marchedPixel(0.2, 0.6, false)).toBe(0.6);                   // no history: the new sample
        // Samples jittering ±0.1 around 0.5: the averaged value swings far less than the samples.
        let v = 0.5, lo = 1, hi = 0;
        for (let i = 0; i < 64; i++) { v = marchedPixel(v, 0.5 + (i % 2 ? 0.1 : -0.1), true); if (i > 16) { lo = Math.min(lo, v); hi = Math.max(hi, v); } }
        expect(hi - lo).toBeLessThan(0.2 * 0.6);
    });
});

