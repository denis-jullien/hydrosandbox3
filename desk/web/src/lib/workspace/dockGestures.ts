// The dock's gestures beyond SvDockManager's own: a double-click on a tiled group's tab bar maximizes
// it (or restores it), Esc restores a maximized group (an open edge fly-out closes first: the dock
// takes that Esc), and a right-click on a tab opens the tab's menu instead of the browser's (marked
// whether the tab is in the tiled area: a window's or an edge fly-out's tab can't be maximized there).
import { isTypingTarget } from '$lib/vessel/inputMapping';

export interface DockGestureActions {
    toggleMaximize(tabsId: string): void;
    /** Leaves a maximized group; false when there was none. */
    restore(): boolean;
    openTabMenu(paneId: string, tabsId: string, x: number, y: number, tiled: boolean): void;
}

export function dockGestures(el: HTMLElement, actions: DockGestureActions): () => void {
    const onDblclick = (e: MouseEvent) => {
        const target = e.target as Element | null;
        if (!target?.closest || target.closest('button')) return;
        const leaf = target.closest('.sv-dock__tabstrip')?.closest<HTMLElement>('[data-dock-tabs]');
        const surface = leaf?.closest<HTMLElement>('[data-dock-surface]')?.dataset.dockSurface ?? 'main';
        if (leaf && surface === 'main') actions.toggleMaximize(leaf.dataset.dockTabs!);
    };
    const onContextmenu = (e: MouseEvent) => {
        const tab = (e.target as Element | null)?.closest?.<HTMLElement>('[data-dock-tab]');
        const leaf = tab?.closest<HTMLElement>('[data-dock-tabs]');
        if (!tab || !leaf) return;
        e.preventDefault();
        const surface = leaf.closest<HTMLElement>('[data-dock-surface]')?.dataset.dockSurface ?? 'main';
        actions.openTabMenu(tab.dataset.dockTab!, leaf.dataset.dockTabs!, e.clientX, e.clientY, surface === 'main');
    };
    const view = el.ownerDocument.defaultView ?? window;
    const onKey = (e: KeyboardEvent) => {
        if (e.key !== 'Escape' || e.defaultPrevented || isTypingTarget(e.target as Element | null)) return;
        if (el.querySelector('.sv-dockmgr__stab.is-open')) return;
        if (actions.restore()) e.preventDefault();
    };
    el.addEventListener('dblclick', onDblclick);
    el.addEventListener('contextmenu', onContextmenu);
    view.addEventListener('keydown', onKey);
    return () => {
        el.removeEventListener('dblclick', onDblclick);
        el.removeEventListener('contextmenu', onContextmenu);
        view.removeEventListener('keydown', onKey);
    };
}
