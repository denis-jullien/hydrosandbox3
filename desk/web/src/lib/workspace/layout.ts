// The workspace's panes and their layouts (the dock library's DockManagerState): the three presets,
// the dock kept in step with the graph setup's plots, and a saved layout read back.
import {
    addPaneToMain, allManagerIds, allManagerPaneIds, allPaneIds, dedupeManagerNodeIds, dockInto, dockLeafToEdge,
    dockManagerClosePane, dockNormalize, dockSetActive, dockSetSizes, dockWindowOnto, findLeafById, findTabsWithPane,
    type DockGroup, type DockManagerState, type DockNode, type DockPane, type DockTabs, type DockZone,
} from '@svgrid/grid';

export type PaneKind = 'viewer' | 'stats' | 'ranger' | 'plot' | 'diag' | 'inspect';
export interface PaneInfo { id: string; title: string; kind: PaneKind }
export type PresetName = '3d' | 'plots' | 'both';
export const PRESETS: PresetName[] = ['3d', 'plots', 'both'];

export const FIXED_PANES: readonly PaneInfo[] = [
    { id: 'viewer', title: '3D viewer', kind: 'viewer' },
    { id: 'stats', title: 'Stats', kind: 'stats' },
    { id: 'ranger', title: 'Time window', kind: 'ranger' },
];
/** The diagnostics — Actuators, Sensors, Plant, the statuses of /diagnostics — each a panel of its own, closed until opened from Panels. */
export const DIAG_PANES: readonly PaneInfo[] = [
    { id: 'diag:actuators', title: 'Actuators', kind: 'diag' },
    { id: 'diag:sensors', title: 'Sensors', kind: 'diag' },
    { id: 'diag:plant', title: 'Plant', kind: 'diag' },
    { id: 'diag:diagnostics', title: 'Diagnostics', kind: 'diag' },
];
/** The controller's document — its diagram, and what the selected block is made of — closed until opened from Panels. */
export const INSPECT_PANES: readonly PaneInfo[] = [
    { id: 'inspect:controller', title: 'Controller', kind: 'inspect' },
    { id: 'inspect:inspector', title: 'Inspector', kind: 'inspect' },
];
/** Panes closed on a first load, a preset and Reset. */
export const CLOSED_BY_DEFAULT: readonly string[] = [...DIAG_PANES, ...INSPECT_PANES].map((p) => p.id);
export const plotPaneId = (plotId: number): string => `plot:${plotId}`;

/** Every pane the workspace knows: the fixed ones, then one per plot in the setup's order, then the diagnostics and the controller's two. */
export function knownPanes(plots: readonly { id: number; title: string }[]): PaneInfo[] {
    return [...FIXED_PANES, ...plots.map((p) => ({ id: plotPaneId(p.id), title: p.title, kind: 'plot' as const })), ...DIAG_PANES, ...INSPECT_PANES];
}

/** Fresh node ids, unique against everything already in `state` (a restored layout included). */
export function createIdGen(state: DockManagerState): () => string {
    const taken = new Set(allManagerIds(state));
    let n = 0;
    return () => {
        let id: string;
        do id = `ws-${++n}`; while (taken.has(id));
        taken.add(id);
        return id;
    };
}

/** The dock's size in px (as the workspace last measured it). */
export interface DockSize { width: number; height: number }
/** The time window as a strip along the bottom: its height (no tab bar), its least when dragged. */
export const STRIP_PX = 56;
const STRIP_MIN_PX = 40;
/** Below this the presets tab the plots in one group (stacked, each would be a sliver). */
export const COMPACT: DockSize = { width: 1100, height: 650 };
export const isCompact = (size: DockSize | null | undefined): boolean => !!size && (size.width < COMPACT.width || size.height < COMPACT.height);
/** The strip's share of a dock `height` px high (a column's shares are of its height). */
const stripShareFor = (height: number): number => Math.min(0.3, Math.max(0.02, STRIP_PX / height));

const toPane = (p: PaneInfo): DockPane => (p.kind === 'ranger' ? { id: p.id, title: p.title, minSize: STRIP_MIN_PX } : { id: p.id, title: p.title });
const leaf = (id: string, panes: PaneInfo[]): DockTabs | null => (panes.length ? { type: 'tabs', id, panes: panes.map(toPane), active: 0 } : null);

