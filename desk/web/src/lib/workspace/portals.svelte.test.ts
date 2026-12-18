// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { createPortals, type SizeWatch } from './portals';
import SlotHarness from './testing/SlotHarness.svelte';

describe('portals in a component', () => {
    it("a renamed pane keeps its slot (its panel is not sent home and back)", () => {
        let attaches = 0;
        const watch: SizeWatch = () => {
            attaches++;
            return () => {};
        };
        const portals = createPortals(watch);
        const props = $state({ portals, pane: { id: 'plot:1', title: 'Pitch' } });
        const target = document.createElement('div');
        document.body.appendChild(target);
        const c = mount(SlotHarness, { target, props });
        flushSync();
        expect(attaches).toBe(1);
        props.pane = { id: 'plot:1', title: 'Attitude' };
        flushSync();
        expect(target.textContent).toBe('Attitude');
        expect(attaches).toBe(1);
        unmount(c);
        target.remove();
    });
});
