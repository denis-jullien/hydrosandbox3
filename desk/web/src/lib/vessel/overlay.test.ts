import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';
import { flowLattice, flowMessage } from './testing/viewFlow';
import { loadsLattice, loadsMessage } from './testing/viewLoads';
import type { ViewFlowMsg } from './vortices';

const loads = writable<ReturnType<typeof loadsMessage> | null>(null);
const scene = writable<unknown>({ vessel: { scene: { lattice: loadsLattice(['a', 'b']) } } });
const flow = writable<ViewFlowMsg | null>(null);
vi.mock('./vortices', async (original) => ({ ...(await original<object>()), viewFlow: flow }));
vi.mock('./scene', () => ({ vesselScene: scene }));
vi.mock('./viewLoads', async (original) => ({ ...(await original<object>()), viewLoads: loads }));
const { loadPaint, loadRange, loadRgba, loadValues } = await import('./overlay');
const { viewerOptions } = await import('$lib/sim/stores/viewerOptions');

const rgb = (rgba: Uint8Array, i: number) => Array.from(rgba.slice(4 * i, 4 * i + 4));
const lattice = loadsLattice(['a', 'b']);

describe('the values', () => {
    it('the size of the force of each strip per metre of its span (0.5 m)', () => {
        const m = loadsMessage(2, { force: (s) => [3 * s, 0, -4 * s] });
        expect(loadValues(lattice, m, 'force')).toEqual([0, 10, 20, 30]);
    });
    it('the lift coefficients as they are; none for a craft with no section tables', () => {
        expect(loadValues(lattice, loadsMessage(2, { cl: [0.5, -0.25, 0, 1] }), 'cl')).toEqual([0.5, -0.25, 0, 1]);
        expect(loadValues(lattice, loadsMessage(2, {}), 'cl')).toBeNull();
    });
    it('none when the message is of another craft', () => {
        expect(loadValues(lattice, loadsMessage(3, { cl: Array(6).fill(1) }), 'force')).toBeNull();
        expect(loadValues(lattice, loadsMessage(3, { cl: Array(6).fill(1) }), 'cl')).toBeNull();
    });
});

describe('the range', () => {
    it.each([[0.3, 0.5], [1, 1], [1.2, 2], [47, 50], [-6200, 10000], [20000, 20000]])('of %f is %f', (v, range) => {
        expect(loadRange([0, v, Number.NaN])).toBe(range);
    });
    it('goes up at once, and down only below 0.4 of itself', () => {
        expect(loadRange([51], 50)).toBe(100);
        expect(loadRange([49], 100)).toBe(100);
        expect(loadRange([39], 100)).toBe(50);
    });
    it('of no load is the range before, or 1', () => {
        expect(loadRange([0, 0])).toBe(1);
        expect(loadRange([0], 50)).toBe(50);
    });
});

describe('the colours (linear, opaque)', () => {
    it('a force from green over yellow to red, and red above the range', () => {
        const c = loadRgba([0, 5, 10, 20], 'force', 10);
        expect(rgb(c, 0)[1]).toBeGreaterThan(rgb(c, 0)[0]);
        expect(rgb(c, 1)[0]).toBeGreaterThan(200);
        expect(rgb(c, 1)[1]).toBeGreaterThan(150);
        expect(rgb(c, 2)[1]).toBeLessThan(20);
        expect(rgb(c, 3)).toEqual(rgb(c, 2));
        expect(rgb(c, 0)[3]).toBe(255);
    });
    it('a lift coefficient from blue (minus) over grey (0) to red (plus)', () => {
        const c = loadRgba([-1, 0, 1], 'cl', 1);
        expect(rgb(c, 0)[2]).toBe(255);
        expect(new Set(rgb(c, 1).slice(0, 3)).size).toBe(1);
        expect(rgb(c, 2)[0]).toBeGreaterThan(rgb(c, 2)[2]);
    });
    it('a value that is not a number is dark grey', () => {
        const c = rgb(loadRgba([Number.NaN], 'force', 1), 0);
        expect(new Set(c.slice(0, 3)).size).toBe(1);
        expect(c[0]).toBeLessThan(40);
    });
});

describe('the store', () => {
    beforeEach(() => loads.set(null));
    afterEach(() => { while (get(viewerOptions).overlaySignal !== null) viewerOptions.cycleOverlay(); });

    it('off: null; then the force, then the lift coefficient, each with its range', () => {
        loads.set(loadsMessage(2, { force: () => [0, 0, -30], cl: [0.1, 0.2, 0.3, 0.4] }));
        expect(get(loadPaint)).toBeNull();
        viewerOptions.cycleOverlay();
        expect(get(loadPaint)).toMatchObject({ signal: 'force', range: 100, missing: false });
        viewerOptions.cycleOverlay();
        expect(get(loadPaint)).toMatchObject({ signal: 'cl', range: 0.5, missing: false });
        viewerOptions.cycleOverlay();
        viewerOptions.cycleOverlay();
        expect(get(loadPaint)).toBeNull();
    });
    it('the third is the circulation of each ring, from the flow message', () => {
        const before = get(scene);
        scene.set({ vessel: { scene: { lattice: flowLattice } } });
        for (let i = 0; i < 3; i++) viewerOptions.cycleOverlay();
        expect(get(loadPaint)).toMatchObject({ signal: 'gamma', rgba: null, missing: false });
        flow.set(flowMessage([-1.5, 0, 1, 1, 1], []));
        const paint = get(loadPaint)!;
        expect(paint).toMatchObject({ signal: 'gamma', range: 2 });
        expect(paint.rgba!.length).toBe(4 * 5);
        expect(rgb(paint.rgba!, 0)[2]).toBeGreaterThan(rgb(paint.rgba!, 0)[0]);
        flow.set({ ...flowMessage([], []), ring_gamma: [1] });              // of another craft
        expect(get(loadPaint)!.rgba).toBeNull();
        expect(get(loadPaint)!.missing).toBe(false);
        flow.set({ ...flowMessage([], []), ring_corners: [] });            // the straight wake
        expect(get(loadPaint)).toMatchObject({ rgba: null, missing: true });
        flow.set(null);
        scene.set(before);
    });
    it('no message yet: on, with no colours; no section tables: missing', () => {
        viewerOptions.cycleOverlay();
        expect(get(loadPaint)).toMatchObject({ rgba: null, missing: false });
        viewerOptions.cycleOverlay();
        loads.set(loadsMessage(2, {}));
        expect(get(loadPaint)).toMatchObject({ signal: 'cl', rgba: null, missing: true });
    });
    it('the range is kept from one message to the next', () => {
        viewerOptions.cycleOverlay();
        const ranges: number[] = [];
        const stop = loadPaint.subscribe((p) => ranges.push(p!.range));
        for (const f of [30, 24, 15]) loads.set(loadsMessage(2, { force: () => [0, 0, f] }));
        stop();
        expect(ranges).toEqual([0, 100, 100, 50]);
    });
});