/** A row or column of the parts present, their weights renormalized; null when none is. */
function split(id: string, direction: 'row' | 'column', parts: [DockNode | null, number][]): DockNode | null {
    const kept = parts.filter((p): p is [DockNode, number] => p[0] !== null);
    if (kept.length === 0) return null;
    const total = kept.reduce((a, [, w]) => a + w, 0);
    const group: DockGroup = { type: 'group', id, direction, children: kept.map(([n]) => n), sizes: kept.map(([, w]) => w / total) };
    return dockNormalize(group);
}

/** A preset for the known `panes`; with the dock's `size`, the time window a STRIP_PX strip and, on a
 *  small dock, the plots tabbed in one group. */
export function presetLayout(name: PresetName, panes: readonly PaneInfo[], size?: DockSize | null): DockManagerState {
    const of = (kind: PaneKind) => panes.filter((p) => p.kind === kind);
    const plots = of('plot');
    const plotParts = (weight: number): [DockNode | null, number][] => isCompact(size)
        ? [[leaf('ws-plots', plots), weight]]
        : plots.map((p) => [leaf(`ws-${p.id}`, [p]), weight / plots.length]);
    if (name === '3d') {
        return { main: leaf('ws-main', [...of('viewer'), ...of('stats'), ...plots, ...of('ranger')]), floating: [], autoHide: [] };
    }
    if (name === 'plots') {
        const strip = size ? stripShareFor(size.height) : 0.06, rest = (1 - strip) / 0.94;
        const main = split('ws-root', 'column', [[leaf('ws-stats', of('stats')), 0.16 * rest], ...plotParts(0.78 * rest), [leaf('ws-ranger', of('ranger')), strip]]);
        const viewer = leaf('ws-viewer', of('viewer'));
        return { main, floating: [], autoHide: viewer ? [{ id: 'ws-ah-viewer', side: 'right', leaf: viewer, size: 720 }] : [] };
    }
    const strip = size ? stripShareFor(size.height) : 0.08;
    const right = split('ws-right', 'column', [[leaf('ws-stats', of('stats')), isCompact(size) ? 0.3 : 0.2], ...plotParts(isCompact(size) ? 0.7 : 0.8)]);
    const top = split('ws-top', 'row', [[leaf('ws-viewer', of('viewer')), 0.55], [right, 0.45]]);
    return { main: split('ws-root', 'column', [[top, 1 - strip], [leaf('ws-ranger', of('ranger')), strip]]), floating: [], autoHide: [] };
}

const rangerOnly = (n: DockNode | undefined): n is DockTabs => !!n && n.type === 'tabs' && n.panes.length === 1 && n.panes[0].id === 'ranger';

/** The time window strip: the time window alone as the last child of the root column (the presets'
 *  bottom strip — no tab bar, no drops, a height kept in px). Alone anywhere else it is a plain group. */
export function stripLeaf(state: DockManagerState): DockTabs | null {
    const root = state.main;
    if (!root || root.type !== 'group' || root.direction !== 'column') return null;
    const last = root.children[root.children.length - 1];
    return rangerOnly(last) ? last : null;
}

/** The strip's share of the root column, or null when there is no strip. */
export function stripShare(state: DockManagerState): number | null {
    return stripLeaf(state) ? (state.main as DockGroup).sizes[(state.main as DockGroup).sizes.length - 1] : null;
}

/** The strip at `share` of the root column, the others sharing the rest as they did. */
export function withStripShare(state: DockManagerState, share: number): DockManagerState {
    if (!stripLeaf(state)) return state;
    const root = state.main as DockGroup;
    const i = root.sizes.length - 1;
    const others = 1 - root.sizes[i];
    const sizes = root.sizes.map((v, j) => (j === i ? share : others > 0 ? (v / others) * (1 - share) : (1 - share) / i));
    return { ...state, main: dockSetSizes(root, root.id, sizes) };
}

/** Whether a tab group takes drops: not the time window strip (a plot dropped there would hide it
 *  behind a tab); any other, the time window alone elsewhere or a tab of the 3D group included. */
export function takesDrops(state: DockManagerState, tabsId: string): boolean {
    return stripLeaf(state)?.id !== tabsId;
}

/** Where a floated pane docks back: a tab with the panes it left (`center`), else beside the node
 *  before it (right / below) or after it (left / above), at the share it had. With `restore`: the tiled
 *  area before and after the float, the panes it took — docked with nothing else changed, the layout
 *  comes back as it was. */
