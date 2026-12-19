// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
vi.mock('$lib/config/nodes', () => ({ PARAM_NODES: ['hs_scene', 'hs_other'] }));
vi.mock('./ParamCard.svelte', async () => ({ default: (await import('./testing/ParamCardStub.svelte')).default }));
vi.mock('$lib/components/ui/sidebar', async () => {
    const Passthrough = (await import('./testing/Passthrough.svelte')).default;
    return { Sidebar: Passthrough, SidebarHeader: Passthrough, SidebarContent: Passthrough };
});
vi.mock('$lib/components/ui/hover-card', async () => {
    const Passthrough = (await import('./testing/Passthrough.svelte')).default;
    return { HoverCard: Passthrough, HoverCardTrigger: Passthrough, HoverCardContent: Passthrough };
});
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const AppSidebar = (await import('./AppSidebar.svelte')).default;

describe('AppSidebar', () => {
    it('the sidebar shows each controller node that the bridge lists, then the listed nodes', () => {
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(AppSidebar, { target });
        // the bridge lists the parameters of other nodes too: an FS2 controller and the FS2 wave node
        fakeBridge.emitEvent('parameterValues', {
            id: 'viewer-controller-nodes', // the request of `controllerNodes`
            parameters: [
                { name: '/hs_scene.craft', value: '/x/minipoc.py' },
                { name: '/fcs_mpc_controller.tuning.q_z', value: 1 },
                { name: '/fcs_waves.height_m', value: 0.1 },
            ],
        });
        flushSync();
        const cards = [...target.querySelectorAll('[data-testid="param-card"]')].map((e) => e.getAttribute('data-source'));
        // fcs_<vessel>_controller as fcs-webgui (its tuning.* knobs and setpoints, controller desk
        // design 4.3 item 2); not fcs_waves
        expect(cards).toEqual(['node:fcs_mpc_controller', 'node:hs_scene', 'node:hs_other']);
        unmount(c);
        target.remove();
    });
});
