// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import ViewerToolbar from './ViewerToolbar.svelte';
import { viewerOptions } from '$lib/sim/stores/viewerOptions';

describe('ViewerToolbar — camera', () => {
    it('the C chip cycles the camera, names the mode, and lights while not free', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(ViewerToolbar, { target });
        flushSync();
        const chip = () => target.querySelector<HTMLButtonElement>('button[title^="Camera:"]')!;
        expect(chip().textContent).toContain('free');
        const off = chip().className;
        chip().click();
        flushSync();
        expect(get(viewerOptions).cameraMode).toBe('follow');
        expect(chip().textContent).toContain('follow');
        expect(chip().className).not.toBe(off);
        chip().click();
        flushSync();
        expect(chip().textContent).toContain('on board');
        chip().click();
        flushSync();
        expect(get(viewerOptions).cameraMode).toBe('free');
        expect(chip().className).toBe(off);
        unmount(c);
        target.remove();
    });
});

describe('ViewerToolbar — vortex layer', () => {
    it('the B chip toggles the vortex-wake layer and lights while it is on', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(ViewerToolbar, { target });
        flushSync();
        const chip = () => target.querySelector<HTMLButtonElement>('button[title^="Vortex wake"]')!;
        expect(chip().textContent).toContain('vortices');
        const off = chip().className;
        chip().click();
        flushSync();
        expect(get(viewerOptions).showVortices).toBe(true);
        expect(chip().className).not.toBe(off);
        chip().click();
        flushSync();
        expect(get(viewerOptions).showVortices).toBe(false);
        unmount(c);
        target.remove();
    });
});