export interface FloatOrigin {
    neighbour: string;
    zone: DockZone;
    share?: number;
    restore?: { before: DockNode | null; after: DockNode | null; panes: string[] };
}

/** The pane shown nearest a side of a node: in its last leaf (`last`) or its first. */
function edgePane(n: DockNode, last: boolean): string | undefined {
    if (n.type === 'tabs') return (n.panes[n.active] ?? n.panes[0])?.id;
    return n.children.length ? edgePane(n.children[last ? n.children.length - 1 : 0], last) : undefined;
}

/** Where a pane about to float sits in `main`, as a FloatOrigin (null when it is all there is). */
export function floatOrigin(main: DockNode | null, paneId: string): FloatOrigin | null {
    const at = main ? findTabsWithPane(main, paneId) : null;
    if (!main || !at) return null;
    const other = at.panes[at.active]?.id !== paneId ? at.panes[at.active]?.id : at.panes.find((p) => p.id !== paneId)?.id;
    if (other) return { neighbour: other, zone: 'center' };
    const parent = parentGroup(main, at.id);
    if (!parent) return null;
    const i = parent.children.findIndex((c) => c.id === at.id);
    const row = parent.direction === 'row';
    const before = i > 0 ? edgePane(parent.children[i - 1], true) : undefined;
    if (before) return { neighbour: before, zone: row ? 'right' : 'bottom', share: parent.sizes[i] };
    const after = i < parent.children.length - 1 ? edgePane(parent.children[i + 1], false) : undefined;
    return after ? { neighbour: after, zone: row ? 'left' : 'top', share: parent.sizes[i] } : null;
}

/** `leaf` put back beside the leaf `targetId`, on its `zone` side, in the nearest group holding it that
 *  runs the zone's way (beside the child holding it), at `share` of that group, the others scaled to
 *  make room; null when no group holding it runs that way. */
function insertBeside(root: DockNode, targetId: string, leaf: DockTabs, zone: Exclude<DockZone, 'center'>, share: number): DockNode | null {
    const direction = zone === 'left' || zone === 'right' ? 'row' : 'column';
    const after = zone === 'right' || zone === 'bottom';
    const walk = (n: DockNode): DockNode | null => {
        if (n.type === 'tabs') return null;
        for (let k = 0; k < n.children.length; k++) {
            const r = walk(n.children[k]);
            if (r) return { ...n, children: n.children.map((c, j) => (j === k ? r : c)) };
        }
        const i = n.children.findIndex((c) => hasLeaf(c, targetId));
        if (i < 0 || n.direction !== direction) return null;
        const at = after ? i + 1 : i;
        const scaled = n.sizes.map((v) => v * (1 - share));
        return { ...n, children: [...n.children.slice(0, at), leaf, ...n.children.slice(at)], sizes: [...scaled.slice(0, at), share, ...scaled.slice(at)] };
    };
    return walk(root);
}

const sameTree = (a: DockNode | null, b: DockNode | null) => JSON.stringify(a) === JSON.stringify(b);

/** A floating window docked back where it came from (`origin`): the layout before the float when nothing
 *  else changed since; else a tab with its neighbour, or beside it at its old share (in the nearest group
 *  running its way, else along that edge of the tiled area); with no origin, or its neighbour gone from
 *  the tiled area, along the right edge. */
export function dockBack(state: DockManagerState, windowId: string, origin: FloatOrigin | null, gen: () => string): DockManagerState {
    const win = state.floating.find((w) => w.id === windowId);
    if (!win) return state;
    const floating = state.floating.filter((w) => w.id !== windowId);
    const r = origin?.restore;
    const panes = win.leaf.panes.map((p) => p.id);
    if (r && sameTree(state.main, r.after) && panes.length === r.panes.length && panes.every((id) => r.panes.includes(id))) {
        return { ...state, main: r.before, floating };
    }
    const target = origin && state.main ? findTabsWithPane(state.main, origin.neighbour) : null;
    if (!origin || !target || !state.main) return { ...state, main: dockLeafToEdge(state.main, win.leaf, 'right', gen), floating };
    if (origin.zone !== 'center' && origin.share !== undefined) {
        const main = insertBeside(state.main, target.id, win.leaf, origin.zone, origin.share)
            ?? dockLeafToEdge(state.main, win.leaf, origin.zone, gen, origin.share);
        return { ...state, main, floating };
    }
    return dockWindowOnto(state, windowId, target.id, origin.zone, gen);
}

