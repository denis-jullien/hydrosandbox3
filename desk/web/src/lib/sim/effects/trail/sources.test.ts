import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { BREAK_RATE, MAX_STRUT_STAMPS, TRAIL_SPECS } from './params';
import {
    breakingRate, breaksFrom, bubbleStamp, bubbleWidth, fineTrailOffset, furrowStrength, furrowWidth, landedBubbles, landingDeposits, packStruts,
    runupHeight, streakLength, trailOrigin, trailResumed, washStrength,
} from './sources';

describe('strut stamps', () => {
    it('the furrow is 20–50 cm wide with thickness × speed, none at rest', () => {
        expect(furrowWidth(0.012, 8)).toBeCloseTo(0.2 + (2 * 0.012 * 8) / 5, 9);
        expect(furrowWidth(0.2, 15)).toBe(0.5);
        expect(furrowWidth(0.001, 1)).toBeCloseTo(0.2, 3);                // ≈ the 20 cm floor
        expect(furrowStrength(0)).toBe(0);
        expect(furrowStrength(8)).toBe(1);
    });
    it('the bubble streak: narrow, the same whether the part sprays or not, short (core ≈ 1.8 m, streak ≈ 5 m at 6 m/s)', () => {
        expect(bubbleWidth(0.012)).toBeCloseTo(0.042, 9);
        expect(bubbleStamp(8)).toBe(1);
        expect(bubbleStamp(2)).toBeCloseTo(0.5, 9);
        expect(streakLength(6, 0.6)).toBeCloseTo(1.84, 2);      // the bright core (B > 0.6)
        expect(streakLength(6, 0.25)).toBeCloseTo(4.99, 2);     // the visible streak (B > 0.25)
        expect(streakLength(0, 0.25)).toBe(0);                  // at rest: no streak (log 0 made it NaN)
    });
    it('packs ≤ 8 struts window-relative; none → 0', () => {
        const s = { point: new Vector3(10, 0, 5), prev: new Vector3(9.9, 0, 5), thickness: 0.012, flowSpeed: 8, chord: 0.1, chordDir: new Vector3(1, 0, 0) };
        const out = new Float32Array(8 * MAX_STRUT_STAMPS);
        expect(packStruts([], [0, 0], out)).toBe(0);
        expect(packStruts(Array(12).fill(s), [8, 4], out)).toBe(MAX_STRUT_STAMPS);
        // trailing edge = point + chordDir·chord/2
        expect([...out.slice(0, 4)].map((v) => +v.toFixed(4))).toEqual([1.95, 1, 2.05, 1]);
        expect(out[4]).toBeCloseTo(furrowWidth(0.012, 8) / 4, 6);                       // σ_T = W/4
        expect(out[5]).toBe(1);
        expect(out[6]).toBeCloseTo(bubbleWidth(0.012) / 4, 6);
        expect(out[7]).toBe(bubbleStamp(8));                                            // s_B, no spray factor
    });
});

describe('other sources', () => {
    it('hull wash grows with speed; breaking starts at a fold of 0.3', () => {
        expect(washStrength(1.5)).toBeCloseTo(0.5, 9);
        expect(washStrength(6)).toBe(1);
        expect(breakingRate(0.25)).toBe(0);
        expect(breakingRate(0.5)).toBeCloseTo(BREAK_RATE * 0.2, 9);
    });
    it('landings: bubbles 0.3 / kg / m² and ripples, no foam (spray leaves no lasting white)', () => {
        const d = landingDeposits(0.01, 0.05);
        expect(d.bubbles).toBeCloseTo((0.3 * 0.01) / 0.0025, 9);
        expect(d.ripple).toBeCloseTo((9 * 0.01) / 0.0025, 9);
        expect('foam' in d).toBe(false);
    });
    it('landings raise the bubbles at most to 0.45 (below the white core); a streak above it is kept', () => {
        expect(landedBubbles(0, 10)).toBe(0.45);
        expect(landedBubbles(0.1, 0.2)).toBeCloseTo(0.3, 12);
        expect(landedBubbles(0.9, 1)).toBe(0.9);
    });
    it("breaking foam reads the broad band only: the strut band's splash rings are not breaking crests", () => {
        expect(breaksFrom('broad')).toBe(true);
        expect(breaksFrom('strut')).toBe(false);
    });
    it('run-up: half a chord at speed, U²/2g slow', () => {
        expect(runupHeight(8, 0.1)).toBeCloseTo(0.05, 9);
        expect(runupHeight(0.5, 0.1)).toBeCloseTo(0.25 / 19.62, 9);
    });
});

describe('window', () => {
    it('High uses the 1024² at 7.5 cm grid (performance ruling)', () => {
        expect(TRAIL_SPECS.high).toEqual({ n: 1024, dx: 0.075, furrow: true });
    });
    it('the boat a quarter from the forward edge (integer cells)', () => {
        const spec = TRAIL_SPECS.high, L = spec.n * spec.dx;
        const [ox, oz] = trailOrigin(100, 50, 1, 0, spec);
        expect(ox).toBe(Math.floor((100 - 0.25 * L) / spec.dx) - spec.n / 2);
        expect(oz).toBe(Math.floor(50 / spec.dx) - spec.n / 2);
    });
    it('the fine tile lookup offset is exact 100 km out (Review Focus 3)', () => {
        const spec = TRAIL_SPECS.high, L = spec.n * spec.dx, x = 100003.456789;
        const [u] = fineTrailOffset(x, 0, spec);
        expect(Math.abs(u - (x - Math.floor(x / L) * L))).toBeLessThan(1e-4);
    });
    it('back from level 0 the grid restarts (Review Focus 2)', () => {
        expect(trailResumed(0, 1)).toBe(true);
        expect(trailResumed(1, 1)).toBe(false);
        expect(trailResumed(1, 0)).toBe(false);
    });
});
