// @vitest-environment happy-dom
// The paint of the Robot: the air of /fcs/plant/ventilation, and the load paint above it. The 3D
// parts are stubs: only the calls of the paint are read.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { writable } from 'svelte/store';

const painted = vi.hoisted(() => ({ colours: [] as number[][], modes: [] as number[] }));
const load = writable<unknown>(null);
vi.mock('$lib/vessel/overlay', () => ({ loadPaint: load }));
vi.mock('@threlte/core', () => ({ T: () => {}, useTask: () => {} }));
vi.mock('$lib/vessel/LinkOverlays.svelte', () => ({ default: () => {} }));
vi.mock('$lib/vessel/VortexLayer.svelte', () => ({ default: () => {} }));
vi.mock('$lib/vessel/paint', () => ({
    PanelPaint: class {
        paint() { return { set: (mode: number) => painted.modes.push(mode) }; }
        setColours(rgba: Uint8Array) { painted.colours.push(Array.from(rgba)); }
        dispose() {}
    },
}));
vi.mock('$lib/vessel/scene', () => ({
    FOIL_COLOUR: '#000000', FLAP_COLOUR: '#000000',
    vesselScene: writable({ vessel: { root: {}, links: {}, painted: [{ mesh: {}, joint: '', flap: false, maxPanel: 0, maxRing: 0 }] } }),
}));
vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { message, advertiseVentilation, sendVentilation } = await import('./testing/ventilationMsg');
const { STALE_AFTER_MS } = await import('$lib/sim/stores/diagnostics');
const Robot = (await import('./Robot.svelte')).default;

describe('Robot: the paint of the air', () => {
    beforeEach(() => {
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        advertiseVentilation();
    });
    afterEach(() => vi.useRealTimers());

    it('a message paints the strips; with the load paint it does not change the colours', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(Robot, { target });
        flushSync();
        sendVentilation(message([{ name: 'a', air: 1 }]));
        flushSync();
        expect(painted.colours.at(-1)?.[3]).toBe(255);
        expect(painted.modes.at(-1)).toBe(1);

        load.set({ signal: 'cl', rgba: new Uint8Array([9, 9, 9, 255]), range: 1, missing: false });
        flushSync();
        expect(painted.colours.at(-1)).toEqual([9, 9, 9, 255]);
        const calls = painted.colours.length + painted.modes.length;
        sendVentilation(message([{ name: 'a', air: -0.5 }]));
        flushSync();
        expect(painted.colours.length + painted.modes.length).toBe(calls);
        load.set({ signal: 'cl', rgba: null, range: 1, missing: true });
        flushSync();
        expect(painted.modes.at(-1)).toBe(0);

        load.set(null);
        flushSync();
        expect(painted.colours.at(-1)?.[3]).toBe(128);
        unmount(c);
        target.remove();
    });

    it.each([
        ['a disconnect', () => fakeBridge.setConnected(false)],
        ['the stale limit', () => vi.advanceTimersByTime(STALE_AFTER_MS)],
    ])('the base colour comes back after %s', (_name, end) => {
        vi.useFakeTimers();
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(Robot, { target });
        flushSync();
        sendVentilation(message([{ name: 'a', air: 1 }]));
        flushSync();
        expect(painted.modes.at(-1)).toBe(1);
        end();
        flushSync();
        expect(painted.modes.at(-1)).toBe(0);
        unmount(c);
        target.remove();
    });
});
