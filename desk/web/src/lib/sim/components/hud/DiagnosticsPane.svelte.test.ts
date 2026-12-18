// @vitest-environment happy-dom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const DiagnosticsPane = (await import('./DiagnosticsPane.svelte')).default;

const TYPE = 'diagnostic_msgs/DiagnosticArray';
// The hardware_id of a status is its node: the name before ':' ("hs_plant: timing" -> "hs_plant").
const array = (sec: number, status: { level: number; name: string; message: string; values?: [string, string][] }[]) => ({
    header: { stamp: { sec, nanosec: 0 }, frame_id: '' },
    status: status.map((s) => ({ level: s.level, name: s.name, message: s.message, hardware_id: s.name.split(':')[0], values: (s.values ?? []).map(([key, value]) => ({ key, value })) })),
});

describe('DiagnosticsPane', () => {
    beforeEach(() => fakeBridge.reset());

    it('diagnostics pane lists each status with its level and values', () => {
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(DiagnosticsPane, { target });
        flushSync();
        expect(target.textContent).toContain('Waiting for /diagnostics');

        // the plant sends its statuses, the scene node its own: each message has only the statuses of one node
        fakeBridge.publish('/diagnostics', array(1, [
            { level: 0, name: 'hs_plant: notes', message: 'no note' },
            { level: 1, name: 'hs_plant: timing', message: '3 late steps', values: [['late_steps', '3'], ['largest_step_ms', '8.84']] },
        ]));
        fakeBridge.publish('/diagnostics', array(2, [
            { level: 2, name: 'hs_scene', message: 'mesh id of the plant 1111 is not the mesh id of the scene 2222', values: [['plant_mesh_id', '1111'], ['scene_mesh_id', '2222']] },
        ]));
        flushSync();
        const rows = [...target.querySelectorAll('[data-status]')];
        // ERROR first, then WARN, then OK; each status kept by its name
        expect(rows.map((r) => r.getAttribute('data-status'))).toEqual(['hs_scene', 'hs_plant: timing', 'hs_plant: notes']);
        expect(rows.map((r) => r.getAttribute('data-level'))).toEqual(['ERROR', 'WARN', 'OK']);
        expect(rows[0].textContent).toContain('plant_mesh_id');
        expect(rows[0].textContent).toContain('1111');
        expect(rows[0].textContent).toContain('scene_mesh_id');
        expect(rows[1].textContent).toContain('3 late steps');
        expect(rows[1].textContent).toContain('largest_step_ms');
        expect(rows[1].textContent).toContain('8.84');

        // a new message of the plant replaces the rows of the plant only (a snapshot of its statuses)
        fakeBridge.publish('/diagnostics', array(3, [
            { level: 0, name: 'hs_plant: notes', message: 'no note' },
            { level: 0, name: 'hs_plant: timing', message: 'on time' },
        ]));
        flushSync();
        const again = [...target.querySelectorAll('[data-status]')];
        expect(again.map((r) => r.getAttribute('data-status'))).toEqual(['hs_scene', 'hs_plant: notes', 'hs_plant: timing']);
        expect(again[2].textContent).toContain('on time');
        unmount(c);
        target.remove();
    });

    it('two nodes with the same status name both show (no duplicate key)', () => {
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(TYPE), bridgeSchema(TYPE));
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(DiagnosticsPane, { target });
        flushSync();
        // a node of a real boat or of FS2 is not under our control: it can use a name that another uses
        const one = (node: string) => ({
            header: { stamp: { sec: 1, nanosec: 0 }, frame_id: '' },
            status: [{ level: 0, name: 'battery', message: node, hardware_id: node, values: [] }],
        });
        fakeBridge.publish('/diagnostics', one('boat_a'));
        fakeBridge.publish('/diagnostics', one('boat_b'));
        flushSync();
        const rows = [...target.querySelectorAll('[data-status]')];
        expect(rows.map((r) => r.textContent?.includes('boat_a') || r.textContent?.includes('boat_b'))).toEqual([true, true]);
        unmount(c);
        target.remove();
    });
});
