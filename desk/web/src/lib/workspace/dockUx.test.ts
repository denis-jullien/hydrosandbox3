import { describe, expect, it } from 'vitest';
import { allPaneIds, autoHideLeaf, dockManagerClosePane, findTabsWithPane, floatPane, toggleMaximizeLeaf, type DockGroup, type DockManagerState, type DockNode } from '@svgrid/grid';
const dockManagerClose = dockManagerClosePane;
import { dockInto } from '@svgrid/grid';
import { clearStaleMaximize, createIdGen, dockBack, floatOrigin, knownPanes, presetLayout, STRIP_PX, stripShare, syncPanes, takesDrops, withStripShare } from './layout';

const plots = [{ id: 0, title: 'A' }, { id: 1, title: 'B' }, { id: 2, title: 'C' }];
const panes = knownPanes(plots).filter((p) => p.kind !== 'diag');
const big = { width: 1400, height: 900 }, small = { width: 900, height: 600 };

/** The share of its group a pane's node has (the node holding it, a direct child). */
function share(main: DockNode, paneId: string): number {
    const walk = (n: DockNode): number | null => {
        if (n.type === 'tabs') return null;
        const i = n.children.findIndex((c) => c.type === 'tabs' && c.panes.some((p) => p.id === paneId));
        if (i >= 0) return n.sizes[i];
        for (const c of n.children) {
            const r = walk(c);
            if (r !== null) return r;
        }
        return null;
    };
    return walk(main) ?? 1;
}
/** The panes of the tab groups sharing a group with a pane's tab group (direct children only). */
function siblings(main: DockNode, paneId: string): string[] {
    const walk = (n: DockNode): string[] | null => {
        if (n.type === 'tabs') return null;
        if (n.children.some((c) => c.type === 'tabs' && c.panes.some((p) => p.id === paneId)))
            return n.children.flatMap((c) => (c.type === 'tabs' ? c.panes.map((p) => p.id) : []));
        for (const c of n.children) {
            const r = walk(c);
            if (r) return r;
        }
        return null;
    };
    return walk(main) ?? [];
}
const floated = (s: DockManagerState, paneId: string) => floatPane(s, paneId, { x: 10, y: 10, width: 300, height: 200 }, createIdGen(s));

describe('presets sized to the dock', () => {
    it('the time window a 56 px strip of the dock height (Both and Plots)', () => {
        for (const name of ['both', 'plots'] as const) {
            const s = presetLayout(name, panes, big);
            expect(share(s.main!, 'ranger') * big.height).toBeCloseTo(STRIP_PX, 0);
        }
    });

    it('a small dock tabs the plots in one group (Both and Plots); a big one stacks them', () => {
        for (const name of ['both', 'plots'] as const) {
            const tabbed = presetLayout(name, panes, small);
            expect(findTabsWithPane(tabbed.main!, 'plot:0')!.panes.map((p) => p.id)).toEqual(['plot:0', 'plot:1', 'plot:2']);
            const stacked = presetLayout(name, panes, big);
            expect(findTabsWithPane(stacked.main!, 'plot:0')!.panes.map((p) => p.id)).toEqual(['plot:0']);
        }
    });

    it('a plot added to a small dock joins the plots as a tab (a lone first plot too)', () => {
        const one = knownPanes([plots[0]]).filter((p) => p.kind !== 'diag');
        const s = syncPanes(presetLayout('both', one, small), knownPanes([plots[0], { id: 7, title: 'D' }]), new Set(['diag:actuators', 'diag:sensors', 'diag:plant', 'diag:diagnostics']), true);
        expect(findTabsWithPane(s.main!, 'plot:7')!.panes.map((p) => p.id)).toEqual(['plot:0', 'plot:7']);
    });
});

describe('the time window strip', () => {
    it('is the time window alone at the bottom of the root column (the presets), its share set with the others scaled', () => {
        const s = presetLayout('both', panes, big);
        expect(stripShare(s)! * big.height).toBeCloseTo(STRIP_PX, 0);
        const r = withStripShare(s, 0.2);
        expect(stripShare(r)).toBeCloseTo(0.2, 6);
        expect((r.main as DockGroup).sizes.reduce((a, b) => a + b)).toBeCloseTo(1, 6);
    });

    it('none in the 3D preset (a tab), nor alone anywhere else — it keeps its tab bar and takes drops there', () => {
        const three = presetLayout('3d', panes, big);
        expect(stripShare(three)).toBeNull();
        // Its tab dropped on a side chip of the 3D group: alone, but not the bottom strip.
        const leaf = findTabsWithPane(three.main!, 'viewer')!;
        const aside = { ...three, main: dockInto(dockManagerClose(three, 'ranger').main!, leaf.id, { id: 'ranger', title: 'Time window' }, 'left', createIdGen(three)) };
        expect(stripShare(aside)).toBeNull();
        expect(takesDrops(aside, findTabsWithPane(aside.main!, 'ranger')!.id)).toBe(true);
    });
});

