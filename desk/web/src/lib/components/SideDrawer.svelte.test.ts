// @vitest-environment happy-dom
import { describe, expect, it, vi } from 'vitest';
import { createRawSnippet, flushSync, mount, unmount } from 'svelte';
import SideDrawer from './SideDrawer.svelte';
import { observeCancelledAnimations } from '$lib/testing/animations';

observeCancelledAnimations();

function render() {
    const onClose = vi.fn();
    const target = document.createElement('div');
    document.body.appendChild(target);
    const c = mount(SideDrawer, {
        target,
        props: { title: 'Graphics', onClose, children: createRawSnippet(() => ({ render: () => '<p><input aria-label="field"></p>' })) },
    });
    flushSync();
    return { target, onClose, destroy: () => { unmount(c); target.remove(); } };
}

describe('SideDrawer', () => {
    it('a titled side panel and nothing else: no overlay, not modal, the page left usable', () => {
        const t = render();
        expect(t.target.children.length).toBe(1);
        const aside = t.target.firstElementChild as HTMLElement;
        expect(aside.tagName).toBe('ASIDE');
        expect(aside.getAttribute('aria-label')).toBe('Graphics');
        expect(aside.getAttribute('role')).toBeNull();
        expect(aside.querySelector('h2')!.textContent).toBe('Graphics');
        expect(document.body.style.pointerEvents).toBe('');
        t.destroy();
    });

    it("Esc on an open popup inside (a field picker's list) closes only the popup, not the drawer", () => {
        const t = render();
        const trigger = document.createElement('button');
        trigger.setAttribute('aria-expanded', 'true');
        t.target.querySelector('aside div')!.appendChild(trigger);
        trigger.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        expect(t.onClose).not.toHaveBeenCalled();
        t.destroy();
    });

    it("marks itself as holding its own keys (data-side-drawer: the viewer's and manual input's keys stay out)", () => {
        const t = render();
        expect(t.target.querySelector('aside')!.hasAttribute('data-side-drawer')).toBe(true);
        t.destroy();
    });

    it('takes the focus when it opens (Esc works at once, the keyboard is in it) and gives it back when it closes', () => {
        const opener = document.createElement('button');
        document.body.appendChild(opener);
        opener.focus();
        const t = render();
        expect(t.target.querySelector('aside')!.contains(document.activeElement)).toBe(true);
        t.destroy();
        expect(document.activeElement).toBe(opener);
        opener.remove();
    });

    it('keeps the dock\'s edge fly-out open while it is used (data-keep-flyout: tuning with the viewer in view)', () => {
        const t = render();
        expect(t.target.querySelector('aside')!.hasAttribute('data-keep-flyout')).toBe(true);
        t.destroy();
    });

    it('closes on ✕ and on Esc inside it (Esc elsewhere does nothing)', () => {
        const t = render();
        (t.target.querySelector('button[aria-label="Close Graphics"]') as HTMLButtonElement).click();
        t.target.querySelector('input')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        expect(t.onClose).toHaveBeenCalledTimes(2);
        t.destroy();
    });
});
