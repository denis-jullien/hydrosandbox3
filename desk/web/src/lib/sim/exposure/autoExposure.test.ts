import { describe, expect, it } from 'vitest';
import {
    AUTO_EXPOSURE_RANGE_EV, CLEAR_LOG_LUMINANCE_KNOTS, adaptationTarget, clearLogLuminance, meanOfChannel, smoothAdaptation,
} from './autoExposure';

describe('clearLogLuminance', () => {
    it('is a measured table from night to zenith, interpolated and clamped', () => {
        expect(CLEAR_LOG_LUMINANCE_KNOTS[0][0]).toBeLessThanOrEqual(-12);
        expect(CLEAR_LOG_LUMINANCE_KNOTS.at(-1)![0]).toBe(90);
        for (const [e, l] of CLEAR_LOG_LUMINANCE_KNOTS) expect(clearLogLuminance(e)).toBeCloseTo(l, 9);
        expect(clearLogLuminance(-40)).toBe(clearLogLuminance(CLEAR_LOG_LUMINANCE_KNOTS[0][0]));
    });
});

describe('adaptationTarget', () => {
    it('is 1 for a scene as bright as a clear sky at that sun height', () => {
        expect(adaptationTarget(clearLogLuminance(35), 35)).toBeCloseTo(1, 9);
    });
    it('brightens a darker (overcast) scene, darkens a brighter one, within ±2 EV', () => {
        const el = 35;
        expect(adaptationTarget(clearLogLuminance(el) - Math.log(2), el)).toBeCloseTo(2, 9);
        expect(adaptationTarget(clearLogLuminance(el) + Math.log(2), el)).toBeCloseTo(0.5, 9);
        expect(adaptationTarget(clearLogLuminance(el) - 10, el)).toBeCloseTo(2 ** AUTO_EXPOSURE_RANGE_EV, 9);
        expect(adaptationTarget(clearLogLuminance(el) + 10, el)).toBeCloseTo(2 ** -AUTO_EXPOSURE_RANGE_EV, 9);
        expect(adaptationTarget(Number.NaN, el)).toBe(1);
    });
});

describe('smoothAdaptation', () => {
    it('eases towards the target in log space with a ~1 s time constant', () => {
        expect(smoothAdaptation(1, 4, 0)).toBe(1);
        expect(smoothAdaptation(1, 4, 1)).toBeCloseTo(4 ** (1 - Math.exp(-1)), 9);
        expect(smoothAdaptation(1, 4, 100)).toBeCloseTo(4, 6);
        expect(smoothAdaptation(1, 0.25, 1)).toBeLessThan(1);
    });
});

describe('meanOfChannel', () => {
    it('averages one channel of an interleaved read-back buffer', () => {
        expect(meanOfChannel(new Float32Array([1, 9, 9, 9, 3, 9, 9, 9]), 4)).toBe(2);
        expect(meanOfChannel(new Float32Array([]), 4)).toBeNaN();
    });
});
