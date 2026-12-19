// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import type { ComponentProps } from 'svelte';
import MiniStat from './MiniStat.svelte';

function draw(props: ComponentProps<typeof MiniStat>) {
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(MiniStat, { target, props });
    flushSync();
    return { target, done: () => { unmount(c); target.remove(); } };
}

describe('MiniStat', () => {
    it('a number card keeps two decimals', () => {
        const { target, done } = draw({ label: 'Speed', value: 1.234, unit: 'm/s' });
        expect(target.textContent).toContain('1.23');
        done();
    });
    it('a text card shows its text in its colour, with no number format', () => {
        const { target, done } = draw({ label: 'INS Status', value: 2, text: 'ACQUIRING', unit: '', color: 'text-amber-600' });
        expect(target.textContent).toContain('ACQUIRING');
        expect(target.textContent).not.toContain('2.00');
        expect(target.querySelector('.text-amber-600')).not.toBeNull();
        done();
    });
});
