import { describe, expect, it } from 'vitest';
import { decimalsFor, drawableRange, latestIndex, tickLabels } from './chartFormat';

describe('tick labels', () => {
    it('as many decimals as the tick spacing needs', () => {
        expect(decimalsFor(5)).toBe(0);
        expect(decimalsFor(2.5)).toBe(1);
        expect(decimalsFor(0.25)).toBe(2);
        expect(decimalsFor(0.05)).toBe(2);
        expect(decimalsFor(1e-7)).toBe(7);
        expect(decimalsFor(2.5e-5)).toBe(6);
        expect(decimalsFor(0)).toBe(0);
    });

    it('0.05 m apart: 0.20 m, 0.25 m, … (one decimal printed 0.3 m, 0.3 m, 0.2 m)', () => {
        expect(tickLabels([0.2, 0.25, 0.3, 0.35], 0.05, 'm')).toEqual(['0.20 m', '0.25 m', '0.30 m', '0.35 m']);
    });

    it('labels stay distinct for tiny and huge spacings and negative values', () => {
        for (const incr of [1e-4, 0.002, 0.25, 5, 2500]) {
            const splits = [-2, -1, 0, 1, 2].map((k) => k * incr);
            const labels = tickLabels(splits, incr, 'deg');
            expect(new Set(labels).size, `incr ${incr}: ${labels}`).toBe(labels.length);
        }
    });

    it('never -0, no unit when there is none, nothing for a missing tick', () => {
        expect(tickLabels([-0.00001, 0.05], 0.05, 'm')).toEqual(['0.00 m', '0.05 m']);
        expect(tickLabels([1, 2], 1, '')).toEqual(['1', '2']);
        expect(tickLabels([null, 1], 1, 'N')).toEqual(['', '1 N']);
    });
});

describe("the legend's sample off the plot", () => {
    it('the latest sample, or none before the first', () => {
        expect(latestIndex([[0, 1, 2], [5, 6, 7]])).toBe(2);
        expect(latestIndex([[], []])).toBe(-1);
        expect(latestIndex([])).toBe(-1);
    });
});

describe('drawable range', () => {
    it('a range with width stays; a range of no width gets a width about its middle', () => {
        expect(drawableRange([0.9, 1.1])).toEqual([0.9, 1.1]);
        const [min, max] = drawableRange([1, 1]);
        expect(min).toBeCloseTo(1 - 1e-5, 10);
        expect(max).toBeCloseTo(1 + 1e-5, 10);
        const [low, high] = drawableRange([-2, -2]);
        expect(high).toBeGreaterThan(low);
    });
});
