import { describe, expect, it } from 'vitest';
import { get } from 'svelte/store';
import { createTerrainSource, parseTerrainSource, terrainLayerKind, tilesTokenKind } from './terrainSource';

const memory = (initial: Record<string, string> = {}) => {
    const map = new Map(Object.entries(initial));
    return { map, getItem: (k: string) => map.get(k) ?? null, setItem: (k: string, v: string) => void map.set(k, v) };
};

describe('terrain source settings', () => {
    it('default: open data, no key', () => {
        expect(get(createTerrainSource(memory()))).toEqual({ source: 'open', token: '' });
    });

    it('bad or unknown saved data falls back field by field', () => {
        expect(parseTerrainSource('not json')).toEqual({ source: 'open', token: '' });
        expect(parseTerrainSource(JSON.stringify({ source: 'bing', token: 42 }))).toEqual({ source: 'open', token: '' });
        expect(parseTerrainSource(JSON.stringify({ source: 'google', token: 'k' }))).toEqual({ source: 'google', token: 'k' });
    });

    it('a key saved before the token field (googleKey) is read as the token', () => {
        expect(parseTerrainSource(JSON.stringify({ source: 'google', googleKey: 'AIzaOld' }))).toEqual({ source: 'google', token: 'AIzaOld' });
        expect(parseTerrainSource(JSON.stringify({ source: 'google', googleKey: 'AIzaOld', token: 'eyJ.a.b' }))).toEqual({ source: 'google', token: 'eyJ.a.b' });
    });

    it('a Cesium ion token (a JWT: eyJ… in three dotted parts) is told from a Google Maps key', () => {
        expect(tilesTokenKind('eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJqdGkiOiIxMjMifQ.Ab-c_d')).toBe('ion');
        expect(tilesTokenKind('AIzaSyA-not-a-real-key-0123456789abcdef')).toBe('google');
        expect(tilesTokenKind('eyJ-but-no-dots')).toBe('google');
        expect(tilesTokenKind('')).toBe('google');
    });

    it('the source and the key (trimmed) are saved in this browser', () => {
        const s = memory();
        const t = createTerrainSource(s);
        t.setSource('google');
        t.setToken('  abc  ');
        expect(JSON.parse(s.map.get('fcs-terrain-source')!)).toEqual({ source: 'google', token: 'abc' });
        expect(get(createTerrainSource(s))).toEqual({ source: 'google', token: 'abc' });
    });

    it('Google tiles only when chosen, keyed, and that key has not failed', () => {
        expect(terrainLayerKind('open', 'abc', false)).toBe('open');
        expect(terrainLayerKind('google', '', false)).toBe('open');
        expect(terrainLayerKind('google', 'abc', true)).toBe('open');
        expect(terrainLayerKind('google', 'abc', false)).toBe('google');
    });
});
