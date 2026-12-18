import { describe, expect, it } from 'vitest';
import { planOverlay, type OverlaySample } from './overlay';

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
