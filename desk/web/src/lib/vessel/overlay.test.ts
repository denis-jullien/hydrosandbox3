import { describe, expect, it } from 'vitest';
import { colourRamp, panelColours, planOverlay, type OverlaySample } from './overlay';

const rgb = (rgba: Uint8Array, i: number) => Array.from(rgba.slice(4 * i, 4 * i + 3));
const GREEN = [0, 255, 0], YELLOW = [255, 255, 0], RED = [255, 0, 0], GREY = [128, 128, 128];

describe('colourRamp', () => {
    it('runs green → yellow → red and clamps', () => {
        expect(colourRamp(-1)).toEqual([0, 1, 0]);
        expect(colourRamp(0.5)).toEqual([1, 1, 0]);
        expect(colourRamp(2)).toEqual([1, 0, 0]);
    });
});

describe('panelColours', () => {
    it('maps a declared regime range absolutely', () => {
        const c = panelColours([0, 0.5, 1], 'regime', 0, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([GREEN, YELLOW, RED]);
        expect(c[3]).toBe(255);
    });
    it('uses a sequential declared range, but auto-ranges a degenerate one', () => {
        expect(rgb(panelColours([2, 4], 'sequential', 0, 8), 1)).toEqual(YELLOW);
        const auto = panelColours([2, 4], 'sequential', 3, 3);
        expect([rgb(auto, 0), rgb(auto, 1)]).toEqual([YELLOW, RED]);
    });
    it('auto-ranges diverging and auto signals by max |v|', () => {
        const c = panelColours([-2, 1, 0], 'diverging', -1, 1);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2)]).toEqual([RED, YELLOW, GREEN]);
    });
    it('paints an all-zero sample green', () => {
        expect(rgb(panelColours([0, 0], 'auto', 0, 0), 1)).toEqual(GREEN);
    });
    it('paints non-finite values grey and ranges the finite ones', () => {
        const c = panelColours([2, Number.NaN, Number.POSITIVE_INFINITY, 1], 'auto', 0, 0);
        expect([rgb(c, 0), rgb(c, 1), rgb(c, 2), rgb(c, 3)]).toEqual([RED, GREY, GREY, YELLOW]);
    });
});

const wing = { joint: 'front_foil_joint', flap: false, maxPanel: 15 };
const flapP = { joint: 'flap_P', flap: true, maxPanel: 7 };
const flapS = { joint: 'flap_S', flap: true, maxPanel: 15 };
const sample = (kind: string, values: number[], names: string[] = []): OverlaySample =>
    ({ kind, names, values, rampHint: 'auto', rangeMin: 0, rangeMax: 0 });

describe('planOverlay', () => {
    it('paints nothing without a sample or for kinds that are not per panel or per flap', () => {
        for (const s of [null, sample('scalar', [1])]) {
            const plan = planOverlay(s, [wing, flapP]);
            expect(plan.panelRgba).toBeNull();
            expect(plan.modes.map((m) => m.mode)).toEqual([0, 0]);
        }
    });
    it('samples the panel texture on every mesh for a per-panel signal', () => {
        const plan = planOverlay(sample('per_panel', Array.from({ length: 16 }, (_, i) => i)), [wing, flapP, flapS]);
        expect(plan.panelRgba?.length).toBe(64);
        expect(plan.modes.map((m) => m.mode)).toEqual([1, 1, 1]);
    });
    it('keeps meshes whose panels exceed the sample in base colour', () => {
        const plan = planOverlay(sample('per_panel', Array(10).fill(1)), [wing, flapP]);
        expect(plan.modes.map((m) => m.mode)).toEqual([0, 1]);
    });
    it('tints each flap with its own value for a per-flap signal, by joint name', () => {
        const plan = planOverlay(sample('per_flap', [4, -2], ['flap_S', 'flap_P']), [wing, flapP, flapS]);
        expect(plan.panelRgba).toBeNull();
        expect(plan.modes.map((m) => m.mode)).toEqual([0, 2, 2]);
        expect(plan.modes[2].rgb).toEqual([1, 0, 0]);         // |4| is the max → red
        expect(plan.modes[1].rgb).toEqual([1, 1, 0]);         // |−2|/4 → yellow
    });
});
