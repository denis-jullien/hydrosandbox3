import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

// A fake bridge connection: its advertised services, events, connection state and service calls.
const fake = vi.hoisted(() => ({
    services: new Map<number, { id: number; name: string; type: string }>(),
    listeners: {} as Record<string, Set<(arg: unknown) => void>>,
    subs: new Set<(s: { connected: boolean; url: string }) => void>(),
    connected: false,
    calls: [] as string[],
    reply: (() => Promise.resolve({ success: true, message: '' })) as () => Promise<unknown>,
}));
vi.mock('$lib/stores/ros-connection', () => ({
    rosConnection: {
        getServices: () => fake.services,
        on: (event: string, cb: (arg: unknown) => void) => {
            (fake.listeners[event] ??= new Set()).add(cb);
            return () => fake.listeners[event].delete(cb);
        },
        subscribe: (cb: (s: { connected: boolean; url: string }) => void) => {
            fake.subs.add(cb);
            cb({ connected: fake.connected, url: '' });
            return () => fake.subs.delete(cb);
        },
        callService: (name: string) => {
            fake.calls.push(name);
            return fake.reply();
        },
    },
}));

const { simReset, RESET_SERVICE, RESET_TIMEOUT_MS, RESULT_SHOWN_MS } = await import('./simReset');

const setConnected = (connected: boolean) => {
    fake.connected = connected;
    if (!connected) fake.services.clear();
    fake.subs.forEach((cb) => cb({ connected, url: 'ws://h:8865' }));
};
const emit = (event: string, arg: unknown) => fake.listeners[event]?.forEach((cb) => cb(arg));
const advertise = () => {
    const svc = { id: 7, name: RESET_SERVICE, type: 'std_srvs/srv/Trigger' };
    fake.services.set(svc.id, svc);
    emit('advertiseServices', [svc]);
};
const settle = () => vi.advanceTimersByTimeAsync(0);

// The viewer's reset button (`ros2 service call /fcs/plant/reset std_srvs/srv/Trigger`): shown only
// while the bridge offers the service (the plant, not the boat), one click, its reply shown.
describe('simReset', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fake.calls = [];
        setConnected(false);
        setConnected(true);
    });
    afterEach(() => vi.useRealTimers());

    it('the reset chip calls /fcs/plant/reset', async () => {
        // the service of the HS plant (hs_plant/plant_node.py: create_service(Trigger, "/fcs/plant/reset"))
        expect(RESET_SERVICE).toBe('/fcs/plant/reset');
        advertise();
        await simReset.reset();
        expect(fake.calls).toEqual(['/fcs/plant/reset']);
    });

    it('is available only while the bridge advertises /fcs/plant/reset', () => {
        expect(get(simReset).available).toBe(false);
        advertise();
        expect(get(simReset).available).toBe(true);
        fake.services.clear();
        emit('unadvertiseServices', [7]);
        expect(get(simReset).available).toBe(false);
        advertise();
        setConnected(false);
        expect(get(simReset).available).toBe(false);
    });

    it('one click: pending, then done with the reply, shown for RESULT_SHOWN_MS', async () => {
        advertise();
        fake.reply = () => Promise.resolve({ success: true, message: 'reset to t = 0' });
        const done = simReset.reset();
        expect(get(simReset).phase).toBe('pending');
        await done;
        expect(fake.calls).toEqual(['/fcs/plant/reset']);
        expect(get(simReset)).toMatchObject({ phase: 'done', message: 'reset to t = 0' });
        await vi.advanceTimersByTimeAsync(RESULT_SHOWN_MS);
        expect(get(simReset)).toMatchObject({ phase: 'idle', message: '' });
    });

    it('a refusal (success false) or a failed call shows as failed, with its message', async () => {
        advertise();
        fake.reply = () => Promise.resolve({ success: false, message: 'not running' });
        await simReset.reset();
        expect(get(simReset)).toMatchObject({ phase: 'failed', message: 'not running' });
        fake.reply = () => Promise.reject(new Error('Service /fcs/plant/reset not found'));
        await simReset.reset();
        expect(get(simReset)).toMatchObject({ phase: 'failed', message: 'Service /fcs/plant/reset not found' });
    });

    it('no reply within RESET_TIMEOUT_MS: failed (the call never hangs the button)', async () => {
        advertise();
        fake.reply = () => new Promise(() => {});
        const done = simReset.reset();
        await vi.advanceTimersByTimeAsync(RESET_TIMEOUT_MS);
        await done;
        expect(get(simReset)).toMatchObject({ phase: 'failed', message: 'no reply' });
    });

    it('a click while a reset is pending does nothing', async () => {
        advertise();
        let answer!: (v: unknown) => void;
        fake.reply = () => new Promise((r) => { answer = r; });
        const first = simReset.reset();
        await simReset.reset();
        expect(fake.calls).toHaveLength(1);
        answer({ success: true, message: '' });
        await first;
        await settle();
        expect(get(simReset).phase).toBe('done');
    });
});
