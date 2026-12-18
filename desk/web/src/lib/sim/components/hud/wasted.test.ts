import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { WASTED_DURATION, WASTED_FADE_IN, cancelWasted, triggerWasted, wastedFrame, wastedStart } from './wasted';

describe('the WASTED sequence', () => {
    afterEach(() => { cancelWasted(); vi.useRealTimers(); });
    it('grey rises over 0.8 s, holds 1.5 s, falls over 0.8 s; the word lands as the grey completes', () => {
        expect(WASTED_DURATION).toBeCloseTo(3.1, 12);
        expect(wastedFrame(0)).toEqual({ grey: 0, text: 0, dim: 0 });
        expect(wastedFrame(0.4).grey).toBeCloseTo(0.5, 12);
        expect(wastedFrame(0.4).text).toBeCloseTo(0, 12);
        expect(wastedFrame(0.8)).toMatchObject({ grey: 1, text: 1 });
        expect(wastedFrame(2)).toEqual({ grey: 1, text: 1, dim: 0 });
        expect(wastedFrame(2.7).grey).toBeCloseTo(0.5, 12);
        expect(wastedFrame(3.1)).toEqual({ grey: 0, text: 0, dim: 0 });
    });
    // Final review minor #6: grey alone left the terrain / cloud swap visible (in grey).
    it('a dark dip around the jump hides the swap: dark from 0.8 to 1.1 s, gone by 1.4 s', () => {
        expect(wastedFrame(0.5).dim).toBe(0);
        expect(wastedFrame(0.7).dim).toBeCloseTo(0.5, 12);
        expect(wastedFrame(WASTED_FADE_IN).dim).toBe(1);                // the jump's moment
        expect(wastedFrame(1.1).dim).toBe(1);
        expect(wastedFrame(1.25).dim).toBeCloseTo(0.5, 12);
        expect(wastedFrame(1.5).dim).toBe(0);
    });
    it('the jump fires once, at full grey; requests while showing are ignored; it ends after 3.1 s', () => {
        vi.useFakeTimers();
        const jump = vi.fn();
        expect(triggerWasted(jump, 0)).toBe(true);
        expect(get(wastedStart)).toBe(0);
        vi.advanceTimersByTime(WASTED_FADE_IN * 1000 - 1);
        expect(jump).not.toHaveBeenCalled();
        expect(triggerWasted(jump, 500)).toBe(false);
        vi.advanceTimersByTime(1);
        expect(jump).toHaveBeenCalledTimes(1);
        vi.advanceTimersByTime(WASTED_DURATION * 1000);
        expect(jump).toHaveBeenCalledTimes(1);
        expect(get(wastedStart)).toBeNull();
        expect(triggerWasted(jump, 4000)).toBe(true);                  // a new one after the end
    });
    it('cancelled mid-sequence (the Atmosphere sky unmounted): no jump, the overlay cleared', () => {
        vi.useFakeTimers();
        const jump = vi.fn();
        triggerWasted(jump, 0);
        vi.advanceTimersByTime(300);
        cancelWasted();
        vi.advanceTimersByTime(5000);
        expect(jump).not.toHaveBeenCalled();
        expect(get(wastedStart)).toBeNull();
    });
});
