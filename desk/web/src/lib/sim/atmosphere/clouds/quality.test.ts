import { describe, expect, it } from 'vitest';
import { ENVIRONMENT_QUALITY, cloudsQuality } from './quality';

describe('cloudsQuality', () => {
    it('follows takram\'s presets: Low drops detail and ground bounce, High is accurate', () => {
        const low = cloudsQuality('low');
        const high = cloudsQuality('high');
        expect(low.shapeDetail).toBe(false);
        expect(low.maxIterationCountToGround).toBe(0);
        expect(low.maxIterationCount).toBeLessThan(high.maxIterationCount);
        expect(high.accurateSunSkyLight).toBe(true);
        expect(high.turbulence).toBe(true);
        expect(cloudsQuality('medium').turbulence).toBe(false);
    });
    it('sizes the shadow maps per level', () => {
        expect(cloudsQuality('low').shadow.mapSize).toBe(256);
        expect(cloudsQuality('high').shadow.mapSize).toBe(512);
    });
});

describe('light shafts and the environment march', () => {
    it('march light shafts on High only (takram presets)', () => {
        expect(cloudsQuality('high').lightShafts).toBe(true);
        expect(cloudsQuality('medium').lightShafts).toBe(false);
        expect(cloudsQuality('low').lightShafts).toBe(false);
    });
    it('caps the light-shaft march at 10 km (longer shadowed stretches blacked out the sky near the horizon)', () => {
        expect(cloudsQuality('high').maxShadowLengthRayDistance).toBeLessThanOrEqual(1e4);
    });
    it('keeps the environment march cheap', () => {
        expect(ENVIRONMENT_QUALITY.lightShafts).toBe(false);
        expect(ENVIRONMENT_QUALITY.shapeDetail).toBe(false);
        expect(ENVIRONMENT_QUALITY.maxIterationCount).toBeLessThanOrEqual(128);
    });
});
