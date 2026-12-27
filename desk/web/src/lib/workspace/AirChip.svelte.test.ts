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

    it.each([
        ['air and near air', [{ name: 'a', reach: 2 }, { name: 'b', air: 1 }, { name: 'c', air: 1 }], 'AIR 2 · NEAR 1'],
        ['no near air', [{ name: 'b', air: 1 }, { name: 'c', air: 1 }], 'AIR 2'],
        // a narrow toolbar gives the row of the labels no width, so one label has the chip too
        ['one label', [{ name: 'a', reach: 2 }], 'NEAR 1'],
    ])('the chip of the counts is outside the row, does not shrink, and has each line in its title: %s', (_name, units, text) => {
        fakeBridge.setConnected(true);
        advertiseVentilation();
        const t = mountChip();
        sendVentilation(message(units));
        flushSync();
        const counts = t.target.querySelector<HTMLElement>('[data-air-counts]')!;
        expect(counts.textContent).toBe(text);
        expect(counts.title).toBe(t.chips().map((e) => e.textContent).join('\n'));
        expect(counts.className).toContain('shrink-0');
        expect(counts.parentElement).toBe(t.target);
        t.done();
    });

    it('no count for wet units; "ventilation off" is in the chip that does not shrink', () => {
        fakeBridge.setConnected(true);
        advertiseVentilation();
        const t = mountChip();
        sendVentilation(message([{ name: 'a' }]));
        flushSync();
        expect(t.target.querySelector('*')).toBeNull();
        sendVentilation(message([], { on: false }));
        flushSync();
        expect(t.target.querySelector('[data-air-counts]')!.textContent).toBe('ventilation off');
        expect(t.chips()).toEqual([]);
        t.done();
    });
});
