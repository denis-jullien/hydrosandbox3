import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { Color } from 'three';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { message, advertiseVentilation, sendVentilation } = await import('./testing/ventilationMsg');
const { STALE_AFTER_MS } = await import('$lib/sim/stores/diagnostics');
const { ventilation, airRgba, airLabels, paintPlan } = await import('./ventilation');

/** The bytes of a CSS colour in the linear values of the paint texture (paint.ts). */
const linear = (hex: string) => new Color(hex).toArray().map((c) => Math.round(c * 255));
const AMBER = linear('#facc15');
const WHITE = linear('#f8fafc');
const rgba = (m: Parameters<typeof airRgba>[0]) => Array.from(airRgba(m));

describe('airRgba: one RGBA for each strip (design 5.2)', () => {
    it('a wet unit keeps the colour of the part (alpha 0)', () => {
        expect(rgba(message([{ name: 'a', reach: 1 }]))[3]).toBe(0);
    });
    it('near: amber, also with an infinite reach', () => {
        expect(rgba(message([{ name: 'a', reach: 1.5 }]))).toEqual([...AMBER, 255]);
        expect(rgba(message([{ name: 'a', reach: Infinity }]))).toEqual([...AMBER, 255]);
    });
    it('air: white, its alpha the size of the air of each sign', () => {
        expect(rgba(message([{ name: 'a', air: 1 }]))).toEqual([...WHITE, 255]);
        expect(rgba(message([{ name: 'a', air: -0.5 }]))).toEqual([...WHITE, 128]);
    });
    it('air on a near unit: from amber to white by the size of the air, alpha 255', () => {
        const mixed = new Color('#facc15').lerp(new Color('#f8fafc'), 0.25).toArray().map((c) => Math.round(c * 255));
        expect(rgba(message([{ name: 'a', air: -0.25, reach: 2 }]))).toEqual([...mixed, 255]);
    });
    it('each strip has the colour of its unit; a strip with no unit is wet', () => {
        const m = message([{ name: 'a' }, { name: 'b', air: 1 }], { strip_unit: [1, 0, 1, 2, -1] });
        const out = rgba(m);
        expect(out).toHaveLength(20);
        expect([3, 7, 11, 15, 19].map((i) => out[i])).toEqual([255, 0, 255, 0, 0]);
    });
});

describe('airLabels', () => {
    const texts = (m: Parameters<typeof airLabels>[0]) => airLabels(m).map((l) => l.text);
    it('air names the word of the side that has the air, and the age of the message', () => {
        expect(airLabels(message([{ name: 'rudder', upper: 'port', lower: 'starboard', air: 0.4, age: 1.23 }])))
            .toEqual([{ text: 'AIR  rudder, port side  1.2 s', warn: false }]);
        expect(texts(message([{ name: 'rudder', upper: 'port', lower: 'starboard', air: -0.4, age: 1.2 }])))
            .toEqual(['AIR  rudder, starboard side  1.2 s']);
    });
    it('a start of the user keeps the side', () => {
        expect(texts(message([{ name: 'port elevator', air: 1, byUser: true, age: 1.2 }])))
            .toEqual(['AIR  port elevator, up side, started by user  1.2 s']);
    });
    it('near and no air: NEAR AIR, amber', () => {
        expect(airLabels(message([{ name: 'port elevator', reach: Infinity }])))
            .toEqual([{ text: 'NEAR AIR  port elevator tip', warn: true }]);
    });
    it('a run with no ventilation', () => {
        expect(airLabels(message([], { on: false }))).toEqual([{ text: 'ventilation off', warn: false }]);
    });
    it('one line for each unit; wet units have none; a near unit with air has only AIR', () => {
        expect(texts(message([
            { name: 'a', air: 1, age: 0.5 }, { name: 'b' }, { name: 'c', air: -1, reach: 3, age: 2 },
        ]))).toEqual(['AIR  a, up side  0.5 s', 'AIR  c, down side  2.0 s']);
    });
    it('first the air that the user started, then other air, then near air; in each the order of the message', () => {
        expect(texts(message([
            { name: 'n1', reach: 2 }, { name: 'a1', air: 1 }, { name: 'u1', air: 1, byUser: true },
            { name: 'n2', reach: 2 }, { name: 'a2', air: 1 }, { name: 'u2', air: 1, byUser: true },
        ])).map((t) => t.split(/  |,/)[1])).toEqual(['u1', 'u2', 'a1', 'a2', 'n1 tip', 'n2 tip']);
    });
});

describe('the ventilation store', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        advertiseVentilation();
    });
    afterEach(() => vi.useRealTimers());

    it('is null before a message, then has the message', () => {
        expect(get(ventilation)).toBeNull();
        sendVentilation(message([{ name: 'a', air: -0.5, reach: Infinity }]));
        expect(get(ventilation)).toMatchObject({ on: true, units: ['a'], air: [-0.5], reach: [Infinity], by_user: [false], strip_unit: [0] });
    });
    it('is null STALE_AFTER_MS after the last message', () => {
        sendVentilation(message([{ name: 'a', air: 1 }]));
        vi.advanceTimersByTime(STALE_AFTER_MS - 1);
        sendVentilation(message([{ name: 'a', air: 1 }]));
        vi.advanceTimersByTime(STALE_AFTER_MS - 1);
        expect(get(ventilation)).not.toBeNull();
        vi.advanceTimersByTime(2);
        expect(get(ventilation)).toBeNull();
    });
    it('is null after a disconnect', () => {
        sendVentilation(message([{ name: 'a', air: 1 }]));
        fakeBridge.setConnected(false);
        expect(get(ventilation)).toBeNull();
    });
    it('a message of a new epoch replaces the air', () => {
        sendVentilation(message([{ name: 'a', air: 1 }]));
        sendVentilation(message([{ name: 'a' }], { epoch: 1 }));
        expect(get(ventilation)).toMatchObject({ epoch: 1, air: [0] });
    });
    it('a message whose unit arrays do not agree in length is no message', () => {
        const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
        sendVentilation(message([{ name: 'a', air: 1 }], { upper_side: [] }));
        expect(get(ventilation)).toBeNull();
        expect(warn).toHaveBeenCalled();
        warn.mockRestore();
    });
});

describe('paintPlan: the load paint has priority', () => {
    const targets = [{ maxPanel: 1, maxRing: 7 }, { maxPanel: 5, maxRing: 11 }];
    const air = message([{ name: 'a' }, { name: 'b', air: 1 }]);
    const load = (rgba: Uint8Array | null) => ({ signal: 'cl' as const, rgba, range: 1, missing: false });
    it('with no load paint, the air paints each mesh that the strips cover', () => {
        expect(paintPlan(null, air, targets)).toEqual({ rgba: airRgba(air), modes: [1, 0] });
    });
    it('with the load paint, its colours; the air changes nothing', () => {
        const rgba = new Uint8Array(4 * 6);
        expect(paintPlan(load(rgba), air, targets)).toEqual({ rgba, modes: [1, 1] });
        expect(paintPlan(load(null), air, targets)).toEqual({ rgba: null, modes: [0, 0] });
        const rings = new Uint8Array(4 * 8);
        expect(paintPlan({ ...load(rings), signal: 'gamma' }, air, targets)).toEqual({ rgba: rings, modes: [2, 0] });
    });
    it('no message, or a message with no strips, gives the base colour and no upload', () => {
        for (const v of [null, message([], { on: false })]) {
            expect(paintPlan(null, v, targets)).toEqual({ rgba: null, modes: [0, 0] });
        }
    });
});
