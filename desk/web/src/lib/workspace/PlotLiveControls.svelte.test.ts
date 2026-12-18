// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import PlotLiveControls from './PlotLiveControls.svelte';
import { plotView } from './plotView';

// The toolbar's plot controls: the chip shows the state (● Live / ⏸ Paused · Resume) — it read "LIVE" with
// a pause icon and paused on click; End returns to live; the connection is its own indicator.
let destroy: (() => void) | null = null;
function render(connected = true) {
    const props = $state({ connected });
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(PlotLiveControls, { target, props });
    flushSync();
    destroy = () => { unmount(c); target.remove(); };
    return { target, props };
}
afterEach(() => { destroy?.(); destroy = null; plotView.resume(); plotView.setWindow(30); });
const chip = (t: HTMLElement) => t.querySelector('button[data-live-chip]') as HTMLButtonElement;

describe('PlotLiveControls', () => {
    it('shows the state: Live, then Paused · Resume; the chip pauses and resumes', () => {
        const { target } = render();
        expect(chip(target).textContent).toMatch(/Live/);
        expect(chip(target).textContent).not.toMatch(/Paused/);
        chip(target).click();
        flushSync();
        expect(get(plotView).live).toBe(false);
        expect(chip(target).textContent).toMatch(/Paused/);
        expect(chip(target).textContent).toMatch(/Resume/);
        chip(target).click();
        flushSync();
        expect(get(plotView).live).toBe(true);
    });
    it('End returns to live, except while typing in a field', () => {
        const { target } = render();
        plotView.pause();
        const input = document.createElement('input');
        target.appendChild(input);
        input.dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true }));
        expect(get(plotView).live).toBe(false);
        window.dispatchEvent(new KeyboardEvent('keydown', { key: 'End' }));
        expect(get(plotView).live).toBe(true);
    });
    it('a wheel-zoomed live window shows as its own chip next to 10 / 30 / 60 s', () => {
        const { target } = render();
        plotView.zoomLive(0.8);
        flushSync();
        const current = target.querySelector('[aria-current="true"]')!;
        expect(current.textContent!.replace(/\s/g, '')).toBe('24s');
    });
    it('the connection has its own indicator', () => {
        const { target, props } = render(false);
        expect(target.querySelector('[data-connection]')!.textContent).toMatch(/Disconnected/);
        props.connected = true;
        flushSync();
        expect(target.querySelector('[data-connection]')!.textContent).toMatch(/Connected/);
    });
});
