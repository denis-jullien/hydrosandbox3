// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/components/BoatScene.svelte', async () => ({ default: (await import('./testing/BoatSceneStub.svelte')).default }));
vi.mock('$lib/components/Ranger.svelte', async () => ({ default: (await import('./testing/RangerStub.svelte')).default }));

import StatsPanel from './StatsPanel.svelte';
import RangerPanel from './RangerPanel.svelte';

function render(component: typeof StatsPanel | typeof RangerPanel, visible: boolean) {
    const props = $state({ visible });
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(component, { target, props });
    flushSync();
    return { props, target, destroy: () => { unmount(c); target.remove(); } };
}

// A hidden panel costs nothing: the GPU is shared with the ROS simulator.
describe('hidden panels', () => {
    it('the attitude visualizer (a WebGL canvas) is mounted only while the stats are visible', () => {
        const t = render(StatsPanel, false);
        expect(t.target.querySelector('[data-testid="boat-scene"]')).toBeNull();
        t.props.visible = true;
        flushSync();
        expect(t.target.querySelector('[data-testid="boat-scene"]')).not.toBeNull();
        t.destroy();
    });

    it('the time window draws only while visible', () => {
        const t = render(RangerPanel, false);
        const rangerProps = () => (globalThis as { __rangerProps?: Record<string, unknown> }).__rangerProps!;
        expect(rangerProps().active).toBe(false);
        t.props.visible = true;
        flushSync();
        expect(rangerProps().active).toBe(true);
        t.destroy();
    });
});
