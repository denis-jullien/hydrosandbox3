import { describe, expect, it } from 'vitest';
import { FRAME_CAPS, createFrameLimiter, parseFrameCap } from './frameCap';

/** How many of `seconds` of display frames at `hz` (rAF times with a little jitter) the limiter runs. */
function run(hz: number, cap: number, seconds = 2): number {
    const limit = createFrameLimiter();
    let n = 0;
    for (let k = 0; k < hz * seconds; k++) if (limit((k * 1000) / hz + ((k * 7919) % 5) * 0.05, cap)) n++;
    return n;
}

describe('the frame-rate cap', () => {
    it('on a 144 Hz display: 60 → 60 frames a second, 30 → 30, unlimited → every frame', () => {
        expect(Math.abs(run(144, 60) - 120)).toBeLessThanOrEqual(1);
        expect(Math.abs(run(144, 30) - 60)).toBeLessThanOrEqual(1);
        expect(run(144, 0)).toBe(288);
    });
    it('on a 60 Hz display a 60 cap keeps every frame despite the rAF jitter, 30 every other one', () => {
        expect(run(60, 60)).toBe(120);
        expect(Math.abs(run(60, 30) - 60)).toBeLessThanOrEqual(1);
    });
    it('after a stall (a hidden tab) it runs at once and does not burst to catch up', () => {
        const limit = createFrameLimiter();
        expect(limit(0, 60)).toBe(true);
        expect(limit(5000, 60)).toBe(true);
        expect(limit(5007, 60)).toBe(false);
        expect(limit(5014, 60)).toBe(false);
        expect(limit(5021, 60)).toBe(true);
    });
    it('the saved choice: 30, 60 or unlimited (0); anything else is the 60 default', () => {
        expect(FRAME_CAPS).toEqual([30, 60, 0]);
        expect(parseFrameCap('30')).toBe(30);
        expect(parseFrameCap('0')).toBe(0);
        expect(parseFrameCap(null)).toBe(60);
        expect(parseFrameCap('144')).toBe(60);
    });
});