function hasLeaf(n: DockNode, id: string): boolean {
    return n.id === id || (n.type === 'group' && n.children.some((c) => hasLeaf(c, id)));
}

/** Whether a tab group is in the tiled area (not a floating window's nor an edge fly-out's). */
export function inTiledArea(state: DockManagerState, tabsId: string): boolean {
    return !!state.main && hasLeaf(state.main, tabsId);
}

/** No maximized group unless it is in the tiled area (auto-hidden or floated, it stayed maximized and
 *  showed in two places). The same object back when nothing changes. */
export function clearStaleMaximize(state: DockManagerState): DockManagerState {
    const id = state.maximizedLeaf;
    if (!id || (state.main && hasLeaf(state.main, id))) return state;
    return { ...state, maximizedLeaf: null };
}

function retitleLeaf(l: DockTabs, known: Map<string, PaneInfo>): DockTabs {
    let changed = false;
    const panes = l.panes.map((p) => {
        const title = known.get(p.id)?.title;
        if (title === undefined || title === p.title) return p;
        changed = true;
        return { ...p, title };
    });
    return changed ? { ...l, panes } : l;
}
function retitleNode(n: DockNode, known: Map<string, PaneInfo>): DockNode {
    if (n.type === 'tabs') return retitleLeaf(n, known);
    let changed = false;
    const children = n.children.map((c) => {
        const r = retitleNode(c, known);
        if (r !== c) changed = true;
        return r;
    });
    return changed ? { ...n, children } : n;
}
function retitle(s: DockManagerState, known: Map<string, PaneInfo>): DockManagerState {
    const main = s.main && retitleNode(s.main, known);
    const floating = s.floating.map((w) => { const l = retitleLeaf(w.leaf, known); return l === w.leaf ? w : { ...w, leaf: l }; });
    const autoHide = s.autoHide.map((e) => { const l = retitleLeaf(e.leaf, known); return l === e.leaf ? e : { ...e, leaf: l }; });
    const same = main === s.main && floating.every((w, i) => w === s.floating[i]) && autoHide.every((e, i) => e === s.autoHide[i]);
    return same ? s : { ...s, main, floating, autoHide };
}

function parentGroup(n: DockNode, childId: string): DockGroup | null {
    if (n.type === 'tabs') return null;
    if (n.children.some((c) => c.id === childId)) return n;
    for (const c of n.children) {
        const g = parentGroup(c, childId);
        if (g) return g;
    }
    return null;
}

/** The Inspector's share of the group it opens beside: narrow, to be read next to the diagram or the 3D view. */
const INSPECTOR_SHARE = 0.4;

/** A pane docked right of the viewer (of the group holding `anchor`) with `share` of that group's
 *  width, 30 % unless said (the group keeps the rest, the rest of the row unmoved); a tab of the
 *  first group when `anchor` is not docked. */
function besideViewer(s: DockManagerState, pane: DockPane, gen: () => string, share = 0.3, anchor = 'viewer'): DockManagerState {
    const viewer = s.main ? findTabsWithPane(s.main, anchor) : null;
    if (!s.main || !viewer) return addPaneToMain(s, pane, gen);
    // The sizes before, by child id: the row's other children keep theirs whatever the dock does on insert.
    const before = parentGroup(s.main, viewer.id);
    const was = new Map(before ? before.children.map((c, i) => [c.id, before.sizes[i]] as const) : []);
    let main = dockInto(s.main, viewer.id, pane, 'right', gen);
    const leaf = findTabsWithPane(main, pane.id)!;
    const row = parentGroup(main, leaf.id);
    if (row) {
        // Extended: the viewer's row took the new pane (its former siblings are in it); else a new row
        // [viewer, pane] wraps the viewer and splits its whole share.
        const extended = row.children.some((c) => c.id !== viewer.id && c.id !== leaf.id && was.has(c.id));
        const whole = extended ? (was.get(viewer.id) ?? 0) : 1;
        const sizes = row.children.map((c) => (c.id === viewer.id ? whole * (1 - share) : c.id === leaf.id ? whole * share : (was.get(c.id) ?? 0)));
        main = dockSetSizes(main, row.id, sizes);
    }
    return { ...s, main };
}

