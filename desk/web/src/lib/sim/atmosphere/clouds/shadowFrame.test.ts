import { describe, expect, it } from 'vitest';
import { Vector3 } from 'three';
import { sunDirection } from '$lib/sim/sun';
import { SHADOW_EVERY, cascadeFrame, shadowMode, shadowModeFor, shadowRenderDue } from './shadowFrame';

const sun = (el: number, az: number) => new Vector3(...sunDirection(el, az));

describe('cascadeFrame', () => {
    it('is orthonormal and perpendicular to the sun', () => {
        const s = sun(35, 120);
        const f = cascadeFrame(s, new Vector3(10, 2, -30), 6000, 512, 2200);
        expect(f.right.dot(s)).toBeCloseTo(0, 9);
        expect(f.up.dot(s)).toBeCloseTo(0, 9);
        expect(f.right.dot(f.up)).toBeCloseTo(0, 9);
        expect(f.right.length()).toBeCloseTo(1, 9);
        expect(f.up.length()).toBeCloseTo(1, 9);
    });
    it('keeps the map centre for sub-texel camera moves (no shimmer)', () => {
        const s = sun(35, 120);
        const texel = 12000 / 512;
        const a = cascadeFrame(s, new Vector3(0, 0, 0), 6000, 512, 2200);
        const b = cascadeFrame(s, new Vector3().addScaledVector(a.right, texel * 0.3), 6000, 512, 2200);
        expect(b.centre.dot(a.right)).toBeCloseTo(a.centre.dot(a.right), 6);
        expect(b.centre.dot(a.up)).toBeCloseTo(a.centre.dot(a.up), 6);
    });
    it('starts the rays above the cloud tops over the whole map', () => {
        for (const el of [10, 60]) {
            const s = sun(el, 200);
            const f = cascadeFrame(s, new Vector3(3000, 1, -8000), 60000, 512, 2200);
            for (const [x, y] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
                const p = f.centre.clone().addScaledVector(f.right, x * f.halfExtent).addScaledVector(f.up, y * f.halfExtent).addScaledVector(s, f.rayStart);
                expect(p.y).toBeGreaterThan(2200);
            }
        }
    });
});

describe('shadowMode', () => {
    const y = (deg: number) => Math.sin((deg * Math.PI) / 180);
    it('renders by day, holds around sunset, stops at night', () => {
        expect(shadowMode(y(30))).toBe('render');
        expect(shadowMode(y(0.1))).toBe('hold');
        expect(shadowMode(y(-2))).toBe('hold');
        expect(shadowMode(y(-5))).toBe('off');
    });
});

describe('shadowModeFor', () => {
    const y = (deg: number) => Math.sin((deg * Math.PI) / 180);
    const fresh = { sunAngleRad: 0.001, sameLayers: true, sameSize: true };
    it('holds only maps rendered for this preset, size and a nearby sun', () => {
        expect(shadowModeFor(y(0.1), fresh)).toBe('hold');
        expect(shadowModeFor(y(0.1), null)).toBe('off');                                  // nothing rendered yet
        expect(shadowModeFor(y(0.1), { ...fresh, sameLayers: false })).toBe('off');      // preset changed
        expect(shadowModeFor(y(0.1), { ...fresh, sameSize: false })).toBe('off');        // maps reallocated
        expect(shadowModeFor(y(-1), { ...fresh, sunAngleRad: 0.2 })).toBe('off');        // last evening's sun
        expect(shadowModeFor(y(30), null)).toBe('render');
    });
});

describe('shadowRenderDue', () => {
    const fits = { sunAngleRad: 0, sameLayers: true, sameSize: true };
    it('every 4th frame while the maps still fit (the clouds drift well under a metre meanwhile)', () => {
        expect(SHADOW_EVERY).toBe(4);
        expect(shadowRenderDue(1, fits)).toBe(false);
        expect(shadowRenderDue(3, fits)).toBe(false);
        expect(shadowRenderDue(4, fits)).toBe(true);
    });
    it('at once when nothing was rendered, or the preset, the size or the sun (> 0.1°) changed', () => {
        expect(shadowRenderDue(1, null)).toBe(true);
        expect(shadowRenderDue(1, { ...fits, sameLayers: false })).toBe(true);
        expect(shadowRenderDue(1, { ...fits, sameSize: false })).toBe(true);
        expect(shadowRenderDue(1, { ...fits, sunAngleRad: 0.002 })).toBe(true);
        expect(shadowRenderDue(1, { ...fits, sunAngleRad: 0.001 })).toBe(false);
    });
});
