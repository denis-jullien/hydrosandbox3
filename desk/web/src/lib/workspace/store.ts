// The workspace: where each pane is (the dock's state) and which panes the user closed, remembered
// per browser (localStorage 'fcs-workspace') and kept in step with the graph setup's plots. A known
// pane missing from the dock after a change was closed by the user (a tab's ×, a floating window's
// close — which closes all its panes in one event): it stays hidden until reopened from Panels.
// Changes from the dock arrive per pointer move while dragging: they are saved once they settle
// (and when the page goes away); a preset, a reset, a reopen or a sync at once. The dock's size (as
// last measured) sizes the presets — the time window strip, the plots tabbed on a small dock — and
// the strip keeps its height in px (a preset's, or where the user dragged it; saved with the layout)
// whatever the dock's. A pane floated out remembers where it was, for Dock.
import { get, writable } from 'svelte/store';
import { allManagerPaneIds, autoHidePaneToSide, toggleMaximizeLeaf, type DockManagerState, type DockSide } from '@svgrid/grid';
import {
    CLOSED_BY_DEFAULT, clearStaleMaximize, createIdGen, dockBack, floatOrigin, inTiledArea, isCompact, keepWindowsOnScreen, parseSaved,
    presetLayout, serialize, STRIP_PX, stripLeaf, stripShare, syncPanes, withStripShare,
    type DockSize, type FloatOrigin, type PaneInfo, type PresetName,
} from './layout';

export const WORKSPACE_KEY = 'fcs-workspace';
const SETTLE_MS = 300;
export interface WorkspaceState { dock: DockManagerState; hidden: ReadonlySet<string> }
type Storage_ = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

