import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { LIVE_WINDOW_MAX, LIVE_WINDOW_MIN, behindSeconds, createPlotView } from './plotView';

// What every plot shows along x (and the time window's selection).
describe('plot view', () => {
    it('live: the last window of the data, clipped to the oldest sample', () => {
        const v = createPlotView();
        v.follow([0, 10, 50]);
        expect(get(v).range).toEqual([20, 50]);
        v.follow([0, 5]);
        expect(get(v).range).toEqual([0, 5]);
    });

    // One row (the first flush after a connect, a handover to another clock) gave the range [t, t];
    // uPlot then looped with no end in its axis splits for most whole-number t (record 5: [2, 2]).
    it('one row, or equal stamps, gives a range of nonzero width that ends at the row', () => {
        const v = createPlotView();
        v.follow([2]);
        expect(get(v).range).toEqual([-28, 2]);
        v.follow([2, 2]);
        expect(get(v).range).toEqual([-28, 2]);
    });

    it('a pick or a zoom of zero width changes nothing', () => {
        const v = createPlotView();
        v.follow([0, 50]);
        v.pick([2, 2]);
        expect(get(v)).toMatchObject({ live: true, range: [20, 50] });
        v.zoom([40, 40]);
        expect(get(v)).toMatchObject({ live: true, range: [20, 50] });
        v.pick([5, 3]);
        expect(get(v)).toMatchObject({ live: true, range: [20, 50] });
    });

    it('the window sets how much', () => {
        const v = createPlotView();
        v.setWindow(10);
        v.follow([0, 50]);
        expect(get(v).range).toEqual([40, 50]);
    });

    it('a range picked on the time window stops following', () => {
        const v = createPlotView();
        v.pick([3, 7]);
        v.follow([0, 100]);
        expect(get(v)).toMatchObject({ live: false, range: [3, 7] });
    });

    it("a chart's zoom echoing the live range changes nothing; a real zoom stops following", () => {
        const v = createPlotView();
        v.follow([0, 50]);
        v.zoom([20.005, 50]);
        expect(get(v).live).toBe(true);
        v.zoom([30, 40]);
        expect(get(v)).toMatchObject({ live: false, range: [30, 40] });
    });

    it('a pan on a chart stops following; resume follows again', () => {
        const v = createPlotView();
        v.interact();
        expect(get(v).live).toBe(false);
        v.resume();
        v.follow([0, 50]);
        expect(get(v)).toMatchObject({ live: true, range: [20, 50] });
    });

    it('pause and resume are explicit (the chip, End, a double-click), idempotent', () => {
        const v = createPlotView();
        v.pause();
        v.pause();
        expect(get(v).live).toBe(false);
        v.resume();
        v.resume();
        expect(get(v).live).toBe(true);
    });
});

// Zooming used to freeze the plots in history mode (an accidental scroll over a plot did it): while live
// it now changes the window and keeps following the newest sample.
describe('live zoom', () => {
    it('changes the window and keeps following', () => {
        const v = createPlotView();
        v.follow([0, 50]);
        v.zoomLive(0.8);
        expect(get(v)).toMatchObject({ live: true, window: 24 });
        v.follow([0, 60]);
        expect(get(v).range).toEqual([36, 60]);
    });
    it('stays within its bounds', () => {
        const v = createPlotView();
        for (let i = 0; i < 60; i++) v.zoomLive(0.5);
        expect(get(v).window).toBe(LIVE_WINDOW_MIN);
        for (let i = 0; i < 60; i++) v.zoomLive(2);
        expect(get(v).window).toBe(LIVE_WINDOW_MAX);
    });
    it('does nothing in history mode (a zoom there is the chart\'s own range)', () => {
        const v = createPlotView();
        v.pick([3, 7]);
        v.zoomLive(0.5);
        expect(get(v)).toMatchObject({ live: false, window: 30, range: [3, 7] });
    });
});

describe('behindSeconds', () => {
    it('how far the shown range ends before the newest sample', () => {
        expect(behindSeconds([10, 20], [0, 5, 34.6])).toBeCloseTo(14.6);
        expect(behindSeconds([10, 40], [0, 34.6])).toBe(0);
        expect(behindSeconds([10, 20], [])).toBe(0);
    });
});
