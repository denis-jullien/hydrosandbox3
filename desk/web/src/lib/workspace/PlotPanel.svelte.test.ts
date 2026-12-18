// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { get } from 'svelte/store';

vi.mock('$lib/components/Chart.svelte', async () => ({ default: (await import('./testing/ChartStub.svelte')).default }));

import PlotPanel from './PlotPanel.svelte';
import { drawers } from '$lib/stores/drawers';
import { plotView } from './plotView';

const plot = { id: 4, title: 'Height', series: [{ key: 'h', label: 'Height', units: 'm' }] };
const chartProps = () => (globalThis as { __chartProps?: Record<string, unknown> }).__chartProps!;

function render(visible: boolean) {
    const props = $state({ plot, visible });
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(PlotPanel, { target, props });
    flushSync();
    return { props, target, destroy: () => { unmount(c); target.remove(); } };
}

describe('PlotPanel', () => {
    it('its ⚙ opens the graph setup at this plot', () => {
        const t = render(true);
        (t.target.querySelector('button[aria-label="Configure this plot"]') as HTMLButtonElement).click();
        expect(get(drawers)).toEqual({ open: 'graphs', plotId: 4 });
        t.destroy();
    });

    it('draws only while visible (caught up when shown), filling its pane', () => {
        const t = render(false);
        expect(chartProps()).toMatchObject({ active: false, fill: true });
        t.props.visible = true;
        flushSync();
        expect(chartProps().active).toBe(true);
        t.destroy();
    });

    it('in history mode: a pill says so, and how far behind; it returns to live (and the chart gets the live state)', () => {
        plotView.resume();
        const t = render(true);
        const pill = () => t.target.querySelector('button[aria-label="Back to live"]') as HTMLButtonElement | null;
        expect(pill()).toBeNull();
        expect(chartProps().live).toBe(true);
        plotView.pick([3, 7]);
        flushSync();
        expect(pill()!.textContent).toMatch(/Paused/);
        expect(chartProps().live).toBe(false);
        pill()!.click();
        flushSync();
        expect(get(plotView).live).toBe(true);
        expect(pill()).toBeNull();
        t.destroy();
    });
    it('hands the chart its live zoom and its double-click resume', () => {
        const t = render(true);
        expect(chartProps().onLiveZoom).toBe(plotView.zoomLive);
        expect(chartProps().onResume).toBe(plotView.resume);
        t.destroy();
    });
});
