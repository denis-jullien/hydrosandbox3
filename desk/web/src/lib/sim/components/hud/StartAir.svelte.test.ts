// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('$lib/stores/ros-connection', async () => ({ rosConnection: (await import('$lib/ros/testing/fakeBridge')).fakeBridge }));
const { fakeBridge } = await import('$lib/ros/testing/fakeBridge');
const { message, advertiseVentilation, sendVentilation } = await import('$lib/vessel/testing/ventilationMsg');
const { RESULT_SHOWN_MS } = await import('$lib/ros/plantCall');
const StartAir = (await import('./StartAir.svelte')).default;

const UNITS = [{ name: 'foil port half' }, { name: 'rudder', upper: 'port', lower: 'starboard' }];

function mountButton() {
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(StartAir, { target });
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
    return { target, button, choices, choose, open, escape, done: () => { unmount(c); target.remove(); } };
}
const service = () => fakeBridge.advertiseService('/fcs/plant/start_air', 'hs_interfaces/srv/StartAir');
const send = (more: Parameters<typeof message>[1] = {}) => { sendVentilation(message(UNITS, more)); flushSync(); };

describe('StartAir', () => {
    beforeEach(() => {
        vi.useFakeTimers();
        fakeBridge.reset();
        fakeBridge.setConnected(true);
        advertiseVentilation();
    });
    afterEach(async () => {
        await vi.advanceTimersByTimeAsync(RESULT_SHOWN_MS);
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
