import { describe, expect, it } from 'vitest';
import { allManagerIds, allManagerPaneIds, allPaneIds, dockManagerClosePane, findTabsWithPane, type DockGroup, type DockManagerState, type DockNode } from '@svgrid/grid';
import { CLOSED_BY_DEFAULT, createIdGen, keepWindowsOnScreen, knownPanes, parseSaved, presetFromQuery, presetLayout, PRESETS, serialize, syncPanes, viewerRedirect, withoutLayout } from './layout';

const plots = [{ id: 0, title: 'Height · Speed' }, { id: 1, title: 'Pitch' }, { id: 2, title: 'Actuators' }];
const panes = knownPanes(plots);
const ids = (s: DockManagerState) => [...allManagerPaneIds(s)].sort();
const wellFormed = (n: DockNode | null): boolean =>
    !n || n.type === 'tabs' || (n.children.length >= 2 && n.children.every(wellFormed));

describe('workspace layout', () => {
    it('knows the viewer, the stats, the time window, a pane per plot, the diagnostics and the controller', () => {
        expect(panes.map((p) => p.id)).toEqual(['viewer', 'stats', 'ranger', 'plot:0', 'plot:1', 'plot:2', 'diag:actuators', 'diag:sensors', 'diag:plant', 'diag:diagnostics', 'inspect:controller', 'inspect:inspector']);
        expect(panes[3].title).toBe('Height · Speed');
    });

    it('every preset shows every pane once, unique node ids, no empty or single-child group', () => {
        for (const name of PRESETS) {
            const s = presetLayout(name, panes);
            expect(ids(s)).toEqual(panes.map((p) => p.id).filter((id) => !id.startsWith('diag:') && !id.startsWith('inspect:')).sort());
            const all = allManagerIds(s);
            expect(new Set(all).size).toBe(all.length);
            expect(wellFormed(s.main)).toBe(true);
        }
    });

    it('3D: every pane a tab of one group, the viewer in front', () => {
        const s = presetLayout('3d', panes);
        expect(s.main?.type === 'tabs' && s.main.panes[s.main.active].id).toBe('viewer');
    });

    it('Plots: stats, plots and time window stacked; the viewer at the right edge', () => {
        const s = presetLayout('plots', panes);
        expect(s.main?.type === 'group' && s.main.direction).toBe('column');
        expect(allPaneIds(s.main!)).toEqual(['stats', 'plot:0', 'plot:1', 'plot:2', 'ranger']);
        expect(s.autoHide.map((e) => [e.side, e.leaf.panes.map((p) => p.id)])).toEqual([['right', ['viewer']]]);
    });

    it('Both: the viewer left, stats and plots right, the time window along the bottom', () => {
        const s = presetLayout('both', panes);
        expect(s.main?.type === 'group' && s.main.direction).toBe('column');
        expect(allPaneIds(s.main!)).toEqual(['viewer', 'stats', 'plot:0', 'plot:1', 'plot:2', 'ranger']);
    });

    it('a preset leaves out the panes it is not given (hidden ones)', () => {
        const s = presetLayout('both', panes.filter((p) => p.id !== 'viewer' && p.id !== 'stats'));
        expect(ids(s)).toEqual(['plot:0', 'plot:1', 'plot:2', 'ranger']);
        expect(wellFormed(s.main)).toBe(true);
    });

    describe('in step with the plots', () => {
        const both = presetLayout('both', panes);

        it('the same layout back when nothing changed', () => {
            expect(syncPanes(both, panes, new Set(CLOSED_BY_DEFAULT))).toBe(both);   // the diagnostics closed, as the store keeps them
        });

        it('a new plot docks below the last plot, in a group of its own', () => {
            const s = syncPanes(both, knownPanes([...plots, { id: 7, title: 'New' }]), new Set());
            const order = allPaneIds(s.main!);
            expect(order.indexOf('plot:7')).toBe(order.indexOf('plot:2') + 1);
            expect(findTabsWithPane(s.main!, 'plot:7')!.panes.map((p) => p.id)).toEqual(['plot:7']);
        });

        it('with the plots tabbed (3D), a new plot is one more tab, behind the one in front (the viewer)', () => {
            const s = syncPanes(presetLayout('3d', panes), knownPanes([...plots, { id: 7, title: 'New' }]), new Set(CLOSED_BY_DEFAULT));
            expect(s.main?.type === 'tabs' && s.main.panes.map((p) => p.id)).toContain('plot:7');
            expect(s.main?.type === 'tabs' && s.main.panes[s.main.active].id).toBe('viewer');
        });

        it("a deleted plot's pane goes; a renamed plot's tab follows", () => {
            const s = syncPanes(both, knownPanes([plots[0], { id: 1, title: 'Attitude' }]), new Set());
            expect(ids(s)).not.toContain('plot:2');
            expect(findTabsWithPane(s.main!, 'plot:1')!.panes[0].title).toBe('Attitude');
        });

        it('a hidden pane is not brought back; one neither shown nor hidden is', () => {
            const without = syncPanes(both, panes.filter((p) => p.id !== 'stats'), new Set());
            expect(ids(syncPanes(without, panes, new Set(['stats'])))).not.toContain('stats');
            expect(ids(syncPanes(without, panes, new Set()))).toContain('stats');
        });

        it('everything closed, a reopened pane fills the dock', () => {
            const empty: DockManagerState = { main: null, floating: [], autoHide: [] };
            const hidden = new Set(panes.map((p) => p.id).filter((id) => id !== 'viewer'));
            const s = syncPanes(empty, panes, hidden);
            expect(s.main?.type === 'tabs' && s.main.panes.map((p) => p.id)).toEqual(['viewer']);
        });
    });

    describe('Diagnostics', () => {
        const parentOf = (n: DockNode, id: string): DockGroup | null => {
            if (n.type === 'tabs') return null;
            if (n.children.some((c) => c.id === id)) return n;
            for (const c of n.children) { const g = parentOf(c, id); if (g) return g; }
            return null;
        };

        const only = (...open: string[]) => new Set(CLOSED_BY_DEFAULT.filter((id) => !open.includes(id)));

        it('four panels (Actuators, Sensors, Plant, Diagnostics), no tabs inside', () => {
            expect(panes.filter((p) => p.kind === 'diag').map((p) => p.title)).toEqual(['Actuators', 'Sensors', 'Plant', 'Diagnostics']);
        });

        it('the first opened goes right of the viewer, 30 % of its width (the rest of the row unmoved)', () => {
            const both = presetLayout('both', panes);
            const s = syncPanes(both, panes, only('diag:actuators'));
            const main = s.main!;
            const viewer = findTabsWithPane(main, 'viewer')!, diag = findTabsWithPane(main, 'diag:actuators')!;
            const row = parentOf(main, diag.id)!;
            const vi = row.children.findIndex((c) => c.id === viewer.id), di = row.children.findIndex((c) => c.id === diag.id);
            expect(di).toBe(vi + 1);
            expect(row.sizes[di] / (row.sizes[vi] + row.sizes[di])).toBeCloseTo(0.3, 5);
            const beforeRow = parentOf(both.main!, viewer.id)!;
            expect(row.sizes.at(-1)).toBeCloseTo(beforeRow.sizes.at(-1)!, 5);
        });

        it('another one joins it as a tab, in front', () => {
            const first = syncPanes(presetLayout('both', panes), panes, only('diag:actuators'));
            const s = syncPanes(first, panes, only('diag:actuators', 'diag:sensors'));
            const leaf = findTabsWithPane(s.main!, 'diag:sensors')!;
            expect(leaf.panes.map((p) => p.id)).toEqual(['diag:actuators', 'diag:sensors']);
            expect(leaf.panes[leaf.active].id).toBe('diag:sensors');
        });

        it('with the viewer not docked (closed, floating, at an edge), as a tab of the first group', () => {
            const s = syncPanes(dockManagerClosePane(presetLayout('both', panes), 'viewer'), panes, new Set(['viewer', ...only('diag:actuators')]));
            expect(ids(s)).toContain('diag:actuators');
            expect(findTabsWithPane(s.main!, 'diag:actuators')!.panes.length).toBeGreaterThan(1);
        });

        describe("the controller's two", () => {
            it('the Controller opens where the 3D view is, in front; the Inspector right of it, narrow', () => {
                const both = presetLayout('both', panes);
                const s = syncPanes(both, panes, only('inspect:controller', 'inspect:inspector'));
                const main = s.main!;
                const diagram = findTabsWithPane(main, 'inspect:controller')!, inspector = findTabsWithPane(main, 'inspect:inspector')!;
                expect(diagram.panes.map((p) => p.id)).toEqual(['viewer', 'inspect:controller']);
                expect(diagram.panes[diagram.active].id).toBe('inspect:controller');
                expect(inspector.panes.map((p) => p.id)).toEqual(['inspect:inspector']);
                const row = parentOf(main, inspector.id)!;
                const at = row.children.findIndex((c) => c.id === diagram.id), beside = row.children.findIndex((c) => c.id === inspector.id);
                expect(beside).toBe(at + 1);
                expect(row.sizes[beside] / (row.sizes[at] + row.sizes[beside])).toBeCloseTo(0.4, 5);
                expect(wellFormed(main)).toBe(true);
            });

            it('the Inspector alone opens right of the 3D view', () => {
                const s = syncPanes(presetLayout('both', panes), panes, only('inspect:inspector'));
                const viewer = findTabsWithPane(s.main!, 'viewer')!, inspector = findTabsWithPane(s.main!, 'inspect:inspector')!;
                expect(inspector.id).not.toBe(viewer.id);
                const row = parentOf(s.main!, inspector.id)!;
                expect(row.children.findIndex((c) => c.id === inspector.id)).toBe(row.children.findIndex((c) => c.id === viewer.id) + 1);
            });

            it('opened after the Controller, the Inspector goes beside it', () => {
                const first = syncPanes(presetLayout('both', panes), panes, only('inspect:controller'));
                const s = syncPanes(first, panes, only('inspect:controller', 'inspect:inspector'));
                const diagram = findTabsWithPane(s.main!, 'inspect:controller')!, inspector = findTabsWithPane(s.main!, 'inspect:inspector')!;
                const row = parentOf(s.main!, inspector.id)!;
                expect(row.children.findIndex((c) => c.id === inspector.id)).toBe(row.children.findIndex((c) => c.id === diagram.id) + 1);
            });
        });
    });

    it('fresh node ids never collide with a restored layout', () => {
        const s = presetLayout('both', panes);
        const gen = createIdGen(s);
        const taken = new Set(allManagerIds(s));
        for (let i = 0; i < 20; i++) expect(taken.has(gen())).toBe(false);
    });

    describe('saved layouts', () => {
        it('read back as written', () => {
            const dock = presetLayout('both', panes.filter((p) => p.id !== 'stats'));
            expect(parseSaved(serialize({ dock, hidden: ['stats'] }))).toEqual({ dock: { ...dock, maximizedLeaf: null }, hidden: ['stats'] });
        });

        it('unreadable ones are refused (nothing, not JSON, another version, a broken tree)', () => {
            expect(parseSaved(null)).toBeNull();
            expect(parseSaved('{')).toBeNull();
            expect(parseSaved(JSON.stringify({ version: 2, dock: presetLayout('both', panes), hidden: [] }))).toBeNull();
            const broken = { main: { type: 'group', id: 'g', direction: 'row', children: [{}], sizes: [1] }, floating: [], autoHide: [] };
            expect(parseSaved(JSON.stringify({ version: 1, dock: broken, hidden: [] }))).toBeNull();
        });

        const leafOf = (id: string, paneIds: string[]) => ({ type: 'tabs' as const, id, panes: paneIds.map((p) => ({ id: p, title: p })), active: 0 });
        const saved = (dock: unknown, hidden: string[] = []) => JSON.stringify({ version: 1, dock, hidden });

        it('a pane in two places is refused (the dock keys its tabs by pane id)', () => {
            const twice = { main: { type: 'group', id: 'g', direction: 'row', sizes: [0.5, 0.5], children: [leafOf('a', ['viewer']), leafOf('b', ['viewer'])] }, floating: [], autoHide: [] };
            expect(parseSaved(saved(twice))).toBeNull();
            expect(parseSaved(saved({ main: leafOf('a', ['stats', 'stats']), floating: [], autoHide: [] }))).toBeNull();
        });

        it('sizes that are not finite are refused', () => {
            const huge = { main: { type: 'group', id: 'g', direction: 'row', sizes: [1e999, 1], children: [leafOf('a', ['viewer']), leafOf('b', ['stats'])] }, floating: [], autoHide: [] };
            expect(parseSaved(saved(huge))).toBeNull();
        });

        it('empty groups are dropped (no blank tab group, no empty window or edge tab)', () => {
            const dock = {
                main: { type: 'group', id: 'g', direction: 'row', sizes: [0.5, 0.5], children: [leafOf('a', ['viewer']), leafOf('b', [])] },
                floating: [{ id: 'w', leaf: leafOf('c', []), x: 0, y: 0, width: 300, height: 200, z: 100 }],
                autoHide: [{ id: 'e', side: 'right', leaf: leafOf('d', []), size: 300 }],
            };
            const read = parseSaved(saved(dock))!;
            expect(read.dock.main).toMatchObject({ type: 'tabs', panes: [{ id: 'viewer' }] });
            expect(read.dock.floating).toEqual([]);
            expect(read.dock.autoHide).toEqual([]);
        });

        it('a pane both shown and listed as closed counts as shown', () => {
            const read = parseSaved(saved({ main: leafOf('a', ['viewer', 'stats']), floating: [], autoHide: [] }, ['stats', 'plot:9']))!;
            expect(read.hidden).toEqual(['plot:9']);
        });

        it('duplicate node ids are renumbered, pane ids kept', () => {
            const dock: DockManagerState = {
                main: { type: 'group', id: 'g', direction: 'row', sizes: [0.5, 0.5], children: [
                    { type: 'tabs', id: 'x', panes: [{ id: 'viewer', title: '3D viewer' }], active: 0 },
                    { type: 'tabs', id: 'x', panes: [{ id: 'stats', title: 'Stats' }], active: 0 },
                ] },
                floating: [], autoHide: [],
            };
            const read = parseSaved(serialize({ dock, hidden: [] }))!;
            const all = allManagerIds(read.dock);
            expect(new Set(all).size).toBe(all.length);
            expect(allManagerPaneIds(read.dock)).toEqual(['viewer', 'stats']);
        });
    });

    it('/viewer opens the 3D preset keeping its other parameters (?port=, dev flags)', () => {
        expect(viewerRedirect('')).toBe('/?layout=3d');
        expect(viewerRedirect('?port=8866&wakeprof')).toBe('/?port=8866&wakeprof=&layout=3d');
        expect(viewerRedirect('?layout=plots&port=1')).toBe('/?layout=3d&port=1');
    });

    it('?layout= cleared once applied, the other parameters kept', () => {
        expect(withoutLayout('?layout=plots')).toBe('/');
        expect(withoutLayout('?layout=3d&port=8866')).toBe('/?port=8866');
    });

    it('floating windows saved off screen (a larger monitor) come back into view, no larger than it', () => {
        const dock: DockManagerState = {
            main: null, autoHide: [],
            floating: [{ id: 'w', leaf: { type: 'tabs', id: 't', panes: [{ id: 'viewer', title: '3D viewer' }], active: 0 }, x: 2400, y: 1300, width: 900, height: 700, z: 100 }],
        };
        const s = keepWindowsOnScreen(dock, 1600, 900);
        expect(s.floating[0]).toMatchObject({ x: 700, y: 200, width: 900, height: 700 });
        expect(keepWindowsOnScreen(dock, 800, 600).floating[0]).toMatchObject({ x: 0, y: 0, width: 800, height: 600 });
        const inView = { ...dock, floating: [{ ...dock.floating[0], x: 10, y: 10 }] };
        expect(keepWindowsOnScreen(inView, 1600, 900)).toBe(inView);
    });

    it('?layout= names a preset, or nothing', () => {
        expect(presetFromQuery(new URLSearchParams('layout=3d'))).toBe('3d');
        expect(presetFromQuery(new URLSearchParams('layout=plots'))).toBe('plots');
        expect(presetFromQuery(new URLSearchParams('layout=grid'))).toBeNull();
        expect(presetFromQuery(new URLSearchParams(''))).toBeNull();
    });
});
