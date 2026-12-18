// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { createRawSnippet, flushSync, mount, unmount } from 'svelte';
import { SvDockManager, dockGroup, dockPane, dockTabs, type DockManagerState, type DockTabs } from '@svgrid/grid';
import { observeCancelledAnimations } from '$lib/testing/animations';

observeCancelledAnimations();

// The dock library's Maximize button, as the workspace uses it (patches/@svgrid+grid+3.0.6.patch).
describe('@svgrid/grid SvDockManager', () => {
    it('restores a maximized panel without an error', () => {
        const a = dockTabs([dockPane('a', 'A')]), b = dockTabs([dockPane('b', 'B')]);
        const props = $state({
            workspace: { main: dockGroup('row', [a, b]), floating: [], autoHide: [], maximizedLeaf: a.id } as DockManagerState,
            pane: createRawSnippet(() => ({ render: () => '<div></div>' })),
        });
        const errors: unknown[] = [];
        const onError = (e: ErrorEvent) => errors.push(e.error ?? e.message);
        window.addEventListener('error', onError);
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(SvDockManager, { target, props });
        flushSync();
        let thrown: unknown = null;
        try {
            (target.querySelector('button[aria-label="Maximize panel"]') as HTMLButtonElement).click();
            flushSync();
        } catch (e) {
            thrown = e;
        }
        window.removeEventListener('error', onError);
        expect(props.workspace.maximizedLeaf ?? null).toBeNull();
        expect([thrown, ...errors].filter(Boolean)).toEqual([]);
        unmount(c);
        target.remove();
    });

    it('keeps its edge fly-out open for presses and Esc from an element marked data-keep-flyout (a side drawer)', () => {
        const props = $state({
            workspace: {
                main: dockTabs([dockPane('a', 'A')]), floating: [],
                autoHide: [{ id: 'e', side: 'right', leaf: dockTabs([dockPane('viewer', '3D viewer')]), size: 300 }],
            } as DockManagerState,
            pane: createRawSnippet(() => ({ render: () => '<div></div>' })),
        });
        const target = document.createElement('div');
        document.body.appendChild(target);
        const drawer = document.createElement('aside');
        drawer.setAttribute('data-keep-flyout', '');
        const field = document.createElement('input');
        drawer.appendChild(field);
        document.body.appendChild(drawer);
        const c = mount(SvDockManager, { target, props });
        flushSync();
        (target.querySelector('.sv-dockmgr__stab') as HTMLButtonElement).click();
        flushSync();
        // The strip tab's is-open follows the dock's state at once (the fly-out element itself leaves with an animation).
        const open = () => target.querySelector('.sv-dockmgr__stab.is-open') !== null;
        expect(open()).toBe(true);
        field.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, composed: true }));
        field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        flushSync();
        expect(open()).toBe(true);
        document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
        flushSync();
        expect(open()).toBe(false);
        unmount(c);
        target.remove();
        drawer.remove();
    });

    // A tab dragged (pointer events, as the dock does) from `from` and released over `over` at (x, y);
    // happy-dom lays nothing out, so elementFromPoint is stubbed and every rect is at 0,0.
    function drag(from: Element, over: Element, x: number, y: number) {
        const real = document.elementFromPoint;
        document.elementFromPoint = () => over;
        try {
            from.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, clientX: 0, clientY: 0 }));
            window.dispatchEvent(new PointerEvent('pointermove', { clientX: x, clientY: y }));
            flushSync();
            const guide = !!over.closest('[data-dock-tabs]')?.querySelector('.sv-dock__dropzone');
            window.dispatchEvent(new PointerEvent('pointerup', { clientX: x, clientY: y }));
            flushSync();
            return { guide };
        } finally {
            document.elementFromPoint = real;
        }
    }
    function mountDock(extra: Record<string, unknown> = {}, ws?: DockManagerState) {
        const a = dockTabs([dockPane('a', 'A')]), b = dockTabs([dockPane('b', 'B')]);
        const props = $state({
            workspace: ws ?? ({ main: dockGroup('row', [a, b]), floating: [], autoHide: [] } as DockManagerState),
            pane: createRawSnippet(() => ({ render: () => '<div class="pane"></div>' })),
            ...extra,
        });
        const target = document.body.appendChild(document.createElement('div'));
        const c = mount(SvDockManager, { target, props });
        flushSync();
        return { props, target, a, b, destroy: () => { unmount(c); target.remove(); } };
    }
    const tabOf = (t: HTMLElement, id: string) => t.querySelector(`[data-dock-tab="${id}"]`)!;
    const leafOf = (t: HTMLElement, tabs: DockTabs) => t.querySelector(`[data-dock-tabs="${tabs.id}"] .sv-dock__content`)!;

    it('a tab dropped on a group but off its guide chips stays where it was (no floating window)', () => {
        const d = mountDock();
        drag(tabOf(d.target, 'a'), leafOf(d.target, d.b), 200, 200);
        expect(d.props.workspace.floating).toEqual([]);
        expect(d.props.workspace.main).toMatchObject({ type: 'group', children: [{ id: d.a.id }, { id: d.b.id }] });
        d.destroy();
    });

    it('a tab dropped on a guide chip still docks there', () => {
        const d = mountDock();
        drag(tabOf(d.target, 'a'), leafOf(d.target, d.b), 5, 5);
        expect(d.props.workspace.main).toMatchObject({ type: 'tabs', panes: [{ id: 'b' }, { id: 'a' }] });
        d.destroy();
    });

    it('a group canDrop refuses shows no guide and takes no drop', () => {
        const a = dockTabs([dockPane('a', 'A')]), r = { ...dockTabs([dockPane('r', 'R')]), id: 'refused' };
        const e = mountDock({ canDrop: (tabsId: string) => tabsId !== 'refused' }, { main: dockGroup('column', [a, r]), floating: [], autoHide: [] });
        const { guide } = drag(tabOf(e.target, 'a'), leafOf(e.target, r), 5, 5);
        expect(guide).toBe(false);
        expect(e.props.workspace.main).toMatchObject({ type: 'group', children: [{ id: a.id }, { id: 'refused' }] });
        e.destroy();
    });

    it("a floating window has one header — its title bar — with a Dock button that asks the app", () => {
        const docked: string[] = [];
        const w = { id: 'w1', leaf: dockTabs([dockPane('f', 'Floating')]), x: 10, y: 10, width: 300, height: 200, z: 1 };
        const d = mountDock({ onDockWindow: (id: string) => docked.push(id) }, { main: dockTabs([dockPane('a', 'A')]), floating: [w], autoHide: [] } as DockManagerState);
        const win = d.target.querySelector('.sv-dockmgr__window')!;
        expect(win.querySelector('.sv-dock__tab')).toBeNull();
        expect(win.querySelector('.sv-dockmgr__wintitle')?.textContent).toBe('Floating');
        (win.querySelector('button[aria-label="Dock window"]') as HTMLButtonElement).click();
        expect(docked).toEqual(['w1']);
        d.destroy();
    });

    it('a tab dropped outside the dock, or on the gap between two groups, stays where it was (floating is Float\'s)', () => {
        const d = mountDock();
        const outside = document.body.appendChild(document.createElement('div'));
        drag(tabOf(d.target, 'a'), outside, 5, 5);
        drag(tabOf(d.target, 'a'), d.target.querySelector('.sv-dock__splitter')!, 5, 5);
        expect(d.props.workspace.floating).toEqual([]);
        expect(d.props.workspace.main).toMatchObject({ type: 'group', children: [{ id: d.a.id }, { id: d.b.id }] });
        outside.remove();
        d.destroy();
    });

    it("a divider honours a pane's own minimum below the global one (the time window strip: 40 px, not 80)", () => {
        const a = dockTabs([dockPane('a', 'A')]), strip = dockTabs([{ ...dockPane('r', 'R'), minSize: 40 }]);
        const d = mountDock({}, { main: { ...dockGroup('column', [a, strip]), sizes: [0.9, 0.1] }, floating: [], autoHide: [] } as DockManagerState);
        const group = d.target.querySelector<HTMLElement>('.sv-dock__group')!;
        group.getBoundingClientRect = () => ({ x: 0, y: 0, left: 0, top: 0, width: 400, height: 800, right: 400, bottom: 800, toJSON: () => ({}) }) as DOMRect;
        const splitter = d.target.querySelector('.sv-dock__splitter')!;
        splitter.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, cancelable: true, button: 0, clientY: 720 }));
        window.dispatchEvent(new PointerEvent('pointermove', { clientY: 790 }));
        window.dispatchEvent(new PointerEvent('pointerup', { clientY: 790 }));
        flushSync();
        const sizes = (d.props.workspace.main as ReturnType<typeof dockGroup>).sizes;
        expect(sizes[1] * 800).toBeCloseTo(40, 0);
        d.destroy();
    });
});
