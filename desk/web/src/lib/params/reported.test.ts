import { describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

const fake = vi.hoisted(() => ({
    listeners: new Set<(e: { id?: string; parameters: { name: string; value: unknown }[] }) => void>(),
    subs: new Set<(s: { connected: boolean }) => void>(),
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: {
        on: (_event: string, cb: (e: { id?: string; parameters: { name: string; value: unknown }[] }) => void) => { fake.listeners.add(cb); return () => fake.listeners.delete(cb); },
        subscribe: (cb: (s: { connected: boolean }) => void) => { fake.subs.add(cb); cb({ connected: true }); return () => fake.subs.delete(cb); },
    },
}));
const { reportedParams } = await import('./reported');
const report = (parameters: { name: string; value: unknown }[], id?: string) => fake.listeners.forEach((cb) => cb({ id, parameters }));

// Every value the bridge reports (listings, subscribed updates, write replies), by name.
describe('reportedParams', () => {
    it('keeps the last reported value per name, from any reply, each report numbered (an unchanged re-report too); drops arrays', () => {
        const off = reportedParams.subscribe(() => {});
        report([{ name: '/fcs_waves.height', value: 0.1 }, { name: '/n.arr', value: [1, 2] }], 'list');
        const first = get(reportedParams).get('/fcs_waves.height')!;
        report([{ name: '/fcs_waves.height', value: 0.1 }, { name: '/fcs_canopen.obj_0x2000_1', value: true }]);
        const m = get(reportedParams);
        expect(m.get('/fcs_waves.height')!.value).toBe(0.1);
        expect(m.get('/fcs_waves.height')!.seq).toBeGreaterThan(first.seq);   // the same value, reported again
        expect(m.get('/fcs_canopen.obj_0x2000_1')!.value).toBe(true);
        expect(m.has('/n.arr')).toBe(false);
        off();
    });

    it('forgets everything on a disconnect', () => {
        const off = reportedParams.subscribe(() => {});
        report([{ name: '/x.y', value: 1 }]);
        fake.subs.forEach((cb) => cb({ connected: false }));
        expect(get(reportedParams).size).toBe(0);
        off();
    });
});
