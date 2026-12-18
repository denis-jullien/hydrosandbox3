// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';
import VortexSettings from './VortexSettings.svelte';
import { vortexLegend } from './vortices';
import { viewerOptions } from '$lib/sim/stores/viewerOptions';

// The vortex layer's settings (Graphics drawer): raw per horseshoe, and a fixed colour range — started
// at the current automatic range, editable, back to automatic when switched off.
let destroy: (() => void) | null = null;
function render() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(VortexSettings, { target });
    flushSync();
    destroy = () => { unmount(c); target.remove(); };
    return target;
}
afterEach(() => {
    destroy?.(); destroy = null;
    vortexLegend.set(null);
    viewerOptions.setVortexFixedRange(null);
    if (get(viewerOptions).vortexRaw) viewerOptions.toggleVortexRaw();
});
const button = (t: HTMLElement, label: string) => [...t.querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!;

describe('VortexSettings', () => {
    it('raw per horseshoe toggles', () => {
        const t = render();
        button(t, 'raw per horseshoe').click();
        expect(get(viewerOptions).vortexRaw).toBe(true);
    });
    it('fixed range starts at the current automatic range, is editable, and switches back to auto', () => {
        vortexLegend.set({ range: 0.8343, fixed: false });
        const t = render();
        expect(t.querySelector('input')).toBeNull();
        button(t, 'fixed range').click();
        flushSync();
        expect(get(viewerOptions).vortexFixedRange).toBeCloseTo(0.83);
        const input = t.querySelector('input') as HTMLInputElement;
        input.value = '1.5';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        expect(get(viewerOptions).vortexFixedRange).toBe(1.5);
        input.value = 'abc';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        expect(get(viewerOptions).vortexFixedRange).toBe(1.5);
        button(t, 'fixed range').click();
        expect(get(viewerOptions).vortexFixedRange).toBeNull();
    });
    it('no frame yet: a fixed range starts at 1 m²/s', () => {
        const t = render();
        button(t, 'fixed range').click();
        expect(get(viewerOptions).vortexFixedRange).toBe(1);
    });
});
