// @vitest-environment happy-dom
// Chart reports a zoom only when the person zooms: a data or range update of the component does not
// call onZoom (fcs-webgui bd78d3b called it for each update, in one task with no end, Task 12).
// The fake uPlot commits as uPlot does: in a microtask, or at once inside `batch`; the commit
// fires the setScale hook.
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

type Hook = (chart: FakePlot) => void;
interface Options { hooks: { setScale: Hook[]; ready?: Hook[] } }

class FakePlot {
    static last: FakePlot | null = null;
    root = document.createElement('div');
    cursor = { left: -10 };
    scales: { x: { min: number | null; max: number | null } } = { x: { min: null, max: null } };
    data: number[][];
    /** Each range given to setScale (uPlot loops with no end on a zero width). */
    scaleCalls: [number, number][] = [];
    private queued = false;
    private inBatch = false;
    private next: [number, number] | null = null;

    constructor(private opts: Options, data: number[][], el: HTMLElement) {
        this.data = data;
        el.appendChild(this.root);
        FakePlot.last = this;
    }
    setData(data: number[][]) {
        this.data = data;
        const t = data[0];
        this.next = t.length ? [t[0], t[t.length - 1]] : null; // auto x range: the data extent
        this.commit();
    }
    setScale(_key: string, range: { min: number; max: number }) {
        this.scaleCalls.push([range.min, range.max]);
        this.next = [range.min, range.max];
        this.commit();
    }
    batch(fn: (chart: FakePlot) => void) {
        this.inBatch = true;
        try { fn(this); } finally { this.inBatch = false; }
        this.flush();
    }
    setLegend() {}
    setSize() {}
    destroy() {}
    private commit() {
        if (this.inBatch || this.queued) return;
        this.queued = true;
        queueMicrotask(() => this.flush());
    }
    private flush() {
        this.queued = false;
        if (!this.next) return;
        this.scales.x = { min: this.next[0], max: this.next[1] };
        this.next = null;
        this.opts.hooks.setScale.forEach((hook) => hook(this));
    }
}

vi.mock('uplot', () => ({ default: FakePlot }));
vi.mock('uplot/dist/uPlot.min.css', () => ({}));

const { default: Chart } = await import('./Chart.svelte');

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

function render(xRange: [number, number] = [0, 10]) {
    const onZoom = vi.fn();
    const props = $state({
        data: [[1, 2, 3], [0, 0, 0]] as [number[], ...(number | null)[][]],
        xRange,
    });
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(Chart, {
        target,
        props: {
            get data() { return props.data; },
            get xRange() { return props.xRange; },
            series: [{ label: 'h' }], syncKey: 'test', live: true, onZoom,
        },
    });
    flushSync();
    return { props, onZoom, destroy: () => { unmount(c); target.remove(); } };
}

describe('Chart', () => {
    it('a data and range update does not call onZoom', async () => {
        const t = render();
        await new Promise((resolve) => setTimeout(resolve, 150)); // after the guard of the creation
        t.onZoom.mockClear();
        t.props.data = [[1, 2, 3, 4], [0, 0, 0, 0]];
        t.props.xRange = [1, 11];
        flushSync();
        await settle();
        expect(t.onZoom).not.toHaveBeenCalled();
        expect(FakePlot.last!.scales.x).toEqual({ min: 1, max: 11 });
        t.destroy();
    });

    it('a zoom of the person (a setScale of uPlot itself) still calls onZoom', async () => {
        const t = render();
        await new Promise((resolve) => setTimeout(resolve, 150));
        t.onZoom.mockClear();
        FakePlot.last!.setScale('x', { min: 2, max: 3 });
        await settle();
        expect(t.onZoom).toHaveBeenCalledTimes(1);
        expect(t.onZoom).toHaveBeenCalledWith([2, 3]);
        t.destroy();
    });

    it('a range of zero width (a pick, a zoom, one row) never reaches setScale', async () => {
        const t = render([2, 2]);
        expect(FakePlot.last!.scaleCalls).toEqual([]);
        t.props.data = [[2], [0]];
        t.props.xRange = [3, 3];
        flushSync();
        await settle();
        expect(FakePlot.last!.scaleCalls).toEqual([]);
        t.props.xRange = [1, 3];
        flushSync();
        await settle();
        expect(FakePlot.last!.scaleCalls).toEqual([[1, 3]]);
        t.destroy();
    });
});
