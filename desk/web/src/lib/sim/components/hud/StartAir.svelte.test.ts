// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { message, advertiseVentilation, sendVentilation } = await import('$lib/vessel/testing/ventilationMsg');
const { bridgeName, bridgeSchema } = await import('$lib/ros/testing/hsSchemas');
const { RESULT_SHOWN_MS } = await import('$lib/ros/plantCall');
const { REASON_SHOWN_MS } = await import('$lib/vessel/startAir');
const { STALE_AFTER_MS } = await import('$lib/sim/stores/diagnostics');
const StartAirReason = (await import('./StartAirReason.svelte')).default;
const StartAir = (await import('./StartAir.svelte')).default;

const UNITS = [{ name: 'foil port half' }, { name: 'rudder', upper: 'port', lower: 'starboard' }];

function mountButton() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(StartAir, { target });
    const r = mount(StartAirReason, { target });
    flushSync();
    const button = () => target.querySelector<HTMLButtonElement>('button[data-start-air]');
    const choices = () => [...target.querySelectorAll<HTMLButtonElement>('button[data-side]')];
    const choose = (unit: string, text: string) => {
        choices().find((b) => b.dataset.unit === unit && b.textContent?.trim() === text)!.click();
        flushSync();
    };
    const open = () => { button()!.click(); flushSync(); };
    /** An Escape on the focused element; true: the list took it. */
    const escape = () => {
        const e = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
        (document.activeElement ?? document.body).dispatchEvent(e);
        flushSync();
        return e.defaultPrevented;
    };
    const reason = () => target.querySelector('[data-start-air-reason]')?.textContent?.trim() ?? '';
    /** Open the list, choose a side of a unit and wait for the reply. */
    const ask = async (unit: string, text = 'low-pressure side') => {
        open();
        choose(unit, text);
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
    };
    return { target, button, choices, choose, open, escape, reason, ask, done: () => { unmount(c); unmount(r); target.remove(); } };
}
const service = () => fakeBridge.advertiseService('/fcs/plant/start_air', 'hs_interfaces/srv/StartAir');
const send = (more: Parameters<typeof message>[1] = {}) => { sendVentilation(message(UNITS, more)); flushSync(); };

const DIAGNOSTICS = 'diagnostic_msgs/DiagnosticArray';
/** One /diagnostics message of the plant with these notes. */
const notes = (text: string) => {
    fakeBridge.publish('/diagnostics', {
        header: { stamp: { sec: 1, nanosec: 0 }, frame_id: '' },
        status: [{ level: 1, name: 'hs_plant: notes', message: text, hardware_id: 'hs_plant', values: [] }],
    });
    flushSync();
};
const CAUSE = 'the ventilation ends: the angle 2.1 deg toward the air is below the limit 3.4 deg';
const accept = () => fakeBridge.setServiceReply(() => Promise.resolve({ success: true, message: 'air starts at the next step' }));

