// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const reopened = vi.hoisted(() => [] as string[]);
vi.mock('./store', () => ({ workspace: { reopen: (id: string) => reopened.push(id) } }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const { diagnostics } = await import('$lib/sim/stores/diagnostics');
const DiagnosticsChip = (await import('./DiagnosticsChip.svelte')).default;

const TYPE = 'diagnostic_msgs/DiagnosticArray';
const send = (level: number, name: string) => fakeBridge.publish('/diagnostics', {
    header: { stamp: { sec: 1, nanosec: 0 }, frame_id: '' },
    status: [{ level, name, message: 'm', hardware_id: '', values: [] }],
});

describe('DiagnosticsChip', () => {
    beforeEach(() => fakeBridge.reset());

    it('an ERROR of /diagnostics shows a chip with the pane closed; a click opens the pane', () => {
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
        // the store watches from load: no pane and no chip subscribed it yet
        expect(fakeBridge.active()).toEqual(['/diagnostics']);
        send(0, 'hs_plant: notes');
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(DiagnosticsChip, { target, props: { panes: [] } });
        flushSync();
        expect(target.querySelector('[data-diagnostics-chip]')).toBeNull();      // all OK: no chip
        send(2, 'hs_scene');
        flushSync();
        const chip = target.querySelector<HTMLButtonElement>('[data-diagnostics-chip]')!;
        expect(chip.textContent).toContain('1 error');
        chip.click();
        expect(reopened).toEqual(['diag:diagnostics']);
        expect(diagnostics).toBeDefined();
        unmount(c);
        target.remove();
    });
});
