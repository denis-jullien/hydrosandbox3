// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import VesselWarnings from './VesselWarnings.svelte';

describe('VesselWarnings', () => {
    it('shows each warning, two equal ones too (one glb placed two times)', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const line = 'Display mesh not loaded: hull.glb: refused';
        const c = mount(VesselWarnings, { target, props: { warnings: [line, line] } });
        flushSync();
        expect([...target.querySelectorAll('.font-mono')].map((e) => e.textContent)).toEqual([line, line]);
        unmount(c);
        target.remove();
    });
    it('shows nothing with no warning', () => {
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(VesselWarnings, { target, props: { warnings: [] } });
        flushSync();
        expect(target.textContent?.trim()).toBe('');
        unmount(c);
        target.remove();
    });
});
