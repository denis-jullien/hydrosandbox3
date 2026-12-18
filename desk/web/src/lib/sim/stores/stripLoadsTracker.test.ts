import { beforeEach, describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';

const connection = writable({ connected: true });
const handlers = vi.hoisted(() => ({ topic: null as null | ((topic: string, message: any) => void) }));
vi.mock('$lib/ros/topics', () => ({ watchTopics: (_match: unknown, handler: typeof handlers.topic) => {
    handlers.topic = handler; return () => { handlers.topic = null; };
} }));
vi.mock('$lib/stores/ros-connection', () => ({ rosConnection: { subscribe: (fn: any) => connection.subscribe(fn) } }));
import { stripLoadsTracker, STRUCTURAL_TOPIC } from './stripLoadsTracker';

function send(t: number, f: number, epoch = '1') {
    handlers.topic?.(STRUCTURAL_TOPIC, { data: JSON.stringify({ schema: 'fcs.structural_loads.v1', epoch, time_s: t,
        frames: [{ wing_link: 'foil', frame_id: 'foil/default', datum_link_m: [0, 0, 0], origin_body_m: [0, 0, 0], rotation_to_body: [[1, 0, 0], [0, 1, 0], [0, 0, 1]] }],
        strips: [{ panel_index: 0, strip_index: 0, wing_link: 'foil', s_start_m: 0, s_end_m: 1, a_m: [0, 0, 0], b_m: [0, 1, 0], reference_m: [0, 0.5, 0], valid: true, force_N: [0, 0, f], moment_at_reference_Nm: [1, 2, 3] }] }) });
}
describe('atomic structural-load recording lifecycle', () => {
    beforeEach(() => { connection.set({ connected: true }); });
    it('handles epoch resets, reconnects, malformed messages and explicit reset', () => {
        const release = stripLoadsTracker.acquire();
        send(10, 100); send(0, 2, '2');
        expect(get(stripLoadsTracker).wing.rows[0].max[2]).toBe(2);
        connection.set({ connected: false });
        expect(get(stripLoadsTracker).latest).toBeNull();
        connection.set({ connected: true });
        handlers.topic?.(STRUCTURAL_TOPIC, { data: 'broken' });
        expect(get(stripLoadsTracker).rejected).toBe(1);
        send(2, 3, '2');
        expect(get(stripLoadsTracker).wing.rows[0].max[2]).toBe(3);
        stripLoadsTracker.reset();
        expect(get(stripLoadsTracker).wingCases).toBe(0);
        release();
    });
    it('continues across two viewer consumers and releases when both unmount', () => {
        const a = stripLoadsTracker.acquire(), b = stripLoadsTracker.acquire();
        send(1, 20); a(); send(2, 30);
        expect(get(stripLoadsTracker).wing.count).toBe(2);
        b();
        expect(handlers.topic).toBeNull();
        expect(get(stripLoadsTracker).wing.rows).toEqual([]);
    });
});
