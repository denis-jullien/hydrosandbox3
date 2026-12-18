import { describe, expect, it } from 'vitest';
import { DEFAULT_SPRAY_LOOK, DEFAULT_WATER_EFFECTS, parseWaterEffects } from './waterEffects';

describe('parseWaterEffects', () => {
    it('defaults on missing / corrupt storage', () => {
        expect(parseWaterEffects(null)).toEqual(DEFAULT_WATER_EFFECTS);
        expect(parseWaterEffects('{nope')).toEqual(DEFAULT_WATER_EFFECTS);
    });
    it('defaults: realistic, seabed on at 8 m, water type from the location', () => {
        expect(DEFAULT_WATER_EFFECTS).toEqual({ master: 1, spray: 1, foam: 1, clarity: 1, seabed: true, seabedDepthM: 8, waterType: 'auto', sprayBoost: 1, sprayLook: DEFAULT_SPRAY_LOOK, surfaceWarp: 0.03, below: { ripples: true, glints: true, mirror: true } });
    });
    it('clamps and validates each field, keeping the valid ones', () => {
        expect(parseWaterEffects(JSON.stringify({ master: 3, spray: -1, foam: 0.4, clarity: 9, seabed: false, seabedDepthM: 1, waterType: 'lake' })))
            .toEqual({ master: 1, spray: 0, foam: 0.4, clarity: 2, seabed: false, seabedDepthM: 3, waterType: 'lake', sprayBoost: 1, sprayLook: DEFAULT_SPRAY_LOOK, surfaceWarp: 0.03, below: { ripples: true, glints: true, mirror: true } });
        expect(parseWaterEffects(JSON.stringify({ clarity: 'x', seabedDepthM: 99, waterType: 'mud' })))
            .toMatchObject({ clarity: 1, seabedDepthM: 30, waterType: 'auto' });
    });
    it('keeps the spray intensity × within 1–50', () => {
        expect(parseWaterEffects(JSON.stringify({ sprayBoost: 30 }))).toMatchObject({ sprayBoost: 30 });
        expect(parseWaterEffects(JSON.stringify({ sprayBoost: 500 }))).toMatchObject({ sprayBoost: 50 });
        expect(parseWaterEffects(JSON.stringify({ sprayBoost: 0 }))).toMatchObject({ sprayBoost: 1 });
    });
    it('the spray look: discreet defaults (opacity 0.7, haze 0.25, brightness 0.8, glint 1); all at 1 is the physical look', () => {
        expect(DEFAULT_SPRAY_LOOK).toEqual({ opacity: 0.7, haze: 0.25, brightness: 0.8, glint: 1 });
    });
    it('the spray look: each value clamped, a missing or invalid one defaulted (older saved settings)', () => {
        expect(parseWaterEffects(JSON.stringify({ sprayLook: { opacity: 5, haze: -1, brightness: 0.1, glint: 'x' } })).sprayLook)
            .toEqual({ opacity: 2, haze: 0, brightness: 0.25, glint: DEFAULT_SPRAY_LOOK.glint });
        expect(parseWaterEffects(JSON.stringify({ spray: 0.5 })).sprayLook).toEqual(DEFAULT_SPRAY_LOOK);
        expect(parseWaterEffects(JSON.stringify({ sprayLook: 'nope' })).sprayLook).toEqual(DEFAULT_SPRAY_LOOK);
    });
});

describe('surface warp from below', () => {
    it('0.03 by default, clamped to 0 … 0.06', () => {
        expect(parseWaterEffects(JSON.stringify({ surfaceWarp: 0.015 })).surfaceWarp).toBe(0.015);
        expect(parseWaterEffects(JSON.stringify({ surfaceWarp: 1 })).surfaceWarp).toBe(0.06);
        expect(parseWaterEffects(JSON.stringify({})).surfaceWarp).toBe(0.03);
    });
});

// The surface seen from below in selectable components (the user, 2026-10-05): the ripples' mottled light,
// the sun's glints through the ripples, the grazing mirror. All on by default; persisted.
describe('surface from below: components', () => {
    it('ripples, glints, mirror: on by default, each switchable', () => {
        expect(DEFAULT_WATER_EFFECTS.below).toEqual({ ripples: true, glints: true, mirror: true });
        expect(parseWaterEffects(JSON.stringify({ below: { glints: false } })).below).toEqual({ ripples: true, glints: false, mirror: true });
        expect(parseWaterEffects(JSON.stringify({ below: 'x' })).below).toEqual({ ripples: true, glints: true, mirror: true });
    });
});