export function createWorkspace(storage: Storage_ | null) {
    const state = writable<WorkspaceState>({ dock: { main: null, floating: [], autoHide: [] }, hidden: new Set() });
    let waiting: ReturnType<typeof setTimeout> | null = null;
    let size: DockSize | null = null;
    // The time window strip's height (px) the user keeps: a preset's STRIP_PX, or where they dragged it;
    // saved with the layout, so a window of another height (now or next time) shows it the same.
    let stripPx: number = STRIP_PX;
    // A preset laid out before the dock was measured: redone for its size, unless changed since.
    let unsized: { name: PresetName; panes: readonly PaneInfo[]; dock: DockManagerState } | null = null;
    const origins = new Map<string, FloatOrigin | null>();   // floated pane → where it docks back (this session)
    const lay = (name: PresetName, panes: readonly PaneInfo[]): DockManagerState => {
        const dock = presetLayout(name, panes, size);
        unsized = size ? null : { name, panes, dock };
        stripPx = STRIP_PX;
        return dock;
    };
    /** The strip at `stripPx` of the dock's height (measured), the rest of the root column around it. */
    const keepStrip = (dock: DockManagerState): DockManagerState => {
        const share = stripShare(dock);
        if (share === null || !size) return dock;
        const want = Math.min(0.5, Math.max(0.01, stripPx / size.height));
        return Math.abs(want - share) > 1e-6 ? withStripShare(dock, want) : dock;
    };
    const save = (): void => {
        if (waiting) clearTimeout(waiting);
        waiting = null;
        const cur = get(state);
        try {
            storage?.setItem(WORKSPACE_KEY, serialize({ dock: cur.dock, hidden: [...cur.hidden], stripPx }));
        } catch {
            // storage full or blocked: the layout lasts the session
        }
    };
    const commit = (next: WorkspaceState): void => {
        state.set(next);
        save();
    };
    /** A change from the dock: saved once the changes settle (a drag sends one per pointer move). */
    const commitSettled = (next: WorkspaceState): void => {
        state.set(next);
        if (waiting) clearTimeout(waiting);
        waiting = setTimeout(save, SETTLE_MS);
    };
    const onlyKnown = (hidden: Iterable<string>, panes: readonly PaneInfo[]) => new Set([...hidden].filter((h) => panes.some((p) => p.id === h)));
    const withDefaults = (hidden: Iterable<string>, dock: DockManagerState) => {
        const present = new Set(allManagerPaneIds(dock));
        return new Set([...hidden, ...CLOSED_BY_DEFAULT.filter((id) => !present.has(id))]);
    };

    const reopen = (id: string, panes: readonly PaneInfo[]): void => {
        const cur = get(state);
        const hidden = new Set(cur.hidden);
        hidden.delete(id);
        commit({ dock: syncPanes(cur.dock, panes, hidden, isCompact(size)), hidden });
    };

    return {
        subscribe: state.subscribe,
        /** The saved layout reconciled with the known panes, else the Both preset. */
        load(panes: readonly PaneInfo[]): void {
            let saved = null;
            try {
                saved = parseSaved(storage?.getItem(WORKSPACE_KEY) ?? null);
            } catch {
                saved = null;
            }
            const hidden = withDefaults(onlyKnown(saved?.hidden ?? [], panes), saved?.dock ?? { main: null, floating: [], autoHide: [] });
            if (saved) stripPx = saved.stripPx ?? STRIP_PX;
            commit({ dock: saved ? keepStrip(syncPanes(saved.dock, panes, hidden, isCompact(size))) : lay('both', panes), hidden });
        },
        /** After a change in the dock: a known pane gone from it was closed; one floated out of the
         *  tiled area remembers where it was; a maximized group gone from it is no longer maximized. */
        changed(next: DockManagerState, panes: readonly PaneInfo[]): void {
            const was = get(state).dock;
            // The strip: a divider dragged (the root column's parts unchanged) sets the height it keeps;
            // parts added or removed around it keep that height.
            const same = (a: DockManagerState, b: DockManagerState) => a.main?.type === 'group' && b.main?.type === 'group'
                && a.main.children.map((c) => c.id).join() === b.main.children.map((c) => c.id).join();
            const share = stripShare(next);
            if (share !== null && size && same(was, next) && stripLeaf(was) && share !== stripShare(was)) stripPx = share * size.height;
            const dock = keepStrip(clearStaleMaximize(next));
            const floated = new Set(was.floating.flatMap((v) => v.leaf.panes.map((q) => q.id)));
            const leaving = next.floating.flatMap((w) => w.leaf.panes.map((p) => p.id)).filter((id) => !floated.has(id));
            for (const id of leaving) {
                const origin = floatOrigin(was.main, id);
                origins.set(id, origin && { ...origin, restore: { before: was.main, after: dock.main, panes: leaving } });
            }
            const present = new Set(allManagerPaneIds(dock));
            const hidden = new Set(get(state).hidden);
            for (const p of panes) if (!present.has(p.id)) hidden.add(p.id);
            commitSettled({ dock, hidden });
        },
        /** A floating window docked back where its pane was (else along the right edge). */
        dockWindow(windowId: string, panes: readonly PaneInfo[]): void {
            const cur = get(state);
            const win = cur.dock.floating.find((w) => w.id === windowId);
            if (!win) return;
            const shown = (win.leaf.panes[win.leaf.active] ?? win.leaf.panes[0])?.id;
            const dock = dockBack(cur.dock, windowId, (shown && origins.get(shown)) || null, createIdGen(cur.dock));
            for (const p of win.leaf.panes) origins.delete(p.id);
            commit({ dock: syncPanes(dock, panes, cur.hidden, isCompact(size)), hidden: cur.hidden });
        },
        /** A tiled group maximized, or restored when it is; a group outside the tiled area (a window, an
         *  edge fly-out) is not maximized (it showed maximized and in its window at once). */
        toggleMaximize(tabsId: string): void {
            const cur = get(state);
            if (cur.dock.maximizedLeaf !== tabsId && !inTiledArea(cur.dock, tabsId)) return;
            commit({ dock: toggleMaximizeLeaf(cur.dock, tabsId), hidden: cur.hidden });
        },
        /** One tab auto-hidden to a `side` of the dock (the library's Auto-hide hides the tab's whole group). */
        autoHideTab(paneId: string, side: DockSide, panes: readonly PaneInfo[]): void {
            const cur = get(state);
            const dock = keepStrip(clearStaleMaximize(autoHidePaneToSide(cur.dock, paneId, side, createIdGen(cur.dock))));
            commit({ dock: syncPanes(dock, panes, cur.hidden, isCompact(size)), hidden: cur.hidden });
        },
        /** Leaves a maximized group; false when there was none. */
        restore(): boolean {
            const cur = get(state);
            if (!cur.dock.maximizedLeaf) return false;
            commit({ dock: { ...cur.dock, maximizedLeaf: null }, hidden: cur.hidden });
            return true;
        },
        /** The graph setup changed: panes added, removed, renamed. */
        sync(panes: readonly PaneInfo[]): void {
            const cur = get(state);
            const hidden = onlyKnown(cur.hidden, panes);
            const dock = syncPanes(cur.dock, panes, hidden, isCompact(size));
            if (dock !== cur.dock || hidden.size !== cur.hidden.size) commit({ dock, hidden });
        },
        /** A preset; closed panes stay closed — except the viewer in the 3D preset (its point, and where
         *  /viewer lands). */
        preset(name: PresetName, panes: readonly PaneInfo[]): void {
            const hidden = new Set([...get(state).hidden, ...CLOSED_BY_DEFAULT]);
            if (name === '3d') hidden.delete('viewer');
            commit({ dock: lay(name, panes.filter((p) => !hidden.has(p.id))), hidden });
        },
        /** Every pane shown again, as Both (those closed by default closed). */
        reset(panes: readonly PaneInfo[]): void {
            commit({ dock: lay('both', panes), hidden: new Set(CLOSED_BY_DEFAULT) });
        },
        /** The dock measured `width` × `height` px: a preset laid out unmeasured redone for it, the time
         *  window strip kept at its height, floating windows kept inside. */
        resized(width: number, height: number): void {
            if (width <= 0 || height <= 0) return;            // not laid out (hidden, a test): no size
            const cur = get(state);
            size = { width, height };
            let dock = cur.dock;
            if (unsized && unsized.dock === cur.dock) dock = presetLayout(unsized.name, unsized.panes, size);
            unsized = null;
            dock = keepStrip(dock);
            dock = keepWindowsOnScreen(dock, width, height);
            if (dock !== cur.dock) commit({ dock, hidden: cur.hidden });
        },
        /** Writes a change still waiting to settle (the page going away). */
        flush(): void {
            if (waiting) save();
        },
        reopen,
    };
}

export const workspace = createWorkspace(typeof localStorage === 'undefined' ? null : localStorage);
