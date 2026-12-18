import { describe, expect, it } from 'vitest';
import { everyNth, throttleUpdateBefore } from './frameCadence';

// Per-frame CPU work that tolerates a frame's staleness (the terrain's tile traversal, the clouds'
// terrain occluder, the water's mirror) runs every 2nd frame: three's per-draw cost made the terrain's
// ~90 tiles, drawn three times a frame, about half of the frame's CPU.
describe('frame cadence', () => {
    it('everyNth(2): the first call, then every 2nd', () => {
        const due = everyNth(2);
        expect([due(), due(), due(), due(), due()]).toEqual([true, false, true, false, true]);
    });
    it('a phase offsets it: the throttled jobs share the skipped frames instead of piling onto the same ones', () => {
        const due = everyNth(2, 1);
        expect([due(), due(), due(), due()]).toEqual([false, true, false, true]);
    });
    it('everyNth(1) is every call', () => {
        const due = everyNth(1);
        expect([due(), due(), due()]).toEqual([true, true, true]);
    });
    it('throttleUpdateBefore: a node\'s updateBefore runs when due, its result kept otherwise', () => {
        const calls: number[] = [];
        const node = { updateBefore: (frame: number) => { calls.push(frame); return 'ran'; } };
        throttleUpdateBefore(node, everyNth(2));
        expect([0, 1, 2, 3].map((f) => node.updateBefore(f))).toEqual(['ran', undefined, 'ran', undefined]);
        expect(calls).toEqual([0, 2]);
    });
});