/** The dock in step with the known panes: panes of deleted plots removed, titles current, a known
 *  pane neither shown nor hidden added — a plot next to the last plot (one more tab where the plots
 *  are tabbed or the dock is `compact`, behind the tab in front, else below it), a diagnostics panel with the others (else right of the viewer),
 *  the Controller a tab of the viewer's group, in front, and the Inspector right of it (of the viewer when the Controller is not docked), anything else as
 *  a tab of the first group.
 *  The same object back when nothing changed. */
export function syncPanes(state: DockManagerState, panes: readonly PaneInfo[], hidden: ReadonlySet<string>, compact = false): DockManagerState {
    const known = new Map(panes.map((p) => [p.id, p]));
    let s = state;
    for (const id of allManagerPaneIds(s)) if (!known.has(id)) s = dockManagerClosePane(s, id);
    s = retitle(s, known);
    const present = new Set(allManagerPaneIds(s));
    let gen: (() => string) | null = null;
    for (const p of panes) {
        if (present.has(p.id) || hidden.has(p.id)) continue;
        gen ??= createIdGen(s);
        if (p.kind === 'diag') {
            // With another diagnostics panel docked: one more tab of its group (in front); else right of the viewer.
            const other = s.main ? allPaneIds(s.main).find((id) => id.startsWith('diag:')) : undefined;
            const group = other && s.main ? findTabsWithPane(s.main, other) : null;
            s = group && s.main ? { ...s, main: dockInto(s.main, group.id, toPane(p), 'center', gen) } : besideViewer(s, toPane(p), gen);
            present.add(p.id);
            continue;
        }
        if (p.id === 'inspect:controller') {
            // Where the 3D view is: the diagram takes its place, in front, and gives it back by its tab.
            const viewer = s.main ? findTabsWithPane(s.main, 'viewer') : null;
            if (viewer && s.main) {
                const main = dockInto(s.main, viewer.id, toPane(p), 'center', gen);
                const group = findTabsWithPane(main, p.id)!;
                s = { ...s, main: dockSetActive(main, group.id, group.panes.findIndex((q) => q.id === p.id)) };
            } else s = addPaneToMain(s, toPane(p), gen);
            present.add(p.id);
            continue;
        }
        if (p.id === 'inspect:inspector') {
            // Beside what it is read with: the diagram, else the 3D view.
            const anchor = present.has('inspect:controller') && s.main && findTabsWithPane(s.main, 'inspect:controller') ? 'inspect:controller' : 'viewer';
            s = besideViewer(s, toPane(p), gen, INSPECTOR_SHARE, anchor);
            present.add(p.id);
            continue;
        }
        const lastPlot = p.kind === 'plot' && s.main ? allPaneIds(s.main).filter((id) => id.startsWith('plot:')).at(-1) : undefined;
        const target = lastPlot && s.main ? findTabsWithPane(s.main, lastPlot) : null;
        if (target && s.main && (target.panes.length > 1 || compact)) {
            // One more tab, the one in front kept (in 3D the viewer: a new plot must not hide it).
            const front = target.panes[target.active]?.id;
            let main = dockInto(s.main, target.id, toPane(p), 'center', gen);
            const leaf = findTabsWithPane(main, p.id)!;
            main = dockSetActive(main, leaf.id, Math.max(0, leaf.panes.findIndex((q) => q.id === front)));
            s = { ...s, main };
        } else {
            s = target && s.main ? { ...s, main: dockInto(s.main, target.id, toPane(p), 'bottom', gen) } : addPaneToMain(s, toPane(p), gen);
        }
        present.add(p.id);
    }
    return s;
}

/** A saved workspace: the dock, the panes closed, the time window strip's height the user keeps (px). */
export interface SavedWorkspace { dock: DockManagerState; hidden: string[]; stripPx?: number }

const isPane = (p: unknown): boolean => !!p && typeof (p as DockPane).id === 'string' && typeof (p as DockPane).title === 'string';
const isLeaf = (n: unknown): n is DockTabs => {
    const t = n as DockTabs;
    return !!t && t.type === 'tabs' && typeof t.id === 'string' && Array.isArray(t.panes) && t.panes.every(isPane) && typeof t.active === 'number';
};
function isNode(n: unknown): n is DockNode {
    if (isLeaf(n)) return true;
    const g = n as DockGroup;
    return !!g && g.type === 'group' && typeof g.id === 'string' && (g.direction === 'row' || g.direction === 'column')
        && Array.isArray(g.children) && g.children.length > 0 && g.children.every(isNode)
        && Array.isArray(g.sizes) && g.sizes.length === g.children.length && g.sizes.every((x) => typeof x === 'number');
}
const isNum = (x: unknown): boolean => typeof x === 'number' && Number.isFinite(x);

