// @vitest-environment happy-dom
// Chart with the real uPlot 1.6.32: one row at a whole-number time must not stop the page. Before the
// fix plotView.follow gave the x range [t, t]; uPlot then looped with no end in numAxisSplits (the step
// t + 1e-16 == t) and threw `RangeError: Invalid array length` after about 5 s here (record 5, final
// review Important 1). happy-dom has no canvas and no layout: a context that does nothing, an empty
// Path2D and a width of 400 px (with a width of 0 uPlot makes no axis splits and the fault hides).
import { describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import { createPlotView } from '$lib/workspace/plotView';

// The text width 10 px and the width 400 px: any values that give uPlot a plot area (no source).
const ctx = new Proxy({}, {
    get: (_t, key) => (key === 'measureText' ? () => ({ width: 10 }) : () => {}),
    set: () => true,
});
HTMLCanvasElement.prototype.getContext = (() => ctx) as unknown as HTMLCanvasElement['getContext'];
(globalThis as Record<string, unknown>).Path2D ??= class {
    moveTo() {} lineTo() {} rect() {} arc() {} closePath() {} bezierCurveTo() {} addPath() {}
};

Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, get: () => 400 });

const { default: Chart } = await import('./Chart.svelte');

function draw(xRange: [number, number], data: [number[], number[]] = [[2], [0]]) {
    const target = document.createElement('div');
    document.body.appendChild(target);
    const started = performance.now();
    const c = mount(Chart, {
        target,
        props: {
            data, xRange, series: [{ label: 'h', scale: 'm' }], syncKey: 'real', live: true,
            scales: { m: { auto: true } }, axes: [{ scale: 'm', label: 'm' }],
        },
    });
    flushSync();
    const ms = performance.now() - started;
    unmount(c);
    target.remove();
    return ms;
}

describe('Chart with the real uPlot', () => {
    it('one row at t = 2 s (the live range of plotView) draws at once', () => {
        const v = createPlotView();
        v.follow([2]);
        // 1000 ms: a margin over the draw (a few ms), far under the 5 s of the old loop; no source.
        expect(draw(get(v).range)).toBeLessThan(1000);
    });

    it('a range of zero width given to the chart draws at once', () => {
        expect(draw([2, 2])).toBeLessThan(1000);
    });

    // The POC at its trim, 2026-12-22: the height stays within 1e-6 m of 1 m. uPlot gave the y range [1, 1].
    it('a steady height of 1 m with small noise draws at once', () => {
        expect(draw([0, 2], [[0, 1, 2], [0.99999971, 1.00000029, 1]])).toBeLessThan(1000);
    });
});
