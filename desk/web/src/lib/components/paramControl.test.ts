import { describe, expect, it } from 'vitest';
import { applyTyped, hasRange, limit, nudge, parseTyped, roundToStep, stepFor } from './paramControl';

// A parameter without a declared range had one invented (−100…100) that − / + and the typed value
// clamped to: + on a value of 400 wrote 100. Bounds now come only from the parameter.
describe('the parameter control without a declared range', () => {
    it('keeps any value: nothing clamps it', () => {
        expect(limit(400, undefined, undefined)).toBe(400);
        expect(limit(-1e4, undefined, undefined)).toBe(-1e4);
        expect(hasRange(undefined, undefined)).toBe(false);
        expect(hasRange(0, undefined)).toBe(false);
    });

    it('− / + step from the value (a tenth of its leading power of ten), never onto an invented bound', () => {
        expect(nudge(400, -1, { integer: false })).toBe(390);
        expect(nudge(400, 1, { integer: false })).toBe(410);
        expect(nudge(0.3, 1, { integer: false })).toBeCloseTo(0.31, 12);
        expect(nudge(0, 1, { integer: false })).toBeCloseTo(0.01, 12);
        expect(nudge(7, -1, { integer: true })).toBe(6);
    });
});

describe('the parameter control with a declared range', () => {
    it('clamps to it, steps by the declared step or a power of ten about a hundredth of it', () => {
        expect(hasRange(0, 4000)).toBe(true);
        expect(limit(5000, 0, 4000)).toBe(4000);
        expect(stepFor({ min: 0, max: 4000, integer: false, value: 400 })).toBe(10);
        expect(stepFor({ min: 0.05, max: 10, step: 0.05, integer: false, value: 1 })).toBe(0.05);
        expect(nudge(3995, 1, { min: 0, max: 4000, integer: false })).toBe(4000);
        expect(nudge(0.05, -1, { min: 0.05, max: 10, step: 0.05, integer: false })).toBe(0.05);
    });
});

describe('a typed value for an integer parameter', () => {
    it('rounds to a whole number', () => {
        expect(roundToStep(2.7, 1, true)).toBe(3);
    });
});

// A typed value: a decimal comma (a French or German keypad has no point) is a decimal point, not the
// end of the number (parseFloat("0,35") is 0); trailing garbage is no number.
describe('parseTyped', () => {
    it('reads a decimal comma or point, rejects garbage, rounds an integer', () => {
        expect(parseTyped('0,35', false)).toBe(0.35);
        expect(parseTyped(' 1.5 ', false)).toBe(1.5);
        expect(parseTyped('-2', true)).toBe(-2);
        expect(parseTyped('2.7', true)).toBe(3);
        for (const bad of ['0.3abc', '', '1,2,3', 'abc', '1.2.3']) expect(parseTyped(bad, false)).toBeNull();
    });
});

// Applying a typed value changes only what the parameter demands: its declared range, an integer's
// whole number, its declared step — not the decimals of a step guessed from its value (0.004 was 0).
describe('applyTyped', () => {
    it('keeps the value as typed without a declared range or step', () => {
        expect(applyTyped(0.004, { integer: false })).toBe(0.004);
        expect(applyTyped(0.125, { integer: false })).toBe(0.125);
    });
    it('clamps to a declared range, snaps to a declared step (from the minimum), rounds an integer', () => {
        expect(applyTyped(9, { max: 4, integer: false })).toBe(4);
        expect(applyTyped(0.12, { min: 0, max: 1, step: 0.05, integer: false })).toBe(0.1);
        expect(applyTyped(0.13, { min: 0, max: 1, step: 0.05, integer: false })).toBe(0.15);
        expect(applyTyped(1.12, { min: 0.1, step: 0.25, integer: false })).toBe(1.1);
        expect(applyTyped(0.36, { min: 0.1, step: 0.25, integer: false })).toBe(0.35);
        expect(applyTyped(7.4, { step: 0.5, integer: false })).toBe(7.5);
        expect(applyTyped(6.6, { integer: true })).toBe(7);
    });
});
