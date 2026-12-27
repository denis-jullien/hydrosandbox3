import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { createPlantCall, RESULT_SHOWN_MS } = await import('./plantCall');

const call = createPlantCall('/fcs/plant/thing', 500);

describe('createPlantCall', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fakeBridge.reset();
        fakeBridge.setConnected(true);
    });
    afterEach(async () => {
        await vi.advanceTimersByTimeAsync(RESULT_SHOWN_MS);
        vi.useRealTimers();
    });

    it('is available only while the bridge has its service, also one there before the call was made', () => {
        expect(get(call).available).toBe(false);
        fakeBridge.advertiseService('/fcs/plant/other', 'x');
        expect(get(call).available).toBe(false);
        fakeBridge.advertiseService('/fcs/plant/thing', 'x');
        expect(get(call).available).toBe(true);
        expect(get(createPlantCall('/fcs/plant/thing', 500)).available).toBe(true);
        fakeBridge.setConnected(false);
        expect(get(call).available).toBe(false);
    });

    it('sends the request, one call at a time, and gives up after its timeout', async () => {
        fakeBridge.setServiceReply(() => new Promise(() => {}));
        const first = call.call({ unit: 'a' });
        await call.call({ unit: 'b' });
        expect(fakeBridge.serviceRequests).toEqual([{ name: '/fcs/plant/thing', request: { unit: 'a' } }]);
        await vi.advanceTimersByTimeAsync(500);
        await first;
        expect(get(call)).toMatchObject({ phase: 'failed', message: 'no reply' });
    });
});
