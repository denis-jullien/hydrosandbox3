import { describe, expect, it } from 'vitest';
import { DEFAULT_ENVIRONMENT } from './stores/environment';
import { DEFAULT_LOCATION } from './stores/location';
import { sunFromEnvironment } from './sunSource';

const env = (over: object) => ({ ...DEFAULT_ENVIRONMENT, ...over });

describe('sunFromEnvironment', () => {
    it('manual mode returns the slider sun and no moon', () => {
        const s = sunFromEnvironment(env({ sunMode: 'manual', sunElevationDeg: 12, sunAzimuthDeg: 200 }), DEFAULT_LOCATION, new Date());
        expect(s).toEqual({ elevationDeg: 12, azimuthDeg: 200, moon: null, date: null });
    });
    it('real time: solar noon at Lake Geneva on the June solstice is ≈ 67° high, due south', () => {
        const s = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: '2026-06-21T11:35:00Z' }), DEFAULT_LOCATION, new Date());
        expect(s.elevationDeg).toBeGreaterThan(66.5);
        expect(s.elevationDeg).toBeLessThan(67.5);
        expect(s.azimuthDeg).toBeGreaterThan(170);
        expect(s.azimuthDeg).toBeLessThan(190);
        expect(s.moon).not.toBeNull();
    });
    it('real time at night gives a finite negative sun; an invalid override falls back to now', () => {
        const night = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: '2026-12-21T23:00:00Z' }), DEFAULT_LOCATION, new Date());
        expect(night.elevationDeg).toBeLessThan(-30);
        const now = new Date('2026-03-20T12:00:00Z');
        const bad = sunFromEnvironment(env({ sunMode: 'realtime', realtimeOverride: 'not a date' }), DEFAULT_LOCATION, now);
        expect(bad.date?.toISOString()).toBe(now.toISOString());
    });
});
