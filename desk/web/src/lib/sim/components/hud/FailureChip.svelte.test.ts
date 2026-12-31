// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const FailureChip = (await import('./FailureChip.svelte')).default;

const TYPE = 'hs_interfaces/PlantFailures';
const send = (active: [string, string][] = []) => {
    fakeBridge.publish('/fcs/plant/failures', {
        stamp: { sec: 1, nanosec: 0 }, epoch: 0,
        names: ['flap_port', 'prop_port', 'imu'], modes: ['hold low high', 'hold off high', 'silent frozen'],
        active_names: active.map(([name]) => name), active_modes: active.map(([, mode]) => mode),
    });
    flushSync();
};
const service = () => { fakeBridge.advertiseService('/fcs/plant/fail', 'hs_interfaces/srv/Fail'); flushSync(); };

function mountChip() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(FailureChip, { target });
    flushSync();
    const chip = () => target.querySelector<HTMLButtonElement>('button[data-failure]');
    const choices = () => [...target.querySelectorAll<HTMLButtonElement>('button[data-mode]')];
    const choice = (name: string, mode: string) => choices().find((b) => b.dataset.name === name && b.dataset.mode === mode)!;
    const text = () => chip()!.textContent?.trim();
    const open = () => { chip()!.click(); flushSync(); };
    const reason = () => target.querySelector('[data-failure-reason]')?.textContent?.trim() ?? '';
    return { chip, choices, choice, text, open, reason, done: () => { unmount(c); target.remove(); } };
}

describe('FailureChip', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/fcs/plant/failures', bridgeName(TYPE), bridgeSchema(TYPE));
        fakeBridge.setServiceReply(() => Promise.resolve({ success: true, message: '' }));
    });
    afterEach(() => vi.useRealTimers());

    it('is there only while the plant has the service', () => {
        const t = mountChip();
        send();
        expect(t.chip()).toBeNull();
        service();
        expect(t.text()).toBe('failure');
        t.done();
    });

    it('is disabled with no list from the plant', () => {
        const t = mountChip();
        service();
        expect(t.chip()!.disabled).toBe(true);
        send();
        expect(t.chip()!.disabled).toBe(false);
        t.done();
    });

    it('lists each name with its modes, and a choice calls the service and keeps the list', async () => {
        const t = mountChip();
        service();
        send();
        t.open();
        expect(t.choices().map((b) => `${b.dataset.name} ${b.dataset.mode}`)).toEqual([
            'flap_port hold', 'flap_port low', 'flap_port high', 'prop_port hold', 'prop_port off', 'prop_port high',
            'imu silent', 'imu frozen']);
        t.choice('prop_port', 'off').click();
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
        expect(fakeBridge.serviceRequests).toEqual([{ name: '/fcs/plant/fail', request: { name: 'prop_port', mode: 'off' } }]);
        expect(t.choices()).toHaveLength(8);
        t.done();
    });

    it('shows the failures of now in red, and their names cannot be chosen again', () => {
        const t = mountChip();
        service();
        send([['flap_port', 'hold']]);
        expect(t.text()).toBe('failure: flap_port hold');
        expect(t.chip()!.className).toContain('red');
        t.open();
        expect(t.choice('flap_port', 'hold').getAttribute('aria-pressed')).toBe('true');
        expect(['hold', 'low', 'high'].map((m) => t.choice('flap_port', m).disabled)).toEqual([true, true, true]);
        expect(t.choice('imu', 'silent').disabled).toBe(false);
        send([['flap_port', 'hold'], ['imu', 'silent']]);
        expect(t.text()).toBe('2 failures');
        expect(t.chip()!.title).toContain('flap_port hold, imu silent');
        send();                                      // a reset
        expect(t.text()).toBe('failure');
        expect(t.chip()!.className).not.toContain('red');
        t.done();
    });

    it('a refusal shows its reason in the list', async () => {
        const t = mountChip();
        service();
        send();
        fakeBridge.setServiceReply(() => Promise.resolve({ success: false, message: 'the plant is faulted: reset it' }));
        t.open();
        t.choice('imu', 'frozen').click();
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
        expect(t.reason()).toBe('the plant is faulted: reset it');
        t.done();
    });

    it('Escape and a press outside close the list; a disconnect takes the chip away', () => {
        const t = mountChip();
        service();
        send();
        t.open();
        const e = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
        document.body.dispatchEvent(e);
        flushSync();
        expect(e.defaultPrevented).toBe(true);
        expect(t.choices()).toEqual([]);
        expect(document.activeElement).toBe(t.chip());
        t.open();
        document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
        flushSync();
        expect(t.choices()).toEqual([]);
        fakeBridge.setConnected(false);
        flushSync();
        expect(t.chip()).toBeNull();
        t.done();
    });
});
