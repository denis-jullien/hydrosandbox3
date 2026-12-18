import { afterEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { allManagerPaneIds, allPaneIds, autoHideLeaf, closeWindow, dockManagerClosePane, dockPaneOnto, findTabsWithPane, floatPane, type DockGroup } from '@svgrid/grid';
import { createWorkspace, WORKSPACE_KEY } from './store';
import { STRIP_PX, stripShare } from './layout';
import { CLOSED_BY_DEFAULT, knownPanes, presetLayout, serialize } from './layout';

function memory(initial: Record<string, string> = {}) {
    const map = new Map(Object.entries(initial));
    return {
        map,
        getItem: (k: string) => map.get(k) ?? null,
        setItem: (k: string, v: string) => void map.set(k, v),
        removeItem: (k: string) => void map.delete(k),
    };
}
const plots = [{ id: 0, title: 'A' }, { id: 1, title: 'B' }];
const panes = knownPanes(plots);
const shown = (w: ReturnType<typeof createWorkspace>) => [...allManagerPaneIds(get(w).dock)].sort();
let n = 0;
const gen = () => `t-${++n}`;

describe('workspace store', () => {
    it('nothing saved: the Both preset, saved', () => {
        const s = memory();
        const w = createWorkspace(s);
        w.load(panes);
        expect(get(w).dock).toEqual(presetLayout('both', panes));
        expect(s.map.has(WORKSPACE_KEY)).toBe(true);
    });

    it('a saved layout comes back reconciled (a plot added since, a deleted one gone)', () => {
        const w = createWorkspace(memory({ [WORKSPACE_KEY]: serialize({ dock: presetLayout('3d', panes), hidden: [] }) }));
        w.load(knownPanes([plots[0], { id: 5, title: 'E' }]));
        expect(shown(w)).toEqual(['plot:0', 'plot:5', 'ranger', 'stats', 'viewer']);
    });

    it('an unreadable saved layout falls back to Both', () => {
        const w = createWorkspace(memory({ [WORKSPACE_KEY]: 'not json' }));
        w.load(panes);
        expect(get(w).dock).toEqual(presetLayout('both', panes));
    });

    it('the layout survives a reload (a new store reads what the last one wrote)', () => {
        const s = memory();
        const a = createWorkspace(s);
        a.load(panes);
        a.preset('3d', panes);
        const b = createWorkspace(s);
        b.load(panes);
        expect(get(b).dock.main?.type).toBe('tabs');
    });

    it('a pane the user closed is hidden, stays hidden, and comes back when reopened', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'plot:1'), panes);
        expect([...get(w).hidden]).toEqual([...CLOSED_BY_DEFAULT, 'plot:1']);
        w.sync(panes);
        expect(shown(w)).not.toContain('plot:1');
        w.reopen('plot:1', panes);
        expect(shown(w)).toContain('plot:1');
        expect([...get(w).hidden]).toEqual([...CLOSED_BY_DEFAULT]);
    });

    it('a floating window closed with several panes hides them all (no close event per pane)', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        let d = floatPane(get(w).dock, 'plot:0', { x: 10, y: 10, width: 300, height: 200 }, gen);
        d = dockPaneOnto(d, 'plot:1', d.floating[0].leaf.id, 'center', gen);
        d = closeWindow(d, d.floating[0].id);
        w.changed(d, panes);
        expect([...get(w).hidden].sort()).toEqual([...CLOSED_BY_DEFAULT, 'plot:0', 'plot:1'].sort());
    });

    it('a preset keeps closed panes closed; reset shows every pane again', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'stats'), panes);
        w.preset('plots', panes);
        expect(shown(w)).not.toContain('stats');
        w.reset(panes);
        expect(shown(w)).toContain('stats');
        expect([...get(w).hidden]).toEqual([...CLOSED_BY_DEFAULT]);
    });

    it('the 3D preset (and /viewer) brings the viewer back even when it was closed', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'viewer'), panes);
        w.preset('3d', panes);
        expect(shown(w)).toContain('viewer');
        expect(get(w).hidden.has('viewer')).toBe(false);
    });

    it('a closed plot deleted from the setup is forgotten', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(dockManagerClosePane(get(w).dock, 'plot:1'), panes);
        w.sync(knownPanes([plots[0]]));
        expect([...get(w).hidden]).toEqual([...CLOSED_BY_DEFAULT]);
    });

    it('storage refusing to save keeps the layout for the session', () => {
        const w = createWorkspace({ getItem: () => null, setItem: () => { throw new Error('quota'); }, removeItem: () => {} });
        w.load(panes);
        expect(get(w).dock.main).not.toBeNull();
    });

    const anyDiag = (w: ReturnType<typeof createWorkspace>) => shown(w).some((id) => id.startsWith('diag:'));

    it('the diagnostics start closed: a first load, an older saved layout, a preset, reset', () => {
        const fresh = createWorkspace(memory());
        fresh.load(panes);
        expect(anyDiag(fresh)).toBe(false);
        const older = createWorkspace(memory({ [WORKSPACE_KEY]: serialize({ dock: presetLayout('both', panes), hidden: [] }) }));
        older.load(panes);
        expect(anyDiag(older)).toBe(false);
        fresh.reopen('diag:actuators', panes);
        fresh.preset('plots', panes);
        expect(anyDiag(fresh)).toBe(false);
        fresh.reopen('diag:plant', panes);
        fresh.reset(panes);
        expect(anyDiag(fresh)).toBe(false);
    });

    it('each diagnostics panel opens from Panels and closes on its own', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.reopen('diag:sensors', panes);
        expect(shown(w)).toContain('diag:sensors');
        expect(shown(w)).not.toContain('diag:actuators');
        w.changed(dockManagerClosePane(get(w).dock, 'diag:sensors'), panes);
        expect(get(w).hidden.has('diag:sensors')).toBe(true);
    });

    it('floating windows are kept inside the dock', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(floatPane(get(w).dock, 'plot:0', { x: 2400, y: 1300, width: 400, height: 300 }, gen), panes);
        w.resized(1200, 800);
        expect(get(w).dock.floating[0]).toMatchObject({ x: 800, y: 500, width: 400, height: 300 });
    });

    it('a floated pane docks back where it came from (below the plot above it)', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.changed(floatPane(get(w).dock, 'plot:1', { x: 10, y: 10, width: 300, height: 200 }, gen), panes);
        const win = get(w).dock.floating[0];
        w.dockWindow(win.id, panes);
        const d = get(w).dock;
        expect(d.floating).toEqual([]);
        const order = allPaneIds(d.main!);
        expect(order.indexOf('plot:1')).toBe(order.indexOf('plot:0') + 1);
    });

    it('maximize toggles a group; restore leaves it and says whether there was one', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        const id = findTabsWithPane(get(w).dock.main!, 'viewer')!.id;
        w.toggleMaximize(id);
        expect(get(w).dock.maximizedLeaf).toBe(id);
        expect(w.restore()).toBe(true);
        expect(get(w).dock.maximizedLeaf ?? null).toBeNull();
        expect(w.restore()).toBe(false);
    });

    it('auto-hiding the maximized group leaves maximize (it showed maximized and in the edge strip)', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        const id = findTabsWithPane(get(w).dock.main!, 'plot:0')!.id;
        w.toggleMaximize(id);
        w.changed(autoHideLeaf(get(w).dock, id, 'right'), panes);
        expect(get(w).dock.maximizedLeaf ?? null).toBeNull();
    });

    it('the first size redoes a fresh preset for the dock (a small one tabs the plots), not a layout changed since', () => {
        const fresh = createWorkspace(memory());
        fresh.load(panes);
        fresh.resized(900, 600);
        expect(findTabsWithPane(get(fresh).dock.main!, 'plot:0')!.panes.map((p) => p.id)).toEqual(['plot:0', 'plot:1']);
        const touched = createWorkspace(memory());
        touched.load(panes);
        touched.changed(dockManagerClosePane(get(touched).dock, 'stats'), panes);
        touched.resized(900, 600);
        expect(findTabsWithPane(get(touched).dock.main!, 'plot:0')!.panes.map((p) => p.id)).toEqual(['plot:0']);
    });

    it('a zero size (not laid out) is no size: the fresh preset waits for a real one', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        const before = get(w).dock;
        w.resized(0, 0);
        expect(get(w).dock).toBe(before);
        w.resized(900, 600);
        expect(findTabsWithPane(get(w).dock.main!, 'plot:0')!.panes).toHaveLength(2);
    });

    it('the time window strip keeps its height in px as the dock resizes, a tiny window between included', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.resized(1400, 900);
        for (const h of [1200, 150, 900]) w.resized(1400, h);
        expect(stripShare(get(w).dock)! * 900).toBeCloseTo(STRIP_PX, 3);
    });

    it('a strip the user dragged keeps its new height through resizes', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.resized(1400, 900);
        const root = get(w).dock.main as DockGroup;
        const sizes = [...root.sizes];
        sizes[sizes.length - 1] = 100 / 900;
        sizes[sizes.length - 2] = 1 - 100 / 900;
        w.changed({ ...get(w).dock, main: { ...root, sizes } }, panes);
        w.resized(1400, 1200);
        expect(stripShare(get(w).dock)! * 1200).toBeCloseTo(100, 3);
    });

    it('a saved layout reopened in a window of another height: the strip keeps its px', () => {
        const s = memory();
        const a = createWorkspace(s);
        a.load(panes);
        a.resized(1400, 1440);
        a.flush();
        const b = createWorkspace(s);
        b.load(panes);
        b.resized(1400, 700);
        expect(stripShare(get(b).dock)! * 700).toBeCloseTo(STRIP_PX, 3);
    });

    it('Dock after a Float with nothing else changed puts the layout back exactly (the viewer: its full-height column)', () => {
        for (const [width, height] of [[1400, 900], [900, 600]]) {
            const w = createWorkspace(memory());
            w.load(panes);
            w.resized(width, height);
            for (const id of ['viewer', 'stats']) {
                const before = get(w).dock.main;
                w.changed(floatPane(get(w).dock, id, { x: 10, y: 10, width: 300, height: 200 }, gen), panes);
                w.dockWindow(get(w).dock.floating[0].id, panes);
                expect(get(w).dock.main).toEqual(before);
                expect(get(w).dock.floating).toEqual([]);
            }
        }
    });

    it('maximize ignores a group outside the tiled area (auto-hidden: it showed maximized and in the strip)', () => {
        const w = createWorkspace(memory());
        w.load(panes);
        const id = findTabsWithPane(get(w).dock.main!, 'plot:0')!.id;
        w.changed(autoHideLeaf(get(w).dock, id, 'right'), panes);
        w.toggleMaximize(id);
        expect(get(w).dock.maximizedLeaf ?? null).toBeNull();
    });

    it("a tab's Auto-hide hides that tab alone, not its whole group (the 3D preset: one group)", () => {
        const w = createWorkspace(memory());
        w.load(panes);
        w.preset('3d', panes);
        w.autoHideTab('stats', 'right', panes);
        const d = get(w).dock;
        expect(d.autoHide.flatMap((e) => e.leaf.panes.map((p) => p.id))).toEqual(['stats']);
        expect(allPaneIds(d.main!)).toContain('viewer');
    });

    describe('saving', () => {
        afterEach(() => vi.useRealTimers());

        it('a drag (a change per pointer move) is saved once it settles, not on every move', () => {
            vi.useFakeTimers();
            const s = memory();
            const writes = vi.spyOn(s, 'setItem');
            const w = createWorkspace(s);
            w.load(panes);
            writes.mockClear();
            let d = floatPane(get(w).dock, 'plot:0', { x: 10, y: 10, width: 300, height: 200 }, gen);
            for (let i = 0; i < 30; i++) {
                d = { ...d, floating: [{ ...d.floating[0], x: 10 + i }] };
                w.changed(d, panes);
                vi.advanceTimersByTime(16);
            }
            expect(writes).not.toHaveBeenCalled();
            vi.advanceTimersByTime(400);
            expect(writes).toHaveBeenCalledTimes(1);
            expect(JSON.parse(s.map.get(WORKSPACE_KEY)!).dock.floating[0].x).toBe(39);
        });

        it('a change still waiting is written when the page goes away', () => {
            vi.useFakeTimers();
            const s = memory();
            const w = createWorkspace(s);
            w.load(panes);
            w.changed(dockManagerClosePane(get(w).dock, 'stats'), panes);
            w.flush();
            expect(JSON.parse(s.map.get(WORKSPACE_KEY)!).hidden).toEqual([...CLOSED_BY_DEFAULT, 'stats']);
        });
    });
});