describe('floating and docking back', () => {
    it('a pane alone in its group: floated from below the plot above it, docked back there at its share', () => {
        const s = presetLayout('both', panes, big);
        const before = share(s.main!, 'plot:1');
        const origin = floatOrigin(s.main, 'plot:1');
        expect(origin).toMatchObject({ neighbour: 'plot:0', zone: 'bottom' });
        const f = floated(s, 'plot:1');
        const back = dockBack(f, f.floating[0].id, origin, createIdGen(f));
        expect(back.floating).toEqual([]);
        const column = allPaneIds(back.main!);
        expect(column.indexOf('plot:1')).toBe(column.indexOf('plot:0') + 1);
        // Back in its own column (beside stats and the other plots), not a split of its neighbour.
        expect(siblings(back.main!, 'plot:1')).toEqual(['stats', 'plot:0', 'plot:1', 'plot:2']);
        expect(share(back.main!, 'plot:1')).toBeCloseTo(before, 6);
    });

    it('a tab floated out of a tabbed group docks back as a tab there', () => {
        const s = presetLayout('3d', panes, big);
        const origin = floatOrigin(s.main, 'stats');
        expect(origin).toMatchObject({ zone: 'center' });
        const f = floated(s, 'stats');
        const back = dockBack(f, f.floating[0].id, origin, createIdGen(f));
        expect(findTabsWithPane(back.main!, 'stats')).toBe(findTabsWithPane(back.main!, 'viewer'));
    });

    it('its neighbour now in a group running the other way: beside the nearest ancestor that runs its way, else along the edge at its share', () => {
        // The viewer floated out of Both: the row it was in is gone, stats heads the root column.
        const s = presetLayout('both', panes, big);
        const origin = floatOrigin(s.main, 'viewer');
        expect(origin).toMatchObject({ neighbour: 'stats', zone: 'left' });
        const f = floated(s, 'viewer');
        const back = dockBack(f, f.floating[0].id, origin, createIdGen(f));
        const root = back.main as DockGroup;
        expect(root.direction).toBe('row');
        expect(allPaneIds(root.children[0])).toEqual(['viewer']);
        expect(root.sizes[0]).toBeCloseTo(origin!.share!, 6);
    });

    it('with no origin (or its neighbour gone) it docks along the right edge', () => {
        const s = presetLayout('both', panes, big);
        const f = floated(s, 'plot:1');
        const back = dockBack(f, f.floating[0].id, null, createIdGen(f));
        expect(back.floating).toEqual([]);
        const root = back.main as DockGroup;
        expect(root.direction).toBe('row');
        expect(allPaneIds(root.children.at(-1)!)).toEqual(['plot:1']);
    });
});

describe('maximize', () => {
    it('a maximized group gone from the layout (auto-hidden, floated) is no longer maximized', () => {
        const s = presetLayout('both', panes, big);
        const leaf = findTabsWithPane(s.main!, 'plot:1')!;
        const max = toggleMaximizeLeaf(s, leaf.id);
        expect(clearStaleMaximize(max)).toBe(max);
        const hidden = autoHideLeaf(max, leaf.id, 'right');
        expect(clearStaleMaximize(hidden).maximizedLeaf ?? null).toBeNull();
    });
});

describe('drops', () => {
    it('the time window strip takes none; any other group, or the 3D group it is a tab of, does', () => {
        const both = presetLayout('both', panes, big);
        expect(takesDrops(both, findTabsWithPane(both.main!, 'ranger')!.id)).toBe(false);
        expect(takesDrops(both, findTabsWithPane(both.main!, 'plot:0')!.id)).toBe(true);
        const three = presetLayout('3d', panes, big);
        expect(takesDrops(three, findTabsWithPane(three.main!, 'ranger')!.id)).toBe(true);
    });
});