/** A saved workspace, or null when it cannot be read (then the caller takes the Both preset). */
export function parseSaved(raw: string | null): SavedWorkspace | null {
    if (!raw) return null;
    try {
        const v = JSON.parse(raw) as { version?: unknown; dock?: Record<string, unknown>; hidden?: unknown };
        const d = v?.dock;
        if (v?.version !== 1 || !d || !(d.main === null || isNode(d.main)) || !Array.isArray(d.floating) || !Array.isArray(d.autoHide)) return null;
        const floatingOk = d.floating.every((w: Record<string, unknown>) => w && typeof w.id === 'string' && isLeaf(w.leaf) && [w.x, w.y, w.width, w.height, w.z].every(isNum));
        const autoHideOk = d.autoHide.every((e: Record<string, unknown>) => e && typeof e.id === 'string' && isLeaf(e.leaf) && ['left', 'right', 'top', 'bottom'].includes(e.side as string) && isNum(e.size));
        if (!floatingOk || !autoHideOk) return null;
        // Empty tab groups dropped (a blank group, an empty window or edge tab); a pane in two places
        // refused (the dock keys its tabs by pane id); a pane shown is not closed.
        const nonEmpty = <T extends { leaf: DockTabs }>(list: T[]) => list.filter((x) => x.leaf.panes.length > 0);
        const dock = {
            main: d.main ? dockNormalize(d.main as DockNode) : null,
            floating: nonEmpty(d.floating), autoHide: nonEmpty(d.autoHide), maximizedLeaf: null,
        } as DockManagerState;
        const paneIds = allManagerPaneIds(dock);
        if (new Set(paneIds).size !== paneIds.length) return null;
        const hidden = Array.isArray(v.hidden) ? v.hidden.filter((h): h is string => typeof h === 'string' && !paneIds.includes(h)) : [];
        const stripPx = typeof (v as { stripPx?: unknown }).stripPx === 'number' && Number.isFinite((v as { stripPx: number }).stripPx) && (v as { stripPx: number }).stripPx > 0
            ? (v as { stripPx: number }).stripPx : undefined;
        return { dock: dedupeManagerNodeIds(dock), hidden, ...(stripPx !== undefined ? { stripPx } : {}) };
    } catch {
        return null;
    }
}

/** Floating windows inside a `width` × `height` dock, no larger than it (a layout saved on a larger
 *  monitor put them out of reach — and a viewer in one still counted as visible). The same object
 *  back when all are inside. */
export function keepWindowsOnScreen(state: DockManagerState, width: number, height: number): DockManagerState {
    let changed = false;
    const floating = state.floating.map((w) => {
        const fw = Math.min(w.width, width), fh = Math.min(w.height, height);
        const x = Math.max(0, Math.min(w.x, width - fw)), y = Math.max(0, Math.min(w.y, height - fh));
        if (x === w.x && y === w.y && fw === w.width && fh === w.height) return w;
        changed = true;
        return { ...w, x, y, width: fw, height: fh };
    });
    return changed ? { ...state, floating } : state;
}

export const serialize = (w: SavedWorkspace): string => JSON.stringify({ version: 1, dock: w.dock, hidden: w.hidden, stripPx: w.stripPx });

/** `?layout=3d|plots|both` (the /viewer redirect asks for 3d). */
export function presetFromQuery(search: URLSearchParams): PresetName | null {
    const v = search.get('layout');
    return PRESETS.includes(v as PresetName) ? (v as PresetName) : null;
}

/** Where /viewer goes: the workspace's 3D preset, its other parameters kept (?port=, dev flags). */
export function viewerRedirect(search: string): string {
    const q = new URLSearchParams(search);
    q.set('layout', '3d');
    return `/?${q}`;
}

/** The workspace's URL once ?layout= is applied: the other parameters kept. */
export function withoutLayout(search: string): string {
    const q = new URLSearchParams(search);
    q.delete('layout');
    const rest = q.toString();
    return rest ? `/?${rest}` : '/';
}
