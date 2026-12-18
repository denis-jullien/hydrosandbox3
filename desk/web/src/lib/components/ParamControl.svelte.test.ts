// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import ParamControl from './ParamControl.svelte';
import type { TrackedRow } from '$lib/params/source';
import { IDLE } from '$lib/params/tracking';

const row = (extra: Partial<TrackedRow> = {}): TrackedRow => ({
    name: '/n.a', label: 'a', unit: '', group: '', kind: 'float', value: 0.3, readOnly: false, description: '',
    write: IDLE, shown: 0.3, ...extra,
});

function render(r: TrackedRow) {
    const target = document.createElement('div');
    document.body.appendChild(target);
    const onSet = vi.fn();
    const component = mount(ParamControl, { target, props: { row: r, onSet } });
    flushSync();
    const field = target.querySelector('input[type=text]') as HTMLInputElement;
    const plus = target.querySelector('button[aria-label^="Increase"]') as HTMLButtonElement;
    return { target, field, plus, onSet, destroy: () => { unmount(component); target.remove(); } };
}
const typeInto = (input: HTMLInputElement, text: string) => {
    input.value = text;
    input.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
};
const pointer = (el: Element, type: string, button = 0) =>
    el.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, button, pointerId: 1 }));

// The control as a touch user meets it: what a typed value, a tap or a stray click sends to the node.
describe('ParamControl', () => {
    it('a typed decimal comma sends 0.35, not 0', () => {
        const c = render(row());
        typeInto(c.field, '0,35');
        expect(c.onSet).toHaveBeenCalledWith(0.35);
        c.destroy();
    });

    it('the field shows what is sent (a clamped 9 → 4), and the shown value again after garbage', () => {
        const c = render(row({ min: 0, max: 4, value: 4, shown: 4 }));
        typeInto(c.field, '9');
        expect(c.onSet).toHaveBeenLastCalledWith(4);
        expect(c.field.value).toBe('4');
        typeInto(c.field, 'abc');
        expect(c.onSet).toHaveBeenCalledTimes(1);
        expect(c.field.value).toBe('4');
        c.destroy();
    });

    it('a tap on + is one step (0.3 → 0.31)', () => {
        const c = render(row());
        pointer(c.plus, 'pointerdown');
        pointer(c.plus, 'pointerup');
        expect(c.onSet).toHaveBeenCalledTimes(1);
        expect(c.onSet).toHaveBeenCalledWith(0.31);
        c.destroy();
    });

    it('a right-click (or any non-primary button) does nothing', () => {
        const c = render(row());
        pointer(c.plus, 'pointerdown', 2);
        pointer(c.plus, 'pointerup', 2);
        expect(c.onSet).not.toHaveBeenCalled();
        c.destroy();
    });

    it('no reply: its ? sends the written value again', () => {
        const c = render(row({ shown: 0.3, write: { status: 'unconfirmed', written: 0.35, burst: [], at: 0 } }));
        const mark = c.target.querySelector('button[aria-label^="Send"]') as HTMLButtonElement;
        expect(mark.textContent).toBe('?');
        mark.click();
        expect(c.onSet).toHaveBeenCalledWith(0.35);
        c.destroy();
    });

    it("refused: its ! names the node's value", () => {
        const c = render(row({ shown: 0.3, write: { status: 'flagged', written: 0.35, burst: [], at: 0 } }));
        const mark = [...c.target.querySelectorAll('span')].find((e) => e.textContent === '!')!;
        expect(mark.title).toContain('0.3');
        c.destroy();
    });

    describe('a string with fixed values: a choice', () => {
        const choice = (extra: Partial<TrackedRow> = {}) =>
            row({ label: 'model', kind: 'string', value: 'jonswap', shown: 'jonswap', options: ['none', 'regular', 'jonswap'], ...extra });
        const trigger = (t: HTMLElement) => t.querySelector('[data-slot=select-trigger]') as HTMLButtonElement;
        const items = () => [...document.querySelectorAll('[data-slot=select-item]')] as HTMLElement[];

        it('shows the value, no text field; the keyboard opens it and picks another, written as a string', async () => {
            const c = render(choice());
            expect(c.target.querySelector('input')).toBeNull();
            const t = trigger(c.target);
            expect(t.getAttribute('aria-label')).toBe('model');
            expect(t.textContent).toContain('jonswap');
            expect(t.textContent).not.toContain('not listed');
            t.focus();
            t.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
            flushSync();
            await new Promise((r) => setTimeout(r, 0));
            flushSync();
            expect(items().map((e) => e.textContent?.trim())).toEqual(['none', 'regular', 'jonswap']);
            const regular = items()[1];
            regular.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, cancelable: true, button: 0, pointerId: 1, pointerType: 'mouse' }));
            regular.click();
            flushSync();
            expect(c.onSet).toHaveBeenCalledTimes(1);
            expect(c.onSet).toHaveBeenCalledWith('regular');
            c.destroy();
        });

        it('a value outside the list is still shown, marked', () => {
            const c = render(choice({ value: 'custom', shown: 'custom' }));
            expect(trigger(c.target).textContent).toContain('custom');
            expect(trigger(c.target).textContent).toContain('not listed');
            c.destroy();
        });

        it('read-only: disabled', () => {
            const c = render(choice({ readOnly: true }));
            expect(trigger(c.target).disabled).toBe(true);
            c.destroy();
        });

        it('free text (no options) stays a text field', () => {
            const c = render(row({ kind: 'string', value: 'x', shown: 'x' }));
            expect(c.target.querySelector('[data-slot=select-trigger]')).toBeNull();
            expect(c.target.querySelector('input')).not.toBeNull();
            c.destroy();
        });
    });

    describe('holds', () => {
        beforeEach(() => vi.useFakeTimers());
        afterEach(() => vi.useRealTimers());

        it('stop at the end of the range (no re-writing the limit, the other button free)', () => {
            const c = render(row({ min: 0, max: 0.32, step: 0.01 }));
            pointer(c.plus, 'pointerdown');
            vi.advanceTimersByTime(3000);
            expect(c.onSet.mock.calls.map((a) => a[0])).toEqual([0.31, 0.32]);
            c.destroy();
        });

        it('end when the button loses its pointer, or the window its focus', () => {
            const c = render(row());
            pointer(c.plus, 'pointerdown');
            vi.advanceTimersByTime(500);
            const n = c.onSet.mock.calls.length;
            c.plus.dispatchEvent(new PointerEvent('lostpointercapture', { bubbles: true, pointerId: 1 }));
            vi.advanceTimersByTime(1000);
            expect(c.onSet.mock.calls.length).toBe(n);
            pointer(c.plus, 'pointerdown');
            vi.advanceTimersByTime(500);
            const m = c.onSet.mock.calls.length;
            window.dispatchEvent(new Event('blur'));
            vi.advanceTimersByTime(1000);
            expect(c.onSet.mock.calls.length).toBe(m);
            c.destroy();
        });

        it('keeps its step across a power of ten (9.9 → 10 → 10.1, not 11)', () => {
            const calls: number[] = [];
            const start: TrackedRow = {
                name: '/n.a', label: 'a', unit: '', group: '', kind: 'float', value: 9.9, readOnly: false, description: '',
                write: IDLE, shown: 9.9,
            };
            const props = $state({
                row: start,
                onSet: (v: unknown) => {
                    calls.push(v as number);
                    props.row = { ...props.row, value: v as number, shown: v as number };
                },
            });
            const target = document.createElement('div');
            document.body.appendChild(target);
            const c = mount(ParamControl, { target, props });
            flushSync();
            const plus = target.querySelector('button[aria-label^="Increase"]')!;
            plus.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0, pointerId: 1 }));
            vi.advanceTimersByTime(300 + 80 * 2);
            flushSync();
            plus.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1 }));
            expect(calls).toEqual([10, 10.1, 10.2]);
            unmount(c);
            target.remove();
        });
    });
});

