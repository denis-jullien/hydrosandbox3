import { beforeEach, describe, expect, it, vi } from 'vitest';
import { get, writable } from 'svelte/store';

const connection = writable({ connected: true });
const handlers = vi.hoisted(() => ({ topic: null as null | ((topic: string, message: any) => void) }));
vi.mock('$lib/ros/topics', () => ({ watchTopics: (_match: unknown, handler: typeof handlers.topic) => {
    handlers.topic = handler; return () => { handlers.topic = null; };
} }));
vi.mock('$lib/stores/ros-connection', () => ({ rosConnection: { subscribe: (fn: any) => connection.subscribe(fn) } }));
const vessel = vi.hoisted(() => ({ lattice: null as any }));
vi.mock('$lib/vessel/scene', () => ({ vesselScene: { subscribe: (fn: any) => { fn({ vessel: { scene: { lattice: vessel.lattice } } }); return () => {}; } } }));
import { stripLoadsTracker } from './stripLoadsTracker';
import { LOADS_TOPIC } from '$lib/vessel/viewLoads';
import { loadsLattice, loadsMessage } from '$lib/vessel/testing/viewLoads';

vessel.lattice = loadsLattice(['foil']);
const send = (time: number, f: number, epoch = 1, parts = 1) =>
    handlers.topic?.(LOADS_TOPIC, loadsMessage(parts, { force: () => [0, 0, f], time, epoch }));
describe('atomic structural-load recording lifecycle', () => {
    beforeEach(() => { connection.set({ connected: true }); });
    it('handles epoch resets, reconnects, malformed messages and explicit reset', () => {
        const release = stripLoadsTracker.acquire();
        send(10, 100); send(0, 2, 2);
        expect(get(stripLoadsTracker).wing.rows[0].max[2]).toBe(2);
        connection.set({ connected: false });
        expect(get(stripLoadsTracker).latest).toBeNull();
        connection.set({ connected: true });
        send(1, 5, 2, 3);                                 // the loads of another craft
        expect(get(stripLoadsTracker).rejected).toBe(1);
        send(2, 3, 2);
        expect(get(stripLoadsTracker).wing.rows[0].max[2]).toBe(3);
        stripLoadsTracker.reset();
        expect(get(stripLoadsTracker).wingCases).toBe(0);
        // step 0 has no loads: it is not an invalid sample
        handlers.topic?.(LOADS_TOPIC, { ...loadsMessage(1, {}), part_pose: [], part_wrench: [], strip_wrench: [] });
        expect(get(stripLoadsTracker).rejected).toBe(0);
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
