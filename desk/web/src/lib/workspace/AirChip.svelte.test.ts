// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { message, advertiseVentilation, sendVentilation } = await import('$lib/vessel/testing/ventilationMsg');
const AirChip = (await import('./AirChip.svelte')).default;

function mountChip() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(AirChip, { target });
    flushSync();
    const chips = () => [...target.querySelectorAll('[data-air-chip]')];
    return { target, chips, done: () => { unmount(c); target.remove(); } };
}

describe('AirChip', () => {
    beforeEach(() => fakeBridge.reset());

    it('no message gives no element', () => {
        const t = mountChip();
        expect(t.target.querySelector('*')).toBeNull();
        t.done();
    });

    it('one chip for each line: AIR, and NEAR AIR in amber; a disconnect removes them', () => {
        fakeBridge.setConnected(true);
        advertiseVentilation();
        const t = mountChip();
        sendVentilation(message([{ name: 'a', air: 1, age: 1.2 }, { name: 'b', reach: 2 }]));
        flushSync();
        expect(t.chips().map((e) => e.textContent)).toEqual(['AIR  a, up side  1.2 s', 'NEAR AIR  b tip']);
        expect(t.chips().map((e) => e.className.includes('bg-amber-50'))).toEqual([false, true]);
        fakeBridge.setConnected(false);
        flushSync();
        expect(t.target.querySelector('*')).toBeNull();
        t.done();
    });

    it('the title of the row has each line, because a full toolbar does not show them all', () => {
        fakeBridge.setConnected(true);
        advertiseVentilation();
        const t = mountChip();
        sendVentilation(message([{ name: 'a', air: 1, age: 1.2 }, { name: 'b', reach: 2 }]));
        flushSync();
        expect(t.target.querySelector('div')!.title).toBe('AIR  a, up side  1.2 s\nNEAR AIR  b tip');
        t.done();
    });
});
