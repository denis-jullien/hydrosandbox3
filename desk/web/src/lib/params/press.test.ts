import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ACCEL_AFTER_MS, ACCEL_FACTOR, HOLD_DELAY_MS, HOLD_PERIOD_MS, createPress } from './press';

// − / + on a touchscreen: one tap is one step whatever the device (the component feeds it pointer
// events only: a tap's emulated mouse events stepped it twice), a hold repeats, then ×10.
describe('the press controller', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it('a tap is one step', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => { steps.push(d * m); }, () => Date.now());
        p.down(1);
        p.up();
        vi.advanceTimersByTime(2000);
        expect(steps).toEqual([1]);
    });

    it('a second down while held is ignored (no double press)', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => { steps.push(d * m); }, () => Date.now());
        p.down(1);
        p.down(1);
        p.up();
        expect(steps).toEqual([1]);
    });

    it('a hold repeats every HOLD_PERIOD_MS after HOLD_DELAY_MS, ×ACCEL_FACTOR after ACCEL_AFTER_MS', () => {
        const steps: number[] = [];
        const p = createPress((d, m) => { steps.push(d * m); }, () => Date.now());
        p.down(-1);
        vi.advanceTimersByTime(HOLD_DELAY_MS + 4 * HOLD_PERIOD_MS);
        expect(steps).toEqual([-1, -1, -1, -1, -1]);
        vi.advanceTimersByTime(ACCEL_AFTER_MS);
        expect(steps.at(-1)).toBe(-ACCEL_FACTOR);
        p.up();
        const n = steps.length;
        vi.advanceTimersByTime(1000);
        expect(steps.length).toBe(n);
    });

    it('a hold stops once a step changes nothing (the end of a range); the press is then over', () => {
        let value = 0, calls = 0;
        const p = createPress((d) => {
            calls++;
            const next = Math.max(0, Math.min(value + d, 3));
            if (next === value) return false;
            value = next;
            return true;
        }, () => Date.now());
        p.down(1);
        vi.advanceTimersByTime(HOLD_DELAY_MS + 20 * HOLD_PERIOD_MS);
        expect(value).toBe(3);
        expect(calls).toBe(4);                        // 1, 2, 3, then the step that changed nothing
        p.down(-1);                                   // no release came: the other button still works
        expect(value).toBe(2);
        p.up();
    });
});

