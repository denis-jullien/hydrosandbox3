// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import VortexLegend from './VortexLegend.svelte';
import { vortexLegend } from './vortices';
import { viewerOptions } from '$lib/sim/stores/viewerOptions';

// The vortex layer's colour key: shown while the layer is on, the range ±Γ and whether it is fixed.
let destroy: (() => void) | null = null;
function render() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(VortexLegend, { target });
    flushSync();
    destroy = () => { unmount(c); target.remove(); };
    return target;
}
afterEach(() => { destroy?.(); destroy = null; vortexLegend.set(null); if (viewerOptionsOn()) viewerOptions.toggleVortices(); });
const viewerOptionsOn = () => { let v = false; viewerOptions.subscribe((s) => (v = s.showVortices))(); return v; };

describe('VortexLegend', () => {
    it('hidden while the layer is off', () => {
        vortexLegend.set({ range: 0.8, fixed: false });
        expect(render().textContent?.trim()).toBe('');
    });
    it('the range, signed, with its unit, auto or fixed', () => {
        viewerOptions.toggleVortices();
        vortexLegend.set({ range: 0.834, fixed: false });
        const t = render();
        expect(t.textContent).toMatch(/−0\.83/);
        expect(t.textContent).toMatch(/\+0\.83/);
        expect(t.textContent).toMatch(/m²\/s/);
        expect(t.textContent).toMatch(/auto/);
        vortexLegend.set({ range: 2, fixed: true });
        flushSync();
        expect(t.textContent).toMatch(/fixed/);
    });
    it('no rings (the straight wake): says so', () => {
        viewerOptions.toggleVortices();
        vortexLegend.set('none');
        expect(render().textContent).toMatch(/no rings at low speed/i);
    });
    it('waiting for the topic: says so', () => {
        viewerOptions.toggleVortices();
        expect(render().textContent).toMatch(/waiting for \/fcs\/view\/flow/i);
    });
});
