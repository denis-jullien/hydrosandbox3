<!--
  WorkspaceDock — the dock (SvDockManager) filling the workspace: a slot per shown pane, its panel
  moved in by workspace/portals; the layout bound to the workspace store (load, a preset, a reopen, the
  plots' sync set it; every change in the dock — a drag, a close — goes back to it). In the app's look
  (dockTheme.css); a double-click on a tab bar maximizes, Esc restores, a right-click on a tab opens its
  menu (dockGestures, TabMenu); a floating window's Dock puts it back where it was; the time window
  strip takes no drops; DockEmpty when every panel is closed.
-->
<script lang="ts">
    import { fromStore } from 'svelte/store';
    import { SvDockManager, allManagerPaneIds, findLeafById, type DockManagerApi, type DockSide } from '@svgrid/grid';
    import './dockTheme.css';
    import type { Portals } from './portals';
    import { takesDrops, type PaneInfo } from './layout';
    import { workspace } from './store';
    import { dockGestures } from './dockGestures';
    import TabMenu from './TabMenu.svelte';
    import DockEmpty from './DockEmpty.svelte';

    let { portals, panes }: { portals: Portals; panes: PaneInfo[] } = $props();
    const ws = fromStore(workspace);
    // The graph setup's plots: panes added, removed, renamed.
    $effect(() => workspace.sync(panes));

    let api: DockManagerApi | null = null;
    let dockEl: HTMLElement | null = null;
    let menu = $state<{ paneId: string; tabsId: string; x: number; y: number; tiled: boolean } | null>(null);
    /** The dock's edge nearest a tab group (where its Auto-hide goes, as the library's group Auto-hide). */
    function nearestSide(tabsId: string): DockSide {
        const leaf = dockEl?.querySelector(`[data-dock-tabs="${CSS.escape(tabsId)}"]`)?.getBoundingClientRect();
        const box = dockEl?.getBoundingClientRect();
        if (!leaf || !box) return 'right';
        const gaps: [DockSide, number][] = [['left', leaf.left - box.left], ['right', box.right - leaf.right], ['top', leaf.top - box.top], ['bottom', box.bottom - leaf.bottom]];
        return gaps.reduce((a, b) => (b[1] < a[1] ? b : a))[0];
    }
    const menuLeaf = $derived(menu ? findLeafById(ws.current.dock, menu.tabsId) : null);
    const empty = $derived(allManagerPaneIds(ws.current.dock).length === 0);

    // The dock measured (at once, then as it resizes): presets sized to it, the time window strip kept
    // at its height, floating windows kept inside. And the gestures.
    const dock = (el: HTMLElement) => {
        dockEl = el;
        workspace.resized(el.clientWidth, el.clientHeight);
        const ro = new ResizeObserver(([e]) => workspace.resized(e.contentRect.width, e.contentRect.height));
        ro.observe(el);
        const gestures = dockGestures(el, {
            toggleMaximize: workspace.toggleMaximize,
            restore: workspace.restore,
            openTabMenu: (paneId, tabsId, x, y, tiled) => (menu = { paneId, tabsId, x, y, tiled }),
        });
        return () => {
            ro.disconnect();
            gestures();
            dockEl = null;
        };
    };
</script>

<!-- isolate: the dock's floating windows (z 100+) and fly-out (z 60) stay under the side drawers (z 40),
     the menus, pickers' lists and the Params sheet (z 50), which open above the whole page. -->
<div class="fcs-dock isolate h-full w-full rounded-md p-1.5">
    <div class="relative h-full w-full" {@attach dock}>
        <SvDockManager bind:workspace={() => ws.current.dock, (d) => workspace.changed(d, panes)} keepAlive={false} allowPopout={false}
            canDrop={(tabsId) => takesDrops(ws.current.dock, tabsId)}
            onDockWindow={(id) => workspace.dockWindow(id, panes)}
            onReady={(a) => (api = a)}>
            {#snippet pane(p)}
                <div class="h-full w-full" {@attach portals.slot(p.id)}></div>
            {/snippet}
        </SvDockManager>
        {#if empty}
            <div class="absolute inset-0 z-10"><DockEmpty onReset={() => workspace.reset(panes)} /></div>
        {/if}
    </div>
</div>

<TabMenu {menu} maximized={!!menu && ws.current.dock.maximizedLeaf === menu.tabsId} tiled={menu?.tiled ?? true}
    company={menuLeaf && menu ? menuLeaf.panes.map((p) => p.id).filter((id) => id !== menu?.paneId) : []}
    actions={{
        maximize: (tabsId) => workspace.toggleMaximize(tabsId),
        float: (paneId) => api?.float(paneId),
        autoHide: (paneId) => menu && workspace.autoHideTab(paneId, nearestSide(menu.tabsId), panes),
        close: (paneId) => api?.close(paneId),
    }}
    onClose={() => (menu = null)} />
