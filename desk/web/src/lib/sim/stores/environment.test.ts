import { describe, expect, it } from 'vitest';
import { DEFAULT_ENVIRONMENT, parseEnvironment, SUN_PRESETS } from './environment';

describe('parseEnvironment', () => {
    it('defaults on missing or corrupt storage', () => {
        expect(parseEnvironment(null)).toEqual(DEFAULT_ENVIRONMENT);
        expect(parseEnvironment('{not json')).toEqual(DEFAULT_ENVIRONMENT);
        expect(parseEnvironment('{"sunElevationDeg":"x"}')).toEqual(DEFAULT_ENVIRONMENT);
    });
    it('clamps out-of-range values and keeps valid ones', () => {
        const got = parseEnvironment(JSON.stringify({
            preset: 'custom', sunElevationDeg: 120, sunAzimuthDeg: 400, exposure: 1e9,
        }));
        expect(got).toEqual({ preset: 'custom', sunElevationDeg: 90, sunAzimuthDeg: 40, exposure: 4, clouds: 'cumulus-cirrus', cloudCoverage: 0.45, sunMode: 'manual', realtimeOverride: null, autoExposure: true, toneMapping: 'agx', terrain: true });
    });
    it('the default is the noon preset', () => {
        expect(DEFAULT_ENVIRONMENT).toMatchObject({
            preset: 'noon',
            sunElevationDeg: SUN_PRESETS.noon.elevationDeg,
            sunAzimuthDeg: SUN_PRESETS.noon.azimuthDeg,
        });
    });
});

describe('parseEnvironment cloud fields', () => {
    it('keeps a sub-project-1 environment (no cloud fields) and defaults the clouds', () => {
        const got = parseEnvironment(JSON.stringify({ preset: 'golden', sunElevationDeg: 6, sunAzimuthDeg: 250, exposure: 1.3 }));
        expect(got).toEqual({
            preset: 'golden', sunElevationDeg: 6, sunAzimuthDeg: 250, exposure: 1.3,
            clouds: 'cumulus-cirrus', cloudCoverage: 0.45,
            sunMode: 'manual', realtimeOverride: null, autoExposure: true, toneMapping: 'agx', terrain: true,
        });
    });
    it('validates the preset and clamps coverage', () => {
        const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
        expect(parseEnvironment(JSON.stringify({ ...base, clouds: 'storm', cloudCoverage: 3 })))
            .toMatchObject({ clouds: 'cumulus-cirrus', cloudCoverage: 1 });
        expect(parseEnvironment(JSON.stringify({ ...base, clouds: 'cirrus', cloudCoverage: 'x' })))
            .toMatchObject({ clouds: 'cirrus', cloudCoverage: 0.45 });
    });
});

describe('parseEnvironment sun mode fields', () => {
    const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
    it('defaults the new fields for older stored objects', () => {
        expect(parseEnvironment(JSON.stringify(base))).toMatchObject({ sunMode: 'manual', realtimeOverride: null });
    });
    it('validates them', () => {
        expect(parseEnvironment(JSON.stringify({ ...base, sunMode: 'realtime', realtimeOverride: '2026-06-21T12:00' })))
            .toMatchObject({ sunMode: 'realtime', realtimeOverride: '2026-06-21T12:00' });
        expect(parseEnvironment(JSON.stringify({ ...base, sunMode: 1, realtimeOverride: 'x' })))
            .toMatchObject({ sunMode: 'manual', realtimeOverride: null });
    });
    it('a sky choice saved before the Classic sky was retired is dropped', () => {
        expect(parseEnvironment(JSON.stringify({ ...base, sky: 'classic' }))).not.toHaveProperty('sky');
    });
});

describe('parseEnvironment exposure fields', () => {
    const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
    it('defaults to auto exposure and AgX for older stored objects', () => {
        expect(parseEnvironment(JSON.stringify(base))).toMatchObject({ autoExposure: true, toneMapping: 'agx' });
    });
    it('validates them', () => {
        expect(parseEnvironment(JSON.stringify({ ...base, autoExposure: false, toneMapping: 'aces' })))
            .toMatchObject({ autoExposure: false, toneMapping: 'aces' });
        expect(parseEnvironment(JSON.stringify({ ...base, autoExposure: 'yes', toneMapping: 'filmic' })))
            .toMatchObject({ autoExposure: true, toneMapping: 'agx' });
    });
});

describe('parseEnvironment terrain field', () => {
    const base = { preset: 'noon', sunElevationDeg: 60, sunAzimuthDeg: 180, exposure: 1 };
    it('defaults to terrain on for older stored objects', () => {
        expect(parseEnvironment(JSON.stringify(base))).toMatchObject({ terrain: true });
    });
    it('keeps a stored off, ignores junk', () => {
        expect(parseEnvironment(JSON.stringify({ ...base, terrain: false }))).toMatchObject({ terrain: false });
        expect(parseEnvironment(JSON.stringify({ ...base, terrain: 'no' }))).toMatchObject({ terrain: true });
    });
});