describe('StartAir', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        advertiseVentilation();
        fakeBridge.advertise('/diagnostics', bridgeName(DIAGNOSTICS), bridgeSchema(DIAGNOSTICS));
        accept();
    });
    afterEach(async () => {
        await vi.advanceTimersByTimeAsync(REASON_SHOWN_MS);
        vi.useRealTimers();
    });

    it('no service gives no button', () => {
        const t = mountButton();
        send();
        expect(t.button()).toBeNull();
        service();
        flushSync();
        expect(t.button()!.textContent?.trim()).toBe('start air');
        t.done();
    });

    it('the list has each unit with the low-pressure side and the two words of the unit', () => {
        const t = mountButton();
        service();
        send();
        expect(t.choices()).toEqual([]);
        t.open();
        expect(t.choices().map((b) => [b.dataset.unit, b.textContent?.trim()])).toEqual([
            ['foil port half', 'low-pressure side'], ['foil port half', 'up'], ['foil port half', 'down'],
            ['rudder', 'low-pressure side'], ['rudder', 'port'], ['rudder', 'starboard'],
        ]);
        t.done();
    });

    it('a choice calls /fcs/plant/start_air with the unit and the side', async () => {
        const t = mountButton();
        service();
        send();
        t.open();
        t.choose('foil port half', 'low-pressure side');
        await vi.advanceTimersByTimeAsync(0);
        t.open();
        t.choose('rudder', 'port');
        await vi.advanceTimersByTimeAsync(0);
        t.open();
        t.choose('rudder', 'starboard');
        await vi.advanceTimersByTimeAsync(0);
        expect(fakeBridge.serviceRequests).toEqual([
            { name: '/fcs/plant/start_air', request: { unit: 'foil port half', side: '' } },
            { name: '/fcs/plant/start_air', request: { unit: 'rudder', side: 'upper' } },
            { name: '/fcs/plant/start_air', request: { unit: 'rudder', side: 'lower' } },
        ]);
        expect(t.choices()).toEqual([]);
        t.done();
    });

    it('a refusal shows its reason on the button for a moment', async () => {
        const t = mountButton();
        service();
        send();
        fakeBridge.setServiceReply(() => Promise.resolve({ success: false, message: 'the plant has a fault' }));
        t.open();
        t.choose('rudder', 'port');
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
        expect(t.button()!.textContent?.trim()).toBe('start air failed');
        expect(t.button()!.title).toContain('the plant has a fault');
        await vi.advanceTimersByTimeAsync(RESULT_SHOWN_MS);
        flushSync();
        expect(t.button()!.textContent?.trim()).toBe('start air');
        expect(t.button()!.title).not.toContain('fault');
        t.done();
    });

    it('an accepted request is not a success: "start sent", no check mark, no green', async () => {
        const t = mountButton();
        service();
        send();
        await t.ask('rudder');
        expect(t.button()!.textContent?.trim()).toBe('start sent');
        expect(t.button()!.className).not.toContain('emerald');
        expect(t.reason()).toBe('');
        t.done();
    });

    it('a refusal shows its reason as text', async () => {
        const t = mountButton();
        service();
        send();
        fakeBridge.setServiceReply(() => Promise.resolve({ success: false, message: 'rudder has air' }));
        await t.ask('rudder');
        expect(t.reason()).toBe('rudder has air');
        await vi.advanceTimersByTimeAsync(RESULT_SHOWN_MS);
        flushSync();
        expect(t.reason()).toBe('rudder has air');   // longer than the state of the button
        accept();
        send();                                      // the message before it is stale now
        await t.ask('foil port half');
        expect(t.reason()).toBe('');                 // not for a new request
        t.done();
    });

    it('air that did not stay: the note of the plant is shown as text for a time', async () => {
        const t = mountButton();
        service();
        send();
        await t.ask('rudder');
        await vi.advanceTimersByTimeAsync(60_000);   // a paused plant: the step comes much later
        notes(`command stale; air did not stay: rudder: ${CAUSE}`);
        expect(t.reason()).toBe(`air did not stay: rudder: ${CAUSE}`);
        notes('no note');
        expect(t.reason()).toBe(`air did not stay: rudder: ${CAUSE}`);
        await vi.advanceTimersByTimeAsync(REASON_SHOWN_MS);
        flushSync();
        expect(t.reason()).toBe('');
        t.done();
    });

    it('a note that comes before the reply is shown', async () => {
        const t = mountButton();
        service();
        send();
        let reply = (_: { success: boolean; message: string }) => {};
        fakeBridge.setServiceReply(() => new Promise((resolve) => { reply = resolve; }));
        await t.ask('rudder');
        notes(`air did not stay: rudder: ${CAUSE}`);
        reply({ success: true, message: '' });
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
        expect(t.button()!.textContent?.trim()).toBe('start sent');
        expect(t.reason()).toBe(`air did not stay: rudder: ${CAUSE}`);
        t.done();
    });

    it('a note of another unit, or one from before the request, is not shown', async () => {
        const t = mountButton();
        service();
        send();
        notes(`air did not stay: rudder: ${CAUSE}`);
        expect(t.reason()).toBe('');                 // no request of this desk
        await t.ask('rudder');
        expect(t.reason()).toBe('');
        await vi.advanceTimersByTimeAsync(STALE_AFTER_MS + 1);
        flushSync();
        expect(t.reason()).toBe('');                 // the old note as a STALE row
        notes(`air did not stay: rudder port half: ${CAUSE}`);
        expect(t.reason()).toBe('');
        notes(`air did not stay: rudder: ${CAUSE}`);
        expect(t.reason()).toContain('rudder');
        t.done();
    });

    it('a disconnect ends the wait for a note', async () => {
        const t = mountButton();
        service();
        send();
        await t.ask('rudder');
        fakeBridge.setConnected(false);
        fakeBridge.setConnected(true);
        fakeBridge.advertise('/diagnostics', bridgeName(DIAGNOSTICS), bridgeSchema(DIAGNOSTICS));
        notes(`air did not stay: rudder: ${CAUSE}`);
        expect(t.reason()).toBe('');
        t.done();
    });

    it('with ventilation off it is disabled and its title says why', () => {
        const t = mountButton();
        service();
        send();
        t.open();
        sendVentilation(message([], { on: false }));
        flushSync();
        expect(t.button()!.disabled).toBe(true);
        expect(t.button()!.title).toBe('ventilation is off: start the plant with ventilation:=on');
        expect(t.choices()).toEqual([]);
        t.done();
    });

    it('each side button has the unit in its name', () => {
        const t = mountButton();
        service();
        send();
        t.open();
        expect(t.choices().map((b) => b.getAttribute('aria-label'))).toEqual([
            'foil port half: low-pressure side', 'foil port half: up', 'foil port half: down',
            'rudder: low-pressure side', 'rudder: port', 'rudder: starboard',
        ]);
        t.done();
    });

    // The panel cuts what is outside it: a list placed from the chip lost the names of the units at
    // the left edge of a panel of 705 px (live run of 2026-12-27).
    it('the list is placed from the bar of the panel, not from the button, and is not higher than the panel', () => {
        const t = mountButton();
        service();
        send();
        t.open();
        const list = t.target.querySelector('[data-start-air-list]')!;
        expect(list.closest('.relative')).toBeNull();
        expect(list.className).toContain('max-w-full');
        expect(list.className).toContain('100cqh');
        t.done();
    });

    it('Escape closes the list and gives the focus back to the button', () => {
        const t = mountButton();
        service();
        send();
        t.open();
        t.choices()[1].focus();
        expect(t.escape()).toBe(true);
        expect(t.choices()).toEqual([]);
        expect(document.activeElement).toBe(t.button());
        t.button()!.blur();
        expect(t.escape()).toBe(false);
        expect(document.activeElement).not.toBe(t.button());
        t.done();
    });

    it.each([
        ['a press outside', (field: HTMLElement) => field.dispatchEvent(new Event('pointerdown', { bubbles: true }))],
        ['the focus outside', (field: HTMLElement) => field.focus()],
    ])('%s closes the list; an Escape in a field is then for the field', (_name, leave) => {
        const t = mountButton();
        const field = document.body.appendChild(document.createElement('input'));
        service();
        send();
        t.open();
        t.choices()[0].dispatchEvent(new Event('pointerdown', { bubbles: true }));
        t.choices()[1].focus();
        flushSync();
        expect(t.choices()).toHaveLength(6);
        leave(field);
        flushSync();
        expect(t.choices()).toEqual([]);
        field.focus();
        expect(t.escape()).toBe(false);
        expect(document.activeElement).toBe(field);
        field.remove();
        t.done();
    });

    it('after a choice the button has the focus, also while the call is pending, and takes no click then', async () => {
        const t = mountButton();
        service();
        send();
        let reply = (_: { success: boolean; message: string }) => {};
        fakeBridge.setServiceReply(() => new Promise((resolve) => { reply = resolve; }));
        t.open();
        t.choices()[1].focus();
        t.choose('rudder', 'port');
        expect(t.button()!.textContent?.trim()).toBe('starting air…');
        expect(document.activeElement).toBe(t.button());
        expect(t.button()!.disabled).toBe(false);
        expect(t.button()!.getAttribute('aria-disabled')).toBe('true');
        t.open();
        expect(t.choices()).toEqual([]);
        reply({ success: true, message: '' });
        await vi.advanceTimersByTimeAsync(0);
        flushSync();
        expect(document.activeElement).toBe(t.button());
        expect(t.button()!.getAttribute('aria-disabled')).toBe('false');
        t.open();
        expect(t.choices()).toHaveLength(6);
        t.done();
    });

    it('a disabled button keeps the reason of the refusal in its title', async () => {
        const t = mountButton();
        service();
        send();
        fakeBridge.setServiceReply(() => Promise.resolve({ success: false, message: 'the plant has a fault' }));
        t.open();
        t.choose('rudder', 'port');
        await vi.advanceTimersByTimeAsync(0);
        sendVentilation(message([], { on: false }));
        flushSync();
        expect(t.button()!.disabled).toBe(true);
        expect(t.button()!.title).toBe('ventilation is off: start the plant with ventilation:=on. Last reply: the plant has a fault');
        t.done();
    });

    it('with no ventilation message it is disabled', () => {
        const t = mountButton();
        service();
        flushSync();
        expect(t.button()!.disabled).toBe(true);
        t.done();
    });
});
