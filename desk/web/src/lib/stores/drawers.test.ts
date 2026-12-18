import { beforeEach, describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { drawers } from './drawers';

describe('side drawers', () => {
    beforeEach(() => drawers.close());

    it('one at a time: opening one closes the other', () => {
        drawers.open('graphics');
        expect(get(drawers)).toEqual({ open: 'graphics', plotId: null });
        drawers.open('graphs');
        expect(get(drawers)).toEqual({ open: 'graphs', plotId: null });
    });

    it("a plot's ⚙ replaces an open drawer, at that plot", () => {
        drawers.open('graphics');
        drawers.open('graphs', 4);
        expect(get(drawers)).toEqual({ open: 'graphs', plotId: 4 });
    });

    it('its key or button toggles it; close closes whatever is open', () => {
        drawers.toggle('graphics');
        expect(get(drawers).open).toBe('graphics');
        drawers.toggle('graphics');
        expect(get(drawers).open).toBeNull();
        drawers.toggle('graphs');
        drawers.toggle('graphics');
        expect(get(drawers).open).toBe('graphics');
        drawers.close();
        expect(get(drawers)).toEqual({ open: null, plotId: null });
    });
});
