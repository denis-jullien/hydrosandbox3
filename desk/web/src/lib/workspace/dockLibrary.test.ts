import { describe, expect, it } from 'vitest';
import { addPaneToMain, allManagerPaneIds, dockManagerClosePane, dockPane, type DockManagerState } from '@svgrid/grid';

// The dock library's pure model, as the workspace relies on it (a change here breaks saved layouts).
describe('@svgrid/grid dock model', () => {
    it('adds, lists and closes panes', () => {
        let s: DockManagerState = { main: null, floating: [], autoHide: [] };
        s = addPaneToMain(s, dockPane('a', 'A'), () => 'n1');
        s = addPaneToMain(s, dockPane('b', 'B'), () => 'n2');
        expect(allManagerPaneIds(s)).toEqual(['a', 'b']);
        s = dockManagerClosePane(s, 'a');
        expect(allManagerPaneIds(s)).toEqual(['b']);
    });
});
