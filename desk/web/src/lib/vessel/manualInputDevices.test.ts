// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { writable } from 'svelte/store';

const mi = vi.hoisted(() => ({
    disarm: vi.fn(),
    tick: vi.fn(),
    setSource: vi.fn(),
    start: vi.fn(() => () => {}),
}));
vi.mock('./manualInput', () => ({
    manualInput: {
        subscribe: (fn: (v: { armed: boolean }) => void) => {
            fn({ armed: false });
            return () => {};
        },
        ...mi,
    },
}));

import { startManualInputDevices } from './manualInputDevices';

describe('startManualInputDevices', () => {
    let stop: () => void;
    beforeEach(() => {
        vi.clearAllMocks();
        stop = startManualInputDevices();
    });
    afterEach(() => stop());

    it('disarms when the window loses focus (rAF — hence tick — stops in the background)', () => {
        window.dispatchEvent(new Event('blur'));
        expect(mi.disarm).toHaveBeenCalled();
    });

    it('disarms when the tab is hidden', () => {
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
        document.dispatchEvent(new Event('visibilitychange'));
        expect(mi.disarm).toHaveBeenCalled();
        Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
    });

    it('leaves the keys of an open menu alone (arrows navigating it must not steer)', () => {
        const menu = document.createElement('div');
        menu.setAttribute('role', 'menu');
        const item = document.createElement('div');
        menu.appendChild(item);
        document.body.appendChild(menu);
        const e = new KeyboardEvent('keydown', { code: 'ArrowDown', cancelable: true, bubbles: true });
        item.dispatchEvent(e);
        expect(e.defaultPrevented).toBe(false);
        menu.remove();
    });

    it('swallows manual keys while disarmed too (Space must not toggle a focused arm switch)', () => {
        const e = new KeyboardEvent('keydown', { code: 'Space', cancelable: true });
        window.dispatchEvent(e);
        expect(e.defaultPrevented).toBe(true);
    });
});

describe('startManualInputDevices, keys following the viewer', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
    });
    afterEach(() => vi.useRealTimers());
    const lastFrame = () => mi.tick.mock.calls.at(-1)?.[1] as { turnKey: number } | undefined;

    it('ignores the keys while the viewer is hidden (not swallowed, not steering)', () => {
        const stop = startManualInputDevices({ keysActive: writable(false) });
        const e = new KeyboardEvent('keydown', { code: 'ArrowLeft', cancelable: true });
        window.dispatchEvent(e);
        expect(e.defaultPrevented).toBe(false);
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(0);
        stop();
    });

    it('releases held keys when the viewer hides (no turn left commanded)', () => {
        const active = writable(true);
        const stop = startManualInputDevices({ keysActive: active });
        window.dispatchEvent(new KeyboardEvent('keydown', { code: 'ArrowLeft', cancelable: true }));
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(-1);
        active.set(false);
        vi.advanceTimersByTime(40);
        expect(lastFrame()?.turnKey).toBe(0);
        stop();
    });
});

describe('startManualInputDevices, the gamepad while the viewer is hidden', () => {
    const pad = {
        index: 0, id: 'Pad', mapping: 'standard', connected: true, axes: [0, 0, 0, 0],
        buttons: Array.from({ length: 17 }, () => ({ pressed: false, value: 0 })),
    };
    // Start pressed after the pad was picked (one held at selection is no press).
    const pressStart = () => {
        vi.advanceTimersByTime(20);
        pad.buttons[9] = { pressed: true, value: 1 };
        vi.advanceTimersByTime(40);
    };
    beforeEach(() => {
        vi.clearAllMocks();
        pad.buttons[9] = { pressed: false, value: 0 };
        vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
        Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => [pad] });
    });
    afterEach(() => {
        vi.useRealTimers();
        Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => [] });
    });
    const frames = () => mi.tick.mock.calls.map((c) => c[1] as { toggleArm: boolean });

    it('Start does not arm while the viewer is hidden (nothing on screen would show it armed)', () => {
        const stop = startManualInputDevices({ keysActive: writable(false) });
        pressStart();
        expect(frames().some((f) => f.toggleArm)).toBe(false);
        stop();
    });

    it('Start arms while the viewer is visible', () => {
        const stop = startManualInputDevices({ keysActive: writable(true) });
        pressStart();
        expect(frames().some((f) => f.toggleArm)).toBe(true);
        stop();
    });
});
