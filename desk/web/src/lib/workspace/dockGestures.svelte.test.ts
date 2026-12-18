// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { createRawSnippet, flushSync, mount, unmount } from 'svelte';
import { SvDockManager, dockGroup, dockPane, dockTabs, type DockManagerState } from '@svgrid/grid';
import { dockGestures } from './dockGestures';
import { observeCancelledAnimations } from '$lib/testing/animations';

observeCancelledAnimations();
let cleanup: (() => void)[] = [];

function open(extra: Partial<DockManagerState> = {}) {
    const a = dockTabs([dockPane('a', 'A'), dockPane('a2', 'A2')]), b = dockTabs([dockPane('b', 'B')]);
    const props = $state({
        workspace: { main: dockGroup('row', [a, b]), floating: [], autoHide: [], ...extra } as DockManagerState,
        pane: createRawSnippet(() => ({ render: () => '<div class="pane"></div>' })),
    });
    const el = document.body.appendChild(document.createElement('div'));
    const c = mount(SvDockManager, { target: el, props });
    flushSync();
    const calls = { max: [] as string[], restores: 0, menus: [] as [string, string, number, number, boolean][], restoreResult: true };
    const off = dockGestures(el, {
        toggleMaximize: (id) => calls.max.push(id),
        restore: () => (calls.restores++, calls.restoreResult),
        openTabMenu: (paneId, tabsId, x, y, tiled) => calls.menus.push([paneId, tabsId, x, y, tiled]),
    });
    cleanup.push(off, () => unmount(c));
    return { el, a, b, calls, off, props };
}
const fire = (target: Element, type: string, init: MouseEventInit = {}) => {
    const e = new MouseEvent(type, { bubbles: true, cancelable: true, ...init });
    target.dispatchEvent(e);
    return e;
};
const key = (target: EventTarget, k: string) => {
    const e = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true });
    target.dispatchEvent(e);
    return e;
};

afterEach(() => {
    for (const f of cleanup.splice(0).reverse()) f();
    document.body.replaceChildren();
});

describe('dock gestures (SvDockManager)', () => {
    it("a double-click on a group's tab bar maximizes that group", () => {
        const { el, a, calls } = open();
        fire(el.querySelector(`[data-dock-tabs="${a.id}"] [data-dock-tab="a2"]`)!, 'dblclick');
        fire(el.querySelector(`[data-dock-tabs="${a.id}"] .sv-dock__tabstrip`)!, 'dblclick');
        expect(calls.max).toEqual([a.id, a.id]);
    });

    it("a double-click on a tab's × or a group button does not", () => {
        const { el, calls } = open();
        fire(el.querySelector('.sv-dock__tab-close')!, 'dblclick');
        fire(el.querySelector('.sv-dockmgr__pact')!, 'dblclick');
        expect(calls.max).toEqual([]);
    });

    it("a right-click on a tab opens the tab's menu at the pointer (not the browser's); elsewhere it is left alone", () => {
        const { el, a, calls } = open();
        const e = fire(el.querySelector('[data-dock-tab="a2"]')!, 'contextmenu', { clientX: 30, clientY: 40 });
        expect(e.defaultPrevented).toBe(true);
        expect(calls.menus).toEqual([['a2', a.id, 30, 40, true]]);
        expect(fire(el.querySelector('.pane')!, 'contextmenu').defaultPrevented).toBe(false);
    });

    it("a tab outside the tiled area (a floating window of two panes) opens the menu marked not tiled", () => {
        const win = { id: 'w1', leaf: dockTabs([dockPane('f', 'F'), dockPane('g', 'G')]), x: 10, y: 10, width: 300, height: 200, z: 1 };
        const { el, calls } = open({ floating: [win] });
        fire(el.querySelector('.sv-dockmgr__window [data-dock-tab="g"]')!, 'contextmenu', { clientX: 5, clientY: 6 });
        expect(calls.menus).toEqual([['g', win.leaf.id, 5, 6, false]]);
    });

    it('Esc restores a maximized group — not while typing, and not while an edge fly-out is open (Esc closes it)', () => {
        const { el, calls } = open();
        const input = document.body.appendChild(document.createElement('input'));
        key(input, 'Escape');
        expect(calls.restores).toBe(0);
        expect(key(document.body, 'Escape').defaultPrevented).toBe(true);
        calls.restoreResult = false;
        expect(key(document.body, 'Escape').defaultPrevented).toBe(false);
        const stab = el.appendChild(document.createElement('button'));
        stab.className = 'sv-dockmgr__stab is-open';
        key(document.body, 'Escape');
        expect(calls.restores).toBe(2);
    });

    it('removed, the gestures stop', () => {
        const { el, a, calls, off } = open();
        off();
        fire(el.querySelector(`[data-dock-tabs="${a.id}"] .sv-dock__tabstrip`)!, 'dblclick');
        key(document.body, 'Escape');
        expect(calls.max).toEqual([]);
        expect(calls.restores).toBe(0);
    });
});
