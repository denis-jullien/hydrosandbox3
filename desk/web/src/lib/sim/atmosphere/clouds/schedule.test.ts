import { describe, expect, it } from 'vitest';
import { EnvironmentCycle, environmentDue, ENV_FADE_S, EnvironmentBuffers, refreshDuringFade } from './schedule';

describe('environmentDue', () => {
    it('refreshes once a second, on a sun move of half a degree, or when forced', () => {
        expect(environmentDue(0.2, 0, false, true)).toBe(false);
        expect(environmentDue(1.0, 0, false, true)).toBe(true);
        expect(environmentDue(0.2, (0.6 * Math.PI) / 180, false, true)).toBe(true);
        expect(environmentDue(0, 0, true, true)).toBe(true);
    });
    it('does not refresh periodically without drifting clouds (clear preset)', () => {
        expect(environmentDue(5, 0, false, false)).toBe(false);
        expect(environmentDue(5, (0.6 * Math.PI) / 180, false, false)).toBe(true);
    });
});

describe('environmentDue sun threshold', () => {
    it('follows the sun at takram\'s 0.1° (no visible steps at sunset)', () => {
        expect(environmentDue(0, (0.2 * Math.PI) / 180, false, false)).toBe(true);
        expect(environmentDue(0, (0.05 * Math.PI) / 180, false, false)).toBe(false);
    });
});

describe('EnvironmentCycle', () => {
    it('renders the whole cube the first time, then one face per frame', () => {
        const c = new EnvironmentCycle();
        expect(c.next(true)).toEqual([0, 1, 2, 3, 4, 5]);
        expect(c.next(false)).toEqual([]);
        expect(c.next(true)).toEqual([0]);
        expect(c.next(false)).toEqual([1]);
        expect(c.next(true)).toEqual([2]);   // a refresh due mid-cycle does not restart it
        expect(c.next(false)).toEqual([3]);
        expect(c.next(false)).toEqual([4]);
        expect(c.next(false)).toEqual([5]);
        expect(c.next(false)).toEqual([]);
    });
});

// Seen through the water from below the clouds jumped at each refresh (about once a second): the cube is
// rendered into a second buffer, swapped in when complete, and the view crossfades from the previous one
// over ENV_FADE_S — the next refresh waits for the fade (it renders into the buffer being faded from).
describe('environment buffers', () => {
    it('renders into the back buffer, swaps after face 5, fades in over ENV_FADE_S', () => {
        const b = new EnvironmentBuffers();
        expect(b.front).toBe(0);
        expect(b.back).toBe(1);
        b.rendered([0, 1, 2, 3, 4, 5]);                   // the first, whole cube: shown at once (nothing to fade from)
        expect(b.front).toBe(1);
        expect(b.fade).toBe(1);
        b.rendered([0]);
        expect(b.front).toBe(1);
        b.rendered([5]);
        expect(b.front).toBe(0);
        expect(b.fade).toBe(0);
        b.advance(ENV_FADE_S / 2);
        expect(b.fade).toBeCloseTo(0.5, 9);
        expect(b.fading).toBe(true);
        b.advance(ENV_FADE_S);
        expect(b.fade).toBe(1);
        expect(b.fading).toBe(false);
    });
});

// A forced refresh (preset change, LUT update) or a sun move does not wait out a fade, nor render into the
// cube still on screen: the fade is finished first. Only the periodic cloud-drift refresh waits.
describe('a refresh during a fade', () => {
    it('finish() ends the fade at once', () => {
        const b = new EnvironmentBuffers();
        b.rendered([0, 1, 2, 3, 4, 5]);
        b.rendered([5]);
        expect(b.fading).toBe(true);
        b.finish();
        expect(b.fading).toBe(false);
        expect(b.fade).toBe(1);
    });
    it('the drift refresh waits for the fade; forced and sun-driven ones go (finishing it)', () => {
        expect(refreshDuringFade({ drift: true, forced: false, sunMoved: false })).toBe('wait');
        expect(refreshDuringFade({ drift: true, forced: true, sunMoved: false })).toBe('finish');
        expect(refreshDuringFade({ drift: false, forced: false, sunMoved: true })).toBe('finish');
    });
});
