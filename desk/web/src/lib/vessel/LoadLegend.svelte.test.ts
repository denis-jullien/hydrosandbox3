// @vitest-environment happy-dom
import { afterEach, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { writable } from 'svelte/store';
import type { LoadPaint } from './overlay';

const paint = writable<LoadPaint | null>(null);
vi.mock('./overlay', async (original) => ({ ...(await original<object>()), loadPaint: paint }));
const LoadLegend = (await import('./LoadLegend.svelte')).default;

let destroy = () => {};
function text(p: LoadPaint | null): string {
    paint.set(p);
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(LoadLegend, { target });
    flushSync();
    destroy = () => { unmount(c); target.remove(); };
    return target.textContent!.replace(/\s+/g, ' ').trim();
}
afterEach(() => destroy());

const rgba = new Uint8Array(4);
it.each([
    ['nothing while off', null, /^$/],
    ['a force in N/m', { signal: 'force', rgba, range: 500, missing: false }, /per metre of span 0 ?N\/m ?500$/],
    ['a large force in kN/m', { signal: 'force', rgba, range: 20000, missing: false }, /0 ?kN\/m ?20$/],
    ['a coefficient with both signs', { signal: 'cl', rgba, range: 0.5, missing: false }, /lift coefficient −0\.5 ?\+0\.5$/],
    ['a circulation with both signs', { signal: 'gamma', rgba, range: 5, missing: false }, /ring circulation −5 ?m²\/s ?\+5$/],
    ['no message yet', { signal: 'force', rgba: null, range: 0, missing: false }, /waiting for the loads/i],
    ['no rings at low speed', { signal: 'gamma', rgba: null, range: 0, missing: true }, /no rings at low speed/i],
    ['no section tables', { signal: 'cl', rgba: null, range: 0, missing: true }, /no section tables/],
] as [string, LoadPaint | null, RegExp][])('%s', (_name, p, want) => {
    expect(text(p)).toMatch(want);
});
