// @vitest-environment happy-dom
import { expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { readable } from 'svelte/store';

vi.mock('$lib/sim/stores/servoTracker', () => ({ servoTracker: readable({ positions: new Map([['rake', 0.1], ['panel', 0], ['new', 0]]) }) }));
vi.mock('$lib/vessel/hingeLoads', () => ({ hingeLoads: readable(new Map([
    ['rake', { load: 1234.4, latticeOnly: false, lattice: NaN, peak: -2000 }],
    ['panel', { load: 0.312, latticeOnly: true, lattice: 0.312, peak: 12.34 }],
])) }));
import ActuatorsTab from './ActuatorsTab.svelte';

it('one row for each joint and flap: angle, load, peak, lattice', () => {
    const target = document.createElement('div');
    const c = mount(ActuatorsTab, { target });
    flushSync();
    const rows = [...target.querySelectorAll('tbody tr')].map((r) => [...r.querySelectorAll('td')].map((d) => d.textContent?.trim()));
    expect(rows).toEqual([['rake', '5.7', '1234', '-2000', '—'], ['panel', '0.0', '0.31*', '12.3', '0.31'], ['new', '0.0', '—', '—', '—']]);
    expect(target.textContent).toContain('* Value of the lattice');
    unmount(c);
});
