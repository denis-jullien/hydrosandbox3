// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';
import TabMenu from './TabMenu.svelte';
import DockEmpty from './DockEmpty.svelte';

let cleanup: (() => void)[] = [];
afterEach(() => {
    for (const f of cleanup.splice(0)) f();
    document.body.replaceChildren();
});

async function open(maximized = false, company: string[] = [], tiled = true) {
    const calls: string[] = [];
    let closed = 0;
    const props = $state({
        menu: { paneId: 'p', tabsId: 't', x: 20, y: 30 } as { paneId: string; tabsId: string; x: number; y: number } | null,
        maximized,
        company,
        tiled,
        actions: {
            maximize: (id: string) => calls.push(`maximize ${id}`),
            float: (id: string) => calls.push(`float ${id}`),
            autoHide: (id: string) => calls.push(`autoHide ${id}`),
            close: (id: string) => calls.push(`close ${id}`),
        },
        onClose: () => closed++,
    });
    const target = document.body.appendChild(document.createElement('div'));
    const c = mount(TabMenu, { target, props });
    flushSync();
    await tick();
    cleanup.push(() => unmount(c));
    const items = () => [...document.querySelectorAll('[role="menuitem"]')].map((i) => i.textContent?.trim());
    const choose = async (label: string) => {
        [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((i) => i.textContent?.trim() === label)!.click();
        flushSync();
        await tick();
    };
    return { calls, items, choose, closed: () => closed, props };
}

describe('TabMenu', () => {
    it('Maximize, Float, Auto-hide, Close; Close Others when the group has more', async () => {
        expect((await open()).items()).toEqual(['Maximize', 'Float', 'Auto-hide', 'Close']);
        cleanup.splice(0).forEach((f) => f());
        expect((await open(true, ['q'])).items()).toEqual(['Restore', 'Float', 'Auto-hide', 'Close', 'Close others']);
    });

    it('a tab outside the tiled area (a window, an edge fly-out): Close and Close others only', async () => {
        expect((await open(false, ['q'], false)).items()).toEqual(['Close', 'Close others']);
    });

    it('each item acts on the tab (or its group) and closes the menu', async () => {
        const m = await open(false, ['q', 'r']);
        await m.choose('Float');
        await m.choose('Close others');
        expect(m.calls).toEqual(['float p', 'close q', 'close r']);
        expect(m.closed()).toBeGreaterThan(0);
    });

    it("Maximize acts on the tab's group", async () => {
        const m = await open();
        await m.choose('Maximize');
        expect(m.calls).toEqual(['maximize t']);
    });
});

describe('TabMenu closing', () => {
    it('re-positioning while it closes (the menu gone) throws nothing', async () => {
        const errors: unknown[] = [];
        const onError = (e: ErrorEvent) => errors.push(e.error ?? e.message);
        window.addEventListener('error', onError);
        const m = await open();
        m.props.menu = null;
        flushSync();
        for (const type of ['resize', 'scroll']) window.dispatchEvent(new Event(type));
        await new Promise((r) => setTimeout(r, 50));
        window.removeEventListener('error', onError);
        expect(errors).toEqual([]);
    });
});

describe('DockEmpty', () => {
    it('says the panels are closed and offers Reset', () => {
        let reset = 0;
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(DockEmpty, { target, props: { onReset: () => reset++ } });
        cleanup.push(() => unmount(c));
        expect(target.textContent).toContain('No panels open');
        target.querySelector<HTMLButtonElement>('button')!.click();
        expect(reset).toBe(1);
    });
});
