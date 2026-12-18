import { describe, expect, it } from 'vitest';
import { DEFAULT_WATER_EFFECTS } from '$lib/sim/stores/waterEffects';
import { INSPECT_VISIBILITY, effectiveLevels } from './levels';

const s = (patch = {}) => ({ ...DEFAULT_WATER_EFFECTS, ...patch });

describe('effectiveLevels', () => {
    it('scales each effect by the master', () => {
        expect(effectiveLevels(s({ master: 0.5, spray: 0.8, foam: 0.4 }))).toMatchObject({ spray: 0.4, foam: 0.2 });
    });
    it('inspect (master 0): no spray or foam, the clearest water', () => {
        expect(effectiveLevels(s({ master: 0, clarity: 0.5, sprayBoost: 20 }))).toEqual({ spray: 0, foam: 0, visibility: INSPECT_VISIBILITY, boost: 1 });
    });
    it('realistic (master 1): visibility is the clarity slider', () => {
        expect(effectiveLevels(s({ clarity: 1.5 })).visibility).toBeCloseTo(1.5, 12);
    });
    it('passes the spray intensity × through (realistic)', () => {
        expect(effectiveLevels(s({ sprayBoost: 20 })).boost).toBe(20);
    });
});
