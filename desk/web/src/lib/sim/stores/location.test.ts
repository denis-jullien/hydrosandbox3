import { describe, expect, it } from 'vitest';
import { DEFAULT_LOCATION, LOCATION_PRESETS, parseCoordinateInput, parseLocation } from './location';

describe('parseLocation', () => {
    it('defaults to Lake Geneva on missing/corrupt storage', () => {
        expect(DEFAULT_LOCATION).toEqual({ preset: 'lake-geneva', ...LOCATION_PRESETS['lake-geneva'] });
        expect(parseLocation(null)).toEqual(DEFAULT_LOCATION);
        expect(parseLocation('{oops')).toEqual(DEFAULT_LOCATION);
        expect(parseLocation('{"latitudeDeg":"x"}')).toEqual(DEFAULT_LOCATION);
    });
    it('clamps latitude, wraps longitude, clamps altitude', () => {
        expect(parseLocation(JSON.stringify({ preset: 'custom', latitudeDeg: 95, longitudeDeg: 190, altitudeM: 9000 })))
            .toEqual({ preset: 'custom', latitudeDeg: 90, longitudeDeg: -170, altitudeM: 5000 });
    });
});

describe('parseCoordinateInput', () => {
    it('reads a number, and ignores an emptied or invalid field (no jump to 0)', () => {
        expect(parseCoordinateInput('46.45')).toBe(46.45);
        expect(parseCoordinateInput('-3')).toBe(-3);
        expect(parseCoordinateInput('')).toBeNull();
        expect(parseCoordinateInput('  ')).toBeNull();
        expect(parseCoordinateInput('abc')).toBeNull();
    });
});

describe('Valencia harbour', () => {
    it('is a preset at the commercial harbour, at sea level', () => {
        expect(LOCATION_PRESETS['valencia-harbour']).toEqual({ latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 });
        expect(parseLocation(JSON.stringify({ preset: 'valencia-harbour', latitudeDeg: 39.43874, longitudeDeg: -0.31333, altitudeM: 0 })).preset).toBe('valencia-harbour');
    });
});
