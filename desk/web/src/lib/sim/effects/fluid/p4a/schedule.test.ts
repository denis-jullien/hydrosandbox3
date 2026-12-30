import { describe, expect, it } from 'vitest';
import { SUBSTEP_S, correctionShare, substepsFor } from './sim';

describe('the sub-steps of the spray solver', () => {
    it('at most 1/240 s each, whatever the frame time and the speed', () => {
        expect(substepsFor(1 / 240)).toBe(1);
        expect(substepsFor(1 / 60)).toBe(4);
        expect(substepsFor(1 / 30)).toBe(8);
        expect(substepsFor(1 / 144)).toBe(2);
        expect(substepsFor(0.0004)).toBe(1);
    });
    it('a short step takes a share of the density correction as dt²: the speed it gives goes to zero with the step', () => {
        expect(correctionShare(SUBSTEP_S)).toBe(1);
        expect(correctionShare(SUBSTEP_S / 2)).toBeCloseTo(0.25, 12);
        const speed = (dt: number) => correctionShare(dt) / dt;
        expect(speed(0.0004)).toBeLessThan(speed(SUBSTEP_S) / 10);
    });
});
